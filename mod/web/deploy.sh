#!/bin/bash
# Assemble the playable page for a static host (GitHub Pages):  deploy.sh EMULATOR_DIR BOXEDWINE_WEB_DIR APP_DIR OUT_DIR
#   EMULATOR_DIR       boxedwine.js and boxedwine.wasm built from the patched tree (mod/web/boxedwine)
#   BOXEDWINE_WEB_DIR  Boxedwine's web release: boxedwine-shell.js and boxedwine.zip (its Wine file system)
#   APP_DIR            the stand-in DLLs exactly as they were when the regions were recorded (they are matched by
#                      their bytes, so they are copied, not rebuilt), with nsfs.dll and Options.ini
#   OUT_DIR            the folder to publish; the game is PlatformerEd.exe from the top of this repository
# Only the tutorial level is included.  coi.js supplies the cross-origin isolation a static host cannot.
set -e
here=$(cd "$(dirname "$0")" && pwd); root=$(cd "$here/../.." && pwd)
emu=${1:?emulator folder}; bw=${2:?Boxedwine web folder}; app=${3:?app folder}; out=${4:?output folder}
mkdir -p "$out"
cp "$emu/boxedwine.js" "$emu/boxedwine.wasm" "$out"/
cp -L "$bw/boxedwine-shell.js" "$bw/boxedwine.zip" "$out"/
cp "$here/pedgl.js" "$here/coi.js" "$out"/; cp "$here/play.html" "$out/index.html"
python3 - "$root" "$app" "$out/ped.zip" <<'P'
import sys, zipfile, os
root, app, dst = sys.argv[1:]
z = zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9)
z.write(os.path.join(root, "PlatformerEd.exe"), "ped.exe")
for f in ("d3d9.dll", "d3dx9_43.dll", "gdiplus.dll", "xinput1_3.dll", "dinput8.dll", "dsound.dll", "nsfs.dll", "Options.ini"): z.write(os.path.join(app, f), f)
z.write(os.path.join(root, "Level", "TUTORIAL.json"), "Level/TUTORIAL.json")
z.writestr("pedtest.txt", "0\n"); z.writestr("pedweb.txt", "a web page draws for this copy\n")
z.close(); print(dst, os.path.getsize(dst), "bytes")
P
ls -l "$out"
