//! Rust Wayland session supervisor (`riceplate-native --supervise-session`).
//!
//! Replaces the resident Python `de shell` loop for Meridian native logins:
//! blocks SIGTERM/SIGINT/SIGCHLD into a `signalfd`, sleeps in `libc::poll`
//! with zero idle wakeups, supervises `swayidle`, optional companions, and the
//! panel, and delegates rare live-switch/wallpaper transactions to short-lived
//! `ricebowl de supervisor-helper` children.

use std::{
    collections::BTreeMap,
    fs::{self, OpenOptions},
    io::{Read, Write},
    os::unix::{
        fs::{MetadataExt, OpenOptionsExt},
        io::{AsRawFd, FromRawFd, OwnedFd, RawFd},
        net::{UnixListener, UnixStream},
        process::CommandExt,
    },
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::{Arc, Mutex},
    thread,
    time::{Duration, Instant},
};

use serde::Deserialize;
use serde_json::Value;

use crate::supervisor_watchers::{
    self, reset_child_signals, BatteryWatchConfig, UdisksWatchConfig,
};

const MAX_PLAN_BYTES: u64 = 131_072;
const MAX_LIVE_MESSAGE: usize = 2048;
const LIVE_VERSION: u8 = 1;
const READY_MARKER: &[u8] = b"RICEPLATE_READY_V1\n";
const NATIVE_FRAME_TIMEOUT: Duration = Duration::from_secs(10);
const SHUTDOWN_GRACE_TICKS: usize = 6;
const SHUTDOWN_GRACE_STEP: Duration = Duration::from_millis(50);
const PANEL_RESTART_MAX: u32 = 3;
const PANEL_RESTART_WINDOW: Duration = Duration::from_secs(15);
const PANEL_RESTART_BACKOFF: Duration = Duration::from_millis(200);

/// Append to `$XDG_STATE_HOME/ricebowl/session.log`: the login manager truncates its own
/// log at every login, so the reason for a lost session would be gone.
fn note_session_event(message: &str) {
    eprintln!("RiceBowl supervisor: {message}");
    let state = std::env::var_os("XDG_STATE_HOME")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|home| Path::new(&home).join(".local/state")));
    let Some(dir) = state.map(|state| state.join("ricebowl")) else {
        return;
    };
    let path = dir.join("session.log");
    let _ = fs::create_dir_all(&dir);
    let fresh = fs::metadata(&path).is_ok_and(|meta| meta.len() > 64 * 1024);
    if let Ok(mut file) = fs::OpenOptions::new()
        .create(true)
        .write(true)
        .append(!fresh)
        .truncate(fresh)
        .open(&path)
    {
        let now = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map_or(0, |elapsed| elapsed.as_secs());
        let _ = writeln!(file, "@{now} {message}");
    }
}

