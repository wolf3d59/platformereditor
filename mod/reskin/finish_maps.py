# Creatures drawn as pixel maps or built from parts, for finish.py (which executes this file).
# The walking enemies are the good folk of the night: moon rabbits, and hedgehogs with lanterns who curl up when
# jumped on.  Sprites that art.py already covers but that belong to these families are redrawn too (REDRAW).
import math
REDRAW = re.compile(r"(para|bubble|round|micro)?goomba\w*|rex2|rex_sq|\w*koopa\w*|shell\w*|inshell")

RABBIT = ["....##....##....", "...#AA#..#AA#...", "...#Ab#..#bA#...", "...#Ab#..#bA#...", "...#Aa#..#aA#...", "....#a####a#....", "...#aAAyyAAa#...", "..#aAAyyAAAAa#..",
          "..#AkkAAAAkkA#..", "..#AkkAbbAkkA#..", "..#aAAAkkAAAa#..", "...#aaAAAAaa#..."]
FEET = [["...#a#AAAA#a#...", "...#a#aAAa#a#...", "....##1aa1##....", "...#####.#####.."], ["..#a##AAAA##a#..", "..#a##aAAa##a#..", "...###1aa1###...", "....####.####..."]]
def rabbit(i=0, fur="bone"): return pic(RABBIT + FEET[i % 2], fur + " maroon")
def rabbit_flat(fur="bone"): return pic(["................"] * 9 + ["..###......###..", ".#aAb######bAa#.", "#aaAAAAAAAAAAaa#", "#AkkAAAbbAAAkkA#", "#aaAAAAkkAAAAaa#", ".#11aaaaaaaa11#.", "..############.."], fur + " maroon")
def moth_wing(up, w=9, h=12, mat="blue"):
    rows = ([".....###.", "...##BA#.", "..#BBaA#.", ".#BByaA#.", "#BAAaa#..", "#AAaaa#..", ".#Aaya#..", "..#aa#...", "...##....", ".........", ".........", "........."] if up else
            [".........", ".........", "..####...", ".#BAAA##.", "#BAyaAAA#", "#AAaaaaa#", ".#aaaaa#.", "..#ayaa#.", "...#aa#..", "....##...", ".........", "........."])
    return pic(rows, mat + " purple")
def winged(im, up, W, H, lift=0):
    o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); w = moth_wing(up); cx = W // 2; y = H - im.height - lift
    o.alpha_composite(w, (max(0, cx - 15), max(0, y + 2))); o.alpha_composite(w.transpose(Image.FLIP_LEFT_RIGHT), (min(W - 9, cx + 6), max(0, y + 2)))
    o.alpha_composite(im, ((W - im.width) // 2, y)); return o

def hog_ball(t, mat, r=5.0, face=True, size=16):
    """a curled-up hedgehog, t = quarter turns"""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0)); d = ImageDraw.Draw(im); c = size / 2 - .5; s, m, l = MAT[mat]
    # the spines lie swept back, trailing the roll (it turns clockwise), so they read as fur in motion, not as a mine
    for k in range(12):
        a = 2 * math.pi * k / 12 + t * math.pi / 8; at = lambda rr, back: (c + rr * math.cos(a - back), c + rr * math.sin(a - back))
        d.line([at(r - .5, 0), at(r + 1.1, .28), at(r + 1.9, .62)], fill=l)
    d.ellipse([c - r, c - r, c + r, c + r], fill=m, outline=l); q = im.load()
    for y in range(size):
        for x in range(size):
            if q[x, y] == m:
                v = (x - c) + (y - c)
                q[x, y] = l if v < -3 and (x + y) % 2 else s if v > 3 else m
    if face:                                                            # the tucked-in snout goes round as it rolls
        a = t * math.pi / 2 + .6; fx, fy = c + 2.6 * math.cos(a), c + 2.6 * math.sin(a)
        d.ellipse([fx - 1.6, fy - 1.6, fx + 1.6, fy + 1.6], fill=MAT["skin"][2]); d.point([(round(fx), round(fy))], fill=K)
    return im
