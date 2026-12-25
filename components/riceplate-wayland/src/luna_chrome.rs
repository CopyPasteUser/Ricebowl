//! Original anti-aliased XP Luna taskbar art (Lane V).
//!
//! Everything here is drawn from fixed geometry and colour constants: a green
//! Start capsule with a flat-left / round-right silhouette, the original
//! round RiceBowl bowl seal (P2-2), a bold-italic session-language label, XP-style raised and
//! pressed task buttons and the blue notification area. No bitmap, logo, icon
//! or font from any operating system is used or imitated pixel for pixel.
//! The shared hit rectangles are untouched: this module only paints.

use crate::{
    panel_chrome::ButtonVisual,
    raster::{paint_factor, paint_scale, scale_len},
    style_art::FontSprites,
};

/// Logical geometry of the Start capsule, exposed for tests and docs.
pub const START_LEFT_RADIUS: f32 = 0.0;
pub const START_RIGHT_RADIUS: f32 = 13.0;
pub const START_LABEL_PX: f32 = 15.0;
/// Luna taskbar body, used by tests and the Start menu footer match.
#[cfg(test)]
pub const TASKBAR_BODY: u32 = 0xff24_5edc;
pub const TRAY_TOP: u32 = 0xff1c_a2f0;
pub const TRAY_BODY: u32 = 0xff0f_8ce8;
pub const TRAY_BOTTOM: u32 = 0xff0a_6dd0;

#[derive(Clone, Copy)]
pub struct Corners {
    pub tl: f32,
    pub tr: f32,
    pub br: f32,
    pub bl: f32,
}

impl Corners {
    pub const fn uniform(r: f32) -> Self {
        Self {
            tl: r,
            tr: r,
            br: r,
            bl: r,
        }
    }
}

fn channels(color: u32) -> [f32; 3] {
    [
        ((color >> 16) & 0xff) as f32,
        ((color >> 8) & 0xff) as f32,
        (color & 0xff) as f32,
    ]
}

/// Piecewise-linear vertical gradient; `stops` are `(position, 0xAARRGGBB)`.
pub fn gradient(stops: &[(f32, u32)], t: f32) -> [f32; 3] {
    let t = t.clamp(0.0, 1.0);
    let mut previous = stops[0];
    for &stop in stops {
        if t <= stop.0 {
            let span = (stop.0 - previous.0).max(f32::EPSILON);
            let k = ((t - previous.0) / span).clamp(0.0, 1.0);
            let (a, b) = (channels(previous.1), channels(stop.1));
            return [
                a[0] + (b[0] - a[0]) * k,
                a[1] + (b[1] - a[1]) * k,
                a[2] + (b[2] - a[2]) * k,
            ];
        }
        previous = stop;
    }
    channels(previous.1)
}

/// Signed distance to a rounded rectangle with per-corner radii.
fn distance(px: f32, py: f32, x: f32, y: f32, w: f32, h: f32, c: Corners) -> f32 {
    let (cx, cy) = (x + w / 2.0, y + h / 2.0);
    let (dx, dy) = (px - cx, py - cy);
    let r = match (dx < 0.0, dy < 0.0) {
        (true, true) => c.tl,
        (false, true) => c.tr,
        (false, false) => c.br,
        (true, false) => c.bl,
    }
    .min(w / 2.0)
    .min(h / 2.0);
    let qx = dx.abs() - (w / 2.0 - r);
    let qy = dy.abs() - (h / 2.0 - r);
    let outside = (qx.max(0.0).powi(2) + qy.max(0.0).powi(2)).sqrt();
    outside + qx.max(qy).min(0.0) - r
}

fn blend(canvas: &mut [u8], width: u32, height: u32, x: u32, y: u32, rgb: [f32; 3], alpha: f32) {
    if x >= width || y >= height || alpha <= 0.0 {
        return;
    }
    let index = (y as usize * width as usize + x as usize) * 4;
    let Some(pixel) = canvas.get_mut(index..index + 4) else {
        return;
    };
    let alpha = alpha.min(1.0);
    // ARGB8888 little endian: B, G, R, A.
    for (slot, value) in [(2, rgb[0]), (1, rgb[1]), (0, rgb[2])] {
        let old = f32::from(pixel[slot]);
        pixel[slot] = (old + (value - old) * alpha).round().clamp(0.0, 255.0) as u8;
    }
    pixel[3] = 0xff;
}

/// Fill an anti-aliased rounded shape with a vertical gradient. The colour at
/// row `y` is looked up with `t = (y + 0.5 - top) / h`.
#[allow(clippy::too_many_arguments)]
pub fn shape(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (x, y, w, h): (f32, f32, f32, f32),
    corners: Corners,
    stops: &[(f32, u32)],
    opacity: f32,
) {
    if w <= 0.0 || h <= 0.0 {
        return;
    }
    // P0-1: logical geometry, rasterized at the surface's buffer scale.
    let f = paint_factor();
    let scale = paint_scale();
    let (width, height) = (scale_len(width, scale), scale_len(height, scale));
    let (x, y, w, h) = (x * f, y * f, w * f, h * f);
    let corners = Corners {
        tl: corners.tl * f,
        tr: corners.tr * f,
        br: corners.br * f,
        bl: corners.bl * f,
    };
    let x0 = x.floor().max(0.0) as u32;
    let y0 = y.floor().max(0.0) as u32;
    let x1 = ((x + w).ceil() as u32).min(width);
    let y1 = ((y + h).ceil() as u32).min(height);
    for py in y0..y1 {
        let t = (py as f32 + 0.5 - y) / h;
        let rgb = gradient(stops, t);
        for px in x0..x1 {
            let d = distance(px as f32 + 0.5, py as f32 + 0.5, x, y, w, h, corners);
            blend(
                canvas,
                width,
                height,
                px,
                py,
                rgb,
                (0.5 - d).clamp(0.0, 1.0) * opacity,
            );
        }
    }
}

fn flat(color: u32) -> [(f32, u32); 2] {
    [(0.0, color), (1.0, color)]
}

fn lighten(color: u32, weight: f32) -> u32 {
    let c = channels(color);
    let mix = |v: f32| (v + (255.0 - v) * weight).round() as u32;
    0xff00_0000 | (mix(c[0]) << 16) | (mix(c[1]) << 8) | mix(c[2])
}

