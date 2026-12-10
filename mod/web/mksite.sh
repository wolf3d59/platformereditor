#!/bin/bash
# Assemble the web page folder:  mksite.sh BOXEDWINE_WEB_DIR GAME_DIR OUT_DIR
#   BOXEDWINE_WEB_DIR  the MultiThreaded folder of Boxedwine's web release
#   GAME_DIR           holds PlatformerEd.exe, nsfs.dll, Options.ini and Level/
# The folder must be served with the two headers in Boxedwine's .htaccess
# (Cross-Origin-Opener-Policy: same-origin, Cross-Origin-Embedder-Policy: require-corp).
set -e
here=$(cd "$(dirname "$0")" && pwd); bw=${1:?Boxedwine web folder}; game=${2:?game folder}; out=${3:?output folder}
levels=${LEVELS:-TUTORIAL.json}
mkdir -p "$out"; dll=$(mktemp -d)
"$here/build.sh" "$dll" > /dev/null
cp "$bw"/boxedwine.js "$bw"/boxedwine.wasm "$bw"/boxedwine-shell.js "$bw"/boxedwine.zip "$out"/
[ -f "$bw/.htaccess" ] && cp "$bw/.htaccess" "$out"/
cp "$here/pedgl.js" "$out"/; cp "$here/play.html" "$out/index.html"
python3 - "$game" "$dll" "$out/ped.zip" $levels <<'P'
import sys, zipfile, os
game, dll, dst, levels = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
z = zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=9)
z.write(os.path.join(game, "PlatformerEd.exe"), "ped.exe")
for f in sorted(os.listdir(dll)): z.write(os.path.join(dll, f), f)
for f in ("nsfs.dll", "Options.ini"): z.write(os.path.join(game, f), f)
for f in levels: z.write(os.path.join(game, "Level", f), "Level/" + f)
z.writestr("pedweb.txt", "a web page draws for this copy\n")
z.close()
print(dst, os.path.getsize(dst), "bytes")
P
rm -r "$dll"; ls -l "$out"
