import csv
import json
import sys

import numpy as np
import pytest
import tifffile

from analysis_core import Movie
from batch import control_calibration, quality, run
from batch_report import render
from cathedral import BOOK, SAMPLE, Project, main
from photometry import assign, register


def test_pairing():
    matches = list(assign([[3, 5], [4, 5]], np.array([[3.5, 5]])))
    assert len(matches) == 1 and matches[0][-1]
    v = np.random.default_rng(5).normal(size=(50, 50))
    b = np.roll(v, shift=(-2, 4), axis=(0, 1))
    blue, corr = register(v, b, np.array([20.5, 25.5]), np.array([5, -2]))
    assert list(blue) == [24.5, 23.5] and corr == pytest.approx(1)


def test_quality_grades():
    event = {
        "travel": "Y",
        "entry": "Y",
        "cells": "1",
        "issues": [],
        "measurement_warnings": [],
    }
    result = {"ratio": 0.5, "flags": []}
    assert quality(event, result)["disposition"] == "Automatic"
    assert quality(dict(event, travel="U"), result)["route_grade"] == 0
    assert quality(event, dict(result, flags=["Weak blue"]))["disposition"] == "Check"
    assert quality(event, dict(result, ratio=None))["measurement_grade"] == 0
    assert quality(dict(event, issues=["Gap"]), result)["route_grade"] == 1


def test_controls(tmp_path):
    path = tmp_path / "controls.json"
    data = {
        "source_sha256": "abc",
        "confirmed": True,
        "slope": 0.7,
        "reference_pH": 7.4,
        "controls": [{"id": "a", "ratio": 0.5}, {"id": "b", "ratio": 0.7}],
    }
    path.write_text(json.dumps(data))
    assert control_calibration(path, "abc")[0]["intercept"] == pytest.approx(6.98)
    with pytest.raises(ValueError):
        control_calibration(path, "other")
    data["confirmed"] = False
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        control_calibration(path, "abc")


def test_manifest_empty_movies(tmp_path, monkeypatch):
    manifest = tmp_path / "movies.json"
    manifest.write_text(json.dumps(["b.tif", "a.tif"]))
    for name in ("a", "b"):
        movie = np.broadcast_to(
            np.array([33, 15, 5] * 2, dtype="uint8")[:, None, None], (6, 800, 1280)
        )
        tifffile.imwrite(tmp_path / (name + ".tif"), movie, photometric="minisblack")
    dest = tmp_path / "out"
    monkeypatch.setattr(
        sys,
        "argv",
        ["cathedral.py", "batch", "--manifest", str(manifest), "--project", str(dest)],
    )
    main()
    runs = json.loads((dest / "runs.json").read_text())
    assert [r["folder"] for r in runs] == ["001-b", "002-a"]
    assert not any(r["candidates"] for r in runs)
    assert "No top-lane ratios" in (dest / "001-b/report.html").read_text()


@pytest.mark.skipif(not (SAMPLE.exists() and BOOK.exists()), reason="Sample required")
def test_batch_raw_to_review(tmp_path):
    project = Project(Movie(SAMPLE), tmp_path)
    run(project)
    files = ["predictions.json", "automated.csv", "review_queue.csv"]
    original = [(tmp_path / key).read_bytes() for key in files]
    e = project.events()[0]
    project.save(dict(e, note="human annotation"), "audit")
    summary = run(project, BOOK)
    assert original == [(tmp_path / key).read_bytes() for key in files]
    assert project.events()[0]["note"] == "human annotation"
    assert summary["automatic"] + summary["needs_check"] == summary["candidates"]
    assert 0 < summary["automatic"] <= summary["complete"] <= summary["with_ratio"]
    report = json.loads((tmp_path / "batch_validation.json").read_text())
    assert report["all"]["references"] == 32
    assert report["all"]["complete"] >= 19
    assert report["all"]["errors"]["ratio"]["n"] >= 28
    assert report["all"]["errors"]["ratio"]["mae"] < 0.09
    assert report["all"]["travel_agree_with_ratio"] >= 19
    assert report["automatic"]["references"] > 0
    assert "Workbook comparison" in render(tmp_path, True)
    with (tmp_path / "automated.csv").open() as f:
        rows = list(csv.DictReader(f))
    with (tmp_path / "audit.csv").open() as f:
        audit = list(csv.DictReader(f))
    assert {r["travel"] for r in audit} == {"Y", "N"}
    assert all(r["disposition"] == "Automatic" for r in audit)
    assert all(not row["pH"] for row in rows)
    assert all(row["disposition"] == "Check" for row in rows if row["lane"] == "Bottom")
    assert (
        sum(row["disposition"] == "Automatic" for row in rows) == summary["automatic"]
    )
