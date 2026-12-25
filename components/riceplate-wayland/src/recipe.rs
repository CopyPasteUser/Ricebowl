//! Bounded, non-executable RicePlate recipes and shared widget geometry.
//! The Waybar adapter and native renderer consume the same bounded panel JSON.

use std::{
    collections::HashSet,
    error::Error,
    fs::OpenOptions,
    io::Read,
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
};

use serde::Deserialize;

pub const LAUNCHER_WIDTH: u32 = 104;
pub const TASK_WIDTH: u32 = 164;
pub const CLOCK_WIDTH: u32 = 96;
const PAGE_BUTTON_WIDTH: u32 = 24;
const MAX_RECIPE_BYTES: usize = 64 * 1024;
pub const MAX_TRACKED_TASKS: usize = 128;
const MAX_LAYOUT_NODES: usize = 24;
const MAX_LAYOUT_LABELS: usize = 8;
const MAX_LAYOUT_ACTIONS: usize = 6;
const MAX_LAYOUT_DEPTH: usize = 3;
pub const ICON_WIDTH: u32 = 104;
pub const ICON_HEIGHT: u32 = 88;
const MAX_DESKTOP_ICONS: usize = 8;
pub const DESKTOP_WIDGET_WIDTH: u32 = 200;
pub const DESKTOP_WIDGET_HEIGHT: u32 = 96;
const MAX_DESKTOP_WIDGETS: usize = 12;
const MAX_COMPONENT_DEFINITIONS: usize = 8;

/// Fixed menu action identifiers through schema v12. `ricebowl/de/recipes.py`
/// keeps the identical vocabulary; tests/test_recipe_v13_parity.py checks it.
pub const MENU_ACTIONS: &[&str] = &[
    "applications",
    "terminal",
    "lock",
    "logout",
    "documents",
    "computer",
    "pictures",
    "music",
    "wifi-toggle",
    "bluetooth-toggle",
    "audio-mute",
    "audio-up",
    "audio-down",
    "notifications",
    "settings",
    "clip-history",
    "help",
    "run",
];
/// Schema v13 XP Start vocabulary, valid only in a v13 Start menu (themed
/// columns). A renderer maps each identifier to a real backend or shows it
/// unavailable; recipes never name commands, handlers, paths or URLs.
pub const START_MENU_ACTIONS: &[&str] = &[
    "internet",
    "email",
    "recent-documents",
    "printers",
    "search",
    "network",
    "turn-off",
    "log-off",
];
/// Session commands a Start menu may only present in its footer group.
pub const START_FOOTER_ONLY_ACTIONS: &[&str] = &["turn-off", "log-off"];
pub const START_FOOTER_ACTIONS: &[&str] = &["log-off", "turn-off", "lock", "logout"];
/// Schema v13 Quick Launch panel actions, resolved to the real web browser /
/// mail client or reported unavailable.
pub const QUICK_LAUNCH_ACTIONS: &[&str] = &["internet", "email"];
pub const MAX_START_GROUPS: usize = 6;
pub const MAX_START_RIGHT_ACTIONS: usize = 12;
pub const MAX_START_FOOTER_ACTIONS: usize = 2;
pub const MAX_START_PINNED: usize = 4;
pub const MAX_START_FREQUENT: usize = 8;
pub const MAX_START_LEFT_ITEMS: usize = 10;
pub const MAX_SHELL_FEATURES: usize = 16;
pub const MAX_BARS: usize = 4;

/// Screen edge where a shell bar is anchored.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum BarEdge {
    Top,
    Bottom,
    Left,
    Right,
}

impl BarEdge {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "top" => Some(Self::Top),
            "bottom" => Some(Self::Bottom),
            "left" => Some(Self::Left),
            "right" => Some(Self::Right),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Top => "top",
            Self::Bottom => "bottom",
            Self::Left => "left",
            Self::Right => "right",
        }
    }

    pub const fn is_vertical(self) -> bool {
        matches!(self, Self::Left | Self::Right)
    }
}

/// Multi-display placement policy for a bar.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum BarOutputPolicy {
    All,
    Primary,
}

impl BarOutputPolicy {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "all" => Some(Self::All),
            "primary" => Some(Self::Primary),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::All => "all",
            Self::Primary => "primary",
        }
    }
}

/// One validated shell bar (schema v14 `"bars"` entry, or synthesized from `"panel"`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BarSpec {
    pub id: String,
    pub edge: BarEdge,
    pub height: u32,
    pub exclusive_zone: i32,
    pub outputs: BarOutputPolicy,
    pub auto_hide: bool,
    pub sections: [Vec<Widget>; 3],
}

/// Known shell profiles for schema v14 `"shell": {"profile": ..., "features": [...]}`.
/// `ricebowl/de/recipes.py` keeps the identical vocabulary; `tests/test_recipe_v14_parity.py`
/// checks both validators stay in sync.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ShellProfileKind {
    Generic,
    XpLuna,
    Meridian,
    Win10,
    Phantom,
}

impl ShellProfileKind {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "generic" => Some(Self::Generic),
            "xp-luna" => Some(Self::XpLuna),
            "meridian" => Some(Self::Meridian),
            "win10" => Some(Self::Win10),
            "phantom" => Some(Self::Phantom),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Generic => "generic",
            Self::XpLuna => "xp-luna",
            Self::Meridian => "meridian",
            Self::Win10 => "win10",
            Self::Phantom => "phantom",
        }
    }
}

/// Named shell capabilities replacing recipe-ID checks (see `docs/meridian-capability-map.md`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum Feature {
    ClockLunaFormat,
    DesktopXpIcons,
    DialogsXpSession,
    HotkeysLuna,
    LockXpScene,
    MenuXpContextMenus,
    MeridianDesktop,
    MeridianDock,
    MeridianMenubar,
    StartMenuColumns,
    TaskbarQuickLaunch,
    TaskbarXpChrome,
    TrayStatusCards,
    TypographyProportionalUi,
    WindowChromeLuna,
    WindowChromeMeridian,
    Win10Taskbar,
    Win10StartMenu,
    Win10ActionCenter,
    WindowChromeWin10,
    PhantomDesktop,
    PhantomDock,
    PhantomTopbar,
    WindowChromePhantom,
}

impl Feature {
    pub const ALL_LUNA: &'static [Self] = &[
        Self::ClockLunaFormat,
        Self::DesktopXpIcons,
        Self::DialogsXpSession,
        Self::HotkeysLuna,
        Self::LockXpScene,
        Self::MenuXpContextMenus,
        Self::StartMenuColumns,
        Self::TaskbarQuickLaunch,
        Self::TaskbarXpChrome,
        Self::TrayStatusCards,
        Self::TypographyProportionalUi,
        Self::WindowChromeLuna,
    ];

    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "clock.luna_format" => Some(Self::ClockLunaFormat),
            "desktop.xp_icons" => Some(Self::DesktopXpIcons),
            "dialogs.xp_session" => Some(Self::DialogsXpSession),
            "hotkeys.luna" => Some(Self::HotkeysLuna),
            "lock.xp_scene" => Some(Self::LockXpScene),
            "menu.xp_context_menus" => Some(Self::MenuXpContextMenus),
            "meridian.desktop" => Some(Self::MeridianDesktop),
            "meridian.dock" => Some(Self::MeridianDock),
            "meridian.menubar" => Some(Self::MeridianMenubar),
            "start_menu.columns" => Some(Self::StartMenuColumns),
            "taskbar.quick_launch" => Some(Self::TaskbarQuickLaunch),
            "taskbar.xp_chrome" => Some(Self::TaskbarXpChrome),
            "tray.status_cards" => Some(Self::TrayStatusCards),
            "typography.proportional_ui" => Some(Self::TypographyProportionalUi),
            "window_chrome.luna" => Some(Self::WindowChromeLuna),
            "window_chrome.meridian" => Some(Self::WindowChromeMeridian),
            "win10.taskbar" => Some(Self::Win10Taskbar),
            "win10.start_menu" => Some(Self::Win10StartMenu),
            "win10.action_center" => Some(Self::Win10ActionCenter),
            "window_chrome.win10" => Some(Self::WindowChromeWin10),
            "phantom.desktop" => Some(Self::PhantomDesktop),
            "phantom.dock" => Some(Self::PhantomDock),
            "phantom.topbar" => Some(Self::PhantomTopbar),
            "window_chrome.phantom" => Some(Self::WindowChromePhantom),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::ClockLunaFormat => "clock.luna_format",
            Self::DesktopXpIcons => "desktop.xp_icons",
            Self::DialogsXpSession => "dialogs.xp_session",
            Self::HotkeysLuna => "hotkeys.luna",
            Self::LockXpScene => "lock.xp_scene",
            Self::MenuXpContextMenus => "menu.xp_context_menus",
            Self::MeridianDesktop => "meridian.desktop",
            Self::MeridianDock => "meridian.dock",
            Self::MeridianMenubar => "meridian.menubar",
            Self::StartMenuColumns => "start_menu.columns",
            Self::TaskbarQuickLaunch => "taskbar.quick_launch",
            Self::TaskbarXpChrome => "taskbar.xp_chrome",
            Self::TrayStatusCards => "tray.status_cards",
            Self::TypographyProportionalUi => "typography.proportional_ui",
            Self::WindowChromeLuna => "window_chrome.luna",
            Self::WindowChromeMeridian => "window_chrome.meridian",
            Self::Win10Taskbar => "win10.taskbar",
            Self::Win10StartMenu => "win10.start_menu",
            Self::Win10ActionCenter => "win10.action_center",
            Self::WindowChromeWin10 => "window_chrome.win10",
            Self::PhantomDesktop => "phantom.desktop",
            Self::PhantomDock => "phantom.dock",
            Self::PhantomTopbar => "phantom.topbar",
            Self::WindowChromePhantom => "window_chrome.phantom",
        }
    }
}

/// Bundled wallpapers accepted by both `desktop.wallpaper` and `theme.{light,dark}.wallpaper`.
pub const BUNDLED_WALLPAPERS: &[&str] = &[
    "aero-seven-blue",
    "aero-seven-night",
    "luna-hills",
    "classic-teal",
    "ten-blue",
    "ten-midnight",
    "chrome-pastel",
    "frutiger-future",
    "aurora-day",
    "aurora-night",
    "meridian-day",
    "meridian-night",
    "phantom-crimson",
];

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum ThemeMode {
    #[default]
    System,
    Light,
    Dark,
}

impl ThemeMode {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "system" => Some(Self::System),
            "light" => Some(Self::Light),
            "dark" => Some(Self::Dark),
            _ => None,
        }
    }

    pub const fn as_str(self) -> &'static str {
        match self {
            Self::System => "system",
            Self::Light => "light",
            Self::Dark => "dark",
        }
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum ColorScheme {
    #[default]
    Light,
    Dark,
}

impl ColorScheme {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Light => "light",
            Self::Dark => "dark",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ThemePalette {
    pub bar_background: u32,
    pub bar_foreground: u32,
    pub bar_border: u32,
    pub dock_background: u32,
    pub dock_border: u32,
    pub surface: u32,
    pub surface_foreground: u32,
    pub surface_muted: u32,
    pub surface_border: u32,
    pub hover: u32,
    pub focus: u32,
    pub disabled: u32,
    pub wallpaper: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ThemeRadii {
    pub bar: u32,
    pub dock: u32,
    pub tile: u32,
    pub card: u32,
    pub control: u32,
    pub window: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ThemeMetrics {
    pub menubar_height: u32,
    pub dock_tile_size: u32,
    pub dock_tile_min: u32,
    pub dock_tile_max: u32,
    pub dock_padding: u32,
    pub dock_spacing: u32,
    pub menubar_item_spacing: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ThemeWeights {
    pub regular: u32,
    pub medium: u32,
    pub semibold: u32,
    pub bold: u32,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ThemeTypography {
    pub family: String,
    pub weights: ThemeWeights,
}

/// Declarative, recipe-owned design tokens for dual-palette shells (schema v14).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ThemeTokens {
    pub mode: ThemeMode,
    pub accent: u32,
    pub light: ThemePalette,
    pub dark: ThemePalette,
    pub radii: ThemeRadii,
    pub metrics: ThemeMetrics,
    pub typography: ThemeTypography,
}

impl ThemeTokens {
    pub fn palette(&self, scheme: ColorScheme) -> &ThemePalette {
        match scheme {
            ColorScheme::Light => &self.light,
            ColorScheme::Dark => &self.dark,
        }
    }
}

/// Effective shell profile and enabled capabilities for a loaded recipe.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ShellConfig {
    pub profile: ShellProfileKind,
    pub features: Vec<Feature>,
}

impl ShellConfig {
    pub fn generic() -> Self {
        Self {
            profile: ShellProfileKind::Generic,
            features: Vec::new(),
        }
    }

    pub fn xp_luna() -> Self {
        Self {
            profile: ShellProfileKind::XpLuna,
            features: Feature::ALL_LUNA.to_vec(),
        }
    }

    pub fn has(&self, feature: Feature) -> bool {
        self.features.contains(&feature)
    }
}
const PANEL_ACTIONS: &[&str] = &[
    "applications",
    "terminal",
    "settings",
    "lock",
    "clip-history",
    "show-desktop",
];

/// The validated schema-v13 XP Start structure (`NativeMenu::start`). The
/// same data also remains in `NativeMenu::groups` (group 0 = programs column,
/// groups 1..n-1 = right blocks, last = footer) for search, pins and AT-SPI.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StartMenu {
    /// Fixed pinned actions at the top of the programs column, in order
    /// (e.g. `internet`, `email`). `applications` is not included: it is
    /// always the column's final "All Programs" entry.
    pub pinned: Vec<String>,
    /// Pinned rows reserved in total (0 = no pinned area). Rows after
    /// `pinned.len()` are for the user's own pins.
    pub pinned_limit: usize,
    /// Most-frequently-used program rows (0 = no frequent area).
    pub frequent_limit: usize,
    /// Right-column blocks; draw a separator between consecutive blocks.
    pub right: Vec<Vec<String>>,
    /// Footer session actions, from `START_FOOTER_ACTIONS`.
    pub footer: Vec<String>,
}

#[derive(Debug, Clone, serde::Serialize, serde::Deserialize)]
pub struct DesktopIcon {
    pub label: String,
    pub action: String,
    pub x: u32,
    pub y: u32,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DesktopWidgetKind {
    Clock,
    Date,
    System,
    Network,
    Audio,
    Battery,
    Bluetooth,
    Text(String),
    Action(String),
    AnalogClock,
    DigitalClock,
    Calendar,
    Vitals,
    /// MPRIS title/artist with previous / play-pause / next.
    Media,
    /// Open-Meteo current conditions, fetched by `ricebowl de weather-refresh`.
    Weather,
    /// Root (and separate `/home`) disk usage via `statvfs`.
    Storage,
    /// Live network download/upload rate from `/proc/net/dev`.
    NetSpeed,
    /// Owner-private desktop sticky note from `sticky-note.json`.
    Notes,
    /// In-session Focus (25 min) / Break (5 min) countdown timer.
    Timer,
    /// Cached RiceCooker update status (no network requests).
    Updates,
}

impl DesktopWidgetKind {
    /// Logical surface size; the classic text cards keep the shared size.
    pub fn size(&self) -> (u32, u32) {
        match self {
            Self::AnalogClock => (160, 160),
            Self::Calendar => (200, 184),
            Self::Media => (260, 96),
            Self::Weather => (200, 96),
            Self::Notes => (200, 128),
            Self::Timer => (200, 108),
            Self::Storage | Self::NetSpeed | Self::Updates => (200, 96),
            _ => (DESKTOP_WIDGET_WIDTH, DESKTOP_WIDGET_HEIGHT),
        }
    }

    /// Size in a widget look. Only Meridian lays its cards out in two columns;
    /// the single column of the others needs one width for all cards.
    pub fn size_in(&self, look: WidgetStyle) -> (u32, u32) {
        match self {
            Self::Media if look != WidgetStyle::Meridian => (200, 96),
            _ => self.size(),
        }
    }
}

#[derive(Debug, Clone)]
pub struct DesktopWidget {
    pub id: String,
    pub kind: DesktopWidgetKind,
    pub x: u32,
    pub y: u32,
    /// Authored in the right half of the 1920 px reference desktop: keeps its
    /// distance to the right edge on other widths. Off once the owner moved it.
    pub anchor_right: bool,
    pub title: Option<String>,
}

/// The desktop remains clear for window use here. Labwc still owns actual
/// window placement; this is a non-overlap layout constraint, not a WM rule.
#[derive(Debug, Clone, Copy)]
pub struct WindowRegion {
    pub x: u32,
    pub y: u32,
    pub width: u32,
    pub height: u32,
}

/// Look of the rich desktop widgets, chosen by the rice (recipe data).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum WidgetStyle {
    /// Frosted rounded cards (macOS-like). Default when the recipe is silent.
    #[default]
    Meridian,
    /// Glossy gadget panels with chrome bezels (Windows XP/Vista era).
    Luna,
    /// Flat accent-coloured live tiles (Windows 10 era).
    Cobalt,
    /// High-contrast skewed comic/noir panels with crimson slashes and sharp edges.
    Comic,
}

impl WidgetStyle {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "meridian" => Some(Self::Meridian),
            "luna" => Some(Self::Luna),
            "cobalt" => Some(Self::Cobalt),
            "comic" => Some(Self::Comic),
            _ => None,
        }
    }
}

#[derive(Debug, Clone)]
pub struct DesktopComposition {
    pub widget_style: WidgetStyle,
    pub widgets: Vec<DesktopWidget>,
    pub window_region: WindowRegion,
    pub compact_hide_widgets: Vec<String>,
    /// Widgets that start switched off until Settings turns them on.
    pub default_off_widgets: Vec<String>,
    /// Widgets the owner switched off in Settings (never from the recipe).
    pub disabled_widgets: Vec<String>,
}

impl DesktopWidget {
    /// Width of the desktop the recipe coordinates are written for.
    pub const REFERENCE_WIDTH: u32 = 1920;

