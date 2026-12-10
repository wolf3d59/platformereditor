#!/usr/bin/env python3
"""Region translator: turn a hot-block recording into C++ for the patched Boxedwine.

    genregions.py BOXEDWINE_SOURCE RECORDING.log OUT.h [VERIFY.log [MIN]]

RECORDING.log holds the "pedaot: R" lines printed after pedBlocks('dump'): for each block the game thread entered,
its address, bytes, and the emulator's decoded record of every instruction.

Blocks that hand over to one another often become one C++ function (a region).  Inside it the eight x86 registers live in local
variables, a conditional jump is an `if` and a `goto`, and the common integer instructions are written out directly
(TEMPLATES below).  Anything else is done by the interpreter's own handler, inlined, with the registers written back
around it.  The function is entered at whichever of its blocks execution arrives at.

Each region is an outer function with the interpreter's handler signature and an inner one that takes the eight
registers as arguments.  A jump or call to a block of another region tail-calls that region's inner function, the
registers staying in arguments.  A return or an indirect call or jump does the same when its target is a block
this thread has already entered a region at (see PED_X_FIND in pedblocks.cpp).  Every other way out writes the
registers back and looks the next address up.

Blocks are grouped along the busiest transfers, calls and their return sites included, so a region usually holds
a loop together with the small functions it calls; such a call and its return are jumps inside the function.

With VERIFY.log (printed by a verification build after pedBlocks('report')) the output keeps only regions whose
compared paths all matched the interpreter, and inside them only blocks that at least MIN (default 100) compared
paths ran through.  See README.md for the method.
"""
import re, sys, os, collections

SRC, LOG, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
VERIFY = sys.argv[4] if len(sys.argv) > 4 else None
MIN = int(sys.argv[5]) if len(sys.argv) > 5 else 100
MAX_REGION = 48             # blocks in one function

# ---------------------------------------------------------------------------------------------- the recording
class Op:
    def __init__(self, name, w):
        self.name, self.w = name, w
        self.disp, self.imm = w[1], w[3]
        self.reg, self.rm = (w[4] >> 16) & 0xff, (w[4] >> 24) & 0xff
        b0, b1, b2 = w[5] & 0xff, (w[5] >> 8) & 0xff, (w[5] >> 16) & 0xff
        self.base, self.index = b0 & 15, b0 >> 4
        self.scale, self.len = b1 & 15, b1 >> 4
        self.ea16 = (b2 >> 3) & 1

blocks = {}
for line in open(LOG, errors="replace"):
    m = re.search(r"pedaot: (BEGIN|R)\b\s*(.*)", line)
    if not m: continue
    if m.group(1) == "BEGIN": blocks = {}; continue
    parts = [x.split() for x in m.group(2).split("|")]
    h = parts[0]
    if len(h) < 5: continue
    b = dict(eip=int(h[0], 16), nops=int(h[1]), len=int(h[2]), count=int(h[3]), bytes=h[4],
             ops=[Op(x[1], [int(v, 16) for v in x[2:]]) for x in parts[1:] if len(x) > 3 and x[0] == "O"])
    if len(b["ops"]) != b["nops"] or len(b["bytes"]) != 2 * b["len"] or sum(o.len for o in b["ops"]) != b["len"]: continue
    if any(o.name == "?" for o in b["ops"]): continue
    blocks[b["eip"]] = b
recorded = len(blocks)

# handlers that end a block or leave it some other way than "go on to the next instruction"
special = set()
for fn in os.listdir(os.path.join(SRC, "source/emulation/cpu/normal")):
    if not fn.endswith(".h"): continue
    text = open(os.path.join(SRC, "source/emulation/cpu/normal", fn), errors="replace").read()
    for m in re.finditer(r"void OPCALL (normal_\w+)\(CPU\* ?cpu, DecodedOp\* ?op\) ?\{(.*?)\n\}", text, re.S):
        body = m.group(2)
        if "NEXT_DONE" in body or "NEXT_BRANCH" in body or "NEXT()" not in body: special.add(m.group(1))
OUTSIDE = {"normal_int99", "normal_int9A", "normal_int9B", "normal_rdtsc", "normal_cpuid"}     # effects beyond the emulated machine

