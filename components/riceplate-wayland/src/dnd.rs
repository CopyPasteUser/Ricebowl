//! Drag-and-drop onto the native desktop: pure policy and offer tracking.
//!
//! A foreign application drags files onto RicePlate's desktop canvas through
//! the core `wl_data_device` protocol (no data-control privilege, no helper).
//! Everything an untrusted source can influence is validated here, before any
//! file is touched:
//!
//! * only `text/uri-list` is ever accepted; any other offer is declined;
//! * one offer is tracked at a time; payload bytes and URI counts are capped
//!   (an offer MIME list keeps the clipboard path 16 x 128 byte cap);
//! * a URI must be `file://` with an empty or `localhost` host, percent-decode
//!   to an absolute path without `.`/`..`/empty components or NUL, and name a
//!   *canonical* path (no symlinked component) that is a regular file;
//! * the action is Copy by default; Move is only used when the compositor
//!   negotiated it (the source offered it, e.g. Shift held), never guessed;
//! * a destination name never overwrites: a taken name gets a `(N)` suffix.
//!
//! Where a drop lands decides what it may do (`Target`): the desktop canvas
//! and a folder icon copy/move into a folder; the Recycle Bin icon trashes
//! (after the existing separate confirmation); a task button opens the files
//! with that application; the Start button / empty taskbar pin a `.desktop`
//! file the session itself discovered. Every other surface declines, and a
//! file icon (or any other shortcut) is accepted only so the drop can be
//! refused with an honest notice. Move is never offered to the taskbar and
//! Start targets, so a source cannot delete a file that was only opened.
//!
//! The offer bookkeeping lives here and is separate from the clipboard path:
//! `native_clipboard` hands a drag offer over at `enter` and never sees it
//! again, so a clipboard selection change cannot destroy an offer that is
//! mid-drag (and the reverse).
use std::{
    ffi::{OsStr, OsString},
    os::unix::ffi::{OsStrExt, OsStringExt},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

use wayland_client::protocol::wl_data_device_manager::DndAction;

use crate::{desktop_layout::inventory::Key, recipe::Hit};

pub const ACCEPTED_MIME: &str = "text/uri-list";
/// Total `text/uri-list` payload accepted from a source.
pub const MAX_PAYLOAD_BYTES: usize = 32 * 1024;
/// Files accepted from a single drop.
pub const MAX_URIS: usize = 32;
/// One URI line (PATH_MAX plus the scheme and some percent-encoding slack).
pub const MAX_URI_BYTES: usize = 4096 * 3 + 16;
/// A source that never closes its pipe must not hold the desktop.
pub const TRANSFER_TIMEOUT: Duration = Duration::from_secs(3);
/// Longest destination name kept after a `(N)` suffix (NAME_MAX).
const NAME_MAX: usize = 255;
/// `(N)` suffixes tried before giving up on a destination name.
const MAX_UNIQUE_TRIES: u32 = 1000;

/// The action performed for an accepted drop.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Action {
    Copy,
    Move,
}

/// What this target tells the compositor it can do. Ask is never supported:
/// there is no honest prompt UI for it yet.
pub fn supported_actions() -> DndAction {
    DndAction::Copy | DndAction::Move
}

/// Copy by default; Move when the user holds Shift. The wl_data_device
/// protocol gives a target no modifier state mid-drag, so a source that
/// follows the same convention narrows its actions and the negotiated result
/// (`resolve_action`) is authoritative.
pub fn preferred_action(shift: bool) -> DndAction {
    if shift {
        DndAction::Move
    } else {
        DndAction::Copy
    }
}

/// The compositor-negotiated action as one concrete Action, or None for none,
/// ask or any combination (an ambiguous result is a refusal, not a guess).
pub fn resolve_action(chosen: DndAction) -> Option<Action> {
    if chosen == DndAction::Copy {
        Some(Action::Copy)
    } else if chosen == DndAction::Move {
        Some(Action::Move)
    } else {
        None
    }
}

/// True only for an offer that carries `text/uri-list`.
pub fn offers_uri_list(mimes: &[String]) -> bool {
    mimes.iter().any(|mime| mime == ACCEPTED_MIME)
}

/// Why a drop was refused. The text is for the process log only; the user
/// sees one generic failure notice.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Refusal {
    Empty,
    TooLarge,
    NotUtf8,
    TooManyUris,
    UriTooLong,
    NotFileUri(String),
    BadEscape,
    NotAbsolute,
    Traversal,
    NotCanonical,
    Symlink,
    NotRegularFile,
    Missing,
    NoDesktop,
    AlreadyThere,
    NoFreeName,
    NotDesktopFile,
    NotAnInstalledApp,
    NoApplication,
    NotFileApp,
    NotHere,
}

impl std::fmt::Display for Refusal {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::NotFileUri(why) => write!(f, "not an accepted file URI: {why}"),
            other => write!(f, "{other:?}"),
        }
    }
}

fn hex(byte: u8) -> Option<u8> {
    match byte {
        b'0'..=b'9' => Some(byte - b'0'),
        b'a'..=b'f' => Some(byte - b'a' + 10),
        b'A'..=b'F' => Some(byte - b'A' + 10),
        _ => None,
    }
}

fn percent_decode(raw: &str) -> Result<Vec<u8>, Refusal> {
    let bytes = raw.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while index < bytes.len() {
        if bytes[index] == b'%' {
            let (Some(high), Some(low)) = (
                bytes.get(index + 1).copied().and_then(hex),
                bytes.get(index + 2).copied().and_then(hex),
            ) else {
                return Err(Refusal::BadEscape);
            };
            out.push(high << 4 | low);
            index += 3;
        } else {
            out.push(bytes[index]);
            index += 1;
        }
    }
    if out.contains(&0) {
        return Err(Refusal::BadEscape);
    }
    Ok(out)
}

