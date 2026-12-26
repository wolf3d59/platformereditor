#!/usr/bin/env python3
"""Builds the replacement tileset (bg_tiles, 51x32 slots of 16px).

Every slot keeps the footprint it has in the original sheet (levels refer to slots by column,row
and the collision shape of each slot is fixed in the game code).  Only two things are read from
the original: which pixels are empty, and where one flat material ends and the next begins.
Everything visible is new: 1px white outlines, and a mathematical fill per material
(specks, bricks, waves, hatching, checks).  PACK_TILES puts Kenney tiles into slots where the
packs have the real thing.  A PNG named reskin/art/drawn/tile_<col>_<row>.png replaces a slot.

    python mod/reskin/tiles.py "Mario Editor.orig.exe"      -> reskin/art/gen_bg/bg_tiles.png
"""
import colorsys, io, os, struct, sys
from collections import Counter, deque
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
from datawin import DataWin, find_form
from unpack import unpack
import art

W, H = 816, 512
T_, DARK, GREY, LIGHT, RED, BROWN, YELLOW, GREEN, BLUE, PURPLE = range(10)

def classify(px):
    r, g, b, a = px
    if a < 128: return T_
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255); h *= 360
    if v < 0.22: return DARK
    if s < 0.2: return LIGHT if v > 0.78 else GREY
    if h < 15 or h >= 335: return RED
    if h < 45: return BROWN
    if h < 70: return YELLOW
    if h < 170: return GREEN
    if h < 262: return BLUE
    return PURPLE

def hash2(x, y, seed=0):
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xffffffff
    n = ((n ^ (n >> 13)) * 1274126177) & 0xffffffff
    return (n ^ (n >> 16)) & 0xffff

