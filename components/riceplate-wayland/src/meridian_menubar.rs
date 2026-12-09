//! Meridian top menu bar (Phase M4):
//! - Left side: RiceBowl mark menu, bold active app name, fixed App / File /
//!   Window menus (Decision D3 — no per-app DBusMenu/appmenu).
//! - Right side: real-state status icons (Bluetooth only with adapter, Wi-Fi,
//!   Audio, Battery+% only with battery, Keyboard layout only with >1 layout,
//!   Control Center glyph, localized `Mon 8 Dec 14:05` clock).
//! - Translucent over desktop, opaque when a maximized window touches it.
//! - Modals: *About This Computer* (real `/etc/os-release`, `/proc`, hostname,
//!   display), *About `<app>`* (`.desktop` comment), and *Force Quit…*.

use std::{fs, path::PathBuf};

use chrono::{DateTime, Datelike, Local, Timelike};

use crate::{
    installed_apps,
    luna_clock::ClockFormat,
    menu_chrome,
    power::PowerStatus,
    raster,
    recipe::{ColorScheme, PanelStyle},
    system_status::{Audio, BluetoothRadio, Network, SystemStatus},
    text_render::{draw_rice_text, rice_text_width, wrap_rice_text},
    ui_language::{self, t, tf, Language},
};

pub const BAR_HEIGHT: u32 = 24;
pub const DROPDOWN_WIDTH: u32 = 256;
pub const DROPDOWN_ROW_H: u32 = 24;
pub const DROPDOWN_SEP_H: u32 = 9;
pub const DROPDOWN_PAD_Y: u32 = 6;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum MenuKind {
    RiceBowl,
    App,
    File,
    Window,
}

impl MenuKind {
    pub const ALL: [Self; 4] = [Self::RiceBowl, Self::App, Self::File, Self::Window];

    pub fn next(self) -> Self {
        match self {
            Self::RiceBowl => Self::App,
            Self::App => Self::File,
            Self::File => Self::Window,
            Self::Window => Self::RiceBowl,
        }
    }

