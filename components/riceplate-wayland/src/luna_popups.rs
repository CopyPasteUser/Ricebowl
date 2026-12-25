//! XP-style notification-area popups (volume, Wi-Fi networks, power) for the
//! Luna rice. Original artwork drawn with rectangles only; every value shown
//! comes from a real source (WirePlumber, NetworkManager, kernel supplies)
//! and an unavailable source says so instead of showing a made-up value.
//!
//! The pure parts (slider math, Wi-Fi ordering, row building, hit testing)
//! live here and are unit tested; the Wayland plumbing stays in `main.rs`.

use crate::ui_language::{t, tf};
use crate::{
    bluetooth, brightness,
    luna_notifications::{self, Dnd, DndReason},
    media_keys::{NowPlaying, Playback},
    power::{ChargeState, Detail},
    power_mode::{Mode, PowerMode, MODES},
    raster::fill_rect,
    recipe::PanelStyle,
    system_status::{self, Audio, Sink, SinkList, SystemStatus, WifiRadio},
    text_render::{rice_text_width, wrap_rice_text},
    tray::{self, MenuKind, MenuRow},
};
use smithay_client_toolkit::shell::wlr_layer::Layer;
use std::{
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Condvar, Mutex,
    },
    thread,
};

const W: u32 = tray::POPUP_WIDTH;
const H: u32 = tray::POPUP_HEIGHT;

pub const ID_NET_LINK: i32 = 100;
pub const ID_NET_TOGGLE: i32 = 101;
pub const ID_SOUND_LINK: i32 = 102;
pub const ID_MUTE: i32 = 103;
pub const ID_POWER_LINK: i32 = 106;
pub const ID_SLIDER: i32 = 110;
pub const ID_BRIGHT: i32 = 111;
pub const ID_MUSIC: i32 = 112;
pub const ID_MUSIC_NEXT: i32 = 113;
/// One row per entry of `power_mode::MODES`.
pub const ID_MODE_BASE: i32 = 115;
pub const ID_BT_TOGGLE: i32 = 120;
pub const ID_BT_LINK: i32 = 121;
pub const ID_BT_DEVICE_BASE: i32 = 130;
/// Devices in a card that connects them.
pub const BT_CHOICES: usize = 5;
/// Notification card: the three controls and the information rows before them.
pub const ID_NOTIF_DND: i32 = 140;
pub const ID_NOTIF_CLEAR: i32 = 141;
pub const ID_NOTIF_CENTER: i32 = 142;
pub const ID_NOTIF_ITEM_BASE: i32 = 150;
/// Output-device rows: `ID_SINK_BASE + index`.
pub const ID_SINK_BASE: i32 = 300;
/// Output devices visible in the volume card (the default one comes first).
pub const SINK_SLOTS: usize = 4;
pub const ID_WIFI_BASE: i32 = 200;
pub const MAX_NETWORKS: usize = 12;
/// Wi-Fi rows visible at once; the two footer buttons are always visible.
pub const NET_WINDOW: usize = 5;
/// Status strip under the title bar: two 12 px lines (y 28..56) so a long
/// reason wraps instead of being cut; the list starts below it.
pub(crate) const NET_STRIP_H: i32 = 28;
pub(crate) const NET_ROW_TOP: u32 = 58;
pub(crate) const NET_ROW_H: u32 = 22;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Volume,
    Network,
    Power,
    Bluetooth,
    Notifications,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Rect {
    pub x: i32,
    pub y: i32,
    pub w: i32,
    pub h: i32,
}

impl Rect {
    pub(crate) const fn new(x: i32, y: i32, w: i32, h: i32) -> Self {
        Self { x, y, w, h }
    }

    pub fn contains(&self, x: f64, y: f64) -> bool {
        x >= f64::from(self.x)
            && y >= f64::from(self.y)
            && x < f64::from(self.x + self.w)
            && y < f64::from(self.y + self.h)
    }
}

/// The card sits in the bottom-right corner of the fixed popup surface, next
/// to the notification area; the transparent rest dismisses on click.
pub fn card_rect(kind: Kind) -> Rect {
    let (w, h) = match kind {
        Kind::Volume => (232, 238),
        Kind::Network => (W as i32, H as i32),
        Kind::Power => (232, 232),
        Kind::Bluetooth => (232, 204),
        Kind::Notifications => (232, 240),
    };
    Rect::new(W as i32 - w, H as i32 - h, w, h)
}

// ---- volume slider -------------------------------------------------------

const TRACK_TOP: i32 = 38;
pub(crate) const TRACK_LEN: i32 = 57;

/// Rows every volume card has before its output-device rows: the volume
/// slider; Mute and the Sound link follow the devices.
pub(crate) const VOLUME_LEADING_ROWS: usize = 1;
/// Four device rows end at 132 + 4 * 14 = 188, clear of the rule above the music line.
pub(crate) const SINK_TOP: i32 = 132;
pub(crate) const SINK_H: i32 = 14;
/// What Luna's card has between the devices and Mute: the title and next track.
const MUSIC_ROWS: usize = 2;
const MUSIC_TOP: i32 = 192;
/// Rows of the Power Meter's mode choice, just above its link.
const MODE_ROWS: usize = MODES.len();
const MODE_TOP: i32 = 158;

pub(crate) struct VolumeLayout {
    pub(crate) card: Rect,
    pub(crate) track_x: i32,
    pub(crate) track_top: i32,
    pub(crate) track_bottom: i32,
    pub(crate) slider: Rect,
    pub(crate) music: Rect,
    pub(crate) next: Rect,
    pub(crate) mute: Rect,
    pub(crate) link: Rect,
}

pub(crate) fn volume_layout() -> VolumeLayout {
    let card = card_rect(Kind::Volume);
    let track_top = card.y + TRACK_TOP;
    VolumeLayout {
        card,
        track_x: card.x + card.w / 2,
        track_top,
        track_bottom: track_top + TRACK_LEN,
        slider: Rect::new(card.x + 16, track_top - 10, card.w - 32, TRACK_LEN + 20),
        music: Rect::new(card.x + 6, card.y + MUSIC_TOP, card.w - 40, 18),
        next: Rect::new(card.x + card.w - 32, card.y + MUSIC_TOP, 26, 18),
        mute: Rect::new(card.x + 6, card.y + 216, 78, 20),
        link: Rect::new(card.x + 88, card.y + 216, card.w - 94, 20),
    }
}

pub(crate) fn power_bright_rect(card: Rect) -> Rect {
    Rect::new(card.x + 12, card.y + 114, card.w - 24, 22)
}

fn mode_rect(index: usize) -> Rect {
    let card = card_rect(Kind::Power);
    let top = card.y + MODE_TOP + index as i32 * SINK_H;
    Rect::new(card.x + 6, top, card.w - 12, SINK_H)
}

/// The cards that carry a brightness slider. Every place that reads, shows or
/// changes the level asks this, so no card can show a slider that is not fed.
pub fn has_brightness(kind: Kind) -> bool {
    matches!(kind, Kind::Volume | Kind::Power)
}

/// The Power Meter slider is horizontal.
fn power_bright_value(x: f64) -> u16 {
    let bright = power_bright_rect(card_rect(Kind::Power));
    let left = f64::from(bright.x + 6);
    let right = f64::from(bright.x + bright.w - 6);
    let frac = ((x - left) / (right - left)).clamp(0.0, 1.0);
    ((frac * 100.0).round() as u16).max(brightness::MIN_PERCENT)
}

/// Level under a dragged pointer, following that card's slider direction.
pub fn brightness_drag_value(kind: Kind, x: f64, y: f64) -> u16 {
    match kind {
        Kind::Power => power_bright_value(x),
        _ => brightness_slider_value(y),
    }
}

pub(crate) fn sink_rect(index: usize) -> Rect {
    let card = card_rect(Kind::Volume);
    Rect::new(
        card.x + 6,
        card.y + SINK_TOP + index as i32 * SINK_H,
        card.w - 12,
        SINK_H,
    )
}

/// Pointer y (surface coordinates) to a 0..=100 level; 100 at the top.
pub fn slider_value(y: f64) -> u16 {
    let layout = volume_layout();
    value_at(y, layout.track_top, layout.track_bottom)
}

fn value_at(y: f64, top: i32, bottom: i32) -> u16 {
    if !y.is_finite() {
        return 0;
    }
    let span = f64::from(bottom - top);
    let fraction = ((f64::from(bottom) - y) / span).clamp(0.0, 1.0);
    (fraction * 100.0).round() as u16
}

