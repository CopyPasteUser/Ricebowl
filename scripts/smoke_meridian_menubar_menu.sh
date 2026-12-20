#!/bin/sh
# Meridian S1.1 headless smoke: a top-bar menu closes on an outside click and on Esc, and hovering
# another bar title switches menus. Disposable labwc session; never touches the owner's
# ~/.config, ~/.local or running session.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
T=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}/release
for bin in "$T/riceplate-native" "$T/examples/wayland_pointer_click"; do
    [ -x "$bin" ] || { echo "Missing built binary: $bin" >&2; exit 1; }
done
for cmd in labwc wlr-randr grim foot wtype python3; do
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
move() { $G "$T/examples/wayland_pointer_click" --move-only "$1" "$2" 1024 768 >/dev/null 2>&1; }
click() { $G "$T/examples/wayland_pointer_click" "$1" "$2" 1024 768 >/dev/null 2>&1; }
# foot window
env -i PATH="$PATH" $ENVV WAYLAND_DISPLAY=wayland-0 foot sleep 600 >/dev/null 2>&1 &
FP=$!; PP="$PP $FP"
sleep 2
$G grim "$WORK/0_base.png"
click 20 12; sleep 0.8
$G grim "$WORK/1_menu_open.png"
click 600 400; sleep 0.8
$G grim "$WORK/2_after_click_window.png"
click 20 12; sleep 0.8
$G grim "$WORK/3_reopen.png"
$G wtype -s 700 -k Escape -s 300; sleep 0.6
$G grim "$WORK/4_after_esc.png"
click 20 12; sleep 0.8
move 60 12; sleep 1
$G grim "$WORK/5_hover_switch.png"
python3 - "$WORK" <<'PY'
import sys
from PIL import Image, ImageChops
w = sys.argv[1]
load = lambda n: Image.open(f"{w}/{n}.png").convert("RGB")
def diff(a, b):
    d = ImageChops.difference(load(a), load(b)).convert("L").point(lambda v: 255 if v > 12 else 0)
    return sum(1 for v in d.getdata() if v)
opened, outside, reopened, esc, hover = (diff("0_base", n) for n in
    ("1_menu_open", "2_after_click_window", "3_reopen", "4_after_esc", "5_hover_switch"))
print(f"open={opened} outside-click={outside} reopen={reopened} esc={esc} hover-switch={hover}")
assert opened > 20000, "top-bar menu did not open"
assert outside < 2000, "outside click did not close the menu"
assert reopened > 20000, "menu did not reopen"
assert esc < 2000, "Esc did not close the menu"
assert hover > 5000 and abs(hover - opened) > 2000, "hover did not switch to another menu"
print("menubar-menu smoke: ok")
PY
