#!/usr/bin/env python3
"""Sound effects and voice stingers, synthesized from chip waveforms (pulse, triangle, noise,
Game Boy wavetable, sine, two-operator FM). Nothing is sampled.

    python mod/reskin/audio/sfx.py              # every effect -> reskin/audio/<sound>.ogg
    python mod/reskin/audio/sfx.py snd_coin     # just these
    python mod/reskin/audio/sfx.py --wav ...    # also write .wav copies to listen to

Each effect is a small recipe below built from these pieces:
    T(dur, f0, f1, osc=...)  a tone gliding f0 -> f1 Hz (noise: f = shift-clock in Hz)
    seq(a, b, ...)           one after another        mix(a, b, ...)   on top of each other
    at(x, t)                 delay x by t seconds     rep(x, n, gap)   retrigger
    lp / hp / vowel / echo / crush                    filters and effects
Loudness is matched to the sound being replaced (reskin/sound_levels.tsv).
"""
import math, os, sys
import numpy as np
from scipy import signal
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import synth
from synth import SR, PARAMS

rng = np.random.default_rng(7)

# --------------------------------------------------------------------------- building blocks
def T(dur, f0, f1=None, osc="pulse", duty=0.5, dutyto=None, vol=1.0, a=0.002, decay=None,
      release=0.01, curve="exp", vib=None, trem=None, bits=15, steps=0, table="organ",
      ratio=2.0, index=2.0, idecay=0.3):
    """a tone of dur seconds gliding f0 -> f1 Hz. decay: seconds to fade (exponential), or None =
    hold then a short release. vib=(rate Hz, depth semitones), trem=(rate Hz, depth 0..1).
    For osc='noise', f is the shift clock in Hz (high = hiss, low = crunch); bits 15 or 7."""
    n = max(1, int(dur * SR))
    t = np.arange(n) / SR
    f1 = f0 if f1 is None else f1
    if curve == "exp":
        f = f0 * (f1 / f0) ** (t / dur)
    else:
        f = f0 + (f1 - f0) * (t / dur)
    if vib:
        f = f * 2 ** (vib[1] * np.sin(2 * np.pi * vib[0] * t) / 12)
    p = dict(PARAMS, osc=osc, duty=duty, dutyto=dutyto, dutyt=dur, period=bits, table=table,
             ratio=ratio, index=index, idecay=idecay, isus=0.1)
    y = synth.osc(osc, f, p, t)
    env = np.clip(t / max(a, 1e-4), 0, 1)
    if decay:
        env = env * np.exp(-t * 4.6 / decay)
    rel = int(release * SR)
    if rel and n > rel:
        env[-rel:] *= np.linspace(1, 0, rel)
    if trem:
        env = env * (1 - trem[1] * (0.5 + 0.5 * np.sin(2 * np.pi * trem[0] * t)))
    if steps:
        env = np.round(env * steps) / steps
    return y * env * vol

def S(dur):
    return np.zeros(int(dur * SR))

def seq(*xs):
    return np.concatenate(xs)

def mix(*xs):
    n = max(len(x) for x in xs)
    out = np.zeros(n)
    for x in xs:
        out[:len(x)] += x
    return out

def at(x, t):
    return np.concatenate([np.zeros(int(t * SR)), x])

def rep(x, n, gap, decay=1.0):
    parts = []
    for k in range(n):
        parts.append(at(x * decay ** k, k * gap))
    return mix(*parts)

def lp(x, hz, order=2):
    b, a = signal.butter(order, min(hz, SR * 0.45) / (SR / 2))
    return signal.lfilter(b, a, x)

def hp(x, hz, order=2):
    b, a = signal.butter(order, hz / (SR / 2), "high")
    return signal.lfilter(b, a, x)

def bp(x, lo, hi, order=2):
    b, a = signal.butter(order, [lo / (SR / 2), min(hi, SR * 0.45) / (SR / 2)], "band")
    return signal.lfilter(b, a, x)

