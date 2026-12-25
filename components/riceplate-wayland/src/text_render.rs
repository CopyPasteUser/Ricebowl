//! Shared native text rendering and bounded label fitting.
//!
//! The bitmap fallback intentionally preserves the historical 8x8 output.
//! Optional native fonts are supplied by validated recipes; no global font
//! changes or text worker are needed.

use crate::{
    bidi_layout::{BaseDirection, LineLayout},
    raster::fill_rect,
    recipe::PanelStyle,
};
use font8x8::{UnicodeFonts, BASIC_FONTS, GREEK_FONTS, HIRAGANA_FONTS, LATIN_FONTS, MISC_FONTS};
use unicode_segmentation::UnicodeSegmentation;

/// The 8x8 tables have no U+2026. Fitting appends it as the truncation
/// marker, so it must paint as three dots rather than the '?' replacement.
const ELLIPSIS: char = '…';
const ELLIPSIS_SPRITE: [u8; 8] = [0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0x49, 0x00];

pub(crate) fn draw_text(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    text: &str,
    color: u32,
) {
    draw_bitmap_text(canvas, width, height, x, y, text, color, 1, false);
}

/// Small auxiliary surfaces historically use fixed 8-pixel bitmap text. Keep
/// that default byte-for-byte for all existing rices while honoring an
/// explicitly imported native face on the calendar and OSD.
pub(crate) fn draw_auxiliary_text(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    text: &str,
    color: u32,
    style: &PanelStyle,
) {
    if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        font.draw(canvas, width, height, x, y, text, color, style.font_bold);
    } else {
        draw_text(canvas, width, height, x, y, text, color);
    }
}

pub(crate) fn text_pixel_width(text: &str, scale: u32) -> u32 {
    // Bitmap labels have one 8x8 cell per EXTENDED GRAPHEME. A flag,
    // combining sequence or ZWJ emoji must never consume several painted
    // replacement cells while the visual hit region assumes one character.
    // This is fallback cell layout, not OpenType shaping or BiDi support.
    u32::try_from(text.graphemes(true).count())
        .unwrap_or(u32::MAX)
        .saturating_mul(8_u32.saturating_mul(scale))
}

/// Use measured glyph advances for native Luna rather than assumed 8px cells.
/// Other rices deliberately retain their historical bitmap layout.
pub(crate) fn rice_text_width(text: &str, style: &PanelStyle) -> u32 {
    if style.has(crate::recipe::Feature::TypographyProportionalUi) {
        if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
            return font.measure_text(text);
        }
    }
    text_pixel_width(text, style.font_scale)
}

/// Rows from the text origin down to the baseline: a mark under a letter
/// belongs just below.
pub(crate) fn rice_text_height(style: &PanelStyle) -> u32 {
    match style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        Some(font) => font.size_px(),
        None => 8 * style.font_scale,
    }
}

/// Measure `text` at an explicit logical pixel size (vector font when present).
pub(crate) fn rice_text_width_sized(text: &str, px: f32, style: &PanelStyle) -> u32 {
    if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        return font.measure_sized(px, text);
    }
    let zoom = (px / 8.0).round().max(1.0) as u32;
    text_pixel_width(text, zoom)
}

/// Paint `text` crisply at an explicit logical pixel size (falls back to zoomed
/// bitmap text only when no vector font is loaded).
#[allow(clippy::too_many_arguments)]
pub(crate) fn draw_rice_text_sized(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    px: f32,
    text: &str,
    color: u32,
    style: &PanelStyle,
) {
    if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        font.draw_sized(canvas, width, height, x, y, px, text, color);
        return;
    }
    let zoom = (px / 8.0).round().max(1.0) as u32;
    crate::raster::with_paint_zoom(zoom, || {
        draw_bitmap_text(
            canvas,
            width / zoom,
            height / zoom,
            x / zoom,
            y / zoom,
            text,
            color,
            1,
            style.font_bold,
        );
    });
}