    pub fn prev(self) -> Self {
        match self {
            Self::RiceBowl => Self::Window,
            Self::App => Self::RiceBowl,
            Self::File => Self::App,
            Self::Window => Self::File,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RightItem {
    Bluetooth,
    Network,
    Audio,
    Battery,
    Keyboard,
    Spotlight,
    ControlCenter,
    Clock,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MenubarHit {
    Menu(MenuKind),
    Right(RightItem),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BarItemRect {
    pub x: u32,
    pub width: u32,
    pub hit: MenubarHit,
    pub label: String,
    pub bold: bool,
}

#[derive(Debug, Clone, Default)]
pub struct MenubarLayout {
    pub left: Vec<BarItemRect>,
    pub right: Vec<BarItemRect>,
}

impl MenubarLayout {
    pub fn hit(&self, x: f64, y: f64, height: u32) -> Option<MenubarHit> {
        if !x.is_finite() || !y.is_finite() || y < 0.0 || y >= f64::from(height) {
            return None;
        }
        let px = x as u32;
        for item in self.left.iter().chain(self.right.iter()) {
            if px >= item.x && px < item.x.saturating_add(item.width) {
                return Some(item.hit);
            }
        }
        None
    }

    pub fn menu_x(&self, kind: MenuKind) -> u32 {
        self.left
            .iter()
            .find(|item| item.hit == MenubarHit::Menu(kind))
            .map_or(6, |item| item.x)
    }

    pub fn visible_menus(&self) -> Vec<MenuKind> {
        self.left
            .iter()
            .filter_map(|item| match item.hit {
                MenubarHit::Menu(kind) => Some(kind),
                _ => None,
            })
            .collect()
    }
}

/// Snapshot of dynamic shell inputs needed to lay out and paint the menu bar.
#[derive(Debug, Clone)]
pub struct MenubarSnapshot<'a> {
    pub active_app_name: &'a str,
    pub clock: &'a str,
    pub status: &'a SystemStatus,
    pub power: &'a PowerStatus,
    pub keyboard_code: Option<&'a str>,
    pub maximized_touching: bool,
    pub open_menu: Option<MenuKind>,
    pub focused_menu: Option<MenuKind>,
    pub hovered: Option<MenubarHit>,
}

/// Localized menu bar clock: `Mon 8 Dec 14:05` (EN) / `Mo 8. Dez 14:05` (DE),
/// respecting the existing 12/24 h setting.
pub fn format_clock(now: DateTime<Local>, fmt: ClockFormat, lang: Language) -> String {
    let day = lang.menubar_weekday(now.weekday().num_days_from_monday() as usize);
    let month = lang.menubar_month(now.month());
    let time = match fmt {
        ClockFormat::Hour24 => format!("{:02}:{:02}", now.hour(), now.minute()),
        ClockFormat::Hour12 => {
            let (pm, h12) = now.hour12();
            format!(
                "{}:{:02} {}",
                h12,
                now.minute(),
                if pm { "PM" } else { "AM" }
            )
        }
    };
    match lang {
        Language::German => format!("{day} {}. {month} {time}", now.day()),
        Language::English => format!("{day} {} {month} {time}", now.day()),
    }
}

/// Compute horizontal slots for the Meridian menu bar. Right-side status items
/// are laid out first; on narrow screens, `Window` and then `File` drop before
/// any status item is clipped (M10 narrow-screen contract).
pub fn compute_layout(width: u32, style: &PanelStyle, snap: &MenubarSnapshot) -> MenubarLayout {
    let mut right_specs: Vec<(RightItem, u32, String)> = Vec::new();
    let clock_w = rice_text_width(snap.clock, style)
        .saturating_add(16)
        .max(76);
    right_specs.push((RightItem::Clock, clock_w, snap.clock.to_owned()));
    right_specs.push((RightItem::ControlCenter, 26, String::new()));
    right_specs.push((RightItem::Spotlight, 24, String::new()));
    if let Some(code) = snap.keyboard_code {
        let kw = rice_text_width(code, style).saturating_add(14).max(26);
        right_specs.push((RightItem::Keyboard, kw, code.to_owned()));
    }
    if !snap.power.hides_item() {
        let pct = match snap.power {
            PowerStatus::Battery { percent, .. } => format!("{percent}%"),
            PowerStatus::Unknown => "?".into(),
            PowerStatus::NotPresent => String::new(),
        };
        let bw = 24 + rice_text_width(&pct, style) + 12;
        right_specs.push((RightItem::Battery, bw, pct));
    }
    right_specs.push((RightItem::Audio, 26, String::new()));
    right_specs.push((RightItem::Network, 26, String::new()));
    if snap.status.bluetooth != BluetoothRadio::Unavailable {
        right_specs.push((RightItem::Bluetooth, 24, String::new()));
    }

    let mut right = Vec::with_capacity(right_specs.len());
    let mut cursor_r = width.saturating_sub(6);
    for (item, w, label) in right_specs {
        if cursor_r < w + 6 {
            break;
        }
        cursor_r = cursor_r.saturating_sub(w);
        right.push(BarItemRect {
            x: cursor_r,
            width: w,
            hit: MenubarHit::Right(item),
            label,
            bold: false,
        });
        cursor_r = cursor_r.saturating_sub(2);
    }
    right.reverse();
    let left_limit = right
        .first()
        .map_or(width.saturating_sub(8), |r| r.x.saturating_sub(8));

    let app_label = if snap.active_app_name.is_empty() {
        t("Files").to_owned()
    } else {
        snap.active_app_name.chars().take(28).collect()
    };
    let candidates = [
        (MenuKind::RiceBowl, String::new(), 28_u32, false),
        (
            MenuKind::App,
            app_label.clone(),
            rice_text_width(&app_label, style)
                .saturating_add(18)
                .max(40),
            true,
        ),
        (
            MenuKind::File,
            t("File").to_owned(),
            rice_text_width(t("File"), style).saturating_add(16).max(36),
            false,
        ),
        (
            MenuKind::Window,
            t("Window").to_owned(),
            rice_text_width(t("Window"), style)
                .saturating_add(16)
                .max(44),
            false,
        ),
    ];

    let mut left = Vec::with_capacity(candidates.len());
    let mut cursor_l = 6_u32;
    for (kind, label, w, bold) in candidates {
        if cursor_l + w > left_limit && !matches!(kind, MenuKind::RiceBowl) {
            // Drop Window/File first on narrow displays; keep App truncated if needed.
            if matches!(kind, MenuKind::App) && left_limit > cursor_l + 28 {
                let avail = left_limit - cursor_l;
                left.push(BarItemRect {
                    x: cursor_l,
                    width: avail,
                    hit: MenubarHit::Menu(kind),
                    label,
                    bold,
                });
            }
            break;
        }
        left.push(BarItemRect {
            x: cursor_l,
            width: w,
            hit: MenubarHit::Menu(kind),
            label,
            bold,
        });
        cursor_l = cursor_l.saturating_add(w + 2);
    }

    MenubarLayout { left, right }
}

fn bar_colors(style: &PanelStyle, maximized_touching: bool) -> (u32, u32, u32, u32, u32) {
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (base_bg, fg, border, accent) = style.theme.as_ref().map_or(
        (
            style.background,
            style.foreground,
            style.active,
            style.active,
        ),
        |t| {
            let p = t.palette(style.active_scheme);
            (
                p.bar_background,
                p.bar_foreground,
                p.surface_border,
                t.accent,
            )
        },
    );
    let bg = if maximized_touching {
        base_bg | 0xff00_0000
    } else {
        // Matte translucent over desktop (premultiplied ARGB8888, ~85% alpha).
        premultiply(base_bg, 0xd8)
    };
    let pill = if is_dark {
        premultiply(0xffff_ffff, 0x34)
    } else {
        premultiply(0xff00_0000, 0x22)
    };
    let line = if is_dark {
        premultiply(border | 0xff00_0000, 0x70)
    } else {
        premultiply(border | 0xff00_0000, 0x80)
    };
    (bg, fg | 0xff00_0000, line, pill, accent | 0xff00_0000)
}

fn premultiply(rgb: u32, alpha: u32) -> u32 {
    let r = (((rgb >> 16) & 0xff) * alpha + 127) / 255;
    let g = (((rgb >> 8) & 0xff) * alpha + 127) / 255;
    let b = ((rgb & 0xff) * alpha + 127) / 255;
    (alpha << 24) | (r << 16) | (g << 8) | b
}

/// Paint the Meridian top menu bar onto an ARGB8888 Wayland canvas.
pub fn paint_menubar(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    snap: &MenubarSnapshot,
) -> MenubarLayout {
    let layout = compute_layout(width, style, snap);
    let (bg, fg, border, pill, accent) = bar_colors(style, snap.maximized_touching);
    raster::fill_rect(canvas, width, height, 0, 0, width, height, bg);
    if height > 1 {
        raster::fill_rect(canvas, width, height, 0, height - 1, width, 1, border);
    }

    for item in &layout.left {
        let is_open = matches!(item.hit, MenubarHit::Menu(k) if snap.open_menu == Some(k));
        let is_focused = matches!(item.hit, MenubarHit::Menu(k) if snap.focused_menu == Some(k));
        let is_hover = snap.hovered == Some(item.hit);
        if is_open {
            raster::fill_rounded_rect(
                canvas,
                width,
                height,
                item.x,
                2,
                item.width,
                height.saturating_sub(4),
                5,
                accent,
            );
        } else if is_focused || is_hover {
            raster::fill_rounded_rect(
                canvas,
                width,
                height,
                item.x,
                2,
                item.width,
                height.saturating_sub(4),
                5,
                pill,
            );
        }
        let ink = if is_open { 0xffff_ffff } else { fg };
        match item.hit {
            MenubarHit::Menu(MenuKind::RiceBowl) => {
                draw_ricebowl_mark(
                    canvas,
                    width,
                    height,
                    item.x + item.width / 2,
                    height / 2,
                    ink,
                );
            }
            MenubarHit::Menu(_) => {
                let text = fit_text(&item.label, item.width.saturating_sub(12), style);
                let tw = rice_text_width(&text, style);
                let tx = item.x + item.width.saturating_sub(tw) / 2;
                let ty = height.saturating_sub(11) / 2;
                draw_rice_text(canvas, width, height, tx, ty, &text, ink, style);
                if item.bold {
                    // Crisp faux-semibold pass for the active application name.
                    draw_rice_text(canvas, width, height, tx + 1, ty, &text, ink, style);
                }
            }
            _ => {}
        }
    }

    for item in &layout.right {
        if snap.hovered == Some(item.hit) {
            raster::fill_rounded_rect(
                canvas,
                width,
                height,
                item.x,
                2,
                item.width,
                height.saturating_sub(4),
                5,
                pill,
            );
        }
        let cx = item.x + item.width / 2;
        let cy = height / 2;
        match item.hit {
            MenubarHit::Right(RightItem::Bluetooth) => {
                let color = if snap.status.bluetooth == BluetoothRadio::Enabled {
                    fg
                } else {
                    menu_chrome::blend(fg, bg | 0xff00_0000, 120)
                };
                draw_bt_glyph(canvas, width, height, cx, cy, color);
            }
            MenubarHit::Right(RightItem::Network) => {
                let on = matches!(
                    snap.status.network,
                    Network::Global | Network::Local | Network::Connecting
                );
                let color = if on {
                    fg
                } else {
                    menu_chrome::blend(fg, bg | 0xff00_0000, 120)
                };
                draw_wifi_glyph(canvas, width, height, cx, cy, on, color);
            }
            MenubarHit::Right(RightItem::Audio) => {
                let muted = snap.status.audio == Audio::Muted;
                let level = snap.status.volume_level().unwrap_or(0);
                draw_audio_glyph(canvas, width, height, cx, cy, level, muted, fg);
            }
            MenubarHit::Right(RightItem::Battery) => {
                let ty = height.saturating_sub(11) / 2;
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    item.x + 5,
                    ty,
                    &item.label,
                    fg,
                    style,
                );
                let pct = match snap.power {
                    PowerStatus::Battery { percent, .. } => *percent,
                    _ => 0,
                };
                let bx = item.x + item.width.saturating_sub(24);
                draw_battery_glyph(canvas, width, height, bx, cy.saturating_sub(5), pct, fg);
            }
            MenubarHit::Right(RightItem::Keyboard) => {
                let ty = height.saturating_sub(11) / 2;
                let tw = rice_text_width(&item.label, style);
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    item.x + item.width.saturating_sub(tw) / 2,
                    ty,
                    &item.label,
                    fg,
                    style,
                );
            }
            MenubarHit::Right(RightItem::Spotlight) => {
                draw_spotlight_glyph(canvas, width, height, cx, cy, fg);
            }
            MenubarHit::Right(RightItem::ControlCenter) => {
                draw_control_center_glyph(canvas, width, height, cx, cy, fg);
            }
            MenubarHit::Right(RightItem::Clock) => {
                let ty = height.saturating_sub(11) / 2;
                let tw = rice_text_width(&item.label, style);
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    item.x + item.width.saturating_sub(tw) / 2,
                    ty,
                    &item.label,
                    fg,
                    style,
                );
            }
            _ => {}
        }
    }

    layout
}

/// Original geometric RiceBowl emblem (bowl + two grains/steam marks).
fn draw_ricebowl_mark(canvas: &mut [u8], w: u32, h: u32, cx: u32, cy: u32, color: u32) {
    // Bowl rim & body
    let left = cx.saturating_sub(6);
    let top = cy.saturating_sub(1);
    raster::fill_rect(canvas, w, h, left, top, 12, 2, color);
    raster::fill_rect(canvas, w, h, left + 1, top + 2, 10, 2, color);
    raster::fill_rect(canvas, w, h, left + 2, top + 4, 8, 2, color);
    raster::fill_rect(canvas, w, h, left + 4, top + 6, 4, 1, color);
    // Gentle rice mound / steam dots above rim
    raster::fill_rect(canvas, w, h, left + 3, top.saturating_sub(3), 6, 2, color);
    raster::fill_rect(canvas, w, h, left + 5, top.saturating_sub(5), 2, 2, color);
}

fn draw_wifi_glyph(canvas: &mut [u8], w: u32, h: u32, cx: u32, cy: u32, on: bool, color: u32) {
    // Three ascending bars / arcs style + dot
    raster::fill_rect(canvas, w, h, cx.saturating_sub(1), cy + 3, 2, 2, color);
    raster::fill_rect(canvas, w, h, cx.saturating_sub(3), cy, 6, 1, color);
    raster::fill_rect(
        canvas,
        w,
        h,
        cx.saturating_sub(5),
        cy.saturating_sub(3),
        10,
        1,
        color,
    );
    raster::fill_rect(
        canvas,
        w,
        h,
        cx.saturating_sub(6),
        cy.saturating_sub(2),
        2,
        1,
        color,
    );
    raster::fill_rect(canvas, w, h, cx + 4, cy.saturating_sub(2), 2, 1, color);
    if !on {
        for i in 0..9_u32 {
            raster::fill_rect(
                canvas,
                w,
                h,
                cx.saturating_sub(4) + i,
                cy.saturating_sub(4) + i,
                1,
                1,
                color,
            );
        }
    }
}

fn draw_bt_glyph(canvas: &mut [u8], w: u32, h: u32, cx: u32, cy: u32, color: u32) {
    let top = cy.saturating_sub(5);
    raster::fill_rect(canvas, w, h, cx, top, 1, 11, color);
    raster::fill_rect(canvas, w, h, cx + 1, top + 1, 2, 1, color);
    raster::fill_rect(canvas, w, h, cx + 2, top + 2, 1, 2, color);
    raster::fill_rect(canvas, w, h, cx.saturating_sub(2), top + 3, 4, 1, color);
    raster::fill_rect(canvas, w, h, cx.saturating_sub(2), top + 7, 4, 1, color);
    raster::fill_rect(canvas, w, h, cx + 2, top + 7, 1, 2, color);
    raster::fill_rect(canvas, w, h, cx + 1, top + 9, 2, 1, color);
}

fn draw_audio_glyph(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    cx: u32,
    cy: u32,
    level: u16,
    muted: bool,
    color: u32,
) {
    let left = cx.saturating_sub(6);
    raster::fill_rect(canvas, w, h, left, cy.saturating_sub(2), 3, 5, color);
    raster::fill_rect(canvas, w, h, left + 3, cy.saturating_sub(4), 2, 9, color);
    if muted {
        for i in 0..5_u32 {
            raster::fill_rect(
                canvas,
                w,
                h,
                left + 7 + i,
                cy.saturating_sub(2) + i,
                1,
                1,
                color,
            );
            raster::fill_rect(
                canvas,
                w,
                h,
                left + 11 - i,
                cy.saturating_sub(2) + i,
                1,
                1,
                color,
            );
        }
    } else {
        if level > 0 {
            raster::fill_rect(canvas, w, h, left + 7, cy.saturating_sub(2), 1, 5, color);
        }
        if level >= 40 {
            raster::fill_rect(canvas, w, h, left + 9, cy.saturating_sub(3), 1, 7, color);
        }
        if level >= 75 {
            raster::fill_rect(canvas, w, h, left + 11, cy.saturating_sub(4), 1, 9, color);
        }
    }
}

fn draw_battery_glyph(canvas: &mut [u8], w: u32, h: u32, x: u32, y: u32, pct: u8, color: u32) {
    raster::fill_rect(canvas, w, h, x, y, 18, 1, color);
    raster::fill_rect(canvas, w, h, x, y + 9, 18, 1, color);
    raster::fill_rect(canvas, w, h, x, y, 1, 10, color);
    raster::fill_rect(canvas, w, h, x + 17, y, 1, 10, color);
    raster::fill_rect(canvas, w, h, x + 18, y + 3, 2, 4, color);
    let fill_w = (14 * u32::from(pct.min(100))) / 100;
    if fill_w > 0 {
        let fill_color = if pct <= 15 { 0xffd9_382e } else { color };
        raster::fill_rect(canvas, w, h, x + 2, y + 2, fill_w, 6, fill_color);
    }
}

/// Subtle magnifying-glass glyph for Spotlight in the menu bar (M7-1).
fn draw_spotlight_glyph(canvas: &mut [u8], w: u32, h: u32, cx: u32, cy: u32, color: u32) {
    let lx = cx.saturating_sub(5);
    let ly = cy.saturating_sub(5);
    raster::fill_rect(canvas, w, h, lx + 2, ly, 4, 1, color);
    raster::fill_rect(canvas, w, h, lx + 2, ly + 7, 4, 1, color);
    raster::fill_rect(canvas, w, h, lx, ly + 2, 1, 4, color);
    raster::fill_rect(canvas, w, h, lx + 7, ly + 2, 1, 4, color);
    raster::fill_rect(canvas, w, h, lx + 1, ly + 1, 1, 1, color);
    raster::fill_rect(canvas, w, h, lx + 6, ly + 1, 1, 1, color);
    raster::fill_rect(canvas, w, h, lx + 1, ly + 6, 1, 1, color);
    raster::fill_rect(canvas, w, h, lx + 6, ly + 6, 1, 1, color);
    for i in 0..4_u32 {
        raster::fill_rect(canvas, w, h, lx + 7 + i, ly + 7 + i, 2, 1, color);
    }
}

/// Two stacked horizontal pill toggles (Control Center glyph, M4-3).
fn draw_control_center_glyph(canvas: &mut [u8], w: u32, h: u32, cx: u32, cy: u32, color: u32) {
    let x = cx.saturating_sub(6);
    let y1 = cy.saturating_sub(5);
    let y2 = cy + 1;
    // Top pill: knob on right
    raster::fill_rect(canvas, w, h, x, y1, 12, 1, color);
    raster::fill_rect(canvas, w, h, x, y1 + 3, 12, 1, color);
    raster::fill_rect(canvas, w, h, x, y1, 1, 4, color);
    raster::fill_rect(canvas, w, h, x + 8, y1, 4, 4, color);
    // Bottom pill: knob on left
    raster::fill_rect(canvas, w, h, x, y2, 12, 1, color);
    raster::fill_rect(canvas, w, h, x, y2 + 3, 12, 1, color);
    raster::fill_rect(canvas, w, h, x + 11, y2, 1, 4, color);
    raster::fill_rect(canvas, w, h, x, y2, 4, 4, color);
}

// ---- dropdown menus --------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MenuAction {
    AboutComputer,
    SystemSettings,
    ForceQuit,
    Sleep,
    Restart,
    ShutDown,
    LockScreen,
    LogOut,
    AboutApp,
    HideApp,
    HideOthers,
    ShowAll,
    QuitApp,
    NewWindow,
    CloseWindow,
    MinimizeWindow,
    ZoomWindow,
    BringAllToFront,
    FocusWindow(usize),
    InfoOnly,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DropdownRow {
    pub label: String,
    pub shortcut: Option<String>,
    pub action: MenuAction,
    pub enabled: bool,
    pub checked: bool,
    pub separator_before: bool,
}

impl DropdownRow {
    fn item(label: impl Into<String>, action: MenuAction, enabled: bool) -> Self {
        Self {
            label: label.into(),
            shortcut: None,
            action,
            enabled,
            checked: false,
            separator_before: false,
        }
    }

