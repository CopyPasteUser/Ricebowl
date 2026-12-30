//! Swipes with three or four fingers on a touchpad.
//!
//! Part of the `--controller` process. The kernel is told to deliver nothing
//! but "three fingers down": moving the pointer or scrolling never wakes the
//! process. libinput keeps the touchpad; reading along takes nothing away.

use std::fs::{self, File};
use std::io::{self, Read};
use std::os::fd::{AsRawFd, RawFd};
use std::path::Path;
use std::time::{Duration, Instant};

use crate::controller::{abs_info, has_bit, open_input, ABS_X, ABS_Y, EV_ABS, EV_KEY, EV_SYN};

const SYN_REPORT: u16 = 0;
const BTN_TOOL_FINGER: usize = 0x145;
const BTN_TOOL_TRIPLETAP: u16 = 0x14e;
const BTN_TOOL_QUADTAP: u16 = 0x14f;
const INPUT_PROP_DIRECT: usize = 1;
/// Millimetres until a movement counts.
const FAR: f64 = 18.0;
/// Slower than this is resting, not swiping.
const LONGEST: Duration = Duration::from_millis(900);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Swipe {
    Left,
    Right,
    Up,
    Down,
}

/// Decides from finger count and position; knows no device.
#[derive(Default)]
struct Tracker {
    /// Units per millimetre.
    scale: (f64, f64),
    three: bool,
    four: bool,
    at: (Option<i32>, Option<i32>),
    from: Option<(i32, i32, Instant)>,
    done: bool,
}

impl Tracker {
    fn fingers(&mut self, code: u16, down: bool) {
        if code == BTN_TOOL_TRIPLETAP {
            self.three = down;
        } else {
            self.four = down;
        }
        // Another finger may move the reported point: begin again there.
        self.from = None;
    }

    fn down(&self) -> bool {
        self.three || self.four
    }

    /// All changes of one moment have arrived.
    fn frame(&mut self, now: Instant) -> Option<Swipe> {
        if !self.down() {
            self.done = false;
            self.from = None;
            self.at = (None, None);
            return None;
        }
        let (Some(x), Some(y)) = self.at else {
            return None;
        };
        let (from_x, from_y, since) = *self.from.get_or_insert((x, y, now));
        if self.done {
            return None;
        }
        if now.duration_since(since) > LONGEST {
            self.from = Some((x, y, now));
            return None;
        }
        let right = f64::from(x - from_x) / self.scale.0;
        let down = f64::from(y - from_y) / self.scale.1;
        let (long, short) = (right.abs().max(down.abs()), right.abs().min(down.abs()));
        if long < FAR || short > long * 0.6 {
            return None;
        }
        self.done = true;
        Some(match (right.abs() > down.abs(), right > 0.0, down > 0.0) {
            (true, true, _) => Swipe::Right,
            (true, false, _) => Swipe::Left,
            (false, _, true) => Swipe::Down,
            (false, _, false) => Swipe::Up,
        })
    }
}

pub struct Touchpad {
    pub node: String,
    pub file: File,
    tracker: Tracker,
}

/// Only sysfs is read here: keyboards and mice are never opened.
fn is_touchpad(device: &Path) -> bool {
    let text = |name: &str| fs::read_to_string(device.join(name)).unwrap_or_default();
    let (keys, axes) = (text("capabilities/key"), text("capabilities/abs"));
    has_bit(&keys, BTN_TOOL_FINGER)
        && has_bit(&keys, BTN_TOOL_TRIPLETAP as usize)
        && has_bit(&axes, ABS_X as usize)
        && has_bit(&axes, ABS_Y as usize)
        && !has_bit(&text("properties"), INPUT_PROP_DIRECT)
}

/// `EVIOCSMASK`: which codes of one type this open file receives.
fn listen(fd: RawFd, kind: u16, codes: &[u16]) {
    #[repr(C)]
    struct InputMask {
        kind: u32,
        size: u32,
        codes: u64,
    }
    let mut bits = [0u8; 96]; // KEY_CNT / 8
    for code in codes {
        bits[*code as usize / 8] |= 1 << (code % 8);
    }
    let mask = InputMask {
        kind: kind.into(),
        size: bits.len() as u32,
        codes: bits.as_ptr() as u64,
    };
    let request = (1u64 << 30) | ((std::mem::size_of::<InputMask>() as u64) << 16) | 0x4593;
    // SAFETY: the kernel only reads the struct and `size` bytes behind `codes`.
    // An old kernel refuses; then more events arrive than needed, that is all.
    unsafe { libc::ioctl(fd, request as _, &mask) };
}

impl Touchpad {
    pub fn open(node: &str) -> io::Result<Option<Self>> {
        if !is_touchpad(&Path::new("/sys/class/input").join(node).join("device")) {
            return Ok(None);
        }
        let file = open_input(&Path::new("/dev/input").join(node), false)?;
        let scale = |axis| {
            abs_info(file.as_raw_fd(), axis).map_or(1.0, |info| {
                if info.resolution > 0 {
                    f64::from(info.resolution)
                } else {
                    // Unknown size: take an ordinary pad of 100 mm.
                    (f64::from(info.maximum - info.minimum) / 100.0).max(1.0)
                }
            })
        };
        let scale = (scale(ABS_X), scale(ABS_Y));
        let fd = file.as_raw_fd();
        // The mask of EV_SYN says which types arrive at all.
        listen(fd, EV_SYN, &[EV_SYN, EV_KEY, EV_ABS]);
        listen(fd, EV_KEY, &[BTN_TOOL_TRIPLETAP, BTN_TOOL_QUADTAP]);
        listen(fd, EV_ABS, &[]);
        Ok(Some(Self::new(node, file, scale)))
    }