/// Fill an anti-aliased signed-distance shape. `sdf` and `rgb` take LOGICAL
/// coordinates; coverage is computed per PHYSICAL pixel at the paint scale,
/// so the art stays sharp at 1x, 1.5x and 2x (P0-1).
#[allow(clippy::too_many_arguments)]
fn sdf_fill(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (lx0, ly0, lx1, ly1): (f32, f32, f32, f32),
    sdf: impl Fn(f32, f32) -> f32,
    rgb: impl Fn(f32, f32) -> [f32; 3],
    opacity: f32,
) {
    let f = paint_factor();
    let scale = paint_scale();
    let (width, height) = (scale_len(width, scale), scale_len(height, scale));
    let x0 = (lx0 * f).floor().max(0.0) as u32;
    let y0 = (ly0 * f).floor().max(0.0) as u32;
    let x1 = ((lx1 * f).ceil().max(0.0) as u32).min(width);
    let y1 = ((ly1 * f).ceil().max(0.0) as u32).min(height);
    for py in y0..y1 {
        for px in x0..x1 {
            let (x, y) = ((px as f32 + 0.5) / f, (py as f32 + 0.5) / f);
            let cover = (0.5 - sdf(x, y) * f).clamp(0.0, 1.0) * opacity;
            if cover > 0.0 {
                blend(canvas, width, height, px, py, rgb(x, y), cover);
            }
        }
    }
}

fn circle(x: f32, y: f32, (cx, cy): (f32, f32), r: f32) -> f32 {
    ((x - cx).powi(2) + (y - cy).powi(2)).sqrt() - r
}

/// Logical diameter of the Start seal badge (tests and docs).
pub const SEAL_DIAMETER: f32 = 17.0;

/// The original RiceBowl seal (P2-2, decision O-6): a round glossy badge
/// holding a blue bowl heaped with three golden rice mounds. It is drawn from
/// circles and half-planes only, has no quadrants, panes or wave, and does
/// not resemble any operating-system logo or flag. Provenance:
/// `docs/evidence/sg4/asset-inventory.json` (`luna-start-seal`).
fn seal(canvas: &mut [u8], width: u32, height: u32, centre: (f32, f32), pressed: bool) {
    let c = (centre.0, centre.1 + if pressed { 1.0 } else { 0.0 });
    let r = SEAL_DIAMETER / 2.0;
    let area = (c.0 - r - 2.0, c.1 - r - 2.0, c.0 + r + 3.0, c.1 + r + 3.0);
    let rgb = |color: u32| move |_: f32, _: f32| gradient(&flat(color), 0.0);
    let vertical = |stops: &'static [(f32, u32)], top: f32, span: f32| {
        move |_: f32, y: f32| gradient(stops, (y - top) / span)
    };
    // Soft drop shadow, dark rim, then the lit badge face.
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |x, y| circle(x, y, (c.0 + 0.7, c.1 + 0.9), r),
        rgb(0xff0c_3d12),
        0.45,
    );
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |x, y| circle(x, y, c, r),
        rgb(0xff17_5214),
        1.0,
    );
    const FACE: &[(f32, u32)] = &[(0.0, 0xffff_ffff), (0.5, 0xffee_f7e6), (1.0, 0xffbf_ddaa)];
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |x, y| circle(x, y, c, r - 0.9),
        vertical(FACE, c.1 - r, 2.0 * r),
        1.0,
    );
    // Rice: three heaped mounds with a darker golden edge.
    let mounds = [
        ((c.0 - 2.5, c.1 - 0.1), 2.0),
        ((c.0 + 2.5, c.1 - 0.1), 2.0),
        ((c.0, c.1 - 1.3), 2.5),
    ];
    let heap = move |x: f32, y: f32, grow: f32| {
        mounds
            .iter()
            .map(|&(m, mr)| circle(x, y, m, mr + grow))
            .fold(f32::MAX, f32::min)
    };
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |x, y| heap(x, y, 0.6),
        rgb(0xffb7_7c1c),
        1.0,
    );
    const RICE: &[(f32, u32)] = &[(0.0, 0xffff_f3c4), (1.0, 0xfff2_c14e)];
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |x, y| heap(x, y, 0.0),
        vertical(RICE, c.1 - 4.0, 5.0),
        1.0,
    );
    // Bowl: the lower half of a disc under a light rim band.
    let lip = c.1 + 0.9;
    let bowl = move |x: f32, y: f32| circle(x, y, (c.0, lip - 0.6), 5.9).max(lip - y);
    const BOWL: &[(f32, u32)] = &[(0.0, 0xff3d_8ef0), (1.0, 0xff14_3f9c)];
    sdf_fill(
        canvas,
        width,
        height,
        area,
        bowl,
        vertical(BOWL, lip, 5.5),
        1.0,
    );
    let rim = move |x: f32, y: f32| {
        let dx = (x - c.0).abs() - 5.9;
        let dy = (y - lip).abs() - 0.55;
        dx.max(dy)
    };
    sdf_fill(canvas, width, height, area, rim, rgb(0xff9f_d0ff), 1.0);
}

fn rounded(x: f32, y: f32, (rx, ry, rw, rh): (f32, f32, f32, f32), r: f32) -> f32 {
    distance(x, y, rx, ry, rw, rh, Corners::uniform(r))
}

fn segment(x: f32, y: f32, a: (f32, f32), b: (f32, f32), half: f32) -> f32 {
    let (vx, vy) = (b.0 - a.0, b.1 - a.1);
    let t = (((x - a.0) * vx + (y - a.1) * vy) / (vx * vx + vy * vy)).clamp(0.0, 1.0);
    ((x - a.0 - vx * t).powi(2) + (y - a.1 - vy * t).powi(2)).sqrt() - half
}

/// Logical size of a flat Quick Launch glyph (XP: 16 px small icons).
pub const QUICK_LAUNCH_ICON: f32 = 16.0;