    fn with_sep(mut self) -> Self {
        self.separator_before = true;
        self
    }

    fn with_shortcut(mut self, sc: impl Into<String>) -> Self {
        self.shortcut = Some(sc.into());
        self
    }

    fn with_checked(mut self, checked: bool) -> Self {
        self.checked = checked;
        self
    }
}

/// Active-app context for building App / File / Window dropdowns.
#[derive(Debug, Clone)]
pub struct ActiveAppContext {
    pub display_name: String,
    pub app_id: String,
    pub desktop_path: Option<PathBuf>,
    pub has_focused_window: bool,
    pub focused_maximized: bool,
    pub app_window_count: usize,
    pub app_visible_count: usize,
    pub other_visible_count: usize,
    pub any_minimized: bool,
    pub has_new_window_action: bool,
    pub app_windows: Vec<(usize, String, bool)>, // (toplevel index, title, active)
}

pub fn build_ricebowl_menu(username: &str, logout_available: bool) -> Vec<DropdownRow> {
    let user = if username.is_empty() {
        "user"
    } else {
        username
    };
    vec![
        DropdownRow::item(t("About This Computer"), MenuAction::AboutComputer, true),
        DropdownRow::item(t("System Settings..."), MenuAction::SystemSettings, true).with_sep(),
        DropdownRow::item(t("Force Quit..."), MenuAction::ForceQuit, true).with_sep(),
        DropdownRow::item(t("Sleep"), MenuAction::Sleep, true).with_sep(),
        DropdownRow::item(t("Restart..."), MenuAction::Restart, true),
        DropdownRow::item(t("Shut Down..."), MenuAction::ShutDown, true),
        DropdownRow::item(t("Lock Screen"), MenuAction::LockScreen, true).with_sep(),
        DropdownRow::item(
            tf("Log Out {}...", &[&user]),
            MenuAction::LogOut,
            logout_available,
        ),
    ]
}

pub fn build_app_menu(ctx: &ActiveAppContext) -> Vec<DropdownRow> {
    vec![
        DropdownRow::item(
            tf("About {}", &[&ctx.display_name]),
            MenuAction::AboutApp,
            true,
        ),
        DropdownRow::item(
            tf("Hide {}", &[&ctx.display_name]),
            MenuAction::HideApp,
            ctx.app_visible_count > 0,
        )
        .with_sep(),
        DropdownRow::item(
            t("Hide Others"),
            MenuAction::HideOthers,
            ctx.other_visible_count > 0 && ctx.has_focused_window,
        ),
        DropdownRow::item(t("Show All"), MenuAction::ShowAll, ctx.any_minimized),
        DropdownRow::item(
            tf("Quit {}", &[&ctx.display_name]),
            MenuAction::QuitApp,
            ctx.app_window_count > 0,
        )
        .with_sep(),
    ]
}

pub fn build_file_menu(ctx: &ActiveAppContext) -> Vec<DropdownRow> {
    vec![
        DropdownRow::item(
            t("New Window"),
            MenuAction::NewWindow,
            ctx.has_new_window_action,
        ),
        DropdownRow::item(
            t("Close Window"),
            MenuAction::CloseWindow,
            ctx.has_focused_window,
        ),
    ]
}

pub fn build_window_menu(ctx: &ActiveAppContext) -> Vec<DropdownRow> {
    let mut rows = vec![
        DropdownRow::item(
            t("Minimize"),
            MenuAction::MinimizeWindow,
            ctx.has_focused_window,
        ),
        DropdownRow::item(t("Zoom"), MenuAction::ZoomWindow, ctx.has_focused_window),
        // SnapToEdge is a labwc compositor action (M5 binds Super+Alt+Left/Right);
        // keep these rows honestly disabled here rather than faking a no-op click.
        DropdownRow::item(
            t("Tile Window to Left of Screen"),
            MenuAction::InfoOnly,
            false,
        )
        .with_sep()
        .with_shortcut(t("Super+Alt+Left")),
        DropdownRow::item(
            t("Tile Window to Right of Screen"),
            MenuAction::InfoOnly,
            false,
        )
        .with_shortcut(t("Super+Alt+Right")),
        DropdownRow::item(
            t("Bring All to Front"),
            MenuAction::BringAllToFront,
            ctx.app_window_count > 0,
        )
        .with_sep(),
    ];
    for (i, (win_idx, title, active)) in ctx.app_windows.iter().take(10).enumerate() {
        let label = if title.is_empty() {
            ctx.display_name.clone()
        } else {
            title.clone()
        };
        let mut row =
            DropdownRow::item(label, MenuAction::FocusWindow(*win_idx), true).with_checked(*active);
        if i == 0 {
            row = row.with_sep();
        }
        rows.push(row);
    }
    rows
}

pub fn dropdown_height(rows: &[DropdownRow]) -> u32 {
    let mut h = DROPDOWN_PAD_Y * 2;
    for row in rows {
        if row.separator_before {
            h += DROPDOWN_SEP_H;
        }
        h += DROPDOWN_ROW_H;
    }
    h.max(DROPDOWN_ROW_H + DROPDOWN_PAD_Y * 2)
}

pub fn dropdown_hit(rows: &[DropdownRow], x: f64, y: f64) -> Option<usize> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || x >= f64::from(DROPDOWN_WIDTH) || y < 0.0 {
        return None;
    }
    let py = y as u32;
    let mut top = DROPDOWN_PAD_Y;
    for (idx, row) in rows.iter().enumerate() {
        if row.separator_before {
            top += DROPDOWN_SEP_H;
        }
        if py >= top && py < top + DROPDOWN_ROW_H {
            return Some(idx);
        }
        top += DROPDOWN_ROW_H;
    }
    None
}