VOWELS = dict(a=(730, 1090, 2440), o=(570, 840, 2410), u=(300, 870, 2240), e=(530, 1840, 2480),
              i=(270, 2290, 3010), uh=(640, 1190, 2390))

def vowel(x, v, mix_dry=0.15):
    """push a buzzy source through three formant band-passes: an 8-bit 'voice'"""
    f1, f2, f3 = VOWELS[v]
    y = (bp(x, f1 * 0.8, f1 * 1.25) * 1.0 + bp(x, f2 * 0.85, f2 * 1.18) * 0.6
         + bp(x, f3 * 0.9, f3 * 1.1) * 0.25)
    return y + x * mix_dry

def echo(x, delay, fb=0.35, n=4):
    return rep(x, n + 1, delay, fb)

def crush(x, levels=16):
    return np.round(x * levels) / levels

def fade_out(x, sec=0.02):
    n = min(len(x), int(sec * SR))
    x = x.copy()
    x[-n:] *= np.linspace(1, 0, n)
    return x

def notes(names):
    """'d5 f5 a5' -> Hz list"""
    base = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)
    out = []
    for nm in names.split():
        k = base[nm[0]]
        i = 1
        while i < len(nm) and nm[i] in "#+-":
            k += 1 if nm[i] in "#+" else -1
            i += 1
        octave = int(nm[i:])
        out.append(synth.midi_hz(12 * (octave + 1) + k))
    return out

def arp(names, step, osc="pulse", duty=0.25, last=None, vol=1.0, decay=None, vib=None, **kw):
    """notes one after another, step seconds each; the last one rings for `last` seconds"""
    fs = notes(names)
    parts = []
    for i, f in enumerate(fs):
        d = (last or step) if i == len(fs) - 1 else step
        parts.append(T(d, f, osc=osc, duty=duty, vol=vol, decay=decay or (d if i == len(fs) - 1 else None),
                       vib=vib if i == len(fs) - 1 else None, **kw))
    return seq(*parts)

# --------------------------------------------------------------------------- the effects
FX = {}
def fx(name):
    def reg(fn):
        FX[name] = fn
        return fn
    return reg

# ---- interface
@fx("snd_correct")
def _():   # two bright steps up a fifth
    return seq(T(0.07, 1046, osc="pulse", duty=0.25, decay=0.2), T(0.3, 1568, osc="pulse", duty=0.25, decay=0.22))

@fx("snd_enterstage")
def _():   # minor arpeggio up into a held minor-major note: the game's signature shape
    a = arp("d4 f4 a4 d5 c#6", 0.075, duty=0.125, last=0.65, vib=(5.5, 0.15))
    return mix(echo(a, 0.16, 0.3, 3) * 0.8, at(T(0.6, 73.4, osc="tri", decay=0.5), 0.3) * 0.5)

@fx("snd_inventory")
def _():   # soft paper whoosh + bell
    wh = lp(T(0.35, 9000, 3000, osc="noise", a=0.12, decay=0.3), 4000) * 0.4
    bell = T(0.9, 880, osc="fm", ratio=3.5, index=2.5, idecay=0.2, decay=0.8) * 0.6
    return mix(wh, at(bell, 0.12))

@fx("snd_message")
def _():   # typewriter key + carriage bell
    key = mix(T(0.02, 1800, 900, osc="pulse", duty=0.5, decay=0.015), hp(T(0.03, 30000, osc="noise", decay=0.02), 2000) * 0.6)
    bell = T(0.6, 2093, osc="fm", ratio=2.76, index=1.4, idecay=0.15, decay=0.5) * 0.5
    return mix(key, at(key * 0.7, 0.07), at(bell, 0.14))

@fx("snd_move")
def _():   # cursor tick
    return T(0.05, 1318, osc="pulse", duty=0.5, decay=0.04)

