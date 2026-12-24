"""Self-contained batch summary. No external assets or requests."""

import csv
import json
import statistics
from html import escape
from urllib.parse import urlencode


def fmt(x):
    return "—" if x is None or x == "" else f"{float(x):.3f}"


def link(track, live):
    if not track:
        return "—"
    return (
        f'<a href="./?{urlencode({"track": track})}">{escape(track)}</a>'
        if live
        else escape(track)
    )


def plot(rows, live):
    points = [r for r in rows if r["ratio"] != "" and r["lane"] == "Top"]
    if not points:
        return "<p>No top-lane ratios available.</p>"
    lo = min(0, min(float(r["ratio"]) for r in points))
    hi = max(0.1, max(float(r["ratio"]) for r in points)) * 1.06

    def y(v):
        return 260 - 228 * (v - lo) / (hi - lo)

    svg = [
        '<svg role="img" aria-label="Top lane ratios by travel" viewBox="0 0 640 315">'
    ]
    for i in range(6):
        value = lo + (hi - lo) * i / 5
        svg.append(
            f'<path stroke="#dee7ea" d="M65 {y(value)}h550"/><text x="5" y="{y(value) + 5}">{value:.2f}</text>'
        )
    for i, (key, name) in enumerate(
        [("Y", "Traveled"), ("N", "Through"), ("U", "Unknown")]
    ):
        group = [r for r in points if r["travel"] == key]
        x = 150 + 185 * i
        svg.append(
            f'<text text-anchor="middle" x="{x}" y="291">{name} ({len(group)})</text>'
        )
        for j, r in enumerate(group):
            color = "#06786d" if r["disposition"] == "Automatic" else "#bd6315"
            dot = f"""<circle cx="{x + (j * 37 % 91) - 45}" cy="{y(float(r["ratio"]))}" r="4.6" fill="{color}" opacity=".8"><title>{escape(r["id"])} · {fmt(r["ratio"])}</title></circle>"""
            if live:
                dot = f'<a href="./?{urlencode({"track": r["id"]})}">{dot}</a>'
            svg.append(dot)
        if group:
            avg = statistics.mean(float(r["ratio"]) for r in group)
            svg.append(
                f'<path stroke="#132e3b" stroke-width="2.5" d="M{x - 55} {y(avg)}h110"/>'
            )
    return "".join(svg) + "</svg>"


