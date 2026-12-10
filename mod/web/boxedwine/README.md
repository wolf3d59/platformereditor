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

5. **Translated blocks** (`source/emulation/cpu/normal/pedblocks.cpp`). One
   C++ function per hot block of the game's x86: the interpreter's own
   handlers inlined back to back, with each instruction's decoded record as a
   constant, so register numbers, displacements and immediates are folded into
   the code and nothing is dispatched inside the block. The block's last
   instruction (the branch) still goes through the interpreter. A translated
   block is used only when the bytes at its address match the recording, so a
   different exe simply runs interpreted. Boxedwine's own team tried the same
   idea in 2023 (branch `james/aot2`) and did not finish it.

## Producing and testing the translated blocks

Build variants (`make multiThreaded` in `project/emscripten`, after `rm -rf Build`):

| Command | Use |
|---|---|
| `make multiThreaded` | normal: tail calls, translated blocks |
| `make multiThreaded PED= PEDLD=` | for browsers without WebAssembly tail calls |
| `make multiThreaded PED="-mtail-call -DPED_TAIL -DPED_VERIFY"` | test build, see below |

1. **Record.** In a normal build, `pedBlocks('start')` in the page's console,
   play, then `pedBlocks('dump')`. The emulator prints the blocks the game
   thread entered most, hottest first, until 99.5% of executed instructions
   are covered.
2. **Generate everything.** `genblocks.py RECORDING.log pedblocks_gen.h`, copy
   it to `source/emulation/cpu/normal/`, build the test variant.
3. **Test.** Run the test build with `pedtest.txt` = 512 and play the same
   material. Every time a translated block is about to run, the emulator first
   runs the interpreter over a private copy of the same instructions with all
   memory writes journalled, saves the outcome, puts memory and the processor
   state back, runs the translated block, and compares: the whole processor
   state (registers, flags, x87 and SSE), every byte written, and that nothing
   else was written. The first 300 runs of each block are compared, then one
   in 32. `pedBlocks('report')` prints the count per block.
   Not comparable, and counted as such: blocks that call out of the emulated
   machine (window system, our own gate), read the clock, write memory through
   bulk or locked paths, or write the command buffer the page reads.
4. **Keep what passed.** `genblocks.py RECORDING.log pedblocks_gen.h
   VERIFY.log 100` keeps only blocks compared at least 100 times with every
   comparison equal and none incomparable. Build the normal variant with that.

`pedblocks_gen.h` in this folder is the result for a session from the title
screen through level `12345678910`: 4,666 blocks recorded, 4,440 ran under
test, 15.5 million comparisons, none different; 4,428 kept, covering 93% of
the recorded instruction executions. To check that the test can fail, one
constant in one block of the game's level code (0x61ede9) was changed on
purpose and the test repeated: that block was reported 581 times ("memory
differs") and no other block was.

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

