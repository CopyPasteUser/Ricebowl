//! Owner-private preferences for which built-in desktop icons appear on Meridian.
//!
//! Stored in `~/.config/ricebowl/meridian-desktop-icons.json` (version 1, 0600,
//! atomic rename) and reloaded live via `luna_live_prefs`.

use std::{
    collections::BTreeSet,
    env,
    fs::{self, OpenOptions},
    io::{Read, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
    path::Path,
};

use serde::{Deserialize, Serialize};

use crate::{recipe::DesktopIcon, ui_language::t};

const FILE_NAME: &str = "meridian-desktop-icons.json";
const MAX_BYTES: u64 = 2048;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Prefs {
    pub files: bool,
    pub trash: bool,
    pub home: bool,
    pub downloads: bool,
    pub pictures: bool,
    pub music: bool,
    pub drives: bool,
    pub removable_drives: bool,
    pub network: bool,
    pub hidden_actions: BTreeSet<String>,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            files: true,
            trash: true,
            home: false,
            downloads: false,
            pictures: false,
            music: false,
            drives: false,
            removable_drives: true,
            network: true,
            hidden_actions: BTreeSet::new(),
        }
    }
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct RawPrefs {
    version: u8,
    #[serde(default = "default_true")]
    files: bool,
    #[serde(default = "default_true")]
    trash: bool,
    #[serde(default)]
    home: bool,
    #[serde(default)]
    downloads: bool,
    #[serde(default)]
    pictures: bool,
    #[serde(default)]
    music: bool,
    #[serde(default)]
    drives: bool,
    #[serde(default = "default_true")]
    removable_drives: bool,
    #[serde(default = "default_true")]
    network: bool,
    #[serde(default)]
    hidden_actions: Vec<String>,
}

fn default_true() -> bool {
    true
}

pub fn load() -> Prefs {
    if env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1") {
        return Prefs::default();
    }
    let Some(dir) = crate::luna_live_prefs::directory() else {
        return Prefs::default();
    };
    load_at(&dir.join(FILE_NAME))
}

pub fn load_at(path: &Path) -> Prefs {
    let Some(parent) = path.parent() else {
        return Prefs::default();
    };
    let Ok(parent_meta) = fs::symlink_metadata(parent) else {
        return Prefs::default();
    };
    let uid = unsafe { libc::geteuid() };
    if !parent_meta.is_dir()
        || parent_meta.uid() != uid
        || parent_meta.permissions().mode() & 0o077 != 0
    {
        return Prefs::default();
    }
    let Ok(file) = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(path)
    else {
        return Prefs::default();
    };
    let Ok(meta) = file.metadata() else {
        return Prefs::default();
    };
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_BYTES
    {
        return Prefs::default();
    }
    let mut raw = Vec::with_capacity(meta.len() as usize);
    if file.take(MAX_BYTES + 1).read_to_end(&mut raw).is_err() || raw.len() as u64 > MAX_BYTES {
        return Prefs::default();
    }
    let Ok(parsed) = serde_json::from_slice::<RawPrefs>(&raw) else {
        return Prefs::default();
    };
    if parsed.version != 1 {
        return Prefs::default();
    }
    Prefs {
        files: parsed.files,
        trash: parsed.trash,
        home: parsed.home,
        downloads: parsed.downloads,
        pictures: parsed.pictures,
        music: parsed.music,
        drives: parsed.drives,
        removable_drives: parsed.removable_drives,
        network: parsed.network,
        hidden_actions: parsed.hidden_actions.into_iter().collect(),
    }
}

pub fn hide_action(prefs: &mut Prefs, action: &str) {
    let key = action.trim();
    if key.is_empty() || key.len() > 64 {
        return;
    }
    prefs.hidden_actions.insert(key.to_owned());
    match key {
        "documents" => prefs.files = false,
        "trash" => prefs.trash = false,
        "files" => prefs.home = false,
        "downloads" => prefs.downloads = false,
        "pictures" => prefs.pictures = false,
        "music" => prefs.music = false,
        "computer" => prefs.drives = false,
        "network" => prefs.network = false,
        _ => {}
    }
    if env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1") {
        return;
    }
    let Some(dir) = crate::luna_live_prefs::directory() else {
        return;
    };
    let _ = save_at(&dir.join(FILE_NAME), prefs);
}

