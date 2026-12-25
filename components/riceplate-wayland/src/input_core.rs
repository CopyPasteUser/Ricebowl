//! Shared input interpretation for native panel surfaces.
//!
//! Device/protocol ownership remains in SCTK and RicePlate. These pure
//! transitions decide focus navigation, pointer cosmetics and hit bounds;
//! recipes still define layout and the approved action that executes.

use crate::{
    panel_chrome::ButtonVisual,
    recipe::{self, Hit, PanelStyle},
};
use smithay_client_toolkit::seat::keyboard::Keysym;
use std::time::{Duration, Instant};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum PanelKey {
    Step(isize),
    Invoke,
    Dismiss,
}

pub(crate) fn panel_key(key: Keysym) -> Option<PanelKey> {
    match key {
        Keysym::Right | Keysym::Down | Keysym::Tab => Some(PanelKey::Step(1)),
        Keysym::Left | Keysym::Up | Keysym::ISO_Left_Tab => Some(PanelKey::Step(-1)),
        Keysym::Return | Keysym::KP_Enter | Keysym::space | Keysym::Menu => Some(PanelKey::Invoke),
        Keysym::Escape => Some(PanelKey::Dismiss),
        _ => None,
    }
}

/// All panel mouse actions use recipe::hit after checking the same logical
/// surface bounds. A collapsed 3px handle is not an interactive taskbar.
pub(crate) fn panel_hit(
    style: &PanelStyle,
    width: u32,
    height: u32,
    position: (f64, f64),
    tasks: usize,
    offset: usize,
) -> Option<Hit> {
    let (x, y) = position;
    if !x.is_finite()
        || !y.is_finite()
        || x < 0.0
        || y < 0.0
        || x >= f64::from(width)
        || y >= f64::from(height)
    {
        return None;
    }
    recipe::hit(x, width, tasks, offset, style)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum PointerSignal {
    Hover,
    Leave,
    Press,
    Release,
}

/// Physical hover/pressed feedback is strictly surface scoped. A leave on
/// one monitor must not erase a newer hover on another monitor. Release
/// clears the captured pressed state, even when delivered on another surface.
/// Change one output-owned target only when the hit or owner actually
/// changes. A high-frequency Motion over the same widget must not clone a
/// Wayland surface proxy or schedule another frame.
fn assign_target<S: Clone + PartialEq, T: PartialEq>(
    slot: &mut Option<(S, T)>,
    surface: &S,
    target: Option<T>,
) -> bool {
    if slot.as_ref().is_none_or(|(owner, _)| owner != surface)
        || slot
            .as_ref()
            .is_some_and(|(_, old)| target.as_ref() != Some(old))
    {
        if slot.is_none() && target.is_none() {
            return false;
        }
        *slot = target.map(|hit| (surface.clone(), hit));
        return true;
    }
    if slot.is_some() && target.is_none() {
        *slot = None;
        return true;
    }
    false
}

pub(crate) fn update_feedback<S: Clone + PartialEq, T: Clone + PartialEq>(
    hovered: &mut Option<(S, T)>,
    pressed: &mut Option<(S, T)>,
    surface: &S,
    target: Option<T>,
    signal: PointerSignal,
) -> bool {
    match signal {
        PointerSignal::Hover => assign_target(hovered, surface, target),
        PointerSignal::Leave => {
            let mut changed = false;
            if hovered.as_ref().is_some_and(|(owner, _)| owner == surface) {
                *hovered = None;
                changed = true;
            }
            if pressed.as_ref().is_some_and(|(owner, _)| owner == surface) {
                *pressed = None;
                changed = true;
            }
            changed
        }
        PointerSignal::Press => {
            let hover_changed = assign_target(hovered, surface, target.clone());
            let press_changed = assign_target(pressed, surface, target);
            hover_changed || press_changed
        }
        PointerSignal::Release => {
            let press_changed = pressed.take().is_some();
            let hover_changed = assign_target(hovered, surface, target);
            press_changed || hover_changed
        }
    }
}

/// Paint-only feedback: the recipe's hit test and command path remain the
/// only sources of actual activation, while a button paints pressed only
/// if the same target is still hovered.
#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub(crate) struct PanelPointerVisual {
    pub(crate) hovered: Option<Hit>,
    pub(crate) pressed: Option<Hit>,
}

impl PanelPointerVisual {
    pub(crate) fn button(self, target: Hit) -> ButtonVisual {
        if self.pressed == Some(target) && self.hovered == Some(target) {
            ButtonVisual::Pressed
        } else if self.hovered == Some(target) {
            ButtonVisual::Hovered
        } else {
            ButtonVisual::Normal
        }
    }
}

/// What a temporary 8x8 keyboard-focus lease was requested for.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum DesktopFocusKind {
    File,
    Shortcut,
    Panel,
}

// A confirmed lease stays Exclusive for its bounded life. labwc >= 0.7.2
// treats a change from Exclusive to OnDemand on the focused layer as "give
// focus up" and moves the keyboard to the topmost toplevel (or nowhere), so a
// desktop icon or panel would lose the keys it had just been granted. The
// lease instead ends when the pointer leaves the place it belongs to, so it
// can never keep a window from taking the keyboard when the user moves on.
impl DesktopFocusKind {
    /// Whether the lease belongs to the whole desktop (icons and the empty
    /// space between them) and not to one panel surface.
    pub(crate) fn belongs_to_desktop(self) -> bool {
        !matches!(self, Self::Panel)
    }
}

/// How long a lease outlives the pointer leaving its panel or the desktop. Not zero:
/// the compositor delivers wl_pointer.leave and then, when the pointer device
/// itself disappears (the only pointer is virtual, or it is unplugged; also
/// every input-device hotplug in a headless labwc), removes the pointer
/// capability in the same batch. That is not the user moving on, so the leave
/// is only provisional until the grace period passes.
pub(crate) const POINTER_LEAVE_GRACE: std::time::Duration = std::time::Duration::from_millis(250);

