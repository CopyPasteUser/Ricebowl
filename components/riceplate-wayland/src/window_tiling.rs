//! Tiling the focused window from the menu bar.
//!
//! labwc offers no request for "snap this window to a half": only its own key
//! bindings do that. The menu row therefore presses the very chord it shows
//! (Super+Alt+Left / Right, bound to `SnapToEdge`) on a short-lived virtual
//! keyboard. Without the protocol the rows stay disabled.

use std::{
    ffi::CString,
    fs::File,
    io::{self, Write},
    os::fd::{AsFd, FromRawFd},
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

/// Real modifier bits of any XKB keymap: Mod1 (Alt) and Mod4 (Super).
const SUPER_ALT: u32 = (1 << 3) | (1 << 6);
/// evdev codes of the arrow keys; XKB counts eight higher.
const KEY_LEFT: u32 = 105;
const KEY_RIGHT: u32 = 106;

const KEYMAP: &str = r#"xkb_keymap {
xkb_keycodes "riceplate" { minimum = 8; maximum = 255; <LEFT> = 113; <RGHT> = 114; };
xkb_types "riceplate" { include "complete" };
xkb_compatibility "riceplate" { include "complete" };
xkb_symbols "riceplate" { key <LEFT> { [ Left ] }; key <RGHT> { [ Right ] }; };
};
"#;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side {
    Left,
    Right,
}

impl Side {
    fn key(self) -> u32 {
        match self {
            Side::Left => KEY_LEFT,
            Side::Right => KEY_RIGHT,
        }
    }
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
    file.write_all(KEYMAP.as_bytes())?;
    file.write_all(&[0])?;
    Ok((file, KEYMAP.len() as u32 + 1))
}

/// Press and release the tiling chord for the window that has the focus.
pub fn press_chord(
    manager: &ZwpVirtualKeyboardManagerV1,
    seat: &WlSeat,
    side: Side,
    qh: &QueueHandle<RicePlate>,
) -> io::Result<()> {
    let (file, size) = keymap_file()?;
    let keyboard = manager.create_virtual_keyboard(seat, qh, ());
    keyboard.keymap(KeymapFormat::XkbV1.into(), file.as_fd(), size);
    keyboard.modifiers(SUPER_ALT, 0, 0, 0);
    // Only the binding looks at the event, never its time stamp.
    keyboard.key(0, side.key(), KeyState::Pressed.into());
    keyboard.key(0, side.key(), KeyState::Released.into());
    keyboard.modifiers(0, 0, 0, 0);
    keyboard.destroy();
    Ok(())
}

delegate_noop!(RicePlate: ignore ZwpVirtualKeyboardManagerV1);
delegate_noop!(RicePlate: ignore ZwpVirtualKeyboardV1);

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Seek};

    #[test]
    fn the_keymap_file_is_complete_and_terminated() {
        let (mut file, size) = keymap_file().unwrap();
        let mut text = Vec::new();
        file.rewind().unwrap();
        file.read_to_end(&mut text).unwrap();
        assert_eq!(text.len(), size as usize);
        assert_eq!(text.pop(), Some(0));
        assert_eq!(text, KEYMAP.as_bytes());
    }

    #[test]
    fn both_arrow_keys_are_in_the_keymap() {
        for (side, name) in [(Side::Left, "<LEFT>"), (Side::Right, "<RGHT>")] {
            let code = side.key() + 8;
            assert!(KEYMAP.contains(&format!("{name} = {code};")));
        }
    }
}
