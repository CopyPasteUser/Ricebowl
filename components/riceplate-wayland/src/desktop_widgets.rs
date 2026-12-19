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
use crate::{draw_rice_text, rice_text_width};
use chrono::{DateTime, Datelike, Local, NaiveDate, Timelike};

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

pub fn paint_digital(
    canvas: &mut [u8],
    size: (u32, u32),
    sample: &Sample,
    clock: &str,
    style: &PanelStyle,
) {
    let colors = palette(style);
    card(canvas, size, &colors);
    let zoom = 3;
    let line = crate::win10_lock::LINE;
    let (tw, th) = ((rice_text_width(clock, style) + 4) * zoom, line * zoom);
    // Paint the time zoomed into a scratch strip, then copy it in (the
    // card's own colours, unlike the lock screen's white large text).
    let k = paint_factor();
    let (pw, ph) = (
        (tw as f32 * k).ceil() as usize,
        (th as f32 * k).ceil() as usize,
    );
    let mut part = vec![0u8; pw * ph * 4];
    crate::raster::with_paint_zoom(zoom, || {
        draw_rice_text(&mut part, tw / zoom, line, 0, 2, clock, colors.text, style);
    });
    let mut p = pix(canvas, size);
    let x0 = ((size.0.saturating_sub(tw) / 2) as f32 * k) as usize;
    let y0 = (10.0 * k) as usize;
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
    let date = ui_language::session().long_date(sample.now.date_naive());
    let year = sample.now.format("%Y").to_string();
    let date = date.trim_end_matches(&year).trim_end_matches([' ', ',']);
    centred(
        canvas,
        size,
        size.0 / 2,
        size.1 - 28,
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
}
