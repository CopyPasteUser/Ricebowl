#!/bin/bash
# local-ci step: luna-pin-launch
# Mirrors: (none) -- local-only addition; no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# XP Luna Start/desktop daily use on real labwc 0.7.1 and the 0.7.2 pin with the
# real riceplate-native and the virtual pointer: All Programs opens only after the
# hover delay; F2/right-click pins and unpins an installed app in the Pinned area,
# persisted privately and restored after a restart; double-click on a Desktop
# .desktop launcher of an installed app launches it, an unknown launcher does not.
set -e
timeout -k 5s 220s sh scripts/smoke_luna_pin_launch.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 220s sh scripts/smoke_luna_pin_launch.sh
