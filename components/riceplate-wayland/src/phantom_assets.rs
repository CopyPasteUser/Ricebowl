//! Cached loader for the Phantom icon pack (`assets/icons/phantom/*.png`),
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

/// An asset of the source checkout this program was built in, for running it
/// without installing. A release build finds the checkout from its own place
/// (`target/release`), so the folder it was built in is not part of the
/// published program.
fn checkout_asset(relative: &str) -> Option<PathBuf> {
    #[cfg(debug_assertions)]
    let root = Some(Path::new(env!("CARGO_MANIFEST_DIR")).join("../.."));
    #[cfg(not(debug_assertions))]
    let root = std::env::current_exe().ok().and_then(|exe| {
        exe.ancestors()
            .skip(1)
            .find(|dir| {
                dir.join("components/riceplate-wayland/Cargo.toml")
                    .is_file()
            })
            .map(Path::to_path_buf)
    });
    root.map(|root| root.join(relative))
}

fn icon_dir() -> Option<PathBuf> {
    static DIR: OnceLock<Option<PathBuf>> = OnceLock::new();
    DIR.get_or_init(|| {
        let candidates = [
            PathBuf::from("/usr/lib/ricebowl-wayland/assets/icons/phantom"),
            checkout_asset("assets/icons/phantom").unwrap_or_default(),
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

/// Map an application id / name to one of the PNGs in `assets/icons/phantom/`.
pub fn icon_name_for_app(id_or_name: &str) -> &'static str {
    let s = id_or_name.to_ascii_lowercase();
    if s.contains("ricefield")
        || s.contains("file")
        || s.contains("explorer")
        || s.contains("nautilus")
        || s.contains("thunar")
    {
        "app_file_manager.png"
    } else if s.contains("taskotto")
        || s.contains("task")
        || s.contains("monitor")
        || s.contains("htop")
        || s.contains("btop")
    {
        "app_sys_monitor.png"
    } else if s.contains("ricespice")
        || s.contains("setting")
        || s.contains("tweaks")
        || s.contains("control")
    {
        "app_settings.png"
    } else if s.contains("foot")
        || s.contains("terminal")
        || s.contains("kitty")
        || s.contains("alacritty")
        || s.contains("shell")
    {
        "app_terminal.png"
    } else if s.contains("ricepaper")
        || s.contains("editor")
        || s.contains("notepad")
        || s.contains("code")
        || s.contains("vim")
    {
        "app_text_editor.png"
    } else if s.contains("browser")
        || s.contains("fox")
        || s.contains("chromium")
        || s.contains("brave")
        || s.contains("web")
        || s.contains("zen")
    {
        "app_browser.png"
    } else if s.contains("riceview")
        || s.contains("image")
        || s.contains("photo")
        || s.contains("gallery")
    {
        "app_photo_gallery.png"
    } else if s.contains("music")
        || s.contains("audio")
        || s.contains("spotify")
        || s.contains("player")
    {
        "app_music_player.png"
    } else if s.contains("video") || s.contains("mpv") || s.contains("vlc") {
        "app_video_player.png"
    } else if s.contains("mail") || s.contains("thunderbird") {
        "app_mail_client.png"
    } else if s.contains("chat")
        || s.contains("discord")
        || s.contains("signal")
        || s.contains("telegram")
    {
        "app_chat_messenger.png"
    } else if s.contains("calendar") {
        "app_calendar.png"
    } else if s.contains("home") {
        "app_home.png"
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
        "tray_start_menu.png"
    }
}

/// Alpha-blend a scaled `RgbaIcon` onto a BGRA canvas (clamped to bounds).
/// Uses premultiplied-alpha area-box downsampling when shrinking and bilinear
/// interpolation when enlarging, and honors `crate::raster::paint_scale()`.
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
    let scale = crate::raster::paint_scale();
    let sf = crate::raster::paint_factor();
    let (bw, bh) = crate::raster::buffer_size((cw, ch), scale);
    let pdx = (dx as f32 * sf).round() as i32;
    let pdy = (dy as f32 * sf).round() as i32;
    let pdw = ((dw as f32 * sf).round() as u32).max(1);
    let pdh = ((dh as f32 * sf).round() as u32).max(1);
    let sw = icon.w as f32;
    let sh = icon.h as f32;
    let down_x = pdw < icon.w;
    let down_y = pdh < icon.h;

    for py in 0..pdh {
        let ty = pdy + py as i32;
        if ty < 0 || ty >= bh as i32 {
            continue;
        }
        let fy0 = py as f32 * sh / pdh as f32;
        let fy1 = (py + 1) as f32 * sh / pdh as f32;
        for px in 0..pdw {
            let tx = pdx + px as i32;
            if tx < 0 || tx >= bw as i32 {
                continue;
            }
            let fx0 = px as f32 * sw / pdw as f32;
            let fx1 = (px + 1) as f32 * sw / pdw as f32;

            let (sr_f, sg_f, sb_f, sa_f) = if down_x || down_y {
                let sy0 = (fy0.floor() as i32).clamp(0, icon.h as i32 - 1) as u32;
                let sy1 = (fy1.ceil() as i32).clamp(sy0 as i32 + 1, icon.h as i32) as u32;
                let sx0 = (fx0.floor() as i32).clamp(0, icon.w as i32 - 1) as u32;
                let sx1 = (fx1.ceil() as i32).clamp(sx0 as i32 + 1, icon.w as i32) as u32;
                let mut r_acc = 0.0f32;
                let mut g_acc = 0.0f32;
                let mut b_acc = 0.0f32;
                let mut a_acc = 0.0f32;
                let mut w_sum = 0.0f32;
                for sy in sy0..sy1 {
                    let wy = (fy1.min((sy + 1) as f32) - fy0.max(sy as f32)).max(0.0);
                    if wy <= 0.0 {
                        continue;
                    }
                    for sx in sx0..sx1 {
                        let wx = (fx1.min((sx + 1) as f32) - fx0.max(sx as f32)).max(0.0);
                        let wt = wx * wy;
                        if wt <= 0.0 {
                            continue;
                        }
                        let si = ((sy * icon.w + sx) * 4) as usize;
                        let a = icon.data[si + 3] as f32 / 255.0;
                        r_acc += icon.data[si] as f32 * a * wt;
                        g_acc += icon.data[si + 1] as f32 * a * wt;
                        b_acc += icon.data[si + 2] as f32 * a * wt;
                        a_acc += a * wt;
                        w_sum += wt;
                    }
                }
                if w_sum <= 0.0 || a_acc <= 0.0 {
                    continue;
                }
                let sa = (a_acc / w_sum).clamp(0.0, 1.0);
                let inv_a = 1.0 / a_acc;
                (
                    (r_acc * inv_a).clamp(0.0, 255.0),
                    (g_acc * inv_a).clamp(0.0, 255.0),
                    (b_acc * inv_a).clamp(0.0, 255.0),
                    sa * 255.0,
                )
            } else {
                sample_bilinear_rgba(icon, (fx0 + fx1) * 0.5 - 0.5, (fy0 + fy1) * 0.5 - 0.5)
            };

            let sa = sa_f.round() as u32;
            if sa == 0 {
                continue;
            }
            let di = ((ty as u32 * bw + tx as u32) * 4) as usize;
            if di + 3 >= canvas.len() {
                continue;
            }
            let sr = sr_f.round() as u32;
            let sg = sg_f.round() as u32;
            let sb = sb_f.round() as u32;
            if sa >= 255 {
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

fn sample_bilinear_rgba(icon: &RgbaIcon, x: f32, y: f32) -> (f32, f32, f32, f32) {
    let x = x.clamp(0.0, (icon.w.saturating_sub(1)) as f32);
    let y = y.clamp(0.0, (icon.h.saturating_sub(1)) as f32);
    let x0 = x.floor() as u32;
    let y0 = y.floor() as u32;
    let x1 = (x0 + 1).min(icon.w - 1);
    let y1 = (y0 + 1).min(icon.h - 1);
    let tx = x - x0 as f32;
    let ty = y - y0 as f32;
    let mut r = 0.0f32;
    let mut g = 0.0f32;
    let mut b = 0.0f32;
    let mut a = 0.0f32;
    for (sx, wx) in [(x0, 1.0 - tx), (x1, tx)] {
        for (sy, wy) in [(y0, 1.0 - ty), (y1, ty)] {
            let wt = wx * wy;
            let si = ((sy * icon.w + sx) * 4) as usize;
            let pa = icon.data[si + 3] as f32 / 255.0;
            r += icon.data[si] as f32 * pa * wt;
            g += icon.data[si + 1] as f32 * pa * wt;
            b += icon.data[si + 2] as f32 * pa * wt;
            a += pa * wt;
        }
    }
    if a <= 0.0 {
        return (0.0, 0.0, 0.0, 0.0);
    }
    let inv_a = 1.0 / a;
    (
        (r * inv_a).clamp(0.0, 255.0),
        (g * inv_a).clamp(0.0, 255.0),
        (b * inv_a).clamp(0.0, 255.0),
        (a * 255.0).clamp(0.0, 255.0),
    )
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

/// The Phantom icon of an app, or its own installed icon when the pack has none.
pub fn blit_app_icon(
    canvas: &mut [u8],
    (cw, ch): (u32, u32),
    (dx, dy): (i32, i32),
    size: u32,
    app_id: &str,
) {
    let name = icon_name_for_app(app_id);
    if name == "tray_start_menu.png" {
        let px = crate::raster::scale_len(size, crate::raster::paint_scale());
        if let Some(own) = crate::app_icons::sized_bitmap_untiled(app_id, px) {
            let icon = RgbaIcon {
                w: own.size,
                h: own.size,
                data: own.rgba.clone(),
            };
            blit_rgba_scaled(canvas, (cw, ch), (dx, dy), (size, size), &icon);
            return;
        }
    }
    blit_icon(canvas, (cw, ch), (dx, dy), size, name);
}

/// Shorten `text` with ".." until it fits `max_w` in the display font.
pub fn fit_display(text: &str, size: f32, max_w: f32) -> String {
    let mut out = text.to_owned();
    while measure_display_text(&out, size) as f32 > max_w {
        let keep = out.trim_end_matches("..").chars().count().saturating_sub(1);
        if keep == 0 {
            break;
        }
        out = format!(
            "{}..",
            out.chars().take(keep).collect::<String>().trim_end()
        );
    }
    out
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
/// Honors `crate::raster::paint_scale()` and anti-aliases edges with bilinear sampling.
pub fn blit_face_diamond(
    canvas: &mut [u8],
    (cw, ch): (u32, u32),
    (cx, cy): (f32, f32),
    half: f32,
    icon: &RgbaIcon,
) {
    if icon.w == 0 || icon.h == 0 || half <= 0.0 {
        return;
    }
    let scale = crate::raster::paint_scale();
    let sf = crate::raster::paint_factor();
    let (bw, bh) = crate::raster::buffer_size((cw, ch), scale);
    let pcx = cx * sf;
    let pcy = cy * sf;
    let phalf = half * sf;
    let min_x = (pcx - phalf - 1.0).floor().max(0.0) as i32;
    let max_x = (pcx + phalf + 1.0).ceil().min(bw as f32 - 1.0) as i32;
    let min_y = (pcy - phalf - 1.0).floor().max(0.0) as i32;
    let max_y = (pcy + phalf + 1.0).ceil().min(bh as f32 - 1.0) as i32;
    let d = phalf * 2.0;
    for ty in min_y..=max_y {
        let ry = ty as f32 - pcy;
        for tx in min_x..=max_x {
            let rx = tx as f32 - pcx;
            let dist = rx.abs() + ry.abs();
            let edge = (phalf + 0.7 - dist).clamp(0.0, 1.0);
            if edge <= 0.0 {
                continue;
            }
            let u = ((rx + phalf) / d).clamp(0.0, 1.0);
            let v = ((ry + phalf) / d).clamp(0.0, 1.0);
            let (sr_f, sg_f, sb_f, sa_f) = sample_bilinear_rgba(
                icon,
                u * (icon.w.saturating_sub(1)) as f32,
                v * (icon.h.saturating_sub(1)) as f32,
            );
            let sa = (sa_f * edge).round() as u32;
            if sa == 0 {
                continue;
            }
            let di = ((ty as u32 * bw + tx as u32) * 4) as usize;
            if di + 3 >= canvas.len() {
                continue;
            }
            let sr = sr_f.round() as u32;
            let sg = sg_f.round() as u32;
            let sb = sb_f.round() as u32;
            let inv = 255 - sa;
            canvas[di] = ((sb * sa + canvas[di] as u32 * inv) / 255) as u8;
            canvas[di + 1] = ((sg * sa + canvas[di + 1] as u32 * inv) / 255) as u8;
            canvas[di + 2] = ((sr * sa + canvas[di + 2] as u32 * inv) / 255) as u8;
            canvas[di + 3] = 255;
        }
    }
}

fn display_font() -> Option<&'static fontdue::Font> {
    static FONT: OnceLock<Option<fontdue::Font>> = OnceLock::new();
    FONT.get_or_init(|| {
        let candidates = [
            PathBuf::from("/usr/share/fonts/truetype/ricebowl-phantom/Anton-Regular.ttf"),
            PathBuf::from("/usr/lib/ricebowl-wayland/assets/fonts/phantom/Anton-Regular.ttf"),
            checkout_asset("assets/fonts/phantom/Anton-Regular.ttf").unwrap_or_default(),
        ];
        for path in candidates {
            if let Ok(bytes) = std::fs::read(path) {
                if let Ok(font) = fontdue::Font::from_bytes(bytes, fontdue::FontSettings::default())
                {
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

type GlyphCache = HashMap<(char, u32), (fontdue::Metrics, Vec<u8>)>;

fn rasterize_cached(font: &fontdue::Font, ch: char, phys_size: f32) -> (fontdue::Metrics, Vec<u8>) {
    static CACHE: OnceLock<Mutex<GlyphCache>> = OnceLock::new();
    let key = (ch, (phys_size * 4.0).round() as u32);
    let cache = CACHE.get_or_init(|| Mutex::new(HashMap::new()));
    if let Ok(guard) = cache.lock() {
        if let Some(entry) = guard.get(&key) {
            return entry.clone();
        }
    }
    let rasterized = font.rasterize(ch, phys_size);
    if let Ok(mut guard) = cache.lock() {
        if guard.len() > 2048 {
            guard.clear();
        }
        guard.insert(key, rasterized.clone());
    }
    rasterized
}

/// Draw bold condensed Anton display text with a crisp 8-way comic outline.
/// Honors `crate::raster::paint_scale()` and caches rasterized glyphs.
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
    // 0 = nothing drawn: callers fall back to Inter, also for scripts Anton lacks.
    let Some(font) = display_font().filter(|f| text.chars().all(|c| f.lookup_glyph_index(c) != 0))
    else {
        return 0;
    };
    let scale = crate::raster::paint_scale();
    let sf = crate::raster::paint_factor();
    let (bw, bh) = crate::raster::buffer_size((cw, ch), scale);
    let phys_size = (size * sf).max(1.0);
    let phys_outline = if outline_px > 0 {
        ((outline_px as f32 * sf).round() as i32).max(1)
    } else {
        0
    };
    let mut pen_x = x as f32 * sf;
    let baseline = (y as f32 * sf + phys_size * 0.88).round() as i32;
    let glyphs: Vec<(i32, i32, fontdue::Metrics, Vec<u8>)> = text
        .chars()
        .map(|c| {
            let (metrics, bitmap) = rasterize_cached(font, c, phys_size);
            let gx = pen_x.round() as i32 + metrics.xmin;
            let gy = baseline - metrics.height as i32 - metrics.ymin;
            pen_x += metrics.advance_width;
            (gx, gy, metrics, bitmap)
        })
        .collect();

    if phys_outline > 0 {
        let offsets = [
            (-phys_outline, 0),
            (phys_outline, 0),
            (0, -phys_outline),
            (0, phys_outline),
            (-phys_outline, -phys_outline),
            (phys_outline, -phys_outline),
            (-phys_outline, phys_outline),
            (phys_outline, phys_outline),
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
                            (bw, bh),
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
                    blend_pixel(canvas, (bw, bh), gx + col as i32, gy + row as i32, fg, cov);
                }
            }
        }
    }
    ((pen_x - x as f32 * sf) / sf).round() as i32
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
