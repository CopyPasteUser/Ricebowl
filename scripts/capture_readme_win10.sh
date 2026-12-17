#!/bin/sh
# README picture of the Win10 rice: a private headless labwc, the real shell,
# its own wallpaper and the Start menu open. Never captures the running session.
# Usage: capture_readme_win10.sh [OUTDIR]   (labwc, grim, swaybg from PATH)
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
name=readme-win10
out=${1:-"$here/../dist/readme"}
mkdir -p "$out"
prefs_json='{"accent": "#0078d7", "pinned_apps": [], "titlebar_accent": true, "dark_mode": true}'
. "$here/win10_smoke_common.sh"
command -v swaybg >/dev/null || fail 'swaybg is missing'
XDG_DATA_DIRS=/usr/local/share:/usr/share swaybg -o "*" -m fill -i "$here/../assets/wallpapers/ten-blue.jpg" >"$runtime/swaybg.log" 2>&1 &
sleep 1.5
shot desktop
click 24 780
sleep 1
shot start
echo "README Win10 pictures: $out"