fn should_restart_same_panel(restarts: u32, uptime: Duration) -> (bool, u32) {
    let base = if uptime >= PANEL_RESTART_WINDOW {
        0
    } else {
        restarts
    };
    if base < PANEL_RESTART_MAX {
        (true, base + 1)
    } else {
        (false, base)
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct CommandSpec {
    pub argv: Vec<String>,
    #[serde(default)]
    pub env: BTreeMap<String, String>,
    #[serde(default)]
    pub cwd: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct AccessibilitySpec {
    pub argv: Vec<String>,
    pub busctl: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct OptionalServiceSpec {
    pub name: String,
    pub argv: Vec<String>,
    #[serde(default)]
    pub fallbacks: Vec<Vec<String>>,
    pub role: Option<String>,
    pub await_bus_name: Option<String>,
    pub busctl: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct CleanupPath {
    pub path: String,
    #[serde(default)]
    pub require_managed_marker: bool,
}

#[derive(Debug, Clone, Deserialize)]
pub struct LivePlan {
    pub socket_path: String,
    pub active: String,
    pub active_digest: String,
    pub previous: Option<(String, String)>,
    pub expected_selection: String,
    pub implicit_selection: String,
    pub nested: bool,
    pub private_bus: bool,
    pub python_cli: Vec<String>,
    pub wayland_socket: String,
    pub panel_mode: String,
    #[serde(default)]
    pub applications: BTreeMap<String, String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct SupervisorPlan {
    pub version: u8,
    pub runtime_dir: String,
    pub idle_guard: Option<CommandSpec>,
    pub accessibility_registry: Option<AccessibilitySpec>,
    pub wallpaper: Option<CommandSpec>,
    #[serde(default)]
    pub optional_services: Vec<OptionalServiceSpec>,
    #[serde(default)]
    pub one_shot_children: Vec<CommandSpec>,
    pub battery_watch: Option<BatteryWatchConfig>,
    pub udisks_watch: Option<UdisksWatchConfig>,
    pub panel: CommandSpec,
    #[serde(default)]
    pub cleanup_paths: Vec<CleanupPath>,
    pub live: Option<LivePlan>,
}

pub(crate) fn load_plan(path: &Path) -> Result<SupervisorPlan, String> {
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)
        .map_err(|e| format!("Cannot open supervisor plan: {e}"))?;
    let meta = file.metadata().map_err(|e| e.to_string())?;
    if !meta.is_file()
        || meta.uid() != unsafe { libc::geteuid() }
        || (meta.mode() & 0o077) != 0
        || meta.len() > MAX_PLAN_BYTES
    {
        return Err("Unsafe or oversized supervisor plan".into());
    }
    let mut buf = String::new();
    file.read_to_string(&mut buf).map_err(|e| e.to_string())?;
    let plan: SupervisorPlan =
        serde_json::from_str(&buf).map_err(|e| format!("Invalid supervisor plan JSON: {e}"))?;
    if plan.version != 1 {
        return Err("Unsupported supervisor plan version".into());
    }
    Ok(plan)
}

fn spawn_spec(spec: &CommandSpec) -> Result<Child, String> {
    let (prog, rest) = spec
        .argv
        .split_first()
        .ok_or_else(|| "Empty command argv".to_string())?;
    let mut cmd = Command::new(prog);
    cmd.args(rest).stdin(Stdio::null());
    if let Some(dir) = &spec.cwd {
        cmd.current_dir(dir);
    }
    for (k, v) in &spec.env {
        cmd.env(k, v);
    }
    unsafe { reset_child_signals(&mut cmd) };
    cmd.spawn().map_err(|e| format!("spawn {prog}: {e}"))
}

fn stop_process(child: &mut Child) {
    if child.try_wait().ok().flatten().is_some() {
        return;
    }
    let pid = child.id() as libc::pid_t;
    unsafe {
        libc::kill(pid, libc::SIGTERM);
    }
    let deadline = Instant::now() + Duration::from_millis(1500);
    while Instant::now() < deadline {
        if child.try_wait().ok().flatten().is_some() {
            return;
        }
        thread::sleep(Duration::from_millis(25));
    }
    let _ = child.kill();
    let _ = child.wait();
}

pub(crate) struct ManagedService {
    pub spec: OptionalServiceSpec,
    pub process: Option<Child>,
    pub retried: bool,
    pub fallback_idx: usize,
}

impl ManagedService {
    pub fn start(spec: OptionalServiceSpec) -> Self {
        let process = CommandSpec {
            argv: spec.argv.clone(),
            env: BTreeMap::new(),
            cwd: None,
        };
        let child = spawn_spec(&process).ok();
        let mut svc = Self {
            spec,
            process: child,
            retried: false,
            fallback_idx: 0,
        };
        if svc.process.is_none() {
            svc.advance_or_retry();
        }
        svc
    }

    pub fn check(&mut self) {
        let exited = match self.process.as_mut() {
            Some(c) => c.try_wait().ok().flatten().is_some(),
            None => return,
        };
        if exited {
            self.process = None;
            self.advance_or_retry();
        }
    }

    fn advance_or_retry(&mut self) {
        if self.fallback_idx < self.spec.fallbacks.len() {
            let argv = self.spec.fallbacks[self.fallback_idx].clone();
            self.fallback_idx += 1;
            self.process = spawn_spec(&CommandSpec {
                argv,
                env: BTreeMap::new(),
                cwd: None,
            })
            .ok();
            return;
        }
        if !self.retried {
            self.retried = true;
            self.process = spawn_spec(&CommandSpec {
                argv: self.spec.argv.clone(),
                env: BTreeMap::new(),
                cwd: None,
            })
            .ok();
        }
    }

    pub fn is_running(&mut self) -> bool {
        self.process
            .as_mut()
            .is_some_and(|c| c.try_wait().ok().flatten().is_none())
    }
}

pub(crate) fn cleanup_runtime_path(entry: &CleanupPath, runtime_dir: &Path) {
    let p = Path::new(&entry.path);
    if !p.is_absolute() || p.parent() != Some(runtime_dir) {
        return;
    }
    let Ok(meta) = fs::symlink_metadata(p) else {
        return;
    };
    if meta.is_symlink() || meta.uid() != unsafe { libc::geteuid() } || (meta.mode() & 0o077) != 0 {
        return;
    }
    if entry.require_managed_marker {
        let marker = p.join(".ricebowl-managed");
        let Ok(m_meta) = fs::symlink_metadata(&marker) else {
            return;
        };
        if m_meta.is_symlink() || !m_meta.is_file() {
            return;
        }
    }
    if meta.is_dir() {
        let _ = fs::remove_dir_all(p);
    } else {
        let _ = fs::remove_file(p);
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct LiveRequest {
    pub action: String,
    pub recipe: Option<String>,
    pub sha256: Option<String>,
    pub expected: Option<String>,
}

pub(crate) fn parse_live_request(raw: &[u8]) -> Result<LiveRequest, (&'static str, &'static str)> {
    if raw.len() > MAX_LIVE_MESSAGE || !raw.ends_with(b"\n") {
        return Err((
            "invalid_live_request",
            "Malformed or oversized live request",
        ));
    }
    let val: Value = serde_json::from_slice(raw)
        .map_err(|_| ("invalid_live_request", "Malformed live request"))?;
    let Some(obj) = val.as_object() else {
        return Err(("invalid_live_request", "Invalid live request fields"));
    };
    if obj.len() != 4
        || !obj.contains_key("action")
        || !obj.contains_key("recipe")
        || !obj.contains_key("sha256")
        || !obj.contains_key("expected")
    {
        return Err(("invalid_live_request", "Invalid live request fields"));
    }
    let req: LiveRequest = serde_json::from_value(val)
        .map_err(|_| ("invalid_live_request", "Malformed live request"))?;
    if !matches!(
        req.action.as_str(),
        "status" | "apply" | "restore" | "refresh-outputs" | "reload-wallpaper" | "reload-energy"
    ) {
        return Err(("invalid_live_request", "Unsupported live request"));
    }
    Ok(req)
}

struct LiveSocket {
    listener: UnixListener,
    path: PathBuf,
    inode: u64,
}

impl LiveSocket {
    fn bind(path: &Path) -> Result<Self, String> {
        if let Ok(meta) = fs::symlink_metadata(path) {
            if meta.uid() != unsafe { libc::geteuid() }
                || (meta.mode() & libc::S_IFMT) != libc::S_IFSOCK
            {
                return Err("An unsafe RiceBowl control socket already exists".into());
            }
            if UnixStream::connect(path).is_ok() {
                return Err("This Wayland display already has a RiceBowl supervisor".into());
            }
            let _ = fs::remove_file(path);
        }
        let prev_umask = unsafe { libc::umask(0o177) };
        let res = UnixListener::bind(path);
        unsafe { libc::umask(prev_umask) };
        let listener = res.map_err(|e| format!("bind live socket: {e}"))?;
        let _ = listener.set_nonblocking(true);
        let inode = fs::symlink_metadata(path).map_err(|e| e.to_string())?.ino();
        Ok(Self {
            listener,
            path: path.to_path_buf(),
            inode,
        })
    }
}

impl Drop for LiveSocket {
    fn drop(&mut self) {
        if let Ok(meta) = fs::symlink_metadata(&self.path) {
            if meta.ino() == self.inode {
                let _ = fs::remove_file(&self.path);
            }
        }
    }
}

fn peer_uid(stream: &UnixStream) -> Option<u32> {
    let mut cred: libc::ucred = unsafe { std::mem::zeroed() };
    let mut len = std::mem::size_of::<libc::ucred>() as libc::socklen_t;
    let rc = unsafe {
        libc::getsockopt(
            stream.as_raw_fd(),
            libc::SOL_SOCKET,
            libc::SO_PEERCRED,
            &mut cred as *mut _ as *mut libc::c_void,
            &mut len,
        )
    };
    if rc == 0 {
        Some(cred.uid)
    } else {
        None
    }
}

struct SupervisorState {
    plan: SupervisorPlan,
    idle_guard: Option<Child>,
    wallpaper: Option<Child>,
    panel: Child,
    services: Vec<ManagedService>,
    background: Vec<Child>,
    watcher_pids: Arc<Mutex<Vec<u32>>>,
    live: Option<LivePlan>,
    fallback: bool,
    shutting_down: bool,
}

impl SupervisorState {
    fn status_json(&mut self) -> Value {
        let Some(live) = self.live.as_ref() else {
            return serde_json::json!({"version": LIVE_VERSION, "ok": false});
        };
        let services = if live.nested && !live.private_bus {
            serde_json::json!({
                "notifications": "external-session",
                "authorization": "external-session",
                "screen_reader": "not_managed",
                "lock_guard": "not_managed"
            })
        } else {
            let mut notif = "unavailable";
            let mut auth = if live.nested {
                "not_managed"
            } else {
                "unavailable"
            };
            let mut reader = "not_managed";
            for svc in &mut self.services {
                let st = if svc.is_running() {
                    "running"
                } else {
                    "stopped"
                };
                match svc.spec.role.as_deref() {
                    Some("notifications") => notif = st,
                    Some("authorization") => auth = st,
                    Some("screen_reader") => reader = st,
                    _ => {}
                }
            }
            let lock_guard = if live.nested {
                "not_managed"
            } else if self
                .idle_guard
                .as_mut()
                .is_some_and(|c| c.try_wait().ok().flatten().is_none())
            {
                "running"
            } else {
                "stopped"
            };
            serde_json::json!({
                "notifications": notif,
                "authorization": auth,
                "screen_reader": reader,
                "lock_guard": lock_guard
            })
        };
        let panel_label = if self.fallback {
            "waybar-fallback"
        } else {
            live.panel_mode.as_str()
        };
        serde_json::json!({
            "version": LIVE_VERSION,
            "ok": true,
            "active": live.active,
            "semantic_sha256": live.active_digest,
            "previous": live.previous.as_ref().map(|p| p.0.as_str()),
            "can_restore": live.previous.is_some(),
            "next_login_persisted": !live.nested,
            "panel": panel_label,
            "applied": true,
            "services": services,
            "applications": live.applications,
        })
    }

    fn run_helper(
        &self,
        args: &[&str],
        stdin_json: Option<&Value>,
    ) -> Result<Value, (String, String)> {
        let Some(live) = self.live.as_ref() else {
            return Err(("live_unavailable".into(), "Live control unavailable".into()));
        };
        let (prog, rest) = live
            .python_cli
            .split_first()
            .ok_or_else(|| ("live_unavailable".into(), "Python CLI missing".into()))?;
        let mut cmd = Command::new(prog);
        cmd.args(rest)
            .args(["de", "supervisor-helper"])
            .args(args)
            .stdin(if stdin_json.is_some() {
                Stdio::piped()
            } else {
                Stdio::null()
            })
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        unsafe { reset_child_signals(&mut cmd) };
        let mut child = cmd
            .spawn()
            .map_err(|e| ("component_failed".into(), e.to_string()))?;
        if let Some(val) = stdin_json {
            if let Some(mut sin) = child.stdin.take() {
                let _ = sin.write_all(val.to_string().as_bytes());
            }
        }
        let out = child
            .wait_with_output()
            .map_err(|e| ("component_failed".into(), e.to_string()))?;
        let parsed: Value = serde_json::from_slice(&out.stdout).unwrap_or_else(|_| {
            serde_json::json!({"ok": false, "code": "component_failed", "message": "Helper failed"})
        });
        if !out.status.success() || !parsed.get("ok").and_then(|v| v.as_bool()).unwrap_or(false) {
            let code = parsed
                .get("code")
                .and_then(|v| v.as_str())
                .unwrap_or("component_failed")
                .to_string();
            let msg = parsed
                .get("message")
                .and_then(|v| v.as_str())
                .unwrap_or("Helper failed")
                .to_string();
            return Err((code, msg));
        }
        Ok(parsed)
    }

    fn spawn_panel_with_ready(
        &self,
        spec: &CommandSpec,
        native: bool,
    ) -> Result<(Child, Option<OwnedFd>), String> {
        let (prog, rest) = spec
            .argv
            .split_first()
            .ok_or_else(|| "Empty panel argv".to_string())?;
        let mut cmd = Command::new(prog);
        cmd.args(rest).stdin(Stdio::null());
        for (k, v) in &spec.env {
            cmd.env(k, v);
        }
        if native {
            let mut fds = [0 as RawFd; 2];
            if unsafe { libc::pipe2(fds.as_mut_ptr(), libc::O_CLOEXEC) } != 0 {
                return Err("pipe2 failed".into());
            }
            let read_fd = unsafe { OwnedFd::from_raw_fd(fds[0]) };
            let write_raw = fds[1];
            cmd.env("RICEBOWL_DE_READY_FD", write_raw.to_string());
            unsafe {
                cmd.pre_exec(move || {
                    let mut empty: libc::sigset_t = std::mem::zeroed();
                    libc::sigemptyset(&mut empty);
                    libc::sigprocmask(libc::SIG_SETMASK, &empty, std::ptr::null_mut());
                    libc::fcntl(write_raw, libc::F_SETFD, 0);
                    Ok(())
                });
            }
            let child = cmd.spawn().map_err(|e| {
                unsafe { libc::close(write_raw) };
                format!("spawn {prog}: {e}")
            })?;
            unsafe { libc::close(write_raw) };
            Ok((child, Some(read_fd)))
        } else {
            unsafe { reset_child_signals(&mut cmd) };
            let child = cmd.spawn().map_err(|e| format!("spawn {prog}: {e}"))?;
            Ok((child, None))
        }
    }

    fn await_panel_ready(
        &self,
        panel: &mut Child,
        ready_fd: Option<OwnedFd>,
    ) -> Result<(), (&'static str, &'static str)> {
        let Some(fd) = ready_fd else {
            thread::sleep(Duration::from_millis(500));
            if panel.try_wait().ok().flatten().is_some() {
                return Err((
                    "component_failed",
                    "New shell component exited during activation",
                ));
            }
            return Ok(());
        };
        let deadline = Instant::now() + NATIVE_FRAME_TIMEOUT;
        let mut buf = [0u8; 64];
        // Signals are handled between activations, so the flag cannot change in here.
        if self.shutting_down {
            return Err(("session_stopping", "Session is shutting down"));
        }
        loop {
            if panel.try_wait().ok().flatten().is_some() {
                break;
            }
            let rem = deadline.saturating_duration_since(Instant::now());
            if rem.is_zero() {
                break;
            }
            let mut pfd = libc::pollfd {
                fd: fd.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            };
            let ms = rem.as_millis().min(200) as libc::c_int;
            let rc = unsafe { libc::poll(&mut pfd, 1, ms) };
            if rc > 0 && (pfd.revents & libc::POLLIN) != 0 {
                let n =
                    unsafe { libc::read(fd.as_raw_fd(), buf.as_mut_ptr() as *mut _, buf.len()) };
                if n > 0
                    && &buf[..n as usize] == READY_MARKER
                    && panel.try_wait().ok().flatten().is_none()
                {
                    return Ok(());
                }
                break;
            }
        }
        if self.shutting_down {
            Err(("session_stopping", "Session is shutting down"))
        } else {
            Err((
                "component_failed",
                "New native RicePlate did not present a compositor frame",
            ))
        }
    }

    fn handle_live(&mut self, req: LiveRequest) -> Value {
        if req.action == "status" {
            if req.recipe.is_some() || req.sha256.is_some() || req.expected.is_some() {
                return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "invalid_live_request", "message": "Status takes no change options"}});
            }
            return self.status_json();
        }
        if self.shutting_down {
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "session_stopping", "message": "Session is shutting down"}});
        }
        if req.action == "refresh-outputs" {
            let native =
                self.live.as_ref().is_some_and(|l| l.panel_mode == "native") && !self.fallback;
            if native {
                let mut st = self.status_json();
                st["changed"] = Value::Bool(false);
                return st;
            }
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_unavailable", "message": "Waybar output refresh not active"}});
        }
        if req.action == "reload-energy" {
            match self.run_helper(&["--sup-op", "reload-energy"], None) {
                Ok(res) => {
                    let Ok(spec) = serde_json::from_value::<CommandSpec>(res["idle_guard"].clone())
                    else {
                        return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Invalid energy idle command"}});
                    };
                    match spawn_spec(&spec) {
                        Ok(mut new_guard) => {
                            thread::sleep(Duration::from_millis(50));
                            if new_guard.try_wait().ok().flatten().is_some() {
                                return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Idle watcher exited immediately"}});
                            }
                            self.plan.idle_guard = Some(spec);
                            if let Some(mut old) = self.idle_guard.replace(new_guard) {
                                stop_process(&mut old);
                            }
                            let mut st = self.status_json();
                            st["changed"] = Value::Bool(true);
                            return st;
                        }
                        Err(e) => {
                            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": e}});
                        }
                    }
                }
                Err((code, msg)) => {
                    return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": code, "message": msg}});
                }
            }
        }
        if req.action == "reload-wallpaper" {
            let active = self
                .live
                .as_ref()
                .map(|l| l.active.clone())
                .unwrap_or_default();
            match self.run_helper(
                &["--sup-op", "reload-wallpaper", "--sup-active", &active],
                None,
            ) {
                Ok(res) => {
                    let Ok(spec) = serde_json::from_value::<CommandSpec>(res["command"].clone())
                    else {
                        return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Invalid wallpaper command"}});
                    };
                    match spawn_spec(&spec) {
                        Ok(mut new_wp) => {
                            thread::sleep(Duration::from_millis(150));
                            if new_wp.try_wait().ok().flatten().is_some() {
                                return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Wallpaper renderer exited immediately"}});
                            }
                            if let Some(mut old) = self.wallpaper.replace(new_wp) {
                                stop_process(&mut old);
                            }
                            let mut st = self.status_json();
                            st["changed"] = Value::Bool(true);
                            return st;
                        }
                        Err(e) => {
                            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": e}});
                        }
                    }
                }
                Err((code, msg)) => {
                    return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": code, "message": msg}});
                }
            }
        }
        // apply or restore
        let Some(live) = self.live.clone() else {
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "live_unavailable", "message": "Live control unavailable"}});
        };
        let payload = serde_json::json!({
            "action": req.action,
            "recipe": req.recipe,
            "sha256": req.sha256,
            "expected": req.expected,
            "active": live.active,
            "active_digest": live.active_digest,
            "previous": live.previous,
            "expected_selection": live.expected_selection,
            "implicit_selection": live.implicit_selection,
            "fallback": self.fallback,
            "nested": live.nested,
        });
        let prep = match self.run_helper(&["--sup-op", "live-prepare"], Some(&payload)) {
            Ok(v) => v,
            Err((code, msg)) => {
                return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": code, "message": msg}});
            }
        };
        if !prep
            .get("changed")
            .and_then(|v| v.as_bool())
            .unwrap_or(true)
        {
            let mut st = self.status_json();
            st["changed"] = Value::Bool(false);
            return st;
        }
        let tx_path = prep["tx_path"].as_str().unwrap_or("").to_string();
        let Ok(wp_spec) = serde_json::from_value::<CommandSpec>(prep["wallpaper"].clone()) else {
            let _ = self.run_helper(&["--sup-op", "live-abort", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Invalid wallpaper plan"}});
        };
        let Ok(panel_spec) = serde_json::from_value::<CommandSpec>(prep["panel"].clone()) else {
            let _ = self.run_helper(&["--sup-op", "live-abort", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Invalid panel plan"}});
        };
        let native = prep["native"].as_bool().unwrap_or(false);
        let Ok(mut new_wp) = spawn_spec(&wp_spec) else {
            let _ = self.run_helper(&["--sup-op", "live-abort", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Could not start wallpaper"}});
        };
        let Ok((mut new_panel, ready_fd)) = self.spawn_panel_with_ready(&panel_spec, native) else {
            stop_process(&mut new_wp);
            let _ = self.run_helper(&["--sup-op", "live-abort", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "Could not start panel"}});
        };
        if let Err((code, msg)) = self.await_panel_ready(&mut new_panel, ready_fd) {
            stop_process(&mut new_panel);
            stop_process(&mut new_wp);
            let _ = self.run_helper(&["--sup-op", "live-abort", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": code, "message": msg}});
        }
        if new_wp.try_wait().ok().flatten().is_some() {
            stop_process(&mut new_panel);
            stop_process(&mut new_wp);
            let _ = self.run_helper(&["--sup-op", "live-abort", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "New wallpaper exited during activation"}});
        }
        let commit = match self.run_helper(&["--sup-op", "live-commit", "--sup-tx", &tx_path], None)
        {
            Ok(v) => v,
            Err((code, msg)) => {
                stop_process(&mut new_panel);
                stop_process(&mut new_wp);
                return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": code, "message": msg}});
            }
        };
        if new_panel.try_wait().ok().flatten().is_some()
            || new_wp.try_wait().ok().flatten().is_some()
            || self.shutting_down
        {
            stop_process(&mut new_panel);
            stop_process(&mut new_wp);
            let _ = self.run_helper(&["--sup-op", "live-rollback", "--sup-tx", &tx_path], None);
            return serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "component_failed", "message": "New shell component exited during activation"}});
        }
        let _ = fs::remove_file(&tx_path);
        let old_panel = std::mem::replace(&mut self.panel, new_panel);
        let mut old_panel = old_panel;
        stop_process(&mut old_panel);
        if let Some(mut old_wp) = self.wallpaper.replace(new_wp) {
            stop_process(&mut old_wp);
        }
        if let Some(live_mut) = self.live.as_mut() {
            let old_active = live_mut.active.clone();
            let old_digest = live_mut.active_digest.clone();
            live_mut.active = commit["active"].as_str().unwrap_or(&old_active).to_string();
            live_mut.active_digest = commit["active_digest"]
                .as_str()
                .unwrap_or(&old_digest)
                .to_string();
            live_mut.expected_selection = live_mut.active.clone();
            live_mut.previous = Some((old_active, old_digest));
            if let Ok(apps) = serde_json::from_value(commit["applications"].clone()) {
                live_mut.applications = apps;
            }
        }
        let mut st = self.status_json();
        st["changed"] = Value::Bool(true);
        st
    }

    fn rescue_panel(&mut self) -> bool {
        let Some(live) = self.live.as_ref() else {
            return false;
        };
        let active = live.active.clone();
        let mut args = vec!["--sup-op", "rescue-prepare", "--sup-active", &active];
        if live.panel_mode == "native" && !self.fallback {
            args.push("--sup-reset-hotkeys");
        }
        let Ok(res) = self.run_helper(&args, None) else {
            return false;
        };
        let Ok(spec) = serde_json::from_value::<CommandSpec>(res["command"].clone()) else {
            return false;
        };
        if let Some(dir) = res.get("cleanup_dir").and_then(|v| v.as_str()) {
            self.plan.cleanup_paths.push(CleanupPath {
                path: dir.to_string(),
                require_managed_marker: false,
            });
        }
        let Ok(mut cand) = spawn_spec(&spec) else {
            return false;
        };
        thread::sleep(Duration::from_millis(500));
        if cand.try_wait().ok().flatten().is_some() {
            return false;
        }
        self.fallback = true;
        self.panel = cand;
        true
    }
}

fn compositor_gone(live: Option<&LivePlan>) -> bool {
    let Some(l) = live else {
        return false;
    };
    !l.wayland_socket.is_empty() && UnixStream::connect(&l.wayland_socket).is_err()
}

pub fn run(plan_path: &Path) -> Result<i32, String> {
    let plan = load_plan(plan_path)?;
    let _ = fs::remove_file(plan_path);

    let mut mask: libc::sigset_t = unsafe { std::mem::zeroed() };
    unsafe {
        libc::sigemptyset(&mut mask);
        libc::sigaddset(&mut mask, libc::SIGTERM);
        libc::sigaddset(&mut mask, libc::SIGINT);
        libc::sigaddset(&mut mask, libc::SIGCHLD);
        if libc::sigprocmask(libc::SIG_BLOCK, &mask, std::ptr::null_mut()) != 0 {
            return Err("sigprocmask failed".into());
        }
    }
    let sfd_raw = unsafe { libc::signalfd(-1, &mask, libc::SFD_NONBLOCK | libc::SFD_CLOEXEC) };
    if sfd_raw < 0 {
        return Err("signalfd failed".into());
    }
    let sfd = unsafe { OwnedFd::from_raw_fd(sfd_raw) };

    let idle_guard = if let Some(spec) = plan.idle_guard.as_ref() {
        let mut child = spawn_spec(spec)?;
        thread::sleep(Duration::from_millis(30));
        if child.try_wait().ok().flatten().is_some() {
            return Err("Full Wayland session idle/lock watcher exited at startup".into());
        }
        Some(child)
    } else {
        None
    };

    let mut background = Vec::new();
    if let Some(acc) = plan.accessibility_registry.as_ref() {
        if let Ok(child) = spawn_spec(&CommandSpec {
            argv: acc.argv.clone(),
            env: BTreeMap::new(),
            cwd: None,
        }) {
            background.push(child);
            if let Some(busctl) = acc.busctl.as_deref() {
                let mut addr_cmd = Command::new(busctl);
                addr_cmd
                    .args([
                        "--user",
                        "call",
                        "org.a11y.Bus",
                        "/org/a11y/bus",
                        "org.a11y.Bus",
                        "GetAddress",
                    ])
                    .stdin(Stdio::null());
                unsafe { reset_child_signals(&mut addr_cmd) };
                if let Ok(out) = addr_cmd.output() {
                    let s = String::from_utf8_lossy(&out.stdout);
                    if let Some(start) = s.find('"') {
                        if let Some(end) = s[start + 1..].find('"') {
                            let addr = &s[start + 1..start + 1 + end];
                            for _ in 0..25 {
                                let mut b = Command::new(busctl);
                                b.args([
                                    &format!("--address={addr}"),
                                    "call",
                                    "org.freedesktop.DBus",
                                    "/org/freedesktop/DBus",
                                    "org.freedesktop.DBus",
                                    "NameHasOwner",
                                    "s",
                                    "org.a11y.atspi.Registry",
                                ])
                                .stdin(Stdio::null());
                                unsafe { reset_child_signals(&mut b) };
                                if b.output().is_ok_and(|o| {
                                    o.status.success()
                                        && String::from_utf8_lossy(&o.stdout).trim() == "b true"
                                }) {
                                    break;
                                }
                                thread::sleep(Duration::from_millis(20));
                            }
                        }
                    }
                }
            }
        }
    }

    let wallpaper = plan.wallpaper.as_ref().and_then(|s| spawn_spec(s).ok());
    let live_socket = plan
        .live
        .as_ref()
        .and_then(|l| LiveSocket::bind(Path::new(&l.socket_path)).ok());
    let panel = spawn_spec(&plan.panel)?;
    let mut panel_started_at = Instant::now();
    let mut panel_restarts: u32 = 0;

    let mut services = Vec::new();
    for spec in plan.optional_services.clone() {
        let await_bus = spec.await_bus_name.clone();
        let busctl = spec.busctl.clone();
        let svc = ManagedService::start(spec);
        if let (Some(bus_name), Some(busctl_bin)) = (await_bus, busctl) {
            if svc.process.is_some() {
                for _ in 0..25 {
                    let mut b = Command::new(&busctl_bin);
                    b.args(["--user", "get-name-owner", &bus_name])
                        .stdin(Stdio::null())
                        .stdout(Stdio::null())
                        .stderr(Stdio::null());
                    unsafe { reset_child_signals(&mut b) };
                    if b.status().is_ok_and(|s| s.success()) {
                        break;
                    }
                    thread::sleep(Duration::from_millis(20));
                }
            }
        }
        services.push(svc);
    }

    for spec in &plan.one_shot_children {
        if let Ok(child) = spawn_spec(spec) {
            background.push(child);
        }
    }

    let watcher_pids = Arc::new(Mutex::new(Vec::new()));
    if let Some(bcfg) = plan.battery_watch.clone() {
        supervisor_watchers::spawn_battery_watch(bcfg, Arc::clone(&watcher_pids));
    }
    if let Some(ucfg) = plan.udisks_watch.clone() {
        supervisor_watchers::spawn_udisks_watch(ucfg, Arc::clone(&watcher_pids));
    }

    let live_clone = plan.live.clone();
    let mut state = SupervisorState {
        plan,
        idle_guard,
        wallpaper,
        panel,
        services,
        background,
        watcher_pids,
        live: live_clone,
        fallback: false,
        shutting_down: false,
    };

    let mut auto_restore_attempted = false;
    let mut rescue_attempted = false;
    let mut exit_code = 0i32;
    let mut guard_started_at = Instant::now();
    let mut guard_restarts: u32 = 0;

    loop {
        if let Some(guard) = state.idle_guard.as_mut() {
            if let Some(status) = guard.try_wait().ok().flatten() {
                note_session_event(&format!("idle/lock watcher exited ({status})"));
                // One lost watcher must not cost the user every open window: bring it
                // back. Only a crash loop still ends the then unprotected session.
                let (retry, next) =
                    should_restart_same_panel(guard_restarts, guard_started_at.elapsed());
                if retry {
                    thread::sleep(PANEL_RESTART_BACKOFF);
                    if let Some(Ok(child)) = state.plan.idle_guard.as_ref().map(spawn_spec) {
                        *guard = child;
                        guard_started_at = Instant::now();
                        guard_restarts = next;
                        continue;
                    }
                }
                note_session_event("stopping: idle/lock watcher cannot be kept running");
                stop_process(&mut state.panel);
                exit_code = 1;
                break;
            }
        }
        if let Ok(Some(status)) = state.panel.try_wait() {
            let code = status.code().unwrap_or(1);
            for _ in 0..SHUTDOWN_GRACE_TICKS {
                if state.shutting_down || compositor_gone(state.live.as_ref()) {
                    break;
                }
                let mut siginfo: libc::signalfd_siginfo = unsafe { std::mem::zeroed() };
                while unsafe {
                    libc::read(
                        sfd.as_raw_fd(),
                        &mut siginfo as *mut _ as *mut _,
                        std::mem::size_of::<libc::signalfd_siginfo>(),
                    )
                } > 0
                {
                    if siginfo.ssi_signo == libc::SIGTERM as u32
                        || siginfo.ssi_signo == libc::SIGINT as u32
                    {
                        state.shutting_down = true;
                    }
                }
                if state.shutting_down {
                    break;
                }
                thread::sleep(SHUTDOWN_GRACE_STEP);
            }
            if state.shutting_down || compositor_gone(state.live.as_ref()) {
                note_session_event("session ended: labwc stopped (log out, --exit or crash)");
                exit_code = code;
                break;
            }
            note_session_event(&format!(
                "panel exited unexpectedly ({status}) while compositor is alive"
            ));
            if !state.fallback {
                let (retry, next_restarts) =
                    should_restart_same_panel(panel_restarts, panel_started_at.elapsed());
                if retry {
                    thread::sleep(PANEL_RESTART_BACKOFF);
                    if let Ok(respawned) = spawn_spec(&state.plan.panel) {
                        state.panel = respawned;
                        panel_started_at = Instant::now();
                        panel_restarts = next_restarts;
                        continue;
                    }
                }
            }
            if !auto_restore_attempted && state.live.as_ref().is_some_and(|l| l.previous.is_some())
            {
                auto_restore_attempted = true;
                let res = state.handle_live(LiveRequest {
                    action: "restore".into(),
                    recipe: None,
                    sha256: None,
                    expected: state.live.as_ref().map(|l| l.active.clone()),
                });
                if res.get("ok").and_then(|v| v.as_bool()).unwrap_or(false) {
                    panel_started_at = Instant::now();
                    continue;
                }
            }
            if !rescue_attempted {
                rescue_attempted = true;
                if state.rescue_panel() {
                    panel_started_at = Instant::now();
                    continue;
                }
            }
            exit_code = code;
            break;
        }

        for svc in &mut state.services {
            svc.check();
        }
        state
            .background
            .retain_mut(|c| c.try_wait().ok().flatten().is_none());

        let mut fds = vec![libc::pollfd {
            fd: sfd.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        }];
        if let Some(sock) = live_socket.as_ref() {
            fds.push(libc::pollfd {
                fd: sock.listener.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            });
        }
        let rc = unsafe { libc::poll(fds.as_mut_ptr(), fds.len() as libc::nfds_t, -1) };
        if rc < 0 {
            continue;
        }
        if (fds[0].revents & libc::POLLIN) != 0 {
            let mut siginfo: libc::signalfd_siginfo = unsafe { std::mem::zeroed() };
            while unsafe {
                libc::read(
                    sfd.as_raw_fd(),
                    &mut siginfo as *mut _ as *mut _,
                    std::mem::size_of::<libc::signalfd_siginfo>(),
                )
            } > 0
            {
                if siginfo.ssi_signo == libc::SIGTERM as u32
                    || siginfo.ssi_signo == libc::SIGINT as u32
                {
                    state.shutting_down = true;
                    exit_code = 128 + siginfo.ssi_signo as i32;
                    stop_process(&mut state.panel);
                }
            }
            if state.shutting_down {
                break;
            }
        }
        if fds.len() > 1 && (fds[1].revents & libc::POLLIN) != 0 {
            if let Some(sock) = live_socket.as_ref() {
                if let Ok((mut stream, _)) = sock.listener.accept() {
                    let _ = stream.set_nonblocking(false);
                    let _ = stream.set_read_timeout(Some(Duration::from_secs(3)));
                    let resp = if peer_uid(&stream) != Some(unsafe { libc::geteuid() }) {
                        serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": "permission_denied", "message": "RiceBowl control is owner-only"}})
                    } else {
                        let mut buf = [0u8; MAX_LIVE_MESSAGE + 1];
                        let n = stream.read(&mut buf).unwrap_or(0);
                        match parse_live_request(&buf[..n]) {
                            Ok(req) => state.handle_live(req),
                            Err((code, msg)) => {
                                serde_json::json!({"version": LIVE_VERSION, "ok": false, "error": {"code": code, "message": msg}})
                            }
                        }
                    };
                    let _ = stream.write_all(format!("{resp}\n").as_bytes());
                }
            }
        }
    }

    stop_process(&mut state.panel);
    if let Some(mut wp) = state.wallpaper.take() {
        stop_process(&mut wp);
    }
    if let Some(mut guard) = state.idle_guard.take() {
        stop_process(&mut guard);
    }
    for svc in state.services.iter_mut().rev() {
        if let Some(mut c) = svc.process.take() {
            stop_process(&mut c);
        }
    }
    for mut bg in state.background.drain(..).rev() {
        stop_process(&mut bg);
    }
    if let Ok(pids) = state.watcher_pids.lock() {
        for &pid in pids.iter() {
            unsafe { libc::kill(pid as libc::pid_t, libc::SIGTERM) };
        }
    }
    drop(live_socket);
    let runtime_dir = PathBuf::from(&state.plan.runtime_dir);
    for entry in &state.plan.cleanup_paths {
        cleanup_runtime_path(entry, &runtime_dir);
    }
    Ok(exit_code)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::DirBuilderExt;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn parse_live_request_validates_keys_and_actions() {
        assert!(parse_live_request(
            b"{\"action\":\"status\",\"recipe\":null,\"sha256\":null,\"expected\":null}\n"
        )
        .is_ok());
        assert!(parse_live_request(
            b"{\"action\":\"bogus\",\"recipe\":null,\"sha256\":null,\"expected\":null}\n"
        )
        .is_err());
        assert!(parse_live_request(b"{\"action\":\"status\"}\n").is_err());
        assert!(parse_live_request(
            b"{\"action\":\"status\",\"recipe\":null,\"sha256\":null,\"expected\":null}"
        )
        .is_err());
    }

    #[test]
    fn cleanup_runtime_path_requires_marker_and_private_dir() {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let rt = std::env::temp_dir().join(format!("rb-sup-rt-{nanos}"));
        fs::DirBuilder::new().mode(0o700).create(&rt).unwrap();
        let d1 = rt.join("ricebowl-labwc-1");
        fs::DirBuilder::new().mode(0o700).create(&d1).unwrap();
        cleanup_runtime_path(
            &CleanupPath {
                path: d1.to_string_lossy().into(),
                require_managed_marker: true,
            },
            &rt,
        );
        assert!(d1.exists());
        fs::write(d1.join(".ricebowl-managed"), b"").unwrap();
        cleanup_runtime_path(
            &CleanupPath {
                path: d1.to_string_lossy().into(),
                require_managed_marker: true,
            },
            &rt,
        );
        assert!(!d1.exists());
        let _ = fs::remove_dir_all(&rt);
    }

    #[test]
    fn should_restart_same_panel_bounds_crash_loops_and_resets_after_window() {
        assert_eq!(
            should_restart_same_panel(0, Duration::from_secs(1)),
            (true, 1)
        );
        assert_eq!(
            should_restart_same_panel(1, Duration::from_secs(2)),
            (true, 2)
        );
        assert_eq!(
            should_restart_same_panel(2, Duration::from_secs(3)),
            (true, 3)
        );
        assert_eq!(
            should_restart_same_panel(3, Duration::from_secs(3)),
            (false, 3)
        );
        assert_eq!(
            should_restart_same_panel(3, Duration::from_secs(15)),
            (true, 1)
        );
    }
}
