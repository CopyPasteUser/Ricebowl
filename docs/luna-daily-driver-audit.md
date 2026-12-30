# XP Luna native Wayland session: daily-driver audit

Status: audit and plan, 30 November 2026. Code base: `main` at `5a8528fb`.
Scope: the opt-in native session (`packaging/wayland/ricebowl-wayland-session
--native` → labwc + `riceplate-native`) running the recipe
`examples/wayland/xp-luna-columns.json`, for a German-speaking ThinkPad user
who comes from the XFCE session. XFCE/X11 is out of scope and must stay
unchanged.

**What this audit is.** A reading of the real code and packaging, workflow by
workflow, with file:line evidence. Nothing was run on hardware. No laptop,
display manager, lid, battery, Bluetooth, printer, USB stick or second
monitor was used. Every "works" below means "the software path exists and,
where noted, has a headless test". It does not mean "tested on a ThinkPad".
The physical trial in `docs/laptop-trial-plan.md` has not happened.

**Evidence gap.** The newest local CI receipt is for `9163b1d`
(`docs/evidence/local-ci/9163b1d9809f/`). Twelve later commits on `main`
have no exact-main receipt. They include the desktop pointer/grid work and
`5a8528fb` (keyboard layout, bare Super).

> **Update, 5 December 2026.** This is a 30 November snapshot and parts of it
> are superseded. In particular, the full native login now starts XP Luna when
> no recipe has been selected (`FIRST_LOGIN_RECIPE`, `default_luna_applies` in
> `ricebowl/de/session.py`; a saved choice, even "classic", wins), so the
> findings below that say Luna is unreachable on first run no longer apply.
> The current plan and open list are in `../ROADMAP.md`.

Cost scale: **S** ≤ 1 day, **M** 2–5 days, **L** > 1 week. Each estimate
includes unit tests and a headless labwc smoke where the governance contract
needs one.

## 1. Summary

The visible XP shell is far along. Start menu, taskbar, tray menus, desktop
icons, Run, Turn Off/Log Off dialogs, balloons, lock colours and XP hotkeys
all exist (LX0–LX10, `../ROADMAP.md`). The parts that
make a laptop usable every day are mostly missing, or are left to tools the
session neither starts nor depends on:

* **Power management.** Nothing blanks the screen. Nothing suspends on idle.
  Nothing warns at low battery. Nothing stops the power key from switching the
  machine off.
* **Session services.** No XDG autostart is processed and
  `graphical-session.target` is never reached. Without those, the session has
  no NetworkManager secret agent, no Bluetooth pairing agent and no update
  notifier, and the user's own autostart apps do not run.
* **First run.** The native session entry starts the *classic* recipe, and the
  Control Panel cannot select XP Luna.
* **Packaging.** Several keys and pages the session advertises call tools the
  packages do not depend on (`brightnessctl`, `grim`, `slurp`, `wlr-randr`).

Most settings say "applies at next login". Tray controls are lists of
commands, not controls. Users cannot pin their own apps anywhere. Most of the
shell is English-only. Together these explain why the session feels
cumbersome even where the function exists.

**Top 5 blockers for daily use**

1. No idle/power policy:
   * swayidle only locks after a fixed 600 s (`ricebowl/de/session.py:1177-1183`).
   * Nothing turns the screen off and nothing suspends on idle.
   * No low-battery warning exists (`components/riceplate-wayland/src/power.rs`
     only reads sysfs).
   * Nothing inhibits logind's power-key handling. The power key therefore
     probably powers off at once (logind default `HandlePowerKey=poweroff`;
     verify on the laptop).
2. No session plumbing:
   * No XDG autostart runner (no match for `autostart` in `ricebowl/de/` or
     `components/riceplate-wayland/src/`).
   * `ricebowl-session.target` is only `PartOf=graphical-session.target`
     (`packaging/wayland/ricebowl-session.target:4`), so
     `graphical-session.target` is never reached.
   * Result: no NM secret agent (a saved network that needs its password
     again, or a VPN prompt, fails), no Bluetooth pairing agent
     (`ricebowl/de/settings.py:1792`), no `mintupdate` tray and no user
     autostarts.
   * The polkit agent is looked up by bare command names on `PATH`
     (`session.py:1290-1301`). Debian/Ubuntu install the polkit-gnome and
     mate agents outside `PATH` (verify with `command -v` on the laptop).
