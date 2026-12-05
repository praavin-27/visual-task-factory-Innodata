"""Stage 2, part 1: invent the data behind each chart.

The data is the SOURCE OF TRUTH. Images are drawn from it and (in stage 4)
answers are computed from it. Rules built in here so later stages stay fair:
  * values inside one series are all different (no ties for "tallest")
  * pie slices are whole numbers that add up to exactly 100
"""
from dataclasses import dataclass, asdict

from .seeding import rng_for

KINDS = ("bar", "line", "pie", "table")

# Each theme: title, label pool, unit.
THEMES = {
    "fruit": ("Fruit sold per day", ["Apple", "Banana", "Cherry", "Mango", "Grape",
                                      "Peach", "Plum", "Lemon", "Guava", "Papaya",
                                      "Melon", "Fig", "Date", "Litchi", "Pear",
                                      "Apricot"], "kg"),
    "city": ("Average daily visitors", ["Pune", "Delhi", "Mumbai", "Chennai", "Kochi",
                                         "Jaipur", "Indore", "Surat", "Nagpur", "Bhopal",
                                         "Patna", "Kanpur", "Rajkot", "Thane", "Nashik",
                                         "Madurai"], "thousands"),
    "sport": ("Medals won", ["Archery", "Boxing", "Judo", "Rowing", "Squash",
                              "Tennis", "Diving", "Fencing", "Sailing", "Karate",
                              "Hockey", "Cycling", "Skating", "Curling", "Luge",
                              "Polo"], "medals"),
    "app": ("Daily active users", ["Chat", "Maps", "Music", "Notes", "Photos",
                                    "Mail", "Video", "Games", "Wallet", "Health",
                                    "News", "Books", "Travel", "Weather", "Files",
                                    "Clock"], "thousands"),
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug",
          "Sep", "Oct", "Nov", "Dec"]
SERIES_NAMES = ["North", "South", "East", "West"]


@dataclass
class ChartData:
    chart_id: str
    kind: str          # bar | line | pie | table
    theme: str
    title: str
    unit: str
    labels: list       # category labels (bars/slices/x-axis/table rows)
    series: dict       # name -> list of numbers, one per label (table: one per column)
    columns: list      # table column names (empty for other kinds)

    def to_dict(self):
        return asdict(self)


def _distinct(rng, n, lo=10, hi=99):
    return rng.sample(range(lo, hi + 1), n)


def _pie_values(rng, n):
    """n different whole numbers (each >= 6) adding to exactly 100."""
    while True:
        vals = rng.sample(range(6, 41), n - 1)
        last = 100 - sum(vals)
        if last >= 6 and last not in vals:
            vals.append(last)
            rng.shuffle(vals)
            return vals


def make_chart_data(seed: int, kind: str, index: int = 0,
                    n_elements: int = None, close_values: bool = False) -> ChartData:
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}; choose from {KINDS}")
    chart_id = f"{kind}-s{seed}-{index:03d}"
    rng = rng_for(seed, f"data:{chart_id}")
    theme = rng.choice(sorted(THEMES))
    title, pool, unit = THEMES[theme]

    if kind == "bar":
        n = n_elements or rng.randint(3, 8)
        n = max(3, min(n, len(pool)))
        labels = rng.sample(pool, n)
        series = {"value": _distinct(rng, n)}
        columns = []
    elif kind == "pie":
        n = n_elements or rng.randint(3, 6)
        n = max(3, min(n, 8))
        labels = rng.sample(pool, n)
        series = {"share": _pie_values(rng, n)}
        columns = []
        title, unit = title.replace("per day", "share"), "%"
    elif kind == "line":
        n = n_elements or rng.randint(5, 8)
        n = max(4, min(n, len(MONTHS)))
        labels = MONTHS[:n]
        names = rng.sample(SERIES_NAMES, rng.randint(2, 3))
        series = {name: _distinct(rng, n) for name in names}
        columns = []
        title = f"{title} by month"
    else:  # table
        rows = n_elements or rng.randint(3, 5)
        rows = max(3, min(rows, 8))
        cols = rng.randint(3, 4)
        labels = rng.sample(pool, rows)
        columns = sorted(rng.sample(MONTHS, cols), key=MONTHS.index)  # calendar order
        # one list per ROW; every cell different so lookups are unambiguous
        flat = _distinct(rng, rows * cols)
        series = {labels[r]: flat[r * cols:(r + 1) * cols] for r in range(rows)}

    if close_values and kind in ("bar", "line"):
        # a trap: the top two values sit close together, so the chart must be
        # read carefully. They still differ, so the answer stays unique.
        for name, vals in series.items():
            order = sorted(range(len(vals)), key=lambda i: -vals[i])
            top, second = order[0], order[1]
            vals[second] = vals[top] - 1 if vals[top] - 1 not in vals else vals[top] - 2
            series[name] = vals
    return ChartData(chart_id, kind, theme, title, unit, labels, series, columns)
