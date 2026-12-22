//! Noir-Comic lock screen overlay for the Phantom rice.
//!
//! Draws anti-aliased diagonal crimson/obsidian corner slashes, crisp comic
//! stars, Anton ransom-note alternating clock tiles, skewed status tags, and a
//! Confidant-style double-bordered passcode card with diamond avatar over the
//! wallpaper or crimson backdrop.

use crate::meridian_glyphs::{paint as paint_shapes, Shape};
use crate::phantom_assets;
use crate::raster::fill_rect;
use crate::text_render::{draw_rice_text, rice_text_width};
use crate::win10_lock::Page;
use crate::PanelStyle;
use chrono::{DateTime, Local, Timelike};

const INK: u32 = 0xff0a_0a0c;
const INK_SOFT: u32 = 0xff16_161c;
const CRIMSON: u32 = 0xffd9_0416;
const CRIMSON_HI: u32 = 0xffff_1e2d;
const WHITE: u32 = 0xffff_ffff;
const MUTED: u32 = 0xffc8_c8d2;
const ERR: u32 = 0xffff_5a66;

fn fill_poly(canvas: &mut [u8], w: u32, h: u32, pts: &[(f32, f32)], color: u32, alpha: f32) {
    if pts.len() < 3 || alpha <= 0.0 {
        return;
    }
    paint_shapes(
        canvas,
        w,
        h,
        &[Shape::Poly(pts.to_vec())],
        color | 0xff00_0000,
        alpha,
    );
}

fn fill_slant_rect(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    (x, y, bw, bh): (f32, f32, f32, f32),
    skew: f32,
    color: u32,
    alpha: f32,
) {
    fill_poly(
        canvas,
        w,
        h,
        &[
            (x + skew, y),
            (x + bw + skew, y),
            (x + bw, y + bh),
            (x, y + bh),
        ],
        color,
        alpha,
    );
}

fn fill_tilted_rect(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    (x, y, bw, bh): (f32, f32, f32, f32),
    skew_x: f32,
    tilt_y: f32,
    color: u32,
    alpha: f32,
) {
    fill_poly(
        canvas,
        w,
        h,
        &[
            (x + skew_x, y),
            (x + bw + skew_x, y - tilt_y),
            (x + bw, y + bh - tilt_y),
            (x, y + bh),
        ],
        color,
        alpha,
    );
}

fn draw_star(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    (cx, cy): (f32, f32),
    (r_out, r_in): (f32, f32),
    angle_deg: f32,
    color: u32,
    alpha: f32,
) {
    let mut pts = Vec::with_capacity(10);
    for i in 0..10 {
        let a = (angle_deg + i as f32 * 36.0).to_radians();
        let r = if i % 2 == 0 { r_out } else { r_in };
        pts.push((cx + a.cos() * r, cy + a.sin() * r));
    }
    fill_poly(canvas, w, h, &pts, color, alpha);
}

