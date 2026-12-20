#!/bin/sh
# XP Luna notification-area card against a REAL Mako host under real labwc.
#
# The bell in the taskbar's notification area opens a card that reads the one
# Mako notification host when it opens (no poller): the newest notifications,
# Do Not Disturb as Mako reports it, Clear all, and the link to the full
# notification center. This smoke drives it with a real pointer (virtual
# pointer protocol) and real keys (wtype), observes it through the public
# AT-SPI bus, and checks every effect on the real Mako: modes, active list,
# history. Nothing is mocked except one clearly labelled case (see "oldmako").
#
# Variants (second argument):
#   en      English session (default)
#   de      LC_ALL=de_DE.UTF-8: German card text
#   nested  RICEBOWL_DE_NESTED=1 + private bus: notifications are readable but
#           Do Not Disturb must say that it needs a full RiceBowl login
#   nojq    English with `jq` hidden from PATH (symlink farm of every other
#           PATH entry): a Mako whose makoctl is the 1.8 shell script must say
#           that Do Not Disturb needs jq. Without this variant a root that has
#           jq installed (the local CI root does since 7 December) would only
#           ever exercise the live Do Not Disturb path on Mako 1.8.
#
# Disposable: private labwc, private D-Bus, private HOME/XDG, private PATH
# shims. The only processes stopped are the ones started here. Mako comes from
# PATH (distribution 1.8, or the source-locked 1.11 build in the local CI).
# Usage: smoke_luna_notification_card.sh [OUTDIR] [en|de|nested|nojq]
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
out=${1:-"$root/dist/riceplate-native-preview"}
variant=${2:-en}
case "$variant" in
    en) plate_env="" ;;
    de) plate_env="LC_ALL=de_DE.UTF-8" ;;
    nested) plate_env="RICEBOWL_DE_NESTED=1 RICEBOWL_DE_PRIVATE_BUS=1" ;;
    nojq) plate_env="" ;;
    *) echo "usage: $0 [OUTDIR] [en|de|nested|nojq]" >&2; exit 2 ;;
esac
export CARD_VARIANT=$variant CARD_PLATE_ENV=$plate_env
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
for tool in labwc wtype mako makoctl busctl gdbus grim wlr-randr; do
    command -v "$tool" >/dev/null 2>&1 || { echo "Required tool missing from PATH: $tool" >&2; exit 2; }
done
/usr/bin/python3 -c "import pyatspi, PIL" >/dev/null 2>&1 || {
    echo "python3-pyatspi and python3-pil are required" >&2; exit 2; }
mkdir -p "$out"

runtime=$(mktemp -d -t ricebowl-luna-card-XXXXXXXX)
chmod 0700 "$runtime"
trap 'rm -rf -- "$runtime"' EXIT
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/bin"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
unset XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_SCREEN_READER=1
export XDG_SESSION_DESKTOP=ricebowl XDG_SESSION_TYPE=wayland
# The native panel shells out to `ricebowl de ...` exactly as installed.
cat >"$runtime/bin/ricebowl" <<EOF
#!/bin/sh
exec /usr/bin/python3 "$root/launcher.py" "\$@"
EOF
# "oldmako" case only: a Mako before ListHistory answers that D-Bus method with
# "Unknown method". While the flag file exists, this shim returns exactly that
# busctl error for ListHistory and passes every other call to the real busctl.
real_busctl=$(command -v busctl)
cat >"$runtime/bin/busctl" <<EOF
#!/bin/sh
if [ -e "$runtime/old-mako-flag" ]; then
    case "\$*" in
        *ListHistory*)
            echo "Call failed: Unknown method 'ListHistory' or interface 'fr.emersion.Mako'." >&2
            exit 1 ;;
    esac
fi
exec "$real_busctl" "\$@"
EOF
chmod 0755 "$runtime/bin/ricebowl" "$runtime/bin/busctl"
export PATH="$runtime/bin:$root/components/riceplate-wayland/target/release:$PATH"
if [ "$variant" = nojq ]; then
    # Every executable of every PATH entry except jq, as symlinks in one directory.
    mkdir -m 0700 "$runtime/nojq"
    old_ifs=$IFS; IFS=:
    for dir in $PATH; do
        for entry in "$dir"/*; do
            name=${entry##*/}
            if [ "$name" != jq ] && [ -e "$entry" ] && [ ! -e "$runtime/nojq/$name" ]; then
                ln -s "$entry" "$runtime/nojq/$name"
            fi
        done
    done
    IFS=$old_ifs
    PATH="$runtime/nojq"
    export PATH
    if command -v jq >/dev/null 2>&1; then echo "jq is still visible" >&2; exit 1; fi
fi
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
/usr/bin/python3 - "$root" "$runtime" <<'PY'
from pathlib import Path
import sys
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
PY

dbus-run-session -- sh -eu -c '
    root=$1; runtime=$2; native=$3; clicker=$4; out=$5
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
    export WAYLAND_DISPLAY=wayland-0
    # A real desktop keeps a keyboard on the seat; see smoke_luna_atspi.sh.
    wtype -k F13 -s 1800000 -k F13 >"$runtime/keyboard-keeper.log" 2>&1 &
    keyboard_keeper=$!
    sleep 0.3
    kill -0 "$keyboard_keeper" 2>/dev/null || { cat "$runtime/keyboard-keeper.log" >&2; exit 1; }
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    /usr/bin/python3 -c "import pyatspi; pyatspi.Registry.getDesktop(0).childCount" >/dev/null
    dbus-send --session --print-reply --reply-timeout=5000 \
        --dest=org.a11y.Bus /org/a11y/bus \
        org.freedesktop.DBus.Properties.Set \
        string:org.a11y.Status string:IsEnabled variant:boolean:true >/dev/null
    # shellcheck disable=SC2086
    env $CARD_PLATE_ENV "$native" --recipe "$runtime/luna.json" >"$runtime/native.log" 2>&1 &
    plate=$!
    if [ "$CARD_VARIANT" = nested ]; then
        # A nested session keeps its desktop socket elsewhere: give the panel a
        # fixed moment and require that it is still running.
        sleep 4
        kill -0 "$plate" 2>/dev/null || { sed -n "1,100p" "$runtime/native.log" >&2; exit 1; }
    else
        count=0
        while [ "$count" -lt 50 ] && [ ! -S "$runtime/riceplate-luna-desktop.sock" ]; do
            kill -0 "$plate" 2>/dev/null || { sed -n "1,100p" "$runtime/native.log" >&2; exit 1; }
            count=$((count + 1)); sleep 0.2
        done
        test -S "$runtime/riceplate-luna-desktop.sock" || { echo "no Luna desktop socket" >&2; exit 1; }
    fi
    sleep 1.5
    CARD_ROOT=$root CARD_RUNTIME=$runtime CARD_CLICKER=$clicker CARD_OUT=$out \
    CARD_MAKO_CONFIG="$root/ricebowl/de/resources/mako.conf" \
        /usr/bin/python3 "$root/scripts/smoke_luna_notification_card_driver.py"
' sh "$root" "$runtime" "$native" "$clicker" "$out"
