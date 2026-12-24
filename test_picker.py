from pathlib import Path

import numpy as np
import pytest
import tifffile

import movie_picker
from analysis_core import Movie
from cathedral import Project


def stack(path, levels):
    data = np.broadcast_to(
        np.array(levels, dtype="uint8")[:, None, None], (len(levels), 64, 64)
    )
    tifffile.imwrite(path, data, photometric="minisblack")
    return path


def test_switch_and_reopen(tmp_path, monkeypatch):
    folder = tmp_path / "opened"
    initial = Project(
        Movie(stack(tmp_path / "initial.tif", [30, 15, 5])), tmp_path / "initial"
    )
    second = stack(tmp_path / "second.TIFF", [40, 17, 4, 39, 18, 5])
    library = movie_picker.Library(initial, folder)
    active, other = library.choices(initial)
    assert active["active"] and not other["active"]
    assert library.open(active["key"], "manual") == "/"
    with pytest.raises(ValueError):
        library.open(str(second), "manual")
    with pytest.raises(ValueError, match="1280"):
        library.open(other["key"], "batch")
    assert library.projects == {"": initial}
    url = library.open(other["key"], "manual")
    project = library.projects[Path(url).name]
    assert project.info["pages"] == 6
    project.save(
        {
            "page": 6,
            "entry": "U",
            "travel": "U",
            "lane": "Top",
            "cells": "?",
            "rois": {},
            "status": "Pending",
            "note": "second stack",
        },
        "draft",
    )
    assert initial.events() == []
    restored = movie_picker.Library(initial, folder)
    monkeypatch.setattr(movie_picker, "browse", lambda: second)
    assert restored.open("browse", "manual") == url
    assert restored.projects[Path(url).name].events()[0]["note"] == "second stack"
    monkeypatch.setattr(movie_picker, "browse", lambda: None)
    assert restored.open("browse", "manual") is None
