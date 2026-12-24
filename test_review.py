import csv
import json

import numpy as np
import pytest
import tifffile

from analysis_core import Movie, compute, measure, pixels
from cathedral import BOOK, SAMPLE, Project
from workbook import validate


def test_masks():
    for width, height, n in [(3, 3, 9), (4, 3, 8), (4, 4, 12)]:
        assert len(pixels([1, 1, width, height], (10, 10))[0]) == n
    with pytest.raises(ValueError):
        pixels([-1, 2, 3, 3], (8, 8))


def test_math():
    result = compute([12.444, 2.222, 42, 14.444], 0.744, 6.89)
    assert result["ratio"] == pytest.approx(0.370953694)
    assert result["pH"] == pytest.approx(7.16598955)
    assert compute([2, 4, 3, 3])["ratio"] is None
    assert compute([2, 4, 6, 3])["pH"] is None


def synthetic(tmp_path, levels):
    path = tmp_path / "fixture.tif"
    frames = np.full(
        (len(levels), 64, 64),
        np.array(levels, dtype="uint8")[:, None, None],
        dtype="uint8",
    )
    frames[:, 2:5, 2:5] += 10
    tifffile.imwrite(path, frames, photometric="minisblack")
    return Movie(path)


def test_partial_and_discontinuity(tmp_path):
    movie = synthetic(tmp_path, [15, 5, 30, 15, 5, 30, 15, 15, 5, 30, 15, 5, 30, 15])
    info = movie.inspect()
    assert info["pairs"] == [5, 12]
    assert info["unpaired"] == [1, 2, 6, 7, 8, 9, 13, 14]
    assert movie.preview(1).startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        movie.page(0)


def test_quality(tmp_path):
    m = synthetic(tmp_path, [30, 15, 5])
    event = {
        "page": 3,
        "rois": {
            "blue": [2, 2, 3, 3],
            "blue_bg": [6, 6, 3, 3],
            "violet": [10, 10, 3, 3],
            "violet_bg": [6, 6, 3, 3],
        },
    }
    result = measure(m, event)
    assert result["ratio"] is None and "Weak violet" in result["flags"]
    event["rois"]["blue_bg"] = [3, 3, 3, 3]
    with pytest.raises(ValueError, match="overlaps"):
        measure(m, event)


@pytest.mark.skipif(
    not (SAMPLE.exists() and BOOK.exists()), reason="Local sample required"
)
def test_sample(tmp_path):
    movie = Movie(SAMPLE)
    project = Project(movie, tmp_path)
    assert project.info["pairs"] == list(range(3, 2097, 3))
    assert project.info["unpaired"] == [2095, 2096]
    events, report = validate(movie, project.info, BOOK, tmp_path)
    assert report["events"] == 32 and report["reproduced"] == 125
    assert report["fixed"] == 109 and report["unique"] == 127
    assert report["discrepancies"] == [(43, "blue_bg"), (51, "violet"), (53, "blue")]
    assert report["max_formula_error"] < 1e-12
    assert sum(e["page"] == 510 for e in events) == 3
    assert sum(e["travel"] == "Y" for e in events) == 6
    result = project.check(events[0])
    assert result["regions"]["blue"]["mean"] == pytest.approx(112 / 9)
    assert result["pH"] is None
    project.seed(events)
    first = project.events()[0]
    saved = project.save(dict(first, status="Reviewed", travel="U"), "Uncertain")
    with pytest.raises(ValueError, match="changed"):
        project.save(first, "Stale")
    project.db.close()
    reopened = Project(movie, tmp_path)
    reopened.seed(events)
    assert reopened.events()[0] == saved
    reopened.export()
    with (tmp_path / "events.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 32 and rows[0]["travel"] == "U" and rows[0]["pH"] == ""
    assert len(json.loads((tmp_path / "manifest.json").read_text())["history"]) == 33
