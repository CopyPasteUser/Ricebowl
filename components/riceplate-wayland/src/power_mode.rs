//! Power mode of the machine (saver, balanced, performance) for the quick
//! menus of every rice.
//!
//! The one source is the system's own power-profiles service on D-Bus. It is
//! read once when a menu opens and again after a change; nothing polls, and a
//! machine without the service shows the control as unavailable.

use crate::{system_status::spawn_bounded_with, ui_language::t};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Saver,
    Balanced,
    Performance,
}

pub const MODES: [Mode; 3] = [Mode::Saver, Mode::Balanced, Mode::Performance];

impl Mode {
    fn id(self) -> &'static str {
        match self {
            Self::Saver => "power-saver",
            Self::Balanced => "balanced",
            Self::Performance => "performance",
        }
    }

    fn from_id(id: &str) -> Option<Self> {
        MODES.into_iter().find(|mode| mode.id() == id)
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::Saver => t("Power saver"),
            Self::Balanced => t("Balanced"),
            Self::Performance => t("Performance"),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PowerMode {
    Loading,
    /// No power-profiles service, or one without a mode known here.
    Unavailable,
    Ready {
        active: Mode,
        /// Which of [`MODES`] this machine supports.
        offered: [bool; 3],
    },
}

impl PowerMode {
    pub fn active(self) -> Option<Mode> {
        match self {
            Self::Ready { active, .. } => Some(active),
            _ => None,
        }
    }

    /// The supported modes, from saving to fast.
    pub fn offered(self) -> impl Iterator<Item = Mode> {
        let offered = match self {
            Self::Ready { offered, .. } => offered,
            _ => [false; 3],
        };
        MODES
            .into_iter()
            .zip(offered)
            .filter_map(|(mode, yes)| yes.then_some(mode))
    }

    /// What one press on a tile changes to; `None` when there is no choice.
    pub fn next(self) -> Option<Mode> {
        let active = self.active()?;
        let modes: Vec<Mode> = self.offered().collect();
        let at = modes.iter().position(|&mode| mode == active)?;
        (modes.len() > 1).then(|| modes[(at + 1) % modes.len()])
    }

    /// The state line of a tile.
    pub fn text(self) -> &'static str {
        match self {
            Self::Loading => t("Loading..."),
            Self::Unavailable => t("Unavailable"),
            Self::Ready { active, .. } => active.label(),
        }
    }
}

const NAME: &str = "net.hadess.PowerProfiles";
const PATH: &str = "/net/hadess/PowerProfiles";

/// Two lines of `busctl --json=short`: the active profile, then all profiles.
fn parse(output: &str) -> PowerMode {
    let mut lines = output
        .lines()
        .filter_map(|line| serde_json::from_str::<serde_json::Value>(line).ok());
    let active = lines
        .next()
        .and_then(|value| Mode::from_id(value["data"].as_str()?));
    let listed = lines.next();
    let Some(active) = active else {
        return PowerMode::Unavailable;
    };
    let profiles = listed.as_ref().and_then(|value| value["data"].as_array());
    let offered = MODES.map(|mode| {
        mode == active
            || profiles.is_some_and(|all| {
                all.iter()
                    .any(|entry| entry["Profile"]["data"].as_str() == Some(mode.id()))
            })
    });
    PowerMode::Ready { active, offered }
}

/// Blocking; worker threads only.
pub fn read() -> PowerMode {
    let arguments = [
        "--system",
        "--json=short",
        "get-property",
        NAME,
        PATH,
        NAME,
        "ActiveProfile",
        "Profiles",
    ];
    match spawn_bounded_with("busctl", &arguments, true, 8192, 3000) {
        Some((true, text)) => parse(&text),
        _ => PowerMode::Unavailable,
    }
}

/// Blocking; worker threads only. Returns what is really active afterwards.
/// It never asks for a password: a refused change just leaves the mode as it is.
pub fn set(mode: Mode) -> PowerMode {
    let arguments = [
        "--system",
        "--allow-interactive-authorization=no",
        "set-property",
        NAME,
        PATH,
        NAME,
        "ActiveProfile",
        "s",
        mode.id(),
    ];
    let _ = spawn_bounded_with("busctl", &arguments, false, 256, 3000);
    read()
}

#[cfg(test)]
pub mod tests {
    use super::*;

    pub const ALL: PowerMode = PowerMode::Ready {
        active: Mode::Balanced,
        offered: [true; 3],
    };

    #[test]
    fn reads_the_active_and_the_supported_profiles() {
        let text = concat!(
            r#"{"type":"s","data":"balanced"}"#,
            "\n",
            r#"{"type":"aa{sv}","data":[{"Profile":{"type":"s","data":"power-saver"}},"#,
            r#"{"Profile":{"type":"s","data":"balanced"}}]}"#,
            "\n"
        );
        let state = parse(text);
        assert_eq!(
            state,
            PowerMode::Ready {
                active: Mode::Balanced,
                offered: [true, true, false]
            }
        );
        assert_eq!(state.next(), Some(Mode::Saver));
    }

    #[test]
    fn a_missing_service_is_unavailable_and_not_a_mode() {
        for text in ["", "no such service", r#"{"type":"s","data":"turbo"}"#] {
            assert_eq!(parse(text), PowerMode::Unavailable, "{text:?}");
        }
        assert_eq!(PowerMode::Unavailable.next(), None);
        assert_eq!(PowerMode::Loading.next(), None);
    }

    #[test]
    fn a_press_goes_through_every_supported_mode() {
        let mut state = ALL;
        let mut seen = Vec::new();
        for _ in 0..3 {
            let next = state.next().unwrap();
            seen.push(next);
            state = PowerMode::Ready {
                active: next,
                offered: [true; 3],
            };
        }
        assert_eq!(seen, [Mode::Performance, Mode::Saver, Mode::Balanced]);
        let only = PowerMode::Ready {
            active: Mode::Balanced,
            offered: [false, true, false],
        };
        assert_eq!(only.next(), None, "one mode leaves nothing to choose");
    }
}
