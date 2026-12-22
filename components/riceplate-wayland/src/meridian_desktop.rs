//! Meridian M8-1 Desktop: right-click context menu, read-only Get Info sheet,
//! and mounted removable drive desktop icons (fed event-driven by udisks_watch.py).
//!
//! Zero polling: drive icons reload via inotify on `$XDG_RUNTIME_DIR/ricebowl-removable-drives.json`.
//! All actions are bounded, allowlisted, and reuse existing real Linux helpers.

use std::{
    env,
    fs::{self, OpenOptions},
    io::Read,
    os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};

use serde::Deserialize;

use crate::{
    menu_chrome, raster,
    recipe::{ColorScheme, Feature, PanelStyle},
    text_render::{draw_rice_text, rice_text_width},
    ui_language::t,
};

pub const MENU_WIDTH: u32 = 236;
pub(crate) const MENU_ROW_H: u32 = 24;
pub(crate) const MENU_PAD_Y: u32 = 8;

pub const INFO_WIDTH: u32 = 340;
pub const INFO_HEIGHT: u32 = 216;
const MAX_DRIVES_BYTES: u64 = 16 * 1024;
const MAX_DRIVES: usize = 16;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MountedDrive {
    pub path: String,
    pub label: String,
    pub mountpoint: String,
    pub size: u64,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct DrivesStateFile {
    version: u8,
    drives: Vec<RawDrive>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct RawDrive {
    path: String,
    label: String,
    mountpoint: String,
    #[serde(default)]
    size: u64,
}

fn is_valid_udisks_block_path(path: &str) -> bool {
    let Some(rest) = path.strip_prefix("/org/freedesktop/UDisks2/block_devices/") else {
        return false;
    };
    !rest.is_empty()
        && rest.len() <= 64
        && rest.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

pub fn drives_state_path() -> Option<PathBuf> {
    let root = env::var_os("XDG_RUNTIME_DIR").map(PathBuf::from)?;
    root.is_absolute()
        .then(|| root.join("ricebowl-removable-drives.json"))
}

pub fn load_mounted_drives_at(path: &Path) -> Vec<MountedDrive> {
    let Some(parent) = path.parent() else {
        return Vec::new();
    };
    let Ok(parent_meta) = fs::symlink_metadata(parent) else {
        return Vec::new();
    };
    let uid = unsafe { libc::geteuid() };
    if !parent_meta.is_dir()
        || parent_meta.uid() != uid
        || parent_meta.permissions().mode() & 0o077 != 0
    {
        return Vec::new();
    }
    let Ok(file) = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(path)
    else {
        return Vec::new();
    };
    let Ok(meta) = file.metadata() else {
        return Vec::new();
    };
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_DRIVES_BYTES
    {
        return Vec::new();
    }
    let mut raw = Vec::with_capacity(meta.len() as usize);
    if file
        .take(MAX_DRIVES_BYTES + 1)
        .read_to_end(&mut raw)
        .is_err()
        || raw.len() as u64 > MAX_DRIVES_BYTES
    {
        return Vec::new();
    }
    let Ok(parsed) = serde_json::from_slice::<DrivesStateFile>(&raw) else {
        return Vec::new();
    };
    if parsed.version != 1 {
        return Vec::new();
    }
    parsed
        .drives
        .into_iter()
        .filter(|d| is_valid_udisks_block_path(&d.path) && d.mountpoint.starts_with('/'))
        .take(MAX_DRIVES)
        .map(|d| MountedDrive {
            path: d.path,
            label: if d.label.trim().is_empty() {
                t("Removable Drive").to_owned()
            } else {
                d.label.chars().take(80).collect()
            },
            mountpoint: d.mountpoint,
            size: d.size,
        })
        .collect()
}

pub fn load_mounted_drives() -> Vec<MountedDrive> {
    drives_state_path()
        .map(|p| load_mounted_drives_at(&p))
        .unwrap_or_default()
}

pub fn format_size(bytes: u64) -> String {
    if bytes == 0 {
        return "0 B".to_owned();
    }
    let units = ["B", "KB", "MB", "GB", "TB"];
    let mut val = bytes as f64;
    for unit in units {
        if val < 1000.0 || unit == "TB" {
            if unit == "B" || val >= 100.0 {
                return format!("{val:.0} {unit}");
            }
            let s = format!("{val:.1}");
            let trimmed = s.strip_suffix(".0").unwrap_or(&s);
            return format!("{trimmed} {unit}");
        }
        val /= 1000.0;
    }
    format!("{bytes} B")
}

// ---- Desktop context menu --------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MenuTarget {
    EmptyDesktop,
    Shortcut(usize),
    File(usize),
    Drive(usize),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MenuItem {
    NewFolder,
    GetInfo,
    ChangeDesktopBackground,
    /// Opens the rice switcher of System Settings.
    ChangeDesign,
    UseStacks,
    SortByName,
    SortByKind,
    SortByDateModified,
    SortBySize,
    CleanUp,
    ShowViewOptions,
    Open,
    Rename,
    MoveToTrash,
    Eject,
    // Windows 10 only; its rows carry their own labels.
    ToggleDesktopIcons,
    DesktopIconSettings,
    Refresh,
    NewTextDocument,
    DisplaySettings,
    EmptyTrash,
    // Desktop item actions shared by the Meridian and Windows 10 menus.
    Duplicate,
    CopyItem,
    ChangeIcon,
}

impl MenuItem {
    pub fn label(self) -> &'static str {
        match self {
            Self::NewFolder => t("New Folder"),
            Self::GetInfo => t("Get Info"),
            Self::ChangeDesktopBackground => t("Change Desktop Background..."),
            Self::ChangeDesign => t("Change Design..."),
            Self::UseStacks => t("Use Stacks"),
            Self::SortByName => t("Sort By Name"),
            Self::SortByKind => t("Sort By Kind"),
            Self::SortByDateModified => t("Sort By Date Modified"),
            Self::SortBySize => t("Sort By Size"),
            Self::CleanUp => t("Clean Up"),
            Self::ShowViewOptions => t("Show View Options"),
            Self::Open => t("Open"),
            Self::Rename => t("Rename"),
            Self::MoveToTrash => t("Move to Trash"),
            Self::Eject => t("Eject"),
            Self::ToggleDesktopIcons => t("Show desktop icons"),
            Self::DesktopIconSettings => t("Desktop icon settings"),
            Self::Refresh => t("Refresh"),
            Self::NewTextDocument => t("Text Document"),
            Self::DisplaySettings => t("Display settings"),
            Self::EmptyTrash => t("Empty Recycle Bin"),
            Self::Duplicate => t("Duplicate"),
            Self::CopyItem => t("Copy"),
            Self::ChangeIcon => t("Change Icon..."),
        }
    }
}

#[derive(Debug, Clone)]
pub struct MeridianDesktopMenuState {
    pub target: MenuTarget,
    pub items: Vec<(MenuItem, bool)>,
    pub selected: usize,
    /// Fitted to the longest label by `menu_width`.
    pub width: u32,
    /// Opened by the pointer and not touched yet: `selected` is not shown.
    pub fresh: bool,
    pub hovered: Option<usize>,
    /// The Windows 10 menu shown in place of the rows above.
    pub ten: Option<crate::ten_menu::Menu>,
}

impl MeridianDesktopMenuState {
    pub fn new(target: MenuTarget, allow_new_folder: bool) -> Self {
        let items = match target {
            // Big Sur order. Stacks and View Options have no backend here, so they
            // are shown disabled rather than pretending to work; Date Modified and
            // Size sorting are left out because the desktop has no such data.
            MenuTarget::EmptyDesktop => vec![
                (MenuItem::NewFolder, allow_new_folder),
                (MenuItem::GetInfo, true),
                (MenuItem::ChangeDesktopBackground, true),
                (MenuItem::ChangeDesign, true),
                (MenuItem::UseStacks, false),
                (MenuItem::SortByName, true),
                (MenuItem::SortByKind, true),
                (MenuItem::SortByDateModified, true),
                (MenuItem::SortBySize, true),
                (MenuItem::CleanUp, true),
                (MenuItem::ShowViewOptions, false),
            ],
            MenuTarget::Shortcut(_) => vec![(MenuItem::Open, true), (MenuItem::GetInfo, true)],
            // Finder order: Open | Move to Trash | Get Info, Rename, Duplicate |
            // Copy | Change Icon (tags and Quick Look have no backend here).
            MenuTarget::File(_) => vec![
                (MenuItem::Open, true),
                (MenuItem::MoveToTrash, true),
                (MenuItem::GetInfo, true),
                (MenuItem::Rename, true),
                (MenuItem::Duplicate, true),
                (MenuItem::CopyItem, true),
                (MenuItem::ChangeIcon, true),
            ],
            MenuTarget::Drive(_) => vec![
                (MenuItem::Open, true),
                (MenuItem::GetInfo, true),
                (MenuItem::Eject, true),
            ],
        };
        let selected = items.iter().position(|(_, en)| *en).unwrap_or(0);
        Self {
            target,
            items,
            selected,
            width: MENU_WIDTH,
            fresh: false,
            hovered: None,
            ten: None,
        }
    }

    pub fn size(&self) -> (u32, u32) {
        self.ten
            .as_ref()
            .map_or((self.width, self.height()), |menu| menu.size())
    }

    /// A hairline separator is drawn above this row (Big Sur groups).
    pub fn divider_before(&self, idx: usize) -> bool {
        if idx == 0 {
            return false;
        }
        matches!(
            (self.target, self.items.get(idx).map(|(item, _)| *item)),
            (
                MenuTarget::EmptyDesktop,
                Some(MenuItem::GetInfo | MenuItem::UseStacks | MenuItem::ShowViewOptions),
            ) | (
                MenuTarget::File(_),
                Some(
                    MenuItem::MoveToTrash
                        | MenuItem::GetInfo
                        | MenuItem::CopyItem
                        | MenuItem::ChangeIcon,
                ),
            ) | (MenuTarget::Drive(_), Some(MenuItem::Eject))
        )
    }

    pub fn height(&self) -> u32 {
        MENU_PAD_Y * 2 + self.items.len() as u32 * MENU_ROW_H
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<usize> {
        let h = self.height();
        if !x.is_finite()
            || !y.is_finite()
            || x < 6.0
            || y < f64::from(MENU_PAD_Y)
            || x >= f64::from(self.width - 6)
            || y >= f64::from(h.saturating_sub(MENU_PAD_Y))
        {
            return None;
        }
        let idx = ((y as u32 - MENU_PAD_Y) / MENU_ROW_H) as usize;
        self.items
            .get(idx)
            .and_then(|(_, enabled)| enabled.then_some(idx))
    }

    pub fn step(&mut self, delta: isize) {
        let n = self.items.len();
        if n == 0 {
            return;
        }
        let mut cur = self.selected as isize;
        for _ in 0..n {
            cur = (cur + delta).rem_euclid(n as isize);
            if self.items[cur as usize].1 {
                self.selected = cur as usize;
                self.hovered = Some(self.selected);
                return;
            }
        }
    }

    pub fn active_item(&self) -> Option<MenuItem> {
        let idx = self.hovered.unwrap_or(self.selected);
        self.items
            .get(idx)
            .and_then(|&(item, en)| en.then_some(item))
    }
}

fn theme_colors(style: &PanelStyle) -> (u32, u32, u32, u32) {
    style
        .theme
        .as_ref()
        .map_or((0xfff4_f5f8, 0xffc8_cdd8, 0xff1c_2028, 0xff2b_6ef2), |t| {
            let p = t.palette(style.active_scheme);
            (
                p.surface | 0xff00_0000,
                p.surface_border | 0xff00_0000,
                p.surface_foreground | 0xff00_0000,
                t.accent | 0xff00_0000,
            )
        })
}

/// Wide enough for the longest label (German needs more than the usual width).
pub fn menu_width(state: &MeridianDesktopMenuState, style: &PanelStyle) -> u32 {
    state
        .items
        .iter()
        .map(|(item, _)| crate::rice_text_width(item.label(), style) + 28)
        .max()
        .unwrap_or(0)
        .clamp(MENU_WIDTH, MENU_WIDTH + 144)
}

pub fn paint_menu(canvas: &mut [u8], state: &MeridianDesktopMenuState, style: &PanelStyle) {
    let w = state.width;
    let h = state.height();
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) = theme_colors(style);
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 135 });
    canvas.fill(0);
    raster::fill_rounded_rect(canvas, w, h, 0, 0, w, h, 10, border);
    raster::fill_rounded_rect(canvas, w, h, 1, 1, w - 2, h - 2, 9, surface);

    let active = state.hovered.or((!state.fresh).then_some(state.selected));
    for (idx, &(item, enabled)) in state.items.iter().enumerate() {
        let ry = MENU_PAD_Y + idx as u32 * MENU_ROW_H;
        let hl = enabled && active == Some(idx);
        if state.divider_before(idx) {
            raster::fill_rounded_rect(
                canvas,
                w,
                h,
                12,
                ry,
                w - 24,
                1,
                0,
                menu_chrome::blend(ink, surface, 214),
            );
        }
        if hl {
            raster::fill_rounded_rect(canvas, w, h, 6, ry + 1, w - 12, MENU_ROW_H - 2, 6, accent);
        }
        let fg = if hl {
            0xffff_ffff
        } else if enabled {
            ink
        } else {
            muted
        };
        let text = fit_text(item.label(), w - 28, style);
        draw_rice_text(
            canvas,
            w,
            h,
            14,
            ry + (MENU_ROW_H - 11) / 2,
            &text,
            fg,
            style,
        );
    }
}

