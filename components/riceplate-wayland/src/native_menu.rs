//! Bounded, input-independent navigation for a real native RicePlate menu.
//! Every row maps to a validated recipe action; labels never become commands.

use std::{
    borrow::Cow,
    collections::HashSet,
    time::{Duration, Instant},
};
use unicode_segmentation::UnicodeSegmentation;

use crate::{
    installed_apps::{self, App, Category},
    menu_recents::Frequency,
    native_ime::{Pending, Preedit},
    recent_documents::{self, Document, Recent},
    recipe::{MenuContentKind, MenuPresentation, NativeMenu, StartMenu},
    start_backends::{self, Printers},
    ui_language::Language,
};

pub const WIDTH: u32 = 320;
pub const HEIGHT: u32 = 304;
/// Opt-in XP footer: three separate buttons with an inert gap between them.
pub const LUNA_FOOTER_Y: u32 = HEIGHT - 28;
pub const LUNA_LOCK_RECT: (u32, u32) = (7, 79);
pub const LUNA_LOGOUT_RECT: (u32, u32) = (86, 183);
pub const LUNA_CLOSE_RECT: (u32, u32) = (251, 315);
/// Schema-v13 Start footer (LX3): Lock keeps its place; "Log Off" and
/// "Turn Off Computer" open their confirmation dialogs. Esc / outside
/// click still close the menu.
pub const LUNA_START_LOGOFF_RECT: (u32, u32) = (86, 166);
pub const LUNA_START_TURNOFF_RECT: (u32, u32) = (172, 315);
const HEADER_BUTTON_WIDTH: u32 = 56;
const HEADER_BUTTON_GAP: u32 = 4;
const HEADER_BUTTON_MARGIN: u32 = 4;
/// Space reserved for actual search/saved buttons beside the menu title.
pub const HEADER_ACTIONS_WIDTH: u32 =
    HEADER_BUTTON_WIDTH * 2 + HEADER_BUTTON_GAP + HEADER_BUTTON_MARGIN;

/// Keep the entire native menu reachable on a small or rotated logical output.
/// A fixed-ratio fit is used only when the original dimensions cannot fit;
/// the painter and pointer coordinate transform share this geometry.
pub fn fitted_size(output_width: u32, output_height: u32, panel_height: u32) -> (u32, u32) {
    let available_width = output_width.saturating_sub(8).max(1);
    let available_height = output_height
        .saturating_sub(panel_height.saturating_add(8))
        .max(1);
    let scale = (available_width as f64 / WIDTH as f64)
        .min(available_height as f64 / HEIGHT as f64)
        .min(1.0);
    (
        (WIDTH as f64 * scale).floor().max(1.0) as u32,
        (HEIGHT as f64 * scale).floor().max(1.0) as u32,
    )
}

/// Optional Luna-columns presentation size at common desktop resolutions.
/// The logical menu and all action rectangles remain 320×304; the compositor
/// surface is scaled together with its inverse pointer coordinate mapping.
/// On ordinary 800-1024px nested laptop outputs show a physically readable
/// XP menu, not the undersized 320px reference raster. On rotated/tiny
/// outputs keep the original full-size/compact fallbacks.
pub fn fitted_luna_size(output_width: u32, output_height: u32, panel_height: u32) -> (u32, u32) {
    let available_width = output_width.saturating_sub(8);
    let available_height = output_height.saturating_sub(panel_height.saturating_add(8));
    // XP X11 gives the Start menu a substantial portion of the desktop.
    // Preserve the 20:19 source aspect ratio and the exact logical hit
    // rectangles, but grow the presentation for laptop/desktop-sized outputs.
    // 1024px remains unchanged to protect small/nested workstation layouts.

    if output_width >= 1600 && available_width >= 560 && available_height >= 532 {
        (560, 532)
    } else if output_width >= 1280 && available_width >= 480 && available_height >= 456 {
        (480, 456)
    } else if output_width >= 960 && available_width >= 400 && available_height >= 380 {
        (400, 380)
    } else if (760..1280).contains(&output_width)
        && available_width >= 360
        && available_height >= 342
    {
        (360, 342)
    } else {
        return fitted_size(output_width, output_height, panel_height);
    }
}

pub fn input_coords(position: (f64, f64), size: (u32, u32)) -> (f64, f64) {
    (
        position.0 * f64::from(WIDTH) / f64::from(size.0.max(1)),
        position.1 * f64::from(HEIGHT) / f64::from(size.1.max(1)),
    )
}
pub const TAB_TOP: u32 = 46;
pub const TAB_HEIGHT: u32 = 40;
pub const SIDEBAR_WIDTH: u32 = 112;
/// Left (programs) column edge. P1-2 moved it 16 logical px left; P1-1 moves
/// it 8 px more so XP's longest German right-column label, "Zuletzt
/// verwendete Dokumente" (bold, ~140 px), fits without an ellipsis.
pub const COLUMNS_SPLIT: u32 = 136;
/// v13 Start right column: tiles start 6 px into the blue pane and end 4 px
/// before the frame (XP's places list runs almost edge to edge).
pub const START_RIGHT_X: u32 = COLUMNS_SPLIT + 6;
pub const START_RIGHT_WIDTH: u32 = WIDTH - START_RIGHT_X - 4;
const COLUMNS_LEFT: u32 = 8;
const COLUMNS_RIGHT: u32 = 152;
const COLUMNS_TOP: u32 = 92;
// Luna's right-hand places/session links use a tighter XP-like vertical rhythm;
// keep every real hit target above the 28px footer even with six actions.
const COLUMNS_RIGHT_TOP: u32 = 54;
const COLUMNS_RIGHT_ROW_HEIGHT: u32 = 28;
pub const COLUMNS_RIGHT_DENSE_ROW_HEIGHT: u32 = 22;
pub const COLUMNS_RIGHT_XP_PARITY_ROW_HEIGHT: u32 = 18;
pub const SIDEBAR_ROW_HEIGHT: u32 = 44;
pub const ACTION_TOP: u32 = 108;
pub const ACTION_HEIGHT: u32 = 42;
pub const VISIBLE_ACTIONS: usize = 4;
pub const MAX_PINS: usize = 8;

/// What pinning an app dropped on the Start button did.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PinOutcome {
    Pinned,
    AlreadyPinned,
    /// No discovered installed app has that desktop-file ID.
    NotInstalled,
    /// The Pinned area is at its recipe budget.
    Full,
    /// This menu has no Start Pinned area.
    Unsupported,
}
// A small output gets a real, full-resolution list instead of a downscaled
// 320x304 bitmap. The smallest outputs still use the existing proportional
// fit: below this bound even a single readable row cannot be guaranteed.
pub const COMPACT_MIN_WIDTH: u32 = 168;
pub const COMPACT_MIN_HEIGHT: u32 = 144;
pub const COMPACT_TABS_TOP: u32 = 34;
pub const COMPACT_TABS_HEIGHT: u32 = 34;
pub const COMPACT_ACTION_TOP: u32 = 75;
pub const COMPACT_ACTION_HEIGHT: u32 = 34;
pub const COMPACT_FOOTER_HEIGHT: u32 = 25;

pub fn compact_layout(size: (u32, u32)) -> bool {
    (size.0 < WIDTH || size.1 < HEIGHT)
        && size.0 >= COMPACT_MIN_WIDTH
        && size.1 >= COMPACT_MIN_HEIGHT
}

pub fn compact_visible_actions(size: (u32, u32)) -> usize {
    ((size
        .1
        .saturating_sub(COMPACT_ACTION_TOP + COMPACT_FOOTER_HEIGHT)
        / COMPACT_ACTION_HEIGHT) as usize)
        .clamp(1, VISIBLE_ACTIONS)
}
// Schema-v13 XP Start inside the existing 320x304 logical raster (a bridge
// until LX4 paints the Start menu at output resolution). The left column
// begins below the status line painted at y=47; All Programs keeps the v12
// footer-adjacent hit rectangle so pointer automation stays stable.
const START_LEFT_TOP: u32 = 58;
const START_LEFT_BOTTOM: u32 = 236;
pub const START_ALL_PROGRAMS_Y: u32 = 242;
const START_ALL_PROGRAMS_HEIGHT: u32 = 28;
const START_RIGHT_TOP: u32 = 44;
const START_RIGHT_BOTTOM: u32 = LUNA_FOOTER_Y - 4;
const START_SEPARATOR: u32 = 4;
/// Real installed browsers/mail clients, in preference order. Until LX4 asks
/// GLib for the desktop's default `x-scheme-handler/https` / `mailto` handler,
/// `internet`/`email` resolve to the first one installed, else unavailable.
const BROWSER_APPS: &[&str] = &[
    "desktop:firefox.desktop",
    "desktop:org.mozilla.firefox.desktop",
    "desktop:chromium.desktop",
    "desktop:chromium-browser.desktop",
    "desktop:google-chrome.desktop",
    "desktop:org.gnome.Epiphany.desktop",
    "desktop:firefox_firefox.desktop",
    "desktop:chromium_chromium.desktop",
    "desktop:org.chromium.Chromium.desktop",
    "desktop:net.waterfox.waterfox.desktop",
    "desktop:waterfox.desktop",
    "desktop:brave-browser.desktop",
    "desktop:vivaldi-stable.desktop",
    "desktop:falkon.desktop",
];
const MAIL_APPS: &[&str] = &[
    "desktop:thunderbird.desktop",
    "desktop:org.mozilla.Thunderbird.desktop",
    "desktop:org.gnome.Evolution.desktop",
    "desktop:geary.desktop",
    "desktop:org.gnome.Geary.desktop",
];
/// Menu actions whose program comes from the helper table: besides the Start
/// identifiers they are greyed with a reason when that program is missing.
pub fn gated(action: &str) -> bool {
    crate::recipe::START_MENU_ACTIONS.contains(&action)
        || matches!(action, "terminal" | "applications")
}

#[cfg(test)]
pub fn browser_app_ids() -> Vec<String> {
    BROWSER_APPS.iter().map(|id| (*id).to_owned()).collect()
}

#[cfg(test)]
pub fn mail_app_ids() -> Vec<String> {
    MAIL_APPS.iter().map(|id| (*id).to_owned()).collect()
}

/// Start identifiers whose backend has not landed yet. Empty since LX4:
/// recent documents and printers now report their real state.
pub const START_PENDING_ACTIONS: &[&str] = &[];
const APP_REFRESH_INTERVAL: Duration = Duration::from_secs(30);
const APP_REMOVED_NOTICE: &str = "Selected application is no longer available";
const CONTENT_HEADER_HEIGHT: u32 = 14;
const CONTENT_LIST_HEIGHT: u32 = 30;
const CONTENT_GRID_HEIGHT: u32 = 46;
const WHEEL_PAGE_PIXELS: f64 = 48.0;

/// Pixel geometry shared by painting and pointer/keyboard navigation.
/// The index always refers to the flattened, currently available action list.
pub struct MenuTile<'a> {
    pub action: &'a str,
    pub index: usize,
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
    pub grid: bool,
}

pub struct MenuSection<'a> {
    pub title: &'a str,
    pub x: u32,
    pub kind: MenuContentKind,
    pub top: u32,
    pub items: Vec<MenuTile<'a>>,
}

