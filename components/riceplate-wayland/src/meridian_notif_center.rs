//! Meridian Notification Center right drawer (Phase M7-3).
//!
//! Opens from the menu bar Clock, backed by the existing Mako/RicePop inbox
//! (`ricepop::run` + `luna_notifications::read`/`set_dnd`/`clear_all`).
//! - Privacy: `close()` wipes all notification text from memory.
//! - Honest states: loading, unavailable, error, empty ("No notifications").
//! - No widgets (roadmap §5 M7-3).

use crate::{
    luna_notifications::{self, Dnd},
    menu_chrome, meridian_cards, raster,
    recipe::{ColorScheme, PanelStyle},
    ricepop,
    text_render::{draw_rice_text, rice_text_width},
    ui_language::t,
    win10_action_center,
};

pub const DRAWER_WIDTH: u32 = 340;
const HEADER_H: u32 = 82;
const CARD_H: u32 = 66;
const CARD_GAP: u32 = 8;
const MAX_VISIBLE_CARDS: usize = 8;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DrawerHit {
    DndToggle,
    ClearAll,
    DismissActive(usize),
}

const GROUP_HEADER_H: u32 = 20;

/// One drawn row of the active list: a group heading or a notice card.
#[derive(Debug, Clone, PartialEq, Eq)]
enum Row {
    Header { app: String, count: usize, y: u32 },
    Card { idx: usize, y: u32 },
}

#[derive(Debug, Clone)]
pub struct NotifCenterState {
    pub width: u32,
    pub height: u32,
    pub card_state: luna_notifications::State,
    pub dnd_busy: bool,
    pub dnd_error: Option<&'static str>,
    pub active: Vec<ricepop::Notice>,
    pub history: Vec<ricepop::Notice>,
    pub owner_pid: Option<u32>,
    pub hovered: Option<DrawerHit>,
    /// Windows 10 Action Center below the list; `None` in every other rice.
    pub quick: Option<win10_action_center::Quick>,
}

impl NotifCenterState {
    pub fn new(height: u32) -> Self {
        Self {
            width: DRAWER_WIDTH,
            height: height.max(320),
            card_state: luna_notifications::State::Loading,
            dnd_busy: false,
            dnd_error: None,
            active: Vec::new(),
            history: Vec::new(),
            owner_pid: None,
            hovered: None,
            quick: None,
        }
    }

    fn header_height(&self) -> u32 {
        if self.quick.is_some() {
            48
        } else {
            HEADER_H
        }
    }

    /// The list ends here; quick actions own the rest.
    fn list_bottom(&self) -> u32 {
        let below = if self.quick.is_some() {
            win10_action_center::HEIGHT
        } else {
            0
        };
        self.height.saturating_sub(12 + below)
    }

    pub fn apply_snapshot(&mut self, snap: ricepop::Snapshot) {
        self.owner_pid = snap.owner_pid;
        self.active = snap.active;
        self.history = snap.history;
    }

    pub fn clear_private_text(&mut self) {
        self.active.clear();
        self.history.clear();
        self.owner_pid = None;
    }

    fn dnd_rect(&self) -> (u32, u32, u32, u32) {
        (14, 46, 176, 26)
    }

    fn clear_rect(&self) -> (u32, u32, u32, u32) {
        let top = if self.quick.is_some() { 11 } else { 46 };
        (self.width - 126, top, 112, 26)
    }

    fn dismiss_rect(&self, active_idx: usize) -> Option<(u32, u32, u32, u32)> {
        self.layout().into_iter().find_map(|row| match row {
            Row::Card { idx, y } if idx == active_idx => Some((self.width - 36, y + 8, 16, 16)),
            _ => None,
        })
    }

