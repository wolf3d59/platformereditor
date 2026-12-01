#!/bin/sh
# Runs a command (normally wine) with the virtual gamepads plugged in.
#   mod/vpad/run.sh wine "Mario Editor.exe"
#   echo R > /dev/input/vpad0     # pad 1 holds right;   echo r > /dev/input/vpad0 releases it
# Wine's device services must start under this environment, so this stops the Wine programs of
# the current WINEPREFIX first.
here=$(cd "$(dirname "$0")" && pwd)
[ -e "$here/lib/libSDL2-2.0.so.0" ] || "$here/build.sh" || exit 1
export LD_LIBRARY_PATH="$here/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export VPAD_DIR="${VPAD_DIR:-/dev/input}" VPAD_COUNT="${VPAD_COUNT:-2}"
if [ ! -w "$VPAD_DIR" ]; then
    sudo install -d -o "$(id -u)" -g "$(id -g)" "$VPAD_DIR" || exit 1
fi
for ws in "$(command -v wineserver)" /usr/lib/x86_64-linux-gnu/wine/wineserver \
          /usr/libexec/wine/wineserver /usr/lib/wine/wineserver64 /usr/lib/wine/wineserver; do
    if [ -x "$ws" ]; then "$ws" -k 2>/dev/null; "$ws" -w 2>/dev/null; break; fi
done
exec "$@"