/// Constrain labels to their actual task/menu hit rectangles, preserving
/// extended grapheme clusters (UAX #29) rather than only UTF-8 scalar values.
/// This prevents dangling accents, half of a regional flag or a partial ZWJ
/// emoji after elision. Pixel drawing/shaping remains the font renderer's job.
pub(crate) fn fit_rice_text(label: &str, available: u32, style: &PanelStyle) -> String {
    if rice_text_width(label, style) <= available {
        return label.to_owned();
    }
    let suffix = "…";
    let suffix_width = rice_text_width(suffix, style);
    if available < suffix_width {
        return String::new();
    }
    // With a proportional face, measuring graphemes independently loses
    // kerning across their boundaries (including the final ellipsis). Use
    // the font's exact advance model in a single linear pass instead.
    if style.has(crate::recipe::Feature::TypographyProportionalUi) {
        if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
            let end = font.fitting_prefix_end(label, available, '…');
            let mut fitted = String::with_capacity(end + suffix.len());
            fitted.push_str(&label[..end]);
            fitted.push_str(suffix);
            return fitted;
        }
    }
    let mut clipped = String::new();
    let mut width = 0_u32;
    for cluster in UnicodeSegmentation::graphemes(label, true) {
        let next = rice_text_width(cluster, style);
        if width.saturating_add(next) > available - suffix_width {
            break;
        }
        width = width.saturating_add(next);
        clipped.push_str(cluster);
    }
    clipped.push_str(suffix);
    clipped
}

/// Break `text` at spaces into at most `max_lines` lines that each fit
/// `available` pixels. A word wider than a line is elided, and so is the last
/// line when the text still does not fit, so nothing is ever cut silently or
/// drawn outside its box.
pub(crate) fn wrap_rice_text(
    text: &str,
    available: u32,
    max_lines: usize,
    style: &PanelStyle,
) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    if max_lines == 0 {
        return lines;
    }
    let mut words = text.split_whitespace().peekable();
    while words.peek().is_some() {
        if lines.len() + 1 == max_lines {
            // The last permitted line takes everything that is left.
            let rest = words.collect::<Vec<_>>().join(" ");
            lines.push(fit_rice_text(&rest, available, style));
            return lines;
        }
        let mut line = String::new();
        while let Some(word) = words.peek() {
            let candidate = if line.is_empty() {
                (*word).to_owned()
            } else {
                format!("{line} {word}")
            };
            if rice_text_width(&candidate, style) <= available {
                line = candidate;
                words.next();
            } else {
                break;
            }
        }
        if line.is_empty() {
            // A single word wider than the line.
            let word = words.next().unwrap_or_default();
            line = fit_rice_text(word, available, style);
        }
        lines.push(line);
    }
    lines
}

/// Fit a label into a historical menu budget of `cells` bitmap cells (8 px x
/// font scale each). Every menu/popup/desktop surface that used to hard-cut
/// with `.chars().take(n)` goes through this ONE helper so overflow always
/// ends in an ellipsis instead of silently losing the tail. A label that
/// already fits is returned byte-for-byte unchanged, so existing rices keep
/// their pixels. Accessible names never pass through here.
pub(crate) fn fit_cells(label: &str, cells: u32, style: &PanelStyle) -> String {
    fit_rice_text(
        label,
        cells
            .saturating_mul(8)
            .saturating_mul(style.font_scale.max(1)),
        style,
    )
}

pub(crate) fn draw_rice_text(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    text: &str,
    color: u32,
    style: &PanelStyle,
) {
    if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        font.draw(canvas, width, height, x, y, text, color, style.font_bold);
        return;
    }
    draw_bitmap_text(
        canvas,
        width,
        height,
        x,
        y,
        text,
        color,
        style.font_scale,
        style.font_bold,
    );
}

/// Paint `text` in paragraph direction `base` with the rice's face.
#[allow(clippy::too_many_arguments)]
pub(crate) fn draw_rice_text_dir(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    text: &str,
    base: BaseDirection,
    color: u32,
    style: &PanelStyle,
) {
    if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        font.draw_dir(
            canvas,
            width,
            height,
            x,
            y,
            text,
            base,
            color,
            style.font_bold,
        );
        return;
    }
    draw_bitmap_text_dir(
        canvas,
        width,
        height,
        x,
        y,
        text,
        base,
        color,
        style.font_scale,
        style.font_bold,
    );
}

