//! Windows 10 lock screen: a large clock over the wallpaper, and behind it the
//! sign-in page with a round picture, the name and the password box. Painting
//! and geometry only; `lock_screen` owns the session lock and authentication.

use crate::raster::{fill_rect, with_paint_zoom};
use crate::recipe::PanelStyle;
use crate::ui_language::{self, t};
use crate::{draw_rice_text, rice_text_width};
use chrono::{DateTime, Local};

pub(crate) const WHITE: u32 = 0xffff_ffff;
const FIELD_WIDTH: u32 = 296;
const FIELD_HEIGHT: u32 = 34;
/// Height of one text line of the interface font before enlarging.
pub(crate) const LINE: u32 = 20;

pub struct Page<'a> {
    pub size: (u32, u32),
    pub username: &'a str,
    pub typed: usize,
    pub status: &'a str,
    pub alert: bool,
    pub caps_lock: bool,
    pub avatar: Option<&'a (u32, u32, Vec<u8>)>,
}

/// Text `zoom` times the interface size. It is painted on a copy of its own
/// part of the page, because the page width need not divide by `zoom`.
pub(crate) fn large_text(
    buf: &mut [u8],
    (w, h): (u32, u32),
    (x, y): (u32, u32),
    zoom: u32,
    text: &str,
    style: &PanelStyle,
) {
    let (tw, th) = ((rice_text_width(text, style) + 4) * zoom, LINE * zoom);
    if x >= w || y >= h || tw == 0 {
        return;
    }
    let (cols, rows) = (tw.min(w - x) as usize * 4, th.min(h - y));
    let at = |row: u32| ((y + row) as usize * w as usize + x as usize) * 4;
    let mut part = vec![0u8; (tw * th * 4) as usize];
    for row in 0..rows {
        let to = row as usize * tw as usize * 4;
        part[to..to + cols].copy_from_slice(&buf[at(row)..at(row) + cols]);
    }
    with_paint_zoom(zoom, || {
        draw_rice_text(&mut part, tw / zoom, LINE, 0, 2, text, WHITE, style);
    });
    for row in 0..rows {
        let from = row as usize * tw as usize * 4;
        buf[at(row)..at(row) + cols].copy_from_slice(&part[from..from + cols]);
    }
}

/// Clock and date at the lower left using crisp vector typography with a subtle
/// shadow so text remains legible on bright wallpapers.
pub fn paint_curtain(buf: &mut [u8], page: &Page, now: DateTime<Local>, style: &PanelStyle) {
    let (w, h) = page.size;
    let clock_px = (h / 10).clamp(42, 108) as f32;
    let date_px = (h / 34).clamp(16, 30) as f32;
    let date = ui_language::session().long_date(now.date_naive());
    // Windows names no year here.
    let year = now.format("%Y").to_string();
    let date = date.trim_end_matches(&year).trim_end_matches([' ', ',']);
    let date = date.trim_end_matches(" de").trim_end_matches(" of");
    let left = (w / 32).max(20);
    let date_y = h.saturating_sub(h / 14 + date_px as u32 + 6);
    let clock_y = date_y.saturating_sub(clock_px as u32 + 4);
    let clock = now.format("%H:%M").to_string();
    let shadow = 0x9900_0000;
    crate::text_render::draw_rice_text_sized(
        buf, w, h, left + 2, clock_y + 2, clock_px, &clock, shadow, style,
    );
    crate::text_render::draw_rice_text_sized(
        buf, w, h, left, clock_y, clock_px, &clock, WHITE, style,
    );
    crate::text_render::draw_rice_text_sized(
        buf, w, h, left + 4, date_y + 1, date_px, date, shadow, style,
    );
    crate::text_render::draw_rice_text_sized(
        buf, w, h, left + 3, date_y, date_px, date, WHITE, style,
    );
    let note = note(page);
    if page.alert && !note.is_empty() {
        let x = w.saturating_sub(rice_text_width(note, style) + left);
        draw_rice_text(buf, w, h, x, h.saturating_sub(h / 14), note, WHITE, style);
    }
}

/// Avatar edge and the top of the sign-in column.
fn column((_, h): (u32, u32)) -> (u32, u32) {
    let avatar = if h < 620 { 112 } else { 192 };
    let total = avatar + 24 + 2 * LINE + 20 + FIELD_HEIGHT + 34;
    (avatar, h.saturating_sub(total) / 2)
}

/// Password box: x, y, width, height. The submit button is its right end.
pub fn field(size: (u32, u32)) -> (u32, u32, u32, u32) {
    let (avatar, top) = column(size);
    let x = size.0.saturating_sub(FIELD_WIDTH) / 2;
    let y = top + avatar + 24 + 2 * LINE + 20;
    (x, y, FIELD_WIDTH, FIELD_HEIGHT)
}

