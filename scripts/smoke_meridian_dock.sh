#!/bin/sh
# M3-5 Meridian Dock headless smoke:
#   1. Launch pinned app (gio shim records `gio launch <path>`)
#   2. Running dot for a real `foot` window (+ optional capture meridian-dock-rest.png)
#   3. Activate / minimize `foot` by clicking its dock tile
#   4. Magnification under pointer (+ optional capture meridian-dock-magnified.png),
#      5 s pointer sweep CPU measurement, and 0/s idle wakeups at rest
#   5. Right-click menu (+ optional capture meridian-dock-menu.png): pin & unpin via menu
#   6. Drag pinned tile to reorder (persisted to meridian-dock.json)
#   7. Trash empty -> full visual state change
#   8. Restart keeps persisted pins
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
for cmd in labwc wlr-randr grim foot swaybg python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-dock.XXXXXX")
LABWC_PID=""
SWAYBG_PID=""
PANEL_PID=""
FOOT_PID=""

cleanup() {
    for pid in "$FOOT_PID" "$PANEL_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

mkdir -p "$WORK/runtime" "$WORK/home" "$WORK/config/ricebowl" \
         "$WORK/data/applications" "$WORK/data/Trash/files" "$WORK/bin"
chmod 0700 "$WORK/runtime" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"

# Seed two real local .desktop entries (plus one for foot so it can be pinned via menu).
cat > "$WORK/data/applications/demo-notes.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Notes Demo
Exec=true
EOF
cat > "$WORK/data/applications/demo-term.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Term Demo
Exec=true
EOF
cat > "$WORK/data/applications/foot.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Foot
Exec=foot
StartupWMClass=foot
EOF

# Seed initial owner-private Meridian dock pins.
cat > "$WORK/config/ricebowl/meridian-dock.json" <<'EOF'
{
  "version": 1,
  "pins": [
    "desktop:demo-notes.desktop",
    "desktop:demo-term.desktop"
  ]
}
EOF
chmod 0600 "$WORK/config/ricebowl/meridian-dock.json"

# Magnification is off by default now; this smoke checks the magnified layout, so it
# opts in through the same private prefs file the Settings app writes.
printf '{"version":1,"position":"bottom","tile_size":48,"auto_hide":false,"magnification":true,"magnification_scale":1.6}\n' > "$WORK/config/ricebowl/meridian-dock-prefs.json"
chmod 0600 "$WORK/config/ricebowl/meridian-dock-prefs.json"

# Light mode appearance override inside disposable XDG_CONFIG_HOME.
printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"

# Disposable gio shim recording launches without running real desktop apps.
cat > "$WORK/bin/gio" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >> "$WORK/gio.log"
exit 0
EOF
chmod 0755 "$WORK/bin/gio"

# Boot disposable headless labwc.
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

start_panel() {
    env -i \
        PATH="$WORK/bin:$PATH" \
        HOME="$WORK/home" \
        XDG_CONFIG_HOME="$WORK/config" \
        XDG_DATA_HOME="$WORK/data" \
        XDG_RUNTIME_DIR="$WORK/runtime" \
        WAYLAND_DISPLAY=wayland-0 \
        XDG_DATA_DIRS="$WORK/data:/usr/local/share:/usr/share" \
        LANG=C.UTF-8 \
        RICEBOWL_DE_NESTED=1 \
        RICEBOWL_DE_TRACE_WINDOWS=1 \
        "$NATIVE" --recipe meridian >>"$WORK/panel.log" 2>&1 &
    PANEL_PID=$!
    sleep 1.0
    kill -0 "$PANEL_PID" 2>/dev/null || { cat "$WORK/panel.log" >&2; exit 1; }
}

click() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 "$CLICKER" "$@" >/dev/null
}

capture() {
    XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 grim "$1"
}

start_panel

# 1. Launch pinned app 0 (`demo-notes.desktop`, cx=447, cy=722)
click 447 722 1024 768
sleep 0.4
grep -q "launch .*demo-notes.desktop" "$WORK/gio.log" || {
    echo "FAIL: pinned app launch not recorded in gio.log" >&2
    cat "$WORK/gio.log" 2>/dev/null >&2 || true
    exit 1
}
echo "PASS: pinned app launch via gio shim"

# Move pointer off dock and wait for launch bounce / capture clean empty-trash baseline.
click --move-only 10 10 1024 768
sleep 0.4
capture "$WORK/trash-empty.png"

