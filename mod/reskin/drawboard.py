#!/usr/bin/env python3
"""Builds the drawing board: a web page that shows every sprite's present art, says where each
finished one came from, and lets the artist draw the missing ones over a faint suggestion.

    python mod/reskin/drawboard.py OUT_DIR                 page + data.json + bg/*.png in OUT_DIR
    python mod/reskin/drawboard.py --fit "Mario Editor.orig.exe"
                                                           (once) records in reskin/fitbox.tsv the box the
                                                           game's own frames fill: numbers only, no pixels
    python mod/reskin/drawboard.py --pull FILE.json        turns drawings saved by the page into
                                                           reskin/art/drawn/<sprite>_<frame>.png

Reads reskin/sprites.tsv, reskin/art_status.tsv and reskin/art/gen (run art.py first).
Pixels travel as text: per sprite a colour list, per frame base64 of (colour index, run length) bytes.
"""
import base64, csv, io, json, os, re, shutil, struct, sys
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
R = lambda *p: os.path.join(ROOT, "reskin", *p)

PACKS = {
  "A": dict(name="1-Bit Platformer Pack", by="Kenney", lic="CC0", url="https://kenney.nl/assets/1-bit-platformer-pack", file="1bitplatformerpack_0.zip"),
  "B": dict(name="1-Bit Pack", by="Kenney", lic="CC0", url="https://kenney.nl/assets/1-bit-pack", file="1bitpack_kenney_1.1.zip"),
  "C": dict(name="Pixel Line Platformer", by="Kenney", lic="CC0", url="https://kenney.nl/assets/pixel-line-platformer", file="kenney_pixel-line-platformer.zip"),
  "D": dict(name="1-Bit Cemetary", by="Omniclause", lic="CC0 (stated on its itch.io page; no licence file in the zip)", url="https://omniclause.itch.io/1-bit-cemetary", file="1-Bit-Cemetary(Omniclause).zip"),
  "G": dict(name="Gothicvania Cemetery", by="ansimuz (Luis Zuno)", lic="Public domain (public-license.txt in the zip); its music is not used", url="https://ansimuz.itch.io/gothicvania-cemetery", file="gothicvania-cemetery-files.zip"),
  "elf": dict(name="NES Elf, female and male (free files)", by="chasersgaming", lic="CC0 (no licence file in the zip; confirmed by the project owner)", url="https://chasersgaming.itch.io", file="char/NES ELF Female Free Files.zip, char/NES ELF Male Free Files.zip"),
  "agent": dict(name="SMS Adventure Character 'Agent' (free files)", by="chasersgaming", lic="CC0 (no licence file in the zip; confirmed by the project owner)", url="https://chasersgaming.itch.io", file="char/SMS Adventure Character 'Agent' Free Files.zip"),
  "renegade": dict(name="NES Brawler Character 'Renegade' (free files)", by="chasersgaming", lic="CC0 (stated on OpenGameArt)", url="https://chasersgaming.itch.io/brawler-asset-character-renegade-nes", file="char/NES BRAWLER Character Renegade FREE FILES.zip"),
  "horse": dict(name="Animated Horse", by="ScratchIO", lic="CC0", url="https://opengameart.org/content/animated-horse", file="char/Animated Horse (ScratchIO, CC0).zip"),
  "font": dict(name="X11 misc-fixed bitmap fonts (4x6, 5x7, 6x13)", by="X.Org, originally Markus Kuhn and others", lic="Public domain", url="https://www.cl.cam.ac.uk/~mgk25/ucs-fonts.html", file="/usr/share/fonts/X11/misc"),
  "code": dict(name="Drawn by this project's code", by="this project", lic="Made for this project", url="", file="mod/reskin/*.py"),
  "game": dict(name="Kept from the game", by="the game's author", lic="Author's own; not from any pack", url="", file=""),
}
SHEET = {"E": "D", "L": "D"}

