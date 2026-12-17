#!/bin/sh
# XP Luna Alt+Tab in a private headless labwc: the classic grey box with large
# icons, a blue frame on the chosen window and its title below. Steps,
# confirms and cancels with real windows.
# Usage: smoke_luna_alttab.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=luna-alttab
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{}'
recipe_file=xp-luna-columns.json
command -v foot >/dev/null || { echo 'foot is required' >&2; exit 1; }
prepare() {
    cat > "$runtime/labwc/rc.xml" <<'XML'
<labwc_config>
  <core><decoration>server</decoration></core>
  <placement><policy>cascade</policy></placement>
</labwc_config>
XML
}
export RICEBOWL_DESKTOP_CONTROL=1
. "$here/win10_smoke_common.sh"
windows=
window() { # title colour size
    foot --config=/dev/null --override=colors.background="$2" --window-size-pixels="$3" --title="$1" \
        --app-id="$1" sh -c "printf 'window $1\n'; sleep 60" >/dev/null 2>&1 &
    windows="$windows $!"
    sleep 1.6
}
close_all() { for pid in $windows; do kill "$pid" 2>/dev/null || :; done; }
trap 'close_all; cleanup' EXIT
# One inert keyboard stays on the seat, or the keys below would come too early.
wtype -k F13 -s 90000 -k F13 & windows=" $!"
sleep 0.3
window alpha 802020 500x300
window beta 208020 420x340
window gamma 202080 600x320
switch() { "$native" --desktop-command "app-switcher$1" >/dev/null; sleep "${2:-0.5}"; }
active() { grep 'window event=ready' "$runtime/native.log" | grep 'active=true' | tail -1 | sed 's/.*app_id="\([^"]*\)".*/\1/'; }
is_active() { [ "$(active)" = "$1" ] || fail "$2 activated $(active), not $1"; }
is_active gamma 'the last window'
switch '' 1
shot open
switch ''
shot step
wtype -k Return; sleep 0.8
is_active alpha 'two steps and Return'
switch -alt 1; is_active gamma 'a short Alt+Tab'
switch '' 1; wtype -k Escape; sleep 0.5; is_active gamma 'Esc'
python3 - "$out" "$name" <<'PY'
import sys
from PIL import Image
out, name = sys.argv[1:]
def count(shot, colour):
    pixels = Image.open(f"{out}/{name}-{shot}.png").convert("RGB").getdata()
    return sum(all(abs(a - b) <= 3 for a, b in zip(p, colour)) for p in pixels)
for shot in ("open", "step"):
    face, frame = count(shot, (0xEC, 0xE9, 0xD8)), count(shot, (0x31, 0x6A, 0xC5))
    assert face >= 6000, f"{shot}: grey box missing ({face} px)"
    assert frame >= 150, f"{shot}: blue frame missing ({frame} px)"
PY
echo 'XP Luna Alt+Tab: PASS'
