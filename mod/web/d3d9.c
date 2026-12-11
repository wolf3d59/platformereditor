/* d3d9.c - a software stand-in for d3d9.dll, just big enough for PlatformerEd.
 *
 * The browser build of Boxedwine has no Direct3D.  The game only ever draws
 * textured, vertex-coloured triangle lists (FVF XYZ|DIFFUSE|TEX1) with point
 * sampling into a 384x216 surface.  This file handles those in one of two ways:
 *   - a web page is listening (stream.h): pass the drawing commands to the page,
 *     which replays them with WebGL.  This is the fast way.
 *   - otherwise: rasterise on the CPU and show frames through GDI.  Correct, and
 *     fine under ordinary Wine, but far too slow inside the emulator.
 *
 * Built freestanding (no C runtime): see build.sh.
 */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d9.h>

int _fltused = 1;

/* ------------------------------------------------------------------ helpers */

void *memset(void *d, int c, size_t n) { unsigned char *p = d; while (n--) *p++ = (unsigned char)c; return d; }
void *memcpy(void *d, const void *s, size_t n) {
    unsigned char *a = d; const unsigned char *b = s;
    if (!(((size_t)a | (size_t)b) & 3)) { while (n >= 4) { *(DWORD *)a = *(const DWORD *)b; a += 4; b += 4; n -= 4; } }
    while (n--) *a++ = *b++;
    return d;
}

static void logs(const char *s) {
    DWORD n = 0, w; while (s[n]) n++;
    WriteFile(GetStdHandle(STD_ERROR_HANDLE), s, n, &w, 0);
}
static void logf(const char *fmt, ...) {
    char b[512]; va_list ap; va_start(ap, fmt); wvsprintfA(b, fmt, ap); va_end(ap); logs(b);
}
static void unimpl(const char *n) { logf("d3d9shim: unimplemented %s\n", n); }
static void *zalloc(size_t n) { return HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, n); }
static void zfree(void *p) { if (p) HeapFree(GetProcessHeap(), 0, p); }

#include "stubs.h"

/* silent do-nothing methods, one per argument count */
static HRESULT WINAPI nop0(void *t) { return 0; }
static HRESULT WINAPI nop1(void *t, int a) { return 0; }
static HRESULT WINAPI nop2(void *t, int a, int b) { return 0; }
static HRESULT WINAPI nop3(void *t, int a, int b, int c) { return 0; }
static HRESULT WINAPI nop4(void *t, int a, int b, int c, int d) { return 0; }
static HRESULT WINAPI nop5(void *t, int a, int b, int c, int d, int e) { return 0; }
static HRESULT WINAPI nop6(void *t, int a, int b, int c, int d, int e, int f) { return 0; }

static int memcmp_(const void *a, const void *b, size_t n) { const unsigned char *x = a, *y = b; while (n--) if (*x++ != *y++) return 1; return 0; }
static int iceil(float f) { int i = (int)f; return (f > (float)i) ? i + 1 : i; }
static int ifloor(float f) { int i = (int)f; return (f < (float)i) ? i - 1 : i; }
static float fabsf_(float f) { return f < 0 ? -f : f; }

/* ------------------------------------------------------------------ objects */

typedef struct Tex Tex;
typedef struct Surf {
    void **vt; LONG ref; int w, h; DWORD *px; Tex *owner;
    int id;                 /* name used when talking to the page; 0 is the back buffer */
    int rt, sent, dirty;    /* is drawn into; the page has it; the game wrote pixels since */
} Surf;
struct Tex { void **vt; LONG ref; int w, h, levels; DWORD usage; Surf *lv[16]; BYTE *png; DWORD pnglen; };
typedef struct VB { void **vt; LONG ref; BYTE *data; UINT size; } VB;
typedef struct Shader { void **vt; LONG ref; int kind; } Shader;
typedef struct D3D { void **vt; LONG ref; } D3D;

typedef struct Dev {
    void **vt; LONG ref;
    D3D *d3d; HWND hwnd;
    Surf *back, *depth, *rt;
    Tex *tex0;
    VB *vb; UINT vb_off, vb_stride; DWORD fvf;
    Shader *ps, *vs;
    D3DMATRIX world, view, proj; float m[16]; int mdirty;
    D3DVIEWPORT9 vp; RECT scissor;
    DWORD rs[256];
    D3DPRESENT_PARAMETERS pp;
    DWORD t0; int frames; int quads, tris;
    HDC memdc; HBITMAP bmp; HGDIOBJ oldbmp;
    int native_w, native_h;     /* size of the game's own off-screen picture */
} Dev;

static D3D g_d3d;
static int g_next_id;
static void s_free(Surf *s);
static int g_noraster;      /* pedtest.txt bit 1: skip all drawing (times the game alone) */
static int g_nolimit;       /* pedtest.txt bit 2: do not hold the frame rate at 60 */
static int g_probe; static volatile unsigned g_sink;   /* pedtest.txt bit 8: time a fixed loop now and then */
static int g_keepwin;       /* pedtest.txt bit 16: leave the window size alone */
static int g_noblit;        /* pedtest.txt bit 4: do not copy finished frames to the window */

static Surf *surf_new(int w, int h, Tex *owner) {
    Surf *s = zalloc(sizeof *s);
    s->vt = vt_SURF; s->ref = owner ? 0 : 1; s->w = w; s->h = h; s->owner = owner; s->id = ++g_next_id;
    return s;
}

#include "png.h"

/* Pixels are made only when something here needs them: while the page draws, a
 * texture can stay a PNG and never be unpacked on the slow emulated CPU. */
static DWORD *surf_px(Surf *s) {
    if (s->px) return s->px;
    if (s->owner && s->owner->png && s == s->owner->lv[0]) {
        int iw, ih, x, y; DWORD t0 = GetTickCount(), *d = png_decode(s->owner->png, s->owner->pnglen, &iw, &ih);
        if (d && iw == s->w && ih == s->h) s->px = d;
        else if (d) {
            s->px = zalloc((size_t)s->w * s->h * 4 + 16);
            for (y = 0; y < s->h; y++) for (x = 0; x < s->w; x++) s->px[y * s->w + x] = d[(y * ih / s->h) * iw + x * iw / s->w];
            zfree(d);
        }
        logf("d3d9shim: unpacked %dx%d PNG in %d ms\n", iw, ih, (int)(GetTickCount() - t0));
    }
    if (!s->px) s->px = zalloc((size_t)s->w * s->h * 4 + 16);
    return s->px;
}

static void tex_maybe_free(Tex *t) {
    int i;
    if (t->ref > 0) return;
    for (i = 0; i < 16; i++) if (t->lv[i] && t->lv[i]->ref > 0) return;
    for (i = 0; i < 16; i++) if (t->lv[i]) { s_free(t->lv[i]); zfree(t->lv[i]->px); zfree(t->lv[i]); }
    zfree(t->png); zfree(t);
}

/* ----- IDirect3DSurface9 */
static HRESULT WINAPI surf_QI(Surf *s, REFIID iid, void **out) {
    DWORD d = *(const DWORD *)iid;
    if (d == 0x0cfbaf3a || d == 0x05eec05d || d == 0) { s->ref++; *out = s; return S_OK; }
    *out = 0; return E_NOINTERFACE;
}
static ULONG WINAPI surf_AddRef(Surf *s) { return ++s->ref; }
static ULONG WINAPI surf_Release(Surf *s) {
    LONG r = --s->ref;
    if (r <= 0) {
        if (s->owner) tex_maybe_free(s->owner);
        else { s_free(s); zfree(s->px); zfree(s); }
    }
    return r < 0 ? 0 : r;
}
static HRESULT WINAPI surf_GetDesc(Surf *s, D3DSURFACE_DESC *d) {
    memset(d, 0, sizeof *d);
    d->Format = D3DFMT_A8R8G8B8; d->Type = D3DRTYPE_SURFACE; d->Width = s->w; d->Height = s->h;
    d->Usage = (s->owner && !(s->owner->usage & D3DUSAGE_RENDERTARGET)) ? 0 : D3DUSAGE_RENDERTARGET;
    return S_OK;
}
static HRESULT WINAPI surf_LockRect(Surf *s, D3DLOCKED_RECT *lr, const RECT *r, DWORD flags) {
    lr->Pitch = s->w * 4;
    lr->pBits = surf_px(s) + (r ? r->top * s->w + r->left : 0);
    s->dirty = 1;
    return S_OK;
}

