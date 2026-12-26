#!/usr/bin/env python3
"""
Patch builder for Mario Editor v1.4 (Hello Fangaming; GameMaker Studio 1.4 YYC, UPX-packed).

Features
  * Small Mario at 1 health: spr_smallmask collision + sprite drawn squashed to 50% height.
  * Two players (shared health/power-up): P1 red Mario (arrows, Shift/X jump, Ctrl/Z run),
    P2 green Mario (WASD, G jump, F run). Partner is spawned / pulled along whenever the game
    creates a Mario; the camera only scrolls while both players stay on screen.
  * Player 2's colours come from a red->green palette-swap shader that replaces the HQ2X
    screen filter (Alt+2 now just turns filtering off; Alt+3 HQ4X still works).

How: the packed exe gets a new PE section ".mepatch" (asm loader + thunks, a C module from
twoplayer.c linked at a fixed address, and a table of in-memory patches). The UPX stub's final
`jmp OEP` is retargeted to the loader, which applies the patches after unpacking and then
continues to the original entry point. ASLR is switched off so the fixed addresses hold.

Usage:  python build.py <original Mario Editor.exe> <output.exe> [--audio DIR]   (MOD_DEBUG=1 adds logging)
        --audio DIR: replace every sound that has a DIR/<sound name>.ogg (.wav for WAV sounds)
Needs:  pip install pefile keystone-engine; clang + ld.lld + llvm-objcopy + llvm-nm on PATH.
"""
import os, struct, subprocess, sys, tempfile
import pefile, keystone

HERE = os.path.dirname(os.path.abspath(__file__))
IMAGEBASE   = 0x400000
OEP         = 0x75adce          # original entry point (VA) the UPX stub jumps to
STUB_JMP_VA = 0x1797cd8         # `jmp OEP` at the end of the UPX stub
SEC_RVA     = 0x13ba000         # new section right after .rsrc
SEC_VA      = IMAGEBASE + SEC_RVA
SEC_SIZE    = 0x20000
FORM_VA     = 0xae8430          # embedded data.win

# --- addresses inside the unpacked game (VA) ---
G_HEALTH    = 0x14aa340
G_GLOBAL    = 0x149b000
VAR_POWERUP = 0x1e
REAL_RVALUE = 0x770220
VAR_GET     = 0x791a70
VAR_SET     = 0x791ad0
ID_Y        = 0xae36a4
ID_YSCALE   = 0xae374c
CREATE_FN   = 0x7a8fa0          # YYC instance_create helper: int (float x, float y, int obj)
KEY_DOWN_FN, KEY_PRESSED_FN, KEY_RELEASED_FN = 0x825260, 0x825280, 0x8252a0

# YYC function table {name, fn}: every object event is rerouted through a thunk -> c_event
FUNC_TABLE = (0xae4000, 0xae9000)
LEVELMANAGER_ENDSTEP_SLOT = 0xae46b4
MARIO_HURT_SLOT = 0xae4564                                      # obj_mario Other_10 (user event 0: hurt)
PERSISTENT_STEP_SLOT = 0xae7f64                                 # obj_persistent Step (gamepad -> keys)
# Events that act on "the" Mario through obj_mario.<var> (found by scanning the game for
# object-0 reads / writes). From a neutral event a write moves every Mario and a read sees only
# red Mario, so they run as the player(s) touching the instance (c_near_event) or once per
# player (c_push_event, for pushers with no state of their own).
NEAR_EVENTS = ["gml_Object_obj_%s_Step_2" % n for n in (           # carriers
    "block_winged", "birdo", "mouser", "flyingbro", "platform_moving", "platform_touch",
    "platform_falling", "donut", "platformtimed", "movingpipe", "parabeetle", "movingrope",
    "movingrope_touch", "movingsaw", "skullraft", "propellerblock", "subconenemyparent",
    "reznor_platform", "arrowplatform_move", "blocktrain_front", "blocktrain_back", "expandplatblock")]
NEAR_EVENTS += ["gml_Object_obj_%s_Step_0" % n for n in (          # blocks hit / stomped by Mario
    "blockparent", "brick", "bluebrick", "flipblock", "noteblock", "femaleblock", "kuriboblock",
    "block_spiked", "block_winged")]
