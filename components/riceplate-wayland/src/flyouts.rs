//! Status flyouts of the Windows 10, Meridian and Phantom rices.
//!
//! State, rows and actions are the shared cards' (`luna_popups`); this module
//! owns only their geometry and painting. One [`Layout`] feeds both the
//! painter and the hit test, so they cannot drift apart.

use crate::{
    bluetooth, brightness,
    luna_popups::{
        self, Hit, Kind, Rect, View, WifiList, WifiNetwork, ID_BRIGHT, ID_SLIDER, SINK_SLOTS,
        VOLUME_LEADING_ROWS,
    },
    meridian_cards::{Pen, RED},
    meridian_glyphs::{self as glyphs, Layers, Shape, WifiGlyph},
    phantom_chrome,
    power::{ChargeState, PowerStatus},
    recipe::{Feature, PanelStyle},
    system_status::WifiRadio,
    text_render::{rice_text_width, wrap_rice_text},
    tray,
    ui_language::{t, tf},
    win10_tray,
};

const W: i32 = tray::POPUP_WIDTH as i32;
const H: i32 = tray::POPUP_HEIGHT as i32;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Look {
    Ten,
    /// Phantom shares this geometry and draws its own frame, title and switch.
    Meridian,
}

fn look(style: &PanelStyle) -> Option<Look> {
    if style.has(Feature::Win10Taskbar) {
        Some(Look::Ten)
    } else if style.has(Feature::MeridianMenubar) || style.has(Feature::PhantomTopbar) {
        Some(Look::Meridian)
    } else {
        None
    }
}

/// Whether this rice draws the card of `kind` here.
pub fn handles(style: &PanelStyle, kind: Kind) -> bool {
    match look(style) {
        None => false,
        // The volume flyout of Windows 10 lives in `win10_tray`.
        Some(Look::Ten) => !matches!(kind, Kind::Volume | Kind::Notifications),
        _ if style.has(Feature::PhantomTopbar) => matches!(kind, Kind::Network | Kind::Bluetooth),
        Some(Look::Meridian) => kind != Kind::Notifications,
    }
}

/// Networks visible at once.
pub fn network_window(style: &PanelStyle) -> usize {
    match look(style) {
        Some(Look::Ten) => 4,
        _ => luna_popups::NET_WINDOW,
    }
}

// ---- geometry ---------------------------------------------------------------

struct Layout {
    card: Rect,
    /// Clickable rows as (index in `View::rows`, place).
    rows: Vec<(usize, Rect)>,
    slider: Option<Rect>,
}

impl Layout {
    fn row(&self, index: usize) -> Option<Rect> {
        self.rows.iter().find(|(i, _)| *i == index).map(|(_, r)| *r)
    }
}

/// Slider ends (0 % and 100 %) in x.
fn track(look: Look) -> (i32, i32) {
    match look {
        Look::Ten => (56, 232),
        Look::Meridian => (24, W - 24),
    }
}

/// `rows` is the number of rows the shared card built for `kind`.
fn layout(style: &PanelStyle, look: Look, kind: Kind, rows: usize, first: usize) -> Layout {
    let ten = look == Look::Ten;
    let mut places = Vec::new();
    let mut slider = None;
    let full = |y, h| {
        if ten {
            Rect {
                x: 1,
                y,
                w: W - 2,
                h,
            }
        } else {
            Rect {
                x: 6,
                y,
                w: W - 12,
                h,
            }
        }
    };
    let tile = |y| Rect {
        x: 8,
        y,
        w: 100,
        h: 36,
    };
    let header = full(4, 28);
    let h = match kind {
        Kind::Network => {
            let networks = rows.saturating_sub(2);
            let (top, step) = if ten { (4, 40) } else { (38, 26) };
            for slot in 0..network_window(style) {
                if first + slot < networks {
                    places.push((first + slot, full(top + slot as i32 * step, step)));
                }
            }
            if rows >= 2 {
                places.push((networks, if ten { tile(197) } else { header }));
                places.push((
                    networks + 1,
                    if ten { full(165, 28) } else { full(204, 26) },
                ));
            }
            if ten {
                H
            } else {
                236
            }
        }
        Kind::Power => {
            slider = Some(if ten { full(80, 40) } else { full(96, 30) });
            if rows > 0 {
                places.push((rows - 1, if ten { full(122, 34) } else { full(138, 26) }));
            }
            if ten {
                157
            } else {
                170
            }
        }
        Kind::Bluetooth => {
            let phantom = style.has(Feature::PhantomTopbar);
            let devices = rows.saturating_sub(2);
            // Phantom's card keeps its height while devices come and go.
            let room = if phantom {
                luna_popups::BT_CHOICES
            } else {
                devices
            };
            let end = bluetooth_top(look) + 24 * room as i32;
            let place = |index| full(bluetooth_top(look) + 24 * index as i32, 24);
            places.extend((0..devices).map(|index| (index + 1, place(index))));
            if rows >= 2 {
                places.push((0, if ten { tile(end + 36) } else { header }));
                places.push((
                    rows - 1,
                    if ten {
                        full(end + 5, 28)
                    } else {
                        full(end + 5, 26)
                    },
                ));
            }
            if ten {
                end + 80
            } else {
                end + 37
            }
        }
        Kind::Volume => {
            slider = Some(full(34, 28));
            let sinks = rows.saturating_sub(VOLUME_LEADING_ROWS + 2).min(SINK_SLOTS);
            for index in 0..sinks {
                places.push((
                    VOLUME_LEADING_ROWS + index,
                    full(86 + 24 * index as i32, 24),
                ));
            }
            let end = 88 + 24 * sinks as i32;
            if rows >= VOLUME_LEADING_ROWS + 2 {
                places.push((rows - 2, full(end + 3, 24)));
                places.push((rows - 1, full(end + 27, 24)));
            }
            end + 55
        }
        Kind::Notifications => H,
    };
    let top = if style.top { 0 } else { H - h };
    let shift = |r: Rect| Rect { y: r.y + top, ..r };
    Layout {
        card: Rect {
            x: 0,
            y: top,
            w: W,
            h,
        },
        rows: places.into_iter().map(|(i, r)| (i, shift(r))).collect(),
        slider: slider.map(shift),
    }
}

