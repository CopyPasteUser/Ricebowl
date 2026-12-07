//! The user's own Quick Launch list for the XP Luna taskbar: which buttons sit
//! between Start and the task buttons, and in which order. The recipe supplies
//! the default; one owner-private file records the user's changes. Entries are
//! built-in actions or `desktop:<id>`, never paths or commands.

use crate::{
    installed_apps::valid_desktop_id,
    luna_taskbar::{is_quick_launch, FullLayout},
    recipe::{PanelAction, PanelStyle, Widget},
};
use serde::{Deserialize, Serialize};
use std::{
    env,
    error::Error,
    fs::{self, OpenOptions},
    io::{Read, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
};

/// More buttons would squeeze the task buttons off a small taskbar.
pub const MAX_ITEMS: usize = 10;
const MAX_BYTES: u64 = 4096;

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Saved {
    version: u8,
    items: Vec<String>,
}

/// Quick Launch buttons drawn as a small icon (the rest are text buttons).
pub fn is_icon_button(id: &str) -> bool {
    matches!(id, "applications" | "files" | "terminal" | "show-desktop")
        || id.starts_with("desktop:")
}

fn valid_item(id: &str) -> bool {
    match id.strip_prefix("desktop:") {
        Some(desktop) => valid_desktop_id(desktop),
        None => is_quick_launch(id),
    }
}

fn valid(items: &[String]) -> bool {
    items.len() <= MAX_ITEMS
        && items
            .iter()
            .enumerate()
            .all(|(at, item)| valid_item(item) && !items[..at].contains(item))
}

/// The recipe's Quick Launch, in order. Its folder button used to open the
/// application search, which Start already does: it opens the files instead.
pub fn defaults(style: &PanelStyle) -> Vec<String> {
    let mut items: Vec<String> = Vec::new();
    for widget in style.sections.iter().flatten() {
        let Widget::Action(index) = widget else {
            continue;
        };
        let Some(action) = style.actions.get(*index as usize) else {
            continue;
        };
        if !is_quick_launch(&action.id) {
            continue;
        }
        let id = match action.id.as_str() {
            "applications" => "files",
            other => other,
        };
        if items.len() < MAX_ITEMS && !items.iter().any(|item| item == id) {
            items.push(id.to_owned());
        }
    }
    items
}

pub fn add(items: &mut Vec<String>, id: &str) -> bool {
    if items.len() >= MAX_ITEMS || !valid_item(id) || items.iter().any(|item| item == id) {
        return false;
    }
    items.push(id.to_owned());
    true
}

pub fn remove(items: &mut Vec<String>, id: &str) -> bool {
    let before = items.len();
    items.retain(|item| item != id);
    items.len() != before
}

/// Move one button a place to the left (`-1`) or right (`1`).
pub fn shift(items: &mut [String], id: &str, delta: isize) -> bool {
    let Some(at) = items.iter().position(|item| item == id) else {
        return false;
    };
    let Some(to) = at.checked_add_signed(delta).filter(|&to| to < items.len()) else {
        return false;
    };
    items.swap(at, to);
    true
}

fn relayout(sections: &mut [Vec<Widget>; 3], actions: &[PanelAction], indices: &[u8]) {
    let quick = |widget: &Widget| {
        matches!(widget, Widget::Action(index)
            if actions.get(*index as usize).is_some_and(|a| is_quick_launch(&a.id)))
    };
    let mut anchor = None;
    for (section, widgets) in sections.iter_mut().enumerate() {
        if let Some(at) = widgets.iter().position(quick) {
            anchor.get_or_insert((section, at));
            widgets.retain(|widget| !quick(widget));
        }
    }
    // The list was empty before: put the buttons back right after Start.
    let anchor = anchor.or_else(|| {
        sections.iter().enumerate().find_map(|(section, widgets)| {
            let mut at = widgets.iter().position(|w| *w == Widget::Launcher)? + 1;
            if matches!(widgets.get(at), Some(Widget::Gap(_))) {
                at += 1;
            }
            Some((section, at))
        })
    });
    if let Some((section, at)) = anchor {
        let at = at.min(sections[section].len());
        sections[section].splice(at..at, indices.iter().map(|&index| Widget::Action(index)));
    }
}

/// Make the panel show exactly `items`. `full` is the layout with Quick Launch
/// shown; `visible` is the taskbar's "Show Quick Launch" preference. Other
/// runtime changes to the live layout (hidden indicators) are kept.
pub fn apply(
    style: &mut PanelStyle,
    full: &mut FullLayout,
    items: &[String],
    visible: bool,
    label: impl Fn(&str) -> String,
) {
    let mut indices = Vec::new();
    for id in items {
        let at = match style.actions.iter().position(|action| action.id == *id) {
            Some(at) => at,
            None => {
                style.actions.push(PanelAction {
                    id: id.clone(),
                    label: String::new(),
                    control: false,
                });
                style.actions.len() - 1
            }
        };
        style.actions[at].label = label(id);
        if let Ok(index) = u8::try_from(at) {
            indices.push(index);
        }
    }
    let shown: &[u8] = if visible { &indices } else { &[] };
    relayout(&mut style.sections, &style.actions, shown);
    if let Some((_, sections)) = style.compact.as_mut() {
        relayout(sections, &style.actions, shown);
    }
    relayout(&mut full.0, &style.actions, &indices);
    if let Some((_, sections)) = full.1.as_mut() {
        relayout(sections, &style.actions, &indices);
    }
}

fn path() -> Option<PathBuf> {
    let root = env::var_os("XDG_CONFIG_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    root.is_absolute()
        .then(|| root.join("ricebowl/native-quick-launch.json"))
}

fn private_file(meta: &fs::Metadata) -> bool {
    meta.is_file() && meta.uid() == unsafe { libc::geteuid() } && meta.mode() & 0o077 == 0
}

fn load_at(location: &Path) -> Result<Option<Vec<String>>, Box<dyn Error>> {
    let file = match OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(location)
    {
        Ok(file) => file,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(None),
        Err(error) => return Err(error.into()),
    };
    let meta = file.metadata()?;
    if !private_file(&meta) || meta.len() > MAX_BYTES {
        return Err("Quick Launch needs a private regular file".into());
    }
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes)?;
    let saved: Saved = serde_json::from_slice(&bytes)?;
    if saved.version != 1 || !valid(&saved.items) {
        return Err("Saved Quick Launch list is not supported".into());
    }
    Ok(Some(saved.items))
}

fn save_at(location: &Path, items: &[String]) -> Result<(), Box<dyn Error>> {
    if !valid(items) {
        return Err("Unsupported Quick Launch list".into());
    }
    let directory = location.parent().ok_or("Missing configuration directory")?;
    fs::create_dir_all(directory)?;
    let meta = fs::symlink_metadata(directory)?;
    if !meta.is_dir() || meta.uid() != unsafe { libc::geteuid() } {
        return Err("RiceBowl configuration directory is not owned by this user".into());
    }
    match fs::symlink_metadata(location) {
        Ok(meta) if !private_file(&meta) => {
            return Err("Refusing to replace an unmanaged Quick Launch file".into())
        }
        Err(error) if error.kind() != std::io::ErrorKind::NotFound => return Err(error.into()),
        _ => {}
    }
    let bytes = serde_json::to_vec(&Saved {
        version: 1,
        items: items.to_vec(),
    })?;
    if bytes.len() as u64 > MAX_BYTES {
        return Err("Quick Launch list is too long".into());
    }
    let temporary = directory.join(format!(".quick-launch-{}.tmp", std::process::id()));
    let _ = fs::remove_file(&temporary);
    let result = (|| -> Result<(), Box<dyn Error>> {
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&temporary)?;
        file.write_all(&bytes)?;
        file.sync_all()?;
        fs::rename(&temporary, location)?;
        Ok(())
    })();
    if result.is_err() {
        let _ = fs::remove_file(temporary);
    }
    result
}

