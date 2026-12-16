//! Drag an application from a finder (Start menu, search, Launchpad) to the
//! Desktop or the taskbar.
//!
//! A press on an application is only armed; the release starts it, and moving
//! further than a click does turns it into a real drag-and-drop of the
//! application's `.desktop` file, so other programs can take it too.
use wayland_client::{protocol::wl_surface::WlSurface, Proxy, QueueHandle};

use smithay_client_toolkit::{
    seat::pointer::PointerEventKind,
    shm::{slot::SlotPool, Shm},
};

use crate::{
    app_icons,
    desktop_layout::{self, inventory::Key},
    icon_positions, installed_apps, raster, recipe, Feature, RicePlate, BTN_LEFT,
};

/// Movement in logical pixels before a press counts as a drag.
const THRESHOLD: f64 = 8.0;
/// Logical edge of the icon under the pointer; painted at twice the size.
const ICON: u32 = 48;

/// A held left button on an application.
pub(crate) struct Press {
    action: String,
    surface: WlSurface,
    serial: u32,
    at: (f64, f64),
}

/// The icon the compositor moves with the pointer.
pub(crate) struct DragIcon {
    surface: WlSurface,
    _pool: SlotPool,
}

impl Drop for DragIcon {
    fn drop(&mut self) {
        self.surface.destroy();
    }
}

fn moved(from: (f64, f64), to: (f64, f64)) -> bool {
    (from.0 - to.0).abs() + (from.1 - to.1).abs() >= THRESHOLD
}

/// The Desktop cell coordinates for an icon whose middle is at `at`; Meridian
/// counts x from the right edge.
fn drop_cell(at: (f64, f64), screen: (u32, u32), mirrored: bool) -> (u32, u32) {
    let (width, height) = (
        f64::from(recipe::ICON_WIDTH),
        f64::from(recipe::ICON_HEIGHT),
    );
    let x = if mirrored {
        f64::from(screen.0) - at.0
    } else {
        at.0
    } - width / 2.0;
    let clamp = |value: f64, size: f64, screen: u32| {
        value
            .clamp(0.0, (f64::from(screen) - size).max(0.0))
            .round() as u32
    };
    (
        clamp(x, width, screen.0),
        clamp(at.1 - height / 2.0, height, screen.1),
    )
}

fn icon_pixels(path: &std::path::Path) -> Vec<u8> {
    let edge = ICON * 2;
    let mut pixels = vec![0; (edge * edge * 4) as usize];
    match app_icons::start_icon(path, edge) {
        Some(icon) => {
            for (to, from) in pixels.chunks_exact_mut(4).zip(icon.rgba.chunks_exact(4)) {
                let alpha = u32::from(from[3]);
                let shade = |value: u8| (u32::from(value) * alpha / 255) as u8;
                to.copy_from_slice(&[shade(from[2]), shade(from[1]), shade(from[0]), from[3]]);
            }
        }
        // No usable icon: a plain sheet still shows what is being moved.
        None => raster::fill_rounded_rect(
            &mut pixels,
            edge,
            edge,
            16,
            8,
            edge - 32,
            edge - 16,
            8,
            0xE0F0_F0F0,
        ),
    }
    pixels
}

impl DragIcon {
    fn new(surface: WlSurface, shm: &Shm, path: &std::path::Path) -> Option<Self> {
        let edge = ICON * 2;
        let mut pool = SlotPool::new((edge * edge * 4) as usize, shm).ok()?;
        let (buffer, canvas) = pool
            .create_buffer(
                edge as i32,
                edge as i32,
                (edge * 4) as i32,
                wayland_client::protocol::wl_shm::Format::Argb8888,
            )
            .ok()?;
        canvas.copy_from_slice(&icon_pixels(path));
        surface.set_buffer_scale(2);
        // The pointer holds the icon in its middle.
        if surface.version() >= 5 {
            surface.offset(-(ICON as i32) / 2, -(ICON as i32) / 2);
        }
        surface.damage_buffer(0, 0, edge as i32, edge as i32);
        buffer.attach_to(&surface).ok()?;
        Some(Self {
            surface,
            _pool: pool,
        })
    }

    pub(crate) fn surface(&self) -> &WlSurface {
        &self.surface
    }

    /// Only after `start_drag` gave the surface its role.
    pub(crate) fn show(&self) {
        self.surface.commit();
    }
}

impl RicePlate {
    /// Hold `action` until the button is released or the pointer moves away.
    /// False when it is not an application and acts on the press as before.
    pub(crate) fn arm_app_press(
        &mut self,
        action: &str,
        kind: &PointerEventKind,
        surface: &WlSurface,
        at: (f64, f64),
    ) -> bool {
        let PointerEventKind::Press { serial, .. } = *kind else {
            return false;
        };
        let app = match action {
            "internet" | "email" => self.menu_state.default_app(action),
            _ => None,
        };
        if app.is_none() && !action.starts_with("desktop:") {
            return false;
        }
        self.app_press = Some(Press {
            action: action.to_owned(),
            surface: surface.clone(),
            serial,
            at,
        });
        true
    }

