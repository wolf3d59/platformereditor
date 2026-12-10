#!/usr/bin/env python3
"""The mount: a gaunt black steed for the ghast to ride (the game's 16 "yoshi" sprites).

Source: "Animated Horse" by ScratchIO, CC0 (https://opengameart.org/content/animated-horse), kept
in char/.  Its frames are 60x33 and the horse faces left; the game wants 32x32 frames facing right
(40x32 for the lunge).  So each frame is turned round, reduced to a silhouette, shrunk, and redrawn
in the game's style: black inside, a thin moonlit edge, a red eye, a few ribs, and a tattered mane
and tail that are drawn here rather than taken from the source.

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

def _stretch(g, shoulder, reach, drop):
    """push everything in front of the shoulder forward and down: the neck stretching out to bite"""
    out = [[False] * 80 for _ in range(40)]
    for y in range(33):
        for x in range(60):
            if not g[y][x]: continue
            if x <= shoulder: out[y][x] = True; continue
            t = (x - shoulder) / (59 - shoulder)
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

def steed_frame(pose, variant, i, W, H):
    strip, fr = POSES[pose][i % 2]
    g = _source(strip, fr); rump = _cut_tail(g)
    lunge = pose == "lick"
    if lunge: g = _stretch(g, 44, (0.25, 0.75)[i % 2], (3, 9)[i % 2])
    m = _shrink(g); h, w = len(m), len(m[0])
    edge = EDGE[variant or "w"]
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ox = 32 - round(60 * SCALE); oy = H - h                           # nose at the right edge of a 32-wide frame, hooves on the ground
    rump_x = ox + round(rump * SCALE)
    def inside(x, y): return 0 <= y < h and 0 <= x < w and m[y][x]
    body = [(x, y) for y in range(h) for x in range(w) if m[y][x]]
    for x, y in body:
        rim = not (inside(x - 1, y) and inside(x + 1, y) and inside(x, y - 1) and inside(x, y + 1))
        if 0 <= ox + x < W: im.putpixel((ox + x, oy + y), edge if rim else INK)
    def put(x, y, c=None):
        if 0 <= x < W and 0 <= y < H and im.getpixel((x, y))[3] == 0: im.putpixel((x, y), c or edge)
    top = min(y for x, y in body if x * 1.0 / SCALE <= rump + 6)       # top of the rump
    if pose == "jump": _wisps(put, rump_x + 1, oy + top + 1, 3, 10, 7, i, -0.45, 0.5)          # tail: streaming when in the air,
    else: _wisps(put, max(0, rump_x - 1), oy + top + 2, 3, 13, 7, i, 0.0, 1.0)               # hanging ragged otherwise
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
        if v == "" or p == "walk": cell.alpha_composite(rider, (2 + 8, 22 - 14))
        sheet.alpha_composite(cell.resize((46 * Z, 56 * Z), Image.NEAREST), ((k % 8) * 46 * Z, (k // 8) * 56 * Z))
    out = os.path.join(ROOT, "reskin", "preview", "steed_proto.png"); sheet.save(out); print(out)
