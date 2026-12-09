//! Backlight readback and control for RicePop and the Luna volume card.
//! Reads two kernel-provided sysfs integers; it never writes sysfs itself.
//! Changes go through `brightnessctl` or logind's `SetBrightness` (the only
//! unprivileged ways to write a backlight). External changes arrive from the
//! kernel's backlight uevents (netlink, no polling); only the SG3 fixture
//! directory (`RICEBOWL_BACKLIGHT_DIR`), which produces no uevents, polls.

use std::{
    env, fs,
    path::{Path, PathBuf},
};

const SYSFS_CLASS: &str = "/sys/class/backlight";

/// Directory holding one sub-directory per backlight device. Always the
/// kernel's `/sys/class/backlight`, unless `RICEBOWL_BACKLIGHT_DIR` names an
/// absolute directory: a disposable test session has no panel backlight, so
/// the SG3 smoke points this at a private fixture tree. Only the two integer
/// files below it are ever read; nothing is written or executed.
fn class_dir() -> PathBuf {
    match std::env::var_os("RICEBOWL_BACKLIGHT_DIR") {
        Some(value) if PathBuf::from(&value).is_absolute() => PathBuf::from(value),
        _ => PathBuf::from(SYSFS_CLASS),
    }
}

pub struct Watcher {
    name: String,
    brightness: PathBuf,
    maximum: u64,
    last: Option<u16>,
}

fn percentage(current: &str, maximum: u64) -> Option<u16> {
    let value: u64 = current.trim().parse().ok()?;
    (maximum > 0 && value <= maximum).then(|| {
        ((value.saturating_mul(100).saturating_add(maximum / 2)) / maximum).min(100) as u16
    })
}

impl Watcher {
    pub fn detect() -> Option<Self> {
        let mut devices = Vec::new();
        for device in fs::read_dir(class_dir()).ok()?.take(16).flatten() {
            let path = device.path();
            let Ok(raw_maximum) = fs::read_to_string(path.join("max_brightness")) else {
                continue;
            };
            let Ok(maximum) = raw_maximum.trim().parse::<u64>() else {
                continue;
            };
            if maximum == 0 {
                continue;
            }
            let brightness = path.join("brightness");
            if let Ok(current) = fs::read_to_string(&brightness) {
                if let Some(value) = percentage(&current, maximum) {
                    let name = device.file_name().to_string_lossy().into_owned();
                    devices.push((maximum, brightness, value, name));
                }
            }
        }
        // Prefer the actual hardware backlight over legacy ACPI shim devices.
        devices.sort_by_key(|(maximum, _, _, _)| std::cmp::Reverse(*maximum));
        let (maximum, brightness, last, name) = devices.into_iter().next()?;
        Some(Self {
            name,
            brightness,
            maximum,
            last: Some(last),
        })
    }

    /// The level read when the device was detected.
    pub fn level(&self) -> Option<u16> {
        self.last
    }

    pub fn changed(&mut self) -> Option<u16> {
        let now = fs::read_to_string(&self.brightness)
            .ok()
            .and_then(|current| percentage(&current, self.maximum));
        let changed = match (self.last, now) {
            (Some(previous), Some(value)) if previous != value => Some(value),
            _ => None,
        };
        // An unreadable or out-of-range sample says nothing about the level:
        // keep the last VALID reading so the next real change is still shown
        // (and an identical one is not).
        self.last = now.or(self.last);
        changed
    }
}

/// The lowest level a slider or key may set: 0 % turns many panels fully off,
/// leaving a user without a visible screen to undo it.
pub const MIN_PERCENT: u16 = 1;

/// Current level of the best backlight device, `None` without one.
pub fn read_level() -> Option<u16> {
    Watcher::detect().and_then(|watcher| watcher.level())
}

pub fn brightnessctl_args(percent: u16) -> [String; 3] {
    [
        "--class=backlight".to_owned(),
        "set".to_owned(),
        format!("{}%", percent.clamp(MIN_PERCENT, 100)),
    ]
}

/// `busctl` arguments for logind's `Session.SetBrightness(subsystem, name, raw)`.
/// `name` comes from a sysfs directory entry: refuse anything but plain names.
pub fn logind_args(name: &str, maximum: u64, percent: u16) -> Option<Vec<String>> {
    let plain = !name.is_empty()
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.' | b':'))
        && !name.starts_with('-');
    if !plain || maximum == 0 {
        return None;
    }
    let percent = u64::from(percent.clamp(MIN_PERCENT, 100));
    let raw = (maximum * percent).div_ceil(100).clamp(1, maximum);
    Some(
        [
            "--system",
            "call",
            "org.freedesktop.login1",
            "/org/freedesktop/login1/session/auto",
            "org.freedesktop.login1.Session",
            "SetBrightness",
            "ssu",
            "backlight",
            name,
            &raw.to_string(),
        ]
        .map(str::to_owned)
        .to_vec(),
    )
}

