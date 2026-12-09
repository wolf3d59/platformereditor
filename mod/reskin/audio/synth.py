"""Chip-style synthesis shared by the MIDI renderer (render.py) and the sound effects (sfx.py).

Everything is generated here from basic waveforms; no samples are used.

Oscillators (osc=)
  pulse   band-limited pulse, duty 0.125 / 0.25 / 0.5 / 0.75 (NES / Game Boy square channels)
  saw     band-limited sawtooth (GBA-era synth leads and pads)
  tri     4-bit stepped triangle, 32 steps per cycle (NES triangle channel)
  sine    pure sine
  wave    Game Boy style 32-sample 4-bit wavetable (table=organ|hollow|bass|reed|eerie|...)
  noise   linear-feedback shift register noise; the note sets the clock (period=15 or 7 bits)
  fm      two-operator FM (sine carrier + sine modulator with its own decay): bells, e-piano

A voice is described by a Patch (a dict of parameters, written as text like
"pulse duty=0.25 a=0.01 d=0.2 s=0.6 r=0.1 vib=0.25,5.5,0.15"); see PARAMS below.
"""
import math
import numpy as np
from scipy import signal

SR = 44100
rng = np.random.default_rng(1234)

# --------------------------------------------------------------------------- patches
PARAMS = dict(
    osc="pulse",      # oscillator, see above
    duty=0.5,         # pulse duty; may be swept with dutyto= / dutyt=
    dutyto=None,      # duty at the end of dutyt seconds (pulse-width sweep)
    dutyt=0.5,
    pwm=0.0,          # pulse-width modulation depth (added to duty, sine at pwmrate Hz)
    pwmrate=0.0,
    table="organ",    # wavetable name for osc=wave
    period=15,        # noise LFSR length: 15 (hiss) or 7 (metallic)
    ratio=2.0,        # fm: modulator frequency ratio
    index=2.0,        # fm: modulation index at note start
    idecay=0.4,       # fm: seconds for the index to fall to isus of its start
    isus=0.15,
    a=0.005, d=0.15, s=0.7, r=0.08,   # envelope: attack, decay, sustain level, release
    steps=0,          # quantize the envelope to this many levels (16 = Game Boy), 0 = smooth
    vib=None,         # vibrato: delay seconds, rate Hz, depth semitones
    bend=0.0,         # pitch starts this many semitones off ...
    bendt=0.05,       # ... and glides to the note over this many seconds
    detune=0.0,       # cents
    uni=1,            # unison voices (pads); spread by unidet cents
    unidet=8.0,
    oct=0,            # octave shift applied to every note
    lp=0.0, hp=0.0,   # 2-pole low / high pass (Hz), 0 = off
    drive=0.0,        # tanh saturation amount
    vol=0.7,          # track volume
    pan=0.0,          # -1 left .. +1 right
    rev=0.15,         # reverb send
    echo=0.0,         # echo send
    gate=0.92,        # default note length fraction (MML q overrides)
    arp=0.0,          # >0: chords on this track are played as one arpeggiated voice at this rate (Hz)
    swing=None,       # per-track swing override
    kit="std",        # drum kit flavour for osc=kit: std | brush
    mono=0,           # 1: a new note cuts the previous one on this track (true chip channel)
    glide=0.0,        # with mono: seconds to glide from the previous note's pitch
)

def parse_patch(text):
    """'pulse duty=0.25 vib=0.2,5,0.1 vol=0.6' -> dict (missing keys from PARAMS)"""
    p = dict(PARAMS)
    for tok in text.split():
        if "=" not in tok:
            p["osc"] = tok
            continue
        k, v = tok.split("=", 1)
        if k not in PARAMS:
            raise ValueError(f"unknown patch parameter {k!r} in {text!r}")
        if k in ("osc", "table", "kit"):
            p[k] = v
        elif k == "vib":
            p[k] = tuple(float(x) for x in v.split(","))
            assert len(p[k]) == 3, "vib=delay,rate,depth"
        elif k in ("uni", "period", "steps", "oct", "mono"):
            p[k] = int(v)
        else:
            p[k] = float(v)
    return p

# --------------------------------------------------------------------------- oscillators
def _blep(t, dt):
    out = np.zeros_like(t)
    m = t < dt
    x = t[m] / dt[m]
    out[m] = x + x - x * x - 1.0
    m = t > 1.0 - dt
    x = (t[m] - 1.0) / dt[m]
    out[m] = x * x + x + x + 1.0
    return out

