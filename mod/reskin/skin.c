/* Skin import: lets a player's own copy of the original game supply the look and sound.
 *
 * PlatformerEd.exe ships with only its own art and audio.  If the player drops a v1.4
 * "Mario Editor.exe" onto PlatformerEd.exe (Windows passes its path as the first argument),
 * this code - which runs once, after the UPX stub has unpacked the game and before the game
 * starts - reads that file, unpacks ITS image into a scratch buffer and copies exactly the byte
 * ranges that mod/reskin/pack.py replaced (texture pages, texture rectangles, sounds, title,
 * names) over the ones in memory.  The path is remembered in "skin.txt" next to the exe, so
 * later plain starts use it again; delete skin.txt to return to the built-in look.
 * Anything that is not a v1.4 exe is ignored and the game starts as usual.
 *
 * Built by pack.py (clang, freestanding, fixed address); the -D values come from there.
 */
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32;

/* ------------------------------------------------------------------ LZMA (lc=3 lp=0 pb=2) */
typedef struct { const u8 *buf, *lim; u32 range, code; int bad; } RC;
static inline void rc_norm(RC *r) {
    if (r->range < (1u << 24)) {
        if (r->buf >= r->lim) { r->bad = 1; r->range <<= 8; r->code <<= 8; return; }
        r->range <<= 8; r->code = (r->code << 8) | *r->buf++;
    }
}
static int rc_bit(RC *r, u16 *p) {
    rc_norm(r);
    u32 bound = (r->range >> 11) * *p;
    if (r->code < bound) { r->range = bound; *p += (2048 - *p) >> 5; return 0; }
    r->range -= bound; r->code -= bound; *p -= *p >> 5; return 1;
}
static u32 rc_tree(RC *r, u16 *p, int n) { u32 m = 1; for (int i = 0; i < n; i++) m = (m << 1) | rc_bit(r, p + m); return m - (1u << n); }
static u32 rc_rtree(RC *r, u16 *p, int n) { u32 m = 1, s = 0; for (int i = 0; i < n; i++) { u32 b = rc_bit(r, p + m); m = (m << 1) | b; s |= b << i; } return s; }
static u32 rc_direct(RC *r, int n) {
    u32 v = 0;
    while (n--) { rc_norm(r); r->range >>= 1; r->code -= r->range; u32 t = 0 - (r->code >> 31); r->code += r->range & t; v = (v << 1) + (t + 1); }
    return v;
}
enum { IsMatch = 0, IsRep = 192, IsRepG0 = 204, IsRepG1 = 216, IsRepG2 = 228, IsRep0Long = 240, PosSlot = 432,
       SpecPos = 688, Align = 802, LenCoder = 818, RepLenCoder = 1332, Literal = 1846, NPROBS = 1846 + (0x300 << 3) };