/* ----- IDirect3DTexture9 */
static Surf *tex_level(Tex *t, UINT l) {
    if (l >= 16) l = 15;
    if (!t->lv[l]) {
        int w = t->w >> l, h = t->h >> l;
        t->lv[l] = surf_new(w < 1 ? 1 : w, h < 1 ? 1 : h, t);
    }
    return t->lv[l];
}
static HRESULT WINAPI tex_QI(Tex *t, REFIID iid, void **out) {
    DWORD d = *(const DWORD *)iid;
    if (d == 0x0cfbaf3a) { *out = 0; return E_NOINTERFACE; }
    t->ref++; *out = t; return S_OK;
}
static ULONG WINAPI tex_AddRef(Tex *t) { return ++t->ref; }
static ULONG WINAPI tex_Release(Tex *t) { LONG r = --t->ref; if (r <= 0) { tex_maybe_free(t); return 0; } return r; }
static DWORD WINAPI tex_GetType(Tex *t) { return D3DRTYPE_TEXTURE; }
static DWORD WINAPI tex_GetLevelCount(Tex *t) { return t->levels; }
static HRESULT WINAPI tex_GetLevelDesc(Tex *t, UINT l, D3DSURFACE_DESC *d) {
    surf_GetDesc(tex_level(t, l), d); d->Usage = t->usage; return S_OK;
}
static HRESULT WINAPI tex_GetSurfaceLevel(Tex *t, UINT l, Surf **out) {
    Surf *s = tex_level(t, l); s->ref++; *out = s; return S_OK;
}
static HRESULT WINAPI tex_LockRect(Tex *t, UINT l, D3DLOCKED_RECT *lr, const RECT *r, DWORD flags) {
    return surf_LockRect(tex_level(t, l), lr, r, flags);
}

/* ----- IDirect3DVertexBuffer9 */
static ULONG WINAPI vb_AddRef(VB *v) { return ++v->ref; }
static ULONG WINAPI vb_Release(VB *v) { LONG r = --v->ref; if (r <= 0) { zfree(v->data); zfree(v); return 0; } return r; }
static HRESULT WINAPI vb_Lock(VB *v, UINT off, UINT size, void **out, DWORD flags) { *out = v->data + off; return S_OK; }

/* ----- shaders: opaque handles.  kind 1 = the Player 2 palette swap */
static ULONG WINAPI sh_AddRef(Shader *s) { return ++s->ref; }
static ULONG WINAPI sh_Release(Shader *s) { LONG r = --s->ref; if (r <= 0) { zfree(s); return 0; } return r; }

/* ------------------------------------------------------------ the rasteriser */

typedef struct { float x, y, u, v; DWORD c; } SV;

/* Player 2 shader (mod/swap_ps.hlsl) in C: saturated reds turn green, everything
 * else gets a green tint.  One-entry cache: sprites are runs of equal texels. */
static float frac_(float f) { return f - (float)ifloor(f); }
static float sat_(float f) { return f < 0 ? 0 : f > 1 ? 1 : f; }
static DWORD swap_px(DWORD s) {
    static DWORD last_in = 1, last_out;
    float r, g, b, mx, mn, d, h, sv, v;
    int R, G, B;
    if (s == last_in) return last_out;
    r = ((s >> 16) & 255) / 255.0f; g = ((s >> 8) & 255) / 255.0f; b = (s & 255) / 255.0f;
    mx = r > g ? (r > b ? r : b) : (g > b ? g : b);
    mn = r < g ? (r < b ? r : b) : (g < b ? g : b);
    d = mx - mn; v = mx; sv = d / (mx + 1.0e-10f);
    if (d <= 0) h = 0;
    else if (mx == r) h = frac_((g - b) / (6 * d) + 1);
    else if (mx == g) h = (b - r) / (6 * d) + 1.0f / 3;
    else h = (r - g) / (6 * d) + 2.0f / 3;
    if ((h < 1 - h ? h : 1 - h) <= 0.0389f && sv >= 0.72f && v >= 0.25f) {
        float hh = frac_(h + 0.33333f), vv = v * 0.85f, p;
        p = fabsf_(frac_(hh + 1.0f) * 6 - 3);        r = vv * (1 + (sat_(p - 1) - 1) * sv);
        p = fabsf_(frac_(hh + 2.0f / 3) * 6 - 3);    g = vv * (1 + (sat_(p - 1) - 1) * sv);
        p = fabsf_(frac_(hh + 1.0f / 3) * 6 - 3);    b = vv * (1 + (sat_(p - 1) - 1) * sv);
    } else { r *= 0.55f; b *= 0.62f; }
    R = (int)(r * 255 + 0.5f); G = (int)(g * 255 + 0.5f); B = (int)(b * 255 + 0.5f);
    last_in = s; last_out = (s & 0xff000000) | (R << 16) | (G << 8) | B;
    return last_out;
}

static DWORD modulate(DWORD s, DWORD c) {
    DWORD a = ((s >> 24) * ((c >> 24) + (c >> 31))) >> 8;
    DWORD r = (((s >> 16) & 255) * (((c >> 16) & 255) + ((c >> 23) & 1))) >> 8;
    DWORD g = (((s >> 8) & 255) * (((c >> 8) & 255) + ((c >> 15) & 1))) >> 8;
    DWORD b = ((s & 255) * ((c & 255) + ((c >> 7) & 1))) >> 8;
    return (a << 24) | (r << 16) | (g << 8) | b;
}

/* blend factor for one channel (shift = bit position of that channel) */
static DWORD factor(DWORD mode, DWORD s, DWORD d, int shift) {
    switch (mode) {
    case D3DBLEND_ZERO: return 0;
    case D3DBLEND_ONE: return 255;
    case D3DBLEND_SRCCOLOR: return (s >> shift) & 255;
    case D3DBLEND_INVSRCCOLOR: return 255 - ((s >> shift) & 255);
    case D3DBLEND_SRCALPHA: return s >> 24;
    case D3DBLEND_INVSRCALPHA: return 255 - (s >> 24);
    case D3DBLEND_DESTALPHA: return d >> 24;
    case D3DBLEND_INVDESTALPHA: return 255 - (d >> 24);
    case D3DBLEND_DESTCOLOR: return (d >> shift) & 255;
    case D3DBLEND_INVDESTCOLOR: return 255 - ((d >> shift) & 255);
    default: return 255;
    }
}
static DWORD blend_any(DWORD sb, DWORD db, DWORD s, DWORD d) {
    DWORD out = 0; int sh;
    for (sh = 0; sh < 32; sh += 8) {
        DWORD fs = factor(sb, s, d, sh), fd = factor(db, s, d, sh);
        DWORD v = (((s >> sh) & 255) * (fs + (fs >> 7)) + ((d >> sh) & 255) * (fd + (fd >> 7))) >> 8;
        out |= (v > 255 ? 255 : v) << sh;
    }
    return out;
}
static DWORD blend_normal(DWORD s, DWORD d) {         /* SRCALPHA, INVSRCALPHA */
    DWORD a = s >> 24, ia;
    a += a >> 7; ia = 256 - a;
    return ((((s & 0xff00ff) * a + (d & 0xff00ff) * ia) >> 8) & 0xff00ff) |
           (((((s >> 8) & 0xff00ff) * a + ((d >> 8) & 0xff00ff) * ia)) & 0xff00ff00);
}

/* how the current state treats a texel, decided once per draw call */
typedef struct {
    DWORD *dst; int dw, dh;             /* target */
    int cx0, cy0, cx1, cy1;             /* clip rectangle (exclusive end) */
    const DWORD *tex; int tw, th;       /* texture level 0, or none */
    int blend, normal, atest; DWORD sb, db, aref;
    int swap;
} Ctx;

static void put(const Ctx *c, DWORD *d, DWORD s) {      /* the general per-pixel path */
    if (c->swap) s = swap_px(s);
    if (c->atest && (s >> 24) <= c->aref) return;
    if (!c->blend) { *d = s; return; }
    if (c->normal) {
        DWORD a = s >> 24;
        if (a == 255) *d = s; else if (a) *d = blend_normal(s, *d);
        return;
    }
    *d = blend_any(c->sb, c->db, s, *d);
}

