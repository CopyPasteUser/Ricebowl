#!/bin/sh
# Actual labwc layer-shell Auto-hide: pointer, Start and popup dismissal.
# Owner-private disposable session; no production device changes.
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
for command in labwc grim dbus-run-session wlr-randr; do
    command -v "$command" >/dev/null || { echo "Missing: $command" >&2; exit 1; }
done
test -x "$native" && test -x "$clicker"
runtime=$(mktemp -d)
chmod 0700 "$runtime"
trap 'rm -rf -- "$runtime"' EXIT
mkdir -m 0700 -p "$runtime/config/ricebowl"
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"
printf '%s\n' '{"version":1,"auto_hide":true,"quick_launch":true}' \
    > "$runtime/config/ricebowl/luna-taskbar.json"
chmod 0600 "$runtime/config/ricebowl/luna-taskbar.json"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=1

dbus-run-session -- sh -eu -c '
    root=$1; runtime=$2; native=$3; clicker=$4
    labwc --config-dir "$root/ricebowl/de/resources/labwc" --startup true \
        > "$runtime/labwc.log" 2>&1 &
    wm=$!
    plate=
    cleanup() {
        if [ -n "$plate" ]; then
            kill "$plate" 2>/dev/null || :
            wait "$plate" 2>/dev/null || :
        fi
        kill "$wm" 2>/dev/null || :
        wait "$wm" 2>/dev/null || :
    }
    trap cleanup EXIT
    i=0
    while [ "$i" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
        kill -0 "$wm" || { sed -n "1,70p" "$runtime/labwc.log"; exit 1; }
        sleep .25; i=$((i+1))
    done
    test -S "$runtime/wayland-0"
    output=$(WAYLAND_DISPLAY=wayland-0 wlr-randr | sed -n "1s/[[:space:]].*//p")
    test -n "$output"
    WAYLAND_DISPLAY=wayland-0 wlr-randr --output "$output" \
        --custom-mode 1024x768@60Hz --scale 1
    WAYLAND_DISPLAY=wayland-0 RICEBOWL_DE_TRACE_MENU=1 \
        "$native" --recipe "$runtime/luna.json" \
        >"$runtime/plate.log" 2>&1 &
    plate=$!
    sleep 1
    kill -0 "$plate" || { cat "$runtime/plate.log"; exit 1; }
    # Move off the panel. Initial layer-shell size must be 3px, not 40px.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 500 400 1024 768
    sleep .3
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/hidden.png"
    # Enter only the 3px reveal handle; compositor must reconfigure to 40px.
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 186 767 1024 768
    sleep .65
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/visible.png"
    # Open Start through the real pointer and leave the panel into its menu.
    WAYLAND_DISPLAY=wayland-0 "$clicker" 35 748 1024 768
    sleep .3
    WAYLAND_DISPLAY=wayland-0 "$clicker" --move-only 120 585 1024 768
    sleep .4
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/menu-open.png"
    # Follow the actual compositor-confirmed Luna menu geometry, not
    # the historic 320px-only assumption. The logical Close hitbox remains
    # x251..315 and y276..304, scaled with the entire menu. At this 1024px
    # output Luna currently requests 400x380. y710 is inside the footer at
    # all four validated presentation sizes.
    # Deliberately fail closed for any unexpected size.
    if grep -Fq "menu trace show Some(((320, 304), true))" "$runtime/plate.log"; then
        close_x=280
    elif grep -Fq "menu trace show Some(((360, 342), true))" "$runtime/plate.log"; then
        close_x=315
    elif grep -Fq "menu trace show Some(((400, 380), true))" "$runtime/plate.log"; then
        close_x=350
    elif grep -Fq "menu trace show Some(((480, 456), true))" "$runtime/plate.log"; then
        close_x=420
    else
        echo "Cannot determine actual native Start menu geometry" >&2
        grep -E "menu trace show|menu trace resize" "$runtime/plate.log" | tail -n 12 >&2 || :
        exit 1
    fi
    # y710 is inside the 28px footer for either size, and off the panel.
    WAYLAND_DISPLAY=wayland-0 "$clicker" "$close_x" 710 1024 768
    sleep .45
    WAYLAND_DISPLAY=wayland-0 grim - > "$runtime/menu-closed.png"
    echo "Luna menu and Auto-hide state trace:"
    grep -E "menu trace|Luna auto-hide" "$runtime/plate.log" | tail -n 35 || :
    /usr/bin/python3 - "$runtime" <<PY
from pathlib import Path
from PIL import Image, ImageChops
import sys
root = Path(sys.argv[1])
frames = {name: Image.open(root / f"{name}.png").convert("RGB") for name in
          ("hidden", "visible", "menu-open", "menu-closed")}
for name, image in frames.items():
    assert image.size == (1024, 768), (name, image.size)
def changed(first, second):
    # Ignore the cursor and overlay outside the actual taskbar rows.
    a, b = (frames[name].crop((0, 728, 1024, 765)) for name in (first, second))
    diff = ImageChops.difference(a, b)
    return sum(any(pixel) for pixel in diff.getdata())
def taskbar_blue(name):
    # Count XP taskbar blue in the bar rows. Comparing against the hidden frame also saw the
    # desktop surface that appears behind it once Start was used (dark grey, not the bar).
    crop = frames[name].crop((0, 732, 1024, 763))
    return sum(1 for r, g, b in crop.getdata() if b > r + 60 and b > g + 30)
expanded = changed("hidden", "visible")
menu_stays = changed("hidden", "menu-open")
collapsed = taskbar_blue("menu-closed")
assert taskbar_blue("hidden") < 1000, "baseline hidden frame still shows the taskbar"
print(f"Real Luna taskbar changed pixels: reveal={expanded} menu-open={menu_stays} dismissed-blue={collapsed}")
assert expanded > 3000, "Taskbar did not expand after real pointer Enter"
assert menu_stays > 3000, "Start popup incorrectly collapsed the taskbar"
assert collapsed < 1000, "Closing Start left the auto-hidden taskbar expanded"
PY
    output_dir="$root/dist/riceplate-native-preview"
    if [ -d "$output_dir" ]; then
        for name in hidden visible menu-open menu-closed; do
            cp "$runtime/$name.png" "$output_dir/luna-autohide-$name.png"
        done
        (cd "$output_dir" &&
          sha256sum luna-autohide-*.png > luna-autohide-SHA256SUMS)
    fi
    kill -0 "$plate"
    echo "PASS: actual labwc Auto-hide reveal, popup protection and dismissal"
' sh "$root" "$runtime" "$native" "$clicker"
