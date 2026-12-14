//! In-process event-driven UPower battery and UDisks2 removable-drive watchers
//! for the Rust session supervisor (`riceplate-native --supervise-session`).

use std::{
    collections::{BTreeMap, HashMap, HashSet},
    fs::{self, OpenOptions},
    io::{BufRead, BufReader, Write},
    os::unix::{
        fs::{MetadataExt, OpenOptionsExt},
        process::CommandExt,
    },
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{Arc, Mutex},
    thread,
};

use serde::Deserialize;
use serde_json::Value;

use crate::child_lifetime;

pub const DRIVES_STATE_FILE: &str = "ricebowl-removable-drives.json";
const MAX_DRIVES_STATE_BYTES: usize = 16 * 1024;
const MAX_DRIVES_COUNT: usize = 16;

#[derive(Debug, Clone, Deserialize)]
pub struct BatteryWatchConfig {
    pub gdbus: String,
    pub notify_send: String,
    #[serde(default)]
    pub german: bool,
}

#[derive(Debug, Clone, Deserialize)]
pub struct UdisksWatchConfig {
    pub gdbus: String,
    pub busctl: String,
    pub notify_send: String,
    pub opener_argv: Vec<String>,
    pub runtime_dir: String,
    #[serde(default)]
    pub german: bool,
}

/// Reset signal mask in child processes so a signalfd-blocking supervisor
/// never passes blocked SIGTERM/SIGINT/SIGCHLD to its children.
pub(crate) unsafe fn reset_child_signals(cmd: &mut Command) {
    cmd.pre_exec(|| {
        let mut empty: libc::sigset_t = std::mem::zeroed();
        libc::sigemptyset(&mut empty);
        libc::sigprocmask(libc::SIG_SETMASK, &empty, std::ptr::null_mut());
        Ok(())
    });
}

fn register_pid(pids: &Arc<Mutex<Vec<u32>>>, pid: u32) {
    if let Ok(mut guard) = pids.lock() {
        guard.push(pid);
    }
}

pub(crate) fn parse_warning_levels(line: &str) -> Vec<u32> {
    let mut out = Vec::new();
    let mut rest = line;
    let marker = "'WarningLevel':";
    while let Some(idx) = rest.find(marker) {
        rest = &rest[idx + marker.len()..];
        let trimmed = rest.trim_start();
        if let Some(after) = trimmed.strip_prefix("<uint32") {
            let digits: String = after
                .trim_start()
                .chars()
                .take_while(|c| c.is_ascii_digit())
                .collect();
            if let Ok(val) = digits.parse::<u32>() {
                out.push(val);
            }
        }
    }
    out
}

#[derive(Debug, Default)]
pub(crate) struct BatteryTracker {
    highest: u32,
}

impl BatteryTracker {
    pub fn step(
        &mut self,
        level: u32,
        german: bool,
    ) -> Option<(&'static str, &'static str, &'static str)> {
        if level <= 1 {
            self.highest = 0;
            return None;
        }
        if level > self.highest {
            let msg = match level {
                3 => Some(if german {
                    (
                        "normal",
                        "Akku schwach",
                        "Arbeit speichern und Ladegerät anschließen.",
                    )
                } else {
                    (
                        "normal",
                        "Battery low",
                        "Save your work and plug in the charger.",
                    )
                }),
                4 => Some(if german {
                    (
                        "critical",
                        "Akku kritisch schwach",
                        "Jetzt Ladegerät anschließen; der Computer schaltet sich bald aus.",
                    )
                } else {
                    (
                        "critical",
                        "Battery critically low",
                        "Plug in the charger now; the computer may shut down soon.",
                    )
                }),
                5 => Some(if german {
                    (
                        "critical",
                        "Akku fast leer",
                        "Der Computer hält gleich an; Arbeit jetzt speichern.",
                    )
                } else {
                    (
                        "critical",
                        "Battery almost empty",
                        "The computer is about to stop; save your work.",
                    )
                }),
                _ => None,
            };
            if let Some(m) = msg {
                self.highest = level;
                return Some(m);
            }
        }
        None
    }
}