/// The lease expiry after a provisional pointer leave: never later than the
/// original expiry, and at most `POINTER_LEAVE_GRACE` from now.
pub(crate) fn expiry_after_pointer_leave(original: Instant, now: Instant) -> Instant {
    original.min(now + POINTER_LEAVE_GRACE)
}

/// How long after a compositor `wl_keyboard.leave` closed the Start menu a
/// pointer press still counts as the click that caused that leave.
pub(crate) const FOCUS_DISMISSAL_PRESS_WINDOW: Duration = Duration::from_millis(150);

/// labwc >= 0.7.2 gives a pressed on-demand layer surface (the taskbar) the
/// keyboard BEFORE it delivers the button, so a click on Start while the menu
/// holds the keyboard arrives as `leave` (the menu closes itself), `enter`
/// (taskbar) and then the press. Handled as a toggle, that press would reopen
/// the menu the same click just closed. The press that follows a focus-loss
/// dismissal within `FOCUS_DISMISSAL_PRESS_WINDOW` is the closing click: it
/// must not toggle again. labwc 0.7.1 never moves the keyboard on a press, so
/// no dismissal precedes the press there and Start toggles normally.
pub(crate) fn press_ends_focus_dismissal(dismissed: Option<Instant>, now: Instant) -> bool {
    dismissed.is_some_and(|at| now.saturating_duration_since(at) <= FOCUS_DISMISSAL_PRESS_WINDOW)
}

/// Like `press_ends_focus_dismissal`, but only consumes the click as a
/// closing click when the panel button matches the popup target that just
/// lost keyboard focus (e.g. clicking Volume closes Volume without reopening,
/// whereas clicking Network right after Volume lost focus opens Network).
pub(crate) fn same_target_ends_focus_dismissal<T: PartialEq>(
    dismissed: Option<(T, Instant)>,
    target: T,
    now: Instant,
) -> bool {
    dismissed.is_some_and(|(was, at)| was == target && press_ends_focus_dismissal(Some(at), now))
}

/// How long a Start menu opened from the keyboard waits for the compositor to
/// hand it the keyboard on its own before asking for an Exclusive grab.
pub(crate) const MENU_FOCUS_GRACE: std::time::Duration = std::time::Duration::from_millis(250);

/// A Start menu opened by a keyboard shortcut (Super, Ctrl+Esc) has the
/// keyboard only if the compositor gave it: labwc 0.7.1 does when an OnDemand
/// layer surface changes interactivity, 0.7.2 honours OnDemand only for a
/// pointer press on the surface, so the next key would still reach the focused
/// application. Once the grace period has passed with the menu visible and
/// without a wl_keyboard.enter, the menu must ask for Exclusive (an
/// Exclusive -> OnDemand downgrade would drop the focus again, so it stays
/// Exclusive until the menu closes). A compositor that already granted focus
/// is never touched.
pub(crate) fn menu_needs_exclusive_keyboard(
    visible: bool,
    focused: bool,
    deadline: Option<Instant>,
    now: Instant,
) -> bool {
    visible && !focused && deadline.is_some_and(|due| now >= due)
}

/// Opt-in desktop focus intent. This is not a Wayland focus request:
/// only a compositor wl_keyboard.enter can confirm ownership. In particular,
/// Bottom-layer OnDemand surfaces may never receive focus on labwc.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(dead_code)] // Integration owns main.rs and will wire this contract.
pub(crate) enum DesktopFocusIntent {
    PointerSelection,
    KeyboardNavigation,
    AssistiveAction,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(dead_code)]
pub(crate) enum DesktopFocusPhase {
    Idle,
    AwaitingCompositor,
    Confirmed,
}

/// Pending acquisition is intentionally bounded; the integrator should arm
/// one calloop deadline and tear down the temporary surface on expiry.
pub(crate) const DESKTOP_FOCUS_TIMEOUT: Duration = Duration::from_millis(1500);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(dead_code)]
pub(crate) struct DesktopFocusTicket(u64);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[allow(dead_code)]
pub(crate) enum DesktopFocusError {
    /// A live or just-retired Wayland surface cannot represent a fresh gesture.
    /// Use a new wl_surface object, not the Bottom icon or an old popup.
    ReusedSurface,
    ClockOverflow,
    GenerationExhausted,
}

#[derive(Debug)]
struct DesktopFocusRequest<S, O, W> {
    seat: S,
    output: O,
    surface: W,
    intent: DesktopFocusIntent,
    ticket: DesktopFocusTicket,
    deadline: Instant,
}

/// A fail-closed focus ledger for one ephemeral desktop keyboard target.
///
/// Acquiring a lease is NOT a Wayland focus request. A compositor-confirmed
/// wl_keyboard.enter for the exact seat and fresh surface is required before
/// *any* keyboard key/repeat can be dispatched. A late Enter after the
/// acquisition timeout is refused. The completed focus remains valid until
/// Leave, cancellation or an owned resource disappears, not for a fixed TTL.
///
/// No timer is created by this type. The integrator installs a one-shot
/// event-loop deadline from pending_deadline() and calls expire_pending_at().
/// If the compositor never gives focus, tear down the focus surface and leave
/// the desktop pointer-only. Never activate a permanent Exclusive Bottom layer.
#[derive(Debug)]
#[allow(dead_code)] // Integration owns main.rs and must attach real SCTK events.
pub(crate) struct DesktopFocusLease<S, O, W> {
    request: Option<DesktopFocusRequest<S, O, W>>,
    confirmed: bool,
    next_generation: u64,
    // Reject immediately reusing a live/stale surface after close/re-activation:
    // wl_keyboard.enter carries no application generation ID.
    last_surface: Option<W>,
}

