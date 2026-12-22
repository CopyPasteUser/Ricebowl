//! Which monitor is the main one, and how the shell follows a monitor change.
//!
//! The main panel, the desktop icons and every popup without an explicit
//! monitor live on the *home* output. Without a saved choice the compositor
//! picks it (the monitor under the pointer). The owner can name one in
//! `$XDG_CONFIG_HOME/ricebowl/primary-output`; it is used while it is
//! connected and never invented when it is not.
//!
//! labwc keeps the surfaces of a switched-off monitor alive without telling
//! the client, so patching them up by hand leaves doubled panels behind. The
//! shell instead starts itself again in place (same process id) once a short
//! burst of monitor events has settled.

use std::{
    collections::HashMap,
    fs,
    io::Read,
    os::unix::{fs::OpenOptionsExt, process::CommandExt},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

use smithay_client_toolkit::shell::wlr_layer::{Layer, LayerShell, LayerSurface, LayerSurfaceData};
use wayland_client::{
    globals::{GlobalList, GlobalListContents},
    protocol::{wl_output, wl_registry, wl_surface},
    Connection, Dispatch, QueueHandle,
};
use wayland_protocols_wlr::layer_shell::v1::client::zwlr_layer_surface_v1::ZwlrLayerSurfaceV1;

/// Monitors arrive and leave in bursts; one restart per burst is enough.
const SETTLE: Duration = Duration::from_millis(400);
/// A shell this young that already restarted often is in a loop, not in a burst.
const YOUNG: Duration = Duration::from_secs(5);
const MAX_YOUNG_RESTARTS: u32 = 5;
const RESTARTS_ENV: &str = "RICEPLATE_OUTPUT_RESTARTS";

/// `LayerShell` that puts surfaces without an explicit monitor on the home one.
pub(crate) struct HomeShell {
    shell: LayerShell,
    pub(crate) home: Option<wl_output::WlOutput>,
}

impl HomeShell {
    pub(crate) fn new(shell: LayerShell, home: Option<wl_output::WlOutput>) -> Self {
        Self { shell, home }
    }

    pub(crate) fn create_layer_surface<State>(
        &self,
        qh: &QueueHandle<State>,
        surface: wl_surface::WlSurface,
        layer: Layer,
        namespace: Option<impl Into<String>>,
        output: Option<&wl_output::WlOutput>,
    ) -> LayerSurface
    where
        State: Dispatch<ZwlrLayerSurfaceV1, LayerSurfaceData> + 'static,
    {
        self.shell.create_layer_surface(
            qh,
            surface,
            layer,
            namespace,
            output.or(self.home.as_ref()),
        )
    }
}

pub(crate) fn valid_name(name: &str) -> bool {
    (1..=80).contains(&name.len())
        && name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_.:-".contains(&b))
}

fn preference_path() -> Option<PathBuf> {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    Some(base.join("ricebowl/primary-output"))
}

fn read_preference(path: &Path) -> Option<String> {
    let file = fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(path)
        .ok()?;
    if !file.metadata().ok()?.is_file() {
        return None;
    }
    let mut raw = String::new();
    file.take(128).read_to_string(&mut raw).ok()?;
    let name = raw.trim_end_matches('\n');
    valid_name(name).then(|| name.to_owned())
}

/// The connector the owner chose as main monitor, if any.
pub(crate) fn preferred() -> Option<String> {
    read_preference(&preference_path()?)
}

#[derive(Default)]
struct Probe {
    names: HashMap<usize, String>,
}

impl Dispatch<wl_output::WlOutput, usize> for Probe {
    fn event(
        state: &mut Self,
        _: &wl_output::WlOutput,
        event: wl_output::Event,
        index: &usize,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let wl_output::Event::Name { name } = event {
            state.names.insert(*index, name);
        }
    }
}

impl Dispatch<wl_registry::WlRegistry, GlobalListContents> for Probe {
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

/// Position of the named monitor among the announced `wl_output` globals.
/// Runs only when the owner saved a choice; uses its own short-lived objects.
pub(crate) fn find(conn: &Connection, globals: &GlobalList, wanted: &str) -> Option<usize> {
    let mut queue = conn.new_event_queue::<Probe>();
    let qh = queue.handle();
    let bound: Vec<_> = globals
        .contents()
        .clone_list()
        .into_iter()
        .filter(|global| global.interface == "wl_output")
        .enumerate()
        .filter(|(_, global)| global.version >= 4)
        .map(|(index, global)| {
            globals
                .registry()
                .bind::<wl_output::WlOutput, _, _>(global.name, 4, &qh, index)
        })
        .collect();
    let mut probe = Probe::default();
    let answered = queue.roundtrip(&mut probe).is_ok();
    for output in bound {
        output.release();
    }
    let _ = conn.flush();
    answered
        .then(|| {
            probe
                .names
                .iter()
                .find_map(|(index, name)| (name == wanted).then_some(*index))
        })
        .flatten()
}

/// When to start the shell again after the main monitor changed.
pub(crate) struct Restart {
    started: Instant,
    previous: u32,
    due: Option<Instant>,
}

impl Restart {
    pub(crate) fn new(now: Instant) -> Self {
        let previous = std::env::var(RESTARTS_ENV)
            .ok()
            .and_then(|raw| raw.parse().ok())
            .unwrap_or(0);
        Self::with(now, previous)
    }

    fn with(now: Instant, previous: u32) -> Self {
        Self {
            started: now,
            previous,
            due: None,
        }
    }

    /// Ask for a restart. False when it would only continue a loop.
    pub(crate) fn request(&mut self, now: Instant) -> bool {
        if now.duration_since(self.started) < YOUNG && self.previous >= MAX_YOUNG_RESTARTS {
            return false;
        }
        self.due = Some(now + SETTLE);
        true
    }

    /// True once the shell has been running long enough that a monitor
    /// appearing now is a new one and not part of its own start.
    pub(crate) fn past_start(&self, now: Instant) -> bool {
        now.duration_since(self.started) > Duration::from_secs(2)
    }

    /// Without any monitor there is nothing to wake up for.
    pub(crate) fn timeout(&self, now: Instant, has_output: bool) -> Option<Duration> {
        self.due
            .filter(|_| has_output)
            .map(|due| due.saturating_duration_since(now))
    }

    pub(crate) fn is_due(&self, now: Instant, has_output: bool) -> bool {
        has_output && self.due.is_some_and(|due| now >= due)
    }

    fn next_count(&self, now: Instant) -> u32 {
        if now.duration_since(self.started) < YOUNG {
            self.previous + 1
        } else {
            1
        }
    }

    /// Replace this process with a fresh shell. Returns only on failure.
    pub(crate) fn exec(&self) -> std::io::Error {
        let mut arguments = std::env::args_os();
        let invoked = arguments.next().unwrap_or_default();
        let program = std::env::current_exe()
            .ok()
            .filter(|path| path.is_file())
            .unwrap_or_else(|| PathBuf::from(&invoked));
        std::process::Command::new(program)
            .arg0(&invoked)
            .args(arguments)
            // The readiness pipe was used and closed by the first start.
            .env_remove("RICEBOWL_DE_READY_FD")
            .env(RESTARTS_ENV, self.next_count(Instant::now()).to_string())
            .exec()
    }
}

/// Monitors that are connected but switched off, when nothing else is on.
fn switched_off(listing: &str, removed: Option<&str>) -> Vec<String> {
    let mut entries: Vec<(String, bool)> = Vec::new();
    for line in listing.lines() {
        if !line.starts_with(char::is_whitespace) {
            if let Some(name) = line.split(' ').next().filter(|name| valid_name(name)) {
                entries.push((name.to_owned(), true));
            }
        } else if let Some(last) = entries.last_mut() {
            match line.trim() {
                "Enabled: yes" => last.1 = true,
                "Enabled: no" => last.1 = false,
                _ => {}
            }
        }
    }
    // Still listed: it was switched off on purpose (screen saver, settings),
    // not pulled out. Leave that alone.
    let pulled = removed.is_some_and(|gone| entries.iter().all(|(name, _)| name != gone));
    if !pulled || entries.iter().any(|(_, enabled)| *enabled) {
        return Vec::new();
    }
    entries.into_iter().map(|(name, _)| name).collect()
}

/// With "only the external monitor" active, pulling its cable leaves no
/// picture at all. Switch the remaining monitors back on in that one case.
pub(crate) fn rescue_after_unplug(removed: Option<String>) {
    let work = move || {
        std::thread::sleep(Duration::from_millis(300));
        let run = |arguments: &[&str]| {
            std::process::Command::new("wlr-randr")
                .args(arguments)
                .stdin(std::process::Stdio::null())
                .stderr(std::process::Stdio::null())
                .output()
        };
        let Ok(listing) = run(&[]) else { return };
        for name in switched_off(
            &String::from_utf8_lossy(&listing.stdout),
            removed.as_deref(),
        ) {
            eprintln!("RicePlate: last active monitor was unplugged; switching {name} on");
            let _ = run(&["--output", &name, "--on"]);
        }
    };
    if let Err(error) = std::thread::Builder::new()
        .name("output-rescue".into())
        .spawn(work)
    {
        eprintln!("RicePlate: monitor rescue unavailable: {error}");
    }
}

/// Apps started before an in-place restart stay our children. Collect exactly
/// those when they end, never a child the new shell manages itself.
pub(crate) fn inherited_children() -> Vec<libc::pid_t> {
    if std::env::var_os(RESTARTS_ENV).is_none() {
        return Vec::new();
    }
    let own = std::process::id();
    fs::read_to_string(format!("/proc/{own}/task/{own}/children"))
        .unwrap_or_default()
        .split_whitespace()
        .filter_map(|pid| pid.parse().ok())
        .collect()
}

pub(crate) fn reap(children: &mut Vec<libc::pid_t>) {
    children.retain(|pid| {
        let mut status = 0;
        // SAFETY: waits only for the given child, without blocking.
        unsafe { libc::waitpid(*pid, &mut status, libc::WNOHANG) == 0 }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_plain_connector_names_are_accepted() {
        for good in ["eDP-1", "HDMI-A-1", "DP-3.1", "HEADLESS-2"] {
            assert!(valid_name(good), "{good}");
        }
        for bad in ["", "eDP 1", "../x", "eDP-1\n", &"x".repeat(81)] {
            assert!(!valid_name(bad), "{bad:?}");
        }
    }

    #[test]
    fn the_preference_is_a_bounded_regular_file() {
        let dir = std::env::temp_dir().join(format!("riceplate-home-{}", std::process::id()));
        fs::create_dir_all(&dir).unwrap();
        let file = dir.join("primary-output");
        assert_eq!(read_preference(&file), None);
        fs::write(&file, "HDMI-A-1\n").unwrap();
        assert_eq!(read_preference(&file).as_deref(), Some("HDMI-A-1"));
        fs::write(&file, "x".repeat(4096)).unwrap();
        assert_eq!(read_preference(&file), None);
        let link = dir.join("link");
        fs::write(&file, "eDP-1").unwrap();
        std::os::unix::fs::symlink(&file, &link).unwrap();
        assert_eq!(read_preference(&link), None);
        fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn only_an_unplugged_last_monitor_switches_the_others_on() {
        let dark = "eDP-1 \"Panel\"\n  Enabled: no\n  Modes:\nDP-2 \"Other\"\n  Enabled: no\n";
        assert_eq!(switched_off(dark, Some("HDMI-A-1")), ["eDP-1", "DP-2"]);
        assert!(
            switched_off(dark, Some("eDP-1")).is_empty(),
            "off on purpose"
        );
        assert!(switched_off(dark, None).is_empty());
        let lit = "eDP-1 \"Panel\"\n  Enabled: no\nDP-2 \"Other\"\n  Enabled: yes\n";
        assert!(switched_off(lit, Some("HDMI-A-1")).is_empty());
        assert!(switched_off("", Some("HDMI-A-1")).is_empty());
    }

    #[test]
    fn a_burst_restarts_once_and_never_without_a_monitor() {
        let start = Instant::now();
        let mut restart = Restart::with(start, 0);
        assert_eq!(restart.timeout(start, true), None);
        let later = start + Duration::from_secs(60);
        assert!(restart.request(later));
        assert!(restart.request(later + Duration::from_millis(100)));
        assert!(!restart.is_due(later + SETTLE, true));
        let settled = later + Duration::from_millis(100) + SETTLE;
        assert!(restart.is_due(settled, true));
        assert!(!restart.is_due(settled, false));
        assert_eq!(restart.timeout(settled, false), None);
    }

    #[test]
    fn a_restart_loop_ends_but_a_long_running_shell_starts_counting_again() {
        let start = Instant::now();
        let mut young = Restart::with(start, MAX_YOUNG_RESTARTS);
        assert!(!young.request(start + Duration::from_secs(1)));
        assert!(young.request(start + Duration::from_secs(10)));
        assert_eq!(young.next_count(start + Duration::from_secs(10)), 1);
        assert_eq!(Restart::with(start, 2).next_count(start), 3);
        assert!(!young.past_start(start + Duration::from_secs(1)));
        assert!(young.past_start(start + Duration::from_secs(3)));
    }
}
