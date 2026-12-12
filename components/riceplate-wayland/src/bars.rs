//! Multi-bar shell primitives (M1-4): ordered list of edge-anchored bars, each
//! with its own edge (top/bottom/left/right), thickness, exclusive zone, layout
//! sections, per-output policy (`all` / `primary`), auto-hide state and mirrors.

use smithay_client_toolkit::{
    compositor::{CompositorState, SurfaceData},
    reexports::{
        client::{
            protocol::{wl_output, wl_surface},
            Dispatch, QueueHandle,
        },
        protocols_wlr::layer_shell::v1::client::zwlr_layer_surface_v1::ZwlrLayerSurfaceV1,
    },
    shell::{
        wlr_layer::{
            Anchor, KeyboardInteractivity, Layer, LayerShell, LayerSurface, LayerSurfaceData,
        },
        WaylandSurface,
    },
    shm::slot::SlotPool,
};

use crate::{
    frame_scheduler::FrameGate,
    panel_layers::PanelMirror,
    recipe::{BarEdge, BarOutputPolicy, BarSpec},
};

/// Reveal-strip thickness when an auto-hidden bar is collapsed at its screen edge.
pub const AUTO_HIDE_STRIP_PX: u32 = 3;
/// Window after a reveal in which a `Leave` is not treated as the pointer leaving.
pub const REVEAL_GRACE: std::time::Duration = std::time::Duration::from_millis(400);

/// Layer-shell anchor spanning the full length of `edge`.
pub fn anchor_for_edge(edge: BarEdge) -> Anchor {
    match edge {
        BarEdge::Top => Anchor::TOP | Anchor::LEFT | Anchor::RIGHT,
        BarEdge::Bottom => Anchor::BOTTOM | Anchor::LEFT | Anchor::RIGHT,
        BarEdge::Left => Anchor::LEFT | Anchor::TOP | Anchor::BOTTOM,
        BarEdge::Right => Anchor::RIGHT | Anchor::TOP | Anchor::BOTTOM,
    }
}

/// Layer-shell `set_size(width, height)` for a bar of logical `thickness` on `edge`.
pub fn size_for_edge(edge: BarEdge, thickness: u32) -> (u32, u32) {
    match edge {
        BarEdge::Top | BarEdge::Bottom => (0, thickness),
        BarEdge::Left | BarEdge::Right => (thickness, 0),
    }
}

/// Visible logical thickness of `spec`, honoring per-bar auto-hide.
pub fn effective_thickness(spec: &BarSpec, collapsed: bool) -> u32 {
    if spec.auto_hide && collapsed {
        AUTO_HIDE_STRIP_PX
    } else {
        spec.height
    }
}

/// Exclusive zone of `spec`, dropping to 0 when collapsed under auto-hide.
pub fn effective_exclusive_zone(spec: &BarSpec, collapsed: bool) -> i32 {
    if spec.auto_hide && collapsed {
        0
    } else {
        spec.exclusive_zone
    }
}

/// Whether secondary outputs receive a mirrored surface for this bar.
pub fn should_mirror(policy: BarOutputPolicy) -> bool {
    policy == BarOutputPolicy::All
}

/// Top margin for OSD overlays so they clear any top-edge bar.
pub fn osd_top_margin(bars: &[BarSpec]) -> i32 {
    let top_height = bars
        .iter()
        .filter(|bar| bar.edge == BarEdge::Top)
        .map(|bar| bar.height as i32)
        .max()
        .unwrap_or(0);
    top_height + 16
}

/// Cycle keyboard focus across `total` bars (wrapping cleanly in both directions).
pub fn next_bar_focus_index(current: usize, total: usize, reverse: bool) -> usize {
    if total <= 1 {
        return 0;
    }
    let idx = current % total;
    if reverse {
        (idx + total - 1) % total
    } else {
        (idx + 1) % total
    }
}

