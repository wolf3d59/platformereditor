#!/usr/bin/env python3
"""Builds the reskin inventory (reskin/*.tsv) from the vanilla exe: every sprite, background,
sound and user-visible string that has to be replaced, with a category and a proposed new
identity.  The name proposals live in this file (TOKENS / EXPLICIT); edit the generated
reskin/strings.tsv by hand afterwards -- it is only rewritten with --force.

    python mod/reskin/inventory.py "Mario Editor.orig.exe" [--force]
"""
import csv, os, re, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, ".."))
from datawin import DataWin, find_form
from unpack import unpack

OUT = os.path.join(HERE, "..", "..", "reskin")
STR_LO, STR_HI = 0x6d8000, 0x6e3000          # YYC string constants of the game code (image offsets)

# ---------------------------------------------------------------- names
# whole-word replacements, applied in order to object / music / UI names
TOKENS = [
    ("LARRY KOOPA", "ABBOT CROWE"), ("MORTON KOOPA", "DEACON VOSS"), ("WENDY KOOPA", "SISTER WREN"),
    ("IGGY KOOPA", "FATHER NYX"), ("ROY KOOPA", "DON ROOK"), ("LEMMY KOOPA", "MOTHER ASH"),
    ("LUDWIG VON KOOPA", "THE HIEROPHANT"),
    ("AMAZING FLYING HAMMER BRO", "FLYING HAMMER GOON"), ("HAMMER BRO", "HAMMERGOON"),
    ("FIRE BRO", "FIREGOON"), ("BOOMERANG BRO", "SICKLE GOON"), ("SLEDGE BRO", "SLEDGEGOON"),
    ("SUMO BRO", "BIG GOON"), ("CHARGING CHUCK", "CHARGING BRUTE"),
    ("PIRANHA PLANT", "TENDRIL"), ("PTOOIE", "HURLER"),
    ("PARAGOOMBA", "WING GHOUL"), ("GALOOMBA", "LURKER"), ("GOOMBA", "GHOUL"),
    ("MECHAKOOPA", "CLOCKSNAIL"), ("MAGIKOOPA", "WARLOCK"), ("PARAKOOPA", "WINGSNAIL"), ("KOOPA", "SNAIL"),
    ("CHEEP CHEEP", "GULPER"), ("BUZZY BEETLE", "IRON BEETLE"), ("SPINY", "BRIAR"),
    ("BUSTER BEETLE", "HEAVER BEETLE"), ("BONY BEETLE", "BONE BEETLE"), ("PARABEETLE", "WINGBEETLE"),
    ("NOKOBON", "BOMBUG"), ("SPIKETOP", "SPIKEBUG"), ("BLARGG", "MAGMAW"),
    ("BIG BLUE SHY GUY", "BIG BLUE CULTIST"), ("SHY GUY", "CULTIST"), ("SNIFIT", "ZEALOT"),
    ("BOMB GUY", "BOMBER"), ("HOOPSTER", "TICK"), ("NINJI", "FIEND"), ("TWEETER", "RAVEN"),
    ("FLURRY", "CHILL"), ("POKEY", "TOTEM"), ("PANSER", "CENSER"), ("PORCUPO", "QUILL"),
    ("DRY BONES", "SKELETON"), ("PODOBOO", "CINDER"), ("THWOMP", "IDOL"), ("THWIMP", "IDOLET"),
    ("PHANTO", "MASK"), ("ROTODISC", "ORBITER"), ("FIREBAR", "PYREBAR"),
    ("BOWSER", "DAGON"), ("BOWSETTE", "HYDRA"), ("CHOMP", "MAW"),
    ("BOO", "EYE"), ("EERIE", "SHADE"),
    ("BOBOMB", "KEG"), ("BANZAI BILL", "GIANT SLUG"), ("BULLET BILL", "SLUG"),
    ("ROCKY WRENCH", "HATCH MOLE"), ("MONTY MOLE", "GRAVE MOLE"),
    ("LAKITU", "NIMBUS"), ("ANGRY SUN", "MAD MOON"), ("BOOM BOOM", "BRAWLER"),
    ("BIRDO", "HARPY"), ("MOUSER", "RATKIN"), ("REZNOR", "DRAKE"),
    ("REX", "IMP"), ("WIGGLER", "CRAWLER"),
    ("TORPEDO TED", "TORPEDO"), ("RIP VAN FISH", "SLEEPER EEL"), ("PORCU PUFFER", "PUFFER"),
    ("LAVA LOTUS", "LAVA BLOOM"), ("VULCANO LOTUS", "VOLCANO BLOOM"), ("FISHBONE", "BONEFISH"),
    ("BLOOPER", "SQUID"), ("NIPPER", "BITER"), ("DINO TORCH", "TORCH NEWT"), ("SWOOPER", "BAT"),
    ("MUNCHER", "GNASHER"), ("JELECTRO", "JELLY"), ("DONUT", "PLANK"),
    # player, friends, rides
    ("MARIO", "VANCE"), ("LUIGI", "BASIL"), ("WARIO", "BRUNO"), ("WALUIGI", "SLIM"), ("PEACHETTE", "WIDOW"),
    ("PEACH", "HAZEL"), ("DAISY", "MAVIS"), ("ROSALINA", "CORDELIA"),
    ("TOADSWORTH", "ARCHIVIST"), ("TOADETTE", "NOVICE"), ("TOAD HOUSE", "SAFE HOUSE"), ("TOAD", "MONK"),
    ("YOSHI", "HOUND"),
    ("KURIBO SHOE", "GHOUL BOOT"), ("BABURU SHOE", "BUBBLE BOOT"), ("DOSSUN SHOE", "IDOL BOOT"),
    ("JUGEMU SHOE", "NIMBUS BOOT"), ("SHOE", "BOOT"),
    # power-ups
    ("TANOOKI SUIT", "STATUE COAT"), ("FROG SUIT", "DEEP COAT"), ("NINJA SUIT", "THIEF COAT"),
    ("PENGUIN SUIT", "FROST COAT"), ("KARATE SUIT", "BOXING COAT"), ("SUIT", "COAT"),
    ("SUPER CROWN", "WIDOW VEIL"), ("FEMALE", "VEIL"),
    ("MUSHROOM", "ELIXIR"), ("SHROOM", "ELIXIR"), ("FLOWER", "SIGIL"), ("LEAF", "MOTH"),
    ("CARROT", "CHARM"), ("ACORN", "KITE"),
    ("TURNIP", "ROOT"), ("TUTNIP", "ROOT"),          # "SHELL TUTNIP" is a typo in the original
    # blocks / gizmos
    ("QUESTION BLOCK", "MYSTERY BLOCK"), ("NOTE BLOCK", "BELL BLOCK"), ("POW BLOCK", "BAM BLOCK"),
    ("P-SWITCH", "X-SWITCH"), ("P-COIN", "X-COIN"), ("P-PLATFORM", "X-PLATFORM"),
    # music names taken from other games' places
    ("SUBCON", "DREAM"), ("CHOCO", "MIRE"),
]
# exact-string overrides (after tokens)
EXPLICIT = {
    "YOSHI": "MARSH",                    # music track name (the object names are "GREEN YOSHI", ...)
    " MARIO CHALLENGE": " NIGHT CHALLENGE", "THE X MARIO CHALLENGE": "THE X NIGHT CHALLENGE",
    " MARIO CHALLENGE##": " NIGHT CHALLENGE##",
    "SPIKE": "THORN",                    # the enemy; "FALLING SPIKE" / "GIANT SPIKE" are plain spikes
}
# strings that are part of the level file format or the engine: never change
FORMAT = set("MAIN KEEP_POWERUP HEIGHT WIDTH MUSIC BACKGROUND RAIN CLASSIC_SCROLL DAREDEVIL TILES TILES_BG "
             "OBJECTS MODIFIERS MARKERS SNOW Level/ .json Level/*.json nsfs.dll \\nsfs.dll Settings.dat".split())