@fx("snd_openpath")
def _():   # a path opens: rising glide with shimmer
    return mix(T(0.45, 330, 990, osc="pulse", duty=0.25, a=0.01, decay=0.5, vib=(12, 0.25)),
               at(T(0.3, 1980, osc="tri", decay=0.25), 0.18) * 0.4)

@fx("snd_pause")
def _():   # two stepped notes down a fourth
    return seq(T(0.09, 1175, osc="pulse", duty=0.5, steps=8, decay=0.25), T(0.4, 880, osc="pulse", duty=0.5, steps=8, decay=0.3))

@fx("snd_pmeter")
def _():   # run meter full: tiny high blip
    return T(0.1, 1760, osc="pulse", duty=0.125, decay=0.08)

@fx("snd_whistle")
def _():   # police whistle: trilled pea whistle + breath
    tone = T(0.75, 2750, 2700, osc="sine", a=0.02, vib=(28, 0.7), release=0.08)
    breath = bp(T(0.75, 40000, osc="noise", a=0.02, release=0.08), 2000, 6000) * 0.25
    return mix(tone, breath)

@fx("snd_wrong")
def _():   # buzzer
    return mix(T(0.26, 110, osc="pulse", duty=0.5, release=0.03), T(0.26, 116.5, osc="pulse", duty=0.25, release=0.03)) * 0.6

# ---- kicks: combo stomps, each one higher
for _k in range(1, 8):
    def _kick(k=_k):
        f = 180 * 2 ** ((k - 1) * 2 / 12)
        return mix(T(0.09, f * 2, f, osc="pulse", duty=0.5, decay=0.07),
                   hp(T(0.04, 22000, osc="noise", decay=0.03), 1500) * 0.5,
                   T(0.09, 120, 60, osc="sine", decay=0.07) * 0.6)
    FX["snd_kick" if _k == 1 else f"snd_kick{_k}"] = _kick

# ---- blocks and world
@fx("snd_break")
def _():   # brick bursts, rubble rattles down
    burst = mix(T(0.12, 9000, 2000, osc="noise", decay=0.1), T(0.1, 140, 60, osc="tri", decay=0.08) * 0.6)
    bits = mix(*[at(hp(T(0.04, rng.uniform(4000, 12000), osc="noise", bits=7, decay=0.03), 800) * (0.5 - 0.06 * i), 0.1 + i * rng.uniform(0.045, 0.07)) for i in range(7)])
    return mix(burst, bits)

@fx("snd_bump")
def _():   # head hits a solid block
    return mix(T(0.12, 170, 90, osc="tri", decay=0.1), T(0.02, 5000, osc="noise", decay=0.015) * 0.4)

@fx("snd_castlebreak")
def _():   # a wall gives way
    rumble = lp(T(0.9, 3000, 300, osc="noise", decay=0.7), 2500)
    boom = T(0.7, 90, 35, osc="sine", decay=0.5)
    return mix(rumble, boom * 0.9, at(T(0.3, 6000, 1500, osc="noise", bits=7, decay=0.2) * 0.4, 0.12))

@fx("snd_crumble")
def _():   # platform crumbles: falling grit
    return mix(*[at(T(0.05, 7000 - 600 * i, osc="noise", decay=0.04) * (1 - 0.08 * i), i * 0.035) for i in range(9)])

@fx("snd_door")
def _():   # old door creaks, latch clicks
    t = np.arange(int(0.85 * SR)) / SR
    wob = 210 + 45 * np.sin(2 * np.pi * 1.3 * t) + 25 * np.sin(2 * np.pi * 7.1 * t)
    creak = synth.osc("pulse", wob * (1 + 0.04 * rng.standard_normal(len(t)).cumsum() / 200), dict(PARAMS, duty=0.125), t)
    env = np.clip(t / 0.1, 0, 1) * np.clip((0.85 - t) / 0.15, 0, 1) * (0.6 + 0.4 * (np.sin(2 * np.pi * 11 * t) > 0))
    creak = bp(creak * env, 300, 3000)
    latch = mix(T(0.03, 2400, 1200, osc="pulse", duty=0.25, decay=0.02), T(0.05, 160, 80, osc="tri", decay=0.04))
    return seq(creak * 0.7, S(0.05), latch)

