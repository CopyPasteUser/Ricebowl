# Local CI receipt for `e2ebc067c42f`

**INCOMPLETE** - every catalog step PASS on a clean exact checkout: `false`

- Commit: `e2ebc067c42fbc46888e898ee78ade1389ea61d5` (2026-12-12T19:43:43+01:00)
- Checkout clean at start: `True`; tracked files modified by the run: 0
- Result: 93 PASS, 7 FAIL, 8 BLOCKED, 0 SKIPPED
- Host: Ubuntu 24.04 LTS / kernel 6.8.0-155-generic #155-Ubuntu SMP PREEMPT_DYNAMIC Wed Dec  2 12:32:28 UTC 2026 (ran as `rbdev`, worker `host-a`)
- Started 2026-12-12T18:44:00+00:00, finished 2026-12-13T07:45:54+00:00
- Tools: cargo=cargo 1.88.0 (873a06493 2025-05-10); clippy=clippy 0.1.88 (6b00bc3880 2025-06-23); dpkg_deb=Debian 'dpkg-deb' package archive backend version 1.22.6 (amd64).; gtk=GTK 3.24.41; labwc=labwc 0.7.1; labwc_sg5=labwc 0.7.2; mako=mako-notifier 1.8.0-2build2; mako_1_11=mako 1.11.0 source-locked 91c6b7998557; meson=1.3.2; python=Python 3.12.3; rustc=rustc 1.88.0 (6b00bc388 2025-06-23); rustfmt=rustfmt 1.8.0-stable (6b00bc3880 2025-06-23)

