/*
 * Runtime mod for Mario Editor 1.4 (GameMaker Studio 1.4 YYC build).
 * Linked at a fixed address inside the exe's .mepatch section and reached through small asm
 * thunks (see build.py). Freestanding: no libc.
 *
 *  - Small Mario: at health <= 1 Mario's sprite is drawn squashed to 50% height (feet fixed)
 *    and he uses the small collision box (not while riding Yoshi / a shoe).
 *  - Two players (press 2, or Start on pad 2): P1 red (arrows, Shift/X, Ctrl/Z),
 *    P2 green (WASD, G, F). Health and power-up are shared.
 *  - Player context: every object event runs as "Player 1", "Player 2" or neutral. In a
 *    player's context the *other* Mario is hidden from the game's lookups, so code written
 *    for one Mario ("obj_mario.x", "with (obj_mario)") talks to the right player, and that
 *    player's own copy of the Yoshi globals is in place. Things a player creates (his Yoshi,
 *    shoe, fireballs...) belong to him and run in his context.
 *  - Camera: centred between both players, only scrolls while both stay on screen.
 *  - Gamepads: first pad -> P1, second -> P2 (WinMM joystick API, XInput fallback).
 */
typedef unsigned char u8;
typedef struct RValue { double val; int flags; int kind; } RValue;
typedef void (*event_fn)(void *self, void *other);

#define ARR_NONE ((int)0x80000000)
#define VARID(cell) (*(volatile int *)(cell))
#define INST_ID(p) (*(int *)((char *)(p) + 0x78))
#define INST_MARKED(p) (*((volatile u8 *)(p) + 0x68))
#define INST_DEACT(p)  (*((volatile u8 *)(p) + 0x69))

/* builtin variable id cells (filled by the runner at start-up) */
#define CELL_X       0xae36bc
#define CELL_Y       0xae36a4
#define CELL_VIEW_X  0xae361c
#define CELL_VIEW_W  0xae362c
#define CELL_ROOM_W  0xae3734
#define CELL_VISIBLE 0xae3704
#define CELL_BBOX_LEFT   0xae3624
#define CELL_BBOX_RIGHT  0xae3614
#define CELL_BBOX_TOP    0xae3644
#define CELL_BBOX_BOTTOM 0xae3634

/* runner / game entry points */
static char (*const r_exists)(void *, void *, int)            = (void *)0x7a8a80;
static char (*const r_get_obj)(int, int, int, RValue *)        = (void *)0x791f70;
static char (*const r_set_obj)(int, int, int, RValue *)        = (void *)0x7921f0;
static char (*const r_get_self)(void *, int, int, RValue *)    = (void *)0x791a70;
static char (*const r_set_self)(void *, int, int, RValue *)    = (void *)0x791ad0;
static void (*const r_shader_set)(int)                         = (void *)0x7c6e40;
static void (*const r_shader_reset)(void)                      = (void *)0x7c6f90;
static void (*const r_draw_ext)(void *, int, int, float, float, float, float, float, int, float) = (void *)0x7afd50;
static void (*const r_draw_spr)(void *, int, int, float, float) = (void *)0x7afc60;
static int  (*const create_orig)(float, float, int)            = (void *)CREATE_TRAMP;  /* -D from build */

#define G_HEALTH   ((volatile double *)0x14aa340)
#define G_GLOBAL   (*(char *volatile *)0x149b000)
#define CUR_SHADER (*(volatile int *)0x14a22d8)
#define KEY_DOWN     ((volatile u8 *)0x14b6e28)
#define KEY_PRESSED  ((volatile u8 *)0x14b8718)
#define KEY_RELEASED ((volatile u8 *)0x14b79c0)
#define KEY_1   0x31
#define KEY_2   0x32
#define KEY_ALT 18

#define OBJ_MARIO      0
#define OBJ_WARPMARIO  1
#define OBJ_LEVELMANAGER 7
#define OBJ_AUTOSCROLL 11
#define OBJ_DOORMARIO  336
#define NUM_MARIO_SPRITES 385 /* sprites 0..384 are Mario's (all forms, dead, pull) */
#define SHADER_P2      0      /* sha_hq2x slot, replaced by the red->green swap */
#define EDGE           8.0    /* how close to the screen edge a player may go */
#define GVAR_YCOLOR    0x25   /* per-player globals: Yoshi colour, riding Yoshi/shoe */
#define GVAR_YOSHI     0x26
#define GVAR_POWERUP   0x1e

int g_ctx;                   /* 0 neutral, 1 Player 1, 2 Player 2 */
int g_p1 = -1, g_p2 = -1;    /* instance ids */
int g_ghost = -1;            /* warp/door stand-in created for Player 2 (drawn green) */
int g_spawning;
int g_twoplayer;             /* set once Player 2 has joined */
static char *g_p1_ptr, *g_p2_ptr;

/* (sprite height - y origin) for sprites 0..399: distance from y to the feet */
extern const u8 g_sprh[400];

void *memset(void *d, int c, unsigned n) { u8 *p = d; while (n--) *p++ = (u8)c; return d; }
void *memcpy(void *d, const void *s, unsigned n) { u8 *p = d; const u8 *q = s; while (n--) *p++ = *q++; return d; }

#ifdef MOD_DEBUG
/* debug log through the runner's show_debug_message (goes to stdout) */
static void (*const r_debug_msg)(RValue *) = (void *)0x7c3100;
static char *put_s(char *p, const char *s) { while (*s) *p++ = *s++; return p; }
static char *put_i(char *p, int v) {
    char t[12]; int n = 0; unsigned u = v < 0 ? -(unsigned)v : (unsigned)v;
    if (v < 0) *p++ = '-';
    do { t[n++] = (char)('0' + u % 10); u /= 10; } while (u);
    while (n) *p++ = t[--n];
    return p;
}
static void dbg_line(const char *buf) {
    struct { const char *s; int refs; int size; } ref = { buf, 1000, 0 };
    RValue r; r.val = 0; r.flags = 0; r.kind = 1;
    *(void **)&r.val = &ref;
    r_debug_msg(&r);
}
#define DBG(...) do { char b_[200]; char *p_ = b_; __VA_ARGS__; *p_ = 0; dbg_line(b_); } while (0)
#define S_(s) (p_ = put_s(p_, s))
#define I_(v) (p_ = put_i(p_, (int)(v)))
#else
#define DBG(...) do { } while (0)
#endif

static double dmin(double a, double b) { return a < b ? a : b; }
static double dmax(double a, double b) { return a > b ? a : b; }
static double dround(double v) { int i = (int)(v < 0 ? v - 0.5 : v + 0.5); return (double)i; }

static int alive(int id) { return id >= 100000 && r_exists(0, 0, id); }

