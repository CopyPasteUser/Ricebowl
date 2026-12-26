//! Windows 10 Start menu: rail, application list and tile grid on one surface.
//!
//! Painting, pointer and keyboard all use the geometry in this file.

use crate::installed_apps::{self, App};
use crate::recipe::PanelStyle;
use crate::text_render::{draw_rice_text, fit_rice_text};
use crate::ui_language::t;
use crate::win10_taskbar::{parse_accent, Win10Prefs};
use crate::{app_icons, raster};
use std::path::{Path, PathBuf};

pub const WIDTH: u32 = 640;
pub const HEIGHT: u32 = 560;
pub const RAIL_WIDTH: u32 = 48;
pub const RAIL_EXPANDED_WIDTH: u32 = 224;
const RAIL_ROW: u32 = 48;
pub const APPS_COLUMN_WIDTH: u32 = 260;
pub const APPS_TOP: u32 = 44;
pub const APP_ROW: u32 = 36;
pub const TILE_CELL_SIZE: u32 = 96;
pub const TILE_GAP: u32 = 6;
pub const TILE_COLUMNS: u32 = 3;
const TILES_X: u32 = RAIL_WIDTH + APPS_COLUMN_WIDTH + 16;
const TILES_TOP: u32 = 44;
const MARGIN: u32 = 16;
/// Where the typed query is drawn; the IME popup follows it.
pub const QUERY_ORIGIN: (u32, u32) = (RAIL_WIDTH + 12, 18);

/// Rail entries from top to bottom: launch action and accessible label.
pub const RAIL: [(&str, &str); 5] = [
    ("lock", "Lock"),
    ("documents", "Documents"),
    ("pictures", "Pictures"),
    ("settings", "Settings"),
    ("turn-off", "Turn Off Computer"),
];

/// The surface for an output, or `None` when it cannot hold a tile column.
pub fn surface_size(output: (u32, u32), panel_height: u32) -> Option<(u32, u32)> {
    let size = (
        output.0.min(WIDTH),
        output.1.saturating_sub(panel_height).min(HEIGHT),
    );
    usable(size).then_some(size)
}

/// Whether a surface holds the rail, the list and one tile column.
pub fn usable(size: (u32, u32)) -> bool {
    size.0 >= TILES_X + TILE_CELL_SIZE + MARGIN && size.1 >= 320
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Focus {
    Rail(usize),
    App(usize),
    /// An entry of the "Most used" section; the index is the application's
    /// index in the full list, like `App`.
    Recent(usize),
    Tile(usize),
}

/// What `visible_column_lines` reports for assistive technology.
pub struct VisibleRecents {
    pub recents: Vec<usize>,
}

/// Applications shown in the "Most used" section.
pub const RECENT_LIMIT: usize = 4;
/// Letter grid: cells per row, cell edge and step.
const GRID_COLUMNS: usize = 6;
const GRID_CELL: u32 = 40;
const GRID_STEP: u32 = 42;

/// A configured tile whose application is installed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Tile {
    pub action: String,
    pub label: String,
    path: PathBuf,
    pub wide: bool,
    accent: Option<u32>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TileRect {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub row: u32,
    pub index: usize,
}

/// One line of the application column.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Line {
    /// "Most used" title above the recent entries.
    RecentHeading,
    Recent(usize),
    Letter(char),
    App(usize),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Move {
    Up,
    Down,
    Left,
    Right,
    NextColumn,
    PreviousColumn,
    PageUp,
    PageDown,
    Home,
    End,
}

#[derive(Debug, Clone, PartialEq)]
pub struct State {
    pub focus: Focus,
    pub tiles: Vec<Tile>,
    /// First visible line of the application column and row of the tile grid.
    app_scroll: usize,
    tile_scroll: u32,
    wheel: f64,
    /// Launch actions of the most used applications, best first. Shown at the
    /// top of the unfiltered list; the caller keeps it in step with the
    /// saved launch history.
    pub recents: Vec<String>,
    /// Selected cell of the open letter grid; `None` while it is closed.
    pub letter_grid: Option<usize>,
    /// Whether the left navigation rail is expanded to show labels.
    pub rail_open: bool,
}

impl Default for State {
    fn default() -> Self {
        Self {
            focus: Focus::App(0),
            tiles: Vec::new(),
            app_scroll: 0,
            tile_scroll: 0,
            wheel: 0.0,
            recents: Vec::new(),
            letter_grid: None,
            rail_open: false,
        }
    }
}

/// Unknown and repeated applications are skipped, like taskbar pins.
pub fn resolve_tiles(prefs: &Win10Prefs, apps: &[App]) -> Vec<Tile> {
    let mut tiles: Vec<Tile> = Vec::new();
    for tile in &prefs.tiles {
        let wanted = tile.app_id.trim().trim_end_matches(".desktop");
        let Some(app) = installed_apps::app_for_app_id(apps, wanted) else {
            continue;
        };
        if tiles.iter().any(|known| known.action == app.action) {
            continue;
        }
        tiles.push(Tile {
            action: app.action.clone(),
            label: if tile.label.trim().is_empty() {
                app.name.clone()
            } else {
                t(&tile.label).to_owned()
            },
            path: app.path.clone(),
            wide: tile.wide,
            accent: tile.accent_override.as_deref().and_then(parse_accent),
        });
    }
    tiles
}

/// Applications for the query, best match first (the shared matcher, so a
/// typo such as "frfx" still finds Firefox, below every exact hit).
pub fn filter_apps<'a>(apps: &'a [App], query: &str) -> Vec<&'a App> {
    if query.trim().is_empty() {
        return apps.iter().collect();
    }
    let mut found: Vec<(u8, &App)> = apps
        .iter()
        .filter_map(|app| app.match_score(query).map(|score| (score, app)))
        .collect();
    found.sort_by_key(|(score, _)| *score);
    found.into_iter().map(|(_, app)| app).collect()
}

/// Letter headings group the full list; search results have none.
fn alphabetic_lines(apps: &[&App], searching: bool) -> Vec<Line> {
    let mut lines = Vec::with_capacity(apps.len());
    let mut last = None;
    for (index, app) in apps.iter().enumerate() {
        let first = app.name.trim().chars().next();
        let letter = first
            .filter(|c| c.is_alphabetic())
            .and_then(|c| c.to_uppercase().next())
            .unwrap_or('#');
        if !searching && last != Some(letter) {
            lines.push(Line::Letter(letter));
            last = Some(letter);
        }
        lines.push(Line::App(index));
    }
    lines
}

fn letter_of(app: &App) -> char {
    app.name
        .trim()
        .chars()
        .next()
        .filter(|c| c.is_alphabetic())
        .and_then(|c| c.to_uppercase().next())
        .unwrap_or('#')
}

fn visible_lines(size: (u32, u32)) -> usize {
    (size.1.saturating_sub(APPS_TOP + 4) / APP_ROW) as usize
}

fn tile_columns(size: (u32, u32)) -> u32 {
    let room = size.0.saturating_sub(TILES_X + MARGIN) + TILE_GAP;
    (room / (TILE_CELL_SIZE + TILE_GAP)).clamp(1, TILE_COLUMNS)
}

fn visible_tile_rows(size: (u32, u32)) -> u32 {
    let room = size.1.saturating_sub(TILES_TOP + 12) + TILE_GAP;
    (room / (TILE_CELL_SIZE + TILE_GAP)).max(1)
}

