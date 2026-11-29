// Birch startup splash: pure Xlib, no toolkit (see docs/comments-details.md [1]).
//
// Usage: birch-splash
//   BIRCH_SPLASH_SOCKET set   -> listens there; fades out on "running", on peer
//                                disconnect, or after LOADER_TIMEOUT_MS.
//   BIRCH_SPLASH_SOCKET unset -> preview mode; click or key press dismisses it.
// Exit code: 0 on normal exit, 1 when no X display or out of memory.
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/Xinerama.h>

#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

#include "assets.h"

#define LOADER_TIMEOUT_MS (2 * 60 * 1000)
#define BOOK_FADE_MS 450
#define GROW_MS 1300
#define FADE_OUT_MS 300
#define FRAME_INTERVAL_MS 16
#define HOLD_FRAME_INTERVAL_MS 33
#define PULSE_PERIOD_MS 2400.0

// Geometry of the 400x400 artwork.
#define TRUNK_BASE_X 200
#define TRUNK_BASE_Y 270
#define BOOK_TOP_Y 267
#define GROW_MAX_RADIUS 370.0
#define GROW_EDGE_WIDTH 28.0
#define HORIZONTAL_STRETCH 2.0 // trunk grows up first, crown spreads sideways later
#define FALLBACK_BACKGROUND 0x1e // grey level behind the logo when there is no alpha visual

typedef enum {
    STATE_GROWING,
    STATE_HOLDING,
    STATE_FADING_OUT,
    STATE_DONE,
} SplashState;

typedef struct {
    Display *display;
    Window window;
    GC gc;
    XImage *image;
    uint32_t *packed;
    uint8_t *alpha;
    uint8_t *premultiplied_rgb; // or blended onto FALLBACK_BACKGROUND without an alpha visual
    float *grow_distance; // per-pixel distance from trunk base (stretched)
    bool has_alpha_visual;
    int red_shift, green_shift, blue_shift;
    SplashState state;
    long long state_start_ms;
    float fade_out_from;
} Splash;

static long long now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static int mask_shift(unsigned long mask)
{
    int shift = 0;
    while (mask && !(mask & 1)) {
        mask >>= 1;
        shift++;
    }
    return shift;
}

static int set_nonblocking(int fd)
{
    int flags = fcntl(fd, F_GETFL, 0);
    return flags < 0 ? -1 : fcntl(fd, F_SETFL, flags | O_NONBLOCK);
}

static int create_listen_socket(const char *path)
{
    struct sockaddr_un address;
    memset(&address, 0, sizeof(address));
    address.sun_family = AF_UNIX;
    if (strlen(path) >= sizeof(address.sun_path)) {
        return -1;
    }
    strncpy(address.sun_path, path, sizeof(address.sun_path) - 1);

    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) {
        return -1;
    }
    unlink(path); // stale socket from a crashed run
    if (bind(fd, (struct sockaddr *)&address, sizeof(address)) < 0 || listen(fd, 1) < 0) {
        close(fd);
        unlink(path);
        return -1;
    }
    set_nonblocking(fd);
    return fd;
}

// Reads available bytes; "running" anywhere in a line counts (plain or JSON stage form).
static void read_messages(int fd, char *line, size_t *line_length, size_t capacity,
                          bool *running_received, bool *peer_gone)
{
    char chunk[256];
    ssize_t count = recv(fd, chunk, sizeof(chunk), 0);
    if (count < 0) {
        if (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR) {
            *peer_gone = true;
        }
        return;
    }
    if (count == 0) {
        *peer_gone = true;
        return;
    }
    for (ssize_t i = 0; i < count; i++) {
        if (chunk[i] == '\n' || *line_length >= capacity - 1) {
            line[*line_length] = '\0';
            if (strstr(line, "running") != NULL) {
                *running_received = true;
            }
            *line_length = 0;
        } else {
            line[(*line_length)++] = chunk[i];
        }
    }
}

