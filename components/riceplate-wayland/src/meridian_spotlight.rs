//! Meridian Phase M7-1 (Spotlight) and M7-2 (Launchpad).
//!
//! - Spotlight: centered floating rounded matte search sheet (`Super+Space` and
//!   menu bar magnifying-glass glyph). Searches installed apps (including
//!   Flatpak symlinks & multi-word names via `installed_apps::App::match_score`),
//!   Meridian settings pages, recent documents (`recent_documents::load()`), and
//!   a bounded recursive-descent arithmetic evaluator (never `eval`, never a shell).
//! - Launchpad: full-screen paged app grid over dimmed matte wallpaper (`F4`,
//!   dock tile, Hot Corner) with search field, keyboard and mouse-wheel paging,
//!   and page indicator dots. Shares the exact same `installed_apps::App` list.

use std::path::PathBuf;

use crate::{
    app_icons, installed_apps, menu_chrome, raster, recent_documents,
    recipe::{ColorScheme, PanelStyle},
    text_render::{draw_rice_text, rice_text_width},
    ui_language::{self, t},
};

pub const SPOTLIGHT_WIDTH: u32 = 560;

/// Responsive Spotlight width for narrow outputs (clamped to `[320, SPOTLIGHT_WIDTH]`).
pub fn spotlight_width_for_screen(screen_w: u32) -> u32 {
    screen_w.saturating_sub(48).clamp(320, SPOTLIGHT_WIDTH)
}
pub const SPOTLIGHT_HEADER_H: u32 = 56;
pub const SPOTLIGHT_ROW_H: u32 = 38;
const SPOTLIGHT_FOOTER_H: u32 = 28;
const MAX_SPOTLIGHT_RESULTS: usize = 8;
pub const SPOTLIGHT_SURFACE_HEIGHT: u32 =
    SPOTLIGHT_HEADER_H + MAX_SPOTLIGHT_RESULTS as u32 * SPOTLIGHT_ROW_H + SPOTLIGHT_FOOTER_H + 10;
const MAX_QUERY_CHARS: usize = 64;

// ---- Bounded recursive-descent arithmetic parser (never eval/shell) --------

const MAX_EXPR_BYTES: usize = 64;
const MAX_EXPR_DEPTH: usize = 16;

struct ExprParser<'a> {
    bytes: &'a [u8],
    pos: usize,
    saw_operator: bool,
}

impl<'a> ExprParser<'a> {
    fn new(input: &'a str) -> Self {
        Self {
            bytes: input.as_bytes(),
            pos: 0,
            saw_operator: false,
        }
    }

    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() && self.bytes[self.pos].is_ascii_whitespace() {
            self.pos += 1;
        }
    }

    fn peek(&mut self) -> Option<u8> {
        self.skip_ws();
        self.bytes.get(self.pos).copied()
    }

    fn parse_add(&mut self, depth: usize) -> Option<f64> {
        if depth > MAX_EXPR_DEPTH {
            return None;
        }
        let mut lhs = self.parse_mul(depth + 1)?;
        while let Some(op @ (b'+' | b'-')) = self.peek() {
            self.pos += 1;
            self.saw_operator = true;
            let rhs = self.parse_mul(depth + 1)?;
            lhs = if op == b'+' { lhs + rhs } else { lhs - rhs };
            if !lhs.is_finite() {
                return None;
            }
        }
        Some(lhs)
    }

    fn parse_mul(&mut self, depth: usize) -> Option<f64> {
        if depth > MAX_EXPR_DEPTH {
            return None;
        }
        let mut lhs = self.parse_unary(depth + 1)?;
        while let Some(op @ (b'*' | b'/' | b'x' | b'X')) = self.peek() {
            self.pos += 1;
            self.saw_operator = true;
            let rhs = self.parse_unary(depth + 1)?;
            lhs = if op == b'/' {
                if rhs == 0.0 {
                    return None;
                }
                lhs / rhs
            } else {
                lhs * rhs
            };
            if !lhs.is_finite() {
                return None;
            }
        }
        Some(lhs)
    }

    fn parse_unary(&mut self, depth: usize) -> Option<f64> {
        if depth > MAX_EXPR_DEPTH {
            return None;
        }
        match self.peek()? {
            b'+' => {
                self.pos += 1;
                self.parse_unary(depth + 1)
            }
            b'-' => {
                self.pos += 1;
                self.saw_operator = true;
                let v = self.parse_unary(depth + 1)?;
                Some(-v)
            }
            _ => self.parse_primary(depth + 1),
        }
    }

    fn parse_primary(&mut self, depth: usize) -> Option<f64> {
        if depth > MAX_EXPR_DEPTH {
            return None;
        }
        if self.peek()? == b'(' {
            self.pos += 1;
            let val = self.parse_add(depth + 1)?;
            if self.peek()? != b')' {
                return None;
            }
            self.pos += 1;
            return Some(val);
        }
        self.skip_ws();
        let start = self.pos;
        let mut dots = 0;
        let mut digits = 0;
        while self.pos < self.bytes.len() {
            match self.bytes[self.pos] {
                b'0'..=b'9' => {
                    digits += 1;
                    self.pos += 1;
                }
                b'.' if dots == 0 => {
                    dots += 1;
                    self.pos += 1;
                }
                _ => break,
            }
        }
        if digits == 0 {
            return None;
        }
        let slice = std::str::from_utf8(&self.bytes[start..self.pos]).ok()?;
        let num: f64 = slice.parse().ok()?;
        num.is_finite().then_some(num)
    }
}

/// Evaluate a simple arithmetic expression (`+`, `-`, `*`, `/`, parentheses).
/// Returns `None` for bare numbers without an operator, division by zero,
/// invalid syntax, or inputs exceeding `MAX_EXPR_BYTES`.
pub fn evaluate_math(input: &str) -> Option<String> {
    let trimmed = input.trim();
    if trimmed.is_empty() || trimmed.len() > MAX_EXPR_BYTES {
        return None;
    }
    let mut parser = ExprParser::new(trimmed);
    let value = parser.parse_add(0)?;
    parser.skip_ws();
    if parser.pos != parser.bytes.len() || !parser.saw_operator || !value.is_finite() {
        return None;
    }
    let rounded = (value * 1_000_000.0).round() / 1_000_000.0;
    let normalized = if rounded == -0.0 { 0.0 } else { rounded };
    if (normalized.fract()).abs() < 1e-9 && normalized.abs() < 1e15 {
        Some(format!("{}", normalized as i64))
    } else {
        let s = format!("{normalized:.6}");
        Some(s.trim_end_matches('0').trim_end_matches('.').to_owned())
    }
}