/// Blocking; worker threads only. Tries `brightnessctl`, then logind.
pub fn set_percent(percent: u16) -> Result<(), String> {
    let watcher = Watcher::detect().ok_or_else(|| "No backlight device".to_owned())?;
    let owned = brightnessctl_args(percent);
    let args: Vec<&str> = owned.iter().map(String::as_str).collect();
    let first = crate::system_status::spawn_bounded_with("brightnessctl", &args, false, 256, 3000);
    if first.is_some_and(|(ok, _)| ok) {
        return Ok(());
    }
    let logind = logind_args(&watcher.name, watcher.maximum, percent)
        .ok_or_else(|| "Backlight device name not usable".to_owned())?;
    let args: Vec<&str> = logind.iter().map(String::as_str).collect();
    match crate::system_status::spawn_bounded_with("busctl", &args, false, 256, 3000) {
        Some((true, _)) => Ok(()),
        Some((false, _)) => Err("Brightness change refused by the system".into()),
        None => Err("Neither brightnessctl nor logind could set brightness".into()),
    }
}

/// Real keyboard backlight device under `/sys/class/leds/*kbd_backlight*` (M6).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct KbdBacklight {
    pub name: String,
    pub level: u16,
    pub maximum: u64,
}

fn kbd_class_dir() -> PathBuf {
    env::var_os("RICEBOWL_KBD_BACKLIGHT_DIR")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .unwrap_or_else(|| PathBuf::from("/sys/class/leds"))
}

fn has_kbd_write_tool() -> bool {
    let Some(paths) = env::var_os("PATH") else {
        return false;
    };
    for dir in env::split_paths(&paths) {
        for tool in ["brightnessctl", "busctl"] {
            let cand = dir.join(tool);
            if cand.is_file() {
                return true;
            }
        }
    }
    false
}

fn valid_device_name(name: &str) -> bool {
    !name.is_empty()
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.' | b':'))
        && !name.starts_with('-')
}

/// Detect a real keyboard backlight LED (`*kbd_backlight*`) ONLY when a real
/// write tool (`brightnessctl` or `busctl`) is also available (M6).
pub fn detect_kbd_backlight() -> Option<KbdBacklight> {
    if !has_kbd_write_tool() {
        return None;
    }
    detect_kbd_backlight_in(&kbd_class_dir())
}

pub fn detect_kbd_backlight_in(root: &Path) -> Option<KbdBacklight> {
    let entries = fs::read_dir(root).ok()?;
    let mut best: Option<KbdBacklight> = None;
    for entry in entries.flatten().take(64) {
        let name = entry.file_name().to_string_lossy().into_owned();
        if !name.contains("kbd_backlight") || !valid_device_name(&name) {
            continue;
        }
        let dir = entry.path();
        let Some(maximum) = fs::read_to_string(dir.join("max_brightness"))
            .ok()
            .and_then(|s| s.trim().parse::<u64>().ok())
            .filter(|&m| m > 0)
        else {
            continue;
        };
        let Some(level) = fs::read_to_string(dir.join("brightness"))
            .ok()
            .and_then(|s| percentage(&s, maximum))
        else {
            continue;
        };
        if best.as_ref().is_none_or(|prev| maximum > prev.maximum) {
            best = Some(KbdBacklight {
                name,
                level,
                maximum,
            });
        }
    }
    best
}

pub fn kbd_brightnessctl_args(name: &str, percent: u16) -> Option<[String; 4]> {
    if !valid_device_name(name) {
        return None;
    }
    Some([
        "--class=leds".to_owned(),
        format!("--device={name}"),
        "set".to_owned(),
        format!("{}%", percent.min(100)),
    ])
}

pub fn kbd_logind_args(name: &str, maximum: u64, percent: u16) -> Option<Vec<String>> {
    if !valid_device_name(name) || maximum == 0 {
        return None;
    }
    let pct = u64::from(percent.min(100));
    let raw = if pct == 0 {
        0
    } else {
        (maximum * pct).div_ceil(100).clamp(1, maximum)
    };
    Some(
        [
            "--system",
            "call",
            "org.freedesktop.login1",
            "/org/freedesktop/login1/session/auto",
            "org.freedesktop.login1.Session",
            "SetBrightness",
            "ssu",
            "leds",
            name,
            &raw.to_string(),
        ]
        .map(str::to_owned)
        .to_vec(),
    )
}

