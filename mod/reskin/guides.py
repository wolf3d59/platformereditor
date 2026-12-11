#!/usr/bin/env python3
"""Suggested shapes for the sprites that still need drawing (status PLACEHOLDER or STAND-IN).

Nothing here goes into the game.  Each function draws one frame of a rough suggestion at the
sprite's exact size, in the game's style (dark inside, a one-pixel light outline, a few marks).
drawboard.py shows them as a faint layer under the drawing grid, so the artist has a size, a
pose and a baseline to draw over or to ignore.  Shapes are drawn by code from the descriptions
in art.py (DESCR / STANDIN_NOTE); where a direction matters (which way a slope, flame or flipper
faces) it follows the game's own frame.

    python mod/reskin/guides.py        writes reskin/preview/guides.png (contact sheet, 3x)
"""
import csv, math, os, re, sys
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
GEN = os.path.join(ROOT, "reskin", "art", "gen")
K, WH, GR = (14, 14, 22, 255), (255, 255, 255, 255), (150, 150, 165, 255)
COL = dict(maroon=(138, 28, 51, 255), blue=(52, 72, 160, 255), purple=(104, 52, 150, 255), yellow=(242, 201, 76, 255), white=WH, grey=GR)
LIT = dict(maroon=(206, 70, 96, 255), blue=(110, 140, 230, 255), purple=(170, 110, 220, 255), yellow=COL["yellow"], white=WH, grey=GR)

def new(W, H): return Image.new("RGBA", (W, H), (0, 0, 0, 0))
def D(im): return ImageDraw.Draw(im)
def edge(im, col=WH):
    """every filled pixel that touches empty space (or the frame) becomes the outline colour"""
    W, H = im.size; a = im.getchannel("A").load(); p = im.load()
    for y in range(H):
        for x in range(W):
            if a[x, y] and any(not (0 <= u < W and 0 <= v < H) or not a[u, v] for u, v in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))): p[x, y] = col
    return im
def ink(s):
    """the variant colour a sprite name asks for"""
    for key, c in (("_red", "maroon"), ("red", "maroon"), ("hyper", "purple"), ("buzzy", "blue"), ("blue", "blue"), ("ice", "blue"), ("_b", "blue"), ("gold", "yellow")):
        if key in s: return LIT[c]
    return WH
def cur(name, i=0):
    """the art that is in the game now for another sprite"""
    return Image.open(os.path.join(GEN, f"spr_{name}_{i}.png")).convert("RGBA")
