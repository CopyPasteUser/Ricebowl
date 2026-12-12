# Meridian owner checklist (Sprint 2)

What the owner checks on the real device after installing the new packages. Each package gets
a block when it is finished. "Proven" means seen in a disposable headless labwc session with
a script in `scripts/`; real-hardware checks stay open until the owner confirms them.

## S1 Bugs that break daily use

| # | What to try | Expected | Proven headless |
|---|---|---|---|
| S1.1 | Open a top-bar menu (RiceBowl logo, app name, File, Window). Click into a window. Reopen, press Esc. Open one, move over another title. | Outside click closes the menu (the click does not reach the window below). Esc closes. Hover or click on another title switches the menu. | `scripts/smoke_meridian_menubar_menu.sh` |
| S1.2 | Press Super+Left / Super+Right. | Window snaps, no Spotlight. Spotlight is Super+Space. If your saved shortcut was bare Super, it is replaced by Super+Space. | `tests/test_meridian_window_chrome.py` |
| S1.3 | Press Super+Enter. | Focused window maximizes (not real fullscreen). | keybind test |
| S1.4 | Maximize any window. | It ends at the screen bottom; the Dock floats over it. | `meridian_dock::dock_never_reserves_screen_space` |
| S1.5 | Turn on Dock auto-hide, move the pointer to the bottom edge, then away. | Dock appears after the pointer rests at the edge and hides again. | `scripts/smoke_meridian_dock_autohide.sh` |
| S1.6 | Click Screenshot in Launchpad/Spotlight/Dock; press Super+Shift+3 and Super+Shift+4. | A PNG appears in `~/Pictures/Screenshots` with a notification. Without grim you get an error notification. | `ricebowl de screenshot` and Dock tile launch checked headless |
| S1.7 | (diagnosed, not changed) | Needs your OK: start the keyring inside the RiceBowl session only. | n/a |
| S1.8 | (diagnosed, not changed) | Needs your OK: NetworkManager `wifi.powersave=2` for the Intel 8265. | n/a |

Decided by owner: `Control_R` → Control Center stays unchanged. Known limitation: on labwc 0.7.1
it fires on press, so any Control_R combination also triggers it.

Local CI `3ae7c2b56d7f`: 100 PASS, 2 FAIL, 4 BLOCKED (Docker, not faked), complete=false.
The 2 FAILs (`sg1-interaction`, `creator-handoff-render`) also fail on pre-Sprint-2 `a08570b3`: pre-existing, open.

## S2 Honest status icons (top bar)

| # | What | Check on the device | Done |
|---|---|---|---|
| S2.1 | Wi-Fi glyph shows real state | Connected: 1-3 bars follow signal; Wi-Fi off: slashed; not connected: faint; connecting: hollow dot; Ethernet only: arrows | [ ] |
| S2.2 | Bluetooth, volume, battery | BT off = slashed; volume muted = x, no sound service = slashed; battery shows green plus bolt while charging, red at 15 percent or less | [ ] |
| S2.3 | Crisp icons | At 100/150/200 percent scale all top-bar icons have smooth edges | [ ] |
| S2.4 | Menu-bar scope question | OPEN: how far for app menus (own apps only, or also an app-menu protocol where apps export one)? Not built yet | [ ] |

## S3 Dock

| # | What | Check on the device | Done |
|---|---|---|---|
| S3.1 | Smooth magnification | Sweep the pointer fast along the Dock and in/out: icons grow and shrink continuously, no jumps | [ ] |
| S3.2 | Left and right Dock | In Dock settings choose left, then right: the Dock moves there live (it used to disappear) | [ ] |
| S3.3 | Size, magnification on/off and strength | Each setting changes the Dock immediately and survives a restart | [ ] |

## S4 Control Center, HUD, menus, Alt-Tab (in progress)

