#!/usr/bin/env python3
"""Objective checks for a rendered song (nobody here can listen while composing):
per-track loudness share, clicks, and a spectrogram PNG.

    python mod/reskin/audio/inspect_song.py snd_titlemusic      -> reskin/music/roll/<name>_spec.png
"""
import os, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import render, synth
from synth import SR

def main(name):
    mid = os.path.join(render.MUSIC, "midi", name + ".mid")
    song, tracks = render.read_midi(mid)
    L = song["end"]
    print(f"{name}: {song['title']} {L:.2f}s tempo {song['tempo']:.0f}")
    parts = []
    for tr in tracks:
        y = render.render_track(tr, L, song["loop"], song["mix"])
        parts.append((tr["name"], render.lufs(y), np.abs(y).max()))
    ref = max(l for _, l, _ in parts if np.isfinite(l))
    print("  track loudness relative to the loudest track (LU; aim: melody 0, bass -2..-6,"
          " chords -5..-9, drums -5..-10, pads/drones -8..-14):")
    for n, l, pk in parts:
        print(f"  {n:10s} {l - ref:+6.1f} LU   peak {pk:.2f}")
    import soundfile as sf
    x, sr = sf.read(os.path.join(render.AUDIO, name + ".ogg"), always_2d=True)
    m = x.mean(1)
    d = np.abs(np.diff(m))
    print(f"  max sample step {d.max():.3f} (clicks show as isolated steps >> the 99.99th pct {np.percentile(d, 99.99):.3f})")
    print(f"  stereo: L rms {np.sqrt((x[:, 0] ** 2).mean()):.3f}  R rms {np.sqrt((x[:, 1] ** 2).mean()):.3f}")
    from scipy import signal
    f, t, S = signal.spectrogram(m, SR, nperseg=2048, noverlap=1536)
    S = 10 * np.log10(S + 1e-12)
    keep = f < 8000
    S = S[keep][::-1]
    S = np.clip((S - (S.max() - 80)) / 80, 0, 1)
    from PIL import Image
    img = Image.fromarray((S * 255).astype(np.uint8)).resize((1600, 400))
    out = os.path.join(render.MUSIC, "roll", name + "_spec.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.save(out)
    bands = [(0, 120), (120, 500), (500, 2000), (2000, 6000), (6000, 20000)]
    F = np.abs(np.fft.rfft(m)) ** 2
    ff = np.fft.rfftfreq(len(m), 1 / SR)
    tot = F.sum()
    print("  spectrum: " + "  ".join(f"{a}-{b}Hz {100 * F[(ff >= a) & (ff < b)].sum() / tot:.0f}%" for a, b in bands))

if __name__ == "__main__":
    for n in sys.argv[1:]:
        main(n)
