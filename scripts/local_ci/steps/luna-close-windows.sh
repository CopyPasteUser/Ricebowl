#!/bin/bash
# local-ci step: luna-close-windows
# Mirrors: (none) -- local-only addition (P0-4); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# P0-4: Log Off asks every window to close (foreign-toplevel close, like the X
# button). A GTK3 test app with unsaved state shows its own save prompt and
# blocks the log off; Cancel aborts, saving closes, End Now alone sends SIGTERM.
# On labwc 0.7.1 and the 0.7.2 pin.
set -e
timeout -k 5s 100s sh scripts/smoke_luna_close_windows.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 100s sh scripts/smoke_luna_close_windows.sh
