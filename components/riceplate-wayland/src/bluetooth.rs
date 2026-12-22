//! BlueZ state for the Luna Bluetooth tray icon and card (P1-9), read and
//! written over the system D-Bus through `busctl` (no extra resident daemon,
//! no new dependency). Every call is bounded and runs on a worker thread.
//! A missing `busctl`, a stopped `bluetoothd` or a machine without an adapter
//! each produce their own named state; nothing is ever assumed connected.

use crate::system_status::spawn_bounded_with;
use serde_json::Value;

pub const MAX_DEVICES: usize = 4;
const OUTPUT_LIMIT: usize = 128 * 1024;
const TIMEOUT_MS: u64 = 3000;
/// BlueZ itself gives up on a silent device after about 20 s.
const CONNECT_TIMEOUT_MS: u64 = 25_000;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Device {
    /// D-Bus object path, e.g. `/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF`.
    pub path: String,
    pub name: String,
    pub connected: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Adapter {
    /// D-Bus object path, e.g. `/org/bluez/hci0`.
    pub path: String,
    pub powered: bool,
    /// Connected devices only (at most [`MAX_DEVICES`]).
    pub devices: Vec<Device>,
    /// Connected devices beyond [`MAX_DEVICES`].
    pub more: usize,
    /// Paired devices that are not connected (at most [`MAX_DEVICES`]).
    pub known: Vec<Device>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum State {
    /// A read is in flight (card just opened).
    Loading,
    /// Why there is nothing to show: no service, no adapter, no `busctl`.
    Unavailable(String),
    Ready(Adapter),
}

impl State {
    /// The tray icon exists only while a real adapter does.
    pub fn present(&self) -> bool {
        matches!(self, Self::Ready(_))
    }

    pub fn powered(&self) -> Option<bool> {
        match self {
            Self::Ready(adapter) => Some(adapter.powered),
            _ => None,
        }
    }
}

fn property<'a>(object: &'a Value, interface: &str, name: &str) -> Option<&'a Value> {
    object.get(interface)?.get(name)?.get("data")
}

fn clean(text: &str) -> String {
    text.chars()
        .filter(|c| !c.is_control())
        .take(36)
        .collect::<String>()
        .trim()
        .to_owned()
}

/// `busctl --json=short call ... GetManagedObjects` output -> state.
pub fn parse_managed_objects(json: &str) -> State {
    let Ok(root) = serde_json::from_str::<Value>(json) else {
        return State::Unavailable(
            crate::ui_language::t("Bluetooth service answered unreadably").into(),
        );
    };
    let Some(objects) = root
        .get("data")
        .and_then(|data| data.get(0))
        .and_then(Value::as_object)
    else {
        return State::Unavailable(
            crate::ui_language::t("Bluetooth service answered unreadably").into(),
        );
    };
    let mut paths: Vec<&String> = objects.keys().collect();
    paths.sort();
    let Some(path) = paths
        .iter()
        .find(|path| objects[**path].get("org.bluez.Adapter1").is_some())
    else {
        return State::Unavailable(crate::ui_language::t("No Bluetooth adapter found").into());
    };
    let adapter_object = &objects[*path];
    let powered = property(adapter_object, "org.bluez.Adapter1", "Powered")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let prefix = format!("{path}/");
    let mut connected = Vec::new();
    let mut known = Vec::new();
    for device_path in &paths {
        if !device_path.starts_with(&prefix) {
            continue;
        }
        let object = &objects[*device_path];
        let flag = |name| {
            property(object, "org.bluez.Device1", name).and_then(Value::as_bool) == Some(true)
        };
        let list = match (flag("Connected"), flag("Paired")) {
            (true, _) => &mut connected,
            (false, true) => &mut known,
            (false, false) => continue,
        };
        let name = ["Alias", "Name", "Address"]
            .iter()
            .filter_map(|key| property(object, "org.bluez.Device1", key))
            .filter_map(Value::as_str)
            .map(clean)
            .find(|text| !text.is_empty())
            .unwrap_or_else(|| crate::ui_language::t("Unnamed device").into());
        list.push(Device {
            path: (*device_path).clone(),
            name,
            connected: flag("Connected"),
        });
    }
    let more = connected.len().saturating_sub(MAX_DEVICES);
    connected.truncate(MAX_DEVICES);
    known.truncate(MAX_DEVICES);
    State::Ready(Adapter {
        path: (*path).clone(),
        powered,
        devices: connected,
        more,
        known,
    })
}

