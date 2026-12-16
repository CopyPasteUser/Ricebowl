//! Live reload trigger for the XP Luna private settings (P1-4).
//!
//! The Control Panel replaces `luna-panel.json` / `luna-taskbar.json` with an
//! atomic rename. One inotify descriptor on the owner-private `ricebowl`
//! config directory tells RicePlate that one of those two names changed; the
//! files are then re-read through the existing validated loaders. The
//! descriptor is read only when calloop reports it readable: no timer, thread
//! or polling.
use std::{
    env,
    ffi::CString,
    io, mem,
    os::{
        fd::{AsRawFd, FromRawFd, OwnedFd},
        unix::ffi::OsStrExt,
    },
    path::{Path, PathBuf},
};

const WATCHED: [&[u8]; 12] = [
    b"touch.json",
    b"luna-panel.json",
    b"luna-taskbar.json",
    b"keyboard-layout.json",
    b"meridian-appearance.json",
    b"meridian-desktop-icons.json",
    b"meridian-dock.json",
    b"meridian-dock-prefs.json",
    b"meridian-hot-corners.json",
    b"ricebowl-removable-drives.json",
    b"wallpaper-tint.json",
    b"win10_prefs.json",
];

/// The same directory the loaders read, or `None` for a relative root.
pub fn directory() -> Option<PathBuf> {
    let root = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    root.is_absolute().then(|| root.join("ricebowl"))
}

pub struct Watch {
    fd: OwnedFd,
}

impl Watch {
    /// `Err` when the directory does not exist yet; the caller may retry later.
    pub fn new(directory: &Path) -> io::Result<Self> {
        let raw = unsafe { libc::inotify_init1(libc::IN_NONBLOCK | libc::IN_CLOEXEC) };
        if raw < 0 {
            return Err(io::Error::last_os_error());
        }
        // SAFETY: inotify_init1 returned a fresh descriptor that we own.
        let fd = unsafe { OwnedFd::from_raw_fd(raw) };
        let path = CString::new(directory.as_os_str().as_bytes())
            .map_err(|_| io::Error::from(io::ErrorKind::InvalidInput))?;
        let mask = libc::IN_MOVED_TO
            | libc::IN_CLOSE_WRITE
            | libc::IN_CREATE
            | libc::IN_DELETE
            | libc::IN_ONLYDIR
            | libc::IN_DONT_FOLLOW;
        if unsafe { libc::inotify_add_watch(fd.as_raw_fd(), path.as_ptr(), mask) } < 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(Self { fd })
    }

    /// Also watch a second directory (the session-private config dir that holds
    /// `keyboard-layout.json`) on the same descriptor. Best effort: `false`
    /// when it cannot be watched, which only means no live indicator update.
    pub fn add_directory(&self, directory: &Path) -> bool {
        let Ok(path) = CString::new(directory.as_os_str().as_bytes()) else {
            return false;
        };
        let mask = libc::IN_MOVED_TO
            | libc::IN_CLOSE_WRITE
            | libc::IN_CREATE
            | libc::IN_ONLYDIR
            | libc::IN_DONT_FOLLOW;
        unsafe { libc::inotify_add_watch(self.fd.as_raw_fd(), path.as_ptr(), mask) >= 0 }
    }

    /// An independent descriptor for the event loop to wait on.
    pub fn duplicate_fd(&self) -> io::Result<OwnedFd> {
        self.fd.try_clone()
    }

    /// Consume every queued event; `true` when a watched file changed.
    pub fn drain(&mut self) -> bool {
        let mut changed = false;
        let mut buffer = [0u8; 4096];
        loop {
            let read = unsafe {
                libc::read(
                    self.fd.as_raw_fd(),
                    buffer.as_mut_ptr().cast(),
                    buffer.len(),
                )
            };
            if read <= 0 {
                break;
            }
            changed |= scan(&buffer[..read as usize]);
        }
        changed
    }
}

/// Whether a block of raw inotify records names one of the watched files. A
/// queue overflow also counts: a missed event must not leave stale settings.
fn scan(bytes: &[u8]) -> bool {
    let header = mem::size_of::<libc::inotify_event>();
    let mut offset = 0;
    while bytes.len() - offset >= header {
        // SAFETY: the bounds check above guarantees a whole header; read
        // unaligned because the byte buffer has no alignment guarantee.
        let event: libc::inotify_event =
            unsafe { std::ptr::read_unaligned(bytes[offset..].as_ptr().cast()) };
        let name_start = offset + header;
        let name_end = name_start
            .saturating_add(event.len as usize)
            .min(bytes.len());
        if event.mask & libc::IN_Q_OVERFLOW != 0 {
            return true;
        }
        let raw = &bytes[name_start..name_end];
        let name = raw.split(|&b| b == 0).next().unwrap_or(&[]);
        if WATCHED.contains(&name) {
            return true;
        }
        offset = name_end;
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, os::unix::fs::DirBuilderExt, time::Duration};

    fn temp() -> PathBuf {
        let dir = env::temp_dir().join(format!(
            "ricebowl-live-prefs-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        fs::DirBuilder::new().mode(0o700).create(&dir).unwrap();
        dir
    }

    #[test]
    fn atomic_replace_of_a_watched_file_is_reported_and_others_are_not() {
        let dir = temp();
        let mut watch = Watch::new(&dir).unwrap();
        fs::write(dir.join("other.json"), b"{}").unwrap();
        assert!(
            !watch.drain(),
            "an unrelated file must not trigger a reload"
        );
        fs::write(dir.join(".tmp-x"), b"{}").unwrap();
        fs::rename(dir.join(".tmp-x"), dir.join("luna-panel.json")).unwrap();
        std::thread::sleep(Duration::from_millis(20));
        assert!(watch.drain());
        assert!(!watch.drain(), "events are consumed once");
        fs::write(dir.join("luna-taskbar.json"), b"{}").unwrap();
        assert!(watch.drain());
        // Settings replaces this one through a `.tmp` rename as well.
        fs::write(dir.join("win10_prefs.tmp"), b"{}").unwrap();
        assert!(!watch.drain());
        fs::rename(dir.join("win10_prefs.tmp"), dir.join("win10_prefs.json")).unwrap();
        assert!(watch.drain(), "Win10 settings must apply live");
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn session_keyboard_state_in_a_second_directory_is_reported() {
        let (config, session) = (temp(), temp());
        let mut watch = Watch::new(&config).unwrap();
        assert!(watch.add_directory(&session));
        assert!(!watch.add_directory(&session.join("absent")));
        fs::write(session.join(".tmp-k"), b"{}").unwrap();
        fs::rename(session.join(".tmp-k"), session.join("keyboard-layout.json")).unwrap();
        std::thread::sleep(Duration::from_millis(20));
        assert!(watch.drain());
        fs::write(session.join("environment"), b"X=1").unwrap();
        assert!(!watch.drain(), "labwc's environment file is not a trigger");
        fs::remove_dir_all(&config).unwrap();
        fs::remove_dir_all(&session).unwrap();
    }

    #[test]
    fn missing_directory_is_an_error_not_a_created_directory() {
        let dir = temp().join("absent");
        assert!(Watch::new(&dir).is_err());
        assert!(!dir.exists());
        fs::remove_dir_all(dir.parent().unwrap()).unwrap();
    }
}