/// Every tile on an endless canvas, origin at the first tile.
fn tile_grid(tiles: &[Tile], columns: u32) -> Vec<TileRect> {
    let step = TILE_CELL_SIZE + TILE_GAP;
    let (mut col, mut row) = (0, 0);
    let mut rects = Vec::with_capacity(tiles.len());
    for (index, tile) in tiles.iter().enumerate() {
        let span = if tile.wide { 2.min(columns) } else { 1 };
        if col + span > columns {
            col = 0;
            row += 1;
        }
        rects.push(TileRect {
            x: col * step,
            y: row * step,
            width: span * step - TILE_GAP,
            height: TILE_CELL_SIZE,
            row,
            index,
        });
        col += span;
    }
    rects
}

fn rail_top(size: (u32, u32)) -> u32 {
    size.1.saturating_sub(RAIL.len() as u32 * RAIL_ROW)
}

/// True when `position` falls inside the top-left hamburger toggle button.
pub fn hit_hamburger(size: (u32, u32), (x, y): (f64, f64)) -> bool {
    x.is_finite()
        && y.is_finite()
        && (0.0..f64::from(RAIL_WIDTH.min(size.0))).contains(&x)
        && (0.0..f64::from(RAIL_ROW.min(size.1))).contains(&y)
}

impl State {
    pub fn open(&mut self) {
        self.focus = Focus::App(0);
        self.app_scroll = 0;
        self.tile_scroll = 0;
        self.wheel = 0.0;
        self.letter_grid = None;
        self.rail_open = false;
    }

    /// Indexes of the most used applications that are installed. Search
    /// results and an empty history have no such section.
    fn recent_indexes(&self, apps: &[&App], searching: bool) -> Vec<usize> {
        if searching {
            return Vec::new();
        }
        let mut found: Vec<usize> = Vec::new();
        for action in &self.recents {
            if let Some(index) = apps.iter().position(|app| app.action == *action) {
                if !found.contains(&index) {
                    found.push(index);
                }
            }
            if found.len() == RECENT_LIMIT {
                break;
            }
        }
        found
    }

    /// The application column from top to bottom.
    fn lines(&self, apps: &[&App], searching: bool) -> Vec<Line> {
        let recent = self.recent_indexes(apps, searching);
        let mut lines = Vec::with_capacity(apps.len() + recent.len() + 1);
        if !recent.is_empty() {
            lines.push(Line::RecentHeading);
            lines.extend(recent.into_iter().map(Line::Recent));
        }
        lines.extend(alphabetic_lines(apps, searching));
        lines
    }

    /// Entries of the application column in keyboard order.
    fn column(&self, apps: &[&App], searching: bool) -> Vec<Focus> {
        self.lines(apps, searching)
            .into_iter()
            .filter_map(|line| match line {
                Line::Recent(index) => Some(Focus::Recent(index)),
                Line::App(index) => Some(Focus::App(index)),
                _ => None,
            })
            .collect()
    }

    /// Headings that can be jumped to, in list order. Empty while searching.
    pub fn letters(&self, apps: &[&App], searching: bool) -> Vec<char> {
        alphabetic_lines(apps, searching)
            .into_iter()
            .filter_map(|line| match line {
                Line::Letter(letter) => Some(letter),
                _ => None,
            })
            .collect()
    }

    /// The letter heading under the pointer, if any.
    pub fn letter_at(
        &self,
        apps: &[&App],
        searching: bool,
        size: (u32, u32),
        (x, y): (f64, f64),
    ) -> Option<char> {
        if !(f64::from(RAIL_WIDTH)..f64::from(RAIL_WIDTH + APPS_COLUMN_WIDTH)).contains(&x) {
            return None;
        }
        let y = y as u32;
        self.visible_column(apps, searching, size)
            .into_iter()
            .find_map(|(line, top)| match line {
                Line::Letter(letter) if (top..top + APP_ROW).contains(&y) => Some(letter),
                _ => None,
            })
    }

    /// Open the letter grid (selecting the heading of the focused entry), or
    /// refuse while searching or without applications.
    pub fn open_letter_grid(&mut self, apps: &[&App], searching: bool) -> bool {
        let letters = self.letters(apps, searching);
        if letters.is_empty() {
            return false;
        }
        let current = match self.focus {
            Focus::App(index) | Focus::Recent(index) => apps.get(index).map(|app| letter_of(app)),
            _ => None,
        };
        let cell = current
            .and_then(|current| letters.iter().position(|letter| *letter == current))
            .unwrap_or(0);
        self.letter_grid = Some(cell);
        true
    }

    /// Top-left of grid cell `index` in surface coordinates.
    fn grid_cell_origin(index: usize) -> (u32, u32) {
        (
            RAIL_WIDTH + 12 + (index % GRID_COLUMNS) as u32 * GRID_STEP,
            APPS_TOP + (index / GRID_COLUMNS) as u32 * GRID_STEP,
        )
    }

    /// The grid cell under the pointer.
    pub fn grid_cell_at(&self, apps: &[&App], (x, y): (f64, f64)) -> Option<usize> {
        let count = self.letters(apps, false).len();
        (0..count).find(|&index| {
            let (left, top) = Self::grid_cell_origin(index);
            (f64::from(left)..f64::from(left + GRID_CELL)).contains(&x)
                && (f64::from(top)..f64::from(top + GRID_CELL)).contains(&y)
        })
    }

    /// Move the grid selection by whole cells, staying inside the grid.
    pub fn grid_step(&mut self, columns: i32, rows: i32, apps: &[&App]) {
        let count = self.letters(apps, false).len() as i32;
        let Some(cell) = self.letter_grid else { return };
        let (col, row) = ((cell % GRID_COLUMNS) as i32, (cell / GRID_COLUMNS) as i32);
        let mut next = cell as i32;
        if columns != 0 {
            next = (cell as i32 + columns).clamp(0, count - 1);
        } else if rows != 0 {
            let moved = (row + rows) * GRID_COLUMNS as i32 + col;
            if (0..count).contains(&moved) {
                next = moved;
            } else if rows > 0 && (row + 1) * (GRID_COLUMNS as i32) < count {
                // The row below is shorter: land on its last cell.
                next = count - 1;
            }
        }
        self.letter_grid = Some(next.max(0) as usize);
    }

    /// Close the grid and scroll the list to `letter`'s heading, focusing its
    /// first application. Returns false for a letter that has no heading.
    pub fn jump_to_letter(&mut self, letter: char, apps: &[&App], size: (u32, u32)) -> bool {
        let lines = self.lines(apps, false);
        let Some(at) = lines.iter().position(|line| *line == Line::Letter(letter)) else {
            return false;
        };
        let end = lines.len().saturating_sub(visible_lines(size));
        self.app_scroll = at.min(end);
        if let Some(Line::App(index)) = lines.get(at + 1) {
            self.focus = Focus::App(*index);
        }
        self.letter_grid = None;
        true
    }

    /// Jump to the heading of the selected grid cell.
    pub fn jump_to_selected_letter(&mut self, apps: &[&App], size: (u32, u32)) -> bool {
        let letter = self
            .letter_grid
            .and_then(|cell| self.letters(apps, false).get(cell).copied());
        letter.is_some_and(|letter| self.jump_to_letter(letter, apps, size))
    }

    /// The tiles on screen, in surface coordinates.
    pub fn visible_tiles(&self, size: (u32, u32)) -> Vec<TileRect> {
        let rows = self.tile_scroll..self.tile_scroll + visible_tile_rows(size);
        tile_grid(&self.tiles, tile_columns(size))
            .into_iter()
            .filter(|rect| rows.contains(&rect.row))
            .map(|rect| TileRect {
                x: TILES_X + rect.x,
                y: TILES_TOP + rect.y - self.tile_scroll * (TILE_CELL_SIZE + TILE_GAP),
                ..rect
            })
            .collect()
    }

