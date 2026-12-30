use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};

use smithay_client_toolkit::compositor::{CompositorHandler, CompositorState, FrameCallbackData};
use smithay_client_toolkit::output::{OutputHandler, OutputState};
use smithay_client_toolkit::registry::{ProvidesRegistryState, RegistryState};
use smithay_client_toolkit::registry_handlers;
use smithay_client_toolkit::shell::wlr_layer::{
    Anchor, KeyboardInteractivity, Layer, LayerShell, LayerShellHandler, LayerSurface,
    LayerSurfaceConfigure,
};
use smithay_client_toolkit::shell::WaylandSurface;
use smithay_client_toolkit::shm::slot::SlotPool;
use smithay_client_toolkit::shm::{Shm, ShmHandler};
use wayland_client::globals::registry_queue_init;
use wayland_client::protocol::{wl_output, wl_shm, wl_surface};
use wayland_client::{Connection, Dispatch, QueueHandle};
use wayland_protocols::wp::viewporter::client::{
    wp_viewport::WpViewport, wp_viewporter::WpViewporter,
};

use crate::wallpaper_video::{is_video, Frame, Plan, Player};

const BUFFER_WIDTH: u32 = 1280;
const BUFFER_HEIGHT: u32 = 720;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WallpaperMode {
    Fill,
    Fit,
    Stretch,
    Center,
    Tile,
}

impl WallpaperMode {
    pub fn parse(raw: &str) -> Option<Self> {
        match raw.trim().to_ascii_lowercase().as_str() {
            "fill" => Some(Self::Fill),
            "fit" => Some(Self::Fit),
            "stretch" => Some(Self::Stretch),
            "center" => Some(Self::Center),
            "tile" => Some(Self::Tile),
            _ => None,
        }
    }
}

pub fn run(args: &[String]) -> Result<(), String> {
    if args.iter().any(|a| a == "--check") {
        return Ok(());
    }
    let (image_path, mode, video) = parse_args(args)?;
    let bgra = load_scaled_bgra(&image_path, mode, BUFFER_WIDTH, BUFFER_HEIGHT)?;

    let conn = Connection::connect_to_env().map_err(|e| format!("Wayland connect failed: {e}"))?;
    let (globals, mut event_queue) =
        registry_queue_init(&conn).map_err(|e| format!("Wayland registry init failed: {e}"))?;
    let qh = event_queue.handle();

    let compositor =
        CompositorState::bind(&globals, &qh).map_err(|e| format!("wl_compositor: {e}"))?;
    let layer_shell =
        LayerShell::bind(&globals, &qh).map_err(|e| format!("zwlr_layer_shell_v1: {e}"))?;
    let shm = Shm::bind(&globals, &qh).map_err(|e| format!("wl_shm: {e}"))?;
    let viewporter = globals
        .bind::<WpViewporter, _, _>(&qh, 1..=1, ())
        .map_err(|e| format!("wp_viewporter: {e}"))?;

    let mut pool = SlotPool::new((BUFFER_WIDTH * BUFFER_HEIGHT * 4) as usize, &shm)
        .map_err(|e| format!("SlotPool: {e}"))?;
    let (buffer, canvas) = pool
        .create_buffer(
            BUFFER_WIDTH as i32,
            BUFFER_HEIGHT as i32,
            (BUFFER_WIDTH * 4) as i32,
            wl_shm::Format::Xrgb8888,
        )
        .map_err(|e| format!("create_buffer: {e}"))?;
    canvas.copy_from_slice(&bgra);
    drop(bgra);
    crate::trim_glibc_heap();

    let mut state = WallpaperApp {
        registry_state: RegistryState::new(&globals),
        output_state: OutputState::new(&globals, &qh),
        compositor,
        layer_shell,
        shm,
        viewporter,
        pool,
        buffer,
        outputs: HashMap::new(),
        mode,
        overrides_stamp: None,
        overrides: HashMap::new(),
        own: HashMap::new(),
        video,
        players: HashMap::new(),
    };
    state.reload_overrides();

    event_queue
        .roundtrip(&mut state)
        .map_err(|e| format!("Wayland roundtrip failed: {e}"))?;
    state.sync_outputs(&qh);
    crate::trim_glibc_heap();

    use smithay_client_toolkit::reexports::{calloop, calloop_wayland_source};
    let mut events: calloop::EventLoop<WallpaperApp> =
        calloop::EventLoop::try_new().map_err(|e| format!("event loop: {e}"))?;
    calloop_wayland_source::WaylandSource::new(conn, event_queue)
        .insert(events.handle())
        .map_err(|e| format!("Wayland source: {e}"))?;
    loop {
        // One second is the poll for edited per-display choices; a playing
        // video asks for less.
        let wait = state.play(&qh).unwrap_or(Duration::from_secs(1));
        events
            .dispatch(wait.min(Duration::from_secs(1)), &mut state)
            .map_err(|e| format!("Wayland dispatch failed: {e}"))?;
        if state.reload_overrides() {
            state.sync_players();
            for entry in state.outputs.values() {
                state.draw_surface(entry);
            }
        }
    }
}