    /// Active notices grouped by app (first appearance order), a heading above every group
    /// of two or more. Returns what fits; the same list drives painting and hit testing.
    fn layout(&self) -> Vec<Row> {
        let mut order: Vec<(String, Vec<usize>)> = Vec::new();
        for (idx, notice) in self.active.iter().enumerate() {
            match order.iter_mut().find(|(app, _)| *app == notice.app_name) {
                Some((_, members)) => members.push(idx),
                None => order.push((notice.app_name.clone(), vec![idx])),
            }
        }
        let mut rows = Vec::new();
        let mut y = self.header_height() + 10 + if self.dnd_error.is_some() { 20 } else { 0 };
        let mut cards = 0;
        'groups: for (app, members) in order {
            let heading = members.len() >= 2;
            let needed = if heading { GROUP_HEADER_H } else { 0 } + CARD_H;
            if cards >= MAX_VISIBLE_CARDS || y + needed > self.list_bottom() {
                break;
            }
            if heading {
                rows.push(Row::Header {
                    app,
                    count: members.len(),
                    y,
                });
                y += GROUP_HEADER_H;
            }
            for idx in members {
                if cards >= MAX_VISIBLE_CARDS || y + CARD_H > self.list_bottom() {
                    break 'groups;
                }
                rows.push(Row::Card { idx, y });
                y += CARD_H + CARD_GAP;
                cards += 1;
            }
        }
        rows
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<DrawerHit> {
        if !x.is_finite()
            || !y.is_finite()
            || x < 0.0
            || y < 0.0
            || x >= f64::from(self.width)
            || y >= f64::from(self.height)
        {
            return None;
        }
        let (px, py) = (x as u32, y as u32);
        // Windows 10 has a Focus assist tile instead of the pill.
        if self.quick.is_none() && rect_contains(self.dnd_rect(), px, py) {
            return Some(DrawerHit::DndToggle);
        }
        if rect_contains(self.clear_rect(), px, py) && !self.active.is_empty() {
            return Some(DrawerHit::ClearAll);
        }
        for row in self.layout() {
            if let Row::Card { idx, .. } = row {
                if self
                    .dismiss_rect(idx)
                    .is_some_and(|r| rect_contains(r, px, py))
                {
                    return Some(DrawerHit::DismissActive(idx));
                }
            }
        }
        None
    }
}

