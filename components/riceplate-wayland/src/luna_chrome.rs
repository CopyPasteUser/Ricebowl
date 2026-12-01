//! Original anti-aliased XP Luna taskbar art (Lane V).
//!
//! Everything here is drawn from fixed geometry and colour constants: a green
//! Start capsule with a flat-left / round-right silhouette, a tilted
//! four-colour RiceBowl seal, a bold-italic `start` label, XP-style raised and
//! pressed task buttons and the blue notification area. No bitmap, logo, icon
//! or font from any operating system is used or imitated pixel for pixel.
//! The shared hit rectangles are untouched: this module only paints.

use crate::{
    panel_chrome::ButtonVisual,
    raster::{paint_factor, paint_scale, scale_len},
    style_art::FontSprites,
};

/// Logical geometry of the Start capsule, exposed for tests and docs.
pub const START_LEFT_RADIUS: f32 = 3.0;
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

fn darken(color: u32, weight: f32) -> u32 {
    let c = channels(color);
    let mix = |v: f32| (v * (1.0 - weight)).round() as u32;
    0xff00_0000 | (mix(c[0]) << 16) | (mix(c[1]) << 8) | mix(c[2])
}

/// One tilted, rounded pane of the RiceBowl seal.
fn pane(canvas: &mut [u8], width: u32, height: u32, centre: (f32, f32), size: f32, color: u32) {
    let angle = -9.0_f32.to_radians();
    let (sin, cos) = angle.sin_cos();
    let f = paint_factor();
    let scale = paint_scale();
    let (width, height) = (scale_len(width, scale), scale_len(height, scale));
    let (centre, size) = ((centre.0 * f, centre.1 * f), size * f);
    let reach = size;
    let x0 = (centre.0 - reach).floor().max(0.0) as u32;
    let y0 = (centre.1 - reach).floor().max(0.0) as u32;
    let x1 = ((centre.0 + reach).ceil() as u32).min(width);
    let y1 = ((centre.1 + reach).ceil() as u32).min(height);
    for py in y0..y1 {
        for px in x0..x1 {
            let (dx, dy) = (px as f32 + 0.5 - centre.0, py as f32 + 0.5 - centre.1);
            let (rx, ry) = (dx * cos + dy * sin, -dx * sin + dy * cos);
            let d = distance(
                rx + size / 2.0,
                ry + size / 2.0,
                0.0,
                0.0,
                size,
                size,
                Corners::uniform(1.6 * f),
            );
            let cover = (0.5 - d).clamp(0.0, 1.0);
            if cover > 0.0 {
                let t = (ry / size + 0.5).clamp(0.0, 1.0);
                let rgb = gradient(
                    &[
                        (0.0, lighten(color, 0.38)),
                        (0.5, color),
                        (1.0, darken(color, 0.2)),
                    ],
                    t,
                );
                blend(canvas, width, height, px, py, rgb, cover);
            }
        }
    }
}

/// Four original panes in a gently waving 2x2 grid with a soft shadow.
fn seal(canvas: &mut [u8], width: u32, height: u32, origin: (f32, f32), pressed: bool) {
    let (ox, oy) = (origin.0, origin.1 + if pressed { 1.0 } else { 0.0 });
    let size = 8.6;
    let gap = 1.6;
    let panes = [
        ((0.0, 0.0), 0xffee_5a3c_u32),
        ((size + gap, -1.2), 0xff7a_c943),
        ((0.0, size + gap), 0xff36_a9e8),
        ((size + gap, size + gap - 1.2), 0xfff9_c21a),
    ];
    for &(offset, _) in &panes {
        pane(
            canvas,
            width,
            height,
            (
                ox + offset.0 + size / 2.0 + 1.0,
                oy + offset.1 + size / 2.0 + 1.2,
            ),
            size,
            0xff0c_3d12,
        );
    }
    // A translucent shadow, not an opaque halo: re-blend at low strength.
    for &(offset, color) in &panes {
        pane(
            canvas,
            width,
            height,
            (ox + offset.0 + size / 2.0, oy + offset.1 + size / 2.0),
            size,
            color,
        );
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
    seal(canvas, width, height, (fx + 9.0, fh / 2.0 - 9.5), pressed);
    if let Some(font) = font {
        if span >= 70 {
            let text_w = font.resized(START_LABEL_PX).measure_text(label) + 2;
            let tx = fx + 32.0 + ((fw - 32.0 - 16.0 - text_w as f32) / 2.0).max(0.0);
            italic_label(canvas, width, height, tx, 5, label, font, pressed);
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
            (0.0, 0xff23_58c4),
            (0.22, 0xff2a_63d2),
            (0.8, 0xff36_70dc),
            (1.0, 0xff3b_77e2),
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
}
