//! LX5: bounded, read-only application icons for taskbar task buttons.
//!
//! Resolution chain: toplevel `app_id` -> `.desktop` file (`<id>.desktop`,
//! lower-cased id, or a matching `StartupWMClass`) -> `Icon=` -> a PNG in the
//! XDG icon theme directories (RiceHub-Luna-Icons first, then hicolor, then
//! Adwaita) -> a built-in generic glyph. Only PNG is decoded (no SVG renderer
//! ships); files and dimensions are size-capped and results live in a small
//! bounded cache, so a hostile `.desktop` or theme cannot grow memory or stall
//! the panel.
//!
//! P1-2: at a buffer scale above 1 the task button asks for the icon at its
//! PHYSICAL size (`ceil(16 x scale)`): the smallest theme PNG that is at least
//! that large (never upscaled when one exists), else a scalable SVG rendered
//! at exactly that size, cached per (icon, size) in a small bounded map.

use std::{
    cell::RefCell,
    collections::HashMap,
    fs,
    io::Read,
    path::{Path, PathBuf},
    rc::Rc,
};

pub const SIZE: u32 = 16;
const MAX_FILE_BYTES: u64 = 2 * 1024 * 1024;
const MAX_DIMENSION: u32 = 1024;
const MAX_DESKTOP_BYTES: u64 = 64 * 1024;
const MAX_SCANNED_DESKTOP_FILES: usize = 4000;
const CACHE_LIMIT: usize = 64;
const LUNA_PRIMARY_THEMES: [&str; 2] = ["RiceHub-Luna-Icons", "hicolor"];
const MERIDIAN_LIGHT_PRIMARY_THEMES: [&str; 3] = ["RiceBowl-Meridian-Icons", "Papirus", "hicolor"];
const MERIDIAN_DARK_PRIMARY_THEMES: [&str; 4] = [
    "RiceBowl-Meridian-Icons",
    "Papirus-Dark",
    "Papirus",
    "hicolor",
];
const FALLBACK_THEMES: [&str; 11] = [
    "Adwaita",
    "Papirus",
    "Papirus-Dark",
    "Mint-Y",
    "Mint-L",
    "Yaru",
    "breeze",
    "elementary-xfce",
    "Humanity",
    "gnome",
    "WhiteSur",
];
const SIZES: [u32; 11] = [16, 22, 24, 32, 48, 64, 96, 128, 256, 512, 1024];
const SVG_SUBDIRS: &[(&str, &str)] = &[
    ("scalable", "apps"),
    ("scalable", "categories"),
    ("scalable", "places"),
    ("scalable", "devices"),
    ("64x64", "apps"),
    ("48x48", "apps"),
    ("32x32", "apps"),
    ("64x64", "categories"),
    ("48x48", "categories"),
    ("32x32", "categories"),
    ("64x64", "places"),
    ("48x48", "places"),
    ("64x64", "devices"),
    ("48x48", "devices"),
    ("apps", "scalable"),
    ("categories", "scalable"),
    ("categories", "48"),
    ("categories", "32"),
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ThemeProfile {
    Luna,
    MeridianLight,
    MeridianDark,
}

impl ThemeProfile {
    fn primary_themes(self) -> &'static [&'static str] {
        match self {
            Self::Luna => &LUNA_PRIMARY_THEMES,
            Self::MeridianLight => &MERIDIAN_LIGHT_PRIMARY_THEMES,
            Self::MeridianDark => &MERIDIAN_DARK_PRIMARY_THEMES,
        }
    }
}

/// Straight-alpha 16 x 16 RGBA pixels, plus the key to look the same icon up
/// again at another size for a buffer scale above 1 (P1-2).
pub struct Icon {
    pub rgba: Vec<u8>,
    pub generic: bool,
    /// The `app_id` this icon was resolved for; `None` for the generic glyph
    /// and for icons loaded straight from a file.
    key: Option<String>,
}

thread_local! {
    static THEME_PROFILE: RefCell<ThemeProfile> = const { RefCell::new(ThemeProfile::Luna) };
    static CACHE: RefCell<HashMap<String, Rc<Icon>>> = RefCell::new(HashMap::new());
    /// Task icons at a physical edge for a scaled buffer (P1-2).
    static SIZED_CACHE: RefCell<HashMap<(String, u32), Rc<Bitmap>>> =
        RefCell::new(HashMap::new());
}

/// Switch icon theme lookup order for Meridian sessions (O-M3); XP Luna stays
/// on [`ThemeProfile::Luna`] so its icon resolution never changes.
pub fn set_meridian_themes(dark: bool) {
    let next = if dark {
        ThemeProfile::MeridianDark
    } else {
        ThemeProfile::MeridianLight
    };
    let changed = THEME_PROFILE.with(|slot| {
        let mut guard = slot.borrow_mut();
        if *guard == next {
            false
        } else {
            *guard = next;
            true
        }
    });
    if changed {
        CACHE.with(|cache| cache.borrow_mut().clear());
        SIZED_CACHE.with(|cache| cache.borrow_mut().clear());
    }
}

thread_local! {
    /// The owner's icon theme for this rice (settings), searched first.
    static USER_THEME: RefCell<Option<String>> = const { RefCell::new(None) };
}

/// Set (or clear) the owner's icon theme. Names are plain directory names;
/// anything else is ignored. Caches are dropped when it changes.
pub fn set_user_theme(name: Option<String>) {
    let name = name.filter(|n| {
        !n.is_empty()
            && n.len() <= 64
            && n.chars()
                .all(|c| c.is_ascii_alphanumeric() || "._+- ".contains(c))
            && !n.starts_with('.')
    });
    let changed = USER_THEME.with(|slot| {
        let mut slot = slot.borrow_mut();
        let changed = *slot != name;
        *slot = name;
        changed
    });
    if changed {
        CACHE.with(|cache| cache.borrow_mut().clear());
        SIZED_CACHE.with(|cache| cache.borrow_mut().clear());
        START_CACHE.with(|cache| cache.borrow_mut().clear());
    }
}

fn user_theme() -> Option<String> {
    USER_THEME.with(|slot| slot.borrow().clone())
}

/// Search order for primary themes: the owner's theme, then the rice's own themes.
fn primary_themes() -> Vec<String> {
    user_theme()
        .into_iter()
        .chain(
            active_profile()
                .primary_themes()
                .iter()
                .map(|t| (*t).to_owned()),
        )
        .collect()
}

/// System fallback themes checked after primary themes and pixmaps.
fn fallback_themes() -> Vec<String> {
    let primary = primary_themes();
    FALLBACK_THEMES
        .iter()
        .filter(|t| !primary.iter().any(|p| p == *t))
        .map(|t| (*t).to_owned())
        .collect()
}

