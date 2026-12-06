//! P0-1: shell surfaces painted at the compositor's preferred buffer scale.
//!
//! Every surface keeps its LOGICAL size: layer-shell geometry, pointer
//! coordinates and hit tests are unchanged. Only the attached buffer grows:
//!
//! * with `wp_fractional_scale_v1` + `wp_viewporter` (labwc 0.7.1), the buffer
//!   is `ceil(logical × preferred / 120)` and the viewport maps it back to
//!   the logical size (sharp at 1.25, 1.5, 2, ...);
//! * without them, the integer `wl_surface.set_buffer_scale` from the
//!   compositor's preferred integer scale (sharp at 2, 3, ...).
//!
//! Painters draw in logical coordinates; the leaf raster primitives map them
//! onto the buffer (`raster::with_paint_scale`). A disabled registry (rices
//! that do not opt in) always answers 1 and never touches a surface, so
//! their pixels are byte-for-byte unchanged.

use wayland_client::{protocol::wl_surface::WlSurface, Dispatch, Proxy, QueueHandle};
use wayland_protocols::wp::{
    fractional_scale::v1::client::{
        wp_fractional_scale_manager_v1::WpFractionalScaleManagerV1,
        wp_fractional_scale_v1::WpFractionalScaleV1,
    },
    viewporter::client::{wp_viewport::WpViewport, wp_viewporter::WpViewporter},
};

use crate::raster::{sane_scale, UNIT_SCALE};

struct Entry {
    surface: WlSurface,
    scale120: u32,
    objects: Option<(WpFractionalScaleV1, WpViewport)>,
}

pub struct SurfaceScales<D> {
    enabled: bool,
    fractional: Option<WpFractionalScaleManagerV1>,
    viewporter: Option<WpViewporter>,
    qh: QueueHandle<D>,
    entries: Vec<Entry>,
    /// The last preference any shell surface received. A popup's first
    /// frame uses it, so it is not first painted soft and then repainted.
    last: u32,
}

/// What the next buffer of one surface looks like.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Plan {
    pub scale120: u32,
    pub buffer: (u32, u32),
}

/// Buffer plan for a logical size at a preferred scale. Without the
/// fractional protocol only whole multiples can be expressed, so the scale
/// rounds up to the next integer (a sharp buffer the compositor downsamples
/// is better than a soft one it upsamples).
pub fn plan(logical: (u32, u32), scale120: u32, fractional: bool) -> Plan {
    let scale = sane_scale(scale120);
    let scale = if fractional {
        scale
    } else {
        scale.div_ceil(UNIT_SCALE).max(1) * UNIT_SCALE
    };
    Plan {
        scale120: scale,
        buffer: crate::raster::buffer_size(logical, scale),
    }
}