PUSH_EVENTS = ["gml_Object_obj_%s_Step_0" % n for n in (
    "blowpipe_top", "blowpipe_bottom", "blowpipe_left", "blowpipe_right", "conveyor_left", "conveyor_right")]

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

# hq2x shader HLSL9 sources inside the FORM (offsets from FORM start) and their lengths
HQ2X_VS, HQ2X_VS_LEN = 0x944bc, 5324
HQ2X_PS, HQ2X_PS_LEN = 0x9598d, 3326
ALT2_SHADER_CALL = 0x6e6946     # obj_persistent Draw GUI: shader_set(sha_hq2x) for the Alt+2 filter

# --- section layout ---
A_LOADER  = SEC_VA + 0x000
A_GD      = SEC_VA + 0x080
A_CMP     = SEC_VA + 0x0a0
A_SMALL   = SEC_VA + 0x100
A_GOAL    = SEC_VA + 0x2c0
A_CONST   = SEC_VA + 0x400
D15, D16  = A_CONST, A_CONST + 8
A_THUNKS  = SEC_VA + 0x700
A_NOTE    = SEC_VA + 0xe00
C_BASE    = SEC_VA + 0x1000
C_LIMIT   = SEC_VA + 0xc000
A_EVENTS  = SEC_VA + 0xc000     # one 10-byte thunk per object event
A_TABLE   = SEC_VA + 0x11000

# Draw events that draw Mario: all their draw_sprite(_ext) calls go through our draw hooks,
# which only touch Mario sprites (squash at 1 health, green for Player 2)
MARIO_DRAWERS = ["obj_mario", "obj_warpmario", "obj_doormario", "obj_yoshi", "obj_kuriboshoe", "obj_puller",
                 "obj_wallrunner", "obj_spinner", "obj_rockroller", "obj_karateattack"]
DRAW_SPRITE_EXT, DRAW_SPRITE = 0x7afd50, 0x7afc60

ks = keystone.Ks(keystone.KS_ARCH_X86, keystone.KS_MODE_32)
def asm(src, addr):
    enc, _ = ks.asm(src, addr)
    return bytes(enc)

def u32(b, va):
    return struct.unpack_from("<I", b, va - IMAGEBASE)[0]

def cstr(b, va):
    o = va - IMAGEBASE
    if not (0 <= o < len(b)): return None
    e = b.find(b"\0", o)
    s = b[o:e]
    return s.decode() if 0 < len(s) < 96 and all(32 < c < 127 for c in s) else None

def function_table(image):
    """{name: (slot address, function address)} for every gml_ function in the YYC table"""
    out = {}
    for a in range(FUNC_TABLE[0], FUNC_TABLE[1], 4):
        n = cstr(image, u32(image, a))
        if n and n.startswith("gml_"):
            out[n] = (a + 4, u32(image, a + 4))
    return out

def draw_call_sites(image, table):
    """call sites of draw_sprite / draw_sprite_ext inside the Mario-drawing Draw events"""
    starts = sorted(f for _, f in table.values())
    sites = []
    for obj in MARIO_DRAWERS:
        fn = table["gml_Object_%s_Draw_0" % obj][1]
        end = next(f for f in starts if f > fn)
        for o in range(fn - IMAGEBASE, end - IMAGEBASE - 5):
            if image[o] == 0xE8:
                t = (o + IMAGEBASE + 5 + struct.unpack_from("<i", image, o + 1)[0]) & 0xffffffff
                if t in (DRAW_SPRITE_EXT, DRAW_SPRITE):
                    sites.append((o + IMAGEBASE, t))
    return sites