def phase_of(freq, phase0=None):
    """cumulative phase (cycles) for a per-sample frequency array"""
    ph = np.cumsum(freq / SR)
    ph -= ph[0]
    ph += rng.random() if phase0 is None else phase0
    return ph

WAVETABLES = {   # 32 x 4-bit (0..15), Game Boy wave channel style
    "organ":  [8, 11, 13, 14, 15, 14, 13, 11, 10, 11, 12, 12, 11, 9, 7, 6, 6, 7, 8, 7, 5, 3, 2, 3, 4, 4, 3, 1, 0, 1, 2, 5],
    "hollow": [15, 15, 15, 15, 14, 12, 9, 6, 3, 1, 0, 0, 0, 0, 1, 3, 6, 9, 12, 14, 15, 15, 15, 14, 12, 9, 6, 3, 1, 0, 0, 1],
    "bass":   [15, 15, 14, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 0, 1, 2, 4, 6, 8, 10, 12, 13, 14, 15, 15, 15, 15],
    "reed":   [8, 15, 15, 12, 8, 4, 2, 3, 6, 9, 11, 11, 9, 6, 4, 3, 4, 6, 8, 9, 9, 8, 6, 5, 5, 6, 7, 7, 6, 4, 1, 0],
    "eerie":  [7, 10, 13, 15, 13, 10, 7, 5, 6, 9, 12, 12, 9, 6, 3, 1, 0, 2, 5, 8, 9, 8, 5, 2, 1, 2, 4, 6, 6, 5, 4, 5],
    "glass":  [8, 13, 15, 13, 8, 3, 1, 3, 8, 12, 14, 12, 8, 4, 2, 4, 8, 11, 12, 11, 8, 5, 4, 5, 8, 10, 10, 10, 8, 6, 6, 6],
    "buzz":   [15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0, 15, 13, 11, 9, 7, 5, 3, 1, 12, 9, 6, 3, 0, 4, 8, 12],
}

_LFSR = {}
def lfsr(bits):
    if bits not in _LFSR:
        n = (1 << bits) - 1
        reg, out = 1, np.empty(n, np.float32)
        for i in range(n):
            b = (reg ^ (reg >> 1)) & 1
            reg = (reg >> 1) | (b << (bits - 1))
            out[i] = 1.0 if reg & 1 else -1.0
        _LFSR[bits] = out
    return _LFSR[bits]

def osc(kind, freq, p, t):
    """one oscillator. freq: per-sample Hz array; t: time array (s)"""
    if kind == "pulse":
        ph = phase_of(freq) % 1.0
        dt = np.minimum(freq / SR, 0.5)
        duty = np.full_like(t, p["duty"])
        if p["dutyto"] is not None:
            duty = p["duty"] + (p["dutyto"] - p["duty"]) * np.clip(t / max(p["dutyt"], 1e-4), 0, 1)
        if p["pwm"]:
            duty = duty + p["pwm"] * np.sin(2 * np.pi * p["pwmrate"] * t)
        duty = np.clip(duty, 0.05, 0.95)
        y = np.where(ph < duty, 1.0, -1.0)
        y += _blep(ph, dt) - _blep((ph - duty) % 1.0, dt)
        return y - (2 * duty - 1)
    if kind == "saw":
        ph = phase_of(freq) % 1.0
        dt = np.minimum(freq / SR, 0.5)
        return 2 * ph - 1 - _blep(ph, dt)
    if kind == "tri":
        ph = phase_of(freq) % 1.0
        v = np.floor(np.where(ph < 0.5, ph * 2, 2 - ph * 2) * 15.999)       # 4-bit, 32 steps
        y = v / 7.5 - 1.0
        return _smooth(y, 9000)                                             # tame top-end aliasing
    if kind == "sine":
        return np.sin(2 * np.pi * phase_of(freq))
    if kind == "wave":
        tab = np.array(WAVETABLES[p["table"]], np.float64)
        tab = tab / 7.5 - 1.0
        tab -= tab.mean()
        ph = phase_of(freq) % 1.0
        return _smooth(tab[(ph * 32).astype(np.int64) % 32], 7000)
    if kind == "noise":
        seq = lfsr(int(p["period"]))
        ph = phase_of(freq, phase0=rng.integers(0, len(seq)))
        return seq[ph.astype(np.int64) % len(seq)].astype(np.float64)
    if kind == "fm":
        ph = phase_of(freq)
        idx = p["index"] * (p["isus"] + (1 - p["isus"]) * np.exp(-t * 4.6 / max(p["idecay"], 1e-3)))
        return np.sin(2 * np.pi * ph + idx * np.sin(2 * np.pi * ph * p["ratio"]))
    raise ValueError("unknown oscillator " + kind)