static float smoothstep(float edge0, float edge1, float x)
{
    float t = (x - edge0) / (edge1 - edge0);
    t = t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
    return t * t * (3.0f - 2.0f * t);
}

static float ease_out(float t)
{
    return 1.0f - (1.0f - t) * (1.0f - t) * (1.0f - t);
}

static void precompute(Splash *splash)
{
    for (int y = 0; y < IMAGE_HEIGHT; y++) {
        for (int x = 0; x < IMAGE_WIDTH; x++) {
            int i = y * IMAGE_WIDTH + x;
            const unsigned char *rgba = &splash_rgba[i * 4];
            int alpha = rgba[3];
            splash->alpha[i] = (uint8_t)alpha;
            for (int channel = 0; channel < 3; channel++) {
                int premultiplied = rgba[channel] * alpha / 255;
                if (!splash->has_alpha_visual) {
                    premultiplied += FALLBACK_BACKGROUND * (255 - alpha) / 255;
                }
                splash->premultiplied_rgb[i * 3 + channel] = (uint8_t)premultiplied;
            }

            float dx = (float)(x - TRUNK_BASE_X) * HORIZONTAL_STRETCH;
            float dy = (float)(y - TRUNK_BASE_Y);
            splash->grow_distance[i] = sqrtf(dx * dx + dy * dy);
        }
    }
}

static void set_state(Splash *splash, SplashState state)
{
    splash->state = state;
    splash->state_start_ms = now_ms();
}

// Overall opacity multiplier for the current frame, in [0, 1].
static float current_opacity(Splash *splash, long long elapsed)
{
    if (splash->state == STATE_FADING_OUT) {
        float t = (float)elapsed / FADE_OUT_MS;
        return splash->fade_out_from * (t >= 1.0f ? 0.0f : 1.0f - t);
    }
    return 1.0f;
}

static void render(Splash *splash)
{
    long long elapsed = now_ms() - splash->state_start_ms;
    if (splash->state == STATE_GROWING && elapsed >= BOOK_FADE_MS + GROW_MS) {
        set_state(splash, STATE_HOLDING);
        elapsed = 0;
    }
    if (splash->state == STATE_FADING_OUT && elapsed >= FADE_OUT_MS) {
        set_state(splash, STATE_DONE);
        return;
    }

    float book_visibility = 1.0f;
    float grow_radius = GROW_MAX_RADIUS + GROW_EDGE_WIDTH;
    float pulse = 1.0f;
    if (splash->state == STATE_GROWING) {
        book_visibility = smoothstep(0.0f, BOOK_FADE_MS, (float)elapsed);
        float grow_progress = (float)(elapsed - BOOK_FADE_MS) / GROW_MS;
        grow_progress = grow_progress < 0.0f ? 0.0f : grow_progress;
        grow_radius = ease_out(grow_progress) * (GROW_MAX_RADIUS + GROW_EDGE_WIDTH);
    } else if (splash->state == STATE_HOLDING) {
        pulse = 0.9f + 0.1f * cosf((float)elapsed * 2.0f * (float)M_PI / (float)PULSE_PERIOD_MS);
    }
    float opacity = current_opacity(splash, elapsed);

    size_t pixel_count = (size_t)IMAGE_WIDTH * IMAGE_HEIGHT;
    for (size_t i = 0; i < pixel_count; i++) {
        int y = (int)(i / IMAGE_WIDTH);
        float visibility;
        float glow = 0.0f;
        if (y >= BOOK_TOP_Y) {
            visibility = book_visibility;
        } else {
            float distance = splash->grow_distance[i];
            visibility = 1.0f - smoothstep(grow_radius - GROW_EDGE_WIDTH, grow_radius, distance);
            if (splash->state == STATE_GROWING) {
                glow = visibility * (1.0f - visibility) * 1.6f; // bright growing front
            }
        }
        float factor = (visibility + glow) * opacity * pulse;
        if (factor > 1.0f) {
            factor = 1.0f;
        }
        int scale = (int)(factor * 256.0f);

        const unsigned char *rgb = &splash->premultiplied_rgb[i * 3];
        int red = (rgb[0] * scale) >> 8;
        int green = (rgb[1] * scale) >> 8;
        int blue = (rgb[2] * scale) >> 8;
        uint32_t pixel = ((uint32_t)red << splash->red_shift) |
                         ((uint32_t)green << splash->green_shift) |
                         ((uint32_t)blue << splash->blue_shift);
        if (splash->has_alpha_visual) {
            pixel |= (uint32_t)((splash->alpha[i] * scale) >> 8) << 24; // premultiplied ARGB
        }
        splash->packed[i] = pixel;
    }
    XPutImage(splash->display, splash->window, splash->gc, splash->image,
              0, 0, 0, 0, IMAGE_WIDTH, IMAGE_HEIGHT);
    XFlush(splash->display);
}

