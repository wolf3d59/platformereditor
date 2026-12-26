#!/usr/bin/env python3
"""linktest.py GAME_DIR OUT_DIR SECTION...: through the pipe to the coin room and back, and through the door or pipe at the end.
For each, a copy of the adventure starts him right next to it (the sections and links are the real ones); pictures of the
way through land in OUT_DIR/<section>.png."""
import json, os, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "..")]
import bot, walk
from PIL import Image
folder, out = os.path.expanduser(sys.argv[1]), sys.argv[2]; os.makedirs(out, exist_ok=True); full = json.load(open(os.path.join(folder, "Level", "THE LONG NIGHT.json"))); S = {s.name: s for s in walk.sections()}
def copy(name, x, y):
    """the whole adventure with section `name` first and him at (x, y)"""
    ren = {name: "MAIN", "MAIN": "1-1"} if name != "1-1" else {}
    d = json.loads(json.dumps(full)); d = {ren.get(k, k): v for k, v in d.items()}
    for v in d.values():
        for c, m in v["MODIFIERS"].items():
            if m.startswith("TEXT:TO") or (m.startswith("TEXT:") and "," in m): a, t = m.rsplit(",", 1); v["MODIFIERS"][c] = a + "," + ren.get(t, t)
        for c in [c for c, o in v["OBJECTS"].items() if o == "MARIO"]: del v["OBJECTS"][c]
    m = d.pop("MAIN"); m["OBJECTS"][f"{x},{y}"] = "MARIO"; return dict({"MAIN": m}, **d)
def run(tag, d, steps):
    f = "LINK" + tag.replace(" ", ""); json.dump(d, open(os.path.join(folder, "Level", f + ".json"), "w")); g = bot.Game(folder, "--level", f); P = []
    def shot(): p = f"{out}/{tag}_{len(P)}.png"; g.shot(p); P.append(p)
    try:
        g.wait(); bot.x("mousemove", 200, 100); time.sleep(9.5); shot(); steps(g, shot)
    finally: g.stop(); os.remove(os.path.join(folder, "Level", f + ".json"))
    return P
def hold(g, k, t): g.key(k, 1); time.sleep(t); g.key(k, 0)
for n in sys.argv[3:]:
    s = S[n]; rows = []
    if s.subpipe:
        def room(g, shot): hold(g, "Down", .9); time.sleep(2); shot(); hold(g, "Right", 3.6); time.sleep(.4); shot(); time.sleep(1.6); shot(); time.sleep(1); shot()
        rows.append(run(n + " room", copy(n, s.subpipe[0], s.subpipe[1] - 2), room))
    way = next((q for q, m in s.mod.items() if m.startswith("TEXT:TO")), None)
    if way:
        door = s.mark.get(way) == "DOOR"
        def leave(g, shot): (g.tap("Up", .15) if door else hold(g, "Down", .9)); time.sleep(.5); shot(); time.sleep(2); shot(); time.sleep(1.5); shot()
        top = way[1] if door else min(y for (x, y) in s.tile if x == way[0] and s.tile[x, y].endswith(",16") and y > s.gy - 8) - 2
        rows.append(run(n + " exit", copy(n, way[0], top), leave))
    im = Image.new("RGB", (388 * 5, 220 * len(rows)))
    for r, l in enumerate(rows):
        for c, p in enumerate(l): im.paste(Image.open(p).convert("RGB"), (388 * c, 220 * r))
    im.save(f"{out}/{n}.png"); print(n, "done", flush=True)
