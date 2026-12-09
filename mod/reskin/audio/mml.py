"""Song text (MML dialect) -> note events -> standard MIDI file.

A song file (reskin/music/<sound name>.mml):

    title: Rain on Harbor Street
    tempo: 96              # quarter notes per minute
    meter: 4/4
    bars: 16               # every track must be exactly this long (checked)
    loop: yes              # yes: seamless loop; no: one-shot jingle (gets a tail)
    swing: 0.62            # optional: 8th-note swing (0.5 = straight, 0.66 = triplet feel)
    mix: reverb=2.2 echo=0.75 fb=0.3     # reverb seconds, echo delay in beats, echo feedback
    level: -16             # optional LUFS target (default: the original sound's loudness)

    inst lead: pulse duty=0.125 a=0.01 d=0.3 s=0.6 r=0.15 vib=0.25,5.5,0.15 vol=0.6 pan=-0.2
    inst bass: tri vol=0.9
    inst drums: kit kit=brush vol=0.6

    def A: o5 l8 d f a g f e d4          # a phrase; use it as $A
    lead: [ $A | r1 | ]2
    bass: o2 l4 d d a a | ...
    drums: l8 [k h s h]4 | ...

Notes and commands (per track):
    c d e f g a b     notes; + or # sharp, - flat (after the letter):  c+ e- f#
    4 8 16 2. 8.      length = 1/n of a whole note, dots extend; 12 / 6 / 24 = triplets
    ^8                extend the previous note (c4^16)
    &                 tie / legato into the next note (same pitch = one long note)
    r                 rest           o4  octave       < >  octave down / up
    l8                default length v0..v15 velocity  q1..q8 gate (8 = full, 7 = default)
    (c e g)4          chord (octave changes inside the parentheses stay local)
    [ ... ]3          repeat; [ a : b ]2 plays a b a (":" = skip on the last pass)
    $NAME             insert a def       _+3 _-2 _0  transpose (absolute, semitones)
    |                 bar line: checks the position is on a bar boundary
    !                 accent: next note +3 velocity
    kit tracks use drum letters instead of notes:
      k kick  s snare  x rim  p clap  h hat  j pedal-hat  o open hat  c crash  i ride  y ride bell
      t low tom  m mid tom  u high tom  w brush swish  z shaker  g gong  b wood block  n chain
"""
import re

PPQ = 480
WHOLE = PPQ * 4
NOTE_BASE = dict(c=0, d=2, e=4, f=5, g=7, a=9, b=11)
KIT = dict(k=36, s=38, x=37, p=39, h=42, j=44, o=46, c=49, i=51, y=53, t=41, m=47, u=50,
           w=25, z=70, g=52, b=76, n=54)

class MMLError(Exception):
    pass

class Song:
    def __init__(self):
        self.meta = dict(title="", tempo=120.0, meter=(4, 4), bars=0, loop=True, swing=0.5,
                         mix="", level=None)
        self.insts = {}        # name -> patch text (order kept)
        self.defs = {}
        self.tracks = {}       # name -> mml text
        self.events = {}       # name -> [(tick, dur, [pitches], vel)]

    @property
    def bar_ticks(self):
        n, d = self.meta["meter"]
        return WHOLE * n // d

    @property
    def length(self):
        return self.meta["bars"] * self.bar_ticks

def parse_file(path):
    return parse_text(open(path).read(), path)

def parse_text(text, name="<song>"):
    s = Song()
    cur = None
    for ln, raw in enumerate(text.splitlines(), 1):
        line = re.sub(r"(^|\s)#(\s.*)?$", "", raw).rstrip()     # '# comment'; c# stays a sharp
        if not line.strip():
            continue
        if raw[:1].isspace() and cur is not None:
            kind, key = cur
            if kind == "meta":
                s.meta[key] = str(s.meta[key]) + " " + line.strip()
            else:
                getattr(s, kind)[key] += " " + line.strip()
            continue
        m = re.match(r"(inst|def)\s+(\w+)\s*:\s*(.*)$", line)
        if m:
            kind = "insts" if m.group(1) == "inst" else "defs"
            getattr(s, kind)[m.group(2)] = m.group(3)
            cur = (kind, m.group(2))
            continue
        m = re.match(r"(\w+)\s*:\s*(.*)$", line)
        if not m:
            raise MMLError(f"{name}:{ln}: can't read {raw!r}")
        k, v = m.group(1), m.group(2).strip()
        cur = None
        if k in s.insts:
            s.tracks[k] = (s.tracks.get(k, "") + " " + v).strip()
            cur = ("tracks", k)
        elif k == "tempo":
            s.meta[k] = float(v)
        elif k == "meter":
            a, b = v.split("/")
            s.meta[k] = (int(a), int(b))
        elif k == "bars":
            s.meta[k] = int(v)
        elif k == "loop":
            s.meta[k] = v.lower() in ("yes", "1", "true")
        elif k == "swing":
            s.meta[k] = float(v)
        elif k == "level":
            s.meta[k] = float(v)
        elif k in ("title", "mix", "about"):
            s.meta[k] = v
            cur = ("meta", k)
            continue
        else:
            raise MMLError(f"{name}:{ln}: unknown header or undeclared track {k!r}")
    for t in s.tracks:
        kit = s.insts[t].split()[0] == "kit"
        s.events[t] = _compile(s, t, s.tracks[t], kit, name)
    for t in s.insts:
        if t not in s.tracks:
            raise MMLError(f"{name}: instrument {t!r} has no track")
    return s

