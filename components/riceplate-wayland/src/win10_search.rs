//! Windows 10 search flyout: the query at the bottom next to the taskbar,
//! results by kind on the left, the chosen one with its actions on the right.
//!
//! It shares the result list with Meridian's finder; layout, painting and the
//! actions are its own.
use smithay_client_toolkit::seat::{keyboard::Keysym, pointer::PointerEventKind};
use wayland_client::{protocol::wl_surface::WlSurface, QueueHandle};

use crate::{
    desktop_art::{self, Set},
    meridian_spotlight::{draw_search_glass, SpotlightItem, SpotlightKind, SpotlightState},
    raster,
    recipe::PanelStyle,
    task_menu,
    text_render::{draw_rice_text, fit_rice_text, rice_text_width},
    ui_language::t,
    win10_start_menu::{paint_icon, Colors},
    win10_taskbar::{ink_on, text_line, Win10Prefs},
    xp_menu, RicePlate, BTN_LEFT, BTN_RIGHT,
};

pub const WIDTH: u32 = 700;
const HEIGHT: u32 = 560;
const LIST: u32 = 310;
const QUERY: u32 = 44;
const HEADING: u32 = 32;
const ROW: u32 = 40;
const BEST: u32 = 64;
const TILE: (u32, u32) = (108, 96);
/// Applications offered before anything is typed.
pub const TOP_APPS: usize = 6;
const ACTS_TOP: u32 = 186;

/// `ricebowl de settings --page` targets with the titles of the Win10 view.
pub const PAGES: &[(&str, &str, &str)] = &[
    (
        "displays",
        "Display",
        "monitor screen resolution scale night light bildschirm anzeige nachtmodus",
    ),
    ("sound", "Sound", "volume speaker mic audio ton lautstaerke"),
    (
        "notifications",
        "Notifications & actions",
        "banners alerts benachrichtigungen",
    ),
    ("focus", "Focus assist", "do not disturb dnd fokus"),
    (
        "battery",
        "Power & sleep",
        "battery suspend energy akku energie",
    ),
    ("about", "About", "version hardware system info ueber"),
    ("bluetooth", "Bluetooth & other devices", "bt headset"),
    ("printers", "Printers & scanners", "cups print drucker"),
    (
        "keyboard",
        "Keyboard",
        "input layout key repeat eingabe tastatur",
    ),
    ("mouse", "Mouse", "pointer scrolling maus zeiger"),
    ("touchpad", "Touchpad", "trackpad tap gestures gesten"),
    (
        "controller",
        "Controller",
        "gamecontroller gamepad joystick xbox playstation nintendo",
    ),
    (
        "touch",
        "Touchscreen",
        "touch rotation stylus beruehrung drehung stift",
    ),
    (
        "keybinds",
        "Keyboard shortcuts",
        "hotkeys tastenkombinationen kuerzel",
    ),
    (
        "network",
        "Status",
        "network wifi wlan wireless ethernet vpn internet netzwerk",
    ),
    (
        "wallpaper",
        "Background",
        "wallpaper desktop picture hintergrund",
    ),
    ("colors", "Colors", "dark light mode accent farben dunkel"),
    ("desktopicons", "Desktop icons", "shortcuts symbole"),
    ("lockscreen", "Lockscreen", "lock security sperren"),
    ("appearance", "Themes", "rice design theme"),
    ("taskbar", "Taskbar", "search box labels taskleiste"),
    (
        "defaults",
        "Default apps",
        "browser mail standard programme",
    ),
    ("users", "Your info", "account picture password benutzer"),
    (
        "fingerprint",
        "Sign-in options",
        "fingerprint password fingerabdruck",
    ),
    ("timezone", "Date & time", "clock calendar uhr datum zeit"),
    (
        "region",
        "Language & region",
        "locale german english sprache",
    ),
    (
        "accessibility",
        "Ease of Access",
        "accessibility barrierefreiheit",
    ),
    (
        "updates",
        "System updates",
        "update upgrade software aktualisierungen",
    ),
];

