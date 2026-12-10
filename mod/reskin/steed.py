#!/usr/bin/env python3
"""The mount: a gaunt black steed for the ghast to ride (the game's 16 "yoshi" sprites).

Source: "Animated Horse" by ScratchIO, CC0 (https://opengameart.org/content/animated-horse), kept
in char/.  Its frames are 60x33 and the horse faces left; the game wants 32x32 frames facing right
(40x32 for the lunge).  So each frame is turned round, reduced to a silhouette, shrunk, and redrawn
in the game's style: black inside, a thin moonlit edge, a red eye, a few ribs and a tattered mane.
It has no tail: from the saddle back the body breaks up into drifting specks (FADE), so the
hindquarters trail off into nothing.  What it bites with is a beam (beam_frame, the game's
"tongue": a tip and a segment the game repeats along its length).

    python mod/reskin/steed.py            writes reskin/preview/steed_proto.png

art.py calls steed_frame(pose, variant, i, W, H) for every frame of the mount.
"""
import io, os, random, zipfile
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
PACK = os.path.join(ROOT, "char", "Animated Horse (ScratchIO, CC0).zip")
INK = (8, 8, 14, 255)                                      # the body: almost black, a touch of blue
EDGE = dict(w=(176, 184, 214, 255), r=(176, 60, 84, 255), y=(226, 190, 84, 255), b=(96, 122, 220, 255))   # edge light per colour variant
EYE = (255, 64, 64, 255)
SCALE = 0.7                                                # 60x33 source -> 42x23; the body alone just fits 32
# which source frames make each two-frame pose: (strip, frame)
POSES = dict(walk=[("Walk", 0), ("Walk", 4)], jump=[("Run", 1), ("Run", 4)], hold=[("Walk", 0), ("Walk", 4)], lick=[("Walk", 0), ("Walk", 0)])

_strips = {}
def _source(strip, i):
    """one source frame as a boolean grid, turned to face right"""
    if strip not in _strips:
        with zipfile.ZipFile(PACK) as z: _strips[strip] = Image.open(io.BytesIO(z.read("Horse/Horse_%s.png" % strip))).convert("RGBA")
    im = _strips[strip].crop((i * 60, 0, i * 60 + 60, 33)).transpose(Image.FLIP_LEFT_RIGHT)
    a = im.split()[3]
    return [[a.getpixel((x, y)) > 40 for x in range(60)] for y in range(33)]

def _cut_tail(g):
    """the source's tail hangs behind the rump (left, after turning): rub it out; ours is drawn afresh"""
    cols = [sum(g[y][x] for y in range(33)) for x in range(60)]
    rump = next(x for x in range(60) if cols[x] >= 12)                 # first column that is solid body
    for y in range(33):
        for x in range(rump): g[y][x] = False
    return rump

SHOULDER, TUCK = 44, 0.62                                  # source column of the shoulder; how much of the neck's length is kept
NOSE = round(SHOULDER + (60 - SHOULDER) * TUCK)            # where the nose ends up after tucking
def _tuck(g):
    """draw the neck in: the head is carried closer to the chest, which leaves the rider room to sit
    over the middle of the back (the game puts him at the centre of the frame)"""
    out = [[False] * 60 for _ in range(33)]
    for y in range(33):
        for x in range(60):
            sx = x if x <= SHOULDER else round(SHOULDER + (x - SHOULDER) / TUCK)
            if sx < 60 and g[y][sx]: out[y][x] = True
    return out

def _stretch(g, shoulder, reach, drop):
    """push everything in front of the shoulder forward and down: the neck stretching out to bite"""
    out = [[False] * 80 for _ in range(40)]
    for y in range(33):
        for x in range(60):
            if not g[y][x]: continue
            if x <= shoulder: out[y][x] = True; continue
            t = min(1.0, (x - shoulder) / (NOSE - 1.0 - shoulder))
            for k in range(3):                                         # fill the gaps stretching leaves
                nx = int(shoulder + (x - shoulder) * (1 + reach) + k * reach); ny = int(y + t * drop)
                if 0 <= nx < 80 and 0 <= ny < 40: out[ny][nx] = True
    return out

