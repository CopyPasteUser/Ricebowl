# Meridian Capability Map (M0-2)

Baseline commit: `761d8692bcb86faf38c7e1580e58d159466b3165` (before any M1 shell refactoring).

This document inventories every occurrence of the literal `"xp-luna-columns"` across
the repository, groups all runtime behavioural checks in Rust and Python into named
capabilities for Phase M1 (`shell.profile` / `shell.features`), and accounts for every
indirect constant check (`LUNA_RECIPE_ID`, `RICE_ID`) as well as registry definitions,
unit-test fixtures, scripts, examples and docs.

## Reconciliation with `git grep -c '"xp-luna-columns"'`

| Category | Rows | Notes |
| --- | ---: | --- |
| Runtime literal comparisons (Rust & Python) | 109 | Replaced by `recipe.has(Feature::…)` / `recipe.has_feature("…")` in M1-2 |
| Production registry, defaults & constants (Rust & Python) | 11 | Kept in profile/preset registry or removed once indirect constants migrate |
| Embedded Rust `#[cfg(test)]` fixtures | 76 | Test inputs loading the XP Luna recipe |
| **Subtotal: Rust & Python source (`components/riceplate-wayland/src/`, `macrice/`)** | **196** | Matches `git grep -c '"xp-luna-columns"' -- components/riceplate-wayland/src macrice/` |
| Non-source files (`examples/`, `tests/`, `scripts/`, `screenshots/`, `docs/`) | 155 | Recipe asset, test suite, smoke drivers, gallery provenance, roadmap |
| **Grand total (baseline tree, excluding this file)** | **351** | Matches `git grep -c '"xp-luna-columns"'` across baseline `761d8692bcb8` |

In addition, Section 3 lists **6** indirect runtime comparisons that compare against `LUNA_RECIPE_ID` or `RICE_ID` (which alias `"xp-luna-columns"`) and must also be migrated in M1-2.

## 1. Named Behaviour Groups (target `shell.features` for M1)

| Behaviour name | Runtime literal checks | Indirect constant checks | Total | Summary |
| --- | ---: | ---: | ---: | --- |
| `clock.luna_format` | 9 | 0 | 9 | 12/24h clock format, proportional right-aligned layout, focus target, right-click menu, double-click/Enter → Date & Time Properties |
| `desktop.xp_icons` | 30 | 0 | 30 | Desktop canvas layer, grid snap/cell freeze, multi-select & double-click open, focus lease, XP label shadow & cobalt pill, dimensional file icons |
| `dialogs.xp_session` | 3 | 0 | 3 | Private desktop IPC socket (`riceplate-luna-desktop.sock`), desktop command dispatch, guarded close-all-windows |
| `hotkeys.luna` | 2 | 0 | 2 | Generated labwc XP Luna hotkey bindings (`luna_hotkeys.py`) at startup and live switch |
| `menu.xp_context_menus` | 9 | 0 | 9 | Task button right-click menu, desktop canvas/shortcut/file right-click menus (`Menu`/`Shift+F10`), labwc fallback `root-menu`/`client-menu` |
| `start_menu.columns` | 7 | 3 | 10 | Start menu recents frequency persistence, smooth upscaling, Start app context menu, Luna Control Panel & places launchers |
| `taskbar.quick_launch` | 5 | 0 | 5 | 32 px Quick Launch icon buttons, owner-private pin list, show/hide option, XP hover/press bevels |
| `taskbar.xp_chrome` | 19 | 0 | 19 | 3-zone cobalt taskband, Start capsule, XP task buttons + 16 px app icons, hover/press visuals, tooltips, 3 px auto-hide strip, live prefs watcher |
| `tray.status_cards` | 21 | 2 | 23 | 28 px/70 px tray icons, Overlay status cards (Volume/Network/Power/Bluetooth/Notifications), keyboard layout indicator, SNI `nm-applet` dedup, wheel volume, XP balloon OSD |
| `typography.proportional_ui` | 4 | 0 | 4 | Proportional TrueType text measurement, fitting, and bidi rendering on panel and popup surfaces |
| `window_chrome.luna` | 0 | 1 | 1 | Labwc `RiceBowl-Luna` openbox-3 titlebar theme (also drives `lock.xp_scene` via `window_chrome.session_shows_luna`) |
| **Total** | **109** | **6** | **115** | |

> Note on `lock.xp_scene`: `macrice/de/lock.py` does not compare the recipe id directly; it checks `window_chrome.session_shows_luna(env)`, which reads the active labwc theme written when `window_chrome.uses_luna_theme(recipe)` was true (`macrice/de/window_chrome.py:141`). In M1, `lock.xp_scene` is paired with the profile's lock-scene dispatch so Meridian can select its own lock scene in M8-4.

## 2. Runtime Literal Comparisons in Rust & Python

Total rows: **109**.

