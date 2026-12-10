/* png.h - a small inflate and PNG reader (8/16-bit, all colour types, not interlaced).
 * Included by d3d9.c; needs zalloc, zfree, logf, memcpy and memset from the includer. */
/* ------------------------------------------------------------------ inflate */

typedef struct { const BYTE *in, *end; DWORD bits; int nb; BYTE *out; DWORD op, cap; int err; } Inf;
typedef struct { unsigned short count[16], sym[288], fast[512]; } Huff;

static void refill(Inf *s) { while (s->nb <= 24 && s->in < s->end) { s->bits |= (DWORD)*s->in++ << s->nb; s->nb += 8; } }
static DWORD getbits(Inf *s, int n) {
    DWORD v; if (!n) return 0; refill(s); v = s->bits & ((1u << n) - 1); s->bits >>= n; s->nb -= n; return v;
}
static void build(Huff *h, const BYTE *len, int n) {
    unsigned short offs[16], next[16]; int i, code = 0;
    memset(h, 0, sizeof *h);
    for (i = 0; i < n; i++) h->count[len[i]]++;
    h->count[0] = 0; offs[1] = 0;
    for (i = 1; i < 15; i++) offs[i + 1] = offs[i] + h->count[i];
    for (i = 0; i < n; i++) if (len[i]) h->sym[offs[len[i]]++] = (unsigned short)i;
    for (i = 1; i < 16; i++) { code = (code + h->count[i - 1]) << 1; next[i] = (unsigned short)code; }
    for (i = 0; i < n; i++) {
        int l = len[i], c, r = 0, k;
        if (!l || l > 9) continue;
        c = next[l]++;
        for (k = 0; k < l; k++) r |= ((c >> k) & 1) << (l - 1 - k);     /* codes are stored MSB first */
        for (; r < 512; r += 1 << l) h->fast[r] = (unsigned short)((i << 4) | l);
    }
}
static int decode(Inf *s, const Huff *h) {
    int code = 0, first = 0, index = 0, len; DWORD e, b;
    refill(s);
    e = h->fast[s->bits & 511];
    if (e) { s->bits >>= (e & 15); s->nb -= (e & 15); return e >> 4; }
    b = s->bits;
    for (len = 1; len <= 15; len++) {
        int count;
        code |= b & 1; b >>= 1;
        count = h->count[len];
        if (code - count < first) { s->bits >>= len; s->nb -= len; return h->sym[index + (code - first)]; }
        index += count; first += count; first <<= 1; code <<= 1;
    }
    s->err = 1; return 0;
}
static int inflate_(const BYTE *in, DWORD n, BYTE *out, DWORD cap) {
    static const unsigned short lbase[29] = { 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258 };
    static const BYTE lext[29] = { 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0 };
    static const unsigned short dbase[30] = { 1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577 };
    static const BYTE dext[30] = { 0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13 };
    static const BYTE order[19] = { 16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15 };
    static Huff hl, hd; Inf s; int last;
    memset(&s, 0, sizeof s); s.in = in; s.end = in + n; s.out = out; s.cap = cap;
    do {
        int type; BYTE len[320];
        last = getbits(&s, 1); type = getbits(&s, 2);
        if (type == 0) {
            DWORD l;
            s.bits >>= s.nb & 7; s.nb -= s.nb & 7;
            l = getbits(&s, 16); getbits(&s, 16);
            while (l--) { if (s.op >= s.cap) return -1; s.out[s.op++] = (BYTE)getbits(&s, 8); }
            continue;
        }
        if (type == 1) {
            int i; for (i = 0; i < 144; i++) len[i] = 8; for (; i < 256; i++) len[i] = 9; for (; i < 280; i++) len[i] = 7; for (; i < 288; i++) len[i] = 8;
            build(&hl, len, 288); for (i = 0; i < 30; i++) len[i] = 5; build(&hd, len, 30);
        } else if (type == 2) {
            int nl = getbits(&s, 5) + 257, nd = getbits(&s, 5) + 1, nc = getbits(&s, 4) + 4, i; BYTE cl[19];
            memset(cl, 0, sizeof cl);
            for (i = 0; i < nc; i++) cl[order[i]] = (BYTE)getbits(&s, 3);
            build(&hl, cl, 19);
            for (i = 0; i < nl + nd; ) {
                int sym = decode(&s, &hl), rep, v = 0;
                if (sym < 16) { len[i++] = (BYTE)sym; continue; }
                if (sym == 16) { if (!i) return -1; v = len[i - 1]; rep = 3 + getbits(&s, 2); }
                else if (sym == 17) rep = 3 + getbits(&s, 3); else rep = 11 + getbits(&s, 7);
                if (i + rep > nl + nd) return -1;
                while (rep--) len[i++] = (BYTE)v;
            }
            build(&hd, len + nl, nd); build(&hl, len, nl);
        } else return -1;
        for (;;) {
            int sym = decode(&s, &hl);
            if (s.err) return -1;
            if (sym < 256) { if (s.op >= s.cap) return -1; s.out[s.op++] = (BYTE)sym; continue; }
            if (sym == 256) break;
            {
                DWORD l, dist; int ds; BYTE *p;
                sym -= 257; if (sym >= 29) return -1;
                l = lbase[sym] + getbits(&s, lext[sym]);
                ds = decode(&s, &hd); if (ds >= 30) return -1;
                dist = dbase[ds] + getbits(&s, dext[ds]);
                if (dist > s.op || s.op + l > s.cap) return -1;
                p = s.out + s.op; s.op += l;
                while (l--) { *p = *(p - dist); p++; }
            }
        }
    } while (!last);
    return (int)s.op;
}

