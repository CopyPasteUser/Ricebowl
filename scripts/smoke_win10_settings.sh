#!/bin/sh
# Every Windows 10 settings page in a private headless labwc: the process must
# stay up, log no traceback, and draw a non-empty window. No host config is
# used and no session bus is reachable, so nothing can be changed.
# Usage: smoke_win10_settings.sh [OUTDIR] [PAGE...]   MODE=light for light mode,
# LOOK=--luna or --meridian for another look, HEIGHT for a taller
# screen with a maximized window, CLICK="x y" for a tab
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
for tool in labwc grim wlr-randr python3; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
[ "$#" = 0 ] || shift
pages=${*:-home displays sound notifications focus battery about bluetooth printers keyboard mouse \
    touchpad controller touch keybinds network wallpaper colors desktopicons lockscreen appearance taskbar defaults users fingerprint \
    timezone region accessibility updates}
mode=${MODE:-dark}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-win10-settings-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; window=
cleanup() {
    for pid in "$window" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
umask 077
mkdir -p "$runtime/config/ricebowl" "$runtime/data" "$runtime/labwc" "$runtime/home"
unset WAYLAND_DISPLAY DISPLAY LABWC_PID DBUS_SESSION_BUS_ADDRESS
for name in $(env | sed -n 's/^\(RICEBOWL_[A-Z0-9_]*\)=.*/\1/p'); do unset "$name"; done
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DATA_HOME="$runtime/data" XDG_CACHE_HOME="$runtime/cache" XDG_STATE_HOME="$runtime/state"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman GDK_BACKEND=wayland
export NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory PYTHONDONTWRITEBYTECODE=1
dark=true; [ "$mode" = dark ] || dark=false
printf '{"dark_mode": %s, "pinned_apps": []}\n' "$dark" > "$runtime/config/ricebowl/win10_prefs.json"
[ -z "${HEIGHT:-}" ] || printf '%s\n' '<labwc_config><windowRules><windowRule identifier="*">' \
    '<action name="Maximize"/></windowRule></windowRules></labwc_config>' > "$runtime/labwc/rc.xml"
# One linked picture gallery and one that is not there.
mkdir -p "$runtime/home/Gallery"
ln -s "$root"/assets/wallpapers/*.jpg "$runtime/home/Gallery/"
printf '{"version": 1, "folders": ["%s", "/nowhere/NAS"]}\n' "$runtime/home/Gallery" \
    > "$runtime/config/ricebowl/wallpaper-galleries.json"
labwc --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
compositor=$!
count=0
while [ ! -S "$runtime/wayland-0" ]; do
    count=$((count + 1)); [ "$count" -lt 40 ] || { cat "$runtime/labwc.log" >&2; exit 1; }
    sleep 0.25
done
export WAYLAND_DISPLAY=wayland-0
output=$(wlr-randr | sed -n '1s/[[:space:]].*//p')
wlr-randr --output "$output" --custom-mode "1100x${HEIGHT:-760}@60Hz" --scale 1
failed=0
for page in $pages; do
    python3 -B "$root/launcher.py" de settings ${LOOK:---win10} --page "$page" >"$runtime/window.log" 2>&1 &
    window=$!
    sleep "${SETTLE:-2.5}"
    # shellcheck disable=SC2086
    [ -z "${CLICK:-}" ] || { "$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click" \
        $CLICK 1100 "${HEIGHT:-760}" >/dev/null; sleep 2; }
    shot="$out/win10-settings-$mode-$page.png"
    grim "$shot"
    if ! kill -0 "$window" 2>/dev/null || grep -qE 'Traceback|Gtk-CRITICAL|Theme parsing error' "$runtime/window.log"; then
        echo "FAIL $page" >&2; tail -n 12 "$runtime/window.log" >&2; failed=1
    elif ! python3 - "$shot" <<'PY'
import sys
import gi
gi.require_version('GdkPixbuf', '2.0')
from gi.repository import GdkPixbuf
image = GdkPixbuf.Pixbuf.new_from_file(sys.argv[1])
data, step, parts = image.get_pixels(), image.get_rowstride(), image.get_n_channels()
colours = {data[y * step + x * parts:y * step + x * parts + 3]
           for y in range(120, 640, 2) for x in range(300, 900, 2)}
sys.exit(len(colours) < 6)
PY
    then echo "FAIL $page: empty window" >&2; failed=1
    fi
    kill "$window" 2>/dev/null || :; wait "$window" 2>/dev/null || :; window=
done
[ "$failed" = 0 ] || exit 1
echo "PASS: Windows 10 settings pages ($mode)"
