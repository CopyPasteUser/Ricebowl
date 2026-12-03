# Local CI receipt for `91109b884ccc`

**INCOMPLETE** - every catalog step PASS on a clean exact checkout: `false`

- Commit: `91109b884cccaf2c5d1f9dfcc29dcf7a9a0cb043` (2026-12-03T06:17:14Z)
- Checkout clean at start: `True`; tracked files modified by the run: 0
- Result: 52 PASS, 11 FAIL, 28 BLOCKED, 0 SKIPPED
- Host: Ubuntu 24.04.5 LTS / kernel 6.18.65 #1-NixOS SMP PREEMPT_DYNAMIC @1795419406 (ran as `antigravity`, worker `host-a`)
- Started 2026-12-03T06:28:02+00:00, finished 2026-12-03T06:57:46+00:00
- Tools: cargo=cargo 1.88.0 (873a06493 2025-05-10); clippy=clippy 0.1.88 (6b00bc3880 2025-06-23); docker=Docker version 29.10.0, build fdd4b8e; dpkg_deb=Debian 'dpkg-deb' package archive backend version 1.22.6 (amd64).; gtk=GTK 3.24.41; labwc=labwc 0.7.1; mako=mako-notifier 1.8.0-2build2; python=Python 3.12.3; rustc=rustc 1.88.0 (6b00bc388 2025-06-23); rustfmt=rustfmt 1.8.0-stable (6b00bc3880 2025-06-23)

