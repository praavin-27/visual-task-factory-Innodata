"""Stage 4: turn a chart or scene into questions with verified answer keys.

Three rules:
  1. Every answer is computed from the SOURCE DATA. No image is read here.
  2. Every task carries a SKILL tag, set by how the question was built, so the
     later error classification is observable rather than guessed.
  3. Composite questions carry DIAGNOSTIC PROBES: the simpler sub-questions
     whose answers the model must already know. If a model answers both probes
     correctly but fails the main question, the failure is provably arithmetic
     and not a reading failure.
"""
from dataclasses import dataclass, asdict, field

from .seeding import rng_for, stable_int

# The six observable skills (they line up with the error categories in stage 8)
SKILLS = ("counting", "ocr", "spatial", "chart_reading", "numerical", "object_detection")


@dataclass
class Probe:
    question: str
    answer: str
    skill: str

    def to_dict(self):
        return asdict(self)


@dataclass
class Task:
    task_id: str
    source_id: str
    source_kind: str          # bar | line | pie | table | scene
    image: str
    question: str
    answer: str               # normalised, lower case
    answer_type: str          # label | number | count | color | shape
    skill: str
    template: str             # which template made it, for per-template leak checks
    probes: list = field(default_factory=list)
    options: list = field(default_factory=list)   # the full answer space, for chance level
    meta: dict = field(default_factory=dict)

    def to_dict(self):
        d = asdict(self)
        d["probes"] = [p if isinstance(p, dict) else p.to_dict() for p in self.probes]
        return d