/// One flat XP Quick Launch button (P2-2): no face at rest, a thin raised
/// bevel on hover and a sunken one when pressed, and an original 16 px glyph
/// centred in the unchanged hit slot. Unknown ids paint nothing.
pub fn quick_launch(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    span: u32,
    id: &str,
    visual: ButtonVisual,
) {
    if span < 18 || height < 20 {
        return;
    }
    let (fx, fh) = (x as f32, height as f32);
    let size = QUICK_LAUNCH_ICON + 6.0;
    let (bx, by) = (
        fx + ((span as f32 - size) / 2.0).floor(),
        ((fh - size) / 2.0).floor(),
    );
    if visual != ButtonVisual::Normal {
        let (top, bottom, fill) = match visual {
            ButtonVisual::Pressed => (0xff0a_2a6e, 0xff8c_c0ff, 0.22),
            _ => (0xffc8_e2ff, 0xff0b_2f78, 0.12),
        };
        shape(
            canvas,
            width,
            height,
            (bx, by, size, size),
            Corners::uniform(2.0),
            &flat(0xffff_ffff),
            fill,
        );
        shape(
            canvas,
            width,
            height,
            (bx, by, size, 1.0),
            Corners::uniform(0.0),
            &flat(top),
            0.9,
        );
        shape(
            canvas,
            width,
            height,
            (bx, by, 1.0, size),
            Corners::uniform(0.0),
            &flat(top),
            0.9,
        );
        shape(
            canvas,
            width,
            height,
            (bx, by + size - 1.0, size, 1.0),
            Corners::uniform(0.0),
            &flat(bottom),
            0.9,
        );
        shape(
            canvas,
            width,
            height,
            (bx + size - 1.0, by, 1.0, size),
            Corners::uniform(0.0),
            &flat(bottom),
            0.9,
        );
    }
    let shift = if visual == ButtonVisual::Pressed {
        1.0
    } else {
        0.0
    };
    let (ix, iy) = (bx + 3.0 + shift, by + 3.0 + shift);
    let area = (ix - 1.0, iy - 1.0, ix + 18.0, iy + 18.0);
    // P1-2: at a fractional buffer scale the glyph is authored on half-pixel
    // logical coordinates (0.5, 1.1, 1.6), which land on odd fractions of a
    // physical pixel (1.5x: 0.75, 1.65, 2.4) and blur every rectangle edge
    // over two pixels (measured 59-74% of the 1x edge metric). `grid` moves
    // each rectangle's edges onto the physical pixel grid; at 1x it is the
    // identity, so the original pixels are unchanged.
    let factor = paint_factor();
    let grid = move |(x, y, w, h): (f32, f32, f32, f32)| {
        if factor == 1.0 {
            return (x, y, w, h);
        }
        let snap = |v: f32| (v * factor).round() / factor;
        let (x0, y0) = (snap(x), snap(y));
        let (x1, y1) = (
            snap(x + w).max(x0 + 1.0 / factor),
            snap(y + h).max(y0 + 1.0 / factor),
        );
        (x0, y0, x1 - x0, y1 - y0)
    };
    // The same for stroke widths and outline thicknesses: a whole number of
    // physical pixels (at least one) at a fractional scale.
    let ring = move |w: f32| {
        if factor == 1.0 {
            w
        } else {
            (w * factor).round().max(1.0) / factor
        }
    };
    let solid = |color: u32| move |_: f32, _: f32| gradient(&flat(color), 0.0);
    let vertical = |stops: &'static [(f32, u32)], top: f32, span: f32| {
        move |_: f32, y: f32| gradient(stops, (y - top) / span)
    };
    match id {
        "applications" | "files" => {
            // Manila folder: tab, back, front flap.
            let tab = grid((ix + 1.0, iy + 2.0, 6.0, 4.0));
            let body = grid((ix + 0.5, iy + 4.0, 15.0, 10.5));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, tab, 1.2).min(rounded(x, y, body, 1.2)) - ring(0.7),
                solid(0xff9a_6b12),
                1.0,
            );
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, tab, 1.2),
                solid(0xffe3_b54a),
                1.0,
            );
            const BACK: &[(f32, u32)] = &[(0.0, 0xfff0_c860), (1.0, 0xffd9_a232)];
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, body, 1.2),
                vertical(BACK, iy + 4.0, 10.5),
                1.0,
            );
            const FRONT: &[(f32, u32)] = &[(0.0, 0xffff_eaa6), (1.0, 0xfff2_c556)];
            let flap = grid((ix + 0.5, iy + 6.5, 15.0, 8.0));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, flap, 1.0),
                vertical(FRONT, iy + 6.5, 8.0),
                1.0,
            );
        }
        "terminal" => {
            let frame = grid((ix + 0.5, iy + 1.5, 15.0, 13.0));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, frame, 1.5) - ring(0.6),
                solid(0xff23_3a5e),
                1.0,
            );
            const TITLE: &[(f32, u32)] = &[(0.0, 0xffb8_dcff), (1.0, 0xff4f_93e6)];
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, frame, 1.5),
                vertical(TITLE, iy + 1.5, 3.0),
                1.0,
            );
            let screen = grid((ix + 1.5, iy + 4.5, 13.0, 9.0));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, screen, 0.5),
                solid(0xff0d_1b30),
                1.0,
            );
            // The prompt: two chevron strokes of a whole number of physical
            // pixels, and an underline whose edges sit on the pixel grid.
            let stroke = ring(1.2) / 2.0;
            let underline = grid((ix + 6.95, iy + 10.95, 5.1, 1.1));
            let prompt =
                |x: f32, y: f32| {
                    let chevron =
                        segment(x, y, (ix + 3.5, iy + 6.5), (ix + 6.0, iy + 9.0), stroke).min(
                            segment(x, y, (ix + 6.0, iy + 9.0), (ix + 3.5, iy + 11.5), stroke),
                        );
                    if factor == 1.0 {
                        chevron.min(segment(
                            x,
                            y,
                            (ix + 7.5, iy + 11.5),
                            (ix + 11.5, iy + 11.5),
                            0.55,
                        ))
                    } else {
                        chevron.min(rounded(x, y, underline, 0.3))
                    }
                };
            sdf_fill(canvas, width, height, area, prompt, solid(0xffd8_f4ff), 1.0);
        }
        "show-desktop" => {
            // Monitor showing a small desktop with a task strip.
            let frame = grid((ix + 0.5, iy + 1.0, 15.0, 11.0));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, frame, 1.5) - ring(0.6),
                solid(0xff3a_4a66),
                1.0,
            );
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, frame, 1.5),
                solid(0xffe9_eff7),
                1.0,
            );
            const SKY: &[(f32, u32)] =
                &[(0.0, 0xff7c_c4ff), (0.7, 0xff3a_86dc), (1.0, 0xff3f_9a3a)];
            let screen = grid((ix + 2.0, iy + 2.5, 12.0, 8.0));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, screen, 0.4),
                vertical(SKY, iy + 2.5, 8.0),
                1.0,
            );
            let strip = grid((ix + 2.0, iy + 9.4, 12.0, 1.1));
            sdf_fill(
                canvas,
                width,
                height,
                area,
                |x, y| rounded(x, y, strip, 0.0),
                solid(0xff24_5edc),
                1.0,
            );
            let post = grid((ix + 6.5, iy + 12.0, 3.0, 2.0));
            let foot = grid((ix + 4.0, iy + 13.6, 8.0, 1.6));
            let stand = |x: f32, y: f32| rounded(x, y, post, 0.3).min(rounded(x, y, foot, 0.7));
            sdf_fill(canvas, width, height, area, stand, solid(0xff8e_9bb0), 1.0);
        }
        _ => {}
    }
}

/// XP toolbar grip: a column of light-over-dark dots at logical `x`, used
/// before the Quick Launch band and before the task band (P2-2).
pub fn toolbar_grip(canvas: &mut [u8], width: u32, height: u32, x: u32) {
    if height < 12 {
        return;
    }
    let fx = x as f32;
    let mut y = 5.0;
    while y + 2.0 <= height as f32 - 4.0 {
        shape(
            canvas,
            width,
            height,
            (fx + 1.0, y + 1.0, 1.0, 1.0),
            Corners::uniform(0.0),
            &flat(0xff9c_c6ff),
            0.85,
        );
        shape(
            canvas,
            width,
            height,
            (fx, y, 1.0, 1.0),
            Corners::uniform(0.0),
            &flat(0xff0d_2c6c),
            0.9,
        );
        y += 3.0;
    }
}

