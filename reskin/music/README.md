# PlatformerEd music

Every piece of music in the game is newly composed here as text, compiled to MIDI, and rendered by
our own chip synthesizer (pulse, triangle, noise, Game Boy wavetable, plus GBA-era FM, saw pads).
No samples, no soundfonts: everything is original.

```
reskin/music/<sound>.mml        the song text (this is what you edit)
reskin/music/midi/<sound>.mid   compiled MIDI (open it in any DAW; each track carries its synth
                                patch as a text event, so a DAW edit renders back the same way)
reskin/audio/<sound>.ogg        rendered audio; goes into the exe with
                                python mod/build.py "Mario Editor.orig.exe" out.exe --audio reskin/audio
```

Commands (use the venv that has mido / scipy / pyloudnorm: `~/.venvs/music/bin/python`):

```
python mod/reskin/audio/render.py snd_music_land --roll   # compile + render one song (+ piano roll PNG)
python mod/reskin/audio/render.py                          # all songs
python mod/reskin/audio/render.py --mid any.mid            # render a MIDI file you edited in a DAW
python mod/reskin/audio/inspect_song.py snd_music_land     # mix balance, spectrum, clicks
```

The file name is the game's sound name. Loops are rendered seamlessly (the song is rendered twice
and the second pass kept, so the reverb and note tails are already at the start). Loudness is
matched automatically to the sound being replaced (`reskin/sound_levels.tsv`), so a quiet
ghost-house track stays quiet in the game's mix.

## Song file format

```
title: Rain on Harbor Street
about: one or two lines on the idea (may continue on indented lines)
tempo: 112             # quarter notes per minute
meter: 4/4             # also 3/4, 6/8 (6/8 = six 8ths per bar; tempo still counts quarters)
bars: 16               # every track must be exactly this long; the compiler checks it
loop: yes              # yes = seamless loop, no = one-shot jingle (keeps its tail)
swing: 0.62            # optional 8th-note swing, 0.5 straight .. 0.67 triplet feel
mix: reverb=2.2 echo=0.75 fb=0.3 wet=0.6   # reverb seconds, echo delay in beats + feedback, reverb level
level: -16             # optional LUFS target; leave out to match the original sound's loudness

inst lead: pulse duty=0.125 a=0.02 d=0.4 s=0.65 r=0.18 vib=0.22,5.2,0.18 vol=0.7 pan=-0.15 rev=0.35
inst bass: tri vol=0.55
inst drums: kit kit=brush vol=0.8

def hook: o5 l8 d f a g f e d4      # a phrase, used below as $hook

lead: [ $hook r2 | ]2 ...           # a track line per inst; indented lines continue it
```

### Notes and commands

| | |
|---|---|
| `c d e f g a b` | notes; `+`/`#` sharp, `-` flat after the letter: `c+ e- f#` |
| `4 8 16 2. 8.` | length = 1/n of a whole note, dots extend. Triplets: `12` (8th), `6` (quarter), `24` (16th) |
| `^8` | extend the previous note (`c4^16`) |
| `&` | tie / legato into the next note (same pitch = one long note) |
| `r` | rest |
| `o4` `<` `>` | octave (o4 = middle C octave), down, up |
| `l8` | default length |
| `v0..v15` | velocity (default 11) |
| `q1..q8` | gate: q8 = full length (legato), q7 = the patch's `gate=`, q4 = staccato |
| `(c e g)4` | chord; octave changes inside the parentheses stay local |
| `[ ... ]3` | repeat; `[ a : b ]2` plays a b a (`:` = skip the rest on the last pass) |
| `$NAME` | insert a def |
| `_+3` `_-2` `_0` | transpose the following notes (absolute, semitones) |
| `\|` | bar line: the compiler checks you are on a bar boundary (use them, they catch mistakes) |
| `!` | accent the next note (+3 velocity) |

Kit tracks (`inst x: kit ...`) use drum letters instead of notes, with the same lengths:
`k` kick, `s` snare, `x` rim, `p` clap, `h` closed hat, `j` pedal hat, `o` open hat, `c` crash,
`i` ride, `y` ride bell, `t` `m` `u` low / mid / high tom, `w` brush swish, `z` shaker,
`g` gong (long, low tam-tam), `b` wood block / clock tick, `n` chain rattle, `r` rest.
A kit track plays one hit at a time: put simultaneous parts (ride + kick + snare) on separate kit
tracks. `kit=brush` gives soft brush snares and hats.

### Patches (`inst NAME: <osc> key=value ...`)

