//! Live data behind the desktop media and weather widgets.
//!
//! Lightness: nothing here runs while no such widget is visible. The media
//! widget reads `playerctl` on a worker thread (5 s while a player is active,
//! slower when nothing plays) and right after one of its buttons; there is no
//! D-Bus listener in the shell to subscribe to. The weather widget never
//! touches the network: it reads the cache written by
//! `ricebowl de weather-refresh` (Open-Meteo) and asks for a new fetch at
//! most every 30 minutes.

use crate::media_keys::{NowPlaying, Probe};
use std::path::PathBuf;
use std::time::{Duration, Instant};

pub const WEATHER_REFRESH: Duration = Duration::from_secs(30 * 60);
/// Older than this the shown value is marked offline with its age.
pub const WEATHER_STALE_SECS: u64 = 2 * 3600;
pub const STORAGE_REFRESH: Duration = Duration::from_secs(30);
pub const NET_SPEED_INTERVAL: Duration = Duration::from_secs(2);
pub const UPDATES_REFRESH: Duration = Duration::from_secs(5 * 60);
pub const NET_HISTORY_LEN: usize = 16;
pub const FOCUS_SECS: u32 = 25 * 60;
pub const BREAK_SECS: u32 = 5 * 60;
const MAX_FILE: usize = 16 * 1024;
const MAX_NOTE_FILE: usize = 4 * 1024;

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum MediaState {
    /// Not read yet.
    Unknown,
    /// `playerctl` is not installed.
    Missing,
    /// No player, or stopped.
    Idle,
    Active(NowPlaying),
}

impl From<Probe> for MediaState {
    fn from(probe: Probe) -> Self {
        match probe {
            Probe::ToolMissing => Self::Missing,
            Probe::Idle => Self::Idle,
            Probe::Active(now) => Self::Active(now),
        }
    }
}

impl MediaState {
    pub fn poll_interval(&self) -> Duration {
        match self {
            Self::Active(_) => Duration::from_secs(5),
            Self::Idle => Duration::from_secs(15),
            Self::Unknown | Self::Missing => Duration::from_secs(60),
        }
    }

