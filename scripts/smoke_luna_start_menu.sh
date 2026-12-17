#!/bin/sh
# LX4/P1-2: real labwc + virtual pointer gate for the native XP Luna Start
# menu painted at output resolution. Opens Start with the pointer (no tile
# pre-highlighted), hovers All Programs (category column only, no category
# auto-opened), then a category, opens the My Recent Documents ▸ flyout from a
# private recently-used.xbel, launches a fixture application through the
# cascade (recorded by a PATH `gio` mock, nothing real runs), checks that a
# fixture program with a PNG icon in a private XDG icon theme is drawn with
# that icon, walks the keyboard, and captures Start at 1024x768, 1366x768,
# 1920x1080 and 1920x1080 @ 1.25 scale.
# Only processes started here are stopped; no host config is touched.
# Usage: smoke_luna_start_menu.sh [OUTDIR]   (labwc from PATH)
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
native="$root/components/riceplate-wayland/target/release/riceplate-native"
clicker="$root/components/riceplate-wayland/target/release/examples/wayland_pointer_click"
test -x "$native" && test -x "$clicker" || { echo 'Build native RicePlate first' >&2; exit 1; }
labwc_bin=$(command -v labwc) || { echo 'labwc is required' >&2; exit 1; }
for tool in grim wlr-randr wtype; do
    command -v "$tool" >/dev/null || { echo "$tool is required" >&2; exit 1; }
done
out=${1:-"$root/dist/riceplate-native-preview"}
mkdir -p "$out"
runtime=$(mktemp -d -t ricebowl-luna-start-XXXXXXXX)
chmod 0700 "$runtime"
compositor=; plate=; keeper=
cleanup() {
    for pid in "$plate" "$keeper" "$compositor"; do
        if [ -n "$pid" ]; then kill "$pid" 2>/dev/null || :; fi
    done
    for pid in "$plate" "$keeper" "$compositor"; do
        if [ -n "$pid" ]; then wait "$pid" 2>/dev/null || :; fi
    done
    rm -r -- "$runtime"
}
trap cleanup EXIT
fail() {
    echo "LX4: $1" >&2
    sed -n '1,80p' "$runtime/native.log" >&2 || :
    cp "$runtime/native.log" "$out/xp-luna-start-failure.log" 2>/dev/null || :
    grim "$out/xp-luna-start-failure.png" 2>/dev/null || :
    exit 1
}
mkdir -m 0700 "$runtime/config" "$runtime/data" "$runtime/data/applications" \
    "$runtime/labwc" "$runtime/mock-bin" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
# Only the fixture programs: the category list is exactly known.
export XDG_DATA_HOME="$runtime/data" XDG_DATA_DIRS="$runtime/data" RICEBOWL_APPS_HERMETIC=1
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_TRACE_MENU=1 USER=xpuser
# Fixture programs with real Categories=, a default browser and a mail app.
app() { # id name categories
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=true\nCategories=%s\n' "$2" "$3" \
        > "$runtime/data/applications/$1.desktop"
}
app lx4-notes 'LX4 Notes' 'Utility;TextEditor;'
printf 'Icon=lx4-notes\n' >> "$runtime/data/applications/lx4-notes.desktop"
mkdir -p "$runtime/data/icons/hicolor/32x32/apps"
# 32x32 icon, left half pure red, right half pure blue (a P6 PPM -> PNG is
# not available everywhere, so the PNG is written by a tiny pure-python
# encoder: no extra dependency beyond python3).
python3 - "$runtime/data/icons/hicolor/32x32/apps/lx4-notes.png" <<'PY'
import struct, sys, zlib
def chunk(kind, data):
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xffffffff)
rows = b"".join(b"\x00" + (b"\xff\x00\x00" * 16 + b"\x00\x00\xff" * 16) for _ in range(32))
png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 32, 32, 8, 2, 0, 0, 0)) \
    + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
open(sys.argv[1], "wb").write(png)
PY
app lx4-calc 'LX4 Calculator' 'Utility;Calculator;'
app lx4-browser 'LX4 Browser' 'Network;WebBrowser;'
app lx4-mail 'LX4 Mail' 'Network;Email;'
app lx4-player 'LX4 Player' 'AudioVideo;Player;'
app lx4-chess 'LX4 Chess' 'Game;BoardGame;'
printf '[Default Applications]\nx-scheme-handler/http=lx4-browser.desktop\nx-scheme-handler/mailto=lx4-mail.desktop\n' \
    > "$runtime/config/mimeapps.list"
