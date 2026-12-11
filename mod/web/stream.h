/* stream.h - instead of drawing here, tell the web page what to draw.
 *
 * Pixels are about a hundred times dearer inside the emulator than outside it,
 * while the page has a real GPU.  So when a page is listening, every Direct3D
 * call that would touch pixels becomes a small command in a ring buffer, and
 * the page's JavaScript (pedgl.js) replays the commands with WebGL.
 *
 * The ring is plain memory.  The emulator keeps this program's memory inside
 * its own WebAssembly heap, which the page can read and write, so no change to
 * the emulator is needed.  Each 4 KB page of the ring starts with a 16-byte
 * label (magic, magic, index, count) because the emulator may scatter our pages
 * anywhere in its heap; the page finds them by searching for the magic.
 *
 * Page 0 is the control page (words, after the label):
 *   [4] bytes written so far (we count)     [5] bytes read so far (the page counts)
 *   [6] 1 once the page is listening        [7] ring size in bytes
 * Pages 1.. hold the ring, 4080 bytes each.  A command is: opcode, payload
 * length in bytes (a multiple of 4), payload.  Included by d3d9.c.
 *
 * After the ring come pages our other DLLs share with the page (they ask for
 * them through PedShared(), so the page finds everything in one search):
 *   one gamepad page, written by the page and read by xinput1_3.dll;
 *   a ring of sound, written by dsound.dll and played by the page.
 *   [13] index of the gamepad page   [14] index of the first sound page
 *   [15] sound ring size in bytes    [16] sound bytes written so far
 *   [17] sample rate, 0 until the game opens the sound device
 *   [18] channels                    [19] bits per sample, +256 for floating point
 */
#define CH_PAGES 257
#define CH_SND_PAGES 64
#define CH_ALL (CH_PAGES + 1 + CH_SND_PAGES)
#define CH_PAY 4080
#define CH_RING ((CH_PAGES - 1) * CH_PAY)
enum { OP_BACKBUF = 1, OP_RT, OP_PNG, OP_DATA, OP_FREE, OP_TARGET, OP_VIEWPORT, OP_STATE, OP_MATRIX, OP_DRAW, OP_CLEAR, OP_BLIT, OP_PRESENT, OP_SOUND };

static volatile DWORD *g_ch;
static DWORD g_w, g_pos;        /* bytes written in all; where the next byte goes in the ring */
static int g_host;              /* a page is listening and drawing */
static struct { int target, back_w, back_h, have_vp, have_st, have_m; D3DVIEWPORT9 vp; DWORD st[12]; float m[16]; } g_last;

