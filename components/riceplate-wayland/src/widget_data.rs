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
const MAX_FILE: usize = 16 * 1024;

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
}
