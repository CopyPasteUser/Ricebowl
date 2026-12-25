//! P2-3: the grey screen fade behind XP's Turn Off / Log Off dialogs.
//!
//! XP desaturates the whole screen behind these dialogs. A layer-shell client
//! cannot read other surfaces' pixels without screencopy, so RiceBowl paints
//! an honest approximation: a translucent neutral-grey scrim that fades in over
//! a few steps on an overlay surface below the dialog. It takes no keyboard
//! focus and an empty input region, so it never traps the pointer; the
//! dialog itself stays the only modal target and the scrim is destroyed with
//! it.

use std::time::Duration;

/// Smooth ~50 Hz fade steps after the first paint (~240 ms total).
pub const STEPS: u8 = 12;
pub const STEP_DELAY: Duration = Duration::from_millis(20);
/// Final opacity (0–255): darkens without hiding the desktop.
pub const MAX_ALPHA: u8 = 0x78;
/// Neutral grey before premultiplication. A flat scrim pulls every pixel
/// toward this grey (desaturating it, as XP does) but cannot darken content
/// that is already darker than the grey; 0x40 keeps a black or very dark
/// desktop dark (about 12% grey, measured 0x1e) instead of lifting it to the
/// 17% grey the earlier 0x60 produced, while a bright desktop drops to
/// roughly two thirds.
const GREY: u8 = 0x40;

/// Opacity at `step` (clamped to the final value).
pub fn alpha(step: u8) -> u8 {
    let step = u32::from(step.min(STEPS));
    (u32::from(MAX_ALPHA) * (step + 1) / (u32::from(STEPS) + 1)) as u8
}

/// The premultiplied ARGB8888 pixel at `step`, ready for `fill_rect_px`.
pub fn pixel(step: u8) -> u32 {
    let a = u32::from(alpha(step));
    let c = u32::from(GREY) * a / 255;
    (a << 24) | (c << 16) | (c << 8) | c
}

/// The one animation in the native shell is this fade (about 360 ms). With a
/// reduced-motion request the scrim appears at its final opacity at once and
/// no timer is armed. Sources, read once per process (no daemon, no polling):
///
/// 1. `RICEBOWL_REDUCE_MOTION=1` (or `0` to force the animation);
/// 2. the GTK setting `gtk-enable-animations=false` in
///    `$XDG_CONFIG_HOME/gtk-4.0/settings.ini` or `gtk-3.0/settings.ini`.
///
/// Settings kept only in dconf/GSettings or an XDG portal are NOT read.
pub fn reduced_motion() -> bool {
    static REDUCED: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *REDUCED.get_or_init(|| {
        let config = std::env::var_os("XDG_CONFIG_HOME")
            .map(std::path::PathBuf::from)
            .filter(|path| path.is_absolute())
            .or_else(|| {
                std::env::var_os("HOME").map(|home| std::path::PathBuf::from(home).join(".config"))
            });
        let files: Vec<String> = config
            .iter()
            .flat_map(|root| ["gtk-4.0", "gtk-3.0"].map(|dir| root.join(dir).join("settings.ini")))
            .filter_map(|path| read_small_text(&path))
            .collect();
        reduced_motion_from(
            std::env::var("RICEBOWL_REDUCE_MOTION").ok().as_deref(),
            &files.iter().map(String::as_str).collect::<Vec<_>>(),
        )
    })
}

fn read_small_text(path: &std::path::Path) -> Option<String> {
    use std::io::Read;
    let file = std::fs::File::open(path).ok()?;
    let mut text = String::new();
    file.take(16 * 1024).read_to_string(&mut text).ok()?;
    Some(text)
}

/// Pure decision for [`reduced_motion`]: the environment value wins, then the
/// first GTK settings file that sets `gtk-enable-animations`.
pub fn reduced_motion_from(env_value: Option<&str>, gtk_settings: &[&str]) -> bool {
    match env_value.map(str::trim) {
        Some("1" | "true" | "yes") => return true,
        Some("0" | "false" | "no") => return false,
        _ => {}
    }
    for text in gtk_settings {
        for line in text.lines() {
            let Some((key, value)) = line.split_once('=') else {
                continue;
            };
            if key.trim() == "gtk-enable-animations" {
                return matches!(value.trim().to_ascii_lowercase().as_str(), "false" | "0");
            }
        }
    }
    false
}

/// The step the scrim starts at: the last one when motion is reduced.
pub fn first_step(reduced: bool) -> u8 {
    if reduced {
        STEPS
    } else {
        0
    }
}

/// Whether another fade step is due after `step`.
pub fn next_step(step: u8) -> Option<u8> {
    (step < STEPS).then_some(step + 1)
}

/// Kinds of dialog that get the scrim: the two XP session dialogs only. The
/// "programs still open" dialog must leave apps' own prompts unobscured.
pub fn wanted(kind: crate::luna_dialog::Kind) -> bool {
    matches!(
        kind,
        crate::luna_dialog::Kind::TurnOff | crate::luna_dialog::Kind::LogOff
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::luna_dialog::Kind;

    #[test]
    fn fade_rises_monotonically_to_a_translucent_maximum() {
        let alphas: Vec<u8> = (0..=STEPS).map(alpha).collect();
        assert!(alphas.windows(2).all(|pair| pair[0] < pair[1]));
        assert!(alphas[0] > 0);
        assert_eq!(*alphas.last().unwrap(), MAX_ALPHA);
        assert_eq!(alpha(200), MAX_ALPHA);
        assert!(MAX_ALPHA < 0xc0, "the desktop must stay visible");
        assert_eq!(next_step(0), Some(1));
        assert_eq!(next_step(STEPS), None);
    }

    #[test]
    fn reduced_motion_skips_the_fade_and_honours_documented_sources_only() {
        assert!(!reduced_motion_from(None, &[]));
        assert!(reduced_motion_from(Some("1"), &[]));
        assert!(!reduced_motion_from(
            Some("0"),
            &["gtk-enable-animations=false"]
        ));
        let ini = "[Settings]\ngtk-theme-name=Adwaita\ngtk-enable-animations = false\n";
        assert!(reduced_motion_from(None, &[ini]));
        assert!(!reduced_motion_from(
            None,
            &["[Settings]\ngtk-enable-animations=true\n"]
        ));
        // Unrelated keys, garbage and an unknown env value change nothing.
        assert!(!reduced_motion_from(Some("maybe"), &["no equals sign\n"]));
        // With reduced motion the scrim starts at its final opacity: no later step is due.
        assert_eq!(first_step(false), 0);
        assert_eq!(first_step(true), STEPS);
        assert_eq!(next_step(first_step(true)), None);
        assert_eq!(alpha(first_step(true)), MAX_ALPHA);
    }

    #[test]
    fn pixels_are_valid_premultiplied_neutral_grey() {
        for step in 0..=STEPS {
            let p = pixel(step);
            let [b, g, r, a] = p.to_le_bytes();
            assert_eq!(a, alpha(step));
            assert!(r == g && g == b, "neutral grey");
            assert!(r <= a, "premultiplied");
        }
    }

    #[test]
    fn only_session_dialogs_dim_the_screen() {
        assert!(wanted(Kind::TurnOff) && wanted(Kind::LogOff));
        for kind in [
            Kind::Run,
            Kind::Help,
            Kind::FileRename,
            Kind::FileTrash,
            Kind::CloseApps,
        ] {
            assert!(!wanted(kind), "{kind:?}");
        }
    }
}
