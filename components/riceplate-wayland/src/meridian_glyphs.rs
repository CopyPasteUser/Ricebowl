//! Anti-aliased vector glyphs for the Meridian menu bar (S2).
//!
//! Glyphs are described in logical units and rasterized per physical pixel with
//! signed-distance coverage at the surface's paint scale, so they stay crisp on
//! HiDPI/fractional outputs instead of being upscaled pixel rectangles. No
//! bitmaps, no resident cache: a glyph costs one small bounding-box loop per
//! paint.

use crate::raster;

type P = (f32, f32);

/// One distance-field primitive in logical units.
#[derive(Debug, Clone)]
pub(crate) enum Shape {
    /// Capsule: line from `a` to `b`, stroke width `w`, round caps.
    Seg { a: P, b: P, w: f32 },
    /// Arc of radius `r` around `c` from angle `a0` to `a1` (radians, y down).
    Arc {
        c: P,
        r: f32,
        a0: f32,
        a1: f32,
        w: f32,
    },
    /// Filled disc.
    Disc { c: P, r: f32 },
    /// Filled rounded rectangle (`half` = half extents).
    RRect { c: P, half: P, r: f32 },
    /// Stroked rounded rectangle.
    RRectLine { c: P, half: P, r: f32, w: f32 },
    /// Filled polygon.
    Poly(Vec<P>),
    /// Lower half of a disc (bowl).
    HalfDisc { c: P, r: f32 },
}

fn len(p: P) -> f32 {
    (p.0 * p.0 + p.1 * p.1).sqrt()
}

fn sd_seg(p: P, a: P, b: P) -> f32 {
    let pa = (p.0 - a.0, p.1 - a.1);
    let ba = (b.0 - a.0, b.1 - a.1);
    let denom = ba.0 * ba.0 + ba.1 * ba.1;
    let h = if denom > 0.0 {
        ((pa.0 * ba.0 + pa.1 * ba.1) / denom).clamp(0.0, 1.0)
    } else {
        0.0
    };
    len((pa.0 - ba.0 * h, pa.1 - ba.1 * h))
}

fn sd_rrect(p: P, c: P, half: P, r: f32) -> f32 {
    let q = (
        (p.0 - c.0).abs() - half.0 + r,
        (p.1 - c.1).abs() - half.1 + r,
    );
    len((q.0.max(0.0), q.1.max(0.0))) + q.0.max(q.1).min(0.0) - r
}

