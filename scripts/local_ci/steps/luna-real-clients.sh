#!/bin/bash
# local-ci step: luna-real-clients
# Mirrors: (none) -- local-only addition (roadmap section 9, real-client evidence); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Three unmodified distribution programs as real clients of the real XP Luna
# labwc session environment: Thunar (GTK3, server-side decoration), GNOME Text
# Editor (GTK4 + libadwaita, client-side decoration) and FeatherPad (Qt5
# Wayland). Chrome, taskbar button (panel trace + AT-SPI), theme, a real
# create/save checked on disk, the close path with unsaved work, and the task
# button going away. On labwc 0.7.1 and the 0.7.2 pin.
# Screenshots: dist/riceplate-native-preview/luna-real-clients/<labwc>/.
set -e
shots=dist/riceplate-native-preview/luna-real-clients
timeout -k 5s 280s sh scripts/smoke_luna_real_clients.sh "$shots/labwc-0.7.1"
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 280s sh scripts/smoke_luna_real_clients.sh "$shots/labwc-0.7.2"
