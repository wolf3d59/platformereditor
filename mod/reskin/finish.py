#!/usr/bin/env python3
"""Finished art for the sprites no pack covers (what art.py calls PLACEHOLDER or STAND-IN).

guides.py has a shape for each of them: dark inside, one-pixel outline, right size, pose and
baseline.  This turns a shape into game art in the style of the rest: the outline stays, the
inside becomes a material in three tones (light from the upper left, shade at the lower right),
and characters get their parts in different materials (face, cap, coat, trousers) by height.
The creatures whose shapes were too rough are drawn here as pixel maps instead (HAND).

    python mod/reskin/finish.py       writes reskin/art/finish/<sprite>_<frame>.png and
                                      reskin/preview/finish.png

art.py uses these files; a drawing in reskin/art/drawn/ still replaces any of them.
Run art.py first (the shapes borrow finished art from reskin/art/gen), then this, then art.py again.
"""
import csv, os, re, sys
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", ".."); sys.path.insert(0, HERE)
import guides
from guides import K, WH, GR, COL, LIT
OUT = os.path.join(ROOT, "reskin", "art", "finish")
h = lambda s: tuple(int(s[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
#             shade        middle       light
MAT = dict(
    slate=(h("23263a"), h("3b4160"), h("646c94")), iron=(h("262a36"), h("4a5166"), h("8a93ab")), coal=(h("0e0e16"), h("1b1c2a"), h("33354a")),
    bone=(h("8d8798"), h("c9c4cf"), h("f2eff2")), skin=(h("8a5a58"), h("c98f7e"), h("ecc4ab")), maroon=(h("43101f"), h("7c1c34"), h("b23a55")),
    blue=(h("1a2350"), h("2f438f"), h("5670cc")), purple=(h("2b1546"), h("552d80"), h("8a55bd")), gold=(h("6b4a12"), h("b98a28"), h("f2c94c")),
    wood=(h("2e1c18"), h("5a3a2c"), h("8d6247")), moss=(h("1c2a2a"), h("2f4a48"), h("557a72")), black=(K, K, K), coat=(h("2a2230"), h("4b3d50"), h("76647a")),
    glass=(h("16203c"), h("22335c"), h("3f5f98")))

def shade(im, zones):
    """zones: [(share of the height where it ends, material)], from the top"""
    W, H = im.size; p = im.load(); o = im.copy(); q = o.load(); bb = im.getbbox()
    if not bb: return o
    y0, y1 = bb[1], bb[3]
    dark = lambda x, y: 0 <= x < W and 0 <= y < H and p[x, y] == K
    for y in range(H):
        for x in range(W):
            if p[x, y] != K: continue
            t = (y - y0) / max(1, y1 - y0); s, m, l = next((MAT[z] for e, z in zones if t < e), MAT[zones[-1][1]])
            up, left, down, right = dark(x, y - 1), dark(x - 1, y), dark(x, y + 1), dark(x + 1, y)
            if (not up or not left) and (down or right): q[x, y] = l if (not up and not left) or not up else m
            elif not down or not right: q[x, y] = s
            else: q[x, y] = m
    return o
def grey(im, a=GR, b=(96, 104, 134, 255)): return recolour(im, {a: b})
def recolour(im, table):
    o = im.copy(); q = o.load()
    for y in range(o.height):
        for x in range(o.width):
            if q[x, y] in table: q[x, y] = table[q[x, y]]
    return o

INK = {".": (0, 0, 0, 0), "#": WH, "k": K, "g": GR, "y": COL["yellow"]}
def pic(rows, mats="", W=None, H=None, flip=False):
    """a pixel map: '.' empty, '#' outline, 'k' black, 'y' yellow; a letter a-f / A-F / 1-6 is the
    middle / light / shade tone of the n-th material in `mats`"""
    names = mats.split(); w = max(map(len, rows)); im = Image.new("RGBA", (w, len(rows)), (0, 0, 0, 0))
    for y, r in enumerate(rows):
        for x, c in enumerate(r):
            if c in INK: col = INK[c]
            elif c in "abcdef": col = MAT[names["abcdef".index(c)]][1]
            elif c in "ABCDEF": col = MAT[names["ABCDEF".index(c)]][2]
            else: col = MAT[names["123456".index(c)]][0]
            im.putpixel((x, y), col)
    if flip: im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if W and im.size != (W, H): o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); o.alpha_composite(im, ((W - im.width) // 2, H - im.height)); im = o
    return im

exec(open(os.path.join(HERE, "finish_maps.py")).read()) if os.path.exists(os.path.join(HERE, "finish_maps.py")) else None
HAND = globals().get("HAND", {})

GOON = [(.17, "slate"), (.34, "skin"), (.68, "coat"), (1, "coal")]
RULES = [(re.compile(r), z) for r, z in [
    (r"qblock_(spiked|winged)", [(1, "iron")]), (r"\w+block", [(1, "slate")]),
    (r"wiggler_mad\w*", [(1, "maroon")]), (r"wiggler\w*", [(1, "moss")]),
    (r"torpedolaunch", [(1, "slate")]), (r"torpedoglove", [(.7, "coat"), (1, "bone")]), (r"torpedoted", [(1, "iron")]),
    (r"lavalotus\w*|vulcanolotus", [(1, "maroon")]), (r"giantspike", [(1, "slate")]), (r"mechakoopa\w*", [(.75, "gold"), (1, "iron")]),
    (r"(v?engine)\w*|dinoflame\w*|bowserfire", [(1, "gold")]), (r"rockywrench_dead", [(1, "coat")]),
    (r"(hammer|sledge)bro\w*", GOON), (r"firebro\w*", [(.17, "maroon"), (.34, "skin"), (.68, "coat"), (1, "coal")]), (r"boomerangbro\w*", [(.17, "blue"), (.34, "skin"), (.68, "slate"), (1, "coal")]),
    (r"flyingbro", GOON), (r"flyingbro\w*", [(1, "wood")]), (r"sumobro\w*", [(.17, "slate"), (.36, "skin"), (.72, "maroon"), (1, "coal")]), (r"chargingchuck\w*", [(.2, "iron"), (.36, "skin"), (.74, "blue"), (1, "coal")]),
    (r"magiccircles|magicring|magicball", [(1, "purple")]), (r"reznor_wheel", [(1, "wood")]), (r"platformspin|arrowplatform|\w*platform\w*|bridge|donut\w*", [(1, "wood")]),
    (r"movingpipe", [(1, "iron")]), (r"movingsaw", [(.35, "iron"), (1, "wood")]), (r"walltriangle\w*", [(1, "slate")]), (r"flippers\w*", [(1, "iron")]), (r"powsquish", [(1, "blue")]),
    (r"door_bosslock", [(1, "gold")]), (r"hammer2|minibomb", [(1, "iron")]), (r"statue", [(1, "iron")]), (r"inshell", [(1, "maroon")]),
    (r"shell_red\w*|\w*koopa\w*_red\w*|koopa_red", [(1, "maroon")]), (r"shell_hyper\w*|\w*koopa\w*hyper\w*", [(1, "purple")]), (r"shell_buzzy\w*", [(1, "blue")]), (r"shell\w*|\w*koopa\w*", [(1, "moss")]),
    (r"piranha\w*", [(.5, "maroon"), (1, "moss")]), (r"swooper\w*", [(1, "coat")]), (r"blargg_eye", [(1, "maroon")]), (r"nipper\w*", [(1, "moss")]), (r"montymole_dirt\w*", [(1, "wood")]), (r"dinotorch_sq", [(1, "moss")]),
    (r"drybones\w*", [(1, "coal")]), (r"magikoopa\w*", [(1, "blue")]), (r"bowserstatue_gold", [(1, "gold")]), (r"bobomb_parachute", [(.55, "maroon"), (1, "iron")]), (r"bulletbill\w*|\w*cannon\w*", [(1, "iron")]), (r"chain", [(1, "iron")]),
    (r"bossdoor|door\w*", None), (r"boomboom\w*", [(.36, "skin"), (.72, "maroon"), (1, "coal")]), (r"(larry|morton|wendy|iggy|roy|lemmy|ludwig)\w*", "ink"), (r"birdo\w*", [(1, "purple")]), (r"mouser\w*", [(1, "coat")]),
    (r"bowser\w*", [(1, "purple")]), (r"\w*house\w*", [(.42, "maroon"), (1, "slate")]), (r"(\w+_)?npc\w*|toad\w*|peach\w*|luigi\w*|yoshi\w*", [(.2, "slate"), (.4, "skin"), (.72, "coat"), (1, "coal")]), (r"house\w*|castle|incastle", [(1, "slate")]), (r"\w*cloud\w*", [(1, "slate")])]]
INKMAT = {WH: "slate", LIT["maroon"]: "maroon", LIT["blue"]: "blue", LIT["purple"]: "purple", COL["yellow"]: "gold", GR: "iron"}

def finished(name, i, n, W, H):
    s = name[4:]
    for rx, f in HAND.items():
        if re.fullmatch(rx, s):
            im = f(s, i, n, W, H)
            if im is not None: return im
    im = guides.guide(name, i, n, W, H)
    if im is None: return None
    if s == "toadhouse":                                   # roof lines that ran past the roof
        p = im.load(); [p.__setitem__((x, y), (0, 0, 0, 0)) for y in range(1, H - 1) for x in range(W) if p[x, y] == GR and not p[x, y - 1][3] and not p[x, y + 1][3]]
    z = next((z for r, z in RULES if r.fullmatch(s)), "ink")
    if WHITEN.fullmatch(s):
        if z == "ink": cols = sorted(((c, k) for c, k in (im.getcolors(4096) or []) if k in INKMAT), reverse=True, key=lambda t: t[0]); z = [(1, INKMAT[cols[0][1]] if cols else "slate")]
        im = recolour(im, {k: WH for k in (LIT["maroon"], LIT["blue"], LIT["purple"], GR)}); im = recolour(im, {COL["yellow"]: WH}) if s.startswith(("ludwig",)) else im
    if z is None: return im
    if z == "ink":
        cols = sorted(((c, k) for c, k in (im.getcolors(4096) or []) if k in INKMAT), reverse=True, key=lambda t: t[0]); z = [(1, INKMAT[cols[0][1]] if cols else "slate")]
    return shade(grey(im), z)

def main():
    rows = list(csv.DictReader(open(os.path.join(ROOT, "reskin", "sprites.tsv")), delimiter="\t"))
    st = {r["sprite"]: r["status"] for r in csv.DictReader(open(os.path.join(ROOT, "reskin", "art_status.tsv")), delimiter="\t")}
    os.makedirs(OUT, exist_ok=True); done = []; missing = []
    for f in os.listdir(OUT): os.remove(os.path.join(OUT, f))
    for r in rows:
        if st[r["sprite"]] not in ("PLACEHOLDER", "STAND-IN", "FINISHED") and not REDRAW.fullmatch(r["sprite"][4:]): continue
        W, H, n = int(r["w"]), int(r["h"]), int(r["frames"]); fr = [finished(r["sprite"], i, n, W, H) for i in range(n)]
        if fr[0] is None:
            if st[r["sprite"]] in ("PLACEHOLDER", "STAND-IN"): missing.append(r["sprite"])
            continue
        for i, f in enumerate(fr): assert f.size == (W, H); f.save(os.path.join(OUT, f"{r['sprite']}_{i}.png"))
        done.append((r["sprite"], fr))
    Wd = 480; x = y = 2; rowh = 0; pos = []
    for nm, fr in done:
        fr = fr[:4]; w = sum(f.width + 2 for f in fr) + 4; hh = min(100, fr[0].height)
        if x + w > Wd and x > 2: x = 2; y += rowh + 4; rowh = 0
        pos.append((x, y, fr)); x += w; rowh = max(rowh, hh)
    sh = Image.new("RGBA", (Wd, y + rowh + 4), (30, 38, 72, 255))
    for x, y, fr in pos:
        for f in fr: sh.alpha_composite(f.crop((0, 0, f.width, min(f.height, 100))), (x, y)); x += f.width + 2
    sh.resize((sh.width * 4, sh.height * 4), Image.NEAREST).save(os.path.join(ROOT, "reskin", "preview", "finish.png"))
    print(len(done), "sprites,", sum(len(f) for _, f in done), "frames; no shape for:", missing)
if __name__ == "__main__": main()