impl<D> SurfaceScales<D>
where
    D: Dispatch<WpFractionalScaleV1, WlSurface> + Dispatch<WpViewport, ()> + 'static,
{
    pub fn new(
        enabled: bool,
        fractional: Option<WpFractionalScaleManagerV1>,
        viewporter: Option<WpViewporter>,
        qh: QueueHandle<D>,
    ) -> Self {
        Self {
            enabled,
            fractional: fractional.filter(|_| enabled),
            viewporter: viewporter.filter(|_| enabled),
            qh,
            entries: Vec::new(),
            last: UNIT_SCALE,
        }
    }

    fn fractional(&self) -> bool {
        self.fractional.is_some() && self.viewporter.is_some()
    }

    /// Track `surface` (once) and return the plan for its next buffer.
    pub fn prepare(&mut self, surface: &WlSurface, logical: (u32, u32)) -> Plan {
        if !self.enabled {
            return plan(logical, UNIT_SCALE, true);
        }
        if !self.entries.iter().any(|entry| &entry.surface == surface) {
            // Forget surfaces that were destroyed since the last new one.
            self.entries.retain(|entry| {
                let alive = entry.surface.is_alive();
                if !alive {
                    if let Some((scale, viewport)) = entry.objects.as_ref() {
                        scale.destroy();
                        viewport.destroy();
                    }
                }
                alive
            });
            let objects = match (self.fractional.as_ref(), self.viewporter.as_ref()) {
                (Some(fractional), Some(viewporter)) => Some((
                    fractional.get_fractional_scale(surface, &self.qh, surface.clone()),
                    viewporter.get_viewport(surface, &self.qh, ()),
                )),
                _ => None,
            };
            self.entries.push(Entry {
                surface: surface.clone(),
                scale120: self.last,
                objects,
            });
        }
        let fractional = self.fractional();
        let scale = self
            .entries
            .iter()
            .find(|entry| &entry.surface == surface)
            .map_or(UNIT_SCALE, |entry| entry.scale120);
        plan(logical, scale, fractional)
    }

    /// The `wp_viewport` this registry created for a tracked surface, for a
    /// caller that also needs to stretch a tiny buffer (a surface can have
    /// only one viewport, so such a caller must borrow this one).
    pub fn viewport(&self, surface: &WlSurface) -> Option<WpViewport> {
        self.entries
            .iter()
            .find(|entry| &entry.surface == surface)
            .and_then(|entry| entry.objects.as_ref())
            .map(|(_, viewport)| viewport.clone())
    }

    /// Map the buffer just painted for `plan` back to the logical size.
    /// Call before `attach`/`commit` of that buffer.
    pub fn apply(&self, surface: &WlSurface, logical: (u32, u32), plan: Plan) {
        if !self.enabled {
            return;
        }
        let Some(entry) = self.entries.iter().find(|entry| &entry.surface == surface) else {
            return;
        };
        match entry.objects.as_ref() {
            Some((_, viewport)) => {
                if logical.0 > 0 && logical.1 > 0 {
                    viewport.set_destination(logical.0 as i32, logical.1 as i32);
                } else {
                    viewport.set_destination(-1, -1);
                }
            }
            None => surface.set_buffer_scale((plan.scale120 / UNIT_SCALE).max(1) as i32),
        }
    }

    /// For a buffer that is the logical size 1:1 (a state painted without
    /// the output scale, like the resampled "fit" Start states): drop any
    /// viewport destination or buffer scale an earlier scaled buffer set.
    pub fn apply_unscaled(&self, surface: &WlSurface) {
        if !self.enabled {
            return;
        }
        let Some(entry) = self.entries.iter().find(|entry| &entry.surface == surface) else {
            return;
        };
        match entry.objects.as_ref() {
            Some((_, viewport)) => viewport.set_destination(-1, -1),
            None => surface.set_buffer_scale(1),
        }
    }

    /// `wp_fractional_scale_v1.preferred_scale`; true when a tracked
    /// surface must be repainted.
    pub fn preferred(&mut self, surface: &WlSurface, scale120: u32) -> bool {
        self.update(surface, sane_scale(scale120))
    }

    /// The integer preference (`wl_surface.preferred_buffer_scale` or the
    /// entered outputs) for compositors without the fractional protocol.
    pub fn integer(&mut self, surface: &WlSurface, factor: i32) -> bool {
        if self.fractional() {
            return false;
        }
        let factor = u32::try_from(factor).unwrap_or(1).clamp(1, 4);
        self.update(surface, factor * UNIT_SCALE)
    }

    fn update(&mut self, surface: &WlSurface, scale120: u32) -> bool {
        if !self.enabled {
            return false;
        }
        self.last = scale120;
        let Some(entry) = self
            .entries
            .iter_mut()
            .find(|entry| &entry.surface == surface)
        else {
            return false;
        };
        let changed = entry.scale120 != scale120;
        entry.scale120 = scale120;
        changed
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn buffer_is_ceil_of_logical_size_at_each_supported_scale() {
        // The XP taskbar at 2560x1440: logical 1280x30 at 2, 1707x30 at 1.5.
        let cases = [
            ((1280, 30), 120, (1280, 30)),
            ((1024, 30), 150, (1280, 38)),
            ((1707, 30), 180, (2561, 45)),
            ((1280, 30), 240, (2560, 60)),
            ((104, 88), 150, (130, 110)),
            ((168, 104), 180, (252, 156)),
            ((248, 70), 240, (496, 140)),
        ];
        for (logical, scale, buffer) in cases {
            assert_eq!(plan(logical, scale, true).buffer, buffer, "{scale}");
            assert_eq!(plan(logical, scale, true).scale120, scale);
        }
    }

    #[test]
    fn integer_fallback_rounds_up_to_a_whole_buffer_scale() {
        assert_eq!(plan((104, 88), 150, false).scale120, 240);
        assert_eq!(plan((104, 88), 150, false).buffer, (208, 176));
        assert_eq!(plan((104, 88), 120, false).buffer, (104, 88));
        assert_eq!(plan((104, 88), 360, false).buffer, (312, 264));
    }

    #[test]
    fn out_of_range_preferences_paint_one_to_one() {
        assert_eq!(plan((10, 10), 0, true).buffer, (10, 10));
        assert_eq!(plan((10, 10), 9000, true).buffer, (10, 10));
    }
}
