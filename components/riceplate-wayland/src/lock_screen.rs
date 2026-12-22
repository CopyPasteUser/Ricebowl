//! Lightweight native Wayland lockscreen (`ext-session-lock-v1`) matching SDDM per rice.

use std::collections::{HashMap, HashSet};
use std::env;
use std::ffi::{c_char, c_int, c_void, CStr, CString};
use std::fs::File;
use std::io::Write;
use std::os::fd::{AsRawFd, FromRawFd, RawFd};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::ptr;
use std::sync::{
    atomic::{AtomicBool, AtomicI32, Ordering},
    mpsc, Arc,
};
use std::thread;
use std::time::Duration;

use chrono::Local;
use smithay_client_toolkit::compositor::{CompositorHandler, CompositorState};
use smithay_client_toolkit::output::{OutputHandler, OutputState};
use smithay_client_toolkit::registry::{ProvidesRegistryState, RegistryState};
use smithay_client_toolkit::registry_handlers;
use smithay_client_toolkit::seat::keyboard::{
    KeyEvent, KeyboardHandler, Keysym, Modifiers, RawModifiers,
};
use smithay_client_toolkit::seat::pointer::{PointerEvent, PointerEventKind, PointerHandler};
use smithay_client_toolkit::seat::{Capability, SeatHandler, SeatState};
use smithay_client_toolkit::shm::slot::SlotPool;
use smithay_client_toolkit::shm::{Shm, ShmHandler};
use wayland_client::globals::registry_queue_init;
use wayland_client::protocol::{wl_keyboard, wl_output, wl_pointer, wl_seat, wl_shm, wl_surface};
use wayland_client::{delegate_noop, Connection, Dispatch, Proxy, QueueHandle};
use wayland_protocols::ext::session_lock::v1::client::{
    ext_session_lock_manager_v1::ExtSessionLockManagerV1,
    ext_session_lock_surface_v1::{self, ExtSessionLockSurfaceV1},
    ext_session_lock_v1::{self, ExtSessionLockV1},
};

use crate::recipe::PanelStyle;
use crate::ui_language::t;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum LockRecipe {
    Meridian,
    XpLuna,
    Win10,
    Phantom,
    Neutral,
}

impl LockRecipe {
    pub fn parse(raw: &str) -> Self {
        match raw.trim().to_ascii_lowercase().as_str() {
            "xp-luna" | crate::recipe::LEGACY_LUNA_RECIPE_ID | "luna" => Self::XpLuna,
            "meridian" => Self::Meridian,
            "win10" | "ten" => Self::Win10,
            "phantom" => Self::Phantom,
            _ => Self::Neutral,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LockArgs {
    pub recipe: LockRecipe,
    pub ready_fd: Option<RawFd>,
    pub wallpaper: Option<PathBuf>,
    pub avatar: Option<PathBuf>,
    pub check_only: bool,
}

pub fn parse_args(args: &[String]) -> Result<LockArgs, String> {
    let mut out = LockArgs {
        recipe: LockRecipe::Meridian,
        ready_fd: None,
        wallpaper: None,
        avatar: None,
        check_only: false,
    };
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--lock" => {}
            "--check" => out.check_only = true,
            "--recipe" => {
                i += 1;
                let val = args.get(i).ok_or("Missing value for --recipe")?;
                out.recipe = LockRecipe::parse(val);
            }
            "--ready-fd" => {
                i += 1;
                let val = args.get(i).ok_or("Missing value for --ready-fd")?;
                let fd: RawFd = val.parse().map_err(|_| "Invalid --ready-fd")?;
                out.ready_fd = Some(fd);
            }
            "--wallpaper" => {
                i += 1;
                let val = args.get(i).ok_or("Missing value for --wallpaper")?;
                out.wallpaper = Some(PathBuf::from(val));
            }
            "--avatar" => {
                i += 1;
                let val = args.get(i).ok_or("Missing value for --avatar")?;
                out.avatar = Some(PathBuf::from(val));
            }
            other => return Err(format!("Unsupported --lock argument: {other}")),
        }
        i += 1;
    }
    Ok(out)
}

#[derive(Debug)]
enum AuthMsg {
    Info(String),
    /// The fingerprint reader waits for a finger, or stopped doing so.
    Reader(bool),
    Error(String),
    Success,
    Failed(String),
}

struct LockSurface {
    wl_surface: wl_surface::WlSurface,
    lock_surface: ExtSessionLockSurfaceV1,
    pool: Option<SlotPool>,
    width: u32,
    height: u32,
    configured: bool,
    bg_cache: Vec<u8>,
    bg_dims: (u32, u32),
    /// Windows 10: whether the cached background is the sign-in page's.
    bg_sign_in: bool,
}

struct LockApp {
    registry_state: RegistryState,
    output_state: OutputState,
    seat_state: SeatState,
    compositor: CompositorState,
    shm: Shm,
    lock: Option<ExtSessionLockV1>,
    locked: bool,
    finished: bool,
    unlocked: bool,
    ready_fd: Option<RawFd>,
    recipe: LockRecipe,
    username: String,
    password: String,
    caps_lock: bool,
    reader: bool,
    authenticating: bool,
    status_msg: String,
    status_is_error: bool,
    wallpaper_path: Option<PathBuf>,
    avatar_rgba: Option<(u32, u32, Vec<u8>)>,
    surfaces: HashMap<u32, LockSurface>,
    locked_outputs: HashSet<u32>,
    keyboard: Option<wl_keyboard::WlKeyboard>,
    pointer: Option<wl_pointer::WlPointer>,
    pointer_pos: (f64, f64),
    pointer_surface_id: Option<u32>,
    auth_tx: mpsc::Sender<AuthMsg>,
    auth_rx: mpsc::Receiver<AuthMsg>,
    wake_write_fd: RawFd,
    style: PanelStyle,
    /// Windows 10: the clock page was dismissed and the password box is shown.
    sign_in: bool,
    /// Windows 10: wallpapers by surface size, decoded after the screen is locked.
    pictures: HashMap<(u32, u32), Option<Vec<u8>>>,
    picture_tx: mpsc::Sender<((u32, u32), Option<Vec<u8>>)>,
    picture_rx: mpsc::Receiver<((u32, u32), Option<Vec<u8>>)>,
}

impl LockApp {
    /// Windows 10 shows the password box only after a key or click.
    fn curtain(&self) -> bool {
        self.recipe == LockRecipe::Win10 && !self.sign_in
    }

