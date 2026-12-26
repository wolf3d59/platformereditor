# PlatformerEd

A noir platformer and level editor that runs on Windows, under Wine, and in a
web page. It is a mod and complete re-skin of the fan game *Mario Editor v1.4*:
the program is that game's, but every picture and sound in `PlatformerEd.exe`
was made for this project or comes from freely licensed packs.

**This repository contains no art or sound from the original game, and not the
original program file either.** If you want the original look, bring your own
copy of *Mario Editor v1.4* (see below).

## What is here

| Path | What |
|---|---|
| `PlatformerEd.exe` | The game, with this project's art and sound only |
| `nsfs.dll`, `D3DX9_43.dll`, `D3DCompiler_43.dll`, `Options.ini`, `Level/TUTORIAL.json` | What the game needs beside it, as the original distribution had them |
| `Level/THE LONG NIGHT.json` | The adventure: 32 connected levels for one or two players |
| `mod/` | The code changes (small hero at one health, two players, gamepads): `mod/README.md` |
| `mod/reskin/` | The art and sound pipeline that builds `PlatformerEd.exe` |
| `reskin/` | Generated art, music sources (`.mml`), rendered sound, inventories and previews |
| `mod/web/` | The browser build: stand-in DLLs, WebGL bridge, emulator patch: `mod/web/README.md` |
| `char/`, `*.zip` | The art packs the pipeline draws from, as downloaded |

## Using the original game's look

`PlatformerEd.exe` can take its pictures and sounds from a v1.4 `Mario Editor.exe`
that you supply. Drop that file onto `PlatformerEd.exe` (or pass its path as the
first argument). The path is remembered in `skin.txt` next to the exe; delete
that file to return to the built-in look. Nothing is copied or changed on disk.

The web page does the same ("Original look and music" under the game): download v1.4 from
[hellofangaming.itch.io/mario-editor](https://hellofangaming.itch.io/mario-editor) and drop the `.zip` on the page, or
the `Mario Editor.exe` in it. The file is kept in your browser's storage only and is never
uploaded; "Back to the built-in look" removes it.

## The adventure

`Level/THE LONG NIGHT.json` is one level of 32 sections, 1-1 to 8-4, joined by doors and pipes, with coin rooms under
the pipes. It is built from `mod/levels/adventure/`: see the README there.

## Building

The build scripts start from the original program, which is not in the
repository. Put your own copy of the v1.4 exe in the top folder as
`Mario Editor.orig.exe` (git ignores it), then:

    python mod/reskin/build_all.py

Without it you can still run and serve the committed `PlatformerEd.exe`.

## Credits

- Program: *Mario Editor v1.4* by its author; engine: GameMaker Studio 1.4.
- Art packs: Kenney (1-Bit Pack, 1-Bit Platformer Pack, Pixel Line Platformer;
  CC0), Omniclause (1-Bit Cemetery), ansimuz (Gothicvania Cemetery), ScratchIO
  (Animated Horse; CC0), and the character packs in `char/`. Check each pack's
  own licence before reusing it elsewhere.
- Music, sound effects, and the remaining art: made for this project.
- Browser build: runs on [Boxedwine](https://github.com/danoon2/Boxedwine) (GPL v2).
