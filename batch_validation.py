"""Evaluate original batch outputs, including unsuccessful and missing rows."""

import hashlib
import statistics as stats

import openpyxl

from batch import dump, table
from tracking_validation import compare, references, summarize

FIELDS = (
    "blue_mean",
    "blue_bg_mean",
    "violet_mean",
    "violet_bg_mean",
    "B",
    "V",
    "ratio",
    "pH",
)


def errors(rows, field):
    xs = [r[field + "_delta"] for r in rows if r[field + "_delta"] is not None]
    if not xs:
        return {"n": 0, "mae": None, "bias": None, "max_abs": None}
    return {
        "n": len(xs),
        "mae": stats.mean(map(abs, xs)),
        "bias": stats.mean(xs),
        "max_abs": max(map(abs, xs)),
    }


def score(rows):
    result = summarize(rows)
    paired = [
        r
        for r in rows
        if r["ratio"] is not None and r["predicted_travel"] in ("Y", "N")
    ]
    result.update(
        complete=len(paired),
        travel_agree_with_ratio=sum(
            r["travel"] == r["predicted_travel"] for r in paired
        ),
        matched_occupancy=sum(r["cells"] == r["cells_reference"] for r in rows),
        available_ratios=sum(r["ratio"] is not None for r in rows),
        errors={k: errors(rows, k) for k in FIELDS},
        paired_ratio=errors(paired, "ratio"),
        paired_pH=errors(paired, "pH"),
    )
    return result


def validate(project, path, events, measurements):
    root = project.folder
    refs = references(path, project.movie.path.stem)
    rows = compare(refs, events)
    sheet = openpyxl.load_workbook(path, data_only=True)["Sheet 1"]
    slope, intercept = sheet["A17"].value, sheet["D17"].value
    by_id = {r["id"]: r for r in measurements}
    for row in rows:
        r = by_id.get(row["track_id"], {})
        row["cells"] = r.get("cells")
        row["cells_reference"] = str(sheet[f"D{row['row']}"].value)
        row["disposition"] = r.get("disposition", "Unmatched")
        row["same_page"] = r.get("page") == row["page"]
        for field, col in zip(FIELDS, "GHIJKLMN"):
            ref = sheet[f"{col}{row['row']}"].value
            value = r.get(field)
            # Re-express the automated ratio on the reference scale only for comparison.
            if field == "pH" and r.get("ratio") is not None:
                value = slope * r["ratio"] + intercept
            row[field] = value
            row[field + "_reference"] = ref
            row[field + "_delta"] = (
                value - ref
                if value is not None and isinstance(ref, (int, float))
                else None
            )
    report = {
        "workbook": path.name,
        "workbook_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "comparison_only": {"slope": slope, "intercept": intercept},
        "all": score(rows),
        "automatic": score([r for r in rows if r["disposition"] == "Automatic"]),
        "same_page": score([r for r in rows if r["same_page"]]),
        "different_page": score(
            [r for r in rows if r["track_id"] and not r["same_page"]]
        ),
        "later": score([r for r in rows if r["page"] > 540]),
    }
    table(root / "tracking_validation.csv", rows)
    dump(root / "batch_validation.json", report)
    return {
        "references": len(rows),
        "matched": report["all"]["matched"],
        "complete": report["all"]["complete"],
        "ratio": report["all"]["errors"]["ratio"],
        "comparison_pH": report["all"]["errors"]["pH"],
    }