    /// Indexes of the applications on screen with the top of their row.
    pub fn visible_apps(
        &self,
        apps: &[&App],
        searching: bool,
        size: (u32, u32),
    ) -> Vec<(usize, u32)> {
        self.visible_column(apps, searching, size)
            .into_iter()
            .filter_map(|(line, y)| match line {
                Line::App(index) => Some((index, y)),
                _ => None,
            })
            .collect()
    }

    /// Indexes of the "Most used" entries on screen.
    pub fn visible_column_lines(
        &self,
        apps: &[&App],
        searching: bool,
        size: (u32, u32),
    ) -> VisibleRecents {
        let recents = self
            .visible_column(apps, searching, size)
            .into_iter()
            .filter_map(|(line, _)| match line {
                Line::Recent(index) => Some(index),
                _ => None,
            })
            .collect();
        VisibleRecents { recents }
    }

    fn visible_column(&self, apps: &[&App], searching: bool, size: (u32, u32)) -> Vec<(Line, u32)> {
        self.lines(apps, searching)
            .into_iter()
            .skip(self.app_scroll)
            .take(visible_lines(size))
            .enumerate()
            .map(|(row, line)| (line, APPS_TOP + row as u32 * APP_ROW))
            .collect()
    }

    pub fn hit(
        &self,
        apps: &[&App],
        searching: bool,
        size: (u32, u32),
        (x, y): (f64, f64),
    ) -> Option<Focus> {
        if !(0.0..f64::from(size.0)).contains(&x) || !(0.0..f64::from(size.1)).contains(&y) {
            return None;
        }
        let (x, y) = (x as u32, y as u32);
        let rail_w = if self.rail_open {
            RAIL_EXPANDED_WIDTH
        } else {
            RAIL_WIDTH
        };
        if x < rail_w {
            let row = y.checked_sub(rail_top(size))? / RAIL_ROW;
            return Some(Focus::Rail(row as usize)).filter(|_| (row as usize) < RAIL.len());
        }
        if x < RAIL_WIDTH + APPS_COLUMN_WIDTH {
            // The open letter grid covers the list.
            if self.letter_grid.is_some() {
                return None;
            }
            return self
                .visible_column(apps, searching, size)
                .into_iter()
                .find_map(|(line, top)| {
                    if !(top..top + APP_ROW).contains(&y) {
                        return None;
                    }
                    match line {
                        Line::App(index) => Some(Focus::App(index)),
                        Line::Recent(index) => Some(Focus::Recent(index)),
                        _ => None,
                    }
                });
        }
        self.visible_tiles(size)
            .into_iter()
            .find(|r| (r.x..r.x + r.width).contains(&x) && (r.y..r.y + r.height).contains(&y))
            .map(|r| Focus::Tile(r.index))
    }

    /// The launch action behind `focus`.
    pub fn action(&self, focus: Focus, apps: &[&App]) -> Option<String> {
        match focus {
            Focus::Rail(index) => RAIL.get(index).map(|(action, _)| (*action).to_owned()),
            Focus::App(index) | Focus::Recent(index) => {
                apps.get(index).map(|app| app.action.clone())
            }
            Focus::Tile(index) => self.tiles.get(index).map(|tile| tile.action.clone()),
        }
    }

    /// Top-left of the focused entry, where a keyboard context menu opens.
    pub fn anchor(&self, apps: &[&App], searching: bool, size: (u32, u32)) -> (f64, f64) {
        let (x, y) = match self.focus {
            Focus::Rail(index) => (RAIL_WIDTH, rail_top(size) + index as u32 * RAIL_ROW),
            Focus::App(index) | Focus::Recent(index) => (
                RAIL_WIDTH + 40,
                self.visible_column(apps, searching, size)
                    .into_iter()
                    .find(|(line, _)| match (line, self.focus) {
                        (Line::App(at), Focus::App(_)) | (Line::Recent(at), Focus::Recent(_)) => {
                            *at == index
                        }
                        _ => false,
                    })
                    .map_or(APPS_TOP, |(_, y)| y + APP_ROW / 2),
            ),
            Focus::Tile(index) => self
                .visible_tiles(size)
                .into_iter()
                .find(|rect| rect.index == index)
                .map_or((TILES_X, TILES_TOP), |r| (r.x + 24, r.y + 24)),
        };
        (f64::from(x), f64::from(y))
    }

    /// Wheel over a column scrolls it by whole rows. Returns whether it moved.
    pub fn scroll(
        &mut self,
        apps: &[&App],
        searching: bool,
        size: (u32, u32),
        x: f64,
        steps: f64,
    ) -> bool {
        self.wheel += steps;
        let rows = self.wheel.trunc();
        self.wheel -= rows;
        let before = (self.app_scroll, self.tile_scroll);
        if x >= f64::from(RAIL_WIDTH + APPS_COLUMN_WIDTH) {
            let next = i64::from(self.tile_scroll) + rows as i64;
            self.tile_scroll = next.clamp(0, i64::from(self.tile_scroll_end(size))) as u32;
        } else {
            let end = self
                .lines(apps, searching)
                .len()
                .saturating_sub(visible_lines(size));
            let next = self.app_scroll as i64 + rows as i64 * 3;
            self.app_scroll = next.clamp(0, end as i64) as usize;
        }
        before != (self.app_scroll, self.tile_scroll)
    }

    fn tile_scroll_end(&self, size: (u32, u32)) -> u32 {
        tile_grid(&self.tiles, tile_columns(size))
            .last()
            .map_or(0, |rect| rect.row + 1)
            .saturating_sub(visible_tile_rows(size))
    }

    /// Keep focus and scroll valid after the query, tiles or size changed.
    pub fn clamp(&mut self, apps: &[&App], searching: bool, size: (u32, u32)) {
        self.focus = match self.focus {
            Focus::App(index) => Focus::App(index.min(apps.len().saturating_sub(1))),
            Focus::Recent(index) if self.recent_indexes(apps, searching).contains(&index) => {
                Focus::Recent(index)
            }
            Focus::Recent(_) => Focus::App(0),
            Focus::Tile(_) if self.tiles.is_empty() => Focus::App(0),
            Focus::Tile(index) => Focus::Tile(index.min(self.tiles.len() - 1)),
            rail => rail,
        };
        let end = self
            .lines(apps, searching)
            .len()
            .saturating_sub(visible_lines(size));
        self.app_scroll = self.app_scroll.min(end);
        if self.letter_grid.is_some() && self.letters(apps, searching).is_empty() {
            self.letter_grid = None;
        }
        self.tile_scroll = self.tile_scroll.min(self.tile_scroll_end(size));
    }

    pub fn reveal(&mut self, apps: &[&App], searching: bool, size: (u32, u32)) {
        match self.focus {
            Focus::Rail(_) => {}
            Focus::App(index) | Focus::Recent(index) => {
                let lines = self.lines(apps, searching);
                let wanted = match self.focus {
                    Focus::Recent(_) => Line::Recent(index),
                    _ => Line::App(index),
                };
                let at = lines.iter().position(|line| *line == wanted);
                let Some(at) = at else { return };
                // Show the heading together with its first entry.
                let top = match at.checked_sub(1).map(|above| lines[above]) {
                    Some(Line::Letter(_) | Line::RecentHeading) => at - 1,
                    _ => at,
                };
                self.app_scroll = self
                    .app_scroll
                    .min(top)
                    .max((at + 1).saturating_sub(visible_lines(size)));
            }
            Focus::Tile(index) => {
                let grid = tile_grid(&self.tiles, tile_columns(size));
                let Some(rect) = grid.get(index) else { return };
                self.tile_scroll = self
                    .tile_scroll
                    .min(rect.row)
                    .max((rect.row + 1).saturating_sub(visible_tile_rows(size)));
            }
        }
    }