/// Runtime Wayland state for an additional bar (`recipe.bars[1..]`).
pub struct ExtraBar {
    pub bar_index: usize,
    pub spec: BarSpec,
    pub layer: LayerSurface,
    pub pool: Option<SlotPool>,
    pub width: u32,
    pub height: u32,
    pub configured: bool,
    pub frame: FrameGate,
    pub task_offset: usize,
    pub mirrors: Vec<PanelMirror>,
    pub collapsed: bool,
    pub pointer_inside: bool,
    /// When an auto-hide bar was last revealed; a `Leave` right after is the compositor
    /// re-resolving focus on the resized surface, not the pointer leaving.
    pub revealed_at: Option<std::time::Instant>,
}

impl ExtraBar {
    pub fn create<D>(
        layer_shell: &LayerShell,
        compositor: &CompositorState,
        qh: &QueueHandle<D>,
        bar_index: usize,
        spec: BarSpec,
    ) -> Self
    where
        D: Dispatch<wl_surface::WlSurface, SurfaceData<()>>
            + Dispatch<ZwlrLayerSurfaceV1, LayerSurfaceData>
            + 'static,
    {
        let collapsed = spec.auto_hide;
        let thickness = effective_thickness(&spec, collapsed);
        let (w, h) = size_for_edge(spec.edge, thickness);
        let namespace = format!("riceplate-bar-{}", spec.id);
        let layer = layer_shell.create_layer_surface(
            qh,
            compositor.create_surface(qh),
            Layer::Top,
            Some(namespace),
            None,
        );
        layer.set_anchor(anchor_for_edge(spec.edge));
        layer.set_size(w, h);
        layer.set_exclusive_zone(effective_exclusive_zone(&spec, collapsed));
        layer.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        layer.commit();
        Self {
            bar_index,
            spec,
            layer,
            pool: None,
            width: 0,
            height: 0,
            configured: false,
            frame: FrameGate::default(),
            task_offset: 0,
            mirrors: Vec::new(),
            collapsed,
            pointer_inside: false,
            revealed_at: None,
        }
    }

    pub fn create_mirror<D>(
        &self,
        layer_shell: &LayerShell,
        compositor: &CompositorState,
        qh: &QueueHandle<D>,
        output: wl_output::WlOutput,
    ) -> PanelMirror
    where
        D: Dispatch<wl_surface::WlSurface, SurfaceData<()>>
            + Dispatch<ZwlrLayerSurfaceV1, LayerSurfaceData>
            + 'static,
    {
        let thickness = effective_thickness(&self.spec, self.collapsed);
        let (w, h) = size_for_edge(self.spec.edge, thickness);
        let namespace = format!("riceplate-bar-{}-mirror", self.spec.id);
        let surface = layer_shell.create_layer_surface(
            qh,
            compositor.create_surface(qh),
            Layer::Top,
            Some(namespace),
            Some(&output),
        );
        surface.set_anchor(anchor_for_edge(self.spec.edge));
        surface.set_size(w, h);
        surface.set_exclusive_zone(effective_exclusive_zone(&self.spec, self.collapsed));
        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        surface.commit();
        PanelMirror {
            output,
            surface,
            pool: None,
            width: 0,
            height: 0,
            configured: false,
            frame: FrameGate::default(),
            task_offset: 0,
        }
    }

    /// True while a fresh reveal may still produce a spurious `Leave` (see `revealed_at`).
    pub fn in_reveal_grace(&self) -> bool {
        self.revealed_at.is_some_and(|t| t.elapsed() < REVEAL_GRACE)
    }

