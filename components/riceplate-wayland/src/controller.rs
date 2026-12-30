//! Game controllers as mouse and keyboard for the desktop.
//!
//! `riceplate-native --controller` is one small process that sleeps until a
//! controller moves. It types and points through the compositor's virtual
//! keyboard and pointer, so it needs no special rights. As soon as another
//! program of the user (a game, Steam, a browser) has the controller open, it
//! leaves it alone. It ends when the setting is switched off.
//!
//! What a control does is decided in [`Mapper`], which knows neither devices
//! nor Wayland. The same process answers swipes on a touchpad ([`touchpad`]).
//!
//! [`touchpad`]: crate::touchpad

use std::ffi::CString;
use std::fs::{self, File};
use std::io::{self, Read, Write};
use std::os::fd::{AsFd, AsRawFd, FromRawFd, OwnedFd, RawFd};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant};

use wayland_client::{
    delegate_noop,
    globals::{registry_queue_init, GlobalListContents},
    protocol::{wl_keyboard, wl_pointer, wl_registry, wl_seat},
    Connection, Dispatch, EventQueue, QueueHandle,
};
use wayland_protocols_misc::zwp_virtual_keyboard_v1::client::{
    zwp_virtual_keyboard_manager_v1::ZwpVirtualKeyboardManagerV1,
    zwp_virtual_keyboard_v1::ZwpVirtualKeyboardV1,
};
use wayland_protocols_wlr::virtual_pointer::v1::client::{
    zwlr_virtual_pointer_manager_v1::ZwlrVirtualPointerManagerV1,
    zwlr_virtual_pointer_v1::ZwlrVirtualPointerV1,
};

use crate::luna_desktop_ipc::{self, Request};
use crate::touchpad::{Swipe, Touchpad};

const PREFERENCE: &str = "controller.json";
const TICK: Duration = Duration::from_millis(8);
/// The kernel tells of an open file just before /proc shows it.
const SETTLE: Duration = Duration::from_millis(150);

// linux/input-event-codes.h
pub const EV_SYN: u16 = 0;
pub const EV_KEY: u16 = 1;
pub const EV_ABS: u16 = 3;
const SYN_DROPPED: u16 = 3;
pub const ABS_X: u16 = 0;
pub const ABS_Y: u16 = 1;
const ABS_Z: u16 = 2;
const ABS_RX: u16 = 3;
const ABS_RY: u16 = 4;
const ABS_RZ: u16 = 5;
const ABS_GAS: u16 = 9;
const ABS_BRAKE: u16 = 10;
const ABS_HAT0X: u16 = 16;
const ABS_HAT0Y: u16 = 17;
const BTN_LEFT: u32 = 0x110;
const BTN_RIGHT: u32 = 0x111;
const BTN_SOUTH: u16 = 0x130;
const KEY_ESC: u32 = 1;
const KEY_TAB: u32 = 15;
const KEY_ENTER: u32 = 28;
const KEY_UP: u32 = 103;
const KEY_LEFT: u32 = 105;
const KEY_RIGHT: u32 = 106;
const KEY_DOWN: u32 = 108;
const KEY_LEFTMETA: u32 = 125;
/// F17 and F18: the keys that `shell_keys.py` binds to the neighbour desktops.
const KEY_DESKTOP_LEFT: u32 = 187;
const KEY_DESKTOP_RIGHT: u32 = 188;
const SHIFT: u32 = 1;
const ALT: u32 = 8;

const DEAD_ZONE: f64 = 0.18;
/// Pixels per second with the stick fully pushed.
const POINTER_SPEED: f64 = 1300.0;
const SCROLL_SPEED: f64 = 900.0;
const REPEAT_DELAY: Duration = Duration::from_millis(400);
const REPEAT_EVERY: Duration = Duration::from_millis(90);

#[derive(Debug, Clone, Copy, PartialEq)]
enum Output {
    Motion(f64, f64),
    Scroll(f64, f64),
    ScrollEnd,
    Button(u32, bool),
    /// A key pressed and released with these modifiers held.
    Tap(u32, u32),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Control {
    LeftX,
    LeftY,
    RightX,
    RightY,
    LeftTrigger,
    RightTrigger,
    HatX,
    HatY,
}

/// Which code means what; the drivers do not agree.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Layout {
    /// Sony and Nintendo drivers name the face buttons by position; the Xbox
    /// one calls the left button X = 0x133, which is "north" by position.
    by_position: bool,
    /// Without ABS_RX the right stick is on Z/RZ and the triggers on BRAKE/GAS.
    right_on_z: bool,
}

impl Layout {
    fn new(vendor: u32, has_rx: bool) -> Self {
        Self {
            by_position: matches!(vendor, 0x054c | 0x057e),
            right_on_z: !has_rx,
        }
    }

    fn control(self, axis: u16) -> Option<Control> {
        Some(match (axis, self.right_on_z) {
            (ABS_X, _) => Control::LeftX,
            (ABS_Y, _) => Control::LeftY,
            (ABS_Z, true) => Control::RightX,
            (ABS_RZ, true) => Control::RightY,
            (ABS_BRAKE, true) | (ABS_Z, false) => Control::LeftTrigger,
            (ABS_GAS, true) | (ABS_RZ, false) => Control::RightTrigger,
            (ABS_RX, false) => Control::RightX,
            (ABS_RY, false) => Control::RightY,
            (ABS_HAT0X, _) => Control::HatX,
            (ABS_HAT0Y, _) => Control::HatY,
            _ => return None,
        })
    }
}

