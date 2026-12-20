#!/bin/sh
# Win10 window frames in a private headless labwc that runs the session's own
# generated config: dark frames, red close button under the pointer, then the
# live change to light and to accent title bars without a restart.
# Usage: smoke_win10_chrome.sh [OUTDIR]   (labwc from PATH)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
out=${1:-"$root/dist/riceplate-native-preview"}
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$clicker" || { echo 'Build the wayland_pointer_click example first' >&2; exit 1; }
for tool in labwc grim wlr-randr foot python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-win10-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; windows=
cleanup() {
    for pid in $windows "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() { echo "win10-chrome: $1" >&2; sed -n '1,40p' "$runtime/labwc.log" >&2 || :; exit 1; }
unset WAYLAND_DISPLAY DISPLAY LABWC_PID
for variable in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$variable"; done
(umask 077; mkdir -p "$runtime/config/ricebowl" "$runtime/home")
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman LC_ALL=C.UTF-8
export PYTHONPATH="$root" PYTHONDONTWRITEBYTECODE=1
prefs() { printf '%s\n' "$1" > "$runtime/config/ricebowl/win10_prefs.json"; }
prefs '{"dark_mode": true, "accent": "#0078d7", "titlebar_accent": false}'
config=$(python3 -c '
import os
from ricebowl.de import recipes, session
print(session._custom_labwc_config(recipes.load("win10"), os.environ["XDG_RUNTIME_DIR"]))')
: > "$config/autostart"
export RICEBOWL_DE_SESSION_CONFIG="$config" XDG_DATA_DIRS="$config/share:/usr/share"
labwc -C "$config" > "$runtime/labwc.log" 2>&1 & compositor=$!
export LABWC_PID=$compositor
count=0
until display=$(find "$runtime" -maxdepth 1 -name 'wayland-?' -type s -printf '%f\n' | head -1) && [ -n "$display" ]; do
    count=$((count + 1)); [ "$count" -lt 50 ] || fail 'labwc did not start'; sleep 0.1
done
export WAYLAND_DISPLAY="$display"
wlr-randr --output HEADLESS-1 --custom-mode 1000x600
open() { foot --override=csd.preferred=server -T "$1" -W "$2" sh -c 'sleep 60' >/dev/null 2>&1 & windows="$windows $!"; sleep 1; }
open Background 100x28
open Editor 60x14
shot() { sleep 0.5; grim "$out/win10-chrome-$1.png"; }
title() { # picture: most common colour of the front title bar, and its button strip
    python3 - "$out/win10-chrome-$1.png" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1]).convert("RGB")
row = [image.getpixel((500, y)) for y in range(600)]
import collections
runs, start = [], 0
for y in range(1, 601):
    if y == 600 or row[y] != row[start]:
        runs.append((start, y - start, row[start])); start = y
# The front window is centred: its title bar is the last flat run of 28 to 31 rows.
bars = [run for run in runs if 27 <= run[1] <= 31]
print("%d #%02x%02x%02x" % (bars[-1][0], *bars[-1][2]))
PY
}
shot dark
set -- $(title dark)
[ "$2" = '#1f1f1f' ] || fail "dark title bar is $2"
bar=$1
close=$(python3 - "$out/win10-chrome-dark.png" "$bar" <<'PY'
import sys
from PIL import Image
image, y = Image.open(sys.argv[1]).convert("RGB"), int(sys.argv[2])
x = 500
while image.getpixel((x, y + 2)) == (0x1f, 0x1f, 0x1f):
    x += 1
print(x - 13)
PY
)
"$clicker" --move-only "$close" "$((bar + 15))" 1000 600
shot close-hover
python3 - "$out/win10-chrome-close-hover.png" "$((close - 10))" "$((bar + 4))" <<'PY' || fail 'close button is not red under the pointer'
import sys
from PIL import Image
image = Image.open(sys.argv[1]).convert("RGB")
sys.exit(0 if image.getpixel((int(sys.argv[2]), int(sys.argv[3]))) == (0xe8, 0x11, 0x23) else 1)
PY
"$clicker" --move-only 5 590 1000 600
refresh() { python3 -c 'from ricebowl.de import ten_chrome; import sys; sys.exit(not ten_chrome.refresh())' || fail 'live refresh did nothing'; }
prefs '{"dark_mode": false, "accent": "#0078d7", "titlebar_accent": false}'; refresh; shot light
set -- $(title light); [ "$2" = '#ffffff' ] || fail "light title bar is $2"
prefs '{"dark_mode": true, "accent": "#107c10", "titlebar_accent": true}'; refresh; shot accent
set -- $(title accent); [ "$2" = '#107c10' ] || fail "accent title bar is $2"
echo 'Win10 chrome: PASS'
