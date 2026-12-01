/*
 * vpad: virtual gamepads for Wine, driven through named pipes.
 *
 * This container has no /dev/input devices and no right to create them (no CAP_MKNOD, user
 * namespace), so a kernel uinput device is impossible. Instead this library stands in for
 * libSDL2-2.0.so.0: Wine's gamepad driver (winebus.sys) loads SDL2 to find pads. Everything is
 * passed through to the real SDL2 (a dependency of this library, so dlsym() on our handle falls
 * through to it), and once SDL is initialised we attach virtual gamepads with SDL's virtual
 * joystick API. winebus reports them to Windows programs as ordinary HID pads, so XInput,
 * DirectInput and WinMM (joyGetPosEx) all see them, like a pad plugged into the machine.
 *
 * Pad N listens on the FIFO $VPAD_DIR/vpadN (default /dev/input/vpad0, vpad1; $VPAD_COUNT pads):
 *   uppercase letter = press, lowercase letter = release
 *     A B X Y   face buttons        U D L R   D-pad up / down / left / right
 *     S         Start               V         Back / Select
 *     Q E       left / right shoulder
 *   digit 1-9   left stick direction as on a numpad (5 = centre)
 *   0           release everything
 * Anything else (newlines, spaces) is ignored, so `echo R > /dev/input/vpad0` holds right.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef struct SDL_Joystick SDL_Joystick;

/* SDL_VirtualJoystickDesc, SDL 2.26+ (SDL_VIRTUAL_JOYSTICK_DESC_VERSION 1) */
typedef struct {
    uint16_t version, type, naxes, nbuttons, nhats, vendor_id, product_id, padding;
    uint32_t button_mask, axis_mask;
    const char *name;
    void *userdata;
    void (*Update)(void *);
    void (*SetPlayerIndex)(void *, int);
    int (*Rumble)(void *, uint16_t, uint16_t);
    int (*RumbleTriggers)(void *, uint16_t, uint16_t);
    int (*SetLED)(void *, uint8_t, uint8_t, uint8_t);
    int (*SendEffect)(void *, const void *, int);
} VirtualDesc;

enum { TYPE_GAMECONTROLLER = 1 };
/* SDL_GameControllerButton / SDL_GameControllerAxis order */
enum { B_A, B_B, B_X, B_Y, B_BACK, B_GUIDE, B_START, B_LSTICK, B_RSTICK, B_LSHOULDER, B_RSHOULDER,
       B_UP, B_DOWN, B_LEFT, B_RIGHT, NBUTTONS };
enum { AX_LX, AX_LY, AX_RX, AX_RY, AX_LT, AX_RT, NAXES };

#define MAX_PADS 4

static int (*real_init)(uint32_t);
static int (*attach_virtual)(const VirtualDesc *);
static SDL_Joystick *(*joy_open)(int);
static int (*set_button)(SDL_Joystick *, int, uint8_t);
static int (*set_axis)(SDL_Joystick *, int, int16_t);
static const char *(*get_error)(void);

static struct pad { int n; SDL_Joystick *joy; char path[256]; } pads[MAX_PADS];
static int attached;

static void *real_sdl(void)
{
    /* the real library is our DT_NEEDED dependency, so it is already loaded */
    void *h = dlopen("libSDL2-real.so", RTLD_NOW | RTLD_NOLOAD);
    if (!h) fprintf(stderr, "vpad: real SDL2 not found: %s\n", dlerror());
    return h;
}

static void release_all(struct pad *p)
{
    int i;
    for (i = 0; i < NBUTTONS; i++) set_button(p->joy, i, 0);
    set_axis(p->joy, AX_LX, 0); set_axis(p->joy, AX_LY, 0);
    set_axis(p->joy, AX_RX, 0); set_axis(p->joy, AX_RY, 0);
    set_axis(p->joy, AX_LT, -32768); set_axis(p->joy, AX_RT, -32768);
}

