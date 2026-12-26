#!/usr/bin/env python3
"""Puts the new resources into the game: builds an exe with the same layout as v1.4 in which
the texture pages, the texture rectangles, the title and the visible strings are replaced.

    python mod/reskin/pack.py "Mario Editor.orig.exe" out.exe

The game data (GameMaker FORM blob) and the string constants live inside the UPX-compressed
image.  Everything is changed in place (same offsets, same sizes) and the image is compressed
again into the original slot, so the UPX stub, the code and mod/build.py's addresses all stay
valid, and "being reskinned by a vanilla exe" later is a plain copy of the same byte ranges.
Nothing of the original pages survives: the three PNGs are rebuilt from reskin/art/gen*/.
"""
import csv, io, lzma, os, struct, sys
import pefile
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
import unpack as U
from datawin import DataWin
import inventory

OUT = os.path.join(HERE, "..", "..", "reskin")
PAGE = 2048
LZ = [{"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": 1 << 26}]

def raw_image(path):
    """the UPX payload exactly as the stub's LZMA decoder produces it (call filter and
    relocations not yet undone) + the set of offsets the stub relocates afterwards"""
    pe = pefile.PE(path); img = pe.get_memory_mapped_image()
    comp = img[U.C_VA - U.IMAGEBASE: U.C_VA - U.IMAGEBASE + U.C_LEN]
    u = bytearray(lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=LZ).decompress(comp, max_length=U.U_LEN))
    assert len(u) == U.U_LEN
    p = U.IMPORTS_OFF
    while struct.unpack_from("<I", u, p)[0]:
        p += 8
        while True:
            f = u[p]; p += 1
            if f == 0: break
            if f & 0x80: p += 2
            else: p = u.index(b"\0", p) + 1
    p += 4; relocs = []; ebx = -4
    while True:
        a = u[p]; p += 1
        if a == 0: break
        if a > 0xef:
            a = ((a & 0xf) << 16) | struct.unpack_from("<H", u, p)[0]; p += 2
            if a == 0: a = struct.unpack_from("<I", u, p)[0]; p += 4
        ebx += a; relocs.append(ebx)
    sec = [s for s in pe.sections if s.Name.startswith(b"UPX1")][0]
    file_off = sec.PointerToRawData + (U.C_VA - U.IMAGEBASE - sec.VirtualAddress)
    return u, relocs, file_off

def iat_addresses(u):
    """{function name: VA of its import slot}, read from UPX's own import list in the payload"""
    out = {}; p = U.IMPORTS_OFF
    while struct.unpack_from("<I", u, p)[0]:
        slot = U.IMAGEBASE + 0x1000 + struct.unpack_from("<I", u, p + 4)[0]; p += 8
        while True:
            f = u[p]; p += 1
            if f == 0: break
            if f & 0x80: p += 2
            else:
                e = u.index(b"\0", p); out[bytes(u[p:e]).decode()] = slot; p = e + 1
            slot += 4
    return out

