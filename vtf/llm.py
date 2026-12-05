"""Stage 9: run a real vision model against the verified task set.

The model is just another solver. It implements the same one method as the
built-in ladder, so it appears beside null, random, blind_text, pixel and
oracle in the same report, scored the same way.

Three rules this file is built around:

  1. THE MODEL NEVER SEES THE ANSWER KEY. Only the image, the question, and
     the answer format. The key exists solely in the grader.
  2. EVERY REPLY IS CACHED. A rerun costs nothing, so the same report can be
     regenerated without paying for the calls twice.
  3. COST AND LATENCY ARE RECORDED. They come from the provider's own usage
     figures, not from an estimate of ours.

Any OpenAI-compatible endpoint works. OpenRouter is the default because one
key and one adapter reach GPT, Gemini, Claude and Qwen.
"""
import base64
import json
import os
import re
import time
import urllib.error
import urllib.request

from .solvers import Solver

DEFAULT_BASE = "https://openrouter.ai/api/v1"
ENV_KEYS = ("OPENROUTER_API_KEY", "OPENAI_API_KEY", "VTF_API_KEY")
NO_ANSWER = "unknown"


def find_api_key(explicit: str = None) -> str:
    if explicit:
        return explicit
    for name in ENV_KEYS:
        if os.environ.get(name):
            return os.environ[name]
    raise RuntimeError(
        "No API key found. Set one of " + ", ".join(ENV_KEYS) +
        "  (PowerShell:  $env:OPENROUTER_API_KEY = \"sk-or-...\")")


def format_hint(task: dict) -> str:
    """Tell the model exactly what shape the answer must take.

    Options are given when the task has them, so the model is judged on the
    same answer space as the random baseline. Without that the comparison
    would be unfair in the model's disfavour.
    """
    opts = [o for o in task.get("options", []) if o]
    if opts:
        return ("Reply with exactly one of these and nothing else: "
                + ", ".join(sorted(set(opts))) + ".")
    if task.get("answer_type") in ("number", "count"):
        return "Reply with a single number and nothing else. No units, no words."
    return "Reply with a single word and nothing else."


def parse_reply(text: str, task: dict) -> str:
    """Turn a model's prose into the one spelling the grader compares against."""
    if not text:
        return NO_ANSWER
    s = text.strip().splitlines()[-1].strip()
    s = re.sub(r"^[`*_#>\s\"']+|[`*_\s\"'.]+$", "", s).strip().lower()
    if not s:
        return NO_ANSWER

    opts = [o for o in task.get("options", []) if o]
    if opts:
        for o in opts:                       # exact first
            if s == o.lower():
                return o
        hits = [o for o in opts if re.search(rf"\b{re.escape(o.lower())}\b", s)]
        return hits[0] if len(hits) == 1 else NO_ANSWER

    if task.get("answer_type") in ("number", "count"):
        nums = re.findall(r"-?\d+(?:\.\d+)?", s.replace(",", ""))
        if not nums:
            return NO_ANSWER
        v = float(nums[0])
        return str(int(v)) if v.is_integer() else f"{v:g}"
    return s.split()[0] if s.split() else NO_ANSWER


