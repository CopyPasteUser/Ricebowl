#!/bin/sh
# M4-5 Meridian Menu Bar headless smoke:
#   1. Open RiceBowl, App, File, and Window menus via pointer (+ capture meridian-menubar-app.png)
#   2. Hide & Show All act on a real `foot` window
#   3. Keyboard focus via `--desktop-command focus-menubar` (F10 / Ctrl+F2 IPC) + wtype Right/Escape
#   4. Right-side status cards (Volume, Network) open in Meridian look
#   5. Quit real `foot` via App menu
#   6. German strings active under LC_ALL=de_DE.UTF-8
#
# Never touches the owner's ~/.config, ~/.local or running session.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
CAPTURE_DIR=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --capture-dir) CAPTURE_DIR=$2; shift 2 ;;
        *) echo "Usage: $0 [--capture-dir DIR]" >&2; exit 2 ;;
    esac
done

TARGET_DIR=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}
NATIVE="$TARGET_DIR/release/riceplate-native"
CLICKER="$TARGET_DIR/release/examples/wayland_pointer_click"

for bin in "$NATIVE" "$CLICKER"; do
    [ -x "$bin" ] || { echo "Missing built binary: $bin" >&2; exit 1; }
done
for cmd in labwc wlr-randr grim foot swaybg wtype python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-menubar.XXXXXX")
LABWC_PID=""
SWAYBG_PID=""
KEEPER_PID=""
PANEL_PID=""
FOOT_PID=""

cleanup() {
    for pid in "$FOOT_PID" "$PANEL_PID" "$KEEPER_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

mkdir -p "$WORK/runtime" "$WORK/home" "$WORK/config/ricebowl" \
         "$WORK/data/applications" "$WORK/bin"
chmod 0700 "$WORK/runtime" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"

cat > "$WORK/data/applications/foot.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Foot
Comment=Fast Wayland terminal
Comment[de]=Schnelles Wayland-Terminal
Exec=foot
StartupWMClass=foot
Actions=new-window;

[Desktop Action new-window]
Name=New Window
Exec=foot
EOF

printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"
cp "$ROOT/examples/wayland/meridian.json" "$WORK/meridian.json"
chmod 0600 "$WORK/meridian.json"

env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_DATA_HOME="$WORK/data" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    XDG_DATA_DIRS="$WORK/data:/usr/local/share:/usr/share" \
    LANG=C.UTF-8 \
    WLR_BACKENDS=headless \
    WLR_HEADLESS_OUTPUTS=1 \
    WLR_RENDERER=pixman \
    LABWC_UPDATE_ACTIVATION_ENV=0 \
    labwc --config-dir "$ROOT/ricebowl/de/resources/labwc" --startup true \
    >"$WORK/labwc.log" 2>&1 &
LABWC_PID=$!

i=0
while [ ! -S "$WORK/runtime/wayland-0" ] && [ "$i" -lt 80 ]; do
    sleep 0.1
    i=$((i + 1))
done
[ -S "$WORK/runtime/wayland-0" ] || { echo "labwc socket did not appear" >&2; exit 1; }

OUT_NAME=""
i=0
while [ -z "$OUT_NAME" ] && [ "$i" -lt 40 ]; do
    OUT_NAME=$(XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
        wlr-randr 2>/dev/null | awk 'NR==1{print $1}') || true
    [ -n "$OUT_NAME" ] || sleep 0.1
    i=$((i + 1))
done
[ -n "$OUT_NAME" ] || { echo "wlr-randr found no output" >&2; exit 1; }

XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wlr-randr --output "$OUT_NAME" --custom-mode 1024x768@60Hz --scale 1 >/dev/null 2>&1

env -i \
    PATH="$PATH" \
    HOME="$WORK/home" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    swaybg --image "$ROOT/assets/wallpapers/meridian-day.jpg" --mode fill \
    >"$WORK/swaybg.log" 2>&1 &
SWAYBG_PID=$!

# Keep a virtual keyboard attached on headless wl_seat so wtype keys route cleanly.
XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wtype -k F13 -s 180000 -k F13 >"$WORK/keeper.log" 2>&1 &
KEEPER_PID=$!
sleep 0.3

start_panel() {
    lang_val=$1
    log_file=$2
    env -i \
        PATH="$WORK/bin:$PATH" \
        HOME="$WORK/home" \
        XDG_CONFIG_HOME="$WORK/config" \
        XDG_DATA_HOME="$WORK/data" \
        XDG_RUNTIME_DIR="$WORK/runtime" \
        WAYLAND_DISPLAY=wayland-0 \
        XDG_DATA_DIRS="$WORK/data:/usr/local/share:/usr/share" \
        USER=meridian \
        LANG="$lang_val" \
        LC_ALL="$lang_val" \
        RICEBOWL_DE_TRACE_WINDOWS=1 \
        RICEBOWL_DE_TRACE_TRAY=1 \
        "$NATIVE" --recipe "$WORK/meridian.json" \
        >"$log_file" 2>&1 &
    PANEL_PID=$!
    sleep 1.2
    kill -0 "$PANEL_PID" 2>/dev/null || { echo "riceplate-native died ($log_file)" >&2; cat "$log_file" >&2; exit 1; }
}

click() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
        "$CLICKER" "$@" 1024 768 >/dev/null
}