| Step | Status | Seconds | Mirrors (workflow / job / step) |
| --- | --- | ---: | --- |
| `py-compile` | PASS | 1.1 | ci.yml / test / Validate and test the suite [compileall] |
| `py-tests` | FAIL | 193.4 | ci.yml / test / Validate and test the suite [unittest discover] |
| `native-syntax` | PASS | 0.1 | riceplate-native.yml / native-layer-shell / Fail fast on SG5 external harness syntax |
| `shell-syntax` | PASS | 0.3 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [harness syntax checks] |
| `py-native-unit` | PASS | 1.6 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [Python unit tests] |
| `sg7-matrix-unit` | PASS | 0.5 | sg7-exact-main.yml / dossier / Verify SG7 exact-main collector unit tests |
| `release-contract` | PASS | 0.2 | release-candidate.yml / source-gate / Require matching version and documented hardware approval for stable 1.0 |
| `release-workflows-unit` | PASS | 0.2 | release-candidate.yml / source-gate / Require exact-source main CI for candidate and stable artifacts |
| `release-source-verify` | PASS | 3.7 | ci.yml / publish-ricebowl / Verify release source and package |
| `release-source-archive` | PASS | 3.7 | release-candidate.yml / source-gate / Produce source archive and checksum |
| `portal-unit` | PASS | 0.3 | wayland-portal-strict.yml / portal-unit / Test negative paths and validate shell / Python syntax |
| `session-unit` | FAIL | 46.3 | wayland-session.yml / session-smoke / Validate and test isolated session runtime |
| `ricespice-pulse` | PASS | 0.5 | wayland-session.yml / session-smoke / Validate and test isolated session runtime [PulseAudio smoke] |
| `rust-fmt` | FAIL | 5.9 | (none) -- local-only addition; no hosted workflow runs rustfmt. |
| `rust-test` | PASS | 149.7 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [cargo test] |
| `rust-clippy` | PASS | 90.2 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [cargo clippy] |
| `rust-build` | PASS | 285.3 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [release build and examples] |
| `rust-repro` | PASS | 269.4 | riceplate-native.yml / native-layer-shell / Verify same-source native ELF reproducibility from a fresh target |
| `pkg-build` | FAIL | 0.7 | sg6-cross-runner.yml / build / Independently compile, package and verify from exact committed source |
| `x11-gtk-unit` | PASS | 12.2 | ci.yml / test / Validate and test the suite [GTK unit suites under Xvfb] |
| `x11-luna-panel-capture` | PASS | 3.7 | ci.yml / test / Validate and test the suite [Luna Control Panel capture] |
| `x11-hub-creator-smoke` | PASS | 14.5 | ci.yml / test / Validate and test the suite [hub and Creator smoke] |
| `x11-shell-smoke` | PASS | 47.4 | ci.yml / test / Validate and test the suite [shell smoke tests] |
| `x11-gallery` | PASS | 132.2 | ci.yml / test / Validate and test the suite [screenshot gallery and compact-screen captures] |
| `components-tests` | PASS | 15.7 | ci.yml / test / Validate and test the suite [macmenu, macbar, control-center] |
| `pkg-preview-artifact` | PASS | 0.2 | riceplate-native.yml / native-layer-shell / Prepare native preview artifact with build provenance |
| `pkg-native-deb` | PASS | 11.5 | riceplate-native.yml / native-layer-shell / Build reproducible, removable native amd64 preview package |
| `pkg-session-deb` | PASS | 0.6 | riceplate-native.yml / native-layer-shell / Validate native login and both reproducible preview packages together |
| `pkg-core-desktop` | FAIL | 0.3 | riceplate-native.yml / native-layer-shell / Package complete standalone Wayland app and aggregate desktop |
| `pkg-verify-set` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Reject inconsistent or unsafe Wayland release packages |
| `pkg-clean-rebuild` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Rebuild all four packages from clean tracked source |
| `pkg-tamper` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Reject source-stamped but payload-tampered core package |
| `pkg-source-identity` | BLOCKED | 0.0 | riceplate-native.yml / attest-native-preview / Verify downloaded package and committed-source identity |
| `pkg-docker-install` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Install, reinstall and purge complete preview in disposable Ubuntu |
| `pkg-upgrade-rollback` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Upgrade all historical Debian components, inject failures and recover |
| `mint-compat` | BLOCKED | 0.0 | riceplate-native.yml / sg6-mint221-compat / Install and recover four exact-source packages in isolated Mint 22.1 |
| `creator-examples-validate` | PASS | 1.3 | riceplate-native.yml / native-layer-shell / Validate both declarative Creator examples |
| `creator-supervisor-e2e` | PASS | 3.0 | riceplate-native.yml / native-layer-shell / Prove Creator install and recovery through the real Wayland supervisor socket |
| `calendar-analyzer-unit` | PASS | 0.8 | riceplate-native.yml / native-layer-shell / Validate two-output calendar pixel analyzer |
| `menu-analyzer-unit` | PASS | 0.8 | riceplate-native.yml / native-layer-shell / Validate two-output menu pixel analyzer |
| `sg4-creator-gtk-input` | PASS | 4.5 | riceplate-native.yml / sg4-creator-gtk-input / Verify real Wayland Tab/Return reaches both GTK Creator templates |
| `sg1-sni` | PASS | 58.5 | riceplate-native.yml / native-layer-shell / Prove real SNI provider owner lifecycle on Chrome and XP Luna under labwc |
| `sg1-window-recovery` | PASS | 6.1 | riceplate-native.yml / native-layer-shell / Prove real SG1 window minimize/restore/close recovery on Chrome and XP Luna |
| `sg1-status` | PASS | 174.2 | riceplate-native.yml / native-layer-shell / Prove honest native status controls (Wi-Fi/volume/mute) under labwc |
| `mako-build` | PASS | 0.1 | riceplate-native.yml / native-layer-shell / Build source-locked real Mako 1.11 for SG3 only |
| `sg3-ricepop` | PASS | 291.9 | riceplate-native.yml / native-layer-shell / Prove native RicePop inbox against real Mako 1.11 under labwc |
| `sg1-interaction` | FAIL | 356.7 | riceplate-native.yml / native-layer-shell / Prove SG1 window/launcher/clock/SNI/failure-notice/desktop-file/output interaction negatives under labwc |
| `sg4-imported-rices` | PASS | 94.8 | riceplate-native.yml / native-layer-shell / Prove interactive pointer/keyboard/popup/error/AT-SPI behavior of both imported Creator rices (Heritage, Orbit) under labwc |
| `sg2-settings-gui` | PASS | 154.0 | riceplate-native.yml / native-layer-shell / Prove RiceSpice denied/busy/unavailable states on every settings page (real GTK under labwc, fake providers) |
| `sg4-creator-gui-roundtrip` | PASS | 188.0 | riceplate-native.yml / native-layer-shell / Prove the real GTK Creator export/import and install/apply/restore dialogs against a supervised session under labwc |
| `sg5-labwc-pin` | PASS | 0.1 | riceplate-native.yml / native-layer-shell / Build source-locked IME-capable labwc for SG5 only |
| `sg5-atspi` | PASS | 60.6 | riceplate-native.yml / native-layer-shell / Verify real input-method-v2 transactions and AT-SPI against native Run |
| `portal-smoke` | PASS | 1.4 | riceplate-native.yml / native-layer-shell / Validate portal screenshot and headless ScreenCast negotiation |
| `native-smoke` | PASS | 146.1 | riceplate-native.yml / native-layer-shell / Boot native Wayland layer surface |
| `shared-engine-smoke` | PASS | 23.9 | riceplate-native.yml / native-layer-shell / Prove shared Rice engine across three native compositor-confirmed live layouts |
| `sg7-resource-receipts` | PASS | 0.3 | riceplate-native.yml / native-layer-shell / Verify SG7 compositor resource growth receipts at exact source SHA |
| `windows-taskbar` | PASS | 9.2 | riceplate-native.yml / native-layer-shell / Prove live Wayland application taskbar lifecycle |
| `luna-show-desktop` | PASS | 4.8 | riceplate-native.yml / native-layer-shell / Prove XP Luna Show Desktop with real Wayland window and screenshot changes |
| `chrome-window-lifecycle` | PASS | 4.5 | riceplate-native.yml / native-layer-shell / Verify real Chrome-rice Wayland window lifecycle |
| `luna-autohide` | PASS | 4.4 | riceplate-native.yml / native-layer-shell / Prove real XP Luna Auto-hide and Start popup lifecycle |
| `xwayland-taskbar` | PASS | 5.0 | riceplate-native.yml / native-layer-shell / Prove legacy XWayland application uses native RicePlate taskbar |
| `clipboard` | PASS | 5.9 | riceplate-native.yml / native-layer-shell / Prove bidirectional Wayland and XWayland clipboard |
| `multioutput` | PASS | 22.0 | riceplate-native.yml / native-layer-shell / Prove two native outputs, secondary calendar/menu and hotplug |
| `creator-headless-render` | PASS | 1.7 | riceplate-native.yml / native-layer-shell / Render validated recipe in isolated Creator compositor |
| `creator-teardown` | PASS | 4.2 | riceplate-native.yml / native-layer-shell / Prove Creator teardown after real success and injected failures |
| `capture-validation` | PASS | 30.9 | riceplate-native.yml / native-layer-shell / Validate and record real multi-resolution captures |
| `luna-window-chrome` | PASS | 45.0 | riceplate-native.yml / native-layer-shell / Capture reversible Luna compositor window decorations |
| `luna-appearance` | PASS | 10.3 | (none) -- local-only addition (LX2); no hosted workflow runs it. |
| `luna-hotkeys` | PASS | 57.5 | riceplate-native.yml / native-layer-shell / Verify real XP Super+D/E/R shortcuts and native Run dialog |
| `luna-foundations` | PASS | 8.5 | (none) -- local-only addition (Lane B); no hosted workflow runs it. |
| `luna-balloons-lock` | PASS | 63.5 | (none) -- local-only addition (LX7); no hosted workflow runs it. |
| `luna-notification-card` | PASS | 101.3 | (none) -- local-only addition (roadmap section 9, item 13); no hosted workflow runs it. |
| `luna-real-clients` | PASS | 163.1 | (none) -- local-only addition (roadmap section 9, real-client evidence); no hosted workflow runs it. |
| `luna-power-dialog` | PASS | 94.3 | (none) -- local-only addition (LX3); no hosted workflow runs it. |
| `luna-close-windows` | PASS | 61.3 | (none) -- local-only addition (P0-4); no hosted workflow runs it. |
| `luna-start-menu` | PASS | 101.8 | (none) -- local-only addition (LX4); no hosted workflow runs it. |
| `luna-taskbar-menu` | PASS | 60.1 | (none) -- local-only addition (LX5 + LX6); no hosted workflow runs it. |
| `luna-task-preview` | PASS | 151.3 | (none) -- local-only addition (roadmap section 9, item 14); no hosted workflow runs it. |
| `luna-hidpi` | PASS | 79.2 | (none) -- local-only addition (P0-1); no hosted workflow runs it. |
| `luna-reference-frames` | PASS | 50.4 | (none) -- local-only addition (Meridian M0-1 / G-LUNA); no hosted workflow runs it. |
| `multi-bar` | PASS | 4.7 | (none) -- local-only addition (Meridian M1-4); no hosted workflow runs it. |
| `meridian-dock` | PASS | 23.8 | (none) -- local-only addition (Meridian M3-5); no hosted workflow runs it. |
| `meridian-menubar-menu` | PASS | 11.3 | (none) -- local-only addition (Meridian Sprint 2 S1.1); no hosted workflow runs it. |
| `meridian-dock-autohide` | PASS | 7.3 | (none) -- local-only addition (Meridian Sprint 2 S1.5); no hosted workflow runs it. |
| `meridian-dock-prefs` | PASS | 11.2 | (none) -- local-only addition (Meridian Sprint 2 S3); no hosted workflow runs it. |
| `meridian-desktop-drag` | PASS | 13.9 | (none) -- local-only addition (Meridian Sprint 2 S6); no hosted workflow runs it. |
| `meridian-menubar` | PASS | 15.8 | (none) -- local-only addition (Meridian M4-5); no hosted workflow runs it. |
| `meridian-windows` | PASS | 12.7 | (none) -- local-only addition (Meridian M5); no hosted workflow runs it. |
| `meridian-control-center` | PASS | 8.8 | (none) -- local-only addition (Meridian M6); no hosted workflow runs it. |
| `meridian-m7` | PASS | 9.3 | (none) -- local-only addition (Meridian M7); no hosted workflow runs it. |
| `meridian-m8` | PASS | 7.2 | (none) -- local-only addition (Meridian M8); no hosted workflow runs it. |
| `meridian-m10` | PASS | 10.7 | (none) -- local-only addition (Meridian M10); no hosted workflow runs it. |
| `luna-desktop-pointer` | PASS | 120.7 | (none) -- local-only addition; no hosted workflow runs it. |
| `luna-pin-launch` | PASS | 67.8 | (none) -- local-only addition; no hosted workflow runs it. |
| `luna-dnd` | PASS | 178.7 | (none) -- local-only addition; no hosted workflow runs it. |
| `waybar-recipe-css` | PASS | 34.6 | (none) -- local-only addition (XP Luna recovery fix); no hosted workflow runs it. |
| `creator-examples-render` | PASS | 47.9 | riceplate-native.yml / native-layer-shell / Render both Creator demonstrators at four real output geometries |
| `creator-composers-render` | PASS | 28.9 | riceplate-native.yml / native-layer-shell / Render two distinct Composer rices through native labwc |
| `creator-handoff-render` | FAIL | 14.7 | riceplate-native.yml / native-layer-shell / Render installed Creator drafts in real isolated Wayland compositors |
| `creator-gtk-wayland` | PASS | 3.7 | riceplate-native.yml / native-layer-shell / Test real Wayland GTK Creator keyboard focus for both Composer rices |
| `portal-pixman-repeat` | PASS | 2.8 | wayland-portal-strict.yml / portal-pixman-repeat / Repeat existing pixman acceptance and verify no runtime leftovers |
| `portal-crash-recovery` | PASS | 0.5 | wayland-portal-strict.yml / portal-pixman-repeat / Crash labwc before socket creation and verify runtime recovery |
| `portal-strict-frame` | PASS | 5.6 | wayland-portal-strict.yml / portal-strict-software-frame / Strict no-DRM ScreenCast from real wlroots SHM frames to GStreamer |
| `portal-gpu-frame` | BLOCKED | 0.0 | wayland-portal-strict.yml / portal-gpu-frame / Strict ScreenCast and real frame acceptance (fail closed) |
| `session-deb` | PASS | 2.4 | wayland-session.yml / session-smoke / Build non-installed login session package |
| `session-boot` | PASS | 44.0 | wayland-session.yml / session-smoke / Boot actual labwc and Waybar headlessly |
| `mako111-real` | PASS | 30.7 | wayland-session.yml / session-smoke / Verify real source-locked Mako 1.11 notification arrivals in labwc |
| `luna-settings-labwc` | PASS | 7.3 | wayland-session.yml / session-smoke / Capture real Luna GTK system UI under native labwc |

## Not passing
- `pkg-verify-set` BLOCKED: prerequisite step not PASS: pkg-core-desktop=FAIL
- `pkg-clean-rebuild` BLOCKED: prerequisite step not PASS: pkg-verify-set=BLOCKED
- `pkg-tamper` BLOCKED: prerequisite step not PASS: pkg-verify-set=BLOCKED
- `pkg-source-identity` BLOCKED: prerequisite step not PASS: pkg-verify-set=BLOCKED
- `pkg-docker-install` BLOCKED: prerequisite step not PASS: pkg-verify-set=BLOCKED
- `pkg-upgrade-rollback` BLOCKED: prerequisite step not PASS: pkg-verify-set=BLOCKED
- `mint-compat` BLOCKED: prerequisite step not PASS: pkg-verify-set=BLOCKED
- `portal-gpu-frame` BLOCKED: no DRM render node the CI user can open read-write (/dev/dri/renderD*; in an nspawn root add --bind=/dev/dri --property='DeviceAllow=char-drm rw')

Logs and SHA-256 of each log are in `receipt.json`; logs are local-only (`logs/` is git-ignored). Passing local CI is software evidence only: physical-device checks and hosted attestations remain separate.
