# Meridian File Manager Integration (M8-2)

Meridian uses the existing **RiceField** file manager through RiceBowl's validated
session-private `RiceProfile v1` handoff (`ricebowl/de/riceprofile.py`), without
writing a second file manager or modifying persistent user preferences.

## What works today

- `ricebowl/de/taskotto.py` maps `meridian-day` and `meridian-night` to the
  `macos` base theme family, and `ricebowl/de/riceprofile.py` renders a validated
  `ricefield.riceprofile.toml` with `base_theme = "macos"`.
- RiceField's built-in `macos` theme provides the Finder-style sidebar layout
  (Favorites, Locations, Volumes) and top toolbar.
- `render_ricefield()` reads Meridian's live light/dark preference
  (`meridian_appearance.prefers_dark`) and writes the matching Meridian surface,
  foreground text, and accent colour into `[appearance]`.
- Session startup and live rice switching validate the generated file with
  `ricefield --check-theme-file <file>` before exposing `RICEBOWL_RICEFIELD_THEME_FILE`.

## Documented RiceProfile v1 gap

- `RiceProfile v1` (`format_version = 1`) currently only defines
  `[appearance]` keys `accent`, `surface`, and `text`. It does **not** carry a
  `font` key to force `Inter` inside RiceField independently of the session
  toolkit font, nor custom sidebar section visibility flags beyond what
  RiceField's `macos` base theme provides.
- RiceField therefore follows the session UI font configured by the desktop/GTK
  environment until a future RiceProfile schema revision adds a font token.
