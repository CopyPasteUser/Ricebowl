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
