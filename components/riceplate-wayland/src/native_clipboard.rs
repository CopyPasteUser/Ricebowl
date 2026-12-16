//! Focus-scoped, event-driven wl_data_device clipboard for native Luna editors.
//! No wl-copy helper, persistent clipboard daemon, shell, or local fake paste.
//! All untrusted remote bytes remain private until an EOF-terminated,
//! bounded UTF-8 transfer is validated atomically by luna_dialog::State.
use std::{
    io::{Read, Write},
    os::fd::AsFd,
    os::unix::net::UnixStream,
    time::{Duration, Instant},
};

use wayland_client::{
    protocol::{
        wl_data_device::{self, WlDataDevice},
        wl_data_device_manager::{self, WlDataDeviceManager},
        wl_data_offer::{self, WlDataOffer},
        wl_data_source::{self, WlDataSource},
        wl_seat, wl_surface,
    },
    Connection, Dispatch, QueueHandle,
};

use crate::{luna_dialog, RicePlate};

const UTF8: &str = "text/plain;charset=utf-8";
const PLAIN: &str = "text/plain";
const MAX_BYTES: usize = luna_dialog::MAX_INPUT * 4;
const TRANSFER_TIMEOUT: Duration = Duration::from_secs(3);

fn valid_copy(text: &str) -> bool {
    !text.is_empty() && text.len() <= MAX_BYTES
}

fn decode_transfer(bytes: Vec<u8>) -> Option<String> {
    if bytes.is_empty() || bytes.len() > MAX_BYTES {
        return None;
    }
    String::from_utf8(bytes).ok()
}

struct Pending {
    reader: UnixStream,
    bytes: Vec<u8>,
    started: Instant,
    target: wl_surface::WlSurface,
    prior_text: String,
    prior_cursor: usize,
    prior_anchor: Option<usize>,
}

pub(crate) struct Completed {
    pub target: wl_surface::WlSurface,
    pub text: String,
    pub prior_text: String,
    pub prior_cursor: usize,
    pub prior_anchor: Option<usize>,
}

pub(crate) struct Clipboard {
    manager: Option<WlDataDeviceManager>,
    device: Option<WlDataDevice>,
    source: Option<WlDataSource>,
    owned_text: Option<String>,
    offers: Vec<(WlDataOffer, Vec<String>)>,
    selected: Option<WlDataOffer>,
    pending: Option<Pending>,
}

impl Clipboard {
    pub fn new(manager: Option<WlDataDeviceManager>) -> Self {
        Self {
            manager,
            device: None,
            source: None,
            owned_text: None,
            offers: Vec::new(),
            selected: None,
            pending: None,
        }
    }

    pub fn attach(&mut self, seat: &wl_seat::WlSeat, qh: &QueueHandle<RicePlate>) {
        if self.device.is_none() {
            if let Some(manager) = self.manager.as_ref() {
                self.device = Some(manager.get_data_device(seat, qh, ()));
            }
        }
    }

    pub fn detach(&mut self) {
        self.cancel_paste();
        if let Some(source) = self.source.take() {
            source.destroy();
        }
        self.owned_text = None;
        for (offer, _) in self.offers.drain(..) {
            offer.destroy();
        }
        self.selected = None;
        if let Some(device) = self.device.take() {
            device.release();
        }
    }

    /// An active compositor keyboard serial authorizes this selection. Never
    /// mutate the editor before this request is created successfully.
    pub fn copy(&mut self, text: &str, serial: u32, qh: &QueueHandle<RicePlate>) -> bool {
        if !valid_copy(text) {
            return false;
        }
        let (Some(manager), Some(device)) = (self.manager.as_ref(), self.device.as_ref()) else {
            return false;
        };
        let source = manager.create_data_source(qh, ());
        source.offer(UTF8.to_owned());
        source.offer(PLAIN.to_owned());
        device.set_selection(Some(&source), serial);
        if let Some(old) = self.source.replace(source) {
            old.destroy();
        }
        self.owned_text = Some(text.to_owned());
        self.cancel_paste();
        true
    }

