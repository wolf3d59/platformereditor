#!/usr/bin/env python3
"""Prototype: turn a plain character strip into a ghost ("ghast") with simulated hair and cloak,
and shrink ordinary characters to one-block "normals".  Writes reskin/preview/ghast_proto.png
and .gif; nothing here is in the game yet.

    python mod/reskin/ghast.py

Ghast, per walk frame (all baked into the sprite; the game just plays the frames):
  * spectral palette: the figure is repainted on a cold four-shade ramp, face white, eyes hollow
  * hair: Verlet strands pinned to the head, blown back by a headwind with a little turbulence
  * cloak: two longer Verlet chains from the shoulders, filled between, hem dissolving in dither
  * fading legs: below the hip the body thins out through an ordered-dither mask and sways
The simulation runs round the walk cycle until it repeats, so the baked loop has no pop.
Normals: rows are removed, never resampled - the head keeps every row, the body loses the rows
that add least - so a 32px character becomes a 16px one with a big head and crisp pixels.
"""
import io, math, os, sys, zipfile
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..", "..")
sys.path.insert(0, HERE)
from gb import BAYER

DARK, MID, PALE, WHITE = (12, 14, 30, 255), (86, 108, 160, 255), (176, 200, 232, 255), (255, 255, 255, 255)

def strip(zname, member, n):
    with zipfile.ZipFile(os.path.join(ROOT, "char", zname)) as z: im = Image.open(io.BytesIO(z.read(member))).convert("RGBA")
    return [im.crop((i * im.width // n, 0, (i + 1) * im.width // n, im.height)) for i in range(n)]

class Chain:
    """A string of points joined by links of fixed length: one hair strand, or one edge of the cloak.
    Point 0 is pinned to the body; the others are free.  Simulated with Verlet integration: a point
    has no stored velocity, its velocity IS the difference between where it is and where it was."""

    def __init__(self, n, seg, anchor):
        # start hanging straight down from the anchor: point i sits i links below it
        self.p = [[anchor[0], anchor[1] + i * seg] for i in range(n)]   # positions now
        self.q = [p[:] for p in self.p]                                 # positions one step ago
        self.seg = seg                                                  # rest length of every link, in pixels

    def step(self, anchor, wind, gravity, damp=0.86):
        # --- 1. move every free point: new = old + (old - older) * damping + forces
        for i in range(1, len(self.p)):
            x, y = self.p[i]
            vx = (x - self.q[i][0]) * damp      # velocity = distance travelled last step, x
            vy = (y - self.q[i][1]) * damp      # ... and y.  damp < 1 bleeds energy off: air resistance
            self.q[i] = [x, y]                  # remember the present position as "one step ago"
            self.p[i] = [x + vx + wind[0],      # keep going, plus the wind's sideways push
                         y + vy + wind[1] + gravity]   # plus the wind's lift and the pull of gravity (y grows downward)
        # --- 2. the points have drifted apart or together; pull each link back to its rest length.
        #        Fixing one link disturbs its neighbours, so the pass is repeated; 6 passes is stiff enough.
        for _ in range(6):
            self.p[0] = list(anchor)            # the root never leaves the body
            for i in range(1, len(self.p)):
                ax, ay = self.p[i - 1]; bx, by = self.p[i]
                d = math.hypot(bx - ax, by - ay) or 1e-6     # current length of this link
                k = (d - self.seg) / d                       # fraction of the link that is surplus (negative if too short)
                if i == 1:
                    # the first link hangs off the pinned root, so only its far end may move: all of the correction
                    self.p[i] = [bx - (bx - ax) * k, by - (by - ay) * k]
                else:
                    # otherwise both ends give way equally: each moves half the surplus along the link
                    self.p[i - 1] = [ax + (bx - ax) * k * 0.5, ay + (by - ay) * k * 0.5]
                    self.p[i] = [bx - (bx - ax) * k * 0.5, by - (by - ay) * k * 0.5]


def ghast(frames, W=32, H=32, ox=14, wind=1.0, eyes=True):
    """frames: the source character's animation (RGBA, figure about 8 wide, 21 tall, feet on the last row).
    Returns the same animation as a ghost on W x H canvases.  ox = canvas x of the source frame's centre
    column; wind scales the headwind (1 = walking pace, negative = blown forward, 0 = still air)."""
    n = len(frames)
    sub = 8                                     # simulation steps per animation frame (small steps keep the chains stable)
    out = []
    boxes = [f.getbbox() for f in frames]       # (left, top, right, bottom) of the visible pixels in each frame

    def anchors(i):
        """where hair and cloak are attached in frame i, in canvas pixels"""
        b = boxes[i]
        x0 = ox - 12 + b[0]                     # canvas x of the figure's left edge (source frames are 24 wide: centre column 12)
        top = H - frames[i].height + b[1]       # canvas y of the top of the head (frames are bottom-aligned on the canvas)
        # five hair roots, one per pixel across the top of the head; the two outer ones sit a pixel lower (round skull)
        hair_roots = [(x0 + 1 + k, top + (0 if 0 < k < 4 else 1)) for k in range(5)]
        # two cloak roots at the shoulders, 8 rows below the top of the head: back edge and front edge
        cloak_roots = [(x0, top + 8), (x0 + 5, top + 8)]
        return hair_roots, cloak_roots

    ha, ca = anchors(0)
    # hair: 5 strands of 5, 6 or 7 points (uneven lengths look messier), links 1.6 px long
    hair = [Chain(5 + k % 3, 1.6, a) for k, a in enumerate(ha)]
    # cloak: 2 chains of 8 points, links 2 px long -> a cloth about 14 px long when it hangs straight
    cloak = [Chain(8, 2.0, a) for a in ca]

    t = 0                                       # simulation clock, in steps
    for loop in range(10):                      # play the animation 10 times over...
        for i in range(n):
            for s in range(sub):
                t += 1
                ha, ca = anchors(i)             # the head bobs with the walk; the roots follow it
                for k, c in enumerate(hair):
                    c.step(ha[k],
                           (-0.22 * wind                               # steady headwind: pushes the strand backwards (-x)
                            + 0.14 * math.sin(t * 0.37 + k * 1.9),     # gusts: a sine in time, a different phase per strand
                            -0.06                                      # slight lift, so the hair floats instead of hanging
                            + 0.12 * math.sin(t * 0.23 + k)),          # vertical flutter at another frequency, so strands cross
                           0.06)                                       # almost no gravity: hair is light
                for k, c in enumerate(cloak):
                    c.step(ca[k],
                           (-0.13 * wind                               # the cloak catches less wind than the hair
                            + 0.07 * math.sin(t * 0.19 + k * 2.4),     # slow billow, the two edges out of phase so the cloth ripples
                            0.04 * math.sin(t * 0.31 + k)),            # a little vertical flap
                           0.42)                                       # much heavier than hair: it hangs and drags
            # ...and only draw the 10th pass.  By then the chains have forgotten their straight-down start and
            # are swinging in step with the walk, so the last frame flows back into the first without a jump.
            if loop < 9: continue

            im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)

            # ---- cloak: the area between the two chains
            a, b = cloak[0].p, cloak[1].p
            d.polygon([tuple(p) for p in a] + [tuple(p) for p in reversed(b)], fill=MID)   # down one edge, back up the other
            d.line([tuple(p) for p in a], fill=PALE)                 # trailing edge catches the light
            d.line([tuple(p) for p in b], fill=DARK)                 # inner edge in shadow, separates cloak from body
            px = im.load()
            # the hem dissolves: going down the cloak, an ever larger share of its pixels is deleted.
            # (y - start) / 9 rises from 0 to 1 over 9 rows; a pixel survives while that stays below its own
            # threshold 0.5 + BAYER, and BAYER is a fixed 4x4 pattern of 16 evenly spread values (-0.47..+0.47),
            # so the holes form a regular dither that gets denser row by row instead of random noise
            for y in range(H):
                for x in range(W):
                    if px[x, y][3] and (y - (a[0][1] + 7)) / 9 > 0.5 + BAYER[y % 4][x % 4]:
                        px[x, y] = (0, 0, 0, 0)

            # ---- the figure itself, copied pixel by pixel from the source frame
            f = frames[i]; b0 = boxes[i]
            top = b0[1]                          # source row of the top of the head
            hip = top + 12                       # source row of the hips: above it she is solid, below it she fades
            for y in range(f.height):
                # below the hips each row is shifted sideways by a sine of its height (a standing wave down the legs);
                # i * pi/2 advances the wave a quarter turn per animation frame, so over 4 frames it travels once round
                sway = int(round(1.2 * math.sin((y - hip) * 0.9 + i * math.pi / 2))) if y > hip else 0
                for x in range(f.width):
                    c = f.getpixel((x, y))
                    if c[3] == 0: continue       # empty pixel in the source
                    fade = (y - hip) / max(1, b0[3] - hip)       # 0 at the hips, 1 at the soles
                    # same dither trick as the hem: the further down, the more pixels are dropped,
                    # so the legs thin out into nothing and she seems to float
                    if y > hip and fade > 0.62 + BAYER[y % 4][x % 4] * 1.1: continue
                    lum = (c[0] * 3 + c[1] * 6 + c[2]) / 10      # brightness of the source pixel (green counts most, as the eye sees it)
                    # three-way repaint: black outline -> mid blue (black would vanish at night), skin -> white, clothes -> pale
                    col = MID if lum < 20 else WHITE if lum > 150 else PALE
                    X, Y = ox - 12 + x + sway, H - f.height + y   # source pixel -> canvas pixel
                    if 0 <= X < W and 0 <= Y < H: px[X, Y] = col

            # ---- hollow eyes: two dark pixels on the face, 3 rows below the top of the head (not when seen from behind)
            hx, hy = ox - 12 + b0[0], H - f.height + top
            for ex in (4, 6):
                if 0 <= hx + ex < W and eyes: px[hx + ex, hy + 3] = DARK

            # ---- hair last, over everything: each strand is a 1-pixel line through its points, alternately white and pale
            for k, c in enumerate(hair):
                d.line([tuple(p) for p in c.p], fill=WHITE if k % 2 == 0 else PALE)
            out.append(im)
    return out

def shrink(frame, target=16, head_rows=9):
    """Halve a figure's height by deleting rows, never by resampling: every remaining pixel is an original pixel.
    The head keeps all its rows (faces do not survive losing rows); the body pays for the whole reduction."""
    b = frame.getbbox()
    rows = list(range(b[1], b[3]))                    # the rows that contain the figure, top to bottom
    head, body = rows[:head_rows], rows[head_rows:]   # first head_rows rows are the head
    px = frame.load(); row = lambda y: tuple(px[x, y] for x in range(frame.width))
    need = target - len(head)                         # how many body rows there is room for
    # cost of losing a row = how many of its pixels differ from the row above it.
    # A row identical to its neighbour (cost 0) carries no information: deleting it changes nothing visible.
    cost = [(sum(1 for u, v in zip(row(y), row(y - 1)) if u != v), y) for y in body]
    keep = set(body)
    # rows we would pick if we simply took every (len/need)-th row: an even spread keeps the proportions
    even = set(body[int(i * len(body) / need)] for i in range(need))
    for c, y in sorted(cost):                         # cheapest rows first
        if len(keep) <= need: break
        # drop a row if it is not one of the evenly spread picks, or if it is an exact repeat of the row above
        if y not in even or len(keep) - 1 >= need and c == 0: keep.discard(y)
    keep = sorted(keep)
    while len(keep) > need: keep.pop(len(keep) // 2)  # still too many: take the rest out of the middle (the torso)
    ys = (head + keep)[-target:]
    out = Image.new("RGBA", (frame.width, target), (0, 0, 0, 0))
    for j, y in enumerate(ys):                        # stack the surviving rows, feet on the bottom row
        out.paste(frame.crop((0, y, frame.width, y + 1)), (0, target - len(ys) + j))
    return out

# ---------------------------------------------------------------- the game's poses
ELF = ("NES ELF Female Free Files.zip", "NES ELF Female Free Files/Char 1/Type 1/%s.png")
GPOSE = dict(  # game pose -> (strip or single frame, frames, wind strength, facing camera/back?)
    walk=("Walk/Walk_Strip_East", 4, 1.0), run=("Run/Run_Strip_East", 4, 1.6), jump=("Jump/Jump_East_0", 1, 0.3), runjump=("Jump/Jump_East_0", 1, 1.6),
    skid=("Hurt/Hurt_East_0", 1, -1.2), climb=("Walk/Walk_Strip_North", 4, 0.0), swim=("Run/Run_Strip_East", 4, 1.2), hold=("Walk/Walk_Strip_East", 4, 1.0),
    carry=("Walk/Walk_Strip_East", 4, 1.0), duck=("Idle/Idle_Strip_East", 1, 0.2), goal=("Attack/Attack_East_0", 1, 0.2), warp=("Idle/Idle_Strip_South", 4, 0.0),
    slide=("Hurt/Hurt_East_0", 1, 1.4), kick=("Attack/Attack_East_0", 1, 0.8), ride=("Idle/Idle_Strip_East", 1, 0.8), shoot=("Attack/Attack_East_0", 1, 0.6),
    pull=("Attack/Attack_East_0", 1, 0.2), dead=("Hurt/Hurt_East_0", 1, 0.0), idle=("Idle/Idle_Strip_East", 4, 0.2))
GFALL = dict(swim2="swim", swim3="swim", shoot2="shoot", ducking="duck", spin="jump", fly="runjump", float="jump", fall="jump",
             flap="runjump", wallclimb="climb", melee="kick", roll="duck")
_G = {}
def ghast_pose(pose, i, W, H):
    """frame i of the ghast in one of the game's poses, on a WxH sprite (feet on the bottom row)"""
    pose = pose if pose in GPOSE else GFALL.get(pose, "idle")
    if (pose, W, H) not in _G:
        key, n, wind = GPOSE[pose]
        fr = strip(ELF[0], ELF[1] % key, 4 if "Strip" in key else 1)[:n]
        if pose in ("skid",): fr = [f.transpose(Image.FLIP_LEFT_RIGHT) for f in fr]
        ox = 11 if W <= 18 else W // 2 + 3                    # narrow sprites: the body sits forward so the trail has room
        frames = ghast(fr, W, H, ox, wind, eyes="North" not in key)
        if pose in ("duck", "roll"): frames = [_crouch(f) for f in frames]
        _G[(pose, W, H)] = frames
    f = _G[(pose, W, H)]; return f[i % len(f)]
def _crouch(f):
    b = f.getbbox(); body = shrink(f.crop((0, b[1], f.width, b[3])), min(16, b[3] - b[1]), 9)
    o = Image.new("RGBA", f.size, (0, 0, 0, 0)); o.alpha_composite(body, (0, f.height - body.height)); return o

NORMALS = {"agent": ("SMS Adventure Character 'Agent' Free Files.zip", "SMS Adventure Character 'Agent' Free Files/SMS_Adv_Walk_strip4.png", 9),
           "renegade": ("NES BRAWLER Character Renegade FREE FILES.zip", "NES BRAWLER Character Renegade FREE FILES/NES_Renegade_Walk_1_strip4.png", 9),
           "elf": ("NES ELF Male Free Files.zip", "NES ELF Male Free Files/Char 1/Type 1/Walk/Walk_Strip_East.png", 8)}
def normal(kind, i, suit=None):
    """frame i of a one-block-tall ordinary person (16x16, feet on the bottom row)"""
    if kind not in _G:
        z, m, head = NORMALS[kind]; fr = strip(z, m, 4)
        if suit: fr = [suit(f) for f in fr]
        out = []
        for f in fr:
            sm = shrink(f, 16, head); b = sm.getbbox(); sm = sm.crop((b[0], 0, b[2], 16))
            o = Image.new("RGBA", (16, 16), (0, 0, 0, 0)); sm = sm.crop((max(0, (sm.width - 16) // 2), 0, max(0, (sm.width - 16) // 2) + min(16, sm.width), 16))
            o.alpha_composite(sm, ((16 - sm.width) // 2, 0)); out.append(o)
        _G[kind] = out
    return _G[kind][i % 4]

def main():
    elf = strip("NES ELF Female Free Files.zip", "NES ELF Female Free Files/Char 1/Type 1/Walk/Walk_Strip_East.png", 4)
    g = ghast(elf)
    normals = {
        "agent": strip("SMS Adventure Character 'Agent' Free Files.zip", "SMS Adventure Character 'Agent' Free Files/SMS_Adv_Walk_strip4.png", 4),
        "renegade": strip("NES BRAWLER Character Renegade FREE FILES.zip", "NES BRAWLER Character Renegade FREE FILES/NES_Renegade_Walk_1_strip4.png", 4),
        "elf": strip("NES ELF Male Free Files.zip", "NES ELF Male Free Files/Char 1/Type 1/Walk/Walk_Strip_East.png", 4),
    }
    small = {k: [shrink(f, head_rows=9 if k != "elf" else 8) for f in v] for k, v in normals.items()}
    bg = Image.open(os.path.join(ROOT, "reskin", "art", "gen_bg", "bg_classic.png")).convert("RGBA").crop((100, 300, 260, 400))
    z = 6; gif = []
    for i in range(4):
        s = bg.copy(); d = ImageDraw.Draw(s); d.rectangle([0, 84, 160, 100], fill=(60, 64, 80, 255)); d.line([0, 84, 160, 84], fill=WHITE)
        s.alpha_composite(elf[i], (2, 52)); s.alpha_composite(g[i], (26, 52))
        x = 70
        for k in ("agent", "renegade", "elf"):
            s.alpha_composite(normals[k][i], (x, 52)); s.alpha_composite(small[k][i], (x + 14, 68)); x += 30
        gif.append(s.resize((s.width * z, s.height * z), Image.NEAREST).convert("RGB"))
    sheet = Image.new("RGB", (gif[0].width, gif[0].height * 2 + 4), (0, 0, 0)); sheet.paste(gif[0], (0, 0)); sheet.paste(gif[2], (0, gif[0].height + 4))
    out = os.path.join(ROOT, "reskin", "preview")
    sheet.save(os.path.join(out, "ghast_proto.png"))
    gif[0].save(os.path.join(out, "ghast_proto.gif"), save_all=True, append_images=gif[1:], duration=140, loop=0)
    print("wrote ghast_proto.png / .gif")

if __name__ == "__main__":
    main()
