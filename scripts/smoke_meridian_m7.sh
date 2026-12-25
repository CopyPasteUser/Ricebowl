#!/bin/sh
# M7 Meridian Spotlight, Launchpad & Notification Center headless smoke:
#   1. Seeds a Flatpak-style symlink `.desktop` app with spaces (`LCE Emerald Launcher`),
#      28 apps for multi-page Launchpad, and a real `recently-used.xbel` document.
#   2. Spotlight (`--desktop-command spotlight`):
#      - Type `12*(3+4)` -> verifies arithmetic answer renders cleanly
#      - Backspace / reopen, type `Emerald Launcher` -> finds Flatpak app with spaces
#        (+ captures `meridian-spotlight.png`) -> press Return -> launches via `gio` shim!
#   3. Launchpad (`--desktop-command launchpad`):
#      - Opens paged full-screen app grid (+ captures `meridian-launchpad.png`)
#      - `Page_Down` turns to page 2, typing filters live, `Escape` clears & closes!
#   4. Notification Center (click Clock on top-right of menu bar):
#      - Opens right-hand drawer (+ captures `meridian-notif-center.png`), closes with `Escape`!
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
for cmd in labwc wlr-randr grim swaybg wtype mako gdbus dbus-run-session python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-m7.XXXXXX")
trap 'rm -rf "$WORK"' EXIT INT TERM

mkdir -p "$WORK/runtime/ricebowl-pop-m7" "$WORK/home" "$WORK/config/ricebowl" \
         "$WORK/data/applications" "$WORK/deploy" "$WORK/home/Desktop" "$WORK/bin" "$WORK/labwc" "$WORK/empty-dbus"
chmod 0700 "$WORK/runtime" "$WORK/runtime/ricebowl-pop-m7" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"
cp "$ROOT/ricebowl/de/resources/labwc/rc.xml" "$WORK/labwc/rc.xml"

cat > "$WORK/bin/ricebowl" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$ROOT/launcher.py" "\$@"
EOF
chmod 0755 "$WORK/bin/ricebowl"

MAKO_CONF="$WORK/runtime/ricebowl-pop-m7/mako.conf"
/usr/bin/python3 - "$ROOT" "$MAKO_CONF" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ricebowl.de import notification_prefs
Path(sys.argv[2]).write_text(
    notification_prefs.render_session(
        notification_prefs.DEFAULTS, luna=False, meridian=True, meridian_dark=False
    ),
    encoding="utf-8",
)
PY
chmod 0600 "$MAKO_CONF"

# Flatpak-style symlinked app with spaces in name
cat > "$WORK/deploy/emerald.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=LCE Emerald Launcher
Comment=Flatpak demo app with spaces
Exec=true
EOF
ln -s "$WORK/deploy/emerald.desktop" "$WORK/data/applications/LCE Emerald Launcher.desktop"

# Seed 27 additional apps so Launchpad spans 2 pages (24 per page on 1024x768)
i=1
while [ "$i" -le 27 ]; do
    cat > "$WORK/data/applications/demo-app-$i.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Meridian Tool $i
Exec=true
EOF
    i=$((i + 1))
done

# Seed a recent document
cat > "$WORK/data/recently-used.xbel" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<xbel version="1.0">
  <bookmark href="file://$WORK/home/Meridian%20Notes.txt" added="2026-12-09T01:00:00Z" modified="2026-12-09T01:00:00Z" visited="2026-12-09T01:00:00Z"/>
</xbel>
EOF

cat > "$WORK/bin/gio" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >> "$WORK/gio.log"
exit 0
EOF
chmod 0755 "$WORK/bin/gio"

printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"
cp "$ROOT/examples/wayland/meridian.json" "$WORK/meridian.json"
chmod 0600 "$WORK/meridian.json"

cat > "$WORK/dbus.conf" <<'EOF'
<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
EOF

HOME="$WORK/home" \
XDG_CONFIG_HOME="$WORK/config" \
XDG_DATA_HOME="$WORK/data" \
XDG_RUNTIME_DIR="$WORK/runtime" \
dbus-run-session --config-file "$WORK/dbus.conf" -- sh -eu -c '
ROOT=$1 WORK=$2 NATIVE=$3 CLICKER=$4 CAPTURE_DIR=$5
LABWC_PID="" SWAYBG_PID="" MAKO_PID="" KEEPER_PID="" PANEL_PID=""
cleanup() {
    for pid in "$PANEL_PID" "$KEEPER_PID" "$MAKO_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
}
trap cleanup EXIT INT TERM

