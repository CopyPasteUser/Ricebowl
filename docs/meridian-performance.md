# Meridian Performance Measurements (Phase M10)

All numbers below are **real measured values** recorded on 2026-12-09 with
`scripts/measure_luna_perf.py --backend headless --no-interaction --runs 2 --settle 4 --window 12`
in isolated disposable sessions (`WLR_BACKENDS=headless`, `WLR_RENDERER=pixman`,
private `HOME` and `XDG_RUNTIME_DIR`). Raw JSON evidence:

- `docs/evidence/meridian-2026-12-08/perf-luna.json` (`xp-luna-columns`)
- `docs/evidence/meridian-2026-12-08/perf-meridian.json` (`meridian`)

> **Important scope limit:** These are **headless pixman software-renderer**
> measurements, not bare-metal laptop DRM/GPU numbers. They do not measure
> battery drain, real-display scanout, or PipeWire/Wi-Fi hardware traffic.

## Summary (2-run medians, headless pixman)

| Metric | XP Luna (`xp-luna-columns`) | Meridian (`meridian`) |
| --- | ---: | ---: |
| `labwc` Wayland socket ready | `0.509 s` (`0.389–0.628`) | `0.515 s` (`0.366–0.663`) |
| `riceplate-native` IPC socket ready | `1.781 s` (`1.703–1.858`) | `2.138 s` (`1.981–2.295`) |
| First painted bar frame (`grim`) | `1.867 s` (`1.793–1.941`) | `0.927 s` (`0.723–1.131`) |
| **Session idle CPU** (% of 1 core, `schedstat`) | **`0.163 %`** (`0.119–0.207`) | **`0.047 %`** (`0.024–0.069`) |
| **`riceplate-native` idle CPU** (% of 1 core) | `0.116 %` (`0.083–0.149`) | `0.054 %` (`0.049–0.059`) |
| **Session idle wakeups/s** (voluntary ctx switches) | `3.04 /s` (`2.16–3.92`) | `2.66 /s` (`2.62–2.70`) |
| **`riceplate-native` idle wakeups/s** | **`1.36 /s`** (`0.96–1.76`) | **`0.99 /s`** (`0.95–1.03`) |
| **Session total settled PSS** | `59,454 KiB` (~58.1 MiB) | `97,131 KiB` (~94.9 MiB) |
| **`riceplate-native` settled PSS** | `12,240 KiB` (~12.0 MiB) | `26,700 KiB` (~26.1 MiB) |

## Notes on the measured differences

1. **Zero idle animation timers:** `riceplate-native` under Meridian measured
   `0.99 wakeups/s` and `0.054 %` of one CPU core at rest (matching the 1 Hz
   clock tick; no background dock/magnification/blur polling timer).
2. **PSS difference (+36.8 MiB total session, +14.1 MiB in `riceplate-native`):**
   - Meridian loads `Inter` font faces, high-resolution Dock squircle icons, and
     the two layer bars (top menu bar + floating bottom dock), accounting for
     `26.1 MiB` vs `12.0 MiB` PSS in `riceplate-native`.
   - Meridian queries the XDG Desktop Portal (`org.freedesktop.appearance
     color-scheme`) for live light/dark switching, which D-Bus-activates
     `xdg-desktop-portal` (`~14.5 MiB` PSS) and `xdg-document-portal` /
     `xdg-permission-store` (`~1.6 MiB`) inside the disposable session.
   - `labwc` measured `22.4 MiB` vs `16.8 MiB` PSS with Meridian's two-bar
     surfaces and theme assets.
3. **First painted bar frame:** Meridian's top menu bar painted at `0.927 s`
   median (before the desktop IPC socket finished initial icon scan at
   `2.138 s`); XP Luna's bottom taskbar painted at `1.867 s` median.

## Session RAM work (2026-12-14)

