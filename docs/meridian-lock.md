# Meridian Lock Screen (M8-4)

Meridian styles the existing RiceBowl Wayland locker (`swaylock` supervised by
`ricebowl/de/lock.py`) without altering the locking mechanism, PAM flow, or
`ext-session-lock` ownership.

## How it works

- `ricebowl/de/window_chrome.py::session_shows_meridian()` inspects the session's
  owner-private `rc.xml` theme name (`RiceBowl-Meridian` or
  `RiceBowl-Meridian-Dark`). Any read/parse error degrades safely to `False` so
  styling can never block locking.
- `ricebowl/de/lock_scene.py::prepare_meridian()` renders one owner-private PNG
  (`0600`) per active output in `$RICEBOWL_DE_SESSION_CONFIG/`:
  - The active Meridian wallpaper (`meridian-day.jpg` or `meridian-night.jpg`)
    scaled to cover and Gaussian-blurred with a subtle readability scrim.
  - The real account's circular avatar (`~/.face`, AccountsService icon, or an
    original generated silhouette) centred on screen under `swaylock`'s indicator
    ring (`--inside-color 00000000`).
  - The real account display name (GECOS / login) and localized password prompt
    centred cleanly below the avatar.

## Platform limit (swaylock)

- `swaylock` owns authentication and draws its own live input indicator ring
  around the centred avatar (typing highlight, `Verifying`, `Wrong`, `Cleared`,
  and `Caps Lock`). RiceBowl does not re-implement password entry or hide
  swaylock's truthful states.
