//! The light way to play a live wallpaper: `ffmpeg` converts the video once, in
//! the size of the screen, to H.264 without the costly parts (one reference, no
//! filters); from then on RicePlate decodes that copy itself. That takes a
//! fraction of the memory and processor time of an `ffmpeg` that runs along.
//!
//! The decoder is the system's libavcodec, which every `ffmpeg` brings. It is
//! loaded only when a video plays, and without it `wallpaper_video` keeps
//! playing through `ffmpeg`. Only functions and the leading struct fields that
//! are the same in all supported versions are used.

use std::ffi::{c_char, c_int, c_void, CStr};
use std::fs::File;
use std::io::{Read, Seek};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::time::{Duration, SystemTime};

/// What every access unit of the copy starts with (`aud=1`).
const DELIMITER: [u8; 5] = [0, 0, 0, 1, 9];
/// A larger piece is no picture of ours.
const MAX_UNIT: usize = 16 << 20;
const MAX_COPIES: usize = 6;
const MAX_COPIES_BYTES: u64 = 2 << 30;

#[repr(C)]
struct AvPacket {
    buf: *mut c_void,
    pts: i64,
    dts: i64,
    data: *mut u8,
    size: c_int,
}

#[repr(C)]
struct AvFrame {
    data: [*mut u8; 8],
    linesize: [c_int; 8],
    extended_data: *mut *mut u8,
    width: c_int,
    height: c_int,
    nb_samples: c_int,
    format: c_int,
}

const YUV420P: c_int = 0;

macro_rules! library {
    ($($name:ident: fn($($arg:ty),*) $(-> $ret:ty)?;)*) => {
        struct Library { $($name: unsafe extern "C" fn($($arg),*) $(-> $ret)?,)* }
        impl Library {
            /// SAFETY: `handle` comes from `dlopen` of a libavcodec whose
            /// functions have these signatures.
            unsafe fn bind(handle: *mut c_void) -> Option<Self> {
                Some(Self { $($name: {
                    let name = concat!(stringify!($name), "\0");
                    let symbol = libc::dlsym(handle, name.as_ptr().cast());
                    if symbol.is_null() { return None; }
                    std::mem::transmute::<*mut c_void, unsafe extern "C" fn($($arg),*) $(-> $ret)?>(symbol)
                },)* })
            }
        }
    };
}

library! {
    avcodec_find_decoder_by_name: fn(*const c_char) -> *const c_void;
    avcodec_alloc_context3: fn(*const c_void) -> *mut c_void;
    avcodec_open2: fn(*mut c_void, *const c_void, *mut c_void) -> c_int;
    avcodec_free_context: fn(*mut *mut c_void);
    avcodec_send_packet: fn(*mut c_void, *const AvPacket) -> c_int;
    avcodec_receive_frame: fn(*mut c_void, *mut AvFrame) -> c_int;
    av_packet_alloc: fn() -> *mut AvPacket;
    av_packet_free: fn(*mut *mut AvPacket);
    av_packet_unref: fn(*mut AvPacket);
    av_new_packet: fn(*mut AvPacket, c_int) -> c_int;
    av_frame_alloc: fn() -> *mut AvFrame;
    av_frame_free: fn(*mut *mut AvFrame);
    av_opt_set: fn(*mut c_void, *const c_char, *const c_char, c_int) -> c_int;
    av_log_set_level: fn(c_int);
}

fn library() -> Option<&'static Library> {
    static LIBRARY: OnceLock<Option<Library>> = OnceLock::new();
    LIBRARY
        .get_or_init(|| {
            // ffmpeg 4.0 to 8.x.
            (58..=62).rev().find_map(|version| {
                let name = format!("libavcodec.so.{version}\0");
                // SAFETY: a terminated name; the library stays loaded for good.
                unsafe {
                    let handle = libc::dlopen(name.as_ptr().cast(), libc::RTLD_NOW);
                    if handle.is_null() {
                        return None;
                    }
                    let library = Library::bind(handle)?;
                    (library.av_log_set_level)(8); // only what is fatal
                    let decoder = (library.avcodec_find_decoder_by_name)(c"h264".as_ptr());
                    (!decoder.is_null()).then_some(library)
                }
            })
        })
        .as_ref()
}

