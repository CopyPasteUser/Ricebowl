//! Load private Rice Creator v0.5 assets once before opening Wayland surfaces.
//! Only content-addressed fonts and 48px PNGs can be used by the renderer.

use std::{
    collections::{HashMap, VecDeque},
    env,
    error::Error,
    fs::{self, OpenOptions},
    io::{Cursor, Read},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::PathBuf,
    sync::{Arc, Mutex, OnceLock},
};

use crate::bidi_layout::{BaseDirection, LineLayout};
use crate::recipe::ArtworkSelection;
use sha2::{Digest, Sha256};

const ICON_MAX: usize = 128 * 1024;
const FONT_MAX: usize = 1024 * 1024;
// Keep the common Latin glyphs warm and bound any additional Unicode masks.
// A glyph occupies no more than 32x32 bytes at the two supported scales.
const DYNAMIC_GLYPH_LIMIT: usize = 512;
const SHAPED_LAYOUT_LIMIT: usize = 96;
/// Largest face: a 15 px label at 4x buffer scale still fits.
const MAX_FACE_PX: f32 = 64.0;

/// A 48 x 48 straight-alpha RGBA icon. `.1` names an original procedural
/// pictogram ([`LUNA_PICTOGRAMS`] index) that can be re-rasterized at any
/// buffer scale instead of resampling the 48 px bitmap (P1-2); creator PNG
/// artwork has no vector source and stays a resampled bitmap.
pub struct IconPixels(pub Vec<u8>, pub Option<usize>);

struct Glyph {
    width: u32,
    height: u32,
    xmin: i32,
    ymin: i32,
    advance: f32,
    pixels: Vec<u8>,
}

#[derive(Clone, Copy)]
struct PositionedGlyph {
    face: FontFace,
    index: u16,
    /// Logical extended-grapheme index in the laid-out label.
    grapheme: u32,
    advance: f32,
    x_offset: f32,
    y_offset: f32,
}

// Loaded once per process, not once per output/surface. Private recipe fonts
// can fall back to the already-distributed OFL font without host discovery.
static BUNDLED_FALLBACK: OnceLock<fontdue::Font> = OnceLock::new();

#[derive(Debug, Clone, Copy, Hash, PartialEq, Eq)]
enum FontFace {
    Primary,
    Fallback,
    /// Trusted installed font (`system_fallback` slot); shaped runs only.
    System(u8),
}
type GlyphKey = (FontFace, char);

pub struct FontSprites {
    font: Arc<fontdue::Font>,
    source: Arc<Vec<u8>>,
    fallback: Option<&'static fontdue::Font>,
    cache: Mutex<GlyphCache>,
    cell: u32,
    size: f32,
    proportional: bool,
    /// Consult trusted system fonts for clusters neither bundled face covers.
    system_fallback: bool,
    /// P0-1: the same face rasterized for the current non-1 buffer scale,
    /// created on first use and replaced when the scale changes.
    scaled: Mutex<Option<(u32, Arc<FontSprites>)>>,
    /// P2-1: this is Wine's installed Tahoma (O-5), not the bundled face.
    tahoma: bool,
}

/// One face's logical run: text plus `(byte offset, grapheme index)` pairs.
type FaceSegment = (FontFace, String, Vec<(usize, u32)>);

/// A shaped label is cached per paragraph direction: forcing the direction
/// of a truncated label can change its run order.
type LayoutKey = (BaseDirection, String);

struct GlyphCache {
    glyphs: HashMap<GlyphKey, Glyph>,
    dynamic: VecDeque<GlyphKey>,
    shaped: HashMap<(FontFace, u16), Glyph>,
    shaped_dynamic: VecDeque<(FontFace, u16)>,
    layouts: HashMap<LayoutKey, Vec<PositionedGlyph>>,
    layout_order: VecDeque<LayoutKey>,
}

impl GlyphCache {
    fn insert_dynamic(&mut self, key: GlyphKey, glyph: Glyph) {
        if self.dynamic.len() == DYNAMIC_GLYPH_LIMIT {
            if let Some(oldest) = self.dynamic.pop_front() {
                self.glyphs.remove(&oldest);
            }
        }
        self.dynamic.push_back(key);
        self.glyphs.insert(key, glyph);
    }

    fn insert_shaped(&mut self, key: (FontFace, u16), glyph: Glyph) {
        if self.shaped_dynamic.len() >= DYNAMIC_GLYPH_LIMIT {
            if let Some(oldest) = self.shaped_dynamic.pop_front() {
                self.shaped.remove(&oldest);
            }
        }
        self.shaped_dynamic.push_back(key);
        self.shaped.insert(key, glyph);
    }

    fn insert_layout(&mut self, key: LayoutKey, layout: Vec<PositionedGlyph>) {
        if self.layout_order.len() >= SHAPED_LAYOUT_LIMIT {
            if let Some(oldest) = self.layout_order.pop_front() {
                self.layouts.remove(&oldest);
            }
        }
        self.layout_order.push_back(key.clone());
        self.layouts.insert(key, layout);
    }
}

pub struct LoadedArtwork {
    pub font: Option<FontSprites>,
    pub icons: [Option<IconPixels>; 3],
}

fn private_directory() -> Result<PathBuf, Box<dyn Error>> {
    let config = match env::var_os("XDG_CONFIG_HOME") {
        Some(value) => {
            let path = PathBuf::from(value);
            if !path.is_absolute() {
                return Err("XDG_CONFIG_HOME must be absolute".into());
            }
            path
        }
        None => {
            let home = env::var_os("HOME").ok_or("HOME is missing")?;
            PathBuf::from(home).join(".config")
        }
    };
    let ricebowl = config.join("ricebowl");
    let directory = ricebowl.join("visual-assets");
    for (index, path) in [&config, &ricebowl, &directory].into_iter().enumerate() {
        let metadata = fs::symlink_metadata(path)?;
        if !metadata.is_dir()
            || metadata.uid() != unsafe { libc::geteuid() }
            || metadata.mode() & 0o022 != 0
            || (index == 2 && metadata.mode() & 0o077 != 0)
        {
            return Err("Unsafe visual asset directory".into());
        }
    }
    Ok(directory)
}

fn read_asset(
    folder: &std::path::Path,
    id: &str,
    suffix: &str,
    max: usize,
) -> Result<Vec<u8>, Box<dyn Error>> {
    // Parse already verified the 64 lowercase hexadecimal characters. Even if
    // the recipe is swapped after validation, only a fixed filename is opened.
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(folder.join(format!("{id}.{suffix}")))?;
    let info = file.metadata()?;
    if !info.is_file()
        || info.uid() != unsafe { libc::geteuid() }
        || info.mode() & 0o077 != 0
        || info.len() > max as u64
    {
        return Err("Unsafe private visual asset".into());
    }
    let mut data = Vec::new();
    file.take((max + 1) as u64).read_to_end(&mut data)?;
    if data.len() > max || hex_digest(&data) != id[5..] {
        return Err("Visual asset exceeds limit or differs from SHA-256 ID".into());
    }
    Ok(data)
}

