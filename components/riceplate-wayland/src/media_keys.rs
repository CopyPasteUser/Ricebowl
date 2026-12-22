//! Fn-row keys that RicePlate answers with visible feedback (P1-9): the
//! microphone mute key, media transport keys (through `playerctl`, only when
//! installed) and the Bluetooth key. labwc runs a fixed command that reaches
//! RicePlate over its private desktop socket; the work happens on a worker
//! thread and the notice is built from the READ-BACK state, never from the
//! request: a muted microphone is shown only after `wpctl` reports it muted.

use crate::{bluetooth, osd::Notice, system_status::spawn_bounded_with, ui_language::Language};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Key {
    MicMute,
    PlayPause,
    Next,
    Previous,
    Stop,
    Bluetooth,
    WifiToggle,
}

impl Key {
    fn playerctl(self) -> Option<&'static str> {
        match self {
            Self::PlayPause => Some("play-pause"),
            Self::Next => Some("next"),
            Self::Previous => Some("previous"),
            Self::Stop => Some("stop"),
            Self::MicMute | Self::Bluetooth | Self::WifiToggle => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Playback {
    Playing,
    Paused,
    Stopped,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Outcome {
    /// `Some(true)` = muted per readback; `None` = no microphone/audio service.
    Mic(Option<bool>),
    /// `playerctl` ran. `status` is its read-back state when it has one.
    Media { key: Key, status: Option<Playback> },
    /// `playerctl` is not installed.
    MediaToolMissing,
    /// `playerctl` found no MPRIS player to talk to.
    MediaNoPlayer,
    Bluetooth {
        state: bluetooth::State,
        error: Option<String>,
    },
    /// `Some(true)` = Wi-Fi enabled per readback, `Some(false)` = off, `None` = unavailable.
    Wifi(Option<bool>),
}

/// `wpctl get-volume` output -> muted flag.
pub fn parse_muted(output: &str) -> Option<bool> {
    output
        .trim_start()
        .starts_with("Volume:")
        .then(|| output.contains("[MUTED]"))
}

pub fn parse_playback(output: &str) -> Option<Playback> {
    match output.trim() {
        "Playing" => Some(Playback::Playing),
        "Paused" => Some(Playback::Paused),
        "Stopped" => Some(Playback::Stopped),
        _ => None,
    }
}

/// Active MPRIS track summary for Meridian Control Center (M6).
/// Hidden whenever nothing is playing/paused.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NowPlaying {
    pub status: Playback,
    pub title: String,
    pub artist: String,
}

pub fn parse_now_playing(status_out: &str, metadata_out: &str) -> Option<NowPlaying> {
    let status = parse_playback(status_out)?;
    if status == Playback::Stopped {
        return None;
    }
    let line = metadata_out.lines().next().unwrap_or("").trim();
    let (title_raw, artist_raw) = line.split_once('\t').unwrap_or((line, ""));
    let clean = |s: &str| {
        s.chars()
            .filter(|c| !c.is_control())
            .take(80)
            .collect::<String>()
            .trim()
            .to_owned()
    };
    let title = clean(title_raw);
    let artist = clean(artist_raw);
    if title.is_empty() && artist.is_empty() {
        return None;
    }
    Some(NowPlaying {
        status,
        title,
        artist,
    })
}

/// What a one-shot `playerctl` read found.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Probe {
    /// `playerctl` is not installed.
    ToolMissing,
    /// No MPRIS player, or playback is stopped.
    Idle,
    Active(NowPlaying),
}

/// Blocking; worker threads only.
pub fn probe_now_playing() -> Probe {
    let Some((ok, status_out)) = spawn_bounded_with("playerctl", &["status"], true, 64, 2000)
    else {
        return Probe::ToolMissing;
    };
    if !ok {
        return Probe::Idle;
    }
    let Some(status) = parse_playback(&status_out) else {
        return Probe::Idle;
    };
    if status == Playback::Stopped {
        return Probe::Idle;
    }
    let metadata_out = spawn_bounded_with(
        "playerctl",
        &["metadata", "--format", "{{title}}\t{{artist}}"],
        true,
        256,
        2000,
    )
    .filter(|(ok, _)| *ok)
    .map(|(_, text)| text)
    .unwrap_or_default();
    Probe::Active(
        parse_now_playing(&status_out, &metadata_out).unwrap_or_else(|| NowPlaying {
            status,
            title: crate::ui_language::t("Media").to_owned(),
            artist: String::new(),
        }),
    )
}

/// Blocking; worker threads only. Returns `None` if `playerctl` is missing,
/// no player is active, or playback is stopped.
pub fn read_now_playing() -> Option<NowPlaying> {
    match probe_now_playing() {
        Probe::Active(now) => Some(now),
        _ => None,
    }
}

/// Blocking; worker threads only.
pub fn run(key: Key) -> Outcome {
    match key {
        Key::MicMute => {
            let toggled = spawn_bounded_with(
                "wpctl",
                &["set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
                false,
                256,
                3000,
            );
            if !toggled.is_some_and(|(ok, _)| ok) {
                return Outcome::Mic(None);
            }
            let read = spawn_bounded_with(
                "wpctl",
                &["get-volume", "@DEFAULT_AUDIO_SOURCE@"],
                true,
                256,
                3000,
            );
            Outcome::Mic(match read {
                Some((true, text)) => parse_muted(&text),
                _ => None,
            })
        }
        Key::Bluetooth => {
            let (state, error) = bluetooth::toggle();
            Outcome::Bluetooth { state, error }
        }
        Key::WifiToggle => {
            let current = spawn_bounded_with("nmcli", &["radio", "wifi"], true, 64, 3000);
            let Some((true, state)) = current else {
                return Outcome::Wifi(None);
            };
            let target = if state.trim().eq_ignore_ascii_case("enabled") {
                "off"
            } else {
                "on"
            };
            let _ = spawn_bounded_with("nmcli", &["radio", "wifi", target], false, 64, 4000);
            let after = spawn_bounded_with("nmcli", &["radio", "wifi"], true, 64, 3000);
            Outcome::Wifi(match after {
                Some((true, text)) => match text.trim().to_ascii_lowercase().as_str() {
                    "enabled" => Some(true),
                    "disabled" => Some(false),
                    _ => None,
                },
                _ => None,
            })
        }
        transport => {
            let argument = transport.playerctl().unwrap_or("play-pause");
            match spawn_bounded_with("playerctl", &[argument], false, 256, 3000) {
                None => Outcome::MediaToolMissing,
                Some((false, _)) => Outcome::MediaNoPlayer,
                Some((true, _)) => {
                    let status = match transport {
                        Key::PlayPause | Key::Stop => {
                            spawn_bounded_with("playerctl", &["status"], true, 64, 2000)
                                .filter(|(ok, _)| *ok)
                                .and_then(|(_, text)| parse_playback(&text))
                        }
                        _ => None,
                    };
                    Outcome::Media {
                        key: transport,
                        status,
                    }
                }
            }
        }
    }
}

/// The notice for one outcome. Failures are alerts so they stay up longer and
/// are announced; a state that is merely "off" is a passive status.
pub fn notice(outcome: &Outcome, lang: Language) -> Notice {
    let status = |title: &'static str, value: &'static str, alert: bool| Notice {
        title,
        value: value.into(),
        fill: None,
        alert,
    };
    let media = lang.label("Media", "Medien");
    match outcome {
        Outcome::Mic(Some(true)) => status(
            lang.label("Microphone", "Mikrofon"),
            lang.label("Muted", "Stumm"),
            false,
        ),
        Outcome::Mic(Some(false)) => status(
            lang.label("Microphone", "Mikrofon"),
            lang.label("On", "Ein"),
            false,
        ),
        Outcome::Mic(None) => status(
            lang.label("Microphone", "Mikrofon"),
            lang.label("Unavailable", "Nicht verfügbar"),
            true,
        ),
        Outcome::Media { key, status: state } => {
            let value = match (key, state) {
                (_, Some(Playback::Playing)) => lang.label("Playing", "Wiedergabe"),
                (_, Some(Playback::Paused)) => lang.label("Paused", "Pausiert"),
                (_, Some(Playback::Stopped)) => lang.label("Stopped", "Gestoppt"),
                (Key::Next, None) => lang.label("Next track", "Nächster Titel"),
                (Key::Previous, None) => lang.label("Previous track", "Vorheriger Titel"),
                (Key::Stop, None) => lang.label("Stopped", "Gestoppt"),
                _ => lang.label("Play / Pause", "Wiedergabe / Pause"),
            };
            status(media, value, false)
        }
        Outcome::MediaToolMissing => status(
            media,
            lang.label("playerctl not installed", "playerctl nicht installiert"),
            true,
        ),
        Outcome::MediaNoPlayer => status(
            media,
            lang.label("No player running", "Kein Player aktiv"),
            true,
        ),
        Outcome::Bluetooth { state, error } => {
            let title = "Bluetooth";
            match (state, error) {
                (_, Some(_)) => status(
                    title,
                    lang.label("Change failed", "Änderung fehlgeschlagen"),
                    true,
                ),
                (bluetooth::State::Ready(adapter), None) => status(
                    title,
                    if adapter.powered {
                        lang.label("On", "Ein")
                    } else {
                        lang.label("Off", "Aus")
                    },
                    false,
                ),
                _ => status(title, lang.label("No adapter", "Kein Adapter"), true),
            }
        }
        Outcome::Wifi(Some(true)) => {
            status(lang.label("Wi-Fi", "WLAN"), lang.label("On", "Ein"), false)
        }
        Outcome::Wifi(Some(false)) => {
            status(lang.label("Wi-Fi", "WLAN"), lang.label("Off", "Aus"), false)
        }
        Outcome::Wifi(None) => status(
            lang.label("Wi-Fi", "WLAN"),
            lang.label("Unavailable", "Nicht verfügbar"),
            true,
        ),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn adapter(powered: bool) -> bluetooth::State {
        bluetooth::State::Ready(bluetooth::Adapter {
            path: "/org/bluez/hci0".into(),
            powered,
            devices: Vec::new(),
            more: 0,
            known: Vec::new(),
        })
    }

    #[test]
    fn microphone_state_comes_from_the_readback_text() {
        assert_eq!(parse_muted("Volume: 1.00 [MUTED]\n"), Some(true));
        assert_eq!(parse_muted("Volume: 0.40\n"), Some(false));
        assert_eq!(parse_muted("Could not connect to PipeWire"), None);
        assert_eq!(parse_muted(""), None);
    }

    #[test]
    fn playback_parses_only_the_three_mpris_states() {
        assert_eq!(parse_playback("Playing\n"), Some(Playback::Playing));
        assert_eq!(parse_playback("Paused"), Some(Playback::Paused));
        assert_eq!(parse_playback("Stopped\n"), Some(Playback::Stopped));
        assert_eq!(parse_playback("No players found"), None);
    }

    #[test]
    fn every_outcome_has_a_visible_honest_notice_in_both_languages() {
        let lang = Language::English;
        let n = notice(&Outcome::Mic(Some(true)), lang);
        assert_eq!(
            (n.title, n.value.as_str(), n.alert),
            ("Microphone", "Muted", false)
        );
        assert_eq!(notice(&Outcome::Mic(Some(false)), lang).value, "On");
        let n = notice(&Outcome::Mic(None), lang);
        assert!(n.alert, "no microphone is reported, not faked");
        assert_eq!(n.value, "Unavailable");
        assert_eq!(
            notice(&Outcome::MediaToolMissing, lang).value,
            "playerctl not installed"
        );
        assert_eq!(
            notice(&Outcome::MediaNoPlayer, lang).value,
            "No player running"
        );
        let paused = Outcome::Media {
            key: Key::PlayPause,
            status: Some(Playback::Paused),
        };
        assert_eq!(notice(&paused, lang).value, "Paused");
        let next = Outcome::Media {
            key: Key::Next,
            status: None,
        };
        assert_eq!(notice(&next, lang).value, "Next track");
        assert_eq!(
            notice(&Outcome::Mic(Some(true)), Language::German).value,
            "Stumm"
        );
        for outcome in [
            Outcome::Bluetooth {
                state: adapter(true),
                error: None,
            },
            Outcome::Bluetooth {
                state: adapter(false),
                error: None,
            },
            Outcome::Bluetooth {
                state: bluetooth::State::Unavailable("x".into()),
                error: None,
            },
            Outcome::Bluetooth {
                state: adapter(false),
                error: Some("blocked".into()),
            },
        ] {
            assert!(!notice(&outcome, lang).value.is_empty());
        }
        let on = notice(
            &Outcome::Bluetooth {
                state: adapter(true),
                error: None,
            },
            lang,
        );
        assert_eq!((on.value.as_str(), on.alert), ("On", false));
        let failed = notice(
            &Outcome::Bluetooth {
                state: adapter(false),
                error: Some("blocked".into()),
            },
            lang,
        );
        assert!(failed.alert, "a refused change is an alert, not a status");
    }

    #[test]
    fn transport_keys_map_to_fixed_playerctl_verbs_only() {
        assert_eq!(Key::PlayPause.playerctl(), Some("play-pause"));
        assert_eq!(Key::Next.playerctl(), Some("next"));
        assert_eq!(Key::Previous.playerctl(), Some("previous"));
        assert_eq!(Key::Stop.playerctl(), Some("stop"));
        assert_eq!(Key::MicMute.playerctl(), None);
        assert_eq!(Key::Bluetooth.playerctl(), None);
    }

    #[test]
    fn now_playing_parses_active_track_and_hides_when_stopped() {
        let playing = parse_now_playing("Playing\n", "Nocturne\tMeridian Trio\n").unwrap();
        assert_eq!(playing.status, Playback::Playing);
        assert_eq!(playing.title, "Nocturne");
        assert_eq!(playing.artist, "Meridian Trio");
        assert_eq!(
            parse_now_playing("Stopped\n", "Nocturne\tMeridian Trio\n"),
            None
        );
        assert_eq!(parse_now_playing("", "Nocturne\tMeridian Trio\n"), None);
    }
}