    /// Follow an armed press on `surface`. `Some(action)` on its release.
    pub(crate) fn follow_app_press(
        &mut self,
        kind: &PointerEventKind,
        surface: &WlSurface,
        at: (f64, f64),
        qh: &QueueHandle<Self>,
    ) -> Option<String> {
        let press = self.app_press.as_ref()?;
        if &press.surface != surface {
            self.app_press = None;
            return None;
        }
        match kind {
            PointerEventKind::Motion { .. } if moved(press.at, at) => {
                let press = self.app_press.take()?;
                let action = match press.action.as_str() {
                    "internet" | "email" => {
                        self.menu_state.default_app(&press.action)?.action.clone()
                    }
                    _ => press.action,
                };
                self.start_app_drag(&action, &press.surface, press.serial, qh);
                None
            }
            PointerEventKind::Release { button, .. } if *button == BTN_LEFT => {
                self.app_press.take().map(|press| press.action)
            }
            PointerEventKind::Press { .. } | PointerEventKind::Leave { .. } => {
                self.app_press = None;
                None
            }
            _ => None,
        }
    }

    fn start_app_drag(
        &mut self,
        action: &str,
        origin: &WlSurface,
        serial: u32,
        qh: &QueueHandle<Self>,
    ) {
        if self.dnd.dragging_out() {
            return;
        }
        self.menu_state.refresh_apps();
        let Some(path) = self
            .menu_state
            .app_path(action)
            .map(std::path::Path::to_path_buf)
        else {
            return;
        };
        let icon = DragIcon::new(self.compositor.create_surface(qh), &self.shm, &path);
        let Some(source) =
            self.clipboard
                .start_drag(origin, icon.as_ref().map(DragIcon::surface), serial, qh)
        else {
            return;
        };
        if let Some(icon) = &icon {
            icon.show();
        }
        self.dnd.begin_app(source, action.to_owned(), &path, icon);
    }

    /// The application was dropped on the Desktop at `at` of `output`; without
    /// a position it takes the next free cell.
    pub(crate) fn drop_app_on_desktop(
        &mut self,
        action: &str,
        at: Option<(wayland_client::protocol::wl_output::WlOutput, (f64, f64))>,
        qh: &QueueHandle<Self>,
    ) {
        let before = self.file_positions.clone();
        self.freeze_file_cells();
        self.add_to_desktop(action, qh);
        let key = self.desktop_app_key(action);
        let (Some(key), Some((output, at))) = (key, at) else {
            return;
        };
        let name = self.outputs.info(&output).and_then(|info| info.name);
        let (Some(name), Some(screen)) = (name, self.logical_output_size(&output)) else {
            return;
        };
        let (x, y) = drop_cell(at, screen, self.recipe.has(Feature::MeridianDesktop));
        if self
            .file_positions
            .set(&key, &name, icon_positions::Coordinates { x, y })
            .is_err()
        {
            return;
        }
        self.sync_file_layers(qh);
        self.reflow_file_layers();
        self.settle_file_on_cell(&key);
        self.persist_file_drag(&before, qh);
    }

    fn desktop_app_key(&self, action: &str) -> Option<Key> {
        let id = action.strip_prefix("desktop:")?;
        let snapshot: &desktop_layout::inventory::Snapshot = self.file_snapshot.as_ref()?;
        let found = snapshot.entries.iter().find(|entry| entry.key.name == *id);
        found.map(|entry| entry.key.clone())
    }

    /// The application was dropped on the taskbar or the Start button.
    pub(crate) fn drop_app_on_pins(&mut self, action: &str, qh: &QueueHandle<Self>) {
        if self.recipe.has(Feature::Win10StartMenu) {
            let id = installed_apps::pin_id(action).to_owned();
            self.edit_win10_prefs(|prefs| prefs.pin(&id));
        } else if self.recipe.has(Feature::TaskbarQuickLaunch) && self.luna_options.quick_launch {
            self.edit_quick_launch(|items| crate::quick_launch::add(items, action), qh);
        } else {
            self.set_start_pin(action, true, qh);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_click_may_tremble_but_a_drag_moves() {
        assert!(!moved((10.0, 10.0), (13.0, 14.0)));
        assert!(moved((10.0, 10.0), (14.0, 14.0)));
    }

    #[test]
    fn the_icon_lands_under_the_pointer_and_on_the_screen() {
        let (w, h) = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
        let at = (f64::from(300 + w / 2), f64::from(200 + h / 2));
        assert_eq!(drop_cell(at, (1280, 800), false), (300, 200));
        assert_eq!(drop_cell(at, (1280, 800), true), (1280 - 300 - w, 200));
        assert_eq!(drop_cell((0.0, 0.0), (1280, 800), false), (0, 0));
        assert_eq!(
            drop_cell((1280.0, 800.0), (1280, 800), false),
            (1280 - w, 800 - h)
        );
    }

    #[test]
    fn an_application_without_an_icon_still_shows_something() {
        let pixels = icon_pixels(std::path::Path::new("/nonexistent/app.desktop"));
        assert!(pixels.chunks_exact(4).any(|pixel| pixel[3] > 200));
        assert_eq!(pixels[3], 0);
    }
}
