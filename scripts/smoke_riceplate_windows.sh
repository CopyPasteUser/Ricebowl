#!/bin/sh
# A real Wayland client must populate, paint and leave the native taskbar.
# Runs only in a disposable headless labwc compositor, never in the login session.
set -eu

mode=${1:-native}
case "$mode" in
    native|--chrome|--xwayland|--luna) ;;
    *) echo "Usage: $0 [--chrome|--xwayland|--luna]" >&2; exit 2 ;;
esac

source_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$source_root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$source_root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native"
test -x "$clicker"
for executable in labwc grim foot wlr-randr dbus-run-session; do
    command -v "$executable" >/dev/null || { echo "Missing test dependency: $executable" >&2; exit 1; }
done
if [ "$mode" = "--xwayland" ]; then
    for executable in Xwayland xterm wtype; do
        command -v "$executable" >/dev/null || { echo "Missing XWayland test dependency: $executable" >&2; exit 1; }
    done
fi
runtime=$(mktemp -d)
chmod 0700 "$runtime"
if [ "$mode" = "--luna" ]; then
    # RicePlate requires an owner-private file for absolute recipe loading.
    cp "$source_root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
    chmod 0600 "$runtime/luna.json"
fi
trap 'rm -r -- "$runtime"' EXIT
export XDG_RUNTIME_DIR="$runtime"
export WLR_BACKENDS=headless
export WLR_HEADLESS_OUTPUTS=1
export WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=1

