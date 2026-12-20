#!/bin/sh
# P0-6: XP Luna balloons on real labwc + the Luna Mako config the session renders.
#  * the volume card opened from the tray stays above a balloon (layer order);
#  * a balloon without an explicit timeout disappears after default-timeout;
#  * a critical balloon is not auto-dismissed.
# HOME/XDG are a temp dir, only processes started here are stopped.
# Usage: smoke_luna_balloon.sh [OUTDIR]   (labwc, mako in PATH; BALLOON_LAYER overrides)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
for tool in labwc mako notify-send grim wlr-randr dbus-run-session; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-balloon-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_TRAY=1
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
python3 - "$root" "$runtime" <<'PY'
import sys
from pathlib import Path
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import notification_prefs, recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
(runtime / "mako.conf").write_text(notification_prefs.render_session(None, luna=True))
PY
config=$(cat "$runtime/config-path")
if [ -n "${BALLOON_LAYER:-}" ]; then
    sed -i "s/^layer=.*/layer=$BALLOON_LAYER/" "$runtime/mako.conf"
    grep -q "^layer=$BALLOON_LAYER\$" "$runtime/mako.conf" || { echo "no layer key to override" >&2; exit 1; }
fi

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; root=$6
    compositor=; plate=; mako=
    cleanup() {
        for pid in "$mako" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$mako" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    fail() {
        echo "balloon: $1" >&2
        grim "$out/xp-luna-balloon-failure.png" 2>/dev/null || :
        exit 1
    }
    labwc --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,40p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    : > "$runtime/native.log"
    "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
    plate=$!
    count=0
    until [ -S "$runtime/riceplate-luna-desktop.sock" ]; do
        kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
        count=$((count + 1)); [ "$count" -lt 50 ] || fail "Luna IPC never started"
        sleep 0.2
    done
    mako --config "$runtime/mako.conf" >"$runtime/mako.log" 2>&1 &
    mako=$!
    sleep 1.5
    grim "$runtime/closed.png"
    # Default timeout (no --expire-time): XP-style balloon, then it must go away.
    notify-send --app-name=RiceBowl "Balloon title" "Balloon body text for the XP look"
    sleep 1.2
    grim "$out/xp-luna-balloon-shown.png"
    # Open the volume card over the balloon.
    "$clicker" --move-only 400 300 1024 768 >/dev/null; sleep 0.2
    # The tray icons sit 72 px further right when the session has no battery.
    volume_x=814
    for supply in /sys/class/power_supply/*; do
        if [ "$(cat "$supply/type" 2>/dev/null || :)" = Battery ] \
            && [ "$(cat "$supply/scope" 2>/dev/null || :)" != Device ]; then volume_x=742; fi
    done
    "$clicker" "${VOLUME_X:-$volume_x}" 753 1024 768 >/dev/null
    sleep 1
    grim "$out/xp-luna-balloon-under-volume.png"
    "$clicker" --move-only 740 520 1024 768 >/dev/null; sleep 0.2
    "$clicker" 740 520 1024 768 >/dev/null
    # Expiry: default-timeout=10000 ms from the notification above.
    sleep 11
    grim "$out/xp-luna-balloon-expired.png"
    # Critical: no automatic dismissal.
    notify-send --app-name=RiceBowl --urgency=critical "Critical title" "Stays until closed"
    sleep 12
    grim "$out/xp-luna-balloon-critical.png"
    python3 "$root/scripts/luna_balloon_check.py" "$out"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$root"