3. Luna is not reachable on first run:
   * The `--native` entry runs `de start --panel native` with no recipe
     (`packaging/wayland/ricebowl-wayland-session:40-43`). With no saved
     selection the session falls back to `classic`
     (`ricebowl/de/recipes.py:1076-1082`).
   * The Control Panel's Appearance list offers only built-ins plus imported
     recipes (`settings.py:2355-2363`). `xp-luna-columns` is a *shipped
     preset*, not a built-in (`recipes.py:94-105`), so it is not offered. Only
     the CLI (`de recipe-select`) or the Creator can select it.
4. Undeclared runtime tools:
   * Brightness keys call `brightnessctl` (`ricebowl/de/resources/labwc/rc.xml:31-36`).
   * Print and Shift+Print need `grim`/`slurp` (`ricebowl/de/capture.py:45,76`).
   * The Display page needs `wlr-randr` (`ricebowl/de/wayland_displays.py:100`).
   * None of these is in `Depends` or `Recommends`
     (`packaging/wayland/control:8-9`). `de check` does not report them
     (only `reliability.py:209` lists `wlr-randr`).
5. Log Off and Turn Off end the session without asking apps to close:
   * Log Off runs `labwc --exit` (`ricebowl/de/settings_backend.py:750-774`).
   * Power-off and reboot go straight to logind (`settings_backend.py:705-747`).
   * Unsaved work in open windows is at risk. XFCE's session manager asks each
     app first.

**Top 5 friction points**

1. **"Next login" everywhere.** These settings take effect only after logging
   out and in again (`settings.py:1822-1824, 1892, 2263-2266, 2307-2311,
   2351`):
   * mouse, touchpad and keyboard repeat;
   * accessibility;
   * clock format;
   * taskbar auto-hide and Quick Launch;
   * the rice choice.

   Display changes are the opposite: they last only for the current session.
   A saved layout comes back only through an opt-in trial that the user must
   confirm within 18 s at every login (`settings.py:1901-1903, 1983-1991`;
   `display_presets.py:66-69`).
2. **Tray menus are lists of commands, not controls**
   (`components/riceplate-wayland/src/main.rs:11436-11510`):
   * Volume is ±5 % per click (`system_status.rs:58-68`), with no slider and
     no scroll on the icon (`main.rs:8437-8447` handles scroll only in Start
     flyouts).
   * Wi-Fi offers only "Turn Wi-Fi on/off" plus "Network Connections…".
   * There is no Bluetooth or brightness item at all
     (`xp-luna-columns.json:4-17`).
   * Choosing a network, Bluetooth device or sound output starts a new
     Control Panel process every time (`main.rs:9976-9992`;
     `settings.py:2406-2420` has no single-instance check).
3. **Users cannot place their own apps anywhere:**
   * Start pins accept only recipe actions, not installed apps
     (`native_menu.rs:1531-1543`).
   * Quick Launch is fixed to Apps, Terminal and Show Desktop
     (`xp-luna-columns.json:39-58`). "Apps" opens `fuzzel`, which looks
     nothing like Luna (`external_launcher.rs:18-20`). Terminal is hard-coded
     to `foot` (`main.rs:8205`).
   * `.desktop` shortcuts on the Desktop never launch
     (`desktop_layout/actions.rs:314-318`). This affects the launchers a user
     brings from XFCE.
4. **The shell speaks English to a German user:**
   * The Start menu, dialogs, desktop menu, tray menus and Control Panel are
     English. Examples: `luna_start.rs:426,434,604`,
     `luna_dialog.rs:759-766`, `desktop_context.rs:132`, the `settings.py`
     section tables at lines 26-54.
   * The calendar uses English `chrono` month names (`main.rs:6647,6679`).
   * Only the OSD and RicePop are German (`ui_language.rs:15-21`,
     `osd.rs:49-60`), so the same screen mixes German and English.