@fx("snd_eat")
def _():   # gulp gulp
    g = T(0.11, 500, 170, osc="tri", decay=0.1)
    return seq(g, S(0.04), g * 0.9, S(0.04), T(0.2, 420, 110, osc="tri", decay=0.18))

@fx("snd_fireball")
def _():
    return mix(T(0.13, 1200, 300, osc="pulse", duty=0.25, decay=0.1) * 0.6, T(0.13, 16000, 3000, osc="noise", decay=0.1) * 0.6)

@fx("snd_flagpole")
def _():   # sliding down the goal pole: falling stepped arpeggio
    f = np.repeat(np.geomspace(1400, 280, 24), int(0.05 * SR))
    t = np.arange(len(f)) / SR
    y = synth.osc("pulse", f, dict(PARAMS, duty=0.25), t)
    return y * np.exp(-t * 1.2) * 0.8

@fx("snd_hurt")
def _():   # hit: buzzy drop + crunch
    return mix(T(0.3, 700, 140, osc="pulse", duty=0.5, decay=0.3, vib=(30, 0.5)), T(0.08, 6000, 800, osc="noise", decay=0.07) * 0.6)

@fx("snd_jump")
def _():   # thin quick rise with a triangle body
    return mix(T(0.2, 240, 720, osc="pulse", duty=0.125, dutyto=0.25, decay=0.2), T(0.14, 180, 420, osc="tri", decay=0.12) * 0.5)

@fx("snd_lick")
def _():   # tongue lash
    return seq(T(0.08, 600, 1600, osc="pulse", duty=0.25, decay=0.08), T(0.12, 1600, 500, osc="pulse", duty=0.25, decay=0.1)) * 0.5

@fx("snd_loseyoshi")
def _():   # the hound bolts
    return seq(T(0.06, 1200, osc="pulse", duty=0.25, decay=0.08), T(0.12, 900, 450, osc="pulse", duty=0.25, decay=0.1))

@fx("snd_pickup")
def _():
    return seq(T(0.06, 520, 700, osc="pulse", duty=0.5, decay=0.08), T(0.18, 780, 1040, osc="pulse", duty=0.5, decay=0.14))

@fx("snd_rain")
def _():   # one second of rain, loops seamlessly (the game repeats it)
    n = SR
    w = rng.standard_normal(n * 2)
    hiss = lp(hp(w, 1500), 7000) * 0.25
    drops = np.zeros(n * 2)
    for _ in range(70):
        i = rng.integers(0, n * 2 - 3000)
        f = rng.uniform(1800, 4200)
        d = T(0.03, f, f * 0.7, osc="sine", decay=0.02) * rng.uniform(0.1, 0.35)
        drops[i:i + len(d)] += d
    x = hiss + drops
    # make it loop: crossfade the second second into the first
    fade = np.linspace(0, 1, n)
    return x[:n] * np.sqrt(fade) + x[n:] * np.sqrt(1 - fade)     # equal power: no dip mid-way

@fx("snd_shatter")
def _():   # glass
    pings = mix(*[at(T(0.4, f, osc="fm", ratio=2.76, index=1.2, idecay=0.1, decay=0.3) * 0.35, rng.uniform(0, 0.25)) for f in rng.uniform(2500, 6000, 7)])
    return mix(hp(T(0.35, 40000, osc="noise", bits=7, decay=0.25), 3000) * 0.7, pings)

@fx("snd_skid")
def _():
    return bp(T(0.11, 40000, osc="noise", decay=0.1, trem=(60, 0.6)), 2500, 7000)

