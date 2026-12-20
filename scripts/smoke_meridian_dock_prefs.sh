#!/bin/sh
# Meridian S3 headless smoke: Dock position/size/magnification preferences apply live, including
# left and right Docks (the layer configure used to reject them). Disposable labwc session; never touches the owner's
# ~/.config, ~/.local or running session.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
T=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}/release
for bin in "$T/riceplate-native" "$T/examples/wayland_pointer_click"; do
    [ -x "$bin" ] || { echo "Missing built binary: $bin" >&2; exit 1; }
done
for cmd in labwc wlr-randr grim python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done
WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-dock-autohide.XXXXXX")
LP=""; PP=""
cleanup() {
    for pid in $PP $LP; do kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM
mkdir -p "$WORK/runtime" "$WORK/home" "$WORK/config/ricebowl" "$WORK/data/applications"
chmod 0700 "$WORK/runtime" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"
printf '[Desktop Entry]\nType=Application\nName=Foot\nExec=foot\n' > "$WORK/data/applications/foot.desktop"
printf '{"version":1,"pins":["desktop:foot.desktop"]}\n' > "$WORK/config/ricebowl/meridian-dock.json"
printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
printf '{"version":1,"position":"bottom","tile_size":48,"auto_hide":false,"magnification":true,"magnification_scale":1.5}\n' \
    > "$WORK/config/ricebowl/meridian-dock-prefs.json"
chmod 0600 "$WORK"/config/ricebowl/*.json
ENVV="XDG_RUNTIME_DIR=$WORK/runtime HOME=$WORK/home XDG_CONFIG_HOME=$WORK/config XDG_DATA_HOME=$WORK/data XDG_DATA_DIRS=$WORK/data:/usr/share LANG=C.UTF-8"
# shellcheck disable=SC2086
env -i PATH="$PATH" $ENVV WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman \
    LABWC_UPDATE_ACTIVATION_ENV=0 labwc --config-dir "$ROOT/ricebowl/de/resources/labwc" --startup true \
    >"$WORK/labwc.log" 2>&1 &
LP=$!
i=0; while [ ! -S "$WORK/runtime/wayland-0" ] && [ "$i" -lt 80 ]; do sleep 0.1; i=$((i + 1)); done
[ -S "$WORK/runtime/wayland-0" ] || { echo "labwc socket did not appear" >&2; exit 1; }
G="env XDG_RUNTIME_DIR=$WORK/runtime WAYLAND_DISPLAY=wayland-0"
OUT=$($G wlr-randr | awk 'NR==1{print $1}')
$G wlr-randr --output "$OUT" --custom-mode 1024x768@60Hz --scale 1 >/dev/null 2>&1
# shellcheck disable=SC2086
env -i PATH="$PATH" $ENVV WAYLAND_DISPLAY=wayland-0 RICEBOWL_DE_NESTED=1 "$T/riceplate-native" \
    --recipe meridian >"$WORK/panel.log" 2>&1 &
PP=$!
sleep 2
kill -0 "$PP" 2>/dev/null || { cat "$WORK/panel.log" >&2; exit 1; }
sleep 1
P="$WORK/config/ricebowl/meridian-dock-prefs.json"
setprefs() { printf '%s\n' "$1" > "$P.tmp"; chmod 0600 "$P.tmp"; mv "$P.tmp" "$P"; sleep 2.5; }
$G grim "$WORK/bottom.png"
setprefs '{"version":1,"position":"left","tile_size":72,"auto_hide":false,"magnification":false,"magnification_scale":1.5}'
$G grim "$WORK/left.png"
setprefs '{"version":1,"position":"right","tile_size":40,"auto_hide":false,"magnification":true,"magnification_scale":2.0}'
$G grim "$WORK/right.png"
setprefs '{"version":1,"position":"bottom","tile_size":48,"auto_hide":false,"magnification":true,"magnification_scale":1.6}'
$G grim "$WORK/bottom_again.png"
python3 - "$WORK" <<'PY'
import sys
from PIL import Image

work = sys.argv[1]


def lit(name, box):
    im = Image.open(f"{work}/{name}.png").convert("RGB").crop(box)
    return sum(1 for px in im.getdata() if max(px) > 40)


# Regions avoid the menu bar (top 24 px), the desktop icons (top right) and the cursor.
BOTTOM = (300, 690, 724, 768)
LEFT = (0, 150, 110, 700)
RIGHT = (914, 330, 1024, 700)
fails = []


def expect(cond, message):
    if not cond:
        fails.append(message)


expect(lit("bottom", BOTTOM) > 400, "bottom Dock missing at start")
expect(lit("bottom", LEFT) == 0 and lit("bottom", RIGHT) == 0, "bottom Dock leaked to a side")
expect(lit("left", LEFT) > 400, "left Dock did not appear after the live change")
expect(lit("left", BOTTOM) == 0, "bottom Dock stayed after moving left")
expect(lit("right", RIGHT) > 300, "right Dock did not appear after the live change")
expect(lit("right", LEFT) == 0, "left Dock stayed after moving right")
expect(lit("bottom_again", BOTTOM) > 400, "bottom Dock did not return")
expect(lit("bottom_again", RIGHT) == 0, "right Dock stayed after moving back")
if fails:
    print("FAIL: " + "; ".join(fails))
    sys.exit(1)
print("OK: Dock preferences apply live for bottom, left and right")
PY
