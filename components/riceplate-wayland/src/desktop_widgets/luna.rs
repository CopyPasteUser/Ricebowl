//! Luna widget style: glossy gadget panels in the spirit of the Windows
//! XP / Vista sidebar era. All artwork is drawn here from scratch (soft drop
//! shadow, silver-blue gradient body, white gloss band, chrome bezels); no
//! bundled or copied assets.

use super::*;

const INK: u32 = 0xff1b_2d4f;
const DIM: u32 = 0xff5a_6f93;
const EDGE: u32 = 0xff6a_8abd;
const BLUE_TOP: u32 = 0xff3f_82e8;
const BLUE_BOT: u32 = 0xff1d_4fb8;
const WEEKEND: u32 = 0xffb2_3b3b;
const ALERT: u32 = 0xffd2_3b2e;

/// The panel body rectangle inside the surface (room left for the shadow).
fn body(size: (u32, u32)) -> (f32, f32, f32, f32) {
    (
        5.0,
        3.0,
        (size.0 as f32 - 10.0).max(1.0),
        (size.1 as f32 - 9.0).max(1.0),
    )
}

/// Clear the surface, then draw the shadowed, glossy silver-blue panel.
fn panel(canvas: &mut [u8], size: (u32, u32)) {
    canvas.fill(0);
    let b = body(size);
    let mut p = pix(canvas, size);
    for step in 0..4 {
        let grow = 4.0 - step as f32;
        p.round_rect(
            (
                b.0 - grow,
                b.1 - grow + 2.0,
                b.2 + 2.0 * grow,
                b.3 + 2.0 * grow,
            ),
            9.0 + grow,
            0x0f00_0000,
        );
    }
    p.round_rect(b, 9.0, EDGE);
    let inner = (b.0 + 1.0, b.1 + 1.0, b.2 - 2.0, b.3 - 2.0);
    let (top, span) = (inner.1, inner.3.max(1.0));
    p.fill_shaded(
        (
            inner.0 - 1.0,
            inner.1 - 1.0,
            inner.0 + inner.2 + 1.0,
            inner.1 + inner.3 + 1.0,
        ),
        |x, y| rr_sdf(x, y, inner, 8.0),
        |_, y| mix(0xfff7_faff, 0xffcb_d9ee, (y - top) / span),
    );
    // White gloss band across the upper half with a hard lower edge.
    let band = top + span * 0.42;
    p.fill_shaded(
        (inner.0, inner.1, inner.0 + inner.2, band + 1.0),
        |x, y| rr_sdf(x, y, inner, 8.0).max(y - band),
        |_, y| mix(0x90ff_ffff, 0x22ff_ffff, (y - top) / (band - top).max(1.0)),
    );
}

/// A vertical-gradient rounded fill.
fn gradient(p: &mut Pix, r: (f32, f32, f32, f32), radius: f32, top: u32, bottom: u32) {
    p.fill_shaded(
        (r.0 - 1.0, r.1 - 1.0, r.0 + r.2 + 1.0, r.1 + r.3 + 1.0),
        |x, y| rr_sdf(x, y, r, radius),
        |_, y| mix(top, bottom, (y - r.1) / r.3.max(1.0)),
    );
}

/// A glossy round button: rim, vertical gradient and a highlight.
fn bead(p: &mut Pix, cx: f32, cy: f32, r: f32, top: u32, bottom: u32, rim: u32) {
    p.disc(cx, cy + 1.0, r + 1.0, 0x2200_0000);
    p.disc(cx, cy, r, rim);
    p.fill_shaded(
        (cx - r, cy - r, cx + r, cy + r),
        |x, y| ((x - cx).powi(2) + (y - cy).powi(2)).sqrt() - (r - 1.0),
        |_, y| mix(top, bottom, (y - (cy - r)) / (2.0 * r)),
    );
    p.fill_shaded(
        (cx - r, cy - r, cx + r, cy),
        |x, y| (((x - cx) / 0.78).powi(2) + (y - cy + r * 0.45).powi(2)).sqrt() - r * 0.5,
        |_, y| mix(0xb0ff_ffff, 0x10ff_ffff, (y - (cy - r)) / r),
    );
}

