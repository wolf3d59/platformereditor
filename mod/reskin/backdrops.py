#!/usr/bin/env python3
"""Draws the level backdrops, the title art and the tileset into reskin/art/gen_bg/.

Backdrops are pure mathematics (stars, skylines, ridges, bricks, pipes, rain ...) plus a few
Kenney tiles; all of them repeat seamlessly left-to-right.  Mostly black, white line work, the
dark palette for mood and yellow for the odd lit window.  bg_logo (the Hello Fangaming logo) is
kept as it is.  A PNG named reskin/art/drawn/<bg_name>.png of the same size replaces any of them.

    python mod/reskin/backdrops.py "Mario Editor.orig.exe"
"""
import io, math, os, struct, sys
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
from datawin import DataWin, find_form
from unpack import unpack
import art, tiles
from tiles import hash2

C = art.COL; WHITE, BLACK = art.WHITE, art.BLACK
DIM = dict(blue=(22, 30, 70, 255), purple=(44, 22, 64, 255), maroon=(60, 12, 22, 255), grey=(40, 40, 48, 255))

def canvas(w, h, fill=BLACK): return Image.new("RGBA", (w, h), fill)

def stars(im, seed, density=420, twinkle=0, top=1.0):
    w, h = im.size; p = im.load()
    for y in range(int(h * top)):
        for x in range(w):
            v = hash2(x, y, seed)
            if v % density == 0:
                k = (v // density) % 9
                if twinkle and k == twinkle: continue          # a few stars blink between frames
                p[x, y] = C["yellow"] if k == 0 else WHITE
                if k == 1 and 0 < x < w - 1 and 0 < y < h - 1: p[x - 1, y] = p[x + 1, y] = p[x, y - 1] = p[x, y + 1] = WHITE

def ridge(w, seed, base, amp, octaves=(1, 2, 5), sharp=False):
    """periodic height line: sum of sines whose periods divide the width"""
    ys = []
    for x in range(w):
        v = 0
        for i, o in enumerate(octaves):
            ph = (hash2(i, seed, 7) % 628) / 100
            s = math.sin(2 * math.pi * o * x / w + ph)
            v += (abs(s) * 2 - 1 if sharp else s) / (i + 1)
        ys.append(int(base - amp * v))
    return ys

def land(im, ys, fill=BLACK, line=WHITE, tex=None, colour="white"):
    w, h = im.size; p = im.load()
    for x in range(w):
        y0 = max(0, min(h - 1, ys[x]))
        for y in range(y0, h):
            c = tex(x, y) if tex else None
            p[x, y] = C[colour] if c else fill
        p[x, y0] = line
        if x and abs(ys[x] - ys[x - 1]) > 1:
            for y in range(min(ys[x], ys[x - 1]), max(ys[x], ys[x - 1])):
                if 0 <= y < h: p[x, y] = line

def skyline(im, seed, base, hmin, hmax, lit="yellow"):
    w, h = im.size; d = ImageDraw.Draw(im); x = 0; i = 0
    while x < w:
        bw = 20 + hash2(i, seed, 11) % 5 * 8; bw = min(bw, w - x); bh = hmin + hash2(i, seed, 12) % (hmax - hmin)
        top = base - bh
        d.rectangle([x, top, x + bw - 1, h], fill=BLACK, outline=WHITE)
        d.line([x, h - 1, x + bw - 1, h - 1], fill=BLACK)
        if hash2(i, seed, 13) % 3 == 0: d.line([x + bw // 2, top - 10, x + bw // 2, top], fill=WHITE)      # mast
        for wy in range(top + 5, h - 6, 9):
            for wx in range(x + 4, x + bw - 5, 7):
                v = hash2(wx, wy, seed)
                if v % 7 == 0: d.rectangle([wx, wy, wx + 2, wy + 3], fill=C[lit])
                elif v % 3 == 0: d.rectangle([wx, wy, wx + 2, wy + 3], outline=DIM["grey"])
        x += bw; i += 1

def moon(im, cx, cy, r, colour="white"):
    d = ImageDraw.Draw(im); d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=C[colour]); d.ellipse([cx - r + r // 2, cy - r - 2, cx + r + r // 2, cy + r - 2], fill=BLACK)

def clouds(im, seed, n, ymin, ymax, fill=BLACK, colour=WHITE):
    w, h = im.size
    for i in range(n):
        cx = hash2(i, seed, 21) % w; cy = ymin + hash2(i, seed, 22) % max(1, ymax - ymin); k = 3 + hash2(i, seed, 23) % 3
        for ox in (-w, 0, w):                                # wrap horizontally
            lay = Image.new("L", im.size, 0); d = ImageDraw.Draw(lay)
            for j in range(k):
                r = 9 + hash2(i, j, seed) % 9; d.ellipse([cx + ox + j * 14 - r, cy - r, cx + ox + j * 14 + r, cy + r], fill=255)
            d.rectangle([cx + ox - 12, cy, cx + ox + k * 14, cy + 18], fill=0)
            d.line([cx + ox - 10, cy, cx + ox + (k - 1) * 14 + 10, cy], fill=255)
            edge = Image.new("L", im.size, 0); ep = edge.load(); lp = lay.load()
            for y in range(max(0, cy - 20), min(h, cy + 2)):
                for x in range(w):
                    if lp[x, y] and (x == 0 or y == 0 or x == w - 1 or not lp[x - 1, y] or not lp[x + 1, y] or not lp[x, y - 1] or y + 1 >= h or not lp[x, y + 1]): ep[x, y] = 255
            im.paste(fill, mask=lay); im.paste(colour, mask=edge)

def pattern(w, h, f, colour="white", fill=BLACK):
    im = canvas(w, h, fill); p = im.load()
    for y in range(h):
        for x in range(w):
            c = f(x, y)
            if c: p[x, y] = C[colour] if c is True else (C[c] if isinstance(c, str) else c)
    return im

def brick(bw, bh, colour=True, gaps=6):
    def f(x, y):
        row = y // bh; xx = (x + (row % 2) * (bw // 2)) % bw
        return colour if (y % bh == bh - 1 or xx == bw - 1) and hash2((x + (row % 2) * (bw // 2)) // bw, row, 31) % gaps else None
    return f
def rock(seed, density=57, colour=True):
    return lambda x, y: colour if hash2(x // 2, y // 2, seed) % density == 0 or (hash2(x // 16, y // 16, seed) % 4 == 0 and (x % 16 + y % 16) == 15 and hash2(x, y, seed) % 2) else None
def facets(shift, colour="blue"):
    return lambda x, y: (colour if ((x + y + shift) % 32 == 0 or (x - y + 2 * shift) % 64 == 0) else ("white" if hash2(x, y, 41 + shift) % 211 == 0 else None))
def rain(im, seed, n=160, colour=None):
    w, h = im.size; d = ImageDraw.Draw(im)
    for i in range(n):
        x = hash2(i, seed, 51) % w; y = hash2(i, seed, 52) % h; d.line([x, y, x - 2, y + 5], fill=colour or DIM["grey"])
def tiles_row(im, refs, y, step=16, seed=0, tintc=None):
    w = im.size[0]; i = 0
    for x in range(0, w, step):
        r = refs[hash2(i, seed, 61) % len(refs)]; i += 1
        if r: im.alpha_composite(art.tint(art.tile(r), tintc), (x, y))
def columns(im, period, wcol, top, colour=WHITE, arch=True):
    w, h = im.size; d = ImageDraw.Draw(im)
    for x in range(period // 2, w, period):
        d.rectangle([x - wcol // 2, top, x + wcol // 2, h], fill=BLACK, outline=colour); d.line([x - wcol // 2, h - 1, x + wcol // 2, h - 1], fill=BLACK)
        d.rectangle([x - wcol // 2 - 3, top - 4, x + wcol // 2 + 3, top], fill=BLACK, outline=colour)
        if arch:
            for ox in (0, -w, w): d.arc([x + ox + wcol // 2, top - period // 2, x + ox + period - wcol // 2, top + period // 2], 180, 360, fill=colour)
def windows(im, period, y, ww, wh, colour=WHITE, glow=None, bars=True):
    w, h = im.size; d = ImageDraw.Draw(im)
    for x in range(period // 2, w, period):
        d.rectangle([x - ww // 2, y, x + ww // 2, y + wh], fill=C[glow] if glow else BLACK, outline=colour)
        d.arc([x - ww // 2, y - ww // 2, x + ww // 2, y + ww // 2], 180, 360, fill=colour)
        if bars:
            for bx in range(x - ww // 2 + 4, x + ww // 2, 5): d.line([bx, y, bx, y + wh], fill=colour)

# ---------------------------------------------------------------- painted outdoor scenes
# ansimuz's Gothicvania Cemetery layers (moonlit sky, mountains, graveyard; public domain) plus
# 1-Bit Cemetery props, re-tinted per backdrop.  Each layer is made to repeat by mirroring a slice.
import colorsys
def shade(im, dh=0.0, sat=1.0, val=1.0):
    im = im.copy(); p = im.load(); cache = {}
    for y in range(im.height):
        for x in range(im.width):
            c = p[x, y]
            if c[3] == 0: continue
            if c not in cache:
                hh, ss, vv = colorsys.rgb_to_hsv(c[0] / 255, c[1] / 255, c[2] / 255)
                r, g, b = colorsys.hsv_to_rgb((hh + dh) % 1, min(1, ss * sat), min(1, vv * val)); cache[c] = (int(r * 255), int(g * 255), int(b * 255), c[3])
            p[x, y] = cache[c]
    return im
def mirrored(im, x0, half, scale=1):
    sl = im.crop((x0, 0, x0 + half, im.height))
    if scale > 1: sl = sl.resize((sl.width * scale, sl.height * scale), Image.NEAREST)
    o = Image.new("RGBA", (sl.width * 2, sl.height), (0, 0, 0, 0)); o.paste(sl, (0, 0)); o.paste(sl.transpose(Image.FLIP_LEFT_RIGHT), (sl.width, 0)); return o
def across(layer, w):
    o = Image.new("RGBA", (w, layer.height), (0, 0, 0, 0))
    for x in range(0, w, layer.width): o.paste(layer, (x, 0))
    return o
def prop(x, y, w, h, colour):
    r = art.region("E", x, y, w, h, colour); b = r.getbbox(); r = r.crop(b) if b else r
    q = r.load()
    for yy in range(r.height):                             # the black parts of a prop go to a darker shade of the same colour
        for xx in range(r.width):
            if q[xx, yy] == BLACK: q[xx, yy] = tuple(int(v * 0.35) for v in colour[:3]) + (255,)
    return r
TREES = [(256, 144, 192, 150), (448, 144, 192, 150), (640, 144, 176, 150)]
STONES = [(16, 40, 32, 28), (48, 36, 24, 32), (80, 40, 24, 28), (112, 40, 24, 28), (144, 40, 24, 28), (176, 40, 24, 28), (208, 48, 40, 20)]
G = dict(  # backdrop: (hue shift, saturation, value) of the sky, then what stands in front of it
    classic=(-0.24, 0.9, 1.0), starrynight=(-0.2, 1.0, 0.9), clouds=(-0.26, 0.8, 1.1), hills=(-0.36, 0.8, 0.9), skyhills=(-0.24, 0.9, 1.0),
    mountain=(0.0, 1.0, 1.0), castlegarden=(-0.3, 0.7, 0.9), forest=(-0.5, 0.8, 0.7), snow=(-0.28, 0.45, 1.25), snowhills=(-0.28, 0.45, 1.25),
    desert=(0.2, 0.9, 1.0), volcano=(0.1, 1.2, 1.0), cave_entrance=(-0.16, 0.9, 0.8), stormy=(-0.26, 0.3, 0.8), waterfall=(-0.42, 0.8, 0.85))
def gscene(base, fr, w, h):
    if base not in G: return None
    dh, sat, val = G[base]; tone = lambda im, v=1.0: shade(im, dh, sat, val * v)
    sky = tone(mirrored(art.goth("background"), 64, 128, 2))                 # 512x448, moon in the middle
    im = canvas(w, h, sky.getpixel((0, sky.height - 1))); im.paste(sky, (0, 0))
    def put(layer, bottom=0): im.alpha_composite(layer.crop((0, max(0, layer.height - h), w, layer.height)), (0, max(0, h - layer.height - bottom)))
    mts = lambda scale=1, v=1.0: across(tone(mirrored(art.goth("mountains"), 0, 128 // scale, scale), v), w)
    yard = lambda v=1.0: tone(mirrored(art.goth("graveyard"), 0, 256), v)
    dim = tuple(min(255, int(c * 2.4) + 40) for c in sky.getpixel((0, 0))[:3]) + (255,)
    if base == "classic":
        skyline(im, 3, h - 60, 40, 170); lamp = art.region("L", 0, 0, 32, 96, C["yellow"])
        for x in (48, 240, 432): im.alpha_composite(lamp, (x, h - 26 - 96))
        land(im, [h - 26] * w, fill=(10, 12, 30, 255), line=dim, tex=tiles.bricks, colour="blue")
    elif base == "starrynight": stars(im, 2, 300, twinkle=fr + 2, top=0.5); put(mts(1), 30); put(yard(0.8))
    elif base == "clouds": stars(im, 5, 700, top=0.9); clouds(im, 6, 9, 250, h - 40, fill=sky.getpixel((0, 400)), colour=dim)
    elif base == "hills": put(yard())
    elif base == "skyhills": put(mts(1), 60); put(yard())
    elif base in ("mountain", "cave_entrance"): put(mts(2)); put(yard(0.7)) if base == "mountain" else None
    elif base == "castlegarden":
        put(mts(1, 0.8), 70)
        for x, (px, py, pw, ph) in ((20, (352, 16, 160, 110)), (230, (608, 30, 96, 96)), (360, (288, 16, 52, 110)), (440, (720, 48, 48, 70))):
            pr = prop(px, py, pw, ph, dim); im.alpha_composite(pr, (x, h - 40 - pr.height))
        land(im, [h - 40] * w, fill=(8, 10, 24, 255), line=dim, tex=tiles.ticks, colour="purple")
    elif base == "forest":
        for i, x in enumerate((-40, 150, 330)):
            t = prop(*TREES[(i + 1) % 3], tuple(int(c * (0.55 + 0.15 * i)) for c in dim[:3]) + (255,))
            for ox in (0, w): im.alpha_composite(t.crop((max(0, -(x + ox)), 0, min(t.width, w - (x + ox)), t.height)), (max(0, x + ox), h - 36 - t.height)) if x + ox < w else None
        p = im.load()
        for y in range(h):
            for x in range(w):
                if hash2(x, y, 30) % 2600 == fr: p[x, y] = C["yellow"]
        put(yard(0.9))
    elif base in ("snow", "snowhills"):
        put(mts(2 if base == "snow" else 1, 1.2), 40); land(im, ridge(w, 14, h - 50, 16), fill=(196, 204, 224, 255), line=WHITE, tex=lambda x, y: hash2(x, y, 14) % 23 == 0, colour="blue")
        p = im.load()
        for y in range(h - 60):
            for x in range(w):
                if hash2(x, y, 12) % 330 == 0: p[x, y] = WHITE
    elif base == "desert": put(mts(2, 0.9), 20); land(im, ridge(w, 11, h - 44, 8, (2, 3)), fill=(60, 36, 30, 255), line=dim, tex=tiles.hatch, colour="yellow")
    elif base == "volcano":
        put(mts(2), 30); d = ImageDraw.Draw(im)
        for k in range(9): x = 40 + k * 56 + hash2(k, 33, 1) % 30; d.line([(x, h - 40), (x + hash2(k, 33, 2) % 9 - 4, h - 90 - hash2(k, 33, 3) % 80)], fill=(220, 90, 40, 255))
        land(im, ridge(w, 35, h - 40, 12, (2, 3), sharp=True), fill=(40, 8, 10, 255), line=(220, 90, 40, 255), tex=tiles.cross, colour="maroon")
    elif base == "stormy":
        clouds(im, 38, 8, 20, 90, fill=sky.getpixel((0, 30)), colour=dim); rain(im, 37, 260, dim); ImageDraw.Draw(im).line([(300, 60), (290, 100), (304, 104), (286, 150), (298, 152), (280, 200)], fill=C["yellow"])
    elif base == "waterfall":
        put(mts(2), 0); p = im.load()
        for x in range(200, 312):
            for y in range(150, h):
                if hash2(x, 0, 26) % 3 == 0 and (y + fr * 6 + hash2(x, 1, 26) % 24) % 24 < 14: p[x, y] = (150, 190, 230, 255) if hash2(x, 2, 26) % 4 else WHITE
                else: p[x, y] = (20, 44, 70, 255)
        land(im, ridge(w, 27, h - 30, 8, (2, 5)), fill=(14, 30, 52, 255), line=dim, tex=tiles.waves, colour="blue")
    return im

import gb
# four-shade ramp per backdrop: (hue 0..1, colourfulness).  Backdrop ramps stop well short of
# white so the white-outlined foreground always sits in front of them.
RAMP = dict(classic=(0.63, 0.6), starrynight=(0.66, 0.6), clouds=(0.61, 0.5), underground=(0.07, 0.3), cave_blue=(0.58, 0.55),
            underwater=(0.55, 0.65), desert=(0.07, 0.55), desertbricks=(0.1, 0.5), snow=(0.6, 0.25), snowhills=(0.6, 0.25),
            castlegarden=(0.45, 0.35), mountain=(0.78, 0.5), hills=(0.42, 0.45), skyhills=(0.6, 0.5), ice=(0.53, 0.5), metal=(0.6, 0.12),
            pipes=(0.45, 0.3), waterfall=(0.5, 0.5), forest=(0.36, 0.5), bonus=(0.8, 0.5), dungeon=(0.72, 0.2), volcano=(0.0, 0.7),
            castle=(0.93, 0.4), fort=(0.1, 0.12), ghost=(0.76, 0.45), airship=(0.08, 0.4), stormy=(0.62, 0.2), cave_entrance=(0.68, 0.45),
            toadhouse=(0.95, 0.3), minigame=(0.97, 0.5))
def make(name, w, h):
    n_ = name[3:]; base_ = n_.rstrip("0123456789").rstrip("_"); fr_ = int(n_[len(base_) + 1:]) if n_ != base_ else 0
    im = gscene(base_, fr_, w, h)
    if im is None: im = make_math(name, w, h)
    if im is None or base_ not in RAMP: return im
    hue, chroma = RAMP[base_]
    key = (base_, "levels")
    if key not in _LV:                                       # animation frames share one set of levels, or they would flicker
        import numpy as np
        a = np.asarray(im.convert("RGBA")); L, A, B = gb.oklab(a[..., :3]); _LV[key] = gb.levels4((L + 0.6 * np.hypot(A, B)).ravel())
    return gb.to_gb(im, gb.ramp(hue, chroma, lo=0.12, hi=0.64 if base_ not in ("snow", "snowhills") else 0.78), dither=0.55, levels=_LV[key])
_LV = {}

def make_math(name, w, h):
    n = name[3:]; base = n.rstrip("0123456789").rstrip("_"); fr = int(n[len(base) + 1:]) if n != base else 0
    im = canvas(w, h)
    if base == "classic":                                   # the city at night
        stars(im, 1, 500, top=0.6); moon(im, 400, 70, 22); skyline(im, 3, h - 90, 40, 150); land(im, [h - 26] * w, tex=tiles.bricks)
    elif base == "starrynight":
        stars(im, 2, 230, twinkle=fr + 2); moon(im, 110, 80, 16, "yellow"); land(im, ridge(w, 4, h - 40, 14), tex=tiles.specks)
    elif base == "clouds":
        stars(im, 5, 900); clouds(im, 6, 9, 30, h - 40)
    elif base == "underground": im = pattern(w, h, rock(7))
    elif base == "cave_blue": im = pattern(w, h, rock(8, colour="blue"))
    elif base == "desertbricks": im = pattern(w, h, brick(16, 8, "yellow", 3))
    elif base == "bonus": im = pattern(w, h, lambda x, y: "purple" if (abs((x % 32) - 16) + abs((y % 32) - 16)) in (8, 15) else None)
    elif base == "metal":
        im = pattern(w, h, lambda x, y: True if x % 32 == 0 or y % 32 == 0 or ((x % 32, y % 32) in ((4, 4), (28, 4), (4, 28), (28, 28))) else None, colour="white")
    elif base == "ice": im = pattern(w, h, facets(fr * 4))
    elif base == "underwater":
        im = pattern(w, h, lambda x, y: "blue" if (y % 24 == int(3 * math.sin(2 * math.pi * x / 64)) + 8 and (x // 8) % 3) else None)
        land(im, ridge(w, 9, h - 50, 22, (1, 3, 4)), tex=tiles.specks); tiles_row(im, ["A19,1", None, "A16,1", None, None], h - 90, 32, 3)
        d = ImageDraw.Draw(im)
        for i in range(26): x, y = hash2(i, 9, 1) % w, hash2(i, 9, 2) % (h - 120); d.ellipse([x, y, x + 3, y + 3], outline=WHITE)
    elif base == "desert":
        stars(im, 10, 700, top=0.5); moon(im, 90, 60, 14, "yellow"); d = ImageDraw.Draw(im)
        for cx, s in ((130, 110), (330, 150), (470, 80)):
            for ox in (-w, 0, w):
                d.polygon([(cx + ox - s, h - 60), (cx + ox, h - 60 - s), (cx + ox + s, h - 60)], fill=BLACK, outline=WHITE)
                for k in range(8, s, 12): d.line([(cx + ox - s + k, h - 60 - k), (cx + ox + s - k, h - 60 - k)], fill=DIM["grey"])
        land(im, ridge(w, 11, h - 48, 8, (2, 3)), tex=tiles.hatch, colour="yellow")
    elif base in ("snow", "snowhills"):
        stars(im, 12, 300, top=0.55); back = ridge(w, 13, h - 150, 60, (1, 3, 7), sharp=True)
        land(im, back, tex=lambda x, y: (y - back[x] < 14 - (x * 7 % 9)) or (hash2(x, y, 12) % 37 == 0))   # snow caps only
        land(im, ridge(w, 14, h - 60, 20), tex=lambda x, y: hash2(x, y, 14) % 5 == 0)
    elif base == "castlegarden":
        stars(im, 15, 600, top=0.45); land(im, [h - 150] * w, tex=brick(32, 16)); columns(im, 64, 12, h - 130)
        land(im, [h - 28] * w, tex=tiles.ticks); tiles_row(im, ["B3,1", "B4,1", None, "B0,1"], h - 44, 32, 5)
    elif base == "mountain":
        stars(im, 16, 450, top=0.5); moon(im, 420, 60, 18); land(im, ridge(w, 17, h - 190, 90, (1, 2, 5), sharp=True), tex=rock(17, 90))
        land(im, ridge(w, 18, h - 70, 30, (2, 3, 6), sharp=True), tex=tiles.specks)
    elif base in ("hills", "skyhills"):
        stars(im, 19, 520, top=0.5)
        if base == "skyhills": clouds(im, 20, 5, 40, 170)
        land(im, ridge(w, 21, h - 150, 40, (1, 2)), tex=tiles.ticks); land(im, ridge(w, 22, h - 70, 26, (2, 3)), tex=tiles.specks)
        tiles_row(im, ["B0,1", "B2,1", None, None, "B4,1", None], h - 100, 48, 7)
    elif base == "pipes":
        d = ImageDraw.Draw(im)
        for i in range(8):
            x = 20 + i * 64 + hash2(i, 23, 1) % 16; pw = 10 + hash2(i, 23, 2) % 3 * 6
            d.rectangle([x, 0, x + pw, h], fill=BLACK, outline=WHITE); d.line([x + 3, 0, x + 3, h], fill=DIM["grey"])
            for y in range(40 + hash2(i, 23, 3) % 60, h, 144): d.rectangle([x - 3, y, x + pw + 3, y + 8], fill=BLACK, outline=WHITE)
        for j in range(4):
            y = 50 + j * 108; ph = 8 + hash2(j, 24, 1) % 2 * 6
            d.rectangle([-1, y, w, y + ph], fill=BLACK, outline=WHITE)
            for x in range(30 + hash2(j, 24, 2) % 60, w, 128): d.rectangle([x, y - 3, x + 8, y + ph + 3], fill=BLACK, outline=C["maroon"])
    elif base == "waterfall":
        land(im, ridge(w, 25, 90, 30, (1, 3), sharp=True), tex=rock(25, 80)); p = im.load()
        for x in range(180, 330):
            for y in range(60, h):
                if hash2(x, 0, 26) % 3 == 0 and (y + fr * 6 + hash2(x, 1, 26) % 24) % 24 < 14: p[x, y] = C["blue"] if hash2(x, 2, 26) % 4 else WHITE
                else: p[x, y] = BLACK
        d = ImageDraw.Draw(im); d.line([179, 60, 179, h], fill=WHITE); d.line([330, 60, 330, h], fill=WHITE)
        land(im, ridge(w, 27, h - 40, 10, (2, 5)), tex=tiles.waves, colour="blue")
    elif base == "forest":
        stars(im, 28, 800, top=0.3); d = ImageDraw.Draw(im)
        for i in range(22):
            x = hash2(i, 29, 1) % w; tw = 6 + hash2(i, 29, 2) % 4 * 4; far = i % 2
            for ox in (-w, 0, w):
                d.rectangle([x + ox, 0, x + ox + tw, h], fill=BLACK, outline=DIM["grey"] if far else WHITE)
                if not far:
                    for y in range(20 + hash2(i, 29, 3) % 40, h, 60): d.line([x + ox + 2, y, x + ox + tw - 2, y + 3], fill=DIM["grey"])
        p = im.load()
        for x in range(w):                                    # fireflies drift between the three frames
            for y in range(h):
                if hash2(x, y, 30) % 2600 == fr: p[x, y] = C["yellow"]
        land(im, ridge(w, 31, h - 30, 8, (3, 5)), tex=tiles.ticks)
    elif base == "dungeon":
        im = pattern(w, h, brick(32, 16)); windows(im, 128, 120, 28, 40); windows(im, 128, 300, 28, 40)
    elif base == "volcano":
        stars(im, 32, 700, top=0.4); d = ImageDraw.Draw(im)
        for ox in (-w, 0, w):
            d.polygon([(ox + 96, h - 50), (ox + 220, 110), (ox + 292, 110), (ox + 416, h - 50)], fill=BLACK, outline=WHITE)
            for k in range(6): d.line([(ox + 232 + k * 10, 112), (ox + 200 + k * 22 + hash2(k, 33, 1) % 20, 180 + hash2(k, 33, 2) % 120)], fill=C["maroon"])
        clouds(im, 34, 3, 60, 100, colour=C["maroon"]); land(im, ridge(w, 35, h - 46, 14, (2, 3), sharp=True), tex=tiles.cross, colour="maroon")
    elif base == "castle":
        im = pattern(w, h, brick(32, 16, True, 4)); columns(im, 128, 16, 150, arch=False); windows(im, 128, 60, 24, 50, glow="maroon", bars=False)
        d = ImageDraw.Draw(im)
        for x in range(0, w, 64): d.pieslice([x, h - 120, x + 64, h - 60], 0, 180, fill=C["maroon"], outline=WHITE)
        land(im, [h - 60] * w, tex=brick(16, 8))
    elif base == "fort": im = pattern(w, h, lambda x, y: brick(64, 32)(x, y) or (DIM["grey"] if hash2(x // 2, y // 2, 36) % 61 == 0 else None))
    elif base == "ghost":
        im = pattern(w, h, lambda x, y: DIM["purple"] if (x % 32 in (0, 1) or (x // 32 + y // 4) % 9 == 0 and y % 4 == 0) else None)
        windows(im, 256, 90, 40, 70, glow="purple", bars=True); windows(im, 256, 330, 40, 70, bars=True)
        d = ImageDraw.Draw(im); d.rectangle([0, 250, w, 262], fill=BLACK, outline=WHITE)
        for k in range(6): d.arc([-30 + k * 6, -30 + k * 6, 60 - k * 6, 60 - k * 6], 0, 90, fill=DIM["grey"])     # cobweb
    elif base == "airship":
        im = pattern(w, h, lambda x, y: True if y % 32 == 31 or (x % 64 == (y // 32 % 2) * 32 and y % 32 > 0) else None)
        d = ImageDraw.Draw(im)
        for x in (64, 192): d.ellipse([x - 12, 100, x + 12, 124], fill=BLACK, outline=WHITE); d.ellipse([x - 8, 104, x + 8, 120], outline=C["blue"])
    elif base == "stormy":
        rain(im, 37, 260); clouds(im, 38, 8, 20, 90, colour=WHITE); d = ImageDraw.Draw(im)
        pts = [(300, 60), (290, 100), (304, 104), (286, 150), (298, 152), (280, 200)]; d.line(pts, fill=C["yellow"])
        land(im, ridge(w, 39, h - 20, 6, (2, 5)), tex=tiles.waves, colour="blue")
    elif base == "cave_entrance":
        stars(im, 40, 400, top=0.7); moon(im, 256, 90, 20)
        up = ridge(w, 41, 60, 30, (1, 3, 6), sharp=True); p = im.load()
        for x in range(w):                                    # hanging rock roof at both sides, open sky in the middle
            depth = up[x] + int(120 * abs(math.cos(math.pi * x / w)) ** 3)
            for y in range(0, min(h, depth)): p[x, y] = WHITE if (hash2(x // 2, y // 2, 42) % 67 == 0 or y == depth - 1) else BLACK
        land(im, ridge(w, 43, h - 50, 16, (1, 4), sharp=True), tex=rock(43, 70))
    elif base == "toadhouse":
        im = pattern(w, h, lambda x, y: DIM["blue"] if ((x % 32 == 16 and y % 32 < 20) or ((x % 32 - 16) ** 2 + (y % 32 - 24) ** 2) in range(9, 17)) else None)
        d = ImageDraw.Draw(im); d.rectangle([0, h - 70, w, h - 64], fill=BLACK, outline=WHITE); land(im, [h - 40] * w, tex=lambda x, y: (x % 32 == 0) or None)
    elif base == "minigame":
        im = pattern(w, h, lambda x, y: "maroon" if (x % 24 in (0, 1, 2) and y < 100 + 6 * math.sin(x / 8)) else None)
        d = ImageDraw.Draw(im)
        for x in range(0, w, 48): d.pieslice([x, -30, x + 48, 30], 0, 180, fill=C["maroon"], outline=C["yellow"])
        land(im, [h - 24] * w, tex=lambda x, y: (y % 8 == 0) or None)
    elif n == "title":                                       # transparent, 192x96: the name in block letters
        im = art.panel(w, h); x = 0                          # black plate so it reads on any backdrop
        for line, yy, col in (("PLATFORMER", 10, None), ("ED", 50, "maroon")):
            t = Image.new("RGBA", (16 * len(line), 16), (0, 0, 0, 0))
            for i, ch in enumerate(line):
                k = ord(ch) - 65; t.alpha_composite(art.tint(art.tile(f"B{35 + k % 13},{18 + k // 13}"), col), (i * 16, 0))
            s = 2 if len(line) <= 5 else 1; t = t.resize((t.width * s, t.height * s), Image.NEAREST)
            im.alpha_composite(t, ((w - t.width) // 2, yy))
        ImageDraw.Draw(im).line([16, 36, w - 17, 36], fill=C["yellow"])
    elif n == "anniversary":                                 # splash card shown after the logo
        d = ImageDraw.Draw(im); d.rectangle([6, 6, w - 7, h - 7], outline=WHITE); d.rectangle([10, 10, w - 11, h - 11], outline=DIM["grey"])
        for i, (s, f, col) in enumerate((("A NOIR", "6x13", "white"), ("PLATFORMER", "6x13", "white"), ("EDITOR", "6x13", "white"), ("art: Kenney 1-bit packs (CC0)", "5x7", "yellow"), ("engine: Hello Fangaming", "5x7", "white"))):
            t = art.text(s, f, C[col]); s2 = 2 if f == "6x13" else 1; t = t.resize((t.width * s2, t.height * s2), Image.NEAREST)
            im.alpha_composite(t.crop((0, 0, min(t.width, w), t.height)), (max(0, (w - t.width) // 2), 22 + i * 30 + (16 if i > 2 else 0)))
    else:
        return None
    if n not in ("title", "anniversary"): im = recolour(im, SKY.get(base, SKY["classic"]))
    return im

# colour experiment: backdrops sit on a dark coloured sky and their line work is dimmed towards
# it, so they stay behind the white-outlined, colour-filled foreground
SKY = dict(classic=(18, 26, 66), starrynight=(14, 20, 58), clouds=(24, 36, 84), underground=(34, 26, 30), cave_blue=(14, 30, 52),
           underwater=(8, 40, 74), desert=(58, 34, 52), desertbricks=(52, 38, 26), snow=(28, 42, 80), snowhills=(28, 42, 80),
           castlegarden=(20, 34, 60), mountain=(22, 28, 62), hills=(16, 36, 62), skyhills=(22, 40, 78), ice=(18, 48, 76),
           metal=(34, 38, 46), pipes=(22, 34, 34), waterfall=(14, 40, 50), forest=(12, 38, 34), bonus=(40, 22, 60),
           dungeon=(34, 30, 44), volcano=(52, 18, 24), castle=(40, 26, 40), fort=(40, 38, 44), ghost=(30, 18, 46),
           airship=(46, 32, 26), stormy=(26, 30, 48), cave_entrance=(20, 24, 54), toadhouse=(44, 30, 40), minigame=(36, 20, 30))
def recolour(im, sky):
    line = tuple(min(255, int(c * 2.1) + 44) for c in sky) + (255,); sky = sky + (255,)
    p = im.load()
    for y in range(im.height):
        for x in range(im.width):
            c = p[x, y]
            if c == BLACK: p[x, y] = sky
            elif c == WHITE: p[x, y] = line
            elif c[0] < 80 and c[1] < 80 and c[2] < 90: p[x, y] = tuple((a + b) // 2 for a, b in zip(c[:3], line[:3])) + (255,)
    return im

def main():
    img = unpack(sys.argv[1]); p = find_form(img)
    dw = DataWin(bytes(img[p:p + 8 + struct.unpack_from("<I", img, p + 4)[0]]), p)
    texs = [Image.open(io.BytesIO(dw.texture_png(i))).convert("RGBA") for i in range(len(dw.textures))]
    d = os.path.join(art.OUT, "art", "gen_bg"); os.makedirs(d, exist_ok=True); ddir = os.path.join(art.OUT, "art", "drawn")
    made = kept = 0; thumbs = []
    for b in dw.backgrounds:
        name = b["name"]; w, h = b["frame"]["bound"]; f = b["frame"]; x, y, sw, sh = f["src"]
        if name == "bg_tiles":
            im, _ = tiles.build(texs[f["tex"]].crop((x, y, x + sw, y + sh)))
        else:
            im = make(name, w, h)
            if im is None:                                   # bg_logo (the author's own logo) and the plain editor grid
                im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); im.paste(texs[f["tex"]].crop((x, y, x + sw, y + sh)), f["tgt"][:2]); kept += 1
        dp = os.path.join(ddir, name + ".png")
        if os.path.exists(dp) and Image.open(dp).size == (w, h): im = Image.open(dp).convert("RGBA")
        im.save(os.path.join(d, name + ".png")); made += 1
        if w >= 256 and name not in ("bg_tiles",): thumbs.append((name, im))
    cols = 4; tw, th = 256, 216
    sheet = Image.new("RGBA", (cols * (tw + 4), ((len(thumbs) + cols - 1) // cols) * (th + 4)), (24, 24, 40, 255))
    for i, (name, im) in enumerate(thumbs):                  # half-size thumbnails are for the contact sheet only
        t = im.resize((im.width // 2, im.height // 2), Image.NEAREST).crop((0, 0, tw, th)); bgc = Image.new("RGBA", t.size, (70, 0, 90, 255)); bgc.alpha_composite(t)
        sheet.paste(bgc, ((i % cols) * (tw + 4), (i // cols) * (th + 4)))
    sheet.save(os.path.join(art.OUT, "preview", "backdrops.png"))
    print("backgrounds written:", made, "kept from the game:", kept)

if __name__ == "__main__":
    main()
