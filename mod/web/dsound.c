/* dsound.c - a stand-in for dsound.dll: the game's sound, handed to the web page.
 *
 * The game's sound engine (OpenAL) mixes everything itself and only needs a
 * device to play the result: one DirectSound buffer that plays round and round,
 * which it keeps topping up just behind the play position.  Here that device is
 * the page.  Whatever the game writes into the buffer is copied, as it is
 * written, into a ring of memory shared with the page (stream.h), and the page
 * plays it with Web Audio.  The play position the game asks about simply follows
 * the clock, so the game runs the same whether or not a page is playing.
 *
 * Test aid: with a file pedsnd.txt beside the game, the same bytes are also
 * appended to pedsnd.raw.  Built freestanding: see build.sh.
 */
#include <windows.h>
#include <mmreg.h>
#include <dsound.h>

int _fltused = 1;
void *memset(void *d, int c, size_t n) { unsigned char *p = d; while (n--) *p++ = (unsigned char)c; return d; }
void *memcpy(void *d, const void *s, size_t n) { unsigned char *a = d; const unsigned char *b = s; while (n--) *a++ = *b++; return d; }
__declspec(dllimport) void *WINAPI PedShared(int what);       /* our d3d9.dll */

#define PAY 4080
static volatile DWORD *g_ctl;       /* control page; words 15-19 are ours */
static BYTE *g_ring;                /* first page of the sound ring */
static DWORD g_written, g_pos;
static HANDLE g_dump = INVALID_HANDLE_VALUE;
static LARGE_INTEGER g_qf;

static void say(const char *s) { DWORD n = 0, w; while (s[n]) n++; WriteFile(GetStdHandle(STD_ERROR_HANDLE), s, n, &w, 0); }

static void ship(const BYTE *p, DWORD n) {
    DWORD ring = g_ctl[15], w;
    if (g_dump != INVALID_HANDLE_VALUE) WriteFile(g_dump, p, n, &w, 0);
    while (n) {
        DWORD off = g_pos % PAY, chunk = PAY - off;
        if (chunk > n) chunk = n;
        memcpy(g_ring + (g_pos / PAY) * 4096 + 16 + off, p, chunk);
        p += chunk; n -= chunk; g_written += chunk; g_pos += chunk; if (g_pos >= ring) g_pos -= ring;
    }
    g_ctl[16] = g_written;          /* the page reads up to here; if it falls a whole ring behind it skips ahead */
}

/* ------------------------------------------------------------------ buffers */
#define MAXNOTE 64
typedef struct Buf {
    void **vt, **nvt;               /* IDirectSoundBuffer, IDirectSoundNotify */
    LONG ref; int primary, playing;
    BYTE *mem; DWORD bytes;
    struct { WAVEFORMATEX f; BYTE more[24]; } fmt;
    LARGE_INTEGER t0;               /* when Play was called */
    DWORD seen;                     /* play position when the notifier last looked */
    int notes; DWORD at[MAXNOTE]; HANDLE ev[MAXNOTE];
} Buf;
static Buf *g_stream;               /* the one playing buffer, for the notifier */

/* When the page plays the game's sounds itself (gmaudio.h in our d3d9.dll; word 127 of the gamepad page says so)
   nothing is ever played through here.  The game's mixer still runs on a thread of its own, woken by the
   notifications below as the play position moves, to mix silence: so the position stands still and no
   notification is sent, and that thread sleeps. */
static int parked(void) { static DWORD *pad; if (!pad) pad = (DWORD *)PedShared(1); return pad && pad[4 + 127]; }

static DWORD play_pos(Buf *b) {
    LARGE_INTEGER now; double frames; DWORD total = b->bytes / b->fmt.f.nBlockAlign;
    if (!b->playing || !total) return 0;
    if (parked()) return b->seen;
    QueryPerformanceCounter(&now);
    frames = (double)(now.QuadPart - b->t0.QuadPart) / (double)g_qf.QuadPart * (double)b->fmt.f.nSamplesPerSec;
    frames -= (double)(int)(frames / (double)total) * (double)total;
    return ((DWORD)(int)frames % total) * b->fmt.f.nBlockAlign;
}