pub(super) fn analog(canvas: &mut [u8], size: (u32, u32), sample: &Sample, _style: &PanelStyle) {
    panel(canvas, size);
    let b = body(size);
    let (cx, cy) = (b.0 + b.2 / 2.0, b.1 + b.3 / 2.0);
    let r = (b.2.min(b.3) / 2.0 - 7.0).max(4.0);
    let mut p = pix(canvas, size);
    // Chrome bezel: dark outline, bright outer lip, graded ring, rim.
    p.disc(cx, cy + 1.5, r + 1.0, 0x3000_0000);
    p.disc(cx, cy, r, 0xff4a_586f);
    p.disc(cx, cy, r - 1.0, 0xffee_f3f9);
    p.disc(cx, cy, r - 3.0, 0xffa5_b4c9);
    p.disc(cx, cy, r - 4.5, 0xffd9_e2ee);
    p.disc(cx, cy, r - 6.0, 0xff7d_8da6);
    let face = r - 7.0;
    for step in 0..8 {
        let t = step as f32 / 7.0;
        p.disc(
            cx,
            cy,
            face * (1.0 - t * 0.9),
            mix(0xffe3_edfa, 0xffff_ffff, t),
        );
    }
    p.fill_shaded(
        (cx - face, cy - face, cx + face, cy),
        |x, y| {
            let disc = ((x - cx).powi(2) + (y - cy).powi(2)).sqrt() - face;
            disc.max(y - (cy - face * 0.12))
        },
        |_, y| mix(0x60ff_ffff, 0x08ff_ffff, (y - (cy - face)) / face),
    );
    for mark in 0..12 {
        let angle = mark as f32 * std::f32::consts::TAU / 12.0;
        let (s, c) = angle.sin_cos();
        let quarter = mark % 3 == 0;
        let (outer, inner) = (face - 2.5, face - if quarter { 11.0 } else { 7.5 });
        p.stroke(
            (cx + s * inner, cy - c * inner),
            (cx + s * outer, cy - c * outer),
            if quarter { 3.0 } else { 1.8 },
            if quarter { INK } else { DIM },
        );
    }
    let minutes = sample.now.minute() as f32;
    let hours = (sample.now.hour() % 12) as f32 + minutes / 60.0;
    let hand = |p: &mut Pix, turn: f32, length: f32, width: f32, color: u32, lift: f32| {
        let (s, c) = (turn * std::f32::consts::TAU).sin_cos();
        p.stroke(
            (cx - s * 6.0, cy + c * 6.0 + lift),
            (cx + s * length, cy - c * length + lift),
            width,
            color,
        );
    };
    for (turn, length, width) in [
        (hours / 12.0, face * 0.5, 5.0),
        (minutes / 60.0, face * 0.78, 3.4),
    ] {
        hand(&mut p, turn, length, width, 0x3000_0000, 1.5);
        hand(&mut p, turn, length, width, INK, 0.0);
    }
    bead(&mut p, cx, cy, 5.5, 0xff7d_b2f5, BLUE_BOT, 0xff17_3a82);
}

pub(super) fn digital(
    canvas: &mut [u8],
    size: (u32, u32),
    sample: &Sample,
    clock: &str,
    style: &PanelStyle,
) {
    panel(canvas, size);
    let zoom = 3;
    let tw = (rice_text_width(clock, style) + 4) * zoom;
    zoomed(
        canvas,
        size,
        size.0.saturating_sub(tw) / 2,
        6,
        clock,
        INK,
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
        size.1.saturating_sub(31),
        date,
        DIM,
        style,
    );
}