/// `{"DP-1": "/path/to/picture.jpg"}`: displays that show their own picture.
fn overrides_path() -> Option<PathBuf> {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .filter(|path| path.is_absolute())
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    Some(base.join("ricebowl").join("screen-wallpapers.json"))
}

fn parse_args(args: &[String]) -> Result<(PathBuf, WallpaperMode, Option<PathBuf>), String> {
    let mut image: Option<PathBuf> = None;
    let mut video: Option<PathBuf> = None;
    let mut mode = WallpaperMode::Fill;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--image" => {
                i += 1;
                let val = args.get(i).ok_or("--image requires a path")?;
                image = Some(PathBuf::from(val));
            }
            "--video" => {
                i += 1;
                let val = args.get(i).ok_or("--video requires a path")?;
                video = Some(PathBuf::from(val));
            }
            "--mode" => {
                i += 1;
                let val = args.get(i).ok_or("--mode requires a value")?;
                mode = WallpaperMode::parse(val)
                    .ok_or_else(|| format!("Unsupported wallpaper mode: {val}"))?;
            }
            other => return Err(format!("Unknown wallpaper flag: {other}")),
        }
        i += 1;
    }
    let path = image.ok_or("--image <path> is required")?;
    if !path.is_file() {
        return Err(format!("Wallpaper image not found: {}", path.display()));
    }
    Ok((path, mode, video))
}

pub(crate) fn load_scaled_bgra(
    path: &Path,
    mode: WallpaperMode,
    dst_w: u32,
    dst_h: u32,
) -> Result<Vec<u8>, String> {
    if path
        .extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("png"))
    {
        if let Ok((src_w, src_h, rgba)) = decode_png_rgba(path) {
            return Ok(blit_bgra(&rgba, src_w, src_h, dst_w, dst_h, mode));
        }
    }
    let (src_w, src_h, rgba) = decode_via_python_rgba(path)?;
    Ok(blit_bgra(&rgba, src_w, src_h, dst_w, dst_h, mode))
}

fn decode_png_rgba(path: &Path) -> Result<(u32, u32, Vec<u8>), String> {
    let file = std::fs::File::open(path).map_err(|e| format!("open {}: {e}", path.display()))?;
    let mut decoder = png::Decoder::new(std::io::BufReader::new(file));
    decoder.set_transformations(png::Transformations::EXPAND | png::Transformations::STRIP_16);
    let mut reader = decoder.read_info().map_err(|e| format!("png info: {e}"))?;
    let mut buf = vec![0; reader.output_buffer_size()];
    let info = reader
        .next_frame(&mut buf)
        .map_err(|e| format!("png frame: {e}"))?;
    let raw = &buf[..info.buffer_size()];
    let rgba = match info.color_type {
        png::ColorType::Rgba => raw.to_vec(),
        png::ColorType::Rgb => raw
            .chunks_exact(3)
            .flat_map(|c| [c[0], c[1], c[2], 255])
            .collect(),
        png::ColorType::Grayscale => raw.iter().flat_map(|&g| [g, g, g, 255]).collect(),
        png::ColorType::GrayscaleAlpha => raw
            .chunks_exact(2)
            .flat_map(|c| [c[0], c[0], c[0], c[1]])
            .collect(),
        png::ColorType::Indexed => return Err("indexed png not expanded".into()),
    };
    Ok((info.width, info.height, rgba))
}

