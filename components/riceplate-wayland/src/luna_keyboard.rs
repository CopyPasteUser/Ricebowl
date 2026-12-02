//! XP Luna keyboard-layout indicator state (P1-5, session only).
//!
//! The Control Panel / switch key / indicator menu all go through
//! `ricebowl de keyboard`, which writes the private, per-session
//! `keyboard-layout.json` next to labwc's private `environment` file and asks
//! labwc to reload. This module only reads that file (bounded, owner-private,
//! no symlinks) and builds the indicator label and menu rows; it never decides
//! what the layout is, so the label cannot disagree with the compositor.
use crate::tray::{MenuKind, MenuRow};
use serde::Deserialize;
use std::{
    env,
    fs::{self, OpenOptions},
    io::Read,
    os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};

pub const FILE_NAME: &str = "keyboard-layout.json";
const MAX_BYTES: u64 = 1024;
const MAX_LAYOUTS: usize = 8;
/// Menu row ids: one per layout, then the settings link.
pub const ID_LAYOUT_BASE: i32 = 400;
pub const ID_SETTINGS: i32 = 420;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct State {
    pub active: String,
    pub layouts: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Stored {
    version: u8,
    active: String,
    layouts: Vec<String>,
    base: Base,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Base {
    layout: String,
    variant: String,
}

fn is_code(code: &str) -> bool {
    (2..=3).contains(&code.len()) && code.bytes().all(|b| b.is_ascii_lowercase())
}

pub fn parse(raw: &[u8]) -> Option<State> {
    let stored: Stored = serde_json::from_slice(raw).ok()?;
    let valid = stored.version == 1
        && (1..=MAX_LAYOUTS).contains(&stored.layouts.len())
        && stored.layouts.iter().all(|code| is_code(code))
        && stored.layouts.contains(&stored.active)
        && is_code(&stored.base.layout)
        && stored.base.variant.len() <= 32
        && stored
            .layouts
            .iter()
            .enumerate()
            .all(|(index, code)| !stored.layouts[..index].contains(code));
    valid.then(|| State {
        active: stored.active,
        layouts: stored.layouts,
    })
}

/// The session's private config directory, only when it looks like ours.
pub fn directory() -> Option<PathBuf> {
    let raw = env::var_os("RICEBOWL_DE_SESSION_CONFIG").map(PathBuf::from)?;
    raw.is_absolute().then_some(raw)
}

fn read_private(path: &Path) -> Option<State> {
    let uid = unsafe { libc::geteuid() };
    let parent = fs::symlink_metadata(path.parent()?).ok()?;
    if !parent.is_dir() || parent.uid() != uid || parent.permissions().mode() & 0o022 != 0 {
        return None;
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .ok()?;
    let meta = file.metadata().ok()?;
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_BYTES
    {
        return None;
    }
    let mut buf = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut buf).ok()?;
    (buf.len() as u64 <= MAX_BYTES)
        .then(|| parse(&buf))
        .flatten()
}

/// `None` outside a RiceBowl session or without a switchable layout: the
/// indicator is then simply absent rather than pretending.
pub fn load() -> Option<State> {
    read_private(&directory()?.join(FILE_NAME))
}

/// "de" -> "DE": the taskbar label (plain layout code, never a made-up name).
pub fn label(code: &str) -> String {
    code.to_ascii_uppercase()
}

/// Menu rows: every layout of the session as a radio item (active checked),
/// then the Control Panel link. Ids are stable for activation.
pub fn rows(state: &State, settings_label: String) -> Vec<MenuRow> {
    let mut rows: Vec<MenuRow> = state
        .layouts
        .iter()
        .enumerate()
        .map(|(index, code)| MenuRow {
            id: ID_LAYOUT_BASE + index as i32,
            label: label(code),
            enabled: true,
            kind: MenuKind::Action {
                checked: *code == state.active,
                radio: true,
            },
        })
        .collect();
    rows.push(MenuRow {
        id: ID_SETTINGS,
        label: settings_label,
        enabled: true,
        kind: MenuKind::Action {
            checked: false,
            radio: false,
        },
    });
    rows
}

/// The layout code a layout row id selects, if any.
pub fn code_for_row<'a>(state: &'a State, id: i32) -> Option<&'a str> {
    let index = usize::try_from(id.checked_sub(ID_LAYOUT_BASE)?).ok()?;
    state.layouts.get(index).map(String::as_str)
}

