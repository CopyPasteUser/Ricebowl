#!/bin/sh
# Real labwc + virtual keyboard gate for the Luna system foundations (no Rust
# build needed): Ctrl+Alt+E/R/L must run exactly their own action and never also
# the Start menu (labwc 0.7.x matches binds on key press), the power button
# asks (Turn Off request, never an immediate power off) and the safe-close
# path SIGTERMs a real client of THIS private compositor only.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
runtime=$(mktemp -d -t ricebowl-luna-foundations-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/mock-bin"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export PATH="$runtime/mock-bin:$PATH"
# The owner's laptop: German pc105 (labwc reads XKB_DEFAULT_* from its env).
export XKB_DEFAULT_LAYOUT=de XKB_DEFAULT_MODEL=pc105

# Record (never run) every fixed command the bindings execute.
for tool in riceplate-native ricebowl; do
    cat > "$runtime/mock-bin/$tool" <<'SH'
#!/bin/sh
printf '%s %s\n' "$(basename "$0")" "$*" >> "$XDG_RUNTIME_DIR/calls"
SH
    chmod 0700 "$runtime/mock-bin/$tool"
done
: > "$runtime/calls"

python3 - "$root" "$runtime" <<'PY'
from pathlib import Path
import sys
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import luna_hotkeys, recipes, session
# The exact rc the session writes (generator end to end), single keyboard section.
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
built = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "labwc").symlink_to(built)
assert (built / "rc.xml").read_text().count("<keyboard>") == 1
PY

dbus-run-session -- sh -eu -c '
    runtime=$1; root=$2
    labwc --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    app=
    cleanup() {
        if [ -n "${KEEP_LOG:-}" ]; then cp "$runtime/labwc.log" "$KEEP_LOG"; fi
        for pid in "$app" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        wait 2>/dev/null || :
    }
    trap cleanup EXIT
    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,60p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    sleep 1
    : > "$runtime/calls"
    expect_calls() {
        sleep 0.6
        actual=$(cat "$runtime/calls")
        [ "$actual" = "$1" ] || { printf "%s\nexpected:\n%s\nactual:\n%s\n" "$2" "$1" "$actual" >&2; exit 1; }
        : > "$runtime/calls"
    }
    # Ctrl+Alt letters run exactly their own action (no Super+letter binds exist).
    wtype -M ctrl -M alt -k e -m alt -m ctrl
    expect_calls "riceplate-native --desktop-command explorer" "Ctrl+Alt+E must open only Explorer"
    wtype -M ctrl -M alt -k r -m alt -m ctrl
    expect_calls "riceplate-native --desktop-command run" "Ctrl+Alt+R must open only Run"
    wtype -M ctrl -M alt -k l -m alt -m ctrl
    expect_calls "ricebowl de lock" "Ctrl+Alt+L must only lock"
    wtype -M ctrl -M alt -k f -m alt -m ctrl
    expect_calls "riceplate-native --desktop-command search" "Ctrl+Alt+F must open only Find"
    # A bare Super tap opens Start (press-fired bind on labwc 0.7.1).
    wtype -k Super_L
    expect_calls "riceplate-native --desktop-command start-menu" "A bare Super tap must open Start"
    # Super+letter is no longer bound to anything (modifier-state only: no Super_L press).
    wtype -M logo -k e -m logo
    expect_calls "" "Super+E must not be bound"
    wtype -M ctrl -k Escape -m ctrl
    expect_calls "riceplate-native --desktop-command start-menu" "Ctrl+Esc must open Start"
    # The power button asks (Turn Off dialog request); it never powers off.
    wtype -k XF86PowerOff
    expect_calls "riceplate-native --desktop-command turn-off" "Power button must ask, not power off"

    # End Now path: a real client of this compositor receives SIGTERM, others do not
    # (the polite close-windows request is gated by smoke_luna_close_windows.sh).
    foot --app-id ricebowl-close-test sh -c "sleep 60" >"$runtime/foot.log" 2>&1 &
    app=$!
    sleep 1.5
    kill -0 "$app" || { cat "$runtime/foot.log" >&2; echo "test client did not start" >&2; exit 1; }
    sleep 300 & bystander=$!
    left=$(cd "$root" && python3 - <<PY
from ricebowl.de import app_close
apps = app_close.open_apps()
assert any(pid == $app for pid, _name in apps), apps
assert all(pid != $bystander for pid, _name in apps), apps
print(",".join(app_close.terminate_apps(wait=5.0)))
PY
    )
    kill -0 "$bystander" 2>/dev/null || { echo "bystander process was killed" >&2; exit 1; }
    kill "$bystander" 2>/dev/null || :
    if kill -0 "$app" 2>/dev/null; then
        echo "client survived the close request (left: $left)" >&2; exit 1
    fi
    app=
    echo "Luna foundations: Ctrl+Alt+E/R/L/F exclusive, bare Super opens Start, power button asks, apps asked to close"
' sh "$runtime" "$root"
