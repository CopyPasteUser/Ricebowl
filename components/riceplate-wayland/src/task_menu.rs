//! LX5: XP Luna taskbar-button context menu geometry and actions.
//!
//! Only actions the `zwlr_foreign_toplevel_management` protocol really offers
//! are listed: Minimize or Restore (by the window's live state) and Close.
//! Move/Size/Maximize are omitted: there is no move/size request and the
//! panel does not track the maximized state, so they would be fake.

pub const WIDTH: u32 = 168;
pub const ROW_HEIGHT: u32 = 24;
const PAD: u32 = 3;
pub const ROWS: usize = 2;
pub const HEIGHT: u32 = ROW_HEIGHT * ROWS as u32 + PAD * 2;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Item {
    Minimize,
    Restore,
    Close,
}

impl Item {
    pub fn label(self) -> &'static str {
        match self {
            Self::Minimize => "Minimize",
            Self::Restore => "Restore",
            Self::Close => "Close",
        }
    }
}

/// Rows for a window in the given live state.
pub fn items(minimized: bool) -> [Item; ROWS] {
    [
        if minimized {
            Item::Restore
        } else {
            Item::Minimize
        },
        Item::Close,
    ]
}

pub fn row_y(index: usize) -> u32 {
    PAD + index as u32 * ROW_HEIGHT
}

pub fn hit(x: f64, y: f64) -> Option<usize> {
    if !x.is_finite()
        || !y.is_finite()
        || x < 2.0
        || x >= f64::from(WIDTH - 2)
        || y < f64::from(PAD)
    {
        return None;
    }
    let row = ((y - f64::from(PAD)) / f64::from(ROW_HEIGHT)) as usize;
    (row < ROWS).then_some(row)
}

pub fn navigate(selected: usize, delta: i32) -> usize {
    (selected as i32 + delta).rem_euclid(ROWS as i32) as usize
}

/// Left edge for a menu opened from a task button at panel-local `pointer_x`,
/// kept inside the output.
pub fn placement_x(pointer_x: f64, output_width: u32) -> Option<u32> {
    if !pointer_x.is_finite() || pointer_x < 0.0 || output_width < WIDTH {
        return None;
    }
    Some((pointer_x.round() as u32).min(output_width - WIDTH))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rows_follow_the_live_window_state_and_never_offer_fake_actions() {
        assert_eq!(items(false), [Item::Minimize, Item::Close]);
        assert_eq!(items(true), [Item::Restore, Item::Close]);
        for item in items(false).into_iter().chain(items(true)) {
            assert!(!item.label().contains("Move") && !item.label().contains("Size"));
        }
    }

    #[test]
    fn hit_testing_and_keyboard_navigation_are_bounded() {
        assert_eq!(hit(10.0, f64::from(row_y(0)) + 1.0), Some(0));
        assert_eq!(hit(10.0, f64::from(row_y(1)) + 1.0), Some(1));
        assert_eq!(hit(10.0, 0.0), None);
        assert_eq!(hit(10.0, f64::from(HEIGHT)), None);
        assert_eq!(hit(f64::from(WIDTH), 10.0), None);
        assert_eq!(hit(f64::NAN, 10.0), None);
        assert_eq!(navigate(0, 1), 1);
        assert_eq!(navigate(1, 1), 0);
        assert_eq!(navigate(0, -1), 1);
    }

    #[test]
    fn placement_is_clamped_to_the_output() {
        assert_eq!(placement_x(10.0, 1024), Some(10));
        assert_eq!(placement_x(1020.0, 1024), Some(1024 - WIDTH));
        assert_eq!(placement_x(-1.0, 1024), None);
        assert_eq!(placement_x(5.0, 100), None);
    }
}
