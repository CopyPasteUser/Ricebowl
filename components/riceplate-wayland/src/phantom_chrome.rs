//! Noir-Comic shell chrome, floating dock, reveal animations, and UI sound
//! helper for the `phantom` rice. Original geometric artwork only.

use std::{
    process::{Command, Stdio},
    sync::Mutex,
    time::{Duration, Instant},
};

use crate::{
    app_icons,
    meridian_dock::{DockEntry, DockLayout, DockPosition},
    panel_chrome::ButtonVisual,
    raster,
    recipe::PanelStyle,
};

pub const INK: u32 = 0xff0a_0a0c;
pub const CARD: u32 = 0xff14_1418;
pub const CRIMSON: u32 = 0xffd9_0416;
pub const CRIMSON_HI: u32 = 0xffff_1f33;
pub const WHITE: u32 = 0xffff_ffff;
pub const MUTED: u32 = 0xffb8_b8c0;
pub const MENU_REVEAL_DURATION: Duration = Duration::from_millis(140);

fn fill_poly(canvas: &mut [u8], width: u32, height: u32, pts: &[(f32, f32)], color: u32) {
    if pts.len() < 3 || width == 0 || height == 0 {
        return;
    }
    let min_y = pts
        .iter()
        .map(|p| p.1)
        .fold(f32::INFINITY, f32::min)
        .floor()
        .max(0.0) as u32;
    let max_y = pts
        .iter()
        .map(|p| p.1)
        .fold(f32::NEG_INFINITY, f32::max)
        .ceil()
        .min((height - 1) as f32) as u32;
    let px_bytes = color.to_le_bytes();
    let mut xs = Vec::with_capacity(pts.len());
    for y in min_y..=max_y {
        let sy = y as f32 + 0.5;
        xs.clear();
        for i in 0..pts.len() {
            let (x0, y0) = pts[i];
            let (x1, y1) = pts[(i + 1) % pts.len()];
            if (y0 <= sy && y1 > sy) || (y1 <= sy && y0 > sy) {
                xs.push(x0 + (sy - y0) * (x1 - x0) / (y1 - y0));
            }
        }
        xs.sort_by(|a, b| a.total_cmp(b));
        for pair in xs.chunks_exact(2) {
            let x0 = pair[0].floor().max(0.0) as u32;
            let x1 = pair[1].ceil().min(width as f32) as u32;
            for x in x0..x1 {
                let idx = ((y * width + x) * 4) as usize;
                if idx + 4 <= canvas.len() {
                    canvas[idx..idx + 4].copy_from_slice(&px_bytes);
                }
            }
        }
    }
}

fn fill_slant_rect(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (x, y, w, h): (f32, f32, f32, f32),
    skew: f32,
    color: u32,
) {
    fill_poly(
        canvas,
        width,
        height,
        &[(x + skew, y), (x + w + skew, y), (x + w, y + h), (x, y + h)],
        color,
    );
}

fn draw_star(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (cx, cy): (f32, f32),
    (r_out, r_in): (f32, f32),
    angle_deg: f32,
    color: u32,
) {
    let mut pts = [(0.0f32, 0.0f32); 10];
    for (i, pt) in pts.iter_mut().enumerate() {
        let a = (angle_deg + i as f32 * 36.0).to_radians();
        let r = if i % 2 == 0 { r_out } else { r_in };
        *pt = (cx + a.cos() * r, cy + a.sin() * r);
    }
    fill_poly(canvas, width, height, &pts, color);
}

/// Slanted Noir-Comic top bar background with white/crimson bottom slash border.
pub fn paint_topbar_bg(canvas: &mut [u8], width: u32, height: u32) {
    let bg = INK;
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&bg.to_le_bytes());
    }
    // Subtle diagonal comic ink stripes along the bar.
    let step = 120.0f32;
    let mut x = -40.0f32;
    while x < width as f32 + step {
        fill_poly(
            canvas,
            width,
            height,
            &[
                (x + 14.0, 0.0),
                (x + 34.0, 0.0),
                (x + 20.0, height as f32),
                (x, height as f32),
            ],
            CARD,
        );
        x += step;
    }
    // Left crimson slash wedge + B&W geometric star accents anchoring the HUD.
    let wedge_w = 186.0f32.min(width as f32 * 0.3);
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, 0.0),
            (wedge_w + 18.0, 0.0),
            (wedge_w - 6.0, height as f32),
            (0.0, height as f32),
        ],
        0xff26_0509,
    );
    draw_star(canvas, width, height, (176.0, 10.0), (8.0, 3.2), -14.0, WHITE);
    draw_star(canvas, width, height, (192.0, 30.0), (5.0, 2.0), 18.0, CRIMSON);
    // Crisp white-over-crimson bottom comic slash rule.
    if height >= 5 {
        raster::fill_rect(canvas, width, height, 0, height - 5, width, 2, WHITE);
        raster::fill_rect(canvas, width, height, 0, height - 3, width, 3, CRIMSON);
    } else if height >= 2 {
        raster::fill_rect(canvas, width, height, 0, height - 2, width, 2, CRIMSON);
    }
    // Slanted crimson highlight flare on bottom-left.
    let flare_w = 240.0f32.min(width as f32 * 0.3);
    fill_poly(
        canvas,
        width,
        height,
        &[
            (0.0, height.saturating_sub(6) as f32),
            (flare_w, height.saturating_sub(6) as f32),
            (flare_w - 14.0, height as f32),
            (0.0, height as f32),
        ],
        CRIMSON_HI,
    );
}

/// Skewed parallelogram launcher button with 5-point star badge and hover-tilt flash.
pub fn paint_topbar_launcher(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, item_w): (u32, u32),
    visual: ButtonVisual,
    label: &str,
    style: &PanelStyle,
) {
    let active = visual != ButtonVisual::Normal;
    let lift = match visual {
        ButtonVisual::Hovered => 2.0f32,
        ButtonVisual::Pressed => 0.0f32,
        ButtonVisual::Normal => 0.0f32,
    };
    let bx = x as f32 + 4.0 + if active { 2.0 } else { 0.0 };
    let by = (height.saturating_sub(30) as f32 * 0.5).max(3.0) - lift;
    let bw = (item_w as f32 - 12.0).max(24.0);
    let bh = (height.saturating_sub(12) as f32).clamp(18.0, 26.0);
    let skew = 6.0f32;

    // Hard comic drop shadow (crimson flash on hover).
    fill_slant_rect(
        canvas,
        width,
        height,
        (bx + 3.0, by + 3.0, bw, bh),
        skew,
        if active { CRIMSON_HI } else { WHITE },
    );
    // Outer stroke & fill.
    let (fill, fg) = if active { (WHITE, INK) } else { (CRIMSON, WHITE) };
    fill_slant_rect(canvas, width, height, (bx - 1.5, by - 1.5, bw + 3.0, bh + 3.0), skew, WHITE);
    fill_slant_rect(canvas, width, height, (bx, by, bw, bh), skew, fill);
    draw_star(
        canvas,
        width,
        height,
        (bx + 14.0, by + bh * 0.5),
        (7.0, 2.8),
        if active { 6.0 } else { -18.0 },
        if active { CRIMSON } else { WHITE },
    );
    let text_x = (bx + 24.0) as u32;
    let text_y = (by + (bh - 13.0) * 0.5).max(0.0) as u32;
    crate::draw_rice_text(canvas, width, height, text_x, text_y, label, fg, style);
}