/// Thumb centre (surface y) for a level.
pub fn thumb_y(value: u16) -> i32 {
    let layout = volume_layout();
    layout.track_bottom - i32::from(value.min(100)) * TRACK_LEN / 100
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SliderKey {
    Up,
    Down,
    PageUp,
    PageDown,
    Home,
    End,
}

/// Keyboard slider semantics (WAI-ARIA slider): small step 2 %, large 10 %.
pub fn key_value(current: u16, key: SliderKey) -> u16 {
    let step = system_status::VOLUME_STEP_PERCENT as u16;
    match key {
        SliderKey::Up => current.saturating_add(step).min(100),
        SliderKey::Down => current.saturating_sub(step),
        SliderKey::PageUp => current.saturating_add(10).min(100),
        SliderKey::PageDown => current.saturating_sub(10),
        SliderKey::Home => 0,
        SliderKey::End => 100,
    }
}

/// Wheel over the slider: up raises, with the same touchpad dead zone as the
/// tray-icon wheel. Returns the new level, `None` when nothing moves.
pub fn wheel_value(current: u16, discrete: i32, absolute: f64) -> Option<u16> {
    let raise = matches!(
        system_status::wheel_volume_action(discrete, absolute)?,
        system_status::ControlAction::AudioUp
    );
    let next = key_value(
        current,
        if raise {
            SliderKey::Up
        } else {
            SliderKey::Down
        },
    );
    (next != current).then_some(next)
}

/// Brightness never goes below the visible minimum, whatever the key.
pub fn brightness_value(current: u16, key: SliderKey) -> u16 {
    key_value(current, key).max(brightness::MIN_PERCENT)
}

pub fn brightness_wheel_value(current: u16, discrete: i32, absolute: f64) -> Option<u16> {
    wheel_value(current, discrete, absolute)
        .map(|v| v.max(brightness::MIN_PERCENT))
        .filter(|v| *v != current)
}

/// Pointer y to a brightness level (never below the visible minimum).
pub fn brightness_slider_value(y: f64) -> u16 {
    slider_value(y).max(brightness::MIN_PERCENT)
}

// ---- Wi-Fi ---------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WifiNetwork {
    pub ssid: String,
    pub signal: u8,
    pub secured: bool,
    pub active: bool,
    /// NetworkManager already has a saved profile for this SSID.
    pub known: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum WifiList {
    Loading,
    Ready(Vec<WifiNetwork>),
    Unavailable(String),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Busy {
    Idle,
    Working { ssid: String, connecting: bool },
    Failed(String),
}

/// Split one `nmcli -t` line on unescaped colons (`\:` and `\\` unescape).
pub fn split_terse(line: &str) -> Vec<String> {
    let mut fields = vec![String::new()];
    let mut chars = line.chars();
    while let Some(c) = chars.next() {
        match c {
            '\\' => {
                if let Some(next) = chars.next() {
                    fields.last_mut().unwrap().push(next);
                }
            }
            ':' => fields.push(String::new()),
            _ => fields.last_mut().unwrap().push(c),
        }
    }
    fields
}

fn clean_ssid(raw: &str) -> String {
    raw.chars().filter(|c| !c.is_control()).take(32).collect()
}

/// Parse `nmcli -t -f IN-USE,SSID,SIGNAL,SECURITY dev wifi list`. Hidden
/// networks (empty SSID) and malformed lines are skipped, never invented.
pub fn parse_wifi_list(output: &str) -> Vec<WifiNetwork> {
    let networks = output
        .lines()
        .filter_map(|line| {
            let fields = split_terse(line);
            if fields.len() < 4 {
                return None;
            }
            let ssid = clean_ssid(&fields[1]);
            let signal = fields[2].trim().parse::<u8>().ok().filter(|v| *v <= 100)?;
            (!ssid.is_empty()).then(|| WifiNetwork {
                ssid,
                signal,
                secured: !matches!(fields[3].trim(), "" | "--"),
                active: fields[0].trim() == "*",
                known: false,
            })
        })
        .collect();
    order_networks(networks)
}

/// SSIDs that have a saved Wi-Fi profile, from `nmcli -t -f NAME,TYPE connection show`.
pub fn parse_known_profiles(output: &str) -> std::collections::HashSet<String> {
    output
        .lines()
        .filter_map(|line| {
            let fields = split_terse(line);
            (fields.len() >= 2 && matches!(fields[1].trim(), "802-11-wireless" | "wifi"))
                .then(|| clean_ssid(&fields[0]))
        })
        .filter(|name| !name.is_empty())
        .collect()
}

/// Flag networks with a saved profile and re-sort (connected, known, strongest).
pub fn mark_known(
    mut networks: Vec<WifiNetwork>,
    known: &std::collections::HashSet<String>,
) -> Vec<WifiNetwork> {
    for net in &mut networks {
        net.known = known.contains(&net.ssid);
    }
    order_networks(networks)
}

/// Connected network first, then saved ("known") networks, then strongest
/// signal, then name. Access points
/// sharing an SSID collapse to the connected (else strongest) one.
pub fn order_networks(mut networks: Vec<WifiNetwork>) -> Vec<WifiNetwork> {
    let key = |n: &WifiNetwork| {
        (
            std::cmp::Reverse(n.active),
            std::cmp::Reverse(n.known),
            std::cmp::Reverse(n.signal),
            n.ssid.to_lowercase(),
            n.ssid.clone(),
        )
    };
    networks.sort_by_key(key);
    let mut seen = std::collections::HashSet::new();
    networks.retain(|n| seen.insert(n.ssid.clone()));
    networks.truncate(MAX_NETWORKS);
    networks
}

/// 0..=4 filled bars.
pub fn signal_bars(signal: u8) -> u8 {
    match signal {
        0 => 0,
        1..=24 => 1,
        25..=49 => 2,
        50..=74 => 3,
        _ => 4,
    }
}

/// The wifi device NetworkManager currently has connected, from
/// `nmcli -t -f DEVICE,TYPE,STATE device`.
pub fn connected_wifi_device(output: &str) -> Option<String> {
    output.lines().find_map(|line| {
        let fields = split_terse(line);
        (fields.len() >= 3
            && fields[1] == "wifi"
            && fields[2].starts_with("connected")
            && !fields[0].is_empty()
            && !fields[0].starts_with('-'))
        .then(|| fields[0].clone())
    })
}

fn run(program: &str, args: &[&str], timeout_ms: u64) -> Option<(bool, String)> {
    system_status::spawn_bounded_with(program, args, true, 16 * 1024, timeout_ms)
}

/// Blocking; call only from a worker thread.
pub fn scan_wifi() -> WifiList {
    match run(
        "nmcli",
        &[
            "--wait",
            "3",
            "-t",
            "-f",
            "IN-USE,SSID,SIGNAL,SECURITY",
            "dev",
            "wifi",
            "list",
        ],
        6000,
    ) {
        None => WifiList::Unavailable(t("NetworkManager (nmcli) is not available").into()),
        Some((false, _)) => {
            WifiList::Unavailable(t("NetworkManager could not list networks").into())
        }
        Some((true, output)) => {
            let networks = parse_wifi_list(&output);
            // A failed profile query only means nothing is flagged as known.
            let known = run(
                "nmcli",
                &["--wait", "2", "-t", "-f", "NAME,TYPE", "connection", "show"],
                4000,
            )
            .filter(|(ok, _)| *ok)
            .map(|(_, out)| parse_known_profiles(&out))
            .unwrap_or_default();
            WifiList::Ready(mark_known(networks, &known))
        }
    }
}

/// Whether `nmcli` error output indicates missing/wrong Wi-Fi secrets so the
/// tray card should re-prompt for the network key.
pub fn auth_failure_output(text: &str) -> bool {
    let lower = text.to_ascii_lowercase();
    [
        "secrets were required",
        "no-secrets",
        "802-11-wireless-security",
        "authentication",
        "wrong",
        "bad password",
        "invalid psk",
    ]
    .iter()
    .any(|needle| lower.contains(needle))
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ConnectOutcome {
    Connected,
    NeedsPassword,
    Failed(String),
}

/// Connect using an existing saved profile; detects auth/secrets failure so the
/// caller can re-prompt for a fresh password instead of dead-ending.
pub fn connect_saved(ssid: &str, secured: bool) -> ConnectOutcome {
    if ssid.starts_with('-') {
        return ConnectOutcome::Failed(t("Use Network Connections for this network").into());
    }
    let output = std::process::Command::new(NMCLI)
        .args(["--wait", "25", "dev", "wifi", "connect", ssid])
        .env("LC_ALL", "C")
        .stdin(std::process::Stdio::null())
        .output();
    match output {
        Ok(out) if out.status.success() => ConnectOutcome::Connected,
        Ok(out) => {
            let combined = format!(
                "{}\n{}",
                String::from_utf8_lossy(&out.stdout),
                String::from_utf8_lossy(&out.stderr)
            );
            if secured && auth_failure_output(&combined) {
                ConnectOutcome::NeedsPassword
            } else {
                ConnectOutcome::Failed(
                    t("Could not connect (a password may be needed: use Network Connections)")
                        .into(),
                )
            }
        }
        Err(_) => ConnectOutcome::Failed(t("NetworkManager did not respond").into()),
    }
}

/// Blocking connect/disconnect through NetworkManager. `Err` carries the
/// reason shown in the popup.
pub fn change_connection(ssid: &str, connect: bool) -> Result<(), String> {
    if connect {
        return match connect_saved(ssid, false) {
            ConnectOutcome::Connected => Ok(()),
            ConnectOutcome::NeedsPassword => {
                Err(t("Wrong password: enter the network key again").into())
            }
            ConnectOutcome::Failed(msg) => Err(msg),
        };
    }
    let device = run("nmcli", &["-t", "-f", "DEVICE,TYPE,STATE", "device"], 6000)
        .filter(|(ok, _)| *ok)
        .and_then(|(_, out)| connected_wifi_device(&out))
        .ok_or_else(|| t("No connected Wi-Fi device found").to_owned())?;
    match run(
        "nmcli",
        &["--wait", "10", "device", "disconnect", &device],
        12_000,
    ) {
        Some((true, _)) => Ok(()),
        _ => Err(t("NetworkManager refused to disconnect").into()),
    }
}

/// Layer-shell layer of every tray popup (volume, power, network). Mako's
/// balloons are on `top` (notification_prefs); on labwc 0.7.1 the newer of two
/// same-layer surfaces wins, so an XP card must live on a strictly higher
/// layer to stay above a balloon that arrives while it is open.
pub const TRAY_POPUP_LAYER: Layer = Layer::Overlay;

/// Layer for the tray popup surfaces of `style`. Only status-card profiles move
/// up; other rices keep their existing Top-layer overflow popups.
pub fn tray_popup_layer(style: &PanelStyle) -> Layer {
    if style.status_cards() {
        TRAY_POPUP_LAYER
    } else {
        Layer::Top
    }
}

const NMCLI: &str = "nmcli";
/// WPA passphrases are 8..=63 characters (or 64 hex); nothing longer is valid.
pub const MAX_PASSWORD_CHARS: usize = 64;

/// What selecting a Wi-Fi row does.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ConnectPlan {
    Disconnect,
    /// Open network, or a secured one NetworkManager already has secrets for.
    Direct,
    /// Secured and no saved profile: ask for the key first.
    AskPassword,
}

pub fn connect_plan(net: &WifiNetwork, has_saved_profile: bool) -> ConnectPlan {
    if net.active {
        ConnectPlan::Disconnect
    } else if net.secured && !has_saved_profile {
        ConnectPlan::AskPassword
    } else {
        ConnectPlan::Direct
    }
}

/// Whether `nmcli -t -f NAME,TYPE connection show` lists a saved Wi-Fi profile
/// for `ssid`. NetworkManager names Wi-Fi profiles after the SSID by default.
pub fn has_saved_profile(output: &str, ssid: &str) -> bool {
    output.lines().any(|line| {
        let fields = split_terse(line);
        fields.len() >= 2 && fields[0] == ssid && fields[1] == "802-11-wireless"
    })
}

/// Blocking: is there a saved profile? A failed query counts as "no".
pub fn saved_profile_exists(ssid: &str) -> bool {
    run(
        NMCLI,
        &["-t", "-f", "NAME,TYPE", "connection", "show"],
        6000,
    )
    .filter(|(ok, _)| *ok)
    .is_some_and(|(_, out)| has_saved_profile(&out, ssid))
}

/// argv for a password join. The key is deliberately NOT here: `--ask` makes
/// nmcli read it from stdin.
pub fn secured_connect_args(ssid: &str) -> Vec<String> {
    ["--ask", "--wait", "25", "dev", "wifi", "connect", ssid]
        .map(str::to_owned)
        .to_vec()
}

/// Join a secured network, feeding `password` to nmcli on stdin (one line).
pub fn connect_secured(ssid: &str, password: &str) -> Result<(), String> {
    connect_secured_with(NMCLI, ssid, password)
}

pub fn connect_secured_with(program: &str, ssid: &str, password: &str) -> Result<(), String> {
    if ssid.starts_with('-') {
        return Err(t("Use Network Connections for this network").into());
    }
    // If a stale profile exists with an outdated/wrong PSK, remove it first so
    // `nmcli --ask dev wifi connect` prompts for and applies the new key on stdin.
    if program == NMCLI && saved_profile_exists(ssid) {
        let _ = run(NMCLI, &["connection", "delete", "id", ssid], 6000);
    }
    let args = secured_connect_args(ssid);
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let mut line = Vec::with_capacity(password.len() + 1);
    line.extend_from_slice(password.as_bytes());
    line.push(b'\n');
    let result =
        system_status::spawn_bounded_input(program, &args, Some(&line), true, 16 * 1024, 30_000);
    line.iter_mut().for_each(|byte| *byte = 0);
    match result {
        Some((true, _)) => Ok(()),
        Some((false, _)) => Err(tf(
            "Could not connect to {ssid}: check the password and try again",
            &[&ssid],
        )),
        None => Err(t("NetworkManager did not respond").into()),
    }
}

/// Key press routed to the password field.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PromptKey<'a> {
    Text(&'a str),
    Backspace,
    Enter,
    Escape,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PromptEffect {
    None,
    Edited,
    Submit,
    Cancel,
}

/// Masked network-key field. The secret never prints through `Debug`.
#[derive(Clone)]
pub struct PasswordPrompt {
    pub ssid: String,
    secret: String,
}

impl std::fmt::Debug for PasswordPrompt {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("PasswordPrompt")
            .field("ssid", &self.ssid)
            .field("chars", &self.secret.chars().count())
            .finish()
    }
}

impl PasswordPrompt {
    pub fn new(ssid: &str) -> Self {
        Self {
            ssid: ssid.to_owned(),
            secret: String::new(),
        }
    }

    pub fn len(&self) -> usize {
        self.secret.chars().count()
    }

    pub fn is_empty(&self) -> bool {
        self.secret.is_empty()
    }

    pub fn key(&mut self, key: PromptKey) -> PromptEffect {
        match key {
            PromptKey::Text(text) => {
                let mut edited = false;
                for c in text.chars().filter(|c| !c.is_control()) {
                    if self.len() < MAX_PASSWORD_CHARS {
                        self.secret.push(c);
                        edited = true;
                    }
                }
                if edited {
                    PromptEffect::Edited
                } else {
                    PromptEffect::None
                }
            }
            PromptKey::Backspace => {
                if self.secret.pop().is_some() {
                    PromptEffect::Edited
                } else {
                    PromptEffect::None
                }
            }
            PromptKey::Enter if self.is_empty() => PromptEffect::None,
            PromptKey::Enter => PromptEffect::Submit,
            PromptKey::Escape => PromptEffect::Cancel,
        }
    }

    /// Hand the secret to the connect worker; this prompt keeps nothing.
    pub fn take_secret(&mut self) -> String {
        std::mem::take(&mut self.secret)
    }
}

impl Drop for PasswordPrompt {
    fn drop(&mut self) {
        let mut bytes = std::mem::take(&mut self.secret).into_bytes();
        bytes.iter_mut().for_each(|byte| *byte = 0);
        std::hint::black_box(&bytes);
    }
}

// ---- state and rows --------------------------------------------------------

#[derive(Debug, Clone)]
pub struct CardState {
    pub kind: Kind,
    pub wifi: WifiList,
    pub busy: Busy,
    /// Open network-key field (Network card only).
    pub prompt: Option<PasswordPrompt>,
    pub power: Option<Detail>,
    pub dragging: bool,
    /// Level the user just set; shown until WirePlumber reads back.
    pub volume_override: Option<u16>,
    /// Output devices (Volume card): real list or the named reason.
    pub sinks: SinkList,
    /// Target of an output switch in flight.
    pub sink_pending: Option<String>,
    pub sink_error: Option<String>,
    /// Backlight level; `None` = no backlight device (desktop, VM).
    pub brightness: Option<u16>,
    pub brightness_override: Option<u16>,
    pub brightness_error: bool,
    pub dragging_brightness: bool,
    /// Bluetooth card state and an in-flight/failed power change.
    pub bluetooth: bluetooth::State,
    pub bt_busy: bool,
    pub bt_error: Option<String>,
    /// Notification card: the last read of Mako, an in-flight change and the
    /// reason the last change failed (both msgids).
    pub notifications: luna_notifications::State,
    pub notif_busy: bool,
    pub notif_error: Option<&'static str>,
    /// Luna's cards also carry the music line and the power mode; the other
    /// rices have both in their quick settings.
    pub extras: bool,
    pub now_playing: Option<NowPlaying>,
    pub media_busy: bool,
    pub power_mode: PowerMode,
    pub power_busy: bool,
}

impl CardState {
    pub fn new(kind: Kind) -> Self {
        Self {
            extras: false,
            now_playing: None,
            media_busy: false,
            power_mode: PowerMode::Loading,
            power_busy: false,
            kind,
            wifi: WifiList::Loading,
            busy: Busy::Idle,
            prompt: None,
            power: None,
            dragging: false,
            volume_override: None,
            sinks: SinkList::Loading,
            sink_pending: None,
            sink_error: None,
            brightness: None,
            brightness_override: None,
            brightness_error: false,
            dragging_brightness: false,
            bluetooth: bluetooth::State::Loading,
            bt_busy: false,
            bt_error: None,
            notifications: luna_notifications::State::Loading,
            notif_busy: false,
            notif_error: None,
        }
    }

    pub fn shown_brightness(&self) -> Option<u16> {
        self.brightness_override.or(self.brightness)
    }

    pub fn shown_volume(&self, status: &SystemStatus) -> Option<u16> {
        self.volume_override.or_else(|| status.volume_level())
    }
}

/// One line explaining the list (or why there is none).
pub fn network_status_text(status: &SystemStatus, card: &CardState) -> String {
    if let Some(prompt) = &card.prompt {
        return tf("{} requires a network key", &[&prompt.ssid]);
    }
    match (&status.wifi, &card.busy) {
        (WifiRadio::Unavailable, _) => {
            return t("No Wi-Fi adapter or NetworkManager not running").into()
        }
        (WifiRadio::Disabled, _) => return t("Wi-Fi is turned off").into(),
        (_, Busy::Working { ssid, connecting }) => {
            return tf(
                if *connecting {
                    "Connecting to {}..."
                } else {
                    "Disconnecting from {}..."
                },
                &[ssid],
            )
        }
        (_, Busy::Failed(reason)) => return reason.clone(),
        _ => {}
    }
    match &card.wifi {
        WifiList::Loading => t("Scanning for wireless networks...").into(),
        WifiList::Unavailable(reason) => reason.clone(),
        WifiList::Ready(list) if list.is_empty() => t("No wireless networks in range").into(),
        WifiList::Ready(list) if list.len() == 1 => t("1 wireless network available").into(),
        WifiList::Ready(list) => tf("{} wireless networks available", &[&list.len()]),
    }
}

/// Heading and hint for an empty Wi-Fi list; both follow the real radio and
/// scan state, nothing is shown that was not read.
pub fn network_empty_state(radio: WifiRadio, card: &CardState) -> (String, String) {
    let heading = t("No networks to show");
    match (radio, &card.wifi) {
        (WifiRadio::Unavailable, _) => (
            heading.into(),
            t("Connect a Wi-Fi adapter or start NetworkManager, then open this window again.")
                .into(),
        ),
        (WifiRadio::Disabled, _) => (
            heading.into(),
            t("Use the button below to turn Wi-Fi on.").into(),
        ),
        (_, WifiList::Loading) => (
            t("Scanning...").into(),
            t("Networks in range will appear here.").into(),
        ),
        (_, WifiList::Unavailable(_)) => (
            heading.into(),
            t("The scan did not finish. Close and reopen this window to try again.").into(),
        ),
        (_, WifiList::Ready(_)) => (
            heading.into(),
            t("No wireless network was found nearby.").into(),
        ),
    }
}

fn action(id: i32, label: String, enabled: bool, checked: bool) -> MenuRow {
    MenuRow {
        id,
        label,
        enabled,
        kind: MenuKind::Action {
            checked,
            radio: false,
        },
    }
}

/// Rows for one Wi-Fi list entry; the label is the accessible name too.
pub fn network_row(index: usize, net: &WifiNetwork, busy: bool) -> MenuRow {
    action(
        ID_WIFI_BASE + index as i32,
        tf("{}, signal {}%", &[&net.ssid, &net.signal])
            + t(if net.secured { ", secured" } else { ", open" })
            + if net.known && !net.active {
                t(", known network")
            } else {
                ""
            }
            + if net.active { t(", connected") } else { "" },
        !busy,
        net.active,
    )
}

pub fn network_rows(status: &SystemStatus, card: &CardState) -> Vec<MenuRow> {
    let busy = matches!(card.busy, Busy::Working { .. });
    let mut rows = Vec::new();
    if status.wifi == WifiRadio::Enabled {
        if let WifiList::Ready(list) = &card.wifi {
            rows.extend(
                list.iter()
                    .enumerate()
                    .map(|(i, n)| network_row(i, n, busy)),
            );
        }
    }
    rows
}

fn radio(id: i32, label: String, enabled: bool, checked: bool) -> MenuRow {
    MenuRow {
        id,
        label,
        enabled,
        kind: MenuKind::Action {
            checked,
            radio: true,
        },
    }
}

/// The output devices shown (default first, at most [`SINK_SLOTS`]), with
/// their index in the rows. Empty unless the list is ready.
pub fn visible_sinks(card: &CardState) -> Vec<&Sink> {
    let SinkList::Ready(_, list) = &card.sinks else {
        return Vec::new();
    };
    let mut ordered: Vec<&Sink> = list.iter().filter(|s| s.default).collect();
    ordered.extend(list.iter().filter(|s| !s.default));
    ordered.truncate(SINK_SLOTS);
    ordered
}

pub fn volume_rows(
    status: &SystemStatus,
    card: &CardState,
    mute_label: String,
    mute_enabled: bool,
) -> Vec<MenuRow> {
    let level = card.shown_volume(status);
    let slider = match (&status.audio, level) {
        (Audio::Unavailable, _) | (_, None) => {
            t("Volume unavailable: audio service (wpctl) not responding").to_owned()
        }
        (_, Some(level)) => tf("Volume {}%", &[&level]),
    };
    let mut rows = vec![action(ID_SLIDER, slider, level.is_some(), false)];
    for (index, sink) in visible_sinks(card).into_iter().enumerate() {
        rows.push(radio(
            ID_SINK_BASE + index as i32,
            tf(
                "Output device {}{}",
                &[&sink.label, &if sink.default { t(", default") } else { "" }],
            ),
            card.sink_pending.is_none(),
            sink.default,
        ));
    }
    if card.extras {
        let enabled = card.now_playing.is_some() && !card.media_busy;
        rows.push(action(ID_MUSIC, music_text(card), enabled, false));
        rows.push(action(
            ID_MUSIC_NEXT,
            t("Next track").into(),
            enabled,
            false,
        ));
    }
    rows.push(action(
        ID_MUTE,
        mute_label,
        mute_enabled,
        status.audio == Audio::Muted,
    ));
    rows.push(action(
        ID_SOUND_LINK,
        t("Sound settings...").into(),
        true,
        false,
    ));
    rows
}

/// The title of the running player, or that there is none.
fn music_text(card: &CardState) -> String {
    match &card.now_playing {
        None => t("Nothing playing").into(),
        Some(now) if now.artist.is_empty() => now.title.clone(),
        Some(now) if now.title.is_empty() => now.artist.clone(),
        Some(now) => format!("{} - {}", now.title, now.artist),
    }
}

/// The sink a `ID_SINK_BASE + index` row stands for.
pub fn sink_for_row(card: &CardState, id: i32) -> Option<Sink> {
    let index = usize::try_from(id - ID_SINK_BASE).ok()?;
    visible_sinks(card).get(index).map(|sink| (*sink).clone())
}

/// One line under the output heading when there is no device row to show.
pub fn sink_status_text(card: &CardState) -> Option<String> {
    if let Some(error) = &card.sink_error {
        return Some(error.clone());
    }
    if card.sink_pending.is_some() {
        return Some(t("Switching output device...").into());
    }
    match &card.sinks {
        SinkList::Loading => Some(t("Reading output devices...").into()),
        SinkList::Unavailable(reason) => Some(reason.clone()),
        SinkList::Ready(_, list) if list.is_empty() => Some(t("No output devices found").into()),
        SinkList::Ready(..) => None,
    }
}

// ---- Bluetooth card --------------------------------------------------------

/// One line explaining the Bluetooth card state (or why it has no list).
pub fn bluetooth_status_text(card: &CardState) -> String {
    if let Some(error) = &card.bt_error {
        return error.clone();
    }
    if card.bt_busy {
        return t("Changing Bluetooth state...").into();
    }
    match &card.bluetooth {
        bluetooth::State::Loading => t("Reading Bluetooth adapter...").into(),
        bluetooth::State::Unavailable(reason) => reason.clone(),
        bluetooth::State::Ready(adapter) if !adapter.powered => t("Bluetooth is turned off").into(),
        bluetooth::State::Ready(adapter) if adapter.devices.is_empty() => {
            t("No devices connected").into()
        }
        bluetooth::State::Ready(adapter) if adapter.devices.len() + adapter.more == 1 => {
            t("1 device connected").into()
        }
        bluetooth::State::Ready(adapter) => tf(
            "{} devices connected",
            &[&(adapter.devices.len() + adapter.more)],
        ),
    }
}

/// Devices the card lists: the connected ones, then the paired ones.
pub fn choosable_devices(card: &CardState) -> impl Iterator<Item = &bluetooth::Device> {
    let adapter = match &card.bluetooth {
        bluetooth::State::Ready(adapter) if adapter.powered => Some(adapter),
        _ => None,
    };
    adapter
        .into_iter()
        .flat_map(|adapter| adapter.devices.iter().chain(&adapter.known))
        .take(BT_CHOICES)
}

/// Rows: the power switch, the paired devices (a click connects or
/// disconnects one), the Bluetooth settings link. The power row only works with a real adapter.
pub fn bluetooth_rows(card: &CardState) -> Vec<MenuRow> {
    let (toggle, ready) = match &card.bluetooth {
        bluetooth::State::Ready(adapter) => (
            if adapter.powered {
                t("Turn Bluetooth off")
            } else {
                t("Turn Bluetooth on")
            },
            true,
        ),
        _ => (t("Bluetooth unavailable"), false),
    };
    let mut rows = vec![action(
        ID_BT_TOGGLE,
        toggle.into(),
        ready && !card.bt_busy,
        false,
    )];
    for (index, device) in choosable_devices(card).enumerate() {
        let label = if device.connected {
            tf("{}, connected", &[&device.name])
        } else {
            device.name.clone()
        };
        let id = ID_BT_DEVICE_BASE + index as i32;
        rows.push(action(id, label, !card.bt_busy, device.connected));
    }
    rows.push(action(
        ID_BT_LINK,
        t("Bluetooth Settings...").into(),
        true,
        false,
    ));
    rows
}

// ---- Notifications card -----------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Tone {
    Normal,
    Muted,
    Alert,
}

/// The first status line: what the card knows about the notification host.
pub fn notifications_headline(card: &CardState) -> (String, Tone) {
    use luna_notifications::State;
    if let Some(error) = card.notif_error {
        return (t(error).into(), Tone::Alert);
    }
    if card.notif_busy {
        return (t("Applying...").into(), Tone::Muted);
    }
    match &card.notifications {
        State::Loading => (t("Reading notifications...").into(), Tone::Muted),
        State::Unavailable(reason) => (t(reason).into(), Tone::Muted),
        State::Failed(reason) => (t(reason).into(), Tone::Alert),
        State::Ready(ready) => {
            let count = if ready.truncated {
                format!("{}+", ready.active_count)
            } else {
                ready.active_count.to_string()
            };
            let text = match ready.active_count {
                0 => t("No new notifications").into(),
                1 if !ready.truncated => t("1 new notification").into(),
                _ => tf("{} new notifications", &[&count]),
            };
            (text, Tone::Normal)
        }
    }
}

/// History line: how many earlier notifications Mako still holds, or that
/// this Mako cannot list its history at all.
pub fn notifications_history_line(card: &CardState) -> Option<String> {
    let ready = card.notifications.ready()?;
    if !ready.history_supported {
        return Some(t("History is not available in this Mako version").into());
    }
    (ready.history_count > 0).then(|| {
        if ready.history_count == 1 {
            t("1 earlier notification in history").into()
        } else {
            tf(
                "{} earlier notifications in history",
                &[&ready.history_count],
            )
        }
    })
}

/// Why Do Not Disturb cannot be shown or changed (only when Mako did not
/// report its mode).
pub fn notifications_dnd_note(card: &CardState) -> Option<String> {
    match card.notifications.ready()?.dnd {
        Dnd::Unavailable(DndReason::NoFullSession) => {
            Some(t("Do Not Disturb needs a full RiceBowl login").into())
        }
        Dnd::Unavailable(DndReason::HostUnverified) => {
            Some(t("Do Not Disturb: notification service not verified").into())
        }
        Dnd::Unavailable(DndReason::NeedsJq) => {
            Some(t("Do Not Disturb needs the jq tool for this Mako version").into())
        }
        Dnd::Unavailable(DndReason::Unknown) => {
            Some(t("Do Not Disturb state could not be read").into())
        }
        Dnd::On | Dnd::Off => None,
    }
}

/// Every status line of the card in reading order, for assistive technology
/// (the painter draws the same three sources).
pub fn notifications_status_lines(card: &CardState) -> Vec<String> {
    let mut lines = vec![notifications_headline(card).0];
    lines.extend(notifications_history_line(card));
    lines.extend(notifications_dnd_note(card));
    lines
}

/// Rows: the newest notifications (information only), then Do Not Disturb,
/// Clear all and the link to the full notification center.
pub fn notifications_rows(card: &CardState) -> Vec<MenuRow> {
    let ready = card.notifications.ready();
    let mut rows: Vec<MenuRow> = ready
        .map(|ready| ready.recent.as_slice())
        .unwrap_or_default()
        .iter()
        .enumerate()
        .map(|(index, item)| {
            action(
                ID_NOTIF_ITEM_BASE + index as i32,
                item.label(),
                false,
                false,
            )
        })
        .collect();
    let idle = !card.notif_busy;
    let (dnd_label, dnd_enabled, dnd_checked) = match ready.map(|ready| ready.dnd) {
        Some(Dnd::On) => (t("Do Not Disturb"), idle, true),
        Some(Dnd::Off) => (t("Do Not Disturb"), idle, false),
        _ => (t("Do Not Disturb unavailable"), false, false),
    };
    rows.push(action(
        ID_NOTIF_DND,
        dnd_label.into(),
        dnd_enabled,
        dnd_checked,
    ));
    let active = ready.map_or(0, |ready| ready.active_count);
    rows.push(action(
        ID_NOTIF_CLEAR,
        if active > 0 {
            tf("Clear all ({})", &[&active])
        } else {
            t("Clear all").into()
        },
        active > 0 && idle,
        false,
    ));
    rows.push(action(
        ID_NOTIF_CENTER,
        t("Notification Center...").into(),
        true,
        false,
    ));
    rows
}

pub(crate) fn notifications_buttons(card: Rect) -> [Rect; 3] {
    [
        Rect::new(card.x + 8, card.y + card.h - 84, card.w - 16, 22),
        Rect::new(card.x + 8, card.y + card.h - 58, card.w - 16, 22),
        Rect::new(card.x + 8, card.y + card.h - 28, card.w - 16, 22),
    ]
}

/// "2 hr 14 min" / "45 min".
pub fn format_minutes(minutes: u32) -> String {
    if minutes >= 60 {
        tf(
            "{} hr {} min",
            &[&(minutes / 60), &format!("{:02}", minutes % 60)],
        )
    } else {
        tf("{} min", &[&minutes])
    }
}

pub fn power_lines(detail: Option<&Detail>) -> Vec<String> {
    let Some(detail) = detail else {
        return vec![t("Battery status unavailable: kernel supply not readable").into()];
    };
    vec![
        tf("Charge: {}%", &[&detail.percent]),
        tf("State: {}", &[&detail.state.label()]),
        match (detail.state, detail.minutes) {
            (ChargeState::Discharging, Some(m)) => tf("Time left: {}", &[&format_minutes(m)]),
            (ChargeState::Charging, Some(m)) => tf("Full in: {}", &[&format_minutes(m)]),
            (ChargeState::Discharging | ChargeState::Charging, None) => {
                t("Time left: not reported").into()
            }
            _ => t("Time left: not applicable").into(),
        },
    ]
}

pub fn power_rows(card: &CardState) -> Vec<MenuRow> {
    let mut rows: Vec<MenuRow> = power_lines(card.power.as_ref())
        .into_iter()
        .map(|line| action(0, line, false, false))
        .collect();
    let bright_level = card.shown_brightness();
    let bright = match bright_level {
        Some(level) => tf("Brightness {}%", &[&level]),
        None => t("Brightness unavailable: no backlight device").to_owned(),
    };
    rows.push(action(ID_BRIGHT, bright, bright_level.is_some(), false));
    if card.extras {
        let offered: Vec<Mode> = card.power_mode.offered().collect();
        for (index, mode) in MODES.into_iter().enumerate() {
            rows.push(radio(
                ID_MODE_BASE + index as i32,
                mode.label().into(),
                offered.contains(&mode) && !card.power_busy,
                card.power_mode.active() == Some(mode),
            ));
        }
    }
    rows.push(action(
        ID_POWER_LINK,
        t("Power Options...").into(),
        true,
        false,
    ));
    rows
}

/// The battery popup exists only for a real system battery.
pub fn power_popup_available(power: &crate::power::PowerStatus) -> bool {
    !power.hides_item()
}

/// Keep the selected Wi-Fi row inside the visible `window`.
pub fn fix_first(first: usize, selected: usize, networks: usize, window: usize) -> usize {
    let max_first = networks.saturating_sub(window);
    let mut first = first.min(max_first);
    if selected < networks {
        if selected < first {
            first = selected;
        } else if selected >= first + window {
            first = selected + 1 - window;
        }
    }
    first.min(max_first)
}

pub fn scroll_first(first: usize, delta: isize, networks: usize, window: usize) -> usize {
    first
        .saturating_add_signed(delta)
        .min(networks.saturating_sub(window))
}

// ---- hit testing -----------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Hit {
    Outside,
    Inside,
    Close,
    Slider(u16),
    Brightness(u16),
    Row(usize),
}