fn sd_poly(p: P, v: &[P]) -> f32 {
    let n = v.len();
    if n < 3 {
        return f32::MAX;
    }
    let mut d = (p.0 - v[0].0).powi(2) + (p.1 - v[0].1).powi(2);
    let mut s = 1.0_f32;
    let mut j = n - 1;
    for i in 0..n {
        let e = (v[j].0 - v[i].0, v[j].1 - v[i].1);
        let w = (p.0 - v[i].0, p.1 - v[i].1);
        let ee = e.0 * e.0 + e.1 * e.1;
        let t = if ee > 0.0 {
            ((w.0 * e.0 + w.1 * e.1) / ee).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let b = (w.0 - e.0 * t, w.1 - e.1 * t);
        d = d.min(b.0 * b.0 + b.1 * b.1);
        let c1 = p.1 >= v[i].1;
        let c2 = p.1 < v[j].1;
        let c3 = e.0 * w.1 > e.1 * w.0;
        if (c1 && c2 && c3) || (!c1 && !c2 && !c3) {
            s = -s;
        }
        j = i;
    }
    s * d.sqrt()
}

impl Shape {
    fn dist(&self, p: P) -> f32 {
        match self {
            Self::Seg { a, b, w } => sd_seg(p, *a, *b) - w / 2.0,
            Self::Arc { c, r, a0, a1, w } => {
                let ang = (p.1 - c.1).atan2(p.0 - c.0);
                // Clamp the angle into [a0, a1], wrapping so the shorter way wins.
                let mid = (a0 + a1) / 2.0;
                let mut da = ang - mid;
                while da > std::f32::consts::PI {
                    da -= std::f32::consts::TAU;
                }
                while da < -std::f32::consts::PI {
                    da += std::f32::consts::TAU;
                }
                let half = (a1 - a0) / 2.0;
                let clamped = mid + da.clamp(-half, half);
                let q = (c.0 + r * clamped.cos(), c.1 + r * clamped.sin());
                len((p.0 - q.0, p.1 - q.1)) - w / 2.0
            }
            Self::Disc { c, r } => len((p.0 - c.0, p.1 - c.1)) - r,
            Self::RRect { c, half, r } => sd_rrect(p, *c, *half, *r),
            Self::RRectLine { c, half, r, w } => sd_rrect(p, *c, *half, *r).abs() - w / 2.0,
            Self::Poly(v) => sd_poly(p, v),
            Self::HalfDisc { c, r } => (len((p.0 - c.0, p.1 - c.1)) - r).max(c.1 - p.1),
        }
    }

    fn bounds(&self) -> (f32, f32, f32, f32) {
        let pad = 2.0;
        match self {
            Self::Seg { a, b, w } => (
                a.0.min(b.0) - w - pad,
                a.1.min(b.1) - w - pad,
                a.0.max(b.0) + w + pad,
                a.1.max(b.1) + w + pad,
            ),
            Self::Arc { c, r, w, .. } => (
                c.0 - r - w - pad,
                c.1 - r - w - pad,
                c.0 + r + w + pad,
                c.1 + r + w + pad,
            ),
            Self::Disc { c, r } | Self::HalfDisc { c, r } => {
                (c.0 - r - pad, c.1 - r - pad, c.0 + r + pad, c.1 + r + pad)
            }
            Self::RRect { c, half, .. } => (
                c.0 - half.0 - pad,
                c.1 - half.1 - pad,
                c.0 + half.0 + pad,
                c.1 + half.1 + pad,
            ),
            Self::RRectLine { c, half, w, .. } => (
                c.0 - half.0 - w - pad,
                c.1 - half.1 - w - pad,
                c.0 + half.0 + w + pad,
                c.1 + half.1 + w + pad,
            ),
            Self::Poly(v) => {
                let mut b = (f32::MAX, f32::MAX, f32::MIN, f32::MIN);
                for p in v {
                    b = (b.0.min(p.0), b.1.min(p.1), b.2.max(p.0), b.3.max(p.1));
                }
                (b.0 - pad, b.1 - pad, b.2 + pad, b.3 + pad)
            }
        }
    }
}

impl Shape {
    /// The shape scaled by `k` around `o`.
    pub(crate) fn scaled(&self, k: f32, o: P) -> Shape {
        let m = |p: &P| (o.0 + (p.0 - o.0) * k, o.1 + (p.1 - o.1) * k);
        match self {
            Self::Seg { a, b, w } => Self::Seg {
                a: m(a),
                b: m(b),
                w: w * k,
            },
            Self::Arc { c, r, a0, a1, w } => Self::Arc {
                c: m(c),
                r: r * k,
                a0: *a0,
                a1: *a1,
                w: w * k,
            },
            Self::Disc { c, r } => Self::Disc { c: m(c), r: r * k },
            Self::RRect { c, half, r } => Self::RRect {
                c: m(c),
                half: (half.0 * k, half.1 * k),
                r: r * k,
            },
            Self::RRectLine { c, half, r, w } => Self::RRectLine {
                c: m(c),
                half: (half.0 * k, half.1 * k),
                r: r * k,
                w: w * k,
            },
            Self::Poly(v) => Self::Poly(v.iter().map(m).collect()),
            Self::HalfDisc { c, r } => Self::HalfDisc { c: m(c), r: r * k },
        }
    }
}

impl Layers {
    pub(crate) fn scaled(&self, k: f32, o: P) -> Layers {
        Layers {
            ink: self.ink.iter().map(|s| s.scaled(k, o)).collect(),
            dim: self.dim.iter().map(|s| s.scaled(k, o)).collect(),
        }
    }
}

/// Sun glyph for the brightness HUD: disc plus eight rays.
pub(crate) fn sun_shapes(cx: f32, cy: f32) -> Vec<Shape> {
    let mut shapes = vec![Shape::Disc {
        c: (cx, cy),
        r: 3.2,
    }];
    for i in 0..8 {
        let a = deg(45.0 * i as f32);
        let (s, c) = a.sin_cos();
        shapes.push(Shape::Seg {
            a: (cx + c * 5.6, cy + s * 5.6),
            b: (cx + c * 7.6, cy + s * 7.6),
            w: 1.5,
        });
    }
    shapes
}

/// Gauge for the power mode: the needle points at saving, balanced or fast.
pub(crate) fn gauge_shapes(cx: f32, cy: f32, mode: Option<crate::power_mode::Mode>) -> Vec<Shape> {
    use crate::power_mode::Mode;
    let c = (cx, cy + 1.6);
    let mut shapes = vec![
        Shape::Arc {
            c,
            r: 7.0,
            a0: deg(150.0),
            a1: deg(390.0),
            w: 1.5,
        },
        Shape::Disc { c, r: 1.7 },
    ];
    let angle = mode.map(|mode| match mode {
        Mode::Saver => 208.0,
        Mode::Balanced => 270.0,
        Mode::Performance => 332.0,
    });
    if let Some(angle) = angle {
        let (sin, cos) = deg(angle).sin_cos();
        shapes.push(Shape::Seg {
            a: c,
            b: (c.0 + cos * 4.8, c.1 + sin * 4.8),
            w: 1.5,
        });
    }
    shapes
}

/// Paint the union of `shapes` in `color` (ARGB, straight alpha of the colour is
/// honoured) with `alpha` extra opacity (0..=1). Coordinates are logical; the
/// current raster paint scale maps them to buffer pixels.
pub(crate) fn paint(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    shapes: &[Shape],
    color: u32,
    alpha: f32,
) {
    if shapes.is_empty() || width == 0 || height == 0 {
        return;
    }
    // Like every raster primitive, `width`/`height` are the logical surface size.
    let scale = raster::paint_scale();
    let f = raster::paint_factor().max(0.25);
    let width = raster::scale_len(width, scale);
    let height = raster::scale_len(height, scale);
    let stride = width as usize * 4;
    if canvas.len() < stride {
        return;
    }
    let rows = (canvas.len() / stride).min(height as usize);
    let mut bb = (f32::MAX, f32::MAX, f32::MIN, f32::MIN);
    for shape in shapes {
        let b = shape.bounds();
        bb = (bb.0.min(b.0), bb.1.min(b.1), bb.2.max(b.2), bb.3.max(b.3));
    }
    let x0 = ((bb.0 * f).floor().max(0.0)) as usize;
    let y0 = ((bb.1 * f).floor().max(0.0)) as usize;
    let x1 = ((bb.2 * f).ceil().max(0.0) as usize).min(width as usize);
    let y1 = ((bb.3 * f).ceil().max(0.0) as usize).min(rows);
    let src_a = f32::from(((color >> 24) & 0xff) as u8) / 255.0 * alpha.clamp(0.0, 1.0);
    let sc = [
        f32::from((color & 0xff) as u8),
        f32::from(((color >> 8) & 0xff) as u8),
        f32::from(((color >> 16) & 0xff) as u8),
    ];
    for py in y0..y1 {
        let mut px = x0;
        while px < x1 {
            let p = ((px as f32 + 0.5) / f, (py as f32 + 0.5) / f);
            let mut d = f32::MAX;
            for shape in shapes {
                d = d.min(shape.dist(p));
            }
            let cov = (0.5 - d * f).clamp(0.0, 1.0);
            // A distance changes by at most one pixel per pixel, so this many
            // pixels from here on share the same full or empty coverage.
            let run = ((d * f).abs() - 0.52).max(0.0) as usize + 1;
            let end = px.saturating_add(run).min(x1);
            let start = std::mem::replace(&mut px, end);
            if cov <= 0.0 {
                continue;
            }
            let a = cov * src_a;
            let span = &mut canvas[py * stride + start * 4..py * stride + end * 4];
            let src = [sc[0], sc[1], sc[2], 255.0];
            if a >= 1.0 {
                let solid = src.map(|c| c as u8);
                span.chunks_exact_mut(4)
                    .for_each(|dst| dst.copy_from_slice(&solid));
                continue;
            }
            let (keep, add) = (1.0 - a, src.map(|c| c * a + 0.5));
            for dst in span.chunks_exact_mut(4) {
                for k in 0..4 {
                    dst[k] = (f32::from(dst[k]) * keep + add[k]) as u8;
                }
            }
        }
    }
}

// ---- glyph builders (logical coordinates, centred on (cx, cy)) -------------

fn deg(d: f32) -> f32 {
    d.to_radians()
}

/// Real state of the Wi-Fi item; the caller maps NetworkManager data onto it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum WifiGlyph {
    /// Associated: strength 1..=3 bars lit.
    Connected(u8),
    /// Associated through a non-wireless link (Ethernet) or strength unknown.
    Linked,
    /// Radio on, scanning/associating.
    Connecting,
    /// Radio on, not associated.
    Disconnected,
    /// Radio switched off.
    Off,
    /// No Wi-Fi adapter / NetworkManager unavailable.
    NoAdapter,
}

