//! Windows 10 Action Center: quick action tiles and the brightness slider
//! below the notification list (`meridian_notif_center`).
//!
//! A tile shows the state its backend reports. Without a backend the tile is
//! dimmed and cannot be pressed; nothing here guesses a state.

use crate::{
    brightness,
    luna_notifications::{self, Dnd},
    media_keys::{Key, NowPlaying, Playback},
    meridian_cards::Colors,
    meridian_glyphs::{self as glyphs, Layers, Shape},
    meridian_menubar,
    night_shift::NightShift,
    power_mode::{Mode, PowerMode},
    raster,
    recipe::{PanelStyle, Widget},
    system_status::{BluetoothRadio, SystemStatus, WifiRadio},
    text_render::{draw_rice_text, fit_rice_text, wrap_rice_text},
    ui_language::t,
};

const COLS: u32 = 4;
const ROWS: u32 = 3;
const GAP: u32 = 6;
/// Long German compounds get their break point, so a tile shows them whole.
fn breakable(label: &str) -> std::borrow::Cow<'_, str> {
    for tail in ["modus", "ausschnitt", "lungen", "mance"] {
        // Only the last word: the tile has room for its two halves.
        let word = label.rsplit(' ').next().unwrap_or(label);
        if let Some(head) = word.strip_suffix(tail).filter(|head| head.len() > 3) {
            return format!("{head}- {tail}").into();
        }
    }
    label.into()
}

const MARGIN: u32 = 12;
const TILE_H: u32 = 64;
const SLIDER_H: u32 = 44;
/// Height of everything below the notification list.
pub const HEIGHT: u32 = MARGIN + ROWS * TILE_H + (ROWS - 1) * GAP + SLIDER_H;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tile {
    FocusAssist,
    NightLight,
    DarkMode,
    AllSettings,
    Wifi,
    Bluetooth,
    Network,
    ScreenSnip,
    PowerMode,
    /// Three columns wide: the playing title with its own buttons.
    Music,
}

pub const TILES: [Tile; 10] = [
    Tile::FocusAssist,
    Tile::NightLight,
    Tile::DarkMode,
    Tile::AllSettings,
    Tile::Wifi,
    Tile::Bluetooth,
    Tile::Network,
    Tile::ScreenSnip,
    Tile::PowerMode,
    Tile::Music,
];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hit {
    Tile(usize),
    /// The arrow of a tile that has something to choose from.
    List(Widget),
    /// Previous or next track on the music tile.
    Media(Key),
    Brightness(u16),
}

/// What only the open Action Center needs to know.
#[derive(Debug, Clone)]
pub struct Quick {
    pub night: NightShift,
    pub night_busy: bool,
    pub bluetooth_busy: bool,
    pub power: PowerMode,
    pub power_busy: bool,
    pub now_playing: Option<NowPlaying>,
    pub media_busy: bool,
    /// `None`: no backlight, so there is no slider.
    pub brightness: Option<u16>,
    pub brightness_wanted: Option<u16>,
    pub dragging: bool,
    pub hovered: Option<usize>,
    /// Keyboard selection; hidden until a key is used.
    pub selected: Option<usize>,
}

/// The states the tiles read from the running shell.
pub struct Sources<'a> {
    pub status: &'a SystemStatus,
    pub notifications: &'a luna_notifications::State,
    pub dnd_busy: bool,
    pub dark_mode: bool,
}

impl Quick {
    pub fn new(brightness: Option<u16>) -> Self {
        Self {
            night: NightShift::Loading,
            night_busy: false,
            bluetooth_busy: false,
            power: PowerMode::Loading,
            power_busy: false,
            now_playing: None,
            media_busy: false,
            brightness,
            brightness_wanted: None,
            dragging: false,
            hovered: None,
            selected: None,
        }
    }

    pub fn shown_brightness(&self) -> Option<u16> {
        self.brightness?;
        self.brightness_wanted.or(self.brightness)
    }