/// Skewed Noir-Comic status/clock pill with crimson hover flash.
pub fn paint_topbar_pill(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, item_w): (u32, u32),
    active: bool,
) {
    let bx = x as f32 + 2.0;
    let by = (height.saturating_sub(26) as f32 * 0.5).max(3.0) - if active { 1.5 } else { 0.0 };
    let bw = (item_w as f32 - 6.0).max(16.0);
    let bh = (height.saturating_sub(14) as f32).clamp(16.0, 24.0);
    let skew = 4.0f32;
    if active {
        fill_slant_rect(canvas, width, height, (bx + 2.0, by + 2.0, bw, bh), skew, WHITE);
        fill_slant_rect(canvas, width, height, (bx, by, bw, bh), skew, CRIMSON);
    } else {
        fill_slant_rect(canvas, width, height, (bx - 1.0, by - 1.0, bw + 2.0, bh + 2.0), skew, MUTED);
        fill_slant_rect(canvas, width, height, (bx, by, bw, bh), skew, CARD);
    }
}

/// Floating centered Noir-Comic dock reusing `meridian_dock`'s layout and entries.
#[allow(clippy::too_many_arguments)]
pub fn paint_dock(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    layout: &DockLayout,
    entries: &[DockEntry],
    focused_entry: Option<usize>,
    dragging_out_pin: Option<(usize, u8)>,
    bounce_phase: f64,
) {
    canvas.fill(0);
    let p = layout.pill;
    let skew = 10.0f32;
    if p.w > 8 && p.h > 8 {
        let px = p.x as f32;
        let py = p.y as f32;
        let pw = p.w as f32;
        let ph = p.h as f32;
        // Hard comic offset shadow.
        fill_slant_rect(canvas, width, height, (px + 4.0, py + 4.0, pw, ph), skew, 0xaa00_0000);
        // Thick white outer sticker frame.
        fill_slant_rect(canvas, width, height, (px - 2.0, py - 2.0, pw + 4.0, ph + 4.0), skew, WHITE);
        // Obsidian inner fill.
        fill_slant_rect(canvas, width, height, (px, py, pw, ph), skew, INK);
        // Bold crimson bottom slash rail.
        fill_slant_rect(canvas, width, height, (px + 2.0, py + ph - 5.0, pw - 4.0, 4.0), skew * 0.25, CRIMSON);
        // Corner 5-point comic star accents.
        draw_star(canvas, width, height, (px + 10.0, py + 6.0), (5.5, 2.2), -18.0, CRIMSON_HI);
        draw_star(
            canvas,
            width,
            height,
            (px + pw - 2.0, py + ph - 6.0),
            (5.0, 2.0),
            12.0,
            WHITE,
        );
    }

    let (buf_w, buf_h) = (width, height);
    for (idx, placed) in layout.items.iter().enumerate() {
        let Some(entry) = entries.get(placed.entry_index) else {
            continue;
        };
        match entry {
            DockEntry::Trash { full } => {
                let is_focused = focused_entry == Some(idx);
                let rect = placed.rect;
                let border_col = if is_focused { CRIMSON_HI } else { WHITE };
                let fill_col = if *full || is_focused { CRIMSON } else { CARD };
                fill_slant_rect(
                    canvas,
                    width,
                    height,
                    (rect.x as f32 - 2.0, rect.y as f32 - 2.0, rect.w as f32 + 4.0, rect.h as f32 + 4.0),
                    3.0,
                    border_col,
                );
                fill_slant_rect(
                    canvas,
                    width,
                    height,
                    (rect.x as f32 - 0.5, rect.y as f32 - 0.5, rect.w as f32 + 1.0, rect.h as f32 + 1.0),
                    3.0,
                    fill_col,
                );
                crate::draw_rice_text(
                    canvas,
                    width,
                    height,
                    rect.x + rect.w / 4,
                    rect.y + rect.h / 3,
                    if *full { "!" } else { "X" },
                    WHITE,
                    style,
                );
            }
            DockEntry::Separator => {
                let sx = placed.rect.x as f32 + placed.rect.w as f32 * 0.5;
                fill_poly(
                    canvas,
                    width,
                    height,
                    &[
                        (sx + 2.0, placed.rect.y as f32 + 6.0),
                        (sx + 4.5, placed.rect.y as f32 + 6.0),
                        (sx - 2.0, (placed.rect.y + placed.rect.h) as f32 - 6.0),
                        (sx - 4.5, (placed.rect.y + placed.rect.h) as f32 - 6.0),
                    ],
                    CRIMSON,
                );
            }
            DockEntry::App(app) => {
                let is_focused = focused_entry == Some(idx);
                let mut rect = placed.rect;
                if app.launching {
                    let lift = (bounce_phase.sin().abs() * 8.0).round() as u32;
                    match layout.position {
                        DockPosition::Bottom => rect.y = rect.y.saturating_sub(lift),
                        DockPosition::Left => rect.x = rect.x.saturating_add(lift),
                        DockPosition::Right => rect.x = rect.x.saturating_sub(lift),
                    }
                } else if is_focused && !style.look.reduce_motion {
                    rect.y = rect.y.saturating_sub(3);
                }

                // Sticker tile backing with crimson flash when focused/hovered.
                let fx = rect.x as f32 - 2.0;
                let fy = rect.y as f32 - 2.0;
                let fw = rect.w as f32 + 4.0;
                let fh = rect.h as f32 + 4.0;
                let border_col = if is_focused { CRIMSON_HI } else { WHITE };
                let fill_col = if is_focused { CRIMSON } else { CARD };
                fill_slant_rect(canvas, width, height, (fx, fy, fw, fh), 3.0, border_col);
                fill_slant_rect(canvas, width, height, (fx + 1.5, fy + 1.5, fw - 3.0, fh - 3.0), 3.0, fill_col);

                let faded =
                    matches!(dragging_out_pin, Some((pin, _)) if app.pin_index == Some(pin));
                let tile_alpha = match dragging_out_pin {
                    Some((pin, alpha)) if app.pin_index == Some(pin) => alpha,
                    _ => 0xff,
                };
                const DOCK_ICON_CACHE_PX: u32 = 96;
                let phys_rect = raster::scaled_rect(rect.x + 2, rect.y + 2, rect.w.saturating_sub(4), rect.h.saturating_sub(4));
                let bitmap = app
                    .desktop_path
                    .as_deref()
                    .and_then(|path| app_icons::start_icon(path, DOCK_ICON_CACHE_PX))
                    .or_else(|| app_icons::sized_bitmap(&app.app_id, DOCK_ICON_CACHE_PX));

                if let Some(bmp) = bitmap {
                    raster::blit_rgba_px(
                        canvas,
                        (buf_w, buf_h),
                        phys_rect,
                        (bmp.size, bmp.size),
                        |x, y| {
                            let i = ((y * bmp.size + x) * 4) as usize;
                            let mut px = [
                                bmp.rgba[i],
                                bmp.rgba[i + 1],
                                bmp.rgba[i + 2],
                                bmp.rgba[i + 3],
                            ];
                            if faded {
                                px[3] = ((u32::from(px[3]) * u32::from(tile_alpha)) / 255) as u8;
                            }
                            px
                        },
                    );
                } else {
                    let initial = app.label.chars().next().unwrap_or('?').to_ascii_uppercase();
                    let label = initial.to_string();
                    crate::draw_rice_text(
                        canvas,
                        width,
                        height,
                        rect.x + rect.w / 3,
                        rect.y + rect.h / 3,
                        &label,
                        WHITE,
                        style,
                    );
                }

                // Active / running indicator: crisp crimson star/diamond bar beneath tile.
                if !app.windows.is_empty() {
                    let ix = rect.x as f32 + rect.w as f32 * 0.5;
                    let iy = (rect.y + rect.h + 4) as f32;
                    draw_star(canvas, width, height, (ix, iy), (4.5, 1.8), -18.0, CRIMSON_HI);
                }
            }
        }
    }
}

