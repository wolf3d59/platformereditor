#!/usr/bin/env python3
"""Draws the sections with the real tiles and lettered boxes for the things.   preview.py LEVEL.json OUT.png [SECTION...]"""
import json, os, sys
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); T = Image.open(os.path.join(HERE, "../../../reskin/art/gen_bg/bg_tiles.png")).convert("RGBA")
d = json.load(open(sys.argv[1])); names = sys.argv[3:] or list(d); ims = []
C = {"COIN": (240, 200, 60), "BRICK": (200, 110, 70), "QUESTION BLOCK": (250, 170, 30), "BUMP BLOCK": (170, 170, 190), "LAVA": (220, 40, 30), "HIDDEN BLOCK": (90, 90, 120)}
for n in names:
    s = d[n]; w, h = int(s["WIDTH"]), int(s["HEIGHT"]); top = 9 if h == 27 else 0; im = Image.new("RGBA", (w * 16, (h - top) * 16 + 14), (22, 26, 48, 255)); D = ImageDraw.Draw(im)
    for k in ("TILES_BG", "TILES"):
        for p, t in s[k].items():
            x, y = map(int, p.split(",")); a, b = map(int, t.split(",")); im.alpha_composite(T.crop((a * 16, b * 16, a * 16 + 16, b * 16 + 16)), (x * 16, (y - top) * 16 + 14)) if y >= top else None
    for p, o in s["OBJECTS"].items():
        x, y = map(int, p.split(",")); X, Y = x * 16, (y - top) * 16 + 14
        if o == "COIN": D.ellipse((X + 4, Y + 2, X + 11, Y + 13), fill=C[o]); continue
        D.rectangle((X, Y, X + 15, Y + 15), fill=C.get(o, (150, 60, 160)), outline="white"); D.text((X + 4, Y + 2), {"M": "M"}.get(s["MODIFIERS"].get(p, " ")[0], s["MODIFIERS"].get(p, "")[:1]) if p in s["MODIFIERS"] else "" if o in C else o[:2].title(), fill="white")
    for p, m in s["MARKERS"].items():
        x, y = map(int, p.split(",")); X, Y = x * 16, (y - top) * 16 + 14
        if m == "DOOR": D.rectangle((X, Y, X + 15, Y + 31), fill=(20, 20, 20), outline="white")
        elif y >= top: D.text((X + 2, Y + 2), {"WARP TOP": "v", "WARP MARKER": "*", "UP": "^", "DOWN": "v", "WARP LEFT": ">"}.get(m, m[:2]), fill=(255, 80, 200))
    D.text((3, 1), n, fill="white"); ims.append(im)
W = max(i.width for i in ims); o = Image.new("RGB", (W, sum(i.height + 6 for i in ims)), (70, 70, 80)); y = 0
for i in ims: o.paste(i.convert("RGB"), (0, y)); y += i.height + 6
o.save(sys.argv[2]); print(o.size)
