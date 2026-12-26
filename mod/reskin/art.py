#!/usr/bin/env python3
"""Builds the replacement art for every sprite from the two Kenney CC0 1-bit packs.

    python mod/reskin/art.py "Mario Editor.orig.exe"

For each sprite frame it writes reskin/art/gen/<sprite>_<frame>.png at the sprite's exact size:
  PACK         a pack tile that fits                (RECIPES below)
  STAND-IN     a pack tile of the wrong size/shape   -> on the draw list
  PLACEHOLDER  a yellow labelled box                 -> on the draw list
  GEN          drawn by code (text, panels, fonts, editor thumbnails)
  KEEP         collision masks, copied from the game untouched
A PNG with the same file name in reskin/art/drawn/ always wins (that is where hand-drawn art goes).
Also writes reskin/preview/*.png (contact sheets, 3x) and reskin/DRAWLIST.md.
Scaling is integer nearest-neighbour only; nothing is ever smoothed.
"""
import csv, gzip, io, os, re, struct, sys, zipfile
from PIL import Image, ImageDraw, ImageFont, PcfFontFile
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
from datawin import DataWin, find_form
from unpack import unpack
import inventory

ROOT = os.path.join(HERE, "..", "..")
OUT = os.path.join(ROOT, "reskin")
NN = Image.NEAREST

# palette: black and white first; dark blue / purple / maroon for variants; yellow = highlight
WHITE, BLACK = (255, 255, 255, 255), (0, 0, 0, 255)
COL = dict(maroon=(138, 28, 51, 255), blue=(52, 72, 160, 255), purple=(104, 52, 150, 255),
           green=(46, 125, 79, 255), yellow=(242, 201, 76, 255), white=WHITE)

# ------------------------------------------------------------------ packs
def _sheet(zname, member):
    with zipfile.ZipFile(os.path.join(ROOT, zname)) as z:
        return Image.open(io.BytesIO(z.read(member))).convert("L")
SHEETS = {}
# Pixel Line Platformer is a cheerful pack; here it is muted.  Plants: purple stems, grey-black
# petals.  Creatures: maroon / dull yellow / slate so they still read against a dark level.
CREAM = (252, 223, 205)
MUTE_PLANT = {(182, 213, 60): (96, 62, 126), (136, 171, 20): (66, 42, 94), (217, 164, 130): (112, 100, 108), (218, 164, 130): (112, 100, 108),
              (203, 129, 94): (88, 78, 86), (252, 104, 59): (72, 68, 80), (220, 52, 57): (44, 42, 52), (255, 152, 121): (104, 98, 110),
              (255, 239, 227): (150, 146, 156), (255, 189, 32): (150, 120, 60), (44, 197, 246): (96, 112, 140), (1, 151, 198): (70, 84, 112)}
MUTE_CREATURE = {**MUTE_PLANT, **{(252, 104, 59): (170, 52, 74), (220, 52, 57): (128, 28, 50), (255, 152, 121): (206, 110, 124),
                                    (255, 189, 32): (214, 172, 66), (44, 197, 246): (124, 148, 190), (1, 151, 198): (84, 104, 150),
                                    (255, 239, 227): (236, 232, 240), (67, 74, 95): (30, 30, 40)}}
def _load_sheets():
    SHEETS["A"] = _sheet("1bitplatformerpack_0.zip", "Tilemap/monochrome_tilemap_packed.png")
    SHEETS["B"] = _sheet("1bitpack_kenney_1.1.zip", "Tilesheet/monochrome_packed.png")
    for key, zname, member in (("C", "kenney_pixel-line-platformer.zip", "Tilemap/tilemap_packed.png"),
                               ("D", "1-Bit-Cemetary(Omniclause).zip", "1-Bit-Cemetary(Omniclause)/1-bit-cemetary-ground-tiles(Omniclause).png"),
                               ("E", "1-Bit-Cemetary(Omniclause).zip", "1-Bit-Cemetary(Omniclause)/11bit-cemetary-props(OMNICLAUSE).png"),
                               ("L", "1-Bit-Cemetary(Omniclause).zip", "1-Bit-Cemetary(Omniclause)/lamp-sheet(Omniclause).png")):
        with zipfile.ZipFile(os.path.join(ROOT, zname)) as z: SHEETS[key] = Image.open(io.BytesIO(z.read(member))).convert("RGBA")
def goth(name):
    """a layer of ansimuz's Gothicvania Cemetery pack (public domain): background, graveyard, mountains"""
    if "G" + name not in SHEETS:
        with zipfile.ZipFile(os.path.join(ROOT, "gothicvania-cemetery-files.zip")) as z:
            SHEETS["G" + name] = Image.open(io.BytesIO(z.read(f"gothicvania-cemetery-files/PNG/Environment/{name}.png"))).convert("RGBA")
    return SHEETS["G" + name]
def region(sheet, x, y, w, h, colour=WHITE):
    """a rectangle (in pixels) of one of the two-tone cemetery sheets, cream recoloured"""
    if "A" not in SHEETS: _load_sheets()
    im = SHEETS[sheet].crop((x, y, x + w, y + h)).copy(); p = im.load()
    for yy in range(h):
        for xx in range(w):
            c = p[xx, yy]
            if c[3] == 0: p[xx, yy] = (0, 0, 0, 0)
            elif c[:3] == (255, 204, 128): p[xx, yy] = colour
    return im
def tile(ref, solid=False, plant=False):
    """'A7,0' = 1-Bit Platformer Pack col 7 row 0; 'B25,8' = 1-Bit Pack; 'C5,5' = Pixel Line
    Platformer (muted); 'D1,5' = 1-Bit Cemetery ground.  A/B: white on transparent; black
    pixels enclosed by the shape stay black (so eyes survive on any background)."""
    if "A" not in SHEETS: _load_sheets()
    c, r = map(int, ref[1:].split(","))
    if ref[0] == "C":
        im = SHEETS["C"].crop((c * 16, r * 16, c * 16 + 16, r * 16 + 16)).copy(); p = im.load(); m = MUTE_PLANT if plant else MUTE_CREATURE
        for y in range(16):
            for x in range(16):
                q = p[x, y]
                if q[3] == 0 or q[:3] == CREAM: p[x, y] = (0, 0, 0, 0)
                elif plant: p[x, y] = m.get(q[:3], q[:3]) + (255,)
        if not plant:                                         # creatures become four shades (see gb.py)
            import gb
            im = gb.to_gb(im, gb.GREY, dither=0.0, levels=__import__("numpy").array([0.45, 0.62, 0.74, 0.95]))
        return im
    if ref[0] == "D": return region("D", c * 16, r * 16, 16, 16)
    g = SHEETS[ref[0]].crop((c * 16, r * 16, c * 16 + 16, r * 16 + 16)).point(lambda v: 255 if v > 127 else 0)
    im = Image.new("RGBA", (16, 16), BLACK); im.paste(WHITE, mask=g)
    if not solid:
        big = Image.new("L", (18, 18), 0); big.paste(g, (1, 1))
        ImageDraw.floodfill(big, (0, 0), 128)
        outside = big.crop((1, 1, 17, 17)).point(lambda v: 255 if v == 128 else 0)
        im.paste((0, 0, 0, 0), mask=outside)
    return im

def tint(im, name):
    if not name or name == "white": return im
    out = im.copy(); px = out.load(); c = COL[name]
    for y in range(im.height):
        for x in range(im.width):
            if px[x, y][:3] == (255, 255, 255) and px[x, y][3]: px[x, y] = c
    return out

