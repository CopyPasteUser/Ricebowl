#!/bin/sh
# Win10 taskbar in a private headless labwc with a virtual pointer: the menu of
# the empty taskbar switches the search box and window labels and saves both.
# Usage: smoke_win10_taskbar.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-taskbar
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "#0078d7", "pinned_apps": [], "titlebar_accent": true, "dark_mode": '${DARK:-true}'}'
. "$here/win10_smoke_common.sh"
pref() { # key expected
    count=0
    until [ "$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]))' "$prefs" "$1")" = "$2" ]; do
        count=$((count + 1)); [ "$count" -lt 30 ] || { cat "$prefs" >&2; fail "$1 is not $2"; }
        sleep 0.1
    done
}
shot panel
click --right-click 600 780
shot menu
# Rows from the top: search box, labels, desktop, (task manager), settings.
top=$(python3 - "$out/$name-menu.png" <<'PY'
import sys
from PIL import Image
image = Image.open(sys.argv[1]).convert("RGB")
column = [image.getpixel((604, y)) for y in range(760)]
base = column[300]
print(next(y for y in range(400, 760) if column[y] != base))
PY
)
click 640 $((top + 14))
grep -q 'task menu action=SearchBox' "$runtime/native.log" || fail 'no search box switch'
pref search_bar_mode True
click --right-click 700 780
shot menu-checked
click 740 $((top + 36))
pref taskbar_labels True
pref titlebar_accent True
shot panel-search
echo 'Win10 taskbar: PASS'