def _smooth(y, hz):
    b, a = signal.butter(1, hz / (SR / 2))
    return signal.lfilter(b, a, y)

# --------------------------------------------------------------------------- envelopes
def envelope(p, gate, total):
    """ADSR; gate = seconds the key is held, total = samples to produce"""
    t = np.arange(total) / SR
    A, D, S, R = max(p["a"], 1e-4), max(p["d"], 1e-4), p["s"], max(p["r"], 1e-4)
    att = np.clip(t / A, 0, 1)
    dec = S + (1 - S) * np.exp(-np.maximum(t - A, 0) * 4.6 / D)
    env = np.where(t < A, att, dec)
    gi = min(int(gate * SR), total - 1)
    if gi < total:
        lvl = env[gi] if gi >= 0 else 0.0
        tr = t[gi:] - t[gi]
        env[gi:] = lvl * np.exp(-tr * 6.9 / R)
    if p["steps"]:
        env = np.round(env * p["steps"]) / p["steps"]
    return env

def pitch_curve(p, f0, t, gate, prev_f=None):
    """per-sample frequency: base pitch, bend-in / glide, vibrato"""
    semis = np.zeros_like(t)
    if prev_f is not None and p["glide"] > 0:
        st = 12 * math.log2(prev_f / f0)
        semis += st * np.exp(-t * 4.6 / p["glide"])
    elif p["bend"]:
        semis += p["bend"] * np.exp(-t * 4.6 / max(p["bendt"], 1e-3))
    if p["vib"]:
        dl, rate, depth = p["vib"]
        ramp = np.clip((t - dl) / 0.15, 0, 1)
        semis += depth * ramp * np.sin(2 * np.pi * rate * np.maximum(t - dl, 0))
    if p["detune"]:
        semis += p["detune"] / 100.0
    return f0 * 2 ** (semis / 12.0)

def filt(y, p):
    if p["lp"] > 0:
        b, a = signal.butter(2, min(p["lp"], SR * 0.45) / (SR / 2))
        y = signal.lfilter(b, a, y)
    if p["hp"] > 0:
        b, a = signal.butter(2, p["hp"] / (SR / 2), "high")
        y = signal.lfilter(b, a, y)
    if p["drive"] > 0:
        k = 1 + 6 * p["drive"]
        y = np.tanh(y * k) / np.tanh(k)
    return y

def midi_hz(n):
    return 440.0 * 2 ** ((n - 69) / 12.0)

def voice(p, note, gate, vel=1.0, prev_note=None, pitches=None):
    """render one note (mono float array). note: MIDI number (float ok); gate: seconds held.
    pitches: list of MIDI notes to arpeggiate (p['arp'] Hz) instead of a single note."""
    total = int((gate + p["r"]) * SR) + 64
    t = np.arange(total) / SR
    n = note + 12 * p["oct"]
    if pitches:
        ps = [x + 12 * p["oct"] for x in pitches]
        step = (np.floor(t * p["arp"]).astype(np.int64)) % len(ps)
        f = midi_hz(np.array(ps, np.float64)[step])
        f = pitch_curve(dict(p, bend=0.0, glide=0.0), 1.0, t, gate) * f
    else:
        f = pitch_curve(p, midi_hz(n), t, gate,
                        None if prev_note is None else midi_hz(prev_note + 12 * p["oct"]))
    if p["osc"] == "noise":
        f = f * 16.0      # noise: note sets the shift clock, a few octaves above the pitch
    y = np.zeros(total)
    nu = max(1, p["uni"])
    for k in range(nu):
        det = 0.0 if nu == 1 else (k / (nu - 1) - 0.5) * 2 * p["unidet"]
        y += osc(p["osc"], f * 2 ** (det / 1200.0), p, t)
    y /= math.sqrt(nu)
    y *= envelope(p, gate, total)
    y = filt(y, p)
    return y * vel