pub fn available() -> bool {
    library().is_some()
}

/// One decoded picture; its memory goes back to the decoder when dropped.
pub struct Picture {
    frame: *mut AvFrame,
    free: unsafe extern "C" fn(*mut *mut AvFrame),
}

// SAFETY: a picture has one owner, and libavutil counts its buffers atomically.
unsafe impl Send for Picture {}

impl Drop for Picture {
    fn drop(&mut self) {
        // SAFETY: allocated by `av_frame_alloc` and owned by this picture.
        unsafe { (self.free)(&mut self.frame) };
    }
}

impl Picture {
    fn fits(&self, size: (u32, u32)) -> bool {
        // SAFETY: a frame the decoder has filled.
        let frame = unsafe { &*self.frame };
        frame.format == YUV420P
            && (frame.width, frame.height) == (even(size.0) as c_int, even(size.1) as c_int)
            && frame.data[..3].iter().all(|plane| !plane.is_null())
            && frame.linesize[0] >= frame.width
            && frame.linesize[1..3].iter().all(|l| *l >= frame.width / 2)
    }

    /// Write the beginning of line `y` as BGRX; `out` is at most one line long.
    pub fn row(&self, y: usize, out: &mut [u8]) {
        // SAFETY: `fits` was checked by the decoder, so each plane holds
        // `linesize` bytes for every line; `y` and the length are checked here.
        unsafe {
            let frame = &*self.frame;
            let pixels = out.len() / 4;
            assert!(y < frame.height as usize && pixels <= frame.width as usize);
            let line = |plane: usize, y: usize, len: usize| {
                let start = frame.data[plane].add(y * frame.linesize[plane] as usize);
                std::slice::from_raw_parts(start, len)
            };
            let half = pixels.div_ceil(2);
            to_bgrx(
                line(0, y, pixels),
                line(1, y / 2, half),
                line(2, y / 2, half),
                out,
            );
        }
    }
}

const STEP: usize = 16;

// BT.709, limited range: what the copy is made with. Sixteen-bit factors that
// leave four bits for the fraction.
const LUMA: i16 = 9539;
const RED_V: i16 = 14686;
const GREEN_U: i16 = 1747;
const GREEN_V: i16 = 4366;
const BLUE_U: i16 = 17305;

#[cfg(target_arch = "x86_64")]
fn block(y: &[u8; STEP], u: &[u8; STEP / 2], v: &[u8; STEP / 2], out: &mut [u8; STEP * 4]) {
    use std::arch::x86_64::*;
    // SAFETY: SSE2 belongs to every x86-64 processor; the loads and stores are
    // unaligned and exactly as long as the arrays.
    unsafe {
        let zero = _mm_setzero_si128();
        let times = |value, factor: i16| _mm_mulhi_epi16(value, _mm_set1_epi16(factor));
        let y = _mm_loadu_si128(y.as_ptr().cast());
        let luma = |wide| {
            let shifted = _mm_slli_epi16::<7>(_mm_sub_epi16(wide, _mm_set1_epi16(16)));
            _mm_add_epi16(times(shifted, LUMA), _mm_set1_epi16(8))
        };
        let (y0, y1) = (
            luma(_mm_unpacklo_epi8(y, zero)),
            luma(_mm_unpackhi_epi8(y, zero)),
        );
        let chroma = |plane: &[u8; STEP / 2]| {
            let wide = _mm_unpacklo_epi8(_mm_loadl_epi64(plane.as_ptr().cast()), zero);
            _mm_slli_epi16::<7>(_mm_sub_epi16(wide, _mm_set1_epi16(128)))
        };
        let (u, v) = (chroma(u), chroma(v));
        // Each colour value counts for two pixels.
        let add = |part| {
            _mm_packus_epi16(
                _mm_srai_epi16::<4>(_mm_adds_epi16(y0, _mm_unpacklo_epi16(part, part))),
                _mm_srai_epi16::<4>(_mm_adds_epi16(y1, _mm_unpackhi_epi16(part, part))),
            )
        };
        let b = add(times(u, BLUE_U));
        let g = add(_mm_sub_epi16(
            zero,
            _mm_add_epi16(times(u, GREEN_U), times(v, GREEN_V)),
        ));
        let r = add(times(v, RED_V));
        let x = _mm_set1_epi8(-1);
        let (bg0, bg1) = (_mm_unpacklo_epi8(b, g), _mm_unpackhi_epi8(b, g));
        let (rx0, rx1) = (_mm_unpacklo_epi8(r, x), _mm_unpackhi_epi8(r, x));
        for (index, part) in [
            _mm_unpacklo_epi16(bg0, rx0),
            _mm_unpackhi_epi16(bg0, rx0),
            _mm_unpacklo_epi16(bg1, rx1),
            _mm_unpackhi_epi16(bg1, rx1),
        ]
        .into_iter()
        .enumerate()
        {
            _mm_storeu_si128(out.as_mut_ptr().add(index * 16).cast(), part);
        }
    }
}

