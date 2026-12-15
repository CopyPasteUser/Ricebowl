# RiceBowl vNext Masterplan & Global Multi-Rice Guidelines

This document records the 5-phase vNext roadmap and the mandatory global guidelines that apply to **all** RiceBowl Wayland rices (Meridian, XP Luna, Classic, and future rices).

## Global Multi-Rice Guidelines

1. **Strict RAM Budget & Event-Driven Architecture:**
   - Keep session + system services lean; avoid resident polling, duplicate daemons, and unnecessary background agents.
   - Measure RSS/PSS via `/proc/*/smaps_rollup` before and after changes.
2. **Dedicated Login, Lockscreen & Bootscreen per Rice:**
   - Each rice has its own matching SDDM greeter theme/morph, `ext-session-lock-v1` lockscreen, and Plymouth boot splash.
3. **Runtime Live Rice Switching:**
   - Users can switch between installed rices during a running session without restarting the compositor or closing open apps.
4. **Mandatory Core Capabilities in Every Rice:**
   - Default Apps configuration (`default_apps.py` / `xdg-mime`), major European languages (DE/EN/FR/ES/IT/PT/NL/PL), resolution/DPI scaling, Nvidia & Steam/Wine/Gaming compatibility, and reliable live-reloaded Standby/Power (`swayidle`).
5. **Customizable Desktop Icons & Panel/Dock per Rice:**
   - Built-in desktop icons + installed `.desktop` app shortcuts (Decision D7: installed-ID match only) and customizable panel/dock items.

---

## 5-Phase Roadmap

- [x] **Phase 1: Bugs, Performance & System** (Standby live-reload + battery fix, Desktop Icons paint fix + Meridian `.desktop` app icons + "Add to Desktop", Smart GPU/`gles2` + Nvidia auto-detect + Low-RAM `pixman` toggle, F4 Launchpad raster cache, clean `gnome-keyring` disable, `SystemhausGast` Wi-Fi DHCP fix, compatibility audit).
- [x] **Phase 2: Unified Lockscreen & User Avatar** (Lightweight Rust `ext-session-lock-v1` lockscreen matching SDDM per rice, User Avatar presets + custom image picker, System Settings `.desktop` icon).
- [x] **Phase 3: Visual Polish, Dock & Scaling** (Big Sur topbar submenus incl. Wi-Fi, Dock customization — removable Trash, extra options, animated drag-reorder/swap — resolution/DPI scaling across topbar, Spotlight, Launchpad, Dock).
- [ ] **Phase 4: Live Rice Switcher, Default Apps & EU Languages** (Live Rice Switcher UI/IPC, Default Apps pane in Meridian Settings, Major European Languages).
- [ ] **Phase 5: Distro-/Repo-Agnostic Packaging & Installer** (Generic FHS `install.sh`, Arch PKGBUILD, Fedora RPM spec, Debian `.deb`, dependency & Steam/Wine/Nvidia preflight).

---

## Compatibility Audit (Nvidia, Steam, Wine, Polkit)

- **Nvidia (`nvidia_drm`):** Requires hardware `gles2` renderer (not `pixman`), `GBM_BACKEND=nvidia-drm`, `__GLX_VENDOR_LIBRARY_NAME=nvidia`, and `WLR_NO_HARDWARE_CURSORS=1` on `labwc < 0.8`. Handled automatically by `macrice/de/renderer_prefs.py` in `auto`/`gpu` mode.
- **Steam / Wine / Proton:** Uses on-demand `Xwayland` (`labwc` `-terminate 10`). Works best in `auto`/`gpu` mode (`gles2`); `pixman` (`low-ram` mode) causes severe 3D/compositing CPU bottlenecks.
- **Polkit (`RICEBOWL_DISABLE_POLKIT_AGENT=1`):** Kept disabled by default in `ricebowl-wayland-session` to save resident RAM; GUI admin installers requiring polkit elevation will fail unless a polkit agent is started or `RICEBOWL_DISABLE_POLKIT_AGENT=0` is set.
