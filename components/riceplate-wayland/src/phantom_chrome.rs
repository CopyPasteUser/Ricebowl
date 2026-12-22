//! Noir-Comic shell chrome, floating dock, reveal animations, and UI sound
//! helper for the `phantom` rice. Original geometric artwork only.

use std::{
    process::{Command, Stdio},
    sync::Mutex,
    time::{Duration, Instant},
};

use crate::{
    app_icons, fill_rect,
    meridian_dock::{DockEntry, DockLayout, DockPosition},
    panel_chrome::ButtonVisual,
    phantom_assets, raster,
    recipe::PanelStyle,
};

pub const INK: u32 = 0xff0a_0a0c;
pub const CARD: u32 = 0xff14_1418;
pub const CRIMSON: u32 = 0xffd9_0416;
pub const CRIMSON_HI: u32 = 0xffff_1f33;
pub const WHITE: u32 = 0xffff_ffff;
pub const MUTED: u32 = 0xffb8_b8c0;
pub const MENU_REVEAL_DURATION: Duration = Duration::from_millis(35);

fn fill_poly(canvas: &mut [u8], width: u32, height: u32, pts: &[(f32, f32)], color: u32) {
    if pts.len() < 3 || width == 0 || height == 0 {
        return;
    }
    let alpha = ((color >> 24) as f32) / 255.0;
    if alpha <= 0.0 {
        return;
    }
    crate::meridian_glyphs::paint(
        canvas,
        width,
        height,
        &[crate::meridian_glyphs::Shape::Poly(pts.to_vec())],
        color | 0xff00_0000,
        alpha,
    );
}

fn fill_slant_rect(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (x, y, w, h): (f32, f32, f32, f32),
    skew: f32,
    color: u32,
) {
    fill_poly(
        canvas,
        width,
        height,
        &[(x + skew, y), (x + w + skew, y), (x + w, y + h), (x, y + h)],
        color,
    );
}

fn fill_tilted_rect(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (x, y, w, h): (f32, f32, f32, f32),
    skew_x: f32,
    tilt_y: f32,
    color: u32,
) {
    fill_poly(
        canvas,
        width,
        height,
        &[
            (x + skew_x, y),
            (x + w + skew_x, y - tilt_y),
            (x + w, y + h - tilt_y),
            (x, y + h),
        ],
        color,
    );
}

fn draw_star(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (cx, cy): (f32, f32),
    (r_out, r_in): (f32, f32),
    angle_deg: f32,
    color: u32,
) {
    let mut pts = [(0.0f32, 0.0f32); 10];
    for (i, pt) in pts.iter_mut().enumerate() {
        let a = (angle_deg + i as f32 * 36.0).to_radians();
        let r = if i % 2 == 0 { r_out } else { r_in };
        *pt = (cx + a.cos() * r, cy + a.sin() * r);
    }
    fill_poly(canvas, width, height, &pts, color);
}

fn draw_burning_star(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (cx, cy): (f32, f32),
    radius: f32,
) {
    let s = radius / 18.0;
    let flame_outer = [
        (cx - 12.0 * s, cy + 8.0 * s),
        (cx - 16.0 * s, cy - 3.0 * s),
        (cx - 9.0 * s, cy - 1.0 * s),
        (cx - 10.0 * s, cy - 15.0 * s),
        (cx - 3.0 * s, cy - 9.0 * s),
        (cx + 1.0 * s, cy - 23.0 * s),
        (cx + 6.0 * s, cy - 10.0 * s),
        (cx + 13.0 * s, cy - 16.0 * s),
        (cx + 12.0 * s, cy - 3.0 * s),
        (cx + 18.0 * s, cy - 5.0 * s),
        (cx + 13.0 * s, cy + 8.0 * s),
        (cx + 6.0 * s, cy + 16.0 * s),
        (cx, cy + 18.0 * s),
        (cx - 7.0 * s, cy + 15.0 * s),
    ];
    fill_poly(canvas, width, height, &flame_outer, INK);
    let flame_red: Vec<(f32, f32)> = flame_outer
        .iter()
        .map(|&(px, py)| (cx + (px - cx) * 0.88, cy + (py - cy) * 0.88))
        .collect();
    fill_poly(canvas, width, height, &flame_red, CRIMSON_HI);
    let flame_org: Vec<(f32, f32)> = flame_outer
        .iter()
        .map(|&(px, py)| (cx + (px - cx) * 0.62, cy + (py - cy) * 0.62 + 2.0 * s))
        .collect();
    fill_poly(canvas, width, height, &flame_org, 0xffff_7a1a);
    draw_star(
        canvas,
        width,
        height,
        (cx, cy + 2.0 * s),
        (radius * 0.68, radius * 0.27),
        -18.0,
        WHITE,
    );
    draw_star(
        canvas,
        width,
        height,
        (cx, cy + 2.0 * s),
        (radius * 0.42, radius * 0.17),
        -18.0,
        CRIMSON,
    );
}

fn draw_halftone_dots(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x0, y0, x1, y1): (u32, u32, u32, u32),
    spacing: u32,
    dot_r: f32,
    color: u32,
) {
    let scale = raster::paint_scale();
    let sf = raster::paint_factor();
    let (bw, bh) = raster::buffer_size((width, height), scale);
    let sp = ((spacing.max(6) as f32 * sf).round() as i32).max(6);
    let r = (dot_r * sf).max(1.0);
    let r2 = r * r;
    let px0 = (x0 as f32 * sf).round() as i32;
    let py0 = (y0 as f32 * sf).round() as i32;
    let px1 = (x1 as f32 * sf).round() as i32;
    let py1 = (y1 as f32 * sf).round() as i32;
    let sa_base = ((color >> 24) & 0xff) as f32 / 255.0;
    let sr = ((color >> 16) & 0xff) as f32;
    let sg = ((color >> 8) & 0xff) as f32;
    let sb = (color & 0xff) as f32;
    if sa_base <= 0.0 {
        return;
    }
    let rad = r.ceil() as i32;
    let mut y = py0;
    let mut row = 0i32;
    while y < py1.min(bh as i32) {
        let mut x = px0 + if row % 2 == 1 { sp / 2 } else { 0 };
        while x < px1.min(bw as i32) {
            for dy in -rad..=rad {
                let ty = y + dy;
                if ty < 0 || ty >= bh as i32 {
                    continue;
                }
                for dx in -rad..=rad {
                    let tx = x + dx;
                    if tx < 0 || tx >= bw as i32 {
                        continue;
                    }
                    let d2 = (dx * dx + dy * dy) as f32;
                    if d2 > r2 {
                        continue;
                    }
                    let idx = ((ty as u32 * bw + tx as u32) * 4) as usize;
                    if idx + 3 >= canvas.len() || canvas[idx + 3] == 0 {
                        continue;
                    }
                    // Smooth circular edge falloff; alpha-blend onto existing opaque surface only!
                    let edge = ((r - d2.sqrt()) + 0.5).clamp(0.0, 1.0);
                    let a = sa_base * edge;
                    let inv = 1.0 - a;
                    canvas[idx] = (sb * a + canvas[idx] as f32 * inv) as u8;
                    canvas[idx + 1] = (sg * a + canvas[idx + 1] as f32 * inv) as u8;
                    canvas[idx + 2] = (sr * a + canvas[idx + 2] as f32 * inv) as u8;
                }
            }
            x += sp;
        }
        y += sp;
        row += 1;
    }
}

/// Marks a panel body for [`fill_gradient_v`]; visually equal to `INK`.
const GRADIENT_KEY: u32 = 0xff0a_0b0c;

/// Gradient over the pixels painted in `GRADIENT_KEY` only, so borders survive.
fn fill_gradient_v(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, y, w, h): (u32, u32, u32, u32),
    top: u32,
    bot: u32,
) {
    if h == 0 || w == 0 {
        return;
    }
    let scale = raster::paint_scale();
    let sf = raster::paint_factor();
    let (bw, bh) = raster::buffer_size((width, height), scale);
    let px = (x as f32 * sf).round() as u32;
    let py = (y as f32 * sf).round() as u32;
    let pw = ((w as f32 * sf).round() as u32).max(1);
    let ph = ((h as f32 * sf).round() as u32).max(1);
    let tr = ((top >> 16) & 0xff) as f32;
    let tg = ((top >> 8) & 0xff) as f32;
    let tb = (top & 0xff) as f32;
    let br = ((bot >> 16) & 0xff) as f32;
    let bg = ((bot >> 8) & 0xff) as f32;
    let bb = (bot & 0xff) as f32;
    for row in 0..ph {
        let ty = py + row;
        if ty >= bh {
            break;
        }
        let t = row as f32 / (ph.saturating_sub(1).max(1)) as f32;
        let r = (tr + (br - tr) * t) as u8;
        let g = (tg + (bg - tg) * t) as u8;
        let b = (tb + (bb - tb) * t) as u8;
        for col in 0..pw {
            let tx = px + col;
            if tx >= bw {
                break;
            }
            let idx = ((ty * bw + tx) * 4) as usize;
            if canvas.get(idx..idx + 4) == Some(&GRADIENT_KEY.to_le_bytes()[..]) {
                canvas[idx] = b;
                canvas[idx + 1] = g;
                canvas[idx + 2] = r;
            }
        }
    }
}

/// Truly diagonal Noir-Comic top bar sweeping upward left-to-right:
/// oversized left halftone clock/date wedge overhanging beneath the 48px
/// exclusive zone, bold B&W star strip, and steeply angled white+black bottom
/// border. Empty transparent area below the diagonal is click-through via `wl_region`.
pub fn paint_topbar_bg(canvas: &mut [u8], width: u32, height: u32) {
    canvas.fill(0);
    let wf = width as f32;
    let hf = height as f32;
    // Option 1: Permanent compact-slanted Noir-Comic topbar (no straight/slanted switching).
    let left_bot = if hf >= 72.0 {
        92.0f32
    } else {
        (hf - 10.0).max(52.0)
    };
    let right_bot = if hf >= 72.0 {
        46.0f32
    } else {
        (hf * 0.56).clamp(32.0, 40.0)
    };

    // Outer 4-5px BLACK comic border underneath the diagonal edge.
    let border_b = if hf >= 72.0 { 10.0 } else { 7.0 };
    let border_w = if hf >= 72.0 { 5.0 } else { 4.0 };
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (wf, 0.0),
            (wf, right_bot + border_b),
            (0.0, left_bot + border_b),
        ],
        INK,
    );
    // Crisp WHITE paper-cut diagonal stripe.
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (wf, 0.0),
            (wf, right_bot + border_w),
            (0.0, left_bot + border_w),
        ],
        WHITE,
    );
    // Obsidian main diagonal bar fill.
    fill_poly(
        canvas,
        width,
        height,
        &[(0.0, 0.0), (wf, 0.0), (wf, right_bot), (0.0, left_bot)],
        INK,
    );
    // Left crimson/obsidian halftone clock/date wedge matching the bar height cleanly.
    let wedge_top = if hf >= 72.0 { 274.0 } else { 226.0 };
    let wedge_bot = if hf >= 72.0 { 222.0 } else { 190.0 };
    let wedge_h = if hf >= 72.0 {
        hf - 2.0
    } else {
        (hf - 1.0).max(58.0)
    };
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (wedge_top, 0.0),
            (wedge_bot, wedge_h),
            (0.0, wedge_h - 4.0),
        ],
        INK,
    );
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (wedge_top - 6.0, 0.0),
            (wedge_bot - 5.0, wedge_h - 3.0),
            (0.0, wedge_h - 7.0),
        ],
        WHITE,
    );
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (wedge_top - 12.0, 0.0),
            (wedge_bot - 10.0, wedge_h - 6.0),
            (0.0, wedge_h - 10.0),
        ],
        INK,
    );
    let red_top = if hf >= 72.0 { 192.0 } else { 156.0 };
    let red_bot = if hf >= 72.0 { 142.0 } else { 122.0 };
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (red_top, 0.0),
            (red_bot, wedge_h - 8.0),
            (0.0, wedge_h - 10.0),
        ],
        CRIMSON,
    );
    draw_halftone_dots(
        canvas,
        (width, height),
        (0, 4, (wedge_top - 30.0) as u32, (wedge_h - 12.0) as u32),
        10,
        1.6,
        0x4200_0000,
    );
    // Diagonal white speed slash accent across the wedge.
    fill_poly(
        canvas,
        width,
        height,
        &[
            (red_top - 8.0, 0.0),
            (red_top + 4.0, 0.0),
            (red_bot + 4.0, wedge_h - 8.0),
            (red_bot - 8.0, wedge_h - 8.0),
        ],
        WHITE,
    );

    // Dynamic bold B&W comic star pattern strip following the diagonal.
    let mut sx = if hf >= 72.0 { 266.0f32 } else { 240.0f32 };
    let mut idx = 0usize;
    let strip_end = (wf - 150.0).max(sx + 4.0);
    while sx < strip_end {
        let t = (sx / wf).clamp(0.0, 1.0);
        let diag_bot = left_bot + (right_bot - left_bot) * t;
        let cy = if idx % 2 == 0 {
            diag_bot * 0.34
        } else {
            diag_bot * 0.68
        };
        let r_out = if hf >= 72.0 {
            if idx % 3 == 0 {
                19.0
            } else {
                13.5
            }
        } else if idx % 3 == 0 {
            13.0
        } else {
            9.5
        };
        let col = if idx % 2 == 0 {
            0xff3b_3b45
        } else {
            0xff24_242b
        };
        draw_star(
            canvas,
            width,
            height,
            (sx, cy),
            (r_out, r_out * 0.4),
            -18.0 + (idx as f32 * 22.0),
            col,
        );
        draw_star(
            canvas,
            width,
            height,
            (sx, cy),
            (r_out * 0.48, r_out * 0.2),
            -18.0 + (idx as f32 * 22.0),
            INK,
        );
        sx += 38.0;
        idx += 1;
    }

    // Right diagonal crimson/white wedge backing the Quick Menu + burning star.
    let rx_cut = (wf - 160.0).max(260.0);
    fill_poly(
        canvas,
        width,
        height,
        &[
            (rx_cut + 22.0, 0.0),
            (wf, 0.0),
            (wf, right_bot),
            (rx_cut - 10.0, right_bot + 4.0),
        ],
        CRIMSON,
    );
    fill_poly(
        canvas,
        width,
        height,
        &[
            (rx_cut + 11.0, 0.0),
            (rx_cut + 22.0, 0.0),
            (rx_cut - 10.0, right_bot + 4.0),
            (rx_cut - 21.0, right_bot + 4.0),
        ],
        WHITE,
    );
}

/// Skewed parallelogram launcher button with 5-point star badge and hover-tilt flash.
pub fn paint_topbar_launcher(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, item_w): (u32, u32),
    visual: ButtonVisual,
    label: &str,
    style: &PanelStyle,
) {
    let active = visual != ButtonVisual::Normal;
    let lift = match visual {
        ButtonVisual::Hovered => 2.0f32,
        ButtonVisual::Pressed => 0.0f32,
        ButtonVisual::Normal => 0.0f32,
    };
    let bx = x as f32 + 4.0 + if active { 2.0 } else { 0.0 };
    let by = (height.saturating_sub(30) as f32 * 0.5).max(3.0) - lift;
    let bw = (item_w as f32 - 12.0).max(24.0);
    let bh = (height.saturating_sub(12) as f32).clamp(18.0, 26.0);
    let skew = 6.0f32;

    // Hard comic drop shadow (crimson flash on hover).
    fill_slant_rect(
        canvas,
        width,
        height,
        (bx + 3.0, by + 3.0, bw, bh),
        skew,
        if active { CRIMSON_HI } else { WHITE },
    );
    // Outer stroke & fill.
    let (fill, fg) = if active {
        (WHITE, INK)
    } else {
        (CRIMSON, WHITE)
    };
    fill_slant_rect(
        canvas,
        width,
        height,
        (bx - 1.5, by - 1.5, bw + 3.0, bh + 3.0),
        skew,
        WHITE,
    );
    fill_slant_rect(canvas, width, height, (bx, by, bw, bh), skew, fill);
    draw_star(
        canvas,
        width,
        height,
        (bx + 14.0, by + bh * 0.5),
        (7.0, 2.8),
        if active { 6.0 } else { -18.0 },
        if active { CRIMSON } else { WHITE },
    );
    let text_x = (bx + 24.0) as u32;
    let text_y = (by + (bh - 13.0) * 0.5).max(0.0) as u32;
    crate::draw_rice_text(canvas, width, height, text_x, text_y, label, fg, style);
}

/// Skewed Noir-Comic status/clock pill with crimson hover flash.
pub fn paint_topbar_pill(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, item_w): (u32, u32),
    active: bool,
) {
    let bx = x as f32 + 2.0;
    let by = (height.saturating_sub(26) as f32 * 0.5).max(3.0) - if active { 1.5 } else { 0.0 };
    let bw = (item_w as f32 - 6.0).max(16.0);
    let bh = (height.saturating_sub(14) as f32).clamp(16.0, 24.0);
    let skew = 4.0f32;
    if active {
        fill_slant_rect(
            canvas,
            width,
            height,
            (bx + 2.0, by + 2.0, bw, bh),
            skew,
            WHITE,
        );
        fill_slant_rect(canvas, width, height, (bx, by, bw, bh), skew, CRIMSON);
    } else {
        fill_slant_rect(
            canvas,
            width,
            height,
            (bx - 1.0, by - 1.0, bw + 2.0, bh + 2.0),
            skew,
            MUTED,
        );
        fill_slant_rect(canvas, width, height, (bx, by, bw, bh), skew, CARD);
    }
}

