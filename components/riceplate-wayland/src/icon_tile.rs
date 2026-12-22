//! Meridian squircle fallback for application icons that have no matching
//! Meridian icon (S10.5).
//!
//! An icon from another theme is scaled down and centred on a neutral
//! rounded-square plate, drawn with the same geometry as the bundled Meridian
//! app icons (56/64 plate, corner radius 13.5/64, a 1 px soft drop shadow and
//! a hairline border: dark on the light plate, light on the dark one). Pure pixel maths on straight-alpha RGBA, no
//! allocation beyond the output, no state.

/// Fraction of the plate edge the original icon may fill.
const ICON_FILL: f64 = 0.64;
const PLATE_INSET: f64 = 4.0 / 64.0;
const PLATE_EDGE: f64 = 56.0 / 64.0;
const PLATE_RADIUS: f64 = 13.5 / 64.0;
const SHADOW_DROP: f64 = 1.0 / 64.0;

/// Edge in pixels the icon should be resampled to before [`wrap`].
pub fn inner_edge(edge: usize) -> usize {
    ((edge as f64 * PLATE_EDGE * ICON_FILL).round() as usize).max(1)
}

/// Coverage (0..=1) of a rounded square, antialiased over one pixel.
fn coverage(px: f64, py: f64, x0: f64, y0: f64, edge: f64, radius: f64) -> f64 {
    let cx = x0 + edge / 2.0;
    let cy = y0 + edge / 2.0;
    let half = edge / 2.0 - radius;
    let dx = ((px - cx).abs() - half).max(0.0);
    let dy = ((py - cy).abs() - half).max(0.0);
    let dist = (dx * dx + dy * dy).sqrt() - radius;
    (0.5 - dist).clamp(0.0, 1.0)
}

fn mix(a: f64, b: f64, t: f64) -> f64 {
    a + (b - a) * t
}

