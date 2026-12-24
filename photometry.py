"""Image-only measurement of tracked markers for the aligned Cathedral chip."""

from collections import defaultdict

import numpy as np
from scipy import ndimage as nd
from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist


def violet_centers(a):
    """Select compact local maxima on the scale of a roughly 10 pixel disk."""
    smooth = nd.gaussian_filter(a, 1.8)
    signal = smooth - nd.gaussian_filter(a, 6)
    score = smooth + 0.6 * signal
    y, x = np.nonzero((score == nd.maximum_filter(score, 7)) & (signal > 3))
    return np.column_stack([x + 0.5, y + 0.5])


def assign(predictions, centers, limit=6.5):
    """Return unique peak matches. A dummy column permits each missing disk."""
    d = cdist(predictions, centers)
    n = len(predictions)
    rows, cols = linear_sum_assignment(np.c_[d, np.full((n, n), limit)])
    for i, j in zip(rows, cols):
        if j >= len(centers) or d[i, j] >= limit:
            continue
        rival = min(
            np.delete(d[i], j).min(initial=np.inf),
            np.delete(d[:, j], i).min(initial=np.inf),
        )
        yield i, centers[j], float(d[i, j]), rival - d[i, j] < 1.5


def register(v, b, center, delta):
    """Refine predicted V-to-B motion with local normalized cross-correlation."""
    x, y = map(int, center)
    template = v[y - 7 : y + 8, x - 7 : x + 8].astype(float)
    template -= template.mean()
    template /= max(np.linalg.norm(template), 1e-6)
    dx, dy = np.rint(delta).astype(int)
    field = b[y + dy - 10 : y + dy + 11, x + dx - 10 : x + dx + 11]
    if field.shape != (21, 21):
        return None
    windows = np.lib.stride_tricks.sliding_window_view(field, (15, 15))
    centered = windows - windows.mean(axis=(-2, -1), keepdims=True)
    similarity = (centered * template).sum(axis=(-2, -1)) / np.maximum(
        1, np.linalg.norm(centered, axis=(-2, -1))
    )
    j, i = np.mgrid[-3:4, -3:4]
    score = similarity - 0.012 * ((dx + i - delta[0]) ** 2 + (dy + j - delta[1]) ** 2)
    r, c = np.unravel_index(score.argmax(), score.shape)
    return center + [dx + c - 3, dy + r - 3], float(similarity[r, c])


def fluid_roi(center, marker, offset):
    # A three-pixel square has half-diagonal 2.12 px. Keep it within the disk.
    away = center - marker
    if np.linalg.norm(away) < 0.2:
        away = np.array([0.0, 1.0])
    target = center + 1.8 * away / np.linalg.norm(away)
    x, y = np.floor(target + offset).astype(int)
    return [int(x) - 1, int(y) - 1, 3, 3]


def background(a, center, offset, top):
    """Choose a representative patch in the adjacent clear strip, avoiding outliers."""
    x = int(center[0])
    y = (355 if top else 548) - offset[1]
    # At the lower edge of the upper reservoir the adjacent oil is
    # below the sloping wall. Follow that edge to avoid a vertical gradient.
    if top and center[1] + offset[1] > 382:
        x = min(115, x + 10)
        y = round(414 - 0.55 * (x + offset[0] - 240)) - offset[1]
    # Adjacent background rather than the darkest pixels. Match the local
    # median of patch means and penalize high within-patch variance.
    patches = np.lib.stride_tricks.sliding_window_view(
        a[y - 4 : y + 5, x - 8 : x + 9], (3, 3)
    )
    means = patches.mean(axis=(-2, -1))
    sd = patches.std(axis=(-2, -1))
    score = abs(means - np.median(means)) + 0.1 * sd
    r, c = np.unravel_index(score.argmin(), score.shape)
    return [int(x - 8 + c + offset[0]), int(y - 4 + r + offset[1]), 3, 3]


