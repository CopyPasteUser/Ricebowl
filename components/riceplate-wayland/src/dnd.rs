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
    AlreadyOnDesktop,
    NoFreeName,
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
            return Err(Refusal::AlreadyOnDesktop);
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

/// What the offer bookkeeping decided at `enter`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    /// Accept `text/uri-list` and announce the supported actions.
    Accept,
    /// Tell the compositor nothing here is acceptable.
    Decline,
}

/// One drag offer, from `enter` to `leave` / `drop`.
#[derive(Debug)]
pub struct Session<O> {
    pub offer: O,
    pub accepted: bool,
    pub action: DndAction,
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

    /// `on_desktop`: the entered surface is a desktop canvas and a Desktop
    /// folder exists. Returns the verdict and any displaced offer to destroy.
    pub fn enter(&mut self, offer: O, mimes: &[String], on_desktop: bool) -> (Verdict, Option<O>) {
        let verdict = if on_desktop && offers_uri_list(mimes) {
            Verdict::Accept
        } else {
            Verdict::Decline
        };
        let displaced = self.session.take().map(|session| session.offer);
        self.session = Some(Session {
            offer,
            accepted: verdict == Verdict::Accept,
            action: DndAction::None,
        });
        (verdict, displaced)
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
    /// concrete negotiated action yields `Ok((offer, action))` to read; any
    /// other outcome returns the offer for destruction as `Err((offer,
    /// accepted))`, where `accepted` says whether this target had accepted it
    /// (a declined foreign offer is not a failure worth reporting).
    pub fn drop_now(&mut self) -> Option<Result<(O, Action), (O, bool)>> {
        let session = self.session.take()?;
        Some(match (session.accepted, resolve_action(session.action)) {
            (true, Some(action)) => Ok((session.offer, action)),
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
            Err(Refusal::AlreadyOnDesktop)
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
        let (verdict, displaced) = tracker.enter(1, &mimes(&["text/uri-list"]), true);
        assert_eq!((verdict, displaced), (Verdict::Accept, None));
        assert!(tracker.owns(&1) && tracker.active());
        // No negotiated action yet: the drop is refused and the offer returned.
        assert_eq!(tracker.drop_now(), Some(Err((1, true))));
        assert!(!tracker.active());

        tracker.enter(2, &mimes(&["text/uri-list"]), true);
        tracker.set_action(&2, DndAction::Copy);
        assert_eq!(tracker.drop_now(), Some(Ok((2, Action::Copy))));

        // Wrong MIME, or not the desktop surface: declined, never read.
        let (verdict, _) = tracker.enter(3, &mimes(&["text/plain"]), true);
        assert_eq!(verdict, Verdict::Decline);
        tracker.set_action(&3, DndAction::Copy);
        assert_eq!(tracker.drop_now(), Some(Err((3, false))));
        let (verdict, _) = tracker.enter(4, &mimes(&["text/uri-list"]), false);
        assert_eq!(verdict, Verdict::Decline);
        assert_eq!(tracker.leave(), Some(4));
        assert_eq!(tracker.leave(), None);
        assert_eq!(tracker.drop_now(), None);
    }

    #[test]
    fn tracker_holds_one_offer_and_ignores_actions_for_foreign_offers() {
        let mut tracker: Tracker<u32> = Tracker::default();
        tracker.enter(1, &mimes(&["text/uri-list"]), true);
        let (_, displaced) = tracker.enter(2, &mimes(&["text/uri-list"]), true);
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
        tracker.enter(5, &mimes(&["text/uri-list"]), true);
        tracker.set_action(&5, DndAction::Ask);
        assert_eq!(tracker.drop_now(), Some(Err((5, true))), "ask is refused");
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
