#!/bin/sh
# Win10 Alt+Tab in a private headless labwc: three real windows, cards with
# pictures, stepping, confirming, and the picture card over the taskbar.
# Usage: smoke_win10_alttab.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-alttab
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "#0078d7", "pinned_apps": [], "dark_mode": '${DARK:-true}'}'
command -v foot >/dev/null || { echo 'foot is required' >&2; exit 1; }
prepare() {
    PYTHONPATH="$root" python3 - "${DARK:-true}" > "$runtime/labwc/themerc-override" <<'PY'
import sys
from ricebowl.de.ten_chrome import themerc
print(themerc(dark=sys.argv[1] == "true"))
PY
    cat > "$runtime/labwc/rc.xml" <<'XML'
<labwc_config>
  <core><decoration>server</decoration></core>
  <theme><cornerRadius>0</cornerRadius></theme>
  <placement><policy>cascade</policy></placement>
  <keyboard>
    <keybind key="F9"><action name="ToggleMaximize"/></keybind>
  </keyboard>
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
pictures=$(grep -c 'window picture size=Some' "$runtime/native.log" || :)
[ "$pictures" -ge 3 ] || { grep 'window picture' "$runtime/native.log" >&2; fail "only $pictures pictures"; }
switch() { "$native" --desktop-command "app-switcher$1" >/dev/null; sleep "${2:-0.5}"; }
active() { grep 'window event=ready' "$runtime/native.log" | grep 'active=true' | tail -1 | sed 's/.*app_id="\([^"]*\)".*/\1/'; }
is_active() { [ "$(active)" = "$1" ] || fail "$2 activated $(active), not $1"; }
is_active gamma 'the last window'
# labwc reports a held Alt only for real keyboards, so the open switcher is
# checked through the command that waits for Return.
switch '' 1
shot open
switch ''
shot step
wtype -k Return; sleep 0.8
is_active alpha 'two steps and Return'
# Alt is up already when the switcher gets the keyboard: a short Alt+Tab goes
# to the window used before and back again.
switch -alt 1; is_active gamma 'a short Alt+Tab'
switch -alt 1; is_active alpha 'a second short Alt+Tab'
switch '' 1; wtype -k Escape; sleep 0.5; is_active alpha 'Esc'
python3 - "$out" "$name" <<'PY'
import sys
from PIL import Image
out, name = sys.argv[1:]
def has(shot, colour, least):
    pixels = Image.open(f"{out}/{name}-{shot}.png").convert("RGB").getdata()
    found = sum(all(abs(a - b) <= 3 for a, b in zip(p, colour)) for p in pixels)
    assert found >= least, f"{shot}: only {found} pixels of {colour}"
for colour in ((0x80, 0x20, 0x20), (0x20, 0x80, 0x20), (0x20, 0x20, 0x80)):
    has("open", colour, 4000)
for shot in ("open", "step"):
    has(shot, (255, 255, 255), 700)
PY
# A maximized window, then the card over its taskbar button.
wtype -k F9; sleep 1.8
switch '' 1; shot maximized; wtype -k Escape; sleep 0.5
click --move-only 234 780
sleep 0.6; shot hover
grep -q 'tooltip shown\|task preview shown' "$runtime/native.log" || fail 'no card over the taskbar button'
echo 'Win10 Alt+Tab: PASS'
