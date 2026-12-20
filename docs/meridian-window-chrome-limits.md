# Meridian window chrome: what labwc really supports (S10.2)

Checked against the installed labwc **0.7.1** (`man labwc-config`, `man labwc-theme`) and the
key tables in `ricebowl/de/window_chrome.py` (`LABWC_071_THEMERC_KEYS`,
`LABWC_072_ONLY_THEMERC_KEYS`). The pinned CI labwc is 0.7.2.

## What Meridian uses now (0.7.1, works on the device)

| Feature | How | Where |
|---|---|---|
| Rounded corners | `<theme><cornerRadius>10</cornerRadius>` in the private `rc.xml` | `window_chrome._meridian_rc_elements` |
| Title bar tint, border colour, title font, button colours | `themerc` keys in the generated Meridian light and dark themes | `window_chrome.py` |
| Title font weight (semibold active, regular inactive) | `<font place="ActiveWindow|InactiveWindow">` | same |
| Server-side decoration, window switcher with outlines | `<core><decoration>server</decoration>`, `<windowSwitcher>` | same |

## What is impossible with 0.7.1 (honest list)

- **Window drop shadows.** labwc 0.7.1 has no shadow support at all
  (`window.active.shadow.*` keys are parsed only from 0.7.2 on). Meridian windows therefore have a
  hairline border but no soft shadow. Faking it with an extra surface per window was NOT done:
  it would cost a surface and redraws per window and would not follow the animation of a move.
- **Rounded bottom corners.** `cornerRadius` in labwc rounds the server-side **top** corners only.
  The bottom corners of a window stay square. Client-side decorated GTK3/GTK4 windows draw their
  own rounded corners and are unaffected.
- **Blur behind windows** (compositor blur). labwc has no blur. Meridian's translucent shell
  surfaces can only show a pre-blurred wallpaper (S10.1), never a live blur of windows behind them.
- **Window open, close and minimise animations.** labwc 0.7.x does not animate windows. The Dock's
  own bounce and hide/reveal are drawn by the shell; window-level effects would need a newer
  compositor or a different one.
- **Snapping overlay and window-switcher preview colours.** `snapping.overlay.*` and
  `osd.window-switcher.preview.border.*` are 0.7.2 keys. RiceBowl only emits keys that every
  supported labwc understands (`LABWC_THEMERC_KEYS`), so these stay at their defaults.

## Would a newer labwc fix a visible gap? (owner decision, nothing was upgraded)

Only labwc 0.7.2 is documented in this repo, and it would add the shadow keys
(`window.active.shadow.color/size`, `window.inactive.shadow.*`) plus the snapping and switcher
preview colours. Shadows are the single most visible missing Big Sur trait in window chrome. The
price: the package from the distribution is 0.7.1, so 0.7.2 means building or pinning labwc
yourself, and every `LABWC_THEMERC_KEYS` user would need the version check first. **Owner answered
yes (2026-12-13): a build recipe exists, nothing is installed.** `scripts/build_labwc_072.sh SOURCE PREFIX`
builds a release labwc 0.7.2 (Xwayland and SVG on) into a private PREFIX and refuses system paths.
The distribution labwc stays at 0.7.1. A RiceBowl session uses the new build only when
`PREFIX/bin` comes first in `PATH`; removing PREFIX returns to 0.7.1. The theme writer now checks the labwc version
(`window_chrome.installed_labwc_version()`, override `RICEBOWL_LABWC_VERSION`): from 0.7.2 on the
private themerc override additionally carries the four shadow keys (active 40 px / 40 % black,
inactive 24 px / 20 %); on 0.7.1 or an unreadable version nothing changes. The tracked theme files
stay 0.7.1-safe. Still open: a look at the real shadow in a nested 0.7.2 session.