| osc | sound |
|---|---|
| `pulse` | NES / Game Boy square. `duty=0.125` thin, nasal (muted trumpet, oboe); `0.25` classic lead; `0.5` hollow, clarinet-ish |
| `tri` | 4-bit stepped triangle: the NES bass |
| `saw` | GBA-style saw: strings, pads (`uni=3 unidet=10 lp=1200 a=0.5`), brassy leads |
| `sine` | pure tone: theremin (`mono=1 glide=0.1 vib=0.1,6,0.4`), sub bass |
| `wave` | Game Boy wave channel, `table=organ hollow bass reed eerie glass buzz` |
| `noise` | LFSR noise as a pitched voice (`period=7` metallic): wind, surf, steam |
| `fm` | 2-op FM: `ratio=1 index=1.8 idecay=0.5` e-piano, `ratio=3.5 index=3` bells, `ratio=2 index=1` vibes; `ratio=1.41` clangy |
| `kit` | drums (see above), `kit=brush` |

Shared parameters: `a d s r` envelope (seconds / sustain level), `vol` (track level), `pan` -1..1,
`rev` reverb send, `echo` echo send, `vib=delay,rate,depth` (depth in semitones),
`bend=-1 bendt=0.07` (scoop up into each note, sax / trumpet style), `lp=` `hp=` filters (Hz),
`drive=0..1` saturation, `detune` cents, `uni` + `unidet` unison voices, `oct` octave shift,
`gate=0.92` default note length fraction, `steps=16` Game Boy stepped envelope,
`arp=30` play chords as a fast chip arpeggio (rate in Hz), `mono=1` one note at a time
(`glide=0.08` slides between notes), `duty`, `dutyto`, `dutyt` (pulse-width sweep),
`pwm`, `pwmrate`, `swing` (per-track override, e.g. `swing=0.5` keeps a pad straight).

### Mix targets

`inspect_song.py` prints each track's loudness relative to the loudest. Aim for: melody 0 LU,
bass -2..-6, chords / comping -5..-9, drums -5..-10, pads and drones -8..-14. The renderer
normalises the whole song afterwards, so only the balance between tracks matters.

The compiler warns about held minor 2nds / minor 9ths between parts ("semitone clash"). Read each
one: a ♭9 inside a dominant chord or a passing tone in a walking bass is fine; a melody note held
against a chord tone a semitone away usually is not (revoice the chord or move the note).

## Style

The world is a rain-soaked harbour town: a detective (Vance), a cult, and something rising from the
sea (Dagon). The music is **noir** (minor-key jazz: walking bass, brushes, muted trumpet, e-piano,
Prohibition-era cabaret) and **cosmic horror** (drones, tritones, whole-tone and chromatic
lines, gongs, organ, theremin), played on a chip-era palette. Every piece needs a melody you can
hum, harmony that is moody but not muddy, and a loop that wants to repeat. Different stages must
sound different: vary tempo, key, meter, groove and instruments across the set.

Do not copy or paraphrase any existing game or film tune. Everything is written fresh.

## Pieces

Loops longer than the original are fine (the originals were 4 to 56 s); jingles stay close to
the original length because the game may time things to them.