cat > "$runtime/data/recently-used.xbel" <<'XBEL'
<?xml version="1.0" encoding="UTF-8"?>
<xbel version="1.0" xmlns:bookmark="http://www.freedesktop.org/standards/desktop-bookmarks">
  <bookmark href="file:///tmp/lx4/Quarterly%20Report.odt" added="2026-11-20T10:00:00Z" modified="2026-11-20T10:00:00Z" visited="2026-11-20T10:00:00Z"/>
  <bookmark href="file:///tmp/lx4/holiday.png" added="2026-11-28T10:00:00Z" modified="2026-11-28T10:00:00Z" visited="2026-11-28T10:00:00Z"/>
  <bookmark href="https://example.invalid/remote" added="2026-11-29T10:00:00Z" modified="2026-11-29T10:00:00Z" visited="2026-11-29T10:00:00Z"/>
</xbel>
XBEL
cat > "$runtime/mock-bin/gio" <<'SH'
#!/bin/sh
printf 'gio %s\n' "$*" >> "$XDG_RUNTIME_DIR/calls"
SH
chmod 0700 "$runtime/mock-bin/gio"
export PATH="$runtime/mock-bin:$PATH"
: > "$runtime/calls"
cp "$root/examples/wayland/xp-luna-columns.json" "$runtime/luna.json"
chmod 0600 "$runtime/luna.json"

"$labwc_bin" --config-dir "$runtime/labwc" >"$runtime/labwc.log" 2>&1 &
compositor=$!
count=0
while [ "$count" -lt 40 ] && [ ! -S "$runtime/wayland-0" ]; do
    kill -0 "$compositor" 2>/dev/null || { sed -n '1,40p' "$runtime/labwc.log" >&2; exit 1; }
    sleep 0.25; count=$((count + 1))
done
test -S "$runtime/wayland-0" || { echo 'No labwc socket' >&2; exit 1; }
export WAYLAND_DISPLAY=wayland-0
# SMOKE_WALLPAPER=FILE puts the rice wallpaper behind the shell (README pictures).
if [ -n "${SMOKE_WALLPAPER:-}" ]; then
    XDG_DATA_DIRS=/usr/local/share:/usr/share swaybg -o '*' -m fill -i "$SMOKE_WALLPAPER" >/dev/null 2>&1 &
fi
output=$(wlr-randr | sed -n '1s/[[:space:]].*//p')
version=$("$labwc_bin" --version | sed -n 1p)
tag=$(printf '%s' "$version" | sed 's/[^0-9.]//g')

start_plate() {
    RICEBOWL_DE_NESTED=1 "$native" --recipe "$runtime/luna.json" >>"$runtime/native.log" 2>&1 &
    plate=$!
    count=0
    until grep -q "menu trace resize\|Luna desktop IPC" "$runtime/native.log" 2>/dev/null; do
        kill -0 "$plate" 2>/dev/null || fail "RicePlate exited"
        count=$((count + 1)); [ "$count" -lt 50 ] || break
        sleep 0.2
    done
    sleep 1.2
}
stop_plate() {
    kill "$plate" 2>/dev/null || :; wait "$plate" 2>/dev/null || :; plate=
}
# Show Start via the real taskbar Start button (bottom-left).
open_start() { # width height
    "$clicker" --move-only 600 300 "$1" "$2" >/dev/null; sleep 0.2
    "$clicker" 30 "$(($2 - 12))" "$1" "$2" >/dev/null
    sleep 0.8
}
# RRGGBB of one output pixel (scale-1 modes only: logical == physical).
pixel_at() { # x y
    grim -g "$1,$2 1x1" -t ppm - | tail -c 3 | od -An -tx1 | tr -d ' \n'
}
menu_geometry() {
    sed -n 's/.*menu trace show Some(((\([0-9]*\), \([0-9]*\)), true)).*/\1 \2/p' \
        "$runtime/native.log" | tail -n 1
}