static void start_fade_out(Splash *splash)
{
    if (splash->state == STATE_FADING_OUT || splash->state == STATE_DONE) {
        return;
    }
    splash->fade_out_from = 1.0f;
    set_state(splash, STATE_FADING_OUT);
}

static void primary_monitor(Display *display, int screen, int *x, int *y, int *width, int *height)
{
    *x = 0;
    *y = 0;
    *width = DisplayWidth(display, screen);
    *height = DisplayHeight(display, screen);
    if (!XineramaIsActive(display)) {
        return;
    }
    int count = 0;
    XineramaScreenInfo *screens = XineramaQueryScreens(display, &count);
    if (screens && count > 0) {
        *x = screens[0].x_org;
        *y = screens[0].y_org;
        *width = screens[0].width;
        *height = screens[0].height;
    }
    if (screens) {
        XFree(screens);
    }
}

int main(void)
{
    // Listen before anything else so the app can connect as early as possible.
    const char *socket_path = getenv("BIRCH_SPLASH_SOCKET");
    bool socket_mode = socket_path != NULL && socket_path[0] != '\0';
    int listen_fd = -1;
    if (socket_mode) {
        listen_fd = create_listen_socket(socket_path);
        if (listen_fd < 0) {
            fprintf(stderr, "birch-splash: cannot listen on %s\n", socket_path);
            socket_mode = false;
        }
    }

    Splash splash;
    memset(&splash, 0, sizeof(splash));
    splash.display = XOpenDisplay(NULL);
    if (!splash.display) {
        fprintf(stderr, "birch-splash: cannot open X display\n");
        return 1;
    }
    Display *display = splash.display;
    int screen = DefaultScreen(display);

    XVisualInfo visual_info;
    splash.has_alpha_visual = XMatchVisualInfo(display, screen, 32, TrueColor, &visual_info) != 0;
    Visual *visual = splash.has_alpha_visual ? visual_info.visual : DefaultVisual(display, screen);
    int depth = splash.has_alpha_visual ? visual_info.depth : DefaultDepth(display, screen);
    Colormap colormap = splash.has_alpha_visual
                            ? XCreateColormap(display, RootWindow(display, screen), visual, AllocNone)
                            : DefaultColormap(display, screen);
    splash.red_shift = mask_shift(visual->red_mask);
    splash.green_shift = mask_shift(visual->green_mask);
    splash.blue_shift = mask_shift(visual->blue_mask);

    int monitor_x, monitor_y, monitor_width, monitor_height;
    primary_monitor(display, screen, &monitor_x, &monitor_y, &monitor_width, &monitor_height);

    XSetWindowAttributes attributes;
    memset(&attributes, 0, sizeof(attributes));
    attributes.override_redirect = True; // no window manager decorations or delay
    attributes.colormap = colormap;
    splash.window = XCreateWindow(
        display, RootWindow(display, screen),
        monitor_x + (monitor_width - IMAGE_WIDTH) / 2,
        monitor_y + (monitor_height - IMAGE_HEIGHT) / 2,
        IMAGE_WIDTH, IMAGE_HEIGHT, 0, depth, InputOutput, visual,
        CWOverrideRedirect | CWColormap | CWBackPixel | CWBorderPixel, &attributes);
    XSelectInput(display, splash.window, ExposureMask | KeyPressMask | ButtonPressMask);

    size_t pixel_count = (size_t)IMAGE_WIDTH * IMAGE_HEIGHT;
    splash.packed = malloc(pixel_count * sizeof(uint32_t));
    splash.alpha = malloc(pixel_count);
    splash.premultiplied_rgb = malloc(pixel_count * 3);
    splash.grow_distance = malloc(pixel_count * sizeof(float));
    if (!splash.packed || !splash.alpha || !splash.premultiplied_rgb || !splash.grow_distance) {
        fprintf(stderr, "birch-splash: out of memory\n");
        return 1;
    }
    splash.image = XCreateImage(display, visual, (unsigned int)depth, ZPixmap, 0,
                                (char *)splash.packed, IMAGE_WIDTH, IMAGE_HEIGHT, 32, 0);
    splash.gc = XCreateGC(display, splash.window, 0, NULL);
    precompute(&splash);

    XMapRaised(display, splash.window);
    set_state(&splash, STATE_GROWING);

    int display_fd = ConnectionNumber(display);
    int client_fd = -1;
    char line[512];
    size_t line_length = 0;
    bool running_received = false;
    bool peer_gone = false;
    long long deadline_ms = now_ms() + LOADER_TIMEOUT_MS;

    while (splash.state != STATE_DONE) {
        while (XPending(display)) {
            XEvent event;
            XNextEvent(display, &event);
            if ((event.type == KeyPress || event.type == ButtonPress) && !socket_mode) {
                start_fade_out(&splash);
            }
        }

        if (socket_mode && client_fd < 0 && listen_fd >= 0) {
            int accepted = accept(listen_fd, NULL, NULL);
            if (accepted >= 0) {
                set_nonblocking(accepted);
                client_fd = accepted;
                close(listen_fd);
                unlink(socket_path);
                listen_fd = -1;
            }
        }
        if (client_fd >= 0) {
            read_messages(client_fd, line, &line_length, sizeof(line), &running_received, &peer_gone);
            if (peer_gone) {
                close(client_fd);
                client_fd = -1;
            }
        }
        if (socket_mode && (running_received || peer_gone || now_ms() >= deadline_ms)) {
            start_fade_out(&splash);
        }

        render(&splash);
        if (splash.state == STATE_DONE) {
            break;
        }

        fd_set fds;
        FD_ZERO(&fds);
        FD_SET(display_fd, &fds);
        int max_fd = display_fd;
        int watched_fd = client_fd >= 0 ? client_fd : listen_fd;
        if (watched_fd >= 0) {
            FD_SET(watched_fd, &fds);
            max_fd = watched_fd > max_fd ? watched_fd : max_fd;
        }
        int interval = splash.state == STATE_HOLDING ? HOLD_FRAME_INTERVAL_MS : FRAME_INTERVAL_MS;
        struct timeval timeout = {.tv_sec = 0, .tv_usec = interval * 1000};
        select(max_fd + 1, &fds, NULL, NULL, &timeout);
    }

    splash.image->f.destroy_image(splash.image); // frees packed too
    free(splash.alpha);
    free(splash.premultiplied_rgb);
    free(splash.grow_distance);
    XFreeGC(display, splash.gc);
    XDestroyWindow(display, splash.window);
    if (splash.has_alpha_visual) {
        XFreeColormap(display, colormap);
    }
    XCloseDisplay(display);
    if (client_fd >= 0) {
        close(client_fd);
    }
    if (listen_fd >= 0) {
        close(listen_fd);
        unlink(socket_path);
    }
    return 0;
}
