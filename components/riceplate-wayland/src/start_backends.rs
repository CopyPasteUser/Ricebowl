//! Real system state behind XP Start entries (LX4): the desktop's default
//! web/mail handler and printer availability. Read-only and bounded; no
//! setting is ever changed and nothing here launches anything.
//!
//! Default handlers follow the XDG MIME Applications specification, the
//! same `mimeapps.list` `[Default Applications]` lookup `gio mime
//! x-scheme-handler/http` performs, done in-process so opening Start never
//! spawns a helper. The result must still be an installed, visible desktop
//! entry (the caller checks), else the fixed preference list applies.

use std::{
    env,
    fs::OpenOptions,
    io::Read,
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    time::{Duration, Instant},
};

const MAX_LIST_BYTES: u64 = 64 * 1024;
const MAX_LISTS: usize = 24;

/// Bounded, no-symlink read of a small regular text file.
pub(crate) fn read_small(path: &Path, limit: u64) -> Option<String> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK)
        .open(path)
        .ok()?;
    let info = file.metadata().ok()?;
    if (info.mode() & libc::S_IFMT) != libc::S_IFREG || info.len() > limit {
        return None;
    }
    let mut bytes = Vec::new();
    file.take(limit + 1).read_to_end(&mut bytes).ok()?;
    if bytes.len() as u64 > limit {
        return None;
    }
    String::from_utf8(bytes).ok()
}

fn split_dirs(value: Option<std::ffi::OsString>, fallback: &str) -> Vec<PathBuf> {
    let value = value
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| fallback.into());
    env::split_paths(&value)
        .filter(|path| path.is_absolute())
        .take(8)
        .collect()
}

