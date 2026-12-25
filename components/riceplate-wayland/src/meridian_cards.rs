//! Meridian painter for shared status cards (`luna_popups::View`) and
//! session confirmation dialogs (`luna_dialog::State`).
//!
//! One state model and one hit/update path (`luna_popups` / `luna_dialog`)
//! serves both XP Luna and Meridian; this module supplies only the Meridian
//! rounded matte light/dark surface painting (M4-1 & M4-3).

use crate::{
    luna_chrome, luna_dialog,
    luna_popups::{self, card_rect, notifications_buttons, Kind, Rect, Tone, View},
    menu_chrome, meridian_glyphs as glyphs, raster,
    recipe::{ColorScheme, Feature, PanelStyle},
    text_render::{draw_rice_text, rice_text_width, wrap_rice_text},
    tray::{self, MenuKind},
    ui_language::t,
    win10_taskbar::{self, Win10Prefs},
};

const W: u32 = tray::POPUP_WIDTH;
const H: u32 = tray::POPUP_HEIGHT;

pub(crate) const RED: u32 = 0xffd9_382e;
const AMBER: u32 = 0xffd9_8a1e;
const GREEN: u32 = 0xff2b_a84a;

#[derive(Clone, Copy)]
pub(crate) struct Colors {
    pub(crate) surface: u32,
    pub(crate) border: u32,
    pub(crate) ink: u32,
    pub(crate) muted: u32,
    pub(crate) accent: u32,
    pub(crate) divider: u32,
    pub(crate) pill_bg: u32,
    pub(crate) pill_disabled: u32,
    pub(crate) track_bg: u32,
    pub(crate) strip_bg: u32,
    pub(crate) is_dark: bool,
    /// Text on the accent colour.
    pub(crate) on_accent: u32,
    /// The accent, or its readable variant on the surface.
    pub(crate) accent_text: u32,
    /// Part of a slider track that is not filled.
    pub(crate) slider_rest: u32,
}

/// Windows 10 flyout colours from the user's mode and accent.
fn win10_palette(prefs: &Win10Prefs) -> Colors {
    let is_dark = prefs.dark_mode;
    let accent = prefs.accent_argb();
    let pick = |dark, light| if is_dark { dark } else { light };
    let surface = pick(0xff1f_1f1f, 0xfff2_f2f2);
    let ink = pick(0xffff_ffff, 0xff11_1111);
    Colors {
        surface,
        border: pick(0xff3f_3f3f, 0xffc8_c8c8),
        ink,
        muted: pick(0xffa0_a0a0, 0xff5f_5f5f),
        accent,
        divider: pick(0xff3a_3a3a, 0xffd0_d0d0),
        pill_bg: pick(0xff3a_3a3a, 0xffdc_dcdc),
        pill_disabled: pick(0xff2a_2a2a, 0xffe8_e8e8),
        track_bg: pick(0xff5a_5a5a, 0xffb0_b0b0),
        strip_bg: pick(0xff2b_2b2b, 0xffe6_e6e6),
        is_dark,
        on_accent: win10_taskbar::ink_on(accent),
        accent_text: menu_chrome::blend(accent, ink, pick(110, 60)),
        slider_rest: pick(0xff7a_7a7a, 0xff9a_9a9a),
    }
}