def source(name, cat, status, art):
    """(pack keys, sentence) for one sprite"""
    s = name[4:]
    if status == "PLACEHOLDER": return ["code"], "Yellow labelled box drawn by code. Nothing in the packs fits."
    if cat == "mask": return ["code"], "Collision shape: the outline the game's code expects, filled with one flat colour by code."
    if re.fullmatch(r"editor_\w+_icons", s): return ["code"], "Editor thumbnails, cut by code from the finished sprites on this page."
    if s in ("spritefont", "messagefont", "numbers", "numbersgold"): return ["font"], "Letters and digits from the X11 misc-fixed bitmap fonts."
    if cat == "player" and s.startswith("mario_"): return ["elf", "code"], "The ghast: female elf walk frames, repainted, with hair and cloak simulated and baked in by ghast.py."
    if s in art.NORMAL_SPRITES:
        k = art.NORMAL_SPRITES[s][0]; return [k, "code"], f"A full-size character shrunk to one block by removing rows (ghast.py): {PACKS[k]['name']}."
    if re.fullmatch(r"yoshi_(walk|jump|hold|lick)(_[ryb])?", s): return ["horse", "code"], "The steed: horse frames turned, reduced to a silhouette and redrawn by steed.py."
    if s == "tongue": return ["code"], "The steed's beam, drawn by steed.py."
    for rx, spec in art.RECIPES:
        if re.fullmatch(rx, s):
            if "panel" in spec: return ["code"], "Panel frame drawn by code."
            if "text" in spec: return ["font", "code"], "Text set in an X11 misc-fixed font by code."
            if "gen" in spec: return ["code"], f"Simple shape drawn by code ({spec['gen']})."
            refs = spec.get("row") or (spec["t"] if isinstance(spec["t"], list) else [spec["t"]]); flat = []
            for r in refs: flat += list(r) if isinstance(r, tuple) else [r]
            flat = list(dict.fromkeys(flat)); keys = list(dict.fromkeys(SHEET.get(r[0], r[0]) for r in flat))
            tiles = ", ".join(f"{PACKS[SHEET.get(r[0], r[0])]['name']} tile {r[1:]}" for r in flat[:6]) + (" and more" if len(flat) > 6 else "")
            how = [f"tinted {spec[k]}" for k in ("tint", "tint2") if spec.get(k)] + [w for k, w in (("rot", "rotated"), ("spin", "spun"), ("flipv", "flipped"), ("squash", "squashed"), ("crop", "cropped")) if spec.get(k)]
            if "tints" in spec: how.append("tinted per frame")
            if flat and flat[0][0] == "C": how.append("muted to four shades")
            return keys, tiles + (" (column,row)" if tiles else "") + ("; " + ", ".join(how) if how else "") + "."
    return ["code"], "Drawn by code."

def bg_source(name, gbases):
    base = name[3:].rstrip("0123456789").rstrip("_")
    if name == "bg_logo": return ["game"], "The game author's own logo, left as it is to point players to his game."
    if name == "bg_grid": return ["game"], "The editor's plain grid, left as it is."
    if name == "bg_tiles": return ["code", "A", "D", "C"], "The tileset. Each slot keeps the footprint the game's collision code expects; outlines and fills are drawn by tiles.py. Signs, fences, ladders and the terrain nine-patches are Kenney and Omniclause tiles; plants are muted Pixel Line Platformer tiles."
    if base in gbases: return ["G", "code"] + (["D"] if base in ("classic", "castlegarden", "forest") else []), "Sky, mountains and graveyard layers from Gothicvania Cemetery, mirrored, re-toned and reduced to four shades by backdrops.py; the rest is drawn by code."
    return ["code"], "Drawn by backdrops.py (patterns, skylines, stars), reduced to four shades."

def enc(frames):
    pal = {}; out = []
    for im in frames:
        b = bytearray(); last = None; run = 0
        for px in im.getdata():
            if px[3] == 0: px = (0, 0, 0, 0)
            k = pal.setdefault(px, len(pal))
            if k == last and run < 255: run += 1
            else:
                if last is not None: b += bytes((last, run))
                last, run = k, 1
        b += bytes((last, run)); out.append(base64.b64encode(bytes(b)).decode())
    if len(pal) > 256: raise ValueError("too many colours")
    return ["%02x%02x%02x%02x" % c for c in pal], out

def load_rows():
    rows = list(csv.DictReader(open(R("sprites.tsv")), delimiter="\t"))
    st = {r["sprite"]: r["status"] for r in csv.DictReader(open(R("art_status.tsv")), delimiter="\t")}
    return rows, st