    /// Start a drag of `text/uri-list` (Copy only) from `origin`, authorised
    /// by the compositor's pointer-button press `serial`. The caller owns the
    /// returned source until the compositor reports the drag finished or
    /// cancelled. Its events carry `DragOutData`, never the clipboard's `()`.
    pub fn start_drag(
        &self,
        origin: &wl_surface::WlSurface,
        icon: Option<&wl_surface::WlSurface>,
        serial: u32,
        qh: &QueueHandle<RicePlate>,
    ) -> Option<WlDataSource> {
        let (manager, device) = (self.manager.as_ref()?, self.device.as_ref()?);
        let source = manager.create_data_source(qh, crate::dnd_wayland::DragOutData);
        source.offer(crate::dnd::ACCEPTED_MIME.to_owned());
        source.set_actions(wl_data_device_manager::DndAction::Copy);
        device.start_drag(Some(&source), origin, icon, serial);
        Some(source)
    }

    pub fn cancel_paste(&mut self) {
        self.pending = None;
    }

    pub fn paste_pending(&self) -> bool {
        self.pending.is_some()
    }

    /// Request a genuine wl_data_offer.receive, not a cached local clipboard
    /// approximation. The transfer is asynchronous and never blocks Wayland
    /// event dispatch while another application owns the selection.
    pub fn begin_paste(
        &mut self,
        target: &wl_surface::WlSurface,
        state: &luna_dialog::State,
    ) -> bool {
        // Own a proxy handle before clearing the previous pending transfer;
        // otherwise the immutable borrow of self.selected spans cancel_paste().
        let Some(offer) = self.selected.clone() else {
            return false;
        };
        let Some((_, types)) = self.offers.iter().find(|(proxy, _)| proxy == &offer) else {
            return false;
        };
        let mime = if types.iter().any(|m| m == UTF8) {
            UTF8
        } else if types.iter().any(|m| m == PLAIN) {
            PLAIN
        } else {
            return false;
        };
        let Ok((reader, writer)) = UnixStream::pair() else {
            return false;
        };
        if reader.set_nonblocking(true).is_err() {
            return false;
        }
        self.cancel_paste();
        offer.receive(mime.to_owned(), writer.as_fd());
        drop(writer);
        self.pending = Some(Pending {
            reader,
            bytes: Vec::with_capacity(MAX_BYTES),
            started: Instant::now(),
            target: target.clone(),
            prior_text: state.input.clone(),
            prior_cursor: state.cursor,
            prior_anchor: state.selection_anchor,
        });
        true
    }

    /// Called only while one paste is outstanding; a short deadline wakes
    /// the existing event loop instead of starting a resident polling task.
    pub fn poll(&mut self, now: Instant) -> Option<Completed> {
        let mut pending = self.pending.take()?;
        if now.duration_since(pending.started) >= TRANSFER_TIMEOUT {
            return None;
        }
        let mut chunk = [0_u8; 1024];
        loop {
            match pending.reader.read(&mut chunk) {
                Ok(0) => {
                    let text = decode_transfer(pending.bytes)?;
                    return Some(Completed {
                        target: pending.target,
                        text,
                        prior_text: pending.prior_text,
                        prior_cursor: pending.prior_cursor,
                        prior_anchor: pending.prior_anchor,
                    });
                }
                Ok(n) => {
                    if n > MAX_BYTES.saturating_sub(pending.bytes.len()) {
                        return None; // overflow is never a truncated paste
                    }
                    pending.bytes.extend_from_slice(&chunk[..n]);
                }
                Err(e) if e.kind() == std::io::ErrorKind::WouldBlock => {
                    self.pending = Some(pending);
                    return None;
                }
                Err(_) => return None,
            }
        }
    }

    /// Hand a drag offer to `dnd` at `wl_data_device.enter`. It leaves the
    /// clipboard bookkeeping for good, so a selection change can never destroy
    /// an offer that is mid-drag. Returns the MIME types it announced.
    pub fn take_drag_offer(&mut self, offer: &WlDataOffer) -> Vec<String> {
        match self.offers.iter().position(|(proxy, _)| proxy == offer) {
            Some(index) if self.selected.as_ref() != Some(offer) => self.offers.remove(index).1,
            _ => Vec::new(),
        }
    }

    fn offer(&mut self, offer: WlDataOffer) {
        // Drag offers are not clipboard selections; do not accumulate them.
        if self.offers.len() >= 16 {
            // An active selection can never be evicted, otherwise a hostile
            // burst of unrelated drag offers leaks its proxy and invalidates
            // the only available paste target.
            if let Some(index) = self
                .offers
                .iter()
                .position(|(proxy, _)| self.selected.as_ref() != Some(proxy))
            {
                let (old, _) = self.offers.remove(index);
                old.destroy();
            }
        }
        self.offers.push((offer, Vec::new()));
    }