# ----------------------------------------------------------------- C module
def build_c(tramp_create):
    tmp = tempfile.mkdtemp()
    with open(os.path.join(tmp, "sprh.c"), "w") as f:
        f.write("const unsigned char g_sprh[400] = {%s};\n" % ",".join(str(b) for b in SPRH))
    with open(os.path.join(tmp, "link.ld"), "w") as f:
        f.write("SECTIONS { . = 0x%x; .text : { *(.text*) } .rodata : { *(.rodata*) }"
                " .data : { *(.data*) } .bss : { *(.bss*) *(COMMON) }"
                " /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) } }\n" % C_BASE)
    cflags = ["clang", "--target=i686-unknown-linux-gnu", "-O2", "-ffreestanding", "-fno-builtin",
              "-fno-pic", "-fno-stack-protector", "-fno-asynchronous-unwind-tables", "-msse2",
              "-mfpmath=sse", "-mstackrealign", "-Wall", "-DCREATE_TRAMP=0x%x" % tramp_create, "-c"]
    if os.environ.get("MOD_DEBUG"): cflags = [c if c != "-O2" else "-Oz" for c in cflags] + ["-DMOD_DEBUG"]      # (the log's texts need the room)
    objs = []
    for src in (os.path.join(HERE, "twoplayer.c"), os.path.join(tmp, "sprh.c")):
        o = os.path.join(tmp, os.path.basename(src) + ".o")
        subprocess.run(cflags + [src, "-o", o], check=True)
        objs.append(o)
    elf = os.path.join(tmp, "mod.elf"); binf = os.path.join(tmp, "mod.bin")
    subprocess.run(["ld.lld", "-m", "elf_i386", "-T", os.path.join(tmp, "link.ld"), "-static",
                    "--no-pie", "-e", "0", "-o", elf] + objs, check=True)
    subprocess.run(["llvm-objcopy", "-O", "binary", elf, binf], check=True)
    syms = {}
    for line in subprocess.run(["llvm-nm", elf], check=True, capture_output=True, text=True).stdout.splitlines():
        p = line.split()
        if len(p) == 3: syms[p[2]] = int(p[0], 16)
    blob = open(binf, "rb").read()
    end = max(v for k, v in syms.items()) + 0x100
    assert C_BASE + len(blob) <= C_LIMIT and end <= C_LIMIT, "C module too big"
    return blob, syms

