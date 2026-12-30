//! Live wallpapers: a looping video or GIF for `wallpaper_layer`.
//!
//! A video plays at once through `ffmpeg`, which decodes without sound into a
//! pipe. Meanwhile a light copy is made, and from the next round on (and in all
//! later sessions) `wallpaper_light` plays that inside this process. One reader
//! thread per source hands the frames over. While nobody takes them (the desktop
//! is covered, locked or the screen is off) it waits and uses no processor time.
//! Without ffmpeg, or with a file it cannot read, the still picture stays.

use std::io::Read;
use std::os::fd::AsRawFd;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{channel, sync_channel, Receiver, Sender, SyncSender, TryRecvError};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::wallpaper_layer::WallpaperMode;
use crate::wallpaper_light::{self as light, Decoder, Picture};

const EXTENSIONS: [&str; 7] = ["mp4", "m4v", "webm", "mkv", "mov", "avi", "gif"];
/// Frames are at most this large; the compositor scales them to the screen.
const MAX_SIDE: f64 = 1920.0;
const MAX_AREA: f64 = 1920.0 * 1080.0;
const MAX_FPS: f64 = 30.0;
/// Endless short runs mean a broken file, not a loop.
const MAX_FAILURES: u32 = 3;
/// Longer videos would need too much disk space as a copy.
const MAX_COPY_SECONDS: f64 = 1800.0;
const COPY_BYTES: f64 = 1e9;
const FREE_BYTES: u64 = 3 << 30;

pub fn is_video(path: &Path) -> bool {
    path.extension()
        .and_then(|e| e.to_str())
        .is_some_and(|e| EXTENSIONS.iter().any(|known| e.eq_ignore_ascii_case(known)))
}

type Size = (u32, u32);

/// How one source is decoded and laid out for screens of one shape.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Plan {
    mode: WallpaperMode,
    /// ffmpeg scales the picture to this size ...
    scaled: Size,
    /// ... and cuts it to this one, the frame in the pipe.
    frame: Size,
    /// The buffer the screen shows.
    pub canvas: Size,
}

fn scale(size: Size, by: f64) -> Size {
    let side = |value: u32| ((f64::from(value) * by).round() as u32).max(1);
    (side(size.0), side(size.1))
}

fn cap(size: Size) -> f64 {
    let (w, h) = (f64::from(size.0), f64::from(size.1));
    (MAX_SIDE / w.max(h))
        .min((MAX_AREA / (w * h)).sqrt())
        .min(1.0)
}

impl Plan {
    pub fn new(mode: WallpaperMode, source: Size, screen: Size) -> Self {
        let whole = scale(source, cap(source));
        let shrink = cap(screen);
        let canvas = scale(screen, shrink);
        let (scaled, canvas) = match mode {
            WallpaperMode::Fill | WallpaperMode::Stretch => (whole, whole),
            WallpaperMode::Fit => {
                let by = (f64::from(canvas.0) / f64::from(source.0))
                    .min(f64::from(canvas.1) / f64::from(source.1));
                (scale(source, by), canvas)
            }
            WallpaperMode::Center | WallpaperMode::Tile => (scale(source, shrink), canvas),
        };
        let frame = (scaled.0.min(canvas.0), scaled.1.min(canvas.1));
        Self {
            mode,
            scaled,
            frame,
            canvas,
        }
    }

    pub fn frame_bytes(&self) -> usize {
        self.frame.0 as usize * self.frame.1 as usize * 4
    }

    fn filter(&self, fps: &str) -> String {
        let ((sw, sh), (w, h)) = (self.scaled, self.frame);
        let mut filter = format!("fps={fps},scale={sw}:{sh}:flags=bilinear,setsar=1");
        if self.scaled != self.frame {
            let (x, y) = if self.mode == WallpaperMode::Tile {
                (0, 0)
            } else {
                ((sw - w) / 2, (sh - h) / 2)
            };
            filter.push_str(&format!(",crop={w}:{h}:{x}:{y}"));
        }
        filter
    }

    /// The filter for the light copy: even sides and fixed colours.
    fn copy_filter(&self, fps: &str) -> String {
        let filter = self.filter(fps).replacen(
            ":flags=bilinear",
            ":flags=bilinear:out_color_matrix=bt709:out_range=tv",
            1,
        );
        let (w, h) = self.frame;
        let (even_w, even_h) = (light::even(w), light::even(h));
        if (even_w, even_h) == (w, h) {
            return filter;
        }
        // Repeat the last line: black would shine through the shared colours.
        format!(
            "{filter},format=yuv444p,pad={even_w}:{even_h},fillborders=right={}:bottom={}:mode=smear",
            even_w - w,
            even_h - h
        )
    }