/// Floating centered Noir-Comic dock reusing `meridian_dock`'s layout and entries.
#[allow(clippy::too_many_arguments)]
pub fn paint_dock(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    layout: &DockLayout,
    entries: &[DockEntry],
    focused_entry: Option<usize>,
    dragging_out_pin: Option<(usize, u8)>,
    bounce_phase: f64,
) {
    canvas.fill(0);
    let p = layout.pill;
    let skew = 10.0f32;
    if p.w > 8 && p.h > 8 {
        let px = p.x as f32;
        let py = p.y as f32;
        let pw = p.w as f32;
        let ph = p.h as f32;
        // Hard comic offset shadow.
        fill_slant_rect(
            canvas,
            width,
            height,
            (px + 4.0, py + 4.0, pw, ph),
            skew,
            0xaa00_0000,
        );
        // Thick white outer sticker frame.
        fill_slant_rect(
            canvas,
            width,
            height,
            (px - 2.0, py - 2.0, pw + 4.0, ph + 4.0),
            skew,
            WHITE,
        );
        // Obsidian inner fill.
        fill_slant_rect(canvas, width, height, (px, py, pw, ph), skew, INK);
        // Bold crimson bottom slash rail.
        fill_slant_rect(
            canvas,
            width,
            height,
            (px + 2.0, py + ph - 5.0, pw - 4.0, 4.0),
            skew * 0.25,
            CRIMSON,
        );
        // Corner 5-point comic star accents.
        draw_star(
            canvas,
            width,
            height,
            (px + 10.0, py + 6.0),
            (5.5, 2.2),
            -18.0,
            CRIMSON_HI,
        );
        draw_star(
            canvas,
            width,
            height,
            (px + pw - 2.0, py + ph - 6.0),
            (5.0, 2.0),
            12.0,
            WHITE,
        );
    }

    let (buf_w, buf_h) = (width, height);
    for (idx, placed) in layout.items.iter().enumerate() {
        let Some(entry) = entries.get(placed.entry_index) else {
            continue;
        };
        match entry {
            DockEntry::Trash { full } => {
                let is_focused = focused_entry == Some(idx);
                let rect = placed.rect;
                let border_col = if is_focused { CRIMSON_HI } else { WHITE };
                let fill_col = if *full || is_focused { CRIMSON } else { CARD };
                fill_slant_rect(
                    canvas,
                    width,
                    height,
                    (
                        rect.x as f32 - 2.0,
                        rect.y as f32 - 2.0,
                        rect.w as f32 + 4.0,
                        rect.h as f32 + 4.0,
                    ),
                    3.0,
                    border_col,
                );
                fill_slant_rect(
                    canvas,
                    width,
                    height,
                    (
                        rect.x as f32 - 0.5,
                        rect.y as f32 - 0.5,
                        rect.w as f32 + 1.0,
                        rect.h as f32 + 1.0,
                    ),
                    3.0,
                    fill_col,
                );
                crate::draw_rice_text(
                    canvas,
                    width,
                    height,
                    rect.x + rect.w / 4,
                    rect.y + rect.h / 3,
                    if *full { "!" } else { "X" },
                    WHITE,
                    style,
                );
            }
            DockEntry::Separator => {
                let sx = placed.rect.x as f32 + placed.rect.w as f32 * 0.5;
                fill_poly(
                    canvas,
                    width,
                    height,
                    &[
                        (sx + 2.0, placed.rect.y as f32 + 6.0),
                        (sx + 4.5, placed.rect.y as f32 + 6.0),
                        (sx - 2.0, (placed.rect.y + placed.rect.h) as f32 - 6.0),
                        (sx - 4.5, (placed.rect.y + placed.rect.h) as f32 - 6.0),
                    ],
                    CRIMSON,
                );
            }
            DockEntry::App(app) => {
                let is_focused = focused_entry == Some(idx);
                let mut rect = placed.rect;
                if app.launching {
                    let lift = (bounce_phase.sin().abs() * 8.0).round() as u32;
                    match layout.position {
                        DockPosition::Bottom => rect.y = rect.y.saturating_sub(lift),
                        DockPosition::Left => rect.x = rect.x.saturating_add(lift),
                        DockPosition::Right => rect.x = rect.x.saturating_sub(lift),
                    }
                } else if is_focused && !style.look.reduce_motion {
                    rect.y = rect.y.saturating_sub(3);
                }

                // Sticker tile backing with crimson flash when focused/hovered.
                let fx = rect.x as f32 - 2.0;
                let fy = rect.y as f32 - 2.0;
                let fw = rect.w as f32 + 4.0;
                let fh = rect.h as f32 + 4.0;
                let border_col = if is_focused { CRIMSON_HI } else { WHITE };
                let fill_col = if is_focused { CRIMSON } else { CARD };
                fill_slant_rect(canvas, width, height, (fx, fy, fw, fh), 3.0, border_col);
                fill_slant_rect(
                    canvas,
                    width,
                    height,
                    (fx + 1.5, fy + 1.5, fw - 3.0, fh - 3.0),
                    3.0,
                    fill_col,
                );

                let faded =
                    matches!(dragging_out_pin, Some((pin, _)) if app.pin_index == Some(pin));
                let tile_alpha = match dragging_out_pin {
                    Some((pin, alpha)) if app.pin_index == Some(pin) => alpha,
                    _ => 0xff,
                };
                const DOCK_ICON_CACHE_PX: u32 = 96;
                let phys_rect = raster::scaled_rect(
                    rect.x + 2,
                    rect.y + 2,
                    rect.w.saturating_sub(4),
                    rect.h.saturating_sub(4),
                );
                let bitmap = app
                    .desktop_path
                    .as_deref()
                    .and_then(|path| app_icons::start_icon(path, DOCK_ICON_CACHE_PX))
                    .or_else(|| app_icons::sized_bitmap(&app.app_id, DOCK_ICON_CACHE_PX));

                if let Some(bmp) = bitmap {
                    raster::blit_rgba_px(
                        canvas,
                        (buf_w, buf_h),
                        phys_rect,
                        (bmp.size, bmp.size),
                        |x, y| {
                            let i = ((y * bmp.size + x) * 4) as usize;
                            let mut px = [
                                bmp.rgba[i],
                                bmp.rgba[i + 1],
                                bmp.rgba[i + 2],
                                bmp.rgba[i + 3],
                            ];
                            if faded {
                                px[3] = ((u32::from(px[3]) * u32::from(tile_alpha)) / 255) as u8;
                            }
                            px
                        },
                    );
                } else {
                    let initial = app.label.chars().next().unwrap_or('?').to_ascii_uppercase();
                    let label = initial.to_string();
                    crate::draw_rice_text(
                        canvas,
                        width,
                        height,
                        rect.x + rect.w / 3,
                        rect.y + rect.h / 3,
                        &label,
                        WHITE,
                        style,
                    );
                }

                // Active / running indicator: crisp crimson star/diamond bar beneath tile.
                if !app.windows.is_empty() {
                    let ix = rect.x as f32 + rect.w as f32 * 0.5;
                    let iy = (rect.y + rect.h + 4) as f32;
                    draw_star(
                        canvas,
                        width,
                        height,
                        (ix, iy),
                        (4.5, 1.8),
                        -18.0,
                        CRIMSON_HI,
                    );
                }
            }
        }
    }
}

/// Ease-out cubic progress in `0.0..=1.0` for diagonal slide/slash menu reveals.
pub fn menu_reveal_progress(opened_at: Option<Instant>, now: Instant, reduce_motion: bool) -> f32 {
    if reduce_motion {
        return 1.0;
    }
    let Some(start) = opened_at else {
        return 1.0;
    };
    let elapsed = now.saturating_duration_since(start);
    let t = (elapsed.as_secs_f32() / MENU_REVEAL_DURATION.as_secs_f32()).clamp(0.0, 1.0);
    1.0 - (1.0 - t).powi(3)
}

/// Draw a crisp diagonal crimson slash sweep across a revealing menu surface.
pub fn paint_menu_slash_overlay(canvas: &mut [u8], width: u32, height: u32, progress: f32) {
    if progress >= 0.99 || width < 8 || height < 8 {
        return;
    }
    let w = width as f32;
    let h = height as f32;
    let x = -40.0 + progress * (w + 80.0);
    let band = 16.0 * (1.0 - progress * 0.5);
    fill_poly(
        canvas,
        width,
        height,
        &[
            (x + 28.0, 0.0),
            (x + 28.0 + band, 0.0),
            (x + band, h),
            (x, h),
        ],
        CRIMSON_HI,
    );
}

static LAST_UI_SOUND: Mutex<Option<Instant>> = Mutex::new(None);

/// Fire-and-forget Phantom UI sound (`menu-open`, `click`, `focus`), throttled to
/// avoid spam and silently skipped when disabled in `rice-sounds.json`.
pub fn play_ui_sound(event: &str) {
    let min_gap = if event == "focus" {
        Duration::from_millis(45)
    } else {
        Duration::from_millis(30)
    };
    if let Ok(mut guard) = LAST_UI_SOUND.lock() {
        let now = Instant::now();
        if let Some(prev) = *guard {
            if now.saturating_duration_since(prev) < min_gap {
                return;
            }
        }
        *guard = Some(now);
    }
    let event = event.to_string();
    std::thread::spawn(move || {
        let (enabled, volume) = read_phantom_sound_prefs(&event);
        if !enabled || volume == 0 {
            return;
        }
        let installed = format!("/usr/lib/ricebowl-wayland/assets/sounds/phantom/{event}.ogg");
        let path = if std::path::Path::new(&installed).is_file() {
            installed
        } else {
            let repo = format!("assets/sounds/phantom/{event}.ogg");
            if std::path::Path::new(&repo).is_file() {
                repo
            } else {
                return;
            }
        };
        let vol_arg = format!("--volume={:.2}", volume.min(100) as f32 / 100.0);
        let mut child = match Command::new("pw-play")
            .arg(&vol_arg)
            .arg(&path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            Ok(c) => c,
            Err(_) => {
                let pa_vol = format!("--volume={}", (volume.min(100) as u32 * 65536) / 100);
                match Command::new("paplay")
                    .arg(&pa_vol)
                    .arg(&path)
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()
                {
                    Ok(c) => c,
                    Err(_) => return,
                }
            }
        };
        let _ = child.wait();
    });
}

fn read_phantom_sound_prefs(event: &str) -> (bool, u8) {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(std::path::PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|h| std::path::PathBuf::from(h).join(".config")));
    let Some(path) = base.map(|b| b.join("ricebowl/rice-sounds.json")) else {
        return (true, 75);
    };
    let Ok(text) = std::fs::read_to_string(path) else {
        return (true, 75);
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&text) else {
        return (true, 75);
    };
    if let Some(muted) = value
        .get("muted")
        .and_then(|m| m.get("phantom"))
        .and_then(|v| v.as_array())
    {
        if muted.iter().any(|item| item.as_str() == Some(event)) {
            return (false, 0);
        }
    }
    if let Some(entry) = value.get("phantom") {
        let enabled = entry
            .get("enabled")
            .and_then(|v| v.as_bool())
            .unwrap_or(true);
        let volume = entry.get("volume").and_then(|v| v.as_u64()).unwrap_or(75) as u8;
        return (enabled, volume.min(100));
    }
    (true, 75)
}

// ---------------------------------------------------------------------------
// Slanted HUD Topbar, Star-Pattern Bottom Taskbar, Angled App Finder & CC
// (Matching Mockup #2: Gemini_Generated_Image_3f06df7760845982(2).jpeg)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TopbarTab {
    Apps,
    Files,
    Terminal,
    Network,
    System,
    ControlCenter,
    /// Date and time on the left: opens the calendar.
    Date,
}

pub const TOPBAR_TABS: [(TopbarTab, &str); 5] = [
    (TopbarTab::Apps, "[ APPS ]"),
    (TopbarTab::Files, "[ FILES ]"),
    (TopbarTab::Terminal, "[ TERMINAL ]"),
    (TopbarTab::Network, "[ NETWORK ]"),
    (TopbarTab::System, "[ SYSTEM ]"),
];

/// Clickable width of the date and clock; the tabs start right of it.
const TOPBAR_DATE_W: f64 = 214.0;
const TOPBAR_TAB_W: f32 = 128.0;
const TOPBAR_TAB_GAP: f32 = 16.0;

fn topbar_tab_rect(index: usize, (width, height): (u32, u32)) -> (f32, f32, f32, f32) {
    let wf = width as f32;
    let hf = height as f32;
    let right_wedge = 136.0f32;
    let total_tabs = 5.0 * TOPBAR_TAB_W + 4.0 * TOPBAR_TAB_GAP;
    let start_x = (wf - right_wedge - total_tabs - 22.0).max(258.0);
    // Narrow outputs keep all five tabs: slimmer ones between clock and star.
    let room = (wf - 128.0 - start_x - 4.0 * TOPBAR_TAB_GAP) / 5.0;
    let tab_w = room.floor().clamp(104.0, TOPBAR_TAB_W);
    let x = start_x + index as f32 * (tab_w + TOPBAR_TAB_GAP);
    if hf < 72.0 {
        let bh = 25.0f32.min((hf - 16.0).max(20.0));
        let step = (4usize.saturating_sub(index)) as f32 * 3.2;
        return (x, 6.0 + step, tab_w, bh);
    }
    let bh = 30.0f32;
    // Steeply step diagonally upward left-to-right to match Mockup #1.
    let step = (4usize.saturating_sub(index)) as f32 * 9.0;
    let base_y = 11.0f32;
    (x, (base_y + step).min(hf - bh - 4.0), tab_w, bh)
}

fn topbar_cc_rect((width, height): (u32, u32)) -> (f32, f32, f32, f32) {
    let w = 122.0f32;
    if height < 72 {
        let h = 30.0f32.min((height as f32 - 12.0).max(22.0));
        return (width as f32 - w - 12.0, 4.0, w, h);
    }
    let h = 36.0f32;
    (width as f32 - w - 14.0, 5.0, w, h)
}

pub fn current_date_str() -> String {
    let mut tm = unsafe { std::mem::zeroed::<libc::tm>() };
    let now = unsafe { libc::time(std::ptr::null_mut()) };
    unsafe { libc::localtime_r(&now, &mut tm) };
    let wday = match tm.tm_wday {
        0 => "SUN",
        1 => "MON",
        2 => "TUE",
        3 => "WED",
        4 => "THU",
        5 => "FRI",
        _ => "SAT",
    };
    format!("{:02}/{:02} [{wday}]", tm.tm_mon + 1, tm.tm_mday)
}

/// Oversized slanted Date/Clock HUD + 5 steeply skewed tabs + top-right signal/star wedge.
pub fn paint_topbar_hud(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    style: &PanelStyle,
    date_str: &str,
    time_str: &str,
    hovered_tab: Option<TopbarTab>,
) {
    // Left BIG stylized Date/Clock HUD matching Mockup #1 (Anton + black outline).
    if height >= 72 {
        let mut parts = date_str.split_whitespace();
        let mmdd = parts.next().unwrap_or(date_str);
        let wday = parts.next().unwrap_or("[DAY]");
        // Giant white-outlined black date cutout.
        if phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (14, 4),
            mmdd,
            44.0,
            WHITE,
            4,
            INK,
        ) == 0
        {
            crate::draw_rice_text(canvas, width, height, 14, 8, mmdd, WHITE, style);
        }
        // Tilted weekday tag tucked below the date.
        fill_slant_rect(canvas, width, height, (14.0, 56.0, 68.0, 22.0), 8.0, WHITE);
        fill_slant_rect(canvas, width, height, (16.0, 58.0, 64.0, 18.0), 8.0, INK);
        phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (24, 57),
            wday,
            16.0,
            WHITE,
            1,
            INK,
        );
        // Giant skewed time box overlapping right of the date.
        fill_slant_rect(canvas, width, height, (108.0, 32.0, 108.0, 46.0), 12.0, INK);
        fill_slant_rect(
            canvas,
            width,
            height,
            (104.0, 28.0, 108.0, 46.0),
            12.0,
            WHITE,
        );
        fill_slant_rect(canvas, width, height, (107.0, 31.0, 102.0, 40.0), 12.0, INK);
        if phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (118, 31),
            time_str,
            34.0,
            WHITE,
            3,
            INK,
        ) == 0
        {
            crate::draw_rice_text(canvas, width, height, 118, 42, time_str, WHITE, style);
        }
        // Dynamic burning star beside the oversized clock.
        draw_burning_star(canvas, width, height, (226.0, 74.0), 18.0);
        // Small decorative crisp stars top-left.
        draw_star(
            canvas,
            width,
            height,
            (112.0, 16.0),
            (9.0, 3.6),
            -18.0,
            WHITE,
        );
        draw_star(
            canvas,
            width,
            height,
            (112.0, 16.0),
            (4.5, 1.8),
            -18.0,
            CRIMSON,
        );
    } else {
        // Permanent compact-slanted Date/Clock HUD inside the 68px left wedge (zero clipping).
        let mut parts = date_str.split_whitespace();
        let mmdd = parts.next().unwrap_or(date_str);
        let wday = parts.next().unwrap_or("[DAY]");
        if phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (12, 4),
            mmdd,
            28.0,
            WHITE,
            3,
            INK,
        ) == 0
        {
            crate::draw_rice_text(canvas, width, height, 12, 6, mmdd, WHITE, style);
        }
        fill_slant_rect(canvas, width, height, (12.0, 36.0, 56.0, 18.0), 6.0, WHITE);
        fill_slant_rect(canvas, width, height, (14.0, 38.0, 52.0, 14.0), 6.0, INK);
        let wx = 43 - phantom_assets::measure_display_text(wday, 12.0) / 2;
        phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (wx, 39),
            wday,
            12.0,
            WHITE,
            1,
            INK,
        );
        fill_slant_rect(canvas, width, height, (88.0, 17.0, 88.0, 32.0), 9.0, INK);
        fill_slant_rect(canvas, width, height, (85.0, 14.0, 88.0, 32.0), 9.0, WHITE);
        fill_slant_rect(canvas, width, height, (88.0, 17.0, 82.0, 26.0), 9.0, INK);
        let tx = 133 - phantom_assets::measure_display_text(time_str, 23.0) / 2;
        if phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (tx, 18),
            time_str,
            23.0,
            WHITE,
            2,
            INK,
        ) == 0
        {
            crate::draw_rice_text(canvas, width, height, 96, 22, time_str, WHITE, style);
        }
        draw_burning_star(canvas, width, height, (190.0, 44.0), 13.0);
    }

    // 5 steeply diagonal tilted parallelogram tabs with bright hover glow.
    let compact = height < 72;
    let max_right = width.saturating_sub(128) as f32;
    let t_skew = if compact { 12.0f32 } else { 16.0f32 };
    let t_tilt = if compact { 3.5f32 } else { 7.0f32 };
    for (i, (tab, label)) in TOPBAR_TABS.iter().enumerate() {
        let (tx, ty, tw, th) = topbar_tab_rect(i, (width, height));
        if tx + tw > max_right {
            continue;
        }
        let active = hovered_tab == Some(*tab);
        let lift = if active {
            if compact {
                2.0
            } else {
                3.0
            }
        } else {
            0.0
        };
        // Hard offset shadow (glows bright white on hover).
        fill_tilted_rect(
            canvas,
            width,
            height,
            (tx + 4.0, ty + 4.0 - lift, tw, th),
            t_skew,
            t_tilt,
            if active { WHITE } else { CRIMSON },
        );
        // Thick outer BLACK comic border.
        fill_tilted_rect(
            canvas,
            width,
            height,
            (tx - 3.5, ty - 3.5 - lift, tw + 7.0, th + 7.0),
            t_skew,
            t_tilt,
            if active { CRIMSON_HI } else { INK },
        );
        // Crisp WHITE inner border.
        fill_tilted_rect(
            canvas,
            width,
            height,
            (tx - 1.5, ty - 1.5 - lift, tw + 3.0, th + 3.0),
            t_skew,
            t_tilt,
            WHITE,
        );
        fill_tilted_rect(
            canvas,
            width,
            height,
            (tx, ty - lift, tw, th),
            t_skew,
            t_tilt,
            if active { CRIMSON_HI } else { INK },
        );
        if active {
            // Crisp white star spark on the left corner of the glowing hovered tab.
            let sx = tx + 6.0;
            let sy = ty - lift + th * 0.5;
            draw_star(canvas, width, height, (sx, sy), (9.5, 3.8), -18.0, WHITE);
            draw_star(canvas, width, height, (sx, sy), (4.5, 1.8), -18.0, CRIMSON);
        }
        let label_size = if compact { 16.0 } else { 17.5 };
        let lw = phantom_assets::measure_display_text(label, label_size) as f32;
        let label_y = (ty - lift - t_tilt * 0.35 + if compact { 4.0 } else { 5.0 }).max(0.0) as i32;
        if phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            ((tx + (tw + t_skew - lw) * 0.5) as i32, label_y),
            label,
            label_size,
            WHITE,
            2,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                width,
                height,
                (tx + 18.0) as u32,
                (ty - lift + 7.0) as u32,
                label,
                WHITE,
                style,
            );
        }
    }

    // Far-right slanted signal-bars + star wedge (opens Control Center).
    let (rx, ry, rw, rh) = topbar_cc_rect((width, height));
    let cc_hover = hovered_tab == Some(TopbarTab::ControlCenter);
    fill_slant_rect(
        canvas,
        width,
        height,
        (rx + 2.5, ry + 2.5, rw, rh),
        t_skew,
        if cc_hover { WHITE } else { INK },
    );
    fill_slant_rect(
        canvas,
        width,
        height,
        (rx - 1.5, ry - 1.5, rw + 3.0, rh + 3.0),
        t_skew,
        WHITE,
    );
    fill_slant_rect(
        canvas,
        width,
        height,
        (rx, ry, rw, rh),
        t_skew,
        if cc_hover { CRIMSON_HI } else { INK },
    );
    // 4 ascending signal bars.
    let bar_col = WHITE;
    for b in 0..4u32 {
        let bh = if compact { 4 + b * 3 } else { 5 + b * 4 };
        let bx = (rx + 22.0) as u32 + b * 8;
        let by = (ry + rh - if compact { 5.0 } else { 7.0 }) as u32 - bh;
        raster::fill_rect(canvas, width, height, bx, by, 5, bh, bar_col);
    }
    if compact {
        let scx = rx + 88.0;
        let scy = ry + rh * 0.5;
        draw_star(canvas, width, height, (scx, scy), (12.0, 4.8), -18.0, WHITE);
        draw_star(
            canvas,
            width,
            height,
            (scx, scy),
            (6.5, 2.6),
            -18.0,
            if cc_hover { INK } else { CRIMSON },
        );
    } else {
        // Burning flaming star emblem kept cleanly inside canvas bounds (never clipped at y=0).
        draw_burning_star(
            canvas,
            width,
            height,
            (rx + 88.0, (ry + rh * 0.66).max(24.0)),
            17.5,
        );
    }
}