/// Spec order: config home, config dirs, data home/applications, data
/// dirs/applications; each with `$desktop-mimeapps.list` first.
pub fn mimeapps_lists() -> Vec<PathBuf> {
    let home = env::var_os("HOME").map(PathBuf::from);
    let config_home = env::var_os("XDG_CONFIG_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| home.as_ref().map(|home| home.join(".config")));
    let data_home = env::var_os("XDG_DATA_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| home.as_ref().map(|home| home.join(".local/share")));
    let mut dirs: Vec<PathBuf> = Vec::new();
    dirs.extend(config_home.into_iter().filter(|path| path.is_absolute()));
    dirs.extend(split_dirs(env::var_os("XDG_CONFIG_DIRS"), "/etc/xdg"));
    dirs.extend(
        data_home
            .into_iter()
            .filter(|path| path.is_absolute())
            .map(|path| path.join("applications")),
    );
    dirs.extend(
        split_dirs(env::var_os("XDG_DATA_DIRS"), "/usr/local/share:/usr/share")
            .into_iter()
            .map(|path| path.join("applications")),
    );
    let desktops: Vec<String> = env::var("XDG_CURRENT_DESKTOP")
        .unwrap_or_default()
        .split(':')
        .filter(|name| {
            !name.is_empty() && name.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
        })
        .take(4)
        .map(str::to_ascii_lowercase)
        .collect();
    let mut lists = Vec::new();
    for dir in dirs {
        for desktop in &desktops {
            lists.push(dir.join(format!("{desktop}-mimeapps.list")));
        }
        lists.push(dir.join("mimeapps.list"));
    }
    lists.truncate(MAX_LISTS);
    lists
}

/// Desktop IDs listed as `[Default Applications]` for `mime` in one file.
pub fn defaults_in(text: &str, mime: &str) -> Vec<String> {
    let mut in_section = false;
    for line in text.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_section = line == "[Default Applications]";
            continue;
        }
        if !in_section {
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        if key.trim() == mime {
            return value
                .split(';')
                .map(str::trim)
                .filter(|id| {
                    id.len() <= 160
                        && id.ends_with(".desktop")
                        && id
                            .bytes()
                            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
                })
                .take(8)
                .map(str::to_owned)
                .collect();
        }
    }
    Vec::new()
}

/// The first configured default for `mime` that `installed` accepts.
pub fn default_handler(
    lists: &[PathBuf],
    mime: &str,
    installed: impl Fn(&str) -> bool,
) -> Option<String> {
    for list in lists {
        let Some(text) = read_small(list, MAX_LIST_BYTES) else {
            continue;
        };
        if let Some(id) = defaults_in(&text, mime)
            .into_iter()
            .find(|id| installed(&format!("desktop:{id}")))
        {
            return Some(format!("desktop:{id}"));
        }
    }
    None
}

/// Candidate `xdg-terminals.list` files in XDG config order.
pub fn xdg_terminals_lists() -> Vec<PathBuf> {
    let home = env::var_os("HOME").map(PathBuf::from);
    let config_home = env::var_os("XDG_CONFIG_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| home.as_ref().map(|home| home.join(".config")));
    let mut dirs: Vec<PathBuf> = Vec::new();
    dirs.extend(config_home.into_iter().filter(|path| path.is_absolute()));
    dirs.extend(split_dirs(env::var_os("XDG_CONFIG_DIRS"), "/etc/xdg"));
    dirs.into_iter()
        .map(|dir| dir.join("xdg-terminals.list"))
        .take(MAX_LISTS)
        .collect()
}

/// Valid `.desktop` IDs listed in an `xdg-terminals.list` file.
pub fn terminals_in(text: &str) -> Vec<String> {
    text.lines()
        .map(str::trim)
        .filter(|line| !line.is_empty() && !line.starts_with('#'))
        .map(|line| line.split(':').next().unwrap_or("").trim())
        .filter(|id| {
            id.len() <= 160
                && id.ends_with(".desktop")
                && id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
        })
        .take(8)
        .map(str::to_owned)
        .collect()
}

/// First configured default terminal `.desktop` action (`desktop:<id>`) from
/// `xdg-terminals.list` or `mimeapps.list` (`x-scheme-handler/terminal`) that
/// `installed` accepts.
pub fn default_terminal(installed: impl Fn(&str) -> bool) -> Option<String> {
    for path in xdg_terminals_lists() {
        let Some(text) = read_small(&path, MAX_LIST_BYTES) else {
            continue;
        };
        if let Some(id) = terminals_in(&text)
            .into_iter()
            .find(|id| installed(&format!("desktop:{id}")))
        {
            return Some(format!("desktop:{id}"));
        }
    }
    default_handler(&mimeapps_lists(), "x-scheme-handler/terminal", installed)
}

/// Printer state for "Printers and Faxes": shown enabled only when CUPS
/// reports at least one queue *and* a printer settings tool is installed.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
#[allow(clippy::enum_variant_names)]
pub enum Printers {
    /// Not probed yet (the entry is disabled meanwhile).
    #[default]
    Unknown,
    NoCups,
    NoPrinters,
    NoSettingsTool,
    Available,
}

impl Printers {
    pub fn reason(self) -> &'static str {
        match self {
            // English msgids: the menu notice and AT-SPI text translate them at
            // paint time (`ui_language`), so the state keeps the stable English.
            Printers::Unknown => "Checking printers",
            Printers::NoCups => "No printing service (CUPS) found",
            Printers::NoPrinters => "No printers found",
            Printers::NoSettingsTool => "No printer settings tool installed",
            Printers::Available => "",
        }
    }
}

pub const PRINTER_TOOLS: &[&str] = &[
    "desktop:system-config-printer.desktop",
    "desktop:org.gnome.Settings-printers-panel.desktop",
];
const CUPS_SOCKETS: &[&str] = &["/run/cups/cups.sock", "/var/run/cups/cups.sock"];
const LPSTAT_LIMIT: Duration = Duration::from_millis(400);

/// Destinations in `lpstat -e` output: one queue name per line.
pub fn parse_lpstat(output: &str) -> usize {
    output
        .lines()
        .take(256)
        .filter(|line| {
            let name = line.trim();
            !name.is_empty() && name.len() <= 127 && !name.contains(char::is_whitespace)
        })
        .count()
}

/// Probe CUPS only when its socket exists; `lpstat` runs with a fixed argv,
/// no shell, and is killed after a short bound so Start never hangs.
pub fn probe_printers(has_tool: bool) -> Printers {
    if !CUPS_SOCKETS.iter().any(|socket| Path::new(socket).exists()) {
        return Printers::NoCups;
    }
    let Ok(mut child) = Command::new("lpstat")
        .arg("-e")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
    else {
        return Printers::NoCups;
    };
    let started = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) if started.elapsed() < LPSTAT_LIMIT => {
                std::thread::sleep(Duration::from_millis(10));
            }
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return Printers::NoCups;
            }
        }
    }
    let mut output = String::new();
    if let Some(mut stdout) = child.stdout.take() {
        let _ = (&mut stdout).take(16 * 1024).read_to_string(&mut output);
    }
    classify_printers(parse_lpstat(&output), has_tool)
}

