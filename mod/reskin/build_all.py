#!/usr/bin/env python3
"""Builds PlatformerEd.exe from the vanilla exe in one go.  Use this instead of calling
mod/build.py directly: build.py alone gives the two-player mod and the new sound but keeps the
ORIGINAL art, because the art is swapped by the last step here (pack.py).

    python mod/reskin/build_all.py ["Mario Editor.orig.exe" [PlatformerEd.exe]] [--skip-art]

  1. art.py        sprites            -> reskin/art/gen/
  2. backdrops.py  backdrops, tileset -> reskin/art/gen_bg/      (1 and 2 skipped with --skip-art)
  3. build.py      two-player mod + every sound in reskin/audio
  4. pack.py       new texture pages, title, strings; wipes the original art and sounds
"""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
args = [a for a in sys.argv[1:] if not a.startswith("--")]
src = args[0] if args else os.path.join(ROOT, "Mario Editor.orig.exe")
dst = args[1] if len(args) > 1 else os.path.join(ROOT, "PlatformerEd.exe")
run = lambda *a: subprocess.run([sys.executable, *a], check=True)
if "--skip-art" not in sys.argv:
    run(os.path.join(HERE, "art.py"), src); run(os.path.join(HERE, "backdrops.py"), src)
with tempfile.TemporaryDirectory() as tmp:
    mid = os.path.join(tmp, "modded.exe")
    run(os.path.join(HERE, "..", "build.py"), src, mid, "--audio", os.path.join(ROOT, "reskin", "audio"))
    run(os.path.join(HERE, "pack.py"), mid, dst)
print("built", dst)
