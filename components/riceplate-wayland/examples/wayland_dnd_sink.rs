//! CI-only genuine drag-and-drop *sink* client: the other half of
//! `wayland_dnd_source`. A separate process that talks to RicePlate only
//! through labwc. It maps a small `wlr-layer-shell` surface in the overlay
//! layer over the right-hand end of the taskbar band (the one place a
//! Desktop icon can be dragged out to; a toplevel cannot be placed there),
//! accepts `text/uri-list` with the Copy action, and on a drop reads the
//! payload and reports it. Not installed with RicePlate and never run by the
//! desktop session.
//!
//! Usage: `wayland_dnd_sink [--decline]` (`--decline` accepts nothing, so a
//! drop must never arrive).
//!
//! Progress goes to stdout as `dnd-sink: ...` lines for the driving script:
//! `ready`, `enter MIME,MIME...`, `leave`, `drop`, `payload <text>` (CR and LF
//! shown as `\r` and `\n`) and the terminal `finished`. The process exits 0
//! after `finished` and 2 when the bounded 40 s run time elapses first.

use std::{
    error::Error,
    io::{Read, Write},
    os::fd::{AsFd, AsRawFd},
    time::{Duration, Instant},
};

use wayland_client::{
    globals::{registry_queue_init, GlobalListContents},
    protocol::{
        wl_buffer, wl_compositor, wl_data_device, wl_data_device_manager, wl_data_offer,
        wl_registry, wl_seat, wl_shm, wl_shm_pool, wl_surface,
    },
    Connection, Dispatch, QueueHandle,
};
use wayland_protocols_wlr::layer_shell::v1::client::{
    zwlr_layer_shell_v1::{self, ZwlrLayerShellV1},
    zwlr_layer_surface_v1::{self, Anchor, KeyboardInteractivity, ZwlrLayerSurfaceV1},
};

const WIDTH: u32 = 200;
const HEIGHT: u32 = 28;
const RUN_LIMIT: Duration = Duration::from_secs(40);
const MIME: &str = "text/uri-list";

struct Client {
    decline: bool,
    offers: Vec<(wl_data_offer::WlDataOffer, Vec<String>)>,
    current: Option<wl_data_offer::WlDataOffer>,
    configured: bool,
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
    wl_seat::WlSeat,
    wl_data_device_manager::WlDataDeviceManager,
    ZwlrLayerShellV1,
);

impl Dispatch<ZwlrLayerSurfaceV1, ()> for Client {
    fn event(
        state: &mut Self,
        surface: &ZwlrLayerSurfaceV1,
        event: zwlr_layer_surface_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let zwlr_layer_surface_v1::Event::Configure { serial, .. } = event {
            surface.ack_configure(serial);
            state.configured = true;
        }
    }
}

impl Dispatch<wl_data_offer::WlDataOffer, ()> for Client {
    fn event(
        state: &mut Self,
        offer: &wl_data_offer::WlDataOffer,
        event: wl_data_offer::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if let wl_data_offer::Event::Offer { mime_type } = event {
            if let Some((_, mimes)) = state.offers.iter_mut().find(|(o, _)| o == offer) {
                mimes.push(mime_type);
            }
        }
    }
}

impl Dispatch<wl_data_device::WlDataDevice, ()> for Client {
    fn event(
        state: &mut Self,
        _: &wl_data_device::WlDataDevice,
        event: wl_data_device::Event,
        _: &(),
        conn: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            wl_data_device::Event::DataOffer { id } => state.offers.push((id, Vec::new())),
            wl_data_device::Event::Enter { serial, id, .. } => {
                let Some(offer) = id else { return };
                let mimes = state
                    .offers
                    .iter()
                    .find(|(o, _)| o == &offer)
                    .map(|(_, m)| m.clone())
                    .unwrap_or_default();
                println!("dnd-sink: enter {}", mimes.join(","));
                if !state.decline && mimes.iter().any(|m| m == MIME) {
                    offer.accept(serial, Some(MIME.to_owned()));
                    offer.set_actions(
                        wl_data_device_manager::DndAction::Copy,
                        wl_data_device_manager::DndAction::Copy,
                    );
                } else {
                    offer.accept(serial, None);
                    offer.set_actions(
                        wl_data_device_manager::DndAction::None,
                        wl_data_device_manager::DndAction::None,
                    );
                }
                state.current = Some(offer);
            }
            wl_data_device::Event::Leave => {
                println!("dnd-sink: leave");
                state.current = None;
            }
            wl_data_device::Event::Drop => {
                println!("dnd-sink: drop");
                let Some(offer) = state.current.take() else {
                    return;
                };
                let Ok((mut reader, writer)) = std::os::unix::net::UnixStream::pair() else {
                    return;
                };
                offer.receive(MIME.to_owned(), writer.as_fd());
                drop(writer);
                let _ = conn.flush();
                let mut body = Vec::new();
                let _ = reader.set_read_timeout(Some(Duration::from_secs(5)));
                let _ = Read::take(&mut reader, 64 * 1024).read_to_end(&mut body);
                let text = String::from_utf8_lossy(&body)
                    .replace('\r', "\\r")
                    .replace('\n', "\\n");
                println!("dnd-sink: payload {text}");
                offer.finish();
                println!("dnd-sink: finished");
                state.done = Some(true);
            }
            _ => {}
        }
    }

    wayland_client::event_created_child!(Client, wl_data_device::WlDataDevice, [
        0 => (wl_data_offer::WlDataOffer, ()),
    ]);
}

