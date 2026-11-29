#!/bin/bash
# local-ci step: waybar-recipe-css
# Mirrors: (none) -- local-only addition (XP Luna recovery fix); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# The host Waybar rescue panel must accept every shipped recipe's CSS on labwc 0.7.1 and the 0.7.2 pin.
set -e
timeout -k 5s 110s sh scripts/smoke_waybar_recipe_css.sh
PATH="/opt/labwc-sg5:$PATH" timeout -k 5s 110s sh scripts/smoke_waybar_recipe_css.sh