    /// Lay one frame out on a canvas whose uncovered part is already black.
    pub fn compose(&self, frame: &Frame, canvas: &mut [u8]) {
        let ((fw, fh), (cw, ch)) = (self.frame, self.canvas);
        let (fw, fh, cw, ch) = (fw as usize, fh as usize, cw as usize, ch as usize);
        // Fills `out` with the beginning of a line of the frame.
        let row = |y: usize, out: &mut [u8]| match frame {
            Frame::Packed(pixels) => out.copy_from_slice(&pixels[y * fw * 4..][..out.len()]),
            Frame::Picture(picture) => picture.row(y, out),
        };
        if self.mode == WallpaperMode::Tile {
            for (y, line) in canvas.chunks_exact_mut(cw * 4).enumerate() {
                let (first, rest) = line.split_at_mut(fw * 4);
                row(y % fh, first);
                for part in rest.chunks_mut(fw * 4) {
                    part.copy_from_slice(&first[..part.len()]);
                }
            }
            return;
        }
        let (left, top) = ((cw - fw) / 2, (ch - fh) / 2);
        for y in 0..fh {
            let start = ((top + y) * cw + left) * 4;
            row(y, &mut canvas[start..start + fw * 4]);
        }
    }

    /// The part of the canvas a screen shows: all of it, or for `fill` the
    /// largest centred part with the shape of the screen.
    pub fn visible_part(&self, screen: Size) -> (f64, f64, f64, f64) {
        let (w, h) = (f64::from(self.canvas.0), f64::from(self.canvas.1));
        if self.mode != WallpaperMode::Fill {
            return (0.0, 0.0, w, h);
        }
        let shape = f64::from(screen.0) / f64::from(screen.1);
        // Whole pixels stay inside the buffer after the 24.8 fixed-point wire format.
        let vw = w.min((h * shape).floor()).max(1.0);
        let vh = h.min((w / shape).floor()).max(1.0);
        (((w - vw) / 2.0).floor(), ((h - vh) / 2.0).floor(), vw, vh)
    }
}

#[derive(Debug, PartialEq)]
struct Source {
    size: Size,
    /// As ffmpeg takes it, for example `30000/1001`.
    fps: String,
    interval: Duration,
    /// 0 when the file does not tell.
    seconds: f64,
}

fn ratio(text: &str, separator: char) -> Option<f64> {
    let (a, b) = text.split_once(separator)?;
    let value = a.trim().parse::<f64>().ok()? / b.trim().parse::<f64>().ok()?;
    (value.is_finite() && value > 0.0).then_some(value)
}

/// Read `ffprobe -of json` output.
fn parse_probe(json: &[u8]) -> Option<Source> {
    let data: serde_json::Value = serde_json::from_slice(json).ok()?;
    let stream = data.get("streams")?.get(0)?;
    let side = |key: &str| {
        stream
            .get(key)?
            .as_u64()
            .filter(|v| (1..=16384).contains(v))
            .map(|v| v as u32)
    };
    let text = |key: &str| stream.get(key).and_then(|v| v.as_str()).unwrap_or("");
    let (mut width, mut height) = (side("width")?, side("height")?);
    if let Some(pixel) = ratio(text("sample_aspect_ratio"), ':') {
        width = ((f64::from(width) * pixel).round() as u32).clamp(1, 16384);
    }
    // Phones store upright videos lying down; ffmpeg turns them while decoding.
    let turned = stream
        .get("side_data_list")
        .and_then(|list| list.as_array())
        .into_iter()
        .flatten()
        .filter_map(|item| item.get("rotation")?.as_f64())
        .any(|angle| (angle.abs() % 180.0 - 90.0).abs() < 45.0);
    if turned {
        (width, height) = (height, width);
    }
    let rate = ["avg_frame_rate", "r_frame_rate"]
        .into_iter()
        .find_map(|key| ratio(text(key), '/').map(|value| (text(key).to_owned(), value)));
    let (fps, value) = match rate {
        Some((_, value)) if value > MAX_FPS => ("30".to_owned(), MAX_FPS),
        Some((_, value)) if value < 1.0 => ("1".to_owned(), 1.0),
        Some(rate) => rate,
        None => ("25".to_owned(), 25.0),
    };
    Some(Source {
        size: (width, height),
        fps,
        interval: Duration::from_secs_f64(1.0 / value),
        seconds: data
            .get("format")
            .and_then(|format| format.get("duration")?.as_str()?.parse().ok())
            .unwrap_or(0.0),
    })
}

