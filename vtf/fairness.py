"""Stage 6: throw out tasks that are unfair or that give their answer away.

Two kinds of check.

PER TASK  - cheap rules applied to one task at a time: was the image verified,
            is the answer visible in the question text, is the winner unique,
            do the diagnostic probes actually combine into the main answer.

BLIND     - solvers that never see the image. They read the question text only.
            If one of them can answer a whole template well above chance, that
            template leaks: a model could score on it without looking at the
            picture, so every task from that template is rejected.

This is the part that lets us claim the benchmark measures seeing, and not
guessing from wording or from a lopsided answer distribution.
"""
import re
from collections import Counter, defaultdict

BLIND_LIMIT = 0.50        # a template a blind solver beats this often is rejected
MARGIN_OVER_CHANCE = 0.20  # ...or that it beats random guessing by this much
MIN_SAMPLE = 20           # below this, blind accuracy is noise, not evidence


# ----------------------------------------------------------- per-task gates
def _probe_consistent(task) -> bool:
    """The probes must really add up to the main answer."""
    if not task.probes or task.answer_type != "number":
        return True
    try:
        nums = [float(p["answer"]) for p in task.probes]
        target = float(task.answer)
    except (ValueError, KeyError):
        return False
    if len(nums) != 2:
        return True
    return any(abs(c - target) < 1e-9 for c in (abs(nums[0] - nums[1]), nums[0] + nums[1]))


def per_task_gates(task, verified: bool, verify_code: str = "") -> tuple:
    """Return (passed, reason_code, detail)."""
    if not verified:
        return False, f"source_{verify_code or 'unverified'}", "the image did not match its data"

    q = task.question.lower()
    if task.answer_type in ("label", "color", "shape"):
        # the answer must not be sitting in the question as the only candidate
        mentioned = [o for o in task.options if o and o in q]
        if task.answer in q and len(mentioned) < 2:
            return False, "answer_in_question", f"the answer {task.answer!r} appears in the question"
        if task.options and len(set(task.options)) < 2:
            return False, "single_option", "fewer than two possible answers"

    if task.answer_type in ("count", "number") and task.answer.lstrip("-").isdigit():
        if int(task.answer) in [int(n) for n in re.findall(r"\b\d+\b", q)]:
            return False, "answer_in_question", "the numeric answer appears in the question"

    if not _probe_consistent(task):
        return False, "probe_inconsistent", "the diagnostic probes do not combine into the answer"

    return True, "", ""


# --------------------------------------------------------------- blind solvers
def blind_first_mentioned(task, _stats):
    """Answer with the first capitalised word in the question, a common shortcut."""
    words = re.findall(r"\b[A-Z][a-z]+\b", task.question)
    return words[0].lower() if words else None


def blind_majority(task, stats):
    """Answer with whatever is most often correct for this template.

    Scored leave-one-out: this task's own answer is removed from the tally
    first, otherwise the solver is being graded on data it just memorised and
    small templates look leaky when they are not.
    """
    c = stats["answers_by_template"].get(task.template)
    if not c:
        return None
    pool = Counter(c)
    pool[task.answer] -= 1
    if pool[task.answer] <= 0:
        del pool[task.answer]
    return pool.most_common(1)[0][0] if pool else None


def blind_small_count(task, _stats):
    """Counting questions usually have small answers; guess the commonest."""
    return "3" if task.answer_type == "count" else None


BLIND_SOLVERS = {
    "first_mentioned": blind_first_mentioned,
    "majority_answer": blind_majority,
    "small_count": blind_small_count,
}


def corpus_stats(tasks) -> dict:
    by_t = defaultdict(Counter)
    for t in tasks:
        by_t[t.template][t.answer] += 1
    return {"answers_by_template": by_t}


def chance_level(tasks) -> float:
    """Random guessing over this template's own answer space."""
    seen = {t.answer for t in tasks}
    vals = []
    for t in tasks:
        n = len(set(t.options)) if t.options else len(seen)
        vals.append(1.0 / max(n, 1))
    return sum(vals) / len(vals) if vals else 0.0


def blind_report(tasks) -> dict:
    """How well each blind solver does on each template."""
    stats = corpus_stats(tasks)
    by_template = defaultdict(list)
    for t in tasks:
        by_template[t.template].append(t)

    report = {}
    for template, group in sorted(by_template.items()):
        entry = {"n": len(group), "chance": round(chance_level(group), 3), "solvers": {}}
        worst = 0.0
        for name, fn in BLIND_SOLVERS.items():
            hits = sum(1 for t in group if fn(t, stats) == t.answer)
            acc = hits / len(group)
            entry["solvers"][name] = round(acc, 3)
            worst = max(worst, acc)
        entry["worst_blind_accuracy"] = round(worst, 3)
        if len(group) < MIN_SAMPLE:
            entry["leaks"] = False
            entry["verdict"] = f"not judged: only {len(group)} tasks, need {MIN_SAMPLE}"
        else:
            entry["leaks"] = bool(worst >= BLIND_LIMIT
                                  or worst - entry["chance"] >= MARGIN_OVER_CHANCE)
            entry["verdict"] = "leaks" if entry["leaks"] else "no leak"
        report[template] = entry
    return report


# -------------------------------------------------------------------- driver
def apply_gates(tasks, verify_by_source: dict) -> dict:
    """Run every gate and return kept tasks, rejections and the funnel."""
    kept, rejected = [], []
    funnel = Counter()
    funnel["candidates"] = len(tasks)

    survivors = []
    for t in tasks:
        v = verify_by_source.get(t.source_id, {})
        ok, code, detail = per_task_gates(t, bool(v.get("ok")), v.get("code", ""))
        if ok:
            survivors.append(t)
        else:
            rejected.append({"task_id": t.task_id, "template": t.template,
                             "reason": code, "detail": detail})
            funnel[code] += 1

    # blind controls need the surviving population to judge a template fairly
    report = blind_report(survivors)
    for t in survivors:
        if report[t.template]["leaks"]:
            rejected.append({"task_id": t.task_id, "template": t.template,
                             "reason": "blind_solvable",
                             "detail": f"a blind solver scores "
                                       f"{report[t.template]['worst_blind_accuracy']:.0%} "
                                       f"on template {t.template}"})
            funnel["blind_solvable"] += 1
        else:
            kept.append(t)

    funnel["kept"] = len(kept)
    return {"kept": kept, "rejected": rejected,
            "funnel": dict(funnel), "blind_report": report}