| Step | Status | Seconds | Mirrors (workflow / job / step) |
| --- | --- | ---: | --- |
| `py-compile` | PASS | 1.0 | ci.yml / test / Validate and test the suite [compileall] |
| `py-tests` | PASS | 229.2 | ci.yml / test / Validate and test the suite [unittest discover] |
| `native-syntax` | PASS | 0.1 | riceplate-native.yml / native-layer-shell / Fail fast on SG5 external harness syntax |
| `shell-syntax` | PASS | 0.5 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [harness syntax checks] |
| `py-native-unit` | PASS | 2.0 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [Python unit tests] |
| `sg7-matrix-unit` | PASS | 0.7 | sg7-exact-main.yml / dossier / Verify SG7 exact-main collector unit tests |
| `release-contract` | PASS | 0.3 | release-candidate.yml / source-gate / Require matching version and documented hardware approval for stable 1.0 |
| `release-workflows-unit` | PASS | 0.3 | release-candidate.yml / source-gate / Require exact-source main CI for candidate and stable artifacts |
| `release-source-verify` | PASS | 1.7 | ci.yml / publish-ricebowl / Verify release source and package |
| `release-source-archive` | PASS | 1.8 | release-candidate.yml / source-gate / Produce source archive and checksum |
| `portal-unit` | PASS | 0.4 | wayland-portal-strict.yml / portal-unit / Test negative paths and validate shell / Python syntax |
| `session-unit` | PASS | 32.6 | wayland-session.yml / session-smoke / Validate and test isolated session runtime |
| `ricespice-pulse` | BLOCKED | 0.0 | wayland-session.yml / session-smoke / Validate and test isolated session runtime [PulseAudio smoke] |
| `rust-fmt` | PASS | 1.7 | (none) -- local-only addition; no hosted workflow runs rustfmt. |
| `rust-test` | PASS | 150.3 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [cargo test] |
| `rust-clippy` | PASS | 91.8 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [cargo clippy] |
| `rust-build` | PASS | 277.4 | riceplate-native.yml / native-layer-shell / Build and test native RicePlate [release build and examples] |
| `rust-repro` | PASS | 268.4 | riceplate-native.yml / native-layer-shell / Verify same-source native ELF reproducibility from a fresh target |
| `pkg-build` | PASS | 14.8 | sg6-cross-runner.yml / build / Independently compile, package and verify from exact committed source |
| `x11-gtk-unit` | FAIL | 2.7 | ci.yml / test / Validate and test the suite [GTK unit suites under Xvfb] |
| `x11-luna-panel-capture` | PASS | 3.3 | ci.yml / test / Validate and test the suite [Luna Control Panel capture] |
| `x11-hub-creator-smoke` | PASS | 8.2 | ci.yml / test / Validate and test the suite [hub and Creator smoke] |
| `x11-shell-smoke` | FAIL | 1.8 | ci.yml / test / Validate and test the suite [shell smoke tests] |
| `x11-gallery` | BLOCKED | 0.0 | ci.yml / test / Validate and test the suite [screenshot gallery and compact-screen captures] |
| `components-tests` | FAIL | 15.3 | ci.yml / test / Validate and test the suite [macmenu, macbar, control-center] |
| `pkg-preview-artifact` | PASS | 0.2 | riceplate-native.yml / native-layer-shell / Prepare native preview artifact with build provenance |
| `pkg-native-deb` | PASS | 17.8 | riceplate-native.yml / native-layer-shell / Build reproducible, removable native amd64 preview package |
| `pkg-session-deb` | PASS | 0.5 | riceplate-native.yml / native-layer-shell / Validate native login and both reproducible preview packages together |
| `pkg-core-desktop` | PASS | 9.4 | riceplate-native.yml / native-layer-shell / Package complete standalone Wayland app and aggregate desktop |
| `pkg-verify-set` | PASS | 1.6 | riceplate-native.yml / native-layer-shell / Reject inconsistent or unsafe Wayland release packages |
| `pkg-clean-rebuild` | PASS | 14.8 | riceplate-native.yml / native-layer-shell / Rebuild all four packages from clean tracked source |
| `pkg-tamper` | PASS | 18.7 | riceplate-native.yml / native-layer-shell / Reject source-stamped but payload-tampered core package |
| `pkg-source-identity` | PASS | 0.3 | riceplate-native.yml / attest-native-preview / Verify downloaded package and committed-source identity |
| `pkg-docker-install` | FAIL | 126.8 | riceplate-native.yml / native-layer-shell / Install, reinstall and purge complete preview in disposable Ubuntu |
| `pkg-upgrade-rollback` | FAIL | 0.1 | riceplate-native.yml / native-layer-shell / Upgrade all historical Debian components, inject failures and recover |
| `mint-compat` | PASS | 82.7 | riceplate-native.yml / sg6-mint221-compat / Install and recover four exact-source packages in isolated Mint 22.1 |
| `creator-examples-validate` | PASS | 1.1 | riceplate-native.yml / native-layer-shell / Validate both declarative Creator examples |
| `creator-supervisor-e2e` | PASS | 2.8 | riceplate-native.yml / native-layer-shell / Prove Creator install and recovery through the real Wayland supervisor socket |
| `calendar-analyzer-unit` | PASS | 0.6 | riceplate-native.yml / native-layer-shell / Validate two-output calendar pixel analyzer |
| `menu-analyzer-unit` | PASS | 0.6 | riceplate-native.yml / native-layer-shell / Validate two-output menu pixel analyzer |
| `sg4-creator-gtk-input` | PASS | 3.0 | riceplate-native.yml / sg4-creator-gtk-input / Verify real Wayland Tab/Return reaches both GTK Creator templates |
| `sg1-sni` | PASS | 59.0 | riceplate-native.yml / native-layer-shell / Prove real SNI provider owner lifecycle on Chrome and XP Luna under labwc |
| `sg1-window-recovery` | PASS | 6.3 | riceplate-native.yml / native-layer-shell / Prove real SG1 window minimize/restore/close recovery on Chrome and XP Luna |
| `sg1-status` | FAIL | 11.3 | riceplate-native.yml / native-layer-shell / Prove honest native status controls (Wi-Fi/volume/mute) under labwc |
| `mako-build` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Build source-locked real Mako 1.11 for SG3 only |
| `sg3-ricepop` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Prove native RicePop inbox against real Mako 1.11 under labwc |
| `sg1-interaction` | BLOCKED | 0.3 | riceplate-native.yml / native-layer-shell / Prove SG1 window/launcher/clock/SNI/failure-notice/desktop-file/output interaction negatives under labwc |
| `sg4-imported-rices` | BLOCKED | 0.1 | riceplate-native.yml / native-layer-shell / Prove interactive pointer/keyboard/popup/error/AT-SPI behavior of both imported Creator rices (Heritage, Orbit) under labwc |
| `sg2-settings-gui` | BLOCKED | 0.1 | riceplate-native.yml / native-layer-shell / Prove RiceSpice denied/busy/unavailable states on every settings page (real GTK under labwc, fake providers) |
| `sg4-creator-gui-roundtrip` | BLOCKED | 0.1 | riceplate-native.yml / native-layer-shell / Prove the real GTK Creator export/import and install/apply/restore dialogs against a supervised session under labwc |
| `sg5-labwc-pin` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Build source-locked IME-capable labwc for SG5 only |
| `sg5-atspi` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Verify real input-method-v2 transactions and AT-SPI against native Run |
| `portal-smoke` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Validate portal screenshot and headless ScreenCast negotiation |
| `native-smoke` | FAIL | 66.4 | riceplate-native.yml / native-layer-shell / Boot native Wayland layer surface |
| `shared-engine-smoke` | PASS | 26.1 | riceplate-native.yml / native-layer-shell / Prove shared Rice engine across three native compositor-confirmed live layouts |
| `sg7-resource-receipts` | PASS | 0.4 | riceplate-native.yml / native-layer-shell / Verify SG7 compositor resource growth receipts at exact source SHA |
| `windows-taskbar` | PASS | 9.5 | riceplate-native.yml / native-layer-shell / Prove live Wayland application taskbar lifecycle |
| `luna-show-desktop` | PASS | 4.8 | riceplate-native.yml / native-layer-shell / Prove XP Luna Show Desktop with real Wayland window and screenshot changes |
| `chrome-window-lifecycle` | PASS | 4.3 | riceplate-native.yml / native-layer-shell / Verify real Chrome-rice Wayland window lifecycle |
| `luna-autohide` | FAIL | 4.4 | riceplate-native.yml / native-layer-shell / Prove real XP Luna Auto-hide and Start popup lifecycle |
| `xwayland-taskbar` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Prove legacy XWayland application uses native RicePlate taskbar |
| `clipboard` | FAIL | 0.1 | riceplate-native.yml / native-layer-shell / Prove bidirectional Wayland and XWayland clipboard |
| `multioutput` | PASS | 22.1 | riceplate-native.yml / native-layer-shell / Prove two native outputs, secondary calendar/menu and hotplug |
| `creator-headless-render` | PASS | 1.8 | riceplate-native.yml / native-layer-shell / Render validated recipe in isolated Creator compositor |
| `creator-teardown` | PASS | 4.4 | riceplate-native.yml / native-layer-shell / Prove Creator teardown after real success and injected failures |
| `capture-validation` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Validate and record real multi-resolution captures |
| `luna-window-chrome` | PASS | 45.7 | riceplate-native.yml / native-layer-shell / Capture reversible Luna compositor window decorations |
| `luna-appearance` | BLOCKED | 0.0 | (none) -- local-only addition (LX2); no hosted workflow runs it. |
| `luna-hotkeys` | BLOCKED | 0.0 | riceplate-native.yml / native-layer-shell / Verify real XP Super+D/E/R shortcuts and native Run dialog |
| `luna-foundations` | PASS | 8.3 | (none) -- local-only addition (Lane B); no hosted workflow runs it. |
| `luna-balloons-lock` | BLOCKED | 0.0 | (none) -- local-only addition (LX7); no hosted workflow runs it. |
| `luna-power-dialog` | BLOCKED | 0.0 | (none) -- local-only addition (LX3); no hosted workflow runs it. |
| `luna-close-windows` | BLOCKED | 0.0 | (none) -- local-only addition (P0-4); no hosted workflow runs it. |
| `luna-start-menu` | BLOCKED | 0.0 | (none) -- local-only addition (LX4); no hosted workflow runs it. |
| `luna-taskbar-menu` | BLOCKED | 0.0 | (none) -- local-only addition (LX5 + LX6); no hosted workflow runs it. |
| `luna-hidpi` | FAIL | 26.5 | (none) -- local-only addition (P0-1); no hosted workflow runs it. |
| `luna-desktop-pointer` | BLOCKED | 0.0 | (none) -- local-only addition; no hosted workflow runs it. |
| `luna-pin-launch` | BLOCKED | 0.0 | (none) -- local-only addition; no hosted workflow runs it. |
| `waybar-recipe-css` | BLOCKED | 0.0 | (none) -- local-only addition (XP Luna recovery fix); no hosted workflow runs it. |
| `creator-examples-render` | PASS | 42.2 | riceplate-native.yml / native-layer-shell / Render both Creator demonstrators at four real output geometries |
| `creator-composers-render` | PASS | 22.6 | riceplate-native.yml / native-layer-shell / Render two distinct Composer rices through native labwc |
| `creator-handoff-render` | PASS | 14.1 | riceplate-native.yml / native-layer-shell / Render installed Creator drafts in real isolated Wayland compositors |
| `creator-gtk-wayland` | PASS | 3.1 | riceplate-native.yml / native-layer-shell / Test real Wayland GTK Creator keyboard focus for both Composer rices |
| `portal-pixman-repeat` | BLOCKED | 0.0 | wayland-portal-strict.yml / portal-pixman-repeat / Repeat existing pixman acceptance and verify no runtime leftovers |
| `portal-crash-recovery` | BLOCKED | 0.0 | wayland-portal-strict.yml / portal-pixman-repeat / Crash labwc before socket creation and verify runtime recovery |
| `portal-strict-frame` | BLOCKED | 0.0 | wayland-portal-strict.yml / portal-strict-software-frame / Strict no-DRM ScreenCast from real wlroots SHM frames to GStreamer |
| `portal-gpu-frame` | BLOCKED | 0.0 | wayland-portal-strict.yml / portal-gpu-frame / Strict ScreenCast and real frame acceptance (fail closed) |
| `session-deb` | PASS | 2.4 | wayland-session.yml / session-smoke / Build non-installed login session package |
| `session-boot` | FAIL | 1.3 | wayland-session.yml / session-smoke / Boot actual labwc and Waybar headlessly |
| `mako111-real` | BLOCKED | 0.0 | wayland-session.yml / session-smoke / Verify real source-locked Mako 1.11 notification arrivals in labwc |
| `luna-settings-labwc` | PASS | 6.5 | wayland-session.yml / session-smoke / Capture real Luna GTK system UI under native labwc |