    /// The buttons only act while a player is there to receive them.
    pub fn actionable(&self) -> bool {
        matches!(self, Self::Active(_))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Glyph {
    Sun,
    PartlyCloudy,
    Cloud,
    Fog,
    Rain,
    Snow,
    Thunder,
}

/// WMO weather interpretation code (as returned by Open-Meteo) to a glyph.
pub fn glyph_for_code(code: u8) -> Glyph {
    match code {
        0 => Glyph::Sun,
        1 | 2 => Glyph::PartlyCloudy,
        45 | 48 => Glyph::Fog,
        51..=67 | 80..=82 => Glyph::Rain,
        71..=77 | 85 | 86 => Glyph::Snow,
        95..=99 => Glyph::Thunder,
        _ => Glyph::Cloud,
    }
}

impl Glyph {
    pub fn name(self) -> &'static str {
        match self {
            Self::Sun => "Clear",
            Self::PartlyCloudy => "Partly cloudy",
            Self::Cloud => "Cloudy",
            Self::Fog => "Fog",
            Self::Rain => "Rain",
            Self::Snow => "Snow",
            Self::Thunder => "Thunderstorm",
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct Reading {
    pub name: String,
    pub temp: f32,
    pub fahrenheit: bool,
    pub code: u8,
    /// Unix seconds when the cache was written.
    pub fetched: u64,
}

#[derive(Debug, Clone, PartialEq)]
pub enum WeatherView {
    /// No place chosen in Settings.
    Unconfigured,
    /// A place is set and the first fetch has not finished.
    Loading,
    /// A place is set, there is no value and the last fetch failed.
    Unavailable,
    Fresh(Reading),
    /// The cached value is older than [`WEATHER_STALE_SECS`].
    Offline {
        reading: Reading,
        age_secs: u64,
    },
}

/// A validated place from `weather.json`: anything else counts as unset.
pub fn config_is_set(text: &str) -> bool {
    let Ok(value) = serde_json::from_str::<serde_json::Value>(text) else {
        return false;
    };
    let number = |key: &str, limit: f64| {
        value
            .get(key)
            .and_then(serde_json::Value::as_f64)
            .is_some_and(|n| n.abs() <= limit)
    };
    value.get("version").and_then(serde_json::Value::as_u64) == Some(1)
        && value
            .get("name")
            .and_then(serde_json::Value::as_str)
            .is_some_and(|name| !name.trim().is_empty())
        && number("lat", 90.0)
        && number("lon", 180.0)
}

pub fn parse_cache(text: &str) -> Option<Reading> {
    let value: serde_json::Value = serde_json::from_str(text).ok()?;
    if value.get("version")?.as_u64()? != 1 {
        return None;
    }
    let temp = value.get("temp")?.as_f64()?;
    let code = u8::try_from(value.get("code")?.as_u64()?)
        .ok()
        .filter(|c| *c <= 99)?;
    if !temp.is_finite() || !(-90.0..=150.0).contains(&temp) {
        return None;
    }
    let name: String = value
        .get("name")?
        .as_str()?
        .chars()
        .filter(|c| !c.is_control())
        .take(60)
        .collect();
    Some(Reading {
        name,
        temp: temp as f32,
        fahrenheit: value.get("unit").and_then(serde_json::Value::as_str) == Some("fahrenheit"),
        code,
        fetched: value.get("fetched")?.as_u64()?,
    })
}

/// Decide what the widget shows from the files' content and the clock.
pub fn weather_view(
    configured: bool,
    cache: Option<Reading>,
    now_unix: u64,
    fetch_failed: bool,
) -> WeatherView {
    if !configured {
        return WeatherView::Unconfigured;
    }
    match cache {
        None if fetch_failed => WeatherView::Unavailable,
        None => WeatherView::Loading,
        Some(reading) => {
            let age_secs = now_unix.saturating_sub(reading.fetched);
            if age_secs > WEATHER_STALE_SECS {
                WeatherView::Offline { reading, age_secs }
            } else {
                WeatherView::Fresh(reading)
            }
        }
    }
}

/// A configured place whose value is missing or at least 30 minutes old.
pub fn needs_fetch(view: &WeatherView) -> bool {
    match view {
        WeatherView::Unconfigured => false,
        WeatherView::Loading | WeatherView::Unavailable => true,
        WeatherView::Offline { .. } => true,
        WeatherView::Fresh(reading) => {
            now_unix().saturating_sub(reading.fetched) >= WEATHER_REFRESH.as_secs()
        }
    }
}

pub fn now_unix() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map_or(0, |d| d.as_secs())
}

/// `("{} min ago", 45)` style: the msgid and its number.
pub fn age_parts(secs: u64) -> (&'static str, u64) {
    match secs {
        0..=3_599 => ("{} min ago", (secs / 60).max(1)),
        3_600..=172_799 => ("{} h ago", secs / 3600),
        _ => ("{} d ago", secs / 86_400),
    }
}

fn dir(var: &str, fallback: &str) -> Option<PathBuf> {
    std::env::var_os(var)
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(fallback)))
}

fn read_small(path: &std::path::Path) -> Option<String> {
    let meta = std::fs::symlink_metadata(path).ok()?;
    if !meta.is_file() || meta.len() as usize > MAX_FILE {
        return None;
    }
    std::fs::read_to_string(path).ok()
}

pub fn load_weather(fetch_failed: bool) -> WeatherView {
    let configured = dir("XDG_CONFIG_HOME", ".config")
        .and_then(|d| read_small(&d.join("ricebowl").join("weather.json")))
        .is_some_and(|text| config_is_set(&text));
    let cache = dir("XDG_CACHE_HOME", ".cache")
        .and_then(|d| read_small(&d.join("ricebowl").join("weather.json")))
        .and_then(|text| parse_cache(&text));
    weather_view(configured, cache, now_unix(), fetch_failed)
}

// ---------------------------------------------------------------------------
// Storage (`statvfs`)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq)]
pub struct StorageInfo {
    pub used_gb: f32,
    pub total_gb: f32,
    pub free_gb: f32,
    pub percent: u8,
    /// Free space on a separate, writable root file system (shown as a
    /// secondary line). `None` when root and home share one file system or
    /// root is read-only (immutable systems such as SteamOS or Silverblue).
    pub root_free_gb: Option<f32>,
}

pub fn compute_storage(blocks: u64, bfree: u64, bavail: u64, frsize: u64) -> Option<(f32, f32, f32, u8)> {
    if blocks == 0 || frsize == 0 {
        return None;
    }
    let gib = (1024.0_f64 * 1024.0 * 1024.0) as f64;
    let total_bytes = (blocks as f64) * (frsize as f64);
    let free_bytes = (bavail as f64) * (frsize as f64);
    let used_blocks = blocks.saturating_sub(bfree);
    let denom = used_blocks.saturating_add(bavail).max(1);
    let percent = ((used_blocks as f64 * 100.0) / denom as f64).round().clamp(0.0, 100.0) as u8;
    let used_gb = ((used_blocks as f64) * (frsize as f64) / gib) as f32;
    Some((used_gb, (total_bytes / gib) as f32, (free_bytes / gib) as f32, percent))
}

/// The parts of a `statvfs` result the storage widget needs.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct FsSample {
    pub blocks: u64,
    pub bfree: u64,
    pub bavail: u64,
    pub frsize: u64,
    pub fsid: u64,
    pub read_only: bool,
}

