//! Meridian Phase M5: App Switcher (Super+Tab, grouped by app), same-app
//! window cycling (Super+`), Mission Control without thumbnails (Ctrl+Up,
//! grouped window cards + Spaces strip), and configurable Hot Corners (off by
//! default, owner-private JSON).

use std::{
    env,
    fs::{self, OpenOptions},
    io::{self, Read, Write},
    os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};

use serde::{Deserialize, Serialize};

use crate::{
    app_icons, installed_apps, menu_chrome, meridian_menubar, raster,
    recipe::{ColorScheme, PanelStyle},
    text_render::{draw_rice_text, rice_text_width},
    ui_language::{t, tf},
};

pub const SWITCHER_TILE: u32 = 80;
pub const SWITCHER_ICON: u32 = 56;
pub const SWITCHER_GAP: u32 = 10;
pub const SWITCHER_PAD_X: u32 = 18;
pub const SWITCHER_PAD_TOP: u32 = 16;
pub const SWITCHER_HEIGHT: u32 = 128;
pub const MAX_SWITCHER_APPS: usize = 10;

pub const MIN_SPACES: usize = 1;
pub const MAX_SPACES: usize = 8;
pub const DEFAULT_SPACES: usize = 4;

const MAX_HOT_CORNERS_BYTES: u64 = 2048;

/// Lightweight snapshot of an open toplevel window passed in from `main.rs`.
#[derive(Debug, Clone)]
pub struct WindowSnapshot {
    pub index: usize,
    pub app_id: String,
    pub title: String,
    pub active: bool,
    pub minimized: bool,
    pub maximized: bool,
}

// ---- App Switcher (Super+Tab, grouped by app) ------------------------------

#[derive(Debug, Clone)]
pub struct SwitcherApp {
    pub app_id: String,
    pub display_name: String,
    pub window_indices: Vec<usize>,
    pub active: bool,
}

#[derive(Debug, Clone)]
pub struct AppSwitcherState {
    pub apps: Vec<SwitcherApp>,
    pub selected: usize,
    pub hovered: Option<usize>,
    /// Windows 10: cards with window pictures instead of icon tiles.
    pub(crate) pictures: Option<crate::win10_switcher::Grid>,
    /// XP Luna: the classic dialog with rows of icons.
    pub(crate) classic: Option<crate::luna_switcher::Grid>,
}

impl AppSwitcherState {
    /// Group open windows by application (`app_id`), placing the currently
    /// focused application first and selecting index 1 when >=2 apps exist so
    /// a single `Super+Tab` highlights the previous/next app immediately.
    pub fn build(windows: &[WindowSnapshot], installed: &[installed_apps::App]) -> Option<Self> {
        let mut apps: Vec<SwitcherApp> = Vec::new();
        for win in windows {
            if let Some(existing) = apps
                .iter_mut()
                .find(|a| a.app_id.eq_ignore_ascii_case(&win.app_id))
            {
                existing.window_indices.push(win.index);
                if win.active {
                    existing.active = true;
                }
            } else {
                let (display_name, _) =
                    meridian_menubar::resolve_active_app(Some(&win.app_id), installed);
                apps.push(SwitcherApp {
                    app_id: win.app_id.clone(),
                    display_name,
                    window_indices: vec![win.index],
                    active: win.active,
                });
            }
        }
        if apps.is_empty() {
            return None;
        }
        if let Some(pos) = apps.iter().position(|a| a.active) {
            let active_app = apps.remove(pos);
            apps.insert(0, active_app);
        }
        apps.truncate(MAX_SWITCHER_APPS);
        let selected = if apps.len() > 1 { 1 } else { 0 };
        Some(Self {
            apps,
            selected,
            hovered: None,
            pictures: None,
            classic: None,
        })
    }

    /// One entry per window (Windows 10 and XP Luna), the active window first.
    pub fn build_windows(
        windows: &[WindowSnapshot],
        installed: &[installed_apps::App],
        most: usize,
    ) -> Option<Self> {
        let mut apps: Vec<SwitcherApp> = windows
            .iter()
            .map(|win| {
                let (app_name, _) =
                    meridian_menubar::resolve_active_app(Some(&win.app_id), installed);
                let title = win.title.trim();
                let display_name = if title.is_empty() {
                    app_name
                } else {
                    title.to_string()
                };
                SwitcherApp {
                    app_id: win.app_id.clone(),
                    display_name,
                    window_indices: vec![win.index],
                    active: win.active,
                }
            })
            .collect();
        if apps.is_empty() {
            return None;
        }
        if let Some(pos) = apps.iter().position(|a| a.active) {
            let active_win = apps.remove(pos);
            apps.insert(0, active_win);
        }
        apps.truncate(most);
        // Without an active window the last used one is the first choice.
        let selected = usize::from(apps.len() > 1 && apps[0].active);
        Some(Self {
            apps,
            selected,
            hovered: None,
            pictures: None,
            classic: None,
        })
    }

    pub(crate) fn show_pictures(&mut self, grid: crate::win10_switcher::Grid) {
        self.apps.truncate(grid.cards.len());
        self.selected = self.selected.min(self.apps.len().saturating_sub(1));
        self.pictures = Some(grid);
    }

    pub(crate) fn show_classic(&mut self, screen_width: u32) {
        self.classic = Some(crate::luna_switcher::Grid::new(
            self.apps.len(),
            screen_width,
        ));
    }

