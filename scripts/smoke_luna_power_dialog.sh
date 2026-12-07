#!/bin/sh
# LX3: real labwc + virtual keyboard gate for the native XP Luna Turn Off
# Computer / Log Off dialogs. logind is a *test fixture* on a private D-Bus
# bus (scripts/fake_login1_fixture.py) that only records the exact method
# called: nothing is ever suspended, powered off or rebooted. swaylock,
# labwc --exit and the chime player are recording PATH mocks. Only processes
# started here are stopped; no host config is touched.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=$(command -v labwc) || { echo 'labwc is required' >&2; exit 1; }
for tool in wtype grim dbus-daemon busctl dbus-run-session; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
runtime=$(mktemp -d -t ricebowl-luna-power-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/ricebowl-labwc-lx3" "$runtime/mock-bin"
# A managed private session dir: the nested-preview IPC socket lives here.
( umask 077 && : > "$runtime/ricebowl-labwc-lx3/.ricebowl-managed" )
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export RICEBOWL_DE_SESSION_CONFIG="$runtime/ricebowl-labwc-lx3"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export PYTHONPATH="$root" RICEBOWL_DE_TRACE_MENU=1
# The real CLI, from this checkout; recording mocks for side effects.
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
export PATH="$runtime/mock-bin:$root/components/riceplate-wayland/target/release:$PATH"
/usr/bin/python3 -m macrice de luna-sounds-on >/dev/null
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
artifact="$root/dist/riceplate-native-preview"
mkdir -p "$artifact"
touch "$runtime/calls"

dbus-run-session -- sh -eu -c '
    runtime=$1; native=$2; artifact=$3; root=$4; labwc_bin=$5; clicker=$6
    bus=; fixture=; compositor=; plate=; keeper=
    cleanup() {
        for pid in "$plate" "$keeper" "$compositor" "$fixture" "$bus"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$plate" "$keeper" "$compositor" "$fixture" "$bus"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
    }
    trap cleanup EXIT
    fail() { echo "$1" >&2; cp "$runtime/native.log" "$artifact/xp-luna-power-failure.log" || :; grim "$artifact/xp-luna-power-failure.png" || :; exit 1; }
    wait_for() { # file pattern message
        count=0
        while ! grep -q -- "$2" "$1" 2>/dev/null && [ "$count" -lt 60 ]; do
            count=$((count + 1)); sleep 0.1
        done
        grep -q -- "$2" "$1" || fail "$3"
    }
    dbus-daemon --session --nofork --address="unix:path=$runtime/system-bus" \
        >"$runtime/bus.log" 2>&1 &
    bus=$!
    count=0
    while [ ! -S "$runtime/system-bus" ] && [ "$count" -lt 40 ]; do
        count=$((count + 1)); sleep 0.1
    done
    export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$runtime/system-bus"
    /usr/bin/python3 "$root/scripts/fake_login1_fixture.py" --address "$DBUS_SYSTEM_BUS_ADDRESS" \
        --log "$runtime/calls" --ready "$runtime/fixture-ready" \
        --can suspend=yes,poweroff=yes,reboot=challenge,hibernate=na --deny Reboot \
        >"$runtime/fixture.log" 2>&1 &
    fixture=$!
    count=0
    while [ ! -e "$runtime/fixture-ready" ] && [ "$count" -lt 50 ]; do
        count=$((count + 1)); sleep 0.1
    done
    test -e "$runtime/fixture-ready" || { cat "$runtime/fixture.log" >&2; exit 1; }
    "$labwc_bin" --config-dir "$runtime/ricebowl-labwc-lx3" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,60p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    "$labwc_bin" --version | sed -n 1p > "$runtime/labwc-version"
    # A real desktop has a keyboard continuously attached to the wl_seat. With
    # only one-shot wtype keyboards the seat has no keyboard in between, a
    # RicePlate started in that gap is given no keymap, and its Exclusive
    # dialogs then never receive wl_keyboard.enter: every key is dropped.
    # Keep one inert F13 keyboard attached for the whole run, as the AT-SPI
    # and drag-and-drop smokes do.
    wtype -k F13 -s 1800000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    sleep 0.3
    kill -0 "$keeper" 2>/dev/null || { cat "$runtime/keeper.log" >&2; fail "keyboard keeper failed"; }

    start_plate() { # nested-flag
        RICEBOWL_DE_NESTED=$1 LABWC_PID=$compositor "$native" --recipe "$runtime/luna.json" \
            >>"$runtime/native.log" 2>&1 &
        plate=$!
        socket="$runtime/riceplate-luna-desktop.sock"
        [ "$1" = 0 ] || socket="$RICEBOWL_DE_SESSION_CONFIG/riceplate-luna-desktop.sock"
        count=0
        until [ -S "$socket" ]; do
            kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
            count=$((count + 1)); [ "$count" -lt 50 ] || fail "Luna IPC never started"
            sleep 0.2
        done
        sleep 1
        # The plate keyboard needs a keymap before its first Exclusive dialog.
        # F13 is ignored by every dialog; it only makes labwc publish the keymap.
        wtype -k F13; sleep 0.4
    }
    # Each scenario starts from a freshly started panel: reopening Start
    # right after a dialog closed is not what this gate measures.
    fresh() { stop_plate; "$clicker" --move-only 700 300 1024 768 >/dev/null; start_plate 0; }
    stop_plate() {
        kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=
        rm -f "$runtime/riceplate-luna-desktop.sock"
    }
    # Open Start (IPC), then click its real XP footer button ("Log Off" or
    # "Turn Off Computer"); the dialog itself is then driven by keyboard.
    dialogs() { grep -c "Luna dialog opened" "$runtime/native.log" || :; }
    open_from_find() { # nested-flag text
        x=300; [ "$2" = "log off" ] && x=157
        before=$(dialogs)
        attempt=0
        # Retry only the *opening* (Start may still be settling its first
        # configure); the dialog itself is never retried or auto-confirmed.
        while [ "$(dialogs)" -le "$before" ]; do
            attempt=$((attempt + 1)); [ "$attempt" -le 3 ] || fail "dialog never opened"
            RICEBOWL_DE_NESTED=$1 riceplate-native --desktop-command search >/dev/null
            sleep 1.5
            "$clicker" --move-only 200 600 1024 768 >/dev/null; sleep 0.2
            "$clicker" --move-only "$x" 720 1024 768 >/dev/null; sleep 0.4
            "$clicker" "$x" 720 1024 768 >/dev/null
            count=0
            while [ "$(dialogs)" -le "$before" ] && [ "$count" -lt 25 ]; do
                count=$((count + 1)); sleep 0.1
            done
        done
        # A fresh wtype virtual keyboard first key can race its keymap;
        # F13 is ignored by the dialog, so it only warms the keyboard up.
        sleep 0.6; wtype -k F13; sleep 0.4
    }

    # Phase 1: nested preview. All power buttons disabled with a reason,
    # D-Bus never contacted, Enter only cancels.
    start_plate 1
    open_from_find 1 "turn off"
    wait_for "$runtime/native.log" "Luna power query" "Turn Off dialog never queried power"
    grep -q "Unavailable in preview sessions" "$runtime/native.log" \
        || fail "nested preview did not disable the power buttons with a reason"
    grim "$artifact/xp-luna-turnoff-nested.png"
    wtype -k Left; sleep 0.2; wtype -k Tab; sleep 0.2
    wtype -k Return; sleep 0.5
    grep -q "outcome=Close" "$runtime/native.log" || fail "Enter on Cancel did not close"
    test ! -s "$runtime/calls" || fail "nested preview reached logind or a mock"
    stop_plate

    # Phase 2: full session on the fake logind.
    fresh
    open_from_find 0 "turn off"
    wait_for "$runtime/native.log" "Luna power query" "Turn Off dialog never queried power"
    grim "$artifact/xp-luna-turnoff.png"
    # Cancel -> Restart -> Turn Off, Enter.
    wtype -k Left; sleep 0.2; wtype -k Left; sleep 0.2
    grim "$artifact/xp-luna-turnoff-focus.png"
    wtype -k Return
    wait_for "$runtime/calls" "^PowerOff true" "Turn Off did not call PowerOff"
    wait_for "$runtime/native.log" "power action result Ok" "PowerOff result not shown"
    sleep 0.4
    # Restart is a logind challenge here, and the fixture denies it.
    fresh
    open_from_find 0 "turn off"
    wtype -k Left; sleep 0.2; wtype -k Return
    wait_for "$runtime/calls" "^Reboot true" "Restart did not call Reboot"
    wait_for "$runtime/native.log" "Permission denied" "Reboot denial was not surfaced"
    sleep 0.3
    grim "$artifact/xp-luna-turnoff-denied.png"
    wtype -k Escape; sleep 0.5
    # Tab wraps Cancel -> Stand By: lock first, then Suspend.
    fresh
    open_from_find 0 "turn off"
    wtype -k Tab; sleep 0.2; wtype -k Return
    wait_for "$runtime/calls" "^Suspend true" "Stand By did not call Suspend"
    sleep 0.4
    # Shift+Stand By would hibernate, but CanHibernate=na: refused, no call.
    fresh
    open_from_find 0 "turn off"
    wtype -k Tab; sleep 0.2; wtype -M shift -k Return -m shift
    tries=0
    until grep -q "key=Activate focus=0 outcome=Repaint" "$runtime/native.log" || [ "$tries" -ge 50 ]; do
        tries=$((tries + 1)); sleep 0.1
    done
    grep -q "key=Activate focus=0 outcome=Repaint" "$runtime/native.log" \
        || fail "Shift+Stand By without CanHibernate=yes was not refused"
    wtype -k Escape; sleep 0.5
    # Log Off: Cancel -> Log Off, Enter: chime, then the guarded labwc exit.
    fresh
    open_from_find 0 "log off"
    grim "$artifact/xp-luna-logoff.png"
    wtype -k Left; sleep 0.2; wtype -k Return
    wait_for "$runtime/calls" "^labwc --exit" "Log Off did not run labwc --exit"
    kill -0 "$plate" || fail "RicePlate exited during the power dialog smoke"
' sh "$runtime" "$native" "$artifact" "$root" "$labwc_bin" "$clicker"

/usr/bin/python3 - "$runtime" "$artifact" <<'PY'
import sys
from pathlib import Path
from PIL import Image, ImageChops
runtime, artifact = map(Path, sys.argv[1:])
calls = (runtime / "calls").read_text().splitlines()
mutating = [line for line in calls if not line.startswith("Can")]
mutating = ["swaylock" if line.startswith("swaylock ") else line for line in mutating]
chime = [line for line in mutating if line.startswith("pw-play ")]
assert len(chime) == 1 and chime[0].endswith("/logoff.wav"), mutating
mutating = [line for line in mutating if not line.startswith("pw-play ")]
assert mutating == ["PowerOff true", "Reboot true", "swaylock", "Suspend true",
                    "labwc --exit"], mutating
assert not any(line.startswith("Hibernate") for line in calls), calls
# Every mutation was preceded by its own read-only Can* re-check.
for method, can in (("PowerOff", "CanPowerOff"), ("Reboot", "CanReboot"),
                    ("Suspend", "CanSuspend")):
    index = calls.index(f"{method} true")
    assert calls[index - 1 if method != "Suspend" else index - 2] == can, calls
log = (runtime / "native.log").read_text()
assert "key=Activate focus=0 outcome=Repaint" in log, "hibernate refusal missing"
before = Image.open(artifact / "xp-luna-turnoff.png").convert("RGB")
focus = Image.open(artifact / "xp-luna-turnoff-focus.png").convert("RGB")
nested = Image.open(artifact / "xp-luna-turnoff-nested.png").convert("RGB")
box = (288, 253, 736, 485)  # the centred 448x232 dialog on 1024x768 (30px panel)
# The grey scrim (luna_dim.rs) covers the whole output behind the dialog:
# over the black headless desktop its pixel is a neutral dark grey, never
# pure black and never tinted. Checked at the top-left corner of both dialogs.
for shot in (before, nested):
    corner = shot.getpixel((8, 8))
    assert corner[0] == corner[1] == corner[2] and 2 <= corner[0] <= 80, \
        f"screen dim scrim not visible behind the dialog: {corner}"
moved = sum(p != (0, 0, 0) for p in ImageChops.difference(before.crop(box), focus.crop(box)).getdata())
assert moved > 200, f"keyboard focus did not repaint the dialog ({moved} px)"
greyed = sum(p != (0, 0, 0) for p in ImageChops.difference(before.crop(box), nested.crop(box)).getdata())
assert greyed > 2000, f"nested dialog did not paint disabled buttons ({greyed} px)"
version = (runtime / "labwc-version").read_text().strip()
print(f"LX3 power dialog on {version}: {mutating}; focus {moved} px, nested {greyed} px")
PY