fn save_at(path: &Path, prefs: &Prefs) -> std::io::Result<()> {
    let Some(parent) = path.parent() else {
        return Ok(());
    };
    fs::create_dir_all(parent)?;
    let _ = fs::set_permissions(parent, fs::Permissions::from_mode(0o700));
    let raw = RawPrefs {
        version: 1,
        files: prefs.files,
        trash: prefs.trash,
        home: prefs.home,
        downloads: prefs.downloads,
        pictures: prefs.pictures,
        music: prefs.music,
        drives: prefs.drives,
        removable_drives: prefs.removable_drives,
        network: prefs.network,
        hidden_actions: prefs.hidden_actions.iter().cloned().collect(),
    };
    let bytes = serde_json::to_vec(&raw).map_err(std::io::Error::other)?;
    let tmp = parent.join(".meridian-desktop-icons.json.tmp");
    {
        let mut f = OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(&tmp)?;
        f.write_all(&bytes)?;
        f.sync_all()?;
    }
    fs::rename(&tmp, path)
}

pub fn action_visible(prefs: &Prefs, action: &str) -> bool {
    if prefs.hidden_actions.contains(action) {
        return false;
    }
    match action {
        "documents" => prefs.files,
        "trash" => prefs.trash,
        "files" => prefs.home,
        "downloads" => prefs.downloads,
        "pictures" => prefs.pictures,
        "music" => prefs.music,
        "computer" => prefs.drives,
        "network" => prefs.network,
        _ => true,
    }
}

pub fn extra_shortcuts() -> Vec<DesktopIcon> {
    vec![
        DesktopIcon {
            label: t("Home Folder").to_owned(),
            action: "files".to_owned(),
            x: 8,
            y: 296,
        },
        DesktopIcon {
            label: "Downloads".to_owned(),
            action: "downloads".to_owned(),
            x: 8,
            y: 400,
        },
        DesktopIcon {
            label: t("Pictures").to_owned(),
            action: "pictures".to_owned(),
            x: 8,
            y: 504,
        },
        DesktopIcon {
            label: t("Music").to_owned(),
            action: "music".to_owned(),
            x: 8,
            y: 608,
        },
        DesktopIcon {
            label: t("Drives").to_owned(),
            action: "computer".to_owned(),
            x: 8,
            y: 712,
        },
    ]
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temp_dir(tag: &str) -> PathBuf {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("rb-mdi-{tag}-{}-{nonce}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        fs::set_permissions(&dir, fs::Permissions::from_mode(0o700)).unwrap();
        dir
    }

    #[test]
    fn defaults_preserve_files_trash_and_removable_drives_only() {
        let prefs = Prefs::default();
        assert!(action_visible(&prefs, "documents"));
        assert!(action_visible(&prefs, "trash"));
        assert!(prefs.removable_drives);
        assert!(!action_visible(&prefs, "files"));
        assert!(!action_visible(&prefs, "downloads"));
        assert!(!action_visible(&prefs, "pictures"));
        assert!(!action_visible(&prefs, "music"));
        assert!(!action_visible(&prefs, "computer"));
    }

    #[test]
    fn loads_valid_private_file_and_rejects_bad_versions_unknown_fields_and_loose_modes() {
        let dir = temp_dir("valid");
        let path = dir.join(FILE_NAME);
        fs::write(
            &path,
            br#"{"version":1,"files":false,"trash":true,"home":true,"downloads":true,"pictures":false,"music":true,"drives":true,"removable_drives":false}"#,
        )
        .unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        let loaded = load_at(&path);
        assert_eq!(
            loaded,
            Prefs {
                files: false,
                trash: true,
                home: true,
                downloads: true,
                pictures: false,
                music: true,
                drives: true,
                removable_drives: false,
                network: true,
                hidden_actions: BTreeSet::new(),
            }
        );

        fs::write(&path, br#"{"version":2,"home":true}"#).unwrap();
        assert_eq!(load_at(&path), Prefs::default());

        fs::write(&path, br#"{"version":1,"home":true,"extra":1}"#).unwrap();
        assert_eq!(load_at(&path), Prefs::default());

        fs::write(&path, br#"{"version":1,"home":true}"#).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert_eq!(load_at(&path), Prefs::default());

        fs::remove_dir_all(&dir).unwrap();
    }
}