/// One `file://` URI to an absolute, lexically clean path.
fn uri_to_path(uri: &str) -> Result<PathBuf, Refusal> {
    // RFC 8089: `file:` + `//` + host + absolute path. Scheme is
    // case-insensitive; nothing else is.
    let Some(prefix) = uri.get(..7).filter(|p| p.eq_ignore_ascii_case("file://")) else {
        return Err(Refusal::NotFileUri("scheme".into()));
    };
    let rest = &uri[prefix.len()..];
    let Some(slash) = rest.find('/') else {
        return Err(Refusal::NotFileUri("no path".into()));
    };
    let host = &rest[..slash];
    if !(host.is_empty() || host.eq_ignore_ascii_case("localhost")) {
        return Err(Refusal::NotFileUri("remote host".into()));
    }
    let encoded = &rest[slash..];
    // A valid URI percent-encodes these; a raw one is a query/fragment that
    // would silently change which file is meant.
    if encoded.contains(['?', '#']) {
        return Err(Refusal::NotFileUri("query or fragment".into()));
    }
    let path = PathBuf::from(OsString::from_vec(percent_decode(encoded)?));
    if !path.is_absolute() {
        return Err(Refusal::NotAbsolute);
    }
    // Lexical hygiene first: `.`, `..`, empty segments (`//`, a trailing `/`)
    // never name a canonical path, so a traversal attempt is refused before any
    // file system access. Path::components() would silently normalise these
    // away, so the raw segments are checked instead.
    let raw = path.as_os_str().as_bytes();
    if raw[1..]
        .split(|byte| *byte == b'/')
        .any(|segment| segment.is_empty() || segment == b"." || segment == b"..")
    {
        return Err(Refusal::Traversal);
    }
    Ok(path)
}

/// Parse a `text/uri-list` body (RFC 2483: CRLF lines, `#` comments) into
/// lexically valid absolute paths. No file system access.
pub fn parse_uri_list(bytes: &[u8]) -> Result<Vec<PathBuf>, Refusal> {
    if bytes.len() > MAX_PAYLOAD_BYTES {
        return Err(Refusal::TooLarge);
    }
    let text = std::str::from_utf8(bytes).map_err(|_| Refusal::NotUtf8)?;
    let mut paths = Vec::new();
    for line in text.split(['\r', '\n']) {
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        if line.len() > MAX_URI_BYTES {
            return Err(Refusal::UriTooLong);
        }
        if paths.len() >= MAX_URIS {
            return Err(Refusal::TooManyUris);
        }
        paths.push(uri_to_path(line)?);
    }
    if paths.is_empty() {
        return Err(Refusal::Empty);
    }
    Ok(paths)
}

/// File-system half of the validation, run immediately before use: the path
/// must be canonical (no symlinked directory on the way) and name a regular,
/// non-symlink file.
pub fn verify_source(path: &Path) -> Result<(), Refusal> {
    let meta = std::fs::symlink_metadata(path).map_err(|_| Refusal::Missing)?;
    if meta.file_type().is_symlink() {
        return Err(Refusal::Symlink);
    }
    if !meta.file_type().is_file() {
        return Err(Refusal::NotRegularFile);
    }
    match std::fs::canonicalize(path) {
        Ok(real) if real == path => Ok(()),
        Ok(_) => Err(Refusal::NotCanonical),
        Err(_) => Err(Refusal::Missing),
    }
}

/// `name`, `name (2)`, `name (3)` ... for the first not yet used. The
/// extension stays last (`a.txt` -> `a (2).txt`). `exists` is the caller's
/// no-follow existence test, so this stays pure; the transfer itself still
/// refuses to overwrite if the name is taken in the meantime.
pub fn unique_name(name: &OsStr, exists: impl Fn(&OsStr) -> bool) -> Option<OsString> {
    if !exists(name) {
        return Some(name.to_owned());
    }
    let bytes = name.as_bytes();
    // A leading dot is part of the stem (".profile"), not an extension.
    let split = bytes
        .iter()
        .rposition(|b| *b == b'.')
        .filter(|at| *at > 0 && *at + 1 < bytes.len());
    let (stem, ext) = match split {
        Some(at) => (&bytes[..at], &bytes[at..]),
        None => (bytes, &bytes[bytes.len()..]),
    };
    for n in 2..=MAX_UNIQUE_TRIES {
        let suffix = format!(" ({n})");
        let mut candidate = stem.to_vec();
        candidate.extend_from_slice(suffix.as_bytes());
        candidate.extend_from_slice(ext);
        if candidate.len() > NAME_MAX {
            return None;
        }
        let candidate = OsString::from_vec(candidate);
        if !exists(&candidate) {
            return Some(candidate);
        }
    }
    None
}

/// One planned transfer: absolute source, absolute destination in the Desktop.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Transfer {
    pub action: Action,
    pub source: PathBuf,
    pub destination: PathBuf,
}

/// Validate every source against the file system and choose never-colliding
/// destinations inside `desktop`. All-or-nothing: one refused URI refuses the
/// whole drop, so a user never gets half of a multi-file drop silently.
pub fn plan(action: Action, paths: &[PathBuf], desktop: &Path) -> Result<Vec<Transfer>, Refusal> {
    let desktop_meta = std::fs::symlink_metadata(desktop).map_err(|_| Refusal::NoDesktop)?;
    if !desktop_meta.file_type().is_dir() {
        return Err(Refusal::NoDesktop);
    }
    let mut reserved: Vec<OsString> = Vec::new();
    let mut transfers = Vec::new();
    for source in paths {
        verify_source(source)?;
        if source.parent() == Some(desktop) {
            return Err(Refusal::AlreadyThere);
        }
        let name = source.file_name().ok_or(Refusal::NotRegularFile)?;
        let taken = |candidate: &OsStr| {
            reserved.iter().any(|name| name == candidate)
                || std::fs::symlink_metadata(desktop.join(candidate)).is_ok()
        };
        let chosen = unique_name(name, taken).ok_or(Refusal::NoFreeName)?;
        reserved.push(chosen.clone());
        transfers.push(Transfer {
            action,
            source: source.clone(),
            destination: desktop.join(chosen),
        });
    }
    Ok(transfers)
}