@fx("snd_spin")
def _():   # spin jump: whirling up-down arpeggio
    t = np.arange(int(0.42 * SR)) / SR
    f = 600 * 2 ** (np.abs(((t * 22) % 2) - 1) * 1.2) * (1 + t)
    y = synth.osc("pulse", f, dict(PARAMS, duty=0.25), t) * np.exp(-t * 5)
    return mix(y * 0.7, bp(T(0.42, 30000, osc="noise", decay=0.35, trem=(22, 0.8)), 1500, 6000) * 0.4)

@fx("snd_spinstomp")
def _():
    return mix(T(0.15, 200, 60, osc="sine", decay=0.12), T(0.5, 12000, 2000, osc="noise", bits=7, decay=0.35) * 0.5,
               at(T(0.25, 1400, 2800, osc="pulse", duty=0.125, decay=0.2) * 0.3, 0.05))

@fx("snd_spit")
def _():
    return mix(T(0.06, 12000, osc="noise", decay=0.05) * 0.7, T(0.22, 700, 200, osc="pulse", duty=0.5, decay=0.2) * 0.6)

@fx("snd_stomp")
def _():   # squash
    return mix(T(0.16, 260, 70, osc="tri", decay=0.14), T(0.03, 9000, osc="noise", decay=0.02) * 0.4,
               at(T(0.12, 520, 300, osc="pulse", duty=0.25, decay=0.1) * 0.4, 0.02))

@fx("snd_stomp2")
def _():   # bouncy squash
    return mix(T(0.25, 330, 120, osc="pulse", duty=0.5, decay=0.22, vib=(18, 1.0)), T(0.06, 140, 60, osc="sine", decay=0.05))

@fx("snd_swim")
def _():   # stroke: bubbly bloop
    return mix(lp(T(0.25, 3000, 800, osc="noise", a=0.03, decay=0.2), 1800) * 0.5, T(0.2, 300, 650, osc="sine", decay=0.18, vib=(25, 1.5)) * 0.6)

@fx("snd_throw")
def _():
    return bp(T(0.25, 6000, 26000, osc="noise", a=0.05, decay=0.2), 1200, 8000)

@fx("snd_thunder")
def _():   # crack then a long rolling rumble
    crack = hp(T(0.15, 44000, osc="noise", decay=0.12), 1200)
    t = np.arange(int(2.2 * SR)) / SR
    roll = lp(T(2.2, 1800, 400, osc="noise", a=0.05, decay=2.0), 600) * (0.6 + 0.4 * np.sin(2 * np.pi * 2.3 * t + 1) ** 2)
    return mix(crack * 0.8, at(roll * 1.6, 0.05), T(1.5, 55, 40, osc="sine", a=0.05, decay=1.2) * 0.6)

@fx("snd_warp")
def _():   # down the pipe: three falling wobbles
    w = T(0.2, 520, 260, osc="pulse", duty=0.25, decay=0.2)
    return seq(w, T(0.2, 390, 195, osc="pulse", duty=0.25, decay=0.2), T(0.3, 290, 130, osc="pulse", duty=0.25, decay=0.3))

# ---- creatures
@fx("snd_blargg")
def _():   # lava beast surfaces: gurgle
    gl = lp(T(0.65, 1500, 500, osc="noise", bits=7, a=0.05, decay=0.6, trem=(14, 0.7)), 1400)
    return mix(gl, T(0.6, 160, 70, osc="pulse", duty=0.5, decay=0.5, vib=(9, 1.5)) * 0.5)

@fx("snd_boo")
def _():   # ghostly woo
    return T(0.42, 520, 390, osc="wave", table="eerie", a=0.08, decay=0.4, vib=(4.5, 0.9))

@fx("snd_boo2")
def _():
    return mix(T(0.5, 300, 470, osc="sine", a=0.1, decay=0.45, vib=(6, 1.2)), T(0.5, 452, 705, osc="sine", a=0.12, decay=0.4, vib=(6.3, 1.2)) * 0.6)

