#!/bin/bash
# Headless labwc must survive a client that drags the same data source twice.
# Usage: smoke_compositor_drag.sh [directory with libwlroots.so.12]
# The virtual-pointer protocol file comes from the wlroots source tree:
# set WLR_PROTOCOL to wlr-virtual-pointer-unstable-v1.xml.
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
library=${1:-/usr/lib/ricebowl-wlroots}
: "${WLR_PROTOCOL:?path to wlr-virtual-pointer-unstable-v1.xml}"
work=$(mktemp -d /tmp/rb-drag.XXXX)
trap 'rm -r -- "$work"' EXIT
chmod 700 "$work"
make_protocol() {
    wayland-scanner client-header "$1" "$work/$2.h"
    wayland-scanner private-code "$1" "$work/$2.c"
}
make_protocol "$(pkg-config --variable=pkgdatadir wayland-protocols)/stable/xdg-shell/xdg-shell.xml" xdg-shell
make_protocol "$WLR_PROTOCOL" virtual-pointer
cc -O1 -Wno-incompatible-pointer-types -I"$work" -o "$work/drag" \
    "$here/../tests/native/drag_twice.c" "$work"/*.c -lwayland-client
ulimit -c 0
for mode in '' --while-dragging; do
    env -u DISPLAY -u WAYLAND_DISPLAY -u LABWC_PID XDG_RUNTIME_DIR="$work" HOME="$work" \
        XDG_CONFIG_HOME="$work" WLR_BACKENDS=headless WLR_RENDERER=pixman \
        WLR_LIBINPUT_NO_DEVICES=1 LD_LIBRARY_PATH="$library" \
        timeout 25 labwc -C "$work" -S "$work/drag $mode" >"$work/log" 2>&1 || true
    grep -q '^PASS' "$work/log" || { grep FAIL "$work/log" || tail -n 5 "$work/log"; exit 1; }
done
echo 'PASS: compositor survives repeated drags'
