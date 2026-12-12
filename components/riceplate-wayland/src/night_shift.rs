//! Night Shift state for the Meridian Control Center.
//!
//! Real gamma control is done by one wlsunset/gammastep process that the
//! Python side (`ricebowl de night-shift[-toggle]`) starts and stops; this
//! module only asks it, off the UI thread, and parses its one fixed line.
//! Nothing here fakes a state: a missing backend or a failed start is shown
//! as such.

use std::process::{Command, Stdio};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum NightShift {
    Loading,
    /// No wlsunset/gammastep installed.
    Unavailable,
    Off,
    On,
    /// The last read or toggle failed (for example no gamma-control support).
    Failed,
}

/// Parse `Night Shift: on; saved schedule: off; backend: gammastep`.
pub fn parse(line: &str) -> NightShift {
    let mut active = None;
    let mut backend_ok = true;
    for part in line.trim().split(';') {
        let part = part.trim();
        if let Some(value) = part.strip_prefix("Night Shift:") {
            active = match value.trim() {
                "on" => Some(true),
                "off" => Some(false),
                _ => None,
            };
        } else if let Some(value) = part.strip_prefix("backend:") {
            backend_ok = value.trim() != "none";
        }
    }
    match (active, backend_ok) {
        (_, false) => NightShift::Unavailable,
        (Some(true), true) => NightShift::On,
        (Some(false), true) => NightShift::Off,
        (None, true) => NightShift::Failed,
    }
}

fn run(program: &str, action: &str) -> NightShift {
    let output = Command::new(program)
        .args(["de", action])
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .output();
    match output {
        Ok(out) if out.status.success() => parse(&String::from_utf8_lossy(&out.stdout)),
        _ => NightShift::Failed,
    }
}

pub fn read(program: &str) -> NightShift {
    run(program, "night-shift")
}

pub fn toggle(program: &str) -> NightShift {
    match run(program, "night-shift-toggle") {
        // A failed toggle still reports whether the screen is warm now.
        NightShift::Failed => match run(program, "night-shift") {
            NightShift::Unavailable => NightShift::Unavailable,
            _ => NightShift::Failed,
        },
        other => other,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_the_fixed_line() {
        assert_eq!(
            parse("Night Shift: on; saved schedule: custom; backend: gammastep\n"),
            NightShift::On
        );
        assert_eq!(
            parse("Night Shift: off; saved schedule: off; backend: wlsunset"),
            NightShift::Off
        );
    }

    #[test]
    fn missing_backend_is_unavailable_not_off() {
        assert_eq!(
            parse("Night Shift: off; saved schedule: off; backend: none"),
            NightShift::Unavailable
        );
    }

    #[test]
    fn garbage_is_failed() {
        assert_eq!(parse(""), NightShift::Failed);
        assert_eq!(parse("Night Shift: maybe; backend: x"), NightShift::Failed);
    }

    #[test]
    fn a_program_that_cannot_run_is_failed() {
        assert_eq!(read("/nonexistent/ricebowl"), NightShift::Failed);
    }
}