/// Ease-out cubic progress in `0.0..=1.0` for diagonal slide/slash menu reveals.
pub fn menu_reveal_progress(opened_at: Option<Instant>, now: Instant, reduce_motion: bool) -> f32 {
    if reduce_motion {
        return 1.0;
    }
    let Some(start) = opened_at else {
        return 1.0;
    };
    let elapsed = now.saturating_duration_since(start);
    let t = (elapsed.as_secs_f32() / MENU_REVEAL_DURATION.as_secs_f32()).clamp(0.0, 1.0);
    1.0 - (1.0 - t).powi(3)
}

/// Draw a crisp diagonal crimson slash sweep across a revealing menu surface.
pub fn paint_menu_slash_overlay(canvas: &mut [u8], width: u32, height: u32, progress: f32) {
    if progress >= 0.99 || width < 8 || height < 8 {
        return;
    }
    let w = width as f32;
    let h = height as f32;
    let x = -40.0 + progress * (w + 80.0);
    let band = 16.0 * (1.0 - progress * 0.5);
    fill_poly(
        canvas,
        width,
        height,
        &[(x + 28.0, 0.0), (x + 28.0 + band, 0.0), (x + band, h), (x, h)],
        CRIMSON_HI,
    );
}

static LAST_UI_SOUND: Mutex<Option<Instant>> = Mutex::new(None);

/// Fire-and-forget Phantom UI sound (`menu-open`, `click`, `focus`), throttled to
/// avoid spam and silently skipped when disabled in `rice-sounds.json`.
pub fn play_ui_sound(event: &str) {
    let min_gap = if event == "focus" {
        Duration::from_millis(80)
    } else {
        Duration::from_millis(35)
    };
    if let Ok(mut guard) = LAST_UI_SOUND.lock() {
        let now = Instant::now();
        if let Some(prev) = *guard {
            if now.saturating_duration_since(prev) < min_gap {
                return;
            }
        }
        *guard = Some(now);
    }
    let event = event.to_string();
    std::thread::spawn(move || {
        let (enabled, volume) = read_phantom_sound_prefs(&event);
        if !enabled || volume == 0 {
            return;
        }
        let installed = format!("/usr/lib/ricebowl-wayland/assets/sounds/phantom/{event}.ogg");
        let path = if std::path::Path::new(&installed).is_file() {
            installed
        } else {
            let repo = format!("assets/sounds/phantom/{event}.ogg");
            if std::path::Path::new(&repo).is_file() {
                repo
            } else {
                return;
            }
        };
        let vol_arg = format!("--volume={:.2}", volume.min(100) as f32 / 100.0);
        let mut child = match Command::new("pw-play")
            .arg(&vol_arg)
            .arg(&path)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
        {
            Ok(c) => c,
            Err(_) => {
                let pa_vol = format!("--volume={}", (volume.min(100) as u32 * 65536) / 100);
                match Command::new("paplay")
                    .arg(&pa_vol)
                    .arg(&path)
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()
                {
                    Ok(c) => c,
                    Err(_) => return,
                }
            }
        };
        let _ = child.wait();
    });
}

fn read_phantom_sound_prefs(event: &str) -> (bool, u8) {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(std::path::PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|h| std::path::PathBuf::from(h).join(".config")));
    let Some(path) = base.map(|b| b.join("ricebowl/rice-sounds.json")) else {
        return (true, 75);
    };
    let Ok(text) = std::fs::read_to_string(path) else {
        return (true, 75);
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&text) else {
        return (true, 75);
    };
    if let Some(muted) = value
        .get("muted")
        .and_then(|m| m.get("phantom"))
        .and_then(|v| v.as_array())
    {
        if muted.iter().any(|item| item.as_str() == Some(event)) {
            return (false, 0);
        }
    }
    if let Some(entry) = value.get("phantom") {
        let enabled = entry.get("enabled").and_then(|v| v.as_bool()).unwrap_or(true);
        let volume = entry.get("volume").and_then(|v| v.as_u64()).unwrap_or(75) as u8;
        return (enabled, volume.min(100));
    }
    (true, 75)
}

// ---------------------------------------------------------------------------
// Full-width slanted Topbar HUD, Bottom Taskbar, Start Menu & Control Center
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TopbarTab {
    Apps,
    Files,
    Terminal,
    Network,
    System,
}

pub const TOPBAR_TABS: [(TopbarTab, &str); 5] = [
    (TopbarTab::Apps, "APPS"),
    (TopbarTab::Files, "FILES"),
    (TopbarTab::Terminal, "TERMINAL"),
    (TopbarTab::Network, "NETWORK"),
    (TopbarTab::System, "SYSTEM"),
];

const TOPBAR_TAB_START_X: u32 = 186;
const TOPBAR_TAB_W: u32 = 96;
const TOPBAR_TAB_GAP: u32 = 6;

fn topbar_tab_rect(index: usize, height: u32) -> (f32, f32, f32, f32) {
    let x = TOPBAR_TAB_START_X + index as u32 * (TOPBAR_TAB_W + TOPBAR_TAB_GAP);
    let bh = (height.saturating_sub(14) as f32).clamp(20.0, 28.0);
    let by = (height.saturating_sub(5) as f32 - bh) * 0.5;
    (x as f32, by.max(3.0), TOPBAR_TAB_W as f32, bh)
}

pub fn current_date_str() -> String {
    let mut tm = unsafe { std::mem::zeroed::<libc::tm>() };
    let now = unsafe { libc::time(std::ptr::null_mut()) };
    unsafe { libc::localtime_r(&now, &mut tm) };
    let wday = match tm.tm_wday {
        0 => "SUN",
        1 => "MON",
        2 => "TUE",
        3 => "WED",
        4 => "THU",
        5 => "FRI",
        _ => "SAT",
    };
    format!("{:02}/{:02} {wday}", tm.tm_mon + 1, tm.tm_mday)
}

/// Oversized slanted Date/Time HUD block + 5 slanted parallelogram navigation tabs.
pub fn paint_topbar_hud(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    style: &PanelStyle,
    date_str: &str,
    time_str: &str,
    hovered_tab: Option<TopbarTab>,
) {
    // Left slanted Date/Time HUD block.
    let hx = 6.0f32;
    let hy = 4.0f32;
    let hw = 160.0f32;
    let hh = (height.saturating_sub(11) as f32).clamp(22.0, 38.0);
    let skew = 8.0f32;
    fill_slant_rect(canvas, width, height, (hx + 3.0, hy + 2.0, hw, hh), skew, CRIMSON);
    fill_slant_rect(
        canvas,
        width,
        height,
        (hx - 1.5, hy - 1.5, hw + 3.0, hh + 3.0),
        skew,
        WHITE,
    );
    fill_slant_rect(canvas, width, height, (hx, hy, hw, hh), skew, INK);
    fill_slant_rect(canvas, width, height, (hx, hy, 54.0, hh), skew, CRIMSON);
    draw_star(
        canvas,
        width,
        height,
        (hx + 16.0, hy + hh * 0.5),
        (6.5, 2.6),
        -18.0,
        WHITE,
    );
    let time_y = (hy + (hh - 13.0) * 0.5).max(0.0) as u32;
    crate::draw_rice_text(canvas, width, height, (hx + 28.0) as u32, time_y, time_str, WHITE, style);
    crate::draw_rice_text(
        canvas,
        width,
        height,
        (hx + 72.0) as u32,
        time_y,
        date_str,
        WHITE,
        style,
    );

    // 5 slanted parallelogram tabs.
    let max_tabs_right = width.saturating_sub(260);
    for (i, (tab, label)) in TOPBAR_TABS.iter().enumerate() {
        let (tx, ty, tw, th) = topbar_tab_rect(i, height);
        if tx + tw + 8.0 > max_tabs_right as f32 {
            break;
        }
        let active = hovered_tab == Some(*tab);
        let lift = if active { 2.0 } else { 0.0 };
        let t_skew = 6.0f32;
        if active {
            fill_slant_rect(
                canvas,
                width,
                height,
                (tx + 2.0, ty + 2.0 - lift, tw, th),
                t_skew,
                WHITE,
            );
            fill_slant_rect(
                canvas,
                width,
                height,
                (tx - 1.0, ty - 1.0 - lift, tw + 2.0, th + 2.0),
                t_skew,
                WHITE,
            );
            fill_slant_rect(
                canvas,
                width,
                height,
                (tx, ty - lift, tw, th),
                t_skew,
                CRIMSON,
            );
        } else {
            fill_slant_rect(
                canvas,
                width,
                height,
                (tx - 1.0, ty - 1.0, tw + 2.0, th + 2.0),
                t_skew,
                WHITE,
            );
            fill_slant_rect(canvas, width, height, (tx, ty, tw, th), t_skew, CARD);
        }
        let label_y = (ty - lift + (th - 13.0) * 0.5).max(0.0) as u32;
        crate::draw_rice_text(
            canvas,
            width,
            height,
            (tx + 12.0) as u32,
            label_y,
            label,
            WHITE,
            style,
        );
    }
}