def _expand(s, text, name, depth=0):
    if depth > 12:
        raise MMLError(f"{name}: defs nest too deeply")
    def rep(m):
        k = m.group(1)
        if k not in s.defs:
            raise MMLError(f"{name}: unknown def ${k}")
        return " " + _expand(s, s.defs[k], name, depth + 1) + " "
    return re.sub(r"\$(\w+)", rep, text)

def _length(tok, default):
    """'4.' -> ticks; '' -> default"""
    if not tok:
        return default
    m = re.fullmatch(r"(\d+)(\.*)", tok)
    if not m:
        raise MMLError(f"bad length {tok!r}")
    n = int(m.group(1))
    if WHOLE % n:
        raise MMLError(f"length {n} does not divide a whole note")
    base = WHOLE // n
    total, add = base, base
    for _ in m.group(2):
        add //= 2
        total += add
    return total

TOKEN = re.compile(r"""
    (?P<rep_open>\[) | (?P<rep_close>\](\d*)) | (?P<rep_break>:) |
    (?P<bar>\|) | (?P<accent>!) | (?P<tie>&) |
    (?P<chord>\(([^)]*)\)(\d*\.*)) |
    (?P<ext>\^(\d+\.*)) |
    (?P<oct>o(\d)) | (?P<up>>) | (?P<down><) |
    (?P<len>l(\d+\.*)) | (?P<vel>v(\d+)) | (?P<gate>q(\d)) |
    (?P<tr>_([+-]?\d+)) |
    (?P<note>([a-gr])([+#-]*)(\d*\.*)) |
    (?P<ws>\s+)
""", re.X)

def _tokens(text, name, track, kit):
    out, pos = [], 0
    kit_re = re.compile(r"([kspxhjocimytuwzgbnr])(\d*\.*)")
    while pos < len(text):
        if kit:
            m = kit_re.match(text, pos)
            if m:
                out.append(("drum", m.group(1), m.group(2)))
                pos = m.end()
                continue
        m = TOKEN.match(text, pos)
        if not m:
            raise MMLError(f"{name} [{track}]: can't read at ...{text[pos:pos+24]!r}")
        pos = m.end()
        k = m.lastgroup
        if k == "ws":
            continue
        if k == "rep_close":
            out.append((k, int(m.group(m.re.groupindex[k] + 1) or 2)))
        elif k == "chord":
            i = m.re.groupindex[k]
            out.append((k, m.group(i + 1), m.group(i + 2)))
        elif k in ("ext", "oct", "len", "vel", "gate", "tr"):
            out.append((k, m.group(m.re.groupindex[k] + 1)))
        elif k == "note":
            i = m.re.groupindex["note"]
            out.append((k, m.group(i + 1), m.group(i + 2), m.group(i + 3)))
        else:
            out.append((k,))
    return out

def _unroll(toks, name, track):
    """expand [ ... ]n repeats (with ':' breaks)"""
    def block(i):
        out = []
        while i < len(toks):
            t = toks[i]
            if t[0] == "rep_open":
                body, i = block(i + 1)
                if i >= len(toks) or toks[i][0] != "rep_close":
                    raise MMLError(f"{name} [{track}]: '[' without ']'")
                n = toks[i][1]
                brk = [j for j, b in enumerate(body) if b == ("rep_break",)]
                for r in range(n):
                    if brk and r == n - 1:
                        out += body[:brk[0]]
                    else:
                        out += [b for b in body if b != ("rep_break",)]
                i += 1
            elif t[0] == "rep_close":
                return out, i
            else:
                out.append(t)
                i += 1
        return out, i
    out, i = block(0)
    if i < len(toks):
        raise MMLError(f"{name} [{track}]: ']' without '['")
    return out

