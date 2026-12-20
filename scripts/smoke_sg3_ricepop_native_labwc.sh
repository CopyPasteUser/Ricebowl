#!/bin/sh
# SG3 (WP3.1/3.2): the real native RicePop inbox of the Luna panel against a
# real Mako host, driven by a real labwc keyboard (wtype) and a real pointer,
# observed through the public AT-SPI bus and the notification D-Bus. No
# notification owner is added: the ONE host is the Mako started below, with the
# shipped RiceBowl configuration, exactly as the session supervisor would.
#
# Disposable: private labwc, private D-Bus, private HOME/XDG, private PATH shim
# for the `ricebowl` CLI. Never touches a login session or a user's files.
#
# Mako comes from PATH: the source-locked 1.11 build in smoke_real_mako_111.sh,
# or the distribution Mako (1.8) when run directly.
#
# Usage: smoke_sg3_ricepop_native_labwc.sh [luna|chrome|luna-de|luna-nofonts]
#   luna    XP Luna: native inbox (live updates, keyboard, AT-SPI, restart,
#           privacy), volume OSD, OSD AT-SPI announcement (node + bus
#           `Announcement`), brightness OSD (fixture backlight, real XF86 keys ->
#           `brightnessctl` shim), OSD pointer pass-through (real clicks reach a
#           fullscreen GTK window beneath), rendered-text/localization matrix.
#   luna-de       fresh Luna panel started with LC_ALL=de_DE.UTF-8: German OSD labels
#                 (volume and brightness).
#   luna-nofonts  fresh Luna panel with RICEBOWL_SYSTEM_FONT_FALLBACK=0 on the bundled
#                 Liberation face (RICEBOWL_START_FONT=liberation): the visible '?'
#                 replacement for scripts without a system font. The installed Wine
#                 Tahoma (fonts-wine) is the Luna primary face and itself covers
#                 Arabic, so it is opted out here; otherwise Arabic would draw real
#                 glyphs and the phase would not prove the fallback kill switch.
#   (A panel restart inside one compositor session stops receiving keyboard
#   focus after the first replacement, hence one compositor per variant.)
#   chrome  Centered minimal shelf: no native inbox by design; volume OSD and
#           the RiceSpice GTK RicePop inbox (its only inbox) on the same real
#           Mako, plus the German accessible names, and the same OSD
#           announcement / brightness / pointer pass-through receipts as luna.
set -eu
mode=${1:-luna}
case "$mode" in
    luna|chrome) rice=$mode; plate_env="" ;;
    luna-de) rice=luna; plate_env="LC_ALL=de_DE.UTF-8" ;;
    luna-nofonts) rice=luna; plate_env="RICEBOWL_SYSTEM_FONT_FALLBACK=0 RICEBOWL_START_FONT=liberation" ;;
    *) echo "usage: $0 [luna|chrome|luna-de|luna-nofonts]" >&2; exit 2 ;;
esac
export SG3_MODE=$mode SG3_PLATE_ENV=$plate_env
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$clicker" || { echo "Build Wayland pointer fixture first" >&2; exit 1; }
test -x "$native" || { echo 'Build native RicePlate first' >&2; exit 1; }
for tool in labwc wtype mako makoctl busctl gdbus grim wlr-randr; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "Required tool missing from PATH: $tool" >&2; exit 2; }
done
/usr/bin/python3 -c "import pyatspi, PIL" >/dev/null 2>&1 || {
    echo "python3-pyatspi and python3-pil are required" >&2; exit 2; }

runtime=$(mktemp -d -t ricebowl-sg3-native-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -rf -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/bin"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export HOME="$runtime/home"
unset XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_SCREEN_READER=1
export XDG_SESSION_DESKTOP=ricebowl XDG_SESSION_TYPE=wayland
export RICEBOWL_DE_TRACE_MENU=1
# The native panel shells out to `ricebowl de ...` exactly as installed.
cat >"$runtime/bin/ricebowl" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$root/launcher.py" "\$@"
EOF
chmod 0755 "$runtime/bin/ricebowl"
# Private audio provider shims for the volume OSD (WP3.1): the native panel
# reads the default sink with `wpctl get-volume` and wakes on `pactl subscribe`
# events. The driver changes "audio" by writing $SG3_AUDIO_DIR/volume and
# appending an event line; no real PipeWire/Pulse is ever touched.
mkdir -m 0700 "$runtime/audio"
printf 'Volume: 0.50\n' >"$runtime/audio/volume"
: >"$runtime/audio/events"
cat >"$runtime/bin/wpctl" <<'SG3_WPCTL'
#!/bin/sh
PATH=/usr/bin:/bin
case "$*" in
    "get-volume @DEFAULT_AUDIO_SINK@") exec cat "$SG3_AUDIO_DIR/volume" ;;
    *) exit 64 ;;  # this smoke never mutates audio
esac
SG3_WPCTL
cat >"$runtime/bin/pactl" <<'SG3_PACTL'
#!/bin/sh
PATH=/usr/bin:/bin
test "$*" = subscribe || exit 64
exec tail -n 0 -F "$SG3_AUDIO_DIR/events"
SG3_PACTL
# `brightnessctl` is what the shipped labwc XF86MonBrightness* keybindings run;
# this shim performs the same relative change on the fixture backlight (as the
# kernel would clamp it) and logs each call. No real backlight is touched.
cat >"$runtime/bin/brightnessctl" <<'SG3_BRIGHTNESSCTL'
#!/bin/sh
PATH=/usr/bin:/bin
dir=$SG3_BACKLIGHT_DIR/panel
echo "brightnessctl $*" >>"$SG3_BACKLIGHT_DIR/calls.log"
case "$*" in
    "--class=backlight set 5%+"|"--class=backlight set 5%-") ;;
    *) exit 64 ;;