fn hex_digest(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

fn icon_png(data: &[u8]) -> Result<IconPixels, Box<dyn Error>> {
    let decoder = png::Decoder::new(Cursor::new(data));
    let mut reader = decoder.read_info()?;
    let info = reader.info();
    if info.width != 48
        || info.height != 48
        || info.color_type != png::ColorType::Rgba
        || info.bit_depth != png::BitDepth::Eight
    {
        return Err("Creator icons require 48x48 8-bit RGBA PNG".into());
    }
    let mut pixels = vec![0; reader.output_buffer_size()];
    let frame = reader.next_frame(&mut pixels)?;
    if frame.buffer_size() != 48 * 48 * 4 {
        return Err("Unexpected decoded icon size".into());
    }
    pixels.truncate(frame.buffer_size());
    Ok(IconPixels(pixels, None))
}

fn font_glyphs(
    data: Vec<u8>,
    scale: u32,
    proportional: bool,
) -> Result<FontSprites, Box<dyn Error>> {
    let font = Arc::new(fontdue::Font::from_bytes(
        data.as_slice(),
        fontdue::FontSettings::default(),
    )?);
    let cell = 8 * scale;
    let size = if proportional {
        11.0 * scale as f32
    } else {
        (cell + 2) as f32
    };
    let mut glyphs = HashMap::new();
    // Bounded upfront rasterization: each redraw only reads cached masks.
    // Unsupported Unicode falls back to the built-in bitmap tables.
    for code in 32..=126_u32 {
        let Some(character) = char::from_u32(code) else {
            continue;
        };
        // A missing cmap entry must use the visible '?' fallback; otherwise
        // prewarming .notdef under the original scalar hides the fallback.
        if font.lookup_glyph_index(character) == 0 {
            continue;
        }
        let bounds = font.metrics(character, size);
        if bounds.width > 32 || bounds.height > 32 {
            continue;
        }
        let (metrics, pixels) = font.rasterize(character, size);
        glyphs.insert(
            (FontFace::Primary, character),
            Glyph {
                width: metrics.width as u32,
                height: metrics.height as u32,
                xmin: metrics.xmin,
                ymin: metrics.ymin,
                advance: metrics.advance_width,
                pixels,
            },
        );
    }
    let fallback = if proportional {
        None
    } else {
        Some(BUNDLED_FALLBACK.get_or_init(|| {
            fontdue::Font::from_bytes(
                include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf") as &[u8],
                fontdue::FontSettings::default(),
            )
            .expect("bundled OFL fallback font must be valid")
        }))
    };
    Ok(FontSprites {
        font,
        source: Arc::new(data),
        fallback,
        cache: Mutex::new(GlyphCache {
            glyphs,
            dynamic: VecDeque::new(),
            shaped: HashMap::new(),
            shaped_dynamic: VecDeque::new(),
            layouts: HashMap::new(),
            layout_order: VecDeque::new(),
        }),
        cell,
        size,
        proportional,
        // Only the shaped, proportional face may use system fonts; private
        // recipe faces keep their cell metrics and visible replacement.
        system_fallback: proportional,
        scaled: Mutex::new(None),
        tahoma: false,
    })
}

#[cfg(test)]
pub fn private_face_for_test() -> FontSprites {
    let data = include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec();
    font_glyphs(data, 1, false).unwrap()
}

#[cfg(test)]
pub fn fixture_font(scale: u32) -> Option<FontSprites> {
    let data = fs::read("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf").ok()?;
    font_glyphs(data, scale, false).ok()
}

/// P2-1 (O-5): Wine's LGPL Tahoma (`fonts-wine`) from its compile-time
/// trusted path when installed and not opted out with
/// `RICEBOWL_START_FONT=liberation`; never embedded. Unit tests stay on the
/// bundled face so layout tests do not depend on the host.
fn installed_tahoma() -> Option<Vec<u8>> {
    if cfg!(test) || env::var("RICEBOWL_START_FONT").is_ok_and(|v| v == "liberation") {
        return None;
    }
    crate::start_fonts::read_face(std::path::Path::new(crate::start_fonts::TAHOMA_REGULAR))
}

/// The one Luna UI face: installed Tahoma, else the embedded Liberation Sans
/// (unmodified, SIL OFL 1.1). Same family on every RicePlate surface.
fn luna_ui_face(tahoma: Option<Vec<u8>>, scale: u32) -> Result<FontSprites, Box<dyn Error>> {
    if let Some(Ok(mut face)) = tahoma.map(|bytes| font_glyphs(bytes, scale, true)) {
        face.tahoma = true;
        return Ok(face);
    }
    font_glyphs(
        include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
        scale,
        true,
    )
}

/// M2-1: Installed Inter (`fonts-inter`, SIL OFL) from compile-time trusted
/// paths; never bundled. Unit tests stay on the bundled face for host
/// determinism unless exercising `meridian_ui_face` explicitly.
fn installed_inter() -> Option<Vec<u8>> {
    if cfg!(test) {
        return None;
    }
    crate::start_fonts::INTER_REGULAR_PATHS
        .iter()
        .find_map(|path| crate::start_fonts::read_face(std::path::Path::new(path)))
}

fn meridian_ui_face(inter: Option<Vec<u8>>, scale: u32) -> Result<FontSprites, Box<dyn Error>> {
    if let Some(Ok(face)) = inter.map(|bytes| font_glyphs(bytes, scale, true)) {
        return Ok(face);
    }
    font_glyphs(
        include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
        scale,
        true,
    )
}

pub fn load(selection: &ArtworkSelection, scale: u32) -> Result<LoadedArtwork, Box<dyn Error>> {
    let needs_files = selection
        .font
        .as_ref()
        .is_some_and(|id| id != "builtin-luna-ui" && id != "builtin-meridian-ui")
        || selection
            .icons
            .iter()
            .any(|icon| icon.as_deref().is_some_and(|id| id != "builtin-luna"));
    if selection.font.is_none() && selection.icons.iter().all(Option::is_none) {
        return Ok(LoadedArtwork {
            font: None,
            icons: [None, None, None],
        });
    }
    let folder = if needs_files {
        Some(private_directory()?)
    } else {
        None
    };
    let font = selection
        .font
        .as_ref()
        .map(|id| {
            if id == "builtin-luna-ui" {
                luna_ui_face(installed_tahoma(), scale)
            } else if id == "builtin-meridian-ui" {
                meridian_ui_face(installed_inter(), scale)
            } else {
                let data = read_asset(
                    folder.as_ref().ok_or("Missing private font directory")?,
                    id,
                    "ttf",
                    FONT_MAX,
                )?;
                font_glyphs(data, scale, false)
            }
        })
        .transpose()?;
    let mut icons: [Option<IconPixels>; 3] = [None, None, None];
    for (index, id) in selection.icons.iter().enumerate() {
        if let Some(id) = id {
            icons[index] = Some(if id == "builtin-luna" {
                luna_icon(index)
            } else {
                icon_png(&read_asset(
                    folder.as_ref().ok_or("Missing private icon directory")?,
                    id,
                    "png",
                    ICON_MAX,
                )?)?
            });
        }
    }
    Ok(LoadedArtwork { font, icons })
}

/// One axis-aligned rectangle of a procedural pictogram on its 48 x 48 grid:
/// `(x, y, w, h, [r, g, b, a])`. Later rectangles replace earlier ones.
type PictogramRect = (u32, u32, u32, u32, [u8; 4]);

/// Original 48px Luna-inspired pictograms as data. No image decoder,
/// external asset or Microsoft artwork is involved. The 1x bitmap and every
/// buffer scale are rasterized from the same rectangles.
const LUNA_PICTOGRAMS: [&[PictogramRect]; 3] = [
    // Applications: warm document folder with a blue file tab.
    &[
        (7, 39, 35, 3, [15, 40, 70, 100]),
        (12, 8, 24, 27, [25, 62, 125, 255]),
        (15, 11, 18, 20, [232, 245, 255, 255]),
        (17, 16, 14, 2, [62, 123, 190, 255]),
        (17, 21, 10, 2, [103, 155, 204, 255]),
        (6, 16, 20, 6, [164, 91, 23, 255]),
        (8, 14, 17, 6, [245, 188, 70, 255]),
        (5, 20, 38, 21, [174, 102, 26, 255]),
        (7, 22, 34, 15, [244, 183, 57, 255]),
        (9, 23, 30, 3, [255, 224, 128, 255]),
        (9, 36, 30, 2, [208, 136, 35, 255]),
    ],
    // Terminal: shaded CRT with an actual prompt glyph.
    &[
        (5, 8, 38, 29, [30, 47, 70, 255]),
        (7, 10, 34, 24, [145, 167, 186, 255]),
        (9, 12, 30, 19, [13, 43, 70, 255]),
        (10, 13, 28, 2, [27, 86, 114, 255]),
        (14, 19, 3, 3, [165, 241, 222, 255]),
        (17, 22, 3, 3, [165, 241, 222, 255]),
        (14, 25, 3, 3, [165, 241, 222, 255]),
        (22, 26, 10, 2, [165, 241, 222, 255]),
        (20, 37, 8, 4, [94, 116, 140, 255]),
        (13, 41, 22, 3, [43, 63, 88, 255]),
    ],
    // Lock: silver shackle and original brass body/keyhole.
    &[
        (14, 12, 5, 17, [64, 79, 94, 255]),
        (17, 7, 15, 5, [88, 106, 126, 255]),
        (29, 12, 5, 17, [64, 79, 94, 255]),
        (16, 13, 2, 12, [203, 220, 230, 255]),
        (19, 9, 11, 2, [203, 220, 230, 255]),
        (31, 13, 2, 12, [203, 220, 230, 255]),
        (9, 24, 30, 19, [119, 75, 23, 255]),
        (11, 25, 26, 16, [223, 166, 51, 255]),
        (12, 26, 24, 3, [255, 214, 115, 255]),
        (12, 39, 24, 2, [169, 106, 24, 255]),
        (22, 30, 5, 5, [69, 51, 31, 255]),
        (23, 34, 3, 5, [69, 51, 31, 255]),
    ],
];

/// Rasterize pictogram `kind` onto a `side` x `side` RGBA square (`side` =
/// 48 x scale). Edges are the same `ceil(v x scale)` the shell uses for every
/// rectangle, so adjacent rectangles tile without seams and each edge is a
/// whole pixel at any scale.
fn rasterize_pictogram(kind: usize, scale120: u32) -> (Vec<u8>, u32) {
    let side = crate::raster::scale_len(48, scale120);
    let mut pixels = vec![0_u8; (side * side * 4) as usize];
    let edge = |v: u32| crate::raster::scale_len(v.min(48), scale120).min(side);
    for &(x, y, w, h, color) in LUNA_PICTOGRAMS[kind.min(2)] {
        for row in edge(y)..edge(y + h) {
            for col in edge(x)..edge(x + w) {
                let at = ((row * side + col) * 4) as usize;
                pixels[at..at + 4].copy_from_slice(&color);
            }
        }
    }
    (pixels, side)
}

fn luna_icon(kind: usize) -> IconPixels {
    let kind = kind.min(2);
    IconPixels(
        rasterize_pictogram(kind, crate::raster::UNIT_SCALE).0,
        Some(kind),
    )
}

/// Composite a non-premultiplied source RGBA pixel into Wayland ARGB8888.
fn blend_pixel(canvas: &mut [u8], index: usize, r: u8, g: u8, b: u8, a: u8) {
    if a == 0 {
        return;
    }
    let old = u32::from_le_bytes(canvas[index..index + 4].try_into().expect("canvas pixel"));
    let prior = 255_u32 - u32::from(a);
    let premultiply = |new: u8, shift: u32| {
        (u32::from(new) * u32::from(a) + ((old >> shift) & 0xff) * prior) / 255
    };
    let blue = premultiply(b, 0);
    let green = premultiply(g, 8);
    let red = premultiply(r, 16);
    let alpha = u32::from(a) + (old >> 24) * prior / 255;
    canvas[index..index + 4]
        .copy_from_slice(&(alpha << 24 | red << 16 | green << 8 | blue).to_le_bytes());
}

/// Source-over a `side` x `side` straight-alpha RGBA square onto the
/// physical canvas at `(x, y)`, clipped to the buffer.
fn composite_square(
    canvas: &mut [u8],
    (width, rows): (u32, u32),
    (x, y): (u32, u32),
    pixels: &[u8],
    side: u32,
) {
    for row in 0..side {
        let Some(dst_y) = y.checked_add(row).filter(|dst| *dst < rows) else {
            continue;
        };
        for col in 0..side {
            let Some(dst_x) = x.checked_add(col).filter(|dst| *dst < width) else {
                continue;
            };
            let src = ((row * side + col) * 4) as usize;
            let dst = ((dst_y * width + dst_x) * 4) as usize;
            if dst + 4 > canvas.len() {
                continue;
            }
            blend_pixel(
                canvas,
                dst,
                pixels[src],
                pixels[src + 1],
                pixels[src + 2],
                pixels[src + 3],
            );
        }
    }
}

pub fn paint_icon(canvas: &mut [u8], canvas_width: u32, asset: &IconPixels, at_x: u32, at_y: u32) {
    // Native desktop icons can temporarily cross an output edge while a
    // pointer drag, hotplug or compositor resize is being resolved. The
    // texture must clip to the *actual* buffer, not panic the whole shell.
    // The canvas height is derived from the byte slice; callers cannot
    // accidentally pass an untrusted larger geometry here.
    if asset.0.len() != 48 * 48 * 4 {
        return;
    }
    let scale = crate::raster::paint_scale();
    if scale != crate::raster::UNIT_SCALE {
        // P0-1: the logical 48 px tile at the buffer scale. The canvas
        // height is still derived from the byte slice.
        let width = crate::raster::scale_len(canvas_width, scale);
        let rows = if width == 0 {
            0
        } else {
            (canvas.len() / 4 / width as usize) as u32
        };
        let rect = crate::raster::scaled_rect(at_x, at_y, 48, 48);
        if let Some(kind) = asset.1 {
            // P1-2: an original procedural pictogram is re-rasterized at
            // the physical size from its rectangles instead of resampling
            // the 48 px bitmap, so its edges stay whole pixels.
            let (pixels, side) = rasterize_pictogram(kind, scale);
            composite_square(canvas, (width, rows), (rect.0, rect.1), &pixels, side);
            return;
        }
        crate::raster::blit_rgba_px(canvas, (width, rows), rect, (48, 48), |x, y| {
            let at = ((y * 48 + x) * 4) as usize;
            [
                asset.0[at],
                asset.0[at + 1],
                asset.0[at + 2],
                asset.0[at + 3],
            ]
        });
        return;
    }
    let stride = canvas_width as usize;
    if stride == 0 {
        return;
    }
    let rows = canvas.len() / 4 / stride;
    for row in 0..48_usize {
        let Some(dst_y) = (at_y as usize).checked_add(row) else {
            continue;
        };
        if dst_y >= rows {
            continue;
        }
        for col in 0..48_usize {
            let Some(dst_x) = (at_x as usize).checked_add(col) else {
                continue;
            };
            if dst_x >= stride {
                continue;
            }
            let src = (row * 48 + col) * 4;
            let dst = (dst_y * stride + dst_x) * 4;
            blend_pixel(
                canvas,
                dst,
                asset.0[src],
                asset.0[src + 1],
                asset.0[src + 2],
                asset.0[src + 3],
            );
        }
    }
}

impl FontSprites {
    /// A proportional, shaped face at an exact pixel size (LX4 Start menu
    /// painted at output resolution). Nothing is pre-rasterized: glyphs are
    /// cached lazily and bounded like any dynamic glyph.
    pub fn proportional(data: Vec<u8>, px: f32) -> Result<FontSprites, Box<dyn Error>> {
        let font = fontdue::Font::from_bytes(data.as_slice(), fontdue::FontSettings::default())?;
        Ok(Self::with_parts(Arc::new(font), Arc::new(data), px))
    }

    /// The same parsed face (shared, not re-parsed) at another pixel size.
    pub fn resized(&self, px: f32) -> FontSprites {
        let mut face = Self::with_parts(Arc::clone(&self.font), Arc::clone(&self.source), px);
        face.tahoma = self.tahoma;
        face
    }

    /// P2-1 (O-5): true when this face is the installed Wine Tahoma.
    pub fn is_tahoma(&self) -> bool {
        self.tahoma
    }

    pub fn is_proportional(&self) -> bool {
        self.proportional
    }

    #[cfg(test)]
    pub fn shares_source(&self, other: &FontSprites) -> bool {
        Arc::ptr_eq(&self.source, &other.source)
    }

    #[cfg(test)]
    pub fn pixel_size(&self) -> f32 {
        self.size
    }

    fn with_parts(font: Arc<fontdue::Font>, source: Arc<Vec<u8>>, px: f32) -> FontSprites {
        let px = px.clamp(6.0, MAX_FACE_PX);
        // Only the visible '?' replacement is warmed up front.
        let mut glyphs = HashMap::new();
        if font.lookup_glyph_index('?') != 0 {
            let (metrics, pixels) = font.rasterize('?', px);
            glyphs.insert(
                (FontFace::Primary, '?'),
                Glyph {
                    width: metrics.width as u32,
                    height: metrics.height as u32,
                    xmin: metrics.xmin,
                    ymin: metrics.ymin,
                    advance: metrics.advance_width,
                    pixels,
                },
            );
        }
        FontSprites {
            font,
            source,
            fallback: None,
            cache: Mutex::new(GlyphCache {
                glyphs,
                dynamic: VecDeque::new(),
                shaped: HashMap::new(),
                shaped_dynamic: VecDeque::new(),
                layouts: HashMap::new(),
                layout_order: VecDeque::new(),
            }),
            cell: px.ceil() as u32,
            size: px,
            proportional: true,
            system_fallback: true,
            scaled: Mutex::new(None),
            tahoma: false,
        }
    }

    /// Bounded glyph mask size: `base` px at the historical sizes, growing
    /// with a face rasterized for a larger buffer scale.
    fn glyph_limit(&self, base: usize) -> usize {
        if self.size <= 28.0 {
            return base;
        }
        (base as f32 * self.size / 28.0).ceil() as usize
    }

    /// This face for a surface painted at `scale120` (P0-1). The parsed font
    /// is shared; only a second, bounded glyph cache is created.
    pub(crate) fn at_scale(&self, scale120: u32) -> Arc<FontSprites> {
        let mut slot = self.scaled.lock().unwrap_or_else(|p| p.into_inner());
        if let Some((cached, face)) = slot.as_ref() {
            if *cached == scale120 {
                return Arc::clone(face);
            }
        }
        let factor = scale120 as f32 / crate::raster::UNIT_SCALE as f32;
        let size = (self.size * factor).clamp(1.0, MAX_FACE_PX * 2.0);
        let mut glyphs = HashMap::new();
        for face in [FontFace::Primary, FontFace::Fallback] {
            let font = self.font_for(face);
            if font.lookup_glyph_index('?') != 0 {
                let (metrics, pixels) = font.rasterize('?', size);
                glyphs.insert(
                    (face, '?'),
                    Glyph {
                        width: metrics.width as u32,
                        height: metrics.height as u32,
                        xmin: metrics.xmin,
                        ymin: metrics.ymin,
                        advance: metrics.advance_width,
                        pixels,
                    },
                );
            }
        }
        let face = Arc::new(FontSprites {
            font: Arc::clone(&self.font),
            source: Arc::clone(&self.source),
            fallback: self.fallback,
            cache: Mutex::new(GlyphCache {
                glyphs,
                dynamic: VecDeque::new(),
                shaped: HashMap::new(),
                shaped_dynamic: VecDeque::new(),
                layouts: HashMap::new(),
                layout_order: VecDeque::new(),
            }),
            cell: crate::raster::scale_len(self.cell, scale120),
            size,
            proportional: self.proportional,
            system_fallback: self.system_fallback,
            scaled: Mutex::new(None),
            tahoma: self.tahoma,
        });
        *slot = Some((scale120, Arc::clone(&face)));
        face
    }

    fn font_for(&self, face: FontFace) -> &fontdue::Font {
        match face {
            FontFace::Primary => &self.font,
            FontFace::Fallback => self.fallback.unwrap_or(&self.font),
            // System faces exist only in shaped layouts and are rasterized
            // from their own outlines (`paint_shaped`); no per-letter path
            // (unshaped measure/draw) ever selects one.
            FontFace::System(_) => &self.font,
        }
    }

    /// `select_face` plus the trusted system fallback. Only consulted for
    /// clusters the bundled faces lack AND whose script has a candidate group,
    /// so Latin/Greek/Cyrillic/emoji never load a system font.
    fn select_shaped_face(&self, cluster: &str) -> Option<FontFace> {
        self.select_face(cluster).or_else(|| {
            self.system_fallback
                .then(|| crate::system_fallback::select(cluster))
                .flatten()
                .map(FontFace::System)
        })
    }

    /// Logical-order runs of one face each (adjacent clusters merged); a
    /// cluster no face covers becomes one visible `?` in the best face. Each
    /// run lists `(byte offset in the run string, grapheme index in text)`
    /// for every grapheme it contains.
    fn segment_clusters(&self, text: &str) -> Vec<FaceSegment> {
        use unicode_segmentation::UnicodeSegmentation;
        let mut segments: Vec<FaceSegment> = Vec::new();
        for (index, cluster) in text.graphemes(true).enumerate() {
            let index = u32::try_from(index).unwrap_or(u32::MAX);
            let (face, chars) = match self.select_shaped_face(cluster) {
                Some(face) => (face, cluster),
                None => {
                    // Missing entire grapheme: render one explicit fallback
                    // glyph, not broken codepoints or detached joiners.
                    let fallback = self.select_face("?").unwrap_or(FontFace::Primary);
                    (fallback, "?")
                }
            };
            if let Some(last) = segments.last_mut() {
                if last.0 == face {
                    last.2.push((last.1.len(), index));
                    last.1.push_str(chars);
                    continue;
                }
            }
            segments.push((face, chars.to_owned(), vec![(0, index)]));
        }
        segments
    }

    fn select_face(&self, cluster: &str) -> Option<FontFace> {
        // Choose ONE face for an entire extended grapheme cluster. Mixing
        // fonts inside a combining sequence could paint separated marks or
        // produce inconsistencies between hit boxes, measurement and raster.
        let supported = |font: &fontdue::Font| {
            cluster
                .chars()
                .all(|letter| letter.is_control() || font.lookup_glyph_index(letter) != 0)
        };
        if supported(&self.font) {
            Some(FontFace::Primary)
        } else if self.fallback.is_some_and(supported) {
            Some(FontFace::Fallback)
        } else {
            None
        }
    }

    fn resolved_letters<'a>(&'a self, text: &'a str) -> impl Iterator<Item = GlyphKey> + 'a {
        use unicode_segmentation::UnicodeSegmentation;
        // Missing clusters map to one readable replacement. Both font
        // selection and replacement are shared by measurement and painting.
        text.graphemes(true).flat_map(move |cluster| {
            let face = self.select_face(cluster);
            let replacement_face = if self.font.lookup_glyph_index('?') != 0 {
                FontFace::Primary
            } else if self
                .fallback
                .is_some_and(|font| font.lookup_glyph_index('?') != 0)
            {
                FontFace::Fallback
            } else {
                FontFace::Primary
            };
            std::iter::once(face.is_none().then_some((replacement_face, '?')))
                .flatten()
                .chain(
                    cluster
                        .chars()
                        .filter(move |letter| face.is_some() && !letter.is_control())
                        .map(move |letter| (face.unwrap_or(FontFace::Primary), letter)),
                )
        })
    }

    #[cfg(test)]
    fn displayed_letters<'a>(&'a self, text: &'a str) -> impl Iterator<Item = char> + 'a {
        self.resolved_letters(text).map(|(_, letter)| letter)
    }

    fn shape_face(
        &self,
        face: FontFace,
        text: &str,
        rtl: bool,
    ) -> Option<Vec<crate::native_shaping::ShapedGlyph>> {
        match face {
            FontFace::System(slot) => crate::native_shaping::shape_with_face(
                &crate::system_fallback::font(slot)?.face,
                self.size,
                text,
                rtl,
            ),
            _ => crate::native_shaping::shape_segment(self.font_source(face), self.size, text, rtl),
        }
    }

    /// Exclusive upper bound of valid glyph IDs and the `?` glyph for `face`.
    fn glyph_limits(&self, face: FontFace) -> (u16, u16) {
        match face {
            FontFace::System(slot) => crate::system_fallback::font(slot)
                .map_or((0, 0), |s| (s.glyph_count(), s.glyph_index('?'))),
            _ => {
                let font = self.font_for(face);
                (font.glyph_count(), font.lookup_glyph_index('?'))
            }
        }
    }

    fn font_source(&self, face: FontFace) -> &[u8] {
        match face {
            FontFace::Primary => &self.source,
            FontFace::Fallback => {
                include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf")
            }
            // Shaped through the cached parsed face, see `shape_face`.
            FontFace::System(_) => &self.source,
        }
    }

    /// A source-locked, bounded OpenType layout: preserve the old zero-work
    /// ASCII fast path and bitmap profiles, but shape non-ASCII native text
    /// by logical script/direction runs *before* glyph rasterization.
    #[cfg(test)]
    fn shape_layout(&self, text: &str) -> Option<Vec<PositionedGlyph>> {
        self.shape_layout_dir(text, BaseDirection::Auto)
    }

    fn shape_layout_dir(&self, text: &str, base: BaseDirection) -> Option<Vec<PositionedGlyph>> {
        use unicode_segmentation::UnicodeSegmentation;
        if !self.proportional
            || text.is_ascii()
            || text.len() > 2048
            || text.contains('\n')
            || text.contains('\r')
        {
            return None;
        }
        // Auto and the direction it resolves to lay out identically.
        let base = base.resolve(text);
        let key = (base, text.to_owned());
        {
            let guard = self.cache.lock().unwrap_or_else(|p| p.into_inner());
            if let Some(cached) = guard.layouts.get(&key) {
                return Some(cached.clone());
            }
        }
        let level = if base == BaseDirection::Rtl {
            unicode_bidi::Level::rtl()
        } else {
            unicode_bidi::Level::ltr()
        };
        let info = unicode_bidi::BidiInfo::new(text, Some(level));
        let para = (info.paragraphs.len() == 1).then(|| &info.paragraphs[0])?;
        let (levels, visual_runs) = info.visual_runs(para, para.range.clone());
        // Byte offset of every grapheme start: maps shaped clusters back to
        // the logical grapheme that the editor caret and hit tests address.
        let starts: Vec<usize> = text.grapheme_indices(true).map(|(at, _)| at).collect();
        let mut glyphs = Vec::new();
        for run in visual_runs {
            if !text.is_char_boundary(run.start) || !text.is_char_boundary(run.end) {
                return None;
            }
            let rtl = levels.get(run.start).is_some_and(|l| l.is_rtl());
            let first = u32::try_from(starts.partition_point(|&at| at < run.start)).ok()?;
            let mut segments = self.segment_clusters(&text[run]);
            if rtl {
                segments.reverse();
            }
            for (face, segment, graphemes) in segments {
                let shaped = self.shape_face(face, &segment, rtl)?;
                let (glyph_count, question) = self.glyph_limits(face);
                for g in shaped {
                    // A metrics index must never exceed the face's glyph count.
                    let id = if g.id == 0 || g.id >= glyph_count {
                        question
                    } else {
                        g.id
                    };
                    let local = graphemes
                        .partition_point(|&(offset, _)| offset <= g.cluster as usize)
                        .saturating_sub(1);
                    let grapheme = first + graphemes.get(local).map_or(0, |&(_, index)| index);
                    glyphs.push(PositionedGlyph {
                        face,
                        index: id,
                        grapheme,
                        advance: g.advance,
                        x_offset: g.x_offset,
                        y_offset: g.y_offset,
                    });
                    if glyphs.len() > 1024 {
                        return None;
                    }
                }
            }
        }
        let mut guard = self.cache.lock().unwrap_or_else(|p| p.into_inner());
        guard.insert_layout(key, glyphs.clone());
        Some(glyphs)
    }

    /// Per-grapheme advances, in logical order, of the shaped layout that
    /// `draw_dir` paints. A ligature spanning several graphemes (lam-alef)
    /// shares its advance evenly between them, so every grapheme keeps a
    /// distinct caret position inside the ligature.
    fn shaped_grapheme_advances(&self, text: &str, base: BaseDirection) -> Option<Vec<f32>> {
        use unicode_segmentation::UnicodeSegmentation;
        let layout = self.shape_layout_dir(text, base)?;
        let count = text.graphemes(true).count();
        let mut advances = vec![0.0_f32; count];
        let mut has_glyph = vec![false; count];
        for glyph in &layout {
            let index = glyph.grapheme as usize;
            if index < count {
                advances[index] += glyph.advance.max(0.0);
                has_glyph[index] = true;
            }
        }
        let mut index = 0;
        while index < count {
            let mut end = index + 1;
            while end < count && !has_glyph[end] {
                end += 1;
            }
            if has_glyph[index] && end - index > 1 {
                let share = advances[index] / (end - index) as f32;
                advances[index..end]
                    .iter_mut()
                    .for_each(|value| *value = share);
            }
            index = end;
        }
        Some(advances)
    }

    /// The painted geometry of `text` in paragraph direction `base`: the same
    /// shaped (or per-letter) advances that `draw_dir` uses, so alignment,
    /// carets, hit tests and selections match the glyphs on screen.
    pub(crate) fn line_layout(&self, text: &str, base: BaseDirection) -> LineLayout {
        if let Some(advances) = self.shaped_grapheme_advances(text, base) {
            return LineLayout::from_advances(text, base, &advances);
        }
        LineLayout::from_visual_measure(text, base, |visual| self.measure_visual_text(visual))
    }

    #[allow(clippy::too_many_arguments)]
    fn paint_shaped(
        &self,
        canvas: &mut [u8],
        width: u32,
        height: u32,
        x: u32,
        y: u32,
        color: u32,
        bold: bool,
        layout: &[PositionedGlyph],
    ) {
        let mut cache = self.cache.lock().unwrap_or_else(|p| p.into_inner());
        let mut pen = x as f32;
        for item in layout {
            let key = (item.face, item.index);
            if !cache.shaped.contains_key(&key) {
                if let FontFace::System(slot) = item.face {
                    let raster = crate::system_fallback::font(slot).and_then(|system| {
                        crate::system_fallback::rasterize(system, item.index, self.size, 48)
                    });
                    if let Some(raster) = raster {
                        cache.insert_shaped(
                            key,
                            Glyph {
                                width: raster.width,
                                height: raster.height,
                                xmin: raster.xmin,
                                ymin: raster.ymin,
                                advance: item.advance,
                                pixels: raster.pixels,
                            },
                        );
                    }
                } else {
                    let font = self.font_for(item.face);
                    let bounds = font.metrics_indexed(item.index, self.size);
                    let limit = self.glyph_limit(48);
                    if bounds.width <= limit && bounds.height <= limit {
                        let (metrics, pixels) = font.rasterize_indexed(item.index, self.size);
                        cache.insert_shaped(
                            key,
                            Glyph {
                                width: metrics.width as u32,
                                height: metrics.height as u32,
                                xmin: metrics.xmin,
                                ymin: metrics.ymin,
                                advance: metrics.advance_width,
                                pixels,
                            },
                        );
                    }
                }
            }
            if let Some(glyph) = cache.shaped.get(&key) {
                let left = ((pen + item.x_offset).round() as i32).saturating_add(glyph.xmin);
                let top = (y as i32)
                    .saturating_add(self.size.ceil() as i32)
                    .saturating_sub(glyph.ymin)
                    .saturating_sub(glyph.height as i32)
                    .saturating_sub(item.y_offset.round() as i32);
                for row in 0..glyph.height {
                    for col in 0..glyph.width {
                        let dx = left.saturating_add(col as i32);
                        let dy = top.saturating_add(row as i32);
                        if dx < 0 || dy < 0 || dx >= width as i32 || dy >= height as i32 {
                            continue;
                        }
                        let dx = dx as u32;
                        let dy = dy as u32;
                        let opacity = glyph.pixels[(row * glyph.width + col) as usize];
                        let alpha = (u32::from(opacity) * ((color >> 24) & 0xff) / 255) as u8;
                        let offset = ((dy * width + dx) * 4) as usize;
                        if offset + 4 <= canvas.len() {
                            blend_pixel(
                                canvas,
                                offset,
                                (color >> 16) as u8,
                                (color >> 8) as u8,
                                color as u8,
                                alpha,
                            );
                        }
                        if bold && dx + 1 < width && opacity > 0 {
                            let next = ((dy * width + dx + 1) * 4) as usize;
                            if next + 4 <= canvas.len() {
                                blend_pixel(
                                    canvas,
                                    next,
                                    (color >> 16) as u8,
                                    (color >> 8) as u8,
                                    color as u8,
                                    alpha,
                                );
                            }
                        }
                    }
                }
            }
            pen += item.advance.max(0.0);
        }
    }

    fn proportional_advance_visual(&self, visual: &str) -> f32 {
        if self.system_fallback && !visual.is_ascii() {
            if let Some(width) = self.advance_with_system_runs(visual) {
                return width;
            }
        }
        self.plain_advance_visual(visual)
    }

    /// Already-reordered (painted order) text whose clusters include system
    /// fallback runs: sum shaped advances for those runs and the exact
    /// per-letter model for the rest. `None` when no cluster needs a system
    /// face, so every existing label keeps its previous measurement.
    fn advance_with_system_runs(&self, visual: &str) -> Option<f32> {
        use unicode_segmentation::UnicodeSegmentation;
        let mut runs: Vec<(Option<FontFace>, String)> = Vec::new();
        let mut any_system = false;
        for cluster in visual.graphemes(true) {
            let face = match self.select_face(cluster) {
                Some(_) => None,
                None => self.select_shaped_face(cluster),
            };
            any_system |= face.is_some();
            match runs.last_mut() {
                Some(last) if last.0 == face => last.1.push_str(cluster),
                _ => runs.push((face, cluster.to_owned())),
            }
        }
        if !any_system {
            return None;
        }
        let mut width = 0.0_f32;
        for (face, run) in runs {
            let Some(face) = face else {
                width += self.plain_advance_visual(&run);
                continue;
            };
            // A visual RTL run is stored reversed; restore logical order so
            // contextual forms shape identically to the painted layout.
            let rtl = run.chars().any(|letter| {
                matches!(
                    unicode_bidi::bidi_class(letter),
                    unicode_bidi::BidiClass::R | unicode_bidi::BidiClass::AL
                )
            });
            let logical: String = if rtl {
                run.graphemes(true).rev().collect()
            } else {
                run
            };
            let shaped = self.shape_face(face, &logical, rtl)?;
            width += shaped.iter().map(|g| g.advance.max(0.0)).sum::<f32>();
        }
        Some(width)
    }

    fn plain_advance_visual(&self, visual: &str) -> f32 {
        // Width and rasterization must consume the same already-reordered
        // clusters, including cross-cluster kerning in the selected face.
        let mut width = 0.0_f32;
        let mut previous: Option<GlyphKey> = None;
        for (face, letter) in self.resolved_letters(visual) {
            let font = self.font_for(face);
            if let Some((left_face, left)) = previous {
                if left_face == face {
                    width += font.horizontal_kern(left, letter, self.size).unwrap_or(0.0);
                }
            }
            width += font.metrics(letter, self.size).advance_width.max(0.0);
            previous = Some((face, letter));
        }
        width.max(0.0)
    }

    /// Longest complete grapheme prefix whose actual proportional advance
    /// *with* a trailing ellipsis fits, including cross-cluster kerning
    /// only when both glyphs are from the same selected face.
    pub fn fitting_prefix_end(&self, label: &str, available: u32, suffix: char) -> usize {
        use unicode_segmentation::UnicodeSegmentation;

        if self.proportional && !label.is_ascii() {
            // Bidi runs can reorder when the ellipsis is added. For bounded
            // native labels test the complete painted candidate rather than
            // accumulating logical-order kerning pairs and overshooting.
            // Only RTL labels enter this branch; ordinary LTR fitting stays
            // on the existing linear, allocation-free path.
            let mut prefix = String::new();
            let mut best_end = 0_usize;
            for (offset, cluster) in label.grapheme_indices(true).take(512) {
                prefix.push_str(cluster);
                let mut candidate = prefix.clone();
                candidate.push(suffix);
                if self.measure_text(&candidate) <= available {
                    best_end = offset + cluster.len();
                }
            }
            return best_end;
        }

        if !self.proportional {
            let budget = available.saturating_sub(self.cell);
            let mut length = 0_usize;
            let mut cells = 0_u32;
            for (offset, cluster) in label.grapheme_indices(true) {
                cells = cells.saturating_add(
                    u32::try_from(self.resolved_letters(cluster).count()).unwrap_or(u32::MAX),
                );
                if cells.saturating_mul(self.cell) > budget {
                    break;
                }
                length = offset + cluster.len();
            }
            return length;
        }

        let mut buffer = [0_u8; 4];
        let suffix_text = suffix.encode_utf8(&mut buffer);
        let (suffix_face, suffix_letter) = self
            .resolved_letters(suffix_text)
            .next()
            .unwrap_or((FontFace::Primary, '?'));
        let suffix_font = self.font_for(suffix_face);
        let suffix_advance = suffix_font
            .metrics(suffix_letter, self.size)
            .advance_width
            .max(0.0);
        let mut width = 0.0_f32;
        let mut previous: Option<GlyphKey> = None;
        let mut best_end = 0_usize;
        for (offset, cluster) in label.grapheme_indices(true) {
            for (face, letter) in self.resolved_letters(cluster) {
                let font = self.font_for(face);
                if let Some((left_face, left)) = previous {
                    if left_face == face {
                        width += font.horizontal_kern(left, letter, self.size).unwrap_or(0.0);
                    }
                }
                width += font.metrics(letter, self.size).advance_width.max(0.0);
                previous = Some((face, letter));
            }
            let suffix_kern = previous
                .and_then(|(face, left)| {
                    (face == suffix_face).then(|| {
                        suffix_font
                            .horizontal_kern(left, suffix_letter, self.size)
                            .unwrap_or(0.0)
                    })
                })
                .unwrap_or(0.0);
            if (width + suffix_kern + suffix_advance).max(0.0).ceil() as u32 <= available {
                best_end = offset + cluster.len();
            }
        }
        best_end
    }

    /// Measure text in *painted* order without applying Unicode BiDi twice.
    /// The editor uses this for visual prefix caret advances only.
    pub fn measure_visual_text(&self, visual: &str) -> u32 {
        if !self.proportional {
            return u32::try_from(self.resolved_letters(visual).count())
                .unwrap_or(u32::MAX)
                .saturating_mul(self.cell);
        }
        self.proportional_advance_visual(visual).ceil() as u32
    }

    pub fn measure_text(&self, text: &str) -> u32 {
        self.measure_text_dir(text, BaseDirection::Auto)
    }

    pub(crate) fn measure_text_dir(&self, text: &str, base: BaseDirection) -> u32 {
        if let Some(layout) = self.shape_layout_dir(text, base) {
            return layout
                .iter()
                .map(|g| g.advance.max(0.0))
                .sum::<f32>()
                .ceil() as u32;
        }
        let visual = crate::bidi_layout::visual_order_dir(text, base);
        self.measure_visual_text(&visual)
    }

    pub fn draw(
        &self,
        canvas: &mut [u8],
        width: u32,
        height: u32,
        x: u32,
        y: u32,
        text: &str,
        color: u32,
        bold: bool,
    ) {
        self.draw_dir(
            canvas,
            width,
            height,
            x,
            y,
            text,
            BaseDirection::Auto,
            color,
            bold,
        );
    }

    pub(crate) fn size_px(&self) -> u32 {
        self.size.ceil() as u32
    }

    /// Measure `text` at an arbitrary logical pixel size using vector glyphs.
    pub(crate) fn measure_sized(&self, px: f32, text: &str) -> u32 {
        if text.is_empty() || px <= 0.0 {
            return 0;
        }
        let mut width = 0.0_f32;
        let mut previous: Option<(FontFace, char)> = None;
        for ch in text.chars().filter(|c| !c.is_control()) {
            let face = if self.font.lookup_glyph_index(ch) != 0 {
                FontFace::Primary
            } else if self.fallback.is_some_and(|f| f.lookup_glyph_index(ch) != 0) {
                FontFace::Fallback
            } else {
                FontFace::Primary
            };
            let font = self.font_for(face);
            if let Some((prev_face, prev_ch)) = previous {
                if prev_face == face {
                    width += font.horizontal_kern(prev_ch, ch, px).unwrap_or(0.0);
                }
            }
            width += font.metrics(ch, px).advance_width.max(0.0);
            previous = Some((face, ch));
        }
        width.ceil() as u32
    }

    /// Rasterize `text` directly at logical pixel size `px` (scaled cleanly by
    /// the current `raster::paint_scale()`) so large clocks/headings stay crisp
    /// instead of integer-zoomed pixel blocks.
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn draw_sized(
        &self,
        canvas: &mut [u8],
        width: u32,
        height: u32,
        x: u32,
        y: u32,
        px: f32,
        text: &str,
        color: u32,
    ) {
        if text.is_empty() || px <= 0.0 {
            return;
        }
        let scale = crate::raster::paint_scale();
        if scale != crate::raster::UNIT_SCALE {
            let s = |v: u32| crate::raster::scale_len(v, scale);
            let phys_px = px * scale as f32 / crate::raster::UNIT_SCALE as f32;
            crate::raster::with_paint_scale(crate::raster::UNIT_SCALE, || {
                self.draw_sized(canvas, s(width), s(height), s(x), s(y), phys_px, text, color);
            });
            return;
        }
        let ascent = self
            .font
            .horizontal_line_metrics(px)
            .map(|m| m.ascent)
            .unwrap_or(px * 0.8);
        let baseline = y as f32 + ascent;
        let a_src = ((color >> 24) & 0xff) as u32;
        let r = (color >> 16) as u8;
        let g = (color >> 8) as u8;
        let b = color as u8;
        let mut cursor = x as f32;
        let mut previous: Option<(FontFace, char)> = None;
        for ch in text.chars().filter(|c| !c.is_control()) {
            let face = if self.font.lookup_glyph_index(ch) != 0 {
                FontFace::Primary
            } else if self.fallback.is_some_and(|f| f.lookup_glyph_index(ch) != 0) {
                FontFace::Fallback
            } else {
                FontFace::Primary
            };
            let font = self.font_for(face);
            if let Some((prev_face, prev_ch)) = previous {
                if prev_face == face {
                    cursor += font.horizontal_kern(prev_ch, ch, px).unwrap_or(0.0);
                }
            }
            let (metrics, pixels) = font.rasterize(ch, px);
            let left = cursor.round() as i32 + metrics.xmin;
            let top = baseline.round() as i32 - metrics.ymin - metrics.height as i32;
            for row in 0..metrics.height {
                let dy = top + row as i32;
                if dy < 0 || dy >= height as i32 {
                    continue;
                }
                for col in 0..metrics.width {
                    let dx = left + col as i32;
                    if dx < 0 || dx >= width as i32 {
                        continue;
                    }
                    let cov = u32::from(pixels[row * metrics.width + col]);
                    let alpha = (cov * a_src + 127) / 255;
                    if alpha > 0 {
                        blend_pixel(
                            canvas,
                            ((dy as u32 * width + dx as u32) * 4) as usize,
                            r,
                            g,
                            b,
                            alpha as u8,
                        );
                    }
                }
            }
            cursor += metrics.advance_width.max(0.0);
            previous = Some((face, ch));
        }
    }

    /// Paint one line in paragraph direction `base` (UAX #9 P2/P3 for
    /// `Auto`). Uses exactly the glyph run order of [`Self::line_layout`].
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn draw_dir(
        &self,
        canvas: &mut [u8],
        width: u32,
        height: u32,
        x: u32,
        y: u32,
        text: &str,
        base: BaseDirection,
        color: u32,
        bold: bool,
    ) {
        let scale = crate::raster::paint_scale();
        if scale != crate::raster::UNIT_SCALE {
            // P0-1: logical position, glyphs rasterized at the buffer scale.
            let face = self.at_scale(scale);
            let s = |v: u32| crate::raster::scale_len(v, scale);
            let (width, height, x, y) = (s(width), s(height), s(x), s(y));
            crate::raster::with_paint_scale(crate::raster::UNIT_SCALE, || {
                face.draw_dir(canvas, width, height, x, y, text, base, color, bold);
                // Synthetic bold widens by one LOGICAL pixel at >= 1.5x.
                if bold && scale >= 180 {
                    let x = x.saturating_add(1);
                    face.draw_dir(canvas, width, height, x, y, text, base, color, bold);
                }
            });
            return;
        }
        if let Some(layout) = self.shape_layout_dir(text, base) {
            self.paint_shaped(canvas, width, height, x, y, color, bold, &layout);
            return;
        }
        let visual = crate::bidi_layout::visual_order_dir(text, base);
        let mut cache = self
            .cache
            .lock()
            .unwrap_or_else(|poison| poison.into_inner());
        let mut cursor = x as f32;
        let mut previous: Option<GlyphKey> = None;
        for (offset, (face, letter)) in self.resolved_letters(&visual).enumerate() {
            let font = self.font_for(face);
            if self.proportional {
                if let Some((left_face, left)) = previous {
                    if left_face == face {
                        cursor += font.horizontal_kern(left, letter, self.size).unwrap_or(0.0);
                    }
                }
            }
            let origin_x = if self.proportional {
                cursor.max(0.0) as u32
            } else {
                x.saturating_add((offset as u32).saturating_mul(self.cell))
            };
            if origin_x >= width {
                break;
            }
            let key = (face, letter);
            if !cache.glyphs.contains_key(&key) && font.lookup_glyph_index(letter) != 0 {
                let bounds = font.metrics(letter, self.size);
                let limit = self.glyph_limit(32);
                if bounds.width <= limit && bounds.height <= limit {
                    let (metrics, pixels) = font.rasterize(letter, self.size);
                    cache.insert_dynamic(
                        key,
                        Glyph {
                            width: metrics.width as u32,
                            height: metrics.height as u32,
                            xmin: metrics.xmin,
                            ymin: metrics.ymin,
                            advance: metrics.advance_width,
                            pixels,
                        },
                    );
                }
            }
            let Some(glyph) = cache
                .glyphs
                .get(&key)
                .or_else(|| cache.glyphs.get(&(FontFace::Primary, '?')))
                .or_else(|| cache.glyphs.get(&(FontFace::Fallback, '?')))
            else {
                continue;
            };
            let (left, top, draw_width, draw_height) = if self.proportional {
                (
                    cursor.round() as i32 + glyph.xmin,
                    y as i32 + self.size.ceil() as i32 - glyph.ymin - glyph.height as i32,
                    glyph.width,
                    glyph.height,
                )
            } else {
                (
                    origin_x.saturating_add(self.cell.saturating_sub(glyph.width) / 2) as i32,
                    y.saturating_add(self.cell.saturating_sub(glyph.height) / 2) as i32,
                    glyph.width.min(self.cell),
                    glyph.height.min(self.cell),
                )
            };
            for row in 0..draw_height {
                for col in 0..draw_width {
                    let dx = left + col as i32;
                    let dy = top + row as i32;
                    if dx < 0 || dy < 0 || dx >= width as i32 || dy >= height as i32 {
                        continue;
                    }
                    let dx = dx as u32;
                    let dy = dy as u32;
                    let opacity = glyph.pixels[(row * glyph.width + col) as usize];
                    let a = ((color >> 24) & 0xff) as u8;
                    blend_pixel(
                        canvas,
                        ((dy * width + dx) * 4) as usize,
                        (color >> 16) as u8,
                        (color >> 8) as u8,
                        color as u8,
                        (u32::from(opacity) * u32::from(a) / 255) as u8,
                    );
                    if bold && dx + 1 < width && opacity > 0 {
                        blend_pixel(
                            canvas,
                            ((dy * width + dx + 1) * 4) as usize,
                            (color >> 16) as u8,
                            (color >> 8) as u8,
                            color as u8,
                            (u32::from(opacity) * u32::from(a) / 255) as u8,
                        );
                    }
                }
            }
            if self.proportional {
                cursor += glyph.advance.max(0.0);
            }
            previous = Some(key);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn open_type_shaping_uses_real_glyph_indices_for_non_ascii_labels() {
        let bytes = fs::read("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
            .expect("native CI installs DejaVu Sans font");
        let font = font_glyphs(bytes, 1, true).unwrap();
        assert!(
            font.shape_layout("AVATAR").is_none(),
            "keep ASCII screenshot parity"
        );
        let logical = "سلام";
        let layout = font.shape_layout(logical).expect("Arabic OpenType layout");
        assert!(layout.iter().all(|g| g.index > 0 && g.advance.is_finite()));
        let direct: Vec<u16> = logical
            .chars()
            .map(|ch| font.font.lookup_glyph_index(ch))
            .collect();
        let shaped: Vec<u16> = layout.iter().map(|g| g.index).collect();
        assert_ne!(shaped, direct, "Arabic contextual forms require GSUB");
        assert!(font.measure_text(logical) > 0);
        let mut canvas = vec![0; 240 * 32 * 4];
        font.draw(&mut canvas, 240, 32, 2, 1, logical, 0xff00_0000, false);
        assert!(canvas.iter().any(|&v| v != 0));
    }

    #[test]
    fn cjk_font_coverage_is_never_misrepresented_as_successful_shaping() {
        // Liberation Sans does not necessarily contain every CJK glyph;
        // no missing glyph may disappear or turn into an empty zero-width
        // span. Real coverage still requires a suitable installed font.
        let font = font_glyphs(
            include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
            1,
            true,
        )
        .unwrap();
        for label in ["日本語", "中文", "한국어", "किताब", "שלום"] {
            let layout = font.shape_layout(label).expect("safe Unicode layout");
            assert!(!layout.is_empty(), "missing glyph must be visibly replaced");
            assert!(layout.iter().all(|g| g.advance.is_finite()
                && g.x_offset.is_finite()
                && g.y_offset.is_finite()));
            assert!(font.measure_text(label) > 0);
            let mut pixels = vec![0_u8; 192 * 32 * 4];
            font.draw(&mut pixels, 192, 32, 0, 0, label, 0xfffd_fdff, false);
            assert!(
                pixels.iter().any(|&value| value != 0),
                "missing CJK glyph is not equivalent to font support"
            );
        }
    }

    /// Caret x position for every logical grapheme boundary, obtained from the
    /// real Run/Rename editor state (`input_view_bidi`) with the same measure
    /// callbacks the native dialog passes (`measure_text`/`measure_visual_text`).
    fn editor_caret_edges(font: &FontSprites, label: &str) -> Vec<u32> {
        use unicode_segmentation::UnicodeSegmentation;
        let mut state = crate::luna_dialog::State::new(crate::luna_dialog::Kind::Run);
        assert!(state.commit_text(label));
        (0..=label.graphemes(true).count())
            .map(|cursor| {
                state.cursor = cursor;
                let (display, x) = state.input_view_bidi(
                    400,
                    |text| font.measure_text(text),
                    |text, base| font.line_layout(text, base),
                );
                assert_eq!(display, label, "no clipping at 400px");
                x
            })
            .collect()
    }

    /// Leftmost/rightmost columns containing ink when `label` is drawn at x=0.
    fn ink_columns(font: &FontSprites, label: &str, width: u32) -> Option<(u32, u32)> {
        let mut canvas = vec![0_u8; (width * 32 * 4) as usize];
        font.draw(&mut canvas, width, 32, 0, 2, label, 0xffff_ffff, false);
        let columns: Vec<u32> = (0..width)
            .filter(|&x| (0..32).any(|y| canvas[((y * width + x) * 4 + 3) as usize] != 0))
            .collect();
        Some((*columns.first()?, *columns.last()?))
    }

    #[test]
    fn installed_devanagari_font_shapes_and_places_graphemebounded_carets() {
        use unicode_segmentation::UnicodeSegmentation;
        let bytes = crate::native_shaping::script_fonts::require(
            crate::native_shaping::script_fonts::DEVANAGARI,
            "हिन्दी",
            "fonts-lohit-deva",
        );
        let font = font_glyphs(bytes, 1, true).unwrap();
        let label = "हिन्दी";
        let layout = font.shape_layout(label).expect("Devanagari is shaped");
        let naive: Vec<u16> = label
            .chars()
            .map(|ch| font.font.lookup_glyph_index(ch))
            .collect();
        assert!(naive.iter().all(|&id| id != 0), "font covers every scalar");
        let shaped: Vec<u16> = layout.iter().map(|g| g.index).collect();
        assert_ne!(shaped, naive, "painted run is GSUB output, not cmap order");
        let painted = font.measure_text(label);
        assert!(
            painted > 0 && painted < 11 * 6 * 2,
            "bounded width {painted}"
        );

        let clusters = label.graphemes(true).count();
        let edges = editor_caret_edges(&font, label);
        assert!(
            clusters < label.chars().count(),
            "matra/conjunct scalars share a grapheme: carets never fall inside one"
        );
        assert!(
            layout.len() < label.chars().count() + 3,
            "shaped glyph count bounded"
        );
        assert_eq!(edges.len(), clusters + 1);
        assert_eq!(edges[0], 0);
        assert!(
            edges.windows(2).all(|pair| pair[1] > pair[0]),
            "every grapheme has a distinct nonzero caret step: {edges:?}"
        );
        assert_eq!(
            *edges.last().unwrap(),
            painted,
            "end caret must sit at the painted shaped advance"
        );
        let (_, right) = ink_columns(&font, label, 120).expect("real glyph ink");
        assert!(
            right <= painted + 2,
            "ink {right} overruns the measured/caret width {painted}"
        );
    }

    #[test]
    fn installed_cjk_font_places_one_caret_step_per_character_and_paints_real_glyphs() {
        use unicode_segmentation::UnicodeSegmentation;
        let bytes = crate::native_shaping::script_fonts::require(
            crate::native_shaping::script_fonts::CJK,
            "日本語中文한국어",
            "fonts-wqy-microhei",
        );
        let font = font_glyphs(bytes, 1, true).unwrap();
        let mut replaced = vec![0_u8; 120 * 32 * 4];
        let mut builtin = font_glyphs(
            include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
            1,
            true,
        )
        .unwrap();
        builtin.system_fallback = false;
        builtin.draw(&mut replaced, 120, 32, 0, 2, "日本語", 0xffff_ffff, false);
        for label in ["日本語", "中文", "한국어"] {
            let clusters = label.graphemes(true).count();
            let edges = editor_caret_edges(&font, label);
            assert_eq!(edges.len(), clusters + 1, "{label}");
            assert_eq!(edges[0], 0);
            let step = edges[1];
            assert!((8..=16).contains(&step), "{label}: full-width step {step}");
            assert!(
                edges.windows(2).all(|pair| pair[1] > pair[0]),
                "{label}: {edges:?}"
            );
            assert_eq!(*edges.last().unwrap(), font.measure_text(label), "{label}");
            let layout = font.shape_layout(label).unwrap();
            assert_eq!(layout.len(), clusters);
            assert!(layout.iter().all(|g| g.index != 0));
            let (_, right) = ink_columns(&font, label, 120).expect("real glyph ink");
            assert!(right <= font.measure_text(label) + 2, "{label}");
        }
        // Real glyphs, not the three '?' replacements the Latin face paints.
        let mut actual = vec![0_u8; 120 * 32 * 4];
        font.draw(&mut actual, 120, 32, 0, 2, "日本語", 0xffff_ffff, false);
        assert!(actual.iter().any(|&b| b != 0));
        assert_ne!(
            actual, replaced,
            "CJK face must not equal the missing-glyph run"
        );
    }

    #[test]
    fn missing_script_glyphs_paint_one_visible_replacement_per_grapheme() {
        // No installed font needed: this is the *negative* half of the matrix.
        // The bundled Latin face lacks Devanagari/CJK/Hangul, so every cluster
        // must paint exactly one visible '?' and must never be reported (or
        // measured) as script coverage.
        use unicode_segmentation::UnicodeSegmentation;
        let mut font = font_glyphs(
            include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
            1,
            true,
        )
        .unwrap();
        // The fixture proves the *replacement* contract, so hide the trusted
        // system fonts that would otherwise (correctly) cover these scripts.
        font.system_fallback = false;
        for label in ["हिन्दी", "日本語", "中文", "한국어"] {
            assert!(
                label
                    .chars()
                    .all(|ch| font.font.lookup_glyph_index(ch) == 0),
                "{label}: fixture must be genuinely absent from the face"
            );
            let clusters = label.graphemes(true).count();
            let expected = "?".repeat(clusters);
            assert_eq!(font.displayed_letters(label).collect::<String>(), expected);
            assert_eq!(
                font.measure_text(label),
                font.measure_text(&expected),
                "{label}"
            );
            let mut actual = vec![0_u8; 160 * 32 * 4];
            let mut reference = actual.clone();
            font.draw(&mut actual, 160, 32, 2, 2, label, 0xffff_ffff, false);
            font.draw(&mut reference, 160, 32, 2, 2, &expected, 0xffff_ffff, false);
            assert!(
                actual.iter().any(|&b| b != 0),
                "{label}: replacement is visible"
            );
            assert_eq!(actual, reference, "{label}: pixels are the replacement run");
            let layout = font.shape_layout(label).expect("bounded layout");
            let question = font.font.lookup_glyph_index('?');
            assert_eq!(layout.len(), clusters);
            assert!(layout
                .iter()
                .all(|g| g.index == question && g.advance > 0.0));
            // Replacement carets are still one distinct step per grapheme.
            let edges = editor_caret_edges(&font, label);
            assert_eq!(edges.len(), clusters + 1);
            assert!(
                edges.windows(2).all(|pair| pair[1] > pair[0]),
                "{label}: {edges:?}"
            );
        }
    }

    fn latin_with_system_fallback() -> FontSprites {
        font_glyphs(
            include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
            1,
            true,
        )
        .unwrap()
    }

    #[test]
    fn run_segmentation_splits_where_the_primary_face_lacks_coverage() {
        crate::native_shaping::script_fonts::require(
            crate::native_shaping::script_fonts::DEVANAGARI,
            "हिन्दी",
            "fonts-lohit-deva",
        );
        crate::native_shaping::script_fonts::require(
            crate::native_shaping::script_fonts::CJK,
            "日本語한국어",
            "fonts-wqy-microhei",
        );
        let font = latin_with_system_fallback();
        let segments = font.segment_clusters("ab हिन्दी cd 日本語 \u{10FFFF}");
        let shown: Vec<(bool, &str)> = segments
            .iter()
            .map(|(face, text, _)| (matches!(face, FontFace::System(_)), text.as_str()))
            .collect();
        assert_eq!(
            shown,
            vec![
                (false, "ab "),
                (true, "हिन्दी"),
                (false, " cd "),
                (true, "日本語"),
                (false, " ?"),
            ],
            "Latin stays on the primary face; scripts become one run each; an \
             uncovered cluster is one primary '?'"
        );
        let (face, _, _) = &segments[1];
        assert_eq!(
            *face,
            FontFace::System(0),
            "Lohit is first Devanagari candidate"
        );
        assert_eq!(
            segments[3].0,
            FontFace::System(2),
            "wqy is first CJK candidate"
        );
    }

    #[test]
    fn system_fallback_shapes_hindi_cjk_hangul_with_grapheme_carets_and_real_ink() {
        use unicode_segmentation::UnicodeSegmentation;
        crate::native_shaping::script_fonts::require(
            crate::native_shaping::script_fonts::DEVANAGARI,
            "हिन्दी",
            "fonts-lohit-deva",
        );
        crate::native_shaping::script_fonts::require(
            crate::native_shaping::script_fonts::CJK,
            "日本語한국어",
            "fonts-wqy-microhei",
        );
        let font = latin_with_system_fallback();
        let mut off = latin_with_system_fallback();
        off.system_fallback = false;
        for label in ["हिन्दी", "日本語", "한국어"] {
            let clusters = label.graphemes(true).count();
            let layout = font.shape_layout(label).expect("shaped system run");
            assert!(layout.iter().all(|g| g.index != 0), "{label}: no .notdef");
            assert!(layout.iter().all(|g| matches!(g.face, FontFace::System(_))));
            let edges = editor_caret_edges(&font, label);
            assert_eq!(edges.len(), clusters + 1, "{label}");
            assert_eq!(edges[0], 0);
            assert!(
                edges.windows(2).all(|pair| pair[1] > pair[0]),
                "{label}: distinct caret per grapheme {edges:?}"
            );
            assert_eq!(*edges.last().unwrap(), font.measure_text(label), "{label}");
            let (_, right) = ink_columns(&font, label, 120).expect("real glyph ink");
            assert!(
                right <= font.measure_text(label) + 2,
                "{label}: ink overrun"
            );
            let mut shown = vec![0_u8; 120 * 32 * 4];
            let mut replaced = shown.clone();
            font.draw(&mut shown, 120, 32, 0, 2, label, 0xffff_ffff, false);
            off.draw(&mut replaced, 120, 32, 0, 2, label, 0xffff_ffff, false);
            assert!(shown.iter().any(|&b| b != 0), "{label}: non-blank");
            assert_ne!(shown, replaced, "{label}: not the '?' replacement run");
        }
        // Devanagari really shaped: matra reorder + conjunct, not cmap order.
        let layout = font.shape_layout("हिन्दी").unwrap();
        let naive: Vec<u16> = "हिन्दी"
            .chars()
            .map(|ch| crate::system_fallback::font(0).unwrap().glyph_index(ch))
            .collect();
        assert_ne!(layout.iter().map(|g| g.index).collect::<Vec<_>>(), naive);
        // Mixed text keeps Latin on the primary face; logical text unchanged.
        let mixed = "Run हिन्दी 日本語";
        assert!(font.measure_text(mixed) > font.measure_text("Run  "));
    }

    #[test]
    fn rtl_shaped_lines_are_right_aligned_with_carets_on_painted_glyph_edges() {
        use crate::bidi_layout::BaseDirection;
        use unicode_segmentation::UnicodeSegmentation;
        assert!(
            std::path::Path::new("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").exists(),
            "FONT UNAVAILABLE: install fonts-dejavu-core; Arabic/Hebrew layout NOT verified"
        );
        let font = latin_with_system_fallback();
        for label in ["مرحبا", "שלום", "مرحبا Abc", "abc שלום 123", "لا"] {
            let line = font.line_layout(label, BaseDirection::Auto);
            let count = label.graphemes(true).count();
            let rtl = !label.starts_with("abc");
            assert_eq!(line.is_rtl(), rtl, "{label}: UAX #9 P2/P3");
            // Alignment uses the width the glyphs are painted with.
            assert_eq!(line.width(), font.measure_text(label), "{label}");
            assert_eq!(
                line.align_offset(200),
                if rtl { 200 - line.width() } else { 0 }
            );
            let (left, right) = ink_columns(&font, label, 200).expect("real glyph ink");
            assert!(
                left <= 2 && right + 3 >= line.width(),
                "{label}: ink {left}..{right}"
            );
            // Home/End sit on the paragraph's start/end edges.
            let (home, end) = (line.caret_x(0), line.caret_x(count));
            if rtl {
                assert_eq!((home, end), (line.width(), 0), "{label}");
            } else {
                assert_eq!((home, end), (0, line.width()), "{label}");
            }
            // Every logical caret is a distinct painted position, including
            // the two graphemes of the lam-alef ligature.
            let mut xs: Vec<u32> = (0..=count).map(|c| line.caret_x(c)).collect();
            xs.sort_unstable();
            xs.dedup();
            assert_eq!(xs.len(), count + 1, "{label}: {xs:?}");
        }
        // A pure RTL word: carets strictly decrease in logical order.
        let word = font.line_layout("مرحبا", BaseDirection::Auto);
        let xs: Vec<u32> = (0..=5).map(|c| word.caret_x(c)).collect();
        assert!(xs.windows(2).all(|pair| pair[1] < pair[0]), "{xs:?}");
        // Painting in a forced direction matches the forced layout.
        let mut auto = vec![0_u8; 200 * 32 * 4];
        let mut forced = auto.clone();
        font.draw(&mut auto, 200, 32, 0, 2, "مرحبا Abc", 0xffff_ffff, false);
        font.draw_dir(
            &mut forced,
            200,
            32,
            0,
            2,
            "مرحبا Abc",
            BaseDirection::Ltr,
            0xffff_ffff,
            false,
        );
        assert_ne!(auto, forced, "LTR base puts the Arabic run first");
    }

    #[test]
    fn latin_text_never_consults_the_system_fallback() {
        crate::system_fallback::CONSULTED.with(|count| count.set(0));
        let font = latin_with_system_fallback();
        for label in ["Run notepad", "Résumé ünï", "Привет", "αβγ", "emoji 😀"] {
            let _ = font.shape_layout(label);
            let _ = font.measure_text(label);
            let mut canvas = vec![0_u8; 160 * 32 * 4];
            font.draw(&mut canvas, 160, 32, 0, 2, label, 0xffff_ffff, false);
        }
        assert_eq!(
            crate::system_fallback::CONSULTED.with(std::cell::Cell::get),
            0,
            "no candidate font was consulted or loaded"
        );
    }

    #[test]
    fn private_recipe_faces_do_not_use_system_fonts() {
        let font = font_glyphs(
            include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf").to_vec(),
            1,
            false,
        )
        .unwrap();
        assert!(!font.system_fallback);
        assert!(font.shape_layout("日本語").is_none());
    }

    #[test]
    fn bidi_mixed_open_type_uses_bounded_face_cache_and_pixel_clipping() {
        let bytes = fs::read("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf").unwrap();
        let font = font_glyphs(bytes, 1, true).unwrap();
        let label = "مرحبا ABC 42";
        let layout = font.shape_layout(label).unwrap();
        assert!(!layout.is_empty());
        assert_eq!(font.shape_layout(label).unwrap().len(), layout.len());
        let mut canvas = vec![0; 40 * 16 * 4];
        font.draw(&mut canvas, 40, 16, 0, 0, label, 0xffdd_eeff, true);
        font.draw(&mut [], 40, 16, u32::MAX, 0, label, 0xffdd_eeff, false);
        assert!(canvas.iter().any(|&v| v != 0));
        let mut smaller = vec![0; 40 * 16 * 4];
        font.draw(&mut smaller, 40, 16, 0, 0, "á\u{301}", 0xffdd_eeff, false);
    }

    #[test]
    fn luna_icons_are_distinct_alpha_art_without_private_directory() {
        let selection = ArtworkSelection {
            font: None,
            icons: [
                Some("builtin-luna".into()),
                Some("builtin-luna".into()),
                Some("builtin-luna".into()),
            ],
        };
        let art = load(&selection, 1).unwrap();
        let icons = art.icons.map(|icon| icon.unwrap().0);
        assert_ne!(icons[0], icons[1]);
        assert_ne!(icons[1], icons[2]);
        for pixels in icons {
            assert_eq!(pixels.len(), 48 * 48 * 4);
            assert_eq!(&pixels[..4], &[0, 0, 0, 0]);
            assert!(pixels.chunks_exact(4).any(|rgba| rgba[3] == 255));
        }
    }

    /// The procedural pictograms moved from `rect()` calls to data: the 1x
    /// bitmaps are byte-identical to the former output (digests taken from
    /// the previous implementation).
    #[test]
    fn luna_pictogram_bitmaps_are_unchanged_at_one_to_one() {
        let expected = [
            "513dda85d1ea998534a86e4e4bc217900053a98698d705f1baf8c309d1a924d6",
            "441afe1f111c8e05b4f38a7e7d2712550c65b5893247e4713a60ea3b0715a823",
            "d6359ad78b001d931a12802590f92dbe7b469e40e4cd5ff09d7cf26007248a95",
        ];
        for (kind, digest) in expected.iter().enumerate() {
            assert_eq!(hex_digest(&luna_icon(kind).0), *digest, "pictogram {kind}");
        }
    }

    /// P1-2: at a buffer scale the pictogram is rasterized from its
    /// rectangles at the physical size: only the original palette (plus the
    /// untouched background) appears, i.e. no resampling blends. A bilinear
    /// resample of the 48 px bitmap produces many intermediate colours.
    #[test]
    fn luna_pictograms_rasterize_at_physical_size_without_blended_colours() {
        for scale in [150_u32, 180, 240] {
            for (kind, rects) in LUNA_PICTOGRAMS.iter().enumerate() {
                let icon = luna_icon(kind);
                let palette: std::collections::BTreeSet<[u8; 4]> =
                    rects.iter().map(|r| r.4).collect();
                let side = crate::raster::scale_len(48, scale);
                let (width, height) = (
                    crate::raster::scale_len(104, scale),
                    crate::raster::scale_len(88, scale),
                );
                let mut canvas = vec![0_u8; (width * height * 4) as usize];
                crate::raster::with_paint_scale(scale, || {
                    paint_icon(&mut canvas, 104, &icon, 28, 4);
                });
                let mut colours = std::collections::BTreeSet::new();
                let mut inked = 0;
                for pixel in canvas.chunks_exact(4) {
                    if pixel[3] != 0 {
                        inked += 1;
                    }
                    colours.insert([pixel[2], pixel[1], pixel[0], pixel[3]]);
                }
                assert!(inked > (side * side) / 4, "pictogram {kind} at {scale}");
                // Opaque rectangles keep their exact colour; the one
                // translucent shadow (alpha 100) is the only blended entry.
                let extra: Vec<_> = colours
                    .iter()
                    .filter(|c| **c != [0, 0, 0, 0] && !palette.contains(*c))
                    .collect();
                assert!(extra.len() <= 1, "pictogram {kind} at {scale}: {extra:?}");
                // The ink lies inside the scaled 48 px tile.
                let first = crate::raster::scale_len(28, scale);
                let last = crate::raster::scale_len(28 + 48, scale);
                for (index, pixel) in canvas.chunks_exact(4).enumerate() {
                    let x = index as u32 % width;
                    if pixel[3] != 0 {
                        assert!(x >= first && x < last, "ink outside the tile at {x}");
                    }
                }
            }
        }
    }

    /// P0-1: at a paint scale the face is re-rasterized (not stretched):
    /// logical position and measure, ink spanning ~scale x the 1x ink.
    #[test]
    fn luna_face_paints_at_the_buffer_scale_from_logical_coordinates() {
        let selection = ArtworkSelection {
            font: Some("builtin-luna-ui".into()),
            icons: [None, None, None],
        };
        let font = load(&selection, 1).unwrap().font.unwrap();
        let ink = |canvas: &[u8], width: u32, height: u32| {
            let columns: Vec<u32> = (0..width)
                .filter(|&x| (0..height).any(|y| canvas[((y * width + x) * 4 + 3) as usize] != 0))
                .collect();
            (columns[0], *columns.last().unwrap())
        };
        let mut one = vec![0_u8; 120 * 24 * 4];
        font.draw(&mut one, 120, 24, 10, 2, "Minimize", 0xffff_ffff, false);
        let (l1, r1) = ink(&one, 120, 24);
        for scale in [150_u32, 180, 240] {
            let (w, h) = crate::raster::buffer_size((120, 24), scale);
            let mut canvas = vec![0_u8; (w * h * 4) as usize];
            crate::raster::with_paint_scale(scale, || {
                font.draw(&mut canvas, 120, 24, 10, 2, "Minimize", 0xffff_ffff, false)
            });
            let (l, r) = ink(&canvas, w, h);
            let f = scale as f32 / 120.0;
            assert!(
                (l as f32 - l1 as f32 * f).abs() <= 2.0 * f,
                "{scale}: left {l}"
            );
            let span = (r - l) as f32 / (r1 - l1) as f32;
            assert!(
                (span - f).abs() < 0.12 * f,
                "{scale}: ink span ratio {span}"
            );
            assert_eq!(font.at_scale(scale).size, font.size * f);
        }
        // The scaled face is cached once per scale and shares the outlines.
        assert!(Arc::ptr_eq(&font.at_scale(240), &font.at_scale(240)));
        assert!(font.at_scale(240).shares_source(&font));
    }

    #[test]
    fn bundled_luna_typeface_renders_proportional_glyphs_without_private_files() {
        let selection = ArtworkSelection {
            font: Some("builtin-luna-ui".into()),
            icons: [None, None, None],
        };
        let art = load(&selection, 1).unwrap();
        let font = art.font.unwrap();
        assert!(font.proportional);
        assert!(font.measure_text("WWW") > font.measure_text("iii"));
        let mut pixels = vec![0_u8; 180 * 32 * 4];
        font.draw(
            &mut pixels,
            180,
            32,
            5,
            4,
            "Luna text",
            0xff_ff_ff_ff,
            false,
        );
        assert!(pixels.chunks_exact(4).any(|pixel| pixel[3] > 0));
    }

    #[test]
    fn missing_font_cmap_entries_use_visible_fallback_metrics_and_pixels() {
        let selection = ArtworkSelection {
            font: Some("builtin-luna-ui".into()),
            icons: [None, None, None],
        };
        let art = load(&selection, 1).unwrap();
        let font = art.font.unwrap();
        // Valid Unicode noncharacter, deliberately absent from the bundled font.
        let missing = '\u{10ffff}';
        assert_eq!(font.font.lookup_glyph_index(missing), 0);
        assert_eq!(
            font.measure_text(&format!("A{missing}V")),
            font.measure_text("A?V")
        );
        let mut actual = vec![0_u8; 180 * 32 * 4];
        let mut expected = actual.clone();
        font.draw(
            &mut actual,
            180,
            32,
            4,
            4,
            &format!("A{missing}V"),
            0xffff_ffff,
            false,
        );
        font.draw(&mut expected, 180, 32, 4, 4, "A?V", 0xffff_ffff, false);
        assert_eq!(actual, expected);
        assert!(actual.iter().any(|byte| *byte != 0));
    }

    #[test]
    fn missing_multi_scalar_graphemes_paint_one_replacement_each() {
        let selection = ArtworkSelection {
            font: Some("builtin-luna-ui".into()),
            icons: [None, None, None],
        };
        let font = load(&selection, 1).unwrap().font.unwrap();
        for cluster in ["👩‍💻", "🇩🇪", "👍🏽"] {
            assert!(cluster
                .chars()
                .any(|ch| font.font.lookup_glyph_index(ch) == 0));
            assert_eq!(font.displayed_letters(cluster).collect::<String>(), "?");
            assert_eq!(font.measure_text(cluster), font.measure_text("?"));
            let original = format!("A{cluster}V");
            let mut actual = vec![0_u8; 160 * 32 * 4];
            let mut expected = actual.clone();
            font.draw(&mut actual, 160, 32, 4, 4, &original, 0xffff_ffff, false);
            font.draw(&mut expected, 160, 32, 4, 4, "A?V", 0xffff_ffff, false);
            assert_eq!(actual, expected, "cluster: {cluster}");
        }
        assert_eq!(font.displayed_letters("🇩🇪👩‍💻").collect::<String>(), "??");
        assert_eq!(font.displayed_letters("AV").collect::<String>(), "AV");
        assert_eq!(font.displayed_letters("A\nV").collect::<String>(), "AV");
    }

    #[test]
    fn private_font_grapheme_uses_bundled_face_when_primary_lacks_glyph() {
        let Some(font) = fixture_font(1) else {
            return;
        };
        // DejaVuSansMono deliberately lacks these less-common Latin glyphs;
        // the OFL-licensed Liberation Sans distributed with RiceBowl has them.
        let chosen = ['Ǆ', 'ǅ', 'ǆ', 'Ǉ', 'ǈ', 'ǉ', 'Ǌ', 'ǋ', 'ǌ', 'Ǻ']
            .into_iter()
            .find(|&letter| {
                font.font.lookup_glyph_index(letter) == 0
                    && font
                        .fallback
                        .is_some_and(|fallback| fallback.lookup_glyph_index(letter) != 0)
            })
            .expect("test fixture must have a fallback-only Unicode glyph");
        let label = chosen.to_string();
        assert_eq!(font.select_face(&label), Some(FontFace::Fallback));
        assert_eq!(
            font.resolved_letters(&label).collect::<Vec<_>>(),
            vec![(FontFace::Fallback, chosen)]
        );
        assert_eq!(font.measure_text(&label), font.cell);
        let mut actual = vec![0_u8; 96 * 24 * 4];
        let mut missing = actual.clone();
        font.draw(&mut actual, 96, 24, 4, 4, &label, 0xff_ff_ff_ff, false);
        font.draw(&mut missing, 96, 24, 4, 4, "?", 0xff_ff_ff_ff, false);
        assert_ne!(actual, missing, "fallback glyph was replaced with '?'");
        assert!(actual.iter().any(|&p| p != 0));
        let cache = font.cache.lock().unwrap();
        assert!(cache.glyphs.contains_key(&(FontFace::Fallback, chosen)));
        assert!(!cache.glyphs.contains_key(&(FontFace::Primary, chosen)));
    }

    #[test]
    fn private_font_fallback_is_shared_and_does_not_change_luna_face() {
        let Some(first) = fixture_font(1) else {
            return;
        };
        let Some(second) = fixture_font(1) else {
            return;
        };
        assert!(std::ptr::eq(
            first.fallback.unwrap(),
            second.fallback.unwrap()
        ));
        let luna = load(
            &ArtworkSelection {
                font: Some("builtin-luna-ui".into()),
                icons: [None, None, None],
            },
            1,
        )
        .unwrap()
        .font
        .unwrap();
        assert!(luna.fallback.is_none());
        assert_eq!(
            luna.resolved_letters("AV").collect::<Vec<_>>(),
            vec![(FontFace::Primary, 'A'), (FontFace::Primary, 'V')]
        );
    }

    #[test]
    fn proportional_kern_pairs_align_measured_width_and_painted_cursor() {
        let selection = ArtworkSelection {
            font: Some("builtin-luna-ui".into()),
            icons: [None, None, None],
        };
        let art = load(&selection, 1).unwrap();
        let font = art.font.unwrap();
        let pair = "AV";
        let first = font.font.metrics('A', font.size).advance_width;
        let second = font.font.metrics('V', font.size).advance_width;
        let kerning = font
            .font
            .horizontal_kern('A', 'V', font.size)
            .unwrap_or(0.0);
        let expected = first + second + kerning;
        assert!((font.proportional_advance_visual(pair) - expected).abs() < 0.001);
        assert_eq!(font.measure_text(pair), expected.ceil() as u32);
        let mut paint = vec![0; 96 * 24 * 4];
        font.draw(&mut paint, 96, 24, 0, 0, pair, 0xffff_ffff, false);
        assert!(paint.chunks_exact(4).any(|p| p[3] != 0));
        // The original monospace mode preserves its strict 8px grid.
        let mono = fixture_font(1);
        if let Some(mono) = mono {
            assert_eq!(mono.measure_text(pair), 16);
        }
    }

    #[test]
    fn extra_unicode_glyph_cache_is_bounded_and_evicts_oldest() {
        let mut cache = GlyphCache {
            glyphs: HashMap::new(),
            dynamic: VecDeque::new(),
            shaped: HashMap::new(),
            shaped_dynamic: VecDeque::new(),
            layouts: HashMap::new(),
            layout_order: VecDeque::new(),
        };
        for index in 0..DYNAMIC_GLYPH_LIMIT + 1 {
            let letter = char::from_u32(0x400 + index as u32).unwrap();
            cache.insert_dynamic(
                (FontFace::Primary, letter),
                Glyph {
                    width: 1,
                    height: 1,
                    xmin: 0,
                    ymin: 0,
                    advance: 1.0,
                    pixels: vec![255],
                },
            );
        }
        assert_eq!(cache.dynamic.len(), DYNAMIC_GLYPH_LIMIT);
        assert_eq!(cache.glyphs.len(), DYNAMIC_GLYPH_LIMIT);
        assert!(!cache.glyphs.contains_key(&(FontFace::Primary, '\u{400}')));
        assert!(cache.glyphs.contains_key(&(
            FontFace::Primary,
            char::from_u32(0x400 + DYNAMIC_GLYPH_LIMIT as u32).unwrap()
        )));
    }

    #[test]
    fn installed_fixture_rasterizes_greek_only_when_needed() {
        let Ok(bytes) = fs::read("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf") else {
            return; // The redistributable system fixture is optional on developers' machines.
        };
        let sprites = font_glyphs(bytes, 1, false).unwrap();
        assert!(!sprites
            .cache
            .lock()
            .unwrap()
            .glyphs
            .contains_key(&(FontFace::Primary, '\u{393}')));
        let mut canvas = vec![0; 32 * 16 * 4];
        sprites.draw(
            &mut canvas,
            32,
            16,
            0,
            0,
            "\u{393}\u{03b5}",
            0xffeeddcc,
            false,
        );
        let cache = sprites.cache.lock().unwrap();
        assert!(cache.glyphs.contains_key(&(FontFace::Primary, '\u{393}')));
        assert!(cache.glyphs.contains_key(&(FontFace::Primary, '\u{3b5}')));
        assert!(canvas.chunks_exact(4).any(|pixel| pixel[3] != 0));
    }

    #[test]
    fn partially_visible_icons_are_clipped_safely_on_small_hotplug_outputs() {
        let opaque = IconPixels(vec![255_u8; 48 * 48 * 4], None);
        let mut buffer = vec![0_u8; 24 * 16 * 4];
        paint_icon(&mut buffer, 24, &opaque, 20, 14);
        let changed = buffer.chunks_exact(4).filter(|pixel| pixel[3] > 0).count();
        assert_eq!(changed, 4 * 2, "Only the visible clipped 4x2 icon corner");
        let before = buffer.clone();
        // Maximal or stale dragged coordinates are harmless, not u32
        // overflow or an out-of-bounds panic during compositor reconfigure.
        paint_icon(&mut buffer, 24, &opaque, u32::MAX, u32::MAX);
        paint_icon(&mut buffer, 24, &opaque, 500, 500);
        assert_eq!(buffer, before);
        // Malformed buffers/assets must never expose an unchecked pixel read.
        paint_icon(&mut buffer, 0, &opaque, 0, 0);
        paint_icon(&mut buffer, 24, &IconPixels(vec![255; 3], None), 0, 0);
        assert_eq!(buffer, before);
        let mut tiny = vec![0_u8; 4]; // one 1x1 pixel
        paint_icon(&mut tiny, 1, &opaque, 0, 0);
        assert_eq!(tiny, vec![255, 255, 255, 255]);
    }

    #[test]
    fn transparent_icon_preserves_background_and_opaque_pixels_replace() {
        let mut canvas = vec![0_u8; 104 * 88 * 4];
        let mut icon = IconPixels(vec![0_u8; 48 * 48 * 4], None);
        icon.0[0..4].copy_from_slice(&[200, 100, 50, 255]);
        paint_icon(&mut canvas, 104, &icon, 28, 4);
        let pixel = ((4 * 104 + 28) * 4) as usize;
        assert_eq!(&canvas[pixel..pixel + 4], &0xffc86432_u32.to_le_bytes());
        let clear = ((5 * 104 + 29) * 4) as usize;
        assert_eq!(&canvas[clear..clear + 4], &[0, 0, 0, 0]);
    }

    #[test]
    fn luna_ui_face_prefers_installed_tahoma_and_falls_back_to_liberation() {
        let fallback = luna_ui_face(None, 1).unwrap();
        assert!(!fallback.is_tahoma() && fallback.is_proportional());
        assert!(!luna_ui_face(Some(b"not a font".to_vec()), 1)
            .unwrap()
            .is_tahoma());
        let Some(bytes) =
            crate::start_fonts::read_face(std::path::Path::new(crate::start_fonts::TAHOMA_REGULAR))
        else {
            return; // fonts-wine not installed on this host
        };
        let face = luna_ui_face(Some(bytes), 1).unwrap();
        assert!(face.is_tahoma() && face.is_proportional());
        assert!(face.resized(14.0).is_tahoma());
        // Tahoma is narrower than Liberation Sans for the same label.
        assert!(face.measure_text("Papierkorb") < fallback.measure_text("Papierkorb"));
    }

    #[test]
    fn meridian_ui_face_prefers_installed_inter_and_falls_back_to_liberation() {
        let fallback = meridian_ui_face(None, 1).unwrap();
        assert!(fallback.is_proportional());
        assert!(meridian_ui_face(Some(b"not a font".to_vec()), 1).is_ok());
        let Some(bytes) = crate::start_fonts::INTER_REGULAR_PATHS
            .iter()
            .find_map(|path| crate::start_fonts::read_face(std::path::Path::new(path)))
        else {
            return; // fonts-inter not installed on this host
        };
        let face = meridian_ui_face(Some(bytes), 1).unwrap();
        assert!(face.is_proportional());
        assert!(face.measure_text("Meridian") > 0);
    }
}
