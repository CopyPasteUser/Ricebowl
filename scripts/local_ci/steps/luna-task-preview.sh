#!/bin/bash
# local-ci step: luna-task-preview
# Mirrors: (none) -- local-only addition (roadmap section 9, item 14); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# The Luna taskbar window preview card against real foot windows under real labwc:
# platform evidence (this labwc offers wlr-foreign-toplevel-management but no per-window
# capture protocol, so the card is information, not a thumbnail), hover and keyboard
# (Tab / Shift+Tab / Escape) cards with the full title, icon, Active / Minimized, a
# two-window group with one row per window, live title update, close under the card,
# German text, scale 2 buffer, and PSS / CPU with the card open and after 12 cycles.
# Run on labwc 0.7.1 (distribution) and on the 0.7.2 pin.
# Screenshots: dist/riceplate-native-preview/luna-task-preview/<labwc version>/.
set -e
shots=dist/riceplate-native-preview/luna-task-preview
for variant in en de; do
  timeout -k 5s 170s sh scripts/smoke_luna_task_preview.sh "$shots/labwc-0.7.1" "$variant"
done
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 170s sh scripts/smoke_luna_task_preview.sh "$shots/labwc-0.7.2" en
