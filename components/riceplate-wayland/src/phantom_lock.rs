//! Noir-Comic lock screen overlay for the Phantom rice.
//!
//! Draws high-contrast ransom-note alternating crimson/white/obsidian clock
//! tiles, skewed top-right status tags, and a sharp double-bordered passcode
//! prompt over the wallpaper or diagonal crimson backdrop.

use crate::raster::{fill_rect, fill_rounded_rect, with_paint_zoom};
use crate::text_render::{draw_rice_text, rice_text_width};
use crate::win10_lock::Page;
use crate::PanelStyle;
use chrono::{DateTime, Local, Timelike};

const INK: u32 = 0xff0a_0a0c;
const CRIMSON: u32 = 0xffd9_0416;
const WHITE: u32 = 0xffff_ffff;
const MUTED: u32 = 0xffb8_b8c0;
const ERR: u32 = 0xffff_4d58;

fn outline(canvas: &mut [u8], w: u32, h: u32, (x, y, rw, rh): (u32, u32, u32, u32), color: u32) {
    fill_rect(canvas, w, h, x, y, rw, 1, color);
    fill_rect(canvas, w, h, x, y + rh.saturating_sub(1), rw, 1, color);
    fill_rect(canvas, w, h, x, y, 1, rh, color);
    fill_rect(canvas, w, h, x + rw.saturating_sub(1), y, 1, rh, color);
}

fn fill_slash_bar(canvas: &mut [u8], w: u32, h: u32, (x, y, bw, bh): (u32, u32, u32, u32), skew: u32, color: u32) {
    for row in 0..bh {
        let shift = (bh.saturating_sub(row) * skew) / bh.max(1);
        let rx = x.saturating_add(shift);
        if rx < w && y + row < h {
            fill_rect(canvas, w, h, rx, y + row, bw.min(w.saturating_sub(rx)), 1, color);
        }
    }
}

