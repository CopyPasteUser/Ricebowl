//! Meridian Control Center (Phase M6): Big Sur-style floating matte sheet
//! backed exclusively by real Linux state and shared adapters:
//! - Wi-Fi & Bluetooth tiles (toggle radio or open the shared Network/Bluetooth card)
//! - Focus / Do Not Disturb (Mako-backed `luna_notifications`)
//! - Dark Mode (live `color_scheme` override)
//! - Display brightness slider (`brightness.rs` — hidden without a backlight)
//! - Sound slider + output device list (`system_status` sinks)
//! - Keyboard brightness slider (`/sys/class/leds/*kbd_backlight*` — hidden when absent)
//! - Now Playing (`media_keys` / `playerctl` — hidden when nothing is active)
//!
//! No AirDrop, no Screen Mirroring. One single function (`Layout::compute`)
//! decides which sections exist and their exact rectangles, consumed identically
//! by painting, pointer hit-testing, slider dragging, and keyboard focus.

use crate::{
    brightness,
    luna_notifications::{self, Dnd},
    media_keys::{NowPlaying, Playback},
    menu_chrome, meridian_glyphs as glyphs,
    night_shift::NightShift,
    power_mode::{Mode, PowerMode},
    raster,
    recipe::{ColorScheme, PanelStyle},
    system_status::{Audio, BluetoothRadio, Sink, SinkList, SystemStatus, WifiRadio},
    text_render::{draw_rice_text, rice_text_width},
    ui_language::t,
};

pub const WIDTH: u32 = 316;
const PAD: i32 = 12;
const GAP: i32 = 10;
const INNER_W: i32 = WIDTH as i32 - PAD * 2;
const HALF_W: i32 = (INNER_W - GAP) / 2;
const TOP_BLOCK_H: i32 = 112;
const SLIDER_CARD_H: i32 = 62;
const SOUND_BASE_H: i32 = 76;
const SINK_ROW_H: i32 = 20;
const MAX_CC_SINKS: usize = 3;
const NOW_PLAYING_H: i32 = 64;
const NIGHT_H: i32 = 50;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub w: i32,
    pub h: i32,
}

impl Rect {
    pub const fn new(x: i32, y: i32, w: i32, h: i32) -> Self {
        Self { x, y, w, h }
    }

    pub fn contains(&self, x: f64, y: f64) -> bool {
        x >= f64::from(self.x)
            && y >= f64::from(self.y)
            && x < f64::from(self.x + self.w)
            && y < f64::from(self.y + self.h)
    }
}

#[derive(Debug, Clone)]
pub struct ControlCenterState {
    pub wifi_busy: bool,
    pub wifi_error: Option<String>,
    pub bt_busy: bool,
    pub bt_error: Option<String>,
    pub dnd: luna_notifications::State,
    pub dnd_busy: bool,
    pub dnd_error: Option<&'static str>,
    pub night: NightShift,
    pub night_busy: bool,
    pub power_mode: PowerMode,
    pub power_busy: bool,
    pub display_brightness: Option<u16>,
    pub display_override: Option<u16>,
    pub display_error: bool,
    pub dragging_display: bool,
    pub volume_override: Option<u16>,
    pub dragging_volume: bool,
    pub sinks: SinkList,
    pub sink_pending: Option<String>,
    pub sink_error: Option<String>,
    pub kbd_brightness: Option<u16>,
    pub kbd_override: Option<u16>,
    pub kbd_error: bool,
    pub dragging_kbd: bool,
    pub now_playing: Option<NowPlaying>,
    pub media_busy: bool,
    pub focused: Option<Hit>,
    pub hovered: Option<Hit>,
}

impl ControlCenterState {
    pub fn new(display_brightness: Option<u16>, kbd_brightness: Option<u16>) -> Self {
        Self {
            wifi_busy: false,
            wifi_error: None,
            bt_busy: false,
            bt_error: None,
            dnd: luna_notifications::State::Loading,
            dnd_busy: false,
            dnd_error: None,
            night: NightShift::Loading,
            night_busy: false,
            power_mode: PowerMode::Loading,
            power_busy: false,
            display_brightness,
            display_override: None,
            display_error: false,
            dragging_display: false,
            volume_override: None,
            dragging_volume: false,
            sinks: SinkList::Loading,
            sink_pending: None,
            sink_error: None,
            kbd_brightness,
            kbd_override: None,
            kbd_error: false,
            dragging_kbd: false,
            now_playing: None,
            media_busy: false,
            focused: None,
            hovered: None,
        }
    }

    pub fn shown_display(&self) -> Option<u16> {
        self.display_override.or(self.display_brightness)
    }

    pub fn shown_volume(&self, status: &SystemStatus) -> Option<u16> {
        self.volume_override.or_else(|| status.volume_level())
    }

    pub fn shown_kbd(&self) -> Option<u16> {
        self.kbd_override.or(self.kbd_brightness)
    }

    pub fn has_display_slider(&self) -> bool {
        self.shown_display().is_some()
    }

    pub fn has_kbd_slider(&self) -> bool {
        self.shown_kbd().is_some()
    }

    pub fn has_now_playing(&self) -> bool {
        self.now_playing.is_some()
    }