/// Map a `/proc/net/wireless` link-quality value (0..=70) to 1..=3 lit bars.
pub(crate) fn wifi_bars_from_quality(quality: u16) -> u8 {
    match quality {
        0..=17 => 1,
        18..=40 => 2,
        _ => 3,
    }
}

/// Parse the first wireless interface of `/proc/net/wireless` into a link
/// quality; `None` when there is no wireless interface.
pub(crate) fn parse_wireless_quality(text: &str) -> Option<u16> {
    text.lines().skip(2).find_map(|line| {
        let (iface, rest) = line.split_once(':')?;
        if iface.trim().is_empty() {
            return None;
        }
        let quality = rest.split_whitespace().nth(1)?;
        let quality = quality.trim_end_matches('.');
        quality
            .parse::<f32>()
            .ok()
            .map(|q| q.clamp(0.0, 70.0) as u16)
    })
}

/// Current link quality from procfs (cheap, no subprocess).
pub(crate) fn current_wifi_quality() -> Option<u16> {
    let text = std::fs::read_to_string("/proc/net/wireless").ok()?;
    parse_wireless_quality(&text)
}

/// `(shapes, alpha_of_dim_part)` pairs: first list drawn at full ink, second dim.
pub(crate) struct Layers {
    pub ink: Vec<Shape>,
    pub dim: Vec<Shape>,
}

