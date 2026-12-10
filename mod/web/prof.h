/* Profiling aid for testing (pedtest.txt bit 32, browser only).  The page cannot ask the emulator where the
   game's thread is, so the thread shows itself: it spins with marker values in its registers until the page
   has found the emulated processor's state in memory.  From then on the page samples the instruction pointer
   (see pedgl.js) and mod/web/profile.py turns the samples into a table.
   Control page words: [8] page found us, [9] address of the spin loop, [10] game is only waiting, [11] please look. */
static volatile int g_idle;
__attribute__((naked)) static void ped_spin(volatile DWORD *flag) {
    __asm__("push %ebx; push %esi; push %edi; mov 16(%esp), %edx;"
            "mov $0x50454431, %eax; mov $0x50454432, %ecx; mov $0x50454433, %ebx; mov $0x50454436, %esi; mov $0x50454437, %edi;"
            "1: cmpl $0, (%edx); je 1b;"
            "pop %edi; pop %esi; pop %ebx; ret");
}
static void prof_modules(void) {
    /* loaded modules, from the loader's own list (no imports needed) */
    DWORD *peb, *ldr, *head, *e; int n = 0;
    __asm__("movl %%fs:0x30, %0" : "=r"(peb));
    ldr = (DWORD *)peb[3]; head = ldr + 3;
    for (e = (DWORD *)head[0]; e != head && n < 100; e = (DWORD *)e[0], n++) {
        char name[64]; WCHAR *w = (WCHAR *)e[12]; int i, len = (e[11] & 0xffff) / 2;
        for (i = 0; i < len && i < 63; i++) name[i] = (char)w[i];
        name[i] = 0;
        logf("prof: module %x %x %s\n", (int)e[6], (int)e[8], name);
    }
}
static void prof_maps(void) {
    static const char *names[] = { "Z:\\proc\\self\\maps", "\\\\?\\unix\\proc\\self\\maps" }; int k;
    for (k = 0; k < 2; k++) {
        HANDLE f = CreateFileA(names[k], GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, 0, OPEN_EXISTING, 0, 0);
        static char b[60000]; DWORD n = 0, got, i, s;
        if (f == INVALID_HANDLE_VALUE) continue;
        while (n < sizeof b - 1 && ReadFile(f, b + n, sizeof b - 1 - n, &got, 0) && got) n += got;
        CloseHandle(f); b[n] = 0;
        for (i = s = 0; i < n; i++) if (b[i] == '\n') { b[i] = 0; if (i - s < 300) logf("prof: map %s\n", b + s); s = i + 1; }
        return;
    }
    logf("prof: no memory map to read\n");
}