    /// `(on, pressable)` of a tile.
    pub fn state(&self, tile: Tile, from: &Sources) -> (bool, bool) {
        match tile {
            Tile::FocusAssist => match from.notifications.ready().map(|ready| ready.dnd) {
                Some(Dnd::On) => (true, !from.dnd_busy),
                Some(Dnd::Off) => (false, !from.dnd_busy),
                _ => (false, false),
            },
            Tile::NightLight => (
                self.night == NightShift::On,
                !self.night_busy
                    && !matches!(self.night, NightShift::Loading | NightShift::Unavailable),
            ),
            Tile::DarkMode => (from.dark_mode, true),
            Tile::Wifi => (
                from.status.wifi == WifiRadio::Enabled,
                from.status.wifi != WifiRadio::Unavailable,
            ),
            Tile::Bluetooth => (
                from.status.bluetooth == BluetoothRadio::Enabled,
                from.status.bluetooth != BluetoothRadio::Unavailable && !self.bluetooth_busy,
            ),
            Tile::PowerMode => (
                self.power.active() == Some(Mode::Performance),
                self.power.next().is_some() && !self.power_busy,
            ),
            // Never filled: the tile shows a title, not a switch.
            Tile::Music => (false, self.now_playing.is_some() && !self.media_busy),
            Tile::AllSettings | Tile::Network | Tile::ScreenSnip => (false, true),
        }
    }

    /// Move the keyboard selection; the first key shows it.
    pub fn step(&mut self, delta: i32) {
        let last = TILES.len() - 1;
        // Up and down count places in the grid, where the last tile takes three.
        let count = if delta.unsigned_abs() == COLS {
            (ROWS * COLS) as i32
        } else {
            TILES.len() as i32
        };
        self.selected = Some(match self.selected {
            None => 0,
            Some(index) => ((index as i32 + delta).rem_euclid(count) as usize).min(last),
        });
    }
}

/// Tile rectangle `(x, y, w, h)` in a drawer of `size`.
fn tile_rect(index: usize, (w, h): (u32, u32)) -> (u32, u32, u32, u32) {
    let index = index as u32;
    let width = (w.saturating_sub(2 * MARGIN + (COLS - 1) * GAP)) / COLS;
    (
        MARGIN + index % COLS * (width + GAP),
        h.saturating_sub(HEIGHT - MARGIN) + index / COLS * (TILE_H + GAP),
        if index as usize + 1 == TILES.len() {
            3 * width + 2 * GAP
        } else {
            width
        },
        TILE_H,
    )
}

/// Previous, play/pause and next at the right end of the music tile.
const MEDIA_KEYS: [Key; 3] = [Key::Previous, Key::PlayPause, Key::Next];
const MEDIA_W: u32 = 32;

fn media_rect((x, y, w, h): (u32, u32, u32, u32), index: usize) -> (u32, u32, u32, u32) {
    let left = x + w - 4 - MEDIA_W * (MEDIA_KEYS.len() - index) as u32;
    (left, y, MEDIA_W, h)
}

/// What the arrow of a tile lists.
fn list(tile: Tile) -> Option<Widget> {
    match tile {
        Tile::Wifi => Some(Widget::Network),
        Tile::Bluetooth => Some(Widget::Bluetooth),
        _ => None,
    }
}

pub fn list_tile(widget: Widget) -> Option<usize> {
    TILES.iter().position(|&tile| list(tile) == Some(widget))
}

/// The arrow's part of a tile: its upper right corner.
fn list_rect((x, y, w, _): (u32, u32, u32, u32)) -> (u32, u32, u32, u32) {
    (x + w - 32, y, 32, 32)
}

/// Left and right end of the slider track.
fn track(w: u32) -> (u32, u32) {
    (MARGIN + 34, w.saturating_sub(MARGIN + 8))
}

/// Pointer x to a level that never turns the screen black.
pub fn brightness_value(x: f64, w: u32) -> u16 {
    let (left, right) = track(w);
    let fraction = (x - f64::from(left)) / f64::from(right.saturating_sub(left).max(1));
    let percent = if fraction.is_finite() {
        (fraction.clamp(0.0, 1.0) * 100.0).round() as u16
    } else {
        100
    };
    percent.max(brightness::MIN_PERCENT)
}

pub fn hit(quick: &Quick, size: (u32, u32), x: f64, y: f64) -> Option<Hit> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
        return None;
    }
    let (px, py) = (x as u32, y as u32);
    let tile = (0..TILES.len()).find(|&index| {
        let (tx, ty, tw, th) = tile_rect(index, size);
        (tx..tx + tw).contains(&px) && (ty..ty + th).contains(&py)
    });
    if let Some(index) = tile {
        let (lx, ly, lw, lh) = list_rect(tile_rect(index, size));
        let arrow = (lx..lx + lw).contains(&px) && (ly..ly + lh).contains(&py);
        if let Some(widget) = list(TILES[index]).filter(|_| arrow) {
            return Some(Hit::List(widget));
        }
        if TILES[index] == Tile::Music {
            let place = tile_rect(index, size);
            let button = (0..MEDIA_KEYS.len()).find(|&slot| {
                let (bx, _, bw, _) = media_rect(place, slot);
                (bx..bx + bw).contains(&px)
            });
            if let Some(key) = button.map(|slot| MEDIA_KEYS[slot]) {
                if key != Key::PlayPause {
                    return Some(Hit::Media(key));
                }
            }
        }
        return Some(Hit::Tile(index));
    }
    let slider = size.1.saturating_sub(SLIDER_H)..size.1;
    (quick.brightness.is_some() && slider.contains(&py))
        .then(|| Hit::Brightness(brightness_value(x, size.0)))
}