    pub fn authored_right(x: u32) -> bool {
        x >= Self::REFERENCE_WIDTH / 2
    }

    /// Wanted left edge on an output of `width` logical pixels.
    pub fn x_on(&self, width: u32) -> u32 {
        if self.anchor_right {
            (self.x + width).saturating_sub(Self::REFERENCE_WIDTH)
        } else {
            self.x
        }
    }
}

impl DesktopComposition {
    pub fn widget_size(&self, widget: &DesktopWidget) -> (u32, u32) {
        widget.kind.size_in(self.widget_style)
    }
}

#[derive(Debug, Clone)]
pub struct NativeMenu {
    pub title: String,
    pub groups: Vec<NativeMenuGroup>,
    pub presentation: MenuPresentation,
    pub palette: Option<MenuPalette>,
    /// Present only for a schema-v13 Start menu (themed columns).
    pub start: Option<StartMenu>,
}

#[derive(Debug, Clone, Copy)]
pub struct MenuPalette {
    pub background: u32,
    pub foreground: u32,
    pub header: u32,
    pub header_foreground: u32,
    pub selection: u32,
}

#[derive(Debug, Clone)]
pub struct LauncherDecoration {
    pub label: String,
    pub background: u32,
    pub foreground: u32,
    pub radius: u32,
}

/// The same actions/state can be rendered as a horizontal tab strip or as a
/// persistent left navigation rail. Both have explicit hit-test geometry.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub enum MenuPresentation {
    #[default]
    Tabs,
    Sidebar,
    /// Simultaneous left programs / right system actions.
    Columns,
}

#[derive(Debug, Clone)]
pub struct NativeMenuGroup {
    pub title: String,
    pub actions: Vec<String>,
    pub content: Option<Vec<NativeMenuContent>>,
}

/// Bounded data sources, never arbitrary recipe-supplied launch commands.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum MenuContentKind {
    Actions,
    Favorites,
    AppsList,
    AppsGrid,
    /// v13 Start: the group's fixed pinned actions, then user pins.
    Pinned,
    /// v13 Start: most frequently used discovered applications.
    Frequent,
}

