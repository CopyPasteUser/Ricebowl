/* Prints what the compositor's REAL seat keyboard produces for evdev KEY_Z (44)
 * in the keymap it currently sends to clients: "y" on a German layout, "z" on
 * a US one. Used by scripts/smoke_luna_keyboard_keymap.sh (P1-5) to show that a
 * live layout switch changed the compositor keymap, not just a state file.
 * Build: cc keymap_probe.c $(pkg-config --cflags --libs wayland-client xkbcommon)
 */
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>

static struct wl_keyboard *keyboard;
static int done;

static void on_keymap(void *data, struct wl_keyboard *kb, uint32_t format, int fd,
                      uint32_t size) {
    char *map = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
    struct xkb_context *context = xkb_context_new(0);
    struct xkb_keymap *keymap =
        xkb_keymap_new_from_string(context, map, XKB_KEYMAP_FORMAT_TEXT_V1, 0);
    struct xkb_state *state = xkb_state_new(keymap);
    char text[16];
    xkb_state_key_get_utf8(state, 44 + 8, text, sizeof text);
    printf("%s\n", text);
    done = 1;
}
static void ignore() {}
static const struct wl_keyboard_listener keyboard_listener = {
    on_keymap, ignore, ignore, ignore, ignore, ignore};
static void on_caps(void *data, struct wl_seat *seat, uint32_t caps) {
    if ((caps & WL_SEAT_CAPABILITY_KEYBOARD) && !keyboard) {
        keyboard = wl_seat_get_keyboard(seat);
        wl_keyboard_add_listener(keyboard, &keyboard_listener, NULL);
    }
}
static const struct wl_seat_listener seat_listener = {on_caps, ignore};
static void on_global(void *data, struct wl_registry *registry, uint32_t name,
                      const char *interface, uint32_t version) {
    if (!strcmp(interface, "wl_seat")) {
        struct wl_seat *seat = wl_registry_bind(registry, name, &wl_seat_interface, 5);
        wl_seat_add_listener(seat, &seat_listener, NULL);
    }
}
static const struct wl_registry_listener registry_listener = {on_global, ignore};

int main(void) {
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 2;
    wl_registry_add_listener(wl_display_get_registry(display), &registry_listener, NULL);
    for (int i = 0; i < 10 && !done; i++) wl_display_roundtrip(display);
    if (!done) {
        fprintf(stderr, "no keymap from the compositor seat\n");
        return 1;
    }
    return 0;
}
