#!/bin/sh
# LX5 + LX6: real labwc + virtual pointer/keyboard gate.
#  * a real `foot` window gets its PNG theme icon on its task button;
#  * right-clicking the task button opens the XP task menu: Minimize, then
#    Restore, then Close act on the real window (foreign-toplevel requests);
#  * the labwc desktop root menu has Arrange Icons By > Name, Refresh,
#    New > Folder / Text Document, Properties, and New > Folder / Text
#    Document create real entries in a temporary XDG_DESKTOP_DIR.
# Only processes started here are stopped; no host config is touched.
# Usage: smoke_luna_taskbar_menu.sh [OUTDIR]   (labwc from PATH)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=$(command -v labwc) || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype foot; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-taskmenu-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/home/Desktop"
printf 'XDG_DESKTOP_DIR="%s/home/Desktop"\n' "$runtime" > "$runtime/config/user-dirs.dirs"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DESKTOP_DIR="$runtime/home/Desktop"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_WINDOWS=1 RICEBOWL_DE_TRACE_ICONS=1
export PATH="$root/components/riceplate-wayland/target/release:$PATH"
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
python3 - "$root" "$runtime" <<'PY'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
menu = ET.parse(config / "menu.xml").getroot().find(".//menu[@id='root-menu']")
top = [(node.tag, node.get("label")) for node in menu][:6]
assert top == [("menu", "Arrange Icons By"), ("item", "Refresh"), ("separator", None),
               ("menu", "New"), ("separator", None), ("item", "Properties")], top
