//! Cached loader for the Phantom 48-icon pack (`assets/icons/phantom/*.png`),
//! the bundled Anton condensed display font (`fontdue`), and optional `~/.face`
//! profile avatar. Zero new dependencies: uses `png` and `fontdue` already in Cargo.toml.

use std::{
    collections::HashMap,
    fs::File,
    path::{Path, PathBuf},
    sync::{Mutex, OnceLock},
};

#[derive(Clone)]
pub struct RgbaIcon {
    pub w: u32,
    pub h: u32,
    pub data: Vec<u8>,
}

fn icon_dir() -> Option<PathBuf> {
    static DIR: OnceLock<Option<PathBuf>> = OnceLock::new();
    DIR.get_or_init(|| {
        let candidates = [
            PathBuf::from("/usr/lib/ricebowl-wayland/assets/icons/phantom"),
            PathBuf::from(concat!(env!("CARGO_MANIFEST_DIR"), "/../../assets/icons/phantom")),
        ];
        candidates.into_iter().find(|p| p.is_dir())
    })
    .clone()
}

fn load_png_file(path: &Path) -> Option<RgbaIcon> {
    let file = File::open(path).ok()?;
    let mut decoder = png::Decoder::new(file);
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().ok()?;
    let mut buf = vec![0; reader.output_buffer_size()];
    let info = reader.next_frame(&mut buf).ok()?;
    let bytes = &buf[..info.buffer_size()];
    let data = match info.color_type {
        png::ColorType::Rgba => bytes.to_vec(),
        png::ColorType::Rgb => {
            let mut out = Vec::with_capacity((info.width * info.height * 4) as usize);
            for c in bytes.chunks_exact(3) {
                out.extend_from_slice(&[c[0], c[1], c[2], 255]);
            }
            out
        }
        png::ColorType::GrayscaleAlpha => {
            let mut out = Vec::with_capacity((info.width * info.height * 4) as usize);
            for c in bytes.chunks_exact(2) {
                out.extend_from_slice(&[c[0], c[0], c[0], c[1]]);
            }
            out
        }
        png::ColorType::Grayscale => {
            let mut out = Vec::with_capacity((info.width * info.height * 4) as usize);
            for &g in bytes {
                out.extend_from_slice(&[g, g, g, 255]);
            }
            out
        }
        _ => return None,
    };
    Some(RgbaIcon {
        w: info.width,
        h: info.height,
        data,
    })
}

pub fn load_icon(name: &str) -> Option<RgbaIcon> {
    static CACHE: OnceLock<Mutex<HashMap<String, Option<RgbaIcon>>>> = OnceLock::new();
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    let mut guard = cache.lock().ok()?;
    if let Some(entry) = guard.get(name) {
        return entry.clone();
    }
    let filename = if name.ends_with(".png") {
        name.to_owned()
    } else {
        format!("{name}.png")
    };
    let loaded = icon_dir().and_then(|dir| load_png_file(&dir.join(filename)));
    guard.insert(name.to_owned(), loaded.clone());
    loaded
}

/// Map an application id / name to one of the 48 PNGs in `assets/icons/phantom/`.
pub fn icon_name_for_app(id_or_name: &str) -> &'static str {
    let s = id_or_name.to_ascii_lowercase();
    if s.contains("ricefield") || s.contains("file") || s.contains("explorer") || s.contains("mementos") || s.contains("nautilus") || s.contains("thunar") {
        "app_file_manager.png"
    } else if s.contains("taskotto") || s.contains("task") || s.contains("monitor") || s.contains("htop") || s.contains("btop") {
        "app_sys_monitor.png"
    } else if s.contains("ricespice") || s.contains("setting") || s.contains("tweaks") || s.contains("control") {
        "app_settings.png"
    } else if s.contains("foot") || s.contains("terminal") || s.contains("kitty") || s.contains("alacritty") || s.contains("shell") {
        "app_terminal.png"
    } else if s.contains("ricepaper") || s.contains("editor") || s.contains("notepad") || s.contains("code") || s.contains("vim") {
        "app_text_editor.png"
    } else if s.contains("browser") || s.contains("firefox") || s.contains("chromium") || s.contains("brave") || s.contains("web") || s.contains("zen") {
        "app_browser.png"
    } else if s.contains("riceview") || s.contains("image") || s.contains("photo") || s.contains("gallery") {
        "app_photo_gallery.png"
    } else if s.contains("music") || s.contains("audio") || s.contains("spotify") || s.contains("player") {
        "app_music_player.png"
    } else if s.contains("video") || s.contains("mpv") || s.contains("vlc") {
        "app_video_player.png"
    } else if s.contains("mail") || s.contains("thunderbird") {
        "app_mail_client.png"
    } else if s.contains("chat") || s.contains("discord") || s.contains("signal") || s.contains("telegram") {
        "app_chat_messenger.png"
    } else if s.contains("calendar") {
        "app_calendar.png"
    } else if s.contains("trash") || s.contains("bin") {
        "app_trash_empty.png"
    } else if s.contains("bale") || s.contains("archive") || s.contains("zip") {
        "file_zip.png"
    } else if s.contains("sack") || s.contains("disk") || s.contains("store") {
        "app_store.png"
    } else if s.contains("calc") {
        "file_conf.png"
    } else if s.contains("security") || s.contains("lock") {
        "app_security.png"
    } else {
        "app_home.png"
    }
}

