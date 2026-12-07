#!/bin/bash
# local-ci step: luna-notification-card
# Mirrors: (none) -- local-only addition (roadmap section 9, item 13); no hosted workflow runs it.
# Environment (set by scripts/local_ci.py): RUNNER_TEMP, GITHUB_SHA, TMPDIR, LCI_* ; cwd = fresh clone.
# The Luna notification-area bell and its card against a REAL Mako under real
# labwc: no host, empty, Do Not Disturb (real mode, pointer and keyboard,
# external change), three notifications, Clear all (active list empty, history
# kept), the notification-center link, a Mako without ListHistory (the only
# simulated reply, a labelled busctl shim), a killed Mako, German text, and a
# private/nested session where Do Not Disturb must say it is unavailable.
# Run with the distribution Mako (1.8 on Ubuntu 24.04; its makoctl needs jq, which
# the provisioned root now installs, so Do Not Disturb is live there), once more
# English with jq hidden from PATH (the named "needs jq" state), then English
# against the source-locked Mako 1.11 from the mako-build cache.
# Screenshots: dist/riceplate-native-preview/luna-notification-card/<variant>/.
set -e
shots=dist/riceplate-native-preview/luna-notification-card
for variant in en de nested; do
  timeout -k 5s 150s sh scripts/smoke_luna_notification_card.sh "$shots/mako-dist-$variant" "$variant"
done
timeout -k 5s 150s sh scripts/smoke_luna_notification_card.sh "$shots/mako-dist-nojq" nojq
PATH="$LCI_MAKO_BUILD:$PATH" timeout -k 5s 150s \
  sh scripts/smoke_luna_notification_card.sh "$shots/mako-1.11-en" en
