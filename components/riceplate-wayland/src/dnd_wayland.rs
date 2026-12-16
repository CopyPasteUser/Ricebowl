//! wl_data_device drag-and-drop glue for the native desktop: drops onto the
//! desktop canvas, icons and taskbar, and drag-out of a Desktop file icon. The
//! policy and offer tracking are in `dnd`; this file only performs the
//! protocol requests, the bounded non-blocking payload read and the hand-off
//! to the existing file, trash, launch and pin paths. Clipboard selections
//! stay entirely in `native_clipboard`.
use std::{
    io::{Read, Write},
    os::{
        fd::{AsFd, AsRawFd},
        unix::net::UnixStream,
    },
    path::PathBuf,
    process::{Command, Stdio},
    time::Instant,
};

use wayland_client::{
    protocol::{
        wl_data_device_manager::DndAction,
        wl_data_offer::WlDataOffer,
        wl_data_source::{self, WlDataSource},
        wl_surface::WlSurface,
    },
    Connection, Dispatch, QueueHandle,
};

use smithay_client_toolkit::shell::WaylandSurface;

use crate::{
    desktop_layout::{self, inventory::Kind},
    dnd, input_core, installed_apps, menu_pins, native_menu, osd, RicePlate, WatchedLaunch,
    HELPER_START_WINDOW,
};

/// A drop whose `text/uri-list` payload is still arriving.
struct Reading {
    offer: WlDataOffer,
    action: dnd::Action,
    target: dnd::Target,
    reader: UnixStream,
    data: dnd::Incoming,
}

/// A drag RicePlate itself started: a Desktop file icon taken out of the
/// desktop. The source stays alive until the compositor ends the drag.
struct DragOut {
    source: WlDataSource,
    payload: Vec<u8>,
    /// Set when an application from a finder is dragged, not a Desktop file.
    app: Option<AppDrag>,
}

struct AppDrag {
    action: String,
    _icon: Option<crate::app_drag::DragIcon>,
}

/// User data of the drag sources RicePlate creates (the clipboard source has
/// `()`), so their events are routed to `DragOut` and never to the clipboard.
pub(crate) struct DragOutData;

#[derive(Default)]
pub(crate) struct DropTarget {
    tracker: dnd::Tracker<WlDataOffer>,
    reading: Option<Reading>,
    /// The surface of the current `enter` and its serial, for re-announcing
    /// acceptance as the pointer moves between targets on one surface.
    over: Option<(WlSurface, u32)>,
    /// Last pointer position on that surface.
    at: (f64, f64),
    drag_out: Option<DragOut>,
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

    pub fn dragging_out(&self) -> bool {
        self.drag_out.is_some()
    }

    /// The drag of an application's `.desktop` file has started.
    pub(crate) fn begin_app(
        &mut self,
        source: WlDataSource,
        action: String,
        path: &std::path::Path,
        icon: Option<crate::app_drag::DragIcon>,
    ) {
        trace(format_args!("app drag {action}"));
        self.drag_out = Some(DragOut {
            source,
            payload: dnd::uri_list_payload(&[path.to_path_buf()]),
            app: Some(AppDrag {
                action,
                _icon: icon,
            }),
        });
    }

    /// Abandon any drag in progress (seat or keyboard capability lost).
    pub fn cancel(&mut self) {
        if let Some(offer) = self.tracker.leave() {
            offer.destroy();
        }
        self.over = None;
        if let Some(reading) = self.reading.take() {
            reading.offer.destroy();
        }
        self.cancel_drag_out();
    }

    /// Escape (or losing the seat) during a drag out: destroying the source
    /// ends the compositor's drag without any drop. labwc 0.7.x gives the
    /// source no keyboard events during a drag (wlroots' drag grab swallows
    /// them), so today only a key that does reach RicePlate can use this.
    pub fn cancel_drag_out(&mut self) -> bool {
        match self.drag_out.take() {
            Some(drag) => {
                drag.source.destroy();
                true
            }
            None => false,
        }
    }
}

fn trace(message: std::fmt::Arguments<'_>) {
    if std::env::var("RICEBOWL_DE_TRACE_DND").as_deref() == Ok("1") {
        eprintln!("RicePlate: dnd {message}");
    }
}

