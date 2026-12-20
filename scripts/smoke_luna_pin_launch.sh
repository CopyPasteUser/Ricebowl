#!/bin/sh
# Lane C: XP Luna daily-use Start menu and desktop on a real, disposable,
# headless labwc with the real riceplate-native and the virtual pointer:
#  * All Programs opens only after the XP hover delay (not instantly);
#  * F2 on an installed app pins it into the Start Pinned area, persisted in
#    the private pins file; the pinned area still shows it after a restart;
#    right-click on the pinned row opens its menu, which unpins it again;
#  * the same menu adds an application to Quick Launch; the new taskbar button
#    launches it, survives a restart and is removed through its own menu;
#  * a Desktop .desktop shortcut whose name is an installed application ID
#    launches that app on double-click (recorded by a PATH `gio` mock; nothing
#    real runs); an unknown launcher on the Desktop launches nothing.
# Disposable HOME/XDG/runtime; only processes started here are stopped; every
# phase is bounded by timeout. Usage: smoke_luna_pin_launch.sh [OUTDIR]
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=$(command -v labwc) || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype swaybg timeout; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-pin-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/home/Desktop" "$runtime/data" \
    "$runtime/data/applications" "$runtime/mock-bin"
printf 'XDG_DESKTOP_DIR="%s/home/Desktop"\n' "$runtime" > "$runtime/config/user-dirs.dirs"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DESKTOP_DIR="$runtime/home/Desktop"
# Only the fixture programs are installed: the Start menu content is known.
export XDG_DATA_HOME="$runtime/data" XDG_DATA_DIRS="$runtime/data"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_DESKTOP=1 RICEBOWL_DE_TRACE_MENU=1 USER=xpuser
export LC_ALL=C LANG=C
for app in lanec-notes lanec-calc lanec-chess; do
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=true\nCategories=Utility;\n' "$app" \
        > "$runtime/data/applications/$app.desktop"
done
# A launcher for an installed application, and one that is not installed.
cp "$runtime/data/applications/lanec-notes.desktop" "$XDG_DESKTOP_DIR/lanec-notes.desktop"
printf '[Desktop Entry]\nType=Application\nName=Foreign\nExec=true\n' > "$XDG_DESKTOP_DIR/zz-foreign.desktop"
cat > "$runtime/mock-bin/gio" <<'SH'
#!/bin/sh
printf 'gio %s\n' "$*" >> "$XDG_RUNTIME_DIR/calls"
SH
chmod 0700 "$runtime/mock-bin/gio"
: > "$runtime/calls"
export PATH="$runtime/mock-bin:$root/components/riceplate-wayland/target/release:$PATH"
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
python3 - "$root" "$runtime" <<'PY'
import sys
from pathlib import Path
root, runtime = map(Path, sys.argv[1:])
sys.path.insert(0, str(root))
from ricebowl.de import recipes, session
rice = recipes.parse((root / "examples/wayland/xp-luna-columns.json").read_bytes())
config = session._custom_labwc_config(rice, str(runtime), native_luna_hotkeys=True)
(runtime / "config-path").write_text(str(config))
PY
config=$(cat "$runtime/config-path")

