//! XP Luna taskbar window preview card (hover or keyboard focus).
//!
//! # What this is, and what it is not
//!
//! This is an honest **information card**, not a live thumbnail. The platform
//! does not allow real per-window thumbnails here:
//!
//! * labwc 0.7.1 and 0.7.2 (both on wlroots 0.17) advertise neither
//!   `ext_foreign_toplevel_list_v1`, nor `ext_image_copy_capture_manager_v1`,
//!   nor `ext_foreign_toplevel_image_capture_source_manager_v1`.
//! * `zwlr_screencopy_manager_v1` and `zwlr_export_dmabuf_manager_v1` capture
//!   whole outputs (screencopy also a rectangle of one output). Neither names
//!   a toplevel, so a "preview" cut from them would show whatever is on top of
//!   the window (other windows, the panel, this very card) and nothing at all
//!   for a minimized one.
//! * `zwlr_foreign_toplevel_handle_v1` (which RicePlate does use) reports title,
//!   app id, output enter/leave and the maximized/minimized/active/fullscreen
//!   states; it has no geometry, no buffer and no urgency state.
//!
//! The card therefore shows only facts the compositor really reports: the full
//! window title, the application icon, the real state (active, minimized,
//! maximized) and, for a grouped task button, the number of windows with each
//! window's title and state. "Needs attention" is deliberately absent: the
//! protocol has no urgency state, and the card never invents one.
//!
//! The Windows 10 rice shows pictures instead (`window_preview.rs`): it cuts the
//! active window out of its output and keeps that copy, with the application
//! icon wherever no clean cut is possible.
//!
//! Everything here is pure policy plus painting into a caller-owned canvas.
//! The shell shows one card at a time on a one-shot timer and drops it on leave,
//! click or focus change; nothing runs while no card is open.

use crate::{
    app_icons,
    recipe::{self, PanelStyle},
    ui_language::Language,
};

/// Keyboard focus on a task button shows the card after this one-shot delay
/// (shorter than the pointer's, long enough not to flash while tabbing past).
pub const KEYBOARD_DELAY: std::time::Duration = std::time::Duration::from_millis(300);
/// Window rows shown for a group; the remainder is a "+N more" line.
pub const MAX_ROWS: usize = 6;
/// Characters of a window title kept (the shell already caps it at 256).
pub const MAX_TITLE_CHARS: usize = 120;
pub const MIN_WIDTH: u32 = 180;
pub const MAX_WIDTH: u32 = 340;
/// Below this an output cannot hold a readable card: show nothing.
pub const MIN_OUTPUT_WIDTH: u32 = 120;
const PAD_X: u32 = 8;
const PAD_Y: u32 = 6;
const ICON_GAP: u32 = 6;
const COLUMN_GAP: u32 = 12;
const MARKER_WIDTH: u32 = 3;

/// One window of a task group, as the compositor last reported it.
pub struct Window<'a> {
    pub title: &'a str,
    pub active: bool,
    pub minimized: bool,
    pub maximized: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Row {
    pub title: String,
    /// Translated state words; empty for a plain running window.
    pub state: String,
    pub active: bool,
    pub minimized: bool,
}

/// What the card says. Strings are already translated.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Card {
    pub app_id: String,
    /// Full title of the representative window.
    pub title: String,
    /// "Active", "Minimized", "Active, Maximized", "Running" or "3 windows".
    pub status: String,
    pub minimized: bool,
    /// Per-window rows; empty for a single window.
    pub rows: Vec<Row>,
    /// "+2 more" when the group has more than [`MAX_ROWS`] windows.
    pub more: Option<String>,
}

/// Replace control characters (a title may contain newlines), collapse runs of
/// whitespace and keep at most [`MAX_TITLE_CHARS`] characters.
pub fn clean_title(raw: &str) -> String {
    let mut out = String::new();
    let mut gap = false;
    for ch in raw.chars() {
        if ch.is_control() || ch.is_whitespace() {
            gap = !out.is_empty();
            continue;
        }
        if gap {
            out.push(' ');
            gap = false;
        }
        out.push(ch);
        if out.chars().count() >= MAX_TITLE_CHARS {
            break;
        }
    }
    out
}

