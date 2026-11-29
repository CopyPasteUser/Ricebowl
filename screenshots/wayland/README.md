# RiceBowl · Native Wayland screenshots

[← RiceBowl](../../README.md) · [Wayland setup](../../WAYLAND.md) ·
[XP Luna parity](../../WAYLAND_XP_LUNA_PARITY.md) · [XFCE/X11 gallery](../current/README.md)

RiceBowl's Wayland desktop is an **opt-in preview built on labwc**; the XFCE/X11
desktop stays the supported default. Every image here is a **real frame** from a
**headless labwc** compositor (pixman renderer, virtual pointer and keyboard) running
the real native `riceplate-native` binary and real clients (RiceSpice, RicePop with
Mako 1.11, Rice Creator, foot, Thunar). Nothing is a mockup, drawn or retouched.
This is **not physical-hardware evidence** and not a claim of finished Windows XP
fidelity. No hardware, GPU, IME, mixed-DPI or login-session result is implied.

Several harnesses run with no wallpaper (a black desktop). That is the harness, not the
rice: each caption says when that applies.

## Gallery (28 Nov 2026 set, main@b686ba2; Luna re-capture below)

45 images remain from the 28 Nov set, all captured on 28 Nov 2026 from `main` at
[`b686ba2`](https://github.com/CopyPasteUser/Ricebowl/commit/b686ba2f1c71e6807a6dac9e6d540981574f1419)
(plus the capture hooks added in the commit that adds them) with labwc 0.7.1 (the Run-field
frames use the 0.7.2 IME build from the SG5 pin). Per-image script, exact command, source PNG
and SHA-256, rice, size, scale, crop and capture time are in
[`gallery-20261128-provenance.json`](gallery-20261128-provenance.json). Frames are 1366×768 at
scale 1.0 unless the caption says otherwise.

### XP Luna desktop, Start menu and popups

All with the `xp-luna-columns` rice.

| Find (1024×768) |
| :---: |
| [![Find page with results 1 to 4 of 12](luna-start-find-20261128.webp)](luna-start-find-20261128.webp) |
| Find page, results 1–4 of 12 (28 Nov; taskbar is the earlier 40 px one). |

| Saved (1024×768) | Calendar |
| :---: | :---: |
| [![Saved page showing one pinned action, My Computer](luna-start-saved-20261128.webp)](luna-start-saved-20261128.webp) | [![Calendar popup for November 2026 with the 28th highlighted](luna-calendar-20261128.webp)](luna-calendar-20261128.webp) |
| Saved page after pinning "My Computer" with a right click. | Taskbar calendar popup, November 2026. |

| Tray clock popup | Shortcut context menu |
| :---: | :---: |
| [![Date and Time tray popup with Adjust Date/Time and Taskbar Properties](luna-tray-popup-20261128.webp)](luna-tray-popup-20261128.webp) | [![Context menu of the Recycle Bin shortcut: Open, Next display, All displays, Reset position, Properties](luna-shortcut-context-20261128.webp)](luna-shortcut-context-20261128.webp) |
| Tray clock popup: Adjust Date/Time…, Taskbar Properties…. | Right-click menu of the Recycle Bin shortcut. |

| Shortcut Properties | Help and Support |
| :---: | :---: |
| [![Read-only Properties dialog for the Recycle Bin shortcut](luna-shortcut-properties-20261128.webp)](luna-shortcut-properties-20261128.webp) | [![Help and Support dialog](luna-help-support-20261128.webp)](luna-help-support-20261128.webp) |
| Read-only Properties dialog (Recycle Bin, virtual folder). | Help and Support dialog. |

| Run dialog |
| :---: |
| [![Run dialog with abcd typed through a virtual keyboard](luna-run-dialog-20261128.webp)](luna-run-dialog-20261128.webp) |
| Run dialog with "abcd" typed by a virtual keyboard. |

### XP Luna file desktop

The XDG file-desktop harness runs the Luna recipe **without a wallpaper** and substitutes the
folder opener with an argv-recording test shim; no file manager window is pictured.

| Before | External file appears |
| :---: | :---: |
| [![Luna desktop icons before an external file is created](luna-file-desktop-before-20261128.webp)](luna-file-desktop-before-20261128.webp) | [![A file created outside RiceBowl shown as a desktop icon](luna-file-desktop-live-20261128.webp)](luna-file-desktop-live-20261128.webp) |
| Icons before the external change. | A file created outside RiceBowl appears live. |

| Icon selected | Folder added |
| :---: | :---: |
| [![A desktop file icon selected with the pointer](luna-file-desktop-selected-20261128.webp)](luna-file-desktop-selected-20261128.webp) | [![A new folder icon on the desktop and a Could not open item notice](luna-file-desktop-folder-20261128.webp)](luna-file-desktop-folder-20261128.webp) |
| File icon selected with the pointer. | A new folder icon after a double click; the top-right "Could not open item" notice is what this harness (test opener shim) shows. |

### Chrome rice

The built-in `chrome` recipe sets no wallpaper, so the desktop is black.

| Apps launcher | Bottom bar with real windows |
| :---: | :---: |
| [![Chrome rice Apps launcher (fuzzel) listing installed applications over a black desktop](chrome-launcher-20261128.webp)](chrome-launcher-20261128.webp) | [![Chrome rice bottom bar listing a foot terminal and a Thunar window](chrome-taskbar-windows-20261128.webp)](chrome-taskbar-windows-20261128.webp) |
| Apps launcher (fuzzel) listing real desktop entries, including the "RiceBowl CI Chrome Witness" test entry. | Real foot and Thunar windows listed in the centred task area. |

### Visible failure notices and multiple outputs

Black desktops here are the SG1 harness (no wallpaper).

| Chrome tray failure | Luna Run failure |
| :---: | :---: |
| [![Chrome rice with a visible Tray, App did not respond failure notice at the top right](chrome-failure-notice-20261128.webp)](chrome-failure-notice-20261128.webp) | [![Luna Run dialog with the typed path and a red Program missing or denied line](luna-run-failure-20261128.webp)](luna-run-failure-20261128.webp) |
| Failure notice "Tray / App did not respond" after a failing tray provider. | The Run dialog stays open with "Program missing or denied" for a non-executable file. |

| Two outputs: first | Two outputs: second |
| :---: | :---: |
| [![First of two outputs with the Start menu open](luna-multi-output-first-20261128.webp)](luna-multi-output-first-20261128.webp) | [![Second of two outputs with the Start menu open](luna-multi-output-second-20261128.webp)](luna-multi-output-second-20261128.webp) |
| First output (grim `-o`), Start menu open. | Second output, Start menu open; its taskbar also lists a Bulk Rename window. |

### RiceSpice settings with denied and unavailable states

Real GTK RiceSpice windows under labwc, cropped to the window (crop recorded in the provenance
file). The provider calls are the smoke's private test providers, so states are forced on purpose.

| Network: denied | Sound: unavailable |
| :---: | :---: |
| [![RiceSpice Network page with a Permission denied status line](settings-network-denied-20261128.webp)](settings-network-denied-20261128.webp) | [![RiceSpice Sound page saying PulseAudio is not running](settings-sound-unavailable-20261128.webp)](settings-sound-unavailable-20261128.webp) |
| Status line: "Permission denied: the system did not authorize this change; nothing was changed". | "Audio devices unavailable: PulseAudio is not running"; no fake devices. |

| Bluetooth: unavailable | Luna Control Panel: busy |
| :---: | :---: |
| [![RiceSpice Bluetooth page saying BlueZ is not running](settings-bluetooth-unavailable-20261128.webp)](settings-bluetooth-unavailable-20261128.webp) | [![Luna-styled Control Panel Taskbar and Start Menu page with a Working with system services line](settings-luna-control-panel-busy-20261128.webp)](settings-luna-control-panel-busy-20261128.webp) |
| "Unavailable or denied: BlueZ is not running". | Taskbar and Start Menu page showing "Working with system services…" while a provider call is pending. |

### RicePop notifications and OSD

RicePop inbox driven by a **real Mako 1.11** and real D-Bus notifications; test
text such as "Alpha" and the `sg3-private-…` bodies is the harness's. Black desktop (no wallpaper).

| Luna inbox, live notifications | Volume OSD |
| :---: | :---: |
| [![Native RicePop inbox listing three active notifications with Mako toasts and a volume OSD](ricepop-luna-inbox-20261128.webp)](ricepop-luna-inbox-20261128.webp) | [![Luna volume OSD at 80 percent beside a Mako toast](ricepop-luna-volume-osd-20261128.webp)](ricepop-luna-volume-osd-20261128.webp) |
| Inbox "Active (3)" with the matching toasts at top right and a 70% volume OSD overlapping the first toast. | Volume OSD at 80%. |

| Brightness OSD | German inbox |
| :---: | :---: |
| [![Luna brightness OSD at 30 percent](ricepop-luna-brightness-osd-20261128.webp)](ricepop-luna-brightness-osd-20261128.webp) | [![German RicePop inbox: Benachrichtigungen, Aktiv, Früher](ricepop-luna-de-inbox-20261128.webp)](ricepop-luna-de-inbox-20261128.webp) |
| Brightness OSD at 30% (private test backlight device). | `luna-de`: "Benachrichtigungen", "Aktiv (1)", "Früher (0)". |

| German detail | German OSD |
| :---: | :---: |
| [![German notification detail with Aktionen and Entf Schließen](ricepop-luna-de-detail-20261128.webp)](ricepop-luna-de-detail-20261128.webp) | [![German volume OSD labelled Lautstärke at 80 percent](ricepop-luna-de-osd-20261128.webp)](ricepop-luna-de-osd-20261128.webp) |
| Detail view: "Aktionen (2) - Enter zum Ausführen", footer "Esc Liste / R Neu laden / Entf Schließen". | Volume OSD labelled "Lautstärke", 80%. |

| Arabic notification (RTL) | Hebrew notification (RTL) |
| :---: | :---: |
| [![Inbox row with an Arabic-first summary right-aligned](ricepop-luna-rtl-arabic-20261128.webp)](ricepop-luna-rtl-arabic-20261128.webp) | [![Inbox row with a Hebrew summary right-aligned](ricepop-luna-rtl-hebrew-20261128.webp)](ricepop-luna-rtl-hebrew-20261128.webp) |
| Arabic-first summary right-aligned in its row; the toast at top right is the same notification. | Hebrew summary right-aligned in its row and toast. |

### Native Run field with Hindi, CJK and RTL text

Crops of the Run dialog from 1366×768 frames (exact dialog bounds). Text was typed through a virtual
keyboard; glyphs come from trusted system-font fallback. These four frames are from the SG5 IME
smoke on the pinned labwc 0.7.2 build.

| Hindi | CJK |
| :---: | :---: |
| [![Run field showing Hindi text](run-field-hindi-20261128.webp)](run-field-hindi-20261128.webp) | [![Run field showing Japanese text](run-field-cjk-20261128.webp)](run-field-cjk-20261128.webp) |
| Hindi text. | CJK text (日本語). |

| Arabic (RTL) | Hebrew (RTL) |
| :---: | :---: |
| [![Run field with Arabic text right-aligned and the caret at the right](run-field-arabic-rtl-20261128.webp)](run-field-arabic-rtl-20261128.webp) | [![Run field with Hebrew text right-aligned and the caret at the right](run-field-hebrew-rtl-20261128.webp)](run-field-hebrew-rtl-20261128.webp) |
| Arabic, right-aligned, caret at the logical start. | Hebrew, right-aligned, caret at the logical start. |

### Rice Creator and imported rices

| Creator (GTK) under labwc | Live apply unavailable |
| :---: | :---: |
| [![Rice Creator GTK window with the Heritage Composer template focused](creator-gtk-heritage-composer-20261128.webp)](creator-gtk-heritage-composer-20261128.webp) | [![Rice Creator showing Live change unavailable, no responsive supervisor](creator-gtk-live-apply-unavailable-20261128.webp)](creator-gtk-live-apply-unavailable-20261128.webp) |
| Rice Creator under labwc with Heritage Composer focused by keyboard (1600×900 output). | Creator status line: "Live change unavailable: No responsive RiceBowl live Wayland supervisor" (no supervised session in this run). |

| Heritage Composer applied | Heritage Composer menu |
| :---: | :---: |
| [![Imported Heritage Composer rice applied on a teal desktop](heritage-composer-applied-20261128.webp)](heritage-composer-applied-20261128.webp) | [![Heritage Composer launcher menu open](heritage-composer-menu-20261128.webp)](heritage-composer-menu-20261128.webp) |
| Imported `heritage-composer-v10` applied. | Its launcher menu open. |

| Orbit Composer applied | Orbit Composer menu |
| :---: | :---: |
| [![Imported Orbit Composer rice applied on a dark wave wallpaper](orbit-composer-applied-20261128.webp)](orbit-composer-applied-20261128.webp) | [![Orbit Composer launcher menu open](orbit-composer-menu-20261128.webp)](orbit-composer-menu-20261128.webp) |
| Imported `orbit-composer-v10` applied. | Its launcher menu open (it overlaps the left widgets). |

| Orbit Composer failure notice | Orbit Studio example |
| :---: | :---: |
| [![Orbit Composer with a Command, Could not run failure notice](orbit-composer-failure-20261128.webp)](orbit-composer-failure-20261128.webp) | [![Orbit Studio example rice](orbit-studio-20261128.webp)](orbit-studio-20261128.webp) |
| "Command / Could not run" notice at top right (no wallpaper in this frame). | Orbit Studio example (`orbit-studio-v10`). |

| Heritage Modern example |
| :---: |
| [![Heritage Modern example rice](heritage-modern-20261128.webp)](heritage-modern-20261128.webp) |
| Heritage Modern example (`heritage-modern-v10`). |

### Compact and fractional-scale frames

| Compact 640×480: Orbit Composer | Compact 640×480: Heritage Composer |
| :---: | :---: |
| [![Orbit Composer on a 640 by 480 output with the menu open](orbit-composer-compact-640x480-20261128.webp)](orbit-composer-compact-640x480-20261128.webp) | [![Heritage Composer on a 640 by 480 output with the menu open](heritage-composer-compact-640x480-20261128.webp)](heritage-composer-compact-640x480-20261128.webp) |
| 640×480 output (shown at native size): compact layout, menu open inside the output, no wallpaper. | The same compact output for Heritage Composer. |

## Luna re-capture (29 Nov 2026, main@0945760)

19 images, all captured on 29 Nov 2026 from `main` at
[`0945760`](https://github.com/CopyPasteUser/Ricebowl/commit/09457603dc2fc3452b9b00088b4691adab1247b2)
with labwc 0.7.1, after the LX1–LX7 visual changes (Luna window chrome, 30 px taskbar with app
icons, native XP Start menu at output resolution, power dialogs, balloons, desktop and task-button
menus). They replace the 28 Nov frames of the Luna desktop, Start menu (and its 1.25 variant),
All Programs, taskbar-with-windows and window frames, which showed the old chrome. Per-image
script, exact command, source PNG and SHA-256, size, scale and capture time are in
[`gallery-20261129-provenance.json`](gallery-20261129-provenance.json). Everything else in
this page keeps its 28 Nov date and provenance; the 28 Nov Luna popups, file-desktop, multi-output,
RicePop and Run frames still show the earlier 40 px taskbar and have not been re-captured yet.
Black desktops are the smoke harnesses (no wallpaper); fixture programs are named "LX4 ...".
Frames are 1366×768 or 1024×768 as captioned.

**Platform differences (labwc owns the frame):** the Luna titlebar is a flat colour (labwc 0.7.x
has no title gradient) with 26 px button slots; Alt+Tab is labwc's text-only list (no
thumbnails); client-side-decorated apps and GTK4/libadwaita apps keep their own default theme.
Not a pixel-exact Windows XP reproduction.

| Desktop (1366×768) | Start menu (1366×768) |
| :---: | :---: |
| [![XP Luna desktop with wallpaper, icons, 30 px taskbar with Start, quick-launch icons and tray](luna-desktop-20261129.webp)](luna-desktop-20261129.webp) | [![Native XP Start menu with Internet, E-mail, programs, Places and the Lock, Log Off and Turn Off Computer footer](luna-start-menu-20261129.webp)](luna-start-menu-20261129.webp) |
| Desktop with the 30 px taskbar. | Start menu at native resolution (no wallpaper in this harness). |

| Start menu (1024×768) | Start menu, 1920×1080 at scale 1.25 |
| :---: | :---: |
| [![Start menu on a 1024 by 768 output](luna-start-menu-1024x768-20261129.webp)](luna-start-menu-1024x768-20261129.webp) | [![Start menu on a 1920 by 1080 output at 1.25 scale](luna-start-menu-scale-125-20261129.webp)](luna-start-menu-scale-125-20261129.webp) |
| Same menu on a smaller output. | Rendered sharp via fractional scale and viewporter; one headless output, mixed-DPI untested. |

| All Programs cascade (1024×768) | My Recent Documents flyout (1024×768) |
| :---: | :---: |
| [![All Programs cascade with the Accessories programs column](luna-all-programs-20261129.webp)](luna-all-programs-20261129.webp) | [![My Recent Documents flyout](luna-recent-documents-20261129.webp)](luna-recent-documents-20261129.webp) |
| Categories and programs from fixture desktop entries. | Flyout from a private `recently-used.xbel`. |

| Taskbar with real windows (1366×768) | foot window, Luna titlebar and task icon (1024×768) |
| :---: | :---: |
| [![Real foot and Thunar windows with Luna titlebars and task buttons with app icons](luna-taskbar-windows-20261129.webp)](luna-taskbar-windows-20261129.webp) | [![A foot window with the Luna titlebar and a task button with its theme icon](luna-taskbar-icon-20261129.webp)](luna-taskbar-icon-20261129.webp) |
| foot and Thunar (GTK3) on the Luna theme; the Thunar path is the harness's temporary directory. | Task button icon resolved from the icon theme. |

| Task button menu (1024×768) | Desktop right-click menu (1024×768) |
| :---: | :---: |
| [![Task button right-click menu with Minimize and Close](luna-task-button-menu-20261129.webp)](luna-task-button-menu-20261129.webp) | [![Desktop menu with Arrange Icons By, Refresh, New, Properties and Log out](luna-desktop-menu-20261129.webp)](luna-desktop-menu-20261129.webp) |
| Minimize and Close act on the window. | labwc root menu. |

| Desktop menu, New submenu | Alt+Tab |
| :---: | :---: |
| [![New submenu with Folder and Text Document](luna-desktop-menu-new-20261129.webp)](luna-desktop-menu-new-20261129.webp) | [![Alt+Tab text list of two windows](luna-alt-tab-20261129.webp)](luna-alt-tab-20261129.webp) |
| Opened by keyboard; creates a real folder or file. | Text-only switcher: labwc has no thumbnails. |

| Default labwc frame | Luna frame |
| :---: | :---: |
| [![Two foot windows in the default labwc frame](luna-window-frame-default-20261129.webp)](luna-window-frame-default-20261129.webp) | [![The same windows after switching to the Luna theme](luna-window-frame-luna-20261129.webp)](luna-window-frame-luna-20261129.webp) |
| Classic rice. | Live switch to XP Luna: flat titlebar colour, 26 px button slots. Server-side decorations only. |

| Turn Off Computer | Turn Off, Restart denied |
| :---: | :---: |
| [![Turn off computer dialog with Stand By, Turn Off and Restart](luna-turnoff-dialog-20261129.webp)](luna-turnoff-dialog-20261129.webp) | [![Turn off dialog saying Permission denied, nothing was changed](luna-turnoff-denied-20261129.webp)](luna-turnoff-denied-20261129.webp) |
| Fixture logind (no real power action). | The denial is shown; nothing changed. |

| Turn Off in a nested preview | Log Off |
| :---: | :---: |
| [![Turn off dialog with disabled power buttons in a nested preview](luna-turnoff-preview-20261129.webp)](luna-turnoff-preview-20261129.webp) | [![Log Off dialog](luna-logoff-dialog-20261129.webp)](luna-logoff-dialog-20261129.webp) |
| Buttons disabled with a stated reason. | Log Off dialog. |

| Balloon notification (1024×768) |
| :---: |
| [![XP-style notification balloon above the taskbar](luna-balloon-20261129.webp)](luna-balloon-20261129.webp) |
| A real Mako notification styled as a balloon. |

The Luna lock screen (real swaylock, flat blue with an indicator ring) is verified by pixel checks in
`scripts/smoke_luna_balloons_lock.sh` but not published: a near-uniform frame fails the gallery's
non-blank check.

## Regenerate

Run as a normal user (RiceBowl refuses root), after building
`cargo build --release --locked --bins --examples` in `components/riceplate-wayland`. One
compositor at a time. The smokes keep their frames when a `*_KEEP_DIR` variable is set:

    env XDG_RUNTIME_DIR= dbus-run-session -- sh scripts/smoke_riceplate_native.sh   # dist/riceplate-native-preview
    env XDG_RUNTIME_DIR= SG2G_KEEP_DIR=… dbus-run-session -- sh scripts/smoke_sg2_settings_gui_labwc.sh
    env XDG_RUNTIME_DIR= SG1I_STAGES="notices outputs" SG1I_KEEP_DIR=… dbus-run-session -- sh scripts/smoke_sg1_interaction_labwc.sh
    env XDG_RUNTIME_DIR= SG3_KEEP_DIR=… dbus-run-session -- sh scripts/smoke_sg3_ricepop_native_labwc.sh luna   # and luna-de; Mako 1.11 first on PATH
    RB_PATH_PREFIX=/opt/labwc-sg5 env XDG_RUNTIME_DIR= SG5_KEEP_DIR=… dbus-run-session -- sh scripts/smoke_luna_atspi.sh
    env XDG_RUNTIME_DIR= SG4_KEEP_DIR=… dbus-run-session -- sh scripts/smoke_sg4_imported_rices_labwc.sh
    env XDG_RUNTIME_DIR= SG4G_KEEP_DIR=… dbus-run-session -- sh scripts/smoke_sg4_creator_gui_roundtrip_labwc.sh
    env XDG_RUNTIME_DIR= dbus-run-session -- sh scripts/smoke_creator_gui_labwc.sh DIR
    env XDG_RUNTIME_DIR= dbus-run-session -- sh scripts/smoke_luna_window_chrome.sh                              # dist/riceplate-native-preview
    env XDG_RUNTIME_DIR= sh scripts/capture_wayland_windows_gallery.sh luna DIR   # and chrome
    env XDG_RUNTIME_DIR= python3 -m scripts.verify_wayland_creator_examples --output-dir DIR
    python3 scripts/publish_wayland_gallery.py --commit <40-hex> --source native=… --source sg2=… …
    # 29 Nov Luna set (smokes that start a compositor ran as an unprivileged user):
    sh scripts/smoke_luna_start_menu.sh DIR; sh scripts/smoke_luna_taskbar_menu.sh DIR
    sh scripts/capture_wayland_windows_gallery.sh luna DIR; sh scripts/smoke_luna_window_chrome.sh DIR
    dbus-run-session -- sh scripts/smoke_luna_power_dialog.sh   # dist/riceplate-native-preview
    sh scripts/smoke_luna_balloons_lock.sh DIR
    python3 scripts/publish_wayland_gallery.py --lx10 --commit <40-hex> --source lxstart=… --source lxwin=… \
        --source lxtask=… --source lxpower=… --source lxbal=… --source lxchrome=…

[`scripts/publish_wayland_gallery.py`](../../scripts/publish_wayland_gallery.py) converts the
kept PNGs to WebP (quality 83; RGB conversion, the recorded plain crops and WebP encoding are the
only operations) and rewrites the provenance file. The checked-in test
`tests/test_wayland_gallery.py` verifies that this README, the files and the provenance agree.
For a capture of your own running Wayland session use `scripts/capture_wayland_panel.sh
/absolute/new-capture.png` (grim required; existing files are never overwritten).

## Limits

A headless run cannot confirm physical trackpad/keyboard input, real GPU rendering, Wayland login,
audio/network hardware, suspend/resume, accessibility on devices, IME on devices, mixed-DPI or
pixel-perfect XP parity. Physical-device checks remain open in the
[release gates](../../RELEASE_1_0_GATES.md).
See also [engineering progress](../../WAYLAND_PROGRESS.md).