pub fn spawn_battery_watch(cfg: BatteryWatchConfig, child_pids: Arc<Mutex<Vec<u32>>>) {
    thread::spawn(move || {
        let mut cmd = Command::new(&cfg.gdbus);
        cmd.args([
            "monitor",
            "--system",
            "--dest",
            "org.freedesktop.UPower",
            "--object-path",
            "/org/freedesktop/UPower/devices/DisplayDevice",
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
        child_lifetime::die_with_parent(&mut cmd);
        unsafe { reset_child_signals(&mut cmd) };
        let Ok(mut child) = cmd.spawn() else {
            return;
        };
        register_pid(&child_pids, child.id());
        let Some(stdout) = child.stdout.take() else {
            let _ = child.kill();
            let _ = child.wait();
            return;
        };
        let mut tracker = BatteryTracker::default();
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            for level in parse_warning_levels(&line) {
                if let Some((urgency, title, body)) = tracker.step(level, cfg.german) {
                    let mut n = Command::new(&cfg.notify_send);
                    n.args([
                        "--app-name=RiceBowl",
                        &format!("--urgency={urgency}"),
                        "--icon=battery-caution",
                        title,
                        body,
                    ])
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null());
                    unsafe { reset_child_signals(&mut n) };
                    let _ = n.status();
                }
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    });
}

// --- UDisks2 removable-drive watcher ---

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Volume {
    pub path: String,
    pub label: String,
    pub size: u64,
    pub drive: String,
    pub mountpoints: Vec<String>,
}

pub trait UdisksBus {
    fn get_all(&self, path: &str, interface: &str) -> Result<BTreeMap<String, Value>, String>;
    fn call(&self, path: &str, interface: &str, method: &str) -> Result<Vec<Value>, String>;
    fn list_block_paths(&self) -> Vec<String>;
}

pub fn valid_block_path(path: &str) -> bool {
    let Some(rest) = path.strip_prefix("/org/freedesktop/UDisks2/block_devices/") else {
        return false;
    };
    !rest.is_empty()
        && rest.len() <= 64
        && rest.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_')
}

fn decode_busctl_plain(val: &Value) -> Value {
    if let Value::Object(map) = val {
        if map.len() == 2 && map.contains_key("type") && map.contains_key("data") {
            let ty = map.get("type").and_then(|v| v.as_str()).unwrap_or("");
            let inner = decode_busctl_plain(map.get("data").unwrap_or(&Value::Null));
            if ty == "ay" {
                if let Value::Array(arr) = &inner {
                    let bytes: Vec<u8> = arr
                        .iter()
                        .filter_map(|v| v.as_u64().and_then(|n| u8::try_from(n).ok()))
                        .take_while(|&b| b != 0)
                        .collect();
                    return Value::String(String::from_utf8_lossy(&bytes).into_owned());
                }
            } else if ty == "aay" {
                if let Value::Array(arr) = &inner {
                    let strs: Vec<Value> = arr
                        .iter()
                        .map(|item| {
                            if let Value::Array(bytes_arr) = item {
                                let bytes: Vec<u8> = bytes_arr
                                    .iter()
                                    .filter_map(|v| v.as_u64().and_then(|n| u8::try_from(n).ok()))
                                    .take_while(|&b| b != 0)
                                    .collect();
                                Value::String(String::from_utf8_lossy(&bytes).into_owned())
                            } else {
                                item.clone()
                            }
                        })
                        .collect();
                    return Value::Array(strs);
                }
            }
            return inner;
        }
        let mut out = serde_json::Map::new();
        for (k, v) in map {
            out.insert(k.clone(), decode_busctl_plain(v));
        }
        return Value::Object(out);
    }
    if let Value::Array(arr) = val {
        return Value::Array(arr.iter().map(decode_busctl_plain).collect());
    }
    val.clone()
}

struct SystemBus {
    busctl: String,
}

impl SystemBus {
    fn busctl_call(&self, args: &[&str]) -> Result<Vec<Value>, String> {
        let mut cmd = Command::new(&self.busctl);
        cmd.args([
            "--system",
            "--json=short",
            "call",
            "org.freedesktop.UDisks2",
        ])
        .args(args)
        .stdin(Stdio::null());
        unsafe { reset_child_signals(&mut cmd) };
        let out = cmd.output().map_err(|e| e.to_string())?;
        if !out.status.success() {
            let err = String::from_utf8_lossy(&out.stderr);
            return Err(err
                .lines()
                .last()
                .unwrap_or("udisks call failed")
                .trim()
                .to_string());
        }
        let parsed: Value = serde_json::from_slice(&out.stdout)
            .map_err(|_| "unreadable udisks reply".to_string())?;
        let data = parsed
            .get("data")
            .ok_or_else(|| "unreadable udisks reply".to_string())?;
        match decode_busctl_plain(data) {
            Value::Array(arr) => Ok(arr),
            _ => Err("unreadable udisks reply".to_string()),
        }
    }
}

impl UdisksBus for SystemBus {
    fn get_all(&self, path: &str, interface: &str) -> Result<BTreeMap<String, Value>, String> {
        let data = self.busctl_call(&[
            path,
            "org.freedesktop.DBus.Properties",
            "GetAll",
            "s",
            interface,
        ])?;
        let Some(Value::Object(map)) = data.into_iter().next() else {
            return Ok(BTreeMap::new());
        };
        Ok(map.into_iter().collect())
    }

    fn call(&self, path: &str, interface: &str, method: &str) -> Result<Vec<Value>, String> {
        self.busctl_call(&[path, interface, method, "a{sv}", "0"])
    }

    fn list_block_paths(&self) -> Vec<String> {
        let Ok(data) = self.busctl_call(&[
            "/org/freedesktop/UDisks2",
            "org.freedesktop.DBus.ObjectManager",
            "GetManagedObjects",
        ]) else {
            return Vec::new();
        };
        let Some(Value::Object(map)) = data.into_iter().next() else {
            return Vec::new();
        };
        let mut paths: Vec<String> = map
            .keys()
            .filter(|k| valid_block_path(k))
            .cloned()
            .collect();
        paths.sort();
        paths
    }
}

pub(crate) fn parse_udisks_signal(line: &str) -> Option<(String, String, bool)> {
    for (needle, kind) in [
        ("ObjectManager.InterfacesAdded (objectpath '", "added"),
        ("ObjectManager.InterfacesRemoved (objectpath '", "removed"),
    ] {
        if let Some(idx) = line.find(needle) {
            let rest = &line[idx + needle.len()..];
            if let Some(end) = rest.find('\'') {
                let path = &rest[..end];
                if valid_block_path(path) {
                    let has_fs = line.contains("org.freedesktop.UDisks2.Filesystem");
                    return Some((kind.to_string(), path.to_string(), has_fs));
                }
            }
        }
    }
    if let Some(idx) = line.find(": org.freedesktop.DBus.Properties.PropertiesChanged ('org.freedesktop.UDisks2.Filesystem',") {
        let before = &line[..idx];
        let path = before.split_whitespace().last().unwrap_or("");
        if valid_block_path(path) {
            return Some(("changed".to_string(), path.to_string(), true));
        }
    }
    None
}

pub(crate) fn describe(bus: &dyn UdisksBus, path: &str, german: bool) -> Option<Volume> {
    let block = bus.get_all(path, "org.freedesktop.UDisks2.Block").ok()?;
    let usage = block.get("IdUsage").and_then(|v| v.as_str()).unwrap_or("");
    let hint_sys = block
        .get("HintSystem")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);
    let hint_ign = block
        .get("HintIgnore")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);
    if usage != "filesystem" || hint_sys || hint_ign {
        return None;
    }
    let drive_path = block
        .get("Drive")
        .and_then(|v| v.as_str())
        .unwrap_or("/")
        .to_string();
    let drive = if drive_path != "/" {
        bus.get_all(&drive_path, "org.freedesktop.UDisks2.Drive")
            .ok()?
    } else {
        BTreeMap::new()
    };
    let removable = drive
        .get("Removable")
        .and_then(|v| v.as_bool())
        .unwrap_or(false);
    let usb = drive.get("ConnectionBus").and_then(|v| v.as_str()) == Some("usb");
    if !removable && !usb {
        return None;
    }
    let fs_map = bus
        .get_all(path, "org.freedesktop.UDisks2.Filesystem")
        .ok()?;
    let id_label = block.get("IdLabel").and_then(|v| v.as_str()).unwrap_or("");
    let model = drive.get("Model").and_then(|v| v.as_str()).unwrap_or("");
    let label = if !id_label.is_empty() {
        id_label.to_string()
    } else if !model.is_empty() {
        model.to_string()
    } else if german {
        "Wechseldatenträger".to_string()
    } else {
        "Removable drive".to_string()
    };
    let size = block.get("Size").and_then(|v| v.as_u64()).unwrap_or(0);
    let mountpoints = fs_map
        .get("MountPoints")
        .and_then(|v| v.as_array())
        .map(|arr| {
            arr.iter()
                .filter_map(|v| v.as_str().filter(|s| !s.is_empty()).map(str::to_string))
                .collect()
        })
        .unwrap_or_default();
    Some(Volume {
        path: path.to_string(),
        label,
        size,
        drive: drive_path,
        mountpoints,
    })
}