pub(crate) fn palette(style: &PanelStyle) -> Colors {
    if style.has(Feature::Win10Taskbar) {
        return win10_palette(&Win10Prefs::load_default());
    }
    let is_dark = style.active_scheme == ColorScheme::Dark;
    if let Some(theme) = style.theme.as_ref() {
        let p = theme.palette(style.active_scheme);
        let surface = p.surface | 0xff00_0000;
        let border = p.surface_border | 0xff00_0000;
        let ink = p.surface_foreground | 0xff00_0000;
        let accent = theme.accent | 0xff00_0000;
        let muted = if is_dark {
            menu_chrome::blend(ink, surface, 105)
        } else {
            menu_chrome::blend(ink, surface, 125)
        };
        let divider = if is_dark {
            menu_chrome::blend(surface, 0xffff_ffff, 32)
        } else {
            menu_chrome::blend(surface, 0xff00_0000, 26)
        };
        let pill_bg = if is_dark {
            menu_chrome::blend(surface, 0xffff_ffff, 26)
        } else {
            menu_chrome::blend(surface, 0xff00_0000, 18)
        };
        let pill_disabled = if is_dark {
            menu_chrome::blend(surface, 0xffff_ffff, 12)
        } else {
            menu_chrome::blend(surface, 0xff00_0000, 10)
        };
        let track_bg = if is_dark {
            menu_chrome::blend(surface, 0xffff_ffff, 42)
        } else {
            menu_chrome::blend(surface, 0xff00_0000, 34)
        };
        let strip_bg = if is_dark {
            menu_chrome::blend(surface, accent, 32)
        } else {
            menu_chrome::blend(surface, accent, 22)
        };
        return Colors {
            surface,
            border,
            ink,
            muted,
            accent,
            divider,
            pill_bg,
            pill_disabled,
            track_bg,
            strip_bg,
            is_dark,
            on_accent: 0xffff_ffff,
            accent_text: accent,
            slider_rest: track_bg,
        };
    }
    Colors {
        surface: 0xfff4_f5f8,
        border: 0xffc8_cdd8,
        ink: 0xff1c_2028,
        muted: 0xff62_6a7a,
        accent: 0xff2b_6ef2,
        divider: 0xffdc_e0e8,
        pill_bg: 0xffe6_e9f0,
        pill_disabled: 0xffef_f1f5,
        track_bg: 0xffd2_d6e0,
        strip_bg: 0xffe6_eefc,
        is_dark: false,
        on_accent: 0xffff_ffff,
        accent_text: 0xff2b_6ef2,
        slider_rest: 0xffd2_d6e0,
    }
}

/// Vertical offset applied to card coordinates when Meridian's menu bar is
/// anchored at the top of the screen: keeps shorter cards snug beneath the
/// menu bar while reusing 100% of `luna_popups::hit` geometry.
pub fn top_anchor_shift(style: &PanelStyle, kind: Kind) -> i32 {
    if style.top {
        card_rect(kind).y
    } else {
        0
    }
}

pub(crate) struct Pen<'a> {
    canvas: &'a mut [u8],
    style: &'a PanelStyle,
    pub(crate) colors: Colors,
    y_shift: i32,
    /// Square corners (Windows 10); round knobs and switches stay round.
    flat: bool,
}

impl<'a> Pen<'a> {
    pub(crate) fn new(canvas: &'a mut [u8], style: &'a PanelStyle) -> Self {
        Self {
            canvas,
            style,
            colors: palette(style),
            y_shift: 0,
            flat: style.has(Feature::Win10Taskbar) || style.has(Feature::PhantomTopbar),
        }
    }

    /// A glyph in the card's ink.
    pub(crate) fn glyph(&mut self, layers: &glyphs::Layers) {
        self.glyph_in(layers, self.colors.ink);
    }

    pub(crate) fn glyph_in(&mut self, layers: &glyphs::Layers, ink: u32) {
        glyphs::paint(self.canvas, W, H, &layers.dim, ink, 0.35);
        glyphs::paint(self.canvas, W, H, &layers.ink, ink, 1.0);
    }

    pub(crate) fn canvas(&mut self) -> &mut [u8] {
        self.canvas
    }