/// Only local files: a playlist renamed to .mp4 must not reach the network.
fn input(command: &mut Command, path: &Path) {
    let mut name = std::ffi::OsString::from("file:");
    name.push(path);
    command
        .args(["-protocol_whitelist", "file", "-i"])
        .arg(name);
}

fn probe(path: &Path) -> Result<Source, String> {
    let mut command = Command::new("ffprobe");
    command.args([
        "-v",
        "error",
        "-select_streams",
        "V:0",
        "-show_streams",
        "-show_format",
        "-of",
        "json",
    ]);
    input(&mut command, path);
    let output = command
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("ffprobe (package ffmpeg) is unavailable: {e}"))?;
    parse_probe(&output.stdout).ok_or_else(|| "ffmpeg finds no video in it".to_owned())
}

/// Lean settings: ffmpeg otherwise keeps up to eight finished frames and one
/// set of buffers per processor. `retry`: without the option that ffmpeg
/// before 5.1 refuses.
fn decoder(path: &Path, plan: &Plan, source: &Source, retry: bool) -> std::io::Result<Child> {
    let large = source.size.0 as usize * source.size.1 as usize > 1920 * 1088;
    let mut command = Command::new("ffmpeg");
    command.args(["-nostdin", "-hide_banner", "-v", "error"]);
    command.args(["-filter_threads", "1"]);
    command.args(["-threads", if large { "2" } else { "1" }]);
    command.args(["-stream_loop", "-1"]);
    input(&mut command, path);
    command
        .args([
            "-map",
            "0:V:0",
            "-an",
            "-sn",
            "-dn",
            "-vf",
            &plan.filter(&source.fps),
        ])
        .args(if retry {
            &[][..]
        } else {
            &["-thread_queue_size", "1"]
        })
        .args(["-pix_fmt", "bgr0", "-f", "rawvideo", "pipe:1"])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    lowly(&mut command, 5);
    command.spawn()
}

/// The process ends with its wallpaper, also when that one is killed.
fn lowly(command: &mut Command, nice: libc::c_int) {
    // SAFETY: both calls are async-signal-safe and touch only the new process.
    unsafe {
        command.pre_exec(move || {
            libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL);
            libc::setpriority(libc::PRIO_PROCESS, 0, nice);
            Ok(())
        });
    }
}

fn enough_space(folder: &Path) -> bool {
    use std::os::unix::ffi::OsStrExt;
    let Ok(name) = std::ffi::CString::new(folder.as_os_str().as_bytes()) else {
        return false;
    };
    // SAFETY: a terminated name and a structure the call fills.
    unsafe {
        let mut info: libc::statvfs = std::mem::zeroed();
        libc::statvfs(name.as_ptr(), &mut info) == 0
            && info.f_bavail.saturating_mul(info.f_frsize) >= FREE_BYTES
    }
}

/// `ffmpeg` while it makes the light copy; ends with this value.
struct Copying {
    child: Child,
    part: PathBuf,
    target: PathBuf,
}

impl Copying {
    fn start(path: &Path, plan: &Plan, source: &Source, target: &Path) -> Option<Self> {
        let folder = target.parent()?;
        std::fs::create_dir_all(folder).ok()?;
        if source.seconds > MAX_COPY_SECONDS || !enough_space(folder) {
            return None;
        }
        let part = target.with_extension("part");
        let rate = (COPY_BYTES * 8.0 / source.seconds.max(1.0)).min(16e6) as u64;
        let mut command = Command::new("ffmpeg");
        command.args(["-nostdin", "-v", "error", "-y", "-filter_threads", "1"]);
        command.args(["-threads", "1"]);
        input(&mut command, path);
        command
            .args(["-map", "0:V:0", "-an", "-sn", "-dn", "-vf"])
            .arg(plan.copy_filter(&source.fps))
            .args(["-pix_fmt", "yuv420p", "-c:v", "libx264", "-threads", "2"])
            .args(["-preset", "veryfast", "-tune", "fastdecode", "-crf", "19"])
            .args(["-bf", "0", "-refs", "1"])
            .args(["-x264-params", "aud=1:rc-lookahead=10:sync-lookahead=0"])
            .args(["-maxrate", &rate.to_string()])
            .args(["-bufsize", &(rate * 2).to_string()])
            .args(["-fs", &((COPY_BYTES * 1.2) as u64).to_string()])
            .args(["-f", "h264"])
            .arg(&part)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        lowly(&mut command, 19);
        Some(Self {
            child: command.spawn().ok()?,
            part,
            target: target.to_owned(),
        })
    }

