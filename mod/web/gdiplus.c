/* gdiplus.c - the game imports GDI+ only to start it up and shut it down. */
#include <windows.h>
__declspec(dllexport) int WINAPI GdiplusStartup(ULONG_PTR *token, const void *in, void *out) { if (token) *token = 1; return 0; }
__declspec(dllexport) void WINAPI GdiplusShutdown(ULONG_PTR token) { }
BOOL WINAPI DllMainCRTStartup(HINSTANCE h, DWORD reason, LPVOID p) { return TRUE; }
