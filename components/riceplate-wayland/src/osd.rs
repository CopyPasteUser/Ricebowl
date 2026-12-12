//! Transient, input-transparent RicePop volume display in the resident panel.
//! Timers use the existing Wayland event loop; no second daemon or polling.

use std::time::{Duration, Instant};

use crate::system_status::{Audio, ControlAction, SystemStatus};
use crate::ui_language::Language;

pub const WIDTH: u32 = 248;
pub const HEIGHT: u32 = 70;
pub const LIFETIME: Duration = Duration::from_millis(1800);
/// A failure is something the user must be able to read and an assistive
/// technology must be able to announce, so it stays up longer than a volume
/// confirmation. It is still bounded and never takes keyboard focus.
pub const FAILURE_LIFETIME: Duration = Duration::from_millis(4000);

/// Generic, fixed-text failure categories for operations the user started
/// and that failed after the control had already closed (a launcher, a
/// provider, a file helper). The text never carries an application name, a
/// path, an argv or a provider error: those stay in the process log.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Failure {
    AppStart,
    Launcher,
    Settings,
    Command,
    TrayProvider,
    Trash,
    OpenFile,
    NewFolder,
    NewDocument,
    DropFiles,
    /// A drop on something that cannot take files (a file icon, ...).
    DropNotHere,
    /// A drop on a task button whose application cannot be found or does
    /// not open files.
    DropOpen,
    /// A `.desktop` file dropped on Start that could not be pinned.
    PinItem,
}

impl Failure {
    #[cfg(test)]
    pub const ALL: [Self; 13] = [
        Self::AppStart,
        Self::Launcher,
        Self::Settings,
        Self::Command,
        Self::TrayProvider,
        Self::Trash,
        Self::OpenFile,
        Self::NewFolder,
        Self::NewDocument,
        Self::DropFiles,
        Self::DropNotHere,
        Self::DropOpen,
        Self::PinItem,
    ];