5. **Silent or surprising actions:**
   * Print copies to the clipboard only. It saves no file and gives no on-screen
     confirmation; the result goes only to stdout (`ricebowl/cli.py:930-936`).
   * An app launched through `gio launch` gives no busy feedback
     (`main.rs:8158-8193`).
   * "My Computer" opens `/`, not a list of drives (`luna_places.rs:66-69`).
   * Plugging in a USB stick produces no notification.
   * Each Control Panel click opens another window.

There is also a likely regression in `5a8528fb`. It binds bare `Super_L` to
Start and claims that labwc "fires a bare modifier on release"
(`ricebowl/de/luna_hotkeys.py:34-37`). The pinned labwc 0.7.2 source matches
key bindings only on key press (`/opt/labwc-sg5-src/src/input/keyboard.c:397-456`).
Release events are only swallowed (`:283-312`), and there is no `onRelease`
option. The same 0.7.x limit is recorded in the plan §1 and in the roadmap's
LX8 entry. No smoke script exercises `Super_L`. The likely result is that every
Win+E, Win+R or Win+L also opens Start. This was found in the source and has
not been run here.

## 2. Workflow matrix

Legend: **W** works (software path present) · **WF** works with friction ·
**M** missing · **R** risk or likely defect. *Every row is untested on
hardware.*

