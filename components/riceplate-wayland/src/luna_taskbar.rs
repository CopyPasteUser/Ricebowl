//! XP Luna-only taskbar behavior. One private read at login, no watcher,
//! shell evaluation, global XFCE changes or auto-start side effects.
use serde::Deserialize;
use std::{
    env,
    fs::{self, OpenOptions},
    io::{self, Read},
    os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};

const MAX_BYTES: u64 = 256;
pub const HANDLE_HEIGHT: u32 = 3;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Options {
    pub auto_hide: bool,
    pub quick_launch: bool,
}
impl Default for Options {
    fn default() -> Self {
        Self {
            auto_hide: false,
            quick_launch: true,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Stored {
    version: u8,
    auto_hide: bool,
    quick_launch: bool,
}

fn parse(raw: &[u8]) -> Option<Options> {
    let entry: Stored = serde_json::from_slice(raw).ok()?;
    (entry.version == 1).then_some(Options {
        auto_hide: entry.auto_hide,
        quick_launch: entry.quick_launch,
    })
}

fn path() -> Option<PathBuf> {
    let root = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|value| PathBuf::from(value).join(".config")))?;
    root.is_absolute()
        .then(|| root.join("ricebowl/luna-taskbar.json"))
}

fn read_private(path: &Path) -> io::Result<Option<Options>> {
    let Some(parent) = path.parent() else {
        return Ok(None);
    };
    let info = fs::symlink_metadata(parent)?;
    let uid = unsafe { libc::geteuid() };
    if !info.is_dir() || info.uid() != uid || info.permissions().mode() & 0o022 != 0 {
        return Ok(None);
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_BYTES
    {
        return Ok(None);
    }
    let mut buf = Vec::with_capacity(meta.len() as usize);
    file.take(MAX_BYTES + 1).read_to_end(&mut buf)?;
    if buf.len() as u64 > MAX_BYTES {
        return Ok(None);
    }
    Ok(parse(&buf))
}

pub fn load() -> Options {
    let Some(path) = path() else {
        return Options::default();
    };
    match read_private(&path) {
        Ok(Some(value)) => value,
        Ok(None) => Options::default(),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Options::default(),
        Err(error) => {
            eprintln!("RicePlate: ignored unsafe Luna taskbar preferences: {error}");
            Options::default()
        }
    }
}

/// The widget layout a recipe was loaded with, kept so Quick Launch can be
/// shown again without a restart.
pub type FullLayout = (
    [Vec<crate::recipe::Widget>; 3],
    Option<(u32, [Vec<crate::recipe::Widget>; 3])>,
);

/// Remove the Quick Launch buttons from the layout. A hidden Quick Launch
/// reserves no space or hit targets; action indices stay stable for existing
/// menu and Creator contracts.
pub fn hide_quick_launch(recipe: &mut crate::recipe::PanelStyle) {
    use crate::recipe::Widget;
    let actions = &recipe.actions;
    let hidden = |widget: &Widget| {
        matches!(widget, Widget::Action(index)
            if actions.get(*index as usize)
                .is_some_and(|action| is_quick_launch(&action.id)))
    };
    for section in &mut recipe.sections {
        section.retain(|widget| !hidden(widget));
    }
    if let Some((_, sections)) = recipe.compact.as_mut() {
        for section in sections {
            section.retain(|widget| !hidden(widget));
        }
    }
}

/// Show or hide Quick Launch starting from the original layout, so toggling
/// repeatedly always lands on exactly the loaded or exactly the filtered one.
pub fn set_quick_launch(recipe: &mut crate::recipe::PanelStyle, full: &FullLayout, visible: bool) {
    recipe.sections = full.0.clone();
    recipe.compact = full.1.clone();
    if !visible {
        hide_quick_launch(recipe);
    }
}

pub fn is_quick_launch(id: &str) -> bool {
    matches!(
        id,
        "applications" | "files" | "terminal" | "show-desktop" | "internet" | "email"
    ) || id.starts_with("desktop:")
}

pub fn panel_height(options: Options, collapsed: bool, full_height: u32) -> u32 {
    if options.auto_hide && collapsed {
        HANDLE_HEIGHT
    } else {
        full_height
    }
}

/// Pure policy shared by pointer Leave and popup dismissal. The compositor
/// owns pointer focus; do not infer that moving inside a popup is still inside
/// the taskbar, or collapse while any taskbar-owned popup is open.
pub fn should_collapse(options: Options, pointer_inside: bool, popup_open: bool) -> bool {
    options.auto_hide && !pointer_inside && !popup_open
}

/// Add the keyboard-layout indicator (P1-5) to the right-hand notification
/// area: directly before the first status icon, tray or clock of each section
/// list (full and compact). Idempotent; sections without any of those get none.
pub fn insert_keyboard_indicator(recipe: &mut crate::recipe::PanelStyle) {
    use crate::recipe::Widget;
    fn insert(sections: &mut [Vec<Widget>; 3]) {
        if sections.iter().flatten().any(|w| *w == Widget::Keyboard) {
            return;
        }
        for section in sections.iter_mut() {
            let at = section.iter().position(|widget| {
                matches!(
                    widget,
                    Widget::Network
                        | Widget::Audio
                        | Widget::Battery
                        | Widget::Bluetooth
                        | Widget::Tray
                        | Widget::Clock
                )
            });
            if let Some(at) = at {
                section.insert(at, Widget::Keyboard);
                return;
            }
        }
    }
    insert(&mut recipe.sections);
    if let Some((_, sections)) = recipe.compact.as_mut() {
        insert(sections);
    }
}

/// Add the notification-area bell: the leftmost icon, so every existing icon
/// keeps its distance from the clock. Only a Luna recipe that has a Start
/// "Notifications" row gets it (the card links to that center); idempotent.
pub fn insert_notifications_icon(recipe: &mut crate::recipe::PanelStyle) {
    use crate::recipe::Widget;
    fn insert(sections: &mut [Vec<Widget>; 3]) {
        if sections
            .iter()
            .flatten()
            .any(|w| *w == Widget::Notifications)
        {
            return;
        }
        for section in sections.iter_mut() {
            let at = section.iter().position(|widget| {
                matches!(
                    widget,
                    Widget::Network
                        | Widget::Audio
                        | Widget::Battery
                        | Widget::Bluetooth
                        | Widget::Keyboard
                        | Widget::Tray
                        | Widget::Clock
                )
            });
            if let Some(at) = at {
                section.insert(at, Widget::Notifications);
                return;
            }
        }
    }
    insert(&mut recipe.sections);
    if let Some((_, sections)) = recipe.compact.as_mut() {
        insert(sections);
    }
}

/// Whether a NUL-separated `/proc/<pid>/cmdline` is our settings window in the
/// layout the shell opens (`... de settings --luna ...`, Meridian, Windows 10). Zombies and recycled pids have an empty or
/// different command line, so they never block a new window.
pub fn is_settings_cmdline(raw: &[u8]) -> bool {
    let args: Vec<&[u8]> = raw.split(|&b| b == 0).filter(|a| !a.is_empty()).collect();
    args.windows(2)
        .any(|pair| pair[0] == b"de" && pair[1] == b"settings")
        && args
            .iter()
            .any(|arg| matches!(*arg, b"--luna" | b"--meridian" | b"--win10"))
}

pub fn pid_is_settings_window(pid: u32) -> bool {
    fs::read(format!("/proc/{pid}/cmdline"))
        .map(|raw| is_settings_cmdline(&raw))
        .unwrap_or(false)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn settings_window_detection_matches_only_our_command_line() {
        assert!(is_settings_cmdline(
            b"/usr/bin/python3\0/usr/bin/ricebowl\0de\0settings\0--luna\0--page\0audio\0"
        ));
        assert!(is_settings_cmdline(b"ricebowl\0de\0settings\0--luna\0"));
        assert!(is_settings_cmdline(b"ricebowl\0de\0settings\0--win10\0"));
        assert!(!is_settings_cmdline(b""));
        assert!(!is_settings_cmdline(b"ricebowl\0de\0settings\0"));
        assert!(!is_settings_cmdline(b"sleep\0--luna\0"));
        assert!(!pid_is_settings_window(u32::MAX));
    }

    #[test]
    fn options_are_bounded_and_reject_unsupported_types() {
        assert_eq!(
            parse(br#"{"version":1,"auto_hide":true,"quick_launch":false}"#),
            Some(Options {
                auto_hide: true,
                quick_launch: false
            })
        );
        for raw in [
            br#"{"version":2,"auto_hide":true,"quick_launch":true}"#.as_slice(),
            br#"{"version":1,"auto_hide":1,"quick_launch":true}"#,
            br#"{"version":1,"auto_hide":false}"#,
            br#"{"version":1,"auto_hide":false,"quick_launch":true,"command":"rm"}"#,
        ] {
            assert_eq!(parse(raw), None);
        }
        assert_eq!(panel_height(Options::default(), true, 40), 40);
        assert_eq!(
            panel_height(
                Options {
                    auto_hide: true,
                    quick_launch: true
                },
                true,
                40
            ),
            3
        );
        assert_eq!(
            panel_height(
                Options {
                    auto_hide: true,
                    quick_launch: true
                },
                false,
                40
            ),
            40
        );
        assert!(is_quick_launch("show-desktop"));
        assert!(!is_quick_launch("wifi-toggle"));
        let auto = Options {
            auto_hide: true,
            quick_launch: true,
        };
        assert!(should_collapse(auto, false, false));
        assert!(!should_collapse(auto, true, false));
        assert!(!should_collapse(auto, false, true));
        assert!(!should_collapse(Options::default(), false, false));
    }

    #[test]
    fn read_private_rejects_world_readable_and_symlinked_settings() {
        use std::{
            os::unix::fs::{symlink, DirBuilderExt},
            time::{SystemTime, UNIX_EPOCH},
        };
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("riceplate-taskbar-{}-{nanos}", std::process::id()));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let path = dir.join("luna-taskbar.json");
        fs::write(
            &path,
            br#"{"version":1,"auto_hide":true,"quick_launch":true}"#,
        )
        .unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert!(read_private(&path).unwrap().unwrap().auto_hide);
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert_eq!(read_private(&path).unwrap(), None);
        fs::remove_file(&path).unwrap();
        let target = dir.join("target.json");
        fs::write(&target, b"{}").unwrap();
        symlink(&target, &path).unwrap();
        assert!(read_private(&path).is_err());
        fs::remove_file(path).unwrap();
        fs::remove_file(target).unwrap();
        fs::remove_dir(dir).unwrap();
    }
}
