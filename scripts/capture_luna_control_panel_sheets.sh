#!/bin/sh
# Real grim captures of the Luna Control Panel property sheets on a private,
# headless labwc (own runtime dir, own HOME; nothing of the user's session or
# ~/.config is read or written). Stops only the labwc it started.
#   capture_luna_control_panel_sheets.sh <absolute empty out dir> [WxH] [scale] [frames] [mnemonics]
#   frames: "sheets" (default, the seven first-pass pages) or "pages" (the rest);
#   mnemonics: "mnemonics" shows the Alt+letter underlines (what holding Alt shows).
set -eu
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
output=${1:?Provide an absolute output directory}
mode=${2:-1024x768}
scale=${3:-1}
frames=${4:-sheets}
case "$frames" in sheets|pages) : ;; *) echo "frames must be sheets or pages" >&2; exit 2 ;; esac
underline=
[ "${5:-}" != mnemonics ] || underline=--mnemonics
case "$output" in /*) : ;; *) echo "Output directory must be absolute" >&2; exit 2 ;; esac
[ "$(id -u)" -ne 0 ] || { echo "Do not run a graphical capture as root" >&2; exit 2; }
umask 022
runtime=$(mktemp -d -t ricebowl-luna-cpl-XXXXXXXX)
chmod 0700 "$runtime"
mkdir -m 700 "$runtime/config" "$runtime/state" "$runtime/home"
export XDG_RUNTIME_DIR="$runtime" XDG_CONFIG_HOME="$runtime/config"
export XDG_STATE_HOME="$runtime/state" HOME="$runtime/home"
export WLR_BACKENDS=headless WLR_HEADLESS_OUTPUTS=1 WLR_RENDERER=pixman
export XDG_SESSION_TYPE=wayland GDK_BACKEND=wayland RICEBOWL_DE_NESTED=1
export GIO_USE_VFS=local GVFS_DISABLE_FUSE=1 NO_AT_BRIDGE=1
unset DISPLAY LC_ALL LC_MESSAGES LANGUAGE
export RT="$runtime" ROOT="$root" OUT="$output" MODE="$mode" SCALE="$scale"
export FRAMES="$frames" UNDERLINE="$underline"
dbus-run-session -- sh -eu -c '
  labwc --config-dir "$ROOT/ricebowl/de/resources/labwc" --startup true \
      >"$RT/labwc.log" 2>&1 &
  lp=$!
  trap "kill $lp 2>/dev/null || :; wait $lp 2>/dev/null || :; rm -rf $RT" EXIT
  n=0
  while [ ! -S "$RT/wayland-0" ] && [ "$n" -lt 80 ]; do n=$((n+1)); sleep 0.25; done
  export WAYLAND_DISPLAY=wayland-0
  output_name=$(wlr-randr | sed -n "1s/ .*//p")
  wlr-randr --output "$output_name" --custom-mode "$MODE" --scale "$SCALE"
  sleep 0.5
  for lang in en_US.UTF-8 de_DE.UTF-8; do
    short=${lang%%_*}
    LANG=$lang /usr/bin/python3 "$ROOT/scripts/capture_luna_control_panel_sheets.py" \
        --output-dir "$OUT" --tag "$short-$MODE-s$SCALE" \
        --frames "$FRAMES" $UNDERLINE
  done
'