pub(crate) fn net_footer(index: u32) -> Rect {
    Rect::new(8, 172 + index as i32 * 26, W as i32 - 16, 24)
}

/// `rows` is the number of popup rows; for Network the last two are the
/// Wi-Fi switch and the Network Connections button.
pub fn hit(kind: Kind, rows: usize, first: usize, x: f64, y: f64) -> Hit {
    if !x.is_finite() || !y.is_finite() || !card_rect(kind).contains(x, y) {
        return Hit::Outside;
    }
    match kind {
        Kind::Volume => {
            let layout = volume_layout();
            let sinks = rows.saturating_sub(VOLUME_LEADING_ROWS + MUSIC_ROWS + 2);
            let mute = VOLUME_LEADING_ROWS + sinks + MUSIC_ROWS;
            if layout.slider.contains(x, y) {
                Hit::Slider(value_at(y, layout.track_top, layout.track_bottom))
            } else if layout.mute.contains(x, y) {
                Hit::Row(mute)
            } else if layout.link.contains(x, y) {
                Hit::Row(mute + 1)
            } else if layout.music.contains(x, y) {
                Hit::Row(mute - 2)
            } else if layout.next.contains(x, y) {
                Hit::Row(mute - 1)
            } else if let Some(index) =
                (0..sinks.min(SINK_SLOTS)).find(|&index| sink_rect(index).contains(x, y))
            {
                Hit::Row(VOLUME_LEADING_ROWS + index)
            } else {
                Hit::Inside
            }
        }
        Kind::Bluetooth => {
            let card = card_rect(kind);
            if y < f64::from(card.y + 28) {
                return if x >= f64::from(card.x + card.w - 32) {
                    Hit::Close
                } else {
                    Hit::Inside
                };
            }
            let toggle = Rect::new(card.x + 8, card.y + card.h - 54, card.w - 16, 22);
            let link = Rect::new(card.x + 8, card.y + card.h - 28, card.w - 16, 22);
            if toggle.contains(x, y) && rows > 0 {
                Hit::Row(0)
            } else if link.contains(x, y) && rows > 0 {
                Hit::Row(rows - 1)
            } else {
                let devices = rows.saturating_sub(2);
                (0..devices)
                    .find(|&index| bt_device_rect(card, index).contains(x, y))
                    .map_or(Hit::Inside, |index| Hit::Row(index + 1))
            }
        }
        Kind::Notifications => {
            let card = card_rect(kind);
            if y < f64::from(card.y + 28) {
                return if x >= f64::from(card.x + card.w - 32) {
                    Hit::Close
                } else {
                    Hit::Inside
                };
            }
            let buttons = notifications_buttons(card);
            match buttons.iter().position(|button| button.contains(x, y)) {
                Some(slot) if rows >= 3 => Hit::Row(rows - 3 + slot),
                _ => Hit::Inside,
            }
        }
        Kind::Power => {
            let card = card_rect(kind);
            let bright = power_bright_rect(card);
            let link = Rect::new(card.x + 8, card.y + card.h - 28, card.w - 16, 22);
            if bright.contains(x, y) {
                Hit::Brightness(power_bright_value(x))
            } else if link.contains(x, y) && rows > 0 {
                Hit::Row(rows - 1)
            } else if let Some(index) =
                (0..MODE_ROWS).find(|&index| rows > MODE_ROWS && mode_rect(index).contains(x, y))
            {
                Hit::Row(rows - 1 - MODE_ROWS + index)
            } else {
                Hit::Inside
            }
        }
        Kind::Network => {
            if y < 28.0 {
                return if x >= f64::from(W - 32) {
                    Hit::Close
                } else {
                    Hit::Inside
                };
            }
            let networks = rows.saturating_sub(2);
            let list_bottom = NET_ROW_TOP + NET_WINDOW as u32 * NET_ROW_H;
            if y >= f64::from(NET_ROW_TOP) && y < f64::from(list_bottom) {
                let index = first + ((y as u32 - NET_ROW_TOP) / NET_ROW_H) as usize;
                return if index < networks {
                    Hit::Row(index)
                } else {
                    Hit::Inside
                };
            }
            for (slot, button) in [net_footer(0), net_footer(1)].iter().enumerate() {
                if button.contains(x, y) && rows >= 2 {
                    return Hit::Row(networks + slot);
                }
            }
            Hit::Inside
        }
    }
}

// ---- background volume writer ----------------------------------------------

/// Coalescing `wpctl set-volume` writer: a drag produces many values, only
/// the newest is applied. A fresh readback follows each batch so the slider
/// shows what WirePlumber really holds.
pub struct VolumeWriter {
    slot: Arc<(Mutex<Option<u16>>, Condvar)>,
    busy: Arc<AtomicBool>,
}

impl VolumeWriter {
    pub fn start(on_done: impl Fn(bool) + Send + 'static) -> Self {
        Self::start_with(system_status::set_volume_percent, on_done)
    }

    /// The same coalescing writer for another 0..=100 control (brightness).
    pub fn start_with(setter: fn(u16) -> bool, on_done: impl Fn(bool) + Send + 'static) -> Self {
        let slot = Arc::new((Mutex::new(None::<u16>), Condvar::new()));
        let busy = Arc::new(AtomicBool::new(false));
        let (worker_slot, worker_busy) = (slot.clone(), busy.clone());
        thread::spawn(move || loop {
            let value = {
                let (lock, cvar) = &*worker_slot;
                let mut guard = lock.lock().unwrap_or_else(|e| e.into_inner());
                while guard.is_none() {
                    guard = cvar.wait(guard).unwrap_or_else(|e| e.into_inner());
                }
                let value = guard.take();
                if value.is_some() {
                    worker_busy.store(true, Ordering::SeqCst);
                }
                value
            };
            let Some(value) = value else { continue };
            let ok = setter(value);
            let pending = worker_slot.0.lock().map(|g| g.is_some()).unwrap_or(false);
            if !pending {
                worker_busy.store(false, Ordering::SeqCst);
                on_done(ok);
            }
        });
        Self { slot, busy }
    }

    pub fn set(&self, percent: u16) {
        let (lock, cvar) = &*self.slot;
        *lock.lock().unwrap_or_else(|e| e.into_inner()) = Some(percent.min(100));
        self.busy.store(true, Ordering::SeqCst);
        cvar.notify_one();
    }

    pub fn idle(&self) -> bool {
        !self.busy.load(Ordering::SeqCst)
    }
}

// ---- painting --------------------------------------------------------------

const BEIGE: u32 = 0xffec_e9d8;
const WHITE: u32 = 0xffff_ffff;
const SHADOW: u32 = 0xffac_a899;
const DARK: u32 = 0xff71_6f64;
const INK: u32 = 0xff00_0000;
const GRAY: u32 = 0xff80_8080;
/// Informational (not disabled) secondary text. `GRAY` is XP's disabled-text
/// colour (WCAG exempts inactive controls); status lines such as "Audio
/// service unavailable" are read, so they use this darker grey (>= 4.5:1 on
/// both `BEIGE` and `WHITE`, asserted in tests/test_luna_contrast.py).
const MUTED: u32 = 0xff5f_5d52;
const LINK: u32 = 0xff00_3399;
const SELECT: u32 = 0xff31_6ac5;
const FRAME: u32 = 0xff00_3c74;
const TITLE_TOP: u32 = 0xff3a_80f0;
const TITLE_BOTTOM: u32 = 0xff0a_4fd0;
const GREEN: u32 = 0xff2e_a043;
const AMBER: u32 = 0xffd9_8a00;
const RED: u32 = 0xffc8_2a1e;

struct Pen<'a> {
    canvas: &'a mut [u8],
    style: &'a PanelStyle,
}