fn label(tile: Tile) -> &'static str {
    match tile {
        Tile::FocusAssist => t("Focus assist"),
        Tile::NightLight => t("Night light"),
        Tile::DarkMode => t("Dark mode"),
        Tile::AllSettings => t("All settings"),
        Tile::Wifi => t("Wi-Fi"),
        Tile::Bluetooth => t("Bluetooth"),
        Tile::Network => t("Network"),
        Tile::ScreenSnip => t("Screen snip"),
        Tile::PowerMode => t("Power mode"),
        Tile::Music => t("Nothing playing"),
    }
}

fn ring(c: (f32, f32), r: f32) -> Shape {
    Shape::Arc {
        c,
        r,
        a0: 0.0,
        a1: std::f32::consts::TAU - 0.001,
        w: 1.3,
    }
}

/// Glyph shapes; the last list is painted in the tile's own colour on top.
fn tile_glyph(
    tile: Tile,
    (cx, cy): (f32, f32),
    on: bool,
    status: &SystemStatus,
) -> (Vec<Shape>, Vec<Shape>) {
    let seg = |a, b| Shape::Seg { a, b, w: 1.4 };
    let flat = |layers: Layers| {
        let mut shapes = layers.ink;
        shapes.extend(layers.dim);
        (shapes, Vec::new())
    };
    match tile {
        Tile::FocusAssist => (
            vec![Shape::Disc {
                c: (cx, cy),
                r: 7.0,
            }],
            vec![Shape::Disc {
                c: (cx + 3.4, cy - 2.6),
                r: 5.8,
            }],
        ),
        Tile::NightLight => (glyphs::sun_shapes(cx, cy), Vec::new()),
        Tile::PowerMode => (glyphs::gauge_shapes(cx, cy, None), Vec::new()),
        Tile::Music => (
            vec![
                Shape::Disc {
                    c: (cx - 3.6, cy + 5.0),
                    r: 2.6,
                },
                Shape::Disc {
                    c: (cx + 4.6, cy + 3.4),
                    r: 2.6,
                },
                seg((cx - 1.6, cy + 5.0), (cx - 1.6, cy - 5.6)),
                seg((cx + 6.6, cy + 3.4), (cx + 6.6, cy - 7.0)),
                Shape::Seg {
                    a: (cx - 1.6, cy - 5.4),
                    b: (cx + 6.6, cy - 6.8),
                    w: 2.6,
                },
            ],
            Vec::new(),
        ),
        Tile::DarkMode => (
            vec![
                ring((cx, cy), 6.6),
                Shape::HalfDisc {
                    c: (cx, cy),
                    r: 6.6,
                },
            ],
            Vec::new(),
        ),
        Tile::AllSettings => {
            let mut shapes = vec![ring((cx, cy), 4.4)];
            for step in 0..8 {
                let (sin, cos) = (step as f32 * std::f32::consts::FRAC_PI_4).sin_cos();
                shapes.push(Shape::Seg {
                    a: (cx + cos * 5.2, cy + sin * 5.2),
                    b: (cx + cos * 7.2, cy + sin * 7.2),
                    w: 2.2,
                });
            }
            (shapes, Vec::new())
        }
        Tile::Wifi if on => {
            let quality = glyphs::current_wifi_quality();
            match meridian_menubar::wifi_glyph_state(status, quality) {
                state @ glyphs::WifiGlyph::Connected(_) => flat(glyphs::wifi_layers(cx, cy, state)),
                _ => flat(glyphs::wifi_layers(cx, cy, glyphs::WifiGlyph::Disconnected)),
            }
        }
        Tile::Wifi => flat(glyphs::wifi_layers(cx, cy, glyphs::WifiGlyph::Disconnected)),
        Tile::Bluetooth => flat(glyphs::bluetooth_layers(cx, cy, true)),
        Tile::Network => (
            vec![
                ring((cx, cy), 7.0),
                seg((cx - 7.0, cy), (cx + 7.0, cy)),
                seg((cx, cy - 7.0), (cx, cy + 7.0)),
                seg((cx - 5.4, cy - 4.0), (cx + 5.4, cy - 4.0)),
                seg((cx - 5.4, cy + 4.0), (cx + 5.4, cy + 4.0)),
            ],
            Vec::new(),
        ),
        Tile::ScreenSnip => {
            let mut shapes = Vec::new();
            for (sx, sy) in [(-1.0, -1.0), (1.0, -1.0), (-1.0, 1.0), (1.0, 1.0)] {
                let corner = (cx + sx * 7.0, cy + sy * 5.6);
                shapes.push(seg(corner, (corner.0 - sx * 4.0, corner.1)));
                shapes.push(seg(corner, (corner.0, corner.1 - sy * 3.4)));
            }
            (shapes, Vec::new())
        }
    }
}

