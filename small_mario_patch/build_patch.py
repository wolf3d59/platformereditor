#!/usr/bin/env python3
"""
Small-Mario-at-1-health patch for Mario Editor v1.4 (Hello Fangaming; GMS 1.4 YYC build, UPX-packed).

Behaviour (temporary fix until the author ships a real one):
  * While the game's `health` is <= 1 (one hit left) Mario uses spr_smallmask (10x16) instead
    of spr_bigmask (10x27), so he fits through 1-block-high gaps. At health 2-3 he is normal
    size; healing (checkpoint flag, mushroom, power-up...) restores full height automatically
    because everything keys off `health`. Same rule for obj_slider (slope slide) and
    obj_goalmario. (The engine's leftover "powerup == 0 -> small mask" case is kept.)
  * There is no small-Mario art in the game, so at health <= 1 the current sprite is drawn
    squashed to 50% height with the feet kept in place (obj_mario, obj_warpmario,
    obj_doormario, obj_goalmario).

How: the packed exe is left intact except for
  1. a new PE section ".mepatch" holding a loader + hook code (position independent),
  2. the UPX stub's final `jmp OEP` retargeted to that loader,
  3. header fields (NumberOfSections, SizeOfImage, CheckSum).
The loader runs after UPX has unpacked the game in memory, writes 7 small patches into the
unpacked code, then jumps to the original entry point. Restore the original exe to undo.

Usage:  python build_patch.py <original Mario Editor.exe> <output.exe>
Needs:  pip install pefile keystone-engine
"""
import struct, sys
import pefile, keystone

IMAGEBASE   = 0x400000
OEP         = 0x75adce          # original entry point (VA) the UPX stub jumps to
STUB_JMP_VA = 0x1797cd8         # `jmp OEP` at the end of the UPX stub
SEC_RVA     = 0x13ba000         # new section right after .rsrc
SEC_VA      = IMAGEBASE + SEC_RVA
SEC_SIZE    = 0x1000

# --- addresses inside the unpacked game (VA, preferred base) ---
G_HEALTH    = 0x14aa340         # double: the runner's global `health` (HUD ring, 3 = full)
G_GLOBAL    = 0x149b000         # CInstance* of the `global` object
VAR_POWERUP = 0x1e              # YYC slot of global.powerup
REAL_RVALUE = 0x770220          # double REAL_RValue(RValue*)   (cdecl, result in st0)
DRAW_SPRITE_EXT = 0x7afd50      # draw_sprite_ext(inst, spr, sub, x, y, xs, ys, rot, col, alpha)
DRAW_SPRITE     = 0x7afc60      # draw_sprite(inst, spr, sub, x, y)
VAR_GET     = 0x791a70          # Variable_GetValue_Direct(inst, id, arrIdx, RValue*)
VAR_SET     = 0x791ad0          # Variable_SetValue_Direct(inst, id, arrIdx, RValue*)
ID_Y        = 0xae36a4          # cell holding builtin id of `y`
ID_YSCALE   = 0xae374c          # cell holding builtin id of `image_yscale`

# (sprite height - y origin) for sprite indices 0..399 = distance from y to the feet.
# Mario sprites are 32 except a few power-up poses (33/34) and rock roll (22). Others -> 32.
NSPR = 400
SPRH = bytes.fromhex(
    "2020202020202020202020202020202020202020202020202020202020202020202020202020202020202020202020202120"
    "2120202020202120202020202020212021202020202021202020202020202020202020202020202020202020202020202020"
    "2020202020202020202020202020202020202020202020202020202020202020202020202020202020202020202020202020"
    "2020202020202020202020202020202020202020202020202020212020202020202020212020202020202020202020202020"
    "2020202020202120202020202020202020202020202020202020202020202020202020202020202020202020202020202020"
    "2020202020202020202020202020202020202020202020202020212020202120202020202020202020202020202020202020"
    "2020202020202020202020202020202020162020202020202020202020202020202020202020202020202020202020202020"
    "2020202020202020202120202020202020202020202120202020212020202221222020202010101018102010101010101010")
assert len(SPRH) == NSPR

