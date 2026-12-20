#!/bin/sh
# Real taskbar-with-app-windows captures for the Wayland gallery (not a smoke test).
#
# Starts an isolated headless labwc (pixman, 1366x768@1.0), the native RicePlate
# binary for one rice, then genuine clients: a foot terminal (Wayland) and Thunar
# (GTK3, Wayland). Frames are plain `grim` output of the compositor. Nothing is
# drawn, composited or retouched. Run as a normal user, never as root:
#
#   env XDG_RUNTIME_DIR= sh scripts/capture_wayland_windows_gallery.sh \
#       <luna|chrome> <existing-empty-output-dir>
#
# Output files: <rice>-windows-desktop.png (clean desktop), <rice>-windows-apps.png
# (foot + Thunar open, both listed in the task area).
set -eu

rice=${1:-}
output=${2:-}
case "$rice" in luna|chrome) ;; *) echo "Usage: $0 <luna|chrome> <output-dir>" >&2; exit 2 ;; esac
[ -d "$output" ] || { echo "Output directory must exist" >&2; exit 2; }
[ "$(id -u)" -ne 0 ] || { echo "Refusing to run a compositor as root" >&2; exit 2; }

source_root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$source_root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$source_root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker"
for executable in labwc grim foot thunar wlr-randr dbus-run-session swaybg; do
    command -v "$executable" >/dev/null || { echo "Missing dependency: $executable" >&2; exit 1; }
done

runtime=$(mktemp -d)
chmod 0700 "$runtime"
trap 'rm -r -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/data" "$runtime/cache" "$runtime/home"
mkdir "$runtime/home/Documents" "$runtime/home/Pictures"
printf 'RiceBowl gallery capture\n' > "$runtime/home/Documents/notes.txt"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" \
       XDG_DATA_HOME="$runtime/data" XDG_CACHE_HOME="$runtime/cache"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=1 GDK_BACKEND=wayland
if [ "$rice" = luna ]; then
    cp "$source_root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
    chmod 0600 "$runtime/luna.json"
    recipe="$runtime/luna.json"
else
    recipe=chrome
fi

# The private labwc config the real session compiles for this rice (XP Luna:
# named RiceBowl-Luna theme, themerc-override, client menu; an earlier
# capture used the bare shipped config and showed labwc's default grey frame)
# plus one line: new windows open at the pointer, so the two real clients do
# not stack on the same spot.
labwc_config=$(python3 - "$source_root" "$runtime" "$rice" <<'PY'
import sys
from pathlib import Path
root, runtime, rice = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
sys.path.insert(0, str(root))
from ricebowl.de import recipes, session
recipe = (recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
          if rice == "luna" else recipes.load("chrome"))
print(session._custom_labwc_config(recipe if recipe.menu is not None else None, runtime))
PY
)
sed -i 's|</labwc_config>|  <placement><policy>cursor</policy></placement>\n</labwc_config>|' \
    "$labwc_config/rc.xml"
XDG_DATA_DIRS="$labwc_config/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
export XDG_DATA_DIRS

dbus-run-session -- sh -eu -c '
    source_root=$1; runtime=$2; native=$3; clicker=$4; recipe=$5; rice=$6; output=$7
    labwc_config=$8
    labwc --config-dir "$labwc_config" --startup true \
        >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    plate= term= files= wall=
    cleanup() {
        for pid in $files $term $plate $wall $compositor; do kill "$pid" 2>/dev/null || :; done
        wait 2>/dev/null || :
    }
    trap cleanup EXIT
    n=0
    while [ "$n" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do sleep 0.25; n=$((n + 1)); done
    test -S "$runtime/wayland-0"
    export WAYLAND_DISPLAY=wayland-0
    out=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$out" --custom-mode 1366x768@60Hz --scale 1
    if [ "$rice" = luna ]; then
        # The XP Luna wallpaper is supplied by the session (swaybg), exactly as in
        # scripts/smoke_luna_window_chrome.sh; the Chrome recipe has none.
        swaybg --image "$source_root/assets/wallpapers/luna-hills.jpg" --mode fill \
            >"$runtime/swaybg.log" 2>&1 &
        wall=$!
    fi
    RICEBOWL_DE_TRACE_WINDOWS=1 "$native" --recipe "$recipe" >"$runtime/panel.log" 2>&1 &
    plate=$!
    sleep 2
    kill -0 "$plate"
    "$clicker" --move-only 683 300 1366 768
    sleep 0.5
    grim "$output/$rice-windows-desktop.png"
    "$clicker" --move-only 430 330 1366 768
    sleep 0.3
    foot --app-id=ricebowl-gallery-terminal --title="Terminal" --window-size-pixels=560x360 \
        sh -c "echo RiceBowl on labwc; labwc --version; uname -sr; exec sleep 600" \
        >"$runtime/foot.log" 2>&1 &
    term=$!
    n=0
    while [ "$n" -lt 40 ] && ! grep -Fq "app_id=\"ricebowl-gallery-terminal\"" "$runtime/panel.log"; do
        sleep 0.25; n=$((n + 1))
    done
    sleep 1
    "$clicker" --move-only 1040 330 1366 768
    sleep 0.3
    HOME="$runtime/home" thunar "$runtime/home/Documents" >"$runtime/thunar.log" 2>&1 &
    files=$!
    sleep 4
    kill -0 "$term" && kill -0 "$files"
    "$clicker" --move-only 683 20 1366 768
    sleep 0.6
    grim "$output/$rice-windows-apps.png"
    echo "captured $rice windows frame"
' sh "$source_root" "$runtime" "$native" "$clicker" "$recipe" "$rice" "$output" "$labwc_config"