pub fn action_label(action: &str) -> &'static str {
    match action {
        "applications" => "Applications",
        "terminal" => "Terminal",
        "settings" => "RiceSpice settings",
        "help" => "Help and Support",
        "run" => "Run...",
        "clip-history" => "RiceClip history",
        "documents" => "My Documents",
        "computer" => "My Computer",
        "pictures" => "My Pictures",
        "music" => "My Music",
        "lock" => "Lock screen",
        "logout" => "Log out of RiceBowl",
        "wifi-toggle" => "Toggle Wi-Fi radio",
        "bluetooth-toggle" => "Toggle Bluetooth radio",
        "audio-mute" => "Toggle speaker mute",
        "audio-up" => "Volume +5%",
        "audio-down" => "Volume -5%",
        "notifications" => "Notifications",
        "internet" => "Internet",
        "email" => "E-mail",
        "recent-documents" => "My Recent Documents",
        "printers" => "Printers and Faxes",
        "search" => "Search",
        "network" => "My Network Places",
        "turn-off" => "Turn Off Computer",
        "log-off" => "Log Off",
        _ => "Unsupported",
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum View {
    #[default]
    Groups,
    Programs,
    Search,
    Saved,
}

fn query_append_fits(prefix: &str, suffix: &str) -> bool {
    prefix.len().saturating_add(suffix.len()) <= 96
        && prefix
            .chars()
            .count()
            .saturating_add(suffix.chars().count())
            <= 32
        && !suffix.chars().any(|c| {
            c.is_control() || matches!(c, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hit {
    Group(usize),
    Action(usize),
    Search,
    Saved,
    Close,
    FooterLock,
    FooterLogout,
    /// v13 Start only: opens the Turn Off Computer dialog.
    FooterTurnOff,
    /// LX4 cascade row: (column index, row index within the column).
    Flyout(u8, usize),
    /// Inside the cascade area but on no row (padding / transparent).
    FlyoutBlank,
    /// A base Start tile (Groups index) while All Programs is open.
    StartBase(usize),
}

/// One geometry contract for painting, pointer input and compact reflow.
pub fn header_button_rect(size: (u32, u32), hit: Hit) -> Option<(u32, u32, u32, u32)> {
    let x = size.0.checked_sub(HEADER_ACTIONS_WIDTH)?;
    let x = match hit {
        Hit::Search => x,
        Hit::Saved => x + HEADER_BUTTON_WIDTH + HEADER_BUTTON_GAP,
        _ => return None,
    };
    let height = if size == (WIDTH, HEIGHT) { 28 } else { 24 };
    Some((x, 4, HEADER_BUTTON_WIDTH, height))
}

/// Full-size Luna footer only. Compact outputs and other menu variants keep
/// their original one-click Close target, avoiding unusable miniature buttons.
pub fn luna_footer_hit(menu: &NativeMenu, x: f64, y: f64) -> Option<Hit> {
    if menu.presentation != MenuPresentation::Columns
        || menu.palette.is_none()
        || !x.is_finite()
        || !y.is_finite()
        || x < 0.0
        || x >= f64::from(WIDTH)
        || y < f64::from(LUNA_FOOTER_Y)
        || y >= f64::from(HEIGHT)
    {
        return None;
    }
    let within = |rect: (u32, u32)| x >= f64::from(rect.0) && x < f64::from(rect.1);
    if menu.start.is_some() {
        return if within(LUNA_LOCK_RECT) {
            Some(Hit::FooterLock)
        } else if within(LUNA_START_LOGOFF_RECT) {
            Some(Hit::FooterLogout)
        } else if within(LUNA_START_TURNOFF_RECT) {
            Some(Hit::FooterTurnOff)
        } else {
            None
        };
    }
    if x >= f64::from(LUNA_LOCK_RECT.0) && x < f64::from(LUNA_LOCK_RECT.1) {
        Some(Hit::FooterLock)
    } else if x >= f64::from(LUNA_LOGOUT_RECT.0) && x < f64::from(LUNA_LOGOUT_RECT.1) {
        Some(Hit::FooterLogout)
    } else if x >= f64::from(LUNA_CLOSE_RECT.0) && x < f64::from(LUNA_CLOSE_RECT.1) {
        Some(Hit::Close)
    } else {
        None
    }
}

fn header_hit(x: f64, y: f64, size: (u32, u32)) -> Option<Hit> {
    [Hit::Search, Hit::Saved].into_iter().find(|hit| {
        header_button_rect(size, *hit).is_some_and(|(left, top, width, height)| {
            x >= f64::from(left)
                && x < f64::from(left + width)
                && y >= f64::from(top)
                && y < f64::from(top + height)
        })
    })
}

/// XP-era German Start wording now lives in the one `ui_language` catalog.
use crate::ui_language::german_start_label;

/// XP's `MenuShowDelay` default: a submenu opens after the pointer rests
/// on its anchor this long, so a diagonal move to another row is not hijacked.
pub const CASCADE_OPEN_DELAY: Duration = Duration::from_millis(400);

/// Start cascades that open from a hovered anchor row.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Cascade {
    Programs,
    Recent,
}

#[derive(Debug, Default)]
pub struct MenuState {
    /// UI language snapshot (session start); the existing `ui_language` catalog.
    pub language: Language,
    /// Anchor the pointer rests on, and when its cascade opens.
    hover_pending: Option<(Cascade, Instant)>,
    pub visible: bool,
    pub group: usize,
    pub selected: usize,
    pub notice: Option<&'static str>,
    /// Transient pointer affordance; never changes keyboard action selection.
    pub footer_hover: Option<Hit>,
    /// P1-2: the Start menu was opened with the pointer, so no tile shows
    /// the selection highlight until the pointer hovers one or a key is
    /// pressed. `selected` itself is untouched (the keyboard walk is the same).
    pub selection_hidden: bool,
    /// Why My Pictures / My Music cannot open (checked when Start opens).
    places: [Option<&'static str>; 2],
    pub view: View,
    pub search: String,
    pub(crate) preedit: Option<Preedit>,
    pub pins: Vec<String>,
    pub apps: Vec<App>,
    /// Only discovered XDG apps are displayed; the opt-in XP Luna rice may
    /// restore a bounded private history, while all other rices remain session-only.
    recent_apps: Vec<String>,
    /// LX4: bounded launch counts with decay; `recent_apps` is its ranking.
    frequency: Frequency,
    /// LX4 Start cascades, recent documents and backend state.
    start: StartFlyout,
    recent: Recent,
    printers: Printers,
    defaults: [Option<String>; 2],
    /// Why the terminal / the external application launcher cannot start
    /// (the validated helper table found no program), probed on menu open.
    helper_gaps: [Option<&'static str>; 2],
    start_viewport: u32,
    last_backend_refresh: Option<Instant>,
    wheel_remainder: f64,
    last_app_refresh: Option<Instant>,
}

impl MenuState {
    pub fn with_pins(pins: Vec<String>) -> Self {
        Self {
            pins,
            ..Self::default()
        }
    }

    pub fn with_pins_and_recents(pins: Vec<String>, frequency: Frequency) -> Self {
        Self {
            pins,
            recent_apps: frequency.ids(),
            frequency,
            ..Self::default()
        }
    }

    pub fn with_language(mut self, language: Language) -> Self {
        self.language = language;
        self
    }

    pub fn recent_apps(&self) -> &[String] {
        &self.recent_apps
    }

    pub fn frequency(&self) -> &Frequency {
        &self.frequency
    }

    /// Refresh the bounded application index when the menu is opened, never on
    /// keypress or during rendering. Changes are picked up on the next opening.
    pub fn refresh_apps(&mut self) {
        if self
            .last_app_refresh
            .is_some_and(|last| last.elapsed() < APP_REFRESH_INTERVAL)
        {
            return;
        }
        self.replace_apps(installed_apps::discover());
        self.last_app_refresh = Some(Instant::now());
    }

    /// Reconcile by desktop ID, not numeric row: a removed app must not
    /// silently turn Enter into activation of its successor.
    fn replace_apps(&mut self, apps: Vec<App>) {
        let selected_action = if self.view == View::Programs {
            self.program_actions()
                .get(self.selected)
                .map(|action| (*action).to_owned())
        } else {
            None
        };
        self.apps = apps;
        if let Some(action) = selected_action {
            if let Some(index) = self
                .program_actions()
                .iter()
                .position(|candidate| *candidate == action)
            {
                self.selected = index;
            } else {
                // Out of bounds until a fresh pointer or keyboard gesture.
                // Unlike usize::MAX, len() remains safe for the AT-SPI focus ID.
                self.selected = self.program_actions().len();
                self.notice = Some(APP_REMOVED_NOTICE);
            }
        } else if self.view == View::Programs {
            self.selected = self.selected.min(self.program_actions().len());
        }
        self.recent_apps
            .retain(|id| self.apps.iter().any(|app| app.action == *id));
        let apps = &self.apps;
        self.frequency
            .retain(|id| apps.iter().any(|app| app.action == id));
    }

    /// A single catalog ordering contract for painting, keyboard selection
    /// and index reconciliation across fast filtering and XDG refreshes.
    fn program_actions(&self) -> Vec<&str> {
        let query = self.search.trim();
        if query.is_empty() && self.start.programs {
            return self
                .open_category()
                .map(|category| self.category_apps(category))
                .unwrap_or_default();
        }
        if query.is_empty() {
            return self.apps.iter().map(|app| app.action.as_str()).collect();
        }
        let mut matches: Vec<_> = self
            .apps
            .iter()
            .enumerate()
            .filter_map(|(index, app)| {
                app.match_score(query)
                    .map(|score| (score, index, app.action.as_str()))
            })
            .collect();
        matches.sort_by_key(|(score, index, _)| (*score, *index));
        matches.into_iter().map(|(_, _, action)| action).collect()
    }

    pub fn label<'a>(&'a self, action: &'a str) -> &'a str {
        if let Some(document) = self.search_document(action) {
            return document.name.as_str();
        }
        self.apps
            .iter()
            .find(|app| app.action == action)
            .map_or_else(|| action_label(action), |app| app.name.as_str())
    }

    /// A recent document behind a Search result action (its `file:///` URI).
    pub fn search_document(&self, action: &str) -> Option<&Document> {
        if !action.starts_with("file:///") {
            return None;
        }
        match &self.recent {
            Recent::Items(items) => items.iter().find(|doc| doc.uri == action),
            _ => None,
        }
    }

    /// The columns rice has a narrow system shelf. Keep the full action names
    /// for search and assistive technology, but paint short, unambiguous labels
    /// that actually fit the fixed-width native menu, including unavailable
    /// logout. Other menu presentations retain their established wording.
    pub fn visible_label<'a>(
        &'a self,
        menu: &NativeMenu,
        action: &'a str,
        logout_enabled: bool,
    ) -> &'a str {
        if menu.start.is_some() && self.language == Language::German {
            if let Some(label) = german_start_label(action) {
                return label;
            }
        }
        let label = self.english_label(menu, action, logout_enabled);
        // Only our own entries are translated, never an app or a file name.
        let own = self.search_document(action).is_none()
            && !self.apps.iter().any(|app| app.action == action);
        if menu.start.is_some() && own {
            self.language.tr(label)
        } else {
            label
        }
    }

    fn english_label<'a>(
        &'a self,
        menu: &NativeMenu,
        action: &'a str,
        logout_enabled: bool,
    ) -> &'a str {
        if menu.start.is_some() {
            // Short painted forms for the narrow 320px bridge raster; the full
            // action_label() names remain for search and AT-SPI.
            // LX4 paints at output resolution: XP's full names fit. A
            // disabled entry is greyed; its reason is the notice/AT-SPI text.
            match action {
                "internet" | "email" | "recent-documents" | "printers" | "network" | "search"
                | "turn-off" | "log-off" => return action_label(action),
                "applications" => return "All Programs",
                "settings" => return "Control Panel",
                "help" => return "Help and Support",
                _ => {}
            }
        }
        if menu.presentation == MenuPresentation::Columns {
            match action {
                "applications" if menu.palette.is_some() => return "All Programs",
                "settings" if menu.palette.is_some() => return "Control Panel",
                "help" if menu.palette.is_some() => return "Help & Support",
                "settings" => return "Settings",
                "logout" if !logout_enabled => return "Log out (N/A)",
                "logout" => return "Log out",
                _ => {}
            }
        }
        if action == "logout" && !logout_enabled {
            "Log out (unavailable)"
        } else {
            self.label(action)
        }
    }

    /// A UI-owned label in the session language (existing `ui_language`).
    pub fn ui(&self, english: &'static str, german: &'static str) -> &'static str {
        self.language.label(english, german)
    }

    /// All Programs group name in the session language.
    pub fn category_label(&self, category: Category) -> &'static str {
        self.language.tr(category.label())
    }

    pub fn app_path(&self, action: &str) -> Option<&std::path::Path> {
        self.apps
            .iter()
            .find(|app| app.action == action)
            .map(|app| app.path.as_path())
    }

    /// Promote a successfully dispatched desktop application in Luna's
    /// narrow start-menu preview, without changing the alphabetic catalogue.
    /// Fixed recipe commands and unknown desktop IDs cannot enter history.
    pub fn record_app_launch(&mut self, action: &str) -> bool {
        if !self.apps.iter().any(|app| app.action == action) {
            return false;
        }
        self.frequency.record(action, crate::menu_recents::today());
        self.recent_apps = self.frequency.ids();
        true
    }

    /// A launcher helper that reported failure must not leave the app in the
    /// recent-programs shelf as if it had started. Returns true when removed.
    pub fn forget_app_launch(&mut self, action: &str) -> bool {
        if self.frequency.forget(action) {
            self.recent_apps = self.frequency.ids();
            return true;
        }
        let before = self.recent_apps.len();
        self.recent_apps.retain(|previous| previous != action);
        self.recent_apps.len() != before
    }

    /// Only actual discovered XDG desktop files can populate XP's quick
    /// program shelf. Prefer familiar real browser/mail applications on a
    /// fresh login, *after* previously launched apps. Never synthesize app
    /// links, bypass XDG visibility or launch guessed command lines.
    fn luna_preview_apps(&self, limit: usize) -> Vec<&str> {
        if limit == 0 {
            return Vec::new();
        }
        let mut result = Vec::with_capacity(limit.min(self.apps.len()));
        for id in &self.recent_apps {
            if let Some(app) = self.apps.iter().find(|app| app.action == *id) {
                if !result.contains(&app.action.as_str()) {
                    result.push(app.action.as_str());
                    if result.len() == limit {
                        return result;
                    }
                }
            }
        }
        for candidates in [BROWSER_APPS, MAIL_APPS] {
            if let Some(app) = candidates
                .iter()
                .find_map(|id| self.apps.iter().find(|app| app.action == *id))
            {
                if !result.contains(&app.action.as_str()) {
                    result.push(app.action.as_str());
                    if result.len() == limit {
                        return result;
                    }
                }
            }
        }
        for app in &self.apps {
            if !result.contains(&app.action.as_str()) {
                result.push(app.action.as_str());
                if result.len() == limit {
                    break;
                }
            }
        }
        result
    }

    /// The discovered XDG application behind a v13 `internet` / `email`
    /// action (see `BROWSER_APPS`); `None` means honestly unavailable.
    pub fn default_app(&self, action: &str) -> Option<&App> {
        let (candidates, resolved) = match action {
            "internet" => (BROWSER_APPS, self.defaults[0].as_deref()),
            "email" => (MAIL_APPS, self.defaults[1].as_deref()),
            _ => return None,
        };
        // LX4: the desktop's configured default handler first (XDG
        // mimeapps.list, as `gio mime` reports it), then the fixed list.
        resolved
            .and_then(|id| self.apps.iter().find(|app| app.action == id))
            .or_else(|| {
                candidates
                    .iter()
                    .find_map(|id| self.apps.iter().find(|app| app.action == *id))
            })
    }

    /// Whether a schema-v13 Start identifier can act right now. Every other
    /// action keeps its existing availability handling and returns true.
    pub fn action_available(&self, action: &str, logout_enabled: bool) -> bool {
        match action {
            "internet" | "email" => self.default_app(action).is_some(),
            "log-off" => logout_enabled,
            "printers" => self.printers == Printers::Available,
            "terminal" => self.helper_gaps[0].is_none(),
            "applications" => self.helper_gaps[1].is_none(),
            "pictures" => self.places[0].is_none(),
            "music" => self.places[1].is_none(),
            _ => !START_PENDING_ACTIONS.contains(&action),
        }
    }

    /// XP "frequently used" shelf: launched apps first, then other
    /// discovered apps, never repeating an app already pinned above.
    /// (LX4 replaces recency with bounded launch counts.)
    fn frequent_apps(&self, limit: usize, exclude: &[&str]) -> Vec<&str> {
        let mut result: Vec<&str> = Vec::with_capacity(limit.min(self.apps.len()));
        let recent = self
            .recent_apps
            .iter()
            .filter_map(|id| self.apps.iter().find(|app| app.action == *id));
        for app in recent.chain(self.apps.iter()) {
            if result.len() == limit {
                break;
            }
            let action = app.action.as_str();
            if !exclude.contains(&action) && !result.contains(&action) {
                result.push(action);
            }
        }
        result
    }

    /// Fixed recipe pins followed by the user's pinned installed apps that are
    /// still installed, bounded by the recipe's pinned budget.
    fn start_pinned_actions<'a>(&'a self, start: &'a StartMenu) -> Vec<&'a str> {
        let mut result: Vec<&str> = start.pinned.iter().map(String::as_str).collect();
        let fixed_apps: Vec<&str> = start
            .pinned
            .iter()
            .filter_map(|action| self.default_app(action))
            .map(|app| app.action.as_str())
            .collect();
        for pin in &self.pins {
            if result.len() >= start.pinned_limit {
                break;
            }
            if let Some(app) = self.apps.iter().find(|app| app.action == *pin) {
                if !fixed_apps.contains(&app.action.as_str()) && !result.contains(&pin.as_str()) {
                    result.push(pin.as_str());
                }
            }
        }
        result
    }

    /// Schema-v13 Start layout: pinned, frequent, All Programs on the left;
    /// right blocks with separators. `MenuSection::top` is the separator
    /// line for every block after the first. Same tiles drive painting,
    /// pointer hits, keyboard order and AT-SPI.
    fn start_sections<'a>(
        &'a self,
        menu: &'a NativeMenu,
        start: &'a StartMenu,
    ) -> Vec<MenuSection<'a>> {
        let programs = &menu.groups[0];
        let sources = programs.content.as_deref().unwrap_or_default();
        let title = |kind| {
            sources
                .iter()
                .find(|source| source.kind == kind)
                .map_or("", |source| source.title.as_str())
        };
        let left_width = COLUMNS_SPLIT - COLUMNS_LEFT - 8;
        let mut result = Vec::with_capacity(3 + start.right.len());
        let mut index = 0;
        let pinned_actions = self.start_pinned_actions(start);
        let pinned_rows = pinned_actions.len() as u32;
        let gap = if pinned_rows > 0 && start.frequent_limit > 0 {
            START_SEPARATOR
        } else {
            0
        };
        let available = START_LEFT_BOTTOM - START_LEFT_TOP - gap;
        let wanted = start.frequent_limit as u32;
        let (pinned_height, frequent_height) = [(30, 30), (28, 22), (28, 18), (22, 18)]
            .into_iter()
            .find(|(pinned, frequent)| pinned_rows * pinned + wanted * frequent <= available)
            .unwrap_or((18, 18));
        // Bounded by the validator; at the extreme a row is dropped, never overlapped.
        let frequent_rows =
            wanted.min(available.saturating_sub(pinned_rows * pinned_height) / frequent_height);
        let mut y = START_LEFT_TOP;
        if start.pinned_limit > 0 {
            let items = pinned_actions
                .iter()
                .copied()
                .enumerate()
                .map(|(row, action)| MenuTile {
                    action,
                    index: index + row,
                    x: COLUMNS_LEFT,
                    y: y + row as u32 * pinned_height,
                    width: left_width,
                    height: pinned_height,
                    grid: false,
                })
                .collect::<Vec<_>>();
            index += items.len();
            result.push(MenuSection {
                title: title(MenuContentKind::Pinned),
                x: COLUMNS_LEFT,
                kind: MenuContentKind::Pinned,
                top: y,
                items,
            });
            y += pinned_rows * pinned_height + gap;
        }
        if start.frequent_limit > 0 {
            let exclude: Vec<&str> = pinned_actions
                .iter()
                .map(|action| {
                    self.default_app(action)
                        .map_or(*action, |app| app.action.as_str())
                })
                .collect();
            let items = self
                .frequent_apps(frequent_rows as usize, &exclude)
                .into_iter()
                .enumerate()
                .map(|(row, action)| MenuTile {
                    action,
                    index: index + row,
                    x: COLUMNS_LEFT,
                    y: y + row as u32 * frequent_height,
                    width: left_width,
                    height: frequent_height,
                    grid: false,
                })
                .collect::<Vec<_>>();
            index += items.len();
            result.push(MenuSection {
                title: title(MenuContentKind::Frequent),
                x: COLUMNS_LEFT,
                kind: MenuContentKind::Frequent,
                top: y.saturating_sub(gap / 2 + 1),
                items,
            });
        }
        result.push(MenuSection {
            title: &programs.title,
            x: COLUMNS_LEFT,
            kind: MenuContentKind::Actions,
            top: START_ALL_PROGRAMS_Y,
            items: vec![MenuTile {
                action: "applications",
                index,
                x: COLUMNS_LEFT,
                y: START_ALL_PROGRAMS_Y,
                width: left_width,
                height: START_ALL_PROGRAMS_HEIGHT,
                grid: false,
            }],
        });
        index += 1;
        let total = start.right.iter().map(Vec::len).sum::<usize>() as u32;
        let separators = start.right.len().saturating_sub(1) as u32;
        let (row_height, separator) = [(28, 8), (22, START_SEPARATOR), (18, START_SEPARATOR)]
            .into_iter()
            .find(|(row, gap)| {
                total * row + separators * gap <= START_RIGHT_BOTTOM - START_RIGHT_TOP
            })
            .unwrap_or((18, START_SEPARATOR));
        let right_width = START_RIGHT_WIDTH;
        let mut y = START_RIGHT_TOP;
        for (block, (group, actions)) in menu.groups[1..].iter().zip(&start.right).enumerate() {
            let top = if block > 0 {
                y += separator;
                y - separator / 2 - 1
            } else {
                y
            };
            let items = actions
                .iter()
                .enumerate()
                .map(|(row, action)| MenuTile {
                    action,
                    index: index + row,
                    x: START_RIGHT_X,
                    y: y + row as u32 * row_height,
                    width: right_width,
                    height: row_height,
                    grid: false,
                })
                .collect::<Vec<_>>();
            index += items.len();
            y += actions.len() as u32 * row_height;
            result.push(MenuSection {
                title: &group.title,
                x: START_RIGHT_X,
                kind: MenuContentKind::Actions,
                top,
                items,
            });
        }
        result
    }

    /// The v13 Start sections the native painter draws (same as hits).
    pub fn start_sections_for_paint<'a>(
        &'a self,
        menu: &'a NativeMenu,
        start: &'a StartMenu,
    ) -> Vec<MenuSection<'a>> {
        self.start_sections(menu, start)
    }

    pub fn open(&mut self) {
        self.start = StartFlyout::default();
        self.visible = true;
        self.group = 0;
        self.selected = 0;
        self.notice = None;
        self.footer_hover = None;
        self.selection_hidden = false;
        self.hover_pending = None;
        self.view = View::Groups;
        self.search.clear();
        self.preedit = None;
        self.wheel_remainder = 0.0;
    }

    /// Opened by the pointer: show no highlight until hover or a key.
    pub fn hide_selection(&mut self) {
        self.selection_hidden = true;
    }

    /// Hover or any key: the selection becomes visible (and usable).
    pub fn reveal_selection(&mut self) {
        self.selection_hidden = false;
    }

    pub fn close(&mut self) {
        self.hover_pending = None;
        self.start = StartFlyout::default();
        self.visible = false;
        self.search.clear();
        self.preedit = None;
        self.footer_hover = None;
        self.wheel_remainder = 0.0;
    }

    pub fn group_by(&mut self, menu: &NativeMenu, delta: isize) {
        let count = menu.groups.len();
        if count == 0 {
            return;
        }
        let step = delta.rem_euclid(count as isize) as usize;
        let target = (self.group + step) % count;
        self.select_group(menu, target);
    }

    /// Select a visible section in columns mode, or switch ordinary menus.
    pub fn select_group(&mut self, menu: &NativeMenu, index: usize) {
        if index >= menu.groups.len() {
            return;
        }
        self.open_group(index);
        if menu.presentation == MenuPresentation::Columns && index > 0 {
            self.selected = self
                .composed_sections(menu)
                .and_then(|sections| {
                    sections
                        .into_iter()
                        .find(|section| section.title == menu.groups[index].title)
                        .and_then(|section| section.items.first().map(|tile| tile.index))
                })
                .unwrap_or(0);
        }
    }

    /// Left/right traverse the two-column grid when a neighbouring tile
    /// exists on the same row; otherwise they retain group switching.
    pub fn horizontal_by(&mut self, menu: &NativeMenu, delta: isize) {
        if menu.presentation == MenuPresentation::Columns && self.view == View::Groups {
            if let Some(sections) = self.composed_sections(menu) {
                let tiles: Vec<_> = sections
                    .iter()
                    .flat_map(|section| section.items.iter())
                    .collect();
                if let Some(current) = tiles.iter().find(|tile| tile.index == self.selected) {
                    let target_right = delta > 0;
                    if (current.x >= COLUMNS_SPLIT) != target_right {
                        if let Some(target) = tiles
                            .iter()
                            .filter(|tile| (tile.x >= COLUMNS_SPLIT) == target_right)
                            .min_by_key(|tile| (tile.y.abs_diff(current.y), tile.index))
                        {
                            self.selected = target.index;
                        }
                    }
                }
            }
            return;
        }
        let neighbour = self.composed_sections(menu).and_then(|sections| {
            let tiles: Vec<_> = sections
                .iter()
                .flat_map(|section| section.items.iter())
                .collect();
            let current = tiles
                .iter()
                .find(|tile| tile.index == self.selected && tile.grid)?;
            let target_x = current.x as isize + delta * current.width as isize;
            tiles
                .iter()
                .find(|tile| tile.grid && tile.y == current.y && tile.x as isize == target_x)
                .map(|tile| tile.index)
        });
        if let Some(index) = neighbour {
            self.selected = index;
            return;
        }
        self.group_by(menu, delta);
    }

    pub fn open_group(&mut self, index: usize) {
        self.start = StartFlyout::default();
        self.group = index;
        self.selected = 0;
        self.view = View::Groups;
        self.search.clear();
        self.notice = None;
        self.wheel_remainder = 0.0;
    }

    pub fn actions<'a>(&'a self, menu: &'a NativeMenu) -> Vec<&'a str> {
        let all = || {
            menu.groups
                .iter()
                .flat_map(|group| group.actions.iter().map(String::as_str))
        };
        match self.view {
            View::Groups => {
                if let Some(sections) = self.composed_sections(menu) {
                    sections
                        .into_iter()
                        .flat_map(|section| section.items.into_iter().map(|tile| tile.action))
                        .collect()
                } else {
                    menu.groups
                        .get(self.group)
                        .into_iter()
                        .flat_map(|group| group.actions.iter().map(String::as_str))
                        .collect()
                }
            }
            View::Programs => self.program_actions(),
            View::Search => {
                let query = self.search.trim().to_lowercase();
                let mut seen = HashSet::new();
                let mut result: Vec<_> = all()
                    .filter(|action| {
                        action_label(action).to_lowercase().contains(&query) && seen.insert(*action)
                    })
                    .collect();
                // Empty search retains the old action list and does not dump
                // every installed application into the four-row menu.
                if !query.is_empty() {
                    // Exact/prefix name matches should not disappear behind
                    // generic keyword hits from alphabetically earlier apps.
                    // The original catalogue order breaks ties predictably.
                    let mut apps: Vec<_> = self
                        .apps
                        .iter()
                        .enumerate()
                        .filter_map(|(index, app)| {
                            app.match_score(&query)
                                .map(|score| (score, index, app.action.as_str()))
                        })
                        .collect();
                    apps.sort_by_key(|(score, index, _)| (*score, *index));
                    result.extend(
                        apps.into_iter()
                            .map(|(_, _, action)| action)
                            .filter(|action| seen.insert(*action)),
                    );
                    // The XDG recent-documents list (newest first), bounded;
                    // the URI is the action and `gio open` is the only verb.
                    if menu.start.is_some() {
                        if let Recent::Items(items) = &self.recent {
                            result.extend(
                                items
                                    .iter()
                                    .filter(|doc| doc.name.to_lowercase().contains(&query))
                                    .take(SEARCH_DOCUMENT_LIMIT)
                                    .map(|doc| doc.uri.as_str()),
                            );
                        }
                    }
                }
                result
            }
            View::Saved => {
                let mut seen = HashSet::new();
                all()
                    .filter(|action| {
                        self.pins.iter().any(|pin| pin.as_str() == *action) && seen.insert(*action)
                    })
                    .collect()
            }
        }
    }

    /// Two genuinely simultaneous columns. Both painter and pointer hit
    /// testing consume the same tiles, so no decorative dead menu entries.
    fn column_sections<'a>(&'a self, menu: &'a NativeMenu) -> Option<Vec<MenuSection<'a>>> {
        if let Some(start) = menu.start.as_ref() {
            return Some(self.start_sections(menu, start));
        }
        let programs = menu.groups.first()?;
        let sources = programs.content.as_ref()?;
        let mut result = Vec::with_capacity(sources.len() + menu.groups.len() - 1);
        let mut index = 0;
        let mut top = COLUMNS_TOP;
        let left_width = COLUMNS_SPLIT - COLUMNS_LEFT - 8;
        // The XP Luna presentation is an actual two-column Start menu, not
        // a conventional section list. Keep frequent installed applications
        // at the top, the terminal in the central program area, and the real
        // All Programs action directly above the footer. Crucially these are
        // the SAME MenuTile bounds consumed by pointer, keyboard and AT.
        let luna_start = menu.palette.is_some()
            && sources.len() == 2
            && sources[0].kind == MenuContentKind::Actions
            && sources[1].kind == MenuContentKind::AppsList
            && programs
                .actions
                .iter()
                .map(String::as_str)
                .eq(["applications", "terminal"]);
        if luna_start {
            let preview = self.luna_preview_apps(sources[1].limit);
            let mut items = Vec::with_capacity(preview.len());
            for (row, action) in preview.into_iter().enumerate() {
                items.push(MenuTile {
                    action,
                    index,
                    x: COLUMNS_LEFT,
                    y: 58 + row as u32 * 30,
                    width: left_width,
                    height: 30,
                    grid: false,
                });
                index += 1;
            }
            result.push(MenuSection {
                title: &sources[1].title,
                x: COLUMNS_LEFT,
                kind: MenuContentKind::AppsList,
                top: 42,
                items,
            });
            let mut items = Vec::with_capacity(2);
            // Four genuine, recent/discovered applications now fill the
            // program pane, followed by a distinct Terminal row. All Programs
            // keeps its longstanding real footer-adjacent hit rectangle.
            for (action, y, h) in [("terminal", 191_u32, 30_u32), ("applications", 242, 28)] {
                items.push(MenuTile {
                    action,
                    index,
                    x: COLUMNS_LEFT,
                    y,
                    width: left_width,
                    height: h,
                    grid: false,
                });
                index += 1;
            }
            result.push(MenuSection {
                title: &sources[0].title,
                x: COLUMNS_LEFT,
                kind: MenuContentKind::Actions,
                top: 128,
                items,
            });
        } else {
            for source in sources {
                let actions: Vec<&str> = match source.kind {
                    MenuContentKind::Actions | MenuContentKind::Pinned => programs
                        .actions
                        .iter()
                        .map(String::as_str)
                        .take(source.limit)
                        .collect(),
                    MenuContentKind::Favorites => self
                        .pins
                        .iter()
                        .filter(|pin| menu.groups.iter().any(|group| group.actions.contains(pin)))
                        .map(String::as_str)
                        .take(source.limit)
                        .collect(),
                    MenuContentKind::AppsList
                    | MenuContentKind::AppsGrid
                    | MenuContentKind::Frequent => {
                        if menu.palette.is_some() {
                            self.luna_preview_apps(source.limit)
                        } else {
                            self.apps
                                .iter()
                                .map(|app| app.action.as_str())
                                .take(source.limit)
                                .collect()
                        }
                    }
                };
                let grid = source.kind == MenuContentKind::AppsGrid;
                let row_height = if grid {
                    CONTENT_GRID_HEIGHT
                } else {
                    CONTENT_LIST_HEIGHT
                };
                let mut items = Vec::with_capacity(actions.len());
                for (position, action) in actions.into_iter().enumerate() {
                    let col = if grid { position % 2 } else { 0 };
                    let row = if grid { position / 2 } else { position };
                    let tile_width = if grid { left_width / 2 } else { left_width };
                    items.push(MenuTile {
                        action,
                        index,
                        x: COLUMNS_LEFT + col as u32 * tile_width,
                        y: top + CONTENT_HEADER_HEIGHT + row as u32 * row_height,
                        width: tile_width,
                        height: row_height,
                        grid,
                    });
                    index += 1;
                }
                result.push(MenuSection {
                    title: &source.title,
                    x: COLUMNS_LEFT,
                    kind: source.kind,
                    top,
                    items,
                });
                let rows = if grid {
                    source.limit.div_ceil(2)
                } else {
                    source.limit
                };
                top += CONTENT_HEADER_HEIGHT + rows as u32 * row_height;
            }
        }

        let right_count = menu
            .groups
            .iter()
            .skip(1)
            .map(|group| group.actions.len())
            .sum::<usize>();
        let right_row_height = if menu.palette.is_some() && right_count > 8 {
            COLUMNS_RIGHT_XP_PARITY_ROW_HEIGHT
        } else if menu.palette.is_some() && right_count > 6 {
            COLUMNS_RIGHT_DENSE_ROW_HEIGHT
        } else if menu.palette.is_some() {
            COLUMNS_RIGHT_ROW_HEIGHT
        } else {
            CONTENT_LIST_HEIGHT
        };
        top = if menu.palette.is_some() {
            COLUMNS_RIGHT_TOP
        } else {
            COLUMNS_TOP
        };
        let right_width = WIDTH - COLUMNS_RIGHT - 8;
        for group in menu.groups.iter().skip(1) {
            let mut items = Vec::with_capacity(group.actions.len());
            for (row, action) in group.actions.iter().enumerate() {
                items.push(MenuTile {
                    action,
                    index,
                    x: COLUMNS_RIGHT,
                    y: top + CONTENT_HEADER_HEIGHT + row as u32 * right_row_height,
                    width: right_width,
                    height: right_row_height,
                    grid: false,
                });
                index += 1;
            }
            result.push(MenuSection {
                title: &group.title,
                x: COLUMNS_RIGHT,
                kind: MenuContentKind::Actions,
                top,
                items,
            });
            top += CONTENT_HEADER_HEIGHT + group.actions.len() as u32 * right_row_height;
        }
        Some(result)
    }

    /// Compose only validated sources. Reserving each section's declared
    /// capacity keeps the popup geometry stable when favorites change.
    pub fn composed_sections<'a>(&'a self, menu: &'a NativeMenu) -> Option<Vec<MenuSection<'a>>> {
        if self.view != View::Groups {
            return None;
        }
        if menu.presentation == MenuPresentation::Columns {
            return self.column_sections(menu);
        }
        let group = menu.groups.get(self.group)?;
        let composition = group.content.as_ref()?;
        let sidebar = menu.presentation == MenuPresentation::Sidebar;
        let left = if sidebar { SIDEBAR_WIDTH + 4 } else { 8 };
        let width = WIDTH - left - 8;
        let mut top = ACTION_TOP;
        let mut index = 0;
        let mut sections = Vec::with_capacity(composition.len());
        for source in composition {
            let actions: Vec<&str> = match source.kind {
                MenuContentKind::Actions | MenuContentKind::Pinned => group
                    .actions
                    .iter()
                    .map(String::as_str)
                    .take(source.limit)
                    .collect(),
                MenuContentKind::Favorites => self
                    .pins
                    .iter()
                    .filter(|pin| menu.groups.iter().any(|group| group.actions.contains(pin)))
                    .map(String::as_str)
                    .take(source.limit)
                    .collect(),
                MenuContentKind::AppsList
                | MenuContentKind::AppsGrid
                | MenuContentKind::Frequent => self
                    .apps
                    .iter()
                    .map(|app| app.action.as_str())
                    .take(source.limit)
                    .collect(),
            };
            let grid = source.kind == MenuContentKind::AppsGrid;
            let row_height = if grid {
                CONTENT_GRID_HEIGHT
            } else {
                CONTENT_LIST_HEIGHT
            };
            let mut items = Vec::with_capacity(actions.len());
            for (position, action) in actions.into_iter().enumerate() {
                let column = if grid { position % 2 } else { 0 };
                let row = if grid { position / 2 } else { position };
                let tile_width = if grid { width / 2 } else { width };
                items.push(MenuTile {
                    action,
                    index,
                    x: left + column as u32 * tile_width,
                    y: top + CONTENT_HEADER_HEIGHT + row as u32 * row_height,
                    width: tile_width,
                    height: row_height,
                    grid,
                });
                index += 1;
            }
            sections.push(MenuSection {
                title: &source.title,
                x: left,
                kind: source.kind,
                top,
                items,
            });
            let rows = if grid {
                source.limit.div_ceil(2)
            } else {
                source.limit
            };
            top += CONTENT_HEADER_HEIGHT + rows as u32 * row_height;
        }
        Some(sections)
    }

    pub fn first_action_row(&self) -> usize {
        self.first_action_row_for(VISIBLE_ACTIONS)
    }

    pub fn first_action_row_for(&self, rows: usize) -> usize {
        let rows = rows.clamp(1, VISIBLE_ACTIONS);
        // Keep the last real page visible even when refresh invalidates Enter.
        // Count matches without re-sorting the entire app catalog per repaint.
        let selected = if self.view == View::Programs {
            let query = self.search.trim();
            let count = if query.is_empty() {
                self.apps.len()
            } else {
                self.apps
                    .iter()
                    .filter(|app| app.match_score(query).is_some())
                    .count()
            };
            self.selected.min(count.saturating_sub(1))
        } else {
            self.selected
        };
        (selected / rows) * rows
    }

    /// A non-interactive counter for scrollable action lists. Fully composed
    /// recipe sections have fixed geometry and must not suggest paging.
    pub fn page_status(&self, menu: &NativeMenu, rows: usize) -> Option<(usize, usize, usize)> {
        if self.view == View::Groups
            && (menu.presentation == MenuPresentation::Columns
                || menu
                    .groups
                    .get(self.group)
                    .is_some_and(|group| group.content.is_some()))
        {
            return None;
        }
        let rows = rows.clamp(1, VISIBLE_ACTIONS);
        let total = self.actions(menu).len();
        if total <= rows {
            return None;
        }
        let first = self.first_action_row_for(rows).min(total - 1);
        Some((first + 1, (first + rows).min(total), total))
    }

    /// Semantic counterpart to the painted viewport counter. AT-SPI clients
    /// receive a changed label when the user pages with wheel or keyboard;
    /// empty Search/Saved views are explicit instead of silent blank menus.
    pub fn accessible_summary(&self, menu: &NativeMenu, rows: usize) -> String {
        let lang = self.language;
        let intro = match self.view {
            View::Groups => lang.tr("Menu").to_owned(),
            View::Programs if !self.search.is_empty() => {
                lang.trf("All Programs: {}", &[&self.search])
            }
            View::Programs => lang.tr("All Programs").to_owned(),
            View::Search if self.search.is_empty() => lang.tr("Find").to_owned(),
            View::Search => lang.trf("Find: {}", &[&self.search]),
            View::Saved => lang.tr("Saved actions").to_owned(),
        };
        let count = self.actions(menu).len();
        let noun = lang.tr(if self.view == View::Programs {
            "apps"
        } else {
            "actions"
        });
        let detail = if count == 0 {
            lang.tr(match self.view {
                View::Programs if !self.search.is_empty() => "No matching apps",
                View::Programs => "No installed apps",
                View::Search => "No matching actions",
                View::Saved => "No saved actions",
                View::Groups => "No available actions",
            })
            .to_owned()
        } else if let Some((first, last, total)) = self.page_status(menu, rows) {
            lang.trf(
                "Showing {noun} {first} through {last} of {total}",
                &[&noun, &first, &last, &total],
            )
        } else {
            lang.trf(
                "{count} available {}",
                &[
                    &count,
                    &if count == 1 {
                        lang.tr(if self.view == View::Programs {
                            "app"
                        } else {
                            "action"
                        })
                    } else {
                        noun
                    },
                ],
            )
        };
        let help = lang.tr(match self.view {
            View::Programs => "Type to filter installed apps; Backspace edits; Enter opens the selected application; Escape returns to the menu",
            View::Search => "Searches programs, menu actions and recent documents, not file contents or the whole disk. Type to refine, Backspace deletes; F2 or right click saves an action",
            View::Groups => "Type to search; F2 or right click pins actions; F3 opens Saved",
            View::Saved => "F2 or right click removes saved actions; F3 returns to menu",
        });
        let status = self.notice.map_or_else(String::new, |notice| {
            lang.trf(" Status: {}.", &[&lang.tr(notice)])
        });
        format!("{intro}. {detail}. {help}{status}")
    }

    pub fn start_search(&mut self) {
        self.start = StartFlyout::default();
        self.view = View::Search;
        self.clear_search();
    }

    /// A genuine in-menu installed-app browser for Luna columns. The index is
    /// discovered on menu open; selections launch through the existing Gio
    /// desktop-entry path and never interpret desktop Exec strings here.
    pub fn show_programs(&mut self) {
        self.view = View::Programs;
        self.clear_search();
    }

    /// A visible mouse/AT equivalent of the existing slash/Backspace/Escape
    /// shortcuts: enter search, clear a query, then return to the groups.
    pub fn search_button(&mut self) {
        if self.view == View::Programs {
            if self.search.is_empty() {
                self.back();
            } else {
                self.clear_search();
            }
        } else if self.view != View::Search {
            self.start_search();
        } else if !self.search.is_empty() {
            self.clear_search();
        } else {
            self.back();
        }
    }

    fn clear_search(&mut self) {
        self.search.clear();
        self.preedit = None;
        self.query_changed();
    }

    fn query_changed(&mut self) {
        self.start.apps_focused = false;
        self.selected = 0;
        self.notice = None;
        self.wheel_remainder = 0.0;
    }

    pub fn search_button_label(&self) -> &'static str {
        if self.view == View::Programs && !self.search.is_empty() {
            "Clear"
        } else if self.view == View::Programs {
            "Back"
        } else if self.view != View::Search {
            "Find"
        } else if self.search.is_empty() {
            "Back"
        } else {
            "Clear"
        }
    }

    pub fn saved_button_label(&self) -> &'static str {
        if self.view == View::Saved {
            "Back"
        } else {
            "Saved"
        }
    }

    /// Accept a complete UTF-8 keyboard event atomically, including several
    /// scalars from a compose key or IME. The query is data only, never an
    /// executable action; control and BiDi override/isolate controls are
    /// rejected before rendering. Bounds apply to the final string.
    pub fn search_input(&mut self, text: &str) -> bool {
        if text.is_empty() || !query_append_fits(&self.search, text) {
            return false;
        }
        if !matches!(self.view, View::Search | View::Programs) {
            self.start_search();
        }
        self.search.push_str(text);
        self.preedit = None;
        self.query_changed();
        true
    }

    pub(crate) fn apply_ime(&mut self, pending: &Pending) -> bool {
        if !self.visible
            || !matches!(self.view, View::Search | View::Programs)
            || pending.invalid_commit
            || (pending.preedit.is_none() && pending.commit.is_none() && pending.delete.is_none())
        {
            return false;
        }
        let (before, after) = pending.delete.unwrap_or_default();
        let Some(end) = self.search.len().checked_sub(before as usize) else {
            return false;
        };
        if after != 0
            || (before != 0
                && !self
                    .search
                    .grapheme_indices(true)
                    .any(|(start, _)| start == end))
        {
            return false;
        }
        let prefix = &self.search[..end];
        let commit = pending.commit.as_deref().unwrap_or_default();
        if !query_append_fits(prefix, commit) {
            return false;
        }
        let mut query = String::from(prefix);
        query.push_str(commit);
        let preedit = match &pending.preedit {
            Some(Ok(preedit)) if query_append_fits(&query, &preedit.text) => {
                (!preedit.text.is_empty()).then(|| preedit.clone())
            }
            Some(_) => return false,
            None => None,
        };
        if query != self.search {
            self.search = query;
            self.query_changed();
        }
        self.preedit = preedit;
        true
    }

    pub(crate) fn displayed_query(&self) -> Cow<'_, str> {
        self.preedit.as_ref().map_or_else(
            || Cow::Borrowed(self.search.as_str()),
            |preedit| Cow::Owned(format!("{}{}", self.search, preedit.text)),
        )
    }

    /// Route one compositor keyboard text event into the search field.
    /// Ctrl/Alt shortcuts are commands, not text input, even when a keyboard
    /// layout supplies printable UTF-8 alongside the modifier. The unmodified
    /// slash key opens Search only from a non-editing view; inside Search or
    /// All Programs it is ordinary query text and must not erase the query.
    pub fn keyboard_text(&mut self, text: &str, ctrl: bool, alt: bool) -> bool {
        if ctrl || alt {
            return false;
        }
        if text == "/" && !matches!(self.view, View::Search | View::Programs) {
            self.start_search();
            return true;
        }
        self.search_input(text)
    }

    /// The native Search and All Programs editors have an append-only caret.
    /// Publish the same extended-grapheme index to AT-SPI as the editor uses
    /// for backspace; Unicode scalars, bytes and ZWJ emoji are not caret steps.
    pub fn search_caret(&self) -> usize {
        let Some(preedit) = self.preedit.as_ref() else {
            return self.search.graphemes(true).count();
        };
        self.query_grapheme(self.search.len() + preedit.cursor.unwrap_or(preedit.text.len()))
    }

    pub(crate) fn search_anchor(&self) -> Option<usize> {
        let preedit = self.preedit.as_ref()?;
        let anchor = self.query_grapheme(self.search.len() + preedit.anchor?);
        let caret = self.search_caret();
        (anchor != caret).then_some(anchor)
    }

    fn query_grapheme(&self, cursor: usize) -> usize {
        self.displayed_query()
            .grapheme_indices(true)
            .take_while(|(start, _)| *start < cursor)
            .count()
    }

    /// Delete exactly one UAX #29 cluster, never one Unicode scalar. Search
    /// strings can contain accents, emoji ZWJ, regional flags and modifiers.
    pub fn backspace(&mut self) -> bool {
        if !matches!(self.view, View::Search | View::Programs) {
            return false;
        }
        let Some((start, _)) = self.search.grapheme_indices(true).next_back() else {
            return false;
        };
        self.search.truncate(start);
        self.preedit = None;
        self.query_changed();
        true
    }

    pub fn show_saved(&mut self) {
        self.start = StartFlyout::default();
        self.view = if self.view == View::Saved {
            View::Groups
        } else {
            View::Saved
        };
        self.clear_search();
    }

    pub fn back(&mut self) -> bool {
        if self.view == View::Groups {
            return false;
        }
        self.view = View::Groups;
        self.start = StartFlyout::default();
        self.clear_search();
        true
    }

    /// Pin one discovered installed app (`desktop:<id>`) without involving a
    /// menu selection: a `.desktop` file dropped on the Start button. Same
    /// rules and limits as `toggle_pin`, but it only ever adds.
    pub fn pin_installed_app(&mut self, menu: &NativeMenu, action: &str) -> PinOutcome {
        let Some(start) = menu.start.as_ref() else {
            return PinOutcome::Unsupported;
        };
        if !action.starts_with("desktop:") || !self.apps.iter().any(|app| app.action == action) {
            return PinOutcome::NotInstalled;
        }
        if self.pins.iter().any(|item| item == action) {
            return PinOutcome::AlreadyPinned;
        }
        if self.pins.len() >= MAX_PINS || start.pinned.len() + self.pins.len() >= start.pinned_limit
        {
            return PinOutcome::Full;
        }
        self.pins.push(action.to_owned());
        PinOutcome::Pinned
    }

    pub fn toggle_pin(&mut self, menu: &NativeMenu) -> bool {
        let Some(action) = self.current_action(menu).map(str::to_owned) else {
            return false;
        };
        // Recipe actions stay pinnable in classic menus. The XP Start menu
        // pins installed apps (`desktop:<id>`); fixed recipe pins are not
        // user-removable and are never duplicated into the saved list.
        let installed = menu.start.is_some()
            && action.starts_with("desktop:")
            && self.apps.iter().any(|app| app.action == action);
        let recipe_action = menu.start.is_none()
            && menu
                .groups
                .iter()
                .any(|group| group.actions.contains(&action));
        if !installed && !recipe_action {
            return false;
        }
        if let Some(index) = self.pins.iter().position(|item| *item == action) {
            self.pins.remove(index);
        } else if self.pins.len() < MAX_PINS
            && menu
                .start
                .as_ref()
                .is_none_or(|start| start.pinned.len() + self.pins.len() < start.pinned_limit)
        {
            self.pins.push(action);
        } else {
            return false;
        }
        self.selected = self
            .selected
            .min(self.actions(menu).len().saturating_sub(1));
        true
    }

    pub fn select_by(&mut self, menu: &NativeMenu, delta: isize) {
        self.reveal_selection();
        if delta == 0 {
            return;
        }
        let count = self.actions(menu).len();
        if count == 0 {
            self.selected = 0;
            return;
        }
        let start = if self.selected < count {
            self.selected
        } else if delta < 0 {
            0
        } else {
            count - 1
        };
        // Modular arithmetic avoids signed overflow even for extreme deltas.
        let step = delta.rem_euclid(count as isize) as usize;
        self.selected = (start + step) % count;
        self.clear_removed_app_notice();
    }

    fn clear_removed_app_notice(&mut self) {
        if self.notice == Some(APP_REMOVED_NOTICE) {
            self.notice = None;
        }
    }

    /// Home/End jump to the real first/last action in the current group,
    /// saved view or search results; no invisible recipe actions are invented.
    pub fn select_edge(&mut self, menu: &NativeMenu, last: bool) {
        self.reveal_selection();
        let count = self.actions(menu).len();
        self.selected = if last { count.saturating_sub(1) } else { 0 };
        if count > 0 {
            self.clear_removed_app_notice();
        }
    }

    /// PageUp/PageDown advance the visible viewport without wrapping around
    /// a long search result. Arrow keys retain their existing cyclic behavior.
    pub fn page_by(&mut self, menu: &NativeMenu, delta: isize) {
        let count = self.actions(menu).len();
        if count == 0 {
            self.selected = 0;
            return;
        }
        if delta == 0 {
            return;
        }
        self.selected = self.selected.saturating_add_signed(delta).min(count - 1);
        self.clear_removed_app_notice();
    }

    /// A wheel notch advances one *visible page*. Continuous touchpad deltas
    /// accumulate until a page threshold; zero/stop/horizontal-only events do
    /// nothing. Bounded movement cannot run beyond the last real action.
    pub fn scroll_pages(
        &mut self,
        menu: &NativeMenu,
        discrete: i32,
        pixels: f64,
        visible_rows: usize,
    ) -> bool {
        let rows = visible_rows.clamp(1, VISIBLE_ACTIONS);
        // Composed groups have an already fully visible fixed geometry; there
        // is no viewport to move. Search/saved lists do use a paged viewport.
        if (self.view == View::Groups && self.composed_sections(menu).is_some())
            || self.actions(menu).len() <= rows
        {
            self.wheel_remainder = 0.0;
            return false;
        }
        let pages = if discrete != 0 {
            self.wheel_remainder = 0.0;
            discrete.clamp(-3, 3)
        } else {
            if !pixels.is_finite() {
                return false;
            }
            self.wheel_remainder = (self.wheel_remainder + pixels)
                .clamp(-3.0 * WHEEL_PAGE_PIXELS, 3.0 * WHEEL_PAGE_PIXELS);
            let pages = (self.wheel_remainder / WHEEL_PAGE_PIXELS).trunc() as i32;
            self.wheel_remainder -= f64::from(pages) * WHEEL_PAGE_PIXELS;
            pages
        };
        if pages == 0 {
            return false;
        }
        let previous = self.selected;
        self.page_by(menu, pages as isize * rows as isize);
        self.selected != previous
    }

    pub fn current_action<'a>(&'a self, menu: &'a NativeMenu) -> Option<&'a str> {
        self.actions(menu).get(self.selected).copied()
    }

    pub fn hit(&self, menu: &NativeMenu, x: f64, y: f64) -> Option<Hit> {
        if menu.start.is_some() && (self.view == View::Groups || self.start.programs) {
            return self.start_hit(menu, x, y);
        }
        if !self.visible
            || !x.is_finite()
            || !y.is_finite()
            || x < 0.0
            || x >= f64::from(WIDTH)
            || y < 0.0
            || y >= f64::from(HEIGHT)
        {
            return None;
        }
        // LX4: XP's Start has no Find/Saved header; typing and F3 remain.
        if let Some(hit) = header_hit(x, y, (WIDTH, HEIGHT)).filter(|_| menu.start.is_none()) {
            return Some(hit);
        }
        if menu.presentation == MenuPresentation::Columns
            && menu.palette.is_some()
            && y >= f64::from(LUNA_FOOTER_Y)
        {
            return luna_footer_hit(menu, x, y);
        }
        match menu.presentation {
            MenuPresentation::Tabs
                if (f64::from(TAB_TOP)..f64::from(TAB_TOP + TAB_HEIGHT)).contains(&y) =>
            {
                let index = (x as usize * menu.groups.len()) / WIDTH as usize;
                return (index < menu.groups.len()).then_some(Hit::Group(index));
            }
            MenuPresentation::Sidebar
                if x < f64::from(SIDEBAR_WIDTH)
                    && (f64::from(TAB_TOP)
                        ..f64::from(TAB_TOP + menu.groups.len() as u32 * SIDEBAR_ROW_HEIGHT))
                        .contains(&y) =>
            {
                return Some(Hit::Group(
                    (y as u32 - TAB_TOP) as usize / SIDEBAR_ROW_HEIGHT as usize,
                ));
            }
            _ => {}
        }
        if let Some(sections) = self.composed_sections(menu) {
            return sections
                .iter()
                .flat_map(|section| section.items.iter())
                .find(|tile| {
                    x >= f64::from(tile.x)
                        && x < f64::from(tile.x + tile.width)
                        && y >= f64::from(tile.y)
                        && y < f64::from(tile.y + tile.height)
                })
                .map(|tile| Hit::Action(tile.index))
                .or_else(|| (y >= f64::from(HEIGHT - 28)).then_some(Hit::Close));
        }
        if (f64::from(ACTION_TOP)..f64::from(ACTION_TOP + VISIBLE_ACTIONS as u32 * ACTION_HEIGHT))
            .contains(&y)
        {
            if menu.presentation == MenuPresentation::Sidebar && x < f64::from(SIDEBAR_WIDTH) {
                return None;
            }
            let index =
                self.first_action_row() + ((y as u32 - ACTION_TOP) / ACTION_HEIGHT) as usize;
            return self.actions(menu).get(index).map(|_| Hit::Action(index));
        }
        (y >= f64::from(HEIGHT - 28)).then_some(Hit::Close)
    }

    /// Compact rendering flattens optional recipe sections into a readable,
    /// paged action list. Both pointer hits and painting use this viewport.
    pub fn compact_hit(&self, menu: &NativeMenu, x: f64, y: f64, size: (u32, u32)) -> Option<Hit> {
        if !self.visible
            || !compact_layout(size)
            || !x.is_finite()
            || !y.is_finite()
            || x < 0.0
            || y < 0.0
            || x >= f64::from(size.0)
            || y >= f64::from(size.1)
        {
            return None;
        }
        if let Some(hit) = header_hit(x, y, size) {
            return Some(hit);
        }
        if (f64::from(COMPACT_TABS_TOP)..f64::from(COMPACT_TABS_TOP + COMPACT_TABS_HEIGHT))
            .contains(&y)
            && !menu.groups.is_empty()
        {
            let index = x as usize * menu.groups.len() / size.0 as usize;
            return (index < menu.groups.len()).then_some(Hit::Group(index));
        }
        let rows = compact_visible_actions(size);
        if (f64::from(COMPACT_ACTION_TOP)
            ..f64::from(COMPACT_ACTION_TOP + rows as u32 * COMPACT_ACTION_HEIGHT))
            .contains(&y)
        {
            let index = self.first_action_row_for(rows)
                + (y as u32 - COMPACT_ACTION_TOP) as usize / COMPACT_ACTION_HEIGHT as usize;
            return self.actions(menu).get(index).map(|_| Hit::Action(index));
        }
        (y >= f64::from(size.1 - COMPACT_FOOTER_HEIGHT)).then_some(Hit::Close)
    }
}

