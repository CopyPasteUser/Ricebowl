//! Pure, bounded XP Luna context model for real XDG Desktop items.
//! The model never spawns an opener, issues filesystem writes or trusts a recipe.
use crate::desktop_context::{file_permission, FileAction, FilePermission};
use crate::desktop_layout::inventory::Kind;

pub const BODY_WIDTH: u32 = 220;
pub const WIDTH: u32 = BODY_WIDTH + crate::xp_menu::SHADOW;
pub const ROW_HEIGHT: u32 = crate::xp_menu::ROW;
pub const SEP_HEIGHT: u32 = crate::xp_menu::SEPARATOR;
pub const PAD: u32 = crate::xp_menu::PAD;
/// Separator sits above Properties (index 6).
pub const SEPARATOR_BEFORE: usize = 6;
pub const BODY_HEIGHT: u32 = PAD * 2 + ROW_HEIGHT * 7 + SEP_HEIGHT;
pub const MENU_HEIGHT: u32 = BODY_HEIGHT + crate::xp_menu::SHADOW;
/// Full surface height accommodates both the XP context menu and the compact
/// Properties detail view without resizing the layer surface.
pub const HEIGHT: u32 = 206;
pub const BACK_ROW: u32 = 152;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Item {
    Open,
    Explorer,
    Copy,
    Rename,
    Trash,
    ChangeIcon,
    Properties,
}

impl Item {
    pub const ALL: [Self; 7] = [
        Self::Open,
        Self::Explorer,
        Self::Copy,
        Self::Rename,
        Self::Trash,
        Self::ChangeIcon,
        Self::Properties,
    ];
    pub fn index(self) -> usize {
        match self {
            Self::Open => 0,
            Self::Explorer => 1,
            Self::Copy => 2,
            Self::Rename => 3,
            Self::Trash => 4,
            Self::ChangeIcon => 5,
            Self::Properties => 6,
        }
    }
    pub fn label(self) -> &'static str {
        match self {
            Self::Open => crate::ui_language::t("Open"),
            Self::Explorer => crate::ui_language::t("Open in RiceField"),
            Self::Copy => crate::ui_language::t("Copy"),
            Self::ChangeIcon => crate::ui_language::t("Change Icon..."),
            Self::Rename => crate::ui_language::t("Rename  (F2)"),
            Self::Trash => crate::ui_language::t("Move to Trash  (Del)"),
            Self::Properties => crate::ui_language::t("Properties"),
        }
    }
    /// Label with XP `&` mnemonic markup for `xp_menu` rendering.
    pub fn marked_label(self) -> &'static str {
        match self {
            Self::Open => crate::ui_language::t("&Open"),
            Self::Explorer => crate::ui_language::t("Open in Rice&Field"),
            Self::Copy => crate::ui_language::t("&Copy"),
            Self::ChangeIcon => crate::ui_language::t("Change &Icon..."),
            Self::Rename => crate::ui_language::t("Re&name  (F2)"),
            Self::Trash => crate::ui_language::t("Move to &Trash  (Del)"),
            Self::Properties => crate::ui_language::t("P&roperties"),
        }
    }
    pub fn permission(self, kind: Kind) -> FilePermission {
        // Copy and Change Icon only touch the clipboard and the picture map,
        // but stay off for launchers and inert symlinks like Open does.
        if matches!(self, Self::Copy | Self::ChangeIcon) {
            return if matches!(kind, Kind::File | Kind::Directory) {
                FilePermission::Ready
            } else {
                FilePermission::Disabled
            };
        }
        let action = match self {
            Self::Copy | Self::ChangeIcon => unreachable!(),
            Self::Open => FileAction::Open,
            Self::Explorer => FileAction::OpenInExplorer,
            Self::Rename => FileAction::Rename,
            Self::Trash => FileAction::MoveToTrash,
            Self::Properties => FileAction::Properties,
        };
        file_permission(action, kind)
    }
    pub fn enabled(self, kind: Kind) -> bool {
        self.permission(kind) != FilePermission::Disabled
    }
}

pub fn separator_y() -> u32 {
    PAD + SEPARATOR_BEFORE as u32 * ROW_HEIGHT
}

pub fn row(item: Item) -> u32 {
    let index = item.index();
    let extra = if index >= SEPARATOR_BEFORE {
        SEP_HEIGHT
    } else {
        0
    };
    PAD + index as u32 * ROW_HEIGHT + extra
}

