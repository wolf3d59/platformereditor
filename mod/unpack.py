#!/usr/bin/env python3
"""
Unpacks Mario Editor v1.4's UPX (LZMA, E8 call filter) image in memory, replicating its stub:
LZMA decode into the image at 0x401000, undo the call filter, apply UPX's relocation list and
resolve its import table. Returns a flat memory image (index = VA - 0x400000) used by build.py
to verify patch sites and read the original YYC function table.

Usage as a script:  python unpack.py <Mario Editor.exe> <image.bin>
"""
import lzma, struct, sys
import pefile

IMAGEBASE = 0x400000
C_VA, C_LEN, U_LEN = 0xdcb000 + 2, 0x9cc108, 0x1395e25   # compressed data (after 2-byte header), sizes
FILTER_LEN, FILTER_CTO = 0x56f983, 0x6b
IMPORTS_OFF, IMAGE_END = 0x1373000, 0x13ba000

def unpack(path):
    pe = pefile.PE(path)
    img = bytearray(pe.get_memory_mapped_image())
    img += b"\0" * (IMAGE_END - len(img))
    comp = bytes(img[C_VA - IMAGEBASE: C_VA - IMAGEBASE + C_LEN])
    d = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        {"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": 1 << 26}])
    u = bytearray(d.decompress(comp, max_length=U_LEN))
    assert len(u) == U_LEN, "unexpected exe (decompressed size differs)"
    # undo the E8 call filter exactly like the stub (repne scasb loop)
    ecx, edi = FILTER_LEN, 0
    while True:
        found = False
        while ecx:
            b = u[edi]; edi += 1; ecx -= 1
            if b == 0xE8: found = True; break
        if not found: break
        if u[edi] != FILTER_CTO: continue
        val = (u[edi + 1] << 16) | (u[edi + 2] << 8) | u[edi + 3]
        u[edi:edi + 4] = struct.pack("<I", (val - edi) & 0xffffffff); edi += 4
    # skip the UPX import table to reach the relocation list
    p = IMPORTS_OFF
    while struct.unpack_from("<I", u, p)[0]:
        p += 8
        while True:
            f = u[p]; p += 1
            if f == 0: break
            if f & 0x80: p += 2
            else: p = u.index(b"\0", p) + 1
    p += 4
    ebx = -4
    while True:
        a = u[p]; p += 1
        if a == 0: break
        if a > 0xef:
            a = ((a & 0xf) << 16) | struct.unpack_from("<H", u, p)[0]; p += 2
            if a == 0: a = struct.unpack_from("<I", u, p)[0]; p += 4
        ebx += a
        v = struct.unpack_from(">I", u, ebx)[0]
        struct.pack_into("<I", u, ebx, (v + IMAGEBASE + 0x1000) & 0xffffffff)
    img[0x1000:0x1000 + U_LEN] = u
    return bytes(img)

if __name__ == "__main__":
    open(sys.argv[2], "wb").write(unpack(sys.argv[1]))
