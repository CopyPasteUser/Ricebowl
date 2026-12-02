//! LX5: XP Luna taskbar-button context menu geometry, actions and button map.
//!
//! The rows are the XP set that the `zwlr_foreign_toplevel_management`
//! protocol really offers: Restore, Minimize, Maximize and Close. Rows that do
//! not apply to the window's live state are shown disabled (never fake):
//! Restore needs a minimized or maximized window, Minimize a window that is not
//! minimized, Maximize one that is not maximized. Move/Size have no protocol
//! request and are omitted.

use crate::xp_menu;

/// P2-4: the visible menu body; the surface adds the shared drop shadow.
pub const BODY_WIDTH: u32 = 168;
pub const ROW_HEIGHT: u32 = xp_menu::ROW;
const PAD: u32 = xp_menu::PAD;
pub const ROWS: usize = 4;
/// XP puts a separator above Close, the default (bold) command.
pub const SEPARATOR_BEFORE: usize = 3;
pub const BODY_HEIGHT: u32 = ROW_HEIGHT * ROWS as u32 + xp_menu::SEPARATOR + PAD * 2;
pub const WIDTH: u32 = BODY_WIDTH + xp_menu::SHADOW;
pub const HEIGHT: u32 = BODY_HEIGHT + xp_menu::SHADOW;

/// Evdev codes, kept here so the policy below is testable without Wayland.
pub const BTN_LEFT: u32 = 0x110;
pub const BTN_RIGHT: u32 = 0x111;
pub const BTN_MIDDLE: u32 = 0x112;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Item {
    Restore,
    Minimize,
    Maximize,
    Close,
}

impl Item {
    pub fn label(self) -> &'static str {
        match self {
            Self::Restore => crate::ui_language::t("Restore"),
            Self::Minimize => crate::ui_language::t("Minimize"),
            Self::Maximize => crate::ui_language::t("Maximize"),
            Self::Close => crate::ui_language::t("Close"),
        }
    }

    /// Label with its XP mnemonic as `&` markup (P2-4).
    pub fn marked_label(self) -> &'static str {
        match self {
            Self::Restore => crate::ui_language::t("&Restore"),
            Self::Minimize => crate::ui_language::t("Mi&nimize"),
            Self::Maximize => crate::ui_language::t("Ma&ximize"),
            Self::Close => crate::ui_language::t("&Close"),
        }
    }

    pub fn glyph(self) -> xp_menu::Glyph {
        match self {
            Self::Restore => xp_menu::Glyph::Restore,
            Self::Minimize => xp_menu::Glyph::Minimize,
            Self::Maximize => xp_menu::Glyph::Maximize,
            Self::Close => xp_menu::Glyph::Close,
        }
    }
}

/// Live window state a menu row depends on.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct WindowState {
    pub minimized: bool,
    pub maximized: bool,
}

pub fn items() -> [Item; ROWS] {
    [Item::Restore, Item::Minimize, Item::Maximize, Item::Close]
}

pub fn enabled(item: Item, state: WindowState) -> bool {
    match item {
        Item::Restore => state.minimized || state.maximized,
        Item::Minimize => !state.minimized,
        Item::Maximize => !state.maximized || state.minimized,
        Item::Close => true,
    }
}

/// Initial keyboard selection: the first enabled row.
pub fn first_enabled(state: WindowState) -> usize {
    items()
        .iter()
        .position(|&item| enabled(item, state))
        .unwrap_or(ROWS - 1)
}

pub fn row_y(index: usize) -> u32 {
    let separator = if index >= SEPARATOR_BEFORE {
        xp_menu::SEPARATOR
    } else {
        0
    };
    PAD + index as u32 * ROW_HEIGHT + separator
}

/// Enabled row whose mnemonic letter is `key` (disabled rows never react).
pub fn mnemonic_row(key: char, state: WindowState) -> Option<usize> {
    xp_menu::find_mnemonic(items().map(Item::marked_label), key)
        .filter(|&row| enabled(items()[row], state))
}

/// Row under the pointer; disabled rows do not react.
pub fn hit(x: f64, y: f64, state: WindowState) -> Option<usize> {
    if !x.is_finite()
        || !y.is_finite()
        || x < 2.0
        || x >= f64::from(BODY_WIDTH - 2)
        || y < f64::from(PAD)
    {
        return None;
    }
    let row = (0..ROWS).find(|&row| {
        let top = f64::from(row_y(row));
        (top..top + f64::from(ROW_HEIGHT)).contains(&y)
    })?;
    enabled(items()[row], state).then_some(row)
}

/// Move the selection by `delta`, wrapping and skipping disabled rows.
pub fn navigate(selected: usize, delta: i32, state: WindowState) -> usize {
    let step = if delta < 0 { -1 } else { 1 };
    let mut row = selected as i32;
    for _ in 0..ROWS {
        row = (row + step).rem_euclid(ROWS as i32);
        if enabled(items()[row as usize], state) {
            return row as usize;
        }
    }
    selected
}