esac
max=$(cat "$dir/max_brightness"); cur=$(cat "$dir/brightness")
step=$((max * 5 / 100))
case "$*" in
    *"5%+") new=$((cur + step)); [ "$new" -le "$max" ] || new=$max ;;
    *) new=$((cur - step)); [ "$new" -ge 0 ] || new=0 ;;
esac
printf '%s\n' "$new" >"$dir/brightness.tmp" && mv "$dir/brightness.tmp" "$dir/brightness"
SG3_BRIGHTNESSCTL
chmod 0755 "$runtime/bin/wpctl" "$runtime/bin/pactl" "$runtime/bin/brightnessctl"
export SG3_AUDIO_DIR="$runtime/audio"
# Brightness OSD: this host has no panel backlight, so the (read-only) sysfs
# class directory the native panel watches is a private fixture tree with one
# device: panel/{max_brightness,brightness}. RICEBOWL_BACKLIGHT_DIR is read by
# riceplate-native only; the driver rewrites `brightness` like a kernel would.
mkdir -m 0700 "$runtime/backlight" "$runtime/backlight/panel"
printf '1000\n' >"$runtime/backlight/panel/max_brightness"
printf '500\n' >"$runtime/backlight/panel/brightness"
export RICEBOWL_BACKLIGHT_DIR="$runtime/backlight" SG3_BACKLIGHT_DIR="$runtime/backlight"
export PATH="$runtime/bin:$root/components/riceplate-wayland/target/release:$PATH"

cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
if [ "$rice" = luna ]; then
    recipe_source="$root/examples/wayland/xp-luna-columns.json"
    plate_args="--recipe $runtime/luna.json"
else
    recipe_source="$root/ricebowl/de/resources/recipes/chrome.json"
    plate_args="--recipe chrome"
fi
export SG3_RICE=$rice SG3_PLATE_ARGS="$plate_args"
/usr/bin/python3 - "$root" "$runtime" "$recipe_source" <<'PY'
from pathlib import Path
import sys
root, runtime, source = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import recipes, session
# Bundled legacy panel recipes (Chrome) have no custom compositor menu.
rice = None if source.name == "chrome.json" else recipes.parse(source.read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
PY

dbus-run-session -- sh -eu -c '
    root=$1; runtime=$2; native=$3; clicker=$4
    export WAYLAND_DISPLAY=wayland-0
    labwc --config-dir "$(cat "$runtime/config-path")" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    plate=; keyboard_keeper=
    cleanup() {
        for pid in "$keyboard_keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$keyboard_keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
    }
    trap cleanup EXIT
    count=0
    while [ "$count" -lt 50 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,100p" "$runtime/labwc.log" >&2; exit 1; }
        count=$((count + 1)); sleep 0.2
    done
    test -S "$runtime/wayland-0" || { echo "labwc socket missing" >&2; exit 1; }
    # A real desktop keeps a keyboard on the seat; see smoke_luna_atspi.sh.
    wtype -k F13 -s 1800000 -k F13 >"$runtime/keyboard-keeper.log" 2>&1 &
    keyboard_keeper=$!
    sleep 0.3
    kill -0 "$keyboard_keeper" 2>/dev/null || { cat "$runtime/keyboard-keeper.log" >&2; exit 1; }
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1366x768@60Hz --scale 1
    /usr/bin/python3 -c "import pyatspi; pyatspi.Registry.getDesktop(0).childCount" >/dev/null
    dbus-send --session --print-reply --reply-timeout=5000 \
        --dest=org.a11y.Bus /org/a11y/bus \
        org.freedesktop.DBus.Properties.Set \
        string:org.a11y.Status string:IsEnabled variant:boolean:true >/dev/null

    # shellcheck disable=SC2086
    # shellcheck disable=SC2086
    env $SG3_PLATE_ENV "$native" $SG3_PLATE_ARGS >"$runtime/native.log" 2>&1 &
    plate=$!
    count=0
    if [ "$SG3_RICE" = luna ]; then
        while [ "$count" -lt 50 ] && [ ! -S "$runtime/riceplate-luna-desktop.sock" ]; do
            kill -0 "$plate" 2>/dev/null || { sed -n "1,100p" "$runtime/native.log" >&2; exit 1; }
            count=$((count + 1)); sleep 0.2
        done
        test -S "$runtime/riceplate-luna-desktop.sock" || exit 1
    else
        sleep 2
        kill -0 "$plate" 2>/dev/null || { sed -n "1,100p" "$runtime/native.log" >&2; exit 1; }
    fi

    # The driver owns the scenario; it gets the PIDs it may kill/restart.
    SG3_NATIVE_PID=$plate SG3_RUNTIME=$runtime SG3_ROOT=$root \
    SG3_CLICKER=$clicker SG3_MAKO_CONFIG="$root/ricebowl/de/resources/mako.conf" \
        /usr/bin/python3 "${SG3_DRIVER:-$root/scripts/smoke_sg3_ricepop_native_driver.py}"
' sh "$root" "$runtime" "$native" "$clicker"
