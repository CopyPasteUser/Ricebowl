//! LX5: XP Luna taskbar context menus: geometry, rows and button map.
//!
//! A task button offers the XP window set that
//! `zwlr_foreign_toplevel_management` really provides (Restore, Minimize,
//! Maximize, Close; rows that do not apply are disabled, never faked) and adds
//! or removes its application from Quick Launch. Quick Launch buttons and
//! Start menu applications use the same menu with their own rows.

use crate::{
    recipe::{Feature, PanelStyle},
    xp_menu,
};

/// Menu geometry of a rice; rows and actions are the same everywhere.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Metrics {
    pub body_width: u32,
    pub row: u32,
    pub pad: u32,
    pub separator: u32,
    pub shadow: u32,
}

pub const XP: Metrics = Metrics {
    body_width: 208,
    row: xp_menu::ROW,
    pad: xp_menu::PAD,
    separator: xp_menu::SEPARATOR,
    shadow: xp_menu::SHADOW,
};

pub fn metrics(style: &PanelStyle) -> Metrics {
    if style.has(Feature::Win10Taskbar) {
        crate::ten_menu::METRICS
    } else {
        XP
    }
}

/// Evdev codes, kept here so the policy below is testable without Wayland.
pub const BTN_LEFT: u32 = 0x110;
pub const BTN_RIGHT: u32 = 0x111;
pub const BTN_MIDDLE: u32 = 0x112;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Item {
    Open,
    MoveLeft,
    MoveRight,
    AddQuickLaunch,
    RemoveQuickLaunch,
    ResetQuickLaunch,
    PinStart,
    UnpinStart,
    TileWide,
    TileMedium,
    PinTaskbar,
    UnpinTaskbar,
    AddDesktop,
    RemoveFromDesktop,
    /// Show the application's .desktop folder in the file manager.
    Location,
    /// Drop the application from the recent list (history only).
    RemoveRecent,
    /// Remove the application's package (`ricebowl de app-uninstall`).
    Uninstall,
    CloseAll,
    SearchBox,
    WindowLabels,
    ShowDesktop,
    TaskManager,
    TaskbarSettings,
    Restore,
    Minimize,
    Maximize,
    Close,
}

impl Item {
    /// Label with its XP mnemonic as `&` markup (P2-4).
    pub fn marked_label(self) -> &'static str {
        let t = crate::ui_language::t;
        match self {
            Self::Open => t("&Open"),
            Self::MoveLeft => t("Move &Left"),
            Self::MoveRight => t("Move &Right"),
            Self::AddQuickLaunch => t("Add to &Quick Launch"),
            Self::RemoveQuickLaunch => t("Remove from &Quick Launch"),
            Self::ResetQuickLaunch => t("Restore &Default Buttons"),
            Self::PinStart => t("P&in to Start menu"),
            Self::UnpinStart => t("Unp&in from Start menu"),
            Self::TileWide => t("Make tile &wide"),
            Self::TileMedium => t("Make tile &medium"),
            Self::PinTaskbar => t("Pin to &taskbar"),
            Self::UnpinTaskbar => t("Unpin from &taskbar"),
            Self::AddDesktop => t("Add to &Desktop"),
            Self::RemoveFromDesktop => t("&Remove from Desktop"),
            Self::Location => t("Open file &location"),
            Self::RemoveRecent => t("&Remove from list"),
            Self::Uninstall => t("&Uninstall"),
            Self::CloseAll => t("Close &all windows"),
            Self::SearchBox => t("Show &search box"),
            Self::WindowLabels => t("Show window &labels"),
            Self::ShowDesktop => t("Show the &desktop"),
            Self::TaskManager => t("Tas&k Manager"),
            Self::TaskbarSettings => t("&Taskbar settings"),
            Self::Restore => t("&Restore"),
            Self::Minimize => t("Mi&nimize"),
            Self::Maximize => t("Ma&ximize"),
            Self::Close => t("&Close"),
        }
    }

    /// The visible text without the mnemonic markup.
    #[cfg(test)]
    pub fn label(self) -> String {
        xp_menu::split_mnemonic(self.marked_label()).0.to_string()
    }

    pub fn glyph(self) -> Option<xp_menu::Glyph> {
        match self {
            Self::Restore => Some(xp_menu::Glyph::Restore),
            Self::Minimize => Some(xp_menu::Glyph::Minimize),
            Self::Maximize => Some(xp_menu::Glyph::Maximize),
            Self::Close | Self::CloseAll => Some(xp_menu::Glyph::Close),
            _ => None,
        }
    }
}