@fx("snd_bowserfall")
def _():   # the great one falls: long dive, rumble, gong
    dive = T(1.6, 900, 70, osc="pulse", duty=0.5, decay=1.6, vib=(7, 0.6)) * 0.7
    rumble = at(lp(T(1.6, 2000, 300, osc="noise", a=0.05, decay=1.4), 900) * 0.9, 1.4)
    gong = at(synth.drum("gong", 0.9), 1.45)
    out = mix(dive, rumble, gong)[:int(3.3 * SR)]
    return fade_out(out, 0.8)

@fx("snd_flames")
def _():   # fire breath roar
    t = np.arange(int(0.85 * SR)) / SR
    y = T(0.85, 9000, 2500, osc="noise", a=0.06, decay=0.8)
    return lp(y, 3500) * (0.8 + 0.2 * np.sin(2 * np.pi * 17 * t))

@fx("snd_hammer")
def _():   # spinning throw
    return bp(T(0.65, 20000, 9000, osc="noise", a=0.03, decay=0.6, trem=(16, 0.9)), 800, 5000)

@fx("snd_magic")
def _():   # a spell: sparkling whole-tone rise with echo
    a = arp("c6 d6 e6 f#6 g#6 a#6 c7", 0.045, osc="fm", ratio=3.5, index=1.5, idecay=0.08, last=0.3)
    return echo(a, 0.11, 0.35, 3) * 0.7

@fx("snd_podoboo")
def _():   # lava bubble pops up
    return T(0.2, 180, 520, osc="sine", decay=0.18, vib=(30, 0.6))

@fx("snd_swooper")
def _():   # bat swoops
    return mix(bp(T(0.3, 20000, 8000, osc="noise", a=0.05, decay=0.25, trem=(32, 0.9)), 1500, 7000),
               T(0.3, 2200, 1500, osc="sine", a=0.04, decay=0.25) * 0.2)

@fx("snd_thwomp")
def _():   # heavy idol slams down
    return mix(T(0.4, 110, 38, osc="sine", decay=0.35), lp(T(0.35, 5000, 800, osc="noise", decay=0.25), 3000) * 0.8,
               T(0.15, 75, 40, osc="tri", decay=0.12) * 0.6)

# ---- items
@fx("snd_1up")
def _():   # extra life: the game's minor-major motif, quick
    return arp("d5 f5 a5 c#6 d6", 0.06, duty=0.25, last=0.2)

@fx("snd_3up")
def _():
    return seq(arp("d5 f5 a5 c#6 d6", 0.05, duty=0.25, last=0.1), S(0.05), arp("f5 a5 c6 e6 f6", 0.05, duty=0.25, last=0.1),
               S(0.05), arp("a5 c#6 e6 g#6 a6", 0.05, duty=0.25, last=0.5, vib=(6, 0.15)))

@fx("snd_acecoin")
def _():   # large coin: double bell
    b = lambda f: T(0.35, f, osc="fm", ratio=3.5, index=2.0, idecay=0.08, decay=0.3)
    return mix(b(1760), at(b(2637), 0.08)) * 0.6

@fx("snd_chest")
def _():
    return mix(T(0.04, 900, 400, osc="pulse", duty=0.25, decay=0.03), at(T(0.12, 330, 520, osc="tri", decay=0.1), 0.04))

@fx("snd_coin")
def _():   # a coin: short tick, then a bright fifth that rings
    return seq(T(0.035, 1175, osc="pulse", duty=0.25, decay=0.05), T(0.24, 1760, osc="pulse", duty=0.25, decay=0.18)) * 0.8

@fx("snd_engine")
def _():   # putt-putt
    return rep(T(0.04, 90, 70, osc="pulse", duty=0.25, decay=0.035), 5, 0.04)

@fx("snd_explode")
def _():
    return mix(T(0.75, 7000, 500, osc="noise", decay=0.6), T(0.5, 110, 35, osc="sine", decay=0.4) * 0.9)

