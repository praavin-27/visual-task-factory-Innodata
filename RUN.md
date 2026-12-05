# How to run it and see the output

Windows uses `python`; macOS and Linux use `python3`. Everything below assumes
you are **inside the `visual_task_factory` folder** (the one containing `vtf`).

## 1. One-time setup

    python -m venv .venv
    .venv\Scripts\activate          # Windows
    # source .venv/bin/activate     # macOS / Linux
    pip install -r requirements.txt

Check it worked:

    python -m pytest -q              # expect: 51 passed
    python -m vtf status             # shows which stages are built

### Tesseract (optional, but do it)

Table verification reads each cell out of the image with OCR. Without Tesseract
the pipeline still runs, and table tasks are rejected with the reason
"Tesseract OCR is not installed" instead of being checked.

- Windows: install the UB Mannheim Tesseract build, then add its folder to PATH
- macOS: `brew install tesseract`
- Ubuntu: `sudo apt install tesseract-ocr`

Check: `tesseract --version`

## 2. The four things to run, in order

### a. The idea, in four lines (instant)

    python -m vtf demo --seed 42

Prints the hidden data, the question and the answer key. Run it twice: the
output is identical. Change `--seed 7` and everything changes.

### b. Sample images (about 5 seconds)

    python -m vtf charts --seed 42 --per-kind 3 --out out/charts

**Then open `out/charts/gallery.html` in your browser.** 12 charts with the
hidden data printed under each one.

### c. The full pipeline: generate, verify, ask, gate (about 60 seconds)

    python -m vtf build --seed 42 --per-kind 24 --scenes 30 --out out/tasks

**Then open `out/tasks/report.html`.** This is the stage 2-6 evidence: the
rejection funnel, the independent verification rates, the blind-solver table
and sample tasks.

It also writes, in `out/tasks/`:

| File | What is in it |
|---|---|
| `tasks.json` | every task that passed all the gates |
| `rejected.json` | every rejected candidate, with the reason |
| `verification.json` | the pixel measurements for each image |
| `blind_report.json` | how well blind solvers did per template |
| `images/` | the PNGs, each with a JSON record beside it |

### d. The solver ladder and failure map (about 60 seconds)

    python -m vtf ladder --seed 42 --per-level 2 --out out/stage78

**Then open `out/stage78/report.html`.** Difficulty levels, the solver
leaderboard, the break-point map, the six failure types, the twin pairs and
the adaptive runs. Raw numbers are in `out/stage78/stage78.json`.

On macOS or Linux you can use `make demo`, `make charts`, `make build`,
`make ladder`, `make test` instead. Windows usually has no `make`.

## 3. Proving it is repeatable

Run the same seed into two different folders and compare:

    python -m vtf build --seed 42 --out out/run_a --no-report
    python -m vtf build --seed 42 --out out/run_b --no-report

Windows:

    fc /b out\run_a\tasks.json out\run_b\tasks.json

macOS / Linux:

    diff -r out/run_a out/run_b && echo IDENTICAL

Then run `--seed 43` and confirm you get a different task set.

## 4. If something goes wrong

| Message | Cause and fix |
|---|---|
| `No module named vtf` | You are in the wrong folder. `cd` into the folder that contains `vtf`. |
| `No module named matplotlib` (or numpy, PIL, pytest) | `pip install -r requirements.txt` |
| `Tesseract OCR is not installed` in the report | Expected without Tesseract. Install it, or ignore it: every other check still runs. |
| `make: command not found` | Windows has no `make`. Use the `python -m vtf ...` commands. |
| Image hashes differ from mine | Your matplotlib version draws very slightly differently. The **data and answers** are still identical, which is what repeatability means here. |

## 5. What is not built yet

Stages 9 to 12: the real multi-model run (needs an API key), the break-point
analysis across models, the merged dashboard, and the README and submission
deck. Nothing above involves an AI model: the solvers are built in, and they
exist to prove the benchmark can tell looking from guessing.

## Stage 9: running a real vision model

Track 2 asks for "findings on model strengths and weaknesses", so one real
model run is required. The model is just another solver on the same ladder.

### 1. Get a key, free

Both of these need no credit card and both accept images.

