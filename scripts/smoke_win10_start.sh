#!/bin/sh
# Win10 Start menu in a private headless labwc with a virtual pointer and
# keyboard: the menu gets its own size, a tile is resized, unpinned and an
# application pinned from its context menu, and a typed search launches.
# Usage: smoke_win10_start.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-start
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "#107c10", "pinned_apps": [], "titlebar_accent": true, "tiles": [
  {"app_id": "alpha", "label": "Alpha", "wide": false, "accent_override": null},
  {"app_id": "beta", "label": "Beta", "wide": false, "accent_override": null}]}'
prepare() { mkdir -p "$runtime/home/Desktop"; }
. "$here/win10_smoke_common.sh"
tiles() { # expected list of app:wide
    count=0
    until [ "$(python3 -c 'import json, sys
print(*("%s:%d" % (t["app_id"], t["wide"]) for t in json.load(open(sys.argv[1]))["tiles"]))' "$prefs")" = "$1" ]; do
        count=$((count + 1)); [ "$count" -lt 30 ] || { cat "$prefs" >&2; fail "tiles are not: $1"; }
        sleep 0.1
    done
}
# 800 px screen, 40 px panel, 640x560 menu: its top left is (0, 200).
click 24 780
shot open
[ "$(grep -c 'compositor sets native menu' "$runtime/native.log" || :)" = 0 ] || fail 'the size was not granted'
python3 - "$out/win10-start-open.png" <<'PY' || fail 'the menu is not painted at its place'
import sys
from PIL import Image
image = Image.open(sys.argv[1]).convert("RGB")
assert image.getpixel((2, 202)) == (0x16, 0x16, 0x16), image.getpixel((2, 202))
assert image.getpixel((400, 250)) == (0x10, 0x7C, 0x10), image.getpixel((400, 250))
PY
# Rows below the pointer: Open, Unpin/Pin, size or taskbar, taskbar.
row() { # x y row-center-offset
    click --right-click "$1" "$2"
    [ -z "${4:-}" ] || shot "$4"
    click $(($1 + 30)) $(($2 + $3))
}
row 400 250 75 menu
grep -q 'task menu action=TileWide' "$runtime/native.log" || fail 'no tile resize'
tiles 'alpha:1 beta:0'
shot wide
# The menu came back by itself; Beta moved to the third cell.
row 560 250 49
tiles 'alpha:1'
# The list: letter A, Alpha, letter B, Beta.
row 120 370 49
tiles 'alpha:1 beta:0'
shot pinned
grep -q titlebar_accent "$prefs" || fail 'a Settings key was lost'
# A new virtual keyboard needs a moment before its first key arrives.
wtype -s 400 gam; sleep 0.8
shot search
wtype -k Return; sleep 1
grep -q 'gio launch .*/gamma.desktop' "$runtime/calls" || fail 'search did not launch Gamma'
# Beta of the list goes to the Desktop from its menu.
click 24 780; sleep 0.4
row 120 370 127 add
count=0
until cmp -s "$runtime/data/applications/beta.desktop" "$runtime/home/Desktop/beta.desktop"; do
    count=$((count + 1)); [ "$count" -lt 30 ] || fail 'Beta is not on the Desktop'
    sleep 0.1
done
[ "$(ls -A "$runtime/home/Desktop")" = beta.desktop ] || fail 'a draft file was left'
sleep 0.4; shot desktop
echo 'Win10 Start: PASS'