pub fn hit_topbar_tab((width, height): (u32, u32), (x, y): (f64, f64)) -> Option<TopbarTab> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 || y > height as f64 {
        return None;
    }
    let (rx, _ry, rw, _rh) = topbar_cc_rect((width, height));
    if x >= rx as f64 && x <= (rx + rw + 8.0) as f64 {
        return Some(TopbarTab::ControlCenter);
    }
    if x < TOPBAR_DATE_W {
        return Some(TopbarTab::Date);
    }
    let max_right = width.saturating_sub(128) as f64;
    for (i, (tab, _)) in TOPBAR_TABS.iter().enumerate() {
        let (tx, _ty, tw, _th) = topbar_tab_rect(i, (width, height));
        if (tx + tw) as f64 > max_right {
            continue;
        }
        if x >= tx as f64 && x <= (tx + tw + 16.0) as f64 {
            return Some(*tab);
        }
    }
    None
}

// --- Full-Width Star-Pattern Bottom Taskbar with App Icons & Wedge Meters ---

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TaskbarHit {
    StartMenu,
    Window(usize),
    ControlCenter,
}

pub struct TaskbarWindow<'a> {
    pub title: &'a str,
    /// Windows behind this button (one button per app).
    pub count: usize,
    pub app_id: &'a str,
    pub active: bool,
    pub minimized: bool,
}

const TB_START_W: f32 = 208.0;
const TB_TRAY_W: f32 = 290.0;
const TB_MAX_WINDOWS: usize = 8;

fn taskbar_window_rect(
    index: usize,
    count: usize,
    (width, height): (u32, u32),
) -> (f32, f32, f32, f32) {
    let tray_x = width.saturating_sub(TB_TRAY_W as u32) as f32;
    let avail = (tray_x - (TB_START_W + 28.0)).max(0.0);
    let shown = count.clamp(1, TB_MAX_WINDOWS) as f32;
    let gap = 10.0f32;
    let tab_w = ((avail - gap * (shown - 1.0)) / shown).clamp(112.0, 224.0);
    let x = TB_START_W + 18.0 + index as f32 * (tab_w + gap);
    let bh = (height.saturating_sub(18) as f32).clamp(26.0, 36.0);
    let by = (height as f32 - bh) * 0.5 + 2.0;
    (x, by, tab_w, bh)
}

fn compact_title(s: &str, max_chars: usize) -> String {
    let mut out = String::new();
    for (i, ch) in s.chars().enumerate() {
        if i >= max_chars {
            out.push_str("..");
            break;
        }
        out.push(ch);
    }
    out
}

fn draw_tapered_meter(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, y, w, h): (f32, f32, f32, f32),
    frac: f32,
    fill_col: u32,
) {
    let f = frac.clamp(0.0, 1.0);
    let h_left = h * 0.55;
    let y_left = y + (h - h_left) * 0.5;
    // White outer border polygon.
    fill_poly(
        canvas,
        width,
        height,
        &[
            (x - 1.5, y_left - 1.5),
            (x + w + 1.5, y - 1.5),
            (x + w + 1.5, y + h + 1.5),
            (x - 1.5, y_left + h_left + 1.5),
        ],
        WHITE,
    );
    // Dark inner trough.
    fill_poly(
        canvas,
        width,
        height,
        &[
            (x, y_left),
            (x + w, y),
            (x + w, y + h),
            (x, y_left + h_left),
        ],
        INK,
    );
    if f > 0.02 {
        let fw = w * f;
        let h_end = h_left + (h - h_left) * f;
        let y_end = y + (h - h_end) * 0.5;
        fill_poly(
            canvas,
            width,
            height,
            &[
                (x, y_left),
                (x + fw, y_end),
                (x + fw, y_end + h_end),
                (x, y_left + h_left),
            ],
            fill_col,
        );
    }
}

/// Full-width Noir-Comic taskbar with overlapping star pattern, crimson start/tray wedges,
/// real app icons on slanted window tabs, and 3 tapered graphic status meters.
#[allow(clippy::too_many_arguments)]
pub fn paint_taskbar(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    style: &PanelStyle,
    windows: &[TaskbarWindow<'_>],
    status: &crate::system_status::SystemStatus,
    power: &crate::power::PowerStatus,
    hovered: Option<TaskbarHit>,
    menu_open: bool,
    cc_open: bool,
) {
    let wf = width as f32;
    let hf = height as f32;
    for px in canvas.chunks_exact_mut(4) {
        px.copy_from_slice(&INK.to_le_bytes());
    }
    // Bold overlapping dark-grey/charcoal 5-point stars across the bar.
    let mut sx = 24.0f32;
    let mut si = 0usize;
    while sx < wf + 40.0 {
        let sy = if si % 2 == 0 { hf * 0.35 } else { hf * 0.72 };
        let col = if si % 3 == 0 {
            0xff26_262e
        } else {
            0xff19_1920
        };
        draw_star(
            canvas,
            width,
            height,
            (sx, sy),
            (24.0, 9.6),
            -18.0 + (si as f32 * 13.0),
            col,
        );
        draw_star(
            canvas,
            width,
            height,
            (sx, sy),
            (13.0, 5.2),
            -18.0 + (si as f32 * 13.0),
            INK,
        );
        sx += 46.0;
        si += 1;
    }
    // Thick crisp top comic border: 3px BLACK outer + 3px WHITE inner stripe.
    raster::fill_rect(canvas, width, height, 0, 0, width, 3, INK);
    raster::fill_rect(canvas, width, height, 0, 3, width, 3, WHITE);

    // Left crimson Start wedge ("PHANTOM MENU >>>").
    let start_active = menu_open || hovered == Some(TaskbarHit::StartMenu);
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (TB_START_W + 4.0, 0.0),
            (TB_START_W - 22.0, hf),
            (0.0, hf),
        ],
        WHITE,
    );
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 4.0),
            (TB_START_W - 1.0, 4.0),
            (TB_START_W - 27.0, hf),
            (0.0, hf),
        ],
        if start_active { CRIMSON_HI } else { CRIMSON },
    );
    // Subtle dark-crimson circular halftone dots across left & right red wedges (never over text).
    draw_halftone_dots(
        canvas,
        (width, height),
        (0, 8, 190, height.saturating_sub(4)),
        10,
        1.8,
        0x380a_0a0c,
    );
    draw_halftone_dots(
        canvas,
        (width, height),
        (
            ((wf - TB_TRAY_W) as u32).saturating_sub(12),
            8,
            width,
            height.saturating_sub(4),
        ),
        10,
        1.8,
        0x380a_0a0c,
    );
    // Phantom Menu emblem EXCLUSIVELY from assets/icons/phantom/tray_start_menu.png.
    if !phantom_assets::blit_icon(
        canvas,
        (width, height),
        (8, (hf * 0.5 - 19.0) as i32),
        38,
        "tray_start_menu.png",
    ) {
        draw_burning_star(canvas, width, height, (28.0, hf * 0.54), 16.0);
    }
    // Keep text WHITE with crisp INK outline even when active/open (never black-on-black).
    let fg = WHITE;
    if phantom_assets::draw_outlined_text(
        canvas,
        (width, height),
        (50, (hf * 0.5 - 20.0) as i32),
        "PHANTOM",
        19.0,
        fg,
        2,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            width,
            height,
            52,
            (hf * 0.5 - 12.0) as u32,
            "PHANTOM",
            fg,
            style,
        );
    }
    if phantom_assets::draw_outlined_text(
        canvas,
        (width, height),
        (50, (hf * 0.5 + 1.0) as i32),
        "MENU",
        16.0,
        fg,
        2,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            width,
            height,
            52,
            (hf * 0.5 + 3.0) as u32,
            "MENU",
            fg,
            style,
        );
    }
    // Triple white chevrons >>>
    for c in 0..3 {
        let cx = 148.0 + c as f32 * 13.0;
        let cy = hf * 0.52;
        fill_poly(
            canvas,
            width,
            height,
            &[
                (cx, cy - 10.0),
                (cx + 8.0, cy),
                (cx, cy + 10.0),
                (cx - 4.0, cy + 10.0),
                (cx + 4.0, cy),
                (cx - 4.0, cy - 10.0),
            ],
            WHITE,
        );
    }

    // Center slanted open-window buttons with REAL app icons.
    let tray_x = wf - TB_TRAY_W;
    for (i, win) in windows.iter().take(TB_MAX_WINDOWS).enumerate() {
        let (wx, wy, ww, wh) = taskbar_window_rect(i, windows.len(), (width, height));
        if wx + ww > tray_x - 10.0 {
            break;
        }
        let is_hover = hovered == Some(TaskbarHit::Window(i));
        let fill = if win.active {
            0xff1f_070a
        } else if is_hover {
            CRIMSON
        } else {
            INK
        };
        let border = if win.active || is_hover {
            WHITE
        } else if win.minimized {
            0xff6a_6a74
        } else {
            WHITE
        };
        fill_slant_rect(
            canvas,
            width,
            height,
            (wx - 2.0, wy - 2.0, ww + 4.0, wh + 4.0),
            10.0,
            border,
        );
        fill_slant_rect(canvas, width, height, (wx, wy, ww, wh), 10.0, fill);
        if win.active {
            fill_slant_rect(
                canvas,
                width,
                height,
                (wx, wy + wh - 4.0, ww, 4.0),
                2.0,
                CRIMSON,
            );
        }
        // Icon EXCLUSIVELY from assets/icons/phantom/.
        let icon_sz = 22u32;
        let ix = (wx + 11.0) as i32;
        let iy = (wy + (wh - icon_sz as f32) * 0.5).max(0.0) as i32;
        phantom_assets::blit_app_icon(canvas, (width, height), (ix, iy), icon_sz, win.app_id);
        let text_x = (ix as u32) + icon_sz + 8;
        let title = if win.count > 1 {
            format!("[{}] {}", win.count, win.title)
        } else {
            win.title.to_owned()
        };
        let text = phantom_assets::fit_display(&title, 18.0, ww - 50.0);
        let ty = (wy + (wh - 20.0) * 0.5).max(0.0) as i32;
        if phantom_assets::draw_outlined_text(
            canvas,
            (width, height),
            (text_x as i32, ty),
            &text,
            18.0,
            if win.minimized && !win.active {
                MUTED
            } else {
                WHITE
            },
            2,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                width,
                height,
                text_x,
                (wy + (wh - 13.0) * 0.5).max(0.0) as u32,
                &text,
                if win.minimized && !win.active {
                    MUTED
                } else {
                    WHITE
                },
                style,
            );
        }
    }

    // Right crimson corner wedge with 3 tapered white/black graphic meter bars.
    let tray_active = cc_open || hovered == Some(TaskbarHit::ControlCenter);
    fill_poly(
        canvas,
        width,
        height,
        &[
            (tray_x - 4.0, 0.0),
            (wf, 0.0),
            (wf, hf),
            (tray_x - 28.0, hf),
        ],
        WHITE,
    );
    fill_poly(
        canvas,
        width,
        height,
        &[
            (tray_x + 1.0, 4.0),
            (wf, 4.0),
            (wf, hf),
            (tray_x - 23.0, hf),
        ],
        if tray_active { CRIMSON_HI } else { CRIMSON },
    );
    let vol_frac = match status.audio {
        crate::system_status::Audio::Volume(v) => v.min(100) as f32 / 100.0,
        crate::system_status::Audio::Muted | crate::system_status::Audio::Unavailable => 0.0,
    };
    let wifi_frac = match status.wifi {
        crate::system_status::WifiRadio::Enabled => 1.0,
        crate::system_status::WifiRadio::Disabled
        | crate::system_status::WifiRadio::Unavailable => 0.0,
    };
    let bat_frac = match power {
        crate::power::PowerStatus::Battery { percent, .. } => (*percent).min(100) as f32 / 100.0,
        crate::power::PowerStatus::NotPresent => 1.0,
        crate::power::PowerStatus::Unknown => 0.0,
    };
    let my = hf * 0.5 - 8.0;
    let bar_items = [(0usize, vol_frac), (1usize, wifi_frac), (2usize, bat_frac)];
    for (idx, frac) in bar_items {
        let gx = tray_x + 14.0 + idx as f32 * 88.0;
        let gy = my + 1.0;
        match idx {
            0 => {
                let icon_name = if frac > 0.01 {
                    "tray_volume.png"
                } else {
                    "tray_volume_mute.png"
                };
                phantom_assets::blit_icon(
                    canvas,
                    (width, height),
                    (gx as i32 - 4, gy as i32 - 3),
                    20,
                    icon_name,
                );
            }
            1 => {
                phantom_assets::blit_icon(
                    canvas,
                    (width, height),
                    (gx as i32 - 4, gy as i32 - 3),
                    20,
                    "tray_wifi.png",
                );
            }
            _ => {
                let icon_name = if frac < 0.25 {
                    "tray_battery_low.png"
                } else {
                    "tray_battery_full.png"
                };
                phantom_assets::blit_icon(
                    canvas,
                    (width, height),
                    (gx as i32 - 4, gy as i32 - 3),
                    20,
                    icon_name,
                );
            }
        }
        draw_tapered_meter(
            canvas,
            (width, height),
            (gx + 18.0, my, 54.0, 16.0),
            frac,
            WHITE,
        );
    }
}

pub fn hit_taskbar(
    (width, height): (u32, u32),
    window_count: usize,
    (x, y): (f64, f64),
) -> Option<TaskbarHit> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 || y > height as f64 {
        return None;
    }
    if x <= TB_START_W as f64 {
        return Some(TaskbarHit::StartMenu);
    }
    let tray_x = width.saturating_sub(TB_TRAY_W as u32) as f64;
    if x >= tray_x - 16.0 {
        return Some(TaskbarHit::ControlCenter);
    }
    for i in 0..window_count.min(TB_MAX_WINDOWS) {
        let (wx, _wy, ww, _wh) = taskbar_window_rect(i, window_count, (width, height));
        if wx as f64 + ww as f64 > tray_x - 10.0 {
            break;
        }
        if x >= wx as f64 && x <= (wx + ww + 10.0) as f64 {
            return Some(TaskbarHit::Window(i));
        }
    }
    None
}

// --- Angled Comic App Finder / Start Menu (Mockup #2) -----------------------

pub const START_W: u32 = 640;
pub const START_H: u32 = 470;
pub const START_MAX_APPS: usize = 7;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum StartCategory {
    #[default]
    Favorites,
    AllApps,
    System,
    Files,
    Terminal,
}