pub fn paint(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    quick: &Quick,
    from: &Sources,
    colors: &Colors,
    style: &PanelStyle,
) {
    for (index, tile) in TILES.into_iter().enumerate() {
        let (x, y, tw, th) = tile_rect(index, (w, h));
        let (on, enabled) = quick.state(tile, from);
        let (bg, ink) = match (on, enabled) {
            (true, _) => (colors.accent, colors.on_accent),
            (false, true) => (colors.pill_bg, colors.ink),
            (false, false) => (colors.pill_disabled, colors.muted),
        };
        raster::fill_rect(canvas, w, h, x, y, tw, th, bg);
        if quick.selected == Some(index) || (enabled && quick.hovered == Some(index)) {
            for (ex, ey, ew, eh) in [
                (x, y, tw, 2),
                (x, y + th - 2, tw, 2),
                (x, y, 2, th),
                (x + tw - 2, y, 2, th),
            ] {
                let edge = if quick.selected == Some(index) {
                    colors.ink
                } else {
                    colors.track_bg
                };
                raster::fill_rect(canvas, w, h, ex, ey, ew, eh, edge);
            }
        }
        let centre = (x as f32 + 17.0, y as f32 + 17.0);
        let (mut shapes, cut) = tile_glyph(tile, centre, on, from.status);
        if tile == Tile::PowerMode {
            shapes = glyphs::gauge_shapes(centre.0, centre.1, quick.power.active());
        }
        glyphs::paint(canvas, w, h, &shapes, ink, 1.0);
        glyphs::paint(canvas, w, h, &cut, bg, 1.0);
        if list(tile).is_some() {
            let (lx, ly, lw, lh) = list_rect((x, y, tw, th));
            raster::fill_rect(canvas, w, h, lx, ly + 8, 1, lh - 16, ink);
            let (ax, ay) = ((lx + lw / 2) as f32, (ly + lh / 2) as f32 + 1.0);
            let arrow = [-4.0, 4.0].map(|side| Shape::Seg {
                a: (ax - 2.0, ay + side),
                b: (ax + 2.0, ay),
                w: 1.4,
            });
            glyphs::paint(canvas, w, h, &arrow, ink, 1.0);
        }
        if let (Tile::Music, Some(now)) = (tile, &quick.now_playing) {
            paint_music(
                canvas,
                (w, h),
                (x, y, tw, th),
                now,
                ink,
                colors.muted,
                style,
            );
            continue;
        }
        // The power tile names the mode itself, not the setting.
        let text = match (tile, quick.power.active()) {
            (Tile::PowerMode, Some(mode)) => mode.label(),
            _ => label(tile),
        };
        // Two lines like the original; a single long word is shortened.
        let lines = wrap_rice_text(&breakable(text), tw - 10, 2, style);
        let top = y + th - 6 - 13 * lines.len() as u32;
        for (line, text) in lines.iter().enumerate() {
            let ly = top + 13 * line as u32;
            draw_rice_text(canvas, w, h, x + 7, ly, text, ink, style);
        }
    }

    let middle = h.saturating_sub(SLIDER_H / 2);
    let sun: Vec<Shape> = glyphs::sun_shapes(MARGIN as f32 + 12.0, middle as f32);
    let Some(level) = quick.shown_brightness() else {
        glyphs::paint(canvas, w, h, &sun, colors.muted, 1.0);
        let text = t("Brightness cannot be changed here");
        let text = fit_rice_text(text, w - 2 * MARGIN - 34, style);
        draw_rice_text(
            canvas,
            w,
            h,
            MARGIN + 34,
            middle - 7,
            &text,
            colors.muted,
            style,
        );
        return;
    };
    glyphs::paint(canvas, w, h, &sun, colors.ink, 1.0);
    let (left, right) = track(w);
    let thumb = left + (right - left) * u32::from(level.min(100)) / 100;
    let mut bar = |x, width, color| {
        raster::fill_rect(canvas, w, h, x, middle - 1, width, 2, color);
    };
    bar(left, right - left, colors.slider_rest);
    bar(left, thumb - left, colors.accent);
    let grip = if quick.dragging {
        colors.ink
    } else {
        colors.accent
    };
    raster::fill_rounded_rect(canvas, w, h, thumb - 4, middle - 12, 8, 24, 4, grip);
}

