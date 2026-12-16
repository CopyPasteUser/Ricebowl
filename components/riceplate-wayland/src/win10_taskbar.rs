//! Windows 10 flat taskbar layout, preferences, and hit-testing.

use crate::recipe::{Feature, PanelStyle, Widget};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;

pub const DEFAULT_ACCENT: &str = "#0078d7";
pub const TASKBAR_HEIGHT_BASE: u32 = 40;
pub const SHOW_DESKTOP_SLIVER_WIDTH: u32 = 6;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct Win10Tile {
    pub app_id: String,
    pub label: String,
    pub wide: bool,
    pub accent_override: Option<String>,
}

/// Shared with `macrice/de/ten_settings.py`, which writes only its own keys:
/// missing fields take their default and unknown keys survive a save.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct Win10Prefs {
    pub dark_mode: bool,
    pub accent: String,
    pub search_bar_mode: bool,
    pub taskbar_labels: bool,
    pub pinned_apps: Vec<String>,
    pub tiles: Vec<Win10Tile>,
    #[serde(flatten)]
    pub other: serde_json::Map<String, serde_json::Value>,
}

impl Default for Win10Prefs {
    fn default() -> Self {
        Self {
            dark_mode: true,
            accent: DEFAULT_ACCENT.to_string(),
            search_bar_mode: false,
            taskbar_labels: false,
            pinned_apps: vec![
                "ricefield".to_string(),
                "waterfox".to_string(),
                "foot".to_string(),
                "ricebowl-settings".to_string(),
            ],
            tiles: default_win10_tiles(),
            other: serde_json::Map::new(),
        }
    }
}

pub fn default_win10_tiles() -> Vec<Win10Tile> {
    vec![
        Win10Tile {
            app_id: "waterfox".to_string(),
            label: "Browser".to_string(),
            wide: true,
            accent_override: None,
        },
        Win10Tile {
            app_id: "ricefield".to_string(),
            label: "Files".to_string(),
            wide: false,
            accent_override: None,
        },
        Win10Tile {
            app_id: "foot".to_string(),
            label: "Terminal".to_string(),
            wide: false,
            accent_override: None,
        },
        Win10Tile {
            app_id: "ricebowl-settings".to_string(),
            label: "Settings".to_string(),
            wide: false,
            accent_override: None,
        },
        Win10Tile {
            app_id: "mousepad".to_string(),
            label: "Editor".to_string(),
            wide: false,
            accent_override: None,
        },
    ]
}

impl Win10Prefs {
    pub fn accent_argb(&self) -> u32 {
        let hex = self.accent.trim().trim_start_matches('#');
        if hex.len() == 6 {
            if let Ok(rgb) = u32::from_str_radix(hex, 16) {
                return 0xff00_0000 | rgb;
            }
        }
        0xff00_78d7
    }

    pub fn load_default() -> Self {
        let cfg = std::env::var_os("XDG_CONFIG_HOME")
            .map(std::path::PathBuf::from)
            .or_else(|| {
                std::env::var_os("HOME").map(|h| std::path::PathBuf::from(h).join(".config"))
            });
        let Some(dir) = cfg else {
            return Self::default();
        };
        Self::load_from(&dir.join("ricebowl").join("win10_prefs.json"))
    }

    pub fn load_from(path: &Path) -> Self {
        let Ok(raw) = fs::read_to_string(path) else {
            return Self::default();
        };
        serde_json::from_str(&raw).unwrap_or_default()
    }

    pub fn save_to(&self, path: &Path) -> std::io::Result<()> {
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)?;
        }
        let json = serde_json::to_string_pretty(self)
            .map_err(|err| std::io::Error::new(std::io::ErrorKind::InvalidData, err))?;
        fs::write(path, json)
    }
}

pub const SEARCH_ICON_WIDTH: u32 = 48;
pub const SEARCH_BOX_WIDTH: u32 = 220;

/// Place the search control right after the Start button, replacing an earlier
/// one. `recipe::layout` narrows the box on small screens. Returns whether anything changed.
pub fn sync_search(recipe: &mut PanelStyle, prefs: &Win10Prefs) -> bool {
    fn place(sections: &mut [Vec<Widget>; 3], width: u32) -> bool {
        let before = sections.clone();
        for section in sections.iter_mut() {
            section.retain(|widget| !matches!(widget, Widget::Search(_)));
            if let Some(at) = section.iter().position(|w| *w == Widget::Launcher) {
                section.insert(at + 1, Widget::Search(width));
            }
        }
        *sections != before
    }
    if !recipe.has(Feature::Win10Taskbar) {
        return false;
    }
    let width = if prefs.search_bar_mode {
        SEARCH_BOX_WIDTH
    } else {
        SEARCH_ICON_WIDTH
    };
    let mut changed = place(&mut recipe.sections, width);
    if let Some((_, compact)) = recipe.compact.as_mut() {
        changed |= place(compact, SEARCH_ICON_WIDTH);
    }
    changed
}