fn bluetooth_top(look: Look) -> i32 {
    match look {
        Look::Ten => 50,
        Look::Meridian => 62,
    }
}

/// Pointer x to the level the card's slider would set.
pub fn slider_value(style: &PanelStyle, kind: Kind, x: f64) -> u16 {
    let (left, right) = track(look(style).unwrap_or(Look::Meridian));
    let floor = if kind == Kind::Power {
        brightness::MIN_PERCENT
    } else {
        0
    };
    if !x.is_finite() {
        return floor;
    }
    let fraction = (x - f64::from(left)) / f64::from(right - left);
    ((fraction.clamp(0.0, 1.0) * 100.0).round() as u16).max(floor)
}

pub fn hit(style: &PanelStyle, kind: Kind, rows: usize, first: usize, x: f64, y: f64) -> Hit {
    let Some(look) = look(style) else {
        return Hit::Outside;
    };
    let layout = layout(style, look, kind, rows, first);
    if !x.is_finite() || !y.is_finite() || !layout.card.contains(x, y) {
        return Hit::Outside;
    }
    if layout.slider.is_some_and(|slider| slider.contains(x, y)) {
        let level = slider_value(style, kind, x);
        return if kind == Kind::Power {
            Hit::Brightness(level)
        } else {
            Hit::Slider(level)
        };
    }
    layout
        .rows
        .iter()
        .find(|(_, place)| place.contains(x, y))
        .map_or(Hit::Inside, |(index, _)| Hit::Row(*index))
}

// ---- shared parts -----------------------------------------------------------

struct Card<'a, 'b> {
    pen: Pen<'a>,
    look: Look,
    layout: Layout,
    view: &'a View<'b>,
}

impl Card<'_, '_> {
    /// y inside the card to y on the surface.
    fn y(&self, y: i32) -> i32 {
        self.layout.card.y + y
    }

    fn margin(&self) -> i32 {
        match self.look {
            Look::Ten => 16,
            Look::Meridian => 14,
        }
    }

    fn divider(&mut self, y: i32) {
        let y = self.y(y);
        let inset = if self.look == Look::Ten { 1 } else { 14 };
        let color = self.pen.colors.divider;
        self.pen.rect(inset, y, W - 2 * inset, 1, color);
    }

    /// Hover and keyboard field behind a row.
    fn field(&mut self, index: usize) {
        if let Some(place) = self.layout.row(index) {
            if self.view.selected == index {
                let color = self.pen.colors.pill_bg;
                self.pen.rounded(place, 6, color);
            }
        }
    }

    fn fitted(&mut self, x: i32, y: i32, width: i32, text: &str, color: u32) {
        let text = self.pen.fit(text, width.max(16) as u32);
        self.pen.text(x, y, &text, color);
    }

    fn link(&mut self, index: usize, ten: &str, meridian: &str) {
        self.field(index);
        let Some(place) = self.layout.row(index) else {
            return;
        };
        let (text, color) = match self.look {
            Look::Ten => (ten, self.pen.colors.accent_text),
            Look::Meridian => (meridian, self.pen.colors.ink),
        };
        let y = place.y + (place.h - 14) / 2;
        self.fitted(self.margin(), y, W - 2 * self.margin(), text, color);
    }

