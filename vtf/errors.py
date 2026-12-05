"""Stage 8: classify a wrong answer into one of six observable failure types.

The rule the brief sets is that classification must rest on what can be
observed, not on assumptions about what the model was thinking. Two things
make that true here:

1. Every task already carries a SKILL tag, fixed when the question was built
   from the data. It is a property of the task, not a reading of the answer.

2. Composite questions carry DIAGNOSTIC PROBES. For "what is the difference
   between A and B?" we also ask for A and for B on their own. If the solver
   gets both probes right and the difference wrong, the arithmetic is what
   failed - that is measured, not inferred. If it misread A, the failure is
   attributed to reading A, whatever the final answer looked like.

Where the probes cannot settle it, the category comes from the task's skill
tag, and the evidence string says so plainly.
"""
CATEGORIES = (
    "object_detection_failure",
    "counting_failure",
    "ocr_failure",
    "spatial_reasoning_failure",
    "numerical_reasoning_failure",
    "chart_interpretation_failure",
    "no_answer",
    "format_failure",
)

SKILL_TO_CATEGORY = {
    "object_detection": "object_detection_failure",
    "counting": "counting_failure",
    "ocr": "ocr_failure",
    "spatial": "spatial_reasoning_failure",
    "numerical": "numerical_reasoning_failure",
    "chart_reading": "chart_interpretation_failure",
}

HUMAN = {
    "object_detection_failure": "Object detection failure",
    "counting_failure": "Counting failure",
    "ocr_failure": "OCR (text recognition) failure",
    "spatial_reasoning_failure": "Spatial reasoning failure",
    "numerical_reasoning_failure": "Numerical reasoning failure",
    "chart_interpretation_failure": "Chart interpretation failure",
    "no_answer": "No answer given",
    "format_failure": "Answer outside the allowed set",
}

NO_ANSWER = {"", "unknown", "none", "n/a", "na", "idk"}


def classify_failure(task: dict, given: str, probe_results: list = None) -> dict:
    """Return {category, evidence, probes_correct} for one wrong answer."""
    given = (given or "").strip().lower()
    probe_results = probe_results or []

    if given in NO_ANSWER:
        return {"category": "no_answer",
                "evidence": "the solver returned no answer",
                "probes_correct": None}

    options = [o for o in task.get("options", []) if o]
    if options and given not in options:
        return {"category": "format_failure",
                "evidence": f"answered {given!r}, which is not one of the "
                            f"{len(options)} possible answers",
                "probes_correct": None}

    # probe evidence takes priority: it localises the failure
    if probe_results:
        wrong = [p for p in probe_results if not p["correct"]]
        if not wrong:
            if task["skill"] == "numerical":
                return {"category": "numerical_reasoning_failure",
                        "evidence": "both values were read correctly and the "
                                    "arithmetic on them was still wrong",
                        "probes_correct": True}
            return {"category": SKILL_TO_CATEGORY.get(task["skill"], "chart_interpretation_failure"),
                    "evidence": "the sub-questions were answered correctly but the "
                                "main question was not",
                    "probes_correct": True}
        first = wrong[0]
        cat = SKILL_TO_CATEGORY.get(first.get("skill", ""), "chart_interpretation_failure")
        return {"category": cat,
                "evidence": f"a value the question depends on was read wrong: "
                            f"answered {first['given']!r}, correct was {first['expected']!r}",
                "probes_correct": False}

    cat = SKILL_TO_CATEGORY.get(task["skill"], "chart_interpretation_failure")
    detail = f"task tests {task['skill'].replace('_', ' ')}; answered {given!r}, correct was {task['answer']!r}"
    if task["answer_type"] in ("count", "number") and given.lstrip("-").isdigit() \
            and task["answer"].lstrip("-").isdigit():
        off = int(given) - int(task["answer"])
        detail += f" (out by {off:+d})"
    return {"category": cat, "evidence": detail, "probes_correct": None}


def summarise(rows: list) -> dict:
    """Counts per category, plus the templates each one keeps happening on."""
    out = {}
    for r in rows:
        if r.get("correct"):
            continue
        c = r["failure"]["category"]
        e = out.setdefault(c, {"label": HUMAN[c], "count": 0, "templates": {}, "skills": {}})
        e["count"] += 1
        e["templates"][r["template"]] = e["templates"].get(r["template"], 0) + 1
        e["skills"][r["skill"]] = e["skills"].get(r["skill"], 0) + 1
    total = sum(e["count"] for e in out.values()) or 1
    for e in out.values():
        e["share"] = round(e["count"] / total, 3)
        e["worst_template"] = max(e["templates"], key=e["templates"].get)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["count"]))


def recurring_weaknesses(rows: list, min_n: int = 5, limit: float = 0.5) -> list:
    """Templates a solver keeps getting wrong: its standing weak spots."""
    agg = {}
    for r in rows:
        a = agg.setdefault(r["template"], {"n": 0, "wrong": 0, "skill": r["skill"],
                                           "categories": {}})
        a["n"] += 1
        if not r.get("correct"):
            a["wrong"] += 1
            c = r["failure"]["category"]
            a["categories"][c] = a["categories"].get(c, 0) + 1
    out = []
    for template, a in agg.items():
        if a["n"] >= min_n and a["wrong"] / a["n"] >= limit:
            out.append({"template": template, "skill": a["skill"], "attempts": a["n"],
                        "error_rate": round(a["wrong"] / a["n"], 3),
                        "usual_failure": HUMAN[max(a["categories"], key=a["categories"].get)]})
    return sorted(out, key=lambda d: -d["error_rate"])