# ----------------------------------------------------------------- asm pieces
def build(original_image, extra_patches=()):
    code = {}
    code[A_GD] = b"\xe8\x00\x00\x00\x00\x5a\x81\xea" + struct.pack("<I", A_GD + 5) + b"\xc3"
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
    # goal Mario has no Draw event: after mask_index = spr_smallmask also y += 16, image_yscale = 0.5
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
    code[A_CONST] = struct.pack("<dd", 1.5, 16.0)

    # thunk area: fixed small layout, C symbols resolved in a second pass
    t = {}
    a = A_THUNKS
    for name, size in [("tramp_create", 0x10), ("gen_event", 0x20), ("gen_lm", 0x20), ("gen_hurt", 0x20), ("gen_persist", 0x20),
                       ("gen_near", 0x20), ("gen_push", 0x20), ("persist", 0x10),
                       ("key_down", 0x20), ("key_pressed", 0x20), ("key_released", 0x20),
                       ("create", 0x30), ("draw_ext", 0x50), ("draw_spr", 0x30), ("lm", 0x10), ("gen_brick", 0x20), ("gen_break", 0x20), ("gen_row", 0x20)]:
        t[name] = a; a += size
    assert a <= A_NOTE

    blob, syms = build_c(t["tramp_create"])
    S = lambda n: syms[n]
    code[C_BASE] = blob
    # mask checks (Mario End Step, slider, goal Mario): CF=0 <=> use the small box
    code[A_CMP] = asm(f"""
        sub esp, 0x18
        movsd qword ptr [esp], xmm0
        movsd qword ptr [esp + 8], xmm1
        movsd qword ptr [esp + 0x10], xmm2
        push eax
        push ecx
        push edx
        call {S('c_mask_small'):#x}
        cmp eax, 1
        pop edx
        pop ecx
        pop eax
        movsd xmm0, qword ptr [esp]
        movsd xmm1, qword ptr [esp + 8]
        movsd xmm2, qword ptr [esp + 0x10]
        lea esp, [esp + 0x18]
        ret
    """, A_CMP)
    code[t["tramp_create"]] = asm(f"fld dword ptr [esp + 8]; mov eax, dword ptr [esp + 0xc]; jmp {CREATE_FN + 8:#x}",
                                  t["tramp_create"])
    assert original_image[CREATE_FN - IMAGEBASE: CREATE_FN - IMAGEBASE + 8] == bytes.fromhex("d94424088b44240c")
    for gen, target in (("gen_event", "c_event"), ("gen_lm", "c_levelmanager_endstep"), ("gen_hurt", "c_hurt"),
                        ("gen_persist", "c_persistent_step"), ("gen_near", "c_near_event"), ("gen_brick", "c_brick_event"), ("gen_break", "c_brick_break"), ("gen_row", "c_menu_row_draw"),
                        ("gen_push", "c_push_event")):
        code[t[gen]] = asm(f"""
            push dword ptr [esp + 8]
            push dword ptr [esp + 8]
            push eax
            call {S(target):#x}
            add esp, 12
            ret
        """, t[gen])
    for k in ("key_down", "key_pressed", "key_released"):
        code[t[k]] = asm(f"""
            push ecx
            push edx
            push dword ptr [esp + 0xc]
            call {S('c_' + k):#x}
            add esp, 4
            pop edx
            pop ecx
            ret
        """, t[k])
    code[t["create"]] = asm(f"""
        push ecx
        push edx
        push dword ptr [esp + 0x14]
        push dword ptr [esp + 0x14]
        push dword ptr [esp + 0x14]
        call {S('c_create'):#x}
        add esp, 12
        pop edx
        pop ecx
        ret
    """, t["create"])
    code[t["draw_ext"]] = asm("push ecx\npush edx\n" + "push dword ptr [esp + 0x30]\n" * 10 +
                              f"call {S('c_draw_ext'):#x}\nadd esp, 40\npop edx\npop ecx\nret", t["draw_ext"])
    code[t["draw_spr"]] = asm("push ecx\npush edx\n" + "push dword ptr [esp + 0x1c]\n" * 5 +
                              f"call {S('c_draw_spr'):#x}\nadd esp, 20\npop edx\npop ecx\nret", t["draw_spr"])
    code[t["persist"]] = asm(f"mov eax, {u32(original_image, PERSISTENT_STEP_SLOT):#x}; jmp {t['gen_persist']:#x}",
                             t["persist"])
    orig_lm = u32(original_image, LEVELMANAGER_ENDSTEP_SLOT)
    code[t["lm"]] = asm(f"mov eax, {orig_lm:#x}; jmp {t['gen_lm']:#x}", t["lm"])
    table = function_table(original_image)
    event_slots = sorted(slot for n, (slot, _) in table.items() if n.startswith("gml_Object_")
                         and slot not in (LEVELMANAGER_ENDSTEP_SLOT, PERSISTENT_STEP_SLOT))
    assert table["gml_Object_obj_mario_Other_10"][0] == MARIO_HURT_SLOT
    assert table["gml_Object_obj_levelmanager_Step_2"][0] == LEVELMANAGER_ENDSTEP_SLOT
    assert table["gml_Object_obj_persistent_Step_0"][0] == PERSISTENT_STEP_SLOT
    special = {MARIO_HURT_SLOT: t["gen_hurt"]}
    for names, gen in ((NEAR_EVENTS, "gen_near"), (PUSH_EVENTS, "gen_push")):
        for n in names:
            special[table[n][0]] = t[gen]          # KeyError = event not in this exe
    assert table["gml_Object_obj_blockparent_Alarm_0"][1] == 0x629220      # BLOCK_ALARM0 in twoplayer.c
    assert table["gml_Object_obj_mainmenu_level_Other_10"][1] == 0x6f7d90      # MENU_LOAD
    special[table["gml_Object_obj_mainmenu_level_Draw_0"][0]] = t["gen_row"]
    special[table["gml_Object_obj_brick_Step_0"][0]] = t["gen_brick"]
    special[table["gml_Object_obj_brick_Alarm_0"][0]] = t["gen_break"]
    ev = b""
    for i, slot in enumerate(event_slots):
        at = A_EVENTS + 10 * i
        gen = special.get(slot, t["gen_event"])
        ev += asm(f"mov eax, {u32(original_image, slot):#x}; jmp {gen:#x}", at)
    assert A_EVENTS + len(ev) <= A_TABLE, "too many event thunks"
    code[A_EVENTS] = ev

    # ------------------------------------------------------------- in-memory patches
    def nopfill(b, n):
        assert len(b) <= n, (len(b), n)
        return b + b"\x90" * (n - len(b))
    def call_to(at, target): return asm(f"call {target:#x}", at)
    def jmp_to(at, target): return asm(f"jmp {target:#x}", at)
    vs = open(os.path.join(HERE, "swap_vs.hlsl"), "rb").read()
    ps = open(os.path.join(HERE, "swap_ps.hlsl"), "rb").read()
    assert len(vs) <= HQ2X_VS_LEN and len(ps) <= HQ2X_PS_LEN
    patches = [
        # mask choice (obj_mario End Step, obj_slider Step, obj_goalmario Create)
        (0x47b87a, "0f57c9660f2ec87608660f5705a0009e00f20f100d48684401660f2ec80f83ba000000",
         nopfill(asm(f"call {A_CMP:#x}; jae 0x47b957", 0x47b87a), 35)),
        (0x642284, "0f57c9660f2ec87608660f5705a0009e00f20f100d48684401660f2ec8736a",
         nopfill(asm(f"call {A_CMP:#x}; jae 0x64230d", 0x642284), 31)),
        (0x633bf0, "0f57c9660f2ec87608660f5705a0009e00f20f100d48684401660f2ec8726d",
         nopfill(asm(f"call {A_CMP:#x}; jb 0x633c7c", 0x633bf0), 31)),
        (0x633c77, "e854de1500", call_to(0x633c77, A_GOAL)),            # obj_goalmario
        # per-player key reading
        (KEY_DOWN_FN, "8b4424043dff000000", jmp_to(KEY_DOWN_FN, t["key_down"])),
        (KEY_PRESSED_FN, "8b4424043dff000000", jmp_to(KEY_PRESSED_FN, t["key_pressed"])),
        (KEY_RELEASED_FN, "8b4424043dff000000", jmp_to(KEY_RELEASED_FN, t["key_released"])),
        # partner spawning / pull-along
        (CREATE_FN, "d94424088b44240c", nopfill(jmp_to(CREATE_FN, t["create"]), 8)),
        # Alt+2 filter would now palette-swap the whole screen: skip its shader_set
        (ALT2_SHADER_CALL, None, b"\x90" * 5),
        # hq2x shader slot -> red/green palette swap (HLSL9 sources, space padded)
        (FORM_VA + HQ2X_VS, None, vs + b" " * (HQ2X_VS_LEN - len(vs))),
        (FORM_VA + HQ2X_PS, None, ps + b" " * (HQ2X_PS_LEN - len(ps))),
    ]
    # Mario drawing -> squash at 1 health, green for Player 2 (incl. rider on Yoshi / shoe)
    for at, target in draw_call_sites(original_image, table):
        hook = t["draw_ext"] if target == DRAW_SPRITE_EXT else t["draw_spr"]
        patches.append((at, None, call_to(at, hook)))
    # event wrappers: point the YYC function table at our thunks
    for i, slot in enumerate(event_slots):
        patches.append((slot, None, struct.pack("<I", A_EVENTS + 10 * i)))
    patches.append((LEVELMANAGER_ENDSTEP_SLOT, None, struct.pack("<I", t["lm"])))
    patches.append((PERSISTENT_STEP_SLOT, None, struct.pack("<I", t["persist"])))
    patches += list(extra_patches)

    for va, orig, new in patches:     # verify what we overwrite
        cur = original_image[va - IMAGEBASE: va - IMAGEBASE + len(new)]
        if orig is not None:
            want = bytes.fromhex(orig)[:len(new)]
            assert cur == want, f"{va:#x}: {cur.hex()} != {want.hex()}"
    assert original_image[ALT2_SHADER_CALL - IMAGEBASE] == 0xE8
    assert original_image[FORM_VA + HQ2X_PS - IMAGEBASE: FORM_VA + HQ2X_PS - IMAGEBASE + 9] == b"// GameMa"

    table = b"".join(struct.pack("<II", va, len(new)) + new for va, _, new in patches) + b"\0" * 4
    assert A_TABLE + len(table) <= SEC_VA + SEC_SIZE - 0x100, "patch table too big"
    code[A_TABLE] = table
    code[A_NOTE] = (b"Mario Editor 1.4 mod: small Mario at 1 health; 2 players (P1 arrows+Shift/Ctrl, "
                    b"P2 WASD+G/F). Restore the original exe to undo.\0")

    sec = bytearray(SEC_SIZE)
    spans = sorted((a - SEC_VA, len(b)) for a, b in code.items())
    for (o1, l1), (o2, _) in zip(spans, spans[1:]):
        assert o1 + l1 <= o2, f"chunk at +{o1:#x} ({l1:#x} bytes) overlaps +{o2:#x}"
    for a, b in code.items():
        sec[a - SEC_VA: a - SEC_VA + len(b)] = b
    return bytes(sec), syms, t