pub(super) fn calendar(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    panel(canvas, size);
    let b = body(size);
    let today = sample.now.date_naive();
    let language = ui_language::session();
    let title = language.month_year(today, false);
    let month = title.trim_end_matches(&today.year().to_string()).trim();
    let head_h = 27.0;
    {
        let mut p = pix(canvas, size);
        // Title band in Luna blue with its own gloss, flush with the body top.
        p.fill_shaded(
            (b.0, b.1, b.0 + b.2, b.1 + head_h + 1.0),
            |x, y| rr_sdf(x, y, b, 9.0).max(y - (b.1 + head_h)),
            |_, y| mix(BLUE_TOP, BLUE_BOT, (y - b.1) / head_h),
        );
        p.fill_shaded(
            (b.0, b.1, b.0 + b.2, b.1 + head_h / 2.0 + 1.0),
            |x, y| rr_sdf(x, y, b, 9.0).max(y - (b.1 + head_h / 2.0)),
            |_, _| 0x28ff_ffff,
        );
        // The paper sheet: white, hairline border and a little shadow.
        let sheet = (
            b.0 + 7.0,
            b.1 + head_h + 6.0,
            b.2 - 14.0,
            b.3 - head_h - 13.0,
        );
        p.round_rect((sheet.0, sheet.1 + 1.0, sheet.2, sheet.3), 3.0, 0x2200_0000);
        p.round_rect(sheet, 3.0, 0xffb9_c8de);
        p.round_rect(
            (sheet.0 + 1.0, sheet.1 + 1.0, sheet.2 - 2.0, sheet.3 - 2.0),
            2.5,
            0xffff_ffff,
        );
    }
    let label = month.to_uppercase();
    centred(canvas, size, size.0 / 2, 9, &label, 0xffff_ffff, style);
    let (col, left, top, row) = (25u32, 13u32, 40u32, 18u32);
    for (index, head) in language.weekday_heads().iter().enumerate() {
        let cx = left + col * index as u32 + col / 2;
        let head: String = head.chars().take(2).collect();
        centred(
            canvas,
            size,
            cx,
            top,
            &head,
            if index >= 5 { WEEKEND } else { DIM },
            style,
        );
    }
    pix(canvas, size).round_rect(
        (left as f32, (top + 17) as f32, (col * 7) as f32, 1.0),
        0.5,
        0xffc9_d5e6,
    );
    for (week_index, week) in month_grid(today).iter().enumerate() {
        let y = top + 21 + row * week_index as u32;
        for (index, day) in week.iter().enumerate() {
            let Some(day) = day else { continue };
            let cx = left + col * index as u32 + col / 2;
            let is_today = *day == today.day();
            if is_today {
                let mut p = pix(canvas, size);
                let cell = (cx as f32 - 11.0, y as f32 - 1.0, 22.0, 17.0);
                p.round_rect(cell, 4.0, 0xff17_3a82);
                gradient(
                    &mut p,
                    (cell.0 + 1.0, cell.1 + 1.0, cell.2 - 2.0, cell.3 - 2.0),
                    3.0,
                    BLUE_TOP,
                    BLUE_BOT,
                );
            }
            let color = if is_today {
                0xffff_ffff
            } else if index >= 5 {
                WEEKEND
            } else {
                INK
            };
            centred(canvas, size, cx, y, &day.to_string(), color, style);
        }
    }
}

/// One round gauge: a 270 degree track with a rounded value arc.
fn gauge(p: &mut Pix, (cx, cy): (f32, f32), r: f32, value: Option<u8>) {
    let width = 6.0;
    let sweep = 0.75 * std::f32::consts::TAU;
    let start = -sweep / 2.0;
    let arc = |p: &mut Pix, to: f32, color: u32| {
        let end = start + to;
        let ends = [start, end].map(|a| (cx + r * a.sin(), cy - r * a.cos()));
        p.fill(
            (
                cx - r - width,
                cy - r - width,
                cx + r + width,
                cy + r + width,
            ),
            color,
            |x, y| {
                let (dx, dy) = (x - cx, y - cy);
                let angle = dx.atan2(-dy);
                if (start..=end).contains(&angle) {
                    ((dx * dx + dy * dy).sqrt() - r).abs() - width / 2.0
                } else {
                    ends.iter()
                        .map(|e| ((x - e.0).powi(2) + (y - e.1).powi(2)).sqrt() - width / 2.0)
                        .fold(f32::MAX, f32::min)
                }
            },
        );
    };
    p.disc(cx, cy, r + width / 2.0 + 1.0, 0x1a1d_4fb8);
    arc(p, sweep, 0xffa9_b9d3);
    if let Some(value) = value {
        let color = if value >= 90 { ALERT } else { 0xff2a_62d4 };
        arc(p, sweep * f32::from(value.min(100)) / 100.0, color);
    }
}

