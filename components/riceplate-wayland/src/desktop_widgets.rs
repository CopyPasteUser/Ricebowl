//! Rich desktop widgets declared by a recipe (`composition.widgets`): an
//! analog or digital clock, a month calendar and a battery + system load
//! card. Painting only, on the widget's own transparent layer surface, so
//! the translucent card blends with the wallpaper in the compositor.
//!
//! Power: nothing here owns a timer. The shell repaints widgets on its
//! existing minute tick (no second hand); load and memory are two small
//! /proc reads per minute, battery comes from the shell's own sample.

use crate::power::PowerStatus;
use crate::raster::paint_factor;
use crate::recipe::PanelStyle;
use crate::ui_language::{self, t};
use crate::widget_data::{self, Glyph, MediaState, WeatherView};
use crate::{draw_rice_text, rice_text_width};
use chrono::{DateTime, Datelike, Local, NaiveDate, Timelike};

mod cobalt;
mod comic;
mod luna;

pub use crate::recipe::WidgetStyle;

/// The look the rice chose for its widgets (Meridian when it is silent).
fn widget_style(style: &PanelStyle) -> WidgetStyle {
    style
        .composition
        .as_ref()
        .map_or(WidgetStyle::Meridian, |composition| {
            composition.widget_style
        })
}

/// Linear blend of two ARGB colours, `t` = 0 gives `a`, 1 gives `b`.
fn mix(a: u32, b: u32, t: f32) -> u32 {
    let t = t.clamp(0.0, 1.0);
    let channel = |shift: u32| {
        let (x, y) = (((a >> shift) & 0xff) as f32, ((b >> shift) & 0xff) as f32);
        ((x + (y - x) * t).round() as u32) << shift
    };
    channel(24) | channel(16) | channel(8) | channel(0)
}

/// Signed distance to a rounded rectangle (negative inside).
fn rr_sdf(px: f32, py: f32, (x, y, w, h): (f32, f32, f32, f32), r: f32) -> f32 {
    let r = r.min(w / 2.0).min(h / 2.0).max(0.0);
    let qx = (px - (x + w / 2.0)).abs() - (w / 2.0 - r);
    let qy = (py - (y + h / 2.0)).abs() - (h / 2.0 - r);
    (qx.max(0.0).powi(2) + qy.max(0.0).powi(2)).sqrt() + qx.max(qy).min(0.0) - r
}

/// What the widgets show; sampled by the shell before each repaint.
#[derive(Debug, Clone, Copy)]
pub struct Sample {
    pub now: DateTime<Local>,
    pub power: PowerStatus,
    /// 1-minute load average as a share of the CPUs, 0..=100.
    pub load: Option<u8>,
    /// Memory in use (total minus available), 0..=100.
    pub memory: Option<u8>,
}

impl Sample {
    pub fn read(now: DateTime<Local>, power: PowerStatus) -> Self {
        let cpus = std::thread::available_parallelism().map_or(1, |n| n.get()) as f32;
        let load = std::fs::read_to_string("/proc/loadavg")
            .ok()
            .and_then(|text| parse_load(&text, cpus));
        let memory = std::fs::read_to_string("/proc/meminfo")
            .ok()
            .and_then(|text| parse_memory(&text));
        Self {
            now,
            power,
            load,
            memory,
        }
    }
}

pub fn parse_load(text: &str, cpus: f32) -> Option<u8> {
    let one: f32 = text.split_whitespace().next()?.parse().ok()?;
    (one.is_finite() && one >= 0.0)
        .then(|| ((one / cpus.max(1.0)) * 100.0).round().min(100.0) as u8)
}

pub fn parse_memory(text: &str) -> Option<u8> {
    let field = |name: &str| -> Option<f64> {
        text.lines()
            .find(|line| line.starts_with(name))?
            .split_whitespace()
            .nth(1)?
            .parse()
            .ok()
    };
    let total = field("MemTotal:")?;
    let available = field("MemAvailable:")?;
    (total > 0.0).then(|| {
        (((total - available) / total) * 100.0)
            .round()
            .clamp(0.0, 100.0) as u8
    })
}

#[derive(Debug, Clone, Copy)]
struct Palette {
    card: u32,
    face: u32,
    text: u32,
    dim: u32,
    hand: u32,
    accent: u32,
    track: u32,
}

fn palette(style: &PanelStyle) -> Palette {
    let bg = style.background;
    let luma = ((bg >> 16) & 0xff) * 3 + ((bg >> 8) & 0xff) * 6 + (bg & 0xff);
    let accent = 0xff00_0000 | (style.active & 0x00ff_ffff);
    if luma < 1280 {
        Palette {
            card: 0xb81c_1c1e,
            face: 0xff2c_2c2e,
            text: 0xffff_ffff,
            dim: 0xff98_989d,
            hand: 0xffff_ffff,
            accent,
            track: 0x40ff_ffff,
        }
    } else {
        Palette {
            card: 0xd0f5_f5f7,
            face: 0xffff_ffff,
            text: 0xff1d_1d1f,
            dim: 0xff86_868b,
            hand: 0xff1d_1d1f,
            accent,
            track: 0x2800_0000,
        }
    }
}

/// Today in the calendar and the clock's centre: a warm original accent
/// that reads on both light and dark cards.
const TODAY: u32 = 0xffff_453a;
const CENTRE: u32 = 0xffff_9f0a;

/// Physical-pixel canvas with premultiplied "over" blending.
struct Pix<'a> {
    buf: &'a mut [u8],
    w: usize,
    h: usize,
    k: f32,
}

impl Pix<'_> {
    fn blend(&mut self, x: usize, y: usize, color: u32, coverage: f32) {
        if x >= self.w || y >= self.h || coverage <= 0.0 {
            return;
        }
        let a = (color >> 24) as f32 / 255.0 * coverage.min(1.0);
        let at = (y * self.w + x) * 4;
        let src = [color & 0xff, (color >> 8) & 0xff, (color >> 16) & 0xff];
        for (i, channel) in src.iter().enumerate() {
            let d = f32::from(self.buf[at + i]);
            self.buf[at + i] = (*channel as f32 * a + d * (1.0 - a)).round() as u8;
        }
        let da = f32::from(self.buf[at + 3]) / 255.0;
        self.buf[at + 3] = ((a + da * (1.0 - a)) * 255.0).round() as u8;
    }

    /// Fill where `inside(px, py)` returns a signed distance (negative inside).
    fn fill(&mut self, bounds: (f32, f32, f32, f32), color: u32, sdf: impl Fn(f32, f32) -> f32) {
        let k = self.k;
        let (x0, y0) = (
            (bounds.0 * k).floor().max(0.0) as usize,
            (bounds.1 * k).floor().max(0.0) as usize,
        );
        let x1 = ((bounds.2 * k).ceil() as usize).min(self.w);
        let y1 = ((bounds.3 * k).ceil() as usize).min(self.h);
        for py in y0..y1 {
            for px in x0..x1 {
                let d = sdf((px as f32 + 0.5) / k, (py as f32 + 0.5) / k) * k;
                self.blend(px, py, color, 0.5 - d);
            }
        }
    }

    /// Like `fill`, with a per-pixel colour (logical coordinates).
    fn fill_shaded(
        &mut self,
        bounds: (f32, f32, f32, f32),
        sdf: impl Fn(f32, f32) -> f32,
        shade: impl Fn(f32, f32) -> u32,
    ) {
        let k = self.k;
        let (x0, y0) = (
            (bounds.0 * k).floor().max(0.0) as usize,
            (bounds.1 * k).floor().max(0.0) as usize,
        );
        let x1 = ((bounds.2 * k).ceil() as usize).min(self.w);
        let y1 = ((bounds.3 * k).ceil() as usize).min(self.h);
        for py in y0..y1 {
            for px in x0..x1 {
                let (lx, ly) = ((px as f32 + 0.5) / k, (py as f32 + 0.5) / k);
                let d = sdf(lx, ly) * k;
                if d < 0.5 {
                    self.blend(px, py, shade(lx, ly), 0.5 - d);
                }
            }
        }
    }

    fn disc(&mut self, cx: f32, cy: f32, r: f32, color: u32) {
        self.fill(
            (cx - r - 1.0, cy - r - 1.0, cx + r + 1.0, cy + r + 1.0),
            color,
            |x, y| ((x - cx).powi(2) + (y - cy).powi(2)).sqrt() - r,
        );
    }

    fn round_rect(&mut self, (x, y, w, h): (f32, f32, f32, f32), r: f32, color: u32) {
        self.fill(
            (x - 1.0, y - 1.0, x + w + 1.0, y + h + 1.0),
            color,
            |px, py| {
                let qx = (px - (x + w / 2.0)).abs() - (w / 2.0 - r);
                let qy = (py - (y + h / 2.0)).abs() - (h / 2.0 - r);
                (qx.max(0.0).powi(2) + qy.max(0.0).powi(2)).sqrt() + qx.max(qy).min(0.0) - r
            },
        );
    }

    /// A filled convex polygon (any winding), anti-aliased.
    fn polygon(&mut self, points: &[(f32, f32)], color: u32) {
        let n = points.len();
        if n < 3 {
            return;
        }
        let area: f32 = (0..n)
            .map(|i| {
                let (a, b) = (points[i], points[(i + 1) % n]);
                a.0 * b.1 - b.0 * a.1
            })
            .sum();
        let sign = if area >= 0.0 { 1.0 } else { -1.0 };
        let edges: Vec<((f32, f32), (f32, f32))> = (0..n)
            .map(|i| {
                let (a, b) = (points[i], points[(i + 1) % n]);
                let (dx, dy) = (b.0 - a.0, b.1 - a.1);
                let len = (dx * dx + dy * dy).sqrt().max(1e-6);
                // Outward normal for the polygon's winding.
                (a, (sign * dy / len, -sign * dx / len))
            })
            .collect();
        let bounds = points
            .iter()
            .fold((f32::MAX, f32::MAX, f32::MIN, f32::MIN), |b, p| {
                (b.0.min(p.0), b.1.min(p.1), b.2.max(p.0), b.3.max(p.1))
            });
        self.fill(
            (
                bounds.0 - 1.0,
                bounds.1 - 1.0,
                bounds.2 + 1.0,
                bounds.3 + 1.0,
            ),
            color,
            |x, y| {
                edges
                    .iter()
                    .map(|(a, nrm)| (x - a.0) * nrm.0 + (y - a.1) * nrm.1)
                    .fold(f32::MIN, f32::max)
            },
        );
    }

    /// A line with round caps from (ax, ay) to (bx, by).
    fn stroke(&mut self, (ax, ay): (f32, f32), (bx, by): (f32, f32), width: f32, color: u32) {
        let r = width / 2.0;
        let bounds = (
            ax.min(bx) - r - 1.0,
            ay.min(by) - r - 1.0,
            ax.max(bx) + r + 1.0,
            ay.max(by) + r + 1.0,
        );
        let (dx, dy) = (bx - ax, by - ay);
        let len2 = (dx * dx + dy * dy).max(1e-6);
        self.fill(bounds, color, |x, y| {
            let s = (((x - ax) * dx + (y - ay) * dy) / len2).clamp(0.0, 1.0);
            ((x - ax - s * dx).powi(2) + (y - ay - s * dy).powi(2)).sqrt() - r
        });
    }
}

