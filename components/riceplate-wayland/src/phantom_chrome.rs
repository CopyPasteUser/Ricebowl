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
    // Left crimson slash wedge anchoring the launcher area.
    let wedge_w = 132.0f32.min(width as f32 * 0.25);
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
        0xff1d_070a,
    );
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
}