    /// Meridian: capsule switch at the right end of a row.
    fn switch(&mut self, place: Rect, on: bool, enabled: bool) {
        if self.phantom() {
            let at = (W - 14 - 40, place.y + (place.h - 18) / 2);
            phantom_chrome::paint_flyout_switch(self.pen.canvas(), (W, H), at, on, enabled);
            return;
        }
        let c = self.pen.colors;
        let (x, y) = (W - 14 - 34, place.y + (place.h - 20) / 2);
        let bg = match (enabled, on) {
            (false, _) => c.pill_disabled,
            (true, true) => c.accent,
            (true, false) => c.track_bg,
        };
        self.pen.rounded(Rect { x, y, w: 34, h: 20 }, 10, bg);
        let knob = if on { x + 16 } else { x + 2 };
        let white = if enabled { 0xffff_ffff } else { c.muted };
        self.pen.rounded(
            Rect {
                x: knob,
                y: y + 2,
                w: 16,
                h: 16,
            },
            8,
            white,
        );
    }

    fn phantom(&self) -> bool {
        self.pen.style().has(Feature::PhantomTopbar)
    }

    /// Colour of what a click on a row does: red on Phantom's black is too
    /// faint for small text.
    fn action_ink(&self) -> u32 {
        if self.phantom() {
            self.pen.colors.ink
        } else {
            self.pen.colors.accent_text
        }
    }

    /// Meridian: card title, with a switch for the row `toggle`.
    fn title(&mut self, text: &str, toggle: Option<(usize, bool)>) {
        let ink = self.pen.colors.ink;
        if self.phantom() {
            let card = self.layout.card;
            phantom_chrome::paint_flyout_frame(self.pen.canvas(), (W, H), card.h, text);
        }
        if let Some((index, on)) = toggle {
            if !self.phantom() {
                self.field(index);
            }
            if let Some(place) = self.layout.row(index) {
                let enabled = self.enabled(index);
                self.switch(place, on, enabled);
            }
        }
        if !self.phantom() {
            let y = self.y(11);
            self.pen.text(self.margin(), y, text, ink);
        }
    }

    /// Windows 10: square quick-action tile with a glyph and its name.
    fn tile(&mut self, index: usize, on: bool, label: &str, glyph: fn(f32, f32, bool) -> Layers) {
        let Some(place) = self.layout.row(index) else {
            return;
        };
        let c = self.pen.colors;
        let enabled = self.enabled(index);
        let (bg, ink) = match (enabled, on) {
            (false, _) => (c.pill_disabled, c.muted),
            (true, true) => (c.accent, c.on_accent),
            (true, false) => (c.pill_bg, c.ink),
        };
        self.pen.rect(place.x, place.y, place.w, place.h, bg);
        if self.view.selected == index {
            for inset in [0, 1] {
                self.pen.outline(
                    Rect {
                        x: place.x + inset,
                        y: place.y + inset,
                        w: place.w - 2 * inset,
                        h: place.h - 2 * inset,
                    },
                    ink,
                );
            }
        }
        let centre = (place.x + 18, place.y + place.h / 2);
        let layers = glyph(centre.0 as f32, centre.1 as f32, on);
        self.pen.glyph_in(&layers, ink);
        self.fitted(place.x + 34, centre.1 - 7, place.w - 38, label, ink);
    }

    fn enabled(&self, index: usize) -> bool {
        self.view.rows.get(index).is_some_and(|row| row.enabled)
    }

    /// The rice's own horizontal slider, or why there is none.
    fn slider(
        &mut self,
        level: Option<u16>,
        dimmed: bool,
        id: i32,
        glyph: &dyn Fn(f32, f32) -> Layers,
    ) {
        let Some(place) = self.layout.slider else {
            return;
        };
        let c = self.pen.colors;
        let (left, right) = track(self.look);
        let middle = place.y + place.h / 2;
        let at = level.map(|level| left + i32::from(level.min(100)) * (right - left) / 100);
        let focused = self
            .view
            .rows
            .get(self.view.selected)
            .is_some_and(|row| row.id == id);
        let fill = if dimmed { c.muted } else { c.accent };
        match self.look {
            Look::Ten => {
                self.pen.glyph_in(&glyph(28.0, middle as f32), c.ink);
                if let Some(at) = at {
                    self.pen
                        .rect(left, middle - 1, right - left, 2, c.slider_rest);
                    self.pen.rect(left, middle - 1, at - left, 2, fill);
                    let handle = Rect {
                        x: at - 4,
                        y: middle - 12,
                        w: 8,
                        h: 24,
                    };
                    self.pen
                        .rounded(handle, 4, if focused { c.ink } else { fill });
                }
            }
            Look::Meridian => {
                let bar = Rect {
                    x: left - 10,
                    y: middle - 10,
                    w: right - left + 20,
                    h: 20,
                };
                if focused {
                    let ring = Rect {
                        x: bar.x - 2,
                        y: bar.y - 2,
                        w: bar.w + 4,
                        h: bar.h + 4,
                    };
                    self.pen.rounded(ring, 12, c.accent);
                    let gap = Rect {
                        x: bar.x - 1,
                        y: bar.y - 1,
                        w: bar.w + 2,
                        h: bar.h + 2,
                    };
                    self.pen.rounded(gap, 11, c.surface);
                }
                self.pen.rounded(bar, 10, c.track_bg);
                if let Some(at) = at {
                    let filled = Rect {
                        w: at - left + 20,
                        ..bar
                    };
                    self.pen.rounded(filled, 10, fill);
                    let knob = Rect {
                        x: at - 10,
                        y: bar.y,
                        w: 20,
                        h: 20,
                    };
                    self.pen.rounded(knob, 10, c.border);
                    let face = Rect {
                        x: knob.x + 1,
                        y: knob.y + 1,
                        w: 18,
                        h: 18,
                    };
                    self.pen.rounded(face, 9, 0xffff_ffff);
                    // The knob covers the glyph near the left end.
                    if at - left > 22 {
                        let layers = glyph((bar.x + 13) as f32, middle as f32);
                        self.pen.glyph_in(&layers, 0xffff_ffff);
                    }
                }
            }
        }
    }
}

