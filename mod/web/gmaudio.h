/* Sound played by the page instead of by the game.
 *
 * In the browser the game's own sound path is the most expensive thing after the game itself: a thread that
 * decodes the music and another that mixes, both running in the emulator.  Yet what the game asks for is
 * simple: "play sound 37", "loop sound 2", "stop it", "is it still playing?".  So when a page is listening and
 * says it has the sound files (mod/web/pedgl.js, the "sounds" section), the built-in sound functions of the
 * engine are replaced here by ones that pass the request on to the page (OP_SOUND in the command stream) and
 * keep just enough book-keeping to answer the questions the game asks back.  The engine's own decoder and
 * mixer then have nothing to do.
 *
 * How the functions are found: the engine registers every built-in function by name in one table (80-byte
 * rows: name, function, argument count), and compiled game code calls built-ins through that table.  The
 * replacement is a change of the function pointer in the row; no code is patched.  Sound functions that are
 * not replaced keep working as before; the first use of each is logged, so one that matters shows up.
 *
 * Not used when the visitor plays with the look and sound of their own copy of the original game: the page
 * only has this project's sound files, so it does not ask for this and the game plays its own sound.
 */
#define GM_TABLE (*(char **)0x14aa2e0)          /* the engine's function table and its row count (v1.4 exe) */
#define GM_ROWS (*(int *)0x14aa2e4)
#define GM_ADD ((const unsigned char *)0x7cfe00) /* the routine that fills it: its first bytes are checked */
#define SND_PAD_FLAG 127                         /* word in the gamepad page: the page plays the sounds */
#define SND_PAD_MS 128                           /* from here: length of each sound in ms (0: not known) */
#define SND_ASSETS 256
#define SND_VOICES 48

typedef struct { union { double val; long long i64; int i32; void *ptr; }; int flags, kind; } RV;
typedef void (__cdecl *GmFn)(RV *res, void *self, void *other, int argc, RV *arg);
enum { SC_PLAY = 1, SC_STOP, SC_STOP_ASSET, SC_STOP_ALL, SC_PAUSE, SC_RESUME, SC_GAIN, SC_PITCH, SC_MASTER, SC_SEEK };

typedef struct { int handle, asset, loop, paused, alive; double start, paused_at, gain, pitch; } Voice;
static Voice g_voice[SND_VOICES];
static int g_snd_on, g_snd_next = 100000, g_snd_all_paused;
static double g_asset_gain[SND_ASSETS], g_asset_pitch[SND_ASSETS];
static LARGE_INTEGER g_snd_qf;

static double snd_now(void) { LARGE_INTEGER t; QueryPerformanceCounter(&t); return (double)t.QuadPart * 1000.0 / (double)g_snd_qf.QuadPart; }
static DWORD *snd_pad(void) { return g_ch + CH_PAGES * 1024 + 4; }      /* past the page's 16-byte label, as the gamepad words are counted */
static double snd_ms(int asset) { return asset >= 0 && asset < SND_ASSETS ? (double)snd_pad()[SND_PAD_MS + asset] : 0; }
static double rv_num(const RV *a) { return a->kind == 0 || a->kind == 13 ? a->val : a->kind == 7 ? (double)a->i32 : a->kind == 10 ? (double)a->i64 : 0; }
static void rv_set(RV *r, double v) { r->kind = 0; r->flags = 0; r->val = v; }
static void snd_send(int cmd, int id, int asset, int a, int b, int c) { DWORD p[6]; p[0] = cmd; p[1] = id; p[2] = asset; p[3] = a; p[4] = b; p[5] = c; ch_cmd(OP_SOUND, p, 24); }

/* has this voice finished by itself?  (looping and paused ones never do; an unknown length is given ten seconds) */
static int voice_live(Voice *v) {
    if (!v->alive) return 0;
    if (v->loop || v->paused) return 1;
    {   double len = snd_ms(v->asset); if (len <= 0) len = 10000;
        if ((snd_now() - v->start) * (v->pitch > 0.01 ? v->pitch : 1) > len + 30) v->alive = 0; }
    return v->alive;
}
/* run f over the voices an id names: one voice (ids from 100000 up) or every voice of a sound */
#define FOR_VOICES(id, v) for (Voice *v = g_voice; v < g_voice + SND_VOICES; v++) if (voice_live(v) && ((id) >= 100000 ? v->handle == (id) : v->asset == (id)))