pub const START_CATEGORIES: [(StartCategory, &str); 5] = [
    (StartCategory::Favorites, "[ FAVORITES ]"),
    (StartCategory::AllApps, "[ ALL APPS ]"),
    (StartCategory::System, "[ SYSTEM TOOLS ]"),
    (StartCategory::Files, "[ FILES ]"),
    (StartCategory::Terminal, "[ TERMINAL ]"),
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StartHit {
    Category(StartCategory),
    SearchBox,
    App(usize),
    PowerLock,
    PowerLogout,
    PowerReboot,
    PowerShutdown,
}

fn start_cat_rect(index: usize) -> (f32, f32, f32, f32) {
    (26.0, 128.0 + index as f32 * 52.0, 178.0, 38.0)
}

fn start_search_rect() -> (f32, f32, f32, f32) {
    (226.0, 82.0, 268.0, 38.0)
}

fn start_app_rect(index: usize) -> (f32, f32, f32, f32) {
    (226.0, 130.0 + index as f32 * 38.0, 210.0, 33.0)
}

fn start_power_rect(index: usize) -> (f32, f32, f32, f32) {
    (472.0, 244.0 + index as f32 * 44.0, 148.0, 35.0)
}

type StartBase = Option<((usize, u32, String), Vec<u8>)>;
static START_BASE: Mutex<StartBase> = Mutex::new(None);

/// Free the painted menu background once the menu is closed.
pub fn clear_start_base() {
    *START_BASE.lock().unwrap_or_else(|e| e.into_inner()) = None;
}

fn paint_start_base(canvas: &mut [u8], (w, h): (u32, u32), style: &PanelStyle, user: &str) {
    canvas.fill(0);
    // Seamless speech-bubble panel = 2 overlapping CONVEX polygons (trapezoid + tail triangle)
    // drawn in 4 Z-layers so the dark gradient flows cleanly into the tail with ZERO seam!
    let trap_outer = [(0.0, 50.0), (542.0, 8.0), (498.0, 444.0), (30.0, 428.0)];
    let tail_outer = [(64.0, 412.0), (124.0, 414.0), (54.0, 470.0)];
    let trap_white = [(6.0, 56.0), (536.0, 14.0), (492.0, 438.0), (36.0, 422.0)];
    let tail_white = [(70.0, 408.0), (118.0, 410.0), (62.0, 462.0)];
    let trap_inner = [(12.0, 62.0), (528.0, 22.0), (485.0, 432.0), (42.0, 416.0)];
    let tail_inner = [(76.0, 400.0), (111.0, 402.0), (70.0, 448.0)];

    // 1. Hard offset drop shadow.
    let shift = |pts: &[(f32, f32)], dx: f32, dy: f32| -> Vec<(f32, f32)> {
        pts.iter().map(|&(x, y)| (x + dx, y + dy)).collect()
    };
    fill_poly(canvas, w, h, &shift(&trap_outer, 10.0, 8.0), 0xb800_0000);
    fill_poly(canvas, w, h, &shift(&tail_outer, 10.0, 8.0), 0xb800_0000);
    // 2. Thick 6px outer BLACK comic border.
    fill_poly(canvas, w, h, &trap_outer, INK);
    fill_poly(canvas, w, h, &tail_outer, INK);
    // 3. Thick 5px crisp WHITE paper-cut silhouette.
    fill_poly(canvas, w, h, &trap_white, WHITE);
    fill_poly(canvas, w, h, &tail_white, WHITE);
    // 4. Seamless obsidian inner body + gradient covering both trapezoid AND tail!
    fill_poly(canvas, w, h, &trap_inner, GRADIENT_KEY);
    fill_poly(canvas, w, h, &tail_inner, GRADIENT_KEY);
    fill_gradient_v(canvas, (w, h), (14, 24, 514, 428), 0xff4a_060c, INK);
    draw_halftone_dots(canvas, (w, h), (22, 70, 510, 420), 14, 1.8, 0x5500_0000);
    // Top-right bold crimson accent lines & diagonal slashes (Mockup #2).
    fill_poly(
        canvas,
        w,
        h,
        &[(412.0, 26.0), (528.0, 22.0), (518.0, 74.0), (390.0, 34.0)],
        CRIMSON,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(366.0, 30.0), (382.0, 29.0), (350.0, 70.0), (336.0, 70.0)],
        CRIMSON_HI,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(484.0, 24.0), (524.0, 22.0), (498.0, 122.0), (470.0, 122.0)],
        0x99d9_0416,
    );

    // Top-left diamond profile picture (~/.face or stylized Phantom star portrait) with BLACK outer frame!
    let (fx, fy, fr) = (46.0f32, 72.0f32, 34.0f32);
    fill_poly(
        canvas,
        w,
        h,
        &[
            (fx, fy - fr - 10.0),
            (fx + fr + 10.0, fy),
            (fx, fy + fr + 10.0),
            (fx - fr - 10.0, fy),
        ],
        INK,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[
            (fx, fy - fr - 5.0),
            (fx + fr + 5.0, fy),
            (fx, fy + fr + 5.0),
            (fx - fr - 5.0, fy),
        ],
        WHITE,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[
            (fx, fy - fr - 1.0),
            (fx + fr + 1.0, fy),
            (fx, fy + fr + 1.0),
            (fx - fr - 1.0, fy),
        ],
        CRIMSON,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[
            (fx, fy - fr + 3.0),
            (fx + fr - 3.0, fy),
            (fx, fy + fr - 3.0),
            (fx - fr + 3.0, fy),
        ],
        INK,
    );
    if let Some(face) = phantom_assets::load_profile_face() {
        phantom_assets::blit_face_diamond(canvas, (w, h), (fx, fy), fr - 4.0, &face);
    } else {
        draw_star(canvas, w, h, (fx, fy), (18.0, 7.2), -18.0, WHITE);
        draw_star(canvas, w, h, (fx, fy), (11.0, 4.4), -18.0, CRIMSON);
    }
    fill_tilted_rect(canvas, w, h, (72.0, 68.0, 136.0, 38.0), 6.0, 2.0, INK);
    fill_tilted_rect(canvas, w, h, (74.0, 70.0, 132.0, 34.0), 6.0, 2.0, WHITE);
    fill_tilted_rect(canvas, w, h, (77.0, 73.0, 126.0, 28.0), 6.0, 2.0, INK);
    let user_line = format!("USER: {}", user.to_uppercase());
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (86, 77),
        &compact_title(&user_line, 14),
        15.0,
        WHITE,
        1,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            w,
            h,
            84,
            80,
            &compact_title(&user_line, 13),
            WHITE,
            style,
        );
    }

    // Straddling top-right title ribbon with thick BLACK outer border + Anton outlined display font.
    fill_tilted_rect(canvas, w, h, (212.0, 19.0, 306.0, 46.0), 8.0, 2.5, INK);
    fill_tilted_rect(canvas, w, h, (216.0, 23.0, 298.0, 38.0), 8.0, 2.5, WHITE);
    fill_tilted_rect(canvas, w, h, (220.0, 27.0, 290.0, 30.0), 8.0, 2.5, INK);
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (232, 29),
        "PHANTOM // APPLICATIONS",
        21.0,
        WHITE,
        2,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            w,
            h,
            238,
            36,
            "[ PHANTOM // APPLICATIONS ]",
            WHITE,
            style,
        );
    }
}

#[allow(clippy::too_many_arguments)]
pub fn paint_start_menu(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    style: &PanelStyle,
    user: &str,
    category: StartCategory,
    search_query: &str,
    apps: &[(&str, &str, &str)],
    hovered: Option<StartHit>,
    selected_app: Option<usize>,
    scroll_info: (usize, usize),
) {
    // Everything that does not depend on hover, search or category is painted once per
    // opened menu; a hover change then only repaints the controls on top.
    let key = (canvas.len(), w, user.to_string());
    let mut base = START_BASE.lock().unwrap_or_else(|e| e.into_inner());
    match base.as_ref() {
        Some((cached, pixels)) if *cached == key => canvas.copy_from_slice(pixels),
        _ => {
            paint_start_base(canvas, (w, h), style, user);
            *base = Some((key, canvas.to_vec()));
        }
    }
    drop(base);

    // Left 5 dynamically tilted category pills with BLACK outer border + Anton font.
    for (i, (cat, label)) in START_CATEGORIES.iter().enumerate() {
        let (cx, cy, cw, ch) = start_cat_rect(i);
        let active = *cat == category;
        let is_hover = hovered == Some(StartHit::Category(*cat));
        fill_tilted_rect(
            canvas,
            w,
            h,
            (cx - 4.5, cy - 4.5, cw + 9.0, ch + 9.0),
            9.0,
            2.5,
            INK,
        );
        fill_tilted_rect(
            canvas,
            w,
            h,
            (cx - 2.0, cy - 2.0, cw + 4.0, ch + 4.0),
            9.0,
            2.5,
            WHITE,
        );
        fill_tilted_rect(
            canvas,
            w,
            h,
            (cx, cy, cw, ch),
            9.0,
            2.5,
            if active {
                CRIMSON
            } else if is_hover {
                0xff2e_080c
            } else {
                INK
            },
        );
        if phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            ((cx + 20.0) as i32, (cy + 9.0) as i32),
            label,
            15.5,
            WHITE,
            1,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                w,
                h,
                (cx + 14.0) as u32,
                (cy + 12.0) as u32,
                label,
                WHITE,
                style,
            );
        }
        if active {
            draw_star(
                canvas,
                w,
                h,
                (cx + cw - 18.0, cy + ch * 0.45),
                (8.0, 3.2),
                -18.0,
                WHITE,
            );
        }
    }

    // Slanted WHITE search box with thick BLACK outer border + Anton font + crimson corner star.
    let (sx, sy, sw, sh) = start_search_rect();
    fill_tilted_rect(
        canvas,
        w,
        h,
        (sx - 5.0, sy - 5.0, sw + 10.0, sh + 10.0),
        8.0,
        2.0,
        INK,
    );
    fill_tilted_rect(
        canvas,
        w,
        h,
        (sx - 2.0, sy - 2.0, sw + 4.0, sh + 4.0),
        8.0,
        2.0,
        WHITE,
    );
    fill_tilted_rect(
        canvas,
        w,
        h,
        (sx + 1.0, sy + 1.0, sw - 2.0, sh - 2.0),
        8.0,
        2.0,
        INK,
    );
    fill_tilted_rect(
        canvas,
        w,
        h,
        (sx + 3.0, sy + 3.0, sw - 6.0, sh - 6.0),
        8.0,
        2.0,
        WHITE,
    );
    let (stext, scol) = if search_query.is_empty() {
        ("SEARCH APPS...", 0xff5a_5a64)
    } else {
        (search_query, INK)
    };
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        ((sx + 16.0) as i32, (sy + 7.0) as i32),
        &compact_title(stext, 24),
        16.0,
        scol,
        0,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (sx + 16.0) as u32,
            (sy + 12.0) as u32,
            &compact_title(stext, 26),
            scol,
            style,
        );
    }
    // Crisp magnifying glass icon on the right side of the white search bar.
    let mg_x = (sx + sw - 24.0) as u32;
    let mg_y = (sy + 12.0) as u32;
    raster::fill_rounded_rect(canvas, w, h, mg_x, mg_y, 12, 12, 6, INK);
    raster::fill_rounded_rect(canvas, w, h, mg_x + 2, mg_y + 2, 8, 8, 4, WHITE);
    fill_poly(
        canvas,
        w,
        h,
        &[
            ((mg_x + 9) as f32, (mg_y + 10) as f32),
            ((mg_x + 15) as f32, (mg_y + 16) as f32),
            ((mg_x + 13) as f32, (mg_y + 18) as f32),
            ((mg_x + 7) as f32, (mg_y + 12) as f32),
        ],
        INK,
    );
    draw_star(
        canvas,
        w,
        h,
        (sx + sw + 2.0, sy + 4.0),
        (11.0, 4.4),
        12.0,
        WHITE,
    );
    draw_star(
        canvas,
        w,
        h,
        (sx + sw + 2.0, sy + 4.0),
        (7.0, 2.8),
        12.0,
        CRIMSON,
    );

    if apps.is_empty() {
        let (ax, ay, _, _) = start_app_rect(0);
        let text = crate::ui_language::t("No results").to_uppercase();
        phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            ((ax + 5.0) as i32, (ay + 6.0) as i32),
            &text,
            16.0,
            MUTED,
            1,
            INK,
        );
    }
    // Clean transparent/black app rows with REAL icons!
    for (i, (name, action, group)) in apps.iter().take(START_MAX_APPS).enumerate() {
        let (ax, ay, aw, ah) = start_app_rect(i);
        let is_hover =
            hovered == Some(StartHit::App(i)) || (hovered.is_none() && selected_app == Some(i));
        if is_hover {
            fill_slant_rect(canvas, w, h, (ax - 2.0, ay, aw + 4.0, ah), 7.0, WHITE);
            fill_slant_rect(canvas, w, h, (ax, ay + 2.0, aw, ah - 4.0), 7.0, CRIMSON_HI);
            draw_star(
                canvas,
                w,
                h,
                (ax + aw - 16.0, ay + ah * 0.5),
                (9.0, 3.6),
                -18.0,
                WHITE,
            );
            draw_star(
                canvas,
                w,
                h,
                (ax + aw - 16.0, ay + ah * 0.5),
                (4.5, 1.8),
                -18.0,
                INK,
            );
        }
        let icon_key = action
            .strip_prefix("desktop:")
            .and_then(|s| s.strip_suffix(".desktop"))
            .unwrap_or(*name);
        let ix = (ax + 5.0) as i32;
        let iy = (ay + (ah - 33.0) * 0.5) as i32;
        phantom_assets::blit_app_icon(canvas, (w, h), (ix, iy), 33, icon_key);
        let subtitle = crate::ui_language::t(group).to_uppercase();
        if phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            (ix + 39, (ay + 1.0) as i32),
            &phantom_assets::fit_display(name, 16.0, aw - 52.0),
            16.0,
            WHITE,
            2,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                w,
                h,
                (ix + 39) as u32,
                (ay + 5.0) as u32,
                &compact_title(name, 18),
                WHITE,
                style,
            );
        }
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (ix + 39) as u32,
            (ay + 19.0) as u32,
            &subtitle,
            if is_hover { WHITE } else { 0xffd0_d0da },
            style,
        );
    }

    // Crisp crimson scrollbar track + thumb when there are more apps than visible rows.
    let (scroll_off, total_apps) = scroll_info;
    if total_apps > START_MAX_APPS {
        let tx = 446.0f32;
        let ty = 132.0f32;
        let tw = 6.0f32;
        let th = 260.0f32;
        fill_slant_rect(canvas, w, h, (tx, ty, tw, th), 2.0, 0x9926_2630);
        let max_scroll = total_apps - START_MAX_APPS;
        let thumb_h = (th * START_MAX_APPS as f32 / total_apps as f32).clamp(24.0, th);
        let frac = (scroll_off.min(max_scroll)) as f32 / max_scroll as f32;
        let thumb_y = ty + (th - thumb_h) * frac;
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx - 1.0, thumb_y, tw + 2.0, thumb_h),
            2.0,
            WHITE,
        );
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx, thumb_y + 1.0, tw, thumb_h - 2.0),
            2.0,
            CRIMSON_HI,
        );
    }

    // 4 STACKED power buttons tucked cleanly on the right with thick BLACK outer border!
    for (i, (hit, label, icon_name)) in [
        (StartHit::PowerLock, "LOCK", "sys_lock.png"),
        (StartHit::PowerLogout, "LOGOUT", "sys_logout.png"),
        (StartHit::PowerReboot, "REBOOT", "sys_reboot.png"),
        (StartHit::PowerShutdown, "SHUTDOWN", "sys_power.png"),
    ]
    .into_iter()
    .enumerate()
    {
        let (px, py, pw, ph) = start_power_rect(i);
        let active = hovered == Some(hit);
        fill_tilted_rect(
            canvas,
            w,
            h,
            (px - 5.0, py - 5.0, pw + 10.0, ph + 10.0),
            8.0,
            2.0,
            INK,
        );
        fill_tilted_rect(
            canvas,
            w,
            h,
            (px - 2.5, py - 2.5, pw + 5.0, ph + 5.0),
            8.0,
            2.0,
            WHITE,
        );
        fill_tilted_rect(
            canvas,
            w,
            h,
            (px, py, pw, ph),
            8.0,
            2.0,
            if active { CRIMSON } else { INK },
        );
        if i == 3 && !active {
            fill_slant_rect(canvas, w, h, (px, py, 6.0, ph), 2.0, CRIMSON);
        }
        phantom_assets::blit_icon(
            canvas,
            (w, h),
            ((px + 12.0) as i32, (py + 7.0) as i32),
            22,
            icon_name,
        );
        if phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            ((px + 42.0) as i32, (py + 6.0) as i32),
            label,
            19.0,
            WHITE,
            2,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                w,
                h,
                (px + 42.0) as u32,
                (py + 11.0) as u32,
                label,
                WHITE,
                style,
            );
        }
    }
}

pub fn hit_start_menu(
    (_w, _h): (u32, u32),
    visible_apps: usize,
    (x, y): (f64, f64),
) -> Option<StartHit> {
    if !x.is_finite() || !y.is_finite() {
        return None;
    }
    let in_slant = |(rx, ry, rw, rh): (f32, f32, f32, f32), skew: f32| {
        if y < ry as f64 || y > (ry + rh) as f64 {
            return false;
        }
        let t = ((y as f32 - ry) / rh.max(1.0)).clamp(0.0, 1.0);
        let shift = (1.0 - t) * skew;
        x >= (rx + shift) as f64 && x <= (rx + rw + shift) as f64
    };
    // Check skewed power buttons first so they always win cleanly on the right edge.
    for (i, hit) in [
        StartHit::PowerLock,
        StartHit::PowerLogout,
        StartHit::PowerReboot,
        StartHit::PowerShutdown,
    ]
    .into_iter()
    .enumerate()
    {
        if in_slant(start_power_rect(i), 8.0) {
            return Some(hit);
        }
    }
    for (i, (cat, _)) in START_CATEGORIES.iter().enumerate() {
        let (cx, cy, cw, ch) = start_cat_rect(i);
        if in_slant((cx, cy - 4.0, cw, ch + 8.0), 8.0) {
            return Some(StartHit::Category(*cat));
        }
    }
    if in_slant(start_search_rect(), 8.0) {
        return Some(StartHit::SearchBox);
    }
    // Contiguous 38px vertical hit bands for apps prevent dead-gap flickering.
    for i in 0..visible_apps.min(START_MAX_APPS) {
        let (ax, ay, aw, _ah) = start_app_rect(i);
        if in_slant((ax, ay - 2.5, aw, 38.0), 7.0) {
            return Some(StartHit::App(i));
        }
    }
    None
}

// --- Angled Comic Control Center (Mockup #2) -------------------------------