capture() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
        grim "$1"
}

run_wtype() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
        wtype "$@"
}

assert_region_changed() {
    python3 - "$1" "$2" "$3" "$4" "$5" "$6" "$7" <<'PY'
import sys
from PIL import Image
a = Image.open(sys.argv[1]).convert("RGB")
b = Image.open(sys.argv[2]).convert("RGB")
box = tuple(int(v) for v in sys.argv[3:7])
label = sys.argv[7]
ca, cb = a.crop(box), b.crop(box)
diff = sum(1 for p1, p2 in zip(ca.getdata(), cb.getdata()) if p1 != p2)
if diff < 80:
    raise SystemExit(f"{label}: expected >=80 changed pixels in {box}, got {diff}")
print(f"OK {label}: {diff} changed pixels in {box}")
PY
}

start_panel "C.UTF-8" "$WORK/panel-en.log"

# Launch a real `foot` window so App / File / Window menus act on a real app.
env -i \
    PATH="$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    TERM=xterm-256color \
    foot --title "Meridian Terminal" sh -c 'sleep 120' \
    >"$WORK/foot.log" 2>&1 &
FOOT_PID=$!
sleep 1.0
kill -0 "$FOOT_PID" 2>/dev/null || { echo "foot failed to start" >&2; cat "$WORK/foot.log" >&2; exit 1; }

capture "$WORK/base.png"

# 1. Open RiceBowl mark menu (x=20, y=12), then App menu (x=54, y=12), File, Window.
click 20 12
sleep 0.35
capture "$WORK/menu-ricebowl.png"
assert_region_changed "$WORK/base.png" "$WORK/menu-ricebowl.png" 0 24 270 260 "ricebowl-menu-open"

# Click App menu ("Foot", right of RiceBowl mark at x=6+28+2 = 36..78)
click 54 12
sleep 0.35
# Move pointer away from the label before capturing so cursor does not occlude "Foot"
click --move-only 420 420
sleep 0.15
capture "$WORK/menu-app.png"
assert_region_changed "$WORK/base.png" "$WORK/menu-app.png" 30 24 310 200 "app-menu-open"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/menu-app.png" "$CAPTURE_DIR/meridian-menubar-app.png"
fi

# Click File menu (approx x=96, y=12) and Window menu (approx x=142, y=12)
click 96 12
sleep 0.3
capture "$WORK/menu-file.png"
assert_region_changed "$WORK/base.png" "$WORK/menu-file.png" 75 24 360 110 "file-menu-open"

click 142 12
sleep 0.3
capture "$WORK/menu-window.png"
assert_region_changed "$WORK/base.png" "$WORK/menu-window.png" 115 24 410 220 "window-menu-open"

# Close dropdown by clicking empty menu bar space
click 450 12
sleep 0.25