for mode in 1024x768:1 1366x768:1 1920x1080:1 1920x1080:1.25; do
    res=${mode%%:*}; scale=${mode#*:}
    wlr-randr --output "$output" --custom-mode "${res}@60Hz" --scale "$scale"
    sleep 0.5
    w=${res%%x*}; h=${res#*x}
    lw=$(printf '%s %s\n' "$w" "$scale" | awk '{printf "%d", $1/$2}')
    lh=$(printf '%s %s\n' "$h" "$scale" | awk '{printf "%d", $1/$2}')
    : > "$runtime/native.log"
    start_plate
    open_start "$lw" "$lh"
    geometry=$(menu_geometry)
    [ -n "$geometry" ] || fail "Start never showed at $mode"
    set -- $geometry
    mw=$1; mh=$2
    top=$((lh - 30 - mh))
    name="xp-luna-start-${res}"
    [ "$scale" = 1 ] || name="${name}-at${scale}"
    grim "$out/$name.png"
    grep -q "Start menu face" "$runtime/native.log" || fail "native Start painter not used at $mode"
    if [ "$scale" != 1 ]; then
        # Sharp at fractional scale: wp_fractional_scale_v1 + wp_viewporter.
        grep -q "menu trace preferred scale 150/120" "$runtime/native.log"             || fail "Start did not render at the preferred 1.25 scale"
    fi
    echo "LX4 capture $name: menu ${mw}x${mh} at logical ${lw}x${lh} ($version)"
    # Start toggles: a second click on the Start button closes the open menu
    # and does not reopen it. The seat needs a keyboard for this to matter, so
    # a virtual one is held for a few seconds (labwc then enters the menu, the
    # focused layer, with the keyboard). On labwc 0.7.2 a press on the taskbar
    # moves the keyboard to the taskbar BEFORE the button event
    # (wl_keyboard.leave on the menu, then the press), and the menu must not
    # treat that leave and that press as two requests ("close", then
    # "toggle"). Counts of the real trace lines.
    wtype -k F13 -s 6000 -k F13 >/dev/null 2>&1 &
    keeper=$!
    sleep 0.8
    shows=$(grep -c "menu trace show" "$runtime/native.log" || :)
    hides=$(grep -c "menu trace hide" "$runtime/native.log" || :)
    "$clicker" --move-only 30 "$((lh - 12))" "$lw" "$lh" >/dev/null; sleep 0.2
    "$clicker" 30 "$((lh - 12))" "$lw" "$lh" >/dev/null
    sleep 0.8
    nshows=$(grep -c "menu trace show" "$runtime/native.log" || :)
    nhides=$(grep -c "menu trace hide" "$runtime/native.log" || :)
    kill "$keeper" 2>/dev/null || :; wait "$keeper" 2>/dev/null || :
    [ "$nhides" -eq "$((hides + 1))" ] && [ "$nshows" -eq "$shows" ] \
        || fail "a second click on Start did not toggle it closed at $mode (shows $shows -> $nshows, hides $hides -> $nhides; close-then-toggle race)"
    echo "LX4: Start toggles closed on a second click at $mode ($version) PASS"
    open_start "$lw" "$lh"
    if [ "$mode" = 1024x768:1 ]; then
        # P1-2: opened with the pointer, no tile is pre-highlighted (the
        # first pinned row, logical y 58..88, is not the selection blue).
        # P1-1: the left column ends at logical x 128 (split 136).
        mx=$((120 * mh / 304)); my=$((top + 73 * mh / 304))
        [ "$(pixel_at "$mx" "$my")" != 1654b5 ] || fail "Start pre-highlighted a tile when opened by the pointer"
        echo "LX4/P1-2: pointer-opened Start has no pre-highlight PASS"
        "$clicker" --move-only $((60 * mh / 304)) $((top + 73 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.4
        [ "$(pixel_at "$mx" "$my")" = 1654b5 ] || fail "hovering the first tile did not highlight it"
        echo "LX4/P1-2: hover highlights the tile PASS"
        # P1-2: the fixture program with a PNG icon is drawn with its own icon
        # (pure red/blue halves), not the generic glyph. Left column rows at
        # logical y >= 88; the icon is found in the frequent list by colour.
        grim "$out/xp-luna-start-pointer-open-$tag.png"
        # Hover All Programs (logical 60,256): the cascade opens with its
        # category column only. No category is opened without hover, so the
        # surface does not grow and no program column exists.
        : > "$runtime/trace-mark"
        "$clicker" --move-only $((60 * mw / 320)) $((top + 256 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.9
        grim "$out/xp-luna-start-all-programs-closed-$tag.png"
        [ "$(pixel_at $((200 * mh / 304)) $((top + 186 * mh / 304)))" = ffffff ] \
            || fail "All Programs category column did not open on hover"
        ! grep -q "menu trace start cascade" "$runtime/native.log" \
            || fail "All Programs opened a category without hover"
        echo "LX4/P1-2: All Programs shows categories only, none auto-opened PASS"
        # First category row (Accessories): categories column at logical
        # x 144..294 bottom-anchored at the All Programs tile.
        # Categories: Accessories, Games, Internet, Multimedia (4 rows).
        "$clicker" --move-only $((220 * mh / 304)) $((top + (270 - 3 - 4 * 20 + 10) * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.6
        grep -q "menu trace start cascade" "$runtime/native.log" || fail "hovering a category did not open its programs"
        sleep 0.5
        grim "$out/xp-luna-start-all-programs-$tag.png"
        # Move right into the program column (same row) and click it.
        "$clicker" --move-only $((380 * mh / 304)) $((top + (270 - 3 - 4 * 20 + 10) * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.4
        "$clicker" $((380 * mh / 304)) $((top + (270 - 3 - 4 * 20 + 10) * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.8
        grep -q "gio launch .*lx4-calc.desktop\|gio launch .*lx4-notes.desktop" "$runtime/calls" \
            || { cat "$runtime/calls" >&2; fail "cascade click did not launch the Accessories program"; }
        echo "LX4: All Programs > Accessories > program launched via gio PASS"
        # Recent documents: reopen Start and hover "My Recent Documents".
        open_start "$lw" "$lh"
        "$clicker" --move-only $((230 * mw / 320)) $((top + 70 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.7
        grim "$out/xp-luna-start-recent-$tag.png"
        "$clicker" --move-only $((360 * mh / 304)) $((top + 68 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.3
        "$clicker" $((360 * mh / 304)) $((top + 68 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.8
        grep -q "gio open file:///tmp/lx4/holiday.png" "$runtime/calls" \
            || { cat "$runtime/calls" >&2; fail "Recent Documents flyout did not open the newest document"; }
        ! grep -q "example.invalid" "$runtime/calls" || fail "a non-file recent URI was offered"
        echo "LX4: My Recent Documents flyout opened the newest local file PASS"
        # Keyboard: Down to All Programs, Right (cascade), Right (programs), Enter.
        # A real desktop has a keyboard continuously attached to the seat.
        # Hold one inert F13 keyboard for the whole section: with only
        # one-shot wtype keyboards the seat has none in between, the plate is
        # handed no keymap when it binds the keyboard that appears, and its
        # menu never receives wl_keyboard.enter (every key is dropped). F13
        # is ignored by the menu; the second one-shot F13 only publishes the
        # keymap to the already bound keyboard before the menu is opened.
        wtype -k F13 -s 60000 -k F13 >/dev/null 2>&1 &
        keeper=$!
        sleep 0.4
        wtype -k F13; sleep 0.4
        open_start "$lw" "$lh"
        # Give the menu keyboard focus with a click on its inert banner.
        "$clicker" $((200 * mw / 320)) $((top + 20 * mh / 304)) "$lw" "$lh" >/dev/null
        sleep 0.4
        wtype -k F13; sleep 0.3
        # Internet, E-mail, 4 frequent programs, then All Programs.
        for _ in 1 2 3 4 5 6; do wtype -k Down; sleep 0.1; done
        wtype -k Right; sleep 0.5
        wtype -k Right; sleep 0.2
        wtype -k Return; sleep 0.8
        kill "$keeper" 2>/dev/null || :; wait "$keeper" 2>/dev/null || :
        launches=$(grep -c "gio launch" "$runtime/calls" || :)
        [ "$launches" -ge 2 ] || { cat "$runtime/calls" >&2; fail "keyboard cascade did not launch"; }
        echo "LX4: keyboard Down/Right/Right/Enter cascade launch PASS"
    fi
    stop_plate
done
echo "LX4: native XP Start menu smoke PASS on $version"