/// Painted geometry of one line in the face `draw_rice_text_dir` uses: the
/// shaped/proportional native font, or one bitmap cell per grapheme.
pub(crate) fn rice_line_layout(text: &str, base: BaseDirection, style: &PanelStyle) -> LineLayout {
    if let Some(font) = style.native_art.as_ref().and_then(|art| art.font.as_ref()) {
        return font.line_layout(text, base);
    }
    let scale = style.font_scale;
    LineLayout::from_visual_measure(text, base, |visual| text_pixel_width(visual, scale))
}

/// Paint an already fitted single-line label inside `[left, right)`,
/// aligned to its paragraph's *start* edge: left for LTR, right (trailing)
/// for an RTL paragraph. `base` should be resolved from the complete label
/// (UAX #9 P2/P3) so a truncated prefix keeps the label's direction; its
/// logical-end ellipsis then paints at the visual left of an RTL label.
/// LTR labels are painted exactly as `draw_rice_text` at `left`.
#[allow(clippy::too_many_arguments)]
pub(crate) fn draw_rice_text_in(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    (left, right): (u32, u32),
    y: u32,
    text: &str,
    base: BaseDirection,
    color: u32,
    style: &PanelStyle,
) {
    let base = base.resolve(text);
    if base == BaseDirection::Ltr {
        draw_rice_text_dir(canvas, width, height, left, y, text, base, color, style);
        return;
    }
    let line = rice_line_layout(text, base, style);
    let x = left.saturating_add(line.align_offset(right.saturating_sub(left)));
    draw_rice_text_dir(canvas, width, height, x, y, text, base, color, style);
}

/// The direction a label keeps when painted in a fitted (truncated) form.
pub(crate) fn label_direction(label: &str) -> BaseDirection {
    BaseDirection::Auto.resolve(label)
}

