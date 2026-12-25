//! The XP Luna lock screen: a blue welcome page with the RiceBowl mark on the
//! left and the user with the password box on the right. Painting and geometry
//! only; `lock_screen` owns the session lock and authentication.

use chrono::{DateTime, Local};

use crate::raster::fill_rect;
use crate::recipe::PanelStyle;
use crate::text_render::{draw_rice_text, draw_rice_text_sized, rice_text_width, rice_text_width_sized};
use crate::ui_language::{self, t};
use crate::win10_lock::{note, round, shape, small_disc, Page, LINE, WHITE};

const BAR: u32 = 0xff00_309c;
const GAP: u32 = 36;
const PICTURE: u32 = 72;
const FIELD: (u32, u32) = (214, 30);
const BUTTON: u32 = 30;
const PALE: u32 = 0xffd8_e6ff;
const WARNING: u32 = 0xffff_e082;

type Size = (u32, u32);

fn bar_height(h: u32) -> u32 {
    (h / 9).clamp(44, 110)
}

fn mix(a: u32, b: u32, t: f32) -> u32 {
    let t = t.clamp(0.0, 1.0);
    (0..3).fold(0xff00_0000, |sum, channel| {
        let part = |color: u32| (color >> (8 * channel) & 0xff) as f32;
        let value = part(a) + (part(b) - part(a)) * t;
        sum | (value.round() as u32) << (8 * channel)
    })
}

/// Blue field with a soft light at the upper left, between two dark bars.
pub fn background(w: u32, h: u32) -> Vec<u8> {
    let mut buf = vec![0u8; (w * h * 4) as usize];
    let bar = bar_height(h).min(h / 2);
    let (field, light) = (0xff5a_7edc, 0xff9a_b8f2);
    let (cx, cy) = (w as f32 * 0.14, h as f32 * 0.24);
    let reach = (w.max(h) as f32 * 0.46).max(1.0);
    let half = (w as f32 / 2.0).max(1.0);
    for y in 0..h {
        let edge = y == bar.saturating_sub(1) || y == bar.saturating_sub(2);
        let lower = h - bar;
        let orange = y == lower || y == lower + 1;
        for x in 0..w {
            let side = (x as f32 - half).abs() / half;
            let color = if edge {
                mix(0xffc3_d8ff, BAR, (x as f32 / w as f32 - 0.25).abs() * 1.5)
            } else if orange {
                mix(0xfff9_9736, BAR, side)
            } else if y < bar || y > lower {
                BAR
            } else {
                let far = ((x as f32 - cx).powi(2) + (y as f32 - cy).powi(2)).sqrt() / reach;
                let glow = (1.0 - far).max(0.0);
                mix(field, light, glow * glow)
            };
            let at = ((y * w + x) * 4) as usize;
            buf[at..at + 4].copy_from_slice(&color.to_le_bytes());
        }
    }
    // The line in the middle fades out towards both ends.
    let (from, to) = (bar + (h - 2 * bar) / 8, h - bar - (h - 2 * bar) / 8);
    let middle = (from + to) as f32 / 2.0;
    let length = ((to - from) as f32 / 2.0).max(1.0);
    for y in from..to {
        let alpha = (1.0 - (y as f32 - middle).abs() / length) * 150.0;
        let color = (alpha as u32) << 24 | 0xd6_e4ff;
        shape(&mut buf, (w, h), (w / 2, y), (1, 1), color, |_, _| 1.0);
    }
    buf
}

/// Upper left corner of the user's picture.
fn user((w, h): Size) -> (u32, u32) {
    (w / 2 + GAP, (h / 2).saturating_sub(PICTURE / 2 + 22))
}

/// The password box: x, y, width, height.
fn field(size: Size) -> (u32, u32, u32, u32) {
    let (x, y) = user(size);
    let room = size
        .0
        .saturating_sub(x + PICTURE + 18 + BUTTON + 8 + 12)
        .clamp(80, FIELD.0);
    (x + PICTURE + 18, y + 2 * LINE + 26, room, FIELD.1)
}

