/* noinput.c - built twice, as xinput1_3.dll and dinput8.dll: "no gamepads here".
 * Wine's real ones rescan for devices as the game polls, which the browser
 * emulator cannot afford.  Keyboard and mouse do not go through these. */
#include <windows.h>
__declspec(dllexport) DWORD WINAPI XInputGetState(DWORD i, void *s) { return ERROR_DEVICE_NOT_CONNECTED; }
__declspec(dllexport) DWORD WINAPI XInputSetState(DWORD i, void *v) { return ERROR_DEVICE_NOT_CONNECTED; }
__declspec(dllexport) DWORD WINAPI XInputGetCapabilities(DWORD i, DWORD f, void *c) { return ERROR_DEVICE_NOT_CONNECTED; }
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