/// The user's saved list, or `None` to use the recipe default. A damaged or
/// unsafe file is reported and ignored, never rewritten here.
pub fn load() -> Option<Vec<String>> {
    match load_at(&path()?) {
        Ok(items) => items,
        Err(error) => {
            eprintln!("RicePlate: ignored saved Quick Launch: {error}");
            None
        }
    }
}

pub fn save(items: &[String]) -> Result<(), Box<dyn Error>> {
    save_at(&path().ok_or("No configuration directory")?, items)
}

/// Back to the recipe default.
pub fn reset() -> Result<(), Box<dyn Error>> {
    let location = path().ok_or("No configuration directory")?;
    match fs::symlink_metadata(&location) {
        Ok(meta) if private_file(&meta) => Ok(fs::remove_file(location)?),
        Ok(_) => Err("Refusing to remove an unmanaged Quick Launch file".into()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::{symlink, PermissionsExt};

    fn luna() -> PanelStyle {
        crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap()
    }

    fn shown(style: &PanelStyle, sections: &[Vec<Widget>; 3]) -> Vec<String> {
        sections
            .iter()
            .flatten()
            .filter_map(|widget| match widget {
                Widget::Action(index) => Some(style.actions[*index as usize].id.clone()),
                _ => None,
            })
            .collect()
    }

    fn dir(name: &str) -> PathBuf {
        let dir = env::temp_dir().join(format!("riceplate-ql-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn default_folder_button_opens_the_files_not_the_app_search() {
        assert_eq!(defaults(&luna()), ["files", "terminal", "show-desktop"]);
    }

    #[test]
    fn list_edits_are_bounded_and_unique() {
        let mut items = defaults(&luna());
        assert!(add(&mut items, "desktop:com.rtosta.zapzap.desktop"));
        assert!(!add(&mut items, "desktop:com.rtosta.zapzap.desktop"));
        assert!(!add(&mut items, "desktop:../x.desktop"));
        assert!(!add(&mut items, "/bin/sh"));
        assert!(shift(&mut items, "desktop:com.rtosta.zapzap.desktop", -1));
        assert_eq!(items[2], "desktop:com.rtosta.zapzap.desktop");
        assert!(!shift(&mut items, "files", -1));
        assert!(remove(&mut items, "terminal"));
        assert!(!remove(&mut items, "terminal"));
        for n in 0..MAX_ITEMS {
            add(&mut items, &format!("desktop:app{n}.desktop"));
        }
        assert_eq!(items.len(), MAX_ITEMS);
    }

    #[test]
    fn apply_replaces_the_buttons_in_place_in_both_layouts() {
        let mut style = luna();
        let mut full = (style.sections.clone(), style.compact.clone());
        let before = style.sections.clone();
        let items: Vec<String> = ["desktop:a.desktop", "files"].map(str::to_owned).to_vec();
        apply(&mut style, &mut full, &items, true, |id| id.to_owned());
        assert_eq!(shown(&style, &style.sections), items);
        assert_eq!(shown(&style, &style.compact.clone().unwrap().1), items);
        assert_eq!(style.sections[0].len(), before[0].len() - 1);
        assert_eq!(style.sections[0][0], Widget::Launcher);
        // Emptying and refilling lands in the same place.
        apply(&mut style, &mut full, &[], true, |id| id.to_owned());
        assert!(shown(&style, &style.sections).is_empty());
        apply(&mut style, &mut full, &items, true, |id| id.to_owned());
        assert_eq!(shown(&style, &style.sections), items);
        // A hidden Quick Launch stays hidden but remembers the new list.
        apply(&mut style, &mut full, &items, false, |id| id.to_owned());
        assert!(shown(&style, &style.sections).is_empty());
        assert_eq!(shown(&style, &full.0), items);
    }

    #[test]
    fn saved_list_is_private_validated_and_never_follows_links() {
        let root = dir("store");
        let location = root.join("native-quick-launch.json");
        assert_eq!(load_at(&location).unwrap(), None);
        let items = vec!["files".to_owned(), "desktop:A B.desktop".to_owned()];
        save_at(&location, &items).unwrap();
        assert_eq!(load_at(&location).unwrap(), Some(items.clone()));
        assert_eq!(fs::metadata(&location).unwrap().mode() & 0o077, 0);
        for bad in [
            r#"{"version":2,"items":[]}"#,
            r#"{"version":1,"items":["/bin/sh"]}"#,
            r#"{"version":1,"items":["files","files"]}"#,
            r#"{"version":1,"items":[],"command":"x"}"#,
        ] {
            fs::write(&location, bad).unwrap();
            assert!(load_at(&location).is_err(), "{bad}");
        }
        fs::set_permissions(&location, fs::Permissions::from_mode(0o644)).unwrap();
        assert!(save_at(&location, &items).is_err());
        let victim = root.join("victim");
        fs::write(&victim, "KEEP").unwrap();
        fs::remove_file(&location).unwrap();
        symlink(&victim, &location).unwrap();
        assert!(load_at(&location).is_err());
        assert!(save_at(&location, &items).is_err());
        assert_eq!(fs::read_to_string(victim).unwrap(), "KEEP");
        fs::remove_dir_all(root).unwrap();
    }
}