    /// `None` while it runs, then the number of pictures or why there are none.
    fn finished(&mut self) -> Option<Result<u64, ()>> {
        let status = self.child.try_wait().ok()??;
        let size = self.part.metadata().map_or(0, |info| info.len());
        // At the size limit the end of the video is missing.
        if !status.success() || size == 0 || size as f64 >= COPY_BYTES * 1.19 {
            return Some(Err(()));
        }
        let count = light::count(&self.part).map_err(|_| ());
        Some(count.and_then(|count| {
            std::fs::rename(&self.part, &self.target).map_err(|_| ())?;
            Ok(count.max(1))
        }))
    }
}

impl Drop for Copying {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        let _ = std::fs::remove_file(&self.part);
    }
}

pub enum Frame {
    /// BGRX from the pipe.
    Packed(Vec<u8>),
    /// From the light copy.
    Picture(Picture),
}

enum Message {
    Ready(Plan, Duration),
    Frame(Frame),
}

pub struct Player {
    messages: Receiver<Message>,
    used: Sender<Vec<u8>>,
    child: Arc<Mutex<Option<Child>>>,
    /// A light copy is being made.
    copying: Arc<AtomicBool>,
    pub plan: Option<Plan>,
    interval: Duration,
    due: Instant,
    ended: bool,
}

impl Player {
    pub fn start(path: PathBuf, mode: WallpaperMode, screen: Size) -> Self {
        Self::start_in(path, mode, screen, light::cache_dir())
    }

    fn start_in(path: PathBuf, mode: WallpaperMode, screen: Size, cache: Option<PathBuf>) -> Self {
        // No queue: ffmpeg works ahead by itself, and a full HD frame is 8 MB.
        let (send, messages) = sync_channel(0);
        let (used, spare) = channel();
        let child = Arc::new(Mutex::new(None));
        let copying = Arc::new(AtomicBool::new(false));
        let reader = Reader {
            send,
            spare,
            slot: Arc::clone(&child),
            copying: Arc::clone(&copying),
        };
        let spawned = std::thread::Builder::new()
            .name("live-wallpaper".into())
            .stack_size(256 * 1024)
            .spawn(move || {
                if let Err(error) = reader.run(&path, mode, screen, cache) {
                    eprintln!(
                        "RicePlate: live wallpaper {} not played: {error}",
                        path.display()
                    );
                }
            });
        if let Err(error) = spawned {
            eprintln!("RicePlate: live wallpaper not played: {error}");
        }
        Self {
            messages,
            used,
            child,
            copying,
            plan: None,
            interval: Duration::from_millis(40),
            due: Instant::now(),
            ended: false,
        }
    }

    /// The next frame once it is due. Late frames are not caught up on.
    pub fn next(&mut self, now: Instant) -> Option<Frame> {
        if self.ended || now < self.due {
            return None;
        }
        loop {
            match self.messages.try_recv() {
                Ok(Message::Ready(plan, interval)) => {
                    self.plan = Some(plan);
                    self.interval = interval;
                }
                Ok(Message::Frame(frame)) => {
                    self.due = (self.due + self.interval).max(now);
                    return Some(frame);
                }
                Err(TryRecvError::Empty) => return None,
                Err(TryRecvError::Disconnected) => {
                    self.ended = true;
                    return None;
                }
            }
        }
    }

    /// Hand a frame's memory back to the reader.
    pub fn recycle(&self, frame: Frame) {
        if let Frame::Packed(frame) = frame {
            let _ = self.used.send(frame);
        }
    }

    /// Ending the player now would throw away a copy that is nearly made.
    pub fn busy(&self) -> bool {
        !self.ended && self.copying.load(Ordering::Relaxed)
    }

