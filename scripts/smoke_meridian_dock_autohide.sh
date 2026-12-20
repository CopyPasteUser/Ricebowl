#!/bin/sh
# Meridian S1.5 headless smoke: auto-hide Dock reveals when the pointer rests on the screen edge
# and hides again when the pointer leaves. Disposable labwc session; never touches the owner's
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
printf '{"version":1,"position":"bottom","tile_size":48,"auto_hide":true,"magnification":true,"magnification_scale":1.5}\n' \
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
$G grim -g "0,668 1024x100" "$WORK/hidden.png"
move 512 300; sleep 0.5
# --hold-ms keeps the virtual pointer alive at the edge (a destroyed pointer clears focus).
$G "$T/examples/wayland_pointer_click" --hold-ms 3000 512 767 1024 768 >/dev/null 2>&1 &
HP=$!
sleep 1.5
$G grim -g "0,668 1024x100" "$WORK/revealed.png"
wait "$HP" 2>/dev/null || true
move 512 300; sleep 1.2
$G grim -g "0,668 1024x100" "$WORK/rehidden.png"
python3 - "$WORK" <<'PY'
import sys
from PIL import Image, ImageChops
w = sys.argv[1]
load = lambda n: Image.open(f"{w}/{n}.png").convert("RGB")
def diff(a, b):
    d = ImageChops.difference(load(a), load(b)).convert("L").point(lambda v: 255 if v > 12 else 0)
    return sum(1 for v in d.getdata() if v)
reveal, rehide = diff("hidden", "revealed"), diff("hidden", "rehidden")
print(f"reveal changed px={reveal} rehidden-vs-hidden px={rehide}")
assert reveal > 2000, "Dock did not reveal at the screen edge"
assert rehide < 50, "Dock did not hide again after the pointer left"
print("dock-autohide smoke: ok")
PY