pub fn hit_topbar_tab((width, height): (u32, u32), (x, y): (f64, f64)) -> Option<TopbarTab> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
        return None;
    }
    let max_tabs_right = width.saturating_sub(260) as f64;
    for (i, (tab, _)) in TOPBAR_TABS.iter().enumerate() {
        let (tx, ty, tw, th) = topbar_tab_rect(i, height);
        if (tx + tw + 8.0) as f64 > max_tabs_right {
            break;
        }
        if x >= tx as f64 && x <= (tx + tw + 6.0) as f64 && y >= 0.0 && y <= height as f64 && ty >= 0.0 && th > 0.0 {
            return Some(*tab);
        }
    }
    None
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TaskbarHit {
    StartMenu,
    Window(usize),
    ControlCenter,
}

pub struct TaskbarWindow<'a> {
    pub title: &'a str,
    pub active: bool,
    pub minimized: bool,
}

const TB_START_X: f32 = 10.0;
const TB_START_W: f32 = 168.0;
const TB_TRAY_W: f32 = 216.0;
const TB_MAX_WINDOWS: usize = 8;

fn taskbar_window_rect(
    index: usize,
    count: usize,
    (width, height): (u32, u32),
) -> (f32, f32, f32, f32) {
    let tray_x = width.saturating_sub(TB_TRAY_W as u32 + 10) as f32;
    let avail = (tray_x - 196.0).max(0.0);
    let shown = count.min(TB_MAX_WINDOWS).max(1) as f32;
    let gap = 8.0f32;
    let tab_w = ((avail - gap * (shown - 1.0)) / shown).clamp(96.0, 210.0);
    let x = 192.0 + index as f32 * (tab_w + gap);
    let bh = (height.saturating_sub(14) as f32).clamp(24.0, 36.0);
    let by = (height as f32 - bh) * 0.5 + 1.5;
    (x, by, tab_w, bh)
}

fn compact_title(s: &str, max_chars: usize) -> String {
    let mut out = String::new();
    for (i, ch) in s.chars().enumerate() {
        if i >= max_chars {
            out.push_str("..");
            break;
        }
        out.push(ch);
    }
    out
}

/// Full-width slanted Noir-Comic bottom taskbar (matching mockups #2, #4, #5, #7).
#[allow(clippy::too_many_arguments)]
pub fn paint_taskbar(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    style: &PanelStyle,
    windows: &[TaskbarWindow<'_>],
    status: &crate::system_status::SystemStatus,
    power: &crate::power::PowerStatus,
    hovered: Option<TaskbarHit>,
    menu_open: bool,
    cc_open: bool,
) {
    // Base obsidian fill.
    for px in canvas.chunks_exact_mut(4) {
        px.copy_from_slice(&INK.to_le_bytes());
    }
    // Subtle dark comic stripes and background stars.
    let step = 140.0f32;
    let mut sx = -30.0f32;
    while sx < width as f32 + step {
        fill_poly(
            canvas,
            width,
            height,
            &[
                (sx + 16.0, 0.0),
                (sx + 44.0, 0.0),
                (sx + 24.0, height as f32),
                (sx - 4.0, height as f32),
            ],
            CARD,
        );
        draw_star(canvas, width, height, (sx + 78.0, height as f32 * 0.55), (14.0, 5.5), -12.0, CARD);
        sx += step;
    }
    // Crisp white top border + crimson corner slashes.
    if height >= 4 {
        raster::fill_rect(canvas, width, height, 0, 0, width, 3, WHITE);
        fill_poly(
            canvas,
            width,
            height,
            &[(0.0, 0.0), (195.0, 0.0), (182.0, 5.0), (0.0, 5.0)],
            CRIMSON,
        );
        let right_slash = width.saturating_sub(235) as f32;
        fill_poly(
            canvas,
            width,
            height,
            &[
                (right_slash + 12.0, 0.0),
                (width as f32, 0.0),
                (width as f32, 5.0),
                (right_slash, 5.0),
            ],
            CRIMSON,
        );
    }

    // Left slanted Start button ("PHANTOM MENU").
    let bh = (height.saturating_sub(14) as f32).clamp(24.0, 36.0);
    let by = (height as f32 - bh) * 0.5 + 1.5;
    let start_active = menu_open || hovered == Some(TaskbarHit::StartMenu);
    let lift = if start_active { 1.5 } else { 0.0 };
    fill_slant_rect(
        canvas,
        width,
        height,
        (TB_START_X + 3.0, by + 2.0 - lift, TB_START_W, bh),
        8.0,
        if start_active { CRIMSON_HI } else { WHITE },
    );
    fill_slant_rect(
        canvas,
        width,
        height,
        (TB_START_X - 1.5, by - 1.5 - lift, TB_START_W + 3.0, bh + 3.0),
        8.0,
        WHITE,
    );
    fill_slant_rect(
        canvas,
        width,
        height,
        (TB_START_X, by - lift, TB_START_W, bh),
        8.0,
        if start_active { WHITE } else { CRIMSON },
    );
    draw_star(
        canvas,
        width,
        height,
        (TB_START_X + 18.0, by - lift + bh * 0.5),
        (7.5, 3.0),
        if start_active { 8.0 } else { -18.0 },
        if start_active { CRIMSON } else { WHITE },
    );
    let label_y = (by - lift + (bh - 13.0) * 0.5).max(0.0) as u32;
    crate::draw_rice_text(
        canvas,
        width,
        height,
        (TB_START_X + 30.0) as u32,
        label_y,
        "PHANTOM MENU",
        if start_active { INK } else { WHITE },
        style,
    );

    // Center slanted open-window buttons.
    let tray_x = width.saturating_sub(TB_TRAY_W as u32 + 10) as f32;
    for (i, win) in windows.iter().take(TB_MAX_WINDOWS).enumerate() {
        let (wx, wy, ww, wh) = taskbar_window_rect(i, windows.len(), (width, height));
        if wx + ww > tray_x - 8.0 {
            break;
        }
        let is_hover = hovered == Some(TaskbarHit::Window(i));
        let fill = if win.active {
            CRIMSON
        } else if is_hover {
            0xff2a_0d12
        } else {
            CARD
        };
        let border = if win.active || is_hover {
            WHITE
        } else if win.minimized {
            0xff6a_6a74
        } else {
            MUTED
        };
        fill_slant_rect(canvas, width, height, (wx - 1.5, wy - 1.5, ww + 3.0, wh + 3.0), 8.0, border);
        fill_slant_rect(canvas, width, height, (wx, wy, ww, wh), 8.0, fill);
        let mut tx = (wx + 12.0) as u32;
        if win.active {
            draw_star(canvas, width, height, (wx + 16.0, wy + wh * 0.5), (5.5, 2.2), -18.0, WHITE);
            tx = (wx + 26.0) as u32;
        }
        let title_chars = ((ww - 36.0) / 7.5).max(4.0) as usize;
        let text = compact_title(win.title, title_chars);
        let ty = (wy + (wh - 13.0) * 0.5).max(0.0) as u32;
        crate::draw_rice_text(
            canvas,
            width,
            height,
            tx,
            ty,
            &text,
            if win.minimized && !win.active { MUTED } else { WHITE },
            style,
        );
    }

    // Right slanted status tray wedge (opens Phantom Control Center).
    let tray_active = cc_open || hovered == Some(TaskbarHit::ControlCenter);
    fill_slant_rect(
        canvas,
        width,
        height,
        (tray_x - 1.5, by - 1.5, TB_TRAY_W + 3.0, bh + 3.0),
        8.0,
        WHITE,
    );
    fill_slant_rect(
        canvas,
        width,
        height,
        (tray_x, by, TB_TRAY_W, bh),
        8.0,
        if tray_active { CRIMSON } else { CARD },
    );
    let wifi_txt = match status.wifi {
        crate::system_status::WifiRadio::Enabled => "NET",
        crate::system_status::WifiRadio::Disabled => "OFF",
        crate::system_status::WifiRadio::Unavailable => "---",
    };
    let vol_txt = match status.audio {
        crate::system_status::Audio::Volume(v) => format!("V:{v}%"),
        crate::system_status::Audio::Muted => "MUTE".to_owned(),
        crate::system_status::Audio::Unavailable => "V:--".to_owned(),
    };
    let bat_txt = match power {
        crate::power::PowerStatus::Battery { percent, charging } => {
            if *charging {
                format!("B:{percent}%+")
            } else {
                format!("B:{percent}%")
            }
        }
        crate::power::PowerStatus::NotPresent => "AC".to_owned(),
        crate::power::PowerStatus::Unknown => "B:--".to_owned(),
    };
    let tray_line = format!("{wifi_txt}  {vol_txt}  {bat_txt}");
    let ty = (by + (bh - 13.0) * 0.5).max(0.0) as u32;
    crate::draw_rice_text(
        canvas,
        width,
        height,
        (tray_x + 14.0) as u32,
        ty,
        &tray_line,
        WHITE,
        style,
    );
}

pub fn hit_taskbar(
    (width, height): (u32, u32),
    window_count: usize,
    (x, y): (f64, f64),
) -> Option<TaskbarHit> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 || y > height as f64 {
        return None;
    }
    if x >= TB_START_X as f64 && x <= (TB_START_X + TB_START_W + 8.0) as f64 {
        return Some(TaskbarHit::StartMenu);
    }
    let tray_x = width.saturating_sub(TB_TRAY_W as u32 + 10) as f64;
    if x >= tray_x && x <= width as f64 {
        return Some(TaskbarHit::ControlCenter);
    }
    for i in 0..window_count.min(TB_MAX_WINDOWS) {
        let (wx, _wy, ww, _wh) = taskbar_window_rect(i, window_count, (width, height));
        if wx as f64 + ww as f64 > tray_x - 8.0 {
            break;
        }
        if x >= wx as f64 && x <= (wx + ww + 8.0) as f64 {
            return Some(TaskbarHit::Window(i));
        }
    }
    None
}

