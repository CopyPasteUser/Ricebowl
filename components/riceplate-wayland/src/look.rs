//! Appearance switches and wallpaper tint for the Meridian shell (S10.1).
//!
//! `Look` holds the two Settings > Appearance switches ("Reduce motion", "Reduce
//! transparency") and the average wallpaper colour behind the menu bar and behind the Dock.
//! The tint comes from `wallpaper-tint.json` in the session-private directory, written once per wallpaper
//! change by the session. It is a pre-tinted look, not compositor blur: the shell mixes a little of the
//! strip colour into its own panel colour. Nothing is held in memory but two colours, and
//! nothing is polled: the file is re-read when the session directory watch reports a change.

use std::{
    fs::OpenOptions,
    io::Read,
    os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
};

use serde::Deserialize;

const MAX_TINT_BYTES: u64 = 512;
/// Share of the wallpaper strip colour mixed into a panel colour, out of 255 (about 18 %).
const TINT_WEIGHT: u32 = 46;

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct Look {
    pub reduce_motion: bool,
    pub reduce_transparency: bool,
    /// Average colour (`0xRRGGBB`) of the wallpaper strip behind the menu bar.
    pub bar_tint: Option<u32>,
    /// Average colour (`0xRRGGBB`) of the wallpaper strip behind the Dock.
    pub dock_tint: Option<u32>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SavedTint {
    version: u8,
    top: String,
    bottom: String,
}

fn parse_rgb(value: &str) -> Option<u32> {
    let bytes = value.as_bytes();
    if bytes.len() != 7 || bytes[0] != b'#' || !bytes[1..].iter().all(u8::is_ascii_hexdigit) {
        return None;
    }
    u32::from_str_radix(&value[1..], 16).ok()
}

/// `(top, bottom)` tint colours from the contents of `wallpaper-tint.json`.
pub fn parse_tint(data: &[u8]) -> Option<(u32, u32)> {
    let saved: SavedTint = serde_json::from_slice(data).ok()?;
    (saved.version == 1).then_some(())?;
    Some((parse_rgb(&saved.top)?, parse_rgb(&saved.bottom)?))
}

/// The session-private config directory holds the file (written by the session at start and on
/// every wallpaper change), so nothing is left in the owner's profile.
fn tint_path() -> Option<PathBuf> {
    Some(crate::luna_keyboard::directory()?.join("wallpaper-tint.json"))
}

fn read_tint_at(path: &Path) -> Option<(u32, u32)> {
    let uid = unsafe { libc::geteuid() };
    let parent = std::fs::symlink_metadata(path.parent()?).ok()?;
    if !parent.is_dir() || parent.uid() != uid || parent.permissions().mode() & 0o022 != 0 {
        return None;
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(path)
        .ok()?;
    let meta = file.metadata().ok()?;
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_TINT_BYTES
    {
        return None;
    }
    let mut content = Vec::new();
    file.take(MAX_TINT_BYTES + 1)
        .read_to_end(&mut content)
        .ok()?;
    parse_tint(&content)
}

/// The saved wallpaper tint, or `None` when there is none or it is unsafe or malformed.
pub fn load_tint() -> Option<(u32, u32)> {
    read_tint_at(&tint_path()?)
}

fn mix(base: u32, tint: u32) -> u32 {
    let channel = |shift: u32| {
        let b = (base >> shift) & 0xff;
        let t = (tint >> shift) & 0xff;
        ((b * (255 - TINT_WEIGHT) + t * TINT_WEIGHT + 127) / 255) << shift
    };
    channel(16) | channel(8) | channel(0)
}

impl Look {
    /// The switches saved in `meridian-appearance.json` plus the current wallpaper tint.
    pub fn from_saved(saved: &crate::color_scheme::AppearanceOverride) -> Self {
        let tint = load_tint();
        Self {
            reduce_motion: saved.reduce_motion(),
            reduce_transparency: saved.reduce_transparency(),
            bar_tint: tint.map(|(top, _)| top),
            dock_tint: tint.map(|(_, bottom)| bottom),
        }
    }

    /// `(rgb, alpha)` for a translucent panel: the palette colour with a little of the wallpaper
    /// strip mixed in. "Reduce transparency" gives the plain palette colour at full opacity.
    pub fn glass(&self, base: u32, tint: Option<u32>, alpha: u8) -> (u32, u8) {
        if self.reduce_transparency {
            return (base & 0x00ff_ffff, 0xff);
        }
        let rgb = tint.map_or(base & 0x00ff_ffff, |t| mix(base & 0x00ff_ffff, t));
        (rgb, alpha)
    }

    pub fn bar_glass(&self, base: u32, alpha: u8) -> (u32, u8) {
        self.glass(base, self.bar_tint, alpha)
    }

    pub fn dock_glass(&self, base: u32, alpha: u8) -> (u32, u8) {
        self.glass(base, self.dock_tint, alpha)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{env, fs, os::unix::fs::DirBuilderExt, time::SystemTime};

    #[test]
    fn tint_file_parses_only_the_documented_shape() {
        assert_eq!(
            parse_tint(br##"{"version":1,"top":"#9fbfe3","bottom":"#31527f"}"##),
            Some((0x9f_bfe3, 0x31_527f))
        );
        for bad in [
            r##"{"version":2,"top":"#9fbfe3","bottom":"#31527f"}"##,
            r##"{"version":1,"top":"9fbfe3","bottom":"#31527f"}"##,
            r##"{"version":1,"top":"#9fbfe3","bottom":"#31527g"}"##,
            r##"{"version":1,"top":"#9fbfe3","bottom":"#31527f","cmd":"x"}"##,
            r##"{"version":1,"top":"#9fbfe3"}"##,
        ] {
            assert_eq!(parse_tint(bad.as_bytes()), None, "{bad}");
        }
    }

    #[test]
    fn glass_mixes_a_little_tint_and_reduce_transparency_is_opaque_and_plain() {
        let look = Look::default();
        assert_eq!(look.glass(0xe8eef5, None, 0xe8), (0xe8eef5, 0xe8));
        let (mixed, alpha) = look.glass(0xe8eef5, Some(0x000000), 0xe8);
        assert_eq!(alpha, 0xe8);
        assert!(mixed < 0xe8eef5, "a dark tint darkens the panel a little");
        assert!(
            ((mixed >> 16) & 0xff) > 0xb0,
            "the mix stays close to the palette colour so text keeps contrast"
        );
        let solid = Look {
            reduce_transparency: true,
            bar_tint: Some(0x000000),
            ..Look::default()
        };
        assert_eq!(solid.bar_glass(0xff1f242d, 0xe8), (0x1f242d, 0xff));
    }

    #[test]
    fn tint_reader_accepts_private_files_and_refuses_unsafe_ones() {
        let stamp = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("riceplate-look-{stamp}"));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        let path = dir.join("wallpaper-tint.json");
        fs::write(
            &path,
            r##"{"version":1,"top":"#102030","bottom":"#405060"}"##,
        )
        .unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        assert_eq!(read_tint_at(&path), Some((0x10_2030, 0x40_5060)));
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert_eq!(read_tint_at(&path), None, "group/world readable");
        assert_eq!(read_tint_at(&dir.join("absent.json")), None);
        let _ = fs::remove_dir_all(&dir);
    }
}