#[cfg(any(test, not(target_arch = "x86_64")))]
fn block_plain(y: &[u8; STEP], u: &[u8; STEP / 2], v: &[u8; STEP / 2], out: &mut [u8; STEP * 4]) {
    let times = |value: i16, factor: i16| ((i32::from(value) * i32::from(factor)) >> 16) as i16;
    let byte = |value: i16| (value >> 4).clamp(0, 255) as u8;
    for (i, pixel) in out.chunks_exact_mut(4).enumerate() {
        let luma = times((i16::from(y[i]) - 16) << 7, LUMA) + 8;
        let cb = (i16::from(u[i / 2]) - 128) << 7;
        let cr = (i16::from(v[i / 2]) - 128) << 7;
        pixel[0] = byte(luma + times(cb, BLUE_U));
        pixel[1] = byte(luma - (times(cb, GREEN_U) + times(cr, GREEN_V)));
        pixel[2] = byte(luma + times(cr, RED_V));
        pixel[3] = 255;
    }
}

#[cfg(not(target_arch = "x86_64"))]
use block_plain as block;

fn to_bgrx(y: &[u8], u: &[u8], v: &[u8], out: &mut [u8]) {
    let whole = y.len() / STEP;
    for i in 0..whole {
        let (at, half) = (i * STEP, i * STEP / 2);
        block(
            y[at..at + STEP].try_into().expect("length"),
            u[half..half + STEP / 2].try_into().expect("length"),
            v[half..half + STEP / 2].try_into().expect("length"),
            (&mut out[at * 4..(at + STEP) * 4])
                .try_into()
                .expect("length"),
        );
    }
    let at = whole * STEP;
    let rest = y.len() - at;
    if rest > 0 {
        let (mut ry, mut ru, mut rv) = ([0; STEP], [0; STEP / 2], [0; STEP / 2]);
        let mut pixels = [0; STEP * 4];
        ry[..rest].copy_from_slice(&y[at..]);
        ru[..u.len() - at / 2].copy_from_slice(&u[at / 2..]);
        rv[..v.len() - at / 2].copy_from_slice(&v[at / 2..]);
        block(&ry, &ru, &rv, &mut pixels);
        out[at * 4..].copy_from_slice(&pixels[..rest * 4]);
    }
}

/// Splits the copy into access units without loading all of it.
struct Units {
    file: File,
    buffer: Vec<u8>,
    start: usize,
    end: usize,
    finished: bool,
}

impl Units {
    fn open(path: &Path) -> std::io::Result<Self> {
        Ok(Self {
            file: File::open(path)?,
            buffer: vec![0; 128 << 10],
            start: 0,
            end: 0,
            finished: false,
        })
    }

