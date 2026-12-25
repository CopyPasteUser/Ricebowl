//! Comic / Noir widget style: high-contrast skewed/chamfered panels, crisp
//! black-and-white double borders, crimson accent slashes, ransom-note clock
//! tiles, and segmented RPG-style vitals meters. Original geometric artwork.

use super::*;

const INK: u32 = 0xff0a_0a0c;
const CARD: u32 = 0xff14_1418;
const CRIMSON: u32 = 0xffd9_0416;
const WHITE: u32 = 0xffff_ffff;
const MUTED: u32 = 0xffb8_b8c0;
const TRACK: u32 = 0xff2b_2b32;
const AMBER: u32 = 0xffe5_a93c;

fn comic_card(canvas: &mut [u8], size: (u32, u32), slant: f32) {
    canvas.fill(0);
    let (w, h) = (size.0 as f32, size.1 as f32);
    let mut p = pix(canvas, size);
    // Outer white comic stroke
    p.polygon(&[(slant, 0.0), (w, 0.0), (w - slant, h), (0.0, h)], WHITE);
    // Inner obsidian fill
    p.polygon(
        &[
            (slant + 2.5, 2.5),
            (w - 2.5, 2.5),
            (w - slant - 2.5, h - 2.5),
            (2.5, h - 2.5),
        ],
        INK,
    );
    // Crimson diagonal corner slash on top-left
    p.polygon(
        &[
            (slant + 3.0, 3.0),
            (slant + 24.0, 3.0),
            (slant + 10.0, 17.0),
            (slant - 2.0, 17.0),
        ],
        CRIMSON,
    );
    // Crisp crimson bottom accent bar
    p.polygon(
        &[
            (4.0, h - 6.0),
            (w - slant - 4.0, h - 6.0),
            (w - slant - 2.5, h - 2.5),
            (2.5, h - 2.5),
        ],
        CRIMSON,
    );
}

fn fill_slant_rect(
    canvas: &mut [u8],
    size: (u32, u32),
    (x, y, w, h): (f32, f32, f32, f32),
    skew: f32,
    color: u32,
) {
    pix(canvas, size).polygon(
        &[(x + skew, y), (x + w + skew, y), (x + w, y + h), (x, y + h)],
        color,
    );
}

pub(super) fn digital(
    canvas: &mut [u8],
    size: (u32, u32),
    sample: &Sample,
    clock: &str,
    style: &PanelStyle,
) {
    comic_card(canvas, size, 8.0);
    // Ransom-note alternating crimson/black/white cutout digit tiles
    let tiles = [
        (CRIMSON, WHITE),
        (WHITE, INK),
        (INK, WHITE),
        (CRIMSON, WHITE),
        (WHITE, INK),
    ];
    let chars: Vec<char> = clock.chars().collect();
    let tile_w = 29.0f32;
    let gap = 4.0f32;
    let total_w = chars.len() as f32 * tile_w + chars.len().saturating_sub(1) as f32 * gap;
    let start_x = ((size.0 as f32 - total_w) / 2.0).max(12.0);
    for (idx, ch) in chars.iter().enumerate() {
        let (bg, fg) = tiles[idx % tiles.len()];
        let x = start_x + idx as f32 * (tile_w + gap);
        let y = if idx % 2 == 0 { 12.0 } else { 15.0 };
        fill_slant_rect(
            canvas,
            size,
            (x - 1.5, y - 1.5, tile_w + 3.0, 42.0),
            4.0,
            WHITE,
        );
        fill_slant_rect(canvas, size, (x, y, tile_w, 39.0), 4.0, bg);
        let s = ch.to_string();
        let gw = rice_text_width(&s, style) * 2;
        let gx = (x + (tile_w - gw as f32) / 2.0 + 1.0).max(0.0) as u32;
        zoomed(canvas, size, gx, (y + 5.0) as u32, &s, fg, style, 2);
    }
    // Slanted date pill along bottom
    let date = ui_language::session().long_date(sample.now.date_naive());
    let year = sample.now.format("%Y").to_string();
    let short_date = date.trim_end_matches(&year).trim_end_matches([' ', ',']);
    fill_slant_rect(
        canvas,
        size,
        (14.0, size.1 as f32 - 30.0, size.0 as f32 - 32.0, 20.0),
        4.0,
        CRIMSON,
    );
    text(
        canvas,
        size,
        22,
        size.1.saturating_sub(28),
        &fit(short_date, size.0.saturating_sub(48), style),
        WHITE,
        style,
    );
}