SECTIONS = [  # (first string of the section, category, is a key stored in level .json files)
    ("CLASSIC", "background name", True), ("LAND", "music name", True),
    ("MARIO", "object name", True), ("TEXT:", "editor ui", False), ("WARP TOP", "warp name", True),
    ("UP", "modifier name", True), ("MAIN", "level format", False),
    ("No message has been set. Please give me a message modifier!", "ui", False),
]

def rename(s):
    if s in EXPLICIT and EXPLICIT[s]: return EXPLICIT[s]
    t = s
    for a, b in TOKENS:
        t = re.sub(r"(?<![A-Z])" + re.escape(a) + r"(?![A-Z])", b, t)
    return t

def game_strings(img):
    seen, out = set(), []
    for m in re.finditer(rb"[\x20-\x7e\n]{2,}(?=\x00)", img[STR_LO:STR_HI]):
        s = m.group().decode()
        if s in seen: continue
        seen.add(s)
        if re.fullmatch(r".{0,3}@|[A-P]{200,}|.*_ns|!\"#.*|0123456789", s, re.S): continue   # doubles, tile map, dll imports, font maps
        out.append(s)
    return out

# ---------------------------------------------------------------- sprites
SPRITE_SECTIONS = [  # (first sprite of the section, category)
    ("spr_mario_big_walk", "player"), ("spr_smallmask", "mask"), ("spr_qblock", "block"),
    ("spr_goomba", "enemy"), ("spr_bossdoor", "boss"), ("spr_hammerbro", "enemy"),
    ("spr_watertop", "animated tile / hazard"), ("spr_hatch", "mount"), ("spr_mushroom", "power-up"),
    ("spr_platform", "platform / gizmo"), ("spr_npc", "npc / door"), ("spr_healthcircle", "hud / font"),
    ("spr_square", "mask"), ("spr_fireball", "projectile"), ("spr_100pts", "effect"),
    ("spr_warptop", "level marker"), ("spr_editor_top_icons", "editor ui"),
]
SPR_TOKENS = [(a.lower().replace(" ", "").replace("-", ""), b.lower().replace(" ", "_")) for a, b in TOKENS] + [
    ("kuribo", "ghoul"), ("baburu", "bubble"), ("dossun", "idol"), ("jugemu", "nimbus"), ("roundgoomba", "lurker"),
    ("spiney", "briar"), ("firepiranga", "fire_tendril"), ("piranha", "tendril"), ("cheep", "gulper"),
    ("buzzy", "iron_beetle"), ("hammerbro", "hammergoon"), ("firebro", "firegoon"), ("boomerangbro", "sickle_goon"),
    ("sledgebro", "sledgegoon"), ("sumobro", "big_goon"), ("flyingbro", "flying_goon"), ("sumo", "big_goon"),
    ("chargingchuck", "charging_brute"), ("larry", "abbot_crowe"), ("morton", "deacon_voss"), ("wendy", "sister_wren"),
    ("iggy", "father_nyx"), ("roy", "don_rook"), ("lemmy", "mother_ash"), ("ludwig", "the_hierophant"),
    ("qblock", "mystery_block"), ("noteblock", "bell_block"), ("pswitch", "x_switch"), ("pcoin", "x_coin"),
    ("montymole", "grave_mole"), ("rockywrench", "hatch_mole"), ("drybones", "skeleton"), ("bonybeetle", "bone_beetle"),
    ("shyguy", "cultist"), ("bombguy", "bomber"), ("bulletbill", "slug"), ("banzaibill", "giant_slug"),
    ("ripvanfish", "sleeper_eel"), ("porchupuffer", "puffer"), ("lavalotus", "lava_bloom"), ("vulcanolotus", "volcano_bloom"),
    ("lotus", "bloom"), ("torpedoted", "torpedo"), ("dinotorch", "torch_newt"), ("dino", "newt_"), ("chainchomp", "chain_maw"),
    ("firechomp", "fire_maw"), ("busterbeetle", "heaver_beetle"), ("supercrown", "widow_veil"), ("crown", "widow"),
    ("tanooki", "statue_coat"), ("frog", "deep"), ("ninja", "thief"), ("penguin", "frost"), ("karate", "boxing"),
    ("squirrel", "kite"), ("shroom", "elixir"), ("angrysun", "mad_moon"), ("boomboom", "brawler"), ("pow", "bam"),
    ("toadhouse", "safe_house"), ("femaleblock", "veil_block"),
]
# sprite-name fragments for which the two Kenney 1-bit packs have something close (first-pass guess)
PACK_HINTS = ("coin key door spring brick block shard vine beanstalk bat spike skull bomb chain cannon arrow up down "
              "left right platform conveyor ladder cloud star heart flag checkpoint switch chest crab ghoul lurker eye "
              "shade skeleton elixir fire flame lava water rain snow bubble smoke explosion cursor button check "
              "numbers font pts square torch fish squid jelly urchin raft saw grinder ball rope bridge axe hammer "
              "boomerang wing boot keg slug tick fiend cultist zealot beetle bug mole imp totem moth kite charm").split()

