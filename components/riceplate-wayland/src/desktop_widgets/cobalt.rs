//! Cobalt widget style: flat, square, accent-coloured live tiles in the
//! spirit of the Windows 10 start screen. Drawn from scratch; the tile colour
//! is the rice's accent (a user accent override applies), text is white.

use super::*;

const WHITE: u32 = 0xffff_ffff;
const AMBER: u32 = 0xffff_d23f;

/// Tile colours: the accent (optionally darkened) with white-on-tile inks.
struct Tile {
    fill: u32,
    dim: u32,
    track: u32,
}

fn tile_ink(fill: u32) -> u32 {
    let [b, g, r, _] = fill.to_le_bytes().map(u32::from);
    if (r * 299 + g * 587 + b * 114) / 1000 > 155 {
        0xff11_1111
    } else {
        WHITE
    }
}

fn tile(canvas: &mut [u8], size: (u32, u32), style: &PanelStyle, shade: f32) -> Tile {
    canvas.fill(0);
    let accent = 0xff00_0000 | (style.active_accent() & 0x00ff_ffff);
    let fill = mix(accent, 0xff00_0000, shade);
    let ink = tile_ink(fill);
    pix(canvas, size).round_rect((0.0, 0.0, size.0 as f32, size.1 as f32), 0.0, fill);
    Tile {
        fill,
        dim: mix(fill, ink, 0.78),
        track: mix(fill, ink, 0.32),
    }
}

pub(super) fn digital(
    canvas: &mut [u8],
    size: (u32, u32),
    sample: &Sample,
    clock: &str,
    style: &PanelStyle,
) {
    let tile = tile(canvas, size, style, 0.0);
    let ink = tile_ink(tile.fill);
    crate::text_render::draw_rice_text_sized(canvas, size.0, size.1, 14, 10, 34.0, clock, ink, style);
    let date = ui_language::session().long_date(sample.now.date_naive());
    let year = sample.now.format("%Y").to_string();
    let date = date.trim_end_matches(&year).trim_end_matches([' ', ',']);
    text(
        canvas,
        size,
        14,
        size.1.saturating_sub(28),
        &fit(date, size.0.saturating_sub(24), style),
        tile.dim,
        style,
    );
}

pub(super) fn analog(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    let tile = tile(canvas, size, style, 0.18);
    let (cx, cy) = (size.0 as f32 / 2.0, size.1 as f32 / 2.0);
    let r = (cx.min(cy) - 14.0).max(4.0);
    let mut p = pix(canvas, size);
    p.disc(cx, cy, r, WHITE);
    p.disc(cx, cy, r - 2.5, tile.fill);
    for mark in 0..12 {
        let angle = mark as f32 * std::f32::consts::TAU / 12.0;
        let (s, c) = angle.sin_cos();
        let (outer, inner) = (r - 7.0, r - if mark % 3 == 0 { 15.0 } else { 12.0 });
        p.stroke(
            (cx + s * inner, cy - c * inner),
            (cx + s * outer, cy - c * outer),
            if mark % 3 == 0 { 2.5 } else { 1.5 },
            if mark % 3 == 0 { WHITE } else { tile.dim },
        );
    }
    let minutes = sample.now.minute() as f32;
    let hours = (sample.now.hour() % 12) as f32 + minutes / 60.0;
    for (turn, length, width) in [
        (hours / 12.0, r * 0.5, 4.5),
        (minutes / 60.0, r * 0.76, 3.0),
    ] {
        let (s, c) = (turn * std::f32::consts::TAU).sin_cos();
        p.stroke((cx, cy), (cx + s * length, cy - c * length), width, WHITE);
    }
    p.disc(cx, cy, 4.0, WHITE);
}

