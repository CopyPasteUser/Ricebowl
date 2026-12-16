//! Put an installed application on the Desktop from any application finder.
//!
//! The copy keeps the desktop ID as its file name: the Desktop starts a
//! `.desktop` file only as the installed application of the same ID.
//!
//! Every rice has its own application shortcuts. The files share one Desktop
//! folder; [`Owners`] notes which rices show which file. A file it does not
//! name belongs to the user and is shown in every rice.

use crate::{
    desktop_layout::{file_state::FilePositions, inventory::Snapshot},
    installed_apps::{self, App},
};
use std::{
    collections::BTreeMap,
    ffi::OsStr,
    fs, io,
    io::{Read, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
};

const MAX_BYTES: u64 = 128 * 1024;

/// The desktop ID of a `desktop:<id>` action.
fn id(action: &str) -> Option<&str> {
    action
        .strip_prefix("desktop:")
        .filter(|id| installed_apps::valid_desktop_id(id))
}

#[derive(serde::Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
struct Stored {
    version: u32,
    shortcuts: BTreeMap<String, Vec<String>>,
}

/// Which rices show which application shortcut of the Desktop folder.
#[derive(Default)]
pub struct Owners {
    path: Option<PathBuf>,
    shortcuts: BTreeMap<String, Vec<String>>,
}

impl Owners {
    /// The notes beside the icon positions; nothing is kept in a preview.
    pub fn load() -> Self {
        let path = FilePositions::default_path()
            .ok()
            .flatten()
            .map(|path| path.with_file_name("desktop-apps.json"));
        path.map_or_else(Self::default, Self::load_at)
    }

    fn load_at(path: PathBuf) -> Self {
        let shortcuts = Self::read(&path).unwrap_or_else(|error| {
            if error.kind() != io::ErrorKind::NotFound {
                eprintln!("RicePlate: application shortcuts shown in every rice: {error}");
            }
            BTreeMap::new()
        });
        Self {
            path: Some(path),
            shortcuts,
        }
    }

    fn read(path: &Path) -> io::Result<BTreeMap<String, Vec<String>>> {
        let file = fs::OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK)
            .open(path)?;
        let info = file.metadata()?;
        if !info.is_file() || info.uid() != unsafe { libc::geteuid() } || info.len() > MAX_BYTES {
            return Err(io::ErrorKind::PermissionDenied.into());
        }
        let mut bytes = Vec::new();
        file.take(MAX_BYTES).read_to_end(&mut bytes)?;
        let stored: Stored = serde_json::from_slice(&bytes).map_err(io::Error::other)?;
        if stored.version != 1 {
            return Err(io::Error::other("unknown version"));
        }
        Ok(stored.shortcuts)
    }

    fn save(&self) -> io::Result<()> {
        let Some(path) = &self.path else {
            return Ok(());
        };
        FilePositions::prepare_storage(path)?;
        let bytes = serde_json::to_vec_pretty(&Stored {
            version: 1,
            shortcuts: self.shortcuts.clone(),
        })
        .map_err(io::Error::other)?;
        let draft = path.with_file_name(format!(".desktop-apps-{}", std::process::id()));
        let _ = fs::remove_file(&draft);
        let written = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(&draft)
            .and_then(|mut file| file.write_all(&bytes))
            .and_then(|()| fs::rename(&draft, path));
        if written.is_err() {
            let _ = fs::remove_file(&draft);
        }
        written
    }

    fn shown(&self, name: &OsStr, rice: &str) -> bool {
        name.to_str()
            .and_then(|name| self.shortcuts.get(name))
            .is_none_or(|rices| rices.iter().any(|owner| owner == rice))
    }

    /// Leave only what `rice` shows.
    pub fn filter(&self, snapshot: &mut Snapshot, rice: &str) {
        snapshot
            .entries
            .retain(|entry| self.shown(&entry.key.name, rice));
    }

    /// Whether this rice's Desktop already has the application.
    pub fn present(&self, desktop: &Path, action: &str, rice: &str) -> bool {
        id(action).is_some_and(|id| {
            fs::symlink_metadata(desktop.join(id)).is_ok() && self.shown(OsStr::new(id), rice)
        })
    }

    /// Put the application on the Desktop of `rice` only.
    pub fn add(&mut self, desktop: &Path, app: &App, rice: &str) -> io::Result<()> {
        let created = add(desktop, app)?;
        let name = id(&app.action).ok_or(io::ErrorKind::InvalidInput)?;
        if created {
            self.shortcuts
                .insert(name.to_owned(), vec![rice.to_owned()]);
        } else if let Some(rices) = self.shortcuts.get_mut(name) {
            if !rices.iter().any(|owner| owner == rice) {
                rices.push(rice.to_owned());
            }
        }
        // Forget files that are gone, so a later one of that name starts new.
        self.shortcuts
            .retain(|name, _| fs::symlink_metadata(desktop.join(name)).is_ok());
        if let Err(error) = self.save() {
            // The file is there; after a restart every rice shows it.
            eprintln!("RicePlate: cannot note whose shortcut this is: {error}");
        }
        Ok(())
    }

    /// Take the shortcut off this rice. `Ok(false)`: no other rice shows the
    /// file, so it is for the caller to delete.
    pub fn release(&mut self, name: &OsStr, rice: &str) -> io::Result<bool> {
        let Some(rices) = name.to_str().and_then(|name| self.shortcuts.get_mut(name)) else {
            return Ok(false);
        };
        if rices.iter().all(|owner| owner == rice) {
            return Ok(false);
        }
        rices.retain(|owner| owner != rice);
        self.save().map(|()| true)
    }
}

