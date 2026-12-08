/* Test-only LD_PRELOAD shim: redirects reads under /sys/class/power_supply to
 * the directory in RICEBOWL_TEST_POWER_SUPPLY_DIR for ONE process, so headless
 * reference captures do not depend on a laptop's live battery percentage or
 * discharge rate. Without the variable it is a no-op.
 *
 * Build: cc -shared -fPIC -o fixed_power.so fixed_power_shim.c -ldl
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <limits.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char PREFIX[] = "/sys/class/power_supply";

static const char *rewrite_path(const char *path, char *buf, size_t size) {
    const char *base = getenv("RICEBOWL_TEST_POWER_SUPPLY_DIR");
    size_t plen = sizeof(PREFIX) - 1;
    if (!base || base[0] != '/' || !path) return path;
    if (strncmp(path, PREFIX, plen) != 0) return path;
    if (path[plen] != '\0' && path[plen] != '/') return path;
    int n = snprintf(buf, size, "%s%s", base, path + plen);
    if (n < 0 || (size_t)n >= size) return path;
    return buf;
}

DIR *opendir(const char *name) {
    static DIR *(*real)(const char *);
    if (!real) real = (DIR *(*)(const char *))dlsym(RTLD_NEXT, "opendir");
    char buf[PATH_MAX];
    return real(rewrite_path(name, buf, sizeof(buf)));
}

int open(const char *path, int flags, ...) {
    static int (*real)(const char *, int, ...);
    if (!real) real = (int (*)(const char *, int, ...))dlsym(RTLD_NEXT, "open");
    char buf[PATH_MAX];
    const char *target = rewrite_path(path, buf, sizeof(buf));
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        mode_t mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real(target, flags, mode);
    }
    return real(target, flags);
}

int open64(const char *path, int flags, ...) {
    static int (*real)(const char *, int, ...);
    if (!real) real = (int (*)(const char *, int, ...))dlsym(RTLD_NEXT, "open64");
    char buf[PATH_MAX];
    const char *target = rewrite_path(path, buf, sizeof(buf));
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        mode_t mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real(target, flags, mode);
    }
    return real(target, flags);
}

int openat(int dirfd, const char *path, int flags, ...) {
    static int (*real)(int, const char *, int, ...);
    if (!real) real = (int (*)(int, const char *, int, ...))dlsym(RTLD_NEXT, "openat");
    char buf[PATH_MAX];
    const char *target = rewrite_path(path, buf, sizeof(buf));
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        mode_t mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real(dirfd, target, flags, mode);
    }
    return real(dirfd, target, flags);
}

int openat64(int dirfd, const char *path, int flags, ...) {
    static int (*real)(int, const char *, int, ...);
    if (!real) real = (int (*)(int, const char *, int, ...))dlsym(RTLD_NEXT, "openat64");
    char buf[PATH_MAX];
    const char *target = rewrite_path(path, buf, sizeof(buf));
    if (flags & (O_CREAT | O_TMPFILE)) {
        va_list ap;
        va_start(ap, flags);
        mode_t mode = (mode_t)va_arg(ap, int);
        va_end(ap);
        return real(dirfd, target, flags, mode);
    }
    return real(dirfd, target, flags);
}