    fn rewind(&mut self) -> std::io::Result<()> {
        (self.start, self.end, self.finished) = (0, 0, false);
        self.file.rewind()
    }

    /// `None` at the end of the file.
    fn next(&mut self) -> std::io::Result<Option<&[u8]>> {
        let mut looked = DELIMITER.len();
        loop {
            let held = &self.buffer[self.start..self.end];
            let from = looked.min(held.len());
            let found = held[from..]
                .windows(DELIMITER.len())
                .position(|w| w == DELIMITER)
                .map(|at| from + at);
            let length = match found {
                Some(length) => length,
                None if self.finished && held.is_empty() => return Ok(None),
                None if self.finished => held.len(),
                None => {
                    looked = looked.max((held.len() + 1).saturating_sub(DELIMITER.len()));
                    self.fill()?;
                    continue;
                }
            };
            let start = self.start;
            self.start += length;
            return Ok(Some(&self.buffer[start..start + length]));
        }
    }

    fn fill(&mut self) -> std::io::Result<()> {
        self.buffer.copy_within(self.start..self.end, 0);
        (self.start, self.end) = (0, self.end - self.start);
        if self.end == self.buffer.len() {
            if self.end >= MAX_UNIT {
                return Err(std::io::Error::other("no picture in it"));
            }
            self.buffer.resize(self.end * 2, 0);
        }
        let count = self.file.read(&mut self.buffer[self.end..])?;
        self.end += count;
        self.finished = count == 0;
        Ok(())
    }
}

/// How many pictures the copy has.
pub fn count(path: &Path) -> std::io::Result<u64> {
    let mut units = Units::open(path)?;
    let mut count = 0;
    while units.next()?.is_some() {
        count += 1;
    }
    Ok(count)
}

pub struct Decoder {
    library: &'static Library,
    context: *mut c_void,
    packet: *mut AvPacket,
    units: Units,
    size: (u32, u32),
    /// Pictures since the start of the file; none in a whole round is an error.
    pictures: u64,
}

impl Decoder {
    /// Play the copy at `path`, whose pictures have `size`.
    pub fn open(path: &Path, size: (u32, u32)) -> Result<Self, String> {
        let library = library().ok_or("libavcodec is unavailable")?;
        let units = Units::open(path).map_err(|e| e.to_string())?;
        // SAFETY: plain libavcodec calls in their documented order; `Drop`
        // frees whatever was allocated, and accepts null.
        unsafe {
            let codec = (library.avcodec_find_decoder_by_name)(c"h264".as_ptr());
            let decoder = Self {
                library,
                context: (library.avcodec_alloc_context3)(codec),
                packet: (library.av_packet_alloc)(),
                units,
                size,
                pictures: 0,
            };
            if decoder.context.is_null() || decoder.packet.is_null() {
                return Err("out of memory".to_owned());
            }
            let set = |name: &CStr, value: &CStr| {
                (library.av_opt_set)(decoder.context, name.as_ptr(), value.as_ptr(), 0)
            };
            // One thread: more would each keep pictures of their own.
            set(c"threads", c"1");
            set(c"flags", c"+low_delay");
            if (library.avcodec_open2)(decoder.context, codec, std::ptr::null_mut()) < 0 {
                return Err("libavcodec does not start".to_owned());
            }
            Ok(decoder)
        }
    }

    /// The next picture; after the last one the first follows.
    pub fn next(&mut self) -> Result<Picture, String> {
        loop {
            if let Some(picture) = self.receive()? {
                self.pictures += 1;
                return Ok(picture);
            }
            let library = self.library;
            let Some(unit) = self.units.next().map_err(|e| e.to_string())? else {
                if std::mem::take(&mut self.pictures) == 0 {
                    return Err("the converted copy is damaged".to_owned());
                }
                self.units.rewind().map_err(|e| e.to_string())?;
                continue;
            };
            // SAFETY: `av_new_packet` makes room for `unit` plus padding.
            let sent = unsafe {
                if (library.av_new_packet)(self.packet, unit.len() as c_int) < 0 {
                    return Err("out of memory".to_owned());
                }
                std::ptr::copy_nonoverlapping(unit.as_ptr(), (*self.packet).data, unit.len());
                let sent = (library.avcodec_send_packet)(self.context, self.packet);
                (library.av_packet_unref)(self.packet);
                sent
            };
            if sent < 0 {
                return Err("the converted copy is damaged".to_owned());
            }
        }
    }