static double get_inst(int id, int cell) {
    RValue r = {0, 0, 0};
    r_get_obj(id, VARID(cell), ARR_NONE, &r);
    return (r.kind & 0xffffff) == 0 ? r.val : 0.0;
}
static void set_inst(int id, int cell, double v) {
    RValue r = {v, 0, 0};
    r_set_obj(id, VARID(cell), ARR_NONE, &r);
}
static double get_glob(void *self, int cell) {
    RValue r = {0, 0, 0};
    r_get_self(self, VARID(cell), ARR_NONE, &r);
    return (r.kind & 0xffffff) == 0 ? r.val : 0.0;
}
static void set_glob(void *self, int cell, double v) {
    RValue r = {v, 0, 0};
    r_set_self(self, VARID(cell), ARR_NONE, &r);
}
/* A YYC instance keeps its variables in an array at +4 when it can, otherwise behind the
   virtual getter (vtable slot 1, thiscall) that the game's own code falls back to. */
typedef RValue *(__attribute__((thiscall)) *var_ref_fn)(void *inst, int slot);
static RValue *var_ref(void *inst, int slot) {
    RValue *v;
    if (!inst) return 0;
    v = *(RValue **)((char *)inst + 4);
    if (v) return v + slot;
    return (*(var_ref_fn **)inst)[1](inst, slot);
}
static RValue *global_var(int slot) { return var_ref(G_GLOBAL, slot); }

/* ------------------------------------------------------------------ ownership
 * Instances created while a player's context is active belong to that player.
 * Rides and other stand-ins for a player (Yoshi, shoe, karate / wall-run / pull / spin /
 * rock-roll, Yoshi fireballs) get a permanent entry that is only dropped once the instance is
 * gone; everything else (effects, coins, score pop-ups...) goes into a recycled ring. */
#define PIN_MAX   64                       /* entries 0..PIN_MAX-1: pinned */
#define OWNED_MAX (PIN_MAX + 512)          /* the rest: ring */
#define OBJ_YOSHI 372
#define OBJ_KURIBOSHOE 377
static int g_owned_id[OWNED_MAX];
static u8 g_owned_by[OWNED_MAX];
static short g_owned_obj[OWNED_MAX];
static char *g_owned_ptr[OWNED_MAX];      /* learnt from the instance's first event */
static u8 g_owned_saved[OWNED_MAX];       /* its deactivated flag while hidden */
static int g_owned_next = PIN_MAX;
static unsigned g_bloom[128];             /* 4096-bit filter over owned ids: fast "not owned" */
static unsigned g_own_count;
#define BLOOM_SET(id) (g_bloom[((id) & 4095) >> 5] |= 1u << ((id) & 31))
#define BLOOM_HAS(id) (g_bloom[((id) & 4095) >> 5] & (1u << ((id) & 31)))
static void bloom_rebuild(void) {
    int i;
    memset(g_bloom, 0, sizeof g_bloom);
    for (i = 0; i < OWNED_MAX; i++) if (g_owned_id[i] >= 100000) BLOOM_SET(g_owned_id[i]);
}
static int is_stand_in(int obj) {
    switch (obj) {
    case 337: case 338: case 340: case 342: case 343:      /* puller wallrunner spinner rockroller karate */
    case OBJ_YOSHI: case 373: case 376: case OBJ_KURIBOSHOE: /* yoshi, runaway yoshi, yoshi fire, shoe */
        return 1;
    }
    return 0;
}
static int alive(int id);
static void own(int id, int who, int obj) {
    int i = -1, k;
    if (is_stand_in(obj)) {
        for (k = 0; k < PIN_MAX && i < 0; k++) if (g_owned_id[k] < 100000) i = k;
        for (k = 0; k < PIN_MAX && i < 0; k++) if (!alive(g_owned_id[k])) i = k;
    }
    if (i < 0) {
        i = g_owned_next;
        g_owned_next = g_owned_next + 1 >= OWNED_MAX ? PIN_MAX : g_owned_next + 1;
    }
    g_owned_id[i] = id;
    g_owned_by[i] = (u8)who;
    g_owned_obj[i] = (short)obj;
    g_owned_ptr[i] = 0;
    if (++g_own_count % 64 == 0) bloom_rebuild(); else BLOOM_SET(id);
}
/* drop pinned entries whose instance is gone (once per frame) */
static void sweep_pinned(void) {
    int k;
    for (k = 0; k < PIN_MAX; k++)
        if (g_owned_id[k] >= 100000 && !alive(g_owned_id[k])) { g_owned_id[k] = -1; g_owned_ptr[k] = 0; }
}
/* does the player own a live ride (rides_only) or any live stand-in? */
static int has_stand_in(int who, int rides_only) {
    int k;
    for (k = 0; k < PIN_MAX; k++)
        if (g_owned_id[k] >= 100000 && g_owned_by[k] == who &&
            (!rides_only || g_owned_obj[k] == OBJ_YOSHI || g_owned_obj[k] == OBJ_KURIBOSHOE) &&
            alive(g_owned_id[k])) return 1;
    return 0;
}
#define has_ride(who) has_stand_in(who, 1)
static int player_of(void *inst) {
    int id;
    if (!inst) return 0;
    id = INST_ID(inst);
    if (id == g_p1 && id >= 0) { g_p1_ptr = inst; return 1; }
    if (id == g_p2 && id >= 0) { g_p2_ptr = inst; return 2; }
    return 0;
}
static int owner_of(void *inst) {
    int i, id;
    if (!inst) return 0;
    id = INST_ID(inst);
    if (id < 100000 || !BLOOM_HAS(id)) return 0;
    for (i = 0; i < OWNED_MAX; i++)
        if (g_owned_id[i] == id) { g_owned_ptr[i] = inst; return g_owned_by[i]; }
    return 0;
}

/* ------------------------------------------------------------------ player context */
static RValue g_p2_globals[2];           /* Player 2's copies of ycolor / yoshi */
static const int g_pslots[2] = {GVAR_YCOLOR, GVAR_YOSHI};
static u8 g_hidden_flag;                  /* saved deactivated flag of the hidden Mario */

