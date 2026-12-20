/* KBBL test card for the Pi Zero's legacy 640x480 framebuffer.
 * Never change the video mode. The episode player does not wait for us. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <linux/fb.h>
#include <sys/ioctl.h>

#define WIDTH 640
#define HEIGHT 480
#define BYTES (WIDTH * HEIGHT * 4)
#define CARD "/usr/local/share/simpsonstv/kbbl-standby.bgra"
#define ACTIVE "/run/tvcard/visible"
#define ON_AIR "/dev/shm/simpsonstv-on-air"

static volatile sig_atomic_t stopping;

static void stop(int signum) {
    (void)signum;
    stopping = 1;
}

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static int compatible(const struct fb_var_screeninfo *v, const struct fb_fix_screeninfo *f) {
    return v->xres == WIDTH && v->yres == HEIGHT && !v->xoffset && !v->yoffset &&
           v->bits_per_pixel == 32 && f->line_length == WIDTH * 4 &&
           f->smem_len >= BYTES && v->red.length == 8 && v->green.length == 8 &&
           v->blue.length == 8 && v->green.offset == 8 &&
           ((v->red.offset == 16 && v->blue.offset == 0) ||
            (v->red.offset == 0 && v->blue.offset == 16)) &&
           (!v->transp.length || (v->transp.length == 8 && v->transp.offset == 24));
}

static int run_card(int fd, const char *asset, const char *visible, const char *air,
                    double limit, double grace, int check) {
    struct fb_fix_screeninfo f;
    struct fb_var_screeninfo v;
    struct stat st;
    static uint32_t pixels[WIDTH * HEIGHT];
    if (!check && access(air, F_OK) == 0) return 0;
    if (ioctl(fd, FBIOGET_FSCREENINFO, &f) < 0 || ioctl(fd, FBIOGET_VSCREENINFO, &v) < 0) {
        perror("KBBL framebuffer query");
        return 1;
    }
    if (!compatible(&v, &f)) {
        fprintf(stderr, "KBBL unsupported framebuffer %ux%u, %u bpp, stride %u\n",
                v.xres, v.yres, v.bits_per_pixel, f.line_length);
        return 1;
    }
    FILE *src = fopen(asset, "rb");
    if (!src) { perror("KBBL artwork"); return 1; }
    int valid = fstat(fileno(src), &st) == 0 && st.st_size == BYTES &&
                fread(pixels, 1, BYTES, src) == BYTES;
    fclose(src);
    if (!valid) { fprintf(stderr, "KBBL invalid artwork\n"); return 1; }
    if (check) {
        printf("KBBL preflight passed: %ux%u, %u bpp, stride %u, red offset %u\n",
               v.xres, v.yres, v.bits_per_pixel, f.line_length, v.red.offset);
        return 0;
    }
    if (v.red.offset == 0) {
        for (size_t i = 0; i < WIDTH * HEIGHT; ++i) {
            uint32_t p = pixels[i];
            pixels[i] = (p & 0xff00ff00u) | ((p & 255u) << 16) | ((p >> 16) & 255u);
        }
    }
    void *fb = mmap(NULL, BYTES, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (fb == MAP_FAILED) { perror("KBBL mmap"); return 1; }
    if (stopping || access(air, F_OK) == 0) {
        munmap(fb, BYTES);
        return 0;
    }
    memcpy(fb, pixels, BYTES);
    fprintf(stderr, "KBBL card drawn monotonic=%.3f red_offset=%u\n", now(), v.red.offset);
    int flag = open(visible, O_CREAT | O_EXCL | O_WRONLY, 0644);
    if (flag >= 0) close(flag);
    else perror("KBBL console marker");

    /* Sleep off the playback path. Let OMX cover the card before clearing the
     * underlying plane, so the card cannot reappear between later episodes. */
    double deadline = now() + limit;
    const struct timespec tick = {0, 100000000};
    while (!stopping && now() < deadline && access(air, F_OK) != 0)
        nanosleep(&tick, NULL);
    if (!stopping && access(air, F_OK) == 0) {
        fprintf(stderr, "KBBL handoff monotonic=%.3f\n", now());
        double until = now() + grace;
        while (!stopping && now() < until) nanosleep(&tick, NULL);
    }
    for (size_t i = 0; i < WIDTH * HEIGHT; ++i) pixels[i] = 0xff000000u;
    memcpy(fb, pixels, BYTES);
    munmap(fb, BYTES);
    if (flag >= 0) unlink(visible);
    fprintf(stderr, "KBBL card cleared monotonic=%.3f\n", now());
    return 0;
}

int main(int argc, char **argv) {
    int check = argc == 3 && strcmp(argv[1], "--check") == 0;
    if (argc != 1 && !check) return 2;
    signal(SIGTERM, stop);
    signal(SIGINT, stop);
    int fd = open("/dev/fb0", check ? O_RDONLY : O_RDWR);
    if (fd < 0) { perror("KBBL /dev/fb0"); return 1; }
    int status = run_card(fd, check ? argv[2] : CARD, ACTIVE, ON_AIR, 75.0, 3.0, check);
    close(fd);
    return status;
}