    /// How long until `next` is worth another try; `None` when nothing comes any more.
    pub fn wait(&self, now: Instant) -> Option<Duration> {
        (!self.ended).then(|| {
            self.due
                .saturating_duration_since(now)
                .max(Duration::from_millis(5))
        })
    }
}

impl Drop for Player {
    fn drop(&mut self) {
        // Poisoned or not, the decoder has to go.
        let mut slot = self.child.lock().unwrap_or_else(|e| e.into_inner());
        if let Some(mut child) = slot.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

/// The thread behind a `Player`.
struct Reader {
    send: SyncSender<Message>,
    spare: Receiver<Vec<u8>>,
    slot: Arc<Mutex<Option<Child>>>,
    copying: Arc<AtomicBool>,
}

/// Why a way of playing stopped.
enum End {
    /// The player is gone.
    Closed,
    /// Go on with the light copy.
    Light,
    Failed(String),
}

impl Reader {
    fn run(
        &self,
        path: &Path,
        mode: WallpaperMode,
        screen: Size,
        cache: Option<PathBuf>,
    ) -> Result<(), String> {
        let source = probe(path)?;
        let plan = Plan::new(mode, source.size, screen);
        if self
            .send
            .send(Message::Ready(plan, source.interval))
            .is_err()
        {
            return Ok(());
        }
        let copy = cache
            .filter(|_| light::available())
            .and_then(|folder| light::copy_path(&folder, path, &plan.copy_filter(&source.fps)));
        let mut copying = None;
        if let Some(copy) = &copy {
            if copy.is_file() {
                match self.play_copy(copy, &plan) {
                    End::Closed => return Ok(()),
                    // Damaged: make it again.
                    _ => drop(std::fs::remove_file(copy)),
                }
            }
            copying = Copying::start(path, &plan, &source, copy);
        }
        self.copying.store(copying.is_some(), Ordering::Relaxed);
        let mut end = self.play_pipe(path, &plan, &source, copying);
        self.copying.store(false, Ordering::Relaxed);
        if let (End::Light, Some(copy)) = (&end, &copy) {
            end = match self.play_copy(copy, &plan) {
                End::Failed(_) => self.play_pipe(path, &plan, &source, None),
                end => end,
            };
        }
        match end {
            End::Failed(error) => Err(error),
            _ => Ok(()),
        }
    }

    fn play_copy(&self, copy: &Path, plan: &Plan) -> End {
        let mut decoder = match Decoder::open(copy, plan.frame) {
            Ok(decoder) => decoder,
            Err(error) => return End::Failed(error),
        };
        // `tidy` removes what was not used for the longest time.
        let _ = std::fs::File::options()
            .append(true)
            .open(copy)
            .and_then(|file| file.set_modified(std::time::SystemTime::now()));
        if let Some(folder) = copy.parent() {
            light::tidy(folder, copy);
        }
        loop {
            // Frames of the pipe, 8 MB each, that come back after the change.
            while self.spare.try_recv().is_ok() {}
            match decoder.next() {
                // Blocks while nobody looks; ends when the player is gone.
                Ok(picture) => {
                    let frame = Message::Frame(Frame::Picture(picture));
                    if self.send.send(frame).is_err() {
                        return End::Closed;
                    }
                }
                Err(error) => return End::Failed(error),
            }
        }
    }

    fn play_pipe(
        &self,
        path: &Path,
        plan: &Plan,
        source: &Source,
        mut copying: Option<Copying>,
    ) -> End {
        let mut failures = 0;
        let mut round = None;
        while failures < MAX_FAILURES {
            let mut child = match decoder(path, plan, source, failures > 0) {
                Ok(child) => child,
                Err(error) => return End::Failed(format!("ffmpeg is unavailable: {error}")),
            };
            let Some(mut pipe) = child.stdout.take() else {
                return End::Failed("ffmpeg has no output".to_owned());
            };
            // Fewer wakeups per frame; the default of 64 KiB works as well.
            // SAFETY: a valid descriptor.
            unsafe { libc::fcntl(pipe.as_raw_fd(), libc::F_SETPIPE_SZ, 1 << 20) };
            *self.slot.lock().unwrap_or_else(|e| e.into_inner()) = Some(child);
            let mut frames = 0u64;
            let mut switch = false;
            loop {
                if let Some(result) = copying.as_mut().and_then(Copying::finished) {
                    round = result.ok();
                    copying = None;
                    self.copying.store(false, Ordering::Relaxed);
                }
                // Between two rounds nobody sees the change.
                if round.is_some_and(|pictures| frames % pictures == 0) {
                    switch = true;
                    break;
                }
                let mut frame = self.spare.try_recv().unwrap_or_default();
                frame.resize(plan.frame_bytes(), 0);
                if pipe.read_exact(&mut frame).is_err() {
                    break;
                }
                frames += 1;
                // Blocks while nobody looks; ends when the player is gone.
                if self
                    .send
                    .send(Message::Frame(Frame::Packed(frame)))
                    .is_err()
                {
                    break;
                }
            }
            // An empty slot: the player ended the decoder itself and is gone.
            let Some(mut child) = self.slot.lock().unwrap_or_else(|e| e.into_inner()).take() else {
                return End::Closed;
            };
            let _ = child.kill();
            let _ = child.wait();
            if switch {
                return End::Light;
            }
            failures = if frames < 2 { failures + 1 } else { 0 };
            std::thread::sleep(Duration::from_millis(200));
        }
        End::Failed("ffmpeg cannot decode it".to_owned())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn knows_video_files_by_extension() {
        assert!(is_video(Path::new("/a/Sea.MP4")));
        assert!(is_video(Path::new("/a/rain.gif")));
        assert!(!is_video(Path::new("/a/hills.jpg")));
        assert!(!is_video(Path::new("/a/mp4")));
    }

    #[test]
    fn plans_keep_shape_and_stay_small() {
        let uhd = Plan::new(WallpaperMode::Fill, (3840, 2160), (2560, 1440));
        assert_eq!((uhd.frame, uhd.canvas), ((1920, 1080), (1920, 1080)));
        // Small sources are not blown up in memory.
        let gif = Plan::new(WallpaperMode::Fill, (320, 240), (1920, 1080));
        assert_eq!(gif.canvas, (320, 240));
        let fit = Plan::new(WallpaperMode::Fit, (1000, 1000), (1920, 1080));
        assert_eq!((fit.frame, fit.canvas), ((1080, 1080), (1920, 1080)));
        let center = Plan::new(WallpaperMode::Center, (3840, 2160), (1920, 1080));
        assert_eq!((center.scaled, center.frame), ((3840, 2160), (1920, 1080)));
        assert!(center.filter("30").ends_with("crop=1920:1080:960:540"));
        let tall = Plan::new(WallpaperMode::Stretch, (2160, 3840), (1920, 1080));
        assert!(tall.canvas.0 * tall.canvas.1 <= 1920 * 1080 + 3000);
    }

    #[test]
    fn fill_shows_the_centre_in_the_shape_of_the_screen() {
        let plan = Plan::new(WallpaperMode::Fill, (1920, 1080), (1920, 1080));
        assert_eq!(plan.visible_part((1920, 1080)), (0.0, 0.0, 1920.0, 1080.0));
        assert_eq!(
            plan.visible_part((1080, 1080)),
            (420.0, 0.0, 1080.0, 1080.0)
        );
        let (x, y, w, h) = plan.visible_part((3440, 1440));
        assert!(x == 0.0 && y > 0.0 && w == 1920.0 && y + h <= 1080.0);
    }

    #[test]
    fn compose_centres_and_tiles() {
        let frame = [1u8, 1, 1, 1, 2, 2, 2, 2];
        let plan = |mode, canvas| Plan {
            mode,
            scaled: (2, 1),
            frame: (2, 1),
            canvas,
        };
        let mut canvas = vec![0u8; 4 * 3 * 4];
        plan(WallpaperMode::Center, (4, 3)).compose(&Frame::Packed(frame.to_vec()), &mut canvas);
        let pixels: Vec<u8> = canvas.iter().step_by(4).copied().collect();
        assert_eq!(pixels, [0, 0, 0, 0, 0, 1, 2, 0, 0, 0, 0, 0]);
        let mut canvas = vec![0u8; 3 * 2 * 4];
        plan(WallpaperMode::Tile, (3, 2)).compose(&Frame::Packed(frame.to_vec()), &mut canvas);
        let pixels: Vec<u8> = canvas.iter().step_by(4).copied().collect();
        assert_eq!(pixels, [1, 2, 1, 1, 2, 1]);
    }

    #[test]
    fn probe_reads_rate_rotation_and_pixel_shape() {
        let source = parse_probe(
            br#"{"streams":[{"width":1920,"height":1080,"sample_aspect_ratio":"1:1",
            "avg_frame_rate":"30000/1001","r_frame_rate":"30/1",
            "side_data_list":[{"rotation":-90}]}]}"#,
        )
        .unwrap();
        assert_eq!(
            (source.size, source.fps.as_str()),
            ((1080, 1920), "30000/1001")
        );
        let fast =
            parse_probe(br#"{"streams":[{"width":10,"height":10,"avg_frame_rate":"120/1"}]}"#)
                .unwrap();
        assert_eq!(fast.fps, "30");
        let unknown =
            parse_probe(br#"{"streams":[{"width":10,"height":10,"avg_frame_rate":"0/0"}]}"#)
                .unwrap();
        assert_eq!(unknown.fps, "25");
        assert!(parse_probe(br#"{"streams":[]}"#).is_none());
        assert!(parse_probe(b"").is_none());
    }

    /// Take pictures until `enough`; returns the canvas with that one.
    fn watch(player: &mut Player, mut enough: impl FnMut(&Frame) -> bool) -> Option<Vec<u8>> {
        let limit = Instant::now() + Duration::from_secs(30);
        while Instant::now() < limit && player.wait(Instant::now()).is_some() {
            if let Some(frame) = player.next(Instant::now()) {
                if enough(&frame) {
                    let plan = player.plan.unwrap();
                    let mut canvas = vec![0; (plan.canvas.0 * plan.canvas.1 * 4) as usize];
                    plan.compose(&frame, &mut canvas);
                    return Some(canvas);
                }
                player.recycle(frame);
            }
            std::thread::sleep(Duration::from_millis(2));
        }
        None
    }

    #[test]
    fn changes_to_the_light_copy_and_uses_it_again() {
        let folder =
            std::env::temp_dir().join(format!("ricebowl-lightcopy-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&folder);
        std::fs::create_dir_all(&folder).unwrap();
        let video = folder.join("orange.mp4");
        // An odd size, one colour, one second.
        let made = Command::new("ffmpeg")
            .args(["-v", "error", "-f", "lavfi", "-i"])
            .arg("color=c=0xE07820:s=162x92:r=30:d=1")
            .args(["-c:v", "libx264", "-pix_fmt", "yuv420p"])
            .arg(&video)
            .status();
        if !made.is_ok_and(|status| status.success()) || !light::available() {
            eprintln!("skipped: no ffmpeg with libx264 here");
            let _ = std::fs::remove_dir_all(&folder);
            return;
        }
        let cache = folder.join("cache");
        let start = |mode| Player::start_in(video.clone(), mode, (99, 77), Some(cache.clone()));
        for mode in [WallpaperMode::Fill, WallpaperMode::Fit, WallpaperMode::Tile] {
            let mut player = start(mode);
            let packed = watch(&mut player, |frame| matches!(frame, Frame::Packed(_)));
            let light = watch(&mut player, |frame| matches!(frame, Frame::Picture(_)));
            assert!(!player.busy());
            let (packed, light) = (packed.expect("plays at once"), light.expect("changes"));
            for (at, (a, b)) in packed.chunks(4).zip(light.chunks(4)).enumerate() {
                let near = (0..3).all(|i| a[i].abs_diff(b[i]) <= 6);
                assert!(near, "{mode:?}, pixel {at}: {a:?} {b:?}");
            }
            drop(player);
            // From now on without the pipe, over more than one round.
            let mut count = 0;
            let mut player = start(mode);
            let again = watch(&mut player, |frame| {
                assert!(matches!(frame, Frame::Picture(_)));
                count += 1;
                count > 40
            });
            assert!(again.is_some());
        }
        std::fs::remove_dir_all(&folder).unwrap();
    }

    #[test]
    fn a_file_that_is_no_video_ends_the_player() {
        let path =
            std::env::temp_dir().join(format!("ricebowl-novideo-{}.mp4", std::process::id()));
        std::fs::write(&path, b"text").unwrap();
        let mut player = Player::start_in(path.clone(), WallpaperMode::Fill, (1920, 1080), None);
        let limit = Instant::now() + Duration::from_secs(20);
        while player.wait(Instant::now()).is_some() && Instant::now() < limit {
            assert!(player.next(Instant::now()).is_none());
            std::thread::sleep(Duration::from_millis(10));
        }
        let _ = std::fs::remove_file(&path);
        assert!(player.ended);
    }
}
