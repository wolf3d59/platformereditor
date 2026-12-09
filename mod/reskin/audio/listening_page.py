#!/usr/bin/env python3
"""Builds a listening page for the whole soundtrack and every sound effect:
reskin/listen/index.html + reskin/listen/a/<sound>.mp3 (MP3 plays in every browser).

    python mod/reskin/audio/listening_page.py
"""
import html, json, os, re, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mml, render

OUT = os.path.join(render.ROOT, "reskin", "listen")

GROUPS = [
    ("Title and main theme", ["snd_titlemusic", "snd_music_land"]),
    ("Level themes", ["snd_music_blocks", "snd_music_athletic", "snd_music_under", "snd_music_water", "snd_music_swim",
                      "snd_music_forest", "snd_music_railroad", "snd_music_road", "snd_music_safari", "snd_music_subcon",
                      "snd_music_tower", "snd_music_wine", "snd_music_yoshi", "snd_music_factory", "snd_music_volcano",
                      "snd_music_choco", "snd_music_circuit", "snd_music_ghost", "snd_music_airship", "snd_music_fort",
                      "snd_music_castle"]),
    ("Short stages", ["snd_music_grass", "snd_music_desert", "snd_music_beach", "snd_music_giant", "snd_music_ground",
                      "snd_music_sky", "snd_music_ice", "snd_music_pipe", "snd_music_dark", "snd_music_subcon_cave",
                      "snd_music_musicbox", "snd_palacemusic", "snd_music_bonus", "snd_bonusmusic"]),
    ("Battles", ["snd_hammerbattle", "snd_music_boss", "snd_music_subcon_boss", "snd_music_finalboss"]),
    ("Jingles", ["snd_flagsong", "snd_bossclear", "snd_dead", "snd_gameover", "snd_starman", "snd_switchsong"]),
]
SFX_GROUPS = [
    ("Interface", "correct enterstage inventory message move openpath pause pmeter whistle wrong hello"),
    ("Movement and world", "jump skid spin swim throw shatter kick kick2 kick3 kick4 kick5 kick6 kick7 stomp stomp2 spinstomp bump break "
                           "crumble castlebreak door warp flagpole spring superspring rain thunder engine"),
    ("Items", "coin acecoin 1up 3up powerup sprout pickup chest pop hatch magic"),
    ("Creatures and hazards", "hurt fireball flames explode hammer thwomp podoboo blargg boo boo2 swooper bowserfall eat lick spit"),
    ("The hound", "yoshi yoshi_happy yoshi_hurt loseyoshi"),
    ("Vance's voice", "hah ya yah eeegh ow gotcha hoohoo letsgo lucky jwin yahoo mamamia"),
]

def readme_uses():
    uses = {}
    for line in open(os.path.join(render.MUSIC, "README.md")):
        m = re.match(r"\| (snd_\w+) \| ([^|]+) \|", line)
        if m:
            uses[m.group(1)] = m.group(2).strip()
    return uses

def sfx_notes():
    src = open(os.path.join(HERE, "sfx.py")).read()
    out = {m.group(1): m.group(2).strip() for m in re.finditer(r'@fx\("(\w+)"\)\ndef _\(\):\s*#\s*([^\n]*)', src)}
    for k in range(1, 8):
        out["snd_kick" if k == 1 else f"snd_kick{k}"] = f"combo stomp {k}, each one higher"
    return out

def mp3(name):
    os.makedirs(os.path.join(OUT, "a"), exist_ok=True)
    src = next(os.path.join(render.AUDIO, name + e) for e in (".ogg", ".wav") if os.path.exists(os.path.join(render.AUDIO, name + e)))
    dst = os.path.join(OUT, "a", name + ".mp3")
    if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-c:a", "libmp3lame",
                        "-q:a", "4", dst], check=True)
    return "a/" + name + ".mp3"

def main():
    uses = readme_uses()
    music = []
    for g, names in GROUPS:
        for n in names:
            f = os.path.join(render.MUSIC, n + ".mml")
            if not os.path.exists(f) or not os.path.exists(os.path.join(render.AUDIO, n + ".ogg")):
                continue
            s = mml.parse_file(f)
            n_, d_ = s.meta["meter"]
            secs = s.meta["bars"] * n_ * (4 / d_) * 60 / s.meta["tempo"]
            music.append(dict(id=n, group=g, title=s.meta["title"], about=s.meta.get("about", ""), use=uses.get(n, ""),
                              tempo=round(s.meta["tempo"]), meter=f"{n_}/{d_}", bars=s.meta["bars"],
                              secs=round(secs, 1), loop=s.meta["loop"], src=mp3(n)))
    notes = sfx_notes()
    sfx = []
    for g, names in SFX_GROUPS:
        for short in names.split():
            n = "snd_" + short
            if any(os.path.exists(os.path.join(render.AUDIO, n + e)) for e in (".ogg", ".wav")):
                sfx.append(dict(id=n, group=g, name=short.replace("_", " "), note=notes.get(n, ""), src=mp3(n)))
    page = open(os.path.join(HERE, "listening_page.html")).read()
    data = json.dumps(dict(music=music, sfx=sfx)).replace("</", "<\\/")
    page = page.replace("/*DATA*/null", data)
    open(os.path.join(OUT, "index.html"), "w").write(page)
    print(f"{len(music)} pieces, {len(sfx)} effects -> {os.path.relpath(OUT, render.ROOT)}/index.html")

if __name__ == "__main__":
    main()
