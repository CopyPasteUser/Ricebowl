//! Bounded, unprivileged NetworkManager/WirePlumber status sampling.
//! These commands run only in an opt-in native session's worker thread.
//! Missing services report unavailable; a recipe never controls arguments.

use std::{
    io::{BufRead, BufReader, ErrorKind, Read, Write},
    os::fd::AsRawFd,
    process::{Child, Command, Stdio},
    sync::mpsc::{self, TrySendError},
    thread,
    time::{Duration, Instant},
};

/// One tray/key/wheel volume step. Finer than the old 5 %: a wheel notch or
/// a menu click moves the master volume by 2 percentage points.
pub const VOLUME_STEP_PERCENT: u32 = 2;

/// `wpctl set-volume` arguments for one step (never above 100 %).
pub fn volume_step_args(up: bool) -> Vec<String> {
    let mut args = vec![
        "set-volume".to_owned(),
        "@DEFAULT_AUDIO_SINK@".to_owned(),
        format!("{VOLUME_STEP_PERCENT}%{}", if up { '+' } else { '-' }),
    ];
    if up {
        args.extend(["--limit".to_owned(), "1.0".to_owned()]);
    }
    args
}

/// Mouse-wheel over the tray volume icon: scrolling up raises the volume,
/// like XP. Pixel-only (touchpad) scroll uses a small dead zone.
pub fn wheel_volume_action(discrete: i32, absolute: f64) -> Option<ControlAction> {
    let direction = if discrete != 0 {
        f64::from(discrete)
    } else if absolute.is_finite() && absolute.abs() >= 1.0 {
        absolute
    } else {
        return None;
    };
    Some(if direction < 0.0 {
        ControlAction::AudioUp
    } else {
        ControlAction::AudioDown
    })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ControlAction {
    WifiToggle,
    BluetoothToggle,
    AudioMute,
    AudioUp,
    AudioDown,
}

impl ControlAction {
    pub fn from_id(id: &str) -> Option<Self> {
        match id {
            "wifi-toggle" => Some(Self::WifiToggle),
            "bluetooth-toggle" => Some(Self::BluetoothToggle),
            "audio-mute" => Some(Self::AudioMute),
            "audio-up" => Some(Self::AudioUp),
            "audio-down" => Some(Self::AudioDown),
            _ => None,
        }
    }

    pub fn apply(self) -> bool {
        let command = match self {
            Self::WifiToggle => {
                let Some(state) = command_output("nmcli", &["--wait", "1", "radio", "wifi"]) else {
                    return false;
                };
                match state.trim() {
                    "enabled" => ("nmcli", vec!["--wait", "3", "radio", "wifi", "off"]),
                    "disabled" => ("nmcli", vec!["--wait", "3", "radio", "wifi", "on"]),
                    _ => return false,
                }
            }
            Self::BluetoothToggle => match crate::bluetooth::read() {
                crate::bluetooth::State::Unavailable(reason) if reason.starts_with("busctl") => {
                    let Some(state) = command_output("bluetoothctl", &["show"]) else {
                        return false;
                    };
                    match BluetoothRadio::parse(&state) {
                        BluetoothRadio::Enabled => ("bluetoothctl", vec!["power", "off"]),
                        BluetoothRadio::Disabled => ("bluetoothctl", vec!["power", "on"]),
                        BluetoothRadio::Unavailable => return false,
                    }
                }
                _ => {
                    let (state, error) = crate::bluetooth::toggle();
                    return error.is_none() && matches!(state, crate::bluetooth::State::Ready(_));
                }
            },
            Self::AudioMute => ("wpctl", vec!["set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]),
            Self::AudioUp | Self::AudioDown => {
                let args = volume_step_args(self == Self::AudioUp);
                let args: Vec<&str> = args.iter().map(String::as_str).collect();
                return command_status("wpctl", &args);
            }
        };
        command_status(command.0, &command.1)
    }

    /// Hardware-owned capability, never inferred from network connectivity.
    pub fn available(self, status: &SystemStatus) -> bool {
        match self {
            Self::WifiToggle => status.wifi != WifiRadio::Unavailable,
            Self::BluetoothToggle => status.bluetooth != BluetoothRadio::Unavailable,
            Self::AudioMute | Self::AudioUp | Self::AudioDown => status.audio != Audio::Unavailable,
        }
    }

    pub fn state_label(self, status: &SystemStatus) -> String {
        match self {
            Self::WifiToggle => status.wifi.label().into(),
            Self::BluetoothToggle => status.bluetooth.label().into(),
            Self::AudioMute => match status.audio {
                Audio::Muted => crate::ui_language::t("Muted").into(),
                Audio::Unavailable => crate::ui_language::t("N/A").into(),
                Audio::Volume(_) => crate::ui_language::t("On").into(),
            },
            Self::AudioUp | Self::AudioDown => status.audio.label(),
        }
    }

    /// A successful subprocess exit alone is not proof of a state transition.
    pub fn verified(self, before: &SystemStatus, after: &SystemStatus, exit_ok: bool) -> bool {
        if !exit_ok || !self.available(before) || !self.available(after) {
            return false;
        }
        match self {
            Self::WifiToggle => before.wifi != after.wifi,
            Self::BluetoothToggle => before.bluetooth != after.bluetooth,
            // A successful mute command must actually toggle the mute bit.
            // A concurrent volume adjustment is not evidence that the mute
            // request took effect, even if the command exited successfully.
            Self::AudioMute => matches!(
                (&before.audio, &after.audio),
                (Audio::Muted, Audio::Volume(_)) | (Audio::Volume(_), Audio::Muted)
            ),
            // Compare the quantity the action changes: the volume level. A
            // sink that stays muted is not a failed volume write, and a
            // write that leaves the level unchanged (or clamps) still is.
            Self::AudioUp | Self::AudioDown => {
                match (before.volume_level(), after.volume_level()) {
                    (Some(first), Some(second)) => {
                        if self == Self::AudioUp {
                            second > first
                        } else {
                            second < first
                        }
                    }
                    _ => false,
                }
            }
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WifiRadio {
    Enabled,
    Disabled,
    Unavailable,
}

impl WifiRadio {
    fn parse(value: &str) -> Self {
        match value.trim() {
            "enabled" => Self::Enabled,
            "disabled" => Self::Disabled,
            _ => Self::Unavailable,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::Enabled => crate::ui_language::t("On"),
            Self::Disabled => crate::ui_language::t("Off"),
            Self::Unavailable => crate::ui_language::t("N/A"),
        }
    }
}

/// Default controller radio power, never the state of a paired device.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BluetoothRadio {
    Enabled,
    Disabled,
    Unavailable,
}

impl BluetoothRadio {
    fn parse(output: &str) -> Self {
        let mut observed = None;
        for line in output.lines().take(64) {
            let Some(value) = line.trim().strip_prefix("Powered:") else {
                continue;
            };
            let state = match value.trim() {
                "yes" => Self::Enabled,
                "no" => Self::Disabled,
                _ => return Self::Unavailable,
            };
            if observed.replace(state).is_some() {
                return Self::Unavailable;
            }
        }
        observed.unwrap_or(Self::Unavailable)
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::Enabled => crate::ui_language::t("On"),
            Self::Disabled => crate::ui_language::t("Off"),
            Self::Unavailable => crate::ui_language::t("N/A"),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Network {
    Global,
    Local,
    Connecting,
    Offline,
    Unavailable,
}

impl Network {
    pub fn label(&self) -> &'static str {
        match self {
            Self::Global => crate::ui_language::t("Net"),
            Self::Local => crate::ui_language::t("Local"),
            Self::Connecting => crate::ui_language::t("Wait"),
            Self::Offline => crate::ui_language::t("Off"),
            Self::Unavailable => crate::ui_language::t("N/A"),
        }
    }

    fn parse(output: &str) -> Self {
        let output = output.trim().to_ascii_lowercase();
        match output.as_str() {
            "connected" | "connected (global)" => Self::Global,
            "connected (site only)" | "connected (local only)" => Self::Local,
            "connecting" => Self::Connecting,
            "disconnected" | "disconnecting" | "asleep" => Self::Offline,
            _ => Self::Unavailable,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Audio {
    Volume(u16),
    Muted,
    Unavailable,
}

impl Audio {
    pub fn label(&self) -> String {
        match self {
            Self::Volume(value) => format!("{value}%"),
            Self::Muted => crate::ui_language::t("Mute").into(),
            Self::Unavailable => crate::ui_language::t("N/A").into(),
        }
    }

    fn parse(output: &str) -> Self {
        match Self::parse_parts(output) {
            Some((_, true)) => Self::Muted,
            Some((level, false)) => Self::Volume(level),
            None => Self::Unavailable,
        }
    }

    /// Volume level in percent and the mute flag, from one validated reading.
    fn parse_parts(output: &str) -> Option<(u16, bool)> {
        let value = output.trim().strip_prefix("Volume: ")?;
        let number = value
            .split_whitespace()
            .next()
            .and_then(|value| value.parse::<f64>().ok())?;
        if !number.is_finite() || !(0.0..=1.5).contains(&number) {
            return None;
        }
        Some(((number * 100.0).round() as u16, value.contains("[MUTED]")))
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SystemStatus {
    pub network: Network,
    pub audio: Audio,
    pub wifi: WifiRadio,
    pub bluetooth: BluetoothRadio,
    /// The remembered level of a muted sink (`Audio::Muted` carries none), so
    /// a volume change while muted can be verified without unmuting.
    pub muted_level: Option<u16>,
}

impl Default for SystemStatus {
    fn default() -> Self {
        Self {
            network: Network::Unavailable,
            audio: Audio::Unavailable,
            wifi: WifiRadio::Unavailable,
            bluetooth: BluetoothRadio::Unavailable,
            muted_level: None,
        }
    }
}

impl SystemStatus {
    /// Volume level in percent, also while the sink is muted.
    pub fn volume_level(&self) -> Option<u16> {
        match self.audio {
            Audio::Volume(level) => Some(level),
            Audio::Muted => self.muted_level,
            Audio::Unavailable => None,
        }
    }

    pub fn read(include_network: bool, include_audio: bool, include_bluetooth: bool) -> Self {
        // One WirePlumber reading yields both the audio state and the level.
        let output = if include_audio {
            command_output("wpctl", &["get-volume", "@DEFAULT_AUDIO_SINK@"])
        } else {
            None
        };
        Self {
            network: if include_network {
                command_output("nmcli", &["--wait", "1", "-t", "-f", "STATE", "general"])
                    .map(|output| Network::parse(&output))
                    .unwrap_or(Network::Unavailable)
            } else {
                Network::Unavailable
            },
            audio: output.as_deref().map_or(Audio::Unavailable, Audio::parse),
            wifi: if include_network {
                command_output("nmcli", &["--wait", "1", "radio", "wifi"])
                    .map(|output| WifiRadio::parse(&output))
                    .unwrap_or(WifiRadio::Unavailable)
            } else {
                WifiRadio::Unavailable
            },
            bluetooth: if include_bluetooth {
                match crate::bluetooth::read() {
                    crate::bluetooth::State::Ready(adapter) if adapter.powered => {
                        BluetoothRadio::Enabled
                    }
                    crate::bluetooth::State::Ready(_) => BluetoothRadio::Disabled,
                    // BlueZ over D-Bus is the source; bluetoothctl only when
                    // busctl itself is missing.
                    crate::bluetooth::State::Unavailable(reason)
                        if reason.starts_with("busctl") =>
                    {
                        command_output("bluetoothctl", &["show"])
                            .map(|output| BluetoothRadio::parse(&output))
                            .unwrap_or(BluetoothRadio::Unavailable)
                    }
                    _ => BluetoothRadio::Unavailable,
                }
            } else {
                BluetoothRadio::Unavailable
            },
            muted_level: output
                .as_deref()
                .and_then(Audio::parse_parts)
                .and_then(|(level, muted)| muted.then_some(level)),
        }
    }
}

/// Only default-output changes can affect the RicePop volume OSD. Ignore
/// sink-input/player chatter, microphone changes and unrelated D-Bus traffic.
fn is_audio_event(line: &str) -> bool {
    let event = line.trim();
    [
        "Event 'change' on sink #",
        "Event 'new' on sink #",
        "Event 'remove' on sink #",
        "Event 'change' on server #",
    ]
    .iter()
    .any(|prefix| event.starts_with(prefix))
}

/// One event-driven PulseAudio-compatibility observer for the native session.
/// The child is killed when RicePlate exits; a bounded one-slot mailbox
/// coalesces rapid slider changes before the real WirePlumber readback.
pub struct AudioWatcher {
    child: Child,
}

impl AudioWatcher {
    /// A disconnected Pulse server can terminate `pactl subscribe` without
    /// bringing down the panel. The owner may start a fresh observer later.
    pub fn running(&mut self) -> bool {
        matches!(self.child.try_wait(), Ok(None))
    }

    pub fn start(callback: impl Fn(SystemStatus) -> bool + Send + 'static) -> Option<Self> {
        let mut child = crate::child_lifetime::die_with_parent(&mut Command::new("pactl"))
            .arg("subscribe")
            .env("LC_ALL", "C")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .ok()?;
        let output = child.stdout.take()?;
        let (events, pending) = mpsc::sync_channel::<()>(1);
        thread::spawn(move || {
            while pending.recv().is_ok() {
                thread::sleep(Duration::from_millis(80));
                if !callback(SystemStatus::read(false, true, false)) {
                    break;
                }
            }
        });
        thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else {
                    break;
                };
                if !is_audio_event(&line) {
                    continue;
                }
                match events.try_send(()) {
                    Ok(()) | Err(TrySendError::Full(())) => {}
                    Err(TrySendError::Disconnected(())) => break,
                }
            }
        });
        Some(Self { child })
    }
}

/// Event-driven BlueZ D-Bus signal observer (`busctl --system monitor` on
/// `org.bluez`). Coalesces rapid property/interface bursts into one readback
/// without polling; child is killed cleanly on drop.
pub struct BluetoothWatcher {
    child: Child,
}

impl BluetoothWatcher {
    pub fn start(
        callback: impl Fn(crate::bluetooth::State) -> bool + Send + 'static,
    ) -> Option<Self> {
        let mut child = crate::child_lifetime::die_with_parent(&mut Command::new("busctl"))
            .args([
                "--system",
                "monitor",
                "--match",
                "type='signal',sender='org.bluez'",
            ])
            .env("LC_ALL", "C")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .ok()?;
        let output = child.stdout.take()?;
        let (events, pending) = mpsc::sync_channel::<()>(1);
        thread::spawn(move || {
            while pending.recv().is_ok() {
                thread::sleep(Duration::from_millis(120));
                if !callback(crate::bluetooth::read()) {
                    break;
                }
            }
        });
        thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else {
                    break;
                };
                if !line.contains("Type=signal") {
                    continue;
                }
                match events.try_send(()) {
                    Ok(()) | Err(TrySendError::Full(())) => {}
                    Err(TrySendError::Disconnected(())) => break,
                }
            }
        });
        Some(Self { child })
    }
}

impl Drop for BluetoothWatcher {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

impl Drop for AudioWatcher {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

fn spawn_bounded(program: &str, args: &[&str], output: bool) -> Option<(bool, String)> {
    spawn_bounded_with(program, args, output, 1024, 4000)
}

/// Absolute master volume for the popup slider (never above 100 %).
pub fn set_volume_percent(percent: u16) -> bool {
    let value = format!("{}%", percent.min(100));
    command_status(
        "wpctl",
        &[
            "set-volume",
            "@DEFAULT_AUDIO_SINK@",
            &value,
            "--limit",
            "1.0",
        ],
    )
}

pub(crate) fn spawn_bounded_with(
    program: &str,
    args: &[&str],
    output: bool,
    max_bytes: usize,
    timeout_ms: u64,
) -> Option<(bool, String)> {
    spawn_bounded_input(program, args, None, output, max_bytes, timeout_ms)
}

/// Like [`spawn_bounded_with`], but feeds `input` to the child's stdin and
/// then closes it. This is the only way secrets reach a child: never argv,
/// never the environment. stderr is discarded so a child can not echo them to
/// a log, and the bytes are not kept past the write (the caller owns them).
/// `input` must fit a pipe buffer (<= 4 KiB) so the write cannot block.
pub(crate) fn spawn_bounded_input(
    program: &str,
    args: &[&str],
    input: Option<&[u8]>,
    output: bool,
    max_bytes: usize,
    timeout_ms: u64,
) -> Option<(bool, String)> {
    run_bounded_input(
        Command::new(program).args(args),
        input,
        output,
        max_bytes,
        timeout_ms,
    )
}

/// [`spawn_bounded_with`] for a command that also needs its environment changed.
pub(crate) fn run_bounded(
    command: &mut Command,
    max_bytes: usize,
    timeout_ms: u64,
) -> Option<(bool, String)> {
    run_bounded_input(command, None, true, max_bytes, timeout_ms)
}

fn run_bounded_input(
    command: &mut Command,
    input: Option<&[u8]>,
    output: bool,
    max_bytes: usize,
    timeout_ms: u64,
) -> Option<(bool, String)> {
    if input.is_some_and(|bytes| bytes.len() > 4096) {
        return None;
    }
    let mut child = command
        .env("LC_ALL", "C")
        .stdin(if input.is_some() {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stdout(if output {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    if let Some(bytes) = input {
        // A child that exits early closes the pipe: EPIPE is ignored here and
        // the exit status reports the failure. Dropping stdin sends EOF.
        if let Some(mut stdin) = child.stdin.take() {
            let _ = stdin.write_all(bytes);
        }
    }
    // Use an O_NONBLOCK pipe rather than a joined reader thread. A command
    // may exit while a descendant still holds its stdout FD; waiting for
    // EOF in a reader.join() can then hang forever despite killing/reaping
    // the original child. The timeout bounds BOTH the child and pipe.
    let mut pipe = child.stdout.take();
    if output && pipe.is_none() {
        let _ = child.kill();
        let _ = child.wait();
        return None;
    }
    if let Some(stdout) = pipe.as_ref() {
        // SAFETY: the descriptor is owned by ChildStdout and stays open
        // until pipe is dropped. F_GETFL/F_SETFL change only its file flags.
        let flags = unsafe { libc::fcntl(stdout.as_raw_fd(), libc::F_GETFL) };
        if flags < 0
            || unsafe { libc::fcntl(stdout.as_raw_fd(), libc::F_SETFL, flags | libc::O_NONBLOCK) }
                < 0
        {
            let _ = child.kill();
            let _ = child.wait();
            return None;
        }
    }
    let started = Instant::now();
    let mut bytes = Vec::new();
    let mut status = None;
    let mut eof = !output;
    loop {
        let mut chunk = [0_u8; 1025];
        let read = pipe.as_mut().map(|stdout| stdout.read(&mut chunk));
        match read {
            Some(Ok(0)) => {
                pipe = None;
                eof = true;
            }
            Some(Ok(len)) => {
                if bytes.len().saturating_add(len) > max_bytes {
                    let _ = child.kill();
                    let _ = child.wait();
                    return None; // Reject oversized state, never truncate it.
                }
                bytes.extend_from_slice(&chunk[..len]);
            }
            Some(Err(error)) if error.kind() == ErrorKind::WouldBlock => {}
            Some(Err(error)) if error.kind() == ErrorKind::Interrupted => continue,
            Some(Err(_)) => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
            None => {}
        }
        if status.is_none() {
            match child.try_wait() {
                Ok(Some(exit)) => status = Some(exit.success()),
                Ok(None) => {}
                Err(_) => {
                    let _ = child.kill();
                    let _ = child.wait();
                    return None;
                }
            }
        }
        if let Some(success) = status {
            if eof {
                return Some((success, String::from_utf8(bytes).ok()?));
            }
        }
        if started.elapsed() >= Duration::from_millis(timeout_ms) {
            if status.is_none() {
                let _ = child.kill();
                let _ = child.wait();
            }
            // Do not wait for pipe EOF from descendants after parent exit.
            return None;
        }
        thread::sleep(Duration::from_millis(15));
    }
}

fn command_output(program: &str, args: &[&str]) -> Option<String> {
    spawn_bounded(program, args, true).and_then(|(success, value)| success.then_some(value))
}

fn command_status(program: &str, args: &[&str]) -> bool {
    spawn_bounded(program, args, false).is_some_and(|(success, _)| success)
}

// ---- output devices (P1-9) ---------------------------------------------------

/// Output devices shown in the volume card. At most this many are listed.
pub const MAX_SINKS: usize = 6;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SinkBackend {
    Wpctl,
    Pactl,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Sink {
    /// wpctl object id (digits) or pactl sink name; passed as one argv entry.
    pub target: String,
    pub label: String,
    pub default: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SinkList {
    Loading,
    Unavailable(String),
    Ready(SinkBackend, Vec<Sink>),
}

/// `wpctl status`: the entries of the "Sinks:" section of the Audio tree.
pub fn parse_wpctl_sinks(output: &str) -> Vec<Sink> {
    let strip = |line: &str| {
        line.trim_start_matches(|c: char| c.is_whitespace() || "│├└─".contains(c))
            .to_owned()
    };
    let mut in_sinks = false;
    let mut sinks = Vec::new();
    for line in output.lines() {
        let heading = line.contains("├─") || line.contains("└─");
        if heading {
            in_sinks = strip(line).trim_end() == "Sinks:";
            continue;
        }
        if !in_sinks {
            continue;
        }
        let rest = strip(line);
        let (default, rest) = match rest.strip_prefix('*') {
            Some(rest) => (true, rest.trim_start()),
            None => (false, rest.as_str()),
        };
        let Some((id, name)) = rest.split_once(". ") else {
            continue;
        };
        if id.is_empty() || !id.bytes().all(|b| b.is_ascii_digit()) {
            continue;
        }
        let name = name.split(" [vol:").next().unwrap_or(name).trim();
        if name.is_empty() {
            continue;
        }
        sinks.push(Sink {
            target: id.to_owned(),
            label: name.chars().take(48).collect(),
            default,
        });
    }
    sinks.truncate(MAX_SINKS);
    sinks
}

/// `pactl --format=json list sinks` plus the default sink's name.
pub fn parse_pactl_sinks(json: &str, default_name: &str) -> Vec<Sink> {
    let Ok(serde_json::Value::Array(items)) = serde_json::from_str::<serde_json::Value>(json)
    else {
        return Vec::new();
    };
    items
        .iter()
        .filter_map(|item| {
            let name = item.get("name")?.as_str()?;
            let label = item
                .get("description")
                .and_then(serde_json::Value::as_str)
                .filter(|text| !text.trim().is_empty())
                .unwrap_or(name);
            Some(Sink {
                target: name.to_owned(),
                label: label.chars().take(48).collect(),
                default: name == default_name.trim(),
            })
        })
        .take(MAX_SINKS)
        .collect()
}

/// Blocking; worker threads only. Real state or a named reason, never a guess.
pub fn read_sinks() -> SinkList {
    if let Some((true, text)) = spawn_bounded_with("wpctl", &["status"], true, 32 * 1024, 3000) {
        return SinkList::Ready(SinkBackend::Wpctl, parse_wpctl_sinks(&text));
    }
    let listed = spawn_bounded_with(
        "pactl",
        &["--format=json", "list", "sinks"],
        true,
        64 * 1024,
        3000,
    );
    if let Some((true, json)) = listed {
        let default = command_output("pactl", &["get-default-sink"]).unwrap_or_default();
        return SinkList::Ready(SinkBackend::Pactl, parse_pactl_sinks(&json, &default));
    }
    SinkList::Unavailable(
        crate::ui_language::t("Audio service (wpctl/pactl) not responding").into(),
    )
}

/// Argv for making `sink` the default output; `None` for an unsafe target.
pub fn set_default_sink_args(
    backend: SinkBackend,
    sink: &Sink,
) -> Option<(&'static str, Vec<String>)> {
    let target = sink.target.as_str();
    if target.is_empty() || target.starts_with('-') || target.chars().any(char::is_control) {
        return None;
    }
    match backend {
        SinkBackend::Wpctl => target
            .bytes()
            .all(|b| b.is_ascii_digit())
            .then(|| ("wpctl", vec!["set-default".to_owned(), target.to_owned()])),
        SinkBackend::Pactl => Some((
            "pactl",
            vec!["set-default-sink".to_owned(), target.to_owned()],
        )),
    }
}

/// Blocking. `Ok` only when the service accepted the change; the caller then
/// re-reads the list so the card shows what the server really holds.
pub fn set_default_sink(backend: SinkBackend, sink: &Sink) -> Result<(), String> {
    let (program, args) = set_default_sink_args(backend, sink)
        .ok_or_else(|| crate::ui_language::t("Output device not selectable").to_owned())?;
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    match spawn_bounded_with(program, &args, false, 256, 3000) {
        Some((true, _)) => Ok(()),
        Some((false, _)) => Err(crate::ui_language::t("Audio service refused the change").into()),
        None => Err(crate::ui_language::t("Audio service not responding").into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn volume_steps_are_finer_than_five_percent_and_never_exceed_full_scale() {
        assert!(VOLUME_STEP_PERCENT < 5);
        assert_eq!(
            volume_step_args(true),
            [
                "set-volume",
                "@DEFAULT_AUDIO_SINK@",
                "2%+",
                "--limit",
                "1.0"
            ]
        );
        assert_eq!(
            volume_step_args(false),
            ["set-volume", "@DEFAULT_AUDIO_SINK@", "2%-"]
        );
    }

    #[test]
    fn wheel_up_raises_and_down_lowers_with_a_touchpad_dead_zone() {
        assert_eq!(wheel_volume_action(-1, -15.0), Some(ControlAction::AudioUp));
        assert_eq!(wheel_volume_action(1, 15.0), Some(ControlAction::AudioDown));
        assert_eq!(wheel_volume_action(0, -12.0), Some(ControlAction::AudioUp));
        assert_eq!(wheel_volume_action(0, 0.4), None);
        assert_eq!(wheel_volume_action(0, f64::NAN), None);
    }

    #[test]
    fn network_cli_states_do_not_fabricate_internet_connectivity() {
        assert_eq!(Network::parse("connected\n"), Network::Global);
        assert_eq!(Network::parse("connected (site only)"), Network::Local);
        assert_eq!(Network::parse("connecting\n"), Network::Connecting);
        assert_eq!(Network::parse("disconnected\n"), Network::Offline);
        assert_eq!(Network::parse("garbage"), Network::Unavailable);
        assert_eq!(Network::Unavailable.label(), "N/A");
    }

    #[test]
    fn pipewire_volume_parsing_bounds_and_mute_are_explicit() {
        assert_eq!(Audio::parse("Volume: 0.58\n"), Audio::Volume(58));
        assert_eq!(Audio::parse("Volume: 0.20 [MUTED]\n"), Audio::Muted);
        assert_eq!(Audio::parse("Volume: 1.15"), Audio::Volume(115));
        for invalid in ["", "Volume: nan", "Volume: -2", "Volume: 12", "garbage"] {
            assert_eq!(Audio::parse(invalid), Audio::Unavailable);
        }
    }

    #[test]
    fn volume_change_while_muted_is_verified_by_level_without_unmuting() {
        assert_eq!(
            Audio::parse_parts("Volume: 0.55 [MUTED]\n"),
            Some((55, true))
        );
        assert_eq!(Audio::parse_parts("Volume: 0.55\n"), Some((55, false)));
        assert_eq!(Audio::parse_parts("Volume: nan"), None);
        let muted = |level| SystemStatus {
            audio: Audio::Muted,
            muted_level: Some(level),
            ..SystemStatus::default()
        };
        assert_eq!(muted(50).volume_level(), Some(50));
        assert_eq!(SystemStatus::default().volume_level(), None);
        // The sink stays muted, the level moved: the write took effect.
        assert!(ControlAction::AudioUp.verified(&muted(50), &muted(55), true));
        assert!(ControlAction::AudioDown.verified(&muted(50), &muted(45), true));
        // Wrong direction, unchanged level (real no-op/clamp), an unknown
        // level or a failed exit are still failures.
        assert!(!ControlAction::AudioUp.verified(&muted(50), &muted(45), true));
        assert!(!ControlAction::AudioDown.verified(&muted(50), &muted(55), true));
        assert!(!ControlAction::AudioUp.verified(&muted(50), &muted(50), true));
        assert!(!ControlAction::AudioUp.verified(&muted(50), &muted(55), false));
        let unknown = SystemStatus {
            audio: Audio::Muted,
            ..SystemStatus::default()
        };
        assert!(!ControlAction::AudioUp.verified(&unknown, &muted(55), true));
        // The same level change across a mute flip is judged by level too,
        // while the mute action itself still needs the mute bit to toggle.
        let audible = SystemStatus {
            audio: Audio::Volume(55),
            ..SystemStatus::default()
        };
        assert!(ControlAction::AudioUp.verified(&muted(50), &audible, true));
        assert!(!ControlAction::AudioMute.verified(&muted(50), &muted(55), true));
        // Implicit unmute is not required, and a muted state stays muted.
        assert_eq!(ControlAction::AudioUp.state_label(&muted(55)), "Mute");
    }

    #[test]
    fn quick_actions_are_fixed_allowlisted_ids() {
        assert_eq!(
            ControlAction::from_id("wifi-toggle"),
            Some(ControlAction::WifiToggle)
        );
        assert_eq!(
            ControlAction::from_id("bluetooth-toggle"),
            Some(ControlAction::BluetoothToggle)
        );
        assert_eq!(
            ControlAction::from_id("audio-mute"),
            Some(ControlAction::AudioMute)
        );
        assert_eq!(
            ControlAction::from_id("audio-up"),
            Some(ControlAction::AudioUp)
        );
        assert_eq!(
            ControlAction::from_id("audio-down"),
            Some(ControlAction::AudioDown)
        );
        for invalid in [
            "",
            "terminal",
            "wifi off",
            "../../nmcli",
            "audio-volume 100",
        ] {
            assert_eq!(ControlAction::from_id(invalid), None);
        }
    }

    #[test]
    fn radio_capability_is_independent_from_connectivity_and_readback_is_verified() {
        assert_eq!(WifiRadio::parse("enabled\n"), WifiRadio::Enabled);
        assert_eq!(WifiRadio::parse("disabled\n"), WifiRadio::Disabled);
        assert_eq!(
            WifiRadio::parse("permission denied"),
            WifiRadio::Unavailable
        );
        let mut before = SystemStatus::default();
        before.network = Network::Offline;
        before.wifi = WifiRadio::Enabled;
        assert!(ControlAction::WifiToggle.available(&before));
        assert!(!ControlAction::AudioUp.available(&before));
        let mut after = before.clone();
        after.wifi = WifiRadio::Disabled;
        assert!(ControlAction::WifiToggle.verified(&before, &after, true));
        assert!(!ControlAction::WifiToggle.verified(&before, &before, true));
        assert!(!ControlAction::WifiToggle.verified(&before, &after, false));
        before.audio = Audio::Volume(55);
        after.audio = Audio::Volume(60);
        assert!(ControlAction::AudioUp.verified(&before, &after, true));
        assert!(!ControlAction::AudioDown.verified(&before, &after, true));
        after.audio = Audio::Muted;
        assert!(ControlAction::AudioMute.verified(&before, &after, true));
        assert!(!ControlAction::AudioUp.verified(&before, &after, true));
        assert_eq!(ControlAction::AudioMute.state_label(&after), "Muted");
        assert!(
            !ControlAction::AudioMute.verified(
                &SystemStatus {
                    audio: Audio::Volume(40),
                    ..before.clone()
                },
                &SystemStatus {
                    audio: Audio::Volume(55),
                    ..after.clone()
                },
                true
            ),
            "a concurrent volume-only change must never confirm a mute"
        );
        assert!(!ControlAction::AudioMute.verified(
            &SystemStatus {
                audio: Audio::Volume(40),
                ..before.clone()
            },
            &SystemStatus {
                audio: Audio::Volume(40),
                ..after.clone()
            },
            true
        ));
        assert!(
            ControlAction::AudioMute.verified(
                &SystemStatus {
                    audio: Audio::Muted,
                    ..before.clone()
                },
                &SystemStatus {
                    audio: Audio::Volume(40),
                    ..after.clone()
                },
                true
            ),
            "unmute must be accepted when a real sink becomes audible"
        );
        assert!(
            !ControlAction::AudioMute.verified(
                &SystemStatus {
                    audio: Audio::Muted,
                    ..before.clone()
                },
                &SystemStatus {
                    audio: Audio::Muted,
                    ..after.clone()
                },
                true
            ),
            "two muted readings must not confirm a change"
        );
    }

    #[test]
    fn bluetooth_requires_explicit_controller_readback_and_verified_transition() {
        assert_eq!(
            BluetoothRadio::parse("Controller AB:CD\n\tPowered: yes\n"),
            BluetoothRadio::Enabled
        );
        assert_eq!(
            BluetoothRadio::parse("Controller AB:CD\n\tPowered: no\n"),
            BluetoothRadio::Disabled
        );
        for value in [
            "",
            "No default controller available",
            "Powered: maybe",
            "Powered: yes\nPowered: no",
            "Powered: yes extra",
        ] {
            assert_eq!(BluetoothRadio::parse(value), BluetoothRadio::Unavailable);
        }
        let mut before = SystemStatus::default();
        before.bluetooth = BluetoothRadio::Enabled;
        assert!(ControlAction::BluetoothToggle.available(&before));
        assert_eq!(ControlAction::BluetoothToggle.state_label(&before), "On");
        let mut after = before.clone();
        after.bluetooth = BluetoothRadio::Disabled;
        assert!(ControlAction::BluetoothToggle.verified(&before, &after, true));
        assert!(!ControlAction::BluetoothToggle.verified(&before, &before, true));
        assert!(!ControlAction::BluetoothToggle.verified(&before, &after, false));
        after.bluetooth = BluetoothRadio::Unavailable;
        assert!(!ControlAction::BluetoothToggle.verified(&before, &after, true));
    }

    #[test]
    fn bounded_worker_drains_pipe_and_rejects_oversized_or_invalid_responses() {
        // Coreutils seq is available on supported Ubuntu/Mint systems. The
        // 10,000-line process writes far more than the pipe and 1 KiB limit:
        // neither partial successful output nor a four-second deadlock is OK.
        assert_eq!(
            spawn_bounded("seq", &["1", "3"], true),
            Some((true, "1\n2\n3\n".into()))
        );
        assert_eq!(spawn_bounded("seq", &["1", "10000"], true), None);
        assert_eq!(
            spawn_bounded("nonexistent-ricebowl-qa-provider", &[], true),
            None
        );
        assert_eq!(
            spawn_bounded("true", &[], false),
            Some((true, String::new()))
        );
    }

    #[test]
    fn bounded_worker_does_not_wait_for_inherited_stdout_after_parent_exits() {
        // A short-lived shell can leave a child with the same pipe open.
        // The former reader.join() waited for that unrelated process to
        // close stdout AFTER the original command had exited.
        // This test-only shell never enters a production command allowlist.
        let started = Instant::now();
        let result = spawn_bounded("sh", &["-c", "printf 'enabled\\n'; sleep 6 & exit 0"], true);
        assert_eq!(result, None, "unclosed inherited stdout must fail closed");
        assert!(
            started.elapsed() < Duration::from_secs(6),
            "an inherited pipe must never bypass the four-second bound"
        );
    }

    #[test]
    fn pulse_events_filter_sinks_not_per_application_streams() {
        assert!(is_audio_event("Event 'change' on sink #3"));
        assert!(is_audio_event("Event 'new' on sink #2"));
        assert!(is_audio_event("Event 'change' on server #0"));
        assert!(!is_audio_event("Event 'change' on sink-input #13"));
        assert!(!is_audio_event("Event 'change' on source #2"));
        assert!(!is_audio_event("Event 'change' on client #4"));
        assert!(!is_audio_event("malicious output"));
    }

    const WPCTL_STATUS: &str = "PipeWire 'pipewire-0' [1.0.5]\n \u{2514}\u{2500} Clients:\n        33. WirePlumber [vol: 1.0]\n\nAudio\n \u{251c}\u{2500} Devices:\n \u{2502}      49. Built-in Audio                      [alsa]\n \u{2502}\n \u{251c}\u{2500} Sinks:\n \u{2502}  *   51. Built-in Audio Analog Stereo        [vol: 0.50]\n \u{2502}      60. HDMI / DisplayPort 1 Output         [vol: 1.00 MUTED]\n \u{2502}\n \u{251c}\u{2500} Sources:\n \u{2502}  *   52. Built-in Audio Analog Stereo        [vol: 1.00]\n \u{2514}\u{2500} Streams:\n";

    #[test]
    fn wpctl_status_yields_only_the_sinks_with_the_default_marked() {
        let sinks = parse_wpctl_sinks(WPCTL_STATUS);
        assert_eq!(sinks.len(), 2, "devices, sources and clients are not sinks");
        assert_eq!(sinks[0].target, "51");
        assert_eq!(sinks[0].label, "Built-in Audio Analog Stereo");
        assert!(sinks[0].default && !sinks[1].default);
        assert_eq!(sinks[1].label, "HDMI / DisplayPort 1 Output");
        assert!(parse_wpctl_sinks("").is_empty());
        assert!(parse_wpctl_sinks("Could not connect to PipeWire").is_empty());
    }

    #[test]
    fn pactl_json_marks_the_default_and_prefers_descriptions() {
        let json = r#"[{"index":1,"name":"alsa_output.a","description":"Speakers"},
                       {"index":2,"name":"bluez_output.b","description":""},
                       {"index":3,"description":"no name"}]"#;
        let sinks = parse_pactl_sinks(json, "bluez_output.b\n");
        assert_eq!(sinks.len(), 2);
        assert_eq!(sinks[0].label, "Speakers");
        assert!(!sinks[0].default && sinks[1].default);
        assert_eq!(sinks[1].label, "bluez_output.b");
        assert!(parse_pactl_sinks("not json", "x").is_empty());
    }

    #[test]
    fn default_output_switch_only_accepts_safe_targets() {
        let sink = |target: &str| Sink {
            target: target.into(),
            label: String::new(),
            default: false,
        };
        let (program, args) = set_default_sink_args(SinkBackend::Wpctl, &sink("51")).unwrap();
        assert_eq!(
            (program, args),
            ("wpctl", vec!["set-default".into(), "51".into()])
        );
        assert!(set_default_sink_args(SinkBackend::Wpctl, &sink("51; reboot")).is_none());
        assert!(set_default_sink_args(SinkBackend::Wpctl, &sink("-x")).is_none());
        let (program, args) =
            set_default_sink_args(SinkBackend::Pactl, &sink("alsa_output.a")).unwrap();
        assert_eq!(program, "pactl");
        assert_eq!(args[1], "alsa_output.a");
        assert!(set_default_sink_args(SinkBackend::Pactl, &sink("--evil")).is_none());
        assert!(set_default_sink_args(SinkBackend::Pactl, &sink("")).is_none());
    }
}