# --------------------------------------------------------------------------- drums
def drum(name, vel=1.0, kit="std"):
    """chip drum hits made from noise, pulses and pitch-swept triangles"""
    def seg(dur):
        return np.arange(int(dur * SR)) / SR
    def sweep_tone(f0, f1, dur, kind="tri", decay=None, duty=0.5):
        t = seg(dur)
        f = f1 + (f0 - f1) * np.exp(-t * 4.6 / (dur * 0.35))
        p = dict(PARAMS, duty=duty)
        y = osc(kind, f, p, t)
        return y * np.exp(-t * 4.6 / (decay or dur))
    def hiss(dur, clock=SR * 0.8, bits=15, decay=None, att=0.0, lp=0, hp=0):
        t = seg(dur)
        seq = lfsr(bits)
        idx = (np.arange(len(t)) * clock / SR).astype(np.int64) + rng.integers(0, len(seq))
        y = seq[idx % len(seq)].astype(np.float64)
        env = np.exp(-t * 4.6 / (decay or dur))
        if att:
            env *= np.clip(t / att, 0, 1)
        y = y * env
        if lp:
            b, a = signal.butter(2, lp / (SR / 2)); y = signal.lfilter(b, a, y)
        if hp:
            b, a = signal.butter(2, hp / (SR / 2), "high"); y = signal.lfilter(b, a, y)
        return y
    def mix(*parts):
        n = max(len(x) for x, _ in parts)
        out = np.zeros(n)
        for x, g in parts:
            out[:len(x)] += x * g
        return out

    brush = kit == "brush"
    if name == "kick":
        y = mix((sweep_tone(170, 42, 0.22, "sine"), 1.0), (sweep_tone(120, 40, 0.18, "tri"), 0.35),
                (hiss(0.012, clock=SR, decay=0.01), 0.25))
    elif name == "snare":
        if brush:
            y = mix((hiss(0.16, clock=SR * 0.9, decay=0.15, att=0.004, lp=6000, hp=900), 0.6),
                    (sweep_tone(220, 170, 0.06, "tri"), 0.25))
        else:
            y = mix((hiss(0.2, clock=SR * 0.7, decay=0.16, lp=9000, hp=500), 0.75),
                    (sweep_tone(260, 160, 0.09, "pulse", duty=0.5), 0.35))
    elif name == "rim":
        y = mix((sweep_tone(1700, 1500, 0.025, "pulse", duty=0.25), 0.5), (hiss(0.02, decay=0.015, hp=2000), 0.4))
    elif name == "clap":
        parts = []
        for k, dly in enumerate((0.0, 0.011, 0.022)):
            h = hiss(0.14 if k == 2 else 0.02, clock=SR * 0.6, decay=0.12 if k == 2 else 0.012, lp=5000, hp=800)
            parts.append((np.concatenate([np.zeros(int(dly * SR)), h]), 0.6))
        y = mix(*parts)
    elif name == "hat":
        y = hiss(0.05, clock=SR, bits=7 if not brush else 15, decay=0.035, hp=6000) * (0.6 if brush else 1.0)
    elif name == "pedal":
        y = hiss(0.04, clock=SR, bits=7, decay=0.03, att=0.006, hp=5000) * 0.7
    elif name == "openhat":
        y = hiss(0.35, clock=SR, bits=7, decay=0.3, hp=5500)
    elif name == "crash":
        y = mix((hiss(1.6, clock=SR, bits=15, decay=1.4, hp=3500), 0.8), (hiss(0.9, clock=SR * 0.5, bits=7, decay=0.6, hp=4000), 0.3))
    elif name == "ride":
        y = mix((hiss(0.5, clock=SR, bits=7, decay=0.45, hp=7000), 0.4),
                (sweep_tone(3150, 3100, 0.4, "pulse", duty=0.125, decay=0.35), 0.12),
                (sweep_tone(4400, 4380, 0.3, "pulse", duty=0.5, decay=0.2), 0.06))
    elif name == "bell":
        y = mix((sweep_tone(2350, 2340, 0.6, "pulse", duty=0.25, decay=0.5), 0.25),
                (sweep_tone(3520, 3500, 0.5, "pulse", duty=0.5, decay=0.35), 0.15))
    elif name in ("tomlo", "tommid", "tomhi"):
        f = dict(tomlo=110, tommid=150, tomhi=200)[name]
        y = mix((sweep_tone(f * 1.8, f, 0.3, "tri"), 1.0), (hiss(0.04, clock=SR * 0.3, decay=0.03, lp=3000), 0.2))
    elif name == "swish":       # brush sweep
        y = hiss(0.32, clock=SR * 0.8, decay=0.2, att=0.12, lp=5000, hp=1200) * 0.5
    elif name == "shaker":
        y = hiss(0.07, clock=SR, decay=0.05, att=0.02, hp=5000) * 0.6
    elif name == "gong":        # low tam-tam for the deep ones
        y = mix((hiss(3.0, clock=SR * 0.12, bits=7, decay=2.6, att=0.05, lp=1800, hp=80), 0.6),
                (sweep_tone(82, 78, 3.0, "sine", decay=2.5), 0.5),
                (sweep_tone(123, 120, 2.5, "tri", decay=1.8), 0.2))
    elif name == "block":       # wood block / clock tick
        y = sweep_tone(1050, 1000, 0.05, "sine", decay=0.035)
    elif name == "chain":       # metallic rattle
        parts = []
        for k in range(5):
            h = hiss(0.05, clock=SR * (0.5 + 0.1 * k), bits=7, decay=0.03, hp=3000)
            parts.append((np.concatenate([np.zeros(int(k * 0.028 * SR)), h]), 0.5 / (1 + k * 0.3)))
        y = mix(*parts)
    else:
        raise ValueError("unknown drum " + name)
    return y * vel