Owner target: under 300 MB for the session **plus** system services on the
X1 Yoga. All numbers are PSS (`/proc/PID/smaps_rollup`), measured in isolated
disposable sessions (`WLR_BACKENDS=headless`, `WLR_RENDERER=pixman`, private
`HOME`, `XDG_RUNTIME_DIR` and `dbus-run-session`), unless marked *live*
(read-only observation of the owner's running session). Headless numbers are
not laptop DRM/GPU numbers.

### Supervisor and wallpaper (commit `ddad8d1f`)

`scripts/measure_luna_perf.py --backend headless --session full
--no-interaction --runs 3 --settle 4 --window 12 --recipe meridian`, old and
new tree back to back after a warm-up run. Evidence:
`docs/evidence/meridian-ram-20261214/supervisor-perf-{before,after}.json`.

| Metric (3 runs) | Before | After |
| --- | ---: | ---: |
| Session total settled PSS, median | `99,318 KiB` | `91,182 KiB` |
| Session total, per run | `102,222 / 99,318 / 92,820` | `87,437 / 91,182 / 91,467` |
| Supervisor (`python3 … de shell`) PSS, median | `25,040 KiB` | `19,797 KiB` |
| Teardown without leftover processes | 3/3 | 3/3 |

- The display-trial check no longer imports the Settings module into the
  resident supervisor when the automatic trial is disabled (`+17.6 MiB` PSS
  in-process, measured with an import probe).
- The wallpaper tint is sampled in a short-lived child process, so the image
  decode (`2.7 MiB` PSS / `7.5 MiB` RSS) never stays in the supervisor heap.
- `swaybg` runs with `MALLOC_MMAP_THRESHOLD_=131072`. At 2560x1440 after a
  scale and rotation change it kept a freed 14.4 MiB image in its heap:
  `15.6 MiB` PSS before, `1.4 MiB` after (single run per variant; the live
  `swaybg` showed the same 14.4 MiB heap).

### Xwayland only on demand (Meridian)

Meridian sessions export `MOZ_ENABLE_WAYLAND=1` and `MOZ_DBUS_REMOTE=1`, and a
Meridian full login starts its own AT-SPI registry in Wayland mode (see
`session_services.wayland_accessibility_registry`). Cause, verified in the
at-spi2-core 2.52 sources and on the live system: `at-spi2-registryd` opens
`$DISPLAY` whenever `WAYLAND_DISPLAY` is unset, and the accessibility bus
launcher is a long-lived user service started by an earlier X11 login, so the
registry it activated had `DISPLAY=:0` without `WAYLAND_DISPLAY` and kept
Xwayland running for the whole login.

Isolated full Meridian login that reproduces this (bus launcher activated
with `DISPLAY` set and no `WAYLAND_DISPLAY`), a GTK 3 Wayland client, then
`xdpyinfo` as an X11 client; 3 runs per tree:

| Check | Before | After |
| --- | --- | --- |
| Xwayland 12 s after Wayland-only clients | running, `24,153 / 24,193 / 24,227 KiB` PSS | not started |
| X11 client on demand (`xdpyinfo`) | works | works (Xwayland starts lazily) |
| Xwayland 14 s after the X11 client left | still running | exited (`-terminate 10`) |
| Registry process | X11 mode (`DISPLAY` only) | Wayland mode, ends with the session |

*Live* on the owner's session before this change: Xwayland `20,640 KiB` PSS
plus `23,016 KiB` SwapPss, held by `at-spi2-registryd` and an X11-mode
Waterfox. The same isolated `measure_luna_perf.py` A/B (3 interleaved runs)
shows no change in the session's own total (`92,109` vs `92,230 KiB` median),
because that measurement starts no stale bus launcher; the saving is the
Xwayland server itself.

Not covered: a Waterfox started through the shared `xdg-desktop-portal`
(links opened from snap/Flatpak apps) inherits that portal's environment.
On the owner's machine the portal was started by an earlier XFCE login
(`XDG_CURRENT_DESKTOP=XFCE`, no `WAYLAND_DISPLAY`), so such a Waterfox still
runs through Xwayland until the portal service is restarted inside the
Wayland session.

### Rust supervisor: not switched yet

Measured composition of the resident Python supervisor (import probes,
single runs): bare `python3` `5.2 MiB` PSS; with the supervisor's modules
`13.1 MiB`; the live supervisor `18.7–19.8 MiB`. The low-battery and
removable-drive watchers run as threads inside it; as separate Python
processes they would cost `7.4 MiB` and `10.5 MiB`. A Rust supervisor
therefore saves memory only if these watchers are ported too. Expected
saving: about 17 MiB PSS. This is an estimate, not a measurement. The port
is not done yet; see the roadmap for what remains.

### Meridian HiDPI, portal routing & lazy activation (2026-12-14)

Live baseline on X1 Yoga (uid=1000 session + system services, `/proc/*/smaps_rollup`,
no user apps or `syncthing`): **368.5 MiB PSS** (System 97.5 MiB + 25.4 MiB swap,
Session 271.0 MiB).

- **Meridian HiDPI & 1×1 idle desktop canvas (`main.rs`):** `wp_fractional_scale_manager_v1`
  and `wp_viewporter` are now bound for Meridian (`meridian_hidpi`) as well as XP Luna,
  `SlotPool` allocations use the physical buffer plan, and `malloc_trim(0)` runs after
  closing Launchpad/Mission Control. Fixes the 21.92 MiB RSS full-screen idle desktop
  canvas buffer (`3196×1798` → `1×1` stretched via `wp_viewport`, ~−23 to −25 MiB PSS
  across `riceplate-native` and `labwc`) and renders at exact 1.6× scale instead of 2×.
- **No `xdg-desktop-portal-hyprland` (`packaging/wayland/ricebowl-portals.conf`):**
  `GlobalShortcuts=none` and `InputCapture=none` prevent `xdg-desktop-portal` from
  activating `xdg-desktop-portal-hyprland` (−21.5 MiB PSS).
- **No portal for light/dark (`color_scheme.rs`, `main.rs`):** the desktop preference is
  only read when the effective theme mode is `System` (not `Light`, `Dark`, or `Auto`),
  and since 2026-12-22 with `gsettings` (`org.gnome.desktop.interface color-scheme`,
  the value the GTK portal backend itself hands out) instead of the portal. That keeps
  `xdg-desktop-portal`, its GTK backend and the file chooser backend (25 MiB PSS
  together) out of memory until a program opens a dialog. The portal remains the
  fallback where `gsettings` cannot answer.
- **System service (`rsyslog.service`):** disabled (`sudo systemctl disable --now rsyslog.service`
  and `sudo systemctl stop syslog.socket`; −3.0 MiB PSS; `systemd-journald` remains active).
  Rollback: `sudo systemctl enable --now rsyslog.service`.

### Rust session supervisor (2026-12-14)

`riceplate-native --supervise-session` replaces the resident Python `de shell`
process for Meridian native logins (rollback: `RICEBOWL_DE_SUPERVISOR=python`).
Measured in isolated headless sessions (`scripts/smoke_rust_supervisor.sh`,
`/proc/PID/smaps_rollup`):

| Supervisor | Headless PSS |
| --- | ---: |
| Python (`launcher.py de shell`) | `16,570 KiB` (~16.2 MiB) |
| Rust (`riceplate-native --supervise-session`) | `1,652 KiB` (~1.6 MiB) |

### Full RAM optimization & reproducibility guide (2026-12-14)

Post-reboot live measurement on X1 Yoga (`foot` + `riceplate-native --wallpaper` with `wp_viewporter`, `labwc 0.7.4`, `zram0`): **~183 MiB PSS** total (`107.7 MiB` session + `75.4 MiB` system, `riceplate-native --wallpaper` at `3.5 MiB` PSS). See [docs/meridian-ram-repro.md](meridian-ram-repro.md) for the verified reproducible setup, glibc/`SlotPool` tuning, rollback commands, and known pitfalls to avoid.

Expected saving on a full live login (where Python `de shell` measured `22.1 MiB`
PSS): ~19–20 MiB PSS. On-device acceptance remains open until the next login.
