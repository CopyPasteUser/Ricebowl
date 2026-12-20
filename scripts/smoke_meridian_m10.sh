#!/bin/sh
# Phase M10 smoke: sizes (1366x768@1, 1920x1080@1, 2560x1440@1.6, 2560x1440@2,
# portrait 768x1366@1), narrow-screen rules, Meridian squircle icons, and
# multi-display (menu bar on every output, dock on primary only, popup on clicked output).
set -eu

REPO=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BIN="$REPO/components/riceplate-wayland/target/release/riceplate-native"
CLICK="$REPO/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
CAPTURE_DIR="${CAPTURE_DIR:-}"

for tool in labwc wlr-randr grim python3; do
    command -v "$tool" >/dev/null 2>&1 || { echo "M10 smoke: missing $tool" >&2; exit 77; }
done
[ -x "$BIN" ] || { echo "M10 smoke: missing $BIN" >&2; exit 77; }
[ -x "$CLICK" ] || { echo "M10 smoke: missing $CLICK" >&2; exit 77; }

WORK=$(mktemp -d /tmp/ricebowl-m10.XXXXXX)
chmod 700 "$WORK"
PIDS=""
cleanup() {
    for p in $PIDS; do
        kill "$p" 2>/dev/null || true
    done
    sleep 0.2
    for p in $PIDS; do
        kill -9 "$p" 2>/dev/null || true
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

HOME="$WORK/home"
XDG_CONFIG_HOME="$HOME/.config"
XDG_DATA_HOME="$HOME/.local/share"
XDG_STATE_HOME="$HOME/.local/state"
mkdir -p "$XDG_CONFIG_HOME/ricebowl" "$XDG_DATA_HOME/applications" "$XDG_DATA_HOME/icons" "$XDG_STATE_HOME"
chmod 700 "$HOME" "$XDG_CONFIG_HOME" "$XDG_CONFIG_HOME/ricebowl"
ln -s "$REPO/assets/icons/RiceBowl-Meridian-Icons" "$XDG_DATA_HOME/icons/RiceBowl-Meridian-Icons"
export HOME XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME

# Sample .desktop files referencing our original Meridian squircle icons so Dock tiles are visible.
make_desktop() {
    id="$1"; name="$2"; icon="$3"
    cat >"$XDG_DATA_HOME/applications/$id.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$name
Icon=$icon
Exec=/bin/true
EOF
}
make_desktop "meridian-files" "Files" "system-file-manager"
make_desktop "meridian-browser" "Browser" "web-browser"
make_desktop "meridian-terminal" "Terminal" "utilities-terminal"
make_desktop "meridian-notes" "Notes" "accessories-text-editor"
make_desktop "meridian-calc" "Calculator" "accessories-calculator"
make_desktop "meridian-music" "Music" "multimedia-audio-player"
make_desktop "meridian-settings" "System Settings" "preferences-system"

cat >"$XDG_CONFIG_HOME/ricebowl/meridian-dock.json" <<'EOF'
{"version":1,"pins":["desktop:meridian-files.desktop","desktop:meridian-browser.desktop","desktop:meridian-terminal.desktop","desktop:meridian-notes.desktop","desktop:meridian-calc.desktop","desktop:meridian-music.desktop","desktop:meridian-settings.desktop"]}
EOF
chmod 600 "$XDG_CONFIG_HOME/ricebowl/meridian-dock.json"
cat >"$XDG_CONFIG_HOME/ricebowl/meridian-appearance.json" <<'EOF'
{"version":1,"mode":"light"}
EOF
chmod 600 "$XDG_CONFIG_HOME/ricebowl/meridian-appearance.json"

cp "$REPO/examples/wayland/meridian.json" "$WORK/meridian.json"
chmod 600 "$WORK/meridian.json"

[ -n "$CAPTURE_DIR" ] && mkdir -p "$CAPTURE_DIR"

start_session() {
    sub="$1"; outputs="$2"
    SDIR="$WORK/$sub"
    RT="$SDIR/run"
    CFG="$SDIR/cfg"
    mkdir -p "$RT" "$CFG"
    chmod 700 "$RT" "$CFG"
    XDG_RUNTIME_DIR="$RT" export XDG_RUNTIME_DIR
    python3 - "$REPO" "$CFG" "$RT" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from ricebowl.de import recipes, session
recipe = recipes.parse((Path(sys.argv[1]) / "examples/wayland/meridian.json").read_bytes())
session._custom_labwc_config(recipe, Path(sys.argv[2]), native_luna_hotkeys=True)
PY
    WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS="$outputs" WLR_RENDERER=pixman \
        labwc -C "$CFG" >"$SDIR/labwc.log" 2>&1 &
    LABWC_PID=$!
    PIDS="$PIDS $LABWC_PID"
    i=0
    while [ ! -S "$RT/wayland-0" ] && [ "$i" -lt 60 ]; do
        sleep 0.1
        i=$((i + 1))
    done
    [ -S "$RT/wayland-0" ] || { echo "M10 smoke ($sub): labwc failed to start" >&2; cat "$SDIR/labwc.log" >&2; exit 1; }
    WAYLAND_DISPLAY=wayland-0 export WAYLAND_DISPLAY
}

stop_sub_pids() {
    for p in "$@"; do
        kill "$p" 2>/dev/null || true
    done
    sleep 0.3
}

wait_for_plate() {
    rt="$1"; pid="$2"; log="$3"
    i=0
    while [ ! -S "$rt/riceplate-luna-desktop.sock" ] && [ "$i" -lt 150 ]; do
        kill -0 "$pid" 2>/dev/null || { echo "M10 smoke: riceplate exited early" >&2; cat "$log" >&2; exit 1; }
        sleep 0.1
        i=$((i + 1))
    done
    sleep 0.8
}

# ---- Part A: single-output sizes, HiDPI, and portrait narrow screen ----
start_session "single" 1
wlr-randr --output HEADLESS-1 --custom-mode 1366x768@60Hz --scale 1
swaybg -i "$REPO/assets/wallpapers/meridian-day.jpg" -m fill >"$WORK/single/swaybg.log" 2>&1 &
BG_PID=$!; PIDS="$PIDS $BG_PID"
"$BIN" --recipe "$WORK/meridian.json" >"$WORK/single/plate.log" 2>&1 &
PLATE_PID=$!; PIDS="$PIDS $PLATE_PID"
wait_for_plate "$WORK/single/run" "$PLATE_PID" "$WORK/single/plate.log"

check_single_frame() {
    label="$1"; mode="$2"; scale="$3"; out_png="$4"
    wlr-randr --output HEADLESS-1 --custom-mode "$mode" --scale "$scale"
    sleep 0.9
    kill -0 "$PLATE_PID" 2>/dev/null || { echo "M10 smoke ($label): riceplate exited" >&2; cat "$WORK/single/plate.log" >&2; exit 1; }
    grim "$WORK/single/$label.png"
    python3 - "$WORK/single/$label.png" "$label" <<'PY'
import sys
from PIL import Image
img = Image.open(sys.argv[1]).convert("RGB")
w, h = img.size
# Top menu bar strip must be painted (bright light bar or non-black)
top = [img.getpixel((x, 10)) for x in range(w // 4, 3 * w // 4, max(1, w // 40))]
top_avg = sum(sum(p) / 3.0 for p in top) / len(top)
assert top_avg > 120, f"{sys.argv[2]}: top menubar not painted (avg={top_avg:.1f})"
# Bottom dock center band must have rich non-uniform pixels (pill + squircle icons)
band_top = max(0, h - max(72, h // 10))
band_bot = max(band_top + 1, h - 8)
bot = [
    img.getpixel((x, y))
    for y in range(band_top, band_bot, 4)
    for x in range(w // 3, 2 * w // 3, max(4, w // 120))
]
unique = len(set(bot))
assert unique >= 12, f"{sys.argv[2]}: bottom dock not visible (unique={unique})"
print(f"M10 {sys.argv[2]}: {w}x{h} OK (top_avg={top_avg:.1f}, dock_unique={unique})")
PY
    if [ -n "$CAPTURE_DIR" ] && [ -n "$out_png" ]; then
        cp "$WORK/single/$label.png" "$CAPTURE_DIR/$out_png"
    fi
}

check_single_frame "1366x768-s1" "1366x768@60Hz" "1" "meridian-m10-1366x768.png"
check_single_frame "1920x1080-s1" "1920x1080@60Hz" "1" "meridian-m10-1920x1080.png"
check_single_frame "2560x1440-s16" "2560x1440@60Hz" "1.6" ""
check_single_frame "2560x1440-s2" "2560x1440@60Hz" "2" "meridian-m10-2560x1440-s2.png"
check_single_frame "portrait-768x1366" "768x1366@60Hz" "1" "meridian-m10-portrait.png"

stop_sub_pids "$PLATE_PID" "$BG_PID" "$LABWC_PID"

# ---- Part B: multi-display (2 outputs) ----
start_session "multi" 2
wlr-randr --output HEADLESS-1 --custom-mode 1024x768@60Hz --pos 0,0 --scale 1 \
          --output HEADLESS-2 --custom-mode 1024x768@60Hz --pos 1024,0 --scale 1
swaybg -i "$REPO/assets/wallpapers/meridian-day.jpg" -m fill >"$WORK/multi/swaybg.log" 2>&1 &
BG2_PID=$!; PIDS="$PIDS $BG2_PID"
"$BIN" --recipe "$WORK/meridian.json" >"$WORK/multi/plate.log" 2>&1 &
PLATE2_PID=$!; PIDS="$PIDS $PLATE2_PID"
wait_for_plate "$WORK/multi/run" "$PLATE2_PID" "$WORK/multi/plate.log"

grim "$WORK/multi/before.png"
# Click RiceBowl menu on secondary output HEADLESS-2 (x=1042, y=12)
"$CLICK" 1042 12 2048 768
sleep 0.6
grim "$WORK/multi/after.png"

python3 - "$WORK/multi/before.png" "$WORK/multi/after.png" <<'PY'
import sys
from PIL import Image, ImageChops

before = Image.open(sys.argv[1]).convert("RGB")
after = Image.open(sys.argv[2]).convert("RGB")
w, h = before.size
assert w == 2048 and h == 768, f"expected 2048x768 dual output, got {w}x{h}"

# 1. Menu bar on BOTH outputs
for label, x0 in (("HEADLESS-1", 0), ("HEADLESS-2", 1024)):
    top = [before.getpixel((x0 + x, 10)) for x in range(120, 900, 20)]
    avg = sum(sum(p) / 3.0 for p in top) / len(top)
    assert avg > 120, f"menubar missing on {label} (avg={avg:.1f})"

# 2. Dock on primary output ONLY (never duplicated on the second output)
out1_dock = len({
    before.getpixel((x, y))
    for y in range(h - 68, h - 10, 4)
    for x in range(300, 724, 8)
})
out2_dock = len({
    before.getpixel((1024 + x, y))
    for y in range(h - 68, h - 10, 4)
    for x in range(300, 724, 8)
})
diff_pri_sec = sum(
    1 for x in range(320, 704, 4)
    if sum(abs(a - b) for a, b in zip(before.getpixel((x, h - 34)), before.getpixel((1024 + x, h - 34)))) > 30
)
assert max(out1_dock, out2_dock) >= 12 and min(out1_dock, out2_dock) <= 10 and diff_pri_sec >= 25, (
    f"dock primary-only check failed (out1={out1_dock}, out2={out2_dock}, diff={diff_pri_sec})"
)

# 3. Clicking RiceBowl menu on HEADLESS-2 opened dropdown on HEADLESS-2 (not HEADLESS-1)
delta = ImageChops.difference(before, after)
sec_crop = delta.crop((1024, 24, 1300, 260))
pri_crop = delta.crop((0, 24, 276, 260))
sec_changed = sum(1 for p in sec_crop.getdata() if sum(p) > 24)
pri_changed = sum(1 for p in pri_crop.getdata() if sum(p) > 24)
assert sec_changed >= 1500, f"dropdown did not open on HEADLESS-2 (sec_changed={sec_changed})"
assert pri_changed < 200, f"dropdown leaked onto HEADLESS-1 (pri_changed={pri_changed})"
print(f"M10 multi-display OK (out1_dock={out1_dock}, out2_dock={out2_dock}, diff={diff_pri_sec}, sec_popup_px={sec_changed})")
PY

if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/multi/after.png" "$CAPTURE_DIR/meridian-m10-multidisplay.png"
fi

stop_sub_pids "$PLATE2_PID" "$BG2_PID" "$LABWC_PID"
echo "M10 smoke: PASS"