pub fn next_enabled_row(
    rows: &[DropdownRow],
    current: Option<usize>,
    delta: isize,
) -> Option<usize> {
    if rows.is_empty() || !rows.iter().any(|r| r.enabled) {
        return None;
    }
    let len = rows.len() as isize;
    let start = match current {
        Some(i) => i as isize,
        None => {
            if delta >= 0 {
                -1
            } else {
                0
            }
        }
    };
    for step in 1..=len {
        let cand = (start + delta * step).rem_euclid(len) as usize;
        if rows[cand].enabled {
            return Some(cand);
        }
    }
    None
}

pub fn paint_dropdown(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    rows: &[DropdownRow],
    selected: Option<usize>,
    style: &PanelStyle,
) {
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) =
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
            });
    let muted = menu_chrome::blend(ink, surface, if is_dark { 125 } else { 145 });
    let divider = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 32)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 26)
    };
    canvas.fill(0);
    raster::fill_rounded_rect(canvas, width, height, 0, 0, width, height, 10, border);
    raster::fill_rounded_rect(
        canvas,
        width,
        height,
        1,
        1,
        width.saturating_sub(2),
        height.saturating_sub(2),
        9,
        surface,
    );

    let mut y = DROPDOWN_PAD_Y;
    for (idx, row) in rows.iter().enumerate() {
        if row.separator_before {
            raster::fill_rect(
                canvas,
                width,
                height,
                12,
                y + DROPDOWN_SEP_H / 2,
                width.saturating_sub(24),
                1,
                divider,
            );
            y += DROPDOWN_SEP_H;
        }
        let hl = selected == Some(idx) && row.enabled;
        if hl {
            raster::fill_rounded_rect(
                canvas,
                width,
                height,
                6,
                y,
                width.saturating_sub(12),
                DROPDOWN_ROW_H,
                6,
                accent,
            );
        }
        let fg = if hl {
            0xffff_ffff
        } else if row.enabled {
            ink
        } else {
            muted
        };
        if row.checked {
            // Small crisp checkmark in left gutter
            raster::fill_rect(canvas, width, height, 12, y + 11, 2, 3, fg);
            raster::fill_rect(canvas, width, height, 14, y + 13, 2, 2, fg);
            for i in 0..4_u32 {
                raster::fill_rect(canvas, width, height, 15 + i, y + 12 - i, 1, 2, fg);
            }
        }
        let sc_w = row
            .shortcut
            .as_deref()
            .map_or(0, |sc| rice_text_width(sc, style).saturating_add(12));
        let max_label_w = width.saturating_sub(36 + sc_w);
        let text = fit_text(&row.label, max_label_w, style);
        draw_rice_text(
            canvas,
            width,
            height,
            24,
            y + (DROPDOWN_ROW_H.saturating_sub(11)) / 2,
            &text,
            fg,
            style,
        );
        if let Some(sc) = row.shortcut.as_deref() {
            let sw = rice_text_width(sc, style);
            draw_rice_text(
                canvas,
                width,
                height,
                width.saturating_sub(14 + sw),
                y + (DROPDOWN_ROW_H.saturating_sub(11)) / 2,
                sc,
                if hl { 0xffff_ffff } else { muted },
                style,
            );
        }
        y += DROPDOWN_ROW_H;
    }
}

