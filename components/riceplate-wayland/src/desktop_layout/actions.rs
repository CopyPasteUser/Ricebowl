//! Bounded, fail-closed file actions for the native Desktop.
//!
//! No shell evaluation, recursive file operations, background worker or
//! compositor ownership. This adapter is invoked only on an explicit UI action.
//! Move/Copy remain delegated to RiceField; explicit confirmed Trash uses Gio.
//! There is no unlink/rm implementation or inferred confirmation.
#![allow(dead_code)] // The integration lane owns the Wayland event bindings.

use std::{
    ffi::{CString, OsStr, OsString},
    fs::{self, File},
    io,
    os::{
        fd::{AsRawFd, FromRawFd},
        unix::{ffi::OsStrExt, fs::MetadataExt},
    },
    path::{Path, PathBuf},
    process::{Child, Command},
};

use super::inventory::{self, Birth, Entry, Kind, Snapshot, Stamp, Status};

#[derive(Debug)]
pub enum ActionError {
    Disabled(&'static str),
    InvalidName,
    Stale(&'static str),
    Conflict,
    Io(io::Error),
}
impl From<io::Error> for ActionError {
    fn from(e: io::Error) -> Self {
        Self::Io(e)
    }
}
impl std::fmt::Display for ActionError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Disabled(reason) | Self::Stale(reason) => f.write_str(reason),
            Self::InvalidName => f.write_str("Invalid or unchanged Desktop file name"),
            Self::Conflict => f.write_str("A Desktop item with this name already exists"),
            Self::Io(error) => write!(f, "Desktop filesystem operation failed: {error}"),
        }
    }
}
impl std::error::Error for ActionError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Io(error) => Some(error),
            _ => None,
        }
    }
}
impl ActionError {
    /// Used by legacy integration callers that still consume io::Result.
    /// Prefer preserving the typed variant in new UI bindings.
    pub fn into_io(self) -> io::Error {
        match self {
            Self::Io(error) => error,
            Self::Disabled(reason) => io::Error::new(io::ErrorKind::PermissionDenied, reason),
            Self::Stale(reason) => io::Error::new(io::ErrorKind::NotFound, reason),
            Self::Conflict => io::ErrorKind::AlreadyExists.into(),
            Self::InvalidName => io::ErrorKind::InvalidInput.into(),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Backend {
    RiceField,
    Gio,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LaunchCommand {
    pub backend: Backend,
    pub program: &'static str,
    pub arguments: Vec<OsString>,
}
impl LaunchCommand {
    pub fn command(&self) -> Command {
        let mut command = Command::new(self.program);
        command.args(&self.arguments);
        command
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LaunchPlan {
    pub preferred: LaunchCommand,
    pub fallback: Option<LaunchCommand>,
}
impl LaunchPlan {
    /// A running child must be reaped by the integration lane. Only ENOENT
    /// for the RiceField binary permits Gio fallback, matching luna_places.
    pub fn spawn(&self) -> io::Result<(Backend, Child)> {
        match self.preferred.command().spawn() {
            Ok(child) => Ok((self.preferred.backend, child)),
            Err(error)
                if error.kind() == io::ErrorKind::NotFound
                    && self.preferred.backend == Backend::RiceField =>
            {
                let fallback = self.fallback.as_ref().ok_or(error)?;
                fallback
                    .command()
                    .spawn()
                    .map(|child| (fallback.backend, child))
            }
            Err(error) => Err(error),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OpenMode {
    Default,
    Explorer,
}

fn command(backend: Backend, program: &'static str, arguments: Vec<OsString>) -> LaunchCommand {
    LaunchCommand {
        backend,
        program,
        arguments,
    }
}
fn gio_open(target: &Path) -> LaunchCommand {
    command(
        Backend::Gio,
        "gio",
        vec![OsString::from("open"), target.as_os_str().to_os_string()],
    )
}
fn ricefield(target: &Path, xp_luna_theme: bool) -> LaunchCommand {
    let mut args = Vec::with_capacity(4);
    if crate::luna_places::fixed_xp_theme(xp_luna_theme) {
        args.push(OsString::from("--theme"));
        args.push(OsString::from("xp-luna"));
    }
    args.push(OsString::from("--separate-window"));
    args.push(target.as_os_str().to_os_string());
    command(Backend::RiceField, "ricefield", args)
}

/// Resolve the current user's XDG Desktop again at gesture time. Integration
/// must use this instead of a stale recipe path, especially after user-dirs
/// configuration changes. Explicit fixture roots are only for unit tests.
pub fn current_desktop_for_action() -> Result<PathBuf, ActionError> {
    match inventory::current_location()? {
        inventory::DesktopLocation::Path(path) => Ok(path),
        inventory::DesktopLocation::Disabled => Err(ActionError::Disabled(
            "XDG Desktop is disabled for this user",
        )),
    }
}

fn valid_name(name: &OsStr) -> Result<CString, ActionError> {
    let raw = name.as_bytes();
    if raw.is_empty()
        || raw.len() > 255
        || raw == b"."
        || raw == b".."
        || raw.contains(&b'/')
        || raw.contains(&0)
        || raw.iter().any(|byte| *byte < 0x20 || *byte == 0x7f)
    {
        return Err(ActionError::InvalidName);
    }
    CString::new(raw).map_err(|_| ActionError::InvalidName)
}

fn birth_fd(file: &File) -> Option<Birth> {
    let empty = c"";
    let mut result = unsafe { std::mem::zeroed::<libc::statx>() };
    let code = unsafe {
        libc::statx(
            file.as_raw_fd(),
            empty.as_ptr(),
            libc::AT_EMPTY_PATH | libc::AT_SYMLINK_NOFOLLOW,
            libc::STATX_BTIME,
            &mut result,
        )
    };
    (code == 0 && result.stx_mask & libc::STATX_BTIME != 0).then_some(Birth {
        secs: result.stx_btime.tv_sec,
        nanos: result.stx_btime.tv_nsec,
    })
}

/// Opens source through the already checked XDG Desktop fd and captures the
/// inode, rather than dereferencing a pathname supplied by a recipe or caller.
struct Pinned {
    root: File,
    source: File,
    source_metadata: fs::Metadata,
}
fn pin(snapshot: &Snapshot, desktop: &Path, entry: &Entry) -> Result<Pinned, ActionError> {
    if snapshot.status != Status::Available
        || !snapshot.entries.iter().any(|candidate| {
            candidate.key == entry.key
                && candidate.kind == entry.kind
                && candidate.stamp == entry.stamp
                && candidate.birth == entry.birth
        })
    {
        return Err(ActionError::Stale(
            "Entry no longer belongs to this snapshot",
        ));
    }
    valid_name(&entry.key.name)?;
    let root = inventory::open_owned_directory(desktop)?;
    let root_info = root.metadata()?;
    if Some(root_info.dev()) != snapshot.device || Some(root_info.ino()) != snapshot.inode {
        return Err(ActionError::Stale("XDG Desktop directory changed"));
    }
    let basename = valid_name(&entry.key.name)?;
    let raw = unsafe {
        libc::openat(
            root.as_raw_fd(),
            basename.as_ptr(),
            libc::O_PATH | libc::O_NOFOLLOW | libc::O_CLOEXEC,
        )
    };
    if raw == -1 {
        return Err(ActionError::Io(io::Error::last_os_error()));
    }
    let source = unsafe { File::from_raw_fd(raw) };
    let info = source.metadata()?;
    let expected = match entry.kind {
        Kind::File | Kind::DesktopFile => info.is_file(),
        Kind::Directory => info.is_dir(),
        Kind::Symlink => info.file_type().is_symlink(),
    };
    let birth_valid = entry
        .birth
        .is_none_or(|birth| birth_fd(&source) == Some(birth));
    if !expected
        || !birth_valid
        || info.dev() != entry.key.device
        || info.ino() != entry.key.inode
        || Stamp::of(&info) != entry.stamp
    {
        return Err(ActionError::Stale(
            "File replaced or modified since inventory",
        ));
    }
    // Confirm the root pathname still refers to the pinned descriptor. The
    // kernel renameat2 below always acts within this pinned directory.
    verify_root(&root, desktop)?;
    Ok(Pinned {
        root,
        source,
        source_metadata: info,
    })
}

fn verify_root(root: &File, desktop: &Path) -> Result<(), ActionError> {
    let current = inventory::open_owned_directory(desktop)?;
    let source = root.metadata()?;
    let now = current.metadata()?;
    if source.dev() != now.dev() || source.ino() != now.ino() {
        return Err(ActionError::Stale("Desktop directory was replaced"));
    }
    Ok(())
}

fn verified_path(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
    supported: bool,
) -> Result<PathBuf, ActionError> {
    if !supported {
        return Err(ActionError::Disabled("Entry type cannot be opened"));
    }
    let pinned = pin(snapshot, desktop, entry)?;
    if pinned.source_metadata.uid() != unsafe { libc::geteuid() } {
        return Err(ActionError::Disabled("Entry belongs to another user"));
    }
    // An O_PATH descriptor only proves existence and identity. Check the
    // *effective* caller can actually read/open the file, instead of showing
    // a fake successful Open intent for owner-owned mode 000 data.
    let name = valid_name(&entry.key.name)?;
    let access = libc::R_OK
        | if entry.kind == Kind::Directory {
            libc::X_OK
        } else {
            0
        };
    let allowed = unsafe {
        libc::faccessat(
            pinned.root.as_raw_fd(),
            name.as_ptr(),
            access,
            libc::AT_EACCESS | libc::AT_SYMLINK_NOFOLLOW,
        )
    };
    if allowed != 0 {
        return Err(ActionError::Io(io::Error::last_os_error()));
    }
    Ok(desktop.join(&entry.key.name))
}

/// The installed application a Desktop `.desktop` shortcut stands for: its
/// file name must be the desktop ID of an app the session discovered itself.
/// The shortcut's own contents are never executed (decision D7: installed-ID
/// match only), so a planted launcher with a foreign `Exec` stays inert.
pub fn installed_launcher_action(
    entry: &Entry,
    apps: &[crate::installed_apps::App],
) -> Option<String> {
    if entry.kind != Kind::DesktopFile {
        return None;
    }
    let action = format!("desktop:{}", entry.key.name.to_str()?);
    apps.iter()
        .any(|app| app.action == action)
        .then_some(action)
}

/// Construct a fixed-argv, inert execution plan. No process is created until
/// the user invokes the action, and callers should re-create it immediately
/// before dispatch, rather than caching a path over multiple refreshes.
pub fn prepare_open(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
    mode: OpenMode,
) -> Result<LaunchPlan, ActionError> {
    prepare_open_for_profile(snapshot, desktop, entry, mode, true)
}

pub fn prepare_open_for_profile(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
    mode: OpenMode,
    xp_luna_theme: bool,
) -> Result<LaunchPlan, ActionError> {
    if matches!(entry.kind, Kind::Symlink | Kind::DesktopFile) {
        return Err(ActionError::Disabled(
            "Symlink and .desktop execution is disabled",
        ));
    }
    let path = verified_path(snapshot, desktop, entry, true)?;
    let directory = if entry.kind == Kind::Directory {
        path.clone()
    } else {
        desktop.to_owned()
    };
    if mode == OpenMode::Explorer || entry.kind == Kind::Directory {
        Ok(LaunchPlan {
            preferred: ricefield(&directory, xp_luna_theme),
            fallback: Some(gio_open(&directory)),
        })
    } else {
        Ok(LaunchPlan {
            preferred: gio_open(&path),
            fallback: None,
        })
    }
}

/// Called by the integration event loop following an explicit user gesture.
/// No shell is ever involved. Return the child for integration-owned reaping.
pub fn open(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
    mode: OpenMode,
) -> Result<(Backend, Child), ActionError> {
    open_for_profile(snapshot, desktop, entry, mode, true)
}

pub fn open_for_profile(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
    mode: OpenMode,
    xp_luna_theme: bool,
) -> Result<(Backend, Child), ActionError> {
    let plan = prepare_open_for_profile(snapshot, desktop, entry, mode, xp_luna_theme)?;
    Ok(plan.spawn()?)
}

/// A destructive intent is represented only as an inert fixed-argv plan.
/// The native UI must show a separate confirmation before spawning it.
/// Gio implements the platform trash semantics; no unlink/rm fallback exists.
/// A concurrent same-UID rename after pinning cannot be prevented by an
/// argv-based Gio API; this is not an atomic source-inode transaction.
pub fn prepare_trash(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
) -> Result<LaunchPlan, ActionError> {
    if !matches!(entry.kind, Kind::File | Kind::Directory | Kind::DesktopFile) {
        return Err(ActionError::Disabled("Untrusted item cannot be trashed"));
    }
    let target = verified_path(snapshot, desktop, entry, true)?;
    Ok(LaunchPlan {
        preferred: command(
            Backend::Gio,
            "gio",
            vec![OsString::from("trash"), target.into_os_string()],
        ),
        fallback: None,
    })
}

/// Called strictly after an explicit, separate user confirmation.
/// Return the child so the compositor can reap it and report process failures.
pub fn trash_confirmed(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
) -> Result<Child, ActionError> {
    Ok(prepare_trash(snapshot, desktop, entry)?.spawn()?.1)
}

/// The Desktop folder entry `entry` stands for, as an absolute path, only
/// when it is still the same real directory (device and inode, never a
/// symlink) this user owns and can write into. Unlike `pin` it ignores the
/// directory's modification stamp: dropping into a folder changes that stamp
/// itself (the inventory watches the Desktop, not its subfolders), so a second
/// drop must not be refused as "stale". Used for a drop onto a folder icon.
pub fn verified_directory(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
) -> Result<PathBuf, ActionError> {
    if entry.kind != Kind::Directory {
        return Err(ActionError::Disabled("Not a folder"));
    }
    if snapshot.status != Status::Available
        || !snapshot
            .entries
            .iter()
            .any(|candidate| candidate.key == entry.key && candidate.kind == entry.kind)
    {
        return Err(ActionError::Stale(
            "Entry no longer belongs to this snapshot",
        ));
    }
    let name = valid_name(&entry.key.name)?;
    let root = inventory::open_owned_directory(desktop)?;
    let root_info = root.metadata()?;
    if Some(root_info.dev()) != snapshot.device || Some(root_info.ino()) != snapshot.inode {
        return Err(ActionError::Stale("XDG Desktop directory changed"));
    }
    let raw = unsafe {
        libc::openat(
            root.as_raw_fd(),
            name.as_ptr(),
            libc::O_PATH | libc::O_NOFOLLOW | libc::O_CLOEXEC,
        )
    };
    if raw == -1 {
        return Err(ActionError::Io(io::Error::last_os_error()));
    }
    let folder = unsafe { File::from_raw_fd(raw) };
    let info = folder.metadata()?;
    if !info.is_dir() || info.dev() != entry.key.device || info.ino() != entry.key.inode {
        return Err(ActionError::Stale("Folder replaced since inventory"));
    }
    if info.uid() != unsafe { libc::geteuid() } {
        return Err(ActionError::Disabled("Entry belongs to another user"));
    }
    let writable = unsafe {
        libc::faccessat(
            root.as_raw_fd(),
            name.as_ptr(),
            libc::R_OK | libc::W_OK | libc::X_OK,
            libc::AT_EACCESS | libc::AT_SYMLINK_NOFOLLOW,
        )
    };
    if writable != 0 {
        return Err(ActionError::Disabled("Folder is not writable"));
    }
    verify_root(&root, desktop)?;
    Ok(desktop.join(&entry.key.name))
}

/// The absolute path of a Desktop entry that may be dragged out to another
/// application: a regular file, a folder or a `.desktop` data file (offered
/// as a plain file, never executed). A symlink is never offered, and the
/// entry must still match the live inventory and be owned by this user.
pub fn verified_drag_source(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
) -> Result<PathBuf, ActionError> {
    if entry.kind == Kind::Symlink {
        return Err(ActionError::Disabled("Symlinks are not dragged out"));
    }
    verified_path(snapshot, desktop, entry, true)
}

/// The same inert, fixed-argv trash plan for files that are NOT inventory
/// entries: paths another application dropped on the Recycle Bin. Each must
/// still be a canonical regular file (no symlinked component) in a directory
/// this user can modify, checked again immediately before the helper starts.
/// Like `prepare_trash` this is not an atomic inode transaction, and a UI
/// must show the separate confirmation before `trash_paths_confirmed`.
pub fn prepare_trash_paths(paths: &[PathBuf]) -> Result<LaunchPlan, ActionError> {
    if paths.is_empty() || paths.len() > crate::dnd::MAX_URIS {
        return Err(ActionError::Disabled("Nothing to move to the Recycle Bin"));
    }
    let mut arguments = vec![OsString::from("trash"), OsString::from("--")];
    for path in paths {
        crate::dnd::verify_source(path).map_err(|refusal| match refusal {
            crate::dnd::Refusal::Missing => ActionError::Stale("Dropped file disappeared"),
            _ => ActionError::Disabled("Untrusted item cannot be trashed"),
        })?;
        let parent = path
            .parent()
            .ok_or(ActionError::Disabled("Untrusted item cannot be trashed"))?;
        let parent = CString::new(parent.as_os_str().as_bytes())
            .map_err(|_| ActionError::Disabled("Untrusted item cannot be trashed"))?;
        let writable = unsafe { libc::access(parent.as_ptr(), libc::W_OK | libc::X_OK) };
        if writable != 0 {
            return Err(ActionError::Disabled("Folder is not writable"));
        }
        arguments.push(path.as_os_str().to_owned());
    }
    Ok(LaunchPlan {
        preferred: command(Backend::Gio, "gio", arguments),
        fallback: None,
    })
}

/// Called strictly after an explicit, separate user confirmation.
pub fn trash_paths_confirmed(paths: &[PathBuf]) -> Result<Child, ActionError> {
    Ok(prepare_trash_paths(paths)?.spawn()?.1)
}

/// Delete everything in the Trash. Only after the user confirmed the dialog.
pub fn empty_trash_confirmed() -> Result<Child, ActionError> {
    let child = Command::new("gio").args(["trash", "--empty"]).spawn()?;
    crate::play_system_sound("empty-trash");
    Ok(child)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Properties {
    pub name: OsString,
    pub kind: Kind,
    pub size: u64,
    pub owner_uid: u32,
    pub mode: u32,
    pub hard_links: u64,
    pub device: u64,
    pub inode: u64,
}

/// Read-only, descriptor-bound, NOFOLLOW properties. Symlinks and untrusted
/// .desktop files may be inspected but never implicitly executed.
pub fn properties(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
) -> Result<Properties, ActionError> {
    let pinned = pin(snapshot, desktop, entry)?;
    let meta = &pinned.source_metadata;
    Ok(Properties {
        name: entry.key.name.clone(),
        kind: entry.kind,
        size: meta.size(),
        owner_uid: meta.uid(),
        mode: meta.mode(),
        hard_links: meta.nlink(),
        device: meta.dev(),
        inode: meta.ino(),
    })
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RenameReceipt {
    pub old_name: OsString,
    pub new_name: OsString,
    /// A scan and FileSelection/FilePositions reconciliation must follow.
    pub refresh_required: bool,
}

/// Rename ONE verified file/folder within the same pinned Desktop descriptor.
/// RENAME_NOREPLACE is atomic with respect to the target name. No overwrite,
/// no traversing links, and no recursive move/copy implementation.
///
/// This reduces races but cannot make a pathname-based rename conditional on
/// an inode: another same-UID process may replace the source between the last
/// validation and renameat2. The destination is checked after the syscall;
/// ambiguous outcomes require a full rescan rather than blind retry.
pub fn rename(
    snapshot: &Snapshot,
    desktop: &Path,
    entry: &Entry,
    new_name: &OsStr,
) -> Result<RenameReceipt, ActionError> {
    if !matches!(entry.kind, Kind::File | Kind::Directory) {
        return Err(ActionError::Disabled(
            "Launcher and symlink rename is disabled",
        ));
    }
    let target = valid_name(new_name)?;
    if entry.key.name.as_os_str() == new_name {
        return Err(ActionError::InvalidName);
    }
    let pinned = pin(snapshot, desktop, entry)?;
    if pinned.source_metadata.uid() != unsafe { libc::geteuid() } {
        return Err(ActionError::Disabled("Entry belongs to another user"));
    }
    let source = valid_name(&entry.key.name)?;
    // Preflight is advisory only; RENAME_NOREPLACE is the atomic overwrite
    // protection even when another application creates the destination.
    verify_root(&pinned.root, desktop)?;
    let outcome = unsafe {
        libc::renameat2(
            pinned.root.as_raw_fd(),
            source.as_ptr(),
            pinned.root.as_raw_fd(),
            target.as_ptr(),
            libc::RENAME_NOREPLACE,
        )
    };
    if outcome == -1 {
        let error = io::Error::last_os_error();
        if error.raw_os_error() == Some(libc::EEXIST) {
            return Err(ActionError::Conflict);
        }
        if error.raw_os_error() == Some(libc::ENOENT) {
            return Err(ActionError::Stale("Source disappeared before rename"));
        }
        return Err(ActionError::Io(error));
    }
    // Do not return a normal success for an unexpected source replacement.
    // The operation is already committed; the UI must rescan without retry.
    let source_after = unsafe {
        libc::openat(
            pinned.root.as_raw_fd(),
            target.as_ptr(),
            libc::O_PATH | libc::O_NOFOLLOW | libc::O_CLOEXEC,
        )
    };
    if source_after == -1 {
        return Err(ActionError::Stale(
            "Rename committed but destination disappeared; rescan",
        ));
    }
    let moved = unsafe { File::from_raw_fd(source_after) };
    let result = moved.metadata()?;
    if result.dev() != pinned.source_metadata.dev() || result.ino() != pinned.source_metadata.ino()
    {
        return Err(ActionError::Stale(
            "Rename committed on a replaced source; rescan",
        ));
    }
    verify_root(&pinned.root, desktop)?;
    Ok(RenameReceipt {
        old_name: entry.key.name.clone(),
        new_name: new_name.to_owned(),
        refresh_required: true,
    })
}

/// Refresh after any external edit or committed rename. Failure leaves the
/// caller's old selection/positions untouched, so it may retry explicitly.
pub fn refresh_after_change(
    before: &Snapshot,
    desktop: &Path,
    selected: &mut super::file_state::FileSelection,
    positions: &mut super::file_state::FilePositions,
) -> Result<Snapshot, ActionError> {
    let fresh = inventory::scan(desktop)?;
    selected.retain_after_refresh(before, &fresh);
    positions.reconcile(before, &fresh);
    Ok(fresh)
}

/// Complex transfers are deliberately performed *inside* RiceField after
/// handoff. This is not a shell-executed or arbitrary file-operation API.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DelegatedOperation {
    Move,
    Copy,
    Trash,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RiceFieldHandoff {
    pub operation: DelegatedOperation,
    /// Validated item names to highlight manually in RiceField; the current
    /// RiceField CLI has no guaranteed multi-select contract.
    pub selected_names: Vec<OsString>,
    pub launch: LaunchPlan,
    /// True: clicking through the file manager is still required. No mutation
    /// has been attempted by this adapter.
    pub manual_action_required: bool,
}

/// Builds a bounded, non-destructive handoff for selection including multiple
/// files. The UI must not claim that Move/Copy/Trash succeeded on spawning
/// RiceField; RiceField owns both confirmation and actual filesystem changes.
pub fn prepare_handoff(
    snapshot: &Snapshot,
    desktop: &Path,
    selected: &[&Entry],
    operation: DelegatedOperation,
) -> Result<RiceFieldHandoff, ActionError> {
    if selected.is_empty() || selected.len() > inventory::MAX_VISIBLE {
        return Err(ActionError::Disabled("Invalid file selection size"));
    }
    let mut seen = std::collections::BTreeSet::new();
    let mut names = Vec::with_capacity(selected.len());
    for entry in selected {
        if matches!(entry.kind, Kind::DesktopFile | Kind::Symlink) {
            return Err(ActionError::Disabled(
                "Untrusted entry cannot be transferred",
            ));
        }
        verified_path(snapshot, desktop, entry, true)?;
        if !seen.insert(entry.key.name.clone()) {
            return Err(ActionError::Disabled("Duplicate Desktop file selection"));
        }
        names.push(entry.key.name.clone());
    }
    // Launching RiceField only opens the Desktop. The file manager, rather
    // than RicePlate, chooses sources/destinations and owns destructive dialogs.
    let launch = LaunchPlan {
        preferred: ricefield(desktop, true),
        fallback: Some(gio_open(desktop)),
    };
    Ok(RiceFieldHandoff {
        operation,
        selected_names: names,
        launch,
        manual_action_required: true,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        env,
        os::unix::{ffi::OsStringExt, fs::symlink},
        time::{SystemTime, UNIX_EPOCH},
    };

    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            let nonce = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let root = env::temp_dir().join(format!(
                "ricebowl-desktop-actions-{}-{nonce}",
                std::process::id()
            ));
            fs::create_dir(&root).unwrap();
            Self(root)
        }
        fn snap(&self) -> Snapshot {
            inventory::scan(&self.0).unwrap()
        }
        fn entry<'a>(&self, snap: &'a Snapshot, name: &str) -> &'a Entry {
            snap.entries.iter().find(|e| e.key.name == name).unwrap()
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn desktop_shortcut_launches_only_an_installed_app_with_the_same_id() {
        let f = Fixture::new();
        fs::write(
            f.0.join("firefox.desktop"),
            b"[Desktop Entry]\nExec=/bin/true\n",
        )
        .unwrap();
        fs::write(
            f.0.join("evil.desktop"),
            b"[Desktop Entry]\nExec=/bin/true\n",
        )
        .unwrap();
        fs::write(f.0.join("note.txt"), b"x").unwrap();
        let snap = f.snap();
        let apps = vec![crate::installed_apps::App {
            action: "desktop:firefox.desktop".into(),
            name: "Firefox".into(),
            search_text: "firefox".into(),
            path: "/usr/share/applications/firefox.desktop".into(),
            category: crate::installed_apps::Category::Internet,
        }];
        assert_eq!(
            installed_launcher_action(f.entry(&snap, "firefox.desktop"), &apps).as_deref(),
            Some("desktop:firefox.desktop")
        );
        // Unknown launcher, plain file: no launch, no Exec execution.
        assert_eq!(
            installed_launcher_action(f.entry(&snap, "evil.desktop"), &apps),
            None
        );
        assert_eq!(
            installed_launcher_action(f.entry(&snap, "note.txt"), &apps),
            None
        );
        assert!(prepare_open(
            &snap,
            &f.0,
            f.entry(&snap, "evil.desktop"),
            OpenMode::Default
        )
        .is_err());
    }

    #[test]
    fn trash_requires_separate_confirmation_and_revalidates_source() {
        let f = Fixture::new();
        fs::write(f.0.join("safe.txt"), b"keep").unwrap();
        fs::write(f.0.join("bad.desktop"), b"Exec=/bin/false").unwrap();
        symlink("safe.txt", f.0.join("link")).unwrap();
        let before = f.snap();
        let file = f.entry(&before, "safe.txt");
        let plan = prepare_trash(&before, &f.0, file).unwrap();
        assert_eq!(plan.preferred.program, "gio");
        assert_eq!(
            plan.preferred.arguments,
            vec![
                OsString::from("trash"),
                f.0.join("safe.txt").into_os_string()
            ]
        );
        assert!(f.0.join("safe.txt").exists(), "preparation must not mutate");
        assert!(prepare_trash(&before, &f.0, f.entry(&before, "bad.desktop")).is_ok());
        assert!(prepare_trash(&before, &f.0, f.entry(&before, "link")).is_err());
        fs::remove_file(f.0.join("safe.txt")).unwrap();
        assert!(prepare_trash(&before, &f.0, file).is_err());
    }

    #[test]
    fn dropped_paths_trash_plan_is_fixed_argv_and_revalidated() {
        let outside = std::env::temp_dir().join(format!("rb-trashp-{}", std::process::id()));
        let _ = fs::remove_dir_all(&outside);
        fs::create_dir_all(&outside).unwrap();
        let outside = fs::canonicalize(&outside).unwrap();
        let file = outside.join("-rf $(touch HACK).txt");
        fs::write(&file, b"keep").unwrap();
        let plan = prepare_trash_paths(&[file.clone()]).unwrap();
        assert_eq!(plan.preferred.program, "gio");
        assert_eq!(
            plan.preferred.arguments,
            vec![
                OsString::from("trash"),
                OsString::from("--"),
                file.clone().into_os_string()
            ]
        );
        assert!(plan.fallback.is_none());
        assert!(file.exists(), "preparation must not mutate");
        // Symlinks, directories, missing files and a link-reached path are refused.
        let link = outside.join("link");
        symlink(&file, &link).unwrap();
        assert!(prepare_trash_paths(&[link]).is_err());
        assert!(prepare_trash_paths(&[outside.clone()]).is_err());
        assert!(matches!(
            prepare_trash_paths(&[outside.join("gone")]),
            Err(ActionError::Stale(_))
        ));
        assert!(prepare_trash_paths(&[]).is_err());
        // One bad path refuses the whole batch.
        assert!(prepare_trash_paths(&[file.clone(), outside.join("gone")]).is_err());
        // The confirmation window can be long: a file removed meanwhile is
        // refused again at confirm time instead of reaching gio.
        fs::remove_file(&file).unwrap();
        assert!(matches!(
            trash_paths_confirmed(&[file]),
            Err(ActionError::Stale(_))
        ));
        let _ = fs::remove_dir_all(outside);
    }

    #[test]
    fn trash_of_a_read_only_directory_is_refused_before_the_dialog() {
        use std::os::unix::fs::PermissionsExt;
        let dir = std::env::temp_dir().join(format!("rb-trashro-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let dir = fs::canonicalize(&dir).unwrap();
        let file = dir.join("locked.txt");
        fs::write(&file, b"x").unwrap();
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o500)).unwrap();
        let result = prepare_trash_paths(&[file]);
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o700)).unwrap();
        let _ = fs::remove_dir_all(&dir);
        if unsafe { libc::geteuid() } != 0 {
            assert!(matches!(result, Err(ActionError::Disabled(_))));
        }
    }

    #[test]
    fn folder_drop_target_must_be_a_verified_real_directory() {
        let f = Fixture::new();
        fs::create_dir(f.0.join("Folder")).unwrap();
        fs::write(f.0.join("note.txt"), b"x").unwrap();
        symlink("Folder", f.0.join("link")).unwrap();
        let snap = f.snap();
        let folder = f.entry(&snap, "Folder");
        assert_eq!(
            verified_directory(&snap, &f.0, folder).unwrap(),
            f.0.join("Folder")
        );
        assert!(verified_directory(&snap, &f.0, f.entry(&snap, "note.txt")).is_err());
        assert!(verified_directory(&snap, &f.0, f.entry(&snap, "link")).is_err());
        // Drag-out: files, folders and launcher data files, never a symlink.
        assert_eq!(
            verified_drag_source(&snap, &f.0, f.entry(&snap, "note.txt")).unwrap(),
            f.0.join("note.txt")
        );
        assert_eq!(
            verified_drag_source(&snap, &f.0, folder).unwrap(),
            f.0.join("Folder")
        );
        assert!(verified_drag_source(&snap, &f.0, f.entry(&snap, "link")).is_err());
        // Dropping into the folder changes its own stamp; it stays a target.
        fs::write(f.0.join("Folder").join("dropped.txt"), b"x").unwrap();
        assert!(verified_directory(&snap, &f.0, folder).is_ok());
        // A folder that was replaced after the inventory is stale, not a target.
        fs::remove_dir_all(f.0.join("Folder")).unwrap();
        assert!(verified_directory(&snap, &f.0, folder).is_err());
    }

    #[test]
    fn open_is_fixed_argv_and_never_execs_untrusted_launchers() {
        let f = Fixture::new();
        fs::write(f.0.join("x;$(touch HACK).txt"), b"x").unwrap();
        fs::create_dir(f.0.join("Music 🍚")).unwrap();
        fs::write(f.0.join("bad.desktop"), b"[Desktop Entry]\nExec=sh -c evil").unwrap();
        symlink("Music 🍚", f.0.join("link")).unwrap();
        let snap = f.snap();
        let file = f.entry(&snap, "x;$(touch HACK).txt");
        let folder = f.entry(&snap, "Music 🍚");
        let plan = prepare_open(&snap, &f.0, file, OpenMode::Default).unwrap();
        assert_eq!(plan.preferred.program, "gio");
        assert_eq!(plan.preferred.arguments[0], "open");
        assert_eq!(
            plan.preferred.arguments[1],
            f.0.join("x;$(touch HACK).txt").as_os_str()
        );
        assert!(plan.fallback.is_none());
        for mode in [OpenMode::Default, OpenMode::Explorer] {
            let plan = prepare_open(&snap, &f.0, folder, mode).unwrap();
            assert_eq!(plan.preferred.program, "ricefield");
            assert_eq!(
                plan.preferred.arguments[..3],
                ["--theme", "xp-luna", "--separate-window"]
            );
            assert_eq!(plan.fallback.as_ref().unwrap().program, "gio");
        }
        for name in ["bad.desktop", "link"] {
            assert!(matches!(
                prepare_open(&snap, &f.0, f.entry(&snap, name), OpenMode::Default),
                Err(ActionError::Disabled(_))
            ));
            assert!(properties(&snap, &f.0, f.entry(&snap, name)).is_ok());
        }
        // Constructor has no effect; no command was started in this test.
        assert!(!f.0.join("HACK").exists());
    }

    #[test]
    fn missing_ricefield_uses_exactly_the_gio_fallback() {
        // No executable shell, no synthetic success receipt: a real ENOENT
        // on the primary executable must spawn and reap the Gio-style child.
        let plan = LaunchPlan {
            preferred: LaunchCommand {
                backend: Backend::RiceField,
                program: "/proc/self/__ricebowl_nonexistent_ricefield__",
                arguments: Vec::new(),
            },
            fallback: Some(LaunchCommand {
                backend: Backend::Gio,
                program: "true",
                arguments: Vec::new(),
            }),
        };
        let (backend, mut child) = plan.spawn().expect("ENOENT fallback");
        assert_eq!(backend, Backend::Gio);
        assert!(child.wait().expect("reap fallback child").success());
    }

    #[test]
    fn rename_no_replace_conflict_and_unicode_directory() {
        let f = Fixture::new();
        fs::write(f.0.join("a"), b"original").unwrap();
        fs::write(f.0.join("occupied"), b"KEEP").unwrap();
        fs::create_dir(f.0.join("Folder")).unwrap();
        let snap = f.snap();
        let a = f.entry(&snap, "a");
        assert!(matches!(
            rename(&snap, &f.0, a, OsStr::new("occupied")),
            Err(ActionError::Conflict)
        ));
        assert_eq!(fs::read(f.0.join("occupied")).unwrap(), b"KEEP");
        assert_eq!(fs::read(f.0.join("a")).unwrap(), b"original");
        let receipt = rename(&snap, &f.0, a, OsStr::new("geändert 🍚")).unwrap();
        assert!(receipt.refresh_required);
        assert_eq!(receipt.new_name, "geändert 🍚");
        assert!(!f.0.join("a").exists());
        assert_eq!(fs::read(f.0.join("geändert 🍚")).unwrap(), b"original");
        let newer = f.snap();
        rename(
            &newer,
            &f.0,
            f.entry(&newer, "Folder"),
            OsStr::new("Ordner"),
        )
        .unwrap();
        assert!(f.0.join("Ordner").is_dir());
    }

    #[test]
    fn reject_traversal_empty_dot_control_nul_and_stale_source() {
        let f = Fixture::new();
        fs::write(f.0.join("a"), b"DATA").unwrap();
        let snap = f.snap();
        let a = f.entry(&snap, "a");
        for name in ["", ".", "..", "../escape", "/tmp/no", "bad\nname", "a\0b"] {
            assert!(matches!(
                rename(&snap, &f.0, a, OsStr::new(name)),
                Err(ActionError::InvalidName)
            ));
        }
        let too_long = OsString::from("b".repeat(256));
        assert!(matches!(
            rename(&snap, &f.0, a, &too_long),
            Err(ActionError::InvalidName)
        ));
        fs::remove_file(f.0.join("a")).unwrap();
        assert!(rename(&snap, &f.0, a, OsStr::new("renamed")).is_err());
        assert!(!f.0.join("renamed").exists());
    }

    #[test]
    fn raw_filename_bytes_and_hardlinks_have_no_overwrite_path() {
        let f = Fixture::new();
        let raw = OsString::from_vec(vec![b'r', b'a', b'w', 0xfe]);
        let replacement = OsString::from_vec(vec![b'n', b'e', b'w', 0xfd]);
        fs::write(f.0.join(&raw), b"contents").unwrap();
        fs::hard_link(f.0.join(&raw), f.0.join("alias")).unwrap();
        let snap = f.snap();
        let old = snap.entries.iter().find(|e| e.key.name == raw).unwrap();
        let attr = properties(&snap, &f.0, old).unwrap();
        assert_eq!(attr.hard_links, 2);
        rename(&snap, &f.0, old, &replacement).unwrap();
        assert_eq!(fs::read(f.0.join(&replacement)).unwrap(), b"contents");
        assert_eq!(fs::read(f.0.join("alias")).unwrap(), b"contents");
        assert!(f.0.join(&raw).symlink_metadata().is_err());
    }

    #[test]
    fn rename_updates_selection_and_positions_with_rescan() {
        let f = Fixture::new();
        fs::write(f.0.join("before"), b"ok").unwrap();
        let before = f.snap();
        let old = f.entry(&before, "before");
        let mut selected = super::super::file_state::FileSelection::default();
        selected.select(&old.key, false);
        let mut positions = super::super::file_state::FilePositions::default();
        positions
            .set(
                &old.key,
                "eDP-1",
                crate::icon_positions::Coordinates { x: 100, y: 200 },
            )
            .unwrap();
        rename(&before, &f.0, old, OsStr::new("after")).unwrap();
        let after = refresh_after_change(&before, &f.0, &mut selected, &mut positions).unwrap();
        let key = &after.entries[0].key;
        let birth_stable = old.birth.is_some() && old.birth == after.entries[0].birth;
        assert_eq!(selected.contains(key), birth_stable);
        if birth_stable {
            assert_eq!(
                positions.coordinates(key, "eDP-1"),
                Some(crate::icon_positions::Coordinates { x: 100, y: 200 })
            );
        } else {
            assert!(positions.coordinates(key, "eDP-1").is_none());
        }
    }

    #[test]
    fn symlinked_root_and_outside_destination_are_never_renamed() {
        let f = Fixture::new();
        let desktop = f.0.join("Desktop");
        fs::create_dir(&desktop).unwrap();
        fs::write(desktop.join("a"), b"desktop").unwrap();
        let snap = inventory::scan(&desktop).unwrap();
        let original = snap.entries.first().unwrap();
        let outside = f.0.join("outside");
        fs::create_dir(&outside).unwrap();
        fs::write(outside.join("a"), b"KEEP").unwrap();
        fs::rename(&desktop, f.0.join("moved")).unwrap();
        symlink(&outside, &desktop).unwrap();
        assert!(rename(&snap, &desktop, original, OsStr::new("b")).is_err());
        assert_eq!(fs::read(outside.join("a")).unwrap(), b"KEEP");
        assert!(!outside.join("b").exists());
    }

    #[test]
    fn source_swap_and_missing_desktop_return_recoverable_errors() {
        let f = Fixture::new();
        fs::write(f.0.join("item"), b"old").unwrap();
        let snap = f.snap();
        let entry = f.entry(&snap, "item");
        fs::remove_file(f.0.join("item")).unwrap();
        symlink("/etc/passwd", f.0.join("item")).unwrap();
        assert!(rename(&snap, &f.0, entry, OsStr::new("renamed")).is_err());
        assert!(prepare_open(&snap, &f.0, entry, OpenMode::Default).is_err());
        assert!(!f.0.join("renamed").exists());
        fs::remove_file(f.0.join("item")).unwrap();
        assert!(rename(&snap, &f.0, entry, OsStr::new("renamed")).is_err());
    }

    #[test]
    fn multi_file_handoff_only_opens_the_folder_no_implicit_trash() {
        let f = Fixture::new();
        for name in ["a", "b"] {
            fs::write(f.0.join(name), b"KEEP").unwrap();
        }
        let snap = f.snap();
        let chosen = [&snap.entries[0], &snap.entries[1]];
        for operation in [
            DelegatedOperation::Move,
            DelegatedOperation::Copy,
            DelegatedOperation::Trash,
        ] {
            let handoff = prepare_handoff(&snap, &f.0, &chosen, operation).unwrap();
            assert!(handoff.manual_action_required);
            assert_eq!(handoff.selected_names.len(), 2);
            assert_eq!(handoff.launch.preferred.program, "ricefield");
            assert_eq!(handoff.launch.fallback.as_ref().unwrap().program, "gio");
            assert_eq!(fs::read(f.0.join("a")).unwrap(), b"KEEP");
            assert_eq!(fs::read(f.0.join("b")).unwrap(), b"KEEP");
        }
        assert!(prepare_handoff(&snap, &f.0, &[], DelegatedOperation::Trash).is_err());
        assert!(prepare_handoff(
            &snap,
            &f.0,
            &[chosen[0], chosen[0]],
            DelegatedOperation::Copy
        )
        .is_err());
        fs::remove_file(f.0.join("a")).unwrap();
        assert!(prepare_handoff(&snap, &f.0, &chosen, DelegatedOperation::Move).is_err());
    }

    #[test]
    fn unreadable_file_does_not_gain_a_fake_open_success() {
        let f = Fixture::new();
        fs::write(f.0.join("private"), b"blocked").unwrap();
        let snap = f.snap();
        let item = f.entry(&snap, "private");
        fs::remove_file(f.0.join("private")).unwrap();
        assert!(prepare_open(&snap, &f.0, item, OpenMode::Default).is_err());
        assert!(properties(&snap, &f.0, item).is_err());
    }

    #[test]
    fn spawn_fallback_only_for_missing_ricefield_and_reap_is_caller_owned() {
        let plan = LaunchPlan {
            preferred: command(
                Backend::RiceField,
                "/__ricebowl_nonexistent_binary__",
                vec![],
            ),
            fallback: Some(command(Backend::Gio, "/bin/true", vec![])),
        };
        let (backend, mut child) = plan.spawn().unwrap();
        assert_eq!(backend, Backend::Gio);
        assert!(child.wait().unwrap().success());

        // A process that starts but exits unsuccessfully does not cause an
        // automatic second launch (nor a duplicate GUI action).
        let plan = LaunchPlan {
            preferred: command(Backend::RiceField, "/bin/false", vec![]),
            fallback: Some(command(Backend::Gio, "/bin/true", vec![])),
        };
        let (backend, mut child) = plan.spawn().unwrap();
        assert_eq!(backend, Backend::RiceField);
        assert!(!child.wait().unwrap().success());

        // A permission/exec-format failure is not silently masked by Gio.
        let unavailable = LaunchPlan {
            preferred: command(Backend::Gio, "/__ricebowl_nonexistent_binary__", vec![]),
            fallback: None,
        };
        assert!(unavailable.spawn().is_err());
    }

    #[test]
    fn occupied_symlink_name_cannot_be_overwritten_or_followed() {
        let f = Fixture::new();
        fs::write(f.0.join("source"), b"SOURCE").unwrap();
        let protected = f.0.join("protected");
        fs::write(&protected, b"KEEP").unwrap();
        symlink(&protected, f.0.join("destination")).unwrap();
        let snap = f.snap();
        let source = f.entry(&snap, "source");
        assert!(matches!(
            rename(&snap, &f.0, source, OsStr::new("destination")),
            Err(ActionError::Conflict)
        ));
        assert!(f
            .0
            .join("destination")
            .symlink_metadata()
            .unwrap()
            .file_type()
            .is_symlink());
        assert_eq!(fs::read(&protected).unwrap(), b"KEEP");
        assert_eq!(fs::read(f.0.join("source")).unwrap(), b"SOURCE");
    }

    #[test]
    fn unreadable_owner_file_is_not_reported_openable() {
        use std::os::unix::fs::PermissionsExt;
        if unsafe { libc::geteuid() } == 0 {
            return;
        }
        let f = Fixture::new();
        let path = f.0.join("private");
        fs::write(&path, b"SECRET").unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o000)).unwrap();
        let snap = f.snap();
        let item = f.entry(&snap, "private");
        let result = prepare_open(&snap, &f.0, item, OpenMode::Default);
        assert!(matches!(result, Err(ActionError::Io(_))));
        assert!(
            properties(&snap, &f.0, item).is_ok(),
            "no-follow stat should still allow viewing metadata"
        );
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
    }

    #[test]
    fn denied_directory_write_fails_without_touching_contents() {
        use std::os::unix::fs::PermissionsExt;
        if unsafe { libc::geteuid() } == 0 {
            return;
        }
        let f = Fixture::new();
        fs::write(f.0.join("source"), b"data").unwrap();
        let snap = f.snap();
        let source = f.entry(&snap, "source");
        fs::set_permissions(&f.0, fs::Permissions::from_mode(0o500)).unwrap();
        let result = rename(&snap, &f.0, source, OsStr::new("destination"));
        fs::set_permissions(&f.0, fs::Permissions::from_mode(0o700)).unwrap();
        assert!(result.is_err());
        assert_eq!(fs::read(f.0.join("source")).unwrap(), b"data");
        assert!(!f.0.join("destination").exists());
    }
}