pub(crate) fn wifi_layers(cx: f32, cy: f32, state: WifiGlyph) -> Layers {
    let origin = (cx, cy + 5.0);
    let arc = |r: f32| Shape::Arc {
        c: origin,
        r,
        a0: deg(-90.0 - 42.0),
        a1: deg(-90.0 + 42.0),
        w: 1.7,
    };
    let dot = Shape::Disc {
        c: (cx, cy + 4.6),
        r: 1.25,
    };
    let radii = [4.2_f32, 7.4, 10.6];
    let mut ink = Vec::new();
    let mut dim = Vec::new();
    match state {
        WifiGlyph::Connected(n) => {
            ink.push(dot);
            for (i, r) in radii.iter().enumerate() {
                if (i as u8) < n.clamp(1, 3) {
                    ink.push(arc(*r));
                } else {
                    dim.push(arc(*r));
                }
            }
        }
        WifiGlyph::Linked => {
            // Wired link: two opposed arrows.
            ink.push(Shape::Seg {
                a: (cx - 6.0, cy - 2.2),
                b: (cx + 6.0, cy - 2.2),
                w: 1.5,
            });
            ink.push(Shape::Seg {
                a: (cx + 3.2, cy - 4.8),
                b: (cx + 6.0, cy - 2.2),
                w: 1.5,
            });
            ink.push(Shape::Seg {
                a: (cx - 6.0, cy + 2.2),
                b: (cx + 6.0, cy + 2.2),
                w: 1.5,
            });
            ink.push(Shape::Seg {
                a: (cx - 3.2, cy + 4.8),
                b: (cx - 6.0, cy + 2.2),
                w: 1.5,
            });
        }
        WifiGlyph::Connecting => {
            // Hollow dot = "associating": distinct from a one-bar connection.
            ink.push(Shape::Arc {
                c: (cx, cy + 4.6),
                r: 1.5,
                a0: 0.0,
                a1: std::f32::consts::TAU - 0.001,
                w: 1.0,
            });
            ink.push(arc(radii[0]));
            dim.push(arc(radii[1]));
            dim.push(arc(radii[2]));
        }
        WifiGlyph::Disconnected => {
            dim.push(dot);
            for r in radii {
                dim.push(arc(r));
            }
        }
        WifiGlyph::Off | WifiGlyph::NoAdapter => {
            dim.push(dot);
            for r in radii {
                dim.push(arc(r));
            }
            ink.push(Shape::Seg {
                a: (cx - 6.5, cy - 6.0),
                b: (cx + 6.5, cy + 6.5),
                w: 1.6,
            });
        }
    }
    Layers { ink, dim }
}