pub(super) fn calendar(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    let tile = tile(canvas, size, style, 0.0);
    let today = sample.now.date_naive();
    let language = ui_language::session();
    let day = today.day().to_string();
    zoomed(canvas, size, 12, 8, &day, WHITE, style, 3);
    let number_w = (rice_text_width(&day, style) + 4) * 3;
    let long = language.long_date(today);
    let weekday = long.split([',', ' ']).next().unwrap_or("").to_owned();
    let title = language.month_year(today, false);
    let month = title.trim_end_matches(&today.year().to_string()).trim();
    let x = 12 + number_w + 6;
    let room = size.0.saturating_sub(x + 8);
    text(
        canvas,
        size,
        x,
        26,
        &fit(&weekday, room, style),
        WHITE,
        style,
    );
    text(
        canvas,
        size,
        x,
        40,
        &fit(month, room, style),
        tile.dim,
        style,
    );
    // Two weeks as a flat strip: this one and the next.
    let (col, left) = (26u32, 9u32);
    let start = today - chrono::Duration::days(i64::from(today.weekday().num_days_from_monday()));
    pix(canvas, size).round_rect((12.0, 84.0, size.0 as f32 - 24.0, 1.0), 0.0, tile.track);
    for (index, head) in language.weekday_heads().iter().enumerate() {
        let cx = left + col * index as u32 + col / 2;
        let head: String = head.chars().take(2).collect();
        centred(canvas, size, cx, 94, &head, tile.dim, style);
    }
    for offset in 0..14u32 {
        let date = start + chrono::Duration::days(i64::from(offset));
        let (row, index) = (offset / 7, offset % 7);
        let cx = left + col * index + col / 2;
        let y = 120 + row * 26;
        let is_today = date == today;
        if is_today {
            pix(canvas, size).round_rect(
                (cx as f32 - 12.0, y as f32 - 3.0, 24.0, 22.0),
                0.0,
                WHITE,
            );
        }
        let color = if is_today { tile.fill } else { WHITE };
        centred(canvas, size, cx, y, &date.day().to_string(), color, style);
    }
}

pub(super) fn vitals(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    let tile = tile(canvas, size, style, 0.22);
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
        let y = 10 + index as u32 * 28;
        text(canvas, size, 14, y, label, WHITE, style);
        let vw = rice_text_width(shown, style);
        text(
            canvas,
            size,
            size.0.saturating_sub(14 + vw),
            y,
            shown,
            tile.dim,
            style,
        );
        let mut p = pix(canvas, size);
        let (bx, by, bw) = (14.0, y as f32 + 18.0, size.0 as f32 - 28.0);
        p.round_rect((bx, by, bw, 5.0), 0.0, tile.track);
        if let Some(value) = value {
            let color = if index == 0 && *value <= 20 {
                AMBER
            } else {
                WHITE
            };
            let fill = bw * f32::from((*value).min(100)) / 100.0;
            if fill >= 1.0 {
                p.round_rect((bx, by, fill, 5.0), 0.0, color);
            }
        }
    }
}

pub(super) fn media(canvas: &mut [u8], size: (u32, u32), state: &MediaState, style: &PanelStyle) {
    let tile = tile(canvas, size, style, 0.0);
    let inner = size.0.saturating_sub(28);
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
    text(canvas, size, 14, 10, &title, WHITE, style);
    text(canvas, size, 14, 30, &subtitle, tile.dim, style);
    let on = state.actionable();
    let playing = matches!(
        state,
        MediaState::Active(now) if now.status == crate::media_keys::Playback::Playing
    );
    let ink = if on { WHITE } else { tile.track };
    let mut p = pix(canvas, size);
    for (button, dx) in MEDIA_BUTTONS {
        let cx = size.0 as f32 / 2.0 + dx;
        let cy = MEDIA_BUTTON_Y;
        match button {
            MediaButton::Previous => {
                p.round_rect((cx - 8.0, cy - 6.0, 2.5, 12.0), 0.0, ink);
                p.polygon(
                    &[(cx + 7.0, cy - 7.0), (cx + 7.0, cy + 7.0), (cx - 4.0, cy)],
                    ink,
                );
            }
            MediaButton::Next => {
                p.round_rect((cx + 5.5, cy - 6.0, 2.5, 12.0), 0.0, ink);
                p.polygon(
                    &[(cx - 7.0, cy - 7.0), (cx - 7.0, cy + 7.0), (cx + 4.0, cy)],
                    ink,
                );
            }
            MediaButton::PlayPause => {
                p.disc(cx, cy, 15.0, ink);
                p.disc(cx, cy, 13.0, tile.fill);
                if playing {
                    p.round_rect((cx - 5.0, cy - 6.0, 3.5, 12.0), 0.0, ink);
                    p.round_rect((cx + 1.5, cy - 6.0, 3.5, 12.0), 0.0, ink);
                } else {
                    p.polygon(
                        &[(cx - 4.0, cy - 7.0), (cx - 4.0, cy + 7.0), (cx + 7.0, cy)],
                        ink,
                    );
                }
            }
        }
    }
}

