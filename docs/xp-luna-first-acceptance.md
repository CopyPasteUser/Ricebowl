# XP Luna Wayland — first large acceptance pass (opt-in)

**Purpose:** a repeatable, evidence-driven first **device** trial of the
experimental native RiceBowl/labwc desktop. This is **not** a 1.0 release
approval, nor proof that SG1–SG7 in issue #417 are complete. Keep XFCE/X11
installed and selectable. Never change the default login session implicitly.

## 0. Source and software baseline

Record the exact tested Git commit and the **local CI receipt** for that SHA
(`docs/evidence/local-ci/<sha12>/summary.md`, produced by
`scripts/local_ci.sh`; hosted GitHub Actions are not used, see
[de-integration-governance.md](de-integration-governance.md)). A receipt for a
different commit is not accepted. Note any step that is BLOCKED or FAIL.

From your normal XFCE session, without changing defaults:

```bash
ricebowl de check --json
# Optional, entirely separate preview:
ricebowl de start --nested --panel native --recipe xp-luna-columns
```

A nested test can exercise desktop interaction but **cannot** certify
display-manager login, lid/suspend, physical lock/unlock or a real GPU portal.
The native preflight accepts an owned Wayland socket **directly below**
`XDG_RUNTIME_DIR`, whether referenced by basename or absolute runtime path.
An absolute socket from another Wayland session is not proof of this login
and cannot authorize a screenshot evidence run.

## 1. Real session, only when ready

Use the **RiceBowl (Native Wayland Preview)** login-manager entry that is
documented in [WAYLAND_SESSION.md](../WAYLAND_SESSION.md). Keep the original
XFCE entry independently available, and save all open work before changing
sessions. Do not disable XFCE autologin or remove any packages during this
first pass.

In a terminal launched inside the native session:

```bash
ricebowl de acceptance --json
# From a source checkout whose commit you have recorded:
python3 scripts/qa_xp_luna_first_pass.py \
  --output "$HOME/ricebowl-xp-acceptance-01" --json
```

The private evidence folder **must not exist already**. Use a new absolute
path for subsequent runs. The second command creates a mode-0700 folder,
a mode-0600 JSON report, an exact current-session preflight and a same-UID
snapshot of labwc/RicePlate/Mako/Waybar/idle-lock RSS/PSS. No commands,
window titles, monitor serials or Wi-Fi credentials are collected. It does
**not** benchmark idle CPU, startup time or certify any device check.

To additionally retain a real screenshot for visual review, opt in explicitly:

```bash
python3 scripts/qa_xp_luna_first_pass.py \
  --output "$HOME/ricebowl-xp-acceptance-screen-01" --capture
```

The screenshot may include **private on-screen contents**. Its PNG remains
local, permission 0600, with size/hash receipt; inspect and redact it before
sharing. A failed screen capture is reported as failed, never as passed.
Without `--capture`, the tool does not invoke grim.

## 2. Manual acceptance matrix

The operator must perform these actual interactions and record **PASS**,
**FAIL**, **NOT RUN** or **N/A**, plus a short symptom, time, commit and
screenshot/log reference. Do not copy/paste commands with private data to
public issues. Neither automated CI nor a successful preflight may fill in
these results.

| Area | Actions on actual Mint/ThinkPad | Result |
| --- | --- | --- |
| Login and recovery | Greeter choice, repeated native login/logout, return to XFCE | NOT RUN |
| Start and search | Open/cancel, multiword app search, keyboard navigation, actual launch | NOT RUN |
| Luna Run | Ctrl+Alt+R, editing, Shift selection, Ctrl+A, Unicode insertion, failed executable, Escape | NOT RUN |
| Desktop files | Create folder, rename, Trash/restore, file manager/RiceField, denied/stale action | NOT RUN |
| Taskbar/windows | Native and XWayland application tasks, minimize/restore, Alt+Tab, Show Desktop | NOT RUN |
| Tray and controls | SNI context menu, Wi-Fi/volume unavailable and write/readback states | NOT RUN |
| Multi-display | Different scales, move shortcut, detach/reconnect, owner-local menu/calendar | NOT RUN |
| Input and accessibility | Physical keyboard, IME preedit+commit, Orca focus/text selection, mouse | NOT RUN |
| Portals/media | Clipboard, Flatpak file dialog consent/cancel, real PipeWire screen frames | NOT RUN |
| Power and lock | Swaylock, idle lock, lid suspend/resume, watcher crash fail-safe | NOT RUN |
| Resources | Cold startup, 10-min idle CPU/wakeups, settled PSS, repeated rice switching/leak trend | NOT RUN |
| Rollback | Logout and normal XFCE login with unchanged user configuration | NOT RUN |

**Stop criteria:** any unlock bypass, insecure session fallback, unsaved-file
loss, incorrect cross-display action target, input focus deadlock or failure
to return to XFCE. Preserve logs, reproduce safely, revert the changed
optional preview, and open a focused issue with the exact tested commit.
Never disable locking or weaken assertions to get a green result.