| Workflow | State | Evidence | What is missing / friction | Fix cost |
| --- | --- | --- | --- | --- |
| Log in | WF | `packaging/wayland/ricebowl-native.desktop`; `ricebowl-wayland-session:40-43`; `session.py:296-325` | Entry is named "Native Wayland Preview" and starts **classic**, not Luna. The user must select Luna through the CLI/Creator first. Slick-greeter listing of `wayland-sessions` untested | S (selection), M (first-run flow) |
| First-run experience | M | No first-run/welcome code (`grep -i 'first.run\|welcome'` finds only unrelated hits) | No check of missing tools, no hint about Win key / Control Panel / way back to XFCE; startup chime off by default | M |
| Log out | WF / R | `luna_dialog.rs:20-24`; `settings_backend.py:750-774` | Works after confirmation, but kills apps via `labwc --exit` without close requests; no Switch User (no DM backend) | M (graceful close) |
| Open an app | WF | Start All Programs cascade, MFU, type-to-search (LX4); `main.rs:8158-8193` | Super is now bound on press (see §1). No launch feedback, so double launches are likely. No pinning of installed apps (`native_menu.rs:1531-1543`). Quick Launch "Apps" = fuzzel | S (feedback), M (pins + Quick Launch) |
| Find a file | M | Win+F = Start Find view, apps/actions only (`luna_hotkeys.py:10`, roadmap LX8) | No file search; only via a file manager's own search | S (hand off to an installed search tool), L (native) |
| Change volume | WF | Keys: `rc.xml:22-30` (`wpctl`); OSD driven by `pactl subscribe` (`main.rs:1324-1335`); tray popup `main.rs:11464-11493` | ±5 % steps only, no slider, no scroll on the icon, no mic-mute key (ThinkPad F4), no media keys | M (slider popup), S (keys) |
| Change brightness | WF / R | Keys `rc.xml:31-36` → `brightnessctl`; OSD polls sysfs every 800 ms (`main.rs:1607-1612`) | `brightnessctl` not a dependency (`control:8-9`), so keys may silently do nothing. No brightness UI anywhere (tray or Control Panel). Polling, not event-driven | S (dep + de check row), M (slider) |
| Wi-Fi | WF | Tray: toggle + "Network Connections…" (`main.rs:11437-11462`); Control Panel scan/connect/password/enterprise/VPN import (`settings.py:1376-1528`) | 3–4 clicks plus a new process to join a network. Two buttons per network. No hidden-SSID entry. No NM secret agent, so re-authentication and VPN prompts fail. No signal list in the tray | M (tray network list), M (secret agent via autostart decision) |
| Bluetooth | WF / M | Control Panel power on/off, connect paired devices (`settings.py:1778-1807`) | **Pairing is missing** ("handled by a Bluetooth agent", `:1792`; none is started). No tray icon. No battery level for headsets | M (agent: autostart blueman or a native agent), S (tray widget) |
| Display (resolution/scale/position) | WF | `settings.py:1900-2019`, 18 s guarded trial | Lasts only for this session; persistence is an opt-in trial to confirm at every login. Position is raw X/Y spin boxes. Depends on `wlr-randr` (not declared). HiDPI scale is lost at each login | M (auto-apply exact-match layout), M (drag arrangement) |
| Keyboard (repeat) | WF | `settings.py:1830-1835`; `preferences.py:176-194` | Next login only | S (labwc `--reconfigure` live apply) |
| Language / keyboard layout | WF | `keyboard_layout.py` reads `/etc/default/keyboard` or `localectl` into `XKB_DEFAULT_*` (`session.py:391-393`) | Layout cannot be changed in the UI; no layout indicator or switcher. Shell UI mostly English (§1) | M (layout page + indicator), L (German catalog) |
| Mouse / touchpad / TrackPoint | WF | `settings.py:1830-1835`; `preferences.py:187-193` | Next login only. One speed for TrackPoint and touchpad. No disable-while-typing, scroll method or middle-button emulation choices | S (live apply), S (more libinput keys) |
| Sound device (output/input) | WF | Control Panel audio page (`settings.py:1632-1776`, `audio_devices.py`) | 4 clicks plus a new process; no output switch in the tray popup | S (tray rows) |
| Connect a USB stick | M / WF | No udisks code; "My Computer" → `/` (`luna_places.rs:66-69`) | No notification, no automount, no drive list. Works only through a file manager sidebar if one with GVfs is installed (none is a dependency) | M (udisks2 event watch + balloon + "Open"), S (My Computer → `computer:///` when supported) |
| Print | WF | Start "Printers and Faxes" enabled only with a CUPS queue + printer tool (feature plan LX4) | Printing from apps is CUPS/toolkit-owned. Adding a printer needs `system-config-printer`. No job/queue feedback in the shell. Untested with a real queue | S (recommend tool), P2 |
| Suspend / resume | W (untested) | Turn Off → Stand By via logind after lock (`settings_backend.py:705-747`); swayidle `before-sleep` lock (`session.py:1179-1183`); lid = logind default | No idle suspend, no suspend-on-low-battery from the session. Resume output refresh exists for Waybar only; native panel reflows itself | M (with power policy) |
| Lock / unlock | W (untested) | Win+L (`rc.xml:12`), Start footer Lock (`luna_start.rs:415-422`), Luna swaylock argv (`lock.py:24-62`) | Idle lock fixed at 600 s with no setting. Screen never turns off while locked. Fingerprint depends on PAM `swaylock` config (untested) | S (timeout setting), S (screen off via `wlopm`; labwc 0.7.1 exports `wlr_output_power_manager_v1`) |
| Shut down / restart | W / R | Turn Off dialog with logind `Can*` states (LX3) | No graceful close of apps. The power key probably powers off without a dialog (no `handle-power-key` inhibitor) | M |
| Switch windows | W | Taskbar tasks + icons + right-click Minimize/Restore/Close (`task_menu.rs:4-25`); labwc Alt+Tab; Win+M / Win+Shift+M | Alt+Tab is a text list (labwc 0.7 platform limit, D1). Task menu has Restore/Minimize/Maximize/Close (done, labwc smoke); middle-click closes; Start and clock tooltips; tray volume wheel and 2 % steps; one settings window per login | done (Lane A) |
| Multi-monitor | WF (owner: several days of daily use on an i7 7770 / RX 560 PC without crashes, 30 Dec 2026; hot-plug untested) | Mirror panels on non-primary outputs (`main.rs:1523-1528`); output hotplug handling (roadmap SG1 26 Nov) | Layout not persisted (see Display); no "extend/duplicate" choice; no per-monitor taskbar policy | M |
| Clipboard | W | Native Wayland and Xwayland selection via labwc; optional RiceClip history | History is opt-in with no default hotkey; `wl-clipboard` only Recommends | S |
| Screenshot | WF / R | Print / Shift+Print → `de shot --clipboard` (`rc.xml:16-21`; `capture.py:135-158`) | Clipboard only, never saved to `~/Pictures`. No visible confirmation. `grim`/`slurp` not declared. No window-capture mode | S |
| Notifications | W | Mako with Luna balloons (LX7, `session.py:1215-1263`), RicePop history in Start and Control Panel, DND | Balloon style follows the login rice, not a live switch | P2 |
| Default apps | WF | Start Internet/E-mail read `mimeapps.list` (LX4) | No UI to change the browser, mail client, file manager or terminal (`foot` is fixed) | M |
| Power settings | WF | Control Panel power page: battery text, power profile, Lock, Suspend (`settings.py:2193-2249`) | No screen-off, idle lock, idle suspend, lid or power-key settings. No low-battery warning. Battery read via sysfs once a minute (feature plan LX5) | M |
| Updates | M | No update code; `mintupdate`'s XDG autostart is not processed | User is never told about updates in this session | S (with XDG-autostart decision), else M |

