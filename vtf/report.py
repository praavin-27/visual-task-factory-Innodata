"""Evidence report for stages 2-6: what was made, what was rejected, and why.

Every number on the page is read out of the generated JSON files, never typed
in by hand, so the report cannot drift away from the run it describes.
"""
import base64
import html
import json
import os
from collections import Counter

REASON_WORDS = {
    "source_image_data_mismatch": "image did not match its data",
    "source_ocr_unconfirmed": "OCR could not confirm the table cells",
    "source_ocr_unavailable": "Tesseract OCR is not installed",
    "ocr_unavailable": "Tesseract OCR is not installed",
    "source_no_geometry": "cell geometry missing from the record",
    "answer_in_question": "answer visible in the question",
    "single_option": "fewer than two possible answers",
    "probe_inconsistent": "diagnostic probes did not add up",
    "blind_solvable": "answerable without the image",
}

CSS = """
:root{--bg:#faf8f4;--fg:#1f1d1a;--muted:#6b665e;--card:#fff;--line:#e4dfd5;
--blue:#2a78d6;--orange:#d95926;--good:#2f7d4f;--chip:#eef3fb}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#15171a;--fg:#ecebe8;
--muted:#a09b92;--card:#1d2024;--line:#2f3338;--blue:#3987e5;--orange:#eb6834;--good:#5cb87f;--chip:#1f2a3a}}
:root[data-theme="dark"]{--bg:#15171a;--fg:#ecebe8;--muted:#a09b92;--card:#1d2024;--line:#2f3338;
--blue:#3987e5;--orange:#eb6834;--good:#5cb87f;--chip:#1f2a3a}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 Inter,system-ui,sans-serif;
padding-block:30px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.wrap{max-width:1000px;margin:0 auto}
h1{margin:0 0 4px;font-size:2rem;text-wrap:balance}
h2{font-size:1.2rem;margin:36px 0 10px;padding-top:10px;border-top:1px solid var(--line)}
.lead{color:var(--muted);max-width:66ch;margin:0}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:20px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;min-width:0}
.kpi b{display:block;font-size:1.9rem;line-height:1.1;font-variant-numeric:tabular-nums}
.kpi span{color:var(--muted);font-size:.85rem}
.funnel{display:grid;gap:7px;margin-top:6px}
.frow{display:grid;grid-template-columns:230px 1fr 56px;gap:10px;align-items:center;font-size:.9rem}
@media(max-width:620px){.frow{grid-template-columns:140px 1fr 46px}}
.bar{height:16px;border-radius:4px;background:var(--blue);min-width:2px}
.bar.rej{background:var(--orange)}
.num{text-align:right;font-variant-numeric:tabular-nums;color:var(--muted)}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;min-width:560px;font-size:.88rem}
th,td{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:.74rem;text-transform:uppercase;letter-spacing:.05em;color:var(--muted)}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.pill{font-size:.72rem;padding:2px 8px;border-radius:99px;background:var(--chip);color:var(--blue);white-space:nowrap}
.pill.bad{background:#fbeee8;color:var(--orange)}
.pill.ok{background:#e8f3ec;color:var(--good)}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]) .pill.bad{background:#33221b}
:root:not([data-theme="light"]) .pill.ok{background:#1b2a21}}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;min-width:0}
.card img{width:100%;height:auto;border-radius:6px;background:#fff}
.card p{margin:6px 0;font-size:.88rem;overflow-wrap:anywhere}
.q{font-weight:600}
.note{border-left:4px solid var(--orange);background:var(--card);padding:10px 14px;border-radius:0 8px 8px 0;color:var(--muted)}
"""


