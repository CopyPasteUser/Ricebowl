//! Tiling the focused window into halves and corners (Super+arrows, menu bar).
//!
//! labwc snaps windows only from its own key bindings and tells nobody where a
//! window is. RicePlate therefore remembers the last tile of each window, works
//! out the next one and presses a key that only the private `rc.xml` knows
//! (F25 to F32, see `ricebowl/de/window_tiles.py`) on a short-lived virtual
//! keyboard. Halves are labwc's `SnapToEdge`, corners its `SnapToRegion`.

use std::{
    ffi::CString,
    fmt::Write as _,
    fs::File,
    io::{self, Write},
    os::fd::{AsFd, FromRawFd},
    time::{Duration, Instant},
};
use wayland_client::{
    delegate_noop,
    protocol::{
        wl_keyboard::{KeyState, KeymapFormat},
        wl_seat::WlSeat,
    },
    QueueHandle,
};
use wayland_protocols_misc::zwp_virtual_keyboard_v1::client::{
    zwp_virtual_keyboard_manager_v1::ZwpVirtualKeyboardManagerV1,
    zwp_virtual_keyboard_v1::ZwpVirtualKeyboardV1,
};

use crate::RicePlate;

/// What a window does on the monitors within this time follows from the arrow:
/// it jumps to the next one, or a slow one sticks out for a moment.
const CROSSING: Duration = Duration::from_secs(1);
/// labwc waits 100 ms for a program to take a new size and then forgets the
/// new place. A corner is therefore pressed once more after this time.
pub const SETTLE: Duration = Duration::from_millis(300);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Arrow {
    Left,
    Right,
    Up,
    Down,
}

/// Column and row of a tile: -1 is left or top, 1 right or bottom, 0 the full length.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Tile {
    x: i8,
    y: i8,
}

impl Tile {
    pub const LEFT: Self = Self { x: -1, y: 0 };
    pub const RIGHT: Self = Self { x: 1, y: 0 };
    pub const TOP: Self = Self { x: 0, y: -1 };
    pub const BOTTOM: Self = Self { x: 0, y: 1 };
    /// The order of the keys F25 to F32.
    const ALL: [Self; 8] = [
        Self::LEFT,
        Self::RIGHT,
        Self::TOP,
        Self::BOTTOM,
        Self { x: -1, y: -1 },
        Self { x: 1, y: -1 },
        Self { x: -1, y: 1 },
        Self { x: 1, y: 1 },
    ];

    fn half(arrow: Arrow) -> Self {
        match arrow {
            Arrow::Left => Self::LEFT,
            Arrow::Right => Self::RIGHT,
            Arrow::Up => Self::TOP,
            Arrow::Down => Self::BOTTOM,
        }
    }

    /// The arrow turns a half into a corner and a corner into its neighbour;
    /// an arrow the corner already has opens it to the whole half.
    fn towards(self, arrow: Arrow) -> Self {
        let half = Self::half(arrow);
        if half.x != 0 && self.y != 0 && self.x != half.x {
            Self {
                x: half.x,
                y: self.y,
            }
        } else if half.y != 0 && self.x != 0 && self.y != half.y {
            Self {
                x: self.x,
                y: half.y,
            }
        } else {
            half
        }
    }

    pub fn is_corner(self) -> bool {
        self.x != 0 && self.y != 0
    }

    /// The corner with the origin of the half `next`. Going there first only
    /// moves the window, so a slow program cannot lose its new place.
    fn stopover(self, next: Self) -> Option<Self> {
        let corner = Self {
            x: if next.x == 0 { -1 } else { next.x },
            y: if next.y == 0 { -1 } else { next.y },
        };
        (self.is_corner() && !next.is_corner() && corner != self).then_some(corner)
    }