pub(super) fn vitals(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    panel(canvas, size);
    let gauges = [(t("Load"), sample.load), (t("Memory"), sample.memory)];
    let slot = size.0 as f32 / 2.0;
    for (index, (label, value)) in gauges.iter().enumerate() {
        let cx = slot * index as f32 + slot / 2.0;
        let cy = 36.0;
        gauge(&mut pix(canvas, size), (cx, cy), 21.0, *value);
        let shown = value.map_or_else(|| "--".to_owned(), |v| format!("{v}%"));
        centred(canvas, size, cx as u32, 28, &shown, INK, style);
        centred(canvas, size, cx as u32, 62, label, DIM, style);
    }
}

pub(super) fn media(canvas: &mut [u8], size: (u32, u32), state: &MediaState, style: &PanelStyle) {
    panel(canvas, size);
    let inner = size.0.saturating_sub(40);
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
    text(canvas, size, 20, 11, &title, INK, style);
    text(canvas, size, 20, 30, &subtitle, DIM, style);
    let on = state.actionable();
    let playing = matches!(
        state,
        MediaState::Active(now) if now.status == crate::media_keys::Playback::Playing
    );
    let ink = if on { INK } else { 0xff9a_a8c0 };
    let mut p = pix(canvas, size);
    for (button, dx) in MEDIA_BUTTONS {
        let cx = size.0 as f32 / 2.0 + dx;
        let cy = MEDIA_BUTTON_Y;
        match button {
            MediaButton::PlayPause => {
                if on {
                    bead(&mut p, cx, cy, 14.0, 0xff7d_b2f5, BLUE_BOT, 0xff17_3a82);
                } else {
                    bead(&mut p, cx, cy, 14.0, 0xffe4_eaf4, 0xffb9_c5d9, 0xff8f_9db6);
                }
                let glyph = if on { 0xffff_ffff } else { 0xff7a_88a3 };
                if playing {
                    p.round_rect((cx - 6.0, cy - 6.5, 4.0, 13.0), 1.0, glyph);
                    p.round_rect((cx + 2.0, cy - 6.5, 4.0, 13.0), 1.0, glyph);
                } else {
                    p.polygon(
                        &[(cx - 4.0, cy - 7.5), (cx - 4.0, cy + 7.5), (cx + 7.5, cy)],
                        glyph,
                    );
                }
            }
            skip => {
                bead(&mut p, cx, cy, 12.0, 0xfff4_f7fc, 0xffb4_c2d8, 0xff6f_80a0);
                let dir = if skip == MediaButton::Previous {
                    -1.0
                } else {
                    1.0
                };
                let bar_x = cx + dir * 5.5;
                p.round_rect((bar_x - 1.2, cy - 5.0, 2.4, 10.0), 0.8, ink);
                p.polygon(
                    &[
                        (cx - dir * 5.0, cy - 5.0),
                        (cx - dir * 5.0, cy + 5.0),
                        (cx + dir * 3.0, cy),
                    ],
                    ink,
                );
            }
        }
    }
}