/// Why a drop failed: the one fixed notice for the user, details for the log.
type Failed = (osd::Failure, String);

fn failed(failure: osd::Failure, why: impl std::fmt::Display) -> Failed {
    (failure, why.to_string())
}

impl RicePlate {
    /// What a drag over `surface` at `(x, y)` would drop onto.
    fn drop_target_at(&self, surface: &WlSurface, x: f64, y: f64) -> dnd::Target {
        if self
            .desktop_canvases
            .iter()
            .any(|canvas| canvas.surface.wl_surface() == surface)
        {
            return if self.file_desktop.is_some() {
                dnd::Target::Desktop
            } else {
                dnd::Target::None
            };
        }
        if let Some(icon) = self
            .icon_layers
            .iter()
            .find(|icon| icon.surface.wl_surface() == surface)
        {
            if icon.placed.is_none() {
                return dnd::Target::None;
            }
            let is_bin = self
                .recipe
                .desktop_icons
                .get(icon.recipe_index)
                .is_some_and(|recipe| recipe.action == "trash");
            return if is_bin {
                dnd::Target::RecycleBin
            } else {
                dnd::Target::Refused
            };
        }
        if let Some(file) = self
            .file_layers
            .iter()
            .find(|file| file.surface.wl_surface() == surface)
        {
            if file.placed.is_none() {
                return dnd::Target::None;
            }
            return if file.entry.kind == Kind::Directory {
                dnd::Target::Folder(file.entry.key.clone())
            } else {
                dnd::Target::Refused
            };
        }
        let (width, height, offset) = if surface == self.layer.wl_surface() {
            (self.width, self.height, self.task_offset)
        } else if let Some(mirror) = self
            .mirrors
            .iter()
            .find(|mirror| surface == mirror.surface.wl_surface())
        {
            (mirror.width, mirror.height, mirror.task_offset)
        } else {
            return dnd::Target::None;
        };
        // An auto-hidden taskbar shows only a reveal handle: not a target.
        if height < self.recipe.height {
            return dnd::Target::None;
        }
        let groups = self.grouped_tasks();
        let hit = input_core::panel_hit(&self.recipe, width, height, (x, y), groups.len(), offset);
        dnd::panel_target(hit, |index| {
            groups.get(index).map(|group| group.app_id.clone())
        })
    }