/// Turns the state of one controller into pointer and key input.
struct Mapper {
    layout: Layout,
    left: (f64, f64),
    right: (f64, f64),
    triggers: (f64, f64),
    /// Buttons that may be held for dragging.
    held: Vec<u32>,
    direction: Option<(u32, Instant)>,
    hat: (i8, i8),
    scrolling: bool,
}

/// Length outside the dead zone, squared for fine control near the middle.
fn curve((x, y): (f64, f64)) -> (f64, f64) {
    let length = x.hypot(y);
    if length <= DEAD_ZONE {
        return (0.0, 0.0);
    }
    let strength = ((length.min(1.0) - DEAD_ZONE) / (1.0 - DEAD_ZONE)).powi(2);
    (x / length * strength, y / length * strength)
}

impl Mapper {
    fn new(layout: Layout) -> Self {
        Self {
            layout,
            left: (0.0, 0.0),
            right: (0.0, 0.0),
            triggers: (0.0, 0.0),
            held: Vec::new(),
            direction: None,
            hat: (0, 0),
            scrolling: false,
        }
    }

    fn button(&mut self, code: u16, pressed: bool, now: Instant, out: &mut Vec<Output>) {
        // 0x133 and 0x134 swap places between the drivers.
        let code = match (code, self.layout.by_position) {
            (0x133, true) => 0x134,
            (0x134, true) => 0x133,
            _ => code,
        };
        let mouse = match code {
            BTN_SOUTH => Some(BTN_LEFT),
            0x133 => Some(BTN_RIGHT),
            _ => None,
        };
        if let Some(mouse) = mouse {
            if pressed != self.held.contains(&mouse) {
                self.held.retain(|other| *other != mouse);
                if pressed {
                    self.held.push(mouse);
                }
                out.push(Output::Button(mouse, pressed));
            }
            return;
        }
        let direction = match code {
            0x220 => Some(KEY_UP),
            0x221 => Some(KEY_DOWN),
            0x222 => Some(KEY_LEFT),
            0x223 => Some(KEY_RIGHT),
            _ => None,
        };
        if let Some(key) = direction {
            if pressed {
                self.point(Some(key), now, out);
            } else if self.direction.is_some_and(|(held, _)| held == key) {
                self.direction = None;
            }
            return;
        }
        if !pressed {
            return;
        }
        out.push(match code {
            0x131 => Output::Tap(KEY_ESC, 0),
            0x134 => Output::Tap(KEY_ENTER, 0),
            0x136 => Output::Tap(KEY_TAB, SHIFT),
            0x137 => Output::Tap(KEY_TAB, 0),
            0x13a => Output::Tap(KEY_TAB, ALT),
            // A tap on Super opens the menu each rice puts there.
            0x13b | 0x13c => Output::Tap(KEY_LEFTMETA, 0),
            _ => return,
        });
    }

    fn point(&mut self, key: Option<u32>, now: Instant, out: &mut Vec<Output>) {
        self.direction = key.map(|key| (key, now + REPEAT_DELAY));
        out.extend(key.map(|key| Output::Tap(key, 0)));
    }

    /// Sticks and the hat run from -1 to 1, triggers from 0 to 1.
    fn axis(&mut self, control: Control, value: f64, now: Instant, out: &mut Vec<Output>) {
        match control {
            Control::LeftX => self.left.0 = value,
            Control::LeftY => self.left.1 = value,
            Control::RightX => self.right.0 = value,
            Control::RightY => self.right.1 = value,
            Control::LeftTrigger => self.triggers.0 = value,
            Control::RightTrigger => self.triggers.1 = value,
            Control::HatX | Control::HatY => {
                let side = value.round() as i8;
                let before = self.hat;
                if control == Control::HatX {
                    self.hat.0 = side;
                } else {
                    self.hat.1 = side;
                }
                if self.hat == before {
                    return;
                }
                let key = match (control, side, self.hat) {
                    (Control::HatX, -1, _) => Some(KEY_LEFT),
                    (Control::HatX, 1, _) => Some(KEY_RIGHT),
                    (Control::HatY, -1, _) => Some(KEY_UP),
                    (Control::HatY, 1, _) => Some(KEY_DOWN),
                    _ => None,
                };
                self.point(key, now, out);
            }
        }
    }

    fn moving(&self) -> bool {
        self.scrolling || curve(self.left) != (0.0, 0.0) || curve(self.right) != (0.0, 0.0)
    }

    /// How long nothing happens unless the controller moves.
    fn wait(&self, now: Instant) -> Option<Duration> {
        if self.moving() {
            return Some(TICK);
        }
        self.direction
            .map(|(_, due)| due.saturating_duration_since(now))
    }

    /// Input that depends on time: sticks held away from the middle, repeats.
    fn tick(&mut self, passed: Duration, now: Instant, out: &mut Vec<Output>) {
        let seconds = passed.as_secs_f64();
        let (x, y) = curve(self.left);
        if (x, y) != (0.0, 0.0) {
            // Left trigger for precision, right trigger for long ways.
            let speed = POINTER_SPEED * (1.0 - 0.8 * self.triggers.0) * (1.0 + self.triggers.1);
            out.push(Output::Motion(x * speed * seconds, y * speed * seconds));
        }
        let (x, y) = curve(self.right);
        if (x, y) != (0.0, 0.0) {
            self.scrolling = true;
            let way = SCROLL_SPEED * seconds;
            out.push(Output::Scroll(x * way, y * way));
        } else if self.scrolling {
            self.scrolling = false;
            out.push(Output::ScrollEnd);
        }
        if let Some((key, due)) = &mut self.direction {
            if now >= *due {
                *due = now + REPEAT_EVERY;
                out.push(Output::Tap(*key, 0));
            }
        }
    }