| File | Line | Behaviour | What it does |
| --- | ---: | --- | --- |
| `components/riceplate-wayland/src/main.rs` | 602 | `clock.luna_format` | Load owner-private 12h/24h clock format (`luna_clock::load`) instead of fixed 24h |
| `components/riceplate-wayland/src/main.rs` | 607 | `taskbar.xp_chrome` | Load owner-private taskbar options (`luna_taskbar::load`: auto-hide, quick launch) |
| `components/riceplate-wayland/src/main.rs` | 615 | `tray.status_cards` | Load real switchable keyboard layout state (`luna_keyboard::load`) for tray indicator |
| `components/riceplate-wayland/src/main.rs` | 627 | `tray.status_cards` | Inject notification bell tray widget when Start menu defines Notifications row |
| `components/riceplate-wayland/src/main.rs` | 640 | `taskbar.quick_launch` | Hide Quick Launch action buttons when disabled in taskbar options |
| `components/riceplate-wayland/src/main.rs` | 644 | `taskbar.quick_launch` | Load owner-private Quick Launch pin list and resolve `desktop:` app labels |
| `components/riceplate-wayland/src/main.rs` | 662 | `tray.status_cards` | Strip `Widget::Bluetooth` from panel sections when no real adapter is present |
| `components/riceplate-wayland/src/main.rs` | 902 | `desktop.xp_icons` | Create primary `desktop_canvas` layer surface beneath desktop icons for selection/context menu |
| `components/riceplate-wayland/src/main.rs` | 1341 | `taskbar.xp_chrome` | Arm inotify live-prefs watcher (`arm_live_prefs`) at startup |
| `components/riceplate-wayland/src/main.rs` | 1353 | `dialogs.xp_session` | Bind private desktop IPC socket (`luna_desktop_ipc::bind`) for hotkeys and dialogs |
| `components/riceplate-wayland/src/main.rs` | 1983 | `taskbar.xp_chrome` | Arm inotify live-prefs watcher lazily once private settings directory appears |
| `components/riceplate-wayland/src/main.rs` | 3328 | `desktop.xp_icons` | Guard `open_shortcut_keyboard_focus` bounded focus lease surface |
| `components/riceplate-wayland/src/main.rs` | 4085 | `desktop.xp_icons` | Pass Luna grid-placement flag into `reflow_file_layers` |
| `components/riceplate-wayland/src/main.rs` | 4228 | `start_menu.columns` | Persist updated Start menu launch frequency (`menu_recents::save`) after reaped app launch |
| `components/riceplate-wayland/src/main.rs` | 4537 | `taskbar.xp_chrome` | Gate taskbar hover tooltips (`show_tooltip`) for Start, clock, and tray items |
| `components/riceplate-wayland/src/main.rs` | 4740 | `menu.xp_context_menus` | Gate XP task button right-click context menu (`open_task_menu`) |
| `components/riceplate-wayland/src/main.rs` | 4786 | `taskbar.quick_launch` | Gate `quick_launch_id` lookup for Quick Launch slot actions |
| `components/riceplate-wayland/src/main.rs` | 4804 | `start_menu.columns` | Gate Start menu app right-click context menu (`open_start_app_menu`) |
| `components/riceplate-wayland/src/main.rs` | 5119 | `menu.xp_context_menus` | Gate desktop file icon right-click context menu (`open_file_context`) |
| `components/riceplate-wayland/src/main.rs` | 5380 | `taskbar.xp_chrome` | Emit Luna auto-hide collapse trace log in `maybe_collapse_luna_panel` |
| `components/riceplate-wayland/src/main.rs` | 5506 | `dialogs.xp_session` | Gate orderly close-all-windows flow (`start_window_close`) |
| `components/riceplate-wayland/src/main.rs` | 5646 | `dialogs.xp_session` | Gate private desktop IPC command dispatch (`handle_luna_desktop_request`) |
| `components/riceplate-wayland/src/main.rs` | 5817 | `desktop.xp_icons` | Gate multi-selection mode handler (`select_luna_icon_mode`) |
| `components/riceplate-wayland/src/main.rs` | 5831 | `desktop.xp_icons` | Gate select-all desktop icons handler (`select_all_luna_icons`) |
| `components/riceplate-wayland/src/main.rs` | 5841 | `desktop.xp_icons` | Gate clear-all desktop icon selection (`clear_luna_selection`) |
| `components/riceplate-wayland/src/main.rs` | 6749 | `desktop.xp_icons` | Reflow icons to saved grid cells when desktop drag gesture is cancelled |
| `components/riceplate-wayland/src/main.rs` | 6833 | `desktop.xp_icons` | Gate `luna_materialize_layout` grid cell materialization for desktop icons |
| `components/riceplate-wayland/src/main.rs` | 6883 | `desktop.xp_icons` | Gate grid-cell stepping (`step_icon_to_cell`) for keyboard icon moves |
| `components/riceplate-wayland/src/main.rs` | 6913 | `desktop.xp_icons` | Gate nearest-free-cell grid snap (`snap_icon_to_grid`) on icon drop |
| `components/riceplate-wayland/src/main.rs` | 6952 | `desktop.xp_icons` | Gate freezing existing desktop file cells (`freeze_file_cells`) before drag |
| `components/riceplate-wayland/src/main.rs` | 6995 | `desktop.xp_icons` | Gate snapping dropped desktop file onto grid cell (`settle_file_on_cell`) |
| `components/riceplate-wayland/src/main.rs` | 7050 | `menu.xp_context_menus` | Gate native desktop background right-click menu (`open_desktop_root_menu`) |
| `components/riceplate-wayland/src/main.rs` | 7269 | `menu.xp_context_menus` | Gate desktop shortcut right-click context menu (`open_desktop_context`) |
| `components/riceplate-wayland/src/main.rs` | 7488 | `taskbar.xp_chrome` | Gate `panel_pointer_visual` hover/press tracking per panel surface |
| `components/riceplate-wayland/src/main.rs` | 7588 | `clock.luna_format` | AT-SPI clock accessible name: 'open Date and Time' instead of 'open calendar' |
| `components/riceplate-wayland/src/main.rs` | 7642 | `tray.status_cards` | AT-SPI accessible names/hints for Luna status tray icons |
| `components/riceplate-wayland/src/main.rs` | 7760 | `desktop.xp_icons` | Append selection state (', selected' / ', not selected') to AT-SPI desktop icon name |
| `components/riceplate-wayland/src/main.rs` | 8784 | `clock.luna_format` | AT-SPI clock activation launches Date and Time settings instead of calendar popup |
| `components/riceplate-wayland/src/main.rs` | 9194 | `clock.luna_format` | Panel keyboard Enter on Clock launches Date and Time settings instead of calendar popup |
| `components/riceplate-wayland/src/main.rs` | 9337 | `desktop.xp_icons` | Create `desktop_canvas` layer surfaces on mirrored/hotplugged outputs in `sync_mirrors` |
| `components/riceplate-wayland/src/main.rs` | 10086 | `start_menu.columns` | Persist updated Start menu launch frequency (`menu_recents::save`) on `launch_installed_app` |
| `components/riceplate-wayland/src/main.rs` | 10244 | `start_menu.columns` | Route `settings` action to `ricebowl de settings --luna` Control Panel |
| `components/riceplate-wayland/src/main.rs` | 10297 | `start_menu.columns` | Pass Luna flag to `luna_places::launch` for Documents/Computer/Pictures/Music/Trash/Files |
| `components/riceplate-wayland/src/main.rs` | 10898 | `start_menu.columns` | Use smooth proportional scaler `fit_luna_menu_pixels` for enlarged Start menus |
| `components/riceplate-wayland/src/main.rs` | 11219 | `desktop.xp_icons` | Include `desktop_selection.is_selected(index)` in desktop icon focused/selected paint state |
| `components/riceplate-wayland/src/main.rs` | 11715 | `desktop.xp_icons` | Use Luna grid layout requests (`luna_requests`) in `reflow_icons` |
| `components/riceplate-wayland/src/main.rs` | 11942 | `desktop.xp_icons` | Emit `RICEBOWL_DE_TRACE_DESKTOP` icon cell layout trace in `trace_desktop_layout` |
| `components/riceplate-wayland/src/main.rs` | 12184 | `tray.status_cards` | Gate Luna status card/menu opener (`open_luna_status_menu`) |
| `components/riceplate-wayland/src/main.rs` | 13196 | `start_menu.columns` | Pass Luna flag in `activate_start_command` for Start flyout places commands |
| `components/riceplate-wayland/src/main.rs` | 13964 | `taskbar.xp_chrome` | Enable hover/pressed `PanelPointerVisual` states in `paint_panel_pointer` |
| `components/riceplate-wayland/src/main.rs` | 13969 | `taskbar.xp_chrome` | Paint solid cobalt 3 px reveal strip when panel is auto-hidden (`height < style.height`) |
| `components/riceplate-wayland/src/main.rs` | 13983 | `tray.status_cards` | Draw keyboard focus ring around Luna notification-area status widgets |
| `components/riceplate-wayland/src/main.rs` | 14014 | `taskbar.xp_chrome` | Paint anti-aliased XP Luna green Start capsule (`luna_chrome::start_button`) |
| `components/riceplate-wayland/src/main.rs` | 14040 | `taskbar.xp_chrome` | Apply `panel_chrome::luna_launcher_finish` fallback Start finish |
| `components/riceplate-wayland/src/main.rs` | 14110 | `taskbar.quick_launch` | Paint 16 px Quick Launch glyphs with XP hover/pressed bevel (`luna_chrome::quick_launch`) |
| `components/riceplate-wayland/src/main.rs` | 14243 | `taskbar.xp_chrome` | Blit 16 px application icon on XP task buttons (`app_icons::blit`) |
| `components/riceplate-wayland/src/main.rs` | 14306 | `clock.luna_format` | Measure taskbar clock width with proportional `rice_text_width` |
| `components/riceplate-wayland/src/main.rs` | 14312 | `clock.luna_format` | Right-align taskbar clock with 11 px right padding |
| `components/riceplate-wayland/src/main.rs` | 14330 | `tray.status_cards` | Paint XP Battery tray glyph and percentage |
| `components/riceplate-wayland/src/main.rs` | 14393 | `tray.status_cards` | Paint XP Bluetooth tray glyph (hidden when no adapter; dimmed badge when off) |
| `components/riceplate-wayland/src/main.rs` | 14427 | `tray.status_cards` | Paint XP Network and Audio tray glyphs with unavailable/muted badges |
| `components/riceplate-wayland/src/main.rs` | 14517 | `tray.status_cards` | Paint XP tray overflow chevron (`panel_chrome::tray_overflow_chevron`) |
| `components/riceplate-wayland/src/main.rs` | 14690 | `tray.status_cards` | Paint non-bar OSD notices as XP yellow balloon cards (`paint_osd_balloon`) |
| `components/riceplate-wayland/src/main.rs` | 14722 | `tray.status_cards` | Fit OSD alert text with proportional TrueType face (`fit_rice_text`) |
| `components/riceplate-wayland/src/main.rs` | 14774 | `typography.proportional_ui` | Paint popup labels with proportional TrueType renderer (`draw_rice_text`) |
| `components/riceplate-wayland/src/main.rs` | 14799 | `typography.proportional_ui` | Paint RTL/bidi popup labels with proportional renderer (`draw_rice_text_in`) |
| `components/riceplate-wayland/src/main.rs` | 14820 | `tray.status_cards` | Use XP beige background and cobalt header palette in `paint_tray_popup` |
| `components/riceplate-wayland/src/main.rs` | 15094 | `tray.status_cards` | Use XP beige background and cobalt header palette in `paint_tray_menu` |
| `components/riceplate-wayland/src/main.rs` | 17574 | `desktop.xp_icons` | Omit 104x88 outer icon border on focused Luna desktop icons (label pill only) |
| `components/riceplate-wayland/src/main.rs` | 17676 | `desktop.xp_icons` | Paint cobalt rounded label pill with dotted focus ring on selected desktop icons |
| `components/riceplate-wayland/src/main.rs` | 17714 | `desktop.xp_icons` | Paint dark drop shadow under unselected desktop icon labels |
| `components/riceplate-wayland/src/main.rs` | 17766 | `desktop.xp_icons` | Paint dimensional 48 px XP desktop file/folder icons in `paint_file_icon` |
| `components/riceplate-wayland/src/main.rs` | 17979 | `taskbar.xp_chrome` | Reserve 18 px for task icon and fit proportional label in `fitted_task_label` |
| `components/riceplate-wayland/src/main.rs` | 19894 | `desktop.xp_icons` | Enable Shift+Arrow range selection on desktop icons |
| `components/riceplate-wayland/src/main.rs` | 19906 | `desktop.xp_icons` | Enable Ctrl+A select-all on desktop icons |
| `components/riceplate-wayland/src/main.rs` | 19911 | `desktop.xp_icons` | Enable Ctrl+Space toggle selection on desktop icons |
| `components/riceplate-wayland/src/main.rs` | 19915 | `menu.xp_context_menus` | Open desktop shortcut context menu on `Menu` key |
| `components/riceplate-wayland/src/main.rs` | 19919 | `menu.xp_context_menus` | Open desktop shortcut context menu on `Shift+F10` |
| `components/riceplate-wayland/src/main.rs` | 21414 | `desktop.xp_icons` | Interpret Ctrl/Shift click modifiers as Toggle/Range desktop selection |
| `components/riceplate-wayland/src/main.rs` | 21474 | `desktop.xp_icons` | Materialize layout and freeze file cells when desktop icon drag begins |
| `components/riceplate-wayland/src/main.rs` | 21498 | `desktop.xp_icons` | Require double-click (not single-click) to open desktop shortcut icons |
| `components/riceplate-wayland/src/main.rs` | 21514 | `desktop.xp_icons` | Open bounded keyboard focus surface after single-click selection release |
| `components/riceplate-wayland/src/main.rs` | 21536 | `desktop.xp_icons` | Compute drag drop coordinates from grab anchor offset on Luna desktop |
| `components/riceplate-wayland/src/main.rs` | 21554 | `desktop.xp_icons` | Reflow desktop icons when out-of-bounds drag is cancelled |
| `components/riceplate-wayland/src/main.rs` | 21652 | `taskbar.xp_chrome` | Reveal/collapse auto-hidden taskbar on pointer Enter/Motion/Leave |
| `components/riceplate-wayland/src/main.rs` | 21677 | `taskbar.xp_chrome` | Update taskbar pointer hover/press visual feedback on pointer events |
| `components/riceplate-wayland/src/main.rs` | 21723 | `tray.status_cards` | Step master volume on mouse wheel over tray volume icon |
| `components/riceplate-wayland/src/main.rs` | 21768 | `tray.status_cards` | Emit `RICEBOWL_DE_TRACE_TRAY` pointer hit receipt on panel clicks |
| `components/riceplate-wayland/src/main.rs` | 21811 | `clock.luna_format` | Open XP clock right-click status menu (`open_luna_status_menu(Widget::Clock)`) |
| `components/riceplate-wayland/src/main.rs` | 21816 | `menu.xp_context_menus` | Open XP task button right-click menu (`open_task_menu`) |
| `components/riceplate-wayland/src/main.rs` | 21832 | `taskbar.xp_chrome` | Open Taskbar Properties (`launch_luna_settings("taskbar")`) on empty taskbar right-click |
| `components/riceplate-wayland/src/main.rs` | 21878 | `clock.luna_format` | Open Date and Time Properties on taskbar clock double-click (no Win10 calendar) |
| `components/riceplate-wayland/src/panel_chrome.rs` | 44 | `taskbar.xp_chrome` | Paint 3-zone Luna cobalt taskband scanline gradient in `background` |
| `components/riceplate-wayland/src/panel_chrome.rs` | 506 | `taskbar.xp_chrome` | Delegate `task_button` painting to `luna_chrome::task_button` |
| `components/riceplate-wayland/src/panel_chrome.rs` | 562 | `taskbar.xp_chrome` | Tint minimized task button labels (`task_label_color`) for recessed appearance |
| `components/riceplate-wayland/src/panel_chrome.rs` | 581 | `taskbar.xp_chrome` | Delegate `task_button_visual` painting to `luna_chrome::task_button` |
| `components/riceplate-wayland/src/recipe.rs` | 1520 | `tray.status_cards` | Reserve 28 px width for Network/Audio/Bluetooth/Keyboard/Notifications tray glyphs |
| `components/riceplate-wayland/src/recipe.rs` | 1524 | `tray.status_cards` | Reserve 70 px width for Battery glyph + percentage |
| `components/riceplate-wayland/src/recipe.rs` | 1541 | `taskbar.quick_launch` | Reserve 32 px icon-button width for Quick Launch actions |
| `components/riceplate-wayland/src/recipe.rs` | 1625 | `tray.status_cards` | Always reserve notification-area tray icons whenever at least 1 task slot remains |
| `components/riceplate-wayland/src/recipe.rs` | 1769 | `tray.status_cards` | Return `Hit::Status(widget)` for Luna notification-area widgets in `hit` |
| `components/riceplate-wayland/src/task_navigation.rs` | 38 | `tray.status_cards` | Include notification-area status widgets in panel keyboard focus targets |
| `components/riceplate-wayland/src/task_navigation.rs` | 42 | `clock.luna_format` | Include taskbar Clock in panel keyboard focus targets |
| `components/riceplate-wayland/src/text_render.rs` | 65 | `typography.proportional_ui` | Measure text width using loaded TrueType face in `rice_text_width` |
| `components/riceplate-wayland/src/text_render.rs` | 89 | `typography.proportional_ui` | Fit ellipsized text using TrueType exact advance model in `fit_rice_text` |
| `macrice/de/recipes.py` | 1642 | `menu.xp_context_menus` | Generate XP desktop `root-menu` (Arrange Icons By, Refresh, New, Properties) in labwc `menu.xml` |
| `macrice/de/recipes.py` | 1698 | `menu.xp_context_menus` | Generate XP window `client-menu` (Restore/Move/Size/Minimize/Maximize/Close) in labwc `menu.xml` |
| `macrice/de/session.py` | 238 | `hotkeys.luna` | Inject `luna_hotkeys.render` keybindings into initial generated labwc `rc.xml` |
| `macrice/de/session.py` | 1196 | `hotkeys.luna` | Inject `luna_hotkeys.render` keybindings into live-switched labwc `rc.xml` |