def _shrink(g):
    """reduce the grid by SCALE: a pixel is kept if enough of its area was covered"""
    H, W = len(g), len(g[0]); h, w = round(H * SCALE), round(W * SCALE)
    big = Image.new("L", (W, H)); big.putdata([255 if v else 0 for row in g for v in row])
    small = big.resize((W * 5, H * 5), Image.NEAREST).resize((w, h), Image.BOX)
    return [[small.getpixel((x, y)) > 96 for x in range(w)] for y in range(h)]

def _wisps(put, x0, y0, n, length, seed, frame, dx, dy):
    """ragged strands from (x0, y0), each step moving (dx, dy): the tail"""
    r = random.Random(seed)
    for s in range(n):
        ln = length - r.randint(0, 3); sway = r.randint(0, 3)
        for k in range(ln):
            x = x0 + s * 0.8 + dx * k + (1 if (k + frame * 2 + sway) % 5 < 2 else 0); y = y0 + dy * k
            if k > ln * 0.6 and (k + s + frame) % 2: continue         # the ends break up into dots
            put(int(x), int(y))

BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))
FADE = 0.60                                                # the body starts to break up this far back from the nose (fraction of its length)
def beam_frame(i, W, H):
    """the bite: frame 0 is the tip (a flare), frame 1 the segment repeated behind it"""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); core, glow, dim = (255, 255, 255, 255), EDGE["w"], (112, 84, 170, 255)
    if i % 2:                                              # segment: white core, pale sheath, a broken violet fringe
        for x in range(W):
            for y, c in ((2, core), (3, core), (1, glow), (4, glow)): im.putpixel((x, y), c)
            if x % 4 == 1: im.putpixel((x, 0), dim)
            if x % 4 == 3: im.putpixel((x, 5), dim)
    else:                                                  # tip: the beam ends in a four-pointed flare
        for x, y, c in ((0, 2, core), (0, 3, core), (1, 2, core), (1, 3, core), (2, 2, core), (2, 3, core), (3, 2, core), (3, 3, core), (4, 2, core), (4, 3, core),
                        (5, 2, glow), (5, 3, glow), (6, 2, glow), (7, 3, dim), (3, 1, core), (3, 4, core), (3, 0, glow), (3, 5, glow), (2, 1, glow), (4, 1, glow), (2, 4, glow), (4, 4, glow),
                        (0, 1, glow), (0, 4, glow), (1, 1, glow), (1, 4, glow), (5, 0, dim), (5, 5, dim), (1, 0, dim), (1, 5, dim)):
            im.putpixel((x, y), c)
    return im