// ---- Read-only Get Info sheet ----------------------------------------------

#[derive(Debug, Clone)]
pub struct InfoSheetState {
    pub title: String,
    pub rows: Vec<(&'static str, String)>,
    pub close_hovered: bool,
}

impl InfoSheetState {
    pub fn close_rect() -> (u32, u32, u32, u32) {
        (INFO_WIDTH - 96, INFO_HEIGHT - 42, 80, 28)
    }

    pub fn hit_close(&self, x: f64, y: f64) -> bool {
        if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
            return false;
        }
        let (rx, ry, rw, rh) = Self::close_rect();
        let (px, py) = (x as u32, y as u32);
        px >= rx && px < rx + rw && py >= ry && py < ry + rh
    }
}

pub fn paint_info_sheet(canvas: &mut [u8], state: &InfoSheetState, style: &PanelStyle) {
    if style.has(Feature::PhantomDesktop) {
        return crate::phantom_chrome::paint_info_sheet(canvas, state, style);
    }
    let (w, h) = (INFO_WIDTH, INFO_HEIGHT);
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let ten = style.has(Feature::Win10Taskbar);
    let round = |radius: u32| if ten { 0 } else { radius };
    let (surface, border, ink, accent) = if ten {
        let c = crate::meridian_cards::palette(style);
        (c.surface, c.border, c.ink, c.accent)
    } else {
        theme_colors(style)
    };
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 130 });
    let divider = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 32)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 24)
    };
    canvas.fill(0);
    raster::fill_rounded_rect(canvas, w, h, 0, 0, w, h, round(14), border);
    raster::fill_rounded_rect(canvas, w, h, 1, 1, w - 2, h - 2, round(13), surface);

    let title = fit_text(&state.title, w - 36, style);
    draw_rice_text(canvas, w, h, 18, 16, &title, ink, style);
    raster::fill_rect(canvas, w, h, 16, 42, w - 32, 1, divider);

    let mut y = 56_u32;
    for (k, v) in state.rows.iter().take(4) {
        let key_s = format!("{}:", t(k));
        draw_rice_text(canvas, w, h, 18, y, &key_s, muted, style);
        let val_fit = fit_text(v, w.saturating_sub(118), style);
        draw_rice_text(canvas, w, h, 104, y, &val_fit, ink, style);
        y += 28;
    }

    let (bx, by, bw, bh) = InfoSheetState::close_rect();
    let bg = if state.close_hovered {
        menu_chrome::blend(accent, 0xffff_ffff, 24)
    } else {
        accent
    };
    raster::fill_rounded_rect(canvas, w, h, bx, by, bw, bh, round(8), bg);
    let cl = t("Close");
    let clw = rice_text_width(cl, style);
    draw_rice_text(
        canvas,
        w,
        h,
        bx + bw.saturating_sub(clw) / 2,
        by + 8,
        cl,
        0xffff_ffff,
        style,
    );
}