/// Live window state a menu row depends on.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct WindowState {
    pub minimized: bool,
    pub maximized: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Row {
    pub item: Item,
    pub enabled: bool,
    /// An XP separator line sits above this row.
    pub separator: bool,
    /// The row is a setting that is switched on.
    pub checked: bool,
}

fn row(item: Item, enabled: bool) -> Row {
    Row {
        item,
        enabled,
        separator: false,
        checked: false,
    }
}

fn divided(item: Item, enabled: bool) -> Row {
    Row {
        separator: true,
        ..row(item, enabled)
    }
}

fn quick_launch_row(pinned: bool) -> Row {
    if pinned {
        row(Item::RemoveQuickLaunch, true)
    } else {
        row(Item::AddQuickLaunch, true)
    }
}

pub fn desktop_shortcut_rows() -> Vec<Row> {
    vec![row(Item::Open, true), row(Item::RemoveFromDesktop, true)]
}

/// Task button menu. `pinned` is `None` when no installed application matches
/// the window, so there is nothing to put into Quick Launch. The Quick Launch
/// row sits on top: the window commands keep their place above the taskbar.
pub fn task_rows(state: WindowState, pinned: Option<bool>) -> Vec<Row> {
    let mut rows: Vec<Row> = pinned.map(quick_launch_row).into_iter().collect();
    let mut restore = row(Item::Restore, state.minimized || state.maximized);
    restore.separator = !rows.is_empty();
    rows.extend([
        restore,
        row(Item::Minimize, !state.minimized),
        row(Item::Maximize, !state.maximized || state.minimized),
        // XP puts a separator above Close, the default command.
        divided(Item::Close, true),
    ]);
    rows
}

/// Append "Uninstall" at the bottom of an application menu; only entries that
/// have a .desktop file (`has_path`) can be uninstalled.
pub fn with_uninstall(mut rows: Vec<Row>, has_path: bool) -> Vec<Row> {
    if has_path {
        rows.push(divided(Item::Uninstall, true));
    }
    rows
}

/// Win10 taskbar button menu. `window` is `None` for a pin without windows,
/// `pinned` is `None` when no installed application matches the window.
pub fn win10_rows(window: Option<WindowState>, windows: usize, pinned: Option<bool>) -> Vec<Row> {
    let mut rows = Vec::new();
    if let Some(pinned) = pinned {
        rows.push(row(Item::Open, true));
        rows.push(row(
            if pinned {
                Item::UnpinTaskbar
            } else {
                Item::PinTaskbar
            },
            true,
        ));
    }
    if let Some(state) = window {
        rows.extend(task_rows(state, None));
        if let Some(restore) = rows.iter_mut().find(|row| row.item == Item::Restore) {
            restore.separator = pinned.is_some();
        }
        if windows > 1 {
            rows.push(row(Item::CloseAll, true));
        }
    }
    rows
}

