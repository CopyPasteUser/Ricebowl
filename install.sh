#!/usr/bin/env bash
# The user-local XFCE/X11 installer (`python3 -m macrice install`) was removed
# with the XFCE prototype in commit 45cda0d0. RiceBowl is now a Wayland/labwc
# desktop installed as packages; this stub changes nothing on the system.
set -euo pipefail
cat >&2 <<'MSG'
RiceBowl: install.sh no longer installs anything.

The old user-local XFCE/X11 installer was removed. RiceBowl is now an opt-in
Wayland/labwc session installed from packages:

  Debian/Ubuntu/Mint: WAYLAND_SESSION.md, "Build and opt in (Debian/Ubuntu/Mint)"
  Arch Linux:         packaging/arch/PKGBUILD (makepkg -si)

To try it from this checkout without installing: python3 -m ricebowl de check
Nothing was changed.
MSG
exit 2