    /// Locking never waits for the picture on Win10; Meridian loads synchronously
    /// once so its first frame never flashes a gradient or unblurred placeholder.
    fn request_picture(&mut self, size: (u32, u32)) {
        if self.recipe != LockRecipe::Win10 || self.pictures.contains_key(&size) {
            return;
        }
        let Some(path) = self.wallpaper_path.clone() else {
            return;
        };
        self.pictures.insert(size, None);
        let (tx, wake_fd) = (self.picture_tx.clone(), self.wake_write_fd);
        thread::spawn(move || {
            let mode = crate::wallpaper_layer::WallpaperMode::Fill;
            let picture =
                crate::wallpaper_layer::load_scaled_bgra(&path, mode, size.0, size.1).ok();
            let _ = tx.send((size, picture));
            wake_pipe(wake_fd);
        });
    }

    fn take_pictures(&mut self) {
        let mut changed = false;
        while let Ok((size, picture)) = self.picture_rx.try_recv() {
            changed |= picture.is_some();
            self.pictures.insert(size, picture);
            for surface in self.surfaces.values_mut() {
                if surface.bg_dims == size {
                    surface.bg_dims = (0, 0);
                }
            }
        }
        if changed {
            self.redraw_all();
        }
    }

    fn notify_ready(&mut self) {
        if self.locked && self.surfaces.values().any(|s| s.configured) {
            if let Some(fd) = self.ready_fd.take() {
                // SAFETY: caller passed a valid writable fd via --ready-fd.
                let mut f = unsafe { File::from_raw_fd(fd) };
                let _ = f.write_all(b"locked\n");
                let _ = f.flush();
            }
        }
    }

    fn start_auth(&mut self) {
        if self.authenticating {
            return;
        }
        self.authenticating = true;
        self.status_is_error = false;
        self.status_msg = t("Checking…").to_string();
        let pw = std::mem::take(&mut self.password);
        let user = self.username.clone();
        let tx = self.auth_tx.clone();
        let wake_fd = self.wake_write_fd;
        self.redraw_all();
        thread::spawn(move || {
            let result = pam_authenticate_user(&user, pw, &tx, wake_fd);
            let msg = match result {
                Ok(()) => AuthMsg::Success,
                Err(err) => AuthMsg::Failed(err),
            };
            let _ = tx.send(msg);
            wake_pipe(wake_fd);
        });
    }