# ----------------------------------------------------------------- replacement audio
AUD_RVA = SEC_RVA + SEC_SIZE     # optional .meaudio section, right after .mepatch

SND_WAV, SND_STREAMED, SND_DECODED = 0x65, 0x66, 0x67     # a sound's flags: embedded WAV / Ogg played as a stream / Ogg decoded when the game starts
WAV_RATE = 32000
def as_wav(ogg):
    """the Ogg file as 16-bit PCM WAV with a bare 44-byte header (decoded once, kept in <audio dir>/wav/)"""
    import subprocess
    d = os.path.join(os.path.dirname(ogg), "wav"); os.makedirs(d, exist_ok=True)
    out = os.path.join(d, os.path.basename(ogg)[:-4] + ".wav")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(ogg):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", ogg, "-map_metadata", "-1", "-bitexact", "-ar", str(WAV_RATE),
                        "-c:a", "pcm_s16le", out], check=True)
    return open(out, "rb").read()

def audio_section(image, audio_dir):
    """Replacement sounds: <audio_dir>/<sound name>.ogg (or .wav for WAV sounds). Each file goes
    into the .meaudio section as {u32 length, bytes}; the loader repoints that sound's entry in
    the FORM's AUDO pointer list at it (pointers are offsets from the FORM start, and the game
    reads the FORM in place, so an offset past its end reaches the new section)."""
    sys.path.insert(0, os.path.join(HERE, "reskin"))
    from datawin import DataWin
    form = FORM_VA - IMAGEBASE
    dw = DataWin(bytes(image[form: form + 8 + struct.unpack_from("<I", image, form + 4)[0]]), form)
    audo = dw.chunks["AUDO"][0]
    blob, patches, done = bytearray(), [], []
    for snd in dw.sounds:
        for ext in (".ogg", ".wav"):
            f = os.path.join(audio_dir, snd["name"] + ext)
            if os.path.exists(f): break
        else:
            continue
        data = open(f, "rb").read()
        old = dw.d[dw.audio[snd["audio"]][0]: dw.audio[snd["audio"]][0] + 4]
        want = b"RIFF" if old == b"RIFF" else b"OggS"
        if snd["flags"] == SND_DECODED and data[:4] == b"OggS":
            # The game decodes these sounds in full when it starts (86 of them), which costs a minute or more in
            # the browser's emulator.  Stored as plain WAV, with the sound's flags saying so, there is nothing to
            # decode.  Streamed sounds (the music) are left as Ogg.
            data = as_wav(f); want = b"RIFF"
            fl = FORM_VA + snd["off"] + 4
            patches.append((fl, struct.pack("<I", SND_DECODED).hex(), struct.pack("<I", SND_WAV)))
        assert data[:4] == want, f"{f}: the game expects {want.decode()} for this sound"
        while len(blob) % 16: blob.append(0)
        va = IMAGEBASE + AUD_RVA + len(blob)
        blob += struct.pack("<I", len(data)) + data
        slot = FORM_VA + audo + 4 + 4 * snd["audio"]
        patches.append((slot, struct.pack("<I", dw.u32(audo + 4 + 4 * snd["audio"])).hex(),
                        struct.pack("<I", va - FORM_VA)))
        done.append(snd["name"])
    return bytes(blob), patches, done