/// Alpha-blend a scaled `RgbaIcon` onto a BGRA canvas (clamped to bounds).
pub fn blit_rgba_scaled(
    canvas: &mut [u8],
    (cw, ch): (u32, u32),
    (dx, dy): (i32, i32),
    (dw, dh): (u32, u32),
    icon: &RgbaIcon,
) {
    if dw == 0 || dh == 0 || icon.w == 0 || icon.h == 0 || cw == 0 || ch == 0 {
        return;
    }
    for py in 0..dh {
        let ty = dy + py as i32;
        if ty < 0 || ty >= ch as i32 {
            continue;
        }
        let sy = ((py as u64 * icon.h as u64) / dh as u64) as u32;
        for px in 0..dw {
            let tx = dx + px as i32;
            if tx < 0 || tx >= cw as i32 {
                continue;
            }
            let sx = ((px as u64 * icon.w as u64) / dw as u64) as u32;
            let si = ((sy * icon.w + sx) * 4) as usize;
            let sa = icon.data[si + 3] as u32;
            if sa == 0 {
                continue;
            }
            let di = ((ty as u32 * cw + tx as u32) * 4) as usize;
            if di + 3 >= canvas.len() {
                continue;
            }
            let sr = icon.data[si] as u32;
            let sg = icon.data[si + 1] as u32;
            let sb = icon.data[si + 2] as u32;
            if sa == 255 {
                canvas[di] = sb as u8;
                canvas[di + 1] = sg as u8;
                canvas[di + 2] = sr as u8;
                canvas[di + 3] = 255;
            } else {
                let inv = 255 - sa;
                let db = canvas[di] as u32;
                let dg = canvas[di + 1] as u32;
                let dr = canvas[di + 2] as u32;
                let da = canvas[di + 3] as u32;
                canvas[di] = ((sb * sa + db * inv) / 255) as u8;
                canvas[di + 1] = ((sg * sa + dg * inv) / 255) as u8;
                canvas[di + 2] = ((sr * sa + dr * inv) / 255) as u8;
                canvas[di + 3] = (sa + (da * inv) / 255).min(255) as u8;
            }
        }
    }
}

pub fn blit_icon(
    canvas: &mut [u8],
    (cw, ch): (u32, u32),
    (dx, dy): (i32, i32),
    size: u32,
    name: &str,
) -> bool {
    if let Some(icon) = load_icon(name) {
        blit_rgba_scaled(canvas, (cw, ch), (dx, dy), (size, size), &icon);
        return true;
    }
    false
}

/// Optional `~/.face` PNG avatar for the App Launcher top-left diamond portrait.
pub fn load_profile_face() -> Option<RgbaIcon> {
    static FACE: OnceLock<Option<RgbaIcon>> = OnceLock::new();
    FACE.get_or_init(|| {
        let home = std::env::var_os("HOME")?;
        let path = PathBuf::from(home).join(".face");
        load_png_file(&path)
    })
    .clone()
}

/// Blit an avatar clipped into a diamond/parallelogram frame centered at `(cx, cy)`.
pub fn blit_face_diamond(
    canvas: &mut [u8],
    (cw, ch): (u32, u32),
    (cx, cy): (f32, f32),
    half: f32,
    icon: &RgbaIcon,
) {
    let min_x = (cx - half).floor().max(0.0) as i32;
    let max_x = (cx + half).ceil().min(cw as f32 - 1.0) as i32;
    let min_y = (cy - half).floor().max(0.0) as i32;
    let max_y = (cy + half).ceil().min(ch as f32 - 1.0) as i32;
    let d = half * 2.0;
    for ty in min_y..=max_y {
        let ry = ty as f32 - cy;
        for tx in min_x..=max_x {
            let rx = tx as f32 - cx;
            if rx.abs() + ry.abs() > half {
                continue;
            }
            let u = ((rx + half) / d).clamp(0.0, 0.999);
            let v = ((ry + half) / d).clamp(0.0, 0.999);
            let sx = (u * icon.w as f32) as u32;
            let sy = (v * icon.h as f32) as u32;
            let si = ((sy * icon.w + sx) * 4) as usize;
            let sa = icon.data[si + 3] as u32;
            if sa == 0 {
                continue;
            }
            let di = ((ty as u32 * cw + tx as u32) * 4) as usize;
            let inv = 255 - sa;
            canvas[di] = ((icon.data[si + 2] as u32 * sa + canvas[di] as u32 * inv) / 255) as u8;
            canvas[di + 1] = ((icon.data[si + 1] as u32 * sa + canvas[di + 1] as u32 * inv) / 255) as u8;
            canvas[di + 2] = ((icon.data[si] as u32 * sa + canvas[di + 2] as u32 * inv) / 255) as u8;
            canvas[di + 3] = 255;
        }
    }
}