**Google AI Studio (recommended).** Best vision quality of the free options.
https://aistudio.google.com -> Get API key.

Verified working on 5 Dec 2026 with `gemini-3.5-flash-lite`. Note that
`gemini-2.5-flash` is retired for new keys: the API returns a 404 naming its
replacement, which `vtf ping --raw` will show you.

    $env:VTF_API_KEY  = "your-gemini-key"
    $env:VTF_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

**Groq.** Looser daily limits (about 1,000 requests a day), slightly weaker
vision models. https://console.groq.com -> API Keys.

    $env:VTF_API_KEY  = "gsk_your-groq-key"
    $env:VTF_BASE_URL = "https://api.groq.com/openai/v1"

Avoid OpenRouter's `:free` models for this: the cap is about 50 requests a
day across the whole account, which one run would exhaust. OpenRouter's paid
models are fine and cost a few cents.

Check the variable is set:  `echo $env:VTF_API_KEY`

### 2. Check the setup in two seconds

    python -m vtf ping --model gemini-3.5-flash-lite --reasoning-effort low --raw

It draws one bar chart, asks one question, and prints the raw reply:

    POST       https://generativelanguage.googleapis.com/v1beta/openai/chat/completions
    model      gemini-3.5-flash-lite
    question   Which bar is the tallest?
    expected   peach
    raw reply  'peach'
    parsed     peach
    correct    True   (1426 ms)

`--raw` prints the request URL and, on failure, the provider's own error
message. That message is almost always the diagnosis: a retired model, a
rejected argument, a bad key.

If the model name is rejected, ask the key what it can reach:

    python -m vtf ping --list

### 3. Run, paced to stay inside the free tier

Gemini (these exact settings are known to work):

    python -m vtf ladder --seed 42 --per-level 2 --model gemini-3.5-flash-lite --reasoning-effort low --model-limit 160 --rpm 15 --out out/stage78

`--reasoning-effort low` matters more than anything else here. Gemini 3.x are
thinking models, and "which bar is the tallest" needs no reasoning at all.
Measured on one call, same model, same image:

    full gemini-3.5-flash, thinking on     23,329 ms
    gemini-3.5-flash-lite, no setting       4,698 ms
    gemini-3.5-flash-lite, effort "low"     1,426 ms

The value `none` is rejected by this endpoint with a 400; use `low`.

Groq:

    python -m vtf ladder --seed 42 --per-level 2 --model meta-llama/llama-4-scout-17b-16e-instruct --model-limit 80 --rpm 25 --out out/stage78

`--rpm` paces the calls so you do not trip the per-minute limit. `--model-limit`
caps how many tasks the model is asked, spread evenly across the eight
difficulty levels so the result stays comparable with the baselines.

Budget for more calls than tasks: a wrong answer on a composite question also
triggers its two diagnostic probes. 80 tasks is usually 100 to 150 calls.

Start with `--model-limit 10` to confirm the connection works before
committing your daily quota.

`--model-limit 120` caps how many tasks the model is asked, spread evenly
across the eight difficulty levels so the result is still comparable with the
baselines. Leave it off to use all 282.

Add `--model` again for a second or third model on the same provider:

    --model gemini-3.5-flash-lite --model gemini-3.6-flash

Because replies are cached, adding a model later only pays for that model,
and raising `--model-limit` later only pays for the new tasks.

Comparing models across two providers means two runs with different
`VTF_BASE_URL` and `VTF_API_KEY` values, into the same `--out` folder.

### 4. Open the report

    start out\stage78\report.html

The model appears in the leaderboard beside null, random, blind_text, pixel
and oracle, with its own break-point chart, failure-type table and twin score.

### What it costs

Nothing, on either free tier above. On a paid model, roughly 1 to 3 US
dollars for a few hundred image queries. Every reply is
cached in `out/stage78/llm_cache/`, so re-running or regenerating the report
costs nothing. Delete that folder to force fresh calls.

### What the model is and is not told

It receives the image, the question, and the answer format. For a task with a
fixed answer set it is given the whole set, the same one the random baseline
draws from, so the comparison is fair. It never receives the answer key, the
skill tag or the diagnostic probes. Tests enforce this.