// ---------------------------------------------------------------------------
// LX4: XP Start cascades (All Programs ▸ category ▸ program, My Recent
// Documents ▸). Geometry is in the same logical units as the 320×304 base
// menu (the painter renders it at output resolution, not as a bitmap); a
// cascade may extend the logical surface to the right. One geometry drives
// painting, pointer hits, keyboard order and AT-SPI.
// ---------------------------------------------------------------------------

pub const FLYOUT_WIDTH: u32 = 150;
/// Most recent-document hits Start Search adds below the program hits.
const SEARCH_DOCUMENT_LIMIT: usize = 6;
pub const FLYOUT_ROW: u32 = 20;
pub const FLYOUT_PAD: u32 = 3;
pub const FLYOUT_MAX_ROWS: usize = 14;
const BACKEND_REFRESH_INTERVAL: Duration = Duration::from_secs(30);

/// Cascade state for the schema-v13 Start menu. XP structure (P1-2): only
/// All Programs and My Recent Documents cascade; every other entry is a
/// direct action or link.
#[derive(Debug, Clone, Default)]
pub struct StartFlyout {
    /// All Programs is open (only together with `View::Programs`).
    pub programs: bool,
    /// Row in the category column. It is highlighted, and its programs are
    /// shown, only while `category_active` (hover, click or key): All
    /// Programs never opens a category by itself when the pointer opens it.
    pub category_row: usize,
    pub category_active: bool,
    /// Keyboard focus is in the program column (else the category column).
    pub apps_focused: bool,
    /// My Recent Documents is open (Groups view).
    pub recent: bool,
    pub recent_row: usize,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FlyoutRow<'a> {
    Category(Category, usize),
    App(&'a str),
    Document(&'a Document),
    /// Honest empty/unavailable state; never a hit target.
    Note(&'static str),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FlyoutKind {
    Categories,
    Programs,
    Recent,
}

#[derive(Debug, Clone)]
pub struct FlyoutColumn<'a> {
    pub kind: FlyoutKind,
    pub x: u32,
    pub y: u32,
    pub width: u32,
    /// Visible rows only (`first..first + rows.len()` of `total`).
    pub rows: Vec<FlyoutRow<'a>>,
    pub first: usize,
    pub total: usize,
    pub selected: Option<usize>,
    pub focused: bool,
}

impl FlyoutColumn<'_> {
    pub fn height(&self) -> u32 {
        self.rows.len().max(1) as u32 * FLYOUT_ROW + 2 * FLYOUT_PAD
    }

    pub fn row_rect(&self, visible: usize) -> (u32, u32, u32, u32) {
        (
            self.x + FLYOUT_PAD,
            self.y + FLYOUT_PAD + visible as u32 * FLYOUT_ROW,
            self.width - 2 * FLYOUT_PAD,
            FLYOUT_ROW,
        )
    }
}

/// Keys the Start cascade consumes before generic menu navigation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StartKey {
    Up,
    Down,
    Left,
    Right,
    Activate,
    Escape,
    /// Tab and Shift+Tab: between the Start menu's columns.
    Tab,
    Home,
    End,
    PageUp,
    PageDown,
}

impl StartKey {
    fn is_jump(self) -> bool {
        matches!(self, Self::Home | Self::End | Self::PageUp | Self::PageDown)
    }