    /// Let go of everything, for a controller that went away or is in use.
    fn release(&mut self, out: &mut Vec<Output>) {
        out.extend(self.held.drain(..).map(|b| Output::Button(b, false)));
        if self.scrolling {
            self.scrolling = false;
            out.push(Output::ScrollEnd);
        }
        self.direction = None;
    }
}

#[derive(Debug, Clone, Copy, Default)]
#[repr(C)]
pub struct AbsInfo {
    pub value: i32,
    pub minimum: i32,
    pub maximum: i32,
    fuzz: i32,
    flat: i32,
    pub resolution: i32,
}

impl AbsInfo {
    fn normal(&self, control: Control, value: i32) -> f64 {
        let span = f64::from(self.maximum) - f64::from(self.minimum);
        if span <= 0.0 {
            return 0.0;
        }
        let part = ((f64::from(value) - f64::from(self.minimum)) / span).clamp(0.0, 1.0);
        match control {
            Control::LeftTrigger | Control::RightTrigger => part,
            _ => part * 2.0 - 1.0,
        }
    }
}

/// `EVIOCGABS(axis)`
pub fn abs_info(fd: RawFd, axis: u16) -> Option<AbsInfo> {
    let mut info = AbsInfo::default();
    let request = (2u64 << 30)
        | ((std::mem::size_of::<AbsInfo>() as u64) << 16)
        | (0x45 << 8)
        | (0x40 + u64::from(axis));
    // SAFETY: the request number carries the size of the struct it fills.
    (unsafe { libc::ioctl(fd, request as _, &mut info) } >= 0).then_some(info)
}

/// Is `bit` set in a sysfs capability file ("ffff 0 30", highest word first)?
pub fn has_bit(words: &str, bit: usize) -> bool {
    let bits = usize::BITS as usize;
    words
        .split_whitespace()
        .rev()
        .nth(bit / bits)
        .and_then(|word| usize::from_str_radix(word, 16).ok())
        .is_some_and(|word| word >> (bit % bits) & 1 == 1)
}

struct Pad {
    /// `event5`
    node: String,
    file: File,
    ranges: Vec<(u16, Control, AbsInfo)>,
    mapper: Mapper,
    /// Every device file a game may open for this controller.
    files: Vec<PathBuf>,
    /// When to look who has them open; the kernel reports opening and closing.
    check: Option<Instant>,
    in_use: bool,
}

/// Vendor and stick layout of a controller; None for every other input device.
/// Looks only at sysfs: keyboards and mice are never opened.
fn describe(device: &Path) -> Option<Layout> {
    let text = |name: &str| fs::read_to_string(device.join(name)).unwrap_or_default();
    let (keys, axes) = (text("capabilities/key"), text("capabilities/abs"));
    let sticks = [ABS_X, ABS_Y].iter().all(|a| has_bit(&axes, *a as usize));
    if !has_bit(&keys, BTN_SOUTH as usize) || !sticks {
        return None;
    }
    let vendor = u32::from_str_radix(text("id/vendor").trim(), 16).unwrap_or(0);
    Some(Layout::new(vendor, has_bit(&axes, ABS_RX as usize)))
}

fn names(directory: &Path, prefix: &str) -> Vec<String> {
    fs::read_dir(directory)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|entry| entry.file_name().into_string().ok())
        .filter(|name| {
            name.strip_prefix(prefix)
                .is_some_and(|rest| rest.parse::<u32>().is_ok())
        })
        .collect()
}

impl Pad {
    fn open(node: &str) -> io::Result<Option<Self>> {
        let device = Path::new("/sys/class/input").join(node).join("device");
        let Some(layout) = describe(&device) else {
            return Ok(None);
        };
        let input = Path::new("/dev/input");
        let file = open_input(&input.join(node), false)?;
        let ranges = (0..=ABS_HAT0Y)
            .filter_map(|axis| {
                let control = layout.control(axis)?;
                Some((axis, control, abs_info(file.as_raw_fd(), axis)?))
            })
            .collect();
        let mut files = vec![input.join(node)];
        files.extend(names(&device, "js").iter().map(|js| input.join(js)));
        files.extend(
            names(&device.join("device/hidraw"), "hidraw")
                .iter()
                .map(|raw| Path::new("/dev").join(raw)),
        );
        Ok(Some(Self::new(node, file, layout, ranges, files)))
    }

    /// An Xbox controller whose events come from a pipe, for tests in a
    /// disposable session: `--controller --test-input FIFO`. A program that
    /// opens `FIFO.game` plays the part of a game.
    fn fixture(path: &Path) -> io::Result<Self> {
        let layout = Layout::new(0x045e, true);
        let ranges = (0..=ABS_HAT0Y)
            .filter_map(|axis| {
                let control = layout.control(axis)?;
                let (minimum, maximum) = match control {
                    Control::LeftTrigger | Control::RightTrigger => (0, 255),
                    Control::HatX | Control::HatY => (-1, 1),
                    _ => (-32768, 32767),
                };
                let info = AbsInfo {
                    minimum,
                    maximum,
                    ..AbsInfo::default()
                };
                Some((axis, control, info))
            })
            .collect();
        let file = open_input(path, true)?;
        Ok(Self::new(
            "test",
            file,
            layout,
            ranges,
            vec![path.with_extension("game")],
        ))
    }

    fn new(
        node: &str,
        file: File,
        layout: Layout,
        ranges: Vec<(u16, Control, AbsInfo)>,
        files: Vec<PathBuf>,
    ) -> Self {
        Self {
            node: node.to_owned(),
            file,
            ranges,
            mapper: Mapper::new(layout),
            files,
            check: Some(Instant::now()),
            in_use: false,
        }
    }