fn active_profile() -> ThemeProfile {
    THEME_PROFILE.with(|slot| *slot.borrow())
}

/// Largest physical edge a task/dock icon is cached at (supports magnified HiDPI dock tiles).
const SIZED_MAX: u32 = 128;
const SIZED_CACHE_LIMIT: usize = 64;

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
    let mut icon = path
        .and_then(|path| load_png(&path))
        .unwrap_or_else(generic);
    if !icon.generic {
        icon.key = Some(key.clone());
    }
    let icon = Rc::new(icon);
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
/// `canvas_width`, `x` and `y` are logical; at a non-1 paint scale the icon
/// is the one rendered at the physical `ceil(16 x scale)` edge (not the 16 px
/// bitmap resampled), placed on the scaled logical tile.
pub fn blit(canvas: &mut [u8], canvas_width: u32, x: u32, y: u32, icon: &Icon) {
    let scale = crate::raster::paint_scale();
    if scale != crate::raster::UNIT_SCALE {
        let width = crate::raster::scale_len(canvas_width, scale);
        let rows = if width == 0 {
            0
        } else {
            (canvas.len() / 4 / width as usize) as u32
        };
        let edge = crate::raster::scale_len(SIZE, scale);
        let bitmap = sized_icon(icon, edge);
        let rect = crate::raster::scaled_rect(x, y, SIZE, SIZE);
        let n = bitmap.size;
        // One source pixel per destination pixel: the blit is a plain copy.
        crate::raster::blit_rgba_px(
            canvas,
            (width, rows),
            (rect.0, rect.1, n, n),
            (n, n),
            |sx, sy| {
                let at = ((sy * n + sx) * 4) as usize;
                bitmap
                    .rgba
                    .get(at..at + 4)
                    .map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
            },
        );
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

/// Like [`blit`] for another logical edge than 16, from the best rendition.
pub fn blit_sized(canvas: &mut [u8], width: u32, (x, y): (u32, u32), size: u32, icon: &Icon) {
    use crate::raster::{blit_rgba_px, paint_scale, scale_len, scaled_rect};
    let width = scale_len(width, paint_scale());
    let rows = (canvas.len() / 4 / width.max(1) as usize) as u32;
    let bitmap = sized_icon(icon, scale_len(size, paint_scale()));
    let (left, top, _, _) = scaled_rect(x, y, size, size);
    let edge = bitmap.size;
    blit_rgba_px(
        canvas,
        (width, rows),
        (left, top, edge, edge),
        (edge, edge),
        |sx, sy| {
            let at = ((sy * edge + sx) * 4) as usize;
            let pixel = bitmap.rgba.get(at..at + 4);
            pixel.map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
        },
    );
}

/// The task icon at exactly `edge` physical pixels (P1-2), from the best
/// rendition for that size; the generic glyph is drawn natively at `edge`.
fn sized_icon(icon: &Icon, edge: u32) -> Rc<Bitmap> {
    let edge = edge.clamp(SIZE, SIZED_MAX);
    let Some(key) = icon.key.as_deref() else {
        return Rc::new(sized_fallback(icon, edge));
    };
    let key = (key.to_string(), edge);
    if let Some(hit) = SIZED_CACHE.with(|cache| cache.borrow().get(&key).cloned()) {
        return hit;
    }
    let found = render_sized(icon, &key.0, edge, &data_dirs(), &icon_dirs());
    let found = Rc::new(found);
    SIZED_CACHE.with(|cache| {
        let mut cache = cache.borrow_mut();
        if cache.len() >= SIZED_CACHE_LIMIT {
            cache.clear();
        }
        cache.insert(key, found.clone());
    });
    found
}

/// [`sized_icon`] over explicit roots (unit-testable).
fn render_sized(
    icon: &Icon,
    app_id: &str,
    edge: u32,
    data_dirs: &[PathBuf],
    icon_dirs: &[PathBuf],
) -> Bitmap {
    resolve_sized(app_id, edge, data_dirs, icon_dirs)
        .and_then(|path| {
            let (rgba, n) = decode_icon(&path, edge)?;
            Some(Bitmap {
                size: edge,
                rgba: resample(&rgba, n, edge as usize),
            })
        })
        .unwrap_or_else(|| sized_fallback(icon, edge))
}

/// What to draw when no larger rendition exists: the generic glyph natively
/// at `edge`, or the 16 px bitmap enlarged smoothly.
fn sized_fallback(icon: &Icon, edge: u32) -> Bitmap {
    if icon.generic {
        return Bitmap {
            size: edge,
            rgba: generic_pixels(edge as usize),
        };
    }
    Bitmap {
        size: edge,
        rgba: resample(&icon.rgba, SIZE as usize, edge as usize),
    }
}

/// Straight-alpha RGBA bitmap of exactly `size` x `size` physical pixels.
pub struct Bitmap {
    pub size: u32,
    pub rgba: Vec<u8>,
}

/// Smallest and largest physical edge the Start painter may request.
const START_MIN: u32 = 8;
const START_MAX: u32 = 128;
const START_CACHE_LIMIT: usize = 96;

type StartKey = (PathBuf, u32);

thread_local! {
    static START_CACHE: RefCell<HashMap<StartKey, Option<Rc<Bitmap>>>> =
        RefCell::new(HashMap::new());
    static APP_ID_BITMAP_CACHE: RefCell<HashMap<(String, u32, bool), Option<Rc<Bitmap>>>> =
        RefCell::new(HashMap::new());
}

/// Resolve an application `app_id` directly to a cached `size x size` straight-alpha
/// RGBA bitmap (8..=128 px) from XDG icon themes / pixmaps. Used by Meridian Dock
/// for unpinned running windows without a matched `.desktop` file.
pub fn sized_bitmap(app_id: &str, size: u32) -> Option<Rc<Bitmap>> {
    sized_bitmap_inner(app_id, size, true)
}

/// [`sized_bitmap`] without the Meridian squircle plate: for system glyphs such
/// as the Trash, which must keep their own shape.
pub fn sized_bitmap_untiled(app_id: &str, size: u32) -> Option<Rc<Bitmap>> {
    sized_bitmap_inner(app_id, size, false)
}

fn sized_bitmap_inner(app_id: &str, size: u32, tile: bool) -> Option<Rc<Bitmap>> {
    if app_id.is_empty() || !(START_MIN..=START_MAX).contains(&size) {
        return None;
    }
    let key = (app_id.chars().take(128).collect::<String>(), size, tile);
    if let Some(hit) = APP_ID_BITMAP_CACHE.with(|c| c.borrow().get(&key).cloned()) {
        return hit;
    }
    let found = resolve_sized(&key.0, size, &data_dirs(), &icon_dirs()).and_then(|path| {
        let (rgba, n) = decode_icon(&path, size)?;
        Some(Rc::new(finish_bitmap(&path, rgba, n, size, tile)))
    });
    APP_ID_BITMAP_CACHE.with(|c| {
        let mut cache = c.borrow_mut();
        if cache.len() >= START_CACHE_LIMIT {
            cache.clear();
        }
        cache.insert(key, found.clone());
    });
    found
}

/// Meridian only: an icon that does not come from the bundled Meridian pack
/// is put on the squircle plate so the Dock stays visually consistent (S10.5).
fn needs_plate(path: &Path) -> bool {
    active_profile() != ThemeProfile::Luna
        && !path
            .components()
            .any(|part| part.as_os_str() == "RiceBowl-Meridian-Icons")
}

fn finish_bitmap(path: &Path, rgba: Vec<u8>, n: usize, size: u32, tile: bool) -> Bitmap {
    let edge = size as usize;
    if tile && needs_plate(path) {
        let inner = crate::icon_tile::inner_edge(edge);
        let small = resample(&rgba, n, inner);
        return Bitmap {
            size,
            rgba: crate::icon_tile::wrap(
                &small,
                inner,
                edge,
                active_profile() == ThemeProfile::MeridianDark,
            ),
        };
    }
    Bitmap {
        size,
        rgba: resample(&rgba, n, edge),
    }
}

pub fn clear_start_cache() {
    START_CACHE.with(|cache| {
        let mut cache = cache.borrow_mut();
        cache.clear();
        cache.shrink_to_fit();
    });
}

/// The `Icon=` of a `.desktop` file rendered at exactly `size` physical
/// pixels from the best PNG in the XDG icon themes (P1-2): the smallest
/// theme size that is at least `size` (so it is only ever scaled down), else
/// the largest smaller one. `None` when the entry has no PNG icon (SVG-only
/// themes included); the caller then draws its own original glyph. Lookups
/// are cached, negative results too, so repainting never touches the disk.
pub fn start_icon(desktop_file: &Path, size: u32) -> Option<Rc<Bitmap>> {
    if !(START_MIN..=START_MAX).contains(&size) {
        return None;
    }
    let key = (desktop_file.to_path_buf(), size);
    if let Some(hit) = START_CACHE.with(|cache| cache.borrow().get(&key).cloned()) {
        return hit;
    }
    let found = start_icon_in(desktop_file, size, &data_dirs(), &icon_dirs()).map(Rc::new);
    START_CACHE.with(|cache| {
        let mut cache = cache.borrow_mut();
        if cache.len() >= START_CACHE_LIMIT {
            cache.clear();
        }
        cache.insert(key, found.clone());
    });
    found
}

/// A user-chosen picture (absolute `.png`/`.svg`) at `size`, cached like
/// start icons. Used for custom desktop icons.
pub fn image_icon(path: &Path, size: u32) -> Option<Rc<Bitmap>> {
    if !(START_MIN..=START_MAX).contains(&size)
        || !path.is_absolute()
        || !path
            .extension()
            .is_some_and(|e| e.eq_ignore_ascii_case("png") || e.eq_ignore_ascii_case("svg"))
    {
        return None;
    }
    let key = (path.to_path_buf(), size);
    if let Some(hit) = START_CACHE.with(|cache| cache.borrow().get(&key).cloned()) {
        return hit;
    }
    let found = path
        .is_file()
        .then(|| decode_icon(path, size))
        .flatten()
        .map(|(rgba, n)| Rc::new(finish_bitmap(path, rgba, n, size, false)));
    START_CACHE.with(|cache| {
        let mut cache = cache.borrow_mut();
        if cache.len() >= START_CACHE_LIMIT {
            cache.clear();
        }
        cache.insert(key, found.clone());
    });
    found
}

/// Pure variant of [`start_icon`] over explicit roots (unit-testable).
pub fn start_icon_in(
    desktop_file: &Path,
    size: u32,
    data_dirs: &[PathBuf],
    icon_dirs: &[PathBuf],
) -> Option<Bitmap> {
    let name = read_icon(desktop_file, None)?;
    let path = find_icon_path(&name, size, data_dirs, icon_dirs)?;
    let (rgba, n) = decode_icon(&path, size)?;
    Some(finish_bitmap(&path, rgba, n, size, true))
}

/// Resolve an icon name or absolute path across primary themes, pixmaps, and
/// system fallback themes (preferring SVG over upscaling a too-small PNG).
fn find_icon_path(
    raw_icon: &str,
    size: u32,
    data_dirs: &[PathBuf],
    icon_dirs: &[PathBuf],
) -> Option<PathBuf> {
    if raw_icon.starts_with('/') {
        let path = PathBuf::from(raw_icon);
        return (path.extension().is_some_and(|e| e == "png" || e == "svg") && path.is_file())
            .then_some(path);
    }
    if raw_icon.is_empty() || raw_icon.contains('/') || raw_icon.contains("..") {
        return None;
    }
    let icon = strip_icon_ext(raw_icon);
    if icon.is_empty() {
        return None;
    }
    let lower = icon.to_lowercase();
    let candidates: Vec<&str> = if lower == icon {
        vec![icon]
    } else {
        vec![icon, lower.as_str()]
    };
    let primary = primary_themes();
    let fallback = fallback_themes();
    // 1. Primary themes: PNG (preferring SVG when PNG would be upscaled).
    for name in &candidates {
        if let Some((path, edge)) = theme_png_sized_in(name, &primary, icon_dirs, size) {
            if edge < size {
                if let Some(svg) = theme_svg_in(name, &primary, icon_dirs) {
                    return Some(svg);
                }
            }
            return Some(path);
        }
    }
    // 2. Primary themes: SVG.
    for name in &candidates {
        if let Some(path) = theme_svg_in(name, &primary, icon_dirs) {
            return Some(path);
        }
    }
    // 3. Pixmaps PNG.
    for name in &candidates {
        if let Some(path) = data_dirs
            .iter()
            .map(|dir| dir.join("pixmaps").join(format!("{name}.png")))
            .find(|path| path.is_file())
        {
            return Some(path);
        }
    }
    // 4. Pixmaps SVG.
    for name in &candidates {
        if let Some(path) = data_dirs
            .iter()
            .map(|dir| dir.join("pixmaps").join(format!("{name}.svg")))
            .find(|path| path.is_file())
        {
            return Some(path);
        }
    }
    // 5. Fallback themes: PNG (preferring SVG when PNG would be upscaled).
    for name in &candidates {
        if let Some((path, edge)) = theme_png_sized_in(name, &fallback, icon_dirs, size) {
            if edge < size {
                if let Some(svg) = theme_svg_in(name, &fallback, icon_dirs) {
                    return Some(svg);
                }
            }
            return Some(path);
        }
    }
    // 6. Fallback themes: SVG.
    for name in &candidates {
        if let Some(path) = theme_svg_in(name, &fallback, icon_dirs) {
            return Some(path);
        }
    }
    None
}

fn strip_icon_ext(name: &str) -> &str {
    for ext in [".png", ".svg", ".xpm"] {
        if let Some(stem) = name
            .len()
            .checked_sub(ext.len())
            .filter(|&i| name.is_char_boundary(i) && name[i..].eq_ignore_ascii_case(ext))
            .map(|i| &name[..i])
        {
            return stem;
        }
    }
    name
}

/// [`theme_png_for`] plus the edge of the PNG found (primary themes, then fallback).
fn theme_png_sized(name: &str, icon_dirs: &[PathBuf], size: u32) -> Option<(PathBuf, u32)> {
    theme_png_sized_in(name, &primary_themes(), icon_dirs, size)
        .or_else(|| theme_png_sized_in(name, &fallback_themes(), icon_dirs, size))
}

fn theme_png_sized_in(
    name: &str,
    themes: &[String],
    icon_dirs: &[PathBuf],
    size: u32,
) -> Option<(PathBuf, u32)> {
    let mut order: Vec<u32> = SIZES.iter().copied().filter(|s| *s >= size).collect();
    order.extend(SIZES.iter().rev().copied().filter(|s| *s < size));
    for theme in themes {
        for edge in &order {
            for root in icon_dirs {
                let base = root.join(theme);
                let size_dir = format!("{edge}x{edge}");
                let edge_dir = edge.to_string();
                let filename = format!("{name}.png");
                for path in [
                    base.join(&size_dir).join("apps").join(&filename),
                    base.join(&size_dir).join("categories").join(&filename),
                    base.join("apps").join(&edge_dir).join(&filename),
                    base.join("categories").join(&edge_dir).join(&filename),
                    base.join("legacy").join(&edge_dir).join(&filename),
                ] {
                    if path.is_file() {
                        return Some((path, *edge));
                    }
                }
            }
        }
    }
    None
}

/// Scalable SVG fallback in XDG themes when no PNG rendition exists (P2-7).
fn theme_svg_in(name: &str, themes: &[String], icon_dirs: &[PathBuf]) -> Option<PathBuf> {
    let filename = format!("{name}.svg");
    for theme in themes {
        for &(first, second) in SVG_SUBDIRS {
            for root in icon_dirs {
                let path = root.join(theme).join(first).join(second).join(&filename);
                if path.is_file() {
                    return Some(path);
                }
            }
        }
    }
    None
}

/// Resample to `s` x `s`: alpha-weighted area average when shrinking (no
/// aliasing), bilinear when enlarging (no blocky pixels), copy when equal.
fn resample(rgba: &[u8], n: usize, s: usize) -> Vec<u8> {
    if s == n {
        return rgba.to_vec();
    }
    if s < n {
        return downscale(rgba, n, s);
    }
    let mut out = vec![0_u8; s * s * 4];
    let ratio = n as f64 / s as f64;
    let at = |x: usize, y: usize| -> [f64; 4] {
        let p = &rgba[(y.min(n - 1) * n + x.min(n - 1)) * 4..][..4];
        let a = f64::from(p[3]);
        // Premultiplied so transparent texels never bleed their colour.
        [
            f64::from(p[0]) * a / 255.0,
            f64::from(p[1]) * a / 255.0,
            f64::from(p[2]) * a / 255.0,
            a,
        ]
    };
    for oy in 0..s {
        let fy = ((oy as f64 + 0.5) * ratio - 0.5).max(0.0);
        let (y0, ty) = (fy.floor() as usize, fy - fy.floor());
        for ox in 0..s {
            let fx = ((ox as f64 + 0.5) * ratio - 0.5).max(0.0);
            let (x0, tx) = (fx.floor() as usize, fx - fx.floor());
            let (a, b, c, d) = (
                at(x0, y0),
                at(x0 + 1, y0),
                at(x0, y0 + 1),
                at(x0 + 1, y0 + 1),
            );
            let mut mix = [0.0_f64; 4];
            for k in 0..4 {
                mix[k] = (a[k] * (1.0 - tx) + b[k] * tx) * (1.0 - ty)
                    + (c[k] * (1.0 - tx) + d[k] * tx) * ty;
            }
            let dst = (oy * s + ox) * 4;
            if mix[3] > 0.0 {
                for k in 0..3 {
                    out[dst + k] = (mix[k] * 255.0 / mix[3]).round().clamp(0.0, 255.0) as u8;
                }
                out[dst + 3] = mix[3].round().clamp(0.0, 255.0) as u8;
            }
        }
    }
    out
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

/// Pure resolution over explicit roots (unit-testable), for the 16 px task
/// button at a buffer scale of 1.
pub fn resolve(app_id: &str, data_dirs: &[PathBuf], icon_dirs: &[PathBuf]) -> Option<PathBuf> {
    resolve_sized(app_id, SIZE, data_dirs, icon_dirs)
}

/// [`resolve`] for an icon that will be shown `size` physical pixels wide
/// (P1-2): a theme PNG at least that large wins (the smallest such one, so it
/// is only ever scaled down); when the theme only ships smaller PNGs a
/// scalable SVG, rendered at exactly `size`, is preferred to enlarging them.
/// At `size <= 16` this is the original smallest-first order.
pub fn resolve_sized(
    app_id: &str,
    size: u32,
    data_dirs: &[PathBuf],
    icon_dirs: &[PathBuf],
) -> Option<PathBuf> {
    let app_id = app_id.trim();
    if app_id.is_empty() || app_id.contains('/') || app_id.contains("..") {
        return None;
    }
    if let Some(icon) = desktop_icon(app_id, data_dirs) {
        if let Some(path) = find_icon_path(&icon, size, data_dirs, icon_dirs) {
            return Some(path);
        }
        if icon.eq_ignore_ascii_case(app_id) {
            return None;
        }
    }
    find_icon_path(app_id, size, data_dirs, icon_dirs)
}

#[derive(Default)]
struct DesktopMeta {
    icon: Option<String>,
    wm_class: Option<String>,
    exec: Option<String>,
    no_display: bool,
}

fn read_desktop_meta(path: &Path) -> Option<DesktopMeta> {
    let mut data = String::new();
    fs::File::open(path)
        .ok()?
        .take(MAX_DESKTOP_BYTES)
        .read_to_string(&mut data)
        .ok()?;
    let mut in_entry = false;
    let mut meta = DesktopMeta::default();
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_entry = line == "[Desktop Entry]";
        } else if in_entry {
            if let Some(value) = line.strip_prefix("Icon=") {
                meta.icon.get_or_insert_with(|| value.trim().to_string());
            } else if let Some(value) = line.strip_prefix("StartupWMClass=") {
                meta.wm_class
                    .get_or_insert_with(|| value.trim().to_string());
            } else if let Some(value) = line.strip_prefix("Exec=") {
                meta.exec.get_or_insert_with(|| value.trim().to_string());
            } else if let Some(value) = line.strip_prefix("NoDisplay=") {
                meta.no_display = value.trim().eq_ignore_ascii_case("true");
            }
        }
    }
    Some(meta)
}

fn exec_basename(exec: &str) -> Option<&str> {
    let mut tokens = exec.split_whitespace();
    let mut tok = tokens.next()?;
    if Path::new(tok).file_name().and_then(|n| n.to_str()) == Some("env") {
        loop {
            tok = tokens.next()?;
            if !tok.contains('=') {
                break;
            }
        }
    }
    let trimmed = tok.trim_matches(|c| c == '"' || c == '\'');
    Path::new(trimmed).file_name()?.to_str()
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
    // Bounded scan: exact StartupWMClass wins immediately; reverse-DNS stem or
    // Exec= basename serves as a fallback for non-NoDisplay entries.
    let mut scanned = 0;
    let mut fallback: Option<String> = None;
    for dir in data_dirs {
        let Ok(entries) = fs::read_dir(dir.join("applications")) else {
            continue;
        };
        for entry in entries.flatten() {
            scanned += 1;
            if scanned > MAX_SCANNED_DESKTOP_FILES {
                return fallback;
            }
            let path = entry.path();
            if !path.extension().is_some_and(|e| e == "desktop") {
                continue;
            }
            let Some(meta) = read_desktop_meta(&path) else {
                continue;
            };
            let Some(icon) = meta.icon.filter(|value| !value.is_empty()) else {
                continue;
            };
            if meta
                .wm_class
                .as_deref()
                .is_some_and(|c| c.eq_ignore_ascii_case(app_id))
            {
                return Some(icon);
            }
            if fallback.is_none() && !meta.no_display {
                let stem_match = path
                    .file_stem()
                    .and_then(|s| s.to_str())
                    .and_then(|s| s.rsplit('.').next())
                    .is_some_and(|last| last.eq_ignore_ascii_case(app_id));
                let exec_match = meta
                    .exec
                    .as_deref()
                    .and_then(exec_basename)
                    .is_some_and(|b| b.eq_ignore_ascii_case(app_id));
                if stem_match || exec_match {
                    fallback = Some(icon);
                }
            }
        }
    }
    fallback
}

/// `Icon=` from `[Desktop Entry]`; with `wm_class` it must match
/// `StartupWMClass` (case-insensitive).
fn read_icon(path: &Path, wm_class: Option<&str>) -> Option<String> {
    let meta = read_desktop_meta(path)?;
    if let Some(wanted) = wm_class {
        if !meta
            .wm_class
            .as_deref()
            .is_some_and(|c| c.eq_ignore_ascii_case(wanted))
        {
            return None;
        }
    }
    meta.icon.filter(|value| !value.is_empty())
}

pub fn load_png(path: &Path) -> Option<Icon> {
    let (rgba, n) = decode_icon(path, SIZE * 2)?;
    Some(Icon {
        rgba: downscale(&rgba, n, SIZE as usize),
        generic: false,
        key: None,
    })
}

/// Decode a PNG directly, or rasterize a bounded `.svg` at `edge` px via
/// `rsvg-convert` when installed (P2-7).
fn decode_icon(path: &Path, edge: u32) -> Option<(Vec<u8>, usize)> {
    if path.extension().is_some_and(|e| e == "svg") {
        return render_svg(path, edge.clamp(START_MIN, START_MAX));
    }
    decode_png(path)
}

/// Bounded SVG rasterization via `rsvg-convert`; returns `None` cleanly if the
/// helper is absent or the file exceeds `MAX_FILE_BYTES`.
fn render_svg(path: &Path, edge: u32) -> Option<(Vec<u8>, usize)> {
    let meta = fs::metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_FILE_BYTES {
        return None;
    }
    let edge_str = edge.to_string();
    let output = std::process::Command::new("rsvg-convert")
        .args(["-w", &edge_str, "-h", &edge_str, "-f", "png"])
        .arg(path)
        .stdin(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .output()
        .ok()?;
    if !output.status.success() || output.stdout.len() as u64 > MAX_FILE_BYTES {
        return None;
    }
    decode_png_bytes(&output.stdout)
}

/// Bounded PNG decode to straight-alpha RGBA; `(pixels, side)`.
fn decode_png(path: &Path) -> Option<(Vec<u8>, usize)> {
    let meta = fs::metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_FILE_BYTES {
        return None;
    }
    let bytes = fs::read(path).ok()?;
    decode_png_bytes(&bytes)
}

pub(crate) fn decode_png_bytes(bytes: &[u8]) -> Option<(Vec<u8>, usize)> {
    let mut decoder = png::Decoder::new(std::io::Cursor::new(bytes));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().ok()?;
    let info = reader.info();
    if info.width == 0
        || info.height == 0
        || info.width > MAX_DIMENSION
        || info.height > MAX_DIMENSION
    {
        return None;
    }
    let mut buffer = vec![0; reader.output_buffer_size()];
    let frame = reader.next_frame(&mut buffer).ok()?;
    let (w, h) = (frame.width as usize, frame.height as usize);
    let pixels = w.checked_mul(h)?;
    let rgba: Vec<u8> = match frame.color_type {
        png::ColorType::Rgba => buffer.get(..pixels * 4)?.to_vec(),
        png::ColorType::Rgb => buffer
            .get(..pixels * 3)?
            .chunks_exact(3)
            .flat_map(|p| [p[0], p[1], p[2], 255])
            .collect(),
        png::ColorType::GrayscaleAlpha => buffer
            .get(..pixels * 2)?
            .chunks_exact(2)
            .flat_map(|p| [p[0], p[0], p[0], p[1]])
            .collect(),
        png::ColorType::Grayscale => buffer
            .get(..pixels)?
            .iter()
            .flat_map(|&g| [g, g, g, 255])
            .collect(),
        png::ColorType::Indexed => return None,
    };
    if w == h {
        return Some((rgba, w));
    }
    let n = w.max(h);
    let mut square = vec![0_u8; n * n * 4];
    let ox = (n - w) / 2;
    let oy = (n - h) / 2;
    for row in 0..h {
        let src = row * w * 4;
        let dst = ((oy + row) * n + ox) * 4;
        square[dst..dst + w * 4].copy_from_slice(&rgba[src..src + w * 4]);
    }
    Some((square, n))
}

/// Alpha-weighted area average to `s` x `s` (nearest when upscaling).
pub(crate) fn downscale(rgba: &[u8], n: usize, s: usize) -> Vec<u8> {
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
        rgba: generic_pixels(SIZE as usize),
        generic: true,
        key: None,
    }
}

/// The generic glyph drawn natively on an `s` x `s` square (not resampled):
/// a window frame laid out on the 16 px grid, edges at `ceil(v x s / 16)`,
/// so `s` = 16 and 32 give exactly the former 1x and 2x pixels.
fn generic_pixels(s: usize) -> Vec<u8> {
    let e = |v: usize| (v * s).div_ceil(SIZE as usize);
    let mut rgba = vec![0_u8; s * s * 4];
    for y in e(1)..s.saturating_sub(e(1)) {
        for x in e(1)..s.saturating_sub(e(1)) {
            let edge = x < e(2) || y < e(2) || x >= s - e(2) || y >= s - e(2);
            let color: [u8; 4] = if edge {
                [0x1c, 0x3f, 0x95, 255]
            } else if y < e(5) {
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
        write_png(&big, MAX_DIMENSION + 1, [0, 0, 0, 255]);
        assert!(load_png(&big).is_none());
        let junk = root.join("junk.png");
        fs::write(&junk, vec![0_u8; 1024]).unwrap();
        assert!(load_png(&junk).is_none());
        assert!(generic().generic);
        assert_eq!(generic().rgba.len(), 16 * 16 * 4);
        assert_eq!(generic_pixels(32).len(), 32 * 32 * 4);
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

    #[test]
    fn generic_glyph_is_unchanged_at_one_and_two_times_and_native_between() {
        // The former `generic_pixels(k)` for k = 1, 2.
        let old = |k: usize| {
            let s = 16 * k;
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
        };
        assert_eq!(generic_pixels(16), old(1));
        assert_eq!(generic_pixels(32), old(2));
        // 24 px (scale 1.5): drawn natively, only the three original colours.
        let colours: std::collections::BTreeSet<[u8; 4]> = generic_pixels(24)
            .chunks_exact(4)
            .map(|p| [p[0], p[1], p[2], p[3]])
            .collect();
        assert_eq!(colours.len(), 4, "{colours:?}"); // 3 colours + transparent
    }

    #[test]
    fn scaled_task_icons_ask_for_the_smallest_png_at_least_the_physical_size() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        for (edge, shade) in [(16_u32, 16_u8), (32, 32), (48, 48)] {
            write_png(
                &root.join(format!("share/icons/hicolor/{edge}x{edge}/apps/demo.png")),
                edge,
                [shade, 0, 0, 255],
            );
        }
        let pick = |size| {
            resolve_sized("demo", size, &data, &icons)
                .unwrap()
                .to_string_lossy()
                .into_owned()
        };
        // 1x: the 16 px file exactly as before; 1.5x: 24 px wanted -> 32;
        // 2x -> 32; 3x: 48 px wanted -> 48 (never upscaled from a smaller file).
        assert!(pick(16).contains("16x16"));
        assert!(pick(20).contains("32x32"));
        assert!(pick(24).contains("32x32"));
        assert!(pick(32).contains("32x32"));
        assert!(pick(48).contains("48x48"));
        assert_eq!(
            resolve("demo", &data, &icons),
            resolve_sized("demo", SIZE, &data, &icons)
        );
        // The rendered bitmap is exactly the physical edge, area-averaged down.
        let generic = generic();
        let bitmap = render_sized(&generic, "demo", 24, &data, &icons);
        assert_eq!((bitmap.size, bitmap.rgba.len()), (24, 24 * 24 * 4));
        assert_eq!(&bitmap.rgba[..4], &[32, 0, 0, 255]);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn a_scalable_svg_beats_enlarging_a_small_png() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        write_png(
            &root.join("share/icons/hicolor/16x16/apps/demo.png"),
            16,
            [9, 9, 9, 255],
        );
        // Only a 16 px PNG: used at every size (nothing better exists).
        assert!(resolve_sized("demo", 32, &data, &icons)
            .unwrap()
            .to_string_lossy()
            .ends_with("demo.png"));
        let svg = root.join("share/icons/hicolor/scalable/apps/demo.svg");
        fs::create_dir_all(svg.parent().unwrap()).unwrap();
        fs::write(&svg, "<svg xmlns='http://www.w3.org/2000/svg'/>").unwrap();
        // At 1x the PNG still wins (unchanged order); larger sizes use the SVG.
        assert!(resolve_sized("demo", 16, &data, &icons)
            .unwrap()
            .to_string_lossy()
            .ends_with("demo.png"));
        assert_eq!(resolve_sized("demo", 24, &data, &icons), Some(svg.clone()));
        assert_eq!(resolve_sized("demo", 32, &data, &icons), Some(svg));
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn scaled_blit_copies_the_physical_size_icon_without_resampling() {
        let mut canvas = vec![0xff_u8; 60 * 30 * 4];
        crate::raster::with_paint_scale(180, || blit(&mut canvas, 40, 4, 2, &generic()));
        // Physical tile at ceil(4 x 1.5) = 6, ceil(2 x 1.5) = 3, 24 x 24.
        let glyph = generic_pixels(24);
        for (row, col) in [(2_usize, 2_usize), (10, 10), (23, 23), (4, 12)] {
            let at = ((3 + row) * 60 + 6 + col) * 4;
            let src = (row * 24 + col) * 4;
            if glyph[src + 3] == 255 {
                assert_eq!(
                    (canvas[at + 2], canvas[at + 1], canvas[at]),
                    (glyph[src], glyph[src + 1], glyph[src + 2]),
                    "{row},{col}"
                );
            }
        }
    }

    #[test]
    fn sized_cache_is_bounded() {
        let icon = Icon {
            rgba: vec![0; (SIZE * SIZE * 4) as usize],
            generic: false,
            key: None,
        };
        for index in 0..(SIZED_CACHE_LIMIT * 2 + 3) {
            let named = Icon {
                key: Some(format!("no-such-app-{index}")),
                rgba: icon.rgba.clone(),
                generic: false,
            };
            let _ = sized_icon(&named, 24);
        }
        SIZED_CACHE.with(|cache| assert!(cache.borrow().len() <= SIZED_CACHE_LIMIT));
        // Edges are clamped, so a huge scale cannot ask for a huge bitmap.
        assert_eq!(sized_icon(&icon, 4000).size, SIZED_MAX);
    }

    fn entry(root: &Path, icon: &str) -> PathBuf {
        let path = root.join("share/applications/demo.desktop");
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(&path, format!("[Desktop Entry]\nName=Demo\nIcon={icon}\n")).unwrap();
        path
    }

    #[test]
    fn start_icon_renders_exactly_the_requested_size_from_the_best_theme_png() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        let desktop = entry(&root, "demo");
        for (edge, shade) in [(16_u8, 16_u8), (32, 32), (48, 48)] {
            write_png(
                &root.join(format!("share/icons/hicolor/{edge}x{edge}/apps/demo.png")),
                u32::from(edge),
                [shade, 0, 0, 255],
            );
        }
        // 32 px wanted: the 32 px file, not the blurry 16 or the oversized 48.
        let bitmap = start_icon_in(&desktop, 32, &data, &icons).unwrap();
        assert_eq!((bitmap.size, bitmap.rgba.len()), (32, 32 * 32 * 4));
        assert_eq!(&bitmap.rgba[..4], &[32, 0, 0, 255]);
        // 20 px (scale 1.25 of a 16 logical icon): shrunk from 32, never
        // upscaled from the 16 px file.
        let bitmap = start_icon_in(&desktop, 20, &data, &icons).unwrap();
        assert_eq!((bitmap.size, bitmap.rgba.len()), (20, 20 * 20 * 4));
        assert_eq!(&bitmap.rgba[..4], &[32, 0, 0, 255]);
        // 40 px (scale 1.5 of ~26 logical): from the 48 px file.
        let bitmap = start_icon_in(&desktop, 40, &data, &icons).unwrap();
        assert_eq!(&bitmap.rgba[..4], &[48, 0, 0, 255]);
        // Larger than any file: the biggest available, enlarged smoothly.
        let bitmap = start_icon_in(&desktop, 64, &data, &icons).unwrap();
        assert_eq!((bitmap.size, bitmap.rgba.len()), (64, 64 * 64 * 4));
        assert_eq!(&bitmap.rgba[..4], &[48, 0, 0, 255]);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn apps_that_only_ship_large_icons_still_get_them() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        let desktop = entry(&root, "demo");
        // Flatpak apps such as Obsidian export nothing below 512 px.
        for edge in [512, 128] {
            write_png(
                &root.join(format!("share/icons/hicolor/{edge}x{edge}/apps/demo.png")),
                edge,
                [9, 8, 7, 255],
            );
            let bitmap = start_icon_in(&desktop, 32, &data, &icons).unwrap();
            assert_eq!((bitmap.size, &bitmap.rgba[..4]), (32, &[9, 8, 7, 255][..]));
            assert!(theme_png_sized("demo", &icons, 32).is_some());
        }
        // The nearest sufficient size wins over a much larger one.
        assert_eq!(theme_png_sized("demo", &icons, 32).unwrap().1, 128);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn start_icon_falls_back_to_the_largest_smaller_file_and_pixmaps() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        let desktop = entry(&root, "demo");
        assert!(start_icon_in(&desktop, 32, &data, &icons).is_none());
        write_png(
            &root.join("share/icons/hicolor/16x16/apps/demo.png"),
            16,
            [7, 8, 9, 255],
        );
        let bitmap = start_icon_in(&desktop, 32, &data, &icons).unwrap();
        assert_eq!((bitmap.size, &bitmap.rgba[..4]), (32, &[7, 8, 9, 255][..]));
        // The Luna theme still wins at equal distance.
        write_png(
            &root.join("share/icons/RiceHub-Luna-Icons/32x32/apps/demo.png"),
            32,
            [1, 2, 3, 255],
        );
        let bitmap = start_icon_in(&desktop, 32, &data, &icons).unwrap();
        assert_eq!(&bitmap.rgba[..4], &[1, 2, 3, 255]);
        // Absolute Icon= paths and pixmaps resolve; hostile names do not.
        let absolute = root.join("abs.png");
        write_png(&absolute, 24, [4, 4, 4, 255]);
        let desktop = entry(&root, absolute.to_str().unwrap());
        assert_eq!(
            &start_icon_in(&desktop, 24, &data, &icons).unwrap().rgba[..4],
            &[4, 4, 4, 255]
        );
        write_png(&root.join("share/pixmaps/pix.png"), 32, [6, 6, 6, 255]);
        let desktop = entry(&root, "pix");
        assert_eq!(
            &start_icon_in(&desktop, 32, &data, &icons).unwrap().rgba[..4],
            &[6, 6, 6, 255]
        );
        for hostile in ["../../etc/passwd", "a/b", ""] {
            let desktop = entry(&root, hostile);
            assert!(
                start_icon_in(&desktop, 32, &data, &icons).is_none(),
                "{hostile}"
            );
        }
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn enlarging_is_smooth_and_keeps_transparency_clean() {
        // 2 x 2: opaque red | transparent over opaque red | transparent.
        let mut rgba = vec![0_u8; 2 * 2 * 4];
        rgba[..4].copy_from_slice(&[200, 0, 0, 255]);
        rgba[8..12].copy_from_slice(&[200, 0, 0, 255]);
        let big = resample(&rgba, 2, 8);
        assert_eq!(big.len(), 8 * 8 * 4);
        // Transparent texels never darken or tint the opaque edge.
        for pixel in big.chunks_exact(4).filter(|p| p[3] > 0) {
            assert_eq!(&pixel[..3], &[200, 0, 0]);
        }
        // Left edge opaque, right edge fully transparent, a ramp between.
        assert_eq!(big[3], 255);
        assert_eq!(big[7 * 4 + 3], 0);
        let ramp: Vec<u8> = (0..8).map(|x| big[x * 4 + 3]).collect();
        assert!(ramp.windows(2).all(|w| w[0] >= w[1]), "{ramp:?}");
        assert_eq!(resample(&rgba, 2, 2), rgba);
    }

    #[test]
    fn start_cache_is_bounded_and_remembers_misses() {
        let missing = Path::new("/nonexistent/riceplate/none.desktop");
        assert!(start_icon(missing, 32).is_none());
        START_CACHE.with(|cache| {
            assert!(cache.borrow().contains_key(&(missing.to_path_buf(), 32)));
        });
        for index in 0..(START_CACHE_LIMIT * 2 + 3) {
            let _ = start_icon(
                Path::new(&format!("/nonexistent/riceplate/{index}.desktop")),
                16,
            );
        }
        START_CACHE.with(|cache| assert!(cache.borrow().len() <= START_CACHE_LIMIT));
        // Out-of-range sizes are refused before any disk access.
        assert!(start_icon(missing, 0).is_none());
        assert!(start_icon(missing, START_MAX + 1).is_none());
    }

    #[test]
    fn svg_only_app_icons_resolve_and_rasterize() {
        let root = temp();
        let apps = root.join("applications");
        let svg_dir = root.join("icons/hicolor/scalable/apps");
        fs::create_dir_all(&apps).unwrap();
        fs::create_dir_all(&svg_dir).unwrap();
        let desktop = apps.join("svg-only.desktop");
        fs::write(&desktop, "[Desktop Entry]\nName=SVG App\nIcon=svg-only\n").unwrap();
        let svg = svg_dir.join("svg-only.svg");
        fs::write(
            &svg,
            r##"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" fill="#22aa44"/></svg>"##,
        )
        .unwrap();
        let data_dirs = vec![root.clone()];
        let icon_dirs = vec![root.join("icons")];
        assert_eq!(
            resolve("svg-only", &data_dirs, &icon_dirs),
            Some(svg.clone())
        );
        if std::process::Command::new("rsvg-convert")
            .arg("--version")
            .output()
            .is_ok_and(|o| o.status.success())
        {
            let task = load_png(&svg).expect("task SVG rasterized");
            assert!(!task.generic);
            assert_eq!(task.rgba.len(), (SIZE * SIZE * 4) as usize);
            assert!(task.rgba[1] > 140 && task.rgba[3] == 255);
            let bmp =
                start_icon_in(&desktop, 32, &data_dirs, &icon_dirs).expect("start SVG rasterized");
            assert_eq!(bmp.size, 32);
            assert!(bmp.rgba[1] > 140 && bmp.rgba[3] == 255);
        }
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn large_1024_and_nonsquare_pngs_decode_without_falling_back_to_generic() {
        let root = temp();
        let big = root.join("vscodium.png");
        write_png(&big, 1024, [0x21, 0x96, 0xf3, 255]);
        let icon = load_png(&big).expect("1024x1024 PNG must decode");
        assert!(!icon.generic);
        assert_eq!(icon.rgba.len(), (SIZE * SIZE * 4) as usize);
        assert_eq!(&icon.rgba[..4], &[0x21, 0x96, 0xf3, 255]);

        let rect = root.join("rect.png");
        let (w, h) = (64_u32, 48_u32);
        let mut encoder = png::Encoder::new(fs::File::create(&rect).unwrap(), w, h);
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        let mut writer = encoder.write_header().unwrap();
        let data: Vec<u8> = (0..(w * h)).flat_map(|_| [0xaa, 0x33, 0x44, 255]).collect();
        writer.write_image_data(&data).unwrap();
        drop(writer);
        let (sq, n) = decode_png(&rect).expect("non-square PNG must center-pad");
        assert_eq!(n, 64);
        assert_eq!(sq[3], 0, "top padding row must be transparent");
        assert_eq!(sq[(32 * 64 + 32) * 4 + 3], 255, "center must be opaque");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn fallback_themes_categories_and_pixmaps_order_work_for_luna_and_cobalt() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        fs::create_dir_all(root.join("share/applications")).unwrap();
        fs::write(
            root.join("share/applications/antigravity.desktop"),
            "[Desktop Entry]\nName=Antigravity\nIcon=applications-engineering\nStartupWMClass=Antigravity\n",
        )
        .unwrap();
        let papirus_svg = root.join("share/icons/Papirus/48x48/apps/applications-engineering.svg");
        fs::create_dir_all(papirus_svg.parent().unwrap()).unwrap();
        fs::write(&papirus_svg, "<svg xmlns='http://www.w3.org/2000/svg'/>").unwrap();
        assert_eq!(
            resolve("Antigravity", &data, &icons),
            Some(papirus_svg.clone())
        );
        // Cobalt user theme (RiceHub-Ten-Penguin) also resolves Papirus fallback.
        set_user_theme(Some("RiceHub-Ten-Penguin".to_owned()));
        assert_eq!(
            resolve("Antigravity", &data, &icons),
            Some(papirus_svg.clone())
        );
        set_user_theme(None);

        // Pixmaps beats Papirus fallback when hicolor/primary lacks the icon.
        fs::write(
            root.join("share/applications/com.visualstudio.CodeOSS.desktop"),
            "[Desktop Entry]\nName=VSCodium\nIcon=vscodium\nStartupWMClass=VSCodium\n",
        )
        .unwrap();
        let papirus_codium = root.join("share/icons/Papirus/48x48/apps/vscodium.svg");
        fs::create_dir_all(papirus_codium.parent().unwrap()).unwrap();
        fs::write(&papirus_codium, "<svg xmlns='http://www.w3.org/2000/svg'/>").unwrap();
        let pixmap = root.join("share/pixmaps/vscodium.png");
        write_png(&pixmap, 1024, [0, 120, 215, 255]);
        assert_eq!(resolve("VSCodium", &data, &icons), Some(pixmap));

        // hicolor still beats pixmaps and Papirus.
        let hicolor = root.join("share/icons/hicolor/48x48/apps/vscodium.png");
        write_png(&hicolor, 48, [10, 20, 30, 255]);
        assert_eq!(resolve("VSCodium", &data, &icons), Some(hicolor));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn desktop_lookup_matches_exec_basename_strips_extension_and_falls_back_to_app_id() {
        let root = temp();
        let data = vec![root.join("share")];
        let icons = vec![root.join("share/icons")];
        fs::create_dir_all(root.join("share/applications")).unwrap();
        fs::write(
            root.join("share/applications/com.visualstudio.CodeOSS.desktop"),
            "[Desktop Entry]\nName=VSCodium\nExec=/usr/share/codium/codium %F\nIcon=vscodium.png\n",
        )
        .unwrap();
        let pixmap = root.join("share/pixmaps/vscodium.png");
        write_png(&pixmap, 64, [0, 120, 215, 255]);
        assert_eq!(resolve("codium", &data, &icons), Some(pixmap));

        // Missing Icon= falls back to app_id lookup.
        fs::write(
            root.join("share/applications/broken.desktop"),
            "[Desktop Entry]\nName=Broken\nStartupWMClass=mytool\nIcon=does-not-exist\n",
        )
        .unwrap();
        let fallback = root.join("share/icons/hicolor/48x48/apps/mytool.png");
        write_png(&fallback, 48, [9, 8, 7, 255]);
        assert_eq!(resolve("mytool", &data, &icons), Some(fallback));
        let _ = fs::remove_dir_all(&root);
    }
}