    /// Up and Down, when the windows stand in several rows.
    pub fn step_row(&mut self, down: bool) {
        let next = match (&self.pictures, self.classic) {
            (Some(grid), _) => grid.vertical(self.selected, down),
            (None, Some(grid)) => grid.vertical(self.selected, down),
            (None, None) => None,
        };
        if let Some(next) = next {
            self.selected = next;
            self.hovered = None;
        }
    }

    pub fn step(&mut self, delta: isize) {
        if self.apps.is_empty() {
            return;
        }
        let len = self.apps.len() as isize;
        self.selected = (self.selected as isize + delta).rem_euclid(len) as usize;
        self.hovered = None;
    }

    pub fn selected_app(&self) -> Option<&SwitcherApp> {
        self.apps.get(self.selected)
    }

    pub fn size(&self) -> (u32, u32) {
        if let Some(grid) = &self.pictures {
            return grid.size;
        }
        if let Some(grid) = self.classic {
            return grid.size();
        }
        let n = self.apps.len().max(1) as u32;
        let w = SWITCHER_PAD_X * 2 + n * SWITCHER_TILE + n.saturating_sub(1) * SWITCHER_GAP;
        (w.max(160), SWITCHER_HEIGHT)
    }

    pub fn tile_x(&self, index: usize) -> u32 {
        SWITCHER_PAD_X + index as u32 * (SWITCHER_TILE + SWITCHER_GAP)
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<usize> {
        if let Some(grid) = &self.pictures {
            return grid.hit(x, y);
        }
        if let Some(grid) = self.classic {
            return grid.hit(x, y);
        }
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
        let px = x as u32;
        let py = y as u32;
        if !(SWITCHER_PAD_TOP..SWITCHER_PAD_TOP + SWITCHER_TILE).contains(&py) {
            return None;
        }
        for i in 0..self.apps.len() {
            let tx = self.tile_x(i);
            if px >= tx && px < tx + SWITCHER_TILE {
                return Some(i);
            }
        }
        None
    }
}

pub fn paint_app_switcher(canvas: &mut [u8], state: &AppSwitcherState, style: &PanelStyle) {
    paint_app_switcher_animated(canvas, state, style, None);
}

pub fn paint_app_switcher_animated(
    canvas: &mut [u8],
    state: &AppSwitcherState,
    style: &PanelStyle,
    sel_x: Option<f32>,
) {
    if let Some(grid) = state.classic {
        crate::luna_switcher::paint(canvas, grid, state, style);
        return;
    }
    if let Some(grid) = &state.pictures {
        use crate::win10_switcher::{paint, Look};
        let selected = state.hovered.or(Some(state.selected));
        paint(canvas, grid, selected, &Look::switcher(), style);
        return;
    }
    let (w, h) = state.size();
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) = theme_colors(style);
    let radius = 18.0;
    let _pill_bg = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 28)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 18)
    };
    canvas.fill(0);
    // Big Sur: translucent rounded bar with a hairline edge.
    {
        use crate::meridian_glyphs::{self as glyphs, Shape};
        let c = (w as f32 / 2.0, h as f32 / 2.0);
        let edge = Shape::RRect {
            c,
            half: (w as f32 / 2.0, h as f32 / 2.0),
            r: radius,
        };
        let body = Shape::RRect {
            c,
            half: (w as f32 / 2.0 - 1.0, h as f32 / 2.0 - 1.0),
            r: (radius - 1.0).max(0.0),
        };
        glyphs::paint(canvas, w, h, &[edge], border | 0xff00_0000, 0.55);
        glyphs::paint(canvas, w, h, &[body], surface | 0xff00_0000, 0.90);
    }

    let active_idx = state.hovered.unwrap_or(state.selected);
    if !state.apps.is_empty() {
        let sel_tx = sel_x
            .map(|x| x.round().max(0.0) as u32)
            .unwrap_or_else(|| state.tile_x(active_idx))
            .min(w.saturating_sub(SWITCHER_TILE));
        let sel_ty = SWITCHER_PAD_TOP;
        let mix = if is_dark { 0xffff_ffff } else { 0xff00_0000 };
        let sel_edge = menu_chrome::premultiply(menu_chrome::blend(surface, mix, 85), 0xf2);
        let sel_fill = menu_chrome::premultiply(menu_chrome::blend(surface, mix, 36), 0xec);
        raster::fill_rounded_rect(
            canvas,
            w,
            h,
            sel_tx,
            sel_ty,
            SWITCHER_TILE,
            SWITCHER_TILE,
            14,
            sel_edge,
        );
        raster::fill_rounded_rect(
            canvas,
            w,
            h,
            sel_tx + 1,
            sel_ty + 1,
            SWITCHER_TILE - 2,
            SWITCHER_TILE - 2,
            13,
            sel_fill,
        );
    }
    for (i, app) in state.apps.iter().enumerate() {
        let tx = state.tile_x(i);
        let ty = SWITCHER_PAD_TOP;
        let ix = tx + (SWITCHER_TILE - SWITCHER_ICON) / 2;
        let iy = ty + (SWITCHER_TILE - SWITCHER_ICON) / 2;
        draw_app_icon_or_monogram(
            canvas,
            w,
            h,
            ix,
            iy,
            SWITCHER_ICON,
            &app.app_id,
            &app.display_name,
            accent,
            style,
        );
    }

    if let Some(app) = state.apps.get(active_idx) {
        let label = fit_text(&app.display_name, w.saturating_sub(24), style);
        let lw = rice_text_width(&label, style);
        draw_rice_text(
            canvas,
            w,
            h,
            w.saturating_sub(lw) / 2,
            SWITCHER_PAD_TOP + SWITCHER_TILE + 10,
            &label,
            ink,
            style,
        );
    }
}