fn decode_via_python_rgba(path: &Path) -> Result<(u32, u32, Vec<u8>), String> {
    let script = r#"
import sys, struct
p = sys.argv[1]
try:
    from PIL import Image
    im = Image.open(p).convert("RGBA")
    w, h = im.size
    data = im.tobytes()
except Exception:
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    pb = GdkPixbuf.Pixbuf.new_from_file(p)
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    w, h = pb.get_width(), pb.get_height()
    rs = pb.get_rowstride()
    raw = pb.get_pixels()
    if rs == w * 4:
        data = raw
    else:
        data = b"".join(raw[y*rs:y*rs+w*4] for y in range(h))
sys.stdout.buffer.write(struct.pack("<II", w, h) + data)
"#;
    let out = Command::new("python3")
        .arg("-B")
        .arg("-c")
        .arg(script)
        .arg(path)
        .output()
        .map_err(|e| format!("python3 image decode failed: {e}"))?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr);
        return Err(format!("image decode failed: {err}"));
    }
    if out.stdout.len() < 8 {
        return Err("image decode returned truncated header".into());
    }
    let w = u32::from_le_bytes(out.stdout[0..4].try_into().unwrap());
    let h = u32::from_le_bytes(out.stdout[4..8].try_into().unwrap());
    let expected = (w as usize)
        .checked_mul(h as usize)
        .and_then(|px| px.checked_mul(4))
        .ok_or("image dimensions overflow")?;
    let payload = out.stdout[8..].to_vec();
    if payload.len() != expected {
        return Err("image decode byte count mismatch".into());
    }
    Ok((w, h, payload))
}

