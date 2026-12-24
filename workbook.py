"""Read-only validation for the supplied Cathedral workbook layout."""

import csv
import json

import numpy as np
import openpyxl

from analysis_core import REGIONS, compute, measure, pixels


def infer(a, x, y):
    # X and Y appear to be intensity-weighted pixel centers. Do not use
    # the reference mean to choose a mask. Prefer 3x3 when indeterminate.
    matches = []
    for w, h in [(3, 3), (4, 3), (3, 4), (4, 4)]:
        roi = [round(x - w / 2), round(y - h / 2), w, h]
        j, i = pixels(roi, a.shape)
        v = a[j, i]
        if (
            v.sum()
            and max(
                abs(np.average(k + 0.5, weights=v) - target)
                for k, target in ((i, x), (j, y))
            )
            <= 0.00051
        ):
            matches.append(roi)
    return (matches[0] if matches else [int(x) - 1, int(y) - 1, 3, 3]), len(matches)


def validate(movie, info, path, out):
    book = openpyxl.load_workbook(path, data_only=True)
    main, raw = book["Sheet 1"], book["Pasteable"]
    slope, offset = main["A17"].value, main["D17"].value
    records, events, source = [], [], None
    for row in range(27, 91):
        source = main[f"B{row}"].value or source
        if source != movie.path.stem or not main[f"C{row}"].value:
            continue
        first = 2 + 4 * (row - 27)
        data = [
            [raw[f"{col}{r}"].value for col in "CDEF"] for r in range(first, first + 4)
        ]
        page = data[0][-1]
        if page not in info["pairs"] or [r[-1] for r in data] != [
            page,
            page,
            page - 1,
            page - 1,
        ]:
            raise ValueError(f"Check frame order at row {row}")
        event = {
            "id": f"row-{row}",
            "page": page,
            "lane": "Top",
            "cells": str(main[f"D{row}"].value),
            "entry": main[f"O{row}"].value,
            "travel": main[f"P{row}"].value,
            "status": "Pending",
            "rois": {},
            "note": "",
            "evidence": None,
        }
        ref = compute([r[0] for r in data], slope, offset)
        rec = {"row": row, "page": page}
        for key, (m, x, y, f) in zip(REGIONS, data):
            a = movie.page(f)
            roi, count = infer(a, x, y)
            event["rois"][key] = roi
            rec[key + "_matches"] = count
            rec[key + "_xywh"] = json.dumps(roi)
            rec[key + "_reference"] = m
            rec[key + "_fixed"] = float(
                a[int(y) - 1 : int(y) + 2, int(x) - 1 : int(x) + 2].mean()
            )
        result = measure(movie, event, {"slope": slope, "intercept": offset})
        for key in REGIONS:
            rec[key] = result["regions"][key]["mean"]
            rec[key + "_delta"] = rec[key] - rec[key + "_reference"]
        for key, col in zip(("B", "V", "ratio", "pH"), "KLMN"):
            target = main[f"{col}{row}"].value
            rec[key + "_reference"] = target
            rec[key + "_formula_error"] = ref[key] - target
            rec[key] = result[key]
            rec[key + "_delta"] = None if result[key] is None else result[key] - target
        rec["flags"] = ", ".join(result["flags"])
        event["warning"] = ", ".join(
            k + " differs" for k in REGIONS if abs(rec[k + "_delta"]) > 0.00051
        )
        records.append(rec)
        events.append(event)
    if not records:
        raise ValueError("No matching top-lane records")
    with (out / "validation.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0])
        writer.writeheader()
        writer.writerows(records)
    summary = {
        "events": len(events),
        "regions": len(events) * 4,
        "slope": slope,
        "intercept": offset,
        "unique": sum(r[k + "_matches"] == 1 for r in records for k in REGIONS),
        "fixed": sum(
            abs(r[k + "_fixed"] - r[k + "_reference"]) <= 0.00051
            for r in records
            for k in REGIONS
        ),
        "reproduced": sum(
            abs(r[k + "_delta"]) <= 0.00051 for r in records for k in REGIONS
        ),
        "discrepancies": [
            (r["row"], k)
            for r in records
            for k in REGIONS
            if abs(r[k + "_delta"]) > 0.00051
        ],
        "max_formula_error": max(
            abs(r[k + "_formula_error"])
            for r in records
            for k in ("B", "V", "ratio", "pH")
        ),
    }
    for key in ("ratio", "pH"):
        errors = [
            abs(r[key + "_delta"]) for r in records if r[key + "_delta"] is not None
        ]
        summary[key] = {
            "n": len(errors),
            "mae": sum(errors) / len(errors) if errors else None,
            "maximum": max(errors, default=None),
        }
    (out / "validation.json").write_text(json.dumps(summary, indent=2))
    return events, summary
