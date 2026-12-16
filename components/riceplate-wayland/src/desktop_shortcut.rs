//! Put an installed application on the Desktop from any application finder.
//!
//! The copy keeps the desktop ID as its file name: the Desktop starts a
//! `.desktop` file only as the installed application of the same ID.

use crate::installed_apps::{self, App};
use std::{
    fs, io,
    io::Write,
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
};

const MAX_BYTES: u64 = 128 * 1024;

/// The desktop ID of a `desktop:<id>` action.
fn id(action: &str) -> Option<&str> {
    action
        .strip_prefix("desktop:")
        .filter(|id| installed_apps::valid_desktop_id(id))
}

/// Whether the Desktop already has an entry with this application's name.
pub fn present(desktop: &Path, action: &str) -> bool {
    id(action).is_some_and(|id| fs::symlink_metadata(desktop.join(id)).is_ok())
}

/// Copy the application's entry to the Desktop. `Ok(false)` when an entry with
/// that name is already there; it is never overwritten.
pub fn add(desktop: &Path, app: &App) -> io::Result<bool> {
    let id = id(&app.action).ok_or(io::ErrorKind::InvalidInput)?;
    let folder = fs::symlink_metadata(desktop)?;
    if !folder.is_dir() || folder.uid() != unsafe { libc::geteuid() } {
        return Err(io::ErrorKind::PermissionDenied.into());
    }
    let source = fs::metadata(&app.path)?;
    if !source.is_file() || source.len() > MAX_BYTES {
        return Err(io::ErrorKind::InvalidData.into());
    }
    let bytes = fs::read(&app.path)?;
    let draft = desktop.join(format!(".ricebowl-app-{}", std::process::id()));
    let mut file = fs::OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o644)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&draft)?;
    let linked = file
        .write_all(&bytes)
        .and_then(|()| fs::hard_link(&draft, desktop.join(id)));
    let cleaned = fs::remove_file(&draft);
    match linked {
        Err(error) if error.kind() == io::ErrorKind::AlreadyExists => cleaned.map(|()| false),
        Err(error) => Err(error),
        Ok(()) => cleaned.map(|()| true),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    fn app(action: &str, path: PathBuf) -> App {
        App {
            action: action.into(),
            name: "Browser".into(),
            search_text: "browser".into(),
            path,
            category: Default::default(),
        }
    }

    #[test]
    fn copies_once_and_never_overwrites_or_follows() {
        let root = std::env::temp_dir().join(format!("ricebowl-shortcut-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let desktop = root.join("Desktop");
        fs::create_dir_all(&desktop).unwrap();
        let source = root.join("nested.desktop");
        fs::write(&source, "[Desktop Entry]\nName=Browser\n").unwrap();
        let browser = app("desktop:org.web-Browser.desktop", source.clone());
        assert!(!present(&desktop, &browser.action));
        assert!(add(&desktop, &browser).unwrap());
        let target = desktop.join("org.web-Browser.desktop");
        assert!(present(&desktop, &browser.action));
        assert_eq!(fs::read(&target).unwrap(), fs::read(&source).unwrap());
        assert_eq!(fs::metadata(&target).unwrap().mode() & 0o777, 0o644);
        fs::write(&target, "mine").unwrap();
        assert!(!add(&desktop, &browser).unwrap());
        assert_eq!(fs::read(&target).unwrap(), b"mine");
        assert_eq!(fs::read_dir(&desktop).unwrap().count(), 1, "no draft left");

        for bad in ["files", "desktop:../x.desktop", "desktop:a/b.desktop"] {
            assert!(add(&desktop, &app(bad, source.clone())).is_err(), "{bad}");
        }
        let link = root.join("link");
        std::os::unix::fs::symlink(&desktop, &link).unwrap();
        assert!(add(&link, &app("desktop:other.desktop", source)).is_err());
        fs::remove_dir_all(&root).unwrap();
    }
}
