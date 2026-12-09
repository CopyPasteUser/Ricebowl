# Meridian Application Theming (M9)

Meridian styles GTK3, GTK4, and Qt applications strictly through **session-private**
files inside `$RICEBOWL_DE_SESSION_CONFIG` and environment variables managed by
`macrice/de/meridian_appearance.py`. It never writes `~/.config/gtk-3.0`,
`~/.config/gtk-4.0`, `~/.config/dconf`, `~/.themes`, or `/usr`, and restores
every variable cleanly when switching back to XP Luna or logging out.

## What is themed

- **GTK3:** Original MIT-licensed overlay (`RiceBowl-Meridian` / `RiceBowl-Meridian-Dark`)
  over GTK3's built-in Adwaita stylesheet, setting the Meridian light/dark surfaces,
  RiceBowl's `#2b6ef2` accent (`#5a96ff` text accent in dark), and left-side CSD
  `gtk-decoration-layout=close,minimize,maximize:` via `GTK_THEME`, private
  `XDG_CONFIG_DIRS` (`settings.ini`), and session-only `DCONF_PROFILE`.
- **GTK4 / libadwaita:** Session-only `DCONF_PROFILE` locks
  `org.gnome.desktop.interface color-scheme` (`prefer-light` / `prefer-dark`) and
  `org.gnome.desktop.wm.preferences button-layout='close,minimize,maximize:'`, while
  `RiceBowl-Meridian{,-Dark}/gtk-4.0/gtk.css` supplies Meridian light/dark surfaces
  and accent tokens when `GTK_THEME` is honoured.
- **Qt5 / Qt6:** Sets `QT_QPA_PLATFORMTHEME=gtk3` only when a host Qt gtk3 platform
  plugin (`qt5-gtk-platformtheme` / `qt6-gtk-platformtheme`, `libqgtk3.so`) is
  installed (or `qt6ct` if `qt6ct` is installed without `libqgtk3.so`), letting Qt
  widgets inherit the active light/dark `GTK_THEME` palette.
- **Accessibility & cursor:** `HighContrast` / `HighContrastInverse` GTK themes
  always win and are never overridden. The system cursor theme
  (`XCURSOR_THEME` / `XCURSOR_SIZE`) is left untouched.
- **Interface font (O-M5 default):** By default only the Meridian shell uses
  `Inter`; third-party GTK apps keep the system UI font unless the owner sets
  `"app_font_inter": true` in `~/.config/ricebowl/meridian-appearance.json`.

## Honest limits (what stays unthemed)

- **No third-party macOS-clone GTK theme** is installed or bundled (licensing and
  Apple-derived artwork rules).
- **libadwaita apps** ignore non-Adwaita `GTK_THEME` widget chrome by design; they
  still follow `color-scheme` (light/dark) and `button-layout` via dconf/portal.
- **Qt apps** that hardcode a Fusion/Breeze/custom QStyle or ignore `QGtk3Theme`
  keep their own widget chrome and may only inherit basic palette colours. Verified
  in headless Wayland captures on Ubuntu 24.04 / Linux Mint 22.1 (`qt5-gtk-platformtheme`
  5.15, no `qt5ct`/`qt6ct` installed): Qt5 receives the light/dark labwc SSD titlebar,
  while Qt 5.15 `QGtk3Theme` without `qt5ct`/`qt6ct` keeps its light `#efefef` Fusion
  client interior in dark mode. On hosts without `qt5-gtk-platformtheme`,
  `qt6-gtk-platformtheme`, or `qt6ct`, Qt apps stay on Qt's default style.
- **Electron / Chromium / Firefox / Flatpak apps** draw their own toolbars/tabs and
  follow the desktop `color-scheme` portal (light/dark) rather than GTK CSS overlays.