pub(super) fn weather(canvas: &mut [u8], size: (u32, u32), view: &WeatherView, style: &PanelStyle) {
    panel(canvas, size);
    let message = |canvas: &mut [u8], value: &str, dim: bool| {
        for (i, line) in wrap(value, size.0.saturating_sub(40), 3, style)
            .iter()
            .enumerate()
        {
            let color = if dim { DIM } else { INK };
            text(canvas, size, 20, 13 + i as u32 * 21, line, color, style);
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
    let mut p = pix(canvas, size);
    // A shallow glass dish behind the glyph keeps white clouds readable.
    p.disc(41.0, 44.0, 26.0, 0xff8f_aee0);
    p.disc(41.0, 44.0, 25.0, 0xff6e_96d8);
    p.fill_shaded(
        (14.0, 18.0, 68.0, 45.0),
        |x, y| (((x - 41.0).powi(2) + (y - 44.0).powi(2)).sqrt() - 25.0).max(y - 42.0),
        |_, _| 0x30ff_ffff,
    );
    paint_glyph_ink(
        &mut p,
        glyph,
        (41.0, 44.0),
        (0xffff_c21a, 0xffff_ffff, 0xff2a_5fc9, 0xffff_ffff),
    );
    let stale = matches!(view, WeatherView::Offline { .. });
    let temp = temperature_text(reading.temp, reading.fahrenheit);
    zoomed(
        canvas,
        size,
        80,
        8,
        &temp,
        if stale { DIM } else { INK },
        style,
        2,
    );
    text(
        canvas,
        size,
        80,
        44,
        &fit(&reading.name, size.0.saturating_sub(92), style),
        INK,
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
        62,
        &fit(&status, size.0.saturating_sub(92), style),
        DIM,
        style,
    );
}

pub(super) fn storage(
    canvas: &mut [u8],
    size: (u32, u32),
    info: Option<&widget_data::StorageInfo>,
    style: &PanelStyle,
) {
    panel(canvas, size);
    let r = body(size);
    text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 10, t("Storage"), DIM, style);
    let Some(info) = info else {
        text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 38, t("Unavailable"), DIM, style);
        return;
    };
    let headline = format!("{:.0}/{:.0} GB ({}%)", info.used_gb, info.total_gb, info.percent);
    text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 28, &fit(&headline, r.2 as u32 - 24, style), INK, style);
    let bx = r.0 + 12.0;
    let bw = r.2 - 24.0;
    let by = r.1 + 52.0;
    pix(canvas, size).round_rect((bx, by, bw, 10.0), 2.0, 0xffe0_e0d4);
    let col = if info.percent >= 90 { 0xffc9_241b } else { 0xff24_68d2 };
    pix(canvas, size).round_rect((bx + 1.0, by + 1.0, ((bw - 2.0) * f32::from(info.percent) / 100.0).max(4.0), 8.0), 1.0, col);
    text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 68, &format!("{:.0} GB free", info.free_gb), DIM, style);
}

pub(super) fn net_speed(
    canvas: &mut [u8],
    size: (u32, u32),
    net: &widget_data::NetSpeedState,
    style: &PanelStyle,
) {
    panel(canvas, size);
    let r = body(size);
    let iface = net.iface.as_deref().unwrap_or(t("Network"));
    text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 8, &fit(iface, r.2 as u32 - 24, style), DIM, style);
    if !net.available {
        text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 38, t("Offline"), DIM, style);
        return;
    }
    text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 26, &format!("D {}", widget_data::format_rate(net.rx_bps)), INK, style);
    text(canvas, size, r.0 as u32 + 100, r.1 as u32 + 26, &format!("U {}", widget_data::format_rate(net.tx_bps)), DIM, style);
    // Classic retro green oscilloscope screen
    let (sx, sy, sw, sh) = (r.0 + 12.0, r.1 + 48.0, r.2 - 24.0, 28.0);
    pix(canvas, size).round_rect((sx, sy, sw, sh), 2.0, 0xff0c_2212);
    draw_sparkline(canvas, size, (sx + 2.0, sy + 2.0, sw - 4.0, sh - 4.0), &net.history, net.hist_len, 0xff5c_e876);
}

pub(super) fn notes(
    canvas: &mut [u8],
    size: (u32, u32),
    note: &widget_data::StickyNote,
    style: &PanelStyle,
) {
    panel(canvas, size);
    let r = body(size);
    // Glossy XP yellow Post-It interior inside panel shadow frame
    pix(canvas, size).round_rect((r.0 + 2.0, r.1 + 2.0, r.2 - 4.0, r.3 - 4.0), 6.0, 0xffff_f9b2);
    pix(canvas, size).round_rect((r.0 + 2.0, r.1 + 2.0, r.2 - 4.0, 20.0), 6.0, 0xfff5_e060);
    pix(canvas, size).round_rect((r.0 + 2.0, r.1 + 12.0, r.2 - 4.0, 10.0), 0.0, 0xfff5_e060);
    let title = if note.title.is_empty() { t("Sticky note") } else { note.title.as_str() };
    text(canvas, size, r.0 as u32 + 10, r.1 as u32 + 4, &fit(title, r.2 as u32 - 20, style), 0xff30_260a, style);
    let body_txt = if note.body.is_empty() { t("Click to edit note") } else { note.body.as_str() };
    let ink = if note.body.is_empty() { 0xff74_6434 } else { 0xff2a_240e };
    for (idx, line) in wrap(body_txt, r.2 as u32 - 20, 4, style).iter().enumerate() {
        text(canvas, size, r.0 as u32 + 10, r.1 as u32 + 28 + idx as u32 * 18, line, ink, style);
    }
}