def new_sprite_name(n):
    t = n[4:]
    for a, b in sorted(SPR_TOKENS, key=lambda x: -len(x[0])):
        if a in t: t = t.replace(a, b)
    return t

def ogg_seconds(b):
    try:
        i = b.index(b"\x01vorbis"); rate = struct.unpack_from("<I", b, i + 12)[0]
        j = b.rindex(b"OggS"); return struct.unpack_from("<q", b, j + 6)[0] / rate
    except Exception:
        return 0.0

def main():
    exe = sys.argv[1]; force = "--force" in sys.argv
    img = unpack(exe); p = find_form(img)
    dw = DataWin(bytes(img[p:p + 8 + struct.unpack_from("<I", img, p + 4)[0]]), p)
    os.makedirs(OUT, exist_ok=True)
    def w(name, header, rows, keep=False):
        path = os.path.join(OUT, name)
        if keep and os.path.exists(path) and not force:
            print("kept (hand-edited file, use --force to regenerate):", name); return
        with open(path, "w", newline="") as f:
            c = csv.writer(f, delimiter="\t", lineterminator="\n"); c.writerow(header); c.writerows(rows)
        print(name, len(rows))

    # strings
    rows, cat, key = [], "background name", True
    starts = {s: (c, k) for s, c, k in SECTIONS}
    problems = []
    for s in game_strings(img):
        if s in starts: cat, key = starts[s]
        new = rename(s)
        if s in FORMAT or cat == "level format": status, new = "FORMAT", s
        elif new != s: status = "RENAME"
        else: status = "KEEP"
        if len(new) > len(s): problems.append(("too long", s, new))
        rows.append([cat, "yes" if key and status != "FORMAT" else "", status, len(s), s.replace("\n", "\\n"), new.replace("\n", "\\n"), ""])
    for c in set(r[0] for r in rows):
        names = [r[5] for r in rows if r[0] == c and r[1]]
        for n in set(names):
            if names.count(n) > 1: problems.append(("duplicate", c, n))
    # window title etc. live in the data file's string table
    for s, new in (("Mario Editor", "PlatformerEd"), ("MarioEditor", "PlatformerEd")):
        rows.append(["window title (data file)", "", "RENAME", len(s), s, new, "title chosen by the user; stored in the rebuilt data file"])
    w("strings.tsv", ["category", "level_key", "status", "max_len", "original", "replacement", "note"], rows, keep=True)
    for pr in problems: print("PROBLEM", pr)

    # sprites
    rows, cat = [], None
    starts = dict(SPRITE_SECTIONS)
    for s in dw.sprites:
        cat = starts.get(s["name"], cat)
        new = new_sprite_name(s["name"])
        if cat == "mask": src = "KEEP (collision shape, never drawn)"
        elif cat == "editor ui" and "_icons" in s["name"]: src = "GENERATE (thumbnails of the new sprites)"
        elif cat == "player": src = "DRAW (base body from pack + per-form overlay)"
        elif any(h in new for h in PACK_HINTS): src = "PACK?"
        else: src = "DRAW"
        rows.append([s["index"], s["name"], cat, s["size"][0], s["size"][1], len(s["frames"]), new, src])
    w("sprites.tsv", ["index", "sprite", "category", "w", "h", "frames", "new_identity", "art_source"], rows)

    rows = []
    for b in dw.backgrounds:
        n = b["name"]
        kind = ("tileset (51x32 tiles of 16px, collision shape per slot is fixed)" if n == "bg_tiles" else
                "logo / title art" if n in ("bg_logo", "bg_anniversary", "bg_title") else
                "editor grid" if n == "bg_grid" else "level backdrop")
        rows.append([b["index"], n, kind, *b["frame"]["bound"]])
    w("backgrounds.tsv", ["index", "background", "kind", "w", "h"], rows)

    rows = []
    for s in dw.sounds:
        o, n = dw.audio[s["audio"]]; b = dw.d[o:o + n]; n_ = s["name"]; i = s["index"]
        kind = ("music (loop)" if i <= 40 else "jingle" if i <= 46 else "voice clip" if i <= 59 else
                "mount voice" if i <= 61 else "sfx")
        rows.append([i, n_, kind, "ogg" if b[:4] == b"OggS" else "wav", n, f"{ogg_seconds(b):.1f}" if b[:4] == b"OggS" else ""])
    w("sounds.tsv", ["index", "sound", "kind", "format", "bytes", "seconds"], rows)

if __name__ == "__main__":
    main()
