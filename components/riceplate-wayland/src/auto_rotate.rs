//! Opt-in auto-rotate (P1-8, decision O-9: off by default).
//!
//! Event driven, no polling: `monitor-sensor` (the D-Bus client shipped with
//! iio-sensor-proxy, which owns `net.hadess.SensorProxy` and the accelerometer
//! claim) prints a line only when the orientation changes. A worker thread
//! blocks on that pipe and applies `wlr-randr --output <internal> --transform`.
//! Missing tools or sensor are reported as unavailable, never faked, and only
//! the internal panel is ever rotated.
use std::{
    fs::OpenOptions,
    io::{BufRead, BufReader, Read},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    process::{Command, Stdio},
    sync::{
        atomic::{AtomicI32, Ordering},
        Arc,
    },
    thread::JoinHandle,
};

pub const FILE_NAME: &str = "touch.json";
const MAX_BYTES: u64 = 256;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Orientation {
    Normal,
    BottomUp,
    LeftUp,
    RightUp,
}

impl Orientation {
    pub fn from_token(token: &str) -> Option<Self> {
        Some(match token {
            "normal" => Self::Normal,
            "bottom-up" => Self::BottomUp,
            "left-up" => Self::LeftUp,
            "right-up" => Self::RightUp,
            _ => return None,
        })
    }

    /// `wlr-randr --transform` value that keeps the picture upright.
    pub fn transform(self) -> &'static str {
        match self {
            Self::Normal => "normal",
            Self::BottomUp => "180",
            Self::RightUp => "90",
            Self::LeftUp => "270",
        }
    }
}

/// Orientation from one `monitor-sensor` line, e.g.
/// `Accelerometer orientation changed: left-up` or
/// `=== Has accelerometer (orientation: normal)`. `undefined` and every other
/// line yield `None`, so an unknown orientation never rotates the screen.
pub fn parse_line(line: &str) -> Option<Orientation> {
    let line = line.trim();
    let token = if let Some(rest) = line.strip_prefix("Accelerometer orientation changed:") {
        rest.trim()
    } else if line.starts_with("=== Has accelerometer") {
        line.split("orientation:")
            .nth(1)?
            .trim()
            .trim_end_matches(')')
    } else {
        return None;
    };
    Orientation::from_token(token)
}

/// First built-in panel (`eDP-*`, `LVDS-*`, `DSI-*`) in `wlr-randr` output.
pub fn internal_output(wlr_randr: &str) -> Option<String> {
    wlr_randr
        .lines()
        .filter(|l| !l.starts_with(char::is_whitespace))
        .filter_map(|l| l.split_whitespace().next())
        .find(|n| ["eDP", "LVDS", "DSI"].iter().any(|p| n.starts_with(p)))
        .map(str::to_owned)
}

pub fn randr_args(output: &str, orientation: Orientation) -> [&str; 4] {
    ["--output", output, "--transform", orientation.transform()]
}

/// Strict `{"version":1,"auto_rotate":bool}`; anything else means "off".
pub fn parse_prefs(raw: &[u8]) -> bool {
    #[derive(serde::Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Prefs {
        version: u8,
        auto_rotate: bool,
    }
    serde_json::from_slice::<Prefs>(raw).is_ok_and(|p| p.version == 1 && p.auto_rotate)
}

/// Whether the owner enabled auto-rotate. Missing/unsafe/invalid file: off.
pub fn enabled() -> bool {
    let Some(path) = crate::luna_live_prefs::directory().map(|d| d.join(FILE_NAME)) else {
        return false;
    };
    let Ok(file) = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
    else {
        return false;
    };
    let Ok(meta) = file.metadata() else {
        return false;
    };
    // SAFETY: geteuid has no preconditions.
    if !meta.is_file()
        || meta.uid() != unsafe { libc::geteuid() }
        || meta.mode() & 0o077 != 0
        || meta.len() > MAX_BYTES
    {
        return false;
    }
    let mut raw = Vec::new();
    file.take(MAX_BYTES).read_to_end(&mut raw).is_ok() && parse_prefs(&raw)
}

/// Running `monitor-sensor` worker. Dropping it stops it and restores the
/// upright default only if this worker rotated the output.
pub struct Worker {
    pid: Arc<AtomicI32>,
    thread: Option<JoinHandle<()>>,
}

