# Local CI receipt for `c89bf0cc0897`

**INCOMPLETE** - every catalog step PASS on a clean exact checkout: `false`

- Commit: `c89bf0cc089712bcb1ac562a5620491687c63d00` (2026-12-07T09:32:12+01:00)
- Checkout clean at start: `True`; tracked files modified by the run: 0
- Result: 3 PASS, 0 FAIL, 0 BLOCKED, 92 SKIPPED
- Host: Ubuntu 24.04 LTS / kernel 6.8.0-151-generic #151-Ubuntu SMP PREEMPT_DYNAMIC Wed Nov 11 01:28:36 UTC 2026 (ran as `rbdev`, worker `host-a`)
- Started 2026-12-07T08:54:57+00:00, finished 2026-12-07T09:09:04+00:00
- Tools: cargo=cargo 1.88.0 (873a06493 2025-05-10); clippy=clippy 0.1.88 (6b00bc3880 2025-06-23); dpkg_deb=Debian 'dpkg-deb' package archive backend version 1.22.6 (amd64).; gtk=GTK 3.24.41; labwc=labwc 0.7.1; labwc_sg5=labwc 0.7.2; mako=mako-notifier 1.8.0-2build2; mako_1_11=mako 1.11.0 source-locked 91c6b7998557; meson=1.3.2; python=Python 3.12.3; rustc=rustc 1.88.0 (6b00bc388 2025-06-23); rustfmt=rustfmt 1.8.0-stable (6b00bc3880 2025-06-23)

