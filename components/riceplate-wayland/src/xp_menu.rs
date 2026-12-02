//! P2-4: the shared XP-style popup-menu painter primitives.
//!
//! One geometry and one set of painting rules for the small Luna popup menus
//! (taskbar button menu, empty-desktop menu and its flyouts): 22 px rows at
//! 96 dpi (inside XP's 18–22 px range), 9 px separators, a 1 px frame, a soft
//! drop shadow to the right and bottom, no title bar, and a mnemonic letter
//! underlined in every label. Glyphs are original pixel drawings; no
//! Microsoft artwork, font or Marlett glyph is used.
//!
//! Labels carry their mnemonic as `&` markup (`"Mi&nimize"`); `&&` is a
//! literal ampersand. The markup is part of the translated msgid, so a German
//! label chooses its own letter (`"Mi&nimieren"`).

use crate::raster::fill_rect;

/// Row height at 96 dpi. XP's menus use 18–22 px; this is the upper bound so
/// 8 px-tall rice glyphs at scale 2 still fit with the underline.
pub const ROW: u32 = 22;
pub const ROW_MIN: u32 = 18;
pub const ROW_MAX: u32 = 22;
pub const SEPARATOR: u32 = 9;
pub const PAD: u32 = 3;
/// Width of the soft shadow band painted outside the right/bottom edges.
pub const SHADOW: u32 = 3;
/// Label x inside a row: a gutter for the optional 16 px icon.
pub const TEXT_X: u32 = 24;
pub const ICON_X: u32 = 5;

pub const BORDER: u32 = 0xffac_a899;
pub const BODY: u32 = 0xffff_ffff;
pub const HIGHLIGHT: u32 = 0xff31_6ac5;
pub const INK: u32 = 0xff00_0000;
pub const INK_ACTIVE: u32 = 0xffff_ffff;
pub const INK_DISABLED: u32 = 0xffac_a899;
pub const RULE: u32 = 0xffac_a899;

/// Premultiplied black at decreasing opacity, nearest band first.
const SHADOW_BANDS: [u32; SHADOW as usize] = [0x5000_0000, 0x3000_0000, 0x1400_0000];

pub fn row_height_is_xp(height: u32) -> bool {
    (ROW_MIN..=ROW_MAX).contains(&height)
}

/// Strip `&` markup: the plain label and the char index of the mnemonic.
pub fn split_mnemonic(marked: &str) -> (String, Option<usize>) {
    let mut plain = String::with_capacity(marked.len());
    let mut mnemonic = None;
    let mut chars = marked.chars().peekable();
    let mut index = 0;
    while let Some(c) = chars.next() {
        if c == '&' {
            match chars.next() {
                Some('&') => plain.push('&'),
                Some(next) => {
                    if mnemonic.is_none() && !next.is_whitespace() {
                        mnemonic = Some(index);
                    }
                    plain.push(next);
                }
                None => break,
            }
        } else {
            plain.push(c);
        }
        index += 1;
    }
    (plain, mnemonic)
}

/// The lower-case mnemonic letter of a marked label.
pub fn mnemonic_key(marked: &str) -> Option<char> {
    let (plain, index) = split_mnemonic(marked);
    plain
        .chars()
        .nth(index?)
        .and_then(|c| c.to_lowercase().next())
}

/// Index of the first label whose mnemonic is `key` (case-insensitive).
pub fn find_mnemonic<'a>(labels: impl IntoIterator<Item = &'a str>, key: char) -> Option<usize> {
    let key = key.to_lowercase().next()?;
    labels
        .into_iter()
        .position(|label| mnemonic_key(label) == Some(key))
}

/// Frame `(x, y, w, h)` with border, white body and the drop shadow outside
/// its right and bottom edges. The caller's surface must leave `SHADOW` px.
#[allow(clippy::too_many_arguments)]
pub fn frame(canvas: &mut [u8], cw: u32, ch: u32, x: u32, y: u32, w: u32, h: u32) {
    for (band, color) in SHADOW_BANDS.iter().enumerate() {
        let band = band as u32;
        // Right band: offset down by SHADOW so the top-right corner stays
        // light; bottom band stops before the right band (no double alpha).
        fill_rect(canvas, cw, ch, x + w + band, y + SHADOW, 1, h, *color);
        fill_rect(
            canvas,
            cw,
            ch,
            x + SHADOW,
            y + h + band,
            w - SHADOW,
            1,
            *color,
        );
    }
    fill_rect(canvas, cw, ch, x, y, w, h, BORDER);
    fill_rect(canvas, cw, ch, x + 1, y + 1, w - 2, h - 2, BODY);
}

/// Horizontal etched rule centred in a `SEPARATOR`-tall gap at `y`.
pub fn separator(canvas: &mut [u8], cw: u32, ch: u32, x: u32, y: u32, w: u32) {
    fill_rect(
        canvas,
        cw,
        ch,
        x + TEXT_X,
        y + SEPARATOR / 2,
        w.saturating_sub(TEXT_X + 4),
        1,
        RULE,
    );
}

/// Highlight bar of the active row.
pub fn highlight(canvas: &mut [u8], cw: u32, ch: u32, x: u32, y: u32, w: u32) {
    fill_rect(
        canvas,
        cw,
        ch,
        x + 2,
        y,
        w.saturating_sub(4),
        ROW,
        HIGHLIGHT,
    );
}

/// Label ink for a row's state.
pub fn ink(active: bool, enabled: bool) -> u32 {
    if !enabled {
        INK_DISABLED
    } else if active {
        INK_ACTIVE
    } else {
        INK
    }
}

