//! Meridian lock screen: the blurred wallpaper, the date and a large clock at
//! the top centre, and at the bottom the round picture, the name and a slim
//! translucent password pill with a hint under it (the macOS layout, drawn
//! with original artwork). Painting only; `lock_screen` owns the session lock
//! and authentication.

use crate::lock_screen::blit_avatar;
use crate::recipe::PanelStyle;
use crate::text_render::{draw_rice_text, draw_rice_text_sized, rice_text_width, rice_text_width_sized};
use crate::ui_language::{self, t};
use crate::win10_lock::{note, Page, LINE};
use chrono::{DateTime, Local};

const PILL_W: u32 = 220;
const PILL_H: u32 = 30;

/// Blend white over the page in an antialiased rounded rectangle (the lock
/// surface is opaque, so translucency is mixed here, not left to the compositor).
fn veil(buf: &mut [u8], (w, h): (u32, u32), (x, y, rw, rh): (u32, u32, u32, u32), alpha: u32) {
    let r = (rh / 2).min(rw / 2) as f32;
    let max_x = (x + rw).min(w);
    let max_y = (y + rh).min(h);
    for py in y..max_y {
        for px in x..max_x {
            let (dx, dy) = ((px - x) as f32 + 0.5, (py - y) as f32 + 0.5);
            let cx = dx.clamp(r, rw as f32 - r);
            let cy = dy.clamp(r, rh as f32 - r);
            let dist = ((dx - cx).powi(2) + (dy - cy).powi(2)).sqrt();
            let cov = (r + 0.5 - dist).clamp(0.0, 1.0);
            if cov <= 0.0 {
                continue;
            }
            let a = ((alpha as f32) * cov).round() as u32;
            let at = ((py * w + px) * 4) as usize;
            for channel in &mut buf[at..at + 3] {
                *channel = ((u32::from(*channel) * (255 - a) + 255 * a) / 255) as u8;
            }
            buf[at + 3] = 255;
        }
    }
}

/// Subtle 1px translucent white inner rim around a rounded rectangle.
fn veil_rim(buf: &mut [u8], (w, h): (u32, u32), (x, y, rw, rh): (u32, u32, u32, u32), alpha: u32) {
    let r = (rh / 2).min(rw / 2) as f32;
    let max_x = (x + rw).min(w);
    let max_y = (y + rh).min(h);
    for py in y..max_y {
        for px in x..max_x {
            let (dx, dy) = ((px - x) as f32 + 0.5, (py - y) as f32 + 0.5);
            let cx = dx.clamp(r, rw as f32 - r);
            let cy = dy.clamp(r, rh as f32 - r);
            let dist = ((dx - cx).powi(2) + (dy - cy).powi(2)).sqrt();
            let ring = (1.0 - (dist - (r - 0.5)).abs()).clamp(0.0, 1.0);
            if ring <= 0.0 {
                continue;
            }
            let a = ((alpha as f32) * ring).round() as u32;
            let at = ((py * w + px) * 4) as usize;
            for channel in &mut buf[at..at + 3] {
                *channel = ((u32::from(*channel) * (255 - a) + 255 * a) / 255) as u8;
            }
            buf[at + 3] = 255;
        }
    }
}

/// Avatar size and its top edge: the picture sits in the lower third.
fn column((_, h): (u32, u32)) -> (u32, u32) {
    let avatar = if h < 700 { 64 } else { 84 };
    let below = avatar + 12 + LINE + 14 + PILL_H + 16 + LINE;
    (avatar, h.saturating_sub(below + h / 9))
}

/// The password pill: x, y, width, height (the arrow is its right end).
pub fn field(size: (u32, u32)) -> (u32, u32, u32, u32) {
    let (avatar, top) = column(size);
    let x = size.0.saturating_sub(PILL_W) / 2;
    (x, top + avatar + 12 + LINE + 14, PILL_W, PILL_H)
}