/// Win10 Start menu entry. `tile` is the width of its tile, if it has one.
pub fn win10_start_rows(
    tile: Option<bool>,
    on_taskbar: bool,
    can_add: bool,
    recent: bool,
) -> Vec<Row> {
    let mut rows = vec![row(Item::Open, true)];
    match tile {
        None => rows.push(divided(Item::PinStart, true)),
        Some(wide) => rows.extend([
            divided(Item::UnpinStart, true),
            row(
                if wide {
                    Item::TileMedium
                } else {
                    Item::TileWide
                },
                true,
            ),
        ]),
    }
    rows.push(row(
        if on_taskbar {
            Item::UnpinTaskbar
        } else {
            Item::PinTaskbar
        },
        true,
    ));
    rows.push(row(Item::AddDesktop, can_add));
    rows.push(divided(Item::Location, true));
    if recent {
        rows.push(row(Item::RemoveRecent, true));
    }
    rows
}

/// Application found in a menu without pins of its own.
pub fn finder_rows(can_add: bool, recent: bool) -> Vec<Row> {
    let mut rows = vec![
        row(Item::Open, true),
        divided(Item::AddDesktop, can_add),
        row(Item::Location, true),
    ];
    if recent {
        rows.push(row(Item::RemoveRecent, true));
    }
    rows
}

/// Menu of the empty Win10 taskbar. The first two rows are switches; the Task
/// Manager row exists only when one is installed.
pub fn win10_taskbar_rows(search_box: bool, labels: bool, task_manager: bool) -> Vec<Row> {
    let switch = |item, checked| Row {
        checked,
        ..row(item, true)
    };
    let mut rows = vec![
        switch(Item::SearchBox, search_box),
        switch(Item::WindowLabels, labels),
        divided(Item::ShowDesktop, true),
    ];
    if task_manager {
        rows.push(divided(Item::TaskManager, true));
    }
    rows.push(divided(Item::TaskbarSettings, true));
    rows
}

/// Menu of the empty XP taskbar: Task Manager (when installed) and the
/// taskbar page of the rice's settings, like the classic shell menu.
pub fn xp_taskbar_rows(task_manager: bool) -> Vec<Row> {
    let mut rows = vec![row(Item::ShowDesktop, true)];
    if task_manager {
        rows.push(divided(Item::TaskManager, true));
    }
    rows.push(divided(Item::TaskbarSettings, true));
    rows
}

/// Menu of one Quick Launch button.
pub fn quick_launch_rows(can_left: bool, can_right: bool) -> Vec<Row> {
    vec![
        row(Item::Open, true),
        divided(Item::MoveLeft, can_left),
        row(Item::MoveRight, can_right),
        divided(Item::RemoveQuickLaunch, true),
        row(Item::ResetQuickLaunch, true),
    ]
}

/// Menu of one application in the Start menu.
/// `can_add` is false while the application is on the Desktop already.
pub fn start_rows(in_start: bool, pinned: bool, can_add: bool, recent: bool) -> Vec<Row> {
    let start = if in_start {
        Item::UnpinStart
    } else {
        Item::PinStart
    };
    let mut quick = quick_launch_row(pinned);
    quick.separator = false;
    let mut rows = vec![
        row(Item::Open, true),
        divided(start, true),
        quick,
        row(Item::AddDesktop, can_add),
        divided(Item::Location, true),
    ];
    if recent {
        rows.push(row(Item::RemoveRecent, true));
    }
    rows
}

impl Metrics {
    pub fn width(self) -> u32 {
        self.body_width + self.shadow
    }

    pub fn body_height(self, rows: &[Row]) -> u32 {
        let separators = rows.iter().filter(|row| row.separator).count() as u32;
        self.row * rows.len() as u32 + self.separator * separators + self.pad * 2
    }

    pub fn height(self, rows: &[Row]) -> u32 {
        self.body_height(rows) + self.shadow
    }

    pub fn row_y(self, rows: &[Row], index: usize) -> u32 {
        let separators = rows.iter().take(index + 1).filter(|r| r.separator).count() as u32;
        self.pad + index as u32 * self.row + separators * self.separator
    }

