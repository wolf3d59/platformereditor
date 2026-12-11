/* d3dx9.c - stand-in for d3dx9_43.dll: the six functions PlatformerEd imports.
 *
 * Textures arrive as PNG files in memory and are handed to our d3d9.dll as they
 * are.  "Compiling" a shader returns a tagged blob that d3d9.dll recognises; the
 * Player 2 palette swap is the only shader with an effect.
 */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d9.h>

int _fltused = 1;
void *memset(void *d, int c, size_t n) { unsigned char *p = d; while (n--) *p++ = (unsigned char)c; return d; }
void *memcpy(void *d, const void *s, size_t n) { unsigned char *a = d; const unsigned char *b = s; while (n--) *a++ = *b++; return d; }
static void logf(const char *fmt, ...) {
    char b[512]; DWORD n = 0, w; va_list ap; va_start(ap, fmt); wvsprintfA(b, fmt, ap); va_end(ap);
    while (b[n]) n++; WriteFile(GetStdHandle(STD_ERROR_HANDLE), b, n, &w, 0);
}
static void *zalloc(size_t n) { return HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, n); }
static void zfree(void *p) { if (p) HeapFree(GetProcessHeap(), 0, p); }

int WINAPI PedPngSize(const void *data, UINT size, int *w, int *h);                     /* in our d3d9.dll */
HRESULT WINAPI PedTextureFromPng(IDirect3DDevice9 *dev, const void *data, UINT size, UINT w, UINT h, IDirect3DTexture9 **out);

/* ---------------------------------------------------------------- the exports */

typedef struct { UINT Width, Height, Depth, MipLevels; D3DFORMAT Format; DWORD ResourceType, ImageFileFormat; } IMAGE_INFO;

__declspec(dllexport) HRESULT WINAPI D3DXGetImageInfoFromFileInMemory(const void *data, UINT size, IMAGE_INFO *info) {
    int w, h;
    if (!PedPngSize(data, size, &w, &h)) return D3DERR_INVALIDCALL;     /* the game probes other data too */
    if (info) { info->Width = w; info->Height = h; info->Depth = 1; info->MipLevels = 1; info->Format = D3DFMT_A8R8G8B8;
                info->ResourceType = D3DRTYPE_TEXTURE; info->ImageFileFormat = 3; }
    return S_OK;
}

__declspec(dllexport) HRESULT WINAPI D3DXCreateTextureFromFileInMemoryEx(IDirect3DDevice9 *dev, const void *data, UINT size,
        UINT w, UINT h, UINT mips, DWORD usage, D3DFORMAT fmt, D3DPOOL pool, DWORD filter, DWORD mipfilter, D3DCOLOR key,
        IMAGE_INFO *info, void *pal, IDirect3DTexture9 **out) {
    if (info) D3DXGetImageInfoFromFileInMemory(data, size, info);
    return PedTextureFromPng(dev, data, size, w, h, out);
}

__declspec(dllexport) HRESULT WINAPI D3DXCreateTextureFromFileW(IDirect3DDevice9 *dev, const WCHAR *file, IDirect3DTexture9 **out) {
    HANDLE f = CreateFileW(file, GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, 0, 0); DWORD n, got; BYTE *b; HRESULT hr;
    *out = 0;
    if (f == INVALID_HANDLE_VALUE) return D3DERR_INVALIDCALL;
    n = GetFileSize(f, 0); b = zalloc(n + 1); ReadFile(f, b, n, &got, 0); CloseHandle(f);
    hr = D3DXCreateTextureFromFileInMemoryEx(dev, b, got, 0, 0, 1, 0, D3DFMT_A8R8G8B8, D3DPOOL_MANAGED, 1, 1, 0, 0, 0, out);
    zfree(b); return hr;
}

/* a buffer object that also answers as a constant table.  A pixel shader's table holds one constant, the
   texture sampler: the engine walks the table with GetConstant(NULL, 0, 1, ...) and GetConstantDesc, looks
   up "_gm_BaseTexture" in what it found and binds each sprite's texture to that sampler register.  With no
   sampler listed it bound no texture at all while a shader was set, so Player 2 (the only shader draw) was
   cut out of whatever texture page was bound before: a dark green box. */
typedef struct { void **vt; LONG ref; DWORD code[4]; int pixel; } Buf;
typedef struct { const char *Name; DWORD RegisterSet, RegisterIndex, RegisterCount, Class, Type, Rows, Columns,
                 Elements, StructMembers, Bytes; const void *DefaultValue; } CONSTANT_DESC;    /* D3DXCONSTANT_DESC */
