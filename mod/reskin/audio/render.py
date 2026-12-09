#!/usr/bin/env python3
"""Compile the song texts to MIDI and render the MIDI files with the chip synth.

    python mod/reskin/audio/render.py                  # every reskin/music/*.mml
    python mod/reskin/audio/render.py snd_music_land   # just these
    python mod/reskin/audio/render.py --mid some.mid   # render any MIDI file made by mml.py
    options: --roll (piano-roll PNGs in reskin/music/roll/), --wav (also a .wav in reskin/audio/wav/)

Outputs
    reskin/music/midi/<sound>.mid     the MIDI (source of truth for the notes; DAW-editable:
                                      each track carries its synth patch as a text event)
    reskin/audio/<sound>.ogg          what goes into the exe (mod/build.py --audio reskin/audio)

Loops are rendered seamlessly: the song is rendered twice back to back and the second pass is
kept, so the tails of the last notes and the reverb are already at its start. Loudness is matched
to the original sound it replaces (reskin/sound_levels.tsv) unless the song sets level:.
"""
import math, os, subprocess, sys, tempfile
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import synth, mml
from synth import SR

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
MUSIC = os.path.join(ROOT, "reskin", "music")
AUDIO = os.path.join(ROOT, "reskin", "audio")

def levels():
    out = {}
    path = os.path.join(ROOT, "reskin", "sound_levels.tsv")
    if os.path.exists(path):
        for line in open(path).read().splitlines()[1:]:
            name, lufs, peak, sec = line.split("\t")
            out[name] = dict(lufs=float(lufs), peak=float(peak), sec=float(sec))
    return out

# --------------------------------------------------------------------------- MIDI reading
def read_midi(path):
    import mido
    mid = mido.MidiFile(path)
    # tempo map from all tracks
    tempos = []
    for tr in mid.tracks:
        t = 0
        for m in tr:
            t += m.time
            if m.type == "set_tempo":
                tempos.append((t, m.tempo))
    tempos.sort()
    if not tempos or tempos[0][0] != 0:
        tempos.insert(0, (0, 500000))
    def sec(tick):
        s, last_t, last_tempo = 0.0, 0, tempos[0][1]
        for tt, tempo in tempos[1:]:
            if tt >= tick:
                break
            s += (tt - last_t) * last_tempo / 1e6 / mid.ticks_per_beat
            last_t, last_tempo = tt, tempo
        return s + (tick - last_t) * last_tempo / 1e6 / mid.ticks_per_beat
    song = dict(loop=True, mix={}, level=None, end=None, title=os.path.basename(path), tempo=60e6 / tempos[0][1])
    tracks = []
    for ti, tr in enumerate(mid.tracks):
        t, name, patch, prog, notes, on = 0, f"track{ti}", None, None, [], {}
        chan = None
        for m in tr:
            t += m.time
            if m.type == "track_name":
                name = m.name
                if ti == 0:
                    song["title"] = m.name
            elif m.type == "text" and m.text.startswith("patch: "):
                patch = m.text[7:]
            elif m.type == "text" and m.text.startswith("song: "):
                for kv in m.text[6:].split():
                    k, v = kv.split("=", 1)
                    if k == "loop":
                        song["loop"] = v == "1"
                    elif k == "level":
                        song["level"] = None if v == "None" else float(v)
                    elif k == "mix":
                        for item in filter(None, v.split(",")):
                            a, b = item.split("=")
                            song["mix"][a] = float(b)
            elif m.type == "marker" and m.text in ("loop_end", "end"):
                song["end"] = sec(t)
                song["loop"] = m.text == "loop_end"
            elif m.type == "program_change":
                prog = m.program
            elif m.type == "note_on" and m.velocity > 0:
                on.setdefault((m.channel, m.note), []).append((t, m.velocity))
                chan = m.channel
            elif m.type in ("note_off", "note_on"):
                lst = on.get((m.channel, m.note))
                if lst:
                    t0, v = lst.pop(0)
                    notes.append((sec(t0), sec(t), m.note, v))
        if notes:
            if patch is None:
                patch = default_patch(prog, chan)
            tracks.append(dict(name=name, patch=synth.parse_patch(patch), notes=sorted(notes)))
    if song["end"] is None:
        song["end"] = max(n[1] for tr in tracks for n in tr["notes"])
    return song, tracks