/* ---------------------------------------------------------------------- PNG */

static DWORD be32(const BYTE *p) { return (p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]; }
static int png_size(const BYTE *d, DWORD n, int *w, int *h) {
    if (n < 33 || be32(d) != 0x89504e47 || be32(d + 12) != 0x49484452) return 0;
    *w = be32(d + 16); *h = be32(d + 20); return 1;
}
/* returns ARGB pixels (caller frees) */
static DWORD *png_decode(const BYTE *d, DWORD n, int *pw, int *ph) {
    int w, h, depth, ct, chan, bpp, rb, x, y, npal = 0, ntr = 0; DWORD pos = 8, zn = 0, rawn;
    const BYTE *pal = 0, *trns = 0; BYTE *z, *raw, *prev = 0; DWORD *out;
    if (!png_size(d, n, &w, &h)) return 0;
    depth = d[24]; ct = d[25];
    if (d[28]) { logf("d3dx9shim: interlaced PNG not supported\n"); return 0; }
    chan = ct == 0 ? 1 : ct == 2 ? 3 : ct == 3 ? 1 : ct == 4 ? 2 : 4;
    bpp = (chan * depth + 7) / 8; rb = (w * chan * depth + 7) / 8;
    z = zalloc(n);
    while (pos + 12 <= n) {
        DWORD len = be32(d + pos), type = be32(d + pos + 4);
        if (pos + 12 + len > n) break;
        if (type == 0x49444154) { memcpy(z + zn, d + pos + 8, len); zn += len; }
        else if (type == 0x504c5445) { pal = d + pos + 8; npal = len / 3; }
        else if (type == 0x74524e53) { trns = d + pos + 8; ntr = len; }
        else if (type == 0x49454e44) break;
        pos += 12 + len;
    }
    rawn = (DWORD)h * (rb + 1);
    raw = zalloc(rawn + 8);
    if (zn < 2 || inflate_(z + 2, zn - 2, raw, rawn) != (int)rawn) { logf("d3dx9shim: PNG inflate failed\n"); zfree(z); zfree(raw); return 0; }
    zfree(z);
    out = zalloc((size_t)w * h * 4 + 16);
    for (y = 0; y < h; y++) {
        BYTE *r = raw + y * (rb + 1), f = *r++; DWORD *o = out + y * w;
        switch (f) {
        case 1: for (x = bpp; x < rb; x++) r[x] += r[x - bpp]; break;
        case 2: if (prev) for (x = 0; x < rb; x++) r[x] += prev[x]; break;
        case 3: for (x = 0; x < rb; x++) r[x] += (BYTE)(((x >= bpp ? r[x - bpp] : 0) + (prev ? prev[x] : 0)) >> 1); break;
        case 4: for (x = 0; x < rb; x++) {
                int a = x >= bpp ? r[x - bpp] : 0, b = prev ? prev[x] : 0, c = (prev && x >= bpp) ? prev[x - bpp] : 0;
                int p = a + b - c, pa = p > a ? p - a : a - p, pb = p > b ? p - b : b - p, pc = p > c ? p - c : c - p;
                r[x] += (BYTE)((pa <= pb && pa <= pc) ? a : (pb <= pc) ? b : c);
            } break;
        }
        prev = r;
        if (ct == 6 && depth == 8) for (x = 0; x < w; x++, r += 4) o[x] = (r[3] << 24) | (r[0] << 16) | (r[1] << 8) | r[2];
        else if (ct == 2 && depth == 8) for (x = 0; x < w; x++, r += 3) o[x] = 0xff000000 | (r[0] << 16) | (r[1] << 8) | r[2];
        else for (x = 0; x < w; x++) {
            int v[4], k, step = depth / 8;
            for (k = 0; k < chan; k++) {
                if (depth >= 8) v[k] = r[(x * chan + k) * step];
                else { int bit = x * depth; v[k] = (r[bit >> 3] >> (8 - depth - (bit & 7))) & ((1 << depth) - 1); if (ct == 0) v[k] = v[k] * 255 / ((1 << depth) - 1); }
            }
            if (ct == 3) { int i = v[0]; o[x] = i < npal ? ((DWORD)(i < ntr ? trns[i] : 255) << 24) | (pal[i * 3] << 16) | (pal[i * 3 + 1] << 8) | pal[i * 3 + 2] : 0; }
            else if (ct == 0) o[x] = 0xff000000 | (v[0] * 0x010101);
            else if (ct == 4) o[x] = ((DWORD)v[1] << 24) | (v[0] * 0x010101);
            else if (ct == 2) o[x] = 0xff000000 | (v[0] << 16) | (v[1] << 8) | v[2];
            else o[x] = ((DWORD)v[3] << 24) | (v[0] << 16) | (v[1] << 8) | v[2];
        }
    }
    zfree(raw);
    *pw = w; *ph = h; return out;
}

