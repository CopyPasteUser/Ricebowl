//! Original desktop icons of the Windows 10 and Meridian rices.
//!
//! Each rice has its own complete set, drawn by `scripts/build_desktop_icons.py`
//! and compiled in as PNG. Every other rice keeps its former drawing. Icons are
//! scaled once per size and kept; labels take up to two lines under the icon.

use std::{cell::RefCell, collections::HashMap, rc::Rc};

use crate::{
    app_icons,
    desktop_layout::inventory::{Entry, Kind},
    raster,
    recipe::{self, DesktopIcon, Feature, PanelStyle},
    text_render::{draw_rice_text, fit_rice_text, rice_text_width},
    win10_taskbar,
};

const SIDE: u32 = 48;
const TOP: u32 = 4;
const LABEL_TOP: u32 = 56;
const LINE: u32 = 14;
const LABEL_WIDTH: u32 = 96;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Set {
    Ten,
    Meridian,
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Look {
    pub selected: bool,
    pub hovered: bool,
}

/// The set of a rice, or none where the rice keeps its own drawing.
pub fn set(style: &PanelStyle) -> Option<Set> {
    if style.has(Feature::MeridianDesktop) {
        Some(Set::Meridian)
    } else if style.has(Feature::Win10Taskbar) {
        Some(Set::Ten)
    } else {
        None
    }
}

macro_rules! icons {
    ($($name:literal)*) => {
        /// Every icon name; both sets have all of them.
        #[cfg(test)]
        const NAMES: &[&str] = &[$($name),*];

        fn source(set: Set, name: &str) -> Option<&'static [u8]> {
            Some(match (set, name) {
                $(
                    (Set::Ten, $name) => include_bytes!(concat!(
                        "../../../assets/icons/RiceBowl-Ten-Desktop/", $name, ".png")),
                    (Set::Meridian, $name) => include_bytes!(concat!(
                        "../../../assets/icons/RiceBowl-Meridian-Desktop/", $name, ".png")),
                )*
                _ => return None,
            })
        }
    };
}

icons!("computer" "home" "documents" "downloads" "pictures" "music" "network" "bin" "bin-full"
       "folder" "file" "text" "image" "audio" "video" "pdf" "sheet" "slides" "writing" "code"
       "archive" "app" "drive" "link");

/// Icon of a shortcut, or none for an action without its own drawing.
fn shortcut_name(action: &str, bin_is_full: bool) -> Option<&'static str> {
    Some(match action {
        "computer" => "computer",
        "files" => "home",
        "documents" => "documents",
        "downloads" => "downloads",
        "pictures" => "pictures",
        "music" => "music",
        "network" | "internet" => "network",
        "trash" if bin_is_full => "bin-full",
        "trash" => "bin",
        _ => return None,
    })
}

/// Icon of a file by its name; the content is never read.
pub fn file_name(name: &str) -> &'static str {
    let Some((_, extension)) = name.rsplit_once('.') else {
        return "file";
    };
    match extension.to_ascii_lowercase().as_str() {
        "txt" | "md" | "log" | "rst" | "ini" | "conf" => "text",
        "png" | "jpg" | "jpeg" | "gif" | "webp" | "bmp" | "svg" | "heic" | "tif" | "tiff"
        | "avif" => "image",
        "mp3" | "flac" | "ogg" | "opus" | "wav" | "m4a" | "aac" | "wma" => "audio",
        "mp4" | "mkv" | "webm" | "avi" | "mov" | "m4v" | "mpg" | "mpeg" => "video",
        "pdf" | "epub" | "djvu" | "ps" => "pdf",
        "ods" | "xls" | "xlsx" | "csv" | "tsv" => "sheet",
        "odp" | "ppt" | "pptx" => "slides",
        "odt" | "doc" | "docx" | "rtf" => "writing",
        "sh" | "py" | "rs" | "js" | "ts" | "c" | "h" | "cpp" | "java" | "go" | "html" | "css"
        | "json" | "xml" | "yml" | "yaml" | "toml" => "code",
        "zip" | "tar" | "gz" | "xz" | "bz2" | "zst" | "7z" | "rar" | "deb" | "rpm" | "iso" => {
            "archive"
        }
        "appimage" | "flatpakref" => "app",
        _ => "file",
    }
}