    /// Tell the compositor what this target accepts: the MIME type and the
    /// actions it advertises, or that nothing here is acceptable.
    fn announce_drop_target(
        offer: &WlDataOffer,
        serial: u32,
        verdict: dnd::Verdict,
        target: &dnd::Target,
    ) {
        match verdict {
            dnd::Verdict::Accept => {
                let (supported, preferred) = dnd::actions_for(target);
                offer.accept(serial, Some(dnd::ACCEPTED_MIME.to_owned()));
                offer.set_actions(supported, preferred);
            }
            dnd::Verdict::Decline => {
                offer.accept(serial, None);
                offer.set_actions(DndAction::None, DndAction::None);
            }
        }
    }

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
        let target = self.drop_target_at(surface, x, y);
        let (verdict, displaced) = self
            .dnd
            .tracker
            .enter(offer.clone(), &mimes, target.clone());
        if let Some(old) = displaced {
            old.destroy();
        }
        Self::announce_drop_target(&offer, serial, verdict, &target);
        self.dnd.over = Some((surface.clone(), serial));
        self.dnd.at = (x, y);
        trace(format_args!(
            "enter at ({x:.0}, {y:.0}) on_desktop={} target={} mimes={} verdict={verdict:?}",
            target == dnd::Target::Desktop,
            target_name(&target),
            mimes.len()
        ));
    }

    pub(crate) fn dnd_motion(&mut self, x: f64, y: f64) {
        trace(format_args!("motion at ({x:.0}, {y:.0})"));
        self.dnd.at = (x, y);
        let Some((surface, serial)) = self.dnd.over.clone() else {
            return;
        };
        let Some(offer) = self.dnd.tracker.current().map(|(offer, _)| offer.clone()) else {
            return;
        };
        let target = self.drop_target_at(&surface, x, y);
        if let Some(verdict) = self.dnd.tracker.retarget(&offer, target.clone()) {
            Self::announce_drop_target(&offer, serial, verdict, &target);
            trace(format_args!(
                "target {} verdict={verdict:?}",
                target_name(&target)
            ));
        }
    }

    pub(crate) fn dnd_leave(&mut self) {
        self.dnd.over = None;
        if let Some(offer) = self.dnd.tracker.leave() {
            offer.destroy();
            trace(format_args!("leave"));
        }
    }

    pub(crate) fn dnd_drop(&mut self, qh: &QueueHandle<Self>) {
        let over = self.dnd.over.take();
        let Some(outcome) = self.dnd.tracker.drop_now() else {
            return;
        };
        let (offer, action, target) = match outcome {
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
        let app = self
            .dnd
            .drag_out
            .as_ref()
            .and_then(|drag| drag.app.as_ref());
        if let Some(action) = app.map(|app| app.action.clone()) {
            trace(format_args!("app dropped on {}", target_name(&target)));
            match target {
                dnd::Target::Desktop | dnd::Target::Refused | dnd::Target::Folder(_) => {
                    offer.finish();
                    let canvas = over.and_then(|(surface, _)| {
                        self.desktop_canvases
                            .iter()
                            .find(|canvas| canvas.surface.wl_surface() == &surface)
                    });
                    let output = canvas
                        .and_then(|canvas| canvas.bound_output.clone())
                        .or_else(|| self.primary_output.clone().filter(|_| canvas.is_some()));
                    let at = output.map(|output| (output, self.dnd.at));
                    self.drop_app_on_desktop(&action, at, qh);
                }
                dnd::Target::Pins => {
                    offer.finish();
                    self.drop_app_on_pins(&action, qh);
                }
                // The bin, a program or nothing: the application stays put.
                _ => {}
            }
            offer.destroy();
            return;
        }
        if self.dnd.drag_out.is_some()
            && matches!(
                target,
                dnd::Target::Desktop | dnd::Target::Refused | dnd::Target::None
            )
        {
            // Our own icon dropped back on the desktop (or on another icon):
            // that is the way to cancel a drag out, not an error. The icon
            // is already at its saved cell.
            trace(format_args!(
                "drag out dropped back on the desktop: cancelled"
            ));
            offer.destroy();
            return;
        }
        if target == dnd::Target::Refused || target == dnd::Target::None {
            // An icon that cannot take files: the drop was accepted on the
            // wire only so this refusal is visible. No `finish`, so the
            // source learns the drop was cancelled and keeps its data.
            trace(format_args!("drop refused: nothing can be dropped here"));
            eprintln!(
                "RicePlate: dropped files refused: {:?}",
                dnd::Refusal::NotHere
            );
            offer.destroy();
            self.show_failure(osd::Failure::DropNotHere);
            return;
        }
        let Ok((reader, writer)) = UnixStream::pair() else {
            return self.dnd_fail(offer, osd::Failure::DropFiles);
        };
        if reader.set_nonblocking(true).is_err() {
            return self.dnd_fail(offer, osd::Failure::DropFiles);
        }
        offer.receive(dnd::ACCEPTED_MIME.to_owned(), writer.as_fd());
        drop(writer);
        trace(format_args!(
            "drop action={action:?} target={}: reading payload",
            target_name(&target)
        ));
        self.dnd.reading = Some(Reading {
            offer,
            action,
            target,
            reader,
            data: dnd::Incoming::new(Instant::now()),
        });
    }

    /// Advance an outstanding payload read; never blocks the event loop.
    pub(crate) fn process_dnd(&mut self, qh: &wayland_client::QueueHandle<Self>) {
        let Some(mut reading) = self.dnd.reading.take() else {
            return;
        };
        let mut chunk = [0_u8; 4096];
        loop {
            if reading.data.expired(Instant::now()) {
                trace(format_args!("payload timed out"));
                return self.dnd_fail(reading.offer, osd::Failure::DropFiles);
            }
            match reading.reader.read(&mut chunk) {
                Ok(0) => break,
                Ok(n) => {
                    if reading.data.feed(&chunk[..n]) == dnd::Feed::Overflow {
                        trace(format_args!("payload over the byte cap"));
                        return self.dnd_fail(reading.offer, osd::Failure::DropFiles);
                    }
                }
                Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                    self.dnd.reading = Some(reading);
                    return;
                }
                Err(error) if error.kind() == std::io::ErrorKind::Interrupted => {}
                Err(_) => return self.dnd_fail(reading.offer, osd::Failure::DropFiles),
            }
        }
        let Reading {
            offer,
            action,
            target,
            data,
            ..
        } = reading;
        let bytes = data.into_bytes();
        trace(format_args!("payload {} bytes", bytes.len()));
        let handled = dnd::parse_uri_list(&bytes)
            .map_err(|refusal| failed(osd::Failure::DropFiles, refusal))
            .and_then(|paths| match &target {
                dnd::Target::Desktop => self.drop_on_desktop(action, &paths),
                dnd::Target::Folder(key) => self.drop_on_folder(action, key, &paths),
                dnd::Target::RecycleBin => self.drop_on_bin(paths, qh),
                dnd::Target::Task(app_id) => self.drop_on_task(app_id, &paths),
                dnd::Target::Pins => self.drop_on_pins(&paths, qh),
                dnd::Target::Refused | dnd::Target::None => {
                    Err(failed(osd::Failure::DropNotHere, dnd::Refusal::NotHere))
                }
            });
        match handled {
            Ok(()) => {
                // The drop is under way; tell the source it was taken.
                offer.finish();
                offer.destroy();
            }
            Err((failure, why)) => {
                trace(format_args!("refused: {why}"));
                eprintln!("RicePlate: dropped files refused: {why}");
                self.dnd_fail(offer, failure);
            }
        }
    }

    /// A failed drop: no `finish` (the source learns it was cancelled), one
    /// generic notice, details only in the process log.
    fn dnd_fail(&mut self, offer: WlDataOffer, failure: osd::Failure) {
        trace(format_args!("failure notice"));
        offer.destroy();
        self.show_failure(failure);
    }

    fn drop_on_desktop(&mut self, action: dnd::Action, paths: &[PathBuf]) -> Result<(), Failed> {
        let desktop = self
            .file_desktop
            .clone()
            .ok_or_else(|| failed(osd::Failure::DropFiles, dnd::Refusal::NoDesktop))?;
        let transfers = dnd::plan(action, paths, &desktop)
            .map_err(|refusal| failed(osd::Failure::DropFiles, refusal))?;
        self.start_transfers(&transfers);
        Ok(())
    }

    /// A drop on a folder icon: the same plan (never overwriting, canonical
    /// regular sources only) with the folder as destination. The folder is
    /// re-verified against the live inventory, never trusted from the enter.
    pub(crate) fn drop_on_folder(
        &mut self,
        action: dnd::Action,
        key: &desktop_layout::inventory::Key,
        paths: &[PathBuf],
    ) -> Result<(), Failed> {
        let folder = (|| {
            let desktop = self.file_desktop.as_deref()?;
            let snapshot = self.file_snapshot.as_ref()?;
            let entry = snapshot.entries.iter().find(|entry| &entry.key == key)?;
            desktop_layout::actions::verified_directory(snapshot, desktop, entry).ok()
        })()
        .ok_or_else(|| {
            failed(
                osd::Failure::DropFiles,
                "the folder changed or is not usable",
            )
        })?;
        let transfers = dnd::plan(action, paths, &folder)
            .map_err(|refusal| failed(osd::Failure::DropFiles, refusal))?;
        self.start_transfers(&transfers);
        Ok(())
    }

    /// Run planned transfers with `gio`, each watched until it exits so a
    /// failing one is reported (the only honest answer to "did it copy?").
    fn start_transfers(&mut self, transfers: &[dnd::Transfer]) {
        for transfer in transfers {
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
    }

    /// A drop on the Recycle Bin: validate, then ask with the SAME separate
    /// confirmation dialog the Desktop's own Trash uses. Nothing is trashed
    /// until the user confirms it, and `gio trash` is watched afterwards.
    fn drop_on_bin(
        &mut self,
        paths: Vec<PathBuf>,
        qh: &wayland_client::QueueHandle<Self>,
    ) -> Result<(), Failed> {
        desktop_layout::actions::prepare_trash_paths(&paths)
            .map_err(|error| failed(osd::Failure::Trash, error))?;
        if self.luna_dialog.is_some() || self.trash_in_flight() {
            return Err(failed(
                osd::Failure::Trash,
                "another dialog or file operation is active",
            ));
        }
        if self.open_drop_trash_dialog(paths, qh) {
            trace(format_args!("bin: confirmation open"));
            Ok(())
        } else {
            Err(failed(
                osd::Failure::Trash,
                "the confirmation could not open",
            ))
        }
    }

    /// A drop on a task button: `gio launch <desktop-file> <file>...` for the
    /// installed application that button belongs to. No match, or an app
    /// that takes no files, is reported instead of launching it blind.
    fn drop_on_task(&mut self, app_id: &str, paths: &[PathBuf]) -> Result<(), Failed> {
        dnd::verify_all(paths).map_err(|refusal| failed(osd::Failure::DropOpen, refusal))?;
        self.menu_state.refresh_apps();
        let app = installed_apps::app_for_app_id(&self.menu_state.apps, app_id)
            .ok_or_else(|| failed(osd::Failure::DropOpen, dnd::Refusal::NoApplication))?;
        if !installed_apps::accepts_files(&app.path) {
            return Err(failed(osd::Failure::DropOpen, dnd::Refusal::NotFileApp));
        }
        trace(format_args!(
            "open {} file(s) with {}",
            paths.len(),
            app.action
        ));
        let spawned = Command::new("gio")
            .args(dnd::launch_argv(&app.path, paths))
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .spawn();
        self.watch_helper(
            osd::Failure::AppStart,
            Some(HELPER_START_WINDOW),
            spawned,
            "launch an application for dropped files",
        );
        Ok(())
    }

    /// A `.desktop` file dropped on Start or the empty taskbar: pin the
    /// installed app with that desktop-file ID to the Start Pinned list, with
    /// the same validated, rollback-safe storage as the menu's own pin. The
    /// dropped file's contents are never read or executed.
    fn drop_on_pins(
        &mut self,
        paths: &[PathBuf],
        qh: &wayland_client::QueueHandle<Self>,
    ) -> Result<(), Failed> {
        dnd::require_desktop_files(paths)
            .map_err(|refusal| failed(osd::Failure::PinItem, refusal))?;
        let Some(menu) = self.recipe.menu.as_ref() else {
            return Err(failed(osd::Failure::PinItem, "this rice has no Start menu"));
        };
        self.menu_state.refresh_apps();
        let previous = self.menu_state.pins.clone();
        let mut changed = false;
        for path in paths {
            let Some(action) = installed_apps::app_for_desktop_file(&self.menu_state.apps, path)
                .map(|app| app.action.clone())
            else {
                self.menu_state.pins = previous;
                return Err(failed(
                    osd::Failure::PinItem,
                    dnd::Refusal::NotAnInstalledApp,
                ));
            };
            match self.menu_state.pin_installed_app(menu, &action) {
                native_menu::PinOutcome::Pinned => changed = true,
                native_menu::PinOutcome::AlreadyPinned => {}
                other => {
                    self.menu_state.pins = previous;
                    return Err(failed(osd::Failure::PinItem, format!("{other:?}")));
                }
            }
        }
        if changed {
            if let Err(error) = menu_pins::save(&self.recipe.id, menu, &self.menu_state.pins) {
                self.menu_state.pins = previous;
                return Err(failed(osd::Failure::PinItem, error));
            }
            trace(format_args!("pinned {} app(s)", paths.len()));
            if self.menu_state.visible {
                self.redraw_menu(qh);
            }
        }
        Ok(())
    }

    /// While a Desktop file icon is held and moved, the pointer entering the
    /// taskbar band turns the reorder into a drag out of the desktop: a real
    /// `wl_data_source` drag offering the file as `text/uri-list` (Copy only),
    /// started with the press serial. The icon returns to its saved cell at
    /// once, so neither a drop nor Escape leaves it moved.
    pub(crate) fn maybe_begin_drag_out(
        &mut self,
        layer_index: usize,
        desired: (u32, u32),
        qh: &QueueHandle<Self>,
    ) {
        if self.dnd.drag_out.is_some() || self.panel_collapsed {
            return;
        }
        let Some(drag) = self.file_drag.as_ref().filter(|drag| drag.moved) else {
            return;
        };
        let Some(layer) = self.file_layers.get(layer_index) else {
            return;
        };
        let Some(output) = layer
            .bound_output
            .as_ref()
            .or(self.primary_output.as_ref())
            .or(layer.output.as_ref())
        else {
            return;
        };
        let Some(size) = self.logical_output_size(output) else {
            return;
        };
        let pointer = (
            f64::from(desired.0) + drag.anchor.0,
            f64::from(desired.1) + drag.anchor.1,
        );
        if drag.press_serial == 0
            || !dnd::in_panel_band(pointer, size, self.recipe.top, self.recipe.height)
        {
            return;
        }
        let (key, serial) = (drag.key.clone(), drag.press_serial);
        let path = (|| {
            let desktop = self.file_desktop.as_deref()?;
            let snapshot = self.file_snapshot.as_ref()?;
            let entry = snapshot.entries.iter().find(|entry| entry.key == key)?;
            desktop_layout::actions::verified_drag_source(snapshot, desktop, entry).ok()
        })();
        let Some(path) = path else {
            return;
        };
        let origin = self.file_layers[layer_index].surface.wl_surface().clone();
        let Some(source) = self.clipboard.start_drag(&origin, None, serial, qh) else {
            return;
        };
        trace(format_args!("drag out {}", path.display()));
        self.dnd.drag_out = Some(DragOut {
            source,
            payload: dnd::uri_list_payload(&[path]),
            app: None,
        });
        // The reorder is abandoned: the icon is back at its saved cell.
        self.restore_file_drag(qh);
    }
}