def steed_frame(pose, variant, i, W, H):
    strip, fr = POSES[pose][i % 2]
    g = _source(strip, fr); rump = _cut_tail(g); g = _tuck(g)
    lunge = pose == "lick"
    if lunge: g = _stretch(g, SHOULDER, (0.25, 0.75)[i % 2], (3, 9)[i % 2])
    m = _shrink(g); h, w = len(m), len(m[0])
    edge = EDGE[variant or "w"]
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ox = 32 - round(NOSE * SCALE); oy = H - h                           # nose at the right edge of a 32-wide frame, hooves on the ground
    rump_x = ox + round(rump * SCALE)
    def inside(x, y): return 0 <= y < h and 0 <= x < w and m[y][x]
    body = [(x, y) for y in range(h) for x in range(w) if m[y][x]]
    x_lo = min(x for x, y in body); x_hi = max(x for x, y in body)
    if lunge: x_hi = min(x_hi, x_lo + round(NOSE * SCALE) - round(rump * SCALE))      # the stretched neck does not move the fade
    fade_x = x_hi - (x_hi - x_lo) * FADE
    smoke = tuple(c * 2 // 3 for c in edge[:3]) + (255,)
    for x, y in body:
        rim = not (inside(x - 1, y) and inside(x + 1, y) and inside(x, y - 1) and inside(x, y + 1))
        t = (fade_x - x) / (fade_x - x_lo + 1.0)                     # 0 at the saddle, 1 at the last of the rump
        px, py, c = ox + x, oy + y, edge if rim else INK
        if t > 0:
            if BAYER[(y + i) % 4][(x + 2 * i) % 4] < t * 14 - 1: continue          # more and more of it is simply not there
            if t > 0.3: c = edge if rim else smoke                   # what is left are specks of light, not black flesh,
            py -= int(t * 2) if (x + y) % 2 and t > 0.5 else 0                 # drifting up
            px -= int(t * 1.5)                                       # and back
        if 0 <= px < W and 0 <= py < H: im.putpixel((px, py), c)
    def put(x, y, c=None):
        if 0 <= x < W and 0 <= y < H and im.getpixel((x, y))[3] == 0: im.putpixel((x, y), c or edge)
    # mane: short strands off the back of the neck; ribs: three slanting strokes on the barrel
    neck = [(x, y) for x, y in body if x > w * (0.62 if not lunge else 0.5) and not inside(x, y - 1) and not inside(x - 1, y - 1)]
    for k, (x, y) in enumerate(sorted(neck)[:7]):
        if (k + i) % 2 == 0: put(ox + x - 1, oy + y - 1); put(ox + x - 2, oy + y - 1 - (k % 3 == 0))
    bx = [x for x, y in body if inside(x, y - 3) and inside(x, y + 3)]
    if bx:
        mid = (min(bx) + max(bx)) // 2; ys = [y for x, y in body if x == mid]; cy = (min(ys) + max(ys)) // 2
        for k in (-3, 0, 3):
            for d in range(3):
                x, y = mid + k + (1 - d), cy - 1 + d
                if inside(x, y) and all(inside(x + a, y + b) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))): im.putpixel((ox + x, oy + y), tuple(c * 3 // 5 for c in edge[:3]) + (255,))
    # eye: the highest part of the head, a little back from the nose
    head = [(x, y) for x, y in body if x >= max(a for a, b in body) - 5]
    if head:
        hx = max(a for a, b in head) - 3; hy = min(b for a, b in head if a == hx) + 1 + (1 if lunge else 0)
        if 0 <= ox + hx < W: im.putpixel((ox + hx, oy + hy), EYE)
    if pose == "hold":                                                 # something in its jaws
        nx = max(a for a, b in body); ny = max(b for a, b in body if a == nx)
        put(ox + nx + 1, oy + ny, (242, 201, 76, 255)); put(ox + nx + 1, oy + ny + 1, (242, 201, 76, 255))
    return im

if __name__ == "__main__":
    import ghast
    rider = ghast.ghast_pose("ride", 0, 16, 32)
    cells = [(p, v, i) for v in ("", "r", "y", "b") for p in ("walk", "jump", "hold", "lick") for i in (0, 1)]
    Z = 4; sheet = Image.new("RGBA", (8 * 46 * Z, 4 * 56 * Z), (22, 28, 58, 255))
    for k, (p, v, i) in enumerate(cells):
        W = 40 if p == "lick" else 32; f = steed_frame(p, v, i, W, 32)
        cell = Image.new("RGBA", (46, 56), (0, 0, 0, 0)); cell.alpha_composite(f, (2, 22))
        if p == "lick" and i:                                            # the beam as the game lays it: segments, then the tip
            for bx in (34,): cell.alpha_composite(beam_frame(0, 8, 6), (2 + bx, 22 + 14))
        if k % 16 < 8 and k // 8 % 2 == 0 and p == "walk": cell.alpha_composite(Image.new("RGBA", (46, 56), (0, 0, 0, 0)))
        if v == "" or p == "walk": cell.alpha_composite(rider, (2 + 8, 22 - 14))
        sheet.alpha_composite(cell.resize((46 * Z, 56 * Z), Image.NEAREST), ((k % 8) * 46 * Z, (k // 8) * 56 * Z))
    out = os.path.join(ROOT, "reskin", "preview", "steed_proto.png"); sheet.save(out); print(out)