    pub fn visible_sinks(&self) -> Vec<&Sink> {
        match &self.sinks {
            SinkList::Ready(_, list) => list.iter().take(MAX_CC_SINKS).collect(),
            _ => Vec::new(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hit {
    WifiToggle,
    WifiList,
    BtToggle,
    BtList,
    FocusToggle,
    DarkModeToggle,
    NightShiftToggle,
    PowerModeNext,
    DisplaySlider(u16),
    SoundSlider(u16),
    SoundMute,
    SoundSink(usize),
    KbdSlider(u16),
    MediaPrev,
    MediaPlayPause,
    MediaNext,
}

/// Single authoritative layout computed from `ControlCenterState`. Every
/// painter, hit-test, slider drag, and keyboard focus step uses this struct.
#[derive(Debug, Clone)]
pub struct Layout {
    pub height: u32,
    pub conn_card: Rect,
    pub wifi_row: Rect,
    pub wifi_icon: Rect,
    pub bt_row: Rect,
    pub bt_icon: Rect,
    pub focus_card: Rect,
    pub dark_card: Rect,
    pub night_card: Rect,
    pub power_card: Rect,
    pub display_card: Option<Rect>,
    pub display_track: Option<Rect>,
    pub sound_card: Rect,
    pub sound_track: Rect,
    pub sound_mute: Rect,
    pub sound_sinks: Vec<Rect>,
    pub kbd_card: Option<Rect>,
    pub kbd_track: Option<Rect>,
    pub media_card: Option<Rect>,
    pub media_prev: Option<Rect>,
    pub media_play: Option<Rect>,
    pub media_next: Option<Rect>,
}

impl Layout {
    pub fn compute(state: &ControlCenterState) -> Self {
        let mut y = PAD;
        let conn_card = Rect::new(PAD, y, HALF_W, TOP_BLOCK_H);
        let wifi_row = Rect::new(PAD + 8, y + 8, HALF_W - 16, 44);
        let wifi_icon = Rect::new(PAD + 10, y + 16, 28, 28);
        let bt_row = Rect::new(PAD + 8, y + 58, HALF_W - 16, 44);
        let bt_icon = Rect::new(PAD + 10, y + 66, 28, 28);

        let rx = PAD + HALF_W + GAP;
        let small_h = (TOP_BLOCK_H - GAP) / 2;
        let focus_card = Rect::new(rx, y, HALF_W, small_h);
        let dark_card = Rect::new(rx, y + small_h + GAP, HALF_W, small_h);
        y += TOP_BLOCK_H + GAP;
        let night_card = Rect::new(PAD, y, HALF_W, NIGHT_H);
        let power_card = Rect::new(rx, y, HALF_W, NIGHT_H);
        y += NIGHT_H + GAP;

        let (display_card, display_track) = if state.has_display_slider() {
            let card = Rect::new(PAD, y, INNER_W, SLIDER_CARD_H);
            let track = Rect::new(PAD + 12, y + 32, INNER_W - 24, 22);
            y += SLIDER_CARD_H + GAP;
            (Some(card), Some(track))
        } else {
            (None, None)
        };

        let sink_count = state.visible_sinks().len();
        let extra_sink_h = if sink_count > 0 {
            sink_count as i32 * SINK_ROW_H + 6
        } else {
            18
        };
        let sound_h = SOUND_BASE_H + extra_sink_h;
        let sound_card = Rect::new(PAD, y, INNER_W, sound_h);
        let sound_mute = Rect::new(PAD + 12, y + 32, 24, 22);
        let sound_track = Rect::new(PAD + 42, y + 32, INNER_W - 54, 22);
        let mut sound_sinks = Vec::with_capacity(sink_count);
        for i in 0..sink_count {
            sound_sinks.push(Rect::new(
                PAD + 10,
                y + 66 + i as i32 * SINK_ROW_H,
                INNER_W - 20,
                SINK_ROW_H - 2,
            ));
        }
        y += sound_h + GAP;

        let (kbd_card, kbd_track) = if state.has_kbd_slider() {
            let card = Rect::new(PAD, y, INNER_W, SLIDER_CARD_H);
            let track = Rect::new(PAD + 12, y + 32, INNER_W - 24, 22);
            y += SLIDER_CARD_H + GAP;
            (Some(card), Some(track))
        } else {
            (None, None)
        };

        let (media_card, media_prev, media_play, media_next) = if state.has_now_playing() {
            let card = Rect::new(PAD, y, INNER_W, NOW_PLAYING_H);
            let btn_y = y + 20;
            let next = Rect::new(PAD + INNER_W - 34, btn_y, 24, 24);
            let play = Rect::new(PAD + INNER_W - 62, btn_y, 24, 24);
            let prev = Rect::new(PAD + INNER_W - 90, btn_y, 24, 24);
            y += NOW_PLAYING_H + GAP;
            (Some(card), Some(prev), Some(play), Some(next))
        } else {
            (None, None, None, None)
        };

        let height = (y - GAP + PAD).max(160) as u32;
        Self {
            height,
            conn_card,
            wifi_row,
            wifi_icon,
            bt_row,
            bt_icon,
            focus_card,
            dark_card,
            night_card,
            power_card,
            display_card,
            display_track,
            sound_card,
            sound_track,
            sound_mute,
            sound_sinks,
            kbd_card,
            kbd_track,
            media_card,
            media_prev,
            media_play,
            media_next,
        }
    }

    pub fn slider_percent(track: Rect, x: f64, min_percent: u16) -> u16 {
        if !x.is_finite() {
            return min_percent;
        }
        let left = f64::from(track.x + 8);
        let right = f64::from(track.x + track.w - 8).max(left + 1.0);
        let frac = ((x - left) / (right - left)).clamp(0.0, 1.0);
        ((frac * 100.0).round() as u16).clamp(min_percent, 100)
    }

    pub fn hit(&self, x: f64, y: f64) -> Option<Hit> {
        if !x.is_finite()
            || !y.is_finite()
            || x < 0.0
            || y < 0.0
            || x >= f64::from(WIDTH)
            || y >= f64::from(self.height)
        {
            return None;
        }
        if self.wifi_icon.contains(x, y) {
            return Some(Hit::WifiToggle);
        }
        if self.wifi_row.contains(x, y) {
            return Some(Hit::WifiList);
        }
        if self.bt_icon.contains(x, y) {
            return Some(Hit::BtToggle);
        }
        if self.bt_row.contains(x, y) {
            return Some(Hit::BtList);
        }
        if self.focus_card.contains(x, y) {
            return Some(Hit::FocusToggle);
        }
        if self.dark_card.contains(x, y) {
            return Some(Hit::DarkModeToggle);
        }
        if self.night_card.contains(x, y) {
            return Some(Hit::NightShiftToggle);
        }
        if self.power_card.contains(x, y) {
            return Some(Hit::PowerModeNext);
        }
        if let Some(track) = self.display_track {
            if track.contains(x, y) {
                return Some(Hit::DisplaySlider(Self::slider_percent(
                    track,
                    x,
                    brightness::MIN_PERCENT,
                )));
            }
        }
        if self.sound_mute.contains(x, y) {
            return Some(Hit::SoundMute);
        }
        if self.sound_track.contains(x, y) {
            return Some(Hit::SoundSlider(Self::slider_percent(
                self.sound_track,
                x,
                0,
            )));
        }
        for (i, r) in self.sound_sinks.iter().enumerate() {
            if r.contains(x, y) {
                return Some(Hit::SoundSink(i));
            }
        }
        if let Some(track) = self.kbd_track {
            if track.contains(x, y) {
                return Some(Hit::KbdSlider(Self::slider_percent(track, x, 0)));
            }
        }
        if self.media_prev.is_some_and(|r| r.contains(x, y)) {
            return Some(Hit::MediaPrev);
        }
        if self.media_play.is_some_and(|r| r.contains(x, y)) {
            return Some(Hit::MediaPlayPause);
        }
        if self.media_next.is_some_and(|r| r.contains(x, y)) {
            return Some(Hit::MediaNext);
        }
        None
    }

    pub fn focus_order(&self) -> Vec<Hit> {
        let mut order = vec![
            Hit::WifiToggle,
            Hit::WifiList,
            Hit::BtToggle,
            Hit::BtList,
            Hit::FocusToggle,
            Hit::DarkModeToggle,
            Hit::NightShiftToggle,
            Hit::PowerModeNext,
        ];
        if self.display_track.is_some() {
            order.push(Hit::DisplaySlider(0));
        }
        order.push(Hit::SoundMute);
        order.push(Hit::SoundSlider(0));
        for i in 0..self.sound_sinks.len() {
            order.push(Hit::SoundSink(i));
        }
        if self.kbd_track.is_some() {
            order.push(Hit::KbdSlider(0));
        }
        if self.media_card.is_some() {
            order.push(Hit::MediaPrev);
            order.push(Hit::MediaPlayPause);
            order.push(Hit::MediaNext);
        }
        order
    }
}

#[derive(Clone, Copy)]
struct Colors {
    sheet: u32,
    card: u32,
    border: u32,
    ink: u32,
    muted: u32,
    accent: u32,
    track: u32,
    pill_off: u32,
    danger: u32,
}

fn palette(style: &PanelStyle) -> Colors {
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
    let sheet = if is_dark {
        menu_chrome::blend(surface, 0xff00_0000, 35)
    } else {
        menu_chrome::blend(surface, 0xffd8_deea, 55)
    };
    let card = if is_dark {
        menu_chrome::blend(surface, 0xffff_ffff, 14)
    } else {
        0xffff_ffff
    };
    let muted = menu_chrome::blend(ink, surface, if is_dark { 115 } else { 130 });
    let track = if is_dark {
        menu_chrome::blend(card, 0xffff_ffff, 36)
    } else {
        menu_chrome::blend(card, 0xff00_0000, 28)
    };
    let pill_off = if is_dark {
        menu_chrome::blend(card, 0xffff_ffff, 26)
    } else {
        menu_chrome::blend(card, 0xff00_0000, 20)
    };
    Colors {
        sheet,
        card,
        border,
        ink,
        muted,
        accent,
        track,
        pill_off,
        danger: 0xffd9_382e,
    }
}

pub fn paint(
    canvas: &mut [u8],
    state: &ControlCenterState,
    status: &SystemStatus,
    style: &PanelStyle,
) -> Layout {
    let layout = Layout::compute(state);
    let (w, h) = (WIDTH, layout.height);
    let c = palette(style);
    canvas.fill(0);

    // Outer floating translucent glass sheet
    let sheet_glass = menu_chrome::premultiply(c.sheet, 0xea);
    let border_glass = menu_chrome::premultiply(c.border, 0xd8);
    raster::fill_rounded_rect(canvas, w, h, 0, 0, w, h, 16, border_glass);
    raster::fill_rounded_rect(canvas, w, h, 1, 1, w - 2, h - 2, 15, sheet_glass);

    // 1. Connectivity block (Wi-Fi + Bluetooth)
    draw_card(canvas, w, h, layout.conn_card, c);
    let wifi_on = status.wifi == WifiRadio::Enabled;
    let wifi_avail = status.wifi != WifiRadio::Unavailable;
    let wifi_sub = if state.wifi_busy {
        t("Applying...")
    } else if state.wifi_error.is_some() {
        t("Failed")
    } else {
        match status.wifi {
            WifiRadio::Enabled => t("On"),
            WifiRadio::Disabled => t("Off"),
            WifiRadio::Unavailable => t("Unavailable"),
        }
    };
    draw_conn_row(
        canvas,
        w,
        h,
        layout.wifi_row,
        layout.wifi_icon,
        t("Wi-Fi"),
        wifi_sub,
        wifi_on,
        wifi_avail,
        state.wifi_error.is_some(),
        style,
        c,
        true,
    );

    let bt_on = status.bluetooth == BluetoothRadio::Enabled;
    let bt_avail = status.bluetooth != BluetoothRadio::Unavailable;
    let bt_sub = if state.bt_busy {
        t("Applying...")
    } else if state.bt_error.is_some() {
        t("Failed")
    } else {
        match status.bluetooth {
            BluetoothRadio::Enabled => t("On"),
            BluetoothRadio::Disabled => t("Off"),
            BluetoothRadio::Unavailable => t("Unavailable"),
        }
    };
    draw_conn_row(
        canvas,
        w,
        h,
        layout.bt_row,
        layout.bt_icon,
        t("Bluetooth"),
        bt_sub,
        bt_on,
        bt_avail,
        state.bt_error.is_some(),
        style,
        c,
        false,
    );

    // 2. Focus / Do Not Disturb tile
    draw_card(canvas, w, h, layout.focus_card, c);
    let (dnd_on, dnd_avail, dnd_sub, dnd_err) = if state.dnd_busy {
        (false, true, t("Applying..."), false)
    } else if let Some(err) = state.dnd_error {
        (false, true, t(err), true)
    } else {
        match &state.dnd {
            luna_notifications::State::Loading => (false, false, t("Loading..."), false),
            luna_notifications::State::Unavailable(_) => (false, false, t("Unavailable"), false),
            luna_notifications::State::Failed(_) => (false, false, t("Failed"), true),
            luna_notifications::State::Ready(ready) => match ready.dnd {
                Dnd::On => (true, true, t("On"), false),
                Dnd::Off => (false, true, t("Off"), false),
                Dnd::Unavailable(_) => (false, false, t("Unavailable"), false),
            },
        }
    };
    draw_small_tile(
        canvas,
        w,
        h,
        layout.focus_card,
        t("Focus"),
        dnd_sub,
        dnd_on,
        dnd_avail,
        dnd_err,
        style,
        c,
        Picture::Moon,
    );

    // 3. Dark Mode tile
    draw_card(canvas, w, h, layout.dark_card, c);
    let is_dark = style.active_scheme == ColorScheme::Dark;
    draw_small_tile(
        canvas,
        w,
        h,
        layout.dark_card,
        t("Dark Mode"),
        if is_dark { t("On") } else { t("Off") },
        is_dark,
        true,
        false,
        style,
        c,
        Picture::Contrast,
    );

    // 3b. Night Shift tile: real state from the Python backend, never assumed.
    draw_card(canvas, w, h, layout.night_card, c);
    let (night_on, night_avail, night_sub, night_err) = if state.night_busy {
        (false, true, t("Applying..."), false)
    } else {
        match state.night {
            NightShift::Loading => (false, false, t("Loading..."), false),
            NightShift::Unavailable => (false, false, t("Unavailable"), false),
            NightShift::Failed => (false, true, t("Failed"), true),
            NightShift::On => (true, true, t("On"), false),
            NightShift::Off => (false, true, t("Off"), false),
        }
    };
    draw_small_tile(
        canvas,
        w,
        h,
        layout.night_card,
        t("Night Shift"),
        night_sub,
        night_on,
        night_avail,
        night_err,
        style,
        c,
        Picture::WarmSun,
    );

    // 3c. Power mode: one press goes to the next mode this machine supports.
    draw_card(canvas, w, h, layout.power_card, c);
    let active = state.power_mode.active();
    draw_small_tile(
        canvas,
        w,
        h,
        layout.power_card,
        t("Power Mode"),
        if state.power_busy {
            t("Applying...")
        } else {
            state.power_mode.text()
        },
        active == Some(Mode::Performance),
        state.power_mode.next().is_some(),
        false,
        style,
        c,
        Picture::Gauge(active),
    );

    // 4. Display brightness slider (only if backlight present)
    if let (Some(card), Some(track)) = (layout.display_card, layout.display_track) {
        draw_card(canvas, w, h, card, c);
        draw_rice_text(
            canvas,
            w,
            h,
            (card.x + 12) as u32,
            (card.y + 10) as u32,
            t("Display"),
            c.ink,
            style,
        );
        let readout = if state.display_error {
            t("Change failed").to_owned()
        } else {
            state
                .shown_display()
                .map_or_else(|| t("N/A").to_owned(), |v| format!("{v}%"))
        };
        let rw = rice_text_width(&readout, style);
        draw_rice_text(
            canvas,
            w,
            h,
            (card.x + card.w - 12) as u32 - rw,
            (card.y + 10) as u32,
            &readout,
            if state.display_error {
                c.danger
            } else {
                c.muted
            },
            style,
        );
        draw_slider(canvas, w, h, track, state.shown_display(), c);
    }

    // 5. Sound slider + output devices
    draw_card(canvas, w, h, layout.sound_card, c);
    draw_rice_text(
        canvas,
        w,
        h,
        (layout.sound_card.x + 12) as u32,
        (layout.sound_card.y + 10) as u32,
        t("Sound"),
        c.ink,
        style,
    );
    let vol = state.shown_volume(status);
    let muted = status.audio == Audio::Muted;
    let vol_readout = match (vol, muted) {
        (None, _) => t("N/A").to_owned(),
        (Some(_), true) => t("Muted").to_owned(),
        (Some(v), false) => format!("{v}%"),
    };
    let vrw = rice_text_width(&vol_readout, style);
    draw_rice_text(
        canvas,
        w,
        h,
        (layout.sound_card.x + layout.sound_card.w - 12) as u32 - vrw,
        (layout.sound_card.y + 10) as u32,
        &vol_readout,
        c.muted,
        style,
    );
    // Mute button
    let mr = layout.sound_mute;
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        mr.x as u32,
        mr.y as u32,
        mr.w as u32,
        mr.h as u32,
        6,
        if muted { c.accent } else { c.pill_off },
    );
    let m_ink = if muted { 0xffff_ffff } else { c.ink };
    let mx = (mr.x + 5) as u32;
    let my = (mr.y + 8) as u32;
    raster::fill_rect(canvas, w, h, mx, my, 3, 6, m_ink);
    raster::fill_rect(canvas, w, h, mx + 3, my - 2, 2, 10, m_ink);
    if muted {
        for i in 0..5_u32 {
            raster::fill_rect(canvas, w, h, mx + 7 + i, my + i, 1, 1, m_ink);
            raster::fill_rect(canvas, w, h, mx + 11 - i, my + i, 1, 1, m_ink);
        }
    } else {
        raster::fill_rect(canvas, w, h, mx + 7, my, 1, 6, m_ink);
        raster::fill_rect(canvas, w, h, mx + 9, my - 1, 1, 8, m_ink);
    }
    draw_slider(
        canvas,
        w,
        h,
        layout.sound_track,
        if muted { Some(0) } else { vol },
        c,
    );

    // Output sinks
    let sinks = state.visible_sinks();
    if sinks.is_empty() {
        let msg = match &state.sinks {
            SinkList::Loading => t("Loading..."),
            SinkList::Unavailable(reason) => reason.as_str(),
            SinkList::Ready(_, _) => t("Unavailable"),
        };
        let fitted = fit_text(msg, (layout.sound_card.w - 24) as u32, style);
        draw_rice_text(
            canvas,
            w,
            h,
            (layout.sound_card.x + 12) as u32,
            (layout.sound_card.y + 66) as u32,
            &fitted,
            c.muted,
            style,
        );
    } else {
        for (i, sink) in sinks.iter().enumerate() {
            let sr = layout.sound_sinks[i];
            let hl = state.hovered == Some(Hit::SoundSink(i))
                || state.focused == Some(Hit::SoundSink(i));
            if hl {
                raster::fill_rounded_rect(
                    canvas,
                    w,
                    h,
                    sr.x as u32,
                    sr.y as u32,
                    sr.w as u32,
                    sr.h as u32,
                    5,
                    c.accent,
                );
            }
            let dot = if hl {
                0xffff_ffff
            } else if sink.default {
                c.accent
            } else {
                c.track
            };
            raster::fill_rounded_rect(
                canvas,
                w,
                h,
                (sr.x + 4) as u32,
                (sr.y + 5) as u32,
                8,
                8,
                4,
                dot,
            );
            let label = fit_text(&sink.label, (sr.w - 22) as u32, style);
            draw_rice_text(
                canvas,
                w,
                h,
                (sr.x + 16) as u32,
                (sr.y + 4) as u32,
                &label,
                if hl { 0xffff_ffff } else { c.ink },
                style,
            );
        }
    }

    // 6. Keyboard brightness slider (only if *kbd_backlight* + write tool exist)
    if let (Some(card), Some(track)) = (layout.kbd_card, layout.kbd_track) {
        draw_card(canvas, w, h, card, c);
        draw_rice_text(
            canvas,
            w,
            h,
            (card.x + 12) as u32,
            (card.y + 10) as u32,
            t("Keyboard Brightness"),
            c.ink,
            style,
        );
        let readout = if state.kbd_error {
            t("Change failed").to_owned()
        } else {
            state
                .shown_kbd()
                .map_or_else(|| t("N/A").to_owned(), |v| format!("{v}%"))
        };
        let rw = rice_text_width(&readout, style);
        draw_rice_text(
            canvas,
            w,
            h,
            (card.x + card.w - 12) as u32 - rw,
            (card.y + 10) as u32,
            &readout,
            if state.kbd_error { c.danger } else { c.muted },
            style,
        );
        draw_slider(canvas, w, h, track, state.shown_kbd(), c);
    }

    // 7. Now Playing (only when active/paused)
    if let (Some(card), Some(np), Some(prev), Some(play), Some(next)) = (
        layout.media_card,
        state.now_playing.as_ref(),
        layout.media_prev,
        layout.media_play,
        layout.media_next,
    ) {
        draw_card(canvas, w, h, card, c);
        let text_w = (card.w - 110).max(40) as u32;
        let title = fit_text(&np.title, text_w, style);
        draw_rice_text(
            canvas,
            w,
            h,
            (card.x + 12) as u32,
            (card.y + 12) as u32,
            &title,
            c.ink,
            style,
        );
        let sub = if !np.artist.is_empty() {
            np.artist.as_str()
        } else if np.status == Playback::Playing {
            t("Playing")
        } else {
            t("Paused")
        };
        let sub_fit = fit_text(sub, text_w, style);
        draw_rice_text(
            canvas,
            w,
            h,
            (card.x + 12) as u32,
            (card.y + 34) as u32,
            &sub_fit,
            c.muted,
            style,
        );
        draw_media_btn(
            canvas,
            w,
            h,
            prev,
            state.hovered == Some(Hit::MediaPrev),
            c,
            0,
        );
        let is_playing = np.status == Playback::Playing;
        draw_media_btn(
            canvas,
            w,
            h,
            play,
            state.hovered == Some(Hit::MediaPlayPause),
            c,
            if is_playing { 1 } else { 2 },
        );
        draw_media_btn(
            canvas,
            w,
            h,
            next,
            state.hovered == Some(Hit::MediaNext),
            c,
            3,
        );
    }

    layout
}

fn draw_card(canvas: &mut [u8], w: u32, h: u32, r: Rect, c: Colors) {
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        r.x as u32,
        r.y as u32,
        r.w as u32,
        r.h as u32,
        12,
        menu_chrome::premultiply(c.border, 0xaa),
    );
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        (r.x + 1) as u32,
        (r.y + 1) as u32,
        (r.w - 2) as u32,
        (r.h - 2) as u32,
        11,
        menu_chrome::premultiply(c.card, 0xd8),
    );
}

#[allow(clippy::too_many_arguments)]
fn draw_conn_row(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    row: Rect,
    icon: Rect,
    title: &str,
    sub: &str,
    on: bool,
    avail: bool,
    err: bool,
    style: &PanelStyle,
    c: Colors,
    is_wifi: bool,
) {
    let circle_bg = if !avail {
        c.pill_off
    } else if on {
        c.accent
    } else {
        c.pill_off
    };
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        icon.x as u32,
        icon.y as u32,
        icon.w as u32,
        icon.h as u32,
        14,
        circle_bg,
    );
    let glyph = if on && avail { 0xffff_ffff } else { c.ink };
    let at = (
        icon.x as f32 + icon.w as f32 / 2.0,
        icon.y as f32 + icon.h as f32 / 2.0,
    );
    let shapes = if is_wifi {
        glyphs::wifi_layers(at.0, at.1, glyphs::WifiGlyph::Connected(3))
    } else {
        glyphs::bluetooth_layers(at.0, at.1, true)
    };
    glyphs::paint(canvas, w, h, &shapes.scaled(0.85, at).ink, glyph, 1.0);
    if avail {
        // The rest of the row opens the list of networks or devices.
        let (ax, ay) = ((row.x + row.w - 6) as f32, at.1);
        let arrow = [-4.0, 4.0].map(|side| glyphs::Shape::Seg {
            a: (ax - 2.0, ay + side),
            b: (ax + 2.0, ay),
            w: 1.4,
        });
        glyphs::paint(canvas, w, h, &arrow, c.muted, 1.0);
    }
    let tx = (icon.x + icon.w + 8) as u32;
    let max_w = (row.x + row.w - (tx as i32) - 12).max(20) as u32;
    draw_rice_text(
        canvas,
        w,
        h,
        tx,
        (icon.y + 2) as u32,
        &fit_text(title, max_w, style),
        c.ink,
        style,
    );
    draw_rice_text(
        canvas,
        w,
        h,
        tx,
        (icon.y + 15) as u32,
        &fit_text(sub, max_w, style),
        if err { c.danger } else { c.muted },
        style,
    );
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Picture {
    Moon,
    Contrast,
    WarmSun,
    Gauge(Option<Mode>),
}

#[allow(clippy::too_many_arguments)]
fn draw_small_tile(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    card: Rect,
    title: &str,
    sub: &str,
    on: bool,
    avail: bool,
    err: bool,
    style: &PanelStyle,
    c: Colors,
    picture: Picture,
) {
    let icon = Rect::new(card.x + 10, card.y + (card.h - 26) / 2, 26, 26);
    let bg = if on && avail { c.accent } else { c.pill_off };
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        icon.x as u32,
        icon.y as u32,
        icon.w as u32,
        icon.h as u32,
        13,
        bg,
    );
    let glyph = if on && avail { 0xffff_ffff } else { c.ink };
    let cx = (icon.x + 13) as u32;
    let cy = (icon.y + 13) as u32;
    if let Picture::Gauge(mode) = picture {
        let shapes = glyphs::gauge_shapes(cx as f32, cy as f32, mode);
        glyphs::paint(canvas, w, h, &shapes, glyph, 1.0);
    } else if picture == Picture::WarmSun {
        // Distinct warm sun disc + rays glyph for Night Shift
        let shapes = glyphs::sun_shapes(cx as f32, cy as f32);
        let scaled: Vec<glyphs::Shape> = shapes
            .iter()
            .map(|s| s.scaled(0.85, (cx as f32, cy as f32)))
            .collect();
        glyphs::paint(canvas, w, h, &scaled, glyph, 1.0);
    } else if picture == Picture::Moon {
        // Crescent moon geometric glyph
        raster::fill_rounded_rect(canvas, w, h, cx - 5, cy - 5, 10, 10, 5, glyph);
        raster::fill_rounded_rect(canvas, w, h, cx - 2, cy - 6, 8, 8, 4, bg);
    } else {
        // Half-filled contrast disc for Dark Mode
        raster::fill_rounded_rect(canvas, w, h, cx - 5, cy - 5, 10, 10, 5, glyph);
        raster::fill_rect(canvas, w, h, cx, cy - 4, 4, 8, bg);
    }
    let tx = (icon.x + 34) as u32;
    let max_w = (card.x + card.w - tx as i32 - 8).max(20) as u32;
    draw_rice_text(
        canvas,
        w,
        h,
        tx,
        (icon.y + 1) as u32,
        &fit_text(title, max_w, style),
        c.ink,
        style,
    );
    draw_rice_text(
        canvas,
        w,
        h,
        tx,
        (icon.y + 14) as u32,
        &fit_text(sub, max_w, style),
        if err { c.danger } else { c.muted },
        style,
    );
}