fn display_title(language: Language, title: &str, app_id: &str) -> String {
    let title = clean_title(title);
    if !title.is_empty() {
        return title;
    }
    let app = clean_title(app_id);
    if !app.is_empty() {
        return app;
    }
    language.tr("Window").to_owned()
}

fn state_words(language: Language, window: &Window) -> String {
    let mut words = Vec::new();
    if window.minimized {
        words.push(language.tr("Minimized"));
    } else if window.active {
        words.push(language.tr("Active"));
    }
    if window.maximized {
        words.push(language.tr("Maximized"));
    }
    words.join(", ")
}

/// Build the card for one task group. `representative` indexes `windows` (the
/// window whose title the button shows). `None` when there is no window.
pub fn build(
    language: Language,
    app_id: &str,
    windows: &[Window],
    representative: usize,
) -> Option<Card> {
    let head = windows.get(representative).or_else(|| windows.first())?;
    let title = display_title(language, head.title, app_id);
    if windows.len() == 1 {
        let words = state_words(language, head);
        return Some(Card {
            app_id: app_id.to_owned(),
            title,
            status: if words.is_empty() {
                language.tr("Running").to_owned()
            } else {
                words
            },
            minimized: head.minimized,
            rows: Vec::new(),
            more: None,
        });
    }
    let rows = windows
        .iter()
        .take(MAX_ROWS)
        .map(|window| Row {
            title: display_title(language, window.title, app_id),
            state: state_words(language, window),
            active: window.active,
            minimized: window.minimized,
        })
        .collect();
    let hidden = windows.len().saturating_sub(MAX_ROWS);
    Some(Card {
        app_id: app_id.to_owned(),
        title,
        status: language.trf("{} windows", &[&windows.len()]),
        minimized: windows.iter().all(|window| window.minimized),
        rows,
        more: (hidden > 0).then(|| language.trf("+{} more", &[&hidden])),
    })
}

/// Logical height of one text line at a font scale.
pub fn line_height(font_scale: u32) -> u32 {
    8 * font_scale.max(1) + 10
}

fn header_height(line: u32) -> u32 {
    line.max(app_icons::SIZE + 2)
}

/// Logical card size for `max_width` (the output width), or `None` when the
/// output is too narrow. `measure` is the shell's text-width function.
pub fn size(
    card: &Card,
    line: u32,
    measure: &dyn Fn(&str) -> u32,
    max_width: u32,
) -> Option<(u32, u32)> {
    if max_width < MIN_OUTPUT_WIDTH {
        return None;
    }
    let mut content = PAD_X * 2 + app_icons::SIZE + ICON_GAP + measure(&card.title);
    content = content.max(PAD_X * 2 + measure(&card.status));
    for row in &card.rows {
        content = content.max(
            PAD_X * 2
                + MARKER_WIDTH
                + ICON_GAP
                + measure(&row.title)
                + if row.state.is_empty() {
                    0
                } else {
                    COLUMN_GAP + measure(&row.state)
                },
        );
    }
    if let Some(more) = &card.more {
        content = content.max(PAD_X * 2 + measure(more));
    }
    let upper = MAX_WIDTH.min(max_width);
    let width = content.clamp(MIN_WIDTH.min(upper), upper);
    let lines = 1 + card.rows.len() as u32 + u32::from(card.more.is_some());
    let height = PAD_Y * 2 + header_height(line) + lines * line + u32::from(!card.rows.is_empty());
    Some((width, height))
}

