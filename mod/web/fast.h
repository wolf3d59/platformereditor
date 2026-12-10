/* Shortcuts for the engine's hottest routines, patched into the running game (pedtest.txt bit 64 turns them off).
 *
 * Measured in the browser with the page-side profiler, half of a busy frame went into collision_rectangle():
 * the engine walks every instance of the object asked for and calls a general test on each, which sets up an
 * exception frame, looks the sprite up twice and converts floats back and forth before it compares four numbers.
 * Under an interpreting emulator every one of those steps costs.  The stand-ins below answer the common case
 * (plain sprite, bounding box up to date, boxes apart) with a handful of loads and compares, and hand everything
 * else to the original code, so results are the same.
 *
 * Addresses are for the Mario Editor v1.4 engine build; each patch is applied only if the bytes there match. */
#define FI32(p, o) (*(int *)((BYTE *)(p) + (o)))
#define FU8(p, o)  (*(BYTE *)((BYTE *)(p) + (o)))
#define THISCALL __attribute__((thiscall))
static BYTE *g_tramp; static int g_tramp_used;
static int g_fcheck; static unsigned g_fchecked, g_fwrong;      /* pedtest.txt bit 128: compare every answer with the engine's own */


/* Call gate.  A Boxedwine built with source/kernel/pedgate.cpp (see README) runs the three inner loops below as
 * real WebAssembly when the game executes "int 0x9a": EAX = 0x50454400 + function, EDX = arguments, answer in EAX.
 * Stock Boxedwine ignores that instruction (it is its Vulkan gate, unused on the web), so asking is harmless there.
 * Real Windows or Wine would fault on it, so it is only tried when a page is listening (g_host). */
static int g_gate;
static __inline unsigned f_gate(unsigned fn, const void *args) {
    unsigned r;
    __asm__ volatile("int $0x9a" : "=a"(r) : "a"(0x50454400u + fn), "d"(args) : "memory", "cc");
    return r;
}

static void *(THISCALL *orig_skel)(BYTE *t);
static unsigned char (THISCALL *orig_rect)(BYTE *t, unsigned x1, unsigned y1, unsigned x2, unsigned y2, int prec);   /* the four are floats */
static unsigned char (THISCALL *orig_pair)(BYTE *a, BYTE *b, int prec);

/* Does the game have any skeleton (Spine) sprite at all?  Checked again whenever the number of sprites changes. */
static int g_spine = 1, g_spine_n = -1;
static void f_spine_check(void) {
    int n = *(int *)0x14aaddc, i; BYTE **d = *(BYTE ***)0x14aade4;
    g_spine_n = n; g_spine = 0;
    for (i = 0; i < n; i++) if (d[i] && FI32(d[i], 0x74) == 2) g_spine = 1;
}
/* instance has no skeleton object and the engine would not make one now */
static __inline int f_plain(BYTE *t) {
    int s; BYTE *d;
    if (!g_spine) return 1;
    if (FI32(t, 0x88)) return 0;
    s = FI32(t, 0x8c);
    if (s >= 0 && s < *(int *)0x14aaddc && (d = (*(BYTE ***)0x14aade4)[s]) != 0 && FI32(d, 0x74) == 2) return 0;
    return 1;
}
static void *THISCALL fast_skel(BYTE *t) {          /* 7721e0: the instance's skeleton object, made on first use */
    void *k = *(void **)(t + 0x88);
    if (k || f_plain(t)) return k;
    return orig_skel(t);
}
static unsigned char THISCALL fast_rect(BYTE *t, float x1, float y1, float x2, float y2, int prec) {   /* 772e20: rectangle against instance */
    if (!FU8(t, 0x64) && f_plain(t)) {
        float lo = x2 > x1 ? x1 : x2, hi = x1 > x2 ? x1 : x2;
        if (!(lo < (float)(FI32(t, 0xf0) + 1)) || (float)FI32(t, 0xe8) > hi) return 0;
        lo = y2 > y1 ? y1 : y2; hi = y1 > y2 ? y1 : y2;
        if (!(lo < (float)(FI32(t, 0xf4) + 1)) || (float)FI32(t, 0xec) > hi) return 0;
        if (FU8(t, 0x68) == 1) return 0;
    }
    return ((unsigned char (THISCALL *)(BYTE *, float, float, float, float, int))orig_rect)(t, x1, y1, x2, y2, prec);
}
static unsigned char THISCALL fast_pair(BYTE *a, BYTE *b, int prec) {      /* 775570: instance against instance */
    if (a != b && !FU8(a, 0x68) && !FU8(b, 0x68) && !FU8(a, 0x64) && !FU8(b, 0x64) && f_plain(a) && f_plain(b)) {
        if (FI32(b, 0xe8) >= FI32(a, 0xf0) + 1 || FI32(b, 0xf0) + 1 <= FI32(a, 0xe8) ||
            FI32(b, 0xec) >= FI32(a, 0xf4) + 1 || FI32(b, 0xf4) + 1 <= FI32(a, 0xec)) return 0;
    }
    return orig_pair(a, b, prec);
}