## 2b. Luna 1.0 hardware sign-off (P3-1..P3-7)

Owner-run on the ThinkPad X1 Yoga 2nd gen (Mint/Ubuntu 24.04, labwc 0.7.1,
SDDM). Fill one row per item: **PASS / FAIL / NOT RUN**, date, tested commit,
`ricebowl-wayland-app de check --json` output reference and `grim` frames.
Nothing is inferred from CI. Until every row is PASS the name is
"Luna 1.0 Release Candidate", never "Luna 1.0".

Per run, from a terminal inside the native session:

```bash
git -C ~/Ricebowl rev-parse HEAD
ricebowl-wayland-app de check --json > ~/luna-p3/check.json
grim ~/luna-p3/$(date +%Y%m%d-%H%M%S)-<item>.png
```

| WP | What to do on the device | Result | Date | Commit | Evidence |
| --- | --- | --- | --- | --- | --- |
| P3-1 Login | SDDM lists the session; first login reaches Luna; log off and on again keeps Luna; return to XFCE | PASS (owner-reported) | 2026-12-07 | `fa6de1e3` build | [check.json](evidence/luna-p3-20261207/check.json); no `grim` frame, see note below |
| P3-2 HiDPI | 2560×1440 at the chosen scale is sharp in shell and apps; external monitor at a different scale | NOT RUN | | | |
| P3-3 Input | German layout incl. AltGr (€, @, \|); TrackPoint and middle-button scroll; touchpad; touchscreen tap/long-press; pen | PASS (owner-reported) | 2026-12-07 | `fa6de1e3` build | [check.json](evidence/luna-p3-20261207/check.json); no `grim` frame, see note below |
| P3-4 Power | Suspend/resume, lid, power-key dialog, low-battery warning, idle lock/screen off, locker relaunch | NOT RUN | | | |
| P3-5 Connectivity | Wi-Fi join with password, re-auth and re-query; Bluetooth pairing and audio; output switching; USB stick safe removal; printer | NOT RUN | | | |
| P3-6 Apps | Firefox (deb and snap), LibreOffice, Thunar, a GTK4 app, a Qt app: theming and save prompt on log off | NOT RUN | | | |
| P3-7 Soak | 8 h use: PSS/CPU at idle, battery drain versus XFCE, no stuck popups | NOT RUN | | | |

**Observations reported by the owner on 7 December 2026** (P3-1 and P3-3 are row
results; every other row stays NOT RUN):

- Session works "quite well" in the native login; after log off and on it is still Luna.
  Choosing the Xfce session afterwards showed the desktop "as usual" (P3-1). Note: this
  profile already had a saved rice, so a login of a brand-new user was not observed.
- After switching to the shipped `xp-luna-columns` recipe, the Bluetooth tray icon is
  shown. Open for P3-5: pairing and audio. The service itself had been disabled on this
  machine (enabled 7 December at the owner's request).
- With the build of `fa6de1e3` the chosen scale 1.6 on the 2560×1440 panel survives
  log off and on (it did not before; fixed in `10802646`). At that scale the owner
  reports taskbar, Start menu, icons and application text as sharp. Open for P3-2:
  external monitor at a different scale.
- P3-3 input, owner: "everything works" for AltGr `€` `@` `|` on the German layout,
  TrackPoint with middle-button scrolling, touchpad, touchscreen tap on Start and long
  press on the desktop, and then confirmed the pen as well. This row rests on the owner's
  report on Linux Mint 22.1, kernel 6.8.0-155; no screen capture was filed (input
  behaviour, and the owner's desktop was not captured).
- P3-4 power, owner: lock with Super+L (also a wrong password), Stand By and resume, lid
  close and open, idle lock, and the Turn Off dialog from the power button all work. The
  button needs a press of about one second: shorter taps never reached Linux on this
  ThinkPad (the firmware power-button interrupt counter stayed 0), so no desktop sees
  them. Still open for P3-4: low-battery warning and locker relaunch.

Stop criteria are the ones in §2. A FAIL becomes a small, focused package in
[the roadmap](xp-luna-daily-driver-roadmap.md) with the commit that fixes it.

## 3. What actually counts as acceptance

- **Software:** native Rust/unit/Clippy and real compositor smoke, packaging
  rollback and exact-main CI all green on the same tested SHA, with links.
- **Device:** operator marks every relevant item above using real hardware,
  with date, distro/kernel, GPU/session/display conditions and evidence.
- **Release 1.0:** all shared software issue #417 gates and physical
  release sign-off in [RELEASE_1_0_GATES.md](../RELEASE_1_0_GATES.md) are met.
  The acceptance script *never* writes or approves sign-off JSON.

After this first pass, focus XP Luna fidelity on **observed** differences:
taskbar and Start proportions, native menu hierarchy, window interactions,
font sizing, icon composition and sound/animation polish. Keep upstream labwc
as compositor and all Linux services on their shared backends.