/// Where the flyout sits: its height above the taskbar.
pub fn height(screen: u32, panel: u32) -> u32 {
    HEIGHT.min(screen.saturating_sub(panel + 8)).max(240)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rect {
    x: u32,
    y: u32,
    w: u32,
    h: u32,
}

impl Rect {
    fn contains(self, (x, y): (f64, f64)) -> bool {
        x >= f64::from(self.x)
            && y >= f64::from(self.y)
            && x < f64::from(self.x + self.w)
            && y < f64::from(self.y + self.h)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Slot {
    Heading(&'static str),
    Result(usize),
}

fn heading(kind: &SpotlightKind) -> &'static str {
    match kind {
        SpotlightKind::Calculator { .. } => "Calculator",
        SpotlightKind::App { .. } => "Apps",
        SpotlightKind::Setting { .. } => "Settings",
        SpotlightKind::RecentDoc { .. } => "Documents",
    }
}

fn layout(state: &SpotlightState, height: u32) -> Vec<(Slot, Rect)> {
    let home = state.query.trim().is_empty();
    let width = if home { WIDTH } else { LIST };
    let bottom = height - QUERY;
    let mut slots = Vec::new();
    let mut y = 8;
    let mut last = "";
    let is_app = |item: &SpotlightItem| matches!(item.kind, SpotlightKind::App { .. });
    for (index, item) in state.results.iter().enumerate() {
        let title = match (home, index) {
            (true, _) if is_app(item) && state.used_apps == Some(0) => "Apps",
            (true, _) if is_app(item) => "Top apps",
            (true, _) => "Recent",
            (false, 0) => "Best match",
            _ => heading(&item.kind),
        };
        if title != last {
            let head = Rect {
                x: 0,
                y,
                w: width,
                h: HEADING,
            };
            slots.push((Slot::Heading(title), head));
            (y, last) = (y + HEADING, title);
        }
        let tile = home && is_app(item);
        let rect = match (tile, title) {
            (true, _) => Rect {
                x: 16 + index as u32 * (TILE.0 + 4),
                y,
                w: TILE.0,
                h: TILE.1,
            },
            (_, "Best match") => Rect {
                x: 0,
                y,
                w: width,
                h: BEST,
            },
            _ => Rect {
                x: 0,
                y,
                w: width,
                h: ROW,
            },
        };
        if rect.y + rect.h > bottom {
            break;
        }
        slots.push((Slot::Result(index), rect));
        if !tile {
            y += rect.h;
        } else if !state.results.get(index + 1).is_some_and(is_app) {
            y += rect.h + 12;
        }
    }
    while matches!(slots.last(), Some((Slot::Heading(_), _))) {
        slots.pop();
    }
    slots
}

/// What the details offer for the chosen result.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Act {
    Open,
    Location,
    App(task_menu::Item),
}

impl Act {
    fn label(self) -> String {
        match self {
            Self::Open => t("Open").to_owned(),
            Self::Location => t("Open file location").to_owned(),
            Self::App(item) => xp_menu::split_mnemonic(item.marked_label()).0,
        }
    }
}

/// Details of the flyout that are not part of the shared result list.
#[derive(Debug, Default)]
pub struct View {
    pub acts: Vec<Act>,
    /// The action under the pointer or chosen with the keyboard.
    pub act: Option<usize>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Hit {
    Result(usize),
    Act(usize),
}

fn act_rect(index: usize) -> Rect {
    Rect {
        x: LIST + 16,
        y: ACTS_TOP + index as u32 * 36,
        w: WIDTH - LIST - 32,
        h: 36,
    }
}

fn hit(state: &SpotlightState, view: &View, height: u32, at: (f64, f64)) -> Option<Hit> {
    if !state.query.trim().is_empty() {
        let act = (0..view.acts.len()).find(|&index| act_rect(index).contains(at));
        if let Some(index) = act {
            return Some(Hit::Act(index));
        }
    }
    layout(state, height)
        .into_iter()
        .find_map(|(slot, rect)| match slot {
            Slot::Result(index) if rect.contains(at) => Some(Hit::Result(index)),
            _ => None,
        })
}

fn paint_result_icon(
    canvas: &mut [u8],
    size: (u32, u32),
    at: (u32, u32, u32),
    item: &SpotlightItem,
    accent: u32,
) {
    let (x, y, edge) = at;
    match &item.kind {
        SpotlightKind::App { path, .. } => paint_icon(canvas, size, at, path),
        SpotlightKind::RecentDoc { .. } => {
            let name = desktop_art::file_name(&item.title);
            desktop_art::paint_icon(canvas, size, Set::Ten, name, at);
        }
        // Settings and sums: an accent square with their glyph.
        kind => {
            use crate::meridian_glyphs::{paint, Shape};
            raster::fill_rect(canvas, size.0, size.1, x, y, edge, edge, accent);
            let scale = edge as f32 / 24.0;
            let point = |dx: f32, dy: f32| (x as f32 + dx * scale, y as f32 + dy * scale);
            let line = |a: (f32, f32), b: (f32, f32)| Shape::Seg {
                a: point(a.0, a.1),
                b: point(b.0, b.1),
                w: 1.5 * scale,
            };
            let mut shapes = Vec::new();
            if matches!(kind, SpotlightKind::Calculator { .. }) {
                shapes.push(line((7.0, 10.0), (17.0, 10.0)));
                shapes.push(line((7.0, 14.0), (17.0, 14.0)));
            } else {
                // Gear: a ring with eight teeth.
                shapes.push(Shape::Arc {
                    c: point(12.0, 12.0),
                    r: 4.0 * scale,
                    a0: 0.0,
                    a1: std::f32::consts::TAU,
                    w: 1.8 * scale,
                });
                for tooth in 0..8 {
                    let (sin, cos) = (tooth as f32 * std::f32::consts::FRAC_PI_4).sin_cos();
                    shapes.push(line(
                        (12.0 + cos * 5.0, 12.0 + sin * 5.0),
                        (12.0 + cos * 7.2, 12.0 + sin * 7.2),
                    ));
                }
            }
            paint(canvas, size.0, size.1, &shapes, ink_on(accent), 1.0);
        }
    }
}

pub fn paint(
    canvas: &mut [u8],
    height: u32,
    state: &SpotlightState,
    view: &View,
    prefs: &Win10Prefs,
    style: &PanelStyle,
) {
    let (w, h) = (WIDTH, height);
    let size = (w, h);
    let colors = Colors::new(prefs.dark_mode);
    let accent = prefs.accent_argb();
    let line = text_line(style);
    let home = state.query.trim().is_empty();
    let fill = |canvas: &mut [u8], r: Rect, color| {
        raster::fill_rect(canvas, w, h, r.x, r.y, r.w, r.h, color);
    };
    let whole = Rect { x: 0, y: 0, w, h };
    let border = if prefs.dark_mode {
        0xff4f_4f4f
    } else {
        0xffb8_b8b8
    };
    let elevated = if prefs.dark_mode {
        0xff2a_2a2a
    } else {
        0xffff_ffff
    };
    let hover_bg = if prefs.dark_mode {
        0xff35_3535
    } else {
        0xffe4_e4e4
    };
    fill(canvas, whole, colors.body);
    if !home {
        let details = Rect {
            x: LIST,
            w: w - LIST,
            ..whole
        };
        fill(canvas, details, elevated);
    }
    raster::fill_rect(canvas, w, h, 0, 0, w, 1, border);
    raster::fill_rect(canvas, w, h, 0, 0, 1, h, border);
    raster::fill_rect(canvas, w, h, w.saturating_sub(1), 0, 1, h, border);
    for (slot, rect) in layout(state, h) {
        match slot {
            Slot::Heading(title) => {
                let y = rect.y + (rect.h - line.min(rect.h)) / 2;
                draw_rice_text(canvas, w, h, 16, y, t(title), colors.muted, style);
            }
            Slot::Result(index) => {
                let item = &state.results[index];
                let chosen = index == state.selected;
                if rect.h == TILE.1 {
                    fill(
                        canvas,
                        rect,
                        if chosen { hover_bg } else { elevated },
                    );
                    let icon = (rect.x + (rect.w - 40) / 2, rect.y + 14, 40);
                    paint_result_icon(canvas, size, icon, item, accent);
                    let label = fit_rice_text(&item.title, rect.w - 12, style);
                    let x = rect.x + rect.w.saturating_sub(rice_text_width(&label, style)) / 2;
                    let y = rect.y + rect.h - line - 10;
                    draw_rice_text(canvas, w, h, x, y, &label, colors.ink, style);
                    continue;
                }
                if chosen {
                    fill(canvas, rect, hover_bg);
                    fill(canvas, Rect { w: 3, ..rect }, accent);
                } else if state.hovered == Some(index) {
                    fill(canvas, rect, elevated);
                }
                let best = rect.h == BEST;
                let edge = if best { 40 } else { 24 };
                let icon = (16, rect.y + (rect.h - edge) / 2, edge);
                paint_result_icon(canvas, size, icon, item, accent);
                let x = 16 + edge + 12;
                let title = fit_rice_text(&item.title, rect.w - x - 12, style);
                if best {
                    let y = rect.y + rect.h / 2 - line - 1;
                    draw_rice_text(canvas, w, h, x, y, &title, colors.ink, style);
                    let kind = fit_rice_text(&item.subtitle, rect.w - x - 12, style);
                    let y = rect.y + rect.h / 2 + 3;
                    draw_rice_text(canvas, w, h, x, y, &kind, colors.muted, style);
                } else {
                    let y = rect.y + (rect.h - line.min(rect.h)) / 2;
                    draw_rice_text(canvas, w, h, x, y, &title, colors.ink, style);
                }
            }
        }
    }
    if state.results.is_empty() {
        draw_rice_text(canvas, w, h, 16, 24, t("No results"), colors.muted, style);
    }
    if let Some(item) = state.results.get(state.selected).filter(|_| !home) {
        let middle = LIST + (w - LIST) / 2;
        paint_result_icon(canvas, size, (middle - 32, 28, 64), item, accent);
        for (text, y, color) in [
            (&item.title, 106, colors.ink),
            (&item.subtitle, 110 + line, colors.muted),
        ] {
            let text = fit_rice_text(text, w - LIST - 32, style);
            let x = middle.saturating_sub(rice_text_width(&text, style) / 2);
            draw_rice_text(canvas, w, h, x, y, &text, color, style);
        }
        let divider = Rect {
            x: LIST + 16,
            y: ACTS_TOP - 14,
            w: w - LIST - 32,
            h: 1,
        };
        fill(canvas, divider, colors.hover);
        for (index, act) in view.acts.iter().enumerate() {
            let rect = act_rect(index);
            if view.act == Some(index) {
                fill(canvas, rect, colors.hover);
            }
            let y = rect.y + (rect.h - line.min(rect.h)) / 2;
            draw_rice_text(
                canvas,
                w,
                h,
                rect.x + 16,
                y,
                &act.label(),
                colors.ink,
                style,
            );
        }
    }

    let query = Rect {
        x: 0,
        y: h - QUERY,
        w,
        h: QUERY,
    };
    fill(canvas, query, accent);
    let (field, ink, hint) = if prefs.dark_mode {
        (0xff2d_2d2d, 0xffff_ffff, 0xffa0_a0a0)
    } else {
        (0xffff_ffff, 0xff11_1111, 0xff66_6666)
    };
    let inner = Rect {
        x: 2,
        y: query.y + 2,
        w: w - 4,
        h: QUERY - 4,
    };
    fill(canvas, inner, field);
    draw_search_glass(canvas, w, h, 16, query.y + (QUERY - 15) / 2, ink);
    let y = query.y + (QUERY - line) / 2;
    let caret = if state.query.is_empty() {
        let text = t("Type here to search");
        draw_rice_text(canvas, w, h, 46, y, text, hint, style);
        44
    } else {
        let shown = fit_rice_text(&state.query, w - 70, style);
        draw_rice_text(canvas, w, h, 46, y, &shown, ink, style);
        47 + rice_text_width(&shown, style)
    };
    let caret = Rect {
        x: caret,
        y: query.y + 12,
        w: 1,
        h: QUERY - 24,
    };
    fill(canvas, caret, ink);
}

impl RicePlate {
    /// Offer what the chosen result can do; after every change of the choice.
    pub(crate) fn refresh_win10_search(&mut self) {
        use task_menu::Item;
        let Some(sp) = self.spotlight.as_ref().filter(|sp| sp.ten.is_some()) else {
            return;
        };
        let item = sp.state.results.get(sp.state.selected);
        let acts = match item.map(|item| &item.kind) {
            Some(SpotlightKind::App { action, .. }) if action.starts_with("desktop:") => {
                let prefs = Win10Prefs::load_default();
                let tiles = crate::win10_start_menu::resolve_tiles(&prefs, &self.dock_apps);
                let on_start = tiles.iter().any(|tile| tile.action == *action);
                let pins = crate::win10_taskbar::resolve_pins(&prefs, &self.dock_apps);
                let on_taskbar = pins.iter().any(|pin| pin.action == *action);
                let mut acts = vec![
                    Act::Open,
                    Act::Location,
                    Act::App(if on_start {
                        Item::UnpinStart
                    } else {
                        Item::PinStart
                    }),
                    Act::App(if on_taskbar {
                        Item::UnpinTaskbar
                    } else {
                        Item::PinTaskbar
                    }),
                ];
                if self.can_add_to_desktop(action) {
                    acts.push(Act::App(Item::AddDesktop));
                }
                acts
            }
            Some(SpotlightKind::RecentDoc { .. }) => vec![Act::Open, Act::Location],
            Some(SpotlightKind::App { .. } | SpotlightKind::Setting { .. }) => vec![Act::Open],
            Some(SpotlightKind::Calculator { .. }) | None => Vec::new(),
        };
        if let Some(view) = self.spotlight.as_mut().and_then(|sp| sp.ten.as_mut()) {
            view.act = view.act.filter(|&act| act < acts.len());
            view.acts = acts;
        }
    }

    fn run_win10_search_act(&mut self, act: Act, qh: &QueueHandle<Self>) {
        match act {
            Act::Open => self.activate_spotlight_selected(false, qh),
            Act::Location => self.activate_spotlight_selected(true, qh),
            Act::App(item) => {
                let action = self.spotlight.as_ref().and_then(|sp| {
                    match &sp.state.results.get(sp.state.selected)?.kind {
                        SpotlightKind::App { action, .. } => Some(action.clone()),
                        _ => None,
                    }
                });
                let Some(action) = action else { return };
                // The flyout stays, so several applications can be added.
                self.act_on_app(item, &action, qh);
                self.redraw_spotlight();
            }
        }
    }

    /// The menu of the chosen application; the flyout stays open below it.
    fn open_win10_search_menu(&mut self, at: (f64, f64), qh: &QueueHandle<Self>) {
        let Some(sp) = self.spotlight.as_ref() else {
            return;
        };
        let item = sp.state.results.get(sp.state.selected);
        let Some(SpotlightKind::App { action, .. }) = item.map(|item| &item.kind) else {
            return;
        };
        let (action, height) = (action.clone(), sp.height);
        if !action.starts_with("desktop:") {
            return;
        }
        let prefs = Win10Prefs::load_default();
        let tiles = crate::win10_start_menu::resolve_tiles(&prefs, &self.dock_apps);
        let pins = crate::win10_taskbar::resolve_pins(&prefs, &self.dock_apps);
        let rows = task_menu::win10_start_rows(
            tiles
                .iter()
                .find(|tile| tile.action == action)
                .map(|tile| tile.wide),
            pins.iter().any(|pin| pin.action == action),
            self.can_add_to_desktop(&action),
            false,
        );
        let rows = task_menu::with_uninstall(rows, self.menu_state.app_path(&action).is_some());
        let above = f64::from(height) - at.1;
        let menu = f64::from(task_menu::metrics(&self.recipe).height(&rows));
        let lift = if above >= menu { above - menu } else { above };
        let output = self
            .primary_output
            .clone()
            .or_else(|| self.outputs.outputs().next());
        let lift = lift.max(0.0).round() as u32;
        self.open_context_menu(rows, None, Some(action), at.0, lift, None, output, qh);
    }

    /// True when the key belongs to the actions on the right.
    pub(crate) fn win10_search_key(&mut self, key: Keysym, qh: &QueueHandle<Self>) -> bool {
        let Some(sp) = self.spotlight.as_mut() else {
            return false;
        };
        let home = sp.state.query.trim().is_empty();
        let Some(view) = sp.ten.as_mut() else {
            return false;
        };
        let count = view.acts.len();
        match (key, view.act) {
            (Keysym::Right, _) if home => sp.state.step(1),
            (Keysym::Left, _) if home => sp.state.step(-1),
            (Keysym::Right, None) if count > 0 => view.act = Some(0),
            (Keysym::Left, Some(_)) => view.act = None,
            (Keysym::Up, Some(act)) => view.act = Some((act + count - 1) % count),
            (Keysym::Down, Some(act)) => view.act = Some((act + 1) % count),
            (Keysym::Return | Keysym::KP_Enter, Some(act)) if !home => {
                let act = view.acts[act];
                self.run_win10_search_act(act, qh);
                return true;
            }
            (Keysym::Menu, _) => {
                let chosen = sp.state.selected;
                let rect = layout(&sp.state, sp.height)
                    .into_iter()
                    .find(|(slot, _)| *slot == Slot::Result(chosen));
                if let Some((_, rect)) = rect {
                    let middle = (rect.x + rect.w / 2, rect.y + rect.h / 2);
                    self.open_win10_search_menu((middle.0.into(), middle.1.into()), qh);
                }
                return true;
            }
            _ => {
                view.act = None;
                return false;
            }
        }
        self.redraw_spotlight();
        true
    }

    pub(crate) fn win10_search_pointer(
        &mut self,
        kind: &PointerEventKind,
        surface: &WlSurface,
        at: (f64, f64),
        qh: &QueueHandle<Self>,
    ) {
        if let Some(action) = self.follow_app_press(kind, surface, at, qh) {
            self.close_spotlight();
            self.menu_state.refresh_apps();
            self.launch_installed_app(&action);
            return;
        }
        let Some(sp) = self.spotlight.as_mut() else {
            return;
        };
        let Some(view) = sp.ten.as_mut() else { return };
        let hit = hit(&sp.state, view, sp.height, at);
        if self.task_menu.as_ref().is_some_and(|menu| menu.over_start) {
            // Its open menu comes first: a left click only closes it.
            let PointerEventKind::Press { button, .. } = *kind else {
                return;
            };
            self.task_menu = None;
            if button != BTN_RIGHT {
                return;
            }
        }
        match *kind {
            PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                let act = match hit {
                    Some(Hit::Act(index)) => Some(index),
                    _ => None,
                };
                // Only the tiles follow the pointer: choosing a row on the way
                // to the actions would change them.
                let chosen = match hit {
                    Some(Hit::Result(index)) if sp.state.query.trim().is_empty() => index,
                    _ => sp.state.selected,
                };
                let hovered = match hit {
                    Some(Hit::Result(index)) => Some(index),
                    _ => None,
                };
                if (view.act, sp.state.selected, sp.state.hovered) != (act, chosen, hovered) {
                    (view.act, sp.state.selected, sp.state.hovered) = (act, chosen, hovered);
                    self.redraw_spotlight();
                }
            }
            PointerEventKind::Press { button, .. } => match (hit, button) {
                (Some(Hit::Act(index)), BTN_LEFT) => {
                    let act = view.acts[index];
                    self.run_win10_search_act(act, qh);
                }
                (Some(Hit::Result(index)), BTN_LEFT | BTN_RIGHT) => {
                    sp.state.selected = index;
                    let action = match &sp.state.results[index].kind {
                        SpotlightKind::App { action, .. } => Some(action.clone()),
                        _ => None,
                    };
                    self.redraw_spotlight();
                    if button == BTN_RIGHT {
                        return self.open_win10_search_menu(at, qh);
                    }
                    let armed =
                        action.is_some_and(|action| self.arm_app_press(&action, kind, surface, at));
                    if !armed {
                        self.activate_spotlight_selected(false, qh);
                    }
                }
                _ => {}
            },
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{installed_apps::App, recent_documents};

    fn state(query: &str) -> SpotlightState {
        let app = |id: &str, name: &str| App {
            action: format!("desktop:{id}.desktop"),
            name: name.to_owned(),
            search_text: name.to_lowercase(),
            path: format!("/{id}.desktop").into(),
            category: Default::default(),
        };
        let apps: Vec<App> = (0..9)
            .map(|index| app(&format!("app{index}"), &format!("Sound {index}")))
            .collect();
        let recents = recent_documents::parse(
            r#"<xbel><bookmark href="file:///tmp/sound%20notes.txt" modified="2026-01-01T00:00:00Z"></bookmark></xbel>"#,
        )
        .unwrap();
        assert_eq!(recents.len(), 1);
        let mut state = SpotlightState::for_win10(&apps[..2], 1, &recents);
        for ch in query.chars() {
            state.push_char(ch, &apps[..2], &recents);
        }
        state
    }

    fn headings(state: &SpotlightState) -> Vec<&'static str> {
        let slots = layout(state, HEIGHT).into_iter();
        slots
            .filter_map(|(slot, _)| match slot {
                Slot::Heading(title) => Some(title),
                Slot::Result(_) => None,
            })
            .collect()
    }

    #[test]
    fn top_apps_are_only_the_ones_really_used() {
        let used = state("");
        let apps = used.results.iter();
        let apps = apps.filter(|item| matches!(item.kind, SpotlightKind::App { .. }));
        assert_eq!(apps.count(), 1);
        let mut fresh = state("");
        fresh.used_apps = Some(0);
        assert_eq!(headings(&fresh), ["Apps", "Recent"]);
    }

    #[test]
    fn results_are_grouped_and_every_row_is_reachable() {
        assert_eq!(headings(&state("")), ["Top apps", "Recent"]);
        let found = state("sound");
        assert_eq!(
            headings(&found),
            ["Best match", "Apps", "Settings", "Documents"]
        );
        let view = View::default();
        for (slot, rect) in layout(&found, HEIGHT) {
            let at = (f64::from(rect.x + 5), f64::from(rect.y + 5));
            let expected = match slot {
                Slot::Result(index) => Some(Hit::Result(index)),
                Slot::Heading(_) => None,
            };
            assert_eq!(hit(&found, &view, HEIGHT, at), expected);
        }
    }

    #[test]
    fn a_short_screen_never_pushes_rows_below_the_query() {
        let height = height(400, 40);
        for query in ["", "sound"] {
            for (_, rect) in layout(&state(query), height) {
                assert!(rect.y + rect.h <= height - QUERY);
            }
        }
    }

    #[test]
    fn actions_belong_to_a_typed_query_only() {
        let view = View {
            acts: vec![Act::Open, Act::Location],
            act: None,
        };
        let at = (f64::from(LIST + 40), f64::from(ACTS_TOP + 40));
        let found = hit(&state("sound"), &view, HEIGHT, at);
        assert_eq!(found, Some(Hit::Act(1)));
        assert!(!matches!(
            hit(&state(""), &view, HEIGHT, at),
            Some(Hit::Act(_))
        ));
    }

    #[test]
    fn german_words_find_the_win10_pages() {
        for (query, page) in [("hintergrund", "wallpaper"), ("akku", "battery")] {
            let found = state(query);
            assert_eq!(found.results[0].kind, SpotlightKind::Setting { page });
        }
    }
}
