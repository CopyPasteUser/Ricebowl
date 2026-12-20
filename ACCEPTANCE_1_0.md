> **Historical document.** It describes the XFCE/X11 RiceBowl that was removed in commit `45cda0d0` (Python package `macrice`, now `ricebowl`). Its `install.sh`, `macrice …` commands and XFCE workflows no longer exist. For the current Wayland/labwc desktop see [README.md](README.md), [WAYLAND.md](WAYLAND.md) and [ROADMAP.md](ROADMAP.md).

# RiceBowl 1.0 release acceptance · owner-run test sheet

**Release hold:** Virtual tests are useful, but a stable 1.0 cannot be declared
until the owner runs the hardware gates below on Linux Mint XFCE/X11. The
macOS Aurora implementation is frozen; no Aurora redesign is part of this pass.

## 1. Safe environment and recovery preflight

On the intended laptop, in a normal user terminal (never `sudo`):

```bash
echo "${XDG_CURRENT_DESKTOP:-unknown} / ${XDG_SESSION_TYPE:-unknown} / ${DISPLAY:-no-display}"
macrice doctor
macrice doctor --json
macrice performance report --samples 5 --json
macrice update check --refresh
```

Expected: XFCE/X11 and managed launchers healthy. An absent Bluetooth device,
`powerprofilesctl` or Plank is optional; note it rather than pretending it
exists. A warning about a missing shortcut recovery file is expected *before*
the first managed session. The doctor never changes settings or prints SSIDs,
private shortcut commands or passwords. Save only redacted diagnostics.

**Recoverability:** Before updating, verify the existing RiceBowl Recovery
page lists snapshots; keep copies of personal XFCE keyboard bindings and
wallpaper selections. `macrice update apply --yes` is a *manual* fast-forward
update from official `origin/main`, with staged install and best-effort rollback
to the previous archived bundle. It rejects dirty/divergent checkouts. It is
not a signed release verifier and cannot guarantee atomic rollback of every
external component. If it reports a failed automatic reinstall, stop; inspect
`~/.local/share/macrice-versions` before touching anything else.

**Hub update path:** Click the sidebar **Check for updates** button, inspect the
reported official revision and commit count, confirm **Install update…**, then
restart the Hub. Canceling must not apply changes. Repeat with no update,
unreachable GitHub, a dirty checkout and a simulated failing install; all
errors must preserve the current working desktop and report failure.

## 2. Seven-rice session matrix

Test every transition in order: **XP Luna → Windows 7 → Windows 10 → ChromeOS
→ Windows 98 SE → Frutiger Aero → macOS Aurora → stock XFCE**. Then reverse
the order and repeat once after logout/login.

For each rice, record pass/fail for:

- Exactly one taskbar and launcher is active; no ghost MacBar or duplicate
  XFCE panel remains; Plank is present only where configured.
- Super toggles the launcher twice; Right Ctrl opens the correct native
  controls. App launch, window focus, pin/unpin and close all still work.
- Mouse clicks, keyboard navigation, popup edges, date/status and deep settings
  stay visible at **1024×768** and the laptop's native resolution.
- Open the rice-owned Settings/Control Panel, drag its caption or native frame,
  Alt-Tab to another app, return via taskbar, resize and close it. Nothing
  should auto-hide on focus change, obscure other apps as always-on-top, or
  reset its position on ordinary reopening. Do not claim generic file drops
  work yet; follow the [cross-rice DnD contract](ROADMAP.md).
- Switching back to stock XFCE restores its panel, original shortcuts and
  editable personal settings; user-owned Plank autostart is intact.

**Failure drill:** In a disposable session, simulate a shell that fails to
launch (or use a legitimately failing dependency) and confirm that the stock
XFCE panel and shortcuts are recovered. Never kill arbitrary system processes
to manufacture the failure.

## 3. Device controls (Frutiger P0 and cross-rice)

| Probe | Acceptance condition |
| --- | --- |
| Wi-Fi | Visible SSIDs and signal are real; saved connect/disconnect works, password entry uses a masked single-use field, a wrong password yields an error, enterprise Wi-Fi defers to the system editor, and radio-off requires confirmation. |
| Bluetooth | The nine-second on-demand BlueZ scan in the flyout **and full Aqua Settings window** discovers real nearby devices, releases its session on finish or window close and does not interfere with other discovery clients. Pairing uses the registered BlueZ default agent for PIN/confirmation (or fails honestly); verify actual paired/connected state, radio-off confirmation, and missing-agent behavior on the laptop. |
| Sound | Output volume, mute and device switching are verified after write; missing audio backend explains itself. |
| Power/display | Real battery, brightness and supported profiles; Aqua reads genuine X11 monitor geometry/modes and offers an explicit one-output resolution/position trial. Confirm within 18 seconds to keep; **test unconfirmed rollback after hiding/crashing the GUI**, failed modes, HDMI removal, multi-monitor ordering and suspend/resume on Mint. Full transactions/rotation remain XFCE-owned until independently verified. |
| Notifications | XFCE remains the daemon; native history and Do Not Disturb update honestly; no duplicate notification process. |
| Calendar | Aqua clock opens a real local GTK calendar; selecting today works, without network/calendar-sync claims. |
| USB/files/media | Aqua uses real Gio mounts with confirmed unmount and session MPRIS controls. Try copy-only URI drops onto existing XP/Win7/Aqua folder buttons and the Win98 Desktop inspector: confirm, cancel, name collision, permissions, same-file, selection limit, cross-volume copy, background completion and unchanged-copy undo. Test busy-device errors, missing media players and hotplug. **Full file manager DnD/Aqua renderer is postponed until riceExplorer 1.0; physical acceptance remains open.** |

## 4. Performance and stability

At a settled idle desktop and after opening/closing each native menu, capture:

```bash
macrice performance report --samples 7 --json
```

The report returns per-process **proportional set size (PSS)** in KiB, CPU as
percentage of one CPU core, and thread count; unavailable counters remain
`null`. Record cold-start latency, settled CPU, seven-rice PSS and battery
impact **on the physical ThinkPad** and compare before/after revisions. Do not
invent an absolute memory budget without baseline measurements. Repeat after
HDMI hotplug and suspend/resume. Check for growing process counts, leftover
shell instances, unresponsive controls and stale popovers.

## 5. Gate decision

- **Automated:** complete Python suite, native GTK/X11 constructor and small-
  screen captures, per-rice process-switch simulations, and updater rollback
  security contracts all pass in a single release candidate.
- **Hardware:** all applicable physical Mint/XFCE checks above pass. Unsupported
  optional hardware is explicitly *N/A*, never silently marked passing.
- **Release hygiene:** README, changelog, screenshots/manifest from **the same
  revision**, package checksum, and an explicitly chosen version/tag are ready.
- **Known gaps:** any incomplete Frutiger P0 feature (full Bluetooth discovery,
  advanced monitor layout, riceExplorer Aqua integration) must be completed or
  deliberately scoped *out* before naming the build 1.0.

Until the matrix is signed off, the correct status is **development snapshot,
not stable RiceBowl 1.0**.
