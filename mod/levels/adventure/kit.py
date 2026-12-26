"""The kit the adventure is built with: one level file of many sections, joined by doors and pipes.

A section is a row of chunks, drawn as text (see w1.py).  The last line of a chunk is the ground: '=' ground,
' ' a pit, '~' lava in a pit, '-' ground with nothing beside it to say.  The lines above it stand on the ground,
the lowest one being the row the hero walks in.

  terrain  #  a block of the section's terrain (any shape; the right edge tiles are worked out)
  blocks   ?  coin   M mushroom   F flower   S star   1 one-up   B brick   J brick with a 1-up   X solid block   H hidden 1-up
  pipes    p  a pipe from here down to the ground   v  the same with a biting plant   U  the pipe to the section's room
           R  the pipe the room leads back to
  things   o  coin   n  spring   ^  spikes   = and other letters: see THINGS, or the section's own `also`
  scenery  :  bush   (behind everything)

check() proves of every section that its surfaces are solid and that the end can be reached with a plain walking
jump, and that no two things share a cell.
"""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
COL = {k: [n for n, *_ in v] for k, v in json.load(open(os.path.join(HERE, "..", "tile_collision.json"))).items()}   # tile -> what the game makes of it (measured)
TERRAIN = dict(earth=(0, 4), grass=(10, 4), frost=(20, 4), moss=(0, 12), dirt=(10, 12), sand=(20, 12), vault=(48, 3), ice=(42, 3))
THICK = {"vault", "ice"}          # these have no pieces for one-tile-high or one-tile-wide shapes: use X blocks there
PIPES = dict(green=(18, 22, 34), red=(22, 24, 34))
THINGS = {"g": "GOOMBA", "k": "KOOPA", "K": "RED KOOPA", "m": "GALOOMBA", "w": "PARAGOOMBA", "j": "JUMPING KOOPA", "y": "SPINY", "z": "BUZZY BEETLE", "h": "HAMMER BRO", "d": "DRY BONES",
          "o": "COIN", "n": "SPRING", "^": "SPIKED BLOCK", "D": "DONUT", "N": "NOTE BLOCK", "t": "THWOMP", "b": "BOO", "c": "CHEEP CHEEP", "l": "BLOOPER", "i": "SWOOPER", "e": "BOBOMB", "r": "REX", "Z": "BOWSER", "A": "AXE", "f": ("FIREBAR", "CLOCKWISE"), "V": ("FIREBAR", "COUNTERCLOCKWISE")}
BLOCKS = {"?": ("QUESTION BLOCK", None), "M": ("QUESTION BLOCK", "MUSHROOM"), "F": ("QUESTION BLOCK", "FIRE FLOWER"), "S": ("BRICK", "STAR"), "1": ("QUESTION BLOCK", "1UP"),
          "B": ("BRICK", None), "J": ("BRICK", "1UP"), "X": ("BUMP BLOCK", None), "H": ("HIDDEN BLOCK", "1UP")}
FOES = {"GOOMBA", "KOOPA", "RED KOOPA", "GALOOMBA", "PARAGOOMBA", "JUMPING KOOPA", "SPINY", "BUZZY BEETLE", "HAMMER BRO", "DRY BONES", "BOBOMB", "REX"}
STAND = {"QUESTION BLOCK", "BRICK", "BUMP BLOCK", "DONUT", "NOTE BLOCK", "COLLAPSING BRIDGE"}
def widen(rows):
    """a landing place between two pits that is drawn one or two wide becomes three wide: anything less is no fun to land on"""
    w = max(map(len, rows)); rows = [r.ljust(w, " " if r is rows[-1] else ".") for r in rows]; i = 1
    full = lambda x: any(r[x] in "#X=%" for r in rows[-6:])          # (what hangs higher is ceiling)
    while i < len(rows[0]):
        if full(i) and not full(i - 1):
            j = i
            while j < len(rows[0]) and full(j): j += 1
            if j < len(rows[0]):
                for _ in range(3 - (j - i)): rows = [r[:i + 1] + (r[i] if r[i] in "#X=" else "." if r is not rows[-1] else " ") + r[i + 1:] for r in rows]
            i = max(j, i + 3)
        else: i += 1
    return rows