/// Underline under the mnemonic letter: `prefix_w` is the measured width of
/// the label before it, `char_w` that of the letter; `text_bottom` is the
/// first pixel row below the glyphs.
#[allow(clippy::too_many_arguments)]
pub fn underline(
    canvas: &mut [u8],
    cw: u32,
    ch: u32,
    text_x: u32,
    text_bottom: u32,
    prefix_w: u32,
    char_w: u32,
    color: u32,
) {
    fill_rect(
        canvas,
        cw,
        ch,
        text_x + prefix_w,
        text_bottom + 1,
        char_w.max(1),
        1,
        color,
    );
}

/// Original 9×9 caption glyphs for the window menu's icon column.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Glyph {
    Restore,
    Minimize,
    Maximize,
    Close,
}

/// Paint `glyph` with its 9×9 box at `(x, y)`.
pub fn glyph(canvas: &mut [u8], cw: u32, ch: u32, x: u32, y: u32, glyph: Glyph, color: u32) {
    let mut rect = |rx: u32, ry: u32, rw: u32, rh: u32| {
        fill_rect(canvas, cw, ch, x + rx, y + ry, rw, rh, color);
    };
    match glyph {
        Glyph::Minimize => rect(1, 6, 6, 2),
        Glyph::Maximize => {
            rect(0, 0, 9, 2);
            rect(0, 2, 1, 7);
            rect(8, 2, 1, 7);
            rect(0, 8, 9, 1);
        }
        Glyph::Restore => {
            // Back window, then the front window over its lower-left.
            rect(3, 0, 6, 2);
            rect(8, 2, 1, 4);
            rect(6, 5, 2, 1);
            rect(0, 3, 6, 2);
            rect(0, 5, 1, 4);
            rect(5, 5, 1, 4);
            rect(0, 8, 6, 1);
        }
        Glyph::Close => {
            for step in 0..8 {
                rect(step, step, 2, 1);
                rect(7 - step, step, 2, 1);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn row_geometry_is_within_the_xp_range() {
        assert!(row_height_is_xp(ROW));
        assert!(!row_height_is_xp(24) && !row_height_is_xp(28));
        assert!(SEPARATOR < ROW && SHADOW > 0);
    }

    #[test]
    fn mnemonic_markup_is_parsed_like_xp_resource_strings() {
        assert_eq!(split_mnemonic("Mi&nimize"), ("Minimize".into(), Some(2)));
        assert_eq!(split_mnemonic("&Restore"), ("Restore".into(), Some(0)));
        assert_eq!(
            split_mnemonic("Fish && Chips"),
            ("Fish & Chips".into(), None)
        );
        assert_eq!(split_mnemonic("Plain"), ("Plain".into(), None));
        assert_eq!(split_mnemonic("Trailing&"), ("Trailing".into(), None));
        assert_eq!(split_mnemonic("&Schlie&ßen"), ("Schließen".into(), Some(0)));
        assert_eq!(mnemonic_key("Ma&ximize"), Some('x'));
        assert_eq!(mnemonic_key("&Öffnen"), Some('ö'));
        assert_eq!(mnemonic_key("None"), None);
    }

    #[test]
    fn mnemonic_lookup_is_case_insensitive_and_first_match_wins() {
        let labels = ["&Restore", "Mi&nimize", "Ma&ximize", "&Close"];
        assert_eq!(find_mnemonic(labels, 'N'), Some(1));
        assert_eq!(find_mnemonic(labels, 'c'), Some(3));
        assert_eq!(find_mnemonic(labels, 'q'), None);
        assert_eq!(find_mnemonic(["&Arrange", "&Ask"], 'a'), Some(0));
    }

    #[test]
    fn frame_paints_border_body_and_translucent_shadow_only_outside() {
        let (w, h) = (40_u32, 30_u32);
        let mut canvas = vec![0_u8; (w * h * 4) as usize];
        frame(&mut canvas, w, h, 0, 0, w - SHADOW, h - SHADOW);
        let px = |x: u32, y: u32| {
            let i = ((y * w + x) * 4) as usize;
            u32::from_le_bytes(canvas[i..i + 4].try_into().unwrap())
        };
        assert_eq!(px(0, 0), BORDER);
        assert_eq!(px(5, 5), BODY);
        // Shadow: translucent black, fading outward, no colour.
        let near = px(w - SHADOW, 10);
        let far = px(w - 1, 10);
        assert_eq!(near & 0x00ff_ffff, 0);
        assert!(near >> 24 > far >> 24 && far >> 24 > 0);
        assert_eq!(px(10, h - 1) >> 24, SHADOW_BANDS[2] >> 24);
        // The top-right corner beside the frame stays transparent.
        assert_eq!(px(w - 1, 0), 0);
    }

    #[test]
    fn glyphs_stay_inside_their_nine_pixel_box() {
        for g in [
            Glyph::Restore,
            Glyph::Minimize,
            Glyph::Maximize,
            Glyph::Close,
        ] {
            let mut canvas = vec![0_u8; 16 * 16 * 4];
            glyph(&mut canvas, 16, 16, 2, 2, g, INK);
            let mut painted = 0;
            for y in 0..16_u32 {
                for x in 0..16_u32 {
                    let i = ((y * 16 + x) * 4) as usize;
                    if canvas[i + 3] != 0 {
                        painted += 1;
                        assert!((2..11).contains(&x) && (2..11).contains(&y), "{g:?}");
                    }
                }
            }
            assert!(painted > 4, "{g:?} visible");
        }
    }
}