impl<S, O, W> Default for DesktopFocusLease<S, O, W> {
    fn default() -> Self {
        Self {
            request: None,
            confirmed: false,
            next_generation: 0,
            last_surface: None,
        }
    }
}

#[allow(dead_code)] // Staged Core API, wired by the Integration lane.
impl<S: PartialEq, O: PartialEq, W: PartialEq + Clone> DesktopFocusLease<S, O, W> {
    /// Compatibility wrapper for the initial #367 contract. New integration
    /// must use request_at() and handle errors rather than ignoring them.
    pub(crate) fn request(&mut self, intent: DesktopFocusIntent, seat: S, output: O, surface: W) {
        let _ = self.request_at(intent, seat, output, surface, Instant::now());
    }

    /// Start a new explicitly user-initiated activation. Every new attempt
    /// cancels the previous grant before checking validity. A surface reused
    /// across consecutive generations is rejected: an old Enter could
    /// otherwise authorize the new gesture with no compositor round-trip.
    pub(crate) fn request_at(
        &mut self,
        intent: DesktopFocusIntent,
        seat: S,
        output: O,
        surface: W,
        now: Instant,
    ) -> Result<DesktopFocusTicket, DesktopFocusError> {
        self.cancel();
        if self.last_surface.as_ref() == Some(&surface) {
            return Err(DesktopFocusError::ReusedSurface);
        }
        let Some(deadline) = now.checked_add(DESKTOP_FOCUS_TIMEOUT) else {
            return Err(DesktopFocusError::ClockOverflow);
        };
        let Some(generation) = self.next_generation.checked_add(1) else {
            return Err(DesktopFocusError::GenerationExhausted);
        };
        self.next_generation = generation;
        self.last_surface = Some(surface.clone());
        let ticket = DesktopFocusTicket(generation);
        self.request = Some(DesktopFocusRequest {
            seat,
            output,
            surface,
            intent,
            ticket,
            deadline,
        });
        Ok(ticket)
    }

    pub(crate) fn phase(&self) -> DesktopFocusPhase {
        match (&self.request, self.confirmed) {
            (None, _) => DesktopFocusPhase::Idle,
            (Some(_), false) => DesktopFocusPhase::AwaitingCompositor,
            (Some(_), true) => DesktopFocusPhase::Confirmed,
        }
    }

    pub(crate) fn ticket(&self) -> Option<DesktopFocusTicket> {
        self.request.as_ref().map(|r| r.ticket)
    }

    /// Only pending acquisitions require a one-shot deadline; confirmed focus
    /// is revoked by genuine compositor events and explicit teardown.
    pub(crate) fn pending_deadline(&self) -> Option<Instant> {
        self.request
            .as_ref()
            .filter(|_| !self.confirmed)
            .map(|r| r.deadline)
    }

    /// Called at/after pending_deadline by integration's one-shot timer. It is
    /// safe to call redundantly, including after another focus was confirmed.
    pub(crate) fn expire_pending_at(&mut self, now: Instant) -> bool {
        if self
            .pending_deadline()
            .is_some_and(|deadline| now >= deadline)
        {
            self.cancel();
            true
        } else {
            false
        }
    }

    /// A temporary Exclusive layer must be torn down at the *acquisition*
    /// deadline if labwc never granted wl_keyboard.enter. The longer visual
    /// lifetime only applies to a compositor-confirmed focus lease. The caller
    /// must destroy the mapped layer when true, not merely cancel the ticket.
    pub(crate) fn should_close_layer_at(&mut self, layer_expires: Instant, now: Instant) -> bool {
        self.expire_pending_at(now) || now >= layer_expires
    }

    /// Returns true *only* on the first matching real wl_keyboard.enter.
    pub(crate) fn compositor_enter(&mut self, seat: &S, surface: &W) -> bool {
        self.compositor_enter_at(seat, surface, Instant::now())
    }

    /// The event time is injectable for deterministic compositor-order tests.
    /// An Enter for a different RicePlate surface on the owning keyboard seat
    /// revokes the lease. An unrelated seat cannot revoke or confirm it.
    pub(crate) fn compositor_enter_at(&mut self, seat: &S, surface: &W, now: Instant) -> bool {
        if self.expire_pending_at(now) {
            return false;
        }
        let Some(target) = &self.request else {
            return false;
        };
        if &target.seat != seat {
            return false;
        }
        if &target.surface != surface {
            self.cancel();
            return false;
        }
        if self.confirmed {
            return false;
        }
        self.confirmed = true;
        true
    }

    pub(crate) fn compositor_leave(&mut self, seat: &S, surface: &W) -> bool {
        if self
            .request
            .as_ref()
            .is_some_and(|target| &target.seat == seat && &target.surface == surface)
        {
            self.cancel();
            return true;
        }
        false
    }

    /// A key or repeat requires the ticket from the original gesture as well
    /// as a matching seat/surface and a compositor-confirmed Enter. Tickets
    /// prevent UI actions queued for a previous popup being replayed later.
    pub(crate) fn can_dispatch_ticket(
        &self,
        ticket: DesktopFocusTicket,
        seat: &S,
        surface: &W,
    ) -> bool {
        self.confirmed
            && self.request.as_ref().is_some_and(|target| {
                target.ticket == ticket && &target.seat == seat && &target.surface == surface
            })
    }

    /// Legacy surface-only check; integration should use can_dispatch_ticket()
    /// for queued keys and keyboard repeats.
    pub(crate) fn can_dispatch(&self, seat: &S, surface: &W) -> bool {
        self.ticket()
            .is_some_and(|ticket| self.can_dispatch_ticket(ticket, seat, surface))
    }