/// The fixed argv for one transfer: `gio copy|move -- SRC DST`. No flag that
/// overwrites is ever passed, so a name taken after planning fails instead of
/// replacing the user's file. `--` keeps any name from reading as an option.
pub fn gio_argv(transfer: &Transfer) -> Vec<OsString> {
    vec![
        OsString::from(match transfer.action {
            Action::Copy => "copy",
            Action::Move => "move",
        }),
        OsString::from("--"),
        transfer.source.clone().into_os_string(),
        transfer.destination.clone().into_os_string(),
    ]
}

/// Where the drag currently is, as far as dropping goes.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Target {
    /// Not a drop target (a foreign surface, the tray, Quick Launch, ...).
    None,
    /// The empty desktop canvas: copy/move into the Desktop folder.
    Desktop,
    /// The Recycle Bin icon: trash after the usual confirmation.
    RecycleBin,
    /// A folder icon on the Desktop: copy/move into that folder.
    Folder(Key),
    /// An icon that cannot take files (a file, a launcher, My Computer, ...).
    /// Accepted on the wire only so the drop arrives and can be refused with
    /// a visible notice instead of silently turning into "not allowed".
    Refused,
    /// A task button (the toplevel `app_id`): open the files with that app.
    Task(String),
    /// The Start button or empty taskbar: pin a dropped `.desktop` file.
    Pins,
}

impl Target {
    /// Does this target take part in the protocol at all?
    pub fn takes_part(&self) -> bool {
        !matches!(self, Self::None)
    }
}

/// `(supported, preferred)` for a target. Only a transfer into a folder may
/// ever be a Move: opening a file with an application, pinning a launcher or
/// trashing (after a cancellable confirmation) is advertised as Copy only, so
/// a source never deletes something that was merely opened.
pub fn actions_for(target: &Target) -> (DndAction, DndAction) {
    match target {
        Target::None => (DndAction::None, DndAction::None),
        Target::Desktop | Target::Folder(_) => (supported_actions(), preferred_action(false)),
        // Trashing happens only after a separate confirmation the user may
        // cancel, so the source must never be told it was a Move (it could
        // delete its original before the answer).
        Target::RecycleBin | Target::Refused | Target::Task(_) | Target::Pins => {
            (DndAction::Copy, DndAction::Copy)
        }
    }
}

/// The target a panel (taskbar) hit stands for. `task_app_id` maps a task
/// button index to its toplevel `app_id`. Quick Launch (`Hit::Action`), the
/// tray, the clock and the status widgets are not targets: Quick Launch is a
/// fixed recipe list and there is no user Quick Launch model to add to.
pub fn panel_target(hit: Option<Hit>, task_app_id: impl Fn(usize) -> Option<String>) -> Target {
    match hit {
        Some(Hit::Launcher) | None => Target::Pins,
        Some(Hit::Task(index)) => match task_app_id(index) {
            Some(app_id) if !app_id.trim().is_empty() => Target::Task(app_id),
            _ => Target::Refused,
        },
        Some(_) => Target::None,
    }
}

/// Is `point` (output logical coordinates) inside the taskbar band of an
/// output of `output` size? Dragging a desktop icon into the band is what
/// turns its reorder into a drag out of the desktop.
pub fn in_panel_band(
    point: (f64, f64),
    output: (u32, u32),
    panel_top: bool,
    panel_height: u32,
) -> bool {
    if !point.0.is_finite()
        || !point.1.is_finite()
        || panel_height == 0
        || point.0 < 0.0
        || point.0 >= f64::from(output.0)
    {
        return false;
    }
    let band = f64::from(panel_height.min(output.1));
    if panel_top {
        point.1 >= 0.0 && point.1 < band
    } else {
        point.1 >= f64::from(output.1) - band && point.1 < f64::from(output.1)
    }
}

/// Every dropped path must still be a canonical regular file right now.
pub fn verify_all(paths: &[PathBuf]) -> Result<(), Refusal> {
    if paths.is_empty() {
        return Err(Refusal::Empty);
    }
    paths.iter().try_for_each(|path| verify_source(path))
}

/// A pin takes only `.desktop` data files (never anything else).
pub fn require_desktop_files(paths: &[PathBuf]) -> Result<(), Refusal> {
    verify_all(paths)?;
    if paths
        .iter()
        .all(|path| path.extension().is_some_and(|ext| ext == "desktop"))
    {
        Ok(())
    } else {
        Err(Refusal::NotDesktopFile)
    }
}

/// The fixed argv for opening files with an installed application:
/// `gio launch DESKTOP FILE...`. No shell; the paths are absolute (checked
/// by `verify_all`), so none can read as an option.
pub fn launch_argv(desktop: &Path, files: &[PathBuf]) -> Vec<OsString> {
    let mut argv = vec![OsString::from("launch"), desktop.as_os_str().to_owned()];
    argv.extend(files.iter().map(|file| file.as_os_str().to_owned()));
    argv
}

/// The single line the trash confirmation shows for the dropped items: the
/// file name for one item, a count for several.
pub fn trash_label(paths: &[PathBuf]) -> String {
    match paths {
        [one] => one
            .file_name()
            .map(|name| name.to_string_lossy().into_owned())
            .unwrap_or_default(),
        many => format!("{} items", many.len()),
    }
}

