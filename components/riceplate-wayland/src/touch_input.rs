//! Touch gesture state machine (P1-8).
//!
//! `wl_touch` points are folded into pointer-equivalent actions so the taskbar,
//! Start, tray and desktop reuse their existing, tested pointer paths:
//!
//! * a short touch that stays inside the slop radius is a left click on lift;
//! * holding still for [`LONG_PRESS`] is a right click, fired while the finger
//!   is still down (the lift then only ends the gesture);
//! * leaving the slop radius starts a drag (a left press at the touch origin
//!   followed by motion), which moves desktop icons like the mouse does.
//!
//! Only the first finger is tracked; further fingers are ignored until it is
//! lifted. The machine is pure: callers pass `Instant`s, so it needs no timer
//! thread; the event loop only has to wake at [`Tracker::deadline`].
use std::time::{Duration, Instant};

/// Hold time before a still finger becomes a right click.
pub const LONG_PRESS: Duration = Duration::from_millis(500);
/// Finger jitter tolerated before a touch turns into a drag (surface px).
/// Larger than a mouse click tolerance because a fingertip is imprecise.
pub const TOUCH_SLOP: f64 = 16.0;

pub type Point = (f64, f64);

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Action {
    /// Finger landed: show hover state at the position.
    Hover(Point),
    /// Short tap: left click at the origin.
    Tap(Point),
    /// Long press: right click at the origin.
    LongPress(Point),
    /// Slop exceeded: left press at the origin.
    DragStart(Point),
    DragMove(Point),
    /// Lift or cancel while dragging: left release.
    DragEnd(Point),
    /// Gesture finished: drop hover.
    Leave,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Phase {
    Pending,
    LongFired,
    Dragging,
}

#[derive(Debug, Clone, Copy)]
struct Active {
    id: i32,
    origin: Point,
    last: Point,
    down_at: Instant,
    phase: Phase,
}

#[derive(Debug, Default)]
pub struct Tracker {
    active: Option<Active>,
}

fn outside_slop(a: Point, b: Point) -> bool {
    let (dx, dy) = (a.0 - b.0, a.1 - b.1);
    dx * dx + dy * dy > TOUCH_SLOP * TOUCH_SLOP
}

impl Tracker {
    pub fn is_active(&self) -> bool {
        self.active.is_some()
    }

    /// When the event loop must wake to fire a long press, if one is pending.
    pub fn deadline(&self) -> Option<Instant> {
        self.active
            .filter(|a| a.phase == Phase::Pending)
            .map(|a| a.down_at + LONG_PRESS)
    }

    pub fn down(&mut self, id: i32, pos: Point, now: Instant) -> Vec<Action> {
        if self.active.is_some() {
            return Vec::new();
        }
        self.active = Some(Active {
            id,
            origin: pos,
            last: pos,
            down_at: now,
            phase: Phase::Pending,
        });
        vec![Action::Hover(pos)]
    }

    pub fn motion(&mut self, id: i32, pos: Point) -> Vec<Action> {
        let Some(active) = self.active.as_mut().filter(|a| a.id == id) else {
            return Vec::new();
        };
        active.last = pos;
        match active.phase {
            Phase::Pending if outside_slop(pos, active.origin) => {
                active.phase = Phase::Dragging;
                vec![Action::DragStart(active.origin), Action::DragMove(pos)]
            }
            Phase::Dragging => vec![Action::DragMove(pos)],
            _ => Vec::new(),
        }
    }

    /// Fire the long press once its deadline has passed.
    pub fn tick(&mut self, now: Instant) -> Vec<Action> {
        match self.active.as_mut() {
            Some(a) if a.phase == Phase::Pending && now >= a.down_at + LONG_PRESS => {
                a.phase = Phase::LongFired;
                vec![Action::LongPress(a.origin)]
            }
            _ => Vec::new(),
        }
    }

    pub fn up(&mut self, id: i32, now: Instant) -> Vec<Action> {
        if self.active.is_none_or(|a| a.id != id) {
            return Vec::new();
        }
        let mut actions = self.tick(now);
        let Some(active) = self.active.take() else {
            return actions;
        };
        match active.phase {
            Phase::Pending => actions.push(Action::Tap(active.origin)),
            Phase::Dragging => actions.push(Action::DragEnd(active.last)),
            Phase::LongFired => {}
        }
        actions.push(Action::Leave);
        actions
    }

    /// Compositor cancelled the sequence or the device vanished. Never leaves
    /// a pressed state behind and never turns the cancelled touch into a click.
    pub fn cancel(&mut self) -> Vec<Action> {
        match self.active.take() {
            Some(a) if a.phase == Phase::Dragging => {
                vec![Action::DragEnd(a.last), Action::Leave]
            }
            Some(_) => vec![Action::Leave],
            None => Vec::new(),
        }
    }
}

/// Touch hit slop for a panel: any touch inside the panel's height is treated
/// as on the button row, so a fingertip that lands between or above the
/// painted controls still reaches the taskbar, Start button or tray.
pub fn panel_slop_position(pos: Point, panel_height: u32, control_height: u32) -> Point {
    let h = f64::from(panel_height.min(control_height).max(1));
    if pos.1 >= 0.0 && pos.1 < f64::from(panel_height) {
        (pos.0, h / 2.0)
    } else {
        pos
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn short_tap_is_one_left_click_at_the_origin() {
        let mut t = Tracker::default();
        let now = Instant::now();
        assert_eq!(
            t.down(1, (10.0, 10.0), now),
            vec![Action::Hover((10.0, 10.0))]
        );
        assert!(t.motion(1, (14.0, 12.0)).is_empty());
        let out = t.up(1, now + Duration::from_millis(120));
        assert_eq!(out, vec![Action::Tap((10.0, 10.0)), Action::Leave]);
        assert!(!t.is_active());
    }

    #[test]
    fn long_press_fires_once_at_500ms_and_lift_does_not_click() {
        let mut t = Tracker::default();
        let now = Instant::now();
        t.down(1, (5.0, 5.0), now);
        assert_eq!(t.deadline(), Some(now + LONG_PRESS));
        assert!(t.tick(now + Duration::from_millis(499)).is_empty());
        assert_eq!(
            t.tick(now + Duration::from_millis(500)),
            vec![Action::LongPress((5.0, 5.0))]
        );
        assert_eq!(t.deadline(), None);
        assert!(t.tick(now + Duration::from_millis(900)).is_empty());
        assert_eq!(t.up(1, now + Duration::from_secs(1)), vec![Action::Leave]);
    }

    #[test]
    fn lift_after_deadline_without_tick_is_a_long_press_not_a_tap() {
        let mut t = Tracker::default();
        let now = Instant::now();
        t.down(1, (5.0, 5.0), now);
        let out = t.up(1, now + Duration::from_millis(700));
        assert_eq!(out, vec![Action::LongPress((5.0, 5.0)), Action::Leave]);
    }

    #[test]
    fn leaving_slop_drags_from_the_origin_and_never_clicks() {
        let mut t = Tracker::default();
        let now = Instant::now();
        t.down(1, (0.0, 0.0), now);
        assert_eq!(
            t.motion(1, (30.0, 0.0)),
            vec![Action::DragStart((0.0, 0.0)), Action::DragMove((30.0, 0.0))]
        );
        assert_eq!(t.deadline(), None);
        assert_eq!(
            t.motion(1, (40.0, 5.0)),
            vec![Action::DragMove((40.0, 5.0))]
        );
        // Returning to the origin does not turn the drag back into a tap.
        t.motion(1, (1.0, 1.0));
        assert_eq!(
            t.up(1, now + Duration::from_millis(900)),
            vec![Action::DragEnd((1.0, 1.0)), Action::Leave]
        );
    }

    #[test]
    fn slop_boundary_is_sixteen_pixels() {
        let mut t = Tracker::default();
        t.down(1, (0.0, 0.0), Instant::now());
        assert!(t.motion(1, (16.0, 0.0)).is_empty());
        assert!(!t.motion(1, (16.1, 0.0)).is_empty());
    }

    #[test]
    fn second_finger_is_ignored_and_other_ids_cannot_end_the_gesture() {
        let mut t = Tracker::default();
        let now = Instant::now();
        t.down(1, (0.0, 0.0), now);
        assert!(t.down(2, (50.0, 50.0), now).is_empty());
        assert!(t.motion(2, (90.0, 90.0)).is_empty());
        assert!(t.up(2, now).is_empty());
        assert!(t.is_active());
        assert_eq!(t.up(1, now), vec![Action::Tap((0.0, 0.0)), Action::Leave]);
        assert_eq!(t.down(2, (3.0, 3.0), now), vec![Action::Hover((3.0, 3.0))]);
    }

    #[test]
    fn cancel_releases_a_drag_and_never_clicks() {
        let mut t = Tracker::default();
        let now = Instant::now();
        t.down(1, (0.0, 0.0), now);
        assert_eq!(t.cancel(), vec![Action::Leave]);
        t.down(1, (0.0, 0.0), now);
        t.motion(1, (40.0, 0.0));
        assert_eq!(
            t.cancel(),
            vec![Action::DragEnd((40.0, 0.0)), Action::Leave]
        );
        assert!(t.cancel().is_empty());
        assert!(t.up(1, now).is_empty());
    }

    #[test]
    fn panel_slop_centres_touches_within_the_panel_only() {
        assert_eq!(panel_slop_position((120.0, 2.0), 30, 30), (120.0, 15.0));
        assert_eq!(panel_slop_position((120.0, 29.0), 40, 30), (120.0, 15.0));
        assert_eq!(panel_slop_position((120.0, 35.0), 30, 30), (120.0, 35.0));
        assert_eq!(panel_slop_position((1.0, -1.0), 30, 30), (1.0, -1.0));
    }
}