fn blit_bgra(
    rgba: &[u8],
    src_w: u32,
    src_h: u32,
    dst_w: u32,
    dst_h: u32,
    mode: WallpaperMode,
) -> Vec<u8> {
    let mut out = vec![0u8; (dst_w * dst_h * 4) as usize];
    if src_w == 0 || src_h == 0 || dst_w == 0 || dst_h == 0 {
        return out;
    }

    let (scale_x, scale_y, off_x, off_y) = match mode {
        WallpaperMode::Stretch => (
            src_w as f64 / dst_w as f64,
            src_h as f64 / dst_h as f64,
            0.0,
            0.0,
        ),
        WallpaperMode::Fill => {
            let s = (dst_w as f64 / src_w as f64).max(dst_h as f64 / src_h as f64);
            let rw = src_w as f64 * s;
            let rh = src_h as f64 * s;
            (
                1.0 / s,
                1.0 / s,
                (dst_w as f64 - rw) * 0.5,
                (dst_h as f64 - rh) * 0.5,
            )
        }
        WallpaperMode::Fit => {
            let s = (dst_w as f64 / src_w as f64).min(dst_h as f64 / src_h as f64);
            let rw = src_w as f64 * s;
            let rh = src_h as f64 * s;
            (
                1.0 / s,
                1.0 / s,
                (dst_w as f64 - rw) * 0.5,
                (dst_h as f64 - rh) * 0.5,
            )
        }
        WallpaperMode::Center => (
            1.0,
            1.0,
            (dst_w as f64 - src_w as f64) * 0.5,
            (dst_h as f64 - src_h as f64) * 0.5,
        ),
        WallpaperMode::Tile => (1.0, 1.0, 0.0, 0.0),
    };

    for y in 0..dst_h {
        for x in 0..dst_w {
            let (sx_f, sy_f) = if mode == WallpaperMode::Tile {
                ((x % src_w) as f64, (y % src_h) as f64)
            } else {
                ((x as f64 - off_x) * scale_x, (y as f64 - off_y) * scale_y)
            };
            if sx_f < 0.0 || sy_f < 0.0 || sx_f >= src_w as f64 || sy_f >= src_h as f64 {
                continue;
            }
            let x0 = (sx_f.floor() as u32).min(src_w - 1);
            let y0 = (sy_f.floor() as u32).min(src_h - 1);
            let x1 = (x0 + 1).min(src_w - 1);
            let y1 = (y0 + 1).min(src_h - 1);
            let fx = sx_f - x0 as f64;
            let fy = sy_f - y0 as f64;
            let w00 = (1.0 - fx) * (1.0 - fy);
            let w10 = fx * (1.0 - fy);
            let w01 = (1.0 - fx) * fy;
            let w11 = fx * fy;
            let i00 = ((y0 * src_w + x0) * 4) as usize;
            let i10 = ((y0 * src_w + x1) * 4) as usize;
            let i01 = ((y1 * src_w + x0) * 4) as usize;
            let i11 = ((y1 * src_w + x1) * 4) as usize;
            let di = ((y * dst_w + x) * 4) as usize;
            let blend = |c: usize| -> u8 {
                (rgba[i00 + c] as f64 * w00
                    + rgba[i10 + c] as f64 * w10
                    + rgba[i01 + c] as f64 * w01
                    + rgba[i11 + c] as f64 * w11)
                    .round()
                    .clamp(0.0, 255.0) as u8
            };
            out[di] = blend(2);
            out[di + 1] = blend(1);
            out[di + 2] = blend(0);
            out[di + 3] = 255;
        }
    }
    out
}

struct OutputSurface {
    name: String,
    layer: LayerSurface,
    viewport: WpViewport,
    width: u32,
    height: u32,
    configured: bool,
    /// The compositor showed the last video frame and takes another one. A
    /// covered or switched-off screen never asks again, which pauses the video.
    frame_wanted: bool,
}

/// One playing file with the size of the screens it is laid out for.
/// `fill` and `stretch` suit every screen, they use (0, 0).
type PlayerKey = (PathBuf, (u32, u32));

/// Covered for this long, a video gives its decoder and memory back.
const REST_AFTER: Duration = Duration::from_secs(10);

struct Playing {
    /// `None` while the video rests; its last picture stays on screen.
    player: Option<Player>,
    /// How the pictures in `buffers` are laid out.
    plan: Option<Plan>,
    start_size: (u32, u32),
    covered_since: Option<Instant>,
    /// Two buffers: one on screen, one to draw on.
    buffers: Vec<smithay_client_toolkit::shm::slot::Buffer>,
    shown: Option<usize>,
}

struct WallpaperApp {
    registry_state: RegistryState,
    output_state: OutputState,
    compositor: CompositorState,
    layer_shell: LayerShell,
    shm: Shm,
    viewporter: WpViewporter,
    #[allow(dead_code)]
    pool: SlotPool,
    buffer: smithay_client_toolkit::shm::slot::Buffer,
    outputs: HashMap<u32, OutputSurface>,
    mode: WallpaperMode,
    overrides_stamp: Option<std::time::SystemTime>,
    /// Display name to picture path.
    overrides: HashMap<String, PathBuf>,
    /// Loaded override pictures; a path that fails to load is left out.
    own: HashMap<PathBuf, smithay_client_toolkit::shm::slot::Buffer>,
    /// The live wallpaper of displays without an own picture.
    video: Option<PathBuf>,
    players: HashMap<PlayerKey, Playing>,
}