# ------------------------------------------------------------------ fonts (X11 misc-fixed, public domain)
_FONTS = {}
def font(name):
    if name not in _FONTS:
        cache = os.path.join(OUT, "art", ".fontcache"); os.makedirs(cache, exist_ok=True)
        base = os.path.join(cache, name)
        if not os.path.exists(base + ".pil"):
            with gzip.open(f"/usr/share/fonts/X11/misc/{name}.pcf.gz") as f:
                PcfFontFile.PcfFontFile(io.BytesIO(f.read())).save(base)
        _FONTS[name] = ImageFont.load(base + ".pil")
    return _FONTS[name]

def text(s, fname="5x7", colour=WHITE, cell=None):
    f = font(fname); w = cell * len(s) if cell else int(f.getlength(s)); asc = f.getbbox("Mg")[3]
    im = Image.new("RGBA", (max(w, 1), asc), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.fontmode = "1"
    if cell:
        for i, ch in enumerate(s): d.text((i * cell + (cell - int(f.getlength(ch))) // 2, 0), ch, font=f, fill=colour)
    else: d.text((0, 0), s, font=f, fill=colour)
    return im

def panel(w, h, style=0):
    im = Image.new("RGBA", (w, h), BLACK); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w - 1, h - 1], outline=WHITE)
    if min(w, h) > 12: d.rectangle([2, 2, w - 3, h - 3], outline=WHITE if style != 1 else COL["yellow"])
    if style == 2: d.rectangle([3, 3, w - 4, h - 4], fill=WHITE)
    for x, y in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)): im.putpixel((x, y), (0, 0, 0, 0))
    return im