def default_patch(prog, chan):
    """for MIDI files without our patch text: a rough GM -> chip mapping"""
    if chan == 9:
        return "kit"
    prog = prog or 0
    if prog < 8:   return "fm ratio=1 index=1.5 idecay=0.6 a=0.002 d=0.8 s=0.2 r=0.3"
    if prog < 24:  return "wave table=organ a=0.01 s=0.9 r=0.1"
    if prog < 32:  return "pulse duty=0.25 a=0.002 d=0.3 s=0.3 r=0.1"
    if prog < 40:  return "tri a=0.002 s=0.9 r=0.05 vol=0.9"
    if prog < 56:  return "saw uni=3 lp=2500 a=0.15 s=0.8 r=0.4 vol=0.4"
    if prog < 80:  return "pulse duty=0.125 vib=0.2,5,0.12 a=0.03 s=0.7 r=0.15"
    if prog < 88:  return "pulse duty=0.5 a=0.005 s=0.7 r=0.1"
    if prog < 96:  return "saw uni=3 lp=1800 a=0.3 s=0.8 r=0.6 vol=0.35"
    return "pulse duty=0.25 a=0.01 s=0.6 r=0.2"

# --------------------------------------------------------------------------- rendering
def render_track(tr, length, loop, mix):
    """-> mono dry signal (n,) of the track, already including loop wrap copies"""
    p = tr["patch"]
    tail = 4.0
    n = int((length * (2 if loop else 1) + tail) * SR) + 1
    y = np.zeros(n)
    notes = tr["notes"]
    kit = p["osc"] == "kit"
    # group chords (same start) for arpeggio patches
    groups = []
    for nt in notes:
        if groups and abs(groups[-1][0][0] - nt[0]) < 1e-4:
            groups[-1].append(nt)
        else:
            groups.append([nt])
    prev = None
    for gi, g in enumerate(groups):
        start = g[0][0]
        if kit:
            for s0, e0, note, v in g:
                name = synth.GM_DRUMS.get(note)
                if not name:
                    continue
                hit = synth.drum(name, (v / 127.0) ** 1.4, p["kit"])
                _place(y, hit, s0, length, loop)
            continue
        if p["arp"] > 0 and len(g) > 1:
            s0, e0 = g[0][0], max(x[1] for x in g)
            v = max(x[3] for x in g)
            out = synth.voice(p, g[0][2], e0 - s0, (v / 127.0) ** 1.5, pitches=[x[2] for x in g])
            _place(y, out, s0, length, loop)
            continue
        for s0, e0, note, v in g:
            gate = e0 - s0
            q = p
            if p["mono"] and gi + 1 < len(groups):
                nxt = groups[gi + 1][0][0]
                if nxt < e0 + p["r"]:
                    gate = min(gate, nxt - s0)
                    q = dict(p, r=min(p["r"], max(nxt - s0 - gate, 0.0) + 0.004))
            out = synth.voice(q, note, gate, (v / 127.0) ** 1.5,
                              prev_note=prev if (p["mono"] and p["glide"] > 0) else None)
            _place(y, out, s0, length, loop)
            prev = note
    return y * p["vol"]

def _place(buf, x, start, length, loop):
    for k in ((0, 1) if loop else (0,)):
        i = int(round((start + k * length) * SR))
        m = min(len(x), len(buf) - i)
        if m > 0:
            buf[i:i + m] += x[:m]

def render(song, tracks):
    L = song["end"]
    loop = song["loop"]
    mix = song["mix"]
    beat = 60.0 / song.get("tempo", 120)
    dry = None
    rev_send = echo_send = None
    for tr in tracks:
        y = render_track(tr, L, loop, mix)
        p = tr["patch"]
        gl, gr = synth.pan_gains(p["pan"])
        st = np.stack([y * gl, y * gr], 1) * math.sqrt(2)
        if dry is None:
            dry = np.zeros_like(st); rev_send = np.zeros_like(st); echo_send = np.zeros_like(st)
        dry += st
        rev_send += st * p["rev"]
        echo_send += st * p["echo"]
    out = dry.copy()
    if mix.get("reverb", 1.8) > 0 and np.abs(rev_send).max() > 0:
        wet = synth.reverb(rev_send, mix.get("reverb", 1.8))
        out += wet[:len(out)] * mix.get("wet", 0.6)
    if np.abs(echo_send).max() > 0:
        d = mix.get("echo", 0.75) * beat
        wet = synth.echo(echo_send, d, mix.get("fb", 0.35))
        out += wet[:len(out)]
    from scipy import signal
    b, a = signal.butter(2, 28 / (SR / 2), "high")
    out = signal.lfilter(b, a, out, axis=0)
    if loop:
        n = int(round(L * SR))
        out = out[n: 2 * n]
    else:
        n = int(round(L * SR))
        env = np.abs(out).max(1)
        thr = env.max() * 10 ** (-60 / 20)
        last = np.nonzero(env > thr)[0]
        end = min(len(out), max(n, (last[-1] if len(last) else n) + int(0.05 * SR)))
        out = out[:end]
        fade = min(int(0.25 * SR), end - n) if end > n else 0
        if fade > 0:
            out[-fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    return out

def encode(x, path, mono=False):
    """float array -> ogg (libvorbis) or wav, by extension"""
    import soundfile as sf
    if mono and x.ndim == 2:
        x = x.mean(1)
    x = np.clip(x, -1, 1)
    if path.endswith(".wav"):
        sf.write(path, x, SR, subtype="PCM_16")
        return
    with tempfile.TemporaryDirectory() as d:
        w = os.path.join(d, "x.wav")
        sf.write(w, x, SR, subtype="PCM_16")
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", w, "-c:a", "libvorbis",
                        "-q:a", "3", path], check=True)