// ---- Meridian modals: About This Computer, About <app>, Force Quit --------

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AboutComputerInfo {
    pub hostname: String,
    pub distro: String,
    pub kernel: String,
    pub cpu: String,
    pub memory: String,
    pub display: String,
}

impl AboutComputerInfo {
    /// Collect real hardware/OS facts from `/proc` and `/etc/os-release`
    /// without invoking a shell or fabricating values.
    pub fn read(display_size: (u32, u32)) -> Self {
        let hostname = read_trimmed("/proc/sys/kernel/hostname")
            .or_else(|| read_trimmed("/etc/hostname"))
            .unwrap_or_else(|| t("Unknown").to_owned());
        let distro = fs::read_to_string("/etc/os-release")
            .ok()
            .and_then(|s| parse_os_release(&s))
            .unwrap_or_else(|| t("Unknown").to_owned());
        let kernel =
            read_trimmed("/proc/sys/kernel/osrelease").unwrap_or_else(|| t("Unknown").to_owned());
        let cpu = fs::read_to_string("/proc/cpuinfo")
            .ok()
            .and_then(|s| parse_cpu_model(&s))
            .unwrap_or_else(|| t("Unknown").to_owned());
        let memory = fs::read_to_string("/proc/meminfo")
            .ok()
            .and_then(|s| parse_mem_total(&s))
            .unwrap_or_else(|| t("Unknown").to_owned());
        let display = if display_size.0 > 0 && display_size.1 > 0 {
            format!("{} x {}", display_size.0, display_size.1)
        } else {
            t("Unknown").to_owned()
        };
        Self {
            hostname,
            distro,
            kernel,
            cpu,
            memory,
            display,
        }
    }
}