impl WallpaperApp {
    /// Returns true when the choices changed since the last call.
    fn reload_overrides(&mut self) -> bool {
        let path = overrides_path();
        let stamp = path
            .as_ref()
            .and_then(|p| std::fs::metadata(p).ok())
            .and_then(|m| m.modified().ok());
        if stamp == self.overrides_stamp {
            return false;
        }
        self.overrides_stamp = stamp;
        self.overrides = path
            .and_then(|p| std::fs::read(p).ok())
            .and_then(|bytes| serde_json::from_slice::<HashMap<String, PathBuf>>(&bytes).ok())
            .unwrap_or_default();
        self.own.clear();
        for picture in self.overrides.values() {
            if self.own.contains_key(picture) || is_video(picture) || !picture.is_file() {
                continue;
            }
            let loaded = load_scaled_bgra(picture, self.mode, BUFFER_WIDTH, BUFFER_HEIGHT)
                .and_then(|bgra| {
                    let (buffer, canvas) = self
                        .pool
                        .create_buffer(
                            BUFFER_WIDTH as i32,
                            BUFFER_HEIGHT as i32,
                            (BUFFER_WIDTH * 4) as i32,
                            wl_shm::Format::Xrgb8888,
                        )
                        .map_err(|e| format!("create_buffer: {e}"))?;
                    canvas.copy_from_slice(&bgra);
                    Ok(buffer)
                });
            match loaded {
                Ok(buffer) => {
                    self.own.insert(picture.clone(), buffer);
                }
                Err(error) => eprintln!("RicePlate: screen wallpaper skipped: {error}"),
            }
        }
        crate::trim_glibc_heap();
        true
    }

    fn sync_outputs(&mut self, qh: &QueueHandle<Self>) {
        let mut active_ids = Vec::new();
        for output in self.output_state.outputs() {
            let Some(info) = self.output_state.info(&output) else {
                continue;
            };
            if crate::output_mirror::is_mirror(&self.output_state, &output) {
                continue;
            }
            active_ids.push(info.id);
            if self.outputs.contains_key(&info.id) {
                continue;
            }
            let surface = self.compositor.create_surface(qh);
            let viewport = self.viewporter.get_viewport(&surface, qh, ());
            let layer = self.layer_shell.create_layer_surface(
                qh,
                surface,
                Layer::Background,
                Some("ricebowl-wallpaper"),
                Some(&output),
            );
            layer.set_anchor(Anchor::TOP | Anchor::BOTTOM | Anchor::LEFT | Anchor::RIGHT);
            layer.set_exclusive_zone(-1);
            layer.set_keyboard_interactivity(KeyboardInteractivity::None);
            layer.commit();
            self.outputs.insert(
                info.id,
                OutputSurface {
                    name: info.name.clone().unwrap_or_default(),
                    layer,
                    viewport,
                    width: BUFFER_WIDTH,
                    height: BUFFER_HEIGHT,
                    configured: false,
                    frame_wanted: true,
                },
            );
        }
        self.outputs.retain(|id, entry| {
            let keep = active_ids.contains(id);
            if !keep {
                entry.viewport.destroy();
            }
            keep
        });
        self.sync_players();
    }

    /// The video `entry` plays, unless it shows a still picture.
    fn player_key(&self, entry: &OutputSurface) -> Option<PlayerKey> {
        let path = match self.overrides.get(&entry.name) {
            Some(path) if self.own.contains_key(path) => return None,
            Some(path) if is_video(path) && path.is_file() => path,
            _ => self.video.as_ref()?,
        };
        let screen = match self.mode {
            WallpaperMode::Fill | WallpaperMode::Stretch => (0, 0),
            _ => (entry.width, entry.height),
        };
        Some((path.clone(), screen))
    }