# 2. Launch a real `foot` window -> running unpinned tile + indicator dot
env -i \
    PATH="$PATH" \
    HOME="$WORK/home" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    TERM=xterm-256color \
    foot >/dev/null 2>&1 &
FOOT_PID=$!
sleep 1.2
grep -q 'app_id="foot"' "$WORK/panel.log" || {
    echo "FAIL: foot window not observed by RicePlate" >&2
    cat "$WORK/panel.log" >&2
    exit 1
}
capture "$WORK/dock-rest.png"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/dock-rest.png" "$CAPTURE_DIR/meridian-dock-rest.png"
fi

# Verify running indicator dot exists under the unpinned foot tile (cx=540, y=754..760).
python3 - "$WORK/dock-rest.png" <<'PY'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB")
# Active foot dot sits near x=537..543, y=752..760 in accent cobalt (#2b6ef2)
accent_hits = 0
for y in range(748, 764):
    for x in range(532, 548):
        r, g, b = im.getpixel((x, y))
        if b > r + 40 and b > 150:
            accent_hits += 1
assert accent_hits >= 4, f"Expected blue running dot under foot tile, got {accent_hits} accent px"
print(f"PASS: running indicator dot verified ({accent_hits} accent px)")
PY

# 3. Click foot dock tile (cx=540, cy=722) -> minimize, then click again -> activate
click 540 722 1024 768
sleep 0.5
grep -q 'app_id="foot".*minimized=true' "$WORK/panel.log" || {
    echo "FAIL: clicking active foot dock tile did not minimize it" >&2
    cat "$WORK/panel.log" >&2
    exit 1
}
click 540 722 1024 768
sleep 0.5
tail -n 10 "$WORK/panel.log" | grep -q 'app_id="foot".*active=true.*minimized=false' || {
    echo "FAIL: clicking minimized foot dock tile did not reactivate it" >&2
    tail -n 15 "$WORK/panel.log" >&2
    exit 1
}
echo "PASS: click minimize and reactivate foot window"

# 4. Magnification capture + 5s pointer sweep CPU + idle wakeups at rest
click --move-only 540 722 1024 768
sleep 0.35
capture "$WORK/dock-magnified.png"
if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/dock-magnified.png" "$CAPTURE_DIR/meridian-dock-magnified.png"
fi
python3 - "$WORK/dock-rest.png" "$WORK/dock-magnified.png" <<'PY'
import sys
from PIL import Image, ImageChops
a = Image.open(sys.argv[1]).convert("RGB").crop((490, 660, 590, 698))
b = Image.open(sys.argv[2]).convert("RGB").crop((490, 660, 590, 698))
diff = ImageChops.difference(a, b)
changed = sum(1 for px in diff.getdata() if max(px) > 12)
assert changed >= 120, f"Expected magnified tile to grow upward into y=660..698, changed={changed}"
print(f"PASS: dock magnification visually confirmed ({changed} changed px above rest height)")
PY

