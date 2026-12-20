//! Owner-chosen Desktop icons and the small file actions of the Desktop
//! context menus (Copy, Duplicate, Change Icon…).
//!
//! The picture map lives in `$XDG_CONFIG_HOME/ricebowl/desktop-icons.json`
//! (`{"version": 1, "icons": {"/abs/item": "/abs/picture.png"}}`), written by
//! `ricebowl de desktop-icon`. It is read as bounded data: only absolute
//! `.png`/`.svg` pictures are kept, nothing is executed.

use std::collections::HashMap;
use std::io;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};

const MAX_BYTES: u64 = 64 * 1024;
const MAX_ENTRIES: usize = 512;

pub fn config_path() -> Option<PathBuf> {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    Some(base.join("ricebowl").join("desktop-icons.json"))
}

pub fn load() -> HashMap<PathBuf, PathBuf> {
    config_path()
        .and_then(|path| load_from(&path))
        .unwrap_or_default()
}

pub fn load_from(path: &Path) -> Option<HashMap<PathBuf, PathBuf>> {
    let meta = std::fs::symlink_metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_BYTES {
        return None;
    }
    let value: serde_json::Value = serde_json::from_slice(&std::fs::read(path).ok()?).ok()?;
    if value.get("version").and_then(serde_json::Value::as_u64) != Some(1) {
        return None;
    }
    let icons = value.get("icons")?.as_object()?;
    Some(
        icons
            .iter()
            .take(MAX_ENTRIES)
            .filter_map(|(item, picture)| {
                let (item, picture) = (PathBuf::from(item), PathBuf::from(picture.as_str()?));
                let picture_ok = picture.is_absolute()
                    && picture
                        .extension()
                        .is_some_and(|e| {
                            e.eq_ignore_ascii_case("png") || e.eq_ignore_ascii_case("svg")
                        });
                (item.is_absolute() && picture_ok).then_some((item, picture))
            })
            .collect(),
    )
}

/// The owner's icon theme for a rice, from
/// `$XDG_CONFIG_HOME/ricebowl/icon-theme.json` (`{"version": 1, "themes":
/// {"meridian": "Papirus"}}`, keyed by look); `None` keeps the rice's own icons.
pub fn icon_theme_for(look: &str) -> Option<String> {
    let path = config_path()?.with_file_name("icon-theme.json");
    icon_theme_from(&path, look)
}

pub fn icon_theme_from(path: &Path, recipe_id: &str) -> Option<String> {
    let meta = std::fs::symlink_metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_BYTES {
        return None;
    }
    let value: serde_json::Value = serde_json::from_slice(&std::fs::read(path).ok()?).ok()?;
    if value.get("version").and_then(serde_json::Value::as_u64) != Some(1) {
        return None;
    }
    value
        .pointer(&format!("/themes/{recipe_id}"))
        .and_then(serde_json::Value::as_str)
        .map(str::to_owned)
}

/// `file://` URI with every byte outside the unreserved set percent-encoded.
pub fn file_uri(path: &Path) -> String {
    use std::os::unix::ffi::OsStrExt;
    let mut out = String::from("file://");
    for &byte in path.as_os_str().as_bytes() {
        if byte.is_ascii_alphanumeric() || b"/-_.~".contains(&byte) {
            out.push(byte as char);
        } else {
            out.push_str(&format!("%{byte:02X}"));
        }
    }
    out
}

/// Copy: put the item on the clipboard as a file, like a file manager does.
pub fn copy_to_clipboard(path: &Path) -> io::Result<Child> {
    Command::new("wl-copy")
        .args(["--type", "text/uri-list", &file_uri(path)])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
}

/// "Report copy.txt", "Report copy 2.txt", … : the first free name.
pub fn duplicate_name(path: &Path) -> Option<PathBuf> {
    let parent = path.parent()?;
    let is_dir = path.is_dir();
    let name = path.file_name()?.to_string_lossy().into_owned();
    let (stem, ext) = match name.rfind('.') {
        Some(dot) if dot > 0 && !is_dir => (&name[..dot], &name[dot..]),
        _ => (name.as_str(), ""),
    };
    (1..100).find_map(|n| {
        let suffix = if n == 1 {
            " copy".to_owned()
        } else {
            format!(" copy {n}")
        };
        let candidate = parent.join(format!("{stem}{suffix}{ext}"));
        (!candidate.exists() && std::fs::symlink_metadata(&candidate).is_err()).then_some(candidate)
    })
}

/// Duplicate a regular file or folder next to itself. Symlinks are refused
/// (Desktop symlinks stay inert); nothing is ever overwritten.
pub fn duplicate(path: &Path) -> io::Result<Child> {
    let meta = std::fs::symlink_metadata(path)?;
    if !(meta.is_file() || meta.is_dir()) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "not a file or folder",
        ));
    }
    let target = duplicate_name(path)
        .ok_or_else(|| io::Error::new(io::ErrorKind::AlreadyExists, "no free name"))?;
    Command::new("cp")
        .args(["-a", "--no-clobber", "--no-target-directory", "--"])
        .arg(path)
        .arg(target)
        .stdin(Stdio::null())
        .spawn()
}

/// Change Icon…: the picture chooser of the settings helper. It writes the
/// map and asks the shell to refresh.
pub fn change_icon(cli: &str, path: &Path) -> io::Result<Child> {
    Command::new(cli)
        .args(["de", "desktop-icon", "--item"])
        .arg(path)
        .stdin(Stdio::null())
        .spawn()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn map_keeps_only_absolute_pictures() {
        let dir = std::env::temp_dir().join(format!("rb-icons-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("desktop-icons.json");
        std::fs::write(
            &file,
            r#"{"version":1,"icons":{"/home/a/Report.txt":"/pics/r.png","/home/a/x":"rel.png","/home/a/y":"/pics/y.exe","rel":"/pics/z.svg"}}"#,
        )
        .unwrap();
        let map = load_from(&file).unwrap();
        assert_eq!(map.len(), 1);
        assert_eq!(
            map[Path::new("/home/a/Report.txt")],
            PathBuf::from("/pics/r.png")
        );
        std::fs::write(&file, r#"{"version":2,"icons":{}}"#).unwrap();
        assert!(load_from(&file).is_none());
        std::fs::remove_dir_all(dir).ok();
    }

    #[test]
    fn uri_is_percent_encoded() {
        assert_eq!(
            file_uri(Path::new("/home/s/My File#1.txt")),
            "file:///home/s/My%20File%231.txt"
        );
    }

    #[test]
    fn duplicate_names_count_up_and_keep_the_extension() {
        let dir = std::env::temp_dir().join(format!("rb-dup-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("Report.txt");
        std::fs::write(&file, "x").unwrap();
        assert_eq!(duplicate_name(&file).unwrap(), dir.join("Report copy.txt"));
        std::fs::write(dir.join("Report copy.txt"), "x").unwrap();
        assert_eq!(
            duplicate_name(&file).unwrap(),
            dir.join("Report copy 2.txt")
        );
        let folder = dir.join("Photos.2024");
        std::fs::create_dir_all(&folder).unwrap();
        assert_eq!(
            duplicate_name(&folder).unwrap(),
            dir.join("Photos.2024 copy")
        );
        std::fs::remove_dir_all(dir).ok();
    }
}