    fn receive(&mut self) -> Result<Option<Picture>, String> {
        // SAFETY: a fresh frame, freed by `Picture`; the context is open.
        let picture = unsafe {
            let frame = (self.library.av_frame_alloc)();
            if frame.is_null() {
                return Err("out of memory".to_owned());
            }
            let picture = Picture {
                frame,
                free: self.library.av_frame_free,
            };
            if (self.library.avcodec_receive_frame)(self.context, frame) < 0 {
                return Ok(None);
            }
            picture
        };
        if picture.fits(self.size) {
            Ok(Some(picture))
        } else {
            Err("the converted copy has another format".to_owned())
        }
    }
}

impl Drop for Decoder {
    fn drop(&mut self) {
        // SAFETY: both were allocated by the library or are null.
        unsafe {
            (self.library.av_packet_free)(&mut self.packet);
            (self.library.avcodec_free_context)(&mut self.context);
        }
    }
}

/// H.264 with 4:2:0 colour has even sides.
pub fn even(side: u32) -> u32 {
    side.div_ceil(2) * 2
}

pub fn cache_dir() -> Option<PathBuf> {
    let base = std::env::var_os("XDG_CACHE_HOME")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| Some(PathBuf::from(std::env::var_os("HOME")?).join(".cache")))?;
    Some(base.join("ricebowl").join("live-wallpaper"))
}

/// Where the copy of `video` made with `filter` belongs. A changed video or
/// screen size gets another name.
pub fn copy_path(folder: &Path, video: &Path, filter: &str) -> Option<PathBuf> {
    use std::hash::{Hash, Hasher};
    let info = video.metadata().ok()?;
    let mut name = String::new();
    for salt in 0..2u8 {
        // Fixed keys: the same name in every session.
        let mut hasher = std::hash::DefaultHasher::new();
        (salt, video, info.len(), info.modified().ok()?, filter).hash(&mut hasher);
        name.push_str(&format!("{:016x}", hasher.finish()));
    }
    Some(folder.join(name + ".h264"))
}