static void swap_globals(void) {
    int i;
    for (i = 0; i < 2; i++) {
        RValue *v = global_var(g_pslots[i]), t;
        if (!v) return;
        t = *v; *v = g_p2_globals[i]; g_p2_globals[i] = t;
    }
}
static void hide(char *p, int id) {
    if (p && id >= 0 && INST_ID(p) == id) { g_hidden_flag = INST_DEACT(p); INST_DEACT(p) = 1; }
}
static void unhide(char *p, int id) {
    if (p && id >= 0 && INST_ID(p) == id) INST_DEACT(p) = g_hidden_flag;
}
/* hide / show everything the given player owns (his Yoshi, shoe, fireballs...) */
static void hide_owned(int who, int on) {
    int i;
    for (i = 0; i < OWNED_MAX; i++) {
        char *p = g_owned_ptr[i];
        if (g_owned_by[i] != who || !p || INST_ID(p) != g_owned_id[i]) continue;
        if (on) { g_owned_saved[i] = INST_DEACT(p); INST_DEACT(p) = 1; }
        else INST_DEACT(p) = g_owned_saved[i];
    }
}
static void set_ctx(int to) {
    int from = g_ctx;
    if (from == to) return;
    if (from == 1) { unhide(g_p2_ptr, g_p2); hide_owned(2, 0); }
    if (from == 2) { unhide(g_p1_ptr, g_p1); hide_owned(1, 0); swap_globals(); }
    if (to == 1) { hide(g_p2_ptr, g_p2); hide_owned(2, 1); }
    if (to == 2) { hide(g_p1_ptr, g_p1); hide_owned(1, 1); swap_globals(); }
    g_ctx = to;
}
static int g_p1_live, g_p2_live;          /* refreshed every frame / on spawn and leave */
static int ctx_for(void *self, void *other) {
    int w;
    if (!g_twoplayer) return 0;
    if (!(w = player_of(self)) && !(w = player_of(other)) && !(w = owner_of(self)))
        w = owner_of(other);
    if ((w == 1 && !g_p1_live) || (w == 2 && !g_p2_live)) w = 0;   /* owner is gone: neutral */
    return w;
}
static void run_in_ctx(int who, event_fn orig, void *self, void *other) {
    int prev = g_ctx;
    if (!who || who == prev) { orig(self, other); return; }
    set_ctx(who);
    orig(self, other);
    set_ctx(prev);
}
/* every object event goes through here */
static void forget_if_destroyed(void *self) {
    if (self && INST_MARKED(self)) {          /* destroyed: forget its pointer */
        int i;
        if ((char *)self == g_p1_ptr) { g_p1_ptr = 0; DBG(S_("2p: p1 destroyed ctx="), I_(g_ctx)); }
        if ((char *)self == g_p2_ptr) { g_p2_ptr = 0; DBG(S_("2p: p2 destroyed ctx="), I_(g_ctx)); }
        for (i = 0; i < OWNED_MAX; i++) if (g_owned_ptr[i] == (char *)self) g_owned_ptr[i] = 0;
    }
}
void c_event(event_fn orig, void *self, void *other) {
    run_in_ctx(ctx_for(self, other), orig, self, other);
    forget_if_destroyed(self);
}

/* Events that act on "the" Mario through obj_mario.<var>, which in a neutral event means every
   Mario for a write and red Mario (the first one) for a read:
   - platforms, flying blocks, ropes, Birdo's head... carry the rider by writing obj_mario.x / y
     (the partner got glued to whoever rode the platform);
   - ? blocks, bricks, note blocks... count a hit only if obj_mario.state / vspeed say "jumping"
     (green Mario's head-bonks only worked while red Mario was mid-jump);
   - wind pipes / conveyors push through obj_mario.hspeed / vspeed / x.
   build.py routes them here. Near events run as each player touching the instance (both: once
   each); touching nobody they run neutral as before. Push events run once per player. */
#define TOUCH 16.0
#define NEAR  256.0                           /* cheap pre-check on last frame's positions */
static double g_ppos[3][2];                   /* players' x / y, refreshed every frame */
static double dabs(double v) { return v < 0 ? -v : v; }
static int touching(void *self, int who, double sx, double sy) {
    int id = who == 1 ? g_p1 : g_p2;
    if (dabs(g_ppos[who][0] - sx) > NEAR || dabs(g_ppos[who][1] - sy) > NEAR) return 0;
    return get_inst(id, CELL_BBOX_RIGHT) >= get_glob(self, CELL_BBOX_LEFT) - TOUCH &&
           get_inst(id, CELL_BBOX_LEFT) <= get_glob(self, CELL_BBOX_RIGHT) + TOUCH &&
           get_inst(id, CELL_BBOX_BOTTOM) >= get_glob(self, CELL_BBOX_TOP) - TOUCH &&
           get_inst(id, CELL_BBOX_TOP) <= get_glob(self, CELL_BBOX_BOTTOM) + TOUCH;
}
static int both_players_in(void *self, void *other) {
    return g_twoplayer && !g_ctx && g_p1_live && g_p2_live && !ctx_for(self, other);
}
void c_near_event(event_fn orig, void *self, void *other) {
    int t1, t2;
    double sx, sy;
    if (!both_players_in(self, other)) { c_event(orig, self, other); return; }
    sx = get_glob(self, CELL_X); sy = get_glob(self, CELL_Y);
    t1 = touching(self, 1, sx, sy);
    t2 = touching(self, 2, sx, sy);
    if (!t1 && !t2) orig(self, other);
    if (t1) run_in_ctx(1, orig, self, other);
    if (t2 && !INST_MARKED(self)) run_in_ctx(2, orig, self, other);
    forget_if_destroyed(self);
}
void c_push_event(event_fn orig, void *self, void *other) {
    if (!both_players_in(self, other)) { c_event(orig, self, other); return; }
    run_in_ctx(1, orig, self, other);
    if (!INST_MARKED(self)) run_in_ctx(2, orig, self, other);
    forget_if_destroyed(self);
}

/* Small heroes (one health left) can't break bricks: they only knock them.  A knocked block jumps up and its
   alarm 0 brings it back down; a brick is such a block whose alarm 0 shatters it instead.  So a brick that a
   small hero knocked gets the plain block's alarm 0.  Shells, bombs and the like still break it.
   Which hero knocked it is asked per player (small_hero), though health and so size are shared today. */
#define CELL_ALARM 0xae36b4
#define KNOCKS 16
#define BLOCK_ALARM0 0x629220                /* gml_Object_obj_blockparent_Alarm_0; build.py checks it */
static int g_knocked[KNOCKS], g_knock_next;
static int small_hero(int who) { (void)who; return *G_HEALTH <= 1.0; }
static double alarm0(void *self) {
    RValue r = {0, 0, 5};
    r_get_self(self, VARID(CELL_ALARM), 0, &r);
    return (r.kind & 0xffffff) == 0 ? r.val : -1.0;
}
void c_brick_event(event_fn orig, void *self, void *other) {
    double before = alarm0(self);
    RValue four = {4.0, 0, 0};
    int who, id = INST_ID(self);
    c_near_event(orig, self, other);
    if (INST_MARKED(self) || before > 0.0 || alarm0(self) <= 0.0) return;
    who = both_players_in(self, other) && !touching(self, 1, get_glob(self, CELL_X), get_glob(self, CELL_Y)) ? 2 : 1;
    if (!small_hero(who)) return;
    r_set_self(self, VARID(CELL_ALARM), 0, &four);
    g_knocked[g_knock_next++ % KNOCKS] = id;
}
void c_brick_break(event_fn orig, void *self, void *other) {
    int i, id = INST_ID(self);
    for (i = 0; i < KNOCKS; i++) if (g_knocked[i] == id) { g_knocked[i] = 0; c_event((event_fn)BLOCK_ALARM0, self, other); return; }
    c_event(orig, self, other);
}

