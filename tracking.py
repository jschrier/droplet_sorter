"""Track fluorescent markers in Cathedral geometry. No reference labels used here."""

import itertools
import math
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as nd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import min_weight_full_bipartite_matching


@dataclass(frozen=True)
class Spot:
    page: int
    x: float
    y: float
    width: int
    mass: int
    lane: str


def detect(movie, greens):
    """Suppress stationary objects using neighboring green exposures."""

    def crop(p):
        return movie.page(p)[130:580, 180:840].astype("f")

    for p in sorted(greens):
        neighbors = [crop(n) for n in (p - 3, p + 3) if n in greens]
        if not neighbors:
            continue
        raw = crop(p) - sum(neighbors) / len(neighbors)
        d = nd.gaussian_filter(raw, 1.32)
        # Preserve separation of adjacent markers in the reservoir and
        # at the branch. Use extra smoothing only for the faint neck.
        detail = nd.gaussian_filter(raw, 1.0)
        d[:, :90] = detail[:, :90]
        d[:, 300:] = detail[:, 300:]
        d -= np.median(d[::10, ::10])
        threshold = d > 1.65
        threshold[:, :90] = d[:, :90] > 2.45
        threshold[:, 300:] = d[:, 300:] > 1.85
        labels, _n = nd.label(threshold, np.ones((3, 3)))
        masses = np.bincount(labels.ravel(), weights=d.ravel())
        for i, (yy, xx) in enumerate(nd.find_objects(labels), 1):
            width = xx.stop - xx.start
            x = 180 + (xx.start + xx.stop) / 2
            y = 130 + (yy.start + yy.stop) / 2
            if width < 4 or masses[i] < (115 if x < 270 else 66):
                continue
            u = y + 0.165 * (x - 270)
            if 234 < u < 415:
                lane = "Top"
            elif 455 < u < 642:
                lane = "Bottom"
            else:
                continue
            if x < 280 and abs(u - (375 if lane == "Top" else 506)) > 34:
                continue
            yield Spot(p, x, y, width, int(masses[i]), lane)


# Expected forward jump per green cycle, in image pixels. The neck is
# undersampled. A slow linear predictor cannot get through that region.
JUMPS = {
    "Top": (
        [
            180,
            215,
            245,
            255,
            265,
            275,
            290,
            320,
            365,
            400,
            425,
            445,
            475,
            515,
            555,
            580,
            620,
            810,
        ],
        [6, 10, 15, 19, 38, 87, 115, 100, 64, 35, 23, 42, 72, 56, 51, 52, 66, 72],
    ),
    "Bottom": (
        [
            180,
            240,
            270,
            290,
            310,
            330,
            370,
            405,
            435,
            460,
            480,
            530,
            575,
            600,
            630,
            680,
            810,
        ],
        [7, 11, 15, 30, 73, 112, 87, 56, 29, 32, 64, 68, 38, 32, 50, 74, 77],
    ),
}


def predict(s, steps):
    x = s.x
    for _ in range(steps):
        x += float(np.interp(x, *JUMPS[s.lane]))
    return x


def cost(a, b, steps):
    if a.lane != b.lane or b.x < a.x + 1 or b.x - a.x > 160 * steps:
        return None
    x = predict(a, steps)
    dx = b.x - a.x
    scale = 6 if a.x < 245 else 10 if a.x < 258 else 37 if a.x < 395 else 26
    if a.lane == "Bottom" and 258 < a.x < 295:
        scale = 14
    if a.x < 270 and b.x < 285:
        dy = b.y - a.y + 0.32 * dx
        sy = 8
    else:
        dy = b.y - a.y + 0.16 * dx
        sy = 21 if a.lane == "Top" else 15
        if a.lane == "Top" and a.x < 390 and b.x > 390:
            dy += 19
        if a.lane == "Top" and 510 < a.x < 600:
            dy += 17
        if a.x >= 615:
            sy = 9
        if a.lane == "Top" and 540 < a.x < 585 and a.y > 2.45:
            dy -= 17
            sy = 13
        if a.lane == "Top" and 465 < a.x < 530 and b.x > 540:
            dy += 18
    mass = abs(math.log(b.mass / a.mass))
    score = (
        ((x - b.x) / scale) ** 2 / steps
        + (dy / sy) ** 2 / steps
        + 2.8 * mass
        + 4.2 * (steps - 1)
    )
    if score < 9:
        return score
    return None