    fn select(&mut self, selected: Option<WlDataOffer>) {
        // A clipboard ownership change invalidates any incomplete transfer:
        // never apply bytes initiated against a no-longer-current source.
        self.cancel_paste();
        self.selected = selected.clone();
        let old = std::mem::take(&mut self.offers);
        for (offer, types) in old {
            if selected.as_ref() == Some(&offer) {
                self.offers.push((offer, types));
            } else {
                offer.destroy();
            }
        }
    }
}

impl Dispatch<WlDataDeviceManager, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &WlDataDeviceManager,
        _: wl_data_device_manager::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WlDataDevice, ()> for RicePlate {
    fn event(
        state: &mut Self,
        proxy: &WlDataDevice,
        event: wl_data_device::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if state.clipboard.device.as_ref() != Some(proxy) {
            return;
        }
        match event {
            wl_data_device::Event::DataOffer { id } => state.clipboard.offer(id),
            wl_data_device::Event::Selection { id } => state.clipboard.select(id),
            // Drag and drop is a separate path (`dnd`): dropped data is never
            // interpreted as clipboard text and never touches `offers`.
            wl_data_device::Event::Enter {
                serial,
                surface,
                x,
                y,
                id,
            } => state.dnd_enter(serial, &surface, id, x, y),
            wl_data_device::Event::Motion { x, y, .. } => state.dnd_motion(x, y),
            wl_data_device::Event::Leave => state.dnd_leave(),
            wl_data_device::Event::Drop => state.dnd_drop(qh),
            _ => {}
        }
    }

    // wl_data_device.data_offer (opcode 0) creates a new Wayland proxy.
    // Dispatch must register its child user data before decoding the event;
    // the default handler panics on the first foreign clipboard owner.
    wayland_client::event_created_child!(RicePlate, WlDataDevice, [
        0 => (WlDataOffer, ()),
    ]);
}

impl Dispatch<WlDataOffer, ()> for RicePlate {
    fn event(
        state: &mut Self,
        offer: &WlDataOffer,
        event: wl_data_offer::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            wl_data_offer::Event::Offer { mime_type } => {
                if let Some((_, types)) = state
                    .clipboard
                    .offers
                    .iter_mut()
                    .find(|(proxy, _)| proxy == offer)
                {
                    if types.len() < 16 && mime_type.len() < 128 {
                        types.push(mime_type);
                    }
                }
            }
            // The compositor's negotiated drag action for the offer `dnd` owns.
            wl_data_offer::Event::Action {
                dnd_action: wayland_client::WEnum::Value(action),
            } if state.dnd.owns(offer) => state.dnd.set_action(offer, action),
            _ => {}
        }
    }
}

impl Dispatch<WlDataSource, ()> for RicePlate {
    fn event(
        state: &mut Self,
        source: &WlDataSource,
        event: wl_data_source::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        if state.clipboard.source.as_ref() != Some(source) {
            return;
        }
        match event {
            wl_data_source::Event::Send { mime_type, fd } => {
                let mut file = std::fs::File::from(fd);
                if mime_type == UTF8 || mime_type == PLAIN {
                    if let Some(text) = state.clipboard.owned_text.as_ref() {
                        let _ = file.write_all(text.as_bytes());
                    }
                }
            }
            wl_data_source::Event::Cancelled => {
                if let Some(source) = state.clipboard.source.take() {
                    source.destroy();
                }
                state.clipboard.owned_text = None;
            }
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn utf8_transfer_limit_covers_maximum_editor_scalars() {
        assert_eq!(MAX_BYTES, 768);
        assert_eq!("🧪".repeat(luna_dialog::MAX_INPUT).len(), MAX_BYTES);
        assert!("🧪".repeat(luna_dialog::MAX_INPUT + 1).len() > MAX_BYTES);
    }
    #[test]
    fn malformed_and_oversized_transfers_are_rejected_as_whole_values() {
        assert!(!valid_copy(""));
        assert!(!valid_copy(&"A".repeat(MAX_BYTES + 1)));
        assert!(valid_copy("🌍abc"));
        assert!(decode_transfer(Vec::new()).is_none());
        assert!(decode_transfer(vec![b'x'; MAX_BYTES + 1]).is_none());
        assert!(decode_transfer(vec![0xff, 0xfe]).is_none());
        assert_eq!(
            decode_transfer("👩‍💻".as_bytes().to_vec()).as_deref(),
            Some("👩‍💻")
        );
    }
}