    /// Events from a pipe with 10 units per millimetre, for tests in a
    /// disposable session.
    pub fn fixture(path: &Path) -> io::Result<Self> {
        Ok(Self::new("test", open_input(path, true)?, (10.0, 10.0)))
    }

    fn new(node: &str, file: File, scale: (f64, f64)) -> Self {
        Self {
            node: node.to_owned(),
            file,
            tracker: Tracker {
                scale,
                ..Tracker::default()
            },
        }
    }

    /// Handle everything the touchpad has to say. `Err`: it is gone.
    pub fn read(&mut self, now: Instant, out: &mut Vec<Swipe>) -> io::Result<()> {
        const SIZE: usize = std::mem::size_of::<libc::input_event>();
        let mut bytes = [0u8; SIZE * 64];
        loop {
            let count = match self.file.read(&mut bytes) {
                Ok(0) => return Err(io::ErrorKind::UnexpectedEof.into()),
                Ok(count) => count,
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => return Ok(()),
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            };
            for raw in bytes[..count].chunks_exact(SIZE) {
                // SAFETY: SIZE bytes of plain integers, read without alignment.
                let event: libc::input_event =
                    unsafe { std::ptr::read_unaligned(raw.as_ptr().cast()) };
                match (event.type_, event.code) {
                    (EV_KEY, BTN_TOOL_TRIPLETAP | BTN_TOOL_QUADTAP) => {
                        self.fingers(event.code, event.value != 0);
                    }
                    (EV_ABS, ABS_X) => self.tracker.at.0 = Some(event.value),
                    (EV_ABS, ABS_Y) => self.tracker.at.1 = Some(event.value),
                    (EV_SYN, SYN_REPORT) => out.extend(self.tracker.frame(now)),
                    _ => {}
                }
            }
        }
    }

    fn fingers(&mut self, code: u16, down: bool) {
        let before = self.tracker.down();
        self.tracker.fingers(code, down);
        let fd = self.file.as_raw_fd();
        match (before, self.tracker.down()) {
            (false, true) => {
                listen(fd, EV_ABS, &[ABS_X, ABS_Y]);
                // Where the fingers are now; only changes are reported later.
                if let (Some(x), Some(y)) = (abs_info(fd, ABS_X), abs_info(fd, ABS_Y)) {
                    self.tracker.at = (Some(x.value), Some(y.value));
                }
            }
            (true, false) => listen(fd, EV_ABS, &[]),
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tracker() -> Tracker {
        Tracker {
            scale: (10.0, 10.0),
            ..Tracker::default()
        }
    }

    fn step(pad: &mut Tracker, x: i32, y: i32, now: Instant) -> Option<Swipe> {
        pad.at = (Some(x), Some(y));
        pad.frame(now)
    }

    #[test]
    fn each_direction_counts_once_until_the_fingers_leave() {
        let now = Instant::now();
        for (x, y, expected) in [
            (300, 20, Swipe::Right),
            (-300, 0, Swipe::Left),
            (10, 200, Swipe::Down),
            (-30, -200, Swipe::Up),
        ] {
            let mut pad = tracker();
            assert_eq!(step(&mut pad, 0, 0, now), None);
            pad.fingers(BTN_TOOL_TRIPLETAP, true);
            assert_eq!(step(&mut pad, 0, 0, now), None);
            assert_eq!(step(&mut pad, x / 3, y / 3, now), None);
            assert_eq!(step(&mut pad, x, y, now), Some(expected));
            assert_eq!(step(&mut pad, x * 3, y * 3, now), None);
            pad.fingers(BTN_TOOL_TRIPLETAP, false);
            assert_eq!(pad.frame(now), None);
            pad.fingers(BTN_TOOL_TRIPLETAP, true);
            assert_eq!(step(&mut pad, 0, 0, now), None);
            assert_eq!(step(&mut pad, x, y, now), Some(expected));
        }
    }

    #[test]
    fn a_fourth_finger_continues_the_same_swipe_without_a_second_one() {
        let now = Instant::now();
        let mut pad = tracker();
        pad.fingers(BTN_TOOL_TRIPLETAP, true);
        step(&mut pad, 0, 0, now);
        assert_eq!(step(&mut pad, 200, 0, now), Some(Swipe::Right));
        pad.fingers(BTN_TOOL_TRIPLETAP, false);
        pad.fingers(BTN_TOOL_QUADTAP, true);
        assert_eq!(step(&mut pad, 900, 0, now), None);
        assert_eq!(step(&mut pad, 1300, 0, now), None);
    }

    #[test]
    fn diagonal_slow_and_two_finger_movements_do_nothing() {
        let now = Instant::now();
        let mut pad = tracker();
        assert_eq!(step(&mut pad, 0, 0, now), None);
        assert_eq!(step(&mut pad, 900, 0, now), None);
        pad.fingers(BTN_TOOL_TRIPLETAP, true);
        step(&mut pad, 0, 0, now);
        assert_eq!(step(&mut pad, 250, 250, now), None);
        let mut pad = tracker();
        pad.fingers(BTN_TOOL_TRIPLETAP, true);
        for second in 0..5 {
            let now = now + Duration::from_secs(second);
            assert_eq!(step(&mut pad, second as i32 * 170, 0, now), None);
        }
    }
}
