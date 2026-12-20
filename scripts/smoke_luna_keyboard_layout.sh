#!/bin/sh
# P1-5 gate: real headless labwc 0.7.x. The exact command the taskbar indicator
# menu, the Control Panel and the C-A-k switch key run (`ricebowl de keyboard`)
# must change the XKB_DEFAULT_* environment of the RUNNING labwc through its
# private `environment` file + `--reconfigure`, session only, de <-> us <-> de.
#
# Observable: labwc starts every keybind command with its own environment, so
# a private probe bind (C-A-y) that records $XKB_DEFAULT_LAYOUT shows what the
# compositor itself holds. (A headless labwc has no physical keyboard, and
# wtype brings its own keymap, so a typed character cannot show the layout;
# the typed-character check stays on the physical-device list, P3-3.)
# Never touches the user's config, XFCE, localectl or any other labwc.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
runtime=$(mktemp -d -t ricebowl-luna-kbd-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/mock-bin"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export PATH="$runtime/mock-bin:$PATH"
export XKB_DEFAULT_LAYOUT=de XKB_DEFAULT_VARIANT=nodeadkeys XKB_DEFAULT_OPTIONS=caps:escape

# `ricebowl` resolves to this checkout.
cat > "$runtime/mock-bin/ricebowl" <<SH
#!/bin/sh
exec env PYTHONPATH="$root" python3 -m macrice "\$@"
SH
chmod 0700 "$runtime/mock-bin/ricebowl"
test "$(env PYTHONPATH="$root" python3 -m macrice de keyboard | python3 -c 'import json,sys; print(json.load(sys.stdin)["available"])')" = False \
    || { echo "outside a session the CLI must report unavailable" >&2; exit 1; }

# The exact private config the session writes (generator end to end) plus one
# probe bind that records what labwc's own environment holds.
python3 - "$root" "$runtime" <<'PY'
from pathlib import Path
import sys
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import keyboard_layout, luna_hotkeys, recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
built = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
rc = built / "rc.xml"
text = rc.read_text()
probe = ('<keybind key="C-A-y"><action name="Execute"><command>sh -c \'printf "%s|%s|%s" '
         '"$XKB_DEFAULT_LAYOUT" "$XKB_DEFAULT_VARIANT" "$XKB_DEFAULT_OPTIONS" '
         '&gt; "$XDG_RUNTIME_DIR/probe"\'</command></action></keybind>')
assert "</keyboard>" in text
rc.write_text(text.replace("</keyboard>", probe + "</keyboard>", 1))
assert keyboard_layout.init_state(built, {"XKB_DEFAULT_LAYOUT": "de",
                                          "XKB_DEFAULT_VARIANT": "nodeadkeys"})
(runtime / "labwc").symlink_to(built)
(runtime / "session-dir").write_text(str(built))
assert luna_hotkeys.LAYOUT_KEY == "C-A-k"
PY
session=$(cat "$runtime/session-dir")

dbus-run-session -- sh -eu -c '
    runtime=$1; session=$2
    # As in a real session, labwc and every bind command it starts carry the
    # private session dir (the C-A-k bind finds the state through it).
    export RICEBOWL_DE_SESSION_CONFIG="$session"
    labwc --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    cleanup() {
        if [ -n "${KEEP_LOG:-}" ]; then cp "$runtime/labwc.log" "$KEEP_LOG"; fi
        kill "$compositor" 2>/dev/null || :
        wait 2>/dev/null || :
    }
    trap cleanup EXIT
    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,60p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0 LABWC_PID=$compositor
    sleep 1
    probe() {
        rm -f "$runtime/probe"
        wtype -M ctrl -M alt -k y -m alt -m ctrl
        n=0
        while [ "$n" -lt 20 ] && [ ! -s "$runtime/probe" ]; do sleep 0.2; n=$((n + 1)); done
        cat "$runtime/probe" 2>/dev/null || echo "(probe bind did not run)"
    }
    expect() {
        actual=$(probe)
        [ "$actual" = "$1" ] || { printf "%s\nexpected: %s\nactual:   %s\n" "$2" "$1" "$actual" >&2; exit 1; }
    }
    expect "de|nodeadkeys|caps:escape" "session starts on the system layout"

    # The indicator menu / Control Panel path: de -> us.
    json=$(ricebowl de keyboard --layout us)
    printf "%s" "$json" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d[\"ok\"] and d[\"active\"]==\"us\", d"
    expect "us|,|caps:escape" "labwc keeps us after the live switch (no re-login)"
    grep -q "^XKB_DEFAULT_LAYOUT=us$" "$session/environment"

    # The C-A-k switch key (real bind of the private rc) cycles back to de.
    wtype -M ctrl -M alt -k k -m alt -m ctrl
    n=0
    while [ "$n" -lt 25 ] && ! grep -q "\"active\": \"de\"" "$session/keyboard-layout.json"; do sleep 0.2; n=$((n + 1)); done
    expect "de|nodeadkeys|caps:escape" "C-A-k must cycle us -> de"

    # Bad input is refused and changes nothing.
    if ricebowl de keyboard --layout "de;rm" >/dev/null; then echo "unsafe code accepted" >&2; exit 1; fi
    expect "de|nodeadkeys|caps:escape" "a refused switch must not change the layout"
    # Nothing outside the private session dir was written.
    test ! -e "$XDG_CONFIG_HOME/labwc" && test ! -e "$XDG_CONFIG_HOME/ricebowl/keyboard-layout.json"
    echo "Luna keyboard layout: session-only de<->us via environment+reconfigure, C-A-k cycles, bad input refused"
' sh "$runtime" "$session"