fn wifi_strength(signal: u8) -> WifiGlyph {
    WifiGlyph::Connected(match signal {
        0..=33 => 1,
        34..=66 => 2,
        _ => 3,
    })
}

fn wifi_tile_glyph(x: f32, y: f32, on: bool) -> Layers {
    glyphs::wifi_layers(
        x,
        y,
        if on {
            WifiGlyph::Connected(3)
        } else {
            WifiGlyph::Off
        },
    )
}

fn lock(x: f32, y: f32) -> Layers {
    Layers {
        ink: vec![
            Shape::RRect {
                c: (x, y + 2.0),
                half: (3.5, 2.8),
                r: 0.8,
            },
            Shape::Arc {
                c: (x, y - 0.8),
                r: 2.2,
                a0: std::f32::consts::PI,
                a1: 2.0 * std::f32::consts::PI,
                w: 1.1,
            },
        ],
        dim: Vec::new(),
    }
}

pub fn paint(canvas: &mut [u8], style: &PanelStyle, view: &View) {
    canvas.fill(0);
    let Some(look) = look(style) else {
        return;
    };
    let kind = view.state.kind;
    let layout = layout(style, look, kind, view.rows.len(), view.first);
    let mut pen = Pen::new(canvas, style);
    pen.card_frame(layout.card);
    let mut card = Card {
        pen,
        look,
        layout,
        view,
    };
    match kind {
        Kind::Network => paint_network(&mut card),
        Kind::Power => paint_power(&mut card),
        Kind::Bluetooth => paint_bluetooth(&mut card),
        Kind::Volume => paint_volume(&mut card),
        Kind::Notifications => {}
    }
}

// ---- Wi-Fi ------------------------------------------------------------------

/// What is known about a network, in words.
fn network_detail(net: &WifiNetwork) -> String {
    let secured = if net.secured {
        t("Secured")
    } else {
        t("Open network")
    };
    if net.active {
        format!("{}, {}", t("Connected"), secured.to_lowercase())
    } else if net.known {
        format!("{}, {}", t("Known network"), secured.to_lowercase())
    } else {
        secured.to_owned()
    }
}

