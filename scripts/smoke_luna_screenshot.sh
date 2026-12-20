#!/bin/sh
# P1-7: Print on real labwc (headless) must save a PNG under
# $XDG_PICTURES_DIR/Bildschirmfotos (German session), put the same picture on the Wayland
# clipboard and ask for a balloon with an Open action. The real Luna rc.xml
# comes from the session code; HOME/XDG are a temp dir (no real ~/.config);
# only processes started here are stopped. notify-send is a recording shim:
# the balloon request is checked, Mako rendering is covered by smoke_luna_balloon.sh.
# Usage: smoke_luna_screenshot.sh   (labwc, grim, wl-clipboard, wtype, python3)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
for tool in labwc grim wl-copy wl-paste wtype dbus-run-session python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
runtime=$(mktemp -d -t ricebowl-luna-shot-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/mock-bin"
mkdir -p "$runtime/home/Bilder"
export HOME="$runtime/home" XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0
# The folder, file and balloon wording follow the session language
# (ricebowl/de/session_text.py); this smoke asserts the German session.
unset LC_ALL LC_MESSAGES
export LANGUAGE=de
printf 'XDG_PICTURES_DIR="$HOME/Bilder"\n' > "$runtime/config/user-dirs.dirs"
# The Luna bind runs "ricebowl de screenshot"; make that command the real CLI.
cat > "$runtime/mock-bin/ricebowl" <<SH
#!/bin/sh
exec python3 "$root/launcher.py" "\$@"
SH
cat > "$runtime/mock-bin/notify-send" <<'SH'
#!/bin/sh
printf '%s\n' "$@" > "$XDG_RUNTIME_DIR/balloon-args"
SH
chmod 0700 "$runtime/mock-bin/ricebowl" "$runtime/mock-bin/notify-send"
export PATH="$runtime/mock-bin:$PATH"

python3 - "$root" "$runtime" <<'PY'
import sys
from pathlib import Path
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import luna_hotkeys, recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
commands = luna_hotkeys.commands((config / "rc.xml").read_text())
assert commands["Print"] == "ricebowl de screenshot", commands.get("Print")
assert commands["A-Print"] == "ricebowl de screenshot --window"
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")

dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2
    labwc --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    trap "kill $compositor 2>/dev/null || :; wait $compositor 2>/dev/null || :" EXIT
    count=0
    while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,60p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; count=$((count + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    sleep 1
    timeout 20 wtype -k Print
    count=0
    while [ ! -s "$runtime/balloon-args" ] && [ "$count" -lt 100 ]; do
        sleep 0.1; count=$((count + 1))
    done
    test -s "$runtime/balloon-args" || { echo "Print produced no balloon" >&2; exit 1; }
    set -- "$HOME"/Bilder/Bildschirmfotos/Bildschirmfoto*.png
    test -f "$1" || { echo "Print saved no file in Bilder/Bildschirmfotos" >&2; exit 1; }
    test "$(head -c 8 "$1" | od -An -tx1 | tr -d " ")" = 89504e470d0a1a0a || {
        echo "Saved file is not a PNG" >&2; exit 1; }
    grep -q "^Bildschirmfoto gespeichert" "$runtime/balloon-args" || {
        echo "Balloon title wrong:" >&2; cat "$runtime/balloon-args" >&2; exit 1; }
    grep -q "^--action=open=" "$runtime/balloon-args" || { echo "Balloon has no Open action" >&2; exit 1; }
    timeout 10 wl-paste --list-types | grep -q "^image/png$" || {
        echo "Clipboard holds no image/png" >&2; exit 1; }
    timeout 10 wl-paste --type image/png | cmp -s - "$1" || {
        echo "Clipboard picture differs from the saved file" >&2; exit 1; }
    echo "OK: $1 saved, copied, balloon with Open requested"
' sh "$config" "$runtime"
