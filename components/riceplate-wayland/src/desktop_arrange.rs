//! XP desktop menu backends: real Arrange Icons By ordering of the Desktop
//! files, the persisted menu choices, and Paste of clipboard files.
//!
//! Nothing here touches Wayland state; the shell only calls these functions.

use std::{
    ffi::OsString,
    fs,
    io::{self, Read, Write},
    os::unix::fs::OpenOptionsExt,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    time::{Duration, Instant, UNIX_EPOCH},
};

use serde::{Deserialize, Serialize};

use crate::{desktop_context::ArrangeBy, desktop_layout::inventory};

/// Owner-private choices of the empty-desktop menu.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(default)]
pub struct Prefs {
    pub arranged_by: Option<String>,
    pub auto_arrange: bool,
    pub icons_shown: bool,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            arranged_by: None,
            auto_arrange: false,
            icons_shown: true,
        }
    }
}

impl Prefs {
    pub fn order(&self) -> Option<ArrangeBy> {
        self.arranged_by.as_deref().and_then(ArrangeBy::from_id)
    }

    fn default_path() -> Option<PathBuf> {
        let root = crate::luna_live_prefs::directory()?;
        Some(root.join("luna-desktop-menu.json"))
    }

    pub fn load() -> Self {
        Self::default_path()
            .map(|path| Self::load_at(&path))
            .unwrap_or_default()
    }

    pub fn load_at(path: &Path) -> Self {
        let Ok(meta) = fs::symlink_metadata(path) else {
            return Self::default();
        };
        if !meta.is_file() || meta.len() > 4096 {
            return Self::default();
        }
        fs::read(path)
            .ok()
            .and_then(|bytes| serde_json::from_slice(&bytes).ok())
            .unwrap_or_default()
    }

    pub fn save(&self) -> io::Result<()> {
        let path = Self::default_path().ok_or(io::ErrorKind::NotFound)?;
        self.save_at(&path)
    }

    pub fn save_at(&self, path: &Path) -> io::Result<()> {
        if let Some(dir) = path.parent() {
            fs::create_dir_all(dir)?;
        }
        let temp = path.with_extension("json.tmp");
        let _ = fs::remove_file(&temp);
        let mut file = fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW)
            .open(&temp)?;
        file.write_all(&serde_json::to_vec(self).map_err(io::Error::other)?)?;
        file.sync_all()?;
        fs::rename(&temp, path)
    }
}

fn mtime_secs(root: &Path, name: &std::ffi::OsStr) -> u64 {
    fs::symlink_metadata(root.join(name))
        .and_then(|meta| meta.modified())
        .ok()
        .and_then(|time| time.duration_since(UNIX_EPOCH).ok())
        .map_or(0, |d| d.as_secs())
}

/// Reorder `entries` for XP's Arrange Icons By. Folders come first; ties break
/// by name. Size and Modified list the largest/newest first, Type groups by
/// extension. Sizes come from the inventory stamp, times from the file itself.
pub fn sort_entries(entries: &mut [inventory::Entry], order: ArrangeBy, root: &Path) {
    let is_dir = |e: &inventory::Entry| e.kind == inventory::Kind::Directory;
    let name = |e: &inventory::Entry| e.key.name.to_string_lossy().to_lowercase();
    let ext = |e: &inventory::Entry| {
        if is_dir(e) {
            return String::new();
        }
        Path::new(&e.key.name)
            .extension()
            .map(|x| x.to_string_lossy().to_lowercase())
            .unwrap_or_default()
    };
    match order {
        ArrangeBy::Name => entries.sort_by_cached_key(|e| (!is_dir(e), name(e))),
        ArrangeBy::Size => entries.sort_by_cached_key(|e| {
            let size = if is_dir(e) { 0 } else { e.stamp.size };
            (!is_dir(e), std::cmp::Reverse(size), name(e))
        }),
        ArrangeBy::Type => entries.sort_by_cached_key(|e| (!is_dir(e), ext(e), name(e))),
        ArrangeBy::Modified => entries
            .sort_by_cached_key(|e| (std::cmp::Reverse(mtime_secs(root, &e.key.name)), name(e))),
    }
}