/// `name` as straight RGBA of `side` x `side` pixels.
fn pixels(set: Set, name: &'static str, side: u32) -> Option<Rc<Vec<u8>>> {
    type Cache = HashMap<(Set, &'static str, u32), Rc<Vec<u8>>>;
    thread_local!(static CACHE: RefCell<Cache> = RefCell::default());
    CACHE.with_borrow_mut(|cache| {
        if let Some(found) = cache.get(&(set, name, side)) {
            return Some(Rc::clone(found));
        }
        let (rgba, edge) = app_icons::decode_png_bytes(source(set, name)?)?;
        let scaled = Rc::new(app_icons::downscale(&rgba, edge, side as usize));
        // A new output scale makes the former sizes useless.
        if cache.len() >= 64 {
            cache.clear();
        }
        cache.insert((set, name, side), Rc::clone(&scaled));
        Some(scaled)
    })
}

/// Paint `name` as a `side` px square at (`x`, `y`) of a `size` surface.
pub fn paint_icon(
    canvas: &mut [u8],
    size: (u32, u32),
    set: Set,
    name: &'static str,
    (x, y, side): (u32, u32, u32),
) {
    let rect = raster::scaled_rect(x, y, side, side);
    let Some(rgba) = pixels(set, name, rect.2) else {
        return;
    };
    let scale = raster::paint_scale();
    let physical = (
        raster::scale_len(size.0, scale),
        raster::scale_len(size.1, scale),
    );
    raster::blit_rgba_px(canvas, physical, rect, (rect.2, rect.2), |px, py| {
        let at = ((py * rect.2 + px) * 4) as usize;
        rgba.get(at..at + 4)
            .map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
    });
}

/// `text` in at most two lines of `width`, broken at a space where possible.
fn wrap(text: &str, width: u32, style: &PanelStyle) -> Vec<String> {
    if rice_text_width(text, style) <= width {
        return vec![text.to_owned()];
    }
    let mut cut = 0;
    let mut space = None;
    for (at, character) in text.char_indices() {
        let end = at + character.len_utf8();
        if rice_text_width(&text[..end], style) > width {
            break;
        }
        if character.is_whitespace() || matches!(character, '-' | '_') {
            space = Some(end);
        }
        cut = end;
    }
    let cut = space
        .unwrap_or(cut)
        .max(text.chars().next().map_or(0, char::len_utf8));
    let rest = fit_rice_text(text[cut..].trim_start(), width, style);
    let first = text[..cut].trim_end().to_owned();
    if rest.is_empty() {
        vec![first]
    } else {
        vec![first, rest]
    }
}

/// `rgb` at `alpha`, premultiplied as the buffer expects.
fn glass(rgb: u32, alpha: u32) -> u32 {
    let channel = |shift: u32| (((rgb >> shift) & 0xff) * alpha + 127) / 255;
    (alpha << 24) | (channel(16) << 16) | (channel(8) << 8) | channel(0)
}

/// Selection and hover behind the icon; clears the whole cell first.
fn paint_ground(canvas: &mut [u8], set: Set, look: Look) {
    let (w, h) = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
    canvas.fill(0);
    match set {
        Set::Ten => {
            // Light blue glass with a thin edge over the whole cell.
            let (fill, edge) = match (look.selected, look.hovered) {
                (true, true) => (0x78, 0xb8),
                (true, false) => (0x58, 0x98),
                (false, true) => (0x30, 0x58),
                (false, false) => return,
            };
            raster::fill_rect(canvas, w, h, 2, 0, w - 4, h, glass(0x9a_d0ff, edge));
            raster::fill_rect(canvas, w, h, 3, 1, w - 6, h - 2, glass(0x7a_bcf5, fill));
        }
        Set::Meridian if look.selected => {
            let rect = (w / 2 - 29, 0, 58, 55);
            raster::fill_rounded_rect(
                canvas,
                w,
                h,
                rect.0,
                rect.1,
                rect.2,
                rect.3,
                6,
                glass(0x20_2430, 0x70),
            );
        }
        Set::Meridian => {}
    }
}

fn paint_label(canvas: &mut [u8], set: Set, look: Look, label: &str, style: &PanelStyle) {
    let (w, h) = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
    for (line, text) in wrap(label, LABEL_WIDTH, style).iter().enumerate() {
        let y = LABEL_TOP + line as u32 * LINE;
        let width = rice_text_width(text, style);
        let x = w.saturating_sub(width) / 2;
        if set == Set::Meridian && look.selected {
            let accent = style
                .theme
                .as_ref()
                .map_or(style.active, |theme| theme.accent)
                | 0xff00_0000;
            let (left, wide) = (x.saturating_sub(4), (width + 8).min(w));
            raster::fill_rounded_rect(canvas, w, h, left, y, wide, LINE + 1, 3, accent);
            let ink = win10_taskbar::ink_on(accent);
            draw_rice_text(canvas, w, h, x, y + 2, text, ink, style);
            continue;
        }
        // A soft dark edge keeps white text readable on every wallpaper.
        for (dx, dy, shadow) in [
            (0, 2, 0x5000_0000),
            (2, 2, 0x5000_0000),
            (1, 3, 0xa000_0000),
        ] {
            let at = (x + dx).saturating_sub(1);
            draw_rice_text(canvas, w, h, at, y + dy, text, shadow, style);
        }
        draw_rice_text(canvas, w, h, x, y + 2, text, 0xffff_ffff, style);
    }
}

/// A whole cell with a named icon.
pub fn paint_cell(
    canvas: &mut [u8],
    set: Set,
    name: &'static str,
    label: &str,
    look: Look,
    style: &PanelStyle,
) {
    let size = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
    paint_ground(canvas, set, look);
    paint_icon(canvas, size, set, name, ((size.0 - SIDE) / 2, TOP, SIDE));
    paint_label(canvas, set, look, label, style);
}

/// Paint a desktop shortcut; false when the rice or the action has no icon here.
pub fn paint_shortcut(
    canvas: &mut [u8],
    icon: &DesktopIcon,
    look: Look,
    bin_is_full: bool,
    style: &PanelStyle,
) -> bool {
    let (Some(set), Some(name)) = (set(style), shortcut_name(&icon.action, bin_is_full)) else {
        return false;
    };
    let label = crate::ui_language::t(&icon.label);
    paint_cell(canvas, set, name, label, look, style);
    true
}

/// Paint a file of the desktop folder; false when the rice has no set here.
/// `launcher` draws the own icon of an application and reports success.
pub fn paint_file(
    canvas: &mut [u8],
    entry: &Entry,
    look: Look,
    style: &PanelStyle,
    launcher: impl FnOnce(&mut [u8]) -> bool,
) -> bool {
    paint_file_custom(canvas, entry, look, style, false, launcher)
}

/// [`paint_file`]; with `custom` the closure paints the owner's own picture
/// for any kind of item (falls back to the rice glyph if it cannot).
pub fn paint_file_custom(
    canvas: &mut [u8],
    entry: &Entry,
    look: Look,
    style: &PanelStyle,
    custom: bool,
    launcher: impl FnOnce(&mut [u8]) -> bool,
) -> bool {
    let Some(set) = set(style) else {
        return false;
    };
    let size = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
    let left = (size.0 - SIDE) / 2;
    paint_ground(canvas, set, look);
    let name = match entry.kind {
        Kind::Directory => "folder",
        Kind::DesktopFile => "app",
        Kind::File | Kind::Symlink => file_name(&entry.key.name.to_string_lossy()),
    };
    if !((custom || entry.kind == Kind::DesktopFile) && launcher(canvas)) {
        paint_icon(canvas, size, set, name, (left, TOP, SIDE));
    }
    if entry.kind == Kind::Symlink || (entry.kind == Kind::DesktopFile && set == Set::Ten) {
        paint_icon(canvas, size, set, "link", (left, TOP, SIDE));
    }
    paint_label(canvas, set, look, &entry.label, style);
    true
}

/// Whether a colour is too dark to read on the dark plate behind icon labels.
pub fn is_dark(argb: u32) -> bool {
    let [_, r, g, b] = argb.to_be_bytes().map(u32::from);
    r * 299 + g * 587 + b * 114 < 128_000
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn dark_label_colours_are_recognised() {
        assert!(is_dark(0xff10_1010) && is_dark(0xff19_3c67));
        assert!(!is_dark(0xffff_ffff) && !is_dark(0xfff0_ebda));
    }

    fn cell() -> Vec<u8> {
        vec![0; (recipe::ICON_WIDTH * recipe::ICON_HEIGHT * 4) as usize]
    }

    #[test]
    fn both_sets_are_complete_and_differ_in_every_icon() {
        for name in NAMES {
            let ten = pixels(Set::Ten, name, SIDE).expect(name);
            let meridian = pixels(Set::Meridian, name, SIDE).expect(name);
            assert_eq!(ten.len(), (SIDE * SIDE * 4) as usize);
            assert!(ten.chunks_exact(4).any(|pixel| pixel[3] == 255), "{name}");
            assert_ne!(ten, meridian, "{name}");
        }
    }

    #[test]
    fn only_the_two_rices_with_a_set_use_it() {
        for (id, expected) in [
            ("win10", Some(Set::Ten)),
            ("meridian", Some(Set::Meridian)),
            ("xp-luna-columns", None),
        ] {
            assert_eq!(set(&recipe::load(id).unwrap()), expected, "{id}");
        }
    }

    #[test]
    fn every_shortcut_of_both_rices_has_an_icon() {
        for id in ["win10", "meridian"] {
            let style = recipe::load(id).unwrap();
            for icon in &style.desktop_icons {
                let mut canvas = cell();
                let look = Look::default();
                assert!(
                    paint_shortcut(&mut canvas, icon, look, false, &style),
                    "{id} {}",
                    icon.action
                );
                assert_eq!(&canvas[..4], &[0; 4], "no frame or plate, {id}");
            }
        }
    }

    #[test]
    fn selection_hover_and_the_full_bin_are_visible() {
        for id in ["win10", "meridian"] {
            let style = recipe::load(id).unwrap();
            let bin = DesktopIcon {
                label: "Recycle Bin".into(),
                action: "trash".into(),
                x: 0,
                y: 0,
            };
            let paint = |selected, hovered, full| {
                let mut canvas = cell();
                paint_shortcut(&mut canvas, &bin, Look { selected, hovered }, full, &style);
                canvas
            };
            let plain = paint(false, false, false);
            assert_ne!(plain, paint(true, false, false), "{id}");
            assert_ne!(plain, paint(false, false, true), "{id}");
            if id == "win10" {
                assert_ne!(plain, paint(false, true, false));
                assert_ne!(paint(true, false, false), paint(true, true, false));
            }
        }
    }

    #[test]
    fn names_choose_the_file_icon() {
        for (name, icon) in [
            ("notes.TXT", "text"),
            ("photo.jpeg", "image"),
            ("report.final.pdf", "pdf"),
            ("backup.tar.gz", "archive"),
            ("README", "file"),
            ("strange.", "file"),
        ] {
            assert_eq!(file_name(name), icon, "{name}");
        }
    }

    #[test]
    fn long_labels_take_two_lines_and_stay_inside() {
        let style = recipe::load("win10").unwrap();
        assert_eq!(wrap("Network", LABEL_WIDTH, &style), ["Network"]);
        let lines = wrap(
            "Quarterly report for the whole team.pdf",
            LABEL_WIDTH,
            &style,
        );
        assert_eq!(lines.len(), 2);
        assert!(lines[0].starts_with("Quarterly"), "{lines:?}");
        for text in [
            "Quarterly report for the whole team.pdf",
            "Donaudampfschifffahrtsgesellschaft.txt",
            "äöüäöüäöüäöüäöüäöüäöüäöüäöü",
        ] {
            for line in wrap(text, LABEL_WIDTH, &style) {
                assert!(rice_text_width(&line, &style) <= LABEL_WIDTH, "{line}");
            }
        }
    }
}