static HRESULT WINAPI b_QI(Buf *b, REFIID iid, void **out) {
    if (iid->Data1 == 0xb0210783) { b->ref++; *out = &b->nvt; return S_OK; }     /* IDirectSoundNotify */
    b->ref++; *out = b; return S_OK;
}
static ULONG WINAPI b_AddRef(Buf *b) { return ++b->ref; }
static ULONG WINAPI b_Release(Buf *b) {
    if (--b->ref) return b->ref;
    if (g_stream == b) g_stream = 0;
    b->playing = 0; Sleep(20);      /* let the notifier finish a pass that still sees us */
    if (b->mem) VirtualFree(b->mem, 0, MEM_RELEASE);
    HeapFree(GetProcessHeap(), 0, b); return 0;
}
static HRESULT WINAPI b_GetCaps(Buf *b, DSBCAPS *c) {
    c->dwFlags = b->primary ? DSBCAPS_PRIMARYBUFFER : DSBCAPS_CTRLPOSITIONNOTIFY | DSBCAPS_GETCURRENTPOSITION2 | DSBCAPS_GLOBALFOCUS;
    c->dwBufferBytes = b->bytes; c->dwUnlockTransferRate = 0; c->dwPlayCpuOverhead = 0; return S_OK;
}
static HRESULT WINAPI b_GetCurrentPosition(Buf *b, DWORD *play, DWORD *write) {
    DWORD p = play_pos(b);
    if (play) *play = p;
    if (write) *write = b->bytes ? (p + b->fmt.f.nBlockAlign * 64) % b->bytes : 0;
    return S_OK;
}
static HRESULT WINAPI b_GetFormat(Buf *b, WAVEFORMATEX *f, DWORD size, DWORD *used) {
    DWORD n = sizeof(WAVEFORMATEX) + b->fmt.f.cbSize;
    if (f) { if (n > size) n = size; memcpy(f, &b->fmt, n); }
    if (used) *used = n; return S_OK;
}
static HRESULT WINAPI b_get0(Buf *b, LONG *v) { if (v) *v = 0; return S_OK; }                 /* volume, pan */
static HRESULT WINAPI b_GetFrequency(Buf *b, DWORD *v) { if (v) *v = b->fmt.f.nSamplesPerSec; return S_OK; }
static HRESULT WINAPI b_GetStatus(Buf *b, DWORD *v) { *v = b->playing ? DSBSTATUS_PLAYING | DSBSTATUS_LOOPING : 0; return S_OK; }
static HRESULT WINAPI b_ok1(Buf *b, void *a) { return S_OK; }
static HRESULT WINAPI b_ok2(Buf *b, void *a, void *c) { return S_OK; }
static HRESULT WINAPI b_ok0(Buf *b) { return S_OK; }
static HRESULT WINAPI b_Lock(Buf *b, DWORD off, DWORD n, void **p1, DWORD *n1, void **p2, DWORD *n2, DWORD flags) {
    if (!b->mem) return DSERR_INVALIDCALL;
    if (flags & DSBLOCK_FROMWRITECURSOR) b_GetCurrentPosition(b, 0, &off);
    if (flags & DSBLOCK_ENTIREBUFFER) n = b->bytes;
    off %= b->bytes; if (n > b->bytes) n = b->bytes;
    *p1 = b->mem + off;
    if (off + n <= b->bytes) { *n1 = n; if (p2) *p2 = 0; if (n2) *n2 = 0; }
    else { *n1 = b->bytes - off; if (p2) *p2 = b->mem; if (n2) *n2 = n - *n1; }
    return S_OK;
}
static HRESULT WINAPI b_Unlock(Buf *b, void *p1, DWORD n1, void *p2, DWORD n2) {
    if (b->playing && !b->primary) { if (p1 && n1) ship(p1, n1); if (p2 && n2) ship(p2, n2); }
    return S_OK;
}
static HRESULT WINAPI b_Play(Buf *b, DWORD r, DWORD prio, DWORD flags) {
    if (!b->playing) { QueryPerformanceCounter(&b->t0); b->seen = 0; b->playing = 1; if (!b->primary) g_stream = b; }
    return S_OK;
}
static HRESULT WINAPI b_Stop(Buf *b) { b->playing = 0; return S_OK; }
static void publish(Buf *b) {       /* tell the page what the samples are */
    WAVEFORMATEX *f = &b->fmt.f; DWORD tag = f->wFormatTag;
    if (tag == 0xfffe && f->cbSize >= 22) tag = *(DWORD *)((BYTE *)f + 24);      /* WAVE_FORMAT_EXTENSIBLE: the real kind is in SubFormat */
    g_ctl[18] = f->nChannels; g_ctl[19] = f->wBitsPerSample + (tag == 3 ? 256 : 0); g_ctl[17] = f->nSamplesPerSec;
}
static void set_format(Buf *b, const WAVEFORMATEX *f) {
    DWORD n = sizeof(WAVEFORMATEX) + (f->wFormatTag == 1 ? 0 : f->cbSize);
    if (n > sizeof b->fmt) n = sizeof b->fmt;
    memset(&b->fmt, 0, sizeof b->fmt); memcpy(&b->fmt, f, n);
    if (f->wFormatTag == 1) b->fmt.f.cbSize = 0;
}
static HRESULT WINAPI b_SetFormat(Buf *b, const WAVEFORMATEX *f) { if (f) set_format(b, f); return S_OK; }
static void *vt_buf[] = { b_QI, b_AddRef, b_Release, b_GetCaps, b_GetCurrentPosition, b_GetFormat, b_get0, b_get0, b_GetFrequency, b_GetStatus,
    b_ok2 /* Initialize */, b_Lock, b_Play, b_ok1 /* SetCurrentPosition */, b_SetFormat, b_ok1 /* SetVolume */, b_ok1 /* SetPan */, b_ok1 /* SetFrequency */,
    b_Stop, b_Unlock, b_ok0 /* Restore */ };