impl Worker {
    pub fn start() -> Option<Self> {
        let mut child =
            match crate::child_lifetime::die_with_parent(&mut Command::new("monitor-sensor"))
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .stdin(Stdio::null())
                .spawn()
            {
                Ok(child) => child,
                Err(error) => {
                    eprintln!("RicePlate: auto-rotate unavailable (monitor-sensor): {error}");
                    return None;
                }
            };
        let pid = Arc::new(AtomicI32::new(child.id() as i32));
        let Some(stdout) = child.stdout.take() else {
            let _ = child.kill();
            return None;
        };
        let thread = std::thread::spawn(move || {
            let mut applied: Option<(String, Orientation)> = None;
            let mut rotated = false;
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                let Some(orientation) = parse_line(&line) else {
                    continue;
                };
                let Some(output) = current_internal_output() else {
                    eprintln!("RicePlate: auto-rotate: no internal display to rotate");
                    continue;
                };
                if applied.as_ref() == Some(&(output.clone(), orientation)) {
                    continue;
                }
                if apply(&output, orientation) {
                    rotated |= orientation != Orientation::Normal;
                    applied = Some((output, orientation));
                }
            }
            if let (true, Some((output, _))) = (rotated, applied) {
                apply(&output, Orientation::Normal);
            }
            let _ = child.wait();
        });
        Some(Self {
            pid,
            thread: Some(thread),
        })
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        let pid = self.pid.swap(0, Ordering::SeqCst);
        if pid > 0 {
            // SAFETY: terminating our own child; EOF then ends the thread.
            unsafe { libc::kill(pid, libc::SIGTERM) };
        }
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn current_internal_output() -> Option<String> {
    let (ok, text) = crate::system_status::spawn_bounded_with("wlr-randr", &[], true, 65536, 3000)?;
    ok.then(|| internal_output(&text)).flatten()
}

fn apply(output: &str, orientation: Orientation) -> bool {
    let args = randr_args(output, orientation);
    matches!(
        crate::system_status::spawn_bounded_with("wlr-randr", &args, false, 256, 3000),
        Some((true, _))
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rotation_mapping_covers_every_orientation() {
        let table = [
            ("normal", "normal"),
            ("bottom-up", "180"),
            ("right-up", "90"),
            ("left-up", "270"),
        ];
        for (token, transform) in table {
            assert_eq!(
                Orientation::from_token(token).unwrap().transform(),
                transform
            );
        }
        assert_eq!(Orientation::from_token("undefined"), None);
        assert_eq!(Orientation::from_token("Normal"), None);
    }

    #[test]
    fn monitor_sensor_lines_parse_and_unknown_never_rotates() {
        assert_eq!(
            parse_line("    Accelerometer orientation changed: left-up\n"),
            Some(Orientation::LeftUp)
        );
        assert_eq!(
            parse_line("=== Has accelerometer (orientation: normal)"),
            Some(Orientation::Normal)
        );
        assert_eq!(
            parse_line("=== Has accelerometer (orientation: undefined)"),
            None
        );
        assert_eq!(
            parse_line("Accelerometer orientation changed: sideways"),
            None
        );
        assert_eq!(
            parse_line("=== Has ambient light sensor (value: 3.0, unit: lux)"),
            None
        );
        assert_eq!(parse_line("=== No accelerometer"), None);
        assert_eq!(parse_line(""), None);
    }

    #[test]
    fn only_the_internal_panel_is_chosen() {
        let text = "HDMI-A-1 \"Dell\"\n  Enabled: yes\neDP-1 \"BOE\"\n  Enabled: yes\n";
        assert_eq!(internal_output(text).as_deref(), Some("eDP-1"));
        assert_eq!(internal_output("DP-2 \"x\"\n  Modes:\n"), None);
        assert_eq!(internal_output("  eDP-1 indented\n"), None);
        assert_eq!(
            randr_args("eDP-1", Orientation::RightUp),
            ["--output", "eDP-1", "--transform", "90"]
        );
    }

    #[test]
    fn prefs_default_off_and_strict() {
        assert!(parse_prefs(br#"{"version":1,"auto_rotate":true}"#));
        assert!(!parse_prefs(br#"{"version":1,"auto_rotate":false}"#));
        for bad in [
            &br#"{"version":2,"auto_rotate":true}"#[..],
            br#"{"version":1,"auto_rotate":1}"#,
            br#"{"version":1,"auto_rotate":true,"x":1}"#,
            br#"{"auto_rotate":true}"#,
            b"",
            b"garbage",
        ] {
            assert!(!parse_prefs(bad), "{bad:?}");
        }
    }
}