impl Pen<'_> {
    fn rect(&mut self, x: i32, y: i32, w: i32, h: i32, color: u32) {
        if w > 0 && h > 0 && x >= 0 && y >= 0 {
            fill_rect(
                self.canvas,
                W,
                H,
                x as u32,
                y as u32,
                w as u32,
                h as u32,
                color,
            );
        }
    }

    fn rounded(&mut self, r: Rect, radius: u32, color: u32) {
        if r.w > 0 && r.h > 0 && r.x >= 0 && r.y >= 0 {
            crate::raster::fill_rounded_rect(
                self.canvas,
                W,
                H,
                r.x as u32,
                r.y as u32,
                r.w as u32,
                r.h as u32,
                radius,
                color,
            );
        }
    }

    fn bevel(&mut self, r: Rect, raised: bool) {
        let (hi, lo) = if raised { (WHITE, DARK) } else { (DARK, WHITE) };
        self.rect(r.x, r.y, r.w, r.h, if raised { BEIGE } else { WHITE });
        self.rect(r.x, r.y, r.w, 1, hi);
        self.rect(r.x, r.y, 1, r.h, hi);
        self.rect(r.x, r.y + r.h - 1, r.w, 1, lo);
        self.rect(r.x + r.w - 1, r.y, 1, r.h, lo);
        if raised {
            self.rect(r.x + 1, r.y + r.h - 2, r.w - 2, 1, SHADOW);
            self.rect(r.x + r.w - 2, r.y + 1, 1, r.h - 2, SHADOW);
        }
    }

    fn text(&mut self, x: i32, y: i32, text: &str, color: u32) {
        crate::paint_popup_label(
            self.canvas,
            W,
            H,
            x.max(0) as u32,
            y.max(0) as u32,
            text,
            color,
            self.style,
        );
    }

    fn fit(&self, text: &str, width: u32) -> String {
        crate::text_render::fit_rice_text(text, width, self.style)
    }

    fn text_right(&mut self, right: i32, y: i32, text: &str, color: u32) {
        let width = rice_text_width(text, self.style) as i32;
        self.text(right - width, y, text, color);
    }

    fn focus_ring(&mut self, r: Rect) {
        for dx in (0..r.w).step_by(2) {
            self.rect(r.x + dx, r.y, 1, 1, SELECT);
            self.rect(r.x + dx, r.y + r.h - 1, 1, 1, SELECT);
        }
        for dy in (0..r.h).step_by(2) {
            self.rect(r.x, r.y + dy, 1, 1, SELECT);
            self.rect(r.x + r.w - 1, r.y + dy, 1, 1, SELECT);
        }
    }

    fn title_bar(&mut self, r: Rect, title: &str) {
        for row in 0..r.h {
            let t = row as u32 * 255 / r.h.max(1) as u32;
            let mix = |a: u32, b: u32, shift: u32| {
                (((a >> shift) & 0xff) * (255 - t) + ((b >> shift) & 0xff) * t) / 255
            };
            let color = 0xff00_0000
                | (mix(TITLE_TOP, TITLE_BOTTOM, 16) << 16)
                | (mix(TITLE_TOP, TITLE_BOTTOM, 8) << 8)
                | mix(TITLE_TOP, TITLE_BOTTOM, 0);
            self.rect(r.x, r.y + row, r.w, 1, color);
        }
        self.text(r.x + 8, r.y + (r.h - 10) / 2, title, WHITE);
    }

    fn checkbox(&mut self, x: i32, y: i32, checked: bool, enabled: bool) {
        self.bevel(Rect::new(x, y, 13, 13), false);
        self.rect(x + 1, y + 1, 11, 11, if enabled { WHITE } else { BEIGE });
        if checked {
            let ink = if enabled { INK } else { GRAY };
            self.rect(x + 3, y + 6, 1, 3, ink);
            self.rect(x + 4, y + 7, 1, 3, ink);
            self.rect(x + 5, y + 8, 1, 1, ink);
            for step in 0..5 {
                self.rect(x + 5 + step, y + 8 - step, 1, 2, ink);
            }
        }
    }

    fn link(&mut self, x: i32, y: i32, text: &str, selected: bool) {
        let color = if selected { SELECT } else { LINK };
        self.text(x, y, text, color);
        let width = rice_text_width(text, self.style) as i32;
        self.rect(x, y + 11, width, 1, color);
    }
}

/// Everything the painter needs, resolved by the caller from real state.
pub struct View<'a> {
    pub state: &'a CardState,
    pub rows: &'a [MenuRow],
    pub selected: usize,
    pub first: usize,
    pub volume: Option<u16>,
    pub muted: bool,
    pub network_status: String,
    pub wifi_radio: WifiRadio,
}

pub fn paint(canvas: &mut [u8], style: &PanelStyle, view: &View) {
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&0_u32.to_le_bytes());
    }
    let mut pen = Pen { canvas, style };
    match view.state.kind {
        Kind::Volume => paint_volume(&mut pen, view),
        Kind::Network => paint_network(&mut pen, view),
        Kind::Power => paint_power(&mut pen, view),
        Kind::Bluetooth => paint_bluetooth(&mut pen, view),
        Kind::Notifications => paint_notifications(&mut pen, view),
    }
}

fn frame(pen: &mut Pen, card: Rect) {
    pen.rect(card.x, card.y, card.w, card.h, FRAME);
    pen.bevel(
        Rect::new(card.x + 1, card.y + 1, card.w - 2, card.h - 2),
        true,
    );
}

fn center_text(pen: &mut Pen, center: i32, y: i32, text: &str, color: u32) {
    let width = rice_text_width(text, pen.style) as i32;
    pen.text(center - width / 2, y, text, color);
}

/// Classic XP red beveled close button (16x16) for tray popup title bars (P2-5).
fn paint_close_button(pen: &mut Pen, x: i32, y: i32) {
    pen.rect(x, y, 16, 16, 0xff8e_2214);
    pen.rect(x + 1, y + 1, 14, 14, WHITE);
    for dy in 2..14 {
        let color = if dy < 6 {
            0xffe9_684c
        } else if dy < 10 {
            0xffd9_462a
        } else {
            0xffc0_2e16
        };
        pen.rect(x + 2, y + dy, 12, 1, color);
    }
    // Crisp 2 px white cross.
    for i in 0..6 {
        pen.rect(x + 4 + i, y + 5 + i, 2, 1, WHITE);
        pen.rect(x + 10 - i, y + 5 + i, 2, 1, WHITE);
    }
}

/// Classic XP Luna push button with dark-blue border, rounded corner cutouts,
/// warm vertical face and bottom bevel (P2-5).
fn paint_xp_button(pen: &mut Pen, rect: Rect, label: &str, enabled: bool, focused: bool) {
    pen.rect(rect.x, rect.y, rect.w, rect.h, FRAME);
    // Corner pixels match the card beige for a subtle XP rounded edge.
    for (cx, cy) in [
        (rect.x, rect.y),
        (rect.x + rect.w - 1, rect.y),
        (rect.x, rect.y + rect.h - 1),
        (rect.x + rect.w - 1, rect.y + rect.h - 1),
    ] {
        pen.rect(cx, cy, 1, 1, BEIGE);
    }
    let inner_h = (rect.h - 2).max(1);
    for dy in 0..inner_h {
        let color = if !enabled {
            BEIGE
        } else if dy < 2 {
            WHITE
        } else if dy + 2 >= inner_h {
            0xffd6_d0c4
        } else if dy * 2 < inner_h {
            0xfff7_f6f0
        } else {
            0xffea_e6dc
        };
        pen.rect(rect.x + 1, rect.y + 1 + dy, rect.w - 2, 1, color);
    }
    pen.text(
        rect.x + 10,
        rect.y + 7,
        label,
        if enabled { INK } else { GRAY },
    );
    if focused {
        pen.focus_ring(Rect::new(rect.x + 3, rect.y + 3, rect.w - 6, rect.h - 6));
    }
}

/// One vertical slider column (volume or brightness). When `volume_wedge` is
/// true, draws XP's classic tapered volume scale along the left side (P2-5).
fn paint_slider(
    pen: &mut Pen,
    layout: &VolumeLayout,
    track_x: i32,
    level: Option<u16>,
    fill: u32,
    selected: bool,
    volume_wedge: bool,
) {
    let enabled = level.is_some();
    if enabled && volume_wedge {
        // Classic XP tapered volume triangle on the left + tick marks on the right.
        for step in 0..=10 {
            let y = layout.track_bottom - step * TRACK_LEN / 10;
            let len = if step % 5 == 0 { 8 } else { 5 };
            pen.rect(track_x + 12, y, len, 1, DARK);
        }
        let span = TRACK_LEN.max(1);
        for dy in 0..=span {
            let y = layout.track_top + dy;
            let width = ((span - dy) * 11 / span).max(1);
            let left = track_x - 23;
            pen.rect(left, y, 1, 1, SHADOW);
            pen.rect(left + width, y, 1, 1, WHITE);
            if dy == 0 {
                pen.rect(left, y, width + 1, 1, SHADOW);
            }
        }
    } else if enabled {
        // Tick marks every 10 %, longer at 0/50/100 (none without a real level).
        for step in 0..=10 {
            let y = layout.track_bottom - step * TRACK_LEN / 10;
            let len = if step % 5 == 0 { 8 } else { 5 };
            pen.rect(track_x - 20, y, len, 1, DARK);
            pen.rect(track_x + 20 - len, y, len, 1, DARK);
        }
    }
    if enabled {
        pen.bevel(
            Rect::new(track_x - 3, layout.track_top - 2, 6, TRACK_LEN + 5),
            false,
        );
    }
    let Some(level) = level else { return };
    let thumb_top = thumb_y(level);
    pen.rect(
        track_x - 1,
        thumb_top,
        2,
        (layout.track_bottom - thumb_top).max(0),
        fill,
    );
    let thumb = Rect::new(track_x - 10, thumb_top - 6, 20, 12);
    pen.bevel(thumb, true);
    pen.rect(thumb.x + 2, thumb.y + 2, thumb.w - 4, 2, WHITE);
    pen.rect(thumb.x + 4, thumb.y + 5, thumb.w - 8, 1, DARK);
    pen.rect(thumb.x + 4, thumb.y + 6, thumb.w - 8, 1, WHITE);
    if selected {
        pen.focus_ring(Rect::new(
            thumb.x - 2,
            thumb.y - 2,
            thumb.w + 4,
            thumb.h + 4,
        ));
    }
}

fn row_selected(view: &View, id: i32) -> bool {
    view.rows.get(view.selected).is_some_and(|row| row.id == id)
}

fn paint_volume(pen: &mut Pen, view: &View) {
    let layout = volume_layout();
    frame(pen, layout.card);
    let card = layout.card;
    center_text(pen, layout.track_x, card.y + 9, t("Volume"), INK);
    pen.rect(card.x + 8, card.y + 26, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + 27, card.w - 16, 1, WHITE);

    let readout = match (view.volume, view.muted) {
        (None, _) => t("N/A").to_owned(),
        (Some(_), true) => t("Muted").to_owned(),
        (Some(level), false) => format!("{level}%"),
    };
    let readout_y = layout.track_bottom + 4;
    center_text(pen, layout.track_x, readout_y, &readout, MUTED);
    paint_slider(
        pen,
        &layout,
        layout.track_x,
        view.volume,
        if view.muted { SHADOW } else { 0xff5b_9bd5 },
        row_selected(view, ID_SLIDER),
        true,
    );
    if view.volume.is_none() {
        center_text(pen, layout.track_x, card.y + 62, t("Audio service"), MUTED);
        center_text(pen, layout.track_x, card.y + 76, t("unavailable"), MUTED);
    }

    // Output devices.
    pen.rect(card.x + 8, card.y + SINK_TOP - 16, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + SINK_TOP - 15, card.w - 16, 1, WHITE);
    let sinks = visible_sinks(view.state);
    for (index, sink) in sinks.iter().enumerate() {
        let row = VOLUME_LEADING_ROWS + index;
        radio_row(pen, view, row, sink_rect(index), &sink.label, sink.default);
    }
    // The heading makes room for a problem, so it never runs into the devices.
    let status = sink_status_text(view.state);
    let color = match (&status, &view.state.sink_error) {
        (None, _) => INK,
        (_, Some(_)) => RED,
        _ => MUTED,
    };
    let heading = status.unwrap_or_else(|| t("Output device").into());
    let heading = pen.fit(&heading, (card.w - 20) as u32);
    pen.text(card.x + 10, card.y + SINK_TOP - 12, &heading, color);

    paint_music(pen, view, &layout, VOLUME_LEADING_ROWS + sinks.len());

    pen.rect(card.x + 8, card.y + 212, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + 213, card.w - 16, 1, WHITE);
    let mute_index = VOLUME_LEADING_ROWS + sinks.len() + MUSIC_ROWS;
    pen.checkbox(
        layout.mute.x + 6,
        layout.mute.y + 3,
        view.muted,
        view.rows.get(mute_index).is_some_and(|row| row.enabled),
    );
    pen.text(layout.mute.x + 26, layout.mute.y + 5, t("Mute"), INK);
    if view.selected == mute_index {
        pen.focus_ring(layout.mute);
    }
    let sound_label = pen.fit(
        t("Sound settings"),
        (card.x + card.w - layout.link.x - 10).max(20) as u32,
    );
    pen.link(
        layout.link.x + 6,
        layout.link.y + 4,
        &sound_label,
        view.selected == mute_index + 1,
    );
}

/// A circular XP radio button with its label, taking its state from `View::rows`.
fn radio_row(pen: &mut Pen, view: &View, index: usize, rect: Rect, label: &str, checked: bool) {
    let enabled = view.rows.get(index).is_some_and(|row| row.enabled);
    let (ink, inside) = if enabled { (INK, WHITE) } else { (GRAY, BEIGE) };
    let border = if enabled { 0xff1c_5180 } else { SHADOW };
    pen.rounded(Rect::new(rect.x + 1, rect.y + 1, 13, 13), 6, border);
    pen.rounded(Rect::new(rect.x + 2, rect.y + 2, 11, 11), 5, inside);
    if checked {
        let dot = if enabled { 0xff21_a121 } else { GRAY };
        pen.rounded(Rect::new(rect.x + 5, rect.y + 5, 5, 5), 2, dot);
    }
    let label = pen.fit(label, (rect.w - 22) as u32);
    pen.text(rect.x + 18, rect.y + 3, &label, ink);
    if view.selected == index {
        pen.focus_ring(rect);
    }
}

/// The playing title behind its play/pause button, and next track.
fn paint_music(pen: &mut Pen, view: &View, layout: &VolumeLayout, row: usize) {
    let card = layout.card;
    pen.rect(card.x + 8, card.y + MUSIC_TOP - 3, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + MUSIC_TOP - 2, card.w - 16, 1, WHITE);
    let enabled = view.rows.get(row).is_some_and(|row| row.enabled);
    let ink = if enabled { INK } else { GRAY };
    let play = Rect::new(layout.music.x + 2, layout.music.y + 1, 22, 16);
    let next = Rect::new(layout.next.x + 2, layout.next.y + 1, 22, 16);
    pen.bevel(play, true);
    pen.bevel(next, true);
    let playing = view
        .state
        .now_playing
        .as_ref()
        .is_some_and(|now| now.status == Playback::Playing);
    let (x, y) = (play.x + 8, play.y + 4);
    if playing {
        pen.rect(x, y, 2, 8, ink);
        pen.rect(x + 4, y, 2, 8, ink);
    } else {
        triangle(pen, x + 1, y, ink);
    }
    triangle(pen, next.x + 7, next.y + 4, ink);
    pen.rect(next.x + 12, next.y + 4, 2, 8, ink);
    let label = pen.fit(&music_text(view.state), (layout.music.w - 32) as u32);
    pen.text(layout.music.x + 30, layout.music.y + 5, &label, ink);
    for (index, rect) in [layout.music, layout.next].into_iter().enumerate() {
        if view.selected == row + index {
            pen.focus_ring(rect);
        }
    }
}

/// A play arrow, four pixels wide and eight high.
fn triangle(pen: &mut Pen, x: i32, y: i32, color: u32) {
    for step in 0..4 {
        pen.rect(x + step, y + step, 1, 8 - 2 * step, color);
    }
}

/// Row of the device at `index` in Luna's Bluetooth card.
fn bt_device_rect(card: Rect, index: usize) -> Rect {
    let step = 19;
    Rect::new(
        card.x + 6,
        card.y + 52 + index as i32 * step,
        card.w - 12,
        step,
    )
}

fn paint_bluetooth(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Bluetooth);
    frame(pen, card);
    pen.title_bar(
        Rect::new(card.x + 2, card.y + 2, card.w - 4, 26),
        t("Bluetooth"),
    );
    paint_close_button(pen, card.x + card.w - 26, card.y + 7);
    let status = bluetooth_status_text(view.state);
    let color = if view.state.bt_error.is_some() {
        RED
    } else if view.state.bluetooth.present() {
        INK
    } else {
        MUTED
    };
    let mut width = card.w - 20;
    if let bluetooth::State::Ready(adapter) = &view.state.bluetooth {
        if adapter.more > 0 {
            let more = tf("+{} more", &[&adapter.more]);
            pen.text_right(card.x + card.w - 10, card.y + 34, &more, MUTED);
            width -= rice_text_width(&more, pen.style) as i32 + 8;
        }
    }
    let fitted = pen.fit(&status, width.max(24) as u32);
    pen.text(card.x + 10, card.y + 34, &fitted, color);
    for (index, device) in choosable_devices(view.state).enumerate() {
        let row = bt_device_rect(card, index);
        let selected = view.selected == index + 1;
        if selected {
            pen.rect(row.x, row.y, row.w, row.h, SELECT);
            pen.focus_ring(Rect::new(row.x + 1, row.y + 1, row.w - 2, row.h - 2));
        }
        let state = match (selected, device.connected) {
            (true, true) => t("Disconnect"),
            (true, false) => t("Connect"),
            (false, true) => t("Connected"),
            (false, false) => "",
        };
        let (ink, state_ink) = if selected {
            (WHITE, WHITE)
        } else {
            (INK, GREEN)
        };
        let dot = if device.connected { GREEN } else { GRAY };
        pen.rect(row.x + 5, row.y + 7, 5, 5, dot);
        let right = row.x + row.w - 6;
        pen.text_right(right, row.y + 3, state, state_ink);
        let room = row.w - 32 - rice_text_width(state, pen.style) as i32;
        let name = pen.fit(&device.name, room.max(24) as u32);
        pen.text(row.x + 16, row.y + 3, &name, ink);
    }
    let toggle = Rect::new(card.x + 8, card.y + card.h - 54, card.w - 16, 22);
    let enabled = view.rows.first().is_some_and(|row| row.enabled);
    let label = view
        .rows
        .first()
        .map_or(t("Bluetooth unavailable"), |r| r.label.as_str());
    paint_xp_button(pen, toggle, label, enabled, view.selected == 0);
    let link = Rect::new(card.x + 8, card.y + card.h - 28, card.w - 16, 22);
    pen.link(
        link.x + 2,
        link.y + 5,
        t("Bluetooth Settings"),
        view.selected + 1 == view.rows.len(),
    );
}