// ---------------------------------------------------------------------------
// Paste
// ---------------------------------------------------------------------------

const PASTE_TIMEOUT: Duration = Duration::from_millis(600);
const MAX_PASTE_ITEMS: usize = 64;
const MAX_URI_LIST: u64 = 64 * 1024;

fn run_wl_paste(args: &[&str], limit: u64) -> Option<Vec<u8>> {
    let mut child = Command::new("wl-paste")
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let mut out = child.stdout.take()?;
    let reader = std::thread::spawn(move || {
        let mut data = Vec::new();
        let _ = (&mut out).take(limit).read_to_end(&mut data);
        data
    });
    let start = Instant::now();
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) if start.elapsed() < PASTE_TIMEOUT => {
                std::thread::sleep(Duration::from_millis(5))
            }
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                break None;
            }
        }
    };
    let data = reader.join().ok()?;
    status.filter(|s| s.success()).map(|_| data)
}

/// The clipboard advertises file URIs (`wl-paste --list-types`).
pub fn clipboard_has_files() -> bool {
    run_wl_paste(&["--list-types"], 4096)
        .is_some_and(|types| types_offer_files(&String::from_utf8_lossy(&types)))
}

pub fn types_offer_files(list: &str) -> bool {
    list.lines().any(|t| t.trim() == "text/uri-list")
}

pub fn clipboard_file_paths() -> Vec<PathBuf> {
    run_wl_paste(&["--no-newline", "--type", "text/uri-list"], MAX_URI_LIST)
        .map(|bytes| parse_uri_list(&String::from_utf8_lossy(&bytes)))
        .unwrap_or_default()
}

fn percent_decode(text: &str) -> Option<Vec<u8>> {
    let bytes = text.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' {
            let hex = text.get(i + 1..i + 3)?;
            out.push(u8::from_str_radix(hex, 16).ok()?);
            i += 3;
        } else {
            out.push(bytes[i]);
            i += 1;
        }
    }
    Some(out)
}

/// Absolute local paths from a `text/uri-list` (comments, other schemes and
/// remote hosts are dropped).
pub fn parse_uri_list(list: &str) -> Vec<PathBuf> {
    use std::os::unix::ffi::OsStringExt;
    list.lines()
        .map(str::trim)
        .filter(|line| !line.is_empty() && !line.starts_with('#'))
        .filter_map(|line| line.strip_prefix("file://"))
        .filter_map(|rest| {
            let path = if rest.starts_with('/') {
                rest
            } else {
                rest.strip_prefix("localhost")
                    .filter(|p| p.starts_with('/'))?
            };
            let decoded = percent_decode(path)?;
            if decoded.contains(&0) {
                return None;
            }
            Some(PathBuf::from(OsString::from_vec(decoded)))
        })
        .take(MAX_PASTE_ITEMS)
        .collect()
}

/// XP's collision name: "Copy of X", "Copy (2) of X" (German "Kopie von X").
pub fn copy_name(original: &str, attempt: u32) -> String {
    if attempt <= 1 {
        format!("{} {original}", crate::ui_language::t("Copy of"))
    } else {
        let prefix = crate::ui_language::tf(crate::ui_language::t("Copy ({}) of"), &[&attempt]);
        format!("{prefix} {original}")
    }
}

/// The first free name for `source` in `desktop`: its own name when free,
/// else the XP copy names. `taken` holds names chosen earlier in the same paste.
pub fn paste_target(desktop: &Path, source: &Path, taken: &[PathBuf]) -> Option<PathBuf> {
    let name = source.file_name()?.to_str()?;
    let free = |candidate: &Path| {
        !taken.iter().any(|t| t == candidate) && fs::symlink_metadata(candidate).is_err()
    };
    let plain = desktop.join(name);
    if free(&plain) {
        return Some(plain);
    }
    (1..100)
        .map(|n| desktop.join(copy_name(name, n)))
        .find(|c| free(c))
}