static u32 len_decode(RC *r, u16 *p, u32 ps) {
    if (!rc_bit(r, p)) return rc_tree(r, p + 2 + (ps << 3), 3);
    if (!rc_bit(r, p + 1)) return 8 + rc_tree(r, p + 130 + (ps << 3), 3);
    return 16 + rc_tree(r, p + 258, 8);
}
/* returns the number of bytes produced (== out_len on success) */
u32 lzma_decode(const u8 *in, u32 in_len, u8 *out, u32 out_len, u16 *probs) {
    RC r = { in, in + in_len, 0xffffffffu, 0, 0 };
    for (int i = 0; i < NPROBS; i++) probs[i] = 1024;
    for (int i = 0; i < 5; i++) r.code = (r.code << 8) | *r.buf++;
    u32 state = 0, rep0 = 1, rep1 = 1, rep2 = 1, rep3 = 1, pos = 0; u8 prev = 0;
    while (pos < out_len && !r.bad) {
        u32 ps = pos & 3;
        if (!rc_bit(&r, probs + IsMatch + (state << 4) + ps)) {
            u16 *p = probs + Literal + 0x300 * (prev >> 5); u32 sym = 1;
            if (state >= 7) {
                u32 mb = out[pos - rep0];
                do { u32 mbit = (mb >> 7) & 1; mb <<= 1; u32 b = rc_bit(&r, p + 0x100 + (mbit << 8) + sym); sym = (sym << 1) | b; if (mbit != b) break; } while (sym < 0x100);
            }
            while (sym < 0x100) sym = (sym << 1) | rc_bit(&r, p + sym);
            prev = (u8)sym; out[pos++] = prev;
            state = state < 4 ? 0 : state < 10 ? state - 3 : state - 6;
            continue;
        }
        u32 len;
        if (rc_bit(&r, probs + IsRep + state)) {
            if (!rc_bit(&r, probs + IsRepG0 + state)) {
                if (!rc_bit(&r, probs + IsRep0Long + (state << 4) + ps)) {
                    if (rep0 > pos) return pos;
                    state = state < 7 ? 9 : 11; prev = out[pos - rep0]; out[pos++] = prev; continue;
                }
            } else {
                u32 d;
                if (!rc_bit(&r, probs + IsRepG1 + state)) d = rep1;
                else { if (!rc_bit(&r, probs + IsRepG2 + state)) d = rep2; else { d = rep3; rep3 = rep2; } rep2 = rep1; }
                rep1 = rep0; rep0 = d;
            }
            len = len_decode(&r, probs + RepLenCoder, ps); state = state < 7 ? 8 : 11;
        } else {
            rep3 = rep2; rep2 = rep1; rep1 = rep0; state = state < 7 ? 7 : 10;
            len = len_decode(&r, probs + LenCoder, ps);
            u32 slot = rc_tree(&r, probs + PosSlot + ((len < 4 ? len : 3) << 6), 6);
            if (slot >= 4) {
                int nd = (slot >> 1) - 1; rep0 = (2 | (slot & 1)) << nd;
                if (slot < 14) rep0 += rc_rtree(&r, probs + SpecPos + rep0 - slot - 1, nd);
                else { rep0 += rc_direct(&r, nd - 4) << 4; rep0 += rc_rtree(&r, probs + Align, 4); }
            } else rep0 = slot;
            if (++rep0 == 0) break;                         /* end marker */
        }
        len += 2;
        if (rep0 > pos) return pos;
        while (len-- && pos < out_len) { prev = out[pos - rep0]; out[pos++] = prev; }
    }
    return r.bad ? 0 : pos;
}

#ifndef SKIN_TEST
/* ------------------------------------------------------------------ Windows side */
#define W(x) __attribute__((stdcall)) x
typedef void *HANDLE;
#define IAT(type, addr) (*(type volatile *)(addr))
typedef u16 *(W(*f_cmdline))(void);
typedef HANDLE (W(*f_create))(const u16 *, u32, u32, void *, u32, u32, HANDLE);
typedef int (W(*f_rw))(HANDLE, void *, u32, u32 *, void *);
typedef int (W(*f_close))(HANDLE);
typedef u32 (W(*f_modname))(void *, u16 *, u32);
typedef void *(W(*f_modhandle))(const u16 *);
typedef void *(W(*f_getproc))(void *, const char *);
typedef void *(W(*f_valloc))(void *, u32, u32, u32);
typedef int (W(*f_vfree))(void *, u32, u32);
typedef u32 (W(*f_fsize))(HANDLE, u32 *);
typedef int (W(*f_setcwd))(const u16 *);

extern const u32 g_ranges[];      /* {offset in the unpacked payload, length} ..., {0, 0}  (ranges.c, generated) */
int g_vanilla;                    /* 1 once a vanilla skin is in place */

static HANDLE open_file(const u16 *path, int write) {
    return IAT(f_create, A_CreateFileW)(path, write ? 0x40000000u : 0x80000000u, 1, 0, write ? 2 : 3, 0x80, 0);
}
static int wlen(const u16 *s) { int n = 0; while (s[n]) n++; return n; }

