//! The Windows 10 Task View (the button next to the taskbar search box).
//!
//! Same state and actions as Meridian's Mission Control (`MissionControlState`:
//! windows, virtual desktops, add/remove), but the Windows 10 presentation: a
//! dark veil over the desktop, the "Desktop 1 / Desktop 2 / + New desktop"
//! row of 16:9 tiles along the top, and square window tiles with the app icon
//! and title above each one, a white frame on the selected tile. Windows does
//! show live window pictures; labwc offers no per-window capture, so each tile
//! shows the app icon on the window surface instead (honest, no fake content).
//! All artwork is drawn here; no Microsoft asset.

use crate::meridian_windows::{
    draw_app_icon_or_monogram, MissionCard, MissionControlState, MissionHit, MAX_SPACES, MIN_SPACES,
};
use crate::raster;
use crate::recipe::PanelStyle;
use crate::text_render::{draw_rice_text, rice_text_width};
use crate::ui_language::{t, tf};

const STRIP_TOP: u32 = 22;
const LABEL_H: u32 = 26;
const TITLE_H: u32 = 30;
const SIDE: u32 = 48;
const GAP: u32 = 28;
const CLOSE: u32 = 22;

const VEIL: u32 = 0xd81a_1a1a;
const INK: u32 = 0xffff_ffff;
const MUTED: u32 = 0xffcc_cccc;
const HOVER_FRAME: u32 = 0xff8a_8a8a;
const SELECT_FRAME: u32 = 0xffff_ffff;
const CLOSE_RED: u32 = 0xffe8_1123;

/// Width and height of one desktop tile (16:9, scaled with the screen).
pub fn desktop_tile(width: u32) -> (u32, u32) {
    let tile_w = (width / 9).clamp(132, 220);
    (tile_w, tile_w * 9 / 16)
}

/// Height of the desktops row including its labels.
pub fn strip_height(width: u32) -> u32 {
    STRIP_TOP + desktop_tile(width).1 + LABEL_H + 18
}

/// Desktop tiles, the "+ New desktop" tile, and the close box of the last
/// desktop (only when more than one exists, like Windows).
pub fn desktop_rects(
    state: &MissionControlState,
) -> (
    Vec<(u32, u32, u32, u32)>,
    (u32, u32, u32, u32),
    Option<(u32, u32, u32, u32)>,
) {
    let (tw, th) = desktop_tile(state.width);
    let gap = 18;
    // With a single desktop Windows shows only "+ New desktop", at the top left.
    if state.spaces_count <= MIN_SPACES {
        return (Vec::new(), (24, STRIP_TOP, tw, th), None);
    }
    let count = state.spaces_count as u32;
    let total = (count + 1) * tw + count * gap;
    let start = state.width.saturating_sub(total) / 2;
    let tiles: Vec<_> = (0..count)
        .map(|i| (start + i * (tw + gap), STRIP_TOP, tw, th))
        .collect();
    let add = (start + count * (tw + gap), STRIP_TOP, tw, th);
    let last = tiles
        .last()
        .copied()
        .map(|(x, y, w, _)| (x + w - CLOSE, y, CLOSE, CLOSE));
    (tiles, add, last)
}

/// Re-lays the window tiles below the desktops row (square tiles, a title row
/// above each picture).
pub fn layout_cards(width: u32, height: u32, cards: &mut [MissionCard]) {
    let n = cards.len();
    if n == 0 {
        return;
    }
    let top = strip_height(width) + 24;
    let avail_w = width.saturating_sub(SIDE * 2).max(240);
    let avail_h = height.saturating_sub(top + 48).max(160);
    let cols = match n {
        1 => 1,
        2 => 2,
        3 | 4 => n,
        5..=8 => 4,
        _ => 5,
    }
    .min(n);
    let rows = n.div_ceil(cols) as u32;
    let cols = cols as u32;
    let cell_w = (avail_w.saturating_sub(GAP * (cols - 1)) / cols).clamp(180, 380);
    let picture_h = (cell_w * 10 / 16).min(
        (avail_h.saturating_sub(GAP * (rows - 1)) / rows)
            .saturating_sub(TITLE_H)
            .max(90),
    );
    let cell_h = TITLE_H + picture_h;
    let grid_h = rows * cell_h + (rows - 1) * GAP;
    let origin_y = top + avail_h.saturating_sub(grid_h) / 2;
    for (index, card) in cards.iter_mut().enumerate() {
        let row = index as u32 / cols;
        let col = index as u32 % cols;
        let in_row = if row + 1 == rows {
            n as u32 - row * cols
        } else {
            cols
        };
        let row_w = in_row * cell_w + (in_row - 1) * GAP;
        let row_x = SIDE + avail_w.saturating_sub(row_w) / 2;
        card.rect = (
            row_x + col * (cell_w + GAP),
            origin_y + row * (cell_h + GAP),
            cell_w,
            cell_h,
        );
    }
}