fn draw_slider(canvas: &mut [u8], w: u32, h: u32, track: Rect, value: Option<u16>, c: Colors) {
    // Authentic macOS Sonoma 20 px capsule slider: translucent track + pure white fill & rimmed knob.
    let bar_y = (track.y + 1) as u32;
    let bar_h = 20_u32;
    let bar_r = bar_h / 2;
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        track.x as u32,
        bar_y,
        track.w as u32,
        bar_h,
        bar_r,
        menu_chrome::premultiply(c.border, 0xb8),
    );
    raster::fill_rounded_rect(
        canvas,
        w,
        h,
        (track.x + 1) as u32,
        bar_y + 1,
        (track.w - 2).max(2) as u32,
        bar_h - 2,
        bar_r.saturating_sub(1),
        c.track,
    );
    let Some(level) = value else {
        return;
    };
    let pct = u32::from(level.min(100));
    let inner_w = (track.w - 2).max(2) as u32;
    let fill_w = (inner_w * pct / 100).max(if pct > 0 { 18 } else { 0 });
    if fill_w > 0 {
        raster::fill_rounded_rect(
            canvas,
            w,
            h,
            (track.x + 1) as u32,
            bar_y + 1,
            fill_w.min(inner_w),
            bar_h - 2,
            bar_r.saturating_sub(1),
            0xffff_ffff,
        );
    }
    let thumb_x = (track.x as u32 + fill_w.saturating_sub(17))
        .clamp((track.x + 1) as u32, (track.x + track.w - 19) as u32);
    let knob_ring = menu_chrome::blend(c.track, 0xff00_0000, 48);
    raster::fill_rounded_rect(canvas, w, h, thumb_x, bar_y + 1, 18, 18, 9, knob_ring);
    raster::fill_rounded_rect(canvas, w, h, thumb_x + 1, bar_y + 2, 16, 16, 8, 0xffff_ffff);
}