static int snd_play(int asset, int loop) {
    Voice *v = 0, *oldest = 0;
    if (asset < 0 || asset >= SND_ASSETS || !snd_pad()[SND_PAD_MS + asset]) return -1;     /* not a sound the page has */
    for (Voice *x = g_voice; x < g_voice + SND_VOICES; x++) {
        if (!voice_live(x)) { v = x; break; }
        if (!x->loop && (!oldest || x->start < oldest->start)) oldest = x;
    }
    if (!v) { v = oldest; if (!v) return -1; snd_send(SC_STOP, v->handle, v->asset, 0, 0, 0); }
    v->handle = g_snd_next++; v->asset = asset; v->loop = loop; v->paused = 0; v->alive = 1; v->start = snd_now();
    v->gain = g_asset_gain[asset]; v->pitch = g_asset_pitch[asset];
    snd_send(SC_PLAY, v->handle, asset, loop, (int)(v->gain * 1000), (int)(v->pitch * 1000));
    return v->handle;
}
static void snd_stop(int id) { FOR_VOICES(id, v) v->alive = 0; snd_send(id >= 100000 ? SC_STOP : SC_STOP_ASSET, id, id, 0, 0, 0); }
static void snd_pause(int id, int on) {
    FOR_VOICES(id, v) if (v->paused != on) { if (on) v->paused_at = snd_now(); else v->start += snd_now() - v->paused_at; v->paused = on; }
    snd_send(on ? SC_PAUSE : SC_RESUME, id, id, 0, 0, 0);
}

#define GMF(name) static void __cdecl name(RV *res, void *self, void *other, int argc, RV *arg)
#define ARG(i) (argc > (i) ? rv_num(arg + (i)) : 0)
GMF(a_play) { rv_set(res, snd_play((int)ARG(0), ARG(2) > 0.5)); }                        /* audio_play_sound(sound, priority, loop) */
GMF(a_play_at) { rv_set(res, snd_play((int)ARG(0), ARG(7) > 0.5)); }                     /* audio_play_sound_at(sound, x, y, z, ..., loop, priority) */
GMF(a_play_on) { rv_set(res, snd_play((int)ARG(1), ARG(2) > 0.5)); }                     /* audio_play_sound_on(emitter, sound, loop, priority) */
GMF(s_play) { rv_set(res, snd_play((int)ARG(0), 0)); }                                   /* the old sound_play / sound_loop */
GMF(s_loop) { rv_set(res, snd_play((int)ARG(0), 1)); }
GMF(a_stop) { snd_stop((int)ARG(0)); rv_set(res, 0); }
GMF(a_stop_all) { for (Voice *v = g_voice; v < g_voice + SND_VOICES; v++) v->alive = 0; snd_send(SC_STOP_ALL, 0, 0, 0, 0, 0); rv_set(res, 0); }
GMF(a_pause) { snd_pause((int)ARG(0), 1); rv_set(res, 0); }
GMF(a_resume) { snd_pause((int)ARG(0), 0); rv_set(res, 0); }
GMF(a_pause_all) { for (Voice *v = g_voice; v < g_voice + SND_VOICES; v++) if (voice_live(v) && !v->paused) { v->paused = 1; v->paused_at = snd_now(); }
                   snd_send(SC_PAUSE, -1, -1, 0, 0, 0); rv_set(res, 0); }
GMF(a_resume_all) { for (Voice *v = g_voice; v < g_voice + SND_VOICES; v++) if (v->alive && v->paused) { v->paused = 0; v->start += snd_now() - v->paused_at; }
                    snd_send(SC_RESUME, -1, -1, 0, 0, 0); rv_set(res, 0); }
