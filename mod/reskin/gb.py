#!/usr/bin/env python3
"""Turns multi-colour pixel art into 2-bit (four shade, Game Boy style) art.

Not a plain threshold.  For each image:
  1. lightness is measured perceptually (OKLab L), with a little chroma added so a saturated
     shape (a glowing moon) does not sink into a grey of the same lightness;
  2. the four levels are placed where this image's tones actually are (Lloyd-Max: 1-D k-means on
     the lightness histogram), so a dark scene still uses all four shades;
  3. pixels that fall between two levels get an ordered (Bayer 4x4) dither, but only at reduced
     strength, so flat pixel-art areas stay flat and only gradients get a pattern;
  4. the result is painted with a four-colour ramp whose hue drifts from shadow to highlight.
Alpha is kept as it is.  Nothing is resampled, so every source pixel stays one pixel.
"""
import colorsys
import numpy as np
from PIL import Image

BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float64) / 16 - 0.46875

def oklab(rgb):
    c = rgb.astype(np.float64) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    l = 0.4122214708 * c[..., 0] + 0.5363325363 * c[..., 1] + 0.0514459929 * c[..., 2]
    m = 0.2119034982 * c[..., 0] + 0.6806995451 * c[..., 1] + 0.1073969566 * c[..., 2]
    s = 0.0883024619 * c[..., 0] + 0.2817188376 * c[..., 1] + 0.6299787005 * c[..., 2]
    l, m, s = np.cbrt(l), np.cbrt(m), np.cbrt(s)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return L, a, b

def levels4(v, weights=None, iters=24):
    """Lloyd-Max quantiser: four representative lightness values for the samples v"""
    lo, hi = np.percentile(v, 1), np.percentile(v, 99)
    if hi - lo < 1e-4: return np.array([lo, lo, hi, hi])
    c = np.linspace(lo, hi, 4)
    for _ in range(iters):
        idx = np.abs(v[:, None] - c[None, :]).argmin(1)
        for k in range(4):
            sel = v[idx == k]
            if len(sel): c[k] = sel.mean()
        c.sort()
    return c

def ramp(hue, chroma=0.5, lo=0.06, hi=0.9, drift=0.06):
    """four colours from shadow to highlight; hue in 0..1, drifting towards warm in the light"""
    out = []
    for i in range(4):
        t = i / 3; v = lo + (hi - lo) * t ** 1.15; s = chroma * (1 - 0.55 * t) + 0.08
        r, g, b = colorsys.hsv_to_rgb((hue + drift * (t - 0.4)) % 1, min(1, s), v)
        out.append((int(r * 255), int(g * 255), int(b * 255)))
    return out

GREY = [(14, 14, 22), (88, 88, 104), (172, 172, 188), (255, 255, 255)]

def to_gb(im, colours=GREY, dither=0.5, chroma_boost=0.6, levels=None):
    im = im.convert("RGBA"); a = np.asarray(im); alpha = a[..., 3]
    L, A, B = oklab(a[..., :3]); v = L + chroma_boost * np.hypot(A, B)
    vis = alpha > 0
    if not vis.any(): return im
    c = levels if levels is not None else levels4(v[vis])
    # position of each pixel on the 0..3 level scale (piecewise linear between the level centres)
    pos = np.interp(v, c + np.arange(4) * 1e-9, np.arange(4))
    h, w = v.shape
    thr = np.tile(BAYER, (h // 4 + 1, w // 4 + 1))[:h, :w]
    q = np.clip(np.floor(pos + 0.5 + thr * dither), 0, 3).astype(np.uint8)
    pal = np.array(colours, dtype=np.uint8)
    out = np.dstack([pal[q], alpha])
    return Image.fromarray(out, "RGBA")
