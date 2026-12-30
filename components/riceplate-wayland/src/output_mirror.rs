//! Which monitors repeat another one.
//!
//! RiceBowl mirrors a screen by letting two monitors show the same place of
//! the desktop: the compositor then draws the same windows on both, without a
//! copy, a capture or another process. Such a monitor must not get a panel, a
//! wallpaper or icons of its own, because they would lie on top of the first
//! one's. The monitor that was there first is the original. The settings
//! switch the repeating one off and on again to make sure of that.

use smithay_client_toolkit::output::OutputState;
use wayland_client::protocol::wl_output;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Place {
    /// The registry name, which grows with every monitor that appears.
    id: u32,
    x: i32,
    y: i32,
    width: i32,
    height: i32,
}

/// Does `one` cover the middle of `other`? Monitors that merely touch or
/// overlap by a few pixels are ordinary neighbours.
fn covers_middle(one: Place, other: Place) -> bool {
    let (x, y) = (other.x + other.width / 2, other.y + other.height / 2);
    (one.x..one.x + one.width).contains(&x) && (one.y..one.y + one.height).contains(&y)
}

fn repeats(place: Place, all: &[Place]) -> bool {
    all.iter().any(|other| {
        other.id < place.id && covers_middle(place, *other) && covers_middle(*other, place)
    })
}

fn place(outputs: &OutputState, output: &wl_output::WlOutput) -> Option<Place> {
    let info = outputs.info(output)?;
    let ((x, y), (width, height)) = (info.logical_position?, info.logical_size?);
    (width > 0 && height > 0).then_some(Place {
        id: info.id,
        x,
        y,
        width,
        height,
    })
}

/// The monitor this one repeats, or `None` for a monitor of its own.
pub(crate) fn original(
    outputs: &OutputState,
    output: &wl_output::WlOutput,
) -> Option<wl_output::WlOutput> {
    let own = place(outputs, output)?;
    outputs
        .outputs()
        .filter_map(|other| Some((place(outputs, &other)?, other)))
        .filter(|(other, _)| repeats(own, &[*other]))
        .min_by_key(|(other, _)| other.id)
        .map(|(_, other)| other)
}

/// Does this monitor only repeat another one?
pub(crate) fn is_mirror(outputs: &OutputState, output: &wl_output::WlOutput) -> bool {
    original(outputs, output).is_some()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn at(id: u32, x: i32, y: i32, width: i32, height: i32) -> Place {
        Place {
            id,
            x,
            y,
            width,
            height,
        }
    }

    #[test]
    fn only_the_later_monitor_on_the_same_place_is_a_mirror() {
        let laptop = at(4, 0, 0, 1920, 1200);
        let beamer = at(9, -108, 0, 2137, 1202);
        let beside = at(7, 1920, 0, 2560, 1440);
        let all = [beside, beamer, laptop];
        assert!(repeats(beamer, &all));
        assert!(!repeats(laptop, &all));
        assert!(!repeats(beside, &all));
    }

    #[test]
    fn neighbours_that_overlap_by_a_rounding_error_stay_independent() {
        let left = at(1, 0, 0, 1537, 960);
        let right = at(2, 1536, 0, 1920, 1080);
        assert!(!repeats(right, &[left, right]));
        // A small screen placed in the corner of a large one is no copy either.
        let large = at(1, 0, 0, 3840, 2160);
        let corner = at(2, 0, 0, 1280, 720);
        assert!(!repeats(corner, &[large, corner]));
    }
}