#            1111111111
#  0123456789012345 : a hedgehog walking to the right, lantern held out
HOG = ["................", "................", "....#.#.#.......", "...#a#a#a##.....", "..#aBaBaBcc##...", ".#aBaBaBaCCCc#..", "..#aBaBacCkCCc#.", ".#aBaBaBcCkCCCk#", "..#aBaBacCCCCc#.", ".#aBaBa1ccccc#..",
       "#aBaBaBa1###....", ".#aBaBa1cc#.....", "#aBaBaBacCc##...", ".#aBaBa1cCcccy##", "#aBaBaBacCC##yy#", ".#aBaBa1cCc#yYy#", "#aBaBaBa1Cc#.yy#", ".#aBaBa1ccc#.##.", "..#aBaB1ccc#....", "...#a1a1cc#....."]
HOGFEET = [["...#ccc#cc#.....", "...#cc#.#cc#....", "...####.####...."], ["....#cc#cc#.....", "....#ccccc#.....", "....#######....."]]
def hog(i, mat, h=32):
    rows = [r.replace("Y", "y").replace("a", "b").replace("B", "B").replace("1", "2") for r in HOG[2:]] + HOGFEET[i % 2]
    im = pic(rows, "coal " + mat + " skin"); o = Image.new("RGBA", (16, h), (0, 0, 0, 0)); o.alpha_composite(im, (0, h - im.height)); return o
def hog_climb(i, mat, W, H):
    """seen from the front, holding on to a net"""
    b = hog_ball(0, mat, 6.0, face=False, size=16); o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); cx, cy = W // 2, H // 2; d = ImageDraw.Draw(o); sk = MAT["skin"][1]; u = 1 if i % 2 else -1
    for sx in (-1, 1): d.line([(cx + sx * 4, cy - 4), (cx + sx * 7, cy - 9 + u * sx)], fill=sk, width=2); d.line([(cx + sx * 3, cy + 5), (cx + sx * 6, cy + 10 + u * sx)], fill=sk, width=2)
    o.alpha_composite(b, (cx - 8, cy - 8)); f = pic([".####.", "#cCCc#", "CkCCkC", "CkCCkC", "#CkkC#", ".####."], "coal coal skin"); o.alpha_composite(f, (cx - 3, cy - 4)); return o