fn contains((x, y, w, h): (u32, u32, u32, u32), px: u32, py: u32) -> bool {
    px >= x && px < x.saturating_add(w) && py >= y && py < y.saturating_add(h)
}

pub fn hit(state: &MissionControlState, x: f64, y: f64) -> Option<MissionHit> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
        return None;
    }
    let (px, py) = (x as u32, y as u32);
    let (tiles, add, close) = desktop_rects(state);
    if let Some(close) = close {
        if contains(close, px, py) {
            return Some(MissionHit::RemoveSpace);
        }
    }
    if let Some(index) = tiles.iter().position(|r| contains(*r, px, py)) {
        return Some(MissionHit::Space(index));
    }
    if contains(add, px, py) && state.spaces_count < MAX_SPACES {
        return Some(MissionHit::AddSpace);
    }
    state
        .cards
        .iter()
        .position(|card| contains(card.rect, px, py))
        .map(MissionHit::Card)
}

fn frame(canvas: &mut [u8], w: u32, h: u32, r: (u32, u32, u32, u32), t: u32, color: u32) {
    let (x, y, rw, rh) = r;
    raster::fill_rect(canvas, w, h, x, y, rw, t, color);
    raster::fill_rect(canvas, w, h, x, y + rh.saturating_sub(t), rw, t, color);
    raster::fill_rect(canvas, w, h, x, y, t, rh, color);
    raster::fill_rect(canvas, w, h, x + rw.saturating_sub(t), y, t, rh, color);
}

fn fit(text: &str, max: u32, style: &PanelStyle) -> String {
    if rice_text_width(text, style) <= max {
        return text.to_owned();
    }
    let mut out = String::new();
    for ch in text.chars() {
        if rice_text_width(&format!("{out}{ch}…"), style) > max {
            break;
        }
        out.push(ch);
    }
    format!("{out}…")
}

fn centered(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    r: (u32, u32, u32, u32),
    y: u32,
    text: &str,
    ink: u32,
    style: &PanelStyle,
) {
    let text = fit(text, r.2.saturating_sub(8), style);
    let tw = rice_text_width(&text, style);
    draw_rice_text(
        canvas,
        w,
        h,
        r.0 + r.2.saturating_sub(tw) / 2,
        y,
        &text,
        ink,
        style,
    );
}

pub fn paint(canvas: &mut [u8], state: &MissionControlState, style: &PanelStyle) {
    paint_with_previews(canvas, state, style, &[]);
}