/// Paint `text` as bold italic white with a dark green drop shadow using the
/// rice's proportional face. Returns the painted width in pixels.
#[allow(clippy::too_many_arguments)]
fn italic_label(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: f32,
    baseline_top: u32,
    text: &str,
    font: &FontSprites,
    pressed: bool,
) -> u32 {
    // The returned width is logical; everything below is painted in
    // physical buffer pixels with a face rasterized at the buffer scale.
    let text_w = font.resized(START_LABEL_PX).measure_text(text) + 2;
    let f = paint_factor();
    let scale = paint_scale();
    let px = |v: f32| (v * f).round() as u32;
    let sized = font.resized(START_LABEL_PX * f);
    let (sw, sh) = (sized.measure_text(text) + 2 + px(8.0), px(22.0));
    let mut scratch = vec![0_u8; (sw * sh * 4) as usize];
    for pixel in scratch.chunks_exact_mut(4) {
        pixel.copy_from_slice(&0xff00_0000_u32.to_le_bytes());
    }
    crate::raster::with_paint_scale(crate::raster::UNIT_SCALE, || {
        sized.draw(
            &mut scratch,
            sw,
            sh,
            px(2.0),
            px(1.0),
            text,
            0xffff_ffff,
            true,
        );
        // Second pass thickens the synthetic bold so the label reads as heavy.
        sized.draw(
            &mut scratch,
            sw,
            sh,
            px(3.0),
            px(1.0),
            text,
            0xffff_ffff,
            true,
        );
    });
    let (width, height) = (scale_len(width, scale), scale_len(height, scale));
    let (x, baseline_top) = (x * f, px(baseline_top as f32));
    let coverage = |sx: f32, sy: u32| -> f32 {
        if sx < 0.0 || sy >= sh {
            return 0.0;
        }
        let i = sx.floor() as u32;
        if i + 1 >= sw {
            return 0.0;
        }
        let k = sx - i as f32;
        let at = |xx: u32| f32::from(scratch[((sy * sw + xx) * 4 + 2) as usize]) / 255.0;
        at(i) * (1.0 - k) + at(i + 1) * k
    };
    let shift = if pressed { px(1.0) } else { 0 };
    let one = px(1.0) as i32;
    for (dx, dy, rgb, strength) in [
        (one, one, [10.0_f32, 52.0, 14.0], 0.85_f32),
        (0, 0, [255.0, 255.0, 255.0], 1.0),
    ] {
        for row in 0..sh {
            // Shear of 0.22 px per row about the lower third of the line.
            let skew = (15.0 * f - row as f32) * 0.22;
            for col in 0..sw + px(4.0) {
                let c = coverage(col as f32 - skew, row);
                if c > 0.01 {
                    let px = x as i32 + col as i32 + dx + shift as i32;
                    let py = baseline_top as i32 + row as i32 + dy + shift as i32;
                    if px >= 0 && py >= 0 {
                        blend(
                            canvas,
                            width,
                            height,
                            px as u32,
                            py as u32,
                            rgb,
                            c * strength,
                        );
                    }
                }
            }
        }
    }
    text_w
}

/// The Start capsule. `span` is the unchanged native hit width.
pub fn start_button(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    span: u32,
    visual: ButtonVisual,
    label: &str,
    font: Option<&FontSprites>,
) {
    if span < 40 || height < 24 {
        return;
    }
    let pressed = visual == ButtonVisual::Pressed;
    let hovered = visual == ButtonVisual::Hovered;
    let (fx, fy, fw, fh) = (x as f32, 0.0_f32, span as f32, height as f32);
    let corners = Corners {
        tl: START_LEFT_RADIUS,
        bl: START_LEFT_RADIUS,
        tr: START_RIGHT_RADIUS.min(fh / 2.0),
        br: START_RIGHT_RADIUS.min(fh / 2.0),
    };
    // Outline, shaded body, upper gloss, bottom glow, right-hand shadow.
    shape(
        canvas,
        width,
        height,
        (fx, fy, fw, fh),
        corners,
        &flat(0xff1b_5e16),
        1.0,
    );
    let body: [(f32, u32); 6] = if pressed {
        [
            (0.0, 0xff2a_7a22),
            (0.15, 0xff2f_8527),
            (0.5, 0xff2c_8024),
            (0.8, 0xff3a_9930),
            (0.93, 0xff4c_b13f),
            (1.0, 0xff4c_b13f),
        ]
    } else {
        [
            (0.0, 0xff7d_d86c),
            (0.1, 0xff56_bd47),
            (0.5, 0xff3b_9e30),
            (0.55, 0xff37_9a2d),
            (0.86, 0xff2b_8322),
            (1.0, 0xff1f_6d1a),
        ]
    };
    shape(
        canvas,
        width,
        height,
        (fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0),
        Corners {
            tl: START_LEFT_RADIUS - 1.0,
            bl: START_LEFT_RADIUS - 1.0,
            tr: corners.tr - 1.0,
            br: corners.br - 1.0,
        },
        &body,
        1.0,
    );
    if !pressed {
        shape(
            canvas,
            width,
            height,
            (fx + 3.0, fy + 2.0, fw - 9.0, fh * 0.42),
            Corners {
                tl: 3.0,
                bl: 2.0,
                tr: 10.0,
                br: 3.0,
            },
            &[(0.0, 0xffff_ffff), (1.0, 0xff9a_ec86)],
            if hovered { 0.34 } else { 0.22 },
        );
        // Lower-right glow, as on a lit glass capsule.
        shape(
            canvas,
            width,
            height,
            (fx + 12.0, fy + fh - 7.0, fw - 24.0, 4.0),
            Corners::uniform(2.0),
            &flat(0xffa6_f08f),
            if hovered { 0.34 } else { 0.18 },
        );
    }
    if hovered {
        shape(
            canvas,
            width,
            height,
            (fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0),
            Corners {
                tl: 2.0,
                bl: 2.0,
                tr: corners.tr - 1.0,
                br: corners.br - 1.0,
            },
            &flat(0xffd8_ffc8),
            0.12,
        );
    }
    seal(canvas, width, height, (fx + 18.4, fh / 2.0 - 0.5), pressed);
    // The recipe's stock "start" is a catalog msgid: German shows "Start".
    let label = crate::ui_language::t(label);
    if let Some(font) = font {
        if span >= 70 {
            let text_w = font.resized(START_LABEL_PX).measure_text(label) + 2;
            let tx = fx + 32.0 + ((fw - 32.0 - 16.0 - text_w as f32) / 2.0).max(0.0);
            let top = height.saturating_sub(20) / 2;
            italic_label(canvas, width, height, tx, top, label, font, pressed);
        }
    }
}