pub fn paint(buf: &mut [u8], page: &Page, reader: bool, now: DateTime<Local>, style: &PanelStyle) {
    let (w, h) = page.size;
    // Date over the time, both centred at the top with crisp vector type.
    let date_px = if h < 700 { 16.0 } else { 22.0 };
    let date = ui_language::session().long_date(now.date_naive());
    let year = now.format("%Y").to_string();
    let date = date.trim_end_matches(&year).trim_end_matches([' ', ',']);
    let date_w = rice_text_width_sized(date, date_px, style);
    let top = h / 14;
    let date_x = w.saturating_sub(date_w) / 2;
    draw_rice_text_sized(buf, w, h, date_x, top + 1, date_px, date, 0x5500_0000, style);
    draw_rice_text_sized(buf, w, h, date_x, top, date_px, date, 0xeeff_ffff, style);

    let clock_px = if h < 700 { 56.0 } else { 88.0 };
    let clock = now.format("%H:%M").to_string();
    let clock_w = rice_text_width_sized(&clock, clock_px, style);
    let clock_x = w.saturating_sub(clock_w) / 2;
    let clock_y = top + (date_px as u32) + 8;
    draw_rice_text_sized(buf, w, h, clock_x, clock_y + 2, clock_px, &clock, 0x5500_0000, style);
    draw_rice_text_sized(buf, w, h, clock_x, clock_y, clock_px, &clock, 0xffff_ffff, style);

    // Picture and name.
    let (avatar, av_y) = column(page.size);
    let av_x = w.saturating_sub(avatar) / 2;
    veil(buf, (w, h), (av_x, av_y, avatar, avatar), 96);
    veil_rim(buf, (w, h), (av_x, av_y, avatar, avatar), 85);
    if let Some(picture) = page.avatar {
        blit_avatar(buf, w, h, av_x, av_y, avatar, true, picture);
    } else {
        let initial = page
            .username
            .chars()
            .next()
            .unwrap_or('?')
            .to_uppercase()
            .to_string();
        let init_px = if h < 700 { 26.0 } else { 32.0 };
        let iw = rice_text_width_sized(&initial, init_px, style);
        draw_rice_text_sized(
            buf,
            w,
            h,
            av_x + avatar.saturating_sub(iw) / 2,
            av_y + avatar.saturating_sub(init_px as u32) / 2,
            init_px,
            &initial,
            0xffff_ffff,
            style,
        );
    }
    let name_w = rice_text_width(page.username, style);
    let name_x = w.saturating_sub(name_w) / 2;
    draw_rice_text(buf, w, h, name_x, av_y + avatar + 13, page.username, 0x5500_0000, style);
    draw_rice_text(buf, w, h, name_x, av_y + avatar + 12, page.username, 0xffff_ffff, style);

    // Password pill with the arrow at its end once something is typed.
    let (px, py, pw, ph) = field(page.size);
    veil(buf, (w, h), (px, py, pw, ph), 72);
    veil_rim(buf, (w, h), (px, py, pw, ph), 65);
    if page.typed == 0 {
        let hint = t("Enter Password");
        let hw = rice_text_width(hint, style);
        draw_rice_text(
            buf,
            w,
            h,
            px + pw.saturating_sub(hw) / 2,
            py + 8,
            hint,
            0xffe8_ecf2,
            style,
        );
    } else {
        let dots = "•".repeat(page.typed.min(18));
        draw_rice_text(buf, w, h, px + 14, py + 8, &dots, 0xffff_ffff, style);
        veil(buf, (w, h), (px + pw - ph + 4, py + 4, ph - 8, ph - 8), 80);
        draw_rice_text(buf, w, h, px + pw - ph + 9, py + 7, "→", 0xffff_ffff, style);
    }

    // One line under the pill: an error or Caps Lock first, else the hint.
    let message = note(page);
    let (line, ink) = if !message.is_empty() {
        (message, 0xffff_d166)
    } else if reader {
        (
            t("Touch the fingerprint reader or enter your password"),
            0xddff_ffff,
        )
    } else {
        ("", 0)
    };
    if !line.is_empty() {
        let lw = rice_text_width(line, style);
        draw_rice_text(
            buf,
            w,
            h,
            w.saturating_sub(lw) / 2,
            py + ph + 16,
            line,
            ink,
            style,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pill_is_centred_in_the_lower_part_and_on_screen() {
        for size in [(1024_u32, 768_u32), (1366, 768), (1920, 1080), (800, 480)] {
            let (x, y, w, h) = field(size);
            assert!(size.0 - (x * 2 + w) <= 1);
            assert!(y > size.1 / 2, "{size:?}");
            assert!(y + h + 2 * LINE < size.1, "{size:?}");
        }
    }

    #[test]
    fn paints_clock_picture_and_pill() {
        let style = crate::recipe::load("meridian").unwrap();
        let (w, h) = (1280_u32, 800_u32);
        let blank = vec![0x20_u8; (w * h * 4) as usize];
        let mut canvas = blank.clone();
        let page = Page {
            size: (w, h),
            username: "simon",
            typed: 3,
            status: "",
            alert: false,
            caps_lock: false,
            avatar: None,
        };
        paint(&mut canvas, &page, true, Local::now(), &style);
        let row = |y: u32| &canvas[(y * w * 4) as usize..((y + 1) * w * 4) as usize];
        let blank_row = &blank[..(w * 4) as usize];
        assert_ne!(row(h / 14 + 3 * LINE), blank_row, "clock missing");
        let (_, py, _, ph) = field((w, h));
        assert_ne!(row(py + ph / 2), blank_row, "pill missing");
    }
}