    fn key(self) -> u32 {
        let index = Self::ALL.iter().position(|&tile| tile == self);
        FIRST_KEY + index.expect("every tile is listed") as u32
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Step {
    /// The tile and, if it is not reached directly, the corner before it.
    Tile(Tile, Option<Tile>),
    Maximize,
    Restore,
}

/// What RicePlate remembers about one window.
#[derive(Debug, Clone, Copy, Default)]
pub struct Memory {
    tile: Option<Tile>,
    /// Maximized by Super+Up (Cobalt), which counts as the top half.
    full: bool,
    /// The same half again: labwc may move the window to the next monitor.
    again: bool,
    since: Option<Instant>,
}

impl Memory {
    /// `maximizing`: Super+Up maximizes and Super+Down restores, as in Windows.
    pub fn step(&mut self, arrow: Arrow, maximized: bool, maximizing: bool, now: Instant) -> Step {
        let full = self.full && maximized;
        let tile = if full {
            Some(Tile::TOP)
        } else {
            self.tile.filter(|_| !maximized)
        };
        if maximizing && matches!(arrow, Arrow::Up | Arrow::Down) {
            if maximized {
                *self = Self::default();
                return Step::Restore;
            }
            if arrow == Arrow::Up && !tile.is_some_and(|tile| tile.x != 0 && tile.y != -1) {
                *self = Self {
                    full: true,
                    ..Self::default()
                };
                return Step::Maximize;
            }
        }
        let next = tile.map_or(Tile::half(arrow), |tile| tile.towards(arrow));
        let stopover = tile.and_then(|tile| tile.stopover(next));
        self.set(next, now);
        Step::Tile(next, stopover)
    }

    pub fn set(&mut self, next: Tile, now: Instant) {
        *self = Self {
            tile: Some(next),
            full: false,
            again: self.tile == Some(next),
            since: Some(now),
        };
    }

    pub fn is_at(&self, tile: Tile) -> bool {
        self.tile == Some(tile)
    }

    /// The window appeared on another monitor.
    pub fn moved(&mut self, now: Instant) {
        let by_arrow = self
            .since
            .is_some_and(|start| now.saturating_duration_since(start) < CROSSING);
        if !by_arrow {
            *self = Self::default();
        } else if std::mem::take(&mut self.again) {
            // labwc puts it on the near side there: the opposite half.
            self.tile = self.tile.map(|tile| Tile {
                x: -tile.x,
                y: -tile.y,
            });
        }
    }

    /// Maximized or restored by something other than these keys.
    pub fn maximized(&mut self, maximized: bool) {
        if maximized != self.full {
            *self = Self::default();
        }
    }
}

/// Any codes do: only the private keymap below gives them a meaning.
const FIRST_KEY: u32 = 193;
const FIRST_NAME: usize = 25;

fn keymap() -> String {
    let (mut codes, mut symbols) = (String::new(), String::new());
    for (index, tile) in Tile::ALL.iter().enumerate() {
        // XKB counts eight higher than evdev.
        let _ = write!(codes, " <T{index}> = {};", tile.key() + 8);
        let _ = write!(
            symbols,
            " key <T{index}> {{ [ F{} ] }};",
            FIRST_NAME + index
        );
    }
    format!(
        "xkb_keymap {{\n\
         xkb_keycodes \"riceplate\" {{ minimum = 8; maximum = 255;{codes} }};\n\
         xkb_types \"riceplate\" {{ include \"complete\" }};\n\
         xkb_compatibility \"riceplate\" {{ include \"complete\" }};\n\
         xkb_symbols \"riceplate\" {{{symbols} }};\n\
         }};\n"
    )
}

/// The keymap in an anonymous file, NUL-terminated as the protocol expects.
fn keymap_file() -> io::Result<(File, u32)> {
    let name = CString::new("riceplate-keymap").expect("static name");
    // SAFETY: `name` is a valid C string and the returned descriptor is owned
    // by nobody else.
    let mut file = unsafe {
        let fd = libc::memfd_create(name.as_ptr(), libc::MFD_CLOEXEC);
        if fd < 0 {
            return Err(io::Error::last_os_error());
        }
        File::from_raw_fd(fd)
    };
    let text = keymap();
    file.write_all(text.as_bytes())?;
    file.write_all(&[0])?;
    Ok((file, text.len() as u32 + 1))
}

/// Press and release the key that puts the focused window into `tile`.
///
/// No modifiers are sent: labwc looks at those of this keyboard only, so a
/// Super key that is still held down does not matter.
pub fn press(
    manager: &ZwpVirtualKeyboardManagerV1,
    seat: &WlSeat,
    tile: Tile,
    qh: &QueueHandle<RicePlate>,
) -> io::Result<()> {
    let (file, size) = keymap_file()?;
    let keyboard = manager.create_virtual_keyboard(seat, qh, ());
    keyboard.keymap(KeymapFormat::XkbV1.into(), file.as_fd(), size);
    // Only the binding looks at the event, never its time stamp.
    keyboard.key(0, tile.key(), KeyState::Pressed.into());
    keyboard.key(0, tile.key(), KeyState::Released.into());
    keyboard.destroy();
    Ok(())
}

delegate_noop!(RicePlate: ignore ZwpVirtualKeyboardManagerV1);
delegate_noop!(RicePlate: ignore ZwpVirtualKeyboardV1);

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Seek};
    use Arrow::{Down, Left, Right, Up};

    const TOP_LEFT: Tile = Tile { x: -1, y: -1 };
    const TOP_RIGHT: Tile = Tile { x: 1, y: -1 };
    const BOTTOM_LEFT: Tile = Tile { x: -1, y: 1 };
    const BOTTOM_RIGHT: Tile = Tile { x: 1, y: 1 };

    fn walk(arrows: &[Arrow]) -> Tile {
        let mut memory = Memory::default();
        let mut last = None;
        for &arrow in arrows {
            last = Some(memory.step(arrow, false, false, Instant::now()));
        }
        match last {
            Some(Step::Tile(tile, _)) => tile,
            other => panic!("{other:?}"),
        }
    }

    #[test]
    fn the_owners_walk_goes_up_top_left_bottom_left() {
        assert_eq!(walk(&[Up]), Tile::TOP);
        assert_eq!(walk(&[Up, Left]), TOP_LEFT);
        assert_eq!(walk(&[Up, Left, Down]), BOTTOM_LEFT);
        assert_eq!(walk(&[Up, Left, Down, Right]), BOTTOM_RIGHT);
        assert_eq!(walk(&[Up, Left, Down, Right, Up]), TOP_RIGHT);
    }

