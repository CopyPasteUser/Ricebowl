//! Pure XP Luna desktop pointer policy: which button does what, rubber-band
//! rectangle math, icon hit testing and grid snapping. No Wayland handles and
//! no I/O, so every rule is unit tested without a compositor.
use crate::recipe::{ICON_HEIGHT, ICON_WIDTH};

/// A drag shorter than this (Manhattan distance, logical px) is still a click.
pub const DRAG_THRESHOLD: f64 = 4.0;
/// Gap between icon surfaces; identical to the layout engine's own grid.
pub const GRID_GAP: u32 = 8;

pub const BTN_LEFT: u32 = 0x110;
pub const BTN_RIGHT: u32 = 0x111;

/// What is under the pointer when a button is pressed.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Target {
    Icon,
    EmptyDesktop,
}

/// What a press does. Left and right never share an outcome.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Press {
    /// Select the icon and arm a possible drag / double-click.
    SelectIcon,
    /// Icon context menu (Open, Properties ...).
    IconMenu,
    /// Clear selection and arm a rubber band.
    BeginRubberBand,
    /// The Luna desktop context menu (Arrange, Refresh, New, Properties).
    DesktopMenu,
    Ignore,
}

pub fn dispatch_press(target: Target, button: u32) -> Press {
    match (target, button) {
        (Target::Icon, BTN_LEFT) => Press::SelectIcon,
        (Target::Icon, BTN_RIGHT) => Press::IconMenu,
        (Target::EmptyDesktop, BTN_LEFT) => Press::BeginRubberBand,
        (Target::EmptyDesktop, BTN_RIGHT) => Press::DesktopMenu,
        _ => Press::Ignore,
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Rect {
    pub x: f64,
    pub y: f64,
    pub w: f64,
    pub h: f64,
}

impl Rect {
    /// Normalized rectangle spanned by two corners (any drag direction).
    pub fn from_corners(a: (f64, f64), b: (f64, f64)) -> Option<Self> {
        if ![a.0, a.1, b.0, b.1].iter().all(|v| v.is_finite()) {
            return None;
        }
        Some(Self {
            x: a.0.min(b.0),
            y: a.1.min(b.1),
            w: (a.0 - b.0).abs(),
            h: (a.1 - b.1).abs(),
        })
    }

    pub fn contains(&self, p: (f64, f64)) -> bool {
        p.0 >= self.x && p.1 >= self.y && p.0 < self.x + self.w && p.1 < self.y + self.h
    }

    /// Open-interval overlap: touching edges do not select.
    pub fn intersects(&self, other: &Rect) -> bool {
        if self.w <= 0.0 || self.h <= 0.0 || other.w <= 0.0 || other.h <= 0.0 {
            return false;
        }
        self.x < other.x + other.w
            && other.x < self.x + self.w
            && self.y < other.y + other.h
            && other.y < self.y + self.h
    }
}

/// The icon surface rectangle for a placed icon.
pub fn icon_rect(position: (u32, u32)) -> Rect {
    Rect {
        x: f64::from(position.0),
        y: f64::from(position.1),
        w: f64::from(ICON_WIDTH),
        h: f64::from(ICON_HEIGHT),
    }
}

/// Topmost (last) icon containing the point. `icons` is aligned with layer
/// indices; `None` entries are hidden or parked icons and never hit.
pub fn hit_icon(icons: &[Option<(u32, u32)>], point: (f64, f64)) -> Option<usize> {
    icons
        .iter()
        .enumerate()
        .rev()
        .find(|(_, position)| position.is_some_and(|p| icon_rect(p).contains(point)))
        .map(|(index, _)| index)
}

/// Has the pointer moved far enough from the press to be a drag?
pub fn exceeds_threshold(origin: (f64, f64), now: (f64, f64)) -> bool {
    (origin.0 - now.0).abs() + (origin.1 - now.1).abs() >= DRAG_THRESHOLD
}

/// Layer indices of every visible icon intersecting the band.
pub fn icons_in_band(icons: &[Option<(u32, u32)>], band: &Rect) -> Vec<usize> {
    icons
        .iter()
        .enumerate()
        .filter(|(_, position)| position.is_some_and(|p| band.intersects(&icon_rect(p))))
        .map(|(index, _)| index)
        .collect()
}

/// Is the pointer (surface coordinates of a full-output surface) outside it?
pub fn outside_output(point: (f64, f64), size: (u32, u32)) -> bool {
    !point.0.is_finite()
        || !point.1.is_finite()
        || point.0 < 0.0
        || point.1 < 0.0
        || point.0 >= f64::from(size.0)
        || point.1 >= f64::from(size.1)
}

/// The Luna desktop grid: one cell per icon surface plus the layout gap.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Grid {
    pub cell: (u32, u32),
    pub origin: (u32, u32),
}

impl Grid {
    /// Same step and margins as `desktop_layout`'s own free-cell search.
    pub fn luna(panel_top: bool, panel_height: u32) -> Self {
        let upper = if panel_top {
            panel_height.saturating_add(GRID_GAP)
        } else {
            GRID_GAP
        };
        Self {
            cell: (ICON_WIDTH + GRID_GAP, ICON_HEIGHT + GRID_GAP),
            origin: (GRID_GAP, upper),
        }
    }

    fn cell_position(&self, col: u32, row: u32) -> (u32, u32) {
        (
            self.origin.0 + col * self.cell.0,
            self.origin.1 + row * self.cell.1,
        )
    }
}

/// Snap a dropped icon to the nearest free grid cell fully inside the output
/// work area. `occupied` holds the other visible icons on this output.
/// Returns None only when the output cannot hold a free cell.
pub fn snap(
    grid: Grid,
    drop: (u32, u32),
    output: (u32, u32),
    panel_top: bool,
    panel_height: u32,
    occupied: &[(u32, u32)],
) -> Option<(u32, u32)> {
    let (cols, rows) = grid_extent(grid, output, panel_top, panel_height)?;
    let free = |position: (u32, u32)| cell_free(position, occupied);
    let mut best: Option<((u64, u32, u32), (u32, u32))> = None;
    for row in 0..=rows {
        for col in 0..=cols {
            let position = grid.cell_position(col, row);
            if !free(position) {
                continue;
            }
            let dx = u64::from(position.0.abs_diff(drop.0));
            let dy = u64::from(position.1.abs_diff(drop.1));
            let key = (dx * dx + dy * dy, row, col);
            if best.as_ref().is_none_or(|(current, _)| key < *current) {
                best = Some((key, position));
            }
        }
    }
    best.map(|(_, position)| position)
}

fn cell_free(position: (u32, u32), occupied: &[(u32, u32)]) -> bool {
    occupied.iter().all(|other| {
        other.0.abs_diff(position.0) >= ICON_WIDTH || other.1.abs_diff(position.1) >= ICON_HEIGHT
    })
}

/// Highest usable column and row index inside the output work area.
fn grid_extent(
    grid: Grid,
    output: (u32, u32),
    panel_top: bool,
    panel_height: u32,
) -> Option<(u32, u32)> {
    let lower = if panel_top {
        GRID_GAP
    } else {
        panel_height.saturating_add(GRID_GAP)
    };
    let max_x = output.0.checked_sub(ICON_WIDTH)?;
    let max_y = output.1.checked_sub(lower.saturating_add(ICON_HEIGHT))?;
    if max_x < grid.origin.0 || max_y < grid.origin.1 {
        return None;
    }
    Some((
        (max_x - grid.origin.0) / grid.cell.0,
        (max_y - grid.origin.1) / grid.cell.1,
    ))
}

/// What one desktop icon asks of the grid when a layout is normalized.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Request {
    /// Not shown on this output: takes no cell.
    Hidden,
    /// No saved position: first free cell, top-left, filled column-major.
    Default,
    /// Saved or dragged position: nearest free cell.
    At((u32, u32)),
}