/// Pure M5-1 `Super+\`` cycling: next window belonging to the focused
/// window's application (wraps around). Returns `None` if fewer than 2 windows
/// belong to that application.
pub fn next_window_of_same_app(windows: &[WindowSnapshot]) -> Option<usize> {
    let focused = windows.iter().find(|w| w.active && !w.minimized)?;
    let same: Vec<usize> = windows
        .iter()
        .filter(|w| w.app_id.eq_ignore_ascii_case(&focused.app_id))
        .map(|w| w.index)
        .collect();
    if same.len() < 2 {
        return None;
    }
    let pos = same.iter().position(|&idx| idx == focused.index)?;
    Some(same[(pos + 1) % same.len()])
}

// ---- Mission Control without thumbnails (M5-2) -----------------------------

#[derive(Debug, Clone)]
pub struct MissionCard {
    pub window_index: usize,
    pub app_id: String,
    pub app_name: String,
    pub title: String,
    pub active: bool,
    pub minimized: bool,
    pub maximized: bool,
    pub rect: (u32, u32, u32, u32), // (x, y, w, h)
}

#[derive(Debug, Clone)]
pub struct MissionControlState {
    pub width: u32,
    pub height: u32,
    pub spaces_count: usize,
    pub active_space: usize,
    pub cards: Vec<MissionCard>,
    pub selected: usize,
    pub hovered: Option<MissionHit>,
    /// Windows 10 Task View geometry (`win10_task_view`) instead of Meridian's.
    pub ten: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MissionHit {
    Card(usize),
    Space(usize),
    AddSpace,
    RemoveSpace,
}

impl MissionControlState {
    pub fn build(
        width: u32,
        height: u32,
        spaces_count: usize,
        active_space: usize,
        windows: &[WindowSnapshot],
        installed: &[installed_apps::App],
    ) -> Self {
        // Group windows by app_id so cards of the same app sit side-by-side.
        let mut grouped: Vec<(String, String, Vec<&WindowSnapshot>)> = Vec::new();
        for win in windows {
            if let Some((_, _, list)) = grouped
                .iter_mut()
                .find(|(id, _, _)| id.eq_ignore_ascii_case(&win.app_id))
            {
                list.push(win);
            } else {
                let (name, _) = meridian_menubar::resolve_active_app(Some(&win.app_id), installed);
                grouped.push((win.app_id.clone(), name, vec![win]));
            }
        }
        let flat: Vec<(&str, &WindowSnapshot)> = grouped
            .iter()
            .flat_map(|(_, name, list)| list.iter().map(move |w| (name.as_str(), *w)))
            .collect();

        let cards = layout_mission_cards(width, height, &flat);
        let selected = cards
            .iter()
            .position(|c| c.active)
            .unwrap_or(0)
            .min(cards.len().saturating_sub(1));
        Self {
            width,
            height,
            spaces_count: spaces_count.clamp(MIN_SPACES, MAX_SPACES),
            active_space: active_space.min(spaces_count.saturating_sub(1)),
            cards,
            selected,
            hovered: None,
            ten: false,
        }
    }

    /// The Windows 10 rice draws this state as Task View: re-lay the window
    /// tiles below its desktops row; `hit` then uses the same geometry.
    pub fn with_win10_layout(mut self) -> Self {
        self.ten = true;
        crate::win10_task_view::layout_cards(self.width, self.height, &mut self.cards);
        self
    }

    pub fn step(&mut self, delta: isize) {
        if self.cards.is_empty() {
            return;
        }
        let len = self.cards.len() as isize;
        self.selected = (self.selected as isize + delta).rem_euclid(len) as usize;
        self.hovered = Some(MissionHit::Card(self.selected));
    }