/// Blocking; worker threads only. Allows 0% (keyboard backlight off).
pub fn set_kbd_percent(percent: u16) -> bool {
    let Some(kbd) = detect_kbd_backlight_in(&kbd_class_dir()) else {
        return false;
    };
    if let Some(owned) = kbd_brightnessctl_args(&kbd.name, percent) {
        let args: Vec<&str> = owned.iter().map(String::as_str).collect();
        if crate::system_status::spawn_bounded_with("brightnessctl", &args, false, 256, 3000)
            .is_some_and(|(ok, _)| ok)
        {
            return true;
        }
    }
    let Some(logind) = kbd_logind_args(&kbd.name, kbd.maximum, percent) else {
        return false;
    };
    let args: Vec<&str> = logind.iter().map(String::as_str).collect();
    crate::system_status::spawn_bounded_with("busctl", &args, false, 256, 3000)
        .is_some_and(|(ok, _)| ok)
}

/// True for a kernel uevent datagram about a backlight device. The kernel
/// message is `action@devpath\0KEY=VALUE\0...`; udev's own (re-broadcast)
/// framing starts with `libudev\0`, which this deliberately ignores.
pub fn is_backlight_uevent(datagram: &[u8]) -> bool {
    !datagram.starts_with(b"libudev\0")
        && datagram
            .split(|&byte| byte == 0)
            .any(|field| field == b"SUBSYSTEM=backlight")
}

/// Blocking reader of kernel uevents (NETLINK_KOBJECT_UEVENT group 1). One
/// sleeping thread, no polling: `on_event` runs once per backlight uevent.
pub struct UeventListener {
    fd: libc::c_int,
}

impl UeventListener {
    /// `None` when netlink is unavailable (restricted container) or the
    /// fixture directory is in use: the caller then keeps its slow poll.
    pub fn start(on_event: impl Fn() + Send + 'static) -> Option<Self> {
        if std::env::var_os("RICEBOWL_BACKLIGHT_DIR").is_some() {
            return None;
        }
        // SAFETY: plain socket/bind with a zeroed, fully initialised sockaddr.
        let fd = unsafe {
            libc::socket(
                libc::AF_NETLINK,
                libc::SOCK_RAW | libc::SOCK_CLOEXEC,
                libc::NETLINK_KOBJECT_UEVENT,
            )
        };
        if fd < 0 {
            return None;
        }
        let mut address: libc::sockaddr_nl = unsafe { std::mem::zeroed() };
        address.nl_family = libc::AF_NETLINK as libc::sa_family_t;
        address.nl_groups = 1;
        let bound = unsafe {
            libc::bind(
                fd,
                (&raw const address).cast::<libc::sockaddr>(),
                std::mem::size_of::<libc::sockaddr_nl>() as libc::socklen_t,
            )
        };
        if bound != 0 {
            unsafe { libc::close(fd) };
            return None;
        }
        std::thread::spawn(move || {
            let mut buffer = [0_u8; 8192];
            loop {
                // SAFETY: the buffer outlives the call and the length matches.
                let read = unsafe { libc::recv(fd, buffer.as_mut_ptr().cast(), buffer.len(), 0) };
                if read < 0 {
                    if std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted {
                        continue;
                    }
                    return; // shut down on drop, or the socket failed for good
                }
                if read == 0 {
                    return;
                }
                if is_backlight_uevent(&buffer[..read as usize]) {
                    on_event();
                }
            }
        });
        Some(Self { fd })
    }
}