new = [node.get("label") for node in menu.find("menu[@label='New']")]
assert new == ["Folder", "Text Document"], new
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; root=$7
    compositor=; plate=; window=
    cleanup() {
        for pid in "$window" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$window" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    fail() {
        echo "LX5/LX6: $1" >&2
        sed -n "1,60p" "$runtime/native.log" >&2 || :
        cp "$runtime/native.log" "$out/xp-luna-taskmenu-failure.log" 2>/dev/null || :
        grim "$out/xp-luna-taskmenu-failure.png" 2>/dev/null || :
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
    version=$("$labwc_bin" --version | sed -n 1p)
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

    # ---- LX5: a desktop has no battery, so the item is not shown at all.
    if ! ls /sys/class/power_supply/*/type 2>/dev/null | xargs -r grep -l Battery >/dev/null 2>&1; then
        wait_log "no system battery; battery item hidden" 1 "battery item was not hidden on a desktop"
    fi

    # ---- LX5: icon on the task button of a real foot window.
    foot --app-id foot -o colors.background=203040 sh -c "sleep 120" >"$runtime/foot.log" 2>&1 &
    window=$!
    wait_log "task icon app_id=foot" 1 "no icon lookup for the foot task"
    sleep 0.5
    grim "$out/xp-luna-taskbar-icon-$(printf %s "$version" | sed "s/[^0-9.]//g").png"
    grim -g "212,745 16x16" "$runtime/icon.png"
    grep -q "task icon app_id=foot source=Some(.*foot.png" "$runtime/native.log" \
        || fail "foot did not resolve to a theme PNG"
    # Task button (logical x 204..360, y 738..768); its center.
    bx=282; by=753
    task_menu() { # row-index-from-0 expected-log-action
        "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.2
        "$clicker" --right-click "$bx" "$by" 1024 768 >/dev/null
        sleep 0.8
        grim "$out/xp-luna-taskmenu-$2.png"
        # Menu: 4 rows of 24 px + 3 px padding, bottom-anchored above the 30 px panel.
        rowy=$((768 - 30 - 102 + 3 + $1 * 24 + 12))
        "$clicker" --move-only $((bx + 40)) "$rowy" 1024 768 >/dev/null; sleep 0.3
        "$clicker" $((bx + 40)) "$rowy" 1024 768 >/dev/null
        wait_log "task menu action=$2" 1 "task menu $2 was not invoked"
    }
    # Keep a before-image of the window area to see it hide and return.
    grim -g "100,100 600x400" "$runtime/win-visible.png"
    task_menu 1 Minimize
    sleep 1
    grim -g "100,100 600x400" "$runtime/win-minimized.png"
    task_menu 0 Restore
    sleep 1
    grim -g "100,100 600x400" "$runtime/win-restored.png"
    # Maximize really maximizes (compositor-confirmed state), then Restore
    # (row 0, enabled only while maximized) returns it.
    task_menu 2 Maximize
    wait_log "minimized=false maximized=true" 1 "window did not become maximized"
    task_menu 0 Restore
    wait_log "minimized=false maximized=false" 2 "maximized window was not restored"
    # XP click-to-toggle on the task button: an active window minimizes, the
    # next click restores it.
    "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.2
    "$clicker" "$bx" "$by" 1024 768 >/dev/null
    wait_log "taskbar action=minimize" 1 "left click did not minimize the active window"
    sleep 0.8
    "$clicker" "$bx" "$by" 1024 768 >/dev/null
    wait_log "taskbar action=restore" 1 "left click did not restore the window"
    sleep 0.8
    # Hover tooltips: Start button and clock (full date), after the delay.
    "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.2
    "$clicker" --move-only 30 753 1024 768 >/dev/null; sleep 1.2
    # P1-1: tooltips follow the shell language (ui_language precedence).
    case "${LC_ALL:-${LANGUAGE:-${LC_MESSAGES:-${LANG:-}}}}" in
        de|de[_.@:-]*) german=1 ;;
        *) german=0 ;;
    esac
    if [ "$german" = 1 ]; then
        wait_log "tooltip shown text=\"Klicken Sie hier, um zu beginnen\"" 1 "Start tooltip did not appear"
    else
        wait_log "tooltip shown text=\"Click here to begin\"" 1 "Start tooltip did not appear"
    fi
    grim "$out/xp-luna-tooltip-start.png"
    "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.2
    "$clicker" --move-only 985 753 1024 768 >/dev/null; sleep 1.2
    if [ "$german" = 1 ]; then
        # Fixed German table, e.g. "Mittwoch, 2. Dezember 2026".
        wait_log "tooltip shown text=\"[A-Z][a-z]*, $(date +%-d)\. [A-Z][a-zä]* $(date +%Y)\"" 1 \
            "clock tooltip with full German date did not appear"
    else
        wait_log "tooltip shown text=\"$(date "+%A, %B %-d, %Y")\"" 1 "clock tooltip with full date did not appear"
    fi
    grim "$out/xp-luna-tooltip-clock.png"
    "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.2
    task_menu 3 Close
    count=0
    while kill -0 "$window" 2>/dev/null && [ "$count" -lt 50 ]; do
        count=$((count + 1)); sleep 0.1
    done
    ! kill -0 "$window" 2>/dev/null || fail "Close did not end the foot window"
    wait "$window" 2>/dev/null || :; window=
    # Middle-click on the task button closes a real window.
    foot --app-id foot -o colors.background=203040 sh -c "sleep 120" >"$runtime/foot2.log" 2>&1 &
    window=$!
    sleep 1.5  # let the new toplevel map and appear as a task button
    sleep 0.5
    "$clicker" --move-only 600 400 1024 768 >/dev/null; sleep 0.2
    "$clicker" --middle-click "$bx" "$by" 1024 768 >/dev/null
    wait_log "task button action=Close" 1 "middle click did not request close"
    count=0
    while kill -0 "$window" 2>/dev/null && [ "$count" -lt 50 ]; do
        count=$((count + 1)); sleep 0.1
    done
    ! kill -0 "$window" 2>/dev/null || fail "middle click did not end the foot window"
    wait "$window" 2>/dev/null || :; window=
    echo "LX5: foot icon, task menu Minimize/Restore/Maximize/Close, click toggle, tooltips, middle-click PASS ($version)"

    # ---- LX6: the Luna desktop menu on the empty desktop (native RicePlate menu:
    # the desktop surface receives the click, so it replaces labwc root menu).
    "$clicker" --move-only 700 300 1024 768 >/dev/null; sleep 0.3
    grim "$runtime/desktop-plain.png"
    "$clicker" --right-click 700 300 1024 768 >/dev/null
    sleep 0.8
    grim "$out/xp-luna-desktop-menu-$(printf %s "$version" | sed "s/[^0-9.]//g").png"
    cp "$out/xp-luna-desktop-menu-$(printf %s "$version" | sed "s/[^0-9.]//g").png" "$runtime/desktop-menu.png"
    # XP desktop menu (P2-4): Arrange Icons By, Refresh, New >, Properties. Hovering New opens
    # its cascade beside the menu (left of it near the right screen edge): Folder, Text Document.
    "$clicker" --move-only 760 370 1024 768 >/dev/null; sleep 1.0
    grim "$out/xp-luna-desktop-new-$(printf %s "$version" | sed "s/[^0-9.]//g").png"
    "$clicker" --move-only 640 370 1024 768 >/dev/null; sleep 0.3
    "$clicker" 600 370 1024 768 >/dev/null
    count=0
    while [ ! -d "$XDG_DESKTOP_DIR/New Folder" ] && [ "$count" -lt 40 ]; do
        count=$((count + 1)); sleep 0.1
    done
    [ -d "$XDG_DESKTOP_DIR/New Folder" ] || { ls -la "$XDG_DESKTOP_DIR" >&2; fail "New > Folder created nothing"; }
    echo "LX6: desktop menu New Folder created a real folder ($version)"
    # The same menu, New > Text Document.
    sleep 0.6
    "$clicker" --move-only 700 300 1024 768 >/dev/null; sleep 0.3
    "$clicker" --right-click 700 300 1024 768 >/dev/null
    sleep 0.8
    "$clicker" --move-only 760 370 1024 768 >/dev/null; sleep 1.0
    "$clicker" --move-only 640 370 1024 768 >/dev/null; sleep 0.3
    "$clicker" --move-only 620 392 1024 768 >/dev/null; sleep 0.3
    "$clicker" 620 392 1024 768 >/dev/null
    count=0
    while [ ! -f "$XDG_DESKTOP_DIR/New Text Document.txt" ] && [ "$count" -lt 40 ]; do
        count=$((count + 1)); sleep 0.1
    done
    [ -f "$XDG_DESKTOP_DIR/New Text Document.txt" ] || { ls -la "$XDG_DESKTOP_DIR" >&2; fail "New > Text Document created nothing"; }
    echo "LX6: desktop menu New Text Document created a real file ($version)"
    kill -0 "$plate" || fail "RicePlate died"
    python3 "$root/scripts/luna_taskbar_menu_check.py" "$runtime" || fail "pixel checks failed"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root"