/// Put every shown icon on its own grid cell. Saved positions keep priority
/// (index order) and are snapped to the nearest free cell; icons without one
/// then fill the remaining cells top-to-bottom, then left-to-right. An icon
/// stays None when the output has no free cell left.
pub fn arrange(
    requests: &[Request],
    grid: Grid,
    output: (u32, u32),
    panel_top: bool,
    panel_height: u32,
) -> Vec<Option<(u32, u32)>> {
    let mut result = vec![None; requests.len()];
    let Some((cols, rows)) = grid_extent(grid, output, panel_top, panel_height) else {
        return result;
    };
    let mut taken: Vec<(u32, u32)> = Vec::new();
    for (index, request) in requests.iter().enumerate() {
        if let Request::At(drop) = request {
            if let Some(cell) = snap(grid, *drop, output, panel_top, panel_height, &taken) {
                taken.push(cell);
                result[index] = Some(cell);
            }
        }
    }
    for (index, request) in requests.iter().enumerate() {
        if *request != Request::Default {
            continue;
        }
        let cell = (0..=cols)
            .flat_map(|col| (0..=rows).map(move |row| (col, row)))
            .map(|(col, row)| grid.cell_position(col, row))
            .find(|position| cell_free(*position, &taken));
        if let Some(cell) = cell {
            taken.push(cell);
            result[index] = Some(cell);
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn left_and_right_never_dispatch_the_same_way() {
        for target in [Target::Icon, Target::EmptyDesktop] {
            assert_ne!(
                dispatch_press(target, BTN_LEFT),
                dispatch_press(target, BTN_RIGHT)
            );
        }
        assert_eq!(dispatch_press(Target::Icon, BTN_LEFT), Press::SelectIcon);
        assert_eq!(dispatch_press(Target::Icon, BTN_RIGHT), Press::IconMenu);
        assert_eq!(
            dispatch_press(Target::EmptyDesktop, BTN_LEFT),
            Press::BeginRubberBand
        );
        assert_eq!(
            dispatch_press(Target::EmptyDesktop, BTN_RIGHT),
            Press::DesktopMenu
        );
        assert_eq!(dispatch_press(Target::EmptyDesktop, 0x112), Press::Ignore);
    }

    #[test]
    fn hit_test_uses_icon_surface_bounds_and_skips_parked_icons() {
        let icons = [Some((24, 88)), None, Some((136, 88))];
        assert_eq!(hit_icon(&icons, (24.0, 88.0)), Some(0));
        assert_eq!(hit_icon(&icons, (127.9, 175.9)), Some(0));
        assert_eq!(hit_icon(&icons, (128.0, 100.0)), None);
        assert_eq!(hit_icon(&icons, (23.9, 100.0)), None);
        assert_eq!(hit_icon(&icons, (140.0, 100.0)), Some(2));
        assert_eq!(hit_icon(&icons, (f64::NAN, 1.0)), None);
    }

    #[test]
    fn band_is_normalized_for_every_drag_direction() {
        let expected = Rect {
            x: 10.0,
            y: 20.0,
            w: 30.0,
            h: 40.0,
        };
        for (a, b) in [
            ((10.0, 20.0), (40.0, 60.0)),
            ((40.0, 60.0), (10.0, 20.0)),
            ((40.0, 20.0), (10.0, 60.0)),
            ((10.0, 60.0), (40.0, 20.0)),
        ] {
            assert_eq!(Rect::from_corners(a, b), Some(expected));
        }
        assert_eq!(Rect::from_corners((f64::NAN, 0.0), (1.0, 1.0)), None);
    }

    #[test]
    fn band_selects_icons_it_overlaps_only() {
        let icons = [Some((24, 88)), Some((24, 192)), None, Some((136, 88))];
        let band = Rect::from_corners((0.0, 80.0), (60.0, 200.0)).unwrap();
        assert_eq!(icons_in_band(&icons, &band), vec![0, 1]);
        // Edge contact does not select: icon 0 spans x 24..128.
        let touching = Rect::from_corners((128.0, 0.0), (300.0, 20.0)).unwrap();
        assert!(icons_in_band(&icons, &touching).is_empty());
        let all = Rect::from_corners((0.0, 0.0), (1000.0, 1000.0)).unwrap();
        assert_eq!(icons_in_band(&icons, &all), vec![0, 1, 3]);
        // A zero-area band never selects.
        let point = Rect::from_corners((50.0, 100.0), (50.0, 100.0)).unwrap();
        assert!(icons_in_band(&icons, &point).is_empty());
    }

    #[test]
    fn drag_threshold_separates_click_from_band() {
        assert!(!exceeds_threshold((10.0, 10.0), (12.0, 11.0)));
        assert!(exceeds_threshold((10.0, 10.0), (12.0, 12.0)));
    }

    #[test]
    fn outside_output_detects_release_beyond_any_edge() {
        let size = (1024, 768);
        assert!(!outside_output((0.0, 0.0), size));
        assert!(!outside_output((1023.9, 767.9), size));
        for p in [(-1.0, 5.0), (5.0, -1.0), (1024.0, 5.0), (5.0, 768.0)] {
            assert!(outside_output(p, size), "{p:?}");
        }
        assert!(outside_output((f64::INFINITY, 0.0), size));
    }

    #[test]
    fn luna_grid_matches_layout_step() {
        let grid = Grid::luna(false, 30);
        assert_eq!(grid.cell, (112, 96));
        assert_eq!(grid.origin, (8, 8));
        assert_eq!(Grid::luna(true, 30).origin, (8, 38));
    }

    #[test]
    fn snap_rounds_to_nearest_cell_and_is_idempotent() {
        let grid = Grid::luna(false, 30);
        let out = (1024, 768);
        assert_eq!(snap(grid, (60, 50), out, false, 30, &[]), Some((8, 8)));
        assert_eq!(snap(grid, (70, 60), out, false, 30, &[]), Some((120, 104)));
        let once = snap(grid, (200, 300), out, false, 30, &[]).unwrap();
        assert_eq!(snap(grid, once, out, false, 30, &[]), Some(once));
        assert_eq!((once.0 - 8) % 112, 0);
        assert_eq!((once.1 - 8) % 96, 0);
    }

    #[test]
    fn snap_stays_inside_the_work_area() {
        let grid = Grid::luna(false, 30);
        let (x, y) = snap(grid, (5000, 5000), (1024, 768), false, 30, &[]).unwrap();
        assert!(x + ICON_WIDTH <= 1024);
        assert!(y + ICON_HEIGHT <= 768 - 30 - GRID_GAP);
        assert_eq!(
            snap(grid, (0, 0), (1024, 768), false, 30, &[]),
            Some((8, 8))
        );
        // Top panel: never under the panel.
        let grid = Grid::luna(true, 30);
        assert_eq!(
            snap(grid, (0, 0), (1024, 768), true, 30, &[]),
            Some((8, 38))
        );
        assert_eq!(snap(grid, (0, 0), (50, 50), false, 30, &[]), None);
    }

    #[test]
    fn snap_moves_to_the_nearest_free_cell_when_occupied() {
        let grid = Grid::luna(false, 30);
        let out = (1024, 768);
        let occupied = [(8, 8)];
        let got = snap(grid, (10, 10), out, false, 30, &occupied).unwrap();
        assert!(got == (120, 8) || got == (8, 104), "{got:?}");
        let again = snap(grid, (10, 10), out, false, 30, &occupied).unwrap();
        assert_eq!(got, again);
        // A fully occupied output has no free cell.
        let cols = (1024 - ICON_WIDTH - 8) / 112;
        let rows = (768 - 30 - 8 - ICON_HEIGHT - 8) / 96;
        let mut all = Vec::new();
        for r in 0..=rows {
            for c in 0..=cols {
                all.push((8 + c * 112, 8 + r * 96));
            }
        }
        assert_eq!(snap(grid, (10, 10), out, false, 30, &all), None);
    }

    #[test]
    fn arrange_defaults_fill_column_major_from_top_left() {
        let grid = Grid::luna(false, 30);
        // 400 px high: (400 - 30 - 8 - 8 - 88) / 96 -> 3 rows (0..=2).
        let got = arrange(&[Request::Default; 5], grid, (1024, 400), false, 30);
        assert_eq!(
            got,
            vec![
                Some((8, 8)),
                Some((8, 104)),
                Some((8, 200)),
                Some((120, 8)),
                Some((120, 104)),
            ]
        );
    }

    #[test]
    fn arrange_snaps_saved_positions_without_overlap_or_free_floating() {
        let grid = Grid::luna(false, 30);
        let requests = [
            Request::At((24, 88)),
            Request::At((24, 88)),
            Request::At((137, 91)),
            Request::Hidden,
            Request::Default,
        ];
        let got = arrange(&requests, grid, (1024, 768), false, 30);
        assert_eq!(got[3], None);
        let cells: Vec<_> = got.iter().flatten().copied().collect();
        assert_eq!(cells.len(), 4);
        for (i, a) in cells.iter().enumerate() {
            assert_eq!((a.0 - 8) % 112, 0);
            assert_eq!((a.1 - 8) % 96, 0);
            for b in &cells[i + 1..] {
                assert_ne!(a, b);
            }
        }
        assert_eq!(got[0], Some((8, 104)));
        // Idempotent: a normalized layout is a fixed point.
        let again: Vec<_> = got
            .iter()
            .map(|p| p.map_or(Request::Hidden, Request::At))
            .collect();
        assert_eq!(arrange(&again, grid, (1024, 768), false, 30), got);
    }

    #[test]
    fn arrange_leaves_icons_unplaced_when_the_output_is_full() {
        let grid = Grid::luna(false, 30);
        let got = arrange(&[Request::Default; 3], grid, (130, 160), false, 30);
        assert_eq!(got.iter().flatten().count(), 1);
    }

    #[test]
    fn move_sequences_keep_every_icon_on_a_distinct_grid_cell() {
        let grid = Grid::luna(false, 30);
        let out = (1024, 768);
        let mut cells: Vec<(u32, u32)> =
            arrange(&[Request::Default; 6], grid, out, false, 30).into_iter().flatten().collect();
        assert_eq!(cells.len(), 6);
        // Drag icon 0 away and back, onto icon 1, next to icon 2, far away.
        let drops = [
            (0, (500, 300)),
            (0, (8, 8)),
            (0, (10, 100)),
            (3, (cells[2].0 + 5, cells[2].1 + 40)),
            (4, (cells[4].0 + 3, cells[4].1 + 3)),
            (5, (2000, 2000)),
        ];
        for (icon, drop) in drops {
            let others: Vec<_> =
                cells.iter().enumerate().filter(|(i, _)| *i != icon).map(|(_, c)| *c).collect();
            cells[icon] = snap(grid, drop, out, false, 30, &others).unwrap();
            let again: Vec<_> = arrange(
                &cells.iter().map(|c| Request::At(*c)).collect::<Vec<_>>(),
                grid, out, false, 30,
            )
            .into_iter()
            .flatten()
            .collect();
            assert_eq!(again, cells, "arrange must be a fixed point after {drop:?}");
            for (a, ca) in cells.iter().enumerate() {
                assert_eq!((ca.0 - 8) % 112, 0);
                assert_eq!((ca.1 - 8) % 96, 0);
                for cb in &cells[a + 1..] {
                    assert_ne!(ca, cb);
                }
            }
        }
        // Dropping back on its own freed origin cell returns exactly there.
        let home = cells[1];
        let others: Vec<_> = cells.iter().copied().filter(|c| *c != home).collect();
        assert_eq!(snap(grid, (home.0 + 9, home.1 + 7), out, false, 30, &others), Some(home));
    }
}