pub(super) fn analog(canvas: &mut [u8], size: (u32, u32), sample: &Sample, _style: &PanelStyle) {
    comic_card(canvas, size, 10.0);
    let (cx, cy) = (size.0 as f32 / 2.0, size.1 as f32 / 2.0);
    let r = (cx.min(cy) - 16.0).max(6.0);
    let mut p = pix(canvas, size);
    p.disc(cx, cy, r + 2.0, WHITE);
    p.disc(cx, cy, r - 1.0, CARD);
    for mark in 0..12 {
        let angle = mark as f32 * std::f32::consts::TAU / 12.0;
        let (s, c) = angle.sin_cos();
        let (outer, inner) = (r - 5.0, r - if mark % 3 == 0 { 15.0 } else { 10.0 });
        p.stroke(
            (cx + s * inner, cy - c * inner),
            (cx + s * outer, cy - c * outer),
            if mark % 3 == 0 { 3.0 } else { 1.5 },
            if mark % 3 == 0 { CRIMSON } else { WHITE },
        );
    }
    let minutes = sample.now.minute() as f32;
    let hours = (sample.now.hour() % 12) as f32 + minutes / 60.0;
    for (turn, length, width, color) in [
        (hours / 12.0, r * 0.52, 4.5, WHITE),
        (minutes / 60.0, r * 0.78, 3.0, CRIMSON),
    ] {
        let (s, c) = (turn * std::f32::consts::TAU).sin_cos();
        p.stroke((cx, cy), (cx + s * length, cy - c * length), width, color);
    }
    p.disc(cx, cy, 4.5, WHITE);
    p.disc(cx, cy, 2.5, CRIMSON);
}

pub(super) fn calendar(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    comic_card(canvas, size, 8.0);
    let today = sample.now.date_naive();
    let language = ui_language::session();
    // Slanted crimson header banner with bold day number
    fill_slant_rect(
        canvas,
        size,
        (10.0, 10.0, size.0 as f32 - 26.0, 44.0),
        6.0,
        CRIMSON,
    );
    let day = today.day().to_string();
    zoomed(canvas, size, 22, 10, &day, WHITE, style, 3);
    let title = language.month_year(today, false);
    let month_name = title.trim_end_matches(&today.year().to_string()).trim();
    let head_x = 26 + (rice_text_width(&day, style) + 4) * 3;
    text(
        canvas,
        size,
        head_x,
        22,
        &fit(month_name, size.0.saturating_sub(head_x + 18), style),
        WHITE,
        style,
    );

    let (col, left) = (25u32, 12u32);
    for (index, head) in language.weekday_heads().iter().enumerate() {
        let cx = left + col * index as u32 + col / 2;
        let head: String = head.chars().take(2).collect();
        centred(canvas, size, cx, 60, &head, MUTED, style);
    }
    let grid = month_grid(today);
    let step = (size.1.saturating_sub(86) / grid.len().max(1) as u32).min(22);
    for (row, week) in grid.iter().enumerate() {
        let y = 78 + row as u32 * step;
        for (index, day) in week.iter().enumerate() {
            let Some(day) = *day else { continue };
            let cx = left + col * index as u32 + col / 2;
            if day == today.day() {
                fill_slant_rect(
                    canvas,
                    size,
                    (cx as f32 - 12.0, y as f32 - 2.0, 22.0, 17.0),
                    3.0,
                    CRIMSON,
                );
            }
            centred(canvas, size, cx, y, &day.to_string(), WHITE, style);
        }
    }
}

