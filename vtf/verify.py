"""Stage 5: check the image independently of the code that drew it.

The generator says "Delhi is the tallest bar". This module never looks at that
claim's source. It measures the PNG's pixels and works out the answer again
from scratch. If the two disagree, the task is thrown away.

That matters because a bug in the drawing code would otherwise produce a
confident, wrong answer key, and no amount of testing the generator against
itself would catch it.

Measurements implemented:
  bar    bar heights from the coloured column runs
  pie    slice angles by sampling rays from the centre
  line   each series' peak position by binning its colour along x
  table  OCR, checking every cell number is actually legible
  scene  connected blobs per colour, plus shape from the width profile
"""
import math
import os

import numpy as np
from PIL import Image

HEX = lambda h: tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))  # noqa: E731


def load_rgb(path: str) -> np.ndarray:
    return np.array(Image.open(path).convert("RGB"))


def exact_mask(arr: np.ndarray, rgb) -> np.ndarray:
    return np.all(arr == np.array(rgb, dtype=arr.dtype), axis=-1)


# --------------------------------------------------------------------- bars
def measure_bars(arr: np.ndarray, rgb) -> list:
    """Pixel height of each bar, left to right."""
    mask = exact_mask(arr, rgb)
    col_counts = mask.sum(axis=0)
    heights, run = [], []
    for x, c in enumerate(col_counts):
        if c > 0:
            run.append(c)
        elif run:
            if len(run) > 4:                 # ignore stray marks
                heights.append(int(np.max(run)))
            run = []
    if run and len(run) > 4:
        heights.append(int(np.max(run)))
    return heights


def check_bar(arr, data, palette_rgb, y_range=None) -> dict:
    vals = data["series"]["value"]
    heights = measure_bars(arr, palette_rgb[0])
    out = {"measured_bar_count": len(heights), "measured_heights": heights}
    if len(heights) != len(vals):
        return {**out, "ok": False, "why": f"counted {len(heights)} bars, data has {len(vals)}"}
    if int(np.argmax(heights)) != int(np.argmax(vals)):
        return {**out, "ok": False, "why": "tallest bar in the image is not the largest value"}
    if int(np.argmin(heights)) != int(np.argmin(vals)):
        return {**out, "ok": False, "why": "shortest bar in the image is not the smallest value"}
    # heights must be proportional to the value measured from the axis base,
    # which is zero unless the chart uses a truncated axis
    base = float(y_range[0]) if y_range else 0.0
    hs = np.array(heights, dtype=float) / max(heights)
    adj = np.array(vals, dtype=float) - base
    vs = adj / max(adj)
    err = float(np.max(np.abs(hs - vs)))
    if err > 0.03:
        return {**out, "ok": False, "why": f"bar heights not proportional to values (max error {err:.3f})"}
    return {**out, "ok": True, "height_error": round(err, 4)}


# ---------------------------------------------------------------------- pie
def measure_pie_shares(arr: np.ndarray, palette_rgb, n: int) -> dict:
    colors = palette_rgb[:n]
    any_mask = np.zeros(arr.shape[:2], dtype=bool)
    for c in colors:
        any_mask |= exact_mask(arr, c)
    ys, xs = np.nonzero(any_mask)
    if len(xs) == 0:
        return {}
    cy, cx = float(ys.mean()), float(xs.mean())
    full = math.sqrt(any_mask.sum() / math.pi)
    radii = [0.45 * full, 0.65 * full, 0.82 * full]
    hits = {i: 0 for i in range(n)}
    steps = 3600
    for k in range(steps):
        th = 2 * math.pi * k / steps
        for radius in radii:            # the first radius that lands on a slice wins
            x = int(round(cx + radius * math.cos(th)))
            y = int(round(cy + radius * math.sin(th)))
            if not (0 <= y < arr.shape[0] and 0 <= x < arr.shape[1]):
                continue
            px = tuple(int(v) for v in arr[y, x])
            found = False
            for i, c in enumerate(colors):
                if px == tuple(c):
                    hits[i] += 1
                    found = True
                    break
            if found:
                break
    total = sum(hits.values())
    return {i: 100.0 * v / total for i, v in hits.items()} if total else {}


def check_pie(arr, data, palette_rgb) -> dict:
    vals = data["series"]["share"]
    shares = measure_pie_shares(arr, palette_rgb, len(vals))
    out = {"measured_shares": {k: round(v, 2) for k, v in shares.items()}}
    if len(shares) != len(vals):
        return {**out, "ok": False, "why": "could not find every slice colour"}
    measured = [shares[i] for i in range(len(vals))]
    if int(np.argmax(measured)) != int(np.argmax(vals)):
        return {**out, "ok": False, "why": "largest slice in the image is not the largest value"}
    err = float(np.max(np.abs(np.array(measured) - np.array(vals, dtype=float))))
    if err > 2.0:
        return {**out, "ok": False, "why": f"slice angles disagree with values by {err:.1f} points"}
    return {**out, "ok": True, "share_error": round(err, 3)}