    #[test]
    fn halves_open_corners_and_corners_open_halves() {
        assert_eq!(walk(&[Left, Up]), TOP_LEFT);
        assert_eq!(walk(&[Right, Down]), BOTTOM_RIGHT);
        assert_eq!(walk(&[Up, Left, Left]), Tile::LEFT);
        assert_eq!(walk(&[Up, Left, Up]), Tile::TOP);
        assert_eq!(walk(&[Left, Right]), Tile::RIGHT);
        assert_eq!(walk(&[Up, Down]), Tile::BOTTOM);
        assert_eq!(walk(&[Left, Left]), Tile::LEFT);
    }

    #[test]
    fn cobalt_maximizes_upwards_and_still_reaches_every_corner() {
        let now = Instant::now();
        let mut memory = Memory::default();
        assert_eq!(memory.step(Up, false, true, now), Step::Maximize);
        memory.maximized(true);
        assert_eq!(
            memory.step(Left, true, true, now),
            Step::Tile(TOP_LEFT, None)
        );
        memory.maximized(false);
        assert_eq!(
            memory.step(Down, false, true, now),
            Step::Tile(BOTTOM_LEFT, None)
        );
        assert_eq!(
            memory.step(Up, false, true, now),
            Step::Tile(TOP_LEFT, None)
        );
        assert_eq!(memory.step(Up, false, true, now), Step::Maximize);
        memory.maximized(true);
        assert_eq!(memory.step(Down, true, true, now), Step::Restore);
        memory.maximized(false);
        // Maximized with the title bar: an arrow gives the plain half.
        memory.maximized(true);
        assert_eq!(
            memory.step(Left, true, true, now),
            Step::Tile(Tile::LEFT, None)
        );
    }

    #[test]
    fn a_window_on_another_monitor_is_not_where_it_was() {
        let now = Instant::now();
        let mut memory = Memory::default();
        memory.step(Right, false, false, now);
        memory.moved(now + CROSSING); // dragged there later
        assert!(memory.tile.is_none());

        // A slow window leaves the maximized state and sticks out for a moment.
        let mut memory = Memory::default();
        memory.step(Right, false, false, now);
        memory.moved(now);
        assert!(memory.is_at(Tile::RIGHT));

        let mut memory = Memory::default();
        memory.step(Right, false, false, now);
        memory.step(Right, false, false, now);
        memory.moved(now); // labwc moved it to the left half over there
        assert_eq!(
            memory.step(Up, false, false, now),
            Step::Tile(TOP_LEFT, None)
        );

        let mut memory = Memory::default();
        memory.step(Right, false, false, now);
        memory.step(Right, false, false, now);
        memory.moved(now + CROSSING); // dragged there later
        assert!(memory.tile.is_none());
    }

    #[test]
    fn maximizing_with_the_title_bar_forgets_the_tile() {
        let mut memory = Memory::default();
        memory.step(Up, false, false, Instant::now());
        memory.maximized(true);
        let step = memory.step(Left, true, false, Instant::now());
        assert_eq!(step, Step::Tile(Tile::LEFT, None));
    }

    #[test]
    fn a_half_is_reached_through_the_corner_with_its_origin() {
        assert_eq!(BOTTOM_LEFT.stopover(Tile::LEFT), Some(TOP_LEFT));
        assert_eq!(BOTTOM_RIGHT.stopover(Tile::RIGHT), Some(TOP_RIGHT));
        assert_eq!(TOP_RIGHT.stopover(Tile::TOP), Some(TOP_LEFT));
        assert_eq!(BOTTOM_RIGHT.stopover(Tile::BOTTOM), Some(BOTTOM_LEFT));
        assert_eq!(TOP_LEFT.stopover(Tile::LEFT), None);
        assert_eq!(BOTTOM_LEFT.stopover(Tile::BOTTOM), None);
        assert_eq!(BOTTOM_LEFT.stopover(TOP_LEFT), None);
        assert_eq!(Tile::LEFT.stopover(Tile::RIGHT), None);
    }

    #[test]
    fn the_keymap_file_is_complete_and_terminated() {
        let (mut file, size) = keymap_file().unwrap();
        let mut text = Vec::new();
        file.rewind().unwrap();
        file.read_to_end(&mut text).unwrap();
        assert_eq!(text.len(), size as usize);
        assert_eq!(text.pop(), Some(0));
        assert_eq!(text, keymap().as_bytes());
    }

    #[test]
    fn every_tile_has_its_own_key() {
        let text = keymap();
        for (index, tile) in Tile::ALL.iter().enumerate() {
            assert!(text.contains(&format!("<T{index}> = {};", tile.key() + 8)));
            assert!(text.contains(&format!("key <T{index}> {{ [ F{} ] }};", 25 + index)));
        }
        assert!(Tile::ALL.last().unwrap().key() + 8 <= 255);
    }
}
