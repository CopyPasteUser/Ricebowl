#!/bin/sh
# XP Luna tray popups: real labwc + virtual pointer.
#  * clicking the tray volume icon opens the XP volume popup (beige card with
#    slider, output device list, Mute checkbox and Sound link) in the
#    bottom-right corner; brightness is NOT on this card any more, it lives in
#    the power card (opened from the battery icon, checked when the session
#    has a battery);
#  * a click outside the card dismisses it;
#  * clicking the network icon opens the Wi-Fi list popup (blue title bar, a
#    two-line status strip and, with no adapter, an explanation in the list);
#  * P1-9: Fn keys (mic mute, media) answer with a notice built from the
#    read-back state ("Microphone: Unavailable" / "Media: ..." when the
#    disposable session has no audio service or player: never a faked state).
#    On Luna that notice is a yellow balloon-style card (checked below);
#  * with no NetworkManager / WirePlumber in the disposable session the popups
#    must say so (state is read from the real services, never invented).
# The tray icons sit 72 px further right when the session has no battery (the
# battery item is hidden then), so the click targets follow /sys/class/power_supply.
# Only processes started here are stopped; HOME/XDG are a temp dir, no host
# config is touched. Usage: smoke_luna_tray_popups.sh [OUTDIR]  (labwc in PATH)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=${LABWC_BIN:-$(command -v labwc)} || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-traypop-XXXXXXXX)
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
from ricebowl.de import recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; root=$7
    compositor=; plate=
    cleanup() {
        for pid in "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    fail() {
        echo "tray popups: $1" >&2
        sed -n "1,60p" "$runtime/native.log" >&2 || :
        grim "$out/xp-luna-traypopup-failure.png" 2>/dev/null || :
        exit 1
    }
    wait_log() { # pattern count message
        count=0
        while [ "$(grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :)" -lt "$2" ] && [ "$count" -lt 60 ]; do
            count=$((count + 1)); sleep 0.1
        done
        [ "$(grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :)" -ge "$2" ] || fail "$3"
    }
    "$labwc_bin" --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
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
    sleep 1.5
    grim "$runtime/closed.png"; cp "$runtime/closed.png" "$out/xp-luna-panel-closed.png"

    # Tray icons, logical px on the 1024x768 output (network, volume, battery, clock).
    has_battery=0
    for supply in /sys/class/power_supply/*; do
        if [ "$(cat "$supply/type" 2>/dev/null || :)" = Battery ] \
            && [ "$(cat "$supply/scope" 2>/dev/null || :)" != Device ]; then has_battery=1; fi
    done
    if [ "$has_battery" = 1 ]; then
        vx=${VOLUME_X:-742}; nx=${NETWORK_X:-712}; bx=${BATTERY_X:-772}
    else
        vx=${VOLUME_X:-814}; nx=${NETWORK_X:-786}; bx=
    fi
    iy=753
    "$clicker" --move-only 400 300 1024 768 >/dev/null; sleep 0.2
    "$clicker" "$vx" "$iy" 1024 768 >/dev/null
    wait_log "Luna status card Some(Volume)" 1 "clicking the volume icon opened no popup"
    sleep 0.5
    grim "$out/xp-luna-volume-popup.png"
    # Click inside the transparent part of the popup surface: dismisses it.
    # P1-9 Fn keys reach RicePlate through its private socket (the labwc binds
    # run exactly this command); each must produce a visible, honest notice.
    "$native" --desktop-command mic-mute
    # P1-1: the notice is in the session language (English or German).
    wait_log "key notice \\(Microphone\\|Mikrofon\\): " 1 "mic-mute key produced no notice"
    sleep 0.4; grim "$out/xp-luna-mic-mute-osd.png"
    "$native" --desktop-command media-play-pause
    wait_log "key notice \\(Media\\|Medien\\): " 1 "media key produced no notice"
    "$native" --desktop-command bluetooth-toggle
    wait_log "key notice Bluetooth: " 1 "bluetooth key produced no notice"
    "$clicker" --move-only 740 520 1024 768 >/dev/null; sleep 0.2
    "$clicker" 740 520 1024 768 >/dev/null
    sleep 0.6
    grim "$runtime/dismissed.png"
    "$clicker" "$nx" "$iy" 1024 768 >/dev/null
    wait_log "Luna status card Some(Network)" 1 "clicking the network icon opened no popup"
    sleep 1.2
    grim "$out/xp-luna-network-popup.png"
    if [ -n "$bx" ]; then
        "$clicker" --move-only 400 300 1024 768 >/dev/null; sleep 0.2
        "$clicker" 400 300 1024 768 >/dev/null; sleep 0.5
        "$clicker" "$bx" "$iy" 1024 768 >/dev/null
        wait_log "Luna status card Some(Power)" 1 "clicking the battery icon opened no popup"
        sleep 0.8
        grim "$out/xp-luna-power-popup.png"
    fi
    python3 "$root/scripts/luna_tray_popups_check.py" "$runtime" "$out" "$has_battery"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root"
