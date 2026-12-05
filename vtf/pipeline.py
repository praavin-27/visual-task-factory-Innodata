"""Ties stages 2 to 6 together: generate, verify, ask, gate, save.

One command produces a task set whose every member has passed the gauntlet,
plus a funnel that says exactly why each rejected candidate was dropped.
"""
import json
import os
import time

from .fairness import apply_gates
from .questions import tasks_for_record
from .render import generate_all
from .scenes import generate_scenes
from .verify import verify_record


def build(seed: int, per_kind: int = 3, scenes: int = 6, out_dir: str = "out/tasks") -> dict:
    os.makedirs(out_dir, exist_ok=True)
    images = os.path.join(out_dir, "images")
    t0 = time.time()

    records = generate_all(seed, per_kind, images) + generate_scenes(seed, scenes, images)
    t_gen = time.time() - t0

    t0 = time.time()
    verify_by_source, verify_rows = {}, []
    for rec in records:
        res = verify_record(rec, images)
        verify_by_source[res["source_id"]] = res
        verify_rows.append(res)
    t_ver = time.time() - t0

    tasks = []
    for rec in records:
        tasks.extend(tasks_for_record(rec))

    result = apply_gates(tasks, verify_by_source)

    # The manifest must be byte-identical for the same seed, so wall-clock
    # timings live in their own file and are never part of it.
    manifest = {
        "seed": seed,
        "sources": len(records),
        "sources_verified": sum(1 for r in verify_rows if r["ok"]),
        "candidate_tasks": len(tasks),
        "kept_tasks": len(result["kept"]),
        "funnel": result["funnel"],
    }
    timing = {"generate_seconds": round(t_gen, 2), "verify_seconds": round(t_ver, 2)}
    _write(out_dir, "tasks.json", [t.to_dict() for t in result["kept"]])
    _write(out_dir, "rejected.json", result["rejected"])
    _write(out_dir, "verification.json", verify_rows)
    _write(out_dir, "blind_report.json", result["blind_report"])
    _write(out_dir, "manifest.json", manifest)
    _write(out_dir, "timing.json", timing)
    return {**manifest, "timing_seconds": timing, "kept": result["kept"], "blind_report": result["blind_report"],
            "verification": verify_rows, "rejected": result["rejected"]}


def _write(folder, name, obj):
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, default=str)
