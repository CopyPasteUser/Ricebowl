//! LX5: bounded, read-only application icons for taskbar task buttons.
//!
//! Resolution chain: toplevel `app_id` -> `.desktop` file (`<id>.desktop`,
//! lower-cased id, or a matching `StartupWMClass`) -> `Icon=` -> a PNG in the
//! XDG icon theme directories (RiceHub-Luna-Icons first, then hicolor, then
//! Adwaita) -> a built-in generic glyph. Only PNG is decoded (no SVG renderer
//! ships); files and dimensions are size-capped and results live in a small
//! bounded cache, so a hostile `.desktop` or theme cannot grow memory or stall
//! the panel.

use std::{
    cell::RefCell,
    collections::HashMap,
    fs,
    io::Read,
    path::{Path, PathBuf},
    rc::Rc,
};

pub const SIZE: u32 = 16;
const MAX_FILE_BYTES: u64 = 512 * 1024;
const MAX_DIMENSION: u32 = 512;
const MAX_DESKTOP_BYTES: u64 = 64 * 1024;
const MAX_SCANNED_DESKTOP_FILES: usize = 4000;
const CACHE_LIMIT: usize = 64;
const THEMES: [&str; 3] = ["RiceHub-Luna-Icons", "hicolor", "Adwaita"];
const SIZES: [u32; 6] = [16, 22, 24, 32, 48, 64];

/// Straight-alpha 16 x 16 RGBA pixels, plus a 32 x 32 copy from the same
/// source for task buttons painted at a buffer scale above 1 (P0-1).
pub struct Icon {
    pub rgba: Vec<u8>,
    pub rgba_2x: Vec<u8>,
    pub generic: bool,
}

thread_local! {
    static CACHE: RefCell<HashMap<String, Rc<Icon>>> = RefCell::new(HashMap::new());
}

/// Cached icon for a toplevel `app_id`; never fails (generic fallback).
pub fn task_icon(app_id: &str) -> Rc<Icon> {
    let key: String = app_id.chars().take(128).collect();
    if let Some(hit) = CACHE.with(|cache| cache.borrow().get(&key).cloned()) {
        return hit;
    }
    let path = resolve(&key, &data_dirs(), &icon_dirs());
    if std::env::var("RICEBOWL_DE_TRACE_ICONS").as_deref() == Ok("1") {
        // Fixed-shape receipt for smokes: the resolved theme file, if any.
        eprintln!("RicePlate: task icon app_id={key} source={path:?}");
    }
    let icon = Rc::new(
        path.and_then(|path| load_png(&path))
            .unwrap_or_else(generic),
    );
    CACHE.with(|cache| {
        let mut cache = cache.borrow_mut();
        if cache.len() >= CACHE_LIMIT {
            cache.clear();
        }
        cache.insert(key, icon.clone());
    });
    icon
}

/// Blend into a Wayland ARGB8888 (little-endian B,G,R,A) canvas.
/// `canvas_width`, `x` and `y` are logical; at a non-1 paint scale the
/// 32 px copy is resampled onto the physical 16 x 16 logical tile.
pub fn blit(canvas: &mut [u8], canvas_width: u32, x: u32, y: u32, icon: &Icon) {
    let scale = crate::raster::paint_scale();
    if scale != crate::raster::UNIT_SCALE {
        let width = crate::raster::scale_len(canvas_width, scale);
        let rows = if width == 0 {
            0
        } else {
            (canvas.len() / 4 / width as usize) as u32
        };
        let n = SIZE * 2;
        let rect = crate::raster::scaled_rect(x, y, SIZE, SIZE);
        crate::raster::blit_rgba_px(canvas, (width, rows), rect, (n, n), |sx, sy| {
            let at = ((sy * n + sx) * 4) as usize;
            let p = &icon.rgba_2x[at..at + 4];
            [p[0], p[1], p[2], p[3]]
        });
        return;
    }
    for row in 0..SIZE {
        for col in 0..SIZE {
            let src = ((row * SIZE + col) * 4) as usize;
            let a = u32::from(icon.rgba[src + 3]);
            if a == 0 {
                continue;
            }
            let dst = (((y + row) * canvas_width + x + col) * 4) as usize;
            if dst + 4 > canvas.len() {
                return;
            }
            for (channel, source) in [(0, 2), (1, 1), (2, 0)] {
                let old = u32::from(canvas[dst + channel]);
                canvas[dst + channel] =
                    ((u32::from(icon.rgba[src + source]) * a + old * (255 - a)) / 255) as u8;
            }
            canvas[dst + 3] = 255;
        }
    }
}