pub fn submit_hit(size: Size, x: f64, y: f64) -> bool {
    let (fx, fy, fw, _) = field(size);
    let left = f64::from(fx + fw + 8);
    let top = f64::from(fy);
    let edge = f64::from(BUTTON);
    x >= left && x < left + edge && y >= top && y < top + edge
}

/// A rounded box; `alpha` (0..1) may change from left to right.
fn panel(
    buf: &mut [u8],
    size: Size,
    (x, y, w, h): (u32, u32, u32, u32),
    radius: f32,
    color: u32,
    alpha: impl Fn(f32) -> f32,
) {
    let (fw, fh) = (w as f32, h as f32);
    shape(buf, size, (x, y), (w, h), color, |px, py| {
        let dx = (radius - px).max(px - (fw - radius)).max(0.0);
        let dy = (radius - py).max(py - (fh - radius)).max(0.0);
        let cover = radius + 0.5 - (dx * dx + dy * dy).sqrt();
        cover.clamp(0.0, 1.0) * alpha(px / fw)
    });
}

/// RiceBowl's own mark: a bowl of rice with two chopsticks.
fn bowl(buf: &mut [u8], size: Size, at: (u32, u32), edge: u32) {
    let s = edge as f32 / 64.0;
    let whole = (edge, edge);
    for (from, to) in [((38.0, 26.0), (60.0, 2.0)), ((44.0, 28.0), (63.0, 8.0))] {
        shape(buf, size, at, whole, 0xfff0_b45c, move |x, y| {
            let (px, py) = (x / s - from.0, y / s - from.1);
            let (dx, dy): (f32, f32) = (to.0 - from.0, to.1 - from.1);
            let along = ((px * dx + py * dy) / (dx * dx + dy * dy)).clamp(0.0, 1.0);
            let off = ((px - dx * along).powi(2) + (py - dy * along).powi(2)).sqrt();
            (1.4 - off) * s + 0.5
        });
    }
    for (cx, cy, r) in [(20.0, 26.0, 9.0), (33.0, 21.0, 11.0), (45.0, 27.0, 8.5)] {
        shape(buf, size, at, whole, WHITE, round(cx * s, cy * s, r * s));
    }
    shape(buf, size, at, whole, 0xfff2_6b38, move |x, y| {
        let inside = round(32.0 * s, 30.0 * s, 28.0 * s)(x, y);
        inside.min(y - 30.0 * s + 0.5)
    });
    let lip = (at.0 + (2.0 * s) as u32, at.1 + (28.0 * s) as u32);
    let lip_size = (edge - (4.0 * s) as u32, ((4.0 * s) as u32).max(1));
    panel(
        buf,
        size,
        (lip.0, lip.1, lip_size.0, lip_size.1),
        1.0,
        0xffff_9d6b,
        |_| 1.0,
    );
}

/// Ridges of a finger, as a 22 px sign.
fn finger(buf: &mut [u8], size: Size, at: (u32, u32), color: u32) {
    shape(buf, size, at, (22, 24), color, |x, y| {
        let (dx, dy) = (x - 11.0, y - 11.0);
        let far = if dy > 0.0 {
            dx.abs()
        } else {
            (dx * dx + dy * dy).sqrt()
        };
        let bottom = 22.0 - dx.abs() * 0.7;
        [1.5f32, 5.0, 8.5]
            .iter()
            .map(|ring| 1.3 - (far - ring).abs())
            .fold(0.0, f32::max)
            .min(bottom - y)
    });
}