GMF(a_is_playing) { int id = (int)ARG(0), n = 0; FOR_VOICES(id, v) n++; rv_set(res, n ? 1 : 0); }
GMF(a_is_paused) { int id = (int)ARG(0), n = 0; FOR_VOICES(id, v) if (v->paused) n++; rv_set(res, n ? 1 : 0); }
GMF(a_gain) {                                                                             /* audio_sound_gain(id, gain, ms) */
    int id = (int)ARG(0); double g = ARG(1);
    if (id >= 0 && id < SND_ASSETS) g_asset_gain[id] = g;
    FOR_VOICES(id, v) v->gain = g;
    snd_send(SC_GAIN, id, id, (int)(g * 1000), (int)ARG(2), 0); rv_set(res, 0);
}
GMF(s_volume) { int id = (int)ARG(0); double g = ARG(1); if (id >= 0 && id < SND_ASSETS) g_asset_gain[id] = g; FOR_VOICES(id, v) v->gain = g; snd_send(SC_GAIN, id, id, (int)(g * 1000), 0, 0); rv_set(res, 0); }
GMF(a_get_gain) { int id = (int)ARG(0); double g = id >= 0 && id < SND_ASSETS ? g_asset_gain[id] : 1; FOR_VOICES(id, v) { g = v->gain; break; } rv_set(res, g); }
GMF(a_pitch) {
    int id = (int)ARG(0); double p = ARG(1);
    if (id >= 0 && id < SND_ASSETS) g_asset_pitch[id] = p;
    FOR_VOICES(id, v) v->pitch = p;
    snd_send(SC_PITCH, id, id, (int)(p * 1000), 0, 0); rv_set(res, 0);
}
GMF(a_get_pitch) { int id = (int)ARG(0); double p = id >= 0 && id < SND_ASSETS ? g_asset_pitch[id] : 1; FOR_VOICES(id, v) { p = v->pitch; break; } rv_set(res, p); }
GMF(a_master) { snd_send(SC_MASTER, 0, 0, (int)(ARG(0) * 1000), 0, 0); rv_set(res, 0); }
GMF(a_length) { int id = (int)ARG(0), asset = id; FOR_VOICES(id, v) { asset = v->asset; break; } rv_set(res, snd_ms(asset) / 1000.0); }
GMF(a_get_pos) {                                                                          /* seconds into the sound */
    int id = (int)ARG(0); double t = 0;
    FOR_VOICES(id, v) { double len = snd_ms(v->asset); t = ((v->paused ? v->paused_at : snd_now()) - v->start) * v->pitch;
                        if (len > 0 && v->loop) t -= len * (double)(long long)(t / len); break; }
    rv_set(res, t / 1000.0);
}
GMF(a_set_pos) {
    int id = (int)ARG(0); double ms = ARG(1) * 1000.0;
    FOR_VOICES(id, v) v->start = (v->paused ? v->paused_at : snd_now()) - ms / (v->pitch > 0.01 ? v->pitch : 1);
    snd_send(SC_SEEK, id, id, (int)ms, 0, 0); rv_set(res, 0);
}
GMF(a_exists) { int id = (int)ARG(0), n = id >= 0 && id < SND_ASSETS && snd_pad()[SND_PAD_MS + id]; FOR_VOICES(id, v) n = 1; rv_set(res, n ? 1 : 0); }

static const struct { const char *name; GmFn fn; } g_snd_fns[] = {
    { "audio_play_sound", a_play }, { "audio_play_sound_at", a_play_at }, { "audio_play_sound_on", a_play_on },
    { "sound_play", s_play }, { "sound_loop", s_loop },
    { "audio_stop_sound", a_stop }, { "sound_stop", a_stop }, { "audio_stop_all", a_stop_all }, { "sound_stop_all", a_stop_all },
    { "audio_pause_sound", a_pause }, { "audio_resume_sound", a_resume }, { "audio_pause_all", a_pause_all }, { "audio_resume_all", a_resume_all },
    { "audio_is_playing", a_is_playing }, { "sound_isplaying", a_is_playing }, { "audio_is_paused", a_is_paused },
    { "audio_sound_gain", a_gain }, { "audio_sound_get_gain", a_get_gain }, { "sound_volume", s_volume },
    { "audio_sound_pitch", a_pitch }, { "audio_sound_get_pitch", a_get_pitch },
    { "audio_master_gain", a_master }, { "sound_global_volume", a_master },
    { "audio_sound_length", a_length }, { "audio_sound_get_track_position", a_get_pos }, { "audio_sound_set_track_position", a_set_pos },
    { "audio_exists", a_exists }, { "sound_exists", a_exists },
};