    pub fn step(&mut self, step: Move, apps: &[&App], searching: bool, size: (u32, u32)) {
        self.clamp(apps, searching, size);
        self.focus = self.next_focus(step, apps, searching, size);
        self.reveal(apps, searching, size);
    }

    fn next_focus(&self, step: Move, apps: &[&App], searching: bool, size: (u32, u32)) -> Focus {
        let column = match self.focus {
            Focus::Rail(_) => 0,
            Focus::App(_) | Focus::Recent(_) => 1,
            Focus::Tile(_) => 2,
        };
        // Enter another column at its first entry on screen; skip empty ones.
        let enter = |delta: i32, wrap: bool| {
            let mut to = column;
            loop {
                to += delta;
                if !(0..3).contains(&to) {
                    if !wrap {
                        return self.focus;
                    }
                    to = to.rem_euclid(3);
                }
                match to {
                    0 => return Focus::Rail(0),
                    1 if !apps.is_empty() => {
                        return self
                            .column(apps, searching)
                            .first()
                            .copied()
                            .unwrap_or(Focus::App(0))
                    }
                    2 if !self.tiles.is_empty() => {
                        let first = self.visible_tiles(size).first().map_or(0, |r| r.index);
                        return Focus::Tile(first);
                    }
                    _ => {}
                }
            }
        };
        match step {
            Move::NextColumn => return enter(1, true),
            Move::PreviousColumn => return enter(-1, true),
            _ => {}
        }
        if let Focus::Tile(index) = self.focus {
            let grid = tile_grid(&self.tiles, tile_columns(size));
            let here = grid[index];
            let vertical = |row: Option<u32>| {
                let row = row?;
                let distance = |r: &&TileRect| (r.x + r.width / 2).abs_diff(here.x + 48);
                grid.iter().filter(|r| r.row == row).min_by_key(distance)
            };
            let page = visible_tile_rows(size);
            let last = grid.len() - 1;
            let found = match step {
                Move::Up => vertical(here.row.checked_sub(1)),
                Move::Down => vertical(Some(here.row + 1)),
                Move::PageUp => vertical(Some(here.row.saturating_sub(page))),
                Move::PageDown => vertical(Some((here.row + page).min(grid[last].row))),
                Move::Home => grid.first(),
                Move::End => grid.last(),
                Move::Right => grid.get(index + 1).filter(|r| r.row == here.row),
                Move::Left => match index.checked_sub(1).map(|left| &grid[left]) {
                    Some(left) if left.row == here.row => Some(left),
                    _ => return enter(-1, false),
                },
                _ => None,
            };
            return found.map_or(self.focus, |rect| Focus::Tile(rect.index));
        }
        match step {
            Move::Left => return enter(-1, false),
            Move::Right => return enter(1, false),
            _ => {}
        }
        let order = self.column(apps, searching);
        let (index, count) = match self.focus {
            Focus::Rail(index) => (index, RAIL.len()),
            Focus::App(_) | Focus::Recent(_) => (
                order.iter().position(|f| *f == self.focus).unwrap_or(0),
                order.len(),
            ),
            Focus::Tile(_) => return self.focus,
        };
        let last = count.saturating_sub(1);
        let page = visible_lines(size).saturating_sub(1);
        let next = match step {
            Move::Up => index.saturating_sub(1),
            Move::Down => (index + 1).min(last),
            Move::PageUp => index.saturating_sub(page),
            Move::PageDown => (index + page).min(last),
            Move::Home => 0,
            _ => last,
        };
        match self.focus {
            Focus::Rail(_) => Focus::Rail(next),
            _ => order.get(next).copied().unwrap_or(self.focus),
        }
    }
}

pub(crate) struct Colors {
    pub body: u32,
    pub rail: u32,
    pub ink: u32,
    pub muted: u32,
    pub hover: u32,
}

impl Colors {
    pub fn new(dark: bool) -> Self {
        let [body, rail, ink, muted, hover] = if dark {
            [
                0xff1f_1f1f,
                0xff16_1616,
                0xffff_ffff,
                0xffa0_a0a0,
                0xff3a_3a3a,
            ]
        } else {
            [
                0xfff3_f3f3,
                0xffe6_e6e6,
                0xff11_1111,
                0xff55_5555,
                0xffd6_d6d6,
            ]
        };
        Self {
            body,
            rail,
            ink,
            muted,
            hover,
        }
    }
}

pub struct Inputs<'a> {
    pub style: &'a PanelStyle,
    pub prefs: &'a Win10Prefs,
    pub state: &'a State,
    pub apps: &'a [&'a App],
    pub searching: bool,
    /// Paint the list title; off while the query takes its place.
    pub heading: bool,
    /// 26 px RGBA picture of the user.
    pub avatar: Option<&'a [u8]>,
}

/// Everything except the typed query, which the caller draws at
/// `QUERY_ORIGIN` together with the input method's preedit.
pub fn paint(canvas: &mut [u8], size: (u32, u32), inputs: &Inputs<'_>) {
    paint_with_motion(canvas, size, inputs, 1.0);
}