pub fn paint_with_previews(
    canvas: &mut [u8],
    state: &MissionControlState,
    style: &PanelStyle,
    previews: &[Option<std::rc::Rc<crate::window_preview::Preview>>],
) {
    let (w, h) = (state.width, state.height);
    let prefs = crate::win10_taskbar::Win10Prefs::load_default();
    let accent = prefs.accent_argb();
    let (surface, bar) = if prefs.dark_mode {
        (0xff20_2020, 0xff2b_2b2b)
    } else {
        (0xfff0_f0f0, 0xffff_ffff)
    };
    raster::fill_rect(canvas, w, h, 0, 0, w, h, VEIL);

    // Desktops row.
    let (tiles, add, close) = desktop_rects(state);
    for (index, &tile) in tiles.iter().enumerate() {
        let (x, y, tw, th) = tile;
        let hovered = state.hovered == Some(MissionHit::Space(index))
            || (index + 1 == tiles.len() && state.hovered == Some(MissionHit::RemoveSpace));
        raster::fill_rect(canvas, w, h, x, y, tw, th, 0xff3a_3a3a);
        // A miniature taskbar marks the tile as a desktop.
        raster::fill_rect(
            canvas,
            w,
            h,
            x,
            y + th.saturating_sub(8),
            tw,
            8,
            0xff1f_1f1f,
        );
        if index == state.active_space {
            frame(canvas, w, h, tile, 3, accent);
        } else if hovered {
            frame(canvas, w, h, tile, 2, HOVER_FRAME);
        }
        let label = tf("Desktop {}", &[&(index + 1)]);
        centered(canvas, w, h, tile, y + th + 8, &label, INK, style);
    }
    if let Some(close) = close {
        if matches!(state.hovered, Some(MissionHit::RemoveSpace))
            || state.hovered == Some(MissionHit::Space(tiles.len() - 1))
        {
            let (x, y, cw, ch) = close;
            let red = state.hovered == Some(MissionHit::RemoveSpace);
            raster::fill_rect(
                canvas,
                w,
                h,
                x,
                y,
                cw,
                ch,
                if red { CLOSE_RED } else { 0xff2b_2b2b },
            );
            draw_x(canvas, w, h, x + 6, y + 6, cw - 12, INK);
        }
    }
    {
        let (x, y, tw, th) = add;
        let enabled = state.spaces_count < MAX_SPACES;
        let hovered = state.hovered == Some(MissionHit::AddSpace) && enabled;
        if hovered {
            raster::fill_rect(canvas, w, h, x, y, tw, th, 0x40ff_ffff);
        }
        let ink = if enabled { INK } else { 0xff70_7070 };
        let (cx, cy) = (x + tw / 2, y + th / 2 - 6);
        raster::fill_rect(canvas, w, h, cx - 12, cy - 1, 24, 2, ink);
        raster::fill_rect(canvas, w, h, cx - 1, cy - 12, 2, 24, ink);
        centered(canvas, w, h, add, y + th - 22, t("New desktop"), ink, style);
    }

    if state.cards.is_empty() {
        let message = t("No open windows");
        let mw = rice_text_width(message, style);
        draw_rice_text(
            canvas,
            w,
            h,
            w.saturating_sub(mw) / 2,
            h / 2,
            message,
            MUTED,
            style,
        );
        return;
    }
    for (index, card) in state.cards.iter().enumerate() {
        let (x, y, cw, ch) = card.rect;
        let hovered = state.hovered == Some(MissionHit::Card(index));
        let selected = index == state.selected;
        // Title row: icon and title, white on the veil.
        draw_app_icon_or_monogram(
            canvas,
            w,
            h,
            x + 2,
            y + 6,
            18,
            &card.app_id,
            &card.app_name,
            accent,
            style,
        );
        let title = if card.title.is_empty() {
            &card.app_name
        } else {
            &card.title
        };
        let title = fit(title, cw.saturating_sub(32), style);
        draw_rice_text(canvas, w, h, x + 28, y + 9, &title, INK, style);
        // Picture: live captured preview when available, else dark card + app icon.
        let pic = (x, y + TITLE_H, cw, ch.saturating_sub(TITLE_H));
        raster::fill_rect(canvas, w, h, pic.0, pic.1, pic.2, pic.3, surface);
        if let Some(preview) = previews.get(index).and_then(|p| p.as_deref()) {
            let pw = preview.width.max(1);
            let ph = preview.height.max(1);
            let fit_scale = (pic.2 as f32 / pw as f32).min(pic.3 as f32 / ph as f32);
            let dw = ((pw as f32 * fit_scale).round() as u32).max(1).min(pic.2);
            let dh = ((ph as f32 * fit_scale).round() as u32).max(1).min(pic.3);
            let dx = pic.0 + pic.2.saturating_sub(dw) / 2;
            let dy = pic.1 + pic.3.saturating_sub(dh) / 2;
            let target = raster::scaled_rect(dx, dy, dw, dh);
            let (_, _, buf_w, buf_h) = raster::scaled_rect(0, 0, w, h);
            raster::blit_rgba_px(canvas, (buf_w, buf_h), target, (pw, ph), |px, py| {
                preview.pixel(px, py)
            });
        } else {
            raster::fill_rect(canvas, w, h, pic.0, pic.1, pic.2, 22, bar);
            let icon = (pic.3 / 3).clamp(32, 72);
            draw_app_icon_or_monogram(
                canvas,
                w,
                h,
                pic.0 + pic.2.saturating_sub(icon) / 2,
                pic.1 + 22 + pic.3.saturating_sub(22 + icon) / 2,
                icon,
                &card.app_id,
                &card.app_name,
                accent,
                style,
            );
        }
        if card.minimized {
            raster::fill_rect(canvas, w, h, pic.0, pic.1, pic.2, pic.3, 0x60000000);
        }
        if selected || hovered {
            let outer = (x.saturating_sub(4), y.saturating_sub(4), cw + 8, ch + 8);
            frame(
                canvas,
                w,
                h,
                outer,
                3,
                if selected { SELECT_FRAME } else { HOVER_FRAME },
            );
        }
    }
}