JCC = {"O": "o", "NO": "!o", "B": "b", "NB": "!b", "Z": "z", "NZ": "!z", "BE": "be", "NBE": "!be",
       "S": "s", "NS": "!s", "P": "p", "NP": "!p", "L": "l", "NL": "!l", "LE": "le", "NLE": "!le"}
def s32(v): return v - (1 << 32) if v & 0x80000000 else v
def s8(v): v &= 0xff; return v - 256 if v & 0x80 else v

def final_kind(b):
    """how a block ends: (kind, target address or None)"""
    o = b["ops"][-1]; end = b["eip"] + b["len"]; n = o.name
    if n.startswith("normal_jump") and n[11:] in JCC: return "jcc", (end + s32(o.imm)) & 0xffffffff
    if n == "normal_jmp8": return "jmp", (end + s8(o.imm)) & 0xffffffff
    if n == "normal_jmp32": return "jmp", (end + s32(o.imm)) & 0xffffffff
    if n == "normal_callJd": return "call", (end + s32(o.imm)) & 0xffffffff
    if n in ("normal_retn32", "normal_retn32Iw", "normal_callE32", "normal_callR32", "normal_jmpE32", "normal_jmpR32") and not o.ea16: return "ind", None
    if n in special: return "handler", None          # leave before it; the interpreter runs it
    return "flow", None                               # an ordinary instruction: the block just ran into known code

# ---------------------------------------------------------------------------------------------- what was verified
keep_blocks = None
if VERIFY:
    entries, cover = {}, {}
    for line in open(VERIFY, errors="replace"):
        m = re.search(r"pedaot: (VBEGIN|V|C) ?(.*)", line)
        if not m: continue
        if m.group(1) == "VBEGIN": entries, cover = {}, {}; continue
        for item in m.group(2).split():
            f = item.split(":")
            if m.group(1) == "V" and len(f) == 5: entries[int(f[0], 16)] = [int(x) for x in f[1:]]
            if m.group(1) == "C" and len(f) == 2: cover[int(f[0], 16)] = int(f[1])
    bad_entries = set(a for a, (ok, bad, unv, faults) in entries.items() if bad)
    keep_blocks = set(a for a, n in cover.items() if n >= MIN)
    print("verification log: %d entry points, %d with a differing path; %d blocks on %d+ compared paths" % (
        len(entries), len(bad_entries), len(keep_blocks), MIN))

# ---------------------------------------------------------------------------------------------- regions
EXCLUDE = set()
_ex = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exclude.txt")
if os.path.exists(_ex): EXCLUDE = set(int(l.split()[0], 16) for l in open(_ex) if l.strip() and not l.startswith("#"))
def usable(b):
    if any(o.name in OUTSIDE for o in b["ops"]): return False
    if b["eip"] in EXCLUDE: return False
    return True
cand = {a: b for a, b in blocks.items() if usable(b) and (keep_blocks is None or a in keep_blocks)}

def successors(b):
    kind, target = final_kind(b); end = b["eip"] + b["len"]
    if kind == "jcc": return [target, end]
    if kind == "jmp": return [target]
    if kind == "flow": return [end]
    return []

# Blocks are grouped greedily along the busiest transfers between them: jumps, fall-throughs, and calls together
# with their return sites, so that a small function called in a loop ends up in the loop's region and the call and
# the return are plain jumps.  Two groups are joined only while the result stays within MAX_REGION blocks.
edges = []
for a, b in cand.items():
    kind, target = final_kind(b); end = a + b["len"]; n = b["count"]
    if kind == "jcc": edges += [(n / 2, a, target), (n / 2, a, end)]
    elif kind == "jmp": edges.append((n, a, target))
    elif kind == "flow": edges.append((n, a, end))
    elif kind == "call": edges += [(n, a, target), (n, a, end)]
parent = {a: a for a in cand}; size = {a: 1 for a in cand}
def find(a):
    while parent[a] != a: parent[a] = parent[parent[a]]; a = parent[a]
    return a
# ... and only within one module (addresses with no gap of a megabyte between them): a region's bytes are checked
# together, when the first of its blocks is decoded, and another module may not be loaded yet at that moment
module, last = {}, None
for a in sorted(cand):
    if last is None or a - last > 0x100000: mod_id = a
    module[a] = mod_id; last = a