fn target_name(target: &dnd::Target) -> &'static str {
    match target {
        dnd::Target::None => "none",
        dnd::Target::Desktop => "desktop",
        dnd::Target::RecycleBin => "recycle-bin",
        dnd::Target::Folder(_) => "folder",
        dnd::Target::Refused => "refused",
        dnd::Target::Task(_) => "task",
        dnd::Target::Pins => "pins",
    }
}

/// Events of the drag RicePlate started. The payload is the one validated
/// `text/uri-list` line; the write never blocks the event loop.
impl Dispatch<WlDataSource, DragOutData> for RicePlate {
    fn event(
        state: &mut Self,
        source: &WlDataSource,
        event: wl_data_source::Event,
        _: &DragOutData,
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
        match event {
            wl_data_source::Event::Send { mime_type, fd } => {
                let Some(drag) = state
                    .dnd
                    .drag_out
                    .as_ref()
                    .filter(|drag| &drag.source == source && mime_type == dnd::ACCEPTED_MIME)
                else {
                    return;
                };
                // SAFETY: a valid descriptor we own; O_NONBLOCK so a stalled
                // receiver can never hold the event loop.
                unsafe {
                    let flags = libc::fcntl(fd.as_raw_fd(), libc::F_GETFL);
                    if flags >= 0 {
                        libc::fcntl(fd.as_raw_fd(), libc::F_SETFL, flags | libc::O_NONBLOCK);
                    }
                }
                let mut file = std::fs::File::from(fd);
                let wrote = file.write_all(&drag.payload).is_ok();
                trace(format_args!(
                    "drag-out sent {} bytes ok={wrote}",
                    drag.payload.len()
                ));
            }
            wl_data_source::Event::Cancelled | wl_data_source::Event::DndFinished => {
                trace(format_args!("drag-out ended"));
                if state
                    .dnd
                    .drag_out
                    .as_ref()
                    .is_some_and(|drag| &drag.source == source)
                {
                    state.dnd.drag_out = None;
                }
                source.destroy();
            }
            _ => {}
        }
    }
}
