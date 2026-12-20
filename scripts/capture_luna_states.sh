#!/bin/sh
# Evidence capture (not a CI gate): real hover, pressed, keyboard-focus and
# disabled states of the native XP Luna shell, from headless labwc.
#
# For one output scale it starts labwc (headless, pixman) with the real Luna
# labwc config, the native RicePlate, two real foot windows (one active, one
# inactive task button) and the fake-logind fixture used by the power dialog
# smoke, then drives the REAL virtual pointer and keyboard (wlr virtual pointer
# via the wayland_pointer_click example, wtype) and captures with grim:
#   taskbar: idle, hover and pressed Start / Quick Launch / task buttons /
#   tray icons, keyboard focus on Tab through the panel;
#   dialogs: Turn Off idle (with the dim scrim), hover / pressed / keyboard
#   focus on every button, the close box, disabled buttons (nested preview),
#   Log Off, Run.
# "Pressed" is captured while a real drag-to-self holds the button down; the
# release afterwards runs the button's normal action, which is undone.
# Nothing here touches the host: private XDG dirs, logind is a recording
# fixture, swaylock / pw-play / labwc are PATH mocks. Only processes started
# here are stopped.
# Usage: capture_luna_states.sh OUTDIR [SCALE] [WIDTHxHEIGHT]   (default 1, 1366x768)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=${LABWC_BIN:-$(command -v labwc)} || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype foot dbus-daemon dbus-run-session cc; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:?usage: capture_luna_states.sh OUTDIR [SCALE] [WxH]}
scale=${2:-1}
mode=${3:-1366x768}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-states-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/mock-bin" "$runtime/ricebowl-labwc-states"
# A managed private session dir: the nested-preview IPC socket lives here.
( umask 077 && : > "$runtime/ricebowl-labwc-states/.ricebowl-managed" )
export RICEBOWL_DE_SESSION_CONFIG="$runtime/ricebowl-labwc-states"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_TRACE_TRAY=1 RICEBOWL_DE_TRACE_WINDOWS=1 RICEBOWL_DE_TRACE_MENU=1
export RICEBOWL_DE_TRACE_FOCUS=1 RICEBOWL_DE_TRACE_ICONS=1 RICEBOWL_DE_TRACE_DESKTOP=1 RICEBOWL_DE_TRACE_SCALE=1 PYTHONPATH="$root"
cc -shared -fPIC -o "$runtime/fixed_clock.so" "$root/scripts/fixed_clock_shim.c" -ldl
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
cat > "$runtime/mock-bin/ricebowl" <<'SH'
#!/bin/sh
exec /usr/bin/python3 -m macrice "$@"
SH
for tool in swaylock labwc pw-play; do
    cat > "$runtime/mock-bin/$tool" <<SH