    /// Start the videos that a display shows and end the others.
    fn sync_players(&mut self) {
        let wanted: Vec<(PlayerKey, (u32, u32))> = self
            .outputs
            .values()
            .filter(|entry| entry.configured && entry.width > 0 && entry.height > 0)
            .filter_map(|entry| Some((self.player_key(entry)?, (entry.width, entry.height))))
            .collect();
        self.players
            .retain(|key, _| wanted.iter().any(|(other, _)| other == key));
        for (key, screen) in wanted {
            let mode = self.mode;
            self.players.entry(key).or_insert_with_key(|key| Playing {
                player: Some(Player::start(key.0.clone(), mode, screen)),
                plan: None,
                start_size: screen,
                covered_since: None,
                buffers: Vec::new(),
                shown: None,
            });
        }
    }

    /// Show every frame that is due. Returns when to look again, or `None`
    /// when only a Wayland event can bring something new.
    fn play(&mut self, qh: &QueueHandle<Self>) -> Option<Duration> {
        let keys: Vec<PlayerKey> = self.players.keys().cloned().collect();
        let mut soonest: Option<Duration> = None;
        for key in keys {
            let ids: Vec<u32> = self
                .outputs
                .iter()
                .filter(|(_, entry)| {
                    entry.configured && self.player_key(entry).as_ref() == Some(&key)
                })
                .map(|(id, _)| *id)
                .collect();
            let wanted = ids.iter().any(|id| self.outputs[id].frame_wanted);
            let mode = self.mode;
            let Some(playing) = self.players.get_mut(&key) else {
                continue;
            };
            let now = Instant::now();
            if !wanted {
                if playing.player.as_ref().is_some_and(Player::busy) {
                    soonest = soonest.into_iter().chain([REST_AFTER]).min();
                } else if playing.player.is_some() {
                    let since = *playing.covered_since.get_or_insert(now);
                    let left = REST_AFTER.saturating_sub(now.duration_since(since));
                    if left.is_zero() {
                        playing.player = None;
                    } else {
                        soonest = soonest.into_iter().chain([left]).min();
                    }
                }
                continue;
            }
            playing.covered_since = None;
            let player = playing
                .player
                .get_or_insert_with(|| Player::start(key.0.clone(), mode, playing.start_size));
            if let Some(frame) = player.next(now) {
                let plan = player.plan;
                let drawn = draw_frame(playing, plan, &frame, &mut self.pool);
                if let Some(player) = &playing.player {
                    player.recycle(frame);
                }
                match drawn {
                    Ok(true) => self.show_frame(&key, &ids, qh),
                    Ok(false) => {}
                    Err(error) => eprintln!("RicePlate: live wallpaper frame lost: {error}"),
                }
            }
            if ids.iter().any(|id| self.outputs[id].frame_wanted) {
                let wait = self.players[&key].player.as_ref().and_then(|p| p.wait(now));
                soonest = soonest.into_iter().chain(wait).min();
            }
        }
        soonest
    }

    fn show_frame(&mut self, key: &PlayerKey, ids: &[u32], qh: &QueueHandle<Self>) {
        let playing = &self.players[key];
        let (Some(index), Some(plan)) = (playing.shown, playing.plan) else {
            return;
        };
        let buffer = &playing.buffers[index];
        let mut held = false;
        for id in ids {
            let Some(entry) = self.outputs.get_mut(id) else {
                continue;
            };
            let surface = entry.layer.wl_surface();
            // The first screen holds the buffer until the compositor is done
            // with it; `attach_to` refuses the others while it is held.
            if held {
                surface.attach(Some(buffer.wl_buffer()), 0, 0);
            } else {
                held = buffer.attach_to(surface).is_ok();
            }
            place(&entry.viewport, plan, (entry.width, entry.height));
            surface.damage_buffer(0, 0, plan.canvas.0 as i32, plan.canvas.1 as i32);
            if entry.frame_wanted {
                surface.frame(qh, FrameCallbackData(surface.clone()));
                entry.frame_wanted = false;
            }
            surface.commit();
        }
    }

