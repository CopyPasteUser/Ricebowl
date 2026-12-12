#!/bin/bash
# local-ci step: meridian-menubar-menu
# Mirrors: (none) -- local-only addition (Meridian Sprint 2 S1.1); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves a top-bar menu closes on an outside click and Esc, and hover switches menus (headless labwc).
set -e
timeout -k 5s 120s sh scripts/smoke_meridian_menubar_menu.sh
