#!/usr/bin/env python3
"""Reader for the GameMaker: Studio 1.4 data file (FORM...) embedded in Mario Editor v1.4.

The exe is UPX-packed; unpack.py gives the memory image and the FORM blob sits inside it.
    from datawin import load;  dw = load("Mario Editor.orig.exe")
    dw.sprites, dw.backgrounds, dw.sounds, dw.fonts, dw.objects, dw.rooms, dw.strings, dw.textures
All pointers inside the blob are offsets from the start of FORM.
"""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

class DataWin:
    def __init__(self, blob, image_off=None):
        self.d = blob; self.image_off = image_off
        assert blob[:4] == b"FORM"
        self.chunks = {}
        p, end = 8, 8 + self.u32(4)
        while p < end:
            name = blob[p:p+4].decode(); size = self.u32(p+4)
            self.chunks[name] = (p + 8, size); p += 8 + size
        self._parse()

    def u32(self, o): return struct.unpack_from("<I", self.d, o)[0]
    def i32(self, o): return struct.unpack_from("<i", self.d, o)[0]
    def u16(self, o): return struct.unpack_from("<H", self.d, o)[0]
    def f32(self, o): return struct.unpack_from("<f", self.d, o)[0]
    def s(self, o):
        """string referenced by pointer o (points at the chars; length u32 precedes)"""
        if o == 0: return None
        n = self.u32(o - 4); return self.d[o:o+n].decode("utf-8", "replace")
    def plist(self, o):
        n = self.u32(o); return [self.u32(o + 4 + 4*i) for i in range(n)]
    def clist(self, name):
        return self.plist(self.chunks[name][0]) if name in self.chunks else []

    def tpag(self, o):
        sx, sy, sw, sh, tx, ty, tw, th, bw, bh, tex = struct.unpack_from("<11H", self.d, o)
        return dict(off=o, src=(sx, sy, sw, sh), tgt=(tx, ty, tw, th), bound=(bw, bh), tex=tex)

    def _parse(self):
        d = self
        g = self.chunks["GEN8"][0]
        self.gen = dict(filename=d.s(d.u32(g+4)), config=d.s(d.u32(g+8)), name=d.s(d.u32(g+0x28)),
                        display_name=d.s(d.u32(g+0x64)), bytecode=self.d[g+1],
                        window=(d.u32(g+0x3c), d.u32(g+0x40)))
        self.strings = []
        for o in self.clist("STRG"):
            n = d.u32(o); self.strings.append((o + 4, self.d[o+4:o+4+n].decode("utf-8", "replace")))
        self.textures = []
        for o in self.clist("TXTR"):
            po = d.u32(o + 4); self.textures.append(dict(off=o, png_off=po))
        offs = sorted(t["png_off"] for t in self.textures) + [self.chunks["TXTR"][0] + self.chunks["TXTR"][1]]
        for t in self.textures:
            t["png_len"] = offs[offs.index(t["png_off"]) + 1] - t["png_off"]
        self.sprites = []
        for i, o in enumerate(self.clist("SPRT")):
            w, h, ml, mr, mb, mt, transp, smooth, preload, bbmode, sepmask, ox, oy = struct.unpack_from("<13i", self.d, o + 4)
            n = d.u32(o + 56)
            frames = [self.tpag(d.u32(o + 60 + 4*k)) for k in range(n)]
            self.sprites.append(dict(index=i, off=o, name=d.s(d.u32(o)), size=(w, h), origin=(ox, oy),
                                     bbox=(ml, mt, mr, mb), frames=frames))
        self.backgrounds = []
        for i, o in enumerate(self.clist("BGND")):
            self.backgrounds.append(dict(index=i, off=o, name=d.s(d.u32(o)), frame=self.tpag(d.u32(o + 16))))
        self.audio = []
        for o in self.clist("AUDO"):
            self.audio.append((o + 4, d.u32(o)))
        self.sounds = []
        for i, o in enumerate(self.clist("SOND")):
            name, flags, typ, fil, unk, vol, pitch, grp, aid = struct.unpack_from("<IIIIIffii", self.d, o)
            self.sounds.append(dict(index=i, off=o, name=d.s(name), flags=flags, type=d.s(typ), file=d.s(fil),
                                    volume=vol, pitch=pitch, group=grp, audio=aid))
        self.fonts = []
        for i, o in enumerate(self.clist("FONT")):
            name, disp, size, bold, ital = struct.unpack_from("<IIIII", self.d, o)
            first = d.u16(o + 20); last = d.u32(o + 24); tp = d.u32(o + 28)
            gl = self.plist(o + 40)
            glyphs = [struct.unpack_from("<7H", self.d, g) for g in gl]   # ch x y w h shift offset
            self.fonts.append(dict(index=i, off=o, name=d.s(name), display=d.s(disp), size=size,
                                   range=(first, last), frame=self.tpag(tp), glyphs=glyphs))
        self.objects = []
        for i, o in enumerate(self.clist("OBJT")):
            self.objects.append(dict(index=i, off=o, name=d.s(d.u32(o)), sprite=d.i32(o + 4),
                                     visible=d.u32(o + 8), parent=d.i32(o + 24), mask=d.i32(o + 28)))
        self.rooms = []
        for i, o in enumerate(self.clist("ROOM")):
            self.rooms.append(dict(index=i, off=o, name=d.s(d.u32(o)), caption=d.s(d.u32(o + 4)),
                                   size=(d.u32(o + 8), d.u32(o + 12))))
        self.scripts = [d.s(d.u32(o)) for o in self.clist("SCPT")]
        self.shaders = [d.s(d.u32(o)) for o in self.clist("SHDR")]
        self.paths = [d.s(d.u32(o)) for o in self.clist("PATH")]
        self.timelines = [d.s(d.u32(o)) for o in self.clist("TMLN")]

    def texture_png(self, i):
        t = self.textures[i]; return self.d[t["png_off"]: t["png_off"] + t["png_len"]]

def find_form(img):
    p = 0
    while True:
        p = img.index(b"FORM", p)
        if img[p+8:p+12] == b"GEN8": return p
        p += 1

def load(path):
    """path: the game exe (UPX-packed or not) or a bare data.win"""
    raw = open(path, "rb").read()
    if raw[:4] == b"FORM": return DataWin(raw, 0)
    from unpack import unpack
    img = unpack(path); p = find_form(img)
    n = struct.unpack_from("<I", img, p + 4)[0]
    return DataWin(bytes(img[p:p + 8 + n]), p)

if __name__ == "__main__":
    dw = load(sys.argv[1])
    print(dw.gen)
    for k, (o, n) in dw.chunks.items(): print(k, hex(o), n)
    for k in "sprites backgrounds sounds fonts objects rooms scripts shaders paths timelines strings textures audio".split():
        print(k, len(getattr(dw, k)))