# --------------------------------------------------------------------- line
def check_line(arr, data, palette_rgb, axes_px=None, legend_px=None) -> dict:
    if axes_px:  # ignore everything outside the plot box (title, tick labels)
        x0, y0, x1, y1 = (int(v) for v in axes_px)
        arr = arr[max(y0, 0):y1, max(x0, 0):x1].copy()
        if legend_px:  # the legend sits INSIDE the plot box; blank its swatches out
            lx0, ly0, lx1, ly1 = (int(v) for v in legend_px)
            arr[max(ly0 - y0 - 2, 0):max(ly1 - y0 + 2, 0),
                max(lx0 - x0 - 2, 0):max(lx1 - x0 + 2, 0)] = 255
    names = list(data["series"])
    n_labels = len(data["labels"])
    out, problems = {}, []
    for i, name in enumerate(names):
        mask = exact_mask(arr, palette_rgb[i])
        ys, xs = np.nonzero(mask)
        if len(xs) < 20:
            problems.append(f"series {name}: colour not found in the image")
            continue
        lo, hi = xs.min(), xs.max()
        width = max(hi - lo, 1)
        # bin x into one bucket per label; the top-most pixel in a bucket is the vertex
        tops = []
        for b in range(n_labels):
            x0 = lo + width * b / n_labels
            x1 = lo + width * (b + 1) / n_labels
            sel = (xs >= x0) & (xs <= x1)
            tops.append(int(ys[sel].min()) if sel.any() else 10 ** 6)
        measured_peak = int(np.argmin(tops))   # smallest y = highest on screen
        expected_peak = int(np.argmax(data["series"][name]))
        out[name] = {"measured_peak_bin": measured_peak, "expected_peak": expected_peak}
        if measured_peak != expected_peak:
            problems.append(f"series {name}: peak measured at bin {measured_peak}, data says {expected_peak}")
    if problems:
        return {**out, "ok": False, "why": "; ".join(problems)}
    return {**out, "ok": True}


# -------------------------------------------------------------------- table
def ocr_text(path: str) -> str:
    try:
        import pytesseract
        return pytesseract.image_to_string(Image.open(path))
    except Exception as exc:                      # OCR missing or failed
        return f"__OCR_UNAVAILABLE__ {exc}"


OCR_MODES = ("--psm 7", "--psm 13", "--psm 8")


def looks_truncated(got: str, want: str) -> bool:
    """Is this reading just the expected number with a digit clipped off?

    Dropping a digit is OCR's commonest failure ("11" read as "1"), and it
    happens the same way in every page-segmentation mode, so agreement between
    modes is not evidence that the image is wrong. A genuinely mis-drawn value
    would normally read as an unrelated number.
    """
    return bool(got) and got != want and (want.startswith(got) or want.endswith(got))


def ocr_number(img: "Image.Image", want: str = None) -> list:
    """Read one table cell, upscaled, digits only.

    Returns every reading the standard page-segmentation modes produce. A cell
    counts as confirmed when one of them is the expected value; when they all
    agree on something else, the cell is a genuine mismatch. Trying several
    modes keeps OCR's own error rate from throwing away good tasks.
    """
    import pytesseract
    big = img.resize((img.width * 4, img.height * 4), Image.LANCZOS)
    readings = []
    for mode in OCR_MODES:
        txt = pytesseract.image_to_string(
            big, config=f"{mode} -c tessedit_char_whitelist=0123456789").strip()
        readings.append(txt)
        if want is not None and txt == want:
            break
    return readings


def check_table(path, data, cells_px=None) -> dict:
    """Read every cell out of the image and check it against the data.

    This is a true cell-by-cell check: the right number must be in the right
    place, not merely present somewhere on the page.
    """
    try:
        import pytesseract  # noqa: F401
    except Exception as exc:
        return {"ok": False, "code": "ocr_unavailable", "ocr": False,
                "why": f"Tesseract OCR is not installed, so table cells cannot be "
                       f"checked ({exc})"}
    if not cells_px:
        return {"ok": False, "code": "no_geometry",
                "why": "no cell geometry recorded", "ocr": True}
    img = Image.open(path).convert("L")
    rows = data["labels"]  # the drawn order; dict key order is not reliable
    wrong, unread = [], []
    for r, row in enumerate(rows):
        for c, want in enumerate(data["series"][row]):
            bx = cells_px.get(f"{r},{c}")
            if not bx:
                continue
            x0, y0, x1, y1 = (int(v) for v in bx)
            # crop INSIDE the cell borders: OCR reads border lines as characters
            ix, iy = max(5, int((x1 - x0) * 0.06)), max(5, int((y1 - y0) * 0.14))
            crop = img.crop((x0 + ix, y0 + iy, x1 - ix, y1 - iy))
            got = ocr_number(crop, want=str(want))
            if str(want) in got:
                continue
            seen = [g for g in got if g]
            if not seen:
                unread.append(f"{row}/{c}")
            elif (len(set(seen)) == 1 and len(seen) >= 2
                  and not looks_truncated(seen[0], str(want))):
                # every mode agrees on an unrelated number: the image really is wrong
                wrong.append(f"{row}/{c}: image shows {seen[0]}, data says {want}")
            else:
                # modes disagree: OCR is not reliable here, so we cannot confirm
                unread.append(f"{row}/{c} (readings {seen}, expected {want})")
    out = {"ocr": True, "cells": sum(len(v) for v in data["series"].values()),
           "unreadable": unread, "mismatched": wrong}
    if wrong:
        return {**out, "ok": False, "code": "image_data_mismatch", "why": "; ".join(wrong[:3])}
    if unread:
        return {**out, "ok": False, "code": "ocr_unconfirmed",
                "why": f"OCR could not confirm {len(unread)} of {out['cells']} cells: " + "; ".join(unread[:2])}
    return {**out, "ok": True}