def locate(movie, events):
    """Return the best V/B location for each marker, without consulting outcomes."""
    groups = defaultdict(list)
    for event in events:
        for p, x, y in event["anchors"]:
            if 215 <= x <= 263:
                g = next(s for s in event["track"] if s[0] == p - 2)
                groups[p, event["lane"]].append(
                    (event, np.array(g[1:3]), np.array([x, y]))
                )
    choices = defaultdict(list)
    for (p, lane), group in sorted(groups.items()):
        top = lane == "Top"
        offset = np.array([170, 330 if top else 450])
        x0, y0 = offset
        v, b = [
            movie.page(n)[y0 : y0 + 125, x0 : x0 + 130].astype("f") for n in (p - 1, p)
        ]
        pred = np.array([(g + xy) / 2 - offset for _, g, xy in group])
        paired = []
        for i, center, dist, tie in assign(pred, violet_centers(v)):
            e, g, xy = group[i]
            displacement = (xy - g) / 2
            fit = register(v, b, center, displacement)
            if fit is None:
                continue
            blue, corr = fit
            if corr < 0.06:
                continue
            paired.append((i, center, blue, dist, corr, tie))
        for i, center, blue, dist, corr, tie in paired:
            e, g, xy = group[i]
            collision = any(
                i != j and np.linalg.norm(blue - other) < 7
                for j, _, other, *_ in paired
            )
            if collision:
                continue
            issues = []
            if tie:
                issues.append("Competing violet disks")
            if corr < 0.35:
                issues.append("Weak V/B alignment")
            if dist > 4.5:
                issues.append("Off-center marker")
            if np.linalg.norm(center - pred[i]) < 1:
                issues.append("Check cell clearance")
            if not any(s[0] == p + 1 for s in e["track"]):
                issues.append("Unbracketed exposure")
            rois = {}
            for key, a, c, marker in [
                ("violet", v, center, pred[i]),
                ("blue", b, blue, xy - offset),
            ]:
                rois[key] = fluid_roi(c, marker, offset)
                rois[key + "_bg"] = background(a, c, offset, top)
            # Prefer a clear, bracketed pair in the pre-sort region. No
            # ratio, travel label, or workbook coordinates enter this score.
            score = (
                abs(xy[0] - 244) / 18
                + 0.1 * dist
                + 0.8 * (1 - corr)
                + 0.6 * tie
                + 0.7 * (corr < 0.35)
                + 0.7 * ("Unbracketed exposure" in issues)
            )
            choices[e["id"]].append(
                (score, p, rois, issues, round(corr, 4), round(dist, 2))
            )
    for e in events:
        e["issues"] = [s for s in e["issues"] if s != "Place regions manually"]
        e["rois"] = {}
        e["alignment"] = e["marker_offset"] = None
        options = choices[e["id"]]
        e["pair_count"] = len(options)
        if not options:
            e["measurement_warnings"] = ["No supported V/B pair"]
            continue
        (
            _,
            e["page"],
            e["rois"],
            e["measurement_warnings"],
            e["alignment"],
            e["marker_offset"],
        ) = min(options, key=lambda o: o[0])


def occupancy(movie, e):
    """Count resolved green spots around the tracked green marker.

    Count is a marker proxy. A weak/missing marker never establishes an empty.
    """
    if not e["rois"]:
        return "?"
    p = e["page"]
    g = next(s for s in e["track"] if s[0] == p - 2)
    x, y = map(int, g[1:3])
    patch = movie.page(p - 2)[y - 10 : y + 11, x - 10 : x + 11].astype(float)
    smooth = nd.gaussian_filter(patch, 1)
    # Local maxima above robust background. Reject peaks outside the
    # projected radius and unresolved streaks elongated by motion.
    median = np.median(smooth)
    threshold = median + max(6.0, 5 * 1.4826 * np.median(abs(smooth - median)))
    j, i = np.nonzero((smooth == nd.maximum_filter(smooth, 5)) & (smooth > threshold))
    inside = (i - 10) ** 2 + (j - 10) ** 2 <= 25
    count = int(inside.sum())
    return str(count) if count and g[3] <= 14 else "?"