for n, a, t in sorted(edges, key=lambda e: (-e[0], e[1], e[2])):
    if t not in cand or module[a] != module[t]: continue
    ra, rt = find(a), find(t)
    if ra != rt and size[ra] + size[rt] <= MAX_REGION: parent[ra] = rt; size[rt] += size[ra]
groups = collections.defaultdict(list)
for a in sorted(cand): groups[find(a)].append(a)
regions = list(groups.values())
if VERIFY:      # a region with any differing path is dropped whole
    regions = [g for g in regions if not any(a in bad_entries for a in g)]
regions.sort(key=lambda g: g[0])

# ---------------------------------------------------------------------------------------------- code for instructions
reg_use = collections.Counter()      # how often each register is named, weighted by executions: orders the arguments
FLAT = (0, 2, 3)        # ES, SS, DS: a region only runs while their bases are zero (checked where it is entered and after any handler)
def segbase(i): return "0u" if i in FLAT else "cpu->seg[%d].address" % i
class Ctx:
    """per-region bookkeeping while emitting"""
    weight = 1
    def r(self, i):                    # read a 32-bit register (8 is the decoder's "no register": zero)
        if i == 8: return "0u"
        reg_use[i] += self.weight; return "r%d" % i
    def w(self, i): reg_use[i] += self.weight; return "r%d" % i
    def r8(self, i):
        if i < 4: return "(U8)%s" % self.r(i)
        return "(U8)(%s >> 8)" % self.r(i - 4)
    def w8(self, i, v):
        if i < 4: return "%s = (%s & 0xffffff00u) | (U8)(%s);" % (self.w(i), self.r(i), v)
        return "%s = (%s & 0xffff00ffu) | ((U32)(U8)(%s) << 8);" % (self.w(i - 4), self.r(i - 4), v)
    def ea(self, o):
        t = [segbase(o.base), self.r(o.rm)]
        if o.index != 8: t.append("(%s << %d)" % (self.r(o.index), o.scale))
        if o.disp: t.append("0x%xu" % o.disp)
        return " + ".join(x for x in t if x != "0u") or "0u"

FLAG32 = dict(add="FLAGS_ADD32", sub="FLAGS_SUB32", cmp="FLAGS_CMP32", test="FLAGS_TEST32", **{"and": "FLAGS_AND32", "or": "FLAGS_OR32"}, xor="FLAGS_XOR32")
CALC = dict(add="+", sub="-", cmp="-", test="&", xor="^", **{"and": "&", "or": "|"})
SYNC = "if (fp) { cpu->dst.u32 = fd; cpu->src.u32 = fs; cpu->result.u32 = fr; cpu->lazyFlagType = (LazyFlagType)fp; fp = 0; }"
def flags32(kind, d, s):
    """a 32-bit flag-setting result: kept in locals (fd, fs, fr, and its kind in fp) and written to the interpreter's
    lazy flag record only when something needs it there (SYNC: a handler, a condition not known here, any exit)"""
    return "fd = %s; fs = %s; fr = fd %s fs; fp = %s;" % (d, s, CALC[kind], FLAG32[kind])
def flags8(kind, d, s):
    """8-bit results touch only the low bytes of the record, so they are written at once, after what was pending"""
    t = {"cmp": "FLAGS_CMP8", "test": "FLAGS_TEST8"}[kind]
    return SYNC + " fd = (U8)(%s); fs = (U8)(%s); fr = (U8)(fd %s fs); cpu->dst.u8 = (U8)fd; cpu->src.u8 = (U8)fs; cpu->result.u8 = (U8)fr; cpu->lazyFlagType = %s;" % (d, s, CALC[kind], t)