/// Horizontal centre of task button `index` in a panel `width` wide, from the
/// same layout the painter and the hit test use; `None` when that button is
/// scrolled out of view.
pub fn button_center(
    style: &PanelStyle,
    width: u32,
    tasks: usize,
    offset: usize,
    index: usize,
) -> Option<f64> {
    let placed = recipe::layout(style, width, tasks)
        .into_iter()
        .find(|item| item.widget == recipe::Widget::Tasks)?;
    let view = recipe::task_view(style, width, tasks, offset)?;
    if index < view.start || index >= view.start + view.slots || index >= tasks {
        return None;
    }
    let slot = (index - view.start) as u32;
    let consumed = slot * view.cell_width;
    let cell = if slot as usize + 1 == view.slots {
        view.content_width - consumed
    } else {
        view.cell_width
    };
    Some(f64::from(placed.x + consumed) + f64::from(cell) / 2.0)
}

const BACKGROUND: u32 = 0xffff_ffe1;
const BORDER: u32 = 0xff00_0000;
const TEXT: u32 = 0xff00_0000;
/// Contrast on the tooltip yellow is above 7:1.
const SECONDARY: u32 = 0xff40_4040;
/// About 5:1 on the tooltip yellow.
const MUTED: u32 = 0xff6d_6d6d;
const RULE: u32 = 0xffc8_c8a8;
const ACTIVE_MARKER: u32 = 0xff31_6ac5;