pub fn paint(canvas: &mut [u8], state: &NotifCenterState, style: &PanelStyle) {
    let (w, h) = (state.width, state.height);
    let is_dark = style.active_scheme == ColorScheme::Dark;
    let (surface, border, ink, accent) =
        style
            .theme
            .as_ref()
            .map_or((0xfff4_f5f8, 0xffc8_cdd8, 0xff1c_2028, 0xff2b_6ef2), |t| {
                let p = t.palette(style.active_scheme);
                (
                    p.surface | 0xff00_0000,
                    p.surface_border | 0xff00_0000,
                    p.surface_foreground | 0xff00_0000,
                    t.accent | 0xff00_0000,
                )
            });
    let bg = if is_dark {
        menu_chrome::blend(surface, 0xff00_0000, 35)
    } else {
        menu_chrome::blend(surface, 0xffd8_deea, 50)
    };
    let card = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 14)
    } else {
        0xffff_ffff
    };
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 130 });
    let pill = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 26)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 18)
    };
    let divider = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 32)
    } else {
        menu_chrome::blend(surface, 0xff00_0000, 26)
    };

    let flat = state.quick.is_some();
    let (surface, border, ink, accent, bg, card, muted, pill, divider) = if flat {
        let c = meridian_cards::palette(style);
        (
            c.surface, c.border, c.ink, c.accent, c.surface, c.strip_bg, c.muted, c.pill_bg,
            c.divider,
        )
    } else {
        (surface, border, ink, accent, bg, card, muted, pill, divider)
    };
    let round = |radius: u32| if flat { 0 } else { radius };

    canvas.fill(0);
    if flat {
        raster::fill_rect(canvas, w, h, 0, 0, w, h, surface);
        raster::fill_rect(canvas, w, h, 0, 0, 1, h, border);
        draw_rice_text(canvas, w, h, 16, 17, t("Action Center"), ink, style);
    } else {
        raster::fill_rounded_rect(canvas, w, h, 0, 0, w, h, 14, border);
        raster::fill_rounded_rect(canvas, w, h, 1, 1, w - 2, h - 2, 13, bg);
        draw_rice_text(canvas, w, h, 16, 16, t("Notification Center"), ink, style);
        paint_dnd_pill(canvas, state, (accent, pill, ink, muted), style);
    }

    // Clear All button
    let (cx, cy, cw, ch) = state.clear_rect();
    let clear_en = !state.active.is_empty();
    let clear_hl = clear_en && state.hovered == Some(DrawerHit::ClearAll);
    if !flat {
        raster::fill_rounded_rect(
            canvas,
            w,
            h,
            cx,
            cy,
            cw,
            ch,
            round(8),
            if clear_hl { accent } else { pill },
        );
    }
    let clbl = fit_text(t("Clear All"), cw - 12, style);
    let clw = rice_text_width(&clbl, style);
    if !flat || clear_en {
        draw_rice_text(
            canvas,
            w,
            h,
            if flat {
                cx + cw.saturating_sub(clw)
            } else {
                cx + cw.saturating_sub(clw) / 2
            },
            cy + 7,
            &clbl,
            if flat {
                if clear_hl {
                    ink
                } else {
                    accent
                }
            } else if clear_hl {
                0xffff_ffff
            } else if clear_en {
                ink
            } else {
                muted
            },
            style,
        );
    }

    raster::fill_rect(canvas, w, h, 14, state.header_height(), w - 28, 1, divider);

    let mut y = state.header_height() + 10;
    let mut drawn = 0;

    if let Some(err) = state.dnd_error {
        draw_rice_text(
            canvas,
            w,
            h,
            16,
            y,
            &fit_text(t(err), w - 32, style),
            0xffd9_382e,
            style,
        );
        y += 20;
    }

    for row in state.layout() {
        match row {
            Row::Header { app, count, y: hy } => {
                let name = if app.is_empty() {
                    t("Notifications")
                } else {
                    app.as_str()
                };
                let label = format!("{name} · {count}");
                draw_rice_text(
                    canvas,
                    w,
                    h,
                    16,
                    hy + 2,
                    &fit_text(&label, w.saturating_sub(32), style),
                    muted,
                    style,
                );
                y = hy + GROUP_HEADER_H;
            }
            Row::Card { idx, y: cy } => {
                draw_notice_card(
                    canvas,
                    w,
                    h,
                    14,
                    cy,
                    w - 28,
                    CARD_H,
                    round(12),
                    &state.active[idx],
                    true,
                    card,
                    border,
                    ink,
                    muted,
                    style,
                );
                if let Some((bx, by, bw, bh)) = state.dismiss_rect(idx) {
                    let b_hl = state.hovered == Some(DrawerHit::DismissActive(idx));
                    raster::fill_rounded_rect(
                        canvas,
                        w,
                        h,
                        bx,
                        by,
                        bw,
                        bh,
                        round(8),
                        if b_hl { accent } else { pill },
                    );
                    let x_ink = if b_hl { 0xffff_ffff } else { muted };
                    for i in 0..5_u32 {
                        raster::fill_rect(canvas, w, h, bx + 5 + i, by + 5 + i, 2, 1, x_ink);
                        raster::fill_rect(canvas, w, h, bx + 9 - i, by + 5 + i, 2, 1, x_ink);
                    }
                }
                y = cy + CARD_H + CARD_GAP;
                drawn += 1;
            }
        }
    }

    if !state.history.is_empty() && drawn < MAX_VISIBLE_CARDS && y + 24 < state.list_bottom() {
        draw_rice_text(canvas, w, h, 16, y, t("Earlier"), muted, style);
        y += 18;
        for notice in state.history.iter().take(MAX_VISIBLE_CARDS - drawn) {
            if y + CARD_H > state.list_bottom() {
                break;
            }
            draw_notice_card(
                canvas,
                w,
                h,
                14,
                y,
                w - 28,
                CARD_H,
                round(12),
                notice,
                false,
                card,
                border,
                ink,
                muted,
                style,
            );
            y += CARD_H + CARD_GAP;
            drawn += 1;
        }
    }

    if drawn == 0 {
        let msg = match &state.card_state {
            luna_notifications::State::Loading => t("Loading..."),
            luna_notifications::State::Unavailable(reason) => t(reason),
            luna_notifications::State::Failed(reason) => t(reason),
            luna_notifications::State::Ready(_) => t("No notifications"),
        };
        let fitted = fit_text(msg, w - 40, style);
        let mw = rice_text_width(&fitted, style);
        draw_rice_text(
            canvas,
            w,
            h,
            w.saturating_sub(mw) / 2,
            y + 40,
            &fitted,
            muted,
            style,
        );
    }
}