/* Shared health means shared invincibility: after either player is hurt, the partner can't
   lose health for a moment (otherwise one goomba touching both costs 2 HP). */
#define SHARED_INVULN_FRAMES 100
unsigned g_frame;
static unsigned g_hurt_frame;
static int g_hurt_id = -1;
void c_hurt(event_fn orig, void *self, void *other) {
    int me = self ? INST_ID(self) : -1;
    if (g_twoplayer && *G_HEALTH <= 0.0) return;      /* partner already died: one death per restart */
    if (g_twoplayer && g_hurt_id >= 0 && me != g_hurt_id && g_frame - g_hurt_frame < SHARED_INVULN_FRAMES) {
        DBG(S_("2p: partner hit ignored (shared invincibility)"));
        return;
    }
    g_hurt_frame = g_frame;
    g_hurt_id = me;
    c_event(orig, self, other);
}

/* ------------------------------------------------------------------ input */
static int p2_key(int k) {
    switch (k) {
    case 37: return 'A';   /* left  */
    case 38: return 'W';   /* up    */
    case 39: return 'D';   /* right */
    case 40: return 'S';   /* down  */
    case 16: return 'G';   /* jump  */
    case 17: return 'F';   /* run   */
    }
    return -1;
}
static u8 key_read(volatile u8 *arr, int k) {
    if (g_ctx == 2) {
        k = p2_key(k);
        if (k < 0) return 0;
    }
    return (unsigned)k <= 255 ? arr[k] : 0;
}
u8 c_key_down(int k)     { return key_read(KEY_DOWN, k); }
u8 c_key_pressed(int k)  { return key_read(KEY_PRESSED, k); }
u8 c_key_released(int k) { return key_read(KEY_RELEASED, k); }

/* ------------------------------------------------------------------ spawning */
static double dist2(int id, float x, float y) {
    double dx = get_inst(id, CELL_X) - x, dy = get_inst(id, CELL_Y) - y;
    return dx * dx + dy * dy;
}
static void reset_p2_globals(void) {
    int i;
    for (i = 0; i < 2; i++) { g_p2_globals[i].val = 0; g_p2_globals[i].flags = 0; g_p2_globals[i].kind = 0; }
}
static int spawn_p2(float x, float y) {
    int id, prev = g_ctx;
    set_ctx(0);
    reset_p2_globals();
    g_spawning = 1;
    id = create_orig(x, y, OBJ_MARIO);
    g_spawning = 0;
    g_p2_ptr = 0;
    g_p2_live = 1;
    set_ctx(prev);
    return id;
}
static int riding(void);
int c_create(float x, float y, int obj) {
    int id = create_orig(x, y, obj);
    if (g_spawning) return id;
    if (obj == OBJ_MARIO) {
        int a1 = g_p1 != id && alive(g_p1);
        int a2 = g_p2 != id && alive(g_p2);
        if (!a1 && !a2) {                 /* fresh start: this is P1 (+ P2 if joined) */
            g_p1 = id; g_p1_ptr = 0; g_p1_live = 1;
            g_p2 = -1; g_p2_ptr = 0;
            if (g_twoplayer) g_p2 = spawn_p2(x, y);
            DBG(S_("2p: mario created p1="), I_(g_p1), S_(" p2="), I_(g_p2));
        } else if (!a1) {                 /* P1 arrived somewhere: pull P2 along */
            g_p1 = id; g_p1_ptr = 0; g_p1_live = 1;
            set_inst(g_p2, CELL_X, x); set_inst(g_p2, CELL_Y, y);
        } else if (!a2) {                 /* P2 arrived somewhere: pull P1 along */
            g_p2 = id; g_p2_ptr = 0; g_p2_live = 1;
            set_inst(g_p1, CELL_X, x); set_inst(g_p1, CELL_Y, y);
        }
        return id;
    }
    if (g_ctx && id >= 100000) own(id, g_ctx, obj);
    else if (g_twoplayer && id >= 100000 && (obj == OBJ_YOSHI || obj == OBJ_KURIBOSHOE)) {
        /* A ride made outside any player's events: the game re-creates the rider's Yoshi / shoe
           after a pipe or door. Unowned, its "hide the rider" code (obj_mario.visible = 0) would
           hide both Marios, so give it to the player who is riding without a ride of his own. */
        int r1 = riding(), r2 = (g_p2_globals[1].kind & 0xffffff) == 0 && g_p2_globals[1].val != 0.0;
        int who = r1 && !has_ride(1) ? 1 : r2 && !has_ride(2) ? 2 : r1 ? 1 : r2 ? 2 : 0;
        if (who) own(id, who, obj);
    }
    if (is_stand_in(obj) || obj == OBJ_WARPMARIO || obj == OBJ_DOORMARIO || obj == 374)
        DBG(S_("2p: create obj="), I_(obj), S_(" id="), I_(id), S_(" ctx="), I_(g_ctx));
    if (obj == OBJ_WARPMARIO || obj == OBJ_DOORMARIO) {
        if (alive(g_p2) && (!alive(g_p1) || dist2(g_p2, x, y) < dist2(g_p1, x, y)))
            g_ghost = id;
    }
    return id;
}

/* ------------------------------------------------------------------ size / drawing */
static int is_small(void) {
    RValue *v;
    if (*G_HEALTH < 1.5) return 1;
    v = global_var(GVAR_POWERUP);          /* engine leftover: powerup 0 = small */
    return v && (v->kind & 0xffffff) == 0 && v->val == 0.0;
}
static int riding(void) {                  /* this player is on Yoshi / in a shoe */
    RValue *v = global_var(GVAR_YOSHI);
    return v && (v->kind & 0xffffff) == 0 && v->val != 0.0;
}
/* collision mask choice in Mario's End Step / slider / goal: small box only when small and
   not riding (Yoshi + rider is tall at any health) */
int c_mask_small(void) { return is_small() && !riding(); }