fn home() -> Option<PathBuf> {
    std::env::var_os("HOME").map(PathBuf::from)
}

fn data_dirs() -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    match std::env::var_os("XDG_DATA_HOME") {
        Some(value) if !value.is_empty() => dirs.push(PathBuf::from(value)),
        _ => dirs.extend(home().map(|home| home.join(".local/share"))),
    }
    let system = std::env::var("XDG_DATA_DIRS").unwrap_or_default();
    let system = if system.is_empty() {
        "/usr/local/share:/usr/share".to_string()
    } else {
        system
    };
    dirs.extend(
        system
            .split(':')
            .filter(|d| d.starts_with('/'))
            .map(PathBuf::from),
    );
    dirs
}

fn icon_dirs() -> Vec<PathBuf> {
    let mut dirs: Vec<PathBuf> = data_dirs().iter().map(|dir| dir.join("icons")).collect();
    dirs.extend(home().map(|home| home.join(".icons")));
    dirs
}

/// Pure resolution over explicit roots (unit-testable).
pub fn resolve(app_id: &str, data_dirs: &[PathBuf], icon_dirs: &[PathBuf]) -> Option<PathBuf> {
    let app_id = app_id.trim();
    if app_id.is_empty() || app_id.contains('/') || app_id.contains("..") {
        return None;
    }
    let icon = desktop_icon(app_id, data_dirs).unwrap_or_else(|| app_id.to_string());
    if icon.starts_with('/') {
        let path = PathBuf::from(&icon);
        return (path.extension().is_some_and(|e| e == "png") && path.is_file()).then_some(path);
    }
    if icon.contains('/') || icon.contains("..") || icon.is_empty() {
        return None;
    }
    let lower = icon.to_lowercase();
    for name in [icon.as_str(), lower.as_str()] {
        if let Some(path) = theme_png(name, icon_dirs) {
            return Some(path);
        }
    }
    data_dirs
        .iter()
        .map(|dir| dir.join("pixmaps").join(format!("{icon}.png")))
        .find(|path| path.is_file())
}

fn theme_png(name: &str, icon_dirs: &[PathBuf]) -> Option<PathBuf> {
    for theme in THEMES {
        for size in SIZES {
            for root in icon_dirs {
                let path = root
                    .join(theme)
                    .join(format!("{size}x{size}"))
                    .join("apps")
                    .join(format!("{name}.png"));
                if path.is_file() {
                    return Some(path);
                }
            }
        }
    }
    None
}

fn desktop_icon(app_id: &str, data_dirs: &[PathBuf]) -> Option<String> {
    let lower = app_id.to_lowercase();
    for dir in data_dirs {
        let apps = dir.join("applications");
        for name in [app_id, lower.as_str()] {
            if let Some(icon) = read_icon(&apps.join(format!("{name}.desktop")), None) {
                return Some(icon);
            }
        }
    }
    // StartupWMClass match (bounded scan, one level).
    let mut scanned = 0;
    for dir in data_dirs {
        let Ok(entries) = fs::read_dir(dir.join("applications")) else {
            continue;
        };
        for entry in entries.flatten() {
            scanned += 1;
            if scanned > MAX_SCANNED_DESKTOP_FILES {
                return None;
            }
            let path = entry.path();
            if path.extension().is_some_and(|e| e == "desktop") {
                if let Some(icon) = read_icon(&path, Some(app_id)) {
                    return Some(icon);
                }
            }
        }
    }
    None
}

/// `Icon=` from `[Desktop Entry]`; with `wm_class` it must match
/// `StartupWMClass` (case-insensitive).
fn read_icon(path: &Path, wm_class: Option<&str>) -> Option<String> {
    let mut data = String::new();
    fs::File::open(path)
        .ok()?
        .take(MAX_DESKTOP_BYTES)
        .read_to_string(&mut data)
        .ok()?;
    let mut in_entry = false;
    let (mut icon, mut class) = (None, None);
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_entry = line == "[Desktop Entry]";
        } else if in_entry {
            if let Some(value) = line.strip_prefix("Icon=") {
                icon.get_or_insert(value.trim().to_string());
            } else if let Some(value) = line.strip_prefix("StartupWMClass=") {
                class.get_or_insert(value.trim().to_string());
            }
        }
    }
    if let Some(wanted) = wm_class {
        if !class.is_some_and(|c| c.eq_ignore_ascii_case(wanted)) {
            return None;
        }
    }
    icon.filter(|value| !value.is_empty())
}

