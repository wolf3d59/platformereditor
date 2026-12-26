# Mario Editor 1.4 mod

`Mario Editor.exe` is built from `Mario Editor.orig.exe` (the untouched original) by `build.py`.

## What it changes

**Small Mario at 1 health.** With one hit left Mario uses the game's 16px collision box and his
sprite is drawn squashed to 50% height, so he fits through 1-block gaps. At 2-3 health he is
normal size; healing (checkpoint flag, mushroom, power-ups) restores full height.

**Bricks.** A hero at 1 health only knocks a brick (it hops and settles); at 2-3 health he breaks it. Shells and
bombs break bricks as before. Health, and so size, is shared by both players.

**Two players.** Press **2** during a level and a green Mario appears where red Mario is.
From then on both players respawn together. Press **1** to send Player 2 away (his Yoshi / shoe
goes with him) and play on alone; **2** brings him back. In the menus, 1 switches two-player off.

| | Move | Jump | Run / grab |
|---|---|---|---|
| Player 1 (red) | Arrow keys | Shift or X | Ctrl or Z |
| Player 2 (green) | W A S D | G | F |

**Gamepads.** The first pad Windows/Wine reports controls Player 1, the second Player 2;
keyboard play works alongside (or instead, with no pads plugged in).

| Pad | Move | Jump | Run / grab | Start |
|---|---|---|---|---|
| Pad 1 → Player 1 | Left stick / D-pad | buttons 1-2 (A/B) | buttons 3-4 (X/Y) | Pause |
| Pad 2 → Player 2 | Left stick / D-pad | buttons 1-2 (A/B) | buttons 3-4 (X/Y) | Join if not in yet, else pause |

The mod reads pads through the Windows joystick API (WinMM), which sees Logitech pads in both
X and D mode; the game's own pad code only supports XInput (X mode) and is used as a fallback.
Button numbers differ between modes (D mode: X/A jump, B/Y run). *Not tested on real pads yet:*
if a pad does nothing, run `wine "Mario Editor (debug).exe" 2>&1 | grep 2p:` and look for the
`2p: winmm pads p1=.. p2=..` / `2p: xinput pads ...` lines.

**Yoshi and other rides.** Each player has his own Yoshi (and Kuribo's shoe): mounting, riding,
spin-jumping off and losing Yoshi only affect that player. At 1 health a rider is drawn small on
the saddle; while riding the tall collision box is kept (Yoshi + rider don't fit 1-block gaps).
Riders on Yoshi / shoes, wall-run, karate, pull, spin and rock-roll poses are drawn squashed at
1 health and green for Player 2.

- How it works: every object event runs as "Player 1", "Player 2" or neutral; in a player's
  context the other Mario and the things the other player owns are hidden from the game's
  lookups, and that player's own Yoshi state is in place. So game code written for one Mario
  (Yoshi following "the Mario", `with (obj_yoshi)` on dismount...) acts on the right player.
- Health and power-up are shared (one HUD ring). After either player is hit, both are briefly
  invincible, so one enemy touching both players costs 1 HP, not 2.
- If either player dies, the level restarts for both.
- When Player 1 goes through a pipe or door, Player 2 is pulled along to the destination
  (also when Player 1 rides Yoshi or a shoe through it: the ride the game re-creates on the
  other side belongs to Player 1 again, so it can't hide Player 2).
- Moving platforms, flying blocks, ropes, Birdo/Mouser heads, conveyors and wind pipes carry or
  push each player separately; one player riding a platform no longer drags the other along.
- ? blocks, bricks, note blocks, flip blocks and the other bumpable blocks react to whichever
  player hits them (before, Player 2's hits only counted while Player 1 was mid-jump).
- The camera centres between the players and only scrolls while both stay on screen; a player
  can't walk past the screen edge (which can nudge someone off a moving platform).
- Green Mario is a red-to-green palette swap done by a shader that replaces the HQ2X filter.
  **Alt+2 now just turns filtering off**; Alt+1 and Alt+3 (HQ4X) work as before.

### Virtual gamepads for testing (`vpad/`)

`vpad/` makes Wine see gamepads where there are none (e.g. a container with no `/dev/input`
devices). It stands in for `libSDL2-2.0.so.0`, the library Wine's gamepad driver loads, and adds
virtual pads that report as Logitech F310s. Each one listens on a pipe:

```
mod/vpad/run.sh wine "Mario Editor.exe"     # builds on first use; stops other Wine programs first
echo R > /dev/input/vpad0                    # pad 1 holds D-pad right
echo r > /dev/input/vpad0                    # ... and releases it
echo A > /dev/input/vpad1                    # pad 2 presses A (lowercase a releases)
```

Uppercase = press, lowercase = release: `A B X Y` face buttons, `U D L R` D-pad, `S` Start,
`V` Back, `Q E` shoulders; digits `1-9` put the left stick in that numpad direction (`5` =
centre), `0` releases everything. They go through the same Wine path as real pads (HID ->
DirectInput / WinMM / XInput).

## Known limits

- Player 2 can't start a pipe/door warp himself (S/W don't trigger them); Player 1 does, and
  Player 2 follows.
- If Player 2 is riding Yoshi or a shoe when Player 1 takes a pipe or door to another section,
  Player 2 arrives on foot (his ride stays behind).
- Other global state is still shared (e.g. star power, an item carried through a pipe).
- Enemies that aim at or chase Mario target Player 1.
- Classic-scroll levels use the two-player camera once Player 2 has joined.
- The exe has ASLR turned off so the mod's fixed addresses stay valid.

## Rebuilding

```
pip install pefile keystone-engine          # plus clang, ld.lld, llvm-objcopy, llvm-nm
python mod/build.py "Mario Editor.orig.exe" "Mario Editor.exe"
MOD_DEBUG=1 python mod/build.py ...          # logs state to stdout; F8 dumps both players, their
                                             # rides and the key state; F9/F10 drop a Yoshi on P1/P2,
                                             # F11 sets health to 1, F12 creates 600 effects
                                             # for Player 1 (test keys, debug builds only)
```

**Replacing sounds.** `--audio DIR` puts every `DIR/<sound name>.ogg` (`.wav` for the one WAV
sound, `snd_hello`) into the exe in place of that sound; sounds without a file stay as they were.
The files go into a `.meaudio` section and the loader repoints the sound's entry in the game
data's AUDO table at them, so they can be any length. The PlatformerEd soundtrack and effects
are made in `reskin/audio/` (see `reskin/music/README.md`):

```
python mod/build.py "Mario Editor.orig.exe" PlatformerEd.exe --audio reskin/audio
```

- `unpack.py` reproduces the UPX stub (LZMA + call filter + relocations) to read the game code.
- `build.py` adds a `.mepatch` section: a loader the UPX stub jumps to after unpacking, which
  writes the in-memory patches (event table entries, key readers, `instance_create`, draw calls,
  mask checks, the HQ2X shader source) and then starts the game.
- `twoplayer.c` is the runtime logic (compiled freestanding with clang, linked at a fixed address).
- `swap_ps.hlsl` / `swap_vs.hlsl` are the HLSL9 sources written into the HQ2X shader slot.
- `levels/adventure/` builds THE LONG NIGHT, the level the web page opens; `levels/bot.py` drives the game for tests.
- `test_levels/` are the levels used for testing; copy them into `Level/` to play them.