pub fn paint(canvas: &mut [u8], page: &Page<'_>, now: DateTime<Local>, style: &PanelStyle) {
    let (w, h) = page.size;
    if w < 120 || h < 120 {
        return;
    }

    // 1. Top-left ransom-note alternating clock tiles (HH:MM)
    let clock = format!("{:02}:{:02}", now.hour(), now.minute());
    let tiles = [
        (CRIMSON, WHITE),
        (WHITE, INK),
        (INK, WHITE),
        (CRIMSON, WHITE),
        (WHITE, INK),
    ];
    let tile_w = 46u32;
    let tile_h = 62u32;
    let gap = 6u32;
    let base_x = 36u32;
    let base_y = 32u32;
    for (idx, ch) in clock.chars().enumerate() {
        let (bg, fg) = tiles[idx % tiles.len()];
        let tx = base_x + idx as u32 * (tile_w + gap);
        let ty = base_y + if idx % 2 == 0 { 0 } else { 5 };
        fill_slash_bar(canvas, w, h, (tx.saturating_sub(2), ty.saturating_sub(2), tile_w + 4, tile_h + 4), 8, WHITE);
        fill_slash_bar(canvas, w, h, (tx, ty, tile_w, tile_h), 8, bg);
        let s = ch.to_string();
        let gw = rice_text_width(&s, style) * 3;
        let gx = tx + 4 + tile_w.saturating_sub(gw) / 2;
        with_paint_zoom(3, || {
            draw_rice_text(canvas, w / 3, h / 3, gx / 3, (ty + 10) / 3, &s, fg, style);
        });
    }
    // Date banner underneath clock
    let date_text = now.format("%a %d/%m").to_string().to_uppercase();
    let dw = rice_text_width(&date_text, style) + 28;
    fill_slash_bar(canvas, w, h, (base_x, base_y + tile_h + 14, dw, 26), 6, WHITE);
    fill_slash_bar(canvas, w, h, (base_x + 2, base_y + tile_h + 16, dw.saturating_sub(4), 22), 6, CRIMSON);
    draw_rice_text(canvas, w, h, base_x + 16, base_y + tile_h + 20, &date_text, WHITE, style);

    // 2. Top-right skewed status tags
    let tag = "SECURE SESSION";
    let tw = rice_text_width(tag, style) + 26;
    let tx = w.saturating_sub(tw + 32);
    fill_slash_bar(canvas, w, h, (tx, 32, tw, 26), 6, WHITE);
    fill_slash_bar(canvas, w, h, (tx + 2, 34, tw.saturating_sub(4), 22), 6, INK);
    draw_rice_text(canvas, w, h, tx + 14, 38, tag, WHITE, style);
    if page.caps_lock {
        let caps = "CAPS LOCK";
        let cw = rice_text_width(caps, style) + 24;
        let cx = w.saturating_sub(cw + 32);
        fill_slash_bar(canvas, w, h, (cx, 66, cw, 24), 6, WHITE);
        fill_slash_bar(canvas, w, h, (cx + 2, 68, cw.saturating_sub(4), 20), 6, CRIMSON);
        draw_rice_text(canvas, w, h, cx + 13, 71, caps, WHITE, style);
    }

    // 3. Bottom-center Noir-Comic passcode card
    let card_w = 380u32.min(w.saturating_sub(48));
    let card_h = 128u32;
    let card_x = (w - card_w) / 2;
    let card_y = h.saturating_sub(card_h + 72);

    // White + crimson comic double border
    fill_rect(canvas, w, h, card_x, card_y, card_w, card_h, WHITE);
    fill_rect(canvas, w, h, card_x + 2, card_y + 2, card_w - 4, card_h - 4, CRIMSON);
    fill_rect(canvas, w, h, card_x + 4, card_y + 4, card_w - 8, card_h - 8, INK);

    // Stark white username header bar
    fill_rect(canvas, w, h, card_x + 4, card_y + 4, card_w - 8, 28, WHITE);
    let user_label = page.username.to_uppercase();
    draw_rice_text(canvas, w, h, card_x + 16, card_y + 11, &user_label, INK, style);

    // Password input field + dots
    let field_x = card_x + 18;
    let field_y = card_y + 48;
    let field_w = card_w - 118;
    let field_h = 34;
    fill_rect(canvas, w, h, field_x, field_y, field_w, field_h, 0xff16_161c);
    outline(canvas, w, h, (field_x, field_y, field_w, field_h), WHITE);

    let max_dots = ((field_w.saturating_sub(20)) / 14) as usize;
    let shown_dots = page.typed.min(max_dots);
    for i in 0..shown_dots {
        let dx = field_x + 12 + i as u32 * 14;
        fill_rounded_rect(canvas, w, h, dx, field_y + 12, 9, 9, 4, WHITE);
    }

    // Crimson SUBMIT pill
    let sub_x = field_x + field_w + 10;
    let sub_w = 72u32;
    fill_rect(canvas, w, h, sub_x, field_y, sub_w, field_h, CRIMSON);
    outline(canvas, w, h, (sub_x, field_y, sub_w, field_h), WHITE);
    let sub_txt = "ENTER";
    let sw = rice_text_width(sub_txt, style);
    draw_rice_text(canvas, w, h, sub_x + sub_w.saturating_sub(sw) / 2, field_y + 10, sub_txt, WHITE, style);

    // Status / error message
    if !page.status.is_empty() {
        let color = if page.alert { ERR } else { MUTED };
        draw_rice_text(canvas, w, h, field_x, card_y + 96, page.status, color, style);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paints_phantom_lock_at_multiple_sizes() {
        let style = crate::recipe::load("classic").expect("builtin");
        for (w, h) in [(1920u32, 1080u32), (1024u32, 768u32)] {
            let mut canvas = vec![0u8; (w * h * 4) as usize];
            let page = Page {
                size: (w, h),
                username: "simon",
                typed: 5,
                status: "Checking…",
                alert: false,
                caps_lock: true,
                avatar: None,
            };
            paint(&mut canvas, &page, Local::now(), &style);
            // Crimson (BGRA: 0x16, 0x04, 0xd9, 0xff) and white must both appear.
            assert!(canvas.chunks(4).any(|p| p == [0x16, 0x04, 0xd9, 0xff]));
            assert!(canvas.chunks(4).any(|p| p == [0xff, 0xff, 0xff, 0xff]));
        }
    }
}