// ---- Spotlight (M7-1) ------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SpotlightKind {
    Calculator {
        expr: String,
        result: String,
    },
    App {
        action: String,
        app_id: String,
        path: PathBuf,
    },
    Setting {
        page: &'static str,
    },
    RecentDoc {
        uri: String,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SpotlightItem {
    pub title: String,
    pub subtitle: String,
    pub kind: SpotlightKind,
}

/// Real `ricebowl de settings --page <id>` targets surfaced by Spotlight.
const SETTINGS_PAGES: &[(&str, &str, &str)] = &[
    (
        "home",
        "System Settings",
        "settings preferences systemeinstellungen einstellungen control panel show all",
    ),
    ("wifi", "Wi-Fi", "wlan wireless ssid internet"),
    ("network", "Network", "ethernet vpn internet netzwerk"),
    ("bluetooth", "Bluetooth", "bt wireless devices headset"),
    (
        "notifications",
        "Notifications",
        "banners alerts benachrichtigungen",
    ),
    ("sound", "Sound", "volume speaker mic audio ton lautstaerke"),
    ("focus", "Focus", "do not disturb dnd fokus"),
    (
        "displays",
        "Display",
        "monitor screen resolution scale accessibility bildschirm anzeige barrierefreiheit",
    ),
    (
        "wallpaper",
        "Desktop & Screen Saver",
        "wallpaper background appearance theme dark light mode hintergrund erscheinungsbild",
    ),
    (
        "dock",
        "Dock & Menu Bar",
        "dock menu bar taskbar hot corners menueleiste",
    ),
    (
        "battery",
        "Battery",
        "power sleep suspend energy akku energie",
    ),
    ("lockscreen", "Lock Screen", "lock security sperren"),
    ("users", "Users & Groups", "account password benutzer"),
    (
        "fingerprint",
        "Fingerprint",
        "touch id reader fingerabdruck",
    ),
    (
        "input",
        "Input",
        "eingabe tastatur maus keyboard mouse touchpad controller",
    ),
    ("keyboard", "Keyboard", "layout key repeat tastatur"),
    ("mouse", "Mouse", "pointer scrolling maus zeiger"),
    ("touchpad", "Touchpad", "trackpad tap gestures gesten"),
    (
        "controller",
        "Controller",
        "gamecontroller gamepad joystick xbox playstation nintendo",
    ),
    (
        "touch",
        "Touchscreen",
        "touch rotation stylus beruehrung drehung stift",
    ),
    (
        "keybinds",
        "Keyboard shortcuts",
        "hotkeys tastenkombinationen kuerzel",
    ),
    ("printers", "Printers", "cups print drucker"),
    (
        "region",
        "Language & Region",
        "locale german english romanian sprache",
    ),
    ("timezone", "Date & Time", "clock calendar uhr datum zeit"),
    (
        "about",
        "General · About",
        "version hardware updates upgrade software aktualisierungen ueber",
    ),
];

#[derive(Debug, Clone)]
pub struct SpotlightState {
    pub query: String,
    pub results: Vec<SpotlightItem>,
    pub selected: usize,
    pub hovered: Option<usize>,
    /// Settings pages to find, and how many documents show without a query.
    pages: &'static [(&'static str, &'static str, &'static str)],
    home_documents: usize,
    /// Windows 10: how many leading apps were really used; `None` elsewhere.
    pub used_apps: Option<usize>,
}

impl SpotlightState {
    pub fn new(apps: &[installed_apps::App], recents: &[recent_documents::Document]) -> Self {
        let mut st = Self {
            query: String::new(),
            results: Vec::new(),
            selected: 0,
            hovered: None,
            pages: SETTINGS_PAGES,
            home_documents: 0,
            used_apps: None,
        };
        st.rebuild(apps, recents);
        st
    }

    /// The same list with the pages of the Win10 settings and recent documents.
    /// The first `used` apps come from the launch history, best first.
    pub fn for_win10(
        apps: &[installed_apps::App],
        used: usize,
        recents: &[recent_documents::Document],
    ) -> Self {
        let mut st = Self::new(&[], &[]);
        st.pages = crate::win10_search::PAGES;
        st.home_documents = 7;
        st.used_apps = Some(used);
        st.rebuild(apps, recents);
        st
    }

    pub fn push_char(
        &mut self,
        ch: char,
        apps: &[installed_apps::App],
        recents: &[recent_documents::Document],
    ) {
        if ch.is_control() || self.query.chars().count() >= MAX_QUERY_CHARS {
            return;
        }
        self.query.push(ch);
        self.rebuild(apps, recents);
    }

    pub fn backspace(
        &mut self,
        apps: &[installed_apps::App],
        recents: &[recent_documents::Document],
    ) {
        if self.query.pop().is_some() {
            self.rebuild(apps, recents);
        }
    }

    pub fn step(&mut self, delta: isize) {
        if self.results.is_empty() {
            self.selected = 0;
            return;
        }
        let len = self.results.len() as isize;
        self.selected = (self.selected as isize + delta).rem_euclid(len) as usize;
        self.hovered = None;
    }

    /// Home / End: first or last result.
    pub fn select_edge(&mut self, last: bool) {
        self.selected = if last {
            self.results.len().saturating_sub(1)
        } else {
            0
        };
        self.hovered = None;
    }