/// Used share of the root file system in percent.
fn disk_used() -> Option<u8> {
    let mut fs = unsafe { std::mem::zeroed::<libc::statvfs>() };
    if unsafe { libc::statvfs(c"/".as_ptr(), &mut fs) } != 0 || fs.f_blocks == 0 {
        return None;
    }
    let used = fs.f_blocks - fs.f_bfree;
    Some((used * 100 / (used + fs.f_bavail).max(1)) as u8)
}

pub(super) fn vitals(canvas: &mut [u8], size: (u32, u32), sample: &Sample, style: &PanelStyle) {
    comic_card(canvas, size, 8.0);
    // The battery already has its meter in the taskbar.
    let rows = [
        ("HP // CPU", sample.load),
        ("SP // RAM", sample.memory),
        ("EXP // DISK", disk_used()),
    ];
    for (index, (tag, value)) in rows.iter().enumerate() {
        let shown = value.map_or_else(|| "N/A".to_owned(), |v| format!("{v}%"));
        let y = 14 + index as u32 * 25;
        // Stark white angled RPG tag
        fill_slant_rect(canvas, size, (14.0, y as f32, 76.0, 17.0), 3.0, WHITE);
        text(canvas, size, 19, y + 1, tag, INK, style);
        // Segmented red-block bar (8 blocks)
        let segs = 8u32;
        let filled = value.map_or(0, |v| ((u32::from(v.min(100)) * segs) + 50) / 100);
        let bx = 97.0f32;
        let seg_w = 4.5f32;
        let seg_gap = 2.0f32;
        for s in 0..segs {
            let color = if s < filled {
                if value.is_some_and(|v| v >= 90) {
                    AMBER
                } else {
                    CRIMSON
                }
            } else {
                TRACK
            };
            fill_slant_rect(
                canvas,
                size,
                (
                    bx + s as f32 * (seg_w + seg_gap),
                    y as f32 + 2.0,
                    seg_w,
                    13.0,
                ),
                2.5,
                color,
            );
        }
        let vw = rice_text_width(&shown, style);
        text(
            canvas,
            size,
            size.0.saturating_sub(14 + vw),
            y + 1,
            &shown,
            WHITE,
            style,
        );
    }
}

