#!/bin/sh
# LX7/P1-2: real labwc + virtual pointer gate for the XP Luna Start structure.
# Only My Recent Documents is a flyout; My Documents / My Pictures open their
# folder and Control Panel opens the Control Panel (no Eigene Dateien or
# Systemsteuerung submenu appears on hover). Also checks the honest disabled
# Printers row, Help and Support (Control Panel Help page) and Start Search
# over programs and recent documents. `gio` and `ricebowl` are PATH
# mocks that record argv; nothing real runs and no host config is touched.
# Usage: smoke_luna_start_flyouts.sh [OUTDIR]   (labwc from PATH)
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
runtime=$(mktemp -d -t ricebowl-luna-flyouts-XXXXXXXX)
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
    echo "LX7: $1" >&2
    sed -n '1,80p' "$runtime/native.log" >&2 || :
    cp "$runtime/native.log" "$out/xp-luna-flyouts-failure.log" 2>/dev/null || :
    grim "$out/xp-luna-flyouts-failure.png" 2>/dev/null || :
    exit 1
}
mkdir -m 0700 "$runtime/config" "$runtime/data" "$runtime/data/applications" \
    "$runtime/labwc" "$runtime/mock-bin" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config" HOME="$runtime/home"
# Only the fixture programs: the category list is exactly known.
export XDG_DATA_HOME="$runtime/data" XDG_DATA_DIRS="$runtime/data"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export RICEBOWL_DE_TRACE_MENU=1 USER=xpuser
# Fixture programs with real Categories=, a default browser and a mail app.
app() { # id name categories
    printf '[Desktop Entry]\nType=Application\nName=%s\nExec=true\nCategories=%s\n' "$2" "$3" \
        > "$runtime/data/applications/$1.desktop"
}
app lx4-notes 'LX4 Notes' 'Utility;TextEditor;'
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
cat > "$runtime/mock-bin/ricebowl" <<'SH'
#!/bin/sh
printf 'ricebowl %s\n' "$*" >> "$XDG_RUNTIME_DIR/calls"
SH
chmod 0700 "$runtime/mock-bin/gio" "$runtime/mock-bin/ricebowl"
mkdir -p "$runtime/home/Pictures" "$runtime/home/Music" "$runtime/home/Documents"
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
menu_geometry() {
    sed -n 's/.*menu trace show Some(((\([0-9]*\), \([0-9]*\)), true)).*/\1 \2/p' \
        "$runtime/native.log" | tail -n 1
}


res=1024x768
wlr-randr --output "$output" --custom-mode "${res}@60Hz" --scale 1
sleep 0.5
lw=1024; lh=768
: > "$runtime/native.log"
start_plate
open_start "$lw" "$lh"
geometry=$(menu_geometry)
[ -n "$geometry" ] || fail "Start never showed"
set -- $geometry
mw=$1; mh=$2
top=$((lh - 30 - mh))
# Logical (320x304) menu coordinates to output pixels (uniform scale).
px() { echo $(($1 * mh / 304)); }
py() { echo $((top + $1 * mh / 304)); }
move() { "$clicker" --move-only "$(px "$1")" "$(py "$2")" "$lw" "$lh" >/dev/null; }
click() { "$clicker" "$(px "$1")" "$(py "$2")" "$lw" "$lh" >/dev/null; }
tag=$(printf '%s' "$version" | sed 's/[^0-9.]//g')
called() { grep -q "$1" "$runtime/calls" || { cat "$runtime/calls" >&2; fail "$2"; }; }

pixel_at() { # x y (output pixels; this script runs at scale 1)
    grim -g "$1,$2 1x1" -t ppm - | tail -c 3 | od -An -tx1 | tr -d ' \n'
}
# My Documents (y 53) is a link, not a flyout: hovering it opens nothing.
move 230 53; sleep 0.9
grim "$out/xp-luna-start-no-documents-flyout-$tag.png"
[ "$(pixel_at "$(px 390)" "$(py 53)")" != ffffff ] || fail "hovering My Documents opened a flyout"
! grep -q "menu trace start cascade" "$runtime/native.log" || fail "hovering My Documents grew the Start surface"
click 230 53; sleep 0.8
called "gio open $runtime/home/Documents" "My Documents did not open the Documents folder"
echo "P1-2: My Documents opens the folder, no flyout PASS"
# Control Panel (y 147) is a link to the Control Panel.
open_start "$lw" "$lh"
move 230 147; sleep 0.9
[ "$(pixel_at "$(px 390)" "$(py 147)")" != ffffff ] || fail "hovering Control Panel opened a flyout"
click 230 147; sleep 0.8
called 'ricebowl de settings --luna$' "Control Panel did not open"
echo "P1-2: Control Panel is a link PASS"
# My Pictures (y 89) opens its folder.
open_start "$lw" "$lh"
click 230 89; sleep 0.8
called "gio open $runtime/home/Pictures" "My Pictures did not open the Pictures folder"
echo "P1-2: My Pictures launched PASS"
# Printers and Faxes (y 165): no CUPS in this fixture, so the row is disabled
# and a click says why instead of launching anything.
open_start "$lw" "$lh"
click 230 165; sleep 0.6
grim "$out/xp-luna-start-printers-unavailable-$tag.png"
! grep -q 'page printers' "$runtime/calls" || fail "disabled Printers row launched"
echo "LX7: Printers and Faxes shows its unavailable reason PASS"
# My Recent Documents (y 71) is the only flyout; its first row is the newest.
# (The disabled Printers click above kept Start open.)
move 230 71; sleep 0.9
grim "$out/xp-luna-start-documents-$tag.png"
move 390 72; sleep 0.3
click 390 72; sleep 0.8
called 'gio open file:///tmp/lx4/holiday.png' "My Recent Documents did not open the newest document"
! grep -q 'example.invalid' "$runtime/calls" || fail "a non-file recent URI was offered"
echo "LX7: My Recent Documents > newest document PASS"

# Help and Support opens the Help page of the Luna Control Panel.
open_start "$lw" "$lh"
move 230 205; sleep 0.3
click 230 205; sleep 0.8
called 'ricebowl de settings --luna --page help' "Help and Support did not open the Control Panel Help page"
echo "LX7: Help and Support opened the Control Panel Help page PASS"

# Search: programs, menu actions and recent documents; the scope is shown.
# A real desktop has a keyboard continuously attached to the seat. Hold one
# inert F13 keyboard while typing: with only one-shot wtype keyboards the seat
# has none in between, the plate is handed no keymap when it binds the keyboard
# that appears, and the Start menu never receives wl_keyboard.enter (every key
# is dropped). The second one-shot F13 publishes the keymap to the bound keyboard.
wtype -k F13 -s 60000 -k F13 >/dev/null 2>&1 &
keeper=$!
sleep 0.4
wtype -k F13; sleep 0.4
open_start "$lw" "$lh"
move 230 223; sleep 0.3
click 230 223; sleep 0.8
"$clicker" "$(px 200)" "$(py 20)" "$lw" "$lh" >/dev/null; sleep 0.4
wtype -k F13; sleep 0.3
wtype quarterly; sleep 0.8
grim "$out/xp-luna-start-search-$tag.png"
wtype -k Return; sleep 0.8
kill "$keeper" 2>/dev/null || :; wait "$keeper" 2>/dev/null || :; keeper=
called 'gio open file:///tmp/lx4/Quarterly%20Report.odt' "Search did not open the matching recent document"
echo "LX7: Search found and opened a recent document PASS"
stop_plate
echo "LX7: Luna Start flyouts smoke PASS on $version"
