//! Windows XP's Alt+Tab: a grey dialog in the middle of the screen with rows
//! of large icons, a blue frame around the chosen one and the window's title
//! in a sunken field below.

use crate::{
    meridian_windows::{draw_app_icon_or_monogram, AppSwitcherState},
    raster::fill_rect,
    recipe::PanelStyle,
    text_render::{draw_rice_text, fit_rice_text, rice_text_width},
};

pub(crate) const MAX_WINDOWS: usize = 21;
const COLUMNS: u32 = 7;
/// Narrower dialogs could not show a title.
const LEAST_COLUMNS: u32 = 5;
const ICON: u32 = 48;
const CELL: u32 = 64;
const PAD: u32 = 16;
const FRAME: u32 = 3;
const TITLE: u32 = 26;

const FACE: u32 = 0xffec_e9d8;
const LIGHT: u32 = 0xffff_ffff;
const SOFT: u32 = 0xfff1_efe2;
const SHADOW: u32 = 0xffac_a899;
const DARK: u32 = 0xff71_6f64;
const BLUE: u32 = 0xff31_6ac5;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Grid {
    count: u32,
    columns: u32,
    width: u32,
}

impl Grid {
    pub fn new(count: usize, screen_width: u32) -> Self {
        let room = (screen_width.saturating_sub(PAD * 4) / CELL).clamp(1, COLUMNS);
        let count = count.clamp(1, MAX_WINDOWS) as u32;
        let columns = count.min(room);
        Self {
            count,
            columns,
            width: PAD * 2 + columns.max(LEAST_COLUMNS.min(room)) * CELL,
        }
    }

    fn rows(self) -> u32 {
        self.count.div_ceil(self.columns)
    }

    pub fn size(self) -> (u32, u32) {
        (self.width, PAD * 2 + self.rows() * CELL + PAD / 2 + TITLE)
    }

    /// Upper left corner of a cell.
    fn cell(self, index: u32) -> (u32, u32) {
        let left = (self.width - self.columns * CELL) / 2;
        (
            left + index % self.columns * CELL,
            PAD + index / self.columns * CELL,
        )
    }

    pub fn hit(self, x: f64, y: f64) -> Option<usize> {
        let inside = |at: f64, start: u32| at >= f64::from(start) && at < f64::from(start + CELL);
        (0..self.count)
            .find(|&index| {
                let (left, top) = self.cell(index);
                inside(x, left) && inside(y, top)
            })
            .map(|index| index as usize)
    }

    /// The window one row up or down; the last row may be shorter.
    pub fn vertical(self, from: usize, down: bool) -> Option<usize> {
        let from = from as u32;
        if down {
            let last_row = from / self.columns + 1 >= self.rows();
            (!last_row).then(|| (from + self.columns).min(self.count - 1) as usize)
        } else {
            from.checked_sub(self.columns).map(|index| index as usize)
        }
    }
}

/// A one pixel edge: `top` on the upper and left side, `bottom` on the others.
fn edge(
    canvas: &mut [u8],
    size: (u32, u32),
    (x, y, w, h): (u32, u32, u32, u32),
    (top, bottom): (u32, u32),
) {
    let mut fill = |x, y, w, h, color| fill_rect(canvas, size.0, size.1, x, y, w, h, color);
    fill(x, y + h - 1, w, 1, bottom);
    fill(x + w - 1, y, 1, h, bottom);
    fill(x, y, w - 1, 1, top);
    fill(x, y, 1, h - 1, top);
}

pub(crate) fn paint(canvas: &mut [u8], grid: Grid, state: &AppSwitcherState, style: &PanelStyle) {
    let size = grid.size();
    let (w, h) = size;
    fill_rect(canvas, w, h, 0, 0, w, h, FACE);
    edge(canvas, size, (0, 0, w, h), (SOFT, DARK));
    edge(canvas, size, (1, 1, w - 2, h - 2), (LIGHT, SHADOW));

    for (index, app) in state.apps.iter().take(grid.count as usize).enumerate() {
        let (x, y) = grid.cell(index as u32);
        if index == state.selected {
            let frame = CELL - 2;
            fill_rect(canvas, w, h, x + 1, y + 1, frame, frame, BLUE);
            let inner = frame - 2 * FRAME;
            fill_rect(
                canvas,
                w,
                h,
                x + 1 + FRAME,
                y + 1 + FRAME,
                inner,
                inner,
                FACE,
            );
        }
        let inset = (CELL - ICON) / 2;
        draw_app_icon_or_monogram(
            canvas,
            w,
            h,
            x + inset,
            y + inset,
            ICON,
            &app.app_id,
            &app.display_name,
            BLUE,
            style,
        );
    }

    let field = (PAD, h - PAD - TITLE, w - PAD * 2, TITLE);
    edge(canvas, size, field, (SHADOW, LIGHT));
    if let Some(app) = state.selected_app() {
        let title = fit_rice_text(&app.display_name, field.2 - 16, style);
        let x = field.0 + field.2.saturating_sub(rice_text_width(&title, style)) / 2;
        let th = crate::text_render::rice_text_height(style);
        draw_rice_text(
            canvas,
            w,
            h,
            x,
            field.1 + field.3.saturating_sub(th) / 2,
            &title,
            0xff00_0000,
            style,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn icons_wrap_after_seven_and_stay_inside_the_dialog() {
        for count in 1..=MAX_WINDOWS {
            for screen in [1920, 800, 320] {
                let grid = Grid::new(count, screen);
                let (w, h) = grid.size();
                assert!(w <= screen, "{count} windows at {screen}");
                for index in 0..count as u32 {
                    let (x, y) = grid.cell(index);
                    assert!(x >= PAD && x + CELL + PAD <= w);
                    assert!(y >= PAD && y + CELL + PAD + TITLE <= h);
                    let middle = (f64::from(x + CELL / 2), f64::from(y + CELL / 2));
                    assert_eq!(grid.hit(middle.0, middle.1), Some(index as usize));
                }
            }
        }
        assert_eq!(Grid::new(7, 1920).rows(), 1);
        assert_eq!(Grid::new(8, 1920).rows(), 2);
        assert_eq!(Grid::new(3, 1920).hit(2.0, 2.0), None);
    }

    #[test]
    fn up_and_down_reach_every_row() {
        let grid = Grid::new(9, 1920);
        assert_eq!(grid.vertical(1, true), Some(8));
        assert_eq!(grid.vertical(5, true), Some(8), "the last row is shorter");
        assert_eq!(grid.vertical(8, true), None);
        assert_eq!(grid.vertical(8, false), Some(1));
        assert_eq!(grid.vertical(3, false), None);
    }
}
