"""Stage 7: controlled variation, difficulty levels, twins, traps, adaptive testing.

Variation here is deliberate, not random. Each LEVEL fixes one setting for
every factor, so when accuracy falls we can say which factor moved.

Three extras on top of the plain levels:

TWINS   a pair of images differing by one change that flips the answer. A
        solver that guesses from style, layout or wording gets both or
        neither; only one that looks at the picture gets both right.

TRAPS   charts that are misleading but not wrong: a y axis that does not start
        at zero, pale colours, two values almost equal. The answer key still
        comes from the data, so the trap tests reading and not trivia.

ADAPTIVE a search per solver: harder after a success, easier after a failure.
        It reports the level where that solver stops being reliable, which is
        far more useful than one average score.
"""
import json
import os
from dataclasses import dataclass, asdict

from .questions import tasks_for_record
from .render import generate_chart
from .scenes import generate_scene
from .seeding import rng_for
from .verify import verify_record

# Eight levels. Only the listed factors change; everything else is held fixed.
LEVELS = {
    1: {"n_elements": 3, "font_size": 14, "value_labels": True, "noise": 0.0},
    2: {"n_elements": 4, "font_size": 13, "value_labels": True, "noise": 0.0},
    3: {"n_elements": 6, "font_size": 12, "value_labels": True, "noise": 0.0},
    4: {"n_elements": 7, "font_size": 11, "value_labels": False, "noise": 0.0},
    5: {"n_elements": 9, "font_size": 10, "value_labels": False, "noise": 0.15},
    6: {"n_elements": 11, "font_size": 9, "value_labels": False, "noise": 0.3,
        "low_contrast": True},
    7: {"n_elements": 13, "font_size": 8, "value_labels": False, "noise": 0.45,
        "low_contrast": True, "close_values": True},
    8: {"n_elements": 15, "font_size": 7, "value_labels": False, "noise": 0.6,
        "low_contrast": True, "close_values": True, "truncated_axis": True},
}
BUCKETS = {1: "easy", 2: "easy", 3: "easy", 4: "medium", 5: "medium",
           6: "hard", 7: "hard", 8: "hard"}
TRAPS = ("truncated_axis", "low_contrast", "close_values")


def level_factors(level: int) -> dict:
    return dict(LEVELS[max(1, min(level, max(LEVELS)))])


def bucket(level: int) -> str:
    return BUCKETS[max(1, min(level, max(LEVELS)))]


@dataclass
class LevelTask:
    """A task plus the exact factor settings it was produced under."""
    task: dict
    level: int
    difficulty: str
    factors: dict
    traps: list

    def to_dict(self):
        return asdict(self)


def _source(seed, kind, index, out_dir, factors):
    if kind == "scene":
        return generate_scene(seed, index, out_dir, factors=factors)
    return generate_chart(seed, kind, index, out_dir, factors=factors)


def build_ladder(seed: int, out_dir: str, kinds=("bar", "pie", "scene"),
                 per_level: int = 3, levels=None, verify: bool = True) -> list:
    """Generate verified tasks at every difficulty level."""
    os.makedirs(out_dir, exist_ok=True)
    out = []
    for level in (levels or sorted(LEVELS)):
        factors = level_factors(level)
        for kind in kinds:
            for i in range(per_level):
                idx = level * 100 + i
                rec = _source(seed, kind, idx, out_dir, factors)
                if verify and not verify_record(rec, out_dir)["ok"]:
                    continue
                traps = [t for t in TRAPS if factors.get(t)]
                for t in tasks_for_record(rec):
                    out.append(LevelTask(t.to_dict(), level, bucket(level),
                                         factors, traps))
    return out