static int is_p2_drawing(void *inst) {
    int id;
    if (!inst || !g_twoplayer) return 0;
    id = INST_ID(inst);
    return id == g_p2 || id == g_ghost || owner_of(inst) == 2;
}
void c_draw_ext(void *inst, int spr, int sub, float x, float y, float xs, float ys,
                float rot, int col, float alpha) {
    int green = 0;
    if ((unsigned)spr < NUM_MARIO_SPRITES) {   /* only Mario sprites (not Yoshi, shoe, items) */
        if (is_small()) {
            ys *= 0.5f;
            y += (float)g_sprh[spr] * ys;
        }
        green = is_p2_drawing(inst) && CUR_SHADER == 0;
    }
    if (green) r_shader_set(SHADER_P2);
    r_draw_ext(inst, spr, sub, x, y, xs, ys, rot, col, alpha);
    if (green) r_shader_reset();
}
void c_draw_spr(void *inst, int spr, int sub, float x, float y) {
    if ((unsigned)spr >= NUM_MARIO_SPRITES || (!is_small() && !is_p2_drawing(inst))) {
        r_draw_spr(inst, spr, sub, x, y);
        return;
    }
    c_draw_ext(inst, spr, sub, x, y, 1.0f, 1.0f, 0.0f, 0xffffff, 1.0f);
}

/* ------------------------------------------------------------------ gamepads
 * Pads are read through the WinMM joystick API, which under Wine sees every pad (XInput or
 * DirectInput mode). Pad 1 is turned into Player 1's keys, pad 2 into Player 2's, injected
 * with keybd_event like the game's own pad code does; keyboard play keeps working.
 * If WinMM sees no pads we fall back to the game's own XInput code for Player 1 plus XInput
 * polling for Player 2. */
typedef void (*builtin_fn)(RValue *res, void *self, void *other, int argc, RValue *args);
static const builtin_fn f_pad_connected = (builtin_fn)0x8c42e0;
static const builtin_fn f_pad_button    = (builtin_fn)0x8c4580;
static const builtin_fn f_pad_axis      = (builtin_fn)0x8c4820;
typedef void (__attribute__((stdcall)) *keybd_event_fn)(u8, u8, unsigned, unsigned);
typedef struct {
    unsigned dwSize, dwFlags, dwXpos, dwYpos, dwZpos, dwRpos, dwUpos, dwVpos,
             dwButtons, dwButtonNumber, dwPOV, dwReserved1, dwReserved2;
} JOYINFOEX;
typedef unsigned (__attribute__((stdcall)) *joy_pos_fn)(unsigned, JOYINFOEX *);
typedef unsigned (__attribute__((stdcall)) *joy_caps_fn)(unsigned, void *, unsigned);
#define KEYBD_EVENT    (*(keybd_event_fn volatile *)0x9dd280)   /* USER32!keybd_event (IAT) */
#define JOY_GET_POS_EX (*(joy_pos_fn volatile *)0x9dd3c0)       /* WINMM!joyGetPosEx */
#define JOY_GET_CAPS   (*(joy_caps_fn volatile *)0x9dd3bc)      /* WINMM!joyGetDevCapsA */
#define P1_PAD_DEVICE  ((volatile double *)0x14994c0)            /* device arg of the game's pad code */
#define VAR_GAMEPAD    0x58                                      /* obj_persistent.gamepad (Alt+G) */
enum { GP_FACE1 = 32769, GP_FACE2, GP_FACE3, GP_START = 32778, GP_PADU = 32781, GP_PADD, GP_PADL, GP_PADR,
       GP_AXISLH, GP_AXISLV };
enum { B_LEFT, B_RIGHT, B_UP, B_DOWN, B_JUMP, B_RUN, B_START, NB };

int g_join_request;
static int g_joy[2] = {-1, -1};           /* WinMM joystick ids for pad 1 / pad 2 */
static unsigned g_joy_rng[2][4];          /* xmin xmax ymin ymax */
static unsigned g_scan_tick;
static int g_xpad1 = -1, g_xpad2 = -1;    /* XInput fallback devices */
static u8 g_held[2][NB];                  /* keys we are holding down per player */
static u8 g_start_eaten;
static const u8 g_keys[2][NB] = {
    {37, 39, 38, 40, 'X', 'Z', 13},       /* Player 1: arrows, X (jump), Z (run), Enter */
    {'A', 'D', 'W', 'S', 'G', 'F', 13},   /* Player 2: WASD, G, F, Enter */
};

static void hold(int p, int b, int down) {
    if (g_held[p][b] == (u8)down) return;
    g_held[p][b] = (u8)down;
    KEYBD_EVENT(g_keys[p][b], 0, down ? 0 : 2 /* KEYEVENTF_KEYUP */, 0);
}
static void release_all(int p) {
    int b;
    for (b = 0; b < NB; b++) {
        if (p == 1 && b == B_START && g_start_eaten) { g_held[1][B_START] = 0; g_start_eaten = 0; continue; }
        hold(p, b, 0);
    }
}
/* player p's buttons: Start on pad 2 joins Player 2 when he isn't in yet */
static void apply_pad(int p, const u8 *now) {
    int b;
    for (b = 0; b < B_START; b++) hold(p, b, now[b]);
    if (p == 1) {
        if (now[B_START] && !g_held[1][B_START]) {
            if (!alive(g_p2)) { g_join_request = 1; g_start_eaten = 1; g_held[1][B_START] = 1; }
            else hold(1, B_START, 1);
        } else if (!now[B_START] && g_held[1][B_START]) {
            if (g_start_eaten) { g_held[1][B_START] = 0; g_start_eaten = 0; }
            else hold(1, B_START, 0);
        }
    } else {
        hold(p, B_START, now[B_START]);
    }
}

