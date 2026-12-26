# THE LONG NIGHT

One level of 32 sections, 1-1 to 8-4. A door or a pipe at the end of each leads to the next one, with one checkpoint flag
just before it; pipes along the way lead down to coin rooms and back. The only flagpole is after 8-4. No signs, no text.
The layouts are this project's own.

- `w1.py` ... `w8.py`: the worlds, drawn as text in chunks. `kit.py` explains the characters and turns them into tiles and objects.
- `make.py [OUT_DIR] [--each]`: writes `Level/THE LONG NIGHT.json` (`--each`: also `T1-1.json` and so on, one section each, for the walker).
- `preview.py LEVEL.json OUT.png [SECTION...]`: a map of the sections.

`kit.py` refuses to write a level in which

- a surface is not solid (it asks `../tile_collision.json`, measured in the game),
- the end of a section cannot be reached with plain walking jumps,
- a pit is wider than three cells, or a landing place between two pits narrower than three,
- a link leads nowhere. It also moves creatures away from where one lands after a pit.

Tests in the real game (Linux, Wine, Xvfb):

- `walk.py GAME_DIR SECTION [SHOTS]` walks a section from start to end along the checked route, with his health topped up.
- `linktest.py GAME_DIR OUT_DIR SECTION...` takes him through every door and pipe, and photographs where he comes out.