    pub fn space_rects(
        &self,
    ) -> (
        Vec<(u32, u32, u32, u32)>,
        (u32, u32, u32, u32),
        Option<(u32, u32, u32, u32)>,
    ) {
        let strip_y = 38_u32;
        let pill_w = 104_u32;
        let pill_h = 32_u32;
        let gap = 10_u32;
        let btn_w = 32_u32;
        let has_remove = self.spaces_count > MIN_SPACES;
        let total_w = self.spaces_count as u32 * pill_w
            + self.spaces_count.saturating_sub(1) as u32 * gap
            + gap
            + btn_w
            + if has_remove { gap + btn_w } else { 0 };
        let start_x = self.width.saturating_sub(total_w) / 2;
        let mut pills = Vec::with_capacity(self.spaces_count);
        for i in 0..self.spaces_count {
            pills.push((start_x + i as u32 * (pill_w + gap), strip_y, pill_w, pill_h));
        }
        let add_x = start_x + self.spaces_count as u32 * (pill_w + gap);
        let add_rect = (add_x, strip_y, btn_w, pill_h);
        let rem_rect = has_remove.then_some((add_x + btn_w + gap, strip_y, btn_w, pill_h));
        (pills, add_rect, rem_rect)
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<MissionHit> {
        if self.ten {
            return crate::win10_task_view::hit(self, x, y);
        }
        if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
            return None;
        }
        let (px, py) = (x as u32, y as u32);
        let (pills, add, rem) = self.space_rects();
        for (i, r) in pills.iter().enumerate() {
            if rect_contains(*r, px, py) {
                return Some(MissionHit::Space(i));
            }
        }
        if rect_contains(add, px, py) && self.spaces_count < MAX_SPACES {
            return Some(MissionHit::AddSpace);
        }
        if let Some(r) = rem {
            if rect_contains(r, px, py) {
                return Some(MissionHit::RemoveSpace);
            }
        }
        for (i, card) in self.cards.iter().enumerate() {
            if rect_contains(card.rect, px, py) {
                return Some(MissionHit::Card(i));
            }
        }
        None
    }
}

fn layout_mission_cards(
    width: u32,
    height: u32,
    flat: &[(&str, &WindowSnapshot)],
) -> Vec<MissionCard> {
    if flat.is_empty() {
        return Vec::new();
    }
    let top_y = 104_u32;
    let bottom_pad = 44_u32;
    let side_pad = 36_u32;
    let avail_w = width.saturating_sub(side_pad * 2).max(240);
    let avail_h = height.saturating_sub(top_y + bottom_pad).max(160);
    let n = flat.len();
    let cols = match n {
        1 => 1,
        2 => 2,
        3..=6 => 3,
        _ => 4,
    };
    let rows = n.div_ceil(cols);
    let gap = 18_u32;
    let cell_w = ((avail_w.saturating_sub(gap * (cols as u32 - 1))) / cols as u32).clamp(160, 300);
    let cell_h = ((avail_h.saturating_sub(gap * (rows as u32 - 1))) / rows as u32).clamp(108, 178);
    let grid_h = rows as u32 * cell_h + (rows as u32 - 1) * gap;
    let origin_y = top_y + avail_h.saturating_sub(grid_h) / 2;

    let mut out = Vec::with_capacity(n);
    for (idx, (app_name, win)) in flat.iter().enumerate() {
        let row = idx / cols;
        let col = idx % cols;
        let items_in_row = if row + 1 == rows {
            n - row * cols
        } else {
            cols
        };
        let row_w = items_in_row as u32 * cell_w + (items_in_row as u32 - 1) * gap;
        let row_x = side_pad + avail_w.saturating_sub(row_w) / 2;
        // Relative card size cue: maximized cards fill full cell, minimized are slightly inset.
        let (inset_x, inset_y) = if win.maximized {
            (0, 0)
        } else if win.minimized {
            (12, 8)
        } else {
            (6, 4)
        };
        let rect = (
            row_x + col as u32 * (cell_w + gap) + inset_x,
            origin_y + row as u32 * (cell_h + gap) + inset_y,
            cell_w.saturating_sub(inset_x * 2),
            cell_h.saturating_sub(inset_y * 2),
        );
        out.push(MissionCard {
            window_index: win.index,
            app_id: win.app_id.clone(),
            app_name: (*app_name).to_owned(),
            title: win.title.clone(),
            active: win.active,
            minimized: win.minimized,
            maximized: win.maximized,
            rect,
        });
    }
    out
}

pub fn paint_mission_control(canvas: &mut [u8], state: &MissionControlState, style: &PanelStyle) {
    paint_mission_control_with_previews(canvas, state, style, &[]);
}

pub fn paint_mission_control_with_previews(
    canvas: &mut [u8],
    state: &MissionControlState,
    style: &PanelStyle,
    previews: &[Option<std::rc::Rc<crate::window_preview::Preview>>],
) {
    paint_mission_control_animated(canvas, state, style, previews, 1.0, None);
}

pub fn paint_mission_control_animated(
    canvas: &mut [u8],
    state: &MissionControlState,
    style: &PanelStyle,
    previews: &[Option<std::rc::Rc<crate::window_preview::Preview>>],
    progress: f32,
    closing_target: Option<usize>,
) {
    let p = progress.clamp(0.0, 1.0);
    let eased = crate::anim::ease_out_quint(p);
    let (w, h) = (state.width, state.height);
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) = if style.has(crate::recipe::Feature::Win10Taskbar) {
        let wp = crate::win10_taskbar::Win10Prefs::load_default();
        let ac = wp.accent_argb();
        let sf = if wp.dark_mode { 0x1f_1f1f } else { 0xf3_f3f3 };
        let fg = if wp.dark_mode { 0xff_ffff } else { 0x11_1111 };
        (sf, ac, fg, ac)
    } else {
        theme_colors(style)
    };
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 130 });
    let pill = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 26)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 18)
    };

    // Matte dimmed full-screen backdrop (premultiplied dark veil over desktop).
    canvas.fill(0);
    let veil_a = (208.0_f32 * eased).round() as u8;
    raster::fill_rect(
        canvas,
        w,
        h,
        0,
        0,
        w,
        h,
        menu_chrome::premultiply(0xff14_1820, veil_a),
    );

    // Top Spaces strip band slides down cleanly from the top edge.
    let strip_shift = ((1.0 - eased) * 86.0).round() as i32;
    let strip_h = 86_i32 - strip_shift;
    if strip_h > 0 {
        raster::fill_rect(
            canvas,
            w,
            h,
            0,
            0,
            w,
            strip_h as u32,
            menu_chrome::premultiply(0xff1e_2430, (232.0_f32 * eased).round() as u8),
        );
    }
    let (pills, add_rect, rem_rect) = state.space_rects();
    for (i, &(rx, ry, rw, rh)) in pills.iter().enumerate() {
        let shifted_y = ry as i32 - strip_shift;
        if shifted_y + rh as i32 <= 0 {
            continue;
        }
        let ry = shifted_y.max(0) as u32;
        let active = i == state.active_space;
        let hovered = state.hovered == Some(MissionHit::Space(i));
        let bg = if active {
            accent
        } else if hovered {
            0xff3b_465a
        } else {
            0xff2b_3342
        };
        raster::fill_rounded_rect(canvas, w, h, rx, ry, rw, rh, 8, bg);
        let label = tf("Space {}", &[&(i + 1)]);
        let lw = rice_text_width(&label, style);
        draw_rice_text(
            canvas,
            w,
            h,
            rx + rw.saturating_sub(lw) / 2,
            ry + rh.saturating_sub(11) / 2,
            &label,
            0xffff_ffff,
            style,
        );
    }
    // Add Space (+)
    {
        let (rx, ry, rw, rh) = add_rect;
        let shifted_y = ry as i32 - strip_shift;
        if shifted_y + rh as i32 > 0 {
            let ry = shifted_y.max(0) as u32;
            let enabled = state.spaces_count < MAX_SPACES;
            let bg = if state.hovered == Some(MissionHit::AddSpace) && enabled {
                accent
            } else {
                0xff2b_3342
            };
            raster::fill_rounded_rect(canvas, w, h, rx, ry, rw, rh, 8, bg);
            let fg = if enabled { 0xffff_ffff } else { 0xff70_7888 };
            raster::fill_rect(canvas, w, h, rx + 10, ry + rh / 2, 12, 2, fg);
            raster::fill_rect(canvas, w, h, rx + rw / 2 - 1, ry + 10, 2, 12, fg);
        }
    }
    // Remove Space (-)
    if let Some((rx, ry, rw, rh)) = rem_rect {
        let shifted_y = ry as i32 - strip_shift;
        if shifted_y + rh as i32 > 0 {
            let ry = shifted_y.max(0) as u32;
            let bg = if state.hovered == Some(MissionHit::RemoveSpace) {
                0xffc0_392b
            } else {
                0xff2b_3342
            };
            raster::fill_rounded_rect(canvas, w, h, rx, ry, rw, rh, 8, bg);
            raster::fill_rect(canvas, w, h, rx + 10, ry + rh / 2, 12, 2, 0xffff_ffff);
        }
    }

    if state.cards.is_empty() {
        let msg = t("No open windows");
        let mw = rice_text_width(msg, style);
        draw_rice_text(
            canvas,
            w,
            h,
            w.saturating_sub(mw) / 2,
            h / 2,
            msg,
            0xffd0_d8e4,
            style,
        );
    } else {
        for (idx, card) in state.cards.iter().enumerate() {
            let (fx, fy, fw, fh) = card.rect;
            let (cx, cy, cw, ch) = if eased >= 0.999 {
                let selected = idx == state.selected || state.hovered == Some(MissionHit::Card(idx));
                (
                    fx,
                    if selected { fy.saturating_sub(2) } else { fy },
                    fw,
                    fh,
                )
            } else if closing_target == Some(idx) {
                let tx = (w / 10) as f32;
                let ty = (h / 10) as f32;
                let tw = ((w * 8 / 10).max(fw)) as f32;
                let th = ((h * 8 / 10).max(fh)) as f32;
                let lerp = |a: f32, b: f32| (a + (b - a) * eased).round().max(0.0) as u32;
                (
                    lerp(tx, fx as f32),
                    lerp(ty, fy as f32),
                    lerp(tw, fw as f32).min(w),
                    lerp(th, fh as f32).min(h),
                )
            } else {
                let ow = (fw as f32 * 1.30).min(w as f32);
                let oh = (fh as f32 * 1.30).min(h as f32);
                let fcx = fx as f32 + fw as f32 * 0.5;
                let fcy = fy as f32 + fh as f32 * 0.5;
                let ocx = fcx + (w as f32 * 0.5 - fcx) * 0.35;
                let ocy = fcy + (h as f32 * 0.5 - fcy) * 0.35;
                let ox = (ocx - ow * 0.5).max(0.0);
                let oy = (ocy - oh * 0.5).max(0.0);
                let lerp = |a: f32, b: f32| (a + (b - a) * eased).round().max(0.0) as u32;
                (
                    lerp(ox, fx as f32),
                    lerp(oy, fy as f32),
                    lerp(ow, fw as f32).min(w),
                    lerp(oh, fh as f32).min(h),
                )
            };
            if cw < 4 || ch < 30 {
                continue;
            }
            let selected = idx == state.selected || state.hovered == Some(MissionHit::Card(idx));
            if selected {
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    h,
                    cx.saturating_sub(3),
                    cy.saturating_sub(3),
                    cw + 6,
                    ch + 6,
                    14,
                    accent,
                );
            }
            raster::fill_rounded_rect(canvas, w, h, cx, cy, cw, ch, 12, border);
            raster::fill_rounded_rect(canvas, w, h, cx + 1, cy + 1, cw - 2, ch - 2, 11, surface);

            // Top mini-chrome strip inside card (subtle titlebar hint + window dots)
            raster::fill_rounded_rect(canvas, w, h, cx + 1, cy + 1, cw - 2, 24, 11, pill);
            let dot_y = cy + 10;
            for (d, dot_col) in [0xffff_5f57_u32, 0xfffe_bc2e, 0xff28_c840].iter().enumerate() {
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    h,
                    cx + 10 + d as u32 * 12,
                    dot_y,
                    7,
                    7,
                    4,
                    *dot_col,
                );
            }
            let app_lbl = fit_text(&card.app_name, cw.saturating_sub(56), style);
            draw_rice_text(canvas, w, h, cx + 48, cy + 7, &app_lbl, ink, style);

            let live_preview = previews.get(idx).and_then(|p| p.as_deref());
            if let Some(preview) = live_preview {
                let pic_x = cx + 2;
                let pic_y = cy + 25;
                let pic_w = cw.saturating_sub(4);
                let pic_h = ch.saturating_sub(27);
                let pw = preview.width.max(1);
                let ph = preview.height.max(1);
                let fit_scale = (pic_w as f32 / pw as f32).min(pic_h as f32 / ph as f32);
                let dw = ((pw as f32 * fit_scale).round() as u32).max(1).min(pic_w);
                let dh = ((ph as f32 * fit_scale).round() as u32).max(1).min(pic_h);
                let dx = pic_x + pic_w.saturating_sub(dw) / 2;
                let dy = pic_y + pic_h.saturating_sub(dh) / 2;
                let target = raster::scaled_rect(dx, dy, dw, dh);
                let (_, _, buf_w, buf_h) = raster::scaled_rect(0, 0, w, h);
                raster::blit_rgba_px(canvas, (buf_w, buf_h), target, (pw, ph), |px, py| {
                    preview.pixel(px, py)
                });
                // Translucent dark caption pill at bottom-left over live preview.
                let title_text = if card.title.is_empty() {
                    &card.app_name
                } else {
                    &card.title
                };
                let fitted = fit_text(title_text, cw.saturating_sub(44), style);
                let tw = rice_text_width(&fitted, style) + 34;
                let cap_y = cy + ch.saturating_sub(28);
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    h,
                    cx + 10,
                    cap_y,
                    tw.min(cw.saturating_sub(20)),
                    20,
                    7,
                    menu_chrome::premultiply(0xff18_1c24, 0xd4),
                );
                draw_app_icon_or_monogram(
                    canvas, w, h, cx + 14, cap_y + 2, 16, &card.app_id, &card.app_name, accent, style,
                );
                draw_rice_text(canvas, w, h, cx + 34, cap_y + 4, &fitted, 0xffff_ffff, style);
            } else {
                // App icon + window title fallback
                draw_app_icon_or_monogram(
                    canvas,
                    w,
                    h,
                    cx + 14,
                    cy + 36,
                    32,
                    &card.app_id,
                    &card.app_name,
                    accent,
                    style,
                );
                let title_text = if card.title.is_empty() {
                    &card.app_name
                } else {
                    &card.title
                };
                let fitted = fit_text(title_text, cw.saturating_sub(62), style);
                draw_rice_text(canvas, w, h, cx + 54, cy + 44, &fitted, ink, style);

                // Relative size / window state pill at bottom-left
                let state_word = if card.maximized {
                    t("Maximized")
                } else if card.minimized {
                    t("Minimized")
                } else if card.active {
                    t("Active")
                } else {
                    t("Window")
                };
                let sw = rice_text_width(state_word, style) + 14;
                let badge_y = cy + ch.saturating_sub(28);
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    h,
                    cx + 14,
                    badge_y,
                    sw,
                    18,
                    6,
                    if card.active { accent } else { pill },
                );
                draw_rice_text(
                    canvas,
                    w,
                    h,
                    cx + 21,
                    badge_y + 4,
                    state_word,
                    if card.active { 0xffff_ffff } else { muted },
                    style,
                );
            }
        }
    }

    if eased > 0.35 {
        let hint = t("Press Esc to close");
        let hint_w = rice_text_width(hint, style);
        draw_rice_text(
            canvas,
            w,
            h,
            w.saturating_sub(hint_w) / 2,
            h.saturating_sub(104),
            hint,
            0xffb8_c2d4,
            style,
        );
    }
    if p < 1.0 {
        crate::anim::scale_alpha(canvas, eased.sqrt());
    }
}

