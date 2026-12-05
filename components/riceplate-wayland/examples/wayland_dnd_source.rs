//! CI-only genuine drag-and-drop *source* client for RicePlate's desktop drop
//! target. A separate process that talks to RicePlate only through labwc: it
//! opens an ordinary xdg_toplevel window, and on the first pointer button press
//! (delivered by a virtual pointer, see `wayland_pointer_click --drag-to`) it
//! starts a real `wl_data_device.start_drag` with the press serial, offering
//! `text/uri-list` (plus any `--also-offer` types). Not installed with RicePlate
//! and never run by the desktop session.
//!
//! Usage: `wayland_dnd_source [--actions copy|move|both] [--also-offer MIME]...
//! [--no-uri-list] [--app-id ID] URI_LINE...` (`--app-id` names the window's
//! task button, default `ricebowl-dnd-source`; each URI_LINE becomes one CRLF-terminated line
//! of the `text/uri-list` payload; the literal payload is sent as given, so
//! malformed lines can be exercised).
//!
//! Progress goes to stdout as `dnd-source: ...` lines for the driving script:
//! `ready`, `pointer-enter X Y`, `drag-started`, `target MIME|none`,
//! `action copy|move|ask|none`, `sent MIME BYTES`, `drop-performed` and the
//! terminal `finished` or `cancelled`. The process exits 0 after either, and 2
//! when the bounded 30 s run time elapses first.

use std::{
    error::Error,
    io::Write,
    os::fd::{AsFd, AsRawFd},
    time::{Duration, Instant},
};

use wayland_client::{
    globals::{registry_queue_init, GlobalListContents},
    protocol::{
        wl_buffer, wl_compositor, wl_data_device, wl_data_device_manager, wl_data_offer,
        wl_data_source, wl_pointer, wl_registry, wl_seat, wl_shm, wl_shm_pool, wl_surface,
    },
    Connection, Dispatch, QueueHandle, WEnum,
};
use wayland_protocols::xdg::shell::client::{xdg_surface, xdg_toplevel, xdg_wm_base};

const WIDTH: i32 = 480;
const HEIGHT: i32 = 320;
const RUN_LIMIT: Duration = Duration::from_secs(30);

struct Client {
    payload: Vec<u8>,
    mimes: Vec<String>,
    actions: wl_data_device_manager::DndAction,
    manager: wl_data_device_manager::WlDataDeviceManager,
    device: wl_data_device::WlDataDevice,
    surface: wl_surface::WlSurface,
    pointer: Option<wl_pointer::WlPointer>,
    source: Option<wl_data_source::WlDataSource>,
    configured: bool,
    ready: bool,
    started: bool,
    done: Option<bool>,
}