def link(spots, greens):
    """Minimum cost path cover on a forward DAG with explicit unmatched columns."""
    from collections import defaultdict

    by_page = defaultdict(list)
    for i, s in enumerate(spots):
        by_page[s.page].append(i)
    n = len(spots)
    if not n:
        return []
    edges = {}
    for i, s in enumerate(spots):
        edges[i, n + i] = 9.0
        for step in (1, 2):
            p = s.page + step * 3
            if p not in greens:
                break
            for j in by_page[p]:
                score = cost(s, spots[j], step)
                if score is not None:
                    edges[i, j] = max(0.0001, score)
    row, col = zip(*edges)
    matrix = coo_matrix((list(edges.values()), (row, col)), shape=(n, 2 * n)).tocsr()
    rows, cols = min_weight_full_bipartite_matching(matrix)
    links = {int(i): int(j) for i, j in zip(rows, cols) if j < n}
    incoming = set(links.values())
    paths = []
    for i in range(n):
        if i in incoming:
            continue
        path = [spots[i]]
        while i in links:
            i = links[i]
            path.append(spots[i])
        paths.append(path)
    return paths


def classify(path):
    """Conservative geometry for this field. Entry is engagement near the fork."""
    top = path[0].lane == "Top"
    entry = travel = "U"
    reason = "Missing fork evidence"
    support = []
    for s in path:
        if top and 535 <= s.x <= 595 and s.y <= 309 and s.y >= 220:
            support.append(s)
        if not top and 550 <= s.x <= 620 and s.y >= 485:
            support.append(s)
    if support:
        entry = "Y"
        reason = "Exit not resolved"
    if not top:
        return "U", "U", "Bottom gates unverified", []
    exits = [s for s in path if 600 <= s.x <= 820]
    up = [s for s in exits if s.y + 0.17 * (s.x - 600) < 239]
    straight = [s for s in exits if s.y + 0.17 * (s.x - 600) > 255]
    if up and straight:
        return entry, "U", "Conflicting exits", support
    if len(up) >= 2 and any(480 < s.x < 600 for s in path):
        return "Y", "Y", "Upper branch", up
    if len(straight) >= 2 and support:
        return entry, "N", "Through channel", straight
    return entry, travel, reason, support


def estimate(t, i):
    s = t[i]
    if i + 1 < len(t):
        b = t[i + 1]
        return (
            s.x + 2 * (b.x - s.x) / (b.page - s.page),
            s.y + 2 * (b.y - s.y) / (b.page - s.page),
        )
    return (s.x + (predict(s, 1) - s.x) * 0.67, s.y - 3)