/* 88f2f0: the search behind collision_rectangle().  The case that matters is "first instance of this object
 * (or its children) touching the rectangle", answered by walking the object's instance list.  Here the rectangle
 * is turned into whole numbers once, so each instance costs four integer compares; an instance that passes them
 * (or is unusual in any way) goes to the engine's own test. */
static BYTE *(*orig_search)(BYTE *self, unsigned x1, unsigned y1, unsigned x2, unsigned y2, int obj, int prec, int notme, void *list);
/* floor() of a float given as its bit pattern, in whole-number arithmetic (the emulator is slow at floating
 * point, and these routines pass coordinates as floats on the stack).  *ok is cleared if it does not fit. */
static __inline int f_floor(unsigned b, int *ok) {
    int e = (int)((b >> 23) & 0xff) - 150, neg = (int)b < 0; unsigned m = (b & 0x7fffff) | 0x800000, v, frac = 0;
    if (e >= 7) { *ok = 0; return 0; }                          /* 2^30 and beyond, infinities, NaN */
    if (e < -23) return neg && (b << 1) ? -1 : 0;               /* below 1 in size */
    if (e >= 0) v = m << e; else { v = m >> -e; frac = m & ((1u << -e) - 1); }
    return neg ? -(int)v - (frac != 0) : (int)v;
}
/* Walk an instance list to the first entry whose box (if up to date) touches the whole-number rectangle.
 * Kept apart and free of floating point so the compiler holds everything in registers. */