    pub(crate) fn intent(&self) -> Option<DesktopFocusIntent> {
        self.request.as_ref().map(|target| target.intent)
    }

    /// The output granted to this exact gesture; never infer another
    /// monitor from a stale selection after an output reconfiguration.
    pub(crate) fn active_output(&self) -> Option<&O> {
        self.request.as_ref().map(|target| &target.output)
    }

    /// A second gesture on the same still-live target must not destroy and
    /// recreate its compositor-owned focus surface. This matches only the
    /// original seat/output/surface; it never confirms pending keyboard access.
    pub(crate) fn matches_live_request(&self, seat: &S, output: &O, surface: &W) -> bool {
        self.request.as_ref().is_some_and(|target| {
            &target.seat == seat && &target.output == output && &target.surface == surface
        })
    }

    pub(crate) fn surface_closed(&mut self, surface: &W) -> bool {
        self.revoke_when(|target| &target.surface == surface)
    }

    pub(crate) fn output_removed(&mut self, output: &O) -> bool {
        self.revoke_when(|target| &target.output == output)
    }

    pub(crate) fn seat_removed(&mut self, seat: &S) -> bool {
        self.revoke_when(|target| &target.seat == seat)
    }

    fn revoke_when(
        &mut self,
        condition: impl FnOnce(&DesktopFocusRequest<S, O, W>) -> bool,
    ) -> bool {
        if self.request.as_ref().is_some_and(condition) {
            self.cancel();
            true
        } else {
            false
        }
    }

    /// Identify a compositor Leave from a previously owned temporary
    /// desktop focus surface, even if the caller already destroyed its layer
    /// during the next pointer Press. This must not cancel pointer double-click
    /// recognition: keyboard focus teardown is independent of mouse timing.
    pub(crate) fn was_last_surface(&self, surface: &W) -> bool {
        self.last_surface.as_ref() == Some(surface)
    }