# SSE, SSE2 and x87 handlers are all one-line wrappers around a helper (common_<name>) taking the processor record,
# register numbers and an address.  The wrapper's text is read from the emulator's source, so the helper is called
# exactly as the interpreter calls it, but with the address worked out from the register locals.  Forms that pass a
# general register through the processor record (R32, Gd, AX ...) are left to the generic handler path.
FAMILY = {}
def _families():
    cpu_dir = os.path.join(SRC, "source/emulation/cpu")
    for normal, defs in (("normal_sse.h", "common_sse_def.h"), ("normal_sse2.h", "common_sse2_def.h"), ("normal_fpu.h", "common_fpu_def.h")):
        text = open(os.path.join(cpu_dir, "normal", normal), errors="replace").read()
        macros = dict(re.findall(r"#define (\w+)\(name\) void OPCALL normal_##name\(CPU\* cpu, DecodedOp\* op\) \{(.*)\}", text))
        for kind, name in re.findall(r"^(\w+)\((\w+)\)", open(os.path.join(cpu_dir, "common", defs), errors="replace").read(), re.M):
            if kind not in macros or re.search(r"R32|R16|R8|R64|Gd|Gw|Gb|AX|Rd", name): continue
            body = macros[kind].replace("START_OP(cpu, op);", "").replace("NEXT();", "").strip()
            if re.search(r"E[A-D]X|E[SD]I|E[SB]P", body): continue
            FAMILY["normal_" + name] = body.replace("common_##name", "common_" + name)
_families()
def family(o, c):
    body = FAMILY.get(o.name)
    if body is None or o.ea16: return None
    flags = "fillFlags" in body or re.search(r"comis|COMI", o.name) is not None
    x87 = o.name.startswith("normal_F")        # some x87 instructions read the flags (FCMOVcc): always hand them a current record
    code = body.replace("eaa(cpu, op)", c.ea(o)).replace("(U8)op->imm", "(U8)0x%xu" % (o.imm & 0xff)).replace("op->reg", str(o.reg)).replace("op->rm", str(o.rm))
    if "op->" in code: return None
    return (SYNC + " " if flags or x87 else "") + code, True, "clobber" if flags else None