    /// Look, when it is time, whether another program uses this controller.
    fn update_use(&mut self, now: Instant, out: &mut Vec<Output>) {
        if self.check.is_none_or(|due| now < due) {
            return;
        }
        self.check = None;
        let before = std::mem::replace(&mut self.in_use, opened_elsewhere(&self.files));
        if self.in_use {
            self.mapper.release(out);
        } else if before {
            // What happened during the game is not for the desktop.
            let mut old = [0u8; 4096];
            while self.file.read(&mut old).is_ok_and(|count| count > 0) {}
            self.resync(now);
        }
    }

    /// Take the sticks and triggers as they are now.
    fn resync(&mut self, now: Instant) {
        self.mapper = Mapper::new(self.mapper.layout);
        let fd = self.file.as_raw_fd();
        let mut out = Vec::new();
        for (axis, control, info) in &self.ranges {
            if matches!(control, Control::HatX | Control::HatY) {
                continue;
            }
            if let Some(state) = abs_info(fd, *axis) {
                let value = info.normal(*control, state.value);
                self.mapper.axis(*control, value, now, &mut out);
            }
        }
    }

    /// Handle everything the device has to say. `Err`: it is gone.
    fn read(&mut self, now: Instant, out: &mut Vec<Output>) -> io::Result<()> {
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
                self.event(event.type_, event.code, event.value, now, out);
            }
        }
    }

    fn event(&mut self, kind: u16, code: u16, value: i32, now: Instant, out: &mut Vec<Output>) {
        if self.in_use {
            return;
        }
        match kind {
            EV_KEY if value != 2 => self.mapper.button(code, value != 0, now, out),
            EV_ABS => {
                if let Some((_, control, info)) = self.ranges.iter().find(|(a, ..)| *a == code) {
                    let value = info.normal(*control, value);
                    self.mapper.axis(*control, value, now, out);
                }
            }
            EV_SYN if code == SYN_DROPPED => {
                self.mapper.release(out);
                self.resync(now);
            }
            _ => {}
        }
    }

    fn wait(&self, now: Instant) -> Option<Duration> {
        let check = self.check.map(|due| due.saturating_duration_since(now));
        let moves = if self.in_use {
            None
        } else {
            self.mapper.wait(now)
        };
        check.into_iter().chain(moves).min()
    }
}

pub fn open_input(path: &Path, fixture: bool) -> io::Result<File> {
    fs::OpenOptions::new()
        .read(true)
        // Reading and writing keeps a pipe open while no test writes to it.
        .write(fixture)
        .custom_flags(libc::O_NONBLOCK | libc::O_CLOEXEC | libc::O_NOFOLLOW)
        .open(path)
}

/// Has another process of this user one of `files` open? The compositor is
/// left out: it holds input devices for everybody.
fn opened_elsewhere(files: &[PathBuf]) -> bool {
    let own = std::process::id();
    // SAFETY: no preconditions.
    let user = unsafe { libc::geteuid() };
    let Ok(processes) = fs::read_dir("/proc") else {
        return false;
    };
    processes.flatten().any(|process| {
        let pid = process.file_name().to_str().and_then(|n| n.parse().ok());
        let path = process.path();
        if pid.is_none_or(|pid: u32| pid == own)
            || !process.metadata().is_ok_and(|m| m.uid() == user)
            || fs::read(path.join("comm")).is_ok_and(|name| name == b"labwc\n")
        {
            return false;
        }
        fs::read_dir(path.join("fd"))
            .into_iter()
            .flatten()
            .flatten()
            .any(|fd| fs::read_link(fd.path()).is_ok_and(|to| files.contains(&to)))
    })
}

/// Keycodes are the usual ones, so programs that read raw codes agree.
const KEYMAP: &str = r#"xkb_keymap {
xkb_keycodes "ricebowl" { minimum = 8; maximum = 255;
<ESC> = 9; <TAB> = 23; <RTRN> = 36; <LFSH> = 50; <LALT> = 64;
<UP> = 111; <LEFT> = 113; <RGHT> = 114; <DOWN> = 116; <LWIN> = 133;
<FK17> = 195; <FK18> = 196; };
xkb_types "ricebowl" { include "complete" };
xkb_compatibility "ricebowl" { include "complete" };
xkb_symbols "ricebowl" {
key <ESC> { [ Escape ] }; key <TAB> { [ Tab, ISO_Left_Tab ] }; key <RTRN> { [ Return ] };
key <LFSH> { [ Shift_L ] }; key <LALT> { [ Alt_L ] }; key <LWIN> { [ Super_L ] };
key <UP> { [ Up ] }; key <LEFT> { [ Left ] }; key <RGHT> { [ Right ] }; key <DOWN> { [ Down ] };
key <FK17> { [ XF86Launch8 ] }; key <FK18> { [ XF86Launch9 ] };
modifier_map Shift { <LFSH> }; modifier_map Mod1 { <LALT> }; modifier_map Mod4 { <LWIN> };
}; };
"#;

struct State;

