//! Flat Windows 10 style menu of the desktop, with one level of submenus.
//!
//! Pure data, geometry and painting. `meridian_desktop` owns the targets and
//! the commands; `main.rs` owns the layer surface and runs a chosen command.

use crate::{
    meridian_desktop::{MenuItem, MenuTarget},
    meridian_glyphs::{self as glyphs, Shape},
    raster::{fill_rect, fill_rounded_rect},
    recipe::PanelStyle,
    text_render::{draw_rice_text, rice_text_width},
    ui_language::t,
    win10_taskbar::{self, Win10Prefs},
};

const COLUMN: u32 = 252;
const ROW: u32 = 26;
const PAD: u32 = 3;
const DIVIDER: u32 = 7;
const TEXT_X: u32 = 34;
/// A submenu covers the border of its parent column.
const OVERLAP: u32 = 2;
/// Soft shadow to the right of and below both columns.
const SHADOW: u32 = 5;

/// The same look for the one-column menus of the taskbar and Start.
pub const METRICS: crate::task_menu::Metrics = crate::task_menu::Metrics {
    body_width: COLUMN,
    row: ROW,
    pad: PAD,
    separator: DIVIDER,
    shadow: SHADOW,
};

type Rect = (u32, u32, u32, u32);

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Row {
    pub label: &'static str,
    /// None for a row that only opens its submenu.
    pub item: Option<MenuItem>,
    pub enabled: bool,
    pub checked: bool,
    /// A line above this row.
    pub divider: bool,
    pub rows: Vec<Row>,
}

impl Row {
    fn new(label: &'static str, item: MenuItem) -> Self {
        Self {
            label: t(label),
            item: Some(item),
            enabled: true,
            checked: false,
            divider: false,
            rows: Vec::new(),
        }
    }

    fn parent(label: &'static str, rows: Vec<Row>) -> Self {
        Self {
            label: t(label),
            item: None,
            enabled: true,
            checked: false,
            divider: false,
            rows,
        }
    }

    fn below_line(mut self) -> Self {
        self.divider = true;
        self
    }

    fn enabled(mut self, enabled: bool) -> Self {
        self.enabled = enabled;
        self
    }

    fn checked(mut self, checked: bool) -> Self {
        self.checked = checked;
        self
    }
}

/// What the rows of a menu depend on.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Facts {
    /// Files can be created (not in a nested preview).
    pub can_create: bool,
    pub icons_shown: bool,
    /// The shortcut is the Recycle Bin; holds whether it has items.
    pub bin: Option<bool>,
}