static void apply(struct pad *p, unsigned char c)
{
    static const char letters[] = "ABXYVSQEUDLR";
    static const int buttons[] = { B_A, B_B, B_X, B_Y, B_BACK, B_START, B_LSHOULDER, B_RSHOULDER,
                                   B_UP, B_DOWN, B_LEFT, B_RIGHT };
    const char *k;
    if (c == '0') { release_all(p); return; }
    if (c >= '1' && c <= '9') {
        int d = c - '1';
        set_axis(p->joy, AX_LX, (int16_t)((d % 3 - 1) * 32767));
        set_axis(p->joy, AX_LY, (int16_t)((1 - d / 3) * 32767));
        return;
    }
    if (c >= 'a' && c <= 'z' && (k = strchr(letters, c - 32))) set_button(p->joy, buttons[k - letters], 0);
    else if (c >= 'A' && c <= 'Z' && (k = strchr(letters, c))) set_button(p->joy, buttons[k - letters], 1);
}

static void *pad_thread(void *arg)
{
    struct pad *p = arg;
    unsigned char buf[64];
    ssize_t len, i;
    int fd;
    if (mkfifo(p->path, 0666) && errno != EEXIST) {
        fprintf(stderr, "vpad: cannot create %s: %s\n", p->path, strerror(errno));
        return NULL;
    }
    /* O_RDWR keeps the pipe open between writers, so reads block instead of hitting EOF */
    if ((fd = open(p->path, O_RDWR)) < 0) {
        fprintf(stderr, "vpad: cannot open %s: %s\n", p->path, strerror(errno));
        return NULL;
    }
    fprintf(stderr, "vpad: pad %d listening on %s\n", p->n + 1, p->path);
    while ((len = read(fd, buf, sizeof(buf))) > 0 || (len < 0 && errno == EINTR))
        for (i = 0; i < len; i++) apply(p, buf[i]);
    close(fd);
    return NULL;
}

static void attach_pads(void)
{
    static char names[MAX_PADS][48];
    const char *dir = getenv("VPAD_DIR"), *count = getenv("VPAD_COUNT");
    void *sdl = real_sdl();
    int n = count ? atoi(count) : 2, i;
    if (!sdl || attached) return;
    attached = 1;
    attach_virtual = dlsym(sdl, "SDL_JoystickAttachVirtualEx");
    joy_open = dlsym(sdl, "SDL_JoystickOpen");
    set_button = dlsym(sdl, "SDL_JoystickSetVirtualButton");
    set_axis = dlsym(sdl, "SDL_JoystickSetVirtualAxis");
    get_error = dlsym(sdl, "SDL_GetError");
    if (!attach_virtual || !joy_open || !set_button || !set_axis) {
        fprintf(stderr, "vpad: this SDL2 has no virtual joystick support\n");
        return;
    }
    if (!dir) dir = "/dev/input";
    if (n < 1) n = 1;
    if (n > MAX_PADS) n = MAX_PADS;
    for (i = 0; i < n; i++) {
        VirtualDesc d;
        pthread_t t;
        int index;
        memset(&d, 0, sizeof(d));
        snprintf(names[i], sizeof(names[i]), "Logitech Gamepad F310 (vpad%d)", i);
        d.version = 1;
        d.type = TYPE_GAMECONTROLLER;
        d.naxes = NAXES;
        d.nbuttons = NBUTTONS;
        d.vendor_id = 0x046d;    /* Logitech F310 in XInput mode, like the real pads */
        d.product_id = 0xc21d;
        d.button_mask = (1u << NBUTTONS) - 1;
        d.axis_mask = (1u << NAXES) - 1;
        d.name = names[i];
        if ((index = attach_virtual(&d)) < 0 || !(pads[i].joy = joy_open(index))) {
            fprintf(stderr, "vpad: attaching pad %d failed: %s\n", i + 1, get_error ? get_error() : "?");
            return;
        }
        pads[i].n = i;
        snprintf(pads[i].path, sizeof(pads[i].path), "%s/vpad%d", dir, i);
        release_all(&pads[i]);
        pthread_create(&t, NULL, pad_thread, &pads[i]);
        pthread_detach(t);
    }
}

/* The one SDL entry point we override: initialise SDL, then plug in the virtual pads. */
__attribute__((visibility("default"))) int SDL_Init(uint32_t flags)
{
    void *sdl;
    int r;
    if (!real_init && (sdl = real_sdl())) real_init = dlsym(sdl, "SDL_Init");
    if (!real_init) return -1;
    r = real_init(flags);
    if (r == 0 && (flags & 0x200 /* SDL_INIT_JOYSTICK */ || flags & 0x2000 /* GAMECONTROLLER */))
        attach_pads();
    return r;
}