def tmpl(o, c):
    """(C++ statements, may fault, flag kind set or None/'clobber') for one instruction, or None if there is no template"""
    n = o.name[7:]
    if o.ea16: return None
    imm = "0x%xu" % o.imm
    f = family(o, c)
    if f: return f
    m = re.fullmatch(r"(add|sub|cmp|test|and|or|xor)32_reg", n)
    if m:
        k = m.group(1); code = flags32(k, c.r(o.reg), imm)
        if k not in ("cmp", "test"): code += " %s = fr;" % c.w(o.reg)
        return code, False, FLAG32[k]
    m = re.fullmatch(r"(add|sub|cmp|test|and|or|xor)r32r32", n)
    if m:
        k = m.group(1); code = flags32(k, c.r(o.reg), c.r(o.rm))
        if k not in ("cmp", "test"): code += " %s = fr;" % c.w(o.reg)
        return code, False, FLAG32[k]
    m = re.fullmatch(r"(add|sub|cmp|and|or|xor)r32e32", n)
    if m:
        k = m.group(1); code = "{ U32 v_ = PED_RD32(%s); %s }" % (c.ea(o), flags32(k, c.r(o.reg), "v_"))
        if k != "cmp": code += " %s = fr;" % c.w(o.reg)
        return code, True, FLAG32[k]
    if n == "cmpe32r32": return "{ U32 v_ = PED_RD32(%s); %s }" % (c.ea(o), flags32("cmp", "v_", c.r(o.reg))), True, FLAG32["cmp"]
    if n == "cmp32_mem": return "{ U32 v_ = PED_RD32(%s); %s }" % (c.ea(o), flags32("cmp", "v_", imm)), True, FLAG32["cmp"]
    if n == "add32_mem": return "{ U32 a_ = %s; U32 v_ = PED_RD32(a_); %s PED_WR32(a_, fr); }" % (c.ea(o), flags32("add", "v_", imm)), True, FLAG32["add"]
    if n == "cmp8_mem": return "{ U32 v_ = PED_RD8(%s); %s }" % (c.ea(o), flags8("cmp", "v_", imm)), True, "FLAGS_CMP8"
    if n == "cmpe8r8": return "{ U32 v_ = PED_RD8(%s); %s }" % (c.ea(o), flags8("cmp", "v_", c.r8(o.reg))), True, "FLAGS_CMP8"
    if n == "cmp8_reg": return flags8("cmp", c.r8(o.reg), imm), False, "FLAGS_CMP8"
    if n == "test8_reg": return flags8("test", c.r8(o.reg), imm), False, "FLAGS_TEST8"
    if n == "testr8r8": return flags8("test", c.r8(o.reg), c.r8(o.rm)), False, "FLAGS_TEST8"
    if n == "movr32e32": return "%s = PED_RD32(%s);" % (c.w(o.reg), c.ea(o)), True, None
    if n == "move32r32": return "PED_WR32(%s, %s);" % (c.ea(o), c.r(o.reg)), True, None
    if n == "move32": return "PED_WR32(%s, %s);" % (c.ea(o), imm), True, None
    if n == "movr32r32": return "%s = %s;" % (c.w(o.reg), c.r(o.rm)), False, None
    if n == "movr32": return "%s = %s;" % (c.w(o.reg), imm), False, None
    if n == "leaR32": return "{ U32 a_ = %s; %s = a_; }" % (c.ea(o), c.w(o.reg)), False, None
    if n == "movEaxOd": return "%s = PED_RD32(%s + 0x%xu);" % (c.w(0), segbase(o.base), o.disp), True, None
    if n == "movGdXzE8": return "%s = PED_RD8(%s);" % (c.w(o.reg), c.ea(o)), True, None
    if n == "movGdXzE16": return "%s = PED_RD16(%s);" % (c.w(o.reg), c.ea(o)), True, None
    if n == "movGdSxE8": return "%s = (U32)(S32)(S8)PED_RD8(%s);" % (c.w(o.reg), c.ea(o)), True, None
    if n == "movr8": return c.w8(o.reg, imm), False, None
    if n == "movr8e8": return "{ U8 v_ = PED_RD8(%s); %s }" % (c.ea(o), c.w8(o.reg, "v_")), True, None
    if n == "move8r8": return "PED_WR8(%s, %s);" % (c.ea(o), c.r8(o.reg)), True, None
    if n == "move8": return "PED_WR8(%s, (U8)%s);" % (c.ea(o), imm), True, None
    sp_r, sp_w = "r4", "r4"
    if n in ("pushEd_reg", "push32imm", "pushEd_mem"):
        reg_use[4] += c.weight
        v = c.r(o.reg) if n == "pushEd_reg" else imm if n == "push32imm" else "PED_RD32(%s)" % c.ea(o)
        return "{ U32 v_ = %s; U32 s_ = r4 - 4; PED_WR32(s_, v_); r4 = s_; }" % v, True, None
    if n == "popEd_reg":
        reg_use[4] += c.weight
        return "{ U32 v_ = PED_RD32(r4); r4 += 4; %s = v_; }" % c.w(o.reg), True, None
    if n in ("inc32_reg", "dec32_reg"):
        t = "FLAGS_INC32" if n[0] == "i" else "FLAGS_DEC32"
        code = SYNC + " cpu->oldCF = cpu->getCF(); fd = %s; fr = fd %s 1; cpu->dst.u32 = fd; cpu->result.u32 = fr; cpu->lazyFlagType = %s; %s = fr;" % (
            c.r(o.reg), "+" if n[0] == "i" else "-", t, c.w(o.reg))
        return code, False, t
    return None

generic = []
def condition(cc, kind):
    """C++ for an x86 condition, from the operands of the instruction that set the flags when that is known"""
    neg = cc.startswith("!"); k = cc.lstrip("!"); e = None
    if kind in ("FLAGS_CMP32", "FLAGS_SUB32"):
        e = {"z": "fd == fs", "b": "fd < fs", "be": "fd <= fs", "s": "(S32)fr < 0", "l": "(S32)fd < (S32)fs", "le": "(S32)fd <= (S32)fs",
             "o": "(((fd ^ fs) & (fd ^ fr)) >> 31) != 0"}.get(k)
    elif kind in ("FLAGS_TEST32", "FLAGS_AND32", "FLAGS_OR32", "FLAGS_XOR32"):
        e = {"z": "fr == 0", "b": "false", "be": "fr == 0", "s": "(S32)fr < 0", "l": "(S32)fr < 0", "le": "(S32)fr <= 0", "o": "false"}.get(k)
    elif kind == "FLAGS_CMP8":
        e = {"z": "fd == fs", "b": "fd < fs", "be": "fd <= fs", "s": "(fr & 0x80) != 0", "l": "(S8)fd < (S8)fs", "le": "(S8)fd <= (S8)fs"}.get(k)
    elif kind == "FLAGS_TEST8":
        e = {"z": "fr == 0", "b": "false", "be": "fr == 0", "s": "(fr & 0x80) != 0", "l": "(S8)fr < 0", "le": "(S8)fr <= 0", "o": "false"}.get(k)
    elif kind in ("FLAGS_ADD32", "FLAGS_INC32", "FLAGS_DEC32"):
        e = {"z": "fr == 0", "s": "(S32)fr < 0"}.get(k)
        if kind == "FLAGS_ADD32" and k == "b": e = "fr < fd"
    if e is None:       # ask the interpreter's flag record (the caller writes pending flags to it first)
        generic.append(1)
        e = {"z": "cpu->getZF()", "b": "cpu->getCF()", "be": "(cpu->getZF() || cpu->getCF())", "s": "(cpu->getSF() != 0)", "o": "(cpu->getOF() != 0)",
             "p": "(cpu->getPF() != 0)", "l": "(cpu->getSF() != cpu->getOF())", "le": "(cpu->getZF() || cpu->getSF() != cpu->getOF())"}[k]
    return "!(%s)" % e if neg else "(%s)" % e

