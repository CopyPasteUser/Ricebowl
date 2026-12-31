# Meridian Keyboard Shortcuts (Help)

Meridian uses **Super** (the Windows/Meta key) in the role of **Cmd** for shell
actions. XP Luna keeps its own shortcuts unchanged (`hotkeys.luna`).

## Shell & Apps

| Shortcut | Action |
| --- | --- |
| `Super+Space` | Open Spotlight search (M7) / application launcher |
| `Super+Tab` | Open Meridian App Switcher (grouped by app; `Left`/`Right`/`Tab` to select, `Enter` to switch, `Q` to quit, `H` to hide, `Esc` to cancel) |
| ``Super+` `` | Switch to the next window of the active application |
| `Super+Q` | Quit active application (closes all its windows via `wlr-foreign-toplevel`) |
| `Super+H` | Hide active application (minimizes all its windows) |
| `Super+Alt+Esc` | Open **Force Quit Applications** dialog |
| `F4` | Open Launchpad (M7) / application launcher |
| `Ctrl+F2` / `F10` | Move keyboard focus to the top menu bar |
| `Ctrl+F3` | Move keyboard focus to the Dock |

## Windows & Spaces

| Shortcut | Action |
| --- | --- |
| `Super+W` | Close active window |
| `Super+M` | Minimize active window |
| `Super+Left` / `Right` / `Up` / `Down` | Tile active window to that half of the screen. From a half, an arrow across leads into the corner (`Up`, then `Left`: top left; then `Down`: bottom left), the same arrow again to the next monitor |
| `Super+Alt+Left` / `Super+Alt+Right` | The same for left and right, as shown in the Window menu |
| `Ctrl+Up` | Open **Mission Control** (grouped window cards + Spaces strip; arrows/`Tab` to choose, `Enter` to activate, `Esc` to close) |
| `Ctrl+Left` / `Ctrl+Right` | Switch to previous / next Space (`GoToDesktop`) |
| `Ctrl+Shift+Left` / `Ctrl+Shift+Right` | Move active window to previous / next Space (`SendToDesktop`) |

## Screenshots & Session

| Shortcut | Action |
| --- | --- |
| `Super+Shift+3` | Capture full-screen screenshot (`ricebowl de screenshot`) |
| `Super+Shift+4` | Capture selected region screenshot (`ricebowl de screenshot --window`) |
| `Super+Ctrl+Q` | Lock screen (`ricebowl de lock`) |

The keyboard's own keys for volume, brightness, microphone, music, Wi-Fi and
Bluetooth work as labelled. `Alt` with the arrow keys belongs to the programs
(Back and Forward).

## Platform Limits (labwc 0.7.x)

- **Tiles:** labwc tells nobody where a window is. The panel remembers the tile it gave a
  window; after moving that window with the mouse, the first arrow may still count from the
  old tile. The tiles need the running `riceplate-native`.

- **Mission Control thumbnails:** labwc 0.7 does not expose per-window live
  capture or per-Space membership over `wlr-foreign-toplevel`, so Mission Control
  displays clean app-grouped window cards with app icons, window titles, and
  state indicators.
- **Touchpad gestures:** labwc 0.7 has none of its own. `riceplate-native` reads
  swipes with three or four fingers itself (Settings → Input → Touchpad); they cannot follow the
  fingers step by step. `Ctrl+Up`, `Ctrl+Left`/`Right` do the same, as do optional Hot
  Corners (`~/.config/ricebowl/meridian-hot-corners.json`, off by default).
