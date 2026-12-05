"""Tests for stages 7 and 8.

Again the valuable ones are controls: a twin whose answer does not flip is not
a twin, an adaptive search that reports a threshold for a solver that never
answers anything is broken, and a failure classifier that cannot tell a
reading mistake from an arithmetic one is just relabelling the skill tag.
"""
from vtf.errors import classify_failure, recurring_weaknesses, summarise
from vtf.evaluate import compare, evaluate
from vtf.solvers import NullSolver, OracleSolver, PixelSolver, RandomSolver
from vtf.stage78 import break_points, load_records
from vtf.variation import (LEVELS, adaptive_run, bucket, build_ladder, level_factors,
                           make_twin, score_twins, twin_pairs)


# ------------------------------------------------------------------ stage 7
def test_levels_get_harder_in_one_direction():
    counts = [LEVELS[i]["n_elements"] for i in sorted(LEVELS)]
    fonts = [LEVELS[i]["font_size"] for i in sorted(LEVELS)]
    assert counts == sorted(counts) and fonts == sorted(fonts, reverse=True)


def test_buckets_cover_every_level():
    assert {bucket(i) for i in LEVELS} == {"easy", "medium", "hard"}
    assert level_factors(99)["n_elements"] == LEVELS[max(LEVELS)]["n_elements"]


def test_ladder_is_repeatable(tmp_path):
    a = build_ladder(5, str(tmp_path / "a"), kinds=("bar",), per_level=1, levels=[1, 5])
    b = build_ladder(5, str(tmp_path / "b"), kinds=("bar",), per_level=1, levels=[1, 5])
    assert [x.task["answer"] for x in a] == [x.task["answer"] for x in b]
    assert [x.level for x in a] == [x.level for x in b]


def test_twin_flips_the_answer_and_changes_only_the_two_values(tmp_path):
    pair = make_twin(7, "bar", 1, str(tmp_path))
    base, twin = pair["base"]["data"], pair["twin"]["data"]
    assert base["labels"] == twin["labels"]            # same wording and layout
    diff = [i for i, (x, y) in enumerate(zip(base["series"]["value"],
                                             twin["series"]["value"])) if x != y]
    assert len(diff) == 2                               # exactly one swap
    flipped = twin_pairs(pair)
    assert flipped, "a twin must flip at least one answer"
    for f in flipped:
        assert f["base"]["answer"] != f["twin"]["answer"]
        assert f["base"]["question"] == f["twin"]["question"]


def test_twin_scoring_needs_both_halves(tmp_path):
    pair = make_twin(7, "bar", 2, str(tmp_path))
    pairs = twin_pairs(pair)
    perfect = {p["base"]["task_id"]: p["base"]["answer"] for p in pairs}
    perfect.update({p["twin"]["task_id"]: p["twin"]["answer"] for p in pairs})
    assert score_twins(pairs, perfect)["consistency"] == 1.0
    half = dict(perfect)
    for p in pairs:
        half[p["twin"]["task_id"]] = "definitely-wrong"
    s = score_twins(pairs, half)
    assert s["consistency"] == 0.0 and s["one_correct"] == len(pairs)


def test_adaptive_climbs_for_a_perfect_solver():
    pool = {lv: [{"id": f"{lv}-{i}"} for i in range(6)] for lv in LEVELS}
    up = adaptive_run(lambda t: True, pool, seed=1, steps=20)
    assert up["threshold_level"] == max(LEVELS)


def test_adaptive_reports_no_threshold_for_a_hopeless_solver():
    pool = {lv: [{"id": f"{lv}-{i}"} for i in range(6)] for lv in LEVELS}
    down = adaptive_run(lambda t: False, pool, seed=1, steps=20)
    assert down["threshold_level"] is None and down["note"]


# ------------------------------------------------------------------ stage 8
def _task(**kw):
    base = dict(task_id="t1", source_id="s", source_kind="bar", image="i.png",
                question="What is the difference between A and B?", answer="10",
                answer_type="number", skill="numerical", template="bar_difference",
                probes=[], options=[], meta={})
    base.update(kw)
    return base


def test_probes_prove_an_arithmetic_failure():
    """Both values read correctly, answer still wrong: provably arithmetic."""
    probes = [{"given": "30", "expected": "30", "skill": "chart_reading", "correct": True},
              {"given": "20", "expected": "20", "skill": "chart_reading", "correct": True}]
    out = classify_failure(_task(), "7", probes)
    assert out["category"] == "numerical_reasoning_failure" and out["probes_correct"]


def test_probes_blame_the_misread_value_not_the_arithmetic():
    probes = [{"given": "80", "expected": "30", "skill": "chart_reading", "correct": False},
              {"given": "20", "expected": "20", "skill": "chart_reading", "correct": True}]
    out = classify_failure(_task(), "60", probes)
    assert out["category"] == "chart_interpretation_failure"
    assert out["probes_correct"] is False


