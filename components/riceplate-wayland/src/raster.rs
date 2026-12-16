//! Shared ARGB8888 raster primitives for native RicePlate surfaces.
//!
//! All callers use tightly packed, little-endian pixels. Clip against both
//! the advertised surface geometry and the number of *complete* buffer rows;
//! malformed or stale buffers must never panic during a compositor redraw.

use std::cell::Cell;

/// One logical pixel in wp_fractional_scale_v1 units (scale × 120).
pub(crate) const UNIT_SCALE: u32 = 120;

thread_local! {
    /// P0-1: the buffer scale of the surface currently being painted.
    /// Painters keep logical geometry (the same coordinates as hit tests);
    /// the leaf primitives map it onto the physical buffer.
    static PAINT_SCALE: Cell<u32> = const { Cell::new(UNIT_SCALE) };
}

/// Bounded preferred scale (0.5x..4x); anything else paints 1:1.
pub(crate) fn sane_scale(scale120: u32) -> u32 {
    if (60..=480).contains(&scale120) {
        scale120
    } else {
        UNIT_SCALE
    }
}

/// Physical extent of a logical length at `scale120`: ceil(len × scale).
/// The same rounding sizes buffers and places every painted edge, so
/// neighbouring rectangles tile without seams and the last edge of a
/// surface lands exactly on the buffer edge.
pub(crate) fn scale_len(len: u32, scale120: u32) -> u32 {
    let scaled = (u64::from(len) * u64::from(scale120)).div_ceil(u64::from(UNIT_SCALE));
    u32::try_from(scaled).unwrap_or(u32::MAX)
}

/// Buffer size for a logical surface size at `scale120`.
pub(crate) fn buffer_size(logical: (u32, u32), scale120: u32) -> (u32, u32) {
    (
        scale_len(logical.0, scale120),
        scale_len(logical.1, scale120),
    )
}

/// The scale (×120) painters are currently drawing at.
pub(crate) fn paint_scale() -> u32 {
    PAINT_SCALE.with(Cell::get)
}

/// The current paint scale as a float factor.
pub(crate) fn paint_factor() -> f32 {
    paint_scale() as f32 / UNIT_SCALE as f32
}

/// Paint `zoom` times larger than the interface, for clocks and headings. Unlike
/// an output scale the product may exceed four.
pub(crate) fn with_paint_zoom<R>(zoom: u32, paint: impl FnOnce() -> R) -> R {
    let outer = paint_scale();
    with_paint_scale(outer, || {
        PAINT_SCALE.with(|cell| cell.set(outer * zoom.clamp(1, 12)));
        paint()
    })
}

/// Run `paint` with logical coordinates mapped to a buffer at `scale120`.
/// The previous scale is restored afterwards, also when `paint` unwinds.
pub(crate) fn with_paint_scale<R>(scale120: u32, paint: impl FnOnce() -> R) -> R {
    struct Restore(u32);
    impl Drop for Restore {
        fn drop(&mut self) {
            PAINT_SCALE.with(|cell| cell.set(self.0));
        }
    }
    let _restore = Restore(PAINT_SCALE.with(|cell| cell.replace(sane_scale(scale120))));
    paint()
}

