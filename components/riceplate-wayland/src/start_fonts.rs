//! Faces for the LX4 XP Start menu painted at output resolution.
//!
//! Default: the already-parsed embedded Liberation Sans (OFL) at the needed
//! pixel sizes, with the existing synthetic bold (no extra parse, ~0 MB).
//! Wine's LGPL Tahoma pair (`fonts-wine`, decision D5) is opt-in with
//! `RICEBOWL_START_FONT=tahoma`: measured on labwc 0.7.1 at 1024x768 it
//! adds ~6.9 MB PSS (fontdue builds geometry for every glyph of both faces),
//! more than the LX4 budget of a few MB. It is never embedded; it is read
//! only from its two compile-time trusted paths with the `system_fallback`
//! rules (`O_NOFOLLOW`, regular file, size cap, must parse), lazily on the
//! first Start paint. Any failure falls back to Liberation.

use std::{
    fs::OpenOptions,
    io::Read,
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::Path,
};

use crate::style_art::FontSprites;

pub const TAHOMA_REGULAR: &str = "/usr/share/wine/fonts/tahoma.ttf";
pub const TAHOMA_BOLD: &str = "/usr/share/wine/fonts/tahomabd.ttf";
const MAX_FACE_BYTES: u64 = 2 * 1024 * 1024;
const MAX_SIZES: usize = 6;
const LIBERATION: &[u8] = include_bytes!("../../../assets/fonts/LiberationSans-Regular.ttf");

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Family {
    Tahoma,
    Liberation,
    /// The recipe's validated private TrueType font (Creator 0.5 assets).
    Private,
}

pub struct StartFonts {
    family: Family,
    regular: FontSprites,
    bold: Option<FontSprites>,
    sized: Vec<((bool, u32), FontSprites)>,
}

/// Read one trusted face: no symlink, regular file, bounded, parses.
pub(crate) fn read_face(path: &Path) -> Option<Vec<u8>> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK)
        .open(path)
        .ok()?;
    let info = file.metadata().ok()?;
    if (info.mode() & libc::S_IFMT) != libc::S_IFREG || info.len() > MAX_FACE_BYTES {
        return None;
    }
    let mut bytes = Vec::with_capacity(info.len() as usize);
    file.take(MAX_FACE_BYTES + 1).read_to_end(&mut bytes).ok()?;
    if bytes.len() as u64 > MAX_FACE_BYTES {
        return None;
    }
    let face = rustybuzz::Face::from_slice(&bytes, 0)?;
    (face.units_per_em() > 0).then_some(())?;
    Some(bytes)
}

impl StartFonts {
    /// Production loader: embedded Liberation, or the opt-in Tahoma pair.
    /// `shared` is the rice's already-parsed embedded Liberation face, reused
    /// (not parsed again) when Tahoma is unavailable.
    pub fn load(shared: Option<&FontSprites>) -> Self {
        let opted_in = std::env::var("RICEBOWL_START_FONT").is_ok_and(|v| v == "tahoma");
        let pair = opted_in
            .then(|| {
                Some((
                    read_face(Path::new(TAHOMA_REGULAR))?,
                    read_face(Path::new(TAHOMA_BOLD))?,
                ))
            })
            .flatten();
        if pair.is_none() {
            // A private recipe font is a cell-grid (non-proportional) face;
            // `resized` re-rasterizes the same parsed data proportionally, so
            // any shared face is honoured. Only a bundled proportional face
            // counts as the embedded Liberation default.
            if let Some(base) = shared {
                return Self {
                    family: if base.is_proportional() {
                        Family::Liberation
                    } else {
                        Family::Private
                    },
                    regular: base.resized(11.0),
                    bold: None,
                    sized: Vec::new(),
                };
            }
        }
        Self::from_sources(pair)
    }

    /// Injectable source so tests stay deterministic on any host.
    pub fn from_sources(tahoma: Option<(Vec<u8>, Vec<u8>)>) -> Self {
        if let Some((regular, bold)) = tahoma {
            if let (Ok(regular), Ok(bold)) = (
                FontSprites::proportional(regular, 11.0),
                FontSprites::proportional(bold, 11.0),
            ) {
                return Self {
                    family: Family::Tahoma,
                    regular,
                    bold: Some(bold),
                    sized: Vec::new(),
                };
            }
        }
        Self {
            family: Family::Liberation,
            regular: FontSprites::proportional(LIBERATION.to_vec(), 11.0)
                .expect("embedded Liberation Sans must parse"),
            bold: None,
            sized: Vec::new(),
        }
    }

