"""Stage 8: a ladder of solvers, from blind guessing to real measurement.

A benchmark is only worth anything if it separates these. The ladder is:

  null          always says "unknown"              - the floor
  random        picks from the answer space        - chance level
  blind_text    reads the question, never the image - the shortcut test
  pixel         actually measures the image         - a genuinely sighted,
                                                      non-AI solver
  oracle        returns the answer key              - the ceiling, proves
                                                      every task is solvable

The pixel solver matters most: it is sighted without being a language model,
so it shows the benchmark can be passed by looking, and it fails in the places
measurement is genuinely hard (reading text, truncated axes, dense scenes).
"""
import os
import re
from collections import Counter

from .seeding import rng_for
from .verify import HEX, classify_shape, components, exact_mask, load_rgb, measure_bars, \
    measure_pie_shares, ocr_number


class Solver:
    name = "base"
    sighted = False

    def answer(self, task: dict, images_dir: str) -> str:
        raise NotImplementedError


class NullSolver(Solver):
    name = "null"

    def answer(self, task, images_dir):
        return "unknown"


class RandomSolver(Solver):
    name = "random"

    def __init__(self, seed=0):
        self.seed = seed

    def answer(self, task, images_dir):
        rng = rng_for(self.seed, "random:" + task["task_id"])
        if task["options"]:
            return rng.choice(task["options"])
        if task["answer_type"] in ("count", "number"):
            return str(rng.randint(1, 100))
        return "unknown"


class BlindTextSolver(Solver):
    """Sees the question text only. Should score near chance on a fair set."""
    name = "blind_text"

    def __init__(self, tasks=None):
        self.prior = Counter()
        for t in tasks or []:
            self.prior[(t["template"], t["answer"])] += 1

    def answer(self, task, images_dir):
        best = [a for (tpl, a), _ in self.prior.most_common() if tpl == task["template"]]
        if best:
            return best[0]
        words = re.findall(r"\b[A-Z][a-z]+\b", task["question"])
        return words[0].lower() if words else "unknown"


class OracleSolver(Solver):
    """Returns the key. Its score is the proof that every task is solvable."""
    name = "oracle"
    sighted = True

    def answer(self, task, images_dir):
        return task["answer"]


class NoisyOracleSolver(Solver):
    """The oracle, wrong a fixed share of the time, used to exercise the
    failure classifier with errors whose true cause we already know."""
    name = "noisy_oracle"
    sighted = True

    def __init__(self, error_rate=0.3, seed=0):
        self.error_rate = error_rate
        self.seed = seed

    def answer(self, task, images_dir):
        rng = rng_for(self.seed, "noisy:" + task["task_id"])
        if rng.random() >= self.error_rate:
            return task["answer"]
        if task["options"]:
            wrong = [o for o in task["options"] if o != task["answer"]]
            return rng.choice(wrong) if wrong else "unknown"
        if task["answer"].lstrip("-").isdigit():
            return str(int(task["answer"]) + rng.choice([-2, -1, 1, 2]))
        return "unknown"