pub(super) fn weather(canvas: &mut [u8], size: (u32, u32), view: &WeatherView, style: &PanelStyle) {
    let tile = tile(canvas, size, style, 0.0);
    let message = |canvas: &mut [u8], value: &str, dim: bool| {
        for (i, line) in wrap(value, size.0.saturating_sub(28), 3, style)
            .iter()
            .enumerate()
        {
            let color = if dim { tile.dim } else { WHITE };
            text(canvas, size, 14, 12 + i as u32 * 22, line, color, style);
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
    paint_glyph_ink(
        &mut pix(canvas, size),
        glyph,
        (38.0, 42.0),
        (AMBER, WHITE, 0xffbf_e3ff, WHITE),
    );
    let stale = matches!(view, WeatherView::Offline { .. });
    let temp = temperature_text(reading.temp, reading.fahrenheit);
    zoomed(
        canvas,
        size,
        76,
        6,
        &temp,
        if stale { tile.dim } else { WHITE },
        style,
        2,
    );
    text(
        canvas,
        size,
        78,
        42,
        &fit(&reading.name, size.0.saturating_sub(90), style),
        WHITE,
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
        78,
        64,
        &fit(&status, size.0.saturating_sub(90), style),
        tile.dim,
        style,
    );
}

pub(super) fn storage(
    canvas: &mut [u8],
    size: (u32, u32),
    info: Option<&widget_data::StorageInfo>,
    style: &PanelStyle,
) {
    let tile = tile(canvas, size, style, 0.0);
    text(canvas, size, 12, 10, t("Storage"), tile.dim, style);
    let Some(info) = info else {
        text(canvas, size, 12, 40, t("Unavailable"), tile.dim, style);
        return;
    };
    let pct = format!("{}%", info.percent);
    text(canvas, size, size.0.saturating_sub(48), 10, &pct, WHITE, style);
    let headline = format!("{:.0}/{:.0} GB", info.used_gb, info.total_gb);
    text(canvas, size, 12, 30, &headline, WHITE, style);
    let bw = size.0.saturating_sub(24) as f32;
    pix(canvas, size).round_rect((12.0, 54.0, bw, 8.0), 0.0, tile.track);
    let fill_w = (bw * f32::from(info.percent) / 100.0).max(4.0);
    let fill_col = if info.percent >= 90 { 0xffe8_1123 } else { WHITE };
    pix(canvas, size).round_rect((12.0, 54.0, fill_w, 8.0), 0.0, fill_col);
    text(canvas, size, 12, 68, &format!("{:.0} GB free", info.free_gb), tile.dim, style);
}

pub(super) fn net_speed(
    canvas: &mut [u8],
    size: (u32, u32),
    net: &widget_data::NetSpeedState,
    style: &PanelStyle,
) {
    let tile = tile(canvas, size, style, 0.08);
    let iface = net.iface.as_deref().unwrap_or(t("Network"));
    text(canvas, size, 12, 10, &fit(iface, size.0.saturating_sub(24), style), tile.dim, style);
    if !net.available {
        text(canvas, size, 12, 40, t("Offline"), tile.dim, style);
        return;
    }
    text(canvas, size, 12, 30, &format!("D {}", widget_data::format_rate(net.rx_bps)), WHITE, style);
    text(canvas, size, 106, 30, &format!("U {}", widget_data::format_rate(net.tx_bps)), tile.dim, style);
    let sw = size.0.saturating_sub(24) as f32;
    pix(canvas, size).round_rect((12.0, 54.0, sw, 28.0), 0.0, tile.track);
    draw_sparkline(canvas, size, (14.0, 56.0, sw - 4.0, 24.0), &net.history, net.hist_len, WHITE);
}

pub(super) fn notes(
    canvas: &mut [u8],
    size: (u32, u32),
    note: &widget_data::StickyNote,
    style: &PanelStyle,
) {
    // Win10 Sticky Notes style square yellow live tile (opaque corners!).
    canvas.fill(0);
    let w = size.0 as f32;
    let h = size.1 as f32;
    pix(canvas, size).round_rect((0.0, 0.0, w, h), 0.0, 0xffff_f2ab);
    pix(canvas, size).round_rect((0.0, 0.0, w, 24.0), 0.0, 0xfff0_ce42);
    let title = if note.title.is_empty() { t("Sticky note") } else { note.title.as_str() };
    text(canvas, size, 12, 5, &fit(title, size.0.saturating_sub(24), style), 0xff20_1c0c, style);
    let body = if note.body.is_empty() { t("Click to edit note") } else { note.body.as_str() };
    let ink = if note.body.is_empty() { 0xff70_6230 } else { 0xff20_1c0c };
    for (idx, line) in wrap(body, size.0.saturating_sub(24), 4, style).iter().enumerate() {
        text(canvas, size, 12, 34 + idx as u32 * 19, line, ink, style);
    }
}

pub(super) fn timer(
    canvas: &mut [u8],
    size: (u32, u32),
    timer: &widget_data::FocusTimer,
    style: &PanelStyle,
) {
    let tile = tile(canvas, size, style, 0.0);
    let heading = if timer.finished { t("Done!") } else { t(timer.mode.label()) };
    text(canvas, size, 12, 12, heading, WHITE, style);
    let mode_rect = timer_button_rect(size.0, size.1, TimerButton::ToggleMode);
    pix(canvas, size).round_rect(mode_rect, 0.0, tile.track);
    let next_mode = if timer.mode == widget_data::TimerMode::Focus { t("Break") } else { t("Focus") };
    centred(canvas, size, (mode_rect.0 + mode_rect.2 * 0.5) as u32, mode_rect.1 as u32 + 3, &fit(next_mode, 44, style), WHITE, style);
    zoomed(canvas, size, 12, 32, &timer.remaining_text(), WHITE, style, 2);
    let bw = size.0.saturating_sub(24) as f32;
    pix(canvas, size).round_rect((12.0, 64.0, bw, 4.0), 0.0, tile.track);
    pix(canvas, size).round_rect((12.0, 64.0, (bw * timer.progress_fraction()).max(2.0), 4.0), 0.0, WHITE);
    let sp_rect = timer_button_rect(size.0, size.1, TimerButton::StartPause);
    pix(canvas, size).round_rect(sp_rect, 0.0, WHITE);
    let sp_lbl = if timer.running { t("Pause") } else { t("Start") };
    centred(canvas, size, (sp_rect.0 + sp_rect.2 * 0.5) as u32, sp_rect.1 as u32 + 4, sp_lbl, 0xff10_141c, style);
    let rs_rect = timer_button_rect(size.0, size.1, TimerButton::Reset);
    pix(canvas, size).round_rect(rs_rect, 0.0, tile.track);
    centred(canvas, size, (rs_rect.0 + rs_rect.2 * 0.5) as u32, rs_rect.1 as u32 + 4, t("Reset"), WHITE, style);
}

pub(super) fn updates(
    canvas: &mut [u8],
    size: (u32, u32),
    updates: &widget_data::UpdatesBadge,
    style: &PanelStyle,
) {
    let tile = tile(canvas, size, style, 0.12);
    text(canvas, size, 12, 10, t("Updates"), tile.dim, style);
    let (count_txt, line) = match updates.count {
        None => ("--".to_owned(), t("Click to check")),
        Some(0) => ("OK".to_owned(), t("Up to date")),
        Some(n) => (n.min(999).to_string(), t("Click to install")),
    };
    zoomed(canvas, size, 12, 30, &count_txt, WHITE, style, 2);
    text(canvas, size, 12, 68, &fit(line, size.0.saturating_sub(24), style), tile.dim, style);
}
