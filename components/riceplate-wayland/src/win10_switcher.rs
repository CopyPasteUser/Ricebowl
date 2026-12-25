//! Windows 10 window switcher: a dark field in the middle of the screen with
//! one card per window, icon and title above its picture, a white outline
//! around the selected one. The taskbar card uses the same cards.

use std::rc::Rc;

use crate::{
    app_icons,
    desktop_art::{self, Set},
    raster::{blit_rgba_px, fill_rect, scaled_rect},
    recipe::PanelStyle,
    text_render::{draw_rice_text, fit_rice_text},
    window_preview::Preview,
};

pub(crate) const PAD: u32 = 24;
const GAP: u32 = 12;
const INSET: u32 = 10;
const HEAD: u32 = 28;
const ICON: u32 = 16;
const BIG_ICON: u32 = 48;
const OUTLINE: u32 = 2;
/// Height of the pictures: as large as fits, never below the last value.
const HEIGHTS: [u32; 6] = [180, 156, 132, 108, 90, 72];

#[derive(Debug, Clone)]
pub(crate) struct Card {
    pub app_id: String,
    pub title: String,
    pub preview: Option<Rc<Preview>>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Rect {
    pub x: u32,
    pub y: u32,
    pub w: u32,
    pub h: u32,
}

#[derive(Debug, Clone)]
pub(crate) struct Grid {
    pub size: (u32, u32),
    pub cards: Vec<Card>,
    pub rects: Vec<Rect>,
}

pub(crate) struct Look {
    pub back: u32,
    pub ink: u32,
    pub outline: u32,
}

impl Look {
    /// The switcher is dark in both modes, like the original.
    pub fn switcher() -> Self {
        Self {
            // 90 percent black-grey, premultiplied.
            back: 0xe61b_1b1b,
            ink: 0xffff_ffff,
            outline: 0xffff_ffff,
        }
    }
}

fn rows(cards: &[Card], height: u32, width: u32) -> Vec<Vec<u32>> {
    let mut rows: Vec<Vec<u32>> = vec![Vec::new()];
    let mut used = 0;
    for card in cards {
        let picture = match &card.preview {
            Some(p) => height * p.width / p.height.max(1),
            None => height * 4 / 3,
        };
        let card_width = (picture.clamp(height * 3 / 4, height * 9 / 5) + INSET * 2).min(width);
        let more = used + if used == 0 { 0 } else { GAP } + card_width;
        if more > width && used > 0 {
            rows.push(Vec::new());
            used = card_width;
        } else {
            used = more;
        }
        rows.last_mut().expect("one row").push(card_width);
    }
    rows
}

/// Height of a field with one row of cards.
pub(crate) fn row_height(picture: u32, pad: u32) -> u32 {
    pad * 2 + HEAD + picture + INSET * 2
}

impl Grid {
    /// Cards in reading order inside `limit`, with the largest pictures that
    /// fit. Cards that would leave the screen are dropped.
    pub fn new(mut cards: Vec<Card>, limit: (u32, u32), tallest: u32, pad: u32) -> Self {
        let room = limit.0.saturating_sub(pad * 2).max(1);
        let card_height = |height: u32| HEAD + height + INSET * 2;
        let total =
            |count: usize, height: u32| pad * 2 + count as u32 * (card_height(height) + GAP) - GAP;
        let heights = || HEIGHTS.into_iter().filter(|height| *height <= tallest);
        let height = heights()
            .find(|height| total(rows(&cards, *height, room).len(), *height) <= limit.1)
            .unwrap_or(HEIGHTS[HEIGHTS.len() - 1]);
        let mut rows = rows(&cards, height, room);
        while rows.len() > 1 && total(rows.len(), height) > limit.1 {
            rows.pop();
        }
        cards.truncate(rows.iter().map(Vec::len).sum());
        let line = |row: &Vec<u32>| row.iter().sum::<u32>() + GAP * (row.len() as u32).max(1) - GAP;
        let widest = rows.iter().map(line).max().unwrap_or(0);
        let mut rects = Vec::with_capacity(cards.len());
        for (index, row) in rows.iter().enumerate() {
            let mut x = pad;
            for &w in row {
                rects.push(Rect {
                    x,
                    y: pad + index as u32 * (card_height(height) + GAP),
                    w,
                    h: card_height(height),
                });
                x += w + GAP;
            }
        }
        Self {
            size: (widest + pad * 2, total(rows.len(), height)),
            cards,
            rects,
        }
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<usize> {
        self.rects.iter().position(|rect| {
            (f64::from(rect.x)..f64::from(rect.x + rect.w)).contains(&x)
                && (f64::from(rect.y)..f64::from(rect.y + rect.h)).contains(&y)
        })
    }

    /// The card above or below `from`, nearest in the horizontal direction.
    pub fn vertical(&self, from: usize, down: bool) -> Option<usize> {
        let here = *self.rects.get(from)?;
        let beside = |rect: &Rect| (rect.x + rect.w / 2).abs_diff(here.x + here.w / 2);
        self.rects
            .iter()
            .enumerate()
            .filter(|(_, rect)| {
                if down {
                    rect.y > here.y
                } else {
                    rect.y < here.y
                }
            })
            .min_by_key(|(_, rect)| (rect.y.abs_diff(here.y), beside(rect)))
            .map(|(index, _)| index)
    }
}

pub(crate) fn paint(
    canvas: &mut [u8],
    grid: &Grid,
    selected: Option<usize>,
    look: &Look,
    style: &PanelStyle,
) {
    let (w, h) = grid.size;
    canvas.fill(0);
    fill_rect(canvas, w, h, 0, 0, w, h, look.back);
    let text_h = 8 * style.font_scale.max(1);
    for (index, (card, rect)) in grid.cards.iter().zip(&grid.rects).enumerate() {
        if selected == Some(index) {
            let (x, y) = (rect.x - OUTLINE - 2, rect.y - OUTLINE - 2);
            let (rw, rh) = (rect.w + 2 * OUTLINE + 4, rect.h + 2 * OUTLINE + 4);
            let mut line = |x, y, w2, h2| fill_rect(canvas, w, h, x, y, w2, h2, look.outline);
            line(x, y, rw, OUTLINE);
            line(x, y + rh - OUTLINE, rw, OUTLINE);
            line(x, y, OUTLINE, rh);
            line(x + rw - OUTLINE, y, OUTLINE, rh);
        }
        let mut icon = |x, y, edge| paint_icon(canvas, (w, h), (x, y, edge), &card.app_id);
        let left = rect.x + INSET;
        icon(left, rect.y + INSET + (HEAD - ICON) / 2 - 4, ICON);
        let field = Rect {
            x: left,
            y: rect.y + INSET + HEAD,
            w: rect.w - INSET * 2,
            h: rect.h - INSET * 2 - HEAD,
        };
        match &card.preview {
            Some(preview) => {
                let place = fit((preview.width, preview.height), field);
                let target = scaled_rect(place.x, place.y, place.w, place.h);
                let (_, _, pw, ph) = scaled_rect(0, 0, w, h);
                let source = (preview.width, preview.height);
                blit_rgba_px(canvas, (pw, ph), target, source, |x, y| preview.pixel(x, y));
            }
            None => {
                let edge = BIG_ICON.min(field.h);
                let x = field.x + field.w.saturating_sub(edge) / 2;
                icon(x, field.y + (field.h - edge) / 2, edge);
            }
        }
        let text_x = left + ICON + 8;
        let title = fit_rice_text(
            &card.title,
            (rect.x + rect.w).saturating_sub(text_x + INSET),
            style,
        );
        let text_y = rect.y + INSET + (HEAD.saturating_sub(text_h)) / 2;
        draw_rice_text(canvas, w, h, text_x, text_y, &title, look.ink, style);
    }
}

/// The application's own icon, else the plain window of the taskbar.
fn paint_icon(canvas: &mut [u8], size: (u32, u32), (x, y, edge): (u32, u32, u32), app_id: &str) {
    let rect = scaled_rect(x, y, edge, edge);
    let Some(icon) = app_icons::sized_bitmap(app_id, rect.2.clamp(16, 128)) else {
        return desktop_art::paint_icon(canvas, size, Set::Ten, "app", (x, y, edge));
    };
    let (_, _, width, height) = scaled_rect(0, 0, size.0, size.1);
    let source = (icon.size, icon.size);
    blit_rgba_px(canvas, (width, height), rect, source, |x, y| {
        let at = ((y * icon.size + x) * 4) as usize;
        icon.rgba
            .get(at..at + 4)
            .map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
    });
}

/// `source` inside `field`, centred, with its own shape.
fn fit(source: (u32, u32), field: Rect) -> Rect {
    let (sw, sh) = (source.0.max(1), source.1.max(1));
    let (w, h) = if sw * field.h >= sh * field.w {
        (field.w, (sh * field.w / sw).max(1))
    } else {
        ((sw * field.h / sh).max(1), field.h)
    };
    Rect {
        x: field.x + (field.w - w) / 2,
        y: field.y + (field.h - h) / 2,
        w,
        h,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cards(count: usize) -> Vec<Card> {
        (0..count)
            .map(|index| Card {
                app_id: format!("app{index}"),
                title: format!("Window {index}"),
                preview: None,
            })
            .collect()
    }

    #[test]
    fn every_card_stays_on_the_screen_and_apart() {
        for count in 1..=10 {
            for limit in [(1280, 680), (800, 500), (640, 400)] {
                let grid = Grid::new(cards(count), limit, 180, PAD);
                assert!(grid.size.0 <= limit.0 && grid.size.1 <= limit.1);
                assert_eq!(grid.cards.len(), grid.rects.len());
                for (index, a) in grid.rects.iter().enumerate() {
                    assert!(a.x + a.w + PAD <= grid.size.0 && a.y + a.h + PAD <= grid.size.1);
                    for b in &grid.rects[index + 1..] {
                        assert!(a.x + a.w <= b.x || a.y + a.h <= b.y || b.x + b.w <= a.x);
                    }
                }
            }
        }
        assert_eq!(Grid::new(cards(10), (1280, 680), 180, PAD).cards.len(), 10);
    }

    #[test]
    fn pointer_and_arrow_keys_find_the_cards() {
        let grid = Grid::new(cards(10), (1280, 680), 180, PAD);
        for (index, rect) in grid.rects.iter().enumerate() {
            let middle = (
                f64::from(rect.x + rect.w / 2),
                f64::from(rect.y + rect.h / 2),
            );
            assert_eq!(grid.hit(middle.0, middle.1), Some(index));
        }
        assert_eq!(grid.hit(1.0, 1.0), None);
        let below = grid.vertical(0, true).expect("second row");
        assert!(grid.rects[below].y > grid.rects[0].y);
        assert_eq!(grid.rects[below].x, grid.rects[0].x);
        assert_eq!(grid.vertical(below, false), Some(0));
        assert_eq!(grid.vertical(0, false), None);
    }

    #[test]
    fn a_picture_keeps_its_shape_inside_the_card() {
        let field = Rect {
            x: 10,
            y: 10,
            w: 200,
            h: 100,
        };
        let wide = fit((400, 100), field);
        assert_eq!((wide.x, wide.y, wide.w, wide.h), (10, 35, 200, 50));
        let tall = fit((50, 100), field);
        assert_eq!((tall.x, tall.y, tall.w, tall.h), (85, 10, 50, 100));
    }
}