/// Blocking; worker threads only.
pub fn read() -> State {
    let output = spawn_bounded_with(
        "busctl",
        &[
            "--system",
            "--json=short",
            "call",
            "org.bluez",
            "/",
            "org.freedesktop.DBus.ObjectManager",
            "GetManagedObjects",
        ],
        true,
        OUTPUT_LIMIT,
        TIMEOUT_MS,
    );
    match output {
        None => State::Unavailable("busctl (systemd) is not installed".into()),
        Some((false, _)) => State::Unavailable(
            crate::ui_language::t("Bluetooth service (bluetoothd) not running").into(),
        ),
        Some((true, json)) => with_soft_block(parse_managed_objects(&json), soft_blocked()),
    }
}

/// Path shown for a radio that rfkill switched off: BlueZ then has no adapter
/// object at all, but the user may still turn it on.
pub const BLOCKED_PATH: &str = "/org/bluez/rfkill";

/// An adapterless BlueZ with a soft-blocked radio is "off", not "unavailable".
fn with_soft_block(state: State, soft_blocked: bool) -> State {
    match state {
        State::Unavailable(_) if soft_blocked => State::Ready(Adapter {
            path: BLOCKED_PATH.into(),
            powered: false,
            devices: Vec::new(),
            more: 0,
            known: Vec::new(),
        }),
        other => other,
    }
}

/// True when a Bluetooth radio is soft-blocked and none is hard-blocked
/// (a hardware switch cannot be undone from here).
fn soft_blocked() -> bool {
    let Ok(entries) = std::fs::read_dir("/sys/class/rfkill") else {
        return false;
    };
    let mut soft = false;
    for entry in entries.flatten().take(64) {
        let dir = entry.path();
        let read = |name: &str| std::fs::read_to_string(dir.join(name)).unwrap_or_default();
        if read("type").trim() != "bluetooth" {
            continue;
        }
        if read("hard").trim() == "1" {
            return false;
        }
        soft |= read("soft").trim() == "1";
    }
    soft
}

/// Lift the soft block (the seat user owns /dev/rfkill) and wait briefly for
/// BlueZ to publish the adapter again.
fn unblock() -> Result<String, String> {
    match spawn_bounded_with("rfkill", &["unblock", "bluetooth"], false, 256, TIMEOUT_MS) {
        Some((true, _)) => {}
        Some((false, _)) => {
            return Err(crate::ui_language::t("Bluetooth radio could not be unblocked").into())
        }
        None => return Err(crate::ui_language::t("rfkill is not installed").into()),
    }
    // A ThinkPad USB radio re-enumerates in about 2 s after the unblock.
    for _ in 0..40 {
        std::thread::sleep(std::time::Duration::from_millis(150));
        if let State::Ready(adapter) = read() {
            if adapter.path != BLOCKED_PATH {
                return Ok(adapter.path);
            }
        }
    }
    Err(crate::ui_language::t("Bluetooth adapter did not appear after unblocking").into())
}

fn adapter_path_ok(path: &str) -> bool {
    path.starts_with("/org/bluez/hci")
        && !path["/org/bluez/".len()..].contains('/')
        && path
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'/' | b'_'))
}

/// Argv for `busctl set-property ... Powered b <on>`; `None` for a path that
/// is not a BlueZ adapter object.
pub fn set_powered_args(path: &str, on: bool) -> Option<Vec<String>> {
    adapter_path_ok(path).then(|| {
        [
            "--system",
            "set-property",
            "org.bluez",
            path,
            "org.bluez.Adapter1",
            "Powered",
            "b",
            if on { "true" } else { "false" },
        ]
        .map(str::to_owned)
        .to_vec()
    })
}

/// Blocking. `Err` is shown in the card; success is confirmed by the caller
/// re-reading the adapter, never assumed.
pub fn set_powered(path: &str, on: bool) -> Result<(), String> {
    let owned = set_powered_args(path, on)
        .ok_or_else(|| crate::ui_language::t("Not a Bluetooth adapter").to_owned())?;
    let args: Vec<&str> = owned.iter().map(String::as_str).collect();
    match spawn_bounded_with("busctl", &args, false, 256, TIMEOUT_MS) {
        Some((true, _)) => Ok(()),
        Some((false, _)) => Err(if on {
            crate::ui_language::t("Bluetooth could not be turned on (blocked or refused)").into()
        } else {
            crate::ui_language::t("Bluetooth could not be turned off").into()
        }),
        None => Err(crate::ui_language::t("busctl (systemd) is not installed").into()),
    }
}

