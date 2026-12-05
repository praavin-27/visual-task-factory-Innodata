"""Driver for stages 7 and 8: ladder, solvers, adaptive search, break-points."""
import glob
import json
import os

from .evaluate import compare, evaluate
from .solvers import ladder as solver_ladder
from .variation import LEVELS, adaptive_run, build_ladder, make_twin, score_twins, twin_pairs


def load_records(folder):
    out = {}
    for f in glob.glob(os.path.join(folder, "*.json")):
        if os.path.basename(f) in ("ladder.json", "evaluation.json",
                                   "comparison.json", "stage78.json"):
            continue
        r = json.load(open(f, encoding="utf-8"))
        out[r["data"].get("chart_id") or r["data"].get("scene_id")] = r
    return out


def break_points(result, relative=0.8, absolute=0.5):
    """Where a solver stops being reliable as the task gets harder.

    The floor is set from the solver's OWN easiest-level accuracy (default 80%
    of it), so a weak solver is not credited with a break point it never had.
    A solver that starts below the absolute floor has no break point to find.
    """
    by = {int(k): v["accuracy"] for k, v in result["by_level"].items()
          if v["accuracy"] is not None}
    levels = sorted(by)
    if not levels:
        return {"accuracy_by_level": {}, "break_point_level": None}
    start = by[levels[0]]
    floor = max(relative * start, 0.0)
    bp = None
    if start >= absolute:
        for lv in levels[1:]:
            if by[lv] < floor:
                bp = lv
                break
    return {"accuracy_by_level": by, "start_accuracy": round(start, 3),
            "floor": round(floor, 3), "break_point_level": bp,
            "break_point_difficulty": None if bp is None else
            ("easy" if bp <= 3 else "medium" if bp <= 5 else "hard"),
            "drop": round(start - by[levels[-1]], 3),
            "note": "" if start >= absolute else
                    "solver is already below 50% on the easiest level, so there is "
                    "no break point to measure"}


def model_solvers(models, out_dir, api_key=None, base_url=None, rpm=None,
                  reasoning_effort=None):
    """Wrap each requested vision model as a solver on the same ladder."""
    from .llm import VisionModelSolver
    return [VisionModelSolver(m, api_key=api_key, base_url=base_url, rpm=rpm,
                              reasoning_effort=reasoning_effort,
                              cache_path=os.path.join(out_dir, "llm_cache",
                                                      m.replace("/", "_") + ".json"))
            for m in (models or [])]


def pick_across_levels(tasks, limit):
    """An even slice across BOTH difficulty level and source kind.

    Taking the first N of each level is not enough: tasks arrive grouped by
    kind, so a capped run silently tested only bar and pie charts and never
    touched the scenes. That left spatial reasoning and object detection
    unmeasured while the report looked complete. Round-robin across kinds
    inside each level instead.
    """
    if not limit or limit >= len(tasks):
        return tasks
    by_level = {}
    for t in tasks:
        by_level.setdefault(t["level"], {}).setdefault(t["source_kind"], []).append(t)

    levels = sorted(by_level)
    per_level = max(1, limit // max(len(levels), 1))
    out = []
    for lv in levels:
        kinds = [list(v) for _, v in sorted(by_level[lv].items())]
        taken, i = [], 0
        while len(taken) < per_level and any(kinds):
            bucket = kinds[i % len(kinds)]
            if bucket:
                taken.append(bucket.pop(0))
            i += 1
            if i > per_level * len(kinds) + len(kinds):
                break
        out.extend(taken)
    return out[:limit]


def run(seed=42, out_dir="out/stage78", per_level=2, adaptive_steps=24,
        models=None, model_limit=None, api_key=None, base_url=None, rpm=None,
        reasoning_effort=None):
    os.makedirs(out_dir, exist_ok=True)
    lt = build_ladder(seed, out_dir, kinds=("bar", "pie", "scene"), per_level=per_level)
    tasks = [{**x.task, "level": x.level, "difficulty": x.difficulty,
              "traps": x.traps} for x in lt]
    json.dump([x.to_dict() for x in lt],
              open(os.path.join(out_dir, "ladder.json"), "w", encoding="utf-8"),
              indent=1, default=str)
    records = load_records(out_dir)

    results = []
    for s in solver_ladder(tasks, records):
        res = evaluate(s, tasks, out_dir)
        res["break_points"] = break_points(res)
        results.append(res)

    # real vision models, scored on the same tasks, beside the same baselines
    model_runs = model_solvers(models, out_dir, api_key, base_url, rpm,
                               reasoning_effort)
    model_tasks = pick_across_levels(tasks, model_limit)
    model_stats = {}
    for s in model_runs:
        res = evaluate(s, model_tasks, out_dir)
        res["break_points"] = break_points(res)
        res["cost_usd"] = round(s.cost_usd, 4)
        res["api_stats"] = s.stats()
        results.append(res)
        model_stats[s.name] = s.stats()

    # adaptive search, per solver
    pool = {}
    for t in tasks:
        pool.setdefault(t["level"], []).append(t)
    adaptive = {}
    for s in solver_ladder(tasks, records) + model_runs:
        if s.name in ("null", "oracle"):
            continue
        adaptive[s.name] = adaptive_run(
            lambda t, sv=s: sv.answer(t, out_dir) == t["answer"],
            pool, seed=seed, steps=adaptive_steps)

    # counterfactual twins
    twin_dir = os.path.join(out_dir, "twins")
    pairs = []
    for i in range(15):
        p = make_twin(seed, "bar", 900 + i, twin_dir)
        pairs.extend(twin_pairs(p))
    twin_records = load_records(twin_dir)
    twin_tasks = [t["base"] for t in pairs] + [t["twin"] for t in pairs]
    twins = {}
    for s in solver_ladder(twin_tasks, twin_records) + model_runs:
        answers = {t["task_id"]: s.answer(t, twin_dir) for t in twin_tasks}
        twins[s.name] = score_twins(pairs, answers)

    payload = {"seed": seed, "levels": LEVELS, "tasks": len(tasks),
               "results": results, "comparison": compare(results),
               "adaptive": adaptive, "twins": twins,
               "twin_pairs": len(pairs),
               "models": model_stats,
               "model_tasks": len(model_tasks) if model_runs else 0}
    json.dump(payload, open(os.path.join(out_dir, "stage78.json"), "w", encoding="utf-8"),
              indent=1, default=str)
    return payload