static __attribute__((noinline)) BYTE **f_scan(BYTE **node, int lx, int hx, int ly, int hy) {
    BYTE *t;
    for (; node && (t = node[2]) != 0; node = (BYTE **)node[0]) {
        if (FU8(t, 0x64)) return node;
        if (lx > FI32(t, 0xf0) || FI32(t, 0xe8) > hx || ly > FI32(t, 0xf4) || FI32(t, 0xec) > hy) continue;
        return node;
    }
    return 0;
}
static __inline BYTE *fast_search_(BYTE *self, unsigned x1, unsigned y1, unsigned x2, unsigned y2, int obj, int prec, int notme, void *list) {
    BYTE *o = 0, **node, *t; int lx, ly, hx, hy, v, ok = 1;
    if (list || obj == -3 || obj >= 100000 || obj < 0) return orig_search(self, x1, y1, x2, y2, obj, prec, notme, list);
    if (g_gate && !*(BYTE *)0x14aaee1) {                       /* the emulator does the walk (see pedgate.cpp, function 4) */
        static BYTE *known[2048]; unsigned a[11], r;
        if (*(int *)0x14aaddc != g_spine_n) f_spine_check();
        if (!g_spine) {
            if (obj < 2048 && known[obj]) o = known[obj];
            else { if (!(o = ((BYTE *(*)(int))0x774200)(obj))) return 0; if (obj < 2048) known[obj] = o; }
            a[0] = (unsigned)self; a[1] = x1; a[2] = y1; a[3] = x2; a[4] = y2; a[5] = obj; a[6] = prec; a[7] = notme; a[8] = 0;
            a[9] = (unsigned)o; a[10] = 0;
            for (;;) {
                r = f_gate(4, a);
                if (r == 0xffffffff) break;                        /* odd coordinates: the engine's own search */
                if (!r) return 0;
                node = (BYTE **)r; t = node[2];
                if (orig_rect(t, x1, y1, x2, y2, prec)) return t;
                if (!(a[10] = (unsigned)node[0])) return 0;
            }
            return orig_search(self, x1, y1, x2, y2, obj, prec, notme, list);
        }
    }
    lx = f_floor(x1, &ok); hx = f_floor(x2, &ok); if (lx > hx) { v = lx; lx = hx; hx = v; }
    ly = f_floor(y1, &ok); hy = f_floor(y2, &ok); if (ly > hy) { v = ly; ly = hy; hy = v; }
    if (!ok || ((int (*)(int, BYTE **))0x88e290)(obj, &o) != 2) return orig_search(self, x1, y1, x2, y2, obj, prec, notme, list);
    if (!o && !(o = ((BYTE *(*)(int))0x774200)(obj))) return 0;
    if (*(int *)0x14aaddc != g_spine_n) f_spine_check();
    node = *(BYTE ***)(o + 0xd0);
    if (!g_spine) {
        for (;;) {
            if (g_gate) { unsigned a[5]; a[0] = (unsigned)node; a[1] = lx; a[2] = hx; a[3] = ly; a[4] = hy; node = (BYTE **)f_gate(1, a); }
            else node = f_scan(node, lx, hx, ly, hy);       /* next instance worth a closer look */
            if (!node || !(t = node[2])) return 0;
            node = (BYTE **)node[0];
            if (*(unsigned short *)(t + 0x68) || (notme && t == self)) continue;     /* marked or deactivated */
            if (orig_rect(t, x1, y1, x2, y2, prec)) return t;
        }
    }
    while (node && (t = node[2]) != 0) {
        node = (BYTE **)node[0];
        if (*(unsigned short *)(t + 0x68) || (notme && t == self)) continue;
        if (!FU8(t, 0x64) && f_plain(t) &&
            (lx > FI32(t, 0xf0) || FI32(t, 0xe8) > hx || ly > FI32(t, 0xf4) || FI32(t, 0xec) > hy)) continue;
        if (orig_rect(t, x1, y1, x2, y2, prec)) return t;
    }
    return 0;
}

/* 8454d0: the once-a-frame pass that runs collision events.  The engine keeps a table of every (object, object)
 * pair that has a collision event (thousands of rows) and looks at each row every frame, though nearly all name
 * an object with no instances in the room.  Rows for the same first object sit together, so here the table is
 * cut into such runs once, and each frame the engine is shown a short table holding only the runs whose object
 * has instances.  An object that gets its first instance during the pass is given a second, short pass. */
