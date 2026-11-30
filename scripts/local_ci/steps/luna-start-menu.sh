#!/bin/bash
# local-ci step: luna-start-menu
# Mirrors: (none) -- local-only addition (LX4); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# LX4: native XP Luna Start menu at output resolution: All Programs cascade,
# My Recent Documents flyout, a cascade launch (gio is a recording mock) and
# captures at 1024x768, 1366x768, 1920x1080 and 1.25x on labwc 0.7.1 and the
# 0.7.2 pin. LX7: the Start submenus (Settings, Documents with the nested
# recent list, Help and Support, Search) on labwc 0.7.1.
set -e
timeout -k 5s 220s sh scripts/smoke_luna_start_menu.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 220s sh scripts/smoke_luna_start_menu.sh
timeout -k 5s 220s sh scripts/smoke_luna_start_flyouts.sh
