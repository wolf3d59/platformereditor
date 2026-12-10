/* noinput.c - built twice, as xinput1_3.dll and dinput8.dll.
 * Wine's real ones rescan for devices as the game polls, which the browser
 * emulator cannot afford, and the emulator has no gamepads to find anyway.
 * The page does: it copies the browser's gamepads into a page of memory shared
 * with us (stream.h, pedgl.js), laid out as XInput reports them, and
 * XInputGetState reads that.  With no web page the memory stays empty: "no
 * gamepads connected".  Keyboard and mouse do not go through these DLLs. */
#include <windows.h>
__declspec(dllimport) void *WINAPI PedShared(int what);       /* our d3d9.dll */
/* per pad, after the page's 16-byte label: connected, packet number, then the 12 bytes of an XINPUT_GAMEPAD */
static volatile DWORD *pad(DWORD i) { static volatile DWORD *p; if (!p) p = (volatile DWORD *)PedShared(1) + 4; return i < 4 && p[i * 5] ? p + i * 5 : 0; }
__declspec(dllexport) DWORD WINAPI XInputGetState(DWORD i, DWORD *s) {
    volatile DWORD *p = pad(i);
    ((volatile DWORD *)PedShared(1))[24 + (i & 3)]++;          /* how often the game asks, for the page's debug line */
    if (!p) return ERROR_DEVICE_NOT_CONNECTED;
    s[0] = p[1]; s[1] = p[2]; s[2] = p[3]; s[3] = p[4]; return 0;
}
__declspec(dllexport) DWORD WINAPI XInputSetState(DWORD i, void *v) { return pad(i) ? 0 : ERROR_DEVICE_NOT_CONNECTED; }
__declspec(dllexport) DWORD WINAPI XInputGetCapabilities(DWORD i, DWORD f, BYTE *c) {
    int k; if (!pad(i)) return ERROR_DEVICE_NOT_CONNECTED;
    for (k = 0; k < 20; k++) c[k] = 0;
    c[0] = 1; c[1] = 1;                     /* a gamepad */
    c[4] = 0xff; c[5] = 0xf3;               /* every button */
    for (k = 6; k < 16; k++) c[k] = 0xff;   /* triggers and sticks */
    return 0;
}
__declspec(dllexport) void WINAPI XInputEnable(BOOL e) { }

/* A DirectInput object that exists but lists no devices (the game does not check for failure) */
static HRESULT WINAPI di_QI(void *t, const void *iid, void **out) { *out = t; return S_OK; }
static ULONG WINAPI di_Ref(void *t) { return 1; }
static HRESULT WINAPI di_fail3(void *t, int a, int b, int c) { if (b) *(void **)b = 0; return E_FAIL; }      /* CreateDevice, FindDevice */
static HRESULT WINAPI di_ok1(void *t, int a) { return S_OK; }
static HRESULT WINAPI di_ok2(void *t, int a, int b) { return S_OK; }
static HRESULT WINAPI di_ok4(void *t, int a, int b, int c, int d) { return S_OK; }                            /* EnumDevices: no callbacks */
static HRESULT WINAPI di_ok5(void *t, int a, int b, int c, int d, int e) { return S_OK; }
static void *di_vt[] = { di_QI, di_Ref, di_Ref, di_fail3, di_ok4, di_ok1, di_ok2, di_ok2, di_fail3, di_ok5, di_ok4 };
static void **di_obj = di_vt;
__declspec(dllexport) HRESULT WINAPI DirectInput8Create(HINSTANCE h, DWORD v, const void *iid, void **out, void *outer) {
    *out = &di_obj; return S_OK;
}
BOOL WINAPI DllMainCRTStartup(HINSTANCE h, DWORD reason, LPVOID p) { return TRUE; }