static int try_skin(const u16 *path, void *k32) {
    f_valloc valloc = (f_valloc)IAT(f_getproc, A_GetProcAddress)(k32, "VirtualAlloc");
    f_vfree vfree = (f_vfree)IAT(f_getproc, A_GetProcAddress)(k32, "VirtualFree");
    f_fsize fsize = (f_fsize)IAT(f_getproc, A_GetProcAddress)(k32, "GetFileSize");
    if (!valloc || !vfree || !fsize) return 0;
    HANDLE h = open_file(path, 0);
    if (h == (HANDLE)-1) return 0;
    int ok = 0; u32 n = fsize(h, 0), got = 0;
    u8 *file = 0, *img = 0; u16 *probs = 0;
    if (n < PAYLOAD_OFF + PAYLOAD_LEN || n > 64u * 1024 * 1024) goto out;
    file = valloc(0, n, 0x3000, 4); img = valloc(0, IMAGE_LEN + 16, 0x3000, 4); probs = valloc(0, NPROBS * 2, 0x3000, 4);
    if (!file || !img || !probs) goto out;
    if (!IAT(f_rw, A_ReadFile)(h, file, n, &got, 0) || got != n) goto out;
    if (file[0] != 'M' || file[1] != 'Z' || file[PAYLOAD_OFF - 2] != 0x1a || file[PAYLOAD_OFF - 1] != 0x03) goto out;
    if (lzma_decode(file + PAYLOAD_OFF, PAYLOAD_LEN, img, IMAGE_LEN, probs) != IMAGE_LEN) goto out;
    if (*(u32 *)(img + FORM_OFF) != 0x4d524f46u || *(u32 *)(img + FORM_OFF + 4) != FORM_LEN) goto out;   /* "FORM" */
    for (const u32 *r = g_ranges; r[1]; r += 2) {
        u8 *d = (u8 *)(IMAGE_VA + r[0]); const u8 *s = img + r[0];
        for (u32 i = 0; i < r[1]; i++) d[i] = s[i];
    }
    ok = 1;
out:
    if (file) vfree(file, 0, 0x8000);
    if (img) vfree(img, 0, 0x8000);
    if (probs) vfree(probs, 0, 0x8000);
    IAT(f_close, A_CloseHandle)(h);
    return ok;
}

void skin_main(void) {
    static u16 exe[600], memo[620], path[600];
    static const u16 k32name[] = {'k','e','r','n','e','l','3','2','.','d','l','l',0};
    void *k32 = IAT(f_modhandle, A_GetModuleHandleW)(k32name);
    if (!k32) return;
    u32 n = IAT(f_modname, A_GetModuleFileNameW)(0, exe, 580);
    if (!n || n >= 580) return;
    int slash = -1;
    for (int i = 0; exe[i]; i++) if (exe[i] == '\\' || exe[i] == '/') slash = i;
    for (int i = 0; i <= slash; i++) memo[i] = exe[i];
    static const char name[] = "skin.txt";
    for (int i = 0; i < 9; i++) memo[slash + 1 + i] = (u16)name[i];
    /* a file dropped on the exe starts the game in that file's folder; the game wants its own */
    f_setcwd setcwd = (f_setcwd)IAT(f_getproc, A_GetProcAddress)(k32, "SetCurrentDirectoryW");
    if (setcwd && slash > 0) { u16 c = exe[slash]; exe[slash] = 0; setcwd(exe); exe[slash] = c; }

    /* first argument after the program name, quotes removed */
    const u16 *c = IAT(f_cmdline, A_GetCommandLineW)(); int k = 0;
    if (*c == '"') { c++; while (*c && *c != '"') c++; if (*c) c++; } else while (*c && *c != ' ') c++;
    while (*c == ' ') c++;
    if (*c == '"') { c++; while (*c && *c != '"' && k < 590) path[k++] = *c++; }
    else while (*c && *c != ' ' && k < 590) path[k++] = *c++;
    path[k] = 0;
    if (k && try_skin(path, k32)) {
        g_vanilla = 1;
        HANDLE h = open_file(memo, 1); u32 put;
        if (h != (HANDLE)-1) { IAT(f_rw, A_WriteFile)(h, path, k * 2, &put, 0); IAT(f_close, A_CloseHandle)(h); }
        return;
    }
    HANDLE h = open_file(memo, 0);
    if (h == (HANDLE)-1) return;
    u32 got = 0; IAT(f_rw, A_ReadFile)(h, path, 590 * 2, &got, 0); IAT(f_close, A_CloseHandle)(h);
    path[got / 2] = 0;
    if (wlen(path) && try_skin(path, k32)) g_vanilla = 1;
}
#else
/* native self-test:  cc -DSKIN_TEST skin.c -o t && ./t payload.bin out_len expected.bin */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb"); fseek(f, 0, SEEK_END); long n = ftell(f); rewind(f);
    u8 *in = malloc(n); if (fread(in, 1, n, f) != (size_t)n) return 2; fclose(f);
    u32 want = strtoul(argv[2], 0, 0); u8 *out = malloc(want + 16); u16 *probs = malloc(NPROBS * 2);
    u32 got = lzma_decode(in, n, out, want, probs);
    f = fopen(argv[3], "rb"); u8 *ref = malloc(want); if (fread(ref, 1, want, f) != want) return 2;
    printf("decoded %u of %u bytes, %s\n", got, want, got == want && !memcmp(out, ref, want) ? "IDENTICAL to reference" : "DIFFERENT");
    return !(got == want && !memcmp(out, ref, want));
}
#endif