def put(im, part, x, y): im.alpha_composite(part, (int(x), int(y))); return im
def fit(part, W, H, bottom=True):
    b = part.getbbox(); part = part.crop(b) if b else part
    part = part.crop((0, 0, min(W, part.width), min(H, part.height)))
    return put(new(W, H), part, (W - part.width) // 2, H - part.height if bottom else (H - part.height) // 2)
def rot(pts, cx, cy, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]

# ------------------------------------------------------------------ building blocks
def person(W, H, i=0, hat="cap", bulk=0, robe=False, arm="down", col=WH, cx=None, base=None, ht=None, face=1, skull=False, wings=False, tail=False, ears=False, beak=False):
    im = new(W, H); d = D(im)
    cx = W // 2 if cx is None else cx; base = H - 1 if base is None else base; ht = ht or min(H - 2, 30)
    top = base - ht + 1; hr = max(3, ht // 7); hy = top + 3 + hr; sh = hy + hr + 1; hip = base - max(4, ht // 3); tw = max(2, ht // 8) + bulk; step = i % 2
    if wings:
        for sx in (-1, 1): d.polygon([(cx + sx * tw, sh + 1), (cx + sx * (tw + 7), sh - 5 + 4 * step), (cx + sx * (tw + 5), sh + 6), (cx + sx * tw, sh + 7)], fill=K)
    if tail: d.line([(cx - tw, hip + 2), (cx - tw - 4, hip + 5), (cx - tw - 6, hip + 1 + step)], fill=K, width=2)
    if robe: d.polygon([(cx - tw, sh), (cx + tw, sh), (cx + tw + 2, base), (cx - tw - 2, base)], fill=K)
    else:
        d.rectangle([cx - tw, sh, cx + tw, hip], fill=K)
        d.rectangle([cx - tw, hip, cx - 1, base - step], fill=K); d.rectangle([cx + 1, hip, cx + tw, base - (1 - step)], fill=K)
        d.rectangle([cx - tw, base - step - 1, cx, base - step], fill=K); d.rectangle([cx + 1, base - (1 - step) - 1, cx + tw + 1, base - (1 - step)], fill=K)
    ax = tw + 1; al = max(4, hip - sh - 1)
    if arm in ("down", "up", "fwd"): d.rectangle([cx - ax - 1, sh, cx - ax, sh + al], fill=K)
    if arm == "down": d.rectangle([cx + ax, sh, cx + ax + 1, sh + al], fill=K)
    if arm == "up": d.line([(cx + tw, sh + 1), (cx + tw + 3, sh - 5)], fill=K, width=3)
    if arm == "fwd": d.line([(cx + tw, sh + 2), (cx + tw + 5, sh + 2 - step)], fill=K, width=3)
    if arm == "out":
        d.line([(cx - tw, sh + 1), (cx - tw - 5, sh - 1 + 3 * step)], fill=K, width=3); d.line([(cx + tw, sh + 1), (cx + tw + 5, sh + 2 - 3 * step)], fill=K, width=3)
    d.ellipse([cx - hr, hy - hr, cx + hr, hy + hr], fill=K)
    if ears: d.ellipse([cx - hr - 2, hy - hr - 2, cx - hr + 2, hy - hr + 2], fill=K); d.ellipse([cx + hr - 2, hy - hr - 2, cx + hr + 2, hy - hr + 2], fill=K)
    if beak: d.polygon([(cx + hr - 1, hy - 1), (cx + hr + 4, hy + 1), (cx + hr - 1, hy + 2)], fill=K)
    t = hy - hr
    if hat == "cap": d.rectangle([cx - hr, t - 1, cx + hr, t + 1], fill=K); d.rectangle([cx, t + 1, cx + hr + 3, t + 2], fill=K)
    elif hat == "fedora": d.rectangle([cx - hr + 1, t - 3, cx + hr - 1, t], fill=K); d.rectangle([cx - hr - 2, t, cx + hr + 2, t + 1], fill=K)
    elif hat == "hood": d.polygon([(cx - hr - 1, hy + hr), (cx - hr - 1, hy - 1), (cx, t - 3), (cx + hr + 1, hy - 1), (cx + hr + 1, hy + hr)], fill=K)
    elif hat == "mitre": d.polygon([(cx - hr, t + 2), (cx, t - 4), (cx + hr, t + 2)], fill=K)
    elif hat == "crown": d.polygon([(cx - hr, t + 1), (cx - hr, t - 3), (cx - 2, t - 1), (cx, t - 4), (cx + 2, t - 1), (cx + hr, t - 3), (cx + hr, t + 1)], fill=K)
    elif hat == "horns": d.line([(cx - hr + 1, t + 1), (cx - hr - 1, t - 3)], fill=K, width=2); d.line([(cx + hr - 1, t + 1), (cx + hr + 1, t - 3)], fill=K, width=2)
    elif hat == "wizard": d.polygon([(cx - hr - 2, t + 2), (cx + 1, t - 6), (cx + hr + 2, t + 2)], fill=K)
    elif hat == "veil": d.polygon([(cx - hr - 1, hy + hr + 4), (cx - hr - 1, hy - 2), (cx, t - 1), (cx + hr + 1, hy - 2), (cx + hr + 1, hy + hr + 4)], fill=K)
    edge(im, col); d = D(im)
    if hat in ("cap", "fedora"): d.line([(cx - hr, t + 2), (cx + hr, t + 2)], fill=col)
    if skull:
        d.rectangle([cx - 2, hy - 1, cx - 1, hy], fill=col); d.rectangle([cx + 1, hy - 1, cx + 2, hy], fill=col)
        for yy in range(sh + 2, hip, 2): d.line([(cx - tw + 1, yy), (cx + tw - 1, yy)], fill=col)
    elif face: d.point([(cx, hy), (cx + hr - 2, hy)], fill=col)
    if robe and hip - sh > 5: d.line([(cx, sh + 3), (cx, base - 2)], fill=col)
    return im, dict(cx=cx, sh=sh, hy=hy, hr=hr, tw=tw, hip=hip, base=base, top=top)

def shell(W, H, i=0, col=WH, spiral=True, down=False, spikes=False):
    im = new(W, H); d = D(im); x0 = (W - 14) // 2; y0 = H - 13
    d.pieslice([x0, y0, x0 + 13, y0 + 20], 180, 360, fill=K); d.rectangle([x0 + 1, y0 + 10, x0 + 12, y0 + 12], fill=K)
    if spikes:
        for k in range(3): d.polygon([(x0 + 2 + k * 4, y0 + 2), (x0 + 4 + k * 4, y0 - 3), (x0 + 6 + k * 4, y0 + 2)], fill=K)
    edge(im, col); d = D(im)
    d.line([(x0 + 1, y0 + 9), (x0 + 12, y0 + 9)], fill=col)
    if spiral:
        a = 90 * i; d.arc([x0 + 3, y0 + 2, x0 + 10, y0 + 8], a, a + 250, fill=col); d.point((x0 + 6 + (i % 2), y0 + 5), fill=col)
    else:
        for k in range(3): d.point((x0 + 3 + k * 4, y0 + 5 + (k + i) % 2), fill=col)
    return im.transpose(Image.FLIP_TOP_BOTTOM) if down else im

def flame(W, H, t=1.0, wob=0, col="yellow"):
    """a flame lying along x: root at the left, tip at the right, t = how far it has grown"""
    im = new(W, H); d = D(im); L = max(4, int(W * t)); m = H / 2 - 0.5; r = H / 2 - 1
    d.ellipse([0, m - r, min(L, 2 * r), m + r], fill=K); d.polygon([(r, m - r), (L - 1, m + wob), (r, m + r)], fill=K)
    if L > H: d.polygon([(L * .45, m - r * .7), (L * .7, m - r - 1 + wob), (L * .62, m - 1)], fill=K); d.polygon([(L * .45, m + r * .7), (L * .7, m + r + 1 - wob), (L * .62, m + 1)], fill=K)
    edge(im, COL[col]); d = D(im)
    if L > 8: d.line([(3, m), (L * .55, m)], fill=COL["maroon"]); d.line([(3, m + 1), (L * .4, m + 1)], fill=COL["maroon"])
    return im
def face_to(im, where):
    """where the tip of a left-to-right drawing should point"""
    return {"right": im, "left": im.transpose(Image.FLIP_LEFT_RIGHT), "up": im.transpose(Image.ROTATE_90), "down": im.transpose(Image.ROTATE_270)}[where]
def wing(up, col=WH, w=10, h=10):
    im = new(w, h); d = D(im)
    d.polygon([(0, h - 3), (w - 1, 1 if up else h - 6), (w - 2, h - 4 if up else h - 1), (w // 2, h - 2), (0, h - 1)], fill=K); edge(im, col)
    D(im).line([(2, h - 3), (w - 3, 3 if up else h - 4)], fill=col); return im
def blocky(W=16, H=16, col=WH):
    im = new(W, H); d = D(im); d.rectangle([0, 0, W - 1, H - 1], fill=K, outline=col)
    for x, y in ((2, 2), (W - 3, 2), (2, H - 3), (W - 3, H - 3)): d.point((x, y), fill=col)
    return im
def small(im, size=8):
    """shrink a sprite to an icon without smoothing: each output pixel takes the brightest of its cell"""
    b = im.getbbox(); im = im.crop(b) if b else im; k = max(1, math.ceil(max(im.size) / size)); o = new(math.ceil(im.width / k), math.ceil(im.height / k)); p = im.load(); q = o.load()
    for y in range(o.height):
        for x in range(o.width):
            cell = [p[u, v] for u in range(x * k, min(im.width, x * k + k)) for v in range(y * k, min(im.height, y * k + k)) if p[u, v][3]]
            if cell: q[x, y] = max(cell, key=lambda c: c[0] + c[1] + c[2])
    return o
def slab(W, H, col=WH, y0=0, h=None):
    im = new(W, H); h = h or H; d = D(im); d.rectangle([0, y0, W - 1, y0 + h - 1], fill=K, outline=col)
    for x in range(4, W - 2, 6): d.point((x, y0 + 2), fill=col)
    return im
def skull(W, H, col=WH):
    im = new(W, H); d = D(im); d.ellipse([0, 0, W - 1, H * 0.72], fill=K); d.rectangle([W * .25, H * .55, W * .75 - 1, H - 1], fill=K); edge(im, col); d = D(im)
    e = max(1, W // 6); d.rectangle([W * .25, H * .3, W * .25 + e, H * .3 + e], fill=col); d.rectangle([W * .75 - e - 1, H * .3, W * .75 - 1, H * .3 + e], fill=col)
    for x in range(int(W * .33), int(W * .7), 2): d.line([(x, H * .72), (x, H - 2)], fill=col)
    return im

# ------------------------------------------------------------------ one function per family: f(short name, frame, frames, W, H)
def g_qblock_spiked(s, i, n, W, H):
    im = new(W, H); d = D(im)
    for a in range(0, 360, 45): d.polygon(rot([(-4, -7), (0, -15), (4, -7)], 15.5, 15.5, a), fill=K)
    edge(im); return put(im, cur("qblock", i), 8, 8)
def g_qblock_winged(s, i, n, W, H):
    im = new(W, H); up = i % 2 == 0; w = wing(up)
    put(im, w.transpose(Image.FLIP_LEFT_RIGHT), 1, 6 if up else 9); put(im, w, W - 11, 6 if up else 9); return put(im, cur("qblock", i), 11, 10)
ITEM = dict(flower="fireflower", hammer="hammersuit", boomerang="boomerangflower", leaf="leaf", star="star", bomb="bobomb", shell="shell", switch="pswitch", kuribo="kuriboshoe", female="supercrown")
def g_itemblock(s, i, n, W, H):
    im = blocky(col=GR); ic = small(cur(ITEM[s[:-5]]), 10); return put(im, ic, (16 - ic.width) // 2, (16 - ic.height) // 2)
def _seg(W, H, i, r, col=WH, feet=True):
    im = new(W, H); d = D(im); cx = W // 2; cy = H - 3 - r
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=K)
    if feet: d.rectangle([cx - 4 + (i % 2), H - 3, cx - 2 + (i % 2), H - 1], fill=K); d.rectangle([cx + 2 - (i % 2), H - 3, cx + 4 - (i % 2), H - 1], fill=K)
    return im, cx, cy
def g_wiggler(s, i, n, W, H):
    mad = "mad" in s; col = LIT["maroon"] if mad else WH
    if "body" in s:
        im, cx, cy = _seg(W, H, i, 5, col); edge(im, col); D(im).ellipse([cx - 1, cy - 1, cx + 1, cy + 1], outline=col); return im
    if "flower" in s:
        im = new(W, H); d = D(im)
        for a in range(0, 360, 72): x, y = rot([(0, -3)], 3.5, 4, a)[0]; d.ellipse([x - 1, y - 1, x + 1, y + 1], fill=COL["purple"])
        d.point((3, 4), fill=COL["yellow"]); d.point((4, 4), fill=COL["yellow"]); return im
    im, cx, cy = _seg(W, H, i, 6, col); d = D(im)
    d.line([(cx - 2, cy - 5), (cx - 4, cy - 10 + i % 2)], fill=K, width=2); d.line([(cx + 2, cy - 5), (cx + 4, cy - 10 + (i + 1) % 2)], fill=K, width=2)
    edge(im, col); d = D(im); d.rectangle([cx - 3, cy - 2, cx - 2, cy - 1], fill=col); d.rectangle([cx + 2, cy - 2, cx + 3, cy - 1], fill=col)
    if mad:
        d.line([(cx - 4, cy - 4), (cx - 1, cy - 3)], fill=col); d.line([(cx + 4, cy - 4), (cx + 1, cy - 3)], fill=col)
        for x in range(cx - 3, cx + 4, 2): d.point((x, cy + 3), fill=WH)
    else: d.line([(cx - 2, cy + 3), (cx + 2, cy + 3)], fill=col)
    return im
def g_torpedolaunch(s, i, n, W, H):
    im = blocky(W, H); d = D(im); d.rectangle([5, 5, W - 6, H - 6], outline=WH); d.rectangle([8, 12, W - 9, H - 6], fill=(0, 0, 0, 255), outline=WH)
    return put(im, skull(8, 7), 12, 14)
def g_torpedoglove(s, i, n, W, H):
    im = new(W, H); d = D(im); d.rectangle([13, 0, 18, 18], fill=K)
    if i % 2: d.polygon([(9, 17), (22, 17), (24, 23), (17, 25), (12, 22)], fill=K)
    else: d.rectangle([11, 17, 20, 24], fill=K)
    edge(im); d = D(im)
    for x in (14, 17): d.line([(x, 20), (x, 23)], fill=WH)
    return im
def g_torpedoted(s, i, n, W, H):
    im = new(W, H); d = D(im); d.ellipse([0, 2, 12, 13], fill=K); d.rectangle([6, 2, 25, 13], fill=K); d.polygon([(25, 2), (30, 0), (30, 15), (25, 13)], fill=K)
    edge(im); d = D(im); d.line([(22, 3), (22, 12)], fill=WH); d.rectangle([5, 5, 6, 7], fill=WH); d.rectangle([10, 5, 11, 7], fill=WH); d.line([(5, 10), (11, 10)], fill=WH)
    d.line([(31, 3 + 5 * (i % 2)), (31, 7 + 5 * (i % 2))], fill=WH); return im
def _bloom(W, H, opened, ember=False):
    im = new(W, H); d = D(im); cx = W // 2; by = H - 1
    for k, a in enumerate((-70, -35, 0, 35, 70)):
        aa = a * (0.7 + 0.5 * opened); L = H * (0.72 if H > 20 else 0.8)
        d.polygon(rot([(-4, 0), (0, -L), (4, 0)], cx, by - 2, aa), fill=K)
    d.ellipse([cx - 7, by - 7, cx + 7, by + 3], fill=K); edge(im, LIT["maroon"]); d = D(im)
    d.line([(cx - 4, by - 3), (cx + 4, by - 3)], fill=LIT["maroon"])
    if ember:
        for x, y in ((cx - 9, 3), (cx - 3, 1), (cx + 4, 2), (cx + 10, 4)): d.rectangle([x, y, x + 1, y + 1], fill=COL["yellow"])
    return im
def g_lavalotus(s, i, n, W, H): return _bloom(W, H, 0.3 + 0.4 * (i % 2), ember="spit" in s)
def g_vulcanolotus(s, i, n, W, H): return _bloom(W, H, 0.5 + 0.5 * math.sin(2 * math.pi * i / n), ember=i >= n * 0.75)
def g_giantspike(s, i, n, W, H):
    im = new(W, H); d = D(im); d.polygon([(4, H - 1), (W // 2 - 1, 0), (W // 2, 0), (W - 5, H - 1)], fill=K); edge(im); d = D(im)
    d.line([(W // 2 - 4, H - 1), (W // 2 - 1, 30)], fill=GR)
    for y in range(40, H, 40): d.line([(W // 2 - 1 - (y * 20 // H), y), (W // 2 + (y * 20 // H), y - 6)], fill=GR)
    return im
def g_mechakoopa(s, i, n, W, H):
    hold = "hold" in s; im = new(W, H); d = D(im); b = H - 1; st = i % 2
    d.pieslice([4, b - 17 if not hold else b - 13, 19, b + 5], 180, 360, fill=K); d.rectangle([4, b - 6, 19, b - 3], fill=K)
    d.ellipse([16, b - 13 if not hold else b - 10, 25, b - 4], fill=K)
    d.rectangle([0, b - 12, 4, b - 11], fill=K); d.rectangle([0, b - 15 + 3 * (i % 2 if not hold else 1), 1, b - 8 - 3 * ((i + 1) % 2 if not hold else 0)], fill=K)
    if not hold: d.rectangle([6 + st, b - 3, 9 + st, b], fill=K); d.rectangle([14 - st, b - 3, 17 - st, b], fill=K)
    edge(im); d = D(im); d.point([(21, b - 9 if not hold else b - 7), (23, b - 9 if not hold else b - 7)], fill=WH)
    for x in (8, 12, 16): d.line([(x, b - 12 if not hold else b - 9), (x, b - 7)], fill=GR)
    return im
def g_engine(s, i, n, W, H):
    vert = s.startswith("v"); two = "2" in s; L, T = (H, W) if vert else (W, H)
    t = (i + 1) / (n + 1) * 0.8 if "start" in s else 1.0
    fl = flame(L, T, t, wob=(1 if i % 2 else -1) if "start" not in s else 0)
    return face_to(fl, ("down" if two else "up") if vert else ("right" if two else "left")) if not vert else _vflame(fl, two, W, H)
def _vflame(fl, two, W, H):
    im = fl.transpose(Image.ROTATE_270 if two else Image.ROTATE_90)       # engine2 burns down from the top, engine up from the bottom
    return im
def g_rockydead(s, i, n, W, H): return fit(cur("rockywrench").transpose(Image.FLIP_TOP_BOTTOM), W, H, bottom=False)
def g_wrench(s, i, n, W, H):
    im = new(W, H); d = D(im); a = 30 * i
    d.line(rot([(-3, 0), (3, 0)], 3.5, 3.5, a), fill=WH, width=1)
    for sx in (-1, 1):
        for sy in (-1, 1): x, y = rot([(sx * 3, sy)], 3.5, 3.5, a)[0]; d.point((round(x), round(y)), fill=WH)
    return im
def g_magic(s, i, n, W, H):
    im = new(W, H); d = D(im); c = [COL["yellow"], LIT["purple"], LIT["blue"]][i % 3]
    if "circles" in s: d.ellipse([1, 0, 6, 5], outline=c); d.polygon([(3, 6), (7, 11), (0, 11)], outline=LIT["purple"]); d.rectangle([1, 12, 6, 15], outline=LIT["blue"])
    elif "ring" in s: d.ellipse([i % 2, i % 2, W - 1 - i % 2, H - 1 - i % 2], outline=c); d.ellipse([4, 4, W - 5, H - 5], outline=LIT["purple"])
    else:
        d.ellipse([1, 1, W - 2, H - 2], fill=K); edge(im, LIT["purple"]); d = D(im); x, y = rot([(0, -4)], W / 2 - .5, H / 2 - .5, 90 * i)[0]
        d.rectangle([x - 1, y - 1, x + 1, y + 1], fill=COL["yellow"]); d.point((W // 2, H // 2), fill=WH)
    return im
def g_wheel(s, i, n, W, H):
    im = new(W, H); d = D(im); cx, cy = W / 2 - .5, H / 2 - .5
    for a in range(0, 360, 45): d.line([(cx, cy)] + rot([(0, -40)], cx, cy, a), fill=K, width=5)
    d.ellipse([0, 0, W - 1, H - 1], outline=K, width=6); d.ellipse([cx - 9, cy - 9, cx + 9, cy + 9], fill=K); edge(im); D(im).ellipse([cx - 3, cy - 3, cx + 3, cy + 3], outline=WH); return im
def g_bro(s, i, n, W, H):
    throw = "throw" in s or "spit" in s; kind = s.split("bro")[0]; bulk = 3 if kind == "sledge" else 1
    cx = (W // 2 - 2) if throw and kind != "fire" else None
    im, m = person(W, H, i, "cap", bulk, arm="up" if throw and kind != "fire" else "fwd" if kind == "fire" else "down", cx=cx, ht=min(H - 2, 30) if kind != "sledge" or not throw else 31)
    d = D(im); hx, hy_ = m["cx"] + m["tw"] + 3, m["sh"] - 6
    if kind in ("hammer", "sledge") and throw:
        k = 3 if kind == "sledge" else 2; d.rectangle([hx - k, hy_ - 2 * k, hx + k, hy_ - 1], fill=K, outline=WH); d.line([(hx, hy_), (hx, hy_ + 3)], fill=WH)
    if kind == "boomerang" and throw: d.arc([hx - 4, hy_ - 6, hx + 4, hy_ + 2], 180, 30, fill=COL["yellow"], width=2)
    if kind == "fire":
        d.rectangle([m["cx"] + m["hr"] - 1, m["hy"] - 5, m["cx"] + m["hr"], m["hy"] - 4], fill=COL["yellow"])
        if throw: d.polygon([(m["cx"] + m["hr"], m["hy"] + 1), (W - 1, m["hy"] - 1), (W - 1, m["hy"] + 3)], fill=COL["yellow"])
    return im
def g_flyingbro(s, i, n, W, H):
    if "platform" in s:
        im = put(new(W, H), slab(32, 8), 11, H - 8); w = wing(i % 2 == 0, w=12, h=14)
        put(im, w.transpose(Image.FLIP_LEFT_RIGHT), 0, 4 if i % 2 == 0 else 10); return put(im, w, W - 12, 4 if i % 2 == 0 else 10)
    return person(W, H, i, "cap", 2, arm="out", ht=28)[0]
def g_lightning(s, i, n, W, H):
    im = new(W, H); D(im).polygon([(9, 0), (3, 8), (7, 8), (5, 15), (12, 6), (8, 6), (11, 0)], fill=COL["yellow"]); return im
def g_wfall(s, i, n, W, H):
    im = new(W, H); d = D(im); d.rectangle([0, 0, 15, 15], fill=(20, 44, 70, 255))
    for x in range(16):
        ph = (x * 7) % 16
        if x % 3 != 1:
            for y in range(16):
                if (y - i * 4 + ph) % 16 < 9: im.putpixel((x, y), LIT["blue"] if x % 4 else WH)
    if "top" in s:
        for x in range(16): d.line([(x, 0), (x, 2 + ((x + i) % 3 == 0))], fill=WH)
    return im
def g_lavaslope(s, i, n, W, H):
    im = new(W, H); d = D(im); p = im.load(); right = s.endswith("r")
    for x in range(W):
        xx = x if right else W - 1 - x; top = int((H // 2 + 2) * (1 - xx / (W - 1))) + 2 + (1 if (x + i * 2) % 6 < 2 else 0)
        for y in range(top, H): p[x, y] = COL["maroon"] if (x + 2 * y + i * 3) % 7 else LIT["maroon"]
        p[x, top] = COL["yellow"]
    return im
def g_platformspin(s, i, n, W, H):
    im = new(W, H); d = D(im); cx, cy = 27.5, 27.5; ends = [rot([(0, -19)], cx, cy, 20 * i + 120 * k)[0] for k in range(3)]
    for x, y in ends: d.line([(cx, cy), (x, y)], fill=GR)
    d.ellipse([cx - 3, cy - 3, cx + 3, cy + 3], fill=K, outline=WH)
    for x, y in ends: put(im, slab(16, 5), max(0, min(W - 16, x - 8)), max(0, min(H - 5, y - 2)))
    return im
def g_arrowplatform(s, i, n, W, H):
    im = slab(W, H); d = D(im); c = COL["yellow"]; cx, cy = 15.5, 7.5
    if i < 4: d.polygon(rot([(-4, 2), (0, -4), (4, 2)], cx, cy, 90 * i), fill=c); d.line(rot([(0, 0), (0, 5)], cx, cy, 90 * i), fill=c, width=2)
    return im
def g_movingpipe(s, i, n, W, H):
    im = new(W, H); d = D(im); d.rectangle([0, 0, W - 1, 9], fill=K, outline=WH); d.rectangle([2, 9, W - 3, H - 1], fill=K, outline=WH)
    d.line([(5 + i, 2), (5 + i, 7)], fill=GR); d.line([(7, 11), (7, H - 2)], fill=GR); return im
def g_bouncer(s, i, n, W, H):
    im = new(W, H); d = D(im); sag = round(9 * math.sin(2 * math.pi * i / n)); pts = [(x, 14 + sag * math.sin(math.pi * x / (W - 1))) for x in range(0, W, 3)] + [(W - 1, 14)]
    d.line(pts, fill=WH, width=2); d.rectangle([0, 12, 2, 17], fill=WH); d.rectangle([W - 3, 12, W - 1, 17], fill=WH); return im
def g_movingsaw(s, i, n, W, H):
    im = new(W, H); d = D(im); d.rectangle([6, 14, 9, H - 1], fill=K)
    for a in range(0, 360, 45): d.polygon(rot([(-2, -5), (1, -8), (2, -5)], 7.5, 7.5, a), fill=K)
    d.ellipse([2, 2, 13, 13], fill=K); edge(im); D(im).ellipse([6, 6, 9, 9], outline=WH); return im
def g_bubble(s, i, n, W, H):
    im = new(W, H); d = D(im); o = i % 2; d.ellipse([2 + o, 2 - o + 1, W - 3 - o, H - 3 + o - 1], outline=LIT["blue"]); d.arc([6, 6, 14, 14], 180, 270, fill=WH)
    if "coin" in s: put(im, cur("coin", i % 2), 8, 8)
    return im
def g_propellerblock(s, i, n, W, H):
    im = put(new(W, H), blocky(), 0, 5); d = D(im); w = [7, 4, 1, 4][i % 4]; d.line([(7, 2), (7, 5)], fill=WH); d.line([(8, 2), (8, 5)], fill=WH); d.rectangle([7 - w, 1, 8 + w, 2], fill=WH); return im
def g_walltriangle(s, i, n, W, H):
    im = new(W, H); d = D(im); pts = [(0, 15), (15, 15), (15, 0)]
    if s.endswith("l"): pts = [(15 - x, y) for x, y in pts]
    if "_i" in s: pts = [(x, 15 - y) for x, y in pts]
    d.polygon(pts, fill=K); edge(im); return im
def g_flippers(s, i, n, W, H):
    side = s.split("_")[1]; im = new(64, 32); d = D(im); a = [8, 28, 48, 28][i % 4]
    for sx in (1, -1):
        px = 4 if sx == 1 else 59; tip = rot([(sx * 24, 0)], px, 5, sx * a)[0]
        d.line([(px, 5), tip], fill=K, width=7); d.ellipse([px - 4, 1, px + 4, 9], fill=K); d.ellipse([tip[0] - 3, tip[1] - 3, tip[0] + 3, tip[1] + 3], fill=K)
    edge(im); d = D(im); d.point([(4, 5), (59, 5)], fill=WH)
    return {"top": im, "bottom": im.transpose(Image.FLIP_TOP_BOTTOM), "left": im.transpose(Image.ROTATE_270).transpose(Image.FLIP_LEFT_RIGHT), "right": im.transpose(Image.ROTATE_270)}[side]
def g_powsquish(s, i, n, W, H):
    im = new(W, H); d = D(im); d.rectangle([4 - i % 2, 12, W - 5 + i % 2, H - 1], fill=K, outline=LIT["blue"])
    for x in (8, 16, 24, 32): d.line([(x, 10), (x + (x - 20) // 4, 2 + (i % 2))], fill=COL["yellow"])
    return im
def g_bosslock(s, i, n, W, H): return skull(W, H, COL["yellow"])
def g_hammer2(s, i, n, W, H):
    im = new(8, 16); d = D(im); d.rectangle([1, 1, 6, 5], fill=K, outline=WH); d.line([(3, 6), (3, 14)], fill=WH); d.line([(4, 6), (4, 14)], fill=WH)
    return fit(im.rotate(-90 * i, expand=True), W, H, bottom=False)
def g_minibomb(s, i, n, W, H):
    im = new(W, H); d = D(im); d.ellipse([0, 3, 7, 10], fill=K); edge(im); d = D(im); d.line([(4, 3), (5, 1)], fill=WH); d.point((6 - i % 2, i % 2), fill=COL["yellow"]); d.point((2, 5), fill=WH); return im
def g_shuriken(s, i, n, W, H):
    im = new(W, H); d = D(im); d.polygon([(3, 0), (4, 3), (7, 3), (4, 4), (4, 7), (3, 4), (0, 4), (3, 3)], fill=WH); d.point((3, 3), fill=K); return im
def g_warp(s, i, n, W, H):
    im = new(W, H); d = D(im); c = COL["yellow"]; top = "top" in s
    for k in range(0, (W if top else H), 4): d.point((k, 0) if top else (0, k), fill=c); d.point((k, H - 1) if top else (W - 1, k), fill=c)
    if top: d.rectangle([14, 2, 17, 10], fill=c); d.polygon([(11, 9), (20, 9), (15.5, 14)], fill=c)
    else: d.rectangle([2, 14, 10, 17], fill=c); d.polygon([(9, 11), (9, 20), (14, 15.5)], fill=c)
    return im
def g_challenge_arrow(s, i, n, W, H):
    im = new(W, H); D(im).polygon([(1, 1), (7, 6.5), (1, 12)], fill=COL["yellow"]); return im

def g_statue(s, i, n, W, H):
    im, m = person(W, H, 0, "fedora", 1, col=GR, ht=27, base=H - 4, face=0); d = D(im); d.rectangle([1, H - 3, W - 2, H - 1], fill=K, outline=GR); return im
def g_shell(s, i, n, W, H): return shell(W, H, i, ink(s) if "inshell" not in s else LIT["maroon"], spiral="buzzy" not in s, down=s.endswith("down"))
def g_koopa(s, i, n, W, H):
    col = ink(s); im = new(W, H); d = D(im); b = H - 1; st = i % 2; net = s.startswith("net"); para = s.startswith("para")
    if net and "turn" not in s:                           # seen from behind, clinging: shell in the middle, limbs spread
        d.ellipse([3, 10, 12, 24], fill=K); d.ellipse([5, 3, 10, 10], fill=K)
        for sx in (-1, 1): d.line([(7.5 + sx * 4, 13), (7.5 + sx * 7, 9 + 2 * st)], fill=K, width=2); d.line([(7.5 + sx * 3, 23), (7.5 + sx * 6, 28 - 2 * st)], fill=K, width=2)
        edge(im, col); d = D(im); d.arc([5, 13, 10, 20], 0, 270, fill=col); return im
    if para: wy = 6 if i % 2 == 0 else 11; d.polygon([(4, 16), (0, wy), (3, wy + 2), (6, 14)], fill=K)
    d.ellipse([1, 13, 11, 27], fill=K)                    # shell on the back
    d.rectangle([8, 9, 12, 26], fill=K); d.ellipse([7, 2, 15, 11], fill=K)      # neck, head
    d.line([(11, 2), (12, 0)], fill=K); d.line([(14, 3), (15, 1)], fill=K)        # eye stalks
    d.rectangle([4 + st, b - 4, 8 + st, b], fill=K); d.rectangle([9 - st, b - 4 + st, 14 - st, b], fill=K)
    d.rectangle([12, 15, 14, 16 + st], fill=K)
    edge(im, col); d = D(im); d.arc([3, 16, 9, 24], 90 * i, 90 * i + 250, fill=col); d.point((12, 6), fill=col); d.line([(11, 9), (14, 9)], fill=col)
    return im
def g_tendril(s, i, n, W, H):
    im = new(W, H); d = D(im); o = 2 + 3 * (i % 2); d.rectangle([6, 12, 9, H - 1], fill=K); d.pieslice([1, 0, 14, 15], 270 + o * 6, 270 - o * 6 + 360, fill=K); edge(im); d = D(im)
    for x in (4, 11): d.point((x, 7), fill=WH)
    d.line([(4, H - 5), (11, H - 5)], fill=GR); return im
def g_bat(s, i, n, W, H):
    im = new(W, H); d = D(im)
    if "fly" in s:
        up = i % 2 == 0
        for sx in (-1, 1): d.polygon([(7.5 + sx * 2, 7), (7.5 + sx * 8, 2 if up else 10), (7.5 + sx * 6, 8 if up else 13), (7.5 + sx * 3, 10)], fill=K)
        d.ellipse([4, 4, 11, 12], fill=K)
    else: d.polygon([(3, 0), (12, 0), (11, 11), (7.5, 15), (4, 11)], fill=K)       # hanging, wings wrapped
    d.polygon([(5, 5), (5, 2), (7, 4)], fill=K); d.polygon([(10, 5), (10, 2), (8, 4)], fill=K)
    edge(im); d = D(im); ey = 7 if "fly" in s else 10; d.point([(6, ey), (9, ey)], fill=COL["yellow"]); return im
def g_blargg_eye(s, i, n, W, H):
    im = new(W, H); d = D(im); d.pieslice([0, 4, 16, 26], 180, 360, fill=K); edge(im, LIT["maroon"]); d = D(im)
    for x in (4, 10):
        if i % 2: d.line([(x, 10), (x + 2, 10)], fill=COL["yellow"])
        else: d.rectangle([x, 8, x + 2, 11], fill=COL["yellow"]); d.point((x + 1, 10), fill=K)
    return im
def g_nipper(s, i, n, W, H):
    im = new(W, H); d = D(im); j = 3 if "jump" in s else 0; o = 20 + 25 * (i % 2)
    d.pieslice([2, 1, 13, 12 + j // 2], 270 + o, 270 - o + 360, fill=K); d.rectangle([7, 11, 8, 15], fill=K); d.polygon([(8, 14), (13, 11 + j), (11, 15)], fill=K); d.polygon([(7, 14), (2, 11 + j), (4, 15)], fill=K)
    edge(im); d = D(im); d.point([(5, 8), (10, 8)], fill=WH); return im
def g_dirt(s, i, n, W, H):
    im = new(W, H); d = D(im); r = 5 + (i % 2) + (2 if "2" in s else 0); d.pieslice([7.5 - r - 2, 15 - r, 7.5 + r + 2, 15 + r], 180, 360, fill=K); edge(im, GR); d = D(im)
    for x, y in ((5, 13), (9, 12), (11, 14), (7, 10 + i % 2)): d.point((x, y), fill=WH)
    return im
def g_newt_sq(s, i, n, W, H): return fit(cur("dinotorch").resize((16, 6), Image.NEAREST), W, H)
def g_dinoflame(s, i, n, W, H): return flame(W, H, (i + 1) / n if "st" in s else 1.0, wob=1 if i % 2 else -1)
def g_drybones(s, i, n, W, H): return person(W, H, i, None, 0, skull=True, arm="fwd")[0]
def g_magikoopa(s, i, n, W, H):
    im, m = person(W, H, i, "wizard", 1, robe=True, arm="fwd", col=LIT["blue"], cx=10); d = D(im); x = m["cx"] + m["tw"] + 6
    d.line([(x, m["sh"] + 2), (x + 3, m["sh"] - 4)], fill=WH); d.point((x + 3, m["sh"] - 6 + i % 2), fill=COL["yellow"]); return im
def g_idol(s, i, n, W, H):
    c = COL["yellow"]; im = new(W, H); d = D(im); d.rectangle([2, H - 5, W - 3, H - 1], fill=K); d.ellipse([4, 3, W - 5, 18], fill=K); d.rectangle([6, 14, W - 7, H - 5], fill=K)
    for k in range(4): d.line([(7 + k * 3, 16), (6 + k * 3 + (k % 2) * 2, 24 + i % 2)], fill=K, width=2)
    edge(im, c); d = D(im); d.rectangle([8, 9, 9, 10], fill=c); d.rectangle([14, 9, 15, 10], fill=c)
    for k in range(4): d.line([(7 + k * 3, 17), (7 + k * 3, 23)], fill=c)
    return im
def g_parachute(s, i, n, W, H):
    im = new(W, H); d = D(im); sw = [0, 2, 0, -2][i % 4]; d.pieslice([4 + sw, 0, 27 + sw, 24], 180, 360, fill=K); edge(im); d = D(im)
    for x in (4, 12, 19, 27): d.line([(x + sw, 12), (15.5, 20)], fill=GR)
    for x in (11, 20): d.arc([x - 7 + sw, 1, x + 7 + sw, 23], 250, 290, fill=WH)
    return put(im, cur("bobomb", i % 2), 8, 16)
def _bullet(col=WH):
    im = new(16, 16); d = D(im); d.ellipse([1, 2, 13, 13], fill=K); d.rectangle([7, 2, 15, 13], fill=K); edge(im, col); d = D(im)
    d.line([(12, 3), (12, 12)], fill=col); d.rectangle([4, 5, 5, 7], fill=col); d.line([(3, 10), (7, 10)], fill=col); return im
def g_bullet(s, i, n, W, H):
    b = _bullet()
    if "diagonal" in s: return [b.rotate(-45), b.rotate(45), b.rotate(135), b.rotate(-135)][i % 4]
    return b
def g_cannon(s, i, n, W, H):
    im = new(W, H); d = D(im); r = i % 2
    if s == "diacannon":
        d.polygon(rot([(-4, -2), (-4, -10), (4, -10), (4, -2)], 7.5, 9, 45 if i % 2 == 0 else -45), fill=K); d.ellipse([2, 5, 13, 15], fill=K); edge(im); return im
    if s == "sidecannon":
        d.rectangle([0 + r, 9, 31 - r, 22], fill=K); d.rectangle([8, 4, 23, 27], fill=K); edge(im); d = D(im); d.ellipse([12, 12, 19, 19], outline=WH); d.line([(3, 9), (3, 22)], fill=WH); d.line([(28, 9), (28, 22)], fill=WH); return im
    for a in (0, 90, 180, 270): d.polygon(rot([(-5, -6), (-5, -15 + r), (5, -15 + r), (5, -6)], 15.5, 15.5, a + (0 if i % 2 else 0)), fill=K)
    d.ellipse([6, 6, 25, 25], fill=K); edge(im); D(im).ellipse([12, 12, 19, 19], outline=WH); return im
def _door(W, H, opened=0.0, col=WH, boards=False, emblem=False):
    im = new(W, H); d = D(im); d.rectangle([0, 0, W - 1, H - 1], fill=(0, 0, 0, 255), outline=col); w = round((W - 3) * (1 - opened))
    if w > 1:
        d.rectangle([1, 1, 1 + w, H - 2], fill=K, outline=col)
        if w > 8:
            d.rectangle([3, 3, w - 1, H // 2 - 2], outline=GR); d.rectangle([3, H // 2 + 1, w - 1, H - 4], outline=GR); d.rectangle([w - 2, H // 2 - 1, w - 1, H // 2], fill=COL["yellow"])
    if emblem and w > 8: put(im, skull(8, 8, COL["yellow"]), 4, 10)
    if boards:
        for y in (6, 14, 22): d.line([(0, y + 3), (W - 1, y)], fill=WH, width=2)
    return im
def g_door(s, i, n, W, H):
    if s == "door_inside": return _door(W, H, 1.0)
    if s == "door_boards": return _door(W, H, 0, boards=True)
    if s == "bossdoor": return _door(W, H, i / max(1, n - 1), COL["yellow"], emblem=True)
    return _door(W, H, min(1.0, i / 4), GR if "hidden" in s else WH)
LEADER = dict(larry=("hood", 1, "purple"), morton=("horns", 4, "maroon"), wendy=("veil", 1, "blue"), iggy=("mitre", 0, "purple"), roy=("fedora", 4, "maroon"), lemmy=("veil", 0, "white"), ludwig=("crown", 3, "yellow"))
def g_leader(s, i, n, W, H):
    who = s.split("_")[0]; hat, bulk, c = LEADER[who]; col = LIT[c]
    if s.endswith("shell"): return fit(shell(16, 16, i, col, spikes=True), W, H)
    if s.endswith("jump"):
        im = new(W, H); d = D(im); d.ellipse([1, 4, 14, 17], fill=K); edge(im, col); d = D(im); d.arc([4, 7, 11, 14], 45 * i, 45 * i + 250, fill=col); return im
    if s.endswith("attack"):
        im, m = person(W, H, i, hat, bulk, robe=True, arm="up", col=col, cx=W // 2 - 3, ht=29); d = D(im); x, y = m["cx"] + m["tw"] + 4, m["sh"] - 7
        d.line([(x, y + 1), (x + 2, y - 4)], fill=WH); r = 1 + i // 2
        if i: d.ellipse([x + 2 - r, y - 5 - r, x + 2 + r, y - 5 + r], outline=COL["yellow"])
        return im
    return person(W, H, i, hat, bulk, robe=True, arm="down", col=col, ht=29)[0]
def g_boomboom(s, i, n, W, H):
    if "misc" in s: return fit(shell(16, 16, i, LIT["maroon"], spikes=True).resize((32, 32), Image.NEAREST), W, H)
    return person(W, H, i, None, 5, arm="out" if "hurt" not in s else "up", col=LIT["maroon"], ht=28)[0]
def g_birdo(s, i, n, W, H):
    im, m = person(W, H, i, None, 0, arm="fwd" if "shoot" in s else "down", col=LIT["purple"], wings=True, beak=True, ht=H - 4); d = D(im)
    if "shoot" in s and i % 2: d.ellipse([m["cx"] + m["hr"] + 2, m["hy"] - 1, m["cx"] + m["hr"] + 5, m["hy"] + 3], outline=WH)
    return im.rotate(12) if "hurt" in s else im
def g_mouser(s, i, n, W, H):
    im, m = person(W, H, i, None, 2, arm="up" if "hurt" not in s else "out", col=GR, ears=True, tail=True, cx=11, ht=28); d = D(im)
    if "hurt" not in s: x, y = m["cx"] + m["tw"] + 4, m["sh"] - 9; d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=K, outline=WH); d.point((x + 2, y - 4 - i % 2), fill=COL["yellow"])
    return im
def g_plat(s, i, n, W, H):
    if s == "bridge":
        im = slab(W, H, WH, 0, 8); d = D(im); d.line([(5, 0), (5, 7)], fill=GR); d.line([(10, 0), (10, 7)], fill=GR); return im
    if s.startswith("donut"):
        im = slab(W, H, ink(s), 0, 8); D(im).ellipse([5, 2, 10, 5], outline=ink(s)); return im
    if s == "platformtimed":
        im = slab(W, H, WH, 0, 8); d = D(im); d.ellipse([12, 1, 18, 6], outline=COL["yellow"]); d.line([(15, 2), (15, 4), (16, 4)], fill=COL["yellow"]); return im
    return slab(W, H, LIT["maroon"], 0, 10)                # reznor_platform
def g_chain(s, i, n, W, H):
    im = new(W, H); d = D(im)
    if s == "chain":
        for y in (0, 8): d.ellipse([5, y, 10, y + 6], outline=WH); d.line([(7, y + 5), (7, y + 9)], fill=GR)
    else:
        for y in range(16): d.point((7 + ((y + i * 2) // 3) % 2, y), fill=WH); d.point((8 - ((y + i * 2) // 3) % 2, y), fill=GR)
    return im
def g_dagon(s, i, n, W, H):
    im = new(W, H); d = D(im); b = H - 1; st = i % 2; col = LIT["purple"]
    d.ellipse([4, 14, 27, 40], fill=K); d.ellipse([8, 1, 23, 18], fill=K)                       # body, head
    d.rectangle([7, 38, 13, b - st], fill=K); d.rectangle([18, 38, 24, b - (1 - st)], fill=K); d.rectangle([5, b - 1 - st, 13, b - st], fill=K); d.rectangle([18, b - 2 + st, 26, b - 1 + st], fill=K)
    for k in range(5): x = 9 + k * 3; d.line([(x, 15), (x + (k - 2), 24 + (k + i) % 3)], fill=K, width=2)      # tentacle beard
    d.line([(5, 20), (1, 28 + st), (4, 31)], fill=K, width=3); d.line([(26, 20), (30, 27 - st), (27, 31)], fill=K, width=3)
    d.polygon([(8, 6), (3, 1), (10, 3)], fill=K); d.polygon([(23, 6), (28, 1), (21, 3)], fill=K)               # fins
    edge(im, col); d = D(im); d.rectangle([11, 8, 13, 9], fill=COL["yellow"]); d.rectangle([18, 8, 20, 9], fill=COL["yellow"])
    for k in range(5): x = 9 + k * 3; d.line([(x, 17), (x + (k - 2) // 2, 22)], fill=col)
    d.arc([9, 26, 22, 38], 20, 160, fill=col); return im
def g_bowserfire(s, i, n, W, H): return face_to(flame(W, H, 1.0, wob=[-1, 0, 1][i % 3]), "left")
def g_gnasher(s, i, n, W, H):
    im = new(W, H); d = D(im); o = [1, 3, 5, 3][i % 4]; col = ink(s)
    d.polygon([(0, 15), (1, 8 - o), (7, 12), (7, 15)], fill=K); d.polygon([(15, 15), (14, 8 - o), (8, 12), (8, 15)], fill=K); edge(im, col); d = D(im)
    for x in (2, 4, 11, 13): d.point((x, 10 - o + abs(x - 7.5) // 3), fill=col)
    return im
def g_house(s, i, n, W, H):
    im = new(W, H); d = D(im)
    if s == "incastle":
        d.rectangle([4, 18, W - 5, H - 1], fill=K)
        for x in range(4, W - 8, 16): d.rectangle([x, 8, x + 8, 18], fill=K)
        d.rectangle([0, 0, 15, H - 1], fill=K); d.rectangle([W - 16, 0, W - 1, H - 1], fill=K); edge(im); d = D(im)
        d.pieslice([32, 36, 63, 76], 180, 360, fill=(0, 0, 0, 255), outline=WH); d.rectangle([32, 56, 63, H - 1], fill=(0, 0, 0, 255), outline=WH)
        for x in (5, W - 11): d.rectangle([x, 14, x + 4, 24], outline=COL["yellow"])
        for y in range(30, H, 12): d.line([(18, y), (30, y)], fill=GR); d.line([(66, y + 6), (78, y + 6)], fill=GR)
        return im
    roof = [[(2, 50), (48, 6), (93, 50)], [(2, 50), (20, 14), (75, 14), (93, 50)], [(2, 50), (10, 30), (30, 30), (48, 4), (66, 30), (86, 30), (93, 50)]][i % 3]
    d.polygon(roof, fill=K); d.rectangle([10, 50, 85, H - 1], fill=K); d.rectangle([66, 8 if i != 0 else 20, 74, 34], fill=K); edge(im); d = D(im)
    d.line([(10, 50), (85, 50)], fill=WH); d.rectangle([40, 78, 55, H - 1], fill=(0, 0, 0, 255), outline=WH); d.point((52, 96), fill=COL["yellow"])
    for x in (18, 64): d.rectangle([x, 64, x + 12, 78], outline=COL["yellow"]); d.line([(x + 6, 64), (x + 6, 78)], fill=COL["yellow"]); d.line([(x, 71), (x + 12, 71)], fill=COL["yellow"])
    for y in range(18, 50, 6): d.line([(48 - (y - 6), y), (48 + (y - 6), y)], fill=GR) if i == 0 else d.line([(14, y), (82, y)], fill=GR)
    return im
def g_powerup(s, i, n, W, H):
    im = new(W, H); d = D(im)
    if s == "bombshroom":
        d.rectangle([6, 0, 9, 4], fill=K); d.ellipse([2, 5, 13, H - 1], fill=K); edge(im); return put(im, small(cur("bobomb"), 6), 5, 10)
    if s == "cloudflower":
        for x, y, r in ((5, 8, 4), (10, 7, 5), (8, 10, 4)): d.ellipse([x - r, y - r, x + r, y + r], fill=K)
        edge(im); D(im).arc([5, 6, 11, 12], 0, 270, fill=WH); return im
    if s == "swoopersuit":
        d.polygon([(7.5, 2), (15, 4), (13, 14), (10, 11), (7.5, 14), (5, 11), (2, 14), (0, 4)], fill=K); edge(im); d = D(im); d.line([(7, 3), (7, 12)], fill=WH); return im
    if s == "key":
        d.ellipse([1, 4, 7, 10], outline=COL["yellow"], width=2); d.rectangle([7, 6, 14, 7], fill=COL["yellow"]); d.rectangle([11, 8, 12, 10], fill=COL["yellow"]); d.rectangle([14, 8, 14, 9], fill=COL["yellow"]); return im
    if s == "pswitch_press": return fit(cur("pswitch").resize((16, 5 + 2 * (i % 2)), Image.NEAREST), W, H)
    if s == "frozenenemy_tall":
        d.rectangle([0, 0, W - 1, H - 1], fill=(20, 34, 70, 255), outline=LIT["blue"]); d.line([(3, 8), (8, 3)], fill=WH); d.line([(3, 13), (5, 11)], fill=WH); return im
    return None
NPCS = [("fedora", 0, "white"), ("cap", 2, "white"), (None, 0, "white"), ("veil", 0, "white"), (None, 1, "white"), ("crown", 0, "white"), ("veil", 0, "purple"), ("horns", 2, "maroon"),
        ("hood", 0, "maroon"), ("hood", 0, "blue"), ("hood", 0, "yellow"), ("hood", 0, "white"), ("mitre", 0, "maroon"), ("mitre", 0, "purple"), ("mitre", 0, "blue"), ("mitre", 0, "yellow"),
        ("wizard", 0, "white"), ("horns", 3, "purple"), None]
def g_npc(s, i, n, W, H):
    if NPCS[i % len(NPCS)] is None: return new(W, H)
    hat, bulk, c = NPCS[i % len(NPCS)]; return person(W, H, 0, hat, bulk, robe=hat in ("hood", "mitre", "veil", "wizard"), col=LIT[c], ht=29, base=H - 5)[0]
def g_portrait(s, i, n, W, H):
    who = i // 2; hat, bulk, c = (NPCS[who] or ("fedora", 0, "maroon")) if who < 19 else ("fedora", 0, "maroon"); col = LIT[c]; im = new(W, H); d = D(im); cx = 15
    d.polygon([(2, H - 1), (6, 23), (25, 23), (29, H - 1)], fill=K); d.ellipse([7, 5, 24, 25], fill=K)
    if hat in ("fedora", "cap"): d.rectangle([8, 2, 23, 8], fill=K); d.rectangle([4, 8, 27, 9], fill=K)
    elif hat in ("hood", "veil"): d.polygon([(4, 26), (4, 12), (15.5, 0), (27, 12), (27, 26)], fill=K)
    elif hat in ("mitre", "wizard"): d.polygon([(8, 9), (15.5, 0), (23, 9)], fill=K)
    elif hat == "crown": d.polygon([(8, 9), (8, 1), (12, 5), (15.5, 0), (19, 5), (23, 1), (23, 9)], fill=K)
    elif hat == "horns": d.polygon([(8, 9), (4, 0), (12, 6)], fill=K); d.polygon([(23, 9), (27, 0), (19, 6)], fill=K)
    edge(im, col); d = D(im); d.rectangle([11, 13, 12, 14], fill=col); d.rectangle([18, 13, 19, 14], fill=col)
    if i % 2: d.rectangle([13, 19, 18, 21], outline=col)
    else: d.line([(13, 20), (18, 20)], fill=col)
    if hat in ("fedora", "cap"): d.line([(8, 7), (23, 7)], fill=col)
    return im
def g_health(s, i, n, W, H):
    im = new(W, H); d = D(im); c = LIT["maroon"]; d.ellipse([0, 0, W - 1, H - 1], fill=K, outline=WH); d.ellipse([5, 5, W - 6, H - 6], outline=GR)
    if "lock" in s: d.arc([13, 9, 23, 21], 180, 360, fill=WH, width=2); d.rectangle([11, 16, 25, 27], fill=K, outline=WH); d.point((18, 21), fill=COL["yellow"]); return im
    if "daredevil" in s: return put(im, skull(15, 15, WH if i == 0 else c), 11, 11)
    for k in range(3):
        a = -90 + k * 120; d.pieslice([8, 8, W - 9, H - 9], a + 8, a + 112, fill=c if k < i else None, outline=WH)
    return im
def g_cloud(s, i, n, W, H):
    im = new(W, H); d = D(im)
    for x, r in ((8, 6), (17, 8), (27, 9), (38, 7)): d.ellipse([x - r, 8 - r + 1 + i % 2, x + r, 8 + r + 1], fill=K)
    edge(im); d = D(im); d.point([(20, 8), (28, 8)], fill=WH) if i else None; return im
def g_fx(s, i, n, W, H):
    im = new(W, H); d = D(im); t = i / max(1, n - 1)
    if s == "castlesmoke":
        r = 5 + 3 * i
        for a in range(0, 360, 60): x, y = rot([(0, -r + 2)], 13.5, 13.5, a + 20 * i)[0]; d.ellipse([x - 4 + i // 2, y - 4 + i // 2, x + 4 - i // 2, y + 4 - i // 2], outline=WH if i < 3 else GR)
    elif s == "sparkles":
        for k in range(4):
            x, y = 3 + (k * 5) % 12, (k * 9 + i * 4) % (H - 3); c = COL["yellow"] if (k + i) % 2 else WH; d.point((x, y + 1), fill=c)
            if (k + i) % 3 == 0: d.line([(x - 1, y + 1), (x + 1, y + 1)], fill=c); d.line([(x, y), (x, y + 2)], fill=c)
    else:
        c = LIT["blue"] if s == "splash" else COL["yellow"]; hgt = (H - 2) * math.sin(math.pi * min(1, t * 1.1)); cx = W / 2 - .5; sp = W * (0.15 + 0.3 * t)
        for sx in (-1, 1): d.line([(cx + sx * 2, H - 1), (cx + sx * sp * .7, H - 1 - hgt), (cx + sx * sp, H - 1 - hgt * .5)], fill=c)
        if hgt > 4: d.point((cx, H - 2 - hgt), fill=WH); d.point((cx + sp, H - 3 - hgt * .3), fill=c); d.point((cx - sp, H - 3 - hgt * .3), fill=c)
    return im
def g_conveyor(s, i, n, W, H):
    im = slab(W, H, WH, 0, 12); d = D(im); left = "left" in s; d.rectangle([1, 3, W - 2, 8], fill=K)
    for x in range(-4, 20, 6):
        xx = x + (-(i * 2) if left else i * 2) % 6; pts = [(xx + 2, 3), (xx, 5.5), (xx + 2, 8)] if left else [(xx, 3), (xx + 2, 5.5), (xx, 8)]
        d.line(pts, fill=COL["yellow"])
    d.line([(0, 0), (0, 11)], fill=WH); d.line([(W - 1, 0), (W - 1, 11)], fill=WH); return im
def g_brute(s, i, n, W, H):
    big = s.startswith("sumobro"); im, m = person(W, H, i, "cap" if big else None, 4, arm="out" if ("hurt" in s or "jump" in s) else "fwd" if not big else "down", ht=29 if not ("stomp" in s and i % 2) else 27)
    if not big: D(im).rectangle([m["cx"] - m["hr"], m["hy"] - m["hr"] - 1, m["cx"] + m["hr"], m["hy"] - 2], outline=WH)       # helmet
    return im.rotate(-10) if "hurt" in s and i % 2 else im

RULES = [
  (r"qblock_spiked", g_qblock_spiked), (r"qblock_winged", g_qblock_winged), (r"(flower|hammer|boomerang|leaf|star|bomb|shell|switch|kuribo|female)block", g_itemblock),
  (r"wiggler.*", g_wiggler), (r"torpedolaunch", g_torpedolaunch), (r"torpedoglove", g_torpedoglove), (r"torpedoted", g_torpedoted),
  (r"lavalotus.*", g_lavalotus), (r"vulcanolotus", g_vulcanolotus), (r"giantspike", g_giantspike), (r"mechakoopa.*", g_mechakoopa),
  (r"v?engine2?(_start)?", g_engine), (r"rockywrench_dead", g_rockydead), (r"wrench", g_wrench), (r"magic(circles|ring|ball)", g_magic), (r"reznor_wheel", g_wheel),
  (r"flyingbro.*", g_flyingbro), (r"(hammer|fire|boomerang|sledge)bro.*", g_bro), (r"lightning", g_lightning), (r"wfall(top)?", g_wfall), (r"lava_s?[rl]", g_lavaslope),
  (r"platformspin", g_platformspin), (r"arrowplatform", g_arrowplatform), (r"movingpipe", g_movingpipe), (r"bouncer", g_bouncer), (r"movingsaw", g_movingsaw),
  (r"bubbleitem|bubblecoin", g_bubble), (r"propellerblock", g_propellerblock), (r"walltriangle_\w+", g_walltriangle), (r"flippers_\w+", g_flippers), (r"powsquish", g_powsquish),
  (r"door_bosslock", g_bosslock), (r"hammer2", g_hammer2), (r"minibomb", g_minibomb), (r"shuriken", g_shuriken), (r"warptop|warpsides", g_warp), (r"challenge_arrow", g_challenge_arrow),
  (r"statue", g_statue), (r"inshell|shell\w*|smb2shell|blueshell", g_shell), (r"(para|net)?koopa\w*", g_koopa), (r"piranhaplant_short", g_tendril), (r"swooper(_fly)?", g_bat),
  (r"blargg_eye", g_blargg_eye), (r"nipper(_jump)?", g_nipper), (r"montymole_dirt2?", g_dirt), (r"dinotorch_sq", g_newt_sq), (r"dinoflame_\w+", g_dinoflame), (r"drybones", g_drybones),
  (r"magikoopa", g_magikoopa), (r"bowserstatue_gold", g_idol), (r"bobomb_parachute", g_parachute), (r"bulletbill\w*", g_bullet), (r"(dia|side|quad)cannon", g_cannon),
  (r"bossdoor|door(_\w+)?", g_door), (r"boomboom\w*", g_boomboom), (r"(larry|morton|wendy|iggy|roy|lemmy|ludwig)\w*", g_leader), (r"birdo\w*", g_birdo), (r"mouser\w*", g_mouser),
  (r"reznor_platform|bridge|donut(_red)?|platformtimed", g_plat), (r"chain|movingrope", g_chain), (r"bowser", g_dagon), (r"bowserfire", g_bowserfire),
  (r"(sumobro|chargingchuck)\w*", g_brute), (r"muncher(_b)?|icemuncher", g_gnasher), (r"toadhouse|incastle", g_house),
  (r"bombshroom|cloudflower|swoopersuit|key|pswitch_press|frozenenemy_tall", g_powerup), (r"conveyor\w*", g_conveyor), (r"npc", g_npc), (r"dialogue_portrait", g_portrait),
  (r"healthcircle\w*", g_health), (r"cloud", g_cloud), (r"castlesmoke|sparkles|splash|lavasplash", g_fx),
]
_RULES = [(re.compile(rx), f) for rx, f in RULES]
def guide(name, i, n, W, H):
    """the suggested frame for sprite `name` (with spr_), or None when there is no suggestion"""
    s = name[4:]
    for rx, f in _RULES:
        if rx.fullmatch(s):
            im = f(s, i, n, W, H)
            if im is None: return None
            if im.size != (W, H): im = fit(im, W, H)
            return im
    return None

def main():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "reskin", "sprites.tsv")), delimiter="\t"))
    st = {r["sprite"]: r["status"] for r in csv.DictReader(open(os.path.join(ROOT, "reskin", "art_status.tsv")), delimiter="\t")}
    todo = [r for r in rows if st[r["sprite"]] in ("PLACEHOLDER", "STAND-IN")]; Wd = 700; x = y = 2; rowh = 0; pos = []; missing = []
    for r in todo:
        W, H, n = int(r["w"]), int(r["h"]), int(r["frames"]); fr = [guide(r["sprite"], i, n, W, H) for i in range(min(n, 8))]
        if fr[0] is None: missing.append(r["sprite"]); continue
        H2 = min(H, 120); w = sum(f.width + 1 for f in fr) + 3
        if x + w > Wd and x > 2: x = 2; y += rowh + 3; rowh = 0
        pos.append((x, y, fr)); x += w; rowh = max(rowh, H2)
    sh = Image.new("RGBA", (Wd, y + rowh + 3), (40, 40, 64, 255))
    for x, y, fr in pos:
        for f in fr: sh.alpha_composite(f.crop((0, 0, f.width, min(f.height, 120))), (x, y)); x += f.width + 1
    out = os.path.join(ROOT, "reskin", "preview", "guides.png"); sh.resize((sh.width * 3, sh.height * 3), Image.NEAREST).save(out)
    print("suggestions for", len(pos), "of", len(todo), "sprites; none for:", missing)

if __name__ == "__main__":
    main()