pub fn submit_hit(size: (u32, u32), x: f64, y: f64) -> bool {
    let (fx, fy, fw, fh) = field(size);
    let left = fx + fw - fh;
    x >= f64::from(left) && x < f64::from(fx + fw) && y >= f64::from(fy) && y < f64::from(fy + fh)
}

pub(crate) fn note<'a>(page: &Page<'a>) -> &'a str {
    if !page.status.is_empty() {
        page.status
    } else if page.caps_lock {
        t("Caps Lock is on")
    } else {
        ""
    }
}

pub fn paint_sign_in(buf: &mut [u8], page: &Page, style: &PanelStyle) {
    let (w, h) = page.size;
    let (avatar, top) = column(page.size);
    let middle = w / 2;
    let left = middle.saturating_sub(avatar / 2);
    disc(buf, (w, h), (left, top), avatar);
    if let Some(picture) = page.avatar {
        crate::lock_screen::blit_avatar(buf, w, h, left, top, avatar, true, picture);
    } else {
        // A plain head and shoulders inside the disc.
        let head = avatar * 5 / 16;
        person(buf, (w, h), (left, top), avatar, head);
    }
    let name_px = 28.0_f32;
    let name_width = crate::text_render::rice_text_width_sized(page.username, name_px, style);
    let name_x = middle.saturating_sub(name_width / 2);
    crate::text_render::draw_rice_text_sized(
        buf,
        w,
        h,
        name_x,
        top + avatar + 22,
        name_px,
        page.username,
        WHITE,
        style,
    );

    let (fx, fy, fw, fh) = field(page.size);
    let text_y = fy + (fh - 14) / 2 - 1;
    fill_rect(buf, w, h, fx, fy, fw, fh, WHITE);
    if page.typed == 0 {
        draw_rice_text(
            buf,
            w,
            h,
            fx + 10,
            text_y,
            t("Password"),
            0xff6a_6a6a,
            style,
        );
    } else {
        let room = ((fw - fh - 20) / 9) as usize;
        for dot in 0..page.typed.min(room) as u32 {
            small_disc(buf, (w, h), (fx + 11 + dot * 9, fy + fh / 2 - 3));
        }
    }
    let button = fx + fw - fh;
    fill_rect(buf, w, h, button, fy + 2, fh - 2, fh - 4, 0xffcc_cccc);
    // Arrow: shaft and two strokes.
    let (ax, ay) = (button + 9, fy + fh / 2 - 1);
    fill_rect(buf, w, h, ax, ay, 15, 2, 0xff1a_1a1a);
    for step in 0..6 {
        fill_rect(buf, w, h, ax + 13 - step, ay - step, 2, 2, 0xff1a_1a1a);
        fill_rect(buf, w, h, ax + 13 - step, ay + step, 2, 2, 0xff1a_1a1a);
    }
    let note = note(page);
    let x = middle.saturating_sub(rice_text_width(note, style) / 2);
    draw_rice_text(buf, w, h, x, fy + fh + 14, note, WHITE, style);
}

/// Cover an antialiased shape: `inside` gives the coverage of one pixel.
pub(crate) fn shape(
    buf: &mut [u8],
    (w, h): (u32, u32),
    (x, y): (u32, u32),
    (sw, sh): (u32, u32),
    color: u32,
    inside: impl Fn(f32, f32) -> f32,
) {
    for dy in 0..sh.min(h.saturating_sub(y)) {
        for dx in 0..sw.min(w.saturating_sub(x)) {
            let cover = inside(dx as f32 + 0.5, dy as f32 + 0.5).clamp(0.0, 1.0);
            let alpha = cover * (color >> 24) as f32 / 255.0;
            let at = (((y + dy) * w + x + dx) * 4) as usize;
            for (channel, value) in buf[at..at + 3].iter_mut().enumerate() {
                let ink = (color >> (8 * channel) & 0xff) as f32;
                *value = (f32::from(*value) * (1.0 - alpha) + ink * alpha).round() as u8;
            }
        }
    }
}

pub(crate) fn round(cx: f32, cy: f32, radius: f32) -> impl Fn(f32, f32) -> f32 {
    move |x, y| radius + 0.5 - ((x - cx).powi(2) + (y - cy).powi(2)).sqrt()
}

fn disc(buf: &mut [u8], size: (u32, u32), at: (u32, u32), edge: u32) {
    let r = edge as f32 / 2.0;
    shape(buf, size, at, (edge, edge), 0x40ff_ffff, round(r, r, r));
}