/* axis-aligned textured rectangle: the case nearly every sprite and tile hits */
static void rect(const Ctx *c, float fx0, float fy0, float fx1, float fy1,
                 float u0, float v0, float u1, float v1, DWORD col) {
    int x0 = iceil(fx0), x1 = iceil(fx1), y0 = iceil(fy0), y1 = iceil(fy1), x, y, n;
    int du, dv, us, vs, simple;
    if (x0 < c->cx0) x0 = c->cx0; if (x1 > c->cx1) x1 = c->cx1;
    if (y0 < c->cy0) y0 = c->cy0; if (y1 > c->cy1) y1 = c->cy1;
    n = x1 - x0;
    if (n <= 0 || y1 <= y0) return;
    if (!c->tex) {
        for (y = y0; y < y1; y++) { DWORD *d = c->dst + y * c->dw + x0; for (x = 0; x < n; x++) put(c, d + x, col); }
        return;
    }
    {   /* texel coordinate of the first covered pixel centre, 16.16 fixed point */
        float fdu = (u1 - u0) * c->tw / (fx1 - fx0), fdv = (v1 - v0) * c->th / (fy1 - fy0);
        du = (int)(fdu * 65536.0f); dv = (int)(fdv * 65536.0f);
        us = (int)((u0 * c->tw + (x0 - fx0) * fdu) * 65536.0f);
        vs = (int)((v0 * c->th + (y0 - fy0) * fdv) * 65536.0f);
    }
    simple = col == 0xffffffff && !c->swap && !c->atest && (!c->blend || c->normal);
    for (y = y0; y < y1; y++, vs += dv) {
        int ty = vs >> 16, tu = us;
        const DWORD *row; DWORD *d = c->dst + y * c->dw + x0;
        if (ty < 0) ty = 0; else if (ty >= c->th) ty = c->th - 1;
        row = c->tex + ty * c->tw;
        /* texels outside the texture clamp, as the game asks (ADDRESS = CLAMP) */
        if ((tu >> 16) < 0 || (tu >> 16) >= c->tw || ((tu + du * (n - 1)) >> 16) < 0 || ((tu + du * (n - 1)) >> 16) >= c->tw) {
            for (x = 0; x < n; x++, tu += du) {
                int tx = tu >> 16; DWORD s;
                if (tx < 0) tx = 0; else if (tx >= c->tw) tx = c->tw - 1;
                s = row[tx]; if (col != 0xffffffff) s = modulate(s, col);
                put(c, d + x, s);
            }
        } else if (simple && du == 65536) {
            const DWORD *sp = row + (tu >> 16);
            if (!c->blend) memcpy(d, sp, n * 4);
            else for (x = 0; x < n; x++) {
                DWORD s = sp[x], a = s >> 24;
                if (a == 255) d[x] = s; else if (a) d[x] = blend_normal(s, d[x]);
            }
        } else if (simple) {
            if (!c->blend) for (x = 0; x < n; x++, tu += du) d[x] = row[tu >> 16];
            else for (x = 0; x < n; x++, tu += du) {
                DWORD s = row[tu >> 16], a = s >> 24;
                if (a == 255) d[x] = s; else if (a) d[x] = blend_normal(s, d[x]);
            }
        } else {
            for (x = 0; x < n; x++, tu += du) {
                DWORD s = row[tu >> 16]; if (col != 0xffffffff) s = modulate(s, col);
                put(c, d + x, s);
            }
        }
    }
}

/* any other triangle (rotated or sheared sprites, gradients): edge functions */
static void tri(const Ctx *c, const SV *a, const SV *b, const SV *cc) {
    int X0 = (int)(a->x * 16), Y0 = (int)(a->y * 16), X1 = (int)(b->x * 16), Y1 = (int)(b->y * 16);
    int X2 = (int)(cc->x * 16), Y2 = (int)(cc->y * 16), minx, maxx, miny, maxy, x, y, b0, b1, b2, grad;
    int area = (X1 - X0) * (Y2 - Y0) - (X2 - X0) * (Y1 - Y0);
    float den, dudx, dudy, dvdx, dvdy, dcx[4], dcy[4], c0[4];
    if (!area) return;
    if (area < 0) { const SV *t = b; int ti; b = cc; cc = t; ti = X1; X1 = X2; X2 = ti; ti = Y1; Y1 = Y2; Y2 = ti; }
    minx = X0 < X1 ? X0 : X1; if (X2 < minx) minx = X2; maxx = X0 > X1 ? X0 : X1; if (X2 > maxx) maxx = X2;
    miny = Y0 < Y1 ? Y0 : Y1; if (Y2 < miny) miny = Y2; maxy = Y0 > Y1 ? Y0 : Y1; if (Y2 > maxy) maxy = Y2;
    minx = (minx + 15) >> 4; miny = (miny + 15) >> 4; maxx = (maxx >> 4) + 1; maxy = (maxy >> 4) + 1;
    if (minx < c->cx0) minx = c->cx0; if (maxx > c->cx1) maxx = c->cx1;
    if (miny < c->cy0) miny = c->cy0; if (maxy > c->cy1) maxy = c->cy1;
    if (minx >= maxx || miny >= maxy) return;
    /* top-left rule: a pixel exactly on a top or left edge belongs to the triangle */
    b0 = ((Y1 - Y0) < 0 || ((Y1 - Y0) == 0 && (X1 - X0) > 0)) ? 0 : -1;
    b1 = ((Y2 - Y1) < 0 || ((Y2 - Y1) == 0 && (X2 - X1) > 0)) ? 0 : -1;
    b2 = ((Y0 - Y2) < 0 || ((Y0 - Y2) == 0 && (X0 - X2) > 0)) ? 0 : -1;
    den = (b->x - a->x) * (cc->y - a->y) - (cc->x - a->x) * (b->y - a->y);
    if (den == 0) return;
#define GRAD(f0, f1, f2, gx, gy) \
    gx = (((f1) - (f0)) * (cc->y - a->y) - ((f2) - (f0)) * (b->y - a->y)) / den; \
    gy = (((f2) - (f0)) * (b->x - a->x) - ((f1) - (f0)) * (cc->x - a->x)) / den;
    GRAD(a->u, b->u, cc->u, dudx, dudy) GRAD(a->v, b->v, cc->v, dvdx, dvdy)
    grad = a->c != b->c || a->c != cc->c;
    if (grad) { int k; for (k = 0; k < 4; k++) {
        float f0 = (float)((a->c >> (k * 8)) & 255), f1 = (float)((b->c >> (k * 8)) & 255), f2 = (float)((cc->c >> (k * 8)) & 255);
        GRAD(f0, f1, f2, dcx[k], dcy[k]) c0[k] = f0; } }
    for (y = miny; y < maxy; y++) {
        DWORD *d = c->dst + y * c->dw;
        int py = y << 4;
        for (x = minx; x < maxx; x++) {
            int px = x << 4; DWORD s, col = a->c;
            float rx, ry;
            if ((X1 - X0) * (py - Y0) - (Y1 - Y0) * (px - X0) + b0 < 0) continue;
            if ((X2 - X1) * (py - Y1) - (Y2 - Y1) * (px - X1) + b1 < 0) continue;
            if ((X0 - X2) * (py - Y2) - (Y0 - Y2) * (px - X2) + b2 < 0) continue;
            rx = x - a->x; ry = y - a->y;
            if (grad) { int k; col = 0; for (k = 0; k < 4; k++) {
                int v = (int)(c0[k] + rx * dcx[k] + ry * dcy[k] + 0.5f); if (v < 0) v = 0; if (v > 255) v = 255; col |= (DWORD)v << (k * 8); } }
            if (c->tex) {
                int tx = ifloor((a->u + rx * dudx + ry * dudy) * c->tw), ty = ifloor((a->v + rx * dvdx + ry * dvdy) * c->th);
                if (tx < 0) tx = 0; else if (tx >= c->tw) tx = c->tw - 1;
                if (ty < 0) ty = 0; else if (ty >= c->th) ty = c->th - 1;
                s = c->tex[ty * c->tw + tx]; if (col != 0xffffffff) s = modulate(s, col);
            } else s = col;
            put(c, d + x, s);
        }
    }
}

static void matmul(float *o, const float *a, const float *b) {
    int i, j, k;
    for (i = 0; i < 4; i++) for (j = 0; j < 4; j++) { float s = 0; for (k = 0; k < 4; k++) s += a[i * 4 + k] * b[k * 4 + j]; o[i * 4 + j] = s; }
}