    pub fn rebuild(
        &mut self,
        apps: &[installed_apps::App],
        recents: &[recent_documents::Document],
    ) {
        self.results.clear();
        let trimmed = self.query.trim();
        if trimmed.is_empty() {
            // Show top installed apps when query is empty so Spotlight feels alive immediately.
            // A history, however short, is not padded with apps nobody opened.
            let shown = match self.used_apps {
                Some(used) if used > 0 => used.min(crate::win10_search::TOP_APPS),
                _ => crate::win10_search::TOP_APPS,
            };
            for app in apps.iter().take(shown) {
                let app_id = app
                    .action
                    .strip_prefix("desktop:")
                    .unwrap_or(&app.action)
                    .trim_end_matches(".desktop")
                    .to_owned();
                self.results.push(SpotlightItem {
                    title: app.name.clone(),
                    subtitle: t("Applications").to_owned(),
                    kind: SpotlightKind::App {
                        action: app.action.clone(),
                        app_id,
                        path: app.path.clone(),
                    },
                });
            }
            for doc in recents.iter().take(self.home_documents) {
                self.results.push(SpotlightItem {
                    title: doc.name.clone(),
                    subtitle: t("Recent Document").to_owned(),
                    kind: SpotlightKind::RecentDoc {
                        uri: doc.uri.clone(),
                    },
                });
            }
            self.selected = 0;
            self.hovered = None;
            return;
        }

        // 1. Bounded arithmetic result first
        if let Some(answer) = evaluate_math(trimmed) {
            self.results.push(SpotlightItem {
                title: format!("= {answer}"),
                subtitle: format!("{}  ({trimmed})", t("Calculator")),
                kind: SpotlightKind::Calculator {
                    expr: trimmed.to_owned(),
                    result: answer,
                },
            });
        }

        // 2. Installed apps ranked by `installed_apps::App::match_score`
        let mut app_hits: Vec<(u8, usize, &installed_apps::App)> = apps
            .iter()
            .enumerate()
            .filter_map(|(i, app)| app.match_score(trimmed).map(|score| (score, i, app)))
            .collect();
        app_hits.sort_by_key(|&(score, idx, _)| (score, idx));
        for (_, _, app) in app_hits.into_iter().take(MAX_SPOTLIGHT_RESULTS) {
            if self.results.len() >= MAX_SPOTLIGHT_RESULTS {
                break;
            }
            let app_id = app
                .action
                .strip_prefix("desktop:")
                .unwrap_or(&app.action)
                .trim_end_matches(".desktop")
                .to_owned();
            self.results.push(SpotlightItem {
                title: app.name.clone(),
                subtitle: t("Applications").to_owned(),
                kind: SpotlightKind::App {
                    action: app.action.clone(),
                    app_id,
                    path: app.path.clone(),
                },
            });
        }

        // 3. Meridian settings pages (EN + DE searchable)
        let q_lower = trimmed.to_lowercase();
        let q_words: Vec<&str> = q_lower.split_whitespace().collect();
        for &(page, en_title, keywords) in self.pages {
            if self.results.len() >= MAX_SPOTLIGHT_RESULTS {
                break;
            }
            let localized = t(en_title);
            let hay = format!(
                "{} {} {} {}",
                en_title.to_lowercase(),
                localized.to_lowercase(),
                page,
                keywords
            );
            // The built-in System Settings app entry already covers the overview pane.
            let listed_as_app = self.results.iter().any(|r| {
                matches!(r.kind, SpotlightKind::App { .. })
                    && r.title.eq_ignore_ascii_case(localized)
            });
            if !listed_as_app && q_words.iter().all(|w| hay.contains(w)) {
                self.results.push(SpotlightItem {
                    title: localized.to_owned(),
                    subtitle: t("Settings").to_owned(),
                    kind: SpotlightKind::Setting { page },
                });
            }
        }

        // 4. Recent documents
        for doc in recents {
            if self.results.len() >= MAX_SPOTLIGHT_RESULTS {
                break;
            }
            let hay = doc.name.to_lowercase();
            if q_words.iter().all(|w| hay.contains(w)) {
                self.results.push(SpotlightItem {
                    title: doc.name.clone(),
                    subtitle: t("Recent Document").to_owned(),
                    kind: SpotlightKind::RecentDoc {
                        uri: doc.uri.clone(),
                    },
                });
            }
        }

        self.selected = 0;
        self.hovered = None;
    }