/* Every other sound function goes on to the engine's own, through a few bytes of code made here that note which
   one it was:  mov dword [g_snd_which], N ; jmp snd_other */
#define SND_OTHERS 128
static GmFn g_snd_orig[SND_OTHERS]; static const char *g_snd_name[SND_OTHERS]; static unsigned char g_snd_seen[SND_OTHERS];
static volatile int g_snd_which;
static void __cdecl snd_other(RV *res, void *self, void *other, int argc, RV *arg) {
    int n = g_snd_which;
    if (!g_snd_seen[n]) { g_snd_seen[n] = 1; logf("d3d9shim: sound: %s is left to the game's own sound\n", g_snd_name[n]); }
    g_snd_orig[n](res, self, other, argc, arg);
}

static int snd_same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }
static void snd_install(void) {
    static const unsigned char add[] = { 0x8b, 0x0d, 0xe4, 0xa2, 0x4a, 0x01, 0xa1, 0xe8, 0xa2, 0x4a, 0x01 };
    unsigned char *code; int done = 0, others = 0;
    if (g_snd_on || !g_host || !snd_pad()[SND_PAD_FLAG]) return;
    g_snd_on = -1;                                               /* one attempt */
    for (int i = 0; i < (int)sizeof add; i++) if (GM_ADD[i] != add[i]) { logs("d3d9shim: sound: not the exe this was made for; the game plays its own\n"); return; }
    if (!GM_TABLE || GM_ROWS < 500 || GM_ROWS > 20000) { logs("d3d9shim: sound: the engine's function table is not there yet\n"); g_snd_on = 0; return; }
    code = VirtualAlloc(0, SND_OTHERS * 16, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
    if (!code) return;
    QueryPerformanceFrequency(&g_snd_qf);
    for (int i = 0; i < SND_ASSETS; i++) g_asset_gain[i] = g_asset_pitch[i] = 1;
    for (int r = 0; r < GM_ROWS; r++) {
        char *row = GM_TABLE + r * 80; GmFn *slot = (GmFn *)(row + 64); unsigned k;
        if (!((row[0] == 'a' && row[1] == 'u' && row[2] == 'd' && row[3] == 'i' && row[4] == 'o' && row[5] == '_') ||
              (row[0] == 's' && row[1] == 'o' && row[2] == 'u' && row[3] == 'n' && row[4] == 'd' && row[5] == '_'))) continue;
        for (k = 0; k < sizeof g_snd_fns / sizeof g_snd_fns[0]; k++) if (snd_same(row, g_snd_fns[k].name)) break;
        if (k < sizeof g_snd_fns / sizeof g_snd_fns[0]) { *slot = g_snd_fns[k].fn; done++; continue; }
        if (others < SND_OTHERS) {
            unsigned char *t = code + others * 16; int rel;
            g_snd_orig[others] = *slot; g_snd_name[others] = row;
            t[0] = 0xc7; t[1] = 0x05; *(void **)(t + 2) = (void *)&g_snd_which; *(int *)(t + 6) = others;
            t[10] = 0xe9; rel = (int)((unsigned char *)snd_other - (t + 15)); *(int *)(t + 11) = rel;
            *slot = (GmFn)t; others++;
        }
    }
    g_snd_on = 1;
    logf("d3d9shim: sound: the page plays it; %d of the engine's sound functions answered here, %d left to the engine\n", done, others);
}