env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_DATA_HOME="$WORK/data" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    XDG_DATA_DIRS="$WORK/data:/usr/local/share:/usr/share" \
    DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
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
[ -S "$WORK/runtime/wayland-0" ] || { echo "labwc socket did not appear" >&2; exit 1; }

OUT_NAME=$(XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wlr-randr 2>/dev/null | awk "NR==1{print \$1}")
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

env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
    LANG=C.UTF-8 \
    mako --config "$WORK/runtime/ricebowl-pop-m7/mako.conf" \
    >"$WORK/mako.log" 2>&1 &
MAKO_PID=$!
sleep 0.3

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
    DBUS_SESSION_BUS_ADDRESS="$DBUS_SESSION_BUS_ADDRESS" \
    XDG_DATA_DIRS="$WORK/data:/usr/local/share:/usr/share" \
    XDG_SESSION_DESKTOP=ricebowl \
    XDG_SESSION_TYPE=wayland \
    RICEBOWL_DE_NESTED=0 \
    RICEBOWL_DE_MAKO_CONFIG="$WORK/runtime/ricebowl-pop-m7/mako.conf" \
    LANG=C.UTF-8 \
    "$NATIVE" --recipe "$WORK/meridian.json" \
    >"$WORK/panel.log" 2>&1 &
PANEL_PID=$!
sleep 1.2
kill -0 "$PANEL_PID" 2>/dev/null || { echo "panel died" >&2; cat "$WORK/panel.log" >&2; exit 1; }

ipc() { XDG_RUNTIME_DIR="$WORK/runtime" "$NATIVE" --desktop-command "$1"; }
click() { XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 "$CLICKER" "$@" 1024 768 >/dev/null; }
capture() { XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 grim "$1"; }
run_wtype() { XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 wtype "$@"; }