@fx("snd_hatch")
def _():   # egg cracks, pup chirps
    crack = mix(T(0.04, 15000, osc="noise", bits=7, decay=0.03), at(T(0.04, 11000, osc="noise", bits=7, decay=0.03), 0.07))
    chirp = T(0.18, 900, 1500, osc="pulse", duty=0.25, decay=0.16, vib=(20, 0.5))
    return mix(crack, at(chirp * 0.6, 0.2))

@fx("snd_pop")
def _():   # plop
    return T(0.2, 900, 180, osc="sine", decay=0.15)

@fx("snd_powerup")
def _():   # transformation: whole-tone climb, shimmering top
    a = arp("c5 d5 e5 f#5 g#5 a#5 c6 d6 e6", 0.05, duty=0.125, last=0.35, vib=(9, 0.3))
    return mix(a, T(0.85, 65.4, 130.8, osc="tri", decay=0.8) * 0.4)

@fx("snd_spring")
def _():   # boing
    t = np.arange(int(0.65 * SR)) / SR
    f = 220 * 2 ** (0.9 * np.sin(2 * np.pi * 9 * t) * np.exp(-t * 5) + t)
    return synth.osc("tri", f, PARAMS, t) * np.exp(-t * 5)

@fx("snd_sprout")
def _():   # an item rises out of the block
    return T(0.48, 260, 780, osc="pulse", duty=0.25, a=0.02, decay=0.5, trem=(24, 0.5))

@fx("snd_superspring")
def _():
    t = np.arange(int(0.6 * SR)) / SR
    f = 160 * 2 ** (1.0 * np.sin(2 * np.pi * 8 * t) * np.exp(-t * 4) + t * 0.8)
    boing = synth.osc("tri", f, PARAMS, t) * np.exp(-t * 4)
    return mix(boing, at(T(0.5, 500, 2000, osc="pulse", duty=0.125, decay=0.5) * 0.4, 0.45))

# ---- the hound (mount)
def _bark(f=330, length=0.13):
    src = mix(T(length, f, f * 0.7, osc="pulse", duty=0.25, a=0.005, decay=length), T(length, 9000, osc="noise", decay=length * 0.5) * 0.3)
    return vowel(src, "a", 0.2)

@fx("snd_yoshi")
def _():   # the hound's call: two barks
    return mix(_bark(300), at(_bark(340, 0.18), 0.2)) * 1.5

@fx("snd_yoshi_happy")
def _():   # happy yips, rising
    return mix(_bark(420, 0.09), at(_bark(500, 0.09), 0.14), at(_bark(600, 0.2), 0.28)) * 1.5

@fx("snd_yoshi_hurt")
def _():   # whimper
    w = T(1.6, 900, 500, osc="pulse", duty=0.125, a=0.05, decay=1.5, vib=(6.5, 0.7))
    return vowel(w, "u", 0.3) * 1.3

# ---- Vance's voice: 8-bit formant grunts instead of words
def voice(f0, f1, dur, v, vib=None, duty=0.25, decay=None, breath=0.2):
    src = mix(T(dur, f0, f1, osc="pulse", duty=duty, a=0.01, decay=decay or dur * 1.2, vib=vib, release=0.03),
              T(dur, 12000, osc="noise", a=0.005, decay=dur * 0.6) * breath)
    return vowel(src, v)

@fx("snd_eeegh")
def _():   # strain
    return voice(190, 150, 0.36, "e", vib=(11, 0.6), duty=0.125)

@fx("snd_gotcha")
def _():   # caught it: two syllables, up then down
    return seq(voice(170, 230, 0.2, "a"), voice(250, 180, 0.4, "uh"))

@fx("snd_hah")
def _():
    return voice(200, 170, 0.18, "a", breath=0.5)