/// Paint the card into a `width` x `height` logical canvas (the caller sets
/// the paint scale). Text is fitted into the available width, never overlaps.
pub fn paint(canvas: &mut [u8], width: u32, height: u32, card: &Card, style: &PanelStyle) {
    use crate::{
        raster::fill_rect,
        text_render::{draw_rice_text, fit_rice_text, rice_text_width},
    };
    let line = line_height(style.font_scale);
    let text_h = 8 * style.font_scale.max(1);
    let centered = |top: u32, h: u32| top + h.saturating_sub(text_h) / 2;
    fill_rect(canvas, width, height, 0, 0, width, height, BORDER);
    fill_rect(
        canvas,
        width,
        height,
        1,
        1,
        width.saturating_sub(2),
        height.saturating_sub(2),
        BACKGROUND,
    );
    let mut y = PAD_Y;
    let head = header_height(line);
    app_icons::blit(
        canvas,
        width,
        PAD_X,
        y + head.saturating_sub(app_icons::SIZE) / 2,
        &app_icons::task_icon(&card.app_id),
    );
    let text_x = PAD_X + app_icons::SIZE + ICON_GAP;
    let title = fit_rice_text(&card.title, width.saturating_sub(text_x + PAD_X), style);
    draw_rice_text(
        canvas,
        width,
        height,
        text_x,
        centered(y, head),
        &title,
        if card.minimized { MUTED } else { TEXT },
        style,
    );
    y += head;
    let status = fit_rice_text(&card.status, width.saturating_sub(PAD_X * 2), style);
    draw_rice_text(
        canvas,
        width,
        height,
        PAD_X,
        centered(y, line),
        &status,
        SECONDARY,
        style,
    );
    y += line;
    if !card.rows.is_empty() {
        fill_rect(
            canvas,
            width,
            height,
            PAD_X,
            y,
            width.saturating_sub(PAD_X * 2),
            1,
            RULE,
        );
        y += 1;
    }
    for row in &card.rows {
        if row.active {
            fill_rect(
                canvas,
                width,
                height,
                PAD_X,
                y + 2,
                MARKER_WIDTH,
                line.saturating_sub(4),
                ACTIVE_MARKER,
            );
        }
        let state_w = if row.state.is_empty() {
            0
        } else {
            rice_text_width(&row.state, style)
        };
        let left = PAD_X + MARKER_WIDTH + ICON_GAP;
        let reserved = if state_w == 0 {
            0
        } else {
            state_w + COLUMN_GAP
        };
        let title = fit_rice_text(
            &row.title,
            width.saturating_sub(left + PAD_X + reserved),
            style,
        );
        let color = if row.minimized { MUTED } else { TEXT };
        draw_rice_text(
            canvas,
            width,
            height,
            left,
            centered(y, line),
            &title,
            color,
            style,
        );
        if state_w > 0 {
            draw_rice_text(
                canvas,
                width,
                height,
                width.saturating_sub(PAD_X + state_w),
                centered(y, line),
                &row.state,
                MUTED,
                style,
            );
        }
        y += line;
    }
    if let Some(more) = &card.more {
        let more = fit_rice_text(more, width.saturating_sub(PAD_X * 2), style);
        draw_rice_text(
            canvas,
            width,
            height,
            PAD_X,
            centered(y, line),
            &more,
            MUTED,
            style,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn win(title: &str, active: bool, minimized: bool, maximized: bool) -> Window<'_> {
        Window {
            title,
            active,
            minimized,
            maximized,
        }
    }

    fn luna() -> PanelStyle {
        recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap()
    }

    #[test]
    fn a_single_window_shows_its_full_title_and_real_state() {
        let long = "x".repeat(50);
        let card = build(
            Language::English,
            "foot",
            &[win(&long, true, false, false)],
            0,
        )
        .unwrap();
        assert_eq!(
            card.title, long,
            "the button truncates at 18; the card must not"
        );
        assert_eq!(card.status, "Active");
        assert!(card.rows.is_empty() && card.more.is_none());

        let idle = build(
            Language::English,
            "foot",
            &[win("t", false, false, false)],
            0,
        )
        .unwrap();
        assert_eq!(idle.status, "Running");
        let min = build(
            Language::English,
            "foot",
            &[win("t", false, true, false)],
            0,
        )
        .unwrap();
        assert_eq!((min.status.as_str(), min.minimized), ("Minimized", true));
        let both = build(Language::English, "foot", &[win("t", true, false, true)], 0).unwrap();
        assert_eq!(both.status, "Active, Maximized");
    }

    #[test]
    fn german_strings_come_from_the_catalog() {
        let card = build(
            Language::German,
            "foot",
            &[win("a", false, true, false), win("b", true, false, true)],
            1,
        )
        .unwrap();
        assert_eq!(card.status, "2 Fenster");
        assert_eq!(card.rows[0].state, "Minimiert");
        assert_eq!(card.rows[1].state, "Aktiv, Maximiert");
        let single = build(
            Language::German,
            "foot",
            &[win("a", false, false, false)],
            0,
        )
        .unwrap();
        assert_eq!(single.status, "Läuft");
    }

    #[test]
    fn a_group_lists_each_window_with_a_count_and_caps_the_rows() {
        let titles: Vec<String> = (1..=9).map(|n| format!("Doc {n}")).collect();
        let windows: Vec<Window> = titles
            .iter()
            .enumerate()
            .map(|(i, t)| win(t, i == 2, i == 0, false))
            .collect();
        let card = build(Language::English, "app", &windows, 2).unwrap();
        assert_eq!(card.title, "Doc 3");
        assert_eq!(card.status, "9 windows");
        assert_eq!(card.rows.len(), MAX_ROWS);
        assert_eq!(card.more.as_deref(), Some("+3 more"));
        assert!(card.rows[0].minimized && card.rows[2].active);
        assert!(!card.minimized, "a group is flat only when every window is");
        let flat = build(
            Language::English,
            "app",
            &[win("a", false, true, false), win("b", false, true, false)],
            0,
        )
        .unwrap();
        assert!(flat.minimized);
    }

    #[test]
    fn titles_are_sanitized_and_fall_back_to_app_id_then_window() {
        assert_eq!(clean_title("a\nb\t\u{7}c   d "), "a b c d");
        assert_eq!(
            clean_title(&"y".repeat(500)).chars().count(),
            MAX_TITLE_CHARS
        );
        let blank = build(
            Language::English,
            "org.x.App",
            &[win("  \n", false, false, false)],
            0,
        )
        .unwrap();
        assert_eq!(blank.title, "org.x.App");
        let none = build(Language::German, "", &[win("", false, false, false)], 0).unwrap();
        assert_eq!(none.title, "Fenster");
        assert!(build(Language::English, "x", &[], 0).is_none());
        // A stale representative index falls back to the first window.
        let stale = build(
            Language::English,
            "x",
            &[win("only", false, false, false)],
            7,
        )
        .unwrap();
        assert_eq!(stale.title, "only");
    }

    #[test]
    fn size_follows_the_text_and_stays_inside_the_output() {
        let measure = |s: &str| s.chars().count() as u32 * 7;
        let card = build(
            Language::English,
            "foot",
            &[win("short", true, false, false)],
            0,
        )
        .unwrap();
        let line = line_height(1);
        let (w, h) = size(&card, line, &measure, 1024).unwrap();
        assert_eq!(w, MIN_WIDTH, "short text gets the minimum width");
        assert_eq!(h, 12 + 18 + 18, "padding, header, one status line");
        let long = "z".repeat(100);
        let wide = build(
            Language::English,
            "foot",
            &[win(&long, false, false, false)],
            0,
        )
        .unwrap();
        assert_eq!(size(&wide, line, &measure, 1024).unwrap().0, MAX_WIDTH);
        assert_eq!(size(&wide, line, &measure, 200).unwrap().0, 200);
        assert!(size(&wide, line, &measure, 100).is_none());
        let group = build(
            Language::English,
            "foot",
            &(0..8)
                .map(|_| win("w", false, false, false))
                .collect::<Vec<_>>(),
            0,
        )
        .unwrap();
        let (_, gh) = size(&group, line, &measure, 1024).unwrap();
        assert_eq!(
            gh,
            12 + 18 + 18 + 1 + 6 * 18 + 18,
            "status, rule, six rows, +more"
        );
        // Larger font scale grows the lines, never overlaps them.
        assert!(size(&group, line_height(2), &measure, 1024).unwrap().1 > gh);
    }

    #[test]
    fn the_card_centers_on_the_button_for_both_primary_and_scrolled_views() {
        let style = luna();
        let placed = recipe::layout(&style, 1024, 3)
            .into_iter()
            .find(|item| item.widget == recipe::Widget::Tasks)
            .unwrap();
        let view = recipe::task_view(&style, 1024, 3, 0).unwrap();
        let first = button_center(&style, 1024, 3, 0, 0).unwrap();
        assert_eq!(
            first,
            f64::from(placed.x) + f64::from(view.cell_width) / 2.0
        );
        let second = button_center(&style, 1024, 3, 0, 1).unwrap();
        assert_eq!(second - first, f64::from(view.cell_width));
        assert!(
            button_center(&style, 1024, 3, 0, 3).is_none(),
            "no such button"
        );
        // A button scrolled out of the visible slots has no centre.
        let many = view.slots + 3;
        let shown = recipe::task_view(&style, 1024, many, 0).unwrap();
        assert!(button_center(&style, 1024, many, 0, many - 1).is_none());
        assert!(button_center(&style, 1024, many, 0, shown.start).is_some());
        assert!(button_center(&style, 1024, many, many, many - 1).is_some());
    }

    #[test]
    fn painting_stays_inside_the_canvas_and_draws_the_border() {
        let style = luna();
        let card = build(
            Language::English,
            "foot",
            &[
                win("one", true, false, false),
                win("two", false, true, false),
            ],
            0,
        )
        .unwrap();
        let measure = |s: &str| crate::text_render::rice_text_width(s, &style);
        let (w, h) = size(&card, line_height(style.font_scale), &measure, 1024).unwrap();
        let mut canvas = vec![0u8; (w * h * 4) as usize];
        paint(&mut canvas, w, h, &card, &style);
        let pixel = |x: u32, y: u32| {
            let at = ((y * w + x) * 4) as usize;
            u32::from_le_bytes([canvas[at], canvas[at + 1], canvas[at + 2], canvas[at + 3]])
        };
        assert_eq!(pixel(0, 0), BORDER);
        assert_eq!(pixel(w - 1, h - 1), BORDER);
        assert_eq!(pixel(w - 3, 3), BACKGROUND);
        // The active row's marker is the only blue in the left gutter.
        let marker = (0..h).filter(|&y| pixel(PAD_X, y) == ACTIVE_MARKER).count();
        assert!(marker > 0, "active window row has its marker");
    }
}