## Not passing
- `ricespice-pulse` BLOCKED: missing command: pulseaudio; missing command: pactl
- `x11-gallery` BLOCKED: missing command: thunar
- `mako-build` BLOCKED: missing command: meson; missing pkg-config package: pango; missing pkg-config package: cairo; missing pkg-config package: libsystemd; missing pkg-config package: wayland-protocols
- `sg3-ricepop` BLOCKED: prerequisite step not PASS: mako-build=BLOCKED
- `sg1-interaction` BLOCKED: step exited 77 (BLOCKED) without a stated reason
- `sg4-imported-rices` BLOCKED: step exited 77 (BLOCKED) without a stated reason
- `sg2-settings-gui` BLOCKED: step exited 77 (BLOCKED) without a stated reason
- `sg4-creator-gui-roundtrip` BLOCKED: step exited 77 (BLOCKED) without a stated reason
- `sg5-labwc-pin` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `sg5-atspi` BLOCKED: prerequisite step not PASS: sg5-labwc-pin=BLOCKED
- `portal-smoke` BLOCKED: missing command: pipewire; missing file: /usr/libexec/xdg-desktop-portal
- `xwayland-taskbar` BLOCKED: missing command: xterm
- `capture-validation` BLOCKED: prerequisite step not PASS: native-smoke=FAIL
- `luna-appearance` BLOCKED: missing command: dconf; missing file: /opt/labwc-sg5/labwc; missing file: /usr/share/icons/DMZ-White/cursors
- `luna-hotkeys` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-balloons-lock` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-power-dialog` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-close-windows` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-start-menu` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-taskbar-menu` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-desktop-pointer` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `luna-pin-launch` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `waybar-recipe-css` BLOCKED: missing file: /opt/labwc-sg5/labwc
- `portal-pixman-repeat` BLOCKED: missing command: pipewire; missing file: /usr/libexec/xdg-desktop-portal
- `portal-crash-recovery` BLOCKED: missing command: pipewire; missing file: /usr/libexec/xdg-desktop-portal
- `portal-strict-frame` BLOCKED: missing command: pipewire; missing file: /usr/libexec/xdg-desktop-portal; missing command: wireplumber; missing file: /usr/libexec/xdg-desktop-portal-generic
- `portal-gpu-frame` BLOCKED: missing command: pipewire; missing file: /usr/libexec/xdg-desktop-portal; no DRM render node (/dev/dri/renderD*)
- `mako111-real` BLOCKED: missing command: meson

Logs and SHA-256 of each log are in `receipt.json`; logs are local-only (`logs/` is git-ignored). Passing local CI is software evidence only: physical-device checks and hosted attestations remain separate.