# fill per material: f(x, y) -> None (black) or a palette colour name
def specks(x, y): return "white" if hash2(x // 1, y // 1, 1) % 41 == 0 else None
def bricks(x, y):
    row = y // 4
    return "white" if (y % 4 == 3 or (x + (row % 2) * 4) % 8 == 7) and hash2(x // 8, row, 2) % 5 else None
def waves(x, y): return "blue" if (y + (1 if (x // 2) % 4 in (1, 2) else 0)) % 5 == 0 and (x % 8) < 6 else None
def hatch(x, y): return "yellow" if (x + y) % 6 == 0 and hash2((x + y) // 6, (x - y) // 8, 3) % 3 else None
def cross(x, y): return "maroon" if ((x + y) % 6 == 0 or (x - y) % 6 == 0) else None
def ticks(x, y): return "white" if (x % 5 == (y // 4 * 2) % 5 and y % 4 in (1, 2)) and hash2(x // 5, y // 4, 4) % 3 == 0 else None
def stipple(x, y): return "purple" if (x + 2 * y) % 5 == 0 and y % 2 == 0 else None
def snow(x, y): return None if hash2(x, y, 5) % 29 == 0 else "white"
FILL = {GREY: bricks, LIGHT: snow, RED: cross, BROWN: specks, YELLOW: hatch, GREEN: ticks, BLUE: waves, PURPLE: stipple, DARK: lambda x, y: None}

# colour experiment: every material is a filled colour so solid ground never looks like the backdrop
BODY = {GREY: (84, 88, 104), LIGHT: (214, 218, 230), RED: (140, 36, 56), BROWN: (104, 66, 44), YELLOW: (176, 136, 40),
        GREEN: (44, 112, 66), BLUE: (48, 84, 168), PURPLE: (110, 60, 156), DARK: (30, 30, 40)}
MARK = {k: tuple(min(255, int(c * 1.45) + 24) for c in v) for k, v in BODY.items()}
MARK[LIGHT] = (150, 156, 176)
THEME_BODY = [BROWN, YELLOW, BLUE, GREY, RED, GREEN]
# slots where a pack tile is the right thing: (col, row): tile ref  (see art.tile)
PACK_TILES = {
    (47, 6): "A17,3", (48, 6): "A12,3", (49, 6): "A13,3", (50, 6): "A14,3", (50, 7): "A15,3",      # signs
    (47, 7): "B1,3", (48, 7): "A0,4", (49, 7): "B1,3",                                              # fence, ladder
}
SOLID = set(); BODYOF = {}
def _patch(c, r, ref_c, ref_r, w, h, sheet="A"):
    for j in range(h):
        for i in range(w):
            PACK_TILES[(c + i, r + j)] = f"{sheet}{ref_c + i},{ref_r + j}"; SOLID.add((c + i, r + j))
def wilted(ref):
    """a muted Pixel Line plant with its head drooping to one side"""
    t = art.tile(ref, plant=True); o = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y in range(16):
        dx = 3 if y < 4 else 2 if y < 7 else 1 if y < 9 else 0
        o.alpha_composite(t.crop((0, y, 16 - dx, y + 1)), (dx, y))
    return o
SPECIAL = {}                                              # (col, row) -> ready-made tile image
# the six terrain themes share one 10x8 layout; its closed platforms are plain nine-patches,
# which is exactly what the Platformer Pack's six terrain sets are (3x3 + column + row + single)
THEMES = [(0, 0), (10, 0), (20, 0), (0, 8), (10, 8), (20, 8)]
SETS = [(10, 5), (15, 5), (10, 9), (10, 13), (15, 9), (15, 13)]
for k_, ((tc, tr), (sc, sr)) in enumerate(zip(THEMES, SETS)):
    for cc in range(tc, tc + 10):
        for rr in range(tr, tr + 8): BODYOF[(cc, rr)] = THEME_BODY[k_]
    _patch(tc, tr + 4, sc, sr, 3, 3); _patch(tc + 9, tr + 4, sc + 3, sr, 1, 3)
    _patch(tc + 6, tr + 6, sc, sr + 3, 3, 1); _patch(tc, tr + 7, sc + 3, sr + 3, 1, 1)
    SPECIAL[(tc + 9, tr + 7)] = ["C3,3", "C2,3", "C5,3", "C4,3", "C1,3", "C0,3"][k_]        # the theme's little plant, wilted
    if k_ in (3, 5):                                      # two themes use the 1-Bit Cemetery ground (grass top, cobbled edge)
        for (i, j), (dc, dr) in {(0, 0): (1, 5), (1, 0): (2, 5), (2, 0): (7, 5), (0, 1): (1, 6), (1, 1): (4, 4), (2, 1): (7, 6),
                                 (0, 2): (1, 7), (1, 2): (2, 7), (2, 2): (7, 7)}.items(): PACK_TILES[(tc + i, tr + 4 + j)] = f"D{dc},{dr}"
        for i in range(3): PACK_TILES[(tc + 6 + i, tr + 6)] = f"D{3 + i},1"
for k, (sc, sr) in enumerate([(15, 9), (10, 5), (15, 13), (10, 13)]):                               # rock platforms
    _patch(39 + 3 * k, 3, sc, sr, 3, 3)
    for cc in range(3):
        for rr in range(3): BODYOF[(39 + 3 * k + cc, 3 + rr)] = [BROWN, BLUE, YELLOW, GREY][k]
for k, (sc, sr) in enumerate([(17, 17), (11, 17), (14, 17), (17, 17), (11, 17)]):                   # big blocks
    _patch(30 + 4 * k, 0, sc, sr, 3, 3)
    for cc in range(3):
        for rr in range(3): BODYOF[(30 + 4 * k + cc, rr)] = [BLUE, GREEN, RED, GREY, YELLOW][k]
for k, ref in enumerate(["B1,0", "B3,0", "B6,0"]):                                                  # plain 3x3 fills
    for j in range(3):
        for i in range(3): PACK_TILES[(3 * k + i, 16 + j)] = ref; SOLID.add((3 * k + i, 16 + j))

def build(orig):
    px = orig.load()
    cls = [[classify(px[x, y]) for x in range(W)] for y in range(H)]
    # outline pixels of the original (dark) and tiny details take the material around them
    def neighbours(x, y):
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if 0 <= x + dx < W and 0 <= y + dy < H: yield x + dx, y + dy
    for _ in range(4):
        new = [row[:] for row in cls]
        for y in range(H):
            for x in range(W):
                if cls[y][x] == DARK:
                    c = Counter(cls[b][a] for a, b in neighbours(x, y) if cls[b][a] not in (T_, DARK))
                    if c: new[y][x] = c.most_common(1)[0][0]
        cls = new
    for _ in range(2):                                     # 3x3 majority: ragged texture edges become clean ones
        new = [row[:] for row in cls]
        for y in range(1, H - 1):
            for x in range(1, W - 1):
                if cls[y][x] == T_: continue
                c = Counter(cls[y + dy][x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if cls[y + dy][x + dx] != T_)
                k, n = c.most_common(1)[0]
                if n >= 5: new[y][x] = k
        cls = new
    seen = [[False] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            if seen[y][x] or cls[y][x] == T_: continue
            k = cls[y][x]; comp = [(x, y)]; seen[y][x] = True; q = deque(comp); border = Counter()
            while q:
                a, b = q.popleft()
                for c, d in neighbours(a, b):
                    if cls[d][c] == k:
                        if not seen[d][c]: seen[d][c] = True; comp.append((c, d)); q.append((c, d))
                    elif cls[d][c] != T_: border[cls[d][c]] += 1
            if len(comp) < 40 and border:                  # a detail, not a material
                k2 = border.most_common(1)[0][0]
                for a, b in comp: cls[b][a] = k2
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0)); o = out.load()
    for y in range(H):
        for x in range(W):
            k = cls[y][x]
            if k == T_: continue
            edge = any(cls[b][a] == T_ for a, b in neighbours(x, y)) or \
                   (x + 1 < W and cls[y][x + 1] not in (k, T_)) or (y + 1 < H and cls[y + 1][x] not in (k, T_))
            # a silhouette that runs off the edge of the sheet is not an edge
            if edge: o[x, y] = art.WHITE
            else:
                c = FILL[k](x, y); o[x, y] = (MARK[k] if c else BODY[k]) + (255,)
    for (c, r), ref in PACK_TILES.items():
        t = art.tile(ref, (c, r) in SOLID)
        if (c, r) in BODYOF:                                  # pack tile: its black interior takes the slot's material colour
            cnt = Counter(cls[yy][xx] for yy in range(r * 16 + 4, r * 16 + 12) for xx in range(c * 16 + 4, c * 16 + 12) if cls[yy][xx] != T_)
            tp = t.load(); bc = BODY[cnt.most_common(1)[0][0] if cnt else BODYOF[(c, r)]] + (255,)
            for yy in range(16):
                for xx in range(16):
                    if tp[xx, yy] == art.BLACK: tp[xx, yy] = bc
        out.paste(Image.new("RGBA", (16, 16), (0, 0, 0, 0)), (c * 16, r * 16)); out.alpha_composite(t, (c * 16, r * 16))
    for (c, r), ref in SPECIAL.items():
        out.paste(Image.new("RGBA", (16, 16), (0, 0, 0, 0)), (c * 16, r * 16)); out.alpha_composite(wilted(ref), (c * 16, r * 16))
    # Pieces whose colour was taken from the wrong material: the right end of each one-tile-high platform and the
    # single block of the six terrains, and two corners.  Each has a mirror image that is right.
    flip = lambda c, r: out.crop((c * 16, r * 16, c * 16 + 16, r * 16 + 16)).transpose(Image.FLIP_LEFT_RIGHT)
    for c, r in ((0, 4), (10, 4), (20, 4), (0, 12), (10, 12), (20, 12)):
        right = flip(c + 6, r + 2); out.paste(right, ((c + 8) * 16, (r + 2) * 16))
        one = out.crop(((c + 6) * 16, (r + 2) * 16, (c + 7) * 16, (r + 3) * 16)); one.paste(right.crop((8, 0, 16, 16)), (8, 0)); out.paste(one, (c * 16, (r + 3) * 16))
    for c in (42, 45): out.paste(flip(c + 2, 3), (c * 16, 3 * 16))
    ddir = os.path.join(art.OUT, "art", "drawn"); used = 0
    if os.path.isdir(ddir):
        for f in os.listdir(ddir):
            if f.startswith("tile_") and f.endswith(".png"):
                c, r = map(int, f[5:-4].split("_")); t = Image.open(os.path.join(ddir, f)).convert("RGBA")
                if t.size == (16, 16): out.paste(t, (c * 16, r * 16)); used += 1
    return out, used

def main():
    img = unpack(sys.argv[1]); p = find_form(img)
    dw = DataWin(bytes(img[p:p + 8 + struct.unpack_from("<I", img, p + 4)[0]]), p)
    b = [b for b in dw.backgrounds if b["name"] == "bg_tiles"][0]["frame"]
    tex = Image.open(io.BytesIO(dw.texture_png(b["tex"]))).convert("RGBA")
    x, y, w, h = b["src"]; orig = tex.crop((x, y, x + w, y + h))
    out, used = build(orig)
    d = os.path.join(art.OUT, "art", "gen_bg"); os.makedirs(d, exist_ok=True)
    out.save(os.path.join(d, "bg_tiles.png"))
    prev = Image.new("RGBA", (W, H), (24, 24, 40, 255)); prev.alpha_composite(out)
    prev.resize((W * 2, H * 2), Image.NEAREST).save(os.path.join(art.OUT, "preview", "tileset.png"))
    print("bg_tiles.png written; hand-drawn slots used:", used)

if __name__ == "__main__":
    main()