    fn draw_surface(&self, entry: &OutputSurface) {
        if !entry.configured || entry.width == 0 || entry.height == 0 {
            return;
        }
        let surface = entry.layer.wl_surface();
        let playing = self
            .player_key(entry)
            .and_then(|key| self.players.get(&key));
        if let Some((playing, index, plan)) = playing.and_then(|p| Some((p, p.shown?, p.plan?))) {
            surface.attach(Some(playing.buffers[index].wl_buffer()), 0, 0);
            place(&entry.viewport, plan, (entry.width, entry.height));
            surface.damage_buffer(0, 0, plan.canvas.0 as i32, plan.canvas.1 as i32);
            surface.commit();
            return;
        }
        entry.viewport.set_source(-1.0, -1.0, -1.0, -1.0);
        entry
            .viewport
            .set_destination(entry.width as i32, entry.height as i32);
        // One immutable picture serves every monitor. `Buffer::attach_to` refuses
        // a buffer another monitor still shows and left the second one black.
        let buffer = self
            .overrides
            .get(&entry.name)
            .and_then(|picture| self.own.get(picture))
            .unwrap_or(&self.buffer);
        surface.attach(Some(buffer.wl_buffer()), 0, 0);
        surface.damage_buffer(0, 0, BUFFER_WIDTH as i32, BUFFER_HEIGHT as i32);
        surface.commit();
    }
}

/// Show the right part of a video canvas on a screen of this size.
fn place(viewport: &WpViewport, plan: Plan, screen: (u32, u32)) {
    let (x, y, w, h) = plan.visible_part(screen);
    viewport.set_source(x, y, w, h);
    viewport.set_destination(screen.0 as i32, screen.1 as i32);
}

/// Draw `frame` on the buffer that is not on screen. `false`: the compositor
/// still uses both, this frame is dropped.
fn draw_frame(
    playing: &mut Playing,
    plan: Option<Plan>,
    frame: &Frame,
    pool: &mut SlotPool,
) -> Result<bool, String> {
    let Some(plan) = plan else {
        return Ok(false);
    };
    // The file may have been replaced by another video while it rested.
    if playing.plan != Some(plan) {
        playing.buffers.clear();
        playing.shown = None;
        playing.plan = Some(plan);
    }
    let (width, height) = (plan.canvas.0 as i32, plan.canvas.1 as i32);
    while playing.buffers.len() < 2 {
        let (buffer, canvas) = pool
            .create_buffer(width, height, width * 4, wl_shm::Format::Xrgb8888)
            .map_err(|e| format!("create_buffer: {e}"))?;
        // Reused memory: the bars beside a fitted video have to be black.
        canvas.fill(0);
        playing.buffers.push(buffer);
    }
    let next = playing.shown.map_or(0, |index| 1 - index);
    let Some(canvas) = playing.buffers[next].canvas(pool) else {
        return Ok(false);
    };
    plan.compose(frame, canvas);
    playing.shown = Some(next);
    Ok(true)
}

impl CompositorHandler for WallpaperApp {
    fn scale_factor_changed(
        &mut self,
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
        _surface: &wl_surface::WlSurface,
        _new_factor: i32,
    ) {
    }

    fn transform_changed(
        &mut self,
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
        _surface: &wl_surface::WlSurface,
        _new_transform: wl_output::Transform,
    ) {
    }

    fn frame(
        &mut self,
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
        surface: &wl_surface::WlSurface,
        _time: u32,
    ) {
        for entry in self.outputs.values_mut() {
            if entry.layer.wl_surface() == surface {
                entry.frame_wanted = true;
            }
        }
    }

    fn surface_enter(
        &mut self,
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
        _surface: &wl_surface::WlSurface,
        _output: &wl_output::WlOutput,
    ) {
    }

    fn surface_leave(
        &mut self,
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
        _surface: &wl_surface::WlSurface,
        _output: &wl_output::WlOutput,
    ) {
    }
}