/// XP task button: raised blue (inactive) or recessed deep blue (active).
pub fn task_button(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    span: u32,
    active: bool,
    visual: ButtonVisual,
) {
    if span < 8 || height < 12 {
        return;
    }
    let pressed = active || visual == ButtonVisual::Pressed;
    let hovered = visual == ButtonVisual::Hovered;
    let deep = visual == ButtonVisual::Pressed;
    let (fx, fy, fw, fh) = ((x + 1) as f32, 2.0, span as f32 - 3.0, height as f32 - 4.0);
    let edge = if pressed { 0xff0b_2e86 } else { 0xff1a_4cb4 };
    shape(
        canvas,
        width,
        height,
        (fx, fy, fw, fh),
        Corners::uniform(3.5),
        &flat(edge),
        1.0,
    );
    let body: [(f32, u32); 4] = if pressed && deep {
        [
            (0.0, 0xff10_3a98),
            (0.22, 0xff15_44a8),
            (0.8, 0xff1f_52bb),
            (1.0, 0xff25_5ac3),
        ]
    } else if pressed && hovered {
        [
            (0.0, 0xff2c_62d0),
            (0.22, 0xff35_6fde),
            (0.8, 0xff45_82ea),
            (1.0, 0xff4b_89f0),
        ]
    } else if pressed {
        [
            (0.0, 0xff1a_4bb4),
            (0.22, 0xff1e_55c4),
            (0.8, 0xff2a_62d0),
            (1.0, 0xff30_6ad8),
        ]
    } else if hovered {
        [
            (0.0, 0xff82_b4fb),
            (0.12, 0xff65_9cf8),
            (0.8, 0xff3f_82f0),
            (1.0, 0xff35_75e3),
        ]
    } else {
        [
            (0.0, 0xff6c_a6fa),
            (0.12, 0xff4f_8ff5),
            (0.8, 0xff35_78e6),
            (1.0, 0xff2c_6ad8),
        ]
    };
    shape(
        canvas,
        width,
        height,
        (fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0),
        Corners::uniform(2.5),
        &body,
        1.0,
    );
    if fw > 8.0 && fh > 8.0 {
        let top_accent = if pressed {
            0xff0c_2d7a
        } else if hovered {
            0xffff_c458
        } else {
            0xff8c_befc
        };
        shape(
            canvas,
            width,
            height,
            (fx + 2.0, fy + 1.5, fw - 4.0, 1.5),
            Corners::uniform(0.0),
            &flat(top_accent),
            1.0,
        );
        if pressed {
            shape(
                canvas,
                width,
                height,
                (fx + 1.5, fy + 2.0, 1.5, fh - 4.0),
                Corners::uniform(0.0),
                &flat(0xff10_3892),
                1.0,
            );
        }
    }
}

/// Logical size of the dialog close box (title-bar "X").
pub const DIALOG_CLOSE_SIZE: u32 = 22;

/// The close box of a native Luna dialog: a white-edged red-orange rounded
/// square with an anti-aliased white X (two diagonal strokes), a lighter face
/// on hover and a darker, 1 px shifted one while pressed. Original art: only
/// rounded rectangles and two line segments, no system glyph or bitmap. The
/// hit rectangle is owned by `luna_dialog::hit` (`Hit::Close`).
pub fn dialog_close_box(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (x, y): (u32, u32),
    visual: ButtonVisual,
) {
    let size = DIALOG_CLOSE_SIZE as f32;
    let (fx, fy) = (x as f32, y as f32);
    let pressed = visual == ButtonVisual::Pressed;
    let face: [(f32, u32); 3] = match visual {
        ButtonVisual::Pressed => [(0.0, 0xff9a_2a12), (0.5, 0xffb6_3c20), (1.0, 0xffcb_5234)],
        ButtonVisual::Hovered => [(0.0, 0xfff4_a07e), (0.5, 0xffe8_6a46), (1.0, 0xffd1_4a28)],
        ButtonVisual::Normal => [(0.0, 0xffe9_805c), (0.5, 0xffd2_4a2a), (1.0, 0xffb3_3118)],
    };
    shape(
        canvas,
        width,
        height,
        (fx, fy, size, size),
        Corners::uniform(4.0),
        &flat(0xfff2_f6ff),
        1.0,
    );
    shape(
        canvas,
        width,
        height,
        (fx + 1.0, fy + 1.0, size - 2.0, size - 2.0),
        Corners::uniform(3.0),
        &face,
        1.0,
    );
    if !pressed {
        // Soft upper gloss.
        shape(
            canvas,
            width,
            height,
            (fx + 2.0, fy + 2.0, size - 4.0, size * 0.36),
            Corners::uniform(2.0),
            &[(0.0, 0xffff_ffff), (1.0, 0xffff_c8b4)],
            0.28,
        );
    }
    let shift = if pressed { 1.0 } else { 0.0 };
    let (a, b) = (5.5 + shift, 16.5 + shift);
    let strokes = move |cx: f32, cy: f32| {
        let (ox, oy) = (fx + cx, fy + cy);
        let first = segment(ox, oy, (fx + a, fy + a), (fx + b, fy + b), 1.2);
        let second = segment(ox, oy, (fx + b, fy + a), (fx + a, fy + b), 1.2);
        first.min(second)
    };
    let area = (fx + 2.0, fy + 2.0, fx + size - 2.0, fy + size - 2.0);
    let ink = |color: u32| move |_: f32, _: f32| gradient(&flat(color), 0.0);
    // A faint dark under-stroke, then the white X.
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |px, py| strokes(px - fx - 0.6, py - fy - 0.7),
        ink(0xff7a_1a08),
        0.45,
    );
    sdf_fill(
        canvas,
        width,
        height,
        area,
        |px, py| strokes(px - fx, py - fy),
        ink(0xffff_ffff),
        1.0,
    );
}

/// Paint state of one native Luna dialog button.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct DialogButton {
    pub visual: ButtonVisual,
    /// The button Enter activates: a blue inner ring (XP default button).
    pub default: bool,
    /// Keyboard focus: a dotted focus rectangle inside the face.
    pub focused: bool,
    /// A disabled button is flat and grey and never shows hover or pressed.
    pub enabled: bool,
}

/// Ink for a dialog button label (the caller draws the text).
pub fn dialog_button_ink(enabled: bool) -> u32 {
    if enabled {
        0xff10_2849
    } else {
        0xff9a_9788
    }
}

