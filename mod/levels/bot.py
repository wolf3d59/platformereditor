#!/usr/bin/env python3
"""Test player: starts the game on a private X display, opens a level and plays it by reading the hero's position
from the game's memory and the level map ahead of him.  Tells whether a level can be finished.

    python mod/levels/bot.py GAME_DIR LEVEL [--shots DIR] [--two]      GAME_DIR: ped.exe, the DLLs, Level/
"""
import ctypes, json, os, re, struct, subprocess, sys, time
import numpy as np
LIBC = ctypes.CDLL(None, use_errno=True); LIBC.prctl(36, 1, 0, 0, 0)       # keep Wine's processes our descendants, so their memory may be read
D = os.environ.get("PED_DISPLAY", ":77"); ENV = dict(os.environ, DISPLAY=D, WINEPREFIX=os.path.expanduser("~/.cache/pedtest-wine" + (D[1:] if D != ":77" else "")), WINEDEBUG="-all",
    WINEDLLOVERRIDES="d3d9,d3dx9_43,gdiplus,xinput1_3,dinput8=n;winemenubuilder.exe=d;mscoree=;mshtml=")
def x(*a): subprocess.run(["xdotool", *map(str, a)], env=ENV, stderr=subprocess.DEVNULL)
class Game:
    def __init__(s, folder, *args):
        if subprocess.run(["pgrep", "-f", "Xvfb " + D], stdout=subprocess.DEVNULL).returncode: subprocess.Popen(["Xvfb", D, "-screen", "0", "1200x720x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(1)
        s.logname = "bot%s.log" % D[1:]; s.log = open(os.path.join(folder, s.logname), "w"); s.folder = folder; s.down = set()
        s.p = subprocess.Popen(["wine", "ped.exe", *args], cwd=folder, env=ENV, stdout=s.log, stderr=s.log); s.pid = None
    def wait(s):
        for _ in range(120):
            time.sleep(1)
            for p in os.listdir("/proc"):
                if p.isdigit():
                    try: c = open(f"/proc/{p}/cmdline", "rb").read()
                    except OSError: continue
                    if c.split(b"\0")[0].lower().endswith(b"ped.exe") and ("DISPLAY=" + D).encode() + b"\0" in open(f"/proc/{p}/environ", "rb").read() and b"wine" not in c.split(b"\0")[0].lower(): s.pid = int(p)
            if s.pid and "fps" in open(os.path.join(s.folder, s.logname), errors="replace").read():
                s.mem = open(f"/proc/{s.pid}/mem", "rb", 0); return
        raise SystemExit("the game did not start")
    def read(s, a, n): s.mem.seek(a); return s.mem.read(n)
    def health(s): return struct.unpack("<d", s.read(0x14aa340, 8))[0]
    def key(s, k, down):
        if down and k not in s.down: x("keydown", k); s.down.add(k)
        if not down and k in s.down: x("keyup", k); s.down.discard(k)
    def tap(s, k, t=.08): x("keydown", k); time.sleep(t); x("keyup", k); time.sleep(.08)
    def free(s):
        for k in list(s.down): s.key(k, False)
    def open_level(s, name):
        x("mousemove", 200, 100); time.sleep(.3); s.tap("Return"); time.sleep(2)
        for c in name.lower(): s.tap("space" if c == " " else c)
        time.sleep(.6); x("mousemove", 302, 50); time.sleep(.2); x("mousedown", 1); time.sleep(.1); x("mouseup", 1); time.sleep(3.5)
    def shot(s, f): subprocess.run(["import", "-window", "root", "-crop", "384x216+0+0", "+repage", f], env=ENV)
    def regions(s):
        for l in open(f"/proc/{s.pid}/maps"):
            m = re.match(r"([0-9a-f]+)-([0-9a-f]+) rw", l)
            if m:
                a, b = int(m[1], 16), int(m[2], 16)
                if b < 0x100000000 and b - a < 64 << 20: yield a, b
    def find(s, x0, y0, rx=200):
        """addresses of (x, y) float pairs that start at the hero's cell and follow him right and left"""
        def scan():
            out = {}
            for a, b in s.regions():
                try: buf = np.frombuffer(s.read(a, b - a), "<f4")
                except (OSError, ValueError): continue
                xs, ys = buf[:-1], buf[1:]
                with np.errstate(invalid="ignore"): k = np.nonzero((np.abs(xs - x0) < rx) & (np.abs(ys - y0) < 40) & (xs != 0))[0]
                for i in k: out[a + 4 * int(i)] = (float(xs[i]), float(ys[i]))
            return out
        A = scan(); s.key("Right", 1); time.sleep(.5); s.key("Right", 0); time.sleep(.7)
        B = {a: struct.unpack("<ff", s.read(a, 8)) for a in A}; c = [a for a in A if 12 < B[a][0] - A[a][0] < 150 and abs(B[a][1] - A[a][1]) < 2]
        s.key("Left", 1); time.sleep(.35); s.key("Left", 0); time.sleep(.7)
        E = {a: struct.unpack("<ff", s.read(a, 8)) for a in c}; c = [a for a in c if -120 < E[a][0] - B[a][0] < -6 and abs(E[a][1] - B[a][1]) < 2]
        s.cands = c; return c
    def pos_at(s, a): return struct.unpack("<ff", s.read(a, 8))
    def pos(s): return struct.unpack("<ff", s.read(s.at, 8))
    def stop(s): s.free(); subprocess.run(["/usr/lib/x86_64-linux-gnu/wine/wineserver", "-k"], env=ENV)
def refind(g):
    for a in g.cands:
        try: X, Y = g.pos_at(a)
        except (OSError, struct.error): continue
        if 0 < X < 4000 and -100 < Y < 600: g.at = a; return hex(a)
def play(g, lv, shots, limit=240, two=False):
    W, H = int(lv["WIDTH"]), int(lv["HEIGHT"]); solid = {tuple(map(int, p.split(","))) for p in lv["TILES"]}; O = {tuple(map(int, p.split(","))): o for p, o in lv["OBJECTS"].items()}
    for p, o in O.items():
        if o in ("BRICK", "QUESTION BLOCK", "NOTE BLOCK", "DONUT", "SPRING", "BUMP BLOCK", "COLLAPSING BRIDGE"): solid.add(p)
    # the way out: a flagpole, or the door or pipe that leads to the next section
    ends = [p[0] for p, o in O.items() if o == "FLAGPOLE"] + [int(p.split(",")[0]) for p, m in lv["MODIFIERS"].items() if m.startswith("TEXT:TO")]
    goal = min(ends); t0 = time.time(); best = 0; deaths = 0; px = None; stuck = time.time(); t_shot = 0; log = []; jump_until = 0; back = 0; moved = time.time(); starts = [p for p, o in O.items() if o == "MARIO"] + [(x, y + 1) for (x, y), o in sorted(O.items(), reverse=True) if o == "CHECKPOINT"]
    if two:
        g.tap("2"); time.sleep(.5); key0 = g.key; twin = {"Right": "d", "Left": "a", "x": "g", "z": "f"}
        def key(k, down): key0(k, down); (key0(twin[k], down) if k in twin else None)
        g.key = key; g.free = lambda: [key0(k, False) for k in list(g.down)]
    while time.time() - t0 < limit:
        try: X, Y = g.pos()
        except (OSError, struct.error): break
        now = time.time()
        c = X / 16; feet = (Y + 32) / 16
        if not (0 < X < W * 16 + 20 and -400 < Y < H * 16 + 200) or (px is not None and abs(c - px) > 1.2) or g.health() <= 0 or Y > H * 16 - 8 or now - moved > 3:
            # dead, or his record moved: wait for the restart and look for him again (at the start or a checkpoint)
            deaths += 1; log.append((round(now - t0, 1), "lost at column", round(px or 0, 1), "health", g.health())); g.shot(shots + "_death%d.png" % deaths); g.free(); time.sleep(5); a = None
            for sx, sy in starts:
                cc = g.find(sx * 16 + 8, sy * 16, 90); cc = [q for q in cc if q > 0x1000000]
                if cc: g.cands = cc[::-1]; a = next((q for q in g.cands if g.pos_at(q)[0] % 1), g.cands[0]); break
            if a is None: log.append(("could not find him again",)); break
            if two: key0("2", True); time.sleep(.1); key0("2", False)
            g.at = a; px = None; moved = time.time(); stuck = time.time(); log.append((round(time.time() - t0, 1), "again from column", round(g.pos()[0] / 16, 1))); continue
        f = int(round(feet)); moved = now if px is None or abs(c - px) > .02 else moved; px = c
        if c > best + .3: best = c; stuck = now
        if c >= goal - 1:
            for k in range(8): g.shot(shots + "_end%d.png" % k); time.sleep(.9); (g.free() if k == 0 else None)
            return True, best, deaths, now - t0, log
        if now - t_shot > 6: g.shot(shots + "_%03d.png" % int(now - t0)); t_shot = now
        ground = any((int(c + d), f) in solid for d in (0, .4)) and abs(feet - f) < .15
        if now < back: g.key("Right", 0); g.key("Left", 1); time.sleep(.02); continue
        g.key("Left", 0); g.key("Right", 1); g.key("z", 1)
        if now - stuck > 6: back = now + .7; stuck = now
        wall = any((int(c + d), f - k) in solid for d in (.8, 1.4, 2.0, 2.6) for k in (1, 2)); gap = not any((int(c + 1.6), f + k) in solid for k in range(0, 2)); foe = int(now * 1.3) % 3 == 0 and now - stuck > 1
        if ground and now > jump_until + .12 and (wall or gap or foe): g.key("x", 1); jump_until = now + (.45 if wall or gap else .2)
        if now > jump_until: g.key("x", 0)
        time.sleep(.015)
    g.free(); g.shot(shots + "_last.png"); return False, best, deaths, time.time() - t0, log
if __name__ == "__main__":
    folder, name = os.path.expanduser(sys.argv[1]), sys.argv[2]; g = Game(folder, "--level", name); shots = sys.argv[3] if len(sys.argv) > 3 else "/tmp/bot"
    try:
        g.wait(); x("mousemove", 200, 100); time.sleep(6.8); lv = json.load(open(os.path.join(folder, "Level", name + ".json")))["MAIN"]
        cx, cy = map(int, next(p for p, o in lv["OBJECTS"].items() if o == "MARIO").split(",")); c = g.find(cx * 16 + 8, cy * 16)
        c = [a for a in c if a > 0x1000000] or c; g.cands = c[::-1]
        if not c: g.shot(shots + "_nofind.png"); raise SystemExit("could not find the hero")
        g.at = next((a for a in g.cands if g.pos_at(a)[0] % 1), g.cands[0])      # of the copies, the one with fractions is the live one
        ok, best, deaths, t, log = play(g, lv, shots, two="--two" in sys.argv); print(f"{name}: {'FINISHED' if ok else 'not finished'}, reached column {best:.0f} of {lv['WIDTH']:.0f}, {deaths} restarts, {t:.0f} s"); [print("  ", l) for l in log[:14]]
    finally: g.stop()