    /// Update per-bar auto-hide collapse state on primary and mirror surfaces.
    pub fn set_collapsed(&mut self, collapsed: bool) -> bool {
        if !self.spec.auto_hide || self.collapsed == collapsed {
            return false;
        }
        self.collapsed = collapsed;
        self.revealed_at = if collapsed {
            None
        } else {
            Some(std::time::Instant::now())
        };
        let thickness = effective_thickness(&self.spec, collapsed);
        let (w, h) = size_for_edge(self.spec.edge, thickness);
        let zone = effective_exclusive_zone(&self.spec, collapsed);
        self.layer.set_size(w, h);
        self.layer.set_exclusive_zone(zone);
        self.layer.commit();
        for mirror in &self.mirrors {
            mirror.surface.set_size(w, h);
            mirror.surface.set_exclusive_zone(zone);
            mirror.surface.commit();
        }
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_bar(
        edge: BarEdge,
        height: u32,
        outputs: BarOutputPolicy,
        auto_hide: bool,
    ) -> BarSpec {
        BarSpec {
            id: "test-bar".into(),
            edge,
            height,
            exclusive_zone: height as i32,
            outputs,
            auto_hide,
            sections: Default::default(),
        }
    }

    #[test]
    fn anchors_and_sizes_cover_all_four_edges() {
        assert_eq!(
            anchor_for_edge(BarEdge::Top),
            Anchor::TOP | Anchor::LEFT | Anchor::RIGHT
        );
        assert_eq!(
            anchor_for_edge(BarEdge::Bottom),
            Anchor::BOTTOM | Anchor::LEFT | Anchor::RIGHT
        );
        assert_eq!(
            anchor_for_edge(BarEdge::Left),
            Anchor::LEFT | Anchor::TOP | Anchor::BOTTOM
        );
        assert_eq!(
            anchor_for_edge(BarEdge::Right),
            Anchor::RIGHT | Anchor::TOP | Anchor::BOTTOM
        );
        assert_eq!(size_for_edge(BarEdge::Top, 24), (0, 24));
        assert_eq!(size_for_edge(BarEdge::Bottom, 64), (0, 64));
        assert_eq!(size_for_edge(BarEdge::Left, 56), (56, 0));
        assert_eq!(size_for_edge(BarEdge::Right, 56), (56, 0));
    }

    #[test]
    fn auto_hide_collapses_thickness_and_exclusive_zone_independently() {
        let auto = sample_bar(BarEdge::Bottom, 64, BarOutputPolicy::Primary, true);
        assert_eq!(effective_thickness(&auto, true), AUTO_HIDE_STRIP_PX);
        assert_eq!(effective_exclusive_zone(&auto, true), 0);
        assert_eq!(effective_thickness(&auto, false), 64);
        assert_eq!(effective_exclusive_zone(&auto, false), 64);

        let fixed = sample_bar(BarEdge::Top, 24, BarOutputPolicy::All, false);
        assert_eq!(effective_thickness(&fixed, true), 24);
        assert_eq!(effective_exclusive_zone(&fixed, true), 24);
    }

    #[test]
    fn mirror_policy_and_osd_margin_respect_multiple_bars() {
        assert!(should_mirror(BarOutputPolicy::All));
        assert!(!should_mirror(BarOutputPolicy::Primary));

        let bars = vec![
            sample_bar(BarEdge::Top, 24, BarOutputPolicy::All, false),
            sample_bar(BarEdge::Bottom, 64, BarOutputPolicy::Primary, true),
        ];
        assert_eq!(osd_top_margin(&bars), 40);

        let bottom_only = vec![sample_bar(BarEdge::Bottom, 30, BarOutputPolicy::All, false)];
        assert_eq!(osd_top_margin(&bottom_only), 16);
    }

    #[test]
    fn keyboard_bar_traversal_wraps_both_directions() {
        assert_eq!(next_bar_focus_index(0, 1, false), 0);
        assert_eq!(next_bar_focus_index(0, 2, false), 1);
        assert_eq!(next_bar_focus_index(1, 2, false), 0);
        assert_eq!(next_bar_focus_index(0, 3, true), 2);
        assert_eq!(next_bar_focus_index(2, 3, true), 1);
    }
}
