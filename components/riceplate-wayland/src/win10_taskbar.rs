//! Windows 10 flat taskbar layout, preferences, and hit-testing.

use crate::installed_apps::{self, App};
use crate::recipe::{DesktopIcon, Feature, PanelStyle, Widget};
use crate::task_groups::TaskGroup;
use serde::{Deserialize, Serialize};
use std::path::Path;
use std::{fs, io};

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

/// Shared with `ricebowl/de/ten_settings.py`, which writes only its own keys:
/// missing fields take their default and unknown keys survive a save.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(default)]
pub struct Win10Prefs {
    pub dark_mode: bool,
    pub accent: String,
    pub search_bar_mode: bool,
    pub taskbar_labels: bool,
    /// "Show desktop icons" in the menu of the desktop.
    pub show_desktop_icons: bool,
    /// Actions of the shortcuts on the desktop (This PC, Recycle Bin, ...).
    pub desktop_icons: Vec<String>,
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
            show_desktop_icons: true,
            desktop_icons: ["trash", "computer", "files", "network"]
                .map(str::to_owned)
                .to_vec(),
            // Only what the user pins; open programs show by themselves.
            pinned_apps: Vec::new(),
            tiles: default_win10_tiles(),
            other: serde_json::Map::new(),
        }
    }
}

/// What the desktop shows; `shown` false hides files and shortcuts.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DesktopIcons {
    pub shown: bool,
    pub shortcuts: Vec<String>,
}

impl Default for DesktopIcons {
    fn default() -> Self {
        Self {
            shown: true,
            shortcuts: Vec::new(),
        }
    }
}

impl DesktopIcons {
    pub fn shows(&self, action: &str) -> bool {
        self.shown && self.shortcuts.iter().any(|shortcut| shortcut == action)
    }
}

/// The folder of the user is named after the account, as on Windows, so it
/// cannot come from the recipe.
pub fn add_user_folder(icons: &mut Vec<DesktopIcon>) {
    if icons.iter().any(|icon| icon.action == "files") {
        return;
    }
    let label = std::env::var("USER")
        .ok()
        .filter(|name| !name.is_empty() && !name.chars().any(char::is_control))
        .unwrap_or_else(|| crate::ui_language::t("Home Folder").to_owned());
    icons.push(DesktopIcon {
        label,
        action: "files".to_owned(),
        x: 24,
        y: 488,
    });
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
            app_id: "ricepaper".to_string(),
            label: "Editor".to_string(),
            wide: false,
            accent_override: None,
        },
    ]
}

/// Whether the configured id resolves to the application `action`.
fn stands_for(id: &str, apps: &[App], action: &str) -> bool {
    let wanted = id.trim().trim_end_matches(".desktop");
    installed_apps::app_for_app_id(apps, wanted).is_some_and(|app| app.action == action)
}

/// `#rrggbb` as an opaque pixel.
pub fn parse_accent(value: &str) -> Option<u32> {
    let hex = value.trim().trim_start_matches('#');
    (hex.len() == 6 && hex.bytes().all(|byte| byte.is_ascii_hexdigit()))
        .then(|| u32::from_str_radix(hex, 16).ok())
        .flatten()
        .map(|rgb| 0xff00_0000 | rgb)
}

/// Logical edge of an application icon on the taskbar.
pub const APP_ICON: u32 = 24;

/// The Start mark: RiceBowl's own bowl of rice, centred at `middle`.
pub fn paint_start(canvas: &mut [u8], (w, h): (u32, u32), middle: u32, ink: u32) {
    use crate::meridian_glyphs::{paint, Shape};
    let (cx, cy) = (middle as f32, (h / 2) as f32);
    // Half an ellipse of rice, a gap, and the round bowl.
    let rice = (0..=24)
        .map(|step| {
            let angle = std::f32::consts::PI * (1.0 + step as f32 / 24.0);
            (cx + 6.6 * angle.cos(), cy - 3.6 + 4.6 * angle.sin())
        })
        .collect();
    let bowl = Shape::HalfDisc {
        c: (cx, cy - 2.2),
        r: 8.8,
    };
    paint(canvas, w, h, &[Shape::Poly(rice), bowl], ink, 1.0);
}

/// The Start button is as wide as a task button.
pub const START_WIDTH: u32 = 48;

/// Text and glyphs on the light taskbar.
pub const LIGHT_INK: u32 = 0xff1a_1a1a;

