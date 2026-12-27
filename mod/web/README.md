# Browser build (experiment)

Runs the unmodified `PlatformerEd.exe` in a web page through
[Boxedwine](https://github.com/danoon2/Boxedwine)'s WebAssembly build, which
emulates an x86 CPU, a Linux kernel and Wine. Boxedwine's web build has no
Direct3D or OpenGL, so the DLLs here stand in for the ones the game needs.

| File | Built as | What it does |
|---|---|---|
| `d3d9.c`, `stream.h`, `png.h` | `d3d9.dll` | Direct3D 9 stand-in. With a page listening it passes drawing commands to the page through a ring buffer in memory. Without one it draws on the CPU and shows frames with `BitBlt`. Holds 60 frames a second and keeps the window at the game's own 384x216. |
| `pedgl.js` | (page script) | Finds the ring buffer in the emulator's memory and replays the commands with WebGL. Holds the Player 2 shader. |
| `play.html` | `index.html` | The page: Boxedwine's canvas for input, the WebGL canvas over it, enlarged in whole steps. |
| `d3dx9.c` | `d3dx9_43.dll` | Hands PNG textures to `d3d9.dll`; pretend shader compiler that tags the Player 2 shader. |
| `fast.h` | part of `d3d9.dll` | Shortcuts patched into the running engine for its hottest collision routines (see below). |
| `prof.h`, `profile.py` | | Profiling aid: the page samples the emulated instruction pointer; the script tabulates it. |
| `boxedwine/` | | Optional patch to the emulator itself: call gate and a faster interpreter (own README). |
| `gdiplus.c` | `gdiplus.dll` | Start-up and shut-down calls only. |
| `dsound.c` | `dsound.dll` | The game's sound device. Whatever the game's mixer writes is copied to a second ring in shared memory; the page plays it with an audio worklet. The play position follows the clock, so the game does not depend on the page. |
| `noinput.c` | `xinput1_3.dll`, `dinput8.dll` | Gamepads. The page copies the browser's gamepads into a shared page laid out as XInput reports them; `XInputGetState` reads it. `d3d9.dll` sends the game a "devices changed" message when a pad comes or goes, because the game only looks for pads then. DirectInput lists no devices. |
| `gen_stubs.py` | `stubs.h` | Interface tables whose unimplemented methods report their name once. |
| `build.sh`, `mksite.sh`, `serve.py` | | Build the DLLs, assemble the site folder, serve it locally. |

## Build and try

    mod/web/mksite.sh BOXEDWINE/MultiThreaded . SITE     # needs clang, lld, llvm-dlltool, mingw-w64 headers
    python3 mod/web/serve.py SITE 8379                   # then open http://127.0.0.1:8379/

`BOXEDWINE` is the unpacked `Boxedwine26R1Web.zip` from Boxedwine's releases
page. `LEVELS="A.json B.json"` chooses which levels go in (default: the
tutorial). A real web server must send the two headers in Boxedwine's
`.htaccess`, or the browser refuses the shared memory the emulator needs.

The emulated screen is 384x256, 40 rows taller than the picture, because Wine
will not let a captioned window be taller than the screen; the page crops it.
`pedweb.txt` in the bundle tells the DLL to wait for the page before drawing.

The DLLs also work under ordinary Wine (drawing on the CPU), which is the quick
way to test them:

    WINEDLLOVERRIDES="d3d9,d3dx9_43,gdiplus,xinput1_3,dinput8=n" wine ped.exe

The game refuses to start from a folder under a temp directory ("Please
extract all files") or without `nsfs.dll` beside it.

## Test switches

A number in `pedtest.txt` beside the exe, bits added together: 1 no drawing,
2 no 60 fps hold, 4 no copy to the window, 8 time a fixed loop, 16 leave the
window size alone, 32 profile (browser only), 64 no engine shortcuts, 128 check
every shortcut's answer against the engine's own routine and count differences. The DLL prints frames per second and per-frame times on
stderr, which Boxedwine shows in its console box.

## Measured (headless Chromium on a busy 5-core machine, December 2026)

- Emulated CPU: about 30x slower than native for integer loops, about 100x for
  memory-heavy pixel loops. Boxedwine's web build has no recompiler.
- With the WebGL bridge: title screen and menus hold 60 frames a second (about
  12 ms of emulated work a frame).
- Level `12345678910` (some forty enemies at the start, fewer as they fall off):
  12-16 frames a second before the engine shortcuts, 24-46 with them (24 at
  the busiest moment). The game slows down rather than skipping frames.
- Without the bridge (drawing inside the emulator): 3-11 frames a second in
  that level, and 80 ms a frame just to show a 768x432 window.
- Frame pacing: the page shows one finished frame per screen refresh and holds the game back until then (`pedgl.js`,
  "one game frame per screen refresh"); on screens far from 60 Hz a clock hands out 60 a second. Before this, frames
  were shown as they came: 23% of refreshes got none or two, now 1-2% (first level, two players). A machine that cannot
  finish a frame in 1/60 s still runs the game slower: the last levels ran at 53 frames a second here.
- Sound: Boxedwine's own sound stays off (`sound=false`; it crashed once). The
  game's sound goes through `dsound.dll` here instead: no gaps in the test runs,
  50-60 ms kept in hand. The emulator's Wine prefers its built-in `dsound`, so
  the page passes `WINEDLLOVERRIDES=dsound=n` (see `play.html`; the shell's own
  `env` address parameter adds quote marks and cannot be used).
- Checked in headless Chromium with `test_levels/MOUNT.json`: mounting and
  riding, Player 2 joining by key and leaving, two gamepads (simulated in the
  page) moving both players and Start on pad 2 bringing Player 2 in.
- Not tried: real gamepad hardware, the level editor's mouse work beyond one
  click, saving levels, Firefox or Safari.

## Where the time goes, and the engine shortcuts

Boxedwine's web build interprets x86 one instruction at a time (no recompiler),
at roughly 20 million instructions a second on the test machine. A busy frame
of this game is about a million instructions, so the only lever is running
fewer of them.

To see which, set `pedtest.txt` to 32. The game thread then spins briefly with
marker values in its registers, the page finds the emulated processor's
registers in the emulator's memory by those markers, and a worker samples the
instruction pointer about a thousand times a second. `pedProf('reset')` and
`pedProf('dump')` in the page's console print the samples;
`profile.py LOG IMAGE.bin` (image from `../unpack.py`) tabulates them by module
and engine function.

First profile of the heavy level: 94% inside the game's exe, half of it in
`collision_rectangle` (the engine walks every instance of an object and runs a
general test on each) and another eighth in the per-frame collision event pass
and the pixel-mask test. `fast.h` replaces the common case of each with a few
integer compares and hands everything else to the original code:

| Engine routine | Shortcut |
|---|---|
| 7721e0 skeleton lookup | skip when the game has no Spine sprites |
| 772e20 rectangle vs instance | reject on the bounding box before the general test |
| 775570 instance vs instance | same |
| 88f2f0 search behind `collision_rectangle` | rectangle turned into whole numbers once; four integer compares per instance |
| 8454d0 collision event pass | engine is shown only the table rows whose object has instances |
| 85c9a0 pixel-mask test | plain scan for unscaled, unrotated sprites |

Each patch is applied only if the bytes at that address match Mario Editor
v1.4's engine. With `pedtest.txt` = 128 a native run through the heavy level
compared over a million answers with the engine's own: none differed (the
event pass is not covered by that check). After the shortcuts the profile is
flat: no routine is above 4%, so further gains of this kind are small.

## A player's own copy of the original game

The page ships only this project's art and sound. A visitor who has *Mario
Editor v1.4* can drop its exe on the page: `play.html` writes it to the
emulator's D: drive (kept by the browser in IndexedDB, never sent anywhere),
sets a flag in local storage and reloads; on start it then passes
`D:\own-look.exe` to the game as its first argument, which is what the skin
import in `mod/reskin/skin.c` looks for. Tested in headless Chromium with a
local copy: the game restarts in that copy's look. The "Back to the built-in
look" link (removes the file and the flag) has not been run in a test.

## Publishing on a static host

`deploy.sh` assembles the page for a host that cannot set response headers
(GitHub Pages): the patched emulator, Boxedwine's shell and Wine file system,
`play.html` as `index.html`, and `ped.zip` with `PlatformerEd.exe`, the
stand-in DLLs and the tutorial level. `coi.js` is what makes that work: it
registers itself as a service worker that adds the two cross-origin isolation
headers to every answer, and reloads the page once. Tested from a plain
`python3 -m http.server` under a `/platformer/` sub-folder: isolated, 60 fps,
sound flowing.

## Sound played by the page

The game no longer makes sound inside the emulator. `gmaudio.h` (in our
`d3d9.dll`) replaces the engine's built-in sound functions, in the engine's
own function table, by ones that send requests to the page (`OP_SOUND`) and
keep enough state to answer "is it playing" and "where is it"; `pedgl.js`
("sounds") decodes the files itself and plays them with Web Audio, through a
limiter and with at most 16 effects at once. `dsound.c` parks the game's mixer
thread. Before this the music decoder and the mixer, both interpreted, took
about 56% and 14% of a core beside the game.

Where the files come from:

- normally `snd/` (copied from `reskin/audio` by `deploy.sh`, listed in
  `reskin/audio/index.json` with each sound's number, length and volume);
- with a visitor's own copy of the original game, that copy: `ownsound.js`
  unpacks the dropped exe in the page (LZMA, then GameMaker's sound table and
  recordings), reads each sound's length from its Ogg or WAV headers, and
  keeps all of it in IndexedDB. Tested with a local copy: 128 sounds, the
  right lengths, and the title music of that copy playing. A file it cannot
  read (anything but the v1.4 layout) leaves the game playing its own sound
  inside the emulator, as before.

Not seen called by the game, so untested: pausing and resuming sounds.

## Levels in and out

`levels.js` lists the levels saved in the browser under the game, downloads
one (`NAME.json`) or all of them (a plain `.zip`), and takes `.json` files or
such a zip back, by file picker or by dropping them on the page. The editor's
saves are files in the emulator's file system at
`/root/home/username/.wine/drive_c/files/Level`, which the browser keeps in
IndexedDB. The emulator does not notice files that appear while it runs (a
level written there shows in the game only after a restart), so an import
writes the files and reloads the page. Tested in headless Chromium: import,
listed in the page and in the game's menu after the restart, exported
byte-identical, zip accepted by `unzip -t`, removed, and brought back from the
zip.

## Direct links to a level (`play.html`, `autoplay.js`)

- `?play=2`: THE LONG NIGHT (`mod/levels/adventure`) with both players there from the start. `?play=1`: the same with one.
- `?level=TUTORIAL` (any level in `Level/`, `_` for a space), with `&play=2` for two players.
- On a touch screen a link always starts with one player.

`play.html` turns these into the game's own arguments, `PlatformerEd.exe --level NAME --players N`
(`want_level` in `mod/twoplayer.c`), which wait for the opening credits, then open the level through the menu's
own code. "Start again" under the game and SELECT on the touch controls change the level in a running game by
working its menus. Checked in headless Chromium, desktop and phone-sized: about 46 s from the click to the
level, nearly all of it Windows and the game starting.

## Thumb controls on a touch screen (`touch.js`)

On a phone or tablet the page shows a thumb stick (lower left), JUMP and RUN (lower right) and
START (Enter: title, pause) / SELECT (start again, the tutorial, the original look) / FULL / HIDE PAD. They are a gamepad as far as the game can tell: `touch.js` keeps
`window.pedTouch = { on, bits }` and `pedgl.js` writes those XInput bits into gamepad 1 of the page
`xinput1_3.dll` reads, beside a real pad if there is one. Nothing is typed at the emulator.

- The stick starts where the thumb lands and its centre follows a long drag, so turning round is a
  short move back. Left/right come on after 9 px; up/down need a clearly vertical push of 17 px.
- JUMP and RUN go by where the thumb is, so lying across both holds both and rolling between them
  never lets go. A press lasts at least 70 ms.
- Touches outside the two lower corners reach the game as the mouse (menus, the editor).
- The picture fills the window in whole screen pixels where that costs under 12 % of the size.

Checked in a phone-sized headless Chromium with simulated touches (`drv/touch.js`): title to the
tutorial by taps only, then running, jumping and run-jumping with the thumb controls. Not yet tried on
a real phone.