#define SAMPLER_HANDLE ((DWORD)1)
static HRESULT WINAPI b_QI(Buf *b, REFIID iid, void **out) { b->ref++; *out = b; return S_OK; }
static ULONG WINAPI b_AddRef(Buf *b) { return ++b->ref; }
static ULONG WINAPI b_Release(Buf *b) { LONG r = --b->ref; if (r <= 0) { zfree(b); return 0; } return r; }
static void *WINAPI b_Ptr(Buf *b) { return b->code; }
static DWORD WINAPI b_Size(Buf *b) { return sizeof b->code; }
static HRESULT WINAPI ct_GetDesc(Buf *b, DWORD *desc) { desc[0] = (DWORD)"PlatformerEd"; desc[1] = b->pixel ? 0xffff0300 : 0xfffe0300; desc[2] = b->pixel; return S_OK; }
static HRESULT WINAPI ct_GetConstantDesc(Buf *b, DWORD h, CONSTANT_DESC *desc, UINT *count) {
    if (!b->pixel || h != SAMPLER_HANDLE) { if (count) *count = 0; return D3DERR_INVALIDCALL; }
    if (desc) {
        desc->Name = "_gm_BaseTexture"; desc->RegisterSet = 3 /* D3DXRS_SAMPLER */; desc->RegisterIndex = 0;
        desc->RegisterCount = 1; desc->Class = 4 /* D3DXPC_OBJECT */; desc->Type = 12 /* D3DXPT_SAMPLER2D */;
        desc->Rows = desc->Columns = desc->Elements = 1; desc->StructMembers = 0; desc->Bytes = 4; desc->DefaultValue = 0;
    }
    if (count) *count = 1;
    return S_OK;
}
static DWORD WINAPI ct_GetSamplerIndex(Buf *b, DWORD h) { return 0; }
static DWORD WINAPI ct_GetConstant(Buf *b, DWORD parent, UINT i) { return b->pixel && !parent && i == 0 ? SAMPLER_HANDLE : 0; }
static DWORD WINAPI ct_GetConstantByName(Buf *b, DWORD parent, const char *name) {
    const char *k = "_gm_BaseTexture";
    if (!b->pixel || parent || !name) return 0;
    while (*k && *k == *name) k++, name++;
    return *k == *name ? SAMPLER_HANDLE : 0;
}
static DWORD WINAPI ct_zero2(Buf *b, int a, int c) { return 0; }
static HRESULT WINAPI ct_ok1(Buf *b, int a) { return S_OK; }
static HRESULT WINAPI ct_ok3(Buf *b, int a, int c, int d) { return S_OK; }
static HRESULT WINAPI ct_ok4(Buf *b, int a, int c, int d, int e) { return S_OK; }
static void *vt_buf[] = { b_QI, b_AddRef, b_Release, b_Ptr, b_Size,
    ct_GetDesc, ct_GetConstantDesc, ct_GetSamplerIndex, ct_GetConstant, ct_GetConstantByName, ct_zero2 /*GetConstantElement*/, ct_ok1,
    ct_ok4 /*SetValue*/, ct_ok3 /*SetBool*/, ct_ok4, ct_ok3 /*SetInt*/, ct_ok4, ct_ok3 /*SetFloat*/, ct_ok4,
    ct_ok3 /*SetVector*/, ct_ok4, ct_ok3 /*SetMatrix*/, ct_ok4, ct_ok4, ct_ok3 /*SetMatrixTranspose*/, ct_ok4, ct_ok4 };

static int contains(const char *s, UINT n, const char *key) {
    UINT i, k = lstrlenA(key);
    for (i = 0; i + k <= n; i++) { UINT j = 0; while (j < k && s[i + j] == key[j]) j++; if (j == k) return 1; }
    return 0;
}
__declspec(dllexport) HRESULT WINAPI D3DXCompileShader(const char *src, UINT len, const void *defs, void *inc, const char *entry,
        const char *profile, DWORD flags, Buf **shader, Buf **errors, Buf **table) {
    Buf *b = zalloc(sizeof *b); int kind = contains(src, len, "_rgb2hsv") ? 1 : 0;
    b->vt = vt_buf; b->ref = 1; b->code[0] = 0x53444550; b->code[1] = kind; b->code[2] = 0x0000ffff;
    b->pixel = profile && profile[0] == 'p';
    logf("d3dx9shim: shader %s, %d bytes of source -> kind %d\n", profile ? profile : "?", (int)len, kind);
    if (shader) *shader = b;
    if (errors) *errors = 0;
    if (table) { b->ref++; *table = b; }
    return S_OK;
}
__declspec(dllexport) const char *WINAPI D3DXGetVertexShaderProfile(void *dev) { return "vs_3_0"; }
__declspec(dllexport) const char *WINAPI D3DXGetPixelShaderProfile(void *dev) { return "ps_3_0"; }

BOOL WINAPI DllMainCRTStartup(HINSTANCE h, DWORD reason, LPVOID p) { return TRUE; }