# GM drum notes -> drum names (MML kit letters map onto these numbers)
GM_DRUMS = {35: "kick", 36: "kick", 37: "rim", 38: "snare", 39: "clap", 40: "snare", 41: "tomlo", 43: "tomlo",
            42: "hat", 44: "pedal", 45: "tommid", 46: "openhat", 47: "tommid", 48: "tomhi", 50: "tomhi",
            49: "crash", 57: "crash", 51: "ride", 59: "ride", 53: "bell", 52: "gong", 25: "swish", 70: "shaker",
            76: "block", 77: "block", 54: "chain"}

# --------------------------------------------------------------------------- effects
def reverb_ir(seconds=2.0, predelay=0.02, bright=0.5):
    n = int((seconds * 1.2 + predelay) * SR)
    t = np.arange(n) / SR
    out = []
    for ch in range(2):
        w = rng.standard_normal(n)
        b, a = signal.butter(1, 2500 / (SR / 2))
        dark = signal.lfilter(b, a, w) * 2.0
        env_d = np.exp(-6.9 * t / seconds)
        env_b = np.exp(-6.9 * t / (seconds * 0.45))
        ir = dark * env_d + bright * w * env_b
        ir[: int(predelay * SR)] = 0
        ir *= np.clip((t - predelay) / 0.01, 0, 1)        # soften the onset
        out.append(ir)
    ir = np.stack(out, 1)
    return ir / np.sqrt((ir ** 2).sum() / 2)

def reverb(x, seconds=2.0, predelay=0.02):
    """x: (n, 2) send buffer -> wet (n + tail, 2)"""
    ir = reverb_ir(seconds, predelay)
    return np.stack([signal.fftconvolve(x[:, c], ir[:, c]) for c in range(2)], 1)

def echo(x, delay, fb=0.35, repeats=8):
    """ping-pong echo, darker each repeat. x: (n, 2)"""
    d = int(delay * SR)
    n = len(x) + d * repeats
    out = np.zeros((n, 2))
    cur = x.mean(1)
    b, a = signal.butter(1, 3500 / (SR / 2))
    g = 1.0
    for k in range(1, repeats + 1):
        cur = signal.lfilter(b, a, cur)
        g *= fb
        ch = k % 2
        out[k * d: k * d + len(cur), ch] += cur * g
        out[k * d: k * d + len(cur), 1 - ch] += cur * g * 0.35
    return out

def pan_gains(pan):
    a = (pan + 1) * math.pi / 4
    return math.cos(a), math.sin(a)

def soft_limit(x, ceiling=0.89):
    """gentle knee above 0.7 * ceiling, never above ceiling"""
    k = 0.7 * ceiling
    ax = np.abs(x)
    over = ax > k
    y = x.copy()
    y[over] = np.sign(x[over]) * (k + (ceiling - k) * np.tanh((ax[over] - k) / (ceiling - k)))
    return y

def loudness(x):
    """integrated loudness (LUFS); for short sounds the gating block shrinks to fit, the same way
    reskin/sound_levels.tsv was measured from the original sounds"""
    import pyloudnorm as pyln
    dur = len(x) / SR
    try:
        v = pyln.Meter(SR, block_size=min(0.4, dur * 0.99)).integrated_loudness(x)
    except Exception:
        v = float("nan")
    if not np.isfinite(v):
        v = 20 * math.log10(np.sqrt((x ** 2).mean()) + 1e-12) - 0.7
    return v

def loudness_match(x, lufs, peak_db=-1.0):
    """scale x to the loudness lufs, then limit peaks (two passes: limiting lowers loudness)"""
    y = x
    for _ in range(2):
        y = y * 10 ** ((lufs - loudness(y)) / 20)
        y = soft_limit(y, 10 ** (peak_db / 20))
    return y