def _b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def build_report(task_dir: str, out_path: str) -> str:
    j = lambda n: json.load(open(os.path.join(task_dir, n), encoding="utf-8"))  # noqa: E731
    man, tasks = j("manifest.json"), j("tasks.json")
    try:
        timing = j("timing.json")
    except FileNotFoundError:
        timing = {}
    rejected, verification, blind = j("rejected.json"), j("verification.json"), j("blind_report.json")
    images = os.path.join(task_dir, "images")

    kept, cand = man["kept_tasks"], man["candidate_tasks"]
    ver_ok, ver_n = man["sources_verified"], man["sources"]

    # ---- funnel
    reasons = Counter(r["reason"] for r in rejected)
    rows = [("Candidate tasks generated", cand, False)]
    rows += [(REASON_WORDS.get(k, k), v, True) for k, v in reasons.most_common()]
    rows.append(("Tasks that passed every gate", kept, False))
    fun = "".join(
        f'<div class="frow"><span>{html.escape(lbl)}</span>'
        f'<div class="bar{" rej" if rej else ""}" style="width:{100 * n / max(cand, 1):.1f}%"></div>'
        f'<span class="num">{n}</span></div>' for lbl, n, rej in rows)

    # ---- verification by kind
    by_kind = {}
    for v in verification:
        d = by_kind.setdefault(v["kind"], {"n": 0, "ok": 0, "codes": Counter()})
        d["n"] += 1
        d["ok"] += bool(v["ok"])
        if not v["ok"]:
            d["codes"][v.get("code", "?")] += 1
    vtab = "".join(
        f"<tr><td>{k}</td><td class='n'>{d['n']}</td><td class='n'>{d['ok']}</td>"
        f"<td class='n'>{100 * d['ok'] / d['n']:.0f}%</td>"
        f"<td>{', '.join(f'{REASON_WORDS.get(c, c)} ({n})' for c, n in d['codes'].items()) or '—'}</td></tr>"
        for k, d in sorted(by_kind.items()))

    # ---- blind control
    btab = "".join(
        f"<tr><td>{html.escape(t)}</td><td class='n'>{e['n']}</td>"
        f"<td class='n'>{e['chance']:.0%}</td><td class='n'>{e['worst_blind_accuracy']:.0%}</td>"
        f"<td><span class='pill {'bad' if e['leaks'] else ('ok' if 'not judged' not in e.get('verdict', '') else '')}'>"
        f"{html.escape(e.get('verdict', ''))}</span></td></tr>"
        for t, e in sorted(blind.items(), key=lambda kv: -kv[1]["worst_blind_accuracy"]))

    # ---- sample tasks, one per source kind
    samples, seen = [], set()
    for t in tasks:
        if t["source_kind"] in seen:
            continue
        seen.add(t["source_kind"])
        p = os.path.join(images, t["image"])
        if not os.path.exists(p):
            continue
        probes = "".join(f"<p class='num' style='text-align:left'>probe: {html.escape(pr['question'])} "
                         f"&rarr; <b>{html.escape(pr['answer'])}</b></p>" for pr in t["probes"])
        samples.append(
            f"<div class='card'><img alt='{html.escape(t['source_kind'])} task' "
            f"src='data:image/png;base64,{_b64(p)}'>"
            f"<p><span class='pill'>{t['skill']}</span> <span class='pill'>{t['template']}</span></p>"
            f"<p class='q'>{html.escape(t['question'])}</p>"
            f"<p>answer key: <b>{html.escape(t['answer'])}</b></p>{probes}</div>")
        if len(samples) >= 5:
            break

    skills = Counter(t["skill"] for t in tasks)
    stab = "".join(f"<tr><td>{k}</td><td class='n'>{v}</td>"
                   f"<td class='n'>{100 * v / max(len(tasks), 1):.0f}%</td></tr>"
                   for k, v in skills.most_common())

    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Visual Task Factory Evidence</title><style>{CSS}</style></head><body><div class="wrap">
<h1>Visual Task Factory: evidence report</h1>
<p class="lead">Seed {man['seed']}. Stages 2 to 6 of 12. Every figure below is read from the files this
run produced. Generation took {timing.get('generate_seconds', '?')}s and independent verification
took {timing.get('verify_seconds', '?')}s.</p>

<div class="kpis">
<div class="kpi"><b>{ver_n}</b><span>images generated</span></div>
<div class="kpi"><b>{100 * ver_ok / max(ver_n, 1):.0f}%</b><span>images independently verified</span></div>
<div class="kpi"><b>{cand}</b><span>candidate tasks</span></div>
<div class="kpi"><b>{kept}</b><span>tasks passed every gate</span></div>
<div class="kpi"><b>{100 * (cand - kept) / max(cand, 1):.0f}%</b><span>rejected by the gauntlet</span></div>
</div>

<h2>1. The funnel: what was rejected and why</h2>
<p class="lead">Orange bars are rejections. A task has to survive all of them to ship.</p>
<div class="funnel">{fun}</div>

<h2>2. Independent verification</h2>
<p class="lead">Each image is re-measured from its pixels, by code that never sees the answer key:
bar heights from coloured column runs, pie slices by sampling rays, line peaks by binning the series
colour, table cells by OCR, scene objects by connected blobs and their width profile.</p>
<div class="scroll"><table>
<tr><th>Source kind</th><th class="n">Images</th><th class="n">Verified</th><th class="n">Rate</th><th>Failures</th></tr>
{vtab}</table></div>

<h2>3. Blind controls: do the tasks need the image?</h2>
<p class="lead">Solvers that never see the picture, only the question text. If one of them beats
chance by a wide margin on a template, that template leaks its answer and every task from it is thrown out.
Templates with fewer than 20 tasks are not judged, because the result would be noise.</p>
<div class="scroll"><table>
<tr><th>Template</th><th class="n">Tasks</th><th class="n">Chance</th><th class="n">Best blind solver</th><th>Verdict</th></tr>
{btab}</table></div>

<h2>4. What the surviving tasks test</h2>
<div class="scroll"><table><tr><th>Skill</th><th class="n">Tasks</th><th class="n">Share</th></tr>{stab}</table></div>

<h2>5. Sample tasks</h2>
<div class="cards">{''.join(samples)}</div>

<h2>6. Honest limits</h2>
<div class="note">
<p>Table verification relies on OCR, which has its own error rate. When OCR modes disagree we record
the cell as <b>unconfirmed</b> rather than wrong, and reject the task anyway. That is conservative:
we lose some good tasks, but never ship one we cannot prove.</p>
<p>No AI model has been evaluated yet. Stages 7 to 12 add difficulty control, the solver ladder,
error classification, the multi-model run and the full dashboard.</p>
</div>
</div></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    return out_path