def test_a_misread_table_cell_is_an_ocr_failure():
    probes = [{"given": "3", "expected": "35", "skill": "ocr", "correct": False}]
    assert classify_failure(_task(skill="numerical"), "9", probes)["category"] == "ocr_failure"


def test_skill_tag_is_used_when_there_are_no_probes():
    for skill, cat in [("counting", "counting_failure"),
                       ("spatial", "spatial_reasoning_failure"),
                       ("object_detection", "object_detection_failure"),
                       ("ocr", "ocr_failure")]:
        t = _task(skill=skill, answer="4", answer_type="count")
        assert classify_failure(t, "5")["category"] == cat


def test_empty_and_out_of_range_answers_are_separated():
    assert classify_failure(_task(), "unknown")["category"] == "no_answer"
    t = _task(answer="pune", answer_type="label", options=["pune", "delhi"], skill="chart_reading")
    assert classify_failure(t, "paris")["category"] == "format_failure"


def test_off_by_amount_is_reported():
    t = _task(skill="counting", answer="7", answer_type="count")
    assert "+2" in classify_failure(t, "9")["evidence"]


def test_summary_and_weaknesses():
    rows = [{"template": "a", "skill": "counting", "correct": False,
             "failure": {"category": "counting_failure"}} for _ in range(6)]
    rows += [{"template": "b", "skill": "spatial", "correct": True}]
    s = summarise(rows)
    assert s["counting_failure"]["count"] == 6 and s["counting_failure"]["share"] == 1.0
    w = recurring_weaknesses(rows)
    assert w and w[0]["template"] == "a" and w[0]["error_rate"] == 1.0


def test_break_point_found_and_withheld():
    strong = {"by_level": {1: {"accuracy": 0.95}, 2: {"accuracy": 0.9},
                           3: {"accuracy": 0.6}, 4: {"accuracy": 0.4}}}
    assert break_points(strong)["break_point_level"] == 3
    weak = {"by_level": {1: {"accuracy": 0.2}, 2: {"accuracy": 0.1}}}
    out = break_points(weak)
    assert out["break_point_level"] is None and out["note"]


def test_ladder_separates_blind_from_sighted(tmp_path):
    """The point of the whole benchmark, checked end to end on real images."""
    lt = build_ladder(3, str(tmp_path), kinds=("bar",), per_level=2, levels=[1, 2])
    tasks = [{**x.task, "level": x.level, "difficulty": x.difficulty} for x in lt]
    assert tasks
    records = load_records(str(tmp_path))
    oracle = evaluate(OracleSolver(), tasks, str(tmp_path))
    nul = evaluate(NullSolver(), tasks, str(tmp_path))
    rand = evaluate(RandomSolver(seed=1), tasks, str(tmp_path))
    pixel = evaluate(PixelSolver(records), tasks, str(tmp_path))
    assert oracle["accuracy"] == 1.0            # every task is solvable
    assert nul["accuracy"] == 0.0
    assert pixel["accuracy"] > rand["accuracy"]  # looking beats guessing
    board = compare([nul, rand, pixel, oracle])["leaderboard"]
    # the oracle can only be tied, never beaten: it returns the key itself
    assert board[0]["accuracy"] == 1.0
    assert board[-1]["solver"] == "null"
    assert next(b for b in board if b["solver"] == "oracle")["accuracy"] == 1.0


def test_a_capped_model_run_covers_every_source_kind():
    """Found on a real run: capping the task count silently tested only bar
    and pie charts, so spatial reasoning and object detection went unmeasured
    while the report still looked complete."""
    from vtf.stage78 import pick_across_levels
    tasks = []
    for lv in range(1, 9):
        for kind in ("bar", "pie", "scene"):      # grouped, as they arrive
            for i in range(10):
                tasks.append({"task_id": f"{kind}-{lv}-{i}", "level": lv,
                              "source_kind": kind})
    picked = pick_across_levels(tasks, 48)
    assert len(picked) == 48
    assert {t["source_kind"] for t in picked} == {"bar", "pie", "scene"}
    assert {t["level"] for t in picked} == set(range(1, 9))
    per_kind = {k: sum(1 for t in picked if t["source_kind"] == k)
                for k in ("bar", "pie", "scene")}
    assert min(per_kind.values()) >= 12, per_kind


def test_no_cap_returns_everything():
    from vtf.stage78 import pick_across_levels
    tasks = [{"task_id": str(i), "level": 1, "source_kind": "bar"} for i in range(5)]
    assert pick_across_levels(tasks, None) == tasks
    assert pick_across_levels(tasks, 99) == tasks