/// Black or white, whichever reads better on `accent`.
pub fn ink_on(accent: u32) -> u32 {
    let channel = |shift: u32| (accent >> shift) & 0xff;
    if channel(16) * 299 + channel(8) * 587 + channel(0) * 114 > 150_000 {
        0xff00_0000
    } else {
        0xffff_ffff
    }
}

impl Win10Prefs {
    /// The settings that colour window frames: dark mode, accent, accent title bars.
    pub fn frame_colours(&self) -> (bool, String, bool) {
        let accent_title = self.other.get("titlebar_accent");
        (
            self.dark_mode,
            self.accent.clone(),
            accent_title.and_then(serde_json::Value::as_bool) == Some(true),
        )
    }

    pub fn accent_argb(&self) -> u32 {
        parse_accent(&self.accent).unwrap_or(0xff00_78d7)
    }

    pub fn desktop(&self) -> DesktopIcons {
        DesktopIcons {
            shown: self.show_desktop_icons,
            shortcuts: self.desktop_icons.clone(),
        }
    }

    fn default_path() -> Option<std::path::PathBuf> {
        std::env::var_os("XDG_CONFIG_HOME")
            .map(std::path::PathBuf::from)
            .or_else(|| {
                std::env::var_os("HOME").map(|h| std::path::PathBuf::from(h).join(".config"))
            })
            .map(|dir| dir.join("ricebowl").join("win10_prefs.json"))
    }

    pub fn load_default() -> Self {
        Self::default_path().map_or_else(Self::default, |path| Self::load_from(&path))
    }

    /// Change the saved settings. A file that exists but cannot be read is
    /// reported and left alone instead of being replaced by defaults.
    pub fn edit(change: impl FnOnce(&mut Self)) -> io::Result<()> {
        let path = Self::default_path().ok_or(io::ErrorKind::NotFound)?;
        Self::edit_at(&path, change)
    }

    fn edit_at(path: &Path, change: impl FnOnce(&mut Self)) -> io::Result<()> {
        let mut prefs = match fs::read_to_string(path) {
            Ok(raw) => serde_json::from_str(&raw)?,
            Err(error) if error.kind() == io::ErrorKind::NotFound => Self::default(),
            Err(error) => return Err(error),
        };
        change(&mut prefs);
        prefs.save_to(path)
    }

    pub fn pin(&mut self, app_id: &str) {
        if !self.pinned_apps.iter().any(|pin| pin == app_id) {
            self.pinned_apps.push(app_id.to_owned());
        }
    }

    /// Drop every entry that stands for `action`; other entries stay.
    pub fn unpin(&mut self, apps: &[App], action: &str) {
        self.pinned_apps
            .retain(|pin| !stands_for(pin, apps, action));
    }

    /// Put an installed application into the Start menu as a medium tile.
    pub fn pin_tile(&mut self, apps: &[App], action: &str) {
        let Some(app) = apps.iter().find(|app| app.action == action) else {
            return;
        };
        if self.tiles_of(apps, action).next().is_none() {
            let file = action.strip_prefix("desktop:").unwrap_or(action);
            self.tiles.push(Win10Tile {
                app_id: file.strip_suffix(".desktop").unwrap_or(file).to_owned(),
                label: app.name.clone(),
                wide: false,
                accent_override: None,
            });
        }
    }

    pub fn unpin_tile(&mut self, apps: &[App], action: &str) {
        self.tiles
            .retain(|tile| !stands_for(&tile.app_id, apps, action));
    }

    pub fn resize_tile(&mut self, apps: &[App], action: &str, wide: bool) {
        self.tiles_of(apps, action)
            .for_each(|tile| tile.wide = wide);
    }

    fn tiles_of<'a>(
        &'a mut self,
        apps: &'a [App],
        action: &'a str,
    ) -> impl Iterator<Item = &'a mut Win10Tile> {
        self.tiles
            .iter_mut()
            .filter(move |tile| stands_for(&tile.app_id, apps, action))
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
        // Atomic: the live watcher and Settings never read half a file.
        let tmp = path.with_extension("rust.tmp");
        fs::write(&tmp, json)?;
        fs::rename(&tmp, path)
    }
}

pub const SEARCH_ICON_WIDTH: u32 = 48;
pub const SEARCH_BOX_WIDTH: u32 = 220;
pub const TASK_VIEW_WIDTH: u32 = 48;
pub const TASK_ICON_WIDTH: u32 = 48;
pub const TASK_LABEL_WIDTH: u32 = 160;