    /// Row under the pointer; disabled rows do not react.
    pub fn hit(self, x: f64, y: f64, rows: &[Row]) -> Option<usize> {
        if !x.is_finite()
            || !y.is_finite()
            || x < 2.0
            || x >= f64::from(self.body_width - 2)
            || y < f64::from(self.pad)
        {
            return None;
        }
        let index = (0..rows.len()).find(|&index| {
            let top = f64::from(self.row_y(rows, index));
            (top..top + f64::from(self.row)).contains(&y)
        })?;
        rows[index].enabled.then_some(index)
    }

    /// Left edge for a menu opened from a task button at panel-local `pointer_x`,
    /// kept inside the output.
    pub fn placement_x(self, pointer_x: f64, output_width: u32) -> Option<u32> {
        if !pointer_x.is_finite() || pointer_x < 0.0 || output_width < self.width() {
            return None;
        }
        Some((pointer_x.round() as u32).min(output_width - self.width()))
    }
}

/// Initial keyboard selection: the first enabled row.
pub fn first_enabled(rows: &[Row]) -> usize {
    rows.iter().position(|row| row.enabled).unwrap_or(0)
}

/// Enabled row whose mnemonic letter is `key` (disabled rows never react).
pub fn mnemonic_row(key: char, rows: &[Row]) -> Option<usize> {
    rows.iter().position(|row| {
        row.enabled && xp_menu::find_mnemonic([row.item.marked_label()], key).is_some()
    })
}

/// Move the selection by `delta`, wrapping and skipping disabled rows.
pub fn navigate(selected: usize, delta: i32, rows: &[Row]) -> usize {
    let step = if delta < 0 { -1 } else { 1 };
    let mut row = selected as i32;
    for _ in 0..rows.len() {
        row = (row + step).rem_euclid(rows.len() as i32);
        if rows[row as usize].enabled {
            return row as usize;
        }
    }
    selected
}

/// What a pointer button does on a task button.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ButtonAction {
    /// Toggle minimize / restore / activate like XP.
    Toggle,
    OpenMenu,
    Close,
}