// ---- Removable drive desktop icon painter ----------------------------------

pub fn paint_drive_icon(
    canvas: &mut [u8],
    label: &str,
    look: crate::desktop_art::Look,
    style: &PanelStyle,
) {
    use crate::desktop_art::{paint_cell, Set};
    paint_cell(canvas, Set::Meridian, "drive", label, look, style);
}

fn fit_text(text: &str, max_width: u32, style: &PanelStyle) -> String {
    if rice_text_width(text, style) <= max_width {
        return text.to_owned();
    }
    let mut out = String::new();
    for ch in text.chars() {
        let cand = format!("{out}{ch}...");
        if rice_text_width(&cand, style) > max_width {
            break;
        }
        out.push(ch);
    }
    if out.is_empty() {
        "...".into()
    } else {
        format!("{out}...")
    }
}

/// Opaque-RGB `rgb` at `alpha`, premultiplied as the buffer expects (fill_* overwrite pixels).
fn premultiplied(rgb: u32, alpha: u32) -> u32 {
    let ch = |shift: u32| (((rgb >> shift) & 0xff) * alpha + 127) / 255;
    (alpha << 24) | (ch(16) << 16) | (ch(8) << 8) | ch(0)
}

#[cfg(test)]
mod tests {
    use std::fs;
    use std::os::unix::fs::PermissionsExt;