// --- Phantom Start Menu (Mockup #2) ----------------------------------------

pub const START_W: u32 = 620;
pub const START_H: u32 = 430;
pub const START_MAX_APPS: usize = 8;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum StartCategory {
    #[default]
    Favorites,
    AllApps,
    System,
    Files,
    Terminal,
}

pub const START_CATEGORIES: [(StartCategory, &str); 5] = [
    (StartCategory::Favorites, "FAVORITES"),
    (StartCategory::AllApps, "ALL APPS"),
    (StartCategory::System, "SYSTEM"),
    (StartCategory::Files, "FILES"),
    (StartCategory::Terminal, "TERMINAL"),
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StartHit {
    Category(StartCategory),
    SearchBox,
    App(usize),
    PowerLock,
    PowerReboot,
    PowerShutdown,
}

fn start_cat_rect(index: usize) -> (f32, f32, f32, f32) {
    (16.0, 68.0 + index as f32 * 44.0, 174.0, 34.0)
}

fn start_search_rect() -> (f32, f32, f32, f32) {
    (208.0, 68.0, (START_W - 228) as f32, 34.0)
}

fn start_app_rect(index: usize) -> (f32, f32, f32, f32) {
    (208.0, 114.0 + index as f32 * 32.0, (START_W - 228) as f32, 26.0)
}

fn start_power_rect(index: usize) -> (f32, f32, f32, f32) {
    let bw = 110.0f32;
    let gap = 12.0f32;
    let x0 = START_W as f32 - 20.0 - 3.0 * bw - 2.0 * gap;
    (x0 + index as f32 * (bw + gap), (START_H - 46) as f32, bw, 30.0)
}

#[allow(clippy::too_many_arguments)]
pub fn paint_start_menu(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    style: &PanelStyle,
    user: &str,
    category: StartCategory,
    search_query: &str,
    apps: &[(&str, &str)],
    hovered: Option<StartHit>,
) {
    for px in canvas.chunks_exact_mut(4) {
        px.copy_from_slice(&INK.to_le_bytes());
    }
    // Thick white outer frame.
    raster::fill_rect(canvas, w, h, 0, 0, w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, h.saturating_sub(3), w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, 0, 3, h, WHITE);
    raster::fill_rect(canvas, w, h, w.saturating_sub(3), 0, 3, h, WHITE);

    // Header banner.
    fill_poly(
        canvas,
        w,
        h,
        &[(3.0, 3.0), (w as f32 - 3.0, 3.0), (w as f32 - 3.0, 48.0), (3.0, 56.0)],
        CRIMSON,
    );
    draw_star(canvas, w, h, (26.0, 28.0), (11.0, 4.4), -18.0, WHITE);
    let header = format!("PHANTOM // {}", user.to_uppercase());
    crate::draw_rice_text(canvas, w, h, 46, 20, &header, WHITE, style);

    // Left category buttons.
    for (i, (cat, label)) in START_CATEGORIES.iter().enumerate() {
        let (cx, cy, cw, ch) = start_cat_rect(i);
        let active = *cat == category;
        let is_hover = hovered == Some(StartHit::Category(*cat));
        let fill = if active {
            CRIMSON
        } else if is_hover {
            0xff2a_0d12
        } else {
            CARD
        };
        fill_slant_rect(canvas, w, h, (cx - 1.5, cy - 1.5, cw + 3.0, ch + 3.0), 6.0, WHITE);
        fill_slant_rect(canvas, w, h, (cx, cy, cw, ch), 6.0, fill);
        if active {
            draw_star(canvas, w, h, (cx + 15.0, cy + ch * 0.5), (5.5, 2.2), -18.0, WHITE);
        }
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (cx + if active { 26.0 } else { 14.0 }) as u32,
            (cy + 10.0) as u32,
            label,
            WHITE,
            style,
        );
    }

    // Slanted white search bar.
    let (sx, sy, sw, sh) = start_search_rect();
    fill_slant_rect(canvas, w, h, (sx - 2.0, sy - 2.0, sw + 4.0, sh + 4.0), 6.0, CRIMSON);
    fill_slant_rect(canvas, w, h, (sx, sy, sw, sh), 6.0, WHITE);
    let (search_text, search_color) = if search_query.is_empty() {
        ("SEARCH APPS...", 0xff5a_5a64)
    } else {
        (search_query, INK)
    };
    crate::draw_rice_text(
        canvas,
        w,
        h,
        (sx + 14.0) as u32,
        (sy + 10.0) as u32,
        &compact_title(search_text, 44),
        search_color,
        style,
    );

    // Visible app rows.
    for (i, (name, _action)) in apps.iter().take(START_MAX_APPS).enumerate() {
        let (ax, ay, aw, ah) = start_app_rect(i);
        let is_hover = hovered == Some(StartHit::App(i));
        fill_slant_rect(
            canvas,
            w,
            h,
            (ax - 1.0, ay - 1.0, aw + 2.0, ah + 2.0),
            5.0,
            if is_hover { WHITE } else { 0xff2b_2b34 },
        );
        fill_slant_rect(
            canvas,
            w,
            h,
            (ax, ay, aw, ah),
            5.0,
            if is_hover { CRIMSON } else { CARD },
        );
        if is_hover {
            draw_star(canvas, w, h, (ax + 14.0, ay + ah * 0.5), (5.0, 2.0), -18.0, WHITE);
        }
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (ax + if is_hover { 25.0 } else { 14.0 }) as u32,
            (ay + 6.0) as u32,
            &compact_title(name, 42),
            WHITE,
            style,
        );
    }

    // Bottom-right power buttons.
    for (i, (hit, label)) in [
        (StartHit::PowerLock, "LOCK"),
        (StartHit::PowerReboot, "REBOOT"),
        (StartHit::PowerShutdown, "SHUTDOWN"),
    ]
    .into_iter()
    .enumerate()
    {
        let (px, py, pw, ph) = start_power_rect(i);
        let active = hovered == Some(hit);
        fill_slant_rect(canvas, w, h, (px - 1.5, py - 1.5, pw + 3.0, ph + 3.0), 6.0, WHITE);
        fill_slant_rect(
            canvas,
            w,
            h,
            (px, py, pw, ph),
            6.0,
            if active { WHITE } else { CRIMSON },
        );
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (px + 18.0) as u32,
            (py + 8.0) as u32,
            label,
            if active { INK } else { WHITE },
            style,
        );
    }
}