/* IDirectSoundNotify, the second face of a buffer: "wake me when playing passes these positions" */
#define FROM_N(p) ((Buf *)((void **)(p) - 1))
static HRESULT WINAPI n_QI(void *p, REFIID iid, void **out) { return b_QI(FROM_N(p), iid, out); }
static ULONG WINAPI n_AddRef(void *p) { return b_AddRef(FROM_N(p)); }
static ULONG WINAPI n_Release(void *p) { return b_Release(FROM_N(p)); }
static HRESULT WINAPI n_Set(void *p, DWORD count, const DSBPOSITIONNOTIFY *list) {
    Buf *b = FROM_N(p); DWORD i;
    b->notes = 0;
    for (i = 0; i < count && i < MAXNOTE; i++) { b->at[i] = list[i].dwOffset; b->ev[i] = list[i].hEventNotify; }
    b->notes = i; return S_OK;
}
static void *vt_note[] = { n_QI, n_AddRef, n_Release, n_Set };

static DWORD WINAPI notifier(void *unused) {
    for (;;) {
        Buf *b = g_stream; int i;
        Sleep(4);
        if (parked()) { Sleep(200); continue; }
        if (!b || !b->playing || !b->notes) continue;
        {   DWORD now = play_pos(b), moved = (now + b->bytes - b->seen) % b->bytes;
            for (i = 0; i < b->notes; i++) if ((b->at[i] + b->bytes - b->seen - 1) % b->bytes < moved) SetEvent(b->ev[i]);
            b->seen = now;
        }
    }
}