#include "prof.h"
static int g_prof;              /* pedtest.txt bit 32: let the page profile the game thread */
#include "stream.h"
#include "fast.h"
#include "gmaudio.h"
static int g_verify;            /* pedtest.txt bit 512: ask a verification build of the emulator to test its translated blocks */
static int g_nofast;            /* pedtest.txt bit 64: leave the engine's collision routines alone */

static void draw(Dev *d, DWORD type, const BYTE *vp, UINT stride, UINT count) {
    Ctx c; UINT i, nv; SV q[6];
    const float *m;
    if (g_noraster || !d->rt) return;
    if (g_host) { s_draw(d, type, vp, stride, count); return; }
    if ((d->fvf & 0x142) != 0x142) { static int once; if (!once) { once = 1; logf("d3d9shim: vertex format %x not drawn\n", (int)d->fvf); } return; }
    if (type != D3DPT_TRIANGLELIST && type != D3DPT_TRIANGLESTRIP && type != D3DPT_TRIANGLEFAN) {
        static int once; if (!once) { once = 1; logf("d3d9shim: primitive type %d not drawn\n", (int)type); } return;
    }
    if (d->mdirty) { float t[16]; matmul(t, &d->world.m[0][0], &d->view.m[0][0]); matmul(d->m, t, &d->proj.m[0][0]); d->mdirty = 0; }
    m = d->m;
    c.dst = surf_px(d->rt); c.dw = d->rt->w; c.dh = d->rt->h;
    c.cx0 = d->vp.X; c.cy0 = d->vp.Y; c.cx1 = d->vp.X + d->vp.Width; c.cy1 = d->vp.Y + d->vp.Height;
    if (d->rs[D3DRS_SCISSORTESTENABLE]) {
        if (d->scissor.left > c.cx0) c.cx0 = d->scissor.left; if (d->scissor.right < c.cx1) c.cx1 = d->scissor.right;
        if (d->scissor.top > c.cy0) c.cy0 = d->scissor.top; if (d->scissor.bottom < c.cy1) c.cy1 = d->scissor.bottom;
    }
    if (c.cx0 < 0) c.cx0 = 0; if (c.cy0 < 0) c.cy0 = 0; if (c.cx1 > c.dw) c.cx1 = c.dw; if (c.cy1 > c.dh) c.cy1 = c.dh;
    if (d->tex0) { Surf *s = tex_level(d->tex0, 0); if (s == d->rt) return; c.tex = surf_px(s); c.tw = s->w; c.th = s->h; }
    else { c.tex = 0; c.tw = c.th = 1; }
    c.blend = d->rs[D3DRS_ALPHABLENDENABLE] != 0;
    c.sb = d->rs[D3DRS_SRCBLEND]; c.db = d->rs[D3DRS_DESTBLEND];
    c.normal = c.sb == D3DBLEND_SRCALPHA && c.db == D3DBLEND_INVSRCALPHA;
    c.atest = d->rs[D3DRS_ALPHATESTENABLE] != 0; c.aref = d->rs[D3DRS_ALPHAREF];
    c.swap = d->ps && d->ps->kind == 1;

    nv = type == D3DPT_TRIANGLELIST ? count * 3 : count + 2;
    for (i = 0; i < nv; ) {
        UINT k, n = (type == D3DPT_TRIANGLELIST && i + 6 <= nv) ? 6 : 3, base[6];
        if (type == D3DPT_TRIANGLELIST) { for (k = 0; k < n; k++) base[k] = i + k; }
        else if (type == D3DPT_TRIANGLESTRIP) { if (i + 2 >= nv) break; base[0] = i; base[1] = i + 1; base[2] = i + 2; }
        else { if (i + 2 >= nv) break; base[0] = 0; base[1] = i + 1; base[2] = i + 2; }
        for (k = 0; k < n; k++) {
            const float *p = (const float *)(vp + base[k] * stride);
            float cx = p[0] * m[0] + p[1] * m[4] + p[2] * m[8] + m[12];
            float cy = p[0] * m[1] + p[1] * m[5] + p[2] * m[9] + m[13];
            float cw = p[0] * m[3] + p[1] * m[7] + p[2] * m[11] + m[15];
            if (cw != 1.0f && cw != 0.0f) { cx /= cw; cy /= cw; }
            q[k].x = (cx * 0.5f + 0.5f) * d->vp.Width + d->vp.X;
            q[k].y = (0.5f - cy * 0.5f) * d->vp.Height + d->vp.Y;
            q[k].c = ((const DWORD *)p)[3]; q[k].u = p[4]; q[k].v = p[5];
        }
        if (n == 6) {
            /* two triangles that make an upright rectangle with a straight texture map? */
            float x0 = q[0].x, x1 = q[0].x, y0 = q[0].y, y1 = q[0].y, uL = 0, uR = 0, vT = 0, vB = 0;
            int ok = 1, seen = 0; const float E = 0.01f;
            for (k = 1; k < 6; k++) { if (q[k].x < x0) x0 = q[k].x; if (q[k].x > x1) x1 = q[k].x; if (q[k].y < y0) y0 = q[k].y; if (q[k].y > y1) y1 = q[k].y; }
            if (x1 - x0 < E || y1 - y0 < E) ok = 0;
            for (k = 0; ok && k < 6; k++) {
                int L = q[k].x - x0 < E, R = x1 - q[k].x < E, T = q[k].y - y0 < E, B = y1 - q[k].y < E;
                if (!(L || R) || !(T || B) || q[k].c != q[0].c) { ok = 0; break; }
                if (L) { if (!(seen & 1)) { uL = q[k].u; seen |= 1; } else if (fabsf_(q[k].u - uL) > 1e-6f) ok = 0; }
                else   { if (!(seen & 2)) { uR = q[k].u; seen |= 2; } else if (fabsf_(q[k].u - uR) > 1e-6f) ok = 0; }
                if (T) { if (!(seen & 4)) { vT = q[k].v; seen |= 4; } else if (fabsf_(q[k].v - vT) > 1e-6f) ok = 0; }
                else   { if (!(seen & 8)) { vB = q[k].v; seen |= 8; } else if (fabsf_(q[k].v - vB) > 1e-6f) ok = 0; }
            }
            if (ok && seen == 15) { rect(&c, x0, y0, x1, y1, uL, vT, uR, vB, q[0].c); d->quads++; i += 6; continue; }
            n = 3;
        }
        tri(&c, &q[0], &q[1], &q[2]); d->tris++;
        i += (type == D3DPT_TRIANGLELIST) ? 3 : 1;
    }
}

/* ------------------------------------------------------------------- device */

static HRESULT WINAPI dev_QI(Dev *d, REFIID iid, void **out) {
    DWORD k = *(const DWORD *)iid;
    if (k == 0xd0223b96 || k == 0) { d->ref++; *out = d; return S_OK; }
    *out = 0; return E_NOINTERFACE;
}
static ULONG WINAPI dev_AddRef(Dev *d) { return ++d->ref; }
static ULONG WINAPI dev_Release(Dev *d) { return d->ref > 1 ? --d->ref : 1; }
static UINT WINAPI dev_GetAvailableTextureMem(Dev *d) { return 256u << 20; }
static HRESULT WINAPI dev_GetDirect3D(Dev *d, D3D **out) { g_d3d.ref++; *out = &g_d3d; return S_OK; }