def build(out):
    import art, guides, backdrops
    rows, st = load_rows(); os.makedirs(os.path.join(out, "bg"), exist_ok=True)
    fitbox = {}
    if os.path.exists(R("fitbox.tsv")): fitbox = {r["sprite"]: [int(r[k]) for k in ("x0", "y0", "x1", "y1", "ox", "oy")] for r in csv.DictReader(open(R("fitbox.tsv")), delimiter="\t")}
    sprites = []; used = {}
    for r in rows:
        name = r["sprite"]; W, H, n = int(r["w"]), int(r["h"]), int(r["frames"]); status = st[name]; cat = r["category"]
        frames = [Image.open(R("art", "gen", f"{name}_{i}.png")).convert("RGBA") for i in range(n)]
        try: pal, f = enc(frames)
        except ValueError:
            frames = [im.quantize(200, method=Image.FASTOCTREE).convert("RGBA") for im in frames]; pal, f = enc(frames)
        keys, text = source(name, cat, status, art)
        d = dict(n=name, id=r["new_identity"], cat=cat, w=W, h=H, st=status, pal=pal, f=f, src=keys, how=text)
        if name in fitbox: d["box"] = fitbox[name]
        if status in ("PLACEHOLDER", "STAND-IN"):
            d["what"] = art.describe(name, art.STANDIN_NOTE if status == "STAND-IN" else art.DESCR) or art.describe(name, art.DESCR) or r["new_identity"].replace("_", " ")
            g = [guides.guide(name, i, n, W, H) for i in range(n)]
            if g[0] is not None: d["gpal"], d["g"] = enc(g)
        else:
            for k in keys: used[k] = used.get(k, 0) + 1
        sprites.append(d)
    bgs = []
    for fn in sorted(os.listdir(R("art", "gen_bg"))):
        name = fn[:-4]; im = Image.open(R("art", "gen_bg", fn)); keys, text = bg_source(name, backdrops.G)
        shutil.copy(R("art", "gen_bg", fn), os.path.join(out, "bg", fn)); bgs.append(dict(n=name, w=im.width, h=im.height, src=keys, how=text))
        for k in keys: used[k] = used.get(k, 0) + 1
    data = dict(packs=PACKS, used=used, sprites=sprites, bgs=bgs)
    json.dump(data, open(os.path.join(out, "data.json"), "w"), separators=(",", ":"))
    shutil.copy(os.path.join(HERE, "drawboard.html"), os.path.join(out, "index.html"))
    c = {}
    for s in sprites: c[s["st"]] = c.get(s["st"], 0) + 1
    print("sprites:", c, "backgrounds:", len(bgs), "data.json:", os.path.getsize(os.path.join(out, "data.json")) // 1024, "KiB")

def fit(exe):
    from datawin import DataWin, find_form
    from unpack import unpack
    img = unpack(exe); p = find_form(img); dw = DataWin(bytes(img[p:p + 8 + struct.unpack_from("<I", img, p + 4)[0]]), p)
    texs = [Image.open(io.BytesIO(dw.texture_png(i))).convert("RGBA") for i in range(len(dw.textures))]
    with open(R("fitbox.tsv"), "w") as f:
        f.write("sprite\tx0\ty0\tx1\ty1\tox\toy\n")
        for s in dw.sprites:
            box = None
            for fr in s["frames"]:
                x, y, w, h = fr["src"]; im = Image.new("L", fr["bound"], 0); im.paste(texs[fr["tex"]].crop((x, y, x + w, y + h)).getchannel("A"), fr["tgt"][:2])
                b = im.point(lambda v: 255 if v > 40 else 0).getbbox()
                if b: box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
            box = box or (0, 0) + tuple(s["size"]); f.write("\t".join(map(str, (s["name"],) + tuple(box) + tuple(s["origin"]))) + "\n")
    print("wrote", R("fitbox.tsv"))

def pull(path):
    """FILE.json: {sprite: {w, h, pal: [rrggbbaa], f: {frame: base64 runs}}} as the page exports it"""
    data = json.load(open(path)); n = 0; os.makedirs(R("art", "drawn"), exist_ok=True)
    for name, d in data.items():
        if not re.fullmatch(r"spr_\w+", name): continue
        pal = [tuple(int(c[k:k + 2], 16) for k in (0, 2, 4, 6)) for c in d["pal"]]
        for i, b64 in d["f"].items():
            raw = base64.b64decode(b64); px = []
            for k in range(0, len(raw), 2): px += [pal[raw[k]]] * raw[k + 1]
            if len(px) != d["w"] * d["h"] or not any(p[3] for p in px): continue
            im = Image.new("RGBA", (d["w"], d["h"])); im.putdata(px); im.save(R("art", "drawn", f"{name}_{int(i)}.png")); n += 1
    print("frames written to reskin/art/drawn:", n)

if __name__ == "__main__":
    if sys.argv[1] == "--fit": fit(sys.argv[2])
    elif sys.argv[1] == "--pull": pull(sys.argv[2])
    else: build(sys.argv[1])
