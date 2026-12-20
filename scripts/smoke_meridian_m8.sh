#!/bin/sh
# M8 Meridian Desktop, File Manager, System Settings & Lock Scene headless smoke:
#   1. Seeds a mounted removable drive in `$XDG_RUNTIME_DIR/ricebowl-removable-drives.json`
#      and verifies the right-aligned removable-drive icon renders on the Meridian desktop.
#   2. Right-clicks empty desktop -> verifies Meridian context menu opens (captures
#      `meridian-desktop-menu.png`), selects "New Folder" -> real folder created in Desktop!
#   3. Right-clicks the removable drive icon -> clicks "Get Info" -> verifies Get Info
#      sheet renders (captures `meridian-get-info.png`).
#   4. Validates Meridian RiceProfile v1 with real `ricefield --check-theme-file` (if present).
#   5. Launches real Meridian System Settings (`ricebowl de settings --meridian --page dock`)
#      inside headless labwc -> captures `meridian-settings.png`.
#   6. Renders real Meridian Lock Scene (`lock_scene.prepare_meridian`) -> captures
#      `meridian-lock-scene.png`.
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
for cmd in labwc wlr-randr grim swaybg wtype python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done

WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-m8.XXXXXX")
LABWC_PID="" SWAYBG_PID="" KEEPER_PID="" PANEL_PID="" SETTINGS_PID=""
cleanup() {
    for pid in "$SETTINGS_PID" "$PANEL_PID" "$KEEPER_PID" "$SWAYBG_PID" "$LABWC_PID"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM

mkdir -p "$WORK/runtime/ricebowl-labwc-m8" "$WORK/home/Desktop" "$WORK/config/ricebowl" \
         "$WORK/data" "$WORK/bin" "$WORK/labwc"
chmod 0700 "$WORK/runtime" "$WORK/runtime/ricebowl-labwc-m8" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"
cp "$ROOT/ricebowl/de/resources/labwc/rc.xml" "$WORK/labwc/rc.xml"

cat > "$WORK/config/user-dirs.dirs" <<EOF
XDG_DESKTOP_DIR="$WORK/home/Desktop"
EOF

cat > "$WORK/bin/ricebowl" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$ROOT/launcher.py" "\$@"
EOF
chmod 0755 "$WORK/bin/ricebowl"

# Seed a mounted removable drive in the owner-private runtime state file
cat > "$WORK/runtime/ricebowl-removable-drives.json" <<EOF
{"version":1,"drives":[{"path":"/org/freedesktop/UDisks2/block_devices/sdb1","label":"Travel USB","mountpoint":"$WORK/home","size":16000000000}]}
EOF
chmod 0600 "$WORK/runtime/ricebowl-removable-drives.json"

printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
chmod 0600 "$WORK/config/ricebowl/meridian-appearance.json"
cp "$ROOT/examples/wayland/meridian.json" "$WORK/meridian.json"
chmod 0600 "$WORK/meridian.json"

# Verify M8-2 RiceField profile + M8-4 Lock scene generation
/usr/bin/python3 - "$ROOT" "$WORK" "$CAPTURE_DIR" <<'PY'
import os, shutil, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1])
work = Path(sys.argv[2])
capture_dir = Path(sys.argv[3]) if sys.argv[3] else None
sys.path.insert(0, str(root))

from ricebowl.de import lock_scene, recipes, riceprofile, wayland_displays