pub(crate) fn bluetooth_layers(cx: f32, cy: f32, on: bool) -> Layers {
    let pts = [
        (cx - 3.6, cy - 3.2),
        (cx + 3.4, cy + 3.0),
        (cx, cy + 6.0),
        (cx, cy - 6.0),
        (cx + 3.4, cy - 3.0),
        (cx - 3.6, cy + 3.2),
    ];
    let mut shapes: Vec<Shape> = pts
        .windows(2)
        .map(|w| Shape::Seg {
            a: w[0],
            b: w[1],
            w: 1.5,
        })
        .collect();
    if on {
        Layers {
            ink: shapes,
            dim: Vec::new(),
        }
    } else {
        let slash = Shape::Seg {
            a: (cx - 6.0, cy - 6.5),
            b: (cx + 6.0, cy + 6.5),
            w: 1.6,
        };
        let ink = vec![slash];
        shapes.shrink_to_fit();
        Layers { ink, dim: shapes }
    }
}

pub(crate) fn audio_layers(cx: f32, cy: f32, level: u16, muted: bool, available: bool) -> Layers {
    let body = Shape::Poly(vec![
        (cx - 7.0, cy - 2.4),
        (cx - 4.2, cy - 2.4),
        (cx - 0.6, cy - 5.4),
        (cx - 0.6, cy + 5.4),
        (cx - 4.2, cy + 2.4),
        (cx - 7.0, cy + 2.4),
    ]);
    let wave = |r: f32| Shape::Arc {
        c: (cx - 0.6, cy),
        r,
        a0: deg(-42.0),
        a1: deg(42.0),
        w: 1.5,
    };
    let mut ink = vec![body];
    let mut dim = Vec::new();
    if !available {
        dim = std::mem::take(&mut ink);
        ink.push(Shape::Seg {
            a: (cx - 6.5, cy - 6.0),
            b: (cx + 6.5, cy + 6.5),
            w: 1.6,
        });
    } else if muted {
        ink.push(Shape::Seg {
            a: (cx + 2.4, cy - 2.6),
            b: (cx + 7.0, cy + 2.6),
            w: 1.5,
        });
        ink.push(Shape::Seg {
            a: (cx + 7.0, cy - 2.6),
            b: (cx + 2.4, cy + 2.6),
            w: 1.5,
        });
    } else {
        for (threshold, r) in [(1_u16, 3.4_f32), (40, 5.9), (75, 8.4)] {
            if level >= threshold {
                ink.push(wave(r));
            } else {
                dim.push(wave(r));
            }
        }
    }
    Layers { ink, dim }
}

/// Battery body at logical `x`,`y` (top-left of the 20x10 body incl. terminal).
/// Returns (outline+terminal, fill, bolt).
pub(crate) struct BatteryLayers {
    pub outline: Vec<Shape>,
    pub fill: Vec<Shape>,
    pub bolt: Vec<Shape>,
}