# --- layout of the new section ---
A_LOADER = SEC_VA + 0x000
A_GD     = SEC_VA + 0x080       # get-delta helper: edx = actual_base - preferred_base
A_CMP    = SEC_VA + 0x0a0       # flags: CF=0 <=> small (health<=1 or powerup==0); xmm0 = powerup
A_SMALL  = SEC_VA + 0x100       # eax = small ? 1 : 0
A_EXT    = SEC_VA + 0x1c0       # replaces call draw_sprite_ext in Mario draw events
A_DS     = SEC_VA + 0x240       # replaces call draw_sprite in obj_doormario draw
A_GOAL   = SEC_VA + 0x2c0       # replaces mask_index=spr_smallmask set in obj_goalmario Create
A_CONST  = SEC_VA + 0x400
D15, D16, F05 = A_CONST, A_CONST + 8, A_CONST + 16
A_TABLE  = SEC_VA + 0x500
A_SPRH   = SEC_VA + 0x600
A_NOTE   = SEC_VA + 0xe00

ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
def asm(src, addr):
    enc, _ = ks.asm(src, addr)
    return bytes(enc)

code = {}
code[A_LOADER] = asm(f"""
    pushal
    pushfd
    cld
    call {A_GD:#x}
    lea esi, [edx + {A_TABLE:#x}]
next:
    lodsd
    test eax, eax
    jz done
    lea edi, [eax + edx]
    lodsd
    mov ecx, eax
    rep movsb
    jmp next
done:
    popfd
    popal
    jmp {OEP:#x}
""", A_LOADER)

# call +0 / pop edx / sub edx, <expected addr of pop> / ret
code[A_GD] = b"\xe8\x00\x00\x00\x00\x5a\x81\xea" + struct.pack("<I", A_GD + 5) + b"\xc3"

# Used in place of the engine's `if (global.powerup == 0)` mask checks (xmm0 holds powerup).
code[A_CMP] = asm(f"""
    push edx
    call {A_GD:#x}
    xorps xmm1, xmm1
    ucomisd xmm0, xmm1
    jp health
    jne health
    pop edx
    clc
    ret
health:
    movsd xmm1, qword ptr [edx + {D15:#x}]
    ucomisd xmm1, qword ptr [edx + {G_HEALTH:#x}]
    pop edx
    ret
""", A_CMP)

code[A_SMALL] = asm(f"""
    call {A_GD:#x}
    movsd xmm2, qword ptr [edx + {D15:#x}]
    ucomisd xmm2, qword ptr [edx + {G_HEALTH:#x}]
    jae yes
    mov ecx, dword ptr [edx + {G_GLOBAL:#x}]
    test ecx, ecx
    jz no
    mov eax, dword ptr [ecx + 4]
    test eax, eax
    jz slow
    add eax, {VAR_POWERUP * 16:#x}
    jmp have
slow:
    mov eax, dword ptr [ecx]
    push {VAR_POWERUP:#x}
    call dword ptr [eax + 4]
have:
    test eax, eax
    jz no
    mov ecx, dword ptr [eax + 0xc]
    and ecx, 0xffffff
    jnz conv
    movsd xmm1, qword ptr [eax]
    jmp cmpit
conv:
    cmp ecx, 0xd
    ja no
    mov edx, 0x2481
    bt edx, ecx
    jae no
    push eax
    call {REAL_RVALUE:#x}
    add esp, 4
    sub esp, 8
    fstp qword ptr [esp]
    movsd xmm1, qword ptr [esp]
    add esp, 8
cmpit:
    xorps xmm2, xmm2
    ucomisd xmm1, xmm2
    jp no
    jne no
yes:
    mov eax, 1
    ret
no:
    xor eax, eax
    ret
""", A_SMALL)

# draw_sprite_ext args at [esp+4..]: inst, spr, sub, x, y(+0x14), xs, ys(+0x1c), rot, col, alpha
code[A_EXT] = asm(f"""
    call {A_SMALL:#x}
    test eax, eax
    jz go
    call {A_GD:#x}
    mov eax, dword ptr [esp + 8]
    mov ecx, 32
    cmp eax, {NSPR}
    jae deflt
    movzx ecx, byte ptr [edx + eax + {A_SPRH:#x}]
deflt:
    cvtsi2ss xmm1, ecx
    movss xmm0, dword ptr [esp + 0x1c]
    mulss xmm0, dword ptr [edx + {F05:#x}]
    movss dword ptr [esp + 0x1c], xmm0
    mulss xmm1, xmm0
    addss xmm1, dword ptr [esp + 0x14]
    movss dword ptr [esp + 0x14], xmm1
go:
    jmp {DRAW_SPRITE_EXT:#x}
""", A_EXT)