fn read_trimmed(path: &str) -> Option<String> {
    fs::read_to_string(path)
        .ok()
        .map(|s| s.trim().to_owned())
        .filter(|s| !s.is_empty())
}

pub fn parse_os_release(content: &str) -> Option<String> {
    for key in ["PRETTY_NAME=", "NAME="] {
        for line in content.lines() {
            if let Some(rest) = line.trim().strip_prefix(key) {
                let unquoted = rest.trim().trim_matches('"').trim_matches('\'').trim();
                if !unquoted.is_empty() {
                    return Some(unquoted.to_owned());
                }
            }
        }
    }
    None
}

pub fn parse_cpu_model(content: &str) -> Option<String> {
    for line in content.lines() {
        if let Some((k, v)) = line.split_once(':') {
            let key = k.trim();
            if key == "model name"
                || key.eq_ignore_ascii_case("hardware")
                || key.eq_ignore_ascii_case("model")
            {
                let val = v.trim();
                if !val.is_empty() {
                    return Some(val.to_owned());
                }
            }
        }
    }
    None
}

pub fn parse_mem_total(content: &str) -> Option<String> {
    for line in content.lines() {
        if let Some((k, rest)) = line.split_once(':') {
            if k.trim().eq_ignore_ascii_case("memtotal") {
                let kb: u64 = rest.split_whitespace().next()?.parse().ok()?;
                let mib = kb / 1024;
                if mib >= 1024 {
                    let gib_tenths = (mib * 10 + 512) / 1024;
                    return Some(format!("{}.{} GiB", gib_tenths / 10, gib_tenths % 10));
                }
                return Some(format!("{mib} MiB"));
            }
        }
    }
    None
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ForceQuitEntry {
    pub app_id: String,
    pub display_name: String,
    pub window_count: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MeridianModal {
    AboutComputer(AboutComputerInfo),
    AboutApp {
        name: String,
        comment: Option<String>,
        app_id: String,
    },
    ForceQuit {
        apps: Vec<ForceQuitEntry>,
        selected: usize,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ModalHit {
    Close,
    Row(usize),
    ForceQuitButton,
}

impl MeridianModal {
    pub fn size(&self) -> (u32, u32) {
        match self {
            Self::AboutComputer(_) => (380, 256),
            Self::AboutApp { .. } => (340, 176),
            Self::ForceQuit { .. } => (380, 286),
        }
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<ModalHit> {
        let (w, h) = self.size();
        if !x.is_finite()
            || !y.is_finite()
            || x < 0.0
            || y < 0.0
            || x >= f64::from(w)
            || y >= f64::from(h)
        {
            return None;
        }
        let (px, py) = (x as u32, y as u32);
        // Close button top-right
        if px >= w - 30 && px < w - 10 && (10..30).contains(&py) {
            return Some(ModalHit::Close);
        }
        match self {
            Self::AboutComputer(_) | Self::AboutApp { .. } => {
                // Bottom-right Close / OK pill
                if px >= w - 94 && px < w - 16 && py >= h - 42 && py < h - 14 {
                    return Some(ModalHit::Close);
                }
            }
            Self::ForceQuit { apps, .. } => {
                // List rows start at y=68, height 26, max 6 visible
                if px >= 16 && px < w - 16 && (68..68 + 6 * 26).contains(&py) {
                    let row = ((py - 68) / 26) as usize;
                    if row < apps.len() {
                        return Some(ModalHit::Row(row));
                    }
                }
                // Force Quit primary button bottom-right
                if px >= w - 132 && px < w - 16 && py >= h - 42 && py < h - 14 && !apps.is_empty() {
                    return Some(ModalHit::ForceQuitButton);
                }
                // Cancel button left of it
                if px >= w - 220 && px < w - 140 && py >= h - 42 && py < h - 14 {
                    return Some(ModalHit::Close);
                }
            }
        }
        None
    }
}

pub fn paint_modal(canvas: &mut [u8], modal: &MeridianModal, style: &PanelStyle) {
    let (w, h) = modal.size();
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) =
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
            });
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 130 });
    let pill = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 26)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 18)
    };
    let divider = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 32)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 26)
    };

    canvas.fill(0);
    raster::fill_rounded_rect(canvas, w, h, 0, 0, w, h, 14, border);
    raster::fill_rounded_rect(canvas, w, h, 1, 1, w - 2, h - 2, 13, surface);

    // Top-right close dot
    raster::fill_rounded_rect(canvas, w, h, w - 28, 12, 16, 16, 8, pill);
    for i in 0..5_u32 {
        raster::fill_rect(canvas, w, h, w - 23 + i, 17 + i, 2, 1, muted);
        raster::fill_rect(canvas, w, h, w - 19 - i, 17 + i, 2, 1, muted);
    }

    match modal {
        MeridianModal::AboutComputer(info) => {
            draw_rice_text(canvas, w, h, 20, 16, t("About This Computer"), ink, style);
            raster::fill_rect(canvas, w, h, 16, 38, w - 32, 1, divider);
            let rows = [
                (t("Hostname"), info.hostname.as_str()),
                (t("Operating System"), info.distro.as_str()),
                (t("Kernel"), info.kernel.as_str()),
                (t("Processor"), info.cpu.as_str()),
                (t("Memory"), info.memory.as_str()),
                (t("Display"), info.display.as_str()),
            ];
            for (idx, (label, val)) in rows.iter().enumerate() {
                let y = 52 + idx as u32 * 24;
                draw_rice_text(canvas, w, h, 20, y, label, muted, style);
                let fitted = fit_text(val, w.saturating_sub(156), style);
                draw_rice_text(canvas, w, h, 140, y, &fitted, ink, style);
            }
            // Close button
            raster::fill_rounded_rect(canvas, w, h, w - 94, h - 42, 78, 28, 7, accent);
            let lbl = t("Close");
            let lw = rice_text_width(lbl, style);
            draw_rice_text(
                canvas,
                w,
                h,
                w - 94 + (78_u32.saturating_sub(lw)) / 2,
                h - 34,
                lbl,
                0xffff_ffff,
                style,
            );
        }
        MeridianModal::AboutApp {
            name,
            comment,
            app_id,
        } => {
            let title = tf("About {}", &[name]);
            draw_rice_text(
                canvas,
                w,
                h,
                20,
                16,
                &fit_text(&title, w - 60, style),
                ink,
                style,
            );
            raster::fill_rect(canvas, w, h, 16, 38, w - 32, 1, divider);
            let body = comment
                .as_deref()
                .unwrap_or_else(|| t("No description available."));
            for (i, line) in wrap_rice_text(body, w - 40, 3, style).iter().enumerate() {
                draw_rice_text(canvas, w, h, 20, 52 + i as u32 * 16, line, ink, style);
            }
            if !app_id.is_empty() {
                draw_rice_text(
                    canvas,
                    w,
                    h,
                    20,
                    108,
                    &fit_text(app_id, w - 40, style),
                    muted,
                    style,
                );
            }
            raster::fill_rounded_rect(canvas, w, h, w - 94, h - 42, 78, 28, 7, accent);
            let lbl = t("Close");
            let lw = rice_text_width(lbl, style);
            draw_rice_text(
                canvas,
                w,
                h,
                w - 94 + (78_u32.saturating_sub(lw)) / 2,
                h - 34,
                lbl,
                0xffff_ffff,
                style,
            );
        }
        MeridianModal::ForceQuit { apps, selected } => {
            draw_rice_text(
                canvas,
                w,
                h,
                20,
                16,
                t("Force Quit Applications"),
                ink,
                style,
            );
            raster::fill_rect(canvas, w, h, 16, 38, w - 32, 1, divider);
            draw_rice_text(
                canvas,
                w,
                h,
                20,
                46,
                &fit_text(
                    t("Select an application to close its windows."),
                    w - 40,
                    style,
                ),
                muted,
                style,
            );
            raster::fill_rounded_rect(canvas, w, h, 16, 66, w - 32, 6 * 26 + 4, 8, pill);
            if apps.is_empty() {
                draw_rice_text(
                    canvas,
                    w,
                    h,
                    28,
                    128,
                    t("No running applications."),
                    muted,
                    style,
                );
            } else {
                for (i, entry) in apps.iter().take(6).enumerate() {
                    let ry = 68 + i as u32 * 26;
                    let is_sel = *selected == i;
                    if is_sel {
                        raster::fill_rounded_rect(canvas, w, h, 20, ry + 1, w - 40, 24, 6, accent);
                    }
                    let row_fg = if is_sel { 0xffff_ffff } else { ink };
                    let count_str = if entry.window_count == 1 {
                        String::new()
                    } else {
                        tf("{} windows", &[&entry.window_count])
                    };
                    let cw = rice_text_width(&count_str, style);
                    let name = fit_text(&entry.display_name, w.saturating_sub(68 + cw), style);
                    draw_rice_text(canvas, w, h, 28, ry + 7, &name, row_fg, style);
                    if !count_str.is_empty() {
                        draw_rice_text(
                            canvas,
                            w,
                            h,
                            w.saturating_sub(28 + cw),
                            ry + 7,
                            &count_str,
                            if is_sel { 0xffff_ffff } else { muted },
                            style,
                        );
                    }
                }
            }
            // Cancel button
            raster::fill_rounded_rect(canvas, w, h, w - 220, h - 42, 80, 28, 7, pill);
            let cancel = t("Cancel");
            let cw = rice_text_width(cancel, style);
            draw_rice_text(
                canvas,
                w,
                h,
                w - 220 + (80_u32.saturating_sub(cw)) / 2,
                h - 34,
                cancel,
                ink,
                style,
            );
            // Force Quit button
            let fq_bg = if apps.is_empty() { pill } else { 0xffd9_382e };
            let fq_fg = if apps.is_empty() { muted } else { 0xffff_ffff };
            raster::fill_rounded_rect(canvas, w, h, w - 132, h - 42, 116, 28, 7, fq_bg);
            let fq = t("Force Quit");
            let fw = rice_text_width(fq, style);
            draw_rice_text(
                canvas,
                w,
                h,
                w - 132 + (116_u32.saturating_sub(fw)) / 2,
                h - 34,
                fq,
                fq_fg,
                style,
            );
        }
    }
}

