#!/bin/sh
# Win10 Start menu in a private headless labwc with a virtual pointer and
# keyboard: the menu gets its own size, a tile is resized, unpinned and an
# application pinned from its context menu, and a typed search launches.
# Only processes started here are stopped; no host config is touched.
# Usage: smoke_win10_start.sh [OUTDIR]   (labwc from PATH)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
for tool in labwc grim wlr-randr wtype; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-win10-start-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; plate=
cleanup() {
    for pid in "$plate" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() {
    echo "Win10 Start: $1" >&2
    sed -n '1,60p' "$runtime/native.log" >&2 || :
    grim "$out/win10-start-failure.png" 2>/dev/null || :
    exit 1
}
mkdir -p "$runtime/config/ricebowl" "$runtime/data/applications" "$runtime/labwc" \
    "$runtime/mock-bin" "$runtime/home"
unset WAYLAND_DISPLAY DISPLAY LABWC_PID
# A caller inside a RiceBowl session must not lend its pipes and recipe.
for name in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$name"; done
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DATA_HOME="$runtime/data" XDG_DATA_DIRS="$runtime/data" LC_ALL=C.UTF-8
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_TRACE_MENU=1 RICEBOWL_DE_TRACE_WINDOWS=1 USER=win10user
app() { # id name
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=true\nCategories=Utility;\n' "$2" \
        > "$runtime/data/applications/$1.desktop"
}
app alpha Alpha
app beta Beta
app gamma Gamma
prefs="$runtime/config/ricebowl/win10_prefs.json"
cat > "$prefs" <<'JSON'
{"accent": "#107c10", "pinned_apps": [], "titlebar_accent": true, "tiles": [
  {"app_id": "alpha", "label": "Alpha", "wide": false, "accent_override": null},
  {"app_id": "beta", "label": "Beta", "wide": false, "accent_override": null}]}
JSON
printf '#!/bin/sh\nprintf "gio %%s\\n" "$*" >> "$XDG_RUNTIME_DIR/calls"\n' > "$runtime/mock-bin/gio"
chmod 0700 "$runtime/mock-bin/gio"
export PATH="$runtime/mock-bin:$PATH"
: > "$runtime/calls"
install -m 0600 "$root/examples/wayland/win10.json" "$runtime/win10.json"

labwc --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
compositor=$!
count=0
while [ ! -S "$runtime/wayland-0" ]; do
    count=$((count + 1)); [ "$count" -lt 40 ] || { cat "$runtime/labwc.log" >&2; exit 1; }
    sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
output=$(wlr-randr | sed -n '1s/[[:space:]].*//p')
wlr-randr --output "$output" --custom-mode 1280x800@60Hz --scale 1
"$native" --recipe "$runtime/win10.json" >"$runtime/native.log" 2>&1 &
plate=$!
sleep 4
kill -0 "$plate" 2>/dev/null || fail 'RicePlate exited'

click() { "$clicker" "$@" 1280 800 >/dev/null; sleep 0.8; }
shot() { grim "$out/win10-start-$1.png"; }
tiles() { # expected list of app:wide
    count=0
    until [ "$(python3 -c 'import json, sys
print(*("%s:%d" % (t["app_id"], t["wide"]) for t in json.load(open(sys.argv[1]))["tiles"]))' "$prefs")" = "$1" ]; do
        count=$((count + 1)); [ "$count" -lt 30 ] || { cat "$prefs" >&2; fail "tiles are not: $1"; }
        sleep 0.1
    done
}
# 800 px screen, 40 px panel, 640x560 menu: its top left is (0, 200).
click 24 780
shot open
[ "$(grep -c 'compositor sets native menu' "$runtime/native.log" || :)" = 0 ] || fail 'the size was not granted'
python3 - "$out/win10-start-open.png" <<'PY' || fail 'the menu is not painted at its place'
import sys
from PIL import Image
image = Image.open(sys.argv[1]).convert("RGB")
assert image.getpixel((2, 202)) == (0x16, 0x16, 0x16), image.getpixel((2, 202))
assert image.getpixel((400, 250)) == (0x10, 0x7C, 0x10), image.getpixel((400, 250))
PY
# Rows below the pointer: Open, Unpin/Pin, size or taskbar, taskbar.
row() { # x y row-center-offset
    click --right-click "$1" "$2"
    [ -z "${4:-}" ] || shot "$4"
    click $(($1 + 30)) $(($2 + $3))
}
row 400 250 67 menu
grep -q 'task menu action=TileWide' "$runtime/native.log" || fail 'no tile resize'
tiles 'alpha:1 beta:0'
shot wide
# The menu came back by itself; Beta moved to the third cell.
row 560 250 45
tiles 'alpha:1'
# The list: letter A, Alpha, letter B, Beta.
row 120 370 45
tiles 'alpha:1 beta:0'
shot pinned
grep -q titlebar_accent "$prefs" || fail 'a Settings key was lost'
# A new virtual keyboard needs a moment before its first key arrives.
wtype -s 400 gam; sleep 0.8
shot search
wtype -k Return; sleep 1
grep -q 'gio launch .*/gamma.desktop' "$runtime/calls" || fail 'search did not launch Gamma'
echo 'Win10 Start: PASS'