pub(super) fn media(canvas: &mut [u8], size: (u32, u32), state: &MediaState, style: &PanelStyle) {
    comic_card(canvas, size, 8.0);
    let inner = size.0.saturating_sub(36);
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
    text(canvas, size, 18, 12, &title, WHITE, style);
    text(canvas, size, 18, 30, &subtitle, MUTED, style);
    let on = state.actionable();
    let playing = matches!(
        state,
        MediaState::Active(now) if now.status == crate::media_keys::Playback::Playing
    );
    // 5 crisp equalizer bars on the top-right (Mockup #7).
    let bar_heights: [f32; 5] = if playing {
        [10.0, 20.0, 14.0, 22.0, 12.0]
    } else {
        [4.0, 6.0, 5.0, 7.0, 4.0]
    };
    let eq_x = size.0.saturating_sub(48) as f32;
    let eq_base = 34.0f32;
    let mut eq_p = pix(canvas, size);
    for (i, bh) in bar_heights.iter().enumerate() {
        let bx = eq_x + i as f32 * 6.5;
        let col = if playing { CRIMSON } else { TRACK };
        eq_p.round_rect((bx, eq_base - bh, 4.5, *bh), 0.0, col);
        if playing {
            eq_p.round_rect((bx, eq_base - bh, 4.5, 2.5), 0.0, WHITE);
        }
    }
    let ink = if on { WHITE } else { TRACK };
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
                p.disc(cx, cy, 15.0, if on { CRIMSON } else { TRACK });
                p.disc(cx, cy, 12.5, INK);
                if playing {
                    p.round_rect((cx - 4.5, cy - 6.0, 3.0, 12.0), 0.0, ink);
                    p.round_rect((cx + 1.5, cy - 6.0, 3.0, 12.0), 0.0, ink);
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
    comic_card(canvas, size, 8.0);
    let reading = match view {
        WeatherView::Fresh(reading) | WeatherView::Offline { reading, .. } => reading,
        WeatherView::Unconfigured => {
            text(
                canvas,
                size,
                18,
                36,
                &fit(
                    t("Weather off — set a place in Settings"),
                    size.0.saturating_sub(36),
                    style,
                ),
                MUTED,
                style,
            );
            return;
        }
        WeatherView::Loading => {
            text(
                canvas,
                size,
                18,
                36,
                &fit(t("Loading..."), size.0.saturating_sub(36), style),
                MUTED,
                style,
            );
            return;
        }
        WeatherView::Unavailable => {
            text(
                canvas,
                size,
                18,
                36,
                &fit(
                    t("Weather unavailable — offline"),
                    size.0.saturating_sub(36),
                    style,
                ),
                MUTED,
                style,
            );
            return;
        }
    };
    let temp = temperature_text(reading.temp, reading.fahrenheit);
    let glyph = widget_data::glyph_for_code(reading.code);
    fill_slant_rect(canvas, size, (14.0, 14.0, 74.0, 44.0), 5.0, CRIMSON);
    zoomed(canvas, size, 22, 16, &temp, WHITE, style, 2);
    text(
        canvas,
        size,
        98,
        18,
        &fit(&reading.name, size.0.saturating_sub(114), style),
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
        98,
        38,
        &fit(&status, size.0.saturating_sub(114), style),
        MUTED,
        style,
    );
}

pub(super) fn storage(
    canvas: &mut [u8],
    size: (u32, u32),
    info: Option<&widget_data::StorageInfo>,
    style: &PanelStyle,
) {
    comic_card(canvas, size, 8.0);
    fill_slant_rect(canvas, size, (14.0, 12.0, 86.0, 18.0), 3.0, WHITE);
    text(canvas, size, 20, 13, "STORAGE", INK, style);
    let Some(info) = info else {
        text(canvas, size, 16, 44, t("Unavailable"), MUTED, style);
        return;
    };
    text(canvas, size, size.0.saturating_sub(54), 14, &format!("{}%", info.percent), WHITE, style);
    let line = format!("{:.0}/{:.0} GB", info.used_gb, info.total_gb);
    text(canvas, size, 16, 38, &line, WHITE, style);
    let lit = ((u32::from(info.percent) * 10 + 50) / 100).min(10);
    for b in 0..10u32 {
        let bx = 16.0 + b as f32 * 16.0;
        let col = if b < lit { CRIMSON } else { 0xff2e_2e38 };
        fill_slant_rect(canvas, size, (bx, 58.0, 12.0, 11.0), 2.0, col);
    }
    text(canvas, size, 16, 74, &format!("{:.0} GB FREE", info.free_gb), MUTED, style);
}

pub(super) fn net_speed(
    canvas: &mut [u8],
    size: (u32, u32),
    net: &widget_data::NetSpeedState,
    style: &PanelStyle,
) {
    comic_card(canvas, size, 8.0);
    fill_slant_rect(canvas, size, (14.0, 10.0, 88.0, 17.0), 3.0, WHITE);
    text(canvas, size, 20, 11, "NET LINK", INK, style);
    if !net.available {
        text(canvas, size, 16, 44, t("Offline"), MUTED, style);
        return;
    }
    text(canvas, size, 16, 33, &format!("D {}", widget_data::format_rate(net.rx_bps)), WHITE, style);
    text(canvas, size, 106, 33, &format!("U {}", widget_data::format_rate(net.tx_bps)), MUTED, style);
    let sw = size.0.saturating_sub(36) as f32;
    fill_slant_rect(canvas, size, (16.0, 54.0, sw, 26.0), 3.0, 0xff18_0e12);
    draw_sparkline(canvas, size, (18.0, 56.0, sw - 4.0, 22.0), &net.history, net.hist_len, CRIMSON);
}

pub(super) fn notes(
    canvas: &mut [u8],
    size: (u32, u32),
    note: &widget_data::StickyNote,
    style: &PanelStyle,
) {
    comic_card(canvas, size, 8.0);
    fill_slant_rect(canvas, size, (14.0, 12.0, 112.0, 20.0), 4.0, CRIMSON);
    let title = if note.title.is_empty() { "MEMO" } else { note.title.as_str() };
    text(canvas, size, 22, 14, &fit(&title.to_uppercase(), 98, style), WHITE, style);
    let body = if note.body.is_empty() { t("Click to edit note") } else { note.body.as_str() };
    let ink = if note.body.is_empty() { MUTED } else { WHITE };
    for (idx, line) in wrap(body, size.0.saturating_sub(36), 4, style).iter().enumerate() {
        text(canvas, size, 18, 42 + idx as u32 * 19, line, ink, style);
    }
}

pub(super) fn timer(
    canvas: &mut [u8],
    size: (u32, u32),
    timer: &widget_data::FocusTimer,
    style: &PanelStyle,
) {
    comic_card(canvas, size, 8.0);
    let heading = if timer.finished { "CLEAR!" } else if timer.mode == widget_data::TimerMode::Focus { "FOCUS" } else { "BREAK" };
    fill_slant_rect(canvas, size, (14.0, 10.0, 68.0, 18.0), 3.0, WHITE);
    text(canvas, size, 20, 11, heading, INK, style);
    let mode_rect = timer_button_rect(size.0, size.1, TimerButton::ToggleMode);
    fill_slant_rect(canvas, size, mode_rect, 3.0, 0xff28_2832);
    let next_mode = if timer.mode == widget_data::TimerMode::Focus { "BRK" } else { "FOC" };
    centred(canvas, size, (mode_rect.0 + mode_rect.2 * 0.5) as u32, mode_rect.1 as u32 + 3, next_mode, WHITE, style);
    zoomed(canvas, size, 18, 34, &timer.remaining_text(), WHITE, style, 2);
    let sp_rect = timer_button_rect(size.0, size.1, TimerButton::StartPause);
    fill_slant_rect(canvas, size, sp_rect, 3.0, CRIMSON);
    let sp_lbl = if timer.running { t("Pause") } else { t("Start") };
    centred(canvas, size, (sp_rect.0 + sp_rect.2 * 0.5) as u32, sp_rect.1 as u32 + 4, &sp_lbl.to_uppercase(), WHITE, style);
    let rs_rect = timer_button_rect(size.0, size.1, TimerButton::Reset);
    fill_slant_rect(canvas, size, rs_rect, 3.0, WHITE);
    centred(canvas, size, (rs_rect.0 + rs_rect.2 * 0.5) as u32, rs_rect.1 as u32 + 4, &t("Reset").to_uppercase(), INK, style);
}

pub(super) fn updates(
    canvas: &mut [u8],
    size: (u32, u32),
    updates: &widget_data::UpdatesBadge,
    style: &PanelStyle,
) {
    comic_card(canvas, size, 8.0);
    fill_slant_rect(canvas, size, (14.0, 10.0, 112.0, 18.0), 3.0, CRIMSON);
    text(canvas, size, 20, 11, "PATCH RADAR", WHITE, style);
    let (big, sub) = match updates.count {
        None => ("--".to_owned(), "STANDBY"),
        Some(0) => ("CLEAR".to_owned(), "NO PATCHES"),
        Some(n) => (format!("{n}"), "TARGETS"),
    };
    zoomed(canvas, size, 18, 36, &big, WHITE, style, 2);
    text(canvas, size, 18, 70, sub, MUTED, style);
}