static void fill_caps(D3DCAPS9 *c) {
    memset(c, 0, sizeof *c);
    c->DeviceType = D3DDEVTYPE_HAL;
    c->Caps2 = D3DCAPS2_DYNAMICTEXTURES | D3DCAPS2_FULLSCREENGAMMA | D3DCAPS2_CANAUTOGENMIPMAP;
    c->Caps3 = D3DCAPS3_ALPHA_FULLSCREEN_FLIP_OR_DISCARD | D3DCAPS3_COPY_TO_VIDMEM | D3DCAPS3_COPY_TO_SYSTEMMEM;
    c->PresentationIntervals = D3DPRESENT_INTERVAL_IMMEDIATE | D3DPRESENT_INTERVAL_ONE;
    c->DevCaps = D3DDEVCAPS_HWTRANSFORMANDLIGHT | D3DDEVCAPS_DRAWPRIMTLVERTEX | D3DDEVCAPS_HWRASTERIZATION |
                 D3DDEVCAPS_TEXTUREVIDEOMEMORY | D3DDEVCAPS_TLVERTEXVIDEOMEMORY | D3DDEVCAPS_DRAWPRIMITIVES2EX | D3DDEVCAPS_PUREDEVICE;
    c->PrimitiveMiscCaps = 0x000fffff; c->RasterCaps = 0x0fffffff;
    c->ZCmpCaps = 0xff; c->AlphaCmpCaps = 0xff; c->SrcBlendCaps = 0x1fff; c->DestBlendCaps = 0x1fff;
    c->ShadeCaps = 0x000fffff;
    c->TextureCaps = D3DPTEXTURECAPS_ALPHA | D3DPTEXTURECAPS_MIPMAP | D3DPTEXTURECAPS_PERSPECTIVE | D3DPTEXTURECAPS_PROJECTED;
    c->TextureFilterCaps = 0x03030700; c->TextureAddressCaps = 0x3f;
    c->LineCaps = 0x1f;
    c->MaxTextureWidth = c->MaxTextureHeight = 8192; c->MaxTextureRepeat = 8192; c->MaxTextureAspectRatio = 8192;
    c->MaxAnisotropy = 1; c->MaxVertexW = 1e10f;
    c->GuardBandLeft = c->GuardBandTop = -1e8f; c->GuardBandRight = c->GuardBandBottom = 1e8f;
    c->StencilCaps = 0xff; c->FVFCaps = 8 | D3DFVFCAPS_PSIZE; c->TextureOpCaps = 0x03ffffff;
    c->MaxTextureBlendStages = 8; c->MaxSimultaneousTextures = 8;
    c->VertexProcessingCaps = 0x17b; c->MaxActiveLights = 8; c->MaxUserClipPlanes = 6;
    c->MaxPointSize = 64; c->MaxPrimitiveCount = 0xfffff; c->MaxVertexIndex = 0xffffff; c->MaxStreams = 16; c->MaxStreamStride = 508;
    c->VertexShaderVersion = D3DVS_VERSION(3, 0); c->MaxVertexShaderConst = 256;
    c->PixelShaderVersion = D3DPS_VERSION(3, 0); c->PixelShader1xMaxValue = 65504.0f;
    c->NumSimultaneousRTs = 1; c->StretchRectFilterCaps = 0x03000300;
    c->DeclTypes = 0x3ff; c->MaxNpatchTessellationLevel = 1;
}
static HRESULT WINAPI dev_GetDeviceCaps(Dev *d, D3DCAPS9 *c) { fill_caps(c); return S_OK; }
static void fill_mode(D3DDISPLAYMODE *m) {
    m->Width = GetSystemMetrics(SM_CXSCREEN); m->Height = GetSystemMetrics(SM_CYSCREEN);
    m->RefreshRate = 60; m->Format = D3DFMT_X8R8G8B8;
}
static HRESULT WINAPI dev_GetDisplayMode(Dev *d, UINT sc, D3DDISPLAYMODE *m) { fill_mode(m); return S_OK; }

static void set_target(Dev *d, Surf *s) {
    d->rt = s; if (s->id) s->rt = 1;
    d->vp.X = d->vp.Y = 0; d->vp.Width = s->w; d->vp.Height = s->h; d->vp.MinZ = 0; d->vp.MaxZ = 1;
}
static void apply_pp(Dev *d, D3DPRESENT_PARAMETERS *pp) {
    RECT r; int w = pp->BackBufferWidth, h = pp->BackBufferHeight;
    if (pp->hDeviceWindow) d->hwnd = pp->hDeviceWindow;
    GetClientRect(d->hwnd, &r);
    if (!w) w = r.right; if (!h) h = r.bottom;
    if (w < 1) w = 1; if (h < 1) h = 1;
    pp->BackBufferWidth = w; pp->BackBufferHeight = h;
    if (!pp->BackBufferCount) pp->BackBufferCount = 1;
    if (!pp->BackBufferFormat) pp->BackBufferFormat = D3DFMT_X8R8G8B8;
    d->pp = *pp;
    logf("d3d9shim: back buffer %dx%d, window client %dx%d\n", w, h, (int)r.right, (int)r.bottom);
    if (!d->back) { d->back = zalloc(sizeof(Surf)); d->back->vt = vt_SURF; d->back->ref = 1; }
    if (d->back->w != w || d->back->h != h) {
        /* the back buffer is a Windows bitmap we draw into directly, so showing a frame is one BitBlt */
        BITMAPINFO bi; void *bits = 0;
        memset(&bi, 0, sizeof bi);
        bi.bmiHeader.biSize = sizeof bi.bmiHeader; bi.bmiHeader.biWidth = w; bi.bmiHeader.biHeight = -h;
        bi.bmiHeader.biPlanes = 1; bi.bmiHeader.biBitCount = 32; bi.bmiHeader.biCompression = BI_RGB;
        if (!d->memdc) d->memdc = CreateCompatibleDC(0);
        if (d->bmp) { SelectObject(d->memdc, d->oldbmp); DeleteObject(d->bmp); }
        d->bmp = CreateDIBSection(d->memdc, &bi, DIB_RGB_COLORS, &bits, 0, 0);
        d->oldbmp = SelectObject(d->memdc, d->bmp);
        d->back->px = bits; d->back->w = w; d->back->h = h; g_last.back_w = 0;
    }
    if (!d->depth) d->depth = surf_new(1, 1, 0);
    set_target(d, d->back);
    d->scissor.left = d->scissor.top = 0; d->scissor.right = w; d->scissor.bottom = h;
}
static void default_state(Dev *d) {
    static const D3DMATRIX id = {{{ 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1 }}};
    memset(d->rs, 0, sizeof d->rs);
    d->rs[D3DRS_SRCBLEND] = D3DBLEND_ONE; d->rs[D3DRS_DESTBLEND] = D3DBLEND_ZERO; d->rs[D3DRS_COLORWRITEENABLE] = 0xf;
    d->world = d->view = d->proj = id; d->mdirty = 1;
    d->tex0 = 0; d->vb = 0; d->ps = d->vs = 0; d->fvf = 0;
}
static HRESULT WINAPI dev_Reset(Dev *d, D3DPRESENT_PARAMETERS *pp) { apply_pp(d, pp); default_state(d); return S_OK; }

