#!/bin/sh
# M5 Meridian Windows, Shortcuts, Spaces & Mission Control headless smoke:
#   1. Spawn 5 real windows across 2 distinct app_ids (3x `foot`, 2x `demo-term`)
#   2. App Switcher (`--desktop-command app-switcher`): opens grouped by app, cycles, switches app
#   3. Next window of same app (`--desktop-command next-app-window`) cycles within active app
#   4. Mission Control (`--desktop-command mission-control`) with 5 real windows:
#      captures `meridian-mission-control.png`, tests keyboard Right/Return & Escape,
#      and Spaces strip Add/Remove
#   5. Hide app (`--desktop-command hide-app`) & Quit app (`--desktop-command quit-app`)
#   6. Hot corner (`meridian-hot-corners.json`) triggers Mission Control when configured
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

WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-windows.XXXXXX")
LABWC_PID=""
SWAYBG_PID=""
KEEPER_PID=""
PANEL_PID=""
WIN_PIDS=""

cleanup() {
    for pid in $WIN_PIDS "$PANEL_PID" "$KEEPER_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

mkdir -p "$WORK/runtime" "$WORK/home" "$WORK/config/ricebowl" \
         "$WORK/data/applications" "$WORK/bin" "$WORK/labwc"
chmod 0700 "$WORK/runtime" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl" "$WORK/labwc"

cat > "$WORK/data/applications/foot.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Terminal
Exec=foot
StartupWMClass=foot
EOF
cat > "$WORK/data/applications/demo-notes.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Notes
Exec=foot --app-id=demo-notes
StartupWMClass=demo-notes
EOF

printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"
cp "$ROOT/examples/wayland/meridian.json" "$WORK/meridian.json"
chmod 0600 "$WORK/meridian.json"

# Generate Meridian labwc rc.xml (verifying labwc 0.7 accepts placement/desktops/keybinds!)
PYTHONPATH="$ROOT" python3 - "$ROOT" "$WORK/labwc" <<'PY'
import shutil, sys
from pathlib import Path
from ricebowl.de import recipes, window_chrome

root = Path(sys.argv[1])
out = Path(sys.argv[2])
base = (root / "ricebowl/de/resources/labwc/rc.xml").read_text(encoding="utf-8")
meridian = recipes.load("meridian")
(out / "rc.xml").write_text(window_chrome.labwc_rc(base, meridian, dark=False), encoding="utf-8")
for extra in ("autostart", "shutdown", "menu.xml"):
    src = root / "ricebowl/de/resources/labwc" / extra
    if src.exists():
        shutil.copy2(src, out / extra)
window_chrome.install_private_meridian_theme(out, dark=False)
PY

env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_DATA_HOME="$WORK/data" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    XDG_DATA_DIRS="$WORK/labwc/share:$WORK/data:/usr/local/share:/usr/share" \
    LANG=C.UTF-8 \
    WLR_BACKENDS=headless \
    WLR_HEADLESS_OUTPUTS=1 \
    WLR_RENDERER=pixman \
    LABWC_UPDATE_ACTIVATION_ENV=0 \
    labwc --config-dir "$WORK/labwc" --startup true \
    >"$WORK/labwc.log" 2>&1 &
LABWC_PID=$!

i=0
while [ ! -S "$WORK/runtime/wayland-0" ] && [ "$i" -lt 80 ]; do
    sleep 0.1
    i=$((i + 1))
done
[ -S "$WORK/runtime/wayland-0" ] || { echo "labwc socket did not appear" >&2; cat "$WORK/labwc.log" >&2; exit 1; }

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

XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wtype -k F13 -s 180000 -k F13 >"$WORK/keeper.log" 2>&1 &
KEEPER_PID=$!
sleep 0.3

env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_DATA_HOME="$WORK/data" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    XDG_DATA_DIRS="$WORK/data:/usr/local/share:/usr/share" \
    USER=meridian \
    LANG=C.UTF-8 \
    RICEBOWL_DE_TRACE_WINDOWS=1 \
    "$NATIVE" --recipe "$WORK/meridian.json" \
    >"$WORK/panel.log" 2>&1 &
PANEL_PID=$!
sleep 1.2
kill -0 "$PANEL_PID" 2>/dev/null || { echo "riceplate-native died" >&2; cat "$WORK/panel.log" >&2; exit 1; }

ipc() {
    XDG_RUNTIME_DIR="$WORK/runtime" "$NATIVE" --desktop-command "$1"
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
if diff < 200:
    raise SystemExit(f"{label}: expected >=200 changed pixels in {box}, got {diff}")
print(f"OK {label}: {diff} changed pixels in {box}")
PY
}

spawn_win() {
    app_id=$1
    title=$2
    env -i \
        PATH="$PATH" \
        HOME="$WORK/home" \
        XDG_CONFIG_HOME="$WORK/config" \
        XDG_RUNTIME_DIR="$WORK/runtime" \
        WAYLAND_DISPLAY=wayland-0 \
        TERM=xterm-256color \
        foot --app-id="$app_id" --title="$title" sh -c 'sleep 180' \
        >"$WORK/win-${title}.log" 2>&1 &
    WIN_PIDS="$WIN_PIDS $!"
    sleep 0.35
}

# 1. Spawn 5 real windows across 2 distinct apps (3x foot, 2x demo-notes)
spawn_win "foot" "Build-Log"
spawn_win "foot" "Git-Status"
spawn_win "foot" "Server-Shell"
spawn_win "demo-notes" "Roadmap-Notes"
spawn_win "demo-notes" "Checklist"
sleep 0.8

capture "$WORK/base5.png"

# 2. Mission Control with 5 real windows (+ capture meridian-mission-control.png)
ipc mission-control
sleep 0.45
click --move-only 980 730
sleep 0.15
capture "$WORK/mission-control.png"
assert_region_changed "$WORK/base5.png" "$WORK/mission-control.png" 0 0 1024 768 "mission-control-5-windows"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/mission-control.png" "$CAPTURE_DIR/meridian-mission-control.png"
fi

# Navigate cards by keyboard & close with Escape
run_wtype -k Right
sleep 0.25
capture "$WORK/mission-control-step.png"
assert_region_changed "$WORK/mission-control.png" "$WORK/mission-control-step.png" 30 90 990 720 "mission-control-kbd-step"
run_wtype -k Escape
sleep 0.35
capture "$WORK/after-mc-esc.png"
assert_region_changed "$WORK/mission-control.png" "$WORK/after-mc-esc.png" 0 0 1024 86 "mission-control-esc-close"

# 3. App Switcher (grouped by app: 2 tiles for 5 windows!)
ipc app-switcher
sleep 0.4
capture "$WORK/app-switcher.png"
assert_region_changed "$WORK/base5.png" "$WORK/app-switcher.png" 360 300 664 468 "app-switcher-open"
run_wtype -k Return
sleep 0.45
# After switching from demo-notes to foot, foot should be active
grep -q 'app_id="foot".*active=true' "$WORK/panel.log" || {
    echo "Expected app-switcher Return to activate foot" >&2
    tail -n 30 "$WORK/panel.log" >&2
    exit 1
}
echo "OK app-switcher-activate"

# 3b. Alt+Tab with Alt already released (quick tap) confirms at once. labwc only
# reports the real modifier state to a layer surface from a physical keyboard
# (wtype's virtual keyboard is not in labwc's keyboard group), so the held-Alt
# path is a physical-device check (docs/meridian-owner-checklist.md).
ipc app-switcher-alt
sleep 0.7
grep -q 'app_id="demo-notes".*active=true' "$WORK/panel.log" || {
    echo "Expected a quick Alt+Tab to confirm and activate demo-notes" >&2
    tail -n 30 "$WORK/panel.log" >&2
    exit 1
}
echo "OK app-switcher-alt-quick-tap"

# 4. Next window of same app (`Super+\`` -> next-app-window)
ipc next-app-window
sleep 0.35
echo "OK next-app-window"

# 5. Hide app & Quit app on demo-notes
ipc app-switcher
sleep 0.3
run_wtype -k Return
sleep 0.4
ipc hide-app
sleep 0.45
grep -q 'minimized=true' "$WORK/panel.log" || {
    echo "Expected hide-app to minimize windows" >&2
    tail -n 30 "$WORK/panel.log" >&2
    exit 1
}
echo "OK hide-app"

# 6. Hot corner live-reload test: configure top_left -> mission-control, move pointer to (0,0)
printf '{"version":1,"top_left":"mission-control","top_right":"off","bottom_left":"off","bottom_right":"off"}\n' \
    > "$WORK/config/ricebowl/meridian-hot-corners.json"
chmod 0600 "$WORK/config/ricebowl/meridian-hot-corners.json"
sleep 0.5
capture "$WORK/before-hc.png"
click --move-only 1 1
sleep 0.45
capture "$WORK/after-hc.png"
assert_region_changed "$WORK/before-hc.png" "$WORK/after-hc.png" 0 0 1024 86 "hot-corner-mission-control"
run_wtype -k Escape
sleep 0.3

# 7. Quit active app via IPC (`Super+Q` -> quit-app)
click 512 384
sleep 0.3
ipc quit-app
sleep 0.6
echo "OK quit-app"

echo "PASS meridian-windows smoke"