def lufs(x):
    import pyloudnorm as pyln
    try:
        return pyln.Meter(SR, block_size=min(0.4, len(x) / SR * 0.99)).integrated_loudness(x)
    except Exception:
        return float("nan")

def piano_roll(song, tracks, path):
    from PIL import Image, ImageDraw
    L = song["end"]
    W, H = 1600, 520
    img = Image.new("RGB", (W, H), (12, 12, 16))
    dr = ImageDraw.Draw(img)
    cols = [(230, 80, 90), (90, 200, 120), (90, 140, 240), (230, 200, 80), (200, 110, 230), (80, 210, 220), (240, 150, 80), (170, 170, 170)]
    beat = 60.0 / song["tempo"]
    for b in range(int(L / beat) + 1):
        x = int(b * beat / L * W)
        dr.line([(x, 0), (x, H)], fill=(40, 40, 48) if b % 4 else (70, 70, 85))
    for i, tr in enumerate(tracks):
        c = cols[i % len(cols)]
        kit = tr["patch"]["osc"] == "kit"
        for s0, e0, note, v in tr["notes"]:
            yv = H - 6 - (note - 24) * 6 if not kit else H - 6 - (note - 20) * 2
            dr.rectangle([int(s0 / L * W), yv - 2, max(int(s0 / L * W) + 2, int(e0 / L * W)), yv + 2], fill=c)
        dr.text((6, 6 + 12 * i), tr["name"], fill=c)
    img.save(path)

def build(name, opts):
    src = os.path.join(MUSIC, name + ".mml")
    os.makedirs(os.path.join(MUSIC, "midi"), exist_ok=True)
    os.makedirs(AUDIO, exist_ok=True)
    song_txt = mml.parse_file(src)
    for w in mml.report(song_txt):
        print(f"  ! {name}: {w}")
    mid = os.path.join(MUSIC, "midi", name + ".mid")
    mml.to_midi(song_txt, mid)
    return render_file(mid, name, opts)

def render_file(mid, name, opts):
    song, tracks = read_midi(mid)
    out = render(song, tracks)
    lv = levels().get(name)
    target = song["level"] if song["level"] is not None else (min(max(lv["lufs"], -21.0), -13.0) if lv else -16.0)
    out = synth.loudness_match(out, target, peak_db=-1.0)
    path = os.path.join(AUDIO, name + ".ogg")
    encode(out, path)
    if "--wav" in opts:                       # listening copy, not used by the build
        os.makedirs(os.path.join(AUDIO, "wav"), exist_ok=True)
        encode(out, os.path.join(AUDIO, "wav", name + ".wav"))
    if "--roll" in opts:
        os.makedirs(os.path.join(MUSIC, "roll"), exist_ok=True)
        piano_roll(song, tracks, os.path.join(MUSIC, "roll", name + ".png"))
    print(f"{name}: {song['title']!r} {len(out) / SR:.2f}s {'loop' if song['loop'] else 'once'} "
          f"{lufs(out):.1f} LUFS (target {target:.1f}) peak {20 * math.log10(np.abs(out).max() + 1e-9):.1f} dB "
          f"-> {os.path.relpath(path, ROOT)} ({os.path.getsize(path) // 1024} KB)")
    return out

def main(args):
    opts = [a for a in args if a.startswith("--")]
    names = [a for a in args if not a.startswith("--")]
    if "--mid" in opts:
        for m in names:
            render_file(m, os.path.splitext(os.path.basename(m))[0], opts)
        return
    if not names:
        names = sorted(f[:-4] for f in os.listdir(MUSIC) if f.endswith(".mml"))
    bad = 0
    for n in names:
        try:
            build(n, opts)
        except mml.MMLError as e:
            print("ERROR", e)
            bad += 1
    if bad:
        sys.exit(1)

if __name__ == "__main__":
    main(sys.argv[1:])