@fx("snd_hello")
def _():   # studio logo chime: a warm e-piano chord
    ch = mix(*[T(0.55, f, osc="fm", ratio=1, index=1.2, idecay=0.3, decay=0.5) for f in notes("d4 f#4 a4 e5")])
    return ch * 0.5

@fx("snd_hoohoo")
def _():   # two hoots
    return seq(voice(240, 300, 0.25, "u"), S(0.08), voice(280, 360, 0.45, "u", vib=(6, 0.3)))

@fx("snd_jwin")
def _():   # triumph: rising call and a trilled landing
    return seq(voice(160, 320, 0.4, "a", duty=0.25), S(0.05),
               voice(330, 330, 1.5, "o", vib=(6, 0.5), decay=1.6))

@fx("snd_letsgo")
def _():   # call to action: three quick syllables up
    return seq(voice(180, 190, 0.14, "e"), voice(220, 230, 0.14, "e"), voice(290, 260, 0.5, "o"))

@fx("snd_lucky")
def _():
    return mix(seq(voice(220, 240, 0.2, "uh"), voice(300, 280, 0.35, "i")),
               at(arp("a6 e7", 0.06, osc="fm", ratio=3.5, index=1.5, idecay=0.1, last=0.25) * 0.4, 0.3))

@fx("snd_mamamia")
def _():   # despair: three falling sighs on a muted trumpet
    s1 = T(0.5, 392, 330, osc="pulse", duty=0.125, a=0.02, decay=0.6, vib=(5, 0.2))
    s2 = T(0.5, 349, 294, osc="pulse", duty=0.125, a=0.02, decay=0.6, vib=(5, 0.2))
    s3 = T(1.0, 311, 220, osc="pulse", duty=0.125, a=0.02, decay=1.0, vib=(4.5, 0.35))
    return lp(seq(s1, s2, s3), 3500) * 1.2

@fx("snd_ow")
def _():
    return voice(320, 160, 0.45, "o", duty=0.5)

@fx("snd_ya")
def _():
    return voice(230, 260, 0.18, "a")

@fx("snd_yah")
def _():
    return voice(210, 280, 0.3, "a", duty=0.125)

@fx("snd_yahoo")
def _():   # big leap: whoop up, call, falling echo
    return echo(seq(voice(180, 420, 0.35, "a"), voice(420, 300, 0.9, "u", vib=(6, 0.4))), 0.28, 0.3, 2)

# --------------------------------------------------------------------------- output
def levels():
    out = {}
    path = os.path.join(HERE, "..", "..", "..", "reskin", "sound_levels.tsv")
    for line in open(path).read().splitlines()[1:]:
        name, lufs, peak, sec = line.split("\t")
        out[name] = (float(lufs), float(sec))
    return out

def make(name, wav=False):
    import render
    x = FX[name]()
    x = np.asarray(x, np.float64)
    x = fade_out(x, 0.01)
    lufs, sec = levels()[name]
    target = min(max(lufs, -24.0), -8.0)
    x = synth.loudness_match(x, target, peak_db=-0.5)
    ext = ".wav" if name == "snd_hello" else ".ogg"        # the game stores this one as WAV
    path = os.path.join(render.AUDIO, name + ext)
    os.makedirs(render.AUDIO, exist_ok=True)
    render.encode(x, path, mono=True)
    if wav and ext != ".wav":     # listening copies, not used by the build
        render.encode(x, os.path.join(render.AUDIO, "wav", name + ".wav"), mono=True)
    print(f"{name}: {len(x) / SR:.2f}s (was {sec:.2f}s)  {synth.loudness(x):.1f} LUFS (target {target:.1f})")

def main(args):
    wav = "--wav" in args
    names = [a for a in args if not a.startswith("--")] or sorted(FX)
    if wav:
        import render
        os.makedirs(os.path.join(render.AUDIO, "wav"), exist_ok=True)
    for n in names:
        make(n, wav)

if __name__ == "__main__":
    main(sys.argv[1:])
