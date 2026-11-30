# Mario Editor 1.4 mod

`Mario Editor.exe` is built from `Mario Editor.orig.exe` (the untouched original) by `build.py`.

## What it changes

**Small Mario at 1 health.** With one hit left Mario uses the game's 16px collision box and his
sprite is drawn squashed to 50% height, so he fits through 1-block gaps. At 2-3 health he is
normal size; healing (checkpoint flag, mushroom, power-ups) restores full height.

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
- When Player 1 goes through a pipe or door, Player 2 is pulled along to the destination.
- The camera centres between the players and only scrolls while both stay on screen; a player
  can't walk past the screen edge (which can nudge someone off a moving platform).
- Green Mario is a red-to-green palette swap done by a shader that replaces the HQ2X filter.
  **Alt+2 now just turns filtering off**; Alt+1 and Alt+3 (HQ4X) work as before.

## Known limits

- Player 2 can't start a pipe/door warp himself (S/W don't trigger them); Player 1 does, and
  Player 2 follows.
- Other global state is still shared (e.g. star power, an item carried through a pipe).
- Enemies that aim at or chase Mario target Player 1.
- Classic-scroll levels use the two-player camera once Player 2 has joined.
- The exe has ASLR turned off so the mod's fixed addresses stay valid.

## Rebuilding

```
pip install pefile keystone-engine          # plus clang, ld.lld, llvm-objcopy, llvm-nm
python mod/build.py "Mario Editor.orig.exe" "Mario Editor.exe"
MOD_DEBUG=1 python mod/build.py ...          # logs state to stdout; F9/F10 drop a Yoshi on P1/P2,
                                             # F11 sets health to 1, F12 creates 600 effects
                                             # for Player 1 (test keys, debug builds only)
```

- `unpack.py` reproduces the UPX stub (LZMA + call filter + relocations) to read the game code.
- `build.py` adds a `.mepatch` section: a loader the UPX stub jumps to after unpacking, which
  writes the in-memory patches (event table entries, key readers, `instance_create`, draw calls,
  mask checks, the HQ2X shader source) and then starts the game.
- `twoplayer.c` is the runtime logic (compiled freestanding with clang, linked at a fixed address).
- `swap_ps.hlsl` / `swap_vs.hlsl` are the HLSL9 sources written into the HQ2X shader slot.
- `test_levels/` are the levels used for testing; copy them into `Level/` to play them.