pub fn button_action(button: u32) -> Option<ButtonAction> {
    match button {
        BTN_LEFT => Some(ButtonAction::Toggle),
        BTN_RIGHT => Some(ButtonAction::OpenMenu),
        BTN_MIDDLE => Some(ButtonAction::Close),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const NORMAL: WindowState = WindowState {
        minimized: false,
        maximized: false,
    };
    const MIN: WindowState = WindowState {
        minimized: true,
        maximized: false,
    };
    const MAX: WindowState = WindowState {
        minimized: false,
        maximized: true,
    };

    fn enabled_items(rows: &[Row]) -> Vec<Item> {
        rows.iter().filter(|r| r.enabled).map(|r| r.item).collect()
    }

    fn window(state: WindowState) -> Vec<Row> {
        task_rows(state, None)
    }

    #[test]
    fn rows_follow_the_live_window_state_and_never_offer_fake_actions() {
        assert_eq!(
            enabled_items(&window(NORMAL)),
            [Item::Minimize, Item::Maximize, Item::Close]
        );
        assert_eq!(
            enabled_items(&window(MIN)),
            [Item::Restore, Item::Maximize, Item::Close]
        );
        assert_eq!(
            enabled_items(&window(MAX)),
            [Item::Restore, Item::Minimize, Item::Close]
        );
        assert_eq!(first_enabled(&window(NORMAL)), 1);
        assert_eq!(first_enabled(&window(MIN)), 0);
    }

    #[test]
    fn uninstall_is_the_last_row_and_only_with_a_desktop_file() {
        for rows in [
            start_rows(true, false, true, true),
            win10_start_rows(None, false, true, true),
            finder_rows(true, true),
        ] {
            assert!(with_uninstall(rows.clone(), false)
                .iter()
                .all(|r| r.item != Item::Uninstall));
            let with = with_uninstall(rows.clone(), true);
            assert_eq!(with.len(), rows.len() + 1);
            let last = with.last().unwrap();
            assert!(last.item == Item::Uninstall && last.enabled && last.separator);
            for german in [false, true] {
                let keys: std::collections::HashSet<_> = with
                    .iter()
                    .map(|r| {
                        let l = r.item.marked_label();
                        let l = if german {
                            crate::ui_language::Language::German.tr(l)
                        } else {
                            l
                        };
                        xp_menu::mnemonic_key(l)
                    })
                    .collect();
                assert_eq!(keys.len(), with.len(), "{with:?}");
            }
        }
        assert_eq!(Item::Uninstall.label(), "Uninstall");
    }

    #[test]
    fn win10_start_rows_match_the_tile_and_keep_unique_mnemonics() {
        for (tile, expected) in [
            (None, vec![Item::PinStart]),
            (Some(false), vec![Item::UnpinStart, Item::TileWide]),
            (Some(true), vec![Item::UnpinStart, Item::TileMedium]),
        ] {
            for on_taskbar in [false, true] {
                let rows = win10_start_rows(tile, on_taskbar, true, true);
                let items: Vec<_> = rows.iter().map(|row| row.item).collect();
                assert_eq!(items[0], Item::Open);
                assert_eq!(items[1..items.len() - 4], expected);
                assert_eq!(
                    items[items.len() - 3..],
                    [Item::AddDesktop, Item::Location, Item::RemoveRecent]
                );
                for german in [false, true] {
                    let keys: std::collections::HashSet<_> = items
                        .iter()
                        .map(|item| {
                            let label = item.marked_label();
                            let label = if german {
                                crate::ui_language::Language::German.tr(label)
                            } else {
                                label
                            };
                            xp_menu::mnemonic_key(label)
                        })
                        .collect();
                    assert_eq!(keys.len(), items.len(), "{items:?}");
                }
            }
        }
    }

    #[test]
    fn win10_taskbar_rows_show_real_state_and_keep_unique_mnemonics() {
        let rows = win10_taskbar_rows(true, false, true);
        assert_eq!(
            rows.iter().map(|r| (r.item, r.checked)).collect::<Vec<_>>(),
            [
                (Item::SearchBox, true),
                (Item::WindowLabels, false),
                (Item::ShowDesktop, false),
                (Item::TaskManager, false),
                (Item::TaskbarSettings, false),
            ]
        );
        assert!(win10_taskbar_rows(true, true, false)
            .iter()
            .all(|row| row.item != Item::TaskManager));
        for language in [
            crate::ui_language::Language::English,
            crate::ui_language::Language::German,
        ] {
            let keys: std::collections::HashSet<_> = rows
                .iter()
                .map(|row| xp_menu::mnemonic_key(language.tr(row.item.marked_label())))
                .collect();
            assert_eq!(keys.len(), rows.len());
        }
    }

    #[test]
    fn win10_rows_cover_pins_windows_and_groups() {
        let items = |rows: Vec<Row>| rows.iter().map(|r| r.item).collect::<Vec<_>>();
        assert_eq!(
            items(win10_rows(None, 0, Some(true))),
            [Item::Open, Item::UnpinTaskbar]
        );
        let single = win10_rows(Some(NORMAL), 1, Some(false));
        assert_eq!(
            items(single.clone()),
            [
                Item::Open,
                Item::PinTaskbar,
                Item::Restore,
                Item::Minimize,
                Item::Maximize,
                Item::Close
            ]
        );
        assert!(single[2].separator);
        let group = win10_rows(Some(NORMAL), 3, Some(false));
        assert_eq!(group.last().unwrap().item, Item::CloseAll);
        // Nothing installed matches: no pin and no launch row is offered.
        let unknown = win10_rows(Some(NORMAL), 1, None);
        assert_eq!(unknown[0].item, Item::Restore);
        assert!(!unknown[0].separator);
        // Every row keeps its own access key, in English and German.
        let german = |item: Item| {
            crate::ui_language::Language::German
                .tr(item.marked_label())
                .to_owned()
        };
        for labels in [
            group
                .iter()
                .map(|r| r.item.marked_label().to_owned())
                .collect::<Vec<_>>(),
            group.iter().map(|r| german(r.item)).collect(),
        ] {
            let keys: std::collections::HashSet<_> = labels
                .iter()
                .map(|label| xp_menu::mnemonic_key(label))
                .collect();
            assert_eq!(keys.len(), labels.len(), "{labels:?}");
        }
    }

    #[test]
    fn quick_launch_rows_say_what_they_will_do() {
        let add = task_rows(NORMAL, Some(false));
        assert_eq!(add[0].item, Item::AddQuickLaunch);
        assert_eq!(
            task_rows(NORMAL, Some(true))[0].item,
            Item::RemoveQuickLaunch
        );
        // The window commands keep their distance from the taskbar.
        let plain = window(NORMAL);
        for index in 0..plain.len() {
            assert_eq!(
                XP.height(&add) - XP.row_y(&add, index + 1),
                XP.height(&plain) - XP.row_y(&plain, index)
            );
        }
        assert_eq!(
            enabled_items(&quick_launch_rows(false, true)),
            [
                Item::Open,
                Item::MoveRight,
                Item::RemoveQuickLaunch,
                Item::ResetQuickLaunch
            ]
        );
        let start: Vec<_> = start_rows(false, true, true, false)
            .iter()
            .map(|r| r.item)
            .collect();
        assert_eq!(
            start,
            [
                Item::Open,
                Item::PinStart,
                Item::RemoveQuickLaunch,
                Item::AddDesktop,
                Item::Location
            ]
        );
        assert!(
            !start_rows(false, true, false, false)[3].enabled,
            "on the Desktop"
        );
        assert_eq!(
            start_rows(true, false, false, false)[1].item,
            Item::UnpinStart
        );
    }

    #[test]
    fn hit_testing_skips_disabled_rows_and_is_bounded() {
        let normal = window(NORMAL);
        let top = |index| f64::from(XP.row_y(&normal, index));
        assert_eq!(XP.hit(10.0, top(0) + 1.0, &normal), None);
        assert_eq!(XP.hit(10.0, top(0) + 1.0, &window(MIN)), Some(0));
        assert_eq!(XP.hit(10.0, top(3) + 1.0, &normal), Some(3));
        assert_eq!(XP.hit(10.0, 0.0, &normal), None);
        assert_eq!(XP.hit(10.0, f64::from(XP.height(&normal)), &normal), None);
        assert_eq!(XP.hit(f64::from(XP.width()), 10.0, &normal), None);
        assert_eq!(XP.hit(f64::NAN, 10.0, &normal), None);
        // The separator gap and the drop shadow are not rows.
        assert_eq!(XP.hit(10.0, top(3) - 2.0, &normal), None);
        assert_eq!(XP.hit(f64::from(XP.body_width), 10.0, &window(MIN)), None);
        assert_eq!(
            XP.hit(10.0, f64::from(XP.body_height(&normal)), &normal),
            None
        );
    }

    #[test]
    fn xp_menu_geometry_mnemonics_and_icons() {
        assert!(crate::xp_menu::row_height_is_xp(XP.row));
        let normal = window(NORMAL);
        assert_eq!(
            XP.row_y(&normal, 3),
            XP.row_y(&normal, 2) + XP.row + crate::xp_menu::SEPARATOR
        );
        assert_eq!(
            XP.row_y(&normal, 3) + XP.row + XP.pad,
            XP.body_height(&normal)
        );
        assert_eq!(
            XP.height(&normal) - XP.body_height(&normal),
            crate::xp_menu::SHADOW
        );
        assert_eq!(mnemonic_row('n', &normal), Some(1));
        assert_eq!(mnemonic_row('X', &normal), Some(2));
        assert_eq!(mnemonic_row('c', &window(MAX)), Some(3));
        // Disabled rows ignore their letter; unknown letters do nothing.
        assert_eq!(mnemonic_row('r', &normal), None);
        assert_eq!(mnemonic_row('z', &normal), None);
        // Every menu has one distinct letter per row.
        for rows in [
            task_rows(MAX, Some(false)),
            quick_launch_rows(true, true),
            start_rows(false, false, true, true),
            finder_rows(true, true),
            win10_start_rows(Some(true), true, true, true),
        ] {
            for (index, row) in rows.iter().enumerate().filter(|(_, r)| r.enabled) {
                let (plain, at) = crate::xp_menu::split_mnemonic(row.item.marked_label());
                let letter = plain.chars().nth(at.unwrap()).unwrap();
                assert_eq!(mnemonic_row(letter, &rows), Some(index), "{plain}");
            }
        }
        assert_eq!(Item::Close.glyph(), Some(crate::xp_menu::Glyph::Close));
    }

    #[test]
    fn keyboard_navigation_wraps_and_skips_disabled_rows() {
        // Normal: Restore (0) is disabled; rows 1, 2, 3 cycle.
        assert_eq!(navigate(1, 1, &window(NORMAL)), 2);
        assert_eq!(navigate(3, 1, &window(NORMAL)), 1);
        assert_eq!(navigate(1, -1, &window(NORMAL)), 3);
        // Maximized: Maximize (2) is disabled.
        assert_eq!(navigate(1, 1, &window(MAX)), 3);
        assert_eq!(navigate(3, 1, &window(MAX)), 0);
        // Minimized: Minimize (1) is disabled.
        assert_eq!(navigate(0, 1, &window(MIN)), 2);
    }

    #[test]
    fn placement_is_clamped_to_the_output() {
        assert_eq!(XP.placement_x(10.0, 1024), Some(10));
        assert_eq!(XP.placement_x(1020.0, 1024), Some(1024 - XP.width()));
        assert_eq!(XP.placement_x(-1.0, 1024), None);
        assert_eq!(XP.placement_x(5.0, 100), None);
    }

    #[test]
    fn pointer_buttons_map_to_xp_task_actions() {
        assert_eq!(button_action(BTN_LEFT), Some(ButtonAction::Toggle));
        assert_eq!(button_action(BTN_RIGHT), Some(ButtonAction::OpenMenu));
        assert_eq!(button_action(BTN_MIDDLE), Some(ButtonAction::Close));
        assert_eq!(button_action(0x113), None);
    }

    #[test]
    fn xp_taskbar_menu_offers_the_task_manager_only_when_installed() {
        let items = |rows: Vec<Row>| rows.into_iter().map(|row| row.item).collect::<Vec<_>>();
        assert_eq!(
            items(xp_taskbar_rows(true)),
            [Item::ShowDesktop, Item::TaskManager, Item::TaskbarSettings]
        );
        assert_eq!(
            items(xp_taskbar_rows(false)),
            [Item::ShowDesktop, Item::TaskbarSettings]
        );
    }
}

#[cfg(test)]
mod location_tests {
    use super::*;

    fn items(rows: Vec<Row>) -> Vec<Item> {
        rows.into_iter().map(|row| row.item).collect()
    }

    #[test]
    fn every_app_menu_offers_the_file_location_and_removal_only_for_recents() {
        for rows in [
            start_rows(false, false, true, false),
            win10_start_rows(None, false, true, false),
            finder_rows(true, false),
        ] {
            assert!(rows.iter().any(|r| r.item == Item::Location && r.enabled));
            assert!(rows.iter().all(|r| r.item != Item::RemoveRecent));
        }
        for rows in [
            start_rows(false, false, true, true),
            win10_start_rows(None, false, true, true),
            finder_rows(true, true),
        ] {
            assert_eq!(rows.last().unwrap().item, Item::RemoveRecent);
        }
        assert_eq!(
            items(finder_rows(false, true)),
            [
                Item::Open,
                Item::AddDesktop,
                Item::Location,
                Item::RemoveRecent
            ]
        );
    }
}