## 3. Friction list with concrete fixes

| # | Friction | Fix | Cost |
| --- | --- | --- | --- |
| F1 | Mouse, keyboard, taskbar, clock and accessibility changes need a re-login | Write the private rc.xml and run `labwc --reconfigure` (input, repeat). RicePlate re-reads `luna-taskbar.json` and `luna-panel.json` on a fixed private IPC request. Change button text to "Apply". Keep next-login wording only where a restart is unavoidable (GTK env) | M |
| F2 | Display scale/layout forgotten at each login | Auto-apply a saved layout only when the connected outputs match it exactly (same names, same modes available), with the existing 18 s guard on first apply only | M |
| F3 | Volume is ±5 % steps | Tray popup slider (drag, arrow keys, scroll) plus scroll-on-icon; output device rows in the same popup | M |
| F4 | Wi-Fi needs a new Control Panel window | Tray network popup lists visible networks (cached `nmcli` scan, bounded) with a password prompt; "Network Connections…" stays for advanced settings | M |
| F5 | Every tray deep link starts a new Python process | Single-instance Control Panel (D-Bus name or private socket) that switches page in the existing window | S |
| F6 | No Bluetooth or brightness in the tray | Add `bluetooth` and `brightness` panel widgets (shared adapters exist: `bluetooth_dbus.py`, `brightness.rs`) | S each |
| F7 | Can't pin own apps | Allow `desktop:<id>` entries in private pins (schema bump + migration), "Pin to Start menu" and "Add to Quick Launch" in the Start right-click menu; Quick Launch reads the same private list | M |
| F8 | Desktop `.desktop` shortcuts are dead | Launch a Desktop `.desktop` only if it resolves to an installed application ID, or the user confirms once ("Trust and launch"), stored as a private allow-list. Never run `Exec` from an unknown file | M |
| F9 | Mixed English/German | German catalog for every Luna shell string (Rust `ui_language`, Python Control Panel), XP-era German wording ("Arbeitsplatz", "Eigene Dateien", "Abmelden", "Ausschalten"), locale month names via `chrono` `unstable-locales` or a fixed table | L |
| F10 | Screenshot gives no feedback and is not saved | Print = save to `XDG_PICTURES_DIR/Screenshots/…png` and copy; RicePop balloon "Screenshot saved" with Open action; Shift+Print region; Alt+Print active window via labwc geometry | S |
| F11 | App launch gives no feedback | Show a "Starting <app>…" pressed task placeholder for up to 5 s, or a busy cursor on the panel surface, until a new toplevel with the matching `app_id` appears | S |
| F12 | "My Computer" opens `/` | Open `computer:///` when the default `inode/directory` handler is GVfs-aware; otherwise `/media/$USER` plus `/` | S |
| F13 | Quick Launch "Apps" opens the foreign-looking fuzzel | Map "Apps" to Start's All Programs view; keep fuzzel for Win+Space | S |
| F14 | Terminal fixed to `foot` | Use `x-terminal-emulator` (Debian alternative) when present, otherwise `foot` | S |
| F15 | Wi-Fi list has two buttons per network | One row per network, click → connect or ask for a password when required | S |
| F16 | No mic-mute or media keys | Bind `XF86AudioMicMute` (`wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle`) and `XF86AudioPlay/Next/Prev` (MPRIS via the existing player adapter) | S |
| F17 | Clock has no date tooltip | Tooltip primitive (open since LX5) | S |
| F18 | Brightness OSD polls sysfs every 800 ms | Use udev `backlight` change events (netlink), no timer | S |