static void (*orig_events)(void);
static BYTE *g_ev_tab, *g_ev_small, *g_ev_state; static int g_ev_count, g_ev_runs, g_ev_age, g_ev_cap, *g_ev_run;
#define EV_ROW 0x14
static void fast_events(void) {
    BYTE **ptab = (BYTE **)0x16ed20c, *tab = *ptab; int *pcount = (int *)0x16ed210, count = *pcount, r, n, pass;
    if (*(BYTE *)0x14aaee1 || !tab || count < 64) { orig_events(); return; }
    if (tab != g_ev_tab || count != g_ev_count || ++g_ev_age > 60) {
        int i;
        if (count > g_ev_cap) {
            g_ev_cap = count + 256;
            g_ev_small = VirtualAlloc(0, g_ev_cap * (EV_ROW + 4 + 1), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
            if (!g_ev_small) { g_ev_cap = 0; orig_events(); return; }
            g_ev_run = (int *)(g_ev_small + g_ev_cap * EV_ROW); g_ev_state = (BYTE *)(g_ev_run + g_ev_cap);
        }
        for (i = 0, r = 0; i < count; i++) if (!i || *(BYTE **)(tab + i * EV_ROW + 8) != *(BYTE **)(tab + (i - 1) * EV_ROW + 8)) g_ev_run[r++] = i;
        g_ev_run[r] = count; g_ev_runs = r; g_ev_tab = tab; g_ev_count = count; g_ev_age = 0;
    }
    for (pass = 0; pass < 4; pass++) {
        if (g_gate) { unsigned a[6]; a[0] = (unsigned)tab; a[1] = (unsigned)g_ev_run; a[2] = g_ev_runs; a[3] = (unsigned)g_ev_state; a[4] = (unsigned)g_ev_small; a[5] = pass; n = (int)f_gate(3, a); }
        else for (r = 0, n = 0; r < g_ev_runs; r++) {
            BYTE *row = tab + g_ev_run[r] * EV_ROW, *obj = *(BYTE **)(row + 8), **list = *(BYTE ***)(obj + 0xc4);
            int live = list && list[2], len;
            if (pass == 0) g_ev_state[r] = (BYTE)live;
            else if (g_ev_state[r] || !live) continue;
            else g_ev_state[r] = 1;
            if (!live) continue;
            len = (g_ev_run[r + 1] - g_ev_run[r]) * EV_ROW; memcpy(g_ev_small + n, row, len); n += len;
        }
        if (!n && pass) break;
        *ptab = g_ev_small; *pcount = n / EV_ROW;
        orig_events();
        *ptab = tab; *pcount = count;
    }
}

/* 85c9a0: does a sprite's pixel mask have a set pixel inside a rectangle?  For a sprite drawn unscaled and
 * unrotated the engine still does eight float conversions per pixel; here that case is a plain scan of the mask.
 * (The engine's rounding makes column -1 read column 0, and the same for rows; that is kept.) */
static unsigned char (THISCALL *orig_mask)(BYTE *spr, int sub, int *box, int x, int y, unsigned xs, unsigned ys, unsigned ang, int *rc);
static __inline unsigned char fast_mask_(BYTE *spr, int sub, int *box, int x, int y, unsigned xs, unsigned ys, unsigned ang, int *rc) {
    int n, w, h, c0, c1, r0, r1, r, c; BYTE *m;
    if (g_gate) {                                                /* the emulator answers the common case whole (pedgate.cpp, function 5) */
        unsigned a[9], v; a[0] = (unsigned)spr; a[1] = sub; a[2] = (unsigned)box; a[3] = x; a[4] = y; a[5] = xs; a[6] = ys; a[7] = ang; a[8] = (unsigned)rc;
        if ((v = f_gate(5, a)) < 2) return (unsigned char)v;
    }
    if (xs != 0x3f800000 || ys != 0x3f800000 || (ang & 0x7fffffff) || x < -1000000 || x > 1000000 || y < -1000000 || y > 1000000)
        return orig_mask(spr, sub, box, x, y, xs, ys, ang, rc);
    ((void (THISCALL *)(BYTE *, int))0x85bd10)(spr, sub);        /* the engine's "make sure the masks exist" */
    if (FU8(spr, 0x32) != 1) return 1;
    if (FI32(spr, 0x18) <= 0) return 0;
    n = FI32(spr, 0x3c); sub %= n; if (sub < 0) sub += n;
    w = FI32(spr, 0x1c); h = FI32(spr, 0x20);
    c0 = (box[0] > rc[0] ? box[0] : rc[0]) - x + FI32(spr, 0x24); c1 = (box[2] < rc[2] ? box[2] : rc[2]) - x + FI32(spr, 0x24);
    r0 = (box[1] > rc[1] ? box[1] : rc[1]) - y + FI32(spr, 0x28); r1 = (box[3] < rc[3] ? box[3] : rc[3]) - y + FI32(spr, 0x28);
    if (c1 < -1 || r1 < -1) return 0;
    if (c0 < 0) c0 = 0; if (c1 < 0) c1 = 0; if (c1 > w - 1) c1 = w - 1;
    if (r0 < 0) r0 = 0; if (r1 < 0) r1 = 0; if (r1 > h - 1) r1 = h - 1;
    m = *(BYTE **)(*(BYTE **)(spr + 0x40) + sub * 8 + 4);
    if (r0 > r1 || c0 > c1) return 0;
    if (g_gate && (r1 - r0 + 1) * (c1 - c0 + 1) > 24) { unsigned a[6]; a[0] = (unsigned)m; a[1] = w; a[2] = r0; a[3] = r1; a[4] = c0; a[5] = c1; return (unsigned char)f_gate(2, a); }
    for (r = r0; r <= r1; r++) { BYTE *row = m + r * w; for (c = c0; c <= c1; c++) if (row[c] == 1) return 1; }
    return 0;
}

static BYTE *fast_search(BYTE *self, unsigned x1, unsigned y1, unsigned x2, unsigned y2, int obj, int prec, int notme, void *list) {
    BYTE *r = fast_search_(self, x1, y1, x2, y2, obj, prec, notme, list);
    if (g_fcheck && !list) { g_fchecked++; if (r != orig_search(self, x1, y1, x2, y2, obj, prec, notme, list)) { if (g_fwrong++ < 20) logf("fast: search differs (object %d)\n", obj); } }
    return r;
}
static unsigned char THISCALL fast_mask(BYTE *spr, int sub, int *box, int x, int y, unsigned xs, unsigned ys, unsigned ang, int *rc) {
    unsigned char r = fast_mask_(spr, sub, box, x, y, xs, ys, ang, rc);
    if (g_fcheck) { g_fchecked++; if (!r != !orig_mask(spr, sub, box, x, y, xs, ys, ang, rc)) { if (g_fwrong++ < 20) logf("fast: mask differs (%d,%d)\n", x, y); } }
    return r;
}

/* Put "jmp repl" at addr if the first n bytes there are what we expect; returns a way to call the original */
static void *f_hook(DWORD addr, const BYTE *expect, int n, void *repl) {
    BYTE *p = (BYTE *)addr, *t; DWORD old; int i;
    if (IsBadReadPtr(p, n)) return 0;
    for (i = 0; i < n; i++) if (p[i] != expect[i]) return 0;
    if (!g_tramp) g_tramp = VirtualAlloc(0, 4096, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!g_tramp || !VirtualProtect(p, n, PAGE_EXECUTE_READWRITE, &old)) return 0;
    t = g_tramp + g_tramp_used; g_tramp_used += n + 5;
    memcpy(t, p, n); t[n] = 0xe9; *(DWORD *)(t + n + 1) = (DWORD)(p + n) - (DWORD)(t + n + 5);
    p[0] = 0xe9; *(DWORD *)(p + 1) = (DWORD)repl - (DWORD)(p + 5);
    VirtualProtect(p, n, old, &old);
    return t;
}
static void fast_install(void) {
    static const BYTE skel[] = { 0x6a, 0xff, 0x68, 0xeb, 0x58, 0x9d, 0x00 };
    static const BYTE rect[] = { 0x83, 0xec, 0x18, 0x53, 0x55, 0x56, 0x57, 0x8b, 0xf1 };
    static const BYTE pair[] = { 0x6a, 0xff, 0x68, 0x48, 0x59, 0x9d, 0x00 };
    int n = 0;
    if ((orig_skel = f_hook(0x7721e0, skel, sizeof skel, fast_skel)) != 0) n++;
    if ((orig_rect = f_hook(0x772e20, rect, sizeof rect, fast_rect)) != 0) n++;
    if ((orig_pair = f_hook(0x775570, pair, sizeof pair, fast_pair)) != 0) n++;
    {   static const BYTE search[] = { 0x55, 0x8b, 0xec, 0x83, 0xe4, 0xf8 };
        if (orig_rect && (orig_search = f_hook(0x88f2f0, search, sizeof search, fast_search)) != 0) n++; }
    {   static const BYTE events[] = { 0x55, 0x8b, 0xec, 0x83, 0xe4, 0xf8 };
        if ((orig_events = f_hook(0x8454d0, events, sizeof events, fast_events)) != 0) n++; }
    {   static const BYTE mask[] = { 0x83, 0xec, 0x20, 0x56, 0x57 };
        if ((orig_mask = f_hook(0x85c9a0, mask, sizeof mask, fast_mask)) != 0) n++; }
    if (g_host) g_gate = f_gate(0, 0) == 0x47444550;
    logf("d3d9shim: %d of 6 engine shortcuts installed%s\n", n, g_gate ? ", emulator call gate found" : "");
}