fn shm_buffer(
    shm: &wl_shm::WlShm,
    qh: &QueueHandle<Client>,
) -> Result<wl_buffer::WlBuffer, Box<dyn Error>> {
    let stride = WIDTH as i32 * 4;
    let size = (stride * HEIGHT as i32) as usize;
    // SAFETY: memfd_create takes a NUL-terminated name and flags, and the
    // returned descriptor is immediately owned by `File`.
    let raw = unsafe { libc::memfd_create(c"rb-dnd-sink".as_ptr(), libc::MFD_CLOEXEC) };
    if raw < 0 {
        return Err("memfd_create failed".into());
    }
    // SAFETY: `raw` is a freshly created descriptor owned by nobody else.
    let file = unsafe { <std::fs::File as std::os::fd::FromRawFd>::from_raw_fd(raw) };
    file.set_len(size as u64)?;
    let pixel = 0xff2e_a05a_u32.to_le_bytes();
    let mut body = Vec::with_capacity(size);
    for _ in 0..(WIDTH * HEIGHT) {
        body.extend_from_slice(&pixel);
    }
    (&file).write_all(&body)?;
    let pool = shm.create_pool(file.as_fd(), size as i32, qh, ());
    let buffer = pool.create_buffer(
        0,
        WIDTH as i32,
        HEIGHT as i32,
        stride,
        wl_shm::Format::Xrgb8888,
        qh,
        (),
    );
    pool.destroy();
    Ok(buffer)
}

fn main() -> Result<(), Box<dyn Error>> {
    let decline = std::env::args().skip(1).any(|arg| arg == "--decline");
    let conn = Connection::connect_to_env()?;
    let (globals, mut queue) = registry_queue_init::<Client>(&conn)?;
    let qh = queue.handle();
    let compositor: wl_compositor::WlCompositor = globals.bind(&qh, 1..=4, ())?;
    let shm: wl_shm::WlShm = globals.bind(&qh, 1..=1, ())?;
    let shell: ZwlrLayerShellV1 = globals.bind(&qh, 1..=4, ())?;
    let seat: wl_seat::WlSeat = globals.bind(&qh, 1..=5, ())?;
    let manager: wl_data_device_manager::WlDataDeviceManager = globals.bind(&qh, 3..=3, ())?;
    let _device = manager.get_data_device(&seat, &qh, ());
    let surface = compositor.create_surface(&qh, ());
    let layer = shell.get_layer_surface(
        &surface,
        None,
        zwlr_layer_shell_v1::Layer::Overlay,
        "ricebowl-dnd-sink".to_owned(),
        &qh,
        (),
    );
    layer.set_anchor(Anchor::Bottom | Anchor::Right);
    layer.set_size(WIDTH, HEIGHT);
    layer.set_margin(0, 0, 1, 0);
    layer.set_exclusive_zone(-1);
    layer.set_keyboard_interactivity(KeyboardInteractivity::None);
    surface.commit();

    let mut client = Client {
        decline,
        offers: Vec::new(),
        current: None,
        configured: false,
        done: None,
    };
    let deadline = Instant::now() + RUN_LIMIT;
    while !client.configured {
        queue.blocking_dispatch(&mut client)?;
        if Instant::now() > deadline {
            return Err("no layer-shell configure".into());
        }
    }
    let buffer = shm_buffer(&shm, &qh)?;
    surface.attach(Some(&buffer), 0, 0);
    surface.damage_buffer(0, 0, WIDTH as i32, HEIGHT as i32);
    surface.commit();
    queue.roundtrip(&mut client)?;
    println!("dnd-sink: ready");
    std::io::stdout().flush()?;

    while client.done.is_none() {
        if Instant::now() > deadline {
            println!("dnd-sink: timeout");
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