    pub fn height(&self) -> u32 {
        let rows_h = if self.results.is_empty() {
            SPOTLIGHT_ROW_H
        } else {
            self.results.len() as u32 * SPOTLIGHT_ROW_H
        };
        SPOTLIGHT_HEADER_H + rows_h + SPOTLIGHT_FOOTER_H + 10
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<usize> {
        let h = self.height();
        if !x.is_finite()
            || !y.is_finite()
            || x < 0.0
            || y < 0.0
            || x >= f64::from(SPOTLIGHT_WIDTH)
            || y >= f64::from(h)
        {
            return None;
        }
        let py = y as u32;
        if py < SPOTLIGHT_HEADER_H + 4 {
            return None;
        }
        let idx = ((py - (SPOTLIGHT_HEADER_H + 4)) / SPOTLIGHT_ROW_H) as usize;
        (idx < self.results.len()).then_some(idx)
    }
}

pub fn paint_spotlight(canvas: &mut [u8], state: &SpotlightState, style: &PanelStyle) {
    let w = SPOTLIGHT_WIDTH;
    let buf_h = SPOTLIGHT_SURFACE_HEIGHT;
    let h = state.height().min(buf_h);
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) = theme_colors(style);
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 130 });
    let divider = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 30)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 24)
    };
    canvas.fill(0);

    raster::fill_rounded_rect(
        canvas,
        w,
        buf_h,
        0,
        0,
        w,
        h,
        14,
        menu_chrome::premultiply(border, 0xe0),
    );
    raster::fill_rounded_rect(
        canvas,
        w,
        buf_h,
        1,
        1,
        w - 2,
        h - 2,
        13,
        menu_chrome::premultiply(surface, 0xee),
    );

    // Search header bar with magnifying glass + crisp vector input text + caret
    draw_search_glass(canvas, w, buf_h, 20, 21, muted);
    let input_px = 18.0_f32;
    if state.query.is_empty() {
        let placeholder = fit_text(
            t("Search apps, settings, recent files, or math..."),
            w.saturating_sub(80),
            style,
        );
        crate::text_render::draw_rice_text_sized(
            canvas, w, buf_h, 46, 18, input_px, &placeholder, muted, style,
        );
    } else {
        let shown = fit_text(&state.query, w.saturating_sub(84), style);
        crate::text_render::draw_rice_text_sized(
            canvas, w, buf_h, 46, 18, input_px, &shown, ink, style,
        );
        let tw = crate::text_render::rice_text_width_sized(&shown, input_px, style);
        raster::fill_rect(canvas, w, buf_h, 47 + tw, 16, 2, 22, accent);
    }
    raster::fill_rect(canvas, w, buf_h, 14, SPOTLIGHT_HEADER_H, w - 28, 1, divider);

    // Results list
    let list_top = SPOTLIGHT_HEADER_H + 4;
    if state.results.is_empty() {
        draw_rice_text(
            canvas,
            w,
            buf_h,
            24,
            list_top + 12,
            t("No results"),
            muted,
            style,
        );
    } else {
        let active_idx = state.hovered.unwrap_or(state.selected);
        for (i, item) in state.results.iter().enumerate() {
            let ry = list_top + i as u32 * SPOTLIGHT_ROW_H;
            let sel = i == active_idx;
            if sel {
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    buf_h,
                    8,
                    ry + 2,
                    w - 16,
                    SPOTLIGHT_ROW_H - 4,
                    8,
                    accent,
                );
            }
            let fg = if sel { 0xffff_ffff } else { ink };
            let sub_fg = if sel { 0xffe6_eeff } else { muted };
            match &item.kind {
                SpotlightKind::App { app_id, .. } => {
                    draw_app_icon_or_badge(
                        canvas,
                        w,
                        buf_h,
                        18,
                        ry + 7,
                        24,
                        app_id,
                        &item.title,
                        if sel { 0xff1d_4fb8 } else { accent },
                        style,
                    );
                }
                SpotlightKind::Calculator { .. } => {
                    draw_symbol_badge(
                        canvas,
                        w,
                        buf_h,
                        18,
                        ry + 7,
                        24,
                        "=",
                        if sel { 0xff1d_4fb8 } else { 0xff2b_a84a },
                        style,
                    );
                }
                SpotlightKind::Setting { .. } => {
                    draw_symbol_badge(
                        canvas,
                        w,
                        buf_h,
                        18,
                        ry + 7,
                        24,
                        "*",
                        if sel { 0xff1d_4fb8 } else { 0xff62_6e84 },
                        style,
                    );
                }
                SpotlightKind::RecentDoc { .. } => {
                    draw_symbol_badge(
                        canvas,
                        w,
                        buf_h,
                        18,
                        ry + 7,
                        24,
                        "D",
                        if sel { 0xff1d_4fb8 } else { 0xffd9_8a1e },
                        style,
                    );
                }
            }
            let sub_w = rice_text_width(&item.subtitle, style);
            let title_max = w.saturating_sub(76 + sub_w);
            let title_fit = fit_text(&item.title, title_max, style);
            draw_rice_text(canvas, w, buf_h, 52, ry + 13, &title_fit, fg, style);
            draw_rice_text(
                canvas,
                w,
                buf_h,
                w.saturating_sub(18 + sub_w),
                ry + 13,
                &item.subtitle,
                sub_fg,
                style,
            );
        }
    }

    // Footer keyboard hint
    let footer_y = h.saturating_sub(SPOTLIGHT_FOOTER_H);
    raster::fill_rect(canvas, w, buf_h, 14, footer_y, w - 28, 1, divider);
    let hint = fit_text(
        t("Enter: Open   Super+Enter: Show in File Manager"),
        w - 32,
        style,
    );
    draw_rice_text(canvas, w, buf_h, 18, footer_y + 9, &hint, muted, style);
}

// ---- Launchpad (M7-2) ------------------------------------------------------

#[derive(Debug, Clone)]
pub struct LaunchpadState {
    pub width: u32,
    pub height: u32,
    pub query: String,
    pub filtered: Vec<usize>, // indices into installed apps
    pub page: usize,
    pub selected: usize, // index into `filtered`
    pub hovered: Option<usize>,
    /// A tile being dragged towards the bottom drop zone ("keep in Dock").
    pub drag: Option<LaunchpadDrag>,
}

/// Press-drag-release state of one Launchpad tile.
#[derive(Debug, Clone, Copy)]
pub struct LaunchpadDrag {
    /// Index into `filtered`.
    pub slot: usize,
    pub origin: (f64, f64),
    pub pos: (f64, f64),
    pub moved: bool,
}

