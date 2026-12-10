#!/usr/bin/env python3
"""Turn the page-side profiler's console output (pedtest.txt bit 32, see prof.h / pedgl.js) into tables.
Usage: profile.py LOG IMAGE.bin   (IMAGE.bin = unpacked game image from mod/unpack.py)"""
import re, struct, sys, bisect, collections
log, image = open(sys.argv[1], errors="replace").read(), open(sys.argv[2], "rb").read()
BASE, TEXT_END, FUNC_TABLE = 0x400000, 0xae4000, (0xae4000, 0xae9000)
mods = [(int(a, 16), int(b, 16), n) for a, b, n in re.findall(r"prof: module ([0-9a-f]+) ([0-9a-f]+) (\S+)", log)]
samples = collections.Counter()
for a, c in re.findall(r"\b([0-9a-f]{5,8}):(\d+)", "\n".join(l for l in log.splitlines() if "prof: " in l and "module" not in l)):
    samples[int(a, 16)] += int(c)
total = sum(samples.values())
def u32(va): return struct.unpack_from("<I", image, va - BASE)[0]
def cstr(va):
    o = va - BASE
    if not 0 <= o < len(image): return None
    s = image[o:image.find(b"\0", o)]
    return s.decode() if 0 < len(s) < 96 and all(32 < c < 127 for c in s) else None
names = {}
for a in range(FUNC_TABLE[0], FUNC_TABLE[1], 4):
    n = cstr(u32(a))
    if n and n.startswith("gml_"): names[u32(a + 4)] = n
# builtin runner functions: the registration calls are  push argc.. ; push offset func ; push offset "name" ; call
for m in re.finditer(rb"\x68(....)\x68(....)\xe8", image[0x1000:TEXT_END - BASE], re.S):
    f, s = struct.unpack("<II", m.group(1) + m.group(2))
    n = cstr(s)
    if n and BASE + 0x1000 <= f < TEXT_END and re.fullmatch(r"[a-z_0-9]+", n): names.setdefault(f, n)
# function starts: every target of a direct call, plus the named ones
starts = set(names)
text = image[0x1000:TEXT_END - BASE]
for m in re.finditer(rb"\xe8", text):
    o = m.start()
    if o + 5 <= len(text):
        t = BASE + 0x1000 + o + 5 + struct.unpack_from("<i", text, o + 1)[0]
        if BASE + 0x1000 <= t < TEXT_END: starts.add(t)
starts = sorted(starts)
bymod, byfn = collections.Counter(), collections.Counter()
for a, c in samples.items():
    for b, sz, n in mods:
        if b <= a < b + sz: break
    else: n = "outside listed modules (%x...)" % (a >> 20)
    bymod[n] += c
    if n == "ped.exe":
        if a < TEXT_END:
            f = starts[bisect.bisect_right(starts, a) - 1]; byfn[f] += c
        else: byfn[a & ~0xfff] += c
print("%d samples" % total)
for n, c in bymod.most_common(12): print("%5.1f%%  %s" % (100 * c / total, n))
print()
cum = 0
for f, c in byfn.most_common(int(sys.argv[3]) if len(sys.argv) > 3 else 45):
    cum += c; print("%5.1f%% %5.1f%%  %x  %s" % (100 * c / total, 100 * cum / total, f, names.get(f, "")))