fn statvfs_path(path: &std::ffi::CStr) -> Option<FsSample> {
    let mut fs = unsafe { std::mem::zeroed::<libc::statvfs>() };
    if unsafe { libc::statvfs(path.as_ptr(), &mut fs) } != 0 || fs.f_blocks == 0 {
        return None;
    }
    Some(FsSample {
        blocks: fs.f_blocks as u64,
        bfree: fs.f_bfree as u64,
        bavail: fs.f_bavail as u64,
        frsize: fs.f_frsize as u64,
        fsid: fs.f_fsid as u64,
        read_only: (fs.f_flag & libc::ST_RDONLY) != 0,
    })
}

/// Build the widget data from the root file system and the file system that
/// holds the user's home directory.
///
/// The user's files live in `$HOME`, so that file system is the headline.
/// Measuring only `/` showed e.g. "4 / 5 GB" on SteamOS, where `/` is a small
/// read-only A/B system image and all data sits on a separate `/home`.
pub fn storage_from(root: Option<FsSample>, home: Option<FsSample>) -> Option<StorageInfo> {
    let separate_home = match (root, home) {
        (Some(r), Some(h)) => r.fsid != h.fsid,
        _ => false,
    };
    let primary = if separate_home { home } else { root.or(home) }?;
    let (used_gb, total_gb, free_gb, percent) =
        compute_storage(primary.blocks, primary.bfree, primary.bavail, primary.frsize)?;
    let root_free_gb = root
        .filter(|r| separate_home && !r.read_only)
        .and_then(|r| compute_storage(r.blocks, r.bfree, r.bavail, r.frsize))
        .map(|(_, _, free, _)| free);
    Some(StorageInfo {
        used_gb,
        total_gb,
        free_gb,
        percent,
        root_free_gb,
    })
}

fn home_path() -> std::ffi::CString {
    std::env::var_os("HOME")
        .filter(|h| !h.is_empty())
        .and_then(|h| std::ffi::CString::new(std::os::unix::ffi::OsStrExt::as_bytes(h.as_os_str())).ok())
        .unwrap_or_else(|| c"/home".to_owned())
}

pub fn read_storage() -> Option<StorageInfo> {
    let home = statvfs_path(&home_path()).or_else(|| statvfs_path(c"/home"));
    storage_from(statvfs_path(c"/"), home)
}

// ---------------------------------------------------------------------------
// Live network speed (`/proc/net/dev`)
// ---------------------------------------------------------------------------

pub fn parse_proc_net_dev(text: &str) -> Option<(u64, u64, Option<String>)> {
    let mut total_rx = 0u64;
    let mut total_tx = 0u64;
    let mut primary: Option<(u64, String)> = None;
    let mut saw_iface = false;
    for line in text.lines().skip(2) {
        let Some((name_raw, rest)) = line.split_once(':') else {
            continue;
        };
        let name = name_raw.trim();
        if name.is_empty() || name == "lo" {
            continue;
        }
        let mut fields = rest.split_whitespace();
        let rx: u64 = fields.next()?.parse().ok()?;
        let tx: u64 = fields.nth(7)?.parse().ok()?;
        saw_iface = true;
        total_rx = total_rx.saturating_add(rx);
        total_tx = total_tx.saturating_add(tx);
        let traffic = rx.saturating_add(tx);
        if primary.as_ref().is_none_or(|(best, _)| traffic > *best) {
            primary = Some((traffic, name.to_owned()));
        }
    }
    saw_iface.then(|| (total_rx, total_tx, primary.map(|(_, n)| n)))
}

