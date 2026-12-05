# Visual Task Factory

**Innodata AI Hackathon — Track 2: Visual Problem & Model Evaluation**
Team Chernyx · Team leader: Earnest Paul S J

A system that generates visual tasks with answers it can **prove** are correct,
throws away any task that is unfair, and then reports exactly where a
multimodal model stops being reliable.

```
python -m vtf demo --seed 42
python -m vtf build  --seed 42 --out out/tasks      # generate, verify, gate
python -m vtf ladder --seed 42 --out out/stage78    # score solvers and models
```

Full setup, including Windows and the API key, is in `SETUP_WINDOWS.md` and
`RUN.md`.

---

## The idea in one paragraph

We invent the data first, draw a chart or a scene from it, and compute the
question's answer from that same data — never by reading the picture. The
answer is therefore correct by construction. Each task then has to survive a
gauntlet: the image is re-measured from its pixels by separate code, and any
question a solver can answer **without seeing the image** is rejected
automatically. What ships is an unlimited supply of leak-proof visual tasks
with provably correct answers.

```
seed 42
  -> data          Grape 92, Apple 13, Banana 35, Mango 49
  -> image         a bar chart drawn from exactly those numbers
  -> question      "Which bar is the tallest?"   answer: Grape   (from max(), no image)
  -> VERIFY        measure the bars in the PNG; the tallest must be bar 1
  -> GATE          reject ties, unreadable labels, anything answerable blind
  -> SCORE         solvers from blind guessing to a real vision model
  -> REPORT        where each one breaks, and what kind of mistake it makes
```

## How this maps to Track 2

| Track 2 asks for | Where it is |
|---|---|
| Select your own image family | Two: charts (bar, line, pie, table) and coloured-shape scenes |
| Define a visual problem with practical impact | How accurately models read charts and scenes, for benchmarking |
| Submit your pipeline | `vtf/`, 25 files, one command per stage |
| Task outputs | `out/tasks/` — images, `tasks.json`, `rejected.json` |
| Findings on model strengths and weaknesses | Below, and `out/stage78/report.html` |

---

## Results

### The task set (seed 42)

| | |
|---|---|
| Images generated | 126 (96 charts, 30 scenes) |
| Independently verified | 121 (96%) |
| Candidate tasks | 687 across 27 templates |
| Passed every gate | 583 |
| Rejected as answerable without the image | 84, across 3 templates |

### The solver ladder

A benchmark is only worth anything if it separates these.

| Solver | Sees the image | Accuracy |
|---|---|---|
| null | no | 0.0% |
| random | no | 11.0% |
| blind_text | no | 22.7% |
| noisy_oracle (30% error by design) | yes | 71.6% |
| **gemini-3.5-flash-lite** | **yes** | **75.6%** |
| pixel (measurement, not an AI) | yes | 84.4% |
| oracle (returns the key) | — | 100% |

The oracle at 100% proves every task is solvable. The 53-point gap between the
model and the best blind solver proves the tasks need the image.

### Findings: Gemini 3.5 Flash-Lite, 160 verified tasks

**It is genuinely reading the images.** 16 of 16 counterfactual twin pairs
answered correctly. A twin pair is two images identical except for one swap
that flips the answer; a solver guessing from layout or wording scores zero,
and the text-only solver did.

**Accuracy tracks the image family.**

| Family | Accuracy |
|---|---|
| Bar charts | 93% |
| Pie charts | 73% |
| Coloured-shape scenes | 58% |

**It is reliable only to difficulty level 3.**

| Level | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---|---|---|---|---|---|---|---|
| Accuracy | 100% | 95% | 85% | **50%** | 60% | 70% | 80% | 65% |

Perfect through level 3, then it halves. Levels 4 and up add elements, shrink
fonts, add speckle noise and then traps. The measurement solver held to
level 7 on the same ladder.

**Counting is the clearest weakness**, and it is where a plain program wins
most decisively.

| Skill | Model | pixel solver |
|---|---|---|
| Chart reading | 88% | 90% |
| Counting | 73% | **100%** |
| Spatial reasoning | 58% | 74% |
| Numerical reasoning | 56% | 62% |

Its worst template is "how many shapes are in the image in total", wrong 63%
of the time.

**Four failures were proven arithmetic, not misreading.** The model answered
both diagnostic sub-questions correctly — it read both values off the chart —
and still got the difference wrong. That is measured, not inferred, and it is
what the probes exist for.

Failure mix: counting 13, chart interpretation 12, spatial 10, numerical 4.

The whole evaluation ran free on Google AI Studio: 174 calls, zero errors.

---

## What makes the tasks trustworthy

Synthetic chart benchmarks are not new — FigureQA, DVQA and PlotQA all
generate charts from data. What they do not do is validate what they generate.
Three mechanisms here do.

### 1. Two independent sources must agree

The answer key is computed from the data that drew the image. Separate code
then re-derives it by measuring the PNG, using a different method for each
family: bar heights from coloured column runs, pie slices by firing 3,600 rays
from the centre, line peaks by binning the series colour, table cells by OCR,
scene objects by connected blobs and their width profile. Disagreement means
the task is discarded.