fn visible_rows(canvas: &[u8], width: u32, height: u32) -> Option<(usize, u32)> {
    let stride = (width as usize).checked_mul(4)?;
    if stride == 0 {
        return None;
    }
    let rows = (canvas.len() / stride).min(height as usize);
    Some((stride, rows as u32))
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn fill_rect(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    w: u32,
    h: u32,
    color: u32,
) {
    let scale = paint_scale();
    if scale != UNIT_SCALE {
        let s = |v: u32| scale_len(v, scale);
        fill_rect_px(
            canvas,
            s(width),
            s(height),
            s(x),
            s(y),
            s(x.saturating_add(w)).saturating_sub(s(x)),
            s(y.saturating_add(h)).saturating_sub(s(y)),
            color,
        );
        return;
    }
    fill_rect_px(canvas, width, height, x, y, w, h, color);
}

/// `fill_rect` in physical buffer pixels, whatever the paint scale.
#[allow(clippy::too_many_arguments)]
pub(crate) fn fill_rect_px(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    w: u32,
    h: u32,
    color: u32,
) {
    let Some((stride, rows)) = visible_rows(canvas, width, height) else {
        return;
    };
    let right = x.saturating_add(w).min(width);
    let bottom = y.saturating_add(h).min(rows);
    if x >= right || y >= bottom {
        return;
    }

    let rgba = color.to_le_bytes();
    for row in y as usize..bottom as usize {
        let start = row * stride + x as usize * 4;
        let end = row * stride + right as usize * 4;
        for pixel in canvas[start..end].chunks_exact_mut(4) {
            pixel.copy_from_slice(&rgba);
        }
    }
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn fill_rounded_rect(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    w: u32,
    h: u32,
    radius: u32,
    color: u32,
) {
    let scale = paint_scale();
    if scale != UNIT_SCALE {
        let s = |v: u32| scale_len(v, scale);
        let radius = (u64::from(radius) * u64::from(scale) + u64::from(UNIT_SCALE / 2))
            / u64::from(UNIT_SCALE);
        fill_rounded_rect_px(
            canvas,
            s(width),
            s(height),
            s(x),
            s(y),
            s(x.saturating_add(w)).saturating_sub(s(x)),
            s(y.saturating_add(h)).saturating_sub(s(y)),
            u32::try_from(radius).unwrap_or(u32::MAX),
            color,
        );
        return;
    }
    fill_rounded_rect_px(canvas, width, height, x, y, w, h, radius, color);
}

#[allow(clippy::too_many_arguments)]
fn fill_rounded_rect_px(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    w: u32,
    h: u32,
    radius: u32,
    color: u32,
) {
    let r = radius.min(w / 2).min(h / 2);
    if r == 0 {
        fill_rect_px(canvas, width, height, x, y, w, h, color);
        return;
    }
    let Some((stride, rows)) = visible_rows(canvas, width, height) else {
        return;
    };
    let max_x = w.min(width.saturating_sub(x));
    let max_y = h.min(rows.saturating_sub(y));
    if max_x == 0 || max_y == 0 {
        return;
    }

    // Preserve the original integer-circle mask; changing antialiasing here
    // would alter every recipe's screenshot and keyboard focus outlines.
    let corner = (i64::from(r) - 1).pow(2);
    let rgba = color.to_le_bytes();
    for py in 0..max_y {
        let base = (y + py) as usize * stride + x as usize * 4;
        for px in 0..max_x {
            let dx = if px < r {
                r - 1 - px
            } else {
                px.saturating_sub(w - r)
            };
            let dy = if py < r {
                r - 1 - py
            } else {
                py.saturating_sub(h - r)
            };
            if i64::from(dx).pow(2) + i64::from(dy).pow(2) <= corner {
                let index = base + px as usize * 4;
                canvas[index..index + 4].copy_from_slice(&rgba);
            }
        }
    }
}

/// Resample a straight-alpha RGBA source (`fetch(x, y)` for `x < src.0`,
/// `y < src.1`) onto the PHYSICAL rectangle `dst` and blend it source-over.
/// Bilinear in premultiplied space, so transparent texels never darken an
/// icon's edge. Used for icons painted at a non-1 buffer scale.
pub(crate) fn blit_rgba_px(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (dx, dy, dw, dh): (u32, u32, u32, u32),
    src: (u32, u32),
    fetch: impl Fn(u32, u32) -> [u8; 4],
) {
    let Some((stride, rows)) = visible_rows(canvas, width, height) else {
        return;
    };
    if dw == 0 || dh == 0 || src.0 == 0 || src.1 == 0 {
        return;
    }
    let premultiplied = |x: u32, y: u32| -> [f32; 4] {
        let [r, g, b, a] = fetch(x.min(src.0 - 1), y.min(src.1 - 1));
        let alpha = f32::from(a) / 255.0;
        [
            f32::from(r) * alpha,
            f32::from(g) * alpha,
            f32::from(b) * alpha,
            f32::from(a),
        ]
    };
    for py in 0..dh {
        let Some(ty) = dy.checked_add(py).filter(|ty| *ty < rows) else {
            continue;
        };
        let v = ((py as f32 + 0.5) * src.1 as f32 / dh as f32 - 0.5).max(0.0);
        let (y0, fy) = (v.floor() as u32, v.fract());
        for px in 0..dw {
            let Some(tx) = dx.checked_add(px).filter(|tx| *tx < width) else {
                continue;
            };
            let u = ((px as f32 + 0.5) * src.0 as f32 / dw as f32 - 0.5).max(0.0);
            let (x0, fx) = (u.floor() as u32, u.fract());
            let (a, b, c, d) = (
                premultiplied(x0, y0),
                premultiplied(x0 + 1, y0),
                premultiplied(x0, y0 + 1),
                premultiplied(x0 + 1, y0 + 1),
            );
            let mix = |i: usize| {
                let top = a[i] * (1.0 - fx) + b[i] * fx;
                let bottom = c[i] * (1.0 - fx) + d[i] * fx;
                top * (1.0 - fy) + bottom * fy
            };
            let alpha = mix(3) / 255.0;
            if alpha <= 0.0 {
                continue;
            }
            let index = ty as usize * stride + tx as usize * 4;
            let pixel = &mut canvas[index..index + 4];
            let keep = 1.0 - alpha;
            // ARGB8888 little endian: B, G, R, A; colours are premultiplied.
            for (slot, channel) in [(2, 0), (1, 1), (0, 2)] {
                let value = mix(channel) + f32::from(pixel[slot]) * keep;
                pixel[slot] = value.round().clamp(0.0, 255.0) as u8;
            }
            let out = alpha * 255.0 + f32::from(pixel[3]) * keep;
            pixel[3] = out.round().clamp(0.0, 255.0) as u8;
        }
    }
}

/// Logical icon rectangle mapped to physical pixels at the paint scale.
pub(crate) fn scaled_rect(x: u32, y: u32, w: u32, h: u32) -> (u32, u32, u32, u32) {
    let scale = paint_scale();
    let s = |v: u32| scale_len(v, scale);
    (
        s(x),
        s(y),
        s(x.saturating_add(w)).saturating_sub(s(x)),
        s(y.saturating_add(h)).saturating_sub(s(y)),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pixel(frame: &[u8], width: usize, x: usize, y: usize) -> [u8; 4] {
        frame[(y * width + x) * 4..(y * width + x + 1) * 4]
            .try_into()
            .unwrap()
    }

    #[test]
    fn rectangle_clips_to_surface_and_preserves_byte_order() {
        let mut frame = vec![0_u8; 4 * 3 * 4];
        fill_rect(&mut frame, 4, 3, 2, 1, 40, 40, 0x1122_3344);
        assert_eq!(pixel(&frame, 4, 1, 1), [0, 0, 0, 0]);
        assert_eq!(pixel(&frame, 4, 2, 1), [0x44, 0x33, 0x22, 0x11]);
        assert_eq!(pixel(&frame, 4, 3, 2), [0x44, 0x33, 0x22, 0x11]);
        assert_eq!(pixel(&frame, 4, 2, 0), [0, 0, 0, 0]);
    }

    #[test]
    fn truncated_buffers_and_overflowing_coordinates_are_safe() {
        let mut frame = vec![0_u8; 4 * 3]; // one complete row of a 3x3 surface
        fill_rect(&mut frame, 3, 3, 0, 0, 3, 3, 0xffff_ffff);
        assert!(frame.iter().all(|value| *value == 255));
        fill_rounded_rect(&mut frame, 3, 3, 0, 0, 3, 3, 1, 0xff12_3456);
        assert_eq!(pixel(&frame, 3, 1, 0), [0x56, 0x34, 0x12, 0xff]);
        fill_rect(&mut frame, 3, 3, u32::MAX, u32::MAX, 10, 10, 0);
        fill_rounded_rect(&mut frame, 3, 3, u32::MAX, 0, 5, 5, 2, 0);
        fill_rect(&mut [], 0, 0, 0, 0, u32::MAX, u32::MAX, 0);
        fill_rounded_rect(&mut [], 0, 0, 0, 0, 0, 0, 0, 0);
        assert_eq!(pixel(&frame, 3, 1, 0), [0x56, 0x34, 0x12, 0xff]);
    }

    #[test]
    fn rounded_mask_keeps_exact_hard_corners() {
        let mut frame = vec![0_u8; 6 * 6 * 4];
        fill_rounded_rect(&mut frame, 6, 6, 0, 0, 6, 6, 2, 0xff12_3456);
        assert_eq!(pixel(&frame, 6, 0, 0), [0; 4]);
        assert_eq!(pixel(&frame, 6, 1, 0), [0x56, 0x34, 0x12, 0xff]);
        assert_eq!(pixel(&frame, 6, 3, 3), [0x56, 0x34, 0x12, 0xff]);
        assert_eq!(pixel(&frame, 6, 5, 5), [0; 4]);
    }

    #[test]
    fn buffer_size_is_ceil_of_logical_times_scale() {
        // 1, 1.25, 1.5 and 2 in wp_fractional_scale_v1 units.
        assert_eq!(buffer_size((1280, 30), 120), (1280, 30));
        assert_eq!(buffer_size((1280, 30), 150), (1600, 38));
        assert_eq!(buffer_size((1707, 30), 180), (2561, 45));
        assert_eq!(buffer_size((1280, 30), 240), (2560, 60));
        assert_eq!(buffer_size((104, 88), 150), (130, 110));
        assert_eq!(buffer_size((33, 7), 150), (42, 9));
        assert_eq!(buffer_size((0, 0), 240), (0, 0));
        assert_eq!(scale_len(u32::MAX, 480), u32::MAX);
        assert_eq!(sane_scale(0), 120);
        assert_eq!(sane_scale(4000), 120);
        assert_eq!(sane_scale(180), 180);
    }

    #[test]
    fn scaled_rectangles_cover_their_logical_area_without_seams() {
        for scale in [120, 150, 180, 240] {
            let (w, h) = buffer_size((10, 4), scale);
            let mut frame = vec![0_u8; (w * h * 4) as usize];
            with_paint_scale(scale, || {
                // Two abutting logical halves fill the whole buffer exactly.
                fill_rect(&mut frame, 10, 4, 0, 0, 5, 4, 0xff11_2233);
                fill_rect(&mut frame, 10, 4, 5, 0, 5, 4, 0xff44_5566);
            });
            assert!(frame.chunks_exact(4).all(|p| p[3] == 0xff), "{scale}");
            let split = scale_len(5, scale) as usize;
            assert_eq!(
                pixel(&frame, w as usize, split - 1, 0),
                [0x33, 0x22, 0x11, 0xff]
            );
            assert_eq!(
                pixel(&frame, w as usize, split, 0),
                [0x66, 0x55, 0x44, 0xff]
            );
        }
        assert_eq!(paint_scale(), UNIT_SCALE, "scale is restored");
    }

    #[test]
    fn scaled_rounded_rect_keeps_its_logical_corner_shape() {
        let mut frame = vec![0_u8; 12 * 12 * 4];
        with_paint_scale(240, || {
            fill_rounded_rect(&mut frame, 6, 6, 0, 0, 6, 6, 2, 0xff12_3456)
        });
        // Radius 2 logical = 4 physical: the corner pixel stays clear, the
        // centre and the straight edge midpoints are painted.
        assert_eq!(pixel(&frame, 12, 0, 0), [0; 4]);
        assert_eq!(pixel(&frame, 12, 6, 0), [0x56, 0x34, 0x12, 0xff]);
        assert_eq!(pixel(&frame, 12, 6, 6), [0x56, 0x34, 0x12, 0xff]);
        assert_eq!(pixel(&frame, 12, 11, 11), [0; 4]);
    }

    #[test]
    fn scaled_icon_blit_fills_the_physical_rectangle_and_clips() {
        let source = [[255_u8, 0, 0, 255], [0, 0, 255, 0]];
        let mut frame = vec![0_u8; 8 * 4 * 4];
        // 2x1 source (opaque red, transparent) onto a 4x2 physical rect.
        blit_rgba_px(&mut frame, (8, 4), (6, 2, 4, 2), (2, 1), |x, _| {
            source[x as usize]
        });
        assert_eq!(pixel(&frame, 8, 6, 2), [0, 0, 255, 255]);
        // Premultiplied like wl_shm ARGB8888: the edge keeps its pure hue.
        assert_eq!(pixel(&frame, 8, 7, 3), [0, 0, 191, 191]);
        assert_eq!(pixel(&frame, 8, 5, 2), [0; 4]);
        blit_rgba_px(
            &mut frame,
            (8, 4),
            (u32::MAX, u32::MAX, 9, 9),
            (2, 1),
            |x, _| source[x as usize],
        );
        blit_rgba_px(&mut [], (0, 0), (0, 0, 9, 9), (2, 1), |x, _| {
            source[x as usize]
        });
        assert_eq!(
            with_paint_scale(180, || scaled_rect(2, 2, 16, 16)),
            (3, 3, 24, 24)
        );
    }

    #[test]
    fn partial_last_row_remains_untouched() {
        let mut frame = vec![0_u8; 2 * 4 + 3];
        fill_rect(&mut frame, 2, 2, 0, 0, 2, 2, 0xffaa_bbcc);
        assert_eq!(
            &frame[..8],
            &[0xcc, 0xbb, 0xaa, 0xff, 0xcc, 0xbb, 0xaa, 0xff]
        );
        assert_eq!(&frame[8..], &[0, 0, 0]);
    }
}