fn paint_notifications(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Notifications);
    frame(pen, card);
    pen.title_bar(
        Rect::new(card.x + 2, card.y + 2, card.w - 4, 26),
        t("Notifications"),
    );
    paint_close_button(pen, card.x + card.w - 26, card.y + 7);
    let width = (card.w - 20) as u32;
    let tone_color = |tone| match tone {
        Tone::Normal => INK,
        Tone::Muted => MUTED,
        Tone::Alert => RED,
    };
    let mut y = card.y + 34;
    let (headline, tone) = notifications_headline(view.state);
    for line in wrap_rice_text(&headline, width, 2, pen.style) {
        pen.text(card.x + 10, y, &line, tone_color(tone));
        y += 12;
    }
    if let Some(history) = notifications_history_line(view.state) {
        for line in wrap_rice_text(&history, width, 2, pen.style) {
            pen.text(card.x + 10, y, &line, MUTED);
            y += 12;
        }
    }
    if let Some(note) = notifications_dnd_note(view.state) {
        for line in wrap_rice_text(&note, width, 2, pen.style) {
            pen.text(card.x + 10, y, &line, MUTED);
            y += 12;
        }
    }
    let ready = view.state.notifications.ready();
    let earlier = ready.is_some_and(|ready| !ready.recent_active);
    // Fixed 96 unless a long status wrapped further down (<= 108 keeps the
    // three rows clear of the buttons at card.h - 84).
    let list_top = (y + 2).clamp(card.y + 96, card.y + 108);
    let controls = view.rows.len().saturating_sub(3);
    for (index, row) in view.rows.iter().take(controls).enumerate() {
        let row_y = list_top + index as i32 * 16;
        pen.rect(
            card.x + 12,
            row_y + 3,
            4,
            4,
            if earlier { GRAY } else { GREEN },
        );
        let label = pen.fit(&row.label, (card.w - 36) as u32);
        pen.text(
            card.x + 22,
            row_y,
            &label,
            if earlier { MUTED } else { INK },
        );
    }
    let [dnd, clear, link] = notifications_buttons(card);
    if let [dnd_row, clear_row, _] = &view.rows[controls..] {
        paint_xp_button(pen, dnd, "", dnd_row.enabled, view.selected == controls);
        let checked = matches!(dnd_row.kind, MenuKind::Action { checked: true, .. });
        pen.checkbox(dnd.x + 8, dnd.y + 4, checked, dnd_row.enabled);
        let label = pen.fit(&dnd_row.label, (dnd.w - 34) as u32);
        pen.text(
            dnd.x + 28,
            dnd.y + 7,
            &label,
            if dnd_row.enabled { INK } else { GRAY },
        );
        let clear_label = pen.fit(&clear_row.label, (clear.w - 20) as u32);
        paint_xp_button(
            pen,
            clear,
            &clear_label,
            clear_row.enabled,
            view.selected == controls + 1,
        );
    }
    pen.link(
        link.x + 2,
        link.y + 5,
        t("Notification Center"),
        view.selected + 1 == view.rows.len(),
    );
}

fn bars(pen: &mut Pen, x: i32, y: i32, filled: u8, color: u32) {
    for index in 0..4_i32 {
        let height = 4 + index * 3;
        let on = index < i32::from(filled);
        pen.rect(
            x + index * 5,
            y + 13 - height,
            3,
            height,
            if on { color } else { 0xffc9_c7ba },
        );
    }
}

fn paint_network(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Network);
    frame(pen, card);
    pen.title_bar(
        Rect::new(2, 2, W as i32 - 4, 26),
        t("Wireless Network Connection"),
    );
    paint_close_button(pen, W as i32 - 26, 7);
    // Soft Luna info strip beneath the title bar (XP Wireless Network Connection look).
    // The line wraps to a second row; only a reason longer than two lines is elided.
    pen.rect(2, 28, W as i32 - 4, NET_STRIP_H - 1, 0xffdf_eaf8);
    pen.rect(2, 28 + NET_STRIP_H - 1, W as i32 - 4, 1, 0xffb4_c9e8);
    let status_lines = wrap_rice_text(&view.network_status, W - 24, 2, pen.style);
    let first_y = if status_lines.len() < 2 { 36 } else { 30 };
    for (index, line) in status_lines.iter().enumerate() {
        pen.text(10, first_y + index as i32 * 12, line, INK);
    }

    let networks = view.rows.len().saturating_sub(2);
    let list = Rect::new(
        6,
        NET_ROW_TOP as i32,
        W as i32 - 12,
        (NET_WINDOW as u32 * NET_ROW_H) as i32,
    );
    pen.bevel(list, false);
    if let Some(prompt) = &view.state.prompt {
        paint_password(pen, list, prompt);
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
            WifiList::Ready(list) => list.get(index),
            _ => None,
        };
        let selected = index == view.selected;
        if selected {
            pen.rect(list.x + 2, top, list.w - 4, NET_ROW_H as i32, SELECT);
            pen.focus_ring(Rect::new(
                list.x + 3,
                top + 1,
                list.w - 6,
                NET_ROW_H as i32 - 2,
            ));
        } else if index > view.first {
            pen.rect(list.x + 4, top, list.w - 8, 1, 0xffea_e8dc);
        }
        let ink = if selected { WHITE } else { INK };
        if let Some(net) = net {
            // Signal glyph (bars), padlock for a protected network, then the
            // name and, on the right, the state or the security class in words.
            bars(
                pen,
                14,
                top + 4,
                signal_bars(net.signal),
                if selected { WHITE } else { GREEN },
            );
            if net.secured {
                // Padlock: shackle above a body.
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
                WHITE
            } else if net.active {
                GREEN
            } else {
                DARK
            };
            let right_width = rice_text_width(right, pen.style) as i32;
            let ssid = pen.fit(
                &net.ssid,
                (W as i32 - 12 - 56 - right_width - 20).max(24) as u32,
            );
            pen.text(56, top + 6, &ssid, if row.enabled { ink } else { GRAY });
            pen.text_right(W as i32 - 16, top + 6, right, right_color);
        }
    }
    if networks == 0 {
        paint_network_empty(pen, view, list);
    }
    if networks > NET_WINDOW {
        let track = Rect::new(list.x + list.w - 7, list.y + 2, 5, list.h - 4);
        pen.rect(track.x, track.y, track.w, track.h, 0xffd8_d5c4);
        let thumb_h = (track.h * NET_WINDOW as i32 / networks as i32).max(8);
        let travel = track.h - thumb_h;
        let steps = (networks - NET_WINDOW).max(1) as i32;
        pen.rect(
            track.x,
            track.y + travel * view.first.min(networks - NET_WINDOW) as i32 / steps,
            track.w,
            thumb_h,
            DARK,
        );
    }
    paint_network_footer(pen, view);
}

/// The list is empty: say why in the list itself (a blank white box reads as
/// a broken window), with the real state of the radio or the scan.
fn paint_network_empty(pen: &mut Pen, view: &View, list: Rect) {
    let (heading, hint) = network_empty_state(view.wifi_radio, view.state);
    let width = (list.w - 24).max(40) as u32;
    let hint_lines = wrap_rice_text(&hint, width, 4, pen.style);
    let total = 14 + 4 + hint_lines.len() as i32 * 13;
    let mut y = list.y + ((list.h - total) / 2).max(4);
    let heading = pen.fit(&heading, width);
    center_text(pen, list.x + list.w / 2, y, &heading, INK);
    y += 18;
    for line in &hint_lines {
        center_text(pen, list.x + list.w / 2, y, line, DARK);
        y += 13;
    }
}

fn paint_password(pen: &mut Pen, list: Rect, prompt: &PasswordPrompt) {
    pen.rect(list.x + 2, list.y + 2, list.w - 4, list.h - 4, WHITE);
    let ssid = pen.fit(&prompt.ssid, W - 40);
    pen.text(list.x + 8, list.y + 10, &ssid, INK);
    pen.text(list.x + 8, list.y + 26, t("Type the network key:"), INK);
    let field = Rect::new(list.x + 8, list.y + 46, list.w - 16, 22);
    pen.bevel(field, false);
    // One bullet per typed character; nothing of the secret is drawn or kept.
    let dots = prompt.len().min(((field.w - 12) / 8) as usize);
    for i in 0..dots as i32 {
        pen.rect(field.x + 6 + i * 8, field.y + 9, 5, 5, INK);
    }
    pen.rect(field.x + 6 + dots as i32 * 8, field.y + 4, 1, 14, INK);
    pen.text(
        list.x + 8,
        list.y + 78,
        t("Enter: Connect   Esc: Cancel"),
        MUTED,
    );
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
        let enabled = row.is_some_and(|row| row.enabled);
        // The row carries the honest state word (" (applying)", " (failed)"); a static caption
        // would hide a failed toggle. Fall back to the caption when the row has no label.
        let shown = row
            .map(|row| row.label.as_str())
            .filter(|text| !text.is_empty())
            .unwrap_or(label);
        paint_xp_button(
            pen,
            rect,
            shown,
            enabled,
            view.selected == networks + slot as usize,
        );
    }
}