pub const CC_W: u32 = 396;
pub const CC_H: u32 = 454;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CcTile {
    Wifi,
    Bluetooth,
    Dnd,
    NightLight,
    Mute,
    PowerMode,
    Music,
    Settings,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CcHit {
    Tile(CcTile),
    /// The right part of a tile: networks, devices or the next track.
    List(CcTile),
    VolumeSlider(u8),
    BrightnessSlider(u16),
}

const CC_TILES: [(CcTile, &str); 8] = [
    (CcTile::Wifi, "WI-FI"),
    (CcTile::Bluetooth, "BLUETOOTH"),
    (CcTile::Dnd, "DO NOT DIST."),
    (CcTile::NightLight, "NIGHT LIGHT"),
    (CcTile::Mute, "MUTE"),
    (CcTile::PowerMode, "POWER MODE"),
    (CcTile::Music, "MUSIC"),
    (CcTile::Settings, "SETTINGS"),
];

fn cc_tile_rect(index: usize) -> (f32, f32, f32, f32) {
    let col = (index % 2) as f32;
    let row = (index / 2) as f32;
    (43.0 + col * 160.0, 74.0 + row * 54.0, 148.0, 44.0)
}

/// Width of the arrow part at a tile's right end.
const CC_ARROW_W: f32 = 30.0;

fn cc_has_list(tile: CcTile) -> bool {
    matches!(tile, CcTile::Wifi | CcTile::Bluetooth | CcTile::Music)
}

fn cc_slider_rect(index: usize) -> (f32, f32, f32, f32) {
    (34.0, 314.0 + index as f32 * 48.0, 308.0, 18.0)
}

pub fn cc_slider_value(kind: u8, x: f64) -> u8 {
    let rect = cc_slider_rect(kind as usize);
    slider_pct(rect, x, if kind == 1 { 5 } else { 0 })
}

fn slider_pct(rect: (f32, f32, f32, f32), x: f64, min: u8) -> u8 {
    let f = ((x - rect.0 as f64) / rect.2 as f64).clamp(0.0, 1.0);
    (f * 100.0).round().max(min as f64) as u8
}

#[allow(clippy::too_many_arguments)]
pub fn paint_control_center(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    style: &PanelStyle,
    cc: &crate::meridian_control_center::ControlCenterState,
    status: &crate::system_status::SystemStatus,
    power: &crate::power::PowerStatus,
    hovered: Option<CcHit>,
) {
    canvas.fill(0);
    // Offset shadow + THICK 6px BLACK outer comic border + crisp white inner frame, SLANTED RIGHT.
    fill_poly(
        canvas,
        w,
        h,
        &[(38.0, 32.0), (396.0, 18.0), (366.0, 452.0), (14.0, 444.0)],
        0xc000_0000,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(28.0, 26.0), (390.0, 12.0), (360.0, 446.0), (4.0, 438.0)],
        INK,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(34.0, 32.0), (384.0, 18.0), (355.0, 440.0), (11.0, 432.0)],
        WHITE,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[(39.0, 37.0), (379.0, 23.0), (350.0, 435.0), (16.0, 427.0)],
        GRADIENT_KEY,
    );
    // Crimson-to-black halftone gradient interior matching Mockup #2.
    fill_gradient_v(canvas, (w, h), (16, 24, 362, 410), 0xff7a_0b10, INK);
    draw_halftone_dots(canvas, (w, h), (24, 34, 366, 426), 14, 1.8, 0x5500_0000);
    draw_star(
        canvas,
        w,
        h,
        (320.0, 344.0),
        (36.0, 14.0),
        -20.0,
        0x22ff_ffff,
    );

    // Straddling top title ribbon + white corner star.
    fill_slant_rect(canvas, w, h, (28.0, 14.0, 314.0, 34.0), 10.0, WHITE);
    fill_slant_rect(canvas, w, h, (31.0, 17.0, 308.0, 28.0), 10.0, INK);
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (46, 19),
        "QUICK SETTINGS // CONTROL CENTER",
        19.0,
        WHITE,
        2,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            w,
            h,
            42,
            26,
            "[ QUICK SETTINGS // CONTROL CENTER ]",
            WHITE,
            style,
        );
    }
    draw_burning_star(canvas, w, h, (366.0, 24.0), 15.0);

    let dnd_on = matches!(
        cc.dnd.ready().map(|r| r.dnd),
        Some(crate::luna_notifications::Dnd::On)
    );
    let dnd_avail = cc.dnd.ready().is_some();
    let night_on = cc.night == crate::night_shift::NightShift::On;
    let night_avail = !matches!(
        cc.night,
        crate::night_shift::NightShift::Loading | crate::night_shift::NightShift::Unavailable
    );

    let playing = cc
        .now_playing
        .as_ref()
        .is_some_and(|now| now.status == crate::media_keys::Playback::Playing);

    for (i, (tile, label)) in CC_TILES.iter().enumerate() {
        let (tx, ty, tw, th) = cc_tile_rect(i);
        let (on, avail) = match tile {
            CcTile::Wifi => (
                status.wifi == crate::system_status::WifiRadio::Enabled,
                status.wifi != crate::system_status::WifiRadio::Unavailable,
            ),
            CcTile::Bluetooth => (
                status.bluetooth == crate::system_status::BluetoothRadio::Enabled,
                status.bluetooth != crate::system_status::BluetoothRadio::Unavailable,
            ),
            CcTile::Dnd => (dnd_on, dnd_avail),
            CcTile::NightLight => (night_on, night_avail),
            CcTile::Mute => (
                status.audio == crate::system_status::Audio::Muted,
                status.audio != crate::system_status::Audio::Unavailable,
            ),
            CcTile::PowerMode => (
                cc.power_mode.active() == Some(crate::power_mode::Mode::Performance),
                cc.power_mode.next().is_some(),
            ),
            CcTile::Music => (playing, cc.now_playing.is_some()),
            CcTile::Settings => (false, true),
        };
        let is_hover = hovered == Some(CcHit::Tile(*tile));
        let fill = if !avail {
            0xff22_2228
        } else if on {
            CRIMSON
        } else if is_hover {
            0xff32_080e
        } else {
            CARD
        };
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx - 3.0, ty - 3.0, tw + 6.0, th + 6.0),
            7.0,
            INK,
        );
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx - 1.5, ty - 1.5, tw + 3.0, th + 3.0),
            7.0,
            if !avail { 0xff90_909e } else { WHITE },
        );
        fill_slant_rect(canvas, w, h, (tx, ty, tw, th), 7.0, fill);
        let icon_name = match tile {
            CcTile::Wifi => "tray_wifi.png",
            CcTile::Bluetooth => "tray_bluetooth.png",
            CcTile::Dnd => "app_security.png",
            CcTile::NightLight => "tray_clock.png",
            CcTile::Mute => {
                if on {
                    "tray_volume_mute.png"
                } else {
                    "tray_volume.png"
                }
            }
            CcTile::PowerMode => "tray_battery_full.png",
            CcTile::Music => "app_music_player.png",
            CcTile::Settings => "app_settings.png",
        };
        phantom_assets::blit_icon(
            canvas,
            (w, h),
            ((tx + 11.0) as i32, (ty + 9.0) as i32),
            26,
            icon_name,
        );
        let song = cc.now_playing.as_ref().map(|now| {
            let name = if now.title.is_empty() {
                &now.artist
            } else {
                &now.title
            };
            crate::fit_rice_text(name, (tw - 44.0 - CC_ARROW_W - 4.0) as u32, style)
        });
        let state_txt = if *tile == CcTile::Settings {
            "OPEN"
        } else if let (CcTile::PowerMode, Some(mode)) = (*tile, cc.power_mode.active()) {
            match mode {
                crate::power_mode::Mode::Saver => "SAVER",
                crate::power_mode::Mode::Balanced => "BALANCED",
                crate::power_mode::Mode::Performance => "PERFORMANCE",
            }
        } else if *tile == CcTile::Music {
            song.as_deref().unwrap_or("NOTHING ON")
        } else if !avail {
            "N/A"
        } else if on {
            "ON"
        } else {
            "OFF"
        };
        if phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            ((tx + 44.0) as i32, (ty + 3.0) as i32),
            label,
            15.0,
            if avail { WHITE } else { 0xffd0_d0da },
            1,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                w,
                h,
                (tx + 44.0) as u32,
                (ty + 8.0) as u32,
                label,
                if avail { WHITE } else { 0xffd0_d0da },
                style,
            );
        }
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (tx + 44.0) as u32,
            (ty + 23.0) as u32,
            state_txt,
            if on { WHITE } else { 0xffd0_d0da },
            style,
        );
        if cc_has_list(*tile) && avail {
            let left = tx + tw - CC_ARROW_W;
            let part = (left, ty, CC_ARROW_W, th);
            let lit = hovered == Some(CcHit::List(*tile));
            let (back, ink) = if lit { (WHITE, INK) } else { (INK, WHITE) };
            fill_slant_rect(canvas, w, h, part, 7.0, back);
            let (x, y) = (left + CC_ARROW_W / 2.0 + 3.0, ty + th / 2.0);
            let arrow = [(x + 6.0, y), (x - 5.0, y - 8.0), (x - 5.0, y + 8.0)];
            fill_poly(canvas, w, h, &arrow, ink);
            if *tile == CcTile::Music {
                // Next track: the arrow runs against a bar.
                let bar = [
                    (x + 6.0, y - 8.0),
                    (x + 9.0, y - 8.0),
                    (x + 9.0, y + 8.0),
                    (x + 6.0, y + 8.0),
                ];
                fill_poly(canvas, w, h, &bar, ink);
            }
        }
    }

    // Tapered wedge volume slider with white 5-point star thumb.
    let vol_pct = cc
        .volume_override
        .map(|v| v.min(100) as u8)
        .unwrap_or(match status.audio {
            crate::system_status::Audio::Volume(v) => v.min(100) as u8,
            crate::system_status::Audio::Muted | crate::system_status::Audio::Unavailable => 0,
        });
    let vr = cc_slider_rect(0);
    crate::draw_rice_text(
        canvas,
        w,
        h,
        vr.0 as u32,
        (vr.1 - 17.0) as u32,
        &format!("VOLUME: {vol_pct}%"),
        WHITE,
        style,
    );
    draw_tapered_meter(canvas, (w, h), vr, vol_pct as f32 / 100.0, WHITE);
    let vsx = vr.0 + (vr.2 * vol_pct as f32 / 100.0).clamp(10.0, vr.2 - 10.0);
    let vsy = vr.1 + vr.3 * 0.5;
    draw_star(canvas, w, h, (vsx, vsy), (11.5, 4.6), -18.0, INK);
    draw_star(canvas, w, h, (vsx, vsy), (9.0, 3.6), -18.0, WHITE);
    draw_star(canvas, w, h, (vsx, vsy), (4.0, 1.6), -18.0, CRIMSON);

    // Tapered wedge brightness slider with white 5-point star thumb.
    let br = cc_slider_rect(1);
    let bri_pct = cc.display_override.or(cc.display_brightness);
    let bri_label = match bri_pct {
        Some(v) => format!("BRIGHTNESS: {}%", v.min(100)),
        None => "BRIGHTNESS: UNAVAILABLE".to_owned(),
    };
    crate::draw_rice_text(
        canvas,
        w,
        h,
        br.0 as u32,
        (br.1 - 17.0) as u32,
        &bri_label,
        if bri_pct.is_some() { WHITE } else { MUTED },
        style,
    );
    draw_tapered_meter(
        canvas,
        (w, h),
        br,
        bri_pct.map_or(0.0, |v| v.min(100) as f32 / 100.0),
        WHITE,
    );
    if let Some(v) = bri_pct {
        let bsx = br.0 + (br.2 * v.min(100) as f32 / 100.0).clamp(10.0, br.2 - 10.0);
        let bsy = br.1 + br.3 * 0.5;
        draw_star(canvas, w, h, (bsx, bsy), (11.5, 4.6), -18.0, INK);
        draw_star(canvas, w, h, (bsx, bsy), (9.0, 3.6), -18.0, WHITE);
        draw_star(canvas, w, h, (bsx, bsy), (4.0, 1.6), -18.0, CRIMSON);
    }

    // Tapered battery wedge bar at bottom.
    let (bat_label, bat_frac) = match power {
        crate::power::PowerStatus::Battery { percent, charging } => (
            if *charging {
                format!(
                    "{}: {percent}% [{}]",
                    crate::ui_language::t("Battery").to_uppercase(),
                    crate::ui_language::t("Charging").to_uppercase()
                )
            } else {
                format!(
                    "{}: {percent}%",
                    crate::ui_language::t("Battery").to_uppercase()
                )
            },
            (*percent).min(100) as f32 / 100.0,
        ),
        crate::power::PowerStatus::NotPresent => ("AC POWER".to_owned(), 1.0),
        crate::power::PowerStatus::Unknown => ("BATTERY: UNKNOWN".to_owned(), 0.0),
    };
    crate::draw_rice_text(canvas, w, h, 30, 390, &bat_label, WHITE, style);
    draw_tapered_meter(
        canvas,
        (w, h),
        (30.0, 407.0, 308.0, 14.0),
        bat_frac,
        CRIMSON,
    );
}

pub fn hit_control_center(
    (_w, _h): (u32, u32),
    has_brightness: bool,
    (x, y): (f64, f64),
) -> Option<CcHit> {
    if !x.is_finite() || !y.is_finite() {
        return None;
    }
    for (i, (tile, _)) in CC_TILES.iter().enumerate() {
        let (tx, ty, tw, th) = cc_tile_rect(i);
        if x >= tx as f64 && x <= (tx + tw + 7.0) as f64 && y >= ty as f64 && y <= (ty + th) as f64
        {
            let list = cc_has_list(*tile) && x >= f64::from(tx + tw - CC_ARROW_W);
            return Some(if list {
                CcHit::List(*tile)
            } else {
                CcHit::Tile(*tile)
            });
        }
    }
    let vr = cc_slider_rect(0);
    if x >= (vr.0 - 10.0) as f64
        && x <= (vr.0 + vr.2 + 10.0) as f64
        && y >= (vr.1 - 14.0) as f64
        && y <= (vr.1 + vr.3 + 14.0) as f64
    {
        return Some(CcHit::VolumeSlider(slider_pct(vr, x, 0)));
    }
    if has_brightness {
        let br = cc_slider_rect(1);
        if x >= (br.0 - 10.0) as f64
            && x <= (br.0 + br.2 + 10.0) as f64
            && y >= (br.1 - 14.0) as f64
            && y <= (br.1 + br.3 + 14.0) as f64
        {
            return Some(CcHit::BrightnessSlider(u16::from(slider_pct(br, x, 5))));
        }
    }
    None
}

// --- Phantom Right-Click Desktop Context Menu (Mockup d576d3e79f930816(1)) ---

/// Noir-Comic taskbar right-click context menu for Phantom.
pub fn paint_task_menu(
    canvas: &mut [u8],
    style: &PanelStyle,
    rows: &[crate::task_menu::Row],
    selected: usize,
    hovered: Option<usize>,
) {
    let metrics = crate::task_menu::metrics(style);
    let (w, h) = (metrics.width(), metrics.height(rows));
    let bw = metrics.body_width.min(w);
    let bh = metrics.body_height(rows).min(h);
    canvas.fill(0);

    // Hard offset drop shadow.
    raster::fill_rect(
        canvas,
        w,
        h,
        3.min(w),
        3.min(h),
        bw.min(w.saturating_sub(3)),
        bh.min(h.saturating_sub(3)),
        0xb800_0000,
    );
    // Crisp white outer border + obsidian body + crimson left accent stripe.
    raster::fill_rect(canvas, w, h, 0, 0, bw, bh, WHITE);
    if bw > 4 && bh > 4 {
        raster::fill_rect(canvas, w, h, 2, 2, bw - 4, bh - 4, INK);
        raster::fill_rect(canvas, w, h, 2, 2, 4, bh - 4, CRIMSON);
    }

    for (index, row) in rows.iter().enumerate() {
        let y = metrics.row_y(rows, index);
        if row.separator && y >= metrics.separator {
            let sep_y = y - metrics.separator / 2;
            raster::fill_rect(canvas, w, h, 10, sep_y, bw.saturating_sub(18), 1, CRIMSON);
        }
        let active =
            row.enabled && (hovered == Some(index) || (hovered.is_none() && selected == index));
        if active {
            let rh = metrics.row.saturating_sub(2);
            raster::fill_rect(canvas, w, h, 7, y + 1, bw.saturating_sub(12), rh, WHITE);
            raster::fill_rect(
                canvas,
                w,
                h,
                9,
                y + 2,
                bw.saturating_sub(16),
                rh.saturating_sub(2),
                CRIMSON_HI,
            );
            draw_star(
                canvas,
                w,
                h,
                (bw.saturating_sub(17) as f32, (y + metrics.row / 2) as f32),
                (6.0, 2.4),
                -18.0,
                WHITE,
            );
        }
        let (plain, _mnemonic) = crate::xp_menu::split_mnemonic(row.item.marked_label());
        let label = plain.to_uppercase();
        let fg = if !row.enabled { 0xff6a_6a78 } else { WHITE };
        let text_y = (y + metrics.row.saturating_sub(15) / 2) as i32;
        if phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            (15, text_y),
            &label,
            14.0,
            fg,
            1,
            INK,
        ) == 0
        {
            crate::draw_rice_text(
                canvas,
                w,
                h,
                15,
                y + metrics.row.saturating_sub(8 * style.font_scale) / 2,
                &label,
                fg,
                style,
            );
        }
    }
}

/// Desktop icon caption on a black sticker, crimson while selected.
pub fn paint_icon_label(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    label: &str,
    selected: bool,
    style: &PanelStyle,
) {
    let label = phantom_assets::fit_display(label, 13.0, w as f32 - 16.0);
    let tw = phantom_assets::measure_display_text(&label, 13.0) as f32;
    let x = ((w as f32 - tw) * 0.5).max(6.0);
    let fill = if selected { CRIMSON } else { INK };
    fill_slant_rect(canvas, w, h, (x - 7.0, 57.0, tw + 11.0, 21.0), 3.0, WHITE);
    fill_slant_rect(canvas, w, h, (x - 5.5, 58.5, tw + 8.0, 18.0), 3.0, fill);
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (x as i32, 59),
        &label,
        13.0,
        WHITE,
        0,
        INK,
    ) == 0
    {
        let label = crate::fit_rice_text(&label, w - 12, style);
        crate::draw_rice_text(canvas, w, h, x as u32, 62, &label, WHITE, style);
    }
}

fn desktop_menu_label(item: crate::meridian_desktop::MenuItem) -> String {
    format!("[ {} ]", item.label().trim_end_matches('.').to_uppercase())
}

/// Wide enough for the longest label (German needs more than the usual width).
pub fn desktop_menu_width(state: &crate::meridian_desktop::MeridianDesktopMenuState) -> u32 {
    let usual = crate::meridian_desktop::MENU_WIDTH;
    state
        .items
        .iter()
        .map(|&(item, _)| {
            phantom_assets::measure_display_text(&desktop_menu_label(item), 14.0) as u32 + 42
        })
        .max()
        .unwrap_or(0)
        .clamp(usual, usual + 164)
}

/// Noir-Comic desktop context menu reusing `meridian_desktop`'s exact row geometry.
pub fn paint_desktop_menu(
    canvas: &mut [u8],
    state: &crate::meridian_desktop::MeridianDesktopMenuState,
    style: &PanelStyle,
) {
    let w = state.width;
    let h = state.height();
    let row_h = crate::meridian_desktop::MENU_ROW_H;
    let pad_y = crate::meridian_desktop::MENU_PAD_Y;

    for px in canvas.chunks_exact_mut(4) {
        px.copy_from_slice(&INK.to_le_bytes());
    }
    // Thick white outer sticker border + crimson corner slashes.
    raster::fill_rect(canvas, w, h, 0, 0, w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, h.saturating_sub(3), w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, 0, 3, h, WHITE);
    raster::fill_rect(canvas, w, h, w.saturating_sub(3), 0, 3, h, WHITE);
    fill_poly(
        canvas,
        w,
        h,
        &[(0.0, 0.0), (22.0, 0.0), (0.0, 22.0)],
        CRIMSON,
    );
    fill_poly(
        canvas,
        w,
        h,
        &[
            (w as f32, h as f32),
            ((w.saturating_sub(22)) as f32, h as f32),
            (w as f32, (h.saturating_sub(22)) as f32),
        ],
        CRIMSON,
    );

    let active = state.hovered.or((!state.fresh).then_some(state.selected));
    for (idx, &(item, enabled)) in state.items.iter().enumerate() {
        let ry = pad_y + idx as u32 * row_h;
        let hl = enabled && active == Some(idx);
        if state.divider_before(idx) {
            raster::fill_rect(canvas, w, h, 10, ry, w.saturating_sub(20), 2, CRIMSON);
        }
        if hl {
            fill_slant_rect(
                canvas,
                w,
                h,
                (
                    5.0,
                    (ry + 1) as f32,
                    (w.saturating_sub(14)) as f32,
                    (row_h.saturating_sub(2)) as f32,
                ),
                4.0,
                WHITE,
            );
            fill_slant_rect(
                canvas,
                w,
                h,
                (
                    6.0,
                    (ry + 2) as f32,
                    (w.saturating_sub(16)) as f32,
                    (row_h.saturating_sub(4)) as f32,
                ),
                4.0,
                CRIMSON,
            );
            draw_star(
                canvas,
                w,
                h,
                (16.0, ry as f32 + row_h as f32 * 0.5),
                (5.0, 2.0),
                -18.0,
                WHITE,
            );
        } else if enabled {
            draw_star(
                canvas,
                w,
                h,
                (16.0, ry as f32 + row_h as f32 * 0.5),
                (5.0, 2.0),
                -18.0,
                WHITE,
            );
        }
        let fg = if enabled { WHITE } else { 0xff6a_6a78 };
        let label = desktop_menu_label(item);
        let label = phantom_assets::fit_display(&label, 14.0, w as f32 - 40.0);
        if phantom_assets::draw_outlined_text(
            canvas,
            (w, h),
            (28, ry as i32 + 3),
            &label,
            14.0,
            fg,
            1,
            INK,
        ) == 0
        {
            crate::draw_rice_text(canvas, w, h, 28, ry + 6, &label, fg, style);
        }
    }
}