/// The magnifier, inside a labelled field when the wide box is selected.
pub fn paint_search(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, slot): (u32, u32),
    style: &PanelStyle,
    hovered: bool,
) {
    const GLASS: u32 = 15;
    let dark = Win10Prefs::load_default().dark_mode;
    let wide = slot > SEARCH_ICON_WIDTH;
    let background = match (dark, wide, hovered) {
        (true, true, false) => Some(0xff2d_2d2d),
        (true, true, true) => Some(0xff3a_3a3a),
        (true, false, true) => Some(0xff24_2424),
        (false, true, _) => Some(0xffff_ffff),
        (false, false, true) => Some(0xffe2_e2e2),
        (_, false, false) => None,
    };
    if let Some(color) = background {
        crate::raster::fill_rect(canvas, width, height, x, 1, slot, height - 1, color);
    }
    let ink = if dark { 0xffff_ffff } else { 0xff11_1111 };
    let glass_x = if wide {
        x + 12
    } else {
        x + slot.saturating_sub(GLASS) / 2
    };
    let glass_y = height.saturating_sub(GLASS) / 2;
    crate::meridian_spotlight::draw_search_glass(canvas, width, height, glass_x, glass_y, ink);
    if wide {
        crate::text_render::draw_rice_text(
            canvas,
            width,
            height,
            x + 38,
            height.saturating_sub(8 * style.font_scale) / 2,
            crate::ui_language::t("Search"),
            if dark { 0xffb0_b0b0 } else { 0xff55_5555 },
            style,
        );
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Win10TaskbarTarget {
    StartButton,
    Search,
    TaskView,
    AppIndex(usize),
    TrayNetwork,
    TrayVolume,
    TrayBattery,
    TrayClock,
    ActionCenter,
    ShowDesktop,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Win10TaskbarSlot {
    pub x: u32,
    pub width: u32,
    pub target: Win10TaskbarTarget,
}

pub fn layout_win10_taskbar(
    total_width: u32,
    app_count: usize,
    prefs: &Win10Prefs,
) -> Vec<Win10TaskbarSlot> {
    let mut slots = Vec::new();
    let mut x = 0u32;

    let start_w = 48u32;
    slots.push(Win10TaskbarSlot {
        x,
        width: start_w,
        target: Win10TaskbarTarget::StartButton,
    });
    x += start_w;

    let search_w = if prefs.search_bar_mode { 220 } else { 44 };
    slots.push(Win10TaskbarSlot {
        x,
        width: search_w,
        target: Win10TaskbarTarget::Search,
    });
    x += search_w;

    let task_view_w = 44u32;
    slots.push(Win10TaskbarSlot {
        x,
        width: task_view_w,
        target: Win10TaskbarTarget::TaskView,
    });
    x += task_view_w;

    let right_reserved = SHOW_DESKTOP_SLIVER_WIDTH + 44 + 80 + 36 + 36 + 36;
    let app_area = total_width.saturating_sub(x + right_reserved);
    let app_w = if prefs.taskbar_labels { 144 } else { 48 };
    for idx in 0..app_count {
        if (idx as u32 + 1) * app_w > app_area {
            break;
        }
        slots.push(Win10TaskbarSlot {
            x: x + (idx as u32) * app_w,
            width: app_w,
            target: Win10TaskbarTarget::AppIndex(idx),
        });
    }

    let mut rx = total_width;
    rx = rx.saturating_sub(SHOW_DESKTOP_SLIVER_WIDTH);
    slots.push(Win10TaskbarSlot {
        x: rx,
        width: SHOW_DESKTOP_SLIVER_WIDTH,
        target: Win10TaskbarTarget::ShowDesktop,
    });

    rx = rx.saturating_sub(44);
    slots.push(Win10TaskbarSlot {
        x: rx,
        width: 44,
        target: Win10TaskbarTarget::ActionCenter,
    });

    rx = rx.saturating_sub(80);
    slots.push(Win10TaskbarSlot {
        x: rx,
        width: 80,
        target: Win10TaskbarTarget::TrayClock,
    });

    for target in [
        Win10TaskbarTarget::TrayBattery,
        Win10TaskbarTarget::TrayVolume,
        Win10TaskbarTarget::TrayNetwork,
    ] {
        rx = rx.saturating_sub(36);
        slots.push(Win10TaskbarSlot {
            x: rx,
            width: 36,
            target,
        });
    }

    slots
}

pub fn hit_test_win10_taskbar(
    slots: &[Win10TaskbarSlot],
    click_x: u32,
) -> Option<Win10TaskbarTarget> {
    slots
        .iter()
        .find(|s| click_x >= s.x && click_x < s.x + s.width)
        .map(|s| s.target)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn defaults_use_dark_mode_and_compact_search_icon() {
        let prefs = Win10Prefs::default();
        assert!(prefs.dark_mode);
        assert!(!prefs.search_bar_mode);
        assert_eq!(prefs.accent, DEFAULT_ACCENT);
    }

    #[test]
    fn taskbar_layout_places_start_search_and_show_desktop() {
        let prefs = Win10Prefs::default();
        let slots = layout_win10_taskbar(1920, 3, &prefs);
        assert_eq!(
            hit_test_win10_taskbar(&slots, 10),
            Some(Win10TaskbarTarget::StartButton)
        );
        assert_eq!(
            hit_test_win10_taskbar(&slots, 60),
            Some(Win10TaskbarTarget::Search)
        );
        assert_eq!(
            hit_test_win10_taskbar(&slots, 100),
            Some(Win10TaskbarTarget::TaskView)
        );
        assert_eq!(
            hit_test_win10_taskbar(&slots, 140),
            Some(Win10TaskbarTarget::AppIndex(0))
        );
        assert_eq!(
            hit_test_win10_taskbar(&slots, 1916),
            Some(Win10TaskbarTarget::ShowDesktop)
        );
    }

    #[test]
    fn search_bar_mode_expands_search_slot() {
        let mut prefs = Win10Prefs::default();
        prefs.search_bar_mode = true;
        let slots = layout_win10_taskbar(1920, 1, &prefs);
        assert_eq!(slots[1].width, 220);
        assert_eq!(
            hit_test_win10_taskbar(&slots, 200),
            Some(Win10TaskbarTarget::Search)
        );
    }

    #[test]
    fn search_is_a_real_taskbar_control_and_follows_the_setting() {
        use crate::recipe::{hit, layout, load, Hit};
        let mut style = load("win10").unwrap();
        let mut prefs = Win10Prefs::default();
        let search = |style: &PanelStyle, width| {
            let placed = layout(style, width, 2);
            assert_eq!(placed[0].widget, Widget::Launcher);
            let item = placed[1];
            assert!(matches!(item.widget, Widget::Search(_)));
            let middle = f64::from(item.x + item.width / 2);
            assert_eq!(hit(middle, width, 2, 0, style), Some(Hit::Search));
            item.width
        };

        assert!(sync_search(&mut style, &prefs));
        assert!(!sync_search(&mut style, &prefs));
        assert_eq!(search(&style, 1920), SEARCH_ICON_WIDTH);

        prefs.search_bar_mode = true;
        assert!(sync_search(&mut style, &prefs));
        assert_eq!(search(&style, 1920), SEARCH_BOX_WIDTH);
        assert_eq!(search(&style, 1366), SEARCH_BOX_WIDTH);
        assert_eq!(search(&style, 800), SEARCH_ICON_WIDTH);
        assert_eq!(hit(1900.0, 1920, 2, 0, &style), Some(Hit::Clock));

        prefs.search_bar_mode = false;
        assert!(sync_search(&mut style, &prefs));
        assert_eq!(search(&style, 1920), SEARCH_ICON_WIDTH);
    }

    #[test]
    fn other_recipes_get_no_search_control() {
        let mut luna = crate::recipe::load("xp-luna-columns").unwrap();
        let before = luna.sections.clone();
        assert!(!sync_search(&mut luna, &Win10Prefs::default()));
        assert_eq!(luna.sections, before);
    }

    #[test]
    fn accent_argb_parses_hex_and_falls_back() {
        let mut prefs = Win10Prefs::default();
        assert_eq!(prefs.accent_argb(), 0xff00_78d7);
        prefs.accent = "#e81123".to_string();
        assert_eq!(prefs.accent_argb(), 0xffe8_1123);
        prefs.accent = "invalid".to_string();
        assert_eq!(prefs.accent_argb(), 0xff00_78d7);
    }

    #[test]
    fn prefs_written_by_settings_load_without_pins_and_tiles() {
        // Exactly the keys macrice/de/ten_settings.py writes.
        let raw = r##"{"dark_mode": false, "accent": "#e81123", "search_bar_mode": true,
            "taskbar_labels": true, "titlebar_accent": true}"##;
        let prefs: Win10Prefs = serde_json::from_str(raw).expect("settings file must load");
        assert!(!prefs.dark_mode);
        assert_eq!(prefs.accent_argb(), 0xffe8_1123);
        assert!(prefs.search_bar_mode);
        assert!(prefs.taskbar_labels);
        assert_eq!(prefs.pinned_apps, Win10Prefs::default().pinned_apps);
        assert_eq!(prefs.tiles, default_win10_tiles());
    }

    #[test]
    fn toggling_dark_mode_keeps_keys_owned_by_settings() {
        let raw = r##"{"dark_mode": true, "titlebar_accent": true, "future_key": 7}"##;
        let mut prefs: Win10Prefs = serde_json::from_str(raw).expect("settings file must load");
        prefs.dark_mode = false;
        let saved = serde_json::to_value(&prefs).unwrap();
        assert_eq!(saved["dark_mode"], false);
        assert_eq!(saved["titlebar_accent"], true);
        assert_eq!(saved["future_key"], 7);
    }
}