#[derive(Debug, Clone)]
pub struct NativeMenuContent {
    pub kind: MenuContentKind,
    pub title: String,
    pub limit: usize,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Widget {
    Launcher,
    Tasks,
    Clock,
    Battery,
    Network,
    Audio,
    Bluetooth,
    /// XP Luna keyboard-layout indicator; injected by the shell, never by a recipe.
    Keyboard,
    /// XP Luna notification-area bell; injected by the shell, never by a recipe.
    Notifications,
    /// Win10 taskbar search of the given width; injected by the shell, never by a recipe.
    Search(u32),
    /// Win10 Task View button; injected by the shell, never by a recipe.
    TaskView,
    Tray,
    Gap(u32),
    Divider(u32),
    Label(u8),
    Action(u8),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PanelAction {
    pub id: String,
    pub label: String,
    pub control: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PlacedWidget {
    pub widget: Widget,
    pub x: u32,
    pub width: u32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hit {
    Launcher,
    Search,
    TaskView,
    Action(u8),
    Clock,
    Status(Widget),
    Task(usize),
    PreviousTasks,
    NextTasks,
    Tray(usize),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TaskViewport {
    pub start: usize,
    pub slots: usize,
    pub cell_width: u32,
    pub content_width: u32,
    pub prev: bool,
    pub next: bool,
}

pub struct PanelStyle {
    pub id: String,
    /// Active keyboard-layout code shown by the Luna indicator (set by the shell).
    pub keyboard_label: Option<String>,
    pub height: u32,
    pub top: bool,
    /// Launcher, per-task and clock logical widths (schema v1 uses defaults).
    pub widths: [u32; 3],
    pub sections: [Vec<Widget>; 3],
    pub labels: Vec<String>,
    pub actions: Vec<PanelAction>,
    pub compact: Option<(u32, [Vec<Widget>; 3])>,
    pub label_padding: u32,
    pub task_radius: u32,
    pub font_scale: u32,
    pub font_bold: bool,
    pub item_spacing: u32,
    pub hover: u32,
    pub focus: u32,
    pub disabled: u32,
    pub background: u32,
    pub foreground: u32,
    pub active: u32,
    pub launcher: Option<LauncherDecoration>,
    pub desktop_icons: Vec<DesktopIcon>,
    pub composition: Option<DesktopComposition>,
    pub menu: Option<NativeMenu>,
    pub artwork: Option<ArtworkSelection>,
    pub native_art: Option<crate::style_art::LoadedArtwork>,
    /// LX5: runtime flag; true when no system battery exists, so the battery
    /// item is not laid out at all (desktops and VMs show nothing).
    pub hide_battery: bool,
    /// Effective shell profile and capability flags (schema v14 `"shell"` or
    /// implicit Luna profile for legacy `schema_version <= 13` Luna recipes).
    pub shell: ShellConfig,
    /// Ordered list of shell bars (length 1..=MAX_BARS). For schema <= 13 and
    /// v14 recipes without `"bars"`, this contains one bar synthesized from `"panel"`.
    pub bars: Vec<BarSpec>,
    /// Optional schema v14 dual-palette design tokens (light/dark, accent,
    /// radii, metrics, typography).
    pub theme: Option<ThemeTokens>,
    /// Currently resolved light/dark scheme (relevant when `theme.is_some()`).
    pub active_scheme: ColorScheme,
    /// Optional user accent override from `meridian-appearance.json`.
    pub accent_override: Option<u32>,
    /// Appearance switches and wallpaper tint of the Meridian shell.
    pub look: crate::look::Look,
}

impl PanelStyle {
    pub fn has(&self, feature: Feature) -> bool {
        self.shell.has(feature)
    }

    /// The notification-area icons are buttons that open a status card.
    pub fn status_cards(&self) -> bool {
        self.has(Feature::TrayStatusCards) || self.has(Feature::Win10Taskbar)
    }

    pub fn profile(&self) -> ShellProfileKind {
        self.shell.profile
    }

    pub fn active_palette(&self) -> Option<&ThemePalette> {
        self.theme
            .as_ref()
            .map(|theme| theme.palette(self.active_scheme))
    }

    pub fn active_accent(&self) -> u32 {
        self.accent_override
            .or_else(|| self.theme.as_ref().map(|theme| theme.accent))
            .unwrap_or(self.active)
    }

    /// Apply a resolved light/dark scheme (plus optional accent override) to
    /// the live panel colors without restarting the shell. Returns `true` when
    /// any rendered value changed. No-op for recipes without `"theme"`.
    pub fn apply_color_scheme(&mut self, scheme: ColorScheme, accent: Option<u32>) -> bool {
        let Some(theme) = self.theme.as_ref() else {
            return false;
        };
        let palette = theme.palette(scheme);
        let new_accent = accent.unwrap_or(theme.accent);
        let changed = self.active_scheme != scheme
            || self.accent_override != accent
            || self.background != palette.bar_background
            || self.foreground != palette.bar_foreground
            || self.active != new_accent
            || self.hover != palette.hover
            || self.focus != palette.focus
            || self.disabled != palette.disabled;
        self.active_scheme = scheme;
        self.accent_override = accent;
        self.background = palette.bar_background;
        self.foreground = palette.bar_foreground;
        self.active = new_accent;
        self.hover = palette.hover;
        self.focus = palette.focus;
        self.disabled = palette.disabled;
        changed
    }

    /// Temporarily project `bars[bar_index]` onto the panel fields (`top`,
    /// `height`, `sections`, `compact`) while running `f`, then restore them.
    /// Bar 0 is a zero-cost no-op.
    pub fn with_bar<R>(&mut self, bar_index: usize, f: impl FnOnce(&Self) -> R) -> R {
        if bar_index == 0 || bar_index >= self.bars.len() {
            return f(self);
        }
        let prev_top = self.top;
        let prev_height = self.height;
        let prev_sections =
            std::mem::replace(&mut self.sections, self.bars[bar_index].sections.clone());
        let prev_compact = self.compact.take();
        self.top = self.bars[bar_index].edge == BarEdge::Top;
        self.height = self.bars[bar_index].height;
        let out = f(self);
        self.top = prev_top;
        self.height = prev_height;
        self.sections = prev_sections;
        self.compact = prev_compact;
        out
    }

    /// Iterate over every widget across all bars (and compact layout, if any).
    pub fn all_bar_widgets(&self) -> impl Iterator<Item = Widget> + '_ {
        self.bars
            .iter()
            .flat_map(|bar| bar.sections.iter().flatten().copied())
            .chain(
                self.compact
                    .iter()
                    .flat_map(|(_, sections)| sections.iter().flatten().copied()),
            )
    }
}

/// Content IDs only: a recipe never supplies a filesystem path.
pub struct ArtworkSelection {
    pub font: Option<String>,
    pub icons: [Option<String>; 3],
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Recipe {
    schema_version: u32,
    id: String,
    name: String,
    panel: Panel,
    colors: Colors,
    #[serde(default, deserialize_with = "deserialize_present")]
    menu: Option<Menu>,
    #[serde(default, deserialize_with = "deserialize_present")]
    desktop: Option<Desktop>,
    #[serde(default, deserialize_with = "deserialize_present")]
    tokens: Option<Tokens>,
    #[serde(default, deserialize_with = "deserialize_present")]
    responsive: Option<Responsive>,
    #[serde(default, deserialize_with = "deserialize_present")]
    composition: Option<Composition>,
    #[serde(default, deserialize_with = "deserialize_present")]
    components: Option<Vec<ComponentInput>>,
    #[serde(default, deserialize_with = "deserialize_present")]
    appearance: Option<Appearance>,
    #[serde(default, deserialize_with = "deserialize_present")]
    artwork: Option<Artwork>,
    #[serde(default, deserialize_with = "deserialize_present")]
    shell: Option<ShellInput>,
    #[serde(default, deserialize_with = "deserialize_present")]
    bars: Option<Vec<BarInput>>,
    #[serde(default, deserialize_with = "deserialize_present")]
    theme: Option<ThemeInput>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ThemeInput {
    mode: String,
    accent: String,
    light: ThemePaletteInput,
    dark: ThemePaletteInput,
    radii: ThemeRadiiInput,
    metrics: ThemeMetricsInput,
    typography: ThemeTypographyInput,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ThemePaletteInput {
    bar_background: String,
    bar_foreground: String,
    bar_border: String,
    dock_background: String,
    dock_border: String,
    surface: String,
    surface_foreground: String,
    surface_muted: String,
    surface_border: String,
    hover: String,
    focus: String,
    disabled: String,
    wallpaper: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ThemeRadiiInput {
    bar: u32,
    dock: u32,
    tile: u32,
    card: u32,
    control: u32,
    window: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ThemeMetricsInput {
    menubar_height: u32,
    dock_tile_size: u32,
    dock_tile_min: u32,
    dock_tile_max: u32,
    dock_padding: u32,
    dock_spacing: u32,
    menubar_item_spacing: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ThemeWeightsInput {
    regular: u32,
    medium: u32,
    semibold: u32,
    bold: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ThemeTypographyInput {
    family: String,
    weights: ThemeWeightsInput,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ShellInput {
    profile: String,
    features: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct BarInput {
    id: String,
    edge: String,
    height: u32,
    exclusive_zone: i32,
    outputs: String,
    #[serde(default, deserialize_with = "deserialize_present")]
    auto_hide: Option<bool>,
    layout: LayoutSections,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Artwork {
    font: String,
    icons: ArtworkIcons,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct ArtworkIcons {
    applications: String,
    terminal: String,
    lock: String,
}

fn asset_id(value: &str, prefix: &str) -> Result<Option<String>, Box<dyn Error>> {
    if value == "builtin" {
        return Ok(None);
    }
    let Some(hex) = value.strip_prefix(prefix) else {
        return Err("Invalid RicePlate visual asset selector".into());
    };
    if hex.len() != 64
        || !hex
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err("Invalid RicePlate visual asset SHA-256 ID".into());
    }
    Ok(Some(value.to_owned()))
}

fn icon_asset_id(value: &str, schema_version: u32) -> Result<Option<String>, Box<dyn Error>> {
    // Original, compiled-in artwork is data-selected, never a recipe path.
    if value == "builtin-luna" && schema_version >= 12 {
        return Ok(Some(value.to_owned()));
    }
    asset_id(value, "icon-")
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Appearance {
    font_scale: u32,
    font_weight: String,
    item_spacing: u32,
    hover: String,
    focus: String,
    disabled: String,
}

#[derive(Deserialize, Clone)]
#[serde(deny_unknown_fields)]
struct ComponentInput {
    id: String,
    role: String,
    binding: String,
    label: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Composition {
    #[serde(default)]
    widget_style: Option<String>,
    widgets: Vec<DesktopWidgetInput>,
    window_region: WindowRegionInput,
    compact_hide_widgets: Vec<String>,
    #[serde(default)]
    default_off_widgets: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DesktopWidgetInput {
    id: String,
    kind: String,
    x: u32,
    y: u32,
    #[serde(default, deserialize_with = "deserialize_present")]
    #[serde(rename = "ref")]
    reference: Option<String>,
    #[serde(default, deserialize_with = "deserialize_present")]
    text: Option<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WindowRegionInput {
    x: u32,
    y: u32,
    width: u32,
    height: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Menu {
    title: String,
    groups: Vec<MenuGroup>,
    #[serde(default, deserialize_with = "deserialize_present")]
    presentation: Option<String>,
    #[serde(default, deserialize_with = "deserialize_present")]
    colors: Option<MenuColors>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MenuColors {
    background: String,
    foreground: String,
    header: String,
    header_foreground: String,
    selection: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct LauncherInput {
    label: String,
    background: String,
    foreground: String,
    radius: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MenuGroup {
    title: String,
    actions: Vec<String>,
    #[serde(default, deserialize_with = "deserialize_present")]
    content: Option<Vec<MenuContentInput>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct MenuContentInput {
    #[serde(rename = "type")]
    kind: String,
    title: String,
    limit: u8,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Desktop {
    wallpaper: String,
    #[serde(default, deserialize_with = "deserialize_present")]
    icons: Option<Vec<DesktopIconInput>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct DesktopIconInput {
    label: String,
    action: String,
    x: u32,
    y: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Tokens {
    label_padding: u32,
    task_radius: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Responsive {
    compact_max_width: u32,
    compact_layout: LayoutSections,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Panel {
    position: String,
    height: u32,
    #[serde(default, deserialize_with = "deserialize_present")]
    sections: Option<Sections>,
    #[serde(default, deserialize_with = "deserialize_present")]
    layout: Option<LayoutSections>,
    // Distinguish an absent field from an explicitly supplied JSON null.
    #[serde(default, deserialize_with = "deserialize_present")]
    metrics: Option<PanelMetrics>,
    #[serde(default, deserialize_with = "deserialize_present")]
    launcher: Option<LauncherInput>,
}

fn deserialize_present<'de, D, T>(deserializer: D) -> Result<Option<T>, D::Error>
where
    D: serde::Deserializer<'de>,
    T: Deserialize<'de>,
{
    T::deserialize(deserializer).map(Some)
}

#[derive(Deserialize, Clone, Copy)]
#[serde(deny_unknown_fields)]
struct PanelMetrics {
    launcher_width: u32,
    task_width: u32,
    clock_width: u32,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Sections {
    start: Vec<String>,
    center: Vec<String>,
    end: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct LayoutSections {
    start: Vec<LayoutNode>,
    center: Vec<LayoutNode>,
    end: Vec<LayoutNode>,
}

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "snake_case", deny_unknown_fields)]
enum LayoutNode {
    Widget {
        id: String,
    },
    Component {
        #[serde(rename = "ref")]
        reference: String,
    },
    Gap {
        width: u32,
    },
    Divider {
        width: u32,
    },
    Label {
        text: String,
    },
    Action {
        id: String,
        label: String,
    },
    Control {
        id: String,
        label: String,
    },
    Group {
        gap: u32,
        children: Vec<LayoutNode>,
    },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Colors {
    background: String,
    foreground: String,
    active: String,
}

fn color(raw: &str) -> Result<u32, Box<dyn Error>> {
    if raw.len() != 7 || !raw.starts_with('#') || !raw[1..].bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("RicePlate color must be six hexadecimal RGB digits".into());
    }
    Ok(0xff00_0000 | u32::from_str_radix(&raw[1..], 16)?)
}

fn safe_label(text: &str, max_length: usize) -> bool {
    !text.is_empty()
        && text.len() <= max_length
        && text
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b" ._:+-".contains(&b))
}

fn validate_components(input: Vec<ComponentInput>) -> Result<Vec<ComponentInput>, Box<dyn Error>> {
    if !(1..=MAX_COMPONENT_DEFINITIONS).contains(&input.len()) {
        return Err("Component registry needs 1-8 definitions".into());
    }
    let mut seen = HashSet::new();
    for item in &input {
        let bytes = item.id.as_bytes();
        let allowed = match item.role.as_str() {
            "status" => ["clock", "network", "audio", "battery", "bluetooth"]
                .contains(&item.binding.as_str()),
            "action" => [
                "applications",
                "terminal",
                "settings",
                "lock",
                "clip-history",
                "wifi-toggle",
                "bluetooth-toggle",
                "audio-mute",
                "audio-up",
                "audio-down",
            ]
            .contains(&item.binding.as_str()),
            _ => false,
        };
        if !(2..=24).contains(&bytes.len())
            || !bytes[0].is_ascii_lowercase()
            || !bytes
                .iter()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'-')
            || !seen.insert(item.id.as_str())
            || !safe_label(&item.label, 16)
            || !allowed
        {
            return Err("Invalid or duplicate component binding".into());
        }
    }
    Ok(input)
}

fn validate_composition(
    input: Composition,
    components: &[ComponentInput],
    version: u32,
) -> Result<DesktopComposition, Box<dyn Error>> {
    if input.widgets.len() > MAX_DESKTOP_WIDGETS {
        return Err("Desktop composition exceeds twelve widgets".into());
    }
    let widget_style = match input.widget_style.as_deref() {
        None => WidgetStyle::Meridian,
        Some(name) if version >= 9 => {
            WidgetStyle::parse(name).ok_or("Unknown desktop widget style")?
        }
        Some(_) => return Err("Desktop widget style requires schema v9 or newer".into()),
    };
    let region = input.window_region;
    if region.x > 99
        || region.y > 99
        || !(1..=100).contains(&region.width)
        || !(1..=100).contains(&region.height)
        || region.x + region.width > 100
        || region.y + region.height > 100
    {
        return Err("Window region is outside the percentage-based canvas".into());
    }
    let mut ids = HashSet::new();
    let mut widgets = Vec::new();
    for item in input.widgets {
        let valid_id = (2..=24).contains(&item.id.len())
            && item.id.as_bytes()[0].is_ascii_lowercase()
            && item
                .id
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-');
        let mut title = None;
        let kind = match (item.kind.as_str(), item.reference.as_deref(), item.text) {
            ("clock", None, None) => DesktopWidgetKind::Clock,
            ("date", None, None) => DesktopWidgetKind::Date,
            ("system", None, None) => DesktopWidgetKind::System,
            ("analog-clock", None, None) if version >= 9 => DesktopWidgetKind::AnalogClock,
            ("digital-clock", None, None) if version >= 9 => DesktopWidgetKind::DigitalClock,
            ("calendar", None, None) if version >= 9 => DesktopWidgetKind::Calendar,
            ("vitals", None, None) if version >= 9 => DesktopWidgetKind::Vitals,
            ("media", None, None) if version >= 9 => DesktopWidgetKind::Media,
            ("weather", None, None) if version >= 9 => DesktopWidgetKind::Weather,
            ("storage", None, None) if version >= 9 => DesktopWidgetKind::Storage,
            ("net-speed", None, None) if version >= 9 => DesktopWidgetKind::NetSpeed,
            ("notes", None, None) if version >= 9 => DesktopWidgetKind::Notes,
            ("timer", None, None) if version >= 9 => DesktopWidgetKind::Timer,
            ("updates", None, None) if version >= 9 => DesktopWidgetKind::Updates,
            ("text", None, Some(value)) if version >= 9 && safe_label(&value, 22) => {
                DesktopWidgetKind::Text(value)
            }
            ("component", Some(reference), None) if version >= 9 => {
                let bound = components
                    .iter()
                    .find(|entry| entry.id == reference)
                    .ok_or("Desktop needs a known shared component")?;
                title = Some(bound.label.clone());
                if bound.role == "action" {
                    DesktopWidgetKind::Action(bound.binding.clone())
                } else if bound.role == "status" {
                    match bound.binding.as_str() {
                        "clock" => DesktopWidgetKind::Clock,
                        "network" => DesktopWidgetKind::Network,
                        "audio" => DesktopWidgetKind::Audio,
                        "battery" => DesktopWidgetKind::Battery,
                        "bluetooth" => DesktopWidgetKind::Bluetooth,
                        _ => return Err("Unknown desktop component status".into()),
                    }
                } else {
                    return Err("Unknown desktop component role".into());
                }
            }
            _ => return Err("Unsupported desktop widget type".into()),
        };
        if !valid_id || !ids.insert(item.id.clone()) || item.x > 16_384 || item.y > 16_384 {
            return Err("Invalid or duplicate desktop widget".into());
        }
        widgets.push(DesktopWidget {
            id: item.id,
            kind,
            x: item.x,
            y: item.y,
            anchor_right: DesktopWidget::authored_right(item.x),
            title,
        });
    }
    if input.compact_hide_widgets.len() > MAX_DESKTOP_WIDGETS {
        return Err("Too many compact hidden widgets".into());
    }
    let mut hidden = HashSet::new();
    for id in &input.compact_hide_widgets {
        if !ids.contains(id) || !hidden.insert(id) {
            return Err("Compact hidden widget must be a unique member of the layout".into());
        }
    }
    if !input.default_off_widgets.is_empty() && version < 9 {
        return Err("Default-off widgets require schema v9 or newer".into());
    }
    if input.default_off_widgets.len() > MAX_DESKTOP_WIDGETS {
        return Err("Too many default-off widgets".into());
    }
    let mut off = HashSet::new();
    for id in &input.default_off_widgets {
        if !ids.contains(id) || !off.insert(id) {
            return Err("Default-off widget must be a unique member of the layout".into());
        }
    }
    Ok(DesktopComposition {
        widget_style,
        widgets,
        window_region: WindowRegion {
            x: region.x,
            y: region.y,
            width: region.width,
            height: region.height,
        },
        compact_hide_widgets: input.compact_hide_widgets,
        default_off_widgets: input.default_off_widgets,
        disabled_widgets: Vec::new(),
    })
}

fn validate_menu(menu: &Menu, version: u32) -> Result<(), Box<dyn Error>> {
    if !safe_label(&menu.title, 32) || !(1..=4).contains(&menu.groups.len()) {
        return Err("Invalid bounded menu title/groups".into());
    }
    // Palette-free columns retain the historical two-row-per-group contract.
    // Only opt-in, themed schema-v12 columns may use a ten-row shelf.
    // The second right-side group remains capped at two session actions.
    let right_group_limit = if menu.colors.is_some() { 8 } else { 2 };
    let right_total_limit = if menu.colors.is_some() { 10 } else { 4 };
    if let Some(presentation) = menu.presentation.as_deref() {
        if version < 6
            || !matches!(presentation, "tabs" | "sidebar" | "columns")
            || (presentation == "columns"
                && (version < 12
                    || menu.groups.len() != 3
                    || menu.groups[0].content.is_none()
                    || menu.groups.iter().skip(1).any(|group| {
                        group.content.is_some() || group.actions.len() > right_group_limit
                    })
                    || menu
                        .groups
                        .iter()
                        .skip(1)
                        .map(|group| group.actions.len())
                        .sum::<usize>()
                        > right_total_limit))
        {
            return Err("Menu presentation is incompatible with this schema or layout".into());
        }
    }
    let mut seen = HashSet::new();
    for (index, group) in menu.groups.iter().enumerate() {
        let max_actions =
            if menu.presentation.as_deref() == Some("columns") && menu.colors.is_some() {
                match index {
                    1 => 8,
                    2 => 2,
                    _ => 4,
                }
            } else {
                4
            };
        if !safe_label(&group.title, 24) || !(1..=max_actions).contains(&group.actions.len()) {
            return Err("Invalid menu group".into());
        }
        if let Some(content) = &group.content {
            // The full XP Luna two-column Start surface can show four real
            // recent apps plus two native action entries. Keep every other
            // menu constrained to the existing four-item layout contract.
            let max_visible = if version >= 12
                && index == 0
                && menu.presentation.as_deref() == Some("columns")
                && menu.colors.is_some()
            {
                6
            } else {
                4
            };
            if version < 6
                || !(1..=2).contains(&content.len())
                || content
                    .iter()
                    .map(|section| section.limit as usize)
                    .sum::<usize>()
                    > max_visible
            {
                return Err("Menu content exceeds its presentation item budget".into());
            }
            let mut sources = HashSet::new();
            for section in content {
                if !matches!(
                    section.kind.as_str(),
                    "actions" | "favorites" | "apps-list" | "apps-grid"
                ) || !sources.insert(section.kind.as_str())
                    || !safe_label(&section.title, 24)
                    || !(1..=4).contains(&section.limit)
                {
                    return Err("Invalid or repeated menu content source".into());
                }
            }
        }
        for action in &group.actions {
            if (matches!(action.as_str(), "run" | "help")
                && (version < 12
                    || menu.presentation.as_deref() != Some("columns")
                    || menu.colors.is_none()))
                || !MENU_ACTIONS.contains(&action.as_str())
                || !seen.insert(action.as_str())
            {
                return Err("Menu contains unsupported or duplicate action".into());
            }
        }
    }
    Ok(())
}

/// Schema v13 themed columns use the XP Start structure (RICEPACK_SPEC.md).
fn is_start_menu(menu: &Menu, version: u32) -> bool {
    version >= 13 && menu.presentation.as_deref() == Some("columns") && menu.colors.is_some()
}

/// Mirrors `_parse_start_menu` in ricebowl/de/recipes.py rule for rule.
fn validate_start_menu(menu: &Menu) -> Result<StartMenu, Box<dyn Error>> {
    if !safe_label(&menu.title, 32) || !(3..=MAX_START_GROUPS).contains(&menu.groups.len()) {
        return Err("Start menu needs a safe title and 3-6 groups".into());
    }
    let last = menu.groups.len() - 1;
    let mut seen = HashSet::new();
    let mut right_total = 0;
    for (index, group) in menu.groups.iter().enumerate() {
        let (left, footer) = (index == 0, index == last);
        let limit = if left {
            MAX_START_PINNED + 1
        } else if footer {
            MAX_START_FOOTER_ACTIONS
        } else {
            MAX_START_RIGHT_ACTIONS
        };
        if !safe_label(&group.title, 24)
            || !(1..=limit).contains(&group.actions.len())
            || group.content.is_some() != left
        {
            return Err("Invalid Start menu group".into());
        }
        for action in &group.actions {
            let id = action.as_str();
            if !(MENU_ACTIONS.contains(&id) || START_MENU_ACTIONS.contains(&id))
                || !seen.insert(id)
                || (footer && !START_FOOTER_ACTIONS.contains(&id))
                || (!footer && START_FOOTER_ONLY_ACTIONS.contains(&id))
            {
                return Err("Start menu contains unsupported or duplicate action".into());
            }
        }
        if !left && !footer {
            right_total += group.actions.len();
        }
    }
    if right_total > MAX_START_RIGHT_ACTIONS {
        return Err("Start menu right column exceeds twelve actions".into());
    }
    let programs = &menu.groups[0];
    if programs.actions.last().map(String::as_str) != Some("applications") {
        return Err("Start menu programs column must end with applications".into());
    }
    let sections = programs.content.as_deref().unwrap_or_default();
    if !(1..=2).contains(&sections.len()) {
        return Err("Start menu content requires one or two sections".into());
    }
    let (mut pinned_limit, mut frequent_limit) = (0, 0);
    for (position, section) in sections.iter().enumerate() {
        let limit = usize::from(section.limit);
        let valid = match section.kind.as_str() {
            "pinned" if position == 0 && (1..=MAX_START_PINNED).contains(&limit) => {
                pinned_limit = limit;
                true
            }
            "frequent" if frequent_limit == 0 && (1..=MAX_START_FREQUENT).contains(&limit) => {
                frequent_limit = limit;
                true
            }
            _ => false,
        };
        if !valid || !safe_label(&section.title, 24) {
            return Err("Invalid, repeated or out-of-order Start content".into());
        }
    }
    let pinned = programs.actions[..programs.actions.len() - 1].to_vec();
    // Every fixed pinned action is visible; spare slots are for user pins.
    if pinned.len() > pinned_limit || pinned_limit + frequent_limit > MAX_START_LEFT_ITEMS {
        return Err("Start menu pinned/frequent budget is inconsistent".into());
    }
    Ok(StartMenu {
        pinned,
        pinned_limit,
        frequent_limit,
        right: menu.groups[1..last]
            .iter()
            .map(|group| group.actions.clone())
            .collect(),
        footer: menu.groups[last].actions.clone(),
    })
}

fn validate_icons(icons: Vec<DesktopIconInput>) -> Result<Vec<DesktopIcon>, Box<dyn Error>> {
    if !(1..=MAX_DESKTOP_ICONS).contains(&icons.len()) {
        return Err("Desktop must contain 1-8 icons".into());
    }
    let mut result: Vec<DesktopIcon> = Vec::new();
    for icon in icons {
        if !safe_label(&icon.label, 12)
            || ![
                "applications",
                "terminal",
                "lock",
                "trash",
                "documents",
                "computer",
                "network",
                "internet",
            ]
            .contains(&icon.action.as_str())
            || icon.x > 4096
            || !(72..=4096).contains(&icon.y)
            || result.iter().any(|existing| {
                existing.x.abs_diff(icon.x) < ICON_WIDTH
                    && existing.y.abs_diff(icon.y) < ICON_HEIGHT
            })
        {
            return Err("Unsafe, unbounded or overlapping desktop icon".into());
        }
        result.push(DesktopIcon {
            // P1-1: a stock label ("My Computer") is resolved by its catalog
            // key in the session language; a custom rice label is kept.
            label: crate::ui_language::recipe_label(crate::ui_language::session(), &icon.label),
            action: icon.action,
            x: icon.x,
            y: icon.y,
        });
    }
    Ok(result)
}

fn expand_layout(
    node: &LayoutNode,
    depth: usize,
    counts: &mut [usize; 2],
    seen: &mut HashSet<String>,
    rendered: &mut Vec<Widget>,
    labels: &mut Vec<String>,
    actions: &mut Vec<PanelAction>,
    version: u32,
    components: &[ComponentInput],
) -> Result<(), Box<dyn Error>> {
    counts[0] += 1;
    if depth > MAX_LAYOUT_DEPTH || counts[0] > MAX_LAYOUT_NODES {
        return Err("Panel layout exceeds bounded depth or node count".into());
    }
    match node {
        LayoutNode::Component { reference } => {
            if version < 9 {
                return Err("Component references require schema v9".into());
            }
            let definition = components
                .iter()
                .find(|entry| &entry.id == reference)
                .ok_or("Unknown component reference")?;
            let resolved = if definition.role == "status" {
                LayoutNode::Widget {
                    id: definition.binding.clone(),
                }
            } else if [
                "wifi-toggle",
                "bluetooth-toggle",
                "audio-mute",
                "audio-up",
                "audio-down",
            ]
            .contains(&definition.binding.as_str())
            {
                LayoutNode::Control {
                    id: definition.binding.clone(),
                    label: definition.label.clone(),
                }
            } else {
                LayoutNode::Action {
                    id: definition.binding.clone(),
                    label: definition.label.clone(),
                }
            };
            counts[0] -= 1; // A reference is one node, not a nested layer.
            expand_layout(
                &resolved, depth, counts, seen, rendered, labels, actions, version, components,
            )?;
        }
        LayoutNode::Widget { id } => {
            if !seen.insert(id.clone()) {
                return Err("Duplicate panel widget".into());
            }
            match id.as_str() {
                "launcher" => rendered.push(Widget::Launcher),
                "tasks" => rendered.push(Widget::Tasks),
                "clock" => rendered.push(Widget::Clock),
                "battery" => rendered.push(Widget::Battery),
                "network" => rendered.push(Widget::Network),
                "audio" => rendered.push(Widget::Audio),
                "bluetooth" => rendered.push(Widget::Bluetooth),
                // Known but unsupported native controls remain Waybar-only.
                "tray" => rendered.push(Widget::Tray),
                _ => return Err("Unsupported panel widget or action".into()),
            }
        }
        LayoutNode::Gap { width } => {
            if !(4..=64).contains(width) {
                return Err("Panel gap width invalid".into());
            }
            rendered.push(Widget::Gap(*width));
        }
        LayoutNode::Divider { width } => {
            if !(6..=32).contains(width) {
                return Err("Panel divider width invalid".into());
            }
            rendered.push(Widget::Divider(*width));
        }
        LayoutNode::Label { text } => {
            if !safe_label(text, 24) {
                return Err("Panel label is not bounded safe ASCII".into());
            }
            counts[1] += 1;
            if counts[1] > MAX_LAYOUT_LABELS {
                return Err("Too many labels".into());
            }
            let index = labels.len() as u8;
            labels.push(text.clone());
            rendered.push(Widget::Label(index));
        }
        LayoutNode::Action { id, label } | LayoutNode::Control { id, label } => {
            let control = matches!(node, LayoutNode::Control { .. });
            let supported = if control {
                [
                    "wifi-toggle",
                    "bluetooth-toggle",
                    "audio-mute",
                    "audio-up",
                    "audio-down",
                ]
                .contains(&id.as_str())
            } else {
                PANEL_ACTIONS.contains(&id.as_str())
                    || (version >= 13 && QUICK_LAUNCH_ACTIONS.contains(&id.as_str()))
            };
            if version < (if control { 7 } else { 6 })
                || !supported
                || !safe_label(label, 16)
                || !seen.insert(format!("action:{id}"))
            {
                return Err("Invalid or duplicate native panel action".into());
            }
            let index = if let Some(index) = actions.iter().position(|item| item.id == *id) {
                if actions[index].label != *label {
                    return Err("Responsive panel action label changed".into());
                }
                index
            } else {
                if actions.len() >= MAX_LAYOUT_ACTIONS {
                    return Err("Too many panel actions".into());
                }
                actions.push(PanelAction {
                    id: id.clone(),
                    label: label.clone(),
                    control,
                });
                actions.len() - 1
            };
            rendered.push(Widget::Action(index as u8));
        }
        LayoutNode::Group { gap, children } => {
            if depth >= MAX_LAYOUT_DEPTH || *gap > 32 || !(1..=6).contains(&children.len()) {
                return Err("Invalid panel group".into());
            }
            for (index, child) in children.iter().enumerate() {
                if index > 0 && *gap > 0 {
                    rendered.push(Widget::Gap(*gap));
                }
                expand_layout(
                    child,
                    depth + 1,
                    counts,
                    seen,
                    rendered,
                    labels,
                    actions,
                    version,
                    components,
                )?;
            }
        }
    }
    Ok(())
}

fn validate_shell(input: ShellInput) -> Result<ShellConfig, Box<dyn Error>> {
    let Some(profile) = ShellProfileKind::parse(&input.profile) else {
        return Err("Unknown RicePlate shell profile".into());
    };
    if input.features.len() > MAX_SHELL_FEATURES {
        return Err("Shell feature list exceeds maximum length".into());
    }
    let mut features = Vec::with_capacity(input.features.len());
    let mut seen = HashSet::with_capacity(input.features.len());
    for raw in input.features {
        let Some(feature) = Feature::parse(&raw) else {
            return Err("Unknown RicePlate shell feature".into());
        };
        if !seen.insert(feature) {
            return Err("Duplicate RicePlate shell feature".into());
        }
        features.push(feature);
    }
    Ok(ShellConfig { profile, features })
}

/// The single recipe ID that receives the XP Luna profile implicitly on
/// schema versions <= 13 (so saved selections keep working).
pub const LEGACY_LUNA_RECIPE_ID: &str = "xp-luna-columns";

fn validate_bars(
    inputs: Vec<BarInput>,
    version: u32,
    components: &[ComponentInput],
    labels: &mut Vec<String>,
    actions: &mut Vec<PanelAction>,
) -> Result<Vec<BarSpec>, Box<dyn Error>> {
    if inputs.is_empty() || inputs.len() > MAX_BARS {
        return Err("Bars list requires 1..=4 entries".into());
    }
    let mut ids = HashSet::with_capacity(inputs.len());
    let mut bars = Vec::with_capacity(inputs.len());
    for bar in inputs {
        let id = bar.id.as_bytes();
        if !(2..=24).contains(&id.len())
            || !id[0].is_ascii_lowercase()
            || !id
                .iter()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'-')
            || !ids.insert(bar.id.clone())
        {
            return Err("Invalid or duplicate bar ID".into());
        }
        let Some(edge) = BarEdge::parse(&bar.edge) else {
            return Err("Bar edge must be top, bottom, left or right".into());
        };
        if !(20..=128).contains(&bar.height) {
            return Err("Bar height must be 20..=128 logical pixels".into());
        }
        if !(-1..=128).contains(&bar.exclusive_zone) {
            return Err("Bar exclusive_zone must be -1..=128".into());
        }
        let Some(outputs) = BarOutputPolicy::parse(&bar.outputs) else {
            return Err("Bar outputs policy must be all or primary".into());
        };
        let mut seen: HashSet<String> = HashSet::new();
        let mut bar_sections: [Vec<Widget>; 3] = std::array::from_fn(|_| Vec::new());
        let mut counts = [0_usize, 0_usize];
        let source = [bar.layout.start, bar.layout.center, bar.layout.end];
        for (index, nodes) in source.iter().enumerate() {
            if nodes.len() > 8 {
                return Err("Too many bar layout roots".into());
            }
            for node in nodes {
                expand_layout(
                    node,
                    1,
                    &mut counts,
                    &mut seen,
                    &mut bar_sections[index],
                    labels,
                    actions,
                    version,
                    components,
                )?;
            }
        }
        if bar_sections.iter().all(Vec::is_empty) {
            return Err("Bar layout must contain at least one item".into());
        }
        bars.push(BarSpec {
            id: bar.id,
            edge,
            height: bar.height,
            exclusive_zone: bar.exclusive_zone,
            outputs,
            auto_hide: bar.auto_hide.unwrap_or(false),
            sections: bar_sections,
        });
    }
    Ok(bars)
}

fn validate_theme_palette(input: ThemePaletteInput) -> Result<ThemePalette, Box<dyn Error>> {
    if !BUNDLED_WALLPAPERS.contains(&input.wallpaper.as_str()) {
        return Err("Theme palette wallpaper must name a bundled wallpaper".into());
    }
    Ok(ThemePalette {
        bar_background: color(&input.bar_background)?,
        bar_foreground: color(&input.bar_foreground)?,
        bar_border: color(&input.bar_border)?,
        dock_background: color(&input.dock_background)?,
        dock_border: color(&input.dock_border)?,
        surface: color(&input.surface)?,
        surface_foreground: color(&input.surface_foreground)?,
        surface_muted: color(&input.surface_muted)?,
        surface_border: color(&input.surface_border)?,
        hover: color(&input.hover)?,
        focus: color(&input.focus)?,
        disabled: color(&input.disabled)?,
        wallpaper: input.wallpaper,
    })
}

fn validate_theme(input: ThemeInput) -> Result<ThemeTokens, Box<dyn Error>> {
    let Some(mode) = ThemeMode::parse(&input.mode) else {
        return Err("Theme mode must be system, light or dark".into());
    };
    let accent = color(&input.accent)?;
    let light = validate_theme_palette(input.light)?;
    let dark = validate_theme_palette(input.dark)?;
    let r = input.radii;
    if r.bar > 32 || r.dock > 32 || r.tile > 32 || r.card > 32 || r.control > 32 || r.window > 32 {
        return Err("Theme corner radii must be 0..=32 logical pixels".into());
    }
    let m = input.metrics;
    if !(20..=40).contains(&m.menubar_height)
        || !(24..=64).contains(&m.dock_tile_min)
        || !(48..=128).contains(&m.dock_tile_max)
        || m.dock_tile_min > m.dock_tile_max
        || !(m.dock_tile_min..=m.dock_tile_max).contains(&m.dock_tile_size)
        || m.dock_padding > 24
        || m.dock_spacing > 24
        || !(2..=24).contains(&m.menubar_item_spacing)
    {
        return Err("Theme metrics exceed bounded layout limits".into());
    }
    if !["Inter", "Liberation Sans"].contains(&input.typography.family.as_str()) {
        return Err("Theme typography family must be Inter or Liberation Sans".into());
    }
    let w = input.typography.weights;
    let weights_valid = [w.regular, w.medium, w.semibold, w.bold]
        .iter()
        .all(|weight| (100..=900).contains(weight))
        && w.regular <= w.medium
        && w.medium <= w.semibold
        && w.semibold <= w.bold;
    if !weights_valid {
        return Err("Theme typography weights must be non-decreasing 100..=900".into());
    }
    Ok(ThemeTokens {
        mode,
        accent,
        light,
        dark,
        radii: ThemeRadii {
            bar: r.bar,
            dock: r.dock,
            tile: r.tile,
            card: r.card,
            control: r.control,
            window: r.window,
        },
        metrics: ThemeMetrics {
            menubar_height: m.menubar_height,
            dock_tile_size: m.dock_tile_size,
            dock_tile_min: m.dock_tile_min,
            dock_tile_max: m.dock_tile_max,
            dock_padding: m.dock_padding,
            dock_spacing: m.dock_spacing,
            menubar_item_spacing: m.menubar_item_spacing,
        },
        typography: ThemeTypography {
            family: input.typography.family,
            weights: ThemeWeights {
                regular: w.regular,
                medium: w.medium,
                semibold: w.semibold,
                bold: w.bold,
            },
        },
    })
}

fn implicit_shell_profile(schema_version: u32, id: &str) -> ShellConfig {
    if schema_version <= 13 && id == LEGACY_LUNA_RECIPE_ID {
        ShellConfig::xp_luna()
    } else {
        ShellConfig::generic()
    }
}

pub fn parse(raw: &str, expected_id: Option<&str>) -> Result<PanelStyle, Box<dyn Error>> {
    if raw.len() > MAX_RECIPE_BYTES {
        return Err("RicePlate recipe exceeds 64 KiB".into());
    }
    let recipe: Recipe = serde_json::from_str(raw)?;
    let id = recipe.id.as_bytes();
    if !(1..=14).contains(&recipe.schema_version)
        || id.len() < 2
        || id.len() > 32
        || !id[0].is_ascii_lowercase()
        || !id
            .iter()
            .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || *b == b'-')
        || expected_id.is_some_and(|expected| expected != recipe.id.as_str())
        || recipe.name.is_empty()
        || recipe.name.chars().count() > 60
        || recipe.name.chars().any(char::is_control)
        || !(28..=64).contains(&recipe.panel.height)
        || !["top", "bottom"].contains(&recipe.panel.position.as_str())
    {
        return Err("RicePlate recipe metadata or dimensions are invalid".into());
    }
    let shell = match (recipe.schema_version, recipe.shell) {
        (14, Some(input)) => validate_shell(input)?,
        (1..=14, None) => implicit_shell_profile(recipe.schema_version, &recipe.id),
        _ => return Err("Shell profile configuration requires schema v14".into()),
    };
    let components = match (recipe.schema_version, recipe.components) {
        (9..=14, Some(definitions)) => validate_components(definitions)?,
        (1..=8, None) => Vec::new(),
        _ => return Err("Component library requires schema v9".into()),
    };
    let widths = match (recipe.schema_version, recipe.panel.metrics) {
        (1, None) => [LAUNCHER_WIDTH, TASK_WIDTH, CLOCK_WIDTH],
        (2..=14, Some(metrics))
            if (64..=256).contains(&metrics.launcher_width)
                && (96..=256).contains(&metrics.task_width)
                && (64..=256).contains(&metrics.clock_width) =>
        {
            [
                metrics.launcher_width,
                metrics.task_width,
                metrics.clock_width,
            ]
        }
        _ => return Err("RicePlate v2/v3 requires bounded metrics; v1 forbids them".into()),
    };
    let mut seen: HashSet<String> = HashSet::new();
    let mut sections: [Vec<Widget>; 3] = std::array::from_fn(|_| Vec::new());
    let mut labels = Vec::new();
    let mut actions = Vec::new();
    match (
        recipe.schema_version,
        recipe.panel.sections,
        recipe.panel.layout,
    ) {
        (1 | 2, Some(source), None) => {
            let selected = [source.start, source.center, source.end];
            for (index, widgets) in selected.into_iter().enumerate() {
                if widgets.len() > 7 {
                    return Err("RicePlate section has more than seven widgets".into());
                }
                for widget in widgets {
                    if !seen.insert(widget.clone()) {
                        return Err("RicePlate recipe duplicates a widget".into());
                    }
                    match widget.as_str() {
                        "launcher" => sections[index].push(Widget::Launcher),
                        "tasks" => sections[index].push(Widget::Tasks),
                        "clock" => sections[index].push(Widget::Clock),
                        "battery" => sections[index].push(Widget::Battery),
                        "network" => sections[index].push(Widget::Network),
                        "audio" => sections[index].push(Widget::Audio),
                        "bluetooth" => sections[index].push(Widget::Bluetooth),
                        "tray" => sections[index].push(Widget::Tray),
                        _ => return Err("Unsupported RicePlate widget or action".into()),
                    }
                }
            }
        }
        (3..=14, None, Some(layout)) => {
            let source = [layout.start, layout.center, layout.end];
            let mut counts = [0_usize, 0_usize];
            for (index, nodes) in source.iter().enumerate() {
                if nodes.len() > 8 {
                    return Err("Too many layout roots".into());
                }
                for node in nodes {
                    expand_layout(
                        node,
                        1,
                        &mut counts,
                        &mut seen,
                        &mut sections[index],
                        &mut labels,
                        &mut actions,
                        recipe.schema_version,
                        &components,
                    )?;
                }
            }
        }
        _ => return Err("Legacy sections and v3 layouts are mutually exclusive".into()),
    }
    if !seen.contains("launcher") && !seen.contains("tasks") {
        return Err("RicePlate requires a launcher or task widget".into());
    }
    let mut compact = None;
    let mut label_padding = 8;
    let mut task_radius = 4;
    let (font_scale, font_bold, item_spacing, hover, focus, disabled) =
        match (recipe.schema_version, recipe.appearance) {
            (10..=14, Some(value))
                if (1..=2).contains(&value.font_scale)
                    && ["regular", "bold"].contains(&value.font_weight.as_str())
                    && value.item_spacing <= 16 =>
            {
                (
                    value.font_scale,
                    value.font_weight == "bold",
                    value.item_spacing,
                    color(&value.hover)?,
                    color(&value.focus)?,
                    color(&value.disabled)?,
                )
            }
            (1..=9, None) => (1, false, 0, 0, 0, 0),
            _ => return Err("Appearance requires validated schema v10 tokens".into()),
        };
    let artwork = match (recipe.schema_version, recipe.artwork) {
        (11..=14, Some(value)) => Some(ArtworkSelection {
            font: if (recipe.schema_version >= 12 && value.font == "builtin-luna-ui")
                || (recipe.schema_version >= 14 && value.font == "builtin-meridian-ui")
            {
                Some(value.font.clone())
            } else {
                asset_id(&value.font, "font-")?
            },
            icons: [
                icon_asset_id(&value.icons.applications, recipe.schema_version)?,
                icon_asset_id(&value.icons.terminal, recipe.schema_version)?,
                icon_asset_id(&value.icons.lock, recipe.schema_version)?,
            ],
        }),
        (1..=10, None) => None,
        _ => return Err("Visual artwork requires the complete schema v11 contract".into()),
    };
    let launcher = match (recipe.schema_version, recipe.panel.launcher) {
        (12..=14, Some(value)) if safe_label(&value.label, 16) && value.radius <= 20 => {
            Some(LauncherDecoration {
                label: value.label,
                background: color(&value.background)?,
                foreground: color(&value.foreground)?,
                radius: value.radius,
            })
        }
        (1..=14, None) => None,
        _ => return Err("Launcher decoration requires bounded schema v12 tokens".into()),
    };
    let mut desktop_icons = Vec::new();
    let mut native_menu = None;
    let composition = match (recipe.schema_version, recipe.composition) {
        (8..=14, Some(input)) => Some(validate_composition(
            input,
            &components,
            recipe.schema_version,
        )?),
        (1..=7, None) => None,
        _ => return Err("Desktop composition requires schema v8 or newer".into()),
    };
    match (
        recipe.schema_version,
        recipe.menu,
        recipe.desktop,
        recipe.tokens,
        recipe.responsive,
    ) {
        (version @ 4..=14, Some(menu), Some(desktop), Some(tokens), Some(responsive)) => {
            let start = if is_start_menu(&menu, version) {
                Some(validate_start_menu(&menu)?)
            } else {
                validate_menu(&menu, version)?;
                None
            };
            let palette = match (version, menu.colors) {
                (12..=14, Some(value)) => Some(MenuPalette {
                    background: color(&value.background)?,
                    foreground: color(&value.foreground)?,
                    header: color(&value.header)?,
                    header_foreground: color(&value.header_foreground)?,
                    selection: color(&value.selection)?,
                }),
                (_, None) => None,
                _ => return Err("Menu colors require schema v12".into()),
            };
            native_menu = Some(NativeMenu {
                title: menu.title,
                palette,
                start,
                presentation: match menu.presentation.as_deref() {
                    Some("sidebar") => MenuPresentation::Sidebar,
                    Some("columns") => MenuPresentation::Columns,
                    _ => MenuPresentation::Tabs,
                },
                groups: menu
                    .groups
                    .into_iter()
                    .map(|group| NativeMenuGroup {
                        title: group.title,
                        actions: group.actions,
                        content: group.content.map(|sections| {
                            sections
                                .into_iter()
                                .map(|section| {
                                    let kind = match section.kind.as_str() {
                                        "actions" => MenuContentKind::Actions,
                                        "favorites" => MenuContentKind::Favorites,
                                        "apps-list" => MenuContentKind::AppsList,
                                        "apps-grid" => MenuContentKind::AppsGrid,
                                        "pinned" => MenuContentKind::Pinned,
                                        "frequent" => MenuContentKind::Frequent,
                                        _ => unreachable!("validated menu content source"),
                                    };
                                    NativeMenuContent {
                                        kind,
                                        title: section.title,
                                        limit: section.limit as usize,
                                    }
                                })
                                .collect()
                        }),
                    })
                    .collect(),
            });
            desktop_icons = match (version, desktop.icons) {
                (4, None) => Vec::new(),
                (5..=14, Some(icons)) => validate_icons(icons)?,
                _ => return Err("Schema v5 requires icons; v4 forbids them".into()),
            };
            let bundled = BUNDLED_WALLPAPERS.contains(&desktop.wallpaper.as_str());
            let private_asset = version >= 6
                && desktop.wallpaper.len() == 70
                && desktop.wallpaper.starts_with("asset-")
                && desktop.wallpaper.as_bytes()[6..]
                    .iter()
                    .all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase());
            if !(bundled || private_asset)
                || tokens.label_padding > 16
                || tokens.task_radius > 12
                || !(480..=1440).contains(&responsive.compact_max_width)
            {
                return Err("Invalid v4 desktop, visual tokens or breakpoint".into());
            }
            label_padding = tokens.label_padding;
            task_radius = tokens.task_radius;
            let mut smaller: [Vec<Widget>; 3] = std::array::from_fn(|_| Vec::new());
            let mut compact_seen = HashSet::new();
            let mut counts = [0_usize, 0_usize];
            for (index, nodes) in [
                responsive.compact_layout.start,
                responsive.compact_layout.center,
                responsive.compact_layout.end,
            ]
            .iter()
            .enumerate()
            {
                if nodes.len() > 8 {
                    return Err("Too many compact panel roots".into());
                }
                for node in nodes {
                    expand_layout(
                        node,
                        1,
                        &mut counts,
                        &mut compact_seen,
                        &mut smaller[index],
                        &mut labels,
                        &mut actions,
                        version,
                        &components,
                    )?;
                }
            }
            if !compact_seen.contains("launcher") && !compact_seen.contains("tasks") {
                return Err("Compact panel lacks launcher or task list".into());
            }
            compact = Some((responsive.compact_max_width, smaller));
        }
        (1..=3, None, None, None, None) => {}
        _ => return Err("Shell menu, desktop, tokens and responsive require schema v4".into()),
    }
    let (bars, bar_labels, bar_actions) = match (recipe.schema_version, recipe.bars) {
        (14, Some(inputs)) => {
            let mut bar_labels = Vec::new();
            let mut bar_actions = Vec::new();
            let parsed = validate_bars(
                inputs,
                recipe.schema_version,
                &components,
                &mut bar_labels,
                &mut bar_actions,
            )?;
            (parsed, Some(bar_labels), Some(bar_actions))
        }
        (1..=14, None) => (
            vec![BarSpec {
                id: "primary".to_owned(),
                edge: if recipe.panel.position == "top" {
                    BarEdge::Top
                } else {
                    BarEdge::Bottom
                },
                height: recipe.panel.height,
                exclusive_zone: recipe.panel.height as i32,
                outputs: BarOutputPolicy::All,
                auto_hide: false,
                sections: sections.clone(),
            }],
            None,
            None,
        ),
        _ => return Err("Multiple bars require schema v14".into()),
    };
    let theme = match (recipe.schema_version, recipe.theme) {
        (14, Some(input)) => Some(validate_theme(input)?),
        (1..=14, None) => None,
        _ => return Err("Theme design tokens require schema v14".into()),
    };
    let initial_scheme = match theme.as_ref().map(|t| t.mode) {
        Some(ThemeMode::Dark) => ColorScheme::Dark,
        _ => ColorScheme::Light,
    };
    let primary_bar = &bars[0];
    let has_explicit_bars = bar_actions.is_some();
    let mut style = PanelStyle {
        id: recipe.id,
        keyboard_label: None,
        height: if has_explicit_bars {
            primary_bar.height
        } else {
            recipe.panel.height
        },
        top: if has_explicit_bars {
            primary_bar.edge == BarEdge::Top
        } else {
            recipe.panel.position == "top"
        },
        widths,
        sections: if has_explicit_bars {
            primary_bar.sections.clone()
        } else {
            sections
        },
        labels: bar_labels.unwrap_or(labels),
        actions: bar_actions.unwrap_or(actions),
        compact: if has_explicit_bars { None } else { compact },
        label_padding,
        task_radius,
        font_scale,
        font_bold,
        item_spacing,
        hover,
        focus,
        disabled,
        background: color(&recipe.colors.background)?,
        foreground: color(&recipe.colors.foreground)?,
        active: color(&recipe.colors.active)?,
        launcher,
        desktop_icons,
        composition,
        menu: native_menu,
        artwork,
        native_art: None,
        hide_battery: false,
        shell,
        bars,
        theme,
        active_scheme: initial_scheme,
        accent_override: None,
        look: crate::look::Look::default(),
    };
    if style.theme.is_some() {
        style.apply_color_scheme(initial_scheme, None);
    }
    Ok(style)
}

pub fn load(name_or_path: &str) -> Result<PanelStyle, Box<dyn Error>> {
    let (raw, expected): (String, Option<&str>) = match name_or_path {
        "classic" => (
            include_str!("../../../ricebowl/de/resources/recipes/classic.json").into(),
            Some("classic"),
        ),
        "chrome" => (
            include_str!("../../../ricebowl/de/resources/recipes/chrome.json").into(),
            Some("chrome"),
        ),
        "xp-luna-columns" => (
            include_str!("../../../examples/wayland/xp-luna-columns.json").into(),
            Some("xp-luna-columns"),
        ),
        "meridian" => (
            include_str!("../../../examples/wayland/meridian.json").into(),
            Some("meridian"),
        ),
        "win10" => (
            include_str!("../../../examples/wayland/win10.json").into(),
            Some("win10"),
        ),
        "phantom" => (
            include_str!("../../../examples/wayland/phantom.json").into(),
            Some("phantom"),
        ),
        path => {
            let path = Path::new(path);
            if !path.is_absolute() {
                return Err(
                    "Choose classic, chrome, xp-luna-columns, meridian, win10, phantom or an absolute private JSON path"
                        .into(),
                );
            }
            let file = OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
                .open(path)?;
            let metadata = file.metadata()?;
            // Verify the opened inode, never just path metadata; no symlinks,
            // world/group-readable recipes, foreign owners, devices or pipes.
            if !metadata.is_file()
                || metadata.uid() != unsafe { libc::geteuid() }
                || metadata.mode() & 0o077 != 0
                || metadata.len() > MAX_RECIPE_BYTES as u64
            {
                return Err("Custom RicePlate recipe must be an owner-private regular file".into());
            }
            let mut data = Vec::new();
            file.take(MAX_RECIPE_BYTES as u64 + 1)
                .read_to_end(&mut data)?;
            if data.len() > MAX_RECIPE_BYTES {
                return Err("Recipe exceeds 64 KiB".into());
            }
            (String::from_utf8(data)?, None)
        }
    };
    parse(&raw, expected)
}

fn width_for(style: &PanelStyle, widget: Widget, tasks: usize) -> u32 {
    match widget {
        Widget::Launcher => style.widths[0],
        Widget::Clock => {
            if style.font_scale == 1 {
                style.widths[2]
            } else {
                style.widths[2].max(18 * 8 * style.font_scale)
            }
        }
        // XP's notification area uses tightly packed 16px status glyphs,
        // whereas the other recipes intentionally retain readable labels.
        Widget::Notifications if style.has(Feature::Win10Taskbar) => {
            crate::win10_tray::ACTION_CENTER_WIDTH
        }
        Widget::Network
        | Widget::Audio
        | Widget::Bluetooth
        | Widget::Keyboard
        | Widget::Notifications
            if style.status_cards() =>
        {
            28
        }
        Widget::Battery if style.has(Feature::Win10Taskbar) => 30,
        Widget::Battery if style.has(Feature::TrayStatusCards) => 70,
        Widget::Battery
        | Widget::Network
        | Widget::Audio
        | Widget::Bluetooth
        | Widget::Keyboard
        | Widget::Notifications => 64 * style.font_scale,
        Widget::Tray => crate::tray::WIDTH,
        Widget::Tasks => tasks as u32 * style.widths[1],
        Widget::Search(width) => width,
        Widget::TaskView => crate::win10_taskbar::TASK_VIEW_WIDTH,
        Widget::Gap(width) => width,
        Widget::Divider(width) => width,
        Widget::Label(index) => {
            style.labels[index as usize].len() as u32 * 8 * style.font_scale
                + style.label_padding * 2
        }
        Widget::Action(index) => {
            if style.has(Feature::MeridianDock) && !style.top {
                return style
                    .theme
                    .as_ref()
                    .map_or(48, |theme| theme.metrics.dock_tile_size);
            }
            let action = &style.actions[index as usize];
            if style.has(Feature::TaskbarQuickLaunch)
                && crate::quick_launch::is_icon_button(&action.id)
            {
                return 32; // XP quick-launch glyphs, not wide text buttons.
            }
            (action.label.len() as u32).max(if action.control && style.font_scale > 1 {
                11
            } else {
                0
            }) * 8
                * style.font_scale
                + style.label_padding * 2
                + 8
        }
    }
}

pub fn layout(style: &PanelStyle, screen_width: u32, tasks: usize) -> Vec<PlacedWidget> {
    let sections = match &style.compact {
        Some((threshold, compact)) if screen_width <= *threshold => compact,
        _ => &style.sections,
    };
    // A wide search box falls back to its icon on narrow screens, also for
    // recipes whose explicit bars declare no compact layout.
    let width_for = |style: &PanelStyle, widget: Widget, tasks: usize| match widget {
        Widget::Search(width) if screen_width <= 1024 => {
            width.min(crate::win10_taskbar::SEARCH_ICON_WIDTH)
        }
        _ => width_for(style, widget, tasks),
    };
    // A tray is an interactive region. Do not reserve fake hit targets on
    // narrow displays where it would eliminate the only task slot.
    let tray_enabled = screen_width
        >= style
            .widths
            .iter()
            .sum::<u32>()
            .saturating_add(crate::tray::WIDTH + 8);
    let fixed_width: u32 = sections
        .iter()
        .flatten()
        .filter(|&&w| w != Widget::Tasks && (w != Widget::Tray || tray_enabled))
        .filter(|&&w| !(style.hide_battery && w == Widget::Battery))
        .map(|&w| width_for(style, w, 0))
        .sum();
    let section_gaps: u32 = sections
        .iter()
        .map(|section| {
            let n = section
                .iter()
                .filter(|&&w| !(style.hide_battery && w == Widget::Battery))
                .count();
            n.saturating_sub(1) as u32 * style.item_spacing
        })
        .sum();
    let fixed_width = fixed_width.saturating_add(section_gaps);
    let optional = [
        Widget::Battery,
        Widget::Audio,
        Widget::Network,
        Widget::Bluetooth,
    ];
    let enabled = optional.map(|widget| {
        !(style.hide_battery && widget == Widget::Battery)
            && sections.iter().flatten().any(|&w| w == widget)
    });
    // Subtract the *actual* recipe-specific widths. XP Luna uses 28px
    // status glyphs, not the 64px text indicators of other rices.
    let optional_width = optional
        .iter()
        .zip(enabled.iter())
        .filter(|(_, present)| **present)
        .map(|(widget, _)| width_for(style, *widget, 0))
        .sum::<u32>();
    let without_status = fixed_width.saturating_sub(optional_width);
    let has_clock = sections.iter().flatten().any(|&w| w == Widget::Clock);
    let show_clock = !has_clock || screen_width >= without_status;
    let mut effective_fixed = without_status.saturating_sub(if show_clock || !has_clock {
        0
    } else {
        width_for(style, Widget::Clock, 0)
    });
    let baseline_slots = screen_width.saturating_sub(effective_fixed + 8) / style.widths[1];
    let mut show_status = [false; 4];
    // Preserve task capacity, adding lower-priority read-only indicators only
    // when the next one does not cost an existing visible task group.
    for (index, present) in enabled.into_iter().enumerate() {
        if !present {
            continue;
        }
        let next_width = effective_fixed + width_for(style, optional[index], 0);
        let slots = screen_width.saturating_sub(next_width + 8) / style.widths[1];
        // XP always reserves its notification-area icons when one task slot
        // remains, and so does Win10: its pins must not push them out.
        // Other rices retain the original task-first policy.
        let fits = if style.status_cards() {
            slots >= 1
        } else {
            slots >= tasks.min(MAX_TRACKED_TASKS) as u32 || slots == baseline_slots
        };
        if screen_width >= next_width && fits {
            show_status[index] = true;
            effective_fixed = next_width;
        }
    }
    let visible = tasks
        .min(MAX_TRACKED_TASKS)
        .min((screen_width.saturating_sub(effective_fixed + 8) / style.widths[1]) as usize);
    let is_visible = |widget: Widget| -> bool {
        if widget == Widget::Tray {
            return tray_enabled;
        }
        if widget == Widget::Clock {
            return show_clock;
        }
        if let Some(index) = optional.iter().position(|&candidate| candidate == widget) {
            return show_status[index];
        }
        true
    };
    let section_width = |widgets: &[Widget]| -> u32 {
        let visible_widgets: Vec<_> = widgets
            .iter()
            .filter(|&&w| is_visible(w))
            .filter(|&&w| width_for(style, w, visible) > 0)
            .collect();
        visible_widgets
            .iter()
            .map(|&&w| width_for(style, w, visible))
            .sum::<u32>()
            .saturating_add(visible_widgets.len().saturating_sub(1) as u32 * style.item_spacing)
    };
    let widths: [u32; 3] = std::array::from_fn(|i| section_width(&sections[i]));
    let end_x = screen_width.saturating_sub(widths[2]);
    let middle_x = (screen_width.saturating_sub(widths[1]) / 2)
        .max(widths[0])
        .min(end_x.saturating_sub(widths[1]));
    let mut result = Vec::new();
    for (index, begin) in [0, middle_x, end_x].into_iter().enumerate() {
        let mut x = begin;
        let mut placed_one = false;
        for &widget in &sections[index] {
            if !is_visible(widget) {
                continue;
            }
            let width = width_for(style, widget, visible);
            if width > 0 {
                if placed_one {
                    x = x.saturating_add(style.item_spacing);
                }
                result.push(PlacedWidget { widget, x, width });
                x = x.saturating_add(width);
                placed_one = true;
            }
        }
    }
    result
}

pub fn task_view(
    style: &PanelStyle,
    screen_width: u32,
    tasks: usize,
    offset: usize,
) -> Option<TaskViewport> {
    let item = layout(style, screen_width, tasks)
        .into_iter()
        .find(|placed| placed.widget == Widget::Tasks)?;
    let slots = (item.width / style.widths[1]) as usize;
    if slots == 0 {
        return None;
    }
    let overflowing = tasks > slots;
    let start = if overflowing {
        offset.min(tasks - slots)
    } else {
        0
    };
    let controls = if overflowing {
        PAGE_BUTTON_WIDTH * 2
    } else {
        0
    };
    let content_width = item.width.saturating_sub(controls);
    Some(TaskViewport {
        start,
        slots,
        cell_width: content_width / slots as u32,
        content_width,
        prev: overflowing && start > 0,
        next: overflowing && start + slots < tasks,
    })
}

pub fn hit(
    x: f64,
    screen_width: u32,
    tasks: usize,
    offset: usize,
    style: &PanelStyle,
) -> Option<Hit> {
    if !x.is_finite() || x < 0.0 || x >= f64::from(screen_width) {
        return None;
    }
    for item in layout(style, screen_width, tasks) {
        if x < f64::from(item.x) || x >= f64::from(item.x + item.width) {
            continue;
        }
        return match item.widget {
            Widget::Launcher => Some(Hit::Launcher),
            Widget::Search(_) => Some(Hit::Search),
            Widget::TaskView => Some(Hit::TaskView),
            Widget::Tasks => {
                let view = task_view(style, screen_width, tasks, offset)?;
                let local = x - f64::from(item.x);
                if local >= f64::from(view.content_width) {
                    if local < f64::from(view.content_width + PAGE_BUTTON_WIDTH) && view.prev {
                        Some(Hit::PreviousTasks)
                    } else if local >= f64::from(view.content_width + PAGE_BUTTON_WIDTH)
                        && view.next
                    {
                        Some(Hit::NextTasks)
                    } else {
                        None
                    }
                } else {
                    let index = ((local / f64::from(view.cell_width)) as usize).min(view.slots - 1);
                    Some(Hit::Task(view.start + index))
                }
            }
            Widget::Clock => Some(Hit::Clock),
            Widget::Action(index) => Some(Hit::Action(index)),
            Widget::Tray => Some(Hit::Tray(
                ((x - f64::from(item.x)) / f64::from(crate::tray::SLOT_WIDTH)) as usize,
            )),
            Widget::Battery
            | Widget::Network
            | Widget::Audio
            | Widget::Bluetooth
            | Widget::Keyboard
            | Widget::Notifications
                if style.status_cards() =>
            {
                Some(Hit::Status(item.widget))
            }
            Widget::Battery
            | Widget::Network
            | Widget::Audio
            | Widget::Bluetooth
            | Widget::Keyboard
            | Widget::Notifications => None,
            Widget::Gap(_) | Widget::Divider(_) | Widget::Label(_) => None,
        };
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    const ACTIONS_V6: &str = include_str!("../../../tests/fixtures/riceplate-actions-v6.json");
    const CONTROLS_V7: &str = include_str!("../../../tests/fixtures/riceplate-controls-v7.json");
    const LAYOUT_V8: &str = include_str!("../../../tests/fixtures/riceplate-layout-v8.json");
    const COMPONENTS_V9: &str =
        include_str!("../../../tests/fixtures/riceplate-components-v9.json");
    const APPEARANCE_V10: &str =
        include_str!("../../../tests/fixtures/riceplate-appearance-v10.json");
    const XP_LUNA_V12: &str = include_str!("../../../examples/wayland/xp-luna.json");
    const XP_LUNA_COLUMNS_V12: &str =
        include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json");
    const XP_LUNA_COLUMNS: &str = include_str!("../../../examples/wayland/xp-luna-columns.json");

    fn repository_file(relative: &str) -> String {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        std::fs::read_to_string(root.join(relative)).unwrap()
    }

    /// The fixture op language shared with tests/test_recipe_v13_parity.py.
    fn apply_ops(mut document: serde_json::Value, ops: &[serde_json::Value]) -> serde_json::Value {
        for op in ops {
            let pointer = op[1].as_str().unwrap();
            let (parent, key) = pointer.rsplit_once('/').unwrap();
            let key = key.replace("~1", "/").replace("~0", "~");
            let container = document.pointer_mut(parent).unwrap();
            match (op[0].as_str().unwrap(), container) {
                ("set", serde_json::Value::Array(items)) => {
                    let index: usize = key.parse().unwrap();
                    if index == items.len() {
                        items.push(op[2].clone());
                    } else {
                        items[index] = op[2].clone();
                    }
                }
                ("set", serde_json::Value::Object(map)) => {
                    map.insert(key, op[2].clone());
                }
                ("delete", serde_json::Value::Array(items)) => {
                    items.remove(key.parse::<usize>().unwrap());
                }
                ("delete", serde_json::Value::Object(map)) => {
                    map.remove(&key).unwrap();
                }
                (name, _) => panic!("unsupported fixture op {name}"),
            }
        }
        document
    }

    fn start_json(start: &StartMenu) -> serde_json::Value {
        serde_json::json!({
            "pinned": start.pinned,
            "pinned_limit": start.pinned_limit,
            "frequent_limit": start.frequent_limit,
            "right": start.right,
            "footer": start.footer,
        })
    }

    #[test]
    fn v13_shared_fixture_cases_match_python() {
        let cases: serde_json::Value =
            serde_json::from_str(&repository_file("tests/fixtures/recipe-v13/cases.json")).unwrap();
        assert_eq!(cases["fixture_version"], 1);
        let list = cases["cases"].as_array().unwrap();
        assert!(list.len() >= 40);
        for case in list {
            let name = case["name"].as_str().unwrap();
            let base: serde_json::Value =
                serde_json::from_str(&repository_file(case["base"].as_str().unwrap())).unwrap();
            let document = apply_ops(base, case["ops"].as_array().unwrap());
            let raw = serde_json::to_string_pretty(&document).unwrap();
            let result = parse(&raw, None);
            assert_eq!(
                result.is_ok(),
                case["valid"].as_bool().unwrap(),
                "{name}: {:?}",
                result.as_ref().err().map(ToString::to_string)
            );
            if let (Ok(style), Some(expected)) = (result, case.get("start")) {
                let start = style.menu.as_ref().and_then(|menu| menu.start.as_ref());
                assert_eq!(
                    start.map(start_json).unwrap_or(serde_json::Value::Null),
                    *expected,
                    "{name}"
                );
            }
        }
        for case in cases["raw_cases"].as_array().unwrap() {
            let raw = repository_file(&format!(
                "tests/fixtures/recipe-v13/{}",
                case["file"].as_str().unwrap()
            ));
            assert!(parse(&raw, None).is_err());
            let control = raw.replacen(case["control_remove"].as_str().unwrap(), "", 1);
            assert_ne!(control, raw);
            assert_eq!(parse(&control, None).unwrap().id, "duplicate-start");
        }
    }

    #[test]
    fn v14_shared_fixture_cases_match_python() {
        let cases: serde_json::Value =
            serde_json::from_str(&repository_file("tests/fixtures/recipe-v14/cases.json")).unwrap();
        assert_eq!(cases["fixture_version"], 1);
        let list = cases["cases"].as_array().unwrap();
        assert!(list.len() >= 18);
        for case in list {
            let name = case["name"].as_str().unwrap();
            let base: serde_json::Value =
                serde_json::from_str(&repository_file(case["base"].as_str().unwrap())).unwrap();
            let document = apply_ops(base, case["ops"].as_array().unwrap());
            let raw = serde_json::to_string_pretty(&document).unwrap();
            let result = parse(&raw, None);
            assert_eq!(
                result.is_ok(),
                case["valid"].as_bool().unwrap(),
                "{name}: {:?}",
                result.as_ref().err().map(ToString::to_string)
            );
            if let (Ok(style), Some(expected)) = (result, case.get("effective_shell")) {
                let actual = serde_json::json!({
                    "profile": style.profile().as_str(),
                    "features": style
                        .shell
                        .features
                        .iter()
                        .map(|feature| feature.as_str())
                        .collect::<Vec<_>>(),
                });
                assert_eq!(actual, *expected, "{name}");
            }
        }
    }

    #[test]
    fn v14_theme_switches_light_and_dark_without_restart() {
        let mut luna = parse(XP_LUNA_COLUMNS, Some("xp-luna-columns")).unwrap();
        assert!(luna.theme.is_none());
        assert!(!luna.apply_color_scheme(ColorScheme::Dark, None));

        let cases: serde_json::Value =
            serde_json::from_str(&repository_file("tests/fixtures/recipe-v14/cases.json")).unwrap();
        let case = cases["cases"]
            .as_array()
            .unwrap()
            .iter()
            .find(|c| c["name"] == "v14-theme-design-tokens-valid")
            .unwrap();
        let base: serde_json::Value =
            serde_json::from_str(&repository_file(case["base"].as_str().unwrap())).unwrap();
        let document = apply_ops(base, case["ops"].as_array().unwrap());
        let mut style = parse(&serde_json::to_string(&document).unwrap(), None).unwrap();
        assert_eq!(style.active_scheme, ColorScheme::Light);
        assert_eq!(style.background, 0xffe8_eef5);
        assert!(style.apply_color_scheme(ColorScheme::Dark, None));
        assert_eq!(style.active_scheme, ColorScheme::Dark);
        assert_eq!(style.background, 0xff1f_242d);
        assert!(!style.apply_color_scheme(ColorScheme::Dark, None));
        assert!(style.apply_color_scheme(ColorScheme::Light, Some(0xff3a_7ff5)));
        assert_eq!(style.active_accent(), 0xff3a_7ff5);
        assert_eq!(style.background, 0xffe8_eef5);
    }

    #[test]
    fn bundled_meridian_loads_with_dual_bars_and_theme() {
        let style = load("meridian").expect("bundled meridian recipe must parse");
        assert_eq!(style.id, "meridian");
        assert_eq!(style.profile(), ShellProfileKind::Meridian);
        assert!(style.has(Feature::MeridianMenubar));
        assert!(style.has(Feature::MeridianDock));
        assert!(style.has(Feature::MeridianDesktop));
        assert!(style.has(Feature::WindowChromeMeridian));
        assert!(!style.has(Feature::TaskbarXpChrome));
        assert_eq!(style.bars.len(), 2);
        assert_eq!(style.bars[0].id, "menubar");
        assert_eq!(style.bars[0].edge, BarEdge::Top);
        assert_eq!(style.bars[0].height, 24);
        assert_eq!(style.bars[0].outputs, BarOutputPolicy::All);
        assert_eq!(style.bars[1].id, "dock");
        assert_eq!(style.bars[1].edge, BarEdge::Bottom);
        assert_eq!(style.bars[1].outputs, BarOutputPolicy::Primary);
        assert!(style
            .all_bar_widgets()
            .all(|w| !matches!(w, Widget::Launcher | Widget::Tasks)));
        let theme = style.theme.as_ref().expect("meridian theme tokens");
        assert_eq!(theme.metrics.menubar_height, 24);
        assert_eq!(theme.metrics.dock_tile_size, 48);
        assert_eq!(theme.typography.family, "Inter");
    }

    #[test]
    fn v13_oversize_limit_and_exposed_start_structure() {
        let trimmed = XP_LUNA_COLUMNS.trim_end_matches('\n');
        let exact = format!("{trimmed}{}", " ".repeat(MAX_RECIPE_BYTES - trimmed.len()));
        assert!(parse(&exact, Some("xp-luna-columns")).is_ok());
        assert!(parse(&format!("{exact} "), Some("xp-luna-columns")).is_err());

        let style = parse(XP_LUNA_COLUMNS, Some("xp-luna-columns")).unwrap();
        assert_eq!(style.height, 30, "decision D3: 30 px Luna taskbar");
        let menu = style.menu.as_ref().unwrap();
        let start = menu.start.as_ref().unwrap();
        assert_eq!(start.pinned, ["internet", "email"]);
        assert_eq!((start.pinned_limit, start.frequent_limit), (4, 6));
        assert_eq!(start.right.len(), 3);
        assert_eq!(start.footer, ["log-off", "turn-off"]);
        let kinds: Vec<_> = menu.groups[0]
            .content
            .as_ref()
            .unwrap()
            .iter()
            .map(|section| section.kind)
            .collect();
        assert_eq!(kinds, [MenuContentKind::Pinned, MenuContentKind::Frequent]);
        // The groups stay the canonical flat list for search, pins and AT-SPI.
        assert_eq!(menu.groups.len(), 5);
        assert_eq!(menu.groups[4].actions, start.footer);

        // A frozen v12 Luna file keeps its v12 meaning, with no Start layout.
        let v12 = parse(XP_LUNA_COLUMNS_V12, Some("xp-luna-columns")).unwrap();
        assert_eq!(v12.height, 40);
        assert!(v12.menu.as_ref().unwrap().start.is_none());
        for source in [XP_LUNA_V12, ACTIONS_V6, CONTROLS_V7, APPEARANCE_V10] {
            assert!(parse(source, None).unwrap().menu.unwrap().start.is_none());
        }
        // Quick Launch identifiers are v13-only panel actions.
        let mut value: serde_json::Value = serde_json::from_str(XP_LUNA_COLUMNS).unwrap();
        value["panel"]["layout"]["start"][3] =
            serde_json::json!({"type": "action", "id": "internet", "label": "Internet"});
        value["responsive"]["compact_layout"]["start"][2] =
            serde_json::json!({"type": "action", "id": "internet", "label": "Internet"});
        let quick = parse(&value.to_string(), None).unwrap();
        assert!(quick
            .actions
            .iter()
            .any(|action| action.id == "internet" && !action.control));
        let mut legacy: serde_json::Value = serde_json::from_str(XP_LUNA_COLUMNS_V12).unwrap();
        legacy["panel"]["layout"]["start"][3] = value["panel"]["layout"]["start"][3].clone();
        legacy["responsive"]["compact_layout"]["start"][2] =
            value["responsive"]["compact_layout"]["start"][2].clone();
        assert!(parse(&legacy.to_string(), None).is_err());
    }

    #[test]
    fn v12_luna_styles_are_data_driven_and_legacy_versions_fail_closed() {
        let style = parse(XP_LUNA_V12, Some("xp-luna")).unwrap();
        assert_eq!(style.launcher.as_ref().unwrap().label, "start");
        assert_eq!(
            style.launcher.as_ref().unwrap().background,
            color("#398c29").unwrap()
        );
        assert_ne!(style.launcher.as_ref().unwrap().background, style.active);
        assert_eq!(
            style.menu.as_ref().unwrap().palette.unwrap().background,
            color("#fffdf1").unwrap()
        );
        assert_eq!(layout(&style, 1366, 3)[0].widget, Widget::Launcher);
        assert_eq!(layout(&style, 800, 3)[0].widget, Widget::Launcher);

        let mut value: serde_json::Value = serde_json::from_str(XP_LUNA_V12).unwrap();
        value["schema_version"] = serde_json::json!(11);
        assert!(parse(&value.to_string(), None).is_err());
        value["schema_version"] = serde_json::json!(12);
        value["panel"]["launcher"]["radius"] = serde_json::json!(21);
        assert!(parse(&value.to_string(), None).is_err());
        value["panel"]["launcher"]["radius"] = serde_json::json!(16);
        value["menu"]["colors"]["foreground"] = serde_json::json!("url(sh)");
        assert!(parse(&value.to_string(), None).is_err());
    }

    #[test]
    fn v11_artwork_is_bounded_and_legacy_v10_does_not_accept_it() {
        let mut data: serde_json::Value = serde_json::from_str(APPEARANCE_V10).unwrap();
        data["schema_version"] = serde_json::json!(11);
        data["artwork"] = serde_json::json!({
            "font": "builtin",
            "icons": {"applications": "builtin", "terminal": "builtin", "lock": "builtin"},
        });
        let style = parse(&data.to_string(), None).unwrap();
        assert!(style.artwork.is_some());
        assert!(style
            .artwork
            .as_ref()
            .unwrap()
            .icons
            .iter()
            .all(Option::is_none));
        data["artwork"]["font"] = serde_json::json!(format!("font-{}", "a".repeat(64)));
        assert!(parse(&data.to_string(), None)
            .unwrap()
            .artwork
            .unwrap()
            .font
            .is_some());
        data["artwork"]["icons"]["terminal"] = serde_json::json!("../../bin/sh");
        assert!(parse(&data.to_string(), None).is_err());
        data["artwork"]["icons"]["terminal"] = serde_json::json!("builtin");
        data["schema_version"] = serde_json::json!(10);
        assert!(parse(&data.to_string(), None).is_err());
        data.as_object_mut().unwrap().remove("artwork");
        assert!(parse(&data.to_string(), None).is_ok());
    }

    #[test]
    fn bundled_luna_columns_is_resolved_without_a_private_recipe_file() {
        let style = load("xp-luna-columns").expect("bundled Luna must be loadable by name");
        assert_eq!(style.id, "xp-luna-columns");
        assert_eq!(style.launcher.as_ref().unwrap().label, "start");
        assert!(style.menu.is_some());
        assert!(load("unknown-private-rice").is_err());
    }

    #[test]
    fn luna_builtin_icons_are_opt_in_v12_without_recipe_paths() {
        let source = include_str!("../../../examples/wayland/xp-luna-columns.json");
        let mut data: serde_json::Value = serde_json::from_str(source).unwrap();
        let style = parse(source, Some("xp-luna-columns")).unwrap();
        assert!(style
            .artwork
            .unwrap()
            .icons
            .iter()
            .all(|icon| icon.as_deref() == Some("builtin-luna")));
        data["schema_version"] = serde_json::json!(11);
        assert!(parse(&data.to_string(), None).is_err());
        data["schema_version"] = serde_json::json!(12);
        data["artwork"]["icons"]["lock"] = serde_json::json!("builtin-luna/../../etc");
        assert!(parse(&data.to_string(), None).is_err());
        data["artwork"]["icons"]["lock"] = serde_json::json!("builtin-luna");
        data["artwork"]["font"] = serde_json::json!("builtin-luna");
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn v10_appearance_affects_geometry_and_rejects_unsafe_tokens() {
        let fixture = parse(APPEARANCE_V10, Some("styled-panel")).unwrap();
        assert_eq!(fixture.font_scale, 2);
        assert_eq!(fixture.item_spacing, 6);
        let mut data: serde_json::Value = serde_json::from_str(COMPONENTS_V9).unwrap();
        data["schema_version"] = serde_json::json!(10);
        data["appearance"] = serde_json::json!({
            "font_scale": 2, "font_weight": "bold", "item_spacing": 6,
            "hover": "#336699", "focus": "#ffffff", "disabled": "#7a7a7a"
        });
        let style = parse(&data.to_string(), None).unwrap();
        let legacy = parse(COMPONENTS_V9, None).unwrap();
        assert_eq!(style.font_scale, 2);
        assert!(style.font_bold);
        assert_eq!(style.item_spacing, 6);
        assert_ne!(style.hover, style.active);
        let wide = layout(&style, 1366, 1);
        let label = wide
            .iter()
            .find(|w| matches!(w.widget, Widget::Label(_)))
            .unwrap();
        let old_label = layout(&legacy, 1366, 1)
            .into_iter()
            .find(|w| matches!(w.widget, Widget::Label(_)))
            .unwrap();
        assert!(label.width > old_label.width);
        for (path, bad) in [
            ("/appearance/font_scale", serde_json::json!(3)),
            ("/appearance/font_weight", serde_json::json!("script")),
            ("/appearance/item_spacing", serde_json::json!(17)),
            ("/appearance/focus", serde_json::json!("evil")),
        ] {
            let mut invalid = data.clone();
            *invalid.pointer_mut(path).unwrap() = bad;
            assert!(parse(&invalid.to_string(), None).is_err(), "{path}");
        }
        data.as_object_mut().unwrap().remove("appearance");
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn native_luna_status_icons_have_compact_xp_tray_width() {
        let columns = parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let legacy = parse(
            include_str!("../../../examples/wayland/xp-luna.json"),
            Some("xp-luna"),
        )
        .unwrap();
        assert_eq!(width_for(&columns, Widget::Network, 0), 28);
        assert_eq!(width_for(&columns, Widget::Audio, 0), 28);
        assert_eq!(width_for(&columns, Widget::Battery, 0), 70);
        assert_eq!(width_for(&legacy, Widget::Network, 0), 64);
        assert_eq!(
            columns.artwork.as_ref().and_then(|art| art.font.as_deref()),
            Some("builtin-luna-ui")
        );
    }

    #[test]
    fn v9_resolves_shared_status_and_action_bindings_for_panel_and_desktop() {
        let style = parse(COMPONENTS_V9, Some("shared-components")).unwrap();
        assert!(style
            .sections
            .iter()
            .flatten()
            .any(|widget| *widget == Widget::Network));
        assert!(style
            .actions
            .iter()
            .any(|action| action.id == "wifi-toggle" && action.label == "Wi-Fi" && action.control));
        assert!(style
            .compact
            .as_ref()
            .unwrap()
            .1
            .iter()
            .flatten()
            .any(|widget| *widget == Widget::Network));
        let widgets = &style.composition.unwrap().widgets;
        assert_eq!(widgets[1].kind, DesktopWidgetKind::Network);
        assert_eq!(widgets[1].title.as_deref(), Some("Network"));
        assert_eq!(widgets[2].kind, DesktopWidgetKind::Audio);
        assert_eq!(
            widgets[3].kind,
            DesktopWidgetKind::Text("Welcome to RiceBowl".into())
        );
        let mut data: serde_json::Value = serde_json::from_str(COMPONENTS_V9).unwrap();
        data["composition"]["widgets"][2]["ref"] = serde_json::json!("wifi-switch");
        let action = parse(&data.to_string(), None).unwrap();
        assert_eq!(
            action.composition.unwrap().widgets[2].kind,
            DesktopWidgetKind::Action("wifi-toggle".into())
        );
        data["components"][1]["binding"] = serde_json::json!("sh -c id");
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn bluetooth_status_is_shared_read_only_and_compact_schema_v9() {
        let mut data: serde_json::Value = serde_json::from_str(COMPONENTS_V9).unwrap();
        data["components"]
            .as_array_mut()
            .unwrap()
            .push(serde_json::json!({"id": "bt-status", "role": "status",
                               "binding": "bluetooth", "label": "Bluetooth"}));
        data["panel"]["layout"]["end"][0] =
            serde_json::json!({"type": "component", "ref": "bt-status"});
        data["responsive"]["compact_layout"]["end"][0] =
            serde_json::json!({"type": "component", "ref": "bt-status"});
        data["composition"]["widgets"][2]["ref"] = serde_json::json!("bt-status");

        let parsed = parse(&data.to_string(), None).unwrap();
        assert!(parsed
            .sections
            .iter()
            .flatten()
            .any(|&w| w == Widget::Bluetooth));
        assert!(parsed
            .compact
            .as_ref()
            .unwrap()
            .1
            .iter()
            .flatten()
            .any(|&w| w == Widget::Bluetooth));
        assert_eq!(
            parsed.composition.as_ref().unwrap().widgets[2].kind,
            DesktopWidgetKind::Bluetooth
        );
        assert_eq!(
            parsed.composition.as_ref().unwrap().widgets[2]
                .title
                .as_deref(),
            Some("Bluetooth")
        );
        assert_eq!(width_for(&parsed, Widget::Bluetooth, 0), 64);
        assert!(layout(&parsed, 1366, 1)
            .iter()
            .any(|p| p.widget == Widget::Bluetooth));
        let placed = layout(&parsed, 1366, 1)
            .into_iter()
            .find(|p| p.widget == Widget::Bluetooth)
            .unwrap();
        assert_eq!(
            hit(f64::from(placed.x + placed.width / 2), 1366, 1, 0, &parsed),
            None
        );
        data["components"][3]["binding"] = serde_json::json!("bluetoothctl power on");
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn widget_style_is_optional_validated_and_set_by_the_shipped_rices() {
        let composition = |name: &str| load(name).unwrap().composition.unwrap();
        assert_eq!(composition("meridian").widget_style, WidgetStyle::Meridian);
        let win10 = composition("win10");
        assert_eq!(win10.widget_style, WidgetStyle::Cobalt);
        let kinds: Vec<_> = win10.widgets.iter().map(|w| w.kind.clone()).collect();
        assert_eq!(
            kinds,
            [
                DesktopWidgetKind::DigitalClock,
                DesktopWidgetKind::Calendar,
                DesktopWidgetKind::Vitals,
                DesktopWidgetKind::Media,
                DesktopWidgetKind::Weather,
                DesktopWidgetKind::Storage,
                DesktopWidgetKind::NetSpeed,
                DesktopWidgetKind::Notes,
                DesktopWidgetKind::Timer,
                DesktopWidgetKind::Updates,
            ]
        );
        let luna = composition("xp-luna-columns");
        assert_eq!(luna.widget_style, WidgetStyle::Luna);
        assert_eq!(luna.widgets.len(), 10);
        // Absent means Meridian; unknown names and old schemas are rejected.
        let mut data: serde_json::Value =
            serde_json::from_str(include_str!("../../../examples/wayland/win10.json")).unwrap();
        data["composition"]
            .as_object_mut()
            .unwrap()
            .remove("widget_style");
        let plain = parse(&data.to_string(), Some("win10")).unwrap();
        assert_eq!(
            plain.composition.unwrap().widget_style,
            WidgetStyle::Meridian
        );
        for bad in [
            serde_json::json!("neon"),
            serde_json::json!("Luna"),
            serde_json::json!(""),
            serde_json::json!(3),
        ] {
            data["composition"]["widget_style"] = bad;
            assert!(parse(&data.to_string(), Some("win10")).is_err());
        }
        data["composition"]["widget_style"] = serde_json::json!("luna");
        assert!(parse(&data.to_string(), Some("win10")).is_ok());
        data["schema_version"] = serde_json::json!(8);
        assert!(parse(&data.to_string(), Some("win10")).is_err());
    }

    #[test]
    fn v9_component_references_reject_commands_unknown_ids_and_wrong_surface_roles() {
        let original: serde_json::Value = serde_json::from_str(COMPONENTS_V9).unwrap();
        for (pointer, value) in [
            ("/components/0/binding", serde_json::json!("bash -c id")),
            ("/components/0/id", serde_json::json!("wifi-switch")),
            ("/components/1/role", serde_json::json!("command")),
            ("/panel/layout/start/2/ref", serde_json::json!("missing")),
            (
                "/composition/widgets/1/ref",
                serde_json::json!("missing-component"),
            ),
            ("/composition/widgets/3/text", serde_json::json!("$(id)")),
            ("/composition/widgets/3/kind", serde_json::json!("system")),
            ("/schema_version", serde_json::json!(8)),
        ] {
            let mut data = original.clone();
            *data.pointer_mut(pointer).unwrap() = value;
            assert!(
                parse(&data.to_string(), None).is_err(),
                "accepted {pointer}"
            );
        }
    }

    #[test]
    fn every_shipped_rice_declares_weather_and_media_with_weather_off_by_default() {
        for name in ["meridian", "win10", "xp-luna-columns"] {
            let composition = load(name).unwrap().composition.unwrap();
            let id_of = |kind: DesktopWidgetKind| {
                composition
                    .widgets
                    .iter()
                    .find(|w| w.kind == kind)
                    .map(|w| w.id.clone())
            };
            let weather = id_of(DesktopWidgetKind::Weather).unwrap_or_else(|| panic!("{name}"));
            assert!(id_of(DesktopWidgetKind::Media).is_some(), "{name} media");
            assert!(composition.default_off_widgets.contains(&weather), "{name}");
        }
    }

    #[test]
    fn default_off_widgets_are_validated() {
        let original: serde_json::Value =
            serde_json::from_str(include_str!("../../../examples/wayland/win10.json")).unwrap();
        let mut ok = original.clone();
        assert!(parse(&ok.to_string(), None).is_ok());
        for bad in [
            serde_json::json!(["nope-tile"]),
            serde_json::json!(["weather-tile", "weather-tile"]),
            serde_json::json!("weather-tile"),
            serde_json::json!(["a-1", "a-2", "a-3", "a-4", "a-5", "a-6", "a-7"]),
        ] {
            ok = original.clone();
            ok["composition"]["default_off_widgets"] = bad;
            assert!(parse(&ok.to_string(), None).is_err());
        }
        let mut none = original;
        none["composition"]
            .as_object_mut()
            .unwrap()
            .remove("default_off_widgets");
        assert!(parse(&none.to_string(), None)
            .unwrap()
            .composition
            .unwrap()
            .default_off_widgets
            .is_empty());
    }

    #[test]
    fn v8_multi_region_composition_has_live_clock_status_and_safe_window_region() {
        let style = parse(LAYOUT_V8, Some("workstation-layout")).unwrap();
        let composition = style.composition.unwrap();
        assert_eq!(composition.widgets.len(), 3);
        assert_eq!(composition.widgets[0].kind, DesktopWidgetKind::Clock);
        assert_eq!(composition.widgets[1].kind, DesktopWidgetKind::System);
        assert_eq!(composition.widgets[2].kind, DesktopWidgetKind::Date);
        assert_eq!(composition.window_region.width, 66);
        assert_eq!(composition.compact_hide_widgets.len(), 2);
        assert_eq!(style.menu.unwrap().presentation, MenuPresentation::Sidebar);
    }

    #[test]
    fn v8_rejects_unsafe_or_incompatible_region_contracts() {
        let original: serde_json::Value = serde_json::from_str(LAYOUT_V8).unwrap();
        for (pointer, replacement) in [
            ("/composition/widgets/0/kind", serde_json::json!("execute")),
            ("/composition/widgets/0/x", serde_json::json!(99999)),
            (
                "/composition/widgets/0/id",
                serde_json::json!("desk-system"),
            ),
            ("/composition/window_region/width", serde_json::json!(80)),
            (
                "/composition/compact_hide_widgets/0",
                serde_json::json!("missing"),
            ),
            ("/schema_version", serde_json::json!(7)),
        ] {
            let mut data = original.clone();
            *data.pointer_mut(pointer).unwrap() = replacement;
            assert!(
                parse(&data.to_string(), None).is_err(),
                "accepted {pointer}"
            );
        }
        let mut missing = original;
        missing.as_object_mut().unwrap().remove("composition");
        assert!(parse(&missing.to_string(), None).is_err());
    }

    #[test]
    fn hidden_battery_is_not_laid_out_and_frees_its_width() {
        let mut style = parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        for width in [800, 1366] {
            let shown = layout(&style, width, 2);
            assert!(shown.iter().any(|item| item.widget == Widget::Battery));
            style.hide_battery = true;
            let hidden = layout(&style, width, 2);
            assert!(hidden.iter().all(|item| item.widget != Widget::Battery));
            let tasks = |items: &[PlacedWidget]| {
                items
                    .iter()
                    .find(|i| i.widget == Widget::Tasks)
                    .unwrap()
                    .width
            };
            assert!(tasks(&hidden) >= tasks(&shown));
            style.hide_battery = false;
        }
    }

    #[test]
    fn luna_system_icons_are_clickable_and_preserved_in_compact_layout() {
        let style = parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        for width in [800, 1024, 1366] {
            let placed = layout(&style, width, 7);
            for widget in [Widget::Network, Widget::Audio, Widget::Battery] {
                let icon = placed.iter().find(|item| item.widget == widget).unwrap();
                assert_eq!(
                    hit((icon.x + icon.width / 2) as f64, width, 7, 0, &style),
                    Some(Hit::Status(widget))
                );
            }
            assert!(placed.iter().any(|item| item.widget == Widget::Tray));
            assert!(placed.iter().any(|item| item.widget == Widget::Clock));
        }
    }

    #[test]
    fn v7_control_nodes_preserve_identity_geometry_and_strict_binding() {
        let style = parse(CONTROLS_V7, Some("mockup-controls")).unwrap();
        assert_eq!(style.actions.len(), 4);
        assert!(style.actions.iter().all(|action| action.control));
        assert_eq!(style.actions[0].id, "wifi-toggle");
        for index in 0..4 {
            let control = layout(&style, 1280, 2)
                .into_iter()
                .find(|placed| placed.widget == Widget::Action(index))
                .unwrap();
            assert_eq!(
                hit((control.x + 1) as f64, 1280, 2, 0, &style),
                Some(Hit::Action(index))
            );
        }
        assert_eq!(
            layout(&style, 600, 2)
                .into_iter()
                .filter(|placed| matches!(placed.widget, Widget::Action(_)))
                .count(),
            1
        );
        let original: serde_json::Value = serde_json::from_str(CONTROLS_V7).unwrap();
        for bad in [
            serde_json::json!({"type":"control","id":"terminal","label":"Shell"}),
            serde_json::json!({"type":"control","id":"wifi-toggle","label":"<unsafe>"}),
            serde_json::json!({"type":"control","id":"audio-mute","label":"Mute","exec":"sh"}),
            serde_json::json!({"type":"control","id":"audio-on","label":"Audio"}),
        ] {
            let mut data = original.clone();
            data["panel"]["layout"]["end"][0] = bad;
            assert!(parse(&data.to_string(), None).is_err());
        }
        let mut legacy = original.clone();
        legacy["schema_version"] = serde_json::json!(6);
        assert!(parse(&legacy.to_string(), None).is_err());
        let mut drift = original;
        drift["responsive"]["compact_layout"]["end"][0]["label"] = serde_json::json!("Audio");
        assert!(parse(&drift.to_string(), None).is_err());
    }

    #[test]
    fn riceclip_history_is_a_bounded_shared_action_with_live_hit_geometry() {
        const CLIP_ACTIONS: &str =
            include_str!("../../../tests/fixtures/riceplate-clip-actions-v6.json");
        let style = parse(CLIP_ACTIONS, Some("riceclip-actions")).unwrap();
        assert_eq!(style.actions[0].id, "clip-history");
        assert!(!style.actions[0].control);
        let button = layout(&style, 1366, 0)
            .into_iter()
            .find(|placed| placed.widget == Widget::Action(0))
            .unwrap();
        assert_eq!(
            hit((button.x + button.width / 2) as f64, 1366, 0, 0, &style),
            Some(Hit::Action(0))
        );
        let menu = style.menu.as_ref().unwrap();
        assert!(menu
            .groups
            .iter()
            .flat_map(|group| group.actions.iter())
            .any(|action| action == "clip-history"));

        let original: serde_json::Value = serde_json::from_str(CLIP_ACTIONS).unwrap();
        for invalid in ["clip-history;sh", "clip-history --watch", "exec"] {
            let mut altered = original.clone();
            altered["panel"]["layout"]["start"][0]["children"][1]["id"] =
                serde_json::json!(invalid);
            assert!(parse(&altered.to_string(), None).is_err());
        }
        let mut scripted = original;
        scripted["panel"]["layout"]["start"][0]["children"][1]["command"] = serde_json::json!("sh");
        assert!(parse(&scripted.to_string(), None).is_err());
    }

    #[test]
    fn v6_action_buttons_have_shared_render_and_hit_geometry() {
        let style = parse(ACTIONS_V6, Some("mockup-actions")).unwrap();
        assert_eq!(style.actions.len(), 2);
        assert_eq!(style.actions[0].id, "terminal");
        assert_eq!(style.actions[1].label, "Settings");
        let wide = layout(&style, 1280, 2);
        for index in [0, 1] {
            let button = wide
                .iter()
                .find(|placed| placed.widget == Widget::Action(index))
                .unwrap();
            assert_eq!(
                hit((button.x + 1) as f64, 1280, 2, 0, &style),
                Some(Hit::Action(index))
            );
        }
        let compact = layout(&style, 600, 2);
        assert!(!compact
            .iter()
            .any(|placed| placed.widget == Widget::Action(0)));
        let settings = compact
            .iter()
            .find(|placed| placed.widget == Widget::Action(1))
            .unwrap();
        assert_eq!(
            hit((settings.x + 1) as f64, 600, 2, 0, &style),
            Some(Hit::Action(1))
        );
    }

    #[test]
    fn v6_action_buttons_reject_unknown_ids_commands_and_label_drift() {
        let source: serde_json::Value = serde_json::from_str(ACTIONS_V6).unwrap();
        for invalid in [
            serde_json::json!({"type":"action","id":"logout","label":"Logout"}),
            serde_json::json!({"type":"action","id":"terminal","label":"<bad>"}),
            serde_json::json!({"type":"action","id":"terminal","label":"Terminal","exec":"sh"}),
            serde_json::json!({"type":"action","id":"terminal","label":"12345678901234567"}),
        ] {
            let mut changed = source.clone();
            changed["panel"]["layout"]["start"][0]["children"][1] = invalid;
            assert!(parse(&changed.to_string(), None).is_err());
        }
        let mut old = source.clone();
        old["schema_version"] = serde_json::json!(5);
        assert!(parse(&old.to_string(), None).is_err());
        let mut repeated = source.clone();
        repeated["panel"]["layout"]["end"]
            .as_array_mut()
            .unwrap()
            .push(serde_json::json!({"type":"action","id":"terminal","label":"Terminal"}));
        assert!(parse(&repeated.to_string(), None).is_err());
        let mut changed = source;
        changed["responsive"]["compact_layout"]["end"][0]["label"] = serde_json::json!("Prefs");
        assert!(parse(&changed.to_string(), None).is_err());
    }

    #[test]
    fn native_quick_actions_are_recipe_allowlisted() {
        let recipe = parse(
            include_str!("../../../examples/wayland/quick-controls.json"),
            Some("quick-controls"),
        )
        .unwrap();
        let menu = recipe.menu.as_ref().unwrap();
        assert_eq!(
            menu.groups[1].actions,
            ["wifi-toggle", "audio-mute", "audio-up", "audio-down"]
        );
        assert_eq!(menu.groups[2].actions, ["notifications", "lock", "logout"]);
        assert_eq!(menu.groups[3].actions, ["bluetooth-toggle"]);
    }

    #[test]
    fn schema_v5_icons_are_strict_bounded_and_use_known_actions() {
        let source = include_str!("../../../tests/fixtures/riceplate-desktop-v5.json");
        let style = parse(source, Some("mockup-desktop")).unwrap();
        assert_eq!(style.desktop_icons.len(), 3);
        assert_eq!(style.desktop_icons[0].label, "Applications");
        assert_eq!(style.desktop_icons[1].action, "terminal");
        let mut data: serde_json::Value = serde_json::from_str(source).unwrap();
        data["desktop"]["icons"][0]["action"] = "sh -c whoami".into();
        assert!(parse(&data.to_string(), None).is_err());
        data["desktop"]["icons"][0]["action"] = "applications".into();
        data["desktop"]["icons"][0]["x"] = true.into();
        assert!(parse(&data.to_string(), None).is_err());
        data["desktop"]["icons"][0]["x"] = 32.into();
        data["desktop"]["icons"][1]["x"] = 33.into();
        data["desktop"]["icons"][1]["y"] = 97.into();
        assert!(parse(&data.to_string(), None).is_err());
        data["desktop"]["icons"][1]["x"] = 32.into();
        data["desktop"]["icons"][1]["y"] = 208.into();
        data["desktop"].as_object_mut().unwrap().remove("icons");
        assert!(parse(&data.to_string(), None).is_err());
        data["schema_version"] = 4.into();
        data["desktop"]["icons"] = serde_json::json!([]);
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn schema_v6_menu_presentation_is_bounded_and_backwards_compatible() {
        let source = include_str!("../../../tests/fixtures/riceplate-desktop-v5.json");
        let legacy = parse(source, Some("mockup-desktop")).unwrap();
        assert_eq!(legacy.menu.unwrap().presentation, MenuPresentation::Tabs);

        let mut data: serde_json::Value = serde_json::from_str(source).unwrap();
        data["schema_version"] = serde_json::json!(6);
        data["menu"]["presentation"] = serde_json::json!("sidebar");
        let sidebar = parse(&data.to_string(), Some("mockup-desktop")).unwrap();
        assert_eq!(
            sidebar.menu.unwrap().presentation,
            MenuPresentation::Sidebar
        );
        data["menu"]["presentation"] = serde_json::json!("tabs");
        assert_eq!(
            parse(&data.to_string(), None)
                .unwrap()
                .menu
                .unwrap()
                .presentation,
            MenuPresentation::Tabs
        );

        data["menu"]["presentation"] = serde_json::json!("not-a-renderer");
        assert!(parse(&data.to_string(), None).is_err());
        data["menu"]["presentation"] = serde_json::Value::Null;
        assert!(parse(&data.to_string(), None).is_err());
        data["menu"]["presentation"] = serde_json::json!("sidebar");
        data["schema_version"] = serde_json::json!(5);
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn schema_v6_menu_content_is_strict_and_non_executable() {
        let source = include_str!("../../../tests/fixtures/riceplate-composed-v6.json");
        let parsed = parse(source, Some("mockup-composed")).unwrap();
        let menu = parsed.menu.unwrap();
        assert_eq!(menu.presentation, MenuPresentation::Sidebar);
        assert_eq!(menu.groups[0].content.as_ref().unwrap().len(), 2);
        assert_eq!(
            menu.groups[0].content.as_ref().unwrap()[1].kind,
            MenuContentKind::AppsGrid
        );
        assert_eq!(
            menu.groups[1].content.as_ref().unwrap()[0].kind,
            MenuContentKind::Favorites
        );
        let mut data: serde_json::Value = serde_json::from_str(source).unwrap();
        data["menu"]["groups"][0]["content"][1]["type"] = serde_json::json!("apps-list");
        assert_eq!(
            parse(&data.to_string(), None).unwrap().menu.unwrap().groups[0]
                .content
                .as_ref()
                .unwrap()[1]
                .kind,
            MenuContentKind::AppsList
        );
        data["menu"]["groups"][0]["content"][1]["type"] = serde_json::json!("shell-command");
        assert!(parse(&data.to_string(), None).is_err());
        data["menu"]["groups"][0]["content"][1]["type"] = serde_json::json!("apps-grid");
        data["menu"]["groups"][0]["content"][1]["limit"] = serde_json::json!(5);
        assert!(parse(&data.to_string(), None).is_err());
        data["menu"]["groups"][0]["content"][1]["limit"] = serde_json::json!(2);
        data["menu"]["groups"][0]["content"][0]["command"] = serde_json::json!("sh -c pwd");
        assert!(parse(&data.to_string(), None).is_err());
        data["menu"]["groups"][0]["content"][0]
            .as_object_mut()
            .unwrap()
            .remove("command");
        data["menu"]["groups"][0]["content"][1]["type"] = serde_json::json!("actions");
        assert!(parse(&data.to_string(), None).is_err());
        data["menu"]["groups"][0]["content"][1]["type"] = serde_json::json!("apps-grid");
        data["schema_version"] = serde_json::json!(5);
        data["menu"].as_object_mut().unwrap().remove("presentation");
        assert!(parse(&data.to_string(), None).is_err());
    }

    #[test]
    fn bundled_recipes_are_distinct_and_validated() {
        let a = load("classic").unwrap();
        let b = load("chrome").unwrap();
        assert_eq!((a.height, b.height), (36, 44));
        assert_ne!(a.background, b.background);
        assert_eq!(hit(110.0, 800, 2, 0, &a), Some(Hit::Task(0)));
        assert_eq!(hit(110.0, 800, 2, 0, &b), None);
        assert_eq!(hit(250.0, 800, 2, 0, &b), Some(Hit::Task(0)));
        let clock = layout(&b, 800, 2)
            .into_iter()
            .find(|item| item.widget == Widget::Clock)
            .unwrap();
        assert_eq!(hit(f64::from(clock.x + 6), 800, 2, 0, &b), Some(Hit::Clock));
        assert_eq!(hit(150.0, 180, 20, 0, &b), None);
        assert!(layout(&b, 180, 20)
            .iter()
            .all(|item| item.widget != Widget::Clock));
        assert!(layout(&b, 180, 20)
            .iter()
            .all(|item| item.widget != Widget::Tray));
    }

    #[test]
    fn custom_composition_repositions_all_supported_widgets() {
        let sample = include_str!("../../../ricebowl/de/resources/recipes/classic.json");
        let reordered = sample
            .replace(
                "\"start\": [\"launcher\", \"tasks\"],",
                "\"start\": [\"clock\"],",
            )
            .replace(
                "\"end\": [\"network\", \"audio\", \"battery\", \"clock\", \"tray\"]",
                "\"end\": [\"network\", \"audio\", \"battery\", \"launcher\", \"tasks\", \"tray\"]",
            );
        let style = parse(&reordered, Some("classic")).unwrap();
        assert_eq!(hit(40.0, 800, 2, 0, &style), Some(Hit::Clock));
        let layout = layout(&style, 800, 2);
        let launcher = layout
            .iter()
            .find(|item| item.widget == Widget::Launcher)
            .unwrap();
        let tasks = layout
            .iter()
            .find(|item| item.widget == Widget::Tasks)
            .unwrap();
        assert_eq!(
            hit(f64::from(launcher.x + 6), 800, 2, 0, &style),
            Some(Hit::Launcher)
        );
        assert_eq!(
            hit(f64::from(tasks.x + 6), 800, 2, 0, &style),
            Some(Hit::Task(0))
        );
    }

    #[test]
    fn overflow_pages_reach_all_windows_without_overlapping_hit_areas() {
        let style = load("classic").unwrap();
        let view = task_view(&style, 800, 10, 0).unwrap();
        assert_eq!((view.slots, view.start), (2, 0));
        assert!(!view.prev && view.next);
        let start = LAUNCHER_WIDTH as f64;
        let nav = start + f64::from(view.content_width);
        assert_eq!(hit(start + 10.0, 800, 10, 0, &style), Some(Hit::Task(0)));
        assert_eq!(hit(nav + 5.0, 800, 10, 0, &style), None);
        assert_eq!(hit(nav + 30.0, 800, 10, 0, &style), Some(Hit::NextTasks));
        assert_eq!(
            hit(start + 10.0, 800, 10, view.slots, &style),
            Some(Hit::Task(view.slots))
        );
        assert_eq!(
            hit(nav + 5.0, 800, 10, view.slots, &style),
            Some(Hit::PreviousTasks)
        );
        let last = task_view(&style, 800, 10, usize::MAX).unwrap();
        assert_eq!(last.start, 8);
        assert!(last.prev && !last.next);
        assert_eq!(
            hit(start + 10.0, 800, 10, usize::MAX, &style),
            Some(Hit::Task(8))
        );
        assert_eq!(hit(nav + 30.0, 800, 10, usize::MAX, &style), None);
    }

    #[test]
    fn small_panels_and_unneeded_paging_do_not_expose_fake_controls() {
        let style = load("chrome").unwrap();
        assert!(task_view(&style, 180, 20, 0).is_none());
        let view = task_view(&style, 800, 2, 99).unwrap();
        assert_eq!((view.start, view.slots), (0, 2));
        assert!(!view.prev && !view.next);
    }

    #[test]
    fn denies_unknown_actions_and_oversized_recipes() {
        let sample = include_str!("../../../ricebowl/de/resources/recipes/classic.json");
        assert!(parse(&sample.replace("\"launcher\"", "\"exec-shell\""), None).is_err());
        assert!(parse(
            &sample.replace(
                "\"schema_version\": 1",
                "\"schema_version\": 1, \"exec\": \"payload\""
            ),
            None
        )
        .is_err());
        assert!(parse(&"x".repeat(65_537), None).is_err());
        assert!(load("relative.json").is_err());
    }

    #[test]
    fn v2_metrics_resize_real_widget_geometry_and_hit_testing() {
        let original = include_str!("../../../ricebowl/de/resources/recipes/classic.json");
        let v2 = original.replace("\"schema_version\": 1", "\"schema_version\": 2")
            .replace("\"height\": 36,",
                     "\"height\": 36, \"metrics\": {\"launcher_width\": 120, \"task_width\": 196, \"clock_width\": 80},");
        let style = parse(&v2, Some("classic")).unwrap();
        assert_eq!(style.widths, [120, 196, 80]);
        let placed = layout(&style, 800, 2);
        assert_eq!(
            placed
                .iter()
                .find(|item| item.widget == Widget::Launcher)
                .unwrap()
                .width,
            120
        );
        assert_eq!(
            placed
                .iter()
                .find(|item| item.widget == Widget::Tasks)
                .unwrap()
                .width,
            392
        );
        assert_eq!(hit(119.0, 800, 2, 0, &style), Some(Hit::Launcher));
        assert_eq!(hit(121.0, 800, 2, 0, &style), Some(Hit::Task(0)));
        assert_eq!(hit(320.0, 800, 2, 0, &style), Some(Hit::Task(1)));
        // Native power is a lower-priority indicator and cannot consume
        // another task slot; the newly enabled tray reserves fixed space.
        assert!(layout(&style, 800, 2)
            .iter()
            .any(|item| item.widget == Widget::Battery));
        assert_eq!(task_view(&style, 800, 10, 0).unwrap().slots, 2);
    }

    #[test]
    fn native_statuses_preserve_window_slots_and_have_no_fake_click_targets() {
        let style = load("classic").unwrap();
        let normal = layout(&style, 1024, 2);
        for widget in [Widget::Battery, Widget::Audio, Widget::Network] {
            let indicator = normal.iter().find(|item| item.widget == widget).unwrap();
            assert_eq!(indicator.width, 64);
            assert_eq!(hit(f64::from(indicator.x + 15), 1024, 2, 0, &style), None);
        }
        let overflow = layout(&style, 800, 20);
        let statuses: Vec<_> = overflow
            .iter()
            .filter(|item| {
                matches!(
                    item.widget,
                    Widget::Battery | Widget::Audio | Widget::Network
                )
            })
            .collect();
        assert_eq!(statuses.len(), 2);
        assert_eq!(
            statuses.iter().map(|item| item.widget).collect::<Vec<_>>(),
            vec![Widget::Audio, Widget::Battery]
        );
        assert_eq!(task_view(&style, 800, 20, 0).unwrap().slots, 2);
    }

    #[test]
    fn v2_requires_exact_bounded_metrics_and_v1_stays_strict() {
        let original = include_str!("../../../ricebowl/de/resources/recipes/classic.json");
        let v2_without_metrics = original.replace("\"schema_version\": 1", "\"schema_version\": 2");
        assert!(parse(&v2_without_metrics, None).is_err());
        let with_metrics = original.replace("\"height\": 36,",
            "\"height\": 36, \"metrics\": {\"launcher_width\": 120, \"task_width\": 196, \"clock_width\": 80},");
        assert!(parse(&with_metrics, None).is_err());
        let with_null = original.replace("\"height\": 36,", "\"height\": 36, \"metrics\": null,");
        assert!(parse(&with_null, None).is_err());
        let invalid = with_metrics
            .replace("\"schema_version\": 1", "\"schema_version\": 2")
            .replace("\"task_width\": 196", "\"task_width\": 1");
        assert!(parse(&invalid, None).is_err());
    }

    const NESTED: &str = include_str!("../../../tests/fixtures/riceplate-nested-v3.json");

    #[test]
    fn v3_nested_layout_changes_actual_native_geometry_and_hit_areas() {
        let style = parse(NESTED, Some("my-layout")).unwrap();
        assert!(style.top);
        assert_eq!(style.labels, vec!["Y2K"]);
        let placed = layout(&style, 800, 2);
        assert!(placed
            .iter()
            .any(|node| node.widget == Widget::Label(0) && node.x == 112));
        assert!(placed
            .iter()
            .any(|node| node.widget == Widget::Gap(20) && node.x == 160));
        let task = placed
            .iter()
            .find(|node| node.widget == Widget::Tasks)
            .unwrap();
        assert_eq!(task.x, 188);
        assert_eq!(hit(120.0, 800, 2, 0, &style), None);
        assert_eq!(hit(189.0, 800, 2, 0, &style), Some(Hit::Task(0)));
        assert_eq!(hit(705.0, 800, 2, 0, &style), Some(Hit::Clock));
    }

    #[test]
    fn v3_divider_is_bounded_visible_geometry_without_click_action() {
        let mut data: serde_json::Value = serde_json::from_str(NESTED).unwrap();
        data["panel"]["layout"]["start"]
            .as_array_mut()
            .unwrap()
            .push(serde_json::json!({"type": "divider", "width": 12}));
        let style = parse(&data.to_string(), None).unwrap();
        let divider = layout(&style, 1000, 1)
            .into_iter()
            .find(|node| node.widget == Widget::Divider(12))
            .unwrap();
        assert_eq!(divider.width, 12);
        assert_eq!(hit(f64::from(divider.x + 5), 1000, 1, 0, &style), None);
        for bad in [
            serde_json::json!(5),
            serde_json::json!(33),
            serde_json::json!(true),
        ] {
            data["panel"]["layout"]["start"]
                .as_array_mut()
                .unwrap()
                .last_mut()
                .unwrap()["width"] = bad;
            assert!(parse(&data.to_string(), None).is_err());
        }
    }

    #[test]
    fn v3_rejects_unknown_properties_executable_nodes_and_deep_groups() {
        let original: serde_json::Value = serde_json::from_str(NESTED).unwrap();
        let mut unsafe_label = original.clone();
        unsafe_label["panel"]["layout"]["start"][0]["children"][1]["text"] =
            serde_json::json!("<script>");
        assert!(parse(&unsafe_label.to_string(), None).is_err());
        let mut executable_gap = original.clone();
        executable_gap["panel"]["layout"]["start"][0]["children"][2]["exec"] =
            serde_json::json!("shell");
        assert!(parse(&executable_gap.to_string(), None).is_err());
        let mut unknown = original.clone();
        unknown["panel"]["layout"]["start"][0]["children"][2]["type"] = serde_json::json!("run");
        assert!(parse(&unknown.to_string(), None).is_err());
        let mut both = original.clone();
        both["panel"]["sections"] = serde_json::json!({"start":[],"center":[],"end":[]});
        assert!(parse(&both.to_string(), None).is_err());
        let child = r#"{"type":"widget","id":"launcher"}"#;
        let group = |inside: String| format!(r#"{{"type":"group","gap":0,"children":[{inside}]}}"#);
        let too_deep = group(group(group(child.to_string())));
        let mut deep = original;
        deep["panel"]["layout"]["start"] =
            serde_json::json!([serde_json::from_str::<serde_json::Value>(&too_deep).unwrap()]);
        assert!(parse(&deep.to_string(), None).is_err());
    }

    const SHELL_V4: &str = include_str!("../../../tests/fixtures/riceplate-shell-v4.json");

    #[test]
    fn v4_applies_live_compact_layout_and_visual_tokens() {
        let style = parse(SHELL_V4, Some("mockup-shell")).unwrap();
        assert_eq!(style.label_padding, 12);
        assert_eq!(style.task_radius, 6);
        let wide = layout(&style, 1200, 2);
        assert!(wide
            .iter()
            .any(|node| node.widget == Widget::Label(0) && node.x == 112));
        assert!(wide
            .iter()
            .any(|node| node.widget == Widget::Tasks && node.x == 196));
        let compact = layout(&style, 600, 2);
        assert!(!compact
            .iter()
            .any(|node| matches!(node.widget, Widget::Label(_))));
        assert!(compact
            .iter()
            .any(|node| node.widget == Widget::Tasks && node.x == 136));
        assert_eq!(hit(140.0, 600, 2, 0, &style), Some(Hit::Task(0)));
        assert_eq!(hit(140.0, 1200, 2, 0, &style), None);
    }

    #[test]
    fn v4_rejects_unknown_menu_actions_wallpaper_and_invalid_compact_nodes() {
        let base: serde_json::Value = serde_json::from_str(SHELL_V4).unwrap();
        let mut action = base.clone();
        action["menu"]["groups"][0]["actions"][0] = serde_json::json!("exec-anything");
        assert!(parse(&action.to_string(), None).is_err());
        let mut wallpaper = base.clone();
        wallpaper["desktop"]["wallpaper"] = serde_json::json!("/etc/passwd");
        assert!(parse(&wallpaper.to_string(), None).is_err());
        let mut compact = base.clone();
        compact["responsive"]["compact_layout"]["start"][0]["id"] =
            serde_json::json!("unknown-action");
        assert!(parse(&compact.to_string(), None).is_err());
        let mut extra = base;
        extra["desktop"]["script"] = serde_json::json!("payload");
        assert!(parse(&extra.to_string(), None).is_err());
    }

    #[test]
    fn v6_accepts_only_bounded_content_addressed_png_ids() {
        let fixture = include_str!("../../../tests/fixtures/riceplate-desktop-v5.json");
        let mut data: serde_json::Value = serde_json::from_str(fixture).unwrap();
        data["schema_version"] = serde_json::json!(6);
        data["desktop"]["wallpaper"] = serde_json::json!(format!("asset-{}", "a".repeat(64)));
        assert!(parse(&data.to_string(), Some("mockup-desktop")).is_ok());
        data["schema_version"] = serde_json::json!(5);
        assert!(parse(&data.to_string(), None).is_err());
        data["schema_version"] = serde_json::json!(6);
        data["desktop"]["wallpaper"] = serde_json::json!("asset-../../secrets.png");
        assert!(parse(&data.to_string(), None).is_err());
        data["desktop"]["wallpaper"] = serde_json::json!(format!("asset-{}", "A".repeat(64)));
        assert!(parse(&data.to_string(), None).is_err());
    }

    fn relative_luminance(rgb: u32) -> f64 {
        fn channel(byte: u8) -> f64 {
            let s = f64::from(byte) / 255.0;
            if s <= 0.03928 {
                s / 12.92
            } else {
                ((s + 0.055) / 1.055).powf(2.4)
            }
        }
        let r = channel(((rgb >> 16) & 0xff) as u8);
        let g = channel(((rgb >> 8) & 0xff) as u8);
        let b = channel((rgb & 0xff) as u8);
        0.2126 * r + 0.7152 * g + 0.0722 * b
    }

    fn contrast_ratio(fg: u32, bg: u32) -> f64 {
        let l1 = relative_luminance(fg);
        let l2 = relative_luminance(bg);
        let (hi, lo) = if l1 >= l2 { (l1, l2) } else { (l2, l1) };
        (hi + 0.05) / (lo + 0.05)
    }

    #[test]
    fn meridian_palette_meets_wcag_aa_contrast() {
        let raw = include_str!("../../../examples/wayland/meridian.json");
        let parsed = parse(raw, Some("meridian")).expect("valid meridian recipe");
        let theme = parsed.theme.as_ref().expect("meridian theme");
        for (name, palette) in [("light", &theme.light), ("dark", &theme.dark)] {
            let bar = contrast_ratio(palette.bar_foreground, palette.bar_background);
            assert!(bar >= 4.5, "{name} bar text contrast {bar:.2} < 4.5");
            let primary = contrast_ratio(palette.surface_foreground, palette.surface);
            assert!(
                primary >= 4.5,
                "{name} primary text contrast {primary:.2} < 4.5"
            );
            let muted = contrast_ratio(palette.surface_muted, palette.surface);
            assert!(muted >= 4.5, "{name} muted text contrast {muted:.2} < 4.5");
            let focus = contrast_ratio(palette.focus, palette.surface);
            assert!(focus >= 3.0, "{name} focus ring contrast {focus:.2} < 3.0");
        }
        let accent_btn = contrast_ratio(0xffffff, theme.accent);
        assert!(
            accent_btn >= 4.5,
            "white on meridian accent contrast {accent_btn:.2} < 4.5"
        );
    }

    #[test]
    fn phantom_recipe_loads_with_comic_widgets() {
        let style = load("phantom").expect("phantom recipe");
        assert_eq!(style.id, "phantom");
        let composition = style.composition.as_ref().expect("phantom composition");
        assert_eq!(composition.widget_style, WidgetStyle::Comic);
        assert!(!composition.widgets.is_empty());
    }
}
