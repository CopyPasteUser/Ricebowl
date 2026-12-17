//! A desktop icon follows the pointer freely while it is held. Let go, it
//! slides the last bit into its grid cell instead of jumping there.
//!
//! The layout knows the cell at once; only the drawn margin runs behind it, one
//! step per compositor frame. Nothing is armed while no icon is sliding.

use std::time::{Duration, Instant};

use smithay_client_toolkit::shell::{wlr_layer::LayerSurface, WaylandSurface};
use wayland_client::{protocol::wl_surface::WlSurface, QueueHandle};

use crate::recipe::{self, Feature};
use crate::{DesktopDragFrame, RicePlate};

const TIME: Duration = Duration::from_millis(130);

pub(crate) struct Glide {
    surface: WlSurface,
    from: (u32, u32),
    started: Instant,
}

/// Where the icon is drawn `elapsed` after the drop, and whether it arrived.
fn step(from: (u32, u32), to: (u32, u32), elapsed: Duration) -> ((u32, u32), bool) {
    let t = elapsed.as_secs_f64() / TIME.as_secs_f64();
    if t >= 1.0 || from == to {
        return (to, true);
    }
    let eased = 1.0 - (1.0 - t).powi(3);
    let axis = |a: u32, b: u32| {
        (f64::from(a) + (f64::from(b) - f64::from(a)) * eased)
            .round()
            .max(0.0) as u32
    };
    ((axis(from.0, to.0), axis(from.1, to.1)), false)
}

/// A held icon stays on the screen of `size`.
pub(crate) fn hover(at: (u32, u32), size: (u32, u32)) -> (u32, u32) {
    (
        at.0.min(size.0.saturating_sub(recipe::ICON_WIDTH)),
        at.1.min(size.1.saturating_sub(recipe::ICON_HEIGHT)),
    )
}

impl RicePlate {
    /// The icon of `surface` was let go at `from`; the layout has placed it.
    pub(crate) fn begin_glide(
        &mut self,
        surface: WlSurface,
        from: (u32, u32),
        qh: &QueueHandle<Self>,
    ) {
        self.finish_glide();
        if crate::luna_dim::reduced_motion() || self.recipe.look.reduce_motion {
            return;
        }
        self.glide = Some(Glide {
            surface,
            from,
            started: Instant::now(),
        });
        self.step_glide(qh);
    }

    /// Put a sliding icon straight into its cell (a new drag, or no frames).
    pub(crate) fn finish_glide(&mut self) {
        if let Some(glide) = self.glide.take() {
            if let Some((layer, cell)) = self.glide_target(&glide.surface) {
                self.place_icon_layer(&layer, cell);
                layer.commit();
            }
        }
    }

    pub(crate) fn step_glide(&mut self, qh: &QueueHandle<Self>) {
        let Some(glide) = self.glide.as_ref() else {
            return;
        };
        let Some((layer, cell)) = self.glide_target(&glide.surface) else {
            self.glide = None;
            return;
        };
        let (at, arrived) = step(glide.from, cell, glide.started.elapsed());
        self.place_icon_layer(&layer, at);
        if arrived {
            self.glide = None;
        } else {
            layer.wl_surface().frame(qh, DesktopDragFrame);
        }
        layer.commit();
    }

    fn glide_target(&self, surface: &WlSurface) -> Option<(LayerSurface, (u32, u32))> {
        let icons = self
            .icon_layers
            .iter()
            .map(|icon| (&icon.surface, icon.placed));
        let files = self
            .file_layers
            .iter()
            .map(|file| (&file.surface, file.placed));
        icons
            .chain(files)
            .find(|(layer, _)| layer.wl_surface() == surface)
            .and_then(|(layer, placed)| Some((layer.clone(), placed?)))
    }

    fn place_icon_layer(&self, layer: &LayerSurface, (x, y): (u32, u32)) {
        if self.recipe.has(Feature::MeridianDesktop) {
            layer.set_margin(y as i32, x as i32, 0, 0);
        } else {
            layer.set_margin(y as i32, 0, 0, x as i32);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_icon_slides_from_the_pointer_into_its_cell() {
        let (from, to) = ((300, 40), (232, 104));
        assert_eq!(step(from, to, Duration::ZERO), (from, false));
        let (half, arrived) = step(from, to, TIME / 2);
        assert!(!arrived);
        assert!(half.0 < 266 && half.0 > to.0, "eases out: {half:?}");
        assert!(half.1 > 72 && half.1 < to.1, "eases out: {half:?}");
        assert_eq!(step(from, to, TIME), (to, true));
        assert_eq!(step(to, to, Duration::ZERO), (to, true));
    }

    #[test]
    fn a_held_icon_moves_by_single_pixels_and_stays_on_the_screen() {
        assert_eq!(hover((301, 57), (1280, 800)), (301, 57));
        assert_eq!(
            hover((5000, 5000), (1280, 800)),
            (1280 - recipe::ICON_WIDTH, 800 - recipe::ICON_HEIGHT)
        );
    }
}