impl Drop for UeventListener {
    fn drop(&mut self) {
        // shutdown() wakes the blocked recv(); the thread then exits. The fd
        // is intentionally not closed here: the thread may still be using it.
        unsafe {
            libc::shutdown(self.fd, libc::SHUT_RDWR);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn detect_and_change_read_only_the_two_sysfs_integers_of_the_best_device() {
        let root = std::env::temp_dir().join(format!("rb-backlight-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        for (name, maximum, current) in [("acpi_video0", "10", "9"), ("panel", "1000", "250")] {
            let device = root.join(name);
            fs::create_dir_all(&device).unwrap();
            fs::write(device.join("max_brightness"), format!("{maximum}\n")).unwrap();
            fs::write(device.join("brightness"), format!("{current}\n")).unwrap();
        }
        std::env::set_var("RICEBOWL_BACKLIGHT_DIR", &root);
        let mut watcher = Watcher::detect().expect("fixture backlight");
        // The real hardware panel (largest range) wins over the ACPI shim.
        assert_eq!(watcher.last, Some(25));
        assert_eq!(watcher.changed(), None, "no change yet");
        fs::write(root.join("panel/brightness"), "500\n").unwrap();
        assert_eq!(watcher.changed(), Some(50));
        assert_eq!(watcher.changed(), None, "an unchanged level shows nothing");
        fs::write(root.join("panel/brightness"), "junk").unwrap();
        assert_eq!(
            watcher.changed(),
            None,
            "unreadable values never flash an OSD"
        );
        fs::write(root.join("panel/brightness"), "500\n").unwrap();
        assert_eq!(
            watcher.changed(),
            None,
            "the same level after a bad sample is not a change"
        );
        fs::write(root.join("panel/brightness"), "junk").unwrap();
        assert_eq!(watcher.changed(), None);
        fs::write(root.join("panel/brightness"), "600\n").unwrap();
        assert_eq!(
            watcher.changed(),
            Some(60),
            "a real change after a bad sample is still shown"
        );
        std::env::set_var("RICEBOWL_BACKLIGHT_DIR", root.join("missing"));
        assert!(
            Watcher::detect().is_none(),
            "no backlight device means no OSD and no invented level"
        );
        std::env::set_var("RICEBOWL_BACKLIGHT_DIR", "relative/path");
        assert_eq!(class_dir(), PathBuf::from(SYSFS_CLASS));
        std::env::remove_var("RICEBOWL_BACKLIGHT_DIR");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sysfs_brightness_is_validated_and_rounded_without_division_by_zero() {
        assert_eq!(percentage("50\n", 100), Some(50));
        assert_eq!(percentage("5\n", 10), Some(50));
        assert_eq!(percentage("1", 3), Some(33));
        assert_eq!(percentage("0", 100), Some(0));
        for (input, maximum) in [("1", 0), ("6", 5), ("-1", 100), ("a", 100)] {
            assert_eq!(percentage(input, maximum), None);
        }
    }

    #[test]
    fn writers_clamp_to_a_visible_level_and_refuse_unsafe_device_names() {
        assert_eq!(brightnessctl_args(0)[2], "1%");
        assert_eq!(brightnessctl_args(400)[2], "100%");
        let args = logind_args("intel_backlight", 96000, 50).unwrap();
        assert_eq!(args[5], "SetBrightness");
        assert_eq!(args[9], "48000");
        assert_eq!(logind_args("panel", 10, 0).unwrap()[9], "1");
        assert!(logind_args("../x", 10, 5).is_none());
        assert!(logind_args("-evil", 10, 5).is_none());
        assert!(logind_args("", 10, 5).is_none());
        assert!(logind_args("panel", 0, 5).is_none());
    }

    #[test]
    fn only_kernel_backlight_uevents_wake_the_listener() {
        let change = b"change@/devices/pci0000:00/drm/card0/intel_backlight\0ACTION=change\0SUBSYSTEM=backlight\0";
        assert!(is_backlight_uevent(change));
        assert!(!is_backlight_uevent(
            b"add@/devices/x\0ACTION=add\0SUBSYSTEM=usb\0"
        ));
        assert!(!is_backlight_uevent(b"libudev\0SUBSYSTEM=backlight\0"));
        assert!(!is_backlight_uevent(
            b"change@/x\0SUBSYSTEM=backlight-ish\0"
        ));
        assert!(!is_backlight_uevent(b""));
    }

    #[test]
    fn kbd_backlight_detection_and_zero_percent_args() {
        let dir = env::temp_dir().join(format!("riceplate-kbd-bl-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(dir.join("tpacpi::kbd_backlight")).unwrap();
        fs::write(dir.join("tpacpi::kbd_backlight/max_brightness"), "2\n").unwrap();
        fs::write(dir.join("tpacpi::kbd_backlight/brightness"), "1\n").unwrap();
        fs::create_dir_all(dir.join("input0::capslock")).unwrap();
        fs::write(dir.join("input0::capslock/max_brightness"), "1\n").unwrap();
        fs::write(dir.join("input0::capslock/brightness"), "0\n").unwrap();

        let kbd = detect_kbd_backlight_in(&dir).expect("detect kbd backlight");
        assert_eq!(kbd.name, "tpacpi::kbd_backlight");
        assert_eq!(kbd.level, 50);
        assert_eq!(kbd.maximum, 2);
        assert_eq!(kbd_brightnessctl_args(&kbd.name, 0).unwrap()[3], "0%");
        assert_eq!(kbd_logind_args(&kbd.name, 2, 0).unwrap()[9], "0");
        assert_eq!(kbd_logind_args(&kbd.name, 2, 100).unwrap()[9], "2");
        let _ = fs::remove_dir_all(&dir);
    }
}
