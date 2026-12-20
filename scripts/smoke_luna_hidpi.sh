#!/bin/sh
# P0-1: real labwc + virtual pointer gate for a sharp XP Luna shell at any
# scale. On a 2560x1440 headless output at scale 2, 1.5 and 1.25 it checks that
#  * every shell surface (taskbar, desktop icons, tooltip, tray card, task
#    menu, desktop menu, Turn Off dialog) gets its own preferred scale from
#    wp_fractional_scale_v1 and paints a buffer at that scale;
#  * Start, a task button, the tray volume icon and the desktop answer at the
#    SAME logical pointer coordinates as at scale 1 (hit geometry is logical);
#  * taskbar clock and desktop label edges are at least as sharp as the 1x
#    reference (scripts/luna_hidpi_check.py), i.e. not an upscaled buffer;
#    a desktop icon pictogram, the three Quick Launch glyphs, the tray volume
#    card text and the Turn Off dialog title get the same check against 1x
#    captures of the same icon, taskbar, card and dialog.
# Captures go to OUTDIR. Only processes started here are stopped; HOME/XDG
# are a temp dir, no host config is touched.
# Usage: smoke_luna_hidpi.sh [OUTDIR]   (labwc from PATH or LABWC_BIN)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=${LABWC_BIN:-$(command -v labwc)} || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype foot cc; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-hidpi-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_TRAY=1 RICEBOWL_DE_TRACE_WINDOWS=1
export RICEBOWL_DE_TRACE_MENU=1 RICEBOWL_DE_TRACE_DESKTOP=1 RICEBOWL_DE_TRACE_SCALE=1
export RICEBOWL_DE_TRACE_ICONS=1
# The taskbar clock shows the same digits in every capture and on every run: the
# edge sharpness of a clock string at a fractional scale depends on its glyphs
# (measured 72-88% of the 1x reference over the day for the very same
# renderer), so a live clock would make the gate depend on the time of day. Only
# the RicePlate process gets the frozen wall clock (10:30 AM, 2026-12-05 UTC).
cc -shared -fPIC -o "$runtime/fixed_clock.so" "$root/scripts/fixed_clock_shim.c" -ldl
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
    compositor=; plate=; window=; keeper=
    cleanup() {
        for pid in "$window" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$window" "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    fail() {
        echo "P0-1 luna-hidpi: $1" >&2
        sed -n "1,80p" "$runtime/native.log" >&2 || :
        cp "$runtime/native.log" "$out/xp-luna-hidpi-failure.log" 2>/dev/null || :
        grim "$out/xp-luna-hidpi-failure.png" 2>/dev/null || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    wait_log() { # pattern minimum-count message
        n=0
        while [ "$(count_log "$1")" -lt "$2" ] && [ "$n" -lt 60 ]; do
            n=$((n + 1)); sleep 0.1
        done
        [ "$(count_log "$1")" -ge "$2" ] || fail "$3"
    }
    check() { python3 "$root/scripts/luna_hidpi_check.py" "$@" || fail "pixel check $* failed"; }
    "$labwc_bin" --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    n=0
    while [ "$n" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,40p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; n=$((n + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    version=$("$labwc_bin" --version | sed -n 1p)
    tag=$(printf "%s" "$version" | sed "s/[^0-9.]//g")
    # A seat only has a keyboard once a (virtual) one exists.
    wtype -k F13 -s 200000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!

    start_plate() {
        : > "$runtime/native.log"
        env LD_PRELOAD="$runtime/fixed_clock.so" TZ=UTC RICEBOWL_TEST_FIXED_EPOCH=1796466600 \
            "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
        plate=$!
        n=0
        until [ -S "$runtime/riceplate-luna-desktop.sock" ] && [ "$(count_log "desktop layout icons=")" -ge 1 ]; do
            kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
            n=$((n + 1)); [ "$n" -lt 60 ] || fail "Luna IPC never started"
            sleep 0.2
        done
        sleep 1.5
    }
    stop_plate() {
        kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=
        rm -f "$runtime/riceplate-luna-desktop.sock"
    }

    # The volume icon, right-anchored (x = width - 283: network, volume, battery, clock;
    # 72 px further right, width - 211, when the host has no battery item).
    tray_off=211
    for supply in /sys/class/power_supply/*; do
        if [ "$(cat "$supply/type" 2>/dev/null || :)" = Battery ] \
            && [ "$(cat "$supply/scope" 2>/dev/null || :)" != Device ]; then tray_off=283; fi
    done

    # ---- 1x reference on the same panel (2560x1440, scale 1).
    wlr-randr --output "$output" --custom-mode 2560x1440@60Hz --scale 1
    sleep 0.5
    start_plate
    "$clicker" --move-only 1280 480 2560 1440 >/dev/null; sleep 0.2
    grim "$runtime/ref-1x.png"
    cp "$runtime/ref-1x.png" "$out/xp-luna-hidpi-2560x1440-scale1-$tag.png"
    icon=$(sed -n "s/.*desktop layout icons=\[(0, Some((\([0-9]*\), \([0-9]*\))).*/\1 \2/p" "$runtime/native.log" | tail -n 1)
    [ -n "$icon" ] || fail "no desktop icon layout"
    set -- $icon; ix=$1; iy=$2
    # The same tray volume card and Turn Off dialog at 1x are the references
    # for their sharpness checks below.
    "$clicker" --move-only $((2560 - tray_off)) $((1440 - 15)) 2560 1440 >/dev/null; sleep 0.15
    "$clicker" $((2560 - tray_off)) $((1440 - 15)) 2560 1440 >/dev/null
    wait_log "Luna status card Some(Volume)" 1 "1x reference: tray volume icon did not open its card"
    sleep 0.8
    grim "$runtime/ref-tray.png"
    cp "$runtime/ref-tray.png" "$out/xp-luna-hidpi-2560x1440-scale1-$tag-tray-volume.png"
    "$clicker" --move-only 1280 720 2560 1440 >/dev/null; sleep 0.15
    "$clicker" 1280 720 2560 1440 >/dev/null; sleep 0.6
    "$native" --desktop-command turn-off >/dev/null 2>&1 || fail "1x reference: turn-off command failed"
    sleep 1
    grim "$runtime/ref-dialog.png"
    cp "$runtime/ref-dialog.png" "$out/xp-luna-hidpi-2560x1440-scale1-$tag-turn-off.png"
    wtype -k Escape; sleep 0.4
    stop_plate

    for scale in 2 1.5 1.25; do
        wlr-randr --output "$output" --custom-mode 2560x1440@60Hz --scale "$scale"
        sleep 0.5
        lw=$(printf "%s %s\n" 2560 "$scale" | awk "{printf \"%d\", \$1/\$2}")
        lh=$(printf "%s %s\n" 1440 "$scale" | awk "{printf \"%d\", \$1/\$2}")
        s120=$(printf "%s\n" "$scale" | awk "{printf \"%d\", \$1*120}")
        name="xp-luna-hidpi-2560x1440-scale$scale-$tag"
        start_plate
        # Taskbar and desktop icons received the preferred scale.
        wait_log "surface preferred scale $s120/120" 2 "shell surfaces did not get preferred scale $s120/120"
        click() { "$clicker" --move-only "$1" "$2" "$lw" "$lh" >/dev/null; sleep 0.15; "$clicker" "$1" "$2" "$lw" "$lh" >/dev/null; }
        rclick() { "$clicker" --move-only "$1" "$2" "$lw" "$lh" >/dev/null; sleep 0.15; "$clicker" --right-click "$1" "$2" "$lw" "$lh" >/dev/null; }
        away() { "$clicker" --move-only $((lw / 2)) $((lh / 3)) "$lw" "$lh" >/dev/null; sleep 0.2; }
        away
        grim "$runtime/idle.png"; cp "$runtime/idle.png" "$out/$name-desktop.png"
        check sharp "$runtime/ref-1x.png" "$runtime/idle.png" "$scale" "$lw" "$lh" "$ix" "$iy"
        check sharp-region icon "$runtime/ref-1x.png" "$runtime/idle.png" "$scale" "$lw" "$lh" "$ix" "$iy"
        check sharp-region quick "$runtime/ref-1x.png" "$runtime/idle.png" "$scale" "$lw" "$lh"

        # ---- Desktop: a left click on the first icon selects it, at logical coordinates.
        click $((ix + 52)) $((iy + 44))
        sleep 0.5
        grim "$runtime/icon.png"
        check changed "$runtime/idle.png" "$runtime/icon.png" "$scale" "$ix" "$iy" 104 88
        # ---- Desktop: right click on empty desktop opens the desktop menu at the SAME logical point.
        dx=$((lw / 2)); dy=$((lh / 3))
        rclick "$dx" "$dy"
        wait_log "desktop context menu opened at ($dx, $dy)" 1 "desktop menu did not open at logical ($dx, $dy)"
        sleep 0.6
        grim "$out/$name-desktop-menu.png"
        key_escape() { wtype -k Escape; sleep 0.4; }
        key_escape
        click $((lw / 2)) $((lh / 2))
        sleep 0.4

        # ---- Desktop: a rubber band dragged over empty desktop is drawn at the output scale.
        bx=$((lw / 2)); by=$((lh / 3)); bw=240; bh=140
        WAYLAND_CLICK_DRAG_HOLD_MS=2500 "$clicker" --drag-to $((bx + bw)) $((by + bh)) $bx $by "$lw" "$lh" >"$runtime/drag.log" 2>&1 &
        dragger=$!
        sleep 1.2
        grim "$runtime/band.png"; cp "$runtime/band.png" "$out/$name-rubber-band.png"
        # The band buffer is the scaled one: ceil(logical x scale) on both axes (not a 1x buffer).
        bufw=$(( (lw * s120 + 119) / 120 )); bufh=$(( (lh * s120 + 119) / 120 ))
        wait_log "desktop canvas ${lw}x${lh} at $s120/120, buffer ${bufw}x${bufh}, band=true" 1 "rubber band buffer is not ${bufw}x${bufh} at $s120/120"
        # The 8x8 keyboard-focus marker of the gesture is a ceil(8 x scale) square.
        mark=$(( (8 * s120 + 119) / 120 ))
        wait_log "keyboard focus marker at $s120/120, buffer ${mark}x${mark}" 1 "keyboard focus marker is not ${mark}x${mark} at $s120/120"
        wait "$dragger" 2>/dev/null || :
        check band "$runtime/band.png" "$scale" $bx $by $bw $bh
        sleep 0.4

        # ---- Start: the Start button at logical (30, lh - 12).
        away
        click 30 $((lh - 12))
        wait_log "menu trace show Some" 1 "Start did not open at logical (30, $((lh - 12)))"
        sleep 0.8
        grim "$out/$name-start.png"
        click 30 $((lh - 12))
        sleep 0.6

        # ---- Tooltip: hover Start.
        away
        "$clicker" --move-only 30 $((lh - 12)) "$lw" "$lh" >/dev/null; sleep 1.3
        wait_log "tooltip shown text=" 1 "Start tooltip did not appear"
        grim "$out/$name-tooltip.png"
        away

        # ---- Tray: the volume icon, right-anchored (see tray_off above).
        click $((lw - tray_off)) $((lh - 15))
        wait_log "Luna status card Some(Volume)" 1 "tray volume icon did not open its card at logical $((lw - tray_off))"
        sleep 0.8
        grim "$runtime/tray.png"; cp "$runtime/tray.png" "$out/$name-tray-volume.png"
        check sharp-region tray "$runtime/ref-tray.png" "$runtime/tray.png" "$scale" "$lw" "$lh"
        click $((lw / 2)) $((lh / 2))
        sleep 0.6

        # ---- Task button: a real foot window, right click opens the task menu, Minimize acts.
        foot --app-id foot -o colors.background=203040 sh -c "sleep 120" >"$runtime/foot.log" 2>&1 &
        window=$!
        wait_log "task icon app_id=foot" 1 "foot window never appeared as a task"
        sleep 1.5
        away
        bx=282; by=$((lh - 15))
        rclick "$bx" "$by"
        sleep 0.8
        grim "$out/$name-task-menu.png"
        rowy=$((lh - 30 - 102 + 3 + 1 * 24 + 12))
        click $((bx + 40)) "$rowy"
        wait_log "task menu action=Minimize" 1 "task menu Minimize was not invoked at logical ($((bx + 40)), $rowy)"
        kill "$window" 2>/dev/null || :; wait "$window" 2>/dev/null || :; window=
        sleep 0.5

        # ---- Dialog: Turn Off Computer, through the desktop command path.
        "$native" --desktop-command turn-off >/dev/null 2>&1 || fail "turn-off command failed"
        sleep 1
        grim "$runtime/dialog.png"; cp "$runtime/dialog.png" "$out/$name-turn-off.png"
        check sharp-region dialog "$runtime/ref-dialog.png" "$runtime/dialog.png" "$scale" "$lw" "$lh"
        key_escape
        wait_log "surface preferred scale $s120/120" 5 "shell surfaces did not get preferred scale $s120/120"
        wait_log "menu trace preferred scale $s120/120" 1 "Start menu did not get preferred scale $s120/120"
        echo "P0-1 luna-hidpi scale $scale: logical ${lw}x${lh}, Start/desktop/tray/task at logical coordinates, sharp ($version)"
        stop_plate
    done
    echo "P0-1 luna-hidpi PASS ($version)"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root"
