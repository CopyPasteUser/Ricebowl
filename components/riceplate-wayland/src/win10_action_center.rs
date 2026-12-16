//! Windows 10 Action Center drawer: notifications, 4xN quick actions, and brightness slider.

pub const DRAWER_WIDTH: u32 = 360;
pub const QUICK_ACTION_COLS: u32 = 4;
pub const QUICK_ACTION_GAP: u32 = 6;
pub const QUICK_ACTION_HEIGHT: u32 = 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum QuickActionId {
    Wifi,
    Bluetooth,
    NightLight,
    FocusAssist,
    ThemeMode,
    Screenshot,
    AllSettings,
    QuietHours,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct QuickActionState {
    pub id: QuickActionId,
    pub label: &'static str,
    pub active: bool,
    pub available: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct QuickActionTile {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub id: QuickActionId,
}

pub fn default_quick_actions() -> Vec<QuickActionState> {
    vec![
        QuickActionState {
            id: QuickActionId::Wifi,
            label: "Wi-Fi",
            active: false,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::Bluetooth,
            label: "Bluetooth",
            active: false,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::NightLight,
            label: "Night light",
            active: false,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::FocusAssist,
            label: "Focus assist",
            active: false,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::ThemeMode,
            label: "Dark mode",
            active: true,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::Screenshot,
            label: "Screen snip",
            active: false,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::AllSettings,
            label: "All settings",
            active: false,
            available: true,
        },
        QuickActionState {
            id: QuickActionId::QuietHours,
            label: "Quiet",
            active: false,
            available: true,
        },
    ]
}

pub fn layout_quick_actions(
    actions: &[QuickActionState],
    origin_x: u32,
    origin_y: u32,
    drawer_width: u32,
) -> Vec<QuickActionTile> {
    let inner_w = drawer_width.saturating_sub(24);
    let tile_w =
        (inner_w.saturating_sub((QUICK_ACTION_COLS - 1) * QUICK_ACTION_GAP)) / QUICK_ACTION_COLS;
    actions
        .iter()
        .enumerate()
        .map(|(idx, action)| {
            let col = (idx as u32) % QUICK_ACTION_COLS;
            let row = (idx as u32) / QUICK_ACTION_COLS;
            QuickActionTile {
                x: origin_x + col * (tile_w + QUICK_ACTION_GAP),
                y: origin_y + row * (QUICK_ACTION_HEIGHT + QUICK_ACTION_GAP),
                width: tile_w,
                height: QUICK_ACTION_HEIGHT,
                id: action.id,
            }
        })
        .collect()
}

pub fn hit_test_quick_action(tiles: &[QuickActionTile], px: u32, py: u32) -> Option<QuickActionId> {
    tiles
        .iter()
        .find(|t| px >= t.x && px < t.x + t.width && py >= t.y && py < t.y + t.height)
        .map(|t| t.id)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quick_actions_layout_renders_two_rows_of_four() {
        let actions = default_quick_actions();
        let tiles = layout_quick_actions(&actions, 12, 400, DRAWER_WIDTH);
        assert_eq!(tiles.len(), 8);
        assert_eq!(tiles[0].y, tiles[3].y);
        assert!(tiles[4].y > tiles[0].y);
        assert_eq!(
            hit_test_quick_action(&tiles, 20, 410),
            Some(QuickActionId::Wifi)
        );
        assert_eq!(
            hit_test_quick_action(&tiles, 20, 410 + QUICK_ACTION_HEIGHT + QUICK_ACTION_GAP),
            Some(QuickActionId::ThemeMode)
        );
    }
}