/// Resolve a toplevel's app_id to its installed desktop display name + path.
pub fn resolve_active_app(
    app_id: Option<&str>,
    apps: &[installed_apps::App],
) -> (String, Option<PathBuf>) {
    let Some(app_id) = app_id.filter(|s| !s.is_empty()) else {
        return (t("Files").to_owned(), None);
    };
    if let Some(app) = installed_apps::app_for_app_id(apps, app_id) {
        return (app.name.clone(), Some(app.path.clone()));
    }
    let clean = app_id
        .rsplit('.')
        .next()
        .unwrap_or(app_id)
        .trim_end_matches(".desktop");
    let mut chars = clean.chars();
    let titled = match chars.next() {
        Some(first) => format!("{}{}", first.to_uppercase(), chars.as_str()),
        None => t("Files").to_owned(),
    };
    (titled, None)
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

/// Read the current session username from `$USER` / `getpwuid` without shell.
pub fn current_username() -> String {
    std::env::var("USER")
        .ok()
        .filter(|s| !s.is_empty() && !s.chars().any(char::is_control))
        .unwrap_or_else(|| "user".into())
}

pub fn session_language() -> Language {
    ui_language::session()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe;
    use chrono::TimeZone;

    fn meridian_style() -> PanelStyle {
        recipe::load("meridian").expect("meridian recipe")
    }

    #[test]
    fn clock_formats_english_and_german_12h_and_24h() {
        let dt = Local.with_ymd_and_hms(2026, 12, 8, 14, 5, 0).unwrap();
        assert_eq!(
            format_clock(dt, ClockFormat::Hour24, Language::English),
            "Tue 8 Dec 14:05"
        );
        assert_eq!(
            format_clock(dt, ClockFormat::Hour12, Language::English),
            "Tue 8 Dec 2:05 PM"
        );
        assert_eq!(
            format_clock(dt, ClockFormat::Hour24, Language::German),
            "Di 8. Dez 14:05"
        );
        assert_eq!(
            format_clock(dt, ClockFormat::Hour12, Language::German),
            "Di 8. Dez 2:05 PM"
        );
    }

    #[test]
    fn narrow_menubar_drops_window_and_file_before_status_items() {
        let style = meridian_style();
        let status = SystemStatus::default();
        let power = PowerStatus::Battery {
            percent: 82,
            charging: false,
        };
        let snap = MenubarSnapshot {
            active_app_name: "Terminal",
            clock: "Tue 8 Dec 14:05",
            status: &status,
            power: &power,
            keyboard_code: Some("DE"),
            maximized_touching: false,
            open_menu: None,
            focused_menu: None,
            hovered: None,
        };
        let wide = compute_layout(1024, &style, &snap);
        assert_eq!(wide.visible_menus(), MenuKind::ALL);
        let narrow = compute_layout(340, &style, &snap);
        assert!(narrow.visible_menus().len() < 4);
        assert!(narrow
            .right
            .iter()
            .any(|r| r.hit == MenubarHit::Right(RightItem::Clock)));
    }

    #[test]
    fn translucency_over_desktop_and_opaque_when_maximized() {
        let style = meridian_style();
        let (bg_translucent, _, _, _, _) = bar_colors(&style, false);
        let (bg_opaque, _, _, _, _) = bar_colors(&style, true);
        assert!((bg_translucent >> 24) < 0xff);
        assert_eq!(bg_opaque >> 24, 0xff);
    }

    #[test]
    fn menus_disable_window_actions_on_empty_desktop() {
        let ctx = ActiveAppContext {
            display_name: "Files".into(),
            app_id: String::new(),
            desktop_path: None,
            has_focused_window: false,
            focused_maximized: false,
            app_window_count: 0,
            app_visible_count: 0,
            other_visible_count: 0,
            any_minimized: false,
            has_new_window_action: false,
            app_windows: Vec::new(),
        };
        let app_rows = build_app_menu(&ctx);
        assert!(app_rows[0].enabled); // About Files
        assert!(!app_rows[1].enabled); // Hide Files
        assert!(!app_rows[4].enabled); // Quit Files

        let file_rows = build_file_menu(&ctx);
        assert!(!file_rows[0].enabled); // New Window
        assert!(!file_rows[1].enabled); // Close Window

        let win_rows = build_window_menu(&ctx);
        assert!(!win_rows[0].enabled); // Minimize
        assert!(!win_rows[1].enabled); // Zoom
    }

    #[test]
    fn parsers_extract_real_os_cpu_and_memory() {
        assert_eq!(
            parse_os_release("NAME=\"Ubuntu\"\nPRETTY_NAME=\"Linux Mint 22.1\"\n").as_deref(),
            Some("Linux Mint 22.1")
        );
        assert_eq!(
            parse_cpu_model("processor\t: 0\nmodel name\t: Intel(R) Core(TM) i7\n").as_deref(),
            Some("Intel(R) Core(TM) i7")
        );
        assert_eq!(
            parse_mem_total("MemTotal:       16384000 kB\n").as_deref(),
            Some("15.6 GiB")
        );
        let real = AboutComputerInfo::read((1920, 1080));
        assert_eq!(real.display, "1920 x 1080");
        assert!(!real.kernel.is_empty());
    }

    #[test]
    fn dropdown_and_modals_paint_and_hit_test_cleanly() {
        let style = meridian_style();
        let rows = build_ricebowl_menu("simon", true);
        let h = dropdown_height(&rows);
        let mut canvas = vec![0_u8; (DROPDOWN_WIDTH * h * 4) as usize];
        paint_dropdown(&mut canvas, DROPDOWN_WIDTH, h, &rows, Some(0), &style);
        assert!(canvas.iter().any(|&b| b != 0));
        assert_eq!(
            dropdown_hit(&rows, 50.0, f64::from(DROPDOWN_PAD_Y + 4)),
            Some(0)
        );

        let modal = MeridianModal::AboutComputer(AboutComputerInfo::read((1024, 768)));
        let (mw, mh) = modal.size();
        let mut mcanvas = vec![0_u8; (mw * mh * 4) as usize];
        paint_modal(&mut mcanvas, &modal, &style);
        assert!(mcanvas.iter().any(|&b| b != 0));
        assert_eq!(
            modal.hit(f64::from(mw - 40), f64::from(mh - 24)),
            Some(ModalHit::Close)
        );
    }
}
