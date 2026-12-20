#!/bin/sh
# Meridian S5 headless smoke: a Hot Corner fires only after the pointer has rested in it for the
# configured delay; a quick pass through the corner does nothing. Disposable labwc session; never
# touches the owner's ~/.config, ~/.local or running session.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
T=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}/release
for bin in "$T/riceplate-native" "$T/examples/wayland_pointer_click"; do
    [ -x "$bin" ] || { echo "Missing built binary: $bin" >&2; exit 1; }
done
for cmd in labwc wlr-randr grim python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done
WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-hot-corner.XXXXXX")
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
printf '{"version":1,"position":"bottom","tile_size":48,"auto_hide":false,"magnification":false,"magnification_scale":1.5}\n' \
    > "$WORK/config/ricebowl/meridian-dock-prefs.json"
printf '{"version":1,"bottom_right":"launchpad","dwell_ms":600}\n' > "$WORK/config/ricebowl/meridian-hot-corners.json"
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
env -i PATH="$PATH" $ENVV WAYLAND_DISPLAY=wayland-0 RICEBOWL_DE_NESTED=0 RICEBOWL_DE_RECIPE=meridian \
    "$T/riceplate-native" --recipe meridian >"$WORK/panel.log" 2>&1 &
PP=$!
sleep 2
kill -0 "$PP" 2>/dev/null || { cat "$WORK/panel.log" >&2; exit 1; }
move() { $G "$T/examples/wayland_pointer_click" --move-only "$1" "$2" 1024 768 >/dev/null 2>&1; }
shot() { $G grim -g "100,100 800x500" "$WORK/$1.png"; }  # centre only: the cursor is drawn into grim shots
move 60 650; sleep 2; shot idle
move 1023 767; sleep 0.2; move 60 650; sleep 1; shot quick
cmp -s "$WORK/idle.png" "$WORK/quick.png" || { echo "FAIL: a quick pass through the corner triggered the action" >&2; exit 1; }
move 1023 767; sleep 0.25; shot early
cmp -s "$WORK/idle.png" "$WORK/early.png" || { echo "FAIL: the action fired before the delay ended" >&2; exit 1; }
sleep 1.2; shot late
cmp -s "$WORK/idle.png" "$WORK/late.png" && { echo "FAIL: resting in the corner past the delay did nothing" >&2; exit 1; }
echo "PASS: hot corner fires only after the delay and ignores quick passes"