pub fn classify_printers(queues: usize, has_tool: bool) -> Printers {
    match (queues, has_tool) {
        (0, _) => Printers::NoPrinters,
        (_, false) => Printers::NoSettingsTool,
        _ => Printers::Available,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp(name: &str) -> PathBuf {
        let dir = env::temp_dir().join(format!("rb-start-backends-{}-{name}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn default_handler_present_absent_and_uninstalled() {
        let dir = temp("mime");
        let user = dir.join("user-mimeapps.list");
        let system = dir.join("system-mimeapps.list");
        std::fs::write(
            &user,
            "[Added Associations]\nx-scheme-handler/http=evil.desktop;\n[Default Applications]\nx-scheme-handler/http=gone.desktop;org.mozilla.firefox.desktop;\n",
        )
        .unwrap();
        std::fs::write(
            &system,
            "[Default Applications]\nx-scheme-handler/http=chromium.desktop\nx-scheme-handler/mailto=thunderbird.desktop;\n",
        )
        .unwrap();
        let lists = vec![user.clone(), system.clone()];
        let installed = |id: &str| {
            matches!(
                id,
                "desktop:org.mozilla.firefox.desktop"
                    | "desktop:chromium.desktop"
                    | "desktop:thunderbird.desktop"
            )
        };
        // The first *installed* default in precedence order wins.
        assert_eq!(
            default_handler(&lists, "x-scheme-handler/http", installed).as_deref(),
            Some("desktop:org.mozilla.firefox.desktop")
        );
        assert_eq!(
            default_handler(&lists, "x-scheme-handler/mailto", installed).as_deref(),
            Some("desktop:thunderbird.desktop")
        );
        // No configured default, or only an uninstalled one: none.
        assert_eq!(
            default_handler(&lists, "x-scheme-handler/ftp", installed),
            None
        );
        assert_eq!(
            default_handler(&lists[..1], "x-scheme-handler/http", |_| false),
            None
        );
        // Symlinked or oversized lists are ignored, never followed.
        let link = dir.join("link.list");
        std::os::unix::fs::symlink(&system, &link).unwrap();
        assert_eq!(
            default_handler(&[link], "x-scheme-handler/http", installed),
            None
        );
        let huge = dir.join("huge.list");
        std::fs::write(
            &huge,
            "[Default Applications]\n".to_owned() + &"#".repeat(70_000),
        )
        .unwrap();
        assert!(read_small(&huge, MAX_LIST_BYTES).is_none());
        // Malformed IDs are dropped.
        assert!(defaults_in(
            "[Default Applications]\nx=../../x.desktop;a b.desktop\n",
            "x"
        )
        .is_empty());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn printers_need_queues_and_a_settings_tool() {
        assert_eq!(parse_lpstat("Office_Laser\nPDF\n\n"), 2);
        assert_eq!(parse_lpstat("lpstat: error with spaces\n"), 0);
        assert_eq!(classify_printers(0, true), Printers::NoPrinters);
        assert_eq!(classify_printers(2, false), Printers::NoSettingsTool);
        assert_eq!(classify_printers(1, true), Printers::Available);
        assert!(!Printers::NoCups.reason().is_empty());
        assert!(Printers::Available.reason().is_empty());
    }
}
