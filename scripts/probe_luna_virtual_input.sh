#!/bin/sh
# Evidence probe, NOT a smoke and not a CI step: can this machine (the disposable
# nspawn CI root, as the unprivileged rbdev user) create or inject a virtual
# touch or pen device for a real labwc? It records the facts and always exits 0.
# Nothing here opens a device on the host: inside the CI root /dev/uinput does not
# exist, and binding the host's /dev/uinput into the root would create a global
# kernel input device that the host's own X/Wayland session would pick up, so it
# is deliberately not attempted.
# Usage: probe_luna_virtual_input.sh [OUTFILE]   (default: stdout)
set -u
out=${1:-/dev/stdout}
exec >"$out" 2>&1
say() { printf '\n== %s\n' "$*"; }

say "identity and kernel"
id; uname -sr
say "uinput and evdev nodes visible in this root"
ls -l /dev/uinput 2>&1; ls -l /dev/input 2>&1 | head -5
say "opening /dev/uinput for write (what evemu-device, python-evdev, ydotool, libevdev need)"
/usr/bin/python3 - <<'PY'
import os
try:
    os.close(os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK))
    print("opened")
except OSError as error:
    print("open failed: %s (errno %s)" % (error.strerror, error.errno))
PY
say "evemu-device against a minimal absolute-touch description"
if command -v evemu-device >/dev/null 2>&1; then
    desc=$(mktemp)
    cat >"$desc" <<'EOF_DESC'
# EVEMU 1.3
N: probe touch
I: 0003 0001 0001 0001
P: 02 00 00 00 00 00 00 00
B: 00 0b 00 00 00 00 00 00 00
B: 01 4a 01 00 00 00 00 00 00
B: 03 00 00 00 00 00 00 00 00
A: 00 0 1023 0 0 0
A: 01 0 1023 0 0 0
EOF_DESC
    status=0
    timeout 5 evemu-device "$desc" >"$desc.out" 2>&1 || status=$?
    head -3 "$desc.out"
    echo "exit status: $status"
    rm -f "$desc" "$desc.out"
else
    echo "evemu-device is not installed"
fi

say "what a headless labwc offers a Wayland client for injecting input"
labwc --version 2>&1 | head -1
runtime=$(mktemp -d); chmod 0700 "$runtime"
cleanup() { kill "$keeper" "$compositor" 2>/dev/null; wait "$keeper" "$compositor" 2>/dev/null; rm -rf -- "$runtime"; }
keeper=; compositor=
trap cleanup EXIT
mkdir -m 0700 "$runtime/config"
XDG_RUNTIME_DIR=$runtime XDG_CONFIG_HOME=$runtime/config WLR_BACKENDS=headless \
    WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman labwc >"$runtime/labwc.log" 2>&1 &
compositor=$!
i=0; while [ "$i" -lt 50 ] && [ ! -S "$runtime/wayland-0" ]; do i=$((i + 1)); sleep 0.2; done
export XDG_RUNTIME_DIR=$runtime WAYLAND_DISPLAY=wayland-0
wtype -k F13 -s 20000 -k F13 >/dev/null 2>&1 &
keeper=$!
sleep 0.5
if command -v wayland-info >/dev/null 2>&1; then
    wayland-info >"$runtime/info.txt" 2>&1
    echo "-- globals that can inject or describe input:"
    grep -E "interface: '(wl_seat|zwlr_virtual_pointer_manager_v1|zwp_virtual_keyboard_manager_v1|zwp_tablet_manager_v2|zwp_pointer_gestures_v1|zwp_relative_pointer_manager_v1|zxdg_|ext_)" "$runtime/info.txt" \
        | sed 's/^[[:space:]]*//' | sort
    echo "-- wl_seat capabilities as advertised by labwc:"
    grep -A6 "interface: 'wl_seat'" "$runtime/info.txt" | grep -E "capabilities|name" | sed 's/^[[:space:]]*//'
    echo "-- any virtual touch / virtual tablet / libei style global:"
    grep -iE "virtual_touch|virtual_tablet|ei_|input_method_v2|text_input" "$runtime/info.txt" | sed 's/^[[:space:]]*//' | sort -u
else
    echo "wayland-info is not installed"
fi
echo
echo "-- labwc source (0.7.x): virtual devices it implements, from src/seat.c"
for tree in /opt/labwc-sg5-src; do
    if [ -r "$tree/src/seat.c" ]; then
        grep -nE "virtual_(pointer|keyboard|touch)" "$tree/src/seat.c" | grep -E "wlr_virtual_[a-z]+_manager|_new\b" | head -8
    fi
done
exit 0