# ---------------------------------------------------------------------------------------------- emit
out = ["// generated by mod/web/boxedwine/genregions.py from a recording; do not edit", ""]
table, stats, ends, fallbacks = [], collections.Counter(), collections.Counter(), collections.Counter()
row_of = {}
for g in regions:
    for a in g: row_of[a] = len(row_of)

region_of = {a: i for i, g in enumerate(regions) for a in g}
entry_of = {a: k for g in regions for k, a in enumerate(g)}
links = []
bodies = []
FLUSH, RELOAD = "PED_FLUSH", "PED_RELOAD"
for ri, g in enumerate(regions):
    c = Ctx(); inside = set(g); body = []; direct = set(); finds = False
    def leave(target):
        """jump to the start of a block of a region (this one, entered afresh, or another): registers stay in arguments"""
        direct.add(target)
        return "goto xd_%x;" % target
    def goto(target, chain):
        """go to a block start: inside the region a jump (counted like the interpreter's hand-over when the instruction is a branch)"""
        ends["inside" if target in inside else ("other region" if target in row_of else "not recorded")] += blocks[cur]["count"] / (2 if two else 1)
        if target in inside:
            if chain: return "if (--cpu->pedChain <= 0) { xeip = 0x%xu; goto x_out; } goto L_%x;" % (target, target)
            return "goto L_%x;" % target
        if chain and target in row_of: return leave(target)
        return "xeip = 0x%xu; goto %s;" % (target, "x_chain" if chain else "x_go")
    def goto_plain(target):
        if target in inside: return "PED_CALL_IN(0x%xu, L_%x)" % (target, target)
        return leave(target)
    # where a return may come back to without leaving: the return sites of this region's calls to its own blocks
    sites = sorted(set(a_ + blocks[a_]["len"] for a_ in g if final_kind(blocks[a_])[0] == "call" and final_kind(blocks[a_])[1] in inside and a_ + blocks[a_]["len"] in inside))
    def ret_dispatch():
        if not sites: return "goto x_find;"
        ends["return inside (possible)"] += 0
        return "PED_RET_IN(switch (xeip) { %s default: goto x_find; })" % " ".join("case 0x%xu: if (--cpu->pedChain <= 0) goto x_out; goto L_%x;" % (r_, r_) for r_ in sites)
    def push_return(end): return "{ U32 s_ = r4 - 4; PED_WR32(s_, 0x%xu); r4 = s_; }" % end
    for a in g:
        b = blocks[a]; kind, target = final_kind(b); end = a + b["len"]; cur = a; two = kind == "jcc"
        c.weight = b["count"]
        if kind in ("ind", "handler"): ends[kind if kind != "ind" else "return or indirect"] += b["count"]
        body.append("    L_%x: PED_COV(%d)" % (a, row_of[a]))
        addr = a; lastflags = None
        ops = b["ops"] if kind == "flow" else b["ops"][:-1]
        for o in ops:
            t = tmpl(o, c)
            if t:
                code, faults, fl = t
                if fl: lastflags = None if fl == "clobber" else fl
                # where a fault would be reported: kept in a local, and stored only on the slow path of a memory access;
                # a helper that may fault inside itself needs it in the processor record beforehand
                if "common_" in code or "cpu->getCF()" in code: code = "cpu->eip.u32 = 0x%xu; %s" % (addr, code)
                elif faults: code = "ip_ = 0x%xu; %s" % (addr, code)
                body.append("        " + code); stats["direct"] += b["count"]
            else:
                lastflags = None            # the handler may have set or needed flags: nothing is known afterwards
                fallbacks[o.name] += b["count"]
                words = ", ".join("0x%xu" % w for w in o.w)
                code = "%s cpu->eip.u32 = 0x%xu; fb = true; PED_FB(%s, %s) fb = false; %s" % (FLUSH, addr, o.name, words, RELOAD)
                if o.name in special: code += " if (cpu->pedBail) goto x_bail;"
                code += " if (PED_SEGS) { xeip = 0x%xu; goto x_go; }" % (addr + o.len)
                body.append("        " + code); stats["handler"] += b["count"]
            addr += o.len
        o = b["ops"][-1]
        if kind == "jcc":
            del generic[:]; cond = condition(JCC[o.name[11:]], lastflags)
            body.append("        %sif (%s) { %s } else { %s }" % (SYNC + " " if generic else "", cond, goto(target, True), goto(end, True)))
            stats["fused" if lastflags else "unfused"] += b["count"]
        elif kind == "jmp": body.append("        " + goto(target, True))
        elif kind == "call":
            reg_use[4] += c.weight
            ends["call inside" if target in inside else "call into another region" if target in row_of else "call elsewhere"] += b["count"]
            body.append("        ip_ = 0x%xu; %s %s" % (addr, push_return(end), goto_plain(target) if target in row_of else "xeip = 0x%xu; goto x_chain;" % target))
        elif kind == "ind":
            reg_use[4] += c.weight; n = o.name[7:]
            pre = "ip_ = 0x%xu; " % addr; where = "x_find"; finds = True
            if n == "retn32": code = "xeip = PED_RD32(r4); r4 += 4;"
            elif n == "retn32Iw": code = "xeip = PED_RD32(r4); r4 += 4 + 0x%xu;" % o.imm
            elif n == "callE32": code = "xeip = PED_RD32(%s); %s" % (c.ea(o), push_return(end))
            elif n == "callR32": code = "xeip = %s; %s" % (c.r(o.reg), push_return(end))
            elif n == "jmpE32": code = "xeip = PED_RD32(%s);" % c.ea(o)
            else: code = "xeip = %s;" % c.r(o.reg)
            body.append("        " + pre + code + " " + (ret_dispatch() if n.startswith("retn32") else "goto %s;" % where))
        elif kind == "handler": body.append("        xeip = 0x%xu; goto x_go;" % addr)
        else: body.append("        " + goto(end, False))
        table.append((a, b["len"], "".join("\\x" + b["bytes"][i:i + 2] for i in range(0, len(b["bytes"]), 2)), g[0], ri))
    f = []
    f.append("static uintptr_t rgb_%x(PED_PARAMS) {" % g[0])
    f.append("    KMemory* const m = cpu->memory; const U32* const mmu = PED_MMU(m); U32 xeip = 0, ip_ = 0, fd = 0, fs = 0, fr = 0, fp = 0; DecodedOp* n_; bool fb = false; (void)mmu;   // fb: inside a handler, which works on the processor record itself")
    f.append("    try {")
    f.append("    switch (e) {")
    for k, a in enumerate(g): f.append("        case %d: goto L_%x;" % (k, a))
    f.append("        default: __builtin_unreachable();")
    f.append("    }")
    f += body
    f.append("    } catch (...) { if (!fb) { %s } throw; }" % FLUSH)       # a fault inside: the registers must be where a handler would have left them
    f.append("    x_bail: cpu->pedBail = 0; cpu->pedExitKind = 1; cpu->nextOp = cpu->getNextOp(); return 0;")
    f.append("    x_out: %s cpu->eip.u32 = xeip; PED_LOOKUP(n_); cpu->nextOp = n_; return 0;" % FLUSH)
    f.append("    x_chain: %s cpu->eip.u32 = xeip; PED_LOOKUP(n_); if (!n_) { cpu->nextOp = nullptr; return 0; } return (uintptr_t)n_;" % FLUSH)
    f.append("    x_go: %s cpu->eip.u32 = xeip; PED_LOOKUP(n_); if (!n_) { cpu->nextOp = nullptr; return 0; } return (uintptr_t)n_ | 1;" % FLUSH)
    if finds: f.append("    x_find: %s PED_X_FIND();" % SYNC)
    for d in sorted(direct): f.append("    xd_%x: xeip = 0x%xu; %s PED_X_DIRECT(rgb_%x, %d, %d);" % (d, d, SYNC, regions[region_of[d]][0], entry_of[d], region_of[d]))
    f.append("}")
    f.append("static void rgn_%x(CPU* cpu, DecodedOp* op) {" % g[0])
    f.append("    PED_RGN_ENTER(rgn_%x)" % g[0])
    f.append("    if (cpu->stackMask != 0xffffffff || PED_SEGS) PED_INTERPRET();")
    f.append("    U32 e;")
    f.append("    switch (cpu->eip.u32) {")
    for k, a in enumerate(g): f.append("        case 0x%xu: e = %d; break;" % (a, k))
    f.append("        default: PED_INTERPRET();")
    f.append("    }")
    f.append("    PED_NOTE(re_%x[e], %d)" % (g[0], ri))
    f.append("    PED_RUN(rgb_%x, e);" % g[0])
    f.append("}\n")
    bodies += f