/// Straight-alpha RGBA `edge` x `edge`, with `icon` (straight alpha,
/// `inner` x `inner`, see [`inner_edge`]) centred on the plate.
pub fn wrap(icon: &[u8], inner: usize, edge: usize, dark: bool) -> Vec<u8> {
    assert_eq!(icon.len(), inner * inner * 4);
    let e = edge as f64;
    let (x0, y0, size, radius) = (
        e * PLATE_INSET,
        e * PLATE_INSET,
        e * PLATE_EDGE,
        e * PLATE_RADIUS,
    );
    let drop = e * SHADOW_DROP;
    let (top, bottom, border) = if dark {
        (
            [0x4a, 0x4f, 0x5c],
            [0x2b, 0x2f, 0x38],
            [255.0, 255.0, 255.0, 0.16],
        )
    } else {
        (
            [0xf5, 0xf6, 0xf9],
            [0xd3, 0xd8, 0xe1],
            [0.0, 0.0, 0.0, 0.14],
        )
    };
    let line = (e / 64.0 * 1.5).max(1.0);
    let off = (edge.saturating_sub(inner)) / 2;
    let mut out = vec![0_u8; edge * edge * 4];
    for y in 0..edge {
        for x in 0..edge {
            let (px, py) = (x as f64 + 0.5, y as f64 + 0.5);
            let plate = coverage(px, py, x0, y0, size, radius);
            let shadow = 0.16 * coverage(px, py, x0, y0 + drop, size, radius) * (1.0 - plate);
            let inner_cov = coverage(
                px,
                py,
                x0 + line,
                y0 + line,
                size - 2.0 * line,
                (radius - line).max(0.0),
            );
            let ring = (plate - inner_cov).clamp(0.0, 1.0);
            let t = ((py - y0) / size).clamp(0.0, 1.0);
            // Colour and alpha of the plate, then the border over it, then the icon.
            let mut rgb = [0.0_f64; 3];
            for k in 0..3 {
                rgb[k] = mix(f64::from(top[k]), f64::from(bottom[k]), t);
                rgb[k] = mix(rgb[k], border[k], ring * border[3]);
            }
            let mut alpha = plate;
            let mut col = rgb;
            if shadow > 0.0 {
                // Shadow lies only outside the plate: black at `shadow` alpha.
                let total = alpha + shadow;
                if total > 0.0 {
                    for channel in &mut col {
                        *channel = (*channel * alpha) / total;
                    }
                }
                alpha = total.min(1.0);
            }
            if x >= off && y >= off && x < off + inner && y < off + inner {
                let i = ((y - off) * inner + (x - off)) * 4;
                let a = f64::from(icon[i + 3]) / 255.0;
                if a > 0.0 {
                    for k in 0..3 {
                        col[k] = mix(col[k], f64::from(icon[i + k]), a);
                    }
                    alpha = alpha + a * (1.0 - alpha);
                }
            }
            let o = (y * edge + x) * 4;
            out[o] = col[0].round().clamp(0.0, 255.0) as u8;
            out[o + 1] = col[1].round().clamp(0.0, 255.0) as u8;
            out[o + 2] = col[2].round().clamp(0.0, 255.0) as u8;
            out[o + 3] = (alpha * 255.0).round().clamp(0.0, 255.0) as u8;
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn px(buf: &[u8], edge: usize, x: usize, y: usize) -> [u8; 4] {
        let i = (y * edge + x) * 4;
        [buf[i], buf[i + 1], buf[i + 2], buf[i + 3]]
    }

    fn red_square(inner: usize) -> Vec<u8> {
        [200_u8, 20, 20, 255].repeat(inner * inner)
    }

    #[test]
    fn plate_has_transparent_corners_and_opaque_centre() {
        let edge = 64;
        let inner = inner_edge(edge);
        let out = wrap(&vec![0; inner * inner * 4], inner, edge, false);
        assert_eq!(px(&out, edge, 0, 0)[3], 0, "outside corner stays clear");
        assert_eq!(px(&out, edge, 32, 32)[3], 255);
        // The squircle corner is rounded: the plate corner pixel is not opaque.
        assert!(px(&out, edge, 4, 4)[3] < 200);
    }

    #[test]
    fn icon_sits_in_the_middle_and_plate_stays_visible_around_it() {
        let edge = 64;
        let inner = inner_edge(edge);
        let out = wrap(&red_square(inner), inner, edge, false);
        assert_eq!(px(&out, edge, 32, 32), [200, 20, 20, 255]);
        let near_edge = px(&out, edge, 8, 32);
        assert!(
            near_edge[0] > 200 && near_edge[1] > 200,
            "plate is light: {near_edge:?}"
        );
        assert!(inner < edge * 56 / 64, "icon is smaller than the plate");
    }

    #[test]
    fn dark_plate_is_darker_than_light() {
        let edge = 64;
        let inner = inner_edge(edge);
        let blank = vec![0; inner * inner * 4];
        let light = wrap(&blank, inner, edge, false);
        let dark = wrap(&blank, inner, edge, true);
        assert!(px(&dark, edge, 10, 32)[0] < px(&light, edge, 10, 32)[0] - 80);
    }

    #[test]
    fn shadow_falls_below_the_plate_only() {
        let edge = 128;
        let inner = inner_edge(edge);
        let out = wrap(&vec![0; inner * inner * 4], inner, edge, false);
        // Just below the plate (y0 + size = 4/64*128 + 112 = 120): faint dark pixel.
        let below = px(&out, edge, 64, 120);
        assert!(below[3] > 0 && below[3] < 80 && below[0] < 40, "{below:?}");
        assert_eq!(px(&out, edge, 64, 2)[3], 0, "nothing above the plate");
    }

    #[test]
    fn small_edges_do_not_panic() {
        for edge in [8_usize, 16, 22, 32, 48, 96, 128] {
            let inner = inner_edge(edge);
            let out = wrap(&red_square(inner), inner, edge, true);
            assert_eq!(out.len(), edge * edge * 4);
        }
    }
}