class VisionModelSolver(Solver):
    """A real vision model, behind the same interface as every other solver."""
    sighted = True

    def __init__(self, model: str, api_key: str = None, base_url: str = None,
                 cache_path: str = None, timeout: int = 90, max_retries: int = 4,
                 rpm: int = None, reasoning_effort: str = None, transport=None):
        # Google lists ids as "models/gemini-...", but the chat endpoint wants
        # the bare name. Accept either spelling.
        self.model = model[len("models/"):] if model.startswith("models/") else model
        self.name = "model:" + self.model.split("/")[-1]
        self.base_url = (base_url or os.environ.get("VTF_BASE_URL")
                         or DEFAULT_BASE).rstrip("/")
        self._key = None if transport else find_api_key(api_key)
        self.timeout = timeout
        self.max_retries = max_retries
        # Thinking models burn the output budget on reasoning before they
        # answer, which is slow and pointless for a one-word reply.
        self.reasoning_effort = reasoning_effort
        self.transport = transport          # injected in tests; no network
        # Free tiers cap requests per minute, so pace the calls rather than
        # firing them off and relying on retries to clean up the 429s.
        self.min_interval = 60.0 / rpm if rpm else 0.0
        self._last_call = 0.0
        self.cache_path = cache_path
        self.cache = {}
        if cache_path and os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as f:
                self.cache = json.load(f)
        self.calls = 0
        self.cached_hits = 0
        self.cost_usd = 0.0
        self.tokens = 0
        self.errors = []

    # ------------------------------------------------------------------ io
    def _post(self, payload: dict) -> dict:
        if self.transport is not None:
            return self.transport(payload)
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Authorization": f"Bearer {self._key}",
                     "Content-Type": "application/json",
                     "HTTP-Referer": "https://github.com/visual-task-factory",
                     "X-Title": "Visual Task Factory"},
            method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode())

    def _throttle(self):
        if self.min_interval <= 0:
            return
        wait = self.min_interval - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def _post_with_retries(self, payload: dict) -> dict:
        delay = 2.0
        for attempt in range(self.max_retries):
            try:
                self._throttle()
                return self._post(payload)
            except urllib.error.HTTPError as exc:
                if exc.code in (408, 429, 500, 502, 503, 529) and attempt < self.max_retries - 1:
                    time.sleep(delay)
                    delay *= 2
                    continue
                body = ""
                try:
                    body = exc.read().decode("utf-8", "replace")[:600]
                except Exception:
                    pass
                raise RuntimeError(
                    f"HTTP {exc.code} from {self.base_url}/chat/completions "
                    f"(model {self.model!r}): {body}") from None
            except (urllib.error.URLError, TimeoutError):
                if attempt < self.max_retries - 1:
                    time.sleep(delay)
                    delay *= 2
                    continue
                raise
        raise RuntimeError("unreachable")

    # --------------------------------------------------------------- solve
    def answer(self, task: dict, images_dir: str) -> str:
        key = f"{self.model}|{task['task_id']}|{task['question']}"
        if key in self.cache:
            self.cached_hits += 1
            return self.cache[key]["answer"]

        path = os.path.join(images_dir, task["image"])
        try:
            with open(path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode()
        except OSError as exc:
            self.errors.append(f"{task['task_id']}: {exc}")
            return NO_ANSWER

        # Only the image, the question and the format. Never the answer.
        payload = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 256,
            "messages": [
                {"role": "system",
                 "content": "You answer questions about images. Reply with the "
                            "answer only: no explanation, no units, no punctuation."},
                {"role": "user", "content": [
                    {"type": "image_url",
                     "image_url": {"url": "data:image/png;base64," + b64}},
                    {"type": "text",
                     "text": task["question"] + "\n" + format_hint(task)},
                ]},
            ],
        }
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort

        t0 = time.perf_counter()
        try:
            data = self._post_with_retries(payload)
        except Exception as exc:
            self.errors.append(f"{task['task_id']}: {type(exc).__name__}: {exc}")
            return NO_ANSWER
        ms = (time.perf_counter() - t0) * 1000
        self.calls += 1

        raw = ""
        try:
            raw = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            self.errors.append(f"{task['task_id']}: unexpected response shape")

        usage = data.get("usage") or {}
        self.tokens += int(usage.get("total_tokens") or 0)
        for field in ("cost", "total_cost"):
            if isinstance(usage.get(field), (int, float)):
                self.cost_usd += float(usage[field])
                break

        parsed = parse_reply(raw, task)
        self.cache[key] = {"answer": parsed, "raw": raw[:300],
                           "ms": round(ms, 1), "usage": usage}
        self._flush()
        return parsed

    def _flush(self):
        if not self.cache_path:
            return
        os.makedirs(os.path.dirname(self.cache_path) or ".", exist_ok=True)
        tmp = self.cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.cache, f, indent=1)
        os.replace(tmp, self.cache_path)

    def stats(self) -> dict:
        return {"model": self.model, "api_calls": self.calls,
                "cache_hits": self.cached_hits, "tokens": self.tokens,
                "cost_usd": round(self.cost_usd, 4),
                "errors": self.errors[:10], "error_count": len(self.errors)}


def list_models(api_key: str = None, base_url: str = None, timeout: int = 30) -> list:
    """Model ids this key can actually reach, from the provider's /models."""
    base = (base_url or os.environ.get("VTF_BASE_URL") or DEFAULT_BASE).rstrip("/")
    req = urllib.request.Request(
        base + "/models",
        headers={"Authorization": "Bearer " + find_api_key(api_key)})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode())
    return sorted(m.get("id", "") for m in (data.get("data") or []))


def ping(model: str, api_key: str = None, base_url: str = None,
         work_dir: str = None, reasoning_effort: str = None) -> dict:
    """Send exactly one image and one question, and report what came back.

    This exists so a key, a model name or a base URL can be checked in two
    seconds, instead of finding out part-way through a full run.
    """
    import tempfile

    from .questions import tasks_for_record
    from .render import generate_chart

    work_dir = work_dir or tempfile.mkdtemp(prefix="vtf-ping-")
    rec = generate_chart(1, "bar", 0, work_dir, factors={"n_elements": 4,
                                                         "value_labels": True})
    task = [t for t in tasks_for_record(rec) if t.template == "bar_tallest"][0].to_dict()

    solver = VisionModelSolver(model, api_key=api_key, base_url=base_url,
                               reasoning_effort=reasoning_effort)
    t0 = time.perf_counter()
    got = solver.answer(task, work_dir)
    ms = round((time.perf_counter() - t0) * 1000)

    cached = solver.cache.get(f"{model}|{task['task_id']}|{task['question']}", {})
    return {"model": model, "base_url": solver.base_url,
            "question": task["question"], "expected": task["answer"],
            "raw_reply": cached.get("raw", ""), "parsed": got,
            "correct": got == task["answer"], "ms": ms,
            "stats": solver.stats(), "image": os.path.join(work_dir, rec["image"])}
