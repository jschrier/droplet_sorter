"""End-to-end runs with frozen predictions and a separate human revision history."""

import csv
import json
import math
import random
import statistics as stats
from collections import Counter, defaultdict
from pathlib import Path

from analysis_core import REGIONS, measure
from photometry import locate, occupancy
from tracking import analyze

PROFILE = "Cathedral-batch-1"


def dump(path, value):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False))
    tmp.replace(path)


def table(path, rows, columns=()):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys([*columns, *(k for r in rows for k in r)]))
        )
        w.writeheader()
        w.writerows(rows)


def control_calibration(path, sha):
    """Optional lab-confirmed fixed-slope offset from verified reference droplets."""
    data = json.loads(Path(path).read_text())
    if data.get("source_sha256") != sha or data.get("confirmed") is not True:
        raise ValueError("Control provenance must be confirmed for this TIFF")
    refs = data["controls"]
    if len(refs) < 2 or len({r["id"] for r in refs}) != len(refs):
        raise ValueError("Supply at least two distinct confirmed control IDs")
    ratios = [float(r["ratio"]) for r in refs]
    slope = float(data["slope"])
    target = float(data["reference_pH"])
    if not all(map(math.isfinite, [slope, target, *ratios])):
        raise ValueError("Controls must be finite")
    coefficients = {"slope": slope, "intercept": target - slope * stats.mean(ratios)}
    return coefficients, dict(
        data, ratio_sd=stats.stdev(ratios), ratio_mean=stats.mean(ratios)
    )


def quality(event, result):
    """Ordinal evidence grades, not calibrated probabilities."""
    route = list(event["issues"])
    reasons = list(event["measurement_warnings"])
    for flag in result["flags"]:
        if not flag.endswith("_bg contains zeros"):
            reasons.append(flag)
    if event["cells"] != "1":
        reasons.append("Check occupancy")
    route_score = (
        0 if event["travel"] == "U" or event["entry"] == "U" else (1 if route else 2)
    )
    photo_score = 0 if result.get("ratio") is None else (1 if reasons else 2)
    flags = list(dict.fromkeys(route + reasons))
    return {
        "route_grade": route_score,
        "measurement_grade": photo_score,
        "disposition": "Automatic" if min(route_score, photo_score) == 2 else "Check",
        "warning": " · ".join(flags),
    }


def predict(project):
    """Never read a spreadsheet or previous edits while generating predictions."""
    root = project.folder
    dest = root / "predictions.json"
    if dest.exists():
        frozen = json.loads(dest.read_text())
        if frozen["source"] != project.info["sha256"] or frozen["profile"] != PROFILE:
            raise ValueError(
                "Source or profile changed. Select a fresh project directory."
            )
        return frozen["events"]
    events = analyze(project.movie, project.info, root)
    locate(project.movie, events)
    for event in events:
        event["cells"] = occupancy(project.movie, event)
        result = measure(project.movie, event)
        event.update(quality(event, result))
    dump(dest, {"profile": PROFILE, "source": project.info["sha256"], "events": events})
    return events


def records(project, events):
    rows = []
    for e in events:
        result = measure(project.movie, e, project.calibration)
        row = {
            k: e[k]
            for k in (
                "id",
                "lane",
                "page",
                "entry",
                "travel",
                "route",
                "cells",
                "disposition",
                "route_grade",
                "measurement_grade",
                "alignment",
                "marker_offset",
                "pair_count",
                "warning",
            )
        }
        row.update(
            source=project.movie.path.name,
            green_page=e["page"] - 2,
            violet_page=e["page"] - 1,
            evidence_page=e["evidence"][0],
            flags=" | ".join(result["flags"]),
        )
        for k in REGIONS:
            row[k + "_xywh"] = json.dumps(e["rois"].get(k))
            for stat in ("mean", "sd", "median", "count", "saturated", "zeros"):
                row[k + "_" + stat] = result["regions"].get(k, {}).get(stat)
        for k in ("B", "V", "ratio", "pH"):
            row[k] = result.get(k)
        rows.append(row)
    return rows