def _compile(s, track, text, kit, name):
    toks = _unroll(_tokens(_expand(s, text, name), name, track, kit), name, track)
    octave, deflen, vel, gate, trans = 4, PPQ, 11, 7, 0
    tick, ev, accent, tie = 0, [], False, False
    bar = s.bar_ticks
    def velocity(v, acc):
        return max(1, min(127, int(round((min(v + (3 if acc else 0), 15) + 1) * 8 - 1))))
    def add(pitches, dur):
        nonlocal tick, accent, tie
        if pitches is None:
            tick += dur
            tie = accent = False
            return
        if tie and ev and ev[-1][0] + ev[-1][1] == tick and ev[-1][2] == pitches:
            t0, d0, p0, v0, g0 = ev[-1]
            ev[-1] = (t0, d0 + dur, p0, v0, g0)
        else:
            ev.append((tick, dur, pitches, velocity(vel, accent), 8 if tie else gate))
        tie = accent = False
        tick += dur
    for t in toks:
        k = t[0]
        if k == "oct":
            octave = int(t[1])
        elif k == "up":
            octave += 1
        elif k == "down":
            octave -= 1
        elif k == "len":
            deflen = _length(t[1], deflen)
        elif k == "vel":
            vel = int(t[1])
        elif k == "gate":
            gate = int(t[1])
        elif k == "tr":
            trans = int(t[1])
        elif k == "accent":
            accent = True
        elif k == "tie":
            if ev and ev[-1][0] + ev[-1][1] == tick:
                t0, d0, p0, v0, _ = ev[-1]
                ev[-1] = (t0, d0, p0, v0, 8)
            tie = True
        elif k == "ext":
            d = _length(t[1], deflen)
            if not ev or ev[-1][0] + ev[-1][1] != tick:
                tick += d                       # extending a rest
            else:
                t0, d0, p0, v0, g0 = ev[-1]
                ev[-1] = (t0, d0 + d, p0, v0, g0)
                tick += d
        elif k == "bar":
            if tick % bar:
                b, rem = divmod(tick, bar)
                raise MMLError(f"{name} [{track}]: bar line in bar {b + 1}, {rem / PPQ:g} beats in "
                               f"(expected a whole bar)")
        elif k == "drum":
            dur = _length(t[2], deflen)
            add(None if t[1] == "r" else [KIT[t[1]]], dur)
        elif k == "note":
            letter, acc, ln = t[1], t[2], t[3]
            dur = _length(ln, deflen)
            if letter == "r":
                add(None, dur)
                continue
            p = 12 * (octave + 1) + NOTE_BASE[letter] + trans
            p += acc.count("+") + acc.count("#") - acc.count("-")
            add([p], dur)
        elif k == "chord":
            body, ln = t[1], t[2]
            o = octave
            ps = []
            for m in re.finditer(r"([<>])|o(\d)|([a-g])([+#-]*)", body):
                if m.group(1):
                    o += 1 if m.group(1) == ">" else -1
                elif m.group(2):
                    o = int(m.group(2))
                else:
                    ps.append(12 * (o + 1) + NOTE_BASE[m.group(3)] + trans
                              + m.group(4).count("+") + m.group(4).count("#") - m.group(4).count("-"))
            add(sorted(ps), _length(ln, deflen))
        else:
            raise MMLError(f"{name} [{track}]: unexpected {k}")
    if s.meta["bars"] and tick != s.length:
        b, rem = divmod(tick, bar)
        raise MMLError(f"{name} [{track}]: track is {b} bars + {rem / PPQ:g} beats long, "
                       f"song is {s.meta['bars']} bars")
    return ev

# --------------------------------------------------------------------------- swing + MIDI
def swing_warp(tick, ratio):
    """move off-beat 8ths later (ratio 0.5 = straight)"""
    if abs(ratio - 0.5) < 1e-6:
        return tick
    beat, u = divmod(tick, PPQ)
    half = PPQ / 2
    if u <= half:
        u2 = u * (2 * ratio)
    else:
        u2 = 2 * ratio * half + (u - half) * 2 * (1 - ratio)
    return beat * PPQ + u2

