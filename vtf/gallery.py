"""Build one self-contained HTML page showing every generated chart with its data."""
import base64
import html
import json
import os


def _data_summary(d: dict) -> str:
    if d["kind"] == "table":
        head = "Rows: " + ", ".join(d["labels"]) + " | Columns: " + ", ".join(d["columns"])
        return head
    parts = []
    for name, vals in d["series"].items():
        pairs = ", ".join(f"{l} {v}" for l, v in zip(d["labels"], vals))
        parts.append((name + ": " if len(d["series"]) > 1 else "") + pairs)
    return " | ".join(parts)


def build_gallery(chart_dir: str, out_path: str) -> int:
    manifest = json.load(open(os.path.join(chart_dir, "manifest.json"), encoding="utf-8"))
    cards = []
    for cid in manifest["charts"]:
        rec = json.load(open(os.path.join(chart_dir, cid + ".json"), encoding="utf-8"))
        png = base64.b64encode(open(os.path.join(chart_dir, rec["image"]), "rb").read()).decode()
        d, st = rec["data"], rec["style"]
        cards.append(f"""<div class="card">
<img alt="{html.escape(d['title'])}" src="data:image/png;base64,{png}">
<h3>{html.escape(d['chart_id'])}</h3>
<p class="meta"><span class="tag">{d['kind']}</span> theme: {d['theme']} · palette: {st['palette']} · grid: {st['grid']} · value labels: {st['value_labels']}</p>
<p><b>Hidden data:</b> {html.escape(_data_summary(d))}</p>
<p class="meta">image hash {rec['image_sha256'][:12]}…</p>
</div>""")
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stage 2 Sample Charts</title>
<style>
:root{{--bg:#faf8f4;--fg:#1f1d1a;--muted:#6b665e;--card:#fff;--line:#e4dfd5;--chip:#eef3fb;--accent:#2a78d6}}
@media (prefers-color-scheme: dark){{:root:not([data-theme="light"]){{--bg:#15171a;--fg:#ecebe8;--muted:#a09b92;--card:#1d2024;--line:#2f3338;--chip:#1f2a3a;--accent:#3987e5}}}}
:root[data-theme="dark"]{{--bg:#15171a;--fg:#ecebe8;--muted:#a09b92;--card:#1d2024;--line:#2f3338;--chip:#1f2a3a;--accent:#3987e5}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--fg);font:16px/1.5 Inter,system-ui,sans-serif;padding-block:28px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}}
.wrap{{max-width:1000px;margin:0 auto}}
h1{{margin:0 0 6px}} .lead{{color:var(--muted);max-width:65ch}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px;margin-top:20px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px;min-width:0}}
.card img{{width:100%;height:auto;border-radius:6px;background:#fff}}
.card h3{{margin:10px 0 4px;font-size:1rem}}
.card p{{margin:4px 0;font-size:.88rem;overflow-wrap:anywhere}}
.meta{{color:var(--muted)}}
.tag{{background:var(--chip);color:var(--accent);padding:1px 8px;border-radius:99px;font-size:.75rem}}
</style></head><body><div class="wrap">
<h1>Stage 2: sample charts</h1>
<p class="lead">Seed {manifest['seed']}, {manifest['per_kind']} charts per kind. Each image was drawn from the hidden data shown under it. Same seed gives byte-identical images.</p>
<div class="grid">{''.join(cards)}</div>
</div></body></html>"""
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    return len(cards)