order = [i for i, _ in reg_use.most_common()] + [i for i in range(8) if i not in reg_use]
head = ["// the registers as arguments, most used first (the first few travel in machine registers)",
        "#define PED_PARAMS CPU* cpu, U32 e, " + ", ".join("U32 r%d" % i for i in order),
        "#define PED_ARGS " + ", ".join("r%d" % i for i in order),
        "#define PED_LOADARGS " + ", ".join("cpu->reg[%d].u32" % i for i in order),
        "#define PED_FLUSH " + SYNC + " " + " ".join("cpu->reg[%d].u32 = r%d;" % (i, i) for i in range(8)),
        "#define PED_RELOAD " + " ".join("r%d = cpu->reg[%d].u32;" % (i, i) for i in range(8)), ""]
for g in regions: head.append("static uintptr_t rgb_%x(PED_PARAMS);" % g[0])
for g in regions: head.append("static void rgn_%x(CPU* cpu, DecodedOp* op);" % g[0])
for g in regions: head.append("static const PedEntry re_%x[] = { %s };" % (g[0], ", ".join("{ 0x%xu, %d, rgb_%x }" % (a, k, g[0]) for k, a in enumerate(g))))
head.append("")
out += head + bodies

# each region's bytes are checked on their own (the number in the table says which rows belong together)
def gfind(i): return i
out.append("static const PedBlock pedBlocks[] = {")
out += ['  { 0x%x, %d, "%s", rgn_%x, %d },' % (a, ln, by, head, gfind(ri)) for a, ln, by, head, ri in table]
out.append('  { 0, 0, "", nullptr, 0 } };')
out.append('static_assert(%d <= 4096, "more regions than CPU::pedRegionBits has bits");' % len(regions))
open(OUT, "w").write("\n".join(out) + "\n")

tot = sum(b["count"] * b["nops"] for b in blocks.values()) or 1
done = sum(blocks[a]["count"] * blocks[a]["nops"] for g in regions for a in g)
body_n = stats["direct"] + stats["handler"] or 1
print("%d blocks recorded; %d in %d regions (largest %d), covering %.1f%% of the recorded instruction executions" % (
    recorded, len(row_of), len(regions), max(len(g) for g in regions), 100 * done / tot))
print("instructions written out directly: %.1f%%; through the interpreter's handler: %.1f%%; conditional jumps using the compare directly: %.1f%%" % (
    100 * stats["direct"] / body_n, 100 * stats["handler"] / body_n, 100 * stats["fused"] / (stats["fused"] + stats["unfused"] or 1)))
et = sum(ends.values()) or 1
print("how blocks end (weighted by executions): " + ", ".join("%s %.0f%%" % (k, 100 * v / et) for k, v in ends.most_common()))
print("most executed instructions still going through handlers: " + ", ".join("%s %.2f%%" % (k[7:], 100 * v / body_n) for k, v in fallbacks.most_common(24)))
