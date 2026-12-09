#!/bin/bash
# local-ci step: meridian-m8
# Mirrors: (none) -- local-only addition (Meridian M8); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# Proves Meridian M8: right-aligned desktop & removable drives, Meridian desktop context menu +
# New Folder + Get Info, RiceField profile, Meridian System Settings, and Meridian Lock scene.
set -e
timeout -k 5s 240s sh scripts/smoke_meridian_m8.sh