// ---- Hot Corners (M5-2, default all Off) -----------------------------------

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "kebab-case")]
pub enum CornerAction {
    /// `none` is what the Settings app (`meridian_settings.py`) writes for an unused corner.
    #[default]
    #[serde(alias = "none")]
    Off,
    MissionControl,
    /// `show-desktop` is the Settings app's name for this action.
    #[serde(alias = "show-desktop")]
    Desktop,
    Launchpad,
    /// `lock-screen` is the Settings app's name for this action.
    #[serde(alias = "lock-screen")]
    Lock,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Corner {
    TopLeft,
    TopRight,
    BottomLeft,
    BottomRight,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(default)]
pub struct HotCornersPrefs {
    pub version: u8,
    pub top_left: CornerAction,
    pub top_right: CornerAction,
    pub bottom_left: CornerAction,
    pub bottom_right: CornerAction,
    /// How long the pointer must rest in the corner before the action fires (0 = at once).
    pub dwell_ms: u32,
}

/// Longest dwell the settings app offers; anything larger in the file is clamped.
pub const MAX_HOT_CORNER_DWELL_MS: u32 = 2000;

impl Default for HotCornersPrefs {
    fn default() -> Self {
        Self {
            version: 1,
            top_left: CornerAction::Off,
            top_right: CornerAction::Off,
            bottom_left: CornerAction::Off,
            bottom_right: CornerAction::Off,
            dwell_ms: 150,
        }
    }
}

impl HotCornersPrefs {
    pub fn action(&self, corner: Corner) -> CornerAction {
        match corner {
            Corner::TopLeft => self.top_left,
            Corner::TopRight => self.top_right,
            Corner::BottomLeft => self.bottom_left,
            Corner::BottomRight => self.bottom_right,
        }
    }