## 4. Prioritized work packages

All packages follow the same rules. They are opt-in Luna/native-session
only, leave XFCE untouched, keep `[skip ci]` commits, and need a local CI
receipt (`docs/de-integration-governance.md`). They need smokes on labwc
0.7.1 and 0.7.2 where the compositor is involved. They carry no hardware
claims. Shared hotspots (`main.rs`, `session.py`, `recipes.py`,
`settings.py`) stay with the integration lane.

### P0: blockers for daily use

| ID | Package | Contents | Cost | Needs decision |
| --- | --- | --- | --- | --- |
| P0-0 | Super_L check | Verify bare `Super_L` on labwc 0.7.1/0.7.2 with a `wtype` smoke (Win+E must not also open Start). If it fires on press, remove the binding again and restore the "Super alone impossible on 0.7.x" note | S | D6 |
| P0-1 | Luna reachable on first run | Offer shipped presets in the Appearance list (`settings.py:2355-2363`). Show the active rice even when it is not in the list. Either a separate "RiceBowl XP Luna" session entry, or Luna as the native entry's default when no selection exists | S | D2 |
| P0-2 | Runtime dependencies | Declare `brightnessctl`, `grim`, `slurp`, `wlr-randr`, `wl-clipboard`, a polkit agent and a GVfs file manager (Depends or Recommends). Add `de check` rows that name each missing tool and the feature it disables | S | D5 |
| P0-3 | Power and idle policy | swayidle: screen off (`wlopm`, labwc 0.7.1 exports output-power-management), lock, suspend on battery after an idle timeout; idle inhibit already honoured by labwc. Low-battery balloon (UPower `WarningLevel` or sysfs threshold) with "Stand By" action. `handle-power-key` inhibitor + `XF86PowerOff` → Turn Off dialog. Power page: timeouts and lid/power-key choices | M | D3 |
| P0-4 | Session services | Make `ricebowl-session.target` bind `graphical-session.target` (`BindsTo` + `Before`). Process XDG autostart, honouring `OnlyShowIn`/`NotShowIn` for `XDG_CURRENT_DESKTOP=RiceBowl:labwc:wlroots` (systemd `xdg-desktop-autostart.target` or a bounded runner). This brings back nm-applet (secret agent; SNI icon), blueman-applet (pairing), mintupdate and user autostarts. Find the polkit agent under its distribution paths, not only `PATH` | M | D1 |
| P0-5 | Safe Log Off / Turn Off | Before `labwc --exit` or logind, ask every toplevel to close via foreign-toplevel `close`, wait (bounded), and list the windows that refused ("Waiting for: Text Editor") with Cancel / End now | M | D4 |
| P0-6 | Physical trial | Run `docs/laptop-trial-plan.md` on the ThinkPad after P0-0..P0-5; fill `docs/xp-luna-first-acceptance.md`. No other package may be called "daily-drivable" before this | — (owner time) | D9 |

### P1: comfort (removes the "cumbersome" feeling)

| ID | Package | Covers | Cost |
| --- | --- | --- | --- |
| P1-1 | Live-applied settings | F1 (input, repeat, taskbar, clock) | M |
| P1-2 | Display persistence + arrangement | F2, multi-monitor | M |
| P1-3 | Tray controls | F3, F4, F6, sound-device rows, F15 | M |
| P1-4 | Single-instance Control Panel | F5 | S |
| P1-5 | German shell catalog | F9 | L |
| P1-6 | Own apps everywhere | F7, F8, F13, F14 | M |
| P1-7 | Feedback for actions | F10, F11, USB balloon + "Open" (udisks2 events), F12 | M |
| P1-8 | Keyboard layout page + indicator | Layout list (de, de-nodeadkeys, us…), switch key, panel indicator; session-only XKB, never `/etc` | M |
| P1-9 | ThinkPad keys | F16, separate TrackPoint vs touchpad speed, disable-while-typing | S |

### P2: polish

