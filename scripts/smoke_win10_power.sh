#!/bin/sh
# Windows 10 Shut Down dialog in a private headless labwc: list box, keyboard
# choice, list opened by click, Cancel. It never runs a power action: the
# power helper is not reachable here and OK is only checked for its state.
# Usage: smoke_win10_power.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-power
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "#0078d7", "pinned_apps": [], "dark_mode": true}'
export RICEBOWL_DESKTOP_CONTROL=1
. "$here/win10_smoke_common.sh"
# One inert keyboard stays on the seat, or the keys below would come too early.
wtype -k F13 -s 90000 -k F13 & keeper=$!
trap 'kill "$keeper" 2>/dev/null || :; cleanup' EXIT
sleep 0.3
"$native" --desktop-command turn-off >/dev/null
sleep 1.2
shot dialog
# Dialog is centred on the 1280x800 output: 448x232 -> origin (416, 264).
wtype -k Down; sleep 0.4
shot restart
click 516 394
shot list
wtype -k Escape; sleep 0.4
shot closed-list
python3 - "$out" "$name" <<'PY'
import sys
from PIL import Image, ImageChops
out, name = sys.argv[1:]
def load(shot):
    return Image.open(f"{out}/{name}-{shot}.png").convert("RGB")
def count(img, colour, box):
    return sum(all(abs(a - b) <= 4 for a, b in zip(p, colour)) for p in img.crop(box).getdata())
box = (416, 264, 864, 496)
dialog = load("dialog")
assert count(dialog, (0x00, 0x78, 0xD7), box) > 4000, "no blue band"
assert count(dialog, (0xF0, 0xF0, 0xF0), box) > 30000, "no Win10 dialog face"
assert ImageChops.difference(dialog.crop(box), load("restart").crop(box)).getbbox(), "Down did not change the choice"
listed = load("list")
assert count(listed, (0x00, 0x78, 0xD7), (440, 412, 740, 480)) > 1500, "the list did not open"
# The pointer rests on the list box, so compare below it: the list is gone.
below = (416, 422, 864, 496)
assert not ImageChops.difference(load("restart").crop(below), load("closed-list").crop(below)).getbbox(), \
    "Escape did not close only the list"
PY
wtype -k Escape; sleep 0.6
shot gone
python3 - "$out/$name-dialog.png" "$out/$name-gone.png" <<'PY'
import sys
from PIL import Image, ImageChops
a, b = (Image.open(p).convert("RGB").crop((416, 264, 864, 496)) for p in sys.argv[1:])
assert ImageChops.difference(a, b).getbbox(), "Escape did not close the dialog"
PY
echo 'Win10 Shut Down dialog: PASS'