/// One cream XP-style dialog button with the five consistent states:
/// default (blue ring), hover (amber ring), pressed (sunken), keyboard focus
/// (dotted rectangle) and disabled (flat, grey). `rect` is logical.
pub fn dialog_button(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (x, y, w, h): (u32, u32, u32, u32),
    state: DialogButton,
) {
    if w < 12 || h < 12 {
        return;
    }
    let (fx, fy, fw, fh) = (x as f32, y as f32, w as f32, h as f32);
    let visual = if state.enabled {
        state.visual
    } else {
        ButtonVisual::Normal
    };
    let border = if state.enabled {
        0xff00_3c74
    } else {
        0xffa9_a79a
    };
    shape(
        canvas,
        width,
        height,
        (fx, fy, fw, fh),
        Corners::uniform(3.5),
        &flat(border),
        1.0,
    );
    let ring = match visual {
        ButtonVisual::Hovered if state.enabled => Some(0xfff0_b840),
        ButtonVisual::Pressed => None,
        _ if state.default && state.enabled => Some(0xff3d_74d8),
        _ => None,
    };
    let mut inset = 1.0;
    if let Some(color) = ring {
        shape(
            canvas,
            width,
            height,
            (fx + 1.0, fy + 1.0, fw - 2.0, fh - 2.0),
            Corners::uniform(2.5),
            &flat(color),
            1.0,
        );
        inset = 3.0;
    }
    let body: &[(f32, u32)] = if !state.enabled {
        &[(0.0, 0xfff4_f2e8), (1.0, 0xfff4_f2e8)]
    } else if visual == ButtonVisual::Pressed {
        &[(0.0, 0xffd2_cdb9), (0.2, 0xffdd_d9c8), (1.0, 0xffe9_e6d6)]
    } else {
        &[
            (0.0, 0xffff_ffff),
            (0.12, 0xfffd_fcf6),
            (0.8, 0xffec_e9d8),
            (1.0, 0xffd6_d1bf),
        ]
    };
    shape(
        canvas,
        width,
        height,
        (fx + inset, fy + inset, fw - 2.0 * inset, fh - 2.0 * inset),
        Corners::uniform(2.0),
        body,
        1.0,
    );
    if state.focused && state.enabled && w > 16 && h > 16 {
        // XP dotted focus rectangle, one logical pixel on, one off.
        let (rx, ry, rw, rh) = (x + 4, y + 4, w - 8, h - 8);
        let dot = 0xff10_2849;
        for dx in (0..rw).step_by(2) {
            crate::raster::fill_rect(canvas, width, height, rx + dx, ry, 1, 1, dot);
            crate::raster::fill_rect(canvas, width, height, rx + dx, ry + rh - 1, 1, 1, dot);
        }
        for dy in (0..rh).step_by(2) {
            crate::raster::fill_rect(canvas, width, height, rx, ry + dy, 1, 1, dot);
            crate::raster::fill_rect(canvas, width, height, rx + rw - 1, ry + dy, 1, 1, dot);
        }
    }
}

