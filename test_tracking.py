import pytest

from cathedral import BOOK, SAMPLE
from tracking import Spot, analyze, candidates, classify, disputed_links, link
from tracking_validation import compare, comparison_page, summarize, validate_tracks


def point(page, x, y, lane="Top"):
    return Spot(page, x, y, 8, 350, lane)


def test_one_to_one_and_phase_boundaries():
    a, b = point(1, 225, 380), point(1, 226, 381)
    c = point(4, 238, 378)
    paths = link([a, b, c], {1, 4})
    assert sum(c in t for t in paths) == 1
    assert sorted(map(len, paths)) == [1, 2]
    assert len(link([a, point(7, 249, 374)], {1, 7})) == 2
    assert len(link([a, point(4, 237, 510, "Bottom")], {1, 4})) == 2
    assert a in disputed_links([[a, c]], [a, c, point(4, 237, 378)])


def test_exit_requires_two_detections():
    fork = [point(1, 550, 295)]
    high = [point(4, 610, 221), point(7, 650, 213)]
    low = [point(4, 610, 294), point(7, 670, 280)]
    assert classify(fork + high)[:2] == ("Y", "Y")
    assert classify(fork + low)[:2] == ("Y", "N")
    assert classify(fork + high[:1])[:2] == ("Y", "U")
    assert classify(fork + high + low)[1] == "U"
    assert classify(low)[:2] == ("U", "U")
    assert classify([point(1, 575, 498, "Bottom")])[:2] == ("U", "U")
    path = [
        point(1, 224, 380),
        point(4, 238, 374),
        point(13, 555, 290),
        point(16, 610, 291),
        point(19, 670, 277),
    ]
    assert candidates([path])[0]["travel"] == "U"


def test_comparison_unique_and_label_blind():
    ref = {"row": 45, "page": 510, "x": 225, "y": 384, "entry": "Y", "travel": "Y"}
    refs = [ref, dict(ref, row=47, x=226)]
    e = {
        "id": "a",
        "anchors": [[510, 225, 384]],
        "lane": "Top",
        "entry": "Y",
        "travel": "N",
        "evidence": [544, 590, 265],
    }
    rows = compare(refs, [e])
    assert rows[0]["possible_duplicate"] == "47"
    assert rows[1]["predicted_travel"] == "unmatched"
    assert summarize(rows)["travel"]["correct"] == 0
    assert compare([dict(r, travel="N") for r in refs], [e])[0]["track_id"] == "a"
    assert summarize(compare(refs, []))["travel"]["agreement"] is None


@pytest.mark.skipif(not (SAMPLE.exists() and BOOK.exists()), reason="Sample required")
def test_tracker_on_raw_stack(tmp_path):
    from analysis_core import Movie, measure

    m = Movie(SAMPLE)
    info = m.inspect()
    events = analyze(m, info, tmp_path)
    assert len(events) == len({e["id"] for e in events})
    assert all(e["status"] == "Pending" for e in events)
    assert all(e["travel"] == "U" for e in events if e["lane"] == "Bottom")
    for e in events:
        assert e["page"] in info["pairs"]
        measure(m, e)
    data = (tmp_path / "tracks.json").read_bytes()
    report = validate_tracks(m, info, BOOK, tmp_path)
    assert (tmp_path / "tracks.json").read_bytes() == data
    assert report["all"]["references"] == 32
    assert report["all"]["matched"] >= 29
    assert report["all"]["travel"]["correct"] >= 19
    assert report["all"]["travel"]["confusion"]["Y"]["Y"] >= 3
    assert report["later"]["travel"]["called"] >= 7
    html = comparison_page(tmp_path)
    assert html.count(b'/?track=') == report["all"]["matched"]
    assert html.count(b"<tr class=") == report["all"]["references"]