timeout -k 5s 200s dbus-run-session -- sh -eu -c '
    config=$1; runtime=$2; native=$3; out=$4; clicker=$5; labwc_bin=$6; root=$7
    compositor=; plate=; keeper=
    cleanup() {
        for pid in "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$keeper" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    tag=$(printf %s "$("$labwc_bin" --version | sed -n 1p)" | sed "s/[^0-9.]//g")
    fail() {
        echo "pin-launch ($tag): $1" >&2
        sed -n "1,60p" "$runtime/native.log" >&2 || :
        cat "$runtime/calls" >&2 || :
        cp "$runtime/native.log" "$out/xp-luna-pin-launch-failure.log" 2>/dev/null || :
        grim "$out/xp-luna-pin-launch-failure.png" 2>/dev/null || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    "$labwc_bin" --config-dir "$config" >"$runtime/labwc.log" 2>&1 &
    compositor=$!
    n=0
    while [ "$n" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$compositor" 2>/dev/null || { sed -n "1,40p" "$runtime/labwc.log" >&2; exit 1; }
        sleep 0.25; n=$((n + 1))
    done
    test -S "$runtime/wayland-0" || { echo "No labwc socket" >&2; exit 1; }
    export WAYLAND_DISPLAY=wayland-0
    output=$(wlr-randr | sed -n "1s/[[:space:]].*//p")
    wlr-randr --output "$output" --custom-mode 1024x768@60Hz --scale 1
    wtype -k F13 -s 150000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    sleep 0.3
    start_plate() {
        : > "$runtime/native.log"
        "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
        plate=$!
        n=0
        until [ -S "$runtime/riceplate-luna-desktop.sock" ] && grep -q "desktop layout icons=" "$runtime/native.log"; do
            kill -0 "$plate" 2>/dev/null || fail "RicePlate exited"
            n=$((n + 1)); [ "$n" -lt 80 ] || fail "RicePlate never became ready"
            sleep 0.2
        done
        sleep 1.5
    }
    stop_plate() { kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=; rm -f "$runtime/riceplate-luna-desktop.sock"; }
    check() { python3 "$root/scripts/luna_desktop_pointer_check.py" "$@" || fail "pixel check $* failed"; }
    open_start() {
        "$clicker" --move-only 600 300 1024 768 >/dev/null; sleep 0.2
        "$clicker" 30 756 1024 768 >/dev/null
        sleep 0.8
        geometry=$(sed -n "s/.*menu trace show Some(((\([0-9]*\), \([0-9]*\)), true)).*/\1 \2/p" "$runtime/native.log" | tail -n 1)
        [ -n "$geometry" ] || fail "Start never showed"
        set -- $geometry
        mw=$1; mh=$2; top=$((768 - 30 - mh))
        # Give the menu keyboard focus with a click on its inert banner.
        "$clicker" $((200 * mw / 320)) $((top + 20 * mh / 304)) 1024 768 >/dev/null
        sleep 0.4
        wtype -k F13; sleep 0.3
    }
    close_start() { wtype -k Escape; sleep 0.3; wtype -k Escape; sleep 0.4; }
    pins="$XDG_CONFIG_HOME/ricebowl/native-menu-pins/xp-luna-columns.json"
    shot() { sleep 0.4; grim "$out/xp-luna-pin-$1-$tag.png"; cp "$out/xp-luna-pin-$1-$tag.png" "$runtime/$1.png"; }

    start_plate

    # ---- Hover delay: All Programs must not open instantly, but does after.
    open_start
    "$clicker" --move-only $((60 * mw / 320)) $((top + 256 * mh / 304)) 1024 768 >/dev/null
    sleep 0.15
    # The category column no longer grows the surface (P1-2), so look at its pixels
    # (white, as in smoke_luna_start_menu.sh) instead of a surface-resize trace.
    pixel_at() { grim -g "$1,$2 1x1" -t ppm - | tail -c 3 | od -An -tx1 | tr -d "[:space:]"; }
    # The category column is bottom-anchored at the All Programs tile, over the right half of the menu.
    cat_x=$((mw / 2)); cat_y=$((top + 88 * mh / 100))
    [ "$(pixel_at $cat_x $cat_y)" != ffffff ] || fail "All Programs opened without the hover delay"
    sleep 0.9
    [ "$(pixel_at $cat_x $cat_y)" = ffffff ] || fail "All Programs did not open after the hover delay"
    close_start

    # ---- Pin: Down, Down reaches the first Frequent app; F2 pins it.
    open_start
    shot before-pin
    wtype -k Down; sleep 0.1; wtype -k Down; sleep 0.1
    wtype -k F2; sleep 0.6
    [ -f "$pins" ] || fail "F2 on an installed app saved no pins file"
    grep -q "desktop:lanec-" "$pins" || fail "pins file lacks the pinned app: $(cat "$pins")"
    [ "$(stat -c %a "$pins")" = 600 ] || fail "pins file is not private"
    shot pinned
    check changed "$runtime/before-pin.png" "$runtime/pinned.png" 0 $((768 - 30 - mh)) $((mw / 2)) $mh
    close_start
    # ---- Restart: the pinned area shows it again (same pixels as before).
    stop_plate
    start_plate
    open_start
    shot restored
    # The third row (the pinned app) differs from the unpinned menu and the
    # Frequent shelf below it equals the pinned one (selection aside).
    check changed "$runtime/before-pin.png" "$runtime/restored.png" 0 $((top + 130)) 200 40
    check same "$runtime/pinned.png" "$runtime/restored.png" 0 $((top + 170)) 200 70
    # ---- Unpin: right-click the pinned row (third row of the left column).
    # The app menu opens at the pointer: 22 px rows, a 9 px separator after
    # Open, so Pin/Unpin is 45 px and Quick Launch 67 px below the click.
    app_menu() { # y-below-menu-top offset-of-the-menu-row
        "$clicker" --move-only 80 $((top + $1)) 1024 768 >/dev/null; sleep 0.2
        "$clicker" --right-click 80 $((top + $1)) 1024 768 >/dev/null; sleep 0.8
        "$clicker" --move-only 140 $((top + $1 + $2)) 1024 768 >/dev/null; sleep 0.3
        "$clicker" 140 $((top + $1 + $2)) 1024 768 >/dev/null; sleep 0.8
    }
    app_menu 140 45
    grep -q "desktop:lanec-" "$pins" && fail "unpin left the app pinned: $(cat "$pins")"

    # ---- Double-click on Desktop launchers.
    sleep 1
    f0=$(python3 "$root/scripts/luna_desktop_layout_check.py" fileat "$runtime/native.log" 0) || fail "no desktop file icon 0"
    f1=$(python3 "$root/scripts/luna_desktop_layout_check.py" fileat "$runtime/native.log" 1) || fail "no desktop file icon 1"
    for target in "$f0" "$f1"; do
        set -- $target
        "$clicker" --move-only "$1" "$2" 1024 768 >/dev/null; sleep 0.2
        "$clicker" "$1" "$2" 1024 768 >/dev/null
        "$clicker" "$1" "$2" 1024 768 >/dev/null
        sleep 0.8
    done
    # Only two file icons fit in the first desktop column at 1024x768 (the classic icon set
    # takes five slots): one installed launcher (starts once) and the unknown one (never runs).
    grep -q "^gio launch .*applications/lanec-" "$runtime/calls" \
        || fail "double-click on an installed launcher launched nothing"
    ! grep -q "zz-foreign" "$runtime/calls" || fail "an unknown launcher was executed"
    [ "$(grep -c "^gio launch" "$runtime/calls")" -eq 1 ] || fail "launcher started more than once or not at all"

    # ---- Quick Launch: add from the Start app menu, launch, restart, remove.
    # Start, 4 px gap, then 32 px buttons from x=98: the three defaults, so the
    # added application is the fourth button.
    quick="$XDG_CONFIG_HOME/ricebowl/native-quick-launch.json"
    [ ! -e "$quick" ] || fail "Quick Launch was saved before any change"
    open_start
    # With nothing pinned the first installed app sits one row lower.
    app_menu 160 67
    grep -q "\"files\",\"terminal\",\"show-desktop\",\"desktop:lanec-" "$quick" \
        || fail "Add to Quick Launch saved: $(cat "$quick" 2>/dev/null)"
    [ "$(stat -c %a "$quick")" = 600 ] || fail "Quick Launch file is not private"
    stop_plate
    start_plate
    before=$(grep -c "^gio launch" "$runtime/calls")
    "$clicker" --move-only 600 300 1024 768 >/dev/null; sleep 0.2
    "$clicker" 210 753 1024 768 >/dev/null; sleep 1
    [ "$(grep -c "^gio launch" "$runtime/calls")" -eq $((before + 1)) ] \
        || fail "the added Quick Launch button launched nothing"
    # Its own menu (five rows, two separators): Remove is the fourth row.
    "$clicker" --move-only 600 300 1024 768 >/dev/null; sleep 0.2
    "$clicker" --right-click 210 753 1024 768 >/dev/null; sleep 0.8
    shot quick-launch-menu
    "$clicker" --move-only 260 699 1024 768 >/dev/null; sleep 0.3
    "$clicker" 260 699 1024 768 >/dev/null; sleep 0.8
    grep -q "desktop:lanec-" "$quick" && fail "Remove left the button: $(cat "$quick")"
    echo "pin-launch ($tag): hover delay, pin/unpin persisted, restart restores, installed launcher double-click, Quick Launch add/launch/remove PASS"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root"