dbus-run-session -- sh -eu -c '
    source_root=$1
    runtime=$2
    native=$3
    clicker=$4
    mode=$5
    if [ "$mode" = "--xwayland" ]; then
        labwc --config-dir "$source_root/ricebowl/de/resources/labwc" \
            --startup "sh \"$source_root/scripts/wayland_xwayland_smoke_client.sh\" \"$runtime\"" \
            >"$runtime/labwc.log" 2>&1 &
        app_id=RiceBowlXwaylandSmoke
    else
        labwc --config-dir "$source_root/ricebowl/de/resources/labwc" \
            --startup true >"$runtime/labwc.log" 2>&1 &
        app_id=ricebowl-wayland-smoke
    fi
    compositor=$!
    plate=
    window=
    sibling=
    peer=
    cleanup() {
        if [ -n "$peer" ]; then
            kill "$peer" 2>/dev/null || :
            wait "$peer" 2>/dev/null || :
        fi
        if [ -n "$sibling" ]; then
            kill "$sibling" 2>/dev/null || :
            wait "$sibling" 2>/dev/null || :
        fi
        if [ -n "$window" ]; then
            kill "$window" 2>/dev/null || :
            wait "$window" 2>/dev/null || :
        fi
        if [ -n "$plate" ]; then
            kill "$plate" 2>/dev/null || :
            wait "$plate" 2>/dev/null || :
        fi
        kill "$compositor" 2>/dev/null || :
        wait "$compositor" 2>/dev/null || :
    }
    trap cleanup EXIT

    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        if ! kill -0 "$compositor" 2>/dev/null; then
            echo "Window test compositor exited early" >&2
            sed -n "1,50p" "$runtime/labwc.log" >&2
            exit 1
        fi
        sleep 0.25
        count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No Wayland socket" >&2; exit 1; }

    output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
    test -n "$output" || { echo "Headless output missing" >&2; exit 1; }
    WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" \
        --custom-mode 1024x768@60Hz --scale 1

    if [ "$mode" = "--luna" ]; then
        recipe="$runtime/luna.json"
    elif [ "$mode" = "--chrome" ]; then
        recipe=chrome
    else
        recipe=classic
    fi
    WAYLAND_DISPLAY=wayland-0 RICEBOWL_DE_TRACE_WINDOWS=1 \
        "$native" --recipe "$recipe" >"$runtime/panel.log" 2>&1 &
    plate=$!
    sleep 1
    kill -0 "$plate" || { sed -n "1,50p" "$runtime/panel.log" >&2; exit 1; }
    # Compare frames at the same neutral pointer position: compositor focus,
    # pointer and hover artifacts must not masquerade as lingering task pixels.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 5 5 1024 768
    sleep 0.25
    WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/before.png"

    if [ "$mode" = "--xwayland" ]; then
        : >"$runtime/launch-client"
        count=0
        while [ ! -s "$runtime/client.pid" ] && [ "$count" -lt 40 ]; do
            sleep 0.25
            count=$((count + 1))
        done
        test -s "$runtime/client.pid" || { echo "XWayland client failed to launch" >&2; sed -n "1,80p" "$runtime/labwc.log" >&2; exit 1; }
        window=$(sed -n "1p" "$runtime/client.pid")
    else
        WAYLAND_DISPLAY=wayland-0 foot --app-id="$app_id" \
            --title=RiceBowl-Window-Smoke /bin/sh -c "sleep 30" \
            >"$runtime/window.log" 2>&1 &
        window=$!
    fi
    count=0
    while [ "$count" -lt 40 ]; do
        if grep -Fq "event=ready app_id=\"$app_id\"" "$runtime/panel.log"; then
            break
        fi
        if ! kill -0 "$window" 2>/dev/null; then
            echo "Real Wayland application exited without a task" >&2
            if [ -f "$runtime/window.log" ]; then sed -n "1,60p" "$runtime/window.log" >&2; fi
            sed -n "1,60p" "$runtime/labwc.log" >&2
            sed -n "1,60p" "$runtime/panel.log" >&2
            exit 1
        fi
        sleep 0.25
        count=$((count + 1))
    done
    if [ "$count" -ge 40 ]; then
        echo "RicePlate did not receive the real foreign-toplevel task" >&2
        sed -n "1,60p" "$runtime/panel.log" >&2
        exit 1
    fi
    sleep 0.5
    WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/opened.png"

    # Use compositor input, not direct protocol calls to the window under test.
    # This exercises the RicePlate pointer hit test and click handler.
    last_task_state() {
        grep -F "event=ready app_id=\"$app_id\"" "$runtime/panel.log" \
            | tail -n 1 || :
    }
    wait_window_state() {
        expected=$1
        attempts=0
        while [ "$attempts" -lt 40 ]; do
            case "$(last_task_state)" in
                *"$expected"*) return 0 ;;
            esac
            sleep 0.25
            attempts=$((attempts + 1))
        done
        echo "No real Wayland taskbar state: $expected" >&2
        tail -n 35 "$runtime/panel.log" >&2
        return 1
    }
    wait_window_state "active=true minimized=false"
    task_click_x=132
    if [ "$mode" = "--chrome" ]; then
        # The Chrome task region is centered, unlike Classic/Luna.
        task_click_x=512
    fi
    if [ "$mode" = "--luna" ]; then
        # Real XP Luna recipe geometry at 1024px: Start 0..94;
        # Apps 102..134, Terminal 136..168, Show Desktop 170..202.
        # These coordinates are additionally asserted by Rust hit tests.
        # The actual virtual pointer hits the wl_surface, not a test hook.
        WAYLAND_DISPLAY=wayland-0 "$clicker" 186 750 1024 768
        wait_window_state "minimized=true"
        kill -0 "$window"
        WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/luna-hidden.png"
        WAYLAND_DISPLAY=wayland-0 "$clicker" 186 750 1024 768
        wait_window_state "minimized=false"
        WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/luna-restored.png"
        if cmp -s "$runtime/opened.png" "$runtime/luna-hidden.png"; then
            echo "Show Desktop did not change real compositor pixels" >&2
            exit 1
        fi
        out="$source_root/dist/riceplate-native-preview"
        if [ -d "$out" ]; then
            cp "$runtime/opened.png" "$out/luna-taskbar-window-open.png"
            cp "$runtime/luna-hidden.png" "$out/luna-taskbar-show-desktop.png"
            cp "$runtime/luna-restored.png" "$out/luna-taskbar-window-restored.png"
            sha256sum "$out/luna-taskbar-window-open.png" \
                      "$out/luna-taskbar-show-desktop.png" \
                      "$out/luna-taskbar-window-restored.png" \
                > "$out/luna-taskbar-interaction-SHA256SUMS"
        fi
        task_click_x=240
        echo "XP Luna Show Desktop: real Wayland client minimized/restored twice"
    fi
    # Verify the normal task button still works after a Show Desktop cycle.
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$task_click_x" 750 1024 768
    wait_window_state "minimized=true"
    kill -0 "$window"
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$task_click_x" 750 1024 768
    wait_window_state "active=true minimized=false"
    echo "Real taskbar pointer click minimized and restored the Wayland client"

    if [ "$mode" = "--xwayland" ]; then
        # The same compositor seat must deliver actual key events across
        # Wayland -> XWayland after native taskbar restore. Connect the virtual
        # keyboard before moving focus; starting it after a click can race
        # wl_seat input registration and create false negative failures.
        (
            attempts=0
            while [ "$attempts" -lt 65 ]; do
                if grep -Fq "Pointer remains connected" \
                    "$runtime/xwayland-pointer-click.log" 2>/dev/null; then
                    sleep 0.15
                    printf "%s" ricebowl-xwayland-ok
                    exit 0
                fi
                attempts=$((attempts + 1))
                sleep 0.1
            done
            exit 1
        ) | WAYLAND_DISPLAY=wayland-0 wtype - -k Return \
            >"$runtime/xwayland-keyboard.log" 2>&1 &
        typer=$!
        sleep 0.3
        kill -0 "$typer" 2>/dev/null || {
            echo "XWayland virtual keyboard could not join compositor seat" >&2
            cat "$runtime/xwayland-keyboard.log" >&2
            exit 1
        }
        # The xterm is placed using an explicit X11 geometry hint; keep this
        # real pointer device connected while the terminal receives text.
        WAYLAND_DISPLAY=wayland-0 "$clicker" --hold-ms 9000 \
            340 240 1024 768 >"$runtime/xwayland-pointer-click.log" 2>&1 &
        xwayland_clicker=$!
        wait "$typer" || {
            echo "XWayland keyboard handoff failed" >&2
            cat "$runtime/xwayland-keyboard.log" >&2
            cat "$runtime/xwayland-pointer-click.log" >&2
            exit 1
        }
        attempts=0
        while [ "$attempts" -lt 45 ] && [ ! -s "$runtime/xwayland-typed.txt" ]; do
            attempts=$((attempts + 1))
            sleep 0.1
        done
        test "$(cat "$runtime/xwayland-typed.txt" 2>/dev/null || :)" = \
            "ricebowl-xwayland-ok" || {
            echo "Actual X11/xterm client did not consume compositor keyboard input" >&2
            cat "$runtime/xwayland-pointer-click.log" >&2
            cat "$runtime/xwayland-keyboard.log" >&2
            tail -n 35 "$runtime/labwc.log" >&2
            exit 1
        }
        kill -TERM "$xwayland_clicker" 2>/dev/null || :
        wait "$xwayland_clicker" 2>/dev/null || :
        echo "XWayland xterm consumed real compositor-delivered text after native taskbar restore"
    fi

    if [ "$mode" != "--xwayland" ]; then
        # Two real clients share one app_id/task group. Compositor focus moves
        # to the new child; a group click must activate the *other* member,
        # rather than minimize the active one.
        WAYLAND_DISPLAY=wayland-0 foot --app-id="$app_id" \
            --title=RiceBowl-Sibling-Smoke /bin/sh -c "sleep 30" \
            >"$runtime/sibling.log" 2>&1 &
        sibling=$!
        count=0
        while [ "$count" -lt 40 ]; do
            if grep -Fq "window group_count=1 visible_windows=2" "$runtime/panel.log"; then
                break
            fi
            kill -0 "$sibling" 2>/dev/null || {
                cat "$runtime/sibling.log" >&2; exit 1;
            }
            sleep 0.25
            count=$((count + 1))
        done
        if [ "$count" -ge 40 ]; then
            echo "Two compositor windows were not grouped as one task" >&2
            tail -n 50 "$runtime/panel.log" >&2
            exit 1
        fi
        WAYLAND_DISPLAY=wayland-0 "$clicker" "$task_click_x" 750 1024 768
        count=0
        while [ "$count" -lt 40 ] &&
            ! grep -Fq "taskbar action=activate app_id=\"$app_id\"" "$runtime/panel.log"; do
            sleep 0.25
            count=$((count + 1))
        done
        if [ "$count" -ge 40 ]; then
            echo "Grouped task click did not dispatch activation" >&2
            tail -n 50 "$runtime/panel.log" >&2
            exit 1
        fi
        # Simulate a child crash, not a graceful close.
        kill -KILL "$sibling"
        wait "$sibling" 2>/dev/null || :
        sibling=
        count=0
        while [ "$count" -lt 40 ]; do
            if grep -Fq "window group_count=1 visible_windows=1" "$runtime/panel.log" &&
               grep -Fq "event=closed app_id=\"$app_id\"" "$runtime/panel.log"; then
                break
            fi
            sleep 0.25
            count=$((count + 1))
        done
        if [ "$count" -ge 40 ]; then
            echo "Crashed sibling remained in native task registry" >&2
            tail -n 50 "$runtime/panel.log" >&2
            exit 1
        fi
        kill -0 "$window"
        kill -0 "$plate"
        echo "Real grouped Wayland window activation and child-crash recovery confirmed"
    fi

    # Distinct app_id: a second real application must never be folded into
    # the original group. In --xwayland this is a simultaneous X11 + Wayland
    # client on the same compositor; the other modes exercise two Wayland apps.
    peer_id=ricebowl-wayland-peer-smoke
    WAYLAND_DISPLAY=wayland-0 foot --app-id="$peer_id" \
        --title=RiceBowl-Independent-App /bin/sh -c "sleep 30" \
        >"$runtime/peer.log" 2>&1 &
    peer=$!
    count=0
    while [ "$count" -lt 40 ]; do
        if grep -Fq "event=ready app_id=\"$peer_id\"" "$runtime/panel.log" &&
           grep -Fq "window group_count=2 visible_windows=2" "$runtime/panel.log"; then
            break
        fi
        kill -0 "$peer" 2>/dev/null || {
            cat "$runtime/peer.log" >&2; exit 1;
        }
        sleep 0.25
        count=$((count + 1))
    done
    if [ "$count" -ge 40 ]; then
        echo "Two distinct native taskbar app identities not observed" >&2
        tail -n 50 "$runtime/panel.log" >&2
        exit 1
    fi
    kill "$peer"
    wait "$peer" 2>/dev/null || :
    peer=
    count=0
    while [ "$count" -lt 40 ] &&
        ! grep -Fq "event=closed app_id=\"$peer_id\"" "$runtime/panel.log"; do
        sleep 0.25
        count=$((count + 1))
    done
    if [ "$count" -ge 40 ]; then
        echo "Closed independent application remained in task registry" >&2
        tail -n 50 "$runtime/panel.log" >&2
        exit 1
    fi
    kill -0 "$window"
    kill -0 "$plate"
    echo "Concurrent distinct application lifecycle: compositor receipts confirmed"

    kill "$window"
    wait "$window" 2>/dev/null || :
    window=
    count=0
    while [ "$count" -lt 40 ] &&
        ! grep -Fq "event=closed app_id=\"$app_id\"" "$runtime/panel.log"; do
        sleep 0.25
        count=$((count + 1))
    done
    if [ "$count" -ge 40 ]; then
        echo "RicePlate did not remove the closed real Wayland task" >&2
        sed -n "1,60p" "$runtime/panel.log" >&2
        exit 1
    fi
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 5 5 1024 768
    sleep 0.5
    WAYLAND_DISPLAY=wayland-0 grim - >"$runtime/closed.png"
    /usr/bin/python3 "$source_root/scripts/check_wayland_window_outputs.py" \
        "$runtime/before.png" "$runtime/opened.png" "$runtime/closed.png"
    kill -0 "$plate"
    echo "Native RicePlate observed and painted a real $mode window lifecycle"
' sh "$source_root" "$runtime" "$native" "$clicker" "$mode"

# CI's default window lane must exercise both structurally different taskbar
# recipes against real labwc input/state. Keep each run in a fresh compositor
# with its own temporary runtime directory (also supports --chrome directly).
if [ "$mode" = native ]; then
    sh "$0" --chrome
fi