static int joy_read(int slot, u8 *now) {
    JOYINFOEX ji;
    unsigned pov, *r = g_joy_rng[slot];
    unsigned xlo, xhi, ylo, yhi;
    memset(&ji, 0, sizeof ji);
    ji.dwSize = sizeof ji;
    ji.dwFlags = 0xff;                    /* JOY_RETURNALL */
    if (JOY_GET_POS_EX((unsigned)g_joy[slot], &ji) != 0) return 0;
    xlo = r[0] + (r[1] - r[0]) / 4; xhi = r[1] - (r[1] - r[0]) / 4;
    ylo = r[2] + (r[3] - r[2]) / 4; yhi = r[3] - (r[3] - r[2]) / 4;
    pov = ji.dwPOV;
    memset(now, 0, NB);
    if (pov <= 36000) {                   /* D-pad as POV hat (hundredths of degrees) */
        now[B_UP]    = pov >= 31500 || pov <= 4500;
        now[B_RIGHT] = pov >= 4500 && pov <= 13500;
        now[B_DOWN]  = pov >= 13500 && pov <= 22500;
        now[B_LEFT]  = pov >= 22500 && pov <= 31500;
    }
    if (ji.dwXpos < xlo) now[B_LEFT] = 1;
    if (ji.dwXpos > xhi) now[B_RIGHT] = 1;
    if (ji.dwYpos < ylo) now[B_UP] = 1;
    if (ji.dwYpos > yhi) now[B_DOWN] = 1;
    /* buttons 1/2 = jump (A/B in X mode, X/A in D mode), 3/4 = run, 8 or 10 = Start */
    now[B_JUMP]  = (ji.dwButtons & 0x3) != 0;
    now[B_RUN]   = (ji.dwButtons & 0xc) != 0;
    now[B_START] = (ji.dwButtons & 0x280) != 0;
    return 1;
}
static void joy_scan(void) {
    unsigned id;
    int n = 0, old0 = g_joy[0], old1 = g_joy[1];
    g_joy[0] = g_joy[1] = -1;
    for (id = 0; id < 16 && n < 2; id++) {
        JOYINFOEX ji;
        memset(&ji, 0, sizeof ji);
        ji.dwSize = sizeof ji; ji.dwFlags = 0xff;
        if (JOY_GET_POS_EX(id, &ji) == 0) {
            unsigned caps[128];            /* JOYCAPSA (404 bytes) */
            unsigned *r = g_joy_rng[n];
            memset(caps, 0, sizeof caps);
            if (JOY_GET_CAPS(id, caps, 404) == 0 && caps[10] > caps[9] && caps[12] > caps[11]) {
                r[0] = caps[9]; r[1] = caps[10]; r[2] = caps[11]; r[3] = caps[12];   /* wXmin.. at byte 36 */
            } else {
                r[0] = 0; r[1] = 65535; r[2] = 0; r[3] = 65535;
            }
            g_joy[n++] = (int)id;
        }
    }
    if (g_joy[0] != old0 || g_joy[1] != old1)
        DBG(S_("2p: winmm pads p1="), I_(g_joy[0]), S_(" p2="), I_(g_joy[1]));
}

static double pad_q(builtin_fn f, int dev, int arg, int argc) {
    RValue a[2], r;
    a[0].val = dev; a[0].flags = 0; a[0].kind = 0;
    a[1].val = arg; a[1].flags = 0; a[1].kind = 0;
    r.val = 0; r.flags = 0; r.kind = 0;
    f(&r, 0, 0, argc, a);
    return (r.kind & 0xffffff) == 0 ? r.val : 0.0;
}
static int xpad_btn(int dev, int b) { return pad_q(f_pad_button, dev, b, 2) > 0.5; }
static void xpad_read(int dev, u8 *now) {
    double lh = pad_q(f_pad_axis, dev, GP_AXISLH, 2), lv = pad_q(f_pad_axis, dev, GP_AXISLV, 2);
    now[B_LEFT]  = lh < -0.5 || xpad_btn(dev, GP_PADL);
    now[B_RIGHT] = lh > 0.5 || xpad_btn(dev, GP_PADR);
    now[B_UP]    = lv < -0.5 || xpad_btn(dev, GP_PADU);
    now[B_DOWN]  = lv > 0.5 || xpad_btn(dev, GP_PADD);
    now[B_JUMP]  = xpad_btn(dev, GP_FACE1);
    now[B_RUN]   = xpad_btn(dev, GP_FACE2) || xpad_btn(dev, GP_FACE3);
    now[B_START] = xpad_btn(dev, GP_START);
}

/* ------------------------------------------------------------------ straight to a level
   PlatformerEd.exe --level "MIDNIGHT ROUNDS" [--players 2]      (also --level=MIDNIGHT_ROUNDS --players=2)
   The menu has one object per level: slot 0xad holds its name, slot 0xb3 "PLAY" or "EDIT", and its user event
   0 loads the level and changes to the right room.  So: from the title go to the menu's room, find the level's object
   when it is drawn, and run that event as a click on "play" would.  A name the menu doesn't list just leaves
   the menu open.  (Not from the opening credits: their timers belong to obj_persistent, go on in the level and
   throw the hero a screen to the right when they run out.) */
typedef const unsigned short *(__attribute__((stdcall)) *cmdline_fn)(void);
#define CMDLINE_IAT    0x9dd22c              /* KERNEL32!GetCommandLineW; pack.py checks it */
#define GET_COMMAND_LINE_W (*(cmdline_fn volatile *)CMDLINE_IAT)
static RValue *(*const r_call)(void *, void *, RValue *, int, int, RValue **) = (void *)0x787870;
#define CELL_ROOM_GOTO 0xae3e10
#define OBJ_TITLESCREEN 504
#define ROOM_MAINMENU  2
#define MENU_NAME      0xad
#define MENU_ACTION    0xb3
#define MENU_LOAD      0x6f7d90                /* gml_Object_obj_mainmenu_level_Other_10; build.py checks it */
static char g_want[32];
static int g_want_state, g_want_players, g_want_wait;      /* state: 0 not looked yet, 1 wanted, 2 nothing (more) to do, 3 Player 2 is to join */
static void *g_want_row;
static int option(const unsigned short *c, const char *name, char *out, int n) {
    for (; *c; c++) {
        int k = 0, m = 0, quote = 0;
        while (name[k] && c[k] == (unsigned char)name[k]) k++;
        if (name[k] || (c[k] != ' ' && c[k] != '=')) continue;
        for (c += k + 1; *c == ' '; c++) { }
        if (*c == '"') { quote = 1; c++; }
        for (; *c && *c != (quote ? '"' : ' ') && m < n - 1; c++) out[m++] = *c == '_' ? ' ' : *c >= 'a' && *c <= 'z' ? (char)(*c - 32) : (char)*c;
        out[m] = 0;
        return m;
    }
    return 0;
}
void c_menu_row_draw(event_fn orig, void *self, void *other) {
    RValue *v;
    const char *s;
    int k = 0;
    c_event(orig, self, other);
    if (g_want_state != 1 || g_want_row || !(v = var_ref(self, MENU_NAME)) || (v->kind & 0xffffff) != 1) return;
    s = **(const char ***)&v->val;
    while (g_want[k] && s[k] == g_want[k]) k++;
    if (!g_want[k] && !s[k]) g_want_row = self;
}
static void want_level(void *self, void *other, int in_level) {
    static struct { const char *s; int refs, size; } play = {"PLAY", 1000000, 4};
    if (g_want_state == 0) {
        char p[4] = "";
        const unsigned short *c = GET_COMMAND_LINE_W();
        g_want_state = option(c, "--level", g_want, sizeof g_want) ? 1 : 2;
        g_want_players = option(c, "--players", p, sizeof p) && p[0] == '2' ? 2 : 1;
    }
    if (g_want_state == 3 && in_level) { g_join_request = 1; g_want_state = 2; }      /* try_join waits for Player 1 */
    if (g_want_state != 1) return;
    if (in_level) { g_want_state = 2; return; }
    if (g_want_row) {
        void *row = g_want_row;
        RValue *a = var_ref(row, MENU_ACTION);
        g_want_state = g_want_players == 2 ? 3 : 2;
        *(void **)&a->val = &play;
        a->kind = 1;
        c_event((event_fn)MENU_LOAD, row, row);
    } else if (r_exists(0, 0, OBJ_TITLESCREEN) && g_want_wait-- <= 0) {
        RValue ret = {0, 0, 5}, room = {ROOM_MAINMENU, 0, 0}, *arg = &room;
        g_want_wait = 90;                                      /* (the room changes at the end of this step; don't ask twice) */
        r_call(self, other, &ret, 1, VARID(CELL_ROOM_GOTO), &arg);
    }
}

