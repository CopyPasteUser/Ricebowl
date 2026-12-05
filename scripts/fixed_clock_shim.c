/* Test-only LD_PRELOAD shim: freezes the wall clock of ONE process at the Unix
 * time in RICEBOWL_TEST_FIXED_EPOCH (seconds, UTC). Monotonic clocks, timers and
 * every other process keep real time. Without the variable it is a no-op.
 *
 * Used by scripts/smoke_luna_hidpi.sh so the taskbar clock shows the same digits
 * in the 1x reference and in every scaled capture, and on every run: the edge
 * sharpness of "3:23 PM" and "10:30 AM" differ by several percent at a fractional
 * scale (stems that land on a pixel boundary or not), which made that pixel gate
 * depend on the time of day instead of on whether the buffer is painted at scale.
 * Build: cc -shared -fPIC -o fixed_clock.so fixed_clock_shim.c
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>

static long fixed_epoch(void) {
    const char *value = getenv("RICEBOWL_TEST_FIXED_EPOCH");
    return value && *value ? atol(value) : -1;
}

int clock_gettime(clockid_t clock, struct timespec *out) {
    static int (*real)(clockid_t, struct timespec *);
    if (!real) real = (int (*)(clockid_t, struct timespec *))dlsym(RTLD_NEXT, "clock_gettime");
    int result = real(clock, out);
    long fixed = fixed_epoch();
    if (result == 0 && fixed >= 0 && (clock == CLOCK_REALTIME || clock == CLOCK_REALTIME_COARSE))
        out->tv_sec = fixed;
    return result;
}

time_t time(time_t *out) {
    struct timespec now;
    clock_gettime(CLOCK_REALTIME, &now);
    if (out) *out = now.tv_sec;
    return now.tv_sec;
}

int gettimeofday(struct timeval *out, void *zone) {
    struct timespec now;
    (void)zone;
    clock_gettime(CLOCK_REALTIME, &now);
    if (out) {
        out->tv_sec = now.tv_sec;
        out->tv_usec = now.tv_nsec / 1000;
    }
    return 0;
}