    fn notice(self, lang: Language) -> Notice {
        let (title, value) = match self {
            Self::AppStart => (
                lang.label("Application", "Anwendung"),
                lang.label("Could not start", "Start fehlgeschlagen"),
            ),
            Self::Launcher => (
                lang.label("Launcher", "Starter"),
                lang.label("Not available", "Nicht verfügbar"),
            ),
            Self::Settings => (
                lang.label("Settings", "Einstellungen"),
                lang.label("Could not open", "Öffnen fehlgeschlagen"),
            ),
            Self::Command => (
                lang.label("Command", "Befehl"),
                lang.label("Could not run", "Ausführen fehlgeschlagen"),
            ),
            Self::TrayProvider => (
                lang.label("Tray", "Infobereich"),
                lang.label("App did not respond", "App antwortet nicht"),
            ),
            Self::Trash => (
                lang.label("Recycle Bin", "Papierkorb"),
                lang.label("Could not move item", "Verschieben fehlgeschlagen"),
            ),
            Self::OpenFile => (
                lang.label("Desktop", "Desktop"),
                lang.label("Could not open item", "Öffnen fehlgeschlagen"),
            ),
            Self::NewFolder => (
                lang.label("Desktop", "Desktop"),
                lang.label("Could not create folder", "Ordner nicht erstellt"),
            ),
            Self::NewDocument => (
                lang.label("Desktop", "Desktop"),
                lang.label("Could not create document", "Dokument nicht erstellt"),
            ),
            Self::DropFiles => (
                lang.label("Desktop", "Desktop"),
                lang.label("Could not copy items", "Ablegen fehlgeschlagen"),
            ),
            Self::DropNotHere => (
                lang.label("Desktop", "Desktop"),
                lang.label("Cannot drop files here", "Hier nicht ablegbar"),
            ),
            Self::DropOpen => (
                lang.label("Application", "Anwendung"),
                lang.label("Cannot open files", "Öffnen nicht möglich"),
            ),
            Self::PinItem => (
                lang.label("Start menu", "Startmenü"),
                lang.label("Could not pin item", "Anheften fehlgeschlagen"),
            ),
        };
        Notice {
            title,
            value: value.into(),
            fill: None,
            alert: true,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Notice {
    pub title: &'static str,
    pub value: String,
    pub fill: Option<u16>,
    /// A failure notice: painted with the error accent and exposed to
    /// assistive technology as an alert instead of a passive status.
    pub alert: bool,
}

impl Notice {
    /// True for the brightness notice (sun icon in the Meridian HUD).
    pub fn is_brightness(&self) -> bool {
        matches!(self.title, "Brightness" | "Helligkeit")
    }

    /// The one text an assistive technology receives for this surface. It is
    /// the same title and value that are painted, never a separate string.
    pub fn accessible_label(&self) -> String {
        format!("{}: {}", self.title, self.value)
    }

    fn from_audio(audio: &Audio, lang: Language) -> Self {
        match audio {
            Audio::Volume(volume) => Self {
                title: lang.label("Volume", "Lautstärke"),
                value: format!("{volume}%"),
                fill: Some((*volume).min(100)),
                alert: false,
            },
            Audio::Muted => Self {
                title: lang.label("Volume", "Lautstärke"),
                value: lang.label("Muted", "Stumm").into(),
                fill: Some(0),
                alert: false,
            },
            Audio::Unavailable => Self {
                title: lang.label("Volume", "Lautstärke"),
                value: lang.label("Unavailable", "Nicht verfügbar").into(),
                fill: None,
                alert: false,
            },
        }
    }

    fn from_result(
        action: ControlAction,
        success: bool,
        status: &SystemStatus,
        lang: Language,
    ) -> Option<Self> {
        if !matches!(
            action,
            ControlAction::AudioMute | ControlAction::AudioUp | ControlAction::AudioDown
        ) {
            return None;
        }
        if !success {
            return Some(Self {
                title: lang.label("Volume", "Lautstärke"),
                value: lang
                    .label("Change failed", "Änderung fehlgeschlagen")
                    .into(),
                fill: None,
                alert: false,
            });
        }
        Some(Self::from_audio(&status.audio, lang))
    }
}

#[derive(Debug)]
pub struct State {
    pub current: Option<Notice>,
    deadline: Option<Instant>,
    language: Language,
    /// Bumped every time a notice is presented (even with identical text), so
    /// the accessibility tree can announce each one as a NEW live node.
    generation: u64,
    /// The last sink level the OSD pipeline has itself accounted for (an
    /// observer event, a verified control readback, or the first/an
    /// unavailable-recovery poll). External-change detection compares against
    /// THIS, never against the panel's displayed status: the 30 s status poll
    /// may adopt a new level moments before the sink event for that very
    /// change is delivered, and must not make the event look like a duplicate.
    audio_seen: Audio,
}

impl Default for State {
    fn default() -> Self {
        Self {
            current: None,
            deadline: None,
            language: Language::from_env(),
            generation: 0,
            audio_seen: Audio::Unavailable,
        }
    }
}

impl State {
    fn present(&mut self, notice: Notice, lifetime: Duration, now: Instant) {
        self.current = Some(notice);
        self.deadline = Some(now + lifetime);
        self.generation = self.generation.wrapping_add(1);
    }

    /// Identity of the notice being shown; changes with every new one.
    pub fn generation(&self) -> u64 {
        self.generation
    }

    pub fn show_brightness(&mut self, percent: u16, now: Instant) {
        let notice = Notice {
            title: self.language.label("Brightness", "Helligkeit"),
            value: format!("{percent}%"),
            fill: Some(percent.min(100)),
            alert: false,
        };
        self.present(notice, LIFETIME, now);
    }
    /// An observer (sink event) readback. Shows the OSD when the level differs
    /// from the last level the OSD accounted for, then remembers it.
    pub fn observe_external(&mut self, current: &Audio, now: Instant) -> bool {
        let previous = std::mem::replace(&mut self.audio_seen, current.clone());
        self.show_external(&previous, current, now)
    }

    /// A periodic status poll. It never counts as having "seen" a level change
    /// (only a sink event announces one), so a level the poll found first is
    /// still shown when its event arrives. It does record the provider going
    /// away and the very first reading, so recovery and startup stay silent.
    pub fn note_polled_audio(&mut self, polled: &Audio) {
        if matches!(polled, Audio::Unavailable) || matches!(self.audio_seen, Audio::Unavailable) {
            self.audio_seen = polled.clone();
        }
    }

    /// The verified readback after a RicePlate-originated volume action. The
    /// action presents its own OSD, so the sink event it causes is a duplicate.
    pub fn note_control_audio(&mut self, audio: &Audio) {
        self.audio_seen = audio.clone();
    }

    /// The status owner went away: nothing is known, so the next reading is a
    /// silent baseline rather than an external change.
    pub fn forget_audio(&mut self) {
        self.audio_seen = Audio::Unavailable;
    }

    pub fn show_external(&mut self, previous: &Audio, current: &Audio, now: Instant) -> bool {
        // Never display a spurious OSD at startup, after missing services or
        // for a duplicate event following our own already-verified quick action.
        if previous == current
            || matches!(previous, Audio::Unavailable)
            || matches!(current, Audio::Unavailable)
        {
            return false;
        }
        let notice = Notice::from_audio(current, self.language);
        self.present(notice, LIFETIME, now);
        true
    }

    pub fn show(
        &mut self,
        action: ControlAction,
        success: bool,
        status: &SystemStatus,
        now: Instant,
    ) -> bool {
        let Some(notice) = Notice::from_result(action, success, status, self.language) else {
            return false;
        };
        self.present(notice, LIFETIME, now);
        true
    }

    /// Fn-key feedback (microphone, media, Bluetooth): a notice built from a
    /// read-back outcome. Alerts stay up as long as failures do.
    pub fn show_notice(&mut self, notice: Notice, now: Instant) {
        let lifetime = if notice.alert {
            FAILURE_LIFETIME
        } else {
            LIFETIME
        };
        self.present(notice, lifetime, now);
    }

    pub fn language(&self) -> Language {
        self.language
    }

    /// Show a generic failure. A newer notice replaces the current one and
    /// restarts the bounded lifetime; nothing is queued or replayed.
    pub fn show_failure(&mut self, failure: Failure, now: Instant) {
        let notice = failure.notice(self.language);
        self.present(notice, FAILURE_LIFETIME, now);
    }

    /// Explicit dismissal (Escape on the focused panel). Returns whether a
    /// failure notice was actually removed; a volume confirmation is left to
    /// its own short timer.
    pub fn dismiss_failure(&mut self) -> bool {
        if self.current.as_ref().is_some_and(|notice| notice.alert) {
            self.current = None;
            self.deadline = None;
            true
        } else {
            false
        }
    }

    pub fn timeout(&self, now: Instant) -> Option<Duration> {
        self.deadline
            .map(|deadline| deadline.saturating_duration_since(now))
    }

    pub fn expire(&mut self, now: Instant) -> bool {
        if self.deadline.is_none_or(|deadline| deadline > now) {
            return false;
        }
        self.current = None;
        self.deadline = None;
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn english_state() -> State {
        State {
            language: Language::English,
            ..State::default()
        }
    }

    #[test]
    fn volume_osd_uses_verified_sink_readback_and_bounded_duration() {
        let now = Instant::now();
        let mut state = english_state();
        let status = SystemStatus {
            audio: Audio::Volume(68),
            ..SystemStatus::default()
        };
        assert!(!state.show(ControlAction::WifiToggle, true, &status, now));
        assert_eq!(state.timeout(now), None);
        assert!(state.show(ControlAction::AudioUp, true, &status, now));
        assert_eq!(state.current.as_ref().unwrap().value, "68%");
        assert_eq!(state.current.as_ref().unwrap().fill, Some(68));
        assert_eq!(state.timeout(now), Some(LIFETIME));
        assert!(!state.expire(now + Duration::from_millis(1799)));
        assert!(state.expire(now + LIFETIME));
        assert!(state.current.is_none());
    }

    #[test]
    fn repeated_mute_and_failure_replaces_notice_and_resets_expiry() {
        let now = Instant::now();
        let mut state = english_state();
        let muted = SystemStatus {
            audio: Audio::Muted,
            ..SystemStatus::default()
        };
        assert!(state.show(ControlAction::AudioMute, true, &muted, now));
        assert_eq!(state.current.as_ref().unwrap().value, "Muted");
        assert_eq!(state.current.as_ref().unwrap().fill, Some(0));
        let retry_at = now + Duration::from_millis(900);
        assert!(state.show(ControlAction::AudioDown, false, &muted, retry_at));
        assert_eq!(state.current.as_ref().unwrap().value, "Change failed");
        assert_eq!(state.current.as_ref().unwrap().fill, None);
        assert_eq!(
            state.timeout(now + LIFETIME),
            Some(Duration::from_millis(900))
        );
        assert!(!state.expire(now + LIFETIME));
        assert!(state.expire(retry_at + LIFETIME));
    }

    #[test]
    fn oversized_audio_is_clamped_for_bar_not_text() {
        let status = SystemStatus {
            audio: Audio::Volume(115),
            ..SystemStatus::default()
        };
        let result =
            Notice::from_result(ControlAction::AudioDown, true, &status, Language::English)
                .unwrap();
        assert_eq!(result.value, "115%");
        assert_eq!(result.fill, Some(100));
    }

    #[test]
    fn external_audio_changes_show_once_without_startup_or_error_noise() {
        let now = Instant::now();
        let mut state = english_state();
        assert!(!state.show_external(&Audio::Unavailable, &Audio::Volume(45), now));
        assert!(!state.show_external(&Audio::Volume(45), &Audio::Volume(45), now));
        assert!(state.show_external(&Audio::Volume(45), &Audio::Volume(55), now));
        assert_eq!(state.current.as_ref().unwrap().value, "55%");
        assert!(!state.show_external(&Audio::Volume(55), &Audio::Unavailable, now));
        assert!(state.show_external(&Audio::Volume(55), &Audio::Muted, now));
        assert_eq!(state.current.as_ref().unwrap().value, "Muted");
        assert_eq!(state.timeout(now), Some(LIFETIME));
    }

    #[test]
    fn poll_adopting_a_level_first_does_not_swallow_its_sink_event() {
        // Regression: the 30 s status poll read the new level (30) a moment
        // before the sink event for that change was delivered. The event then
        // compared 30 against 30 and showed nothing.
        let now = Instant::now();
        let mut state = english_state();
        state.note_polled_audio(&Audio::Volume(50)); // first reading: silent baseline
        assert!(!state.observe_external(&Audio::Volume(50), now));
        assert!(state.observe_external(&Audio::Volume(20), now));
        state.note_polled_audio(&Audio::Volume(30)); // poll wins the race
        assert!(state.observe_external(&Audio::Volume(30), now));
        assert_eq!(state.current.as_ref().unwrap().value, "30%");
        // ...and the event after that is a duplicate again.
        state.current = None;
        assert!(!state.observe_external(&Audio::Volume(30), now));
        assert!(state.current.is_none());
    }

    #[test]
    fn polls_keep_startup_and_unavailable_recovery_silent() {
        let now = Instant::now();
        let mut state = english_state();
        // Event before the first poll: only a baseline.
        assert!(!state.observe_external(&Audio::Volume(45), now));
        assert!(state.observe_external(&Audio::Volume(55), now));
        // The provider disappears (seen by a poll), then comes back.
        state.note_polled_audio(&Audio::Unavailable);
        assert!(!state.observe_external(&Audio::Volume(60), now));
        assert!(state.observe_external(&Audio::Volume(65), now));
        // A poll that recovers from Unavailable is a silent baseline too.
        state.note_polled_audio(&Audio::Unavailable);
        state.note_polled_audio(&Audio::Volume(40));
        assert!(!state.observe_external(&Audio::Volume(40), now));
        assert!(state.observe_external(&Audio::Volume(41), now));
    }

    #[test]
    fn own_control_readback_makes_its_sink_event_a_duplicate() {
        let now = Instant::now();
        let mut state = english_state();
        assert!(!state.observe_external(&Audio::Volume(50), now));
        state.note_control_audio(&Audio::Volume(55));
        assert!(!state.observe_external(&Audio::Volume(55), now));
        state.forget_audio();
        assert!(!state.observe_external(&Audio::Volume(70), now));
        assert!(state.observe_external(&Audio::Muted, now));
    }

    #[test]
    fn german_osd_uses_real_readback_and_preserves_failure_and_expiry_states() {
        let now = Instant::now();
        let mut state = State {
            language: Language::German,
            ..State::default()
        };
        let status = SystemStatus {
            audio: Audio::Volume(52),
            ..SystemStatus::default()
        };
        assert!(state.show(ControlAction::AudioUp, true, &status, now));
        assert_eq!(state.current.as_ref().unwrap().title, "Lautstärke");
        assert_eq!(state.current.as_ref().unwrap().value, "52%");
        assert!(state.show(ControlAction::AudioDown, false, &status, now));
        assert_eq!(
            state.current.as_ref().unwrap().value,
            "Änderung fehlgeschlagen"
        );
        assert_eq!(state.current.as_ref().unwrap().fill, None);
        assert!(state.show_external(&Audio::Volume(52), &Audio::Muted, now));
        assert_eq!(state.current.as_ref().unwrap().value, "Stumm");
        assert!(!state.show_external(&Audio::Muted, &Audio::Unavailable, now));
        state.show_brightness(37, now);
        assert_eq!(state.current.as_ref().unwrap().title, "Helligkeit");
        assert_eq!(state.current.as_ref().unwrap().fill, Some(37));
        assert!(state.expire(now + LIFETIME));
        assert!(state.current.is_none());
    }

    #[test]
    fn brightness_uses_the_existing_input_transparent_osd_and_expiration() {
        let now = Instant::now();
        let mut state = english_state();
        state.show_brightness(37, now);
        assert_eq!(state.current.as_ref().unwrap().title, "Brightness");
        assert_eq!(state.current.as_ref().unwrap().fill, Some(37));
        assert!(state.expire(now + LIFETIME));
    }
    fn luna_style() -> crate::recipe::PanelStyle {
        let mut style = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        style.native_art = Some(
            crate::style_art::load(style.artwork.as_ref().unwrap(), style.font_scale).unwrap(),
        );
        style
    }

    fn pixel(canvas: &[u8], x: u32, y: u32) -> u32 {
        let offset = ((y * WIDTH + x) * 4) as usize;
        u32::from_le_bytes(canvas[offset..offset + 4].try_into().unwrap())
    }

    /// Luna status notices (Fn keys, failures) look like the XP balloon the
    /// session's Mako draws: yellow fill, dark border (red and thicker for a
    /// failure), an icon and the text. No tail and no close mark are painted.
    #[test]
    fn luna_status_notice_is_a_balloon_that_keeps_its_text_inside() {
        let style = luna_style();
        let paint = |notice: &Notice| {
            let mut canvas = vec![0xff_u8; (WIDTH * HEIGHT * 4) as usize];
            crate::paint_osd(&mut canvas, &style, notice);
            canvas
        };
        let status = Notice {
            title: "Bluetooth",
            value: "Off".into(),
            fill: None,
            alert: false,
        };
        let canvas = paint(&status);
        assert_eq!(pixel(&canvas, 0, 0), 0, "rounded corner stays transparent");
        assert_eq!(pixel(&canvas, WIDTH / 2, 0), crate::BALLOON_BORDER);
        assert_eq!(pixel(&canvas, WIDTH / 2, HEIGHT - 1), crate::BALLOON_BORDER);
        assert_eq!(pixel(&canvas, WIDTH - 8, HEIGHT / 2), crate::BALLOON_FILL);
        assert_eq!(
            pixel(&canvas, 26, HEIGHT / 2 - 12),
            crate::BALLOON_INFO_ICON
        );
        let alert = paint(&Notice {
            alert: true,
            ..status.clone()
        });
        assert_eq!(pixel(&alert, WIDTH / 2, 0), crate::BALLOON_ALERT_BORDER);
        assert_eq!(pixel(&alert, WIDTH / 2, 1), crate::BALLOON_ALERT_BORDER);
        assert_eq!(pixel(&alert, WIDTH / 2, 2), crate::BALLOON_FILL);
        assert_ne!(canvas, alert);
        // A level notice keeps the stripe and bar layout SG3 reads back.
        let level = paint(&Notice {
            title: "Volume",
            value: "68%".into(),
            fill: Some(68),
            alert: false,
        });
        assert_eq!(pixel(&level, 1, 30), style.active);
        assert_ne!(pixel(&level, WIDTH - 8, HEIGHT / 2), crate::BALLOON_FILL);
        // Every fixed notice, in both languages, stays whole inside the balloon.
        let available = WIDTH - 50 - 12;
        for language in [Language::English, Language::German] {
            let mut notices: Vec<Notice> = Failure::ALL
                .iter()
                .map(|failure| failure.notice(language))
                .collect();
            for outcome in [
                crate::media_keys::Outcome::Mic(Some(true)),
                crate::media_keys::Outcome::Mic(None),
                crate::media_keys::Outcome::MediaToolMissing,
                crate::media_keys::Outcome::MediaNoPlayer,
                crate::media_keys::Outcome::Wifi(None),
                crate::media_keys::Outcome::Bluetooth {
                    state: crate::bluetooth::State::Unavailable("x".into()),
                    error: Some("x".into()),
                },
            ] {
                notices.push(crate::media_keys::notice(&outcome, language));
            }
            notices.push(Notice::from_audio(&Audio::Unavailable, language));
            for notice in notices {
                let lines = crate::text_render::wrap_rice_text(&notice.value, available, 2, &style);
                assert!(
                    lines.iter().all(|line| !line.ends_with('…')),
                    "{:?} was elided: {lines:?}",
                    notice.value
                );
                assert!(
                    crate::text_render::rice_text_width(notice.title, &style) <= available,
                    "{:?}",
                    notice.title
                );
                let canvas = paint(&notice);
                for y in 8..HEIGHT - 8 {
                    assert_eq!(
                        pixel(&canvas, WIDTH - 8, y),
                        crate::BALLOON_FILL,
                        "{:?} reaches the right margin",
                        notice.value
                    );
                }
            }
        }
    }

    #[test]
    fn failure_notices_are_generic_alerts_with_a_bounded_lifetime() {
        let now = Instant::now();
        let mut state = english_state();
        for failure in Failure::ALL {
            state.show_failure(failure, now);
            let notice = state.current.as_ref().unwrap();
            assert!(notice.alert && notice.fill.is_none(), "{failure:?}");
            // Fixed, short, generic text: no path, argv, bus name or error.
            let text = notice.accessible_label();
            assert!(text.chars().count() <= 34, "{text}");
            assert!(
                text.chars()
                    .all(|c| c.is_ascii_alphabetic() || c == ' ' || c == ':'),
                "{text}"
            );
            assert_eq!(state.timeout(now), Some(FAILURE_LIFETIME));
        }
        assert!(FAILURE_LIFETIME > LIFETIME);
        assert!(!state.expire(now + Duration::from_millis(3999)));
        assert!(state.expire(now + FAILURE_LIFETIME));
        assert!(state.current.is_none());
    }

    #[test]
    fn a_newer_notice_replaces_and_a_volume_value_is_not_an_alert() {
        let now = Instant::now();
        let mut state = english_state();
        state.show_failure(Failure::AppStart, now);
        let later = now + Duration::from_millis(1500);
        state.show_failure(Failure::Settings, later);
        assert_eq!(state.current.as_ref().unwrap().title, "Settings");
        assert_eq!(state.timeout(later), Some(FAILURE_LIFETIME));
        // Not queued: when the second expires nothing remains behind it.
        assert!(state.expire(later + FAILURE_LIFETIME));
        assert!(state.current.is_none());
        state.show_brightness(40, later);
        assert!(!state.current.as_ref().unwrap().alert);
        assert_eq!(
            state.current.as_ref().unwrap().accessible_label(),
            "Brightness: 40%"
        );
    }

    #[test]
    fn every_presented_notice_gets_a_new_generation_for_live_announcement() {
        let now = Instant::now();
        let mut state = english_state();
        let start = state.generation();
        state.show_brightness(40, now);
        let first = state.generation();
        state.show_brightness(40, now);
        let second = state.generation();
        state.show_failure(Failure::Trash, now);
        assert!(first != start && second != first && state.generation() != second);
    }

    #[test]
    fn escape_dismisses_only_a_failure_notice() {
        let now = Instant::now();
        let mut state = english_state();
        assert!(!state.dismiss_failure());
        state.show_brightness(40, now);
        assert!(
            !state.dismiss_failure(),
            "a volume/brightness OSD keeps its timer"
        );
        assert!(state.current.is_some());
        state.show_failure(Failure::Trash, now);
        assert!(state.dismiss_failure());
        assert!(state.current.is_none());
        assert_eq!(state.timeout(now), None);
        assert!(
            !state.dismiss_failure(),
            "a second Escape finds nothing to dismiss"
        );
    }

    #[test]
    fn german_failure_notices_are_translated_and_still_generic() {
        let now = Instant::now();
        let mut state = State {
            language: Language::German,
            ..State::default()
        };
        state.show_failure(Failure::Trash, now);
        assert_eq!(state.current.as_ref().unwrap().title, "Papierkorb");
        assert_eq!(
            state.current.as_ref().unwrap().value,
            "Verschieben fehlgeschlagen"
        );
    }
}