/// Plan the copies: only regular files and folders, never a symlink, never the
/// Desktop itself or one of its parents, and each with a unique target.
pub fn plan_paste(desktop: &Path, sources: &[PathBuf]) -> Vec<(PathBuf, PathBuf)> {
    let mut plan: Vec<(PathBuf, PathBuf)> = Vec::new();
    for source in sources {
        if !source.is_absolute() {
            continue;
        }
        let Ok(meta) = fs::symlink_metadata(source) else {
            continue;
        };
        if !(meta.is_file() || meta.is_dir()) || desktop.starts_with(source) {
            continue;
        }
        let taken: Vec<PathBuf> = plan.iter().map(|(_, to)| to.clone()).collect();
        if let Some(target) = paste_target(desktop, source, &taken) {
            plan.push((source.clone(), target));
        }
    }
    plan
}

/// One `cp -a --no-clobber` per item; the Desktop watcher picks the files up.
pub fn start_paste(desktop: &Path, sources: &[PathBuf]) -> Vec<Child> {
    plan_paste(desktop, sources)
        .into_iter()
        .filter_map(|(from, to)| {
            Command::new("cp")
                .args(["-a", "--no-clobber", "--no-target-directory", "--"])
                .arg(from)
                .arg(to)
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .spawn()
                .ok()
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::{ffi::OsStrExt, fs::MetadataExt};

    fn dir(tag: &str) -> PathBuf {
        let path = std::env::temp_dir().join(format!("rb-arr-{tag}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        path
    }

    fn entry(root: &Path, name: &str) -> inventory::Entry {
        let meta = fs::symlink_metadata(root.join(name)).unwrap();
        inventory::Entry {
            key: inventory::Key {
                device: meta.dev(),
                inode: meta.ino(),
                name: OsString::from(name),
            },
            kind: if meta.is_dir() {
                inventory::Kind::Directory
            } else {
                inventory::Kind::File
            },
            label: name.to_owned(),
            icon_source: None,
            stamp: inventory::Stamp {
                size: meta.size(),
                ..Default::default()
            },
            birth: None,
        }
    }

    fn names(entries: &[inventory::Entry]) -> Vec<String> {
        entries
            .iter()
            .map(|e| e.key.name.to_string_lossy().into_owned())
            .collect()
    }

    fn set_mtime(path: &Path, secs: i64) {
        let times = [
            libc::timespec {
                tv_sec: secs,
                tv_nsec: 0,
            },
            libc::timespec {
                tv_sec: secs,
                tv_nsec: 0,
            },
        ];
        let c = std::ffi::CString::new(path.as_os_str().as_bytes()).unwrap();
        assert_eq!(
            unsafe { libc::utimensat(libc::AT_FDCWD, c.as_ptr(), times.as_ptr(), 0) },
            0
        );
    }

    #[test]
    fn arrange_orders_are_real_name_size_type_and_mtime() {
        let root = dir("sort");
        fs::write(root.join("b.txt"), vec![0; 10]).unwrap();
        fs::write(root.join("a.png"), vec![0; 300]).unwrap();
        fs::write(root.join("C.doc"), vec![0; 50]).unwrap();
        fs::create_dir(root.join("Zeta")).unwrap();
        set_mtime(&root.join("b.txt"), 3_000);
        set_mtime(&root.join("a.png"), 1_000);
        set_mtime(&root.join("C.doc"), 2_000);
        set_mtime(&root.join("Zeta"), 500);
        let make = || {
            ["b.txt", "a.png", "C.doc", "Zeta"]
                .map(|n| entry(&root, n))
                .to_vec()
        };
        let mut v = make();
        sort_entries(&mut v, ArrangeBy::Name, &root);
        assert_eq!(names(&v), ["Zeta", "a.png", "b.txt", "C.doc"]);
        let mut v = make();
        sort_entries(&mut v, ArrangeBy::Size, &root);
        assert_eq!(names(&v), ["Zeta", "a.png", "C.doc", "b.txt"]);
        let mut v = make();
        sort_entries(&mut v, ArrangeBy::Type, &root);
        assert_eq!(names(&v), ["Zeta", "C.doc", "a.png", "b.txt"]);
        let mut v = make();
        sort_entries(&mut v, ArrangeBy::Modified, &root);
        assert_eq!(names(&v), ["b.txt", "C.doc", "a.png", "Zeta"]);
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn paste_copies_with_unique_xp_names_and_skips_unsafe_sources() {
        let desktop = dir("pd");
        let other = dir("po");
        fs::write(other.join("note.txt"), b"x").unwrap();
        fs::write(desktop.join("note.txt"), b"old").unwrap();
        fs::write(desktop.join("Copy of note.txt"), b"old").unwrap();
        fs::create_dir(other.join("Folder")).unwrap();
        fs::write(other.join("fresh.txt"), b"y").unwrap();
        std::os::unix::fs::symlink(other.join("fresh.txt"), other.join("link")).unwrap();
        let sources = vec![
            other.join("note.txt"),
            other.join("note.txt"),
            other.join("Folder"),
            other.join("fresh.txt"),
            other.join("link"),
            other.join("missing"),
            PathBuf::from("relative"),
            desktop.clone(),
        ];
        let plan = plan_paste(&desktop, &sources);
        let targets: Vec<_> = plan
            .iter()
            .map(|(_, to)| to.file_name().unwrap().to_string_lossy().into_owned())
            .collect();
        assert_eq!(
            targets,
            [
                "Copy (2) of note.txt",
                "Copy (3) of note.txt",
                "Folder",
                "fresh.txt"
            ]
        );
        for child in &mut start_paste(&desktop, &sources) {
            assert!(child.wait().unwrap().success());
        }
        assert_eq!(fs::read(desktop.join("note.txt")).unwrap(), b"old");
        assert_eq!(
            fs::read(desktop.join("Copy (2) of note.txt")).unwrap(),
            b"x"
        );
        assert!(desktop.join("Folder").is_dir());
        assert!(desktop.join("fresh.txt").is_file());
        assert!(!desktop.join("link").exists());
        fs::remove_dir_all(&desktop).unwrap();
        fs::remove_dir_all(&other).unwrap();
    }

    #[test]
    fn clipboard_uri_lists_parse_and_gate_the_paste_row() {
        assert!(types_offer_files("text/plain\ntext/uri-list\n"));
        assert!(!types_offer_files("text/plain\nimage/png\n"));
        assert!(!types_offer_files(""));
        let list = "# c\r\nfile:///tmp/a%20b.txt\r\nhttps://x/y\r\nfile://localhost/tmp/c\r\nfile://host/tmp/d\r\n";
        assert_eq!(
            parse_uri_list(list),
            [PathBuf::from("/tmp/a b.txt"), PathBuf::from("/tmp/c")]
        );
        assert!(parse_uri_list("file:///tmp/%zz\nfile:///a%00b").is_empty());
        assert_eq!(copy_name("x.txt", 1), "Copy of x.txt");
        assert_eq!(copy_name("x.txt", 2), "Copy (2) of x.txt");
    }

    #[test]
    fn prefs_round_trip_private_and_survive_garbage() {
        let root = dir("prefs");
        let path = root.join("cfg").join("luna-desktop-menu.json");
        assert_eq!(Prefs::load_at(&path), Prefs::default());
        let prefs = Prefs {
            arranged_by: Some("modified".into()),
            auto_arrange: true,
            icons_shown: false,
        };
        prefs.save_at(&path).unwrap();
        assert_eq!(Prefs::load_at(&path), prefs);
        assert_eq!(Prefs::load_at(&path).order(), Some(ArrangeBy::Modified));
        assert_eq!(fs::metadata(&path).unwrap().mode() & 0o077, 0);
        fs::write(&path, b"not json").unwrap();
        assert_eq!(Prefs::load_at(&path), Prefs::default());
        fs::remove_dir_all(&root).unwrap();
    }
}