/// `busctl` arguments that connect or disconnect one paired device; `None` if
/// `path` is not a BlueZ device object.
fn connect_args(path: &str, connect: bool) -> Option<[&str; 6]> {
    let (adapter, device) = path.rsplit_once('/')?;
    let plain = |c: char| c.is_ascii_alphanumeric() || c == '_';
    (adapter_path_ok(adapter) && device.starts_with("dev_") && device.chars().all(plain)).then_some(
        [
            "--system",
            "call",
            "org.bluez",
            path,
            "org.bluez.Device1",
            if connect { "Connect" } else { "Disconnect" },
        ],
    )
}

/// Blocking: connect or disconnect a paired device and return the state read
/// back after, with the error to show when it did not work.
pub fn set_connected(device: &Device, connect: bool) -> (State, Option<String>) {
    let done = connect_args(&device.path, connect)
        .and_then(|args| spawn_bounded_with("busctl", &args, false, 256, CONNECT_TIMEOUT_MS))
        .is_some_and(|(ok, _)| ok);
    let reason = if connect {
        "Could not connect to {}"
    } else {
        "Could not disconnect from {}"
    };
    let error = (!done).then(|| crate::ui_language::tf(reason, &[&device.name]));
    (read(), error)
}

/// Blocking: flip the adapter's power and return the state read back after.
/// Used by the card row and the Bluetooth Fn key; the second value is the
/// error to show when the change was refused or did not take effect.
pub fn toggle() -> (State, Option<String>) {
    let before = read();
    let State::Ready(adapter) = &before else {
        return (before, None);
    };
    let want = !adapter.powered;
    let result = if adapter.path == BLOCKED_PATH {
        unblock().and_then(|path| set_powered(&path, true))
    } else {
        set_powered(&adapter.path, want)
    };
    let after = read();
    let error = match (&result, after.powered()) {
        (Err(reason), _) => Some(reason.clone()),
        (Ok(()), Some(now)) if now != want => {
            Some(crate::ui_language::t("Bluetooth did not change state").into())
        }
        _ => None,
    };
    (after, error)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn prop(kind: &str, data: &str) -> String {
        format!(r#"{{"type":"{kind}","data":{data}}}"#)
    }

    fn fixture() -> String {
        format!(
            r#"{{"type":"a{{oa{{sa{{sv}}}}}}","data":[{{
              "/org/bluez":{{"org.bluez.AgentManager1":{{}}}},
              "/org/bluez/hci0":{{"org.bluez.Adapter1":{{"Powered":{powered}}}}},
              "/org/bluez/hci0/dev_AA":{{"org.bluez.Device1":{{"Alias":{alias},"Connected":{yes},"Paired":{yes}}}}},
              "/org/bluez/hci0/dev_BB":{{"org.bluez.Device1":{{"Alias":{other},"Connected":{no},"Paired":{yes}}}}},
              "/org/bluez/hci0/dev_CC":{{"org.bluez.Device1":{{"Address":{addr},"Connected":{yes}}}}}
            }}]}}"#,
            powered = prop("b", "true"),
            alias = prop("s", r#""WH-1000XM5""#),
            other = prop("s", r#""Paired Mouse""#),
            addr = prop("s", r#""11:22:33:44:55:66""#),
            yes = prop("b", "true"),
            no = prop("b", "false"),
        )
    }

    #[test]
    fn only_connected_devices_are_listed_with_alias_then_address_names() {
        let State::Ready(adapter) = parse_managed_objects(&fixture()) else {
            panic!("fixture has an adapter");
        };
        assert_eq!(adapter.path, "/org/bluez/hci0");
        assert!(adapter.powered);
        let names: Vec<_> = adapter.devices.iter().map(|d| d.name.as_str()).collect();
        assert_eq!(names, ["WH-1000XM5", "11:22:33:44:55:66"]);
        assert_eq!(adapter.more, 0);
    }

    #[test]
    fn no_adapter_or_garbage_is_unavailable_never_ready() {
        let none = r#"{"type":"x","data":[{"/org/bluez":{"org.bluez.AgentManager1":{}}}]}"#;
        assert_eq!(
            parse_managed_objects(none),
            State::Unavailable(crate::ui_language::t("No Bluetooth adapter found").into())
        );
        assert!(matches!(
            parse_managed_objects("not json"),
            State::Unavailable(_)
        ));
        assert!(matches!(
            parse_managed_objects(r#"{"data":[]}"#),
            State::Unavailable(_)
        ));
        assert!(!parse_managed_objects("").present());
    }

    #[test]
    fn paired_devices_out_of_use_are_known_and_only_real_devices_are_called() {
        let State::Ready(adapter) = parse_managed_objects(
            &fixture()
                .replace("{powered}", "true")
                .replace("{yes}", "true"),
        ) else {
            panic!()
        };
        assert!(adapter.known.iter().all(|device| !device.connected));
        assert_eq!(adapter.known.len(), 1);
        let path = adapter.known[0].path.as_str();
        assert_eq!(path, "/org/bluez/hci0/dev_BB");
        assert_eq!(
            connect_args(path, true).unwrap()[3..],
            [path, "org.bluez.Device1", "Connect"]
        );
        assert_eq!(connect_args(path, false).unwrap()[5], "Disconnect");
        for bad in [
            "",
            "/org/bluez/hci0",
            "/org/bluez/hci0/x",
            "/etc/dev_A",
            "/org/bluez/hci0/dev_A;b",
        ] {
            assert!(connect_args(bad, true).is_none(), "{bad}");
        }
    }

    #[test]
    fn a_powered_off_adapter_lists_nothing_and_reports_off() {
        let off = r#"{"type":"x","data":[{"/org/bluez/hci0":{"org.bluez.Adapter1":{"Powered":{"type":"b","data":false}}}}]}"#;
        let state = parse_managed_objects(off);
        assert_eq!(state.powered(), Some(false));
        let State::Ready(adapter) = state else {
            panic!()
        };
        assert!(adapter.devices.is_empty());
    }

    #[test]
    fn device_names_are_sanitised_and_the_list_is_capped() {
        let mut devices = String::new();
        for index in 0..7 {
            devices.push_str(&format!(
                r#","/org/bluez/hci0/dev_{index}":{{"org.bluez.Device1":{{"Alias":{{"type":"s","data":"Dev\u001b[31m{index}"}},"Connected":{{"type":"b","data":true}}}}}}"#
            ));
        }
        let json = format!(
            r#"{{"data":[{{"/org/bluez/hci0":{{"org.bluez.Adapter1":{{"Powered":{{"type":"b","data":true}}}}}}{devices}}}]}}"#
        );
        let State::Ready(adapter) = parse_managed_objects(&json) else {
            panic!()
        };
        assert_eq!(adapter.devices.len(), MAX_DEVICES);
        assert_eq!(adapter.more, 3);
        assert!(adapter
            .devices
            .iter()
            .all(|d| !d.name.chars().any(char::is_control)));
    }

    #[test]
    fn power_writes_only_target_bluez_adapter_objects() {
        let args = set_powered_args("/org/bluez/hci0", false).unwrap();
        assert_eq!(args[3], "/org/bluez/hci0");
        assert_eq!(args.last().unwrap(), "false");
        assert!(set_powered_args("/org/bluez/hci0/dev_AA", true).is_none());
        assert!(set_powered_args("/org/freedesktop/login1", true).is_none());
        assert!(set_powered_args("/org/bluez/hci0; reboot", true).is_none());
        assert!(set_powered_args("-x", true).is_none());
    }

    #[test]
    fn unavailable_states_have_no_power_and_are_not_present() {
        for state in [State::Loading, State::Unavailable("x".into())] {
            assert_eq!(state.powered(), None);
            assert!(!state.present());
        }
    }

    #[test]
    fn a_soft_blocked_radio_is_off_and_switchable() {
        let gone = State::Unavailable("No Bluetooth adapter found".into());
        let State::Ready(adapter) = with_soft_block(gone.clone(), true) else {
            panic!("blocked radio must be offered");
        };
        assert_eq!(
            (adapter.path.as_str(), adapter.powered),
            (BLOCKED_PATH, false)
        );
        assert_eq!(with_soft_block(gone.clone(), false), gone);
        assert!(set_powered_args(BLOCKED_PATH, true).is_none()); // unblock comes first
    }
}