pub fn paint_with_motion(
    canvas: &mut [u8],
    size: (u32, u32),
    inputs: &Inputs<'_>,
    letter_progress: f32,
) {
    let Inputs { style, state, .. } = *inputs;
    let (w, h) = size;
    let colors = Colors::new(inputs.prefs.dark_mode);
    let accent = inputs.prefs.accent_argb();
    let outer_border = if inputs.prefs.dark_mode {
        0xff4f_4f4f
    } else {
        0xffb8_b8b8
    };
    raster::fill_rect(canvas, w, h, 0, 0, w, h, colors.body);
    raster::fill_rect(canvas, w, h, 0, 0, RAIL_WIDTH, h, colors.rail);
    raster::fill_rect(canvas, w, h, 0, 0, w, 1, outer_border);
    raster::fill_rect(canvas, w, h, w.saturating_sub(1), 0, 1, h, outer_border);
    // Win10 top hamburger glyph on the left rail (matches bottom rail icon ink).
    for dy in [17u32, 22, 27] {
        raster::fill_rect(canvas, w, h, 16, dy, 16, 1, colors.ink);
    }
    let line = crate::win10_taskbar::text_line(style);

    for index in 0..RAIL.len() {
        let y = rail_top(size) + index as u32 * RAIL_ROW;
        if state.focus == Focus::Rail(index) {
            raster::fill_rect(canvas, w, h, 0, y, RAIL_WIDTH, RAIL_ROW, colors.hover);
        }
        match inputs.avatar.filter(|_| index == 0) {
            Some(rgba) => paint_avatar(canvas, size, (11, y + 11), rgba),
            None => paint_rail_glyph(canvas, size, (16, y + 16), index, colors.ink),
        }
    }

    if inputs.heading {
        let (x, y) = QUERY_ORIGIN;
        draw_rice_text(canvas, w, h, x, y, t("All apps"), colors.muted, style);
    }
    if inputs.apps.is_empty() {
        let text = if inputs.searching {
            t("No matching apps")
        } else {
            t("No installed apps")
        };
        let y = APPS_TOP + 12;
        draw_rice_text(canvas, w, h, RAIL_WIDTH + 12, y, text, colors.muted, style);
    }
    for (entry, y) in state.visible_column(inputs.apps, inputs.searching, size) {
        let text_y = y + APP_ROW.saturating_sub(line) / 2;
        match entry {
            Line::RecentHeading => {
                let x = RAIL_WIDTH + 12;
                draw_rice_text(canvas, w, h, x, text_y, t("Most used"), colors.muted, style);
            }
            Line::Letter(letter) => {
                let x = RAIL_WIDTH + 12;
                let letter = letter.to_string();
                draw_rice_text(canvas, w, h, x, text_y, &letter, colors.muted, style);
            }
            Line::App(index) | Line::Recent(index) => {
                let app = inputs.apps[index];
                let (x, width) = (RAIL_WIDTH + 4, APPS_COLUMN_WIDTH - 8);
                let own = if matches!(entry, Line::Recent(_)) {
                    Focus::Recent(index)
                } else {
                    Focus::App(index)
                };
                if state.focus == own {
                    raster::fill_rect(canvas, w, h, x, y, width, APP_ROW, colors.hover);
                }
                let icon_plate = if inputs.prefs.dark_mode {
                    0xff2e_2e2e
                } else {
                    0xffe4_e4e4
                };
                raster::fill_rect(canvas, w, h, x + 8, y + 4, 28, 28, icon_plate);
                paint_icon(canvas, size, (x + 12, y + 8, 20), &app.path);
                let name = fit_rice_text(&app.name, width - 56, style);
                draw_rice_text(canvas, w, h, x + 46, text_y, &name, colors.ink, style);
            }
        }
    }

    if let Some(selected) = state.letter_grid {
        let letters = state.letters(inputs.apps, false);
        raster::fill_rect(
            canvas,
            w,
            h,
            RAIL_WIDTH,
            APPS_TOP,
            APPS_COLUMN_WIDTH,
            h.saturating_sub(APPS_TOP),
            colors.body,
        );
        let letter_eased = crate::anim::ease_out_quint(letter_progress.clamp(0.0, 1.0));
        let cell_scale = 0.82 + 0.18 * letter_eased;
        for (cell, letter) in letters.iter().enumerate() {
            let (x, y) = State::grid_cell_origin(cell);
            let cell_sz = ((GRID_CELL as f32) * cell_scale).round().max(1.0) as u32;
            let pad = GRID_CELL.saturating_sub(cell_sz) / 2;
            let face = if cell == selected {
                accent
            } else {
                colors.hover
            };
            raster::fill_rect(canvas, w, h, x + pad, y + pad, cell_sz, cell_sz, face);
            let text = letter.to_string();
            let ty = y + GRID_CELL.saturating_sub(line) / 2;
            draw_rice_text(canvas, w, h, x + 14, ty, &text, colors.ink, style);
        }
    }

    if state.tiles.is_empty() {
        let text = t("No pinned items");
        draw_rice_text(canvas, w, h, TILES_X, TILES_TOP, text, colors.muted, style);
    } else {
        draw_rice_text(canvas, w, h, TILES_X, 18, t("Pinned"), colors.muted, style);
    }
    for rect in state.visible_tiles(size) {
        let tile = &state.tiles[rect.index];
        let mut fill = |x, y, rw, rh, color| raster::fill_rect(canvas, w, h, x, y, rw, rh, color);
        let tile_border = if inputs.prefs.dark_mode {
            0xff44_4444
        } else {
            0xffc6_c6c6
        };
        let face = tile.accent.unwrap_or(if inputs.prefs.dark_mode {
            0xff2d_2d2d
        } else {
            0xffe5_e5e5
        });
        fill(rect.x, rect.y, rect.width, rect.height, tile_border);
        fill(rect.x + 1, rect.y + 1, rect.width - 2, rect.height - 2, face);
        if state.focus == Focus::Tile(rect.index) {
            let (right, bottom) = (rect.x + rect.width - 2, rect.y + rect.height - 2);
            fill(rect.x, rect.y, rect.width, 2, colors.ink);
            fill(rect.x, bottom, rect.width, 2, colors.ink);
            fill(rect.x, rect.y, 2, rect.height, colors.ink);
            fill(right, rect.y, 2, rect.height, colors.ink);
        }
        let icon = (rect.x + (rect.width - 32) / 2, rect.y + 24, 32);
        paint_icon(canvas, size, icon, &tile.path);
        let label = fit_rice_text(&tile.label, rect.width - 16, style);
        let y = rect.y + rect.height - line - 8;
        // White text on a light accent would vanish.
        let ink = if luminance(face) > 160 {
            0xff11_1111
        } else {
            0xffff_ffff
        };
        draw_rice_text(canvas, w, h, rect.x + 8, y, &label, ink, style);
    }
}

/// Overlay the expanded left navigation rail (hamburger toggle) across `progress` (`0.0..=1.0`).
#[allow(clippy::too_many_arguments)]
pub fn paint_expanded_rail(
    canvas: &mut [u8],
    size: (u32, u32),
    style: &PanelStyle,
    prefs: &Win10Prefs,
    state: &State,
    avatar: Option<&[u8]>,
    user_name: &str,
    progress: f32,
) {
    let p = progress.clamp(0.0, 1.0);
    if p <= 0.001 {
        return;
    }
    let (w, h) = size;
    let rw = (RAIL_WIDTH + ((RAIL_EXPANDED_WIDTH - RAIL_WIDTH) as f32 * p).round() as u32).min(w);
    let colors = Colors::new(prefs.dark_mode);
    let outer_border = if prefs.dark_mode {
        0xff4f_4f4f
    } else {
        0xffb8_b8b8
    };
    let line = crate::win10_taskbar::text_line(style);

    // Soft 6 px drop shadow to the right of the expanded rail.
    let scale120 = raster::paint_scale();
    let buf_w = raster::scale_len(w, scale120) as usize;
    let buf_h = raster::scale_len(h, scale120) as usize;
    let stride = buf_w * 4;
    if stride > 0 && canvas.len() >= stride * buf_h {
        let shadow_start = raster::scale_len(rw, scale120) as usize;
        let shadow_w = raster::scale_len(6, scale120).max(1) as usize;
        for dx in 0..shadow_w {
            let x = shadow_start + dx;
            if x >= buf_w {
                break;
            }
            let frac = 1.0 - (dx as f32 / shadow_w as f32);
            let k = (256.0 * (1.0 - 0.25 * p * frac)).round().clamp(0.0, 256.0) as u32;
            for y in 0..buf_h {
                let i = y * stride + x * 4;
                canvas[i] = ((u32::from(canvas[i]) * k) >> 8) as u8;
                canvas[i + 1] = ((u32::from(canvas[i + 1]) * k) >> 8) as u8;
                canvas[i + 2] = ((u32::from(canvas[i + 2]) * k) >> 8) as u8;
            }
        }
    }

    raster::fill_rect(canvas, w, h, 0, 1, rw, h.saturating_sub(1), colors.rail);
    raster::fill_rect(canvas, w, h, rw.saturating_sub(1), 1, 1, h.saturating_sub(1), outer_border);
    for dy in [17u32, 22, 27] {
        raster::fill_rect(canvas, w, h, 16, dy, 16, 1, colors.ink);
    }
    let show_labels = rw > RAIL_WIDTH + 20;
    if show_labels {
        let max_label = rw.saturating_sub(RAIL_WIDTH + 12);
        let heading = t("start").to_uppercase();
        let fitted = fit_rice_text(&heading, max_label, style);
        draw_rice_text(canvas, w, h, RAIL_WIDTH + 4, 16, &fitted, colors.ink, style);
    }
    for index in 0..RAIL.len() {
        let y = rail_top(size) + index as u32 * RAIL_ROW;
        if state.focus == Focus::Rail(index) {
            raster::fill_rect(
                canvas,
                w,
                h,
                0,
                y,
                rw.saturating_sub(1),
                RAIL_ROW,
                colors.hover,
            );
        }
        match avatar.filter(|_| index == 0) {
            Some(rgba) => paint_avatar(canvas, size, (11, y + 11), rgba),
            None => paint_rail_glyph(canvas, size, (16, y + 16), index, colors.ink),
        }
        if show_labels {
            let max_label = rw.saturating_sub(RAIL_WIDTH + 12);
            let label = if index == 0 && !user_name.is_empty() {
                user_name
            } else if RAIL[index].0 == "turn-off" {
                t("Power")
            } else {
                t(RAIL[index].1)
            };
            let fitted = fit_rice_text(label, max_label, style);
            let ly = y + RAIL_ROW.saturating_sub(line) / 2;
            draw_rice_text(canvas, w, h, RAIL_WIDTH + 4, ly, &fitted, colors.ink, style);
        }
    }
}