/// Fixed argv for the switch (the code is validated, never shell-interpreted).
pub fn switch_args(code: &str) -> Option<[String; 4]> {
    is_code(code).then(|| {
        [
            "de".into(),
            "keyboard".into(),
            "--layout".into(),
            code.into(),
        ]
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    const OK: &[u8] = br#"{"active":"de","base":{"layout":"de","variant":"nodeadkeys"},"layouts":["de","us"],"version":1}"#;

    #[test]
    fn parses_the_python_state_and_labels_it() {
        let state = parse(OK).unwrap();
        assert_eq!(state.active, "de");
        assert_eq!(state.layouts, ["de", "us"]);
        assert_eq!(label(&state.active), "DE");
    }

    #[test]
    fn rejects_malformed_unknown_and_inconsistent_state() {
        for raw in [
            &b"{"[..],
            br#"{"version":2,"active":"de","layouts":["de"],"base":{"layout":"de","variant":""}}"#,
            br#"{"version":1,"active":"fr","layouts":["de"],"base":{"layout":"de","variant":""}}"#,
            br#"{"version":1,"active":"de","layouts":["de","de"],"base":{"layout":"de","variant":""}}"#,
            br#"{"version":1,"active":"DE","layouts":["DE"],"base":{"layout":"de","variant":""}}"#,
            br#"{"version":1,"active":"de","layouts":[],"base":{"layout":"de","variant":""}}"#,
            br#"{"version":1,"active":"de","layouts":["de"],"base":{"layout":"de","variant":""},"x":1}"#,
        ] {
            assert_eq!(parse(raw), None, "{}", String::from_utf8_lossy(raw));
        }
    }

    #[test]
    fn menu_marks_the_active_layout_and_maps_rows_back_to_codes() {
        let state = parse(OK).unwrap();
        let rows = rows(&state, "Keyboard Settings...".into());
        assert_eq!(rows.len(), 3);
        assert!(matches!(
            rows[0].kind,
            MenuKind::Action {
                checked: true,
                radio: true
            }
        ));
        assert!(matches!(
            rows[1].kind,
            MenuKind::Action {
                checked: false,
                radio: true
            }
        ));
        assert_eq!(rows[2].id, ID_SETTINGS);
        assert_eq!(code_for_row(&state, rows[1].id), Some("us"));
        assert_eq!(code_for_row(&state, ID_SETTINGS), None);
        assert_eq!(code_for_row(&state, -5), None);
    }

    #[test]
    fn switch_argv_is_fixed_and_refuses_odd_codes() {
        assert_eq!(
            switch_args("us").unwrap(),
            ["de", "keyboard", "--layout", "us"]
        );
        for bad in ["", "u", "US", "us;rm", "de_CH", "--layout"] {
            assert!(switch_args(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn private_file_checks_reject_world_readable_and_symlinks() {
        use std::os::unix::fs::{symlink, DirBuilderExt};
        let dir = env::temp_dir().join(format!("riceplate-kb-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let path = dir.join(FILE_NAME);
        fs::write(&path, OK).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert!(read_private(&path).is_some());
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert!(read_private(&path).is_none());
        fs::remove_file(&path).unwrap();
        let target = dir.join("t.json");
        fs::write(&target, OK).unwrap();
        fs::set_permissions(&target, fs::Permissions::from_mode(0o600)).unwrap();
        symlink(&target, &path).unwrap();
        assert!(read_private(&path).is_none());
        fs::remove_dir_all(&dir).unwrap();
    }
}