    pub fn active_corners(&self) -> Vec<(Corner, CornerAction)> {
        [
            Corner::TopLeft,
            Corner::TopRight,
            Corner::BottomLeft,
            Corner::BottomRight,
        ]
        .into_iter()
        .filter_map(|c| {
            let act = self.action(c);
            (act != CornerAction::Off).then_some((c, act))
        })
        .collect()
    }
}

pub fn hot_corners_path() -> Option<PathBuf> {
    let base = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| {
            env::var_os("HOME")
                .map(PathBuf::from)
                .filter(|p| p.is_absolute())
                .map(|h| h.join(".config"))
        })?;
    Some(base.join("ricebowl").join("meridian-hot-corners.json"))
}

pub fn load_hot_corners() -> HotCornersPrefs {
    let Some(path) = hot_corners_path() else {
        return HotCornersPrefs::default();
    };
    load_hot_corners_from(&path).unwrap_or_default()
}

pub fn load_hot_corners_from(path: &Path) -> Option<HotCornersPrefs> {
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)
        .ok()?;
    let meta = file.metadata().ok()?;
    let uid = unsafe { libc::geteuid() };
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_HOT_CORNERS_BYTES
    {
        return None;
    }
    let mut raw = String::new();
    file.read_to_string(&mut raw).ok()?;
    let mut prefs: HotCornersPrefs = serde_json::from_str(&raw).ok()?;
    prefs.version = 1;
    prefs.dwell_ms = prefs.dwell_ms.min(MAX_HOT_CORNER_DWELL_MS);
    Some(prefs)
}