// --- Phantom Alt-Tab Window Switcher (Mockup 10-alt-tab.jpeg) ----------------

/// Card `(x, y, w, h)` of the switcher strip, which centers the selected card.
fn switcher_card_rect((wf, hf): (f32, f32), i: usize, selected: usize) -> (f32, f32, f32, f32) {
    let card_h = (hf * 0.22).clamp(58.0, 210.0);
    let card_w = card_h * 1.3;
    let scale = if i == selected { 1.32 } else { 0.94 };
    let (cw, ch) = (card_w * scale, card_h * scale);
    let x = wf * 0.5 + (i as f32 - selected as f32) * (card_w * 1.16 + 30.0) - cw * 0.5;
    (x, hf * 0.5 - ch * 0.5, cw, ch)
}

pub fn hit_app_switcher(
    (w, h): (u32, u32),
    state: &crate::meridian_windows::AppSwitcherState,
    (x, y): (f64, f64),
) -> Option<usize> {
    let inside = |i: usize| {
        let (rx, ry, rw, rh) = switcher_card_rect((w as f32, h as f32), i, state.selected);
        (f64::from(rx)..f64::from(rx + rw)).contains(&x)
            && (f64::from(ry)..f64::from(ry + rh)).contains(&y)
    };
    Some(state.selected)
        .filter(|&i| inside(i))
        .or_else(|| (0..state.apps.len()).find(|&i| inside(i)))
}

/// Full Noir-Comic Alt-Tab window switcher matching `10-alt-tab.jpeg`.
pub fn paint_app_switcher(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    state: &crate::meridian_windows::AppSwitcherState,
    style: &PanelStyle,
) {
    if w == 0 || h == 0 {
        return;
    }
    let wf = w as f32;
    let hf = h as f32;

    // Crimson-to-black radial vignette scrim with halftone dots.
    let cx = wf * 0.5;
    let cy = hf * 0.5;
    let max_d = (cx * cx + cy * cy).sqrt().max(1.0);
    let sf = raster::paint_factor();
    let (pw, ph) = raster::buffer_size((w, h), raster::paint_scale());
    for y in 0..ph {
        let dy = y as f32 / sf - cy;
        for x in 0..pw {
            let dx = x as f32 / sf - cx;
            let t = ((dx * dx + dy * dy).sqrt() / max_d).clamp(0.0, 1.0);
            let r = (13.0 + (138.0 - 13.0) * t * t) as u8;
            let g = (13.0 + (14.0 - 13.0) * t * t) as u8;
            let b = (15.0 + (18.0 - 15.0) * t * t) as u8;
            let a = (205.0 + 36.0 * t).min(242.0) as u8;
            let idx = ((y * pw + x) * 4) as usize;
            if idx + 3 < canvas.len() {
                canvas[idx] = b;
                canvas[idx + 1] = g;
                canvas[idx + 2] = r;
                canvas[idx + 3] = a;
            }
        }
    }
    draw_halftone_dots(canvas, (w, h), (0, 0, w, h), 18, 1.8, 0x3300_0000);

    // Tilted top header banner: SWITCH TARGET // WINDOW SWITCHER [ ALT + TAB ].
    let bw = (wf * 0.72).clamp(320.0, 680.0);
    let bh = 38.0f32.min(hf * 0.22);
    let bx = (wf - bw) * 0.5;
    let by = 10.0f32;
    let tilt = (bh * 0.26).min(10.0);
    // Outer crimson jagged backing.
    fill_poly(
        canvas,
        w,
        h,
        &[
            (bx - 10.0, by + tilt + 3.0),
            (bx + bw + 8.0, by - 3.0),
            (bx + bw - 14.0, by + bh + 4.0),
            (bx - 18.0, by + bh + tilt + 4.0),
        ],
        CRIMSON,
    );
    // Inner obsidian comic banner.
    fill_poly(
        canvas,
        w,
        h,
        &[
            (bx, by + tilt),
            (bx + bw, by),
            (bx + bw - 16.0, by + bh),
            (bx - 10.0, by + bh + tilt),
        ],
        INK,
    );
    let title_txt = "SWITCH TARGET // WINDOW SWITCHER [ ALT + TAB ]";
    let tw = phantom_assets::measure_display_text(title_txt, 19.0);
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (((wf - tw as f32) * 0.5) as i32, (by + 8.0) as i32),
        title_txt,
        19.0,
        WHITE,
        2,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            w,
            h,
            ((wf - (title_txt.len() as f32 * 7.2)) * 0.5).max(8.0) as u32,
            (by + 12.0) as u32,
            title_txt,
            WHITE,
            style,
        );
    }
    draw_burning_star(canvas, w, h, (bx + 10.0, by + bh * 0.65), 16.0);
    draw_star(
        canvas,
        w,
        h,
        (bx + bw - 16.0, by + bh * 0.45),
        (14.0, 5.5),
        15.0,
        WHITE,
    );
    draw_star(
        canvas,
        w,
        h,
        (bx + bw - 16.0, by + bh * 0.45),
        (7.5, 3.0),
        15.0,
        CRIMSON,
    );

    // Horizontal strip of skewed window cards with scaled-up center active card.
    let count = state.apps.len();
    if count == 0 {
        return;
    }
    let selected = state.selected.min(count - 1);
    let skew = 12.0f32;

    // Draw inactive cards first so the active card cleanly overlaps neighbors.
    for pass in 0..2 {
        for (i, app) in state.apps.iter().enumerate() {
            let is_sel = i == selected;
            if (pass == 0 && is_sel) || (pass == 1 && !is_sel) {
                continue;
            }
            let (rx, ry, cw, ch) = switcher_card_rect((wf, hf), i, selected);
            if rx + cw < -40.0 || rx > wf + 40.0 {
                continue;
            }
            if is_sel {
                // Red starburst spikes bursting around the active card corners.
                draw_star(
                    canvas,
                    w,
                    h,
                    (rx + 6.0, ry + 6.0),
                    (22.0, 8.0),
                    -25.0,
                    CRIMSON_HI,
                );
                draw_star(
                    canvas,
                    w,
                    h,
                    (rx + cw + skew - 6.0, ry + 6.0),
                    (22.0, 8.0),
                    20.0,
                    CRIMSON_HI,
                );
                draw_star(
                    canvas,
                    w,
                    h,
                    (rx + 2.0, ry + ch - 4.0),
                    (18.0, 7.0),
                    -10.0,
                    CRIMSON,
                );
                draw_star(
                    canvas,
                    w,
                    h,
                    (rx + cw - 4.0, ry + ch - 2.0),
                    (24.0, 9.0),
                    12.0,
                    CRIMSON_HI,
                );
            }
            // Triple frame: offset black shadow, thick white border, crimson backdrop.
            fill_slant_rect(canvas, w, h, (rx + 5.0, ry + 5.0, cw, ch), skew, INK);
            fill_slant_rect(
                canvas,
                w,
                h,
                (rx - 4.0, ry - 4.0, cw + 8.0, ch + 8.0),
                skew,
                WHITE,
            );
            fill_slant_rect(
                canvas,
                w,
                h,
                (rx, ry, cw, ch),
                skew,
                if is_sel { CRIMSON } else { 0xff8c_0612 },
            );
            // Comic speedlines behind the app icon.
            if is_sel {
                fill_poly(
                    canvas,
                    w,
                    h,
                    &[
                        (rx + cw * 0.1 + skew, ry),
                        (rx + cw * 0.34 + skew, ry),
                        (rx + cw * 0.08, ry + ch),
                        (rx, ry + ch),
                    ],
                    0x55ff_ffff,
                );
                fill_poly(
                    canvas,
                    w,
                    h,
                    &[
                        (rx + cw * 0.72 + skew, ry),
                        (rx + cw * 0.92 + skew, ry),
                        (rx + cw * 0.68, ry + ch),
                        (rx + cw * 0.56, ry + ch),
                    ],
                    0x5500_0000,
                );
            }
            // App icon EXCLUSIVELY from assets/icons/phantom/.
            let icon_sz = (ch * 0.52).clamp(28.0, 120.0) as u32;
            let ix = (rx + skew * 0.5 + (cw - icon_sz as f32) * 0.5) as i32;
            let iy = (ry + (ch - icon_sz as f32) * 0.42) as i32;
            phantom_assets::blit_app_icon(canvas, (w, h), (ix, iy), icon_sz, &app.app_id);

            // Caption bar overlapping the bottom white edge.
            let label =
                phantom_assets::fit_display(&app.display_name.to_uppercase(), 13.0, cw - 16.0);
            fill_slant_rect(
                canvas,
                w,
                h,
                (rx - 4.0, ry + ch - 20.0, cw + 8.0, 24.0),
                6.0,
                INK,
            );
            fill_slant_rect(
                canvas,
                w,
                h,
                (rx - 2.0, ry + ch - 18.0, cw + 4.0, 20.0),
                6.0,
                WHITE,
            );
            fill_slant_rect(canvas, w, h, (rx, ry + ch - 16.0, cw, 16.0), 6.0, INK);
            let lw = phantom_assets::measure_display_text(&label, 13.0) as f32;
            if phantom_assets::draw_outlined_text(
                canvas,
                (w, h),
                ((rx + (cw - lw) * 0.5) as i32, (ry + ch - 16.0) as i32),
                &label,
                13.0,
                WHITE,
                1,
                INK,
            ) == 0
            {
                crate::draw_rice_text(
                    canvas,
                    w,
                    h,
                    (rx + 8.0).max(0.0) as u32,
                    (ry + ch - 13.0).max(0.0) as u32,
                    &label,
                    WHITE,
                    style,
                );
            }

            if is_sel {
                // Active target top ribbon (generous width so * stays cleanly inside).
                let rib = format!(
                    "* ACTIVE TARGET: {} *",
                    compact_title(&app.display_name.to_uppercase(), 18)
                );
                let rw = (cw + 76.0).min(wf - 16.0);
                let rbx = (cx - rw * 0.5).max(8.0);
                let rby = (ry - 28.0).max(4.0);
                fill_slant_rect(
                    canvas,
                    w,
                    h,
                    (rbx - 4.0, rby - 4.0, rw + 8.0, 26.0),
                    8.0,
                    INK,
                );
                fill_slant_rect(
                    canvas,
                    w,
                    h,
                    (rbx - 2.0, rby - 2.0, rw + 4.0, 22.0),
                    8.0,
                    WHITE,
                );
                fill_slant_rect(canvas, w, h, (rbx, rby, rw, 18.0), 8.0, INK);
                let rtw = phantom_assets::measure_display_text(&rib, 15.0);
                phantom_assets::draw_outlined_text(
                    canvas,
                    (w, h),
                    ((cx - rtw as f32 * 0.5) as i32, (rby + 1.0) as i32),
                    &rib,
                    15.0,
                    WHITE,
                    1,
                    INK,
                );

                // TARGET SELECTED badge bottom-right.
                let badge_x = (rx + cw - 96.0).min(wf - 112.0);
                let badge_y = (ry + ch - 40.0).max(0.0);
                fill_slant_rect(
                    canvas,
                    w,
                    h,
                    (badge_x - 4.0, badge_y - 4.0, 108.0, 23.0),
                    6.0,
                    INK,
                );
                fill_slant_rect(
                    canvas,
                    w,
                    h,
                    (badge_x - 2.0, badge_y - 2.0, 104.0, 19.0),
                    6.0,
                    WHITE,
                );
                fill_slant_rect(canvas, w, h, (badge_x, badge_y, 100.0, 15.0), 6.0, CRIMSON);
                crate::draw_rice_text(
                    canvas,
                    w,
                    h,
                    (badge_x + 12.0) as u32,
                    (badge_y + 2.0) as u32,
                    "SELECTED",
                    WHITE,
                    style,
                );
            }
        }
    }

    // Bottom metadata bar + comic-framed keybind hint ribbon with proper spacing.
    let sel = &state.apps[selected];
    let meta = format!(
        "APP: {}  //  WINDOWS: {}",
        sel.app_id,
        sel.window_indices.len()
    );
    let hint = "HOLD [ALT] + [TAB] TO SELECT  //  RELEASE TO SWITCH";
    let mw = (wf * 0.78).clamp(280.0, 560.0);
    let mx = (wf - mw) * 0.5;
    let my = (hf - 56.0).max(0.0);
    fill_slant_rect(canvas, w, h, (mx - 4.0, my - 4.0, mw + 8.0, 28.0), 6.0, INK);
    fill_slant_rect(
        canvas,
        w,
        h,
        (mx - 2.0, my - 2.0, mw + 4.0, 24.0),
        6.0,
        WHITE,
    );
    fill_slant_rect(canvas, w, h, (mx, my, mw, 20.0), 6.0, INK);
    crate::draw_rice_text(
        canvas,
        w,
        h,
        (mx + 16.0) as u32,
        (my + 4.0) as u32,
        &compact_title(&meta, 56),
        WHITE,
        style,
    );
    let hw = (wf * 0.82).clamp(320.0, 620.0);
    let hx = (wf - hw) * 0.5;
    let hy = (hf - 28.0).max(0.0);
    fill_slant_rect(canvas, w, h, (hx - 3.0, hy - 3.0, hw + 6.0, 24.0), 6.0, INK);
    fill_slant_rect(
        canvas,
        w,
        h,
        (hx - 1.5, hy - 1.5, hw + 3.0, 21.0),
        6.0,
        WHITE,
    );
    fill_slant_rect(canvas, w, h, (hx, hy, hw, 18.0), 6.0, CRIMSON);
    let htw = phantom_assets::measure_display_text(hint, 13.5);
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (((wf - htw as f32) * 0.5).max(8.0) as i32, (hy + 1.0) as i32),
        hint,
        13.5,
        WHITE,
        1,
        INK,
    ) == 0
    {
        crate::draw_rice_text(
            canvas,
            w,
            h,
            ((wf - (hint.len() as f32 * 6.8)) * 0.5).max(8.0) as u32,
            (hy + 3.0) as u32,
            hint,
            WHITE,
            style,
        );
    }
}

/// Phantom Noir-Comic chrome for FileTrash, EmptyBin, FileRename, Run, Help,
/// and session dialogs (`TurnOff`, `LogOff`, `CloseApps`). Matches all exact
/// `crate::luna_dialog::hit` rectangles.
/// Slanted paper-cut power button with its own symbol; the focused one is lifted.
#[allow(clippy::too_many_arguments)]
fn paint_power_card(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    style: &PanelStyle,
    (x, y): (f32, f32),
    choice: crate::luna_dialog::Choice,
    bg: u32,
    usable: bool,
    lifted: bool,
) {
    use crate::luna_dialog::Choice;
    use crate::meridian_glyphs::{paint, Shape};
    let y = if lifted { y - 3.0 } else { y };
    let fg = if usable { WHITE } else { MUTED };
    let shadow = if lifted { WHITE } else { CRIMSON };
    fill_tilted_rect(
        canvas,
        w,
        h,
        (x + 3.0, y + 6.0, 84.0, 88.0),
        9.0,
        4.0,
        shadow,
    );
    fill_tilted_rect(canvas, w, h, (x - 2.0, y + 2.0, 84.0, 88.0), 9.0, 4.0, fg);
    fill_tilted_rect(canvas, w, h, (x + 0.6, y + 4.4, 78.8, 83.0), 8.4, 3.8, INK);
    fill_tilted_rect(canvas, w, h, (x + 3.0, y + 6.8, 74.0, 78.2), 7.8, 3.6, bg);

    let (cx, cy) = (x + 44.0, y + 34.0);
    // Every symbol is drawn twice: a thick ink cut-out below, the light shape above.
    for (grow, color) in [(2.4, INK), (0.0, fg)] {
        let mut poly = |pts: &[(f32, f32)]| {
            let mid = pts.iter().fold((0.0, 0.0), |m, p| (m.0 + p.0, m.1 + p.1));
            let mid = (mid.0 / pts.len() as f32, mid.1 / pts.len() as f32);
            let pts: Vec<_> = pts
                .iter()
                .map(|p| {
                    let d = (p.0 - mid.0, p.1 - mid.1);
                    let k = 1.0 + grow * 1.3 / d.0.hypot(d.1).max(1.0);
                    (cx + mid.0 + d.0 * k, cy + mid.1 + d.1 * k)
                })
                .collect();
            fill_poly(canvas, w, h, &pts, color);
        };
        match choice {
            Choice::TurnOff => {
                poly(&[(-2.0, -23.0), (6.0, -24.0), (3.0, 1.0), (-3.0, 1.0)]);
                let ring = Shape::Arc {
                    c: (cx, cy + 1.0),
                    r: 16.0,
                    a0: (-52.0f32).to_radians(),
                    a1: (232.0f32).to_radians(),
                    w: 3.6 + grow * 2.0,
                };
                paint(canvas, w, h, &[ring], color, 1.0);
            }
            Choice::Restart => {
                poly(&[(7.0, -24.0), (25.0, -13.0), (6.0, -3.0)]);
                let ring = Shape::Arc {
                    c: (cx, cy + 1.0),
                    r: 16.0,
                    a0: (-20.0f32).to_radians(),
                    a1: (268.0f32).to_radians(),
                    w: 3.6 + grow * 2.0,
                };
                paint(canvas, w, h, &[ring], color, 1.0);
            }
            Choice::LogOff => {
                poly(&[(-21.0, -20.0), (-2.0, -23.0), (-4.0, 21.0), (-22.0, 17.0)]);
                poly(&[(3.0, -4.0), (12.0, -5.0), (12.0, 5.0), (3.0, 4.0)]);
                poly(&[(11.0, -13.0), (26.0, 0.0), (10.0, 13.0)]);
            }
            _ => {
                // Stand by / hibernate: a jagged double "Z".
                poly(&[(-19.0, -8.0), (6.0, -11.0), (5.0, -4.0), (-20.0, -1.0)]);
                poly(&[(-3.0, -7.0), (6.0, -8.0), (-10.0, 14.0), (-19.0, 15.0)]);
                poly(&[(-19.0, 11.0), (7.0, 9.0), (5.0, 17.0), (-20.0, 18.0)]);
                poly(&[(8.0, -22.0), (23.0, -24.0), (22.0, -19.0), (7.0, -17.0)]);
                poly(&[(16.0, -21.0), (23.0, -22.0), (14.0, -9.0), (7.0, -8.0)]);
                poly(&[(8.0, -11.0), (23.0, -13.0), (22.0, -8.0), (7.0, -6.0)]);
            }
        }
    }
    let label = choice.label();
    let upper = label.to_uppercase();
    // A long word is set smaller before it would be cut.
    let size = [15.0, 14.0, 13.0, 12.0, 11.0]
        .into_iter()
        .find(|&size| phantom_assets::measure_display_text(&upper, size) <= 78)
        .unwrap_or(11.0);
    let text = phantom_assets::fit_display(&upper, size, 78.0);
    let tw = phantom_assets::measure_display_text(&text, size);
    let at = ((x + 41.0) as i32 - tw / 2, y as i32 + 64);
    if phantom_assets::draw_outlined_text(canvas, (w, h), at, &text, size, fg, 1, INK) == 0 {
        let tw = crate::luna_dialog_text_width(style, label);
        let tx = (x as u32 + 41).saturating_sub(tw / 2);
        crate::draw_rice_text(canvas, w, h, tx, at.1 as u32 + 3, label, fg, style);
    }
}