pub(crate) fn small_disc(buf: &mut [u8], size: (u32, u32), at: (u32, u32)) {
    shape(buf, size, at, (7, 7), 0xff1a_1a1a, round(3.5, 3.5, 3.0));
}

fn person(buf: &mut [u8], size: (u32, u32), at: (u32, u32), edge: u32, head: u32) {
    let (full, r) = (edge as f32, edge as f32 / 2.0);
    let clip = round(r, r, r);
    let face = round(r, full * 0.38, head as f32 / 2.0);
    let body = round(r, full * 0.92, full * 0.30);
    shape(buf, size, at, (edge, edge), 0xe6ff_ffff, |x, y| {
        let shoulders = if y > full * 0.60 { body(x, y) } else { 0.0 };
        face(x, y).max(shoulders).min(clip(x, y))
    });
}

/// Soft, darker copy of the wallpaper behind the sign-in column.
pub fn soften(buf: &mut [u8], w: u32, h: u32) {
    const CELL: u32 = 24;
    let (cols, rows) = (w.div_ceil(CELL).max(1), h.div_ceil(CELL).max(1));
    let mut cells = vec![[0f32; 3]; (cols * rows) as usize];
    for row in 0..rows {
        for col in 0..cols {
            let mut sum = [0u32; 3];
            let mut count = 0;
            for y in (row * CELL..((row + 1) * CELL).min(h)).step_by(3) {
                for x in (col * CELL..((col + 1) * CELL).min(w)).step_by(3) {
                    let at = ((y * w + x) * 4) as usize;
                    for (total, value) in sum.iter_mut().zip(&buf[at..at + 3]) {
                        *total += u32::from(*value);
                    }
                    count += 1;
                }
            }
            cells[(row * cols + col) as usize] =
                sum.map(|total| total as f32 / count.max(1) as f32);
        }
    }
    let near = |at: u32, limit: u32| {
        let position = (at as f32 + 0.5) / CELL as f32 - 0.5;
        let low = position.max(0.0).floor();
        let first = (low as u32).min(limit - 1);
        (
            first,
            (first + 1).min(limit - 1),
            (position - low).clamp(0.0, 1.0),
        )
    };
    for y in 0..h {
        let (top, bottom, fy) = near(y, rows);
        for x in 0..w {
            let (left, right, fx) = near(x, cols);
            let at = ((y * w + x) * 4) as usize;
            for channel in 0..3 {
                let cell = |row: u32, col: u32| cells[(row * cols + col) as usize][channel];
                let upper = cell(top, left) * (1.0 - fx) + cell(top, right) * fx;
                let lower = cell(bottom, left) * (1.0 - fx) + cell(bottom, right) * fx;
                buf[at + channel] = ((upper * (1.0 - fy) + lower * fy) * 0.62) as u8;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn page(size: (u32, u32), typed: usize) -> Page<'static> {
        Page {
            size,
            username: "Example",
            typed,
            status: "",
            alert: false,
            caps_lock: false,
            avatar: None,
        }
    }

    #[test]
    fn pages_fit_small_and_large_screens_and_differ() {
        let style = crate::recipe::load("win10").unwrap();
        for size in [(800, 480), (1366, 768), (1920, 1080), (1003, 601)] {
            let blank = vec![40u8; (size.0 * size.1 * 4) as usize];
            let (mut curtain, mut sign_in) = (blank.clone(), blank.clone());
            paint_curtain(&mut curtain, &page(size, 0), Local::now(), &style);
            paint_sign_in(&mut sign_in, &page(size, 0), &style);
            assert!(curtain != blank && sign_in != blank && curtain != sign_in);
            let (x, y, w, h) = field(size);
            assert!(x + w <= size.0 && y + h + 30 <= size.1, "{size:?}");
            let mut typed = blank.clone();
            paint_sign_in(&mut typed, &page(size, 200), &style);
            assert_ne!(typed, sign_in);
        }
    }

    #[test]
    fn only_the_arrow_submits() {
        let size = (1280, 800);
        let (x, y, w, h) = field(size);
        let middle = f64::from(y + h / 2);
        assert!(submit_hit(size, f64::from(x + w - 5), middle));
        assert!(!submit_hit(size, f64::from(x + 20), middle));
        assert!(!submit_hit(size, f64::from(x + w), middle));
        assert!(!submit_hit(size, f64::NAN, middle));
    }

    #[test]
    fn softening_keeps_a_flat_picture_flat_and_darkens_it() {
        let mut buf = vec![200u8; 100 * 50 * 4];
        soften(&mut buf, 100, 50);
        let first = buf[0];
        assert!(first < 200 && first > 100);
        assert!(buf.chunks_exact(4).all(|p| p[0].abs_diff(first) <= 1));
    }
}