    use super::*;
    use crate::recipe;

    #[test]
    fn desktop_menu_empty_and_drive_hit_and_paint() {
        let style = recipe::load("meridian").expect("meridian");
        let mut menu = MeridianDesktopMenuState::new(MenuTarget::EmptyDesktop, true);
        assert_eq!(menu.items.len(), 11);
        // Stacks and View Options have no backend: visible but never hit-testable.
        let enabled: Vec<bool> = menu.items.iter().map(|(_, en)| *en).collect();
        assert_eq!(
            enabled,
            [true, true, true, true, false, true, true, true, true, true, false]
        );
        assert_eq!(
            menu.hit(40.0, f64::from(MENU_PAD_Y + MENU_ROW_H * 4 + 4)),
            None
        );
        assert!(menu.divider_before(1) && menu.divider_before(4) && menu.divider_before(10));
        assert!(!menu.divider_before(0) && !menu.divider_before(3));
        assert_eq!(menu.hit(40.0, f64::from(MENU_PAD_Y + 4)), Some(0));
        assert_eq!(
            menu.hit(40.0, f64::from(MENU_PAD_Y + MENU_ROW_H + 4)),
            Some(1)
        );
        assert_eq!(
            menu.hit(40.0, f64::from(MENU_PAD_Y + MENU_ROW_H * 2 + 4)),
            Some(2)
        );
        menu.step(1);
        assert_eq!(menu.active_item(), Some(MenuItem::GetInfo));
        let mut canvas = vec![0_u8; (MENU_WIDTH * menu.height() * 4) as usize];
        paint_menu(&mut canvas, &menu, &style);
        assert!(canvas.iter().any(|&b| b != 0));

        let drive_menu = MeridianDesktopMenuState::new(MenuTarget::Drive(0), true);
        assert_eq!(drive_menu.items.len(), 3);
        assert_eq!(drive_menu.items[2], (MenuItem::Eject, true));
    }