/// Movement in logical pixels before a press on a tile counts as a drag, not a click.
const LAUNCHPAD_DRAG_THRESHOLD: f64 = 8.0;
/// Height of the bottom strip that accepts a dropped tile.
pub const LAUNCHPAD_DROP_ZONE: u32 = 84;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DropZone {
    Dock,
    Desktop,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LaunchpadHit {
    Tile(usize), // index into `filtered`
    Dot(usize),  // page index
}

impl LaunchpadState {
    pub fn new(width: u32, height: u32, apps: &[installed_apps::App]) -> Self {
        let mut st = Self {
            width,
            height,
            query: String::new(),
            filtered: (0..apps.len()).collect(),
            page: 0,
            selected: 0,
            hovered: None,
            drag: None,
        };
        st.clamp_indices();
        st
    }

    pub fn begin_drag(&mut self, slot: usize, pos: (f64, f64)) {
        self.drag = Some(LaunchpadDrag {
            slot,
            origin: pos,
            pos,
            moved: false,
        });
    }

    /// Follow the pointer; true when something visible changed.
    pub fn move_drag(&mut self, pos: (f64, f64)) -> bool {
        let Some(drag) = self.drag.as_mut() else {
            return false;
        };
        drag.pos = pos;
        if !drag.moved {
            let moved = (pos.0 - drag.origin.0).abs() + (pos.1 - drag.origin.1).abs();
            if moved < LAUNCHPAD_DRAG_THRESHOLD {
                return false;
            }
            drag.moved = true;
        }
        true
    }

    /// The zone a dragged tile is over: the Dock below, the Desktop above.
    pub fn drop_zone(&self) -> Option<DropZone> {
        let y = self.drag.filter(|drag| drag.moved)?.pos.1;
        if y >= f64::from(self.height.saturating_sub(LAUNCHPAD_DROP_ZONE)) {
            Some(DropZone::Dock)
        } else {
            (y < f64::from(LAUNCHPAD_DROP_ZONE)).then_some(DropZone::Desktop)
        }
    }

    pub fn grid_dims(&self) -> (usize, usize) {
        let cols = if self.width < 800 {
            4
        } else if self.width < 1000 {
            5
        } else if self.width < 1500 {
            6
        } else if self.width < 2100 {
            7
        } else {
            8
        };
        let rows = if self.height < 640 {
            3
        } else if self.height < 1000 {
            4
        } else {
            5
        };
        (cols, rows)
    }

    pub fn per_page(&self) -> usize {
        let (c, r) = self.grid_dims();
        (c * r).max(1)
    }

    pub fn page_count(&self) -> usize {
        self.filtered.len().div_ceil(self.per_page()).max(1)
    }

    fn clamp_indices(&mut self) {
        let pages = self.page_count();
        self.page = self.page.min(pages - 1);
        if self.filtered.is_empty() {
            self.selected = 0;
        } else {
            self.selected = self.selected.min(self.filtered.len() - 1);
            self.page = self.selected / self.per_page();
        }
    }

    pub fn push_char(&mut self, ch: char, apps: &[installed_apps::App]) {
        if ch.is_control() || self.query.chars().count() >= MAX_QUERY_CHARS {
            return;
        }
        self.query.push(ch);
        self.refilter(apps);
    }

    pub fn backspace(&mut self, apps: &[installed_apps::App]) {
        if self.query.pop().is_some() {
            self.refilter(apps);
        }
    }

    pub fn clear_query(&mut self, apps: &[installed_apps::App]) {
        self.query.clear();
        self.refilter(apps);
    }

    pub fn refilter(&mut self, apps: &[installed_apps::App]) {
        let q = self.query.trim();
        if q.is_empty() {
            self.filtered = (0..apps.len()).collect();
        } else {
            let mut hits: Vec<(u8, usize)> = apps
                .iter()
                .enumerate()
                .filter_map(|(i, app)| app.match_score(q).map(|s| (s, i)))
                .collect();
            hits.sort_by_key(|&(s, i)| (s, i));
            self.filtered = hits.into_iter().map(|(_, i)| i).collect();
        }
        self.page = 0;
        self.selected = 0;
        self.hovered = None;
        self.clamp_indices();
    }

    pub fn turn_page(&mut self, delta: isize) {
        let pages = self.page_count();
        if pages <= 1 {
            return;
        }
        let next = (self.page as isize + delta).clamp(0, pages as isize - 1) as usize;
        if next != self.page {
            self.page = next;
            self.selected =
                (self.page * self.per_page()).min(self.filtered.len().saturating_sub(1));
            self.hovered = None;
        }
    }

    /// Home / End: first or last application on the filtered list.
    pub fn select_edge(&mut self, last: bool) {
        let target = if last {
            self.filtered.len().saturating_sub(1)
        } else {
            0
        };
        self.selected = target;
        self.page = self.selected / self.per_page();
        self.hovered = None;
    }

    pub fn step(&mut self, delta: isize) {
        if self.filtered.is_empty() {
            return;
        }
        let next =
            (self.selected as isize + delta).clamp(0, self.filtered.len() as isize - 1) as usize;
        self.selected = next;
        self.page = self.selected / self.per_page();
        self.hovered = None;
    }

    pub fn selected_app_index(&self) -> Option<usize> {
        self.filtered.get(self.selected).copied()
    }

    /// Centre of the selected tile, where its keyboard menu opens.
    pub fn selected_center(&self) -> (f64, f64) {
        let (ox, oy, cw, ch, cols, _) = self.grid_geometry();
        let slot = self.selected % self.per_page().max(1);
        let (col, row) = ((slot % cols) as u32, (slot / cols) as u32);
        (
            f64::from(ox + col * cw + cw / 2),
            f64::from(oy + row * ch + ch / 2),
        )
    }

    fn grid_geometry(&self) -> (u32, u32, u32, u32, usize, usize) {
        let (cols, rows) = self.grid_dims();
        let top_y = 92_u32;
        let bottom_pad = 116_u32;
        let side_pad = (self.width / 10).clamp(28, 180);
        let avail_w = self.width.saturating_sub(side_pad * 2).max(320);
        let avail_h = self.height.saturating_sub(top_y + bottom_pad).max(200);
        let cell_w = (avail_w / cols as u32).clamp(88, 176);
        let cell_h = (avail_h / rows as u32).clamp(82, 144);
        let grid_w = cell_w * cols as u32;
        let origin_x = self.width.saturating_sub(grid_w) / 2;
        (origin_x, top_y, cell_w, cell_h, cols, rows)
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<LaunchpadHit> {
        if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
            return None;
        }
        let (px, py) = (x as u32, y as u32);
        // Page dots above the bottom Dock
        let pages = self.page_count();
        let dots_y = self.height.saturating_sub(96);
        if py >= dots_y.saturating_sub(6) && py < dots_y + 18 {
            let dot_stride = 18_u32;
            let total_w = pages as u32 * dot_stride;
            let start_x = self.width.saturating_sub(total_w) / 2;
            if px >= start_x && px < start_x + total_w {
                let p = ((px - start_x) / dot_stride) as usize;
                if p < pages {
                    return Some(LaunchpadHit::Dot(p));
                }
            }
        }
        let (ox, oy, cw, ch, cols, rows) = self.grid_geometry();
        if px < ox || py < oy || px >= ox + cw * cols as u32 || py >= oy + ch * rows as u32 {
            return None;
        }
        let col = ((px - ox) / cw) as usize;
        let row = ((py - oy) / ch) as usize;
        let slot = self.page * self.per_page() + row * cols + col;
        (slot < self.filtered.len()).then_some(LaunchpadHit::Tile(slot))
    }
}

pub fn paint_launchpad(
    canvas: &mut [u8],
    state: &LaunchpadState,
    apps: &[installed_apps::App],
    style: &PanelStyle,
) {
    let (w, h) = (state.width, state.height);
    let (_, _, _, accent) = theme_colors(style);
    // Frosted dark matte backdrop over wallpaper (Launchpad look)
    raster::fill_rect(canvas, w, h, 0, 0, w, h, 0xec12_1620);

    // Search field centered at top
    let sb_w = 320_u32.min(w.saturating_sub(48));
    let sb_h = 34_u32;
    let sb_x = w.saturating_sub(sb_w) / 2;
    let sb_y = 32_u32;
    raster::fill_rounded_rect(canvas, w, h, sb_x, sb_y, sb_w, sb_h, 10, 0xff46_4e60);
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        sb_x + 1,
        sb_y + 1,
        sb_w - 2,
        sb_h - 2,
        9,
        0xff25_2b38,
    );
    draw_search_glass(canvas, w, h, sb_x + 11, sb_y + 11, 0xffa8_b4c8);
    if state.query.is_empty() {
        let ph = fit_text(t("Search applications..."), sb_w - 44, style);
        draw_rice_text(canvas, w, h, sb_x + 32, sb_y + 11, &ph, 0xff98_a4b8, style);
    } else {
        let shown = fit_text(&state.query, sb_w - 48, style);
        draw_rice_text(
            canvas,
            w,
            h,
            sb_x + 32,
            sb_y + 11,
            &shown,
            0xffff_ffff,
            style,
        );
        let tw = rice_text_width(&shown, style);
        raster::fill_rect(canvas, w, h, sb_x + 33 + tw, sb_y + 8, 2, 17, accent);
    }

    // Paged app grid
    let (ox, oy, cw, ch, cols, _) = state.grid_geometry();
    let start = state.page * state.per_page();
    let end = (start + state.per_page()).min(state.filtered.len());
    if state.filtered.is_empty() {
        let msg = t("No results");
        let mw = rice_text_width(msg, style);
        draw_rice_text(
            canvas,
            w,
            h,
            w.saturating_sub(mw) / 2,
            h / 2,
            msg,
            0xffc8_d0de,
            style,
        );
    } else {
        let active_slot = state.hovered.unwrap_or(state.selected);
        for slot in start..end {
            let app_idx = state.filtered[slot];
            let Some(app) = apps.get(app_idx) else {
                continue;
            };
            let rel = slot - start;
            let col = rel % cols;
            let row = rel / cols;
            let cx = ox + col as u32 * cw;
            let cy = oy + row as u32 * ch;
            let icon_size = 54_u32;
            let ix = cx + cw.saturating_sub(icon_size) / 2;
            let iy = cy + 8;
            if slot == active_slot {
                let halo = menu_chrome::premultiply(0xff3c_465a, 0xf2);
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    h,
                    ix.saturating_sub(6),
                    iy.saturating_sub(6),
                    icon_size + 12,
                    icon_size + 12,
                    14,
                    halo,
                );
            }
            let app_id = app
                .action
                .strip_prefix("desktop:")
                .unwrap_or(&app.action)
                .trim_end_matches(".desktop");
            draw_app_icon_or_badge(
                canvas,
                w,
                h,
                ix,
                iy,
                icon_size,
                app_id,
                &app.name,
                0xff3b_64b0,
                style,
            );
            let label = fit_text(&app.name, cw.saturating_sub(12), style);
            let lw = rice_text_width(&label, style);
            draw_rice_text(
                canvas,
                w,
                h,
                cx + cw.saturating_sub(lw) / 2,
                iy + icon_size + 10,
                &label,
                0xfff2_f5fa,
                style,
            );
        }
    }

    // Page indicator dots (positioned clearly above the bottom Dock)
    let pages = state.page_count();
    let dot_stride = 18_u32;
    let total_w = pages as u32 * dot_stride;
    let start_x = w.saturating_sub(total_w) / 2;
    let dots_y = h.saturating_sub(96);
    for p in 0..pages {
        let dx = start_x + p as u32 * dot_stride + 4;
        let color = if p == state.page {
            0xffff_ffff
        } else {
            0xff6a_7488
        };
        raster::fill_rounded_rect(canvas, w, h, dx, dots_y, 8, 8, 4, color);
    }

    // A dragged tile: the two drop zones and the icon under the pointer.
    if let Some(drag) = state.drag.filter(|d| d.moved) {
        let zone_w = 320_u32.min(w.saturating_sub(48));
        let zone_h = 52_u32;
        let zone_x = w.saturating_sub(zone_w) / 2;
        let below = h.saturating_sub(LAUNCHPAD_DROP_ZONE - 16);
        for (zone, zone_y, drag_here, release) in [
            (
                DropZone::Desktop,
                16,
                "Drag here to put on the Desktop",
                "Release to put on the Desktop",
            ),
            (
                DropZone::Dock,
                below,
                "Drag here to keep in Dock",
                "Release to keep in Dock",
            ),
        ] {
            let over = state.drop_zone() == Some(zone);
            // The upper zone covers the search field, so it is not see-through.
            let fill = if over { accent } else { 0xf040_4a5e };
            raster::fill_rounded_rect(canvas, w, h, zone_x, zone_y, zone_w, zone_h, 16, fill);
            let msg = fit_text(
                t(if over { release } else { drag_here }),
                zone_w.saturating_sub(24),
                style,
            );
            let mw = rice_text_width(&msg, style);
            draw_rice_text(
                canvas,
                w,
                h,
                zone_x + zone_w.saturating_sub(mw) / 2,
                zone_y + 18,
                &msg,
                0xffff_ffff,
                style,
            );
        }
        if let Some(app) = state.filtered.get(drag.slot).and_then(|&i| apps.get(i)) {
            let app_id = app
                .action
                .strip_prefix("desktop:")
                .unwrap_or(&app.action)
                .trim_end_matches(".desktop");
            let size = 54_u32;
            let fx = (drag.pos.0.max(0.0) as u32).saturating_sub(size / 2);
            let fy = (drag.pos.1.max(0.0) as u32).saturating_sub(size / 2);
            draw_app_icon_or_badge(
                canvas,
                w,
                h,
                fx,
                fy,
                size,
                app_id,
                &app.name,
                0xff3b_64b0,
                style,
            );
        }
    }
}