def aggregate(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["lane"], r["cells"], r["travel"], r["disposition"]].append(r)
    result = []
    for (lane, cells, travel, state), group in sorted(groups.items()):
        row = {
            "lane": lane,
            "cells": cells,
            "travel": travel,
            "disposition": state,
            "n": len(group),
        }
        for key in ("ratio", "pH"):
            xs = [r[key] for r in group if r[key] is not None]
            row[key + "_n"] = len(xs)
            row[key + "_mean"] = stats.mean(xs) if xs else None
            row[key + "_sd"] = stats.stdev(xs) if len(xs) > 1 else None
        result.append(row)
    return result


def summarize(rows):
    return {
        "candidates": len(rows),
        "with_ratio": sum(r["ratio"] is not None for r in rows),
        "with_travel": sum(r["travel"] != "U" for r in rows),
        "complete": sum(r["ratio"] is not None and r["travel"] != "U" for r in rows),
        "automatic": sum(r["disposition"] == "Automatic" for r in rows),
        "needs_check": sum(r["disposition"] == "Check" for r in rows),
        "lane_counts": {
            lane: dict(Counter(r["travel"] for r in rows if r["lane"] == lane))
            for lane in ("Top", "Bottom")
        },
        "groups": aggregate(rows),
    }


def run(project, workbook=None, controls=None):
    root = project.folder
    if any(e["id"].startswith("row-") for e in project.events()) or (
        (root / "tracks.json").exists()
        and not (root / "predictions.json").exists()
        and project.events()
    ):
        raise ValueError("Use a dedicated batch project")
    control_data = None
    if controls:
        if project.calibration:
            raise ValueError("Choose coefficients or controls, not both")
        project.calibration, control_data = control_calibration(
            controls, project.info["sha256"]
        )
    config = {
        "profile": PROFILE,
        "source": project.info["sha256"],
        "calibration": project.calibration,
        "controls": control_data,
    }
    if (root / "batch.json").exists() and json.loads(
        (root / "batch.json").read_text()
    ) != config:
        raise ValueError("Batch settings changed. Use a fresh --project folder.")
    events = predict(project)
    dump(root / "batch.json", config)
    rows = records(project, events)
    project.seed(events)
    if project.events():
        project.export()
    result = summarize(rows)
    result["downstream_fragments"] = len(
        json.loads((root / "tracks.json").read_text())["downstream_fragments"]
    )
    dump(root / "summary.json", result)
    table(
        root / "automated.csv",
        rows,
        ["id", "lane", "page", "travel", "ratio", "pH", "disposition"],
    )
    table(
        root / "groups.csv",
        result["groups"],
        ["lane", "cells", "travel", "disposition", "n"],
    )
    # Preserve an independently auditable subset of the unflagged output.
    automatic = [r for r in rows if r["disposition"] == "Automatic"]
    fields = rows[0] if rows else ["id"]
    table(root / "automatic.csv", automatic, fields)
    rng = random.Random(project.info["sha256"])
    audit = []
    for outcome in ("Y", "N"):
        group = [r for r in automatic if r["travel"] == outcome]
        audit.extend(rng.sample(group, math.ceil(len(group) / 10)))
    table(root / "audit.csv", audit, fields)
    check = [r for r in rows if r["disposition"] == "Check"]
    table(
        root / "review_queue.csv",
        sorted(
            check,
            key=lambda r: (
                r["lane"] != "Top",
                r["route_grade"],
                r["measurement_grade"],
                r["page"],
            ),
        ),
        rows[0] if rows else ["id"],
    )
    # The validation module is only reached after freezing the complete image results.
    if workbook:
        from batch_validation import validate

        result["validation"] = validate(project, workbook, events, rows)
    from batch_report import render

    (root / "report.html").write_text(render(root))
    return {k: v for k, v in result.items() if k != "groups"}