/// Remove converted copies that were not played for the longest time, and
/// unfinished ones an earlier session left behind.
pub fn tidy(folder: &Path, keep: &Path) {
    let Ok(entries) = std::fs::read_dir(folder) else {
        return;
    };
    let mut copies = Vec::new();
    for path in entries.flatten().map(|entry| entry.path()) {
        let Ok(info) = path.symlink_metadata() else {
            continue;
        };
        let used = info.modified().unwrap_or(SystemTime::UNIX_EPOCH);
        match path.extension().and_then(|e| e.to_str()) {
            Some("part") if used.elapsed().is_ok_and(|t| t > Duration::from_secs(86400)) => {
                let _ = std::fs::remove_file(&path);
            }
            Some("h264") if path != keep => copies.push((used, info.len(), path)),
            _ => {}
        }
    }
    copies.sort_by(|a, b| b.0.cmp(&a.0));
    let mut bytes = keep.metadata().map_or(0, |info| info.len());
    for (index, (_, size, path)) in copies.into_iter().enumerate() {
        bytes += size;
        if index + 1 >= MAX_COPIES || bytes > MAX_COPIES_BYTES {
            let _ = std::fs::remove_file(path);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> PathBuf {
        let path = std::env::temp_dir().join(format!("ricebowl-{name}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&path);
        std::fs::create_dir_all(&path).unwrap();
        path
    }

    #[test]
    fn converts_colours() {
        // Black, white and the BT.709 primaries, long enough for block and rest.
        for (yuv, rgb) in [
            ([16u8, 128, 128], [0u8, 0, 0]),
            ([235, 128, 128], [255, 255, 255]),
            ([63, 102, 240], [255, 0, 0]),
            ([173, 42, 26], [0, 255, 0]),
            ([32, 240, 118], [0, 0, 255]),
            ([126, 128, 128], [128, 128, 128]),
        ] {
            let mut out = vec![0; 21 * 4];
            to_bgrx(&[yuv[0]; 21], &[yuv[1]; 11], &[yuv[2]; 11], &mut out);
            for pixel in out.chunks(4) {
                for (have, want) in [(pixel[2], rgb[0]), (pixel[1], rgb[1]), (pixel[0], rgb[2])] {
                    assert!(have.abs_diff(want) <= 3, "{yuv:?}: {pixel:?}");
                }
                assert_eq!(pixel[3], 255);
            }
        }
    }

    #[test]
    fn vector_and_plain_conversion_agree() {
        for seed in 0..=255u8 {
            let y = std::array::from_fn(|i| seed.wrapping_add(i as u8 * 17));
            let u = std::array::from_fn(|i| seed.wrapping_mul(3).wrapping_add(i as u8 * 36));
            let v = std::array::from_fn(|i| seed.wrapping_mul(7).wrapping_sub(i as u8 * 36));
            let (mut fast, mut plain) = ([0; STEP * 4], [0; STEP * 4]);
            block(&y, &u, &v, &mut fast);
            block_plain(&y, &u, &v, &mut plain);
            assert_eq!(fast, plain, "{seed}");
        }
    }

    #[test]
    fn splits_at_delimiters_across_reads() {
        let folder = folder("units");
        let path = folder.join("a.h264");
        let sizes = [10, 200_000, 7, 131_072, 300_001];
        let mut data = Vec::new();
        for size in sizes {
            data.extend(DELIMITER);
            data.resize(data.len() + size - DELIMITER.len(), 7);
        }
        std::fs::write(&path, &data).unwrap();
        let mut units = Units::open(&path).unwrap();
        for _ in 0..2 {
            for size in sizes {
                assert_eq!(units.next().unwrap().unwrap().len(), size);
            }
            assert!(units.next().unwrap().is_none());
            units.rewind().unwrap();
        }
        assert_eq!(count(&path).unwrap(), 5);
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn a_damaged_copy_is_an_error() {
        let folder = folder("damaged");
        let path = folder.join("a.h264");
        for data in [
            &b""[..],
            b"text",
            &[0, 0, 0, 1, 9, 16, 0, 0, 0, 1, 0x65, 1, 2, 3],
        ] {
            std::fs::write(&path, data).unwrap();
            if let Ok(mut decoder) = Decoder::open(&path, (64, 64)) {
                assert!(decoder.next().is_err());
            }
        }
        std::fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn tidy_keeps_the_newest_and_foreign_files() {
        let folder = folder("tidy");
        let old = |days: u64| SystemTime::now() - Duration::from_secs(days * 86400);
        let make = |name: &str, days| {
            let path = folder.join(name);
            File::create(&path)
                .unwrap()
                .set_modified(old(days))
                .unwrap();
            path
        };
        for index in 1..=8 {
            make(&format!("{index}.h264"), index);
        }
        let keep = make("keep.h264", 90);
        let still = make("still.jpg", 90);
        let left = make("x.part", 2);
        let running = make("y.part", 0);
        tidy(&folder, &keep);
        let there: Vec<bool> = (1..=8)
            .map(|i| folder.join(format!("{i}.h264")).exists())
            .collect();
        assert_eq!(there, [true, true, true, true, true, false, false, false]);
        assert!(keep.exists() && still.exists() && running.exists() && !left.exists());
        std::fs::remove_dir_all(folder).unwrap();
    }
}
