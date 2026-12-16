//! Windows 10 3-column Start Menu layout, search filtering, and tile hit-testing.

use crate::win10_taskbar::Win10Tile;

pub const RAIL_WIDTH: u32 = 48;
pub const APPS_COLUMN_WIDTH: u32 = 260;
pub const TILE_CELL_SIZE: u32 = 96;
pub const TILE_GAP: u32 = 6;
pub const TILE_COLUMNS: u32 = 3;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RailAction {
    UserAccount,
    Documents,
    Pictures,
    Settings,
    PowerMenu,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StartAppEntry {
    pub app_id: String,
    pub label: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TileRect {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub index: usize,
}

pub fn filter_start_apps<'a>(apps: &'a [StartAppEntry], query: &str) -> Vec<&'a StartAppEntry> {
    let q = query.trim().to_lowercase();
    if q.is_empty() {
        return apps.iter().collect();
    }
    apps.iter()
        .filter(|app| {
            app.label.to_lowercase().contains(&q) || app.app_id.to_lowercase().contains(&q)
        })
        .collect()
}

pub fn layout_tile_grid(tiles: &[Win10Tile], origin_x: u32, origin_y: u32) -> Vec<TileRect> {
    let mut rects = Vec::with_capacity(tiles.len());
    let mut col = 0u32;
    let mut row = 0u32;

    for (index, tile) in tiles.iter().enumerate() {
        let span = if tile.wide { 2 } else { 1 };
        if col + span > TILE_COLUMNS {
            col = 0;
            row += 1;
        }
        let x = origin_x + col * (TILE_CELL_SIZE + TILE_GAP);
        let y = origin_y + row * (TILE_CELL_SIZE + TILE_GAP);
        let width = span * TILE_CELL_SIZE + (span - 1) * TILE_GAP;
        rects.push(TileRect {
            x,
            y,
            width,
            height: TILE_CELL_SIZE,
            index,
        });
        col += span;
        if col >= TILE_COLUMNS {
            col = 0;
            row += 1;
        }
    }

    rects
}

pub fn hit_test_tile(rects: &[TileRect], px: u32, py: u32) -> Option<usize> {
    rects
        .iter()
        .find(|r| px >= r.x && px < r.x + r.width && py >= r.y && py < r.y + r.height)
        .map(|r| r.index)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::win10_taskbar::default_win10_tiles;

    #[test]
    fn search_filters_apps_case_insensitively() {
        let apps = vec![
            StartAppEntry {
                app_id: "waterfox".into(),
                label: "Waterfox".into(),
            },
            StartAppEntry {
                app_id: "foot".into(),
                label: "Terminal".into(),
            },
        ];
        let matched = filter_start_apps(&apps, "FOX");
        assert_eq!(matched.len(), 1);
        assert_eq!(matched[0].app_id, "waterfox");
    }

    #[test]
    fn tile_grid_places_wide_and_medium_tiles_without_overlap() {
        let tiles = default_win10_tiles();
        let rects = layout_tile_grid(&tiles, 320, 16);
        assert_eq!(rects.len(), tiles.len());
        assert_eq!(rects[0].width, 2 * TILE_CELL_SIZE + TILE_GAP);
        assert_eq!(rects[1].width, TILE_CELL_SIZE);
        assert_eq!(hit_test_tile(&rects, 330, 20), Some(0));
        assert_eq!(
            hit_test_tile(&rects, 320 + 2 * (TILE_CELL_SIZE + TILE_GAP) + 4, 20),
            Some(1)
        );
    }
}
