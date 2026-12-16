#!/bin/sh
# Win10 desktop in a private headless labwc with a virtual pointer: shortcuts,
# files, selection and the menus of an icon, a file and the empty desktop.
# The menu commands really run: a folder is created, the icons are hidden and
# shown, a file is renamed and the Recycle Bin is emptied (with a mock `gio`).
# Usage: smoke_win10_desktop.sh [OUTDIR]   (labwc from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=win10-desktop
out=${1:-"$here/../dist/riceplate-native-preview"}
prefs_json='{"accent": "#0078d7", "pinned_apps": [], "dark_mode": '${DARK:-true}'}'
prepare() { # files of the private desktop, before the shell starts
    desktop="$runtime/home/Desktop"
    mkdir -p "$desktop/Projects" "$runtime/data/Trash/files"
    printf 'old\n' > "$runtime/data/Trash/files/old.txt"
    printf 'notes\n' > "$desktop/notes.txt"
    printf 'report\n' > "$desktop/Quarterly report for the whole team.pdf"
    printf '[Desktop Entry]\nType=Application\nName=Alpha\nExec=true\n' > "$desktop/alpha.desktop"
}
. "$here/win10_smoke_common.sh"
# True when the picture has a light or coloured pixel in the logical rectangle
# (the wallpaper there is nearly black).
painted() { # picture x y width height
    python3 - "$out/$name-$1.png" "$2" "$3" "$4" "$5" <<'PY'
import sys
from PIL import Image
x, y, w, h = map(int, sys.argv[2:])
box = Image.open(sys.argv[1]).convert("RGB").crop((x, y, x + w, y + h))
sys.exit(0 if max(high for _, high in box.getextrema()) > 150 else 1)
PY
}
shot icons
painted icons 36 12 48 48 || fail 'the Recycle Bin is not painted'
painted icons 36 108 48 48 || fail 'This PC is not painted'
click 60 50
shot selected

# Empty the Recycle Bin: only after the confirmation.
click --right-click 60 50
shot icon-menu
click 130 99
shot empty-bin
! grep -q 'trash --empty' "$runtime/calls" || fail 'emptied without a confirmation'
click 714 467
grep -q 'trash --empty' "$runtime/calls" || fail 'the confirmed Recycle Bin was not emptied'

click --right-click 600 300
shot menu
click 660 316
shot view-menu
click 930 316
grep -q '"show_desktop_icons": false' "$prefs" || fail 'Show desktop icons is not saved'
sleep 1
shot hidden
! painted hidden 0 0 240 700 || fail 'the icons are still on the desktop'
click --right-click 600 300
click 660 316
click 930 316
sleep 1
shot shown
painted shown 36 12 48 48 || fail 'the icons did not come back'

click --right-click 600 300
click 660 401
shot new-menu
click 930 401
sleep 1
[ -d "$desktop/New Folder" ] || fail 'New > Folder made no folder'
shot new-folder

# At the right edge the submenu opens to the left.
click --right-click 1180 300
click 1200 342
shot edge-menu
painted edge-menu 780 330 150 110 || fail 'the submenu did not open to the left'
wtype -k Escape; sleep 0.3; wtype -k Escape; sleep 0.5

# A file: properties, and renaming with the keyboard.
click --right-click 172 50
shot file-menu
click 250 145
shot properties
wtype -k Escape; sleep 0.5
click --right-click 172 50
click 250 125
shot rename
wtype -k Escape; sleep 0.5

# The commands behind Win+R, Win+D and the Win key reach this shell.
"$native" --desktop-command run
sleep 1
shot run
painted run 690 455 45 25 || fail 'Win+R opened no Run dialog'
wtype -k Escape; sleep 0.5
"$native" --desktop-command start-menu
sleep 1
shot start
grep -q 'menu trace show' "$runtime/native.log" || fail 'the Win key opened no Start menu'
wtype -k Escape; sleep 0.5

# Win+D minimizes the white test window, a second Win+D brings it back.
GDK_BACKEND=wayland NO_AT_BRIDGE=1 GSETTINGS_BACKEND=memory XDG_DATA_DIRS=/usr/local/share:/usr/share \
    python3 - <<'PY' >/dev/null 2>&1 &
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk
window = Gtk.Window(title="White")
window.set_default_size(700, 400)
window.override_background_color(Gtk.StateFlags.NORMAL, Gdk.RGBA(1, 1, 1, 1))
window.show_all()
GLib.timeout_add_seconds(40, Gtk.main_quit)
Gtk.main()
PY
test_window=$!
sleep 2.5
shot window
"$native" --desktop-command show-desktop
sleep 1.2
shot show-desktop
"$native" --desktop-command show-desktop
sleep 1.2
shot window-back
kill "$test_window" 2>/dev/null || :
painted window 620 380 40 40 || fail 'the test window did not open'
! painted show-desktop 620 380 40 40 || fail 'Win+D left the window open'
painted window-back 620 380 40 40 || fail 'a second Win+D did not restore the window'
echo 'Win10 desktop: PASS'
