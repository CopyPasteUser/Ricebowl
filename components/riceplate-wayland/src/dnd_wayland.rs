//! wl_data_device drag-and-drop target glue for the native desktop canvas.
//! The policy and offer tracking are in `dnd`; this file only performs the
//! protocol requests and the bounded, non-blocking payload read. Clipboard
//! selections stay entirely in `native_clipboard`.
use std::{
    io::Read,
    os::{fd::AsFd, unix::net::UnixStream},
    process::{Command, Stdio},
    time::Instant,
};

use wayland_client::protocol::{
    wl_data_device_manager::DndAction, wl_data_offer::WlDataOffer, wl_surface::WlSurface,
};

use smithay_client_toolkit::shell::WaylandSurface;

use crate::{dnd, osd, RicePlate, WatchedLaunch};

/// A drop whose `text/uri-list` payload is still arriving.
struct Reading {
    offer: WlDataOffer,
    action: dnd::Action,
    reader: UnixStream,
    data: dnd::Incoming,
}

#[derive(Default)]
pub(crate) struct DropTarget {
    tracker: dnd::Tracker<WlDataOffer>,
    reading: Option<Reading>,
}

impl DropTarget {
    /// True only while a payload is being read: wakes the loop briefly, never
    /// otherwise (no resident polling).
    pub fn reading(&self) -> bool {
        self.reading.is_some()
    }

    pub fn owns(&self, offer: &WlDataOffer) -> bool {
        self.tracker.owns(offer)
    }

    pub fn set_action(&mut self, offer: &WlDataOffer, action: DndAction) {
        self.tracker.set_action(offer, action);
    }

    /// Abandon any drag in progress (seat or keyboard capability lost).
    pub fn cancel(&mut self) {
        if let Some(offer) = self.tracker.leave() {
            offer.destroy();
        }
        if let Some(reading) = self.reading.take() {
            reading.offer.destroy();
        }
    }
}

fn trace(message: std::fmt::Arguments<'_>) {
    if std::env::var("RICEBOWL_DE_TRACE_DND").as_deref() == Ok("1") {
        eprintln!("RicePlate: dnd {message}");
    }
}

impl RicePlate {
    pub(crate) fn dnd_enter(
        &mut self,
        serial: u32,
        surface: &WlSurface,
        offer: Option<WlDataOffer>,
        x: f64,
        y: f64,
    ) {
        let Some(offer) = offer else {
            // enter without an offer (a drag of a client's private data).
            self.dnd_leave();
            return;
        };
        let mimes = self.clipboard.take_drag_offer(&offer);
        let on_desktop = self.file_desktop.is_some()
            && self
                .desktop_canvases
                .iter()
                .any(|canvas| canvas.surface.wl_surface() == surface);
        let (verdict, displaced) = self.dnd.tracker.enter(offer.clone(), &mimes, on_desktop);
        if let Some(old) = displaced {
            old.destroy();
        }
        match verdict {
            dnd::Verdict::Accept => {
                offer.accept(serial, Some(dnd::ACCEPTED_MIME.to_owned()));
                offer.set_actions(dnd::supported_actions(), dnd::preferred_action(false));
            }
            dnd::Verdict::Decline => {
                offer.accept(serial, None);
                offer.set_actions(DndAction::None, DndAction::None);
            }
        }
        trace(format_args!(
            "enter at ({x:.0}, {y:.0}) on_desktop={on_desktop} mimes={} verdict={verdict:?}",
            mimes.len()
        ));
    }

    pub(crate) fn dnd_motion(&mut self, x: f64, y: f64) {
        trace(format_args!("motion at ({x:.0}, {y:.0})"));
    }

    pub(crate) fn dnd_leave(&mut self) {
        if let Some(offer) = self.dnd.tracker.leave() {
            offer.destroy();
            trace(format_args!("leave"));
        }
    }

    pub(crate) fn dnd_drop(&mut self) {
        let Some(outcome) = self.dnd.tracker.drop_now() else {
            return;
        };
        let (offer, action) = match outcome {
            Ok(accepted) => accepted,
            Err((offer, accepted)) => {
                trace(format_args!("drop refused accepted={accepted}"));
                offer.destroy();
                if accepted {
                    self.show_failure(osd::Failure::DropFiles);
                }
                return;
            }
        };
        let Ok((reader, writer)) = UnixStream::pair() else {
            return self.dnd_fail(offer);
        };
        if reader.set_nonblocking(true).is_err() {
            return self.dnd_fail(offer);
        }
        offer.receive(dnd::ACCEPTED_MIME.to_owned(), writer.as_fd());
        drop(writer);
        trace(format_args!("drop action={action:?}: reading payload"));
        self.dnd.reading = Some(Reading {
            offer,
            action,
            reader,
            data: dnd::Incoming::new(Instant::now()),
        });
    }

    /// Advance an outstanding payload read; never blocks the event loop.
    pub(crate) fn process_dnd(&mut self) {
        let Some(mut reading) = self.dnd.reading.take() else {
            return;
        };
        let mut chunk = [0_u8; 4096];
        loop {
            if reading.data.expired(Instant::now()) {
                trace(format_args!("payload timed out"));
                return self.dnd_fail(reading.offer);
            }
            match reading.reader.read(&mut chunk) {
                Ok(0) => break,
                Ok(n) => {
                    if reading.data.feed(&chunk[..n]) == dnd::Feed::Overflow {
                        trace(format_args!("payload over the byte cap"));
                        return self.dnd_fail(reading.offer);
                    }
                }
                Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                    self.dnd.reading = Some(reading);
                    return;
                }
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => {}
                Err(_) => return self.dnd_fail(reading.offer),
            }
        }
        let Reading {
            offer,
            action,
            data,
            ..
        } = reading;
        let bytes = data.into_bytes();
        trace(format_args!("payload {} bytes", bytes.len()));
        let planned = self
            .file_desktop
            .clone()
            .ok_or(dnd::Refusal::NoDesktop)
            .and_then(|desktop| {
                let paths = dnd::parse_uri_list(&bytes)?;
                dnd::plan(action, &paths, &desktop)
            });
        let transfers = match planned {
            Ok(transfers) => transfers,
            Err(refusal) => {
                trace(format_args!("refused: {refusal}"));
                eprintln!("RicePlate: dropped files refused: {refusal}");
                return self.dnd_fail(offer);
            }
        };
        for transfer in &transfers {
            let child = Command::new("gio")
                .args(dnd::gio_argv(transfer))
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .spawn();
            match child {
                Ok(child) => {
                    trace(format_args!(
                        "{:?} {} -> {}",
                        transfer.action,
                        transfer.source.display(),
                        transfer.destination.display()
                    ));
                    // Watched until it exits: a failing gio is reported.
                    self.helper_launches.push(WatchedLaunch {
                        failure: osd::Failure::DropFiles,
                        started: Instant::now(),
                        window: None,
                        child,
                    });
                }
                Err(error) => {
                    eprintln!("RicePlate: cannot start gio for a dropped file: {error}");
                    self.show_failure(osd::Failure::DropFiles);
                }
            }
        }
        // The transfers are under way; tell the source the drop was taken.
        offer.finish();
        offer.destroy();
    }

    /// A failed drop: no `finish` (the source learns it was cancelled), one
    /// generic notice, details only in the process log.
    fn dnd_fail(&mut self, offer: WlDataOffer) {
        trace(format_args!("failure notice"));
        offer.destroy();
        self.show_failure(osd::Failure::DropFiles);
    }
}
