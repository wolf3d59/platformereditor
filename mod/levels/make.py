#!/usr/bin/env python3
"""Builds this project's own levels from the text maps beside it (*.txt) into Level/NAME.json.

    python mod/levels/make.py [OUT_DIR]        default: Level/

A map file: header lines "key: value", a line "---", then the picture, one character per 16 px cell.
Header keys: name, music, background, theme, rain, snow, plus "at C = OBJECT | marker | modifier" to give
characters a meaning beyond the common ones below.  '#' is ground (edges are worked out), 'o' coin, '.' or
space empty.  "say N = text" fills the message block drawn as digit N.
"""
import json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
# top-left cell of a 3x3 set of edge tiles in the tileset
THEME = dict(earth=(0, 4), frost=(20, 4), dirt=(10, 12), moss=(20, 12), stone=(44, 18), vault=(48, 3), timber=(41, 18))
COMMON = {"P": "MARIO", "o": "COIN", "B": "BRICK", "?": "QUESTION BLOCK", "C": "CHECKPOINT", "F": "FLAGPOLE", "S": "SPRING", "N": "NOTE BLOCK", "=": "DONUT", "x": "SPIKED BLOCK", "~": "LAVA", "g": "GOOMBA", "k": "KOOPA", "m": "GALOOMBA"}
def load(path):
    head, body = open(path).read().split("\n---\n", 1); H = dict(at={}, say={})
    for l in head.splitlines():
        if not l.strip() or l.startswith("#!"): continue
        m = re.match(r"(at|say) (.) = (.*)", l)
        if m: H[m[1]][m[2]] = m[3]
        else: k, v = l.split(":", 1); H[k.strip()] = v.strip()
    rows = body.rstrip("\n").split("\n"); w = max(map(len, rows)); return H, [r.ljust(w, ".") for r in rows]
def build(path):
    H, g = load(path); hgt, wid = len(g), len(g[0]); tx, ty = THEME[H.get("theme", "stone")]
    sec = dict(MUSIC=H.get("music", "TOWER"), OBJECTS={}, CLASSIC_SCROLL=0.0, DAREDEVIL=0.0, TILES_BG={}, WIDTH=float(wid), MODIFIERS={}, HEIGHT=float(hgt),
               BACKGROUND=H.get("background", "CLASSIC"), MARKERS={}, KEEP_POWERUP=0.0, RAIN=float(H.get("rain", 0)), TILES={}, SNOW=float(H.get("snow", 0)))
    solid = lambda x, y: y >= hgt or x < 0 or x >= wid or (y >= 0 and g[y][x] == "#")
    for y in range(hgt):
        for x in range(wid):
            c, p = g[y][x], f"{x},{y}"
            if c in ". ": continue
            if c == "#":
                L, R, U, D = solid(x - 1, y), solid(x + 1, y), solid(x, y - 1), solid(x, y + 1)
                sec["TILES"][p] = f"{tx + (1 if L == R else 0 if R else 2)},{ty + (1 if U == D else 0 if D else 2)}"; continue
            if c in H["say"]: sec["OBJECTS"][p] = "MESSAGE BLOCK"; sec["MODIFIERS"][p] = "MESSAGE:" + H["say"][c]; continue
            spec = H["at"].get(c) or COMMON.get(c)
            if not spec: raise SystemExit(f"{os.path.basename(path)}: no meaning for '{c}' at {p}")
            ob, mk, md = ([s.strip() for s in spec.split("|")] + ["", ""])[:3]
            if ob: sec["OBJECTS"][p] = ob
            if mk: sec["MARKERS"][p] = mk
            if md: sec["MODIFIERS"][p] = md
    assert sum(o == "MARIO" for o in sec["OBJECTS"].values()) == 1, path
    return H["name"], {"MAIN": sec}
if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "Level"); os.makedirs(out, exist_ok=True)
    for f in sorted(os.listdir(HERE)):
        if f.endswith(".txt"):
            name, lv = build(os.path.join(HERE, f)); open(os.path.join(out, name + ".json"), "w").write(json.dumps(lv)); s = lv["MAIN"]; print(f"{name}: {s['WIDTH']:.0f}x{s['HEIGHT']:.0f}, {len(s['OBJECTS'])} objects")