pub(crate) fn draw_search_glass(canvas: &mut [u8], w: u32, h: u32, x: u32, y: u32, color: u32) {
    use crate::meridian_glyphs::{paint, Shape};
    let (x, y) = (x as f32, y as f32);
    let shapes = [
        Shape::RRectLine {
            c: (x + 5.2, y + 5.2),
            half: (4.6, 4.6),
            r: 4.6,
            w: 1.3,
        },
        Shape::Seg {
            a: (x + 8.7, y + 8.7),
            b: (x + 13.4, y + 13.4),
            w: 1.5,
        },
    ];
    paint(canvas, w, h, &shapes, color, 1.0);
}

#[allow(clippy::too_many_arguments)]
fn draw_app_icon_or_badge(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    x: u32,
    y: u32,
    size: u32,
    app_id: &str,
    name: &str,
    bg: u32,
    style: &PanelStyle,
) {
    let phys = raster::scaled_rect(x, y, size, size);
    let icon_size = phys.2.clamp(16, 128);
    if let Some(bmp) = app_icons::sized_bitmap(app_id, icon_size) {
        let (_, _, buf_w, buf_h) = raster::scaled_rect(0, 0, w, h);
        raster::blit_rgba_px(
            canvas,
            (buf_w, buf_h),
            phys,
            (bmp.size, bmp.size),
            |bx, by| {
                let idx = ((by * bmp.size + bx) * 4) as usize;
                [
                    bmp.rgba[idx],
                    bmp.rgba[idx + 1],
                    bmp.rgba[idx + 2],
                    bmp.rgba[idx + 3],
                ]
            },
        );
        return;
    }
    let ch = name
        .chars()
        .next()
        .unwrap_or('A')
        .to_uppercase()
        .to_string();
    draw_symbol_badge(canvas, w, h, x, y, size, &ch, bg, style);
}