#!/bin/sh
printf "%s %s\\n" "$tool" "\$*" >> "\$XDG_RUNTIME_DIR/calls"
SH
done
chmod 0700 "$runtime/mock-bin/"*
touch "$runtime/calls"
/usr/bin/python3 - "$root" "$runtime" <<'PY'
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
export PATH="$runtime/mock-bin:$root/components/riceplate-wayland/target/release:$PATH"

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; root=$7; scale=$8; mode=$9
    compositor=; plate=; keeper=; bus=; fixture=; win1=; win2=; holder=
    cleanup() {
        for pid in "$holder" "$win1" "$win2" "$keeper" "$plate" "$fixture" "$bus" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$holder" "$win1" "$win2" "$keeper" "$plate" "$fixture" "$bus" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    fail() {
        echo "luna-states: $1" >&2
        sed -n "1,60p" "$runtime/native.log" >&2 || :
        cp "$runtime/native.log" "$out/failure.log" 2>/dev/null || :
        grim "$out/failure.png" 2>/dev/null || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    wait_log() { # pattern minimum-count message
        n=0
        while [ "$(count_log "$1")" -lt "$2" ] && [ "$n" -lt 80 ]; do n=$((n + 1)); sleep 0.1; done
        [ "$(count_log "$1")" -ge "$2" ] || fail "$3"
    }
    dbus-daemon --session --nofork --address="unix:path=$runtime/system-bus" >"$runtime/bus.log" 2>&1 &
    bus=$!
    n=0; while [ ! -S "$runtime/system-bus" ] && [ "$n" -lt 40 ]; do n=$((n + 1)); sleep 0.1; done
    DBUS_SYSTEM_BUS_ADDRESS="unix:path=$runtime/system-bus" /usr/bin/python3 \
        "$root/scripts/fake_login1_fixture.py" --address "unix:path=$runtime/system-bus" \
        --log "$runtime/calls" --ready "$runtime/fixture-ready" \
        --can suspend=yes,poweroff=yes,reboot=challenge,hibernate=na --deny Reboot \
        >"$runtime/fixture.log" 2>&1 &
    fixture=$!
    n=0; while [ ! -e "$runtime/fixture-ready" ] && [ "$n" -lt 50 ]; do n=$((n + 1)); sleep 0.1; done
    test -e "$runtime/fixture-ready" || { cat "$runtime/fixture.log" >&2; exit 1; }
    export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$runtime/system-bus"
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
    wlr-randr --output "$output" --custom-mode "${mode}@60Hz" --scale "$scale"
    sleep 0.6
    pw=${mode%x*}; ph=${mode#*x}
    lw=$(printf "%s %s\n" "$pw" "$scale" | awk "{printf \"%d\", \$1/\$2}")
    lh=$(printf "%s %s\n" "$ph" "$scale" | awk "{printf \"%d\", \$1/\$2}")
    # One inert keyboard stays attached to the seat for the whole run.
    wtype -k F13 -s 1800000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    sleep 0.3

    start_plate() { # nested-flag
        : > "$runtime/native.log"
        env RICEBOWL_DE_NESTED=$1 LABWC_PID=$compositor LD_PRELOAD="$runtime/fixed_clock.so" TZ=UTC \
            RICEBOWL_TEST_FIXED_EPOCH=1796466600 "$native" --recipe "$runtime/luna.json" \
            >>"$runtime/native.log" 2>&1 &
        plate=$!
        n=0
        socket="$runtime/riceplate-luna-desktop.sock"
        [ "$1" = 0 ] || socket="$runtime/ricebowl-labwc-states/riceplate-luna-desktop.sock"
        until [ -S "$socket" ]; do
            kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
            n=$((n + 1)); [ "$n" -lt 60 ] || fail "Luna IPC never started"
            sleep 0.2
        done
        sleep 1.5
        wtype -k F13; sleep 0.3
    }
    stop_plate() {
        kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=
        rm -f "$runtime/riceplate-luna-desktop.sock" "$runtime/ricebowl-labwc-states/riceplate-luna-desktop.sock"
    }
    cmd() { RICEBOWL_DE_NESTED=${NESTED:-0} "$native" --desktop-command "$1" >/dev/null 2>&1 || fail "desktop command $1 failed"; }
    move() { "$clicker" --move-only "$1" "$2" "$lw" "$lh" >/dev/null; sleep "${3:-0.5}"; }
    click() { "$clicker" "$1" "$2" "$lw" "$lh" >/dev/null; }
    away() { "$clicker" --move-only $((lw / 2)) $((lh / 3)) "$lw" "$lh" >/dev/null; sleep 0.4; }
    # Hold the left button down on (x, y) for ~2.4 s in the background; the
    # caller captures during the hold and waits for it.
    hold_start() {
        WAYLAND_CLICK_DRAG_HOLD_MS=2400 "$clicker" --drag-to "$1" "$2" "$1" "$2" "$lw" "$lh" >/dev/null 2>&1 &
        holder=$!
        sleep 1.0
    }
    hold_end() { wait "$holder" 2>/dev/null || :; holder=; sleep 0.6; }
    # Capture a region given in logical coordinates; grim writes physical pixels.
    shot() { # name x y w h
        grim -g "$2,$3 $4x$5" "$out/$1.png" || fail "grim failed for $1"
    }
    bar() { shot "$1" 0 $((lh - 32)) "$lw" 32; }
    # The centred dialog: 448x232 above a 30 px bottom panel.
    dx=$(( (lw - 448) / 2 )); dy=$(( (lh - 30 - 232) / 2 ))
    dlg() { shot "$1" $((dx - 56)) $((dy - 40)) 560 312; }
    dclick() { click $((dx + $1)) $((dy + $2)); }
    dmove() { move $((dx + $1)) $((dy + $2)) "${3:-0.5}"; }
    tag="s$scale"

    start_plate 0
    foot --app-id foot -T "Inactive window" -o colors.background=203040 sleep 600 >"$runtime/foot1.log" 2>&1 &
    win1=$!
    wait_log "task icon app_id=foot" 1 "first foot window never became a task"
    foot --app-id footb -T "Notes" -o colors.background=402030 sleep 600 >"$runtime/foot2.log" 2>&1 &
    win2=$!
    wait_log "group_count=2" 1 "second foot window never became a task"
    sleep 1.5
    ty=$((lh - 15))
    echo "labwc $version, ${mode} at scale $scale, logical ${lw}x${lh}" > "$out/method-$tag.txt"

    # ---------------- Taskbar ----------------
    away; bar "taskbar-idle-$tag"
    move 30 $ty; bar "start-hover-$tag"
    hold_start 30 $ty; bar "start-pressed-$tag"; hold_end
    wait_log "menu trace show Some" 1 "Start did not open"
    sleep 0.6; bar "start-open-$tag"
    click 30 $ty; sleep 0.8; away
    # Quick Launch: three 32 px buttons after Start (94) and a 4 px gap.
    for pair in "applications 114" "terminal 146" "show-desktop 178"; do
        set -- $pair
        move "$2" $ty 0.6; bar "quick-$1-hover-$tag"
    done
    away
    hold_start 178 $ty; bar "quick-show-desktop-pressed-$tag"; hold_end
    sleep 0.6; click 178 $ty; sleep 0.8; away   # undo: show the windows again
    # Task buttons: Notes (second, active) and Inactive window (first).
    move 276 $ty; bar "task-inactive-hover-$tag"
    move 432 $ty; bar "task-active-hover-$tag"
    hold_start 276 $ty; bar "task-inactive-pressed-$tag"; hold_end
    sleep 0.6; away; bar "task-after-activate-$tag"
    # Tray icons, right-anchored. The shell lists the same slots as the
    # tray-popup smokes: network, volume (battery only on a laptop), clock.
    tray_off=211
    for supply in /sys/class/power_supply/*; do
        if [ "$(cat "$supply/type" 2>/dev/null || :)" = Battery ] \
            && [ "$(cat "$supply/scope" 2>/dev/null || :)" != Device ]; then tray_off=283; fi
    done
    vx=$((lw - tray_off)); nx=$((vx - 29)); bx=$((vx - 60))
    for pair in "notifications $bx" "network $nx" "volume $vx"; do
        set -- $pair
        move "$2" $ty 0.6; bar "tray-$1-hover-$tag"
    done
    away
    hold_start $vx $ty; bar "tray-volume-pressed-$tag"; hold_end
    wait_log "Luna status card Some(Volume)" 1 "tray volume card did not open"
    sleep 0.8; shot "tray-volume-card-$tag" $((lw - 280)) $((lh - 200)) 280 200
    click $((lw / 2)) $((lh / 2)); sleep 0.6; away
    # Keyboard focus: a neutral click on the empty taskbar gives the panel a
    # 5 s keyboard lease; Tab walks Start, Quick Launch, tasks, tray.
    lease() {
        away
        before=$(count_log "compositor confirmed panel keyboard focus")
        click 540 $ty
        wait_log "compositor confirmed panel keyboard focus" $((before + 1)) "neutral panel click did not give keyboard focus"
    }
    tabbar() { # name
        wtype -k Tab; sleep 0.45; bar "$1"
    }
    lease
    tabbar "focus-1-$tag"; tabbar "focus-2-$tag"; tabbar "focus-3-$tag"; tabbar "focus-4-$tag"
    wtype -k Escape; sleep 0.4
    lease
    for i in 1 2 3 4; do wtype -k Tab; sleep 0.2; done
    tabbar "focus-5-$tag"; tabbar "focus-6-$tag"; tabbar "focus-7-$tag"
    wtype -k Escape; sleep 0.4
    lease
    for i in 1 2 3 4 5 6 7; do wtype -k Tab; sleep 0.2; done
    tabbar "focus-8-$tag"; tabbar "focus-9-$tag"; tabbar "focus-10-$tag"
    wtype -k Escape; sleep 0.4; away

    # ---------------- Dialogs ----------------
    dialogs() { count_log "Luna dialog opened"; }
    open_dialog() { # command
        before=$(dialogs)
        cmd "$1"
        wait_log "Luna dialog opened" $((before + 1)) "dialog $1 did not open"
        sleep 1.2   # the dim scrim fade is about 360 ms
        wtype -k F13; sleep 0.3
    }
    close_dialog() { wtype -k Escape; sleep 0.6; }
    away
    shot "desktop-before-dialog-$tag" 0 0 "$lw" "$lh"
    open_dialog turn-off
    wait_log "Luna power query" 1 "Turn Off never queried power"
    sleep 0.6
    shot "dialog-turnoff-fullscreen-$tag" 0 0 "$lw" "$lh"
    dlg "dialog-turnoff-idle-$tag"
    dmove 112 94; dlg "dialog-turnoff-hover-standby-$tag"
    dmove 224 94; dlg "dialog-turnoff-hover-turnoff-$tag"
    dmove 336 94; dlg "dialog-turnoff-hover-restart-$tag"
    dmove 385 203; dlg "dialog-turnoff-hover-cancel-$tag"
    dmove 426 20; dlg "dialog-turnoff-hover-close-$tag"
    # Pressed: hold the pointer on Restart (the release runs the denied
    # Reboot request on the fixture, which only records it), Cancel and the
    # close box (the release of the last two closes the dialog).
    dmove 12 12 0.3
    hold_start $((dx + 336)) $((dy + 94)); dlg "dialog-turnoff-pressed-restart-$tag"; hold_end
    dlg "dialog-turnoff-after-denied-$tag"
    hold_start $((dx + 426)) $((dy + 20)); dlg "dialog-turnoff-pressed-close-$tag"; hold_end
    open_dialog turn-off; sleep 0.6
    hold_start $((dx + 385)) $((dy + 203)); dlg "dialog-turnoff-pressed-cancel-$tag"; hold_end
    open_dialog turn-off; sleep 0.6
    away
    # Keyboard focus ring on each button: Cancel is the default.
    dlg "dialog-turnoff-focus-cancel-$tag"
    wtype -k Left; sleep 0.4; dlg "dialog-turnoff-focus-restart-$tag"
    wtype -k Left; sleep 0.4; dlg "dialog-turnoff-focus-turnoff-$tag"
    wtype -k Left; sleep 0.4; dlg "dialog-turnoff-focus-standby-$tag"
    # Hover on the focused tile and on another at the same time.
    dmove 336 94; dlg "dialog-turnoff-focus-standby-hover-restart-$tag"
    close_dialog
    stop_plate
    # Nested preview: every power button disabled with a reason.
    start_plate 1
    NESTED=1
    open_dialog turn-off
    wait_log "Luna power query" 1 "nested Turn Off never queried power"
    sleep 0.6
    dlg "dialog-turnoff-disabled-$tag"
    dmove 224 94; dlg "dialog-turnoff-disabled-hover-$tag"
    wtype -k Left; sleep 0.4; dlg "dialog-turnoff-disabled-focus-$tag"
    close_dialog
    NESTED=0
    stop_plate
    # Real session again: Log Off (through the real Start footer), Run.
    start_plate 0
    before=$(dialogs)
    cmd search; sleep 1.5
    move 200 $((lh - 168)) 0.3
    move 157 $((lh - 48)) 0.5
    click 157 $((lh - 48))
    wait_log "Luna dialog opened" $((before + 1)) "Log Off dialog did not open from the Start footer"
    sleep 1.2; wtype -k F13; sleep 0.3
    dlg "dialog-logoff-idle-$tag"
    dmove 224 94; dlg "dialog-logoff-hover-$tag"
    wtype -k Left; sleep 0.4; dlg "dialog-logoff-focus-$tag"
    close_dialog
    open_dialog run
    dlg "dialog-run-idle-$tag"
    dmove 299 203; dlg "dialog-run-hover-ok-$tag"
    dmove 385 203; dlg "dialog-run-hover-cancel-$tag"
    dmove 213 203; dlg "dialog-run-hover-browse-$tag"
    dmove 426 20; dlg "dialog-run-hover-close-$tag"
    dmove 12 12 0.3
    hold_start $((dx + 385)) $((dy + 203)); dlg "dialog-run-pressed-cancel-$tag"; hold_end
    open_dialog run
    wtype "ls"; sleep 0.4; dlg "dialog-run-typed-$tag"
    close_dialog
    echo "luna-states scale $scale done ($version)" >> "$out/method-$tag.txt"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root" "$scale" "$mode"