pub(crate) fn battery_layers(x: f32, y: f32, pct: u8, charging: bool) -> BatteryLayers {
    let body_c = (x + 9.5, y + 5.0);
    let outline = vec![
        Shape::RRectLine {
            c: body_c,
            half: (9.5, 5.0),
            r: 2.6,
            w: 1.1,
        },
        Shape::RRect {
            c: (x + 20.6, y + 5.0),
            half: (0.9, 2.0),
            r: 0.8,
        },
    ];
    let inner_w = 15.6 * f32::from(pct.min(100)) / 100.0;
    let mut fill = Vec::new();
    if inner_w > 0.4 {
        let half_w = (inner_w / 2.0).max(0.6);
        fill.push(Shape::RRect {
            c: (x + 2.0 + half_w, y + 5.0),
            half: (half_w, 3.0),
            r: 1.2_f32.min(half_w),
        });
    }
    let mut bolt = Vec::new();
    if charging {
        let c = (x + 9.5, y + 5.0);
        bolt.push(Shape::Poly(vec![
            (c.0 + 1.0, c.1 - 4.4),
            (c.0 - 3.0, c.1 + 0.6),
            (c.0 - 0.3, c.1 + 0.6),
            (c.0 - 1.0, c.1 + 4.4),
            (c.0 + 3.0, c.1 - 0.8),
            (c.0 + 0.3, c.1 - 0.8),
        ]));
    }
    BatteryLayers {
        outline,
        fill,
        bolt,
    }
}

pub(crate) fn spotlight_shapes(cx: f32, cy: f32) -> Vec<Shape> {
    vec![
        Shape::Arc {
            c: (cx - 1.5, cy - 1.5),
            r: 4.4,
            a0: 0.0,
            a1: std::f32::consts::TAU - 0.001,
            w: 1.6,
        },
        Shape::Seg {
            a: (cx + 1.8, cy + 1.8),
            b: (cx + 5.6, cy + 5.6),
            w: 1.8,
        },
    ]
}

pub(crate) fn control_center_shapes(cx: f32, cy: f32) -> (Vec<Shape>, Vec<Shape>) {
    let line = vec![
        Shape::RRectLine {
            c: (cx, cy - 3.6),
            half: (6.4, 2.6),
            r: 2.6,
            w: 1.2,
        },
        Shape::RRectLine {
            c: (cx, cy + 3.6),
            half: (6.4, 2.6),
            r: 2.6,
            w: 1.2,
        },
    ];
    let knobs = vec![
        Shape::Disc {
            c: (cx + 3.8, cy - 3.6),
            r: 1.9,
        },
        Shape::Disc {
            c: (cx - 3.8, cy + 3.6),
            r: 1.9,
        },
    ];
    (line, knobs)
}

