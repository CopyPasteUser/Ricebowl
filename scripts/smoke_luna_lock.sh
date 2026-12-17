#!/bin/sh
# XP Luna lock screen in a private headless labwc: the blue welcome page with
# the user tile, typed password dots, Escape clears them. It never submits a
# password and never starts the fingerprint reader.
# Usage: smoke_luna_lock.sh [OUTDIR]   (labwc from PATH)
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
runtime=$(mktemp -d -t ricebowl-luna-lock-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; locker=
cleanup() {
    for pid in "$locker" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() { echo "luna-lock: $1" >&2; sed -n '1,40p' "$runtime/lock.log" >&2 || :; exit 1; }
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
"$native" --lock --recipe xp-luna --ready-fd 3 3> "$runtime/ready" > "$runtime/lock.log" 2>&1 & locker=$!
count=0
until grep -q locked "$runtime/ready"; do
    count=$((count + 1)); [ "$count" -lt 50 ] || fail 'the screen was not locked'; sleep 0.1
done
sleep 2
shot() { sleep 0.7; grim "$out/luna-lock-$1.png"; }
check() { # what: prints a reason when a picture is wrong, nothing when right
    python3 - "$out" "$1" <<'PY'
import sys
from PIL import Image, ImageChops
out, what = sys.argv[1:]
def load(shot):
    return Image.open(f"{out}/luna-lock-{shot}.png").convert("RGB")
def count(img, colour, box):
    pixels = img.crop(box).getdata()
    return sum(all(abs(a - b) <= 6 for a, b in zip(p, colour)) for p in pixels)
welcome = load("welcome")
w, h = welcome.size
upper = (0, 0, w, h * 4 // 5)  # the lower bar holds the ticking clock
if what == "welcome":
    blue = count(welcome, (0x5A, 0x7E, 0xDC), (0, 0, w, h))
    bars = count(welcome, (0x00, 0x30, 0x9C), (0, 0, w, h // 12))
    if blue < w * h // 10 or bars < w * 20:
        print(f"no welcome page (blue {blue}, bars {bars})")
elif what == "typed":
    if not ImageChops.difference(welcome.crop(upper), load("typed").crop(upper)).getbbox():
        print("typing drew no password dots")
elif what == "cleared":
    if ImageChops.difference(welcome.crop(upper), load("cleared").crop(upper)).getbbox():
        print("Escape did not clear the password")
PY
}
shot welcome
why=$(check welcome); [ -z "$why" ] || fail "$why"
wtype -s 400 abc
shot typed
why=$(check typed); [ -z "$why" ] || fail "$why"
wtype -s 400 -k Escape
shot cleared
why=$(check cleared); [ -z "$why" ] || fail "$why"
kill -0 "$locker" || fail 'the locker stopped'
echo 'XP Luna lock: PASS'
