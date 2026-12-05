"""Stage 2, part 2: draw the data as an image, and save a record beside it.

The look (colours, grid, value labels) comes from its own seeded dice
(key "style:<chart_id>"), so changing the style never changes the data.
"""
import hashlib
import json
import os

import matplotlib

matplotlib.use("Agg")  # draw to files, no window needed
import matplotlib.pyplot as plt  # noqa: E402

from .datagen import KINDS, ChartData, make_chart_data  # noqa: E402
from .seeding import rng_for  # noqa: E402

PALETTES = {
    "blue-orange": ["#2a78d6", "#eb6834", "#2f9e6f", "#b8860b",
                    "#8e5bd0", "#d6477a", "#4a4a4a", "#17a2b8"],
    "dark2": ["#1b9e77", "#d95f02", "#7570b3", "#e7298a",
              "#66a61e", "#e6ab02", "#a6761d", "#666666"],
}


def make_style(seed: int, chart_id: str, overrides: dict = None) -> dict:
    rng = rng_for(seed, f"style:{chart_id}")
    style = {
        "palette": rng.choice(sorted(PALETTES)),
        "grid": rng.random() < 0.5,
        "value_labels": rng.random() < 0.7,
        "font_size": rng.choice([11, 12, 13]),
        "truncated_axis": False,   # trap: y axis does not start at zero
        "low_contrast": False,     # trap: pale colours
        "noise": 0.0,              # speckle over the finished image
    }
    style.update(overrides or {})
    return style


def fade(rgb_hex: str, amount: float) -> str:
    """Blend a colour towards white, for the low-contrast trap."""
    r, g, b = (int(rgb_hex[i:i + 2], 16) for i in (1, 3, 5))
    f = lambda v: int(round(v + (255 - v) * amount))  # noqa: E731
    return "#%02x%02x%02x" % (f(r), f(g), f(b))


def draw(data: ChartData, style: dict, path: str) -> dict:
    colors = PALETTES[style["palette"]]
    if style.get("low_contrast"):
        colors = [fade(c, 0.55) for c in colors]
    fs = style["font_size"]
    plt.rcParams.update({"font.size": fs})
    size = (7.8, 4.2) if data.kind == "line" else (6.4, 4.2)
    fig, ax = plt.subplots(figsize=size, dpi=100)
    fig.patch.set_facecolor("white")

    if data.kind == "bar":
        vals = data.series["value"]
        bars = ax.bar(data.labels, vals, color=colors[0], width=0.6)
        if style["value_labels"]:
            ax.bar_label(bars, padding=3)
        ax.set_ylabel(data.unit)
        if style.get("truncated_axis"):
            lo = max(min(vals) - (max(vals) - min(vals)) * 0.12, 0)
            ax.set_ylim(lo, max(vals) * 1.05)
        else:
            ax.set_ylim(0, max(vals) * 1.15)
    elif data.kind == "line":
        for i, (name, vals) in enumerate(data.series.items()):
            ax.plot(data.labels, vals, marker="o", color=colors[i], label=name, linewidth=2)
            if style["value_labels"]:
                for x, y in zip(data.labels, vals):
                    ax.annotate(str(y), (x, y), textcoords="offset points",
                                xytext=(0, 7), ha="center", fontsize=fs - 3)
        ax.set_ylabel(data.unit)
        leg = ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0),
                        borderaxespad=0, frameon=False)
    elif data.kind == "pie":
        vals = data.series["share"]
        ax.pie(vals, labels=data.labels, colors=colors[:len(vals)], startangle=90,
               counterclock=False, autopct=(lambda p: f"{p:.0f}%") if style["value_labels"] else None,
               wedgeprops={"edgecolor": "white", "linewidth": 1.5})
        ax.axis("equal")
    else:  # table
        ax.axis("off")
        rows = [[str(v) for v in data.series[r]] for r in data.labels]
        tbl = ax.table(cellText=rows, rowLabels=list(data.labels),
                       colLabels=data.columns, loc="center", cellLoc="center")
        tbl.auto_set_font_size(False)
        tbl.set_fontsize(fs + 1)
        tbl.scale(1.15, 1.9)

    if data.kind in ("bar", "line"):
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        if style["grid"]:
            ax.yaxis.grid(True, color="#dddddd")
            ax.set_axisbelow(True)
    ax.set_title(data.title, fontsize=fs + 2, pad=12)
    fig.tight_layout()
    fig.canvas.draw()
    hpx = fig.get_size_inches()[1] * fig.dpi

    def box(bb):  # matplotlib y grows upward; images grow downward
        return [float(round(bb.x0, 1)), float(round(hpx - bb.y1, 1)),
                float(round(bb.x1, 1)), float(round(hpx - bb.y0, 1))]

    geometry = {"axes_px": box(ax.get_window_extent())}
    if data.kind in ("bar", "line"):
        geometry["y_range"] = [float(v) for v in ax.get_ylim()]
    if data.kind == "line":
        geometry["legend_px"] = box(leg.get_window_extent(fig.canvas.get_renderer()))
    if data.kind == "table":
        cells = {}
        for r in range(len(data.labels)):
            for c in range(len(data.columns)):
                cells[f"{r},{c}"] = box(tbl[(r + 1, c)].get_window_extent(fig.canvas.get_renderer()))
        geometry["cells_px"] = cells
    # no timestamp metadata, so identical input gives identical bytes
    fig.savefig(path, format="png", metadata={"Software": None})
    plt.close(fig)
    if style.get("noise", 0) > 0:
        add_noise(path, style["noise"], data.chart_id)
    return geometry


def add_noise(path: str, amount: float, key: str) -> None:
    from PIL import Image
    from .seeding import stable_int
    img = Image.open(path).convert("RGB")
    rng = rng_for(stable_int(key), "noise")
    w, h = img.size
    for _ in range(int(amount * w * h / 100)):
        g = rng.randrange(120, 215)
        img.putpixel((rng.randrange(w), rng.randrange(h)), (g, g, g))
    img.save(path, format="PNG")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def generate_chart(seed: int, kind: str, index: int, out_dir: str,
                   factors: dict = None) -> dict:
    """Make data + style, draw the PNG, write the JSON record. Returns the record."""
    os.makedirs(out_dir, exist_ok=True)
    factors = factors or {}
    data = make_chart_data(seed, kind, index,
                           n_elements=factors.get("n_elements"),
                           close_values=bool(factors.get("close_values")))
    style = make_style(seed, data.chart_id, {
        k: v for k, v in factors.items()
        if k in ("font_size", "value_labels", "grid", "truncated_axis",
                 "low_contrast", "noise")})
    img = os.path.join(out_dir, data.chart_id + ".png")
    geometry = draw(data, style, img)
    record = {"data": data.to_dict(), "style": style, "geometry": geometry,
              "factors": factors,
              "image": os.path.basename(img), "image_sha256": sha256_file(img)}
    with open(os.path.join(out_dir, data.chart_id + ".json"), "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2, sort_keys=True)
    return record


def generate_all(seed: int, per_kind: int, out_dir: str) -> list:
    records = [generate_chart(seed, kind, i, out_dir)
               for kind in KINDS for i in range(per_kind)]
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"seed": seed, "per_kind": per_kind,
                   "charts": [r["data"]["chart_id"] for r in records]},
                  f, indent=2)
    return records
