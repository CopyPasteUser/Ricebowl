//! Data model of the Luna notification-area card: a view onto the ONE Mako
//! notification host, read when the card opens and after an explicit action.
//!
//! No resident process, no polling and no stored text: the worker is a thread
//! that lives for one `ricebowl de notification-*` call, and the card's state
//! is dropped when the card closes. Every state the user can see is a real
//! outcome of that call: reading, ready, unavailable (no host, no tools) or
//! failed, and Do Not Disturb is shown as unknown whenever Mako was not asked
//! successfully. Display text is a catalog msgid (`ui_language`), translated
//! at the paint/AT-SPI boundary.

use serde_json::Value;

use crate::ricepop::call_cli_raw;

/// Rows of notification text the card shows (the center holds the rest). Two
/// information rows plus the three controls fill the tray menu's five
/// accessible rows exactly (`tray::POPUP_ROWS`), so assistive technology
/// always sees every row.
pub const RECENT_ROWS: usize = 2;
const MAX_ITEM_CHARS: usize = 120;
const MAX_LISTED: usize = 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DndReason {
    /// Mako's mode inventory is only trusted in a full RiceBowl login.
    NoFullSession,
    /// The notification owner is not the RiceBowl-configured Mako.
    HostUnverified,
    /// This Mako's `makoctl` (1.8, a shell script) cannot run without `jq`.
    NeedsJq,
    Unknown,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Dnd {
    On,
    Off,
    Unavailable(DndReason),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Item {
    pub app: String,
    pub summary: String,
}

impl Item {
    pub fn label(&self) -> String {
        match (self.app.is_empty(), self.summary.is_empty()) {
            (true, _) => self.summary.clone(),
            (false, true) => self.app.clone(),
            (false, false) => format!("{}: {}", self.app, self.summary),
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Ready {
    pub owner_pid: u32,
    pub active_count: usize,
    pub history_count: usize,
    /// `false` = this Mako has no history list at all (older than the card's
    /// requirement); distinct from an empty history.
    pub history_supported: bool,
    /// More notifications exist than the bounded bridge listed.
    pub truncated: bool,
    /// Newest active notifications; if none are active, the newest earlier
    /// ones (`recent_active == false`).
    pub recent: Vec<Item>,
    pub recent_active: bool,
    pub dnd: Dnd,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum State {
    Loading,
    /// There is no notification host to ask (msgid of the reason).
    Unavailable(&'static str),
    /// A host exists but this read failed (msgid of the reason).
    Failed(&'static str),
    Ready(Ready),
}

impl State {
    pub fn ready(&self) -> Option<&Ready> {
        match self {
            State::Ready(ready) => Some(ready),
            _ => None,
        }
    }
}

fn clean(text: &str) -> String {
    let flat: String = text
        .chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .collect();
    flat.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .chars()
        .take(MAX_ITEM_CHARS)
        .collect()
}

fn items(value: &Value, field: &str) -> Result<(usize, Vec<Item>), ()> {
    let list = value.get(field).and_then(Value::as_array).ok_or(())?;
    if list.len() > MAX_LISTED {
        return Err(());
    }
    let mut recent = Vec::new();
    for entry in list {
        let id = entry.get("id").and_then(Value::as_u64).ok_or(())?;
        if id == 0 || id > u64::from(u32::MAX) {
            return Err(());
        }
        if recent.len() < RECENT_ROWS {
            let text = |key: &str| entry.get(key).and_then(Value::as_str).map(clean);
            recent.push(Item {
                app: text("app_name").unwrap_or_default(),
                summary: text("summary").unwrap_or_default(),
            });
        }
    }
    Ok((list.len(), recent))
}

fn dnd(value: &Value) -> Dnd {
    let Some(object) = value.get("do_not_disturb").filter(|v| v.is_object()) else {
        return Dnd::Unavailable(DndReason::Unknown);
    };
    if object.get("supported") == Some(&Value::Bool(true)) {
        return match object.get("enabled") {
            Some(Value::Bool(true)) => Dnd::On,
            Some(Value::Bool(false)) => Dnd::Off,
            _ => Dnd::Unavailable(DndReason::Unknown),
        };
    }
    Dnd::Unavailable(match object.get("code").and_then(Value::as_str) {
        Some("dnd_session_unavailable") => DndReason::NoFullSession,
        Some("dnd_host_unverified") => DndReason::HostUnverified,
        Some("dnd_needs_jq") => DndReason::NeedsJq,
        _ => DndReason::Unknown,
    })
}

/// The reason text (msgid) for a bridge error code.
fn read_failure(code: &str) -> State {
    match code {
        "notification_host_unverified" | "dnd_session_unavailable" | "dnd_host_unverified" => {
            State::Unavailable("No RiceBowl notification service found")
        }
        "notifications_unavailable" => State::Unavailable("Notification service is not reachable"),
        "invalid_notification_response" | "ambiguous_notification_id" => {
            State::Failed("Notification service sent unreadable data")
        }
        "notification_host_changed" => State::Failed("Notification service restarted; open again"),
        _ => State::Failed("Notifications could not be read"),
    }
}

fn error_code(value: &Value) -> Option<&str> {
    value.get("error")?.get("code")?.as_str()
}

/// Decode one `notification-card` reply (`success` = the process exit).
pub fn parse(success: bool, raw: &[u8]) -> State {
    let Ok(value) = serde_json::from_slice::<Value>(raw) else {
        return State::Failed("Notifications could not be read");
    };
    if !success || value.get("ok") != Some(&Value::Bool(true)) {
        return read_failure(error_code(&value).unwrap_or(""));
    }
    let owner = value
        .get("owner_pid")
        .and_then(Value::as_u64)
        .filter(|pid| (1..=i32::MAX as u64).contains(pid));
    let (Some(owner), Ok((active_count, active)), Ok((history_count, history))) =
        (owner, items(&value, "active"), items(&value, "history"))
    else {
        return State::Failed("Notification service sent unreadable data");
    };
    let history_supported = value.get("history_supported") != Some(&Value::Bool(false));
    let (recent, recent_active) = if active_count > 0 {
        (active, true)
    } else {
        (history, false)
    };
    State::Ready(Ready {
        owner_pid: owner as u32,
        active_count,
        history_count,
        history_supported,
        truncated: value.get("truncated") == Some(&Value::Bool(true)),
        recent,
        recent_active,
        dnd: dnd(&value),
    })
}

/// Ask the notification host once.
pub fn read() -> State {
    match call_cli_raw(&["de", "notification-card", "--json"], None) {
        Ok((success, raw)) => parse(success, &raw),
        Err(_) => State::Unavailable("RiceBowl command not found"),
    }
}

fn mutation_result(
    outcome: Result<(bool, Vec<u8>), &'static str>,
    confirmed: impl Fn(&Value) -> bool,
    failed: &'static str,
) -> Result<(), &'static str> {
    let (success, raw) = outcome.map_err(|_| failed)?;
    let value: Value = serde_json::from_slice(&raw).map_err(|_| failed)?;
    if success && value.get("ok") == Some(&Value::Bool(true)) && confirmed(&value) {
        return Ok(());
    }
    Err(match error_code(&value) {
        Some("stale_dnd_state") => "Do Not Disturb changed meanwhile; check again",
        Some("notification_host_changed") => "Notification service restarted; open again",
        Some("notification_outcome_unknown" | "dnd_outcome_unknown") => {
            "The change was not confirmed; check again"
        }
        _ => failed,
    })
}

/// Compare-and-set Do Not Disturb to `enable` (the card shows `!enable`).
pub fn set_dnd(enable: bool) -> Result<(), &'static str> {
    let (target, expect) = if enable { ("on", "off") } else { ("off", "on") };
    mutation_result(
        call_cli_raw(
            &[
                "de",
                "notification-dnd",
                "--dnd",
                target,
                "--expect-dnd",
                expect,
                "--json",
            ],
            None,
        ),
        |value| value.get("do_not_disturb") == Some(&Value::Bool(enable)),
        "Do Not Disturb could not be changed",
    )
}

/// Dismiss every active notification of the host the card was read from.
pub fn clear_all(owner_pid: u32) -> Result<(), &'static str> {
    let owner = owner_pid.to_string();
    mutation_result(
        call_cli_raw(
            &[
                "de",
                "notification-clear",
                "--expected-owner-pid",
                &owner,
                "--json",
            ],
            None,
        ),
        |value| value.get("remaining").and_then(Value::as_u64).is_some(),
        "Notifications could not be cleared",
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    fn reply(extra: &str) -> Vec<u8> {
        format!(
            r#"{{"ok":true,"owner_pid":4242,"history_supported":true,"truncated":false,
            "do_not_disturb":{{"supported":true,"enabled":false,"code":null}},{extra}}}"#
        )
        .into_bytes()
    }

    #[test]
    fn ready_card_counts_rows_and_prefers_active_over_history() {
        let raw = reply(
            r#""active":[{"id":3,"summary":"Build\ndone","app_name":"make"},
                         {"id":2,"summary":"Mail","app_name":"geary"}],
               "history":[{"id":1,"summary":"Old","app_name":"x"}]"#,
        );
        let State::Ready(ready) = parse(true, &raw) else {
            panic!("expected a ready card");
        };
        assert_eq!((ready.active_count, ready.history_count), (2, 1));
        assert!(ready.recent_active && ready.history_supported);
        assert_eq!(ready.owner_pid, 4242);
        assert_eq!(ready.recent[0].label(), "make: Build done");
        assert_eq!(ready.dnd, Dnd::Off);

        let State::Ready(earlier) = parse(
            true,
            &reply(r#""active":[],"history":[{"id":1,"summary":"Old","app_name":"x"}]"#),
        ) else {
            panic!("expected a ready card");
        };
        assert!(!earlier.recent_active);
        assert_eq!(earlier.recent[0].label(), "x: Old");
    }

    #[test]
    fn rows_are_bounded_and_text_is_flattened() {
        let many: Vec<String> = (1..=10)
            .map(|id| {
                format!(
                    r#"{{"id":{id},"summary":"{}","app_name":"a"}}"#,
                    "z".repeat(500)
                )
            })
            .collect();
        let raw = reply(&format!(r#""active":[{}],"history":[]"#, many.join(",")));
        let State::Ready(ready) = parse(true, &raw) else {
            panic!("expected a ready card");
        };
        assert_eq!(ready.active_count, 10);
        assert_eq!(ready.recent.len(), RECENT_ROWS);
        assert!(ready.recent[0].summary.chars().count() <= MAX_ITEM_CHARS);
    }

    #[test]
    fn a_mako_without_history_is_not_reported_as_an_empty_history() {
        let raw = String::from_utf8(reply(r#""active":[],"history":[]"#))
            .unwrap()
            .replace(
                r#""history_supported":true"#,
                r#""history_supported":false"#,
            );
        let State::Ready(ready) = parse(true, raw.as_bytes()) else {
            panic!("expected a ready card");
        };
        assert!(!ready.history_supported);
        assert_eq!(ready.history_count, 0);
    }

    #[test]
    fn dnd_is_unknown_unless_mako_answered() {
        for (fragment, expected) in [
            (
                r#"{"supported":false,"enabled":null,"code":"dnd_session_unavailable"}"#,
                Dnd::Unavailable(DndReason::NoFullSession),
            ),
            (
                r#"{"supported":false,"enabled":null,"code":"dnd_host_unverified"}"#,
                Dnd::Unavailable(DndReason::HostUnverified),
            ),
            (
                r#"{"supported":false,"enabled":null,"code":"dnd_needs_jq"}"#,
                Dnd::Unavailable(DndReason::NeedsJq),
            ),
            (
                r#"{"supported":false,"enabled":null,"code":"x"}"#,
                Dnd::Unavailable(DndReason::Unknown),
            ),
            (
                r#"{"supported":true,"enabled":null,"code":null}"#,
                Dnd::Unavailable(DndReason::Unknown),
            ),
            (r#"{"supported":true,"enabled":true,"code":null}"#, Dnd::On),
        ] {
            let raw = format!(
                r#"{{"ok":true,"owner_pid":7,"active":[],"history":[],"do_not_disturb":{fragment}}}"#
            );
            assert_eq!(parse(true, raw.as_bytes()).ready().unwrap().dnd, expected);
        }
        let missing = br#"{"ok":true,"owner_pid":7,"active":[],"history":[]}"#;
        assert_eq!(
            parse(true, missing).ready().unwrap().dnd,
            Dnd::Unavailable(DndReason::Unknown)
        );
    }

    #[test]
    fn failures_name_their_cause_and_never_look_ready() {
        let err = |code: &str| {
            format!(r#"{{"ok":false,"error":{{"code":"{code}","message":"x"}}}}"#).into_bytes()
        };
        assert_eq!(
            parse(false, &err("notification_host_unverified")),
            State::Unavailable("No RiceBowl notification service found")
        );
        assert_eq!(
            parse(false, &err("notifications_unavailable")),
            State::Unavailable("Notification service is not reachable")
        );
        assert_eq!(
            parse(false, &err("invalid_notification_response")),
            State::Failed("Notification service sent unreadable data")
        );
        assert_eq!(
            parse(false, &err("whatever")),
            State::Failed("Notifications could not be read")
        );
        for bad in [
            &b"not json"[..],
            br#"{"ok":true}"#,
            br#"{"ok":true,"owner_pid":0,"active":[],"history":[]}"#,
            br#"{"ok":true,"owner_pid":7,"active":[{"id":0}],"history":[]}"#,
            br#"{"ok":true,"owner_pid":7,"active":"x","history":[]}"#,
        ] {
            assert!(parse(true, bad).ready().is_none(), "{bad:?}");
        }
        // `ok:true` with a failing exit status is not a success either.
        let raw = reply(r#""active":[],"history":[]"#);
        assert!(parse(false, &raw).ready().is_none());
    }

    #[test]
    fn mutations_need_a_confirmed_reply_and_explain_a_stale_state() {
        let confirm = |value: &Value| value.get("do_not_disturb") == Some(&Value::Bool(true));
        let good = (true, br#"{"ok":true,"do_not_disturb":true}"#.to_vec());
        assert_eq!(mutation_result(Ok(good), confirm, "failed"), Ok(()));
        let wrong = (true, br#"{"ok":true,"do_not_disturb":false}"#.to_vec());
        assert_eq!(mutation_result(Ok(wrong), confirm, "failed"), Err("failed"));
        let stale = (
            false,
            br#"{"ok":false,"error":{"code":"stale_dnd_state"}}"#.to_vec(),
        );
        assert_eq!(
            mutation_result(Ok(stale), confirm, "failed"),
            Err("Do Not Disturb changed meanwhile; check again")
        );
        let unknown = (
            false,
            br#"{"ok":false,"error":{"code":"dnd_outcome_unknown"}}"#.to_vec(),
        );
        assert_eq!(
            mutation_result(Ok(unknown), confirm, "failed"),
            Err("The change was not confirmed; check again")
        );
        assert_eq!(
            mutation_result(Err("cli"), confirm, "failed"),
            Err("failed")
        );
        assert_eq!(
            mutation_result(Ok((true, b"garbage".to_vec())), confirm, "failed"),
            Err("failed")
        );
    }
}