pub(crate) fn size_text(size: u64, german: bool) -> String {
    if size == 0 {
        return String::new();
    }
    let mut val = size as f64;
    for unit in ["B", "KB", "MB", "GB", "TB"] {
        if val < 1000.0 || unit == "TB" {
            let raw = if unit != "B" && val < 100.0 {
                let s = format!("{val:.1}");
                s.strip_suffix(".0").unwrap_or(&s).to_string()
            } else {
                format!("{val:.0}")
            };
            let localized = if german { raw.replace('.', ",") } else { raw };
            return format!("{localized} {unit}");
        }
        val /= 1000.0;
    }
    String::new()
}

pub(crate) fn write_mounted_drives_state(
    volumes: &[Volume],
    runtime_dir: &Path,
) -> Option<PathBuf> {
    if !runtime_dir.is_absolute() {
        return None;
    }
    let meta = fs::symlink_metadata(runtime_dir).ok()?;
    if !meta.is_dir() || meta.uid() != unsafe { libc::geteuid() } || (meta.mode() & 0o077) != 0 {
        return None;
    }
    let mut sorted: Vec<&Volume> = volumes
        .iter()
        .filter(|v| {
            !v.mountpoints.is_empty()
                && valid_block_path(&v.path)
                && v.mountpoints[0].starts_with('/')
        })
        .collect();
    sorted.sort_by(|a, b| {
        a.label
            .to_lowercase()
            .cmp(&b.label.to_lowercase())
            .then(a.path.cmp(&b.path))
    });
    sorted.truncate(MAX_DRIVES_COUNT);

    let rows: Vec<Value> = sorted
        .into_iter()
        .map(|v| {
            let label: String = v.label.chars().take(80).collect();
            serde_json::json!({
                "path": v.path,
                "label": label,
                "mountpoint": v.mountpoints[0],
                "size": v.size,
            })
        })
        .collect();
    let payload = format!("{}\n", serde_json::json!({"version": 1, "drives": rows}));
    if payload.len() > MAX_DRIVES_STATE_BYTES {
        return None;
    }
    let target = runtime_dir.join(DRIVES_STATE_FILE);
    let tmp = runtime_dir.join(format!(".ricebowl-drives-{}.tmp", std::process::id()));
    let _ = fs::remove_file(&tmp);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&tmp)
        .ok()?;
    if file.write_all(payload.as_bytes()).is_err() || file.sync_all().is_err() {
        let _ = fs::remove_file(&tmp);
        return None;
    }
    if fs::rename(&tmp, &target).is_err() {
        let _ = fs::remove_file(&tmp);
        return None;
    }
    Some(target)
}

