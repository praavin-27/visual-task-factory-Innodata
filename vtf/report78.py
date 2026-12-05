"""Evidence report for stages 7 and 8: difficulty, break-points, solvers, failures.

Every figure is read from out/stage78/stage78.json, which the run itself wrote.
Stage 11 merges this with the stage 2-6 report into one dashboard.
"""
import html
import json
import os

from .errors import HUMAN
from .report import CSS

EXTRA = """
.mini{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px}
.mini .card h3{margin:0 0 2px;font-size:.95rem}
.mini .card p.sub{margin:0 0 8px;color:var(--muted);font-size:.78rem}
.cols{display:flex;align-items:flex-end;gap:4px;height:92px;border-bottom:1px solid var(--line);padding-bottom:0}
.cols div{flex:1;background:var(--blue);border-radius:3px 3px 0 0;min-height:2px;position:relative}
.cols div.bp{background:var(--orange)}
.axis{display:flex;gap:4px;margin-top:3px}
.axis span{flex:1;text-align:center;font-size:.64rem;color:var(--muted)}
.mark{font-size:.72rem;color:var(--orange);margin-top:6px}
.mark.none{color:var(--muted)}
"""


def _cols(acc_by_level, bp):
    """A small column chart of accuracy per level; the break-point is orange."""
    levels = sorted(int(k) for k in acc_by_level)
    bars = "".join(
        f'<div class="{"bp" if bp == lv else ""}" style="height:{max(acc_by_level[str(lv)] if str(lv) in acc_by_level else acc_by_level[lv], 0) * 100:.0f}%" '
        f'title="level {lv}: {(acc_by_level[str(lv)] if str(lv) in acc_by_level else acc_by_level[lv]):.0%}"></div>'
        for lv in levels)
    axis = "".join(f"<span>{lv}</span>" for lv in levels)
    return f'<div class="cols">{bars}</div><div class="axis">{axis}</div>'


def build_eval_report(stage_dir: str, out_path: str) -> str:
    p = json.load(open(os.path.join(stage_dir, "stage78.json"), encoding="utf-8"))
    results, twins, adaptive = p["results"], p["twins"], p["adaptive"]
    board = p["comparison"]["leaderboard"]
    grid = p["comparison"]["accuracy_by_skill"]

    # leaderboard
    lrows = "".join(
        f"<tr><td>{html.escape(b['solver'])}</td>"
        f"<td><span class='pill {'ok' if b['sighted'] else 'bad'}'>"
        f"{'sees the image' if b['sighted'] else 'blind'}</span></td>"
        f"<td class='n'>{b['accuracy']:.1%}</td><td class='n'>{b['n']}</td>"
        f"<td class='n'>{b['mean_ms']:.1f} ms</td></tr>" for b in board)

    # accuracy by skill grid
    solvers = [b["solver"] for b in board]
    head = "".join(f"<th class='n'>{html.escape(s)}</th>" for s in solvers)
    grows = "".join(
        "<tr><td>" + sk.replace("_", " ") + "</td>" +
        "".join(f"<td class='n'>{'' if grid[sk].get(s) is None else format(grid[sk][s], '.0%')}</td>"
                for s in solvers) + "</tr>" for sk in grid)

    # break-point small multiples
    minis = []
    for r in results:
        b = r["break_points"]
        if not b.get("accuracy_by_level"):
            continue
        bp = b.get("break_point_level")
        mark = (f"<p class='mark'>breaks at level {bp} "
                f"({b.get('break_point_difficulty')}), a {b['drop']:.0%} fall</p>"
                if bp else f"<p class='mark none'>{html.escape(b.get('note') or 'no break point found')}</p>")
        minis.append(
            f"<div class='card'><h3>{html.escape(r['solver'])}</h3>"
            f"<p class='sub'>overall {r['accuracy']:.0%} · easiest level {b['start_accuracy']:.0%}</p>"
            f"{_cols(b['accuracy_by_level'], bp)}{mark}</div>")

    # error categories, one table per sighted solver
    err_blocks = []
    for r in results:
        if not r["errors"] or r["solver"] in ("null",):
            continue
        rows = "".join(
            f"<tr><td>{html.escape(e['label'])}</td><td class='n'>{e['count']}</td>"
            f"<td class='n'>{e['share']:.0%}</td><td>{html.escape(e['worst_template'])}</td></tr>"
            for e in r["errors"].values())
        weak = "".join(
            f"<li>{html.escape(w['template'])} — wrong {w['error_rate']:.0%} of "
            f"{w['attempts']} attempts, usually {html.escape(w['usual_failure'].lower())}</li>"
            for w in r["recurring_weaknesses"][:4]) or "<li>none above the threshold</li>"
        err_blocks.append(
            f"<h3 style='margin:22px 0 6px;font-size:1rem'>{html.escape(r['solver'])} "
            f"<span class='pill'>{r['accuracy']:.0%} correct</span></h3>"
            f"<div class='scroll'><table><tr><th>Failure type</th><th class='n'>Count</th>"
            f"<th class='n'>Share</th><th>Most affected template</th></tr>{rows}</table></div>"
            f"<p style='margin:8px 0 0;font-size:.88rem'><b>Recurring weaknesses</b></p>"
            f"<ul style='margin:4px 0;font-size:.88rem;color:var(--muted)'>{weak}</ul>")

    # twins
    trows = "".join(
        f"<tr><td>{html.escape(k)}</td><td class='n'>{v['both_correct']}</td>"
        f"<td class='n'>{v['one_correct']}</td><td class='n'>{v['neither_correct']}</td>"
        f"<td class='n'>{v['consistency']:.0%}</td></tr>"
        for k, v in sorted(twins.items(), key=lambda kv: -kv[1]["consistency"]))

    # adaptive
    arows = "".join(
        f"<tr><td>{html.escape(k)}</td>"
        f"<td class='n'>{'—' if v['threshold_level'] is None else v['threshold_level']}</td>"
        f"<td>{html.escape(v['threshold_difficulty'] or '—')}</td>"
        f"<td class='n'>{len(v['path'])}</td>"
        f"<td style='font-size:.8rem;color:var(--muted)'>"
        f"{''.join('▲' if s['correct'] else '▼' for s in v['path'])}</td></tr>"
        for k, v in adaptive.items())

    lv = p["levels"]
    lrows2 = "".join(
        f"<tr><td class='n'>{k}</td><td>{'easy' if int(k) <= 3 else 'medium' if int(k) <= 5 else 'hard'}</td>"
        f"<td class='n'>{v['n_elements']}</td><td class='n'>{v['font_size']}pt</td>"
        f"<td>{'no' if not v.get('value_labels') else 'yes'}</td>"
        f"<td class='n'>{v.get('noise', 0)}</td>"
        f"<td>{', '.join(t.replace('_', ' ') for t in ('low_contrast', 'close_values', 'truncated_axis') if v.get(t)) or '—'}</td></tr>"
        for k, v in sorted(lv.items(), key=lambda kv: int(kv[0])))

    best = board[0]
    sighted = [b for b in board if b["sighted"]]
    blind = [b for b in board if not b["sighted"]]
    gap = (min(b["accuracy"] for b in sighted) - max(b["accuracy"] for b in blind)) \
        if sighted and blind else 0

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solver Ladder and Failure Map</title><style>{CSS}{EXTRA}</style></head><body><div class="wrap">
<h1>Stages 7 and 8: difficulty, solvers and failure types</h1>
<p class="lead">Seed {p['seed']}. {p['tasks']} verified tasks spread over eight difficulty levels,
plus {p['twin_pairs']} counterfactual twin pairs. No AI model has been run yet; these are the
built-in solvers, which exist to prove the benchmark can tell looking from guessing.</p>