# draw_sprite args at [esp+4..]: inst, spr, sub, x, y(+0x14)  -> redirected to draw_sprite_ext
code[A_DS] = asm(f"""
    call {A_SMALL:#x}
    test eax, eax
    jnz small
    jmp {DRAW_SPRITE:#x}
small:
    call {A_GD:#x}
    mov eax, dword ptr [esp + 8]
    mov ecx, 32
    cmp eax, {NSPR}
    jae deflt
    movzx ecx, byte ptr [edx + eax + {A_SPRH:#x}]
deflt:
    cvtsi2ss xmm0, ecx
    mulss xmm0, dword ptr [edx + {F05:#x}]
    addss xmm0, dword ptr [esp + 0x14]
    push 0x3f800000
    push 0xffffff
    push 0
    push 0x3f000000
    push 0x3f800000
    sub esp, 4
    movss dword ptr [esp], xmm0
    push dword ptr [esp + 0x28]
    push dword ptr [esp + 0x28]
    push dword ptr [esp + 0x28]
    push dword ptr [esp + 0x28]
    call {DRAW_SPRITE_EXT:#x}
    add esp, 0x28
    ret
""", A_DS)

# obj_goalmario has no Draw event: after `mask_index = spr_smallmask` also set
# image_yscale = 0.5 and y += 16 (sprite and mask scale together, feet stay put).
code[A_GOAL] = asm(f"""
    push dword ptr [esp + 0x10]
    push dword ptr [esp + 0x10]
    push dword ptr [esp + 0x10]
    push dword ptr [esp + 0x10]
    call {VAR_SET:#x}
    add esp, 0x10
    push ebx
    push esi
    mov ebx, dword ptr [esp + 0xc]
    call {A_GD:#x}
    mov esi, edx
    sub esp, 0x20
    xor eax, eax
    mov dword ptr [esp + 0x10], eax
    mov dword ptr [esp + 0x14], eax
    mov dword ptr [esp + 0x18], eax
    mov dword ptr [esp + 0x1c], eax
    lea eax, [esp + 0x10]
    mov dword ptr [esp + 0xc], eax
    mov dword ptr [esp + 8], 0x80000000
    mov eax, dword ptr [esi + {ID_Y:#x}]
    mov dword ptr [esp + 4], eax
    mov dword ptr [esp], ebx
    call {VAR_GET:#x}
    test dword ptr [esp + 0x1c], 0xffffff
    jnz scale
    movsd xmm0, qword ptr [esp + 0x10]
    addsd xmm0, qword ptr [esi + {D16:#x}]
    movsd qword ptr [esp + 0x10], xmm0
    lea eax, [esp + 0x10]
    mov dword ptr [esp + 0xc], eax
    mov dword ptr [esp + 8], 0x80000000
    mov eax, dword ptr [esi + {ID_Y:#x}]
    mov dword ptr [esp + 4], eax
    mov dword ptr [esp], ebx
    call {VAR_SET:#x}
scale:
    mov dword ptr [esp + 0x10], 0
    mov dword ptr [esp + 0x14], 0x3fe00000
    mov dword ptr [esp + 0x18], 0
    mov dword ptr [esp + 0x1c], 0
    lea eax, [esp + 0x10]
    mov dword ptr [esp + 0xc], eax
    mov dword ptr [esp + 8], 0x80000000
    mov eax, dword ptr [esi + {ID_YSCALE:#x}]
    mov dword ptr [esp + 4], eax
    mov dword ptr [esp], ebx
    call {VAR_SET:#x}
    add esp, 0x20
    pop esi
    pop ebx
    ret
""", A_GOAL)

code[A_CONST] = struct.pack("<ddf", 1.5, 16.0, 0.5)
code[A_SPRH] = SPRH

# --- in-memory patches applied by the loader: (VA, original bytes or None, new bytes) ---
def nopfill(b, n):
    assert len(b) <= n, (len(b), n)
    return b + b"\x90" * (n - len(b))