    /// Target row of a jump in a column of `count` rows from `row`.
    fn jump(self, row: usize, count: usize) -> usize {
        let last = count.saturating_sub(1);
        match self {
            Self::Home => 0,
            Self::End => last,
            Self::PageUp => row.saturating_sub(FLYOUT_MAX_ROWS),
            Self::PageDown => (row + FLYOUT_MAX_ROWS).min(last),
            _ => row,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StartOutcome {
    Redraw,
    /// Launch this discovered desktop application.
    Launch(String),
    /// `gio open` this recent document URI.
    Open(String),
}

/// Keep `selected` visible in a column of `total` rows.
fn window(total: usize, selected: Option<usize>) -> (usize, usize) {
    let rows = total.min(FLYOUT_MAX_ROWS);
    let first = selected
        .filter(|selected| *selected < total)
        .map_or(0, |selected| {
            selected.saturating_sub(rows.saturating_sub(1))
        });
    (first, rows)
}

/// The logical surface needed for `menu` + open cascades and its scale.
pub fn start_surface_size(
    base: (u32, u32),
    logical_width: u32,
    available_width: u32,
) -> (u32, u32) {
    let scale = f64::from(base.1.max(1)) / f64::from(HEIGHT);
    let wanted = (f64::from(logical_width) * scale).round() as u32;
    (wanted.min(available_width.max(base.0)).max(base.0), base.1)
}

/// Inverse transform for the native Start surface: uniform scale from the
/// surface height, so a wider (cascade) surface keeps the base mapping.
pub fn start_input_coords(position: (f64, f64), size: (u32, u32)) -> (f64, f64) {
    let scale = f64::from(HEIGHT) / f64::from(size.1.max(1));
    (position.0 * scale, position.1 * scale)
}

impl MenuState {
    /// Probe the helper table for the terminal and the external launcher so a
    /// missing program greys its menu entry with a reason instead of failing
    /// silently. The Luna Start menu opens its own All Programs page and never
    /// needs the external launcher. Runs on menu open, never per frame.
    pub fn refresh_helper_gaps(&mut self, menu: &NativeMenu) {
        let builtin_programs = menu.start.is_some()
            || (menu.presentation == MenuPresentation::Columns && menu.palette.is_some());
        self.helper_gaps = [
            crate::helpers::resolve("terminal")
                .is_err()
                .then_some("No terminal installed"),
            (!builtin_programs && crate::helpers::resolve("launcher").is_err())
                .then_some("No application launcher installed"),
        ];
    }

    /// LX4 Start backends: default handlers, printers. Refreshed on open at
    /// most every 30 s, never per keypress or frame.
    pub fn refresh_start_backends(&mut self, menu: &NativeMenu) {
        if menu.start.is_none() {
            return;
        }
        if self
            .last_backend_refresh
            .is_some_and(|last| last.elapsed() < BACKEND_REFRESH_INTERVAL)
        {
            return;
        }
        self.last_backend_refresh = Some(Instant::now());
        self.refresh_search_documents();
        let lists = start_backends::mimeapps_lists();
        let installed = |id: &str| self.apps.iter().any(|app| app.action == id);
        self.defaults = [
            start_backends::default_handler(&lists, "x-scheme-handler/http", installed).or_else(
                || start_backends::default_handler(&lists, "x-scheme-handler/https", installed),
            ),
            start_backends::default_handler(&lists, "x-scheme-handler/mailto", installed),
        ];
        // The Settings flyout always lists Printers and Faxes: probe CUPS so
        // it is enabled or honestly disabled even without a printers tile.
        let tool = start_backends::PRINTER_TOOLS
            .iter()
            .any(|id| self.apps.iter().any(|app| app.action == *id));
        self.printers = start_backends::probe_printers(tool);
        // My Pictures / My Music are real folder links now (no flyout): an
        // absent folder is stated, never silently replaced by $HOME.
        self.places = [
            (!crate::luna_places::available("pictures")).then_some("No Pictures folder"),
            (!crate::luna_places::available("music")).then_some("No Music folder"),
        ];
    }

    /// Test seam: which media folders exist.
    #[cfg(test)]
    pub fn set_places(&mut self, present: [bool; 2]) {
        self.places = [
            (!present[0]).then_some("No Pictures folder"),
            (!present[1]).then_some("No Music folder"),
        ];
    }

    /// Test/injection seam for the resolved default handlers and printers.
    #[cfg(test)]
    pub fn set_start_backends(&mut self, defaults: [Option<String>; 2], printers: Printers) {
        self.defaults = defaults;
        self.printers = printers;
        self.last_backend_refresh = Some(Instant::now());
    }

    pub fn printers(&self) -> Printers {
        self.printers
    }

    /// The printer settings desktop entry, only when printers are available.
    pub fn printer_tool(&self) -> Option<&str> {
        (self.printers == Printers::Available)
            .then(|| {
                start_backends::PRINTER_TOOLS
                    .iter()
                    .find(|id| self.apps.iter().any(|app| app.action == **id))
                    .copied()
            })
            .flatten()
    }

    /// Why a v13 Start entry is disabled, for the menu notice and AT-SPI.
    pub fn unavailable_reason(&self, action: &str) -> Option<&'static str> {
        match action {
            "internet" if self.default_app(action).is_none() => Some("No web browser installed"),
            "email" if self.default_app(action).is_none() => Some("No e-mail app installed"),
            "printers" if self.printers != Printers::Available => Some(self.printers.reason()),
            "terminal" => self.helper_gaps[0],
            "applications" => self.helper_gaps[1],
            "pictures" => self.places[0],
            "music" => self.places[1],
            _ => None,
        }
    }

    pub fn set_start_viewport(&mut self, logical_width: u32) {
        self.start_viewport = logical_width.max(WIDTH);
    }

    pub fn flyout(&self) -> &StartFlyout {
        &self.start
    }

    /// Categories that actually contain an installed program, in XP order.
    pub fn program_categories(&self) -> Vec<(Category, usize)> {
        Category::ALL
            .into_iter()
            .filter_map(|category| {
                let count = self
                    .apps
                    .iter()
                    .filter(|app| app.category == category)
                    .count();
                (count > 0).then_some((category, count))
            })
            .collect()
    }

    fn open_category(&self) -> Option<Category> {
        if !self.start.category_active {
            return None;
        }
        self.program_categories()
            .get(self.start.category_row)
            .map(|(category, _)| *category)
    }

    fn category_apps(&self, category: Category) -> Vec<&str> {
        let mut apps: Vec<&App> = self
            .apps
            .iter()
            .filter(|app| app.category == category)
            .collect();
        apps.sort_by_cached_key(|app| app.name.to_lowercase());
        apps.into_iter().map(|app| app.action.as_str()).collect()
    }

    /// All Programs ▸ for the v13 Start menu: a real cascade; typing still
    /// filters (same editable `View::Programs`, IME and AT-SPI text input).
    pub fn show_programs_cascade(&mut self) {
        self.show_programs_cascade_pointer();
        self.start.category_active = true;
    }

    /// Pointer opening of All Programs: the category column only; no row is
    /// highlighted and no category is open until the pointer reaches one.
    pub fn show_programs_cascade_pointer(&mut self) {
        self.show_programs();
        self.start = StartFlyout {
            programs: true,
            ..StartFlyout::default()
        };
    }

    /// My Recent Documents ▸: read the bounded xbel when opening.
    pub fn show_recent(&mut self) {
        self.show_recent_from(recent_documents::load());
    }

    pub fn show_recent_from(&mut self, recent: Recent) {
        self.recent = recent;
        self.start = StartFlyout {
            recent: true,
            ..StartFlyout::default()
        };
    }

    /// Reload the bounded XDG recent list used by Search (and nothing else).
    pub fn refresh_search_documents(&mut self) {
        if !self.start.recent {
            self.recent = recent_documents::load();
        }
    }

    /// Test seam: the recent list Search consults.
    #[cfg(test)]
    pub fn set_search_documents(&mut self, recent: Recent) {
        self.recent = recent;
    }

    /// What the Start "Search" entry covers, in the session language.
    pub fn search_scope(&self) -> [&'static str; 2] {
        [
            self.ui(
                "Searches programs, menu actions and recent documents.",
                "Durchsucht Programme, Men\u{fc}eintr\u{e4}ge und zuletzt verwendete Dokumente.",
            ),
            self.ui(
                "Not file contents or the whole disk.",
                "Nicht Dateiinhalte und nicht die ganze Festplatte.",
            ),
        ]
    }

    /// The pointer is over a cascade anchor (`Some`) or anywhere else
    /// (`None`). Starts, keeps or cancels the open delay; never restarts it
    /// for repeated motion on the same anchor. Returns whether state changed.
    pub fn hover_cascade_anchor(&mut self, anchor: Option<Cascade>, now: Instant) -> bool {
        let open = |state: &Self, cascade| match cascade {
            Cascade::Programs => state.start.programs && state.view == View::Programs,
            Cascade::Recent => state.start.recent,
        };
        let target = anchor.filter(|cascade| !open(self, *cascade));
        match (target, self.hover_pending) {
            (None, None) => false,
            (None, Some(_)) => {
                self.hover_pending = None;
                true
            }
            (Some(cascade), Some((pending, _))) if cascade == pending => false,
            (Some(cascade), _) => {
                self.hover_pending = Some((cascade, now + CASCADE_OPEN_DELAY));
                true
            }
        }
    }

    /// When the main loop must wake to open a hovered cascade.
    pub fn hover_deadline(&self) -> Option<Instant> {
        self.hover_pending.map(|(_, due)| due)
    }

    /// The cascade whose delay has elapsed, if any (consumed).
    pub fn take_hover_due(&mut self, now: Instant) -> Option<Cascade> {
        match self.hover_pending {
            Some((cascade, due)) if now >= due && self.visible => {
                self.hover_pending = None;
                // A click, key or AT-SPI action may have opened this cascade
                // since the hover began. Opening it again would reset the
                // editable All Programs filter and erase committed IME text.
                let open = match cascade {
                    Cascade::Programs => self.start.programs && self.view == View::Programs,
                    Cascade::Recent => self.start.recent,
                };
                (!open).then_some(cascade)
            }
            _ => None,
        }
    }

    pub fn close_flyouts(&mut self) {
        self.start = StartFlyout::default();
    }

    pub fn cascade_open(&self) -> bool {
        self.start.programs && self.view == View::Programs || self.start.recent
    }

    /// The base tiles of the v13 Start menu, whatever the current view.
    pub fn start_tiles<'a>(&'a self, menu: &'a NativeMenu) -> Vec<MenuTile<'a>> {
        menu.start
            .as_ref()
            .map(|start| {
                self.start_sections(menu, start)
                    .into_iter()
                    .flat_map(|section| section.items)
                    .collect()
            })
            .unwrap_or_default()
    }

    /// Open cascade columns, laid out against the granted logical viewport.
    pub fn flyout_columns<'a>(&'a self, menu: &'a NativeMenu) -> Vec<FlyoutColumn<'a>> {
        // 0 = not yet granted by the compositor: unconstrained geometry.
        let viewport = match self.start_viewport {
            0 => u32::MAX,
            width => width,
        };
        self.flyout_columns_in(menu, viewport)
    }

    fn flyout_columns_in<'a>(
        &'a self,
        menu: &'a NativeMenu,
        viewport: u32,
    ) -> Vec<FlyoutColumn<'a>> {
        if menu.start.is_none() {
            return Vec::new();
        }
        let mut columns = Vec::new();
        let tiles = self.start_tiles(menu);
        let tile_y = |action: &str| {
            tiles
                .iter()
                .find(|tile| tile.action == action)
                .map(|tile| (tile.y, tile.y + tile.height))
        };
        if self.start.programs && self.view == View::Programs {
            let (_, anchor_bottom) = tile_y("applications").unwrap_or((0, START_ALL_PROGRAMS_Y));
            if self.search.trim().is_empty() {
                let categories = self.program_categories();
                let selected = (!categories.is_empty() && self.start.category_active)
                    .then_some(self.start.category_row.min(categories.len() - 1));
                let (first, rows) = window(
                    categories.len(),
                    selected.or(self.start.category_active.then_some(0)),
                );
                let mut column = FlyoutColumn {
                    kind: FlyoutKind::Categories,
                    x: COLUMNS_SPLIT,
                    y: 0,
                    width: FLYOUT_WIDTH,
                    rows: if categories.is_empty() {
                        vec![FlyoutRow::Note("No installed programs")]
                    } else {
                        categories[first..first + rows]
                            .iter()
                            .map(|(category, count)| FlyoutRow::Category(*category, *count))
                            .collect()
                    },
                    first,
                    total: categories.len(),
                    selected,
                    focused: !self.start.apps_focused,
                };
                column.y = anchor_bottom.saturating_sub(column.height());
                let category_y = selected.map_or(column.y, |row| {
                    column.y + FLYOUT_PAD + (row - first) as u32 * FLYOUT_ROW - FLYOUT_PAD
                });
                let right = column.x + column.width;
                columns.push(column);
                if let Some(category) = self.open_category() {
                    let apps = self.category_apps(category);
                    let selected = self.start.apps_focused.then_some(self.selected);
                    let (first, rows) = window(apps.len(), selected);
                    let mut column = FlyoutColumn {
                        kind: FlyoutKind::Programs,
                        x: right,
                        y: category_y,
                        width: FLYOUT_WIDTH,
                        rows: apps[first..first + rows]
                            .iter()
                            .map(|action| FlyoutRow::App(action))
                            .collect(),
                        first,
                        total: apps.len(),
                        selected,
                        focused: self.start.apps_focused,
                    };
                    column.y = column.y.min(HEIGHT.saturating_sub(column.height()));
                    columns.push(column);
                }
            } else {
                let apps = self.program_actions();
                let selected = (!apps.is_empty()).then_some(self.selected);
                let (first, rows) = window(apps.len(), selected);
                let mut column = FlyoutColumn {
                    kind: FlyoutKind::Programs,
                    x: COLUMNS_SPLIT,
                    y: 0,
                    width: FLYOUT_WIDTH,
                    rows: if apps.is_empty() {
                        vec![FlyoutRow::Note("No matching programs")]
                    } else {
                        apps[first..first + rows]
                            .iter()
                            .map(|action| FlyoutRow::App(action))
                            .collect()
                    },
                    first,
                    total: apps.len(),
                    selected,
                    focused: true,
                };
                column.y = anchor_bottom.saturating_sub(column.height());
                columns.push(column);
            }
        } else if self.start.recent && self.view == View::Groups {
            let (top, _) = tile_y("recent-documents").unwrap_or((START_RIGHT_TOP, 0));
            columns.push(self.recent_column(WIDTH, top.saturating_sub(FLYOUT_PAD)));
        }
        // Shift left (over the menu) when the output cannot grant the width.
        let right = columns.iter().map(|c| c.x + c.width).max().unwrap_or(0);
        let overflow = right.saturating_sub(viewport.max(WIDTH));
        for column in &mut columns {
            column.x = column.x.saturating_sub(overflow);
        }
        columns
    }