pub(crate) fn open_volume(
    bus: &dyn UdisksBus,
    vol: &Volume,
    german: bool,
    opener: &dyn Fn(&str),
) -> Result<String, String> {
    let current = describe(bus, &vol.path, german);
    let mountpoints = current
        .as_ref()
        .map(|c| &c.mountpoints)
        .unwrap_or(&vol.mountpoints);
    let point = if let Some(first) = mountpoints.first() {
        first.clone()
    } else {
        let res = bus.call(&vol.path, "org.freedesktop.UDisks2.Filesystem", "Mount")?;
        res.first()
            .and_then(|v| v.as_str())
            .ok_or_else(|| "Mount returned no path".to_string())?
            .to_string()
    };
    opener(&point);
    Ok(point)
}

pub(crate) fn eject_volume(
    bus: &dyn UdisksBus,
    vol: &Volume,
    german: bool,
) -> Result<String, String> {
    if let Some(cur) = describe(bus, &vol.path, german) {
        if !cur.mountpoints.is_empty() {
            bus.call(&vol.path, "org.freedesktop.UDisks2.Filesystem", "Unmount")?;
        }
    }
    if vol.drive != "/" {
        let drive = bus.get_all(&vol.drive, "org.freedesktop.UDisks2.Drive")?;
        if drive
            .get("Ejectable")
            .and_then(|v| v.as_bool())
            .unwrap_or(false)
        {
            bus.call(&vol.drive, "org.freedesktop.UDisks2.Drive", "Eject")?;
        } else if drive
            .get("CanPowerOff")
            .and_then(|v| v.as_bool())
            .unwrap_or(false)
        {
            bus.call(&vol.drive, "org.freedesktop.UDisks2.Drive", "PowerOff")?;
        }
    }
    Ok(if german {
        format!("{} kann jetzt entfernt werden.", vol.label)
    } else {
        format!("{} can now be removed.", vol.label)
    })
}