## 3. Indirect Constant Comparisons (`LUNA_RECIPE_ID` / `RICE_ID`)

Total rows: **6** (must also be migrated to feature checks in M1-2).

| File | Line | Behaviour | What it does |
| --- | ---: | --- | --- |
| `components/riceplate-wayland/src/luna_popups.rs` | 486 | `tray.status_cards` | `if recipe_id == LUNA_RECIPE_ID`: select `Layer::Overlay` for Luna tray popups |
| `components/riceplate-wayland/src/main.rs` | 725 | `tray.status_cards` | `recipe.id == luna_popups::LUNA_RECIPE_ID`: hide duplicate `nm-applet` SNI icon |
| `components/riceplate-wayland/src/menu_recents.rs` | 166 | `start_menu.columns` | `if id != RICE_ID`: restrict recents file path to XP Luna |
| `components/riceplate-wayland/src/menu_recents.rs` | 198 | `start_menu.columns` | `if id != RICE_ID`: restrict frequency recents parser to XP Luna |
| `components/riceplate-wayland/src/menu_recents.rs` | 490 | `start_menu.columns` | `if id != RICE_ID`: restrict recents save to XP Luna |
| `macrice/de/window_chrome.py` | 141 | `window_chrome.luna` | `recipe.recipe_id == LUNA_RECIPE_ID`: select `RiceBowl-Luna` labwc openbox-3 theme (also drives `lock.xp_scene` via `window_chrome.session_shows_luna`) |