# ------------------------------------------------------------------ sighted
class PixelSolver(Solver):
    """Answers by measuring the image, with no access to the answer key.

    It knows the drawing conventions (which palette, where the plot box is),
    the way a person knows what a bar chart is. It does not know the data.
    """
    name = "pixel"
    sighted = True

    def __init__(self, records: dict):
        self.records = records          # source_id -> record (style, geometry)

    def answer(self, task, images_dir):
        rec = self.records.get(task["source_id"])
        if rec is None:
            return "unknown"
        path = os.path.join(images_dir, task["image"])
        try:
            arr = load_rgb(path)
        except Exception:
            return "unknown"
        kind = task["source_kind"]
        try:
            if kind == "bar":
                return self._bar(task, rec, arr, path)
            if kind == "pie":
                return self._pie(task, rec, arr)
            if kind == "scene":
                return self._scene(task, rec, arr)
        except Exception:
            return "unknown"
        return "unknown"

    # -- helpers
    def _palette(self, rec):
        from .render import PALETTES, fade
        hexes = PALETTES[rec["style"]["palette"]]
        if rec["style"].get("low_contrast"):
            hexes = [fade(h, 0.55) for h in hexes]
        return [HEX(h) for h in hexes]

    def _bar(self, task, rec, arr, path):
        labels = rec["data"]["labels"]
        heights = measure_bars(arr, self._palette(rec)[0])
        if len(heights) != len(labels):
            return "unknown"
        tpl = task["template"]
        if tpl == "bar_count":
            return str(len(heights))
        if tpl == "bar_tallest":
            return labels[int(max(range(len(heights)), key=lambda i: heights[i]))].lower()
        if tpl == "bar_shortest":
            return labels[int(min(range(len(heights)), key=lambda i: heights[i]))].lower()
        if tpl == "bar_compare":
            named = [l for l in labels if l.lower() in task["question"].lower()]
            if len(named) != 2:
                return "unknown"
            i, j = labels.index(named[0]), labels.index(named[1])
            return (named[0] if heights[i] > heights[j] else named[1]).lower()
        if tpl == "bar_value":
            if not rec["style"].get("value_labels"):
                return "unknown"   # no printed number to read
            t = task["meta"].get("target")
            return self._printed(rec, path, arr, labels, heights, t)
        if tpl == "bar_difference":
            if not rec["style"].get("value_labels"):
                return "unknown"
            ops = task["meta"].get("operands") or []
            vals = [self._printed(rec, path, arr, labels, heights, o) for o in ops]
            if len(vals) == 2 and all(v.isdigit() for v in vals):
                return str(abs(int(vals[0]) - int(vals[1])))
            return "unknown"
        return "unknown"

    def _printed(self, rec, path, arr, labels, heights, target):
        """Read the number printed above one bar."""
        from PIL import Image
        if not target or target not in labels:
            return "unknown"
        i = labels.index(target)
        x0, _, x1, y1 = rec["geometry"]["axes_px"]
        span = (x1 - x0) / len(labels)
        cx = x0 + span * (i + 0.5)
        top = max(0, int(y1 - heights[i]) - 25)
        img = Image.open(path).convert("L")
        crop = img.crop((int(cx - span * 0.48), top, int(cx + span * 0.48), top + 23))
        hits = [r for r in ocr_number(crop) if r]
        return hits[0] if hits else "unknown"

    def _pie(self, task, rec, arr):
        labels = rec["data"]["labels"]
        shares = measure_pie_shares(arr, self._palette(rec), len(labels))
        if len(shares) != len(labels):
            return "unknown"
        tpl = task["template"]
        if tpl == "pie_count":
            return str(len(labels))
        if tpl == "pie_largest":
            return labels[max(shares, key=shares.get)].lower()
        if tpl == "pie_share":
            target = task["meta"].get("target")
            if target in labels:
                return str(int(round(shares[labels.index(target)])))
        if tpl == "pie_combined":
            named = [l for l in labels if l.lower() in task["question"].lower()]
            if len(named) == 2:
                total = sum(shares[labels.index(l)] for l in named)
                return str(int(round(total)))
        return "unknown"

    def _scene(self, task, rec, arr):
        from .scenes import COLORS
        blobs = {}
        for name, rgb in COLORS.items():
            found = components(exact_mask(arr, rgb))
            if found:
                blobs[name] = found
        tpl = task["template"]
        if tpl == "scene_count_total":
            return str(sum(len(v) for v in blobs.values()))
        if tpl == "scene_count_color":
            return str(len(blobs.get(task["meta"].get("color", ""), [])))
        if tpl == "scene_count_shape":
            want = task["meta"].get("shape")
            n = sum(1 for v in blobs.values() for b in v if classify_shape(b) == want)
            return str(n)
        flat = [(name, b) for name, v in blobs.items() for b in v]
        if not flat:
            return "unknown"
        if tpl == "scene_leftmost_color":
            return min(flat, key=lambda nb: min(p[1] for p in nb[1]))[0]
        if tpl == "scene_topmost_color":
            return min(flat, key=lambda nb: min(p[0] for p in nb[1]))[0]
        if tpl == "scene_rightmost_shape":
            return classify_shape(max(flat, key=lambda nb: max(p[1] for p in nb[1]))[1])
        if tpl == "scene_largest_color":
            return max(flat, key=lambda nb: len(nb[1]))[0]
        if tpl == "scene_left_of":
            anchor = (task["meta"].get("anchor") or "").split()
            if len(anchor) == 2:
                col, shp = anchor
                cand = [(n, b) for n, b in flat
                        if n == col and classify_shape(b) == shp]
                if len(cand) == 1:
                    ax = sum(p[1] for p in cand[0][1]) / len(cand[0][1])
                    return str(sum(1 for _, b in flat
                                   if sum(p[1] for p in b) / len(b) < ax))
            return "unknown"
        return "unknown"


def ladder(tasks, records):
    """The standard set of solvers, weakest first."""
    return [NullSolver(), RandomSolver(seed=7), BlindTextSolver(tasks),
            PixelSolver(records), NoisyOracleSolver(0.3, seed=7), OracleSolver()]
