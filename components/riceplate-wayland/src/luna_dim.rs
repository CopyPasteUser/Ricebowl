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

/// Fade steps after the first paint (step 0 is already visible).
pub const STEPS: u8 = 4;
pub const STEP_DELAY: Duration = Duration::from_millis(90);
/// Final opacity (0–255): darkens without hiding the desktop.
pub const MAX_ALPHA: u8 = 0x70;
/// Neutral grey before premultiplication.
const GREY: u8 = 0x60;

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