CODE_SPACE = 0x4000      # start of the .skin section: entry thunk, skin.c, its tables; the packed image follows
def build_skin_code(va, oep, iat, ranges, form_off, form_len, payload_off):
    """compiles skin.c to run at `va`; returns the bytes for the first CODE_SPACE of the section"""
    import subprocess, tempfile
    tmp = tempfile.mkdtemp()
    with open(os.path.join(tmp, "ranges.c"), "w") as f:
        f.write("const unsigned g_ranges[] = {%s 0, 0};\n" % "".join("%d,%d," % r for r in ranges))
    with open(os.path.join(tmp, "link.ld"), "w") as f:
        f.write("SECTIONS { . = 0x%x; .text : { *(.text*) } .rodata : { *(.rodata*) } .data : { *(.data*) }"
                " .bss : { *(.bss*) *(COMMON) } /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }\n" % (va + 0x10))
    need = ["GetCommandLineW", "CreateFileW", "ReadFile", "WriteFile", "CloseHandle", "GetModuleFileNameW", "GetModuleHandleW", "GetProcAddress"]
    assert iat["GetCommandLineW"] == 0x9dd22c      # CMDLINE_IAT in twoplayer.c
    defs = ["-DA_%s=0x%x" % (n, iat[n]) for n in need] + ["-DPAYLOAD_OFF=0x%x" % payload_off, "-DPAYLOAD_LEN=%d" % U.C_LEN,
            "-DIMAGE_LEN=%d" % U.U_LEN, "-DIMAGE_VA=0x%x" % (U.IMAGEBASE + 0x1000), "-DFORM_OFF=0x%x" % form_off, "-DFORM_LEN=%d" % (form_len - 8)]
    objs = []
    for src in (os.path.join(HERE, "skin.c"), os.path.join(tmp, "ranges.c")):
        o = os.path.join(tmp, os.path.basename(src) + ".o"); objs.append(o)
        subprocess.run(["clang", "--target=i686-unknown-linux-gnu", "-O2", "-ffreestanding", "-fno-builtin", "-fno-pic",
                        "-fno-stack-protector", "-fno-asynchronous-unwind-tables", "-mstackrealign", "-Wall", "-c", src, "-o", o] + defs, check=True)
    elf = os.path.join(tmp, "skin.elf"); binf = os.path.join(tmp, "skin.bin")
    subprocess.run(["ld.lld", "-m", "elf_i386", "-T", os.path.join(tmp, "link.ld"), "-static", "--no-pie", "-e", "0", "-o", elf] + objs, check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", elf, binf], check=True)
    lines = [l.split() for l in subprocess.run(["llvm-nm", "-S", elf], check=True, capture_output=True, text=True).stdout.splitlines()]
    syms = {l[-1]: int(l[0], 16) for l in lines if len(l) >= 3}
    blob = open(binf, "rb").read()
    end = max(int(l[0], 16) + (int(l[1], 16) if len(l) == 4 else 0) for l in lines if len(l) >= 3)
    assert end <= va + CODE_SPACE, "skin code too big: %#x" % (end - va)
    rel = lambda at, to: struct.pack("<i", to - (at + 4))
    thunk = b"\x60\xe8" + rel(va + 2, syms["skin_main"]) + b"\x61\xe9" + rel(va + 8, oep)   # pushad; call skin_main; popad; jmp OEP
    return (thunk.ljust(0x10, b"\x90") + blob).ljust(CODE_SPACE, b"\0")

class Touched:
    """remembers which byte ranges were changed, to prove none is filtered or relocated by the stub"""
    def __init__(self): self.r = []
    def add(self, a, n): self.r.append((a, a + n))
    def merged(self):
        out = []
        for a, b in sorted(self.r):
            if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], b)
            else: out.append([a, b])
        return [(a, b - a) for a, b in out]
    def check(self, relocs):
        import bisect
        rs = sorted(relocs)
        for a, b in self.r:
            assert a >= U.FILTER_LEN + 8, "change inside the call-filtered code"
            i = bisect.bisect_left(rs, a - 3)
            assert i == len(rs) or rs[i] >= b, "change overlaps a relocated pointer at %#x" % rs[i]

def trim(im):
    b = im.getchannel("A").getbbox()
    if not b: return im.crop((0, 0, 1, 1)), (0, 0)
    return im.crop(b), b[:2]