impl OutputHandler for WallpaperApp {
    fn output_state(&mut self) -> &mut OutputState {
        &mut self.output_state
    }

    fn new_output(
        &mut self,
        _conn: &Connection,
        qh: &QueueHandle<Self>,
        _output: wl_output::WlOutput,
    ) {
        self.sync_outputs(qh);
    }

    fn update_output(
        &mut self,
        _conn: &Connection,
        qh: &QueueHandle<Self>,
        _output: wl_output::WlOutput,
    ) {
        self.sync_outputs(qh);
    }

    fn output_destroyed(
        &mut self,
        _conn: &Connection,
        qh: &QueueHandle<Self>,
        _output: wl_output::WlOutput,
    ) {
        self.sync_outputs(qh);
    }
}

impl LayerShellHandler for WallpaperApp {
    fn closed(&mut self, _conn: &Connection, _qh: &QueueHandle<Self>, layer: &LayerSurface) {
        self.outputs
            .retain(|_, entry| entry.layer.wl_surface() != layer.wl_surface());
    }

    fn configure(
        &mut self,
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
        layer: &LayerSurface,
        configure: LayerSurfaceConfigure,
        _serial: u32,
    ) {
        let mut target = None;
        for (id, entry) in &mut self.outputs {
            if entry.layer.wl_surface() == layer.wl_surface() {
                if configure.new_size.0 > 0 {
                    entry.width = configure.new_size.0;
                }
                if configure.new_size.1 > 0 {
                    entry.height = configure.new_size.1;
                }
                entry.configured = true;
                target = Some(*id);
                break;
            }
        }
        if let Some(id) = target {
            self.sync_players();
            if let Some(entry) = self.outputs.get(&id) {
                self.draw_surface(entry);
            }
        }
    }
}

impl ShmHandler for WallpaperApp {
    fn shm_state(&mut self) -> &mut Shm {
        &mut self.shm
    }
}

impl ProvidesRegistryState for WallpaperApp {
    fn registry(&mut self) -> &mut RegistryState {
        &mut self.registry_state
    }

    registry_handlers![OutputState];
}

impl Dispatch<WpViewporter, ()> for WallpaperApp {
    fn event(
        _state: &mut Self,
        _proxy: &WpViewporter,
        _event: <WpViewporter as wayland_client::Proxy>::Event,
        _data: &(),
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WpViewport, ()> for WallpaperApp {
    fn event(
        _state: &mut Self,
        _proxy: &WpViewport,
        _event: <WpViewport as wayland_client::Proxy>::Event,
        _data: &(),
        _conn: &Connection,
        _qh: &QueueHandle<Self>,
    ) {
    }
}

smithay_client_toolkit::delegate_registry!(WallpaperApp);
smithay_client_toolkit::delegate_dispatch2!(WallpaperApp);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_args_accepts_image_and_mode() {
        let tmp = std::env::temp_dir().join(format!("ricebowl-wp-test-{}.png", std::process::id()));
        std::fs::write(&tmp, b"not-a-real-png").unwrap();
        let args = vec![
            "--image".to_string(),
            tmp.to_string_lossy().into_owned(),
            "--mode".to_string(),
            "fit".to_string(),
            "--video".to_string(),
            "/a/sea.mp4".to_string(),
        ];
        let (path, mode, video) = parse_args(&args).expect("parse_args should succeed");
        let _ = std::fs::remove_file(&tmp);
        assert_eq!(path, tmp);
        assert_eq!(mode, WallpaperMode::Fit);
        assert_eq!(video, Some(PathBuf::from("/a/sea.mp4")));
    }

    #[test]
    fn blit_bgra_fill_covers_destination() {
        let rgba = vec![10, 20, 30, 255, 40, 50, 60, 255];
        let out = blit_bgra(&rgba, 2, 1, 4, 2, WallpaperMode::Fill);
        assert_eq!(out.len(), 4 * 2 * 4);
        assert_eq!(out[3], 255);
    }
}