impl Dispatch<wl_registry::WlRegistry, GlobalListContents> for State {
    fn event(
        _: &mut Self,
        _: &wl_registry::WlRegistry,
        _: wl_registry::Event,
        _: &GlobalListContents,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}
delegate_noop!(State: ignore wl_seat::WlSeat);
delegate_noop!(State: ZwlrVirtualPointerManagerV1);
delegate_noop!(State: ZwlrVirtualPointerV1);
delegate_noop!(State: ZwpVirtualKeyboardManagerV1);
delegate_noop!(State: ZwpVirtualKeyboardV1);

/// The virtual pointer and keyboard; they exist only while a controller does.
struct Seat {
    pointer: ZwlrVirtualPointerV1,
    keyboard: ZwpVirtualKeyboardV1,
    start: Instant,
}

impl Drop for Seat {
    fn drop(&mut self) {
        self.pointer.destroy();
        self.keyboard.destroy();
    }
}

struct Globals {
    seat: wl_seat::WlSeat,
    pointers: ZwlrVirtualPointerManagerV1,
    keyboards: ZwpVirtualKeyboardManagerV1,
}

impl Globals {
    fn devices(&self, qh: &QueueHandle<State>) -> io::Result<Seat> {
        let keyboard = self.keyboards.create_virtual_keyboard(&self.seat, qh, ());
        // SAFETY: a fresh descriptor that the File owns from here on.
        let mut file = unsafe {
            let fd = libc::memfd_create(c"ricebowl-keymap".as_ptr(), libc::MFD_CLOEXEC);
            if fd < 0 {
                return Err(io::Error::last_os_error());
            }
            File::from_raw_fd(fd)
        };
        file.write_all(KEYMAP.as_bytes())?;
        file.write_all(&[0])?;
        let format = wl_keyboard::KeymapFormat::XkbV1 as u32;
        keyboard.keymap(format, file.as_fd(), KEYMAP.len() as u32 + 1);
        Ok(Seat {
            pointer: self
                .pointers
                .create_virtual_pointer(Some(&self.seat), qh, ()),
            keyboard,
            start: Instant::now(),
        })
    }
}

impl Seat {
    fn send(&self, output: Output) {
        let time = self.start.elapsed().as_millis() as u32;
        match output {
            Output::Motion(x, y) => self.pointer.motion(time, x, y),
            Output::Scroll(x, y) => {
                self.scroll(time, wl_pointer::Axis::VerticalScroll, Some(y));
                self.scroll(time, wl_pointer::Axis::HorizontalScroll, Some(x));
                return;
            }
            Output::ScrollEnd => {
                self.scroll(time, wl_pointer::Axis::VerticalScroll, None);
                self.scroll(time, wl_pointer::Axis::HorizontalScroll, None);
                return;
            }
            Output::Button(button, pressed) => {
                let state = if pressed {
                    wl_pointer::ButtonState::Pressed
                } else {
                    wl_pointer::ButtonState::Released
                };
                self.pointer.button(time, button, state);
            }
            Output::Tap(key, modifiers) => {
                let holder = match modifiers {
                    SHIFT => Some(42),
                    ALT => Some(56),
                    _ => None,
                };
                // The compositor's window switcher waits for a real Alt release.
                if let Some(holder) = holder {
                    self.keyboard.key(time, holder, 1);
                    self.keyboard.modifiers(modifiers, 0, 0, 0);
                }
                self.keyboard.key(time, key, 1);
                self.keyboard.key(time, key, 0);
                if let Some(holder) = holder {
                    self.keyboard.key(time, holder, 0);
                    self.keyboard.modifiers(0, 0, 0, 0);
                }
                return;
            }
        }
        self.pointer.frame();
    }

    /// One axis per frame, with its source after it: wlroots gives the source
    /// to the axis named last, and two sources in one frame abort it.
    fn scroll(&self, time: u32, axis: wl_pointer::Axis, amount: Option<f64>) {
        match amount {
            Some(0.0) => return,
            Some(amount) => self.pointer.axis(time, axis, amount),
            None => self.pointer.axis_stop(time, axis),
        }
        self.pointer.axis_source(wl_pointer::AxisSource::Continuous);
        self.pointer.frame();
    }
}

fn config_directory() -> Option<PathBuf> {
    let root = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    Some(root.join("ricebowl"))
}

/// What the settings page left switched on; both are on until then.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Wanted {
    controller: bool,
    gestures: bool,
}

impl Wanted {
    fn load(directory: Option<&Path>) -> Self {
        let data = directory
            .and_then(|d| fs::read(d.join(PREFERENCE)).ok())
            .and_then(|text| serde_json::from_slice::<serde_json::Value>(&text).ok());
        let on = |name: &str| {
            data.as_ref()
                .and_then(|data| data.get(name)?.as_bool())
                .unwrap_or(true)
        };
        Self {
            controller: on("enabled"),
            gestures: on("gestures"),
        }
    }

    fn nothing(self) -> bool {
        !self.controller && !self.gestures
    }
}

struct Watch(OwnedFd);

impl Watch {
    fn new(config: Option<&Path>) -> io::Result<Self> {
        // SAFETY: a fresh descriptor that we own.
        let watch = unsafe {
            let fd = libc::inotify_init1(libc::IN_NONBLOCK | libc::IN_CLOEXEC);
            if fd < 0 {
                return Err(io::Error::last_os_error());
            }
            Self(OwnedFd::from_raw_fd(fd))
        };
        // The rights to a new device arrive after the device itself.
        watch.add(
            Path::new("/dev/input"),
            libc::IN_CREATE | libc::IN_ATTRIB | libc::IN_DELETE,
        )?;
        if let Some(config) = config {
            let _ = fs::DirBuilder::new()
                .recursive(true)
                .mode(0o700)
                .create(config);
            let _ = watch.add(config, libc::IN_MOVED_TO | libc::IN_CLOSE_WRITE);
        }
        Ok(watch)
    }

    fn add(&self, path: &Path, mask: u32) -> io::Result<()> {
        use std::os::unix::ffi::OsStrExt;
        let path = CString::new(path.as_os_str().as_bytes())?;
        // SAFETY: a valid descriptor and a terminated path.
        if unsafe { libc::inotify_add_watch(self.0.as_raw_fd(), path.as_ptr(), mask) } < 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(())
    }