/// Ink sheet with white and crimson edge and the slanted crimson title strip.
fn paint_dialog_frame(canvas: &mut [u8], w: u32, h: u32) {
    // Outer obsidian body with crisp white border and inner crimson accent frame.
    fill_rect(canvas, w, h, 0, 0, w, h, WHITE);
    fill_rect(canvas, w, h, 2, 2, w - 4, h - 4, INK);
    fill_rect(canvas, w, h, 3, 3, w - 6, h - 6, CRIMSON);
    fill_rect(canvas, w, h, 4, 4, w - 8, h - 8, 0xff10_1014);

    // Crimson slanted header strip.
    fill_rect(canvas, w, h, 4, 4, w - 8, 36, CRIMSON);
    fill_poly(
        canvas,
        w,
        h,
        &[
            ((w - 64) as f32, 4.0),
            ((w - 4) as f32, 4.0),
            ((w - 4) as f32, 40.0),
            ((w - 86) as f32, 40.0),
        ],
        INK,
    );
    fill_rect(canvas, w, h, 4, 40, w - 8, 2, WHITE);
}

/// Frame and title of a network or device card, `card_h` tall in its surface.
pub fn paint_flyout_frame(canvas: &mut [u8], (w, h): (i32, i32), card_h: i32, title: &str) {
    let (w, h, card_h) = (w as u32, h as u32, card_h as u32);
    fill_rect(canvas, w, h, 0, 0, w, card_h, INK);
    fill_rect(canvas, w, h, 1, 1, w - 2, card_h - 2, WHITE);
    fill_rect(canvas, w, h, 3, 3, w - 6, card_h - 6, 0xff10_1014);
    fill_rect(canvas, w, h, 3, 3, w - 6, 30, CRIMSON);
    let right = w as f32 - 3.0;
    let corner = [
        (right - 62.0, 3.0),
        (right, 3.0),
        (right, 33.0),
        (right - 74.0, 33.0),
    ];
    fill_poly(canvas, w, h, &corner, INK);
    fill_rect(canvas, w, h, 3, 33, w - 6, 2, WHITE);
    let title = phantom_assets::fit_display(&title.to_uppercase(), 18.0, 170.0);
    phantom_assets::draw_outlined_text(canvas, (w, h), (14, 5), &title, 18.0, WHITE, 2, INK);
}

/// Slanted on/off switch (40x18) with a star for a knob.
pub fn paint_flyout_switch(
    canvas: &mut [u8],
    (w, h): (i32, i32),
    (x, y): (i32, i32),
    on: bool,
    enabled: bool,
) {
    let (w, h, x, y) = (w as u32, h as u32, x as f32, y as f32);
    let (edge, back) = match (enabled, on) {
        (false, _) => (0xff6c_6c76, 0xff22_2228),
        (true, true) => (WHITE, CRIMSON),
        (true, false) => (WHITE, 0xff32_3238),
    };
    fill_slant_rect(canvas, w, h, (x, y, 40.0, 18.0), 5.0, edge);
    let inner = (x + 2.0, y + 2.0, 36.0, 14.0);
    fill_slant_rect(canvas, w, h, inner, 5.0, back);
    let at = (if on { x + 30.0 } else { x + 13.0 }, y + 9.0);
    draw_star(canvas, w, h, at, (8.0, 3.4), -18.0, edge);
}

/// The month view below the clock, on the shared calendar grid.
pub fn paint_calendar(
    canvas: &mut [u8],
    style: &PanelStyle,
    state: &crate::calendar::CalendarState,
) {
    use crate::calendar::{CELL_HEIGHT, CELL_WIDTH, GRID_X, GRID_Y, HEIGHT as H, WIDTH as W};
    use chrono::Datelike;
    canvas.fill(0);
    paint_dialog_frame(canvas, W, H);
    let language = crate::ui_language::session();
    let month = language.month_year(state.month, true).to_uppercase();
    let month = phantom_assets::fit_display(&month, 19.0, 220.0);
    phantom_assets::draw_outlined_text(canvas, (W, H), (16, 9), &month, 19.0, WHITE, 2, INK);
    // Arrow heads inside the shared hit areas (244..286 and 288..330).
    for (tip, back) in [(258.0, 270.0), (314.0, 302.0)] {
        let arrow = [(tip, 23.0), (back, 14.0), (back, 32.0)];
        fill_poly(canvas, W, H, &arrow, WHITE);
    }
    let cell_x = |column: usize| GRID_X + column as u32 * CELL_WIDTH;
    for (column, name) in language.weekday_heads().iter().enumerate() {
        let left = cell_x(column) + (CELL_WIDTH - crate::rice_text_width(name, style)) / 2;
        let ink = if column > 4 { CRIMSON_HI } else { 0xffb8_b8c0 };
        crate::draw_rice_text(canvas, W, H, left, 76, name, ink, style);
    }
    for (index, (day, in_month)) in state.cells().into_iter().enumerate() {
        let (x, y) = (cell_x(index % 7), GRID_Y + (index / 7) as u32 * CELL_HEIGHT);
        let tile = (x as f32 + 3.0, y as f32 + 3.0, 34.0, 28.0);
        let inner = (tile.0 + 2.0, tile.1 + 2.0, tile.2 - 4.0, tile.3 - 4.0);
        if day == state.selected {
            fill_slant_rect(canvas, W, H, tile, 5.0, WHITE);
            fill_slant_rect(canvas, W, H, inner, 5.0, INK);
        }
        if day == state.today {
            fill_slant_rect(canvas, W, H, inner, 5.0, CRIMSON);
        }
        let label = day.day().to_string();
        let left = x + (CELL_WIDTH - crate::rice_text_width(&label, style)) / 2;
        let ink = if in_month { WHITE } else { 0xff6c_6c76 };
        crate::draw_rice_text(canvas, W, H, left, y + 10, &label, ink, style);
    }
    fill_slant_rect(canvas, W, H, (12.0, 322.0, 86.0, 24.0), 6.0, CRIMSON);
    let label = crate::ui_language::t("Today");
    let left = 58 - crate::rice_text_width(label, style).min(80) / 2;
    crate::draw_rice_text(canvas, W, H, left, 327, label, WHITE, style);
}

/// "Get Info" sheet of the desktop: the dialog frame around the shared rows.
pub fn paint_info_sheet(
    canvas: &mut [u8],
    state: &crate::meridian_desktop::InfoSheetState,
    style: &PanelStyle,
) {
    use crate::meridian_desktop::{InfoSheetState, INFO_HEIGHT as H, INFO_WIDTH as W};
    canvas.fill(0);
    paint_dialog_frame(canvas, W, H);
    let title = phantom_assets::fit_display(&state.title.to_uppercase(), 17.0, W as f32 - 112.0);
    phantom_assets::draw_outlined_text(canvas, (W, H), (16, 10), &title, 17.0, WHITE, 1, INK);
    for (i, (key, value)) in state.rows.iter().take(4).enumerate() {
        let y = 56 + i as u32 * 26;
        let key = crate::ui_language::t(key);
        crate::draw_rice_text(canvas, W, H, 18, y, key, 0xffb8_b8c0, style);
        let value = crate::fit_rice_text(value, W - 118, style);
        crate::draw_rice_text(canvas, W, H, 104, y, &value, WHITE, style);
    }
    let (x, y, bw, bh) = InfoSheetState::close_rect();
    let rect = (x as f32, y as f32, bw as f32, bh as f32);
    let fill = if state.close_hovered {
        CRIMSON_HI
    } else {
        CRIMSON
    };
    fill_slant_rect(canvas, W, H, rect, 5.0, WHITE);
    let inner = (rect.0 + 2.0, rect.1 + 2.0, rect.2 - 4.0, rect.3 - 4.0);
    fill_slant_rect(canvas, W, H, inner, 5.0, fill);
    let label = crate::ui_language::t("Close");
    let left = x + bw.saturating_sub(crate::rice_text_width(label, style)) / 2;
    crate::draw_rice_text(canvas, W, H, left, y + 8, label, WHITE, style);
}