| ID | Package | Cost |
| --- | --- | --- |
| P2-1 | File search hand-off (Win+F "Search for files…" to an installed search tool) | S |
| P2-2 | Default-apps page (browser, mail, file manager, terminal via `mimeapps.list`/alternatives, user-level only) | M |
| P2-3 | Clock tooltip, task-menu Maximize, scroll-on-volume | S |
| P2-4 | Event-driven brightness OSD (F18), UPower battery events instead of the minute tick | S |
| P2-5 | Printers: recommend `system-config-printer`, job balloon | S |
| P2-6 | Balloon style follows live switch; Alt+Tab icons only with a labwc bump (D1 of the feature plan) | S / L |

Suggested order: P0-0 → P0-2 → P0-1 → P0-4 → P0-3 → P0-5 → P0-6, then
P1-1, P1-3, P1-4, P1-7, P1-2, P1-6, P1-9, P1-8, P1-5.

## 5. Owner decisions needed

* **D1 Autostart and systemd target.** Should the native session run XDG
  autostart entries and bind `graphical-session.target`?
  * Yes: nm-applet, blueman, mintupdate and the user's autostarts come back
    with almost no new code. Some XFCE-only entries are filtered by
    `OnlyShowIn`, but third-party entries may start unexpected tools.
  * No: RiceBowl must ship its own NM secret agent, Bluetooth agent and update
    notifier (each M–L).
* **D2 What the native entry starts.** Either a dedicated "RiceBowl XP Luna"
  login entry, or the native entry defaulting to Luna when there is no saved
  selection. Neither changes XFCE or the default session.
* **D3 Default power policy.** Exact defaults are needed for:
  * screen off on AC / on battery;
  * lock delay;
  * idle suspend on battery (and whether on AC);
  * power-key action (dialog vs suspend);
  * whether the session may take logind `handle-power-key` and
    `handle-lid-switch` inhibitors while it runs.

  Proposal: screen off 5 min on battery and 10 min on AC, lock 10 min,
  suspend after 20 min on battery only, power key opens the Turn Off dialog,
  lid left to logind.
* **D4 Graceful close.** Is it acceptable that Log Off and Turn Off can be
  blocked by an app that refuses to close, with an "End now" override?
* **D5 Dependency level.** For `brightnessctl`, `grim`, `slurp`, `wlr-randr`,
  `wl-clipboard`, `wlopm`, a polkit agent and a file manager, choose
  `Depends` or `Recommends`. Also, is `wlopm` acceptable (check that it is
  packaged for Ubuntu 24.04 / Mint 22)?
* **D6 Bare Super.** If P0-0 confirms press-time firing on labwc 0.7.x, choose
  one: drop it (Ctrl+Esc stays), or revisit the feature-plan decision D1
  (labwc ≥ 0.8 has release bindings).
* **D7 Desktop `.desktop` trust model** for F8: installed-ID match only, or a
  one-time user confirmation stored privately.
* **D8 German wording.** Use XP-era German terms ("Arbeitsplatz", "Eigene
  Dateien") or modern Linux terms ("Computer", "Dokumente")? Is German the
  only additional catalog for now?
* **D9 Trial gate.** Confirm that no "daily-drivable" claim is made before the
  physical ThinkPad pass (P0-6) records PASS for login, lock/unlock,
  suspend/resume, power key, Wi-Fi re-auth, Bluetooth pairing, brightness
  keys, external monitor and USB stick.

## 6. Not verified here (must be checked on the ThinkPad)

These need the physical device:

* the display manager (slick-greeter) listing the session;
* logind `HandlePowerKey` and the lid defaults on Mint 22;
* which polkit agent binary exists and where;
* whether `brightnessctl` is installed and can write without root;
* whether the ThinkPad firmware handles the brightness keys itself;
* the fingerprint PAM setup for swaylock;
* real suspend, resume and the lock before suspend;
* the battery path through sysfs;
* Bluetooth audio;
* external-monitor hotplug and HiDPI scale;
* a USB stick through the file manager;
* printing to a real CUPS queue;
* Orca;
* whether bare `Super_L` behaves as the source reading predicts.

No result in this audit replaces those checks.