def reconnect(paths, greens):
    """Join broken tracklets over a single missed exposure or split streak.

    Use only mutually unique endpoints in a local space-time window.
    """
    paths = [t for t in paths if len(t) >= 2]
    for _ in range(2):
        outgoing = {}
        incoming = {}
        for i, t in enumerate(paths):
            a = t[-1]
            if not 245 <= a.x <= 580:
                continue
            for j, u in enumerate(paths):
                b = u[0]
                dt = b.page - a.page
                if dt not in (3, 6, 9) or a.lane != b.lane:
                    continue
                if any(n not in greens for n in range(a.page, b.page, 3)):
                    continue
                if b.x <= a.x or abs(predict(a, dt // 3) - b.x) > 45:
                    continue
                if abs(math.log(t[-2].mass / u[1].mass)) > 1.35:
                    continue
                if abs(b.y - a.y + 0.16 * (b.x - a.x)) > 45:
                    continue
                outgoing.setdefault(i, []).append(j)
                incoming.setdefault(j, []).append(i)
        moves = {
            i: js[0]
            for i, js in outgoing.items()
            if len(js) == 1 and len(incoming[js[0]]) == 1
        }
        consumed = set(moves.values())
        updated = []
        for i, t in enumerate(paths):
            if i in consumed:
                continue
            while i in moves:
                i = moves[i]
                t = t + paths[i]
            updated.append(t)
        paths = updated
    return paths


def disputed_links(paths, spots):
    """Green transitions with another plausible destination at similar cost."""
    from collections import defaultdict

    by_page = defaultdict(list)
    for s in spots:
        by_page[s.page].append(s)
    disputed = set()
    for t in paths:
        for a, b in itertools.pairwise(t):
            step = (b.page - a.page) // 3
            score = cost(a, b, step)
            if score is None:
                continue
            for alt in by_page[b.page]:
                if alt == b:
                    continue
                rival = cost(a, alt, step)
                if rival is not None and rival <= score + 1.0:
                    disputed.add(a)
                    break
    return disputed


def candidates(paths, disputed=frozenset()):
    """One event per marker path, even if its route cannot be resolved."""
    events = []
    for t in paths:
        if len(t) < 3:
            continue
        anchors = []
        for i, s in enumerate(t):
            x, y = estimate(t, i)
            if 208 <= s.x <= 258 and 210 <= x <= 268:
                anchors.append([s.page + 2, round(x, 2), round(y, 2)])
        if not anchors or t[-1].x < 228:
            continue
        p, x, y = min(anchors, key=lambda a: abs(a[1] - 244))
        entry, travel, reason, support = classify(t)
        flags = []
        competing = [s.page for s in t if s in disputed]
        if competing:
            flags.append("Competing spots after " + ", ".join(map(str, competing)))
        if travel == "U":
            flags.append(reason)
        if any(b.page - a.page > 3 for a, b in itertools.pairwise(t)):
            flags.append("Gap in green observations")
        if any(b.page - a.page > 6 for a, b in itertools.pairwise(t)):
            travel = "U"
            flags.append("Extended gap")
        ev = support[0] if support else t[-1]
        events.append(
            {
                "id": f"track-{len(events) + 1:04}",
                "page": p,
                "lane": t[0].lane,
                "cells": "?",
                "entry": entry,
                "travel": travel,
                "status": "Pending",
                "note": "",
                "rois": {},
                "evidence": [ev.page, ev.x, ev.y],
                "anchors": anchors,
                "track": [[s.page, s.x, s.y, s.width, s.mass] for s in t],
                "route": reason,
                "issues": flags,
            }
        )
    return events


def propose_regions(movie, events):
    """Look for a disk near each motion prediction and reserve peaks one-to-one."""
    from collections import defaultdict

    from scipy.optimize import linear_sum_assignment
    from scipy.spatial.distance import cdist

    groups = defaultdict(list)
    for e in events:
        for p, x, y in e["anchors"]:
            groups[p, e["lane"]].append((e, x, y))
    for (p, lane), group in groups.items():
        top = lane == "Top"
        y0 = 335 if top else 460
        green = {
            e["id"]: next(s[1:3] for s in e["track"] if s[0] == p - 2)
            for e, x, y in group
        }
        proposals = [{} for _ in group]
        for key, delta in [("violet", 1), ("blue", 0)]:
            a = movie.page(p - delta)[y0 : y0 + 110, 175:295].astype("f")
            smooth = nd.gaussian_filter(a, 1.65)
            contrast = smooth - nd.gaussian_filter(a, 6)
            peaks = np.argwhere(
                (smooth == nd.maximum_filter(smooth, 7)) & (contrast > 1.25)
            )
            if not len(peaks):
                continue
            centers = peaks[:, ::-1] + [175.5, y0 + 0.5]
            preds = []
            for e, x, y in group:
                g = green[e["id"]]
                preds.append([(x + g[0]) / 2, (y + g[1]) / 2] if delta else [x, y])
            dist = cdist(preds, centers)
            rows, cols = linear_sum_assignment(
                np.c_[dist, np.full((len(group), len(group)), 6.5)]
            )
            for i, j in zip(rows, cols):
                if j >= len(centers):
                    continue
                x, y = centers[j]
                # Offset into the interior away from the expected marker.
                dx, dy = centers[j] - preds[i]
                r = max(1, math.hypot(dx, dy))
                ix, iy = int(x + 1.7 * dx / r), int(y + 1.7 * dy / r)
                proposals[i][key] = [ix - 1, iy - 1, 3, 3]
                proposals[i][key + "_bg"] = [int(x) - 1, (349 if top else 546), 3, 3]
        for (e, x, y), rs in zip(group, proposals):
            if len(rs) != 4:
                continue
            if math.dist(rs["blue"][:2], rs["violet"][:2]) > 13:
                continue
            if not e["rois"] or abs(x - 244) < e["_distance"]:
                e["rois"] = rs
                e["page"] = p
                e["_distance"] = abs(x - 244)
    for e in events:
        e.pop("_distance", None)
        if not e["rois"]:
            e["issues"].append("Place regions manually")
        e["warning"] = " · ".join(e["issues"])


def analyze(movie, info, folder):
    import json

    if (movie.w, movie.h) != (1280, 800):
        raise ValueError(
            "Cathedral profile requires 1280 x 800 and the sample alignment"
        )
    greens = {b - 2 for b in info["pairs"]}
    spots = list(detect(movie, greens))
    paths = reconnect(link(spots, greens), greens)
    events = candidates(paths, disputed_links(paths, spots))
    propose_regions(movie, events)
    orphan = [
        [[s.page, s.x, s.y] for s in t]
        for t in paths
        if len(t) >= 3 and t[0].x > 260 and t[-1].x > 590
    ]
    output = {
        "source": info["sha256"],
        "profile": "Cathedral-1",
        "events": events,
        "downstream_fragments": orphan,
    }
    dest = folder / "tracks.json"
    if dest.exists() and json.loads(dest.read_text()) != output:
        raise ValueError(
            "Predictions changed. Use --project with a fresh folder to preserve existing review IDs."
        )
    dest.write_text(json.dumps(output))
    return events