fn draw_x(canvas: &mut [u8], w: u32, h: u32, x: u32, y: u32, size: u32, ink: u32) {
    for i in 0..size {
        raster::fill_rect(canvas, w, h, x + i, y + i, 2, 1, ink);
        raster::fill_rect(canvas, w, h, x + size - 1 - i, y + i, 2, 1, ink);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::meridian_windows::WindowSnapshot;

    fn window(index: usize, app: &str) -> WindowSnapshot {
        WindowSnapshot {
            index,
            app_id: app.into(),
            title: format!("{app} window"),
            active: index == 0,
            minimized: false,
            maximized: false,
        }
    }

    fn state(spaces: usize, windows: usize) -> MissionControlState {
        let wins: Vec<_> = (0..windows).map(|i| window(i, "foot")).collect();
        MissionControlState::build(1920, 1080, spaces, 0, &wins, &[]).with_win10_layout()
    }

    #[test]
    fn one_desktop_shows_only_new_desktop_at_the_top_left() {
        let state = state(1, 2);
        let (tiles, add, close) = desktop_rects(&state);
        assert!(tiles.is_empty() && close.is_none());
        assert_eq!((add.0, add.1), (24, STRIP_TOP));
        assert_eq!(
            hit(&state, f64::from(add.0 + 5), f64::from(add.1 + 5)),
            Some(MissionHit::AddSpace)
        );
    }

    #[test]
    fn several_desktops_have_tiles_and_a_close_box_on_the_last() {
        let state = state(3, 1);
        let (tiles, add, close) = desktop_rects(&state);
        assert_eq!(tiles.len(), 3);
        assert!(add.0 > tiles[2].0);
        let close = close.unwrap();
        assert_eq!(
            hit(&state, f64::from(close.0 + 3), f64::from(close.1 + 3)),
            Some(MissionHit::RemoveSpace)
        );
        assert_eq!(
            hit(
                &state,
                f64::from(tiles[1].0 + 10),
                f64::from(tiles[1].1 + 30)
            ),
            Some(MissionHit::Space(1))
        );
    }

    #[test]
    fn window_tiles_sit_below_the_desktops_row_without_overlap() {
        let state = state(2, 7);
        let floor = strip_height(1920);
        for (i, a) in state.cards.iter().enumerate() {
            assert!(a.rect.1 >= floor, "card {i} overlaps the desktops row");
            assert!(a.rect.0 + a.rect.2 <= 1920 && a.rect.1 + a.rect.3 <= 1080);
            for b in &state.cards[i + 1..] {
                let apart = a.rect.0 + a.rect.2 <= b.rect.0
                    || b.rect.0 + b.rect.2 <= a.rect.0
                    || a.rect.1 + a.rect.3 <= b.rect.1
                    || b.rect.1 + b.rect.3 <= a.rect.1;
                assert!(apart);
            }
        }
        let first = &state.cards[0];
        assert_eq!(
            hit(
                &state,
                f64::from(first.rect.0 + 20),
                f64::from(first.rect.1 + 60)
            ),
            Some(MissionHit::Card(0))
        );
    }

    #[test]
    fn paints_without_panicking_at_small_and_large_sizes() {
        let style = crate::recipe::load("win10").unwrap();
        for (w, h) in [(1024_u32, 768_u32), (1920, 1080)] {
            let wins: Vec<_> = (0..5).map(|i| window(i, "foot")).collect();
            let state = MissionControlState::build(w, h, 3, 1, &wins, &[]).with_win10_layout();
            let mut canvas = vec![0_u8; (w * h * 4) as usize];
            paint(&mut canvas, &state, &style);
            assert!(canvas.iter().any(|b| *b != 0));
        }
    }
}