static LARGE_INTEGER g_qf, g_left; static double g_work, g_blit;
static double since(LARGE_INTEGER a) { LARGE_INTEGER b; QueryPerformanceCounter(&b); return (double)(b.QuadPart - a.QuadPart) * 1000.0 / (double)g_qf.QuadPart; }
static HRESULT WINAPI dev_Present(Dev *d, const RECT *src, const RECT *dst, HWND over, const void *rgn) {
    HWND w = over ? over : d->hwnd; RECT r; HDC dc; Surf *s = d->back; DWORD now; LARGE_INTEGER tb;
    if (!g_snd_on) snd_install();            /* sound through the page, once the engine's function table is there (gmaudio.h) */
    if (!g_qf.QuadPart) QueryPerformanceFrequency(&g_qf); else g_work += since(g_left);
    QueryPerformanceCounter(&tb);
    s_frame(d);
    {   /* The game looks for gamepads once, then again only when Windows says the hardware changed.
           The page counts pads coming and going (pedgl.js); pass that on as the same message. */
        static DWORD seen; DWORD n = g_ch[CH_PAGES * 1024 + 4 + 28];
        if (n != seen) { seen = n; PostMessageA(d->hwnd, 0x0219 /* WM_DEVICECHANGE */, 7 /* DBT_DEVNODES_CHANGED */, 0); logs("d3d9shim: gamepads changed; told the game\n"); }
    }
    if (g_gate && g_ch[12]) {            /* the page asks the emulator to record or print hot blocks (boxedwine/README.md) */
        f_gate(g_ch[12] == 1 ? 10 : g_ch[12] == 2 ? 11 : 13, 0); g_ch[12] = 0;
    }         /* the page draws, if one is listening */
    /* The game draws a 384x216 picture and asks for a window twice that size.  Enlarging is
     * the web page's job (it is free there, and costly here), so keep the window at the
     * picture's own size, bare, in the screen's corner. */
    if (!g_keepwin && d->native_w) {
        static int tries;
        GetClientRect(w, &r);
        if ((r.right != d->native_w || r.bottom != d->native_h) && tries < 20) {
            RECT a = { 0, 0, d->native_w, d->native_h };
            /* keep the game's own window style (it re-applies it); the frame and caption hang off-screen */
            AdjustWindowRectEx(&a, GetWindowLongA(w, GWL_STYLE), FALSE, GetWindowLongA(w, GWL_EXSTYLE));
            SetWindowPos(w, 0, a.left, a.top, a.right - a.left, a.bottom - a.top, SWP_NOZORDER);
            logf("d3d9shim: window client set to %dx%d (was %dx%d)\n", d->native_w, d->native_h, (int)r.right, (int)r.bottom);
            tries++;
        }
    }
    if (!g_noblit && !g_host) {
        dc = GetDC(w);
        GetClientRect(w, &r);
        if (r.right == s->w && r.bottom == s->h) BitBlt(dc, 0, 0, s->w, s->h, d->memdc, 0, 0, SRCCOPY);
        else { SetStretchBltMode(dc, COLORONCOLOR); StretchBlt(dc, 0, 0, r.right, r.bottom, d->memdc, 0, 0, s->w, s->h, SRCCOPY); }
        ReleaseDC(w, dc);
    }
    g_blit += since(tb);
    /* The game leaves frame pacing to the display's vertical sync: hold 60 per second here */
    if (!g_nolimit) {
        static DWORD start, n;
        DWORD due, t = GetTickCount();
        if (!start || t - start > n * 50 / 3 + 200) { start = t; n = 0; }
        due = start + ++n * 50 / 3;
        if ((int)(due - t) > 0) { g_ch[10] = 1; Sleep(due - t); g_ch[10] = 0; }
    }
    now = GetTickCount();
    if (!d->t0) d->t0 = now;
    if (++d->frames >= 120 || now - d->t0 >= 5000) {
        DWORD ms = now - d->t0; if (!ms) ms = 1;
        logf("d3d9shim: %d.%d fps; per frame: game+draw %d.%d ms, to window %d.%d ms, %d quads, %d other triangles\n",
             (int)(d->frames * 1000 / ms), (int)(d->frames * 10000 / ms % 10),
             (int)(g_work / d->frames), (int)(g_work * 10 / d->frames) % 10, (int)(g_blit / d->frames), (int)(g_blit * 10 / d->frames) % 10,
             d->quads / d->frames, d->tris / d->frames);
        g_work = g_blit = 0;
        if (g_fcheck) logf("fast: %u answers checked against the engine, %u differ\n", g_fchecked, g_fwrong);
        if (g_probe) {      /* how fast is this thread right now?  200,000 steps of integer work */
            LARGE_INTEGER a, b, f; unsigned x = 1; int j;
            QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a);
            for (j = 0; j < 200000; j++) x = x * 1664525u + 1013904223u;
            QueryPerformanceCounter(&b); g_sink = x;
            logf("d3d9shim: probe %d us\n", (int)((double)(b.QuadPart - a.QuadPart) * 1000000.0 / (double)f.QuadPart));
        }
        d->frames = 0; d->t0 = now; d->quads = d->tris = 0;
    }
    QueryPerformanceCounter(&g_left);
    return S_OK;
}
static HRESULT WINAPI dev_GetBackBuffer(Dev *d, UINT sc, UINT i, DWORD type, Surf **out) { d->back->ref++; *out = d->back; return S_OK; }

static HRESULT WINAPI dev_CreateTexture(Dev *d, UINT w, UINT h, UINT levels, DWORD usage, D3DFORMAT fmt, D3DPOOL pool, Tex **out, HANDLE *sh) {
    Tex *t = zalloc(sizeof *t);
    t->vt = vt_TEX; t->ref = 1; t->w = w; t->h = h; t->usage = usage;
    if (!levels) { UINT m = w > h ? w : h; levels = 1; while (m > 1) { m >>= 1; levels++; } }
    t->levels = levels;
    if (fmt != D3DFMT_A8R8G8B8 && fmt != D3DFMT_X8R8G8B8) logf("d3d9shim: texture format %d treated as ARGB\n", (int)fmt);
    tex_level(t, 0)->rt = (usage & D3DUSAGE_RENDERTARGET) != 0;
    if ((usage & D3DUSAGE_RENDERTARGET) && !d->native_w) { d->native_w = w; d->native_h = h; }
    *out = t; return S_OK;
}
static HRESULT WINAPI dev_CreateVertexBuffer(Dev *d, UINT len, DWORD usage, DWORD fvf, D3DPOOL pool, VB **out, HANDLE *sh) {
    VB *v = zalloc(sizeof *v); v->vt = vt_VB; v->ref = 1; v->size = len; v->data = zalloc(len + 64); *out = v; return S_OK;
}
static HRESULT WINAPI dev_CreateSurface7(Dev *d, UINT w, UINT h, D3DFORMAT fmt, DWORD a, DWORD b, BOOL c, Surf **out, HANDLE *sh) {
    *out = surf_new(w, h, 0); (*out)->rt = 1; return S_OK;      /* CreateRenderTarget / CreateDepthStencilSurface */
}
static HRESULT WINAPI dev_CreateOffscreenPlainSurface(Dev *d, UINT w, UINT h, D3DFORMAT fmt, D3DPOOL pool, Surf **out, HANDLE *sh) {
    *out = surf_new(w, h, 0); return S_OK;
}