/// Percent-encode an absolute path as a `file://` URI for a `text/uri-list`
/// line: everything but RFC 3986 unreserved characters and `/` is escaped, so
/// `parse_uri_list` reads back exactly the same bytes.
pub fn path_to_uri(path: &Path) -> String {
    let mut uri = String::from("file://");
    for byte in path.as_os_str().as_bytes() {
        match byte {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' | b'/' => {
                uri.push(char::from(*byte));
            }
            other => uri.push_str(&format!("%{other:02X}")),
        }
    }
    uri
}

/// The CRLF-terminated `text/uri-list` body for dragging `paths` out.
pub fn uri_list_payload(paths: &[PathBuf]) -> Vec<u8> {
    let mut body = Vec::new();
    for path in paths {
        body.extend_from_slice(path_to_uri(path).as_bytes());
        body.extend_from_slice(b"\r\n");
    }
    body
}

/// What the offer bookkeeping decided at `enter` / `motion`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    /// Accept `text/uri-list` and announce the target's actions.
    Accept,
    /// Tell the compositor nothing here is acceptable.
    Decline,
}

/// One drag offer, from `enter` to `leave` / `drop`.
#[derive(Debug)]
pub struct Session<O> {
    pub offer: O,
    pub uri_list: bool,
    pub target: Target,
    pub accepted: bool,
    pub action: DndAction,
}

fn verdict_for(uri_list: bool, target: &Target) -> Verdict {
    if uri_list && target.takes_part() {
        Verdict::Accept
    } else {
        Verdict::Decline
    }
}

/// Drag-offer tracking, deliberately independent of the clipboard. At most
/// one offer is tracked: a second `enter` displaces (and returns) the first,
/// so a hostile source cannot make it accumulate.
#[derive(Debug)]
pub struct Tracker<O> {
    session: Option<Session<O>>,
}

impl<O: PartialEq> Default for Tracker<O> {
    fn default() -> Self {
        Self { session: None }
    }
}

impl<O: PartialEq> Tracker<O> {
    pub fn active(&self) -> bool {
        self.session.is_some()
    }

    /// `target`: what the entered surface and position stand for. Returns the
    /// verdict and any displaced offer to destroy.
    pub fn enter(&mut self, offer: O, mimes: &[String], target: Target) -> (Verdict, Option<O>) {
        let uri_list = offers_uri_list(mimes);
        let verdict = verdict_for(uri_list, &target);
        let displaced = self.session.take().map(|session| session.offer);
        self.session = Some(Session {
            offer,
            uri_list,
            target,
            accepted: verdict == Verdict::Accept,
            action: DndAction::None,
        });
        (verdict, displaced)
    }

    /// The pointer moved to a (possibly different) target. Returns the new
    /// verdict only when the target changed, so the caller re-announces
    /// accept and the target's actions exactly then.
    pub fn retarget(&mut self, offer: &O, target: Target) -> Option<Verdict> {
        let session = self.session.as_mut().filter(|s| &s.offer == offer)?;
        if session.target == target {
            return None;
        }
        let verdict = verdict_for(session.uri_list, &target);
        session.accepted = verdict == Verdict::Accept;
        session.target = target;
        session.action = DndAction::None;
        Some(verdict)
    }

    /// The offer and target of the drag in progress.
    pub fn current(&self) -> Option<(&O, &Target)> {
        self.session.as_ref().map(|s| (&s.offer, &s.target))
    }

    /// The compositor's current negotiated action for this offer.
    pub fn set_action(&mut self, offer: &O, action: DndAction) {
        if let Some(session) = self.session.as_mut().filter(|s| &s.offer == offer) {
            session.action = action;
        }
    }

    pub fn owns(&self, offer: &O) -> bool {
        self.session.as_ref().is_some_and(|s| &s.offer == offer)
    }

    /// Pointer left (or the drag was cancelled): hand back the offer to destroy.
    pub fn leave(&mut self) -> Option<O> {
        self.session.take().map(|session| session.offer)
    }

    /// `drop`: the session ends here either way. An accepted offer with one
    /// concrete negotiated action yields `Ok((offer, action, target))` to
    /// read; any other outcome returns the offer for destruction as
    /// `Err((offer, accepted))`, where `accepted` says whether this target
    /// had accepted it (a declined foreign offer is not a failure worth
    /// reporting).
    pub fn drop_now(&mut self) -> Option<Result<(O, Action, Target), (O, bool)>> {
        let session = self.session.take()?;
        Some(match (session.accepted, resolve_action(session.action)) {
            (true, Some(action)) => Ok((session.offer, action, session.target)),
            (accepted, _) => Err((session.offer, accepted)),
        })
    }
}

/// Payload bytes arriving from the source after a drop. Pure accumulation
/// with the byte cap and deadline; the descriptor lives with the caller.
#[derive(Debug)]
pub struct Incoming {
    bytes: Vec<u8>,
    started: Instant,
}

/// Outcome of feeding one more chunk.
#[derive(Debug, PartialEq, Eq)]
pub enum Feed {
    More,
    Overflow,
}

impl Incoming {
    pub fn new(now: Instant) -> Self {
        Self {
            bytes: Vec::new(),
            started: now,
        }
    }

    pub fn expired(&self, now: Instant) -> bool {
        now.duration_since(self.started) >= TRANSFER_TIMEOUT
    }

    pub fn feed(&mut self, chunk: &[u8]) -> Feed {
        if chunk.len() > MAX_PAYLOAD_BYTES - self.bytes.len() {
            return Feed::Overflow; // never a truncated list
        }
        self.bytes.extend_from_slice(chunk);
        Feed::More
    }