<div class="kpis">
<div class="kpi"><b>{p['tasks']}</b><span>tasks across 8 levels</span></div>
<div class="kpi"><b>{len(board)}</b><span>solvers on the ladder</span></div>
<div class="kpi"><b>{gap:.0%}</b><span>gap between the weakest sighted solver and the best blind one</span></div>
<div class="kpi"><b>{p['twin_pairs']}</b><span>twin pairs</span></div>
</div>

<h2>1. The difficulty levels</h2>
<p class="lead">One setting per factor per level, so when accuracy falls we can say which factor moved.
The last three levels also add traps: pale colours, two values almost equal, and a y axis that does
not start at zero. A trap makes the chart misleading, never wrong — the answer still comes from the data.</p>
<div class="scroll"><table>
<tr><th class="n">Level</th><th>Bucket</th><th class="n">Elements</th><th class="n">Font</th>
<th>Value labels</th><th class="n">Noise</th><th>Traps</th></tr>{lrows2}</table></div>

<h2>2. The solver ladder</h2>
<p class="lead">A benchmark is only worth anything if it separates these. The oracle returns the answer
key, so its score is the proof that every task is solvable. The pixel solver measures the image without
being a language model, so it shows the tasks can be passed by looking.</p>
<div class="scroll"><table>
<tr><th>Solver</th><th>Type</th><th class="n">Accuracy</th><th class="n">Tasks</th><th class="n">Mean time</th></tr>
{lrows}</table></div>

<h2>3. Accuracy by skill</h2>
<div class="scroll"><table><tr><th>Skill</th>{head}</tr>{grows}</table></div>

<h2>4. Break-point map: where each solver stops being reliable</h2>
<p class="lead">Each column is one difficulty level, left to right. The floor is 80% of that solver's own
accuracy on the easiest level, so a weak solver is not credited with a break point it never had.
The orange column is where it breaks.</p>
<div class="mini">{''.join(minis)}</div>

<h2>5. Failure types</h2>
<p class="lead">Six observable categories. Where a task carries diagnostic probes, the probes decide:
if both values were read correctly and the arithmetic was still wrong, the failure is numerical, and that
is measured rather than assumed. Where there are no probes, the category comes from the skill the task
was built to test.</p>
{''.join(err_blocks)}

<h2>6. Counterfactual twins</h2>
<p class="lead">Each pair is two images identical except for one swap that flips the answer. A pair counts
only when both halves are right, so a solver that guesses from layout or wording cannot score.</p>
<div class="scroll"><table>
<tr><th>Solver</th><th class="n">Both right</th><th class="n">One right</th><th class="n">Neither</th><th class="n">Consistency</th></tr>
{trows}</table></div>

<h2>7. Adaptive difficulty</h2>
<p class="lead">Harder after a success, easier after a failure. ▲ is a correct answer at that step and ▼ a
wrong one. The threshold is the hardest level the solver still answers correctly at least half the time.</p>
<div class="scroll"><table>
<tr><th>Solver</th><th class="n">Threshold level</th><th>Bucket</th><th class="n">Steps</th><th>Path</th></tr>
{arows}</table></div>

<h2>8. Honest limits</h2>
<div class="note">
<p><b>No AI model has been evaluated.</b> Everything above is the built-in solver ladder. The multi-model
comparison, with accuracy, response time and API cost for real vision models, is stage 9 and needs an API key.</p>
<p>The pixel solver is deliberately not an AI. It knows the drawing conventions, the way a person knows
what a bar chart is, but never the data. Its failures are real measurement limits: it returns no answer
when a chart has no printed value labels, which is why "no answer" is its largest failure category.</p>
</div>
</div></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    return out_path