def pack_pages(items, npages):
    """shelf packer. items: list of (key, image). returns {key: (page, x, y)} and the pages"""
    pages = [Image.new("RGBA", (PAGE, PAGE), (0, 0, 0, 0)) for _ in range(npages)]
    shelves = [[] for _ in range(npages)]                    # per page: [y, height, x_cursor]
    used_h = [0] * npages; pos = {}
    for key, im in sorted(items, key=lambda t: (-t[1].height, -t[1].width)):
        w, h = im.width + 2, im.height + 2
        for pg in range(npages):
            spot = None
            for sh in shelves[pg]:
                if sh[1] >= h and sh[2] + w <= PAGE and sh[1] - h <= max(4, h // 4): spot = sh; break
            if not spot and used_h[pg] + h <= PAGE:
                spot = [used_h[pg], h, 0]; shelves[pg].append(spot); used_h[pg] += h
            if spot:
                x, y = spot[2], spot[0]; spot[2] += w
                pages[pg].paste(im, (x, y)); pos[key] = (pg, x, y); break
        else:
            raise SystemExit("texture pages are full")
    return pos, pages

def reskin_form(form, touched, base):
    dw = DataWin(bytes(form))
    slots = {}                                               # tpag offset -> image
    for s in dw.sprites:
        for i, f in enumerate(s["frames"]):
            im = Image.open(os.path.join(OUT, "art", "gen", f"{s['name']}_{i}.png")).convert("RGBA")
            assert im.size == tuple(f["bound"]), (s["name"], im.size, f["bound"])
            slots.setdefault(f["off"], im)
    whole = set()
    for b in dw.backgrounds:
        im = Image.open(os.path.join(OUT, "art", "gen_bg", b["name"] + ".png")).convert("RGBA")
        assert im.size == tuple(b["frame"]["bound"]), b["name"]
        slots.setdefault(b["frame"]["off"], im); whole.add(b["frame"]["off"])
    ntp = dw.u32(dw.chunks["TPAG"][0]); assert len(slots) == ntp, (len(slots), ntp)
    uniq, where = {}, {}
    for off, im in slots.items():
        t, (tx, ty) = (im, (0, 0)) if off in whole else trim(im)   # backgrounds tile, so they are never trimmed
        key = (t.size, t.tobytes()); uniq.setdefault(key, t); where[off] = (key, tx, ty, im.size)
    pos, pages = pack_pages(list(uniq.items()), len(dw.textures))
    for off, (key, tx, ty, bound) in where.items():
        pg, x, y = pos[key]; w, h = uniq[key].size
        struct.pack_into("<11H", form, off, x, y, w, h, tx, ty, w, h, bound[0], bound[1], pg); touched.add(base + off, 22)
    if "tpag" in os.environ.get("RESKIN_SKIP", ""): form[:] = bytes(dw.d)
    for i, t in enumerate(dw.textures):
        if "png" in os.environ.get("RESKIN_SKIP", ""): break
        buf = io.BytesIO(); pages[i].save(buf, "PNG", optimize=True)
        png = buf.getvalue(); assert len(png) <= t["png_len"], "page %d: %d > %d bytes" % (i, len(png), t["png_len"])
        form[t["png_off"]: t["png_off"] + t["png_len"]] = png + b"\0" * (t["png_len"] - len(png)); touched.add(base + t["png_off"], t["png_len"])
        pages[i].save(os.path.join(OUT, "preview", f"texture_page_{i}.png"))
        print("page %d: %d unique images, png %d of %d bytes" % (i, sum(1 for v in pos.values() if v[0] == i), len(png), t["png_len"]))
    print("frames %d -> unique images %d" % (len(slots), len(uniq)))
    # sounds that have a replacement in reskin/audio are loaded from mod/build.py's .meaudio section;
    # their original recordings are wiped here so they do not ship inside the exe
    left = []
    for snd in dw.sounds:
        o, n = dw.audio[snd["audio"]]
        if any(os.path.exists(os.path.join(OUT, "audio", snd["name"] + e)) for e in (".ogg", ".wav")):
            form[o: o + n] = b"\0" * n; touched.add(base + o, n)
            touched.add(base + snd["off"] + 4, 4)          # its flags: build.py's loader may change them (Ogg decoded at start -> WAV)
        else: left.append(snd["name"])
    touched.add(base + dw.chunks["AUDO"][0], 4 + 4 * len(dw.audio))    # pointer list (repointed at run time by build.py's loader)
    print("original sounds still inside:", len(left), " ".join(left[:12]) + (" ..." if len(left) > 12 else ""))
    # title: the window caption is replaced in place; the internal name (save folder) is pointed at it too
    title = [r for r in csv.DictReader(open(os.path.join(OUT, "strings.tsv")), delimiter="\t") if r["category"].startswith("window title")]
    cap = next(r for r in title if r["original"] == "Mario Editor"); new = cap["replacement"].encode()
    so = next(o for o, s in dw.strings if s == "Mario Editor"); assert len(new) <= 12
    form[so: so + 13] = new + b"\0" * (13 - len(new)); struct.pack_into("<I", form, so - 4, len(new)); touched.add(base + so - 4, 17)
    g = dw.chunks["GEN8"][0]
    for field in (() if "name" in os.environ.get("RESKIN_SKIP", "") else (4, 0x28)):
        assert dw.s(dw.u32(g + field)) == "MarioEditor"; struct.pack_into("<I", form, g + field, so); touched.add(base + g + field, 4)

def rename_strings(u, touched, keys=False):
    """string constants of the game code. keys=False leaves alone the names that are stored in
    level files (those change together with the save/load translation)"""
    lo, hi = inventory.STR_LO - 0x1000, inventory.STR_HI - 0x1000; n = 0
    for r in csv.DictReader(open(os.path.join(OUT, "strings.tsv")), delimiter="\t"):
        if r["status"] != "RENAME" or r["category"].startswith("window title"): continue
        if r["level_key"] and not keys: continue
        old = r["original"].replace("\\n", "\n").encode(); new = r["replacement"].replace("\\n", "\n").encode()
        assert len(new) <= len(old), r
        p = lo
        while True:
            p = u.find(b"\0" + old + b"\0", p, hi)
            if p < 0: break
            u[p + 1: p + 1 + len(old)] = new + b"\0" * (len(old) - len(new)); touched.add(p + 1, len(old)); n += 1; p += 1
    print("string constants replaced:", n)

def icon_art(size):
    """the program's icon: our ghast on the night-blue of the backdrops, in whole-number scale"""
    fig = Image.open(os.path.join(OUT, "art", "gen", "spr_mario_big_walk_0.png")).convert("RGBA")
    box = fig.getbbox(); fig = fig.crop(box)
    k = max(1, min(size // fig.size[0], (size - max(2, size // 8)) // fig.size[1]))
    if k * fig.size[1] > size: fig = fig.crop((0, 0, fig.size[0], size))          # 16 px: head and shoulders
    fig = fig.resize((fig.size[0] * k, fig.size[1] * k), Image.NEAREST)
    im = Image.new("RGBA", (size, size), (22, 28, 58, 255))
    im.alpha_composite(fig, ((size - fig.size[0]) // 2, max(0, size - fig.size[1] - max(1, size // 16))))
    return im

def replace_icons(data):
    """every size of the exe's icon, rewritten in place in the format and byte length it already has"""
    pe = pefile.PE(data=bytes(data)); n = 0
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if t.id != pefile.RESOURCE_TYPE["RT_ICON"]: continue
        for e in t.directory.entries:
            d = e.directory.entries[0].data.struct; off = pe.get_offset_from_rva(d.OffsetToData); old = bytes(data[off: off + d.Size])
            if old[:4] == b"\x89PNG":
                w = struct.unpack_from(">I", old, 16)[0]; buf = io.BytesIO(); icon_art(w).save(buf, "PNG", optimize=True); new = buf.getvalue()
                assert len(new) <= len(old), "icon PNG grew"; new += b"\0" * (len(old) - len(new))
            else:
                hs, w, h2, planes, bpp = struct.unpack_from("<IiiHH", old); im = icon_art(w); rows = []
                if bpp == 32:
                    pal = b""; px = im.load()
                    for y in range(w - 1, -1, -1): rows.append(b"".join(bytes((px[x, y][2], px[x, y][1], px[x, y][0], px[x, y][3])) for x in range(w)))
                else:
                    q = im.convert("RGB").quantize(1 << bpp, method=Image.Quantize.MEDIANCUT); pp = q.getpalette()[: 3 << bpp]; pp += [0] * ((3 << bpp) - len(pp))
                    pal = b"".join(bytes((pp[3 * k + 2], pp[3 * k + 1], pp[3 * k], 0)) for k in range(1 << bpp)); px = q.load()
                    for y in range(w - 1, -1, -1):
                        if bpp == 8: r = bytes(px[x, y] for x in range(w))
                        else: r = bytes((px[x, y] << 4) | (px[x + 1, y] if x + 1 < w else 0) for x in range(0, w, 2))
                        rows.append(r + b"\0" * (-len(r) % 4))
                mask = b"\0" * (((w + 31) // 32 * 4) * w)                          # fully opaque
                new = old[:40] + pal + b"".join(rows) + mask
                assert len(new) == len(old), ("icon layout", w, bpp, len(new), len(old))
            data[off: off + d.Size] = new; n += 1
    print("icon images replaced:", n)

def main(src, dst, keys=False):
    u, relocs, file_off = raw_image(src)
    fo = u.index(b"FORM"); 
    while u[fo + 8: fo + 12] != b"GEN8": fo = u.index(b"FORM", fo + 1)
    n = struct.unpack_from("<I", u, fo + 4)[0] + 8
    form = bytearray(u[fo: fo + n]); touched = Touched()
    reskin_form(form, touched, fo); u[fo: fo + n] = form
    rename_strings(u, touched, keys)
    touched.check(relocs)
    comp = lzma.compress(bytes(u), format=lzma.FORMAT_RAW, filters=[dict(LZ[0], preset=9)])
    print("compressed image: %d bytes (was %d)" % (len(comp), U.C_LEN))
    data = bytearray(open(src, "rb").read())
    replace_icons(data)
    # UPX unpacks in place: the packed bytes sit at the top of the region they unpack into and the
    # write position must never catch up with the read position.  That only holds for the stream
    # UPX itself made, so the new stream goes into a section of its own (".skin") after the image
    # and the stub's source pointer, its source->destination offset and its length are repointed.
    # The old slot is blanked: no byte of the original payload stays in the file.
    data[file_off - 2: file_off + U.C_LEN] = b"\0" * (U.C_LEN + 2)
    pe = pefile.PE(data=bytes(data)); last = pe.sections[-1]
    nsec = pe.FILE_HEADER.NumberOfSections; tab = last.get_file_offset() + 40
    assert tab + 40 <= min(x.PointerToRawData for x in pe.sections if x.SizeOfRawData), "no room for a section header"
    rva = (last.VirtualAddress + last.Misc_VirtualSize + 0xfff) & ~0xfff
    va = U.IMAGEBASE + rva
    # the loader that build.py appended ends in `popfd; popal; jmp OEP`; that jump now goes through skin.c
    OEP = 0x75adce; mp = [x for x in pe.sections if x.Name.startswith(b".mepatch")]
    code = b"\0" * CODE_SPACE
    if mp:
        a, b = mp[0].PointerToRawData, mp[0].PointerToRawData + mp[0].SizeOfRawData
        i = data.find(b"\x9d\x61\xe9", a, b); assert i >= 0
        jva = U.IMAGEBASE + mp[0].VirtualAddress + (i - a) + 2
        assert jva + 5 + struct.unpack_from("<i", data, i + 3)[0] == OEP, "loader does not end in jmp OEP"
        code = build_skin_code(va, OEP, iat_addresses(u), touched.merged(), fo, n, file_off)
        struct.pack_into("<i", data, i + 3, va - (jva + 5))
    blob = code + b"\x1a\x03" + comp; raw = (len(blob) + 0x1ff) & ~0x1ff; fpos = (len(data) + 0x1ff) & ~0x1ff
    data += b"\0" * (fpos - len(data)) + blob + b"\0" * (raw - len(blob))
    data[tab: tab + 40] = struct.pack("<8sIIIIIIHHI", b".skin", (len(blob) + 0xfff) & ~0xfff, rva, raw, fpos, 0, 0, 0, 0, 0xe0000060)
    struct.pack_into("<H", data, pe.FILE_HEADER.get_file_offset() + 2, nsec + 1)
    struct.pack_into("<I", data, pe.OPTIONAL_HEADER.get_file_offset() + 56, rva + ((len(blob) + 0xfff) & ~0xfff))
    stub = pe.get_offset_from_rva(0x1397110)
    assert data[stub: stub + 6] == bytes.fromhex("60be00b0dc00") and data[stub + 0x2a: stub + 0x2b] == b"\x68"
    src_va = va + CODE_SPACE
    struct.pack_into("<I", data, stub + 2, src_va)                           # mov esi, packed data
    struct.pack_into("<i", data, stub + 8, U.IMAGEBASE + 0x1000 - src_va)    # lea edi, [esi + (image - packed)]
    struct.pack_into("<I", data, stub + 0x2b, len(comp))                     # push packed length
    open(dst, "wb").write(data)

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], "--keys" in sys.argv)
