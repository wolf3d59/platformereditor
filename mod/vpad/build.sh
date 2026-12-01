#!/bin/sh
# Builds lib/libSDL2-2.0.so.0 (the vpad stand-in for SDL2) next to this script.
set -e
here=$(cd "$(dirname "$0")" && pwd)
real=${SDL2_REAL:-$(readlink -f /usr/lib/x86_64-linux-gnu/libSDL2-2.0.so.0)}
mkdir -p "$here/lib"
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
# link-time stand-in whose only job is to give the real SDL2 the dependency name libSDL2-real.so
echo 'void vpad_stub(void) {}' > "$tmp/stub.c"
clang -shared -fPIC -o "$tmp/libSDL2-real.so" -Wl,-soname,libSDL2-real.so "$tmp/stub.c"
clang -shared -fPIC -O2 -Wall -o "$here/lib/libSDL2-2.0.so.0" "$here/vpad.c" \
    -Wl,-soname,libvpad-sdl2.so -Wl,--no-as-needed -L"$tmp" -lSDL2-real -lpthread -ldl
ln -sf "$real" "$here/lib/libSDL2-real.so"
echo "built $here/lib/libSDL2-2.0.so.0 (real SDL2: $real)"
