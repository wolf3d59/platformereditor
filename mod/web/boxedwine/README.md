# Changes to Boxedwine (experimental)

`platformered.patch` applies to Boxedwine tag `26R1.0`
(https://github.com/danoon2/Boxedwine, GPL v2; the patch is under the same
licence). It is not needed to run the game: the stock 26R1 web build works,
only slower.

```sh
git clone --depth 1 --branch 26R1.0 https://github.com/danoon2/Boxedwine
cd Boxedwine && git apply --ignore-whitespace /path/to/platformered.patch
cd project/emscripten && source ~/emsdk/emsdk_env.sh && make multiThreaded
# result: Build/MultiThreaded/boxedwine.js and boxedwine.wasm, which replace the stock two files
```

Built here with Emscripten 6.0.10. The stock makefile links with `emcc`, which
no longer pulls in the C++ library; the patch links with `em++`.

## What the patch does

1. **Call gate** (`source/kernel/pedgate.cpp`). The game executes `int 0x9a`
   (Boxedwine's Vulkan gate, unused on the web) with a function number in EAX
   and an argument block in EDX, and the emulator runs that loop as compiled
   WebAssembly. Four functions, mirroring `../fast.h`: the instance-list scan,
   the pixel-mask scan, the collision-event table trim, and the whole
   `collision_rectangle` search up to the next instance that needs the engine's
   full test. `fast.h` asks for the gate at start-up and uses its own
   interpreted loops when it is not there.
2. **Tail-call dispatch** (`-mtail-call`, `PED_TAIL`). Boxedwine's interpreter
   decodes x86 into a chain of records, each holding a pointer to a C++ handler,
   and every handler calls the next one. Without tail calls each instruction of
   a block is a nested call, and every jump unwinds all of them back to the run
   loop. With them the hand-over is a jump, and a branch goes straight to its
   target block. A counter returns to the run loop every 4096 hand-overs.
   Needs a browser with WebAssembly tail calls (Chrome 112, Firefox 121,
   Safari 18.2).
3. **Flags in line.** A conditional jump asked for each flag through two
   indirect calls. After the common 32-bit compare, subtract, test, and logic
   instructions the condition is now computed directly from the saved operands.
4. **Memory access in line**, and link-time optimisation.

5. **Translated regions** (`source/emulation/cpu/normal/pedblocks.cpp`, generated code in `pedblocks_gen.h`).
   Blocks of the game's x86 that are joined by direct jumps become one C++
   function. Inside it the eight x86 registers are local variables, a
   conditional jump is an `if` and a `goto` that uses the operands of the
   compare before it, flag results stay in locals until something needs them
   in the interpreter's record, and memory is read through the page table
   directly. The common integer instructions are written out by the generator;
   SSE and x87 instructions call the interpreter's helper functions; the few
   remaining forms run the interpreter's own handler with the registers
   written back around it. A region is entered at whichever of its blocks
   execution arrives at and leaves through a lookup by address, or by a direct
   jump when the target starts another region. A region is used only when the
   bytes of all its blocks are in place, so a different exe runs interpreted.

## Producing and testing the translated regions

Build variants (`make multiThreaded` in `project/emscripten`, after `rm -rf Build`):

| Command | Use |
|---|---|
| `make multiThreaded` | normal: tail calls, translated regions |
| `make multiThreaded PED="-mtail-call -DPED_TAIL -DPED_VERIFY"` | test build, see below |
| `make multiThreaded PED= PEDLD=` | no WebAssembly tail calls (not rebuilt or timed since regions replaced blocks) |

1. **Record.** Build with an empty `pedblocks_gen.h` (one line: an empty
   `pedBlocks` table). In the page's console `pedBlocks('start')`, play, then
   `pedBlocks('dump')`. The emulator prints every block the game thread
   entered, hottest first, with the decoded record of each instruction.
2. **Generate everything.** `genregions.py BOXEDWINE_DIR RECORDING.log
   pedblocks_gen.h`, copy it to `source/emulation/cpu/normal/`, build the
   test variant.
3. **Test.** Run the test build with `pedtest.txt` = 512 and play the same
   material. When execution enters a region, the emulator runs the translated
   code until it leaves (or 48 block ends have passed) with every memory write
   journalled, saves the outcome, puts memory and the processor back, then runs
   the interpreter from the same start for the same number of block ends and
   compares: the whole processor record (registers, flags, x87 and SSE state),
   every byte written, and that neither wrote anything the other did not. The
   first 300 entries at each entry point are compared, then one in 32.
   `pedBlocks('report')` prints the result per entry point and how many
   compared paths ran through each block.
   Not comparable, and counted as such: paths that call out of the emulated
   machine, write memory through bulk or locked paths, write the command
   buffer the page reads, or leave the region at a point that is not the end
   of a block for the interpreter.
4. **Keep what passed.** `genregions.py BOXEDWINE_DIR RECORDING.log
   pedblocks_gen.h VERIFY.log 100` drops every region with a differing path and
   every block that fewer than 100 compared paths ran through. Build the
   normal variant with that.

`pedblocks_gen.h` in this folder is the result for a session from the title
screen through level `12345678910`: 5,063 blocks recorded, 6.5 million
compared paths matched, 2 differed, 4,991 blocks kept in 2,299 regions
(98.7% of recorded instruction executions). The two differing paths are one
entry point in the game-side DLL's `Present`, which reads a counter the page
updates concurrently; its region is dropped like any other failing one.
Two things the comparison does not cover: what happens when an instruction
inside a region faults, and the short entry and exit code of a production
region where it differs from the test build's (direct jumps between regions).

## Measured

`cpu.exe` micro-benchmark (integer loop, list walk with compares, calls with
stack arguments, double-precision "variable" arithmetic), same machine, run
back to back, nanoseconds per iteration:

| Build | int loop | list scan | call+ret | doubles |
|---|---|---|---|---|
| native (Wine) | 1 | 4 | 2 | 4 |
| stock 26R1 | 69 | 231 | 212 | 657 |
| + link-time optimisation | 60 | 219 | 190 | 597 |
| + tail calls | 40 | 144 | 157 | 502 |
| + flags and memory in line | 38 | 129 | 155 | 480 |

So the interpreter costs 10-20 ns per x86 instruction after the changes
(15-30 before), against well under 1 ns natively. What is left is the price of
interpreting at all: one indirect jump, an instruction-pointer update, and
memory-mapped register and flag state for every instruction. The next real
step is translating hot blocks to WebAssembly at run time, which Boxedwine does
not do (its JIT targets x64 and ARM hosts only).

In the game, level `12345678910` at its busiest (about 120 and 116 sprites on
screen), same game-side shortcuts everywhere, runs taken one after another:

| Emulator | ms per frame | frames per second |
|---|---|---|
| stock 26R1 | 38.6 / 35.7 | 24-26 |
| patched, no tail calls, translated blocks | 28.2 / 25.7 | 34-37 |
| patched, tail calls, translated blocks | 27.3 / 25.1 | 35-38 |

So for this game the translated blocks give nearly all of the gain and tail
calls only about 3% more; tail calls matter for code that is not translated
(the micro-benchmark above). The build without them is therefore a good
fallback, or could be the only build. Translating 4,428 blocks instead of the
hottest 1,018 made no measurable difference.

Not done: nothing here has been tried in Firefox or Safari; the tutorial level
and the editor have not been recorded, so their blocks run interpreted unless
they share code with what was recorded.

## Later measurements (10 December)

Timing now uses the CPU time the game thread really consumed per frame (read
from /proc by the test script), which does not depend on machine load.

- **Tutorial level: 60 fps with room to spare**, about 11 ms of CPU a frame on
  the patched emulator and 12.3 ms on stock 26R1 (budget 16.7 ms).
- **Stress level `12345678910`** at about 117 sprites: 24.6 ms with the block
  set above, 23.5 ms after re-recording with mid-block entry points (loops
  that jump back into the middle of a block) and the current game-side DLL:
  5,185 blocks recorded, 5,165 kept, 14.9 million matching comparisons. The 11
  differing comparisons were all one block in `ch_write` that reads a word the
  page updates concurrently; it is excluded like any other failing block.
- Returns and indirect jumps now chain through a per-thread target cache
  instead of going back to the run loop. This helps the call-heavy
  micro-benchmark (150 to 130 ns) and makes no measurable difference in the
  game.
- A sampling profile of the emulator itself (Chrome's profiler attached to the
  game's worker thread) at the stress level's busiest point: 40% translated
  block bodies, 21% branch instructions at block ends, 17% other interpreted
  code, 7% push/pop helpers, 9% run loop and block lookup, 4% SSE/x87 helpers.
  Memory access is already inlined into the blocks and is not a visible item.

The game-side DLL must not be rebuilt between recording and use: its blocks
are matched by their bytes, and a rebuilt DLL silently runs interpreted.


## Region translator (10 December, later)

CPU time per frame on the stress level, same method as above:

| Emulator | about 120 sprites | about 116 sprites |
|---|---|---|
| translated blocks (previous section) | 25.4 ms | 23.0 ms |
| regions, first version | 23.1 ms | 21.6 ms |
| regions with deferred flags, direct memory access and direct jumps between regions | 18.2 ms | 17.2 ms |
| the same with SSE/x87 helpers called directly | 18.2 ms | 16.9 ms |

That is 48-51 fps at the busiest moment and a locked 60 from about 104
sprites down. A profile of this build: 67% of the game thread's time in the
game's own regions, 9% in the game-side DLL's regions (its collision
shortcuts), 9% in interpreter handlers (a third of that is the call gate
doing collision work), 6% in SSE/x87 helpers, 3% in Wine library regions.

## 10 December, evening: after sound, gamepads and the mask gate

The stand-in DLLs changed (sound, gamepads, and the whole pixel-mask test moved
into the call gate as function 5), so the hot code was recorded again and the
region set rebuilt: 5,027 blocks recorded, 6,603,442 compared paths matched,
1 differed (a Wine library entry that reads a changing value; dropped), 4,957
blocks kept in 2,266 regions. The shortcut self-check compared 1,015,083
answers with the engine's own, none differing.

Stress level, CPU per frame with sound now running: 18.3 ms at 121 sprites,
16.7 ms at 117, 14.7 ms at 109, 60 frames a second from about 106 down. That is
the same as before the mask gate: moving that wrapper gained nothing measurable.

## Registers as arguments, and a return cache (10 December, night)

Each region is now two functions: an outer one with the interpreter's handler
signature, and an inner one that takes the eight registers as arguments plus
the number of the block to start at. A jump or call from one region to a block
of another tail-calls the other's inner function, so the registers are never
written to the processor record on the way. A translated call also notes, in a
256-entry per-thread table indexed by the stack slot of the return address,
which inner function that address belongs to; a translated return whose slot
still names its target goes straight there. Everything else leaves as before:
registers written back, next address looked up.

Two things learned on the way:

- The return note must not tie caller and return site into one byte-check
  group. Doing so merged 2,897 blocks into a single all-or-nothing group, one
  mismatch switched it off, and the build was 30% *slower* (22 ms). Instead
  each thread keeps a bit per region it has seen pass its byte check, and a
  call only notes a return site whose region has its bit set.
- Arguments are ordered by how often each register is used (eax, esp, ecx,
  esi, edx, edi, ebx, ebp here), since only the first few travel in machine
  registers.

Same recording as the evening build, verified again with the new code shape:
6,474,248 compared paths matched, 1 differed (region dropped), 4,952 blocks in
2,266 regions. The verification build looks every hand-over up, so the direct
tail calls and the return cache themselves are exercised only by playing: the
feature test (ride, bite, sound, Player 2, two pads) passes.

Stress level, CPU per frame: 17.2 ms at 120 sprites (was 18.3 at 121), 16.1 ms
at 116 (16.7 at 117), 14.8 ms at 112 (15.8 at 113). About 5%; the busiest
moment is still just over the 16.7 ms a frame has.

Tried after that and not kept: writing the SSE and SSE2 helpers' own statements
into the regions in place of the calls (11.7% of executed instructions, with
64-bit memory access on the fast path). It verified cleanly (6,419,758 paths
matched, none differed) but timed the same as the build above, 17.7 ms at 121
sprites and 16.1 ms at 117, for a megabyte more WebAssembly. The verified build
timed again in the same sitting: 17.1 ms at 120, 15.8 ms at 116, 15.0 ms at 112.

## Entry-point table instead of the return cache

A profile of the build above showed 17% of the game thread's busy time in the
regions' outer functions: indirect calls, and returns the cache missed, still
went through the address lookup. The return cache is replaced by a per-thread
table of region entry points (`CPU::pedEntry`, 4,096 slots by address hash).
An outer function notes the block it was entered at; any return or indirect
call or jump from a region looks its target up there and tail-calls the inner
function directly. Calls no longer store anything.

Result: outer functions fell from 17% to under 5% of busy time, but the inner
functions rose by the same amount and CPU per frame did not change measurably
(17.6 ms at 120 sprites against 17.1-18.6 ms for the previous build, on a
machine with another job running). So the cost is in entering a region
function at all, not in how it is found. The next step is fewer hand-overs:
regions that span calls.

## Cheaper memory access inside regions

Two things every translated memory access was doing, now gone from the fast
path:

- Storing the instruction's address in the processor record first, so that a
  fault would be reported at the right place. The address is now kept in a
  local and stored only on the general path, the only one that can fault.
  (Helpers that may fault inside themselves still get it stored beforehand.)
- Loading the segment base. ES, SS and DS are taken to start at zero: a region
  is entered only while they do, and after any instruction left to an
  interpreter handler the region checks again and leaves if one has changed.
  FS and GS are still read each time.

Verified: 5,736,979 compared paths matched, none differed; 4,950 blocks in
2,267 regions. Timed back to back with the previous build on a machine with
another job running: 16.4 ms at 120 sprites, 15.5 at 116, 14.8 at 112, against
17.4 at 121, 16.2 at 117, 15.1 at 113. About 4-5%, and the first build under
the 16.7 ms a frame has at the busiest moment.

## Regions that span calls (in progress)

Blocks are now grouped greedily along the busiest transfers between them, with
a call's target and its return site counted as transfers, up to 48 blocks a
region. A small function called in a loop lands in the loop's region, and the
call and the return become jumps inside one function (a return checks the
popped address against the region's own return sites first). Of the 11% of
block ends that were calls into another region, 10 points are now inside.

What it took to get this through verification:

- Byte-check groups are gone. Linking regions that hand over to one another
  into groups checked together had merged 2,817 blocks from four modules into
  one group, which failed as a whole and left most code interpreted. Each
  region's bytes are now checked on their own, a region holds blocks of one
  module only, and a direct hand-over to another region is taken only once
  this thread has run that region (a bit per region in `CPU::pedRegionBits`,
  set by its outer function).
- The verification build leaves the region at inner calls and returns and
  comes back in, so every function entry and return site is still a point
  where a comparison starts.
- `exclude.txt` lists blocks never to translate. Its one entry is the Wine
  routine that reads a value another thread keeps changing: its comparison
  fails by nature, and with larger regions that cost 6% of coverage.

State at this commit: verified with 5,625,532 paths matched and that one
differing (before the exclusion list); `pedblocks_gen.h` is that set, 4,846
blocks in 1,076 regions. A run with the exclusion list is verifying. Speed is
not established yet: the one timing so far was taken under heavy load from
another job and showed no gain.

**Result: not kept.** Timed three times each, interleaved with the previous
build, lowest CPU per frame seen: 15.9 ms at 116-119 sprites, 15.0 at 112-115,
14.2 at 108-111, against 15.0, 13.9 and 13.3 for the previous build. So regions
that span calls were about 7% *slower*. The likely reason is coverage: only
92.7% of the recorded instruction executions ended up translated (98.5%
before), because a block needs 100 compared paths to be kept and the larger
regions spread the comparisons more thinly. The generator, the patch and
`pedblocks_gen.h` are back at the state of "Cheaper memory access inside
regions", which is the build the public page uses. The call-spanning generator
is in the history (commit "regions span calls") for another try with a longer
verification run.

## Recorded again for page-played sound, on two levels (10 December, late)

The stand-in DLLs changed again (sound requests to the page, the mixer
parked), so the regions were recorded and verified again, this time on two
kinds of play added together: the stress level, and a 100-second walk through
the tutorial (right held, jumps of varying length, some running). The
generator takes several recordings and several verification logs.

5,477 blocks recorded; 10,946,979 compared paths matched over the two
verification runs and 1 differed (the Wine routine that reads a changing
value; its region is dropped); 5,371 blocks in 2,425 regions.

Stress level, CPU per frame on the game thread, one run each: 16.1 ms at
120-123 sprites, 14.9 at 116-119, 13.7 at 108-111, against 20.7, 18.7 and 16.4
for the previous regions with the new DLLs (whose own hot code no longer
matched). Tutorial walk: 7.9 ms mean, 8.9 ms in the worst second. The game's
other two busy threads are gone since the page plays the sound.

The recorder now counts every thread of the game's process, and the
verification build can compare a chosen other thread (`pedVerifyThread`,
`pedVerifyPick`, called from the page). That was built for the music decoder
and the mixer and has not been needed since they stopped running; it is
untested.
