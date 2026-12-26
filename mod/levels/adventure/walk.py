#!/usr/bin/env python3
"""Plays the adventure in the real game.

    walk.py GAME_DIR SECTION [SHOTS]     walks one section along the route kit.check() found; his health is topped up,
                                         so what it proves is that the way can be walked and jumped, not that it is easy
"""
import collections, heapq, importlib, json, os, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [HERE, os.path.join(HERE, "..")]
import bot, kit
def sections():
    S = []
    for n in range(1, 9):
        if os.path.exists(os.path.join(HERE, f"w{n}.py")): S += importlib.import_module(f"w{n}").sections()
    kit.write(S, "/dev/null"); return S
class Player:
    def __init__(s, g): s.g = g; s.w = open(f"/proc/{g.pid}/mem", "r+b", 0)
    def heal(s): s.w.seek(0x14aa340); s.w.write(struct.pack("<d", 3.0))
    def put(s, x, y):
        for a in s.g.cands: s.w.seek(a); s.w.write(struct.pack("<ff", x, y))
    def find(s, x, y, rx=40):
        c = [a for a in s.g.find(x, y, rx) if a > 0x1000000]; s.g.cands = c
        if c: s.g.at = next((a for a in c if s.g.pos_at(a)[0] % 1), c[0])
        return bool(c)
def cost(sec):
    """steps from every cell to the end"""
    back = collections.defaultdict(list)
    for a, l in sec.edges.items():
        for X, Y, up in l: back[X, Y].append((a, up))
    D = {}; q = [(0, c) for c in {(X, Y) for l in sec.edges.values() for X, Y, _ in l} if c[0] >= sec.goal]; N = {}
    while q:
        d, c = heapq.heappop(q)
        if c in D: continue
        D[c] = d
        for a, up in back[c]:
            if a not in D:
                k = d + 1 + up * .8 + (abs(a[0] - c[0]) - 1) * .5
                if k < N.get(a, (1e9,))[0]: N[a] = (k, c, up); heapq.heappush(q, (k, a))
    return D, N
def walk(g, p, sec, shots, limit=200):
    D, N = cost(sec); t0 = time.time(); deaths = 0; swim = sec.background == "UNDERWATER"; best = 0; tgt = None; since = 0; ts = 0; k = 0; last = None; still = time.time(); W = sec.x * 16; jumped = True; air = 0; prev = None
    while time.time() - t0 < limit:
        p.heal(); X, Y = g.pos(); now = time.time(); c, f = X / 16, Y / 16 + 1      # the cell his feet are in
        if shots and now - ts > 5: g.shot(f"{shots}_{k:02d}.png"); k += 1; ts = now
        if Y > (sec.h + 1) * 16 or now - still > 6 or not -20 < X < W + 20:
            deaths += 1; g.free(); print("   lost at", round(c, 1), round(f, 1), "after", round(now - t0)); g.shot(f"{shots}_lost{deaths}.png")
            if deaths > 4: return False, best, deaths, now - t0
            time.sleep(6); tgt = None; still = time.time()
            if not p.find(sec.start[0] * 16 + 8, (sec.start[1] - 1) * 16, 60): return False, best, deaths, now - t0
            still = time.time(); continue
        if last is not None and abs(X - last[0]) > 40:                       # he is somewhere else, or this is no longer him
            if deaths > 4: return False, best, deaths, now - t0
            deaths += 1; g.free(); print("   fell near column", round(last[0] / 16, 1), "going", tgt); g.shot(f"{shots}_lost{deaths}.png"); time.sleep(6)
            if not p.find(sec.start[0] * 16 + 8, (sec.start[1] - 1) * 16, 60): return False, best, deaths, now - t0
            last = None; tgt = None; still = time.time(); continue
        if last is None or abs(X - last[0]) + abs(Y - last[1]) > .6: last = (X, Y); still = now
        best = max(best, c); cell = (int(c), int(round(f)))
        if c >= sec.goal: g.free(); return True, best, deaths, now - t0
        if swim:                                # along the way a few cells ahead of him, a stroke whenever he is below it
            q = cell if cell in N else next((r for r in ((cell[0] + a, cell[1] + b) for a in (0, 1, -1) for b in (0, 1, -1, 2)) if r in N), None)
            for _ in range(3): q = N[q][1] if q in N else q
            if q: g.key("Right", q[0] >= cell[0]); g.key("Left", q[0] < cell[0])
            if q and f > q[1] + .2: g.key("x", 1); time.sleep(.06); g.key("x", 0)
            time.sleep(.08); continue
        if tgt is None or now - since > 2.2 or (now > air and cell == tgt[:2] and abs(f - tgt[1]) < .1):
            near = [q for q in ((cell[0], cell[1] + dy) for dy in (0, 1, -1)) if q in N] or [q for dx in (1, -1) for q in ((cell[0] + dx, cell[1] + dy) for dy in (0, 1, -1)) if q in N]
            if not near:                          # in the air, or half over an edge: back to where he was going
                g.key("x", 0); g.key("z", 0); d = (prev[0] + .5 - c) if prev else 0; g.key("Right", d > .1); g.key("Left", d < -.1); time.sleep(.01); tgt = None; continue
            _, n, up = N[near[0]]; tgt = (n[0], n[1], up, near[0]); prev = tgt; since = now; air = now; jumped = not (n[1] < near[0][1] if swim else up > 0)
        side = 1 if tgt[0] > tgt[3][0] else -1; far = abs(tgt[0] - tgt[3][0]); dx = tgt[0] + .5 - c
        if not jumped:
            lift = tgt[3][1] - tgt[1]
            # a long jump is taken from the edge, running; a high one from where he stands
            if far >= 4 and not swim and (c - tgt[3][0] - .5) * side < .3 and now - since < 1: g.key("Right", side > 0); g.key("Left", side < 0); g.key("z", 1); time.sleep(.008); continue
            g.key("x", 0); time.sleep(.02); g.key("x", 1); jumped = True; air = now + (.12 if swim else .5 if far >= 3 or lift >= 2 else .22)
        if now > air: g.key("x", 0)
        over = tgt[3][1] - tgt[1] >= 2 and f > tgt[1] + .3 and now < air + .1 and far == 1      # up along a wall first, then across
        g.key("Right", dx > .12 and not over); g.key("Left", dx < -.12 and not over); g.key("z", far >= 4 and not swim)
        time.sleep(.01)
    g.free(); return False, best, deaths, time.time() - t0
if __name__ == "__main__":
    folder, what = os.path.expanduser(sys.argv[1]), sys.argv[2]; shots = sys.argv[3] if len(sys.argv) > 3 else ""; S = {s.name: s for s in sections()}
    if True:
        s = S[what]; g = bot.Game(folder, "--level", "T" + what)
        try:
            g.wait(); bot.x("mousemove", 200, 100); time.sleep(6.8); p = Player(g); p.heal()
            if not p.find(s.start[0] * 16 + 8, (s.start[1] - 1) * 16): g.shot(shots + "_nofind.png"); raise SystemExit(what + ": could not find him")
            ok, best, deaths, t = walk(g, p, s, shots); print(f"{what}: {'FINISHED' if ok else 'not finished'}, column {best:.0f} of {s.goal}, {deaths} falls, {t:.0f} s")
        finally: g.stop()