    #[test]
    fn info_sheet_and_drive_icon_paint_and_load_mounted_drives() {
        let style = recipe::load("meridian").expect("meridian");
        let info = InfoSheetState {
            title: "USB Backup".into(),
            rows: vec![
                ("Kind", "Removable Drive".into()),
                ("Location", "/media/user/USB".into()),
                ("Size", format_size(32_000_000_000)),
            ],
            close_hovered: false,
        };
        let (bx, by, _, _) = InfoSheetState::close_rect();
        assert!(info.hit_close(f64::from(bx + 10), f64::from(by + 10)));
        let mut canvas = vec![0_u8; (INFO_WIDTH * INFO_HEIGHT * 4) as usize];
        paint_info_sheet(&mut canvas, &info, &style);
        assert!(canvas.iter().any(|&b| b != 0));

        let mut icon = vec![0_u8; (recipe::ICON_WIDTH * recipe::ICON_HEIGHT * 4) as usize];
        let look = crate::desktop_art::Look {
            selected: true,
            hovered: false,
        };
        paint_drive_icon(&mut icon, "USB Backup", look, &style);
        assert!(icon.iter().any(|&b| b != 0));

        let dir = env::temp_dir().join(format!("rb-m8-drives-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o700)).unwrap();
        let file = dir.join("ricebowl-removable-drives.json");
        fs::write(
            &file,
            r#"{"version":1,"drives":[{"path":"/org/freedesktop/UDisks2/block_devices/sdb1","label":"Travel USB","mountpoint":"/media/simon/Travel","size":16000000000},{"path":"/bad/path","label":"Ignored","mountpoint":"/tmp","size":1}]}"#,
        )
        .unwrap();
        fs::set_permissions(&file, fs::Permissions::from_mode(0o600)).unwrap();
        let drives = load_mounted_drives_at(&file);
        assert_eq!(drives.len(), 1);
        assert_eq!(drives[0].label, "Travel USB");
        assert_eq!(drives[0].mountpoint, "/media/simon/Travel");
        assert_eq!(format_size(drives[0].size), "16 GB");
        let _ = fs::remove_dir_all(&dir);
    }
}