pub fn load_png(path: &Path) -> Option<Icon> {
    let meta = fs::metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_FILE_BYTES {
        return None;
    }
    let file = fs::File::open(path).ok()?;
    let mut decoder = png::Decoder::new(std::io::BufReader::new(file));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().ok()?;
    let info = reader.info();
    if info.width == 0
        || info.width != info.height
        || info.width > MAX_DIMENSION
        || info.height > MAX_DIMENSION
    {
        return None;
    }
    let mut buffer = vec![0; reader.output_buffer_size()];
    let frame = reader.next_frame(&mut buffer).ok()?;
    let n = frame.width as usize;
    let rgba: Vec<u8> = match frame.color_type {
        png::ColorType::Rgba => buffer.get(..n * n * 4)?.to_vec(),
        png::ColorType::Rgb => buffer
            .get(..n * n * 3)?
            .chunks_exact(3)
            .flat_map(|p| [p[0], p[1], p[2], 255])
            .collect(),
        png::ColorType::GrayscaleAlpha => buffer
            .get(..n * n * 2)?
            .chunks_exact(2)
            .flat_map(|p| [p[0], p[0], p[0], p[1]])
            .collect(),
        png::ColorType::Grayscale => buffer
            .get(..n * n)?
            .iter()
            .flat_map(|&g| [g, g, g, 255])
            .collect(),
        png::ColorType::Indexed => return None,
    };
    Some(Icon {
        rgba: downscale(&rgba, n, SIZE as usize),
        rgba_2x: downscale(&rgba, n, SIZE as usize * 2),
        generic: false,
    })
}

/// Alpha-weighted area average to `s` x `s` (nearest when upscaling).
fn downscale(rgba: &[u8], n: usize, s: usize) -> Vec<u8> {
    let mut out = vec![0_u8; s * s * 4];
    for oy in 0..s {
        for ox in 0..s {
            let (x0, x1) = (ox * n / s, ((ox + 1) * n / s).max(ox * n / s + 1));
            let (y0, y1) = (oy * n / s, ((oy + 1) * n / s).max(oy * n / s + 1));
            let (mut r, mut g, mut b, mut a, mut count) = (0_u64, 0_u64, 0_u64, 0_u64, 0_u64);
            for y in y0..y1.min(n) {
                for x in x0..x1.min(n) {
                    let p = &rgba[(y * n + x) * 4..][..4];
                    let w = u64::from(p[3]);
                    r += u64::from(p[0]) * w;
                    g += u64::from(p[1]) * w;
                    b += u64::from(p[2]) * w;
                    a += w;
                    count += 1;
                }
            }
            let dst = (oy * s + ox) * 4;
            if a > 0 && count > 0 {
                out[dst] = (r / a) as u8;
                out[dst + 1] = (g / a) as u8;
                out[dst + 2] = (b / a) as u8;
                out[dst + 3] = (a / count) as u8;
            }
        }
    }
    out
}

/// Original generic application glyph: a small window frame.
pub fn generic() -> Icon {
    Icon {
        rgba: generic_pixels(1),
        rgba_2x: generic_pixels(2),
        generic: true,
    }
}

