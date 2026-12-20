#!/bin/sh
# P1-4: native RicePlate applies Luna clock and taskbar settings written by the
# Control Panel while it runs (no restart): auto-hide, Quick Launch, 12h clock.
# Disposable headless labwc, temporary HOME/XDG; ends only processes it starts.
# Usage: smoke_riceplate_live_prefs.sh [path-to-riceplate-native]
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native=${1:-$root/components/riceplate-wayland/target/release/riceplate-native}
[ -x "$native" ] || native="$root/components/riceplate-wayland/target/debug/riceplate-native"
for command in labwc grim dbus-run-session wlr-randr; do
    command -v "$command" >/dev/null || { echo "Missing: $command" >&2; exit 1; }
done
test -x "$native" || { echo "Build riceplate-native first" >&2; exit 1; }
runtime=$(mktemp -d)
chmod 0700 "$runtime"
trap 'rm -rf -- "$runtime"' EXIT
mkdir -m 0700 -p "$runtime/config/ricebowl"
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
cat > "$runtime/write_pref.py" <<'PY'
import json, os, sys, tempfile
directory = os.path.join(os.environ["XDG_CONFIG_HOME"], "ricebowl")
name, payload = sys.argv[1], json.loads(sys.argv[2])
fd, tmp = tempfile.mkstemp(dir=directory, prefix=".tmp-")
with os.fdopen(fd, "w") as out:
    json.dump({"version": 1, **payload}, out)
os.chmod(tmp, 0o600)
os.replace(tmp, os.path.join(directory, name))   # atomic, as the Control Panel does
PY
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=1
python3 "$runtime/write_pref.py" luna-taskbar.json '{"auto_hide": true, "quick_launch": true}'
python3 "$runtime/write_pref.py" luna-panel.json '{"clock_format": "24h"}'

timeout 120 dbus-run-session -- sh -eu -c '
    root=$1; runtime=$2; native=$3
    labwc --config-dir "$root/ricebowl/de/resources/labwc" --startup true \
        > "$runtime/labwc.log" 2>&1 &
    wm=$!
    plate=
    cleanup() {
        [ -z "$plate" ] || { kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; }
        kill "$wm" 2>/dev/null || :; wait "$wm" 2>/dev/null || :
    }
    trap cleanup EXIT
    i=0
    while [ "$i" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$wm" || { sed -n "1,60p" "$runtime/labwc.log"; exit 1; }
        sleep .25; i=$((i+1))
    done
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    "$native" --recipe "$runtime/luna.json" >"$runtime/plate.log" 2>&1 &
    plate=$!
    sleep 1.5
    kill -0 "$plate" || { cat "$runtime/plate.log"; exit 1; }
    shot() { grim - > "$runtime/$1.png"; }
    pref() { python3 "$runtime/write_pref.py" "$2" "$3"; sleep 1; shot "$1"; }
    shot hidden
    pref shown luna-taskbar.json "{\"auto_hide\": false, \"quick_launch\": true}"
    pref noquick luna-taskbar.json "{\"auto_hide\": false, \"quick_launch\": false}"
    pref quick luna-taskbar.json "{\"auto_hide\": false, \"quick_launch\": true}"
    pref twelve luna-panel.json "{\"clock_format\": \"12h\"}"
    pref hideagain luna-taskbar.json "{\"auto_hide\": true, \"quick_launch\": true}"
    kill -0 "$plate"
    /usr/bin/python3 - "$runtime" <<PY
from pathlib import Path
from PIL import Image, ImageChops
import sys
root = Path(sys.argv[1])
names = ("hidden", "shown", "noquick", "quick", "twelve", "hideagain")
frames = {n: Image.open(root / f"{n}.png").convert("RGB") for n in names}
def changed(a, b, box):
    diff = ImageChops.difference(frames[a].crop(box), frames[b].crop(box))
    return sum(any(p) for p in diff.getdata())
bar = (0, 728, 1024, 768)
left, right = (0, 728, 260, 768), (900, 728, 1024, 768)
results = {
    "auto-hide off expands the running panel": changed("hidden", "shown", bar),
    "Quick Launch off changes the taskbar": changed("shown", "noquick", left),
    "Quick Launch back on restores it": changed("shown", "quick", left),
    "12-hour clock changes the clock area": changed("quick", "twelve", right),
    "auto-hide on collapses it again": changed("hidden", "hideagain", bar),
}
for label, value in results.items():
    print(f"INFO: {label}: {value} px")
assert results["auto-hide off expands the running panel"] > 3000
assert results["Quick Launch off changes the taskbar"] > 100
assert results["Quick Launch back on restores it"] < 60
assert results["12-hour clock changes the clock area"] > 30
assert results["auto-hide on collapses it again"] < 1500
PY
    echo "PASS: RicePlate applied auto-hide, Quick Launch and clock changes live"
' sh "$root" "$runtime" "$native"