meridian = recipes.parse((root / "examples/wayland/meridian.json").read_bytes())
toml_bytes = riceprofile.render_ricefield(meridian, env={"XDG_CONFIG_HOME": str(work / "config")})
assert b'base_theme = "macos"' in toml_bytes
if shutil.which("ricefield"):
    p = work / "meridian.riceprofile.toml"
    p.write_bytes(toml_bytes)
    r = subprocess.run(["ricefield", "--check-theme-file", str(p)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ricefield rejected Meridian profile: {r.stderr}")
    print("OK m8-ricefield-check-theme-file")
else:
    print("OK m8-ricefield-toml-rendered (ricefield binary absent in env)")

env = {
    "RICEBOWL_DE_SESSION_CONFIG": str(work / "runtime/ricebowl-labwc-m8"),
    "XDG_CONFIG_HOME": str(work / "config"),
    "USER": "simon",
}
parsed_outputs = wayland_displays.parse(
    "HEADLESS-1 \"Headless\"\n  Enabled: yes\n  Modes:\n"
    "    1024x768 px, 60.000000 Hz (current)\n  Position: 0,0\n"
    "  Transform: normal\n  Scale: 1.000000\n"
)
scene = lock_scene.prepare_meridian(env, outputs=lambda _e: parsed_outputs)
assert scene is not None and len(scene.images) == 1
img_path = scene.images[0][1]
if capture_dir is not None:
    capture_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(img_path, capture_dir / "meridian-lock-scene.png")
print(f"OK m8-lock-scene-rendered: {img_path.name}")
PY

env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_DATA_HOME="$WORK/data" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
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
    wlr-randr 2>/dev/null | awk 'NR==1{print $1}')
XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 \
    wlr-randr --output "$OUT_NAME" --custom-mode 1024x768@60Hz --scale 1 >/dev/null 2>&1

env -i \
    PATH="$PATH" \
    HOME="$WORK/home" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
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
    XDG_DATA_DIRS=/usr/local/share:/usr/share \
    RICEBOWL_DE_NESTED=0 \
    RICEBOWL_DE_RECIPE=meridian \
    LANG=C.UTF-8 \
    "$NATIVE" --recipe "$WORK/meridian.json" \
    >"$WORK/panel.log" 2>&1 &
PANEL_PID=$!
sleep 1.2
kill -0 "$PANEL_PID" 2>/dev/null || { echo "panel died" >&2; cat "$WORK/panel.log" >&2; exit 1; }

click() { XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 "$CLICKER" "$@" 1024 768 >/dev/null; }
capture() { XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 grim "$1"; }
run_wtype() { XDG_RUNTIME_DIR="$WORK/runtime" WAYLAND_DISPLAY=wayland-0 wtype "$@"; }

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

capture "$WORK/base.png"

# 1. Right-click empty desktop at (420, 300) -> Meridian context menu
click --right-click 420 300
sleep 0.45
capture "$WORK/desktop-menu.png"
assert_region_changed "$WORK/base.png" "$WORK/desktop-menu.png" 415 295 670 420 "meridian-desktop-menu"
if [ -n "$CAPTURE_DIR" ]; then
    mkdir -p "$CAPTURE_DIR"
    cp "$WORK/desktop-menu.png" "$CAPTURE_DIR/meridian-desktop-menu.png"
fi

# Click "New Folder" (first row at ~480, 322) -> creates a real folder in $WORK/home/Desktop
click 480 322
sleep 0.5
FOLDER_COUNT=$(find "$WORK/home/Desktop" -mindepth 1 -maxdepth 1 -type d | wc -l)
[ "$FOLDER_COUNT" -ge 1 ] || { echo "Expected New Folder to create a Desktop directory" >&2; exit 1; }
echo "OK meridian-new-folder: created $FOLDER_COUNT folder(s) in Desktop"

# 2. Right-click removable drive icon ("Travel USB" at right margin 24, y=296 -> x=952, y=340)
click --right-click 952 340
sleep 0.4
capture "$WORK/drive-menu.png"
assert_region_changed "$WORK/base.png" "$WORK/drive-menu.png" 740 330 1020 470 "meridian-drive-menu"

# Press Down + Return to invoke "Get Info" on the removable drive
run_wtype -k Down
sleep 0.15
run_wtype -k Return
sleep 0.45
capture "$WORK/get-info.png"
assert_region_changed "$WORK/base.png" "$WORK/get-info.png" 330 265 695 505 "meridian-get-info"
if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/get-info.png" "$CAPTURE_DIR/meridian-get-info.png"
fi
run_wtype -k Escape
sleep 0.3

# 3. Launch real Meridian System Settings window on the Dock & Menu Bar page
env -i \
    PATH="$WORK/bin:$PATH" \
    HOME="$WORK/home" \
    XDG_CONFIG_HOME="$WORK/config" \
    XDG_DATA_HOME="$WORK/data" \
    XDG_RUNTIME_DIR="$WORK/runtime" \
    WAYLAND_DISPLAY=wayland-0 \
    GDK_BACKEND=wayland \
    XDG_SESSION_TYPE=wayland \
    RICEBOWL_DE_RECIPE=meridian \
    LANG=C.UTF-8 \
    /usr/bin/python3 "$ROOT/launcher.py" de settings --meridian --page dock \
    >"$WORK/settings.log" 2>&1 &
SETTINGS_PID=$!
sleep 1.4
kill -0 "$SETTINGS_PID" 2>/dev/null || { echo "Meridian settings exited early" >&2; cat "$WORK/settings.log" >&2; exit 1; }
capture "$WORK/settings.png"
assert_region_changed "$WORK/base.png" "$WORK/settings.png" 60 60 960 700 "meridian-system-settings"
if [ -n "$CAPTURE_DIR" ]; then
    cp "$WORK/settings.png" "$CAPTURE_DIR/meridian-settings.png"
fi

echo "PASS meridian-m8 smoke"