    pub(crate) fn style(&self) -> &'a PanelStyle {
        self.style
    }

    /// Crisp vector text at an arbitrary logical pixel size.
    pub(crate) fn sized_text(&mut self, px: f32, x: i32, y: i32, text: &str, color: u32) {
        let (x, y) = (x.max(0) as u32, self.sy(y).max(0) as u32);
        crate::text_render::draw_rice_text_sized(
            self.canvas,
            W,
            H,
            x,
            y,
            px,
            text,
            color,
            self.style,
        );
    }

    /// Text at `zoom` times the interface size.
    pub(crate) fn big_text(&mut self, zoom: u32, x: i32, y: i32, text: &str, color: u32) {
        let (x, y) = (x.max(0) as u32 / zoom, self.sy(y).max(0) as u32 / zoom);
        raster::with_paint_zoom(zoom, || {
            draw_rice_text(
                self.canvas,
                W / zoom,
                H / zoom,
                x,
                y,
                text,
                color,
                self.style,
            );
        });
    }

    fn sy(&self, y: i32) -> i32 {
        y - self.y_shift
    }

    pub(crate) fn rect(&mut self, x: i32, y: i32, w: i32, h: i32, color: u32) {
        let y = self.sy(y);
        let x0 = x.max(0) as u32;
        let y0 = y.max(0) as u32;
        let x1 = (x + w).clamp(0, W as i32) as u32;
        let y1 = (y + h).clamp(0, H as i32) as u32;
        if x1 > x0 && y1 > y0 {
            raster::fill_rect(self.canvas, W, H, x0, y0, x1 - x0, y1 - y0, color);
        }
    }

    pub(crate) fn rounded(&mut self, r: Rect, radius: u32, color: u32) {
        let knob = r.w == r.h || radius as i32 * 2 >= r.h.min(r.w);
        let radius = if self.flat && !knob { 0 } else { radius };
        let y = self.sy(r.y);
        if r.w <= 0 || r.h <= 0 || r.x < 0 || y < 0 {
            self.rect(r.x, r.y, r.w, r.h, color);
            return;
        }
        let x0 = r.x as u32;
        let y0 = y as u32;
        let w = (r.w as u32).min(W.saturating_sub(x0));
        let h = (r.h as u32).min(H.saturating_sub(y0));
        if w > 0 && h > 0 {
            raster::fill_rounded_rect(
                self.canvas,
                W,
                H,
                x0,
                y0,
                w,
                h,
                radius.min(w / 2).min(h / 2),
                color,
            );
        }
    }

    pub(crate) fn card_frame(&mut self, card: Rect) {
        let r = self
            .style
            .theme
            .as_ref()
            .map_or(12, |t| t.radii.card.min(14));
        self.rounded(card, r, self.colors.border);
        self.rounded(
            Rect {
                x: card.x + 1,
                y: card.y + 1,
                w: card.w - 2,
                h: card.h - 2,
            },
            r.saturating_sub(1),
            self.colors.surface,
        );
    }

    fn focus_ring(&mut self, r: Rect) {
        self.outline(r, self.colors.accent);
    }

    /// One pixel frame.
    pub(crate) fn outline(&mut self, r: Rect, c: u32) {
        self.rect(r.x, r.y, r.w, 1, c);
        self.rect(r.x, r.y + r.h - 1, r.w, 1, c);
        self.rect(r.x, r.y, 1, r.h, c);
        self.rect(r.x + r.w - 1, r.y, 1, r.h, c);
    }

    pub(crate) fn text(&mut self, x: i32, y: i32, text: &str, color: u32) {
        let sy = self.sy(y);
        if x >= 0 && sy >= 0 {
            draw_rice_text(
                self.canvas,
                W,
                H,
                x as u32,
                sy as u32,
                text,
                color,
                self.style,
            );
        }
    }

    pub(crate) fn text_right(&mut self, right: i32, y: i32, text: &str, color: u32) {
        let width = rice_text_width(text, self.style) as i32;
        self.text((right - width).max(0), y, text, color);
    }

    pub(crate) fn center_text(&mut self, center: i32, y: i32, text: &str, color: u32) {
        let width = rice_text_width(text, self.style) as i32;
        self.text((center - width / 2).max(0), y, text, color);
    }

    pub(crate) fn fit(&self, text: &str, max_width: u32) -> String {
        if rice_text_width(text, self.style) <= max_width {
            return text.to_owned();
        }
        let mut out = String::new();
        for ch in text.chars() {
            let candidate = format!("{out}{ch}...");
            if rice_text_width(&candidate, self.style) > max_width {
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

    fn close_dot(&mut self, x: i32, y: i32) {
        self.rounded(Rect { x, y, w: 14, h: 14 }, 7, self.colors.pill_bg);
        let ink = self.colors.muted;
        for i in 0..5 {
            self.rect(x + 4 + i, y + 4 + i, 2, 1, ink);
            self.rect(x + 8 - i, y + 4 + i, 2, 1, ink);
        }
    }

    fn button(&mut self, rect: Rect, label: &str, enabled: bool, focused: bool) {
        let bg = if !enabled {
            self.colors.pill_disabled
        } else if focused {
            self.colors.accent
        } else {
            self.colors.pill_bg
        };
        let fg = if !enabled {
            self.colors.muted
        } else if focused {
            0xffff_ffff
        } else {
            self.colors.ink
        };
        self.rounded(rect, 8, bg);
        if !label.is_empty() {
            let fitted = self.fit(label, (rect.w - 14).max(16) as u32);
            self.center_text(rect.x + rect.w / 2, rect.y + (rect.h - 10) / 2, &fitted, fg);
        }
    }

    fn toggle_dot(&mut self, x: i32, y: i32, checked: bool, enabled: bool) {
        let bg = if !enabled {
            self.colors.pill_disabled
        } else if checked {
            self.colors.accent
        } else {
            self.colors.track_bg
        };
        // Big Sur capsule switch (22x12) with circular knob
        self.rounded(
            Rect {
                x: x - 4,
                y: y + 1,
                w: 22,
                h: 12,
            },
            6,
            bg,
        );
        let knob_x = if checked { x + 7 } else { x - 2 };
        let knob_color = if enabled {
            0xffff_ffff
        } else {
            self.colors.muted
        };
        self.rounded(
            Rect {
                x: knob_x,
                y: y + 3,
                w: 8,
                h: 8,
            },
            4,
            knob_color,
        );
        if false {
            let mark = if enabled {
                0xffff_ffff
            } else {
                self.colors.muted
            };
            self.rect(x + 3, y + 7, 2, 3, mark);
            self.rect(x + 5, y + 9, 2, 2, mark);
            for i in 0..5 {
                self.rect(x + 6 + i, y + 9 - i, 1, 2, mark);
            }
        }
    }

    fn link(&mut self, x: i32, y: i32, text: &str, selected: bool) {
        let color = if selected {
            self.colors.accent
        } else {
            menu_chrome::blend(self.colors.accent, self.colors.ink, 50)
        };
        self.text(x, y, text, color);
        if selected {
            let width = rice_text_width(text, self.style) as i32;
            self.rect(x, y + 11, width, 1, color);
        }
    }
}

/// The notification status card; every other kind is drawn by `flyouts`.
pub fn paint(canvas: &mut [u8], style: &PanelStyle, view: &View) {
    canvas.fill(0);
    let mut pen = Pen::new(canvas, style);
    pen.y_shift = top_anchor_shift(style, view.state.kind);
    if view.state.kind == Kind::Notifications {
        paint_notifications(&mut pen, view);
    }
}

fn row_selected(view: &View, id: i32) -> bool {
    view.rows.get(view.selected).is_some_and(|row| row.id == id)
}

fn paint_notifications(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Notifications);
    pen.card_frame(card);
    pen.text(card.x + 12, card.y + 9, t("Notifications"), pen.colors.ink);
    pen.close_dot(card.x + card.w - 24, card.y + 7);
    pen.rect(card.x + 10, card.y + 27, card.w - 20, 1, pen.colors.divider);

    let width = (card.w - 24) as u32;
    let ink = pen.colors.ink;
    let muted = pen.colors.muted;
    let tone_color = |tone| match tone {
        Tone::Normal => ink,
        Tone::Muted => muted,
        Tone::Alert => RED,
    };
    let mut y = card.y + 34;
    let (headline, tone) = luna_popups::notifications_headline(view.state);
    for line in wrap_rice_text(&headline, width, 2, pen.style) {
        pen.text(card.x + 12, y, &line, tone_color(tone));
        y += 12;
    }
    if let Some(history) = luna_popups::notifications_history_line(view.state) {
        for line in wrap_rice_text(&history, width, 2, pen.style) {
            pen.text(card.x + 12, y, &line, pen.colors.muted);
            y += 12;
        }
    }
    if let Some(note) = luna_popups::notifications_dnd_note(view.state) {
        for line in wrap_rice_text(&note, width, 2, pen.style) {
            pen.text(card.x + 12, y, &line, pen.colors.muted);
            y += 12;
        }
    }
    let ready = view.state.notifications.ready();
    let earlier = ready.is_some_and(|ready| !ready.recent_active);
    let list_top = (y + 2).clamp(card.y + 96, card.y + 108);
    let controls = view.rows.len().saturating_sub(3);
    for (index, row) in view.rows.iter().take(controls).enumerate() {
        let row_y = list_top + index as i32 * 16;
        pen.rounded(
            Rect {
                x: card.x + 12,
                y: row_y + 3,
                w: 6,
                h: 6,
            },
            3,
            if earlier {
                pen.colors.muted
            } else {
                pen.colors.accent
            },
        );
        let label = pen.fit(&row.label, (card.w - 36) as u32);
        pen.text(
            card.x + 24,
            row_y,
            &label,
            if earlier {
                pen.colors.muted
            } else {
                pen.colors.ink
            },
        );
    }
    let [dnd, clear, link] = notifications_buttons(card);
    if let [dnd_row, clear_row, _] = &view.rows[controls..] {
        let focused = view.selected == controls;
        pen.button(dnd, "", dnd_row.enabled, focused);
        let checked = matches!(dnd_row.kind, MenuKind::Action { checked: true, .. });
        pen.toggle_dot(dnd.x + 8, dnd.y + 4, checked, dnd_row.enabled);
        let label = pen.fit(&dnd_row.label, (dnd.w - 34) as u32);
        pen.text(
            dnd.x + 28,
            dnd.y + 6,
            &label,
            if focused {
                0xffff_ffff
            } else if dnd_row.enabled {
                pen.colors.ink
            } else {
                pen.colors.muted
            },
        );
        let clear_label = pen.fit(&clear_row.label, (clear.w - 20) as u32);
        pen.button(
            clear,
            &clear_label,
            clear_row.enabled,
            view.selected == controls + 1,
        );
    }
    pen.link(
        link.x + 4,
        link.y + 5,
        t("Notification Center"),
        view.selected + 1 == view.rows.len(),
    );
}

/// Meridian painter for `luna_dialog::State` session confirmation dialogs
/// (`TurnOff`, `LogOff`, `CloseApps`), matching `luna_dialog::hit` coordinates
/// identically (M4-1).
pub fn paint_session_dialog(canvas: &mut [u8], style: &PanelStyle, state: &luna_dialog::State) {
    use luna_dialog::{Avail, Choice, Hit, Kind as DKind};
    let (w, h) = (luna_dialog::WIDTH, luna_dialog::HEIGHT);
    let c = palette(style);
    canvas.fill(0);
    raster::fill_rounded_rect(canvas, w, h, 0, 0, w, h, 14, c.border);
    raster::fill_rounded_rect(canvas, w, h, 1, 1, w - 2, h - 2, 13, c.surface);

    let title = match state.kind {
        DKind::TurnOff => t("Shut Down..."),
        DKind::LogOff => t("Log Out"),
        DKind::CloseApps => t("Waiting for programs"),
        _ => "",
    };
    let tw = rice_text_width(title, style);
    draw_rice_text(
        canvas,
        w,
        h,
        (w.saturating_sub(tw)) / 2,
        16,
        title,
        c.ink,
        style,
    );
    raster::fill_rect(canvas, w, h, 20, 42, w - 40, 1, c.divider);

    let choices = state.choices();
    if state.kind == DKind::CloseApps {
        draw_rice_text(canvas, w, h, 20, 52, t("Waiting for:"), c.muted, style);
        for (i, line) in crate::window_close::dialog_lines(&state.waiting)
            .iter()
            .enumerate()
        {
            draw_rice_text(canvas, w, h, 28, 72 + i as u32 * 20, line, c.ink, style);
        }
        paint_meridian_dialog_btn(
            canvas,
            (w, h),
            (luna_dialog::END_NOW_X as u32, 188, 82, 30),
            t("End Now"),
            style,
            c,
            state.focus == 0,
            state.hover == Some(Hit::Choice(0)),
            true,
        );
    }

    for (index, &choice) in choices.iter().enumerate() {
        if choice == Choice::Cancel || state.kind == DKind::CloseApps {
            continue;
        }
        let avail = state.availability(choice);
        let usable = avail.usable();
        let center = luna_dialog::choice_center(state.kind, index);
        let (x, y) = (center - 24, 70);
        let hovered = state.hover == Some(Hit::Choice(index as u8)) && usable;
        let pressed = hovered && state.pressed == Some(Hit::Choice(index as u8));
        let base = if !usable {
            c.pill_disabled
        } else if choice == Choice::TurnOff {
            RED
        } else if choice == Choice::Restart || choice == Choice::LogOff {
            c.accent
        } else {
            c.pill_bg
        };
        let face = if pressed {
            menu_chrome::blend(base, 0xff00_0000, 50)
        } else if hovered {
            menu_chrome::blend(base, 0xffff_ffff, 35)
        } else {
            base
        };
        let flat = |color: u32| [(0.0, color), (1.0, color)];
        if state.focus == index {
            luna_chrome::shape(
                canvas,
                w,
                h,
                (x as f32 - 4.0, y as f32 - 4.0, 56.0, 56.0),
                luna_chrome::Corners::uniform(28.0),
                &flat(c.accent),
                1.0,
            );
        }
        // Modern macOS circular icon badge (48x48 circle instead of chunky XP square).
        luna_chrome::shape(
            canvas,
            w,
            h,
            (x as f32, y as f32, 48.0, 48.0),
            luna_chrome::Corners::uniform(24.0),
            &flat(face),
            1.0,
        );
        let ink = if !usable {
            c.muted
        } else if choice == Choice::StandBy {
            c.ink
        } else {
            0xffff_ffff
        };
        match choice {
            Choice::LogOff => {
                // Clean macOS-style exit-door + outward arrow glyph.
                raster::fill_rounded_rect(canvas, w, h, x + 12, y + 12, 13, 24, 3, ink);
                raster::fill_rounded_rect(canvas, w, h, x + 15, y + 15, 10, 18, 2, face);
                raster::fill_rect(canvas, w, h, x + 21, y + 23, 14, 3, ink);
                raster::fill_rect(canvas, w, h, x + 30, y + 19, 3, 11, ink);
                raster::fill_rect(canvas, w, h, x + 33, y + 21, 3, 7, ink);
            }
            Choice::Restart => {
                raster::fill_rounded_rect(canvas, w, h, x + 11, y + 11, 26, 26, 13, ink);
                raster::fill_rounded_rect(canvas, w, h, x + 15, y + 15, 18, 18, 9, face);
                raster::fill_rect(canvas, w, h, x + 24, y + 9, 12, 10, face);
                raster::fill_rect(canvas, w, h, x + 27, y + 9, 9, 3, ink);
                raster::fill_rect(canvas, w, h, x + 33, y + 9, 3, 9, ink);
            }
            _ => {
                raster::fill_rounded_rect(canvas, w, h, x + 11, y + 12, 26, 26, 13, ink);
                raster::fill_rounded_rect(canvas, w, h, x + 15, y + 16, 18, 18, 9, face);
                raster::fill_rect(canvas, w, h, x + 20, y + 8, 8, 14, face);
                raster::fill_rect(canvas, w, h, x + 22, y + 8, 4, 16, ink);
            }
        }
        let label = choice.label();
        let lw = rice_text_width(label, style);
        draw_rice_text(
            canvas,
            w,
            h,
            center.saturating_sub(lw / 2),
            128,
            label,
            if usable { c.ink } else { c.muted },
            style,
        );
    }

    let status = state.session_status();
    let error = state.notice.is_some_and(|n| n != luna_dialog::BUSY_NOTICE)
        || matches!(
            choices.get(state.focus).map(|ch| state.availability(*ch)),
            Some(Avail::Disabled(_))
        );
    draw_rice_text(
        canvas,
        w,
        h,
        20,
        154,
        &status.chars().take(56).collect::<String>(),
        if error { RED } else { c.muted },
        style,
    );

    let cancel_idx = choices.len().saturating_sub(1);
    paint_meridian_dialog_btn(
        canvas,
        (w, h),
        (346, 188, 78, 30),
        t("Cancel"),
        style,
        c,
        state.focus == cancel_idx,
        state.hover == Some(Hit::Cancel),
        false,
    );
}

#[allow(clippy::too_many_arguments)]
pub(crate) fn paint_meridian_dialog_btn(
    canvas: &mut [u8],
    size: (u32, u32),
    rect: (u32, u32, u32, u32),
    label: &str,
    style: &PanelStyle,
    c: Colors,
    focused: bool,
    hovered: bool,
    primary: bool,
) {
    let (w, h) = size;
    let (x, y, bw, bh) = rect;
    let bg = if primary || focused {
        if hovered {
            menu_chrome::blend(c.accent, 0xffff_ffff, 35)
        } else {
            c.accent
        }
    } else if hovered {
        menu_chrome::blend(c.pill_bg, c.ink, 20)
    } else {
        c.pill_bg
    };
    let fg = if primary || focused {
        0xffff_ffff
    } else {
        c.ink
    };
    let radius = if style.has(Feature::Win10Taskbar) {
        0
    } else {
        7
    };
    raster::fill_rounded_rect(canvas, w, h, x, y, bw, bh, radius, bg);
    let lw = rice_text_width(label, style);
    draw_rice_text(
        canvas,
        w,
        h,
        x + bw.saturating_sub(lw) / 2,
        y + bh.saturating_sub(11) / 2,
        label,
        fg,
        style,
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::luna_popups::CardState;
    use crate::{recipe, system_status::WifiRadio};

    fn meridian_style(scheme: ColorScheme) -> PanelStyle {
        let mut style = recipe::load("meridian").expect("meridian recipe");
        style.active_scheme = scheme;
        style
    }

    #[test]
    fn paints_all_five_card_kinds_in_light_and_dark_modes() {
        for scheme in [ColorScheme::Light, ColorScheme::Dark] {
            let style = meridian_style(scheme);
            for kind in [
                Kind::Volume,
                Kind::Network,
                Kind::Power,
                Kind::Bluetooth,
                Kind::Notifications,
            ] {
                let state = CardState::new(kind);
                let view = View {
                    state: &state,
                    rows: &[],
                    selected: 0,
                    first: 0,
                    volume: Some(64),
                    muted: false,
                    network_status: String::from("Scanning..."),
                    wifi_radio: WifiRadio::Enabled,
                };
                let mut canvas = vec![0_u8; (W * H * 4) as usize];
                if kind == Kind::Notifications {
                    paint(&mut canvas, &style, &view);
                } else {
                    crate::flyouts::paint(&mut canvas, &style, &view);
                }
                assert!(
                    canvas.iter().any(|&b| b != 0),
                    "empty render for {kind:?} in {scheme:?}"
                );
                // Top-aligned cards render pixels right at the top of the surface.
                let top_band = &canvas[..(W as usize * 32 * 4)];
                assert!(
                    top_band.iter().any(|&b| b != 0),
                    "card {kind:?} not top-aligned under Meridian top menu bar"
                );
            }
        }
    }

    #[test]
    fn top_anchor_shift_matches_card_rect_y_only_when_top() {
        let mut style = meridian_style(ColorScheme::Light);
        assert!(style.top);
        assert_eq!(
            top_anchor_shift(&style, Kind::Power),
            card_rect(Kind::Power).y
        );
        assert_eq!(top_anchor_shift(&style, Kind::Network), 0);
        style.top = false;
        assert_eq!(top_anchor_shift(&style, Kind::Power), 0);
    }

    #[test]
    fn session_dialog_paints_turnoff_logoff_and_close_apps() {
        let style = meridian_style(ColorScheme::Light);
        for kind in [
            luna_dialog::Kind::TurnOff,
            luna_dialog::Kind::LogOff,
            luna_dialog::Kind::CloseApps,
        ] {
            let state = luna_dialog::State::new(kind);
            let mut canvas = vec![0_u8; (luna_dialog::WIDTH * luna_dialog::HEIGHT * 4) as usize];
            paint_session_dialog(&mut canvas, &style, &state);
            assert!(canvas.iter().any(|&b| b != 0), "{kind:?} rendered empty");
        }
    }
}