/// Title and artist, then the three transport buttons.
fn paint_music(
    canvas: &mut [u8],
    (w, h): (u32, u32),
    place: (u32, u32, u32, u32),
    now: &NowPlaying,
    ink: u32,
    muted: u32,
    style: &PanelStyle,
) {
    let (x, y, tw, th) = place;
    let room = tw - 14 - MEDIA_W * MEDIA_KEYS.len() as u32;
    let title = fit_rice_text(&now.title, room, style);
    draw_rice_text(canvas, w, h, x + 7, y + th - 32, &title, ink, style);
    let artist = fit_rice_text(&now.artist, room, style);
    draw_rice_text(canvas, w, h, x + 7, y + th - 18, &artist, muted, style);
    for (slot, key) in MEDIA_KEYS.into_iter().enumerate() {
        let (bx, by, bw, bh) = media_rect(place, slot);
        let (cx, cy) = ((bx + bw / 2) as f32, (by + bh / 2) as f32);
        let bar = |x: f32| Shape::Seg {
            a: (x, cy - 5.0),
            b: (x, cy + 5.0),
            w: 2.0,
        };
        // A chevron stands for the arrow, as on the tiles above.
        let arrow = |tip: f32, back: f32| {
            [-5.0, 5.0].map(|side| Shape::Seg {
                a: (back, cy + side),
                b: (tip, cy),
                w: 1.6,
            })
        };
        let mut shapes = Vec::new();
        match key {
            Key::Previous => {
                shapes.push(bar(cx - 5.0));
                shapes.extend(arrow(cx - 2.0, cx + 4.0));
            }
            Key::Next => {
                shapes.push(bar(cx + 5.0));
                shapes.extend(arrow(cx + 2.0, cx - 4.0));
            }
            _ if now.status == Playback::Playing => {
                shapes.extend([bar(cx - 3.0), bar(cx + 3.0)]);
            }
            _ => {
                shapes.extend(arrow(cx + 5.0, cx - 4.0));
                shapes.push(Shape::Seg {
                    a: (cx - 4.0, cy - 5.0),
                    b: (cx - 4.0, cy + 5.0),
                    w: 1.6,
                });
            }
        }
        glyphs::paint(canvas, w, h, &shapes, ink, 1.0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::system_status::{Audio, Network};

    const SIZE: (u32, u32) = (340, 760);

    fn status(wifi: WifiRadio, bluetooth: BluetoothRadio) -> SystemStatus {
        SystemStatus {
            network: Network::Offline,
            audio: Audio::Unavailable,
            wifi,
            bluetooth,
            muted_level: None,
        }
    }

    fn middle(index: usize) -> (f64, f64) {
        let (x, y, w, h) = tile_rect(index, SIZE);
        (f64::from(x + w / 3), f64::from(y + h / 2))
    }

    #[test]
    fn the_arrow_of_a_radio_tile_opens_its_list() {
        let quick = Quick::new(Some(50));
        for (index, tile) in TILES.into_iter().enumerate() {
            let (x, y, w, _) = tile_rect(index, SIZE);
            let corner = (f64::from(x + w - 8), f64::from(y + 8));
            let expected = match tile {
                Tile::Music => Hit::Media(Key::Next),
                _ => list(tile).map_or(Hit::Tile(index), Hit::List),
            };
            assert_eq!(hit(&quick, SIZE, corner.0, corner.1), Some(expected));
        }
        assert_eq!(list_tile(Widget::Bluetooth), Some(5));
    }

    #[test]
    fn every_tile_is_hit_in_its_middle_and_stays_above_the_slider() {
        let quick = Quick::new(Some(50));
        for index in 0..TILES.len() {
            let (x, y) = middle(index);
            assert_eq!(hit(&quick, SIZE, x, y), Some(Hit::Tile(index)));
            let (_, top, _, height) = tile_rect(index, SIZE);
            assert!(top >= SIZE.1 - HEIGHT && top + height <= SIZE.1 - SLIDER_H);
        }
    }

    #[test]
    fn the_slider_exists_only_with_a_backlight() {
        let y = f64::from(SIZE.1 - 20);
        let (left, right) = track(SIZE.0);
        let at = |x: u32| hit(&Quick::new(Some(50)), SIZE, f64::from(x), y);
        assert_eq!(at(right), Some(Hit::Brightness(100)));
        assert_eq!(at(left), Some(Hit::Brightness(brightness::MIN_PERCENT)));
        assert_eq!(hit(&Quick::new(None), SIZE, f64::from(right), y), None);
        assert_eq!(Quick::new(None).shown_brightness(), None);
    }

    #[test]
    fn missing_backends_cannot_be_pressed() {
        let status = status(WifiRadio::Unavailable, BluetoothRadio::Unavailable);
        let sources = Sources {
            status: &status,
            notifications: &luna_notifications::State::Loading,
            dnd_busy: false,
            dark_mode: true,
        };
        let quick = Quick::new(None);
        for tile in [
            Tile::FocusAssist,
            Tile::NightLight,
            Tile::Wifi,
            Tile::Bluetooth,
            Tile::PowerMode,
            Tile::Music,
        ] {
            assert_eq!(quick.state(tile, &sources), (false, false), "{tile:?}");
        }
        assert_eq!(quick.state(Tile::DarkMode, &sources), (true, true));
    }

    #[test]
    fn tiles_follow_the_real_radios() {
        let status = status(WifiRadio::Enabled, BluetoothRadio::Disabled);
        let sources = Sources {
            status: &status,
            notifications: &luna_notifications::State::Loading,
            dnd_busy: false,
            dark_mode: false,
        };
        let mut quick = Quick::new(None);
        quick.night = NightShift::On;
        assert_eq!(quick.state(Tile::Wifi, &sources), (true, true));
        assert_eq!(quick.state(Tile::Bluetooth, &sources), (false, true));
        assert_eq!(quick.state(Tile::NightLight, &sources), (true, true));
        quick.bluetooth_busy = true;
        assert_eq!(quick.state(Tile::Bluetooth, &sources), (false, false));
    }

    #[test]
    fn keyboard_selection_starts_at_the_first_tile_and_wraps() {
        let mut quick = Quick::new(None);
        quick.step(1);
        assert_eq!(quick.selected, Some(0));
        quick.step(-1);
        assert_eq!(quick.selected, Some(TILES.len() - 1));
        // The wide tile counts as three places: down from it is the first row.
        quick.step(COLS as i32);
        assert_eq!(quick.selected, Some(1));
        quick.step(-(COLS as i32));
        assert_eq!(quick.selected, Some(TILES.len() - 1));
        quick.selected = Some(7);
        quick.step(COLS as i32);
        assert_eq!(quick.selected, Some(TILES.len() - 1));
    }

    #[test]
    fn the_music_tile_has_three_buttons_and_the_power_tile_follows_the_machine() {
        let mut quick = Quick::new(Some(50));
        let music = TILES.len() - 1;
        let place = tile_rect(music, SIZE);
        let at = |slot| {
            let (x, y, w, h) = media_rect(place, slot);
            (f64::from(x + w / 2), f64::from(y + h / 2))
        };
        for (slot, expected) in [
            (0, Hit::Media(Key::Previous)),
            (1, Hit::Tile(music)),
            (2, Hit::Media(Key::Next)),
        ] {
            let (x, y) = at(slot);
            assert_eq!(hit(&quick, SIZE, x, y), Some(expected));
        }
        let (right, _) = (place.0 + place.2, place.1);
        assert_eq!(right, tile_rect(3, SIZE).0 + tile_rect(3, SIZE).2);

        let status = status(WifiRadio::Enabled, BluetoothRadio::Enabled);
        let sources = Sources {
            status: &status,
            notifications: &luna_notifications::State::Loading,
            dnd_busy: false,
            dark_mode: true,
        };
        quick.power = crate::power_mode::tests::ALL;
        assert_eq!(quick.state(Tile::PowerMode, &sources), (false, true));
        quick.power_busy = true;
        assert_eq!(quick.state(Tile::PowerMode, &sources), (false, false));
    }
}