pub fn format_rate(bps: u64) -> String {
    if bps >= 1024 * 1024 {
        format!("{:.1} MB/s", bps as f64 / (1024.0 * 1024.0))
    } else if bps >= 1024 {
        format!("{:.0} KB/s", bps as f64 / 1024.0)
    } else {
        format!("{bps} B/s")
    }
}

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct NetSpeedState {
    pub iface: Option<String>,
    pub rx_bps: u64,
    pub tx_bps: u64,
    pub history: [u64; NET_HISTORY_LEN],
    pub hist_len: usize,
    pub available: bool,
    prev: Option<(u64, u64, Instant)>,
    next_poll: Option<Instant>,
}

impl NetSpeedState {
    pub fn sample_text(&mut self, text: &str, now: Instant) {
        self.next_poll = Some(now + NET_SPEED_INTERVAL);
        let Some((rx, tx, iface)) = parse_proc_net_dev(text) else {
            self.available = false;
            self.rx_bps = 0;
            self.tx_bps = 0;
            self.iface = None;
            return;
        };
        self.available = true;
        self.iface = iface;
        if let Some((prev_rx, prev_tx, prev_at)) = self.prev {
            let dt = now.saturating_duration_since(prev_at).as_secs_f64();
            if dt >= 0.2 {
                self.rx_bps = (rx.saturating_sub(prev_rx) as f64 / dt).round() as u64;
                self.tx_bps = (tx.saturating_sub(prev_tx) as f64 / dt).round() as u64;
                let total = self.rx_bps.saturating_add(self.tx_bps);
                if self.hist_len < NET_HISTORY_LEN {
                    self.history[self.hist_len] = total;
                    self.hist_len += 1;
                } else {
                    self.history.rotate_left(1);
                    self.history[NET_HISTORY_LEN - 1] = total;
                }
            }
        }
        self.prev = Some((rx, tx, now));
    }

    pub fn sample_system(&mut self, now: Instant) {
        match std::fs::read_to_string("/proc/net/dev") {
            Ok(text) => self.sample_text(&text, now),
            Err(_) => {
                self.available = false;
                self.next_poll = Some(now + Duration::from_secs(10));
            }
        }
    }

    pub fn due(&self, visible: bool, now: Instant) -> bool {
        visible && self.next_poll.is_none_or(|at| now >= at)
    }

    pub fn deadline(&self, visible: bool) -> Option<Instant> {
        visible.then_some(self.next_poll).flatten()
    }
}

// ---------------------------------------------------------------------------
// Sticky Note (`$XDG_CONFIG_HOME/ricebowl/sticky-note.json`)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct StickyNote {
    pub title: String,
    pub body: String,
}

pub fn parse_sticky_note(text: &str) -> Option<StickyNote> {
    let value: serde_json::Value = serde_json::from_str(text).ok()?;
    if value.get("version")?.as_u64()? != 1 {
        return None;
    }
    let clean = |s: &str, max: usize, allow_nl: bool| -> String {
        s.chars()
            .filter(|c| !c.is_control() || (allow_nl && *c == '\n'))
            .take(max)
            .collect()
    };
    let title = value
        .get("title")
        .and_then(serde_json::Value::as_str)
        .map(|s| clean(s, 40, false))
        .unwrap_or_default();
    let body = value
        .get("body")
        .and_then(serde_json::Value::as_str)
        .map(|s| clean(s, 320, true))
        .unwrap_or_default();
    Some(StickyNote { title, body })
}

pub fn load_sticky_note() -> StickyNote {
    dir("XDG_CONFIG_HOME", ".config")
        .and_then(|d| {
            let p = d.join("ricebowl").join("sticky-note.json");
            let meta = std::fs::symlink_metadata(&p).ok()?;
            if !meta.is_file() || meta.len() as usize > MAX_NOTE_FILE {
                return None;
            }
            std::fs::read_to_string(&p).ok()
        })
        .and_then(|text| parse_sticky_note(&text))
        .unwrap_or_default()
}

// ---------------------------------------------------------------------------
// Focus Timer (25 min Focus / 5 min Break, zero wakeups when paused/hidden)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TimerMode {
    Focus,
    Break,
}

