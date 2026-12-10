#!/bin/bash
# Build the stand-in DLLs the browser version needs: build.sh OUTDIR
set -e
here=$(cd "$(dirname "$0")" && pwd); out=${1:?output directory}; tmp=$(mktemp -d)
mkdir -p "$out"
python3 "$here/gen_stubs.py" "$tmp/stubs.h"
# import libraries for the few system functions used (name@bytes-of-arguments)
imp() { lib=$1; shift; { echo "LIBRARY $lib.dll"; echo EXPORTS; printf '%s\n' "$@"; } > "$tmp/$lib.def"
        llvm-dlltool -m i386 -k -d "$tmp/$lib.def" -l "$tmp/lib$lib.a"; }
imp kernel32 WriteFile@20 GetStdHandle@4 HeapAlloc@12 HeapFree@12 GetProcessHeap@0 GetTickCount@0 Sleep@4 QueryPerformanceCounter@4 QueryPerformanceFrequency@4 \
    GetEnvironmentVariableA@12 lstrcpyA@8 lstrlenA@4 CreateFileW@28 CreateFileA@28 GetFileSize@8 ReadFile@20 CloseHandle@4 VirtualAlloc@16 VirtualFree@12 CreateThread@24 SetEvent@4 GetFileAttributesA@4 VirtualProtect@16 IsBadReadPtr@8
imp user32 PostMessageA@16 wvsprintfA@12 GetClientRect@8 GetDC@4 ReleaseDC@8 GetSystemMetrics@4 MonitorFromPoint@12 GetWindowLongA@8 AdjustWindowRectEx@16 SetWindowPos@28
imp gdi32 SetStretchBltMode@8 CreateCompatibleDC@4 CreateDIBSection@24 SelectObject@8 DeleteObject@4 BitBlt@36 StretchBlt@44
cc() { clang --target=i686-w64-mingw32 -march=pentium3 -mno-sse -w -O2 -ffreestanding -fno-builtin -nostdlib \
        -I/usr/share/mingw-w64/include -I"$tmp" -shared -fuse-ld=lld \
        -Wl,--entry=_DllMainCRTStartup@12 -Wl,--kill-at -o "$out/$1" "$here/$2" $3 \
        "$tmp/libkernel32.a" "$tmp/libuser32.a" "$tmp/libgdi32.a"; }
cc d3d9.dll d3d9.c
imp d3d9 PedPngSize@16 PedTextureFromPng@24 PedShared@4      # our other DLLs call into our d3d9.dll
cc d3dx9_43.dll d3dx9.c "$tmp/libd3d9.a"
cc gdiplus.dll gdiplus.c
cc xinput1_3.dll noinput.c "$tmp/libd3d9.a"
cc dinput8.dll noinput.c "$tmp/libd3d9.a"
cc dsound.dll dsound.c "$tmp/libd3d9.a"
rm -r "$tmp"
ls -l "$out"/*.dll