fn paint_power(pen: &mut Pen, view: &View) {
    let card = card_rect(Kind::Power);
    frame(pen, card);
    pen.text(card.x + 10, card.y + 9, t("Power Meter"), INK);
    pen.rect(card.x + 8, card.y + 26, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + 27, card.w - 16, 1, WHITE);
    let lines = power_lines(view.state.power.as_ref());
    if let Some(detail) = view.state.power {
        // Battery glyph with a charge level taken from the real percentage.
        let (bx, by) = (card.x + 12, card.y + 38);
        pen.rect(bx, by, 36, 18, DARK);
        pen.rect(bx + 36, by + 5, 3, 8, DARK);
        pen.rect(bx + 1, by + 1, 34, 16, WHITE);
        let fill = 32 * i32::from(detail.percent.min(100)) / 100;
        let color = if detail.percent <= 15 {
            RED
        } else if detail.percent <= 30 {
            AMBER
        } else {
            GREEN
        };
        pen.rect(bx + 2, by + 2, fill, 14, color);
        pen.text(bx + 50, by + 4, &format!("{}%", detail.percent), INK);
    }
    for (index, line) in lines.iter().enumerate() {
        if view.state.power.is_some() && index == 0 {
            continue;
        }
        let fitted = pen.fit(line, card.w as u32 - 20);
        pen.text(
            card.x + 10,
            card.y + 62 + (index as i32 - 1).max(0) * 14,
            &fitted,
            INK,
        );
    }
    let bright = view.state.shown_brightness();
    let bright_rect = power_bright_rect(card);
    pen.rect(card.x + 8, card.y + 92, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + 93, card.w - 16, 1, WHITE);
    pen.text(card.x + 10, card.y + 98, t("Brightness"), INK);
    let bright_readout = if view.state.brightness_error {
        t("Change failed").to_owned()
    } else {
        bright.map_or_else(|| t("N/A").to_owned(), |level| format!("{level}%"))
    };
    let ro_w = rice_text_width(&bright_readout, pen.style) as i32;
    pen.text(
        card.x + card.w - 12 - ro_w,
        card.y + 98,
        &bright_readout,
        if view.state.brightness_error {
            RED
        } else {
            MUTED
        },
    );
    let bar_y = bright_rect.y + 9;
    let track_x0 = bright_rect.x + 6;
    let track_w = (bright_rect.w - 12).max(16);
    pen.bevel(Rect::new(track_x0, bar_y, track_w, 5), false);
    if let Some(level) = bright {
        let fill_w = (track_w - 2) * i32::from(level.min(100)) / 100;
        pen.rect(track_x0 + 1, bar_y + 1, fill_w, 3, 0xffe0_b030);
        let thumb_x = (track_x0 + fill_w - 4).clamp(track_x0, track_x0 + track_w - 8);
        let thumb = Rect::new(thumb_x, bar_y - 5, 8, 15);
        pen.bevel(thumb, true);
        if row_selected(view, ID_BRIGHT) {
            pen.focus_ring(Rect::new(
                thumb.x - 2,
                thumb.y - 2,
                thumb.w + 4,
                thumb.h + 4,
            ));
        }
    }

    // Power mode: all three are listed, what the machine lacks stays grey.
    pen.rect(card.x + 8, card.y + 140, card.w - 16, 1, SHADOW);
    pen.rect(card.x + 8, card.y + 141, card.w - 16, 1, WHITE);
    pen.text(card.x + 10, card.y + 146, t("Power mode"), INK);
    if view.state.power_mode.active().is_none() {
        let text = view.state.power_mode.text();
        let width = rice_text_width(text, pen.style) as i32;
        pen.text(card.x + card.w - 12 - width, card.y + 146, text, MUTED);
    }
    if let Some(first) = view.rows.len().checked_sub(1 + MODE_ROWS) {
        for (index, mode) in MODES.into_iter().enumerate() {
            let checked = view.state.power_mode.active() == Some(mode);
            radio_row(
                pen,
                view,
                first + index,
                mode_rect(index),
                mode.label(),
                checked,
            );
        }
    }

    let link = Rect::new(card.x + 8, card.y + card.h - 28, card.w - 16, 22);
    pen.link(
        link.x + 2,
        link.y + 5,
        t("Power Options"),
        view.selected + 1 == view.rows.len(),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slider_value_is_clamped_rounded_and_inverted() {
        let layout = volume_layout();
        assert_eq!(slider_value(f64::from(layout.track_top)), 100);
        assert_eq!(slider_value(f64::from(layout.track_bottom)), 0);
        assert_eq!(slider_value(f64::from(layout.track_top - 50)), 100);
        assert_eq!(slider_value(f64::from(layout.track_bottom + 50)), 0);
        let middle = f64::from(layout.track_top + layout.track_bottom) / 2.0;
        assert_eq!(slider_value(middle), 50);
        assert_eq!(slider_value(f64::NAN), 0);
        // Value and thumb position round-trip within one pixel.
        for value in [0_u16, 1, 33, 50, 99, 100] {
            let back = slider_value(f64::from(thumb_y(value)));
            assert!(back.abs_diff(value) <= 1, "{value} -> {back}");
        }
    }

    #[test]
    fn keyboard_and_wheel_steps_clamp_to_full_scale() {
        assert_eq!(key_value(50, SliderKey::Up), 52);
        assert_eq!(key_value(99, SliderKey::Up), 100);
        assert_eq!(key_value(1, SliderKey::Down), 0);
        assert_eq!(key_value(50, SliderKey::PageUp), 60);
        assert_eq!(key_value(5, SliderKey::PageDown), 0);
        assert_eq!(key_value(33, SliderKey::Home), 0);
        assert_eq!(key_value(33, SliderKey::End), 100);
        // Wheel up (negative discrete, like the tray icon) raises.
        assert_eq!(wheel_value(40, -1, 0.0), Some(42));
        assert_eq!(wheel_value(40, 1, 0.0), Some(38));
        assert_eq!(wheel_value(100, -1, 0.0), None);
        assert_eq!(wheel_value(0, 1, 0.0), None);
        assert_eq!(wheel_value(40, 0, 0.2), None);
    }

    #[test]
    fn terse_nmcli_lines_unescape_colons() {
        assert_eq!(
            split_terse(r"*:My\:Net:80:WPA2"),
            ["*", "My:Net", "80", "WPA2"]
        );
        assert_eq!(split_terse(r"a\\b:c"), [r"a\b", "c"]);
    }

    #[test]
    fn wifi_list_is_connected_first_then_signal_deduplicated_and_never_invented() {
        let output = " :Cafe:35:WPA2\n\
                      *:Home:60:WPA2\n\
                      :Guest:90:--\n\
                      :Cafe:70:WPA2\n\
                      :Hidden:88:WPA2\n\
                      ::50:WPA2\n\
                      garbage\n\
                      :Bad:250:WPA2\n\
                      :alpha:60:--\n";
        let nets = parse_wifi_list(output);
        let names: Vec<_> = nets.iter().map(|n| n.ssid.as_str()).collect();
        assert_eq!(names, ["Home", "Guest", "Hidden", "Cafe", "alpha"]);
        assert!(nets[0].active && nets[0].secured);
        assert!(!nets[1].secured && !nets[1].active);
        assert_eq!(nets[3].signal, 70, "strongest duplicate wins");
        assert!(parse_wifi_list("").is_empty());
    }

    #[test]
    fn ordering_is_stable_for_equal_signals_and_capped() {
        let make = |name: &str, signal| WifiNetwork {
            ssid: name.into(),
            signal,
            secured: true,
            active: false,
            known: false,
        };
        let ordered = order_networks(vec![make("b", 50), make("A", 50), make("c", 50)]);
        let names: Vec<_> = ordered.iter().map(|n| n.ssid.as_str()).collect();
        assert_eq!(names, ["A", "b", "c"]);
        let many = (0..40).map(|i| make(&format!("n{i}"), i as u8)).collect();
        assert_eq!(order_networks(many).len(), MAX_NETWORKS);
    }

    #[test]
    fn known_networks_sort_after_the_connected_one_and_before_stronger_unknown_ones() {
        let known = parse_known_profiles(
            "Home:802-11-wireless\nWired connection 1:802-11-ethernet\nCafe\\:Guest:802-11-wireless\nvpn0:vpn\n",
        );
        assert!(known.contains("Home") && known.contains("Cafe:Guest"));
        assert!(!known.contains("Wired connection 1") && !known.contains("vpn0"));
        let nets = mark_known(
            parse_wifi_list(
                " :Loud:95:WPA2\n :Home:40:WPA2\n*:Office:30:WPA2\n :Cafe\\:Guest:20:--\n",
            ),
            &known,
        );
        let order: Vec<&str> = nets.iter().map(|n| n.ssid.as_str()).collect();
        assert_eq!(order, ["Office", "Home", "Cafe:Guest", "Loud"]);
        assert!(nets[1].known && !nets[3].known);
    }

    #[test]
    fn signal_bars_cover_the_full_range() {
        assert_eq!(
            [0, 1, 24, 25, 49, 50, 74, 75, 100].map(signal_bars),
            [0, 1, 1, 2, 2, 3, 3, 4, 4]
        );
    }

    #[test]
    fn disconnect_targets_only_a_connected_wifi_device() {
        let out = "lo:loopback:unmanaged\neth0:ethernet:connected\nwlan0:wifi:connected\n";
        assert_eq!(connected_wifi_device(out).as_deref(), Some("wlan0"));
        assert_eq!(connected_wifi_device("wlan0:wifi:disconnected\n"), None);
        assert_eq!(
            connected_wifi_device("wlan0:wifi:connecting (getting IP)\n"),
            None
        );
        assert_eq!(connected_wifi_device("-x:wifi:connected\n"), None);
    }

    #[test]
    fn status_text_names_the_real_reason() {
        let mut status = SystemStatus::default();
        let card = CardState::new(Kind::Network);
        assert!(network_status_text(&status, &card).contains("No Wi-Fi adapter"));
        status.wifi = WifiRadio::Disabled;
        assert_eq!(network_status_text(&status, &card), "Wi-Fi is turned off");
        status.wifi = WifiRadio::Enabled;
        assert!(network_status_text(&status, &card).starts_with("Scanning"));
        let mut card = card;
        card.wifi = WifiList::Ready(vec![]);
        assert_eq!(
            network_status_text(&status, &card),
            "No wireless networks in range"
        );
        card.wifi = WifiList::Unavailable("NetworkManager (nmcli) is not available".into());
        assert!(network_status_text(&status, &card).contains("nmcli"));
        assert!(network_rows(&status, &card).is_empty());
    }

    #[test]
    fn connected_network_row_is_checked_and_named_for_screen_readers() {
        let net = WifiNetwork {
            ssid: "Home".into(),
            signal: 62,
            secured: true,
            active: true,
            known: true,
        };
        let row = network_row(0, &net, false);
        assert_eq!(row.id, ID_WIFI_BASE);
        assert!(row.label.contains("connected") && row.label.contains("secured"));
        assert!(matches!(row.kind, MenuKind::Action { checked: true, .. }));
        assert!(!network_row(0, &net, true).enabled);
    }

    #[test]
    fn battery_popup_only_exists_for_a_real_battery() {
        use crate::power::PowerStatus;
        assert!(!power_popup_available(&PowerStatus::NotPresent));
        assert!(power_popup_available(&PowerStatus::Unknown));
        assert!(power_popup_available(&PowerStatus::Battery {
            percent: 50,
            charging: false
        }));
    }

    #[test]
    fn power_lines_report_state_and_never_invent_a_time() {
        let detail = |state, minutes| Detail {
            percent: 40,
            state,
            minutes,
        };
        let lines = power_lines(Some(&detail(ChargeState::Discharging, Some(135))));
        assert_eq!(lines[0], "Charge: 40%");
        assert_eq!(lines[1], "State: Discharging");
        assert_eq!(lines[2], "Time left: 2 hr 15 min");
        assert_eq!(
            power_lines(Some(&detail(ChargeState::Charging, Some(45))))[2],
            "Full in: 45 min"
        );
        assert!(
            power_lines(Some(&detail(ChargeState::Discharging, None)))[2].contains("not reported")
        );
        assert!(power_lines(Some(&detail(ChargeState::Full, None)))[2].contains("not applicable"));
        assert!(power_lines(None)[0].contains("unavailable"));
        let empty_power = CardState::new(Kind::Power);
        let rows = power_rows(&empty_power);
        assert_eq!(rows.last().unwrap().id, ID_POWER_LINK);
        assert!(rows.iter().any(|row| row.id == ID_BRIGHT && !row.enabled));
        assert!(rows[..rows.len() - 1].iter().all(|row| !row.enabled));
    }

    #[test]
    fn volume_rows_are_honest_when_audio_is_unavailable_or_muted() {
        let card = CardState::new(Kind::Volume);
        let rows = volume_rows(&SystemStatus::default(), &card, "Mute".into(), false);
        assert_eq!(rows[0].id, ID_SLIDER);
        assert!(!rows[0].enabled && rows[0].label.contains("unavailable"));
        assert!(!rows[1].enabled, "Mute needs audio");
        assert!(rows[2].enabled, "the Sound page link always works");
        let status = SystemStatus {
            audio: Audio::Muted,
            muted_level: Some(37),
            ..SystemStatus::default()
        };
        let rows = volume_rows(&status, &card, "Mute".into(), true);
        assert_eq!(rows[0].label, "Volume 37%");
        assert!(matches!(
            rows[1].kind,
            MenuKind::Action { checked: true, .. }
        ));
        let mut dragged = CardState::new(Kind::Volume);
        dragged.volume_override = Some(80);
        assert_eq!(dragged.shown_volume(&status), Some(80));
    }

    #[test]
    fn hits_distinguish_slider_checkbox_link_and_outside() {
        let layout = volume_layout();
        let cx = f64::from(layout.track_x);
        assert_eq!(hit(Kind::Volume, 3, 0, 4.0, 4.0), Hit::Outside);
        assert_eq!(
            hit(Kind::Volume, 3, 0, cx, f64::from(layout.track_top)),
            Hit::Slider(100)
        );
        assert_eq!(
            hit(Kind::Volume, 3, 0, cx, f64::from(layout.track_bottom)),
            Hit::Slider(0)
        );
        // Every target leads to the row built for it, with and without devices.
        let status = SystemStatus {
            audio: Audio::Volume(40),
            ..SystemStatus::default()
        };
        let centre = |r: Rect| (f64::from(r.x + r.w / 2), f64::from(r.y + r.h / 2));
        for devices in [0, 2, 4] {
            let mut card = CardState::new(Kind::Volume);
            card.extras = true;
            card.sinks = sinks(0, devices);
            let rows = volume_rows(&status, &card, "Mute".into(), true);
            let mut targets = vec![
                (layout.mute, ID_MUTE),
                (layout.link, ID_SOUND_LINK),
                (layout.music, ID_MUSIC),
                (layout.next, ID_MUSIC_NEXT),
            ];
            targets.extend((0..devices).map(|i| (sink_rect(i), ID_SINK_BASE + i as i32)));
            for (place, id) in targets {
                let (x, y) = centre(place);
                let Hit::Row(row) = hit(Kind::Volume, rows.len(), 0, x, y) else {
                    panic!("{devices} devices: nothing at row {id}");
                };
                assert_eq!(rows[row].id, id, "{devices} devices");
            }
        }
        let mut card = CardState::new(Kind::Power);
        card.extras = true;
        card.power_mode = PowerMode::Ready {
            active: Mode::Balanced,
            offered: [true, true, false],
        };
        let rows = power_rows(&card);
        for index in 0..MODE_ROWS {
            let (x, y) = centre(mode_rect(index));
            let Hit::Row(row) = hit(Kind::Power, rows.len(), 0, x, y) else {
                panic!("no row for mode {index}");
            };
            assert_eq!(rows[row].id, ID_MODE_BASE + index as i32);
            assert_eq!(rows[row].enabled, index < 2, "only what the machine offers");
        }
        let p_card = card_rect(Kind::Power);
        let p_bright = power_bright_rect(p_card);
        assert_eq!(
            hit(
                Kind::Power,
                5,
                0,
                f64::from(p_bright.x + p_bright.w - 6),
                f64::from(p_bright.y + 10)
            ),
            Hit::Brightness(100)
        );
        assert_eq!(
            hit(
                Kind::Power,
                5,
                0,
                f64::from(p_bright.x + 6),
                f64::from(p_bright.y + 10)
            ),
            Hit::Brightness(1),
            "the brightness slider never reaches 0 %"
        );
        let (x, y) = centre(sink_rect(2));
        assert_eq!(
            hit(Kind::Volume, 7, 0, x, y),
            Hit::Inside,
            "an empty device slot is not a target"
        );
        assert_eq!(
            hit(
                Kind::Volume,
                4,
                0,
                f64::from(layout.card.x + 2),
                f64::from(layout.card.y + 3)
            ),
            Hit::Inside
        );
        assert_eq!(hit(Kind::Volume, 4, 0, f64::NAN, 5.0), Hit::Outside);
    }

    fn sinks(default: usize, n: usize) -> SinkList {
        SinkList::Ready(
            system_status::SinkBackend::Wpctl,
            (0..n)
                .map(|i| Sink {
                    target: (50 + i).to_string(),
                    label: format!("Out {i}"),
                    default: i == default,
                })
                .collect(),
        )
    }

    fn sink_rows_disabled(rows: &[MenuRow]) -> bool {
        rows.iter()
            .filter(|r| r.id >= ID_SINK_BASE)
            .all(|r| !r.enabled)
    }

    #[test]
    fn the_music_line_names_the_title_and_is_off_without_a_player() {
        let status = SystemStatus::default();
        let mut card = CardState::new(Kind::Volume);
        let row = |card: &CardState| {
            volume_rows(&status, card, "Mute".into(), true)
                .into_iter()
                .find(|row| row.id == ID_MUSIC)
        };
        assert!(row(&card).is_none(), "the other rices have their own tile");
        card.extras = true;
        let idle = row(&card).unwrap();
        assert!(!idle.enabled && idle.label == "Nothing playing");
        card.now_playing = Some(NowPlaying {
            status: Playback::Playing,
            title: "Nocturne".into(),
            artist: "House Band".into(),
        });
        let playing = row(&card).unwrap();
        assert!(playing.enabled && playing.label == "Nocturne - House Band");
        // The lines of the card never run into each other.
        let layout = volume_layout();
        assert!(sink_rect(SINK_SLOTS - 1).y + SINK_H < layout.music.y - 2);
        assert!(layout.music.y + layout.music.h < layout.mute.y - 3);
        let power = card_rect(Kind::Power);
        assert!(mode_rect(MODE_ROWS - 1).y + SINK_H <= power.y + power.h - 28);
    }

    #[test]
    fn output_rows_list_the_default_first_cap_at_four_and_name_failures() {
        let status = SystemStatus {
            audio: Audio::Volume(40),
            ..SystemStatus::default()
        };
        let mut card = CardState::new(Kind::Volume);
        assert_eq!(
            sink_status_text(&card).unwrap(),
            "Reading output devices..."
        );
        card.sinks = SinkList::Unavailable("Audio service (wpctl/pactl) not responding".into());
        assert!(sink_status_text(&card).unwrap().contains("not responding"));
        assert_eq!(volume_rows(&status, &card, "Mute".into(), true).len(), 3);
        card.sinks = sinks(0, 0);
        assert_eq!(sink_status_text(&card).unwrap(), "No output devices found");
        card.sinks = sinks(2, 6);
        let rows = volume_rows(&status, &card, "Mute".into(), true);
        assert_eq!(rows.len(), 1 + SINK_SLOTS + 2);
        assert_eq!(rows[1].id, ID_SINK_BASE);
        assert!(rows[1].label.ends_with("Out 2, default"));
        assert!(matches!(
            rows[1].kind,
            MenuKind::Action {
                checked: true,
                radio: true
            }
        ));
        assert_eq!(
            sink_for_row(&card, ID_SINK_BASE + 1).unwrap().label,
            "Out 0"
        );
        assert!(sink_for_row(&card, ID_SINK_BASE + 9).is_none());
        assert!(sink_status_text(&card).is_none());
        card.sink_pending = Some("50".into());
        assert!(sink_rows_disabled(&volume_rows(
            &status,
            &card,
            "Mute".into(),
            true
        )));
        assert!(sink_status_text(&card).unwrap().contains("Switching"));
        card.sink_pending = None;
        card.sink_error = Some("Audio service refused the change".into());
        assert!(sink_status_text(&card).unwrap().contains("refused"));
    }

    #[test]
    fn both_brightness_sliders_are_fed_and_drag_along_their_own_axis() {
        assert!(has_brightness(Kind::Volume) && has_brightness(Kind::Power));
        for kind in [Kind::Network, Kind::Bluetooth, Kind::Notifications] {
            assert!(!has_brightness(kind));
        }
        let bar = power_bright_rect(card_rect(Kind::Power));
        let (left, right) = (f64::from(bar.x + 6), f64::from(bar.x + bar.w - 6));
        let middle = (left + right) / 2.0;
        // Power Meter: left to right; the pointer's height does not matter.
        for y in [0.0, f64::from(bar.y), 500.0] {
            assert_eq!(brightness_drag_value(Kind::Power, left, y), 1);
            assert_eq!(brightness_drag_value(Kind::Power, middle, y), 50);
            assert_eq!(brightness_drag_value(Kind::Power, right + 50.0, y), 100);
        }
        // Volume card: its vertical slider, unchanged.
        assert_eq!(
            brightness_drag_value(Kind::Volume, 3.0, 90.0),
            brightness_slider_value(90.0)
        );
    }

    #[test]
    fn brightness_is_a_real_slider_row_and_never_reaches_zero() {
        let mut card = CardState::new(Kind::Power);
        card.brightness = Some(60);
        let rows = power_rows(&card);
        let bright_row = rows.iter().find(|r| r.id == ID_BRIGHT).unwrap();
        assert!(bright_row.enabled);
        assert_eq!(bright_row.label, "Brightness 60%");
        card.brightness_override = Some(80);
        assert_eq!(card.shown_brightness(), Some(80));
        assert_eq!(brightness_value(2, SliderKey::Down), 1);
        assert_eq!(brightness_value(50, SliderKey::Home), 1);
        assert_eq!(brightness_value(50, SliderKey::End), 100);
        assert_eq!(
            brightness_slider_value(f64::from(volume_layout().track_bottom)),
            1
        );
        assert_eq!(brightness_wheel_value(1, 1, 0.0), None);
    }

    #[test]
    fn bluetooth_card_states_are_honest_and_the_switch_needs_an_adapter() {
        let mut card = CardState::new(Kind::Bluetooth);
        assert_eq!(bluetooth_status_text(&card), "Reading Bluetooth adapter...");
        card.bluetooth = bluetooth::State::Unavailable("No Bluetooth adapter found".into());
        let rows = bluetooth_rows(&card);
        assert!(!rows[0].enabled, "no adapter, no switch");
        assert!(rows.last().unwrap().enabled, "settings link always works");
        assert_eq!(bluetooth_status_text(&card), "No Bluetooth adapter found");
        let adapter = |powered, names: &[&str]| {
            bluetooth::State::Ready(bluetooth::Adapter {
                path: "/org/bluez/hci0".into(),
                powered,
                devices: names
                    .iter()
                    .map(|n| bluetooth::Device {
                        path: format!("/org/bluez/hci0/dev_{n}"),
                        name: (*n).into(),
                        connected: true,
                    })
                    .collect(),
                more: 0,
                known: Vec::new(),
            })
        };
        card.bluetooth = adapter(false, &[]);
        assert_eq!(bluetooth_rows(&card)[0].label, "Turn Bluetooth on");
        assert_eq!(bluetooth_status_text(&card), "Bluetooth is turned off");
        card.bluetooth = adapter(true, &["Headset", "Mouse"]);
        let rows = bluetooth_rows(&card);
        assert_eq!(rows.len(), 4);
        assert_eq!(rows[0].label, "Turn Bluetooth off");
        assert!(rows[1].label.ends_with("connected") && rows[1].enabled);
        // Each device row is where it is painted, clear of the switch below.
        let card_box = card_rect(Kind::Bluetooth);
        for index in 0..BT_CHOICES {
            let row = bt_device_rect(card_box, index);
            assert!(row.y + row.h <= card_box.y + card_box.h - 54);
            let (x, y) = (f64::from(row.x + 20), f64::from(row.y + row.h / 2));
            let expected = if index < 2 {
                Hit::Row(index + 1)
            } else {
                Hit::Inside
            };
            assert_eq!(hit(Kind::Bluetooth, rows.len(), 0, x, y), expected);
        }
        assert_eq!(bluetooth_status_text(&card), "2 devices connected");
        card.bt_busy = true;
        assert!(!bluetooth_rows(&card)[0].enabled);
        card.bt_busy = false;
        card.bt_error = Some("Bluetooth could not be turned off".into());
        assert!(bluetooth_status_text(&card).contains("could not"));
        let c = card_rect(Kind::Bluetooth);
        let last = rows.len() - 1;
        let n = rows.len();
        assert_eq!(
            hit(
                Kind::Bluetooth,
                n,
                0,
                f64::from(c.x + c.w - 10),
                f64::from(c.y + 8)
            ),
            Hit::Close
        );
        assert_eq!(
            hit(
                Kind::Bluetooth,
                n,
                0,
                f64::from(c.x + 20),
                f64::from(c.y + c.h - 45)
            ),
            Hit::Row(0)
        );
        assert_eq!(
            hit(
                Kind::Bluetooth,
                n,
                0,
                f64::from(c.x + 20),
                f64::from(c.y + c.h - 20)
            ),
            Hit::Row(last)
        );
    }

    #[test]
    fn volume_and_bluetooth_cards_paint_inside_their_corner() {
        let status = SystemStatus {
            audio: Audio::Volume(70),
            ..SystemStatus::default()
        };
        let mut card = CardState::new(Kind::Volume);
        card.brightness = Some(40);
        card.sinks = sinks(1, 3);
        let rows = volume_rows(&status, &card, "Mute".into(), true);
        let view = View {
            state: &card,
            rows: &rows,
            selected: 3,
            first: 0,
            volume: Some(70),
            muted: false,
            network_status: String::new(),
            wifi_radio: WifiRadio::Disabled,
        };
        let canvas = render(&view);
        assert_eq!(at(&canvas, 5, 5), 0);
        let layout = volume_layout();
        let x = layout.track_x as u32;
        assert_eq!(at(&canvas, x, (thumb_y(70) + 12) as u32), 0xff5b_9bd5);
        let mut bt = CardState::new(Kind::Bluetooth);
        bt.bluetooth = bluetooth::State::Unavailable("No Bluetooth adapter found".into());
        let rows = bluetooth_rows(&bt);
        let view = View {
            state: &bt,
            rows: &rows,
            selected: 0,
            first: 0,
            volume: None,
            muted: false,
            network_status: String::new(),
            wifi_radio: WifiRadio::Disabled,
        };
        let canvas = render(&view);
        assert_eq!(at(&canvas, 5, 5), 0);
        let c = card_rect(Kind::Bluetooth);
        assert_ne!(at(&canvas, c.x as u32 + 3, c.y as u32 + 3), 0);
    }

    fn ready_notifications(
        active: usize,
        history: usize,
        dnd: Dnd,
        history_supported: bool,
    ) -> luna_notifications::State {
        let item = |name: &str| luna_notifications::Item {
            app: "make".into(),
            summary: name.into(),
        };
        luna_notifications::State::Ready(luna_notifications::Ready {
            owner_pid: 4242,
            active_count: active,
            history_count: history,
            history_supported,
            truncated: false,
            recent: (0..if active > 0 { active } else { history }
                .min(luna_notifications::RECENT_ROWS))
                .map(|n| item(&format!("job {n}")))
                .collect(),
            recent_active: active > 0,
            dnd,
        })
    }

    #[test]
    fn notifications_card_states_are_honest_and_rows_follow_the_host() {
        let mut card = CardState::new(Kind::Notifications);
        // Loading: nothing is claimed, nothing can be changed.
        assert_eq!(
            notifications_headline(&card),
            ("Reading notifications...".into(), Tone::Muted)
        );
        // Two information rows + the three controls fill the five rows the
        // tray menu exposes to assistive technology.
        assert!(luna_notifications::RECENT_ROWS + 3 <= tray::POPUP_ROWS);
        assert_eq!(
            notifications_status_lines(&card),
            ["Reading notifications..."]
        );
        let rows = notifications_rows(&card);
        assert_eq!(
            rows.iter().map(|row| row.id).collect::<Vec<_>>(),
            [ID_NOTIF_DND, ID_NOTIF_CLEAR, ID_NOTIF_CENTER]
        );
        assert!(!rows[0].enabled && !rows[1].enabled && rows[2].enabled);
        assert_eq!(rows[0].label, "Do Not Disturb unavailable");
        // No host: a named, muted reason, not an empty-looking list.
        card.notifications =
            luna_notifications::State::Unavailable("No RiceBowl notification service found");
        assert_eq!(
            notifications_headline(&card),
            ("No RiceBowl notification service found".into(), Tone::Muted)
        );
        assert!(notifications_history_line(&card).is_none());
        // A failed read is an alert, never "0 notifications".
        card.notifications = luna_notifications::State::Failed("Notifications could not be read");
        assert_eq!(notifications_headline(&card).1, Tone::Alert);
        // Ready with Do Not Disturb as Mako reports it.
        card.notifications = ready_notifications(2, 5, Dnd::On, true);
        assert_eq!(
            notifications_headline(&card),
            ("2 new notifications".into(), Tone::Normal)
        );
        assert_eq!(
            notifications_history_line(&card).as_deref(),
            Some("5 earlier notifications in history")
        );
        let rows = notifications_rows(&card);
        assert_eq!(rows.len(), 2 + 3);
        assert!(rows[..2].iter().all(|row| !row.enabled));
        let (dnd, clear, center) = (&rows[2], &rows[3], &rows[4]);
        assert!(dnd.enabled && matches!(dnd.kind, MenuKind::Action { checked: true, .. }));
        assert_eq!(clear.label, "Clear all (2)");
        assert!(clear.enabled && center.enabled);
        card.notifications = ready_notifications(1, 0, Dnd::Off, true);
        assert_eq!(notifications_headline(&card).0, "1 new notification");
        assert!(notifications_history_line(&card).is_none());
        assert!(matches!(
            notifications_rows(&card)[1].kind,
            MenuKind::Action { checked: false, .. }
        ));
        // Nothing active: Clear all has nothing to do and says so.
        card.notifications = ready_notifications(0, 3, Dnd::Off, true);
        assert_eq!(notifications_headline(&card).0, "No new notifications");
        let rows = notifications_rows(&card);
        assert_eq!(rows[rows.len() - 2].label, "Clear all");
        assert!(!rows[rows.len() - 2].enabled);
        // Do Not Disturb Mako could not report is shown as unavailable with
        // its reason, not as "off".
        for (reason, note) in [
            (
                DndReason::NoFullSession,
                "Do Not Disturb needs a full RiceBowl login",
            ),
            (
                DndReason::HostUnverified,
                "Do Not Disturb: notification service not verified",
            ),
            (DndReason::Unknown, "Do Not Disturb state could not be read"),
        ] {
            card.notifications = ready_notifications(1, 0, Dnd::Unavailable(reason), true);
            assert_eq!(notifications_dnd_note(&card).as_deref(), Some(note));
            let rows = notifications_rows(&card);
            let dnd = &rows[rows.len() - 3];
            assert!(!dnd.enabled && dnd.label == "Do Not Disturb unavailable");
        }
        // An older Mako without a history list is stated, not shown as empty.
        card.notifications = ready_notifications(1, 0, Dnd::Off, false);
        assert_eq!(
            notifications_history_line(&card).as_deref(),
            Some("History is not available in this Mako version")
        );
        // A change in flight disables every control; a failure is red.
        card.notifications = ready_notifications(1, 0, Dnd::Off, true);
        card.notif_busy = true;
        assert_eq!(notifications_headline(&card).0, "Applying...");
        let rows = notifications_rows(&card);
        assert!(rows[rows.len() - 3..rows.len() - 1]
            .iter()
            .all(|row| !row.enabled));
        card.notif_busy = false;
        card.notif_error = Some("Notifications could not be cleared");
        assert_eq!(
            notifications_headline(&card),
            ("Notifications could not be cleared".into(), Tone::Alert)
        );
    }

    #[test]
    fn notifications_card_hits_map_to_the_three_controls() {
        let card = card_rect(Kind::Notifications);
        let buttons = notifications_buttons(card);
        let centre = |r: Rect| (f64::from(r.x + r.w / 2), f64::from(r.y + r.h / 2));
        // 2 information rows + 3 controls.
        for (slot, button) in buttons.iter().enumerate() {
            let (x, y) = centre(*button);
            assert_eq!(hit(Kind::Notifications, 5, 0, x, y), Hit::Row(2 + slot));
        }
        // No information rows at all.
        let (x, y) = centre(buttons[0]);
        assert_eq!(hit(Kind::Notifications, 3, 0, x, y), Hit::Row(0));
        assert_eq!(
            hit(
                Kind::Notifications,
                3,
                0,
                f64::from(card.x + card.w - 10),
                f64::from(card.y + 10)
            ),
            Hit::Close
        );
        assert_eq!(
            hit(
                Kind::Notifications,
                3,
                0,
                f64::from(card.x + 20),
                f64::from(card.y + 60)
            ),
            Hit::Inside
        );
        assert_eq!(hit(Kind::Notifications, 3, 0, 2.0, 2.0), Hit::Outside);
    }

    #[test]
    fn notifications_card_paints_each_state_inside_its_corner() {
        use crate::ui_language::{set_test_session, Language};
        for language in [Language::English, Language::German] {
            set_test_session(language);
            let states = [
                luna_notifications::State::Loading,
                luna_notifications::State::Unavailable("No RiceBowl notification service found"),
                luna_notifications::State::Failed("Notification service sent unreadable data"),
                ready_notifications(3, 7, Dnd::On, true),
                ready_notifications(0, 2, Dnd::Unavailable(DndReason::NoFullSession), false),
            ];
            let mut painted = Vec::new();
            for state in states {
                let mut card = CardState::new(Kind::Notifications);
                card.notifications = state;
                let rows = notifications_rows(&card);
                let view = View {
                    state: &card,
                    rows: &rows,
                    selected: rows.len() - 1,
                    first: 0,
                    volume: None,
                    muted: false,
                    network_status: String::new(),
                    wifi_radio: WifiRadio::Disabled,
                };
                let canvas = render(&view);
                // Transparent outside the card, painted frame inside it.
                assert_eq!(at(&canvas, 5, 5), 0);
                let c = card_rect(Kind::Notifications);
                assert_ne!(at(&canvas, c.x as u32 + 3, c.y as u32 + 3), 0);
                painted.push(canvas);
            }
            // Every state is visibly distinct from the others.
            for (a, left) in painted.iter().enumerate() {
                for right in &painted[a + 1..] {
                    assert_ne!(left, right);
                }
            }
        }
        set_test_session(Language::English);
    }

    /// Every fixed line of the notification card fits whole (no ellipsis, no
    /// overflow) in English and German, with the real Luna face.
    #[test]
    fn notifications_card_texts_fit_whole_in_english_and_german() {
        use crate::ui_language::{set_test_session, Language};
        let mut style = luna();
        style.native_art = Some(
            crate::style_art::load(style.artwork.as_ref().unwrap(), style.font_scale).unwrap(),
        );
        let card = card_rect(Kind::Notifications);
        let text_width = (card.w - 20) as u32;
        let button_width = (card.w - 16 - 34) as u32;
        let mut lines: Vec<(String, u32, usize)> = Vec::new();
        for language in [Language::English, Language::German] {
            set_test_session(language);
            let mut cards = Vec::new();
            for state in [
                luna_notifications::State::Loading,
                luna_notifications::State::Unavailable("No RiceBowl notification service found"),
                luna_notifications::State::Unavailable("Notification service is not reachable"),
                luna_notifications::State::Unavailable("RiceBowl command not found"),
                luna_notifications::State::Failed("Notification service sent unreadable data"),
                luna_notifications::State::Failed("Notification service restarted; open again"),
                luna_notifications::State::Failed("Notifications could not be read"),
                ready_notifications(12, 30, Dnd::On, true),
                ready_notifications(0, 0, Dnd::Unavailable(DndReason::HostUnverified), false),
                ready_notifications(1, 1, Dnd::Unavailable(DndReason::NoFullSession), true),
                ready_notifications(1, 1, Dnd::Unavailable(DndReason::Unknown), true),
                ready_notifications(1, 1, Dnd::Unavailable(DndReason::NeedsJq), true),
            ] {
                let mut c = CardState::new(Kind::Notifications);
                c.notifications = state;
                cards.push(c);
            }
            for error in [
                "Do Not Disturb changed meanwhile; check again",
                "The change was not confirmed; check again",
                "Do Not Disturb could not be changed",
                "Notifications could not be cleared",
            ] {
                let mut c = CardState::new(Kind::Notifications);
                c.notifications = ready_notifications(2, 2, Dnd::Off, true);
                c.notif_error = Some(error);
                cards.push(c);
            }
            for c in &cards {
                lines.push((notifications_headline(c).0, text_width, 2));
                lines.extend(notifications_history_line(c).map(|l| (l, text_width, 2)));
                lines.extend(notifications_dnd_note(c).map(|l| (l, text_width, 2)));
                for row in notifications_rows(c).iter().rev().take(3) {
                    lines.push((row.label.clone(), button_width, 1));
                }
            }
            for (text, width, max_lines) in &lines {
                let wrapped = wrap_rice_text(text, *width, *max_lines, &style);
                assert!(
                    !wrapped.is_empty() && wrapped.iter().all(|line| !line.ends_with('…')),
                    "{language:?}: {text:?} was elided: {wrapped:?}"
                );
                assert!(
                    wrapped
                        .iter()
                        .all(|line| rice_text_width(line, &style) <= *width),
                    "{language:?}: {text:?} overflows: {wrapped:?}"
                );
            }
            lines.clear();
        }
        set_test_session(Language::English);
    }

    #[test]
    fn network_hits_follow_the_scroll_window_and_footer_buttons() {
        // 8 networks + 2 footer rows, scrolled by 2.
        let y = |row: u32| f64::from(NET_ROW_TOP + row * NET_ROW_H + 4);
        assert_eq!(hit(Kind::Network, 10, 2, 40.0, y(0)), Hit::Row(2));
        assert_eq!(hit(Kind::Network, 10, 2, 40.0, y(4)), Hit::Row(6));
        assert_eq!(hit(Kind::Network, 10, 0, 40.0, 180.0), Hit::Row(8));
        assert_eq!(hit(Kind::Network, 10, 0, 40.0, 206.0), Hit::Row(9));
        assert_eq!(hit(Kind::Network, 10, 0, 270.0, 8.0), Hit::Close);
        // Empty list: the rows area has no phantom row.
        assert_eq!(hit(Kind::Network, 2, 0, 40.0, y(0)), Hit::Inside);
        assert_eq!(hit(Kind::Network, 2, 0, 40.0, 180.0), Hit::Row(0));
    }

    #[test]
    fn power_link_hit_and_scroll_window_math() {
        let card = card_rect(Kind::Power);
        assert_eq!(
            hit(
                Kind::Power,
                4,
                0,
                f64::from(card.x + 20),
                f64::from(card.y + card.h - 15)
            ),
            Hit::Row(3)
        );
        assert_eq!(hit(Kind::Power, 4, 0, 2.0, 2.0), Hit::Outside);
        assert_eq!(fix_first(0, 7, 8, NET_WINDOW), 3);
        assert_eq!(fix_first(3, 1, 8, NET_WINDOW), 1);
        assert_eq!(
            fix_first(3, 9, 8, NET_WINDOW),
            3,
            "footer selection keeps the window"
        );
        assert_eq!(scroll_first(0, 1, 3, NET_WINDOW), 0);
        assert_eq!(scroll_first(2, -5, 9, NET_WINDOW), 0);
        assert_eq!(scroll_first(0, 99, 9, NET_WINDOW), 4);
    }

    fn luna() -> PanelStyle {
        crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap()
    }

    fn render(view: &View) -> Vec<u8> {
        let mut canvas = vec![0_u8; (W * H * 4) as usize];
        paint(&mut canvas, &luna(), view);
        if let Some(dir) = std::env::var_os("RICEBOWL_DUMP_POPUPS") {
            let name = format!("{:?}-{}.ppm", view.state.kind, view.volume.unwrap_or(0));
            let mut ppm = format!("P6\n{W} {H}\n255\n").into_bytes();
            for px in canvas.chunks_exact(4) {
                ppm.extend_from_slice(&[px[2], px[1], px[0]]);
            }
            std::fs::write(std::path::Path::new(&dir).join(name), ppm).unwrap();
        }
        canvas
    }

    fn at(canvas: &[u8], x: u32, y: u32) -> u32 {
        let i = ((y * W + x) * 4) as usize;
        u32::from_le_bytes(canvas[i..i + 4].try_into().unwrap())
    }

    #[test]
    fn populated_cards_paint_real_values_and_stay_in_their_corner() {
        let status = SystemStatus {
            audio: Audio::Volume(70),
            wifi: WifiRadio::Enabled,
            ..SystemStatus::default()
        };
        let mut volume = CardState::new(Kind::Volume);
        let rows = volume_rows(&status, &volume, "Mute".into(), true);
        let view = View {
            state: &volume,
            rows: &rows,
            selected: 0,
            first: 0,
            volume: Some(70),
            muted: false,
            network_status: String::new(),
            wifi_radio: WifiRadio::Enabled,
        };
        let canvas = render(&view);
        assert_eq!(at(&canvas, 5, 5), 0, "outside the card stays transparent");
        let layout = volume_layout();
        // The blue fill of the groove stops at the thumb for 70 %.
        let x = layout.track_x as u32;
        assert_eq!(at(&canvas, x, (thumb_y(70) + 20) as u32), 0xff5b_9bd5);
        assert_ne!(at(&canvas, x, (thumb_y(70) - 20) as u32), 0xff5b_9bd5);
        volume.volume_override = Some(10);

        let mut card = CardState::new(Kind::Network);
        card.wifi = WifiList::Ready(parse_wifi_list(
            "*:Home:80:WPA2\n:Cafe:55:--\n:Library:20:WPA2\n:A:10:WPA2\n:B:9:WPA2\n:C:8:WPA2\n",
        ));
        let mut rows = network_rows(&status, &card);
        rows.push(action(ID_NET_TOGGLE, "Turn Wi-Fi off".into(), true, true));
        rows.push(action(
            ID_NET_LINK,
            "Network Connections...".into(),
            true,
            false,
        ));
        let view = View {
            state: &card,
            rows: &rows,
            selected: 1,
            first: 0,
            volume: None,
            muted: false,
            network_status: network_status_text(&status, &card),
            wifi_radio: WifiRadio::Enabled,
        };
        let canvas = render(&view);
        // Selected row 1 is highlighted, row 0 (connected) shows green bars.
        assert_eq!(at(&canvas, 100, NET_ROW_TOP + NET_ROW_H + 2), SELECT);
        assert_eq!(at(&canvas, 14 + 15, NET_ROW_TOP + 5 + 4), GREEN);

        let mut card = CardState::new(Kind::Power);
        card.power = Some(Detail {
            percent: 50,
            state: ChargeState::Discharging,
            minutes: Some(95),
        });
        card.brightness = Some(50);
        let rows = power_rows(&card);
        let view = View {
            state: &card,
            rows: &rows,
            selected: 3,
            first: 0,
            volume: None,
            muted: false,
            network_status: String::new(),
            wifi_radio: WifiRadio::Disabled,
        };
        let canvas = render(&view);
        let power = card_rect(Kind::Power);
        assert_eq!(at(&canvas, 5, 5), 0);
        assert_eq!(at(&canvas, power.x as u32 + 14, power.y as u32 + 45), GREEN);
        let pb = power_bright_rect(power);
        assert_eq!(at(&canvas, pb.x as u32 + 20, pb.y as u32 + 11), 0xffe0_b030);
    }

    /// Every fixed line the Luna cards can show fits its box whole, in both
    /// languages: the status strip wraps to two lines and nothing is elided
    /// into an ellipsis (a cut-off "unavailable" reason was the P11 defect).
    #[test]
    fn card_texts_fit_whole_in_english_and_german() {
        use crate::ui_language::{set_test_session, Language};
        let mut style = luna();
        style.native_art = Some(
            crate::style_art::load(style.artwork.as_ref().unwrap(), style.font_scale).unwrap(),
        );
        assert!(
            style
                .native_art
                .as_ref()
                .is_some_and(|art| art.font.is_some()),
            "the widths below are only meaningful with the Luna face"
        );
        let whole = |text: &str, width: u32, lines: usize, what: &str| {
            let wrapped = wrap_rice_text(text, width, lines, &style);
            assert!(
                !wrapped.is_empty() && wrapped.iter().all(|line| !line.ends_with('…')),
                "{what}: {text:?} was elided: {wrapped:?}"
            );
            assert!(
                wrapped
                    .iter()
                    .all(|line| rice_text_width(line, &style) <= width),
                "{what}: {text:?} overflows: {wrapped:?}"
            );
        };
        for language in [Language::English, Language::German] {
            set_test_session(language);
            let strip = W - 24;
            let mut card = CardState::new(Kind::Network);
            let mut states = Vec::new();
            for radio in [
                WifiRadio::Unavailable,
                WifiRadio::Disabled,
                WifiRadio::Enabled,
            ] {
                let status = SystemStatus {
                    wifi: radio,
                    ..SystemStatus::default()
                };
                for list in [
                    WifiList::Loading,
                    WifiList::Ready(Vec::new()),
                    WifiList::Ready(vec![net("A", true, false)]),
                    WifiList::Ready(vec![net("A", true, false), net("B", false, false)]),
                ] {
                    card.wifi = list;
                    states.push((status.clone(), card.wifi.clone()));
                    whole(&network_status_text(&status, &card), strip, 2, "strip");
                    let (heading, hint) = network_empty_state(radio, &card);
                    whole(&heading, strip, 1, "empty heading");
                    whole(&hint, strip, 4, "empty hint");
                }
            }
            for text in [
                t("Connecting to {}..."),
                t("Disconnecting from {}..."),
                t("{} requires a network key"),
            ] {
                whole(&text.replace("{}", "Heimnetz-5G"), strip, 2, "busy strip");
            }
            for text in [
                t("Connected"),
                t("Connect"),
                t("Disconnect"),
                t("Secured"),
                t("Open network"),
            ] {
                whole(text, 100, 1, "row state");
            }
            for text in [
                t("Turn Wi-Fi off"),
                t("Turn Wi-Fi on"),
                t("Network Connections..."),
            ] {
                whole(
                    &format!("{text} ({})", t("unavailable")),
                    W - 36,
                    1,
                    "footer",
                );
                whole(&format!("{text} ({})", t("applying")), W - 36, 1, "footer");
            }
            // Volume, Bluetooth and power cards (232 px wide, 10 px margins).
            let card_width = 232 - 20;
            for text in [
                t("Audio service"),
                t("unavailable"),
                t("Output device"),
                t("Mute"),
                t("Switching output device..."),
                t("Reading output devices..."),
                t("No output devices found"),
                t("Bluetooth is turned off"),
                t("No devices connected"),
                t("Reading Bluetooth adapter..."),
                t("Changing Bluetooth state..."),
            ] {
                whole(text, card_width, 1, "card line");
            }
            whole(t("Sound settings"), card_width - 90, 1, "sound link");
            assert!(!states.is_empty());
        }
        set_test_session(Language::English);
    }

    #[test]
    fn empty_wifi_list_names_the_real_state() {
        let mut card = CardState::new(Kind::Network);
        let (heading, hint) = network_empty_state(WifiRadio::Unavailable, &card);
        assert_eq!(heading, "No networks to show");
        assert!(hint.contains("NetworkManager"), "{hint}");
        let (_, hint) = network_empty_state(WifiRadio::Disabled, &card);
        assert!(hint.contains("turn Wi-Fi on"), "{hint}");
        let (heading, _) = network_empty_state(WifiRadio::Enabled, &card);
        assert_eq!(
            heading, "Scanning...",
            "a scan in progress is not 'nothing'"
        );
        card.wifi = WifiList::Ready(Vec::new());
        let (heading, hint) = network_empty_state(WifiRadio::Enabled, &card);
        assert_eq!(heading, "No networks to show");
        assert!(hint.contains("nearby"), "{hint}");
        card.wifi = WifiList::Unavailable("nmcli failed".into());
        let (_, hint) = network_empty_state(WifiRadio::Enabled, &card);
        assert!(hint.contains("did not finish"), "{hint}");
    }

    #[test]
    fn empty_and_populated_wifi_lists_paint_text_and_state_words() {
        let ink_in = |canvas: &[u8], x0: u32, x1: u32, y0: u32, y1: u32| {
            (y0..y1)
                .flat_map(|y| (x0..x1).map(move |x| (x, y)))
                .filter(|&(x, y)| matches!(at(canvas, x, y), 0xff00_0000 | DARK_PX))
                .count()
        };
        const DARK_PX: u32 = DARK;
        let status = SystemStatus {
            wifi: WifiRadio::Unavailable,
            ..SystemStatus::default()
        };
        let card = CardState::new(Kind::Network);
        let rows = vec![
            action(
                ID_NET_TOGGLE,
                "Turn Wi-Fi on (unavailable)".into(),
                false,
                false,
            ),
            action(ID_NET_LINK, "Network Connections...".into(), true, false),
        ];
        let view = View {
            state: &card,
            rows: &rows,
            selected: 1,
            first: 0,
            volume: None,
            muted: false,
            network_status: network_status_text(&status, &card),
            wifi_radio: WifiRadio::Unavailable,
        };
        let canvas = render(&view);
        let list = NET_ROW_TOP + 2;
        assert!(
            ink_in(
                &canvas,
                20,
                W - 20,
                list,
                list + NET_WINDOW as u32 * NET_ROW_H - 4
            ) > 150,
            "an empty list explains itself instead of showing a blank box"
        );
        // The status strip keeps clear of its separator line (y 55) and of the list.
        assert_eq!(at(&canvas, 100, 55), 0xffb4_c9e8);
        let below_text = (10..W - 10)
            .filter(|&x| at(&canvas, x, 54) == INK || at(&canvas, x, 54) == DARK)
            .count();
        assert_eq!(below_text, 0, "strip text reaches the separator");
    }

    // ---- P0-7: password join, layer, states ------------------------------

    fn net(ssid: &str, secured: bool, active: bool) -> WifiNetwork {
        WifiNetwork {
            ssid: ssid.into(),
            signal: 60,
            secured,
            active,
            known: false,
        }
    }

    #[test]
    fn tray_popups_of_luna_are_above_mako_balloons_others_unchanged() {
        // Mako balloons are `top`; the Luna cards must be strictly higher.
        let luna_style = luna();
        let classic_style = crate::recipe::load("classic").unwrap();
        assert_eq!(tray_popup_layer(&luna_style), Layer::Overlay);
        assert_eq!(TRAY_POPUP_LAYER, Layer::Overlay);
        assert_eq!(tray_popup_layer(&classic_style), Layer::Top);
    }

    #[test]
    fn secured_networks_without_a_profile_ask_for_the_key_first() {
        assert_eq!(
            connect_plan(&net("a", true, false), false),
            ConnectPlan::AskPassword
        );
        assert_eq!(
            connect_plan(&net("a", true, false), true),
            ConnectPlan::Direct
        );
        assert_eq!(
            connect_plan(&net("a", false, false), false),
            ConnectPlan::Direct
        );
        assert_eq!(
            connect_plan(&net("a", true, true), false),
            ConnectPlan::Disconnect
        );
        let listing = "Home\\:2G:802-11-wireless\nWired:802-3-ethernet\n";
        assert!(has_saved_profile(listing, "Home:2G"));
        assert!(!has_saved_profile(listing, "Wired"));
        assert!(!has_saved_profile(listing, "Other"));
    }

    #[test]
    fn password_field_masks_bounds_and_never_debug_prints_the_secret() {
        let mut prompt = PasswordPrompt::new("Cafe");
        assert_eq!(prompt.key(PromptKey::Enter), PromptEffect::None);
        assert_eq!(
            prompt.key(PromptKey::Text("hunter2\n\t")),
            PromptEffect::Edited
        );
        assert_eq!(prompt.len(), 7, "control characters are dropped");
        assert_eq!(prompt.key(PromptKey::Backspace), PromptEffect::Edited);
        let shown = format!("{prompt:?}");
        assert!(!shown.contains("hunter"), "{shown}");
        assert_eq!(
            prompt.key(PromptKey::Text(&"x".repeat(200))),
            PromptEffect::Edited
        );
        assert_eq!(prompt.len(), MAX_PASSWORD_CHARS);
        assert_eq!(prompt.key(PromptKey::Enter), PromptEffect::Submit);
        let secret = prompt.take_secret();
        assert!(secret.starts_with("hunter"));
        assert!(prompt.is_empty());
        assert_eq!(prompt.key(PromptKey::Escape), PromptEffect::Cancel);
    }

    #[test]
    fn secret_never_appears_in_argv_and_reaches_the_child_on_stdin_only() {
        const SECRET: &str = "S3cr3t-Passw0rd!";
        let args = secured_connect_args("Cafe");
        assert!(args.iter().all(|arg| !arg.contains(SECRET)));
        assert!(args.iter().any(|arg| arg == "--ask"));
        assert!(!args.iter().any(|arg| arg == "password"));

        // A real child process that records what it was given, so the claim
        // is checked against the OS, not against our own argv builder.
        let dir = std::env::temp_dir().join(format!("ricebowl-fake-nmcli-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let script = dir.join("nmcli");
        std::fs::write(
            &script,
            "#!/bin/sh\nprintf '%s\\n' \"$@\" > \"$0.argv\"\nenv > \"$0.env\"\nIFS= read -r line\nprintf '%s' \"$line\" > \"$0.stdin\"\n[ \"$line\" = \"S3cr3t-Passw0rd!\" ]\n",
        )
        .unwrap();
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(&script, std::fs::Permissions::from_mode(0o700)).unwrap();
        let program = script.to_str().unwrap();

        assert_eq!(connect_secured_with(program, "Cafe", SECRET), Ok(()));
        let argv = std::fs::read_to_string(dir.join("nmcli.argv")).unwrap();
        let env = std::fs::read_to_string(dir.join("nmcli.env")).unwrap();
        let stdin = std::fs::read_to_string(dir.join("nmcli.stdin")).unwrap();
        assert!(!argv.contains(SECRET), "secret leaked into argv: {argv}");
        assert!(!env.contains(SECRET), "secret leaked into environment");
        assert_eq!(stdin, SECRET);

        // Wrong password: the child exits non-zero and the popup says so,
        // without echoing the key.
        let err = connect_secured_with(program, "Cafe", "wrong-one").unwrap_err();
        assert!(err.contains("check the password"), "{err}");
        assert!(!err.contains("wrong-one"));
        // An option-looking SSID is refused before any process starts.
        assert!(connect_secured_with(program, "-x", SECRET).is_err());
        // A missing nmcli is reported as unavailable, not as a wrong password.
        let missing = connect_secured_with("/nonexistent/nmcli", "Cafe", SECRET).unwrap_err();
        assert!(!missing.contains("password"), "{missing}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn network_card_reports_the_key_prompt() {
        let mut card = CardState::new(Kind::Network);
        card.prompt = Some(PasswordPrompt::new("Cafe"));
        let status = SystemStatus {
            wifi: WifiRadio::Enabled,
            ..SystemStatus::default()
        };
        assert_eq!(
            network_status_text(&status, &card),
            "Cafe requires a network key"
        );
    }
    /// Accessibility (keyboard): every card is a keyboard-complete surface.
    /// Opening a card as the local menu the keyboard drives, Down/Up (the same
    /// `MenuPopup::select` the Tab/arrow keys call) must visit exactly the
    /// enabled rows, in order, in both directions, and every card keeps at
    /// least one enabled row (so none is a dead end for a keyboard user).
    #[test]
    fn every_enabled_row_of_every_tray_card_is_keyboard_reachable() {
        let status = SystemStatus {
            audio: Audio::Volume(40),
            wifi: WifiRadio::Enabled,
            ..SystemStatus::default()
        };
        let mut volume = CardState::new(Kind::Volume);
        volume.sinks = sinks(1, 3);
        volume.brightness = Some(60);
        let mut network = CardState::new(Kind::Network);
        network.wifi = WifiList::Ready(vec![
            net("Cafe", true, false),
            net("Home", false, true),
            net("Office", true, false),
        ]);
        let mut bluetooth_card = CardState::new(Kind::Bluetooth);
        bluetooth_card.bluetooth = bluetooth::State::Ready(bluetooth::Adapter {
            path: "/org/bluez/hci0".into(),
            powered: true,
            devices: vec![bluetooth::Device {
                path: "/org/bluez/hci0/dev_AA".into(),
                name: "Headset".into(),
                connected: true,
            }],
            more: 0,
            known: Vec::new(),
        });
        let mut power = CardState::new(Kind::Power);
        power.brightness = Some(60);
        let unavailable = CardState::new(Kind::Bluetooth);
        let cards = [
            ("volume", volume_rows(&status, &volume, "Mute".into(), true)),
            ("network", network_rows(&status, &network)),
            ("bluetooth", bluetooth_rows(&bluetooth_card)),
            ("power", power_rows(&power)),
            // Honest unavailable states still leave a reachable way out/forward.
            ("bluetooth unavailable", bluetooth_rows(&unavailable)),
            (
                "volume unavailable",
                volume_rows(
                    &SystemStatus::default(),
                    &CardState::new(Kind::Volume),
                    "Mute".into(),
                    false,
                ),
            ),
        ];
        for (name, rows) in cards {
            let expected: Vec<usize> = rows
                .iter()
                .enumerate()
                .filter(|(_, row)| row.selectable())
                .map(|(index, _)| index)
                .collect();
            assert!(!expected.is_empty(), "{name}: no keyboard-selectable row");
            let mut popup = crate::tray::MenuPopup::default();
            assert!(popup.open_local(name, rows.clone()), "{name}");
            let mut forward = vec![popup.selected];
            for _ in 0..rows.len() {
                let before = popup.selected;
                popup.select(1);
                if popup.selected != before {
                    forward.push(popup.selected);
                }
            }
            assert_eq!(
                forward, expected,
                "{name}: Down visits the enabled rows in order"
            );
            let mut backward = vec![popup.selected];
            for _ in 0..rows.len() {
                let before = popup.selected;
                popup.select(-1);
                if popup.selected != before {
                    backward.push(popup.selected);
                }
            }
            backward.reverse();
            assert_eq!(backward, expected, "{name}: Up visits the same rows");
            for index in &expected {
                assert!(
                    rows[*index].enabled,
                    "{name}: row {index} is selectable but disabled"
                );
            }
        }
    }
}