This found three real bugs in our own code: a JSON `sort_keys` that silently
reordered table rows away from the drawn image, a chart legend sitting on top
of the line peak it was asking about, and a pie measurement three points out
because white wedge borders were swallowing the sample ray.

### 2. Nothing ships that can be answered blind

Three solvers read the question text and never see the image. If one beats
chance by a wide margin across a template, every task from that template is
rejected. Three templates failed and were removed automatically:
`line_series_count`, `scene_count_color` and `scene_count_shape`.

Templates with fewer than 20 tasks are not judged, because the result would be
noise, and the majority solver is scored leave-one-out so it is never graded
on an answer it just memorised.

### 3. Failures are classified from evidence, not assumption

Every task carries a skill tag fixed when the question was built. Composite
questions also carry **diagnostic probes** — the simpler sub-questions. If a
solver answers both probes correctly and the composite wrong, the arithmetic
is what failed. If it misread a value, the failure is attributed to reading.
Six categories, each decided by what was observed.

---

## Reproducibility

The same seed reproduces every image and task file byte for byte.

```
python -m vtf build --seed 42 --per-kind 8 --scenes 8 --out out/run_a --no-report
python -m vtf build --seed 42 --per-kind 8 --scenes 8 --out out/run_b --no-report
fc /b out\run_a\tasks.json out\run_b\tasks.json        # Windows
diff -r -x timing.json out/run_a out/run_b             # macOS / Linux
```

Verified on two machines: all 40 PNGs byte-identical across runs. A different
seed produces a completely fresh task set with zero shared task ids, which is
what keeps the benchmark out of training data.

Three mechanisms make this hold: each stage draws from its own named random
stream, so changing the renderer cannot change the data; PNGs are written with
no timestamp metadata; and wall-clock timings live in `timing.json`, never in
the manifest that identifies a run.

---

## Project layout

```
vtf/
  seeding.py     independent repeatable random streams, used by every stage
  datagen.py     invents the numbers behind each chart
  render.py      draws charts with matplotlib, records the plot geometry
  scenes.py      draws coloured shapes with Pillow on a jittered grid
  questions.py   27 templates, answer keys, skill tags, diagnostic probes
  verify.py      re-measures every image from its pixels
  fairness.py    the gates, the blind solvers, the funnel
  variation.py   8 difficulty levels, traps, twins, adaptive search
  solvers.py     null, random, blind_text, pixel, noisy_oracle, oracle
  llm.py         vision-model adapter for any OpenAI-compatible endpoint
  evaluate.py    runs a solver, asks the probes, scores everything
  errors.py      six observable failure categories
  pipeline.py    stages 2-6 driver
  stage78.py     ladder, solvers, adaptive, twins, break-points
  report.py      validation evidence report
  report78.py    solver and failure report
  gallery.py     sample image gallery
  cli.py         demo | charts | build | ladder | ping | status
tests/           91 tests, including 6 negative controls
out/             generated images, tasks, and three HTML reports
```

## Tests

```
python -m pytest -q        # 91 passed
```

The ones that matter are the **negative controls**. They corrupt the data on
purpose — swap two bar values, inflate a pie slice, claim a shape that was
never drawn, add an object that does not exist — and assert the verifier
rejects it. A checker that only ever says "fine" proves nothing.

Others worth knowing about: a twin must actually flip its answer; a solver that
answers nothing must get no difficulty threshold; the manifest must be
byte-identical for the same seed; every file open must declare its encoding
(found when a Windows run crashed on a character cp1252 cannot write); and the
model adapter must never send the answer key.

---

## Honest limits

**The pixel solver has an advantage the model does not.** It knows the drawing
conventions — which palette, where the plot box is — the way a person knows
what a bar chart is. It never sees the data. But "exact measurement beats
perception" is not the same claim as "programs beat models", and we do not
make the second one.

**Table verification depends on OCR, which has its own error rate.** When OCR
modes disagree we record the cell as *unconfirmed* rather than wrong and
reject the task anyway. Conservative: we lose good tasks, but never ship one
we cannot prove. Results differ slightly between machines with different
Tesseract versions.

**One model, one run.** The adapter reaches any OpenAI-compatible endpoint and
the report supports several models side by side, but these findings are from
Gemini 3.5 Flash-Lite alone.

**Synthetic images are not photographs.** That is a deliberate trade: synthetic
data is the only way to have answers that are provably correct and a benchmark
that can be regenerated fresh. Levels 6 to 8 add real-world awkwardness — pale
colours, near-equal values, a y axis that does not start at zero.

**The adaptive difficulty search is noisy.** It takes about three attempts per
level, so its threshold can disagree with the per-level accuracy table. Trust
the table.

---

## Licence and credits

Built for the Innodata AI Hackathon, December 2026. Uses matplotlib, Pillow,
NumPy, pytest and Tesseract OCR, all open source. No API key is stored in this
repository; the model adapter reads `VTF_API_KEY` from the environment.