# 5-second pointer sweep CPU measurement
cpu_before=$(awk '{print $14 + $15}' "/proc/$PANEL_PID/stat")
python3 - "$CLICKER" "$WORK/runtime" <<'PY'
import os, subprocess, sys, time
clicker, runtime = sys.argv[1], sys.argv[2]
env = {**os.environ, "XDG_RUNTIME_DIR": runtime, "WAYLAND_DISPLAY": "wayland-0"}
end = time.monotonic() + 5.0
xs = [410, 440, 470, 500, 530, 560, 590, 560, 530, 500, 470, 440]
i = 0
while time.monotonic() < end:
    x = xs[i % len(xs)]
    subprocess.run([clicker, "--move-only", str(x), "722", "1024", "768"], env=env,
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    i += 1
    time.sleep(0.08)
PY
cpu_after=$(awk '{print $14 + $15}' "/proc/$PANEL_PID/stat")
clk_tck=$(getconf CLK_TCK)
echo "INFO: 5s magnification pointer sweep CPU ticks=$((cpu_after - cpu_before)) (CLK_TCK=$clk_tck)"

# Idle wakeups check at rest (move pointer off dock; wait past the 10s launch TTL
# and avoid straddling the :00 minute clock tick -> 0/s wakeups at rest).
click --move-only 10 10 1024 768
sleep 5.0
sec=$(date +%S | sed 's/^0//')
if [ "$sec" -ge 55 ]; then
    sleep $((62 - sec))
fi
if [ -n "$CAPTURE_DIR" ]; then
    capture "$CAPTURE_DIR/meridian-dock-rest.png"
fi
sleep 0.3
ctx1=$(awk '/^voluntary_ctxt_switches:/{print $2}' "/proc/$PANEL_PID/status")
sleep 2.0
ctx2=$(awk '/^voluntary_ctxt_switches:/{print $2}' "/proc/$PANEL_PID/status")
wakeups=$((ctx2 - ctx1))
echo "INFO: idle voluntary_ctxt_switches over 2s at rest = $wakeups"
[ "$wakeups" -le 2 ] || {
    echo "FAIL: excessive idle wakeups at rest ($wakeups in 2s)" >&2
    exit 1
}
echo "PASS: idle wakeups at rest bounded ($wakeups in 2s)"

# 5. Right-click unpinned `foot` tile (cx=540, cy=722) -> menu opens + capture + Keep in Dock
click --right-click 540 722 1024 768
sleep 0.4
capture "$WORK/dock-menu.png"
if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/dock-menu.png" "$CAPTURE_DIR/meridian-dock-menu.png"
fi
# Menu for unpinned foot has rows: [0: window title, sep, 1: Keep in Dock, 2: Show in File Manager, sep, 3: Quit]
# Menu height = 4*28 + 2*9 + 12 = 142, anchored bottom margin = surface_thickness(139) - 10 = 129 -> menu y = 768 - 129 - 142 = 497
# Row 1 ("Keep in Dock") y = 497 + 6 + 28 + 9 + 14 = 554, x = 540
click 540 554 1024 768
sleep 0.4
grep -q "desktop:foot.desktop" "$WORK/config/ricebowl/meridian-dock.json" || {
    echo "FAIL: Keep in Dock did not save desktop:foot.desktop" >&2
    cat "$WORK/config/ricebowl/meridian-dock.json" >&2
    exit 1
}
echo "PASS: Keep in Dock persisted foot.desktop"

# Now right-click foot (now pinned as index 2; 3 pins + sep + trash -> total=234, start_x=395:
# pin0=395..443(419), pin1=451..499(475), pin2=507..555(531), sep=563..573, trash=581..629(605))
# and click Remove from Dock (row 1, same y=554)
click --right-click 531 722 1024 768
sleep 0.4
click 531 554 1024 768
sleep 0.4
if grep -q "desktop:foot.desktop" "$WORK/config/ricebowl/meridian-dock.json"; then
    echo "FAIL: Remove from Dock did not remove desktop:foot.desktop" >&2
    cat "$WORK/config/ricebowl/meridian-dock.json" >&2
    exit 1
fi
echo "PASS: Remove from Dock persisted"

# 6. Drag pinned tile 0 (`demo-notes`, cx=410) onto pinned tile 1 (`demo-term`, cx=466) to reorder
click --drag-to 466 722 410 722 1024 768
sleep 0.4
python3 - "$WORK/config/ricebowl/meridian-dock.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert data["pins"] == ["desktop:demo-term.desktop", "desktop:demo-notes.desktop"], data
print("PASS: drag reorder persisted:", data["pins"])
PY

# 7. Trash state: populate Trash/files and verify Trash tile pixels change
kill "$FOOT_PID" 2>/dev/null || true
wait "$FOOT_PID" 2>/dev/null || true
FOOT_PID=""
sleep 0.5
printf 'discarded\n' > "$WORK/data/Trash/files/sample.txt"
# Trigger a dock redraw via hover/leave
click --move-only 577 722 1024 768
sleep 0.2
click --move-only 10 10 1024 768
sleep 0.3
capture "$WORK/trash-full.png"
python3 - "$WORK/trash-empty.png" "$WORK/trash-full.png" <<'PY'
import sys
from PIL import Image, ImageChops
a = Image.open(sys.argv[1]).convert("RGB").crop((550, 694, 606, 750))
b = Image.open(sys.argv[2]).convert("RGB").crop((550, 694, 606, 750))
diff = ImageChops.difference(a, b)
changed = sum(1 for px in diff.getdata() if max(px) > 15)
assert changed >= 30, f"Expected Trash empty->full visual change, changed={changed}"
print(f"PASS: Trash empty->full state changed ({changed} px)")
PY

# 8. Restart RicePlate and verify persisted pins survive
kill "$PANEL_PID" 2>/dev/null || true
wait "$PANEL_PID" 2>/dev/null || true
PANEL_PID=""
start_panel
python3 - "$WORK/config/ricebowl/meridian-dock.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
assert data["pins"] == ["desktop:demo-term.desktop", "desktop:demo-notes.desktop"], data
print("PASS: restart preserved persisted pins")
PY

echo "PASS: smoke_meridian_dock"