# ----------------------------------------------------------------- twins
def make_twin(seed: int, kind: str, index: int, out_dir: str,
              factors: dict = None) -> dict:
    """Build an image pair that differs by one change which flips the answer.

    The two largest values are swapped. Everything else - labels, colours,
    layout, wording - is identical, so the only way to answer both correctly
    is to look at the bars.
    """
    factors = factors or {}
    base = _source(seed, kind, index, out_dir, factors)
    if kind == "scene":
        raise ValueError("twins are defined for charts, not scenes")

    data = json.loads(json.dumps(base["data"]))
    key = "value" if kind == "bar" else "share"
    vals = data["series"][key]
    order = sorted(range(len(vals)), key=lambda i: -vals[i])
    a, b = order[0], order[1]
    vals[a], vals[b] = vals[b], vals[a]
    data["chart_id"] = base["data"]["chart_id"] + "-twin"

    from .datagen import ChartData
    from .render import draw, make_style, sha256_file
    twin_data = ChartData(**data)
    style = dict(base["style"])
    img = os.path.join(out_dir, twin_data.chart_id + ".png")
    geometry = draw(twin_data, style, img)
    twin = {"data": twin_data.to_dict(), "style": style, "geometry": geometry,
            "factors": factors, "image": os.path.basename(img),
            "image_sha256": sha256_file(img)}
    with open(os.path.join(out_dir, twin_data.chart_id + ".json"), "w", encoding="utf-8") as f:
        json.dump(twin, f, indent=2, default=str)
    return {"base": base, "twin": twin}


def twin_pairs(pair: dict) -> list:
    """The tasks whose answer differs between the two images: the useful ones."""
    base_tasks = {t.template: t for t in tasks_for_record(pair["base"])}
    twin_tasks = {t.template: t for t in tasks_for_record(pair["twin"])}
    out = []
    for template, bt in base_tasks.items():
        tt = twin_tasks.get(template)
        if tt and tt.answer != bt.answer and tt.question == bt.question:
            out.append({"template": template, "question": bt.question,
                        "base": bt.to_dict(), "twin": tt.to_dict()})
    return out


def score_twins(pairs: list, answers: dict) -> dict:
    """A twin pair counts only when BOTH halves are right.

    `answers` maps task_id to the solver's answer.
    """
    both = one = none = 0
    for p in pairs:
        ok_b = answers.get(p["base"]["task_id"]) == p["base"]["answer"]
        ok_t = answers.get(p["twin"]["task_id"]) == p["twin"]["answer"]
        both += ok_b and ok_t
        one += ok_b != ok_t
        none += not ok_b and not ok_t
    n = max(len(pairs), 1)
    return {"pairs": len(pairs), "both_correct": both, "one_correct": one,
            "neither_correct": none, "consistency": round(both / n, 3)}


# -------------------------------------------------------------- adaptive
def adaptive_run(solve, pool_by_level: dict, seed: int = 0, steps: int = 24,
                 start_level: int = 4, window: int = 3) -> dict:
    """Raise the level after a success, lower it after a failure.

    Returns the path taken and the hardest level the solver still answers
    correctly at least half the time.
    """
    rng = rng_for(seed, "adaptive")
    level = start_level
    path, per_level = [], {}
    used = set()
    for step in range(steps):
        pool = [t for t in pool_by_level.get(level, []) if id(t) not in used]
        if not pool:
            pool = pool_by_level.get(level, [])
            if not pool:
                break
        item = rng.choice(pool)
        used.add(id(item))
        correct = bool(solve(item))
        rec = per_level.setdefault(level, {"n": 0, "correct": 0})
        rec["n"] += 1
        rec["correct"] += correct
        path.append({"step": step + 1, "level": level,
                     "difficulty": bucket(level), "correct": correct})
        level = min(level + 1, max(LEVELS)) if correct else max(level - 1, min(LEVELS))

    reliable = [lv for lv, r in sorted(per_level.items())
                if r["n"] >= window and r["correct"] / r["n"] >= 0.5]
    accuracy = {lv: round(r["correct"] / r["n"], 3) for lv, r in sorted(per_level.items())}
    return {
        "path": path,
        "levels_seen": {lv: r for lv, r in sorted(per_level.items())},
        "accuracy_by_level": accuracy,
        "threshold_level": max(reliable) if reliable else None,
        "threshold_difficulty": bucket(max(reliable)) if reliable else None,
        "note": "" if reliable else f"never reached 50% at any level with at least {window} attempts",
    }