PATCHES = [
    # obj_mario End Step, line 14: `if (global.powerup == 0) mask=small else big`
    (0x47b87a, "0f57c9660f2ec87608660f5705a0009e00f20f100d48684401660f2ec80f83ba000000",
     nopfill(asm(f"call {A_CMP:#x}; jae 0x47b957", 0x47b87a), 35)),
    # obj_slider Step: same mask choice while sliding
    (0x642284, "0f57c9660f2ec87608660f5705a0009e00f20f100d48684401660f2ec8736a",
     nopfill(asm(f"call {A_CMP:#x}; jae 0x64230d", 0x642284), 31)),
    # obj_goalmario Create: `if (global.powerup == 0) mask_index = spr_smallmask`
    (0x633bf0, "0f57c9660f2ec87608660f5705a0009e00f20f100d48684401660f2ec8726d",
     nopfill(asm(f"call {A_CMP:#x}; jb 0x633c7c", 0x633bf0), 31)),
    # obj_mario Draw: draw_sprite_ext(...) -> hook (squash)
    (0x498e72, "e8d96e3100", asm(f"call {A_EXT:#x}", 0x498e72)),
    # obj_warpmario Draw: draw_sprite_ext(...) -> hook (squash)
    (0x49d9dd, "e86e233100", asm(f"call {A_EXT:#x}", 0x49d9dd)),
    # obj_doormario Draw: draw_sprite(sprite_index, 2, x, y) -> hook (squash)
    (0x638045, "e8167c1700", asm(f"call {A_DS:#x}", 0x638045)),
    # obj_goalmario Create: after mask_index=spr_smallmask also y+=16, image_yscale=0.5
    (0x633c77, "e854de1500", asm(f"call {A_GOAL:#x}", 0x633c77)),
]

def build_table():
    t = b""
    for va, _, new in PATCHES:
        t += struct.pack("<II", va, len(new)) + new
    return t + b"\0\0\0\0"

code[A_TABLE] = build_table()
code[A_NOTE] = (b"Mario Editor 1.4 patch: small collision mask + 50% squashed sprite while "
                b"health<=1 (one hit left). Temporary fix; restore the original exe to undo.\0")

def build_section():
    sec = bytearray(SEC_SIZE)
    spans = sorted((a - SEC_VA, len(b)) for a, b in code.items())
    for (o1, l1), (o2, _) in zip(spans, spans[1:]):
        assert o1 + l1 <= o2, f"chunk at +{o1:#x} ({l1:#x} bytes) overlaps +{o2:#x}"
    for a, b in code.items():
        o = a - SEC_VA
        assert o + len(b) <= SEC_SIZE
        sec[o:o + len(b)] = b
    return bytes(sec)

def expected_originals(unpacked_image):
    """Check the bytes we overwrite are what we analysed (unpacked image = flat dump from 0x400000)."""
    for va, orig, new in PATCHES:
        cur = unpacked_image[va - IMAGEBASE: va - IMAGEBASE + len(new)]
        want = bytes.fromhex(orig)[:len(new)]
        assert cur == want, f"{va:#x}: {cur.hex()} != {want.hex()}"

def main(src, dst):
    data = bytearray(open(src, "rb").read())
    pe = pefile.PE(data=bytes(data))
    assert pe.FILE_HEADER.NumberOfSections == 3, "already patched or unexpected exe"
    assert [s.Name.rstrip(b"\0") for s in pe.sections] == [b"UPX0", b"UPX1", b".rsrc"]
    assert pe.OPTIONAL_HEADER.SizeOfImage == SEC_RVA
    # retarget UPX stub's final jump
    upx1 = pe.sections[1]
    off = STUB_JMP_VA - IMAGEBASE - upx1.VirtualAddress + upx1.PointerToRawData
    assert data[off] == 0xE9
    assert (STUB_JMP_VA + 5 + struct.unpack_from("<i", data, off + 1)[0]) & 0xffffffff == OEP
    struct.pack_into("<i", data, off + 1, A_LOADER - (STUB_JMP_VA + 5))
    # append section
    raw_ptr = len(data)
    assert raw_ptr % pe.OPTIONAL_HEADER.FileAlignment == 0
    sh_off = pe.sections[-1].get_file_offset() + 40
    assert data[sh_off:sh_off + 40] == b"\0" * 40 and sh_off + 40 <= pe.OPTIONAL_HEADER.SizeOfHeaders
    data[sh_off:sh_off + 40] = struct.pack("<8sIIIIIIHHI", b".mepatch", SEC_SIZE, SEC_RVA, SEC_SIZE,
                                           raw_ptr, 0, 0, 0, 0, 0xE0000060)
    data += build_section()
    fh = pe.FILE_HEADER.get_file_offset()
    struct.pack_into("<H", data, fh + 2, 4)
    oh = pe.OPTIONAL_HEADER.get_file_offset()
    struct.pack_into("<I", data, oh + 56, SEC_RVA + SEC_SIZE)     # SizeOfImage
    pe2 = pefile.PE(data=bytes(data))
    struct.pack_into("<I", data, oh + 64, pe2.generate_checksum())
    open(dst, "wb").write(data)
    print(f"wrote {dst} ({len(data)} bytes)")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