| # | What | Check on the device | Done |
|---|---|---|---|
| S4.1 | Volume and brightness HUD | Press volume/brightness keys: a rounded translucent panel with icon and 16 segments appears top right; muted shows the x icon | [ ] |
| S4.2 | Alt+Tab app switcher | Hold Alt, tap Tab repeatedly: translucent rounded bar with app icons and name steps through apps (Shift reverses); release Alt: that app comes to front. Alt+` still cycles windows of the same app. Needs a physical keyboard (headless CI only covers the quick-tap path) | [ ] |
| S3.x | Dock settings apply | Settings > Dock: change size, magnification, position, auto-hide: Dock follows live (Settings wrote key names the shell rejected before) | [ ] |

## S5 System Settings (in progress)

| # | What | Check on the device | Done |
|---|---|---|---|
| S5.1 | Hot Corners work | Settings > Dock & Menu Bar > Hot Corners: each corner has a list (Off / Mission Control / Launchpad / Desktop / Lock Screen) that saves at once; a Delay list (Immediately / 0.15 s / 0.4 s / 1 s, default 0.15 s) stops accidental triggers. Rest the pointer in the corner: the action runs after the delay; a quick pass does nothing. A modifier-key option is NOT possible (the shell cannot read keys from a screen corner) and the pane says so. Earlier the rows were read-only labels, so no corner could be set | [ ] |
| S5.2 | Big Sur Show All grid | Open System Settings (Apple menu or Spotlight): an icon grid with Personal / Hardware / Internet & System groups appears; click a pane, the toolbar shows its title with a back arrow and a grid button that returns; search filters the grid; Enter opens the first match | [ ] |
| S5.3 | Users & Groups, Language & Region panes | Users & Groups shows your account, groups and opens a password prompt (RiceBowl never sees the password). Language & Region: choose 12-hour, the menu bar clock changes at once; locale is shown read-only (changing the system language needs language packs and is not done here); first day of week is not configurable yet | [ ] |
| S5.4 | Sound pane tabs, balance, mic meter | System Settings > Sound: Output / Input / Sound Effects tabs. Output has a Balance slider (only for stereo outputs; mono says so). Input shows a live level bar that moves when you speak; the microphone is only listened to while the Input tab is open and nothing is recorded. Sound Effects says honestly that system sounds are not available yet | [ ] |
| S5.5 | Desktop & Screen Saver pane | Right-click desktop > Change Desktop Background... opens it directly: a preview, a thumbnail grid of bundled wallpapers (click applies at once), a Position list (Fill / Fit / Stretch / Center / Tile) and Choose Picture. Light/dark variants that switch automatically are NOT built; the pane says so | [ ] |
| S5.6 | Custom keyboard shortcuts | Settings > Keyboard > Custom Shortcuts: Add Shortcut, type a key (e.g. W-e) and a command (e.g. foot), Apply: the key starts the program at once in the running session. Keys Meridian already uses are refused with a message; commands run directly (no pipes/shell syntax). Stored owner-private in meridian-custom-shortcuts.json; your real labwc config is untouched. Modifier-key remapping (e.g. swap Ctrl/Super) is NOT built yet | [ ] |
| S5.7 | Battery pane | Settings > Battery: a card with the real charge percentage, state and level bar comes first, then Power Mode (changes the system energy profile at once), the idle/sleep timers and Lock/Sleep buttons. No usage graph: RiceBowl does not record history, and the pane says so. On a desktop PC it says no battery was detected | [ ] |
| S5.8 | Accent colour | Settings > Desktop & Screen Saver > Accent colour: click a swatch; menu bar, Dock, menus and panels change colour at once, Settings follows when reopened. Light/Dark choice is kept. GTK and Qt apps keep their blue accent (not reached yet: platform limit, the pane says so) | [ ] |
| S5.9 | Users & Groups: picture, Login Items | Settings > Users & Groups: Change Picture picks a PNG/JPEG/WebP, crops it round/square and saves it as ~/.face (your real home file); the lock screen shows it; Remove Picture deletes it. The login screen (LightDM greeter) keeps its own picture, not changed. Login Items lists your real autostart entries: the switch writes a private override in ~/.config/autostart (system files are never edited); Add creates an entry you can Remove again. Entries that duplicate a RiceBowl service say they will not start | [ ] |
| S9.8a | Printers pane | Settings > Printers: real CUPS queues with state, Default printer list, Add Printer opens system-config-printer. If cups.service is not running (as on this laptop at test time) the pane says so instead of an empty list. No printer was available for a physical print test | [ ] |
| S9.8b | Bluetooth pane | Settings > Bluetooth: a switch for the adapter, a Devices card with Scan, each device with its state (battery percentage when the device reports one) and Connect/Disconnect/Remove or Pair and connect. Pairing with PIN confirmation through the system agent is NOT verified here: it needs a real device | [ ] |
| S9.9 | System sounds | Settings > Sound > Sound Effects: alert volume slider + "Play alert sound" (needs real speakers), a screenshot sound after Print (on by default), volume tick feedback when you apply an output volume (off by default). Sounds are original and generated by scripts/gen_meridian_sounds.py. Startup, Trash-empty and notification sounds are NOT wired yet | [ ] |
| S9.2 | Night Shift | Settings > Display > Night Shift (off / on until turned off / custom times / sunset to sunrise with typed-in latitude/longitude, warmth slider, Apply) and a Night Shift tile in the Control Center. Needs wlsunset or gammastep AND real gamma control (a real screen, not a headless/VM output); otherwise it says so instead of showing On. Saved schedule is restored at login. Automatic dark mode is the separate row S9.2b | [ ] |
| S9.2b | Auto dark mode | Settings > Desktop & Screen Saver > Appearance > Auto, set the dark times (fixed times, not sunset/sunrise). The menu bar, Dock, menus and the Control Center switch live at those times (checked at least once a minute); GTK/Qt apps and the Settings window take the matching look only when they start. The Control Center Dark Mode tile or Light/Dark buttons replace Auto | [ ] |
| S9.3 | Clipboard history (text only) | Settings > Keyboard > Clipboard History: switch on, copy some text, press Shift+Super+V: the last copies are listed (pin, copy back, pause, clear). RAM only, off by default, started with the shell when the switch is on, stopped and wiped when switched off. Copies marked by a password manager (x-kde-passwordManagerHint) are skipped: verify with your password manager. Images, files and a Spotlight entry are NOT built; the window is the existing GTK browser, not Meridian-styled | [ ] |
| S9.4 | Emoji & Symbols picker | Press Ctrl+Super+Space (or run `ricebowl de emoji`): window with search, 7 categories, recents and a skin-tone menu. Click an emoji: it is copied and typed into the app that had focus (needs `wl-copy` and `wtype`; without `wtype` it stays on the clipboard and the window says so). Search is by English Unicode name only ("smile" finds "smiling"), not by German words or CLDR keywords; only emoji the installed Noto Color Emoji font has are listed; sequences (flags, family, ZWJ jobs) are NOT included, only single code points and skin tones. Window is the plain GTK one, not Meridian-styled. Recents are saved in `~/.config/ricebowl/meridian-emoji-recent.json` (24 emoji) | [ ] |
| S9.1 | Screenshot panel | Press Shift+Super+5 (or run `ricebowl de screenshot --shot-ui`): choose Entire screen / Selection / Window, timer (none, 5, 10 s), save place (Screenshots, Desktop, Documents, clipboard only), clipboard copy and picture-in-notification switches; Capture hides the panel, waits, takes a real grim capture. Selection and Window are both a rectangle you drag (labwc 0.7 gives no window geometry). Your choices are remembered in `~/.config/ricebowl/meridian-screenshot.json`. The "thumbnail" is the picture as the Mako notification icon (click Open in the notification to open it); there is NO own corner preview with swipe-to-save, and no screen recording. Needs a Mako-style notification daemon to show it. Verified headless: panel renders, Capture writes an 800x600 PNG | [ ] |
| S9.5 | Share nearby (LocalSend) | Settings > Network > "Share nearby": with LocalSend installed (found here as Flatpak) the button "Open LocalSend" starts it; without it the card says "LocalSend is not installed" and shows the install command (nothing is installed for you). CLI: `ricebowl de share-nearby [--json] [--share-path FILE]`. RiceBowl adds no protocol. The receiving device asks before accepting, unless its owner switched on quick save there. File hand-over: a native `localsend_app` gets the paths on its command line (unverified, I could not test sending to a second device); the Flatpak build is only opened (add files in the app). Real send/receive between two devices is yours to check | [ ] |
| S9.7 | Fingerprint pane | Settings > Fingerprint (new pane, also in Show All). Backed by fprintd's own client tools (`fprintd-list/-enroll/-delete`, which use the fprintd D-Bus service); shows the reader, enrolled fingers, "Add fingerprint" with stage-by-stage messages and "Remove all fingerprints" (asks first). This laptop has NO reader ("No devices available"), so only that honest state was verified; enrol/remove are tested against fake tools only. To let login and lock screen accept a fingerprint: `sudo /usr/lib/ricebowl-wayland/bin/ricebowl-fingerprint-pam enable` (undo: `... disable`, check: `... status`); it uses Debian's `pam-auth-update` profile of libpam-fprintd, refuses without an enrolled finger, and is NOT run by the package or by me. NOT built: an own fingerprint prompt on the lock screen or login screen; whether swaylock/the greeter accept PAM fingerprint is unverified. Password always stays possible. Real hardware check is yours | [ ] |

## S6 Desktop

| # | What | Check on the device | Done |
|---|---|---|---|
| S6.1 | Desktop right-click menu | Right-click empty desktop: New Folder / Get Info, Change Desktop Background... / Use Stacks (greyed: not supported) , Sort By Name, Sort By Kind / Show View Options (greyed). Sort re-arranges the icons. Date Modified/Size sorting and Clean Up are not offered because there is no real data behind them | [ ] |
| S6.2 | Desktop file drag and drop | Drag a file icon on the desktop: it follows the pointer (it used to jump to the left edge / not move). Drop it on a folder icon: the file moves into that folder (never overwrites). Rubber band over empty desktop selects the files it covers (fixed: it selected nothing). File icons use Big Sur style art without caption text and sit in the same right column as Files/Trash. Drop onto the Trash icon opens the Move to Trash confirmation (nothing is deleted without it). Still open: copy with a modifier, check one by one | [ ] |
| S6.3 | Rename a desktop file | Right-click a file: Open / Rename / Get Info / Move to Trash. Rename opens a Big Sur style sheet (also on F2 and for Move to Trash). Real in-place rename of the icon label is NOT implemented (would need a text field on the 104px icon surface); the sheet is the honest substitute | [ ] |
| S6.4 | Lock screen look | Lock the session (Meridian): blurred wallpaper, round avatar with ring, name and a rounded field outline with "Enter Password". The ring and typing feedback are drawn by the real locker (swaylock); the outline is only a visual cue. A real password text field, an arrow button and on-screen power buttons would need a custom locker (not swaylock) and are NOT implemented, to keep real PAM auth untouched | [ ] |
| S6.5 | Mouse cursor | In the Meridian session the cursor is an original white arrow with black outline and soft shadow; I-beam over text, hand over links, grab hand, resize arrows, spinner while busy. Contact sheet: docs/evidence/meridian-cursors-contact-sheet.png (the pointing hand is the roughest shape, tell me what to change). Opt out with "cursor_theme": false in meridian-appearance.json. Size stays your XCURSOR_SIZE | [ ] |
| S6.6 | File manager icon | The old file manager icon was a split smiling face that too closely resembled a well-known proprietary logo; replaced by an original white folder-with-document glyph on the blue squircle. Rest of the icon set unchanged so far; a full premium redo plus contact sheet is still open and waits for your direction | [ ] |