| Step | Status | Seconds | Mirrors (workflow / job / step) |
| --- | --- | ---: | --- |
| `py-compile` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [compileall] |
| `py-tests` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [unittest discover] |
| `native-syntax` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Fail fast on SG5 external harness syntax |
| `shell-syntax` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [harness syntax checks] |
| `py-native-unit` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [Python unit tests] |
| `sg7-matrix-unit` | SKIPPED | 0.0 | sg7-exact-main.yml / dossier / Verify SG7 exact-main collector unit tests |
| `release-contract` | SKIPPED | 0.0 | release-candidate.yml / source-gate / Require matching version and documented hardware approval for stable 1.0 |
| `release-workflows-unit` | SKIPPED | 0.0 | release-candidate.yml / source-gate / Require exact-source main CI for candidate and stable artifacts |
| `release-source-verify` | SKIPPED | 0.0 | ci.yml / publish-ricebowl / Verify release source and package |
| `release-source-archive` | SKIPPED | 0.0 | release-candidate.yml / source-gate / Produce source archive and checksum |
| `portal-unit` | SKIPPED | 0.0 | wayland-portal-strict.yml / portal-unit / Test negative paths and validate shell / Python syntax |
| `session-unit` | SKIPPED | 0.0 | wayland-session.yml / session-smoke / Validate and test isolated session runtime |
| `ricespice-pulse` | SKIPPED | 0.0 | wayland-session.yml / session-smoke / Validate and test isolated session runtime [PulseAudio smoke] |
| `rust-fmt` | SKIPPED | 0.0 | (none) -- local-only addition; no hosted workflow runs rustfmt. |
| `rust-test` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [cargo test] |
| `rust-clippy` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [cargo clippy] |
| `rust-build` (auto) | PASS | 167.7 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [release build and examples] |
| `rust-repro` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Verify same-source native ELF reproducibility from a fresh target |
| `pkg-build` | SKIPPED | 0.0 | sg6-cross-runner.yml / build / Independently compile, package and verify from exact committed source |
| `x11-gtk-unit` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [GTK unit suites under Xvfb] |
| `x11-luna-panel-capture` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [Luna Control Panel capture] |
| `x11-hub-creator-smoke` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [hub and Creator smoke] |
| `x11-shell-smoke` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [shell smoke tests] |
| `x11-gallery` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [screenshot gallery and compact-screen captures] |
| `components-tests` | SKIPPED | 0.0 | ci.yml / test / Validate and test the suite [macmenu, macbar, control-center] |
| `pkg-preview-artifact` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prepare native preview artifact with build provenance |
| `pkg-native-deb` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build reproducible, removable native amd64 preview package |
| `pkg-session-deb` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Validate native login and both reproducible preview packages together |
| `pkg-core-desktop` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Package complete standalone Wayland app and aggregate desktop |
| `pkg-verify-set` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Reject inconsistent or unsafe Wayland release packages |
| `pkg-clean-rebuild` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Rebuild all four packages from clean tracked source |
| `pkg-tamper` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Reject source-stamped but payload-tampered core package |
| `pkg-source-identity` | SKIPPED | 0.0 | riceplate-native.yml / attest-native-preview / Verify downloaded package and committed-source identity |
| `pkg-docker-install` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Install, reinstall and purge complete preview in disposable Ubuntu |
| `pkg-upgrade-rollback` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Upgrade all historical Debian components, inject failures and recover |
| `mint-compat` | SKIPPED | 0.0 | riceplate-native.yml / sg6-mint221-compat / Install and recover four exact-source packages in isolated Mint 22.1 |
| `creator-examples-validate` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Validate both declarative Creator examples |
| `creator-supervisor-e2e` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove Creator install and recovery through the real Wayland supervisor socket |
| `calendar-analyzer-unit` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Validate two-output calendar pixel analyzer |
| `menu-analyzer-unit` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Validate two-output menu pixel analyzer |
| `sg4-creator-gtk-input` | SKIPPED | 0.0 | riceplate-native.yml / sg4-creator-gtk-input / Verify real Wayland Tab/Return reaches both GTK Creator templates |
| `sg1-sni` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove real SNI provider owner lifecycle on Chrome and XP Luna under labwc |
| `sg1-window-recovery` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove real SG1 window minimize/restore/close recovery on Chrome and XP Luna |
| `sg1-status` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove honest native status controls (Wi-Fi/volume/mute) under labwc |
| `mako-build` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build source-locked real Mako 1.11 for SG3 only |
| `sg3-ricepop` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove native RicePop inbox against real Mako 1.11 under labwc |
| `sg1-interaction` | PASS | 576.0 | riceplate-native.yml / native-layer-shell / Prove SG1 window/launcher/clock/SNI/failure-notice/desktop-file/output interaction negatives under labwc |
| `sg4-imported-rices` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove interactive pointer/keyboard/popup/error/AT-SPI behavior of both imported Creator rices (Heritage, Orbit) under labwc |
| `sg2-settings-gui` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove RiceSpice denied/busy/unavailable states on every settings page (real GTK under labwc, fake providers) |
| `sg4-creator-gui-roundtrip` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove the real GTK Creator export/import and install/apply/restore dialogs against a supervised session under labwc |
| `sg5-labwc-pin` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Build source-locked IME-capable labwc for SG5 only |
| `sg5-atspi` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Verify real input-method-v2 transactions and AT-SPI against native Run |
| `portal-smoke` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Validate portal screenshot and headless ScreenCast negotiation |
| `native-smoke` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Boot native Wayland layer surface |
| `shared-engine-smoke` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove shared Rice engine across three native compositor-confirmed live layouts |
| `sg7-resource-receipts` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Verify SG7 compositor resource growth receipts at exact source SHA |
| `windows-taskbar` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove live Wayland application taskbar lifecycle |
| `luna-show-desktop` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove XP Luna Show Desktop with real Wayland window and screenshot changes |
| `chrome-window-lifecycle` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Verify real Chrome-rice Wayland window lifecycle |
| `luna-autohide` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove real XP Luna Auto-hide and Start popup lifecycle |
| `xwayland-taskbar` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove legacy XWayland application uses native RicePlate taskbar |
| `clipboard` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove bidirectional Wayland and XWayland clipboard |
| `multioutput` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove two native outputs, secondary calendar/menu and hotplug |
| `creator-headless-render` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Render validated recipe in isolated Creator compositor |
| `creator-teardown` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Prove Creator teardown after real success and injected failures |
| `capture-validation` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Validate and record real multi-resolution captures |
| `luna-window-chrome` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Capture reversible Luna compositor window decorations |
| `luna-appearance` | SKIPPED | 0.0 | (none) -- local-only addition (LX2); no hosted workflow runs it. |
| `luna-hotkeys` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Verify real XP Super+D/E/R shortcuts and native Run dialog |
| `luna-foundations` | SKIPPED | 0.0 | (none) -- local-only addition (Lane B); no hosted workflow runs it. |
| `luna-balloons-lock` | SKIPPED | 0.0 | (none) -- local-only addition (LX7); no hosted workflow runs it. |
| `luna-notification-card` | SKIPPED | 0.0 | (none) -- local-only addition (roadmap section 9, item 13); no hosted workflow runs it. |
| `luna-real-clients` | SKIPPED | 0.0 | (none) -- local-only addition (roadmap section 9, real-client evidence); no hosted workflow runs it. |
| `luna-power-dialog` | SKIPPED | 0.0 | (none) -- local-only addition (LX3); no hosted workflow runs it. |
| `luna-close-windows` | SKIPPED | 0.0 | (none) -- local-only addition (P0-4); no hosted workflow runs it. |
| `luna-start-menu` | PASS | 101.9 | (none) -- local-only addition (LX4); no hosted workflow runs it. |
| `luna-taskbar-menu` | SKIPPED | 0.0 | (none) -- local-only addition (LX5 + LX6); no hosted workflow runs it. |
| `luna-task-preview` | SKIPPED | 0.0 | (none) -- local-only addition (roadmap section 9, item 14); no hosted workflow runs it. |
| `luna-hidpi` | SKIPPED | 0.0 | (none) -- local-only addition (P0-1); no hosted workflow runs it. |
| `luna-desktop-pointer` | SKIPPED | 0.0 | (none) -- local-only addition; no hosted workflow runs it. |
| `luna-pin-launch` | SKIPPED | 0.0 | (none) -- local-only addition; no hosted workflow runs it. |
| `luna-dnd` | SKIPPED | 0.0 | (none) -- local-only addition; no hosted workflow runs it. |
| `waybar-recipe-css` | SKIPPED | 0.0 | (none) -- local-only addition (XP Luna recovery fix); no hosted workflow runs it. |
| `creator-examples-render` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Render both Creator demonstrators at four real output geometries |
| `creator-composers-render` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Render two distinct Composer rices through native labwc |
| `creator-handoff-render` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Render installed Creator drafts in real isolated Wayland compositors |
| `creator-gtk-wayland` | SKIPPED | 0.0 | riceplate-native.yml / native-layer-shell / Test real Wayland GTK Creator keyboard focus for both Composer rices |
| `portal-pixman-repeat` | SKIPPED | 0.0 | wayland-portal-strict.yml / portal-pixman-repeat / Repeat existing pixman acceptance and verify no runtime leftovers |
| `portal-crash-recovery` | SKIPPED | 0.0 | wayland-portal-strict.yml / portal-pixman-repeat / Crash labwc before socket creation and verify runtime recovery |
| `portal-strict-frame` | SKIPPED | 0.0 | wayland-portal-strict.yml / portal-strict-software-frame / Strict no-DRM ScreenCast from real wlroots SHM frames to GStreamer |
| `portal-gpu-frame` | SKIPPED | 0.0 | wayland-portal-strict.yml / portal-gpu-frame / Strict ScreenCast and real frame acceptance (fail closed) |
| `session-deb` | SKIPPED | 0.0 | wayland-session.yml / session-smoke / Build non-installed login session package |
| `session-boot` | SKIPPED | 0.0 | wayland-session.yml / session-smoke / Boot actual labwc and Waybar headlessly |
| `mako111-real` | SKIPPED | 0.0 | wayland-session.yml / session-smoke / Verify real source-locked Mako 1.11 notification arrivals in labwc |
| `luna-settings-labwc` | SKIPPED | 0.0 | wayland-session.yml / session-smoke / Capture real Luna GTK system UI under native labwc |