| Sound | Was used as | Idea |
|---|---|---|
| snd_titlemusic | title | **Tide Over Innsmouth Pier**: slow noir jazz, D minor, 84, muted trumpet + e-piano + walking bass + brushes, gong (done) |
| snd_bonusmusic | short bonus loop (2.3 s) | **Wind-up Key**: a 2-bar music-box/clock ostinato, eerie, 4-5 s |
| snd_music_land | main overworld | **Rain on Harbor Street**: the signature level theme. Medium swing ~112, A minor, catchy muted-trumpet melody, vibes (fm), walking bass, ride + brushes |
| snd_music_blocks | blocky / puzzle levels | **Puzzle Box of Brass**: clockwork, staccato, syncopated, E minor, ~126; wood blocks, plucky pulses |
| snd_music_athletic | platforming / athletic | **Rooftop Chase**: fast straight 8ths ~150, C harmonic minor / Phrygian dominant, surf-noir pulse lead, driving drums |
| snd_music_under | underground | **Sewers Below Arkham**: sparse, dripping (high blips), F# minor, ~96, staccato triangle ostinato, muffled |
| snd_music_water | water | **The Drowned Bells**: slow 6/8, B minor, glassy wavetable arps, sine pad, sunken bells, lulling dread |
| snd_music_swim | swimming | **Deep Ones' Waltz**: 3/4 waltz ~132, G minor, seductive and wrong, eerie wavetable lead |
| snd_music_forest | forest | **Whispering Pines of Dunwich**: folk horror, E dorian, ~90, pulse "fiddle", drone, frame-drum toms. Long (~50 s) |
| snd_music_railroad | train / railroad | **Midnight Freight to Kingsport**: train shuffle ~140, chugging hats/snare, harmonica-like bent pulse, G blues minor |
| snd_music_road | road | **Neon Highway**: night drive ~104, A minor, pulsing 8th bass, saw pads, lonely lead |
| snd_music_safari | jungle / safari | **Expedition to Leng**: tribal toms, E Phrygian dominant, ~100, reedy wavetable lead |
| snd_music_subcon | dream world | **The Dreamlands**: lilting 6/8 ~84, lydian / whole-tone, FM bells, floating |
| snd_music_subcon_cave | dream cave | **Dream Cave**: short loop (~10-15 s), low arpeggio, chromatic, ~100 |
| snd_music_subcon_boss | dream boss | **Nightgaunt**: urgent ~160, diminished runs, short loop (~10-15 s) |
| snd_music_tower | tower | **Clocktower Vigil**: D harmonic minor, ~108, harpsichord-like pulse arpeggios, clock ticks, baroque-noir |
| snd_music_wine | (wine level) | **Speakeasy**: 1920s hot jazz two-beat ~176 swing, cabaret minor, clarinet (wave reed), oom-pah bass |
| snd_music_yoshi | MARSH | **Bayou Lantern**: swampy blues shuffle ~96, E minor pentatonic, slide (bend) lead, shaker |
| snd_music_factory | factory | **Foundry of the Old Ones**: industrial ~120, C phrygian, anvils (chain / block), driven pulse bass |
| snd_music_volcano | volcano | **Furnace Below**: heavy ~138, D Phrygian dominant, driven saw riffs, toms; aggressive |
| snd_palacemusic | SECRET | **The Hidden Sanctum**: organ chorale ~80, mysterious, lydian turning minor |
| snd_music_bonus | bonus room | **Pawnshop Ditty**: playful but sinister minor ragtime, ~120, fm piano, 8 bars |
| snd_hammerbattle | HAMMER BATTLE | **Back-Alley Brawl**: fight music ~168, E minor, pounding, 8 bars |
| snd_music_castle | castle | **Cult Fortress**: low organ + chromatic bass, dread, ~100, short loop |
| snd_music_fort | fort | **Iron Bastion**: martial snare, C minor brass-like pulse fanfare, ~112 |
| snd_music_ghost | ghost house | **Séance in the Parlor**: ~70, theremin (sine, mono glide, wide vibrato) over a music-box FM figure; very sparse and quiet |
| snd_music_airship | airship | **Zeppelin Over the Storm**: 6/8 ~132, minor march, sweeping arpeggios, thunder (gong) |
| snd_music_boss | boss | **Hierophant's Rite**: ~150, ostinato bass, choir pad (saw unison), heavy drums, E minor + diminished |
| snd_music_circuit | circuit | **Telegraph Wires**: electro-noir ~128, F minor, 16th pulse arpeggios, sequenced |
| snd_music_choco | MIRE | **The Sinking Mire**: sludgy half-time ~88, gliding mono bass, swampy, A minor / locrian |
| snd_music_musicbox | MUSIC BOX | **Mother's Music Box**: 3/4 ~100, FM bell lullaby with slow pitch wobble, creepy; quiet |
| snd_music_grass | GRASS | **Gaslit Meadow**: the lightest piece: D dorian ~120, 8-16 bars, gentle |
| snd_music_desert | desert (4.3 s) | **Dust and Bones**: Phrygian dominant, hand drums, 4 bars (~8 s) |
| snd_music_beach | BEACH | **Grey Shore**: slow 6/8, surf-noir tremolo lead (fast pwm / arp), E minor, noise surf |
| snd_music_giant | GIANT | **Colossus Steps**: slow ~76, huge steps: deep triangle + gong, menacing |
| snd_music_ground | GROUND | **Cobblestones**: bouncy minor walk ~120, 4-8 bars |
| snd_music_sky | SKY | **Above the Fog**: airy bells ~100, lydian-minor, 8 bars |
| snd_music_ice | ICE | **Frozen Lighthouse**: glassy wavetable arps ~96, cold, 4-8 bars |
| snd_music_pipe | PIPE | **Drainpipe Echoes**: echo-heavy drips, ~120, 4-8 bars |
| snd_music_dark | DARK | **Lightless**: extremely sparse, low drone + heartbeat kick, 4-8 bars |
| snd_music_finalboss | FINAL BOSS | **Dagon Rises**: epic ~132, tritone riff, choir pad, gongs, full force, 8-16 bars |
| snd_bossclear | boss defeated (5.2 s) | jingle: victory with a haunted twist (minor → Picardy major) |
| snd_dead | death (2.4 s) | jingle: descending chromatic sting, low |
| snd_flagsong | level clear (6.5 s) | jingle: noir "case closed" fanfare, muted trumpet, ends on a minor-major 9th |
| snd_gameover | game over (5.7 s) | jingle: slow dirge, ends low |
| snd_starman | invincibility (3.0 s, loops) | loop: frantic arpeggio, 2 bars ~160 (= 3.0 s) |
| snd_switchsong | switch timer (12.3 s) | loop: ticking, urgent; 8 bars at ~156 (= 12.3 s) |
