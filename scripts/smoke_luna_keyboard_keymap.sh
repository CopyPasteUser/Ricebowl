#!/bin/sh
# P1-5 gate, real keymap: the labwc under test is NESTED in a headless host
# labwc so it receives a real (non-virtual) wl_keyboard (a sandbox without
# /dev/uinput has no other way; `wtype` brings its own keymap and so cannot
# show the layout). The key that types "y" on de and "z" on us is read from the
# keymap labwc itself sends to clients: `ricebowl de keyboard --layout us` /
# `--cycle` must flip it live, session only, with no re-login.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
runtime=$(mktemp -d -t ricebowl-luna-keymap-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/mock-bin" "$runtime/hostcfg"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export PATH="$runtime/mock-bin:$PATH"
cc -o "$runtime/probe" "$root/scripts/keymap_probe.c" \
    $(pkg-config --cflags --libs wayland-client xkbcommon)
cat > "$runtime/mock-bin/ricebowl" <<SH
#!/bin/sh
exec env PYTHONPATH="$root" python3 -m macrice "\$@"
SH
chmod 0700 "$runtime/mock-bin/ricebowl"
cp "$root/ricebowl/de/resources/labwc/rc.xml" "$runtime/hostcfg/rc.xml"

python3 - "$root" "$runtime" <<'PY'
from pathlib import Path
import sys
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import keyboard_layout, recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
built = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
assert keyboard_layout.init_state(built, {"XKB_DEFAULT_LAYOUT": "de"})
(runtime / "session-dir").write_text(str(built))
PY
session=$(cat "$runtime/session-dir")

dbus-run-session -- sh -eu -c '
    runtime=$1; session=$2
    WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman \
        labwc --config-dir "$runtime/hostcfg" --startup true >"$runtime/host.log" 2>&1 &
    host=$!
    n=0
    while [ $n -lt 50 ] && [ ! -S "$runtime/wayland-0" ]; do n=$((n+1)); sleep 0.2; done
    test -S "$runtime/wayland-0" || { cat "$runtime/host.log" >&2; exit 1; }
    # Holding a key makes the host seat advertise a keyboard to the nested labwc.
    WAYLAND_DISPLAY=wayland-0 wtype -P F24 -s 120000 -p F24 &
    keep=$!
    sleep 0.5
    cleanup() { kill "$compositor" "$keep" "$host" 2>/dev/null || :; wait 2>/dev/null || :; }
    compositor=
    trap cleanup EXIT
    export RICEBOWL_DE_SESSION_CONFIG="$session" XKB_DEFAULT_LAYOUT=de
    WAYLAND_DISPLAY=wayland-0 WLR_BACKENDS=wayland labwc --config-dir "$session" --startup true \
        >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    n=0
    while [ $n -lt 50 ] && [ ! -S "$runtime/wayland-1" ]; do n=$((n+1)); sleep 0.2; done
    test -S "$runtime/wayland-1" || { cat "$runtime/labwc.log" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-1 LABWC_PID=$compositor
    key() { "$runtime/probe"; }
    [ "$(key)" = y ] || { echo "start layout de must type y for KEY_Z" >&2; exit 1; }
    ricebowl de keyboard --layout us >/dev/null
    sleep 0.5
    [ "$(key)" = z ] || { echo "after the switch to us KEY_Z must type z" >&2; exit 1; }
    ricebowl de keyboard --cycle >/dev/null
    sleep 0.5
    [ "$(key)" = y ] || { echo "cycling back must restore de (y)" >&2; exit 1; }
    echo "Luna keyboard keymap: real labwc keymap flips de(y) -> us(z) -> de(y) live, session only"
' sh "$runtime" "$session"