/// The notification area: a lighter sky-blue shelf with a bevelled left edge.
pub fn tray_shelf(canvas: &mut [u8], width: u32, height: u32, left: u32) {
    if left >= width || height < 4 {
        return;
    }
    let stops = [
        (0.0, TRAY_TOP),
        (0.12, lighten(TRAY_BODY, 0.06)),
        (0.5, TRAY_BODY),
        (1.0, TRAY_BOTTOM),
    ];
    shape(
        canvas,
        width,
        height,
        (left as f32, 0.0, (width - left) as f32, height as f32),
        Corners::uniform(0.0),
        &stops,
        1.0,
    );
    shape(
        canvas,
        width,
        height,
        (left as f32, 0.0, 1.0, height as f32),
        Corners::uniform(0.0),
        &flat(0xff0b_3f9f),
        1.0,
    );
    shape(
        canvas,
        width,
        height,
        (left as f32 + 1.0, 1.0, 1.0, height as f32 - 1.0),
        Corners::uniform(0.0),
        &flat(0xff4c_b8f5),
        0.9,
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    fn px(canvas: &[u8], width: u32, x: u32, y: u32) -> [u8; 3] {
        let i = ((y * width + x) * 4) as usize;
        [canvas[i + 2], canvas[i + 1], canvas[i]]
    }

    fn blank(w: u32, h: u32) -> Vec<u8> {
        let mut canvas = vec![0_u8; (w * h * 4) as usize];
        for pixel in canvas.chunks_exact_mut(4) {
            pixel.copy_from_slice(&TASKBAR_BODY.to_le_bytes());
        }
        canvas
    }

    #[test]
    fn start_capsule_is_rasterized_at_the_paint_scale() {
        let (w, h) = (120_u32, 30_u32);
        let mut one = blank(w, h);
        start_button(&mut one, w, h, 0, 100, ButtonVisual::Normal, "start", None);
        let mut two = blank(w * 2, h * 2);
        crate::raster::with_paint_scale(240, || {
            start_button(&mut two, w, h, 0, 100, ButtonVisual::Normal, "start", None)
        });
        // Same art at the same logical place: body green at logical (3, 15).
        let (a, b) = (px(&one, w, 3, 15), px(&two, w * 2, 6, 30));
        assert!(b[1] > b[0] && b[1] > b[2], "{b:?}");
        assert!(
            a.iter().zip(b).all(|(x, y)| x.abs_diff(y) < 24),
            "{a:?} {b:?}"
        );
        // The right-hand curve has 2x as many anti-aliased edge pixels, so it
        // is a finer curve and not a stretched 1x one.
        let edge = |c: &[u8], width: u32, height: u32| {
            (0..height)
                .flat_map(|y| (0..width).map(move |x| (x, y)))
                .filter(|&(x, y)| {
                    let p = px(c, width, x, y);
                    let q = px(&blank(1, 1), 1, 0, 0);
                    p != q && p[1] < 150 && p[1] > 70 && x > width / 2
                })
                .count()
        };
        assert!(edge(&two, w * 2, h * 2) > edge(&one, w, h));
    }

    #[test]
    fn distance_is_signed_and_respects_per_corner_radii() {
        let c = Corners {
            tl: 0.0,
            tr: 10.0,
            br: 10.0,
            bl: 0.0,
        };
        // Square left corner is covered, round right corner is not.
        assert!(distance(0.5, 0.5, 0.0, 0.0, 40.0, 30.0, c) < 0.0);
        assert!(distance(39.5, 0.5, 0.0, 0.0, 40.0, 30.0, c) > 0.0);
        assert!(distance(20.0, 15.0, 0.0, 0.0, 40.0, 30.0, c) < -10.0);
    }

    #[test]
    fn gradient_interpolates_and_clamps() {
        let stops = [(0.0, 0xff00_0000), (1.0, 0xffff_ffff)];
        assert_eq!(gradient(&stops, -1.0), [0.0; 3]);
        assert_eq!(gradient(&stops, 2.0), [255.0; 3]);
        assert!((gradient(&stops, 0.5)[1] - 127.5).abs() < 0.01);
    }

    #[test]
    fn start_button_is_flat_left_round_right_and_green() {
        let (w, h) = (120, 30);
        let mut canvas = blank(w, h);
        start_button(
            &mut canvas,
            w,
            h,
            0,
            94,
            ButtonVisual::Normal,
            "start",
            None,
        );
        // Round right shoulder keeps the taskbar colour; left corner is filled.
        assert_eq!(px(&canvas, w, 93, 0), channel_triplet(TASKBAR_BODY));
        assert_ne!(px(&canvas, w, 1, 1), channel_triplet(TASKBAR_BODY));
        let mid = px(&canvas, w, 60, 22);
        assert!(mid[1] > mid[0] && mid[1] > mid[2], "body is green: {mid:?}");
        // Nothing is painted beyond the hit span.
        assert_eq!(px(&canvas, w, 100, 15), channel_triplet(TASKBAR_BODY));
    }

    fn channel_triplet(c: u32) -> [u8; 3] {
        [(c >> 16) as u8, (c >> 8) as u8, c as u8]
    }

    #[test]
    fn start_button_states_differ_without_moving_the_shape() {
        let (w, h) = (120, 30);
        let paint = |v| {
            let mut canvas = blank(w, h);
            start_button(&mut canvas, w, h, 0, 94, v, "start", None);
            canvas
        };
        let (normal, hover, pressed) = (
            paint(ButtonVisual::Normal),
            paint(ButtonVisual::Hovered),
            paint(ButtonVisual::Pressed),
        );
        assert_ne!(normal, hover);
        assert_ne!(normal, pressed);
        assert_ne!(hover, pressed);
        // The outline is identical in every state.
        assert_eq!(px(&normal, w, 50, 0), px(&pressed, w, 50, 0));
    }

    #[test]
    fn tiny_or_clipped_surfaces_never_panic() {
        let mut canvas = blank(20, 10);
        start_button(
            &mut canvas,
            20,
            10,
            0,
            94,
            ButtonVisual::Pressed,
            "start",
            None,
        );
        task_button(&mut canvas, 20, 10, 15, 90, true, ButtonVisual::Hovered);
        tray_shelf(&mut canvas, 20, 10, 5);
        let mut empty: Vec<u8> = Vec::new();
        task_button(&mut empty, 20, 30, 0, 50, false, ButtonVisual::Normal);
    }

    #[test]
    fn active_task_is_darker_than_raised_inactive_task() {
        let (w, h) = (100, 30);
        let paint = |active| {
            let mut canvas = blank(w, h);
            task_button(&mut canvas, w, h, 0, 90, active, ButtonVisual::Normal);
            px(&canvas, w, 40, 8)
        };
        let (raised, recessed) = (paint(false), paint(true));
        let sum = |p: [u8; 3]| u32::from(p[0]) + u32::from(p[1]) + u32::from(p[2]);
        assert!(sum(raised) > sum(recessed));
    }

    #[test]
    fn tray_shelf_is_lighter_than_taskbar_and_has_a_bevel() {
        let (w, h) = (120, 30);
        let mut canvas = blank(w, h);
        tray_shelf(&mut canvas, w, h, 60);
        assert_eq!(px(&canvas, w, 60, 15), [0x0b, 0x3f, 0x9f]);
        assert_ne!(px(&canvas, w, 61, 15), px(&canvas, w, 0, 15));
        assert_eq!(px(&canvas, w, 59, 15), channel_triplet(TASKBAR_BODY));
    }

    #[test]
    fn start_seal_is_an_original_round_bowl_not_a_four_pane_flag() {
        let (w, h) = (120_u32, 30_u32);
        let mut c = blank(w, h);
        start_button(&mut c, w, h, 0, 100, ButtonVisual::Normal, "start", None);
        let (cx, cy) = (18, 14);
        // Centre band: golden rice above, blue bowl below, light badge face.
        let rice = px(&c, w, cx, cy - 2);
        assert!(rice[0] > 200 && rice[1] > 150 && rice[2] < 160, "{rice:?}");
        let bowl = px(&c, w, cx, cy + 4);
        assert!(bowl[2] > bowl[0] + 60 && bowl[2] > bowl[1], "{bowl:?}");
        let face = px(&c, w, cx - 6, cy - 3);
        assert!(face.iter().all(|&v| v > 190), "{face:?}");
        // No red pane: the old flag's red/green/blue/yellow quadrants are gone.
        let red = (4..34)
            .flat_map(|x| (3..27).map(move |y| (x, y)))
            .filter(|&(x, y)| {
                let p = px(&c, w, x, y);
                p[0] > 180 && p[1] < 110 && p[2] < 110
            })
            .count();
        assert_eq!(red, 0);
        // Round badge: the corners of its bounding square stay capsule green.
        let corner = px(&c, w, cx - 8, cy - 8);
        assert!(corner[1] > corner[0] && corner[1] > corner[2], "{corner:?}");
    }

    #[test]
    fn start_seal_stays_sharp_at_fractional_and_double_scale() {
        let (w, h) = (120_u32, 30_u32);
        for scale in [180_u32, 240] {
            let f = scale as f32 / 120.0;
            let (pw, ph) = ((w as f32 * f) as u32, (h as f32 * f) as u32);
            let mut c = blank(pw, ph);
            crate::raster::with_paint_scale(scale, || {
                start_button(&mut c, w, h, 0, 100, ButtonVisual::Normal, "start", None)
            });
            let rice = px(&c, pw, (18.0 * f) as u32, ((14.0 - 2.0) * f) as u32);
            assert!(rice[0] > 200 && rice[2] < 160, "{scale}: {rice:?}");
            let bowl = px(&c, pw, (18.0 * f) as u32, (18.0 * f) as u32);
            assert!(bowl[2] > bowl[0] + 60, "{scale}: {bowl:?}");
        }
    }

    #[test]
    fn quick_launch_is_flat_at_rest_and_beveled_on_hover_or_press() {
        let (w, h) = (40_u32, 30_u32);
        let mut rest = blank(w, h);
        quick_launch(&mut rest, w, h, 4, 32, "terminal", ButtonVisual::Normal);
        // Outside the 16 px glyph nothing is painted: no raised button face.
        let body = px(&blank(1, 1), 1, 0, 0);
        assert_eq!(px(&rest, w, 9, 5), body);
        assert_eq!(px(&rest, w, 31, 25), body);
        let mut hover = blank(w, h);
        quick_launch(&mut hover, w, h, 4, 32, "terminal", ButtonVisual::Hovered);
        let mut press = blank(w, h);
        quick_launch(&mut press, w, h, 4, 32, "terminal", ButtonVisual::Pressed);
        // Raised: light top edge; sunken: dark top edge.
        assert!(px(&hover, w, 15, 4)[2] > px(&press, w, 15, 4)[2] + 60);
        // Each known id paints a distinct glyph; unknown ids paint nothing.
        let glyph = |id: &str| {
            let mut c = blank(w, h);
            quick_launch(&mut c, w, h, 4, 32, id, ButtonVisual::Normal);
            c
        };
        let ids = ["applications", "terminal", "show-desktop"].map(glyph);
        assert!(ids[0] != ids[1] && ids[1] != ids[2] && ids[0] != ids[2]);
        assert_eq!(glyph("unknown"), blank(w, h));
    }

    #[test]
    fn toolbar_grip_is_a_dotted_column_with_highlights() {
        let (w, h) = (8_u32, 30_u32);
        let mut c = blank(w, h);
        toolbar_grip(&mut c, w, h, 2);
        let dark = (0..h).filter(|&y| px(&c, w, 2, y)[2] < 150).count();
        let light = (0..h).filter(|&y| px(&c, w, 3, y)[0] > 100).count();
        assert!(dark >= 5 && light >= 5, "{dark} {light}");
        // Dotted, not a solid rule: some rows of the column are untouched.
        assert!(dark < (h as usize) / 2);
    }

    fn dialog_blank(w: u32, h: u32) -> Vec<u8> {
        let mut canvas = vec![0_u8; (w * h * 4) as usize];
        for pixel in canvas.chunks_exact_mut(4) {
            pixel.copy_from_slice(&0xff00_2a8c_u32.to_le_bytes());
        }
        canvas
    }

    #[test]
    fn dialog_close_box_draws_a_white_x_in_a_red_square_with_three_states() {
        let (w, h) = (40_u32, 40_u32);
        let paint = |visual| {
            let mut c = dialog_blank(w, h);
            dialog_close_box(&mut c, w, h, (6, 6), visual);
            c
        };
        let (normal, hover, pressed) = (
            paint(ButtonVisual::Normal),
            paint(ButtonVisual::Hovered),
            paint(ButtonVisual::Pressed),
        );
        // Box spans 6..28; the centre of both diagonals is white ink, the
        // off-diagonal points of the face are red, not white.
        let centre = px(&normal, w, 17, 17);
        assert!(centre.iter().all(|&c| c > 235), "{centre:?}");
        for (x, y) in [(11, 11), (22, 22), (22, 11), (11, 22)] {
            let on = px(&normal, w, x, y);
            assert!(on.iter().all(|&c| c > 200), "{x},{y} {on:?}");
        }
        for (x, y) in [(17, 10), (10, 17), (17, 24), (24, 17)] {
            let off = px(&normal, w, x, y);
            assert!(
                off[0] > off[1] + 60 && off[0] > off[2] + 60,
                "{x},{y} {off:?}"
            );
        }
        // A lowercase "x" glyph would not reach the 5 px inset of the box.
        let corner = px(&normal, w, 11, 11);
        assert!(corner.iter().all(|&c| c > 200));
        // Hover is lighter, pressed is darker; none leaks outside the box.
        let face = |c: &[u8]| px(c, w, 17, 9);
        assert!(face(&hover)[1] > face(&normal)[1] + 10);
        assert!(face(&pressed)[1] + 10 < face(&normal)[1]);
        assert_eq!(px(&normal, w, 3, 3), px(&dialog_blank(1, 1), 1, 0, 0));
        assert_eq!(px(&normal, w, 31, 31), px(&dialog_blank(1, 1), 1, 0, 0));
    }

    #[test]
    fn dialog_close_box_stays_inside_its_hit_box_at_fractional_scales() {
        let (w, h) = (40_u32, 40_u32);
        for scale in [120_u32, 150, 180, 240] {
            let (pw, ph) = (
                crate::raster::scale_len(w, scale),
                crate::raster::scale_len(h, scale),
            );
            let mut c = dialog_blank(pw, ph);
            crate::raster::with_paint_scale(scale, || {
                dialog_close_box(&mut c, w, h, (6, 6), ButtonVisual::Normal)
            });
            let f = scale as f32 / 120.0;
            let centre = px(&c, pw, (17.0 * f) as u32, (17.0 * f) as u32);
            assert!(centre.iter().all(|&v| v > 225), "{scale}: {centre:?}");
            let outside = px(&c, pw, (3.0 * f) as u32, (3.0 * f) as u32);
            assert_eq!(outside, px(&dialog_blank(1, 1), 1, 0, 0), "{scale}");
        }
    }

    #[test]
    fn dialog_button_has_distinct_default_hover_pressed_focus_and_disabled_states() {
        let (w, h) = (96_u32, 44_u32);
        let rect = (8, 6, 78, 30);
        let paint = |visual, default, focused, enabled| {
            let mut c = dialog_blank(w, h);
            dialog_button(
                &mut c,
                w,
                h,
                rect,
                DialogButton {
                    visual,
                    default,
                    focused,
                    enabled,
                },
            );
            c
        };
        use ButtonVisual::{Hovered, Normal, Pressed};
        let plain = paint(Normal, false, false, true);
        let default = paint(Normal, true, false, true);
        let hover = paint(Hovered, false, false, true);
        let pressed = paint(Pressed, false, false, true);
        let focused = paint(Normal, false, true, true);
        let disabled = paint(Normal, false, false, false);
        let all = [&plain, &default, &hover, &pressed, &focused, &disabled];
        for (i, a) in all.iter().enumerate() {
            for b in &all[i + 1..] {
                assert!(a != b, "two button states are pixel-identical");
            }
        }
        // Default: blue ring just inside the border; hover: amber ring.
        let ring = |c: &[u8]| px(c, w, 40, 8);
        assert!(
            ring(&default)[2] > 180 && ring(&default)[0] < 90,
            "{:?}",
            ring(&default)
        );
        assert!(
            ring(&hover)[0] > 220 && ring(&hover)[2] < 110,
            "{:?}",
            ring(&hover)
        );
        // Pressed is sunken (darker body than rest) and drops the rings.
        assert!(px(&pressed, w, 40, 14)[0] < px(&plain, w, 40, 14)[0]);
        // Disabled never reacts to the pointer and is flat.
        assert_eq!(paint(Hovered, true, true, false), disabled);
        assert_eq!(paint(Pressed, false, false, false), disabled);
        assert_eq!(px(&disabled, w, 40, 12), px(&disabled, w, 40, 30));
        // Focus adds the dotted rectangle: alternate pixels on the inset row.
        let row = |c: &[u8]| (14..70).filter(|&x| px(c, w, x, 10)[0] < 80).count();
        assert!(
            row(&focused) >= 20 && row(&plain) == 0,
            "{} {}",
            row(&focused),
            row(&plain)
        );
        // Nothing paints outside the rectangle.
        assert_eq!(px(&hover, w, 2, 2), px(&dialog_blank(1, 1), 1, 0, 0));
    }

    #[test]
    fn start_label_comes_from_the_session_catalog() {
        crate::ui_language::set_test_session(crate::ui_language::Language::German);
        assert_eq!(crate::ui_language::t("start"), "Start");
        crate::ui_language::set_test_session(crate::ui_language::Language::English);
        assert_eq!(crate::ui_language::t("start"), "start");
    }
}