def main(src, dst, unpacked_image=None, audio_dir=None):
    data = bytearray(open(src, "rb").read())
    pe = pefile.PE(data=bytes(data))
    assert pe.FILE_HEADER.NumberOfSections == 3, "already patched or unexpected exe"
    assert [s.Name.rstrip(b"\0") for s in pe.sections] == [b"UPX0", b"UPX1", b".rsrc"]
    assert pe.OPTIONAL_HEADER.SizeOfImage == SEC_RVA
    if unpacked_image:
        image = open(unpacked_image, "rb").read()
    else:
        sys.path.insert(0, HERE)
        import unpack
        image = unpack.unpack(src)
    aud, aud_patches, replaced = audio_section(image, audio_dir) if audio_dir else (b"", [], [])
    sec, syms, thunks = build(image, aud_patches)
    upx1 = pe.sections[1]
    off = STUB_JMP_VA - IMAGEBASE - upx1.VirtualAddress + upx1.PointerToRawData
    assert data[off] == 0xE9
    assert (STUB_JMP_VA + 5 + struct.unpack_from("<i", data, off + 1)[0]) & 0xffffffff == OEP
    struct.pack_into("<i", data, off + 1, A_LOADER - (STUB_JMP_VA + 5))
    raw_ptr = len(data)
    assert raw_ptr % pe.OPTIONAL_HEADER.FileAlignment == 0
    sh_off = pe.sections[-1].get_file_offset() + 40
    assert data[sh_off:sh_off + 40] == b"\0" * 40 and sh_off + 40 <= pe.OPTIONAL_HEADER.SizeOfHeaders
    data[sh_off:sh_off + 40] = struct.pack("<8sIIIIIIHHI", b".mepatch", SEC_SIZE, SEC_RVA, SEC_SIZE,
                                           raw_ptr, 0, 0, 0, 0, 0xE0000060)
    data += sec
    nsec, image_end = 4, SEC_RVA + SEC_SIZE
    if aud:
        fa, sa = pe.OPTIONAL_HEADER.FileAlignment, pe.OPTIONAL_HEADER.SectionAlignment
        raw = aud + b"\0" * (-len(aud) % fa)
        assert data[sh_off + 40:sh_off + 80] == b"\0" * 40 and sh_off + 80 <= pe.OPTIONAL_HEADER.SizeOfHeaders
        data[sh_off + 40:sh_off + 80] = struct.pack("<8sIIIIIIHHI", b".meaudio", len(aud), AUD_RVA, len(raw),
                                                    len(data), 0, 0, 0, 0, 0x40000040)
        data += raw
        nsec, image_end = 5, AUD_RVA + (len(aud) + sa - 1) // sa * sa
        print(f"replaced {len(replaced)} sounds ({len(aud)} bytes)")
    struct.pack_into("<H", data, pe.FILE_HEADER.get_file_offset() + 2, nsec)
    oh = pe.OPTIONAL_HEADER.get_file_offset()
    struct.pack_into("<I", data, oh + 56, image_end)                          # SizeOfImage
    dllch = struct.unpack_from("<H", data, oh + 70)[0]
    struct.pack_into("<H", data, oh + 70, dllch & ~0x0040)                     # no ASLR
    pe2 = pefile.PE(data=bytes(data))
    struct.pack_into("<I", data, oh + 64, pe2.generate_checksum())
    open(dst, "wb").write(data)
    print(f"wrote {dst} ({len(data)} bytes); C symbols:",
          {k: hex(v) for k, v in syms.items() if k.startswith(("c_", "g_"))})

if __name__ == "__main__":
    args = sys.argv[1:]
    audio = None
    if "--audio" in args:
        i = args.index("--audio"); audio = args[i + 1]; del args[i:i + 2]
    main(*args[:3], audio_dir=audio)