fn display_font() -> Option<&'static fontdue::Font> {
    static FONT: OnceLock<Option<fontdue::Font>> = OnceLock::new();
    FONT.get_or_init(|| {
        let candidates = [
            "/usr/share/fonts/truetype/ricebowl-phantom/Anton-Regular.ttf",
            "/usr/lib/ricebowl-wayland/assets/fonts/phantom/Anton-Regular.ttf",
            concat!(env!("CARGO_MANIFEST_DIR"), "/../../assets/fonts/phantom/Anton-Regular.ttf"),
        ];
        for path in candidates {
            if let Ok(bytes) = std::fs::read(path) {
                if let Ok(font) = fontdue::Font::from_bytes(bytes, fontdue::FontSettings::default()) {
                    return Some(font);
                }
            }
        }
        None
    })
    .as_ref()
}

fn blend_pixel(canvas: &mut [u8], (cw, ch): (u32, u32), x: i32, y: i32, color: u32, cov: u8) {
    if cov == 0 || x < 0 || y < 0 || x >= cw as i32 || y >= ch as i32 {
        return;
    }
    let idx = ((y as u32 * cw + x as u32) * 4) as usize;
    if idx + 3 >= canvas.len() {
        return;
    }
    let sa = (cov as u32 * ((color >> 24) & 0xff)) / 255;
    if sa == 0 {
        return;
    }
    let sr = (color >> 16) & 0xff;
    let sg = (color >> 8) & 0xff;
    let sb = color & 0xff;
    let inv = 255 - sa;
    canvas[idx] = ((sb * sa + canvas[idx] as u32 * inv) / 255) as u8;
    canvas[idx + 1] = ((sg * sa + canvas[idx + 1] as u32 * inv) / 255) as u8;
    canvas[idx + 2] = ((sr * sa + canvas[idx + 2] as u32 * inv) / 255) as u8;
    canvas[idx + 3] = (sa + (canvas[idx + 3] as u32 * inv) / 255).min(255) as u8;
}

/// Draw bold condensed Anton display text with a crisp 8-way comic outline.
#[allow(clippy::too_many_arguments)]
pub fn draw_outlined_text(
    canvas: &mut [u8],
    (cw, ch): (u32, u32),
    (x, y): (i32, i32),
    text: &str,
    size: f32,
    fg: u32,
    outline_px: i32,
    outline: u32,
) -> i32 {
    let Some(font) = display_font() else {
        return 0;
    };
    let mut pen_x = x as f32;
    let baseline = y + (size * 0.88).round() as i32;
    let glyphs: Vec<(i32, i32, fontdue::Metrics, Vec<u8>)> = text
        .chars()
        .map(|c| {
            let (metrics, bitmap) = font.rasterize(c, size);
            let gx = pen_x.round() as i32 + metrics.xmin;
            let gy = baseline - metrics.height as i32 - metrics.ymin;
            pen_x += metrics.advance_width;
            (gx, gy, metrics, bitmap)
        })
        .collect();

    if outline_px > 0 {
        let offsets = [
            (-outline_px, 0),
            (outline_px, 0),
            (0, -outline_px),
            (0, outline_px),
            (-outline_px, -outline_px),
            (outline_px, -outline_px),
            (-outline_px, outline_px),
            (outline_px, outline_px),
        ];
        for (gx, gy, metrics, bitmap) in &glyphs {
            for row in 0..metrics.height {
                for col in 0..metrics.width {
                    let cov = bitmap[row * metrics.width + col];
                    if cov < 48 {
                        continue;
                    }
                    for (ox, oy) in offsets {
                        blend_pixel(
                            canvas,
                            (cw, ch),
                            gx + col as i32 + ox,
                            gy + row as i32 + oy,
                            outline,
                            cov,
                        );
                    }
                }
            }
        }
    }

    for (gx, gy, metrics, bitmap) in &glyphs {
        for row in 0..metrics.height {
            for col in 0..metrics.width {
                let cov = bitmap[row * metrics.width + col];
                if cov > 0 {
                    blend_pixel(canvas, (cw, ch), gx + col as i32, gy + row as i32, fg, cov);
                }
            }
        }
    }
    (pen_x - x as f32).round() as i32
}

pub fn measure_display_text(text: &str, size: f32) -> i32 {
    let Some(font) = display_font() else {
        return (text.chars().count() as f32 * size * 0.55).round() as i32;
    };
    text.chars()
        .map(|c| font.metrics(c, size).advance_width)
        .sum::<f32>()
        .round() as i32
}