fn paint_network(card: &mut Card) {
    let view = card.view;
    let c = card.pen.colors;
    let networks = view.rows.len().saturating_sub(2);
    let on = view.wifi_radio == WifiRadio::Enabled;
    let ten = card.look == Look::Ten;
    let list = if ten {
        Rect::new(1, card.y(4), W - 2, 160)
    } else {
        Rect::new(6, card.y(38), W - 12, 130)
    };
    if !ten {
        card.title(t("Wi-Fi"), Some((networks, on)));
        if !card.phantom() {
            card.divider(34);
        }
    }
    if let Some(prompt) = &view.state.prompt {
        let x = card.margin();
        let width = W - 2 * x;
        card.fitted(x, list.y + 10, width, &prompt.ssid, c.ink);
        card.pen
            .text(x, list.y + 30, t("Type the network key:"), c.muted);
        let field = Rect::new(x, list.y + 50, width, 28);
        card.pen.rounded(field, 7, c.accent);
        let inner = Rect::new(field.x + 1, field.y + 1, field.w - 2, field.h - 2);
        card.pen.rounded(inner, 6, c.surface);
        let dots = prompt.len().min(((field.w - 20) / 9) as usize) as i32;
        for i in 0..dots {
            let dot = Rect::new(field.x + 8 + i * 9, field.y + 11, 6, 6);
            card.pen.rounded(dot, 3, c.ink);
        }
        card.pen
            .rect(field.x + 8 + dots * 9, field.y + 6, 1, 16, c.ink);
        card.fitted(
            x,
            list.y + 90,
            width,
            t("Enter: Connect   Esc: Cancel"),
            c.muted,
        );
    } else if networks == 0 {
        let (heading, hint) = luna_popups::network_empty_state(view.wifi_radio, view.state);
        let hint = if view.wifi_radio == WifiRadio::Disabled {
            t("Turn Wi-Fi on to see networks nearby.").to_owned()
        } else {
            hint
        };
        let lines = wrap_rice_text(&hint, (W - 48) as u32, 4, card.pen.style());
        let mut y = list.y + ((list.h - 20 - lines.len() as i32 * 15) / 2).max(4);
        card.pen.center_text(W / 2, y, &heading, c.ink);
        y += 20;
        for line in &lines {
            card.pen.center_text(W / 2, y, line, c.muted);
            y += 15;
        }
    } else if let WifiList::Ready(found) = &view.state.wifi {
        for (index, net) in found.iter().enumerate().take(networks) {
            if let Some(place) = card.layout.row(index) {
                card.field(index);
                paint_network_row(card, index, place, net);
            }
        }
        let window = if ten { 4 } else { luna_popups::NET_WINDOW };
        if networks > window {
            let length = (list.h * window as i32 / networks as i32).max(16);
            let travel = list.h - length;
            let steps = (networks - window) as i32;
            let y = list.y + travel * (view.first as i32).min(steps) / steps;
            card.pen
                .rounded(Rect::new(W - 5, y, 3, length), 1, c.slider_rest);
        }
    }

    // What NetworkManager reports: scanning, connecting or the error.
    let (x, y, width) = if ten {
        (118, card.y(201), W - 118 - 12)
    } else {
        (14, card.y(170), W - 28)
    };
    let lines = wrap_rice_text(&view.network_status, width as u32, 2, card.pen.style());
    let y = y + if lines.len() < 2 { 7 } else { 0 };
    for (index, line) in lines.iter().enumerate() {
        card.pen.text(x, y + index as i32 * 14, line, c.muted);
    }
    if ten {
        card.divider(164);
        card.tile(networks, on, t("Wi-Fi"), wifi_tile_glyph);
    } else {
        card.divider(200);
    }
    card.link(
        networks + 1,
        t("Network & Internet settings"),
        t("Network Settings..."),
    );
}

fn paint_network_row(card: &mut Card, index: usize, place: Rect, net: &WifiNetwork) {
    let c = card.pen.colors;
    let ink = if card.enabled(index) { c.ink } else { c.muted };
    let middle = place.y + place.h / 2;
    let selected = card.view.selected == index;
    let action = match (selected, net.active) {
        (false, _) => "",
        (true, true) => t("Disconnect"),
        (true, false) => t("Connect"),
    };
    let action_width = rice_text_width(action, card.pen.style()) as i32;
    let strength = wifi_strength(net.signal);
    match card.look {
        Look::Ten => {
            card.pen
                .glyph_in(&glyphs::wifi_layers(26.0, middle as f32, strength), ink);
            let width = W - 48 - 16 - action_width - 8;
            card.fitted(48, place.y + 5, width, &net.ssid, ink);
            card.fitted(48, place.y + 21, width, &network_detail(net), c.muted);
            card.pen
                .text_right(W - 16, middle - 7, action, c.accent_text);
        }
        Look::Meridian => {
            let (bg, fg) = if net.active {
                (c.accent, 0xffff_ffff)
            } else {
                (c.pill_bg, ink)
            };
            // On a highlighted row the neutral disc needs its own tone.
            let bg = if selected && !net.active {
                c.track_bg
            } else {
                bg
            };
            card.pen.rounded(Rect::new(13, middle - 10, 20, 20), 10, bg);
            let at = (23.0, middle as f32);
            let wifi = glyphs::wifi_layers(at.0, at.1, strength).scaled(0.75, at);
            card.pen.glyph_in(&wifi, fg);
            let mut right = W - 14;
            if selected {
                let ink = card.action_ink();
                card.pen.text_right(right, middle - 7, action, ink);
                right -= action_width + 10;
            }
            if net.secured {
                card.pen
                    .glyph_in(&lock(right as f32 - 5.0, middle as f32), c.muted);
                right -= 16;
            }
            card.fitted(42, middle - 7, right - 42, &net.ssid, ink);
        }
    }
}

// ---- battery ----------------------------------------------------------------

