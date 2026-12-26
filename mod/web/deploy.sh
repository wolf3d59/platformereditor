#!/bin/bash
# Assemble the playable page for a static host (GitHub Pages):  deploy.sh EMULATOR_DIR BOXEDWINE_WEB_DIR APP_DIR OUT_DIR
#   EMULATOR_DIR       boxedwine.js and boxedwine.wasm built from the patched tree (mod/web/boxedwine)
#   BOXEDWINE_WEB_DIR  Boxedwine's web release: boxedwine-shell.js and boxedwine.zip (its Wine file system)
#   APP_DIR            the stand-in DLLs exactly as they were when the regions were recorded (they are matched by
#                      their bytes, so they are copied, not rebuilt), with nsfs.dll and Options.ini
#   OUT_DIR            the folder to publish; the game is PlatformerEd.exe from the top of this repository
# The tutorial and this project's own levels (mod/levels) are included.  coi.js supplies the cross-origin isolation a static host cannot.
set -e
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../.." && pwd)
emu=${1:?emulator folder}; bw=${2:?Boxedwine web folder}; app=${3:?app folder}; out=${4:?output folder}
mkdir -p "$out"
cp "$emu/boxedwine.js" "$emu/boxedwine.wasm" "$out"/
cp -L "$bw/boxedwine-shell.js" "$bw/boxedwine.zip" "$out"/
cp "$here/pedgl.js" "$here/coi.js" "$here/ownsound.js" "$here/levels.js" "$here/touch.js" "$here/autoplay.js" "$out"/; cp "$here/play.html" "$out/index.html"
# the sounds, for the page to play (pedgl.js, "sounds"): the list and every file it names
mkdir -p "$out/snd"; cp "$root/reskin/audio/index.json" "$root"/reskin/audio/*.ogg "$root"/reskin/audio/*.wav "$out/snd"/
python3 - "$root" "$app" "$out/ped.zip" <<'P'
import sys, zipfile, os
root, app, dst = sys.argv[1:]
z = zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9)
def put(name, data):        # fixed dates: the same input gives the same zip, so a redeploy does not add 19 MB to the site's history
    z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED, 9)
put("ped.exe", open(os.path.join(root, "PlatformerEd.exe"), "rb").read())
for f in ("d3d9.dll", "d3dx9_43.dll", "gdiplus.dll", "xinput1_3.dll", "dinput8.dll", "dsound.dll", "nsfs.dll", "Options.ini"): put(f, open(os.path.join(app, f), "rb").read())
for lv in ("TUTORIAL", "MIDNIGHT ROUNDS", "TWO ROADS DOWN", "MOON GARDEN"): put("Level/%s.json" % lv, open(os.path.join(root, "Level", lv + ".json"), "rb").read())
put("pedtest.txt", b"0\n"); put("pedweb.txt", b"a web page draws for this copy\n")
z.close(); print(dst, os.path.getsize(dst), "bytes")
P
ls -l "$out"