impl Dispatch<wl_registry::WlRegistry, GlobalListContents> for Client {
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

macro_rules! ignore_events {
    ($($proxy:ty),* $(,)?) => {$(
        impl Dispatch<$proxy, ()> for Client {
            fn event(
                _: &mut Self,
                _: &$proxy,
                _: <$proxy as wayland_client::Proxy>::Event,
                _: &(),
                _: &Connection,
                _: &QueueHandle<Self>,
            ) {
            }
        }
    )*};
}
ignore_events!(
    wl_compositor::WlCompositor,
    wl_shm::WlShm,
    wl_shm_pool::WlShmPool,
    wl_buffer::WlBuffer,
    wl_surface::WlSurface,
    wl_data_device_manager::WlDataDeviceManager,
    wl_data_offer::WlDataOffer,
    xdg_toplevel::XdgToplevel,
);

impl Dispatch<wl_seat::WlSeat, ()> for Client {
    fn event(
        state: &mut Self,
        seat: &wl_seat::WlSeat,
        event: wl_seat::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let wl_seat::Event::Capabilities {
            capabilities: WEnum::Value(caps),
        } = event
        {
            if caps.contains(wl_seat::Capability::Pointer) && state.pointer.is_none() {
                state.pointer = Some(seat.get_pointer(qh, ()));
            }
        }
    }
}

impl Dispatch<xdg_wm_base::XdgWmBase, ()> for Client {
    fn event(
        _: &mut Self,
        base: &xdg_wm_base::XdgWmBase,
        event: xdg_wm_base::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let xdg_wm_base::Event::Ping { serial } = event {
            base.pong(serial);
        }
    }
}

impl Dispatch<xdg_surface::XdgSurface, ()> for Client {
    fn event(
        state: &mut Self,
        surface: &xdg_surface::XdgSurface,
        event: xdg_surface::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let xdg_surface::Event::Configure { serial } = event {
            surface.ack_configure(serial);
            state.configured = true;
        }
    }
}

impl Dispatch<wl_pointer::WlPointer, ()> for Client {
    fn event(
        state: &mut Self,
        _: &wl_pointer::WlPointer,
        event: wl_pointer::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        match event {
            wl_pointer::Event::Enter {
                surface_x,
                surface_y,
                ..
            } => println!("dnd-source: pointer-enter {surface_x:.0} {surface_y:.0}"),
            wl_pointer::Event::Button {
                serial,
                state: WEnum::Value(wl_pointer::ButtonState::Pressed),
                ..
            } if !state.started && state.ready => {
                // The compositor-issued button serial is the only thing that
                // authorises a drag; nothing is faked here.
                state.started = true;
                let source = state.manager.create_data_source(qh, ());
                for mime in &state.mimes {
                    source.offer(mime.clone());
                }
                source.set_actions(state.actions);
                state
                    .device
                    .start_drag(Some(&source), &state.surface, None, serial);
                state.source = Some(source);
                println!("dnd-source: drag-started");
            }
            _ => {}
        }
    }
}

impl Dispatch<wl_data_device::WlDataDevice, ()> for Client {
    fn event(
        _: &mut Self,
        _: &wl_data_device::WlDataDevice,
        _: wl_data_device::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
    wayland_client::event_created_child!(Client, wl_data_device::WlDataDevice, [
        0 => (wl_data_offer::WlDataOffer, ()),
    ]);
}

impl Dispatch<wl_data_source::WlDataSource, ()> for Client {
    fn event(
        state: &mut Self,
        _: &wl_data_source::WlDataSource,
        event: wl_data_source::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            wl_data_source::Event::Target { mime_type } => println!(
                "dnd-source: target {}",
                mime_type.as_deref().unwrap_or("none")
            ),
            wl_data_source::Event::Action { dnd_action } => {
                let name = match dnd_action {
                    WEnum::Value(wl_data_device_manager::DndAction::Copy) => "copy",
                    WEnum::Value(wl_data_device_manager::DndAction::Move) => "move",
                    WEnum::Value(wl_data_device_manager::DndAction::Ask) => "ask",
                    _ => "none",
                };
                println!("dnd-source: action {name}");
            }
            wl_data_source::Event::Send { mime_type, fd } => {
                let mut file = std::fs::File::from(fd);
                let wrote = file.write_all(&state.payload).is_ok();
                println!(
                    "dnd-source: sent {mime_type} {} ok={wrote}",
                    state.payload.len()
                );
            }
            wl_data_source::Event::DndDropPerformed => println!("dnd-source: drop-performed"),
            wl_data_source::Event::DndFinished => {
                println!("dnd-source: finished");
                state.done = Some(true);
            }
            wl_data_source::Event::Cancelled => {
                println!("dnd-source: cancelled");
                state.done = Some(false);
            }
            _ => {}
        }
    }
}

fn shm_buffer(
    shm: &wl_shm::WlShm,
    qh: &QueueHandle<Client>,
) -> Result<wl_buffer::WlBuffer, Box<dyn Error>> {
    let stride = WIDTH * 4;
    let size = (stride * HEIGHT) as usize;
    // SAFETY: memfd_create takes a NUL-terminated name and flags, and the
    // returned descriptor is immediately owned by `File`.
    let raw = unsafe { libc::memfd_create(c"rb-dnd-source".as_ptr(), libc::MFD_CLOEXEC) };
    if raw < 0 {
        return Err("memfd_create failed".into());
    }
    // SAFETY: `raw` is a freshly created descriptor owned by nobody else.
    let file = unsafe { <std::fs::File as std::os::fd::FromRawFd>::from_raw_fd(raw) };
    file.set_len(size as u64)?;
    // Opaque, clearly visible body so a screenshot shows the source window.
    let pixel = 0xff8a_5cc2_u32.to_le_bytes();
    let mut body = Vec::with_capacity(size);
    for _ in 0..(WIDTH * HEIGHT) {
        body.extend_from_slice(&pixel);
    }
    (&file).write_all(&body)?;
    let pool = shm.create_pool(file.as_fd(), size as i32, qh, ());
    let buffer = pool.create_buffer(0, WIDTH, HEIGHT, stride, wl_shm::Format::Xrgb8888, qh, ());
    pool.destroy();
    Ok(buffer)
}

fn main() -> Result<(), Box<dyn Error>> {
    let mut actions = wl_data_device_manager::DndAction::Copy;
    let mut mimes: Vec<String> = vec!["text/uri-list".to_owned()];
    let mut lines: Vec<String> = Vec::new();
    let mut app_id = String::from("ricebowl-dnd-source");
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--actions" => {
                actions = match args.next().as_deref() {
                    Some("copy") => wl_data_device_manager::DndAction::Copy,
                    Some("move") => wl_data_device_manager::DndAction::Move,
                    Some("both") => {
                        wl_data_device_manager::DndAction::Copy
                            | wl_data_device_manager::DndAction::Move
                    }
                    _ => return Err("--actions copy|move|both".into()),
                }
            }
            "--also-offer" => mimes.push(args.next().ok_or("--also-offer needs a MIME type")?),
            "--no-uri-list" => mimes.retain(|mime| mime != "text/uri-list"),
            "--app-id" => app_id = args.next().ok_or("--app-id needs an application id")?,
            _ => lines.push(arg),
        }
    }
    let mut payload = Vec::new();
    for line in &lines {
        payload.extend_from_slice(line.as_bytes());
        payload.extend_from_slice(b"\r\n");
    }

    let conn = Connection::connect_to_env()?;
    let (globals, mut queue) = registry_queue_init::<Client>(&conn)?;
    let qh = queue.handle();
    let compositor: wl_compositor::WlCompositor = globals.bind(&qh, 1..=4, ())?;
    let shm: wl_shm::WlShm = globals.bind(&qh, 1..=1, ())?;
    let base: xdg_wm_base::XdgWmBase = globals.bind(&qh, 1..=1, ())?;
    let seat: wl_seat::WlSeat = globals.bind(&qh, 1..=5, ())?;
    let manager: wl_data_device_manager::WlDataDeviceManager = globals.bind(&qh, 3..=3, ())?;
    let device = manager.get_data_device(&seat, &qh, ());
    let surface = compositor.create_surface(&qh, ());
    let xdg = base.get_xdg_surface(&surface, &qh, ());
    let toplevel = xdg.get_toplevel(&qh, ());
    toplevel.set_title("RiceBowl DnD source".to_owned());
    toplevel.set_app_id(app_id);
    surface.commit();

    let mut client = Client {
        payload,
        mimes,
        actions,
        manager,
        device,
        surface: surface.clone(),
        pointer: None,
        source: None,
        configured: false,
        ready: false,
        started: false,
        done: None,
    };
    let deadline = Instant::now() + RUN_LIMIT;
    while !client.configured {
        queue.blocking_dispatch(&mut client)?;
        if Instant::now() > deadline {
            return Err("no xdg configure".into());
        }
    }
    let buffer = shm_buffer(&shm, &qh)?;
    surface.attach(Some(&buffer), 0, 0);
    surface.damage_buffer(0, 0, WIDTH, HEIGHT);
    surface.commit();
    queue.roundtrip(&mut client)?;
    client.ready = true;
    println!("dnd-source: ready");
    std::io::stdout().flush()?;

    while client.done.is_none() {
        if Instant::now() > deadline {
            println!("dnd-source: timeout");
            std::process::exit(2);
        }
        queue.flush()?;
        if let Some(guard) = queue.prepare_read() {
            // Bounded wait: 100 ms at a time so the run limit is enforced.
            let fd = guard.connection_fd().as_raw_fd();
            let mut poll = libc::pollfd {
                fd,
                events: libc::POLLIN,
                revents: 0,
            };
            // SAFETY: one valid pollfd for the live connection descriptor.
            let ready = unsafe { libc::poll(&mut poll, 1, 100) };
            if ready > 0 {
                guard.read()?;
            } else {
                drop(guard);
            }
        }
        queue.dispatch_pending(&mut client)?;
        std::io::stdout().flush()?;
    }
    Ok(())
}