    fn redraw_all(&mut self) {
        let now = Local::now();
        let clock_text = now.format("%a %-d. %b  %H:%M").to_string();
        let sizes: Vec<(u32, u32)> = self
            .surfaces
            .values()
            .filter(|surface| surface.configured && surface.width > 0 && surface.height > 0)
            .map(|surface| (surface.width, surface.height))
            .collect();
        for size in sizes {
            self.request_picture(size);
        }
        let ids: Vec<u32> = self.surfaces.keys().copied().collect();
        for id in ids {
            let Some(surf) = self.surfaces.get_mut(&id) else {
                continue;
            };
            if !surf.configured || surf.width == 0 || surf.height == 0 {
                continue;
            }
            let (w, h) = (surf.width, surf.height);
            if surf.bg_dims != (w, h)
                || surf.bg_cache.len() != (w * h * 4) as usize
                || surf.bg_sign_in != self.sign_in
            {
                if !self.pictures.contains_key(&(w, h))
                    && matches!(self.recipe, LockRecipe::Meridian | LockRecipe::Phantom)
                {
                    if let Some(path) = self.wallpaper_path.as_deref() {
                        let loaded = crate::wallpaper_layer::load_scaled_bgra(
                            path,
                            crate::wallpaper_layer::WallpaperMode::Fill,
                            w,
                            h,
                        )
                        .ok();
                        self.pictures.insert((w, h), loaded);
                    }
                }
                let picture_opt = self.pictures.get(&(w, h)).and_then(Option::as_ref);
                surf.bg_cache = match picture_opt {
                    Some(picture) => picture.clone(),
                    None => render_background(self.recipe, w, h, self.wallpaper_path.as_deref()),
                };
                if picture_opt.is_some()
                    && (self.sign_in
                        || matches!(self.recipe, LockRecipe::Meridian | LockRecipe::Phantom))
                {
                    // Meridian always shows the wallpaper blurred, like macOS.
                    crate::win10_lock::soften(&mut surf.bg_cache, w, h);
                }
                surf.bg_dims = (w, h);
                surf.bg_sign_in = self.sign_in;
            }
            if surf.pool.is_none() {
                if let Ok(pool) = SlotPool::new((w * h * 4 * 2) as usize, &self.shm) {
                    surf.pool = Some(pool);
                }
            }
            let Some(pool) = surf.pool.as_mut() else {
                continue;
            };
            let Ok((buffer, canvas)) =
                pool.create_buffer(w as i32, h as i32, (w * 4) as i32, wl_shm::Format::Argb8888)
            else {
                continue;
            };
            canvas.copy_from_slice(&surf.bg_cache);
            if matches!(
                self.recipe,
                LockRecipe::Win10 | LockRecipe::XpLuna | LockRecipe::Meridian | LockRecipe::Phantom
            ) {
                let page = crate::win10_lock::Page {
                    size: (w, h),
                    username: &self.username,
                    typed: self.password.chars().count(),
                    status: &self.status_msg,
                    alert: self.status_is_error,
                    caps_lock: self.caps_lock,
                    avatar: self.avatar_rgba.as_ref(),
                };
                if self.recipe == LockRecipe::XpLuna {
                    crate::luna_lock::paint(canvas, &page, self.reader, now, &self.style);
                } else if self.recipe == LockRecipe::Meridian {
                    crate::meridian_lock::paint(canvas, &page, self.reader, now, &self.style);
                } else if self.recipe == LockRecipe::Phantom {
                    crate::phantom_lock::paint(canvas, &page, now, &self.style);
                } else if self.sign_in {
                    crate::win10_lock::paint_sign_in(canvas, &page, &self.style);
                } else {
                    crate::win10_lock::paint_curtain(canvas, &page, now, &self.style);
                }
                surf.wl_surface.damage_buffer(0, 0, w as i32, h as i32);
                if buffer.attach_to(&surf.wl_surface).is_ok() {
                    surf.wl_surface.commit();
                }
                continue;
            }
            paint_foreground(
                canvas,
                w,
                h,
                &self.username,
                self.password.chars().count(),
                &clock_text,
                &self.status_msg,
                self.status_is_error,
                self.caps_lock,
                self.avatar_rgba.as_ref(),
                &self.style,
            );
            surf.wl_surface.damage_buffer(0, 0, w as i32, h as i32);
            if buffer.attach_to(&surf.wl_surface).is_ok() {
                surf.wl_surface.commit();
            }
        }
    }
}

/// A recipe with its interface font; without the font the built-in
/// pixel letters still show everything.
fn rice_style(recipe: &str) -> PanelStyle {
    let mut style = crate::recipe::load(recipe).expect("builtin recipe");
    if let Some(selection) = style.artwork.as_ref() {
        style.native_art = crate::style_art::load(selection, style.font_scale).ok();
    }
    style
}

/// Whether there still is a session that could be locked.
pub fn compositor_alive() -> bool {
    Connection::connect_to_env().is_ok()
}

pub fn run(args: &[String]) -> Result<(), String> {
    let parsed = parse_args(args)?;
    if parsed.check_only {
        return Ok(());
    }
    let conn = Connection::connect_to_env().map_err(|e| format!("Wayland connect: {e}"))?;
    let (globals, mut event_queue) =
        registry_queue_init(&conn).map_err(|e| format!("Wayland registry: {e}"))?;
    let qh = event_queue.handle();

    let compositor =
        CompositorState::bind(&globals, &qh).map_err(|e| format!("compositor: {e}"))?;
    let shm = Shm::bind(&globals, &qh).map_err(|e| format!("shm: {e}"))?;
    let lock_mgr = globals
        .bind::<ExtSessionLockManagerV1, _, _>(&qh, 1..=1, ())
        .map_err(|e| format!("ext_session_lock_manager_v1: {e}"))?;

    let mut pipe_fds = [0 as RawFd; 2];
    if unsafe { libc::pipe2(pipe_fds.as_mut_ptr(), libc::O_NONBLOCK | libc::O_CLOEXEC) } != 0 {
        return Err("pipe2 failed".into());
    }
    let (wake_read_fd, wake_write_fd) = (pipe_fds[0], pipe_fds[1]);
    let (auth_tx, auth_rx) = mpsc::channel();
    let (picture_tx, picture_rx) = mpsc::channel();
    let style = match parsed.recipe {
        LockRecipe::Win10 => rice_style("win10"),
        LockRecipe::XpLuna => rice_style(crate::recipe::LEGACY_LUNA_RECIPE_ID),
        LockRecipe::Meridian => rice_style("meridian"),
        LockRecipe::Phantom => rice_style("phantom"),
        _ => crate::recipe::load("classic").expect("builtin classic"),
    };

    let username = current_username();
    let avatar_rgba = load_avatar_rgba(parsed.avatar.as_deref(), &username);

    let mut state = LockApp {
        registry_state: RegistryState::new(&globals),
        output_state: OutputState::new(&globals, &qh),
        seat_state: SeatState::new(&globals, &qh),
        compositor,
        shm,
        lock: None,
        locked: false,
        finished: false,
        unlocked: false,
        ready_fd: parsed.ready_fd,
        recipe: parsed.recipe,
        username,
        password: String::new(),
        caps_lock: false,
        reader: false,
        authenticating: false,
        status_msg: String::new(),
        status_is_error: false,
        wallpaper_path: parsed.wallpaper,
        avatar_rgba,
        surfaces: HashMap::new(),
        locked_outputs: HashSet::new(),
        keyboard: None,
        pointer: None,
        pointer_pos: (0.0, 0.0),
        pointer_surface_id: None,
        auth_tx,
        auth_rx,
        wake_write_fd,
        style,
        sign_in: false,
        pictures: HashMap::new(),
        picture_tx,
        picture_rx,
    };

    let lock = lock_mgr.lock(&qh, ());
    state.lock = Some(lock.clone());

    event_queue
        .roundtrip(&mut state)
        .map_err(|e| format!("roundtrip: {e}"))?;

    for output in state.output_state.outputs() {
        let oid = output.id().protocol_id();
        if !state.locked_outputs.insert(oid) {
            continue;
        }
        let wl_surface = state.compositor.create_surface(&qh);
        let id = wl_surface.id().protocol_id();
        let lock_surface = lock.get_lock_surface(&wl_surface, &output, &qh, id);
        state.surfaces.insert(
            id,
            LockSurface {
                wl_surface,
                lock_surface,
                pool: None,
                width: 0,
                height: 0,
                configured: false,
                bg_cache: Vec::new(),
                bg_dims: (0, 0),
                bg_sign_in: false,
            },
        );
    }

    crate::trim_glibc_heap();

    let fprint_stop = Arc::new(AtomicBool::new(false));
    let fprint_pid = Arc::new(AtomicI32::new(0));
    let mut fprint_started = false;

    loop {
        let _ = event_queue.dispatch_pending(&mut state);
        if state.locked && !fprint_started {
            fprint_started = true;
            spawn_fprint_worker(
                state.username.clone(),
                Arc::clone(&fprint_stop),
                Arc::clone(&fprint_pid),
                state.auth_tx.clone(),
                wake_write_fd,
            );
        }
        state.take_pictures();
        while let Ok(msg) = state.auth_rx.try_recv() {
            match msg {
                AuthMsg::Info(s) => {
                    state.status_is_error = false;
                    state.status_msg = s;
                    state.redraw_all();
                }
                AuthMsg::Reader(ready) => {
                    if state.reader != ready {
                        state.reader = ready;
                        state.redraw_all();
                    }
                }
                AuthMsg::Error(s) => {
                    state.status_is_error = true;
                    state.status_msg = s;
                    state.redraw_all();
                }
                AuthMsg::Success => {
                    state.unlocked = true;
                    if let Some(l) = state.lock.take() {
                        l.unlock_and_destroy();
                    }
                    let _ = event_queue.roundtrip(&mut state);
                    break;
                }
                AuthMsg::Failed(err) => {
                    state.authenticating = false;
                    state.status_is_error = true;
                    state.status_msg = if err.is_empty() {
                        t("That did not work. Try again.").to_string()
                    } else {
                        err
                    };
                    state.redraw_all();
                }
            }
        }
        if state.unlocked {
            stop_fprint_worker(&fprint_stop, &fprint_pid);
            unsafe {
                libc::close(wake_read_fd);
                libc::close(wake_write_fd);
            }
            return Ok(());
        }
        if state.finished {
            stop_fprint_worker(&fprint_stop, &fprint_pid);
            unsafe {
                libc::close(wake_read_fd);
                libc::close(wake_write_fd);
            }
            return Err("Compositor finished session lock before unlock".into());
        }
        let _ = event_queue.flush();
        if let Some(guard) = event_queue.prepare_read() {
            let wl_fd = guard.connection_fd().as_raw_fd();
            let mut pfds = [
                libc::pollfd {
                    fd: wl_fd,
                    events: libc::POLLIN,
                    revents: 0,
                },
                libc::pollfd {
                    fd: wake_read_fd,
                    events: libc::POLLIN,
                    revents: 0,
                },
            ];
            let rc = unsafe { libc::poll(pfds.as_mut_ptr(), 2, 15_000) };
            if rc > 0 && (pfds[0].revents & libc::POLLIN) != 0 {
                let _ = guard.read();
            } else {
                drop(guard);
            }
            if pfds[1].revents & libc::POLLIN != 0 {
                let mut buf = [0u8; 64];
                unsafe {
                    libc::read(wake_read_fd, buf.as_mut_ptr().cast(), buf.len());
                }
            }
            if rc == 0 {
                state.redraw_all();
            }
        }
    }
}

fn wake_pipe(fd: RawFd) {
    let b = [1u8; 1];
    unsafe {
        libc::write(fd, b.as_ptr().cast(), 1);
    }
}

fn current_username() -> String {
    env::var("USER").unwrap_or_else(|_| String::from("user"))
}

pub(crate) fn load_avatar_rgba(explicit: Option<&Path>, user: &str) -> Option<(u32, u32, Vec<u8>)> {
    let mut candidates = Vec::new();
    if let Some(p) = explicit {
        candidates.push(p.to_path_buf());
    }
    if let Some(home) = env::var_os("HOME") {
        let h = PathBuf::from(home);
        candidates.push(h.join(".face"));
        candidates.push(h.join(".face.icon"));
    }
    candidates.push(PathBuf::from(format!(
        "/var/lib/AccountsService/icons/{user}"
    )));
    candidates.push(PathBuf::from(format!(
        "/usr/share/sddm/faces/{user}.face.icon"
    )));

    for path in candidates {
        if let Ok(file) = File::open(&path) {
            let decoder = png::Decoder::new(file);
            if let Ok(mut reader) = decoder.read_info() {
                let mut buf = vec![0u8; reader.output_buffer_size()];
                if let Ok(info) = reader.next_frame(&mut buf) {
                    let w = info.width;
                    let h = info.height;
                    let rgba = match info.color_type {
                        png::ColorType::Rgba => buf[..info.buffer_size()].to_vec(),
                        png::ColorType::Rgb => {
                            let mut out = Vec::with_capacity((w * h * 4) as usize);
                            for c in buf[..info.buffer_size()].chunks_exact(3) {
                                out.extend_from_slice(&[c[0], c[1], c[2], 255]);
                            }
                            out
                        }
                        _ => continue,
                    };
                    return Some((w, h, rgba));
                }
            }
        }
    }
    None
}

fn render_background(recipe: LockRecipe, w: u32, h: u32, wallpaper: Option<&Path>) -> Vec<u8> {
    let mut buf = vec![0u8; (w * h * 4) as usize];
    match recipe {
        LockRecipe::Meridian => {
            if let Some(path) = wallpaper {
                if let Ok(file) = File::open(path) {
                    let decoder = png::Decoder::new(file);
                    if let Ok(mut reader) = decoder.read_info() {
                        let mut raw = vec![0u8; reader.output_buffer_size()];
                        if let Ok(info) = reader.next_frame(&mut raw) {
                            let sw = info.width.max(1);
                            let sh = info.height.max(1);
                            let bpp = match info.color_type {
                                png::ColorType::Rgba => 4,
                                png::ColorType::Rgb => 3,
                                _ => 0,
                            };
                            if bpp > 0 {
                                for y in 0..h {
                                    let sy = ((y as u64 * sh as u64) / h as u64) as usize;
                                    for x in 0..w {
                                        let sx = ((x as u64 * sw as u64) / w as u64) as usize;
                                        let si = (sy * sw as usize + sx) * bpp;
                                        let di = ((y * w + x) * 4) as usize;
                                        // Dark scrim (#440d121c) blended over wallpaper
                                        let r = (raw[si] as u32 * 187 + 13 * 68) / 255;
                                        let g = (raw[si + 1] as u32 * 187 + 18 * 68) / 255;
                                        let b = (raw[si + 2] as u32 * 187 + 28 * 68) / 255;
                                        buf[di] = b as u8;
                                        buf[di + 1] = g as u8;
                                        buf[di + 2] = r as u8;
                                        buf[di + 3] = 255;
                                    }
                                }
                                return buf;
                            }
                        }
                    }
                }
            }
            fill_vertical_gradient(&mut buf, w, h, (0x14, 0x1c, 0x2a), (0x0c, 0x10, 0x18));
        }
        LockRecipe::XpLuna => return crate::luna_lock::background(w, h),
        LockRecipe::Win10 => {
            fill_vertical_gradient(&mut buf, w, h, (0x0a, 0x12, 0x22), (0x0d, 0x1b, 0x33));
            let accent = crate::win10_taskbar::Win10Prefs::load_default().accent_argb();
            if h > 3 {
                fill_rect(&mut buf, w, h, 0, h - 3, w, 3, accent);
            }
        }
        LockRecipe::Phantom => {
            fill_vertical_gradient(&mut buf, w, h, (0x0a, 0x0a, 0x0c), (0x24, 0x05, 0x0a));
            // Bold diagonal crimson slash across the lockscreen backdrop
            for y in 0..h {
                let x_start = ((w as u64 * 25 / 100) as i64 - (y as i64 * 14 / 100)).max(0) as u32;
                let x_end = ((w as u64 * 78 / 100) as i64 - (y as i64 * 14 / 100)).max(0) as u32;
                if x_end > x_start {
                    fill_rect(&mut buf, w, h, x_start, y, x_end - x_start, 1, 0xff9b_0612);
                    fill_rect(
                        &mut buf,
                        w,
                        h,
                        x_start,
                        y,
                        6.min(w.saturating_sub(x_start)),
                        1,
                        0xffff_ffff,
                    );
                }
            }
        }
        LockRecipe::Neutral => {
            fill_vertical_gradient(&mut buf, w, h, (0x0f, 0x14, 0x1e), (0x0c, 0x10, 0x18));
        }
    }
    buf
}

fn fill_vertical_gradient(buf: &mut [u8], w: u32, h: u32, top: (u8, u8, u8), bot: (u8, u8, u8)) {
    let denom = h.saturating_sub(1).max(1) as f32;
    for y in 0..h {
        let t = y as f32 / denom;
        let r = (top.0 as f32 * (1.0 - t) + bot.0 as f32 * t) as u8;
        let g = (top.1 as f32 * (1.0 - t) + bot.1 as f32 * t) as u8;
        let b = (top.2 as f32 * (1.0 - t) + bot.2 as f32 * t) as u8;
        let px = [b, g, r, 255];
        let row_start = (y * w * 4) as usize;
        for chunk in buf[row_start..row_start + (w * 4) as usize].chunks_exact_mut(4) {
            chunk.copy_from_slice(&px);
        }
    }
}

fn fill_rect(buf: &mut [u8], bw: u32, bh: u32, x: u32, y: u32, w: u32, h: u32, argb: u32) {
    let a = (argb >> 24) & 0xff;
    let r = (argb >> 16) & 0xff;
    let g = (argb >> 8) & 0xff;
    let b = argb & 0xff;
    let x1 = (x + w).min(bw);
    let y1 = (y + h).min(bh);
    for py in y.min(bh)..y1 {
        for px in x.min(bw)..x1 {
            let idx = ((py * bw + px) * 4) as usize;
            if a == 255 {
                buf[idx] = b as u8;
                buf[idx + 1] = g as u8;
                buf[idx + 2] = r as u8;
                buf[idx + 3] = 255;
            } else if a > 0 {
                let inv = 255 - a;
                buf[idx] = ((buf[idx] as u32 * inv + b * a) / 255) as u8;
                buf[idx + 1] = ((buf[idx + 1] as u32 * inv + g * a) / 255) as u8;
                buf[idx + 2] = ((buf[idx + 2] as u32 * inv + r * a) / 255) as u8;
                buf[idx + 3] = 255;
            }
        }
    }
}

fn fill_rounded_rect(
    buf: &mut [u8],
    bw: u32,
    bh: u32,
    x: u32,
    y: u32,
    w: u32,
    h: u32,
    radius: u32,
    argb: u32,
) {
    let r = radius.min(w / 2).min(h / 2) as i32;
    let a = (argb >> 24) & 0xff;
    let cr = (argb >> 16) & 0xff;
    let cg = (argb >> 8) & 0xff;
    let cb = argb & 0xff;
    for py in y..(y + h).min(bh) {
        for px in x..(x + w).min(bw) {
            let lx = (px - x) as i32;
            let ly = (py - y) as i32;
            let dx = if lx < r {
                r - lx
            } else if lx >= w as i32 - r {
                lx - (w as i32 - r - 1)
            } else {
                0
            };
            let dy = if ly < r {
                r - ly
            } else if ly >= h as i32 - r {
                ly - (h as i32 - r - 1)
            } else {
                0
            };
            if dx * dx + dy * dy <= r * r {
                let idx = ((py * bw + px) * 4) as usize;
                let inv = 255 - a;
                buf[idx] = ((buf[idx] as u32 * inv + cb * a) / 255) as u8;
                buf[idx + 1] = ((buf[idx + 1] as u32 * inv + cg * a) / 255) as u8;
                buf[idx + 2] = ((buf[idx + 2] as u32 * inv + cr * a) / 255) as u8;
                buf[idx + 3] = 255;
            }
        }
    }
}

pub(crate) fn blit_avatar(
    buf: &mut [u8],
    bw: u32,
    bh: u32,
    x: u32,
    y: u32,
    size: u32,
    circular: bool,
    avatar: &(u32, u32, Vec<u8>),
) {
    let (aw, ah, ref pixels) = *avatar;
    if aw == 0 || ah == 0 {
        return;
    }
    let r = (size as f32) * 0.5;
    for dy in 0..size {
        for dx in 0..size {
            if circular {
                let cx = dx as f32 + 0.5 - r;
                let cy = dy as f32 + 0.5 - r;
                if cx * cx + cy * cy > r * r {
                    continue;
                }
            }
            let px = x + dx;
            let py = y + dy;
            if px >= bw || py >= bh {
                continue;
            }
            let sx = (dx * aw / size).min(aw - 1);
            let sy = (dy * ah / size).min(ah - 1);
            let si = ((sy * aw + sx) * 4) as usize;
            let a = pixels[si + 3] as u32;
            if a == 0 {
                continue;
            }
            let di = ((py * bw + px) * 4) as usize;
            let inv = 255 - a;
            buf[di] = ((buf[di] as u32 * inv + pixels[si + 2] as u32 * a) / 255) as u8;
            buf[di + 1] = ((buf[di + 1] as u32 * inv + pixels[si + 1] as u32 * a) / 255) as u8;
            buf[di + 2] = ((buf[di + 2] as u32 * inv + pixels[si] as u32 * a) / 255) as u8;
            buf[di + 3] = 255;
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn paint_foreground(
    buf: &mut [u8],
    w: u32,
    h: u32,
    username: &str,
    pw_len: usize,
    clock_text: &str,
    status_msg: &str,
    status_is_error: bool,
    caps_lock: bool,
    avatar: Option<&(u32, u32, Vec<u8>)>,
    style: &PanelStyle,
) {
    // Top-right clock pill
    let cw = crate::rice_text_width(clock_text, style) + 24;
    let cx = w.saturating_sub(cw + 18);
    let pill_color = 0x5516_1b24;
    fill_rounded_rect(buf, w, h, cx, 18, cw, 28, 14, pill_color);
    crate::draw_rice_text(buf, w, h, cx + 12, 24, clock_text, 0xffee_f2f7, style);

    // Meridian / Neutral centered card
    let cx_mid = w / 2;
    let cy_mid = h / 2;
    let av_x = cx_mid.saturating_sub(48);
    let av_y = cy_mid.saturating_sub(118);
    fill_rounded_rect(buf, w, h, av_x, av_y, 96, 96, 48, 0x6623_2b38);
    if let Some(av) = avatar {
        blit_avatar(buf, w, h, av_x + 2, av_y + 2, 92, true, av);
    } else {
        let init = username
            .chars()
            .next()
            .unwrap_or('S')
            .to_uppercase()
            .to_string();
        crate::draw_rice_text(
            buf,
            w,
            h,
            cx_mid.saturating_sub(6),
            av_y + 38,
            &init,
            0xffff_ffff,
            style,
        );
    }
    let nw = crate::rice_text_width(username, style);
    crate::draw_rice_text(
        buf,
        w,
        h,
        cx_mid.saturating_sub(nw / 2),
        av_y + 108,
        username,
        0xffff_ffff,
        style,
    );

    let px = cx_mid.saturating_sub(134);
    let py = av_y + 140;
    fill_rounded_rect(buf, w, h, px, py, 268, 40, 20, 0x551c_222d);
    if pw_len == 0 {
        crate::draw_rice_text(
            buf,
            w,
            h,
            px + 16,
            py + 12,
            t("Type your password"),
            0x88ee_f2f7,
            style,
        );
    } else {
        let dots = "•".repeat(pw_len.min(26));
        crate::draw_rice_text(buf, w, h, px + 16, py + 12, &dots, 0xffff_ffff, style);
    }
    fill_rounded_rect(buf, w, h, px + 233, py + 5, 30, 30, 15, 0x33ff_ffff);
    crate::draw_rice_text(buf, w, h, px + 242, py + 12, "→", 0xffff_ffff, style);

    let hint = if !status_msg.is_empty() {
        status_msg
    } else if caps_lock {
        t("Caps Lock is on")
    } else {
        t("Type your password or use your finger")
    };
    let hint_color = if status_is_error || caps_lock {
        0xffff_d166
    } else {
        0xffb8_c4d4
    };
    let hw = crate::rice_text_width(hint, style);
    crate::draw_rice_text(
        buf,
        w,
        h,
        cx_mid.saturating_sub(hw / 2),
        py + 52,
        hint,
        hint_color,
        style,
    );
}

fn stop_fprint_worker(stop: &AtomicBool, child_pid: &AtomicI32) {
    stop.store(true, Ordering::SeqCst);
    let pid = child_pid.swap(0, Ordering::SeqCst);
    if pid > 0 {
        unsafe {
            libc::kill(pid, libc::SIGTERM);
        }
    }
}

fn sleep_interruptible(stop: &AtomicBool, total_ms: u64) {
    let mut elapsed = 0u64;
    while elapsed < total_ms && !stop.load(Ordering::Relaxed) {
        thread::sleep(Duration::from_millis(100));
        elapsed += 100;
    }
}

fn fprintd_verify_path() -> Option<&'static Path> {
    [
        "/usr/bin/fprintd-verify",
        "/usr/local/bin/fprintd-verify",
        "/bin/fprintd-verify",
    ]
    .into_iter()
    .map(Path::new)
    .find(|path| path.is_file())
}

fn spawn_fprint_worker(
    username: String,
    stop: Arc<AtomicBool>,
    child_pid: Arc<AtomicI32>,
    tx: mpsc::Sender<AuthMsg>,
    wake_fd: RawFd,
) {
    let Some(verify_bin) = fprintd_verify_path() else {
        return;
    };
    if env::var("RICEBOWL_LOCK_NO_FPRINT").as_deref() == Ok("1") {
        return;
    }
    thread::spawn(move || {
        let mut failures = 0u32;
        let ready = |ready: bool| {
            let _ = tx.send(AuthMsg::Reader(ready));
            wake_pipe(wake_fd);
        };
        while !stop.load(Ordering::Relaxed) {
            let child = Command::new(verify_bin)
                .arg(&username)
                .stdin(Stdio::null())
                .stdout(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn();
            let output = child.and_then(|mut child| {
                child_pid.store(child.id() as i32, Ordering::SeqCst);
                // It ends at once without a working reader; one that is still
                // there after a moment is waiting for a finger.
                let mut waiting = true;
                for _ in 0..9 {
                    sleep_interruptible(&stop, 100);
                    waiting = matches!(child.try_wait(), Ok(None));
                    if !waiting {
                        break;
                    }
                }
                if waiting {
                    ready(true);
                }
                child.wait_with_output()
            });
            child_pid.store(0, Ordering::SeqCst);
            if stop.load(Ordering::Relaxed) {
                break;
            }
            if let Ok(output) = output {
                let stdout = String::from_utf8_lossy(&output.stdout);
                let stderr = String::from_utf8_lossy(&output.stderr);
                if output.status.success() && stdout.contains("verify-match") {
                    stop.store(true, Ordering::Relaxed);
                    let _ = tx.send(AuthMsg::Success);
                    wake_pipe(wake_fd);
                    break;
                }
                if stdout.contains("verify-no-match") {
                    failures = 0;
                    let message = t("Fingerprint not recognized").to_string();
                    let _ = tx.send(AuthMsg::Error(message));
                    wake_pipe(wake_fd);
                    sleep_interruptible(&stop, 400);
                    continue;
                }
                if stdout.contains("no fingers enrolled") || stderr.contains("no fingers enrolled")
                {
                    ready(false);
                    break;
                }
            }
            // After standby the reader needs a moment to come back, and its
            // service may come back much later: keep asking, but rarely.
            ready(false);
            failures += 1;
            sleep_interruptible(&stop, if failures < 15 { 2000 } else { 10_000 });
        }
    });
}

// --- PAM via dlopen(libpam.so.0) ---

#[repr(C)]
struct PamMessage {
    msg_style: c_int,
    msg: *const c_char,
}

#[repr(C)]
struct PamResponse {
    resp: *mut c_char,
    resp_retcode: c_int,
}

#[repr(C)]
struct PamConv {
    conv: Option<
        unsafe extern "C" fn(
            num_msg: c_int,
            msg: *mut *const PamMessage,
            resp: *mut *mut PamResponse,
            appdata_ptr: *mut c_void,
        ) -> c_int,
    >,
    appdata_ptr: *mut c_void,
}

struct PamConvState {
    password: CString,
    tx: mpsc::Sender<AuthMsg>,
    wake_fd: RawFd,
}

unsafe extern "C" fn pam_conv_cb(
    num_msg: c_int,
    msg: *mut *const PamMessage,
    resp: *mut *mut PamResponse,
    appdata_ptr: *mut c_void,
) -> c_int {
    if num_msg <= 0 || appdata_ptr.is_null() {
        return 19; // PAM_CONV_ERR
    }
    let state = &*(appdata_ptr as *const PamConvState);
    let arr =
        libc::calloc(num_msg as usize, std::mem::size_of::<PamResponse>()) as *mut PamResponse;
    if arr.is_null() {
        return 19;
    }
    for i in 0..num_msg as isize {
        let m = &*(*msg.offset(i));
        match m.msg_style {
            1 | 2 => {
                // PAM_PROMPT_ECHO_OFF (1) / PAM_PROMPT_ECHO_ON (2)
                let dup = libc::strdup(state.password.as_ptr());
                (*arr.offset(i)).resp = dup;
                (*arr.offset(i)).resp_retcode = 0;
            }
            3 => {
                // PAM_ERROR_MSG
                if !m.msg.is_null() {
                    let s = CStr::from_ptr(m.msg).to_string_lossy().into_owned();
                    let _ = state.tx.send(AuthMsg::Error(s));
                    wake_pipe(state.wake_fd);
                }
            }
            4 => {
                // PAM_TEXT_INFO
                if !m.msg.is_null() {
                    let s = CStr::from_ptr(m.msg).to_string_lossy().into_owned();
                    let _ = state.tx.send(AuthMsg::Info(s));
                    wake_pipe(state.wake_fd);
                }
            }
            _ => {}
        }
    }
    *resp = arr;
    0 // PAM_SUCCESS
}

pub fn select_pam_service() -> String {
    if let Ok(s) = env::var("RICEBOWL_LOCK_PAM_SERVICE") {
        if !s.trim().is_empty() {
            return s;
        }
    }
    if Path::new("/etc/pam.d/sddm").exists() {
        return String::from("sddm");
    }
    if Path::new("/etc/pam.d/swaylock").exists() {
        return String::from("swaylock");
    }
    String::from("login")
}

fn pam_authenticate_user(
    user: &str,
    mut password: String,
    tx: &mpsc::Sender<AuthMsg>,
    wake_fd: RawFd,
) -> Result<(), String> {
    let lib_name = CString::new("libpam.so.0").unwrap();
    let handle = unsafe { libc::dlopen(lib_name.as_ptr(), libc::RTLD_LAZY) };
    if handle.is_null() {
        zeroize_string(&mut password);
        return Err(String::from("libpam.so.0 nicht verfügbar"));
    }
    type PamStartFn = unsafe extern "C" fn(
        *const c_char,
        *const c_char,
        *const PamConv,
        *mut *mut c_void,
    ) -> c_int;
    type PamAuthFn = unsafe extern "C" fn(*mut c_void, c_int) -> c_int;
    type PamEndFn = unsafe extern "C" fn(*mut c_void, c_int) -> c_int;

    let pam_start: PamStartFn =
        unsafe { std::mem::transmute(libc::dlsym(handle, c"pam_start".as_ptr())) };
    let pam_authenticate: PamAuthFn =
        unsafe { std::mem::transmute(libc::dlsym(handle, c"pam_authenticate".as_ptr())) };
    let pam_end: PamEndFn =
        unsafe { std::mem::transmute(libc::dlsym(handle, c"pam_end".as_ptr())) };

    let c_pw = CString::new(password.as_bytes()).unwrap_or_else(|_| CString::new("").unwrap());
    zeroize_string(&mut password);

    let mut conv_state = Box::new(PamConvState {
        password: c_pw,
        tx: tx.clone(),
        wake_fd,
    });
    let conv = PamConv {
        conv: Some(pam_conv_cb),
        appdata_ptr: (&mut *conv_state as *mut PamConvState).cast(),
    };
    let service = CString::new(select_pam_service()).unwrap();
    let c_user = CString::new(user).unwrap();
    let mut pamh: *mut c_void = ptr::null_mut();

    let rc = unsafe { pam_start(service.as_ptr(), c_user.as_ptr(), &conv, &mut pamh) };
    if rc != 0 || pamh.is_null() {
        unsafe { libc::dlclose(handle) };
        return Err(t("That did not work. Try again.").to_string());
    }
    let auth_rc = unsafe { pam_authenticate(pamh, 0) };
    unsafe {
        pam_end(pamh, auth_rc);
        libc::dlclose(handle);
    }
    if auth_rc == 0 {
        Ok(())
    } else {
        Err(t("That did not work. Try again.").to_string())
    }
}

fn zeroize_string(s: &mut String) {
    // SAFETY: overwrite UTF-8 buffer with zeros before clearing.
    unsafe {
        for b in s.as_bytes_mut() {
            ptr::write_volatile(b, 0);
        }
    }
    s.clear();
}

// --- Wayland / SCTK handlers ---

impl CompositorHandler for LockApp {
    fn scale_factor_changed(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_surface::WlSurface,
        _: i32,
    ) {
    }
    fn transform_changed(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_surface::WlSurface,
        _: wl_output::Transform,
    ) {
    }
    fn frame(&mut self, _: &Connection, _: &QueueHandle<Self>, _: &wl_surface::WlSurface, _: u32) {}
    fn surface_enter(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_surface::WlSurface,
        _: &wl_output::WlOutput,
    ) {
    }
    fn surface_leave(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_surface::WlSurface,
        _: &wl_output::WlOutput,
    ) {
    }
}

impl OutputHandler for LockApp {
    fn output_state(&mut self) -> &mut OutputState {
        &mut self.output_state
    }
    fn new_output(&mut self, _: &Connection, qh: &QueueHandle<Self>, output: wl_output::WlOutput) {
        if let Some(lock) = self.lock.as_ref() {
            let oid = output.id().protocol_id();
            if !self.locked_outputs.insert(oid) {
                return;
            }
            let wl_surface = self.compositor.create_surface(qh);
            let id = wl_surface.id().protocol_id();
            let lock_surface = lock.get_lock_surface(&wl_surface, &output, qh, id);
            self.surfaces.insert(
                id,
                LockSurface {
                    wl_surface,
                    lock_surface,
                    pool: None,
                    width: 0,
                    height: 0,
                    configured: false,
                    bg_cache: Vec::new(),
                    bg_dims: (0, 0),
                    bg_sign_in: false,
                },
            );
        }
    }
    fn update_output(&mut self, _: &Connection, _: &QueueHandle<Self>, _: wl_output::WlOutput) {}
    fn output_destroyed(&mut self, _: &Connection, _: &QueueHandle<Self>, _: wl_output::WlOutput) {}
}

impl SeatHandler for LockApp {
    fn seat_state(&mut self) -> &mut SeatState {
        &mut self.seat_state
    }
    fn new_seat(&mut self, _: &Connection, _: &QueueHandle<Self>, _: wl_seat::WlSeat) {}
    fn new_capability(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        seat: wl_seat::WlSeat,
        cap: Capability,
    ) {
        if cap == Capability::Keyboard && self.keyboard.is_none() {
            self.keyboard = self.seat_state.get_keyboard(qh, &seat, None).ok();
        }
        if cap == Capability::Pointer && self.pointer.is_none() {
            self.pointer = self.seat_state.get_pointer(qh, &seat).ok();
        }
    }
    fn remove_capability(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: wl_seat::WlSeat,
        cap: Capability,
    ) {
        if cap == Capability::Keyboard {
            if let Some(kb) = self.keyboard.take() {
                kb.release();
            }
        }
        if cap == Capability::Pointer {
            if let Some(p) = self.pointer.take() {
                p.release();
            }
        }
    }
    fn remove_seat(&mut self, _: &Connection, _: &QueueHandle<Self>, _: wl_seat::WlSeat) {}
}

impl KeyboardHandler for LockApp {
    fn enter(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_keyboard::WlKeyboard,
        _: &wl_surface::WlSurface,
        _: u32,
        _: &[u32],
        _: &[Keysym],
    ) {
    }
    fn leave(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_keyboard::WlKeyboard,
        _: &wl_surface::WlSurface,
        _: u32,
    ) {
    }
    fn press_key(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_keyboard::WlKeyboard,
        _: u32,
        event: KeyEvent,
    ) {
        if self.authenticating {
            return;
        }
        if self.curtain() {
            // Any key lifts the clock page; a printable one already counts.
            let typed = event.utf8.filter(|text| {
                event.keysym != Keysym::space && !text.chars().any(char::is_control)
            });
            let modifier =
                typed.as_deref().unwrap_or_default().is_empty() && event.keysym.is_modifier_key();
            if !modifier {
                self.password.push_str(&typed.unwrap_or_default());
                self.sign_in = true;
                self.redraw_all();
            }
            return;
        }
        match event.keysym {
            Keysym::Return | Keysym::KP_Enter => {
                self.start_auth();
            }
            Keysym::BackSpace => {
                self.password.pop();
                self.redraw_all();
            }
            Keysym::Escape => {
                zeroize_string(&mut self.password);
                self.status_msg.clear();
                self.sign_in = false;
                self.redraw_all();
            }
            _ => {
                if let Some(txt) = event.utf8 {
                    for ch in txt.chars() {
                        if !ch.is_control() && self.password.len() < 256 {
                            self.password.push(ch);
                        }
                    }
                    self.redraw_all();
                }
            }
        }
    }
    fn release_key(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_keyboard::WlKeyboard,
        _: u32,
        _: KeyEvent,
    ) {
    }
    fn update_modifiers(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_keyboard::WlKeyboard,
        _: u32,
        mods: Modifiers,
        _: RawModifiers,
        _: u32,
    ) {
        if self.caps_lock != mods.caps_lock {
            self.caps_lock = mods.caps_lock;
            self.redraw_all();
        }
    }
    fn repeat_key(
        &mut self,
        conn: &Connection,
        qh: &QueueHandle<Self>,
        kb: &wl_keyboard::WlKeyboard,
        serial: u32,
        event: KeyEvent,
    ) {
        self.press_key(conn, qh, kb, serial, event);
    }
}

impl PointerHandler for LockApp {
    fn pointer_frame(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_pointer::WlPointer,
        events: &[PointerEvent],
    ) {
        for ev in events {
            match ev.kind {
                PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                    self.pointer_pos = ev.position;
                    self.pointer_surface_id = Some(ev.surface.id().protocol_id());
                }
                PointerEventKind::Press { button: 272, .. } if self.curtain() => {
                    self.sign_in = true;
                    self.redraw_all();
                }
                PointerEventKind::Press { button: 272, .. } => {
                    if let Some(id) = self.pointer_surface_id {
                        if let Some(s) = self.surfaces.get(&id) {
                            let (x, y) = (self.pointer_pos.0 as u32, self.pointer_pos.1 as u32);
                            let in_btn = if self.recipe == LockRecipe::Win10 {
                                let (x, y) = self.pointer_pos;
                                crate::win10_lock::submit_hit((s.width, s.height), x, y)
                            } else if self.recipe == LockRecipe::XpLuna {
                                let (x, y) = self.pointer_pos;
                                crate::luna_lock::submit_hit((s.width, s.height), x, y)
                            } else if self.recipe == LockRecipe::Meridian {
                                let (fx, fy, fw, fh) =
                                    crate::meridian_lock::field((s.width, s.height));
                                x >= fx + fw - fh && x < fx + fw && y >= fy && y < fy + fh
                            } else {
                                let px = (s.width / 2).saturating_sub(134);
                                let py = (s.height / 2).saturating_sub(118) + 140;
                                x >= px + 233 && x <= px + 263 && y >= py + 5 && y <= py + 35
                            };
                            if in_btn {
                                self.start_auth();
                            }
                        }
                    }
                }
                _ => {}
            }
        }
    }
}

impl ShmHandler for LockApp {
    fn shm_state(&mut self) -> &mut Shm {
        &mut self.shm
    }
}

impl ProvidesRegistryState for LockApp {
    fn registry(&mut self) -> &mut RegistryState {
        &mut self.registry_state
    }
    registry_handlers![OutputState, SeatState];
}

impl Dispatch<ExtSessionLockV1, ()> for LockApp {
    fn event(
        state: &mut Self,
        _: &ExtSessionLockV1,
        event: ext_session_lock_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            ext_session_lock_v1::Event::Locked => {
                state.locked = true;
                state.notify_ready();
            }
            ext_session_lock_v1::Event::Finished => {
                state.finished = true;
            }
            _ => {}
        }
    }
}

impl Dispatch<ExtSessionLockSurfaceV1, u32> for LockApp {
    fn event(
        state: &mut Self,
        proxy: &ExtSessionLockSurfaceV1,
        event: ext_session_lock_surface_v1::Event,
        id: &u32,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let ext_session_lock_surface_v1::Event::Configure {
            serial,
            width,
            height,
        } = event
        {
            proxy.ack_configure(serial);
            if let Some(surf) = state.surfaces.get_mut(id) {
                surf.width = width.max(1);
                surf.height = height.max(1);
                surf.configured = true;
            }
            state.redraw_all();
            state.notify_ready();
        }
    }
}

delegate_noop!(LockApp: ignore ExtSessionLockManagerV1);
smithay_client_toolkit::delegate_dispatch2!(LockApp);
smithay_client_toolkit::delegate_registry!(LockApp);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_args_supports_recipe_ready_fd_and_check() {
        let args = vec![
            "--lock".into(),
            "--recipe".into(),
            "xp-luna".into(),
            "--ready-fd".into(),
            "7".into(),
            "--check".into(),
        ];
        let parsed = parse_args(&args).unwrap();
        assert_eq!(parsed.recipe, LockRecipe::XpLuna);
        assert_eq!(parsed.ready_fd, Some(7));
        assert!(parsed.check_only);
    }

    #[test]
    fn render_modes_produce_distinct_non_empty_frames() {
        let style = crate::recipe::load("classic").expect("builtin classic");
        let m = render_background(LockRecipe::Meridian, 320, 200, None);
        let x = render_background(LockRecipe::XpLuna, 320, 200, None);
        let n = render_background(LockRecipe::Neutral, 320, 200, None);
        assert_ne!(m, x);
        assert_ne!(x, n);

        let mut fg = m.clone();
        paint_foreground(
            &mut fg,
            320,
            200,
            "simon",
            3,
            "Mo 15. Dez  18:00",
            "",
            false,
            false,
            None,
            &style,
        );
        assert_ne!(fg, m);
    }

    #[test]
    fn zeroize_clears_password() {
        let mut pw = String::from("secret123");
        zeroize_string(&mut pw);
        assert!(pw.is_empty());
    }
}