fn draw_media_btn(canvas: &mut [u8], w: u32, h: u32, r: Rect, hovered: bool, c: Colors, kind: u8) {
    let bg = if hovered { c.accent } else { c.pill_off };
    let fg = if hovered { 0xffff_ffff } else { c.ink };
    raster::fill_rounded_rect(
        canvas, w, h, r.x as u32, r.y as u32, r.w as u32, r.h as u32, 12, bg,
    );
    let cx = (r.x + r.w / 2) as u32;
    let cy = (r.y + r.h / 2) as u32;
    match kind {
        0 => {
            // Prev |<
            raster::fill_rect(canvas, w, h, cx - 4, cy - 4, 2, 8, fg);
            raster::fill_rect(canvas, w, h, cx - 1, cy - 2, 2, 4, fg);
            raster::fill_rect(canvas, w, h, cx + 1, cy - 4, 2, 8, fg);
        }
        1 => {
            // Pause ||
            raster::fill_rect(canvas, w, h, cx - 3, cy - 4, 2, 8, fg);
            raster::fill_rect(canvas, w, h, cx + 1, cy - 4, 2, 8, fg);
        }
        2 => {
            // Play >
            raster::fill_rect(canvas, w, h, cx - 3, cy - 4, 2, 8, fg);
            raster::fill_rect(canvas, w, h, cx - 1, cy - 3, 2, 6, fg);
            raster::fill_rect(canvas, w, h, cx + 1, cy - 1, 2, 2, fg);
        }
        _ => {
            // Next >|
            raster::fill_rect(canvas, w, h, cx - 3, cy - 4, 2, 8, fg);
            raster::fill_rect(canvas, w, h, cx - 1, cy - 2, 2, 4, fg);
            raster::fill_rect(canvas, w, h, cx + 2, cy - 4, 2, 8, fg);
        }
    }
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
    use crate::{
        recipe,
        system_status::{SinkBackend, SinkList},
    };

    fn meridian(scheme: ColorScheme) -> PanelStyle {
        let mut s = recipe::load("meridian").expect("meridian");
        s.active_scheme = scheme;
        s
    }

    #[test]
    fn optional_sections_appear_only_when_real_hardware_or_player_exists() {
        let bare = ControlCenterState::new(None, None);
        let l_bare = Layout::compute(&bare);
        assert!(l_bare.display_card.is_none());
        assert!(l_bare.kbd_card.is_none());
        assert!(l_bare.media_card.is_none());

        let mut full = ControlCenterState::new(Some(60), Some(50));
        full.now_playing = Some(NowPlaying {
            status: Playback::Playing,
            title: "Nocturne".into(),
            artist: "Meridian Trio".into(),
        });
        let l_full = Layout::compute(&full);
        assert!(l_full.display_card.is_some());
        assert!(l_full.kbd_card.is_some());
        assert!(l_full.media_card.is_some());
        assert!(l_full.height > l_bare.height + 160);
    }

    #[test]
    fn paints_every_state_in_light_and_dark_and_hit_tests_single_layout() {
        for scheme in [ColorScheme::Light, ColorScheme::Dark] {
            let style = meridian(scheme);
            let mut st = ControlCenterState::new(Some(72), Some(40));
            st.sinks = SinkList::Ready(
                SinkBackend::Wpctl,
                vec![
                    Sink {
                        target: "42".into(),
                        label: "Built-in Audio".into(),
                        default: true,
                    },
                    Sink {
                        target: "43".into(),
                        label: "USB Headphones".into(),
                        default: false,
                    },
                ],
            );
            st.now_playing = Some(NowPlaying {
                status: Playback::Paused,
                title: "Etude".into(),
                artist: "Composer".into(),
            });
            let mut status = SystemStatus::default();
            status.wifi = WifiRadio::Enabled;
            status.bluetooth = BluetoothRadio::Disabled;
            status.audio = Audio::Volume(65);
            let layout = Layout::compute(&st);
            let mut canvas = vec![0_u8; (WIDTH * layout.height * 4) as usize];
            let painted = paint(&mut canvas, &st, &status, &style);
            assert_eq!(painted.height, layout.height);
            assert!(canvas.iter().any(|&b| b != 0));

            assert_eq!(
                layout.hit(
                    f64::from(layout.wifi_icon.x + 8),
                    f64::from(layout.wifi_icon.y + 8)
                ),
                Some(Hit::WifiToggle)
            );
            assert_eq!(
                layout.hit(
                    f64::from(layout.dark_card.x + 12),
                    f64::from(layout.dark_card.y + 12)
                ),
                Some(Hit::DarkModeToggle)
            );
            let middle = |r: Rect| (f64::from(r.x + r.w / 2), f64::from(r.y + r.h / 2));
            for (card, expected) in [
                (layout.night_card, Hit::NightShiftToggle),
                (layout.power_card, Hit::PowerModeNext),
            ] {
                let (x, y) = middle(card);
                assert_eq!(layout.hit(x, y), Some(expected));
            }
            let dt = layout.display_track.unwrap();
            assert!(matches!(
                layout.hit(f64::from(dt.x + dt.w / 2), f64::from(dt.y + 10)),
                Some(Hit::DisplaySlider(45..=55))
            ));
            let kt = layout.kbd_track.unwrap();
            assert_eq!(
                layout.hit(f64::from(kt.x + 2), f64::from(kt.y + 10)),
                Some(Hit::KbdSlider(0))
            );
            let mp = layout.media_play.unwrap();
            assert_eq!(
                layout.hit(f64::from(mp.x + 8), f64::from(mp.y + 8)),
                Some(Hit::MediaPlayPause)
            );
            assert_eq!(
                layout.hit(
                    f64::from(layout.sound_sinks[1].x + 10),
                    f64::from(layout.sound_sinks[1].y + 8)
                ),
                Some(Hit::SoundSink(1))
            );
        }
    }

    #[test]
    fn loading_unavailable_and_error_states_paint_without_panicking() {
        let style = meridian(ColorScheme::Light);
        let mut st = ControlCenterState::new(Some(50), Some(20));
        st.wifi_error = Some("refused".into());
        st.bt_error = Some("no adapter".into());
        st.dnd = luna_notifications::State::Unavailable("unavailable");
        st.display_error = true;
        st.kbd_error = true;
        st.sinks = SinkList::Unavailable("audio offline".into());
        let status = SystemStatus::default();
        let layout = Layout::compute(&st);
        let mut canvas = vec![0_u8; (WIDTH * layout.height * 4) as usize];
        paint(&mut canvas, &st, &status, &style);
        assert!(canvas.iter().any(|&b| b != 0));
    }
}
