//! Meridian painter for shared status cards (`luna_popups::View`) and
//! session confirmation dialogs (`luna_dialog::State`).
//!
//! One state model and one hit/update path (`luna_popups` / `luna_dialog`)
//! serves both XP Luna and Meridian; this module supplies only the Meridian
//! rounded matte light/dark surface painting (M4-1 & M4-3).

use crate::{
    bluetooth, luna_chrome, luna_dialog,
    luna_popups::{
        self, card_rect, net_footer, notifications_buttons, power_bright_rect, sink_rect,
        volume_layout, Kind, Rect, Tone, View, NET_ROW_H, NET_ROW_TOP, NET_STRIP_H, NET_WINDOW,
        SINK_H, SINK_TOP, TRACK_LEN, VOLUME_LEADING_ROWS,
    },
    menu_chrome, meridian_glyphs as glyphs, raster,
    recipe::{ColorScheme, Feature, PanelStyle},
    system_status::WifiRadio,
    text_render::{draw_rice_text, rice_text_width, wrap_rice_text},
    tray::{self, MenuKind},
    ui_language::{t, tf},
    win10_taskbar::{self, Win10Prefs},
};

const W: u32 = tray::POPUP_WIDTH;
const H: u32 = tray::POPUP_HEIGHT;

const RED: u32 = 0xffd9_382e;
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
            flat: style.has(Feature::Win10Taskbar),
        }
    }

    /// A glyph in the card's ink.
    pub(crate) fn glyph(&mut self, layers: &glyphs::Layers) {
        let ink = self.colors.ink;
        glyphs::paint(self.canvas, W, H, &layers.dim, ink, 0.35);
        glyphs::paint(self.canvas, W, H, &layers.ink, ink, 1.0);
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
        let c = self.colors.accent;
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

    fn center_text(&mut self, center: i32, y: i32, text: &str, color: u32) {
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

/// Meridian painter for all five shared status card kinds.
pub fn paint(canvas: &mut [u8], style: &PanelStyle, view: &View) {
    canvas.fill(0);
    let mut pen = Pen::new(canvas, style);
    pen.y_shift = top_anchor_shift(style, view.state.kind);
    match view.state.kind {
        Kind::Volume => paint_volume(&mut pen, view),
        Kind::Network => paint_network(&mut pen, view),
        Kind::Power => paint_power(&mut pen, view),
        Kind::Bluetooth => paint_bluetooth(&mut pen, view),
        Kind::Notifications => paint_notifications(&mut pen, view),
    }
}

fn row_selected(view: &View, id: i32) -> bool {
    view.rows.get(view.selected).is_some_and(|row| row.id == id)
}

fn paint_volume(pen: &mut Pen, view: &View) {
    let layout = volume_layout();
    let card = layout.card;
    pen.card_frame(card);
    pen.center_text(layout.track_x, card.y + 9, t("Volume"), pen.colors.ink);
    pen.rect(card.x + 10, card.y + 26, card.w - 20, 1, pen.colors.divider);

    let readout = match (view.volume, view.muted) {
        (None, _) => t("N/A").to_owned(),
        (Some(_), true) => t("Muted").to_owned(),
        (Some(level), false) => format!("{level}%"),
    };
    pen.center_text(
        layout.track_x,
        layout.track_bottom + 4,
        &readout,
        pen.colors.muted,
    );

    // Vertical pill track + filled accent segment + round white thumb.
    if view.volume.is_some() {
        pen.rounded(
            Rect {
                x: layout.track_x - 3,
                y: layout.track_top,
                w: 6,
                h: TRACK_LEN,
            },
            3,
            pen.colors.track_bg,
        );
    }
    if let Some(level) = view.volume {
        let thumb_top = luna_popups::thumb_y(level);
        let fill_color = if view.muted {
            pen.colors.muted
        } else {
            pen.colors.accent
        };
        let fill_h = (layout.track_bottom - thumb_top).max(0);
        if fill_h > 0 {
            pen.rounded(
                Rect {
                    x: layout.track_x - 3,
                    y: thumb_top,
                    w: 6,
                    h: fill_h,
                },
                3,
                fill_color,
            );
        }
        let thumb = Rect {
            x: layout.track_x - 8,
            y: thumb_top - 8,
            w: 16,
            h: 16,
        };
        pen.rounded(thumb, 8, pen.colors.border);
        pen.rounded(
            Rect {
                x: thumb.x + 1,
                y: thumb.y + 1,
                w: thumb.w - 2,
                h: thumb.h - 2,
            },
            7,
            0xffff_ffff,
        );
        if row_selected(view, luna_popups::ID_SLIDER) {
            pen.focus_ring(Rect {
                x: thumb.x - 2,
                y: thumb.y - 2,
                w: thumb.w + 4,
                h: thumb.h + 4,
            });
        }
    } else {
        pen.center_text(
            layout.track_x,
            card.y + 62,
            t("Audio service"),
            pen.colors.muted,
        );
        pen.center_text(
            layout.track_x,
            card.y + 76,
            t("unavailable"),
            pen.colors.muted,
        );
    }

    // Output devices
    pen.rect(
        card.x + 10,
        card.y + SINK_TOP - 16,
        card.w - 20,
        1,
        pen.colors.divider,
    );
    pen.text(
        card.x + 12,
        card.y + SINK_TOP - 12,
        t("Output device"),
        pen.colors.muted,
    );
    let sinks = luna_popups::visible_sinks(view.state);
    for (index, sink) in sinks.iter().enumerate() {
        let rect = sink_rect(index);
        let row = view.rows.get(VOLUME_LEADING_ROWS + index);
        let enabled = row.is_some_and(|r| r.enabled);
        let selected = view.selected == VOLUME_LEADING_ROWS + index;
        if selected {
            pen.rounded(rect, 4, pen.colors.accent);
        }
        let dot_color = if selected {
            0xffff_ffff
        } else if sink.default {
            pen.colors.accent
        } else {
            pen.colors.track_bg
        };
        pen.rounded(
            Rect {
                x: rect.x + 3,
                y: rect.y + 3,
                w: 8,
                h: 8,
            },
            4,
            dot_color,
        );
        let label = pen.fit(&sink.label, (rect.w - 20) as u32);
        let fg = if selected {
            0xffff_ffff
        } else if enabled {
            pen.colors.ink
        } else {
            pen.colors.muted
        };
        pen.text(rect.x + 16, rect.y + 2, &label, fg);
    }
    if let Some(text) = luna_popups::sink_status_text(view.state) {
        let color = if view.state.sink_error.is_some() {
            RED
        } else {
            pen.colors.muted
        };
        let fitted = pen.fit(&text, (card.w - 20) as u32);
        let top = if sinks.is_empty() {
            SINK_TOP
        } else {
            SINK_TOP + SINK_H * sinks.len() as i32
        };
        pen.text(card.x + 12, card.y + top.min(210) + 2, &fitted, color);
    }

    pen.rect(
        card.x + 10,
        card.y + 212,
        card.w - 20,
        1,
        pen.colors.divider,
    );
    let mute_index = VOLUME_LEADING_ROWS + sinks.len();
    pen.toggle_dot(
        layout.mute.x + 6,
        layout.mute.y + 3,
        view.muted,
        view.rows.get(mute_index).is_some_and(|row| row.enabled),
    );
    pen.text(
        layout.mute.x + 26,
        layout.mute.y + 5,
        t("Mute"),
        pen.colors.ink,
    );
    if view.selected == mute_index {
        pen.focus_ring(layout.mute);
    }
    let sound_label = pen.fit(
        t("Sound settings"),
        (card.x + card.w - layout.link.x - 10).max(20) as u32,
    );
    pen.link(
        layout.link.x + 6,
        layout.link.y + 5,
        &sound_label,
        view.selected == mute_index + 1,
    );
}

fn paint_bluetooth(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Bluetooth);
    pen.card_frame(card);
    pen.text(card.x + 12, card.y + 9, t("Bluetooth"), pen.colors.ink);
    pen.close_dot(card.x + card.w - 24, card.y + 7);
    pen.rect(card.x + 10, card.y + 27, card.w - 20, 1, pen.colors.divider);

    let status = luna_popups::bluetooth_status_text(view.state);
    let color = if view.state.bt_error.is_some() {
        RED
    } else if view.state.bluetooth.present() {
        pen.colors.ink
    } else {
        pen.colors.muted
    };
    let fitted = pen.fit(&status, (card.w - 24) as u32);
    pen.text(card.x + 12, card.y + 34, &fitted, color);
    if let bluetooth::State::Ready(adapter) = &view.state.bluetooth {
        for (index, device) in adapter.devices.iter().enumerate() {
            let y = card.y + 54 + index as i32 * 16;
            pen.rounded(
                Rect {
                    x: card.x + 12,
                    y: y + 3,
                    w: 6,
                    h: 6,
                },
                3,
                GREEN,
            );
            let name = pen.fit(&device.name, (card.w - 36) as u32);
            pen.text(card.x + 24, y, &name, pen.colors.ink);
        }
        if adapter.more > 0 {
            let y = card.y + 54 + adapter.devices.len() as i32 * 16;
            let more = tf("+{} more", &[&adapter.more]);
            pen.text(card.x + 24, y, &more, pen.colors.muted);
        }
    }
    let toggle = Rect {
        x: card.x + 8,
        y: card.y + card.h - 54,
        w: card.w - 16,
        h: 22,
    };
    let enabled = view.rows.first().is_some_and(|row| row.enabled);
    let label = view
        .rows
        .first()
        .map_or(t("Bluetooth unavailable"), |r| r.label.as_str());
    pen.button(toggle, label, enabled, view.selected == 0);
    let link = Rect {
        x: card.x + 8,
        y: card.y + card.h - 28,
        w: card.w - 16,
        h: 22,
    };
    pen.link(
        link.x + 4,
        link.y + 5,
        t("Bluetooth Settings"),
        view.selected + 1 == view.rows.len(),
    );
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

fn signal_glyph(pen: &mut Pen, x: i32, y: i32, filled: u8, color: u32) {
    for index in 0..4_i32 {
        let height = 4 + index * 3;
        let on = index < i32::from(filled);
        pen.rect(
            x + index * 5,
            y + 13 - height,
            3,
            height,
            if on { color } else { pen.colors.track_bg },
        );
    }
}

fn paint_network(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Network);
    pen.card_frame(card);
    pen.text(12, 9, t("Wi-Fi"), pen.colors.ink);
    pen.close_dot(W as i32 - 24, 7);
    pen.rect(10, 27, W as i32 - 20, 1, pen.colors.divider);

    pen.rounded(
        Rect {
            x: 8,
            y: 32,
            w: W as i32 - 16,
            h: NET_STRIP_H - 6,
        },
        8,
        pen.colors.strip_bg,
    );
    let status_lines = wrap_rice_text(&view.network_status, W - 24, 2, pen.style);
    let first_y = if status_lines.len() < 2 { 36 } else { 30 };
    for (index, line) in status_lines.iter().enumerate() {
        pen.text(12, first_y + index as i32 * 12, line, pen.colors.ink);
    }

    let networks = view.rows.len().saturating_sub(2);
    let list = Rect {
        x: 6,
        y: NET_ROW_TOP as i32,
        w: W as i32 - 12,
        h: (NET_WINDOW as u32 * NET_ROW_H) as i32,
    };
    if let Some(prompt) = &view.state.prompt {
        pen.rounded(list, 6, pen.colors.pill_bg);
        let ssid = pen.fit(&prompt.ssid, W - 40);
        pen.text(list.x + 8, list.y + 10, &ssid, pen.colors.ink);
        pen.text(
            list.x + 8,
            list.y + 26,
            t("Type the network key:"),
            pen.colors.muted,
        );
        let field = Rect {
            x: list.x + 8,
            y: list.y + 46,
            w: list.w - 16,
            h: 22,
        };
        pen.rounded(field, 5, pen.colors.border);
        pen.rounded(
            Rect {
                x: field.x + 1,
                y: field.y + 1,
                w: field.w - 2,
                h: field.h - 2,
            },
            4,
            pen.colors.surface,
        );
        let dots = prompt.len().min(((field.w - 12) / 8) as usize);
        for i in 0..dots as i32 {
            pen.rounded(
                Rect {
                    x: field.x + 6 + i * 8,
                    y: field.y + 8,
                    w: 5,
                    h: 5,
                },
                2,
                pen.colors.ink,
            );
        }
        pen.rect(
            field.x + 6 + dots as i32 * 8,
            field.y + 4,
            1,
            14,
            pen.colors.accent,
        );
        pen.text(
            list.x + 8,
            list.y + 78,
            t("Enter: Connect   Esc: Cancel"),
            pen.colors.muted,
        );
        paint_network_footer(pen, view);
        return;
    }
    let show = view
        .rows
        .iter()
        .take(networks)
        .enumerate()
        .skip(view.first)
        .take(NET_WINDOW);
    for (index, row) in show {
        let top = NET_ROW_TOP as i32 + (index - view.first) as i32 * NET_ROW_H as i32;
        let net = match &view.state.wifi {
            luna_popups::WifiList::Ready(list) => list.get(index),
            _ => None,
        };
        let selected = index == view.selected;
        if selected {
            pen.rounded(
                Rect {
                    x: list.x + 2,
                    y: top + 1,
                    w: list.w - 4,
                    h: NET_ROW_H as i32 - 2,
                },
                5,
                pen.colors.accent,
            );
        } else if index > view.first {
            pen.rect(list.x + 6, top, list.w - 12, 1, pen.colors.divider);
        }
        let ink = if selected {
            0xffff_ffff
        } else {
            pen.colors.ink
        };
        if let Some(net) = net {
            signal_glyph(
                pen,
                14,
                top + 4,
                luna_popups::signal_bars(net.signal),
                if selected {
                    0xffff_ffff
                } else {
                    pen.colors.accent
                },
            );
            if net.secured {
                pen.rect(41, top + 5, 1, 3, ink);
                pen.rect(45, top + 5, 1, 3, ink);
                pen.rect(41, top + 5, 5, 1, ink);
                pen.rect(40, top + 8, 7, 6, ink);
            }
            let right = match (net.active, selected, net.secured) {
                (true, true, _) => t("Disconnect"),
                (true, false, _) => t("Connected"),
                (false, true, _) => t("Connect"),
                (false, false, _) if net.known => t("Known network"),
                (false, false, true) => t("Secured"),
                (false, false, false) => t("Open network"),
            };
            let right_color = if selected {
                0xffff_ffff
            } else if net.active {
                GREEN
            } else {
                pen.colors.muted
            };
            let right_width = rice_text_width(right, pen.style) as i32;
            let ssid = pen.fit(
                &net.ssid,
                (W as i32 - 12 - 56 - right_width - 20).max(24) as u32,
            );
            pen.text(
                56,
                top + 6,
                &ssid,
                if row.enabled { ink } else { pen.colors.muted },
            );
            pen.text_right(W as i32 - 16, top + 6, right, right_color);
        }
    }
    if networks == 0 {
        let (heading, hint) = luna_popups::network_empty_state(view.wifi_radio, view.state);
        let width = (list.w - 24).max(40) as u32;
        let hint_lines = wrap_rice_text(&hint, width, 4, pen.style);
        let total = 14 + 4 + hint_lines.len() as i32 * 13;
        let mut y = list.y + ((list.h - total) / 2).max(4);
        let heading = pen.fit(&heading, width);
        pen.center_text(list.x + list.w / 2, y, &heading, pen.colors.ink);
        y += 18;
        for line in &hint_lines {
            pen.center_text(list.x + list.w / 2, y, line, pen.colors.muted);
            y += 13;
        }
    }
    paint_network_footer(pen, view);
}

fn paint_network_footer(pen: &mut Pen, view: &View) {
    let networks = view.rows.len().saturating_sub(2);
    for (slot, label) in [
        (
            0_u32,
            if view.wifi_radio == WifiRadio::Enabled {
                t("Turn Wi-Fi off")
            } else {
                t("Turn Wi-Fi on")
            },
        ),
        (1, t("Network Connections...")),
    ] {
        let rect = net_footer(slot);
        let row = view.rows.get(networks + slot as usize);
        let enabled = row.is_some_and(|r| r.enabled);
        let shown = row
            .map(|r| r.label.as_str())
            .filter(|s| !s.is_empty())
            .unwrap_or(label);
        pen.button(
            rect,
            shown,
            enabled,
            view.selected == networks + slot as usize,
        );
    }
}

fn paint_power(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Power);
    pen.card_frame(card);
    pen.text(card.x + 12, card.y + 9, t("Battery"), pen.colors.ink);
    pen.rect(card.x + 10, card.y + 26, card.w - 20, 1, pen.colors.divider);
    let lines = luna_popups::power_lines(view.state.power.as_ref());
    if let Some(detail) = view.state.power {
        let (bx, by) = (card.x + 12, card.y + 38);
        pen.rounded(
            Rect {
                x: bx,
                y: by,
                w: 34,
                h: 16,
            },
            4,
            pen.colors.muted,
        );
        pen.rect(bx + 34, by + 5, 3, 6, pen.colors.muted);
        pen.rounded(
            Rect {
                x: bx + 1,
                y: by + 1,
                w: 32,
                h: 14,
            },
            3,
            pen.colors.surface,
        );
        let fill = 28 * i32::from(detail.percent.min(100)) / 100;
        let color = if detail.percent <= 15 {
            RED
        } else if detail.percent <= 30 {
            AMBER
        } else {
            GREEN
        };
        if fill > 0 {
            pen.rounded(
                Rect {
                    x: bx + 3,
                    y: by + 3,
                    w: fill,
                    h: 10,
                },
                2,
                color,
            );
        }
        pen.text(
            bx + 46,
            by + 3,
            &format!("{}%", detail.percent),
            pen.colors.ink,
        );
    }
    for (index, line) in lines.iter().enumerate() {
        if view.state.power.is_some() && index == 0 {
            continue;
        }
        let fitted = pen.fit(line, card.w as u32 - 24);
        pen.text(
            card.x + 12,
            card.y + 62 + (index as i32 - 1).max(0) * 14,
            &fitted,
            pen.colors.muted,
        );
    }

    let bright = view.state.shown_brightness();
    let bright_rect = power_bright_rect(card);
    pen.rect(card.x + 10, card.y + 92, card.w - 20, 1, pen.colors.divider);
    pen.text(card.x + 12, card.y + 98, t("Brightness"), pen.colors.ink);
    let bright_readout = if view.state.brightness_error {
        t("Change failed").to_owned()
    } else {
        bright.map_or_else(|| t("N/A").to_owned(), |level| format!("{level}%"))
    };
    pen.text_right(
        card.x + card.w - 12,
        card.y + 98,
        &bright_readout,
        if view.state.brightness_error {
            RED
        } else {
            pen.colors.muted
        },
    );
    let bar_y = bright_rect.y + 8;
    let track_x0 = bright_rect.x + 6;
    let track_w = (bright_rect.w - 12).max(16);
    pen.rounded(
        Rect {
            x: track_x0,
            y: bar_y,
            w: track_w,
            h: 6,
        },
        3,
        pen.colors.track_bg,
    );
    if let Some(level) = bright {
        let fill_w = track_w * i32::from(level.min(100)) / 100;
        if fill_w > 0 {
            pen.rounded(
                Rect {
                    x: track_x0,
                    y: bar_y,
                    w: fill_w,
                    h: 6,
                },
                3,
                pen.colors.accent,
            );
        }
        let thumb_x = (track_x0 + fill_w - 7).clamp(track_x0, track_x0 + track_w - 14);
        let thumb = Rect {
            x: thumb_x,
            y: bar_y - 4,
            w: 14,
            h: 14,
        };
        pen.rounded(thumb, 7, pen.colors.border);
        pen.rounded(
            Rect {
                x: thumb.x + 1,
                y: thumb.y + 1,
                w: thumb.w - 2,
                h: thumb.h - 2,
            },
            6,
            0xffff_ffff,
        );
        if row_selected(view, luna_popups::ID_BRIGHT) {
            pen.focus_ring(Rect {
                x: thumb.x - 2,
                y: thumb.y - 2,
                w: thumb.w + 4,
                h: thumb.h + 4,
            });
        }
    }

    let link = Rect {
        x: card.x + 8,
        y: card.y + card.h - 28,
        w: card.w - 16,
        h: 22,
    };
    pen.link(
        link.x + 4,
        link.y + 5,
        t("Power Options"),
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
    use crate::recipe;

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
                paint(&mut canvas, &style, &view);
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
