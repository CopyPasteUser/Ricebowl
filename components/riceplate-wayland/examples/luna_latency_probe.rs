//! Measurement-only helper (never installed, never called by the desktop session):
//! injects one real wlr virtual-pointer action into a running labwc and records how
//! long until a screen region visibly changes, using wlr-screencopy of that region.
//!
//! One process = one action type repeated for `--trials`. Per trial it
//!  1. moves the pointer to `--park` (click: to `--target`) and waits `--settle-ms`,
//!  2. captures the region twice and requires the two captures to be identical
//!     (the baseline; otherwise the trial is flagged `baseline_stable:false`),
//!  3. takes t0, sends the action (click: press+release at the target; hover: motion
//!     from park to the target) and captures the region in a tight loop until at
//!     least `--threshold` pixels differ from the baseline,
//!  4. reports `latency_ms` = t0 -> the screencopy `ready` event of the first
//!     capture that shows the change, and `prev_clean_ms` = t0 -> the last capture
//!     that did not (the true latency lies between the two when a capture reflects
//!     the compositor state at its ready time),
//!  5. undoes it (click at `--dismiss`, or pointer back to park) and checks that the
//!     region returned to the baseline (`closed_after`).
//!
//! This is input-injection -> compositor-output latency in the measured session. It is
//! NOT photon latency: no display scanout, panel response or input-device time.
//! Usage: luna_latency_probe --size WxH --region X,Y,W,H --target X,Y --park X,Y
//!        --action click|hover [--dismiss X,Y|target] [--trials N] [--threshold PX]
//!        [--timeout-ms MS] [--settle-ms MS] [--hold-ms MS] [--dump DIR]
//! Output: one JSON object per trial on stdout, then a `{"summary":...}` line.

use std::{
    error::Error,
    fs::File,
    os::fd::{AsFd, FromRawFd},
    time::{Duration, Instant},
};

use wayland_client::{
    globals::{registry_queue_init, GlobalListContents},
    protocol::{
        wl_buffer, wl_output, wl_pointer, wl_registry, wl_seat, wl_shm, wl_shm_pool::WlShmPool,
    },
    Connection, Dispatch, EventQueue, Proxy, QueueHandle,
};
use wayland_protocols_wlr::screencopy::v1::client::{
    zwlr_screencopy_frame_v1::{self, ZwlrScreencopyFrameV1},
    zwlr_screencopy_manager_v1::ZwlrScreencopyManagerV1,
};
use wayland_protocols_wlr::virtual_pointer::v1::client::{
    zwlr_virtual_pointer_manager_v1::ZwlrVirtualPointerManagerV1,
    zwlr_virtual_pointer_v1::ZwlrVirtualPointerV1,
};

#[derive(Default)]
struct State {
    info: Option<(wl_shm::Format, u32, u32, u32)>,
    buffer_done: bool,
    ready: bool,
    failed: bool,
}

