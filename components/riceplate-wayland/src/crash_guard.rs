//! A tiny parent that outlives the one process it watches.
//!
//! The session supervisor and the screen lock are the two processes nobody
//! else brings back: without the first the login ends with every open window,
//! without the second the session stays locked behind a black screen that has
//! no password field. Both therefore fork once at their very start. The parent
//! does nothing but sleep in `waitpid`/`sigwaitinfo`, so there is nothing in it
//! that could crash, and it can start the same work again without a new exec,
//! even while the installed binary is being replaced by an update.

use std::{
    fs::File,
    io::{self, Read, Write},
    os::{
        fd::{AsRawFd, FromRawFd, IntoRawFd, OwnedFd, RawFd},
        unix::process::CommandExt,
    },
    panic::{catch_unwind, AssertUnwindSafe},
    process::Command,
    thread,
    time::{Duration, Instant},
};

/// What Rust exits with after a panic.
const PANIC_CODE: i32 = 101;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum End {
    Code(i32),
    Signal(i32),
}

impl End {
    fn from_status(status: libc::c_int) -> Self {
        if libc::WIFSIGNALED(status) {
            Self::Signal(libc::WTERMSIG(status))
        } else {
            Self::Code(libc::WEXITSTATUS(status))
        }
    }

    /// A crash, as opposed to any exit the process chose itself.
    pub(crate) fn crashed(self) -> bool {
        matches!(self, Self::Signal(_) | Self::Code(PANIC_CODE))
    }
}

/// Run `work` in a forked child that exits with its result.
///
/// Only call this while the process still has a single thread: a forked child
/// keeps the calling thread alone, and a lock another one held stays locked.
pub(crate) fn fork_child(work: impl FnOnce() -> i32) -> io::Result<libc::pid_t> {
    let _ = io::stdout().flush();
    // SAFETY: single-threaded by contract, so the child may use everything.
    match unsafe { libc::fork() } {
        -1 => Err(io::Error::last_os_error()),
        0 => {
            let code = catch_unwind(AssertUnwindSafe(work)).unwrap_or(PANIC_CODE);
            std::process::exit(code)
        }
        pid => Ok(pid),
    }
}

/// Wait for one child; `None` while it still runs (only with `WNOHANG`).
fn reap(pid: libc::pid_t, options: libc::c_int) -> Option<End> {
    let mut status = 0;
    loop {
        // SAFETY: waits for our own child and writes to a local integer.
        match unsafe { libc::waitpid(pid, &mut status, options) } {
            0 => return None,
            -1 if io::Error::last_os_error().kind() == io::ErrorKind::Interrupted => {}
            -1 => return Some(End::Code(1)),
            _ => return Some(End::from_status(status)),
        }
    }
}

/// Wait for `pid` and hand SIGTERM/SIGINT on to it. The caller has blocked
/// both and SIGCHLD, so none can be lost between two calls.
pub(crate) fn wait_forwarding(pid: libc::pid_t, signals: &libc::sigset_t) -> End {
    loop {
        if let Some(end) = reap(pid, libc::WNOHANG) {
            return end;
        }
        // SAFETY: a valid signal set; the details of the signal are not needed.
        let signal = unsafe { libc::sigwaitinfo(signals, std::ptr::null_mut()) };
        if signal == libc::SIGTERM || signal == libc::SIGINT {
            // SAFETY: `pid` is our own child and not reaped yet.
            unsafe { libc::kill(pid, signal) };
        }
    }
}

const RELAUNCH_WINDOW: Duration = Duration::from_secs(60);
const RELAUNCH_PAUSE: Duration = Duration::from_millis(250);
/// After this many crashes in the window the other locker takes over.
const NATIVE_RELAUNCHES: usize = 2;
const MAX_RELAUNCHES: usize = 5;

#[derive(Debug, PartialEq, Eq)]
enum Next {
    Relaunch,
    Fallback,
    GiveUp,
}

/// Decide what follows a crash and remember it.
fn after_crash(crashes: &mut Vec<Instant>, now: Instant) -> Next {
    crashes.retain(|then| now.duration_since(*then) < RELAUNCH_WINDOW);
    let next = match crashes.len() {
        n if n >= MAX_RELAUNCHES => Next::GiveUp,
        n if n >= NATIVE_RELAUNCHES => Next::Fallback,
        _ => Next::Relaunch,
    };
    crashes.push(now);
    next
}

struct LockPlan {
    args: Vec<String>,
    ready_fd: Option<RawFd>,
    fallback: Vec<String>,
}

/// Take what belongs to the guard out of the lock's own arguments:
/// `--ready-fd N`, and after `--` the command that locks instead of us.
fn split_args(args: &[String]) -> Result<LockPlan, String> {
    let cut = args.iter().position(|arg| arg == "--");
    let mut own = args[..cut.unwrap_or(args.len())].to_vec();
    let fallback = cut.map_or_else(Vec::new, |at| args[at + 1..].to_vec());
    let mut ready_fd = None;
    if let Some(at) = own.iter().position(|arg| arg == "--ready-fd") {
        let value = own.get(at + 1).ok_or("Missing value for --ready-fd")?;
        ready_fd = Some(value.parse().map_err(|_| "Invalid --ready-fd")?);
        own.drain(at..at + 2);
    }
    Ok(LockPlan {
        args: own,
        ready_fd,
        fallback,
    })
}