pub fn paint_dialog(canvas: &mut [u8], style: &PanelStyle, state: &crate::luna_dialog::State) {
    use crate::luna_dialog::{self, Hit, Kind};
    let (w, h) = (luna_dialog::WIDTH, luna_dialog::HEIGHT);
    canvas.fill(0);

    paint_dialog_frame(canvas, w, h);

    let title = match state.kind {
        Kind::Run => crate::ui_language::t("Run"),
        Kind::Help => crate::ui_language::t("Help and Support"),
        Kind::FileRename => crate::ui_language::t("Rename File"),
        Kind::FileTrash => crate::ui_language::t("Move to Recycle Bin"),
        Kind::EmptyBin => crate::ui_language::t("Empty Recycle Bin"),
        Kind::TurnOff => crate::ui_language::t("Turn Off Computer"),
        Kind::LogOff => crate::ui_language::t("Log Off"),
        Kind::CloseApps => crate::ui_language::t("Waiting for programs"),
    };
    let title_upper = title.to_uppercase();
    if phantom_assets::draw_outlined_text(
        canvas,
        (w, h),
        (16, 10),
        &title_upper,
        17.0,
        WHITE,
        1,
        INK,
    ) == 0
    {
        crate::draw_rice_text(canvas, w, h, 16, 15, title, WHITE, style);
    }

    // Close button (exact Hit::Close rect: 414..438, 9..32).
    let close_bg = if state.hover == Some(Hit::Close) {
        CRIMSON_HI
    } else {
        CARD
    };
    fill_rect(canvas, w, h, 414, 9, 24, 23, WHITE);
    fill_rect(canvas, w, h, 416, 11, 20, 19, close_bg);
    crate::draw_rice_text(canvas, w, h, 422, 13, "x", WHITE, style);

    let paint_btn = |canvas: &mut [u8],
                     x: u32,
                     bw: u32,
                     label: &str,
                     hit: Hit,
                     primary: bool,
                     enabled: bool| {
        let hovered = state.hover == Some(hit) && enabled;
        let bg = if !enabled {
            0xff22_2228
        } else if primary {
            if hovered {
                CRIMSON_HI
            } else {
                CRIMSON
            }
        } else if hovered {
            0xff2a_2a34
        } else {
            CARD
        };
        let border = if !enabled { MUTED } else { WHITE };
        let fg = if !enabled { MUTED } else { WHITE };
        fill_rect(canvas, w, h, x + 2, 190, bw, 30, INK);
        fill_rect(canvas, w, h, x, 188, bw, 30, border);
        fill_rect(canvas, w, h, x + 2, 190, bw - 4, 26, bg);
        let tw = crate::luna_dialog_text_width(style, label);
        let tx = x + bw.saturating_sub(tw) / 2;
        crate::draw_rice_text(canvas, w, h, tx, 196, label, fg, style);
    };

    if state.is_session() {
        let choices = state.choices();
        let non_cancel = choices.len().saturating_sub(1);
        for (index, &choice) in choices.iter().take(non_cancel).enumerate() {
            let center = luna_dialog::choice_center(state.kind, index);
            let x = center.saturating_sub(44);
            let hovered = state.hover == Some(Hit::Choice(index as u8)) || state.focus == index;
            let usable = state.availability(choice).usable();
            let bg = if !usable {
                0xff1e_1e24
            } else if hovered {
                CRIMSON
            } else {
                CARD
            };
            paint_power_card(
                canvas,
                (w, h),
                style,
                (x as f32, 60.0),
                choice,
                bg,
                usable,
                hovered,
            );
        }
        let status = state.session_status();
        crate::draw_rice_text(canvas, w, h, 24, 160, status, MUTED, style);
        if state.kind == Kind::CloseApps {
            paint_btn(
                canvas,
                luna_dialog::END_NOW_X as u32,
                82,
                choices[0].label(),
                Hit::Choice(0),
                true,
                state.availability(choices[0]).usable(),
            );
        }
        paint_btn(
            canvas,
            346,
            78,
            crate::ui_language::t("Cancel"),
            Hit::Cancel,
            false,
            true,
        );
        return;
    }

    match state.kind {
        Kind::FileTrash | Kind::EmptyBin => {
            crate::draw_rice_text(
                canvas,
                w,
                h,
                24,
                60,
                crate::ui_language::t("Move this item to the Recycle Bin?"),
                WHITE,
                style,
            );
            // Dark card with crimson left stripe for the target item name.
            fill_rect(canvas, w, h, 26, 94, w - 48, 34, INK);
            fill_rect(canvas, w, h, 24, 92, w - 48, 34, WHITE);
            fill_rect(canvas, w, h, 26, 94, w - 52, 30, CARD);
            fill_rect(canvas, w, h, 26, 94, 4, 30, CRIMSON);
            let label: String = state.input.chars().take(48).collect();
            crate::draw_rice_text(canvas, w, h, 38, 102, &label, WHITE, style);
            crate::draw_rice_text(
                canvas,
                w,
                h,
                24,
                142,
                crate::ui_language::t(
                    state
                        .notice
                        .unwrap_or("Gio manages Trash. Cancel leaves the item intact."),
                ),
                if state.notice.is_some() {
                    CRIMSON_HI
                } else {
                    MUTED
                },
                style,
            );
        }
        Kind::Run | Kind::FileRename => {
            if state.kind == Kind::Run {
                phantom_assets::blit_icon(canvas, (w, h), (28, 68), 64, "app_terminal.png");
            } else {
                phantom_assets::blit_icon(canvas, (w, h), (28, 68), 64, "file_txt.png");
            }
            crate::draw_rice_text(
                canvas,
                w,
                h,
                118,
                62,
                if state.kind == Kind::Run {
                    crate::ui_language::t("Type a program name, or a folder or document path,")
                } else {
                    crate::ui_language::t("Edit the file name below.")
                },
                WHITE,
                style,
            );
            crate::draw_rice_text(
                canvas,
                w,
                h,
                118,
                79,
                if state.kind == Kind::Run {
                    crate::ui_language::t("and RiceBowl will open it for you.")
                } else {
                    crate::ui_language::t("Existing files are protected.")
                },
                MUTED,
                style,
            );
            crate::draw_rice_text(
                canvas,
                w,
                h,
                118,
                96,
                if state.kind == Kind::Run {
                    crate::ui_language::t("Open:")
                } else {
                    crate::ui_language::t("Name:")
                },
                WHITE,
                style,
            );
            fill_rect(canvas, w, h, 118, 111, 306, 32, WHITE);
            fill_rect(canvas, w, h, 120, 113, 302, 28, CARD);
            let view = state.view(
                282,
                |value| crate::luna_dialog_text_width(style, value),
                |text, base| crate::luna_dialog_layout(style, text, base),
            );
            for (left, right) in state.selection_pixels(
                282,
                |value| crate::luna_dialog_text_width(style, value),
                |text, base| crate::luna_dialog_layout(style, text, base),
            ) {
                if right > left {
                    fill_rect(canvas, w, h, 128 + left, 118, right - left, 20, CRIMSON);
                }
            }
            crate::text_render::draw_rice_text_dir(
                canvas,
                w,
                h,
                128 + view.text_x,
                122,
                &view.text,
                view.base,
                WHITE,
                style,
            );
            for &(a, b) in &view.underline {
                fill_rect(canvas, w, h, 128 + a, 138, (b - a).max(1), 1, CRIMSON_HI);
            }
            fill_rect(canvas, w, h, 128 + view.caret_x, 120, 2, 16, WHITE);
            let browse_reason = (state.hover == Some(Hit::Browse))
                .then(|| state.browse_reason())
                .flatten();
            let notice = crate::ui_language::t(state.notice.or(browse_reason).unwrap_or(
                if state.kind == Kind::Run {
                    crate::ui_language::t("Up/Down recalls earlier entries; no shell is used.")
                } else {
                    crate::ui_language::t("Rename stays within the Desktop; no overwrite.")
                },
            ));
            crate::draw_rice_text(
                canvas,
                w,
                h,
                22,
                163,
                &crate::fit_rice_text(notice, w - 44, style),
                if state.notice.is_some() || browse_reason.is_some() {
                    CRIMSON_HI
                } else {
                    MUTED
                },
                style,
            );
        }
        Kind::Help => {
            for (line, text) in [
                crate::ui_language::t("Start menu: All Programs lists installed apps."),
                crate::ui_language::t("Find searches real desktop entries and actions."),
                crate::ui_language::t("F2 pins an action; F3 opens Saved."),
                crate::ui_language::t("Double-click a shortcut to open it."),
                crate::ui_language::t("Right-click a shortcut for display options."),
                crate::ui_language::t("Run starts typed commands without a shell."),
            ]
            .iter()
            .enumerate()
            {
                crate::draw_rice_text(canvas, w, h, 23, 54 + line as u32 * 22, text, WHITE, style);
            }
        }
        Kind::TurnOff | Kind::LogOff | Kind::CloseApps => {}
    }

    if state.kind == Kind::Run {
        paint_btn(
            canvas,
            luna_dialog::BROWSE_X as u32,
            78,
            crate::ui_language::t("Browse..."),
            Hit::Browse,
            false,
            state.browse_reason().is_none(),
        );
    }
    let primary = crate::luna_dialog_primary_label(state.kind);
    paint_btn(canvas, 260, 78, primary, Hit::Accept, true, true);
    if state.kind != Kind::Help {
        paint_btn(
            canvas,
            346,
            78,
            crate::ui_language::t("Cancel"),
            Hit::Cancel,
            false,
            true,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::meridian_dock::{DockApp, PlacedEntry, Rect, WindowRef};

    #[test]
    fn paints_phantom_topbar_with_crimson_slash() {
        let (w, h) = (640u32, 54u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_topbar_bg(&mut buf, w, h);
        let has_crimson = buf
            .chunks_exact(4)
            .any(|px| px[2] > 180 && px[1] < 60 && px[0] < 60 && px[3] == 0xff);
        assert!(
            has_crimson,
            "phantom topbar should draw crimson slash accent"
        );
        // Diagonal strip covers the upper portion of the bar (leaving lower overhang click-through).
        let mid_r = &buf[(24 * w * 4 + (w - 1) * 4) as usize..(24 * w * 4 + w * 4) as usize];
        assert_eq!(mid_r[3], 0xff, "diagonal topbar right strip must be opaque");
    }

    #[test]
    fn paints_phantom_dock_with_hover_flash() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let (w, h) = (400u32, 80u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        let layout = DockLayout {
            position: DockPosition::Bottom,
            pill: Rect {
                x: 80,
                y: 12,
                w: 240,
                h: 56,
            },
            items: vec![PlacedEntry {
                entry_index: 0,
                rect: Rect {
                    x: 100,
                    y: 18,
                    w: 40,
                    h: 40,
                },
                dot: None,
                scale: 1.0,
            }],
            hovered_entry: Some(0),
        };
        let entries = vec![DockEntry::App(DockApp {
            key: "app:foot".into(),
            action: None,
            desktop_path: None,
            app_id: "foot".into(),
            label: "Terminal".into(),
            pinned: true,
            pin_index: Some(0),
            windows: vec![WindowRef {
                index: 0,
                app_id: "foot".into(),
                title: "foot".into(),
                active: true,
                minimized: false,
            }],
            active: true,
            launching: false,
        })];
        paint_dock(
            &mut buf,
            w,
            h,
            &style,
            &layout,
            &entries,
            Some(0),
            None,
            0.0,
        );
        let has_crimson = buf
            .chunks_exact(4)
            .any(|px| px[2] > 200 && px[1] < 60 && px[0] < 60 && px[3] == 0xff);
        assert!(
            has_crimson,
            "hovered phantom dock tile should flash crimson"
        );
    }

    #[test]
    fn menu_reveal_clamps_and_respects_reduce_motion() {
        let now = Instant::now();
        assert_eq!(menu_reveal_progress(Some(now), now, true), 1.0);
        assert_eq!(menu_reveal_progress(None, now, false), 1.0);
        assert!(menu_reveal_progress(Some(now), now, false) < 0.01);
        assert_eq!(
            menu_reveal_progress(Some(now), now + Duration::from_secs(1), false),
            1.0
        );
    }

    #[test]
    fn taskbar_paints_and_hits_start_windows_and_tray() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let (w, h) = (1280u32, 54u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        let wins = [
            TaskbarWindow {
                count: 1,
                title: "RiceField",
                app_id: "ricefield",
                active: true,
                minimized: false,
            },
            TaskbarWindow {
                count: 1,
                title: "Taskotto",
                app_id: "taskotto",
                active: false,
                minimized: false,
            },
        ];
        paint_taskbar(
            &mut buf,
            (w, h),
            &style,
            &wins,
            &crate::system_status::SystemStatus::default(),
            &crate::power::PowerStatus::Battery {
                percent: 84,
                charging: true,
            },
            Some(TaskbarHit::StartMenu),
            false,
            false,
        );
        assert_eq!(
            hit_taskbar((w, h), wins.len(), (40.0, 26.0)),
            Some(TaskbarHit::StartMenu)
        );
        let (w0x, _, w0w, _) = taskbar_window_rect(0, wins.len(), (w, h));
        let (w1x, _, w1w, _) = taskbar_window_rect(1, wins.len(), (w, h));
        assert_eq!(
            hit_taskbar((w, h), wins.len(), ((w0x + w0w * 0.5) as f64, 26.0)),
            Some(TaskbarHit::Window(0))
        );
        assert_eq!(
            hit_taskbar((w, h), wins.len(), ((w1x + w1w * 0.5) as f64, 26.0)),
            Some(TaskbarHit::Window(1))
        );
        assert_eq!(
            hit_taskbar((w, h), wins.len(), (w as f64 - 80.0, 26.0)),
            Some(TaskbarHit::ControlCenter)
        );
    }

    #[test]
    fn topbar_hud_paints_and_hits_all_five_tabs() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let (w, h) = (1280u32, 68u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_topbar_hud(
            &mut buf,
            (w, h),
            &style,
            "12/20 [SUN]",
            "17:30",
            Some(TopbarTab::Files),
        );
        for (i, (tab, _)) in TOPBAR_TABS.iter().enumerate() {
            let (tx, _ty, tw, _th) = topbar_tab_rect(i, (w, h));
            assert_eq!(
                hit_topbar_tab((w, h), ((tx + tw * 0.5) as f64, 24.0)),
                Some(*tab)
            );
        }
        let (rx, _, rw, _) = topbar_cc_rect((w, h));
        assert_eq!(
            hit_topbar_tab((w, h), ((rx + rw * 0.5) as f64, 20.0)),
            Some(TopbarTab::ControlCenter)
        );
    }

    #[test]
    fn start_menu_paints_and_hits_categories_apps_and_power() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let mut buf = vec![0u8; (START_W * START_H * 4) as usize];
        let apps = [("RiceField", "desktop:ricefield.desktop", "Accessories")];
        paint_start_menu(
            &mut buf,
            (START_W, START_H),
            &style,
            "simon",
            StartCategory::Favorites,
            "",
            &apps,
            Some(StartHit::App(0)),
            Some(0),
            (0, apps.len()),
        );
        let (cx, cy, cw, ch) = start_cat_rect(0);
        assert_eq!(
            hit_start_menu(
                (START_W, START_H),
                apps.len(),
                ((cx + cw * 0.5) as f64, (cy + ch * 0.5) as f64)
            ),
            Some(StartHit::Category(StartCategory::Favorites))
        );
        let (sx, sy, sw, sh) = start_search_rect();
        assert_eq!(
            hit_start_menu(
                (START_W, START_H),
                apps.len(),
                ((sx + sw * 0.5) as f64, (sy + sh * 0.5) as f64)
            ),
            Some(StartHit::SearchBox)
        );
        let (ax, ay, aw, ah) = start_app_rect(0);
        assert_eq!(
            hit_start_menu(
                (START_W, START_H),
                apps.len(),
                ((ax + aw * 0.5) as f64, (ay + ah * 0.5) as f64)
            ),
            Some(StartHit::App(0))
        );
        let (px, py, pw, ph) = start_power_rect(1);
        assert_eq!(
            hit_start_menu(
                (START_W, START_H),
                apps.len(),
                ((px + pw * 0.5) as f64, (py + ph * 0.5) as f64)
            ),
            Some(StartHit::PowerLogout)
        );
        let (px, py, pw, ph) = start_power_rect(2);
        assert_eq!(
            hit_start_menu(
                (START_W, START_H),
                apps.len(),
                ((px + pw * 0.5) as f64, (py + ph * 0.5) as f64)
            ),
            Some(StartHit::PowerReboot)
        );
        let (px, py, pw, ph) = start_power_rect(3);
        assert_eq!(
            hit_start_menu(
                (START_W, START_H),
                apps.len(),
                ((px + pw * 0.5) as f64, (py + ph * 0.5) as f64)
            ),
            Some(StartHit::PowerShutdown)
        );
    }

    #[test]
    fn control_center_paints_and_hits_tiles_and_sliders() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let mut buf = vec![0u8; (CC_W * CC_H * 4) as usize];
        let cc = crate::meridian_control_center::ControlCenterState::new(Some(75), None);
        paint_control_center(
            &mut buf,
            (CC_W, CC_H),
            &style,
            &cc,
            &crate::system_status::SystemStatus::default(),
            &crate::power::PowerStatus::Battery {
                percent: 60,
                charging: false,
            },
            Some(CcHit::Tile(CcTile::Wifi)),
        );
        let (tx, ty, tw, th) = cc_tile_rect(0);
        assert_eq!(
            hit_control_center(
                (CC_W, CC_H),
                true,
                ((tx + tw * 0.5) as f64, (ty + th * 0.5) as f64)
            ),
            Some(CcHit::Tile(CcTile::Wifi))
        );
        let vr = cc_slider_rect(0);
        assert!(matches!(
            hit_control_center(
                (CC_W, CC_H),
                true,
                ((vr.0 + vr.2 * 0.5) as f64, (vr.1 + 8.0) as f64)
            ),
            Some(CcHit::VolumeSlider(49..=51))
        ));
        let br = cc_slider_rect(1);
        assert_eq!(
            hit_control_center(
                (CC_W, CC_H),
                false,
                ((br.0 + br.2 * 0.5) as f64, (br.1 + 8.0) as f64)
            ),
            None
        );
    }

    #[test]
    fn control_center_music_tile_has_its_own_next_part() {
        let at = |x: f32, y: f32| hit_control_center((CC_W, CC_H), true, (x.into(), y.into()));
        let index = |wanted| {
            CC_TILES
                .iter()
                .position(|(tile, _)| *tile == wanted)
                .unwrap()
        };
        let (x, y, w, h) = cc_tile_rect(index(CcTile::Music));
        assert_eq!(at(x + 20.0, y + h / 2.0), Some(CcHit::Tile(CcTile::Music)));
        assert_eq!(
            at(x + w - 8.0, y + h / 2.0),
            Some(CcHit::List(CcTile::Music))
        );
        let (x, y, w, h) = cc_tile_rect(index(CcTile::PowerMode));
        assert_eq!(
            at(x + w - 8.0, y + h / 2.0),
            Some(CcHit::Tile(CcTile::PowerMode))
        );
        // The last row stays clear of the volume slider and its caption.
        let (_, y, _, h) = cc_tile_rect(CC_TILES.len() - 1);
        assert!(y + h < cc_slider_rect(0).1 - 17.0);
    }

    #[test]
    fn task_menu_paints_phantom_noir_comic_style() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let rows = crate::task_menu::task_rows(
            crate::task_menu::WindowState {
                minimized: false,
                maximized: false,
            },
            Some(false),
        );
        let metrics = crate::task_menu::metrics(&style);
        let (w, h) = (metrics.width(), metrics.height(&rows));
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_task_menu(&mut buf, &style, &rows, 0, Some(0));
        // Must contain obsidian body, white border, and bright crimson hover.
        assert!(buf.chunks_exact(4).any(|p| p == [0x0c, 0x0a, 0x0a, 0xff]));
        assert!(buf.chunks_exact(4).any(|p| p == [0xff, 0xff, 0xff, 0xff]));
        assert!(buf.chunks_exact(4).any(|p| p == CRIMSON_HI.to_le_bytes()));
    }

    #[test]
    fn desktop_context_menu_paints_with_white_frame_and_crimson_hover() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let mut state = crate::meridian_desktop::MeridianDesktopMenuState::new(
            crate::meridian_desktop::MenuTarget::EmptyDesktop,
            true,
        );
        state.hovered = Some(0);
        let w = crate::meridian_desktop::MENU_WIDTH;
        let h = state.height();
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_desktop_menu(&mut buf, &state, &style);
        let has_crimson = buf
            .chunks_exact(4)
            .any(|px| px[2] > 200 && px[1] < 40 && px[0] < 40 && px[3] == 0xff);
        assert!(
            has_crimson,
            "phantom desktop menu should draw crimson accents"
        );
    }

    #[test]
    fn dump_phantom_qa_pngs() {
        if std::env::var("RICEPLATE_DUMP_PHANTOM_QA").as_deref() != Ok("1") {
            return;
        }
        let dir = std::path::Path::new("/tmp/phantom-qa");
        std::fs::create_dir_all(dir).expect("create /tmp/phantom-qa");
        let save = |name: &str, w: u32, h: u32, bgra: &[u8]| {
            let mut rgba = vec![0u8; (w * h * 4) as usize];
            for (src, dst) in bgra.chunks_exact(4).zip(rgba.chunks_exact_mut(4)) {
                dst[0] = src[2];
                dst[1] = src[1];
                dst[2] = src[0];
                dst[3] = src[3];
            }
            let file = std::fs::File::create(dir.join(name)).expect("create png");
            let mut enc = png::Encoder::new(std::io::BufWriter::new(file), w, h);
            enc.set_color(png::ColorType::Rgba);
            enc.set_depth(png::BitDepth::Eight);
            enc.write_header()
                .expect("header")
                .write_image_data(&rgba)
                .expect("write");
        };
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        // 1. Topbar (1280x112)
        let mut top = vec![0u8; (1280 * 112 * 4) as usize];
        paint_topbar_bg(&mut top, 1280, 112);
        paint_topbar_hud(
            &mut top,
            (1280, 112),
            &style,
            "12/21 [MON]",
            "09:05",
            Some(TopbarTab::Files),
        );
        save("topbar.png", 1280, 112, &top);
        // 2. Taskbar (1280x74)
        let mut tb = vec![0u8; (1280 * 74 * 4) as usize];
        let wins = [
            TaskbarWindow {
                count: 1,
                title: "RiceField",
                app_id: "ricefield",
                active: true,
                minimized: false,
            },
            TaskbarWindow {
                count: 1,
                title: "Taskotto",
                app_id: "taskotto",
                active: false,
                minimized: false,
            },
            TaskbarWindow {
                count: 1,
                title: "Terminal",
                app_id: "foot",
                active: false,
                minimized: false,
            },
        ];
        paint_taskbar(
            &mut tb,
            (1280, 74),
            &style,
            &wins,
            &crate::system_status::SystemStatus {
                audio: crate::system_status::Audio::Volume(65),
                wifi: crate::system_status::WifiRadio::Enabled,
                ..Default::default()
            },
            &crate::power::PowerStatus::Battery {
                percent: 82,
                charging: false,
            },
            Some(TaskbarHit::Window(1)),
            false,
            false,
        );
        save("taskbar.png", 1280, 74, &tb);
        // 3. App Launcher (640x470)
        let mut st = vec![0u8; (START_W * START_H * 4) as usize];
        let apps = [
            ("RiceField", "desktop:ricefield.desktop", "Accessories"),
            ("Taskotto", "desktop:taskotto.desktop", "Accessories"),
            ("RiceSpice", "desktop:ricespice.desktop", "Accessories"),
            ("Terminal", "desktop:foot.desktop", "Accessories"),
            ("Firefox", "desktop:firefox.desktop", "Accessories"),
            ("RicePaper", "desktop:ricepaper.desktop", "Accessories"),
        ];
        paint_start_menu(
            &mut st,
            (START_W, START_H),
            &style,
            "SIMON",
            StartCategory::Favorites,
            "",
            &apps,
            Some(StartHit::App(0)),
            Some(0),
            (0, apps.len()),
        );
        save("launcher.png", START_W, START_H, &st);
        // 4. Control Center
        let mut cc_buf = vec![0u8; (CC_W * CC_H * 4) as usize];
        let mut cc = crate::meridian_control_center::ControlCenterState::new(Some(72), Some(80));
        cc.power_mode = crate::power_mode::tests::ALL;
        cc.now_playing = Some(crate::media_keys::NowPlaying {
            status: crate::media_keys::Playback::Playing,
            title: "Midnight Etude".into(),
            artist: "House Band".into(),
        });
        paint_control_center(
            &mut cc_buf,
            (CC_W, CC_H),
            &style,
            &cc,
            &crate::system_status::SystemStatus {
                audio: crate::system_status::Audio::Volume(72),
                wifi: crate::system_status::WifiRadio::Enabled,
                bluetooth: crate::system_status::BluetoothRadio::Enabled,
                ..Default::default()
            },
            &crate::power::PowerStatus::Battery {
                percent: 82,
                charging: false,
            },
            Some(CcHit::Tile(CcTile::Wifi)),
        );
        save("control_center.png", CC_W, CC_H, &cc_buf);
        // 5. Full-screen Alt-Tab (1280x720)
        let mut sw_buf = vec![0u8; (1280 * 720 * 4) as usize];
        let state = crate::meridian_windows::AppSwitcherState {
            apps: vec![
                crate::meridian_windows::SwitcherApp {
                    app_id: "firefox".into(),
                    display_name: "Firefox Browser".into(),
                    window_indices: vec![0],
                    active: false,
                },
                crate::meridian_windows::SwitcherApp {
                    app_id: "ricefield".into(),
                    display_name: "RiceField Files".into(),
                    window_indices: vec![1],
                    active: false,
                },
                crate::meridian_windows::SwitcherApp {
                    app_id: "foot".into(),
                    display_name: "Phantom Shell".into(),
                    window_indices: vec![2],
                    active: true,
                },
                crate::meridian_windows::SwitcherApp {
                    app_id: "ricespice".into(),
                    display_name: "RiceSpice".into(),
                    window_indices: vec![3],
                    active: false,
                },
                crate::meridian_windows::SwitcherApp {
                    app_id: "taskotto".into(),
                    display_name: "Taskotto".into(),
                    window_indices: vec![4],
                    active: false,
                },
            ],
            selected: 2,
            hovered: None,
            pictures: None,
            classic: None,
        };
        paint_app_switcher(&mut sw_buf, (1280, 720), &state, &style);
        save("alt_tab.png", 1280, 720, &sw_buf);
    }

    #[test]
    fn dialog_paints_phantom_noir_comic_style() {
        let style = crate::recipe::load("phantom").unwrap();
        let (w, h) = (crate::luna_dialog::WIDTH, crate::luna_dialog::HEIGHT);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        let mut state = crate::luna_dialog::State::new(crate::luna_dialog::Kind::FileTrash);
        state.input = "example.desktop".into();
        paint_dialog(&mut buf, &style, &state);
        let has_crimson = buf
            .chunks_exact(4)
            .any(|px| px[2] > 180 && px[1] < 40 && px[0] < 40 && px[3] == 0xff);
        let has_obsidian = buf
            .chunks_exact(4)
            .any(|px| px[0] < 32 && px[1] < 32 && px[2] < 32 && px[3] == 0xff);
        let has_luna_beige = buf
            .chunks_exact(4)
            .any(|px| px[0] == 0xe9 && px[1] == 0xf3 && px[2] == 0xf6 && px[3] == 0xff);
        let has_luna_blue = buf
            .chunks_exact(4)
            .any(|px| px[0] == 0xc3 && px[1] == 0x57 && px[2] == 0x1c && px[3] == 0xff);
        assert!(
            has_crimson,
            "Phantom trash dialog should include crimson accents"
        );
        assert!(
            has_obsidian,
            "Phantom trash dialog should include obsidian body"
        );
        assert!(
            !has_luna_beige,
            "Phantom trash dialog must not paint XP Luna beige"
        );
        assert!(
            !has_luna_blue,
            "Phantom trash dialog must not paint XP Luna blue"
        );
    }
}