pub(super) fn timer(
    canvas: &mut [u8],
    size: (u32, u32),
    timer: &widget_data::FocusTimer,
    style: &PanelStyle,
) {
    panel(canvas, size);
    let r = body(size);
    let heading = if timer.finished { t("Done!") } else { t(timer.mode.label()) };
    text(canvas, size, r.0 as u32 + 12, r.1 as u32 + 10, heading, INK, style);
    let mode_rect = timer_button_rect(size.0, size.1, TimerButton::ToggleMode);
    pix(canvas, size).round_rect(mode_rect, 3.0, 0xffda_e2f0);
    let next_mode = if timer.mode == widget_data::TimerMode::Focus { t("Break") } else { t("Focus") };
    centred(canvas, size, (mode_rect.0 + mode_rect.2 * 0.5) as u32, mode_rect.1 as u32 + 3, &fit(next_mode, 44, style), 0xff1a_3e86, style);
    zoomed(canvas, size, r.0 as u32 + 12, r.1 as u32 + 28, &timer.remaining_text(), 0xff18_3476, style, 2);
    let sp_rect = timer_button_rect(size.0, size.1, TimerButton::StartPause);
    pix(canvas, size).round_rect(sp_rect, 3.0, 0xff30_76de);
    let sp_lbl = if timer.running { t("Pause") } else { t("Start") };
    centred(canvas, size, (sp_rect.0 + sp_rect.2 * 0.5) as u32, sp_rect.1 as u32 + 4, sp_lbl, 0xffff_ffff, style);
    let rs_rect = timer_button_rect(size.0, size.1, TimerButton::Reset);
    pix(canvas, size).round_rect(rs_rect, 3.0, 0xffe0_ded4);
    centred(canvas, size, (rs_rect.0 + rs_rect.2 * 0.5) as u32, rs_rect.1 as u32 + 4, t("Reset"), INK, style);
}

pub(super) fn updates(
    canvas: &mut [u8],
    size: (u32, u32),
    updates: &widget_data::UpdatesBadge,
    style: &PanelStyle,
) {
    panel(canvas, size);
    let r = body(size);
    let (scol, title, sub) = match updates.count {
        None => (0xff2d_6cdf, t("Not checked"), t("Click to check")),
        Some(0) => (0xff32_9e40, t("Up to date"), t("No updates")),
        Some(_n) if updates.security > 0 => (0xffc9_241b, t("Security"), t("Click to review")),
        Some(_n) => (0xffd9_8a12, t("Updates"), t("Click to install")),
    };
    let (sx, sy) = (r.0 + 31.0, r.1 + 16.0);
    pix(canvas, size).polygon(
        &[
            (sx, sy),
            (sx + 19.0, sy + 7.0),
            (sx + 16.0, sy + 30.0),
            (sx, sy + 46.0),
            (sx - 16.0, sy + 30.0),
            (sx - 19.0, sy + 7.0),
        ],
        scol,
    );
    let badge_txt = match updates.count {
        None => "?".to_owned(),
        Some(0) => "OK".to_owned(),
        Some(n) => n.min(99).to_string(),
    };
    centred(canvas, size, sx as u32, r.1 as u32 + 30, &badge_txt, 0xffff_ffff, style);
    text(canvas, size, r.0 as u32 + 60, r.1 as u32 + 16, t("Updates"), DIM, style);
    text(canvas, size, r.0 as u32 + 60, r.1 as u32 + 36, &fit(title, r.2 as u32 - 70, style), INK, style);
    text(canvas, size, r.0 as u32 + 60, r.1 as u32 + 54, &fit(sub, r.2 as u32 - 70, style), DIM, style);
}