/// One pinned application that is really installed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pin {
    /// `desktop:<file>` launch action.
    pub action: String,
    pub name: String,
    /// Desktop-file stem: the icon key and the id of a button without windows.
    pub app_id: String,
    /// Lowercase window `app_id`s that belong to this application.
    window_ids: Vec<String>,
}

impl Pin {
    pub fn owns(&self, app_id: &str) -> bool {
        self.window_ids.contains(&app_id.trim().to_lowercase())
    }
}

/// Line height to centre text with: the scalable UI face has taller lines than
/// the 8 px bitmap font.
pub fn text_line(style: &PanelStyle) -> u32 {
    if style.native_art.as_ref().is_some_and(|a| a.font.is_some()) {
        14
    } else {
        8 * style.font_scale
    }
}

/// Flat Win10 look for the taskbar button menu; geometry of `ten_menu`.
pub fn paint_menu(
    canvas: &mut [u8],
    style: &PanelStyle,
    rows: &[crate::task_menu::Row],
    selected: usize,
    hovered: Option<usize>,
) {
    use crate::{
        meridian_glyphs::{self as glyphs, Shape},
        raster::fill_rect,
        ten_menu::{self, METRICS},
        xp_menu,
    };
    let (w, h) = (METRICS.width(), METRICS.height(rows));
    let (body_w, body_h) = (METRICS.body_width, METRICS.body_height(rows));
    let (body, border, highlight, text, disabled) = if Win10Prefs::load_default().dark_mode {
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
    canvas.fill(0);
    ten_menu::shadow(canvas, (w, h), (0, 0, body_w, body_h));
    fill_rect(canvas, w, h, 0, 0, body_w, body_h, border);
    fill_rect(canvas, w, h, 1, 1, body_w - 2, body_h - 2, body);
    for (index, row) in rows.iter().enumerate() {
        let y = METRICS.row_y(rows, index);
        if row.separator {
            let top = y - METRICS.separator / 2 - 1;
            fill_rect(canvas, w, h, 10, top, body_w - 20, 1, border);
        }
        if row.enabled && (selected == index || hovered == Some(index)) {
            fill_rect(canvas, w, h, 1, y, body_w - 2, METRICS.row, highlight);
        }
        let ink = if row.enabled { text } else { disabled };
        if let Some(glyph) = row.item.glyph() {
            let top = y + (METRICS.row - 9) / 2;
            xp_menu::glyph(canvas, w, h, 12, top, glyph, ink);
        }
        if row.checked {
            let middle = y as f32 + METRICS.row as f32 / 2.0;
            let points = [(12.0, middle), (15.6, middle + 3.6), (22.4, middle - 3.6)];
            let lines = [(points[0], points[1]), (points[1], points[2])].map(|(a, b)| Shape::Seg {
                a,
                b,
                w: 1.3,
            });
            glyphs::paint(canvas, w, h, &lines, ink, 1.0);
        }
        let label = xp_menu::split_mnemonic(row.item.marked_label()).0;
        let top = y + METRICS.row.saturating_sub(text_line(style)) / 2;
        crate::text_render::draw_rice_text(canvas, w, h, 34, top, &label, ink, style);
    }
}

/// Desktop ids of system monitors, best match first.
const TASK_MANAGERS: [&str; 7] = [
    // Taskotto first: it draws Task Manager for the active rice.
    "io.github.copypasteuser.taskotto",
    "gnome-system-monitor",
    "org.gnome.SystemMonitor",
    "xfce4-taskmanager",
    "mate-system-monitor",
    "lxtask",
    "org.kde.plasma-systemmonitor",
];

/// The installed system monitor, if there is one.
pub fn task_manager(apps: &[App]) -> Option<&App> {
    TASK_MANAGERS
        .iter()
        .find_map(|id| installed_apps::app_for_app_id(apps, id))
}

/// Resolve the configured ids; unknown and repeated applications are skipped.
pub fn resolve_pins(prefs: &Win10Prefs, apps: &[App]) -> Vec<Pin> {
    let mut pins: Vec<Pin> = Vec::new();
    for wanted in &prefs.pinned_apps {
        let wanted = wanted.trim().trim_end_matches(".desktop");
        let Some(app) = installed_apps::app_for_app_id(apps, wanted) else {
            continue;
        };
        if pins.iter().any(|pin| pin.action == app.action) {
            continue;
        }
        let file = app.action.strip_prefix("desktop:").unwrap_or(&app.action);
        let stem = if file == installed_apps::SYSTEM_SETTINGS_ENTRY {
            // The session's own entry: its icon is known by the window id.
            "ricebowl-settings"
        } else {
            file.strip_suffix(".desktop").unwrap_or(file)
        };
        let mut window_ids = vec![stem.to_lowercase(), wanted.to_lowercase()];
        window_ids
            .extend(installed_apps::startup_wm_class(&app.path).map(|class| class.to_lowercase()));
        pins.push(Pin {
            action: app.action.clone(),
            name: app.name.clone(),
            app_id: stem.to_owned(),
            window_ids,
        });
    }
    pins
}

/// Pins come first in their configured order. A running pinned application
/// uses the place of its pin; a pin without windows has no `members`.
pub fn merge_pins(mut groups: Vec<TaskGroup>, pins: &[Pin]) -> Vec<TaskGroup> {
    let mut merged: Vec<TaskGroup> = pins
        .iter()
        .map(|pin| {
            let running = groups.iter().position(|group| pin.owns(&group.app_id));
            running.map_or_else(
                || TaskGroup {
                    members: Vec::new(),
                    representative: usize::MAX,
                    label: pin.name.chars().take(18).collect(),
                    app_id: pin.app_id.clone(),
                    active: false,
                    minimized: false,
                },
                |index| groups.remove(index),
            )
        })
        .collect();
    merged.append(&mut groups);
    merged
}

/// Place search and Task View right after the Start button, replacing earlier
/// ones, and size the window buttons. `recipe::layout` narrows the box on small screens. Returns whether anything changed.
pub fn sync_controls(recipe: &mut PanelStyle, prefs: &Win10Prefs) -> bool {
    fn place(sections: &mut [Vec<Widget>; 3], width: u32) -> bool {
        let before = sections.clone();
        for section in sections.iter_mut() {
            section.retain(|widget| !matches!(widget, Widget::Search(_) | Widget::TaskView));
            if let Some(at) = section.iter().position(|w| *w == Widget::Launcher) {
                section.insert(at + 1, Widget::Search(width));
                section.insert(at + 2, Widget::TaskView);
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
    let task_width = if prefs.taskbar_labels {
        TASK_LABEL_WIDTH
    } else {
        TASK_ICON_WIDTH
    };
    let mut changed = std::mem::replace(&mut recipe.widths[1], task_width) != task_width;
    changed |= std::mem::replace(&mut recipe.widths[0], START_WIDTH) != START_WIDTH;
    if recipe.has(Feature::Win10ActionCenter) {
        crate::win10_tray::insert_action_center(recipe);
    }
    changed |= place(&mut recipe.sections, width);
    if let Some((_, compact)) = recipe.compact.as_mut() {
        changed |= place(compact, SEARCH_ICON_WIDTH);
    }
    changed
}

/// Two stacked windows with a scroll rail, the Task View mark.
pub fn paint_task_view(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, slot): (u32, u32),
    hovered: bool,
) {
    let dark = Win10Prefs::load_default().dark_mode;
    let (ink, hover) = if dark {
        (0xffff_ffff, 0xff24_2424)
    } else {
        (0xff11_1111, 0xffe2_e2e2)
    };
    let mut fill = |x, y, w, h, color| {
        crate::raster::fill_rect(canvas, width, height, x, y, w, h, color);
    };
    if hovered {
        fill(x, 1, slot, height - 1, hover);
    }
    let left = x + slot.saturating_sub(16) / 2;
    let top = height.saturating_sub(14) / 2;
    for (y, tall) in [(top, 8), (top + 10, 4)] {
        fill(left, y, 11, 1, ink);
        fill(left, y + tall - 1, 11, 1, ink);
        fill(left, y, 1, tall, ink);
        fill(left + 10, y, 1, tall, ink);
    }
    fill(left + 14, top, 1, 14, ink);
    fill(left + 13, top + 2, 3, 4, ink);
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
    let bg_r = (style.background >> 16) & 0xff;
    let bg_g = (style.background >> 8) & 0xff;
    let bg_b = style.background & 0xff;
    let dark = (bg_r * 299 + bg_g * 587 + bg_b * 114) / 1000 < 128;
    let wide = slot > SEARCH_ICON_WIDTH;
    let background = match (dark, wide, hovered) {
        (true, true, false) => Some(0xff2d_2d2d),
        (true, true, true) => Some(0xff3a_3a3a),
        (true, false, true) => Some(0xff24_2424),
        (false, true, false) => Some(0xffff_ffff),
        (false, true, true) => Some(0xfff0_f0f0),
        (false, false, true) => Some(0xffe2_e2e2),
        (_, false, false) => None,
    };
    if let Some(color) = background {
        crate::raster::fill_rect(canvas, width, height, x, 1, slot, height - 1, color);
    }
    if wide {
        let border = match (dark, hovered) {
            (true, false) => 0xff3f_3f3f,
            (true, true) => 0xff62_6262,
            (false, false) => 0xffc8_c8c8,
            (false, true) => 0xff8c_8c8c,
        };
        crate::raster::fill_rect(canvas, width, height, x, 1, slot, 1, border);
        crate::raster::fill_rect(canvas, width, height, x, height - 1, slot, 1, border);
        crate::raster::fill_rect(canvas, width, height, x, 1, 1, height - 1, border);
        crate::raster::fill_rect(canvas, width, height, x + slot - 1, 1, 1, height - 1, border);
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
        let label = crate::ui_language::t("Search");
        let text_h = crate::text_render::rice_text_height(style);
        crate::text_render::draw_rice_text(
            canvas,
            width,
            height,
            x + 38,
            height.saturating_sub(text_h) / 2,
            label,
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
            assert_eq!(placed[2].widget, Widget::TaskView);
            let view = f64::from(placed[2].x + placed[2].width / 2);
            assert_eq!(hit(view, width, 2, 0, style), Some(Hit::TaskView));
            let middle = f64::from(item.x + item.width / 2);
            assert_eq!(hit(middle, width, 2, 0, style), Some(Hit::Search));
            item.width
        };

        assert!(sync_controls(&mut style, &prefs));
        assert!(!sync_controls(&mut style, &prefs));
        assert_eq!(search(&style, 1920), SEARCH_ICON_WIDTH);

        prefs.search_bar_mode = true;
        assert!(sync_controls(&mut style, &prefs));
        assert_eq!(search(&style, 1920), SEARCH_BOX_WIDTH);
        assert_eq!(search(&style, 1366), SEARCH_BOX_WIDTH);
        assert_eq!(search(&style, 800), SEARCH_ICON_WIDTH);
        assert_eq!(hit(1850.0, 1920, 2, 0, &style), Some(Hit::Clock));
        assert_eq!(
            hit(1900.0, 1920, 2, 0, &style),
            Some(Hit::Status(Widget::Notifications))
        );

        prefs.search_bar_mode = false;
        assert!(sync_controls(&mut style, &prefs));
        assert_eq!(search(&style, 1920), SEARCH_ICON_WIDTH);
    }

    fn app(id: &str, name: &str) -> App {
        App {
            action: format!("desktop:{id}.desktop"),
            name: name.into(),
            search_text: String::new(),
            path: format!("/nonexistent/{id}.desktop").into(),
            category: installed_apps::Category::Other,
        }
    }

    fn group(index: usize, app_id: &str) -> TaskGroup {
        TaskGroup {
            members: vec![index],
            representative: index,
            label: app_id.into(),
            app_id: app_id.into(),
            active: false,
            minimized: false,
        }
    }

    #[test]
    fn pins_resolve_only_installed_apps_once() {
        let prefs = Win10Prefs {
            pinned_apps: ["foot", "missing", "waterfox", "waterfox.desktop", "../x"]
                .map(String::from)
                .to_vec(),
            ..Win10Prefs::default()
        };
        let apps = [
            app("waterfox", "Waterfox"),
            app("org.codeberg.dnkl.foot", "Foot"),
        ];
        let pins = resolve_pins(&prefs, &apps);
        let actions: Vec<_> = pins.iter().map(|pin| pin.action.as_str()).collect();
        assert_eq!(
            actions,
            [
                "desktop:org.codeberg.dnkl.foot.desktop",
                "desktop:waterfox.desktop"
            ]
        );
    }

    #[test]
    fn running_app_takes_the_place_of_its_pin() {
        let prefs = Win10Prefs {
            pinned_apps: vec!["foot".into(), "waterfox".into()],
            ..Win10Prefs::default()
        };
        let apps = [
            app("waterfox", "Waterfox"),
            app("org.codeberg.dnkl.foot", "Foot"),
        ];
        let pins = resolve_pins(&prefs, &apps);

        let merged = merge_pins(vec![group(0, "mousepad"), group(1, "Waterfox")], &pins);
        let ids: Vec<_> = merged.iter().map(|g| g.app_id.as_str()).collect();
        assert_eq!(ids, ["org.codeberg.dnkl.foot", "Waterfox", "mousepad"]);
        assert!(merged[0].members.is_empty());
        assert_eq!(merged[0].label, "Foot");
        assert_eq!(merged[1].members, [1]);

        // Without pins (every other recipe) the groups stay untouched.
        assert_eq!(merge_pins(vec![group(0, "foot")], &[]), [group(0, "foot")]);
    }

    #[test]
    fn tiles_can_be_pinned_resized_and_removed() {
        let apps = [
            app("waterfox", "Waterfox"),
            app("org.codeberg.dnkl.foot", "Foot"),
            app("gimp", "GIMP"),
        ];
        let foot = "desktop:org.codeberg.dnkl.foot.desktop";
        let mut prefs = Win10Prefs::default();
        let before = prefs.tiles.len();

        prefs.pin_tile(&apps, "desktop:gimp.desktop");
        prefs.pin_tile(&apps, "desktop:gimp.desktop");
        prefs.pin_tile(&apps, foot);
        prefs.pin_tile(&apps, "desktop:missing.desktop");
        assert_eq!(prefs.tiles.len(), before + 1);
        assert_eq!(prefs.tiles[before].label, "GIMP");

        prefs.resize_tile(&apps, foot, true);
        let wide: Vec<_> = prefs
            .tiles
            .iter()
            .filter(|tile| tile.wide)
            .map(|tile| tile.app_id.as_str())
            .collect();
        assert_eq!(wide, ["waterfox", "foot"]);

        // Removing one keeps the entries of applications not installed here.
        prefs.unpin_tile(&apps, foot);
        assert_eq!(prefs.tiles.len(), before);
        assert!(prefs.tiles.iter().all(|tile| tile.app_id != "foot"));
        assert!(prefs.tiles.iter().any(|tile| tile.app_id == "ricepaper"));
    }

    #[test]
    fn accent_accepts_only_six_hex_digits() {
        assert_eq!(parse_accent(" #e81123"), Some(0xffe8_1123));
        for bad in ["", "#fff", "+12345", "#12345g"] {
            assert_eq!(parse_accent(bad), None, "{bad}");
        }
    }

    #[test]
    fn pin_and_unpin_persist_and_never_overwrite_a_broken_file() {
        let dir = std::env::temp_dir().join(format!("win10-pins-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("win10_prefs.json");
        fs::write(
            &path,
            r##"{"accent": "#e81123", "pinned_apps": ["foot", "gone"]}"##,
        )
        .unwrap();
        let apps = [
            app("waterfox", "Waterfox"),
            app("org.codeberg.dnkl.foot", "Foot"),
        ];

        Win10Prefs::edit_at(&path, |prefs| {
            prefs.pin("waterfox");
            prefs.pin("waterfox");
        })
        .unwrap();
        assert_eq!(
            Win10Prefs::load_from(&path).pinned_apps,
            ["foot", "gone", "waterfox"]
        );

        Win10Prefs::edit_at(&path, |prefs| {
            prefs.unpin(&apps, "desktop:org.codeberg.dnkl.foot.desktop")
        })
        .unwrap();
        let saved = Win10Prefs::load_from(&path);
        assert_eq!(saved.pinned_apps, ["gone", "waterfox"]);
        assert_eq!(saved.accent, "#e81123");

        fs::write(&path, "{broken").unwrap();
        assert!(Win10Prefs::edit_at(&path, |prefs| prefs.pin("foot")).is_err());
        assert_eq!(fs::read_to_string(&path).unwrap(), "{broken");
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn window_buttons_are_icons_unless_labels_are_on_and_status_icons_stay() {
        use crate::recipe::{layout, load};
        let mut style = load("win10").unwrap();
        let mut prefs = Win10Prefs::default();
        for (labels, cell) in [(false, TASK_ICON_WIDTH), (true, TASK_LABEL_WIDTH)] {
            prefs.taskbar_labels = labels;
            sync_controls(&mut style, &prefs);
            let placed = layout(&style, 1366, 4);
            let tasks = placed.iter().find(|p| p.widget == Widget::Tasks).unwrap();
            assert_eq!(tasks.width, 4 * cell);
            let busy = layout(&style, 1366, 30);
            assert!(busy.iter().any(|p| p.widget == Widget::Network));
        }
    }

    #[test]
    fn other_recipes_get_no_search_control() {
        let mut luna = crate::recipe::load("xp-luna-columns").unwrap();
        let before = luna.sections.clone();
        assert!(!sync_controls(&mut luna, &Win10Prefs::default()));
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
        // Exactly the keys ricebowl/de/ten_settings.py writes.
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