fn paint_power(card: &mut Card) {
    let view = card.view;
    let c = card.pen.colors;
    let lines = luna_popups::power_lines(view.state.power.as_ref());
    let x = card.margin();
    let detail = view.state.power;
    let percent = detail.map(|d| format!("{}%", d.percent));
    let low = detail.is_some_and(|d| d.percent <= 15 && d.state != ChargeState::Charging);
    let level_ink = if low { RED } else { c.ink };
    let text_y = match card.look {
        Look::Ten => {
            if let (Some(detail), Some(percent)) = (detail, &percent) {
                let status = PowerStatus::Battery {
                    percent: detail.percent,
                    charging: detail.state == ChargeState::Charging,
                };
                let at = (36.0, card.y(26) as f32);
                let battery = win10_tray::battery(at.0, at.1, &status).scaled(1.8, at);
                card.pen.glyph_in(&battery, level_ink);
                let y = card.y(10);
                card.pen.sized_text(26.0, 64, y, percent, level_ink);
            }
            43
        }
        Look::Meridian => {
            card.title(t("Battery"), None);
            if let Some(percent) = &percent {
                let y = card.y(11);
                card.pen.text_right(W - 14, y, percent, level_ink);
            }
            card.divider(34);
            40
        }
    };
    // The first line repeats the percentage shown above.
    let shown = &lines[usize::from(detail.is_some())..];
    if let [only] = shown {
        for (index, line) in wrap_rice_text(only, (W - 2 * x) as u32, 2, card.pen.style())
            .iter()
            .enumerate()
        {
            let y = card.y(text_y + index as i32 * 15);
            card.pen.text(x, y, line, c.muted);
        }
    } else {
        for (index, line) in shown.iter().enumerate() {
            let y = card.y(text_y + index as i32 * 15);
            card.fitted(x, y, W - 2 * x, line, c.muted);
        }
    }

    let level = view.state.shown_brightness();
    let (readout, color) = if view.state.brightness_error {
        (t("Change failed").to_owned(), RED)
    } else {
        match (level, card.look) {
            (None, _) => (t("N/A").to_owned(), c.muted),
            (Some(level), Look::Ten) => (level.to_string(), c.ink),
            (Some(level), Look::Meridian) => (format!("{level}%"), c.muted),
        }
    };
    let readout_y = match card.look {
        Look::Ten => {
            card.divider(79);
            93
        }
        Look::Meridian => {
            card.divider(74);
            let y = card.y(80);
            card.pen.text(x, y, t("Brightness"), c.ink);
            80
        }
    };
    card.slider(level, false, ID_BRIGHT, &|x, y| Layers {
        ink: glyphs::sun_shapes(x, y),
        dim: Vec::new(),
    });
    let y = card.y(readout_y);
    // A long reason takes the place of the missing slider or its value.
    if card.look == Look::Ten && (level.is_none() || view.state.brightness_error) {
        if level.is_none() {
            card.pen.text(56, y, &readout, color);
        } else {
            card.pen.text_right(W - 10, card.y(106), &readout, color);
        }
    } else {
        card.pen.text_right(W - card.margin(), y, &readout, color);
    }
    card.divider(if card.look == Look::Ten { 121 } else { 133 });
    card.link(
        view.rows.len().saturating_sub(1),
        t("Battery settings"),
        t("Battery Settings..."),
    );
}

// ---- Bluetooth --------------------------------------------------------------

fn paint_bluetooth(card: &mut Card) {
    let view = card.view;
    let c = card.pen.colors;
    let x = card.margin();
    let top = bluetooth_top(card.look);
    let adapter = match &view.state.bluetooth {
        bluetooth::State::Ready(adapter) => Some(adapter),
        _ => None,
    };
    let on = adapter.is_some_and(|adapter| adapter.powered);
    match card.look {
        Look::Ten => {
            let y = card.y(11);
            card.pen.text(x, y, t("Bluetooth"), c.ink);
        }
        Look::Meridian => {
            card.title(t("Bluetooth"), Some((0, on)));
            if !card.phantom() {
                card.divider(34);
            }
        }
    }
    let color = if view.state.bt_error.is_some() {
        RED
    } else {
        c.muted
    };
    let status = luna_popups::bluetooth_status_text(view.state);
    let mut width = W - 2 * x;
    if let Some(adapter) = adapter.filter(|adapter| adapter.more > 0) {
        let more = tf("+{} more", &[&adapter.more]);
        let y = card.y(top - 20);
        card.pen.text_right(W - x, y, &more, c.muted);
        width -= rice_text_width(&more, card.pen.style()) as i32 + 8;
    }
    let y = card.y(top - 20);
    card.fitted(x, y, width, &status, color);
    for (index, device) in luna_popups::choosable_devices(view.state).enumerate() {
        paint_device_row(card, index + 1, device);
    }
    let devices = if card.phantom() {
        luna_popups::BT_CHOICES
    } else {
        view.rows.len().saturating_sub(2)
    };
    card.divider(top + 24 * devices as i32 + 3);
    if card.look == Look::Ten {
        card.tile(0, on, t("Bluetooth"), glyphs::bluetooth_layers);
    }
    card.link(
        view.rows.len().saturating_sub(1),
        t("Bluetooth Settings"),
        t("Bluetooth Settings..."),
    );
}

