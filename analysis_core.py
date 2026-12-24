"""Cathedral grayscale photometry. Public page numbers are one-based."""

import hashlib
import logging
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import numpy as np
import tifffile
from PIL import Image

REGIONS = ("blue", "blue_bg", "violet", "violet_bg")


class Movie:
    def __init__(self, path):
        self.path = Path(path)
        self.file = tifffile.TiffFile(path)
        self.n = len(self.file.pages)
        self.h, self.w = self.file.pages[0].shape
        self.page = lru_cache(maxsize=36)(self._read)
        self.preview = lru_cache(maxsize=48)(self._preview)

    def _read(self, number):
        if not 1 <= number <= self.n:
            raise ValueError("Page outside stack")
        p = self.file.pages[number - 1]
        if p.shape != (self.h, self.w) or p.dtype != np.uint8:
            raise ValueError(f"Expected uniform grayscale uint8 at page {number}")
        return p.asarray()

    def _preview(self, number):
        a = self.page(number)
        lo, hi = np.percentile(a[::4, ::4], [1, 99.97])
        lut = np.clip((np.arange(256) - lo) * 255 / max(hi - lo, 1), 0, 255)
        stream = BytesIO()
        Image.fromarray(lut.astype("uint8")[a]).save(stream, "PNG", compress_level=1)
        return stream.getvalue()

    def inspect(self):
        digest = hashlib.sha256()
        with self.path.open("rb") as stream:
            for block in iter(lambda: stream.read(4 << 20), b""):
                digest.update(block)
        means, timestamps = [], []
        for i, p in enumerate(self.file.pages, 1):
            try:
                means.append(round(float(self.page(i)[::16, ::16].mean()), 4))
            except Exception:
                logging.getLogger(__name__).exception("Failed decoding page %d", i)
                raise
            timestamps.append(p.tags.valueof(306))
        # For this acquisition G > V > B. Break the sequence into local
        # peaks, checking both adjacent transitions before allowing a pair.
        a = np.array(means)
        peaks = np.flatnonzero(
            np.r_[True, np.diff(a) > 1] & np.r_[np.diff(a) < -1, True]
        )
        pairs = [
            int(i + 3)
            for i in peaks
            if i + 2 < len(a)
            and a[i + 1] - a[i + 2] > 1
            and (i + 3 == len(a) or a[i + 3] - a[i + 2] > 1)
            and (i > 0 or i + 3 == len(a) or a[i + 3] > a[i + 1])
        ]
        used = {b - d for b in pairs for d in range(3)}
        return {
            "file": self.path.name,
            "sha256": digest.hexdigest(),
            "pages": self.n,
            "width": self.w,
            "height": self.h,
            "dtype": "uint8",
            "means": means,
            "timestamps": timestamps,
            "pairs": pairs,
            "version": "0.1.0",
            "unpaired": [i for i in range(1, self.n + 1) if i not in used],
        }


def pixels(roi, shape):
    """ImageJ-style ellipse, integer bounding box, pixel-center inclusion."""
    x, y, w, h = roi
    if not all(type(v) is int for v in roi) or not (2 <= w <= 20 and 2 <= h <= 20):
        raise ValueError("Invalid ellipse")
    if x < 0 or y < 0 or x + w > shape[1] or y + h > shape[0]:
        raise ValueError("Ellipse crosses frame boundary")
    j, i = np.mgrid[y : y + h, x : x + w]
    inside = ((i + 0.5 - x) * 2 / w - 1) ** 2 + ((j + 0.5 - y) * 2 / h - 1) ** 2 <= 1
    return j[inside], i[inside]


def stats(a, roi):
    j, i = pixels(roi, a.shape)
    v = a[j, i]
    return {
        "mean": float(v.mean()),
        "median": float(np.median(v)),
        "sd": float(v.std()),
        "count": int(v.size),
        "saturated": int((v == 255).sum()),
        "zeros": int((v == 0).sum()),
    }


def compute(values, slope=None, intercept=None):
    b, bg, v, vg = values
    b, v = b - bg, v - vg
    ratio = b / v if v > 0 else None
    ph = (
        slope * ratio + intercept
        if ratio is not None and slope is not None and intercept is not None
        else None
    )
    return {"B": b, "V": v, "ratio": ratio, "pH": ph}


def measure(movie, event, calibration=None):
    rois = event["rois"]
    result, flags = {}, []
    for key, roi in rois.items():
        if key not in REGIONS:
            raise ValueError("Invalid region")
        a = movie.page(event["page"] - int(key.startswith("violet")))
        result[key] = stats(a, roi)
        if result[key]["saturated"]:
            flags.append(key + " saturated")
        if result[key]["zeros"]:
            flags.append(key + " contains zeros")
    if len(result) != 4:
        return {"regions": result, "flags": flags + ["Incomplete"]}
    for key in ("blue", "violet"):
        bg = key + "_bg"
        if rois[key][2:] != rois[bg][2:]:
            flags.append(key + " unequal areas")
        masks = [set(zip(*pixels(rois[k], a.shape))) for k in (key, bg)]
        if masks[0] & masks[1]:
            raise ValueError(key + " fluid overlaps background")
    calc = compute([result[k]["mean"] for k in REGIONS], **(calibration or {}))
    for key in ("blue", "violet"):
        region, bg = result[key], result[key + "_bg"]
        noise = (
            region["sd"] ** 2 / region["count"] + bg["sd"] ** 2 / bg["count"]
        ) ** 0.5
        if region["mean"] - bg["mean"] <= 3 * noise:
            flags.append("Weak " + key)
            if key == "violet":
                calc.update(ratio=None, pH=None)
    return dict(regions=result, flags=flags, **calc)
