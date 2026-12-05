import json
import os

import pytest

from vtf.datagen import KINDS, make_chart_data
from vtf.render import generate_chart, generate_all


def test_same_seed_same_data():
    for kind in KINDS:
        assert make_chart_data(42, kind, 0) == make_chart_data(42, kind, 0)


def test_different_index_differs():
    assert make_chart_data(42, "bar", 0) != make_chart_data(42, "bar", 1)


def test_no_ties_in_any_series():
    for seed in range(100):
        for kind in KINDS:
            d = make_chart_data(seed, kind, 0)
            for vals in d.series.values():
                assert len(vals) == len(set(vals)), (seed, kind)


def test_table_cells_all_different():
    for seed in range(100):
        d = make_chart_data(seed, "table", 0)
        cells = [v for vals in d.series.values() for v in vals]
        assert len(cells) == len(set(cells))


def test_pie_adds_to_100_and_distinct():
    for seed in range(300):
        v = make_chart_data(seed, "pie", 0).series["share"]
        assert sum(v) == 100 and min(v) >= 6


def test_series_length_matches_labels():
    for seed in range(50):
        for kind in ("bar", "line", "pie"):
            d = make_chart_data(seed, kind, 0)
            for vals in d.series.values():
                assert len(vals) == len(d.labels)
        t = make_chart_data(seed, "table", 0)
        for vals in t.series.values():
            assert len(vals) == len(t.columns)


def test_unknown_kind_rejected():
    with pytest.raises(ValueError):
        make_chart_data(1, "radar", 0)


def test_image_bytes_repeat(tmp_path):
    a = generate_chart(42, "bar", 0, str(tmp_path / "a"))
    b = generate_chart(42, "bar", 0, str(tmp_path / "b"))
    assert a["image_sha256"] == b["image_sha256"]


def test_different_seed_different_image(tmp_path):
    a = generate_chart(1, "bar", 0, str(tmp_path))
    b = generate_chart(2, "bar", 0, str(tmp_path))
    assert a["image_sha256"] != b["image_sha256"]


def test_generate_all_writes_files(tmp_path):
    recs = generate_all(7, 1, str(tmp_path))
    assert len(recs) == len(KINDS)
    for r in recs:
        assert os.path.getsize(tmp_path / r["image"]) > 1000
    m = json.load(open(tmp_path / "manifest.json"))
    assert len(m["charts"]) == len(KINDS)