pub(crate) fn ricebowl_shapes(cx: f32, cy: f32) -> Vec<Shape> {
    vec![
        Shape::HalfDisc {
            c: (cx, cy - 0.5),
            r: 6.4,
        },
        Shape::Seg {
            a: (cx - 6.4, cy - 0.6),
            b: (cx + 6.4, cy - 0.6),
            w: 1.2,
        },
        Shape::Disc {
            c: (cx - 2.0, cy - 3.6),
            r: 1.0,
        },
        Shape::Disc {
            c: (cx + 1.0, cy - 5.0),
            r: 1.0,
        },
        Shape::Disc {
            c: (cx + 3.0, cy - 3.0),
            r: 0.9,
        },
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    fn canvas(w: u32, h: u32) -> Vec<u8> {
        vec![0; (w * h * 4) as usize]
    }

    fn lit(c: &[u8]) -> usize {
        c.chunks_exact(4).filter(|p| p[3] > 0).count()
    }

    fn partial(c: &[u8]) -> usize {
        c.chunks_exact(4).filter(|p| p[3] > 8 && p[3] < 247).count()
    }

    fn render(layers: &Layers, scale120: u32) -> Vec<u8> {
        let (pw, ph) = raster::buffer_size((40, 24), scale120);
        let mut c = canvas(pw, ph);
        raster::with_paint_scale(scale120, || {
            paint(&mut c, 40, 24, &layers.ink, 0xffff_ffff, 1.0);
            paint(&mut c, 40, 24, &layers.dim, 0xffff_ffff, 0.35);
        });
        c
    }

    #[test]
    fn glyphs_are_antialiased_not_blocky() {
        for scale in [120, 150, 240] {
            let c = render(&wifi_layers(20.0, 12.0, WifiGlyph::Connected(3)), scale);
            assert!(lit(&c) > 20, "wifi must draw at scale {scale}");
            assert!(
                partial(&c) * 4 > lit(&c),
                "edges must carry partial coverage at scale {scale}"
            );
        }
    }

    #[test]
    fn higher_scale_draws_proportionally_more_pixels() {
        let one = lit(&render(
            &wifi_layers(20.0, 12.0, WifiGlyph::Connected(3)),
            120,
        ));
        let two = lit(&render(
            &wifi_layers(20.0, 12.0, WifiGlyph::Connected(3)),
            240,
        ));
        assert!(
            two > one * 3,
            "2x output has ~4x the pixels ({one} vs {two})"
        );
    }

    #[test]
    fn wifi_states_are_visibly_distinct() {
        let states = [
            WifiGlyph::Connected(3),
            WifiGlyph::Connected(1),
            WifiGlyph::Linked,
            WifiGlyph::Connecting,
            WifiGlyph::Disconnected,
            WifiGlyph::Off,
        ];
        let rendered: Vec<Vec<u8>> = states
            .iter()
            .map(|s| render(&wifi_layers(20.0, 12.0, *s), 120))
            .collect();
        for i in 0..rendered.len() {
            for j in i + 1..rendered.len() {
                assert_ne!(
                    rendered[i], rendered[j],
                    "{:?} vs {:?}",
                    states[i], states[j]
                );
            }
        }
    }

    #[test]
    fn battery_charging_adds_bolt_and_level_changes_fill() {
        let draw = |pct, charging| {
            let (w, h) = (40, 24);
            let mut c = canvas(w, h);
            let l = battery_layers(8.0, 7.0, pct, charging);
            paint(&mut c, w, h, &l.outline, 0xffff_ffff, 1.0);
            paint(&mut c, w, h, &l.fill, 0xff30_d158, 1.0);
            paint(&mut c, w, h, &l.bolt, 0xff00_0000, 1.0);
            c
        };
        assert_ne!(draw(50, false), draw(50, true), "charging shows a bolt");
        assert_ne!(draw(20, false), draw(80, false), "fill follows the level");
        assert!(battery_layers(0.0, 0.0, 0, false).fill.is_empty());
        assert!(battery_layers(0.0, 0.0, 50, false).bolt.is_empty());
    }

    #[test]
    fn audio_muted_and_unavailable_differ_from_levels() {
        let r = |lvl, muted, avail| render(&audio_layers(20.0, 12.0, lvl, muted, avail), 120);
        assert_ne!(r(80, false, true), r(80, true, true));
        assert_ne!(r(0, false, true), r(80, false, true));
        assert_ne!(r(80, false, true), r(80, false, false));
    }

    #[test]
    fn wireless_quality_parser_and_bars() {
        let text =
            "Inter-| sta-|   Quality        |   Discarded packets               | Missed | WE\n \
face | tus | link level noise |  nwid  crypt   frag  retry   misc | beacon | 22\n \
wlan0: 0000   52.  -58.  -256        0      0      0      0     90        0\n";
        assert_eq!(parse_wireless_quality(text), Some(52));
        assert_eq!(parse_wireless_quality("a\nb\n"), None);
        assert_eq!(wifi_bars_from_quality(10), 1);
        assert_eq!(wifi_bars_from_quality(30), 2);
        assert_eq!(wifi_bars_from_quality(60), 3);
    }

    #[test]
    fn paint_clips_and_never_panics_on_tiny_or_short_buffers() {
        let layers = wifi_layers(1.0, 1.0, WifiGlyph::Connected(3));
        let mut tiny = canvas(4, 4);
        paint(&mut tiny, 4, 4, &layers.ink, 0xffff_ffff, 1.0);
        let mut short = vec![0_u8; 10];
        paint(&mut short, 40, 24, &layers.ink, 0xffff_ffff, 1.0);
        paint(&mut [], 0, 0, &layers.ink, 0xffff_ffff, 1.0);
    }
}
