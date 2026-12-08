#!/bin/bash
# local-ci step: meridian-menubar
# Mirrors: (none) -- local-only addition (Meridian M4-5); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian Menu Bar pointer & keyboard menus (focus-menubar IPC + wtype),
# Hide / Show All / Quit on a real foot window, Meridian status cards, and German strings.
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_menubar.sh