class Section:
    def __init__(s, name, music, background, terrain, height=27, depth=2, ceiling=0, scroll=0.0, also=None, rain=0, snow=0, bush="6,23", pit=3):
        s.trail = 0
        s.pit = pit                      # the widest pit one has to jump
        s.name, s.music, s.background, s.terrain, s.h, s.gy = name, music, background, terrain, height, height - depth
        s.x = 0; s.solid = set(); s.obj = {}; s.mod = {}; s.mark = {}; s.tile = {}; s.bg = {}; s.ceiling = ceiling; s.also = also or {}; s.rides = []; s.goal = None; s.start = None
        s.scroll, s.rain, s.snow, s.bush, s.subpipe = scroll, rain, snow, bush, None
    def put(s, x, y, o, mod=None, mark=None):
        assert (x, y) not in s.obj and (x, y) not in s.solid and (x, y) not in s.tile, f"{s.name}: two things at {x},{y} ({o})"
        s.obj[x, y] = o
        if mod: s.mod[x, y] = mod
        if mark: s.mark[x, y] = mark
    def pipe(s, x, y, bottom=None, colour="green"):
        a = PIPES[colour][0]
        for k in range(y, bottom or s.gy): s.tile[x, k] = f"{a},{16 if k == y else 17}"; s.tile[x + 1, k] = f"{a + 1},{16 if k == y else 17}"
    def add(s, art):
        rows = widen(art.strip("\n").split("\n"))
        if s.background != "UNDERWATER":        # no pit wider than one can jump, across the seam of two chunks or within one
            keep = []; run = s.trail
            for x in range(len(rows[0])):
                col = [r[x] for r in rows[-6:]]; run = 0 if any(c in "#X=%" for c in col) else run + 1
                if run <= s.pit or any(c not in " .~" for c in col): keep.append(x)
                else: run -= 1
            rows = ["".join(r[x] for x in keep) for r in rows]; s.trail = run
        w = max(map(len, rows)); g = rows[-1]; x0 = s.x
        for i, c in enumerate(g):
            if c == "=": s.solid |= {(x0 + i, y) for y in range(s.gy, s.h)}
            elif c == "~": s.put(x0 + i, s.h - 1, "LAVA")
            elif c == "%": s.put(x0 + i, s.gy, "COLLAPSING BRIDGE"); s.put(x0 + i, s.h - 1, "LAVA")
            else: assert c in " ", f"{s.name}: ground '{c}'"
        for r, row in enumerate(reversed(rows[:-1])):
            y = s.gy - 1 - r
            for i, c in enumerate(row):
                x = x0 + i
                if c in " .": continue
                if c == "#": s.solid.add((x, y))
                elif c == ":": s.bg[x, y] = s.bush
                elif c in "pvUR":
                    s.pipe(x, y)
                    if c == "v": s.obj[x, y - 1] = "PIRANHA PLANT"
                    if c == "U": s.mark[x, y] = "WARP TOP"; s.mark[x, s.gy] = "WARP MARKER"; s.mod[x, s.gy] = f"TEXT:{s.name}A,{s.name} ROOM"; s.subpipe = (x, y)
                    if c == "R": s.mod[x, s.gy] = f"DESTINATION:{s.name}B"; s.mark[x + 2, s.gy] = "UP"      # he comes up over the middle of the pipe; UP has to be two cells right of him
                elif c in BLOCKS and c not in s.also: s.put(x, y, BLOCKS[c][0], BLOCKS[c][1])
                else:
                    o = s.also.get(c) or THINGS.get(c); assert o, f"{s.name}: no meaning for '{c}'"
                    o, mk = o if isinstance(o, tuple) else (o, None); s.put(x, y, o, None, mk)
        s.x += w
    # ---- the two ends
    def begin(s, how):
        """how: 'hero' (the start of the adventure), 'door', 'drop' (out of a pipe above)"""
        x0 = s.x; s.add("=" * 9); s.start = (x0 + 3, s.gy - 1)
        if how == "hero": s.put(x0 + 3, s.gy - 2, "MARIO")
        elif how == "door": s.mark[x0 + 3, s.gy - 2] = "DOOR"; s.mod[x0 + 3, s.gy - 2] = f"DESTINATION:TO{s.name}"
        else: s.mod[x0 + 2, 0] = f"DESTINATION:TO{s.name}"; s.mark[x0 + 3, 0] = "DOWN"
    def end(s, to, how="door"):
        x0 = s.x; s.add("=" * 13); s.put(x0 + 3, s.gy - 3, "CHECKPOINT")
        if how == "door": s.mark[x0 + 8, s.gy - 2] = "DOOR"; s.mod[x0 + 8, s.gy - 2] = f"TEXT:TO{to},{to}"
        else: s.pipe(x0 + 8, s.gy - 2); s.mark[x0 + 8, s.gy - 2] = "WARP TOP"; s.mark[x0 + 8, s.gy] = "WARP MARKER"; s.mod[x0 + 8, s.gy] = f"TEXT:TO{to},{to}"
        s.goal = x0 + 7
    # ---- out
    def finish(s):
        s.w = s.x
        for x in range(s.w):
            for y in range(s.ceiling):
                if (x, y) not in s.tile and s.mark.get((x, y)) != "DOWN" and not any(s.mod.get((x + d, 0), "").startswith("DEST") for d in (-1, 0)): s.solid.add((x, y))
        S = lambda x, y: (x, y) in s.solid or x < 0 or x >= s.w or y >= s.h or (s.ceiling and y < 0)
        tx, ty = TERRAIN[s.terrain]
        for x, y in s.solid:
            L, R, U, D = S(x - 1, y), S(x + 1, y), S(x, y - 1), S(x, y + 1); r = 0 if not U else 2 if not D else 1; c = 0 if not L else 2 if not R else 1
            if s.terrain in THICK: assert (L or R) and (U or D), (s.name, 'too thin for this terrain', x, y)
            if not L and not R and not U and not D: t = (tx, ty + 3)
            elif not L and not R: t = (tx + 9, ty + r)
            elif not U and not D: t = (tx + 6 + c, ty + 2)
            else: t = (tx + c, ty + r)
            s.tile[x, y] = "%d,%d" % t; k = COL.get(s.tile[x, y], [])
            if not U: assert "solid" in k or "solidtop" in k, (s.name, "nothing to stand on at", x, y, t)
            if not L or not R: assert "solid" in k, (s.name, "a wall one walks through at", x, y, t)
        key = lambda d: {f"{x},{y}": v for (x, y), v in d.items()}
        return dict(MUSIC=s.music, OBJECTS=key(s.obj), CLASSIC_SCROLL=float(s.scroll), DAREDEVIL=0.0, TILES_BG=key(s.bg), WIDTH=float(s.w), MODIFIERS=key(s.mod), HEIGHT=float(s.h),
                    BACKGROUND=s.background, MARKERS=key(s.mark), KEEP_POWERUP=0.0, RAIN=float(s.rain), TILES=key(s.tile), SNOW=float(s.snow))
    def check(s):
        """can the end be reached?  Jumps are the walking kind, with some to spare: up 4, across a pit of `pit` cells"""
        hard = lambda x, y: (x, y) in s.tile or s.obj.get((x, y)) in STAND or x < 0 or x >= s.w
        free = lambda x, y: not hard(x, y) and s.obj.get((x, y)) not in ("SPIKED BLOCK", "LAVA")
        stand = {(x, y) for x in range(s.w) for y in range(1, s.h) if (hard(x, y + 1) or any(a <= x <= b and y + 1 == r for a, b, r in s.rides)) and y + 1 < s.h + 1 and free(x, y) and free(x, y - 1)}
        if not s.start: return
        s.edges = {}; seen = {s.start}; todo = [s.start]; assert s.start in stand, (s.name, "start", s.start)
        while todo and s.background == "UNDERWATER":     # swimming: anywhere there is room for him
            x, y = todo.pop()
            for X, Y in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if (X, Y) not in seen and 0 < Y < s.h - 1 and free(X, Y) and free(X, Y - 1): seen.add((X, Y)); todo.append((X, Y)); s.edges.setdefault((x, y), []).append((X, Y, 0))
        while todo:
            x, y = todo.pop()
            for up in range(0, 5):                      # rise in place, drift across, come down
                top = y - up
                if not free(x, top - 1) or not free(x, top): break
                for d in (-1, 1):
                    for n in range(1, (s.pit + 2 if up >= 2 else 3 if up else 2)):
                        X = x + d * n
                        if not free(X, top) or not free(X, top - 1): break
                        Y = top
                        while Y < s.h and (X, Y) not in stand and free(X, Y): Y += 1
                        if (X, Y) in stand and (y - Y) <= 4:
                            s.edges.setdefault((x, y), []).append((X, Y, up))
                            if (X, Y) not in seen: seen.add((X, Y)); todo.append((X, Y))
        far = max(x for x, y in seen)
        # nobody waits on the first three cells after a pit
        for x in range(3, s.x):
            if (x, s.gy) in s.tile and (x - 1, s.gy) not in s.tile and s.obj.get((x - 1, s.gy)) is None:
                for d in range(3):
                    o = s.obj.get((x + d, s.gy - 1))
                    if o in FOES: del s.obj[x + d, s.gy - 1]; c = next((c for c in range(x + 5, x + 14) if (c, s.gy) in s.tile and all((c, s.gy - 1) not in q for q in (s.obj, s.tile, s.mark))), None); s.obj.update({(c, s.gy - 1): o} if c else {})
        # a landing place between two pits is at least three wide
        if s.background != "UNDERWATER":
            solid = [any((x, y) in s.tile or s.obj.get((x, y)) in ("BUMP BLOCK", "COLLAPSING BRIDGE") for y in range(s.gy - 5, s.h)) for x in range(s.x)]; a = None
            for x in range(s.x + 1):
                if x < s.x and solid[x]: a = x if a is None else a
                elif a is not None:
                    assert x - a >= 3 or a == 0 or x == s.x, f"{s.name}: cannot rest at column {a}: a landing place {x - a} wide"
                    a = None
        assert s.goal is None or any(x >= s.goal for x, y in seen), f"{s.name}: cannot get past column {far} (end is {s.goal})"
        for x in range(s.w):
            assert not (s.obj.get((x, s.gy - 1)) == "MESSAGE BLOCK")
        return seen