    /// The My Recent Documents column at `(x, y)`, kept inside the surface.
    fn recent_column(&self, x: u32, y: u32) -> FlyoutColumn<'_> {
        let (rows, total, first, selected) = match &self.recent {
            Recent::Items(items) => {
                let selected = self.start.recent_row.min(items.len().saturating_sub(1));
                let (first, rows) = window(items.len(), Some(selected));
                (
                    items[first..first + rows]
                        .iter()
                        .map(FlyoutRow::Document)
                        .collect(),
                    items.len(),
                    first,
                    Some(selected),
                )
            }
            Recent::Unavailable(reason) => (vec![FlyoutRow::Note(reason)], 0, 0, None),
            Recent::NotLoaded => (vec![FlyoutRow::Note("No recent documents")], 0, 0, None),
        };
        let mut column = FlyoutColumn {
            kind: FlyoutKind::Recent,
            x,
            y,
            width: FLYOUT_WIDTH,
            rows,
            first,
            total,
            selected,
            focused: true,
        };
        column.y = column.y.min(HEIGHT.saturating_sub(column.height()));
        column
    }

    /// Logical width the open cascades need (at least the base menu width).
    pub fn start_logical_width(&self, menu: &NativeMenu) -> u32 {
        self.flyout_columns_in(menu, u32::MAX)
            .iter()
            .map(|column| column.x + column.width)
            .max()
            .unwrap_or(0)
            .max(WIDTH)
    }

    /// Pointer hits on the native Start menu (logical coordinates).
    pub fn start_hit(&self, menu: &NativeMenu, x: f64, y: f64) -> Option<Hit> {
        if !self.visible || !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
            return None;
        }
        let viewport = match self.start_viewport {
            0 => self.start_logical_width(menu),
            width => width,
        };
        if y >= f64::from(HEIGHT) || x >= f64::from(viewport) {
            return None;
        }
        for (column_index, column) in self.flyout_columns(menu).iter().enumerate() {
            let inside = x >= f64::from(column.x)
                && x < f64::from(column.x + column.width)
                && y >= f64::from(column.y)
                && y < f64::from(column.y + column.height());
            if !inside {
                continue;
            }
            for (visible, row) in column.rows.iter().enumerate() {
                let (rx, ry, rw, rh) = column.row_rect(visible);
                if !matches!(row, FlyoutRow::Note(_))
                    && x >= f64::from(rx)
                    && x < f64::from(rx + rw)
                    && y >= f64::from(ry)
                    && y < f64::from(ry + rh)
                {
                    return Some(Hit::Flyout(column_index as u8, column.first + visible));
                }
            }
            return Some(Hit::FlyoutBlank);
        }
        if x >= f64::from(WIDTH) {
            // Transparent cascade extension outside every column.
            return Some(Hit::FlyoutBlank);
        }
        if y >= f64::from(LUNA_FOOTER_Y) {
            return luna_footer_hit(menu, x, y);
        }
        if self.view == View::Groups {
            return self
                .start_tiles(menu)
                .iter()
                .find(|tile| {
                    x >= f64::from(tile.x)
                        && x < f64::from(tile.x + tile.width)
                        && y >= f64::from(tile.y)
                        && y < f64::from(tile.y + tile.height)
                })
                .map(|tile| Hit::Action(tile.index));
        }
        if self.view == View::Programs && self.start.programs {
            // The base menu stays visible under All Programs: its tiles are
            // reachable, but they index the Groups list, not the cascade.
            return self
                .start_tiles(menu)
                .iter()
                .find(|tile| {
                    x >= f64::from(tile.x)
                        && x < f64::from(tile.x + tile.width)
                        && y >= f64::from(tile.y)
                        && y < f64::from(tile.y + tile.height)
                })
                .map(|tile| Hit::StartBase(tile.index));
        }
        None
    }

    /// Pointer hover on a cascade row: move selection, open the category.
    pub fn hover_flyout(&mut self, menu: &NativeMenu, column: u8, row: usize) -> bool {
        let Some(kind) = self
            .flyout_columns(menu)
            .get(usize::from(column))
            .map(|column| column.kind)
        else {
            return false;
        };
        let before = (self.start.clone(), self.selected);
        match kind {
            FlyoutKind::Categories => {
                if self.start.category_row != row
                    || self.start.apps_focused
                    || !self.start.category_active
                {
                    self.start.category_row = row;
                    self.start.category_active = true;
                    self.start.apps_focused = false;
                    self.selected = 0;
                }
            }
            FlyoutKind::Programs => {
                if self.search.trim().is_empty() {
                    self.start.apps_focused = true;
                }
                self.selected = row;
            }
            FlyoutKind::Recent => self.start.recent_row = row,
        }
        (
            self.start.category_row,
            self.start.category_active,
            self.start.apps_focused,
            self.start.recent_row,
            self.start.recent,
            self.selected,
        ) != (
            before.0.category_row,
            before.0.category_active,
            before.0.apps_focused,
            before.0.recent_row,
            before.0.recent,
            before.1,
        )
    }

    /// What a click (or Enter) on a cascade row does.
    pub fn flyout_activation(
        &mut self,
        menu: &NativeMenu,
        column: u8,
        row: usize,
    ) -> Option<StartOutcome> {
        self.hover_flyout(menu, column, row);
        let kind = self.flyout_columns(menu).get(usize::from(column))?.kind;
        match kind {
            FlyoutKind::Categories => {
                self.start.apps_focused = true;
                self.selected = 0;
                Some(StartOutcome::Redraw)
            }
            FlyoutKind::Programs => self
                .current_action(menu)
                .map(|action| StartOutcome::Launch(action.to_owned())),
            FlyoutKind::Recent => match &self.recent {
                Recent::Items(items) => items
                    .get(row)
                    .map(|item| StartOutcome::Open(item.uri.clone())),
                _ => None,
            },
        }
    }

    /// Wheel over a cascade column moves its selection one row per notch.
    pub fn scroll_flyout(&mut self, menu: &NativeMenu, column: u8, steps: i32) -> bool {
        let Some((kind, total, selected)) = self
            .flyout_columns(menu)
            .get(usize::from(column))
            .map(|column| (column.kind, column.total, column.selected))
        else {
            return false;
        };
        if total == 0 || steps == 0 {
            return false;
        }
        let current = selected.unwrap_or(0) as i64;
        let target = (current + i64::from(steps)).clamp(0, total as i64 - 1) as usize;
        match kind {
            FlyoutKind::Categories => {
                self.start.category_row = target;
                self.selected = 0;
            }
            FlyoutKind::Programs => self.selected = target,
            FlyoutKind::Recent => self.start.recent_row = target,
        }
        Some(target) != selected
    }

    /// XP Start keyboard: Right/Enter open a cascade, Left/Esc close one
    /// level, Up/Down move within the focused cascade column. `None` means
    /// "not consumed": generic menu navigation (and type-to-search) applies.
    pub fn start_key(&mut self, menu: &NativeMenu, key: StartKey) -> Option<StartOutcome> {
        menu.start.as_ref()?;
        self.reveal_selection();
        if self.start.programs && self.view == View::Programs {
            if !self.search.trim().is_empty() {
                return match key {
                    StartKey::Left => {
                        self.back();
                        Some(StartOutcome::Redraw)
                    }
                    _ => None,
                };
            }
            let categories = self.program_categories().len();
            if !self.start.category_active && categories > 0 {
                // A pointer-opened cascade has no row yet: the first Up,
                // Down, Right, Enter or Tab lands on the first category.
                if matches!(key, StartKey::Up | StartKey::Down) {
                    self.start.category_active = true;
                    return Some(StartOutcome::Redraw);
                }
                if key.is_jump()
                    || matches!(key, StartKey::Right | StartKey::Activate | StartKey::Tab)
                {
                    self.start.category_active = true;
                }
            }
            if key == StartKey::Tab && categories > 0 {
                self.start.apps_focused = !self.start.apps_focused;
                self.selected = 0;
                return Some(StartOutcome::Redraw);
            }
            if self.start.apps_focused {
                return match key {
                    StartKey::Left | StartKey::Escape => {
                        self.start.apps_focused = false;
                        self.selected = 0;
                        Some(StartOutcome::Redraw)
                    }
                    StartKey::Right => Some(StartOutcome::Redraw),
                    _ => None,
                };
            }
            return match key {
                StartKey::Up | StartKey::Down if categories > 0 => {
                    let step = if key == StartKey::Up {
                        categories - 1
                    } else {
                        1
                    };
                    self.start.category_row = (self.start.category_row + step) % categories;
                    self.selected = 0;
                    Some(StartOutcome::Redraw)
                }
                key if key.is_jump() && categories > 0 => {
                    self.start.category_row = key.jump(self.start.category_row, categories);
                    self.selected = 0;
                    Some(StartOutcome::Redraw)
                }
                StartKey::Right | StartKey::Activate if categories > 0 => {
                    self.start.apps_focused = true;
                    self.selected = 0;
                    Some(StartOutcome::Redraw)
                }
                StartKey::Left | StartKey::Escape => {
                    self.back();
                    Some(StartOutcome::Redraw)
                }
                _ => Some(StartOutcome::Redraw),
            };
        }
        if self.start.recent && self.view == View::Groups {
            let count = match &self.recent {
                Recent::Items(items) => items.len(),
                _ => 0,
            };
            return match key {
                StartKey::Up | StartKey::Down if count > 0 => {
                    let step = if key == StartKey::Up { count - 1 } else { 1 };
                    self.start.recent_row = (self.start.recent_row + step) % count;
                    Some(StartOutcome::Redraw)
                }
                key if key.is_jump() && count > 0 => {
                    self.start.recent_row = key.jump(self.start.recent_row, count);
                    Some(StartOutcome::Redraw)
                }
                StartKey::Activate => match &self.recent {
                    Recent::Items(items) => items
                        .get(self.start.recent_row)
                        .map(|item| StartOutcome::Open(item.uri.clone())),
                    _ => Some(StartOutcome::Redraw),
                },
                StartKey::Left | StartKey::Escape => {
                    self.close_flyouts();
                    Some(StartOutcome::Redraw)
                }
                StartKey::Tab => {
                    self.close_flyouts();
                    return self.start_key(menu, key);
                }
                _ => Some(StartOutcome::Redraw),
            };
        }
        if self.view == View::Groups && key == StartKey::Tab {
            // Left column <-> right column, landing on the first tile.
            let tiles = self.start_tiles(menu);
            let left = tiles
                .iter()
                .find(|tile| tile.index == self.selected)
                .is_none_or(|tile| tile.x < COLUMNS_SPLIT);
            let target = tiles
                .iter()
                .find(|tile| (tile.x < COLUMNS_SPLIT) != left)
                .map(|tile| tile.index);
            if let Some(index) = target {
                self.selected = index;
            }
            self.close_flyouts();
            return Some(StartOutcome::Redraw);
        }
        if self.view == View::Groups && matches!(key, StartKey::Right | StartKey::Activate) {
            match (self.current_action(menu), key) {
                (Some("applications"), _) => {
                    self.show_programs_cascade();
                    return Some(StartOutcome::Redraw);
                }
                (Some("recent-documents"), _) => {
                    self.show_recent();
                    return Some(StartOutcome::Redraw);
                }
                _ => {}
            }
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe::NativeMenuGroup;

    fn demo_apps(count: usize) -> Vec<App> {
        (0..count)
            .map(|index| App {
                action: format!("desktop:demo-{index}.desktop"),
                name: format!("Demo App {index}"),
                search_text: format!("demo app {index}"),
                path: format!("/usr/share/applications/demo-{index}.desktop").into(),
                category: crate::installed_apps::Category::Other,
            })
            .collect()
    }

    #[test]
    fn luna_sidebar_riceclip_action_is_visible_and_clickable_not_just_declared() {
        let style = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna.json"),
            Some("xp-luna"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let state = MenuState {
            visible: true,
            group: 1,
            ..MenuState::default()
        };
        let sections = state.composed_sections(menu).unwrap();
        assert_eq!(sections.len(), 1);
        let actions: Vec<_> = sections[0].items.iter().map(|tile| tile.action).collect();
        assert_eq!(actions, vec!["settings", "notifications", "clip-history"]);
        let clip = sections[0].items.last().unwrap();
        assert_eq!(
            state.hit(menu, f64::from(clip.x + 10), f64::from(clip.y + 10)),
            Some(Hit::Action(2))
        );
        assert_eq!(action_label("clip-history"), "RiceClip history");
    }

    #[test]
    fn luna_footer_actions_have_nonoverlapping_pointer_bounds_and_opt_in_only() {
        let luna = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = luna.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        for (x, expected) in [
            (0.0, None),
            (6.0, None),
            (7.0, Some(Hit::FooterLock)),
            (78.9, Some(Hit::FooterLock)),
            (79.0, None),
            (85.0, None),
            (86.0, Some(Hit::FooterLogout)),
            (182.9, Some(Hit::FooterLogout)),
            (183.0, None),
            (200.0, None),
            (250.0, None),
            (251.0, Some(Hit::Close)),
            (314.9, Some(Hit::Close)),
            (315.0, None),
        ] {
            assert_eq!(state.hit(menu, x, 291.0), expected, "x={x}");
        }
        assert_eq!(state.hit(menu, 20.0, 275.0), None);
        assert_eq!(state.hit(menu, 20.0, 276.0), Some(Hit::FooterLock));
        assert_eq!(state.hit(menu, 20.0, 303.9), Some(Hit::FooterLock));
        assert_eq!(state.hit(menu, 20.0, 304.0), None);
        assert_eq!(state.hit(menu, f64::NAN, 290.0), None);
        assert_eq!(state.hit(menu, -2.0, 290.0), None);
        // The existing compact menu continues to expose one Close target.
        let size = fitted_size(320, 240, 40);
        assert_eq!(
            state.compact_hit(menu, 20.0, f64::from(size.1 - 5), size),
            Some(Hit::Close)
        );
        // Palette-free columns must keep the pre-existing full-width Close.
        let mut plain = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        plain.menu.as_mut().unwrap().palette = None;
        assert_eq!(
            state.hit(plain.menu.as_ref().unwrap(), 20.0, 290.0),
            Some(Hit::Close)
        );
        let sidebar = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna.json"),
            Some("xp-luna"),
        )
        .unwrap();
        assert_eq!(
            state.hit(sidebar.menu.as_ref().unwrap(), 20.0, 290.0),
            Some(Hit::Close)
        );
        state.footer_hover = Some(Hit::FooterLock);
        state.close();
        assert_eq!(state.footer_hover, None);
        state.open();
        assert_eq!(state.footer_hover, None);
    }

    #[test]
    fn luna_places_and_existing_session_actions_have_distinct_bounded_hits() {
        let recipe = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.apps = demo_apps(2);
        state.open();
        assert_eq!(
            menu.groups[1]
                .actions
                .iter()
                .map(String::as_str)
                .collect::<Vec<_>>(),
            vec![
                "documents",
                "computer",
                "pictures",
                "music",
                "settings",
                "notifications",
                "help",
                "run"
            ]
        );
        assert_eq!(state.visible_label(menu, "documents", true), "My Documents");
        assert_eq!(state.visible_label(menu, "computer", true), "My Computer");
        assert_eq!(state.visible_label(menu, "pictures", true), "My Pictures");
        assert_eq!(state.visible_label(menu, "music", true), "My Music");
        for (y, index, action) in [
            (80.0, 4, "documents"),
            (98.0, 5, "computer"),
            (116.0, 6, "pictures"),
            (134.0, 7, "music"),
            (152.0, 8, "settings"),
            (170.0, 9, "notifications"),
            (188.0, 10, "help"),
            (206.0, 11, "run"),
            (232.0, 12, "lock"),
            (250.0, 13, "logout"),
        ] {
            assert_eq!(state.hit(menu, 190.0, y), Some(Hit::Action(index)));
            assert_eq!(state.actions(menu)[index], action);
        }
        let sections = state.composed_sections(menu).unwrap();
        let right = sections.iter().filter(|section| section.x >= COLUMNS_SPLIT);
        assert!(right
            .flat_map(|section| &section.items)
            .all(|tile| tile.y >= 38 && tile.y + tile.height <= HEIGHT - 28));
        assert_eq!(
            state.hit(menu, 280.0, f64::from(HEIGHT - 16)),
            Some(Hit::Close)
        );
        let mut overflow: serde_json::Value = serde_json::from_str(include_str!(
            "../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"
        ))
        .unwrap();
        overflow["menu"]["groups"][2]["actions"] =
            serde_json::json!(["lock", "logout", "wifi-toggle", "audio-mute"]);
        assert!(crate::recipe::parse(&overflow.to_string(), Some("xp-luna-columns")).is_err());
        // Palette-free column recipes keep the original y geometry and
        // two-actions-per-group validation contract.
        let mut plain = overflow;
        plain["menu"]["groups"][2]["actions"] = serde_json::json!(["lock", "logout"]);
        plain["menu"].as_object_mut().unwrap().remove("colors");
        assert!(crate::recipe::parse(&plain.to_string(), Some("xp-luna-columns")).is_err());
        let mut old_layout = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let classic = old_layout.menu.as_mut().unwrap();
        classic.palette = None;
        let legacy_sections = state.composed_sections(classic).unwrap();
        assert_eq!(
            legacy_sections[2].items[0].y,
            COLUMNS_TOP + CONTENT_HEADER_HEIGHT
        );
        assert_eq!(legacy_sections[2].items[0].height, CONTENT_LIST_HEIGHT);
        // The bottom All Programs row is a real hit target, not painted
        // decoration. The first preview row is keyboard index zero.
        assert_eq!(state.hit(menu, 20.0, 255.0), Some(Hit::Action(3)));
        assert_eq!(state.actions(menu)[3], "applications");
        assert_eq!(state.hit(menu, 20.0, 70.0), Some(Hit::Action(0)));
        assert!(state.actions(menu)[0].starts_with("desktop:"));
        state.selected = 0;
        state.horizontal_by(menu, 1);
        assert!(state.selected >= 4 && state.selected <= 9);
    }

    #[test]
    fn luna_typing_filters_inside_the_menu_and_escape_clears_before_leaving() {
        let style = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        assert_eq!(state.view, View::Groups);
        assert!(state.keyboard_text("h", false, false));
        assert_eq!(state.view, View::Search);
        assert!(
            state.keyboard_text("/", false, false),
            "slash is query text"
        );
        assert_eq!(state.search, "h/");
        assert!(!state.keyboard_text("x", true, false), "Ctrl is a command");
        assert!(state.backspace());
        assert_eq!(state.search, "h");
        let _ = state.actions(menu);
        assert!(state.back(), "first Escape leaves the filter");
        assert_eq!(state.view, View::Groups);
        assert!(state.search.is_empty());
        assert!(!state.back(), "second Escape is the caller's close");
    }

    #[test]
    fn luna_program_column_is_ordered_and_hit_tested_like_xp() {
        let style = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.apps = demo_apps(2);
        state.open();
        let sections = state.composed_sections(menu).unwrap();
        let left: Vec<_> = sections
            .iter()
            .filter(|section| section.x < COLUMNS_SPLIT)
            .flat_map(|section| &section.items)
            .collect();
        assert_eq!(left.len(), 4);
        assert_eq!(
            left.iter().map(|tile| tile.index).collect::<Vec<_>>(),
            vec![0, 1, 2, 3]
        );
        assert!(left[0].action.starts_with("desktop:"));
        assert_eq!(left[2].action, "terminal");
        assert_eq!(left[3].action, "applications");
        assert!(left.windows(2).all(|pair| pair[0].y < pair[1].y));
        assert!(left
            .iter()
            .all(|tile| tile.y >= 38 && tile.y + tile.height <= LUNA_FOOTER_Y));
        assert_eq!(state.hit(menu, 60.0, 255.0), Some(Hit::Action(3)));
        assert_eq!(state.hit(menu, 60.0, 205.0), Some(Hit::Action(2)));
        assert_eq!(state.hit(menu, 60.0, 180.0), None);
        // Keyboard and pointer order must remain consistent after the move.
        state.selected = 2;
        assert_eq!(state.current_action(menu), Some("terminal"));
        state.select_by(menu, 1);
        assert_eq!(state.current_action(menu), Some("applications"));
    }

    #[test]
    fn luna_all_programs_uses_real_apps_with_paging_and_pointer_navigation() {
        let recipe = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.apps = demo_apps(9);
        state.open();
        assert_eq!(
            state.visible_label(menu, "applications", false),
            "All Programs"
        );
        let mut plain = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let plain_menu = plain.menu.as_mut().unwrap();
        plain_menu.palette = None;
        assert_eq!(
            state.visible_label(plain_menu, "applications", false),
            "Applications"
        );
        assert_eq!(state.hit(menu, 20.0, 255.0), Some(Hit::Action(5)));
        assert_eq!(state.actions(menu)[5], "applications");

        state.show_programs();
        assert_eq!(state.view, View::Programs);
        assert_eq!(state.search_button_label(), "Back");
        assert_eq!(state.actions(menu).len(), 9);
        assert_eq!(state.current_action(menu), Some("desktop:demo-0.desktop"));
        assert_eq!(state.hit(menu, 20.0, 116.0), Some(Hit::Action(0)));
        assert!(state.scroll_pages(menu, 1, 0.0, VISIBLE_ACTIONS));
        assert_eq!(state.current_action(menu), Some("desktop:demo-4.desktop"));
        assert_eq!(state.hit(menu, 20.0, 116.0), Some(Hit::Action(4)));
        assert!(state
            .accessible_summary(menu, VISIBLE_ACTIONS)
            .contains("Showing apps 5 through 8 of 9"));
        // This v12 fixture reserves no spare pinned slot, so the budget
        // refuses the pin (the shipped recipe's budget is tested separately).
        assert!(!state.toggle_pin(menu));
        assert!(state.pins.is_empty());
        state.search_button();
        assert_eq!(state.view, View::Groups);
        // Returning from All Programs selects the first real preview app.
        assert_eq!(state.current_action(menu), Some("desktop:demo-0.desktop"));

        state.show_programs();
        assert!(state.search_input("8"));
        assert_eq!(state.view, View::Programs);
        assert_eq!(state.actions(menu), vec!["desktop:demo-8.desktop"]);
        assert!(state
            .accessible_summary(menu, VISIBLE_ACTIONS)
            .contains("All Programs: 8"));
        assert_eq!(state.search_button_label(), "Clear");
        state.search_button();
        assert_eq!(state.view, View::Programs);
        assert_eq!(state.actions(menu).len(), 9);
        assert_eq!(state.search_button_label(), "Back");

        // Typing must filter installed applications only. The generic
        // "terminal" recipe action must never leak into the Programs page.
        for character in ["t", "e", "r", "m"] {
            assert!(state.search_input(character));
        }
        assert!(state.actions(menu).is_empty());
        assert!(state
            .accessible_summary(menu, VISIBLE_ACTIONS)
            .contains("No matching apps"));
        assert!(state.backspace());
        assert_eq!(state.search, "ter");
        state.search_button();
        for character in ["d", "e", "m", "o", " ", "8"] {
            assert!(state.search_input(character));
        }
        assert_eq!(state.view, View::Programs);
        assert_eq!(state.actions(menu), vec!["desktop:demo-8.desktop"]);
        assert!(state.back());
        assert_eq!(state.view, View::Groups);
        state.show_programs();
        state.apps.clear();
        assert!(state.actions(menu).is_empty());
        assert!(state
            .accessible_summary(menu, VISIBLE_ACTIONS)
            .contains("No installed apps"));
    }

    #[test]
    fn luna_programs_ranks_matching_names_above_keywords_without_reordering_the_index() {
        let data = menu();
        let mut state = MenuState::default();
        state.apps = [
            ("Alpha", "alpha browser tool"),
            ("Browser", "browser"),
            ("Browser Plus", "browser plus"),
            ("Web Browser", "web browser"),
        ]
        .into_iter()
        .enumerate()
        .map(|(index, (name, search_text))| App {
            action: format!("desktop:app-{index}.desktop"),
            name: name.into(),
            search_text: search_text.into(),
            path: format!("/usr/share/applications/app-{index}.desktop").into(),
            category: crate::installed_apps::Category::Other,
        })
        .collect();
        state.open();
        state.show_programs();
        let original: Vec<String> = state
            .actions(&data)
            .into_iter()
            .map(str::to_owned)
            .collect();
        for character in "browser".chars() {
            assert!(state.search_input(&character.to_string()));
        }
        assert_eq!(
            state.actions(&data),
            vec![
                "desktop:app-1.desktop",
                "desktop:app-2.desktop",
                "desktop:app-3.desktop",
                "desktop:app-0.desktop",
            ]
        );
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("4 available apps"));
        state.search_button();
        assert_eq!(
            state
                .actions(&data)
                .into_iter()
                .map(str::to_owned)
                .collect::<Vec<_>>(),
            original
        );
        assert_eq!(state.view, View::Programs);
    }

    #[test]
    fn luna_x11_parity_shows_four_real_apps_without_overlapping_system_actions() {
        let style = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.apps = demo_apps(8);
        state.open();
        let sections = state.composed_sections(menu).unwrap();
        let recent = &sections[0].items;
        assert_eq!(recent.len(), 4);
        assert_eq!(
            recent.iter().map(|item| item.y).collect::<Vec<_>>(),
            vec![58, 88, 118, 148]
        );
        let terminal = &sections[1].items[0];
        let all_programs = &sections[1].items[1];
        assert_eq!(terminal.action, "terminal");
        assert_eq!(terminal.y, 191);
        assert!(recent.last().unwrap().y + recent.last().unwrap().height < terminal.y);
        assert_eq!(all_programs.action, "applications");
        assert_eq!(all_programs.y, 242);
        assert!(terminal.y + terminal.height < all_programs.y);
        for tile in recent.iter().chain(sections[1].items.iter()) {
            assert_eq!(
                state.hit(menu, f64::from(tile.x + 12), f64::from(tile.y + 12)),
                Some(Hit::Action(tile.index))
            );
        }
    }

    #[test]
    fn luna_preview_prefers_real_browser_and_mail_on_fresh_login() {
        let recipe = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        let app = |id: &str, name: &str| App {
            action: format!("desktop:{id}"),
            name: name.into(),
            search_text: name.to_lowercase(),
            path: format!("/usr/share/applications/{id}").into(),
            category: crate::installed_apps::Category::Other,
        };
        state.apps = vec![
            app("a-editor.desktop", "Editor"),
            app("firefox.desktop", "Firefox"),
            app("thunderbird.desktop", "Thunderbird"),
            app("z-viewer.desktop", "Viewer"),
        ];
        state.open();
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:firefox.desktop", "desktop:thunderbird.desktop"]
        );
        assert!(state.record_app_launch("desktop:z-viewer.desktop"));
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:z-viewer.desktop", "desktop:firefox.desktop"]
        );
        assert!(state.record_app_launch("desktop:thunderbird.desktop"));
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:thunderbird.desktop", "desktop:z-viewer.desktop"]
        );
        state.recent_apps.clear();
        state
            .apps
            .retain(|app| app.action != "desktop:thunderbird.desktop");
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:firefox.desktop", "desktop:a-editor.desktop"]
        );
        // No phantom Browser or Mail entries on systems lacking both.
        state
            .apps
            .retain(|app| app.action != "desktop:firefox.desktop");
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:a-editor.desktop", "desktop:z-viewer.desktop"]
        );
    }

    #[test]
    fn luna_preview_never_uses_hidden_or_missing_default_app_ids() {
        let mut state = MenuState::default();
        state.apps = vec![
            App {
                action: "desktop:a.desktop".into(),
                name: "A".into(),
                search_text: "a".into(),
                path: "/tmp/a.desktop".into(),
                category: crate::installed_apps::Category::Other,
            },
            App {
                action: "desktop:z.desktop".into(),
                name: "Z".into(),
                search_text: "z".into(),
                path: "/tmp/z.desktop".into(),
                category: crate::installed_apps::Category::Other,
            },
        ];
        state.recent_apps = vec![
            "desktop:firefox.desktop".into(),
            "desktop:missing.desktop".into(),
            "desktop:z.desktop".into(),
            "desktop:z.desktop".into(),
        ];
        assert_eq!(
            state.luna_preview_apps(4),
            vec!["desktop:z.desktop", "desktop:a.desktop"]
        );
        assert!(state.luna_preview_apps(0).is_empty());
        state.apps.clear();
        assert!(state.luna_preview_apps(2).is_empty());
    }

    #[test]
    fn failed_launch_is_withdrawn_from_recent_apps_only() {
        let mut state = MenuState::default();
        state.apps = demo_apps(4);
        assert!(state.record_app_launch("desktop:demo-1.desktop"));
        assert!(state.record_app_launch("desktop:demo-2.desktop"));
        assert!(state.forget_app_launch("desktop:demo-2.desktop"));
        assert_eq!(state.recent_apps(), &["desktop:demo-1.desktop"]);
        // Unknown or never-recorded actions are a harmless no-op.
        assert!(!state.forget_app_launch("desktop:demo-2.desktop"));
        assert!(!state.forget_app_launch("terminal"));
        assert_eq!(state.recent_apps(), &["desktop:demo-1.desktop"]);
    }

    #[test]
    fn luna_preview_prioritizes_launched_apps_without_changing_other_rices() {
        let recipe = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.apps = demo_apps(12);
        state.open();
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:demo-0.desktop", "desktop:demo-1.desktop"]
        );
        assert!(!state.record_app_launch("terminal"));
        assert!(!state.record_app_launch("desktop:unindexed.desktop"));
        assert!(state.record_app_launch("desktop:demo-9.desktop"));
        assert!(state.record_app_launch("desktop:demo-4.desktop"));
        assert!(state.record_app_launch("desktop:demo-9.desktop"));
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:demo-9.desktop", "desktop:demo-4.desktop"]
        );
        assert_eq!(state.recent_apps.len(), 2);
        state.open();
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:demo-9.desktop", "desktop:demo-4.desktop"]
        );

        // The unfiltered All Programs index and non-Luna columns remain
        // alphabetic; session recency must never become a recipe-wide theme.
        state.show_programs();
        assert_eq!(
            &state.actions(menu)[..2],
            &["desktop:demo-0.desktop", "desktop:demo-1.desktop"]
        );
        state.back();
        let mut other = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let other_menu = other.menu.as_mut().unwrap();
        other_menu.palette = None;
        // Palette-free columns retain their historical action-first order;
        // only opt-in Luna moves discovered app previews to the top.
        assert_eq!(
            &state.actions(other_menu)[2..4],
            &["desktop:demo-0.desktop", "desktop:demo-1.desktop"]
        );

        for index in 0..12 {
            assert!(state.record_app_launch(&format!("desktop:demo-{index}.desktop")));
        }
        assert_eq!(state.recent_apps.len(), 12);
        // Most frequently used first (9 and 4 were launched earlier), then
        // equal counts most-recent first.
        assert_eq!(
            state.recent_apps[..3],
            [
                "desktop:demo-9.desktop",
                "desktop:demo-4.desktop",
                "desktop:demo-11.desktop"
            ]
        );
        state.apps.clear();
        assert!(state.luna_preview_apps(2).is_empty());
        assert!(state.luna_preview_apps(0).is_empty());
    }

    #[test]
    fn page_counter_tracks_visible_action_range_without_false_composition() {
        let mut data = menu();
        data.groups[0].actions = vec![
            "terminal".into(),
            "applications".into(),
            "settings".into(),
            "lock".into(),
            "audio-up".into(),
            "audio-down".into(),
            "notifications".into(),
        ];
        let mut state = MenuState::default();
        state.open();
        assert_eq!(state.page_status(&data, VISIBLE_ACTIONS), Some((1, 4, 7)));
        state.selected = 6;
        assert_eq!(state.page_status(&data, VISIBLE_ACTIONS), Some((5, 7, 7)));
        assert_eq!(state.page_status(&data, 2), Some((7, 7, 7)));
        state.show_saved();
        assert_eq!(state.page_status(&data, VISIBLE_ACTIONS), None);

        let mut composed = menu();
        composed.groups[0].content = Some(vec![crate::recipe::NativeMenuContent {
            kind: MenuContentKind::Actions,
            title: "Commands".into(),
            limit: 2,
        }]);
        state.open();
        assert_eq!(state.page_status(&composed, 1), None);
    }

    #[test]
    fn accessibility_summary_tracks_paging_and_empty_search_or_saved_views() {
        let mut data = menu();
        data.groups[0].actions = [
            "terminal",
            "applications",
            "settings",
            "lock",
            "audio-up",
            "audio-down",
        ]
        .into_iter()
        .map(str::to_owned)
        .collect();
        data.groups.truncate(1);
        let mut state = MenuState::default();
        state.start_search();
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("Showing actions 1 through 4 of 6"));
        state.page_by(&data, 4);
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("Showing actions 5 through 6 of 6"));
        assert!(state.search_input("z"));
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("No matching actions"));
        state.show_saved();
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("No saved actions"));
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("F3 returns to menu"));
        state.pins.push("terminal".to_owned());
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("1 available action"));
    }

    #[test]
    fn wheel_pages_long_action_lists_without_overflow_or_touchpad_jitter() {
        let mut menu = menu();
        menu.groups[0].actions = [
            "terminal",
            "applications",
            "settings",
            "lock",
            "audio-up",
            "audio-down",
            "notifications",
            "logout",
            "wifi-toggle",
        ]
        .into_iter()
        .map(String::from)
        .collect();
        let mut state = MenuState::default();
        state.open();
        assert!(!state.scroll_pages(&menu, 0, 23.0, VISIBLE_ACTIONS));
        assert_eq!(state.selected, 0);
        assert!(state.scroll_pages(&menu, 0, 26.0, VISIBLE_ACTIONS));
        assert_eq!(state.selected, 4);
        assert!(state.scroll_pages(&menu, 1, 0.0, VISIBLE_ACTIONS));
        assert_eq!(state.selected, 8);
        assert!(!state.scroll_pages(&menu, 1, 0.0, VISIBLE_ACTIONS));
        assert!(state.scroll_pages(&menu, -1, 0.0, VISIBLE_ACTIONS));
        assert_eq!(state.selected, 4);
        assert!(!state.scroll_pages(&menu, 0, f64::NAN, VISIBLE_ACTIONS));
        assert!(!state.scroll_pages(&menu, 0, f64::INFINITY, VISIBLE_ACTIONS));
        assert!(state.scroll_pages(&menu, -1, 0.0, VISIBLE_ACTIONS));
        assert_eq!(state.selected, 0);
        assert!(!state.scroll_pages(&menu, -1, 0.0, VISIBLE_ACTIONS));
        state.close();
        state.open();
        assert!(!state.scroll_pages(&menu, 0, 25.0, VISIBLE_ACTIONS));
        assert_eq!(state.selected, 0);
    }

    #[test]
    fn wheel_uses_compact_rows_and_never_scrolls_fully_visible_composition() {
        let mut menu = menu();
        menu.groups[0].actions = ["terminal", "applications", "settings", "lock"]
            .into_iter()
            .map(String::from)
            .collect();
        let mut state = MenuState::default();
        state.open();
        assert!(!state.scroll_pages(&menu, 1, 0.0, VISIBLE_ACTIONS));
        assert!(state.scroll_pages(&menu, 1, 0.0, 1));
        assert_eq!(state.selected, 1);
        assert!(state.scroll_pages(&menu, -1, 0.0, 1));
        assert_eq!(state.selected, 0);
        menu.groups[0].content = Some(vec![crate::recipe::NativeMenuContent {
            kind: MenuContentKind::Actions,
            title: "Commands".into(),
            limit: 4,
        }]);
        assert!(!state.scroll_pages(&menu, 1, 0.0, 1));
        assert_eq!(state.selected, 0);
    }

    #[test]
    fn visible_header_controls_work_with_mouse_in_full_and_compact_menus() {
        let menu = menu();
        for size in [(WIDTH, HEIGHT), (240, 184), (168, 144)] {
            let mut state = MenuState::default();
            state.open();
            let hit = |state: &MenuState, x: f64, y: f64| {
                if compact_layout(size) {
                    state.compact_hit(&menu, x, y, size)
                } else {
                    state.hit(&menu, x, y)
                }
            };
            let (x, y, width, height) = header_button_rect(size, Hit::Search).unwrap();
            assert_eq!(
                hit(&state, f64::from(x + 2), f64::from(y + 2)),
                Some(Hit::Search)
            );
            assert_eq!(hit(&state, f64::from(x + width), f64::from(y + 2)), None);
            assert_eq!(hit(&state, f64::from(x + 2), f64::from(y + height)), None);
            state.search_button();
            assert_eq!(state.view, View::Search);
            assert_eq!(state.search_button_label(), "Back");
            assert!(state.search_input("t"));
            assert_eq!(state.search_button_label(), "Clear");
            state.search_button();
            assert_eq!(state.view, View::Search);
            assert_eq!(state.search, "");
            state.search_button();
            assert_eq!(state.view, View::Groups);
            let (x, y, _, _) = header_button_rect(size, Hit::Saved).unwrap();
            assert_eq!(
                hit(&state, f64::from(x + 2), f64::from(y + 2)),
                Some(Hit::Saved)
            );
            state.show_saved();
            assert_eq!(state.view, View::Saved);
            assert_eq!(state.saved_button_label(), "Back");
            state.show_saved();
            assert_eq!(state.view, View::Groups);
        }
    }

    #[test]
    fn header_controls_are_not_keyboard_only_or_active_when_menu_is_closed() {
        let menu = menu();
        let mut state = MenuState::default();
        assert_eq!(state.hit(&menu, 202.0, 10.0), None);
        assert_eq!(state.compact_hit(&menu, 125.0, 10.0, (240, 184)), None);
        state.open();
        assert_eq!(state.hit(&menu, f64::NAN, 10.0), None);
        assert_eq!(state.hit(&menu, -1.0, 10.0), None);
        assert_eq!(state.hit(&menu, 4.0, 10.0), None);
        state.close();
        assert_eq!(state.hit(&menu, 202.0, 10.0), None);
    }

    fn menu() -> NativeMenu {
        NativeMenu {
            title: "Desktop".into(),
            presentation: MenuPresentation::Tabs,
            palette: None,
            start: None,
            groups: vec![
                NativeMenuGroup {
                    title: "Programs".into(),
                    actions: vec!["applications".into(), "terminal".into()],
                    content: None,
                },
                NativeMenuGroup {
                    title: "Session".into(),
                    actions: vec!["lock".into(), "logout".into()],
                    content: None,
                },
            ],
        }
    }

    #[test]
    fn columns_show_real_programs_and_system_actions_simultaneously() {
        let recipe = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        assert_eq!(menu.presentation, MenuPresentation::Columns);
        let mut state = MenuState::default();
        state.open();
        // No installed-app fixtures: all real fixed actions remain present.
        assert_eq!(
            state.actions(menu),
            vec![
                "terminal",
                "applications",
                "documents",
                "computer",
                "pictures",
                "music",
                "settings",
                "notifications",
                "help",
                "run",
                "lock",
                "logout"
            ]
        );
        assert_eq!(state.hit(menu, 20.0, 205.0), Some(Hit::Action(0)));
        assert_eq!(state.hit(menu, 20.0, 255.0), Some(Hit::Action(1)));
        assert_eq!(state.hit(menu, 200.0, 80.0), Some(Hit::Action(2)));
        assert_eq!(state.hit(menu, 200.0, 116.0), Some(Hit::Action(4)));
        assert_eq!(state.hit(menu, 200.0, 189.0), Some(Hit::Action(8))); // Help
        assert_eq!(state.hit(menu, 200.0, 207.0), Some(Hit::Action(9))); // Run
        assert_eq!(state.hit(menu, 200.0, 230.0), Some(Hit::Action(10))); // Lock
        assert_eq!(state.hit(menu, 200.0, 248.0), Some(Hit::Action(11))); // Logout
        assert_eq!(state.hit(menu, 146.0, 120.0), None);
        assert_eq!(state.hit(menu, 200.0, 290.0), None); // inert footer gap
        assert_eq!(state.hit(menu, 275.0, 290.0), Some(Hit::Close));

        // Cross-column arrow navigation tracks the nearest vertical row,
        // including the relocated Terminal beneath four recent programs.
        state.horizontal_by(menu, 1);
        assert_eq!(state.current_action(menu), Some("run"));
        state.horizontal_by(menu, -1);
        assert_eq!(state.current_action(menu), Some("terminal"));
        state.select_group(menu, 2);
        assert_eq!(state.current_action(menu), Some("lock"));
        state.start_search();
        for character in "term".chars() {
            assert!(state.search_input(&character.to_string()));
        }
        // Search and saving use the real shared actions, not fake column labels.
        assert!(state.actions(menu).contains(&"terminal"));
        // The visible shelf labels fit without losing their meaning. The
        // accessible action labels remain complete and shared with search.
        let right_width = WIDTH - COLUMNS_RIGHT - 8;
        for action in [
            "pictures",
            "music",
            "settings",
            "notifications",
            "help",
            "run",
            "lock",
            "logout",
        ] {
            let label = state.visible_label(menu, action, false);
            assert!(label.len() * 8 <= (right_width - 20) as usize, "{label}");
        }
        assert_eq!(
            state.visible_label(menu, "settings", false),
            "Control Panel"
        );
        assert_eq!(state.visible_label(menu, "help", false), "Help & Support");
        assert_eq!(state.visible_label(menu, "run", false), "Run...");
        assert_eq!(state.visible_label(menu, "logout", false), "Log out (N/A)");
        assert_eq!(state.visible_label(menu, "logout", true), "Log out");
        assert_eq!(state.label("settings"), "RiceSpice settings");
        assert_eq!(state.label("logout"), "Log out of RiceBowl");
        let original = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna.json"),
            Some("xp-luna"),
        )
        .unwrap();
        let legacy_menu = original.menu.as_ref().unwrap();
        assert_eq!(
            state.visible_label(legacy_menu, "settings", false),
            "RiceSpice settings"
        );
        assert_eq!(
            state.visible_label(legacy_menu, "logout", false),
            "Log out (unavailable)"
        );
    }

    #[test]
    fn columns_remain_scrollable_on_compact_outputs() {
        let recipe = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        let size = fitted_size(320, 240, 40);
        assert!(compact_layout(size));
        assert_eq!(
            state.compact_hit(menu, 8.0, 50.0, size),
            Some(Hit::Group(0))
        );
        state.select_group(menu, 1);
        assert_eq!(state.current_action(menu), Some("documents"));
        state.select_group(menu, 2);
        assert_eq!(state.current_action(menu), Some("lock"));
        let action_count = state.actions(menu).len();
        assert!(action_count >= 6);
        state.select_edge(menu, true);
        assert_eq!(state.current_action(menu), Some("logout"));
    }

    #[test]
    fn keyboard_cycles_real_actions_and_groups() {
        let data = menu();
        let mut state = MenuState::default();
        state.open();
        assert_eq!(state.current_action(&data), Some("applications"));
        state.select_by(&data, -1);
        assert_eq!(state.current_action(&data), Some("terminal"));
        state.group_by(&data, 1);
        assert_eq!(state.current_action(&data), Some("lock"));
        state.group_by(&data, 1);
        assert_eq!(state.current_action(&data), Some("applications"));
        state.close();
        assert_eq!(state.hit(&data, 15.0, 120.0), None);
    }

    #[test]
    fn native_popup_fits_rotated_small_outputs_and_maps_pointer_back() {
        assert_eq!(fitted_size(1920, 1080, 40), (WIDTH, HEIGHT));
        let tiny = fitted_size(320, 240, 36);
        assert!(tiny.0 <= 320 && tiny.1 <= 196);
        assert!(tiny.0 > 0 && tiny.1 > 0);
        let origin = input_coords((0.0, 0.0), tiny);
        assert_eq!(origin, (0.0, 0.0));
        let center = input_coords((f64::from(tiny.0) / 2.0, f64::from(tiny.1) / 2.0), tiny);
        assert_eq!(center, (f64::from(WIDTH) / 2.0, f64::from(HEIGHT) / 2.0));
        assert!(compact_layout(tiny));
        assert_eq!(compact_visible_actions(tiny), 2);
        assert!(!compact_layout(fitted_size(100, 100, 36)));
    }

    #[test]
    fn luna_presentation_is_legible_on_wide_outputs_and_hit_coordinates_stay_native() {
        assert_eq!(fitted_luna_size(800, 600, 40), (360, 342));
        assert_eq!(fitted_luna_size(1024, 768, 40), (400, 380));
        assert_eq!(fitted_luna_size(1366, 768, 40), (480, 456));
        assert_eq!(fitted_luna_size(1600, 900, 40), (560, 532));
        assert_eq!(fitted_luna_size(1920, 1080, 40), (560, 532));
        // Extremely wide but shallow outputs must not grow the menu into
        // nearly all of the available vertical work area.
        assert_eq!(fitted_luna_size(1920, 400, 40), (WIDTH, HEIGHT));
        assert_eq!(fitted_luna_size(320, 240, 40), fitted_size(320, 240, 40));
        for size in [(360, 342), (400, 380), (480, 456), (560, 532)] {
            assert!(!compact_layout(size));
            let scale_x = f64::from(size.0) / f64::from(WIDTH);
            let scale_y = f64::from(size.1) / f64::from(HEIGHT);
            let position = input_coords((220.0 * scale_x, 116.0 * scale_y), size);
            assert!((position.0 - 220.0).abs() < 0.001);
            assert!((position.1 - 116.0).abs() < 0.001);
            assert!((input_coords((0.0, 0.0), size).0).abs() < 0.001);
            let mut state = MenuState::default();
            state.open();
            let data = menu();
            let click = input_coords((40.0 * scale_x, 120.0 * scale_y), size);
            assert_eq!(state.hit(&data, click.0, click.1), Some(Hit::Action(0)));
        }
    }

    #[test]
    fn compact_menu_reflows_both_presentations_without_losing_actions() {
        let mut data = menu();
        data.groups[0].actions = vec![
            "applications".into(),
            "terminal".into(),
            "audio-up".into(),
            "audio-down".into(),
            "wifi-toggle".into(),
        ];
        let mut state = MenuState::default();
        state.open();
        let size = fitted_size(320, 240, 36);
        assert_eq!(compact_visible_actions(size), 2);
        state.select_by(&data, 4);
        assert_eq!(state.first_action_row_for(2), 4);
        assert_eq!(
            state.compact_hit(&data, 22.0, 78.0, size),
            Some(Hit::Action(4))
        );
        assert_eq!(state.compact_hit(&data, 22.0, 112.0, size), None);
        assert_eq!(
            state.compact_hit(&data, 22.0, 50.0, size),
            Some(Hit::Group(0))
        );
        assert_eq!(
            state.compact_hit(&data, 22.0, f64::from(size.1 - 5), size),
            Some(Hit::Close)
        );
        data.presentation = MenuPresentation::Sidebar;
        assert_eq!(
            state.compact_hit(&data, f64::from(size.0 - 2), 50.0, size),
            Some(Hit::Group(1))
        );
        state.start_search();
        assert!(state.search_input("v"));
        assert_eq!(state.actions(&data), vec!["audio-up", "audio-down"]);
        assert_eq!(
            state.compact_hit(&data, 20.0, 78.0, size),
            Some(Hit::Action(0))
        );
        assert_eq!(state.compact_hit(&data, f64::NAN, 78.0, size), None);
        assert_eq!(state.compact_hit(&data, -1.0, 78.0, size), None);
    }

    #[test]
    fn pointer_hit_testing_never_invents_actions() {
        let data = menu();
        let mut state = MenuState::default();
        state.open();
        assert_eq!(state.hit(&data, 300.0, 50.0), Some(Hit::Group(1)));
        assert_eq!(state.hit(&data, 20.0, 108.0), Some(Hit::Action(0)));
        assert_eq!(state.hit(&data, 20.0, 200.0), None);
        assert_eq!(state.hit(&data, 20.0, 290.0), Some(Hit::Close));
        assert_eq!(state.hit(&data, f64::NAN, 120.0), None);
        assert_eq!(state.hit(&data, -1.0, 120.0), None);
    }

    #[test]
    fn search_is_bounded_and_finds_labels_across_groups() {
        let data = NativeMenu {
            title: "Demo".into(),
            presentation: MenuPresentation::Tabs,
            palette: None,
            start: None,
            groups: vec![NativeMenuGroup {
                title: "Tools".into(),
                actions: vec![
                    "terminal".into(),
                    "audio-up".into(),
                    "audio-down".into(),
                    "wifi-toggle".into(),
                    "notifications".into(),
                ],
                content: None,
            }],
        };
        let mut state = MenuState::default();
        state.open();
        assert!(state.search_input("v"));
        assert!(state.search_input("o"));
        assert!(state.search_input("l"));
        assert_eq!(state.actions(&data), vec!["audio-up", "audio-down"]);
        assert_eq!(state.current_action(&data), Some("audio-up"));
        assert!(!state.search_input("\n"));
        assert!(!state.search_input("\u{202e}"));
        assert!(!state.search_input(&"x".repeat(33)));
        assert_eq!(state.search, "vol");
        assert!(state.backspace());
        assert_eq!(state.search, "vo");
        assert!(state.back());
        assert_eq!(state.view, View::Groups);
        state.open();
        assert_eq!(state.view, View::Groups);
        assert!(state.search.is_empty());
    }

    #[test]
    fn accessible_search_caret_is_grapheme_aligned_and_clears_with_view() {
        let mut state = MenuState::default();
        state.open();
        state.start_search();
        assert_eq!(state.search_caret(), 0);
        assert!(state.keyboard_text("👩‍💻e\u{301}🇩🇪", false, false));
        assert_eq!(
            state.search_caret(),
            3,
            "AT-SPI caret must count extended graphemes, not scalars"
        );
        assert!(state.backspace());
        assert_eq!(state.search_caret(), 2);
        assert_eq!(state.search, "👩‍💻e\u{301}");
        state.show_programs();
        assert_eq!(state.search_caret(), 0);
        assert!(state.search_input("foo/bar"));
        assert_eq!(state.search_caret(), 7);
        state.back();
        assert_eq!(state.search_caret(), 0);
        assert!(state.search.is_empty());
    }

    #[test]
    fn keyboard_query_preserves_slashes_and_rejects_modified_printable_echoes() {
        let mut state = MenuState::default();
        state.open();
        assert!(state.keyboard_text("/", false, false));
        assert_eq!(state.view, View::Search);
        assert!(state.search.is_empty(), "slash opens Search from Groups");
        assert!(state.keyboard_text("lib", false, false));
        assert!(state.keyboard_text("/", false, false));
        assert!(state.keyboard_text("café", false, false));
        assert_eq!(state.search, "lib/café");
        assert!(!state.keyboard_text("a", true, false));
        assert!(!state.keyboard_text("x", false, true));
        assert!(!state.keyboard_text("/", true, true));
        assert_eq!(
            state.search, "lib/café",
            "Ctrl/Alt keyboard events must not alter the editor"
        );

        state.show_programs();
        assert!(state.keyboard_text("docs", false, false));
        assert!(state.keyboard_text("/", false, false));
        assert_eq!(
            state.view,
            View::Programs,
            "slash inside All Programs must not switch views"
        );
        assert_eq!(state.search, "docs/");
        assert!(state.backspace());
        assert_eq!(state.search, "docs");

        state.show_saved();
        assert!(state.keyboard_text("/", false, false));
        assert_eq!(state.view, View::Search);
        assert!(state.search.is_empty());
    }

    #[test]
    fn keyboard_query_preserves_unicode_batches_and_atomic_limits() {
        let mut state = MenuState::default();
        state.start_search();
        assert!(state.keyboard_text("👩‍💻e\u{301}🇩🇪", false, false));
        let before = state.search.clone();
        assert!(!state.keyboard_text("\n", false, false));
        assert!(!state.keyboard_text("\u{202e}", false, false));
        assert!(!state.keyboard_text(&"x".repeat(33), false, false));
        assert_eq!(
            state.search, before,
            "invalid Unicode must not mutate a partially entered query"
        );
        assert!(state.backspace());
        assert_eq!(state.search, "👩‍💻e\u{301}");
        assert!(state.backspace());
        assert_eq!(state.search, "👩‍💻");
        assert!(state.backspace());
        assert!(state.search.is_empty());
    }

    #[test]
    fn pins_and_paged_search_keep_pointer_and_selection_consistent() {
        let data = NativeMenu {
            title: "Demo".into(),
            presentation: MenuPresentation::Tabs,
            palette: None,
            start: None,
            groups: vec![NativeMenuGroup {
                title: "Tools".into(),
                actions: vec![
                    "applications".into(),
                    "terminal".into(),
                    "lock".into(),
                    "logout".into(),
                    "wifi-toggle".into(),
                    "audio-up".into(),
                ],
                content: None,
            }],
        };
        let mut state = MenuState::default();
        state.open();
        state.start_search();
        state.select_by(&data, 5);
        assert_eq!(state.current_action(&data), Some("audio-up"));
        assert_eq!(state.first_action_row(), 4);
        assert_eq!(state.hit(&data, 20.0, 111.0), Some(Hit::Action(4)));
        assert_eq!(state.hit(&data, 20.0, 155.0), Some(Hit::Action(5)));
        assert_eq!(state.hit(&data, 20.0, 206.0), None);
        assert!(state.toggle_pin(&data));
        assert_eq!(state.pins, vec!["audio-up"]);
        state.show_saved();
        assert_eq!(state.actions(&data), vec!["audio-up"]);
        assert!(state.toggle_pin(&data));
        assert!(state.actions(&data).is_empty());
        assert_eq!(state.current_action(&data), None);
        state.close();
        state.open();
        assert!(state.pins.is_empty());
    }

    #[test]
    fn installed_apps_are_searchable_and_never_masquerade_as_recipe_actions() {
        let data = menu();
        let mut state = MenuState::default();
        state.apps = vec![App {
            action: "desktop:org.example.Editor.desktop".into(),
            name: "Example Editor".into(),
            search_text: "example editor writing".into(),
            path: "/usr/share/applications/org.example.Editor.desktop".into(),
            category: crate::installed_apps::Category::Other,
        }];
        state.open();
        state.start_search();
        assert_eq!(
            state.actions(&data),
            vec!["applications", "terminal", "lock", "logout"]
        );
        for character in ["w", "r", "i"] {
            assert!(state.search_input(character));
        }
        assert_eq!(
            state.current_action(&data),
            Some("desktop:org.example.Editor.desktop")
        );
        assert_eq!(
            state.label("desktop:org.example.Editor.desktop"),
            "Example Editor"
        );
        assert!(state
            .app_path("desktop:org.example.Editor.desktop")
            .is_some());
        assert!(!state.toggle_pin(&data));
        assert!(state.pins.is_empty());
        state.back();
        assert_eq!(state.current_action(&data), Some("applications"));
    }

    #[test]
    fn search_supports_international_app_names_without_unbounded_input() {
        let data = menu();
        let mut state = MenuState::default();
        state.apps.push(App {
            action: "desktop:schreibwerk.desktop".into(),
            name: "Schreibwerk".into(),
            search_text: "schreibwerk büro".into(),
            path: "/usr/share/applications/schreibwerk.desktop".into(),
            category: crate::installed_apps::Category::Other,
        });
        state.open();
        assert!(state.search_input("ü"));
        assert_eq!(
            state.current_action(&data),
            Some("desktop:schreibwerk.desktop")
        );
        for _ in 0..31 {
            assert!(state.search_input("a"));
        }
        assert!(!state.search_input("a"));
        assert!(state.backspace());
    }

    #[test]
    fn search_accepts_unicode_commits_and_deletes_whole_uax29_clusters() {
        let mut state = MenuState::default();
        state.open();
        for cluster in [
            "e\u{301}",
            "👩‍💻",
            "🇩🇪",
            "👍🏽",
            "שלום",
            "سلام",
            "हिन्दी",
            "日本語",
        ] {
            assert!(state.search_input(cluster), "valid Unicode: {cluster:?}");
            assert_eq!(state.view, View::Search);
            assert!(state.search.ends_with(cluster));
        }
        let original = state.search.clone();
        let total = original.graphemes(true).count();
        assert!(total >= 8);
        for _ in 0..total {
            let before = state.search.graphemes(true).count();
            assert!(state.backspace());
            assert_eq!(state.search.graphemes(true).count(), before - 1);
        }
        assert_eq!(state.search, "");
        assert!(!state.backspace(), "empty search has no text to delete");
    }

    #[test]
    fn menu_composition_filters_only_on_commit_and_clears_on_close() {
        for view in [View::Search, View::Programs] {
            let mut state = MenuState::default();
            state.open();
            match view {
                View::Search => state.start_search(),
                View::Programs => state.show_programs(),
                _ => unreachable!(),
            }
            assert!(state.search_input("e\u{301}"));
            state.selected = 3;
            let mut pending = Pending::default();
            pending.preedit(Some("にほん".into()), 3, 9);
            assert!(state.apply_ime(&pending));
            assert_eq!(state.search, "e\u{301}");
            assert_eq!(state.selected, 3);
            assert_eq!(state.displayed_query(), "e\u{301}にほん");
            assert_eq!(state.search_caret(), 2);
            assert_eq!(state.search_anchor(), Some(4));
            assert!(!state.apply_ime(&Pending::default()));
            assert_eq!(state.displayed_query(), "e\u{301}にほん");

            pending.reset();
            pending.commit(Some("日本".into()));
            assert!(state.apply_ime(&pending));
            assert_eq!(state.search, "e\u{301}日本");
            assert_eq!(state.selected, 0);
            assert_eq!(state.search_anchor(), None);
            state.close();
            assert!(!state.apply_ime(&pending));
            assert!(state.displayed_query().is_empty());
        }
    }

    #[test]
    fn menu_ime_rejects_invalid_deletion_and_commit_as_one_transaction() {
        let mut state = MenuState::default();
        state.open();
        state.start_search();
        assert!(state.search_input("日本e\u{301}"));
        for (before, after, text) in [
            (1, 0, "界"),
            (2, 0, "界"),
            (3, 1, "界"),
            (99, 0, "界"),
            (3, 0, "\n"),
            (3, 0, "\u{202e}"),
            (3, 0, &"日".repeat(33)),
        ] {
            let mut pending = Pending::default();
            pending.delete(before, after);
            pending.commit(Some(text.to_owned()));
            assert!(!state.apply_ime(&pending));
            assert_eq!(state.search, "日本e\u{301}");
        }
        let mut pending = Pending::default();
        pending.delete(3, 0);
        pending.commit(Some("界".into()));
        pending.preedit(Some("仮".into()), 1, 3);
        assert!(!state.apply_ime(&pending));
        assert_eq!(state.search, "日本e\u{301}");
        pending.preedit = None;
        assert!(state.apply_ime(&pending));
        assert_eq!(state.search, "日本界");
        assert!(state.back());
        assert!(!state.apply_ime(&pending));
        assert!(state.displayed_query().is_empty());
    }

    #[test]
    fn search_rejects_unsafe_or_oversized_unicode_batch_atomically() {
        let mut state = MenuState::default();
        state.open();
        assert!(state.search_input("音楽"));
        let previous = state.search.clone();
        for rejected in [
            "",
            "bad\ninput",
            "\u{202e}fake",
            "\u{2067}hidden",
            &"x".repeat(33),
            &"🦀".repeat(25),
        ] {
            assert!(!state.search_input(rejected));
            assert_eq!(state.search, previous, "rejection mutated the query");
        }
        assert!(state.search_input("ø"), "ordinary non-ASCII still works");
        assert_eq!(state.search, "音楽ø");
    }

    #[test]
    fn search_orders_multiword_app_results_by_relevance_not_catalog_position() {
        let data = menu();
        let mut state = MenuState::default();
        let app = |id: &str, name: &str, search: &str| App {
            action: format!("desktop:{id}.desktop"),
            name: name.into(),
            search_text: search.into(),
            path: format!("/usr/share/applications/{id}.desktop").into(),
            category: crate::installed_apps::Category::Other,
        };
        state.apps = vec![
            app("a", "Archive", "archive file manager utility"),
            app("b", "Manager File", "manager file"),
            app("c", "File Manager", "file manager"),
            app("d", "File Manager Plus", "file manager plus"),
            app("e", "File Manager", "file manager"),
            app("f", "Audio", "audio music"),
        ];
        state.open();
        state.start_search();
        for ch in "file manager".chars() {
            assert!(state.search_input(&ch.to_string()));
        }
        assert_eq!(
            state.actions(&data),
            vec![
                "desktop:c.desktop",
                "desktop:e.desktop",
                "desktop:d.desktop",
                "desktop:b.desktop",
                "desktop:a.desktop",
            ]
        );
        assert_eq!(state.current_action(&data), Some("desktop:c.desktop"));
        state.select_by(&data, 4);
        assert_eq!(state.current_action(&data), Some("desktop:a.desktop"));
        assert!(!state.toggle_pin(&data));
    }

    #[test]
    fn sidebar_navigation_and_action_hits_are_independent() {
        let mut data = menu();
        data.presentation = MenuPresentation::Sidebar;
        let mut state = MenuState::default();
        state.open();
        assert_eq!(state.hit(&data, 24.0, 58.0), Some(Hit::Group(0)));
        assert_eq!(state.hit(&data, 24.0, 102.0), Some(Hit::Group(1)));
        assert_eq!(state.hit(&data, 24.0, 130.0), Some(Hit::Group(1)));
        assert_eq!(state.hit(&data, 130.0, 130.0), Some(Hit::Action(0)));
        assert_eq!(state.hit(&data, 24.0, 262.0), None);
        assert_eq!(state.hit(&data, 130.0, 286.0), Some(Hit::Close));
        state.open_group(1);
        assert_eq!(state.current_action(&data), Some("lock"));
        state.start_search();
        assert_eq!(state.hit(&data, 130.0, 130.0), Some(Hit::Action(0)));
        assert_eq!(state.hit(&data, 24.0, 102.0), Some(Hit::Group(1)));
    }

    #[test]
    fn composed_sections_share_action_indices_with_pointer_and_keyboard() {
        use crate::recipe::NativeMenuContent;
        let mut data = menu();
        data.presentation = MenuPresentation::Sidebar;
        data.groups[0].content = Some(vec![
            NativeMenuContent {
                kind: MenuContentKind::Actions,
                title: "Quick Links".into(),
                limit: 2,
            },
            NativeMenuContent {
                kind: MenuContentKind::AppsGrid,
                title: "Apps".into(),
                limit: 2,
            },
        ]);
        let mut state = MenuState::default();
        state.apps = vec![
            App {
                action: "desktop:a.desktop".into(),
                name: "Editor".into(),
                search_text: "editor".into(),
                path: "/usr/share/applications/a.desktop".into(),
                category: crate::installed_apps::Category::Other,
            },
            App {
                action: "desktop:b.desktop".into(),
                name: "Browser".into(),
                search_text: "browser".into(),
                path: "/usr/share/applications/b.desktop".into(),
                category: crate::installed_apps::Category::Other,
            },
        ];
        state.open();
        assert_eq!(
            state.actions(&data),
            vec![
                "applications",
                "terminal",
                "desktop:a.desktop",
                "desktop:b.desktop"
            ]
        );
        let sections = state.composed_sections(&data).unwrap();
        assert_eq!(sections.len(), 2);
        assert_eq!(sections[1].items[0].index, 2);
        assert_eq!(sections[1].items[0].y, sections[1].items[1].y);
        assert_eq!(state.hit(&data, 130.0, 196.0), Some(Hit::Action(2)));
        assert_eq!(state.hit(&data, 232.0, 196.0), Some(Hit::Action(3)));
        assert_eq!(state.hit(&data, 130.0, 184.0), None);
        state.select_by(&data, 2);
        assert_eq!(state.current_action(&data), Some("desktop:a.desktop"));
        state.horizontal_by(&data, 1);
        assert_eq!(state.current_action(&data), Some("desktop:b.desktop"));
        assert!(!state.toggle_pin(&data));
        state.horizontal_by(&data, -1);
        assert_eq!(state.current_action(&data), Some("desktop:a.desktop"));
        state.group_by(&data, 1);
        assert_eq!(state.current_action(&data), Some("lock"));
    }

    #[test]
    fn favorites_and_apps_list_are_bounded_and_do_not_launch_unknown_actions() {
        use crate::recipe::NativeMenuContent;
        let mut data = menu();
        data.groups[0].content = Some(vec![
            NativeMenuContent {
                kind: MenuContentKind::Favorites,
                title: "Pinned".into(),
                limit: 2,
            },
            NativeMenuContent {
                kind: MenuContentKind::AppsList,
                title: "Installed".into(),
                limit: 2,
            },
        ]);
        let mut state = MenuState::with_pins(vec!["terminal".into(), "not-in-recipe".into()]);
        state.apps = vec![App {
            action: "desktop:a.desktop".into(),
            name: "Editor".into(),
            search_text: "editor".into(),
            path: "/usr/share/applications/a.desktop".into(),
            category: crate::installed_apps::Category::Other,
        }];
        state.open();
        assert_eq!(state.actions(&data), vec!["terminal", "desktop:a.desktop"]);
        assert_eq!(state.hit(&data, 20.0, 124.0), Some(Hit::Action(0)));
        assert_eq!(state.hit(&data, 20.0, 198.0), Some(Hit::Action(1)));
        assert!(state.toggle_pin(&data));
        assert_eq!(state.actions(&data), vec!["desktop:a.desktop"]);
    }

    #[test]
    fn keyboard_page_and_edge_navigation_remain_in_visible_action_bounds() {
        let mut data = menu();
        data.groups[0].actions = vec![
            "terminal".into(),
            "audio-up".into(),
            "audio-down".into(),
            "lock".into(),
            "wifi-toggle".into(),
            "notifications".into(),
            "logout".into(),
        ];
        let mut state = MenuState::default();
        state.open();
        state.select_edge(&data, true);
        assert_eq!(state.current_action(&data), Some("logout"));
        assert_eq!(state.first_action_row(), 4);
        assert_eq!(state.hit(&data, 15.0, 108.0), Some(Hit::Action(4)));
        state.page_by(&data, -(VISIBLE_ACTIONS as isize));
        assert_eq!(state.current_action(&data), Some("audio-down"));
        state.page_by(&data, -(VISIBLE_ACTIONS as isize));
        assert_eq!(state.current_action(&data), Some("terminal"));
        state.page_by(&data, 100);
        assert_eq!(state.current_action(&data), Some("logout"));
        state.select_edge(&data, false);
        assert_eq!(state.current_action(&data), Some("terminal"));
        state.open_group(1);
        state.select_edge(&data, true);
        assert_eq!(state.current_action(&data), Some("logout"));
    }

    #[test]
    fn keyboard_navigation_safely_handles_empty_saved_view() {
        let data = menu();
        let mut state = MenuState::default();
        state.open();
        state.show_saved();
        state.select_edge(&data, true);
        state.page_by(&data, VISIBLE_ACTIONS as isize);
        state.select_by(&data, -1);
        assert_eq!(state.selected, 0);
        assert_eq!(state.current_action(&data), None);
    }
    #[test]
    fn refreshed_program_catalog_never_dispatches_another_app_by_stale_index() {
        let data = menu();
        let mut state = MenuState::with_pins_and_recents(
            Vec::new(),
            Frequency::ranked(
                &[
                    "desktop:demo-2.desktop".into(),
                    "desktop:removed.desktop".into(),
                ],
                1,
            ),
        );
        state.open();
        state.replace_apps(demo_apps(6));
        state.show_programs();
        assert!(state.search_input("demo"));
        state.selected = 2;
        let action = state.current_action(&data).unwrap().to_owned();

        let mut reordered = demo_apps(6);
        reordered.reverse();
        state.replace_apps(reordered);
        assert_eq!(
            state.current_action(&data),
            Some(action.as_str()),
            "reordering catalog must not retarget Enter"
        );
        assert_eq!(state.selected, 3);

        let mut removed = demo_apps(6);
        removed.retain(|app| app.action != action);
        state.replace_apps(removed);
        assert_eq!(
            state.current_action(&data),
            None,
            "removed selection must not launch a different app"
        );
        assert_eq!(state.selected, 5);
        assert_eq!(
            state.first_action_row(),
            4,
            "an invalid selection must not hide remaining apps"
        );
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("Status: Selected application is no longer available."));
        assert!(
            state.recent_apps().is_empty(),
            "removed and unknown recent IDs are pruned"
        );

        state.select_by(&data, 1);
        assert_eq!(
            state.current_action(&data),
            Some("desktop:demo-0.desktop"),
            "explicit keyboard navigation establishes a fresh selection"
        );
        assert_eq!(
            state.notice, None,
            "fresh focus clears the removed-app error"
        );
        state.select_by(&data, isize::MIN);
        assert!(state.selected < state.actions(&data).len());
    }

    #[test]
    fn search_and_saved_views_show_each_recipe_action_once() {
        let mut data = menu();
        data.groups[1].actions.insert(0, "terminal".to_owned());
        let mut state = MenuState::default();
        state.open();
        state.start_search();
        assert!(state.search_input("terminal"));
        assert_eq!(state.actions(&data), vec!["terminal"]);
        assert_eq!(state.current_action(&data), Some("terminal"));

        state.pins.push("terminal".to_owned());
        state.show_saved();
        assert_eq!(state.actions(&data), vec!["terminal"]);
        assert_eq!(state.current_action(&data), Some("terminal"));
    }

    #[test]
    fn status_is_announced_and_cleared_on_view_transitions_and_close() {
        let data = menu();
        let mut state = MenuState::default();
        state.open();
        state.notice = Some("Unavailable or denied");
        assert!(state
            .accessible_summary(&data, VISIBLE_ACTIONS)
            .contains("Status: Unavailable or denied."));

        state.start_search();
        assert_eq!(state.notice, None);
        state.notice = Some("Control busy");
        state.show_saved();
        assert_eq!(state.notice, None);
        state.notice = Some("Hardware unavailable");
        state.open_group(0);
        assert_eq!(state.notice, None);
        state.notice = Some("Cannot save pins");
        state.show_programs();
        assert_eq!(state.notice, None);
        state.notice = Some("Hardware backend disconnected");
        assert!(state.back());
        assert_eq!(state.notice, None);
        state.close();
        assert_eq!(state.hit(&data, 10.0, 120.0), None);
        state.open();
        assert_eq!(state.notice, None);
    }

    #[test]
    fn keyboard_navigation_extreme_steps_cannot_overflow_or_select_unknown() {
        let data = menu();
        let mut state = MenuState::default();
        state.open();
        state.select_by(&data, isize::MIN);
        assert!(state.selected < state.actions(&data).len());
        state.select_by(&data, isize::MAX);
        assert!(state.selected < state.actions(&data).len());
        state.group_by(&data, isize::MIN);
        assert!(state.group < data.groups.len());
        state.group_by(&data, isize::MAX);
        assert!(state.group < data.groups.len());
    }

    #[test]
    fn restored_recents_only_surface_installed_apps_and_remain_bounded() {
        let mut state = MenuState::with_pins_and_recents(
            Vec::new(),
            Frequency::ranked(
                &[
                    "desktop:removed.desktop".into(),
                    "desktop:demo-1.desktop".into(),
                ],
                1,
            ),
        );
        state.apps = vec![App {
            action: "desktop:demo-1.desktop".into(),
            name: "Editor".into(),
            search_text: "editor".into(),
            path: "/usr/share/applications/demo-1.desktop".into(),
            category: crate::installed_apps::Category::Other,
        }];
        assert_eq!(state.luna_preview_apps(3), vec!["desktop:demo-1.desktop"]);
        assert!(state.record_app_launch("desktop:demo-1.desktop"));
        assert!(!state.record_app_launch("desktop:removed.desktop"));
        assert_eq!(state.recent_apps()[0], "desktop:demo-1.desktop");
    }

    fn v13_luna() -> crate::recipe::PanelStyle {
        crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap()
    }

    fn v13_apps() -> Vec<App> {
        let app = |id: &str, name: &str| App {
            action: format!("desktop:{id}"),
            name: name.into(),
            search_text: name.to_lowercase(),
            path: format!("/usr/share/applications/{id}").into(),
            category: crate::installed_apps::Category::Other,
        };
        vec![
            app("a-editor.desktop", "Editor"),
            app("b-files.desktop", "Files"),
            app("c-music.desktop", "Music"),
            app("d-paint.desktop", "Paint"),
            app("e-sheet.desktop", "Sheet"),
            app("f-term.desktop", "Terminal"),
            app("firefox.desktop", "Firefox"),
            app("g-viewer.desktop", "Viewer"),
            app("thunderbird.desktop", "Thunderbird"),
        ]
    }

    fn lx4_state() -> MenuState {
        use crate::installed_apps::Category as C;
        let app = |id: &str, name: &str, category: C| App {
            action: format!("desktop:{id}"),
            name: name.into(),
            search_text: name.to_lowercase(),
            path: format!("/usr/share/applications/{id}").into(),
            category,
        };
        let mut state = MenuState {
            apps: vec![
                app("notes.desktop", "Notes", C::Accessories),
                app("calc.desktop", "Calculator", C::Accessories),
                app("firefox.desktop", "Firefox", C::Internet),
                app("web.desktop", "Web", C::Internet),
                app("mail.desktop", "Mail", C::Internet),
                app("chess.desktop", "Chess", C::Games),
            ],
            ..MenuState::default()
        };
        state.open();
        state
    }

    #[test]
    fn missing_terminal_and_launcher_grey_their_entries_with_a_reason() {
        let mut state = lx4_state();
        assert!(gated("terminal") && gated("applications") && !gated("settings"));
        assert!(state.action_available("terminal", true));
        assert!(state.action_available("applications", true));
        assert_eq!(state.unavailable_reason("terminal"), None);
        state.helper_gaps = [
            Some("No terminal installed"),
            Some("No application launcher installed"),
        ];
        assert!(!state.action_available("terminal", true));
        assert!(!state.action_available("applications", true));
        assert_eq!(
            state.unavailable_reason("terminal"),
            Some("No terminal installed")
        );
        assert_eq!(
            state.unavailable_reason("applications"),
            Some("No application launcher installed")
        );
        // Both reasons have a German catalog entry (painted and read by AT-SPI).
        for reason in ["No terminal installed", "No application launcher installed"] {
            assert_ne!(
                crate::ui_language::Language::German.tr(reason),
                reason,
                "{reason}"
            );
        }
    }

    #[test]
    fn lx4_default_handler_present_absent_and_uninstalled() {
        let mut state = lx4_state();
        // Configured default (mimeapps.list) wins over the fixed list.
        state.set_start_backends(
            [
                Some("desktop:web.desktop".into()),
                Some("desktop:mail.desktop".into()),
            ],
            Printers::NoPrinters,
        );
        assert_eq!(state.default_app("internet").unwrap().name, "Web");
        assert_eq!(state.default_app("email").unwrap().name, "Mail");
        // No configured default: the fixed preference list applies.
        state.set_start_backends([None, None], Printers::NoPrinters);
        assert_eq!(state.default_app("internet").unwrap().name, "Firefox");
        assert!(state.default_app("email").is_none());
        assert_eq!(
            state.unavailable_reason("email"),
            Some("No e-mail app installed")
        );
        // A configured default that is not installed falls back too.
        state.set_start_backends(
            [Some("desktop:gone.desktop".into()), None],
            Printers::NoCups,
        );
        assert_eq!(state.default_app("internet").unwrap().name, "Firefox");
        // Printers: disabled with the honest reason until a queue + tool exist.
        assert!(!state.action_available("printers", true));
        assert_eq!(
            state.unavailable_reason("printers"),
            Some("No printing service (CUPS) found")
        );
        state.set_start_backends([None, None], Printers::Available);
        assert!(state.action_available("printers", true));
        assert_eq!(state.unavailable_reason("printers"), None);
    }

    #[test]
    fn luna_start_home_end_and_paging_move_the_cascade_columns() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        state.show_programs_cascade();
        let categories = state.program_categories().len();
        assert_eq!(categories, 3);
        assert_eq!(
            state.start_key(menu, StartKey::End),
            Some(StartOutcome::Redraw)
        );
        assert_eq!(state.start.category_row, categories - 1);
        assert!(state.start.category_active);
        state.start_key(menu, StartKey::Home);
        assert_eq!(state.start.category_row, 0);
        state.start_key(menu, StartKey::PageDown);
        assert_eq!(state.start.category_row, categories - 1, "clamped, no wrap");
        state.start_key(menu, StartKey::PageUp);
        assert_eq!(state.start.category_row, 0);
        // Inside the program column the generic list navigation takes over.
        state.start_key(menu, StartKey::Tab);
        assert!(state.start.apps_focused);
        assert_eq!(state.start_key(menu, StartKey::End), None);
        // The Recent Documents cascade has the same jumps.
        assert_eq!(StartKey::PageDown.jump(0, 40), FLYOUT_MAX_ROWS);
        assert_eq!(StartKey::PageDown.jump(30, 40), 39);
        assert_eq!(StartKey::PageUp.jump(3, 40), 0);
        assert_eq!(StartKey::End.jump(0, 0), 0);
    }

    #[test]
    fn lx4_all_programs_cascade_keyboard_order_and_hits() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        // Categories in XP order, only non-empty ones.
        let categories: Vec<_> = state
            .program_categories()
            .into_iter()
            .map(|(category, count)| (category.label(), count))
            .collect();
        assert_eq!(
            categories,
            [("Accessories", 2), ("Games", 1), ("Internet", 3)]
        );
        // Keyboard: select All Programs, Right opens the cascade.
        let all = state
            .actions(menu)
            .iter()
            .position(|action| *action == "applications")
            .unwrap();
        state.selected = all;
        assert_eq!(
            state.start_key(menu, StartKey::Right),
            Some(StartOutcome::Redraw)
        );
        assert!(state.flyout().programs);
        assert_eq!(state.view, View::Programs);
        // Category column: Accessories open, its programs sorted by name.
        assert_eq!(
            state.actions(menu),
            ["desktop:calc.desktop", "desktop:notes.desktop"]
        );
        assert_eq!(
            state.start_key(menu, StartKey::Down),
            Some(StartOutcome::Redraw)
        );
        assert_eq!(state.actions(menu), ["desktop:chess.desktop"]);
        assert_eq!(
            state.start_key(menu, StartKey::Up),
            Some(StartOutcome::Redraw)
        );
        // Right focuses the program column; Up/Down/Enter are generic there.
        assert_eq!(
            state.start_key(menu, StartKey::Right),
            Some(StartOutcome::Redraw)
        );
        assert!(state.flyout().apps_focused);
        assert_eq!(state.start_key(menu, StartKey::Down), None);
        state.select_by(menu, 1);
        assert_eq!(state.current_action(menu), Some("desktop:notes.desktop"));
        assert_eq!(state.start_key(menu, StartKey::Activate), None);
        // Left returns to categories; Escape closes the cascade.
        assert_eq!(
            state.start_key(menu, StartKey::Left),
            Some(StartOutcome::Redraw)
        );
        assert!(!state.flyout().apps_focused);
        assert_eq!(
            state.start_key(menu, StartKey::Escape),
            Some(StartOutcome::Redraw)
        );
        assert_eq!(state.view, View::Groups);
        assert!(!state.flyout().programs);

        // Geometry: categories over the right column, programs beside it,
        // bottom-anchored at the All Programs tile; everything hit-tested.
        state.show_programs_cascade();
        let columns = state.flyout_columns(menu);
        assert_eq!(columns.len(), 2);
        assert_eq!(
            (columns[0].x, columns[0].width),
            (COLUMNS_SPLIT, FLYOUT_WIDTH)
        );
        assert_eq!(
            columns[0].y + columns[0].height(),
            START_ALL_PROGRAMS_Y + START_ALL_PROGRAMS_HEIGHT
        );
        assert_eq!(columns[1].x, COLUMNS_SPLIT + FLYOUT_WIDTH);
        assert_eq!(columns[1].y, columns[0].y);
        assert_eq!(
            state.start_logical_width(menu),
            COLUMNS_SPLIT + 2 * FLYOUT_WIDTH
        );
        let (rx, ry, _, rh) = columns[0].row_rect(1);
        let hit = state.start_hit(menu, f64::from(rx + 10), f64::from(ry + rh / 2));
        assert_eq!(hit, Some(Hit::Flyout(0, 1)));
        assert!(state.hover_flyout(menu, 0, 1));
        assert_eq!(state.actions(menu), ["desktop:chess.desktop"]);
        let columns = state.flyout_columns(menu);
        let (px, py, _, ph) = columns[1].row_rect(0);
        assert_eq!(
            state.start_hit(menu, f64::from(px + 5), f64::from(py + ph / 2)),
            Some(Hit::Flyout(1, 0))
        );
        assert_eq!(
            state.flyout_activation(menu, 1, 0),
            Some(StartOutcome::Launch("desktop:chess.desktop".into()))
        );
        // The base menu stays clickable under the cascade, by Groups index.
        assert!(matches!(
            state.start_hit(menu, 20.0, 70.0),
            Some(Hit::StartBase(0))
        ));
        // Typing filters into one program column (same editable view).
        assert!(state.keyboard_text("f", false, false));
        let columns = state.flyout_columns(menu);
        assert_eq!(columns.len(), 1);
        assert!(columns[0]
            .rows
            .contains(&FlyoutRow::App("desktop:firefox.desktop")));
    }

    #[test]
    fn start_pins_installed_apps_into_the_pinned_area_and_unpins_them() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.replace_apps(demo_apps(6));
        state.open();
        // Fixed recipe pins cannot be turned into user pins.
        state.selected = 0;
        assert!(!state.toggle_pin(menu));
        // Pin an installed app that is shown in the Frequent shelf.
        let start = menu.start.as_ref().unwrap();
        let before = state.start_pinned_actions(start).len();
        let frequent = state
            .start_sections_for_paint(menu, start)
            .into_iter()
            .find(|section| section.kind == MenuContentKind::Frequent)
            .unwrap()
            .items[0]
            .index;
        state.selected = frequent;
        let app = state.current_action(menu).unwrap().to_owned();
        assert!(state.toggle_pin(menu));
        assert_eq!(state.pins, [app.clone()]);
        let pinned = state.start_pinned_actions(start);
        assert_eq!(pinned.len(), before + 1);
        assert_eq!(pinned.last(), Some(&app.as_str()));
        // It moved out of Frequent and into the Pinned section.
        let sections = state.start_sections_for_paint(menu, start);
        let in_pinned = sections
            .iter()
            .find(|section| section.kind == MenuContentKind::Pinned)
            .unwrap();
        assert!(in_pinned.items.iter().any(|tile| tile.action == app));
        let in_frequent = sections
            .iter()
            .find(|section| section.kind == MenuContentKind::Frequent)
            .unwrap();
        assert!(!in_frequent.items.iter().any(|tile| tile.action == app));
        // Unpin through the pinned tile.
        let pinned_index = in_pinned
            .items
            .iter()
            .find(|tile| tile.action == app)
            .unwrap()
            .index;
        state.selected = pinned_index;
        assert!(state.toggle_pin(menu));
        assert!(state.pins.is_empty());
        // An uninstalled pin is hidden, not shown as a dead row.
        state.pins.push("desktop:gone.desktop".into());
        assert_eq!(state.start_pinned_actions(start).len(), before);
    }

    #[test]
    fn a_dropped_desktop_file_pins_only_a_discovered_app_within_the_budget() {
        let style = v13_luna();
        let luna = style.menu.as_ref().unwrap();
        let start = luna.start.as_ref().unwrap();
        let mut state = MenuState::default();
        state.replace_apps(demo_apps(3));
        let id = state.apps[0].action.clone();
        assert_eq!(state.pin_installed_app(luna, &id), PinOutcome::Pinned);
        assert_eq!(state.pins, [id.clone()]);
        assert_eq!(
            state.pin_installed_app(luna, &id),
            PinOutcome::AlreadyPinned
        );
        assert_eq!(state.pins.len(), 1, "no duplicate");
        assert_eq!(
            state.pin_installed_app(luna, "desktop:gone.desktop"),
            PinOutcome::NotInstalled
        );
        assert_eq!(
            state.pin_installed_app(luna, "terminal"),
            PinOutcome::NotInstalled,
            "a recipe action is not an installed app"
        );
        // The recipe's Pinned budget is a hard limit.
        state.pins.clear();
        let free = start.pinned_limit.saturating_sub(start.pinned.len());
        state.replace_apps(demo_apps(free + 2));
        let ids: Vec<String> = state.apps.iter().map(|app| app.action.clone()).collect();
        for id in ids.iter().take(free.min(MAX_PINS)) {
            assert_eq!(state.pin_installed_app(luna, id), PinOutcome::Pinned);
        }
        assert_eq!(state.pin_installed_app(luna, &ids[free]), PinOutcome::Full);
        // A classic (non-Start) menu has no Pinned area to add to.
        let mut classic = MenuState::default();
        classic.replace_apps(demo_apps(1));
        let id = classic.apps[0].action.clone();
        assert_eq!(
            classic.pin_installed_app(&menu(), &id),
            PinOutcome::Unsupported
        );
    }

    #[test]
    fn start_pins_stop_at_the_recipe_pinned_budget() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let start = menu.start.as_ref().unwrap();
        let mut state = MenuState::default();
        state.replace_apps(demo_apps(6));
        state.open();
        state.show_programs();
        let spare = start.pinned_limit - start.pinned.len();
        let mut pinned = 0;
        for index in 0..6 {
            state.selected = index;
            if state.toggle_pin(menu) {
                pinned += 1;
            }
        }
        assert_eq!(pinned, spare);
        assert_eq!(state.pins.len(), spare);
    }

    #[test]
    fn cascade_opens_only_after_the_xp_hover_delay_and_cancels_on_leave() {
        let t0 = Instant::now();
        let mut state = MenuState::default();
        state.open();
        assert_eq!(state.hover_deadline(), None);
        assert!(state.hover_cascade_anchor(Some(Cascade::Programs), t0));
        assert_eq!(state.hover_deadline(), Some(t0 + CASCADE_OPEN_DELAY));
        // Motion on the same anchor must not restart the delay.
        assert!(
            !state.hover_cascade_anchor(Some(Cascade::Programs), t0 + Duration::from_millis(300))
        );
        assert_eq!(state.hover_deadline(), Some(t0 + CASCADE_OPEN_DELAY));
        // Too early: nothing opens.
        assert_eq!(state.take_hover_due(t0 + Duration::from_millis(399)), None);
        // Due: opens once, then is consumed.
        assert_eq!(
            state.take_hover_due(t0 + CASCADE_OPEN_DELAY),
            Some(Cascade::Programs)
        );
        assert_eq!(state.take_hover_due(t0 + CASCADE_OPEN_DELAY), None);
        // A diagonal pass over another row cancels, and a new anchor restarts.
        assert!(state.hover_cascade_anchor(Some(Cascade::Recent), t0));
        assert!(state.hover_cascade_anchor(None, t0 + Duration::from_millis(100)));
        assert_eq!(state.take_hover_due(t0 + Duration::from_secs(5)), None);
        assert!(state.hover_cascade_anchor(Some(Cascade::Programs), t0));
        assert!(state.hover_cascade_anchor(Some(Cascade::Recent), t0 + Duration::from_millis(200)));
        assert_eq!(
            state.hover_deadline(),
            Some(t0 + Duration::from_millis(200) + CASCADE_OPEN_DELAY)
        );
        // Closing the menu drops a pending open.
        state.close();
        assert_eq!(state.hover_deadline(), None);
    }

    #[test]
    fn hover_due_after_the_cascade_was_clicked_open_keeps_the_typed_filter() {
        // Regression: the hover delay armed by the pointer resting on All
        // Programs outlived a click that opened the same cascade; when it
        // fired after an input method committed text, the reopen cleared
        // the filter (`show_programs` resets the query).
        let t0 = Instant::now();
        let mut state = MenuState::default();
        state.open();
        assert!(state.hover_cascade_anchor(Some(Cascade::Programs), t0));
        state.show_programs_cascade_pointer();
        let mut pending = Pending::default();
        pending.commit(Some("日本界".into()));
        assert!(state.apply_ime(&pending));
        assert_eq!(state.search, "日本界");
        assert_eq!(state.take_hover_due(t0 + CASCADE_OPEN_DELAY), None);
        assert_eq!(state.hover_deadline(), None, "the stale hover is consumed");
        assert_eq!(state.search, "日本界");
        assert_eq!(state.displayed_query(), "日本界");
        // An unopened cascade still opens when its delay elapses.
        state.back();
        assert!(state.hover_cascade_anchor(Some(Cascade::Programs), t0));
        assert_eq!(
            state.take_hover_due(t0 + CASCADE_OPEN_DELAY),
            Some(Cascade::Programs)
        );
    }

    #[test]
    fn an_already_open_cascade_has_no_pending_hover_open() {
        let t0 = Instant::now();
        let mut state = MenuState::default();
        state.open();
        state.show_programs_cascade();
        assert!(!state.hover_cascade_anchor(Some(Cascade::Programs), t0));
        assert_eq!(state.hover_deadline(), None);
        // Another anchor still waits for its own delay.
        assert!(state.hover_cascade_anchor(Some(Cascade::Recent), t0));
    }

    #[test]
    fn start_tab_moves_between_columns_and_between_cascade_columns() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.replace_apps(demo_apps(3));
        state.open();
        state.selected = 0;
        let split = |state: &MenuState| {
            let tile = state
                .start_tiles(menu)
                .into_iter()
                .find(|tile| tile.index == state.selected)
                .unwrap();
            tile.x >= COLUMNS_SPLIT
        };
        assert!(!split(&state));
        assert_eq!(
            state.start_key(menu, StartKey::Tab),
            Some(StartOutcome::Redraw)
        );
        assert!(split(&state), "Tab lands in the right column");
        let right = state.selected;
        state.start_key(menu, StartKey::Tab);
        assert!(!split(&state), "Tab again returns to the left column");
        assert_eq!(state.selected, 0);
        assert_ne!(right, 0);
        // Inside the All Programs cascade Tab switches category/program column.
        state.show_programs_cascade();
        assert!(!state.start.apps_focused);
        state.start_key(menu, StartKey::Tab);
        assert!(state.start.apps_focused);
        state.start_key(menu, StartKey::Tab);
        assert!(!state.start.apps_focused);
    }

    #[test]
    fn start_keyboard_arrows_enter_and_escape_walk_the_cascade_end_to_end() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.replace_apps(demo_apps(3));
        state.open();
        // Select All Programs, open the cascade with Right.
        let all = state
            .start_tiles(menu)
            .into_iter()
            .find(|tile| tile.action == "applications")
            .unwrap()
            .index;
        state.selected = all;
        state.start_key(menu, StartKey::Right);
        assert!(state.cascade_open());
        // Right focuses the programs column; Enter (generic path) launches.
        state.start_key(menu, StartKey::Right);
        assert!(state.start.apps_focused);
        assert_eq!(state.current_action(menu), Some("desktop:demo-0.desktop"));
        state.start_key(menu, StartKey::Down);
        // Escape closes one level at a time.
        state.start_key(menu, StartKey::Escape);
        assert!(state.cascade_open());
        state.start_key(menu, StartKey::Escape);
        assert!(!state.cascade_open());
        // Typing filters installed apps and Enter on the result launches it.
        assert!(state.keyboard_text("app 2", false, false));
        assert_eq!(state.current_action(menu), Some("desktop:demo-2.desktop"));
    }

    /// Accessibility (keyboard): every item of the Luna Start menu (both
    /// columns, All Programs, the session actions) can be selected with
    /// arrows and Tab alone, and each cascade level can be left with Escape.
    #[test]
    fn every_luna_start_item_is_reachable_from_the_keyboard_alone() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.replace_apps(demo_apps(3));
        state.open();
        let wanted: std::collections::BTreeSet<String> = state
            .start_tiles(menu)
            .iter()
            .map(|tile| tile.action.to_owned())
            .collect();
        assert!(
            wanted.len() >= 8,
            "the Luna Start menu has both columns: {wanted:?}"
        );
        let mut reached = std::collections::BTreeSet::new();
        // Walk each column with Down, then Tab to the other one, twice over.
        for _column in 0..2 {
            for _ in 0..wanted.len() + 2 {
                if let Some(action) = state.current_action(menu) {
                    reached.insert(action.to_owned());
                }
                state.select_by(menu, 1);
            }
            state.start_key(menu, StartKey::Tab);
        }
        let missing: Vec<_> = wanted.difference(&reached).collect();
        assert!(
            missing.is_empty(),
            "Start items the keyboard cannot reach: {missing:?}"
        );
        // Up walks back the same way, and Escape always leaves the cascade.
        let before = state.current_action(menu).map(str::to_owned);
        state.select_by(menu, -1);
        state.select_by(menu, 1);
        assert_eq!(state.current_action(menu).map(str::to_owned), before);
        state.selected = state
            .start_tiles(menu)
            .into_iter()
            .find(|tile| tile.action == "applications")
            .unwrap()
            .index;
        state.start_key(menu, StartKey::Right);
        assert!(state.cascade_open());
        for _ in 0..4 {
            state.start_key(menu, StartKey::Escape);
        }
        assert!(!state.cascade_open(), "Escape leaves every cascade level");
    }

    #[test]
    fn romanian_session_paints_every_start_menu_entry_in_romanian() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState {
            language: Language::Romanian,
            ..MenuState::default()
        };
        for action in [
            "applications",
            "settings",
            "help",
            "run",
            "documents",
            "computer",
            "pictures",
            "music",
            "notifications",
            "recent-documents",
            "printers",
            "search",
            "turn-off",
            "log-off",
        ] {
            let english = state.english_label(menu, action, true).to_owned();
            assert_ne!(state.visible_label(menu, action, true), english, "{action}");
        }
        assert_eq!(
            state.visible_label(menu, "settings", true),
            "Panou de control"
        );
        // Installed app names are never translated.
        state.replace_apps(demo_apps(1));
        assert_eq!(
            state.visible_label(menu, "desktop:demo-0.desktop", true),
            "Demo App 0"
        );
    }

    #[test]
    fn german_session_paints_xp_german_start_labels_and_categories() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState {
            language: Language::German,
            ..MenuState::default()
        };
        assert_eq!(
            state.visible_label(menu, "applications", true),
            "Alle Programme"
        );
        assert_eq!(state.visible_label(menu, "log-off", true), "Abmelden");
        assert_eq!(state.visible_label(menu, "turn-off", true), "Ausschalten");
        assert_eq!(
            state.visible_label(menu, "settings", true),
            "Systemsteuerung"
        );
        assert_eq!(state.category_label(Category::Accessories), "Zubeh\u{f6}r");
        assert_eq!(state.ui("Lock", "Sperren"), "Sperren");
        // Installed app names are never translated.
        state.replace_apps(demo_apps(1));
        assert_eq!(
            state.visible_label(menu, "desktop:demo-0.desktop", true),
            "Demo App 0"
        );
        // English stays the default and the fallback.
        state.language = Language::English;
        assert_eq!(
            state.visible_label(menu, "applications", true),
            "All Programs"
        );
        assert_eq!(state.visible_label(menu, "log-off", true), "Log Off");
        assert_eq!(state.category_label(Category::Games), "Games");
    }

    #[test]
    fn lx4_recent_documents_flyout_keyboard_and_honest_empty_state() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        let xbel = "<xbel><bookmark href=\"file:///d/old.txt\" visited=\"2026-01-01T00:00:00Z\"/><bookmark href=\"file:///d/new.txt\" visited=\"2026-02-01T00:00:00Z\"/></xbel>";
        state.show_recent_from(Recent::Items(recent_documents::parse(xbel).unwrap()));
        let columns = state.flyout_columns(menu);
        assert_eq!(columns[0].kind, FlyoutKind::Recent);
        assert_eq!(columns[0].x, WIDTH);
        assert_eq!(
            state.start_key(menu, StartKey::Down),
            Some(StartOutcome::Redraw)
        );
        assert_eq!(
            state.start_key(menu, StartKey::Activate),
            Some(StartOutcome::Open("file:///d/old.txt".into()))
        );
        assert_eq!(
            state.start_key(menu, StartKey::Left),
            Some(StartOutcome::Redraw)
        );
        assert!(!state.flyout().recent);
        // Missing/refused list: a non-interactive note, never a fake entry.
        state.show_recent_from(Recent::Unavailable("No recent documents"));
        let columns = state.flyout_columns(menu);
        assert_eq!(columns[0].rows, [FlyoutRow::Note("No recent documents")]);
        let (rx, ry, _, _) = columns[0].row_rect(0);
        assert_eq!(
            state.start_hit(menu, f64::from(rx + 4), f64::from(ry + 4)),
            Some(Hit::FlyoutBlank)
        );
        assert_eq!(
            state.start_key(menu, StartKey::Activate),
            Some(StartOutcome::Redraw)
        );
    }

    #[test]
    fn lx4_surface_geometry_per_size_and_scale() {
        // Base sizes per output (unchanged contract) and the cascade growth.
        for (output, base) in [
            ((1024, 768), (400, 380)),
            ((1366, 768), (480, 456)),
            ((1920, 1080), (560, 532)),
            ((1536, 864), (480, 456)), // 1920x1080 at 1.25x
        ] {
            assert_eq!(fitted_luna_size(output.0, output.1, 30), base, "{output:?}");
            let s = f64::from(base.1) / f64::from(HEIGHT);
            let wide = start_surface_size(base, WIDTH + FLYOUT_WIDTH, output.0 - 8);
            assert_eq!(wide.1, base.1);
            assert_eq!(wide.0, (f64::from(WIDTH + FLYOUT_WIDTH) * s).round() as u32);
            // Same logical point at every size (uniform scale from height).
            let logical = start_input_coords((100.0 * s, 200.0 * s), wide);
            assert!((logical.0 - 100.0).abs() < 1e-9 && (logical.1 - 200.0).abs() < 1e-9);
        }
        // A narrow output never grants more than it has; cascades shift left.
        assert_eq!(start_surface_size((400, 380), 470, 420), (420, 380));
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        state.show_recent_from(Recent::Unavailable("No recent documents"));
        state.set_start_viewport(336);
        let column = &state.flyout_columns(menu)[0];
        assert_eq!(column.x + column.width, 336);
    }

    #[test]
    fn v13_start_bridge_tiles_are_bounded_ordered_and_hit_tested() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState {
            apps: v13_apps(),
            ..MenuState::default()
        };
        state.open();
        let sections = state.composed_sections(menu).unwrap();
        let kinds: Vec<_> = sections.iter().map(|section| section.kind).collect();
        assert_eq!(
            kinds,
            [
                MenuContentKind::Pinned,
                MenuContentKind::Frequent,
                MenuContentKind::Actions,
                MenuContentKind::Actions,
                MenuContentKind::Actions,
                MenuContentKind::Actions,
            ]
        );
        let tiles: Vec<_> = sections
            .iter()
            .flat_map(|section| section.items.iter())
            .collect();
        // Keyboard order = painted order = AT-SPI order; indices are dense.
        assert!(tiles
            .iter()
            .enumerate()
            .all(|(index, tile)| tile.index == index));
        let order: Vec<&str> = tiles.iter().map(|tile| tile.action).collect();
        assert_eq!(&order[..2], ["internet", "email"]);
        // Frequent never repeats the apps behind Internet / E-mail.
        assert_eq!(
            &order[2..8],
            [
                "desktop:a-editor.desktop",
                "desktop:b-files.desktop",
                "desktop:c-music.desktop",
                "desktop:d-paint.desktop",
                "desktop:e-sheet.desktop",
                "desktop:f-term.desktop",
            ]
        );
        assert_eq!(order[8], "applications");
        assert_eq!(
            &order[9..],
            [
                "documents",
                "recent-documents",
                "pictures",
                "music",
                "computer",
                "settings",
                "printers",
                "notifications",
                "help",
                "search",
                "run",
            ]
        );
        assert!(!order.contains(&"log-off") && !order.contains(&"turn-off"));
        for (index, tile) in tiles.iter().enumerate() {
            let right = tile.x >= COLUMNS_SPLIT;
            assert!(
                tile.y >= 44 && tile.y + tile.height <= LUNA_FOOTER_Y,
                "{}",
                tile.action
            );
            assert!(tile.x + tile.width <= if right { WIDTH } else { COLUMNS_SPLIT });
            for other in &tiles[index + 1..] {
                let overlap = tile.x < other.x + other.width
                    && other.x < tile.x + tile.width
                    && tile.y < other.y + other.height
                    && other.y < tile.y + tile.height;
                assert!(!overlap, "{} overlaps {}", tile.action, other.action);
            }
            let centre = (
                f64::from(tile.x + tile.width / 2),
                f64::from(tile.y + tile.height / 2),
            );
            assert_eq!(
                state.hit(menu, centre.0, centre.1),
                Some(Hit::Action(index))
            );
        }
        // All Programs keeps the v12 footer-adjacent hit rectangle.
        let all = tiles
            .iter()
            .find(|tile| tile.action == "applications")
            .unwrap();
        assert_eq!((all.y, all.height), (START_ALL_PROGRAMS_Y, 28));
        // Right blocks are separated; their section tops are the rule lines.
        let right: Vec<_> = sections.iter().filter(|s| s.x >= COLUMNS_SPLIT).collect();
        for pair in right.windows(2) {
            let last = pair[0].items.last().unwrap();
            let next = pair[1].items.first().unwrap();
            assert!(last.y + last.height <= pair[1].top && pair[1].top + 2 <= next.y);
        }
        assert_eq!(
            right
                .iter()
                .map(|section| section.title)
                .collect::<Vec<_>>(),
            ["My Places", "System", "Help"]
        );
        // Horizontal navigation still crosses between the two columns.
        state.selected = 0;
        state.horizontal_by(menu, 1);
        assert_eq!(state.current_action(menu), Some("recent-documents"));
        state.horizontal_by(menu, -1);
        assert_eq!(state.current_action(menu), Some("internet"));
    }

    #[test]
    fn v13_start_actions_are_real_or_honestly_unavailable() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState {
            apps: v13_apps(),
            ..MenuState::default()
        };
        assert_eq!(
            state.default_app("internet").map(|app| app.action.as_str()),
            Some("desktop:firefox.desktop")
        );
        assert_eq!(
            state.default_app("email").map(|app| app.action.as_str()),
            Some("desktop:thunderbird.desktop")
        );
        assert_eq!(state.visible_label(menu, "internet", true), "Internet");
        assert_eq!(state.visible_label(menu, "settings", true), "Control Panel");
        for pending in START_PENDING_ACTIONS {
            assert!(!state.action_available(pending, true), "{pending}");
            assert!(state.visible_label(menu, pending, true).ends_with("(N/A)"));
        }
        // LX3: Turn Off always opens its dialog; the dialog shows real state.
        assert!(!START_PENDING_ACTIONS.contains(&"turn-off"));
        assert!(state.action_available("turn-off", false));
        assert_eq!(
            state.visible_label(menu, "turn-off", true),
            "Turn Off Computer"
        );
        // v13 Start footer: Lock / Log Off / Turn Off Computer, no Close.
        for (x, expected) in [
            (45.0, Some(Hit::FooterLock)),
            (86.0, Some(Hit::FooterLogout)),
            (138.0, Some(Hit::FooterLogout)),
            (166.0, None),
            (172.0, Some(Hit::FooterTurnOff)),
            (275.0, Some(Hit::FooterTurnOff)),
            (315.0, None),
        ] {
            assert_eq!(luna_footer_hit(menu, x, 290.0), expected, "x={x}");
        }
        assert!(state.action_available("search", true));
        assert!(state.action_available("network", true));
        assert!(state.action_available("log-off", true));
        assert!(!state.action_available("log-off", false));
        // LX4: full XP names; a disabled entry is greyed with a real reason.
        assert_eq!(state.visible_label(menu, "log-off", false), "Log Off");
        // No browser or mail client installed: no guessed command, just N/A.
        state.apps.retain(|app| {
            !BROWSER_APPS.contains(&app.action.as_str())
                && !MAIL_APPS.contains(&app.action.as_str())
        });
        assert!(state.default_app("internet").is_none());
        assert!(!state.action_available("email", true));
        assert_eq!(state.visible_label(menu, "internet", true), "Internet");
        assert_eq!(
            state.unavailable_reason("internet"),
            Some("No web browser installed")
        );
        assert_eq!(
            state.unavailable_reason("email"),
            Some("No e-mail app installed")
        );
        // The fixed pinned rows stay in place (disabled), and frequent fills
        // from discovered apps only.
        state.open();
        let order = state.actions(menu);
        assert_eq!(&order[..2], ["internet", "email"]);
        assert_eq!(order[2], "desktop:a-editor.desktop");
        // Search lists footer actions by their real names.
        assert_eq!(action_label("turn-off"), "Turn Off Computer");
        assert_eq!(action_label("recent-documents"), "My Recent Documents");
        // Unrelated rices never acquire v13 behaviour.
        let legacy = crate::recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        assert!(legacy.menu.as_ref().unwrap().start.is_none());
    }

    #[test]
    fn v13_start_bridge_without_apps_reserves_rows_and_drops_none() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        let sections = state.composed_sections(menu).unwrap();
        assert_eq!(sections[0].items.len(), 2);
        assert!(sections[1].items.is_empty());
        assert_eq!(sections[1].kind, MenuContentKind::Frequent);
        assert_eq!(state.actions(menu).len(), 2 + 1 + 11);
    }

    fn two_documents() -> Recent {
        let xbel = "<xbel><bookmark href=\"file:///d/old.txt\" visited=\"2026-01-01T00:00:00Z\"/><bookmark href=\"file:///d/new%20notes.txt\" visited=\"2026-02-01T00:00:00Z\"/></xbel>";
        Recent::Items(recent_documents::parse(xbel).unwrap())
    }

    fn tile_index(state: &MenuState, menu: &NativeMenu, action: &str) -> usize {
        state
            .start_tiles(menu)
            .into_iter()
            .find(|tile| tile.action == action)
            .map(|tile| tile.index)
            .unwrap_or_else(|| panic!("{action} tile"))
    }

    #[test]
    fn xp_structure_only_recent_documents_cascades_and_places_are_direct_links() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        // My Documents / Pictures / Music / Computer and Control Panel have no
        // submenu: Right is not consumed and nothing cascades.
        for action in ["documents", "pictures", "music", "computer", "settings"] {
            state.close_flyouts();
            state.selected = tile_index(&state, menu, action);
            assert_eq!(state.start_key(menu, StartKey::Right), None, "{action}");
            assert!(!state.cascade_open(), "{action}");
            assert!(state.flyout_columns(menu).is_empty(), "{action}");
        }
        // Enter on a link is not consumed either: the generic path launches it.
        state.selected = tile_index(&state, menu, "documents");
        assert_eq!(state.start_key(menu, StartKey::Activate), None);
        // Only My Recent Documents is a flyout, opened beside its own tile.
        state.selected = tile_index(&state, menu, "recent-documents");
        state.set_search_documents(two_documents());
        assert_eq!(
            state.start_key(menu, StartKey::Right),
            Some(StartOutcome::Redraw)
        );
        let columns = state.flyout_columns(menu);
        assert_eq!(columns.len(), 1);
        assert_eq!(columns[0].kind, FlyoutKind::Recent);
        assert_eq!(columns[0].x, WIDTH);
        // Hover cascades exist only for All Programs and Recent Documents.
        let now = Instant::now();
        let mut hovered = lx4_state();
        assert!(hovered.hover_cascade_anchor(Some(Cascade::Recent), now));
        assert_eq!(
            hovered.take_hover_due(now + CASCADE_OPEN_DELAY),
            Some(Cascade::Recent)
        );
        // Pointer hover over a plain link starts no cascade at all.
        assert!(!hovered.hover_cascade_anchor(None, now));
    }

    #[test]
    fn recent_documents_flyout_opens_the_chosen_document() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        state.show_recent_from(two_documents());
        let columns = state.flyout_columns(menu);
        let (rx, ry, _, _) = columns[0].row_rect(1);
        assert_eq!(
            state.start_hit(menu, f64::from(rx + 4), f64::from(ry + 4)),
            Some(Hit::Flyout(0, 1))
        );
        assert_eq!(
            state.flyout_activation(menu, 0, 1),
            Some(StartOutcome::Open("file:///d/old.txt".into()))
        );
        assert_eq!(
            state.start_key(menu, StartKey::Escape),
            Some(StartOutcome::Redraw)
        );
        assert!(!state.cascade_open());
    }

    #[test]
    fn pictures_and_music_say_why_when_their_folder_is_missing() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        assert_eq!(state.unavailable_reason("pictures"), None);
        assert!(state.action_available("pictures", true));
        state.set_places([false, true]);
        assert_eq!(
            state.unavailable_reason("pictures"),
            Some("No Pictures folder")
        );
        assert!(!state.action_available("pictures", true));
        assert!(state.action_available("music", true));
        state.set_places([true, false]);
        assert_eq!(state.unavailable_reason("music"), Some("No Music folder"));
        assert!(!state.action_available("music", true));
        // The tiles stay where they are (no reflow, no hidden entry).
        assert!(state.start_tiles(menu).iter().any(|t| t.action == "music"));
    }

    #[test]
    fn pointer_open_hides_the_selection_until_hover_or_a_key() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        // Keyboard / default opening keeps the selection (unchanged walk).
        assert!(!state.selection_hidden);
        state.hide_selection();
        assert!(state.selection_hidden);
        // The walk itself is identical: index 0 is still current, so one Down
        // lands on index 1 exactly as before.
        assert_eq!(state.selected, 0);
        state.select_by(menu, 1);
        assert!(!state.selection_hidden);
        assert_eq!(state.selected, 1);
        // Start keys, Home/End and re-opening each reset it correctly.
        state.hide_selection();
        state.start_key(menu, StartKey::Tab);
        assert!(!state.selection_hidden);
        state.hide_selection();
        state.select_edge(menu, true);
        assert!(!state.selection_hidden);
        state.hide_selection();
        state.reveal_selection();
        assert!(!state.selection_hidden);
        state.hide_selection();
        state.open();
        assert!(!state.selection_hidden);
    }

    #[test]
    fn all_programs_opens_no_category_until_hover_click_or_key() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        state.show_programs_cascade_pointer();
        let columns = state.flyout_columns(menu);
        assert_eq!(columns.len(), 1, "only the category column");
        assert_eq!(columns[0].kind, FlyoutKind::Categories);
        assert_eq!(columns[0].selected, None, "no highlighted row");
        // Hover opens that category and highlights it.
        assert!(state.hover_flyout(menu, 0, 1));
        let columns = state.flyout_columns(menu);
        assert_eq!(columns.len(), 2);
        assert_eq!(columns[0].selected, Some(1));
        assert_eq!(columns[1].kind, FlyoutKind::Programs);
        // Hovering the same row again is not a change.
        assert!(!state.hover_flyout(menu, 0, 1));
        // A click on a category row also opens it.
        let mut clicked = lx4_state();
        clicked.show_programs_cascade_pointer();
        assert_eq!(
            clicked.flyout_activation(menu, 0, 0),
            Some(StartOutcome::Redraw)
        );
        assert_eq!(clicked.flyout_columns(menu).len(), 2);
        assert!(clicked.flyout().apps_focused);
        // The first Up/Down only lands on the first category.
        let mut keyed = lx4_state();
        keyed.show_programs_cascade_pointer();
        assert_eq!(
            keyed.start_key(menu, StartKey::Down),
            Some(StartOutcome::Redraw)
        );
        assert_eq!(keyed.flyout_columns(menu)[0].selected, Some(0));
        keyed.start_key(menu, StartKey::Down);
        assert_eq!(keyed.flyout_columns(menu)[0].selected, Some(1));
        // Right from a rowless cascade enters the first category's programs.
        let mut right = lx4_state();
        right.show_programs_cascade_pointer();
        right.start_key(menu, StartKey::Right);
        assert!(right.flyout().apps_focused);
        assert_eq!(right.flyout_columns(menu).len(), 2);
        // Leaving the anchor never leaves a stray open category behind.
        let mut left = lx4_state();
        left.show_programs_cascade_pointer();
        assert!(!left.flyout().category_active);
    }

    #[test]
    fn keyboard_all_programs_walk_is_unchanged() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        for key in [StartKey::Right, StartKey::Activate] {
            let mut state = lx4_state();
            state.selected = tile_index(&state, menu, "applications");
            assert_eq!(
                state.start_key(menu, key),
                Some(StartOutcome::Redraw),
                "{key:?}"
            );
            // As before: first category highlighted and its programs shown.
            let columns = state.flyout_columns(menu);
            assert_eq!(columns.len(), 2, "{key:?}");
            assert_eq!(columns[0].selected, Some(0));
            assert!(!state.flyout().apps_focused);
            // Down moves the category (programs follow), Right focuses them,
            // Left returns to the categories, Escape closes the cascade.
            state.start_key(menu, StartKey::Down);
            assert_eq!(state.flyout_columns(menu)[0].selected, Some(1));
            state.start_key(menu, StartKey::Right);
            assert!(state.flyout().apps_focused);
            state.start_key(menu, StartKey::Left);
            assert!(!state.flyout().apps_focused);
            state.start_key(menu, StartKey::Escape);
            assert!(!state.cascade_open());
        }
    }

    #[test]
    fn right_column_is_wider_and_the_left_column_keeps_its_rows() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let state = lx4_state();
        assert_eq!(COLUMNS_SPLIT, 136);
        let tiles = state.start_tiles(menu);
        let right: Vec<_> = tiles.iter().filter(|t| t.x >= COLUMNS_SPLIT).collect();
        let left: Vec<_> = tiles.iter().filter(|t| t.x < COLUMNS_SPLIT).collect();
        assert!(right.len() >= 8 && left.len() >= 4);
        for tile in &right {
            // 174 px (was 140, then 160): XP's longest German label fits.
            assert_eq!(tile.width, 174, "{}", tile.action);
            assert!(tile.x + tile.width <= WIDTH - 4);
        }
        for tile in &left {
            assert!(tile.x + tile.width <= COLUMNS_SPLIT - 8, "{}", tile.action);
            assert!(tile.width >= 120, "{}", tile.action);
        }
    }

    #[test]
    fn search_covers_programs_actions_and_recent_documents_and_says_so() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        state.set_search_documents(two_documents());
        state.start_search();
        state.search_input("notes");
        // The installed program first, then the recent document.
        assert_eq!(
            state.actions(menu),
            ["desktop:notes.desktop", "file:///d/new%20notes.txt"]
        );
        assert_eq!(state.label("file:///d/new%20notes.txt"), "new notes.txt");
        assert!(state.search_document("file:///d/new%20notes.txt").is_some());
        assert!(state.search_document("file:///etc/passwd").is_none());
        // Documents are never pinnable.
        state.selected = 1;
        assert!(!state.toggle_pin(menu));
        // No match, no invented entry.
        state.search_input("zzz");
        assert!(state.actions(menu).is_empty());
        // The scope is stated in the session language.
        assert_eq!(
            state.search_scope()[0],
            "Searches programs, menu actions and recent documents."
        );
        state.language = Language::German;
        assert!(state.search_scope()[0].starts_with("Durchsucht Programme"));
        assert!(state.search_scope()[1].contains("Festplatte"));
    }

    #[test]
    fn search_ignores_an_unreadable_recent_list_and_bounds_documents() {
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let mut state = lx4_state();
        state.set_search_documents(Recent::Unavailable("No recent documents"));
        state.start_search();
        state.search_input("notes");
        assert_eq!(state.actions(menu), ["desktop:notes.desktop"]);
        let mut xbel = String::from("<xbel>");
        for index in 0..12 {
            xbel.push_str(&format!(
                "<bookmark href=\"file:///d/report{index}.txt\" visited=\"2026-01-{:02}T00:00:00Z\"/>",
                index + 1
            ));
        }
        xbel.push_str("</xbel>");
        let mut state = lx4_state();
        state.set_search_documents(Recent::Items(recent_documents::parse(&xbel).unwrap()));
        state.start_search();
        state.search_input("report");
        let hits = state
            .actions(menu)
            .into_iter()
            .filter(|action| action.starts_with("file:///"))
            .count();
        assert_eq!(hits, SEARCH_DOCUMENT_LIMIT);
    }

    #[test]
    fn session_entries_are_footer_buttons_with_power_choices() {
        // Log Off and Turn Off Computer stay guarded footer entries; the
        // Turn Off dialog (luna_dialog) offers Stand By, Restart and Turn Off.
        let style = v13_luna();
        let menu = style.menu.as_ref().unwrap();
        let state = lx4_state();
        assert_eq!(
            luna_footer_hit(menu, 100.0, f64::from(LUNA_FOOTER_Y + 4)),
            Some(Hit::FooterLogout)
        );
        assert_eq!(
            luna_footer_hit(menu, 200.0, f64::from(LUNA_FOOTER_Y + 4)),
            Some(Hit::FooterTurnOff)
        );
        assert!(state.action_available("turn-off", false));
        assert!(!state.action_available("log-off", false));
    }
}