impl Dispatch<wl_registry::WlRegistry, GlobalListContents> for State {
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
impl Dispatch<wl_seat::WlSeat, ()> for State {
    fn event(
        _: &mut Self,
        _: &wl_seat::WlSeat,
        _: wl_seat::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}
impl Dispatch<wl_output::WlOutput, ()> for State {
    fn event(
        _: &mut Self,
        _: &wl_output::WlOutput,
        _: wl_output::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}
impl Dispatch<wl_shm::WlShm, ()> for State {
    fn event(
        _: &mut Self,
        _: &wl_shm::WlShm,
        _: wl_shm::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}
impl Dispatch<wl_buffer::WlBuffer, ()> for State {
    fn event(
        _: &mut Self,
        _: &wl_buffer::WlBuffer,
        _: wl_buffer::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}
wayland_client::delegate_noop!(State: WlShmPool);
wayland_client::delegate_noop!(State: ZwlrScreencopyManagerV1);
wayland_client::delegate_noop!(State: ZwlrVirtualPointerManagerV1);
wayland_client::delegate_noop!(State: ZwlrVirtualPointerV1);

impl Dispatch<ZwlrScreencopyFrameV1, ()> for State {
    fn event(
        state: &mut Self,
        frame: &ZwlrScreencopyFrameV1,
        event: zwlr_screencopy_frame_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            zwlr_screencopy_frame_v1::Event::Buffer {
                format,
                width,
                height,
                stride,
            } => {
                if let Ok(format) = format.into_result() {
                    state.info = Some((format, width, height, stride));
                }
                if frame.version() < 3 {
                    state.buffer_done = true;
                }
            }
            zwlr_screencopy_frame_v1::Event::BufferDone => state.buffer_done = true,
            zwlr_screencopy_frame_v1::Event::Ready { .. } => state.ready = true,
            zwlr_screencopy_frame_v1::Event::Failed => state.failed = true,
            _ => {}
        }
    }
}

struct Shot {
    buffer: wl_buffer::WlBuffer,
    ptr: *mut u8,
    len: usize,
    _file: File,
}

struct Ctx {
    conn: Connection,
    queue: EventQueue<State>,
    qh: QueueHandle<State>,
    state: State,
    manager: ZwlrScreencopyManagerV1,
    output: wl_output::WlOutput,
    shm: wl_shm::WlShm,
    region: [i32; 4],
    shot: Option<Shot>,
    captures: u32,
}

impl Ctx {
    /// One screencopy of the region; returns (RGB bytes as copied, ready Instant).
    fn capture(&mut self) -> Result<(Vec<u8>, Instant), Box<dyn Error>> {
        self.state.buffer_done = false;
        self.state.ready = false;
        self.state.failed = false;
        self.state.info = None;
        let [x, y, w, h] = self.region;
        let frame = self
            .manager
            .capture_output_region(0, &self.output, x, y, w, h, &self.qh, ());
        while !self.state.buffer_done {
            self.queue.blocking_dispatch(&mut self.state)?;
            if self.state.failed {
                return Err("screencopy failed before buffer".into());
            }
        }
        let (format, width, height, stride) = self.state.info.ok_or("no buffer event")?;
        if self.shot.is_none() {
            let len = (stride * height) as usize;
            let fd =
                unsafe { libc::memfd_create(c"luna-latency-probe".as_ptr(), libc::MFD_CLOEXEC) };
            if fd < 0 {
                return Err("memfd_create failed".into());
            }
            let file = unsafe { File::from_raw_fd(fd) };
            file.set_len(len as u64)?;
            let ptr = unsafe {
                libc::mmap(
                    std::ptr::null_mut(),
                    len,
                    libc::PROT_READ | libc::PROT_WRITE,
                    libc::MAP_SHARED,
                    fd,
                    0,
                )
            };
            if ptr == libc::MAP_FAILED {
                return Err("mmap failed".into());
            }
            let pool = self.shm.create_pool(file.as_fd(), len as i32, &self.qh, ());
            let buffer = pool.create_buffer(
                0,
                width as i32,
                height as i32,
                stride as i32,
                format,
                &self.qh,
                (),
            );
            pool.destroy();
            self.shot = Some(Shot {
                buffer,
                ptr: ptr.cast(),
                len,
                _file: file,
            });
        }
        let shot = self.shot.as_ref().ok_or("no buffer")?;
        if shot.len < (stride * height) as usize {
            return Err("capture buffer changed size".into());
        }
        frame.copy(&shot.buffer);
        self.conn.flush()?;
        while !self.state.ready {
            self.queue.blocking_dispatch(&mut self.state)?;
            if self.state.failed {
                return Err("screencopy failed".into());
            }
        }
        let at = Instant::now();
        let bytes = unsafe { std::slice::from_raw_parts(shot.ptr, (stride * height) as usize) };
        // Keep the B,G,R of every pixel (4 bytes per pixel formats).
        let mut rgb = Vec::with_capacity((width * height * 3) as usize);
        for row in 0..height as usize {
            let base = row * stride as usize;
            for col in 0..width as usize {
                let p = base + col * 4;
                rgb.extend_from_slice(&bytes[p..p + 3]);
            }
        }
        frame.destroy();
        self.captures += 1;
        Ok((rgb, at))
    }
}

/// Debug aid (`--dump DIR`): the first three bytes of every captured pixel as a binary PPM.
/// The channel order follows the compositor's shm format, so colours may look swapped.
fn dump_ppm(path: &str, width: i32, height: i32, bgr: &[u8]) {
    let mut out = format!("P6\n{width} {height}\n255\n").into_bytes();
    for pixel in bgr.chunks_exact(3) {
        out.extend_from_slice(pixel);
    }
    let _ = std::fs::write(path, out);
}

fn changed(a: &[u8], b: &[u8]) -> usize {
    a.chunks_exact(3)
        .zip(b.chunks_exact(3))
        .filter(|(p, q)| p.iter().zip(q.iter()).any(|(x, y)| x.abs_diff(*y) >= 16))
        .count()
}

fn pair(value: &str, what: &str) -> Result<(i32, i32), Box<dyn Error>> {
    let (a, b) = value.split_once([',', 'x']).ok_or(what.to_string())?;
    Ok((a.parse()?, b.parse()?))
}

fn ms(duration: Duration) -> f64 {
    (duration.as_secs_f64() * 1e6).round() / 1e3
}

fn main() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args().skip(1);
    let (mut size, mut region, mut target, mut park, mut dismiss) = (None, None, None, None, None);
    let mut dismiss_by_target = false;
    let (mut action, mut trials, mut threshold, mut timeout_ms, mut settle_ms) =
        (String::new(), 10u32, 300usize, 3000u64, 600u64);
    let mut hold_ms = 60u64;
    let mut dump: Option<String> = None;
    while let Some(flag) = args.next() {
        let value = args.next().ok_or("flag without value")?;
        match flag.as_str() {
            "--size" => size = Some(pair(&value, "--size WxH")?),
            "--region" => {
                let v: Vec<i32> = value.split(',').map(str::parse).collect::<Result<_, _>>()?;
                if v.len() != 4 {
                    return Err("--region X,Y,W,H".into());
                }
                region = Some([v[0], v[1], v[2], v[3]]);
            }
            "--target" => target = Some(pair(&value, "--target X,Y")?),
            "--park" => park = Some(pair(&value, "--park X,Y")?),
            "--dismiss" if value == "target" => dismiss_by_target = true,
            "--dismiss" => dismiss = Some(pair(&value, "--dismiss X,Y|target")?),
            "--action" => action = value,
            "--trials" => trials = value.parse()?,
            "--threshold" => threshold = value.parse()?,
            "--timeout-ms" => timeout_ms = value.parse()?,
            "--settle-ms" => settle_ms = value.parse()?,
            "--hold-ms" => hold_ms = value.parse()?,
            "--dump" => dump = Some(value),
            _ => return Err(format!("unknown flag {flag}").into()),
        }
    }
    let (width, height) = size.ok_or("--size required")?;
    let region = region.ok_or("--region required")?;
    let target = target.ok_or("--target required")?;
    let park = park.ok_or("--park required")?;
    let click = match action.as_str() {
        "click" => true,
        "hover" => false,
        _ => return Err("--action click|hover".into()),
    };
    if !(1..=200).contains(&trials) || width < 1 || height < 1 {
        return Err("bad --trials/--size".into());
    }
    let dismiss = dismiss.unwrap_or(park);