    /// Hear when a program opens or closes this controller.
    fn uses(&self, pad: &Pad) {
        for file in &pad.files {
            let _ = self.add(file, libc::IN_OPEN | libc::IN_CLOSE);
        }
    }

    fn drain(&self) {
        let mut buffer = [0u8; 4096];
        // SAFETY: reads at most the length of the buffer; ends with EAGAIN.
        while unsafe { libc::read(self.0.as_raw_fd(), buffer.as_mut_ptr().cast(), buffer.len()) }
            > 0
        {}
    }
}

/// Every input device this process reads.
#[derive(Default)]
struct Devices {
    pads: Vec<Pad>,
    touchpads: Vec<Touchpad>,
    denied: Vec<String>,
}

impl Devices {
    fn rescan(&mut self, wanted: Wanted, watch: &Watch) {
        let nodes = names(Path::new("/dev/input"), "event");
        self.denied.retain(|node| nodes.contains(node));
        for node in nodes {
            if self.pads.iter().any(|pad| pad.node == node)
                || self.touchpads.iter().any(|pad| pad.node == node)
            {
                continue;
            }
            match self.open(&node, wanted, watch) {
                Ok(()) => self.denied.retain(|other| *other != node),
                Err(error) if !self.denied.contains(&node) => {
                    eprintln!("RicePlate: input device {node} cannot be read: {error}");
                    self.denied.push(node);
                }
                Err(_) => {}
            }
        }
    }

    fn open(&mut self, node: &str, wanted: Wanted, watch: &Watch) -> io::Result<()> {
        if wanted.controller {
            if let Some(pad) = Pad::open(node)? {
                eprintln!("RicePlate: controller {node} connected");
                watch.uses(&pad);
                self.pads.push(pad);
                return Ok(());
            }
        }
        if wanted.gestures {
            if let Some(pad) = Touchpad::open(node)? {
                eprintln!("RicePlate: touchpad {node} found");
                self.touchpads.push(pad);
            }
        }
        Ok(())
    }
}

/// One controller process per session; the lock ends with the process.
fn lock() -> io::Result<Option<File>> {
    let Some(runtime) = std::env::var_os("XDG_RUNTIME_DIR") else {
        return Err(io::Error::other("XDG_RUNTIME_DIR is not set"));
    };
    let display = std::env::var("WAYLAND_DISPLAY").unwrap_or_default();
    let name = format!("riceplate-controller-{}.lock", display.replace('/', "_"));
    let file = fs::OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(false)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW)
        .open(Path::new(&runtime).join(name))?;
    // SAFETY: a valid descriptor.
    let free = unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } == 0;
    Ok(free.then_some(file))
}

