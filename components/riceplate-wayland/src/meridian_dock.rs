//! Meridian Dock (Phase M3): pinned apps, unpinned running apps, Trash,
//! cosine pointer magnification, drag reorder/remove, keyboard focus,
//! auto-hide and edge placement (`bottom` / `left` / `right`).
//!
//! Persistence uses owner-private JSON files (`O_NOFOLLOW`, `0o600`, atomic
//! rename) under `$XDG_CONFIG_HOME/ricebowl/`:
//! - `meridian-dock.json` (pinned `desktop:<id>` entries)
//! - `meridian-dock-prefs.json` (position, tile size, auto-hide, magnification)
//!
//! Zero idle timers: redraws happen only on pointer motion inside the dock,
//! window/trash/pref changes, or active launch feedback (capped at 10 s).

use std::{
    collections::{HashMap, HashSet},
    env,
    error::Error,
    f64::consts::PI,
    fs::{self, OpenOptions},
    io::{self, Read, Write},
    os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

use serde::{Deserialize, Serialize};

use crate::{
    app_icons, desktop_art, installed_apps, raster,
    recipe::{BarEdge, PanelStyle},
    start_backends, text_render, ui_language,
};

pub const MAX_PINS: usize = 24;
const MAX_JSON_BYTES: u64 = 8192;
pub const MIN_TILE_SIZE: u32 = 32;
pub const MAX_TILE_SIZE: u32 = 96;
pub const DEFAULT_TILE_SIZE: u32 = 48;
pub const MIN_MAG_SCALE: f64 = 1.0;
pub const MAX_MAG_SCALE: f64 = 2.0;
pub const DEFAULT_MAG_SCALE: f64 = 1.6;
pub const LAUNCH_FEEDBACK_TTL: Duration = Duration::from_secs(10);
pub const DRAG_THRESHOLD_PX: f64 = 6.0;
pub const DRAG_REMOVE_DISTANCE_PX: f64 = 24.0;
const MAG_RADIUS_TILES: f64 = 3.0;
const EDGE_MARGIN: u32 = 6;
const PILL_PAD_CROSS: u32 = 8;
const PILL_PAD_ALONG: u32 = 12;
const DOT_BAND: u32 = 8;
const SEPARATOR_THICKNESS: u32 = 10;

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum DockPosition {
    #[default]
    Bottom,
    Left,
    Right,
}

impl DockPosition {
    pub const fn to_edge(self) -> BarEdge {
        match self {
            Self::Bottom => BarEdge::Bottom,
            Self::Left => BarEdge::Left,
            Self::Right => BarEdge::Right,
        }
    }

    pub const fn is_vertical(self) -> bool {
        matches!(self, Self::Left | Self::Right)
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct DockPrefs {
    pub position: DockPosition,
    pub tile_size: u32,
    pub auto_hide: bool,
    pub magnification: bool,
    pub magnification_scale: f64,
    pub show_trash: bool,
    pub show_running_apps: bool,
    pub show_indicators: bool,
}

impl Default for DockPrefs {
    fn default() -> Self {
        Self {
            position: DockPosition::Bottom,
            tile_size: DEFAULT_TILE_SIZE,
            auto_hide: false,
            magnification: false,
            magnification_scale: DEFAULT_MAG_SCALE,
            show_trash: true,
            show_running_apps: true,
            show_indicators: true,
        }
    }
}

impl DockPrefs {
    pub fn effective_scale(&self) -> f64 {
        if self.magnification {
            self.magnification_scale.clamp(MIN_MAG_SCALE, MAX_MAG_SCALE)
        } else {
            1.0
        }
    }

    /// Logical thickness of the dock layer surface (accommodating magnified
    /// tiles, launch bounce, and floating hover tooltip pill without shifting windows).
    pub fn surface_thickness(&self) -> u32 {
        let max_tile = (self.tile_size as f64 * self.effective_scale()).ceil() as u32;
        max_tile + PILL_PAD_CROSS * 2 + EDGE_MARGIN + DOT_BAND + 32
    }

    /// Logical exclusive zone: the resting pill with the same gap on both sides, so a
    /// maximized window ends above the Dock. An auto-hiding Dock reserves nothing; `0`
    /// (not `-1`) keeps the menu bar's own zone honoured.
    pub fn exclusive_zone(&self) -> i32 {
        if self.auto_hide {
            return 0;
        }
        (self.tile_size + PILL_PAD_CROSS * 2 + DOT_BAND + EDGE_MARGIN * 2) as i32
    }
}

/// Input rectangles `(x, y, w, h)` that keep the screen edge hoverable while an auto-hide
/// Dock is revealed: a full-length edge strip plus the gap between the pill and the edge.
pub fn autohide_edge_rects(
    position: DockPosition,
    surface: (i32, i32),
    pill: (i32, i32, i32, i32),
    strip: i32,
) -> Vec<(i32, i32, i32, i32)> {
    let (sw, sh) = surface;
    let (px, py, pw, ph) = pill;
    let mut rects = Vec::with_capacity(2);
    match position {
        DockPosition::Bottom => {
            rects.push((0, sh - strip, sw, strip));
            rects.push((px, py + ph, pw, sh - (py + ph)));
        }
        DockPosition::Left => {
            rects.push((0, 0, strip, sh));
            rects.push((0, py, px, ph));
        }
        DockPosition::Right => {
            rects.push((sw - strip, 0, strip, sh));
            rects.push((px + pw, py, sw - (px + pw), ph));
        }
    }
    rects.retain(|&(_, _, w, h)| w > 0 && h > 0);
    rects
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct SavedPins {
    version: u8,
    pins: Vec<String>,
}

fn default_true() -> bool {
    true
}

#[derive(Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct SavedPrefs {
    version: u8,
    position: DockPosition,
    #[serde(alias = "icon_size")]
    tile_size: u32,
    auto_hide: bool,
    magnification: bool,
    #[serde(alias = "magnification_max")]
    magnification_scale: f64,
    #[serde(default = "default_true")]
    show_trash: bool,
    #[serde(default = "default_true")]
    show_running_apps: bool,
    #[serde(default = "default_true")]
    show_indicators: bool,
}

fn config_dir() -> Option<PathBuf> {
    let root = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    root.is_absolute().then(|| root.join("ricebowl"))
}

pub fn pins_path() -> Option<PathBuf> {
    config_dir().map(|dir| dir.join("meridian-dock.json"))
}

pub fn prefs_path() -> Option<PathBuf> {
    config_dir().map(|dir| dir.join("meridian-dock-prefs.json"))
}

pub fn valid_pin(entry: &str) -> bool {
    entry
        .strip_prefix("desktop:")
        .is_some_and(installed_apps::valid_desktop_id)
}

fn read_private_bytes(path: &Path) -> io::Result<Option<Vec<u8>>> {
    let Some(parent) = path.parent() else {
        return Ok(None);
    };
    let dir_meta = fs::symlink_metadata(parent)?;
    let uid = unsafe { libc::geteuid() };
    if !dir_meta.is_dir() || dir_meta.uid() != uid || dir_meta.permissions().mode() & 0o022 != 0 {
        return Ok(None);
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_JSON_BYTES
    {
        return Ok(None);
    }
    let mut data = Vec::with_capacity(meta.len() as usize);
    file.take(MAX_JSON_BYTES + 1).read_to_end(&mut data)?;
    if data.len() as u64 > MAX_JSON_BYTES {
        return Ok(None);
    }
    Ok(Some(data))
}

fn write_private_bytes(path: &Path, payload: &[u8]) -> Result<(), Box<dyn Error>> {
    let parent = path.parent().ok_or("meridian-dock: missing config dir")?;
    let uid = unsafe { libc::geteuid() };
    if !parent.exists() {
        fs::DirBuilder::new()
            .recursive(true)
            .mode(0o700)
            .create(parent)?;
    }
    let dir_meta = fs::symlink_metadata(parent)?;
    if !dir_meta.is_dir() || dir_meta.uid() != uid || dir_meta.permissions().mode() & 0o022 != 0 {
        return Err("meridian-dock: unsafe config dir".into());
    }
    if let Ok(existing) = fs::symlink_metadata(path) {
        if !existing.is_file()
            || existing.uid() != uid
            || existing.permissions().mode() & 0o077 != 0
        {
            return Err("meridian-dock: non-private file".into());
        }
    }
    let tmp = parent.join(format!(
        ".{}.{}.tmp",
        path.file_name().and_then(|n| n.to_str()).unwrap_or("dock"),
        std::process::id()
    ));
    let _ = fs::remove_file(&tmp);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&tmp)?;
    file.write_all(payload)?;
    file.sync_all()?;
    drop(file);
    fs::rename(&tmp, path)?;
    Ok(())
}

pub fn load_pins_at(path: &Path) -> Option<Vec<String>> {
    let bytes = read_private_bytes(path).ok().flatten()?;
    let saved: SavedPins = serde_json::from_slice(&bytes).ok()?;
    if saved.version != 1 || saved.pins.len() > MAX_PINS {
        return None;
    }
    let mut seen = HashSet::new();
    let mut out = Vec::with_capacity(saved.pins.len());
    for pin in saved.pins {
        if !valid_pin(&pin) || !seen.insert(pin.clone()) {
            return None;
        }
        out.push(pin);
    }
    Some(out)
}

pub fn save_pins_at(path: &Path, pins: &[String]) -> Result<(), Box<dyn Error>> {
    if pins.len() > MAX_PINS || pins.iter().any(|p| !valid_pin(p)) {
        return Err("meridian-dock: invalid pins".into());
    }
    let payload = serde_json::to_vec_pretty(&SavedPins {
        version: 1,
        pins: pins.to_vec(),
    })?;
    write_private_bytes(path, &payload)
}

pub fn load_pins() -> Option<Vec<String>> {
    pins_path().and_then(|p| load_pins_at(&p))
}

pub fn save_pins(pins: &[String]) -> Result<(), Box<dyn Error>> {
    let path = pins_path().ok_or("Missing XDG_CONFIG_HOME/HOME")?;
    save_pins_at(&path, pins)
}

pub fn load_prefs_at(path: &Path) -> Option<DockPrefs> {
    let bytes = read_private_bytes(path).ok().flatten()?;
    let saved: SavedPrefs = serde_json::from_slice(&bytes).ok()?;
    if saved.version != 1
        || !(MIN_TILE_SIZE..=MAX_TILE_SIZE).contains(&saved.tile_size)
        || !saved.magnification_scale.is_finite()
        || !(MIN_MAG_SCALE..=MAX_MAG_SCALE).contains(&saved.magnification_scale)
    {
        return None;
    }
    Some(DockPrefs {
        position: saved.position,
        tile_size: saved.tile_size,
        auto_hide: saved.auto_hide,
        magnification: saved.magnification,
        magnification_scale: saved.magnification_scale,
        show_trash: saved.show_trash,
        show_running_apps: saved.show_running_apps,
        show_indicators: saved.show_indicators,
    })
}

pub fn save_prefs_at(path: &Path, prefs: &DockPrefs) -> Result<(), Box<dyn Error>> {
    let payload = serde_json::to_vec_pretty(&SavedPrefs {
        version: 1,
        position: prefs.position,
        tile_size: prefs.tile_size.clamp(MIN_TILE_SIZE, MAX_TILE_SIZE),
        auto_hide: prefs.auto_hide,
        magnification: prefs.magnification,
        magnification_scale: prefs
            .magnification_scale
            .clamp(MIN_MAG_SCALE, MAX_MAG_SCALE),
        show_trash: prefs.show_trash,
        show_running_apps: prefs.show_running_apps,
        show_indicators: prefs.show_indicators,
    })?;
    write_private_bytes(path, &payload)
}

pub fn load_prefs() -> DockPrefs {
    prefs_path()
        .and_then(|p| load_prefs_at(&p))
        .unwrap_or_default()
}

pub fn save_prefs(prefs: &DockPrefs) -> Result<(), Box<dyn Error>> {
    let path = prefs_path().ok_or("Missing XDG_CONFIG_HOME/HOME")?;
    save_prefs_at(&path, prefs)
}

/// The file manager Finder stands for: the configured `inode/directory` handler, else the
/// first known file manager that is installed.
pub fn file_manager_action(apps: &[installed_apps::App]) -> Option<String> {
    let lists = start_backends::mimeapps_lists();
    let is_installed = |action: &str| apps.iter().any(|a| a.action == action);
    let fm_candidates = [
        "ricefield.desktop",
        "thunar.desktop",
        "org.gnome.Nautilus.desktop",
        "nemo.desktop",
        "pcmanfm.desktop",
        "org.kde.dolphin.desktop",
    ];
    start_backends::default_handler(&lists, "inode/directory", is_installed).or_else(|| {
        fm_candidates.iter().find_map(|id| {
            let candidate = format!("desktop:{id}");
            is_installed(&candidate).then_some(candidate)
        })
    })
}

/// Default pinned apps: file manager, web browser, terminal, settings — each
/// included ONLY if a real desktop entry is installed on this machine.
pub fn default_pins(apps: &[installed_apps::App]) -> Vec<String> {
    let lists = start_backends::mimeapps_lists();
    let mut pins = Vec::new();
    let mut push_unique = |action: String| {
        if valid_pin(&action) && !pins.contains(&action) && pins.len() < MAX_PINS {
            pins.push(action);
        }
    };

    let is_installed = |action: &str| apps.iter().any(|a| a.action == action);

    // 1. File manager
    if let Some(action) = file_manager_action(apps) {
        push_unique(action);
    }
    // 2. Web browser
    let browser_candidates = [
        "firefox.desktop",
        "firefox-esr.desktop",
        "chromium.desktop",
        "chromium-browser.desktop",
        "google-chrome.desktop",
        "brave-browser.desktop",
        "org.gnome.Epiphany.desktop",
    ];
    if let Some(action) =
        start_backends::default_handler(&lists, "x-scheme-handler/https", is_installed)
            .or_else(|| {
                start_backends::default_handler(&lists, "x-scheme-handler/http", is_installed)
            })
            .or_else(|| {
                browser_candidates.iter().find_map(|id| {
                    let candidate = format!("desktop:{id}");
                    is_installed(&candidate).then_some(candidate)
                })
            })
    {
        push_unique(action);
    }

    // 3. Terminal
    let term_action =
        start_backends::default_terminal(|action| apps.iter().any(|a| a.action == action)).or_else(
            || {
                [
                    "desktop:org.codeberg.dnkl.foot.desktop",
                    "desktop:foot.desktop",
                    "desktop:alacritty.desktop",
                    "desktop:kitty.desktop",
                    "desktop:xfce4-terminal.desktop",
                ]
                .into_iter()
                .find(|a| apps.iter().any(|app| app.action == *a))
                .map(str::to_string)
            },
        );
    if let Some(term_action) = term_action {
        push_unique(term_action);
    }

    // 4. Settings
    let settings_candidates = [
        "ricebowl-system-settings.desktop",
        "ricebowl-settings.desktop",
        "ricebowl-wayland-settings.desktop",
        "org.gnome.Settings.desktop",
        "gnome-control-center.desktop",
        "xfce-settings-manager.desktop",
        "systemsettings.desktop",
    ];
    if let Some(app) = settings_candidates
        .iter()
        .find_map(|id| apps.iter().find(|a| a.action == format!("desktop:{id}")))
    {
        push_unique(app.action.clone());
    }

    pins
}

#[derive(Debug, Clone)]
pub struct WindowRef {
    pub index: usize,
    pub title: String,
    pub app_id: String,
    pub active: bool,
    pub minimized: bool,
}

#[derive(Debug, Clone)]
pub enum DockEntry {
    App(DockApp),
    Separator,
    Trash { full: bool },
}

#[derive(Debug, Clone)]
pub struct DockApp {
    /// Stable key: `"desktop:<id>"` when known, else `"app:<app_id>"`.
    pub key: String,
    pub action: Option<String>,
    pub desktop_path: Option<PathBuf>,
    pub app_id: String,
    pub label: String,
    pub pinned: bool,
    pub pin_index: Option<usize>,
    pub windows: Vec<WindowRef>,
    pub active: bool,
    pub launching: bool,
}

fn match_pin_for_window(
    pins: &[String],
    apps: &[installed_apps::App],
    app_id: &str,
) -> Option<usize> {
    if let Some(app) = installed_apps::app_for_app_id(apps, app_id) {
        if let Some(pos) = pins.iter().position(|pin| pin == &app.action) {
            return Some(pos);
        }
    }
    let norm = app_id.trim().to_ascii_lowercase();
    if norm.is_empty() {
        return None;
    }
    let with_desktop = if norm.ends_with(".desktop") {
        format!("desktop:{norm}")
    } else {
        format!("desktop:{norm}.desktop")
    };
    pins.iter()
        .position(|pin| pin.to_ascii_lowercase() == with_desktop)
}

/// Build the ordered dock entries:
/// `[Pinned apps...] [Separator if unpinned running] [Unpinned running apps...] [Separator if any apps] [Trash]`
pub fn build_entries(
    pins: &[String],
    apps: &[installed_apps::App],
    windows: &[WindowRef],
    launching: &HashMap<String, Instant>,
    trash_full: bool,
) -> Vec<DockEntry> {
    build_entries_for_prefs(
        pins,
        apps,
        windows,
        launching,
        trash_full,
        &DockPrefs::default(),
    )
}

pub fn build_entries_for_prefs(
    pins: &[String],
    apps: &[installed_apps::App],
    windows: &[WindowRef],
    launching: &HashMap<String, Instant>,
    trash_full: bool,
    prefs: &DockPrefs,
) -> Vec<DockEntry> {
    let mut pinned_windows: Vec<Vec<WindowRef>> = vec![Vec::new(); pins.len()];
    let mut unpinned_order: Vec<String> = Vec::new();
    let mut unpinned_windows: HashMap<String, Vec<WindowRef>> = HashMap::new();

    for win in windows {
        if let Some(pin_idx) = match_pin_for_window(pins, apps, &win.app_id) {
            pinned_windows[pin_idx].push(win.clone());
        } else {
            let norm = if win.app_id.trim().is_empty() {
                format!("window-{}", win.index)
            } else {
                win.app_id.clone()
            };
            if !unpinned_windows.contains_key(&norm) {
                unpinned_order.push(norm.clone());
            }
            unpinned_windows.entry(norm).or_default().push(win.clone());
        }
    }

    let mut entries = Vec::with_capacity(pins.len() + unpinned_order.len() + 3);

    for (pin_index, pin) in pins.iter().enumerate() {
        let app = apps.iter().find(|a| &a.action == pin);
        let wins = std::mem::take(&mut pinned_windows[pin_index]);
        let active = wins.iter().any(|w| w.active);
        let label = app.map(|a| a.name.clone()).unwrap_or_else(|| {
            pin.strip_prefix("desktop:")
                .and_then(|s| s.strip_suffix(".desktop"))
                .unwrap_or(pin)
                .to_owned()
        });
        let app_id = wins.first().map(|w| w.app_id.clone()).unwrap_or_else(|| {
            pin.strip_prefix("desktop:")
                .and_then(|s| s.strip_suffix(".desktop"))
                .unwrap_or("")
                .to_owned()
        });
        let is_launching = wins.is_empty() && launching.contains_key(pin);
        entries.push(DockEntry::App(DockApp {
            key: pin.clone(),
            action: Some(pin.clone()),
            desktop_path: app.map(|a| a.path.clone()),
            app_id,
            label,
            pinned: true,
            pin_index: Some(pin_index),
            windows: wins,
            active,
            launching: is_launching,
        }));
    }

    if !pins.is_empty() && !unpinned_order.is_empty() {
        entries.push(DockEntry::Separator);
    }

    if prefs.show_running_apps {
        for app_id in unpinned_order {
            let wins = unpinned_windows.remove(&app_id).unwrap_or_default();
            let matched = installed_apps::app_for_app_id(apps, &app_id);
            let active = wins.iter().any(|w| w.active);
            let label = matched
                .map(|a| a.name.clone())
                .or_else(|| {
                    wins.first()
                        .map(|w| w.title.clone())
                        .filter(|t| !t.is_empty())
                })
                .unwrap_or_else(|| app_id.clone());
            let action = matched.map(|a| a.action.clone());
            let key = action.clone().unwrap_or_else(|| format!("app:{app_id}"));
            entries.push(DockEntry::App(DockApp {
                key,
                action,
                desktop_path: matched.map(|a| a.path.clone()),
                app_id,
                label,
                pinned: false,
                pin_index: None,
                windows: wins,
                active,
                launching: false,
            }));
        }
    }

    if prefs.show_trash {
        if !entries.is_empty() {
            entries.push(DockEntry::Separator);
        }
        entries.push(DockEntry::Trash { full: trash_full });
    }
    entries
}

/// Remove completed or expired (>10 s) launch-feedback entries.
pub fn prune_launching(
    launching: &mut HashMap<String, Instant>,
    entries: &[DockEntry],
    now: Instant,
) -> bool {
    let before = launching.len();
    launching.retain(|key, started| {
        if now.saturating_duration_since(*started) >= LAUNCH_FEEDBACK_TTL {
            return false;
        }
        // Stop feedback as soon as any window for that pinned app appears.
        let has_window = entries.iter().any(|entry| match entry {
            DockEntry::App(app) => app.key == *key && !app.windows.is_empty(),
            _ => false,
        });
        !has_window
    });
    launching.len() != before
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rect {
    pub x: u32,
    pub y: u32,
    pub w: u32,
    pub h: u32,
}

impl Rect {
    pub fn contains(self, px: f64, py: f64) -> bool {
        px >= self.x as f64
            && px < (self.x + self.w) as f64
            && py >= self.y as f64
            && py < (self.y + self.h) as f64
    }
}

#[derive(Debug, Clone)]
pub struct PlacedEntry {
    pub entry_index: usize,
    pub rect: Rect,
    pub dot: Option<(u32, u32)>,
    pub scale: f64,
}

#[derive(Debug, Clone)]
pub struct DockLayout {
    pub pill: Rect,
    pub items: Vec<PlacedEntry>,
    pub position: DockPosition,
    pub hovered_entry: Option<usize>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DockHit {
    Entry(usize),
    EmptyPill,
    Outside,
}

/// Time constants (seconds) of the magnification animation. The pointer follows
/// quickly but continuously, and the magnification itself fades in and out, so
/// entering, leaving and fast sweeps never produce a step change (S3).
const MAG_FOLLOW_TAU: f64 = 0.040;
const MAG_FADE_TAU: f64 = 0.090;

/// Per-frame smoothed pointer and magnification envelope for the Dock.
#[derive(Debug, Clone, Default)]
pub struct MagState {
    pos: Option<(f64, f64)>,
    envelope: f64,
    last: Option<std::time::Instant>,
}

impl MagState {
    /// Pointer position the layout should magnify around (smoothed).
    pub fn pointer(&self) -> Option<(f64, f64)> {
        self.pos
    }

    /// 0.0 (no magnification) ..= 1.0 (full strength).
    pub fn envelope(&self) -> f64 {
        self.envelope
    }

    /// Advance to `now`; returns true while another frame is needed.
    pub fn step_at(
        &mut self,
        now: std::time::Instant,
        target: Option<(f64, f64)>,
        enabled: bool,
    ) -> bool {
        let dt = self
            .last
            .map_or(1.0 / 60.0, |t| {
                now.saturating_duration_since(t).as_secs_f64()
            })
            .clamp(0.0, 0.1);
        self.last = Some(now);
        self.step(dt, target, enabled)
    }

    /// "Reduce motion": jump straight to the end state, no easing and no further frame.
    pub fn step_instant(&mut self, target: Option<(f64, f64)>, enabled: bool) -> bool {
        self.last = None;
        if enabled && target.is_some() {
            self.pos = target;
            self.envelope = 1.0;
        } else {
            self.pos = None;
            self.envelope = 0.0;
        }
        false
    }

    pub fn step(&mut self, dt: f64, target: Option<(f64, f64)>, enabled: bool) -> bool {
        let follow = 1.0 - (-dt / MAG_FOLLOW_TAU).exp();
        let fade = 1.0 - (-dt / MAG_FADE_TAU).exp();
        let active = enabled && target.is_some();
        match (target, self.pos) {
            (Some(t), Some(p)) if active => {
                self.pos = Some((p.0 + (t.0 - p.0) * follow, p.1 + (t.1 - p.1) * follow));
            }
            // First contact: start under the pointer, only the envelope animates.
            (Some(t), None) if active => self.pos = Some(t),
            _ => {}
        }
        let goal = if active { 1.0 } else { 0.0 };
        self.envelope += (goal - self.envelope) * fade;
        if (self.envelope - goal).abs() < 0.004 {
            self.envelope = goal;
        }
        if !active && self.envelope <= 0.0 {
            self.pos = None;
            self.last = None;
            return false;
        }
        let settled_pos = match (target, self.pos) {
            (Some(t), Some(p)) if active => (t.0 - p.0).abs() < 0.2 && (t.1 - p.1).abs() < 0.2,
            _ => true,
        };
        !(settled_pos && self.envelope == goal)
    }
}

/// Prefs for painting one frame: the magnification strength scaled by the
/// animated envelope. Surface size and input geometry keep using the real prefs.
pub fn animated_prefs(prefs: &DockPrefs, envelope: f64) -> DockPrefs {
    let mut out = prefs.clone();
    let full = prefs.effective_scale();
    out.magnification = true;
    out.magnification_scale = 1.0 + (full - 1.0) * envelope.clamp(0.0, 1.0);
    out
}

/// Smooth cosine magnification curve over `MAG_RADIUS_TILES` (~3 tiles).
pub fn magnification_factor(distance_tiles: f64, max_scale: f64) -> f64 {
    if max_scale <= 1.0 || !distance_tiles.is_finite() || distance_tiles.abs() >= MAG_RADIUS_TILES {
        return 1.0;
    }
    let ratio = distance_tiles.abs() / MAG_RADIUS_TILES;
    1.0 + (max_scale - 1.0) * 0.5 * (1.0 + (PI * ratio).cos())
}

pub fn compute_layout(
    surface_w: u32,
    surface_h: u32,
    prefs: &DockPrefs,
    entries: &[DockEntry],
    pointer: Option<(f64, f64)>,
    spacing: u32,
) -> DockLayout {
    let vertical = prefs.position.is_vertical();
    let along_len = if vertical { surface_h } else { surface_w };
    let cross_len = if vertical { surface_w } else { surface_h };
    let base = prefs.tile_size.clamp(MIN_TILE_SIZE, MAX_TILE_SIZE);
    let max_scale = prefs.effective_scale();
    let gap = spacing.clamp(4, 16);

    // First compute unmagnified centers along the primary axis so magnification
    // distances remain stable and never jitter while moving the pointer.
    let mut base_sizes: Vec<u32> = Vec::with_capacity(entries.len());
    for entry in entries {
        match entry {
            DockEntry::Separator => base_sizes.push(SEPARATOR_THICKNESS),
            DockEntry::App(_) | DockEntry::Trash { .. } => base_sizes.push(base),
        }
    }
    let total_base: u32 =
        base_sizes.iter().sum::<u32>() + gap.saturating_mul(entries.len().saturating_sub(1) as u32);
    let base_start = along_len.saturating_sub(total_base) / 2;

    let mut base_centers: Vec<f64> = Vec::with_capacity(entries.len());
    let mut cursor = base_start as f64;
    for &sz in &base_sizes {
        base_centers.push(cursor + sz as f64 * 0.5);
        cursor += (sz + gap) as f64;
    }

    // Only magnify when pointer lies within the dock's active pill span.
    let pointer_along = pointer.and_then(|(px, py)| {
        let p_along = if vertical { py } else { px };
        let lo = (base_start as f64) - (base as f64);
        let hi = (base_start + total_base) as f64 + (base as f64);
        (p_along >= lo && p_along <= hi).then_some(p_along)
    });

    let stride = (base + gap) as f64;
    let mut scales: Vec<f64> = Vec::with_capacity(entries.len());
    let mut sizes: Vec<u32> = Vec::with_capacity(entries.len());
    for (idx, entry) in entries.iter().enumerate() {
        match entry {
            DockEntry::Separator => {
                scales.push(1.0);
                sizes.push(SEPARATOR_THICKNESS);
            }
            DockEntry::App(_) | DockEntry::Trash { .. } => {
                let s = match pointer_along {
                    Some(pa) if max_scale > 1.0 => {
                        let dist_tiles = (pa - base_centers[idx]) / stride.max(1.0);
                        magnification_factor(dist_tiles, max_scale)
                    }
                    _ => 1.0,
                };
                scales.push(s);
                sizes.push(
                    ((base as f64) * s)
                        .round()
                        .clamp(base as f64, (base as f64) * MAX_MAG_SCALE)
                        as u32,
                );
            }
        }
    }

    // Fit within available screen length if many apps are open.
    let raw_total: u32 =
        sizes.iter().sum::<u32>() + gap.saturating_mul(entries.len().saturating_sub(1) as u32);
    let max_content = along_len.saturating_sub(PILL_PAD_ALONG * 2 + 16);
    if raw_total > max_content && raw_total > 0 {
        let shrink = max_content as f64 / raw_total as f64;
        for (sz, entry) in sizes.iter_mut().zip(entries.iter()) {
            if !matches!(entry, DockEntry::Separator) {
                *sz = ((*sz as f64 * shrink).floor() as u32).max(24);
            }
        }
    }

    let content_len: u32 =
        sizes.iter().sum::<u32>() + gap.saturating_mul(entries.len().saturating_sub(1) as u32);
    let start_along = along_len.saturating_sub(content_len) / 2;

    let pill_along_w = (content_len + PILL_PAD_ALONG * 2).min(along_len.saturating_sub(8));
    let pill_along_pos = along_len.saturating_sub(pill_along_w) / 2;
    let pill_cross_h =
        (base + PILL_PAD_CROSS * 2 + DOT_BAND).min(cross_len.saturating_sub(EDGE_MARGIN));

    let pill = match prefs.position {
        DockPosition::Bottom => Rect {
            x: pill_along_pos,
            y: surface_h.saturating_sub(EDGE_MARGIN + pill_cross_h),
            w: pill_along_w,
            h: pill_cross_h,
        },
        DockPosition::Left => Rect {
            x: EDGE_MARGIN,
            y: pill_along_pos,
            w: pill_cross_h,
            h: pill_along_w,
        },
        DockPosition::Right => Rect {
            x: surface_w.saturating_sub(EDGE_MARGIN + pill_cross_h),
            y: pill_along_pos,
            w: pill_cross_h,
            h: pill_along_w,
        },
    };

    let mut items = Vec::with_capacity(entries.len());
    let mut pos = start_along;
    for (entry_index, (&sz, &scale)) in sizes.iter().zip(scales.iter()).enumerate() {
        let is_sep = matches!(entries[entry_index], DockEntry::Separator);
        let rect = match prefs.position {
            DockPosition::Bottom => {
                let h = if is_sep { base.saturating_sub(8) } else { sz };
                let bottom_anchor =
                    surface_h.saturating_sub(EDGE_MARGIN + PILL_PAD_CROSS + DOT_BAND);
                let y = bottom_anchor.saturating_sub(h);
                Rect {
                    x: pos,
                    y,
                    w: sz,
                    h,
                }
            }
            DockPosition::Left => {
                let w = if is_sep { base.saturating_sub(8) } else { sz };
                let x = EDGE_MARGIN + PILL_PAD_CROSS + DOT_BAND;
                Rect {
                    x,
                    y: pos,
                    w,
                    h: sz,
                }
            }
            DockPosition::Right => {
                let w = if is_sep { base.saturating_sub(8) } else { sz };
                let right_anchor =
                    surface_w.saturating_sub(EDGE_MARGIN + PILL_PAD_CROSS + DOT_BAND);
                let x = right_anchor.saturating_sub(w);
                Rect {
                    x,
                    y: pos,
                    w,
                    h: sz,
                }
            }
        };
        let dot = if is_sep || !prefs.show_indicators {
            None
        } else {
            match prefs.position {
                DockPosition::Bottom => Some((
                    rect.x + rect.w / 2,
                    surface_h.saturating_sub(EDGE_MARGIN + PILL_PAD_CROSS / 2 + 2),
                )),
                DockPosition::Left => {
                    Some((EDGE_MARGIN + PILL_PAD_CROSS / 2 + 2, rect.y + rect.h / 2))
                }
                DockPosition::Right => Some((
                    surface_w.saturating_sub(EDGE_MARGIN + PILL_PAD_CROSS / 2 + 2),
                    rect.y + rect.h / 2,
                )),
            }
        };
        items.push(PlacedEntry {
            entry_index,
            rect,
            dot,
            scale,
        });
        pos = pos.saturating_add(sz + gap);
    }

    let hovered_entry = pointer.and_then(|(px, py)| {
        items.iter().find_map(|item| {
            (!matches!(entries.get(item.entry_index), Some(DockEntry::Separator))
                && item.rect.contains(px, py))
            .then_some(item.entry_index)
        })
    });
    DockLayout {
        pill,
        items,
        position: prefs.position,
        hovered_entry,
    }
}

impl DockLayout {
    pub fn hit(&self, px: f64, py: f64, entries: &[DockEntry]) -> DockHit {
        for placed in &self.items {
            if matches!(entries.get(placed.entry_index), Some(DockEntry::Separator)) {
                continue;
            }
            if placed.rect.contains(px, py) {
                return DockHit::Entry(placed.entry_index);
            }
        }
        if self.pill.contains(px, py) {
            DockHit::EmptyPill
        } else {
            DockHit::Outside
        }
    }
}

pub fn tile_slide_offsets(
    anims: &mut HashMap<String, (f64, Instant)>,
    now: Instant,
    reduce_motion: bool,
) -> HashMap<String, i32> {
    if reduce_motion {
        anims.clear();
        return HashMap::new();
    }
    let dur = 0.18_f64;
    let mut out = HashMap::new();
    anims.retain(|key, (delta, started)| {
        let elapsed = now.saturating_duration_since(*started).as_secs_f64();
        if elapsed >= dur {
            return false;
        }
        let t = (elapsed / dur).clamp(0.0, 1.0);
        let eased = 1.0 - (1.0 - t).powi(3);
        let offset = (*delta * (1.0 - eased)).round() as i32;
        if offset != 0 {
            out.insert(key.clone(), offset);
        }
        true
    });
    out
}

/// Interactive drag state for reordering pinned tiles or dragging out to unpin.
#[derive(Debug, Clone)]
pub struct DockDrag {
    pub pin_index: usize,
    pub origin: (f64, f64),
    pub moved: bool,
    pub out_of_dock: bool,
}

impl DockDrag {
    pub fn update(
        &mut self,
        pos: (f64, f64),
        layout: &DockLayout,
        entries: &[DockEntry],
        pins: &mut [String],
    ) -> bool {
        let dx = pos.0 - self.origin.0;
        let dy = pos.1 - self.origin.1;
        if !self.moved && (dx.abs() + dy.abs()) >= DRAG_THRESHOLD_PX {
            self.moved = true;
        }
        if !self.moved {
            return false;
        }
        let cross_dist = match layout.position {
            DockPosition::Bottom => (layout.pill.y as f64) - pos.1,
            DockPosition::Left => pos.0 - (layout.pill.x + layout.pill.w) as f64,
            DockPosition::Right => (layout.pill.x as f64) - pos.0,
        };
        let now_out = cross_dist >= DRAG_REMOVE_DISTANCE_PX;
        let mut changed = now_out != self.out_of_dock;
        self.out_of_dock = now_out;
        if now_out {
            return changed;
        }
        // Reorder when hovering another pinned tile slot.
        if let DockHit::Entry(entry_idx) = layout.hit(pos.0, pos.1, entries) {
            if let Some(DockEntry::App(app)) = entries.get(entry_idx) {
                if let Some(target_pin) = app.pin_index {
                    if target_pin != self.pin_index
                        && self.pin_index < pins.len()
                        && target_pin < pins.len()
                    {
                        let item = pins[self.pin_index].clone();
                        if self.pin_index < target_pin {
                            pins[self.pin_index..=target_pin].rotate_left(1);
                        } else {
                            pins[target_pin..=self.pin_index].rotate_right(1);
                        }
                        pins[target_pin] = item;
                        self.pin_index = target_pin;
                        changed = true;
                    }
                }
            }
        }
        changed
    }
}

/// Items in a Meridian dock right-click context menu.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MenuAction {
    FocusWindow(usize),
    KeepInDock(String),
    RemoveFromDock(String),
    ShowInFileManager(PathBuf),
    /// Remove the package owning this .desktop file (confirmed in a dialog).
    Uninstall(PathBuf),
    OpenApp(String),
    AddToDesktop(String),
    QuitApp(Vec<usize>),
    OpenTrash,
    ToggleAutoHide,
    SetPosition(DockPosition),
    ToggleMagnification,
    ToggleTrash,
    ToggleRunningApps,
    ToggleIndicators,
}

#[derive(Debug, Clone)]
pub struct MenuRow {
    pub label: String,
    pub action: MenuAction,
    pub checked: bool,
    pub separator_before: bool,
}

pub fn app_menu_rows(app: &DockApp) -> Vec<MenuRow> {
    let mut rows = Vec::new();
    for win in &app.windows {
        let title = if win.title.trim().is_empty() {
            app.label.clone()
        } else {
            win.title.clone()
        };
        rows.push(MenuRow {
            label: title,
            action: MenuAction::FocusWindow(win.index),
            checked: win.active,
            separator_before: false,
        });
    }
    let had_windows = !rows.is_empty();
    let mut need_sep = had_windows;
    if app.pinned {
        if let Some(action) = app.action.as_ref() {
            rows.push(MenuRow {
                label: ui_language::t("Remove from Dock").to_owned(),
                action: MenuAction::RemoveFromDock(action.clone()),
                checked: false,
                separator_before: need_sep,
            });
            need_sep = false;
        }
    } else if let Some(action) = app.action.as_ref().filter(|a| valid_pin(a)) {
        rows.push(MenuRow {
            label: ui_language::t("Keep in Dock").to_owned(),
            action: MenuAction::KeepInDock(action.clone()),
            checked: false,
            separator_before: need_sep,
        });
        need_sep = false;
    }
    if let Some(path) = app.desktop_path.as_ref() {
        rows.push(MenuRow {
            label: ui_language::t("Show in File Manager").to_owned(),
            action: MenuAction::ShowInFileManager(path.clone()),
            checked: false,
            separator_before: need_sep,
        });
        if let Some(action) = app.action.as_ref().filter(|a| a.starts_with("desktop:")) {
            rows.push(add_to_desktop_row(action));
        }
        need_sep = false;
    }
    if !app.windows.is_empty() {
        let indices = app.windows.iter().map(|w| w.index).collect();
        rows.push(MenuRow {
            label: ui_language::t("Quit").to_owned(),
            action: MenuAction::QuitApp(indices),
            checked: false,
            separator_before: !rows.is_empty() || need_sep,
        });
    }
    rows
}

fn add_to_desktop_row(action: &str) -> MenuRow {
    MenuRow {
        label: ui_language::t("Add to Desktop").to_owned(),
        action: MenuAction::AddToDesktop(action.to_owned()),
        checked: false,
        separator_before: false,
    }
}

/// Menu of one application in Launchpad or Spotlight. `on_desktop` marks an
/// application that is on the Desktop already.
pub fn finder_menu_rows(action: &str, path: &Path, pinned: bool, on_desktop: bool) -> Vec<MenuRow> {
    let row = |label: &str, action, separator_before| MenuRow {
        label: ui_language::t(label).to_owned(),
        action,
        checked: false,
        separator_before,
    };
    let mut rows = vec![row("Open", MenuAction::OpenApp(action.to_owned()), false)];
    let mut add = add_to_desktop_row(action);
    add.checked = on_desktop;
    add.separator_before = true;
    rows.push(add);
    if pinned {
        rows.push(row(
            "Remove from Dock",
            MenuAction::RemoveFromDock(action.to_owned()),
            false,
        ));
    } else if valid_pin(action) {
        rows.push(row(
            "Keep in Dock",
            MenuAction::KeepInDock(action.to_owned()),
            false,
        ));
    }
    rows.push(row(
        "Show in File Manager",
        MenuAction::ShowInFileManager(path.to_owned()),
        true,
    ));
    rows.push(row(
        "Uninstall",
        MenuAction::Uninstall(path.to_owned()),
        true,
    ));
    rows
}

pub fn trash_menu_rows() -> Vec<MenuRow> {
    vec![
        MenuRow {
            label: ui_language::t("Open Trash").to_owned(),
            action: MenuAction::OpenTrash,
            checked: false,
            separator_before: false,
        },
        MenuRow {
            label: ui_language::t("Remove Trash from Dock").to_owned(),
            action: MenuAction::ToggleTrash,
            checked: false,
            separator_before: true,
        },
    ]
}

pub fn empty_dock_menu_rows(prefs: &DockPrefs) -> Vec<MenuRow> {
    vec![
        MenuRow {
            label: if prefs.auto_hide {
                ui_language::t("Turn Hiding Off").to_owned()
            } else {
                ui_language::t("Turn Hiding On").to_owned()
            },
            action: MenuAction::ToggleAutoHide,
            checked: false,
            separator_before: false,
        },
        MenuRow {
            label: if prefs.magnification {
                ui_language::t("Turn Magnification Off").to_owned()
            } else {
                ui_language::t("Turn Magnification On").to_owned()
            },
            action: MenuAction::ToggleMagnification,
            checked: false,
            separator_before: false,
        },
        MenuRow {
            label: ui_language::t("Position: Bottom").to_owned(),
            action: MenuAction::SetPosition(DockPosition::Bottom),
            checked: prefs.position == DockPosition::Bottom,
            separator_before: true,
        },
        MenuRow {
            label: ui_language::t("Position: Left").to_owned(),
            action: MenuAction::SetPosition(DockPosition::Left),
            checked: prefs.position == DockPosition::Left,
            separator_before: false,
        },
        MenuRow {
            label: ui_language::t("Position: Right").to_owned(),
            action: MenuAction::SetPosition(DockPosition::Right),
            checked: prefs.position == DockPosition::Right,
            separator_before: false,
        },
        MenuRow {
            label: ui_language::t("Show Trash").to_owned(),
            action: MenuAction::ToggleTrash,
            checked: prefs.show_trash,
            separator_before: true,
        },
        MenuRow {
            label: ui_language::t("Show Running Apps").to_owned(),
            action: MenuAction::ToggleRunningApps,
            checked: prefs.show_running_apps,
            separator_before: false,
        },
        MenuRow {
            label: ui_language::t("Show App Indicators").to_owned(),
            action: MenuAction::ToggleIndicators,
            checked: prefs.show_indicators,
            separator_before: false,
        },
    ]
}

pub const MENU_WIDTH: u32 = 228;
pub const MENU_ROW_HEIGHT: u32 = 24;
pub const MENU_SEP_HEIGHT: u32 = 9;
pub const MENU_PAD: u32 = 6;

pub fn menu_height(rows: &[MenuRow]) -> u32 {
    let body: u32 = rows
        .iter()
        .map(|r| {
            MENU_ROW_HEIGHT
                + if r.separator_before {
                    MENU_SEP_HEIGHT
                } else {
                    0
                }
        })
        .sum();
    body + MENU_PAD * 2
}

pub fn menu_hit(rows: &[MenuRow], x: f64, y: f64) -> Option<usize> {
    if x < 0.0 || x >= MENU_WIDTH as f64 || y < MENU_PAD as f64 {
        return None;
    }
    let mut cur = MENU_PAD;
    for (idx, row) in rows.iter().enumerate() {
        if row.separator_before {
            cur += MENU_SEP_HEIGHT;
        }
        if y >= cur as f64 && y < (cur + MENU_ROW_HEIGHT) as f64 {
            return Some(idx);
        }
        cur += MENU_ROW_HEIGHT;
    }
    None
}

fn premultiply(rgb: u32, alpha: u8) -> u32 {
    let a = u32::from(alpha);
    let r = (((rgb >> 16) & 0xff) * a + 127) / 255;
    let g = (((rgb >> 8) & 0xff) * a + 127) / 255;
    let b = ((rgb & 0xff) * a + 127) / 255;
    (a << 24) | (r << 16) | (g << 8) | b
}

pub fn paint_menu(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    rows: &[MenuRow],
    hovered: Option<usize>,
    style: &PanelStyle,
) {
    canvas.fill(0);
    let palette = style.active_palette();
    let bg = palette.map_or(0xfff5_f7fa, |p| p.surface);
    let border = palette.map_or(0xffcd_d5df, |p| p.surface_border);
    let fg = palette.map_or(0xff1c_222b, |p| p.surface_foreground);
    let accent = style.active_accent();
    let radius = style.theme.as_ref().map_or(10, |t| t.radii.control.max(10));

    raster::fill_rounded_rect(canvas, width, height, 0, 0, width, height, radius, border);
    raster::fill_rounded_rect(
        canvas,
        width,
        height,
        1,
        1,
        width.saturating_sub(2),
        height.saturating_sub(2),
        radius.saturating_sub(1),
        bg,
    );

    let mut cur = MENU_PAD;
    for (idx, row) in rows.iter().enumerate() {
        if row.separator_before {
            raster::fill_rect(
                canvas,
                width,
                height,
                10,
                cur + MENU_SEP_HEIGHT / 2,
                width.saturating_sub(20),
                1,
                border,
            );
            cur += MENU_SEP_HEIGHT;
        }
        let is_hover = hovered == Some(idx);
        if is_hover {
            raster::fill_rounded_rect(
                canvas,
                width,
                height,
                5,
                cur + 1,
                width.saturating_sub(10),
                MENU_ROW_HEIGHT.saturating_sub(2),
                6,
                accent,
            );
        }
        let text_color = if is_hover { 0xffff_ffff } else { fg };
        let prefix = if row.checked { "✓ " } else { "   " };
        let full = format!("{prefix}{}", row.label);
        let fitted = text_render::fit_rice_text(&full, width.saturating_sub(24), style);
        text_render::draw_rice_text(
            canvas,
            width,
            height,
            10,
            cur + (MENU_ROW_HEIGHT.saturating_sub(12)) / 2,
            &fitted,
            text_color,
            style,
        );
        cur += MENU_ROW_HEIGHT;
    }
}

/// Cross-axis pixel offset for a Dock icon reacting to a window minimize (`dir < 0`)
/// or restore/open (`dir > 0`). Positive pushes toward the screen edge (dip into Dock);
/// negative lifts away from the screen edge (pop out of Dock). Returns `None` once done.
pub fn window_pulse_offset(started: Instant, dir: i8, now: Instant) -> Option<i32> {
    let elapsed = now.saturating_duration_since(started);
    if elapsed >= crate::anim::MACOS_WINDOW_PULSE {
        return None;
    }
    let dur = crate::anim::MACOS_WINDOW_PULSE.as_secs_f32();
    let t = (elapsed.as_secs_f32() / dur).clamp(0.0, 1.0);
    let offset = if dir < 0 {
        let dip = (std::f32::consts::PI * 2.0 * t).sin() * (-3.2 * t).exp();
        (dip * 11.0).round() as i32
    } else {
        let hop = (std::f32::consts::PI * t).sin() * (-1.4 * t).exp();
        -((hop * 12.0).round() as i32)
    };
    Some(offset)
}

/// Paint the complete Meridian Dock onto `canvas` (premultiplied ARGB8888, inside `with_paint_scale`).
#[allow(clippy::too_many_arguments)]
pub fn paint_dock(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    layout: &DockLayout,
    entries: &[DockEntry],
    focused_entry: Option<usize>,
    dragging_out_pin: Option<(usize, u8)>,
    bounce_phase: f64,
) {
    let empty = HashMap::new();
    paint_dock_with_pulses(
        canvas,
        width,
        height,
        style,
        layout,
        entries,
        focused_entry,
        dragging_out_pin,
        bounce_phase,
        &empty,
    );
}

#[allow(clippy::too_many_arguments)]
pub fn paint_dock_with_pulses(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    layout: &DockLayout,
    entries: &[DockEntry],
    focused_entry: Option<usize>,
    dragging_out_pin: Option<(usize, u8)>,
    bounce_phase: f64,
    window_pulses: &HashMap<String, i32>,
) {
    canvas.fill(0);
    let palette = style.active_palette();
    let dock_bg = palette.map_or(style.background, |p| p.dock_background);
    let dock_border = palette.map_or(style.active, |p| p.dock_border);
    let surface_bg = palette.map_or(style.background, |p| p.surface);
    let surface_border = palette.map_or(style.active, |p| p.surface_border);
    let fg = palette.map_or(style.foreground, |p| p.surface_foreground);
    let accent = style.active_accent();
    let (pill_r, tile_r) = style
        .theme
        .as_ref()
        .map_or((18, 11), |t| (t.radii.dock, t.radii.tile));

    let p = layout.pill;
    let r = pill_r.min(p.w / 2).min(p.h / 2);
    let dark_mode = ((dock_bg >> 16) & 0xff) < 0x80;
    if p.w > 4 && p.h > 4 {
        // Soft multi-layer drop shadow under the floating glass pill.
        if p.x >= 2 && p.y + p.h + 3 <= height {
            raster::fill_rounded_rect(
                canvas,
                width,
                height,
                p.x.saturating_sub(2),
                p.y + 2,
                (p.w + 4).min(width.saturating_sub(p.x.saturating_sub(2))),
                (p.h + 1).min(height.saturating_sub(p.y + 2)),
                r.saturating_add(2),
                0x2600_0000,
            );
        }
        raster::fill_rounded_rect(
            canvas,
            width,
            height,
            p.x,
            p.y,
            p.w,
            p.h,
            r,
            premultiply(dock_border, if dark_mode { 0xe6 } else { 0xdc }),
        );
        raster::fill_rounded_rect(
            canvas,
            width,
            height,
            p.x + 1,
            p.y + 1,
            p.w.saturating_sub(2),
            p.h.saturating_sub(2),
            r.saturating_sub(1),
            {
                let (rgb, alpha) = style
                    .look
                    .dock_glass(dock_bg, if dark_mode { 0xd8 } else { 0xd4 });
                premultiply(rgb, alpha)
            },
        );
        // Subtle 1 px top specular glass highlight inside the dock pill: the glass colour
        // mixed toward white at the glass alpha (fill_rect overwrites, and the buffer is
        // premultiplied, so a bare translucent white would render as solid white).
        if p.w > r * 2 + 4 {
            let (rgb, alpha) = style
                .look
                .dock_glass(dock_bg, if dark_mode { 0xd8 } else { 0xd4 });
            let lift = |c: u32| c + (255 - c) * if dark_mode { 22 } else { 55 } / 255;
            let lit = (lift((rgb >> 16) & 0xff) << 16)
                | (lift((rgb >> 8) & 0xff) << 8)
                | lift(rgb & 0xff);
            raster::fill_rect(
                canvas,
                width,
                height,
                p.x + r,
                p.y + 1,
                p.w.saturating_sub(r * 2),
                1,
                premultiply(lit, alpha),
            );
        }
    }

    let scale120 = raster::paint_scale();
    let buf_w = raster::scale_len(width, scale120);
    let buf_h = (canvas.len() / 4 / buf_w.max(1) as usize) as u32;

    for placed in &layout.items {
        let Some(entry) = entries.get(placed.entry_index) else {
            continue;
        };
        match entry {
            DockEntry::Separator => {
                let sep_color = premultiply(dock_border, 0xcc);
                if layout.position.is_vertical() {
                    raster::fill_rect(
                        canvas,
                        width,
                        height,
                        placed.rect.x + 4,
                        placed.rect.y + placed.rect.h / 2,
                        placed.rect.w.saturating_sub(8),
                        1,
                        sep_color,
                    );
                } else {
                    raster::fill_rect(
                        canvas,
                        width,
                        height,
                        placed.rect.x + placed.rect.w / 2,
                        placed.rect.y + 4,
                        1,
                        placed.rect.h.saturating_sub(8),
                        sep_color,
                    );
                }
            }
            DockEntry::App(app) => {
                let mut rect = placed.rect;
                if app.launching {
                    let s = bounce_phase.sin().abs();
                    let lift = ((1.0 - (1.0 - s).powi(2)) * 16.0).round() as u32;
                    match layout.position {
                        DockPosition::Bottom => rect.y = rect.y.saturating_sub(lift).max(2),
                        DockPosition::Left => rect.x = rect.x.saturating_add(lift),
                        DockPosition::Right => rect.x = rect.x.saturating_sub(lift).max(2),
                    }
                } else if let Some(&offset) =
                    window_pulses.get(&app.app_id.to_ascii_lowercase())
                {
                    match layout.position {
                        DockPosition::Bottom => {
                            let max_y = height.saturating_sub(rect.h + 2) as i32;
                            rect.y = (rect.y as i32 + offset).clamp(2, max_y.max(2)) as u32;
                        }
                        DockPosition::Left => {
                            let max_x = width.saturating_sub(rect.w + 2) as i32;
                            rect.x = (rect.x as i32 - offset).clamp(2, max_x.max(2)) as u32;
                        }
                        DockPosition::Right => {
                            let max_x = width.saturating_sub(rect.w + 2) as i32;
                            rect.x = (rect.x as i32 + offset).clamp(2, max_x.max(2)) as u32;
                        }
                    }
                }
                let faded =
                    matches!(dragging_out_pin, Some((pin, _)) if app.pin_index == Some(pin));
                let tile_alpha = match dragging_out_pin {
                    Some((pin, alpha)) if app.pin_index == Some(pin) => alpha,
                    _ => 0xff,
                };
                let tr = tile_r.min(rect.w / 2).min(rect.h / 2);

                // Fetch Dock icons at a single fixed high-res cache size (96 px) so
                // continuous pointer magnification NEVER misses SIZED_CACHE or spawns
                // rsvg-convert during motion; raster::blit_rgba_px scales in-memory (<1 ms).
                const DOCK_ICON_CACHE_PX: u32 = 96;
                let phys_rect = raster::scaled_rect(rect.x, rect.y, rect.w, rect.h);
                let bitmap = app
                    .desktop_path
                    .as_deref()
                    .and_then(|path| app_icons::start_icon(path, DOCK_ICON_CACHE_PX))
                    .or_else(|| app_icons::sized_bitmap(&app.app_id, DOCK_ICON_CACHE_PX));

                if let Some(bmp) = bitmap {
                    raster::blit_rgba_px(
                        canvas,
                        (buf_w, buf_h),
                        phys_rect,
                        (bmp.size, bmp.size),
                        |x, y| {
                            let idx = ((y * bmp.size + x) * 4) as usize;
                            let mut px = [
                                bmp.rgba[idx],
                                bmp.rgba[idx + 1],
                                bmp.rgba[idx + 2],
                                bmp.rgba[idx + 3],
                            ];
                            if faded {
                                px[3] = ((u32::from(px[3]) * u32::from(tile_alpha)) / 255) as u8;
                            }
                            px
                        },
                    );
                } else {
                    // Clean geometric fallback tile with first-letter monogram.
                    raster::fill_rounded_rect(
                        canvas,
                        width,
                        height,
                        rect.x,
                        rect.y,
                        rect.w,
                        rect.h,
                        tr,
                        premultiply(surface_border, tile_alpha),
                    );
                    raster::fill_rounded_rect(
                        canvas,
                        width,
                        height,
                        rect.x + 1,
                        rect.y + 1,
                        rect.w.saturating_sub(2),
                        rect.h.saturating_sub(2),
                        tr.saturating_sub(1),
                        premultiply(surface_bg, tile_alpha),
                    );
                    let badge = rect.w.saturating_sub(12);
                    let bx = rect.x + (rect.w - badge) / 2;
                    let by = rect.y + (rect.h - badge) / 2;
                    raster::fill_rounded_rect(
                        canvas,
                        width,
                        height,
                        bx,
                        by,
                        badge,
                        badge,
                        (tr / 2).max(4),
                        premultiply(accent, tile_alpha),
                    );
                    let initial = app
                        .label
                        .chars()
                        .next()
                        .unwrap_or('A')
                        .to_uppercase()
                        .to_string();
                    let tw = text_render::rice_text_width(&initial, style);
                    text_render::draw_rice_text(
                        canvas,
                        width,
                        height,
                        rect.x + rect.w.saturating_sub(tw) / 2,
                        rect.y + rect.h.saturating_sub(12) / 2,
                        &initial,
                        0xffff_ffff,
                        style,
                    );
                }

                // Keyboard focus ring.
                if focused_entry == Some(placed.entry_index) {
                    raster::fill_rect(canvas, width, height, rect.x, rect.y, rect.w, 2, accent);
                    raster::fill_rect(
                        canvas,
                        width,
                        height,
                        rect.x,
                        rect.y + rect.h.saturating_sub(2),
                        rect.w,
                        2,
                        accent,
                    );
                    raster::fill_rect(canvas, width, height, rect.x, rect.y, 2, rect.h, accent);
                    raster::fill_rect(
                        canvas,
                        width,
                        height,
                        rect.x + rect.w.saturating_sub(2),
                        rect.y,
                        2,
                        rect.h,
                        accent,
                    );
                }

                // Running indicator dot (or pulsing launch dot).
                if (!app.windows.is_empty() || app.launching) && !faded {
                    if let Some((dx, dy)) = placed.dot {
                        let dot_color = if app.active {
                            accent
                        } else if app.launching {
                            let alpha = (110.0 + bounce_phase.sin().abs() * 145.0) as u8;
                            premultiply(accent, alpha)
                        } else {
                            fg
                        };
                        raster::fill_rounded_rect(
                            canvas,
                            width,
                            height,
                            dx.saturating_sub(2),
                            dy.saturating_sub(2),
                            4,
                            4,
                            2,
                            dot_color,
                        );
                    }
                }
            }
            DockEntry::Trash { full } => {
                let rect = placed.rect;
                let side = rect.w.min(rect.h);
                desktop_art::paint_icon(
                    canvas,
                    (width, height),
                    desktop_art::Set::Meridian,
                    if *full { "bin-full" } else { "bin" },
                    (
                        rect.x + (rect.w - side) / 2,
                        rect.y + (rect.h - side) / 2,
                        side,
                    ),
                );
                if focused_entry == Some(placed.entry_index) {
                    raster::fill_rect(canvas, width, height, rect.x, rect.y, rect.w, 2, accent);
                    raster::fill_rect(
                        canvas,
                        width,
                        height,
                        rect.x,
                        rect.y + rect.h.saturating_sub(2),
                        rect.w,
                        2,
                        accent,
                    );
                    raster::fill_rect(canvas, width, height, rect.x, rect.y, 2, rect.h, accent);
                    raster::fill_rect(
                        canvas,
                        width,
                        height,
                        rect.x + rect.w.saturating_sub(2),
                        rect.y,
                        2,
                        rect.h,
                        accent,
                    );
                }
            }
        }
    }

    // Floating macOS-style hover tooltip pill with pointer caret (all Dock edges).
    if let Some(hovered_idx) = layout.hovered_entry {
        if let (Some(entry), Some(placed)) = (
            entries.get(hovered_idx),
            layout.items.iter().find(|i| i.entry_index == hovered_idx),
        ) {
            let label = match entry {
                DockEntry::App(app) => Some(app.label.as_str()),
                DockEntry::Trash { .. } => Some(ui_language::t("Trash")),
                DockEntry::Separator => None,
            };
            if let Some(text) = label {
                let fitted = crate::text_render::fit_rice_text(text, 180, style);
                let tw = crate::text_render::rice_text_width(&fitted, style);
                let pill_w = (tw + 20).min(width.saturating_sub(8));
                let pill_h = 22_u32;
                let (tx, ty) = match layout.position {
                    DockPosition::Bottom => {
                        let cx = placed.rect.x + placed.rect.w / 2;
                        let x = cx
                            .saturating_sub(pill_w / 2)
                            .min(width.saturating_sub(pill_w + 4))
                            .max(4);
                        let y = placed.rect.y.saturating_sub(pill_h + 9).max(2);
                        (x, y)
                    }
                    DockPosition::Left => {
                        let x = (placed.rect.x + placed.rect.w + 10)
                            .min(width.saturating_sub(pill_w + 4));
                        let cy = placed.rect.y + placed.rect.h / 2;
                        let y = cy
                            .saturating_sub(pill_h / 2)
                            .min(height.saturating_sub(pill_h + 4))
                            .max(2);
                        (x, y)
                    }
                    DockPosition::Right => {
                        let x = placed.rect.x.saturating_sub(pill_w + 10).max(4);
                        let cy = placed.rect.y + placed.rect.h / 2;
                        let y = cy
                            .saturating_sub(pill_h / 2)
                            .min(height.saturating_sub(pill_h + 4))
                            .max(2);
                        (x, y)
                    }
                };
                let pill_edge = premultiply(surface_border, 0xe8);
                let pill_fill = premultiply(surface_bg, 0xf2);
                raster::fill_rounded_rect(canvas, width, height, tx, ty, pill_w, pill_h, 8, pill_edge);
                raster::fill_rounded_rect(
                    canvas,
                    width,
                    height,
                    tx + 1,
                    ty + 1,
                    pill_w.saturating_sub(2),
                    pill_h.saturating_sub(2),
                    7,
                    pill_fill,
                );
                // Pointer caret triangle facing the hovered icon.
                match layout.position {
                    DockPosition::Bottom => {
                        let cx = (placed.rect.x + placed.rect.w / 2).clamp(tx + 8, tx + pill_w.saturating_sub(8));
                        for row in 0..5_u32 {
                            let half = 4 - row;
                            raster::fill_rect(canvas, width, height, cx.saturating_sub(half), ty + pill_h + row, half * 2 + 1, 1, pill_fill);
                        }
                    }
                    DockPosition::Left => {
                        let cy = (placed.rect.y + placed.rect.h / 2).clamp(ty + 6, ty + pill_h.saturating_sub(6));
                        for col in 0..5_u32 {
                            let half = 4 - col;
                            raster::fill_rect(canvas, width, height, tx.saturating_sub(col + 1), cy.saturating_sub(half), 1, half * 2 + 1, pill_fill);
                        }
                    }
                    DockPosition::Right => {
                        let cy = (placed.rect.y + placed.rect.h / 2).clamp(ty + 6, ty + pill_h.saturating_sub(6));
                        for col in 0..5_u32 {
                            let half = 4 - col;
                            raster::fill_rect(canvas, width, height, tx + pill_w + col, cy.saturating_sub(half), 1, half * 2 + 1, pill_fill);
                        }
                    }
                }
                crate::text_render::draw_rice_text(
                    canvas,
                    width,
                    height,
                    tx + (pill_w.saturating_sub(tw)) / 2,
                    ty + (pill_h.saturating_sub(12)) / 2,
                    &fitted,
                    fg,
                    style,
                );
            }
        }
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn finder_menu_ends_with_uninstall_carrying_the_desktop_path() {
        let path = Path::new("/usr/share/applications/gimp.desktop");
        let rows = finder_menu_rows("desktop:gimp.desktop", path, false, false);
        let last = rows.last().unwrap();
        assert_eq!(last.label, "Uninstall");
        assert!(last.separator_before);
        assert!(matches!(&last.action, MenuAction::Uninstall(p) if p == path));
    }

    #[test]
    fn magnification_animation_has_no_step_changes() {
        let mut m = MagState::default();
        let target = Some((300.0, 20.0));
        // Entering: the envelope ramps up smoothly, never jumping to full.
        let mut last = m.envelope();
        let mut frames = 0;
        while m.step(1.0 / 60.0, target, true) {
            let e = m.envelope();
            assert!(e >= last && e - last < 0.35, "envelope step {last} -> {e}");
            last = e;
            frames += 1;
            assert!(frames < 120, "must settle");
        }
        assert_eq!(m.envelope(), 1.0);
        assert!(
            frames > 4,
            "fade-in is spread over several frames, got {frames}"
        );
        // A far pointer jump is followed continuously, not teleported.
        m.step(1.0 / 60.0, Some((600.0, 20.0)), true);
        let p = m.pointer().unwrap().0;
        assert!(p > 300.0 && p < 600.0, "pointer eased, got {p}");
        // Leaving fades out and finally clears the pointer.
        let mut frames = 0;
        while m.step(1.0 / 60.0, None, true) {
            frames += 1;
            assert!(frames < 120);
        }
        assert_eq!(m.pointer(), None);
        assert_eq!(m.envelope(), 0.0);
    }

    #[test]
    fn reduce_motion_jumps_to_the_end_state_without_another_frame() {
        let mut mag = MagState::default();
        assert!(!mag.step_instant(Some((120.0, 30.0)), true));
        assert_eq!(mag.envelope(), 1.0);
        assert_eq!(mag.pointer(), Some((120.0, 30.0)));
        assert!(!mag.step_instant(None, true));
        assert_eq!(mag.envelope(), 0.0);
        assert_eq!(mag.pointer(), None);
        assert!(!mag.step_instant(Some((1.0, 1.0)), false));
        assert_eq!(mag.envelope(), 0.0);
    }

    #[test]
    fn disabled_magnification_never_animates_and_prefs_scale_with_envelope() {
        let mut m = MagState::default();
        assert!(!m.step(1.0 / 60.0, Some((10.0, 10.0)), false));
        assert_eq!(m.envelope(), 0.0);
        let prefs = DockPrefs {
            magnification: true,
            ..DockPrefs::default()
        };
        assert_eq!(animated_prefs(&prefs, 0.0).effective_scale(), 1.0);
        let full = animated_prefs(&prefs, 1.0).effective_scale();
        assert!((full - prefs.effective_scale()).abs() < 1e-9);
        let half = animated_prefs(&prefs, 0.5).effective_scale();
        assert!(half > 1.0 && half < full);
    }
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn tmp_dir(tag: &str) -> PathBuf {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("riceplate-meridian-dock-{tag}-{stamp}"));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        dir
    }

    fn fake_app(id: &str, name: &str) -> installed_apps::App {
        installed_apps::App {
            action: format!("desktop:{id}"),
            name: name.to_owned(),
            search_text: name.to_ascii_lowercase(),
            path: PathBuf::from(format!("/usr/share/applications/{id}")),
            category: installed_apps::Category::Accessories,
        }
    }

    #[test]
    fn autohide_edge_rects_cover_edge_and_pill_gap() {
        let r = autohide_edge_rects(DockPosition::Bottom, (1024, 100), (300, 10, 424, 80), 3);
        assert_eq!(r, vec![(0, 97, 1024, 3), (300, 90, 424, 10)]);
        let l = autohide_edge_rects(DockPosition::Left, (100, 768), (6, 100, 80, 400), 3);
        assert_eq!(l, vec![(0, 0, 3, 768), (0, 100, 6, 400)]);
        let r = autohide_edge_rects(DockPosition::Right, (100, 768), (14, 100, 80, 400), 3);
        assert_eq!(r, vec![(97, 0, 3, 768), (94, 100, 6, 400)]);
        // pill flush with the edge: no empty rect is emitted
        let f = autohide_edge_rects(DockPosition::Bottom, (1024, 100), (300, 20, 424, 80), 3);
        assert_eq!(f, vec![(0, 97, 1024, 3)]);
    }

    #[test]
    fn a_resting_dock_reserves_its_pill_and_a_hidden_one_nothing() {
        let prefs = |auto_hide| DockPrefs {
            auto_hide,
            magnification: true,
            ..DockPrefs::default()
        };
        let resting = prefs(false);
        let zone = resting.exclusive_zone();
        assert!(zone as u32 >= resting.tile_size + EDGE_MARGIN);
        // The room for magnified tiles and tooltips still floats over windows.
        assert!((zone as u32) < resting.surface_thickness());
        assert_eq!(prefs(true).exclusive_zone(), 0);
    }

    #[test]
    fn pins_and_prefs_persist_privately_and_reject_unsafe_files() {
        let dir = tmp_dir("persist");
        let pins_file = dir.join("meridian-dock.json");
        let pins = vec![
            "desktop:thunar.desktop".to_owned(),
            "desktop:foot.desktop".to_owned(),
        ];
        save_pins_at(&pins_file, &pins).unwrap();
        assert_eq!(load_pins_at(&pins_file), Some(pins.clone()));

        // Reject world-readable file.
        fs::set_permissions(&pins_file, fs::Permissions::from_mode(0o644)).unwrap();
        assert_eq!(load_pins_at(&pins_file), None);

        // Reject invalid pin ID.
        assert!(save_pins_at(&pins_file, &["../evil".to_owned()]).is_err());

        // Prefs round-trip & bounds.
        let prefs_file = dir.join("meridian-dock-prefs.json");
        let prefs = DockPrefs {
            position: DockPosition::Left,
            tile_size: 64,
            auto_hide: true,
            magnification: false,
            magnification_scale: 1.8,
            ..DockPrefs::default()
        };
        save_prefs_at(&prefs_file, &prefs).unwrap();
        assert_eq!(load_prefs_at(&prefs_file), Some(prefs));

        // Reject out-of-bounds tile_size.
        fs::write(
            &prefs_file,
            r#"{"version":1,"position":"bottom","tile_size":120,"auto_hide":false,"magnification":true,"magnification_scale":1.6}"#,
        )
        .unwrap();
        fs::set_permissions(&prefs_file, fs::Permissions::from_mode(0o600)).unwrap();
        assert_eq!(load_prefs_at(&prefs_file), None);

        // Older Settings versions wrote icon_size / magnification_max.
        fs::write(
            &prefs_file,
            r#"{"version":1,"position":"left","icon_size":64,"magnification":true,"magnification_max":1.4,"auto_hide":true}"#,
        )
        .unwrap();
        fs::set_permissions(&prefs_file, fs::Permissions::from_mode(0o600)).unwrap();
        let loaded = load_prefs_at(&prefs_file).expect("settings vocabulary is accepted");
        assert_eq!(loaded.tile_size, 64);
        assert_eq!(loaded.position, DockPosition::Left);
        assert!((loaded.magnification_scale - 1.4).abs() < 1e-9);

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn build_entries_groups_running_unpinned_after_separator_and_keeps_trash_last() {
        let apps = vec![
            fake_app("thunar.desktop", "Files"),
            fake_app("foot.desktop", "Foot"),
        ];
        let pins = vec!["desktop:thunar.desktop".to_owned()];
        let windows = vec![
            WindowRef {
                index: 0,
                title: "Foot 1".into(),
                app_id: "foot".into(),
                active: true,
                minimized: false,
            },
            WindowRef {
                index: 1,
                title: "Foot 2".into(),
                app_id: "foot".into(),
                active: false,
                minimized: true,
            },
        ];
        let entries = build_entries(&pins, &apps, &windows, &HashMap::new(), true);
        // [Pinned: Thunar, Separator, Unpinned: Foot (2 windows), Separator, Trash (full)]
        assert_eq!(entries.len(), 5);
        assert!(matches!(&entries[0], DockEntry::App(a) if a.pinned && a.windows.is_empty()));
        assert!(matches!(&entries[1], DockEntry::Separator));
        assert!(
            matches!(&entries[2], DockEntry::App(a) if !a.pinned && a.windows.len() == 2 && a.active)
        );
        assert!(matches!(&entries[3], DockEntry::Separator));
        assert!(matches!(&entries[4], DockEntry::Trash { full: true }));
    }

    #[test]
    fn cosine_magnification_peaks_under_pointer_and_decays_to_one() {
        assert!((magnification_factor(0.0, 1.6) - 1.6).abs() < 1e-6);
        assert!(magnification_factor(1.0, 1.6) > 1.3);
        assert!(magnification_factor(2.0, 1.6) > 1.05);
        assert!((magnification_factor(3.0, 1.6) - 1.0).abs() < 1e-6);
        assert!((magnification_factor(5.0, 1.6) - 1.0).abs() < 1e-6);
        assert!((magnification_factor(0.0, 1.0) - 1.0).abs() < 1e-6);
    }

    #[test]
    fn layout_magnifies_under_pointer_and_supports_vertical_edges() {
        let apps = vec![
            fake_app("a.desktop", "A"),
            fake_app("b.desktop", "B"),
            fake_app("c.desktop", "C"),
        ];
        let pins = vec![
            "desktop:a.desktop".into(),
            "desktop:b.desktop".into(),
            "desktop:c.desktop".into(),
        ];
        let entries = build_entries(&pins, &apps, &[], &HashMap::new(), false);
        let prefs = DockPrefs {
            magnification: true,
            ..DockPrefs::default()
        };
        let rest = compute_layout(1024, prefs.surface_thickness(), &prefs, &entries, None, 8);
        assert_eq!(rest.items[1].rect.w, 48);
        let center_x = rest.items[1].rect.x as f64 + 24.0;
        let mag = compute_layout(
            1024,
            prefs.surface_thickness(),
            &prefs,
            &entries,
            Some((center_x, rest.items[1].rect.y as f64 + 10.0)),
            8,
        );
        assert!(mag.items[1].rect.w > rest.items[1].rect.w + 20);
        assert_eq!(
            mag.hit(
                mag.items[1].rect.x as f64 + 10.0,
                mag.items[1].rect.y as f64 + 10.0,
                &entries
            ),
            DockHit::Entry(1)
        );

        let left_prefs = DockPrefs {
            position: DockPosition::Left,
            ..DockPrefs::default()
        };
        let left_layout = compute_layout(
            left_prefs.surface_thickness(),
            768,
            &left_prefs,
            &entries,
            None,
            8,
        );
        assert!(left_layout.items[1].rect.y > left_layout.items[0].rect.y);
    }

    #[test]
    fn drag_reorders_pinned_tiles_and_marks_out_of_dock_removal() {
        let apps = vec![fake_app("a.desktop", "A"), fake_app("b.desktop", "B")];
        let mut pins = vec!["desktop:a.desktop".into(), "desktop:b.desktop".into()];
        let entries = build_entries(&pins, &apps, &[], &HashMap::new(), false);
        let prefs = DockPrefs {
            magnification: false,
            ..DockPrefs::default()
        };
        let layout = compute_layout(1024, prefs.surface_thickness(), &prefs, &entries, None, 8);
        let r0 = layout.items[0].rect;
        let r1 = layout.items[1].rect;
        let mut drag = DockDrag {
            pin_index: 0,
            origin: (r0.x as f64 + 10.0, r0.y as f64 + 10.0),
            moved: false,
            out_of_dock: false,
        };
        assert!(drag.update(
            (r1.x as f64 + 10.0, r1.y as f64 + 10.0),
            &layout,
            &entries,
            &mut pins
        ));
        assert_eq!(pins, vec!["desktop:b.desktop", "desktop:a.desktop"]);
        assert_eq!(drag.pin_index, 1);

        // Drag far above the bottom dock pill marks out_of_dock removal.
        assert!(drag.update((r1.x as f64 + 10.0, -30.0), &layout, &entries, &mut pins));
        assert!(drag.out_of_dock);
    }

    #[test]
    fn window_pulse_dips_on_minimize_hops_on_restore_and_expires() {
        let start = Instant::now();
        let dip = window_pulse_offset(start, -1, start + Duration::from_millis(55)).unwrap();
        assert!(dip > 0, "minimize dips toward dock edge, got {dip}");
        let hop = window_pulse_offset(start, 1, start + Duration::from_millis(100)).unwrap();
        assert!(hop < 0, "restore hops away from dock edge, got {hop}");
        assert_eq!(
            window_pulse_offset(start, 1, start + crate::anim::MACOS_WINDOW_PULSE),
            None
        );
    }
}
