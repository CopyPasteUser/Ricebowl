# Luna notification-area bell and notification card (6 December 2026)

What this shows: the new bell in the XP Luna notification area opens a native
card that reads the one Mako host **when it opens** (no poller, no new daemon)
and shows real state: counts, the newest two notifications, the number held in
Mako history, Do Not Disturb as Mako reports it, Clear all, and a link to the
existing RicePop inbox ("Notification Center").

## Method (how every frame was captured)

- Local CI step `luna-notification-card` (`scripts/local_ci/steps/luna-notification-card.sh`),
  commit `8b677799d37ee4b39243b2b3bcd3165688b2f814`, run with
  `scripts/local_ci.sh --steps ...` inside the clean nspawn root `rbci`
  (Ubuntu 24.04, labwc 0.7.1, headless pixman, 1024x768, scale 1) as the
  unprivileged `rbdev` user. Never on the host compositor.
- `scripts/smoke_luna_notification_card.sh` starts a private labwc, private
  D-Bus, the real `riceplate-native` panel with `xp-luna-columns.json`, and the
  **real Mako** with RiceBowl's shipped `mako.conf`
  (`macrice/de/resources/mako.conf`). `scripts/smoke_luna_notification_card_driver.py`
  clicks the bell with the real virtual pointer, presses keys with `wtype`,
  reads the card through the public AT-SPI bus, posts real notifications with
  `gdbus ... Notify`, and then checks each effect **on Mako** (`makoctl mode`,
  `ListNotifications`, `ListHistory` over D-Bus), never only on screen.
  Frames are `grim` captures of the compositor output.
- Runs: `mako-dist-en`, `mako-dist-de`, `mako-dist-nested` with the
  distribution Mako **1.8.0** (`mako-notifier 1.8.0-2build2`);
  `mako-1.11-en` with the source-locked Mako **1.11.0** (`91c6b7998557`).
  Each directory has a `luna-card-*-receipt.txt` with the PASS cells.
- Same CI invocation also ran, all PASS on the same commit: `rust-build`,
  `sg1-status`, `mako-build` (cache hit), `sg3-ricepop` (native inbox against
  Mako 1.11, Luna English/German/no-fonts and the GTK chrome inbox),
  `luna-balloons-lock`, `luna-start-menu`, `luna-taskbar-menu`, `luna-hidpi`.
  This is a **subset receipt** (`complete=false`, 9 PASS of 93): not a
  complete-catalog receipt, and none is committed under `docs/evidence/local-ci/`.

## Frames

| File | State shown |
| --- | --- |
| `*/luna-card-en-panel.png` | taskbar with the bell, leftmost icon of the notification area |
| `*/luna-card-en-no-host.png` | no Mako: "No RiceBowl notification service found", Do Not Disturb unavailable, nothing to clear |
| `*/luna-card-en-empty.png` | Mako up, nothing posted: "No new notifications" |
| `mako-1.11-en/luna-card-en-dnd-on.png` | Do Not Disturb checked after a real pointer click; Mako holds `ricebowl-do-not-disturb` |
| `mako-1.11-en/luna-card-en-dnd-external-{on,off}.png` | mode changed with `makoctl` outside the card; next open shows the truth |
| `*/luna-card-en-three.png` | three real notifications: "3 new notifications", newest two, "Clear all (3)" |
| `*/luna-card-en-cleared.png` | after Clear all (keyboard): active list empty, "3 earlier notifications in history" |
| `*/luna-card-en-center-history.png` | the Notification Center link opened the RicePop inbox; its Past tab lists the three cleared notices |
| `*/luna-card-en-old-mako.png` | a Mako without `ListHistory` (simulated, see below): "History is not available in this Mako version" |
| `*/luna-card-en-host-lost.png` | Mako killed: next open says the service is missing, not a stale list |
| `mako-dist-en/luna-card-en-dnd-needs-jq.png` | Mako 1.8 on this root: `makoctl` needs `jq`, absent: Do Not Disturb named unavailable, row inert |
| `mako-dist-de/*` | German card (`LC_ALL=de_DE.UTF-8`) |
| `mako-dist-nested/luna-card-nested-nested.png` | private/nested session: "Do Not Disturb needs a full RiceBowl login", row inert |

## What was and was not exercised

- **Exercised for real**: bell paint and AT-SPI button; opening by pointer;
  every state above against real Mako; Do Not Disturb set by pointer, cleared by
  keyboard (Down/Up + Enter), and an external change shown on next open (1.11
  only, see next point); Clear all by keyboard (both Mako versions); the
  Notification Center link; German text; a killed host.
- **Mako 1.8 on this root cannot exercise live Do Not Disturb**: its `makoctl`
  is a shell script that needs `jq`, which the clean CI root does not install
  (nothing was installed). The bridge now names that case
  (`dnd_needs_jq`) and the card shows it, and the 1.8 run asserts exactly that
  state. Live Do Not Disturb set/clear/readback is therefore proven on 1.11 only.
- **Simulated (the only one)**: the "older Mako without `ListHistory`" cell uses a
  labelled `busctl` shim that returns the genuine busctl error text
  ("Unknown method 'ListHistory' ...") for that one method while a flag file
  exists. Both Mako builds here do have `ListHistory`; no real older Mako was
  available. The classification is also unit tested
  (`tests/test_de_notification_card.py`).
- **Nested run** is checked by pixels and by Mako (the panel publishes no AT-SPI
  tree in a nested session); read the card text from the frame.
- Not verified: labwc 0.7.2, real hardware (physical keyboard, touch), Orca
  speech, opening the card **from the keyboard** (Tab to the bell; only the
  navigation order is unit tested), RTL/other locales, scale other than 1,
  and Mako versions other than 1.8.0 and 1.11.0.

## Platform notes

- The card opens above the tray; its "Notification Center" link opens the existing
  RicePop inbox on the Start-position surface (labwc layer anchoring, not moved).
- Mako has no way to erase its history, so Clear all only dismisses active
  notifications; they stay in Mako's history (Past tab).
- Artwork is original (rectangles drawn by the shell); no proprietary icon is used.