pub fn hit_start_menu(
    (_w, _h): (u32, u32),
    visible_apps: usize,
    (x, y): (f64, f64),
) -> Option<StartHit> {
    if !x.is_finite() || !y.is_finite() {
        return None;
    }
    let in_rect = |(rx, ry, rw, rh): (f32, f32, f32, f32)| {
        x >= rx as f64 && x <= (rx + rw + 6.0) as f64 && y >= ry as f64 && y <= (ry + rh) as f64
    };
    for (i, (cat, _)) in START_CATEGORIES.iter().enumerate() {
        if in_rect(start_cat_rect(i)) {
            return Some(StartHit::Category(*cat));
        }
    }
    if in_rect(start_search_rect()) {
        return Some(StartHit::SearchBox);
    }
    for i in 0..visible_apps.min(START_MAX_APPS) {
        if in_rect(start_app_rect(i)) {
            return Some(StartHit::App(i));
        }
    }
    for (i, hit) in [
        StartHit::PowerLock,
        StartHit::PowerReboot,
        StartHit::PowerShutdown,
    ]
    .into_iter()
    .enumerate()
    {
        if in_rect(start_power_rect(i)) {
            return Some(hit);
        }
    }
    None
}

// --- Phantom Control Center (Mockup #2) ------------------------------------