#[allow(clippy::too_many_arguments)]
fn draw_symbol_badge(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    x: u32,
    y: u32,
    size: u32,
    sym: &str,
    bg: u32,
    style: &PanelStyle,
) {
    let inset = if size >= 40 { 2 } else { 0 };
    let (bx, by, bs) = (x + inset, y + inset, size.saturating_sub(inset * 2));
    raster::fill_rounded_rect(canvas, w, h, bx, by, bs, bs, (bs / 4).max(5), bg);
    if sym == "=" {
        let bw = (size / 2).max(8);
        let bx = x + (size - bw) / 2;
        raster::fill_rect(canvas, w, h, bx, y + size / 2 - 3, bw, 2, 0xffff_ffff);
        raster::fill_rect(canvas, w, h, bx, y + size / 2 + 2, bw, 2, 0xffff_ffff);
        return;
    }
    if sym == "*" {
        // Minimal geometric gear glyph for Settings results
        let cx = x + size / 2;
        let cy = y + size / 2;
        let outer = (size / 2).saturating_sub(4);
        raster::fill_rounded_rect(canvas, w, h, cx - outer, cy - outer, outer * 2, outer * 2, outer, 0xffff_ffff);
        let inner = (outer / 2).max(3);
        raster::fill_rounded_rect(canvas, w, h, cx - inner, cy - inner, inner * 2, inner * 2, inner, bg);
        return;
    }
    if sym == "D" {
        // Folded document glyph for RecentDoc results
        let dw = size.saturating_sub(10).max(8);
        let dh = size.saturating_sub(8).max(10);
        let dx = x + (size - dw) / 2;
        let dy = y + (size - dh) / 2;
        raster::fill_rounded_rect(canvas, w, h, dx, dy, dw, dh, 2, 0xffff_ffff);
        raster::fill_rect(canvas, w, h, dx + dw - 4, dy, 4, 4, bg);
        return;
    }
    let sw = rice_text_width(sym, style);
    draw_rice_text(
        canvas,
        w,
        h,
        x + size.saturating_sub(sw) / 2,
        y + size.saturating_sub(11) / 2,
        sym,
        0xffff_ffff,
        style,
    );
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

/// Ensure language helper import is exercised cleanly.
#[allow(dead_code)]
pub fn spotlight_title() -> &'static str {
    ui_language::t("Spotlight Search")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe;

    fn demo_apps() -> Vec<installed_apps::App> {
        (0..30)
            .map(|i| installed_apps::App {
                action: format!("desktop:app-{i}.desktop"),
                name: if i == 0 {
                    "LCE Emerald Launcher".into()
                } else {
                    format!("App {i:02}")
                },
                search_text: if i == 0 {
                    "lce emerald launcher flatpak game".into()
                } else {
                    format!("app {i:02} utility")
                },
                path: PathBuf::from(format!("/usr/share/applications/app-{i}.desktop")),
                category: installed_apps::Category::Accessories,
            })
            .collect()
    }

    #[test]
    fn bounded_math_parser_handles_precedence_parens_and_rejects_unsafe_inputs() {
        assert_eq!(evaluate_math("2+2").as_deref(), Some("4"));
        assert_eq!(evaluate_math("12*(3+4)").as_deref(), Some("84"));
        assert_eq!(evaluate_math("10 / 4").as_deref(), Some("2.5"));
        assert_eq!(evaluate_math("-5 + 12").as_deref(), Some("7"));
        // Bare numbers without an operator are not calculator answers.
        assert_eq!(evaluate_math("2026"), None);
        // Division by zero, invalid syntax, and excessive depth/length return None.
        assert_eq!(evaluate_math("10 / 0"), None);
        assert_eq!(evaluate_math("rm -rf /"), None);
        assert_eq!(evaluate_math(&"(".repeat(30)), None);
        assert_eq!(evaluate_math(&"1+".repeat(40)), None);
    }

    #[test]
    fn home_and_end_jump_to_the_first_and_last_entry() {
        let apps = demo_apps();
        let mut lp = LaunchpadState::new(1024, 768, &apps);
        lp.select_edge(true);
        assert_eq!(lp.selected, 29);
        assert_eq!(lp.page, 29 / lp.per_page());
        lp.select_edge(false);
        assert_eq!((lp.selected, lp.page), (0, 0));
        let mut empty = LaunchpadState::new(1024, 768, &[]);
        empty.select_edge(true);
        assert_eq!(empty.selected, 0);
        let mut sp = SpotlightState::new(&apps, &[]);
        sp.push_char('a', &apps, &[]);
        assert!(sp.results.len() > 1);
        sp.select_edge(true);
        assert_eq!(sp.selected, sp.results.len() - 1);
        sp.select_edge(false);
        assert_eq!(sp.selected, 0);
    }

    #[test]
    fn launchpad_tile_press_is_a_click_until_it_moves_and_drops_only_in_a_zone() {
        let apps = demo_apps();
        let mut st = LaunchpadState::new(1024, 768, &apps);
        st.begin_drag(2, (100.0, 100.0));
        assert!(
            !st.move_drag((103.0, 102.0)),
            "below the threshold stays a click"
        );
        assert!(!st.drag.expect("drag").moved);
        assert!(st.move_drag((300.0, 300.0)));
        assert_eq!(st.drop_zone(), None);
        assert!(st.move_drag((500.0, 740.0)));
        assert_eq!(st.drop_zone(), Some(DropZone::Dock));
        assert!(st.move_drag((500.0, 30.0)));
        assert_eq!(st.drop_zone(), Some(DropZone::Desktop));
        assert!(LaunchpadState::new(1024, 768, &apps).drag.is_none());
    }

    #[test]
    fn spotlight_offers_system_settings_and_every_settings_pane() {
        let apps = demo_apps();
        let recents = Vec::new();
        for (query, page) in [
            ("System Settings", "home"),
            ("settings", "home"),
            ("systemeinstellungen", "home"),
            ("wlan", "wifi"),
            ("dock", "dock"),
            ("trackpad", "touchpad"),
            ("gamepad", "controller"),
            ("eingabe", "input"),
            ("maus", "mouse"),
            ("fingerabdruck", "fingerprint"),
            ("hintergrund", "wallpaper"),
        ] {
            let mut sp = SpotlightState::new(&apps, &recents);
            for ch in query.chars() {
                sp.push_char(ch, &apps, &recents);
            }
            assert!(
                sp.results
                    .iter()
                    .any(|r| matches!(&r.kind, SpotlightKind::Setting { page: p } if *p == page)),
                "{query} should offer the {page} pane"
            );
        }
        let mut sp = SpotlightState::new(&apps, &recents);
        for ch in "system settings".chars() {
            sp.push_char(ch, &apps, &recents);
        }
        assert!(matches!(
            sp.results.first().map(|r| &r.kind),
            Some(SpotlightKind::Setting { page: "home" })
        ));
        let mut apps_with_settings = demo_apps();
        apps_with_settings.push(installed_apps::App {
            action: "desktop:ricebowl-system-settings.desktop".into(),
            name: "System Settings".into(),
            search_text: "system settings".into(),
            path: PathBuf::from("/tmp/ricebowl-system-settings.desktop"),
            category: installed_apps::Category::default(),
        });
        let mut sp = SpotlightState::new(&apps_with_settings, &recents);
        for ch in "system settings".chars() {
            sp.push_char(ch, &apps_with_settings, &recents);
        }
        let titles = sp
            .results
            .iter()
            .filter(|r| r.title == "System Settings")
            .count();
        assert_eq!(titles, 1, "the overview pane is not listed twice");
    }

    #[test]
    fn spotlight_finds_math_flatpak_spaced_names_settings_and_recents() {
        let apps = demo_apps();
        let recents = recent_documents::parse(
            r#"<xbel><bookmark href="file:///home/simon/Meridian%20Plan.md" modified="2026-12-09T01:00:00Z"/></xbel>"#,
        )
        .unwrap();
        let mut sp = SpotlightState::new(&apps, &recents);
        for ch in "12*(3+4)".chars() {
            sp.push_char(ch, &apps, &recents);
        }
        assert!(matches!(
            sp.results.first().map(|r| &r.kind),
            Some(SpotlightKind::Calculator { result, .. }) if result == "84"
        ));

        let mut sp2 = SpotlightState::new(&apps, &recents);
        for ch in "Emerald Launcher".chars() {
            sp2.push_char(ch, &apps, &recents);
        }
        assert_eq!(sp2.results[0].title, "LCE Emerald Launcher");

        let mut sp3 = SpotlightState::new(&apps, &recents);
        for ch in "bluetooth".chars() {
            sp3.push_char(ch, &apps, &recents);
        }
        assert!(sp3
            .results
            .iter()
            .any(|r| matches!(r.kind, SpotlightKind::Setting { page: "bluetooth" })));

        let mut sp4 = SpotlightState::new(&apps, &recents);
        for ch in "Meridian Plan".chars() {
            sp4.push_char(ch, &apps, &recents);
        }
        assert!(sp4
            .results
            .iter()
            .any(|r| matches!(r.kind, SpotlightKind::RecentDoc { .. })));

        let style = recipe::load("meridian").expect("meridian");
        let mut canvas = vec![0_u8; (SPOTLIGHT_WIDTH * SPOTLIGHT_SURFACE_HEIGHT * 4) as usize];
        paint_spotlight(&mut canvas, &sp2, &style);
        assert!(canvas.iter().any(|&b| b != 0));
    }

    #[test]
    fn launchpad_pages_filters_and_paints_cleanly() {
        let apps = demo_apps();
        let mut lp = LaunchpadState::new(1024, 768, &apps);
        assert_eq!(lp.per_page(), 24);
        assert_eq!(lp.page_count(), 2);
        lp.turn_page(1);
        assert_eq!(lp.page, 1);
        lp.push_char('E', &apps);
        lp.push_char('m', &apps);
        assert_eq!(lp.page, 0);
        assert_eq!(lp.filtered.len(), 1);
        assert_eq!(lp.selected_app_index(), Some(0));

        let style = recipe::load("meridian").expect("meridian");
        let mut canvas = vec![0_u8; 1024 * 768 * 4];
        paint_launchpad(&mut canvas, &lp, &apps, &style);
        assert!(canvas.iter().any(|&b| b != 0));
    }
}
