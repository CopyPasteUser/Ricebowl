#!/bin/bash
# local-ci step: meridian-control-center
# Mirrors: (none) -- local-only addition (Meridian M6); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian Control Center with simulated backlight, keyboard backlight, wpctl/pactl audio,
# playerctl Now Playing, live Dark Mode switch, and hiding optional cards when hardware/media absent.
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_control_center.sh