static void blit(Surf *s, const RECT *sr, Surf *t, const RECT *tr) {
    int sx = sr ? sr->left : 0, sy = sr ? sr->top : 0, sw = sr ? sr->right - sr->left : s->w, sh = sr ? sr->bottom - sr->top : s->h;
    int tx = tr ? tr->left : 0, ty = tr ? tr->top : 0, tw = tr ? tr->right - tr->left : t->w, th = tr ? tr->bottom - tr->top : t->h, x, y;
    if (sw <= 0 || sh <= 0 || tw <= 0 || th <= 0 || g_noraster) return;
    if (tx < 0 || ty < 0 || tx + tw > t->w || ty + th > t->h || sx < 0 || sy < 0 || sx + sw > s->w || sy + sh > s->h) return;
    for (y = 0; y < th; y++) {
        const DWORD *sp = surf_px(s) + (sy + y * sh / th) * s->w + sx; DWORD *dp = surf_px(t) + (ty + y) * t->w + tx;
        if (sw == tw) memcpy(dp, sp, tw * 4);
        else for (x = 0; x < tw; x++) dp[x] = sp[x * sw / tw];
    }
}
static HRESULT WINAPI dev_StretchRect(Dev *d, Surf *s, const RECT *sr, Surf *t, const RECT *tr, DWORD filter) {
    if (g_host) s_blit(d, s, sr, t, tr); else blit(s, sr, t, tr); return S_OK;
}
static HRESULT WINAPI dev_UpdateSurface(Dev *d, Surf *s, const RECT *sr, Surf *t, const POINT *p) {
    RECT r; int w = sr ? sr->right - sr->left : s->w, h = sr ? sr->bottom - sr->top : s->h;
    r.left = p ? p->x : 0; r.top = p ? p->y : 0; r.right = r.left + w; r.bottom = r.top + h;
    blit(s, sr, t, &r); return S_OK;
}
static HRESULT WINAPI dev_UpdateTexture(Dev *d, Tex *s, Tex *t) {
    Surf *a = tex_level(s, 0), *b = tex_level(t, 0);
    if (a->w == b->w && a->h == b->h) { memcpy(surf_px(b), surf_px(a), (size_t)a->w * a->h * 4); b->dirty = 1; }
    return S_OK;
}
static HRESULT WINAPI dev_GetRenderTargetData(Dev *d, Surf *s, Surf *t) { blit(s, 0, t, 0); return S_OK; }
static void fill(Surf *s, int x0, int y0, int x1, int y1, DWORD col) {
    int x, y;
    if (x0 < 0) x0 = 0; if (y0 < 0) y0 = 0; if (x1 > s->w) x1 = s->w; if (y1 > s->h) y1 = s->h;
    for (y = y0; y < y1; y++) { DWORD *p = surf_px(s) + y * s->w; for (x = x0; x < x1; x++) p[x] = col; }
}
static HRESULT WINAPI dev_ColorFill(Dev *d, Surf *s, const RECT *r, D3DCOLOR col) {
    if (r) fill(s, r->left, r->top, r->right, r->bottom, col); else fill(s, 0, 0, s->w, s->h, col); return S_OK;
}
static HRESULT WINAPI dev_SetRenderTarget(Dev *d, DWORD i, Surf *s) { if (i == 0 && s) set_target(d, s); return S_OK; }
static HRESULT WINAPI dev_GetRenderTarget(Dev *d, DWORD i, Surf **out) { d->rt->ref++; *out = d->rt; return S_OK; }
static HRESULT WINAPI dev_GetDepthStencilSurface(Dev *d, Surf **out) { d->depth->ref++; *out = d->depth; return S_OK; }
static HRESULT WINAPI dev_Clear(Dev *d, DWORD n, const D3DRECT *r, DWORD flags, D3DCOLOR col, float z, DWORD st) {
    if (!(flags & D3DCLEAR_TARGET) || g_noraster) return S_OK;
    if (g_host) { s_clear(d, n, r, col); return S_OK; }
    if (n && r) { DWORD i; for (i = 0; i < n; i++) fill(d->rt, r[i].x1, r[i].y1, r[i].x2, r[i].y2, col); }
    else fill(d->rt, d->vp.X, d->vp.Y, d->vp.X + d->vp.Width, d->vp.Y + d->vp.Height, col);
    return S_OK;
}
static HRESULT WINAPI dev_SetTransform(Dev *d, DWORD st, const D3DMATRIX *m) {
    if (st == D3DTS_VIEW) d->view = *m; else if (st == D3DTS_PROJECTION) d->proj = *m; else if (st == D3DTS_WORLD) d->world = *m;
    d->mdirty = 1; return S_OK;
}
static HRESULT WINAPI dev_GetTransform(Dev *d, DWORD st, D3DMATRIX *m) {
    *m = st == D3DTS_VIEW ? d->view : st == D3DTS_PROJECTION ? d->proj : d->world; return S_OK;
}
static HRESULT WINAPI dev_SetViewport(Dev *d, const D3DVIEWPORT9 *v) { d->vp = *v; return S_OK; }
static HRESULT WINAPI dev_GetViewport(Dev *d, D3DVIEWPORT9 *v) { *v = d->vp; return S_OK; }
static HRESULT WINAPI dev_SetRenderState(Dev *d, DWORD st, DWORD v) { if (st < 256) d->rs[st] = v; return S_OK; }
static HRESULT WINAPI dev_GetRenderState(Dev *d, DWORD st, DWORD *v) { *v = st < 256 ? d->rs[st] : 0; return S_OK; }
static HRESULT WINAPI dev_SetTexture(Dev *d, DWORD stage, Tex *t) { if (stage == 0) d->tex0 = t; return S_OK; }
static HRESULT WINAPI dev_GetTexture(Dev *d, DWORD stage, Tex **t) { *t = stage == 0 ? d->tex0 : 0; if (*t) (*t)->ref++; return S_OK; }
static HRESULT WINAPI dev_SetScissorRect(Dev *d, const RECT *r) { d->scissor = *r; return S_OK; }
static HRESULT WINAPI dev_GetScissorRect(Dev *d, RECT *r) { *r = d->scissor; return S_OK; }
static HRESULT WINAPI dev_SetFVF(Dev *d, DWORD fvf) { d->fvf = fvf; return S_OK; }
static HRESULT WINAPI dev_SetStreamSource(Dev *d, UINT n, VB *v, UINT off, UINT stride) {
    if (n == 0) { d->vb = v; d->vb_off = off; d->vb_stride = stride; } return S_OK;
}
static HRESULT WINAPI dev_DrawPrimitive(Dev *d, DWORD type, UINT start, UINT count) {
    if (d->vb) draw(d, type, d->vb->data + d->vb_off + start * d->vb_stride, d->vb_stride, count); return S_OK;
}
static HRESULT WINAPI dev_DrawPrimitiveUP(Dev *d, DWORD type, UINT count, const void *data, UINT stride) {
    draw(d, type, data, stride, count); return S_OK;
}
/* Shaders arrive as the tiny tagged blobs our own d3dx9_43.dll "compiles" */
static HRESULT WINAPI dev_CreateShader(Dev *d, const DWORD *code, Shader **out) {
    Shader *s = zalloc(sizeof *s); s->vt = vt_PS; s->ref = 1;
    s->kind = (code && code[0] == 0x53444550) ? (int)code[1] : 0;       /* 'PEDS', kind */
    *out = s; return S_OK;
}
static HRESULT WINAPI dev_SetPixelShader(Dev *d, Shader *s) { d->ps = s; return S_OK; }
static HRESULT WINAPI dev_SetVertexShader(Dev *d, Shader *s) { d->vs = s; return S_OK; }

/* ------------------------------------------------------------------ IDirect3D9 */

static ULONG WINAPI d3d_AddRef(D3D *t) { return ++t->ref; }
static ULONG WINAPI d3d_Release(D3D *t) { return t->ref > 1 ? --t->ref : 1; }
static HRESULT WINAPI d3d_QI(D3D *t, REFIID iid, void **out) {
    DWORD k = *(const DWORD *)iid;
    if (k == 0x81bdcbca || k == 0) { t->ref++; *out = t; return S_OK; }
    *out = 0; return E_NOINTERFACE;
}
static UINT WINAPI d3d_GetAdapterCount(D3D *t) { return 1; }
static HRESULT WINAPI d3d_GetAdapterIdentifier(D3D *t, UINT a, DWORD f, D3DADAPTER_IDENTIFIER9 *id) {
    memset(id, 0, sizeof *id); lstrcpyA(id->Driver, "pedsoft.dll"); lstrcpyA(id->Description, "PlatformerEd software renderer");
    lstrcpyA(id->DeviceName, "\\\\.\\DISPLAY1"); return S_OK;
}
static UINT WINAPI d3d_GetAdapterModeCount(D3D *t, UINT a, D3DFORMAT f) { return 1; }
static HRESULT WINAPI d3d_EnumAdapterModes(D3D *t, UINT a, D3DFORMAT f, UINT i, D3DDISPLAYMODE *m) { fill_mode(m); return S_OK; }
static HRESULT WINAPI d3d_GetAdapterDisplayMode(D3D *t, UINT a, D3DDISPLAYMODE *m) { fill_mode(m); return S_OK; }
static HRESULT WINAPI d3d_CheckDeviceMultiSampleType(D3D *t, UINT a, DWORD dt, D3DFORMAT f, BOOL w, DWORD ms, DWORD *q) {
    if (q) *q = 1; return ms ? D3DERR_NOTAVAILABLE : S_OK;
}
static HRESULT WINAPI d3d_GetDeviceCaps(D3D *t, UINT a, DWORD dt, D3DCAPS9 *c) { fill_caps(c); return S_OK; }
static HMONITOR WINAPI d3d_GetAdapterMonitor(D3D *t, UINT a) { POINT p = { 0, 0 }; return MonitorFromPoint(p, MONITOR_DEFAULTTOPRIMARY); }
static HRESULT WINAPI d3d_CreateDevice(D3D *t, UINT a, DWORD dt, HWND focus, DWORD flags, D3DPRESENT_PARAMETERS *pp, Dev **out) {
    Dev *d = zalloc(sizeof *d);
    d->vt = vt_DEV; d->ref = 1; d->d3d = t; d->hwnd = focus;
    s_wait_for_page();
    if (!g_nofast) fast_install();
    if (g_verify && g_host) { unsigned a[2]; a[0] = (unsigned)g_ch; a[1] = CH_ALL * 4096; f_gate(14, a);
        logf("d3d9shim: block verification %s\n", f_gate(12, 0) == 1 ? "on" : "not available in this emulator"); }
    if (g_prof && g_host) {
        prof_modules(); prof_maps();
        g_ch[9] = (DWORD)ped_spin; g_ch[8] = 0; g_ch[11] = 1; ped_spin(&g_ch[8]);
        logf("prof: the page is sampling\n");
    }
    apply_pp(d, pp); default_state(d);
    *out = d; return S_OK;
}