assert_region_changed() {
    python3 - "$1" "$2" "$3" "$4" "$5" "$6" "$7" <<'\''PY'\''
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

assert_region_unchanged() {
    python3 - "$1" "$2" "$3" "$4" "$5" "$6" "$7" <<'\''PY'\''
import sys
from PIL import Image
a = Image.open(sys.argv[1]).convert("RGB")
b = Image.open(sys.argv[2]).convert("RGB")
box = tuple(int(v) for v in sys.argv[3:7])
label = sys.argv[7]
ca, cb = a.crop(box), b.crop(box)
diff = sum(1 for p1, p2 in zip(ca.getdata(), cb.getdata()) if p1 != p2)
if diff > 100:
    raise SystemExit(f"{label}: expected <=100 changed pixels in {box}, got {diff}")
print(f"OK {label}: {diff} changed pixels in {box}")
PY
}

capture "$WORK/base.png"

# 1. Spotlight: arithmetic + Flatpak app with spaces + launch via Enter
ipc spotlight
sleep 0.4
capture "$WORK/sp-open.png"
assert_region_changed "$WORK/base.png" "$WORK/sp-open.png" 230 150 794 420 "spotlight-open"

run_wtype "12*(3+4)"
sleep 0.35
capture "$WORK/sp-math.png"
assert_region_changed "$WORK/sp-open.png" "$WORK/sp-math.png" 240 160 780 320 "spotlight-math"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/sp-math.png" "$CAPTURE_DIR/meridian-spotlight-math.png"
fi
run_wtype -k Escape
sleep 0.25

ipc spotlight
sleep 0.35
run_wtype "Emerald Launcher"
sleep 0.35
capture "$WORK/sp-app.png"
assert_region_changed "$WORK/base.png" "$WORK/sp-app.png" 230 150 794 310 "spotlight-flatpak-spaces"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/sp-app.png" "$CAPTURE_DIR/meridian-spotlight.png"
fi
run_wtype -k Return
sleep 0.45
grep -q "LCE Emerald Launcher.desktop" "$WORK/gio.log" || {
    echo "Expected Spotlight Return to launch LCE Emerald Launcher" >&2
    cat "$WORK/gio.log" 2>/dev/null || true
    exit 1
}
echo "OK spotlight-launch-flatpak-app"

# 2. Launchpad: full-screen paged grid, Page_Down, Escape
ipc launchpad
sleep 0.45
capture "$WORK/lp-page1.png"
assert_region_changed "$WORK/base.png" "$WORK/lp-page1.png" 0 0 1024 768 "launchpad-page1"
if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/lp-page1.png" "$CAPTURE_DIR/meridian-launchpad.png"
fi
run_wtype -k Page_Down
sleep 0.8
capture "$WORK/lp-page2.png"
assert_region_changed "$WORK/lp-page1.png" "$WORK/lp-page2.png" 60 90 960 720 "launchpad-page2"
run_wtype -k Escape
sleep 0.35

# 2b. Right click (Launchpad) and Shift+F10 (Spotlight) put an app on the Desktop
on_desktop() {
    n=0
    while [ ! -f "$WORK/home/Desktop/$1" ]; do
        n=$((n + 1))
        [ "$n" -lt 30 ] || { echo "$1 is not on the Desktop" >&2; cat "$WORK/panel.log" >&2; exit 1; }
        sleep 0.1
    done
    echo "OK add-to-desktop $1"
}
ipc launchpad
sleep 0.45
run_wtype "Meridian Tool 27"
sleep 0.35
click --right-click 190 150
sleep 0.5
if [ -n "$CAPTURE_DIR" ]; then capture "$CAPTURE_DIR/meridian-launchpad-menu.png"; fi
# Pointer right-click opens the menu with menu_fresh=true: first Down marks row 0 ("Open").
run_wtype -k Down -k Down
run_wtype -k Return
on_desktop demo-app-27.desktop
sleep 0.4
ipc spotlight
sleep 0.35
run_wtype "Emerald Launcher"
sleep 0.35
run_wtype -M shift -k F10 -m shift
sleep 0.4
if [ -n "$CAPTURE_DIR" ]; then capture "$CAPTURE_DIR/meridian-spotlight-menu.png"; fi
run_wtype -k Down
run_wtype -k Return
on_desktop "LCE Emerald Launcher.desktop"
sleep 0.5
if [ -n "$CAPTURE_DIR" ]; then capture "$CAPTURE_DIR/meridian-added.png"; fi

# 2c. The same by dragging: Launchpad to its upper zone, Spotlight anywhere
ipc launchpad
sleep 0.45
run_wtype "Meridian Tool 26"
sleep 0.35
WAYLAND_CLICK_DRAG_HOLD_MS=900; export WAYLAND_CLICK_DRAG_HOLD_MS
click --drag-to 512 40 190 150 & DRAG_PID=$!
sleep 0.9
if [ -n "$CAPTURE_DIR" ]; then capture "$CAPTURE_DIR/meridian-launchpad-drag.png"; fi
wait "$DRAG_PID"
on_desktop demo-app-26.desktop
ipc spotlight
sleep 0.35
run_wtype "Meridian Tool 25"
sleep 0.35
click --drag-to 200 600 400 232 & DRAG_PID=$!
sleep 0.9
if [ -n "$CAPTURE_DIR" ]; then capture "$CAPTURE_DIR/meridian-spotlight-drag.png"; fi
wait "$DRAG_PID"
on_desktop demo-app-25.desktop
run_wtype -k Escape
sleep 0.3
if [ -n "$CAPTURE_DIR" ]; then capture "$CAPTURE_DIR/meridian-dragged.png"; fi

# 3. Real Mako notifications + Notification Center drawer below the 24px menu bar
gdbus call --session --dest org.freedesktop.Notifications \
    --object-path /org/freedesktop/Notifications \
    --method org.freedesktop.Notifications.Notify \
    "RiceBowl" 0 "" "Meridian Build Ready" "All local checks passed." "[]" "{}" 0 >/dev/null
gdbus call --session --dest org.freedesktop.Notifications \
    --object-path /org/freedesktop/Notifications \
    --method org.freedesktop.Notifications.Notify \
    "Calendar" 0 "" "Team Sync" "Starts in 10 minutes." "[]" "{}" 0 >/dev/null
sleep 0.4

click 970 12
sleep 0.6
capture "$WORK/notif-drawer.png"
assert_region_changed "$WORK/base.png" "$WORK/notif-drawer.png" 676 32 1016 756 "notif-center-drawer"
assert_region_unchanged "$WORK/base.png" "$WORK/notif-drawer.png" 676 0 880 24 "notif-center-preserves-menubar"
if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/notif-drawer.png" "$CAPTURE_DIR/meridian-notif-center.png"
fi
run_wtype -k Escape
sleep 0.3

echo "PASS meridian-m7 smoke"
' -- "$ROOT" "$WORK" "$NATIVE" "$CLICKER" "$CAPTURE_DIR"
