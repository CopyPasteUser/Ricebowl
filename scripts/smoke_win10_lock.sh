#!/bin/sh
# Win10 lock screen in a private headless labwc: clock page, sign-in page after
# a click, typed password dots, Escape back to the clock. It never submits a
# password and never starts the fingerprint reader.
# Usage: smoke_win10_lock.sh [OUTDIR]   (labwc from PATH)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
out=${1:-"$root/dist/riceplate-native-preview"}
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
for tool in labwc grim wlr-randr wtype python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-win10-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; locker=
cleanup() {
    for pid in "$locker" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() { echo "win10-lock: $1" >&2; sed -n '1,40p' "$runtime/lock.log" >&2 || :; exit 1; }
unset WAYLAND_DISPLAY DISPLAY LABWC_PID
for variable in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$variable"; done
mkdir -p "$runtime/config" "$runtime/home" "$runtime/labwc"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman LC_ALL=C.UTF-8
export USER=example RICEBOWL_LOCK_NO_FPRINT=1
labwc -C "$runtime/labwc" > "$runtime/labwc.log" 2>&1 & compositor=$!
count=0
until display=$(find "$runtime" -maxdepth 1 -name 'wayland-?' -type s -printf '%f\n' | head -1) && [ -n "$display" ]; do
    count=$((count + 1)); [ "$count" -lt 50 ] || fail 'labwc did not start'; sleep 0.1
done
export WAYLAND_DISPLAY="$display"
wlr-randr --output HEADLESS-1 --custom-mode "${SIZE:-1280x800}"
width=${SIZE:-1280x800}; height=${width#*x}; width=${width%x*}
: > "$runtime/ready"
"$native" --lock --recipe win10 --wallpaper "$root/assets/wallpapers/${WALLPAPER:-ten-midnight}.jpg" \
    --ready-fd 3 3> "$runtime/ready" > "$runtime/lock.log" 2>&1 & locker=$!
count=0
until grep -q locked "$runtime/ready"; do
    count=$((count + 1)); [ "$count" -lt 50 ] || fail 'the screen was not locked'; sleep 0.1
done
sleep 2
shot() { sleep 0.7; grim "$out/win10-lock-$1.png"; }
same() { # a b: prints yes when the pictures are equal outside the clock
    python3 - "$out/win10-lock-$1.png" "$out/win10-lock-$2.png" <<'PY'
import sys
from PIL import Image, ImageChops
a, b = (Image.open(path).convert("RGB") for path in sys.argv[1:])
w, h = a.size
print("no" if ImageChops.difference(a, b).crop((w // 3, 0, w, h // 2)).getbbox() else "yes")
PY
}
shot clock
"$clicker" 20 20 "$width" "$height"
shot sign-in
[ "$(same clock sign-in)" = no ] || fail 'a click did not open the sign-in page'
wtype -s 400 abc
shot typed
wtype -s 400 -k Escape
shot clock-again
[ "$(same clock clock-again)" = yes ] || fail 'Escape did not return to the clock'
kill -0 "$locker" || fail 'the locker stopped'
echo 'Win10 lock: PASS'