pub const CC_W: u32 = 380;
pub const CC_H: u32 = 370;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CcTile {
    Wifi,
    Bluetooth,
    Dnd,
    NightLight,
    Mute,
    Settings,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CcHit {
    Tile(CcTile),
    VolumeSlider(u8),
    BrightnessSlider(u16),
}

const CC_TILES: [(CcTile, &str); 6] = [
    (CcTile::Wifi, "WI-FI"),
    (CcTile::Bluetooth, "BLUETOOTH"),
    (CcTile::Dnd, "DO NOT DIST."),
    (CcTile::NightLight, "NIGHT LIGHT"),
    (CcTile::Mute, "MUTE"),
    (CcTile::Settings, "SETTINGS"),
];

fn cc_tile_rect(index: usize) -> (f32, f32, f32, f32) {
    let col = (index % 2) as f32;
    let row = (index / 2) as f32;
    (16.0 + col * 178.0, 58.0 + row * 50.0, 166.0, 40.0)
}

fn cc_slider_rect(index: usize) -> (f32, f32, f32, f32) {
    (18.0, 234.0 + index as f32 * 48.0, (CC_W - 36) as f32, 16.0)
}

fn slider_pct(rect: (f32, f32, f32, f32), x: f64, min: u8) -> u8 {
    let f = ((x - rect.0 as f64) / rect.2 as f64).clamp(0.0, 1.0);
    (f * 100.0).round().max(min as f64) as u8
}

#[allow(clippy::too_many_arguments)]
pub fn paint_control_center(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    style: &PanelStyle,
    cc: &crate::meridian_control_center::ControlCenterState,
    status: &crate::system_status::SystemStatus,
    power: &crate::power::PowerStatus,
    hovered: Option<CcHit>,
) {
    for px in canvas.chunks_exact_mut(4) {
        px.copy_from_slice(&INK.to_le_bytes());
    }
    raster::fill_rect(canvas, w, h, 0, 0, w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, h.saturating_sub(3), w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, 0, 3, h, WHITE);
    raster::fill_rect(canvas, w, h, w.saturating_sub(3), 0, 3, h, WHITE);

    // Crimson header banner.
    fill_poly(
        canvas,
        w,
        h,
        &[(3.0, 3.0), (w as f32 - 3.0, 3.0), (w as f32 - 3.0, 42.0), (3.0, 48.0)],
        CRIMSON,
    );
    draw_star(canvas, w, h, (22.0, 24.0), (9.0, 3.6), -18.0, WHITE);
    crate::draw_rice_text(canvas, w, h, 38, 17, "QUICK SETTINGS // CONTROL", WHITE, style);

    let dnd_on = matches!(
        cc.dnd.ready().map(|r| r.dnd),
        Some(crate::luna_notifications::Dnd::On)
    );
    let dnd_avail = cc.dnd.ready().is_some();
    let night_on = cc.night == crate::night_shift::NightShift::On;
    let night_avail = !matches!(
        cc.night,
        crate::night_shift::NightShift::Loading | crate::night_shift::NightShift::Unavailable
    );

    for (i, (tile, label)) in CC_TILES.iter().enumerate() {
        let (tx, ty, tw, th) = cc_tile_rect(i);
        let (on, avail) = match tile {
            CcTile::Wifi => (
                status.wifi == crate::system_status::WifiRadio::Enabled,
                status.wifi != crate::system_status::WifiRadio::Unavailable,
            ),
            CcTile::Bluetooth => (
                status.bluetooth == crate::system_status::BluetoothRadio::Enabled,
                status.bluetooth != crate::system_status::BluetoothRadio::Unavailable,
            ),
            CcTile::Dnd => (dnd_on, dnd_avail),
            CcTile::NightLight => (night_on, night_avail),
            CcTile::Mute => (
                status.audio == crate::system_status::Audio::Muted,
                status.audio != crate::system_status::Audio::Unavailable,
            ),
            CcTile::Settings => (false, true),
        };
        let is_hover = hovered == Some(CcHit::Tile(*tile));
        let fill = if !avail {
            0xff22_2228
        } else if on {
            CRIMSON
        } else if is_hover {
            0xff2a_0d12
        } else {
            CARD
        };
        fill_slant_rect(
            canvas,
            w,
            h,
            (tx - 1.5, ty - 1.5, tw + 3.0, th + 3.0),
            6.0,
            if !avail {
                0xff5a_5a64
            } else if is_hover || on {
                WHITE
            } else {
                MUTED
            },
        );
        fill_slant_rect(canvas, w, h, (tx, ty, tw, th), 6.0, fill);
        if on {
            draw_star(canvas, w, h, (tx + 15.0, ty + th * 0.5), (5.5, 2.2), -18.0, WHITE);
        }
        crate::draw_rice_text(
            canvas,
            w,
            h,
            (tx + if on { 26.0 } else { 14.0 }) as u32,
            (ty + 13.0) as u32,
            label,
            if avail { WHITE } else { MUTED },
            style,
        );
    }

    // Volume slider.
    let vol_pct = cc
        .volume_override
        .map(|v| v.min(100) as u8)
        .unwrap_or(match status.audio {
            crate::system_status::Audio::Volume(v) => v.min(100) as u8,
            crate::system_status::Audio::Muted | crate::system_status::Audio::Unavailable => 0,
        });
    let vr = cc_slider_rect(0);
    crate::draw_rice_text(
        canvas,
        w,
        h,
        vr.0 as u32,
        (vr.1 - 18.0) as u32,
        &format!("VOLUME: {vol_pct}%"),
        WHITE,
        style,
    );
    fill_slant_rect(canvas, w, h, vr, 4.0, WHITE);
    let vw = (vr.2 * vol_pct as f32 / 100.0).max(0.0);
    if vw > 2.0 {
        fill_slant_rect(canvas, w, h, (vr.0, vr.1, vw, vr.3), 4.0, CRIMSON);
    }
    draw_star(
        canvas,
        w,
        h,
        (vr.0 + vw.clamp(6.0, vr.2 - 6.0), vr.1 + vr.3 * 0.5),
        (9.0, 3.6),
        -18.0,
        WHITE,
    );

    // Brightness slider.
    let br = cc_slider_rect(1);
    let bri_pct = cc.display_override.or(cc.display_brightness);
    let bri_label = match bri_pct {
        Some(v) => format!("BRIGHTNESS: {}%", v.min(100)),
        None => "BRIGHTNESS: UNAVAILABLE".to_owned(),
    };
    crate::draw_rice_text(
        canvas,
        w,
        h,
        br.0 as u32,
        (br.1 - 18.0) as u32,
        &bri_label,
        if bri_pct.is_some() { WHITE } else { MUTED },
        style,
    );
    fill_slant_rect(canvas, w, h, br, 4.0, if bri_pct.is_some() { WHITE } else { 0xff4a_4a52 });
    if let Some(v) = bri_pct {
        let bw = (br.2 * v.min(100) as f32 / 100.0).max(0.0);
        if bw > 2.0 {
            fill_slant_rect(canvas, w, h, (br.0, br.1, bw, br.3), 4.0, CRIMSON);
        }
        draw_star(
            canvas,
            w,
            h,
            (br.0 + bw.clamp(6.0, br.2 - 6.0), br.1 + br.3 * 0.5),
            (9.0, 3.6),
            -18.0,
            WHITE,
        );
    }

    // Battery bar at bottom.
    let (bat_label, bat_pct) = match power {
        crate::power::PowerStatus::Battery { percent, charging } => (
            if *charging {
                format!("BATTERY: {percent}% [CHARGING]")
            } else {
                format!("BATTERY: {percent}%")
            },
            Some((*percent).min(100)),
        ),
        crate::power::PowerStatus::NotPresent => ("AC POWER".to_owned(), None),
        crate::power::PowerStatus::Unknown => ("BATTERY: UNKNOWN".to_owned(), None),
    };
    crate::draw_rice_text(canvas, w, h, 18, 314, &bat_label, WHITE, style);
    let bar = (18.0f32, 336.0f32, (CC_W - 36) as f32, 14.0f32);
    fill_slant_rect(canvas, w, h, bar, 4.0, CARD);
    if let Some(pct) = bat_pct {
        let bw = (bar.2 * pct as f32 / 100.0).max(0.0);
        if bw > 2.0 {
            fill_slant_rect(canvas, w, h, (bar.0, bar.1, bw, bar.3), 4.0, CRIMSON);
        }
    }
}

pub fn hit_control_center(
    (_w, _h): (u32, u32),
    has_brightness: bool,
    (x, y): (f64, f64),
) -> Option<CcHit> {
    if !x.is_finite() || !y.is_finite() {
        return None;
    }
    for (i, (tile, _)) in CC_TILES.iter().enumerate() {
        let (tx, ty, tw, th) = cc_tile_rect(i);
        if x >= tx as f64 && x <= (tx + tw + 6.0) as f64 && y >= ty as f64 && y <= (ty + th) as f64
        {
            return Some(CcHit::Tile(*tile));
        }
    }
    let vr = cc_slider_rect(0);
    if x >= vr.0 as f64 && x <= (vr.0 + vr.2) as f64 && y >= (vr.1 - 8.0) as f64 && y <= (vr.1 + vr.3 + 8.0) as f64 {
        return Some(CcHit::VolumeSlider(slider_pct(vr, x, 0)));
    }
    if has_brightness {
        let br = cc_slider_rect(1);
        if x >= br.0 as f64 && x <= (br.0 + br.2) as f64 && y >= (br.1 - 8.0) as f64 && y <= (br.1 + br.3 + 8.0) as f64 {
            return Some(CcHit::BrightnessSlider(u16::from(slider_pct(br, x, 5))));
        }
    }
    None
}

// --- Phantom Right-Click Desktop Context Menu (Mockup d576d3e79f930816(1)) ---

/// Noir-Comic desktop context menu reusing `meridian_desktop`'s exact row geometry.
pub fn paint_desktop_menu(
    canvas: &mut [u8],
    state: &crate::meridian_desktop::MeridianDesktopMenuState,
    style: &PanelStyle,
) {
    let w = crate::meridian_desktop::MENU_WIDTH;
    let h = state.height();
    let row_h = crate::meridian_desktop::MENU_ROW_H;
    let pad_y = crate::meridian_desktop::MENU_PAD_Y;

    for px in canvas.chunks_exact_mut(4) {
        px.copy_from_slice(&INK.to_le_bytes());
    }
    // Thick white outer sticker border + crimson corner slashes.
    raster::fill_rect(canvas, w, h, 0, 0, w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, h.saturating_sub(3), w, 3, WHITE);
    raster::fill_rect(canvas, w, h, 0, 0, 3, h, WHITE);
    raster::fill_rect(canvas, w, h, w.saturating_sub(3), 0, 3, h, WHITE);
    fill_poly(canvas, w, h, &[(0.0, 0.0), (22.0, 0.0), (0.0, 22.0)], CRIMSON);
    fill_poly(
        canvas,
        w,
        h,
        &[
            (w as f32, h as f32),
            ((w.saturating_sub(22)) as f32, h as f32),
            (w as f32, (h.saturating_sub(22)) as f32),
        ],
        CRIMSON,
    );

    let active = state.hovered.or(Some(state.selected));
    for (idx, &(item, enabled)) in state.items.iter().enumerate() {
        let ry = pad_y + idx as u32 * row_h;
        let hl = enabled && active == Some(idx);
        if state.divider_before(idx) {
            raster::fill_rect(canvas, w, h, 10, ry, w.saturating_sub(20), 2, CRIMSON);
        }
        if hl {
            fill_slant_rect(
                canvas,
                w,
                h,
                (5.0, (ry + 1) as f32, (w.saturating_sub(14)) as f32, (row_h.saturating_sub(2)) as f32),
                4.0,
                WHITE,
            );
            fill_slant_rect(
                canvas,
                w,
                h,
                (6.0, (ry + 2) as f32, (w.saturating_sub(16)) as f32, (row_h.saturating_sub(4)) as f32),
                4.0,
                CRIMSON,
            );
            draw_star(canvas, w, h, (16.0, ry as f32 + row_h as f32 * 0.5), (5.0, 2.0), -18.0, WHITE);
        } else if enabled {
            draw_star(canvas, w, h, (16.0, ry as f32 + row_h as f32 * 0.5), (3.5, 1.4), -18.0, CRIMSON);
        }
        let fg = if hl {
            WHITE
        } else if enabled {
            WHITE
        } else {
            MUTED
        };
        let label = format!("[ {} ]", item.label().to_uppercase());
        let clipped = compact_title(&label, 24);
        crate::draw_rice_text(canvas, w, h, 26, ry + 6, &clipped, fg, style);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::meridian_dock::{DockApp, PlacedEntry, Rect, WindowRef};

    #[test]
    fn paints_phantom_topbar_with_crimson_slash() {
        let (w, h) = (640u32, 40u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_topbar_bg(&mut buf, w, h);
        // Bottom row must contain crimson slash pixels.
        let bottom_row = &buf[((h - 1) * w * 4) as usize..];
        let has_crimson = bottom_row.chunks_exact(4).any(|px| {
            px[2] > 180 && px[1] < 60 && px[0] < 60 && px[3] == 0xff
        });
        assert!(has_crimson, "phantom topbar should draw crimson slash border");
    }

    #[test]
    fn paints_phantom_dock_with_hover_flash() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let (w, h) = (400u32, 80u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        let layout = DockLayout {
            position: DockPosition::Bottom,
            pill: Rect { x: 80, y: 12, w: 240, h: 56 },
            items: vec![PlacedEntry {
                entry_index: 0,
                rect: Rect { x: 100, y: 18, w: 40, h: 40 },
                dot: None,
                scale: 1.0,
            }],
            hovered_entry: Some(0),
        };
        let entries = vec![DockEntry::App(DockApp {
            key: "app:foot".into(),
            action: None,
            desktop_path: None,
            app_id: "foot".into(),
            label: "Terminal".into(),
            pinned: true,
            pin_index: Some(0),
            windows: vec![WindowRef {
                index: 0,
                app_id: "foot".into(),
                title: "foot".into(),
                active: true,
                minimized: false,
            }],
            active: true,
            launching: false,
        })];
        paint_dock(&mut buf, w, h, &style, &layout, &entries, Some(0), None, 0.0);
        let has_crimson = buf.chunks_exact(4).any(|px| {
            px[2] > 200 && px[1] < 60 && px[0] < 60 && px[3] == 0xff
        });
        assert!(has_crimson, "hovered phantom dock tile should flash crimson");
    }

    #[test]
    fn menu_reveal_clamps_and_respects_reduce_motion() {
        let now = Instant::now();
        assert_eq!(menu_reveal_progress(Some(now), now, true), 1.0);
        assert_eq!(menu_reveal_progress(None, now, false), 1.0);
        assert!(menu_reveal_progress(Some(now), now, false) < 0.01);
        assert_eq!(
            menu_reveal_progress(Some(now), now + Duration::from_secs(1), false),
            1.0
        );
    }

    #[test]
    fn taskbar_paints_and_hits_start_windows_and_tray() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let (w, h) = (1280u32, 52u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        let wins = [
            TaskbarWindow {
                title: "RiceField",
                active: true,
                minimized: false,
            },
            TaskbarWindow {
                title: "Taskotto",
                active: false,
                minimized: false,
            },
        ];
        paint_taskbar(
            &mut buf,
            (w, h),
            &style,
            &wins,
            &crate::system_status::SystemStatus::default(),
            &crate::power::PowerStatus::Battery {
                percent: 84,
                charging: true,
            },
            Some(TaskbarHit::StartMenu),
            false,
            false,
        );
        assert_eq!(hit_taskbar((w, h), wins.len(), (40.0, 26.0)), Some(TaskbarHit::StartMenu));
        assert_eq!(hit_taskbar((w, h), wins.len(), (240.0, 26.0)), Some(TaskbarHit::Window(0)));
        assert_eq!(hit_taskbar((w, h), wins.len(), (460.0, 26.0)), Some(TaskbarHit::Window(1)));
        assert_eq!(
            hit_taskbar((w, h), wins.len(), (w as f64 - 80.0, 26.0)),
            Some(TaskbarHit::ControlCenter)
        );
    }

    #[test]
    fn topbar_hud_paints_and_hits_all_five_tabs() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let (w, h) = (1280u32, 48u32);
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_topbar_hud(&mut buf, (w, h), &style, "12/20", "17:30", Some(TopbarTab::Files));
        for (i, (tab, _)) in TOPBAR_TABS.iter().enumerate() {
            let (tx, _ty, tw, _th) = topbar_tab_rect(i, h);
            assert_eq!(
                hit_topbar_tab((w, h), ((tx + tw * 0.5) as f64, 24.0)),
                Some(*tab)
            );
        }
    }

    #[test]
    fn start_menu_paints_and_hits_categories_apps_and_power() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let mut buf = vec![0u8; (START_W * START_H * 4) as usize];
        let apps = [("RiceField", "desktop:ricefield.desktop")];
        paint_start_menu(
            &mut buf,
            (START_W, START_H),
            &style,
            "simon",
            StartCategory::Favorites,
            "",
            &apps,
            Some(StartHit::App(0)),
        );
        assert_eq!(
            hit_start_menu((START_W, START_H), apps.len(), (80.0, 82.0)),
            Some(StartHit::Category(StartCategory::Favorites))
        );
        assert_eq!(
            hit_start_menu((START_W, START_H), apps.len(), (280.0, 82.0)),
            Some(StartHit::SearchBox)
        );
        assert_eq!(
            hit_start_menu((START_W, START_H), apps.len(), (280.0, 126.0)),
            Some(StartHit::App(0))
        );
        let (px, py, pw, ph) = start_power_rect(2);
        assert_eq!(
            hit_start_menu((START_W, START_H), apps.len(), ((px + pw * 0.5) as f64, (py + ph * 0.5) as f64)),
            Some(StartHit::PowerShutdown)
        );
    }

    #[test]
    fn control_center_paints_and_hits_tiles_and_sliders() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let mut buf = vec![0u8; (CC_W * CC_H * 4) as usize];
        let cc = crate::meridian_control_center::ControlCenterState::new(Some(75), None);
        paint_control_center(
            &mut buf,
            (CC_W, CC_H),
            &style,
            &cc,
            &crate::system_status::SystemStatus::default(),
            &crate::power::PowerStatus::Battery {
                percent: 60,
                charging: false,
            },
            Some(CcHit::Tile(CcTile::Wifi)),
        );
        assert_eq!(
            hit_control_center((CC_W, CC_H), true, (80.0, 76.0)),
            Some(CcHit::Tile(CcTile::Wifi))
        );
        let vr = cc_slider_rect(0);
        assert!(matches!(
            hit_control_center((CC_W, CC_H), true, ((vr.0 + vr.2 * 0.5) as f64, (vr.1 + 8.0) as f64)),
            Some(CcHit::VolumeSlider(49..=51))
        ));
        let br = cc_slider_rect(1);
        assert_eq!(
            hit_control_center((CC_W, CC_H), false, ((br.0 + br.2 * 0.5) as f64, (br.1 + 8.0) as f64)),
            None
        );
    }

    #[test]
    fn desktop_context_menu_paints_with_white_frame_and_crimson_hover() {
        let style = crate::recipe::load("phantom").expect("phantom recipe");
        let mut state = crate::meridian_desktop::MeridianDesktopMenuState::new(
            crate::meridian_desktop::MenuTarget::EmptyDesktop,
            true,
        );
        state.hovered = Some(0);
        let w = crate::meridian_desktop::MENU_WIDTH;
        let h = state.height();
        let mut buf = vec![0u8; (w * h * 4) as usize];
        paint_desktop_menu(&mut buf, &state, &style);
        let has_crimson = buf.chunks_exact(4).any(|px| {
            px[2] > 200 && px[1] < 40 && px[0] < 40 && px[3] == 0xff
        });
        assert!(has_crimson, "phantom desktop menu should draw crimson accents");
    }
}
