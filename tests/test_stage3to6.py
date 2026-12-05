"""Tests for stages 3 to 6.

The important ones are the NEGATIVE CONTROLS: we deliberately corrupt the data
so it no longer matches the image, and check that the verifier and the fairness
gates actually reject it. A checker that only ever says "fine" proves nothing.
"""
import copy

import pytest

from vtf.fairness import apply_gates, blind_report, per_task_gates
from vtf.questions import Task, tasks_for_record
from vtf.render import generate_chart
from vtf.scenes import COLORS, SHAPES, generate_scene, make_scene
from vtf.verify import load_rgb, verify_record


# ------------------------------------------------------------------ stage 3
def test_scene_is_repeatable():
    assert make_scene(42, 0).to_dict() == make_scene(42, 0).to_dict()


def test_scenes_never_overlap():
    for seed in range(60):
        s = make_scene(seed, 0)
        for i, a in enumerate(s.objects):
            for b in s.objects[i + 1:]:
                assert not (abs(a.cx - b.cx) < a.radius + b.radius
                            and abs(a.cy - b.cy) < a.radius + b.radius)


def test_scene_values_are_valid():
    for seed in range(40):
        for o in make_scene(seed, 0).objects:
            assert o.color in COLORS and o.shape in SHAPES and o.radius > 0


# ------------------------------------------------------------------ stage 4
def _all_tasks(tmp_path):
    recs = [generate_chart(5, k, 0, str(tmp_path)) for k in ("bar", "line", "pie", "table")]
    recs.append(generate_scene(5, 0, str(tmp_path)))
    return [t for r in recs for t in tasks_for_record(r)]


def test_every_task_has_a_known_skill(tmp_path):
    from vtf.questions import SKILLS
    tasks = _all_tasks(tmp_path)
    assert tasks
    for t in tasks:
        assert t.skill in SKILLS
        assert t.answer != ""


def test_probes_combine_into_the_answer(tmp_path):
    checked = 0
    for t in _all_tasks(tmp_path):
        if t.probes and t.answer_type == "number":
            a, b = (float(p["answer"]) for p in t.probes)
            assert abs(abs(a - b) - float(t.answer)) < 1e-9 \
                or abs(a + b - float(t.answer)) < 1e-9
            checked += 1
    assert checked >= 3


def test_answers_match_the_source_data(tmp_path):
    rec = generate_chart(11, "bar", 0, str(tmp_path))
    pair = dict(zip(rec["data"]["labels"], rec["data"]["series"]["value"]))
    by_template = {t.template: t for t in tasks_for_record(rec)}
    assert by_template["bar_tallest"].answer == max(pair, key=pair.get).lower()
    assert by_template["bar_count"].answer == str(len(pair))


# ------------------------------------------- stage 5, including the controls
def test_verifier_accepts_an_untouched_chart(tmp_path):
    rec = generate_chart(3, "bar", 0, str(tmp_path))
    assert verify_record(rec, str(tmp_path))["ok"]


def test_verifier_rejects_swapped_bar_values(tmp_path):
    """NEGATIVE CONTROL: the data now disagrees with the drawn image."""
    rec = generate_chart(3, "bar", 0, str(tmp_path))
    bad = copy.deepcopy(rec)
    v = bad["data"]["series"]["value"]
    hi, lo = v.index(max(v)), v.index(min(v))
    v[hi], v[lo] = v[lo], v[hi]
    res = verify_record(bad, str(tmp_path))
    assert not res["ok"] and "tallest" in res["why"]


def test_verifier_rejects_inflated_pie_slice(tmp_path):
    """NEGATIVE CONTROL: a slice claims a share the picture does not show."""
    rec = generate_chart(4, "pie", 0, str(tmp_path))
    bad = copy.deepcopy(rec)
    share = bad["data"]["series"]["share"]
    i = share.index(min(share))
    share[i] = share[i] + 25
    assert not verify_record(bad, str(tmp_path))["ok"]


def test_verifier_rejects_wrong_shape_in_scene(tmp_path):
    """NEGATIVE CONTROL: the record claims a shape the image does not contain."""
    rec = generate_scene(9, 0, str(tmp_path))
    bad = copy.deepcopy(rec)
    obj = bad["data"]["objects"][0]
    obj["shape"] = "square" if obj["shape"] != "square" else "circle"
    assert not verify_record(bad, str(tmp_path))["ok"]