fn luminance(argb: u32) -> u32 {
    let [b, g, r, _] = argb.to_le_bytes().map(u32::from);
    (r * 299 + g * 587 + b * 114) / 1000
}

fn blit(canvas: &mut [u8], size: (u32, u32), rect: (u32, u32, u32, u32), rgba: &[u8], edge: u32) {
    let (_, _, width, height) = raster::scaled_rect(0, 0, size.0, size.1);
    raster::blit_rgba_px(canvas, (width, height), rect, (edge, edge), |x, y| {
        let at = ((y * edge + x) * 4) as usize;
        rgba.get(at..at + 4)
            .map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
    });
}

fn paint_avatar(canvas: &mut [u8], size: (u32, u32), (x, y): (u32, u32), rgba: &[u8]) {
    let (_, _, width, height) = raster::scaled_rect(0, 0, size.0, size.1);
    let rect = raster::scaled_rect(x, y, 26, 26);
    let r = 13.0_f32;
    let c = r - 0.5;
    raster::blit_rgba_px(canvas, (width, height), rect, (26, 26), |px, py| {
        let dx = px as f32 - c;
        let dy = py as f32 - c;
        if dx * dx + dy * dy > r * r {
            return [0; 4];
        }
        let at = ((py * 26 + px) * 4) as usize;
        rgba.get(at..at + 4)
            .map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
    });
}

pub(crate) fn paint_icon(
    canvas: &mut [u8],
    size: (u32, u32),
    (x, y, edge): (u32, u32, u32),
    entry: &Path,
) {
    let rect = raster::scaled_rect(x, y, edge, edge);
    if let Some(icon) = app_icons::start_icon(entry, rect.2.clamp(8, 128)) {
        blit(canvas, size, rect, &icon.rgba, icon.size);
        return;
    }
    use crate::desktop_art::{self, Set};
    desktop_art::paint_icon(canvas, size, Set::Ten, "app", (x, y, edge));
}