void c_persistent_step(event_fn orig, void *self, void *other) {
    RValue *gp = var_ref(self, VAR_GAMEPAD);
    int in_level = r_exists(0, 0, OBJ_LEVELMANAGER);
    u8 now[NB];
    want_level(self, other, in_level);
    if (!alive(g_p1)) g_p1_ptr = 0;
    if (!alive(g_p2)) g_p2_ptr = 0;
    if (!in_level && KEY_PRESSED[KEY_1] && !KEY_DOWN[KEY_ALT]) g_twoplayer = 0;   /* menus: back to 1P */
    if (g_scan_tick++ % 60 == 0) joy_scan();
    if (g_joy[0] >= 0) {
        /* WinMM pads drive both players; keep the game's own XInput pad code idle this step */
        double saved = 0;
        int p;
        for (p = 0; p < 2; p++) {
            if (g_joy[p] >= 0 && (p == 0 || in_level) && joy_read(p, now)) apply_pad(p, now);
            else release_all(p);
        }
        if (gp && (gp->kind & 0xffffff) == 0) { saved = gp->val; gp->val = 0; }
        orig(self, other);
        if (gp && (gp->kind & 0xffffff) == 0) gp->val = saved;
        return;
    }
    /* XInput fallback: game's own code reads pad 1, we read pad 2 */
    {
        int dev, first = -1, second = -1;
        for (dev = 0; dev < 4; dev++) {
            if (pad_q(f_pad_connected, dev, 0, 1) > 0.5) {
                if (first < 0) first = dev; else { second = dev; break; }
            }
        }
        if (first >= 0) {
            *P1_PAD_DEVICE = first;
            if (g_xpad1 < 0 && gp && (gp->kind & 0xffffff) == 0) gp->val = 1.0;
        }
        if (first != g_xpad1 || second != g_xpad2)
            DBG(S_("2p: xinput pads p1="), I_(first), S_(" p2="), I_(second));
        g_xpad1 = first; g_xpad2 = second;
        release_all(0);
        if (second >= 0 && in_level && gp && (gp->kind & 0xffffff) == 0 && gp->val > 0.5) {
            xpad_read(second, now);
            apply_pad(1, now);
        } else {
            release_all(1);
        }
    }
    orig(self, other);
}

/* ------------------------------------------------------------------ camera / joining */
static void hold_on_screen(int id, double x, double vx, double w) {
    if (x < vx + EDGE) set_inst(id, CELL_X, vx + EDGE);
    else if (x > vx + w - EDGE) set_inst(id, CELL_X, vx + w - EDGE);
}
/* Safety nets for Player 2, who must never stay invisible:
   - "riding" with no ride of his own left in the level (the ride draws the rider): put him
     back on his feet;
   - hidden for a second with no ride or stand-in of his own drawing him (something meant for
     Player 1 hid every Mario): show him again. */
static int g_p2_noride, g_p2_unseen;
static void p2_ride_check(void) {
    RValue *y = &g_p2_globals[1];
    int rides = (y->kind & 0xffffff) == 0 && y->val != 0.0;
    if (!g_twoplayer || !alive(g_p2)) { g_p2_noride = g_p2_unseen = 0; return; }
    if (rides && !has_ride(2)) {
        if (++g_p2_noride >= 15) {
            y->val = 0.0;
            set_inst(g_p2, CELL_VISIBLE, 1.0);
            g_p2_noride = 0;
            DBG(S_("2p: player 2 had no ride left - reset to walking"));
        }
    } else g_p2_noride = 0;
    if (!rides && get_inst(g_p2, CELL_VISIBLE) < 0.5 && !has_stand_in(2, 0)) {
        if (++g_p2_unseen >= 60) {
            set_inst(g_p2, CELL_VISIBLE, 1.0);
            g_p2_unseen = 0;
            DBG(S_("2p: player 2 was hidden with nothing drawing him - shown again"));
        }
    } else g_p2_unseen = 0;
}
/* Player 2 leaves (key 1): remove his rides / stand-ins (their Destroy events run as him, so
   e.g. his Yoshi is left behind riderless), then him; back to one player. */