fn paint_dnd_pill(
    canvas: &mut [u8],
    state: &NotifCenterState,
    (accent, pill, ink, muted): (u32, u32, u32, u32),
    style: &PanelStyle,
) {
    let (w, h) = (state.width, state.height);
    let (dx, dy, dw, dh) = state.dnd_rect();
    let (dnd_on, dnd_enabled) = match &state.card_state {
        luna_notifications::State::Ready(ready) => match ready.dnd {
            Dnd::On => (true, !state.dnd_busy),
            Dnd::Off => (false, !state.dnd_busy),
            Dnd::Unavailable(_) => (false, false),
        },
        _ => (false, false),
    };
    let dnd_bg = if dnd_on { accent } else { pill };
    let dnd_fg = if dnd_on {
        0xffff_ffff
    } else if dnd_enabled {
        ink
    } else {
        muted
    };
    raster::fill_rounded_rect(canvas, w, h, dx, dy, dw, dh, 8, dnd_bg);
    let dnd_lbl = fit_text(t("Do Not Disturb"), dw - 16, style);
    let dlw = rice_text_width(&dnd_lbl, style);
    draw_rice_text(
        canvas,
        w,
        h,
        dx + dw.saturating_sub(dlw) / 2,
        dy + 7,
        &dnd_lbl,
        dnd_fg,
        style,
    );
}

#[allow(clippy::too_many_arguments)]
fn draw_notice_card(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    x: u32,
    y: u32,
    cw: u32,
    ch: u32,
    radius: u32,
    notice: &ricepop::Notice,
    active: bool,
    card: u32,
    border: u32,
    ink: u32,
    muted: u32,
    style: &PanelStyle,
) {
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        x,
        y,
        cw,
        ch,
        radius,
        menu_chrome::premultiply(border, 0xcc),
    );
    let (ix, iy, iw, ih) = (x + 1, y + 1, cw - 2, ch - 2);
    let inner = radius.saturating_sub(1);
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        ix,
        iy,
        iw,
        ih,
        inner,
        menu_chrome::premultiply(card, 0xe6),
    );
    let app = if notice.app_name.is_empty() {
        t("Notifications")
    } else {
        notice.app_name.as_str()
    };
    draw_rice_text(
        canvas,
        w,
        h,
        x + 12,
        y + 8,
        &fit_text(app, cw.saturating_sub(48), style),
        muted,
        style,
    );
    draw_rice_text(
        canvas,
        w,
        h,
        x + 12,
        y + 24,
        &fit_text(&notice.summary, cw.saturating_sub(28), style),
        if active { ink } else { muted },
        style,
    );
    if !notice.body.is_empty() {
        draw_rice_text(
            canvas,
            w,
            h,
            x + 12,
            y + 42,
            &fit_text(&notice.body, cw.saturating_sub(28), style),
            muted,
            style,
        );
    }
}

fn rect_contains((x, y, w, h): (u32, u32, u32, u32), px: u32, py: u32) -> bool {
    px >= x && px < x.saturating_add(w) && py >= y && py < y.saturating_add(h)
}