pub fn paint(buf: &mut [u8], page: &Page, reader: bool, now: DateTime<Local>, style: &PanelStyle) {
    let size = page.size;
    let (w, h) = size;

    // Left: whose page this is (crisp vector type with subtle dark-blue drop shadow).
    let right = (w / 2).saturating_sub(GAP);
    let title_px = if w < 900 { 24.0 } else { 34.0 };
    let mark = if h < 600 { 56 } else { 84 };
    let total = mark + 12 + (title_px as u32) + 10 + LINE;
    let top = (h / 2).saturating_sub(total / 2 + 6);
    bowl(buf, size, (right.saturating_sub(mark), top), mark);
    let name_w = rice_text_width_sized("RiceBowl", title_px, style);
    let name_x = right.saturating_sub(name_w);
    let name_y = top + mark + 12;
    draw_rice_text_sized(buf, w, h, name_x + 1, name_y + 2, title_px, "RiceBowl", 0x5500_1858, style);
    draw_rice_text_sized(buf, w, h, name_x, name_y, title_px, "RiceBowl", WHITE, style);
    let call = t("To continue, type your password");
    let x = right.saturating_sub(rice_text_width(call, style));
    draw_rice_text(buf, w, h, x, name_y + (title_px as u32) + 10, call, PALE, style);

    // Right: the user on a band that fades into the page.
    let (ux, uy) = user(size);
    let (fx, fy, fw, fh) = field(size);
    let band_w = (w - ux).min(fx + fw + BUTTON + 40 - ux) + 12;
    let band = (ux - 14, uy - 14, band_w, fy + fh + 32 - uy);
    panel(buf, size, band, 8.0, 0xff00_309c, |x| 0.62 * (1.0 - x));
    let frame = (ux - 3, uy - 3, PICTURE + 6, PICTURE + 6);
    panel(buf, size, frame, 6.0, 0xffff_dc6b, |_| 1.0);
    let tile = (ux, uy, PICTURE, PICTURE);
    panel(buf, size, tile, 3.0, 0xff3f_78d8, |_| 1.0);
    match page.avatar {
        Some(picture) => {
            crate::lock_screen::blit_avatar(buf, w, h, ux, uy, PICTURE, false, picture);
        }
        None => {
            let r = PICTURE as f32 / 2.0;
            let edge = PICTURE as f32;
            shape(buf, size, (ux, uy), (PICTURE, PICTURE), WHITE, |x, y| {
                let body = round(r, edge, edge * 0.38)(x, y);
                round(r, edge * 0.36, edge * 0.19)(x, y).max(body)
            });
        }
    }
    let user_px = 22.0_f32;
    draw_rice_text_sized(buf, w, h, fx + 1, uy + 1, user_px, page.username, 0x5500_1858, style);
    draw_rice_text_sized(buf, w, h, fx, uy, user_px, page.username, WHITE, style);
    let label_y = uy + (user_px as u32) + 6;
    let label = t("Type your password");
    draw_rice_text(buf, w, h, fx, label_y, label, WHITE, style);

    panel(buf, size, (fx, fy, fw, fh), 4.0, 0xff1c_3f94, |_| 1.0);
    let inner = (fx + 1, fy + 1, fw - 2, fh - 2);
    panel(buf, size, inner, 3.0, WHITE, |_| 1.0);
    let room = (fw - 20) / 9;
    for dot in 0..(page.typed as u32).min(room) {
        small_disc(buf, size, (fx + 10 + dot * 9, fy + fh / 2 - 3));
    }
    if page.typed == 0 {
        fill_rect(buf, w, h, fx + 9, fy + 7, 1, fh - 14, 0xff1a_1a1a);
    }

    // The green arrow.
    let bx = fx + fw + 8;
    let whole = (bx, fy, BUTTON, BUTTON);
    panel(buf, size, whole, 5.0, WHITE, |_| 1.0);
    for row in 0..BUTTON - 2 {
        let color = mix(0xff63_c95a, 0xff23_8b1e, row as f32 / BUTTON as f32);
        let inset = u32::from(!(2..=BUTTON - 5).contains(&row)) * 2;
        fill_rect(
            buf,
            w,
            h,
            bx + 1 + inset,
            fy + 1 + row,
            BUTTON - 2 - 2 * inset,
            1,
            color,
        );
    }
    let (ax, ay) = (bx + 8, fy + BUTTON / 2 - 1);
    fill_rect(buf, w, h, ax, ay, 14, 3, WHITE);
    for step in 0..6 {
        fill_rect(buf, w, h, ax + 12 - step, ay - step, 3, 3, WHITE);
        fill_rect(buf, w, h, ax + 12 - step, ay + step, 3, 3, WHITE);
    }

    let note = note(page);
    let note_y = fy + fh + 26;
    let ink = if page.alert || page.caps_lock {
        WARNING
    } else {
        WHITE
    };
    if reader {
        finger(buf, size, (ux + PICTURE - 24, note_y - 4), PALE);
        let hint = t("or put your finger on the reader");
        draw_rice_text(buf, w, h, fx, note_y, hint, PALE, style);
        draw_rice_text(buf, w, h, fx, note_y + LINE + 6, note, ink, style);
    } else {
        draw_rice_text(buf, w, h, fx, note_y, note, ink, style);
    }

    // Lower bar: the time (crisp vector type).
    let bar = bar_height(h);
    let clock = now.format("%H:%M").to_string();
    let date = ui_language::session().long_date(now.date_naive());
    let edge = (w / 40).max(14);
    let clock_px = 24.0_f32;
    let clock_w = rice_text_width_sized(&clock, clock_px, style);
    let date_w = rice_text_width(&date, style);
    let y = h.saturating_sub(bar) + (bar.saturating_sub((clock_px as u32) + LINE + 4)) / 2;
    let clock_x = w.saturating_sub(clock_w + edge);
    draw_rice_text_sized(buf, w, h, clock_x + 1, y + 1, clock_px, &clock, 0x5500_1858, style);
    draw_rice_text_sized(buf, w, h, clock_x, y, clock_px, &clock, WHITE, style);
    let x = w.saturating_sub(date_w + edge);
    draw_rice_text(buf, w, h, x, y + (clock_px as u32) + 4, &date, PALE, style);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn page(size: Size, typed: usize) -> Page<'static> {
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
    fn the_page_fits_small_and_large_screens() {
        let style = crate::recipe::load("xp-luna-columns").unwrap();
        for size in [(800, 480), (1280, 800), (1920, 1080), (1003, 601)] {
            let blank = background(size.0, size.1);
            let (mut empty, mut typed) = (blank.clone(), blank.clone());
            paint(&mut empty, &page(size, 0), false, Local::now(), &style);
            paint(&mut typed, &page(size, 200), false, Local::now(), &style);
            assert!(empty != blank && typed != empty);
            let (x, y, w, h) = field(size);
            assert!(x + w + 8 + BUTTON <= size.0, "{size:?}");
            assert!(y + h + 60 < size.1 - bar_height(size.1), "{size:?}");
        }
    }

    #[test]
    fn the_finger_is_offered_only_with_a_working_reader() {
        let style = crate::recipe::load("xp-luna-columns").unwrap();
        let size = (1280, 800);
        let now = Local::now();
        let blank = background(size.0, size.1);
        let (mut with, mut without) = (blank.clone(), blank);
        paint(&mut with, &page(size, 0), true, now, &style);
        paint(&mut without, &page(size, 0), false, now, &style);
        assert_ne!(with, without);
    }

    #[test]
    fn only_the_arrow_submits() {
        let size = (1280, 800);
        let (x, y, w, h) = field(size);
        let middle = f64::from(y + h / 2);
        assert!(submit_hit(size, f64::from(x + w + 20), middle));
        assert!(!submit_hit(size, f64::from(x + 20), middle));
        assert!(!submit_hit(size, f64::NAN, middle));
    }
}