static void init(void) {
    char e[8];
    {   /* timing switches for testing: a number in pedtest.txt beside the game, bits added together */
        HANDLE f = CreateFileA("pedtest.txt", GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, 0, 0); DWORD n = 0; int v = 0, i;
        memset(e, 0, sizeof e);
        if (f != INVALID_HANDLE_VALUE) { ReadFile(f, e, sizeof e - 1, &n, 0); CloseHandle(f); }
        for (i = 0; i < (int)n && e[i] >= '0' && e[i] <= '9'; i++) v = v * 10 + e[i] - '0';
        g_noraster = v & 1; g_nolimit = (v & 2) != 0; g_noblit = (v & 4) != 0; g_probe = (v & 8) != 0; g_keepwin = (v & 16) != 0; g_prof = (v & 32) != 0; g_nofast = (v & 64) != 0; g_fcheck = (v & 128) != 0; g_verify = (v & 512) != 0;
        if (v) logf("d3d9shim: test switches %d\n", v);
    }
    ch_init();
    g_d3d.vt = vt_D3D; g_d3d.ref = 1;
#define D(n, f) vt_D3D[I_D3D_##n] = (void *)f
    D(QueryInterface, d3d_QI); D(AddRef, d3d_AddRef); D(Release, d3d_Release); D(RegisterSoftwareDevice, nop1);
    D(GetAdapterCount, d3d_GetAdapterCount); D(GetAdapterIdentifier, d3d_GetAdapterIdentifier);
    D(GetAdapterModeCount, d3d_GetAdapterModeCount); D(EnumAdapterModes, d3d_EnumAdapterModes);
    D(GetAdapterDisplayMode, d3d_GetAdapterDisplayMode); D(CheckDeviceType, nop5); D(CheckDeviceFormat, nop6);
    D(CheckDeviceMultiSampleType, d3d_CheckDeviceMultiSampleType); D(CheckDepthStencilMatch, nop5);
    D(CheckDeviceFormatConversion, nop4); D(GetDeviceCaps, d3d_GetDeviceCaps); D(GetAdapterMonitor, d3d_GetAdapterMonitor);
    D(CreateDevice, d3d_CreateDevice);
#define V(n, f) vt_DEV[I_DEV_##n] = (void *)f
    V(QueryInterface, dev_QI); V(AddRef, dev_AddRef); V(Release, dev_Release); V(TestCooperativeLevel, nop0);
    V(GetAvailableTextureMem, dev_GetAvailableTextureMem); V(EvictManagedResources, nop0); V(GetDirect3D, dev_GetDirect3D);
    V(GetDeviceCaps, dev_GetDeviceCaps); V(GetDisplayMode, dev_GetDisplayMode); V(Reset, dev_Reset); V(Present, dev_Present);
    V(GetBackBuffer, dev_GetBackBuffer); V(CreateTexture, dev_CreateTexture); V(CreateVertexBuffer, dev_CreateVertexBuffer);
    V(CreateRenderTarget, dev_CreateSurface7); V(CreateDepthStencilSurface, dev_CreateSurface7);
    V(CreateOffscreenPlainSurface, dev_CreateOffscreenPlainSurface);
    V(UpdateSurface, dev_UpdateSurface); V(UpdateTexture, dev_UpdateTexture); V(GetRenderTargetData, dev_GetRenderTargetData);
    V(StretchRect, dev_StretchRect); V(ColorFill, dev_ColorFill);
    V(SetRenderTarget, dev_SetRenderTarget); V(GetRenderTarget, dev_GetRenderTarget);
    V(SetDepthStencilSurface, nop1); V(GetDepthStencilSurface, dev_GetDepthStencilSurface);
    V(BeginScene, nop0); V(EndScene, nop0); V(Clear, dev_Clear);
    V(SetTransform, dev_SetTransform); V(GetTransform, dev_GetTransform); V(SetViewport, dev_SetViewport); V(GetViewport, dev_GetViewport);
    V(SetRenderState, dev_SetRenderState); V(GetRenderState, dev_GetRenderState);
    V(SetTexture, dev_SetTexture); V(GetTexture, dev_GetTexture);
    V(SetTextureStageState, nop3); V(SetSamplerState, nop3); V(SetScissorRect, dev_SetScissorRect); V(GetScissorRect, dev_GetScissorRect);
    V(SetFVF, dev_SetFVF); V(SetStreamSource, dev_SetStreamSource);
    V(DrawPrimitive, dev_DrawPrimitive); V(DrawPrimitiveUP, dev_DrawPrimitiveUP);
    V(CreateVertexShader, dev_CreateShader); V(CreatePixelShader, dev_CreateShader);
    V(SetVertexShader, dev_SetVertexShader); V(SetPixelShader, dev_SetPixelShader);
    V(SetVertexShaderConstantF, nop3); V(SetPixelShaderConstantF, nop3);
    V(SetVertexShaderConstantB, nop3); V(SetPixelShaderConstantB, nop3); V(SetVertexShaderConstantI, nop3); V(SetPixelShaderConstantI, nop3);
    V(SetVertexDeclaration, nop1); V(SetIndices, nop1); V(SetMaterial, nop1); V(LightEnable, nop2); V(SetLight, nop2);
    V(SetGammaRamp, nop3); V(ShowCursor, nop1); V(SetClipPlane, nop2);
#define S(n, f) vt_SURF[I_SURF_##n] = (void *)f
    S(QueryInterface, surf_QI); S(AddRef, surf_AddRef); S(Release, surf_Release); S(GetDesc, surf_GetDesc);
    S(LockRect, surf_LockRect); S(UnlockRect, nop0); S(PreLoad, nop0);
#define T(n, f) vt_TEX[I_TEX_##n] = (void *)f
    T(QueryInterface, tex_QI); T(AddRef, tex_AddRef); T(Release, tex_Release); T(GetType, tex_GetType);
    T(GetLevelCount, tex_GetLevelCount); T(GetLevelDesc, tex_GetLevelDesc); T(GetSurfaceLevel, tex_GetSurfaceLevel);
    T(LockRect, tex_LockRect); T(UnlockRect, nop1); T(AddDirtyRect, nop1); T(PreLoad, nop0);
    T(GenerateMipSubLevels, nop0); T(SetAutoGenFilterType, nop1); T(SetLOD, nop1); T(SetPriority, nop1);
    vt_VB[I_VB_AddRef] = (void *)vb_AddRef; vt_VB[I_VB_Release] = (void *)vb_Release;
    vt_VB[I_VB_Lock] = (void *)vb_Lock; vt_VB[I_VB_Unlock] = (void *)nop0;
    vt_PS[I_PS_AddRef] = (void *)sh_AddRef; vt_PS[I_PS_Release] = (void *)sh_Release;
}

__declspec(dllexport) IDirect3D9 *WINAPI Direct3DCreate9(UINT sdk) {
    logs("d3d9shim: PlatformerEd software Direct3D 9 in use\n");
    g_d3d.ref++; return (IDirect3D9 *)&g_d3d;
}

BOOL WINAPI DllMainCRTStartup(HINSTANCE h, DWORD reason, LPVOID p) {
    if (reason == DLL_PROCESS_ATTACH) init();
    return TRUE;
}

/* The game insists on the Vista-era entry point.  It gets the same object: the
 * extra "Ex" methods sit after the plain ones in the table and stay stubs. */
__declspec(dllexport) HRESULT WINAPI Direct3DCreate9Ex(UINT sdk, IDirect3D9Ex **out) {
    *out = (IDirect3D9Ex *)Direct3DCreate9(sdk);
    return S_OK;
}

/* For our d3dx9_43.dll: make a texture straight from a PNG file in memory.  The PNG
 * is kept as it is; the page decodes it, or surf_px() does if we draw here. */
/* For our dsound.dll and xinput1_3.dll: the memory they share with the page (stream.h).
 * 0 the control page, 1 the gamepad page, 2 the first page of the sound ring. */
__declspec(dllexport) void *WINAPI PedShared(int what) {
    ch_init();
    return (BYTE *)g_ch + (what == 1 ? CH_PAGES : what == 2 ? CH_PAGES + 1 : 0) * 4096;
}
__declspec(dllexport) int WINAPI PedPngSize(const void *data, UINT size, int *w, int *h) { return png_size(data, size, w, h); }
__declspec(dllexport) HRESULT WINAPI PedTextureFromPng(Dev *d, const void *data, UINT size, UINT w, UINT h, Tex **out) {
    int iw, ih; Tex *t;
    *out = 0;
    if (!png_size(data, size, &iw, &ih)) return D3DERR_INVALIDCALL;
    if (w == 0 || w >= (UINT)-2) w = iw;
    if (h == 0 || h >= (UINT)-2) h = ih;
    dev_CreateTexture(d, w, h, 1, 0, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, &t, 0);
    t->png = zalloc(size); memcpy(t->png, data, size); t->pnglen = size;
    logf("d3d9shim: texture %dx%d from a %d byte PNG\n", (int)w, (int)h, (int)size);
    *out = t; return S_OK;
}