    pub fn family(&self) -> Family {
        self.family
    }

    /// Make sure a face exists for (bold, px); bounded to a few sizes.
    pub fn prepare(&mut self, bold: bool, px: f32) {
        let key = (bold && self.bold.is_some(), (px * 4.0).round() as u32);
        if self.sized.iter().any(|(k, _)| *k == key) {
            return;
        }
        if self.sized.len() >= MAX_SIZES {
            self.sized.remove(0);
        }
        let base = if key.0 {
            self.bold.as_ref().unwrap_or(&self.regular)
        } else {
            &self.regular
        };
        let face = base.resized(key.1 as f32 / 4.0);
        self.sized.push((key, face));
    }

    /// The prepared face and whether bold must be synthesized.
    pub fn face(&self, bold: bool, px: f32) -> (&FontSprites, bool) {
        let real_bold = bold && self.bold.is_some();
        let key = (real_bold, (px * 4.0).round() as u32);
        let face = self
            .sized
            .iter()
            .find(|(k, _)| *k == key)
            .map_or(&self.regular, |(_, face)| face);
        (face, bold && !real_bold)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn liberation_is_the_fallback_and_bold_is_synthesized() {
        let mut fonts = StartFonts::from_sources(None);
        assert_eq!(fonts.family(), Family::Liberation);
        fonts.prepare(true, 14.0);
        let (face, synthetic) = fonts.face(true, 14.0);
        assert!(synthetic);
        assert_eq!(face.pixel_size(), 14.0);
        // Sizes are bounded; the oldest prepared face is dropped.
        for px in 0..10 {
            fonts.prepare(false, 10.0 + px as f32);
        }
        assert!(fonts.sized.len() <= MAX_SIZES);
    }

    #[test]
    fn configured_private_font_reaches_the_start_painter_and_none_keeps_liberation() {
        let private = crate::style_art::private_face_for_test();
        assert!(!private.is_proportional());
        let fonts = StartFonts::load(Some(&private));
        assert_eq!(fonts.family(), Family::Private);
        assert!(fonts.regular.shares_source(&private));
        let bundled = FontSprites::proportional(LIBERATION.to_vec(), 11.0).unwrap();
        assert_eq!(
            StartFonts::load(Some(&bundled)).family(),
            Family::Liberation
        );
        assert_eq!(StartFonts::load(None).family(), Family::Liberation);
    }

    #[test]
    fn untrusted_or_invalid_faces_are_rejected() {
        let dir = std::env::temp_dir().join(format!("rb-start-fonts-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let bogus = dir.join("bogus.ttf");
        std::fs::write(&bogus, b"not a font").unwrap();
        assert!(read_face(&bogus).is_none());
        let link = dir.join("link.ttf");
        let _ = std::fs::remove_file(&link);
        std::os::unix::fs::symlink(&bogus, &link).unwrap();
        assert!(read_face(&link).is_none());
        assert!(read_face(&dir.join("missing.ttf")).is_none());
        std::fs::remove_dir_all(&dir).unwrap();
        // A broken "Tahoma" pair falls back rather than failing.
        let fonts = StartFonts::from_sources(Some((b"x".to_vec(), b"y".to_vec())));
        assert_eq!(fonts.family(), Family::Liberation);
    }

    #[test]
    fn installed_tahoma_is_used_when_trusted_paths_exist() {
        let (Some(regular), Some(bold)) = (
            read_face(Path::new(TAHOMA_REGULAR)),
            read_face(Path::new(TAHOMA_BOLD)),
        ) else {
            return; // fonts-wine not installed on this host
        };
        let mut fonts = StartFonts::from_sources(Some((regular, bold)));
        assert_eq!(fonts.family(), Family::Tahoma);
        fonts.prepare(true, 13.0);
        assert!(!fonts.face(true, 13.0).1);
    }
}