    pub fn into_bytes(self) -> Vec<u8> {
        self.bytes
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;

    fn temp(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("rb-dnd-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        // Tests need canonical roots (a /tmp symlink must not hide a bug).
        std::fs::canonicalize(&dir).unwrap()
    }

    fn mimes(list: &[&str]) -> Vec<String> {
        list.iter().map(|m| (*m).to_owned()).collect()
    }

    #[test]
    fn only_uri_list_is_acceptable() {
        assert!(offers_uri_list(&mimes(&["text/plain", "text/uri-list"])));
        assert!(!offers_uri_list(&mimes(&["text/plain", "image/png"])));
        assert!(!offers_uri_list(&mimes(&[
            "text/uri-list-evil",
            "TEXT/URI-LIST"
        ])));
        assert!(!offers_uri_list(&[]));
    }

    #[test]
    fn copy_is_default_and_shift_prefers_move() {
        assert_eq!(preferred_action(false), DndAction::Copy);
        assert_eq!(preferred_action(true), DndAction::Move);
        assert_eq!(supported_actions(), DndAction::Copy | DndAction::Move);
        assert!(!supported_actions().contains(DndAction::Ask));
    }

    #[test]
    fn negotiated_action_must_be_exactly_copy_or_move() {
        assert_eq!(resolve_action(DndAction::Copy), Some(Action::Copy));
        assert_eq!(resolve_action(DndAction::Move), Some(Action::Move));
        assert_eq!(resolve_action(DndAction::None), None);
        assert_eq!(resolve_action(DndAction::Ask), None);
        assert_eq!(resolve_action(DndAction::Copy | DndAction::Move), None);
    }

    #[test]
    fn parses_plain_and_percent_encoded_file_uris() {
        let list = b"# a comment\r\nfile:///home/u/a%20b.txt\r\n\r\nfile://localhost/tmp/x%C3%A4.txt\nFILE:///tmp/y\n";
        let paths = parse_uri_list(list).unwrap();
        assert_eq!(
            paths,
            vec![
                PathBuf::from("/home/u/a b.txt"),
                PathBuf::from("/tmp/x\u{e4}.txt"),
                PathBuf::from("/tmp/y"),
            ]
        );
    }

    #[test]
    fn rejects_everything_that_is_not_a_clean_local_file_uri() {
        for bad in [
            "http://example.com/a",
            "ftp://h/a",
            "file:relative",
            "file://",
            "file://host/etc/passwd",
            "file://user@localhost/etc",
            "file:///tmp/a?x=1",
            "file:///tmp/a#frag",
            "/just/a/path",
            "trash:///a",
            "smb://h/s/f",
        ] {
            assert!(
                matches!(
                    parse_uri_list(bad.as_bytes()),
                    Err(Refusal::NotFileUri(_) | Refusal::NotAbsolute)
                ),
                "{bad}"
            );
        }
    }

    #[test]
    fn rejects_traversal_in_every_spelling() {
        for bad in [
            "file:///tmp/../etc/passwd",
            "file:///tmp/%2e%2e/etc/passwd",
            "file:///tmp/%2E%2E/x",
            "file:///tmp/./x",
            "file:///tmp//x",
            "file:///tmp/x/",
            "file:///tmp/..",
        ] {
            assert_eq!(
                parse_uri_list(bad.as_bytes()),
                Err(Refusal::Traversal),
                "{bad}"
            );
        }
    }

    #[test]
    fn rejects_bad_escapes_nul_and_invalid_utf8() {
        for bad in [
            "file:///tmp/a%",
            "file:///tmp/a%zz",
            "file:///tmp/a%0",
            "file:///tmp/a%00b",
        ] {
            assert_eq!(
                parse_uri_list(bad.as_bytes()),
                Err(Refusal::BadEscape),
                "{bad}"
            );
        }
        assert_eq!(parse_uri_list(b"file:///tmp/\xff"), Err(Refusal::NotUtf8));
    }

    #[test]
    fn caps_payload_uri_count_and_line_length() {
        assert_eq!(parse_uri_list(b""), Err(Refusal::Empty));
        assert_eq!(parse_uri_list(b"# only a comment\r\n"), Err(Refusal::Empty));
        assert_eq!(
            parse_uri_list(&vec![b'#'; MAX_PAYLOAD_BYTES + 1]),
            Err(Refusal::TooLarge)
        );
        let many = (0..=MAX_URIS)
            .map(|n| format!("file:///tmp/f{n}\r\n"))
            .collect::<String>();
        assert_eq!(parse_uri_list(many.as_bytes()), Err(Refusal::TooManyUris));
        let exact = (0..MAX_URIS)
            .map(|n| format!("file:///tmp/f{n}\r\n"))
            .collect::<String>();
        assert_eq!(parse_uri_list(exact.as_bytes()).unwrap().len(), MAX_URIS);
        let long = format!("file:///{}", "a".repeat(MAX_URI_BYTES));
        assert_eq!(parse_uri_list(long.as_bytes()), Err(Refusal::UriTooLong));
    }

    #[test]
    fn one_bad_line_refuses_the_whole_list() {
        assert!(parse_uri_list(b"file:///tmp/ok\r\nhttp://evil/x\r\n").is_err());
        assert!(parse_uri_list(b"file:///tmp/ok\r\nfile:///tmp/../x\r\n").is_err());
    }

    #[test]
    fn verify_source_accepts_only_canonical_regular_files() {
        let root = temp("verify");
        let file = root.join("real.txt");
        std::fs::write(&file, b"x").unwrap();
        assert_eq!(verify_source(&file), Ok(()));
        // A symlink to a real file is refused (even though its target is fine).
        let link = root.join("link.txt");
        symlink(&file, &link).unwrap();
        assert_eq!(verify_source(&link), Err(Refusal::Symlink));
        // A dangling symlink is a symlink too.
        let dangling = root.join("dangling");
        symlink(root.join("nope"), &dangling).unwrap();
        assert_eq!(verify_source(&dangling), Err(Refusal::Symlink));
        // A file reached through a symlinked directory is not canonical.
        let real_dir = root.join("dir");
        std::fs::create_dir(&real_dir).unwrap();
        std::fs::write(real_dir.join("in.txt"), b"x").unwrap();
        let dir_link = root.join("dirlink");
        symlink(&real_dir, &dir_link).unwrap();
        assert_eq!(
            verify_source(&dir_link.join("in.txt")),
            Err(Refusal::NotCanonical)
        );
        assert_eq!(verify_source(&real_dir.join("in.txt")), Ok(()));
        // Directories, devices and missing files are not regular files.
        assert_eq!(verify_source(&real_dir), Err(Refusal::NotRegularFile));
        assert_eq!(
            verify_source(Path::new("/dev/null")),
            Err(Refusal::NotRegularFile)
        );
        assert_eq!(verify_source(&root.join("gone")), Err(Refusal::Missing));
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn unique_name_never_reuses_a_taken_name_and_keeps_the_extension() {
        let taken = |names: &'static [&'static str]| {
            move |candidate: &OsStr| names.iter().any(|n| OsStr::new(n) == candidate)
        };
        assert_eq!(
            unique_name(OsStr::new("a.txt"), taken(&[])),
            Some("a.txt".into())
        );
        assert_eq!(
            unique_name(OsStr::new("a.txt"), taken(&["a.txt"])),
            Some("a (2).txt".into())
        );
        assert_eq!(
            unique_name(OsStr::new("a.txt"), taken(&["a.txt", "a (2).txt"])),
            Some("a (3).txt".into())
        );
        assert_eq!(
            unique_name(OsStr::new("archive.tar.gz"), taken(&["archive.tar.gz"])),
            Some("archive.tar (2).gz".into())
        );
        assert_eq!(
            unique_name(OsStr::new(".profile"), taken(&[".profile"])),
            Some(".profile (2)".into())
        );
        assert_eq!(
            unique_name(OsStr::new("noext"), taken(&["noext"])),
            Some("noext (2)".into())
        );
        assert_eq!(unique_name(OsStr::new("a.txt"), |_| true), None);
        let long = "n".repeat(NAME_MAX);
        assert_eq!(unique_name(OsStr::new(&long), |_| true), None);
    }

    #[test]
    fn plan_copies_into_the_desktop_without_overwriting_and_reserves_batch_names() {
        let root = temp("plan");
        let desktop = root.join("Desktop");
        std::fs::create_dir(&desktop).unwrap();
        std::fs::write(desktop.join("a.txt"), b"mine").unwrap();
        let src1 = root.join("src1");
        let src2 = root.join("src2");
        std::fs::create_dir_all(&src1).unwrap();
        std::fs::create_dir_all(&src2).unwrap();
        std::fs::write(src1.join("a.txt"), b"1").unwrap();
        std::fs::write(src2.join("a.txt"), b"2").unwrap();
        std::fs::write(src2.join("b.txt"), b"3").unwrap();
        let plan = plan(
            Action::Copy,
            &[src1.join("a.txt"), src2.join("a.txt"), src2.join("b.txt")],
            &desktop,
        )
        .unwrap();
        let dest: Vec<_> = plan.iter().map(|t| t.destination.clone()).collect();
        assert_eq!(
            dest,
            vec![
                desktop.join("a (2).txt"),
                desktop.join("a (3).txt"),
                desktop.join("b.txt")
            ]
        );
        assert!(plan.iter().all(|t| t.action == Action::Copy));
        // Nothing was created or touched by planning.
        assert_eq!(std::fs::read(desktop.join("a.txt")).unwrap(), b"mine");
        assert!(!desktop.join("a (2).txt").exists());
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn plan_is_all_or_nothing_and_refuses_a_bad_desktop_or_desktop_source() {
        let root = temp("plan-bad");
        let desktop = root.join("Desktop");
        std::fs::create_dir(&desktop).unwrap();
        let good = root.join("good.txt");
        std::fs::write(&good, b"x").unwrap();
        let link = root.join("link.txt");
        symlink(&good, &link).unwrap();
        assert_eq!(
            plan(Action::Copy, &[good.clone(), link], &desktop),
            Err(Refusal::Symlink)
        );
        assert_eq!(
            plan(Action::Copy, &[good.clone()], &root.join("nope")),
            Err(Refusal::NoDesktop)
        );
        let desktop_link = root.join("deskl");
        symlink(&desktop, &desktop_link).unwrap();
        assert_eq!(
            plan(Action::Copy, &[good.clone()], &desktop_link),
            Err(Refusal::NoDesktop)
        );
        let on_desktop = desktop.join("here.txt");
        std::fs::write(&on_desktop, b"x").unwrap();
        assert_eq!(
            plan(Action::Copy, &[on_desktop], &desktop),
            Err(Refusal::AlreadyThere)
        );
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn gio_argv_never_overwrites_and_guards_option_lookalikes() {
        let transfer = Transfer {
            action: Action::Copy,
            source: PathBuf::from("/s/-rf"),
            destination: PathBuf::from("/d/-rf"),
        };
        let argv = gio_argv(&transfer);
        assert_eq!(argv[0], "copy");
        assert_eq!(argv[1], "--");
        assert!(argv.iter().all(|a| a != "-f" && a != "--overwrite"));
        let moved = gio_argv(&Transfer {
            action: Action::Move,
            ..transfer
        });
        assert_eq!(moved[0], "move");
    }

    #[test]
    fn tracker_accepts_only_uri_list_on_the_desktop_and_decides_at_drop() {
        let mut tracker: Tracker<u32> = Tracker::default();
        let (verdict, displaced) = tracker.enter(1, &mimes(&["text/uri-list"]), Target::Desktop);
        assert_eq!((verdict, displaced), (Verdict::Accept, None));
        assert!(tracker.owns(&1) && tracker.active());
        // No negotiated action yet: the drop is refused and the offer returned.
        assert_eq!(tracker.drop_now(), Some(Err((1, true))));
        assert!(!tracker.active());

        tracker.enter(2, &mimes(&["text/uri-list"]), Target::Desktop);
        tracker.set_action(&2, DndAction::Copy);
        assert_eq!(
            tracker.drop_now(),
            Some(Ok((2, Action::Copy, Target::Desktop)))
        );

        // Wrong MIME, or not the desktop surface: declined, never read.
        let (verdict, _) = tracker.enter(3, &mimes(&["text/plain"]), Target::Desktop);
        assert_eq!(verdict, Verdict::Decline);
        tracker.set_action(&3, DndAction::Copy);
        assert_eq!(tracker.drop_now(), Some(Err((3, false))));
        let (verdict, _) = tracker.enter(4, &mimes(&["text/uri-list"]), Target::None);
        assert_eq!(verdict, Verdict::Decline);
        assert_eq!(tracker.leave(), Some(4));
        assert_eq!(tracker.leave(), None);
        assert_eq!(tracker.drop_now(), None);
    }

    #[test]
    fn tracker_holds_one_offer_and_ignores_actions_for_foreign_offers() {
        let mut tracker: Tracker<u32> = Tracker::default();
        tracker.enter(1, &mimes(&["text/uri-list"]), Target::Desktop);
        let (_, displaced) = tracker.enter(2, &mimes(&["text/uri-list"]), Target::Desktop);
        assert_eq!(
            displaced,
            Some(1),
            "a second enter displaces, never accumulates"
        );
        tracker.set_action(&1, DndAction::Copy);
        assert_eq!(
            tracker.drop_now(),
            Some(Err((2, true))),
            "stale offer cannot set the action"
        );
        tracker.enter(5, &mimes(&["text/uri-list"]), Target::Desktop);
        tracker.set_action(&5, DndAction::Ask);
        assert_eq!(tracker.drop_now(), Some(Err((5, true))), "ask is refused");
    }

    fn key(name: &str) -> Key {
        Key {
            device: 1,
            inode: 2,
            name: name.into(),
        }
    }

    #[test]
    fn tracker_retargets_only_on_a_change_and_resets_the_action() {
        let mut tracker: Tracker<u32> = Tracker::default();
        tracker.enter(1, &mimes(&["text/uri-list"]), Target::Desktop);
        tracker.set_action(&1, DndAction::Copy);
        assert_eq!(tracker.retarget(&1, Target::Desktop), None);
        assert_eq!(
            tracker.retarget(&1, Target::RecycleBin),
            Some(Verdict::Accept)
        );
        // A new target needs a fresh negotiation before a drop can proceed.
        assert_eq!(tracker.drop_now(), Some(Err((1, true))));
        tracker.enter(2, &mimes(&["text/uri-list"]), Target::Pins);
        assert_eq!(tracker.retarget(&2, Target::None), Some(Verdict::Decline));
        assert_eq!(tracker.current(), Some((&2, &Target::None)));
        tracker.set_action(&2, DndAction::Copy);
        assert_eq!(tracker.drop_now(), Some(Err((2, false))));
        // A foreign offer cannot retarget the one being tracked.
        tracker.enter(3, &mimes(&["text/uri-list"]), Target::Desktop);
        assert_eq!(tracker.retarget(&9, Target::Pins), None);
        // Without text/uri-list no target is ever accepted.
        tracker.enter(4, &mimes(&["text/plain"]), Target::None);
        assert_eq!(
            tracker.retarget(&4, Target::RecycleBin),
            Some(Verdict::Decline)
        );
    }

    #[test]
    fn a_drop_carries_the_target_it_was_made_on() {
        let mut tracker: Tracker<u32> = Tracker::default();
        let folder = Target::Folder(key("Folder"));
        tracker.enter(1, &mimes(&["text/uri-list"]), folder.clone());
        tracker.set_action(&1, DndAction::Move);
        assert_eq!(
            tracker.drop_now(),
            Some(Ok((1, Action::Move, folder.clone())))
        );
        tracker.enter(2, &mimes(&["text/uri-list"]), Target::Refused);
        tracker.set_action(&2, DndAction::Copy);
        assert_eq!(
            tracker.drop_now(),
            Some(Ok((2, Action::Copy, Target::Refused))),
            "an icon that cannot take files still gets the drop, to refuse it visibly"
        );
    }

    #[test]
    fn move_is_only_offered_where_data_is_moved_into_a_folder() {
        let both = DndAction::Copy | DndAction::Move;
        assert_eq!(
            actions_for(&Target::Desktop),
            (both, DndAction::Copy),
            "default Copy"
        );
        assert_eq!(
            actions_for(&Target::Folder(key("F"))),
            (both, DndAction::Copy)
        );
        // Opening a file with an app, pinning a launcher, trashing (a
        // cancellable confirmation follows), a refused icon: Copy only, so a
        // source never deletes something it was not really relieved of.
        for target in [
            Target::RecycleBin,
            Target::Task("foot".into()),
            Target::Pins,
            Target::Refused,
        ] {
            assert_eq!(actions_for(&target), (DndAction::Copy, DndAction::Copy));
        }
        assert_eq!(
            actions_for(&Target::None),
            (DndAction::None, DndAction::None)
        );
    }

    #[test]
    fn panel_hits_map_to_pin_launch_or_decline() {
        let apps = |index: usize| match index {
            0 => Some("foot".to_owned()),
            1 => Some("  ".to_owned()),
            _ => None,
        };
        assert_eq!(panel_target(Some(Hit::Launcher), apps), Target::Pins);
        assert_eq!(panel_target(None, apps), Target::Pins);
        assert_eq!(
            panel_target(Some(Hit::Task(0)), apps),
            Target::Task("foot".into())
        );
        // A task without a usable app_id cannot be launched into.
        assert_eq!(panel_target(Some(Hit::Task(1)), apps), Target::Refused);
        assert_eq!(panel_target(Some(Hit::Task(7)), apps), Target::Refused);
        // Quick Launch is a fixed recipe list: never a target. Neither are
        // the tray, the clock or the task scroll arrows.
        for hit in [
            Hit::Action(0),
            Hit::Clock,
            Hit::Tray(0),
            Hit::PreviousTasks,
            Hit::NextTasks,
            Hit::Status(crate::recipe::Widget::Audio),
        ] {
            assert_eq!(panel_target(Some(hit), apps), Target::None, "{hit:?}");
        }
    }

    #[test]
    fn the_taskbar_band_is_where_a_desktop_icon_leaves_the_desktop() {
        let out = (1024, 768);
        assert!(!in_panel_band((500.0, 700.0), out, false, 30));
        assert!(in_panel_band((500.0, 738.0), out, false, 30));
        assert!(in_panel_band((500.0, 767.9), out, false, 30));
        assert!(!in_panel_band((500.0, 768.0), out, false, 30));
        assert!(in_panel_band((500.0, 5.0), out, true, 30));
        assert!(!in_panel_band((500.0, 30.0), out, true, 30));
        // Never beyond the sides (that is a cross-output move), never for a
        // collapsed or absent panel, never for a non-finite pointer.
        assert!(!in_panel_band((-1.0, 750.0), out, false, 30));
        assert!(!in_panel_band((1024.0, 750.0), out, false, 30));
        assert!(!in_panel_band((500.0, 750.0), out, false, 0));
        assert!(!in_panel_band((f64::NAN, 750.0), out, false, 30));
    }

    #[test]
    fn verify_all_and_desktop_file_checks_are_strict() {
        let root = temp("verify-all");
        let app = root.join("app.desktop");
        let text = root.join("a.txt");
        std::fs::write(&app, b"[Desktop Entry]").unwrap();
        std::fs::write(&text, b"x").unwrap();
        let link = root.join("link.desktop");
        symlink(&app, &link).unwrap();
        assert_eq!(verify_all(&[]), Err(Refusal::Empty));
        assert_eq!(verify_all(&[app.clone(), text.clone()]), Ok(()));
        assert_eq!(
            verify_all(&[app.clone(), root.join("gone")]),
            Err(Refusal::Missing)
        );
        assert_eq!(require_desktop_files(&[app.clone()]), Ok(()));
        assert_eq!(
            require_desktop_files(&[app.clone(), text]),
            Err(Refusal::NotDesktopFile)
        );
        assert_eq!(require_desktop_files(&[link]), Err(Refusal::Symlink));
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn launch_argv_is_gio_launch_with_the_desktop_file_then_the_files() {
        let argv = launch_argv(
            Path::new("/usr/share/applications/foot.desktop"),
            &[PathBuf::from("/h/a b.txt"), PathBuf::from("/h/-rf")],
        );
        let argv: Vec<_> = argv.iter().map(|a| a.to_str().unwrap()).collect();
        assert_eq!(
            argv,
            [
                "launch",
                "/usr/share/applications/foot.desktop",
                "/h/a b.txt",
                "/h/-rf"
            ]
        );
    }

    #[test]
    fn trash_label_names_one_item_or_counts_several() {
        assert_eq!(
            trash_label(&[PathBuf::from("/h/src/report.txt")]),
            "report.txt"
        );
        assert_eq!(
            trash_label(&[PathBuf::from("/a/x"), PathBuf::from("/a/y")]),
            "2 items"
        );
    }

    #[test]
    fn uri_encoding_round_trips_through_the_strict_parser() {
        for raw in [
            "/home/u/plain.txt",
            "/home/u/with space & %percent#hash?.txt",
            "/home/u/\u{e4}\u{1f600}.txt",
            "/home/u/semi;colon+plus,comma",
        ] {
            let path = PathBuf::from(raw);
            let uri = path_to_uri(&path);
            assert!(
                uri.bytes()
                    .all(|b| b.is_ascii_graphic() && b != b'#' && b != b'?'),
                "{uri}"
            );
            assert_eq!(parse_uri_list(uri.as_bytes()), Ok(vec![path]), "{raw}");
        }
        let payload = uri_list_payload(&[PathBuf::from("/a/b"), PathBuf::from("/c d")]);
        assert_eq!(payload, b"file:///a/b\r\nfile:///c%20d\r\n");
        assert_eq!(
            parse_uri_list(&payload),
            Ok(vec![PathBuf::from("/a/b"), PathBuf::from("/c d")])
        );
    }

    #[test]
    fn plan_into_a_folder_never_overwrites_and_skips_a_source_already_there() {
        let root = temp("plan-folder");
        let folder = root.join("Desktop").join("Folder");
        std::fs::create_dir_all(&folder).unwrap();
        std::fs::write(folder.join("a.txt"), b"mine").unwrap();
        let src = root.join("a.txt");
        std::fs::write(&src, b"theirs").unwrap();
        let plan = plan(Action::Move, &[src], &folder).unwrap();
        assert_eq!(plan[0].destination, folder.join("a (2).txt"));
        assert_eq!(plan[0].action, Action::Move);
        assert_eq!(
            super::plan(Action::Copy, &[folder.join("a.txt")], &folder),
            Err(Refusal::AlreadyThere)
        );
        assert_eq!(std::fs::read(folder.join("a.txt")).unwrap(), b"mine");
        let _ = std::fs::remove_dir_all(root);
    }

    #[test]
    fn incoming_is_capped_without_truncation_and_expires() {
        let start = Instant::now();
        let mut incoming = Incoming::new(start);
        assert_eq!(incoming.feed(&vec![b'a'; MAX_PAYLOAD_BYTES]), Feed::More);
        assert_eq!(incoming.feed(b"b"), Feed::Overflow);
        assert!(!incoming.expired(start + TRANSFER_TIMEOUT - Duration::from_millis(1)));
        assert!(incoming.expired(start + TRANSFER_TIMEOUT));
        assert_eq!(incoming.into_bytes().len(), MAX_PAYLOAD_BYTES);
    }
}