pub fn spawn_udisks_watch(cfg: UdisksWatchConfig, child_pids: Arc<Mutex<Vec<u32>>>) {
    thread::spawn(move || {
        let bus = Arc::new(SystemBus {
            busctl: cfg.busctl.clone(),
        });
        let runtime_dir = PathBuf::from(&cfg.runtime_dir);
        let mut mounted: HashMap<String, Volume> = HashMap::new();
        for path in bus.list_block_paths() {
            if let Some(vol) = describe(bus.as_ref(), &path, cfg.german) {
                if !vol.mountpoints.is_empty() {
                    mounted.insert(path, vol);
                }
            }
        }
        let initial_vols: Vec<Volume> = mounted.values().cloned().collect();
        write_mounted_drives_state(&initial_vols, &runtime_dir);

        let mut cmd = Command::new(&cfg.gdbus);
        cmd.args([
            "monitor",
            "--system",
            "--dest",
            "org.freedesktop.UDisks2",
            "--object-path",
            "/org/freedesktop/UDisks2",
        ])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
        child_lifetime::die_with_parent(&mut cmd);
        unsafe { reset_child_signals(&mut cmd) };
        let Ok(mut child): Result<Child, _> = cmd.spawn() else {
            return;
        };
        register_pid(&child_pids, child.id());
        let Some(stdout) = child.stdout.take() else {
            let _ = child.kill();
            let _ = child.wait();
            return;
        };
        let mut seen: HashSet<String> = HashSet::new();
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let Some((kind, path, has_fs)) = parse_udisks_signal(&line) else {
                continue;
            };
            if kind == "removed" {
                seen.remove(&path);
                if mounted.remove(&path).is_some() {
                    let vols: Vec<Volume> = mounted.values().cloned().collect();
                    write_mounted_drives_state(&vols, &runtime_dir);
                }
            } else if kind == "changed" {
                if let Some(vol) =
                    describe(bus.as_ref(), &path, cfg.german).filter(|v| !v.mountpoints.is_empty())
                {
                    if mounted.get(&path) != Some(&vol) {
                        mounted.insert(path, vol);
                        let vols: Vec<Volume> = mounted.values().cloned().collect();
                        write_mounted_drives_state(&vols, &runtime_dir);
                    }
                } else if mounted.remove(&path).is_some() {
                    let vols: Vec<Volume> = mounted.values().cloned().collect();
                    write_mounted_drives_state(&vols, &runtime_dir);
                }
            } else if has_fs && !seen.contains(&path) {
                if let Some(vol) = describe(bus.as_ref(), &path, cfg.german) {
                    seen.insert(path.clone());
                    if !vol.mountpoints.is_empty() {
                        mounted.insert(path, vol.clone());
                        let vols: Vec<Volume> = mounted.values().cloned().collect();
                        write_mounted_drives_state(&vols, &runtime_dir);
                    }
                    let bus_c = Arc::clone(&bus);
                    let cfg_c = cfg.clone();
                    thread::spawn(move || {
                        let sz = size_text(vol.size, cfg_c.german);
                        let body = if sz.is_empty() {
                            vol.label.clone()
                        } else {
                            format!("{} ({sz})", vol.label)
                        };
                        let title = if cfg_c.german {
                            "Wechseldatenträger erkannt"
                        } else {
                            "Removable drive detected"
                        };
                        let act_open = if cfg_c.german {
                            "open=Öffnen"
                        } else {
                            "open=Open"
                        };
                        let act_eject = if cfg_c.german {
                            "eject=Auswerfen"
                        } else {
                            "eject=Eject"
                        };
                        let mut n = Command::new(&cfg_c.notify_send);
                        n.args([
                            "--app-name=RiceBowl",
                            "--icon=drive-removable-media",
                            "--wait",
                            &format!("--action={act_open}"),
                            &format!("--action={act_eject}"),
                            title,
                            &body,
                        ])
                        .stdin(Stdio::null());
                        unsafe { reset_child_signals(&mut n) };
                        let Ok(out) = n.output() else {
                            return;
                        };
                        let choice = String::from_utf8_lossy(&out.stdout).trim().to_string();
                        let res = if choice == "open" {
                            open_volume(bus_c.as_ref(), &vol, cfg_c.german, &|point| {
                                if let Some((prog, rest)) = cfg_c.opener_argv.split_first() {
                                    let mut o = Command::new(prog);
                                    o.args(rest).arg(point).stdin(Stdio::null());
                                    unsafe { reset_child_signals(&mut o) };
                                    if let Ok(c) = o.spawn() {
                                        thread::spawn(move || {
                                            let mut c = c;
                                            let _ = c.wait();
                                        });
                                    }
                                }
                            })
                            .map(|_| None)
                        } else if choice == "eject" {
                            eject_volume(bus_c.as_ref(), &vol, cfg_c.german).map(Some)
                        } else {
                            Ok(None)
                        };
                        let drive_title = if cfg_c.german {
                            "Wechseldatenträger"
                        } else {
                            "Removable drive"
                        };
                        match res {
                            Ok(Some(msg)) => {
                                let mut s = Command::new(&cfg_c.notify_send);
                                s.args([
                                    "--app-name=RiceBowl",
                                    "--icon=drive-removable-media",
                                    drive_title,
                                    &msg,
                                ])
                                .stdin(Stdio::null());
                                unsafe { reset_child_signals(&mut s) };
                                let _ = s.status();
                            }
                            Err(err) => {
                                let msg = if cfg_c.german {
                                    if choice == "open" {
                                        format!("Öffnen fehlgeschlagen: {err}")
                                    } else {
                                        format!("Auswerfen fehlgeschlagen: {err}")
                                    }
                                } else if choice == "open" {
                                    format!("Open failed: {err}")
                                } else {
                                    format!("Eject failed: {err}")
                                };
                                let mut s = Command::new(&cfg_c.notify_send);
                                s.args([
                                    "--app-name=RiceBowl",
                                    "--icon=drive-removable-media",
                                    drive_title,
                                    &msg,
                                ])
                                .stdin(Stdio::null());
                                unsafe { reset_child_signals(&mut s) };
                                let _ = s.status();
                            }
                            Ok(None) => {}
                        }
                    });
                }
            }
        }
        let _ = child.kill();
        let _ = child.wait();
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::DirBuilderExt;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn battery_tracker_escalates_once_and_rearms() {
        let mut t = BatteryTracker::default();
        assert_eq!(t.step(2, false), None);
        assert_eq!(t.step(3, false).map(|m| m.0), Some("normal"));
        assert_eq!(t.step(3, false), None);
        assert_eq!(t.step(4, true).map(|m| m.1), Some("Akku kritisch schwach"));
        assert_eq!(t.step(1, false), None);
        assert_eq!(t.step(3, false).map(|m| m.0), Some("normal"));
        assert_eq!(
            parse_warning_levels("('WarningLevel': <uint32 4>,)"),
            vec![4]
        );
    }

    #[test]
    fn udisks_signal_parser_and_size_text() {
        let added = "/org/freedesktop/UDisks2: org.freedesktop.DBus.ObjectManager.InterfacesAdded (objectpath '/org/freedesktop/UDisks2/block_devices/sdb1', {'org.freedesktop.UDisks2.Filesystem': {}})";
        assert_eq!(
            parse_udisks_signal(added),
            Some((
                "added".into(),
                "/org/freedesktop/UDisks2/block_devices/sdb1".into(),
                true
            ))
        );
        let changed = "/org/freedesktop/UDisks2/block_devices/sdb1: org.freedesktop.DBus.Properties.PropertiesChanged ('org.freedesktop.UDisks2.Filesystem', {}, [])";
        assert_eq!(
            parse_udisks_signal(changed),
            Some((
                "changed".into(),
                "/org/freedesktop/UDisks2/block_devices/sdb1".into(),
                true
            ))
        );
        assert_eq!(size_text(1_500_000_000, false), "1.5 GB");
        assert_eq!(size_text(1_500_000_000, true), "1,5 GB");
    }

    struct FakeBus {
        blocks: BTreeMap<String, BTreeMap<String, Value>>,
        drives: BTreeMap<String, BTreeMap<String, Value>>,
        fs: BTreeMap<String, BTreeMap<String, Value>>,
        calls: Mutex<Vec<(String, String, String)>>,
    }

    impl UdisksBus for FakeBus {
        fn get_all(&self, path: &str, interface: &str) -> Result<BTreeMap<String, Value>, String> {
            let src = match interface {
                "org.freedesktop.UDisks2.Block" => &self.blocks,
                "org.freedesktop.UDisks2.Drive" => &self.drives,
                "org.freedesktop.UDisks2.Filesystem" => &self.fs,
                _ => return Ok(BTreeMap::new()),
            };
            Ok(src.get(path).cloned().unwrap_or_default())
        }

        fn call(&self, path: &str, interface: &str, method: &str) -> Result<Vec<Value>, String> {
            self.calls
                .lock()
                .unwrap()
                .push((path.into(), interface.into(), method.into()));
            if method == "Mount" {
                Ok(vec![Value::String("/media/usb".into())])
            } else {
                Ok(Vec::new())
            }
        }

        fn list_block_paths(&self) -> Vec<String> {
            self.blocks.keys().cloned().collect()
        }
    }

    #[test]
    fn describe_filters_system_and_writes_private_drives_json() {
        let mut blocks = BTreeMap::new();
        let mut sys_b = BTreeMap::new();
        sys_b.insert("IdUsage".into(), Value::String("filesystem".into()));
        sys_b.insert("HintSystem".into(), Value::Bool(true));
        sys_b.insert(
            "Drive".into(),
            Value::String("/org/freedesktop/UDisks2/drives/d0".into()),
        );
        blocks.insert("/org/freedesktop/UDisks2/block_devices/sda1".into(), sys_b);

        let mut usb_b = BTreeMap::new();
        usb_b.insert("IdUsage".into(), Value::String("filesystem".into()));
        usb_b.insert("IdLabel".into(), Value::String("USBSTICK".into()));
        usb_b.insert("Size".into(), Value::Number(1024.into()));
        usb_b.insert(
            "Drive".into(),
            Value::String("/org/freedesktop/UDisks2/drives/d1".into()),
        );
        blocks.insert("/org/freedesktop/UDisks2/block_devices/sdb1".into(), usb_b);

        let mut drives = BTreeMap::new();
        let mut d1 = BTreeMap::new();
        d1.insert("Removable".into(), Value::Bool(true));
        d1.insert("Ejectable".into(), Value::Bool(true));
        drives.insert("/org/freedesktop/UDisks2/drives/d1".into(), d1);

        let mut fs = BTreeMap::new();
        let mut f1 = BTreeMap::new();
        f1.insert(
            "MountPoints".into(),
            Value::Array(vec![Value::String("/media/usb".into())]),
        );
        fs.insert("/org/freedesktop/UDisks2/block_devices/sdb1".into(), f1);

        let bus = FakeBus {
            blocks,
            drives,
            fs,
            calls: Mutex::new(Vec::new()),
        };
        assert!(describe(&bus, "/org/freedesktop/UDisks2/block_devices/sda1", false).is_none());
        let vol = describe(&bus, "/org/freedesktop/UDisks2/block_devices/sdb1", false).unwrap();
        assert_eq!(vol.label, "USBSTICK");

        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!("rb-drives-{nanos}"));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let written = write_mounted_drives_state(&[vol.clone()], &dir).unwrap();
        let text = fs::read_to_string(&written).unwrap();
        assert!(text.contains("\"USBSTICK\""));
        assert_eq!(
            eject_volume(&bus, &vol, false).unwrap(),
            "USBSTICK can now be removed."
        );
        let _ = fs::remove_dir_all(&dir);
    }
}