## 4. Production Registry, Defaults & Constant Definitions (Rust & Python)

Total rows: **11**.

| File | Line | Behaviour / Role | What it does |
| --- | ---: | --- | --- |
| `components/riceplate-wayland/src/luna_popups.rs` | 493 | `tray.status_cards` | Constant `LUNA_RECIPE_ID = "xp-luna-columns"` (used at `luna_popups.rs:486` and `main.rs:725`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 23 | `start_menu.columns` | Constant `RICE_ID = "xp-luna-columns"` (used at `menu_recents.rs:166,198,490,501`) |
| `components/riceplate-wayland/src/recipe.rs` | 1465 | `profile.registry` | Bundled recipe match arm `"xp-luna-columns"` in `recipe::load` |
| `components/riceplate-wayland/src/recipe.rs` | 1467 | `profile.registry` | Bundled recipe id `Some("xp-luna-columns")` returned by `recipe::load` |
| `macrice/de/recipes.py` | 124 | `profile.registry` | `SHIPPED_PRESETS` registry entry mapping `"xp-luna-columns"` to `examples/wayland/xp-luna-columns.json` |
| `macrice/de/session.py` | 573 | `profile.defaults` | `FIRST_LOGIN_RECIPE = "xp-luna-columns"` (first-login default; unchanged per roadmap M10/O-M6) |
| `macrice/de/settings.py` | 431 | `profile.registry` | `RICE_NAMES` display-name entry `"xp-luna-columns": "XP Luna"` |
| `macrice/de/settings.py` | 481 | `profile.defaults` | `save_next_login` transition from first-login default `"xp-luna-columns"` when explicitly choosing `"classic"` |
| `macrice/de/settings.py` | 482 | `profile.defaults` | `save_next_login` second step (`expected_active="xp-luna-columns"`) |
| `macrice/de/settings.py` | 490 | `profile.defaults` | `recipes_default_luna` returns `"xp-luna-columns"` for native non-nested first login |
| `macrice/de/window_chrome.py` | 68 | `window_chrome.luna` | Constant `LUNA_RECIPE_ID = "xp-luna-columns"` (used at `window_chrome.py:141`) |

## 5. Embedded Rust `#[cfg(test)]` Fixtures

Total rows: **76**.

| File | Line | Role | Snippet |
| --- | ---: | --- | --- |
| `components/riceplate-wayland/src/input_core.rs` | 1010 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/luna_popups.rs` | 3047 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/luna_start.rs` | 1214 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23102 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23314 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23497 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23537 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23619 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23700 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23732 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23804 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 23927 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 24507 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 24729 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 24764 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 24825 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25511 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25555 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25612 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25734 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25804 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25886 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25918 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/main.rs` | 25951 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/menu_chrome.rs` | 601 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/menu_chrome.rs` | 654 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/menu_chrome.rs` | 683 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/menu_chrome.rs` | 727 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 659 | `test.fixture` | Rust unit-test fixture (`let v1 = br#"{"schema_version":1,"recipe":"xp-luna-columns","apps":["desktop:x.desktop","desktop:y.desktop"]}"#;`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 669 | `test.fixture` | Rust unit-test fixture (`br#"{"schema_version":2,"recipe":"xp-luna-columns","day":1,"apps":[{"app":"desktop:a.desktop","score":1},{"app":"desktop:b.desktop","score":5}]}"#.as_slice(),`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 670 | `test.fixture` | Rust unit-test fixture (`br#"{"schema_version":2,"recipe":"xp-luna-columns","day":1,"apps":[{"app":"desktop:a.desktop","score":99999999}]}"#.as_slice(),`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 671 | `test.fixture` | Rust unit-test fixture (`br#"{"schema_version":3,"recipe":"xp-luna-columns","day":1,"apps":[]}"#.as_slice(),`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 688 | `test.fixture` | Rust unit-test fixture (`br#"{"schema_version":2,"recipe":"xp-luna-columns","apps":[]}"#.as_slice(),`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 689 | `test.fixture` | Rust unit-test fixture (`br#"{"schema_version":1,"recipe":"xp-luna-columns","apps":"bad"}"#.as_slice(),`) |
| `components/riceplate-wayland/src/menu_recents.rs` | 690 | `test.fixture` | Rust unit-test fixture (`br#"{"schema_version":1,"recipe":"xp-luna-columns","apps":[],"exec":"sh"}"#.as_slice(),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 2860 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 2899 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 2927 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 2985 | `test.fixture` | Rust unit-test fixture (`assert!(crate::recipe::parse(&overflow.to_string(), Some("xp-luna-columns")).is_err());`) |
| `components/riceplate-wayland/src/native_menu.rs` | 2991 | `test.fixture` | Rust unit-test fixture (`assert!(crate::recipe::parse(&plain.to_string(), Some("xp-luna-columns")).is_err());`) |
| `components/riceplate-wayland/src/native_menu.rs` | 2994 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3020 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3059 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3072 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3203 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3237 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3340 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3377 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3624 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 3721 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 4555 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/native_menu.rs` | 5396 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/osd.rs` | 518 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/overlay_renderer.rs` | 866 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/panel_chrome.rs` | 879 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/panel_chrome.rs` | 910 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/panel_chrome.rs` | 944 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/quick_launch.rs` | 285 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/recipe.rs` | 1892 | `test.fixture` | Rust unit-test fixture (`assert!(parse(&exact, Some("xp-luna-columns")).is_ok());`) |
| `components/riceplate-wayland/src/recipe.rs` | 1893 | `test.fixture` | Rust unit-test fixture (`assert!(parse(&format!("{exact} "), Some("xp-luna-columns")).is_err());`) |
| `components/riceplate-wayland/src/recipe.rs` | 1895 | `test.fixture` | Rust unit-test fixture (`let style = parse(XP_LUNA_COLUMNS, Some("xp-luna-columns")).unwrap();`) |
| `components/riceplate-wayland/src/recipe.rs` | 1916 | `test.fixture` | Rust unit-test fixture (`let v12 = parse(XP_LUNA_COLUMNS_V12, Some("xp-luna-columns")).unwrap();`) |
| `components/riceplate-wayland/src/recipe.rs` | 2002 | `test.fixture` | Rust unit-test fixture (`let style = load("xp-luna-columns").expect("bundled Luna must be loadable by name");`) |
| `components/riceplate-wayland/src/recipe.rs` | 2003 | `test.fixture` | Rust unit-test fixture (`assert_eq!(style.id, "xp-luna-columns");`) |
| `components/riceplate-wayland/src/recipe.rs` | 2013 | `test.fixture` | Rust unit-test fixture (`let style = parse(source, Some("xp-luna-columns")).unwrap();`) |
| `components/riceplate-wayland/src/recipe.rs` | 2075 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/recipe.rs` | 2257 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/recipe.rs` | 2282 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/task_navigation.rs` | 141 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/task_navigation.rs` | 177 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/task_navigation.rs` | 209 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/task_navigation.rs` | 330 | `test.fixture` | Rust unit-test fixture (`let luna = crate::recipe::load("xp-luna-columns").unwrap();`) |
| `components/riceplate-wayland/src/task_preview.rs` | 413 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/text_render.rs` | 512 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/text_render.rs` | 555 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |
| `components/riceplate-wayland/src/ui_language.rs` | 1225 | `test.fixture` | Rust unit-test fixture (`Some("xp-luna-columns"),`) |

## 6. Non-Source Occurrences Across the Tree

Total rows: **155** across 27 files (one row per literal match so total literal rows across Sections 2 + 4 + 5 + 6 = 351 = `git grep -c`).

| File | Line | Role | Context |
| --- | ---: | --- | --- |
| `docs/macos-wayland-roadmap.md` | 111 | `docs` | `\| XP-only behaviour \| about **200 places** compare the recipe id with '"xp-luna-columns"':` |
| `docs/macos-wayland-roadmap.md` | 112 | `docs` | `\| Session \| 'macrice/de/session.py', 'session_services.py', 'supervisor_wait.py' \| Starts ` |
| `docs/macos-wayland-roadmap.md` | 169 | `docs` | `'"xp-luna-columns"' comparison (Rust and Python), grouped into named behaviours, for` |
| `docs/macos-wayland-roadmap.md` | 190 | `docs` | `**M1-2 Replace the id checks.** Replace every 'recipe.id == "xp-luna-columns"' with` |
| `docs/macos-wayland-roadmap.md` | 193 | `docs` | `'"xp-luna-columns"' appears outside the profile mapping, fixtures and docs. *Done when*` |
| `examples/wayland/xp-luna-columns.json` | 3 | `recipe.asset` | `"id": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 20 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 44 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 68 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 92 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 116 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 140 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 164 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 188 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 212 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 236 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 260 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 284 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 380 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 404 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 428 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 544 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 568 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 592 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 616 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 640 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 664 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 688 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 712 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 736 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 765 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 794 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 823 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261128-provenance.json` | 852 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 20 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 44 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 68 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 92 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 116 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 140 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 164 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 188 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 212 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 236 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 260 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 284 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 308 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 332 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 356 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 380 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 404 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 428 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `screenshots/wayland/gallery-20261129-provenance.json` | 452 | `evidence.provenance` | `"rice": "xp-luna-columns",` |
| `scripts/lane_c_pages_driver.py` | 49 | `script.harness` | `os.environ.update({"RICEBOWL_DE_RECIPE": "xp-luna-columns", "RICEBOWL_DE_PANEL": "native",` |
| `scripts/lane_c_pages_driver.py` | 81 | `script.harness` | `combo.get_active_id() == "xp-luna-columns")` |
| `scripts/measure_luna_perf.py` | 636 | `script.harness` | `parser.add_argument("--recipe", default="xp-luna-columns")` |
| `scripts/measure_luna_startup.py` | 416 | `script.harness` | `parser.add_argument("--recipe", default="xp-luna-columns")` |
| `scripts/publish_wayland_gallery.py` | 105 | `script.harness` | `("luna-start-find", "native", "xp-luna-pointer-find-1024x768.png", None, "xp-luna-columns"` |
| `scripts/publish_wayland_gallery.py` | 108 | `script.harness` | `"xp-luna-columns", 1.0, "Saved page after pinning an action with a right click (1024x768 o` |
| `scripts/publish_wayland_gallery.py` | 109 | `script.harness` | `("luna-calendar", "native", "xp-luna-columns-calendar.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 111 | `script.harness` | `("luna-tray-popup", "native", "xp-luna-tray-real-open.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 113 | `script.harness` | `("luna-shortcut-context", "native", "xp-luna-shortcut-context.png", None, "xp-luna-columns` |
| `scripts/publish_wayland_gallery.py` | 116 | `script.harness` | `"xp-luna-columns", 1.0, "Read-only shortcut Properties dialog"),` |
| `scripts/publish_wayland_gallery.py` | 117 | `script.harness` | `("luna-help-support", "native", "xp-luna-parity-help.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 119 | `script.harness` | `("luna-run-dialog", "native", "xp-luna-parity-run-typed.png", None, "xp-luna-columns", 1.0` |
| `scripts/publish_wayland_gallery.py` | 122 | `script.harness` | `("luna-file-desktop-before", "native", "xdg-before.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 124 | `script.harness` | `("luna-file-desktop-live", "native", "xdg-created.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 126 | `script.harness` | `("luna-file-desktop-selected", "native", "xdg-selected.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 128 | `script.harness` | `("luna-file-desktop-folder", "native", "xdg-folder.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 138 | `script.harness` | `("luna-run-failure", "sg1i", "notice-run-refused.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 140 | `script.harness` | `("luna-multi-output-first", "sg1i", "o1-menu.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 142 | `script.harness` | `("luna-multi-output-second", "sg1i", "o2-menu.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 151 | `script.harness` | `("settings-luna-control-panel-busy", "sg2", "taskbar-busy.png", (0, 0, 960, 660), "xp-luna` |
| `scripts/publish_wayland_gallery.py` | 154 | `script.harness` | `("ricepop-luna-inbox", "sg3", "full-osd-luna-over-inbox.png", None, "xp-luna-columns", 1.0` |
| `scripts/publish_wayland_gallery.py` | 156 | `script.harness` | `("ricepop-luna-volume-osd", "sg3", "full-osd-luna-v80.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 158 | `script.harness` | `("ricepop-luna-brightness-osd", "sg3", "full-osd-luna-b30.png", None, "xp-luna-columns", 1` |
| `scripts/publish_wayland_gallery.py` | 160 | `script.harness` | `("ricepop-luna-de-inbox", "sg3de", "full-popup-de-list.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 162 | `script.harness` | `("ricepop-luna-de-detail", "sg3de", "full-popup-de-detail.png", None, "xp-luna-columns", 1` |
| `scripts/publish_wayland_gallery.py` | 164 | `script.harness` | `("ricepop-luna-de-osd", "sg3de", "full-osd-luna-de80.png", None, "xp-luna-columns", 1.0,` |
| `scripts/publish_wayland_gallery.py` | 166 | `script.harness` | `("ricepop-luna-rtl-arabic", "sg3", "full-popup-bidi-rtl.png", None, "xp-luna-columns", 1.0` |
| `scripts/publish_wayland_gallery.py` | 168 | `script.harness` | `("ricepop-luna-rtl-hebrew", "sg3", "full-popup-bidi-hebrew.png", None, "xp-luna-columns", ` |
| `scripts/publish_wayland_gallery.py` | 171 | `script.harness` | `("run-field-hindi", "sg5", "full-positive-hindi-script.png", DIALOG_20261128, "xp-luna-col` |
| `scripts/publish_wayland_gallery.py` | 173 | `script.harness` | `("run-field-cjk", "sg5", "full-positive-cjk-script.png", DIALOG_20261128, "xp-luna-columns` |
| `scripts/publish_wayland_gallery.py` | 175 | `script.harness` | `("run-field-arabic-rtl", "sg5", "full-bidi-arabic-home.png", DIALOG_20261128, "xp-luna-col` |
| `scripts/publish_wayland_gallery.py` | 177 | `script.harness` | `("run-field-hebrew-rtl", "sg5", "full-bidi-hebrew-home.png", DIALOG_20261128, "xp-luna-col` |
| `scripts/publish_wayland_gallery.py` | 208 | `script.harness` | `_R = "xp-luna-columns"` |
| `scripts/sg4_creator_gui_roundtrip_driver.py` | 918 | `script.harness` | `BASE = "xp-luna-columns"` |
| `scripts/smoke_luna_appearance.py` | 246 | `script.harness` | `"--recipe", "xp-luna-columns", "--expect-sha256", digest_cmd,` |
| `scripts/smoke_luna_appearance.py` | 258 | `script.harness` | `"--expect-active", "xp-luna-columns", "--json"],` |
| `scripts/smoke_luna_appearance.py` | 285 | `script.harness` | `phases = (("login-luna", lambda: login_phase(base, home, config, "xp-luna-columns")),` |
| `scripts/smoke_luna_balloons_lock.py` | 95 | `script.harness` | `if token == "xp-luna-columns":` |
| `scripts/smoke_luna_balloons_lock.py` | 115 | `script.harness` | `if token != "xp-luna-columns":` |
| `scripts/smoke_luna_balloons_lock.py` | 330 | `script.harness` | `for token in ("xp-luna-columns", "classic"):` |
| `scripts/smoke_luna_real_clients.py` | 107 | `script.harness` | `launch = appearance.recorded_login(self.runtime, env, "xp-luna-columns")` |
| `scripts/smoke_luna_window_chrome.py` | 287 | `script.harness` | `"--nested", "--recipe", "xp-luna-columns",` |
| `scripts/smoke_luna_window_chrome.py` | 313 | `script.harness` | `recipes.change_selection("xp-luna-columns", expected_active="classic",` |
| `scripts/smoke_luna_window_chrome.py` | 314 | `script.harness` | `expected_semantic_sha256=staging._hash("xp-luna-columns"))` |
| `scripts/smoke_luna_window_chrome.py` | 324 | `script.harness` | `assert launch["env"]["RICEBOWL_DE_RECIPE"] == "xp-luna-columns"` |
| `scripts/smoke_luna_window_chrome.py` | 377 | `script.harness` | `"--recipe", "xp-luna-columns", "--expect-sha256", digest,` |
| `scripts/smoke_luna_window_chrome.py` | 381 | `script.harness` | `assert json.loads(applied.stdout)["active"] == "xp-luna-columns", applied.stdout` |
| `scripts/smoke_luna_window_chrome.py` | 388 | `script.harness` | `"--expect-active", "xp-luna-columns", "--json"],` |
| `tests/fixtures/recipe-v12/xp-luna-columns-v12.json` | 3 | `test.fixture` | `"id": "xp-luna-columns",` |
| `tests/test_de_creator_examples.py` | 115 | `test.suite` | `self.assertEqual(recipe.recipe_id, "xp-luna-columns")` |
| `tests/test_de_recipes.py` | 50 | `test.suite` | `data = json.loads(recipes.SHIPPED_PRESETS["xp-luna-columns"].read_text())` |
| `tests/test_de_recipes.py` | 55 | `test.suite` | `shipped = recipes.load("xp-luna-columns")` |
| `tests/test_de_recipes.py` | 56 | `test.suite` | `self.assertEqual(shipped.recipe_id, "xp-luna-columns")` |
| `tests/test_de_recipes.py` | 59 | `test.suite` | `self.assertEqual(recipes.native_token("xp-luna-columns"), "xp-luna-columns")` |
| `tests/test_de_recipes.py` | 61 | `test.suite` | `recipes.export_recipe("xp-luna-columns", exported)` |
| `tests/test_de_recipes.py` | 66 | `test.suite` | `self.assertEqual(recipes.load("xp-luna-columns").name,` |
| `tests/test_de_recipes.py` | 68 | `test.suite` | `self.assertEqual(recipes.native_token("xp-luna-columns"), str(imported))` |
| `tests/test_de_recipes.py` | 70 | `test.suite` | `recipes.export_recipe("xp-luna-columns", private_export)` |
| `tests/test_de_recipes.py` | 75 | `test.suite` | `recipes.load("xp-luna-columns")` |
| `tests/test_de_recipes.py` | 80 | `test.suite` | `recipes.load("xp-luna-columns")` |
| `tests/test_de_recipes.py` | 81 | `test.suite` | `self.assertEqual(recipes.native_token("xp-luna-columns"), str(imported))` |
| `tests/test_de_session.py` | 296 | `test.suite` | `session.start(nested=True, panel="native", recipe="xp-luna-columns",` |
| `tests/test_de_session.py` | 300 | `test.suite` | `self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")` |
| `tests/test_de_session.py` | 996 | `test.suite` | `digest = staging._hash("xp-luna-columns")` |
| `tests/test_de_session.py` | 999 | `test.suite` | `recipes.change_selection("xp-luna-columns", expected_active="classic",` |
| `tests/test_de_session.py` | 1042 | `test.suite` | `"RICEBOWL_DE_RECIPE": "xp-luna-columns", "WAYLAND_DISPLAY": "wayland-0",` |
| `tests/test_de_session.py` | 1055 | `test.suite` | `self.assertEqual(first.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")` |
| `tests/test_de_session.py` | 1059 | `test.suite` | `[["/usr/bin/riceplate-native", "--recipe", "xp-luna-columns"]])` |
| `tests/test_de_session.py` | 1065 | `test.suite` | `self.assertEqual(second.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")` |
| `tests/test_de_session.py` | 1066 | `test.suite` | `self.assertEqual(recipes.selected_recipe(), "xp-luna-columns")` |
| `tests/test_de_session.py` | 1076 | `test.suite` | `self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")` |
| `tests/test_first_run_hint.py` | 132 | `test.suite` | `assert first_run.is_luna("xp-luna-columns") is True` |
| `tests/test_lane_b_foundations.py` | 296 | `test.suite` | `self.assertIn("xp-luna-columns", self._start())` |
| `tests/test_lane_b_foundations.py` | 299 | `test.suite` | `self.assertNotIn("xp-luna-columns", self._start())` |
| `tests/test_luna_appearance.py` | 347 | `test.suite` | `env, launched, config = self.start("xp-luna-columns")` |
| `tests/test_luna_appearance.py` | 445 | `test.suite` | `luna_env = change("apply", "xp-luna-columns", "classic")` |
| `tests/test_luna_appearance.py` | 449 | `test.suite` | `restored = change("restore", expected="xp-luna-columns")` |
| `tests/test_luna_balloons_lock.py` | 189 | `test.suite` | `"RICEBOWL_DE_RECIPE": "xp-luna-columns"}` |
| `tests/test_luna_labwc_theme.py` | 273 | `test.suite` | `call, config = self._start(nested=True, recipe="xp-luna-columns", panel=panel)` |
| `tests/test_luna_labwc_theme.py` | 277 | `test.suite` | `recipes.change_selection("xp-luna-columns", expected_active="classic",` |
| `tests/test_luna_labwc_theme.py` | 278 | `test.suite` | `expected_semantic_sha256=staging._hash("xp-luna-columns"))` |
| `tests/test_luna_labwc_theme.py` | 282 | `test.suite` | `self.assertEqual(call.env["RICEBOWL_DE_RECIPE"], "xp-luna-columns")` |
| `tests/test_luna_labwc_theme.py` | 289 | `test.suite` | `call, config = self._start(nested=True, recipe="xp-luna-columns")` |
| `tests/test_luna_labwc_theme.py` | 376 | `test.suite` | `self.change(controller, "apply", "xp-luna-columns", "classic")` |
| `tests/test_luna_labwc_theme.py` | 382 | `test.suite` | `self.change(controller, "restore", expected="xp-luna-columns")` |
| `tests/test_luna_labwc_theme.py` | 388 | `test.suite` | `controller, config = self.controller("xp-luna-columns")` |
| `tests/test_luna_labwc_theme.py` | 395 | `test.suite` | `self.change(controller, "apply", "chrome", "xp-luna-columns")` |
| `tests/test_luna_labwc_theme.py` | 404 | `test.suite` | `controller, config = self.controller("xp-luna-columns")` |
| `tests/test_luna_sounds.py` | 164 | `test.suite` | `mako, played = self._shell("xp-luna-columns")` |
| `tests/test_luna_sounds.py` | 170 | `test.suite` | `mako, played = self._shell("xp-luna-columns")` |
| `tests/test_luna_sounds.py` | 177 | `test.suite` | `for recipe, nested in (("classic", "0"), ("xp-luna-columns", "1")):` |
| `tests/test_milestone3_visual_cohesion.py` | 29 | `test.suite` | `luna_xml = window_chrome.labwc_rc(base, recipes.load("xp-luna-columns"))` |
| `tests/test_milestone3_visual_cohesion.py` | 46 | `test.suite` | `window_chrome.labwc_rc(base, recipes.load("xp-luna-columns")), encoding="utf-8")` |
| `tests/test_p0_lane_c_truthful_pages.py` | 292 | `test.suite` | `LUNA_ENV = {"RICEBOWL_DE_RECIPE": "xp-luna-columns", "RICEBOWL_DE_PANEL": "native",` |
| `tests/test_p0_lane_c_truthful_pages.py` | 298 | `test.suite` | `self.assertEqual(model["next_login"], "xp-luna-columns")` |
| `tests/test_p0_lane_c_truthful_pages.py` | 301 | `test.suite` | `self.assertIn(("xp-luna-columns", "XP Luna"), model["choices"])` |
| `tests/test_p0_lane_c_truthful_pages.py` | 307 | `test.suite` | `self.assertEqual(model["running"], "xp-luna-columns")` |
| `tests/test_p0_lane_c_truthful_pages.py` | 311 | `test.suite` | `settings.save_next_login("xp-luna-columns", "classic")` |
| `tests/test_p0_lane_c_truthful_pages.py` | 313 | `test.suite` | `"xp-luna-columns")` |
| `tests/test_p0_lane_c_truthful_pages.py` | 315 | `test.suite` | `self.assertEqual(settings.appearance_model(self.LUNA_ENV)["saved"], "xp-luna-columns")` |
| `tests/test_recipe_v13_parity.py` | 242 | `test.suite` | `parity = creator_runtime_parity.describe("xp-luna-columns")` |
| `tests/test_wayland_xp_luna_v12.py` | 85 | `test.suite` | `self.assertEqual(parsed.recipe_id, "xp-luna-columns")` |