/// A paired device, with what a click on it does.
fn paint_device_row(card: &mut Card, index: usize, device: &bluetooth::Device) {
    let c = card.pen.colors;
    let Some(place) = card.layout.row(index) else {
        return;
    };
    card.field(index);
    let middle = place.y + place.h / 2;
    let (bg, ink) = if device.connected {
        (c.accent, c.on_accent)
    } else {
        (c.track_bg, c.ink)
    };
    let (left, ink) = match card.look {
        Look::Ten => (16, c.ink),
        Look::Meridian => {
            card.pen.rounded(Rect::new(13, middle - 10, 20, 20), 10, bg);
            (14, ink)
        }
    };
    let at = (left as f32 + 9.0, middle as f32);
    let glyph = glyphs::bluetooth_layers(at.0, at.1, true).scaled(0.75, at);
    card.pen.glyph_in(&glyph, ink);
    let state = match (card.view.selected == index, device.connected) {
        (true, true) => t("Disconnect"),
        (true, false) => t("Connect"),
        (false, true) => t("Connected"),
        (false, false) => "",
    };
    let right = W - 14;
    let ink = card.action_ink();
    card.pen.text_right(right, middle - 7, state, ink);
    let width = right - left - 28 - rice_text_width(state, card.pen.style()) as i32 - 8;
    card.fitted(left + 28, middle - 7, width, &device.name, c.ink);
}

// ---- sound ------------------------------------------------------------------