    let conn = Connection::connect_to_env()?;
    let (globals, queue) = registry_queue_init::<State>(&conn)?;
    let qh = queue.handle();
    let pointer_manager: ZwlrVirtualPointerManagerV1 = globals.bind(&qh, 1..=2, ())?;
    let seat: wl_seat::WlSeat = globals.bind(&qh, 1..=9, ())?;
    let pointer = pointer_manager.create_virtual_pointer(Some(&seat), &qh, ());
    let mut ctx = Ctx {
        manager: globals.bind(&qh, 1..=3, ())?,
        output: globals.bind(&qh, 1..=4, ())?,
        shm: globals.bind(&qh, 1..=1, ())?,
        conn: conn.clone(),
        queue,
        qh: qh.clone(),
        state: State::default(),
        region,
        shot: None,
        captures: 0,
    };
    ctx.queue.roundtrip(&mut ctx.state)?;
    let epoch = Instant::now();
    let now_ms = move || epoch.elapsed().as_millis() as u32;
    let move_to = |ctx: &Ctx, (x, y): (i32, i32)| -> Result<(), Box<dyn Error>> {
        pointer.motion_absolute(now_ms(), x as u32, y as u32, width as u32, height as u32);
        pointer.frame();
        ctx.conn.flush()?;
        Ok(())
    };
    let button = |ctx: &Ctx, state: wl_pointer::ButtonState| -> Result<(), Box<dyn Error>> {
        pointer.button(now_ms(), 0x110, state);
        pointer.frame();
        ctx.conn.flush()?;
        Ok(())
    };
    let hold = Duration::from_millis(hold_ms);
    let settle = Duration::from_millis(settle_ms);
    let mut latencies = Vec::new();
    let mut completes: Vec<f64> = Vec::new();
    let mut cadence = Vec::new();
    for trial in 1..=trials {
        move_to(&ctx, if click { target } else { park })?;
        std::thread::sleep(settle);
        ctx.queue.roundtrip(&mut ctx.state)?;
        let (base_a, _) = ctx.capture()?;
        let (base, _) = ctx.capture()?;
        let stable = changed(&base_a, &base) == 0;
        ctx.captures = 0;
        let t0 = Instant::now();
        let mut released = !click;
        if click {
            button(&ctx, wl_pointer::ButtonState::Pressed)?;
        } else {
            move_to(&ctx, target)?;
        }
        let mut last_clean: Option<Instant> = None;
        let mut found = None;
        let mut captures_to_change = 0;
        let mut series: Vec<(Instant, usize)> = Vec::new();
        let mut prev_stamp = t0;
        let mut intervals = Vec::new();
        while t0.elapsed() < Duration::from_millis(timeout_ms) {
            if !released && t0.elapsed() >= hold {
                button(&ctx, wl_pointer::ButtonState::Released)?;
                released = true;
            }
            let (shot, at) = ctx.capture()?;
            intervals.push(ms(at.duration_since(prev_stamp)));
            prev_stamp = at;
            let diff = changed(&base, &shot);
            if diff >= threshold {
                found = Some((at, diff));
                captures_to_change = ctx.captures;
                series.push((at, diff));
                if let Some(dir) = &dump {
                    dump_ppm(
                        &format!("{dir}/t{trial}-base.ppm"),
                        region[2],
                        region[3],
                        &base,
                    );
                    dump_ppm(
                        &format!("{dir}/t{trial}-first.ppm"),
                        region[2],
                        region[3],
                        &shot,
                    );
                }
                // Keep capturing for 250 ms: the first change may be a partial paint.
                while at.elapsed() < Duration::from_millis(250) {
                    if !released && t0.elapsed() >= hold {
                        button(&ctx, wl_pointer::ButtonState::Released)?;
                        released = true;
                    }
                    let (more, more_at) = ctx.capture()?;
                    if let Some(dir) = &dump {
                        dump_ppm(
                            &format!("{dir}/t{trial}-last.ppm"),
                            region[2],
                            region[3],
                            &more,
                        );
                    }
                    series.push((more_at, changed(&base, &more)));
                }
                break;
            }
            last_clean = Some(at);
        }
        if !released {
            button(&ctx, wl_pointer::ButtonState::Released)?;
        }
        let final_diff = series.last().map_or(0, |entry| entry.1);
        let complete = series
            .iter()
            .find(|entry| entry.1 * 100 >= final_diff * 95)
            .map(|entry| entry.0);
        if click {
            if dismiss_by_target {
                std::thread::sleep(Duration::from_millis(150));
            } else {
                move_to(&ctx, dismiss)?;
                std::thread::sleep(Duration::from_millis(150));
            }
            button(&ctx, wl_pointer::ButtonState::Pressed)?;
            std::thread::sleep(hold);
            button(&ctx, wl_pointer::ButtonState::Released)?;
        } else {
            move_to(&ctx, park)?;
        }
        std::thread::sleep(Duration::from_millis(settle_ms.max(900)));
        ctx.queue.roundtrip(&mut ctx.state)?;
        let (after, _) = ctx.capture()?;
        let closed_after = changed(&base, &after) < threshold;
        if let Some(dir) = &dump {
            dump_ppm(
                &format!("{dir}/t{trial}-after.ppm"),
                region[2],
                region[3],
                &after,
            );
        }
        match found {
            Some((at, diff)) => {
                let latency = ms(at.duration_since(t0));
                let complete_ms = complete.map_or(latency, |c| ms(c.duration_since(t0)));
                latencies.push(latency);
                completes.push(complete_ms);
                cadence.extend(intervals.iter().skip(1).copied());
                println!(
                    "{{\"trial\":{trial},\"ok\":true,\"latency_ms\":{latency},\"complete_ms\":{complete_ms},\
\"prev_clean_ms\":{},\"changed_px\":{diff},\"final_changed_px\":{final_diff},\"captures\":{captures_to_change},\
\"baseline_stable\":{stable},\"closed_after\":{closed_after}}}",
                    last_clean.map_or("null".to_string(), |c| ms(c.duration_since(t0)).to_string())
                );
            }
            None => println!(
                "{{\"trial\":{trial},\"ok\":false,\"timeout_ms\":{timeout_ms},\"captures\":{},\
\"baseline_stable\":{stable},\"closed_after\":{closed_after}}}",
                ctx.captures
            ),
        }
    }
    latencies.sort_by(|a, b| a.total_cmp(b));
    cadence.sort_by(|a, b| a.total_cmp(b));
    completes.sort_by(|a, b| a.total_cmp(b));
    let med = |v: &Vec<f64>| {
        v.get(v.len() / 2)
            .map_or("null".to_string(), |value| value.to_string())
    };
    println!(
        "{{\"summary\":{{\"action\":\"{action}\",\"ok\":{},\"trials\":{trials},\"median_ms\":{},\
\"complete_median_ms\":{},\"capture_interval_median_ms\":{}}}}}",
        latencies.len(),
        med(&latencies),
        med(&completes),
        med(&cadence)
    );
    pointer.destroy();
    pointer_manager.destroy();
    conn.flush()?;
    Ok(())
}
