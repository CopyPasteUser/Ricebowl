/* Starts drags from one window with a virtual pointer. The same data source is
 * used for several drags, which crashed labwc with an unpatched wlroots 0.17.
 * Exit status 0: the compositor still answers afterwards. */
#define _GNU_SOURCE
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include "virtual-pointer.h"
#include "xdg-shell.h"

static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct wl_seat *seat;
static struct wl_data_device_manager *manager;
static struct xdg_wm_base *shell;
static struct zwlr_virtual_pointer_manager_v1 *pointers;
static struct wl_surface *surface;
static uint32_t button_serial, enter_count, data_enter_count, pressed;
static struct wl_data_offer *offer;
static int width = 640, height = 480;

static void noop() {}
static void global(void *d, struct wl_registry *r, uint32_t name, const char *i, uint32_t v) {
	(void)d;
#define BIND(var, iface, ver) \
	if (!strcmp(i, iface.name)) var = wl_registry_bind(r, name, &iface, v < ver ? v : ver)
	BIND(compositor, wl_compositor_interface, 4);
	BIND(shm, wl_shm_interface, 1);
	BIND(seat, wl_seat_interface, 5);
	BIND(manager, wl_data_device_manager_interface, 3);
	BIND(shell, xdg_wm_base_interface, 1);
	BIND(pointers, zwlr_virtual_pointer_manager_v1_interface, 1);
}
static const struct wl_registry_listener registry_listener = {global, noop};

static void ping(void *d, struct xdg_wm_base *s, uint32_t serial) { (void)d; xdg_wm_base_pong(s, serial); }
static const struct xdg_wm_base_listener shell_listener = {ping};
static void configure(void *d, struct xdg_surface *s, uint32_t serial) {
	(void)d;
	xdg_surface_ack_configure(s, serial);
	int size = width * height * 4, fd = memfd_create("drag", 0);
	if (ftruncate(fd, size)) exit(3);
	struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, size);
	wl_surface_attach(surface, wl_shm_pool_create_buffer(pool, 0, width, height, width * 4, 1), 0, 0);
	wl_surface_commit(surface);
	close(fd);
}
static const struct xdg_surface_listener surface_listener = {configure};
static const struct xdg_toplevel_listener toplevel_listener = {noop, noop};

static void enter(void *d, struct wl_pointer *p, uint32_t s, struct wl_surface *w, wl_fixed_t x, wl_fixed_t y) {
	(void)d; (void)p; (void)s; (void)w; (void)x; (void)y; enter_count++;
}
static void button(void *d, struct wl_pointer *p, uint32_t s, uint32_t t, uint32_t b, uint32_t state) {
	(void)d; (void)p; (void)t; (void)b;
	if (state) { button_serial = s; pressed++; }
}
static const struct wl_pointer_listener pointer_listener = {enter, noop, noop, button, noop, noop, noop, noop, noop};

static void data_enter(void *d, struct wl_data_device *dev, uint32_t s, struct wl_surface *w, wl_fixed_t x, wl_fixed_t y, struct wl_data_offer *o) {
	(void)d; (void)dev; (void)w; (void)x; (void)y;
	offer = o; data_enter_count++;
	if (o) {
		wl_data_offer_accept(o, s, "text/plain");
		wl_data_offer_set_actions(o, WL_DATA_DEVICE_MANAGER_DND_ACTION_COPY, WL_DATA_DEVICE_MANAGER_DND_ACTION_COPY);
	}
}
static const struct wl_data_offer_listener offer_listener = {noop, noop, noop};
static void data_offer(void *d, struct wl_data_device *dev, struct wl_data_offer *o) {
	(void)d; (void)dev; wl_data_offer_add_listener(o, &offer_listener, NULL);
}
static const struct wl_data_device_listener device_listener = {data_offer, data_enter, noop, noop, noop, noop};
static const struct wl_data_source_listener source_listener = {noop, noop, noop, noop, noop, noop};

static struct wl_data_source *new_source(void) {
	struct wl_data_source *s = wl_data_device_manager_create_data_source(manager);
	wl_data_source_add_listener(s, &source_listener, NULL);
	wl_data_source_offer(s, "text/plain");
	wl_data_source_set_actions(s, WL_DATA_DEVICE_MANAGER_DND_ACTION_COPY);
	return s;
}
static void sync_or_die(struct wl_display *display, const char *what) {
	for (int i = 0; i < 4; i++) {
		if (wl_display_roundtrip(display) < 0) {
			fprintf(stderr, "FAIL: compositor gone after: %s\n", what);
			exit(1);
		}
		usleep(30000);
	}
}

int main(int argc, char **argv) {
	int nested = argc > 1 && !strcmp(argv[1], "--while-dragging");
	struct wl_display *display = wl_display_connect(NULL);
	if (!display) return 2;
	struct wl_registry *registry = wl_display_get_registry(display);
	wl_registry_add_listener(registry, &registry_listener, NULL);
	wl_display_roundtrip(display);
	if (!compositor || !shm || !seat || !manager || !shell || !pointers) return 2;
	xdg_wm_base_add_listener(shell, &shell_listener, NULL);
	struct zwlr_virtual_pointer_v1 *mouse = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(pointers, seat);
	wl_display_roundtrip(display);
	wl_pointer_add_listener(wl_seat_get_pointer(seat), &pointer_listener, NULL);
	struct wl_data_device *device = wl_data_device_manager_get_data_device(manager, seat);
	wl_data_device_add_listener(device, &device_listener, NULL);
	surface = wl_compositor_create_surface(compositor);
	struct xdg_surface *xdg = xdg_wm_base_get_xdg_surface(shell, surface);
	xdg_surface_add_listener(xdg, &surface_listener, NULL);
	struct xdg_toplevel *top = xdg_surface_get_toplevel(xdg);
	xdg_toplevel_add_listener(top, &toplevel_listener, NULL);
	wl_surface_commit(surface);
	sync_or_die(display, "window");

	struct wl_data_source *shared = new_source();
	uint32_t time = 1;
	for (int round = 0; round < 4; round++) {
		uint32_t before = pressed;
		zwlr_virtual_pointer_v1_motion_absolute(mouse, time++, 500 + round, 500, 1000, 1000);
		zwlr_virtual_pointer_v1_frame(mouse);
		sync_or_die(display, "motion");
		zwlr_virtual_pointer_v1_button(mouse, time++, BTN_LEFT, 1);
		zwlr_virtual_pointer_v1_frame(mouse);
		sync_or_die(display, "press");
		if (pressed == before) { fprintf(stderr, "FAIL: no button press arrived\n"); return 2; }
		struct wl_data_source *source = round < 3 ? shared : new_source();
		wl_data_device_start_drag(device, source, surface, NULL, button_serial);
		sync_or_die(display, "start_drag");
		if (nested) {
			wl_data_device_start_drag(device, new_source(), surface, NULL, button_serial);
			sync_or_die(display, "start_drag during a drag");
		}
		zwlr_virtual_pointer_v1_motion_absolute(mouse, time++, 520, 520, 1000, 1000);
		zwlr_virtual_pointer_v1_frame(mouse);
		sync_or_die(display, "drag motion");
		zwlr_virtual_pointer_v1_button(mouse, time++, BTN_LEFT, 0);
		zwlr_virtual_pointer_v1_frame(mouse);
		sync_or_die(display, "drop");
	}
	if (!data_enter_count) { fprintf(stderr, "FAIL: no drag started\n"); return 2; }
	printf("PASS: compositor survived (%u drag enters)\n", data_enter_count);
	return 0;
}
