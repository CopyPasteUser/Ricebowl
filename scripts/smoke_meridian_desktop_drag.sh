#!/bin/sh
# Meridian S6 headless smoke: Desktop icons are right-aligned, so dragging a file icon must follow
# the pointer (x is a right-edge margin), and dropping it on a folder icon moves the file into the
# folder. Disposable labwc session; never touches the owner's ~/.config, ~/.local or running session.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
T=${RICEBOWL_TARGET_DIR:-"$ROOT/components/riceplate-wayland/target"}/release
for bin in "$T/riceplate-native" "$T/examples/wayland_pointer_click"; do
    [ -x "$bin" ] || { echo "Missing built binary: $bin" >&2; exit 1; }
done
for cmd in labwc wlr-randr grim python3; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing required tool: $cmd" >&2; exit 1; }
done
WORK=$(mktemp -d "${TMPDIR:-/tmp}/ricebowl-meridian-desktop-drag.XXXXXX")
LP=""; PP=""
cleanup() {
    for pid in $PP $LP; do kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; done
    rm -rf "$WORK"
}
trap cleanup EXIT INT TERM
mkdir -p "$WORK/runtime" "$WORK/home/Desktop/Projects" "$WORK/config/ricebowl" "$WORK/data/applications"
chmod 0700 "$WORK/runtime" "$WORK/home" "$WORK/config" "$WORK/config/ricebowl"
printf '[Desktop Entry]\nType=Application\nName=Foot\nExec=foot\n' > "$WORK/data/applications/foot.desktop"
printf '{"version":1,"pins":["desktop:foot.desktop"]}\n' > "$WORK/config/ricebowl/meridian-dock.json"
printf '{"version":1,"mode":"light"}\n' > "$WORK/config/ricebowl/meridian-appearance.json"
printf '{"version":1,"position":"bottom","tile_size":48,"auto_hide":false,"magnification":true,"magnification_scale":1.5}\n' \
    > "$WORK/config/ricebowl/meridian-dock-prefs.json"
chmod 0600 "$WORK"/config/ricebowl/*.json
echo hello > "$WORK/home/Desktop/notes.txt"; echo hi > "$WORK/home/Desktop/todo.txt"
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
env -i PATH="$PATH" $ENVV WAYLAND_DISPLAY=wayland-0 RICEBOWL_DE_NESTED=0 RICEBOWL_DE_RECIPE=meridian RICEBOWL_DE_TRACE_DESKTOP=1 \
    "$T/riceplate-native" --recipe meridian >"$WORK/panel.log" 2>&1 &
PP=$!
sleep 2
kill -0 "$PP" 2>/dev/null || { cat "$WORK/panel.log" >&2; exit 1; }
CL="$T/examples/wayland_pointer_click"
POS="$WORK/config/ricebowl/native-file-positions.json"
drag() { $G env WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$CL" --drag-to "$1" "$2" "$3" "$4" 1024 768 >/dev/null 2>&1; sleep 1; }

# Desktop files stack in a right-aligned column: Projects, notes.txt, todo.txt (top to bottom).
$G grim "$WORK/before.png"
drag 560 300 963 445
python3 - "$POS" <<'PY'
import json, sys
records = json.load(open(sys.argv[1]))["records"]
xs = [r["x"] for r in records.values()]
# Right-edge margin of an icon moved to x=560 is about 1024-560-52: far from the 8px column.
if not xs or max(xs) < 300:
    sys.exit("file icon did not follow the pointer to the left (margins: %r)" % xs)
print("OK desktop-file-drag-follows-pointer: right margin %d" % max(xs))
PY
# Dropping a file on the Trash shortcut only asks for confirmation; nothing is deleted.
drag 963 222 560 300
grep -q "desktop file dropped on Trash: asking to confirm" "$WORK/panel.log" || {
    echo "drop on Trash did not open the confirmation" >&2; exit 1; }
[ -e "$WORK/home/Desktop/notes.txt" ] || { echo "file vanished without confirmation" >&2; exit 1; }
echo "OK desktop-drop-on-trash-asks-first"
$G "$CL" 672 484 1024 768 >/dev/null 2>&1; sleep 0.8
# Drop the moved file on the Projects folder icon.
drag 963 350 560 300
[ -f "$WORK/home/Desktop/Projects/notes.txt" ] && [ ! -e "$WORK/home/Desktop/notes.txt" ] || {
    echo "notes.txt was not moved into Projects" >&2; ls -R "$WORK/home/Desktop" >&2
    grep -v "primary panel" "$WORK/panel.log" | tail -n 15 >&2; exit 1; }
echo "OK desktop-file-drop-on-folder-moves-file"
# Rubber band over the right-hand column selects the remaining desktop files.
drag 1015 700 880 330
grep -q "desktop rubber band committed selected=\[\] files=[2-9]" "$WORK/panel.log" || {
    echo "rubber band did not select the files it covers" >&2
    grep "rubber band" "$WORK/panel.log" >&2; exit 1; }
echo "OK desktop-rubber-band-selects-files"
echo "PASS meridian-desktop-drag smoke"