pub(crate) fn draw_bitmap_text(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    text: &str,
    color: u32,
    scale: u32,
    bold: bool,
) {
    draw_bitmap_text_dir(
        canvas,
        width,
        height,
        x,
        y,
        text,
        BaseDirection::Auto,
        color,
        scale,
        bold,
    );
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn draw_bitmap_text_dir(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    text: &str,
    base: BaseDirection,
    color: u32,
    scale: u32,
    bold: bool,
) {
    let visual = crate::bidi_layout::visual_order_dir(text, base);
    for (offset, cluster) in visual.graphemes(true).enumerate() {
        // The 8x8 table has no combining/ligature shaping. Never paint one
        // misleading '?' per scalar in a user-perceived glyph or detach a
        // combining mark. Unsupported clusters show ONE replacement cell;
        // single scalar Latin/Greek/Hiragana retain byte-identical sprites.
        // CRLF is one UAX #29 cluster, but remains control text. It must
        // never accidentally become a visible '?' after grapheme grouping.
        if cluster.chars().any(char::is_control) {
            continue;
        }
        let mut letters = cluster.chars();
        let first = letters.next();
        let single = first.filter(|_| letters.next().is_none());
        let bitmap = if single == Some(ELLIPSIS) {
            Some(ELLIPSIS_SPRITE)
        } else {
            single
                .and_then(|letter| {
                    BASIC_FONTS
                        .get(letter)
                        .or_else(|| LATIN_FONTS.get(letter))
                        .or_else(|| GREEK_FONTS.get(letter))
                        .or_else(|| HIRAGANA_FONTS.get(letter))
                        .or_else(|| MISC_FONTS.get(letter))
                })
                .or_else(|| BASIC_FONTS.get('?'))
        };
        let Some(bitmap) = bitmap else {
            continue;
        };
        let origin = x.saturating_add((offset as u32).saturating_mul(8_u32.saturating_mul(scale)));
        for (row, bits) in bitmap.iter().enumerate() {
            for column in 0..8_u32 {
                if *bits & (1_u8 << column) != 0 {
                    fill_rect(
                        canvas,
                        width,
                        height,
                        origin.saturating_add(column * scale),
                        y.saturating_add(row as u32 * scale),
                        scale + u32::from(bold && column < 7),
                        scale,
                        color,
                    );
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wrapping_breaks_at_spaces_and_never_exceeds_its_box() {
        let style = crate::recipe::load("classic").unwrap();
        let cell = |text: &str| rice_text_width(text, &style);
        // 8 px cells: 80 px hold ten characters.
        assert_eq!(wrap_rice_text("short", 80, 2, &style), ["short"]);
        assert_eq!(
            wrap_rice_text("aaaa bbbb cccc", 80, 2, &style),
            ["aaaa bbbb", "cccc"]
        );
        // The last permitted line is elided instead of overflowing.
        let long = wrap_rice_text("aaaa bbbb cccc dddd eeee ffff", 80, 2, &style);
        assert_eq!(long.len(), 2);
        assert!(long[1].ends_with('…'), "{long:?}");
        assert!(long.iter().all(|line| cell(line) <= 80), "{long:?}");
        // A single over-long word is elided, never drawn past the edge.
        let word = wrap_rice_text("Nummernschildverwaltung", 80, 3, &style);
        assert!(word.iter().all(|line| cell(line) <= 80), "{word:?}");
        assert!(wrap_rice_text("", 80, 2, &style).is_empty());
        assert!(wrap_rice_text("x", 80, 0, &style).is_empty());
    }

    #[test]
    fn rtl_bitmap_raster_follows_unicode_runs_without_split_clusters() {
        // Bitmap glyphs are available for ASCII; compare a mixed label
        // against its Unicode BiDi visual order at the pixel level.
        let logical = "אבגabc";
        let visual = crate::bidi_layout::visual_order(logical);
        assert_eq!(visual, "abcגבא");
        let mut actual = vec![0_u8; 6 * 8 * 8 * 4];
        let mut reference = actual.clone();
        draw_bitmap_text(&mut actual, 48, 8, 0, 0, logical, 0xffff_ffff, 1, false);
        // Hebrew is unsupported in this 8x8 table: exactly three '?' cells,
        // after the Latin run, without affecting existing Latin glyphs.
        draw_bitmap_text(&mut reference, 48, 8, 0, 0, "abc???", 0xffff_ffff, 1, false);
        assert_eq!(actual, reference);
        assert_eq!(text_pixel_width(logical, 1), 48);
    }

    #[test]
    fn glyph_widths_count_complete_graphemes_not_utf8_bytes_or_scalars() {
        assert_eq!(text_pixel_width("Aéλ", 2), 48);
        assert_eq!(text_pixel_width("a\u{301}👩‍💻🇩🇪", 2), 48);
        assert_eq!(text_pixel_width("", 2), 0);
        assert_eq!(text_pixel_width("A", u32::MAX), u32::MAX);
    }

    #[test]
    fn bitmap_fallback_has_exactly_one_cell_for_multi_scalar_graphemes() {
        let text = "A👩‍💻🇩🇪a\u{301}V";
        assert_eq!(text_pixel_width(text, 1), 40);
        let mut actual = vec![0_u8; 40 * 8 * 4];
        let mut expected = actual.clone();
        draw_bitmap_text(&mut actual, 40, 8, 0, 0, text, 0xffff_ffff, 1, false);
        draw_bitmap_text(&mut expected, 40, 8, 0, 0, "A???V", 0xffff_ffff, 1, false);
        assert_eq!(actual, expected, "Fallback and hit-measurement disagree");
        assert!(actual.iter().any(|&value| value != 0));
    }

    #[test]
    fn joined_control_cluster_remains_blank_not_a_visible_replacement() {
        let mut actual = vec![0_u8; 24 * 8 * 4];
        let mut expected = actual.clone();
        draw_bitmap_text(&mut actual, 24, 8, 0, 0, "A\r\nB", 0xffff_ffff, 1, false);
        draw_bitmap_text(&mut expected, 24, 8, 0, 0, "A B", 0xffff_ffff, 1, false);
        assert_eq!(actual, expected);
        assert_eq!(text_pixel_width("A\r\nB", 1), 24);
    }

    #[test]
    fn long_labels_fit_without_splitting_unicode_or_allocating_per_glyph() {
        let classic = crate::recipe::load("classic").expect("built-in classic recipe");
        let cell = 8 * classic.font_scale;
        assert_eq!(fit_rice_text("ÄBC", cell * 2, &classic), "Ä…");
        assert_eq!(fit_rice_text("ÄBC", cell - 1, &classic), "");
        assert_eq!(fit_rice_text("ÄB", cell * 2, &classic), "ÄB");
    }

    #[test]
    fn ellipsis_does_not_cut_accent_zwj_emoji_or_regional_flag_pairs() {
        let classic = crate::recipe::load("classic").unwrap();
        let cell = 8 * classic.font_scale;
        // Fitting a base character while cutting away its combining mark
        // would produce visibly incomplete user-facing text.
        assert_eq!(fit_rice_text("a\u{301}bc", cell, &classic), "…");
        assert_eq!(fit_rice_text("a\u{301}bc", cell * 2, &classic), "a\u{301}…");
        assert_eq!(
            fit_rice_text("a\u{301}bc", cell * 3, &classic),
            "a\u{301}bc"
        );
        // One fallback glyph = one measured cell, without splitting or
        // spraying question marks across the neighboring control.
        assert_eq!(fit_rice_text("👩‍💻 task", cell * 2, &classic), "👩‍💻…");
        assert_eq!(fit_rice_text("🇩🇪 done", cell * 2, &classic), "🇩🇪…");
        assert_eq!(fit_rice_text("👍🏽 done", cell * 2, &classic), "👍🏽…");
        assert_eq!(fit_rice_text("ABC", cell * 3, &classic), "ABC");
        assert_eq!(fit_rice_text("A長い", cell * 2, &classic), "A…");
    }

    #[test]
    fn bitmap_cell_budget_ends_in_one_ellipsis_cell_and_keeps_fitting_labels() {
        let mut style = crate::recipe::load("classic").unwrap();
        for scale in [1, 2] {
            style.font_scale = scale;
            assert_eq!(fit_cells("Terminal", 8, &style), "Terminal");
            assert_eq!(fit_cells("Terminals", 8, &style), "Termina…");
            assert_eq!(fit_cells("Terminals", 1, &style), "…");
            assert_eq!(fit_cells("Terminals", 0, &style), "");
            // Graphemes, not scalars: a flag is one cell and is never split.
            assert_eq!(fit_cells("🇩🇪🇩🇪🇩🇪", 2, &style), "🇩🇪…");
            assert!(
                text_pixel_width(&fit_cells("Network settings", 6, &style), scale) <= 6 * 8 * scale
            );
        }
    }

    #[test]
    fn ellipsis_paints_three_dots_in_the_bitmap_face_not_a_question_mark() {
        let mut dots = vec![0_u8; 8 * 8 * 4];
        let mut question = dots.clone();
        draw_bitmap_text(&mut dots, 8, 8, 0, 0, "…", 0xffff_ffff, 1, false);
        draw_bitmap_text(&mut question, 8, 8, 0, 0, "?", 0xffff_ffff, 1, false);
        assert_ne!(dots, question);
        let lit = |row: usize, column: usize| dots[(row * 8 + column) * 4..][..4] != [0; 4];
        for column in [0, 3, 6] {
            assert!(lit(5, column) && lit(6, column));
        }
        assert_eq!(dots.chunks_exact(4).filter(|p| **p != [0; 4]).count(), 6);
    }

    #[test]
    fn proportional_fit_uses_actual_kerning_including_the_ellipsis() {
        let mut luna = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        luna.native_art =
            Some(crate::style_art::load(luna.artwork.as_ref().unwrap(), luna.font_scale).unwrap());
        for label in [
            "AVATAR Tomorrow",
            "To AVA",
            "a\u{301} and AV",
            "🇩🇪 Done",
            "👩‍💻 Workspace",
            "WWW iii",
        ] {
            for available in 0..=rice_text_width(label, &luna) {
                let actual = fit_rice_text(label, available, &luna);
                // Independent brute-force oracle: fit the *entire* painted
                // prefix plus suffix, not the sum of individual advances.
                let expected = if rice_text_width(label, &luna) <= available {
                    label.to_string()
                } else if rice_text_width("…", &luna) > available {
                    String::new()
                } else {
                    let mut best = "…".to_string();
                    let mut prefix = String::new();
                    for grapheme in UnicodeSegmentation::graphemes(label, true) {
                        prefix.push_str(grapheme);
                        let candidate = format!("{prefix}…");
                        if rice_text_width(&candidate, &luna) <= available {
                            best = candidate;
                        }
                    }
                    best
                };
                assert_eq!(actual, expected, "{label:?} in {available}px");
                assert!(rice_text_width(&actual, &luna) <= available);
            }
        }
    }

    #[test]
    fn rtl_labels_align_to_the_trailing_edge_with_the_ellipsis_at_the_left() {
        let mut luna = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        luna.native_art =
            Some(crate::style_art::load(luna.artwork.as_ref().unwrap(), luna.font_scale).unwrap());
        let (width, height) = (160_u32, 24_u32);
        let paint = |text: &str, base: BaseDirection| {
            let mut canvas = vec![0_u8; (width * height * 4) as usize];
            draw_rice_text_in(
                &mut canvas,
                width,
                height,
                (10, 150),
                4,
                text,
                base,
                0xffff_ffff,
                &luna,
            );
            canvas
        };
        let ink = |canvas: &[u8]| {
            let columns: Vec<u32> = (0..width)
                .filter(|&x| (0..height).any(|y| canvas[((y * width + x) * 4 + 3) as usize] != 0))
                .collect();
            (columns[0], *columns.last().unwrap())
        };
        // LTR labels are byte-identical to the historical left-aligned paint.
        let mut legacy = vec![0_u8; (width * height * 4) as usize];
        draw_rice_text(
            &mut legacy,
            width,
            height,
            10,
            4,
            "Taskbar",
            0xffff_ffff,
            &luna,
        );
        assert_eq!(paint("Taskbar", BaseDirection::Auto), legacy);
        // An RTL paragraph ends at the right edge of its box.
        let hebrew = paint("שלום", BaseDirection::Auto);
        let (left, right) = ink(&hebrew);
        assert!(
            (147..=150).contains(&right) && left > 60,
            "ink {left}..{right}"
        );
        // A fitted RTL label cuts its logical end; the ellipsis is painted
        // at the visual left and the logical start stays at the right edge.
        let label = "שלום עולם ומלואו";
        let fitted = fit_rice_text(label, 60, &luna);
        assert!(
            fitted.ends_with('…') && fitted.starts_with("של"),
            "{fitted}"
        );
        let base = label_direction(label);
        assert_eq!(base, BaseDirection::Rtl);
        assert!(crate::bidi_layout::visual_order_dir(&fitted, base).starts_with('…'));
        let (left, right) = ink(&paint(&fitted, base));
        assert!(
            (147..=150).contains(&right) && left >= 88,
            "ink {left}..{right}"
        );
        // A truncated RTL label that lost every strong letter keeps the
        // label's direction instead of flipping to LTR.
        let digits = "123 שלום";
        assert_eq!(label_direction(digits), BaseDirection::Rtl);
        let shown = "123 …";
        let (_, right) = ink(&paint(shown, label_direction(digits)));
        assert!(right >= 147, "forced RTL stays right-aligned");
        assert_eq!(
            ink(&paint(shown, BaseDirection::Auto)).0,
            10,
            "Auto would be LTR"
        );
    }

    #[test]
    fn unsupported_glyphs_have_visible_bitmap_fallback_and_clipping() {
        let mut frame = vec![0_u8; 8 * 8 * 4];
        draw_bitmap_text(&mut frame, 8, 8, 0, 0, "🦀", 0xff12_3456, 1, false);
        assert!(frame.chunks_exact(4).any(|pixel| pixel != [0, 0, 0, 0]));
        // Text partly or completely outside the surface must be harmless.
        draw_bitmap_text(&mut frame, 8, 8, u32::MAX, 0, "Long", 0xffff_ffff, 1, false);
    }
}