def placeholder(w, h, label):
    """yellow dashed box with the name inside, as many 4x6 rows as fit"""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 255)); d = ImageDraw.Draw(im); y = COL["yellow"]
    for x in range(w):
        if x % 4 < 2: im.putpixel((x, 0), y); im.putpixel((x, h - 1), y)
    for yy in range(h):
        if yy % 4 < 2: im.putpixel((0, yy), y); im.putpixel((w - 1, yy), y)
    per = max(1, (w - 2) // 4); rows = max(0, (h - 2) // 6)
    words = label.upper().replace("_", " ").split(); lines = []; cur = ""
    for wd in words:
        while len(wd) > per: lines.append(wd[:per]) if not cur else (lines.append(cur), lines.append(wd[:per])); cur = ""; wd = wd[per:]
        if len(cur) + len(wd) + (1 if cur else 0) <= per: cur = (cur + " " + wd).strip()
        else: lines.append(cur); cur = wd
    if cur: lines.append(cur)
    for i, ln in enumerate(lines[:rows]):
        t = text(ln, "4x6", y); im.alpha_composite(t.crop((0, 0, min(t.width, w - 2), min(6, t.height))), (1, 1 + i * 6))
    return im

STAR = ["       #        ", "       #        ", "      ###       ", "      ###       ", "     #####      ",
        "################", " ############## ", "  ############  ", "   ##########   ", "    ########    ",
        "    ########    ", "   ##########   ", "   ####  ####   ", "  ###      ###  ", "  ##        ##  ", " #            # "]
def gen(kind, w, h, i, n):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    if kind == "star":
        for y, row in enumerate(STAR):
            for x, ch in enumerate(row):
                if ch == "#": im.putpixel((x, y), COL["yellow"])
    elif kind == "bullet":
        d.rectangle([5, 3, 15, 12], fill=WHITE); d.ellipse([0, 3, 10, 12], fill=WHITE)
        d.rectangle([12, 3, 13, 12], fill=BLACK); d.point([(4, 6), (5, 6)], fill=BLACK)
    elif kind == "dot": d.ellipse([w // 4, h // 4, w - 1 - w // 4, h - 1 - h // 4], fill=WHITE)
    elif kind == "ring": d.ellipse([0, 0, w - 1, h - 1], outline=WHITE)
    elif kind == "rain": d.line([(w - 1, 0), (0, h - 1)], fill=WHITE)
    elif kind == "bar":                                   # run meter: i of n-1 segments lit
        d.rectangle([0, 0, w - 1, h - 1], outline=WHITE)
        for k in range(i): d.rectangle([2 + k * 8, 2, 7 + k * 8, h - 3], fill=COL["yellow"] if k == n - 2 else WHITE)
    return im

# ------------------------------------------------------------------ recipes
# regex on the sprite name without "spr_"  ->  recipe.  First match wins.
#   t: tile, or list of frames; a frame may be a tuple of tiles stacked top-to-bottom
#   row: tiles side by side (one frame)         tint: palette name        solid: keep the black background
#   scale: integer (default: as large as fits)  rot / flipv / squash      standin: needs real art anyway
T = lambda t, **k: dict(t=t, **k)
POTIONS = ["B40,11", "B41,11", "B42,11", "B32,13", "B33,13", "B34,13", "B32,14", "B33,14", "B34,14"]
RECIPES = [
  # Pixel Line Platformer (muted): the slug is the Snail family's stand-in, the fly a Wingbeetle, its bullet the Slug
  (r"koopa|parakoopa|netkoopa2?|netkoopaturn", T(["C5,5", "C6,5"], standin=1)), (r"koopa_red|parakoopa_red|netkoopa_red", T(["C5,5", "C6,5"], standin=1, tint2="maroon")),
  (r"koopa_hyper|parakoopa_hyper|netkoopa_hyper", T(["C5,5", "C6,5"], standin=1, tint2="purple")),
  (r"parabeetle", T(["C3,5", "C4,5"])), (r"bulletbill(_side)?", T("C4,4", still=1)), (r"beeshroom", T("C1,5")),
  # blocks
  (r"qblock", T(["A7,0", "A7,0", "A7,2", "A7,2"], solid=1)), (r"qblock_empty|viewblock_em|pplatform|block_bump", T("A9,1", solid=1)),
  (r"qblock_triple", dict(row=["A7,0"] * 3, solid=1)), (r"qblock_large", T("A7,0", solid=1)),
  (r"brick|goomba_brick", T("B10,17", solid=1)), (r"bluebrick(_th)?", T("B10,17", solid=1, tint="blue")),
  (r"redbrick(_th)?", T("B10,17", solid=1, tint="maroon")), (r"greenbrick(_th)?", T("B10,17", solid=1, tint="purple")),
  (r"bombbrick(_th)?", T("B10,17", solid=1, tint="yellow")), (r"flipblock", T("A11,2", solid=1)),
  (r"noteblock", T("A8,0", solid=1)), (r"noteblock_yellow", T("A8,0", solid=1, tint="yellow")),
  (r"noteblock_warp", T("A8,0", solid=1, tint="blue")), (r"messageblock", T("A17,3")),
  (r"block_pow|pow", T("A10,0", solid=1, tint="blue")), (r"viewblock", T("A8,2", solid=1)),
  (r"onoffblock", T(["A10,1", "A10,3"], solid=1)), (r"onoffplatform|poutline", T("A10,4")),
  (r"shard_rock|digsand|quicksand2?", T("A11,3", solid=1)), (r"beanstalk|vine", T("A19,1")), (r"mblock", T("A11,1", solid=1)),
  (r"door_boards", T("A10,0", solid=1, standin=1)),
  # enemies
  (r"goomba", T(["A0,16", "A1,16"])), (r"goomba_sq", T("A4,16")), (r"paragoomba2?|bubblegoomba", T(["A0,16", "A1,16"], scale=1, standin=1)),
  (r"roundgoomba", T(["A0,18", "A1,18"])), (r"roundgoomba_hold", T(["A0,18", "A1,18"], flipv=1)),
  (r"roundgoomba_parachute", T(["A0,18", "A1,18"], scale=1, standin=1)), (r"kuribohead", T("A0,16", crop=1)),
  (r"shell(_down)?|smb2shell|\w+_shell|inshell", T("A5,18")), (r"shell_red(_down)?", T("A5,18", tint="maroon")),
  (r"shell_hyper(_down)?", T("A5,18", tint="purple")), (r"shell_buzzy(_down)?", T("A5,18", tint="blue")),
  (r"rex", T(["A0,15", "A1,15"])), (r"rex2", T(["A0,15", "A1,15"])), (r"rex_sq", T("A0,15", squash=1)),
  (r"spike", T(["A0,14", "A1,14"])), (r"spike_throw", T(["A4,14", "A5,14", "A0,14"])), (r"spikeball", T("A5,17")),
  (r"hoopster", T(["A0,17", "A1,17"], tint="purple")), (r"redhoopster", T(["A0,17", "A1,17"], tint="maroon")),
  (r"ninji", T(["A0,13", "A4,13"])), (r"ninji_red", T(["A0,13", "A4,13"], tint="maroon")),
  (r"buzzybeetle", T(["A2,17", "A3,17"], tint="blue")), (r"spiney", T("A3,19")), (r"spiney_dead", T("A5,17")),
  (r"busterbeetle(_throw)?", T(["A2,17", "A3,17"], tint="purple")), (r"spiketop(_turn)?", T("A3,19", tint="blue")),
  (r"nokobon", T(["A4,17", "A3,17"])), (r"nokobon_bomb|cannonbomb2?|grassbomb|bombshroom", T("B45,9")),
  (r"piranhaplant|walkpiranha2?", T([("B25,8", "A19,1")])), (r"piranhaplant_red", T([("B25,8", "A19,1")], tint="maroon")),
  (r"firepiranha", T([("B25,8", "A19,1")], tint="purple")), (r"firepiranha_red", T([("B25,8", "A19,1")], tint="yellow")),
  (r"piranhaplant_side", T([("B25,8", "A19,1")], rot=90)), (r"piranhaplant_side_red", T([("B25,8", "A19,1")], rot=90, tint="maroon")),
  (r"firepiranha_side", T([("B25,8", "A19,1")], rot=90, tint="purple")), (r"firepiranga_side_red", T([("B25,8", "A19,1")], rot=90, tint="yellow")),
  (r"piranhaplant_short|jumppiranha", T("B25,8")), (r"jumppiranha_red", T("B25,8", tint="maroon")),
  (r"swooper(_fly)?", T(["B26,8", "B31,5"])), (r"parabeetle", T(["B26,8", "B31,5"], tint="blue", standin=1)),
  (r"blargg", T("B29,8", tint="maroon")), (r"blargg_eye", T("A6,16")), (r"urchin", T("A5,17", tint="purple")),
  (r"cheepcheep|porchupuffer", T("B33,16")), (r"greencheep", T("B33,16", tint="purple")), (r"spikedcheep|ripvanfish(_sleep)?", T("B33,16", tint="blue")),
  (r"fishbone", T("B33,12")), (r"blooper", T(["A0,19", "A1,19"])), (r"jelectro", T(["A0,19", "A1,19"], tint="yellow")),
  (r"nipper(_jump)?", T("A4,19")), (r"montymole(_jump)?|rockywrench", T("B31,8")), (r"montymole_dirt2?", T("A16,0")),
  (r"lakitu(_throw)?", T([("B24,6", "A13,0")])), (r"lakitu_ball", T("A5,17")), (r"lakitu_egg|birdo_egg|hatch", T("B34,17")),
  (r"hatch_r", T("B34,17", tint="maroon")), (r"hatch_y", T("B34,17", tint="yellow")), (r"hatch_b", T("B34,17", tint="blue")),
  (r"dinotorch(_blow)?", T("B28,8")), (r"dinotorch_sq", T("B28,8", squash=1)),
  (r"dinoflame(_start)?|sumoflame", T([("B28,11",) * 3], tint="yellow")), (r"dinoflame_(st)?left", T([("B28,11",) * 3], tint="yellow", rot=90)),
  (r"firesnake(_part)?|podoboo(_bounce)?|panserfire|bowserstatue_fire|reznor_fire|yoshifire|fireball|firechomp_fire", T("B28,11", tint="yellow")),
  (r"pyreball", T("B28,11", tint="maroon")), (r"bowserfire", T("B28,11", tint="yellow", rot=90)),
  (r"angrysun", T("B20,5", tint="yellow")), (r"3upmoon", T("B20,5", tint="yellow")),
  (r"pokey", T("B34,12")), (r"pokey_green", T("B34,12", tint="purple")), (r"skullraft|endboss|bonybeetle(_hide)?", T("B34,12")),
  (r"boo|stretchboo", T(["B43,12", "B45,12"])), (r"bigboo", T(["B43,12", "B45,12"])), (r"blockboo", T(["B43,12", "A9,0", "A9,0"])),
  (r"eerie", T("B27,8")), (r"flurry", T("B27,8", tint="blue")),
  (r"drybones", T([("B34,12", "B32,12")], standin=1)), (r"drybones_crumble|bonybeetle_crumble", T("B0,15")),
  (r"thwomp|thwimp", T("B36,14")), (r"spark|magic|superflower", T(["B27,12", "B28,12", "B29,12"])), (r"giantspark", T(["B27,12", "B28,12", "B29,12"])),
  (r"phanto", T("B32,0")), (r"rotodisc", T("B40,2", tint="yellow")), (r"grinder", T("A9,18")), (r"ballnchain|largeball", T("A5,17")),
  (r"magikoopa|iggy(_attack|_jump)?", T("B26,9", standin=1)), (r"bowserstatue", T("B25,8", solid=1)), (r"bowserstatue_gold", T("B25,8", solid=1, tint="yellow")),
  (r"bobomb(_hold)?", T(["A9,17", "A10,17"])), (r"bobomb_parachute", T(["A9,17", "A10,17"], scale=1, standin=1)),
  (r"bulletbill(_side)?", dict(gen="bullet")), (r"bulletbill_diagonal", dict(gen="bullet", standin=1)), (r"banzaibill", dict(gen="bullet", scale=4)),
  (r"diacannon|sidecannon|quadcannon", T("B13,5", standin=1)), (r"cannonball", T("B14,5")),
  (r"shyguy|shyguybig", T("B24,6")), (r"shyguy_b|shyguybig_b", T("B24,6", tint="blue")), (r"bombguy", T("B24,6", tint="purple")),
  (r"snifit", T("B31,9")), (r"snifit_b", T("B31,9", tint="blue")), (r"snifit_g", T("B31,9", tint="purple")),
  (r"tweeter", T("B26,7")), (r"panser_red", T("B5,14", tint="maroon")), (r"panser_green", T("B5,14", tint="purple")),
  (r"panser_blue", T("B5,14", tint="blue")), (r"porcupo", T("A3,19", tint="purple")),
  (r"boomboom(_hurt|_misc)?|chargingchuck(_jump|_hurt|_paused)?", T("B30,8", standin=1)), (r"sumobro(_stomp)?|roy(_attack|_jump)?", T("B24,8", standin=1)),
  (r"larry(_attack|_jump)?", T("B24,6", tint="maroon", standin=1)), (r"morton(_attack|_jump)?", T("B28,6", standin=1)),
  (r"wendy(_attack|_jump)?", T("B25,6", standin=1)), (r"lemmy(_attack)?", T("B26,6", standin=1)), (r"ludwig(_attack)?", T("B31,9", tint="purple", standin=1)),
  (r"birdo(_shoot|_hurt)?", T("B25,7", standin=1)), (r"mouser(_hurt)?", T("B31,8", standin=1)),
  (r"reznor|chainchomp", T("B29,8")), (r"firechomp(_flash)?", T("B29,8", tint="yellow")), (r"chain|movingrope", T("A3,1")),
  (r"bowser", T("B25,8", standin=1)), (r"axe", T("B41,7")), (r"bridge|donut|reznor_platform", T("A3,8")), (r"donut_red", T("A3,8", tint="maroon")),
  (r"hammer", T("B37,7", spin=1)), (r"boomerang(_b)?", T("B25,11", spin=1)),
  # tiles, mounts, power-ups
  (r"watertop(_b)?", T(["A3,5", "A4,5", "A5,5", "A6,5"], tint="blue")), (r"muncher", T(["A2,6", "A3,9"])), (r"muncher_b|icemuncher", T(["A2,6", "A3,9"], tint="blue")),
  (r"lava", T(["A3,4", "A4,4", "A5,4"], tint="maroon", solid=1)), (r"toadhouse", T("B4,20", standin=1)), (r"incastle", T("B0,19", standin=1)),
  (r"yoshi_(walk|jump|hold|lick)", T("B31,7", standin=1)), (r"yoshi_\w+_r", T("B31,7", tint="maroon", standin=1)),
  (r"yoshi_\w+_y", T("B31,7", tint="yellow", standin=1)), (r"yoshi_\w+_b", T("B31,7", tint="blue", standin=1)),
  (r"wing", T("B29,11")), (r"kuriboshoe", T("B39,1")), (r"baburushoe", T("B39,1", tint="blue")), (r"dossunshoe", T("B39,1", tint="purple")), (r"jugemushoe", T("B39,1", tint="yellow")),
  (r"mushroom|pullmush", T(POTIONS[0])), (r"beeshroom", T(POTIONS[1], tint="yellow")), (r"propellershroom", T(POTIONS[2])),
  (r"walljumpshroom", T(POTIONS[4])), (r"rockshroom", T(POTIONS[5])), (r"poison", T(POTIONS[8], tint="purple")),
  (r"fireflower", T("B27,11", tint="yellow")), (r"iceflower|iceball", T("B29,12", tint="blue")), (r"boomerangflower", T("B25,11", tint="yellow")),
  (r"cloudflower", T("A13,0")), (r"pyreflower", T("B28,11", tint="maroon")), (r"hammersuit", T("B37,7")), (r"tanookisuit|statue", T("B41,20")),
  (r"frogsuit", T("B25,8", tint="blue")), (r"ninjasuit", T("B47,2")), (r"blueshell", T("A5,18", tint="blue")), (r"penguinsuit", T("B38,1", tint="blue")),
  (r"swoopersuit", T("B26,8")), (r"karatesuit", T("B41,1")), (r"supercrown", T("B44,2", tint="yellow")), (r"leaf", T("B31,5")),
  (r"carrot", T("B43,6", tint="yellow")), (r"acorn", T("A2,1")), (r"1up", T("A1,2", tint="maroon")), (r"star|spinstar", dict(gen="star")),
  # platforms / gizmos
  (r"platform", dict(row=["A4,7", "A5,7", "A6,7"])), (r"platformtimed", dict(row=["A4,3", "A6,3"])), (r"cloud", dict(row=["A4,3", "A5,3", "A6,3"])),
  (r"blocktrain", dict(row=["A9,0"] * 8, solid=1)), (r"conveyor(_left|_right)?", T("A3,6", solid=1, standin=1)),
  (r"coin", T(["A2,0", "A2,5"], tint="yellow")), (r"pcoin|icecoin", T(["A2,0", "A2,5"], tint="blue")), (r"bubblecoin", T(["A2,0", "A2,5"], tint="yellow", scale=1, standin=1)),
  (r"spring", T(["A5,8", "A4,8", "A5,8", "A5,8"])), (r"spring_hidden", T(["A5,8", "A4,8"], tint="blue")), (r"spring_timed", T(["A5,8", "A4,8"], tint="purple")),
  (r"spring_super", T(["A5,8", "A4,8"], tint="yellow")), (r"pswitch", T("A7,1", solid=1, tint="blue")), (r"pswitch_press", T("A7,1", solid=1, tint="blue", squash=1)),
  (r"eswitch", T("A7,3", tint="yellow")), (r"eswitch_red", T("A7,3", tint="maroon")), (r"fallingspike", T("A6,8")), (r"grass", T("A18,0", crop=1)),
  (r"veggie|veggiebig", T("B34,20")), (r"frozenenemy\w*", T("A9,0", solid=1, tint="blue")),
  # npc / doors / hud
  (r"npc", T(["B25,0", "B30,8", "B26,1", "B25,6", "B26,3", "B27,3", "B25,6", "B25,8", "B24,6", "B24,6", "B24,6", "B24,6",
              "B26,6", "B26,6", "B26,6", "B26,6", "B26,9", "B25,8", "B37,13"], scale=2, still=1, standin=1,
           tints=[0, 0, 0, 0, 0, 0, "purple", "maroon", "maroon", "blue", "yellow", 0, "maroon", "purple", "blue", "yellow", 0, 0, 0])),
  (r"key", T("A16,4", tint="yellow")), (r"door(_hidden)?", T(["A16,2", "A16,2", "A18,2", "A19,2", "A19,2", "A19,2"], still=1, standin=1)),
  (r"door_inside", T("A19,2", standin=1)), (r"door_lock", T("A17,4", tint="yellow", crop=1)), (r"bossdoor", T("A17,2", standin=1)),
  (r"healthcircle", T(["B40,10", "B41,10", "B42,10", "B39,10"], tint="maroon", still=1, standin=1)), (r"healthcircle_lock", T("B0,10", standin=1)),
  (r"healthcircle_daredevil", T("B34,12", standin=1)),
  (r"dialogue_portrait", T(sum([[f"B{24 + k % 8},10"] * 2 for k in range(20)], []), still=1, standin=1)),
  # effects / markers / ui
  (r"smoke|statuesmoke|castlesmoke|shellbump|spinthump|explosion", T(["B28,12", "B27,12", "B30,12", "B31,12"], still=1)),
  (r"splash|lavasplash", T(["B31,12", "B30,12", "B29,12"], still=1, standin=1)), (r"sparkles", T("B36,11", standin=1)),
  (r"checkpoint", T([("B17,7", "B17,8", "B17,9")])), (r"flag|flag_mario", T("B17,7", tint="maroon")), (r"flag_bowser", T("B17,7", tint="purple")),
  (r"flagpole", T([("B16,8",) * 10])), (r"cursor", T("B38,10", crop=1)), (r"check_x", T(["B41,13", "B42,13"], still=1)),
  (r"up", T("A14,4")), (r"down", T("A15,4")), (r"left", T("A12,4")), (r"right", T("A13,4")), (r"endmarker", T("B39,18")), (r"speedmarker", T("B40,19")),
  (r"bubble|bubble2", dict(gen="ring")), (r"rain", dict(gen="rain")), (r"snow|snifitball|superball|lotusball|lavalotusball|microgoomba|eggbits|shard\w*|skidsmoke", dict(gen="dot")),
  (r"pmeter", dict(gen="bar")),
  (r"(\d+)pts", dict(text=r"\1", font="4x6")), (r"(\d)uppts", dict(text=r"\1UP", font="4x6")),
  (r"mariostart", dict(text="REAPER START!", font="5x7", cell=8, tint="yellow")), (r"gameover", dict(text="GAME OVER", font="5x7", cell=8, tint="maroon")),
  (r"mariohud", dict(text="RPR", font="5x7", cell=8)), (r"coinhud", dict(text="$x", font="5x7", tint="yellow")),
  (r"pause|messagebox|dialogue_box|editor_messagebox|editor_tilemenu|editor_top|editor_option|box_level_\w+", dict(panel=0)),
  (r"editor_window(_top)?", dict(panel=0)), (r"button(_m|_l)?", dict(panel="frame")),
]
HERO_BODY = "B25,0"
HERO_HAT = dict(big="B46,2", fire="B28,11", hammer="B33,0", leaf="B31,5", tanooki="B41,20", frog="B25,8", bomb="B45,9",
                ice="B29,12", super="B28,12", carrot="B43,6", ninja="B47,2", bee="B41,11", shell="A5,18", penguin="B38,1",
                propeller="A9,18", boomerang="B25,11", walljump="B33,13", squirrel="A2,1", cloud="A13,0", rock="A11,3",
                pyre="B27,11", swooper="B26,8", karate="B41,1", crown="B44,2")

# ------------------------------------------------------------------ hero from a character pack
# HERO=agent_coat | agent | renegade picks one of the 16x32 character packs in char/ (default: the
# stick-figure stand-in).  POSES maps the game's poses to the pack's strips: (file key, frame list).
HERO_PACKS = {
    "agent": ("SMS Adventure Character 'Agent' Free Files.zip", "SMS Adventure Character 'Agent' Free Files/SMS_Adv_%s.png", dict(
        walk=("Walk_strip4", [0, 1, 2, 3]), run=("Run_strip4", [0, 1, 2, 3]), jump=("Jump_2_strip4", [1]), runjump=("Jump_1_strip6", [2]),
        skid=("Walk_strip4", [0]), climb=("Climb_South_strip4", [0, 2]), swim=("Jump_1_strip6", [2, 3, 4, 3]), hold=("Walk_Gun__strip4", [0, 1, 2, 3]),
        carry=("Walk_Gun__strip4", [0, 1, 2, 3]), duck=("Collect_strip3", [1]), goal=("Jump_Reach", [0]), warp=("Idle_strip4", [0, 1, 2, 3]),
        slide=("Knockback", [0]), kick=("Kick_1", [0]), ride=("Idle_Gun_1_strip4", [0]), shoot=("Shoot_Gun_1_strip3", [0, 1]),
        pull=("Collect_strip3", [0, 1, 2, 1]), dead=("Hurt", [0]), idle=("Idle_strip4", [0]))),
    "renegade": ("NES BRAWLER Character Renegade FREE FILES.zip", "NES BRAWLER Character Renegade FREE FILES/NES_Renegade_%s.png", dict(
        walk=("Walk_1_strip4", [0, 1, 2, 3]), run=("Walk_3_strip4", [0, 1, 2, 3]), jump=("Jump_Kick_strip4", [0]), runjump=("Jump_Kick_strip4", [1]),
        skid=("Strafe_1_strip4", [0]), climb=("Climb_strip4", [0, 2]), swim=("Jump_Kick_strip4", [1, 2]), hold=("Carry_Walk_strip4", [0, 1, 2, 3]),
        carry=("Carry_Run_strip4", [0, 1, 2, 3]), duck=("Pick_Up_1", [0]), goal=("Idle_2_strip4", [0]), warp=("Idle_1_strip4", [0, 1, 2, 3]),
        slide=("Get_Up", [0]), kick=("Kick_1", [0]), ride=("Idle_1_strip4", [0]), shoot=("Punch_1", [0, 0]),
        pull=("Pick_Up_2", [0]), dead=("Hurt", [0]), idle=("Idle_1_strip4", [0]))),
}
POSE_FALLBACK = dict(swim2="swim", swim3="swim", shoot2="shoot", ducking="duck", spin="jump", fly="runjump", float="jump", fall="jump",
                     flap="runjump", wallclimb="climb", melee="kick", roll="duck")
_HERO = {}
def hero_strip(kind, key):
    zname, pattern, _ = HERO_PACKS[kind]
    if (kind, key) not in _HERO:
        with zipfile.ZipFile(os.path.join(ROOT, "char", zname)) as z: im = Image.open(io.BytesIO(z.read(pattern % key))).convert("RGBA")
        n = int(key.split("strip")[1]) if "strip" in key else 1
        _HERO[(kind, key)] = [im.crop((i * im.width // n, 0, (i + 1) * im.width // n, im.height)) for i in range(n)]
    return _HERO[(kind, key)]
def coat(fr, body=(138, 28, 51), light=(196, 70, 96)):
    """the Agent's black suit becomes a coat in the player colour: black stays only as the
    outline (and the hair, the top rows of the figure), so he no longer melts into a dark level"""
    b = fr.getbbox()
    if not b: return fr
    o = fr.copy(); p = fr.load(); q = o.load(); W_, H_ = fr.size
    for y in range(H_):
        for x in range(W_):
            c = p[x, y]
            if c[3] == 0 or y < b[1] + 7: continue
            edge = any(not (0 <= x + dx < W_ and 0 <= y + dy < H_) or p[x + dx, y + dy][3] == 0 for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            if c[:3] == (0, 0, 0) and not edge: q[x, y] = body + (255,)
            elif c[:3] == (0, 0, 85): q[x, y] = light + (255,)
    return o
def hero_pack(kind, pose, i, W, H):
    base = kind.split("_")[0]; poses = HERO_PACKS[base][2]
    pose = pose if pose in poses else POSE_FALLBACK.get(pose, "idle")
    key, order = poses[pose]; fr = hero_strip(base, key)[order[i % len(order)]]
    if kind.endswith("_coat"): fr = coat(fr)
    if pose in ("skid",): fr = fr.transpose(Image.FLIP_LEFT_RIGHT)
    b = fr.getbbox() or (0, 0, fr.width, fr.height)
    fr = fr.crop((b[0], 0, b[2], b[3]))                       # keep the head room, drop side and foot padding
    if fr.width > W: x0 = (fr.width - W) // 2; fr = fr.crop((x0, 0, x0 + W, fr.height))
    if fr.height > H: fr = fr.crop((0, fr.height - H, fr.width, fr.height))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0)); out.alpha_composite(fr, ((W - fr.width) // 2, H - fr.height)); return out

# with the ghast as hero the basic walking enemies are shrunk ordinary people: sprite -> (who, frames, flattened?)
NORMAL_SPRITES = {"goomba": ("agent", [0, 2], 0), "goomba_sq": ("agent", [0], 1), "paragoomba": ("agent", [0, 2], 0), "paragoomba2": ("agent", [0, 1, 2, 3], 0),
                  "bubblegoomba": ("agent", [0, 2], 0), "roundgoomba": ("renegade", [0, 2], 0), "roundgoomba_hold": ("renegade", [0, 2], 0),
                  "roundgoomba_parachute": ("renegade", [0, 1, 2, 3], 0), "microgoomba": ("elf", [0], 0), "rex2": ("elf", [0, 2], 0), "rex_sq": ("elf", [0], 1)}
def _squash(f):
    s2 = f.resize((f.width, f.height // 2), NN); o = Image.new("RGBA", f.size, (0, 0, 0, 0)); o.alpha_composite(s2, (0, f.height - s2.height)); return o
def _fit(f, W, H):
    o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); f = f.crop((max(0, (f.width - W) // 2), max(0, f.height - H), min(f.width, max(0, (f.width - W) // 2) + W), f.height))
    o.alpha_composite(f, ((W - f.width) // 2, H - f.height)); return o

def bbox_rows(im):
    b = im.getbbox(); return b if b else (0, 0, im.width, im.height)

def hero(form, pose, i, W, H):
    """placeholder hero: a 16px pack figure with the form's emblem worn as a (maroon) hat"""
    body = tile(HERO_BODY); hat = tint(tile(HERO_HAT.get(form, "B46,2")), "maroon")
    hb = bbox_rows(hat); hat = hat.crop((0, hb[1], 16, hb[3])); hh = min(hat.height, 12)
    hat = hat.crop((0, hat.height - hh, 16, hat.height))
    fig = Image.new("RGBA", (16, 16 + hh - 2), (0, 0, 0, 0))
    fig.alpha_composite(body, (0, hh - 2)); fig.alpha_composite(hat, (0, 0))
    if pose in ("duck", "ducking", "slide"):               # crouched: hat pulled down over a 16px figure
        fig = body.copy(); fig.alpha_composite(hat.crop((0, max(0, hh - 7), 16, hh)), (0, 0))
    if pose.startswith("swim") or pose in ("fly", "float", "roll"): fig = fig.rotate(-90, expand=True)
    if pose in ("skid", "kick"): fig = fig.transpose(Image.FLIP_LEFT_RIGHT)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    bob = 1 if (i % 2 and pose not in ("duck", "ducking")) else 0
    f = fig.crop((0, 0, min(fig.width, W), min(fig.height, H)))
    out.alpha_composite(f, ((W - f.width) // 2, max(0, H - f.height - bob)))
    return out

def build_frame(spec, name, i, n, W, H, m):
    """returns (image, status)"""
    status = "STAND-IN" if spec.get("standin") else "PACK"
    if "panel" in spec:
        if spec["panel"] == "frame": return panel(W, H, i), "GEN"
        return panel(W, H), "GEN"
    if "text" in spec:
        s = m.expand(spec["text"]); t = text(s, spec.get("font", "5x7"), COL[spec.get("tint", "white")], spec.get("cell"))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0)); t = t.crop((0, 0, min(t.width, W), min(t.height, H)))
        out.alpha_composite(t, ((W - t.width) // 2, (H - t.height) // 2)); return out, "GEN"
    if "gen" in spec:
        g = spec["gen"]; base = gen(g, 16 if g in ("star", "bullet") else W, 16 if g in ("star", "bullet") else H, i, n)
        if g == "bar": return base, "GEN"
        fr = base; status = "STAND-IN" if spec.get("standin") else "GEN"
    elif "row" in spec:
        fr = Image.new("RGBA", (16 * len(spec["row"]), 16), (0, 0, 0, 0))
        for k, t in enumerate(spec["row"]): fr.alpha_composite(tile(t, spec.get("solid")), (16 * k, 0))
    else:
        frames = spec["t"] if isinstance(spec["t"], list) else [spec["t"]]
        f = frames[i % len(frames)]
        if isinstance(f, tuple):
            fr = Image.new("RGBA", (16, 16 * len(f)), (0, 0, 0, 0))
            for k, t in enumerate(f): fr.alpha_composite(tile(t, spec.get("solid")), (0, 16 * k))
        else: fr = tile(f, spec.get("solid"))
    tn = spec.get("tints", [spec.get("tint")] * (i + 1)); fr = tint(fr, tn[i % len(tn)] or None)
    if spec.get("tint2"):
        fr = fr.copy(); q = fr.load(); c2 = COL[spec["tint2"]]
        for yy in range(fr.height):
            for xx in range(fr.width):
                if q[xx, yy][:3] in ((172, 172, 188), (88, 88, 104)): q[xx, yy] = c2 if q[xx, yy][:3] == (172, 172, 188) else tuple(int(v * .6) for v in c2[:3]) + (255,)
    if spec.get("rot"): fr = fr.rotate(spec["rot"], expand=True)
    if spec.get("spin"): fr = fr.rotate(-90 * (i % 4))
    if spec.get("flipv"): fr = fr.transpose(Image.FLIP_TOP_BOTTOM)
    if spec.get("squash"): fr = fr.resize((fr.width, fr.height // 2), NN)
    if spec.get("crop"):                                   # small sprite: cut the middle out of the tile
        b = bbox_rows(fr); cx, cy = (b[0] + b[2]) // 2, (b[1] + b[3]) // 2
        x0 = max(0, min(fr.width - W, cx - W // 2)); y0 = max(0, min(fr.height - H, cy - H // 2))
        fr = fr.crop((x0, y0, x0 + min(W, fr.width), y0 + min(H, fr.height)))
    s = spec.get("scale") or max(1, min(W // fr.width, H // fr.height))
    if s > 1: fr = fr.resize((fr.width * s, fr.height * s), NN)
    if fr.width > W: x0 = (fr.width - W) // 2; fr = fr.crop((x0, 0, x0 + W, fr.height))
    if fr.height > H: fr = fr.crop((0, fr.height - H, fr.width, fr.height))
    single = not isinstance(spec.get("t"), list) or len(spec["t"]) == 1
    bob = 1 if (n > 1 and single and i % 2 and not spec.get("solid") and not spec.get("still") and not spec.get("spin") and fr.height < H) else 0
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.alpha_composite(fr, ((W - fr.width) // 2, H - fr.height - bob))
    b = bbox_rows(fr)
    if status == "PACK" and ((b[3] - b[1]) < 0.55 * H or (b[2] - b[0]) < 0.4 * W) and not spec.get("crop") and "gen" not in spec:
        status = "STAND-IN"                                # much smaller than the sprite it replaces
    return out, status

# what each to-draw family should be (regex on the original sprite name without spr_)
DESCR = [
  (r"mario_.*", "The hero, Vance: a detective in trench coat and fedora, about 14px wide and 27px tall, feet on the bottom row. One body, plus a different hat/coat/prop per form"),
  (r"koopa.*|parakoopa.*|netkoopa.*", "Snail: upright two-legged snail creature with a spiral shell on its back; wings on the 'para' ones; the net ones cling to a fence"),
  (r"wiggler.*", "Crawler: segmented centipede, head with feelers; the 'mad' one bares teeth"),
  (r"paragoomba.*|bubblegoomba|roundgoomba_parachute|bobomb_parachute", "The same small creature with wings / inside a bubble / under a parachute"),
  (r"qblock_spiked|qblock_winged", "Mystery block with spikes all round / with a pair of wings"),
  (r"\w+block", "Grey block with a small icon of what it holds (sigil, hammer, sickle, moth, star, bomb, shell, switch, boot, veil)"),
  (r"torpedo.*", "Torpedo with a face, its launcher box and the hand that drops it"), (r"lavalotus.*|vulcanolotus", "Bloom: a squat flower that spits embers"),
  (r"mechakoopa.*", "Clocksnail: wind-up clockwork snail with a key in its back"), (r"engine.*|vengine.*", "Furnace jet: burner nozzle with a long flame"),
  (r"giantspike", "A single huge spike, 48 wide and 400 tall"), (r"wrench", "Thrown spanner, 8x8, spinning"),
  (r"hammerbro.*|firebro.*|boomerangbro.*|sledgebro.*|flyingbro.*", "Goon: heavy-set thug in a flat cap, 16x32; throws a hammer / flame / sickle; the sledge one is broader; one rides a winged platform"),
  (r"lightning", "Small lightning bolt"), (r"wfall.*", "Waterfall: top edge and falling water, animated"), (r"lava_\w+", "Lava surface on gentle and steep slopes"),
  (r"tongue", "Steed's beam: tip (frame 0) and repeating segment (frame 1)"), (r"platformspin", "Three small platforms on spokes around a hub (56x56, rotating)"),
  (r"arrowplatform", "Platform with an arrow on it: up, right, down, left, and blank"), (r"movingpipe", "Short pipe mouth that slides"),
  (r"bouncer", "Wide trampoline / drum, 8 frames of bounce"), (r"movingsaw", "Circular saw on a tall pole"), (r"propellerblock", "Block with a propeller on top"),
  (r"walltriangle.*", "Solid triangle for running up walls: 4 orientations"), (r"flippers.*", "Pinball flipper pair, 4 orientations"),
  (r"powsquish", "Flattened 'BAM' block"), (r"door_bosslock", "Skull-shaped lock, 10x10"), (r"hammer2|minibomb|shuriken", "Small thrown hammer / bomb / throwing star"),
  (r"warptop|warpsides", "Editor marker for a warp entrance (top and side)"), (r"reznor_wheel", "Big spoked wheel, 88x89"),
  (r"magiccircles|magicring|magicball", "Spell effects: rings and a glowing ball"), (r"editor_\w+_icons", "(thumbnails; made automatically from the finished sprites)"),
  (r"challenge_arrow", "Small menu arrow, 9x14"), (r"numbers(gold)?|spritefont|messagefont", "(font; generated from a public-domain bitmap font)"),
]
STANDIN_NOTE = [
  (r"npc", "19 townsfolk, each about 16x28 in a 40x40 frame: Basil, Bruno, Slim, Hazel, Mavis, Cordelia, the Widow, Hydra, 4 monks, 4 novices, the Archivist, Dagon, and a blank"),
  (r"dialogue_portrait", "20 talking heads, 32x32, two frames each (mouth closed / open), same cast as the townsfolk plus Vance"),
  (r"yoshi.*", "Steed: a gaunt black horse for the ghast to ride, 32x32; walk, jump, carry, lunge (40 wide)"),
  (r"bowser", "Dagon: the final boss, a tentacled sea god, 32x48, 6 frames"), (r"toadhouse", "Safe house: a small building with a door, 96x112, three styles"),
  (r"incastle", "End-of-level gatehouse, 96x80"), (r"door.*|bossdoor", "Door, 16x32: closed, opening (6 frames), open; boss door is 16x64"),
  (r"healthcircle.*", "Health dial, 37x37, showing 0 to 3; plus a locked and a skull version"),
  (r"larry.*|morton.*|wendy.*|iggy.*|roy.*|lemmy.*|ludwig.*", "Cult leader, 32x32 (the big three 48x32): idle, casting (8 frames), tucked into a shell, jumping"),
  (r"boomboom.*", "Brawler: big bare-knuckle boss, 32x32"), (r"birdo.*", "Harpy: bird-woman who spits eggs, 18x36"), (r"mouser.*", "Ratkin: rat boss who throws bombs, 24x32"),
  (r"magikoopa", "Warlock: robed caster with a wand, 24x32"), (r"sumobro.*", "Big Goon: huge stomping thug, 25x32"), (r"chargingchuck.*", "Charging Brute: shoulder-charging bruiser, 26x32"),
  (r"drybones", "Skeleton that walks upright, 16x32"), (r"conveyor.*", "Conveyor belt with visible movement, 4 frames each direction"),
  (r"splash|lavasplash|sparkles", "Water splash / lava splash / twinkle"), (r"bulletbill_diagonal", "Slug (bullet) pointing diagonally"),
]

def describe(name, table):
    for rx, d in table:
        if re.fullmatch(rx, name[4:]): return d
    return ""

MASK_INKS = ((0, 0, 0), (255, 255, 255), (150, 150, 160), (128, 24, 40), (40, 60, 140), (96, 60, 140))
def _flat_mask(im):
    """a collision mask is only a shape: the same outline, filled with one flat colour of ours (the nearest to what
    it was, so the editor's markers keep their meaning); no pixel of the original's hatching or shading is kept"""
    px = [p for p in im.getdata() if p[3] > 0]
    if not px: return Image.new("RGBA", im.size, (0, 0, 0, 0))
    mean = [sum(p[k] for p in px) / len(px) for k in range(3)]
    ink = min(MASK_INKS, key=lambda c: sum((c[k] - mean[k]) ** 2 for k in range(3)))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.putdata([ink + (255,) if p[3] > 0 else (0, 0, 0, 0) for p in im.getdata()])
    return out

def main():
    exe = sys.argv[1]
    img = unpack(exe); p = find_form(img)
    dw = DataWin(bytes(img[p:p + 8 + struct.unpack_from("<I", img, p + 4)[0]]), p)
    texs = [Image.open(io.BytesIO(dw.texture_png(i))).convert("RGBA") for i in range(len(dw.textures))]
    def orig(f):
        x, y, w, h = f["src"]; im = Image.new("RGBA", f["bound"], (0, 0, 0, 0))
        im.paste(texs[f["tex"]].crop((x, y, x + w, y + h)), f["tgt"][:2]); return im
    gdir = os.path.join(OUT, "art", "gen"); ddir = os.path.join(OUT, "art", "drawn"); pdir = os.path.join(OUT, "preview")
    for d in (gdir, ddir, pdir): os.makedirs(d, exist_ok=True)
    for f in os.listdir(gdir): os.remove(os.path.join(gdir, f))
    cats = {r["sprite"]: r for r in csv.DictReader(open(os.path.join(OUT, "sprites.tsv")), delimiter="\t")}
    rules = [(re.compile(rx), spec) for rx, spec in RECIPES]
    result = {}                                           # name -> (frames, status)
    icons = []
    for s in dw.sprites:
        name, (W, H), n = s["name"], s["size"], len(s["frames"]); cat = cats[name]["category"]; short = name[4:]
        frames, status = [], None
        if cat == "mask": frames, status = [_flat_mask(orig(f)) for f in s["frames"]], "GEN"
        elif re.fullmatch(r"editor_\w+_icons", short): icons.append(s); continue
        elif short in ("spritefont", "messagefont", "numbers", "numbersgold"):
            chars = "0123456789" if short.startswith("numbers") else "".join(chr(33 + k) for k in range(94))
            for ch in chars:
                t = text(ch, "5x7" if H == 8 else "6x13", COL["yellow"] if short == "numbersgold" else WHITE)
                o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); t = t.crop((0, 0, min(W, t.width), min(H, t.height)))
                o.alpha_composite(t, (1, (H - t.height + 1) // 2))
                # the game spaces letters by each glyph's visible width; two all-but-invisible
                # pixels pin every glyph to the same 7px cell so the letters neither touch nor wander
                if not short.startswith("numbers"): o.putpixel((0, H - 1), (0, 0, 0, 1)); o.putpixel((6, H - 1), (0, 0, 0, 1))
                frames.append(o)
            frames, status = frames[:n], "GEN"
        elif cat == "player" and short.startswith("mario_") and short not in ("mario_dead",):
            parts = short.split("_"); form, pose = (parts[1], parts[2]) if len(parts) > 2 else ("big", parts[1])
            hk = os.environ.get("HERO", "ghast")
            if hk == "ghast":
                import ghast as gh
                frames, status = [gh.ghast_pose(pose, i, W, H) for i in range(n)], "GEN"
            elif hk != "stick": frames, status = [hero_pack(hk, pose, i, W, H) for i in range(n)], "PACK"
            else: frames, status = [hero(form, pose, i, W, H) for i in range(n)], "STAND-IN"
        elif short == "mario_dead":
            hk = os.environ.get("HERO", "ghast")
            if hk == "ghast":
                import ghast as gh
                frames, status = [gh.ghast_pose("dead", 0, 16, 32).crop((0, 12, 16, 28))], "GEN"
            else: frames, status = ([hero_pack(hk, "dead", 0, W, H)], "PACK") if hk != "stick" else ([tile(HERO_BODY).transpose(Image.FLIP_TOP_BOTTOM)], "STAND-IN")
        elif os.environ.get("HERO", "ghast") == "ghast" and short in NORMAL_SPRITES:
            import ghast as gh
            kind, order, sq = NORMAL_SPRITES[short]
            grey = lambda f: coat(f, (104, 108, 124), (160, 166, 186))      # the Agent in a light grey suit, so he shows at night
            frames = [gh.normal(kind, order[i % len(order)], grey if kind == "agent" else None) for i in range(n)]
            if sq: frames = [Image.alpha_composite(Image.new("RGBA", (16, 16), (0, 0, 0, 0)), Image.new("RGBA", (16, 16), (0, 0, 0, 0))) for f in frames] and [_squash(f) for f in frames]
            frames = [_fit(f, W, H) for f in frames]; status = "GEN"
        elif re.fullmatch(r"yoshi_(walk|jump|hold|lick)(_[ryb])?", short):      # the mount: a black steed (steed.py)
            import steed
            pose, var = short.split("_")[1], (short.split("_") + [""])[2]
            frames, status = [steed.steed_frame(pose, var, i, W, H) for i in range(n)], "GEN"
        elif short == "tongue":                                                  # what the steed bites with: a beam (tip, then segment)
            import steed
            frames, status = [steed.beam_frame(i, W, H) for i in range(n)], "GEN"
        else:
            for rx, spec in rules:
                m = rx.fullmatch(short)
                if m:
                    built = [build_frame(spec, name, i, n, W, H, m) for i in range(n)]
                    frames = [b[0] for b in built]; status = built[0][1]; break
            else:
                frames = [placeholder(W, H, cats[name]["new_identity"]) for i in range(n)]; status = "PLACEHOLDER"
        result[name] = (frames, status)
    # editor thumbnails: find which sprite each original icon was made from, then use that sprite's new art
    flat = []
    for s in dw.sprites:
        if s["name"] in result and cats[s["name"]]["category"] not in ("mask", "editor ui", "hud / font"):
            o = orig(s["frames"][0]); W, H = o.size
            cands = [o] if (W, H) == (16, 16) else [o.crop((0, 0, 16, 16)), o.crop(((W - 16) // 2, H - 16, (W - 16) // 2 + 16, H)), o.resize((16, 16), NN), o.crop(((W - 16) // 2, 0, (W - 16) // 2 + 16, 16))]
            for c in cands: flat.append((c.tobytes(), s["name"]))
    def match(icon):
        b = icon.tobytes(); best, bn = 0, None
        for cb, nm in flat:
            if len(cb) != len(b): continue
            same = sum(1 for k in range(0, len(b), 4) if b[k:k + 4] == cb[k:k + 4])
            if same > best: best, bn = same, nm
        return (bn, best / 256) if bn else (None, 0)
    nmatch = 0
    for s in icons:
        frames = []
        for i, f in enumerate(s["frames"]):
            o = orig(f); nm, score = match(o) if o.size == (16, 16) else (None, 0)
            if nm and score >= 0.8:
                src = result[nm][0][0]; W, H = src.size; nmatch += 1
                th = src if (W, H) == (16, 16) else src.crop(((W - 16) // 2, max(0, H - 16), (W - 16) // 2 + 16, max(0, H - 16) + 16)) if min(W, H) >= 16 else src
                o2 = Image.new("RGBA", (16, 16), (0, 0, 0, 0)); o2.alpha_composite(th.crop((0, 0, min(16, th.width), min(16, th.height))), (0, 0)); frames.append(o2)
            else:
                frames.append(placeholder(16, 16, s["name"][11:14] + " " + str(i)))
        result[s["name"]] = (frames, "GEN")
    print("editor thumbnails matched to a sprite:", nmatch, "of", sum(len(s["frames"]) for s in icons))
    # write frames (hand-drawn files win), previews, draw list
    drawn = 0; count = {}
    sheets = {}
    for s in dw.sprites:
        frames, status = result[s["name"]]
        for i, im in enumerate(frames):
            fn = f"{s['name']}_{i}.png"; dp = os.path.join(ddir, fn)
            if os.path.exists(dp):
                d = Image.open(dp).convert("RGBA")
                if d.size == im.size: im = d; frames[i] = d; drawn += 1; status = "DRAWN"
                else: print("ignored (wrong size, want %dx%d):" % im.size, fn)
            elif os.path.exists(os.path.join(OUT, "art", "finish", fn)):          # finish.py's art for what the packs lack
                d = Image.open(os.path.join(OUT, "art", "finish", fn)).convert("RGBA")
                if d.size == im.size: im = d; frames[i] = d; status = "FINISHED"
            im.save(os.path.join(gdir, fn))
        result[s["name"]] = (frames, status); count[status] = count.get(status, 0) + 1
        sheets.setdefault(cats[s["name"]]["category"], []).append((s["name"], frames, status))
    for cat, items in sheets.items():
        Wd = 640; x = y = 2; rowh = 0; pos = []
        for name, frames, status in items:
            w = sum(f.width + 1 for f in frames[:12]) + 3; h = max(f.height for f in frames)
            if x + w > Wd and x > 2: x = 2; y += rowh + 3; rowh = 0
            pos.append((x, y)); x += w; rowh = max(rowh, h)
        sh = Image.new("RGBA", (Wd, y + rowh + 3), (24, 24, 40, 255))
        for (x, y), (name, frames, status) in zip(pos, items):
            for f in frames[:12]:
                if x + f.width > Wd: break
                sh.alpha_composite(f, (x, y)); x += f.width + 1
        sh.resize((sh.width * 3, sh.height * 3), NN).save(os.path.join(pdir, re.sub(r"\W+", "_", cat) + ".png"))
    print(count, "hand-drawn frames used:", drawn)
    with open(os.path.join(OUT, "art_status.tsv"), "w") as f:
        f.write("sprite\tstatus\n" + "".join(f"{s['name']}\t{result[s['name']][1]}\n" for s in dw.sprites))
    # ---- draw list
    L = ["# Art to draw", "",
         "Generated by `mod/reskin/art.py`. Save each frame as a PNG in `reskin/art/drawn/` using the file name shown",
         "(`<sprite>_<frame>.png`, frames count from 0), at exactly the listed size, with a transparent background.",
         "Re-run the script and your file replaces the stand-in. Templates at the right size are in `reskin/art/gen/`.",
         "", "Palette: white and black first. Dark blue, purple and maroon for variants. Yellow only as a highlight.",
         "Player 1's colour is maroon; green is reserved for Player 2. Draw at 1x; the game scales with hard pixels.", ""]
    for title, st, table in (("Placeholders (nothing usable in the packs)", "PLACEHOLDER", DESCR),
                             ("Stand-ins (a pack tile is in place, but it is the wrong size or shape)", "STAND-IN", STANDIN_NOTE)):
        L += [f"## {title}", ""]
        for cat in sheets:
            groups = {}
            for name, frames, status in sheets[cat]:
                if status != st: continue
                d = describe(name, table) or describe(name, DESCR) or cats[name]["new_identity"].replace("_", " ")
                groups.setdefault(d, []).append((name, frames))
            if not groups: continue
            L += [f"### {cat.capitalize()}", "", "| What | Sprites (size, frames) |", "|---|---|"]
            for d, items in groups.items():
                if len(items) > 14:
                    sizes = sorted(set(f"{fr[0].width}x{fr[0].height}" for _, fr in items))
                    lst = f"{len(items)} sprites, {sum(len(fr) for _, fr in items)} frames: `{items[0][0]}` … `{items[-1][0]}` (sizes {', '.join(sizes)}); see `sprites.tsv`"
                else:
                    lst = ", ".join(f"`{n}` {fr[0].width}x{fr[0].height} x{len(fr)}" for n, fr in items)
                L.append(f"| {d} | {lst} |")
            L.append("")
    open(os.path.join(OUT, "DRAWLIST.md"), "w").write("\n".join(L))

if __name__ == "__main__":
    main()