/// Left edge for a menu opened from a task button at panel-local `pointer_x`,
/// kept inside the output.
pub fn placement_x(pointer_x: f64, output_width: u32) -> Option<u32> {
    if !pointer_x.is_finite() || pointer_x < 0.0 || output_width < WIDTH {
        return None;
    }
    Some((pointer_x.round() as u32).min(output_width - WIDTH))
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

    fn enabled_rows(state: WindowState) -> Vec<Item> {
        items()
            .into_iter()
            .filter(|&item| enabled(item, state))
            .collect()
    }

    #[test]
    fn rows_follow_the_live_window_state_and_never_offer_fake_actions() {
        assert_eq!(
            enabled_rows(NORMAL),
            [Item::Minimize, Item::Maximize, Item::Close]
        );
        assert_eq!(
            enabled_rows(MIN),
            [Item::Restore, Item::Maximize, Item::Close]
        );
        assert_eq!(
            enabled_rows(MAX),
            [Item::Restore, Item::Minimize, Item::Close]
        );
        for item in items() {
            assert!(!item.label().contains("Move") && !item.label().contains("Size"));
        }
        assert_eq!(first_enabled(NORMAL), 1);
        assert_eq!(first_enabled(MIN), 0);
    }

    #[test]
    fn hit_testing_skips_disabled_rows_and_is_bounded() {
        assert_eq!(hit(10.0, f64::from(row_y(0)) + 1.0, NORMAL), None);
        assert_eq!(hit(10.0, f64::from(row_y(0)) + 1.0, MIN), Some(0));
        assert_eq!(hit(10.0, f64::from(row_y(3)) + 1.0, NORMAL), Some(3));
        assert_eq!(hit(10.0, 0.0, NORMAL), None);
        assert_eq!(hit(10.0, f64::from(HEIGHT), NORMAL), None);
        assert_eq!(hit(f64::from(WIDTH), 10.0, NORMAL), None);
        assert_eq!(hit(f64::NAN, 10.0, NORMAL), None);
        // The separator gap and the drop shadow are not rows.
        assert_eq!(hit(10.0, f64::from(row_y(3)) - 2.0, NORMAL), None);
        assert_eq!(hit(f64::from(BODY_WIDTH), 10.0, MIN), None);
        assert_eq!(hit(10.0, f64::from(BODY_HEIGHT), NORMAL), None);
    }

    #[test]
    fn xp_menu_geometry_mnemonics_and_icons() {
        assert!(crate::xp_menu::row_height_is_xp(ROW_HEIGHT));
        assert_eq!(row_y(3), row_y(2) + ROW_HEIGHT + crate::xp_menu::SEPARATOR);
        assert_eq!(row_y(3) + ROW_HEIGHT + PAD, BODY_HEIGHT);
        assert_eq!(HEIGHT - BODY_HEIGHT, crate::xp_menu::SHADOW);
        assert_eq!(mnemonic_row('n', NORMAL), Some(1));
        assert_eq!(mnemonic_row('X', NORMAL), Some(2));
        assert_eq!(mnemonic_row('c', MAX), Some(3));
        // Disabled rows ignore their letter; unknown letters do nothing.
        assert_eq!(mnemonic_row('r', NORMAL), None);
        assert_eq!(mnemonic_row('z', NORMAL), None);
        for item in items() {
            let (plain, index) = crate::xp_menu::split_mnemonic(item.marked_label());
            assert_eq!(plain, item.label());
            assert!(index.is_some());
        }
        assert_eq!(Item::Close.glyph(), crate::xp_menu::Glyph::Close);
    }

    #[test]
    fn keyboard_navigation_wraps_and_skips_disabled_rows() {
        // Normal: Restore (0) is disabled; rows 1, 2, 3 cycle.
        assert_eq!(navigate(1, 1, NORMAL), 2);
        assert_eq!(navigate(3, 1, NORMAL), 1);
        assert_eq!(navigate(1, -1, NORMAL), 3);
        // Maximized: Maximize (2) is disabled.
        assert_eq!(navigate(1, 1, MAX), 3);
        assert_eq!(navigate(3, 1, MAX), 0);
        // Minimized: Minimize (1) is disabled.
        assert_eq!(navigate(0, 1, MIN), 2);
    }

    #[test]
    fn placement_is_clamped_to_the_output() {
        assert_eq!(placement_x(10.0, 1024), Some(10));
        assert_eq!(placement_x(1020.0, 1024), Some(1024 - WIDTH));
        assert_eq!(placement_x(-1.0, 1024), None);
        assert_eq!(placement_x(5.0, 100), None);
    }

    #[test]
    fn pointer_buttons_map_to_xp_task_actions() {
        assert_eq!(button_action(BTN_LEFT), Some(ButtonAction::Toggle));
        assert_eq!(button_action(BTN_RIGHT), Some(ButtonAction::OpenMenu));
        assert_eq!(button_action(BTN_MIDDLE), Some(ButtonAction::Close));
        assert_eq!(button_action(0x113), None);
    }
}