fn draw_diamond(canvas: &mut [u8], w: u32, h: u32, (cx, cy): (f32, f32), r: f32, color: u32) {
    fill_poly(
        canvas,
        w,
        h,
        &[(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
        color,
        1.0,
    );
}

fn draw_anton_or_fallback(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    (x, y): (i32, i32),
    text: &str,
    size: f32,
    fg: u32,
    outline_px: i32,
    outline: u32,
    style: &PanelStyle,
) -> i32 {
    let drawn = phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (x, y),
        text,
        size,
        fg,
        outline_px,
        outline,
    );
    if drawn > 0 {
        drawn
    } else {
        draw_rice_text(
            canvas,
            w,
            h,
            x.max(0) as u32,
            y.max(0) as u32,
            text,
            fg,
            style,
        );
        rice_text_width(text, style) as i32
    }
}

pub fn paint(canvas: &mut [u8], page: &Page<'_>, now: DateTime<Local>, style: &PanelStyle) {
    let (w, h) = page.size;
    if w < 120 || h < 120 {
        return;
    }
    let wf = w as f32;
    let hf = h as f32;

    // 0. Subtle dark scrim + dramatic Noir-Comic diagonal corner slashes.
    fill_poly(
        canvas,
        w,
        h,
        &[(0.0, 0.0), (wf, 0.0), (wf, hf), (0.0, hf)],
        INK,
        0.34,
    );

    // Top-left diagonal obsidian/crimson wing behind the clock.
    fill_poly(
        canvas,
        w,
        h,
        &[(0.0, 0.0), (410.0, 0.0), (318.0, 178.0), (0.0, 212.0)],
        INK,
        0.72,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(0.0, 0.0), (400.0, 0.0), (310.0, 170.0), (0.0, 202.0)],
        WHITE,
        0.92,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(0.0, 0.0), (392.0, 0.0), (304.0, 164.0), (0.0, 194.0)],
        INK,
        0.95,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(0.0, 0.0), (204.0, 0.0), (112.0, 186.0), (0.0, 194.0)],
        CRIMSON,
        0.94,
    );
    // White speed stripe splitting the crimson wedge.
    fill_poly(
        canvas,
        w,
        h,
        &[(194.0, 0.0), (208.0, 0.0), (116.0, 186.0), (102.0, 186.0)],
        WHITE,
        1.0,
    );

    // Bottom-right diagonal crimson accent slash for balance.
    fill_poly(
        canvas,
        w,
        h,
        &[(wf - 260.0, hf), (wf, hf - 180.0), (wf, hf)],
        CRIMSON,
        0.85,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[
            (wf - 274.0, hf),
            (wf, hf - 190.0),
            (wf, hf - 178.0),
            (wf - 258.0, hf),
        ],
        WHITE,
        0.95,
    );

    // Crisp anti-aliased comic star accents.
    draw_star(canvas, w, h, (356.0, 42.0), (18.0, 7.0), -18.0, WHITE, 0.96);
    draw_star(
        canvas,
        w,
        h,
        (356.0, 42.0),
        (10.5, 4.0),
        -18.0,
        CRIMSON,
        1.0,
    );
    draw_star(canvas, w, h, (322.0, 96.0), (10.0, 4.0), 12.0, WHITE, 0.85);
    draw_star(
        canvas,
        w,
        h,
        (wf - 54.0, hf - 48.0),
        (20.0, 7.8),
        -12.0,
        WHITE,
        0.92,
    );
    draw_star(
        canvas,
        w,
        h,
        (wf - 54.0, hf - 48.0),
        (11.5, 4.4),
        -12.0,
        INK,
        1.0,
    );

    // 1. Top-left Anton ransom-note alternating clock tiles (HH:MM).
    let clock = format!("{:02}:{:02}", now.hour(), now.minute());
    let tile_palette = [
        (CRIMSON, WHITE, INK),
        (WHITE, INK, WHITE),
        (INK, WHITE, INK),
        (CRIMSON, WHITE, INK),
        (WHITE, INK, WHITE),
    ];
    let tile_w = 50.0f32;
    let tile_h = 74.0f32;
    let gap = 7.0f32;
    let base_x = 34.0f32;
    let base_y = 28.0f32;
    for (idx, ch) in clock.chars().enumerate() {
        let (bg, fg, out) = tile_palette[idx % tile_palette.len()];
        let is_colon = ch == ':';
        let cw_tile = if is_colon { 26.0 } else { tile_w };
        let offset_x: f32 = clock
            .chars()
            .take(idx)
            .map(|c| if c == ':' { 26.0 + gap } else { tile_w + gap })
            .sum();
        let tx = base_x + offset_x;
        let ty = base_y + if idx % 2 == 0 { 0.0 } else { 7.0 };
        let tilt = if idx % 2 == 0 { 4.0 } else { -3.0 };
        // Hard drop shadow + thick white/black comic border.
        fill_tilted_rect(
            canvas,
            w,
            h,
            (tx + 5.0, ty + 6.0, cw_tile, tile_h),
            10.0,
            tilt,
            INK,
            0.95,
        );
        fill_tilted_rect(
            canvas,
            w,
            h,
            (tx - 3.0, ty - 3.0, cw_tile + 6.0, tile_h + 6.0),
            10.0,
            tilt,
            WHITE,
            1.0,
        );
        fill_tilted_rect(canvas, w, h, (tx, ty, cw_tile, tile_h), 10.0, tilt, bg, 1.0);
        let s = ch.to_string();
        let font_sz = 56.0f32;
        let gw = phantom_assets::measure_display_text(&s, font_sz) as f32;
        let gx = (tx + 5.0 + (cw_tile - gw) * 0.5).round() as i32;
        let gy = (ty + 7.0 - tilt * 0.25).round() as i32;
        draw_anton_or_fallback(canvas, (w, h), (gx, gy), &s, font_sz, fg, 2, out, style);
    }

    // Skewed crimson date ribbon underneath clock.
    let date_text = now.format("%A  //  %d %b").to_string().to_uppercase();
    let dw = (phantom_assets::measure_display_text(&date_text, 19.0) + 40).max(160) as f32;
    let date_y = base_y + tile_h + 24.0;
    fill_slant_rect(
        canvas,
        w,
        h,
        (base_x + 4.0, date_y + 4.0, dw, 32.0),
        10.0,
        INK,
        0.95,
    );
    fill_slant_rect(
        canvas,
        w,
        h,
        (base_x - 2.0, date_y - 2.0, dw + 4.0, 36.0),
        10.0,
        WHITE,
        1.0,
    );
    fill_slant_rect(canvas, w, h, (base_x, date_y, dw, 32.0), 10.0, CRIMSON, 1.0);
    draw_anton_or_fallback(
        canvas,
        (w, h),
        ((base_x + 22.0) as i32, (date_y + 5.0) as i32),
        &date_text,
        19.0,
        WHITE,
        2,
        INK,
        style,
    );

    // 2. Top-right skewed obsidian/white status chips.
    let mut tag_y = 30.0f32;
    let draw_chip = |canvas: &mut [u8], y: f32, text: &str, bg: u32, accent: u32| {
        let tw = (phantom_assets::measure_display_text(text, 16.0) + 34).max(110) as f32;
        let tx = wf - tw - 36.0;
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx + 3.0, y + 4.0, tw, 28.0),
            10.0,
            accent,
            0.95,
        );
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx - 2.0, y - 2.0, tw + 4.0, 32.0),
            10.0,
            WHITE,
            1.0,
        );
        fill_slant_rect(canvas, w, h, (tx, y, tw, 28.0), 10.0, bg, 0.96);
        draw_anton_or_fallback(
            canvas,
            (w, h),
            ((tx + 18.0) as i32, (y + 4.0) as i32),
            text,
            16.0,
            WHITE,
            1,
            INK,
            style,
        );
    };
    if let crate::power::PowerStatus::Battery { percent, charging } =
        crate::power::PowerStatus::current()
    {
        let battery = crate::ui_language::t("Battery").to_uppercase();
        let ptag = if charging {
            format!("{battery} {percent}% // CHG")
        } else {
            format!("{battery} {percent}%")
        };
        draw_chip(canvas, tag_y, &ptag, INK, CRIMSON);
        tag_y += 38.0;
    }
    draw_chip(canvas, tag_y, "SECURE SESSION", INK, CRIMSON);
    if page.caps_lock {
        draw_chip(canvas, tag_y + 38.0, "CAPS LOCK ON", CRIMSON_HI, INK);
    }

    // 3. Bottom-center slanted comic passcode card.
    let card_w = 500.0f32.min((wf - 56.0).max(280.0));
    let card_h = 152.0f32;
    let card_x = ((wf - card_w) * 0.5).max(16.0);
    let card_y = (hf - card_h - 68.0).max(160.0);

    // Hard offset shadow + triple comic border (black -> white -> crimson -> obsidian).
    fill_tilted_rect(
        canvas,
        w,
        h,
        (card_x + 10.0, card_y + 10.0, card_w, card_h),
        14.0,
        5.0,
        INK,
        0.88,
    );
    fill_tilted_rect(
        canvas,
        w,
        h,
        (card_x - 4.0, card_y - 4.0, card_w + 8.0, card_h + 8.0),
        14.0,
        5.0,
        WHITE,
        1.0,
    );
    fill_tilted_rect(
        canvas,
        w,
        h,
        (card_x - 1.0, card_y - 1.0, card_w + 2.0, card_h + 2.0),
        14.0,
        5.0,
        CRIMSON,
        1.0,
    );
    fill_tilted_rect(
        canvas,
        w,
        h,
        (card_x + 3.0, card_y + 3.0, card_w - 6.0, card_h - 6.0),
        14.0,
        5.0,
        INK,
        0.96,
    );

    // Diagonal crimson header ribbon across the top of the card.
    fill_tilted_rect(
        canvas,
        w,
        h,
        (card_x + 3.0, card_y + 3.0, card_w - 6.0, 34.0),
        14.0,
        5.0,
        CRIMSON,
        1.0,
    );
    // White speed edge underneath header ribbon.
    fill_tilted_rect(
        canvas,
        w,
        h,
        (card_x + 3.0, card_y + 37.0, card_w - 6.0, 3.0),
        14.0,
        5.0,
        WHITE,
        1.0,
    );

    // Protruding diamond profile avatar (`~/.face` or crimson emblem fallback) on left edge.
    let av_cx = card_x + 28.0;
    let av_cy = card_y + 74.0;
    let av_r = 46.0f32;
    draw_diamond(canvas, w, h, (av_cx + 4.0, av_cy + 4.0), av_r + 5.0, INK);
    draw_diamond(canvas, w, h, (av_cx, av_cy), av_r + 5.0, WHITE);
    draw_diamond(canvas, w, h, (av_cx, av_cy), av_r + 1.0, CRIMSON);
    draw_diamond(canvas, w, h, (av_cx, av_cy), av_r - 3.0, INK_SOFT);
    if let Some(face) = phantom_assets::load_profile_face() {
        phantom_assets::blit_face_diamond(canvas, (w, h), (av_cx, av_cy), av_r - 3.0, &face);
    } else {
        draw_star(canvas, w, h, (av_cx, av_cy), (22.0, 8.5), -18.0, WHITE, 1.0);
        draw_star(
            canvas,
            w,
            h,
            (av_cx, av_cy),
            (12.0, 4.6),
            -18.0,
            CRIMSON,
            1.0,
        );
    }

    // Bold header label.
    let header_label = format!("PHANTOM // {}", page.username.to_uppercase());
    draw_anton_or_fallback(
        canvas,
        (w, h),
        ((card_x + 88.0) as i32, (card_y + 6.0) as i32),
        &header_label,
        21.0,
        WHITE,
        2,
        INK,
        style,
    );

    // Small decorative white star on right corner of header.
    draw_star(
        canvas,
        w,
        h,
        (card_x + card_w - 18.0, card_y + 12.0),
        (11.0, 4.2),
        14.0,
        WHITE,
        1.0,
    );
    draw_star(
        canvas,
        w,
        h,
        (card_x + card_w - 18.0, card_y + 12.0),
        (5.5, 2.1),
        14.0,
        INK,
        1.0,
    );

    // Skewed password input box.
    let field_x = card_x + 88.0;
    let field_y = card_y + 56.0;
    let sub_w = 104.0f32;
    let field_w = (card_w - 108.0 - sub_w - 16.0).max(120.0);
    let field_h = 40.0f32;
    fill_slant_rect(
        canvas,
        w,
        h,
        (field_x - 2.0, field_y - 2.0, field_w + 4.0, field_h + 4.0),
        8.0,
        WHITE,
        1.0,
    );
    fill_slant_rect(
        canvas,
        w,
        h,
        (field_x, field_y, field_w, field_h),
        8.0,
        INK_SOFT,
        1.0,
    );

    // Crisp diamond bullets for typed password characters.
    let max_dots = ((field_w - 28.0) / 16.0).max(1.0) as usize;
    let shown_dots = page.typed.min(max_dots);
    for i in 0..shown_dots {
        let dx = field_x + 20.0 + i as f32 * 16.0;
        let dy = field_y + field_h * 0.5;
        let col = if i % 2 == 0 { WHITE } else { CRIMSON_HI };
        draw_diamond(canvas, w, h, (dx, dy), 5.0, col);
    }

    // Skewed crimson UNLOCK pill.
    let sub_x = field_x + field_w + 14.0;
    fill_slant_rect(
        canvas,
        w,
        h,
        (sub_x + 3.0, field_y + 3.0, sub_w, field_h),
        8.0,
        WHITE,
        0.92,
    );
    fill_slant_rect(
        canvas,
        w,
        h,
        (sub_x - 2.0, field_y - 2.0, sub_w + 4.0, field_h + 4.0),
        8.0,
        WHITE,
        1.0,
    );
    fill_slant_rect(
        canvas,
        w,
        h,
        (sub_x, field_y, sub_w, field_h),
        8.0,
        CRIMSON,
        1.0,
    );
    let sub_txt = "UNLOCK";
    let sw = phantom_assets::measure_display_text(sub_txt, 19.0) as f32;
    draw_anton_or_fallback(
        canvas,
        (w, h),
        (
            (sub_x + 4.0 + (sub_w - sw) * 0.5) as i32,
            (field_y + 8.0) as i32,
        ),
        sub_txt,
        19.0,
        WHITE,
        2,
        INK,
        style,
    );

    // Status / error message.
    if !page.status.is_empty() {
        let color = if page.alert { ERR } else { MUTED };
        let msg = page.status.to_uppercase();
        draw_anton_or_fallback(
            canvas,
            (w, h),
            ((field_x + 4.0) as i32, (card_y + 108.0) as i32),
            &msg,
            15.0,
            color,
            1,
            INK,
            style,
        );
    } else {
        draw_anton_or_fallback(
            canvas,
            (w, h),
            ((field_x + 4.0) as i32, (card_y + 108.0) as i32),
            "ENTER PASSCODE  //  PRESS ENTER",
            14.0,
            MUTED,
            1,
            INK,
            style,
        );
    }
    // Keep fill_rect imported for fallback compatibility only if needed.
    let _ = fill_rect;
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