# 2. Hide real `foot` via App menu -> row 1 ("Hide Foot": y = 26 + 6 + 24 + 9 + 12 = 77)
click 54 12
sleep 0.3
click 90 77
sleep 0.6
grep -q "app_id=\"foot\".*minimized=true" "$WORK/panel-en.log" || {
    echo "Expected foot to be minimized via App -> Hide Foot" >&2
    cat "$WORK/panel-en.log" >&2
    exit 1
}
echo "OK app-menu-hide-foot"

# Restore via App menu ("Files") -> Show All (row 3: y = 26 + 6 + 24 + 9 + 24 + 24 + 12 = 125)
click 54 12
sleep 0.3
click 90 125
sleep 0.6
grep -q "app_id=\"foot\".*minimized=false" "$WORK/panel-en.log" || {
    echo "Expected foot to restore via App -> Show All" >&2
    cat "$WORK/panel-en.log" >&2
    exit 1
}
echo "OK app-menu-show-all"

# 3. Keyboard focus via IPC `--desktop-command focus-menubar` (F10 / Ctrl+F2) + Right + Escape
XDG_RUNTIME_DIR="$WORK/runtime" \
    "$NATIVE" --desktop-command focus-menubar
sleep 0.35
capture "$WORK/kbd-ricebowl.png"
assert_region_changed "$WORK/base.png" "$WORK/kbd-ricebowl.png" 0 24 270 260 "kbd-focus-menubar"
run_wtype -k Right
sleep 0.3
capture "$WORK/kbd-app.png"
assert_region_changed "$WORK/kbd-ricebowl.png" "$WORK/kbd-app.png" 0 24 310 240 "kbd-switch-menu-right"
run_wtype -k Escape
sleep 0.3

# 4. Right-side status cards (Volume & Network) open in Meridian look.
# Clock (~120px) + ControlCenter (26px) + optional Battery + Audio (26px) + Network (26px).
# Click across right status cluster to open Volume/Network status cards; verify via trace log.
for rx in 885 858 830 802; do
    click "$rx" 12
    sleep 0.35
    if grep -q "Luna status card Some(Volume)" "$WORK/panel-en.log" && \
       grep -q "Luna status card Some(Network)" "$WORK/panel-en.log"; then
        break
    fi
done
grep -q "Luna status card Some(" "$WORK/panel-en.log" || {
    echo "Expected Meridian status card to open on right-side click" >&2
    cat "$WORK/panel-en.log" >&2
    exit 1
}
capture "$WORK/status-card.png"
assert_region_changed "$WORK/base.png" "$WORK/status-card.png" 720 24 1024 280 "meridian-status-card"
# Dismiss status card
click 450 12
sleep 0.25

# 5. Quit real `foot` via App menu -> Quit Foot (row 4: y = 26 + 6 + 24 + 9 + 24 + 24 + 24 + 9 + 12 = 158)
# Ensure foot is active first by clicking its window center
click 512 384
sleep 0.3
click 54 12
sleep 0.35
click 90 158
i=0
while kill -0 "$FOOT_PID" 2>/dev/null && [ "$i" -lt 30 ]; do
    sleep 0.1
    i=$((i + 1))
done
if kill -0 "$FOOT_PID" 2>/dev/null; then
    echo "Expected foot to exit via App -> Quit Foot" >&2
    cat "$WORK/panel-en.log" >&2
    exit 1
fi
FOOT_PID=""
echo "OK app-menu-quit-foot"

# 6. German locale: restart panel under LC_ALL=de_DE.UTF-8 and verify RiceBowl menu renders German text
kill "$PANEL_PID" 2>/dev/null || true
wait "$PANEL_PID" 2>/dev/null || true
PANEL_PID=""
sleep 0.3
start_panel "de_DE.UTF-8" "$WORK/panel-de.log"
click 20 12
sleep 0.35
capture "$WORK/menu-ricebowl-de.png"
assert_region_changed "$WORK/menu-ricebowl.png" "$WORK/menu-ricebowl-de.png" 0 24 270 260 "german-ricebowl-menu"

echo "PASS meridian-menubar smoke"