GM_PROGRAM = dict(pulse=80, saw=81, tri=38, sine=79, wave=19, noise=122, fm=4, kit=0)

def to_midi(s, path):
    """write the song as a type-1 MIDI file. Patch texts ride along as text events so the
    renderer reproduces the sound exactly; program numbers are GM look-alikes for other players."""
    import mido
    mid = mido.MidiFile(type=1, ticks_per_beat=PPQ)
    cond = mido.MidiTrack()
    mid.tracks.append(cond)
    cond.append(mido.MetaMessage("track_name", name=s.meta["title"] or "song", time=0))
    cond.append(mido.MetaMessage("set_tempo", tempo=int(round(60e6 / s.meta["tempo"])), time=0))
    n, d = s.meta["meter"]
    cond.append(mido.MetaMessage("time_signature", numerator=n, denominator=d, time=0))
    cond.append(mido.MetaMessage("text", text="song: loop=%d mix=%s level=%s" % (
        s.meta["loop"], s.meta["mix"].replace(" ", ","), s.meta["level"]), time=0))
    cond.append(mido.MetaMessage("marker", text="loop_end" if s.meta["loop"] else "end", time=s.length))
    cond.append(mido.MetaMessage("end_of_track", time=0))
    chans = [c for c in range(16) if c != 9]
    for i, (tname, patch) in enumerate(s.insts.items()):
        from synth import parse_patch
        pp = parse_patch(patch)
        kit = pp["osc"] == "kit" or patch.split()[0] == "kit"
        ch = 9 if kit else chans[i % len(chans)]
        sw = s.meta["swing"] if pp["swing"] is None else pp["swing"]
        tr = mido.MidiTrack()
        mid.tracks.append(tr)
        tr.append(mido.MetaMessage("track_name", name=tname, time=0))
        tr.append(mido.MetaMessage("text", text="patch: " + patch, time=0))
        tr.append(mido.Message("program_change", channel=ch, program=GM_PROGRAM.get(patch.split()[0], 80), time=0))
        tr.append(mido.Message("control_change", channel=ch, control=10,
                               value=max(0, min(127, int(64 + pp["pan"] * 63))), time=0))
        msgs = []
        for tick, dur, ps, vel, gate in s.events[tname]:
            on = swing_warp(tick, sw)
            full = swing_warp(tick + dur, sw) - on
            g = 1.0 if (kit or gate >= 8) else (pp["gate"] if gate == 7 else gate / 8.0)
            off = on + max(1, full * g)
            for p in ps:
                msgs.append((int(round(on)), 1, mido.Message("note_on", channel=ch, note=p, velocity=vel)))
                msgs.append((int(round(off)), 0, mido.Message("note_off", channel=ch, note=p, velocity=0)))
        msgs.sort(key=lambda m: (m[0], m[1]))
        last = 0
        for at, _, m in msgs:
            tr.append(m.copy(time=at - last))
            last = at
        tr.append(mido.MetaMessage("end_of_track", time=max(0, s.length - last)))
    mid.save(path)
    return mid

# --------------------------------------------------------------------------- checks
NAMES = "C C# D D# E F F# G G# A A# B".split()

def report(s):
    """warnings a composer should look at: range, semitone clashes held between parts"""
    out = []
    for t, ev in s.events.items():
        if s.insts[t].split()[0] == "kit":
            continue
        ps = [p for e in ev for p in e[2]]
        if ps and (min(ps) < 24 or max(ps) > 108):
            out.append(f"[{t}] range {min(ps)}..{max(ps)} looks odd")
    # minor 2nd / minor 9th clashes: two notes in different tracks, overlapping >= a beat
    tonal = {t: ev for t, ev in s.events.items() if s.insts[t].split()[0] not in ("kit", "noise")}
    names = list(tonal)
    clashes = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            for ta, da, pa, _, _ in tonal[a]:
                for tb, db, pb, _, _ in tonal[b]:
                    ov = min(ta + da, tb + db) - max(ta, tb)
                    if ov < PPQ:
                        continue
                    for x in pa:
                        for y in pb:
                            if abs(x - y) in (1, 13):
                                bar, rem = divmod(max(ta, tb), s.bar_ticks)
                                clashes.append(f"bar {bar + 1} beat {rem / PPQ + 1:g}: {a} {NAMES[x % 12]} vs {b} {NAMES[y % 12]}")
    if clashes:
        out.append(f"{len(clashes)} held semitone clash(es): " + "; ".join(clashes[:6]) + (" ..." if len(clashes) > 6 else ""))
    return out