/// Copy the application's entry to the Desktop. `Ok(false)` when an entry with
/// that name is already there; it is never overwritten.
fn add(desktop: &Path, app: &App) -> io::Result<bool> {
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
        assert!(add(&desktop, &browser).unwrap());
        let target = desktop.join("org.web-Browser.desktop");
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

    #[test]
    fn every_rice_has_its_own_shortcuts() {
        let root = std::env::temp_dir().join(format!("ricebowl-owners-{}", std::process::id()));
        let _ = fs::remove_dir_all(&root);
        let desktop = root.join("Desktop");
        let config = root.join("config");
        fs::create_dir_all(&desktop).unwrap();
        fs::create_dir_all(&config).unwrap();
        let source = root.join("web.desktop");
        fs::write(&source, "[Desktop Entry]\nName=Browser\n").unwrap();
        let browser = app("desktop:web.desktop", source);
        let notes = config.join("ricebowl/desktop-apps.json");
        let name = OsStr::new("web.desktop");

        let mut owners = Owners::load_at(notes.clone());
        owners.add(&desktop, &browser, "win10").unwrap();
        fs::write(desktop.join("letter.txt"), "hello").unwrap();

        let mut owners = Owners::load_at(notes.clone());
        assert!(owners.present(&desktop, &browser.action, "win10"));
        assert!(!owners.present(&desktop, &browser.action, "meridian"));
        let names = |owners: &Owners, rice: &str| {
            let mut snapshot = crate::desktop_layout::inventory::scan(&desktop).unwrap();
            owners.filter(&mut snapshot, rice);
            let mut names: Vec<_> = snapshot.entries.into_iter().map(|e| e.key.name).collect();
            names.sort();
            names
        };
        assert_eq!(names(&owners, "win10"), ["letter.txt", "web.desktop"]);
        assert_eq!(names(&owners, "meridian"), ["letter.txt"]);

        owners.add(&desktop, &browser, "meridian").unwrap();
        assert!(
            owners.release(name, "win10").unwrap(),
            "Meridian keeps the file"
        );
        assert_eq!(names(&owners, "win10"), ["letter.txt"]);
        assert!(
            !owners.release(name, "meridian").unwrap(),
            "last one deletes"
        );

        // Deleted by hand and added again: it starts with one rice.
        fs::remove_file(desktop.join(name)).unwrap();
        owners.add(&desktop, &browser, "xp-luna").unwrap();
        let owners = Owners::load_at(notes.clone());
        assert!(!owners.present(&desktop, &browser.action, "meridian"));

        // A file the user put there belongs to every rice; so do broken notes.
        fs::write(&notes, "{").unwrap();
        assert!(Owners::load_at(notes).present(&desktop, &browser.action, "meridian"));
        fs::remove_dir_all(&root).unwrap();
    }
}