static const builtin_fn f_instance_destroy = (builtin_fn)0x7a91a0;
static void destroy_id(void *self, int id) {
    RValue a[2], r;
    a[0].val = id; a[0].flags = 0; a[0].kind = 0;
    a[1].val = 1;  a[1].flags = 0; a[1].kind = 0;       /* run its Destroy event */
    r.val = 0; r.flags = 0; r.kind = 0;
    f_instance_destroy(&r, self, self, 2, a);
}
static void release_all(int p);
static void p2_leave(void *self) {
    int k;
    for (k = 0; k < PIN_MAX; k++)
        if (g_owned_id[k] >= 100000 && g_owned_by[k] == 2 && alive(g_owned_id[k])) destroy_id(self, g_owned_id[k]);
    if (alive(g_p2)) destroy_id(self, g_p2);
    for (k = 0; k < OWNED_MAX; k++) if (g_owned_by[k] == 2) g_owned_by[k] = 0;
    g_twoplayer = 0; g_join_request = 0;
    g_p2 = -1; g_p2_ptr = 0; g_p2_live = 0; g_ghost = -1;
    reset_p2_globals();
    release_all(1);
    DBG(S_("2p: player 2 left"));
}
static void try_join(void) {
    double x, y;
    if (KEY_PRESSED[KEY_2] && !KEY_DOWN[KEY_ALT]) g_join_request = 1;
    if (alive(g_p2)) g_join_request = 0;
    if (!g_join_request || !alive(g_p1)) return;               /* (asked for while there is no Player 1: it waits) */
    g_join_request = 0;
    x = get_inst(g_p1, CELL_X); y = get_inst(g_p1, CELL_Y);
    g_twoplayer = 1;
    g_p2 = spawn_p2((float)x, (float)y);
    DBG(S_("2p: player 2 joined id="), I_(g_p2), S_(" at "), I_(x), S_(","), I_(y));
}
#ifdef MOD_DEBUG
/* test harness (debug builds only): F9 / F10 drop a waiting Yoshi on Player 1 / Player 2 */
#define OBJ_YOSHI_ABANDON 374
static void debug_keys(void) {
    int k, who;
    for (k = 0; k < 2; k++) {
        if (!KEY_PRESSED[0x78 + k]) continue;
        who = k ? g_p2 : g_p1;
        if (!alive(who)) continue;
        create_orig((float)get_inst(who, CELL_X), (float)get_inst(who, CELL_Y) - 8.0f, OBJ_YOSHI_ABANDON);
        DBG(S_("2p: debug yoshi dropped on player "), I_(k + 1));
    }
    if (KEY_PRESSED[0x77]) {                                                            /* F8: dump */
        int i;
        for (k = 0; k < 2; k++) {
            int id = k ? g_p2 : g_p1;
            char *p = k ? g_p2_ptr : g_p1_ptr;
            DBG(S_("2p: dump p"), I_(k + 1), S_(" id="), I_(id), S_(" alive="), I_(alive(id)),
                S_(" x="), I_(get_inst(id, CELL_X)), S_(" y="), I_(get_inst(id, CELL_Y)),
                S_(" vis="), I_(get_inst(id, CELL_VISIBLE)), S_(" deact="), I_(p ? INST_DEACT(p) : -1),
                S_(" ctx="), I_(g_ctx));
        }
        DBG(S_("2p: dump frame="), I_(g_frame), S_(" keys G="), I_(KEY_DOWN['G']), S_(" X="), I_(KEY_DOWN['X']), S_(" shift="), I_(KEY_DOWN[16]),
            S_(" ctrl="), I_(KEY_DOWN[17]), S_(" F="), I_(KEY_DOWN['F']), S_(" Z="), I_(KEY_DOWN['Z']),
            S_(" D="), I_(KEY_DOWN['D']));
        for (i = 0; i < PIN_MAX; i++)
            if (g_owned_id[i] >= 100000)
                DBG(S_("2p: dump pin id="), I_(g_owned_id[i]), S_(" by="), I_(g_owned_by[i]),
                    S_(" obj="), I_(g_owned_obj[i]), S_(" alive="), I_(alive(g_owned_id[i])));
    }
    if (KEY_PRESSED[0x7a]) { *G_HEALTH = 1.0; DBG(S_("2p: debug health set to 1")); }   /* F11 */
    if (KEY_PRESSED[0x7b] && alive(g_p1)) {                                             /* F12 */
        int n;
        float x = (float)get_inst(g_p1, CELL_X), y = (float)get_inst(g_p1, CELL_Y);
        set_ctx(1);
        for (n = 0; n < 600; n++) create_orig(x, y, 487 /* obj_smoke */);
        set_ctx(0);
        DBG(S_("2p: debug created 600 effects owned by player 1"));
    }
}
static void debug_state(void) {
    static int last[6] = {-9, -9, -9, -9, -9, -9};
    RValue *y = global_var(GVAR_YOSHI);
    int yo = y ? ((y->kind & 0xffffff) == 0 ? (int)y->val : -100 - (y->kind & 0xffffff)) : -1;
    int y2 = (g_p2_globals[1].kind & 0xffffff) == 0 ? (int)g_p2_globals[1].val : -100 - (g_p2_globals[1].kind & 0xffffff);
    if (last[0] != (int)*G_HEALTH || last[1] != is_small() || last[2] != alive(g_p1) ||
        last[3] != alive(g_p2) || last[4] != yo || last[5] != y2) {
        last[0] = (int)*G_HEALTH; last[1] = is_small(); last[2] = alive(g_p1); last[3] = alive(g_p2);
        last[4] = yo; last[5] = y2;
        DBG(S_("2p: health="), I_(last[0]), S_(" small="), I_(last[1]), S_(" p1alive="), I_(last[2]),
            S_(" p2alive="), I_(last[3]), S_(" yoshi p1="), I_(yo), S_(" p2="), I_(y2));
    }
}
#else
#define debug_state() do { } while (0)
#define debug_keys() do { } while (0)
#endif
void c_levelmanager_endstep(event_fn orig, void *self, void *other) {
    double x1, y1, x2, y2, w, vx;
    g_frame++;
    g_p1_live = alive(g_p1);
    g_p2_live = alive(g_p2);
    if (g_p1_live) { g_ppos[1][0] = get_inst(g_p1, CELL_X); g_ppos[1][1] = get_inst(g_p1, CELL_Y); }
    if (g_p2_live) { g_ppos[2][0] = get_inst(g_p2, CELL_X); g_ppos[2][1] = get_inst(g_p2, CELL_Y); }
    sweep_pinned();
    if (g_ctx == 0) p2_ride_check();
    if (KEY_PRESSED[KEY_1] && !KEY_DOWN[KEY_ALT] && g_twoplayer && g_ctx == 0) p2_leave(self);
    try_join();
    debug_keys();
    debug_state();
    if (!(alive(g_p1) && alive(g_p2))) { orig(self, other); return; }
    x1 = get_inst(g_p1, CELL_X); y1 = get_inst(g_p1, CELL_Y);
    x2 = get_inst(g_p2, CELL_X); y2 = get_inst(g_p2, CELL_Y);
    /* the game's camera code follows "the" Mario: show it the midpoint */
    set_inst(g_p1, CELL_X, (x1 + x2) * 0.5); set_inst(g_p1, CELL_Y, (y1 + y2) * 0.5);
    orig(self, other);
    set_inst(g_p1, CELL_X, x1); set_inst(g_p1, CELL_Y, y1);

    w = get_glob(self, CELL_VIEW_W);
    if (w <= 0) return;
    if (r_exists(0, 0, OBJ_AUTOSCROLL)) {
        vx = get_glob(self, CELL_VIEW_X);            /* autoscroll owns the camera */
    } else {
        double lo = dmax(x1, x2) + EDGE - w;         /* leftmost view that shows the right player */
        double hi = dmin(x1, x2) - EDGE;             /* rightmost view that shows the left player */
        double rw = get_glob(self, CELL_ROOM_W);
        double cur = get_glob(self, CELL_VIEW_X);
        vx = (x1 + x2) * 0.5 - w * 0.5;
        /* both players fit: centre on them as far as the edges allow.
           They don't (someone is pushing past an edge): the camera stays put. */
        if (lo <= hi) vx = dmax(lo, dmin(hi, vx)); else vx = cur;
        if (rw > w) vx = dmax(0.0, dmin(rw - w, vx)); else vx = 0.0;
        vx = dround(vx);
        set_glob(self, CELL_VIEW_X, vx);
        set_glob(self, CELL_X, vx + w * 0.5);        /* keep the followed object centred */
    }
    hold_on_screen(g_p1, x1, vx, w);
    hold_on_screen(g_p2, x2, vx, w);
}