/// Original 16 px line glyphs, in `RAIL` order.
fn paint_rail_glyph(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    (x, y): (u32, u32),
    index: usize,
    ink: u32,
) {
    use crate::meridian_glyphs::{paint, Shape};
    use std::f32::consts::{FRAC_PI_2, PI};
    const LINE: f32 = 1.2;
    let at = |dx: f32, dy: f32| (x as f32 + dx, y as f32 + dy);
    let seg = |a: (f32, f32), b: (f32, f32)| Shape::Seg {
        a: at(a.0, a.1),
        b: at(b.0, b.1),
        w: LINE,
    };
    let frame = |c: (f32, f32), half: (f32, f32), r: f32| Shape::RRectLine {
        c: at(c.0, c.1),
        half,
        r,
        w: LINE,
    };
    let disc = |c: (f32, f32), r: f32| Shape::Disc { c: at(c.0, c.1), r };
    let shapes = match index {
        // Person.
        0 => vec![
            frame((8.0, 4.2), (3.4, 3.4), 3.4),
            Shape::Arc {
                c: at(8.0, 15.4),
                r: 6.2,
                a0: PI,
                a1: 2.0 * PI,
                w: LINE,
            },
        ],
        // Sheet with text lines.
        1 => vec![
            frame((8.0, 8.0), (5.5, 7.4), 0.6),
            seg((5.5, 5.0), (10.5, 5.0)),
            seg((5.5, 8.0), (10.5, 8.0)),
            seg((5.5, 11.0), (8.5, 11.0)),
        ],
        // Framed landscape.
        2 => vec![
            frame((8.0, 8.0), (7.4, 5.6), 0.6),
            disc((11.4, 5.8), 1.2),
            seg((1.4, 11.6), (5.4, 7.4)),
            seg((5.4, 7.4), (9.4, 11.6)),
            seg((8.4, 10.4), (10.4, 8.8)),
            seg((10.4, 8.8), (14.0, 11.8)),
        ],
        // Settings gear (Windows 10 style).
        3 => {
            let mut shapes = vec![Shape::Arc {
                c: at(8.0, 8.0),
                r: 3.8,
                a0: 0.0,
                a1: 2.0 * PI,
                w: LINE,
            }];
            for step in 0..8 {
                let (sin, cos) = (step as f32 * std::f32::consts::FRAC_PI_4).sin_cos();
                shapes.push(seg((8.0 + cos * 4.8, 8.0 + sin * 4.8), (8.0 + cos * 6.8, 8.0 + sin * 6.8)));
            }
            shapes
        }
        // Power.
        _ => vec![
            Shape::Arc {
                c: at(8.0, 8.8),
                r: 6.2,
                a0: 0.65 - FRAC_PI_2,
                a1: 3.0 * FRAC_PI_2 - 0.65,
                w: LINE,
            },
            seg((8.0, 1.2), (8.0, 7.6)),
        ],
    };
    paint(canvas, w, h, &shapes, ink, 1.0);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::win10_taskbar::Win10Tile;

    const SIZE: (u32, u32) = (WIDTH, HEIGHT);

    fn app(id: &str, name: &str) -> App {
        App {
            action: format!("desktop:{id}.desktop"),
            name: name.into(),
            search_text: String::new(),
            path: format!("/nonexistent/{id}.desktop").into(),
            category: installed_apps::Category::Other,
        }
    }

    fn many(count: usize) -> Vec<App> {
        (0..count)
            .map(|n| app(&format!("a{n}"), &format!("App {n:02}")))
            .collect()
    }

    fn tile(id: &str, wide: bool) -> Win10Tile {
        Win10Tile {
            app_id: id.into(),
            label: String::new(),
            wide,
            accent_override: None,
        }
    }

    fn state(apps: &[App], tiles: &[(&str, bool)]) -> State {
        let prefs = Win10Prefs {
            tiles: tiles.iter().map(|(id, wide)| tile(id, *wide)).collect(),
            ..Win10Prefs::default()
        };
        State {
            tiles: resolve_tiles(&prefs, apps),
            ..State::default()
        }
    }

    #[test]
    fn search_prefers_names_that_start_with_the_query() {
        let apps = [
            app("a", "File Roller"),
            app("w", "Waterfox"),
            app("f", "Foxit"),
        ];
        let names = |query| -> Vec<_> {
            filter_apps(&apps, query)
                .iter()
                .map(|app| app.name.as_str())
                .collect()
        };
        assert_eq!(names("FOX"), ["Foxit", "Waterfox"]);
        assert_eq!(names(" "), ["File Roller", "Waterfox", "Foxit"]);
        assert!(names("zzz").is_empty());
        // A typo still finds the app, after the real hits.
        assert_eq!(names("fxt"), ["Foxit"]);
        assert_eq!(names("wtrfx"), ["Waterfox"]);
    }

    #[test]
    fn tiles_skip_missing_and_repeated_apps_and_never_overlap() {
        let apps = many(8);
        let state = state(
            &apps,
            &[
                ("a0", true),
                ("a1", false),
                ("gone", true),
                ("a2", false),
                ("a0", false),
                ("a3", false),
                ("a4", true),
            ],
        );
        assert_eq!(state.tiles.len(), 5);
        assert_eq!(state.tiles[0].label, "App 00");
        let rects = state.visible_tiles(SIZE);
        assert_eq!(rects.len(), 5);
        for (n, a) in rects.iter().enumerate() {
            assert!(a.x + a.width <= WIDTH && a.y + a.height <= HEIGHT);
            for b in &rects[n + 1..] {
                let apart = a.x + a.width <= b.x
                    || b.x + b.width <= a.x
                    || a.y + a.height <= b.y
                    || b.y + b.height <= a.y;
                assert!(apart, "{a:?} {b:?}");
            }
            let middle = (f64::from(a.x + a.width / 2), f64::from(a.y + a.height / 2));
            assert_eq!(
                state.hit(&[], false, SIZE, middle),
                Some(Focus::Tile(a.index))
            );
        }
        // The old invisible tile area over the application list is gone.
        assert_eq!(state.hit(&[], false, SIZE, (200.0, 60.0)), None);
    }

    #[test]
    fn small_screens_shrink_the_menu_or_refuse_it() {
        assert_eq!(surface_size((1366, 768), 40), Some((640, 560)));
        assert_eq!(surface_size((600, 480), 40), Some((600, 440)));
        assert_eq!(surface_size((320, 240), 40), None);
        let apps = many(9);
        let ids: Vec<String> = (0..9).map(|n| format!("a{n}")).collect();
        let tiles: Vec<_> = ids.iter().map(|id| (id.as_str(), true)).collect();
        let state = state(&apps, &tiles);
        for size in [(600, 440), (480, 320), (436, 320)] {
            for rect in state.visible_tiles(size) {
                assert!(rect.x + rect.width <= size.0 && rect.y + rect.height <= size.1);
            }
        }
    }

    #[test]
    fn pointer_reaches_rail_and_apps_but_not_letter_headings() {
        let apps = many(30);
        let apps: Vec<_> = apps.iter().collect();
        let state = State::default();
        let hit = |x, y| state.hit(&apps, false, SIZE, (x, y));
        assert_eq!(hit(100.0, f64::from(APPS_TOP) + 5.0), None);
        let second = f64::from(APPS_TOP + APP_ROW) + 5.0;
        assert_eq!(hit(100.0, second), Some(Focus::App(0)));
        assert_eq!(hit(10.0, 559.0), Some(Focus::Rail(RAIL.len() - 1)));
        assert_eq!(hit(10.0, 10.0), None);
        assert_eq!(hit(-1.0, 10.0), None);
        assert_eq!(hit(f64::NAN, 10.0), None);
        // Search results have no headings.
        let first = f64::from(APPS_TOP) + 5.0;
        assert_eq!(
            state.hit(&apps, true, SIZE, (100.0, first)),
            Some(Focus::App(0))
        );
    }

    #[test]
    fn keyboard_walks_all_three_columns_and_keeps_the_focus_visible() {
        let apps = many(40);
        let mut state = state(&apps, &[("a0", true), ("a1", false), ("a2", false)]);
        let apps: Vec<_> = apps.iter().collect();
        let go = |state: &mut State, step| {
            state.step(step, &apps, false, SIZE);
            state.focus
        };
        assert_eq!(go(&mut state, Move::End), Focus::App(39));
        assert!(state
            .visible_apps(&apps, false, SIZE)
            .iter()
            .any(|(index, _)| *index == 39));
        assert_eq!(go(&mut state, Move::Down), Focus::App(39));
        assert_eq!(go(&mut state, Move::Home), Focus::App(0));
        assert_eq!(state.app_scroll, 0);
        assert_eq!(go(&mut state, Move::Right), Focus::Tile(0));
        assert_eq!(go(&mut state, Move::Right), Focus::Tile(1));
        assert_eq!(go(&mut state, Move::Right), Focus::Tile(1));
        assert_eq!(go(&mut state, Move::Down), Focus::Tile(2));
        assert_eq!(go(&mut state, Move::Up), Focus::Tile(0));
        assert_eq!(go(&mut state, Move::Left), Focus::App(0));
        assert_eq!(go(&mut state, Move::Left), Focus::Rail(0));
        assert_eq!(go(&mut state, Move::Left), Focus::Rail(0));
        assert_eq!(go(&mut state, Move::PreviousColumn), Focus::Tile(0));
        assert_eq!(go(&mut state, Move::NextColumn), Focus::Rail(0));
    }

    #[test]
    fn focus_survives_an_empty_search_and_removed_tiles() {
        let apps = many(3);
        let mut state = state(&apps, &[("a0", false)]);
        state.focus = Focus::Tile(0);
        state.tiles.clear();
        state.clamp(&[], true, SIZE);
        assert_eq!(state.focus, Focus::App(0));
        assert_eq!(state.action(state.focus, &[]), None);
        for step in [Move::Down, Move::Right, Move::End, Move::NextColumn] {
            state.step(step, &[], true, SIZE);
        }
    }

    #[test]
    fn wheel_scrolls_only_the_column_under_the_pointer() {
        let apps = many(40);
        let ids: Vec<String> = (0..30).map(|n| format!("a{n}")).collect();
        let tiles: Vec<_> = ids.iter().map(|id| (id.as_str(), false)).collect();
        let mut state = state(&apps, &tiles);
        let apps: Vec<_> = apps.iter().collect();
        assert!(state.scroll(&apps, false, SIZE, 400.0, 1.0));
        assert_eq!((state.app_scroll, state.tile_scroll), (0, 1));
        assert!(state.scroll(&apps, false, SIZE, 100.0, 1.0));
        assert_eq!((state.app_scroll, state.tile_scroll), (3, 1));
        assert!(!state.scroll(&apps, false, SIZE, 100.0, 0.4));
        state.scroll(&apps, false, SIZE, 400.0, 1000.0);
        let shown = state.visible_tiles(SIZE);
        assert_eq!(shown.last().unwrap().index, 29);
        assert!(shown.len() > 12);
    }

    #[test]
    fn paints_three_columns_and_marks_the_focus() {
        let style = crate::recipe::load("win10").unwrap();
        let apps = many(12);
        let mut state = state(&apps, &[("a0", true), ("a1", false)]);
        state.focus = Focus::Tile(0);
        let apps: Vec<_> = apps.iter().collect();
        for dark in [true, false] {
            let prefs = Win10Prefs {
                dark_mode: dark,
                ..Win10Prefs::default()
            };
            let mut canvas = vec![0; (WIDTH * HEIGHT * 4) as usize];
            paint(
                &mut canvas,
                SIZE,
                &Inputs {
                    style: &style,
                    prefs: &prefs,
                    state: &state,
                    apps: &apps,
                    searching: false,
                    heading: true,
                    avatar: None,
                },
            );
            let pixel = |x: u32, y: u32| {
                let at = ((y * WIDTH + x) * 4) as usize;
                u32::from_le_bytes(canvas[at..at + 4].try_into().unwrap())
            };
            let colors = Colors::new(dark);
            let tiles = state.visible_tiles(SIZE);
            assert_eq!(pixel(2, 2), colors.rail);
            assert_eq!(pixel(RAIL_WIDTH + 2, 2), colors.body);
            let expected_tile = if dark { 0xff2d_2d2d } else { 0xffe5_e5e5 };
            assert_eq!(pixel(tiles[0].x, tiles[0].y), colors.ink, "focus frame");
            assert_eq!(pixel(tiles[1].x + 2, tiles[1].y + 2), expected_tile);
            assert!(canvas.chunks_exact(4).all(|pixel| pixel[3] == 255));
        }
    }

    fn lettered(names: &[&str]) -> Vec<App> {
        names
            .iter()
            .enumerate()
            .map(|(n, name)| app(&format!("l{n}"), name))
            .collect()
    }

    #[test]
    fn most_used_section_tops_the_list_and_joins_keyboard_order() {
        let apps = many(10);
        let list: Vec<_> = apps.iter().collect();
        let mut state = State::default();
        state.recents = vec![
            "desktop:a3.desktop".into(),
            "desktop:gone.desktop".into(),
            "desktop:a3.desktop".into(),
            "desktop:a7.desktop".into(),
        ];
        // Heading, two entries (unknown and repeated ids skipped), then the list.
        assert_eq!(state.recent_indexes(&list, false), [3, 7]);
        let lines = state.lines(&list, false);
        assert_eq!(
            &lines[..4],
            &[
                Line::RecentHeading,
                Line::Recent(3),
                Line::Recent(7),
                Line::Letter('A')
            ]
        );
        let first = f64::from(APPS_TOP + APP_ROW) + 5.0;
        assert_eq!(
            state.hit(&list, false, SIZE, (100.0, first)),
            Some(Focus::Recent(3))
        );
        assert_eq!(
            state.action(Focus::Recent(3), &list).unwrap(),
            "desktop:a3.desktop"
        );
        let go = |state: &mut State, step| {
            state.step(step, &list, false, SIZE);
            state.focus
        };
        assert_eq!(go(&mut state, Move::Home), Focus::Recent(3));
        assert_eq!(state.app_scroll, 0);
        assert_eq!(go(&mut state, Move::Down), Focus::Recent(7));
        assert_eq!(go(&mut state, Move::Down), Focus::App(0));
        assert_eq!(go(&mut state, Move::Up), Focus::Recent(7));
        assert_eq!(go(&mut state, Move::End), Focus::App(9));
        // Searching and an empty history show no section.
        assert!(state.recent_indexes(&list, true).is_empty());
        state.recents.clear();
        assert_eq!(state.lines(&list, false)[0], Line::Letter('A'));
        state.focus = Focus::Recent(3);
        state.clamp(&list, false, SIZE);
        assert_eq!(state.focus, Focus::App(0));
    }

    #[test]
    fn letter_grid_jumps_to_headings_by_pointer_and_keyboard() {
        let names: Vec<String> = ('A'..='H')
            .flat_map(|c| (0..4).map(move |n| format!("{c}pp {n}")))
            .collect();
        let names: Vec<&str> = names.iter().map(String::as_str).collect();
        let apps = lettered(&names);
        let list: Vec<_> = apps.iter().collect();
        let mut state = State::default();
        // Headings sit in the list and can be hit.
        let heading = (100.0, f64::from(APPS_TOP) + 5.0);
        assert_eq!(state.letter_at(&list, false, SIZE, heading), Some('A'));
        assert_eq!(state.letter_at(&list, true, SIZE, heading), None);
        assert_eq!(state.letter_at(&list, false, SIZE, (10.0, heading.1)), None);
        assert_eq!(state.letters(&list, false).len(), 8);
        assert!(state.open_letter_grid(&list, false));
        assert!(
            !State::default().open_letter_grid(&list, true),
            "no headings while searching"
        );
        assert_eq!(state.letter_grid, Some(0));
        // The open grid covers the list for the pointer.
        assert_eq!(state.hit(&list, false, SIZE, (100.0, 100.0)), None);
        // Cell 7 is H; the keyboard reaches it and the list scrolls there.
        for _ in 0..7 {
            state.grid_step(1, 0, &list);
        }
        assert_eq!(state.letter_grid, Some(7));
        state.grid_step(-1, 0, &list);
        state.grid_step(0, 1, &list);
        assert_eq!(state.letter_grid, Some(6), "row below is shorter: stay put");
        state.grid_step(0, -1, &list);
        assert_eq!(state.letter_grid, Some(0));
        state.grid_step(1, 0, &list);
        assert_eq!(state.letter_grid, Some(1));
        assert!(state.jump_to_selected_letter(&list, SIZE));
        assert_eq!(state.letter_grid, None);
        assert_eq!(state.focus, Focus::App(4));
        assert!(state.app_scroll > 0);
        assert!(state
            .visible_apps(&list, false, SIZE)
            .iter()
            .any(|(index, _)| *index == 4));
        // Pointer: the cell under the click is the one that jumps.
        state.open_letter_grid(&list, false);
        let (x, y) = State::grid_cell_origin(3);
        let cell = state.grid_cell_at(&list, (f64::from(x) + 4.0, f64::from(y) + 4.0));
        assert_eq!(cell, Some(3));
        assert_eq!(state.grid_cell_at(&list, (f64::from(x) + 4.0, 500.0)), None);
        state.letter_grid = cell;
        assert!(state.jump_to_selected_letter(&list, SIZE));
        assert_eq!(state.focus, Focus::App(12));
        // Unknown letters do not move anything.
        assert!(!state.jump_to_letter('Z', &list, SIZE));
        // Typing letters still searches: the grid is closed again.
        assert_eq!(state.letter_grid, None);
    }

    #[test]
    fn grid_and_most_used_paint_without_overflow() {
        let style = crate::recipe::load("win10").unwrap();
        let apps = many(12);
        let list: Vec<_> = apps.iter().collect();
        let mut state = State::default();
        state.recents = vec!["desktop:a2.desktop".into()];
        let prefs = Win10Prefs::default();
        for grid in [None, Some(0)] {
            state.letter_grid = grid;
            let mut canvas = vec![0; (WIDTH * HEIGHT * 4) as usize];
            paint(
                &mut canvas,
                SIZE,
                &Inputs {
                    style: &style,
                    prefs: &prefs,
                    state: &state,
                    apps: &list,
                    searching: false,
                    heading: true,
                    avatar: None,
                },
            );
            assert!(canvas.chunks_exact(4).all(|pixel| pixel[3] == 255));
        }
    }

    #[test]
    fn expanded_rail_hits_and_paints_cleanly() {
        let style = crate::recipe::load("win10").unwrap();
        let apps = many(4);
        let list: Vec<_> = apps.iter().collect();
        let mut state = State::default();
        assert!(hit_hamburger(SIZE, (20.0, 20.0)));
        assert!(!hit_hamburger(SIZE, (80.0, 20.0)));

        state.rail_open = true;
        let top = rail_top(SIZE);
        // Inside expanded label area hits rail instead of app list behind it.
        assert_eq!(
            state.hit(&list, false, SIZE, (150.0, f64::from(top + 10))),
            Some(Focus::Rail(0))
        );
        // Above rail rows inside expanded rail does not leak through to apps.
        assert_eq!(state.hit(&list, false, SIZE, (150.0, 120.0)), None);

        for dark in [true, false] {
            let prefs = Win10Prefs {
                dark_mode: dark,
                ..Win10Prefs::default()
            };
            for progress in [0.5, 1.0] {
                let mut canvas = vec![0xffu8; (WIDTH * HEIGHT * 4) as usize];
                paint_expanded_rail(
                    &mut canvas,
                    SIZE,
                    &style,
                    &prefs,
                    &state,
                    None,
                    "Simon",
                    progress,
                );
                assert!(canvas.chunks_exact(4).all(|pixel| pixel[3] == 255));
            }
        }
    }
}