def hogmat(s): return "maroon" if "red" in s else "purple" if "hyper" in s else "blue" if "buzzy" in s else "wood"
def h_koopa(s, i, n, W, H):
    m = hogmat(s)
    if "net" in s or "climb" in s: return hog_climb(i, m, W, H)
    if "para" in s:
        im = hog(i, m); w = moth_wing(i % 4 < 2 if n > 2 else i % 2 == 0, mat="slate"); o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); o.alpha_composite(im, ((W - 16) // 2, H - 32)); o.alpha_composite(w, (max(0, (W - 16) // 2 - 2), H - 26)); return o
    if (W, H) == (16, 32): return hog(i, m)
    return None
def h_shell(s, i, n, W, H):
    im = hog_ball(i, "maroon" if s == "inshell" else hogmat(s), 5.2 if "buzzy" not in s else 5.6)
    if s.endswith("down"): im = im.transpose(Image.FLIP_TOP_BOTTOM)
    o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); o.alpha_composite(im, ((W - 16) // 2, H - 16)); return o
def small_hog(i, mat="wood", held=False):
    rows = ["................", "................", "................", "...#.#.#.#......", "..#a#a#a#a#.....", ".#aBaBaBaBa#....", "#aBaBaBaBaB###..", ".#aBaBaBaBcCCc#.", "#aBaBaBaBcCkCC#.", ".#aBaBaBacCkCCk#", "#aBaBaBaBcCCCc#.", ".#1a1a1a1cccc#..", "..#1c1ccccc##..."]
    feet = [["...#cc##cc#.....", "...###..###.....", "................"], ["....#cc#cc#.....", "....##.###......", "................"]][i % 2]
    im = pic([r.replace("a", "b").replace("1", "2") for r in rows] + feet, "coal " + mat + " skin"); o = Image.new("RGBA", (16, 16), (0, 0, 0, 0)); o.alpha_composite(im.crop((0, 0, 16, 15)), (0, 1))
    return o.transpose(Image.FLIP_TOP_BOTTOM) if held else o
def bubbled(im, W, H, i):
    o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(o); k = i % 2; d.ellipse([3 + k, 3 - k + 1, W - 4 - k, H - 4 + k - 1], outline=LIT["blue"]); d.arc([7, 7, 15, 15], 180, 270, fill=WH); o.alpha_composite(im, ((W - 16) // 2, (H - 16) // 2)); return o
def h_rabbit(s, i, n, W, H):
    if s == "goomba": return rabbit(i)
    if s == "goomba_sq": return rabbit_flat()
    if s.startswith("paragoomba"): return winged(rabbit(i), i % 2 == 0, W, H, 2)
    if s == "bubblegoomba": return bubbled(rabbit(i), W, H, i)
    if s == "rex2": return rabbit(i, "blue")
    if s == "rex_sq": return rabbit_flat("blue")
    if s == "roundgoomba": return small_hog(i)
    if s == "roundgoomba_hold": return small_hog(i, held=True)
    if s == "roundgoomba_parachute":
        o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(o); d.pieslice([4, 0, 27, 22], 180, 360, fill=MAT["maroon"][1], outline=WH)
        for x in (10, 21): d.line([(x, 2), (x, 10)], fill=MAT["maroon"][2])
        for a, b in ((5, 10), (26, 21)): d.line([(a, 12), (b, 19)], fill=GR)
        o.alpha_composite(small_hog(i), (8, 16)); return o
    if s == "microgoomba": return pic([".#...#..", ".A#.#A..", ".#A#A#..", "#AAAAA#.", "#kAAAk#.", "#AAbAA#.", ".#aaa#..", ".##.##.."], "bone maroon")
    return None
HAND = {r"(para|bubble|round|micro)?goomba\d?(_sq|_hold|_parachute)?|rex2|rex_sq": h_rabbit, r"(para)?koopa\w*|net\w*koopa\w*|\w*koopa_net\w*": h_koopa, r"shell(_(red|hyper|buzzy))?(_down)?|inshell": h_shell}

def h_clocksnail(s, i, n, W, H):
    """brass clockwork snail: spiral shell with a wind-up key, iron body"""
    hold = "hold" in s; im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); b = H - 1; r = 7 if not hold else 5; cx, cy = 10, b - 3 - r
    st = i % 2
    d.rounded_rectangle([2, b - 4, 21, b], 2, fill=MAT["iron"][1], outline=WH); d.polygon([(17, b - 1), (18, cy + 1), (23, cy + 1), (24, b - 2)], fill=MAT["iron"][1])
    d.line([(18, b - 4), (18, cy + 1), (23, cy + 1), (24, cy + 2), (24, b - 1), (21, b)], fill=WH); d.line([(18, b - 3), (20, b - 3)], fill=MAT["iron"][1])
    for ex in (19, 22): d.line([(ex, cy), (ex, cy - 3 + (st if ex == 19 else 1 - st))], fill=WH); d.point((ex, cy - 4 + (st if ex == 19 else 1 - st)), fill=COL["yellow"])
    d.point((22, cy + 4), fill=K); d.line([(21, cy + 7), (23, cy + 7)], fill=K)
    for x in range(4 + st, 20, 4): d.point((x, b - 1), fill=MAT["iron"][0])
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=MAT["gold"][1], outline=WH); d.arc([cx - r + 1, cy - r + 1, cx + r - 1, cy + r - 1], 170, 290, fill=MAT["gold"][2]); d.arc([cx - r + 1, cy - r + 1, cx + r - 1, cy + r - 1], 0, 100, fill=MAT["gold"][0])
    a = 90 * i; d.arc([cx - r + 3, cy - r + 3, cx + r - 3, cy + r - 3], a, a + 280, fill=MAT["wood"][0]); d.ellipse([cx - 1, cy - 1, cx + 1, cy + 1], fill=MAT["wood"][0])
    ky = max(0, cy - r - 4); kw = [3, 2, 1, 2][i % 4]; d.line([(cx, ky + 2), (cx, cy - r)], fill=WH); d.rectangle([cx - kw, ky, cx + kw, ky + 2], outline=WH, fill=MAT["gold"][1]); return im
def h_warlock(s, i, n, W, H):
    rows = ["..........##............", ".........#Ab#...........", "........#AAb#...........", "........#Aab##..........", ".......#AAaab#..........", "......#yyyyyyy#.........", ".....###########........", "......#CcckccK#.........".replace("K", "k"),
            "......#Cccccc#..........", ".......#EeeeF#..........", "......##EEee###.........", ".....#AaEEeeab#....##...", "....#AAaaEeaabb#..#yy#..", "....#Aaaaeaaab##.#yyyy#.", "...#Aaa#aaaab#cc#.#yy#..", "...#Aa##aaaab##c#..##...",
            "...#ab#Aaaaabb###..#....", "...#cc#Aaaaaab#....#....", "....##AAaaaabb#...#.....", ".....#AaaaaaabB#..#.....".replace("B", "b"), ".....#AaaAaaabb#.#......", "....#AAaaAaaaabb##......", "....#AaaaAaaaabb#.......", "...#AAaaaaAaaaabb#......"]
    rows = [r.replace("F", "e").replace("b", "1") for r in rows]; foot = ["...#Aaaaaa1aaa11#.......", "..################......"] if i % 2 else ["...#aaaaaa1aaa111#......", "...###############......"]
    return pic(rows + foot, "blue slate skin slate bone", W, H)
HAND.update({r"mechakoopa\w*": h_clocksnail, r"magikoopa": h_warlock})
# outlines in the sprite's own colour are turned white like everyone else's; the colour stays inside
WHITEN = re.compile(r"(larry|morton|wendy|iggy|roy|lemmy|ludwig|wiggler_mad|lavalotus|vulcanolotus|birdo|boomboom|bowser(?!fire)|mouser|blargg_eye|magikoopa)\w*")

# ---------------------------------------------------------------- the animal cast: nobody here is a person
#   rows, materials for a-f.  Heads look at the viewer; '#' outline, k black, y yellow, letters as in pic()
HEADS = dict(
    badger=([".##.....##.", "#kk#####kk#", "#kAkkAkkAk#", ".#AkkAkkA#.", ".#AkyAykA#.", ".#AkkAkkA#.", "..#AkAkA#..", "...#AkA#...", "....###...."], "bone"),
    bear=([".###...###.", "#aB#####Ba#", "#1BBBBBBB1#", ".#BBBBBBB#.", ".#BkBBBkB#.", ".#BBCCCBB#.", ".#aCCkCCa#.", "..#aCCCa#..", "...#####..."], "wood wood skin"),
    fox=(["##.......##", "#a#.....#a#", "#Aa#####aA#", "#AAAAAAAAA#", ".#AkAAAkA#.", ".#BAAAAAB#.", "..#BBABB#..", "...#BkB#...", "....###...."], "maroon bone"),
    ram=(["..#######..", ".#BBAAABB#.", "#BbBAAABbB#", "#B#BAAAB#B#", "#bBkAAAkBb#", ".##AAAAA##.", "..#aAAAa#..", "...#aka#...", "....###...."], "iron bone"),
    owl=(["#.........#", "##.......##", "#a#######a#", "#aAAAaAAAa#", "#A#y#A#y#A#", "#A#k#A#k#A#", "#aAAAyAAAa#", ".#aaayaaa#.", "..#######.."], "coat"),
    stag=(["y.y.....y.y", "y.yy...yy.y", "yyy.....yyy", "..yy###yy..", ".##aAAAa##.", "#a#AAAAA#a#", ".#AkAAAkA#.", "..#AAAAA#..", "..#aBBBa#..", "...#BkB#...", "....###...."], "wood bone"),
    mouse=([".###...###.", "#aba###aba#", "#abaAAAaba#", ".##AAAAA##.", ".#AkAAAkA#.", ".#AAAAAAA#.", "..#AAkAA#..", "...#####..."], "iron skin"),
    hare=(["...#A#.#A#.", "...#A#.#A#.", "...#A#.#A#.", "...#A###A#.", "..#AAAAAAA#", "..#kkAAAkk#", "..#kkAAAkk#", "...#AAkAA#.", "...#k#k#k#.", "....#####.."], "bone"),
    rabbit=(["..##...##..", ".#Ab#.#bA#.", ".#Ab#.#bA#.", ".#Aa###aA#.", ".#AAAAAAA#.", ".#AkAAAkA#.", ".#AAAbAAA#.", "..#AAAAA#..", "...#####..."], "bone maroon"))
FUR = dict(badger="coal", bear="wood", fox="maroon", ram="iron", owl="coat", stag="wood", mouse="iron", hare="bone", rabbit="bone")
def head(kind, k=1):
    im = pic(*HEADS[kind]); return im.resize((im.width * k, im.height * k), Image.NEAREST) if k > 1 else im
def beast(kind, coat, W, H, i=0, bulk=0, arm="down", cx=None, base=None, robe=False, ht=None, drop=0, belt=None):
    """an animal standing on two feet in a coat; returns (image, (x, y) of its raised or forward paw)"""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); cx = W // 2 if cx is None else cx; base = H - 1 if base is None else base; hd = head(kind); ht = (ht or min(H, 31)) - drop
    top = base - ht + 1; sh = top + hd.height - 2; hw = 4 + bulk; st = i % 2; hip = base - (1 if robe else 4); fur = MAT[FUR[kind]]
    if not robe:
        for sx, up in ((-1, st), (1, 1 - st)): d.rectangle([cx + (sx * hw if sx < 0 else 1), hip - 1, cx + (-1 if sx < 0 else hw), base - up], fill=K)
    d.polygon([(cx - hw + 1, sh), (cx + hw - 1, sh), (cx + hw + (2 if robe else 1), hip), (cx - hw - (2 if robe else 1), hip)], fill=K)
    paw = (cx + hw + 2, sh + 7)
    if arm != "none": d.line([(cx - hw + 1, sh + 2), (cx - hw - 1, sh + 8)] if arm != "out" else [(cx - hw + 1, sh + 2), (cx - hw - 5, sh + 1 - 2 * st)], fill=K, width=3)
    if arm == "down": d.line([(cx + hw - 1, sh + 2), (cx + hw + 1, sh + 8)], fill=K, width=3)
    elif arm == "up": paw = (cx + hw + 3, sh - 4); d.line([(cx + hw - 1, sh + 2), paw], fill=K, width=3)
    elif arm == "fwd": paw = (cx + hw + 5, sh + 3 - st); d.line([(cx + hw - 1, sh + 3), paw], fill=K, width=3)
    elif arm == "out": paw = (cx + hw + 5, sh + 2 * st); d.line([(cx + hw - 1, sh + 2), paw], fill=K, width=3)
    guides.edge(im, WH); full = max(1, base - sh); im = shade(im, [((hip - sh) / full + .02, coat), (1, FUR[kind])] if not robe else [(1, coat)]); d = ImageDraw.Draw(im)
    if belt and not robe: d.line([(cx - hw, hip - 3), (cx + hw, hip - 3)], fill=MAT[belt][1]); d.point((cx, hip - 3), fill=COL["yellow"])
    if robe: d.line([(cx, sh + 2), (cx, base - 1)], fill=MAT[coat][2]); d.point([(cx - 1, sh + 3), (cx + 1, sh + 3)], fill=COL["yellow"])
    im.alpha_composite(hd, (max(0, min(W - hd.width, cx - hd.width // 2)), max(0, top))); return im, paw
def hammer(im, x, y, k=2):
    d = ImageDraw.Draw(im); d.line([(x, y - 1), (x, y + 3)], fill=MAT["wood"][2]); d.rectangle([x - k, y - 2 * k - 1, x + k, y - 1], fill=MAT["iron"][1], outline=WH); return im
def h_worker(s, i, n, W, H):
    kind = s.split("bro")[0]; act = "throw" in s or "spit" in s
    if kind == "flying": return beast("badger", "blue", W, H, i, 1, "out", ht=30)[0] if "platform" not in s else None
    who, coat, bulk = dict(hammer=("badger", "blue", 0), fire=("fox", "gold", 0), boomerang=("badger", "moss", 0), sledge=("bear", "blue", 2))[kind]
    arm = "up" if act and kind != "fire" else "fwd" if act else "down"
    im, (x, y) = beast(who, coat, W, H, i, bulk, arm, cx=(W // 2 - 3) if act and W > 16 else None, ht=min(H, 31) if not (kind == "sledge" and act) else 32, belt="wood")
    if act and kind in ("hammer", "sledge"): hammer(im, min(W - 4, x), max(6, y), 3 if kind == "sledge" else 2)
    if act and kind == "boomerang": ImageDraw.Draw(im).arc([x - 4, max(0, y - 6), x + 4, max(8, y + 2)], 180, 30, fill=COL["yellow"], width=2)
    if act and kind == "fire": ImageDraw.Draw(im).polygon([(W - 5, 7), (W - 1, 5), (W - 1, 9)], fill=COL["yellow"])
    return im
def h_big(s, i, n, W, H):
    if s.startswith("sumobro"): return beast("bear", "maroon", W, H, i, 4, "out" if "stomp" in s else "down", ht=31, drop=2 if "stomp" in s and i % 2 else 0, belt="gold")[0]
    if s.startswith("chargingchuck"):
        im = beast("ram", "blue", W, H, i, 3, "out" if "hurt" in s or "jump" in s else "fwd", ht=31, drop=0 if "paused" not in s else 1, belt="iron")[0]; return im.rotate(-8 if i % 2 else 8) if "hurt" in s else im
    if s == "boomboom": return beast("bear", "gold", W, H, i, 4, "out" if i % 3 else "up", ht=31, belt="maroon")[0]
    if s == "boomboom_hurt": return beast("bear", "gold", W, H, i, 4, "out", ht=26, belt="maroon")[0]
    if s == "boomboom_misc": im = hog_ball(i, "wood", 10.0, size=32); o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); o.alpha_composite(im, ((W - 32) // 2, H - 32)); return o
ELDER = dict(larry=("rabbit", "purple", 0), morton=("ram", "maroon", 2), wendy=("mouse", "blue", 0), iggy=("badger", "purple", 0), roy=("fox", "slate", 2), lemmy=("owl", "blue", 0), ludwig=("stag", "moss", 2))
def h_elder(s, i, n, W, H):
    """the seven elders of the wood, in robes, with a staff"""
    who, coat, bulk = ELDER[s.split("_")[0]]
    if s.endswith("shell") or s.endswith("jump"):                                                      # tucked up in the robe, spinning
        o = Image.new("RGBA", (W, H), (0, 0, 0, 0)); r = min(W, H) / 2 - 1.5; c = (W / 2 - .5, H - r - 1.5); d = ImageDraw.Draw(o); s0, m, l = MAT[coat]
        d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=m, outline=WH); a = 45 * i if n > 6 else 60 * i
        for k in (0, 180): d.arc([c[0] - r + 2, c[1] - r + 2, c[0] + r - 2, c[1] + r - 2], a + k, a + k + 110, fill=l, width=2)
        t = math.radians(a); d.ellipse([c[0] + 3 * math.cos(t) - 1, c[1] + 3 * math.sin(t) - 1, c[0] + 3 * math.cos(t) + 1, c[1] + 3 * math.sin(t) + 1], fill=MAT[FUR[who]][2]); return o
    act = "attack" in s; im, (x, y) = beast(who, coat, W, H, i, bulk, "up" if act else "fwd", cx=W // 2 - (3 if act else 0), ht=32 if who == "stag" else 31, robe=True); d = ImageDraw.Draw(im)
    x = min(W - 4, x); d.line([(x, max(3, y - 4)), (x, y + (6 if act else 12))], fill=MAT["wood"][2]); g = 1 + (i // 2 if act else 0); gy = max(g, y - 5)
    if act and g > 1: d.ellipse([x - g, gy - g, x + g, gy + g], outline=COL["yellow"])
    d.rectangle([x - 1, gy - 1, x, gy], fill=COL["yellow"]); return im
def h_bones(s, i, n, W, H):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); c = 8; st = i % 2; d.line([(c, 17), (c, 25)], fill=WH)
    for y, w in ((18, 3), (20, 3), (22, 2)): d.line([(c - w, y), (c + w, y)], fill=WH)
    d.line([(c - 3, 18), (c - 5, 22 + st)], fill=WH); d.line([(c + 3, 18), (c + 6, 20 + st)], fill=WH); d.line([(c - 2, 25), (c + 2, 25)], fill=WH)
    d.line([(c - 2, 26), (c - 2 - st, 30), (c + st, 31 - st)], fill=WH); d.line([(c + 2, 26), (c + 3 - st, 30), (c + 5, 31 - (1 - st))], fill=WH); hd = head("hare"); im.alpha_composite(hd, (1, 7)); return im
FOLK = [("fox", "slate"), ("badger", "blue"), ("mouse", "maroon"), ("owl", "purple"), ("rabbit", "blue"), ("bear", "moss"), ("ram", "maroon"), ("stag", "slate")]
def h_folk(s, i, n, W, H):
    k = i if s == "npc" else i // 2
    if s == "npc":
        if k < len(guides.NPCS) and guides.NPCS[k] is None: return None
        who, coat = FOLK[k % 8]; return beast(who, coat, W, H, 0, k // 8, "down", base=H - 5, ht=31, belt="wood")[0]
    who, coat = FOLK[k % 8]; im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im); d.polygon([(3, H - 1), (8, 23), (23, 23), (28, H - 1)], fill=K); guides.edge(im, WH); im = shade(im, [(1, coat)]); hd = head(who, 2); y = 24 - hd.height + (i % 2)
    im.alpha_composite(hd.crop((0, max(0, -y), hd.width, hd.height)), ((W - hd.width) // 2, max(0, y))); return im
HAND.update({r"(hammer|fire|boomerang|sledge|flying)bro\w*": h_worker, r"(sumobro|chargingchuck|boomboom)\w*": h_big, r"(larry|morton|wendy|iggy|roy|lemmy|ludwig)\w*": h_elder, r"drybones": h_bones, r"npc|dialogue_portrait": h_folk})

def h_wizard(s, i, n, W, H):
    im, (x, y) = beast("mouse", "blue", W, H, i, 1, "fwd", cx=10, ht=27, robe=True); d = ImageDraw.Draw(im); t = H - 27
    hat = pic([".....##....", "....#Ab#...", "...#AAb#...", "...#Aab##..", "..#AAaab#..", ".#yyyyyyy#.", "###########"], "blue slate"); im.alpha_composite(hat, (4, t - 4))
    d.line([(20, y - 5), (20, H - 3)], fill=MAT["wood"][2]); d.rectangle([19, y - 8, 21, y - 6], fill=COL["yellow"]); d.point([(20, y - 9), (18, y - 7), (22, y - 7)], fill=COL["yellow"]); return im
HAND["magikoopa"] = h_wizard; HAND.pop(r"magikoopa\w*", None)