pub fn run(args: &[String]) -> Result<(), String> {
    let fixture = match args {
        [] => None,
        [flag] if flag == "--check" => return Ok(()),
        [flag, path] if flag == "--test-input" || flag == "--test-touchpad" => {
            Some((flag == "--test-touchpad", PathBuf::from(path)))
        }
        _ => return Err("Usage: riceplate-native --controller".into()),
    };
    let config = config_directory();
    let mut wanted = Wanted::load(config.as_deref());
    if wanted.nothing() {
        return Ok(());
    }
    let Some(_lock) = lock().map_err(|e| format!("controller lock: {e}"))? else {
        return Ok(());
    };
    let watch = Watch::new(config.as_deref()).map_err(|e| format!("controller watch: {e}"))?;
    let conn = Connection::connect_to_env().map_err(|e| format!("Wayland connect failed: {e}"))?;
    let (list, mut queue): (_, EventQueue<State>) =
        registry_queue_init(&conn).map_err(|e| format!("Wayland registry init failed: {e}"))?;
    let qh = queue.handle();
    let missing = |e| format!("the compositor accepts no virtual input: {e}");
    let globals = Globals {
        seat: list.bind(&qh, 1..=7, ()).map_err(missing)?,
        pointers: list.bind(&qh, 1..=2, ()).map_err(missing)?,
        keyboards: list.bind(&qh, 1..=1, ()).map_err(missing)?,
    };
    let mut devices = Devices::default();
    match &fixture {
        Some((true, path)) => devices
            .touchpads
            .push(Touchpad::fixture(path).map_err(|e| format!("test input: {e}"))?),
        Some((false, path)) => {
            let pad = Pad::fixture(path).map_err(|e| format!("test input: {e}"))?;
            watch.uses(&pad);
            devices.pads.push(pad);
        }
        None => devices.rescan(wanted, &watch),
    }
    let mut seat: Option<Seat> = None;
    let mut last = Instant::now();
    let mut resting = true;
    loop {
        let Devices {
            pads, touchpads, ..
        } = &mut devices;
        if pads.is_empty() {
            seat = None;
        } else if seat.is_none() {
            seat = Some(globals.devices(&qh).map_err(|e| format!("keymap: {e}"))?);
        }
        // The compositor is gone: the session is over.
        if queue.dispatch_pending(&mut State).is_err() || conn.flush().is_err() {
            return Ok(());
        }
        let Some(guard) = conn.prepare_read() else {
            continue;
        };
        let now = Instant::now();
        let wait = pads.iter().filter_map(|pad| pad.wait(now)).min();
        let timeout = wait.map_or(-1, |w| w.as_micros().div_ceil(1000) as libc::c_int);
        let poll = |fd: RawFd| libc::pollfd {
            fd,
            events: libc::POLLIN,
            revents: 0,
        };
        let mut fds = vec![
            poll(guard.connection_fd().as_raw_fd()),
            poll(watch.0.as_raw_fd()),
        ];
        // A game's controller is not even read; its removal is still reported.
        fds.extend(pads.iter().map(|pad| libc::pollfd {
            events: if pad.in_use { 0 } else { libc::POLLIN },
            ..poll(pad.file.as_raw_fd())
        }));
        fds.extend(touchpads.iter().map(|pad| poll(pad.file.as_raw_fd())));
        // SAFETY: the array and its length belong together.
        if unsafe { libc::poll(fds.as_mut_ptr(), fds.len() as libc::nfds_t, timeout) } < 0
            && io::Error::last_os_error().kind() != io::ErrorKind::Interrupted
        {
            return Err(format!("poll: {}", io::Error::last_os_error()));
        }
        if fds[0].revents != 0 {
            match guard.read() {
                Ok(_) => {}
                Err(wayland_client::backend::WaylandError::Io(e))
                    if e.kind() == io::ErrorKind::WouldBlock => {}
                Err(_) => return Ok(()),
            }
        } else {
            drop(guard);
        }
        let now = Instant::now();
        let mut out = Vec::new();
        // The way a stick moved the pointer counts from the first movement.
        let passed = if resting {
            TICK
        } else {
            now.duration_since(last).min(TICK * 4)
        };
        last = now;
        let mut index = 0;
        pads.retain_mut(|pad| {
            let ready = fds[2 + index].revents != 0;
            index += 1;
            pad.update_use(now, &mut out);
            if ready && pad.read(now, &mut out).is_err() {
                eprintln!("RicePlate: controller {} disconnected", pad.node);
                pad.mapper.release(&mut out);
                return false;
            }
            if !pad.in_use {
                pad.mapper.tick(passed, now, &mut out);
            }
            true
        });
        let mut swipes = Vec::new();
        touchpads.retain_mut(|pad| {
            let ready = fds[2 + index].revents != 0;
            index += 1;
            let gone = ready && pad.read(now, &mut swipes).is_err();
            if gone {
                eprintln!("RicePlate: touchpad {} disconnected", pad.node);
            }
            !gone
        });
        for swipe in swipes {
            let result = match swipe {
                Swipe::Up => luna_desktop_ipc::send(Request::SwipeUp),
                Swipe::Down => luna_desktop_ipc::send(Request::SwipeDown),
                Swipe::Left | Swipe::Right => {
                    // The picture follows the fingers: to the left comes the right one.
                    let key = match swipe {
                        Swipe::Left => KEY_DESKTOP_RIGHT,
                        _ => KEY_DESKTOP_LEFT,
                    };
                    match &seat {
                        Some(seat) => {
                            seat.send(Output::Tap(key, 0));
                            Ok(())
                        }
                        // A keyboard only for this moment, so programs do not
                        // see one that is never used.
                        None => globals
                            .devices(&qh)
                            .map(|seat| seat.send(Output::Tap(key, 0))),
                    }
                }
            };
            if let Err(error) = result {
                eprintln!("RicePlate: swipe not delivered: {error}");
            }
        }
        resting = !pads.iter().any(|pad| !pad.in_use && pad.mapper.moving());
        if let Some(seat) = &seat {
            out.into_iter().for_each(|output| seat.send(output));
        }
        if fds[1].revents != 0 {
            watch.drain();
            wanted = Wanted::load(config.as_deref());
            if !wanted.controller {
                if let Some(seat) = &seat {
                    let mut out = Vec::new();
                    pads.iter_mut().for_each(|p| p.mapper.release(&mut out));
                    out.into_iter().for_each(|output| seat.send(output));
                }
                pads.clear();
            }
            if !wanted.gestures {
                touchpads.clear();
            }
            if wanted.nothing() {
                drop(seat);
                let _ = conn.flush();
                return Ok(());
            }
            if fixture.is_none() {
                devices.rescan(wanted, &watch);
            }
            // Perhaps a game opened or closed a controller.
            devices
                .pads
                .iter_mut()
                .for_each(|p| p.check = Some(now + SETTLE));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const XBOX: u32 = 0x045e;
    const SONY: u32 = 0x054c;

    fn mapper(vendor: u32) -> Mapper {
        Mapper::new(Layout::new(vendor, true))
    }

    fn press(mapper: &mut Mapper, code: u16) -> Vec<Output> {
        let mut out = Vec::new();
        mapper.button(code, true, Instant::now(), &mut out);
        out
    }

    #[test]
    fn face_buttons_mean_the_same_place_on_every_brand() {
        // Left button: right click. Top button: Enter.
        assert_eq!(
            press(&mut mapper(XBOX), 0x133),
            [Output::Button(BTN_RIGHT, true)]
        );
        assert_eq!(press(&mut mapper(XBOX), 0x134), [Output::Tap(KEY_ENTER, 0)]);
        assert_eq!(
            press(&mut mapper(SONY), 0x134),
            [Output::Button(BTN_RIGHT, true)]
        );
        assert_eq!(press(&mut mapper(SONY), 0x133), [Output::Tap(KEY_ENTER, 0)]);
        assert_eq!(press(&mut mapper(SONY), 0x131), [Output::Tap(KEY_ESC, 0)]);
    }

    #[test]
    fn a_held_button_drags_and_is_let_go_once() {
        let mut pad = mapper(XBOX);
        assert_eq!(press(&mut pad, BTN_SOUTH), [Output::Button(BTN_LEFT, true)]);
        assert_eq!(press(&mut pad, BTN_SOUTH), []);
        let mut out = Vec::new();
        pad.release(&mut out);
        pad.button(BTN_SOUTH, false, Instant::now(), &mut out);
        assert_eq!(out, [Output::Button(BTN_LEFT, false)]);
    }

    #[test]
    fn sticks_rest_in_the_dead_zone_and_grow_outside() {
        let now = Instant::now();
        let mut pad = mapper(XBOX);
        let mut out = Vec::new();
        pad.axis(Control::LeftX, 0.15, now, &mut out);
        assert_eq!(pad.wait(now), None);
        pad.axis(Control::LeftX, 1.0, now, &mut out);
        assert_eq!(pad.wait(now), Some(TICK));
        pad.tick(Duration::from_millis(100), now, &mut out);
        assert_eq!(out, [Output::Motion(130.0, 0.0)]);
        out.clear();
        pad.axis(Control::LeftTrigger, 1.0, now, &mut out);
        pad.tick(Duration::from_millis(100), now, &mut out);
        let [Output::Motion(slow, _)] = out[..] else {
            panic!("{out:?}")
        };
        assert!((slow - 26.0).abs() < 0.01);
        let (x, y) = curve((1.0, 1.0));
        assert!(x.hypot(y) <= 1.0 + 1e-9);
    }

    #[test]
    fn scrolling_ends_when_the_stick_returns() {
        let now = Instant::now();
        let mut pad = mapper(XBOX);
        let mut out = Vec::new();
        pad.axis(Control::RightY, 1.0, now, &mut out);
        pad.tick(TICK, now, &mut out);
        assert!(matches!(out[..], [Output::Scroll(_, y)] if y > 0.0));
        out.clear();
        pad.axis(Control::RightY, 0.0, now, &mut out);
        assert_eq!(pad.wait(now), Some(TICK));
        pad.tick(TICK, now, &mut out);
        assert_eq!(out, [Output::ScrollEnd]);
        assert_eq!(pad.wait(now), None);
    }

    #[test]
    fn directions_repeat_until_released() {
        let now = Instant::now();
        let mut pad = mapper(XBOX);
        let mut out = Vec::new();
        pad.axis(Control::HatY, 1.0, now, &mut out);
        pad.tick(TICK, now + TICK, &mut out);
        assert_eq!(out, [Output::Tap(KEY_DOWN, 0)]);
        pad.tick(TICK, now + REPEAT_DELAY, &mut out);
        assert_eq!(out.len(), 2);
        pad.axis(Control::HatY, 0.0, now, &mut out);
        assert_eq!((out.len(), pad.wait(now)), (2, None));
        assert_eq!(press(&mut pad, 0x222), [Output::Tap(KEY_LEFT, 0)]);
    }

    #[test]
    fn older_pads_have_the_right_stick_on_z() {
        let old = Layout::new(XBOX, false);
        assert_eq!(old.control(ABS_Z), Some(Control::RightX));
        assert_eq!(old.control(ABS_BRAKE), Some(Control::LeftTrigger));
        let new = Layout::new(XBOX, true);
        assert_eq!(new.control(ABS_Z), Some(Control::LeftTrigger));
        assert_eq!(new.control(ABS_GAS), None);
    }

    #[test]
    fn capability_files_name_the_controllers() {
        // An Xbox 360 pad as the xpad driver lists it.
        assert!(has_bit("7cdb000000000000 0 0 0 0", BTN_SOUTH as usize));
        // A keyboard and a mouse.
        assert!(!has_bit(
            "402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe",
            304
        ));
        assert!(!has_bit("70000 0 0 0 0", BTN_SOUTH as usize));
        assert!(has_bit("3003f", ABS_RX as usize));
        assert!(!has_bit("", 0));
    }

    #[test]
    fn centred_and_full_values_are_normalised() {
        let stick = AbsInfo {
            minimum: 0,
            maximum: 255,
            ..AbsInfo::default()
        };
        assert!(stick.normal(Control::LeftX, 128).abs() < 0.01);
        assert_eq!(stick.normal(Control::LeftX, 255), 1.0);
        assert_eq!(stick.normal(Control::LeftTrigger, 0), 0.0);
        assert_eq!(AbsInfo::default().normal(Control::LeftX, 5), 0.0);
    }

    #[test]
    fn a_program_with_the_device_open_is_noticed() {
        let path = std::env::temp_dir().join(format!("ricebowl-pad-{}", std::process::id()));
        fs::write(&path, b"").unwrap();
        let files = [path.clone()];
        let own = File::open(&path).unwrap();
        assert!(!opened_elsewhere(&files));
        let mut game = std::process::Command::new("sleep")
            .arg("30")
            .stdin(own)
            .spawn()
            .unwrap();
        let noticed = opened_elsewhere(&files);
        let _ = game.kill();
        let _ = game.wait();
        assert!(noticed);
        assert!(!opened_elsewhere(&files));
        fs::remove_file(&path).unwrap();
    }

    #[test]
    fn both_settings_are_on_until_switched_off() {
        let directory = std::env::temp_dir().join(format!("ricebowl-ctl-{}", std::process::id()));
        fs::create_dir_all(&directory).unwrap();
        let wanted = |text: &str| {
            fs::write(directory.join(PREFERENCE), text).unwrap();
            let wanted = Wanted::load(Some(&directory));
            (wanted.controller, wanted.gestures)
        };
        assert!(!Wanted::load(Some(&directory)).nothing() && !Wanted::load(None).nothing());
        assert_eq!(wanted(r#"{"enabled": false, "version": 1}"#), (false, true));
        assert_eq!(
            wanted(r#"{"enabled": true, "gestures": false}"#),
            (true, false)
        );
        assert_eq!(wanted("broken"), (true, true));
        assert_eq!(
            wanted(r#"{"enabled": false, "gestures": false}"#),
            (false, false)
        );
        assert!(Wanted::load(Some(&directory)).nothing());
        fs::remove_dir_all(&directory).unwrap();
    }
}
