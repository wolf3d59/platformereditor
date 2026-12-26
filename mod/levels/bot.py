#!/usr/bin/env python3
"""Test player: starts the game on a private X display, opens a level and plays it by reading the hero's position
from the game's memory and the level map ahead of him.  Tells whether a level can be finished.

    python mod/levels/bot.py GAME_DIR LEVEL [--shots DIR] [--two]      GAME_DIR: ped.exe, the DLLs, Level/
"""
import ctypes, json, os, re, struct, subprocess, sys, time
import numpy as np
LIBC = ctypes.CDLL(None, use_errno=True); LIBC.prctl(36, 1, 0, 0, 0)       # keep Wine's processes our descendants, so their memory may be read
D = ":77"; ENV = dict(os.environ, DISPLAY=D, WINEPREFIX=os.path.expanduser("~/.cache/pedtest-wine"), WINEDEBUG="-all",
    WINEDLLOVERRIDES="d3d9,d3dx9_43,gdiplus,xinput1_3,dinput8=n;winemenubuilder.exe=d;mscoree=;mshtml=")
def x(*a): subprocess.run(["xdotool", *map(str, a)], env=ENV, stderr=subprocess.DEVNULL)
class Game:
    def __init__(s, folder):
        if subprocess.run(["pgrep", "-f", "Xvfb " + D], stdout=subprocess.DEVNULL).returncode: subprocess.Popen(["Xvfb", D, "-screen", "0", "1200x720x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(1)
        s.log = open(os.path.join(folder, "bot.log"), "w"); s.folder = folder; s.down = set()
        s.p = subprocess.Popen(["wine", "ped.exe"], cwd=folder, env=ENV, stdout=s.log, stderr=s.log); s.pid = None
    def wait(s):
        for _ in range(120):
            time.sleep(1)
            for p in os.listdir("/proc"):
                if p.isdigit():
                    try: c = open(f"/proc/{p}/cmdline", "rb").read()
                    except OSError: continue
                    if c.split(b"\0")[0].lower().endswith(b"ped.exe") and b"wine" not in c.split(b"\0")[0].lower(): s.pid = int(p)
            if s.pid and "fps" in open(os.path.join(s.folder, "bot.log"), errors="replace").read():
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
    def find(s, x0, y0):
        """addresses of (x, y) float pairs that start at the hero's cell and follow him right and left"""
        def scan():
            out = {}
            for a, b in s.regions():
                try: buf = np.frombuffer(s.read(a, b - a), "<f4")
                except (OSError, ValueError): continue
                xs, ys = buf[:-1], buf[1:]
                with np.errstate(invalid="ignore"): k = np.nonzero((np.abs(xs - x0) < 200) & (np.abs(ys - y0) < 40) & (xs != 0))[0]
                for i in k: out[a + 4 * int(i)] = (float(xs[i]), float(ys[i]))
            return out
        A = scan(); s.key("Right", 1); time.sleep(.5); s.key("Right", 0); time.sleep(.7)
        B = {a: struct.unpack("<ff", s.read(a, 8)) for a in A}; c = [a for a in A if 12 < B[a][0] - A[a][0] < 150 and abs(B[a][1] - A[a][1]) < 2]
        s.key("Left", 1); time.sleep(.35); s.key("Left", 0); time.sleep(.7)
        E = {a: struct.unpack("<ff", s.read(a, 8)) for a in c}; c = [a for a in c if -120 < E[a][0] - B[a][0] < -6 and abs(E[a][1] - B[a][1]) < 2]
        s.cands = c; return c
    def pos(s): return struct.unpack("<ff", s.read(s.at, 8))
    def stop(s): s.free(); subprocess.run(["/usr/lib/x86_64-linux-gnu/wine/wineserver", "-k"], env=ENV)
if __name__ == "__main__":
    folder, name = os.path.expanduser(sys.argv[1]), sys.argv[2]; g = Game(folder)
    try:
        g.wait(); time.sleep(8); g.open_level(name); lv = json.load(open(os.path.join(folder, "Level", name + ".json")))["MAIN"]
        cx, cy = map(int, next(p for p, o in lv["OBJECTS"].items() if o == "MARIO").split(","))
        print("health", g.health(), "cell", cx, cy); c = g.find(cx * 16 + 8, cy * 16 + 16); print(len(c), "candidates", [(hex(a), g.read(a, 8) and struct.unpack("<ff", g.read(a, 8))) for a in c[:12]])
        g.shot("/tmp/claude-1001/s/638208823204/scratchpad/chk/b1.png")
    finally: g.stop()