def test_verifier_rejects_missing_object(tmp_path):
    """NEGATIVE CONTROL: the record claims an object that was never drawn."""
    rec = generate_scene(9, 1, str(tmp_path))
    bad = copy.deepcopy(rec)
    first = bad["data"]["objects"][0]
    bad["data"]["objects"].append({**first, "obj_id": 99, "cx": 600, "cy": 400})
    assert not verify_record(bad, str(tmp_path))["ok"]


def test_measurements_are_repeatable(tmp_path):
    rec = generate_chart(6, "pie", 0, str(tmp_path))
    a = verify_record(rec, str(tmp_path))
    b = verify_record(rec, str(tmp_path))
    assert a["measured_shares"] == b["measured_shares"]


# ------------------------------------------------------------------ stage 6
def _task(**kw):
    base = dict(task_id="t", source_id="s", source_kind="bar", image="i.png",
                question="Which bar is the tallest?", answer="delhi",
                answer_type="label", skill="chart_reading", template="bar_tallest",
                probes=[], options=["delhi", "pune"], meta={})
    base.update(kw)
    return Task(**base)


def test_gate_rejects_unverified_source():
    ok, code, _ = per_task_gates(_task(), verified=False, verify_code="image_data_mismatch")
    assert not ok and code == "source_image_data_mismatch"


def test_gate_rejects_answer_given_away_in_the_question():
    t = _task(question="Is delhi the tallest bar?", options=["delhi"])
    ok, code, _ = per_task_gates(t, verified=True)
    assert not ok and code in ("answer_in_question", "single_option")


def test_gate_rejects_numeric_answer_shown_in_the_question():
    t = _task(question="Is the value 42 the largest?", answer="42",
              answer_type="number", options=[])
    ok, code, _ = per_task_gates(t, verified=True)
    assert not ok and code == "answer_in_question"


def test_gate_rejects_inconsistent_probes():
    t = _task(answer="10", answer_type="number", options=[],
              question="What is the difference between A and B?",
              probes=[{"question": "A", "answer": "5", "skill": "chart_reading"},
                      {"question": "B", "answer": "6", "skill": "chart_reading"}])
    ok, code, _ = per_task_gates(t, verified=True)
    assert not ok and code == "probe_inconsistent"


def test_gate_accepts_a_sound_task():
    ok, code, _ = per_task_gates(_task(), verified=True)
    assert ok and code == ""


def test_blind_gate_flags_a_template_with_one_repeated_answer():
    """NEGATIVE CONTROL: every answer is 'two', so no image is needed."""
    tasks = [_task(task_id=f"t{i}", answer="two", options=["two", "three"],
                   template="degenerate") for i in range(25)]
    rep = blind_report(tasks)["degenerate"]
    assert rep["leaks"] and rep["worst_blind_accuracy"] >= 0.9


def test_blind_gate_does_not_judge_a_tiny_template():
    tasks = [_task(task_id=f"t{i}", answer="two", template="tiny") for i in range(4)]
    assert blind_report(tasks)["tiny"]["leaks"] is False


def test_apply_gates_reports_a_funnel():
    good = [_task(task_id=f"g{i}", answer=a, options=["a", "b", "c", "d"],
                  template="varied") for i, a in enumerate("abcd" * 6)]
    verify = {"s": {"ok": True, "code": "ok"}}
    out = apply_gates(good, verify)
    assert out["funnel"]["candidates"] == len(good)
    assert out["funnel"]["kept"] + len(out["rejected"]) == len(good)


def test_manifest_is_byte_identical_for_the_same_seed(tmp_path):
    """The manifest identifies a run, so it must not carry wall-clock timings."""
    import hashlib
    from vtf.pipeline import build
    a = tmp_path / "a"
    b = tmp_path / "b"
    build(31, per_kind=1, scenes=1, out_dir=str(a))
    build(31, per_kind=1, scenes=1, out_dir=str(b))
    digest = lambda p: hashlib.sha256((p / "manifest.json").read_bytes()).hexdigest()
    assert digest(a) == digest(b)
    assert "timing" not in (a / "manifest.json").read_text()


def test_a_clipped_ocr_reading_is_not_called_an_image_mismatch():
    """OCR dropping a digit must not be reported as a wrong image.

    Found on a real run: every OCR mode read the cell "11" as "1". Agreement
    between modes looked like proof the image was wrong; it was not.
    """
    from vtf.verify import looks_truncated
    assert looks_truncated("1", "11")        # leading digit kept
    assert looks_truncated("4", "44")
    assert looks_truncated("7", "17")        # trailing digit kept
    assert not looks_truncated("23", "11")   # unrelated: a real mismatch
    assert not looks_truncated("11", "11")   # identical is not truncation
    assert not looks_truncated("", "11")