def norm(value) -> str:
    """One answer spelling, so comparison is exact and fair to every solver."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int,)):
        return str(value)
    if isinstance(value, float):
        return str(int(value)) if float(value).is_integer() else f"{value:g}"
    return str(value).strip().lower()


def _task(src_id, kind, image, template, question, answer, atype, skill,
          probes=None, options=None, meta=None, n=0):
    return Task(
        task_id=f"{src_id}-q{n:02d}",
        source_id=src_id, source_kind=kind, image=image,
        question=question, answer=norm(answer), answer_type=atype, skill=skill,
        template=template,
        probes=[p.to_dict() for p in (probes or [])],
        options=[norm(o) for o in (options or [])],
        meta=meta or {},
    )


# --------------------------------------------------------------------------- charts
def tasks_for_chart(rec: dict) -> list:
    d, image = rec["data"], rec["image"]
    sid, kind, labels = d["chart_id"], d["kind"], d["labels"]
    rng = rng_for(stable_int(sid), "question")
    out, n = [], 0

    def add(*a, **kw):
        nonlocal n
        out.append(_task(sid, kind, image, *a, n=n, **kw))
        n += 1

    if kind == "bar":
        vals = d["series"]["value"]
        pair = dict(zip(labels, vals))
        top = max(pair, key=pair.get)
        low = min(pair, key=pair.get)
        add("bar_tallest", "Which bar is the tallest?", top, "label", "chart_reading",
            options=labels)
        add("bar_shortest", "Which bar is the shortest?", low, "label", "chart_reading",
            options=labels)
        pick = rng.choice(labels)
        add("bar_value", f"What is the value of the bar labelled {pick}?",
            pair[pick], "number", "chart_reading", meta={"target": pick})
        add("bar_count", "How many bars are shown in the chart?", len(labels),
            "count", "counting")
        a, b = rng.sample(labels, 2)
        add("bar_difference",
            f"What is the difference between the values of {a} and {b}?",
            abs(pair[a] - pair[b]), "number", "numerical",
            probes=[Probe(f"What is the value of the bar labelled {a}?", norm(pair[a]), "chart_reading"),
                    Probe(f"What is the value of the bar labelled {b}?", norm(pair[b]), "chart_reading")],
            meta={"operands": [a, b]})
        add("bar_compare", f"Which has the higher value, {a} or {b}?",
            a if pair[a] > pair[b] else b, "label", "chart_reading", options=[a, b])

    elif kind == "line":
        names = list(d["series"])
        s1 = rng.choice(names)
        v1 = d["series"][s1]
        peak = labels[v1.index(max(v1))]
        add("line_peak", f"In which month does the {s1} line reach its highest value?",
            peak, "label", "chart_reading", options=labels, meta={"series": s1})
        m = rng.choice(labels)
        i = labels.index(m)
        add("line_value", f"What is the value of {s1} in {m}?", v1[i],
            "number", "chart_reading", meta={"series": s1, "month": m})
        other = rng.choice([x for x in names if x != s1])
        v2 = d["series"][other]
        add("line_which_higher", f"Which line is higher in {m}, {s1} or {other}?",
            s1 if v1[i] > v2[i] else other, "label", "chart_reading", options=names)
        add("line_series_count", "How many data series are plotted?", len(names),
            "count", "counting")
        add("line_difference",
            f"What is the difference between {s1} and {other} in {m}?",
            abs(v1[i] - v2[i]), "number", "numerical",
            probes=[Probe(f"What is the value of {s1} in {m}?", norm(v1[i]), "chart_reading"),
                    Probe(f"What is the value of {other} in {m}?", norm(v2[i]), "chart_reading")])

    elif kind == "pie":
        vals = d["series"]["share"]
        pair = dict(zip(labels, vals))
        add("pie_largest", "Which slice of the pie chart is the largest?",
            max(pair, key=pair.get), "label", "chart_reading", options=labels)
        pick = rng.choice(labels)
        add("pie_share", f"What percentage of the pie does {pick} represent?",
            pair[pick], "number", "chart_reading", meta={"target": pick})
        add("pie_count", "How many slices does the pie chart have?", len(labels),
            "count", "counting")
        a, b = rng.sample(labels, 2)
        add("pie_combined", f"What is the combined percentage of {a} and {b}?",
            pair[a] + pair[b], "number", "numerical",
            probes=[Probe(f"What percentage of the pie does {a} represent?", norm(pair[a]), "chart_reading"),
                    Probe(f"What percentage of the pie does {b} represent?", norm(pair[b]), "chart_reading")])

    else:  # table
        rows, cols = labels, d["columns"]
        grid = d["series"]
        r = rng.choice(rows)
        c = rng.choice(cols)
        ci = cols.index(c)
        add("table_cell", f"In the table, what value is in row {r}, column {c}?",
            grid[r][ci], "number", "ocr", meta={"row": r, "col": c})
        col_vals = {row: grid[row][ci] for row in rows}
        add("table_col_max", f"Which row has the highest value in column {c}?",
            max(col_vals, key=col_vals.get), "label", "chart_reading", options=rows)
        add("table_rows", "How many data rows does the table have?", len(rows),
            "count", "counting")
        r1, r2 = rng.sample(rows, 2)
        add("table_difference",
            f"What is the difference between row {r1} and row {r2} in column {c}?",
            abs(grid[r1][ci] - grid[r2][ci]), "number", "numerical",
            probes=[Probe(f"In the table, what value is in row {r1}, column {c}?", norm(grid[r1][ci]), "ocr"),
                    Probe(f"In the table, what value is in row {r2}, column {c}?", norm(grid[r2][ci]), "ocr")])
    return out


# --------------------------------------------------------------------------- scenes
def tasks_for_scene(rec: dict) -> list:
    from .scenes import COLORS, SHAPES, SceneData, SceneObject

    d, image = rec["data"], rec["image"]
    sid = d["scene_id"]
    scene = SceneData(sid, d["width"], d["height"],
                      [SceneObject(**o) for o in d["objects"]])
    rng = rng_for(stable_int(sid), "question")
    out, n = [], 0

    def add(*a, **kw):
        nonlocal n
        out.append(_task(sid, "scene", image, *a, n=n, **kw))
        n += 1

    present_colors = sorted({o.color for o in scene.objects})
    present_shapes = sorted({o.shape for o in scene.objects})

    col = rng.choice(present_colors)
    add("scene_count_color", f"How many {col} shapes are in the image?",
        scene.count_color(col), "count", "counting", meta={"color": col})

    shp = rng.choice(present_shapes)
    add("scene_count_shape", f"How many {shp}s are in the image?",
        scene.count_shape(shp), "count", "counting", meta={"shape": shp})

    add("scene_count_total", "How many shapes are in the image in total?",
        len(scene.objects), "count", "counting")

    lm = scene.extreme("left")
    if lm:
        add("scene_leftmost_color", "What colour is the leftmost shape?",
            lm.color, "color", "spatial", options=sorted(COLORS))
    rm = scene.extreme("right")
    if rm:
        add("scene_rightmost_shape", "What shape is the rightmost object?",
            rm.shape, "shape", "spatial", options=list(SHAPES))
    tm = scene.extreme("top")
    if tm:
        add("scene_topmost_color", "What colour is the topmost shape?",
            tm.color, "color", "spatial", options=sorted(COLORS))

    big = scene.unique_largest()
    if big:
        add("scene_largest_color", "What colour is the largest shape in the image?",
            big.color, "color", "object_detection", options=sorted(COLORS))

    # unique anchor object for a relational question
    anchors = [o for o in scene.objects
               if sum(1 for x in scene.objects if x.color == o.color and x.shape == o.shape) == 1]
    if anchors:
        anc = rng.choice(anchors)
        add("scene_left_of", f"How many shapes are to the left of the {anc.color} {anc.shape}?",
            len(scene.left_of(anc)), "count", "spatial",
            meta={"anchor": f"{anc.color} {anc.shape}"})
    return out


def tasks_for_record(rec: dict) -> list:
    return tasks_for_scene(rec) if rec.get("kind") == "scene" else tasks_for_chart(rec)