static void ch_init(void) {
    int i;
    volatile DWORD *c;
    if (g_ch) return;
    c = VirtualAlloc(0, CH_ALL * 4096, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    c[7] = CH_RING; c[13] = CH_PAGES; c[14] = CH_PAGES + 1; c[15] = CH_SND_PAGES * CH_PAY;
    for (i = 0; i < CH_ALL; i++) { volatile DWORD *q = c + i * 1024; q[2] = i; q[3] = CH_ALL; q[1] = 0x214e4148; q[0] = 0x43444550; }
    g_ch = c;
}

static void ch_write(const void *src, DWORD n) {
    const BYTE *p = src; DWORD waited = 0;
    while (n && g_host) {
        DWORD space = CH_RING - (g_w - g_ch[5]), off, chunk;
        if (!space) {       /* ring full: the page has to catch up */
            Sleep(1);
            if (++waited > 5000) { g_host = 0; g_ch[6] = 0; logf("d3d9shim: the page stopped reading; drawing here again\n"); }
            continue;
        }
        off = g_pos % CH_PAY; chunk = CH_PAY - off;
        if (chunk > n) chunk = n; if (chunk > space) chunk = space;
        memcpy((BYTE *)g_ch + (1 + g_pos / CH_PAY) * 4096 + 16 + off, p, chunk);
        p += chunk; n -= chunk; g_w += chunk; g_pos += chunk; if (g_pos >= CH_RING) g_pos -= CH_RING;
        g_ch[4] = g_w; waited = 0;
    }
}
static void ch_cmd(DWORD op, const void *payload, DWORD len) {
    DWORD h[2]; h[0] = op; h[1] = len; ch_write(h, 8); if (len) ch_write(payload, len);
}

/* make sure the page has this texture or drawing surface */
static void s_define(Surf *s) {
    DWORD a[4], h[2], pad = 0;
    if (!s->id || (s->sent && !(s->dirty && !s->rt))) return;
    a[0] = s->id; a[1] = s->w; a[2] = s->h;
    if (s->rt) ch_cmd(OP_RT, a, 12);
    else if (s->owner && s->owner->png && !s->dirty && s == s->owner->lv[0]) {
        DWORD n = s->owner->pnglen;                         /* the page decodes PNGs far faster than we can */
        a[3] = n; h[0] = OP_PNG; h[1] = 16 + ((n + 3) & ~3u);
        ch_write(h, 8); ch_write(a, 16); ch_write(s->owner->png, n); ch_write(&pad, ((n + 3) & ~3u) - n);
    } else {
        h[0] = OP_DATA; h[1] = 12 + (DWORD)s->w * s->h * 4;
        ch_write(h, 8); ch_write(a, 12); ch_write(surf_px(s), (DWORD)s->w * s->h * 4);
    }
    s->sent = 1; s->dirty = 0;
}
static void s_free(Surf *s) { DWORD a = s->id; if (g_host && s->sent) ch_cmd(OP_FREE, &a, 4); }

/* where drawing goes, and which part of it */
static void s_target(Dev *d) {
    Surf *t = d->rt;
    if (t->id) { t->rt = 1; s_define(t); }
    else if (g_last.back_w != t->w || g_last.back_h != t->h) {
        DWORD a[2]; a[0] = t->w; a[1] = t->h; ch_cmd(OP_BACKBUF, a, 8); g_last.back_w = t->w; g_last.back_h = t->h; g_last.target = -1;
    }
    if (g_last.target != t->id) { DWORD a = t->id; ch_cmd(OP_TARGET, &a, 4); g_last.target = t->id; g_last.have_vp = 0; }
    if (!g_last.have_vp || memcmp_(&g_last.vp, &d->vp, 16)) {
        DWORD a[4]; a[0] = d->vp.X; a[1] = d->vp.Y; a[2] = d->vp.Width; a[3] = d->vp.Height;
        ch_cmd(OP_VIEWPORT, a, 16); g_last.vp = d->vp; g_last.have_vp = 1;
    }
}

static void s_draw(Dev *d, DWORD type, const BYTE *vp, UINT stride, UINT count) {
    DWORD st[12], h[2], nv, i; Surf *ts = d->tex0 ? tex_level(d->tex0, 0) : 0;
    if ((d->fvf & 0x142) != 0x142 || !count) return;
    if (type != D3DPT_TRIANGLELIST && type != D3DPT_TRIANGLESTRIP && type != D3DPT_TRIANGLEFAN) return;
    if (ts == d->rt) return;
    s_target(d);
    if (ts) s_define(ts);
    st[0] = d->rs[D3DRS_ALPHABLENDENABLE] != 0; st[1] = d->rs[D3DRS_SRCBLEND]; st[2] = d->rs[D3DRS_DESTBLEND];
    st[3] = d->rs[D3DRS_ALPHATESTENABLE] != 0; st[4] = d->rs[D3DRS_ALPHAREF];
    st[5] = d->ps ? d->ps->kind : 0; st[6] = ts ? ts->id : 0xffffffff;
    st[7] = d->rs[D3DRS_SCISSORTESTENABLE] != 0;
    st[8] = d->scissor.left; st[9] = d->scissor.top; st[10] = d->scissor.right; st[11] = d->scissor.bottom;
    if (!g_last.have_st || memcmp_(st, g_last.st, sizeof st)) { ch_cmd(OP_STATE, st, sizeof st); memcpy(g_last.st, st, sizeof st); g_last.have_st = 1; }
    if (d->mdirty) { float t[16]; matmul(t, &d->world.m[0][0], &d->view.m[0][0]); matmul(d->m, t, &d->proj.m[0][0]); d->mdirty = 0; }
    if (!g_last.have_m || memcmp_(d->m, g_last.m, 64)) { ch_cmd(OP_MATRIX, d->m, 64); memcpy(g_last.m, d->m, 64); g_last.have_m = 1; }
    nv = count * 3;
    h[0] = OP_DRAW; h[1] = 4 + nv * 24;
    ch_write(h, 8); ch_write(&nv, 4);
    if (type == D3DPT_TRIANGLELIST && stride == 24) ch_write(vp, nv * 24);
    else for (i = 0; i < count; i++) {      /* strips, fans and odd strides: one triangle at a time */
        UINT k[3], j;
        if (type == D3DPT_TRIANGLELIST) { k[0] = i * 3; k[1] = i * 3 + 1; k[2] = i * 3 + 2; }
        else if (type == D3DPT_TRIANGLESTRIP) { k[0] = i; k[1] = i + 1; k[2] = i + 2; }
        else { k[0] = 0; k[1] = i + 1; k[2] = i + 2; }
        for (j = 0; j < 3; j++) ch_write(vp + k[j] * stride, 24);
    }
    d->quads += count / 2;
}

static void s_clear(Dev *d, DWORD n, const D3DRECT *r, D3DCOLOR col) {
    DWORD a[5], i;
    s_target(d);
    a[0] = col;
    if (n && r) for (i = 0; i < n; i++) { a[1] = r[i].x1; a[2] = r[i].y1; a[3] = r[i].x2; a[4] = r[i].y2; ch_cmd(OP_CLEAR, a, 20); }
    else { a[1] = d->vp.X; a[2] = d->vp.Y; a[3] = d->vp.X + d->vp.Width; a[4] = d->vp.Y + d->vp.Height; ch_cmd(OP_CLEAR, a, 20); }
}

static void s_blit(Dev *d, Surf *s, const RECT *sr, Surf *t, const RECT *tr) {
    DWORD a[10];
    if (s->id) s_define(s);
    if (t->id) { t->rt = 1; s_define(t); }
    a[0] = s->id; a[1] = sr ? sr->left : 0; a[2] = sr ? sr->top : 0; a[3] = sr ? sr->right - sr->left : s->w; a[4] = sr ? sr->bottom - sr->top : s->h;
    a[5] = t->id; a[6] = tr ? tr->left : 0; a[7] = tr ? tr->top : 0; a[8] = tr ? tr->right - tr->left : t->w; a[9] = tr ? tr->bottom - tr->top : t->h;
    ch_cmd(OP_BLIT, a, 40);
}

/* called at each Present: notice a page arriving, end the frame, let the page catch up */
static void s_frame(Dev *d) {
    if (!g_host && g_ch[6] && !g_noraster) {
        g_host = 1; g_w = g_ch[4]; memset(&g_last, 0, sizeof g_last); g_last.target = -1;
        logf("d3d9shim: a page is listening; it draws from now on\n");
        return;                              /* this frame was drawn here; the next goes to the page */
    }
    if (g_host) {
        DWORD a[2], waited = 0;
        s_target(d);                         /* in case the frame drew nothing */
        a[0] = d->back->w; a[1] = d->back->h; ch_cmd(OP_PRESENT, a, 8);
        {   /* the page draws while the game works on the next frame; only hold the game if the page
               has not even finished the frame before this one */
            static DWORD prev_end;
            if ((int)(g_ch[5] - prev_end) < 0) {
                g_ch[10] = 1; while (g_host && (int)(g_ch[5] - prev_end) < 0 && waited++ < 250) Sleep(1); g_ch[10] = 0;
            }
            prev_end = g_w;
        }
    }
}

/* pedweb.txt beside the game says a page will draw: wait for it rather than start
 * unpacking textures here (minutes of emulated work the page does in a blink) */
static void s_wait_for_page(void) {
    int i;
    if (GetFileAttributesA("pedweb.txt") == INVALID_FILE_ATTRIBUTES) return;
    for (i = 0; i < 3000 && !g_ch[6]; i++) Sleep(10);
    if (g_ch[6]) { g_host = 1; g_w = g_ch[4]; memset(&g_last, 0, sizeof g_last); g_last.target = -1; logf("d3d9shim: a page is listening; it draws\n"); }
    else logf("d3d9shim: no page answered; drawing here\n");
}