pub fn hit(x: f64, y: f64, kind: Kind) -> Option<Item> {
    if !x.is_finite()
        || !y.is_finite()
        || !(f64::from(PAD)..f64::from(BODY_WIDTH - PAD)).contains(&x)
    {
        return None;
    }
    let y = y as u32;
    let item = Item::ALL
        .into_iter()
        .find(|&item| (row(item)..row(item) + ROW_HEIGHT).contains(&y))?;
    item.enabled(kind).then_some(item)
}

pub fn back_hit(x: f64, y: f64) -> bool {
    x.is_finite()
        && y.is_finite()
        && (f64::from(PAD)..f64::from(BODY_WIDTH - PAD)).contains(&x)
        && (f64::from(BACK_ROW)..f64::from(BACK_ROW + ROW_HEIGHT)).contains(&y)
}

pub fn navigate(current: Item, delta: i32, kind: Kind) -> Item {
    // A malformed or future caller's large navigation delta must not
    // overflow in debug/release or escape the bounded action list.
    let mut index = current.index() as i64;
    for _ in 0..Item::ALL.len() {
        index = (index + i64::from(delta)).rem_euclid(Item::ALL.len() as i64);
        let item = Item::ALL[index as usize];
        if item.enabled(kind) {
            return item;
        }
    }
    current
}

pub fn placement(
    icon: (u32, u32),
    pointer: (f64, f64),
    output: (u32, u32),
    panel: u32,
    top: bool,
) -> Option<(u32, u32)> {
    if !pointer.0.is_finite()
        || !pointer.1.is_finite()
        || !(0.0..f64::from(crate::recipe::ICON_WIDTH)).contains(&pointer.0)
        || !(0.0..f64::from(crate::recipe::ICON_HEIGHT)).contains(&pointer.1)
    {
        return None;
    }
    let upper = if top { panel } else { 0 };
    let bottom = if top { 0 } else { panel };
    // Use saturating arithmetic for an invalidly large panel height. The
    // popup is unavailable rather than overflowing before bounds checking.
    if output.0 < WIDTH || output.1 < HEIGHT.saturating_add(upper).saturating_add(bottom) {
        return None;
    }
    Some((
        icon.0
            .saturating_add(pointer.0.round() as u32)
            .min(output.0 - WIDTH),
        icon.1
            .saturating_add(pointer.1.round() as u32)
            .clamp(upper, output.1 - HEIGHT - bottom),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn actions_are_bounded_and_untrusted_entries_have_properties_only() {
        for kind in [Kind::File, Kind::Directory] {
            for item in Item::ALL {
                assert_eq!(hit(20.0, f64::from(row(item) + 13), kind), Some(item));
            }
            assert_eq!(navigate(Item::Properties, 1, kind), Item::Open);
            assert!(Item::ALL.contains(&navigate(Item::Properties, i32::MAX, kind)));
            assert!(Item::ALL.contains(&navigate(Item::Properties, i32::MIN, kind)));
        }
        for item in Item::ALL {
            assert_eq!(item.enabled(Kind::Symlink), item == Item::Properties);
            assert_eq!(
                item.enabled(Kind::DesktopFile),
                matches!(item, Item::Trash | Item::Properties)
            );
        }
        assert_eq!(
            navigate(Item::Properties, 1, Kind::Symlink),
            Item::Properties
        );
        assert_eq!(
            hit(20.0, f64::from(row(Item::Trash) + 12), Kind::Symlink),
            None
        );
        for (x, y) in [
            (f64::NAN, 50.0),
            (0.0, 50.0),
            (20.0, -1.0),
            (20.0, 190.0),
            (246.0, 66.0),
        ] {
            assert_eq!(hit(x, y, Kind::File), None);
        }
        assert!(back_hit(32.0, f64::from(BACK_ROW + 10)));
        assert!(!back_hit(246.0, f64::from(BACK_ROW + 10)));
    }

    #[test]
    fn popup_clamps_on_all_edges_and_never_overlaps_panel() {
        assert_eq!(
            placement((32, 100), (42.0, 16.0), (1366, 768), 40, false),
            Some((74, 116))
        );
        assert_eq!(
            placement((1200, 730), (80.0, 42.0), (1366, 768), 40, false),
            Some((1366 - WIDTH, 768 - HEIGHT - 40))
        );
        assert_eq!(
            placement((0, 0), (1.0, 1.0), (WIDTH, HEIGHT + 40), 40, true),
            Some((0, 40))
        );
        assert_eq!(
            placement((0, 0), (1.0, 1.0), (WIDTH - 1, 768), 40, false),
            None
        );
        assert_eq!(
            placement((0, 0), (1.0, 1.0), (1366, 768), u32::MAX, false),
            None
        );
        assert_eq!(
            placement((0, 0), (1.0, 1.0), (1366, 768), u32::MAX, true),
            None
        );
    }
}