fn text(
    canvas: &mut [u8],
    size: (u32, u32),
    x: u32,
    y: u32,
    value: &str,
    color: u32,
    style: &PanelStyle,
) {
    draw_rice_text(canvas, size.0, size.1, x, y, value, color, style);
}

fn centred(
    canvas: &mut [u8],
    size: (u32, u32),
    cx: u32,
    y: u32,
    value: &str,
    color: u32,
    style: &PanelStyle,
) {
    let x = cx.saturating_sub(rice_text_width(value, style) / 2);
    text(canvas, size, x, y, value, color, style);
}

fn card(canvas: &mut [u8], size: (u32, u32), colors: &Palette) {
    canvas.fill(0);
    pix(canvas, size).round_rect((0.0, 0.0, size.0 as f32, size.1 as f32), 22.0, colors.card);
}

fn pix(canvas: &mut [u8], size: (u32, u32)) -> Pix<'_> {
    let k = paint_factor();
    let h = (size.1 as f32 * k).ceil() as usize;
    let w = (canvas.len() / 4) / h.max(1);
    Pix {
        buf: canvas,
        w,
        h,
        k,
    }
}

pub fn paint_analog(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    match widget_style(style) {
        WidgetStyle::Luna => return luna::analog(canvas, size, sample, style),
        WidgetStyle::Cobalt => return cobalt::analog(canvas, size, sample, style),
        WidgetStyle::Comic => return comic::analog(canvas, size, sample, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let (cx, cy) = (size.0 as f32 / 2.0, size.1 as f32 / 2.0);
    let r = cx.min(cy) - 12.0;
    {
        let mut p = pix(canvas, size);
        p.disc(cx, cy, r, colors.face);
        for tick in 0..60 {
            let angle = tick as f32 * std::f32::consts::TAU / 60.0;
            let (s, c) = angle.sin_cos();
            if tick % 5 != 0 {
                let (outer, inner) = (r - 4.0, r - 7.0);
                p.stroke(
                    (cx + s * inner, cy - c * inner),
                    (cx + s * outer, cy - c * outer),
                    1.0,
                    colors.dim,
                );
            }
        }
    }
    for hour in 1..=12u32 {
        let angle = hour as f32 * std::f32::consts::TAU / 12.0;
        let (s, c) = angle.sin_cos();
        let rr = r - 16.0;
        let label = hour.to_string();
        let tx = cx + s * rr;
        let ty = cy - c * rr;
        let lw = rice_text_width(&label, style) as f32;
        text(
            canvas,
            size,
            (tx - lw / 2.0).max(0.0) as u32,
            (ty - 8.0).max(0.0) as u32,
            &label,
            colors.text,
            style,
        );
    }
    let minutes = sample.now.minute() as f32;
    let hours = (sample.now.hour() % 12) as f32 + minutes / 60.0;
    let mut p = pix(canvas, size);
    let hand = |p: &mut Pix, turn: f32, length: f32, width: f32, color: u32| {
        let (s, c) = (turn * std::f32::consts::TAU).sin_cos();
        p.stroke(
            (cx - s * 8.0, cy + c * 8.0),
            (cx + s * length, cy - c * length),
            width,
            color,
        );
    };
    hand(&mut p, hours / 12.0, r * 0.52, 5.0, colors.hand);
    hand(&mut p, minutes / 60.0, r * 0.80, 3.0, colors.hand);
    p.disc(cx, cy, 4.5, CENTRE);
    p.disc(cx, cy, 1.6, colors.face);
}

/// Text drawn `zoom` times larger (the card's own colours, unlike the lock
/// screen's white large text): painted into a scratch strip, then blended in.
#[allow(clippy::too_many_arguments)]
fn zoomed(
    canvas: &mut [u8],
    size: (u32, u32),
    x_left: u32,
    y_top: u32,
    value: &str,
    color: u32,
    style: &PanelStyle,
    zoom: u32,
) {
    let line = crate::win10_lock::LINE;
    let (tw, th) = ((rice_text_width(value, style) + 4) * zoom, line * zoom);
    let k = paint_factor();
    let (pw, ph) = (
        (tw as f32 * k).ceil() as usize,
        (th as f32 * k).ceil() as usize,
    );
    let mut part = vec![0u8; pw * ph * 4];
    crate::raster::with_paint_zoom(zoom, || {
        draw_rice_text(&mut part, tw / zoom, line, 0, 2, value, color, style);
    });
    let mut p = pix(canvas, size);
    let x0 = (x_left as f32 * k) as usize;
    let y0 = (y_top as f32 * k) as usize;
    for y in 0..ph {
        for x in 0..pw {
            let at = (y * pw + x) * 4;
            let a = part[at + 3];
            if a > 0 {
                let color = u32::from(a) << 24
                    | (u32::from(part[at + 2]) * 255 / u32::from(a)).min(255) << 16
                    | (u32::from(part[at + 1]) * 255 / u32::from(a)).min(255) << 8
                    | (u32::from(part[at]) * 255 / u32::from(a)).min(255);
                p.blend(x0 + x, y0 + y, color, 1.0);
            }
        }
    }
}

pub fn paint_digital(
    canvas: &mut [u8],
    size: (u32, u32),
    sample: &Sample,
    clock: &str,
    style: &PanelStyle,
) {
    match widget_style(style) {
        WidgetStyle::Luna => return luna::digital(canvas, size, sample, clock, style),
        WidgetStyle::Cobalt => return cobalt::digital(canvas, size, sample, clock, style),
        WidgetStyle::Comic => return comic::digital(canvas, size, sample, clock, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let zoom = 3;
    let tw = (rice_text_width(clock, style) + 4) * zoom;
    zoomed(
        canvas,
        size,
        size.0.saturating_sub(tw) / 2,
        10,
        clock,
        colors.text,
        style,
        zoom,
    );
    let date = ui_language::session().long_date(sample.now.date_naive());
    let year = sample.now.format("%Y").to_string();
    let date = date.trim_end_matches(&year).trim_end_matches([' ', ',']);
    centred(
        canvas,
        size,
        size.0 / 2,
        size.1.saturating_sub(28),
        date,
        colors.dim,
        style,
    );
}

/// Monday-first weeks of `today`'s month: day numbers, `None` outside it.
pub fn month_grid(today: NaiveDate) -> Vec<[Option<u32>; 7]> {
    let first = today.with_day(1).unwrap_or(today);
    let offset = first.weekday().num_days_from_monday();
    let next = if first.month() == 12 {
        NaiveDate::from_ymd_opt(first.year() + 1, 1, 1)
    } else {
        NaiveDate::from_ymd_opt(first.year(), first.month() + 1, 1)
    };
    let days = next.map_or(31, |n| n.signed_duration_since(first).num_days() as u32);
    let mut weeks = Vec::new();
    let mut day = 1u32;
    let mut week = [None; 7];
    for slot in offset..7 {
        week[slot as usize] = Some(day);
        day += 1;
    }
    weeks.push(week);
    while day <= days {
        let mut week = [None; 7];
        for cell in &mut week {
            if day <= days {
                *cell = Some(day);
                day += 1;
            }
        }
        weeks.push(week);
    }
    weeks
}

pub fn paint_calendar(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    match widget_style(style) {
        WidgetStyle::Luna => return luna::calendar(canvas, size, sample, style),
        WidgetStyle::Cobalt => return cobalt::calendar(canvas, size, sample, style),
        WidgetStyle::Comic => return comic::calendar(canvas, size, sample, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let today = sample.now.date_naive();
    let language = ui_language::session();
    let title = language.month_year(today, false);
    let month = title.trim_end_matches(&today.year().to_string()).trim();
    text(canvas, size, 16, 12, &month.to_uppercase(), TODAY, style);
    let (col, left, top, row) = (26u32, 9u32, 34u32, 21u32);
    for (index, head) in language.weekday_heads().iter().enumerate() {
        let cx = left + col * index as u32 + col / 2;
        let head: String = head.chars().take(2).collect();
        centred(canvas, size, cx, top, &head, colors.dim, style);
    }
    for (week_index, week) in month_grid(today).iter().enumerate() {
        let y = top + 20 + row * week_index as u32;
        for (index, day) in week.iter().enumerate() {
            let Some(day) = day else { continue };
            let cx = left + col * index as u32 + col / 2;
            let is_today = *day == today.day();
            if is_today {
                pix(canvas, size).disc(cx as f32, y as f32 + 8.0, 10.0, TODAY);
            }
            let color = if is_today {
                0xffff_ffff
            } else if index >= 5 {
                colors.dim
            } else {
                colors.text
            };
            centred(canvas, size, cx, y, &day.to_string(), color, style);
        }
    }
}

pub fn paint_vitals(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    match widget_style(style) {
        WidgetStyle::Luna => return luna::vitals(canvas, size, sample, style),
        WidgetStyle::Cobalt => return cobalt::vitals(canvas, size, sample, style),
        WidgetStyle::Comic => return comic::vitals(canvas, size, sample, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let battery = match sample.power {
        PowerStatus::Battery { percent, charging } => (
            if charging {
                t("Charging")
            } else {
                t("Battery")
            },
            Some(percent),
            format!("{percent}%"),
        ),
        PowerStatus::NotPresent => (t("Battery"), None, t("No battery").to_owned()),
        PowerStatus::Unknown => (t("Battery"), None, t("Unavailable").to_owned()),
    };
    let unknown = || t("Unavailable").to_owned();
    let rows: [(&str, Option<u8>, String); 3] = [
        (battery.0, battery.1, battery.2),
        (
            t("Load"),
            sample.load,
            sample.load.map_or_else(unknown, |v| format!("{v}%")),
        ),
        (
            t("Memory"),
            sample.memory,
            sample.memory.map_or_else(unknown, |v| format!("{v}%")),
        ),
    ];
    for (index, (label, value, shown)) in rows.iter().enumerate() {
        let y = 12 + index as u32 * 26;
        text(canvas, size, 16, y, label, colors.text, style);
        let vw = rice_text_width(shown, style);
        text(
            canvas,
            size,
            size.0.saturating_sub(16 + vw),
            y,
            shown,
            colors.dim,
            style,
        );
        let mut p = pix(canvas, size);
        let (bx, by, bw) = (16.0, y as f32 + 17.0, size.0 as f32 - 32.0);
        p.round_rect((bx, by, bw, 4.0), 2.0, colors.track);
        if let Some(value) = value {
            let fill = bw * f32::from(*value) / 100.0;
            let color = if index == 0 && *value <= 20 {
                TODAY
            } else {
                colors.accent
            };
            if fill >= 4.0 {
                p.round_rect((bx, by, fill, 4.0), 2.0, color);
            }
        }
    }
}

/// Shorten `value` with "..." so it fits `max_width`.
fn fit(value: &str, max_width: u32, style: &PanelStyle) -> String {
    if rice_text_width(value, style) <= max_width {
        return value.to_owned();
    }
    let mut out = String::new();
    for ch in value.chars() {
        let candidate = format!("{out}{ch}...");
        if rice_text_width(&candidate, style) > max_width {
            break;
        }
        out.push(ch);
    }
    format!("{}...", out.trim_end())
}

/// Greedy word wrap into at most `max_lines` lines of `max_width`.
fn wrap(value: &str, max_width: u32, max_lines: usize, style: &PanelStyle) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    let mut current = String::new();
    for word in value.split_whitespace() {
        let joined = if current.is_empty() {
            word.to_owned()
        } else {
            format!("{current} {word}")
        };
        if current.is_empty() || rice_text_width(&joined, style) <= max_width {
            current = joined;
        } else {
            lines.push(std::mem::replace(&mut current, word.to_owned()));
        }
    }
    if !current.is_empty() {
        lines.push(current);
    }
    if lines.len() > max_lines {
        lines.truncate(max_lines);
        let last = lines.pop().unwrap_or_default();
        lines.push(fit(&format!("{last} ..."), max_width, style));
    }
    lines
        .into_iter()
        .map(|l| fit(&l, max_width, style))
        .collect()
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MediaButton {
    Previous,
    PlayPause,
    Next,
}

/// Button centres relative to the middle of the media card; each hits a 40x32 box.
const MEDIA_BUTTONS: [(MediaButton, f32); 3] = [
    (MediaButton::Previous, -44.0),
    (MediaButton::PlayPause, 0.0),
    (MediaButton::Next, 44.0),
];
const MEDIA_BUTTON_Y: f32 = 71.0;

/// The transport button under a point in the widget's own logical pixels.
pub fn media_button_at(width: u32, x: f64, y: f64) -> Option<MediaButton> {
    let x = x - f64::from(width) / 2.0;
    MEDIA_BUTTONS.iter().find_map(|&(button, dx)| {
        ((x - f64::from(dx)).abs() <= 20.0 && (y - f64::from(MEDIA_BUTTON_Y)).abs() <= 16.0)
            .then_some(button)
    })
}

pub fn paint_media(canvas: &mut [u8], size: (u32, u32), state: &MediaState, style: &PanelStyle) {
    match widget_style(style) {
        WidgetStyle::Luna => return luna::media(canvas, size, state, style),
        WidgetStyle::Cobalt => return cobalt::media(canvas, size, state, style),
        WidgetStyle::Comic => return comic::media(canvas, size, state, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let inner = size.0.saturating_sub(32);
    let (title, subtitle) = match state {
        MediaState::Active(now) => (
            fit(&now.title, inner, style),
            fit(&now.artist, inner, style),
        ),
        MediaState::Unknown => (t("Loading...").to_owned(), String::new()),
        MediaState::Idle => (t("Nothing playing").to_owned(), String::new()),
        MediaState::Missing => (
            t("Nothing playing").to_owned(),
            fit(t("playerctl not installed"), inner, style),
        ),
    };
    text(canvas, size, 16, 12, &title, colors.text, style);
    text(canvas, size, 16, 32, &subtitle, colors.dim, style);
    let on = state.actionable();
    let playing = matches!(
        state,
        MediaState::Active(now) if now.status == crate::media_keys::Playback::Playing
    );
    let ink = if on { colors.text } else { colors.track };
    let mut p = pix(canvas, size);
    for (button, dx) in MEDIA_BUTTONS {
        let cx = size.0 as f32 / 2.0 + dx;
        let cy = MEDIA_BUTTON_Y;
        match button {
            MediaButton::Previous => {
                p.round_rect((cx - 9.0, cy - 7.0, 2.5, 14.0), 1.0, ink);
                p.polygon(
                    &[(cx + 8.0, cy - 7.0), (cx + 8.0, cy + 7.0), (cx - 5.0, cy)],
                    ink,
                );
            }
            MediaButton::Next => {
                p.round_rect((cx + 6.5, cy - 7.0, 2.5, 14.0), 1.0, ink);
                p.polygon(
                    &[(cx - 8.0, cy - 7.0), (cx - 8.0, cy + 7.0), (cx + 5.0, cy)],
                    ink,
                );
            }
            MediaButton::PlayPause => {
                p.disc(cx, cy, 15.0, if on { colors.accent } else { colors.track });
                let glyph = if on { 0xffff_ffff } else { colors.dim };
                if playing {
                    p.round_rect((cx - 6.0, cy - 7.0, 4.0, 14.0), 1.0, glyph);
                    p.round_rect((cx + 2.0, cy - 7.0, 4.0, 14.0), 1.0, glyph);
                } else {
                    p.polygon(
                        &[(cx - 4.5, cy - 8.0), (cx - 4.5, cy + 8.0), (cx + 8.0, cy)],
                        glyph,
                    );
                }
            }
        }
    }
}

fn cloud(p: &mut Pix, (cx, cy): (f32, f32), scale: f32, color: u32) {
    p.round_rect(
        (
            cx - 17.0 * scale,
            cy - 2.0 * scale,
            34.0 * scale,
            13.0 * scale,
        ),
        6.5 * scale,
        color,
    );
    p.disc(cx - 5.0 * scale, cy - 3.0 * scale, 9.0 * scale, color);
    p.disc(cx + 6.0 * scale, cy - 1.0 * scale, 7.0 * scale, color);
}

/// Simple original weather symbols centred on `(cx, cy)`, about 44 px wide.
fn paint_glyph(p: &mut Pix, glyph: Glyph, at: (f32, f32), colors: &Palette) {
    let cloud = if colors.text == 0xffff_ffff {
        0xffc7_c7cc
    } else {
        0xff8e_9aab
    };
    paint_glyph_ink(p, glyph, at, (0xffff_b300, cloud, 0xff4a_90e2, 0xffff_ffff));
}

/// The glyph drawn in the given (sun, cloud, rain, snow) inks.
fn paint_glyph_ink(
    p: &mut Pix,
    glyph: Glyph,
    (cx, cy): (f32, f32),
    (sun, cloud_color, rain, snow): (u32, u32, u32, u32),
) {
    #[allow(non_snake_case)]
    let SUN = sun;
    match glyph {
        Glyph::Sun => {
            p.disc(cx, cy, 10.0, SUN);
            for ray in 0..8 {
                let a = ray as f32 * std::f32::consts::TAU / 8.0;
                let (s, c) = a.sin_cos();
                p.stroke(
                    (cx + s * 14.0, cy - c * 14.0),
                    (cx + s * 19.0, cy - c * 19.0),
                    2.5,
                    SUN,
                );
            }
        }
        Glyph::PartlyCloudy => {
            p.disc(cx - 8.0, cy - 8.0, 8.0, SUN);
            for ray in 0..5 {
                let a = -0.4 * std::f32::consts::PI + ray as f32 * std::f32::consts::PI * 0.3;
                let (s, c) = a.sin_cos();
                p.stroke(
                    (cx - 8.0 + s * 11.0, cy - 8.0 - c * 11.0),
                    (cx - 8.0 + s * 15.0, cy - 8.0 - c * 15.0),
                    2.2,
                    SUN,
                );
            }
            cloud(p, (cx + 3.0, cy + 4.0), 0.9, cloud_color);
        }
        Glyph::Cloud => cloud(p, (cx, cy), 1.15, cloud_color),
        Glyph::Fog => {
            for (i, half) in [16.0f32, 12.0, 16.0].into_iter().enumerate() {
                let y = cy - 8.0 + i as f32 * 8.0;
                p.stroke((cx - half, y), (cx + half, y), 3.0, cloud_color);
            }
        }
        Glyph::Rain => {
            cloud(p, (cx, cy - 6.0), 1.0, cloud_color);
            for i in 0..3 {
                let x = cx - 9.0 + i as f32 * 9.0;
                p.stroke((x + 2.0, cy + 8.0), (x - 1.0, cy + 15.0), 2.2, rain);
            }
        }
        Glyph::Snow => {
            cloud(p, (cx, cy - 6.0), 1.0, cloud_color);
            for (i, dy) in [11.0f32, 15.0, 11.0].into_iter().enumerate() {
                p.disc(cx - 9.0 + i as f32 * 9.0, cy + dy, 2.1, snow);
            }
        }
        Glyph::Thunder => {
            cloud(p, (cx, cy - 6.0), 1.0, cloud_color);
            p.polygon(
                &[
                    (cx + 2.0, cy + 3.0),
                    (cx - 6.0, cy + 14.0),
                    (cx - 1.0, cy + 14.0),
                ],
                SUN,
            );
            p.polygon(
                &[
                    (cx - 3.0, cy + 10.0),
                    (cx + 6.0, cy + 10.0),
                    (cx - 4.0, cy + 21.0),
                ],
                SUN,
            );
        }
    }
}

pub fn temperature_text(temp: f32, fahrenheit: bool) -> String {
    format!(
        "{}\u{b0}{}",
        temp.round() as i32,
        if fahrenheit { "F" } else { "C" }
    )
}

pub fn paint_weather(canvas: &mut [u8], size: (u32, u32), view: &WeatherView, style: &PanelStyle) {
    match widget_style(style) {
        WidgetStyle::Luna => return luna::weather(canvas, size, view, style),
        WidgetStyle::Cobalt => return cobalt::weather(canvas, size, view, style),
        WidgetStyle::Comic => return comic::weather(canvas, size, view, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let message = |canvas: &mut [u8], value: &str, dim: bool| {
        for (i, line) in wrap(value, size.0.saturating_sub(32), 3, style)
            .iter()
            .enumerate()
        {
            let color = if dim { colors.dim } else { colors.text };
            text(canvas, size, 16, 14 + i as u32 * 22, line, color, style);
        }
    };
    let reading = match view {
        WeatherView::Unconfigured => {
            return message(
                canvas,
                t("Weather off \u{2014} set a place in Settings"),
                false,
            );
        }
        WeatherView::Loading => return message(canvas, t("Loading..."), true),
        WeatherView::Unavailable => {
            return message(canvas, t("Weather unavailable \u{2014} offline"), true);
        }
        WeatherView::Fresh(reading) => reading,
        WeatherView::Offline { reading, .. } => reading,
    };
    let glyph = widget_data::glyph_for_code(reading.code);
    paint_glyph(&mut pix(canvas, size), glyph, (40.0, 40.0), &colors);
    let stale = matches!(view, WeatherView::Offline { .. });
    let temp = temperature_text(reading.temp, reading.fahrenheit);
    zoomed(
        canvas,
        size,
        80,
        8,
        &temp,
        if stale { colors.dim } else { colors.text },
        style,
        2,
    );
    text(
        canvas,
        size,
        80,
        42,
        &fit(&reading.name, size.0.saturating_sub(92), style),
        colors.text,
        style,
    );
    let status = match view {
        WeatherView::Offline { age_secs, .. } => {
            let (template, n) = widget_data::age_parts(*age_secs);
            ui_language::tf("offline, {}", &[&ui_language::tf(template, &[&n])])
        }
        _ => t(glyph.name()).to_owned(),
    };
    text(
        canvas,
        size,
        80,
        64,
        &fit(&status, size.0.saturating_sub(92), style),
        colors.dim,
        style,
    );
}

// ---------------------------------------------------------------------------
// Shared interactive hit-testing for the Focus Timer widget
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TimerButton {
    StartPause,
    Reset,
    ToggleMode,
}

pub fn timer_button_rect(width: u32, height: u32, button: TimerButton) -> (f32, f32, f32, f32) {
    let w = width as f32;
    let h = height as f32;
    match button {
        TimerButton::ToggleMode => (w - 60.0, 10.0, 48.0, 20.0),
        TimerButton::StartPause => (14.0, h - 32.0, 92.0, 22.0),
        TimerButton::Reset => (w - 82.0, h - 32.0, 68.0, 22.0),
    }
}

pub fn timer_button_at(width: u32, height: u32, x: f64, y: f64) -> Option<TimerButton> {
    let (px, py) = (x as f32, y as f32);
    for btn in [TimerButton::ToggleMode, TimerButton::StartPause, TimerButton::Reset] {
        let (rx, ry, rw, rh) = timer_button_rect(width, height, btn);
        if px >= rx && px <= rx + rw && py >= ry && py <= ry + rh {
            return Some(btn);
        }
    }
    None
}

fn draw_sparkline(
    canvas: &mut [u8],
    size: (u32, u32),
    (x, y, w, h): (f32, f32, f32, f32),
    history: &[u64],
    hist_len: usize,
    color: u32,
) {
    if hist_len < 2 || w < 8.0 || h < 8.0 {
        return;
    }
    let slice = &history[..hist_len.min(history.len())];
    let peak = slice.iter().copied().max().unwrap_or(1).max(1024) as f32;
    let step = w / (slice.len().saturating_sub(1).max(1) as f32);
    let mut p = pix(canvas, size);
    for idx in 0..slice.len() - 1 {
        let x0 = x + idx as f32 * step;
        let x1 = x + (idx + 1) as f32 * step;
        let y0 = y + h - (slice[idx] as f32 / peak).clamp(0.0, 1.0) * (h - 2.0) - 1.0;
        let y1 = y + h - (slice[idx + 1] as f32 / peak).clamp(0.0, 1.0) * (h - 2.0) - 1.0;
        p.stroke((x0, y0), (x1, y1), 1.6, color);
    }
}

pub fn paint_storage(
    canvas: &mut [u8],
    size: (u32, u32),
    info: Option<&widget_data::StorageInfo>,
    style: &PanelStyle,
) {
    match widget_style(style) {
        WidgetStyle::Cobalt => return cobalt::storage(canvas, size, info, style),
        WidgetStyle::Luna => return luna::storage(canvas, size, info, style),
        WidgetStyle::Comic => return comic::storage(canvas, size, info, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    text(canvas, size, 16, 12, t("Storage"), colors.dim, style);
    let Some(info) = info else {
        text(canvas, size, 16, 42, t("Unavailable"), colors.dim, style);
        return;
    };
    let pct_text = format!("{}%", info.percent);
    text(canvas, size, size.0.saturating_sub(56), 12, &pct_text, colors.text, style);
    let headline = format!("{:.0} / {:.0} GB", info.used_gb, info.total_gb);
    text(canvas, size, 16, 32, &headline, colors.text, style);
    let bw = size.0.saturating_sub(32) as f32;
    pix(canvas, size).round_rect((16.0, 56.0, bw, 8.0), 4.0, colors.track);
    let fill_w = (bw * f32::from(info.percent) / 100.0).max(6.0);
    let bar_col = if info.percent >= 90 { 0xffd7_0015 } else { colors.accent };
    pix(canvas, size).round_rect((16.0, 56.0, fill_w, 8.0), 4.0, bar_col);
    let sub = if let Some(hf) = info.home_free_gb {
        format!("{:.0} GB free · /home {:.0} GB", info.free_gb, hf)
    } else {
        format!("{:.0} GB free", info.free_gb)
    };
    text(canvas, size, 16, 70, &fit(&sub, size.0.saturating_sub(28), style), colors.dim, style);
}

pub fn paint_net_speed(
    canvas: &mut [u8],
    size: (u32, u32),
    net: &widget_data::NetSpeedState,
    style: &PanelStyle,
) {
    match widget_style(style) {
        WidgetStyle::Cobalt => return cobalt::net_speed(canvas, size, net, style),
        WidgetStyle::Luna => return luna::net_speed(canvas, size, net, style),
        WidgetStyle::Comic => return comic::net_speed(canvas, size, net, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let iface = net.iface.as_deref().unwrap_or(t("Network"));
    text(canvas, size, 16, 12, &fit(iface, size.0.saturating_sub(32), style), colors.dim, style);
    if !net.available {
        text(canvas, size, 16, 42, t("Offline"), colors.dim, style);
        return;
    }
    let down = format!("D {}", widget_data::format_rate(net.rx_bps));
    let up = format!("U {}", widget_data::format_rate(net.tx_bps));
    text(canvas, size, 16, 32, &down, colors.text, style);
    text(canvas, size, 108, 32, &up, colors.dim, style);
    let sw = size.0.saturating_sub(32) as f32;
    pix(canvas, size).round_rect((16.0, 56.0, sw, 26.0), 6.0, colors.track);
    draw_sparkline(canvas, size, (18.0, 58.0, sw - 4.0, 22.0), &net.history, net.hist_len, colors.accent);
}

pub fn paint_notes(
    canvas: &mut [u8],
    size: (u32, u32),
    note: &widget_data::StickyNote,
    style: &PanelStyle,
) {
    match widget_style(style) {
        WidgetStyle::Cobalt => return cobalt::notes(canvas, size, note, style),
        WidgetStyle::Luna => return luna::notes(canvas, size, note, style),
        WidgetStyle::Comic => return comic::notes(canvas, size, note, style),
        WidgetStyle::Meridian => {}
    }
    // Warm macOS Notes paper card
    canvas.fill(0);
    let r = 16.0;
    let w = size.0 as f32;
    let h = size.1 as f32;
    pix(canvas, size).round_rect((0.0, 0.0, w, h), r, 0xf6fc_f5ce);
    pix(canvas, size).round_rect((0.0, 0.0, w, 28.0), r, 0xf5f5_d666);
    pix(canvas, size).round_rect((0.0, 14.0, w, 14.0), 0.0, 0xf5f5_d666);
    let title = if note.title.is_empty() { t("Sticky note") } else { note.title.as_str() };
    text(canvas, size, 14, 7, &fit(title, size.0.saturating_sub(28), style), 0xff38_2c0c, style);
    let body = if note.body.is_empty() {
        t("Click to edit note")
    } else {
        note.body.as_str()
    };
    let ink = if note.body.is_empty() { 0xff7e_6c3e } else { 0xff32_2c1c };
    for (idx, line) in wrap(body, size.0.saturating_sub(28), 4, style).iter().enumerate() {
        text(canvas, size, 14, 38 + idx as u32 * 19, line, ink, style);
    }
}

pub fn paint_timer(
    canvas: &mut [u8],
    size: (u32, u32),
    timer: &widget_data::FocusTimer,
    style: &PanelStyle,
) {
    match widget_style(style) {
        WidgetStyle::Cobalt => return cobalt::timer(canvas, size, timer, style),
        WidgetStyle::Luna => return luna::timer(canvas, size, timer, style),
        WidgetStyle::Comic => return comic::timer(canvas, size, timer, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let heading = if timer.finished { t("Done!") } else { t(timer.mode.label()) };
    text(canvas, size, 16, 13, heading, if timer.finished { 0xff2f_a44f } else { colors.dim }, style);
    let mode_rect = timer_button_rect(size.0, size.1, TimerButton::ToggleMode);
    pix(canvas, size).round_rect(mode_rect, 8.0, colors.track);
    let next_mode = if timer.mode == widget_data::TimerMode::Focus { t("Break") } else { t("Focus") };
    centred(canvas, size, (mode_rect.0 + mode_rect.2 * 0.5) as u32, mode_rect.1 as u32 + 3, &fit(next_mode, 44, style), colors.text, style);

    zoomed(canvas, size, 16, 34, &timer.remaining_text(), colors.text, style, 2);
    let bw = size.0.saturating_sub(32) as f32;
    pix(canvas, size).round_rect((16.0, 66.0, bw, 4.0), 2.0, colors.track);
    let fw = (bw * timer.progress_fraction()).max(2.0);
    pix(canvas, size).round_rect((16.0, 66.0, fw, 4.0), 2.0, colors.accent);

    let sp_rect = timer_button_rect(size.0, size.1, TimerButton::StartPause);
    pix(canvas, size).round_rect(sp_rect, 8.0, colors.accent);
    let sp_lbl = if timer.running { t("Pause") } else { t("Start") };
    centred(canvas, size, (sp_rect.0 + sp_rect.2 * 0.5) as u32, sp_rect.1 as u32 + 4, sp_lbl, 0xffff_ffff, style);

    let rs_rect = timer_button_rect(size.0, size.1, TimerButton::Reset);
    pix(canvas, size).round_rect(rs_rect, 8.0, colors.track);
    centred(canvas, size, (rs_rect.0 + rs_rect.2 * 0.5) as u32, rs_rect.1 as u32 + 4, t("Reset"), colors.text, style);
}

pub fn paint_updates(
    canvas: &mut [u8],
    size: (u32, u32),
    updates: &widget_data::UpdatesBadge,
    style: &PanelStyle,
) {
    match widget_style(style) {
        WidgetStyle::Cobalt => return cobalt::updates(canvas, size, updates, style),
        WidgetStyle::Luna => return luna::updates(canvas, size, updates, style),
        WidgetStyle::Comic => return comic::updates(canvas, size, updates, style),
        WidgetStyle::Meridian => {}
    }
    let colors = palette(style);
    card(canvas, size, &colors);
    let (badge_col, headline, detail) = match updates.count {
        None => (0xff82_8a96, t("Not checked"), t("Click to check")),
        Some(0) => (0xff2f_a44f, t("Up to date"), t("No updates")),
        Some(_n) if updates.security > 0 => (0xffd7_0015, t("Security"), t("Click to review")),
        Some(_n) => (colors.accent, t("Updates"), t("Click to install")),
    };
    pix(canvas, size).disc(30.0, 48.0, 18.0, badge_col);
    let badge_txt = match updates.count {
        None => "?".to_owned(),
        Some(0) => "OK".to_owned(),
        Some(n) => n.min(99).to_string(),
    };
    centred(canvas, size, 30, 41, &badge_txt, 0xffff_ffff, style);
    text(canvas, size, 56, 24, t("Updates"), colors.dim, style);
    text(canvas, size, 56, 44, &fit(headline, size.0.saturating_sub(64), style), colors.text, style);
    text(canvas, size, 56, 64, &fit(detail, size.0.saturating_sub(64), style), colors.dim, style);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn load_and_memory_parse_bounded() {
        assert_eq!(parse_load("2.00 1.0 0.5 1/200 300", 4.0), Some(50));
        assert_eq!(parse_load("64.0 1 1", 4.0), Some(100));
        assert_eq!(parse_load("nope", 4.0), None);
        let mem = "MemTotal:       1000 kB\nMemFree: 1 kB\nMemAvailable:    250 kB\n";
        assert_eq!(parse_memory(mem), Some(75));
        assert_eq!(parse_memory("MemTotal: 0 kB\nMemAvailable: 0 kB"), None);
    }

    #[test]
    fn month_grid_is_monday_first_and_complete() {
        // 1 December 2026 is a Tuesday.
        let grid = month_grid(NaiveDate::from_ymd_opt(2026, 12, 19).unwrap());
        assert_eq!(grid[0][0], None);
        assert_eq!(grid[0][1], Some(1));
        let days: Vec<u32> = grid.iter().flatten().flatten().copied().collect();
        assert_eq!(days, (1..=31).collect::<Vec<_>>());
        // February 2027 starts on a Monday and has 28 days: four full weeks.
        assert_eq!(
            month_grid(NaiveDate::from_ymd_opt(2027, 2, 1).unwrap()).len(),
            4
        );
    }

    #[test]
    fn widgets_paint_translucent_cards_inside_their_surface() {
        let style = crate::recipe::load("meridian").expect("meridian recipe");
        let sample = Sample {
            now: Local::now(),
            power: PowerStatus::Battery {
                percent: 15,
                charging: false,
            },
            load: Some(40),
            memory: None,
        };
        for (size, which) in [
            ((160, 160), 0),
            ((200, 184), 1),
            ((200, 96), 2),
            ((200, 96), 3),
        ] {
            let mut canvas = vec![0u8; (size.0 * size.1 * 4) as usize];
            match which {
                0 => paint_analog(&mut canvas, size, &sample, &style),
                1 => paint_calendar(&mut canvas, size, &sample, &style),
                2 => paint_vitals(&mut canvas, size, &sample, &style),
                _ => paint_digital(&mut canvas, size, &sample, "14:05", &style),
            }
            // Corners stay transparent (rounded card), the middle is covered.
            assert_eq!(canvas[3], 0);
            let mid = ((size.1 / 2 * size.0 + size.0 / 2) * 4 + 3) as usize;
            assert!(canvas[mid] > 0);
        }
    }

    #[test]
    fn media_buttons_hit_test_inside_their_boxes_only() {
        assert_eq!(
            media_button_at(260, 86.0, 71.0),
            Some(MediaButton::Previous)
        );
        assert_eq!(
            media_button_at(260, 130.0, 60.0),
            Some(MediaButton::PlayPause)
        );
        assert_eq!(media_button_at(260, 194.0, 71.0), Some(MediaButton::Next));
        assert_eq!(
            media_button_at(200, 100.0, 71.0),
            Some(MediaButton::PlayPause)
        );
        assert_eq!(
            media_button_at(200, 56.0, 71.0),
            Some(MediaButton::Previous)
        );
        // Between buttons, on the text rows and outside the card: drag area.
        assert_eq!(media_button_at(260, 108.0, 71.0), None);
        assert_eq!(media_button_at(260, 130.0, 20.0), None);
        assert_eq!(media_button_at(260, 86.0, 40.0), None);
        assert_eq!(media_button_at(260, -1.0, -1.0), None);
        assert_eq!(media_button_at(260, 300.0, 71.0), None);
    }

    #[test]
    fn media_and_weather_cards_paint_every_state() {
        use crate::media_keys::{NowPlaying, Playback};
        use crate::widget_data::{Reading, WeatherView};
        let style = crate::recipe::load("meridian").expect("meridian recipe");
        let playing = |status| {
            MediaState::Active(NowPlaying {
                status,
                title: "A very long track title that must be shortened to fit".into(),
                artist: "Someone".into(),
            })
        };
        for state in [
            MediaState::Unknown,
            MediaState::Missing,
            MediaState::Idle,
            playing(Playback::Playing),
            playing(Playback::Paused),
        ] {
            let mut canvas = vec![0u8; 260 * 96 * 4];
            paint_media(&mut canvas, (260, 96), &state, &style);
            assert_eq!(canvas[3], 0, "rounded corner stays transparent");
            assert!(canvas[((48 * 260 + 130) * 4 + 3) as usize] > 0);
        }
        let reading = |code| Reading {
            name: "Berlin".into(),
            temp: -3.6,
            fahrenheit: false,
            code,
            fetched: 0,
        };
        let mut views = vec![
            WeatherView::Unconfigured,
            WeatherView::Loading,
            WeatherView::Unavailable,
            WeatherView::Offline {
                reading: reading(3),
                age_secs: 3 * 3600,
            },
        ];
        views.extend([0, 2, 3, 45, 61, 73, 95].map(|code| WeatherView::Fresh(reading(code))));
        for view in views {
            let mut canvas = vec![0u8; 200 * 96 * 4];
            paint_weather(&mut canvas, (200, 96), &view, &style);
            assert_eq!(canvas[3], 0);
            assert!(canvas[((48 * 200 + 100) * 4 + 3) as usize] > 0);
        }
    }

    #[test]
    fn weather_glyphs_differ_per_condition() {
        let style = crate::recipe::load("meridian").expect("meridian recipe");
        let colors = palette(&style);
        let mut seen = Vec::new();
        for glyph in [
            Glyph::Sun,
            Glyph::PartlyCloudy,
            Glyph::Cloud,
            Glyph::Fog,
            Glyph::Rain,
            Glyph::Snow,
            Glyph::Thunder,
        ] {
            let mut canvas = vec![0u8; 80 * 80 * 4];
            paint_glyph(
                &mut pix(&mut canvas, (80, 80)),
                glyph,
                (40.0, 40.0),
                &colors,
            );
            assert!(canvas.chunks(4).any(|px| px[3] > 0), "{glyph:?} paints");
            assert!(!seen.contains(&canvas), "{glyph:?} is distinct");
            seen.push(canvas);
        }
    }

    fn styled(look: WidgetStyle) -> PanelStyle {
        let mut style = crate::recipe::load("win10").expect("win10 recipe");
        let mut composition = style.composition.take().expect("composition");
        composition.widget_style = look;
        style.composition = Some(composition);
        style
    }

    fn sample(load: Option<u8>, memory: Option<u8>, power: PowerStatus) -> Sample {
        Sample {
            now: Local::now(),
            power,
            load,
            memory,
        }
    }

    /// Paint every widget kind of one style at its own size into canvases.
    fn paint_all(style: &PanelStyle, scale120: u32) -> Vec<((u32, u32), Vec<u8>)> {
        use crate::media_keys::{NowPlaying, Playback};
        use crate::widget_data::{Reading, WeatherView};
        let battery = PowerStatus::Battery {
            percent: 64,
            charging: false,
        };
        let s = sample(Some(37), Some(82), battery);
        let media = MediaState::Active(NowPlaying {
            status: Playback::Playing,
            title: "A rather long track title that needs shortening".into(),
            artist: "Some Artist".into(),
        });
        let weather = WeatherView::Fresh(Reading {
            name: "Berlin".into(),
            temp: 21.4,
            fahrenheit: false,
            code: 2,
            fetched: 0,
        });
        let look = widget_style(style);
        let dims = |k: crate::recipe::DesktopWidgetKind| k.size_in(look);
        use crate::recipe::DesktopWidgetKind as K;
        let mut out = Vec::new();
        crate::raster::with_paint_scale(scale120, || {
            let make = |size: (u32, u32)| {
                let k = paint_factor();
                vec![0u8; ((size.0 as f32 * k).ceil() * (size.1 as f32 * k).ceil() * 4.0) as usize]
            };
            let size = dims(K::AnalogClock);
            let mut c = make(size);
            paint_analog(&mut c, size, &s, style);
            out.push((size, c));
            let size = dims(K::DigitalClock);
            let mut c = make(size);
            paint_digital(&mut c, size, &s, "14:05", style);
            out.push((size, c));
            let size = dims(K::Calendar);
            let mut c = make(size);
            paint_calendar(&mut c, size, &s, style);
            out.push((size, c));
            let size = dims(K::Vitals);
            let mut c = make(size);
            paint_vitals(&mut c, size, &s, style);
            out.push((size, c));
            let size = dims(K::Media);
            let mut c = make(size);
            paint_media(&mut c, size, &media, style);
            out.push((size, c));
            let size = dims(K::Weather);
            let mut c = make(size);
            paint_weather(&mut c, size, &weather, style);
            out.push((size, c));
            let storage = widget_data::StorageInfo {
                used_gb: 142.0,
                total_gb: 512.0,
                free_gb: 344.0,
                percent: 29,
                home_free_gb: None,
            };
            let size = dims(K::Storage);
            let mut c = make(size);
            paint_storage(&mut c, size, Some(&storage), style);
            out.push((size, c));
            let mut net = widget_data::NetSpeedState::default();
            net.iface = Some("wlp2s0".into());
            net.rx_bps = 3_565_158;
            net.tx_bps = 420_000;
            net.available = true;
            net.history[..8].copy_from_slice(&[200_000, 600_000, 1_400_000, 900_000, 2_800_000, 3_600_000, 2_200_000, 3_985_158]);
            net.hist_len = 8;
            let size = dims(K::NetSpeed);
            let mut c = make(size);
            paint_net_speed(&mut c, size, &net, style);
            out.push((size, c));
            let note = widget_data::StickyNote {
                title: "Today".into(),
                body: "Finish widgets\nTest Waterfox\nDrink coffee".into(),
            };
            let size = dims(K::Notes);
            let mut c = make(size);
            paint_notes(&mut c, size, &note, style);
            out.push((size, c));
            let mut timer = widget_data::FocusTimer::default();
            timer.remaining_secs = 18 * 60 + 42;
            timer.running = true;
            let size = dims(K::Timer);
            let mut c = make(size);
            paint_timer(&mut c, size, &timer, style);
            out.push((size, c));
            let updates = widget_data::UpdatesBadge {
                count: Some(23),
                security: 2,
                checked: Some(1_700_000_000),
            };
            let size = dims(K::Updates);
            let mut c = make(size);
            paint_updates(&mut c, size, &updates, style);
            out.push((size, c));
        });
        out
    }

    #[test]
    fn timer_buttons_hit_test_inside_their_rects() {
        let (w, h) = (200, 108);
        assert_eq!(timer_button_at(w, h, 40.0, 86.0), Some(TimerButton::StartPause));
        assert_eq!(timer_button_at(w, h, 150.0, 86.0), Some(TimerButton::Reset));
        assert_eq!(timer_button_at(w, h, 160.0, 20.0), Some(TimerButton::ToggleMode));
        assert_eq!(timer_button_at(w, h, 100.0, 50.0), None);
    }

    #[test]
    #[ignore]
    fn write_new_widgets_sheet() {
        let out_path = std::env::var("RICEBOWL_WIDGET_CONTACT_SHEET").expect("env path");
        let styles = [
            WidgetStyle::Meridian,
            WidgetStyle::Cobalt,
            WidgetStyle::Luna,
            WidgetStyle::Comic,
        ];
        let cols = 5usize; // storage, net-speed, notes, timer, updates
        let pad = 20usize;
        let cell_w = 216usize;
        let cell_h = 148usize;
        let sheet_w = pad + cols * (cell_w + pad);
        let sheet_h = pad + styles.len() * (cell_h + pad) + 28;
        let mut sheet = vec![0u8; sheet_w * sheet_h * 4];
        // Clean dark slate backdrop so both translucent light and shadow cards read clearly.
        for px in sheet.chunks_exact_mut(4) {
            px.copy_from_slice(&[30, 34, 44, 255]);
        }
        for (row_idx, look) in styles.iter().enumerate() {
            let rendered = paint_all(&styled(*look), 120);
            let new_five = &rendered[rendered.len() - 5..];
            for (col_idx, ((w, h), canvas)) in new_five.iter().enumerate() {
                let ox = pad + col_idx * (cell_w + pad);
                let oy = pad + 24 + row_idx * (cell_h + pad);
                let (w, h) = (*w as usize, *h as usize);
                for sy in 0..h.min(cell_h) {
                    for sx in 0..w.min(cell_w) {
                        let sidx = (sy * w + sx) * 4;
                        let didx = ((oy + sy) * sheet_w + (ox + sx)) * 4;
                        // Premultiplied BGRA -> straight RGBA over backdrop
                        let sa = canvas[sidx + 3] as f32 / 255.0;
                        let sr = canvas[sidx + 2] as f32;
                        let sg = canvas[sidx + 1] as f32;
                        let sb = canvas[sidx] as f32;
                        sheet[didx] = (sr + sheet[didx] as f32 * (1.0 - sa)).clamp(0.0, 255.0) as u8;
                        sheet[didx + 1] = (sg + sheet[didx + 1] as f32 * (1.0 - sa)).clamp(0.0, 255.0) as u8;
                        sheet[didx + 2] = (sb + sheet[didx + 2] as f32 * (1.0 - sa)).clamp(0.0, 255.0) as u8;
                        sheet[didx + 3] = 255;
                    }
                }
            }
        }
        let file = std::fs::File::create(&out_path).expect("create png");
        let mut enc = png::Encoder::new(std::io::BufWriter::new(file), sheet_w as u32, sheet_h as u32);
        enc.set_color(png::ColorType::Rgba);
        enc.set_depth(png::BitDepth::Eight);
        let mut writer = enc.write_header().expect("png header");
        writer.write_image_data(&sheet).expect("png data");
        println!("Wrote {out_path} ({sheet_w}x{sheet_h})");
    }

    #[test]
    fn every_widget_style_paints_every_kind_and_the_styles_differ() {
        let looks = [
            WidgetStyle::Meridian,
            WidgetStyle::Luna,
            WidgetStyle::Cobalt,
        ];
        let sheets: Vec<_> = looks
            .iter()
            .map(|look| paint_all(&styled(*look), 120))
            .collect();
        for sheet in &sheets {
            for (size, canvas) in sheet {
                let k = size.0 as usize * 4;
                let covered = canvas.chunks(4).filter(|px| px[3] > 0).count();
                assert!(covered > canvas.len() / 4 / 4, "{size:?} is mostly painted");
                assert_eq!(canvas.len() % k, 0);
            }
        }
        for kind in 0..sheets[0].len() {
            assert_ne!(
                sheets[0][kind].1, sheets[1][kind].1,
                "luna differs from meridian"
            );
            assert_ne!(
                sheets[0][kind].1, sheets[2][kind].1,
                "cobalt differs from meridian"
            );
            assert_ne!(
                sheets[1][kind].1, sheets[2][kind].1,
                "luna differs from cobalt"
            );
        }
        // Cobalt is flat and square: even the corner pixel is opaque. Luna
        // keeps a transparent margin for its drop shadow. Meridian rounds.
        for (size, canvas) in &sheets[2] {
            assert_eq!(canvas[3], 255, "{size:?} cobalt tile is square");
        }
        for (size, canvas) in &sheets[1] {
            assert_eq!(canvas[3], 0, "{size:?} luna corner is transparent");
        }
    }

    #[test]
    fn luna_and_cobalt_paint_all_states_at_all_scales_without_panicking() {
        use crate::media_keys::{NowPlaying, Playback};
        use crate::widget_data::{Reading, WeatherView};
        let reading = |code| Reading {
            name: "A very long place name indeed".into(),
            temp: -12.6,
            fahrenheit: true,
            code,
            fetched: 0,
        };
        for look in [WidgetStyle::Luna, WidgetStyle::Cobalt] {
            let style = styled(look);
            for scale in [120, 150, 180, 240] {
                crate::raster::with_paint_scale(scale, || {
                    let k = paint_factor();
                    for size in [
                        (200u32, 96u32),
                        (260, 96),
                        (160, 160),
                        (200, 184),
                        (40, 20),
                        (1, 1),
                    ] {
                        let len = ((size.0 as f32 * k).ceil() * (size.1 as f32 * k).ceil() * 4.0)
                            as usize;
                        let mut c = vec![0u8; len];
                        for s in [
                            sample(None, None, PowerStatus::Unknown),
                            sample(Some(100), Some(0), PowerStatus::NotPresent),
                            sample(
                                Some(95),
                                Some(95),
                                PowerStatus::Battery {
                                    percent: 5,
                                    charging: true,
                                },
                            ),
                        ] {
                            paint_analog(&mut c, size, &s, &style);
                            paint_digital(&mut c, size, &s, "23:59", &style);
                            paint_calendar(&mut c, size, &s, &style);
                            paint_vitals(&mut c, size, &s, &style);
                        }
                        for state in [
                            MediaState::Unknown,
                            MediaState::Missing,
                            MediaState::Idle,
                            MediaState::Active(NowPlaying {
                                status: Playback::Paused,
                                title: "T".repeat(200),
                                artist: String::new(),
                            }),
                        ] {
                            paint_media(&mut c, size, &state, &style);
                        }
                        for view in [
                            WeatherView::Unconfigured,
                            WeatherView::Loading,
                            WeatherView::Unavailable,
                            WeatherView::Fresh(reading(0)),
                            WeatherView::Offline {
                                reading: reading(95),
                                age_secs: 99_999,
                            },
                        ] {
                            paint_weather(&mut c, size, &view, &style);
                        }
                    }
                });
            }
        }
    }

    #[test]
    fn gauges_and_bars_follow_the_real_values() {
        let (low, high) = (
            sample(Some(10), Some(10), PowerStatus::NotPresent),
            sample(Some(90), Some(90), PowerStatus::NotPresent),
        );
        let size = (200, 96);
        for look in [WidgetStyle::Luna, WidgetStyle::Cobalt] {
            let style = styled(look);
            let mut a = vec![0u8; 200 * 96 * 4];
            let mut b = a.clone();
            let mut none = a.clone();
            paint_vitals(&mut a, size, &low, &style);
            paint_vitals(&mut b, size, &high, &style);
            paint_vitals(
                &mut none,
                size,
                &sample(None, None, PowerStatus::NotPresent),
                &style,
            );
            assert_ne!(a, b, "{look:?} shows the value");
            assert_ne!(a, none, "{look:?} shows unavailable differently");
        }
    }

    #[test]
    fn cobalt_tile_uses_accent_override_not_default() {
        let mut style = styled(WidgetStyle::Cobalt);
        style.accent_override = Some(0x0000_63b1);
        let mut buf = vec![0u8; 200 * 96 * 4];
        paint_vitals(
            &mut buf,
            (200, 96),
            &sample(Some(50), Some(50), PowerStatus::NotPresent),
            &style,
        );
        // Darkened by 0.22 for vitals: verify pixel (0,0) is blue-dominant, never purple.
        let (b, g, r) = (buf[0], buf[1], buf[2]);
        assert!(
            b > r && b > g,
            "expected blue Cobalt tile, got r={r} g={g} b={b}"
        );
    }

    /// Visual review helper: `cargo test --release -- --ignored write_widget_style_sheets`.
    #[test]
    #[ignore]
    fn write_widget_style_sheets() {
        let dir = std::env::var("WIDGET_PNG_DIR")
            .unwrap_or_else(|_| "/tmp/claude-1000/s/417577942794/scratchpad".into());
        for (look, name, backdrop) in [
            (
                WidgetStyle::Luna,
                "luna",
                [(0x4f, 0x8e, 0xd8), (0xa9, 0xd0, 0x7a)],
            ),
            (
                WidgetStyle::Cobalt,
                "cobalt",
                [(0x14, 0x1d, 0x33), (0x0b, 0x4a, 0x6e)],
            ),
            (
                WidgetStyle::Meridian,
                "meridian",
                [(0x39, 0x2b, 0x5e), (0xb4, 0x6a, 0x8a)],
            ),
        ] {
            for (scale, suffix) in [(120u32, "1x"), (240, "2x")] {
                let tiles = paint_all(&styled(look), scale);
                let k = scale as f32 / 120.0;
                let gap = (16.0 * k) as usize;
                let (w, h) = (
                    (440.0 * k) as usize + 3 * gap,
                    (3.0 * 190.0 * k) as usize + 4 * gap,
                );
                let mut rgb = vec![0u8; w * h * 3];
                for y in 0..h {
                    let t = y as f32 / h as f32;
                    for x in 0..w {
                        let from = backdrop[0];
                        let to = backdrop[1];
                        let m =
                            |a: u8, b: u8| (f32::from(a) + (f32::from(b) - f32::from(a)) * t) as u8;
                        let at = (y * w + x) * 3;
                        rgb[at] = m(from.0, to.0);
                        rgb[at + 1] = m(from.1, to.1);
                        rgb[at + 2] = m(from.2, to.2);
                    }
                }
                // Two columns: the widgets in recipe order.
                let mut col = [gap, gap];
                for (i, (size, canvas)) in tiles.iter().enumerate() {
                    let c = if i % 2 == 0 { 0 } else { 1 };
                    let (tw, th) = (
                        (size.0 as f32 * k).ceil() as usize,
                        (size.1 as f32 * k).ceil() as usize,
                    );
                    let x0 = gap + c * ((220.0 * k) as usize + gap);
                    for y in 0..th {
                        for x in 0..tw {
                            let src = (y * tw + x) * 4;
                            let (px, py) = (x0 + x, col[c] + y);
                            if px >= w || py >= h {
                                continue;
                            }
                            let a = f32::from(canvas[src + 3]) / 255.0;
                            let dst = (py * w + px) * 3;
                            for (ch, s) in [(0, 2), (1, 1), (2, 0)] {
                                let v = f32::from(canvas[src + s])
                                    + f32::from(rgb[dst + ch]) * (1.0 - a);
                                rgb[dst + ch] = v.min(255.0) as u8;
                            }
                        }
                    }
                    col[c] += th + gap;
                }
                let file =
                    std::fs::File::create(format!("{dir}/widgets-{name}-{suffix}.png")).unwrap();
                let mut enc = png::Encoder::new(file, w as u32, h as u32);
                enc.set_color(png::ColorType::Rgb);
                enc.set_depth(png::BitDepth::Eight);
                enc.write_header().unwrap().write_image_data(&rgb).unwrap();
            }
        }
    }

    #[test]
    fn temperature_and_wrapping_are_bounded() {
        assert_eq!(temperature_text(-3.6, false), "-4\u{b0}C");
        assert_eq!(temperature_text(71.4, true), "71\u{b0}F");
        let style = crate::recipe::load("meridian").expect("meridian recipe");
        let lines = wrap(
            "Weather off \u{2014} set a place in Settings",
            168,
            3,
            &style,
        );
        assert!(!lines.is_empty() && lines.len() <= 3);
        assert!(lines.iter().all(|l| rice_text_width(l, &style) <= 168));
        let one = wrap("word ".repeat(80).trim(), 100, 2, &style);
        assert_eq!(one.len(), 2);
    }
}