impl TimerMode {
    pub fn duration_secs(self) -> u32 {
        match self {
            Self::Focus => FOCUS_SECS,
            Self::Break => BREAK_SECS,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::Focus => "Focus",
            Self::Break => "Break",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct FocusTimer {
    pub mode: TimerMode,
    pub remaining_secs: u32,
    pub running: bool,
    pub finished: bool,
    last_tick: Option<Instant>,
}

impl Default for FocusTimer {
    fn default() -> Self {
        Self {
            mode: TimerMode::Focus,
            remaining_secs: FOCUS_SECS,
            running: false,
            finished: false,
            last_tick: None,
        }
    }
}

impl FocusTimer {
    pub fn toggle_start_pause(&mut self, now: Instant) {
        if self.finished || self.remaining_secs == 0 {
            self.remaining_secs = self.mode.duration_secs();
            self.finished = false;
            self.running = true;
            self.last_tick = Some(now);
            return;
        }
        self.running = !self.running;
        self.last_tick = self.running.then_some(now);
    }

    pub fn reset(&mut self) {
        self.running = false;
        self.finished = false;
        self.remaining_secs = self.mode.duration_secs();
        self.last_tick = None;
    }

    pub fn toggle_mode(&mut self) {
        self.mode = match self.mode {
            TimerMode::Focus => TimerMode::Break,
            TimerMode::Break => TimerMode::Focus,
        };
        self.reset();
    }

    /// Advance timer; returns `(changed, just_finished)`.
    pub fn tick(&mut self, now: Instant) -> (bool, bool) {
        if !self.running {
            return (false, false);
        }
        let Some(last) = self.last_tick else {
            self.last_tick = Some(now);
            return (false, false);
        };
        let elapsed = now.saturating_duration_since(last).as_secs() as u32;
        if elapsed == 0 {
            return (false, false);
        }
        self.last_tick = Some(last + Duration::from_secs(u64::from(elapsed)));
        if elapsed >= self.remaining_secs {
            self.remaining_secs = 0;
            self.running = false;
            self.finished = true;
            self.last_tick = None;
            return (true, true);
        }
        self.remaining_secs -= elapsed;
        (true, false)
    }

    pub fn deadline(&self, visible: bool) -> Option<Instant> {
        if !visible || !self.running {
            return None;
        }
        self.last_tick.map(|t| t + Duration::from_secs(1))
    }

    pub fn remaining_text(&self) -> String {
        format!("{:02}:{:02}", self.remaining_secs / 60, self.remaining_secs % 60)
    }

    pub fn progress_fraction(&self) -> f32 {
        let total = self.mode.duration_secs().max(1) as f32;
        (1.0 - (self.remaining_secs as f32 / total)).clamp(0.0, 1.0)
    }
}

// ---------------------------------------------------------------------------
// Updates badge (reads RiceCooker cache, zero network requests)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct UpdatesBadge {
    pub count: Option<u32>,
    pub security: u32,
    pub checked: Option<u64>,
}

pub fn parse_updates_cache(text: &str) -> Option<UpdatesBadge> {
    let value: serde_json::Value = serde_json::from_str(text).ok()?;
    if value.get("version")?.as_u64()? != 1 {
        return None;
    }
    let count = value
        .get("count")
        .and_then(serde_json::Value::as_u64)
        .and_then(|v| u32::try_from(v).ok());
    let security = value
        .get("security")
        .and_then(serde_json::Value::as_u64)
        .and_then(|v| u32::try_from(v).ok())
        .unwrap_or(0);
    let checked = value.get("checked").and_then(serde_json::Value::as_u64);
    Some(UpdatesBadge {
        count,
        security,
        checked,
    })
}

pub fn load_updates_badge() -> UpdatesBadge {
    dir("XDG_STATE_HOME", ".local/state")
        .and_then(|d| read_small(&d.join("ricebowl").join("ricecooker.json")))
        .and_then(|text| parse_updates_cache(&text))
        .unwrap_or_default()
}

/// What the shell remembers between repaints.
#[derive(Debug)]
pub struct Live {
    pub media: MediaState,
    pub media_busy: bool,
    pub media_next: Option<Instant>,
    pub weather: WeatherView,
    pub weather_failed: bool,
    pub weather_spawned: Option<Instant>,
    pub weather_busy: bool,
    /// The cache was read since a weather widget last became visible.
    pub weather_loaded: bool,
    pub storage: Option<StorageInfo>,
    pub storage_next: Option<Instant>,
    pub net_speed: NetSpeedState,
    pub note: StickyNote,
    pub note_loaded: bool,
    pub timer: FocusTimer,
    pub updates: UpdatesBadge,
    pub updates_next: Option<Instant>,
}

impl Default for Live {
    fn default() -> Self {
        Self {
            media: MediaState::Unknown,
            media_busy: false,
            media_next: None,
            weather: WeatherView::Unconfigured,
            weather_failed: false,
            weather_spawned: None,
            weather_busy: false,
            weather_loaded: false,
            storage: None,
            storage_next: None,
            net_speed: NetSpeedState::default(),
            note: StickyNote::default(),
            note_loaded: false,
            timer: FocusTimer::default(),
            updates: UpdatesBadge::default(),
            updates_next: None,
        }
    }
}

impl Live {
    pub fn media_due(&self, visible: bool, now: Instant) -> bool {
        visible && !self.media_busy && self.media_next.is_none_or(|at| now >= at)
    }

    /// When the loop must wake for the next media read (`None` = never).
    pub fn media_deadline(&self, visible: bool) -> Option<Instant> {
        (visible && !self.media_busy)
            .then_some(self.media_next)
            .flatten()
    }

    pub fn media_arrived(&mut self, state: MediaState, now: Instant) {
        self.media_next = Some(now + state.poll_interval());
        self.media = state;
        self.media_busy = false;
    }

    pub fn weather_spawn_due(&self, visible: bool, now: Instant) -> bool {
        visible
            && !self.weather_busy
            && needs_fetch(&self.weather)
            && self
                .weather_spawned
                .is_none_or(|at| now.duration_since(at) >= WEATHER_REFRESH)
    }

    pub fn storage_due(&self, visible: bool, now: Instant) -> bool {
        visible && self.storage_next.is_none_or(|at| now >= at)
    }

    pub fn updates_due(&self, visible: bool, now: Instant) -> bool {
        visible && self.updates_next.is_none_or(|at| now >= at)
    }

    pub fn net_speed_deadline(&self, visible: bool) -> Option<Instant> {
        self.net_speed.deadline(visible)
    }

    pub fn timer_deadline(&self, visible: bool) -> Option<Instant> {
        self.timer.deadline(visible)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn reading(fetched: u64) -> Reading {
        Reading {
            name: "Berlin".into(),
            temp: 12.3,
            fahrenheit: false,
            code: 61,
            fetched,
        }
    }

    #[test]
    fn weather_codes_map_to_glyphs() {
        for (code, glyph) in [
            (0, Glyph::Sun),
            (1, Glyph::PartlyCloudy),
            (2, Glyph::PartlyCloudy),
            (3, Glyph::Cloud),
            (45, Glyph::Fog),
            (48, Glyph::Fog),
            (53, Glyph::Rain),
            (65, Glyph::Rain),
            (81, Glyph::Rain),
            (71, Glyph::Snow),
            (77, Glyph::Snow),
            (86, Glyph::Snow),
            (95, Glyph::Thunder),
            (99, Glyph::Thunder),
            (70, Glyph::Cloud),
            (200, Glyph::Cloud),
        ] {
            assert_eq!(glyph_for_code(code), glyph, "code {code}");
        }
    }

    #[test]
    fn cache_parses_bounded_values_only() {
        let ok = r#"{"version":1,"fetched":1000,"name":"Berlin","unit":"fahrenheit","temp":50.0,"code":3}"#;
        let r = parse_cache(ok).unwrap();
        assert!(r.fahrenheit && r.code == 3 && r.fetched == 1000 && r.name == "Berlin");
        for bad in [
            "nope",
            r#"{"version":2,"fetched":1,"name":"A","temp":1,"code":1}"#,
            r#"{"version":1,"fetched":1,"name":"A","temp":900,"code":1}"#,
            r#"{"version":1,"fetched":1,"name":"A","temp":1,"code":500}"#,
            r#"{"version":1,"name":"A","temp":1,"code":1}"#,
        ] {
            assert!(parse_cache(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn config_needs_a_valid_place() {
        assert!(config_is_set(
            r#"{"version":1,"name":"Berlin","lat":52.5,"lon":13.4,"unit":"celsius"}"#
        ));
        assert!(!config_is_set(
            r#"{"version":1,"name":" ","lat":1,"lon":1}"#
        ));
        assert!(!config_is_set(
            r#"{"version":1,"name":"A","lat":91,"lon":1}"#
        ));
        assert!(!config_is_set(
            r#"{"version":2,"name":"A","lat":1,"lon":1}"#
        ));
        assert!(!config_is_set("{"));
    }

    #[test]
    fn view_goes_fresh_then_offline_after_two_hours() {
        assert_eq!(
            weather_view(false, None, 10, false),
            WeatherView::Unconfigured
        );
        // An unconfigured place hides even a leftover cache.
        assert_eq!(
            weather_view(false, Some(reading(0)), 10, false),
            WeatherView::Unconfigured
        );
        assert_eq!(weather_view(true, None, 10, false), WeatherView::Loading);
        assert_eq!(weather_view(true, None, 10, true), WeatherView::Unavailable);
        let now = 100_000;
        assert!(matches!(
            weather_view(true, Some(reading(now - WEATHER_STALE_SECS)), now, true),
            WeatherView::Fresh(_)
        ));
        match weather_view(true, Some(reading(now - 3 * 3600)), now, false) {
            WeatherView::Offline { age_secs, .. } => assert_eq!(age_secs, 3 * 3600),
            other => panic!("{other:?}"),
        }
    }

    #[test]
    fn ages_are_worded_by_unit() {
        assert_eq!(age_parts(30), ("{} min ago", 1));
        assert_eq!(age_parts(45 * 60), ("{} min ago", 45));
        assert_eq!(age_parts(3 * 3600 + 5), ("{} h ago", 3));
        assert_eq!(age_parts(3 * 86_400), ("{} d ago", 3));
    }

    #[test]
    fn fetch_throttle_is_thirty_minutes_and_only_when_visible() {
        let mut live = Live::default();
        let now = Instant::now();
        live.weather = WeatherView::Loading;
        assert!(live.weather_spawn_due(true, now));
        assert!(!live.weather_spawn_due(false, now));
        live.weather_spawned = Some(now);
        assert!(!live.weather_spawn_due(true, now + Duration::from_secs(29 * 60)));
        assert!(live.weather_spawn_due(true, now + WEATHER_REFRESH));
        live.weather = WeatherView::Unconfigured;
        assert!(!live.weather_spawn_due(true, now + WEATHER_REFRESH));
        live.weather = WeatherView::Fresh(reading(now_unix()));
        live.weather_spawned = None;
        assert!(
            !live.weather_spawn_due(true, now),
            "fresh value needs no fetch"
        );
        live.weather = WeatherView::Fresh(reading(now_unix() - 31 * 60));
        assert!(live.weather_spawn_due(true, now));
    }

    #[test]
    fn media_polls_only_while_visible_and_never_faster_than_five_seconds() {
        let mut live = Live::default();
        let now = Instant::now();
        assert!(live.media_due(true, now));
        assert!(!live.media_due(false, now));
        assert_eq!(live.media_deadline(false), None);
        live.media_busy = true;
        assert!(!live.media_due(true, now));
        let playing = MediaState::Active(NowPlaying {
            status: crate::media_keys::Playback::Playing,
            title: "T".into(),
            artist: "A".into(),
        });
        live.media_arrived(playing, now);
        assert!(!live.media_due(true, now + Duration::from_secs(4)));
        assert!(live.media_due(true, now + Duration::from_secs(5)));
        assert_eq!(
            live.media_deadline(true),
            Some(now + Duration::from_secs(5))
        );
        live.media_arrived(MediaState::Idle, now);
        assert_eq!(
            live.media_deadline(true),
            Some(now + Duration::from_secs(15))
        );
        assert!(!MediaState::Idle.actionable() && !MediaState::Missing.actionable());
    }

    #[test]
    fn storage_net_note_timer_and_updates_helpers_work() {
        let (used, total, free, pct) = compute_storage(1000, 400, 350, 1024 * 1024 * 1024).unwrap();
        assert!((used - 600.0).abs() < 0.01);
        assert!((total - 1000.0).abs() < 0.01);
        assert!((free - 350.0).abs() < 0.01);
        assert_eq!(pct, 63);
        assert!(compute_storage(0, 0, 0, 4096).is_none());

        let gib = 1024 * 1024 * 1024;
        let fs = |blocks, avail, fsid, read_only| FsSample {
            blocks,
            bfree: avail,
            bavail: avail,
            frsize: gib,
            fsid,
            read_only,
        };
        // SteamOS: 5 GB read-only system image at /, data on a big /home.
        let steamos = storage_from(Some(fs(5, 1, 1, true)), Some(fs(465, 314, 2, false))).unwrap();
        assert!((steamos.total_gb - 465.0).abs() < 0.01);
        assert!((steamos.free_gb - 314.0).abs() < 0.01);
        assert_eq!(steamos.root_free_gb, None);
        // Separate writable root: home is the headline, root free is the note.
        let split = storage_from(Some(fs(50, 20, 1, false)), Some(fs(400, 100, 2, false))).unwrap();
        assert!((split.total_gb - 400.0).abs() < 0.01);
        assert_eq!(split.root_free_gb.map(|f| f.round()), Some(20.0));
        // One file system for everything.
        let single = storage_from(Some(fs(256, 128, 1, false)), Some(fs(256, 128, 1, false))).unwrap();
        assert!((single.total_gb - 256.0).abs() < 0.01);
        assert_eq!(single.root_free_gb, None);
        assert!(storage_from(None, Some(fs(10, 5, 2, false))).is_some());
        assert!(storage_from(None, None).is_none());

        let proc_net = "Inter-|\n face |\n  lo: 100 1 0 0 0 0 0 0 100 1 0 0 0 0 0 0\nwlp2s0: 1024 1 0 0 0 0 0 0 2048 1 0 0 0 0 0 0\n";
        assert_eq!(parse_proc_net_dev(proc_net), Some((1024, 2048, Some("wlp2s0".into()))));
        assert_eq!(format_rate(512), "512 B/s");
        assert_eq!(format_rate(42 * 1024), "42 KB/s");
        assert_eq!(format_rate(3 * 1024 * 1024 + 512 * 1024), "3.5 MB/s");

        let mut net = NetSpeedState::default();
        let t0 = Instant::now();
        net.sample_text(proc_net, t0);
        let proc_net2 = "Inter-|\n face |\n  lo: 200 1 0 0 0 0 0 0 200 1 0 0 0 0 0 0\nwlp2s0: 5120 1 0 0 0 0 0 0 4096 1 0 0 0 0 0 0\n";
        net.sample_text(proc_net2, t0 + Duration::from_secs(2));
        assert_eq!(net.rx_bps, 2048);
        assert_eq!(net.tx_bps, 1024);
        assert_eq!(net.deadline(false), None);
        assert!(net.deadline(true).is_some());

        let note = parse_sticky_note(r#"{"version":1,"title":"Todo","body":"Line 1\nLine 2"}"#).unwrap();
        assert_eq!(note.title, "Todo");
        assert_eq!(note.body, "Line 1\nLine 2");
        assert!(parse_sticky_note(r#"{"version":2,"title":"No"}"#).is_none());

        let mut timer = FocusTimer::default();
        assert_eq!(timer.remaining_text(), "25:00");
        assert_eq!(timer.deadline(true), None);
        timer.toggle_start_pause(t0);
        assert!(timer.deadline(true).is_some());
        assert_eq!(timer.deadline(false), None);
        assert_eq!(timer.tick(t0 + Duration::from_secs(5)), (true, false));
        assert_eq!(timer.remaining_text(), "24:55");
        assert_eq!(timer.tick(t0 + Duration::from_secs(FOCUS_SECS as u64)), (true, true));
        assert!(timer.finished && !timer.running);
        assert_eq!(timer.remaining_text(), "00:00");
        timer.toggle_mode();
        assert_eq!(timer.mode, TimerMode::Break);
        assert_eq!(timer.remaining_text(), "05:00");

        let upd = parse_updates_cache(r#"{"version":1,"count":23,"security":2,"checked":1700000000}"#).unwrap();
        assert_eq!(upd.count, Some(23));
        assert_eq!(upd.security, 2);
        assert_eq!(upd.checked, Some(1700000000));
        assert!(parse_updates_cache("nope").is_none());
    }
}
