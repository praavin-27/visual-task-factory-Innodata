"""Stage 8: run a solver over a task set and score it.

For every task the solver is asked the main question. For a task that carries
diagnostic probes, the probes are asked too - that is what lets the failure
classifier say *where* the answer went wrong rather than guessing.

Nothing here sees the answer key except the grader.
"""
import time
from collections import defaultdict

from .errors import classify_failure, recurring_weaknesses, summarise


def _ask(solver, task, images_dir):
    t0 = time.perf_counter()
    try:
        given = solver.answer(task, images_dir)
    except Exception as exc:
        given = f"__error__ {exc}"
    return (given or "").strip().lower(), (time.perf_counter() - t0) * 1000


def _probe_task(task, probe):
    """A probe asked as if it were a task of its own."""
    return {**task, "task_id": task["task_id"] + "#probe",
            "question": probe["question"], "answer": probe["answer"],
            "skill": probe.get("skill", task["skill"]),
            "answer_type": "number", "options": [], "probes": [],
            "meta": {**task.get("meta", {}), "target": probe.get("target")}}


def evaluate(solver, tasks: list, images_dir: str, ask_probes: bool = True) -> dict:
    rows, latencies = [], []
    for task in tasks:
        given, ms = _ask(solver, task, images_dir)
        latencies.append(ms)
        correct = given == task["answer"]

        probe_results = []
        if ask_probes and not correct and task.get("probes"):
            for p in task["probes"]:
                pg, pms = _ask(solver, _probe_task(task, p), images_dir)
                latencies.append(pms)
                probe_results.append({"question": p["question"], "given": pg,
                                      "expected": p["answer"], "skill": p.get("skill"),
                                      "correct": pg == p["answer"]})

        row = {"task_id": task["task_id"], "template": task["template"],
               "skill": task["skill"], "source_kind": task["source_kind"],
               "given": given, "expected": task["answer"], "correct": correct,
               "ms": round(ms, 2), "probes": probe_results,
               "level": task.get("level"), "difficulty": task.get("difficulty")}
        if not correct:
            row["failure"] = classify_failure(task, given, probe_results)
        rows.append(row)

    def rate(sel):
        g = [r for r in rows if sel(r)]
        return {"n": len(g), "correct": sum(r["correct"] for r in g),
                "accuracy": round(sum(r["correct"] for r in g) / len(g), 3) if g else None}

    by = lambda field: {v: rate(lambda r, f=field, vv=v: r.get(f) == vv)  # noqa: E731
                        for v in sorted({r.get(field) for r in rows if r.get(field) is not None})}

    total = rate(lambda r: True)
    return {
        "solver": solver.name,
        "sighted": getattr(solver, "sighted", False),
        "n": total["n"],
        "accuracy": total["accuracy"],
        "by_skill": by("skill"),
        "by_source_kind": by("source_kind"),
        "by_template": by("template"),
        "by_difficulty": by("difficulty"),
        "by_level": by("level"),
        "errors": summarise(rows),
        "recurring_weaknesses": recurring_weaknesses(rows),
        "latency_ms": {"mean": round(sum(latencies) / len(latencies), 2) if latencies else 0,
                       "max": round(max(latencies), 2) if latencies else 0},
        "rows": rows,
    }


def compare(results: list) -> dict:
    """Leaderboard plus a per-skill grid, for several solvers or models."""
    board = sorted(({"solver": r["solver"], "sighted": r["sighted"],
                     "accuracy": r["accuracy"], "n": r["n"],
                     "mean_ms": r["latency_ms"]["mean"],
                     "cost_usd": r.get("cost_usd")}
                    for r in results), key=lambda d: -(d["accuracy"] or 0))
    skills = sorted({s for r in results for s in r["by_skill"]})
    grid = {s: {r["solver"]: r["by_skill"].get(s, {}).get("accuracy") for r in results}
            for s in skills}
    return {"leaderboard": board, "accuracy_by_skill": grid}
