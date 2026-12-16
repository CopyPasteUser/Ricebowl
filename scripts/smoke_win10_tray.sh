#!/bin/sh
# Win10 notification area in a private headless labwc with fixed devices:
# volume, network and battery flyouts, calendar, Action Center with working
# tiles and brightness slider, and the Show desktop strip.
# Usage: [DARK=false] smoke_win10_tray.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-tray
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "'${ACCENT:-#0078d7}'", "pinned_apps": [], "dark_mode": '${DARK:-true}'}'
. "$here/win10_smoke_common.sh"
layout=$("$native" --print-layout win10 1280 800 0)
centre() { # widget: x of its middle
    printf '%s' "$layout" | python3 -c '
import json, sys
item = next(i for i in json.load(sys.stdin)["items"] if i["widget"] == sys.argv[1])
print(item["x"] + item["width"] // 2)' "$1"
}
holds() { # file expected
    count=0
    until [ "$(cat "$runtime/$1")" = "$2" ]; do
        count=$((count + 1)); [ "$count" -lt 40 ] || fail "$1 is $(cat "$runtime/$1"), not $2"
        sleep 0.1
    done
}
differs() { # a b: the two pictures must not be equal
    python3 - "$out/$name-$1.png" "$out/$name-$2.png" <<'PY' || fail "$1 and $2 look the same"
import sys
from PIL import Image, ImageChops
a, b = (Image.open(path).convert("RGB") for path in sys.argv[1:])
box = ImageChops.difference(a, b).crop((0, 0, 1280, 750)).getbbox()
sys.exit(0 if box else 1)
PY
}
shot panel
click "$(centre Audio)" 780
shot volume
differs panel volume
# Track 56..232 in a 288 px flyout at the right edge: its middle is 50 %.
click $((992 + 144)) $((760 - 170 + 56))
holds state/volume 0.50
click $((992 + 28)) $((760 - 170 + 56))
holds state/muted ' [MUTED]'
shot volume-muted
click $((992 + 28)) $((760 - 170 + 56))
holds state/muted ''
click "$(centre Audio)" 780
click "$(centre Network)" 780
sleep 1
shot network
differs panel network
click "$(centre Battery)" 780
shot battery
differs network battery
click "$(centre Clock)" 780
shot calendar
differs battery calendar
click "$(centre Notifications)" 780
sleep 1
shot action-center
differs calendar action-center
# Drawer 340x760 at the right edge; slider row 44 px, tiles 74x64, gap 6.
click $((940 + 46 + 137)) $((760 - 22))
holds backlight/panel/brightness 500
click $((940 + 12 + 80 + 37)) $((760 - 78))
holds state/bluetooth true
click $((940 + 12 + 37)) $((760 - 78))
holds state/wifi disabled
sleep 1
shot action-center-toggled
differs action-center action-center-toggled
wtype -s 400 -k Escape
sleep 0.5
shot closed
click 1277 780
echo 'Win10 tray: PASS'