/// A row of the main column, or row `.1` of the submenu of row `.0`.
pub type Place = (usize, Option<usize>);

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Menu {
    pub rows: Vec<Row>,
    /// Row whose submenu is open.
    pub open: Option<usize>,
    pub focus: Option<Place>,
    /// Near the right screen edge submenus open to the left.
    pub flyout_left: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Key {
    Up,
    Down,
    Left,
    Right,
}

impl Menu {
    pub fn new(target: MenuTarget, facts: Facts) -> Self {
        let rows = match target {
            MenuTarget::EmptyDesktop => vec![
                Row::parent(
                    "View",
                    vec![
                        Row::new("Show desktop icons", MenuItem::ToggleDesktopIcons)
                            .checked(facts.icons_shown),
                        Row::new("Desktop icon settings", MenuItem::DesktopIconSettings)
                            .below_line(),
                    ],
                ),
                Row::parent(
                    "Sort by",
                    vec![
                        Row::new("Name", MenuItem::SortByName),
                        Row::new("Size", MenuItem::SortBySize),
                        Row::new("Item type", MenuItem::SortByKind),
                        Row::new("Date modified", MenuItem::SortByDateModified),
                    ],
                )
                .enabled(facts.icons_shown),
                Row::new("Refresh", MenuItem::Refresh),
                Row::parent(
                    "New",
                    vec![
                        Row::new("Folder", MenuItem::NewFolder),
                        Row::new("Text Document", MenuItem::NewTextDocument).below_line(),
                    ],
                )
                .enabled(facts.can_create)
                .below_line(),
                Row::new("Display settings", MenuItem::DisplaySettings).below_line(),
                Row::new("Personalize", MenuItem::ChangeDesktopBackground),
                Row::new("Switch desktop design", MenuItem::ChangeDesign),
            ],
            MenuTarget::Shortcut(_) => {
                let mut rows = vec![Row::new("Open", MenuItem::Open)];
                if let Some(has_items) = facts.bin {
                    rows.push(
                        Row::new("Empty Recycle Bin", MenuItem::EmptyTrash)
                            .enabled(has_items)
                            .below_line(),
                    );
                }
                rows.push(Row::new("Properties", MenuItem::GetInfo).below_line());
                rows
            }
            // Explorer order: Open | Copy | Delete, Rename | Change icon | Properties.
            MenuTarget::File(_) => vec![
                Row::new("Open", MenuItem::Open),
                Row::new("Copy", MenuItem::CopyItem).below_line(),
                Row::new("Delete", MenuItem::MoveToTrash).below_line(),
                Row::new("Rename", MenuItem::Rename),
                Row::new("Change icon...", MenuItem::ChangeIcon).below_line(),
                Row::new("Properties", MenuItem::GetInfo).below_line(),
            ],
            MenuTarget::Drive(_) => vec![
                Row::new("Open", MenuItem::Open),
                Row::new("Delete", MenuItem::MoveToTrash).below_line(),
                Row::new("Rename", MenuItem::Rename),
                Row::new("Properties", MenuItem::GetInfo).below_line(),
            ],
        };
        Self {
            rows,
            open: None,
            focus: None,
            flyout_left: false,
        }
    }

    fn has_flyout(&self) -> bool {
        self.rows.iter().any(|row| !row.rows.is_empty())
    }

    /// Width and height of the visible main column.
    pub fn body(&self) -> (u32, u32) {
        (COLUMN, column_height(&self.rows))
    }

    /// Surface size: both columns and the shadow.
    pub fn size(&self) -> (u32, u32) {
        let flyouts = self
            .rows
            .iter()
            .enumerate()
            .filter(|(_, row)| !row.rows.is_empty())
            .map(|(index, row)| row_y(&self.rows, index) - PAD + column_height(&row.rows));
        let height = flyouts.fold(self.body().1, u32::max);
        let width = if self.has_flyout() {
            COLUMN * 2 - OVERLAP
        } else {
            COLUMN
        };
        (width + SHADOW, height + SHADOW)
    }

    /// Put the menu at `pointer` so that it and its submenus stay inside
    /// `area` (x, y, width, height). Returns the surface corner.
    pub fn place(&mut self, pointer: (f64, f64), area: Rect) -> (u32, u32) {
        let (width, height) = self.size();
        let (right, bottom) = (area.0 + area.2, area.1 + area.3);
        let x = (pointer.0.max(0.0) as u32).clamp(area.0, right.max(area.0 + 1) - 1);
        let y = (pointer.1.max(0.0) as u32).clamp(area.1, bottom.max(area.1 + 1) - 1);
        let inset = COLUMN - OVERLAP;
        self.flyout_left = self.has_flyout() && x + width > right && x >= area.0 + inset;
        let x = if self.flyout_left { x - inset } else { x };
        (
            x.min(right.saturating_sub(width)).max(area.0),
            y.min(bottom.saturating_sub(height)).max(area.1),
        )
    }

    fn main_rect(&self) -> Rect {
        let (w, h) = self.body();
        (
            if self.flyout_left {
                COLUMN - OVERLAP
            } else {
                0
            },
            0,
            w,
            h,
        )
    }

    fn flyout_rect(&self) -> Option<Rect> {
        let open = self.open?;
        let rows = &self.rows.get(open)?.rows;
        Some((
            if self.flyout_left {
                0
            } else {
                COLUMN - OVERLAP
            },
            row_y(&self.rows, open) - PAD,
            COLUMN,
            column_height(rows),
        ))
    }

    /// Only these parts of the surface take the pointer.
    pub fn input_rects(&self) -> Vec<Rect> {
        std::iter::once(self.main_rect())
            .chain(self.flyout_rect())
            .collect()
    }

    pub fn row(&self, place: Place) -> Option<&Row> {
        let row = self.rows.get(place.0)?;
        place.1.map_or(Some(row), |sub| row.rows.get(sub))
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<Place> {
        if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
            return None;
        }
        let at = (x as u32, y as u32);
        if let (Some(open), Some(rect)) = (self.open, self.flyout_rect()) {
            if inside(at, rect) {
                return row_at(&self.rows[open].rows, at.1 - rect.1).map(|sub| (open, Some(sub)));
            }
        }
        let rect = self.main_rect();
        inside(at, rect)
            .then(|| row_at(&self.rows, at.1))
            .flatten()
            .map(|index| (index, None))
    }

    /// Pointer over `hit`: a parent row opens its submenu, another row of the
    /// main column closes it. True when something changed.
    pub fn hover(&mut self, hit: Option<Place>) -> bool {
        let before = (self.open, self.focus);
        match hit {
            Some((index, None)) => {
                let row = &self.rows[index];
                self.open = (row.enabled && !row.rows.is_empty()).then_some(index);
                self.focus = hit;
            }
            Some(_) => self.focus = hit,
            // Keep the open submenu while the pointer crosses a gap.
            None => self.focus = self.open.map(|open| (open, None)),
        }
        before != (self.open, self.focus)
    }

    pub fn key(&mut self, key: Key) {
        let (into, out) = if self.flyout_left {
            (Key::Left, Key::Right)
        } else {
            (Key::Right, Key::Left)
        };
        match key {
            Key::Up | Key::Down => {
                let (parent, at) = match self.focus {
                    Some((parent, Some(sub))) => (Some(parent), Some(sub)),
                    Some((index, None)) => (None, Some(index)),
                    None => (None, None),
                };
                let rows = parent.map_or(&self.rows, |parent| &self.rows[parent].rows);
                let next = step(rows, at, key == Key::Down);
                if parent.is_none() {
                    self.open = None;
                }
                self.focus = next.map(|next| parent.map_or((next, None), |p| (p, Some(next))));
            }
            _ if key == into => {
                self.enter_submenu();
            }
            _ if key == out => {
                if let Some((parent, Some(_))) = self.focus {
                    self.open = None;
                    self.focus = Some((parent, None));
                }
            }
            _ => {}
        }
    }

    fn enter_submenu(&mut self) -> bool {
        let Some((index, None)) = self.focus else {
            return false;
        };
        let row = &self.rows[index];
        if !row.enabled || row.rows.is_empty() {
            return false;
        }
        self.open = Some(index);
        self.focus = step(&row.rows, None, true).map(|sub| (index, Some(sub)));
        true
    }

    /// Escape closes an open submenu first (true), then the whole menu.
    pub fn escape(&mut self) -> bool {
        let Some(open) = self.open.take() else {
            return false;
        };
        self.focus = Some((open, None));
        true
    }

    /// Enter or a click: the command to run; a parent row opens its submenu.
    pub fn activate(&mut self) -> Option<MenuItem> {
        let place = self.focus?;
        let row = self.row(place)?;
        if !row.enabled {
            return None;
        }
        if row.item.is_none() {
            self.enter_submenu();
            return None;
        }
        row.item
    }

    /// Rows in reading order with their places, the open submenu included.
    pub fn visible(&self) -> Vec<(Place, &Row)> {
        let mut rows = Vec::new();
        for (index, row) in self.rows.iter().enumerate() {
            rows.push(((index, None), row));
            if self.open == Some(index) {
                rows.extend(
                    row.rows
                        .iter()
                        .enumerate()
                        .map(|(sub, row)| ((index, Some(sub)), row)),
                );
            }
        }
        rows
    }

    pub fn paint(&self, canvas: &mut [u8], style: &PanelStyle) {
        canvas.fill(0);
        let size = self.size();
        let focus = |sub: bool| {
            self.focus
                .filter(|place| place.1.is_some() == sub)
                .map(|place| place.1.unwrap_or(place.0))
        };
        // The row of an open submenu stays lit while the pointer is inside it.
        let main = focus(false).or(self.open);
        // Both shadows first: they must not darken the other column.
        for (x, y, w, h) in self.input_rects() {
            shadow(canvas, size, (x, y, w, h));
        }
        paint_column(canvas, size, self.main_rect(), &self.rows, main, style);
        if let (Some(open), Some(rect)) = (self.open, self.flyout_rect()) {
            paint_column(
                canvas,
                size,
                rect,
                &self.rows[open].rows,
                focus(true),
                style,
            );
        }
    }
}

pub fn shadow(canvas: &mut [u8], size: (u32, u32), (x, y, w, h): Rect) {
    for spread in (1..=SHADOW).rev() {
        let shade = (0x18 - spread * 3) << 24;
        let (x, y) = (x + spread, y + spread);
        fill_rounded_rect(canvas, size.0, size.1, x, y, w, h, 2, shade);
    }
}

fn inside((x, y): (u32, u32), rect: Rect) -> bool {
    (rect.0..rect.0 + rect.2).contains(&x) && (rect.1..rect.1 + rect.3).contains(&y)
}

/// Top of row `index` inside its column.
fn row_y(rows: &[Row], index: usize) -> u32 {
    let lines = rows[..=index].iter().filter(|row| row.divider).count() as u32;
    PAD + index as u32 * ROW + lines * DIVIDER
}

fn column_height(rows: &[Row]) -> u32 {
    match rows.len() {
        0 => PAD * 2,
        count => row_y(rows, count - 1) + ROW + PAD,
    }
}

fn row_at(rows: &[Row], y: u32) -> Option<usize> {
    (0..rows.len()).find(|&index| {
        let top = row_y(rows, index);
        (top..top + ROW).contains(&y)
    })
}

/// The next enabled row after `at`, around the end.
fn step(rows: &[Row], at: Option<usize>, down: bool) -> Option<usize> {
    let count = rows.len();
    (1..=count)
        .map(|offset| match (at, down) {
            (Some(at), true) => (at + offset) % count,
            (Some(at), false) => (at + count - offset) % count,
            (None, true) => offset - 1,
            (None, false) => count - offset,
        })
        .find(|&index| rows[index].enabled)
}

fn paint_column(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    (x, y, cw, ch): Rect,
    rows: &[Row],
    focus: Option<usize>,
    style: &PanelStyle,
) {
    let dark = Win10Prefs::load_default().dark_mode;
    let (body, border, highlight, ink, muted) = if dark {
        (
            0xff2b_2b2b,
            0xff4a_4a4a,
            0xff41_4141,
            0xffff_ffff,
            0xff7a_7a7a,
        )
    } else {
        (
            0xfff2_f2f2,
            0xffc8_c8c8,
            0xffda_dada,
            0xff11_1111,
            0xff9a_9a9a,
        )
    };
    fill_rect(canvas, w, h, x, y, cw, ch, border);
    fill_rect(canvas, w, h, x + 1, y + 1, cw - 2, ch - 2, body);
    let text_top = ROW.saturating_sub(win10_taskbar::text_line(style)) / 2;
    for (index, row) in rows.iter().enumerate() {
        let top = y + row_y(rows, index);
        if row.divider {
            let line = top - DIVIDER / 2 - 1;
            fill_rect(canvas, w, h, x + 10, line, cw - 20, 1, border);
        }
        if row.enabled && focus == Some(index) {
            fill_rect(canvas, w, h, x + 1, top, cw - 2, ROW, highlight);
        }
        let ink = if row.enabled { ink } else { muted };
        let (left, right) = (x as f32 + 12.0, (x + cw) as f32 - 15.0);
        let middle = top as f32 + ROW as f32 / 2.0;
        let mut glyph =
            |points: [(f32, f32); 3]| {
                let lines = [(points[0], points[1]), (points[1], points[2])]
                    .map(|(a, b)| Shape::Seg { a, b, w: 1.3 });
                glyphs::paint(canvas, w, h, &lines, ink, 1.0);
            };
        if row.checked {
            glyph([
                (left, middle),
                (left + 3.6, middle + 3.6),
                (left + 10.4, middle - 3.6),
            ]);
        }
        if !row.rows.is_empty() {
            glyph([
                (right, middle - 3.8),
                (right + 3.8, middle),
                (right, middle + 3.8),
            ]);
        }
        let room = cw - TEXT_X - 22;
        let mut label = row.label.to_owned();
        while rice_text_width(&label, style) > room && label.pop().is_some() {}
        draw_rice_text(canvas, w, h, x + TEXT_X, top + text_top, &label, ink, style);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn desktop() -> Menu {
        Menu::new(
            MenuTarget::EmptyDesktop,
            Facts {
                can_create: true,
                icons_shown: true,
                ..Facts::default()
            },
        )
    }

    #[test]
    fn every_row_is_hit_at_its_own_place() {
        let mut menu = desktop();
        for index in 0..menu.rows.len() {
            let y = f64::from(row_y(&menu.rows, index) + ROW / 2);
            assert_eq!(menu.hit(40.0, y), Some((index, None)));
        }
        assert!(menu.hover(Some((1, None))));
        assert_eq!(menu.open, Some(1));
        let rect = menu.flyout_rect().unwrap();
        for sub in 0..menu.rows[1].rows.len() {
            let y = rect.1 + row_y(&menu.rows[1].rows, sub) + ROW / 2;
            let hit = menu.hit(f64::from(rect.0 + 60), f64::from(y));
            assert_eq!(hit, Some((1, Some(sub))));
        }
        assert_eq!(menu.hit(-1.0, 5.0), None);
        assert_eq!(menu.hit(f64::NAN, 5.0), None);
        assert_eq!(menu.hit(5000.0, 5.0), None);
    }

    #[test]
    fn the_pointer_opens_and_closes_submenus() {
        let mut menu = desktop();
        menu.hover(Some((0, None)));
        assert_eq!(menu.activate(), None);
        assert_eq!(menu.focus, Some((0, Some(0))));
        assert_eq!(menu.activate(), Some(MenuItem::ToggleDesktopIcons));
        menu.hover(Some((2, None)));
        assert_eq!(menu.open, None);
        assert_eq!(menu.activate(), Some(MenuItem::Refresh));
        menu.hover(Some((3, None)));
        menu.hover(None);
        assert_eq!(menu.open, Some(3), "a gap keeps the submenu");
    }

    #[test]
    fn keys_walk_rows_and_submenus_and_skip_disabled_rows() {
        let mut menu = desktop();
        menu.rows[1].enabled = false;
        menu.key(Key::Down);
        assert_eq!(menu.focus, Some((0, None)));
        menu.key(Key::Down);
        assert_eq!(menu.focus, Some((2, None)));
        menu.key(Key::Down);
        menu.key(Key::Right);
        assert_eq!(menu.focus, Some((3, Some(0))));
        menu.key(Key::Up);
        assert_eq!(menu.activate(), Some(MenuItem::NewTextDocument));
        assert!(menu.escape());
        assert_eq!(menu.focus, Some((3, None)));
        assert!(!menu.escape());
        menu.focus = None;
        menu.key(Key::Up);
        assert_eq!(menu.activate(), Some(MenuItem::ChangeDesign));
        menu.key(Key::Up);
        assert_eq!(menu.activate(), Some(MenuItem::ChangeDesktopBackground));
    }

    #[test]
    fn the_menu_and_its_submenus_stay_on_the_screen() {
        for (width, height) in [(1024, 600), (1280, 800), (1920, 1080)] {
            let area = (0, 0, width, height - 40);
            for px in (0..width).step_by(37) {
                for py in (0..height).step_by(41) {
                    let mut menu = desktop();
                    let (x, y) = menu.place((f64::from(px), f64::from(py)), area);
                    let (w, h) = menu.size();
                    assert!(x + w <= width && y + h <= height - 40, "{px},{py}");
                }
            }
            // At the right edge the main column stays at the pointer.
            let mut menu = desktop();
            let pointer = f64::from(width - 260);
            let (x, _) = menu.place((pointer, 10.0), area);
            assert!(menu.flyout_left);
            assert_eq!(x + menu.main_rect().0, width - 260);
            menu.hover(Some((0, None)));
            menu.key(Key::Left);
            assert_eq!(menu.focus, Some((0, Some(0))));
        }
    }

    #[test]
    fn rows_depend_on_the_target() {
        let has = |menu: &Menu, item| menu.rows.iter().any(|row| row.item == Some(item));
        let plain = Menu::new(MenuTarget::Shortcut(0), Facts::default());
        assert!(!has(&plain, MenuItem::EmptyTrash));
        let bin = Menu::new(
            MenuTarget::Shortcut(0),
            Facts {
                bin: Some(false),
                ..Facts::default()
            },
        );
        let empty = bin
            .rows
            .iter()
            .find(|row| row.item == Some(MenuItem::EmptyTrash));
        assert!(!empty.unwrap().enabled, "nothing to empty");
        let file = Menu::new(MenuTarget::File(0), Facts::default());
        assert!(has(&file, MenuItem::Rename) && has(&file, MenuItem::MoveToTrash));
        let nested = Menu::new(MenuTarget::EmptyDesktop, Facts::default());
        assert!(!nested.rows[3].enabled, "a preview creates no files");
    }

    #[test]
    fn painting_marks_the_focused_row_only() {
        let style = crate::recipe::load("win10").expect("recipe");
        let mut menu = desktop();
        let (w, h) = menu.size();
        let paint = |menu: &Menu| {
            let mut canvas = vec![0; (w * h * 4) as usize];
            menu.paint(&mut canvas, &style);
            canvas
        };
        let pixel = |canvas: &[u8], x: u32, y: u32| {
            let at = ((y * w + x) * 4) as usize;
            canvas[at..at + 4].to_vec()
        };
        let plain = paint(&menu);
        menu.hover(Some((0, None)));
        let lit = paint(&menu);
        let (first, third) = (row_y(&menu.rows, 0) + 4, row_y(&menu.rows, 2) + 4);
        assert_ne!(pixel(&plain, 5, first), pixel(&lit, 5, first));
        assert_eq!(pixel(&plain, 5, third), pixel(&lit, 5, third));
        // The shadow of one column never darkens the other.
        let body = pixel(&plain, 5, third);
        assert_eq!(pixel(&lit, COLUMN - OVERLAP - 4, third), body);
        // The submenu is painted only while it is open.
        assert_eq!(pixel(&plain, COLUMN + 60, 20)[3], 0);
        assert_eq!(pixel(&lit, COLUMN + 60, 20)[3], 255);
    }
}
