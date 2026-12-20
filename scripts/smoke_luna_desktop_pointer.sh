#!/bin/sh
# XP Luna desktop pointer behaviour on a real, disposable, headless labwc with
# the real riceplate-native, a real swaybg wallpaper and the virtual pointer:
#  * the session wallpaper is visible under the native desktop (the RicePlate
#    desktop surface is transparent and must not hide it);
#  * left-click selects an icon, right-click on an icon opens the SHORTCUT
#    menu, right-click on empty desktop opens the DESKTOP menu, left-click on
#    empty desktop opens nothing and dismisses a menu;
#  * dragging on empty desktop draws the selection rectangle and selects
#    exactly the icons it covers (committed on release);
#  * Escape during a rubber band cancels it and restores the selection;
#  * an icon follows the pointer while dragged and snaps to the Luna grid on
#    drop, and the position persists in the private layout file;
#  * the desktop menu's Refresh and New Folder act for real;
#  * one model icon -> grid cell: after every drag/drop (away, onto an occupied
#    cell, back, files and shortcuts) each item is on one grid cell, the saved
#    layout equals what is drawn, and no other item moves
#    (scripts/luna_desktop_layout_check.py).
# Disposable HOME/XDG/runtime; only processes started here are stopped; every
# phase is bounded by timeout. Usage: smoke_luna_desktop_pointer.sh [OUTDIR]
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
runtime=$(mktemp -d -t ricebowl-luna-pointer-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 0700 "$runtime/config" "$runtime/home" "$runtime/home/Desktop"
printf 'XDG_DESKTOP_DIR="%s/home/Desktop"\n' "$runtime" > "$runtime/config/user-dirs.dirs"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
export XDG_DESKTOP_DIR="$runtime/home/Desktop"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_NESTED=0 RICEBOWL_DE_TRACE_DESKTOP=1 RICEBOWL_DE_TRACE_SHORTCUTS=1
export PATH="$root/components/riceplate-wayland/target/release:$PATH"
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
    compositor=; plate=; bg=; held=; keeper=
    cleanup() {
        for pid in "$held" "$keeper" "$bg" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
        done
        for pid in "$held" "$keeper" "$bg" "$plate" "$compositor"; do
            if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
        done
        rm -r -- "$runtime"
    }
    trap cleanup EXIT
    tag=$(printf %s "$("$labwc_bin" --version | sed -n 1p)" | sed "s/[^0-9.]//g")
    fail() {
        echo "desktop-pointer ($tag): $1" >&2
        sed -n "1,80p" "$runtime/native.log" >&2 || :
        cp "$runtime/native.log" "$out/xp-luna-desktop-pointer-failure.log" 2>/dev/null || :
        grim "$out/xp-luna-desktop-pointer-failure.png" 2>/dev/null || :
        exit 1
    }
    count_log() { grep -c -- "$1" "$runtime/native.log" 2>/dev/null || :; }
    wait_log() { # pattern minimum-count message
        n=0
        while [ "$(count_log "$1")" -lt "$2" ] && [ "$n" -lt 60 ]; do n=$((n + 1)); sleep 0.1; done
        [ "$(count_log "$1")" -ge "$2" ] || fail "$3"
    }
    absent_log() { # pattern settle-seconds message: must NOT appear (count unchanged)
        before=$(count_log "$1"); sleep "$2"
        [ "$(count_log "$1")" -eq "$before" ] || fail "$3"
    }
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
    # The session starts swaybg separately from RicePlate; mirror that.
    swaybg --image "$root/assets/wallpapers/luna-hills.jpg" --mode fill >"$runtime/swaybg.log" 2>&1 &
    bg=$!
    # A seat only has a keyboard once a (virtual) one exists; keep one alive,
    # bounded by the timeout around this whole script, like the other labwc smokes.
    wtype -k F13 -s 150000 -k F13 >"$runtime/keeper.log" 2>&1 &
    keeper=$!
    sleep 0.3
    : > "$runtime/native.log"
    "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
    plate=$!
    n=0
    until [ -S "$runtime/riceplate-luna-desktop.sock" ]; do
        kill -0 "$plate" 2>/dev/null || fail "RicePlate exited before binding IPC"
        n=$((n + 1)); [ "$n" -lt 50 ] || fail "Luna IPC never started"
        sleep 0.2
    done
    sleep 2
    click() { "$clicker" --move-only "$1" "$2" 1024 768 >/dev/null; sleep 0.15; "$clicker" "$1" "$2" 1024 768 >/dev/null; }
    rclick() { "$clicker" --move-only "$1" "$2" 1024 768 >/dev/null; sleep 0.15; "$clicker" --right-click "$1" "$2" 1024 768 >/dev/null; }
    shot() { sleep 0.4; grim "$out/xp-luna-pointer-$1-$tag.png"; cp "$out/xp-luna-pointer-$1-$tag.png" "$runtime/$1.png"; }
    check() { python3 "$root/scripts/luna_desktop_pointer_check.py" "$@" || fail "pixel check $* failed"; }

    # ---- Wallpaper is visible on the native desktop (surface is transparent).
    shot idle
    check wallpaper "$runtime/idle.png"

    # ---- Left click on an icon selects it; no menu opens.
    click 60 52
    shot icon-selected
    check changed "$runtime/idle.png" "$runtime/icon-selected.png" 8 8 104 88
    [ "$(count_log "desktop context menu opened")" -eq 0 ] || fail "left click opened a menu"

    # ---- Right click on an icon: the SHORTCUT menu, not the desktop menu.
    rclick 60 152
    shot icon-menu
    check changed "$runtime/icon-selected.png" "$runtime/icon-menu.png" 124 220 150 100
    [ "$(count_log "desktop context menu opened")" -eq 0 ] || fail "icon right-click opened the desktop menu"
    # ---- Left click on empty desktop dismisses it and opens nothing.
    click 700 120
    shot menu-dismissed
    check same "$runtime/icon-selected.png" "$runtime/menu-dismissed.png" 124 220 150 100
    [ "$(count_log "desktop context menu opened")" -eq 0 ] || fail "left click on desktop opened a menu"

    # ---- Right click on empty desktop: the DESKTOP menu.
    rclick 640 300
    wait_log "desktop context menu opened at (640, 300)" 1 "empty-desktop right-click did not open the desktop menu"
    shot desktop-menu
    check changed "$runtime/menu-dismissed.png" "$runtime/desktop-menu.png" 640 300 334 112
    # XP structure (P1-3): no title strip; rows are 22 px, separators 9 px.
    # Refresh (second row) acts through the real Luna IPC handler.
    click 700 336
    wait_log "Luna private IPC Refresh" 1 "desktop menu Refresh did nothing"
    # "New >" opens its flyout; "Folder" in it creates a real directory.
    rclick 640 300
    wait_log "desktop context menu opened at (640, 300)" 2 "desktop menu did not reopen"
    sleep 0.5
    click 700 367
    sleep 0.4
    shot desktop-menu-new
    check changed "$runtime/desktop-menu.png" "$runtime/desktop-menu-new.png" 822 350 152 50
    click 900 367
    n=0; while [ ! -d "$XDG_DESKTOP_DIR/New Folder" ] && [ "$n" -lt 40 ]; do n=$((n + 1)); sleep 0.1; done
    [ -d "$XDG_DESKTOP_DIR/New Folder" ] || fail "desktop menu New Folder created nothing"

    # ---- Drag-select on empty desktop: band is drawn, then commits on release.
    "$clicker" --move-only 600 600 1024 768 >/dev/null; sleep 0.2
    WAYLAND_CLICK_DRAG_HOLD_MS=1500 "$clicker" --drag-to 60 100 300 250 1024 768 >"$runtime/drag.log" 2>&1 &
    held=$!
    sleep 1.1
    grim "$out/xp-luna-pointer-rubber-band-$tag.png"; cp "$out/xp-luna-pointer-rubber-band-$tag.png" "$runtime/band.png"
    check band "$runtime/band.png" 60 100 300 250
    wait "$held"; held=
    wait_log "desktop rubber band committed selected=\[2, 3\]" 1 "rubber band did not select exactly the two icons under it"
    shot band-released
    check same "$runtime/idle.png" "$runtime/band-released.png" 150 98 100 4

    # ---- Escape during a rubber band cancels it.
    click 700 120
    WAYLAND_CLICK_DRAG_HOLD_MS=2500 "$clicker" --drag-to 60 100 300 250 1024 768 >"$runtime/drag2.log" 2>&1 &
    held=$!
    sleep 1.2
    wtype -k Escape
    wait_log "desktop rubber band cancelled" 1 "Escape did not cancel the rubber band"
    wait "$held"; held=
    absent_log "desktop rubber band committed" 0.5 "a cancelled rubber band still committed"

    # ---- Drag an icon: it follows the pointer, then snaps to the grid on drop.
    # Recycle Bin (fourth icon) sits on grid cell (8,296); grab at (60,340), release at (400,200).
    shot before-drag
    WAYLAND_CLICK_DRAG_HOLD_MS=1500 "$clicker" --drag-to 400 200 60 340 1024 768 >"$runtime/drag3.log" 2>&1 &
    held=$!
    sleep 1.1
    grim "$out/xp-luna-pointer-icon-drag-$tag.png"; cp "$out/xp-luna-pointer-icon-drag-$tag.png" "$runtime/dragging.png"
    check changed "$runtime/before-drag.png" "$runtime/dragging.png" 348 156 104 88
    check changed "$runtime/before-drag.png" "$runtime/dragging.png" 8 296 104 88
    wait "$held"; held=
    wait_log "desktop icon [0-9] dropped at (348, 156) snapped to (344, 200)" 1 "icon drop did not snap to the Luna grid"
    shot icon-dropped
    check changed "$runtime/before-drag.png" "$runtime/icon-dropped.png" 344 236 104 52

    # ---- Escape while dragging an icon puts it back on its grid cell.
    WAYLAND_CLICK_DRAG_HOLD_MS=2500 "$clicker" --drag-to 700 500 396 244 1024 768 >"$runtime/drag4.log" 2>&1 &
    held=$!
    sleep 1.2
    wtype -k Escape
    wait_log "desktop icon drag cancelled" 1 "Escape did not cancel the icon drag"
    wait "$held"; held=
    shot icon-drag-cancelled
    check same "$runtime/icon-dropped.png" "$runtime/icon-drag-cancelled.png" 344 236 104 52
    sleep 0.5
    python3 - "$XDG_CONFIG_HOME/ricebowl/native-icon-positions/xp-luna-columns.json" <<PY
import json, sys
data = json.load(open(sys.argv[1]))
# Index 4 is the Recycle Bin. A hidden shortcut keeps its recipe default
# (off the grid) and is not drawn, so it is left out of the grid checks.
def drawn(out):
    return [(v["x"], v["y"]) for i, v in enumerate(out)
            if not (i < len(data["icons"]) and (v["x"], v["y"]) == (data["icons"][i]["x"], data["icons"][i]["y"])
                    and ((v["x"] - 8) % 112 or (v["y"] - 8) % 96))]
icon = data["icons"][4]
named = [v[4] for v in data.get("outputs", {}).values()]
assert (icon["x"], icon["y"]) == (344, 200) or any((v["x"], v["y"]) == (344, 200) for v in named), data
cells = [c for out in data.get("outputs", {}).values() for c in drawn(out)]
assert cells and all((x - 8) % 112 == 0 and (y - 8) % 96 == 0 for x, y in cells), cells
assert len(set(cells)) == len(cells), cells
print("persisted", icon, named)
PY
    layout_check() { # message [icon-index expected-x expected-y]
        python3 - "$XDG_CONFIG_HOME/ricebowl/native-icon-positions/xp-luna-columns.json" "$@" <<"PY" || fail "layout check failed: $1"
import json, sys
data = json.load(open(sys.argv[1]))
def drawn(out):
    return [(v["x"], v["y"]) for i, v in enumerate(out)
            if not (i < len(data["icons"]) and (v["x"], v["y"]) == (data["icons"][i]["x"], data["icons"][i]["y"])
                    and ((v["x"] - 8) % 112 or (v["y"] - 8) % 96))]
for out in data.get("outputs", {}).values():
    cells = drawn(out)
    assert all((x - 8) % 112 == 0 and (y - 8) % 96 == 0 for x, y in cells), cells
    assert len(set(cells)) == len(cells), ("duplicate cell", cells)
    if len(sys.argv) > 4:
        got = (out[int(sys.argv[3])]["x"], out[int(sys.argv[3])]["y"])
        assert got == (int(sys.argv[4]), int(sys.argv[5])), got
PY
    }
    # ---- Drag icon 2 (8,104) away and back to its own cell: it returns exactly.
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 600 400 60 152 1024 768 >"$runtime/drag5.log" 2>&1 &
    held=$!; wait "$held"; held=
    sleep 0.6
    layout_check "away" 
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 62 150 500 340 1024 768 >"$runtime/drag6.log" 2>&1 &
    held=$!; wait "$held"; held=
    sleep 0.6
    layout_check "away-and-back" 2 8 104
    # ---- Drop icon 2 right onto icon 1 and icon 3 onto icon 2: never overlap or lose one.
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 70 60 60 152 1024 768 >"$runtime/drag7.log" 2>&1 &
    held=$!; wait "$held"; held=
    sleep 0.6
    layout_check "onto-icon"
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 64 150 60 248 1024 768 >"$runtime/drag8.log" 2>&1 &
    held=$!; wait "$held"; held=
    sleep 0.6
    layout_check "next-to-icon"
    # ---- Lower-index icon 1 dropped onto the cell of icon 2: icon 2 must keep its cell.
    WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to 62 150 60 52 1024 768 >"$runtime/drag9.log" 2>&1 &
    held=$!; wait "$held"; held=
    sleep 0.6
    layout_check "low-onto-high" 2 8 104
    # ---- One model: desktop files share the grid with the shortcuts. After
    # EVERY step the drawn layout (real RicePlate trace) must have each item on
    # exactly one grid cell, the saved file must equal what is drawn, and no
    # item other than the one moved may change cell.
    for n in 1 2 3 4; do : > "$XDG_DESKTOP_DIR/doc$n.txt"; done
    sleep 2
    log="$runtime/native.log"; saved="$XDG_CONFIG_HOME/ricebowl/native-icon-positions/xp-luna-columns.json"
    lay() { python3 "$root/scripts/luna_desktop_layout_check.py" "$@" || fail "layout model: $*"; }
    drag() { # from-x from-y to-x to-y
        WAYLAND_CLICK_DRAG_HOLD_MS=1200 "$clicker" --drag-to "$3" "$4" "$1" "$2" 1024 768 >"$runtime/drag-model.log" 2>&1 &
        held=$!; wait "$held"; held=
        sleep 0.8
    }
    # Freeze the starting layout (settled by the drops above).
    lay check "$log" "$saved" --save "$runtime/snap0.json" >/dev/null
    home1=$(lay center "$log" 1)
    # 1. Drag icon 1 away to an empty cell.
    drag $(lay center "$log" 1) $(lay free "$log")
    lay check "$log" "$saved" --prev "$runtime/snap0.json" --moved 1 --save "$runtime/snap1.json" >/dev/null
    [ "$(lay center "$log" 1)" != "$home1" ] || fail "icon 1 did not leave its cell"
    # 2. Drag icon 4 onto the occupied cell of icon 2: nearest free cell, icon 2 stays.
    drag $(lay center "$log" 4) $(lay center "$log" 2)
    lay check "$log" "$saved" --prev "$runtime/snap1.json" --moved 4 --save "$runtime/snap2.json" >/dev/null
    # 3. Drag icon 1 back to its original cell. Icon 3 may have taken it (the
    # nearest free cell): then icon 1 takes the nearest free cell instead; no
    # cell is reserved, nobody else moves. Then away-and-back to a FREE cell
    # must return to exactly that cell.
    drag $(lay center "$log" 1) $home1
    lay check "$log" "$saved" --prev "$runtime/snap2.json" --moved 1 --save "$runtime/snap2b.json" >/dev/null
    cell1=$(lay center "$log" 1)
    drag $cell1 $(lay free "$log")
    lay check "$log" "$saved" --prev "$runtime/snap2b.json" --moved 1 --save "$runtime/snap2c.json" >/dev/null
    drag $(lay center "$log" 1) $cell1
    lay check "$log" "$saved" --prev "$runtime/snap2b.json" --moved "" --save "$runtime/snap3.json" >/dev/null
    [ "$(lay center "$log" 1)" = "$cell1" ] || fail "icon 1 did not return to its own free cell"
    # 4. A file dropped on the cell of a shortcut, and a shortcut dropped on the cell of a file.
    drag $(lay fileat "$log" 0) $(lay center "$log" 3)
    lay check "$log" "$saved" --prev "$runtime/snap3.json" --moved f0 --save "$runtime/snap4.json" >/dev/null
    drag $(lay center "$log" 3) $(lay fileat "$log" 1)
    lay check "$log" "$saved" --prev "$runtime/snap4.json" --moved 3 --save "$runtime/snap5.json" >/dev/null
    # 5. A new file arriving (refresh) and a restart-equivalent reflow move nobody.
    : > "$XDG_DESKTOP_DIR/zz-last.txt"
    sleep 2
    lay check "$log" "$saved" --prev "$runtime/snap5.json" --moved "" >/dev/null
    echo "desktop-pointer ($tag): wallpaper, select, menus, rubber band, Escape, drag+snap, one-model grid PASS"
' sh "$config" "$runtime" "$native" "$out" "$clicker" "$labwc_bin" "$root"
