//! Owner choices for desktop widgets, per look:
//! `$XDG_CONFIG_HOME/ricebowl/desktop-widgets.json` =
//! `{"version": 1, "meridian": {"hidden": false, "positions": {"clock": [24, 44]}}}`.
//! The recipe declares the widgets; this file only hides them or moves them.
//! Written by the shell when a widget is dragged and by Settings (show/hide,
//! reset positions), which then asks the shell to refresh.

use crate::recipe::PanelStyle;
use std::collections::HashMap;
use std::path::{Path, PathBuf};

const MAX_BYTES: u64 = 64 * 1024;
const MAX_POSITION: u32 = 16_384;

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct Prefs {
    pub hidden: bool,
    pub positions: HashMap<String, (u32, u32)>,
    /// Widget ids the owner switched off (not shown, no space reserved).
    pub disabled: Vec<String>,
}

pub fn path() -> Option<PathBuf> {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    Some(base.join("ricebowl").join("desktop-widgets.json"))
}

fn read(path: &Path) -> Option<serde_json::Value> {
    let meta = std::fs::symlink_metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_BYTES {
        return None;
    }
    let value: serde_json::Value = serde_json::from_slice(&std::fs::read(path).ok()?).ok()?;
    (value.get("version").and_then(serde_json::Value::as_u64) == Some(1)).then_some(value)
}

pub fn load_from(path: &Path, look: &str) -> Prefs {
    let Some(value) = read(path) else {
        return Prefs::default();
    };
    let Some(entry) = value.get(look) else {
        return Prefs::default();
    };
    let hidden = entry.get("hidden").and_then(serde_json::Value::as_bool) == Some(true);
    let positions = entry
        .get("positions")
        .and_then(serde_json::Value::as_object)
        .map(|map| {
            map.iter()
                .take(16)
                .filter_map(|(id, at)| {
                    let at = at.as_array()?;
                    let x = u32::try_from(at.first()?.as_u64()?).ok()?;
                    let y = u32::try_from(at.get(1)?.as_u64()?).ok()?;
                    (id.len() <= 24 && x <= MAX_POSITION && y <= MAX_POSITION)
                        .then(|| (id.clone(), (x, y)))
                })
                .collect()
        })
        .unwrap_or_default();
    let disabled = entry
        .get("disabled")
        .and_then(serde_json::Value::as_array)
        .map(|list| {
            list.iter()
                .filter_map(serde_json::Value::as_str)
                .filter(|id| (2..=24).contains(&id.len()))
                .take(16)
                .map(str::to_owned)
                .collect()
        })
        .unwrap_or_default();
    Prefs {
        hidden,
        positions,
        disabled,
    }
}

pub fn load(look: &str) -> Prefs {
    path().map(|p| load_from(&p, look)).unwrap_or_default()
}

/// Remember where the owner dropped widget `id` (other looks are kept).
pub fn save_position_to(
    path: &Path,
    look: &str,
    id: &str,
    (x, y): (u32, u32),
) -> std::io::Result<()> {
    let mut value = read(path).unwrap_or_else(|| serde_json::json!({"version": 1}));
    let root = value
        .as_object_mut()
        .ok_or_else(|| std::io::Error::other("bad widget preferences"))?;
    let entry = root
        .entry(look.to_owned())
        .or_insert_with(|| serde_json::json!({}));
    if !entry.is_object() {
        *entry = serde_json::json!({});
    }
    let positions = entry
        .as_object_mut()
        .expect("object")
        .entry("positions")
        .or_insert_with(|| serde_json::json!({}));
    if !positions.is_object() {
        *positions = serde_json::json!({});
    }
    positions.as_object_mut().expect("object").insert(
        id.to_owned(),
        serde_json::json!([x.min(MAX_POSITION), y.min(MAX_POSITION)]),
    );
    let dir = path
        .parent()
        .ok_or_else(|| std::io::Error::other("no config dir"))?;
    std::fs::create_dir_all(dir)?;
    let temporary = dir.join(".desktop-widgets.json.tmp");
    std::fs::write(&temporary, serde_json::to_vec_pretty(&value)?)?;
    std::fs::rename(&temporary, path)
}

pub fn save_position(look: &str, id: &str, at: (u32, u32)) {
    if let Some(path) = path() {
        if let Err(error) = save_position_to(&path, look, id, at) {
            eprintln!("RicePlate: cannot save widget position: {error}");
        }
    }
}

/// Move the recipe's widgets to the owner's saved places; returns `hidden`.
pub fn apply(recipe: &mut PanelStyle, prefs: &Prefs) -> bool {
    if let Some(composition) = recipe.composition.as_mut() {
        for widget in &mut composition.widgets {
            if let Some(&(x, y)) = prefs.positions.get(&widget.id) {
                (widget.x, widget.y) = (x, y);
            }
        }
        composition.disabled_widgets.clone_from(&prefs.disabled);
    }
    prefs.hidden
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn positions_round_trip_per_look_and_bad_files_are_ignored() {
        let dir = std::env::temp_dir().join(format!("rp-widgets-{}", std::process::id()));
        let file = dir.join("desktop-widgets.json");
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(load_from(&file, "meridian"), Prefs::default());
        save_position_to(&file, "meridian", "clock", (300, 120)).unwrap();
        save_position_to(&file, "win10", "clock", (5, 6)).unwrap();
        let prefs = load_from(&file, "meridian");
        assert_eq!(prefs.positions.get("clock"), Some(&(300, 120)));
        assert!(!prefs.hidden);
        std::fs::write(&file, r#"{"version":1,"meridian":{"hidden":true,"positions":{"clock":[-1,2],"x":[1,99999]}}}"#).unwrap();
        let prefs = load_from(&file, "meridian");
        assert!(prefs.hidden);
        assert!(prefs.positions.is_empty());
        std::fs::write(&file, "nope").unwrap();
        assert_eq!(load_from(&file, "meridian"), Prefs::default());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn disabled_list_is_parsed_bounded_and_ignores_junk() {
        let dir = std::env::temp_dir().join(format!("rp-widgets-dis-{}", std::process::id()));
        let file = dir.join("desktop-widgets.json");
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(
            &file,
            r#"{"version":1,"meridian":{"disabled":["vitals",7,"x","calendar"]},"win10":{"disabled":"vitals"}}"#,
        )
        .unwrap();
        assert_eq!(
            load_from(&file, "meridian").disabled,
            vec!["vitals".to_owned(), "calendar".to_owned()]
        );
        assert!(load_from(&file, "win10").disabled.is_empty());
        // Saving a position keeps the disabled list.
        save_position_to(&file, "meridian", "clock", (1, 2)).unwrap();
        assert_eq!(load_from(&file, "meridian").disabled.len(), 2);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
