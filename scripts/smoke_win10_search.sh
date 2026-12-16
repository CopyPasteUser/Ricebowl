#!/bin/sh
# Win10 search flyout in a private headless labwc with a virtual pointer and
# keyboard: the taskbar button opens and closes it, a typed query lists results
# with their actions, and adding an application keeps the flyout open.
# Usage: smoke_win10_search.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-search
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "#0078d7", "pinned_apps": [], "tiles": []}'
prepare() {
    mkdir -p "$runtime/home/Desktop"
    touch "$runtime/home/alphabet.pdf"
    cat > "$runtime/data/recently-used.xbel" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<xbel version="1.0">
<bookmark href="file://$runtime/home/alphabet.pdf" added="2026-01-01T00:00:00Z" modified="2026-01-01T00:00:00Z" visited="2026-01-01T00:00:00Z"></bookmark>
</xbel>
XML
}
. "$here/win10_smoke_common.sh"
# 800 px screen, 40 px panel, 700x560 flyout: its top left is (0, 200).
flyout() { # shot, open|closed
    shot "$1"
    python3 - "$out/$name-$1.png" "$2" <<'PY' || fail "the flyout is not $2 ($1)"
import sys
from PIL import Image
pixel = Image.open(sys.argv[1]).convert("RGB").getpixel((300, 717))
# The accent frame of the query field.
near = all(abs(a - b) < 4 for a, b in zip(pixel, (0, 0x78, 0xD7)))
assert near == (sys.argv[2] == "open"), pixel
PY
}
# The flyout closes with the keyboard focus, so one keyboard has to stay.
wtype -k F13 -s 90000 -k F13 & keeper=$!
sleep 0.6
click 72 780
flyout home open
click 72 780
flyout toggled closed
click 72 780
click 1000 300
flyout beside closed
click 72 780
wtype -s 400 alph; sleep 0.8
flyout query open
# Right: Open, location, Start, taskbar, Desktop; 36 px each from y = 386.
click 500 548
click 500 512
flyout pinned open
python3 - "$prefs" <<'PY' || fail 'the application is not pinned'
import json, sys
assert json.load(open(sys.argv[1]))["pinned_apps"] == ["alpha"]
PY
click 500 476
click 500 548
flyout added open
cmp -s "$runtime/data/applications/alpha.desktop" "$runtime/home/Desktop/alpha.desktop" || fail 'Alpha is not on the Desktop'
click --right-click 100 260
flyout menu open
wtype -s 400 -k Escape; sleep 0.6
flyout menu-closed open
wtype -s 400 -k Down; sleep 0.4
wtype -s 400 -k Return; sleep 1
grep -q 'alphabet.pdf' "$runtime/calls" || { cat "$runtime/calls" >&2; fail 'the document was not opened'; }
flyout opened closed
click 72 780
wtype -s 400 night; sleep 0.8
flyout setting open
click 72 780
click 72 780
shot again
click 80 290
flyout launched closed
grep -q 'gio launch .*/alpha.desktop' "$runtime/calls" || { cat "$runtime/calls" >&2; false; } || fail 'the tile did not launch Alpha'
kill "$keeper" 2>/dev/null || :
echo 'Win10 search: PASS'