fn paint_volume(card: &mut Card) {
    let view = card.view;
    let c = card.pen.colors;
    card.title(t("Volume"), None);
    let readout = match (view.volume, view.muted) {
        (None, _) => t("N/A").to_owned(),
        (Some(_), true) => t("Muted").to_owned(),
        (Some(level), false) => format!("{level}%"),
    };
    let y = card.y(11);
    card.pen.text_right(W - 14, y, &readout, c.muted);
    card.slider(view.volume, view.muted, ID_SLIDER, &|x, y| {
        glyphs::audio_layers(x, y, view.volume.unwrap_or(0), view.muted, true).scaled(0.8, (x, y))
    });
    card.divider(65);
    let problem = luna_popups::sink_status_text(view.state);
    let color = if view.state.sink_error.is_some() {
        RED
    } else {
        c.muted
    };
    let heading = problem.unwrap_or_else(|| t("Output device").to_owned());
    let y = card.y(70);
    card.fitted(14, y, W - 28, &heading, color);

    let rows = view.rows.len();
    let count = rows.saturating_sub(VOLUME_LEADING_ROWS + 2);
    for (index, sink) in luna_popups::visible_sinks(view.state)
        .iter()
        .take(count)
        .enumerate()
    {
        let row = VOLUME_LEADING_ROWS + index;
        let Some(place) = card.layout.row(row) else {
            continue;
        };
        card.field(row);
        let middle = place.y + place.h / 2;
        let (bg, fg) = match (sink.default, view.selected == row) {
            (true, _) => (c.accent, 0xffff_ffff),
            (false, true) => (c.track_bg, c.ink),
            (false, false) => (c.pill_bg, c.ink),
        };
        card.pen.rounded(Rect::new(13, middle - 10, 20, 20), 10, bg);
        let at = (23.0, middle as f32);
        let speaker = glyphs::audio_layers(at.0, at.1, 60, false, true).scaled(0.7, at);
        card.pen.glyph_in(&speaker, fg);
        let ink = if card.enabled(row) { c.ink } else { c.muted };
        card.fitted(42, middle - 7, W - 42 - 14, &sink.label, ink);
    }
    let divider = 88 + 24 * count.min(SINK_SLOTS) as i32;
    card.divider(divider);
    if rows >= 2 {
        let mute = rows - 2;
        card.field(mute);
        if let Some(place) = card.layout.row(mute) {
            let enabled = card.enabled(mute);
            card.switch(place, view.muted, enabled);
            card.pen.text(14, place.y + 5, t("Mute"), c.ink);
        }
        card.link(rows - 1, t("Sound settings"), t("Sound settings..."));
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        luna_popups::CardState,
        power::Detail,
        recipe::{self, ColorScheme},
    };

    const KINDS: [Kind; 4] = [Kind::Network, Kind::Power, Kind::Bluetooth, Kind::Volume];

    fn styles() -> Vec<PanelStyle> {
        ["win10", "meridian"]
            .into_iter()
            .map(|name| recipe::load(name).expect(name))
            .collect()
    }

    fn inside(outer: Rect, inner: Rect) -> bool {
        inner.x >= outer.x
            && inner.y >= outer.y
            && inner.x + inner.w <= outer.x + outer.w
            && inner.y + inner.h <= outer.y + outer.h
    }

    #[test]
    fn every_layout_fits_the_surface_and_never_overlaps() {
        for style in styles() {
            let look = look(&style).unwrap();
            for kind in KINDS {
                // Most rows: 12 networks, 4 sinks, 4 Bluetooth devices.
                let most = match kind {
                    Kind::Network => 14,
                    Kind::Volume => 7,
                    Kind::Power => 5,
                    _ => 6,
                };
                for rows in 0..=most {
                    let layout = layout(&style, look, kind, rows, 0);
                    let surface = Rect::new(0, 0, W, H);
                    assert!(inside(surface, layout.card), "{look:?} {kind:?} {rows}");
                    let mut places: Vec<Rect> = layout.rows.iter().map(|(_, r)| *r).collect();
                    places.extend(layout.slider);
                    for (i, a) in places.iter().enumerate() {
                        assert!(inside(layout.card, *a), "{look:?} {kind:?} {rows} {i}");
                        for b in &places[i + 1..] {
                            let apart = a.x + a.w <= b.x
                                || b.x + b.w <= a.x
                                || a.y + a.h <= b.y
                                || b.y + b.h <= a.y;
                            assert!(apart, "{look:?} {kind:?} {rows}: {a:?} {b:?}");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn hits_follow_the_shared_row_order_and_the_scroll_window() {
        for style in styles() {
            let look = look(&style).unwrap();
            for (kind, rows, first) in [
                (Kind::Network, 9, 2),
                (Kind::Power, 5, 0),
                (Kind::Bluetooth, 4, 0),
                (Kind::Volume, 5, 0),
            ] {
                let layout = layout(&style, look, kind, rows, first);
                for (index, place) in &layout.rows {
                    let x = f64::from(place.x + place.w / 2);
                    let y = f64::from(place.y + place.h / 2);
                    assert_eq!(hit(&style, kind, rows, first, x, y), Hit::Row(*index));
                }
                if kind == Kind::Network {
                    let shown = network_window(&style);
                    assert_eq!(layout.rows[0].0, 2);
                    assert!(layout.row(2 + shown - 1).is_some());
                    assert!(layout.row(7).is_some() && layout.row(8).is_some());
                }
                assert_eq!(hit(&style, kind, rows, first, -1.0, 5.0), Hit::Outside);
                assert_eq!(hit(&style, kind, rows, first, f64::NAN, 5.0), Hit::Outside);
            }
        }
    }

    #[test]
    fn sliders_reach_both_ends_and_the_screen_never_goes_dark() {
        for style in styles() {
            assert_eq!(slider_value(&style, Kind::Volume, 0.0), 0);
            assert_eq!(slider_value(&style, Kind::Volume, 400.0), 100);
            assert_eq!(
                slider_value(&style, Kind::Power, 0.0),
                brightness::MIN_PERCENT
            );
            assert_eq!(
                slider_value(&style, Kind::Power, f64::NAN),
                brightness::MIN_PERCENT
            );
            let layout = layout(&style, look(&style).unwrap(), Kind::Power, 5, 0);
            let slider = layout.slider.unwrap();
            let y = f64::from(slider.y + slider.h / 2);
            assert_eq!(
                hit(&style, Kind::Power, 5, 0, 144.0, y),
                Hit::Brightness(50)
            );
        }
    }

    #[test]
    fn cards_paint_only_inside_their_frame() {
        for mut style in styles() {
            for scheme in [ColorScheme::Light, ColorScheme::Dark] {
                style.active_scheme = scheme;
                for kind in KINDS.into_iter().filter(|kind| handles(&style, *kind)) {
                    let mut state = CardState::new(kind);
                    state.power = Some(Detail {
                        percent: 12,
                        state: ChargeState::Discharging,
                        minutes: Some(74),
                    });
                    state.brightness = Some(40);
                    let rows = match kind {
                        Kind::Power => luna_popups::power_rows(&state),
                        Kind::Bluetooth => luna_popups::bluetooth_rows(&state),
                        _ => Vec::new(),
                    };
                    let view = View {
                        state: &state,
                        rows: &rows,
                        selected: 0,
                        first: 0,
                        volume: Some(64),
                        muted: false,
                        network_status: "Scanning".into(),
                        wifi_radio: WifiRadio::Enabled,
                    };
                    let mut canvas = vec![0_u8; (W * H * 4) as usize];
                    paint(&mut canvas, &style, &view);
                    let card = layout(&style, look(&style).unwrap(), kind, rows.len(), 0).card;
                    for (i, pixel) in canvas.chunks_exact(4).enumerate() {
                        let y = i as i32 / W;
                        if y < card.y || y >= card.y + card.h {
                            assert_eq!(pixel[3], 0, "{kind:?} paints at row {y}");
                        }
                    }
                    assert!(canvas.iter().any(|b| *b != 0));
                }
            }
        }
    }
}