    pub(crate) fn cancel(&mut self) {
        self.request = None;
        self.confirmed = false;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe::Widget;

    #[test]
    fn icon_leases_live_on_the_desktop_and_panel_leases_on_their_panel() {
        assert!(DesktopFocusKind::File.belongs_to_desktop());
        assert!(DesktopFocusKind::Shortcut.belongs_to_desktop());
        assert!(!DesktopFocusKind::Panel.belongs_to_desktop());
    }

    #[test]
    fn pointer_leave_only_shortens_a_panel_lease_to_a_short_grace() {
        let now = Instant::now();
        let original = now + std::time::Duration::from_secs(5);
        let shortened = expiry_after_pointer_leave(original, now);
        assert_eq!(shortened, now + POINTER_LEAVE_GRACE);
        assert!(shortened < original);
        // A lease about to expire anyway is never extended by a leave.
        let soon = now + std::time::Duration::from_millis(40);
        assert_eq!(expiry_after_pointer_leave(soon, now), soon);
    }

    #[test]
    fn press_after_a_focus_dismissal_is_the_closing_click_not_a_toggle() {
        let now = Instant::now();
        // No dismissal: Start toggles as usual (labwc 0.7.1, keyboard-less seat).
        assert!(!press_ends_focus_dismissal(None, now));
        // leave then press in the same dispatch (microseconds to a frame).
        assert!(press_ends_focus_dismissal(Some(now), now));
        assert!(press_ends_focus_dismissal(
            Some(now),
            now + FOCUS_DISMISSAL_PRESS_WINDOW
        ));
        // A later, unrelated click on Start (a human cannot do this in time
        // after losing focus elsewhere) opens the menu.
        assert!(!press_ends_focus_dismissal(
            Some(now),
            now + FOCUS_DISMISSAL_PRESS_WINDOW + Duration::from_millis(1)
        ));
    }

    #[test]
    fn same_target_focus_dismissal_only_consumes_matching_button() {
        let now = Instant::now();
        assert!(!same_target_ends_focus_dismissal(None, Some("audio"), now));
        assert!(same_target_ends_focus_dismissal(
            Some((Some("audio"), now)),
            Some("audio"),
            now
        ));
        assert!(same_target_ends_focus_dismissal(
            Some((Some("audio"), now)),
            Some("audio"),
            now + Duration::from_millis(50)
        ));
        assert!(same_target_ends_focus_dismissal(
            Some((Some("audio"), now)),
            Some("audio"),
            now + FOCUS_DISMISSAL_PRESS_WINDOW
        ));
        assert!(!same_target_ends_focus_dismissal(
            Some((Some("audio"), now)),
            Some("network"),
            now + Duration::from_millis(10)
        ));
        assert!(!same_target_ends_focus_dismissal(
            Some((Some("audio"), now)),
            None,
            now + Duration::from_millis(10)
        ));
        assert!(!same_target_ends_focus_dismissal(
            Some((Some("audio"), now)),
            Some("audio"),
            now + FOCUS_DISMISSAL_PRESS_WINDOW + Duration::from_millis(1)
        ));
    }

    #[test]
    fn keyboard_opened_menu_escalates_only_when_the_compositor_did_not_focus_it() {
        let now = Instant::now();
        let due = Some(now + MENU_FOCUS_GRACE);
        // Not yet due, already focused (0.7.1), hidden, or no keyboard open.
        assert!(!menu_needs_exclusive_keyboard(true, false, due, now));
        let later = now + MENU_FOCUS_GRACE;
        assert!(!menu_needs_exclusive_keyboard(true, true, due, later));
        assert!(!menu_needs_exclusive_keyboard(false, false, due, later));
        assert!(!menu_needs_exclusive_keyboard(true, false, None, later));
        // Due, visible and without keyboard focus (labwc 0.7.2).
        assert!(menu_needs_exclusive_keyboard(true, false, due, later));
    }

    #[test]
    fn recently_closed_focus_surface_remains_identifiable_for_late_keyboard_leave() {
        let mut lease = DesktopFocusLease::<&str, &str, &str>::default();
        lease.request(
            DesktopFocusIntent::PointerSelection,
            "seat",
            "output",
            "ephemeral",
        );
        assert!(lease.was_last_surface(&"ephemeral"));
        assert!(!lease.was_last_surface(&"unrelated"));
        lease.cancel();
        assert!(lease.was_last_surface(&"ephemeral"));
        lease.request(
            DesktopFocusIntent::PointerSelection,
            "seat",
            "output",
            "next",
        );
        assert!(!lease.was_last_surface(&"ephemeral"));
        assert!(lease.was_last_surface(&"next"));
    }

    #[test]
    fn focus_lease_never_retargets_a_different_output_or_stale_gesture() {
        let mut lease = DesktopFocusLease::<&str, &str, &str>::default();
        assert_eq!(lease.active_output(), None);
        lease.request(
            DesktopFocusIntent::PointerSelection,
            "seat",
            "HDMI-A-1",
            "temporary",
        );
        assert_eq!(lease.active_output(), Some(&"HDMI-A-1"));
        assert!(!lease.can_dispatch(&"seat", &"temporary"));
        assert!(lease.compositor_enter(&"seat", &"temporary"));
        assert!(lease.can_dispatch(&"seat", &"temporary"));
        lease.output_removed(&"HDMI-A-1");
        assert_eq!(lease.active_output(), None);
        assert!(!lease.can_dispatch(&"seat", &"temporary"));
        lease.request(
            DesktopFocusIntent::PointerSelection,
            "seat",
            "DP-1",
            "fresh-surface",
        );
        assert_eq!(lease.active_output(), Some(&"DP-1"));
        assert!(!lease.can_dispatch(&"seat", &"fresh-surface"));
    }

    #[test]
    fn desktop_focus_is_not_fabricated_by_a_pointer_selection() {
        let mut focus = DesktopFocusLease::default();
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        assert!(!focus.compositor_enter(&"seat-a", &"icon"));
        focus.request(
            DesktopFocusIntent::PointerSelection,
            "seat-a",
            "HDMI-A-1",
            "temporary-focus-surface",
        );
        assert_eq!(focus.phase(), DesktopFocusPhase::AwaitingCompositor);
        assert!(!focus.can_dispatch(&"seat-a", &"temporary-focus-surface"));
        assert!(!focus.compositor_enter(&"seat-b", &"temporary-focus-surface"));
        assert_eq!(focus.phase(), DesktopFocusPhase::AwaitingCompositor);
        assert!(focus.compositor_enter(&"seat-a", &"temporary-focus-surface"));
        assert_eq!(focus.phase(), DesktopFocusPhase::Confirmed);
        assert!(focus.can_dispatch(&"seat-a", &"temporary-focus-surface"));
        assert!(!focus.can_dispatch(&"seat-b", &"temporary-focus-surface"));
        assert!(!focus.can_dispatch(&"seat-a", &"another-app"));
    }

    #[test]
    fn another_riceplate_surface_enter_cancels_pending_focus() {
        let mut focus = DesktopFocusLease::default();
        focus.request(DesktopFocusIntent::KeyboardNavigation, 1, 10, 100);
        assert!(!focus.compositor_enter(&1, &101));
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        assert!(
            !focus.compositor_enter(&1, &100),
            "stale compositor Enter cannot revive a cancelled request"
        );
    }

    #[test]
    fn keyboard_leave_revokes_access_until_a_new_gesture_and_enter() {
        let mut focus = DesktopFocusLease::default();
        focus.request(DesktopFocusIntent::PointerSelection, 1, 10, 100);
        assert!(focus.compositor_enter(&1, &100));
        assert!(!focus.compositor_leave(&2, &100));
        assert!(focus.can_dispatch(&1, &100));
        assert!(focus.compositor_leave(&1, &100));
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        assert!(!focus.can_dispatch(&1, &100));
        assert!(!focus.compositor_enter(&1, &100));
        focus.request(DesktopFocusIntent::PointerSelection, 1, 10, 200);
        assert!(focus.compositor_enter(&1, &200));
        assert!(!focus.can_dispatch(&1, &100));
    }

    #[test]
    fn removing_the_target_output_seat_or_surface_revokes_focus() {
        let mut focus = DesktopFocusLease::default();
        focus.request(
            DesktopFocusIntent::PointerSelection,
            "seat-a",
            "DP-1",
            "surface-a",
        );
        assert!(!focus.output_removed(&"HDMI-A-1"));
        assert!(!focus.seat_removed(&"seat-b"));
        assert!(!focus.surface_closed(&"other-surface"));
        assert!(focus.compositor_enter(&"seat-a", &"surface-a"));
        assert!(focus.output_removed(&"DP-1"));
        assert!(!focus.can_dispatch(&"seat-a", &"surface-a"));
        focus.request(
            DesktopFocusIntent::AssistiveAction,
            "seat-a",
            "DP-1",
            "surface-b",
        );
        assert!(focus.seat_removed(&"seat-a"));
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        focus.request(
            DesktopFocusIntent::KeyboardNavigation,
            "seat-a",
            "DP-1",
            "surface-c",
        );
        assert!(focus.surface_closed(&"surface-c"));
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
    }

    #[test]
    fn same_target_gesture_keeps_existing_real_lease_without_new_enter() {
        let mut focus = DesktopFocusLease::default();
        focus.request(DesktopFocusIntent::PointerSelection, 1, 10, 100);
        assert!(focus.matches_live_request(&1, &10, &100));
        assert_eq!(focus.phase(), DesktopFocusPhase::AwaitingCompositor);
        assert!(
            !focus.can_dispatch(&1, &100),
            "matching a target is not fabricated compositor confirmation"
        );
        for mismatch in [(2, 10, 100), (1, 11, 100), (1, 10, 101)] {
            assert!(!focus.matches_live_request(&mismatch.0, &mismatch.1, &mismatch.2));
        }
        assert!(focus.compositor_enter(&1, &100));
        let ticket = focus.ticket().unwrap();
        assert!(focus.matches_live_request(&1, &10, &100));
        assert!(focus.can_dispatch_ticket(ticket, &1, &100));
        assert!(focus.compositor_leave(&1, &100));
        assert!(
            !focus.matches_live_request(&1, &10, &100),
            "real keyboard Leave cancels authorization, even for the same target"
        );
    }

    #[test]
    fn popup_lifecycle_requires_fresh_compositor_confirmation() {
        let mut focus = DesktopFocusLease::default();
        focus.request(DesktopFocusIntent::PointerSelection, 1, 10, 100);
        assert_eq!(focus.intent(), Some(DesktopFocusIntent::PointerSelection));
        assert!(focus.compositor_enter(&1, &100));
        focus.cancel(); // Escape / popup teardown returns keyboard to normal clients.
        assert!(!focus.compositor_leave(&1, &100));
        assert!(!focus.can_dispatch(&1, &100));
        focus.request(DesktopFocusIntent::PointerSelection, 1, 10, 101);
        assert!(!focus.can_dispatch(&1, &101));
        assert!(focus.compositor_enter(&1, &101));
        assert!(focus.can_dispatch(&1, &101));
        focus.cancel();
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
    }

    #[test]
    fn focus_timeout_never_grants_late_keyboard_enter() {
        let now = Instant::now();
        let mut focus = DesktopFocusLease::default();
        let ticket = focus
            .request_at(
                DesktopFocusIntent::PointerSelection,
                "seat",
                "DP-1",
                "temporary-1",
                now,
            )
            .unwrap();
        assert_eq!(focus.pending_deadline(), Some(now + DESKTOP_FOCUS_TIMEOUT));
        assert!(!focus.expire_pending_at(now + DESKTOP_FOCUS_TIMEOUT - Duration::from_nanos(1)));
        assert_eq!(focus.phase(), DesktopFocusPhase::AwaitingCompositor);
        assert!(!focus.compositor_enter_at(&"seat", &"temporary-1", now + DESKTOP_FOCUS_TIMEOUT));
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        assert!(!focus.can_dispatch_ticket(ticket, &"seat", &"temporary-1"));
        assert!(!focus.compositor_enter(&"seat", &"temporary-1"));
    }

    #[test]
    fn unconfirmed_exclusive_layer_retires_at_acquisition_deadline() {
        let now = Instant::now();
        let mut focus = DesktopFocusLease::default();
        let ticket = focus
            .request_at(DesktopFocusIntent::PointerSelection, 1, 10, 50, now)
            .unwrap();
        // The overlay's five-second UI lifetime must not extend a pending
        // exclusive keyboard grab when the compositor never confirms Enter.
        let visual_expires = now + Duration::from_secs(5);
        assert!(!focus.should_close_layer_at(
            visual_expires,
            now + DESKTOP_FOCUS_TIMEOUT - Duration::from_nanos(1)
        ));
        assert_eq!(focus.phase(), DesktopFocusPhase::AwaitingCompositor);
        assert!(focus.should_close_layer_at(visual_expires, now + DESKTOP_FOCUS_TIMEOUT));
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        assert_eq!(focus.ticket(), None);
        assert_eq!(focus.pending_deadline(), None);
        assert!(!focus.can_dispatch_ticket(ticket, &1, &50));
        assert!(!focus.compositor_enter_at(
            &1,
            &50,
            now + DESKTOP_FOCUS_TIMEOUT + Duration::from_millis(1)
        ));
    }

    #[test]
    fn compositor_confirmed_layer_uses_its_visual_lifetime_not_pending_deadline() {
        let now = Instant::now();
        let mut focus = DesktopFocusLease::default();
        let ticket = focus
            .request_at(DesktopFocusIntent::PointerSelection, 1, 10, 51, now)
            .unwrap();
        assert!(focus.compositor_enter_at(&1, &51, now + Duration::from_millis(100)));
        assert_eq!(focus.pending_deadline(), None);
        let visual_expires = now + Duration::from_secs(5);
        assert!(!focus.should_close_layer_at(visual_expires, now + DESKTOP_FOCUS_TIMEOUT));
        assert!(focus.can_dispatch_ticket(ticket, &1, &51));
        assert!(
            !focus.should_close_layer_at(visual_expires, visual_expires - Duration::from_nanos(1))
        );
        assert!(focus.should_close_layer_at(visual_expires, visual_expires));
        // Integration closes the surface and cancels the ticket at this point.
        focus.cancel();
        assert!(!focus.can_dispatch_ticket(ticket, &1, &51));
    }

    #[test]
    fn consecutive_activation_rejects_reused_surface_and_old_enter() {
        let now = Instant::now();
        let mut focus = DesktopFocusLease::default();
        let first = focus
            .request_at(DesktopFocusIntent::PointerSelection, 1, 2, 10, now)
            .unwrap();
        assert!(focus.compositor_enter_at(&1, &10, now));
        assert!(focus.can_dispatch_ticket(first, &1, &10));
        assert_eq!(
            focus.request_at(DesktopFocusIntent::PointerSelection, 1, 2, 10, now),
            Err(DesktopFocusError::ReusedSurface)
        );
        // The layer-shell integration must not map an Exclusive surface for
        // this denied request. No stale ticket/deadline/input authorization
        // survives, even after the original compositor Enter succeeded.
        assert_eq!(focus.phase(), DesktopFocusPhase::Idle);
        assert_eq!(focus.ticket(), None);
        assert_eq!(focus.pending_deadline(), None);
        assert!(!focus.can_dispatch(&1, &10));
        assert!(!focus.compositor_enter_at(&1, &10, now));
        let second = focus
            .request_at(DesktopFocusIntent::KeyboardNavigation, 1, 2, 11, now)
            .unwrap();
        assert_ne!(first, second);
        assert!(!focus.can_dispatch_ticket(first, &1, &10));
        assert!(focus.compositor_enter_at(&1, &11, now));
        assert!(focus.can_dispatch_ticket(second, &1, &11));
        assert!(!focus.can_dispatch_ticket(first, &1, &11));
    }

    #[test]
    fn wrong_seat_and_stale_leave_do_not_revoke_new_target() {
        let now = Instant::now();
        let mut focus = DesktopFocusLease::default();
        let _ = focus
            .request_at(DesktopFocusIntent::PointerSelection, 5, 1, 100, now)
            .unwrap();
        assert!(focus.compositor_enter_at(&5, &100, now));
        let next = focus
            .request_at(DesktopFocusIntent::PointerSelection, 5, 2, 101, now)
            .unwrap();
        assert!(!focus.compositor_leave(&5, &100));
        assert!(!focus.compositor_enter_at(&6, &101, now));
        assert_eq!(focus.phase(), DesktopFocusPhase::AwaitingCompositor);
        assert!(focus.compositor_enter_at(&5, &101, now));
        assert!(!focus.output_removed(&1));
        assert!(!focus.seat_removed(&6));
        assert!(focus.can_dispatch_ticket(next, &5, &101));
        assert!(focus.output_removed(&2));
        assert!(!focus.can_dispatch_ticket(next, &5, &101));
        assert_eq!(focus.pending_deadline(), None);
    }

    #[test]
    fn confirmed_focus_is_not_expired_by_acquisition_deadline() {
        let now = Instant::now();
        let mut focus = DesktopFocusLease::default();
        let ticket = focus
            .request_at(DesktopFocusIntent::AssistiveAction, 1, 1, 42, now)
            .unwrap();
        assert!(focus.compositor_enter_at(
            &1,
            &42,
            now + DESKTOP_FOCUS_TIMEOUT - Duration::from_millis(1)
        ));
        assert_eq!(focus.pending_deadline(), None);
        assert!(!focus.expire_pending_at(now + DESKTOP_FOCUS_TIMEOUT * 10));
        assert!(focus.can_dispatch_ticket(ticket, &1, &42));
        assert!(focus.compositor_leave(&1, &42));
        assert!(!focus.can_dispatch_ticket(ticket, &1, &42));
    }

    #[test]
    fn focus_acquisition_interleaving_stress_never_authorizes_stale_input() {
        // Exercise every six-event sequence across confirmation, wrong-seat
        // events, Leave and the event-loop deadline. This is deterministic:
        // the test does not depend on CI wall-clock scheduling or a GPU.
        // The separate native labwc smoke still proves actual keyboard Enter.
        let start = Instant::now();
        for sequence in 0..4096_u32 {
            // 4^6 event orderings
            let mut focus = DesktopFocusLease::<u8, u8, u32>::default();
            let ticket = focus
                .request_at(DesktopFocusIntent::PointerSelection, 1, 7, 100, start)
                .expect("fresh temporary surface");
            let mut choices = sequence;
            let mut at = start;
            for _ in 0..6 {
                at += Duration::from_millis(310);
                match choices & 3 {
                    0 => {
                        focus.compositor_enter_at(&1, &100, at);
                    }
                    1 => {
                        focus.compositor_enter_at(&2, &100, at);
                    }
                    2 => {
                        focus.compositor_leave(&1, &100);
                    }
                    _ => {
                        focus.expire_pending_at(at);
                    }
                }
                choices >>= 2;
                assert_eq!(
                    focus.can_dispatch_ticket(ticket, &1, &100),
                    focus.phase() == DesktopFocusPhase::Confirmed,
                    "sequence {sequence}: only compositor confirmation may authorize keys",
                );
                assert!(!focus.can_dispatch_ticket(ticket, &2, &100));
                assert!(!focus.can_dispatch_ticket(ticket, &1, &999));
                if focus.phase() == DesktopFocusPhase::Idle {
                    assert!(focus.pending_deadline().is_none());
                }
            }
            // Reacquisition must use a new surface/ticket. A late Enter for
            // the old surface cannot authenticate the new request, and a
            // later old Leave must not revoke genuinely new ownership.
            let newer = focus
                .request_at(
                    DesktopFocusIntent::KeyboardNavigation,
                    1,
                    7,
                    101,
                    start + Duration::from_secs(10),
                )
                .expect("new user gesture requires fresh surface");
            assert_ne!(ticket, newer);
            assert!(!focus.can_dispatch_ticket(ticket, &1, &100));
            assert!(!focus.can_dispatch_ticket(ticket, &1, &101));
            if sequence & 1 == 0 {
                assert!(!focus.compositor_enter_at(&1, &100, start + Duration::from_secs(10),));
                assert_eq!(
                    focus.phase(),
                    DesktopFocusPhase::Idle,
                    "stale Enter from the same seat must fail closed"
                );
            } else {
                assert!(focus.compositor_enter_at(&1, &101, start + Duration::from_secs(10),));
                assert!(!focus.compositor_leave(&1, &100));
                assert!(focus.can_dispatch_ticket(newer, &1, &101));
                assert!(!focus.can_dispatch_ticket(ticket, &1, &101));
            }
        }
    }

    #[test]
    fn standalone_focus_smoke_is_valid_posix_shell() {
        // Syntax-only: actual labwc compositor evidence remains a separate
        // acceptance step, and must never be inferred from this test.
        let path = concat!(
            env!("CARGO_MANIFEST_DIR"),
            "/../../scripts/smoke_riceplate_desktop_focus.sh",
        );
        let result = std::process::Command::new("sh")
            .arg("-n")
            .arg(path)
            .output()
            .expect("POSIX shell is required by the Linux desktop test suite");
        assert!(
            result.status.success(),
            "focus smoke syntax: {}",
            String::from_utf8_lossy(&result.stderr)
        );
    }

    #[test]
    fn panel_keys_have_identical_meaning_across_recipes() {
        assert_eq!(panel_key(Keysym::Tab), Some(PanelKey::Step(1)));
        assert_eq!(panel_key(Keysym::ISO_Left_Tab), Some(PanelKey::Step(-1)));
        assert_eq!(panel_key(Keysym::Down), Some(PanelKey::Step(1)));
        assert_eq!(panel_key(Keysym::Left), Some(PanelKey::Step(-1)));
        assert_eq!(panel_key(Keysym::Return), Some(PanelKey::Invoke));
        assert_eq!(panel_key(Keysym::KP_Enter), Some(PanelKey::Invoke));
        assert_eq!(panel_key(Keysym::Menu), Some(PanelKey::Invoke));
        assert_eq!(panel_key(Keysym::Escape), Some(PanelKey::Dismiss));
        assert_eq!(panel_key(Keysym::F2), None);
    }

    #[test]
    fn hit_testing_rejects_outside_and_non_finite_positions_for_two_rices() {
        let classic = recipe::load("classic").unwrap();
        let luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        for style in [&classic, &luna] {
            let width = 1366;
            let placed = recipe::layout(style, width, 2);
            let launcher = placed
                .iter()
                .find(|item| item.widget == Widget::Launcher)
                .unwrap();
            let position = (
                f64::from(launcher.x + launcher.width / 2),
                f64::from(style.height / 2),
            );
            assert_eq!(
                panel_hit(style, width, style.height, position, 2, 0),
                Some(Hit::Launcher)
            );
            for bad in [
                (-1.0, position.1),
                (position.0, -1.0),
                (f64::from(width), position.1),
                (position.0, f64::from(style.height)),
                (position.0, f64::NAN),
                (f64::INFINITY, position.1),
            ] {
                assert_eq!(panel_hit(style, width, style.height, bad, 2, 0), None);
            }
        }
    }

    #[test]
    fn pointer_feedback_is_latched_per_surface_and_does_not_redraw_on_motion_spam() {
        let mut hovered = None;
        let mut pressed = None;
        let a = "output-a";
        let b = "output-b";
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &a,
            Some(Hit::Launcher),
            PointerSignal::Hover
        ));
        assert!(!update_feedback(
            &mut hovered,
            &mut pressed,
            &a,
            Some(Hit::Launcher),
            PointerSignal::Hover
        ));
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &a,
            Some(Hit::Launcher),
            PointerSignal::Press
        ));
        assert_eq!(pressed, Some((a, Hit::Launcher)));
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &b,
            Some(Hit::Task(0)),
            PointerSignal::Hover
        ));
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &a,
            None,
            PointerSignal::Leave
        ));
        assert_eq!(hovered, Some((b, Hit::Task(0))));
        assert_eq!(pressed, None);
        assert!(!update_feedback(
            &mut hovered,
            &mut pressed,
            &a,
            None,
            PointerSignal::Leave
        ));
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &b,
            Some(Hit::Task(0)),
            PointerSignal::Press
        ));
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &b,
            Some(Hit::Task(0)),
            PointerSignal::Release
        ));
        assert_eq!(pressed, None);
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &b,
            None,
            PointerSignal::Leave
        ));
        assert_eq!(hovered, None);
    }

    #[test]
    fn pressed_visual_only_appears_over_its_hit_target() {
        let visual = PanelPointerVisual {
            hovered: Some(Hit::Launcher),
            pressed: Some(Hit::Launcher),
        };
        assert_eq!(visual.button(Hit::Launcher), ButtonVisual::Pressed);
        assert_eq!(visual.button(Hit::Task(0)), ButtonVisual::Normal);
        assert_eq!(
            PanelPointerVisual {
                hovered: None,
                pressed: Some(Hit::Launcher)
            }
            .button(Hit::Launcher),
            ButtonVisual::Normal
        );
    }
    #[test]
    fn unchanged_motion_does_not_clone_wayland_surface_owner() {
        use std::{cell::Cell, rc::Rc};
        #[derive(Debug)]
        struct Owner {
            id: usize,
            clones: Rc<Cell<u64>>,
        }
        impl PartialEq for Owner {
            fn eq(&self, other: &Self) -> bool {
                self.id == other.id
            }
        }
        impl Clone for Owner {
            fn clone(&self) -> Self {
                self.clones.set(self.clones.get() + 1);
                Self {
                    id: self.id,
                    clones: self.clones.clone(),
                }
            }
        }
        let clones = Rc::new(Cell::new(0));
        let owner = Owner {
            id: 1,
            clones: clones.clone(),
        };
        let mut hovered = None;
        let mut pressed = None;
        assert!(update_feedback(
            &mut hovered,
            &mut pressed,
            &owner,
            Some(Hit::Launcher),
            PointerSignal::Hover
        ));
        for _ in 0..10_000 {
            assert!(!update_feedback(
                &mut hovered,
                &mut pressed,
                &owner,
                Some(Hit::Launcher),
                PointerSignal::Hover
            ));
        }
        assert_eq!(
            clones.get(),
            1,
            "unchanged hover must not clone a wl_surface"
        );
    }
}