#[allow(dead_code)]
pub fn save_hot_corners_to(path: &Path, prefs: &HotCornersPrefs) -> io::Result<()> {
    let parent = path
        .parent()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing parent dir"))?;
    fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(parent)?;
    let tmp = parent.join(".meridian-hot-corners.json.tmp");
    let _ = fs::remove_file(&tmp);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&tmp)?;
    let body = serde_json::to_string_pretty(prefs)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))?;
    file.write_all(body.as_bytes())?;
    file.write_all(b"\n")?;
    file.sync_all()?;
    fs::rename(&tmp, path)
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn draw_app_icon_or_monogram(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    x: u32,
    y: u32,
    size: u32,
    app_id: &str,
    display_name: &str,
    accent: u32,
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
    raster::fill_rounded_rect(canvas, w, h, x, y, size, size, (size / 4).max(6), accent);
    let initial = display_name
        .chars()
        .next()
        .unwrap_or('A')
        .to_uppercase()
        .to_string();
    let iw = rice_text_width(&initial, style);
    draw_rice_text(
        canvas,
        w,
        h,
        x + size.saturating_sub(iw) / 2,
        y + size.saturating_sub(11) / 2,
        &initial,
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

fn rect_contains((x, y, w, h): (u32, u32, u32, u32), px: u32, py: u32) -> bool {
    px >= x && px < x.saturating_add(w) && py >= y && py < y.saturating_add(h)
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe;

    fn sample_windows() -> Vec<WindowSnapshot> {
        vec![
            WindowSnapshot {
                index: 0,
                app_id: "foot".into(),
                title: "Shell 1".into(),
                active: true,
                minimized: false,
                maximized: false,
            },
            WindowSnapshot {
                index: 1,
                app_id: "foot".into(),
                title: "Shell 2".into(),
                active: false,
                minimized: false,
                maximized: false,
            },
            WindowSnapshot {
                index: 2,
                app_id: "thunar".into(),
                title: "Documents".into(),
                active: false,
                minimized: false,
                maximized: true,
            },
            WindowSnapshot {
                index: 3,
                app_id: "org.gnome.TextEditor".into(),
                title: "Notes.txt".into(),
                active: false,
                minimized: true,
                maximized: false,
            },
            WindowSnapshot {
                index: 4,
                app_id: "foot".into(),
                title: "Shell 3".into(),
                active: false,
                minimized: false,
                maximized: false,
            },
        ]
    }

    #[test]
    fn app_switcher_groups_by_app_and_cycles() {
        let wins = sample_windows();
        let mut sw = AppSwitcherState::build(&wins, &[]).expect("switcher");
        // 5 windows across 3 distinct apps -> 3 tiles, active app first, index 1 selected.
        assert_eq!(sw.apps.len(), 3);
        assert_eq!(sw.apps[0].app_id, "foot");
        assert_eq!(sw.apps[0].window_indices, vec![0, 1, 4]);
        assert_eq!(sw.selected, 1);
        sw.step(1);
        assert_eq!(sw.selected, 2);
        sw.step(1);
        assert_eq!(sw.selected, 0);
        let style = recipe::load("meridian").expect("meridian");
        let (w, h) = sw.size();
        let mut canvas = vec![0_u8; (w * h * 4) as usize];
        paint_app_switcher(&mut canvas, &sw, &style);
        assert!(canvas.iter().any(|&b| b != 0));
        assert_eq!(
            sw.hit(
                f64::from(sw.tile_x(1) + 10),
                f64::from(SWITCHER_PAD_TOP + 10)
            ),
            Some(1)
        );
    }

    #[test]
    fn next_window_of_same_app_cycles_only_within_focused_app() {
        let wins = sample_windows();
        assert_eq!(next_window_of_same_app(&wins), Some(1));
    }

    #[test]
    fn mission_control_lays_out_five_grouped_windows_and_spaces() {
        let wins = sample_windows();
        let mc = MissionControlState::build(1024, 768, 4, 0, &wins, &[]);
        assert_eq!(mc.cards.len(), 5);
        // First 3 cards belong to the grouped "foot" app
        assert_eq!(mc.cards[0].app_id, "foot");
        assert_eq!(mc.cards[1].app_id, "foot");
        assert_eq!(mc.cards[2].app_id, "foot");
        let style = recipe::load("meridian").expect("meridian");
        let mut canvas = vec![0_u8; 1024 * 768 * 4];
        paint_mission_control(&mut canvas, &mc, &style);
        assert!(canvas.iter().any(|&b| b != 0));
        let (cx, cy, _, _) = mc.cards[2].rect;
        assert_eq!(
            mc.hit(f64::from(cx + 10), f64::from(cy + 10)),
            Some(MissionHit::Card(2))
        );
        let (_, add, rem) = mc.space_rects();
        assert_eq!(
            mc.hit(f64::from(add.0 + 8), f64::from(add.1 + 8)),
            Some(MissionHit::AddSpace)
        );
        let rem = rem.expect("remove button present when spaces > 1");
        assert_eq!(
            mc.hit(f64::from(rem.0 + 8), f64::from(rem.1 + 8)),
            Some(MissionHit::RemoveSpace)
        );
    }

    /// S5: the Settings app writes `none`, `show-desktop` and `lock-screen`; a single
    /// unknown name used to make the whole file unparseable, so every corner stayed off.
    #[test]
    fn hot_corners_accept_the_settings_app_vocabulary() {
        let dir = env::temp_dir().join(format!("riceplate-s5-hc-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("meridian-hot-corners.json");
        std::fs::write(
            &path,
            r#"{"version":1,"top_left":"show-desktop","top_right":"none","bottom_left":"lock-screen","bottom_right":"launchpad"}"#,
        )
        .unwrap();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600)).unwrap();
        }
        let loaded = load_hot_corners_from(&path).expect("settings app file must load");
        assert_eq!(loaded.top_left, CornerAction::Desktop);
        assert_eq!(loaded.top_right, CornerAction::Off);
        assert_eq!(loaded.bottom_left, CornerAction::Lock);
        assert_eq!(loaded.bottom_right, CornerAction::Launchpad);
        assert_eq!(
            loaded.dwell_ms, 150,
            "a file without dwell_ms keeps the default"
        );
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn hot_corner_dwell_is_clamped() {
        let dir = env::temp_dir().join(format!("riceplate-s5-dwell-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let path = dir.join("meridian-hot-corners.json");
        std::fs::write(&path, r#"{"version":1,"dwell_ms":999999}"#).unwrap();
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o600)).unwrap();
        }
        let loaded = load_hot_corners_from(&path).expect("file must load");
        assert_eq!(loaded.dwell_ms, MAX_HOT_CORNER_DWELL_MS);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn hot_corners_default_off_and_round_trip_owner_private() {
        let def = HotCornersPrefs::default();
        assert!(def.active_corners().is_empty());
        let dir = env::temp_dir().join(format!("riceplate-m5-hc-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let path = dir.join("meridian-hot-corners.json");
        let custom = HotCornersPrefs {
            version: 1,
            top_left: CornerAction::MissionControl,
            top_right: CornerAction::Off,
            bottom_left: CornerAction::Off,
            bottom_right: CornerAction::Lock,
            dwell_ms: 400,
        };
        save_hot_corners_to(&path, &custom).unwrap();
        let loaded = load_hot_corners_from(&path).expect("reload");
        assert_eq!(loaded, custom);
        assert_eq!(loaded.active_corners().len(), 2);
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn switcher_and_mission_control_animate_without_panicking() {
        let style = crate::recipe::load("meridian").unwrap();
        let wins = vec![
            WindowSnapshot {
                index: 0,
                app_id: "foot".into(),
                title: "Terminal".into(),
                active: true,
                minimized: false,
                maximized: false,
            },
            WindowSnapshot {
                index: 1,
                app_id: "waterfox".into(),
                title: "Browser".into(),
                active: false,
                minimized: false,
                maximized: true,
            },
        ];
        let switcher = AppSwitcherState::build(&wins, &[]).unwrap();
        let (sw, sh) = switcher.size();
        let mut s_buf = vec![0u8; (sw * sh * 4) as usize];
        let mid_x = (switcher.tile_x(0) + switcher.tile_x(1)) as f32 * 0.5;
        paint_app_switcher_animated(&mut s_buf, &switcher, &style, Some(mid_x));
        assert!(s_buf.iter().any(|&b| b != 0));

        let mc = MissionControlState::build(1024, 768, 2, 0, &wins, &[]);
        for (p, target) in [(0.0, None), (0.5, None), (1.0, None), (0.4, Some(0))] {
            let mut m_buf = vec![0u8; (1024 * 768 * 4) as usize];
            paint_mission_control_animated(&mut m_buf, &mc, &style, &[], p, target);
            if p > 0.0 {
                assert!(m_buf.iter().any(|&b| b != 0));
            }
        }
    }
}