fn fit_text(text: &str, max_width: u32, style: &PanelStyle) -> String {
    if rice_text_width(text, style) <= max_width {
        return text.to_owned();
    }
    let mut out = String::new();
    for ch in text.chars() {
        let cand = format!("{out}{ch}...");
        if rice_text_width(&cand, style) > max_width {
            break;
        }
        out.push(ch);
    }
    if out.is_empty() {
        "...".into()
    } else {
        format!("{out}...")
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe;

    #[test]
    fn drawer_paints_active_history_and_wipes_text_on_close() {
        let style = recipe::load("meridian").expect("meridian");
        let mut st = NotifCenterState::new(744);
        st.apply_snapshot(ricepop::Snapshot {
            owner_pid: Some(1234),
            active: vec![ricepop::Notice {
                id: 1,
                summary: "Build Finished".into(),
                body: "All checks passed.".into(),
                app_name: "RiceBowl".into(),
                urgency: "normal".into(),
                actions: Vec::new(),
            }],
            history: vec![ricepop::Notice {
                id: 2,
                summary: "Earlier alert".into(),
                body: "Archived".into(),
                app_name: "Mail".into(),
                urgency: "normal".into(),
                actions: Vec::new(),
            }],
        });
        let mut canvas = vec![0_u8; (DRAWER_WIDTH * 744 * 4) as usize];
        paint(&mut canvas, &st, &style);
        assert!(canvas.iter().any(|&b| b != 0));
        assert_eq!(st.hit(50.0, 56.0), Some(DrawerHit::DndToggle));
        assert_eq!(
            st.hit(f64::from(DRAWER_WIDTH - 50), 56.0),
            Some(DrawerHit::ClearAll)
        );
        assert_eq!(
            st.hit(f64::from(DRAWER_WIDTH - 28), f64::from(HEADER_H + 22)),
            Some(DrawerHit::DismissActive(0))
        );
        st.clear_private_text();
        assert!(st.active.is_empty());
        assert!(st.history.is_empty());
        assert!(st.owner_pid.is_none());
    }

    fn notice(id: u32, app: &str) -> ricepop::Notice {
        ricepop::Notice {
            id,
            summary: format!("n{id}"),
            body: String::new(),
            app_name: app.into(),
            urgency: "normal".into(),
            actions: Vec::new(),
        }
    }

    #[test]
    fn same_app_notices_are_grouped_under_one_heading_and_dismiss_hits_follow_the_cards() {
        let style = recipe::load("meridian").expect("meridian");
        let mut st = NotifCenterState::new(744);
        st.active = vec![notice(1, "Mail"), notice(2, "Chat"), notice(3, "Mail")];
        let rows = st.layout();
        // Mail (two) first with a heading, then the single Chat card without one.
        assert!(matches!(&rows[0], Row::Header { app, count: 2, .. } if app == "Mail"));
        assert!(matches!(rows[1], Row::Card { idx: 0, .. }));
        assert!(matches!(rows[2], Row::Card { idx: 2, .. }));
        assert!(matches!(rows[3], Row::Card { idx: 1, .. }));
        assert_eq!(rows.len(), 4);
        let (bx, by, _, _) = st.dismiss_rect(1).expect("chat card visible");
        assert_eq!(
            st.hit(f64::from(bx + 4), f64::from(by + 4)),
            Some(DrawerHit::DismissActive(1))
        );
        let (bx, by, _, _) = st.dismiss_rect(2).expect("second mail card visible");
        assert_eq!(
            st.hit(f64::from(bx + 4), f64::from(by + 4)),
            Some(DrawerHit::DismissActive(2))
        );
        let mut canvas = vec![0_u8; (DRAWER_WIDTH * 744 * 4) as usize];
        paint(&mut canvas, &st, &style);
        assert!(canvas.iter().any(|&b| b != 0));
    }

    #[test]
    fn grouping_never_shows_more_than_the_card_limit() {
        let mut st = NotifCenterState::new(2000);
        st.active = (0..20)
            .map(|i| notice(i, if i % 2 == 0 { "A" } else { "B" }))
            .collect();
        let cards = st
            .layout()
            .iter()
            .filter(|row| matches!(row, Row::Card { .. }))
            .count();
        assert_eq!(cards, MAX_VISIBLE_CARDS);
    }
}