# -------------------------------------------------------------------- scene
def components(mask: np.ndarray, min_size=120) -> list:
    """Connected blobs (4-neighbour), returned as lists of (y, x)."""
    seen = np.zeros(mask.shape, dtype=bool)
    blobs = []
    ys, xs = np.nonzero(mask)
    for sy, sx in zip(ys, xs):
        if seen[sy, sx]:
            continue
        stack, pix = [(sy, sx)], []
        seen[sy, sx] = True
        while stack:
            y, x = stack.pop()
            pix.append((y, x))
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < mask.shape[0] and 0 <= nx < mask.shape[1] \
                        and mask[ny, nx] and not seen[ny, nx]:
                    seen[ny, nx] = True
                    stack.append((ny, nx))
        if len(pix) >= min_size:
            blobs.append(pix)
    return blobs


def classify_shape(pix) -> str:
    ys = np.array([p[0] for p in pix])
    xs = np.array([p[1] for p in pix])
    h = ys.max() - ys.min() + 1
    w = xs.max() - xs.min() + 1
    fill = len(pix) / float(h * w)
    if fill > 0.92:
        return "square"
    if fill > 0.68:
        return "circle"
    # triangle vs diamond: where along the height is the widest row?
    widths = [np.sum(ys == y) for y in range(ys.min(), ys.max() + 1)]
    pos = int(np.argmax(widths)) / max(len(widths) - 1, 1)
    return "triangle" if pos > 0.75 else "diamond"


def check_scene(arr, data) -> dict:
    from .scenes import COLORS
    expected = {}
    for o in data["objects"]:
        expected[o["color"]] = expected.get(o["color"], 0) + 1
    measured, shapes_ok, shape_notes = {}, True, []
    for name, rgb in COLORS.items():
        blobs = components(exact_mask(arr, rgb))
        if blobs:
            measured[name] = len(blobs)
    out = {"measured_counts": measured, "expected_counts": expected}
    if measured != expected:
        return {**out, "ok": False, "why": f"blob counts {measured} differ from data {expected}"}
    # shape check, object by object
    for o in data["objects"]:
        sub = arr[max(o["cy"] - o["radius"] - 2, 0):o["cy"] + o["radius"] + 3,
                  max(o["cx"] - o["radius"] - 2, 0):o["cx"] + o["radius"] + 3]
        blobs = components(exact_mask(sub, COLORS[o["color"]]), min_size=40)
        if not blobs:
            shapes_ok = False
            shape_notes.append(f"object {o['obj_id']}: nothing found at its position")
            continue
        got = classify_shape(max(blobs, key=len))
        if got != o["shape"]:
            shapes_ok = False
            shape_notes.append(f"object {o['obj_id']}: measured {got}, data says {o['shape']}")
    if not shapes_ok:
        return {**out, "ok": False, "why": "; ".join(shape_notes)}
    return {**out, "ok": True}


# ------------------------------------------------------------------ driver
def verify_record(rec: dict, folder: str) -> dict:
    """Re-measure one image and report whether it matches its data."""
    from .render import PALETTES
    path = os.path.join(folder, rec["image"])
    arr = load_rgb(path)
    data = rec["data"]
    kind = rec.get("kind", data.get("kind"))
    if kind == "scene":
        res = check_scene(arr, data)
    else:
        from .render import fade
        hexes = PALETTES[rec["style"]["palette"]]
        if rec["style"].get("low_contrast"):   # the trap pales the colours
            hexes = [fade(h, 0.55) for h in hexes]
        palette = [HEX(h) for h in hexes]
        if kind == "bar":
            res = check_bar(arr, data, palette,
                            rec.get("geometry", {}).get("y_range"))
        elif kind == "pie":
            res = check_pie(arr, data, palette)
        elif kind == "line":
            g = rec.get("geometry", {})
            res = check_line(arr, data, palette, g.get("axes_px"), g.get("legend_px"))
        else:
            res = check_table(path, data, rec.get("geometry", {}).get("cells_px"))
    res.setdefault("code", "ok" if res["ok"] else "image_data_mismatch")
    res["kind"] = kind
    res["source_id"] = data.get("chart_id") or data.get("scene_id")
    return res
