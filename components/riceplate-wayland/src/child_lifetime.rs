//! Resident helper children (`gdbus monitor`, `pactl subscribe`,
//! `busctl monitor`, `monitor-sensor`) must not outlive RicePlate.
//!
//! The watchers already kill their child on `Drop`, but `Drop` never runs when
//! RicePlate is ended by a signal (session logout, crash, SIGKILL). The
//! monitors then block forever on a quiet bus: 27 orphans had piled up over
//! several logins. `PR_SET_PDEATHSIG` makes the kernel send SIGTERM to the
//! child when its parent thread exits, whatever the reason.
//!
//! Linux ties the death signal to the *thread* that forked the child, so only
//! use this for children spawned from a thread that lives as long as the child
//! should (RicePlate spawns its watchers from the main event-loop thread).
//! Never use it for applications the user launches: those must survive a
//! shell restart.

use std::{io, os::unix::process::CommandExt, process::Command};

/// Configure `command` so its child receives SIGTERM when RicePlate dies.
pub fn die_with_parent(command: &mut Command) -> &mut Command {
    let parent = std::process::id() as libc::pid_t;
    // SAFETY: the closure runs between fork and exec and only calls the
    // async-signal-safe `prctl` and `getppid`; it allocates nothing.
    unsafe {
        command.pre_exec(move || {
            if libc::prctl(
                libc::PR_SET_PDEATHSIG,
                libc::SIGTERM as libc::c_ulong,
                0,
                0,
                0,
            ) != 0
            {
                return Err(io::Error::last_os_error());
            }
            // RicePlate may already have died between fork and prctl.
            if libc::getppid() != parent {
                return Err(io::Error::from_raw_os_error(libc::ESRCH));
            }
            Ok(())
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{
        process::Stdio,
        thread,
        time::{Duration, Instant},
    };

    fn alive(pid: u32) -> bool {
        // A reaped or zombie child counts as gone.
        std::fs::read_to_string(format!("/proc/{pid}/stat"))
            .map(|stat| {
                let state = stat
                    .rsplit(") ")
                    .next()
                    .and_then(|rest| rest.chars().next());
                !matches!(state, Some('Z' | 'X'))
            })
            .unwrap_or(false)
    }

    fn spawn_from_short_lived_thread(bound: bool) -> std::process::Child {
        thread::spawn(move || {
            let mut command = Command::new("sleep");
            command.arg("30").stdin(Stdio::null()).stdout(Stdio::null());
            if bound {
                die_with_parent(&mut command);
            }
            command.spawn().expect("coreutils sleep")
        })
        .join()
        .expect("spawning thread")
    }

    #[test]
    fn child_is_terminated_when_its_parent_thread_dies() {
        // The spawning thread has exited when `join` returns: for the kernel
        // that is the parent's death, exactly as when RicePlate is killed.
        let mut child = spawn_from_short_lived_thread(true);
        let deadline = Instant::now() + Duration::from_secs(3);
        let status = loop {
            if let Some(status) = child.try_wait().expect("wait") {
                break Some(status);
            }
            if Instant::now() > deadline {
                break None;
            }
            thread::sleep(Duration::from_millis(20));
        };
        let Some(status) = status else {
            let _ = child.kill();
            let _ = child.wait();
            panic!("bound child outlived its parent thread");
        };
        use std::os::unix::process::ExitStatusExt;
        assert_eq!(status.signal(), Some(libc::SIGTERM));
        assert!(!alive(child.id()));
    }

    #[test]
    fn unbound_child_outlives_its_parent_thread() {
        // Control: without the death signal the monitor would be orphaned.
        let mut child = spawn_from_short_lived_thread(false);
        thread::sleep(Duration::from_millis(300));
        let still_running = matches!(child.try_wait(), Ok(None));
        let _ = child.kill();
        let _ = child.wait();
        assert!(still_running);
    }
}