## Not passing
- `py-compile` SKIPPED: not selected by --steps
- `py-tests` SKIPPED: not selected by --steps
- `native-syntax` SKIPPED: not selected by --steps
- `shell-syntax` SKIPPED: not selected by --steps
- `py-native-unit` SKIPPED: not selected by --steps
- `sg7-matrix-unit` SKIPPED: not selected by --steps
- `release-contract` SKIPPED: not selected by --steps
- `release-workflows-unit` SKIPPED: not selected by --steps
- `release-source-verify` SKIPPED: not selected by --steps
- `release-source-archive` SKIPPED: not selected by --steps
- `portal-unit` SKIPPED: not selected by --steps
- `session-unit` SKIPPED: not selected by --steps
- `ricespice-pulse` SKIPPED: not selected by --steps
- `rust-fmt` SKIPPED: not selected by --steps
- `rust-test` SKIPPED: not selected by --steps
- `rust-clippy` SKIPPED: not selected by --steps
- `rust-repro` SKIPPED: not selected by --steps
- `pkg-build` SKIPPED: not selected by --steps
- `x11-gtk-unit` SKIPPED: not selected by --steps
- `x11-luna-panel-capture` SKIPPED: not selected by --steps
- `x11-hub-creator-smoke` SKIPPED: not selected by --steps
- `x11-shell-smoke` SKIPPED: not selected by --steps
- `x11-gallery` SKIPPED: not selected by --steps
- `components-tests` SKIPPED: not selected by --steps
- `pkg-preview-artifact` SKIPPED: not selected by --steps
- `pkg-native-deb` SKIPPED: not selected by --steps
- `pkg-session-deb` SKIPPED: not selected by --steps
- `pkg-core-desktop` SKIPPED: not selected by --steps
- `pkg-verify-set` SKIPPED: not selected by --steps
- `pkg-clean-rebuild` SKIPPED: not selected by --steps
- `pkg-tamper` SKIPPED: not selected by --steps
- `pkg-source-identity` SKIPPED: not selected by --steps
- `pkg-docker-install` SKIPPED: not selected by --steps
- `pkg-upgrade-rollback` SKIPPED: not selected by --steps
- `mint-compat` SKIPPED: not selected by --steps
- `creator-examples-validate` SKIPPED: not selected by --steps
- `creator-supervisor-e2e` SKIPPED: not selected by --steps
- `calendar-analyzer-unit` SKIPPED: not selected by --steps
- `menu-analyzer-unit` SKIPPED: not selected by --steps
- `sg4-creator-gtk-input` SKIPPED: not selected by --steps
- `sg1-sni` SKIPPED: not selected by --steps
- `sg1-window-recovery` SKIPPED: not selected by --steps
- `sg1-status` SKIPPED: not selected by --steps
- `mako-build` SKIPPED: not selected by --steps
- `sg3-ricepop` SKIPPED: not selected by --steps
- `sg4-imported-rices` SKIPPED: not selected by --steps
- `sg2-settings-gui` SKIPPED: not selected by --steps
- `sg4-creator-gui-roundtrip` SKIPPED: not selected by --steps
- `sg5-labwc-pin` SKIPPED: not selected by --steps
- `sg5-atspi` SKIPPED: not selected by --steps
- `portal-smoke` SKIPPED: not selected by --steps
- `native-smoke` SKIPPED: not selected by --steps
- `shared-engine-smoke` SKIPPED: not selected by --steps
- `sg7-resource-receipts` SKIPPED: not selected by --steps
- `windows-taskbar` SKIPPED: not selected by --steps
- `luna-show-desktop` SKIPPED: not selected by --steps
- `chrome-window-lifecycle` SKIPPED: not selected by --steps
- `luna-autohide` SKIPPED: not selected by --steps
- `xwayland-taskbar` SKIPPED: not selected by --steps
- `clipboard` SKIPPED: not selected by --steps
- `multioutput` SKIPPED: not selected by --steps
- `creator-headless-render` SKIPPED: not selected by --steps
- `creator-teardown` SKIPPED: not selected by --steps
- `capture-validation` SKIPPED: not selected by --steps
- `luna-window-chrome` SKIPPED: not selected by --steps
- `luna-appearance` SKIPPED: not selected by --steps
- `luna-hotkeys` SKIPPED: not selected by --steps
- `luna-foundations` SKIPPED: not selected by --steps
- `luna-balloons-lock` SKIPPED: not selected by --steps
- `luna-notification-card` SKIPPED: not selected by --steps
- `luna-real-clients` SKIPPED: not selected by --steps
- `luna-power-dialog` SKIPPED: not selected by --steps
- `luna-close-windows` SKIPPED: not selected by --steps
- `luna-taskbar-menu` SKIPPED: not selected by --steps
- `luna-task-preview` SKIPPED: not selected by --steps
- `luna-hidpi` SKIPPED: not selected by --steps
- `luna-desktop-pointer` SKIPPED: not selected by --steps
- `luna-pin-launch` SKIPPED: not selected by --steps
- `luna-dnd` SKIPPED: not selected by --steps
- `waybar-recipe-css` SKIPPED: not selected by --steps
- `creator-examples-render` SKIPPED: not selected by --steps
- `creator-composers-render` SKIPPED: not selected by --steps
- `creator-handoff-render` SKIPPED: not selected by --steps
- `creator-gtk-wayland` SKIPPED: not selected by --steps
- `portal-pixman-repeat` SKIPPED: not selected by --steps
- `portal-crash-recovery` SKIPPED: not selected by --steps
- `portal-strict-frame` SKIPPED: not selected by --steps
- `portal-gpu-frame` SKIPPED: not selected by --steps
- `session-deb` SKIPPED: not selected by --steps
- `session-boot` SKIPPED: not selected by --steps
- `mako111-real` SKIPPED: not selected by --steps
- `luna-settings-labwc` SKIPPED: not selected by --steps

Logs and SHA-256 of each log are in `receipt.json`; logs are local-only (`logs/` is git-ignored). Passing local CI is software evidence only: physical-device checks and hosted attestations remain separate.