/// The generic glyph drawn natively at `k` times 16 px (not resampled).
fn generic_pixels(k: usize) -> Vec<u8> {
    let s = SIZE as usize * k;
    let mut rgba = vec![0_u8; s * s * 4];
    for y in k..s - k {
        for x in k..s - k {
            let edge = x < 2 * k || y < 2 * k || x >= s - 2 * k || y >= s - 2 * k;
            let color: [u8; 4] = if edge {
                [0x1c, 0x3f, 0x95, 255]
            } else if y < 5 * k {
                [0x3a, 0x6e, 0xe0, 255]
            } else {
                [0xf4, 0xf4, 0xee, 255]
            };
            rgba[(y * s + x) * 4..][..4].copy_from_slice(&color);
        }
    }
    rgba
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp() -> PathBuf {
        let root = std::env::temp_dir().join(format!(
            "riceplate-icons-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::create_dir_all(&root).unwrap();
        root
    }

    fn write_png(path: &Path, n: u32, rgba: [u8; 4]) {
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        let mut encoder = png::Encoder::new(fs::File::create(path).unwrap(), n, n);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        let mut writer = encoder.write_header().unwrap();
        let data: Vec<u8> = (0..n * n).flat_map(|_| rgba).collect();
        writer.write_image_data(&data).unwrap();
    }

    #[test]
    fn desktop_icon_name_resolves_through_theme_preference_order() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        fs::create_dir_all(root.join("share/applications")).unwrap();
        fs::write(
            root.join("share/applications/org.example.App.desktop"),
            "[Desktop Entry]\nName=App\nIcon=exapp\n[Desktop Action x]\nIcon=other\n",
        )
        .unwrap();
        write_png(
            &root.join("share/icons/hicolor/48x48/apps/exapp.png"),
            48,
            [1, 2, 3, 255],
        );
        write_png(
            &root.join("share/icons/Adwaita/16x16/apps/exapp.png"),
            16,
            [9, 9, 9, 255],
        );
        let found = resolve("org.example.App", &data, &icons).unwrap();
        assert!(found.ends_with("hicolor/48x48/apps/exapp.png"));
        // The Luna theme wins over hicolor when it ships a PNG.
        write_png(
            &root.join("share/icons/RiceHub-Luna-Icons/32x32/apps/exapp.png"),
            32,
            [5, 5, 5, 255],
        );
        let found = resolve("org.example.App", &data, &icons).unwrap();
        assert!(found.to_string_lossy().contains("RiceHub-Luna-Icons"));
        let icon = load_png(&found).unwrap();
        assert_eq!(icon.rgba.len(), 16 * 16 * 4);
        assert_eq!(&icon.rgba[..4], &[5, 5, 5, 255]);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn app_id_without_desktop_file_is_the_icon_name_and_wmclass_matches() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        write_png(
            &root.join("share/icons/hicolor/48x48/apps/foot.png"),
            48,
            [7, 7, 7, 255],
        );
        assert!(resolve("foot", &data, &icons).is_some());
        fs::create_dir_all(root.join("share/applications")).unwrap();
        fs::write(
            root.join("share/applications/real-name.desktop"),
            "[Desktop Entry]\nIcon=viaclass\nStartupWMClass=Weird\n",
        )
        .unwrap();
        write_png(
            &root.join("share/icons/hicolor/32x32/apps/viaclass.png"),
            32,
            [1, 1, 1, 255],
        );
        assert!(resolve("weird", &data, &icons)
            .unwrap()
            .ends_with("viaclass.png"));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn hostile_ids_missing_icons_oversize_and_junk_png_fall_back() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        assert!(resolve("../../etc/passwd", &data, &icons).is_none());
        assert!(resolve("", &data, &icons).is_none());
        assert!(resolve("nothing-here", &data, &icons).is_none());
        let big = root.join("big.png");
        write_png(&big, 600, [0, 0, 0, 255]);
        assert!(load_png(&big).is_none());
        let junk = root.join("junk.png");
        fs::write(&junk, vec![0_u8; 1024]).unwrap();
        assert!(load_png(&junk).is_none());
        assert!(generic().generic);
        assert_eq!(generic().rgba.len(), 16 * 16 * 4);
        assert_eq!(generic().rgba_2x.len(), 32 * 32 * 4);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn cache_is_bounded() {
        for index in 0..(CACHE_LIMIT * 2 + 3) {
            let _ = task_icon(&format!("no-such-app-{index}"));
        }
        CACHE.with(|cache| assert!(cache.borrow().len() <= CACHE_LIMIT));
    }

    #[test]
    fn blit_blends_into_argb_canvas() {
        let mut canvas = vec![0xff_u8; 40 * 20 * 4];
        blit(&mut canvas, 40, 4, 2, &generic());
        let at = ((2 + 1) * 40 + 4 + 1) * 4;
        assert_eq!(&canvas[at..at + 4], &[0x95, 0x3f, 0x1c, 255]);
    }
}
