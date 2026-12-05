"""Tests for the vision-model adapter, with no network and no API key.

A fake transport stands in for the provider, so every path is exercised here:
answer parsing, the cache, cost and latency accounting, retries, and the one
rule that matters most — the answer key must never leave this machine.
"""
import json

import pytest

from vtf.llm import VisionModelSolver, format_hint, parse_reply
from vtf.render import generate_chart


def reply(text, cost=0.0012, tokens=180):
    return {"choices": [{"message": {"content": text}}],
            "usage": {"total_tokens": tokens, "cost": cost}}


def task(**kw):
    base = dict(task_id="t1", source_id="bar-s5-000", source_kind="bar",
                image="bar-s5-000.png", question="Which bar is the tallest?",
                answer="delhi", answer_type="label", skill="chart_reading",
                template="bar_tallest", probes=[], options=["delhi", "pune"],
                meta={})
    base.update(kw)
    return base


# ------------------------------------------------------------- parsing
@pytest.mark.parametrize("text,expected", [
    ("Delhi", "delhi"),
    ("  delhi.  ", "delhi"),
    ("**Delhi**", "delhi"),
    ("The tallest bar is Delhi", "delhi"),
    ("Let me think.\nDelhi", "delhi"),
    ("Paris", "unknown"),            # not in the option set
    ("Delhi or Pune", "unknown"),    # ambiguous, so no credit
    ("", "unknown"),
])
def test_label_replies_are_parsed(text, expected):
    assert parse_reply(text, task()) == expected


@pytest.mark.parametrize("text,expected", [
    ("42", "42"),
    ("The value is 42.", "42"),
    ("42 thousand", "42"),
    ("1,234", "1234"),
    ("about 7", "7"),
    ("no idea", "unknown"),
])
def test_number_replies_are_parsed(text, expected):
    t = task(answer="42", answer_type="number", options=[])
    assert parse_reply(text, t) == expected


def test_format_hint_matches_the_answer_type():
    assert "exactly one of" in format_hint(task())
    assert "single number" in format_hint(task(answer_type="count", options=[]))
    assert "single word" in format_hint(task(answer_type="color", options=[]))


# ------------------------------------------------------- the safety rule
def test_a_free_answer_is_never_sent(tmp_path):
    """For a task with no option list, the key must not appear at all."""
    generate_chart(5, "bar", 0, str(tmp_path))
    sent = []
    s = VisionModelSolver("test/model",
                          transport=lambda p: (sent.append(p), reply("7"))[1])
    s.answer(task(answer="4273", answer_type="number", options=[],
                  question="What is the value of the bar labelled Delhi?"),
             str(tmp_path))
    assert "4273" not in json.dumps(sent[0]), "the answer key reached the provider"


def test_options_are_sent_whole_so_the_answer_is_not_singled_out(tmp_path):
    """Sending the candidate set is multiple choice, not a leak — but only
    while every candidate goes. Sending just the right one would be a leak,
    and would silently inflate every score."""
    generate_chart(5, "bar", 0, str(tmp_path))
    sent = []
    s = VisionModelSolver("test/model",
                          transport=lambda p: (sent.append(p), reply("Delhi"))[1])
    s.answer(task(), str(tmp_path))
    prompt = sent[0]["messages"][1]["content"][1]["text"].lower()
    assert "delhi" in prompt and "pune" in prompt
    assert prompt.startswith("which bar is the tallest?")
    assert "correct" not in prompt and "answer is" not in prompt
    assert sent[0]["temperature"] == 0


def test_nothing_in_the_payload_is_labelled_as_the_answer(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))
    sent = []
    s = VisionModelSolver("test/model",
                          transport=lambda p: (sent.append(p), reply("Delhi"))[1])
    s.answer(task(), str(tmp_path))
    for forbidden in ('"answer"', '"skill"', '"template"', '"meta"', '"probes"'):
        assert forbidden not in json.dumps(sent[0])


def test_the_image_is_sent_as_a_data_url(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))
    sent = []
    s = VisionModelSolver("test/model",
                          transport=lambda p: (sent.append(p), reply("Pune"))[1])
    assert s.answer(task(), str(tmp_path)) == "pune"
    url = sent[0]["messages"][1]["content"][0]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,") and len(url) > 2000


# -------------------------------------------------------------- caching
def test_a_repeat_question_is_served_from_cache(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))
    calls = []
    s = VisionModelSolver("test/model", cache_path=str(tmp_path / "c.json"),
                          transport=lambda p: (calls.append(1), reply("Delhi"))[1])
    s.answer(task(), str(tmp_path))
    s.answer(task(), str(tmp_path))
    assert len(calls) == 1 and s.calls == 1 and s.cached_hits == 1


def test_the_cache_survives_a_restart(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))
    cache = str(tmp_path / "c.json")
    first = VisionModelSolver("test/model", cache_path=cache,
                              transport=lambda p: reply("Delhi"))
    first.answer(task(), str(tmp_path))

    def must_not_be_called(_p):
        raise AssertionError("a cached answer was paid for twice")

    second = VisionModelSolver("test/model", cache_path=cache,
                               transport=must_not_be_called)
    assert second.answer(task(), str(tmp_path)) == "delhi"


# ------------------------------------------------------ cost and errors
def test_cost_and_tokens_come_from_the_provider(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))
    s = VisionModelSolver("test/model",
                          transport=lambda p: reply("Delhi", cost=0.002, tokens=150))
    s.answer(task(), str(tmp_path))
    s.answer(task(task_id="t2"), str(tmp_path))
    st = s.stats()
    assert st["cost_usd"] == 0.004 and st["tokens"] == 300 and st["api_calls"] == 2