def render(root, live=False):
    def read(name):
        return json.loads((root / name).read_text())

    def rows(name):
        with (root / name).open(newline="") as f:
            return list(csv.DictReader(f))

    summary = read("summary.json")
    config = read("batch.json")
    source = escape(read("inspection.json")["file"])
    events = rows("automated.csv")
    report = [
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cathedral · Automated analysis</title>
<style>
body{font:15px/1.5 system-ui;color:#18363c;background:#f3f7f7;max-width:1120px;padding:26px;margin:auto}
h1,h2,h3,p{margin:0 0 10px}h2{font-size:19px}h3{font-size:14px}
section,.metric{background:white;border:1px solid #dae4e5;border-radius:12px;padding:19px;margin-bottom:16px;overflow:auto}
.grid,.pair{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.pair{grid-template-columns:1.25fr 1fr}
.metric b{display:block;font-size:28px}small,.metric,p{color:#48616b}.metric b,a,.ok{color:#06675f}
table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}td,th{padding:8px 6px;border-bottom:1px solid #e2e9ea;text-align:right}
th{color:#46646d;background:#f4f8f8}td:first-child,th:first-child{text-align:left}.check{color:#a4520e}
svg{width:100%;font:15px system-ui;fill:#365762}circle:hover{stroke:#142f38;stroke-width:3}
@media(max-width:850px){.pair{display:block}.grid{grid-template-columns:1fr 1fr}}
</style>""",
        f"<small>CATHEDRAL &nbsp; / &nbsp; {source}</small><h1>Automated droplet analysis</h1>",
    ]
    report.append(
        '<p>Original image predictions before human edits. Counts refer to fluorescent marker tracks. Empty droplets are outside the detector’s scope.</p><div class="grid">'
    )
    for k, name in [
        ("candidates", "Candidate tracks"),
        ("with_ratio", "With B/V ratio"),
        ("complete", "Ratio and travel"),
        ("automatic", "Passed both checks"),
    ]:
        report.append(f'<div class="metric"><b>{summary[k]}</b>{name}</div>')
    report.append(
        '</div><div class="pair"><section><h2>Top lane · B/V ratio by travel</h2>'
    )
    report.append(plot(events, live))
    report.append(
        '<small><span class="ok">● Automatic</span> &nbsp; <span class="check">● Needs review</span> &nbsp; ━ Mean including flagged points</small></section>'
    )
    report.append(f"""<section><h2>Review workload</h2><p>{summary["needs_check"]} candidates need checking. Bottom lane gates remain unverified.</p>
    <table><tr><th>Lane</th><th>Traveled</th><th>Through</th><th>Unknown</th></tr>""")
    for lane, c in summary["lane_counts"].items():
        report.append(
            f"<tr><td>{escape(lane)}</td><td>{c.get('Y', 0)}</td><td>{c.get('N', 0)}</td><td>{c.get('U', 0)}</td></tr>"
        )
    report.append(
        f"""</table><p>{summary["downstream_fragments"]} unpaired downstream fragments are stored separately. They may include parts of counted tracks.</p>"""
    )
    cal = config["calibration"]
    report.append(
        f"<p>pH = {cal['slope']} × B/V + {cal['intercept']}</p>"
        if cal
        else "<p>Run pH is unset. No confirmed calibration was provided.</p>"
    )
    if config["controls"]:
        ctrl = config["controls"]
        report.append(
            f"<p>Control ratios, n = {len(ctrl['controls'])} · mean {fmt(ctrl['ratio_mean'])} · SD {fmt(ctrl['ratio_sd'])}</p>"
        )
    report.append("</section></div>")
    if (root / "audit.csv").exists() and rows("audit.csv"):
        links = " &nbsp; · &nbsp; ".join(link(r["id"], live) for r in rows("audit.csv"))
        report.append(
            f"<section><h2>Spot checks</h2><p>Random sample of 10% of automatic calls in each travel group, rounded up.</p>{links}</section>"
        )
    if (root / "batch_validation.json").exists():
        data = read("batch_validation.json")
        a = data["all"]
        coefficients = data["comparison_only"]
        report.append(f"""<section><h2>Workbook comparison · Top lane</h2>
        <p>{a["matched"]} of {a["references"]} references matched. Of {a["complete"]} with both a ratio and a travel call, {a["travel_agree_with_ratio"]} agreed on travel. {data["automatic"]["references"]} matched records passed both quality checks.</p>
        <p>Development sample. The pH comparison uses {coefficients["slope"]} × B/V + {coefficients["intercept"]} from the workbook only for this comparison. Differences are automated minus recorded.</p>
        <table><tr><th>Measurement</th><th>Pairs</th><th>Mean absolute error</th><th>Bias</th><th>Largest absolute error</th></tr>""")
        for key, v in a["errors"].items():
            report.append(
                f"<tr><td>{key.replace('_', ' ')}</td><td>{v['n']}</td><td>{fmt(v['mae'])}</td><td>{fmt(v['bias'])}</td><td>{fmt(v['max_abs'])}</td></tr>"
            )
        report.append(
            "</table></section><section><h2>Individual comparisons</h2><p>Rows are ordered by absolute pH difference. The page columns show the workbook and automated blue exposures.</p><table><tr><th>Row</th><th>Track</th><th>Pages</th><th>Travel<br>ref / auto</th><th>Ref B/V</th><th>Auto B/V</th><th>Δ pH</th><th>Quality</th></tr>"
        )
        for r in sorted(
            rows("tracking_validation.csv"),
            key=lambda r: -abs(float(r["pH_delta"] or 0)),
        ):
            cls = "ok" if r["disposition"] == "Automatic" else "check"
            report.append(f"""<tr><td>{int(r["row"])}</td><td>{link(r["track_id"], live)}</td><td>{int(r["page"])} / {escape(r["measurement_page"]) or "—"}</td>
            <td>{escape(r["travel"])} / {escape(r["predicted_travel"])}</td><td>{fmt(r["ratio_reference"])}</td><td>{fmt(r["ratio"])}</td><td>{fmt(r["pH_delta"])}</td><td class="{cls}">{escape(r["disposition"])}</td></tr>""")
        report.append("</table></section>")
    report.append(
        "<section><h2>Groups by marker count and travel</h2><table><tr><th>Lane</th><th>Markers</th><th>Travel</th><th>Quality</th><th>Tracks</th><th>Ratios</th><th>Mean B/V</th><th>SD</th><th>Mean pH</th></tr>"
    )
    for r in summary["groups"]:
        report.append(
            "<tr>"
            + "".join(
                f"<td>{escape(str(r[k]))}</td>"
                for k in ("lane", "cells", "travel", "disposition", "n", "ratio_n")
            )
            + "".join(
                f"<td>{fmt(r[k])}</td>" for k in ("ratio_mean", "ratio_sd", "pH_mean")
            )
            + "</tr>"
        )
    return "".join(report) + "</table></section></html>"
