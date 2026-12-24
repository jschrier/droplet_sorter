"""One-to-one comparison of frozen image predictions to independent workbook rows."""

import csv
import json
import math
from collections import Counter

import numpy as np
import openpyxl
from scipy.optimize import linear_sum_assignment


def references(path, source):
    sheet = openpyxl.load_workbook(path, data_only=True)["Sheet 1"]
    name = None
    refs = []
    for i in range(27, 91):
        name = sheet[f"B{i}"].value or name
        if name != source or not sheet[f"C{i}"].value:
            continue
        p, x, y, entry, travel = [sheet[f"{k}{i}"].value for k in "CEFOP"]
        refs.append(
            {"row": i, "page": p, "x": x, "y": y, "entry": entry, "travel": travel}
        )
    if not refs:
        raise ValueError("No matching top references")
    return refs


def compare(refs, events):
    """No outcome information contributes to matching. One track per reference."""
    d = np.full((len(refs), len(events) + len(refs)), 1e6)
    for i, r in enumerate(refs):
        d[i, len(events) + i] = 1000
        for j, e in enumerate(events):
            if e["lane"] != "Top":
                continue
            for p, x, y in e["anchors"]:
                if p == r["page"]:
                    distance = math.hypot(r["x"] - x, r["y"] - y)
                    if distance <= 8:
                        d[i, j] = distance
    results = []
    for i, j in zip(*linear_sum_assignment(d)):
        ref = refs[i]
        duplicate = [
            s["row"]
            for s in refs
            if s["row"] != ref["row"]
            and s["page"] == ref["page"]
            and math.hypot(ref["x"] - s["x"], ref["y"] - s["y"]) < 3
        ]
        event = events[j] if j < len(events) else {}
        rec = dict(
            **ref,
            possible_duplicate=",".join(map(str, duplicate)),
            track_id=event.get("id", ""),
            error_px=round(float(d[i, j]), 2) if event else None,
            predicted_entry=event.get("entry", "unmatched"),
            predicted_travel=event.get("travel", "unmatched"),
            measurement_page=event.get("page"),
            reason=event.get("warning") or event.get("route", "No unique match"),
            evidence_page=event["evidence"][0] if event else None,
        )
        results.append(rec)
    return results


def summarize(rows):
    report = {
        "references": len(rows),
        "matched": sum(bool(r["track_id"]) for r in rows),
    }
    for key in ("entry", "travel"):
        known = [r for r in rows if r[key] in ("Y", "N")]
        called = [r for r in known if r["predicted_" + key] in ("Y", "N")]
        correct = sum(r[key] == r["predicted_" + key] for r in called)
        report[key] = {
            "called": len(called),
            "correct": correct,
            "coverage": len(called) / len(known) if known else None,
            "agreement": correct / len(called) if called else None,
            "confusion": {
                v: dict(Counter(r["predicted_" + key] for r in known if r[key] == v))
                for v in ("Y", "N")
            },
        }
    return report


def validate_tracks(movie, info, path, folder):
    frozen = json.loads((folder / "tracks.json").read_text())
    if frozen["source"] != info["sha256"]:
        raise ValueError("Incorrect TIFF for predictions")
    events = frozen["events"]
    rows = compare(references(path, movie.path.stem), events)
    summary = {
        "all": summarize(rows),
        "early": summarize([r for r in rows if r["page"] <= 540]),
        "later": summarize([r for r in rows if r["page"] > 540]),
        "candidates": {
            l: dict(Counter(e["travel"] for e in events if e["lane"] == l))
            for l in ("Top", "Bottom")
        },
        "paired_rois": sum(bool(e["rois"]) for e in events),
        "downstream_fragments": len(frozen["downstream_fragments"]),
    }
    with (folder / "tracking_validation.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    (folder / "tracking_summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def comparison_page(folder):
    """Link individual reference rows back to the local review queue."""
    from html import escape
    from urllib.parse import urlencode

    with (folder / "tracking_validation.csv").open(newline="") as src:
        rows = list(csv.DictReader(src))
    report = summarize(rows)
    travel = report["travel"]
    html = [
        f"""<!doctype html><html lang="en"><meta charset="utf-8">
<title>Cathedral · Tracking comparison</title>
<style>
body{{font:14px/1.5 system-ui;color:#18363c;background:#f4f7f7;max-width:1120px;padding:24px;margin:auto}}
h1{{margin:0}} h2{{font-weight:500}}table{{width:100%;border-spacing:0;background:white}}
th,td{{text-align:left;padding:10px;border-bottom:1px solid #dae1e5;font-variant-numeric:tabular-nums}}
th{{background:#18363c;color:white;position:sticky;top:0}}
a{{color:#086b64}} .check{{background:#fff3db}}.wrong{{background:#ffe1dc}}
</style><h1>Top lane · Travel comparison</h1>
<h2>{report["matched"]} of {len(rows)} rows matched · {travel["called"]} calls · {travel["correct"]} agreements</h2>
<p>These are the original predictions. Open a track to review the current record. Distance is measured on the reference blue page. Amber marks unresolved rows and red marks disagreements. U means unknown.</p>
<table><thead><tr><th>Row</th><th>Page</th><th>Track</th><th>Distance</th><th>Workbook</th><th>Predicted</th><th>Evidence or warning</th></tr></thead><tbody>"""
    ]
    for r in rows:
        actual, pred = r["travel"], r["predicted_travel"]
        css = "check" if pred not in ("Y", "N") else "wrong" if actual != pred else ""
        tid = r["track_id"]
        link = (
            f'<a href="./?{urlencode({"track": tid})}">{escape(tid)}</a>' if tid else "—"
        )
        distance = escape(r["error_px"]) + " px" if tid else "—"
        warning = escape(r["reason"])
        if r["possible_duplicate"]:
            warning += " · Near row " + escape(r["possible_duplicate"])
        html.append(f"""<tr class="{css}"><td>{int(r["row"])}</td><td>{int(r["page"])}</td>
<td>{link}</td><td>{distance}</td><td>{escape(actual)}</td><td>{escape(pred)}</td><td>{warning}</td></tr>""")
    return ("".join(html) + "</tbody></table></html>").encode()