fn pipe() -> io::Result<(File, OwnedFd)> {
    let mut fds = [0 as RawFd; 2];
    // SAFETY: a valid array for two descriptors, which we then own.
    unsafe {
        if libc::pipe2(fds.as_mut_ptr(), libc::O_CLOEXEC) != 0 {
            return Err(io::Error::last_os_error());
        }
        Ok((File::from_raw_fd(fds[0]), OwnedFd::from_raw_fd(fds[1])))
    }
}

/// `riceplate-native --lock`: show the lock screen and keep it there until the
/// user has authenticated. Exit status 0 of `lock` is the only way out; nothing
/// in here can unlock the session.
pub fn run_lock(
    args: &[String],
    lock: impl Fn(&[String]) -> Result<(), String>,
    compositor_alive: impl Fn() -> bool,
) -> Result<(), String> {
    let plan = split_args(args)?;
    if plan.args.iter().any(|arg| arg == "--check") {
        return lock(&plan.args);
    }
    // SAFETY: the caller passed this descriptor for us to answer on.
    let mut caller = plan.ready_fd.map(|fd| unsafe { File::from_raw_fd(fd) });
    let mut confirmed = false;
    let mut crashes = Vec::new();
    loop {
        let (mut answer, writer) = pipe().map_err(|e| format!("pipe: {e}"))?;
        let pid = fork_child(|| {
            // SAFETY: the parent's copy; the child answers on its own pipe.
            if let Some(fd) = caller.as_ref().map(File::as_raw_fd) {
                unsafe { libc::close(fd) };
            }
            let mut args = plan.args.clone();
            args.extend(["--ready-fd".into(), writer.as_raw_fd().to_string()]);
            // The lock closes it after its answer.
            let _ = writer.into_raw_fd();
            match lock(&args) {
                Ok(()) => 0,
                Err(error) => {
                    eprintln!("RiceBowl lock: {error}");
                    1
                }
            }
        })
        .map_err(|e| format!("fork: {e}"))?;
        let mut line = [0u8; 16];
        let count = answer.read(&mut line).unwrap_or(0);
        if line[..count].starts_with(b"locked") {
            confirmed = true;
            if let Some(mut caller) = caller.take() {
                let _ = caller.write_all(b"locked\n");
            }
        }
        let end = reap(pid, 0).unwrap_or(End::Code(1));
        if end == End::Code(0) {
            return Ok(());
        }
        if !confirmed {
            // Never locked: the caller still knows another way to lock.
            return Err(format!("the screen lock did not start ({end:?})"));
        }
        if !compositor_alive() {
            return Err("the session ended while it was locked".into());
        }
        eprintln!("RiceBowl lock: ended while locked ({end:?}); showing it again");
        match after_crash(&mut crashes, Instant::now()) {
            Next::GiveUp => return Err("the screen lock keeps crashing".into()),
            Next::Fallback => {
                if let Some((program, rest)) = plan.fallback.split_first() {
                    // Only returns when it could not be started.
                    let error = Command::new(program).args(rest).exec();
                    eprintln!("RiceBowl lock: {program}: {error}");
                }
            }
            Next::Relaunch => {}
        }
        thread::sleep(RELAUNCH_PAUSE);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn strings(values: &[&str]) -> Vec<String> {
        values.iter().map(|v| (*v).to_string()).collect()
    }

    #[test]
    fn a_crash_is_told_apart_from_a_chosen_exit() {
        assert!(End::Signal(libc::SIGSEGV).crashed());
        assert!(End::Code(PANIC_CODE).crashed());
        assert!(!End::Code(0).crashed());
        assert!(!End::Code(143).crashed());
    }

    #[test]
    fn guard_arguments_never_reach_the_lock() {
        let plan = split_args(&strings(&[
            "--recipe",
            "phantom",
            "--ready-fd",
            "9",
            "--",
            "swaylock",
            "-f",
            "--ready-fd",
        ]))
        .unwrap();
        assert_eq!(plan.args, strings(&["--recipe", "phantom"]));
        assert_eq!(plan.ready_fd, Some(9));
        assert_eq!(plan.fallback, strings(&["swaylock", "-f", "--ready-fd"]));
        assert!(split_args(&strings(&["--ready-fd"])).is_err());
        assert!(split_args(&strings(&["--ready-fd", "x"])).is_err());
        assert!(split_args(&[]).unwrap().fallback.is_empty());
    }

    #[test]
    fn repeated_crashes_use_the_other_locker_and_then_stop() {
        let start = Instant::now();
        let mut crashes = Vec::new();
        let mut steps = Vec::new();
        for _ in 0..6 {
            steps.push(after_crash(&mut crashes, start));
        }
        assert_eq!(
            steps,
            [
                Next::Relaunch,
                Next::Relaunch,
                Next::Fallback,
                Next::Fallback,
                Next::Fallback,
                Next::GiveUp
            ]
        );
        // A crash a day is no crash loop.
        assert_eq!(
            after_crash(&mut crashes, start + RELAUNCH_WINDOW),
            Next::Relaunch
        );
    }
}