def room(sec, art, music="SECRET", background="CAVE", terrain=None):
    """the room under a section: in through its ceiling, out by the pipe on the right, back up the section's pipe R"""
    r = Section(sec.name + " ROOM", music, background, terrain or sec.terrain, height=15); r.bush = sec.bush
    rows = art.strip("\n").split("\n"); w = max(map(len, rows)); assert w <= 15, (sec.name, w)
    r.add("\n".join("." * 5 + q for q in rows) + "\n" + "=" * 24)
    for y in range(0, 13): r.solid |= {(0, y)}
    for x in range(5, 20): r.solid |= {(x, 0), (x, 1)}
    for y in range(0, 11): r.tile[22, y] = "18,17"; r.tile[23, y] = "19,17"
    for (x, y), t in {(20, 11): "20,16", (21, 11): "21,16", (20, 12): "20,17", (21, 12): "21,17", (22, 11): "34,16", (23, 11): "35,16", (22, 12): "34,17", (23, 12): "35,17"}.items(): r.tile[x, y] = t
    r.mod[2, 0] = f"DESTINATION:{sec.name}A"; r.mark[3, 0] = "DOWN"; r.mark[20, 11] = "WARP LEFT"; r.mark[23, 12] = "WARP MARKER"; r.mod[23, 12] = f"TEXT:{sec.name}B,MAIN" if sec.name == "1-1" else f"TEXT:{sec.name}B,{sec.name}"
    r.start = (3, 12); r.goal = 19; return r
def ending(name):
    e = Section(name, "LAND", "STARRY NIGHT", "earth"); e.begin("door")
    e.add("""
....................
....................
.........o.o.o......
..........o.o.......
...........o........
....................
....................
::...::......:::....
====================""")
    x = e.x; e.add("=" * 24); e.put(x + 2, e.gy - 11, "FLAGPOLE"); e.put(x + 10, e.gy - 1, "END CASTLE"); e.goal = x + 1; return e
def write(sections, path):
    out = {}; names = {s.name for s in sections}
    for s in list(sections):                # the way on from the last section there is leads outside, to the end
        for m in s.mod.values():
            t = m.split(",")[-1]
            if m.startswith("TEXT:TO") and t not in names: sections.append(ending(t))
    for s in sections:
        s.finish(); s.check(); d = s.finish(); out["MAIN" if not out else s.name] = d
        links = [m[5:].split(",") for m in s.mod.values() if m.startswith("TEXT:")]
        s.links = links
    for s in sections:
        for i, t in s.links:
            T = out.get("MAIN" if t == "1-1" else t); assert T is None or f"DESTINATION:{i}" in T["MODIFIERS"].values(), (s.name, "leads to nothing:", i, t)
    json.dump(out, open(path, "w")); return out