/* ------------------------------------------------------------------ the device */
static HRESULT WINAPI d_QI(void *t, REFIID iid, void **out) { *out = t; return S_OK; }
static ULONG WINAPI d_Ref(void *t) { return 1; }
static HRESULT WINAPI d_CreateSoundBuffer(void *t, const DSBUFFERDESC *d, Buf **out, void *outer) {
    static const WAVEFORMATEX cd = { 1, 2, 44100, 176400, 4, 16, 0 };
    Buf *b = HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof *b);
    b->vt = vt_buf; b->nvt = vt_note; b->ref = 1; b->primary = (d->dwFlags & DSBCAPS_PRIMARYBUFFER) != 0;
    set_format(b, d->lpwfxFormat ? d->lpwfxFormat : &cd);
    if (!b->primary) {
        b->bytes = d->dwBufferBytes;
        b->mem = VirtualAlloc(0, b->bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        publish(b);
        say("dsoundshim: the game opened its sound device\n");
    }
    *out = b; return S_OK;
}
static HRESULT WINAPI d_GetCaps(void *t, DSCAPS *c) {
    DWORD size = c->dwSize; memset(c, 0, size); c->dwSize = size;
    c->dwFlags = DSCAPS_PRIMARY16BIT | DSCAPS_PRIMARYSTEREO | DSCAPS_PRIMARYMONO | DSCAPS_CONTINUOUSRATE | DSCAPS_SECONDARY16BIT | DSCAPS_SECONDARYSTEREO | DSCAPS_SECONDARYMONO;
    c->dwMinSecondarySampleRate = 8000; c->dwMaxSecondarySampleRate = 96000; c->dwPrimaryBuffers = 1; return S_OK;
}
static HRESULT WINAPI d_fail3(void *t, void *a, void **out) { *out = 0; return DSERR_INVALIDCALL; }       /* DuplicateSoundBuffer */
static HRESULT WINAPI d_ok2(void *t, void *a, DWORD b) { return S_OK; }                                   /* SetCooperativeLevel */
static HRESULT WINAPI d_ok0(void *t) { return S_OK; }
static HRESULT WINAPI d_GetSpeakerConfig(void *t, DWORD *v) { *v = DSSPEAKER_STEREO; return S_OK; }
static HRESULT WINAPI d_ok1(void *t, void *a) { return S_OK; }
static void *vt_dev[] = { d_QI, d_Ref, d_Ref, d_CreateSoundBuffer, d_GetCaps, d_fail3, d_ok2, d_ok0 /* Compact */, d_GetSpeakerConfig, d_ok1, d_ok1 };
static void **g_dev = vt_dev;

__declspec(dllexport) HRESULT WINAPI DirectSoundCreate(LPCGUID which, LPDIRECTSOUND *out, LPUNKNOWN outer) {
    if (!g_ctl) {
        g_ctl = PedShared(0); g_ring = PedShared(2);
        QueryPerformanceFrequency(&g_qf);
        if (GetFileAttributesA("pedsnd.txt") != INVALID_FILE_ATTRIBUTES)
            g_dump = CreateFileA("pedsnd.raw", GENERIC_WRITE, FILE_SHARE_READ, 0, CREATE_ALWAYS, 0, 0);
        CloseHandle(CreateThread(0, 0, notifier, 0, 0, 0));
    }
    *out = (LPDIRECTSOUND)&g_dev; return S_OK;
}
__declspec(dllexport) HRESULT WINAPI DirectSoundEnumerateA(LPDSENUMCALLBACKA cb, LPVOID ctx) {
    static GUID page = { 0x50454453, 0x4e44, 0x2121, { 1, 2, 3, 4, 5, 6, 7, 8 } };
    if (cb(0, "Primary Sound Driver", "", ctx)) cb(&page, "Web page", "dsound.dll", ctx);
    return S_OK;
}
__declspec(dllexport) HRESULT WINAPI DirectSoundCaptureCreate(LPCGUID which, LPDIRECTSOUNDCAPTURE *out, LPUNKNOWN outer) { *out = 0; return DSERR_NODRIVER; }
__declspec(dllexport) HRESULT WINAPI DirectSoundCaptureEnumerateA(LPDSENUMCALLBACKA cb, LPVOID ctx) { return S_OK; }
BOOL WINAPI DllMainCRTStartup(HINSTANCE h, DWORD reason, LPVOID p) { return TRUE; }
