//! Layer-shell surface holders and pure geometry helpers extracted from `main.rs`
//! (M1-3) for reuse across single-bar (XP Luna) and multi-bar (Meridian) shells.

use smithay_client_toolkit::{
    reexports::client::protocol::wl_output,
    shell::wlr_layer::{Anchor, LayerSurface},
    shm::slot::SlotPool,
};

use crate::{frame_scheduler::FrameGate, recipe::PanelStyle};

pub struct CalendarLayer {
    pub surface: LayerSurface,
    pub pool: Option<SlotPool>,
    pub configured: bool,
    /// A buffer is attached, so the compositor has mapped the surface.
    pub mapped: bool,
    pub output: Option<wl_output::WlOutput>,
}

pub struct OsdLayer {
    pub surface: LayerSurface,
    pub pool: Option<SlotPool>,
    pub configured: bool,
}

pub struct TrayPopupLayer {
    pub surface: LayerSurface,
    pub pool: Option<SlotPool>,
    pub configured: bool,
    /// A buffer is attached, so the compositor has mapped the surface.
    pub mapped: bool,
    pub output: Option<wl_output::WlOutput>,
}

pub fn osd_top_margin(recipe: &PanelStyle) -> i32 {
    crate::bars::osd_top_margin(&recipe.bars)
}

pub struct PanelMirror {
    pub output: wl_output::WlOutput,
    pub surface: LayerSurface,
    pub pool: Option<SlotPool>,
    pub width: u32,
    pub height: u32,
    pub configured: bool,
    pub frame: FrameGate,
    pub task_offset: usize,
}

/// Anchor flags for a full-span edge bar (`top` = true → top edge, else bottom edge).
pub fn horizontal_edge_anchor(top: bool) -> Anchor {
    let edge = if top { Anchor::TOP } else { Anchor::BOTTOM };
    edge | Anchor::LEFT | Anchor::RIGHT
}