def test_a_failing_call_returns_no_answer_instead_of_crashing(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))

    def boom(_p):
        raise RuntimeError("provider exploded")

    s = VisionModelSolver("test/model", max_retries=1, transport=boom)
    assert s.answer(task(), str(tmp_path)) == "unknown"
    assert s.stats()["error_count"] == 1


def test_a_missing_image_is_handled(tmp_path):
    s = VisionModelSolver("test/model", transport=lambda p: reply("Delhi"))
    assert s.answer(task(image="nope.png"), str(tmp_path)) == "unknown"


def test_it_grades_like_any_other_solver(tmp_path):
    """End to end through the normal evaluator, so the model is comparable."""
    from vtf.evaluate import evaluate
    generate_chart(5, "bar", 0, str(tmp_path))
    tasks = [task(), task(task_id="t2", answer="pune")]
    s = VisionModelSolver("test/model", transport=lambda p: reply("Delhi"))
    res = evaluate(s, tasks, str(tmp_path))
    assert res["n"] == 2 and res["accuracy"] == 0.5
    assert res["sighted"] is True
    wrong = [r for r in res["rows"] if not r["correct"]][0]
    assert wrong["failure"]["category"] == "chart_interpretation_failure"


def test_requests_are_paced_when_a_rate_limit_is_set(tmp_path, monkeypatch):
    """Free tiers cap requests per minute; the adapter must pace itself."""
    generate_chart(5, "bar", 0, str(tmp_path))
    slept = []
    monkeypatch.setattr("vtf.llm.time.sleep", lambda s: slept.append(s))
    s = VisionModelSolver("test/model", rpm=30, transport=lambda p: reply("Delhi"))
    for i in range(3):
        s.answer(task(task_id=f"t{i}"), str(tmp_path))
    assert slept, "no pacing happened"
    assert all(x <= 2.0 for x in slept), "paced far longer than 60/30 seconds"


def test_no_pacing_when_no_rate_limit_is_set(tmp_path, monkeypatch):
    generate_chart(5, "bar", 0, str(tmp_path))
    slept = []
    monkeypatch.setattr("vtf.llm.time.sleep", lambda s: slept.append(s))
    s = VisionModelSolver("test/model", transport=lambda p: reply("Delhi"))
    for i in range(3):
        s.answer(task(task_id=f"t{i}"), str(tmp_path))
    assert slept == []


def test_ping_reports_a_correct_answer(tmp_path, monkeypatch):
    """The smoke test must actually exercise a real task end to end."""
    import vtf.llm as llm
    seen = {}

    class FakeSolver(llm.VisionModelSolver):
        def __init__(self, model, **kw):
            kw.pop("transport", None)
            super().__init__(model, transport=self._fake, **kw)

        def _fake(self, payload):
            seen["prompt"] = payload["messages"][1]["content"][1]["text"]
            opts = seen["prompt"].split("nothing else:")[1].strip(" .\n").split(", ")
            return reply(opts[0])

    monkeypatch.setattr(llm, "VisionModelSolver", FakeSolver)
    r = llm.ping("fake/model", work_dir=str(tmp_path))
    assert r["question"].startswith("Which bar")
    assert r["parsed"] and r["parsed"] != "unknown"
    assert "Which bar is the tallest?" in seen["prompt"]
    assert r["stats"]["error_count"] == 0


def test_a_models_prefixed_id_is_accepted():
    """Google's own /models listing returns "models/gemini-...", but the chat
    endpoint wants the bare name. Found by running against a real key."""
    s = VisionModelSolver("models/gemini-2.5-flash", transport=lambda p: reply("x"))
    assert s.model == "gemini-2.5-flash"
    assert s.name == "model:gemini-2.5-flash"


def test_an_http_error_reports_the_providers_own_message(tmp_path):
    """A bare status code is not a diagnosis. The body usually names the cause."""
    import io
    import urllib.error
    generate_chart(5, "bar", 0, str(tmp_path))

    def boom(_payload):
        raise urllib.error.HTTPError(
            "http://x/chat/completions", 404, "Not Found", {},
            io.BytesIO(b'{"error":{"message":"model not found"}}'))

    s = VisionModelSolver("test/model", max_retries=1, transport=boom)
    assert s.answer(task(), str(tmp_path)) == "unknown"
    assert "model not found" in s.stats()["errors"][0]
    assert "HTTP 404" in s.stats()["errors"][0]


def test_the_output_budget_leaves_room_for_a_thinking_model(tmp_path):
    generate_chart(5, "bar", 0, str(tmp_path))
    sent = []
    s = VisionModelSolver("test/model",
                          transport=lambda p: (sent.append(p), reply("Delhi"))[1])
    s.answer(task(), str(tmp_path))
    assert sent[0]["max_tokens"] >= 128


def test_reasoning_effort_is_sent_only_when_asked_for(tmp_path):
    """Thinking costs 20+ seconds a call on a question needing one word."""
    generate_chart(5, "bar", 0, str(tmp_path))
    sent = []
    cap = lambda p: (sent.append(p), reply("Delhi"))[1]  # noqa: E731

    plain = VisionModelSolver("test/model", transport=cap)
    plain.answer(task(), str(tmp_path))
    assert "reasoning_effort" not in sent[0]

    quick = VisionModelSolver("test/model", reasoning_effort="none", transport=cap)
    quick.answer(task(task_id="t2"), str(tmp_path))
    assert sent[1]["reasoning_effort"] == "none"
