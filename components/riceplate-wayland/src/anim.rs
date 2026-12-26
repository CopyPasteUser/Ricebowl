//! Shared timing for shell-owned surfaces (S10.3): easing curves and a start-time tween.
//!
//! No timers live here. A caller keeps a `Tween` while a surface fades in and asks the event
//! loop for one short wake-up per frame only while `active()` is true, so an idle shell has
//! no animation wake-ups. "Reduce motion" makes every tween finished at once. Only surfaces
//! RicePlate draws itself can use this: labwc moves and maps application windows.

use std::time::{Duration, Instant};

/// Fade-in of Spotlight and Launchpad.
pub const FADE_IN: Duration = Duration::from_millis(140);
/// Entrance duration for Windows 10 Fluent flyouts (Start, Search, Calendar, Tray).
pub const WIN10_SLIDE: Duration = Duration::from_millis(160);
/// Entrance duration for the Windows 10 Start menu.
pub const WIN10_START_SLIDE: Duration = Duration::from_millis(190);
/// Expand/collapse duration for the Windows 10 Start menu left navigation rail.
pub const WIN10_RAIL_SLIDE: Duration = Duration::from_millis(170);
/// Entrance duration for the Windows 10 Action Center drawer.
pub const WIN10_DRAWER: Duration = Duration::from_millis(190);
/// Entrance duration for macOS menu bar dropdowns, Spotlight, dialogs, and tray menus.
pub const MACOS_MENU_POP: Duration = Duration::from_millis(145);
/// Entrance duration for the macOS Control Center panel.
pub const MACOS_CONTROL_CENTER: Duration = Duration::from_millis(175);
/// Entrance duration for the macOS Notification Center drawer.
pub const MACOS_DRAWER: Duration = Duration::from_millis(220);
/// Entrance duration for macOS Mission Control and Launchpad.
pub const MACOS_EXPOSE: Duration = Duration::from_millis(230);
/// Close zoom duration for macOS Mission Control.
pub const MACOS_EXPOSE_CLOSE: Duration = Duration::from_millis(140);
/// Close scale/fade duration for macOS Spotlight, Control Center, App Switcher, modals, and sheets.
pub const MACOS_OVERLAY_CLOSE: Duration = Duration::from_millis(120);
/// Close zoom/fade duration for macOS Launchpad.
pub const MACOS_LAUNCHPAD_CLOSE: Duration = Duration::from_millis(145);
/// Close slide-out duration for macOS Notification Center / Win10 Action Center.
pub const MACOS_DRAWER_CLOSE: Duration = Duration::from_millis(165);
/// Close slide-down duration for Windows 10 Fluent flyouts (Search).
pub const WIN10_FLYOUT_CLOSE: Duration = Duration::from_millis(125);
/// Sliding selection highlight duration for the macOS App Switcher.
pub const MACOS_SWITCHER_SLIDE: Duration = Duration::from_millis(125);
/// Dock icon reaction duration for window minimize, restore, and open.
pub const MACOS_WINDOW_PULSE: Duration = Duration::from_millis(260);
/// One animation frame at 60 Hz, the wake-up spacing while a tween runs.
pub const FRAME: Duration = Duration::from_millis(16);

pub fn ease_out_cubic(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    1.0 - (1.0 - t).powi(3)
}

pub fn ease_out_quint(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    1.0 - (1.0 - t).powi(5)
}

pub fn ease_in_out(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// Damped spring step response: starts at 0, overshoots slightly, settles at 1.
pub fn spring(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    if t >= 1.0 {
        return 1.0;
    }
    1.0 - (-6.0 * t).exp() * (12.0 * t).cos()
}

#[derive(Debug, Clone, Copy)]
pub struct Tween {
    start: Instant,
    duration: Duration,
    instant: bool,
}

impl Tween {
    pub fn new(start: Instant, duration: Duration, reduce_motion: bool) -> Self {
        Self {
            start,
            duration,
            instant: reduce_motion || duration.is_zero(),
        }
    }

    /// Linear progress in `0.0..=1.0`.
    pub fn progress(&self, now: Instant) -> f32 {
        if self.instant {
            return 1.0;
        }
        let elapsed = now.saturating_duration_since(self.start);
        (elapsed.as_secs_f32() / self.duration.as_secs_f32()).clamp(0.0, 1.0)
    }

    pub fn active(&self, now: Instant) -> bool {
        self.progress(now) < 1.0
    }

    /// Fade value (ease-out) in `0.0..=1.0`.
    pub fn fade(&self, now: Instant) -> f32 {
        ease_out_cubic(self.progress(now))
    }
}

/// Multiply a premultiplied ARGB8888 canvas by `alpha` (0.0..=1.0). No-op at 1.0.
pub fn scale_alpha(canvas: &mut [u8], alpha: f32) {
    if alpha >= 1.0 {
        return;
    }
    let a = (alpha.clamp(0.0, 1.0) * 256.0) as u32;
    for byte in canvas.iter_mut() {
        *byte = ((u32::from(*byte) * a) >> 8) as u8;
    }
}

/// Windows 10 upward entrance (Start, Search, flyouts): shifts pixels downward
/// by `(1 - eased) * max_px` rows (clearing the top edge) and fades in smoothly.
pub fn slide_up_fade(canvas: &mut [u8], width: usize, height: usize, max_px: usize, p: f32) {
    let eased = ease_out_quint(p);
    if eased >= 1.0 {
        return;
    }
    let stride = width.saturating_mul(4);
    let shift = (((1.0 - eased) * max_px as f32).round() as usize).min(height);
    if shift > 0 && stride > 0 && canvas.len() >= stride.saturating_mul(height) {
        for y in (shift..height).rev() {
            let dst = y * stride;
            let src = (y - shift) * stride;
            canvas.copy_within(src..src + stride, dst);
        }
        canvas[..shift * stride].fill(0);
    }
    scale_alpha(canvas, eased);
}

/// Windows 10 right-edge drawer entrance (Action Center): shifts pixels right
/// by `(1 - eased) * max_px` columns and gently fades in.
pub fn slide_from_right_fade(
    canvas: &mut [u8],
    width: usize,
    height: usize,
    max_px: usize,
    p: f32,
) {
    let eased = ease_out_quint(p);
    if eased >= 1.0 {
        return;
    }
    let stride = width.saturating_mul(4);
    let shift_px = (((1.0 - eased) * max_px as f32).round() as usize).min(width);
    let shift = shift_px.saturating_mul(4);
    if shift > 0 && stride > 0 && canvas.len() >= stride.saturating_mul(height) {
        for y in 0..height {
            let row = y * stride;
            canvas.copy_within(row..row + stride - shift, row + shift);
            canvas[row..row + shift].fill(0);
        }
    }
    scale_alpha(canvas, 0.35 + 0.65 * eased);
}

/// Downward entrance for top-anchored popups: shifts pixels upward by
/// `(1 - eased) * max_px` rows (clearing the bottom edge) and fades in.
pub fn slide_down_fade(canvas: &mut [u8], width: usize, height: usize, max_px: usize, p: f32) {
    let eased = ease_out_quint(p);
    if eased >= 1.0 {
        return;
    }
    let stride = width.saturating_mul(4);
    let shift = (((1.0 - eased) * max_px as f32).round() as usize).min(height);
    if shift > 0 && stride > 0 && canvas.len() >= stride.saturating_mul(height) {
        for y in 0..height - shift {
            let dst = y * stride;
            let src = (y + shift) * stride;
            canvas.copy_within(src..src + stride, dst);
        }
        canvas[(height - shift) * stride..height * stride].fill(0);
    }
    scale_alpha(canvas, eased);
}

/// Slide-in/out progress of the auto-hiding Dock: 1.0 fully shown, 0.0 fully hidden.
/// Re-targeting mid-flight starts from the current value, so an interrupted hide
/// turns around smoothly instead of jumping.
#[derive(Debug, Clone, Copy)]
pub struct Slide {
    from: f32,
    to: f32,
    start: Instant,
    duration: Duration,
}

pub const SLIDE: Duration = Duration::from_millis(220);

impl Slide {
    pub fn at(value: f32) -> Self {
        Self::with_duration(value, SLIDE)
    }

    pub fn with_duration(value: f32, duration: Duration) -> Self {
        Self {
            from: value,
            to: value,
            start: Instant::now(),
            duration,
        }
    }

    pub fn snap(&mut self, value: f32) {
        let duration = self.duration;
        *self = Self::with_duration(value, duration);
    }

    pub fn retarget(&mut self, now: Instant, to: f32, reduce_motion: bool) {
        if (self.to - to).abs() < f32::EPSILON {
            return;
        }
        if reduce_motion {
            self.snap(to);
            return;
        }
        self.from = self.value(now);
        self.to = to;
        self.start = now;
    }

    fn progress(&self, now: Instant) -> f32 {
        (now.saturating_duration_since(self.start).as_secs_f32() / self.duration.as_secs_f32())
            .clamp(0.0, 1.0)
    }

    pub fn value(&self, now: Instant) -> f32 {
        let p = self.progress(now);
        let eased = if self.to >= self.from {
            ease_out_cubic(p)
        } else {
            ease_in_out(p)
        };
        self.from + (self.to - self.from) * eased
    }

    pub fn active(&self, now: Instant) -> bool {
        self.progress(now) < 1.0 && (self.to - self.from).abs() > f32::EPSILON
    }

    pub fn target(&self) -> f32 {
        self.to
    }
}

/// Page-turn slide of a paged grid: rewrite rows `top..bottom` of `new` so that the page it
/// holds slides in over `old` (the previous page). `dir` 1: the new page enters from the right
/// (content moves left), -1: from the left. `p` is the eased progress `0.0..=1.0`.
pub fn slide_pages(
    new: &mut [u8],
    old: &[u8],
    width: usize,
    height: usize,
    (top, bottom): (usize, usize),
    dir: i8,
    p: f32,
) {
    if new.len() < width * height * 4 || old.len() < new.len() || width == 0 {
        return;
    }
    let shift = ((width as f32) * p.clamp(0.0, 1.0)).round() as usize;
    if shift == 0 || shift >= width {
        return;
    }
    let stride = width * 4;
    let bottom = bottom.min(height);
    for y in top.min(bottom)..bottom {
        let row = &mut new[y * stride..(y + 1) * stride];
        let old_row = &old[y * stride..(y + 1) * stride];
        let fresh = row.to_vec();
        if dir >= 0 {
            let split = (width - shift) * 4;
            row[..split].copy_from_slice(&old_row[shift * 4..]);
            row[split..].copy_from_slice(&fresh[..shift * 4]);
        } else {
            let split = shift * 4;
            row[..split].copy_from_slice(&fresh[(width - shift) * 4..]);
            row[split..].copy_from_slice(&old_row[..(width - shift) * 4]);
        }
    }
}

/// Move the painted rows/columns towards a screen edge by `offset` buffer pixels, leaving
/// transparent pixels behind (the Dock sliding out of view). `edge`: 0 bottom, 1 left, 2 right.
pub fn slide_canvas(canvas: &mut [u8], width: usize, height: usize, edge: u8, offset: usize) {
    if offset == 0 || canvas.len() < width * height * 4 {
        return;
    }
    let stride = width * 4;
    match edge {
        0 => {
            if offset >= height {
                canvas[..stride * height].fill(0);
                return;
            }
            canvas.copy_within(0..stride * (height - offset), stride * offset);
            canvas[..stride * offset].fill(0);
        }
        _ => {
            if offset >= width {
                canvas[..stride * height].fill(0);
                return;
            }
            let shift = offset * 4;
            for row in canvas.chunks_exact_mut(stride).take(height) {
                if edge == 1 {
                    row.copy_within(shift.., 0);
                    row[stride - shift..].fill(0);
                } else {
                    row.copy_within(..stride - shift, shift);
                    row[..shift].fill(0);
                }
            }
        }
    }
}

/// Write scaled premultiplied ARGB8888 pixels from `src` into `canvas` around normalized
/// `anchor` `(ax, ay)` in `0.0..=1.0`, scaling all 4 channels by `alpha`.
pub fn zoom_from_source(
    canvas: &mut [u8],
    src: &[u8],
    width: usize,
    height: usize,
    scale: f32,
    anchor: (f32, f32),
    alpha: f32,
) {
    let needed = width.saturating_mul(height).saturating_mul(4);
    if width == 0
        || height == 0
        || !scale.is_finite()
        || scale <= 0.01
        || canvas.len() < needed
        || src.len() < needed
    {
        return;
    }
    if (scale - 1.0).abs() < 1e-4 {
        canvas[..needed].copy_from_slice(&src[..needed]);
        scale_alpha(&mut canvas[..needed], alpha);
        return;
    }
    let ax = anchor.0.clamp(0.0, 1.0) * width as f32;
    let ay = anchor.1.clamp(0.0, 1.0) * height as f32;
    let inv = 1.0 / scale;
    let step_fp = (inv * 65536.0).round() as i64;
    let start_x_fp = ((ax + (0.5 - ax) * inv) * 65536.0).round() as i64;
    let start_y_fp = ((ay + (0.5 - ay) * inv) * 65536.0).round() as i64;
    let a = (alpha.clamp(0.0, 1.0) * 256.0) as u32;
    let stride = width * 4;
    let w_i = width as i64;
    let h_i = height as i64;
    let mut sy_fp = start_y_fp;
    for y in 0..height {
        let row_dst = &mut canvas[y * stride..(y + 1) * stride];
        let sy = sy_fp >> 16;
        if sy < 0 || sy >= h_i {
            row_dst.fill(0);
        } else {
            let row_src = &src[(sy as usize) * stride..((sy as usize) + 1) * stride];
            let mut sx_fp = start_x_fp;
            for x in 0..width {
                let sx = sx_fp >> 16;
                let di = x * 4;
                if sx < 0 || sx >= w_i {
                    row_dst[di] = 0;
                    row_dst[di + 1] = 0;
                    row_dst[di + 2] = 0;
                    row_dst[di + 3] = 0;
                } else {
                    let si = (sx as usize) * 4;
                    row_dst[di] = ((u32::from(row_src[si]) * a) >> 8) as u8;
                    row_dst[di + 1] = ((u32::from(row_src[si + 1]) * a) >> 8) as u8;
                    row_dst[di + 2] = ((u32::from(row_src[si + 2]) * a) >> 8) as u8;
                    row_dst[di + 3] = ((u32::from(row_src[si + 3]) * a) >> 8) as u8;
                }
                sx_fp += step_fp;
            }
        }
        sy_fp += step_fp;
    }
}

/// Scale and fade a premultiplied ARGB8888 canvas around normalized `anchor` from
/// `start_scale` to `1.0` using fast-launch quint deceleration.
pub fn scale_in_fade(
    canvas: &mut [u8],
    width: usize,
    height: usize,
    start_scale: f32,
    anchor: (f32, f32),
    p: f32,
) {
    let needed = width.saturating_mul(height).saturating_mul(4);
    if p >= 1.0 || width == 0 || height == 0 || canvas.len() < needed {
        return;
    }
    let eased = ease_out_quint(p);
    let scale = start_scale + (1.0 - start_scale) * eased;
    let alpha = if start_scale < 1.0 {
        0.20 + 0.80 * ease_out_cubic(p)
    } else {
        ease_out_cubic(p)
    };
    let src = canvas[..needed].to_vec();
    zoom_from_source(canvas, &src, width, height, scale, anchor, alpha);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn easing_curves_hit_their_end_points_and_stay_monotonic_where_expected() {
        for f in [ease_out_cubic, ease_in_out, spring] {
            assert!(f(0.0).abs() < 1e-3, "starts at 0");
            assert!((f(1.0) - 1.0).abs() < 1e-3, "ends at 1");
        }
        let mut last = 0.0;
        for step in 1..=20 {
            let v = ease_out_cubic(step as f32 / 20.0);
            assert!(v >= last);
            last = v;
        }
        assert!(
            (1..40).any(|s| spring(s as f32 / 40.0) > 1.0),
            "the spring overshoots once"
        );
        assert_eq!(ease_out_cubic(-3.0), 0.0);
        assert_eq!(ease_in_out(9.0), 1.0);
    }

    #[test]
    fn tween_runs_for_its_duration_and_is_idle_afterwards() {
        let start = Instant::now();
        let tween = Tween::new(start, Duration::from_millis(100), false);
        assert!(tween.active(start));
        assert!(tween.fade(start) < 0.01);
        let mid = start + Duration::from_millis(50);
        assert!(tween.active(mid));
        assert!(tween.fade(mid) > 0.5 && tween.fade(mid) < 1.0);
        let end = start + Duration::from_millis(100);
        assert!(!tween.active(end), "no wake-ups once finished");
        assert_eq!(tween.fade(end), 1.0);
    }

    #[test]
    fn reduce_motion_and_zero_duration_finish_at_once() {
        let now = Instant::now();
        assert!(!Tween::new(now, FADE_IN, true).active(now));
        assert_eq!(Tween::new(now, FADE_IN, true).fade(now), 1.0);
        assert!(!Tween::new(now, Duration::ZERO, false).active(now));
    }

    #[test]
    fn scaling_the_canvas_keeps_premultiplied_values_and_ignores_full_alpha() {
        let mut px = [200u8, 100, 50, 255];
        scale_alpha(&mut px, 1.0);
        assert_eq!(px, [200, 100, 50, 255]);
        scale_alpha(&mut px, 0.5);
        assert_eq!(px, [100, 50, 25, 127]);
        scale_alpha(&mut px, 0.0);
        assert_eq!(px, [0, 0, 0, 0]);
    }

    #[test]
    fn slide_turns_around_from_where_it_is() {
        let t0 = Instant::now();
        let mut s = Slide::at(1.0);
        s.retarget(t0, 0.0, false);
        let mid = t0 + Duration::from_millis(110);
        let v = s.value(mid);
        assert!(v > 0.0 && v < 1.0);
        s.retarget(mid, 1.0, false);
        assert!((s.value(mid) - v).abs() < 1e-3, "no jump when reversing");
        assert!(!s.active(mid + SLIDE));
        assert_eq!(s.value(mid + SLIDE), 1.0);
        let mut r = Slide::at(1.0);
        r.retarget(t0, 0.0, true);
        assert_eq!(r.value(t0), 0.0);
        assert!(!r.active(t0));
    }

    #[test]
    fn slide_canvas_moves_pixels_towards_the_edge() {
        let mut c: Vec<u8> = (0..4 * 4 * 4).map(|i| (i / 4 + 1) as u8).collect();
        slide_canvas(&mut c, 4, 4, 0, 1);
        assert_eq!(&c[..16], &[0u8; 16]);
        assert_eq!(c[16], 1);
        let mut l: Vec<u8> = vec![7; 4 * 4 * 4];
        slide_canvas(&mut l, 4, 4, 1, 2);
        assert_eq!(&l[0..8], &[7u8; 8]);
        assert_eq!(&l[8..16], &[0u8; 8]);
        let mut r: Vec<u8> = vec![7; 4 * 4 * 4];
        slide_canvas(&mut r, 4, 4, 2, 4);
        assert!(r.iter().all(|b| *b == 0));
    }

    #[test]
    fn page_slide_moves_old_page_out_and_new_page_in() {
        // 4 px wide, 1 row: old page all 1s, new page all 2s.
        let (w, h) = (4_usize, 1_usize);
        let old = vec![1_u8; w * h * 4];
        let mut new = vec![2_u8; w * h * 4];
        slide_pages(&mut new, &old, w, h, (0, 1), 1, 0.5);
        // Forward: old page on the left half, new page entering on the right half.
        assert_eq!(&new[..8], &[1; 8]);
        assert_eq!(&new[8..], &[2; 8]);
        let mut new = vec![2_u8; w * h * 4];
        slide_pages(&mut new, &old, w, h, (0, 1), -1, 0.5);
        assert_eq!(&new[..8], &[2; 8]);
        assert_eq!(&new[8..], &[1; 8]);
        // Progress 0 and 1 leave the finished page untouched; rows outside the band stay.
        let mut new = vec![2_u8; w * 2 * 4];
        let old2 = vec![1_u8; w * 2 * 4];
        slide_pages(&mut new, &old2, w, 2, (1, 2), 1, 0.25);
        assert_eq!(&new[..16], &[2; 16]);
        slide_pages(&mut new, &old2, w, 2, (0, 2), 1, 1.0);
        assert_eq!(&new[..16], &[2; 16]);
    }

    #[test]
    fn win10_slide_helpers_shift_and_finish_cleanly() {
        let mut up = vec![255u8; 4 * 4 * 4];
        slide_up_fade(&mut up, 4, 4, 2, 0.0);
        assert!(up[..4 * 2 * 4].iter().all(|b| *b == 0));
        let mut done = vec![123u8; 4 * 4 * 4];
        slide_up_fade(&mut done, 4, 4, 2, 1.0);
        assert!(done.iter().all(|b| *b == 123));

        let mut right = vec![255u8; 4 * 2 * 4];
        slide_from_right_fade(&mut right, 4, 2, 2, 0.0);
        assert!(right[..8].iter().all(|b| *b == 0));
        assert!(right[8] > 0);
        let mut done_r = vec![88u8; 4 * 2 * 4];
        slide_from_right_fade(&mut done_r, 4, 2, 2, 1.0);
        assert!(done_r.iter().all(|b| *b == 88));

        let mut down = vec![255u8; 4 * 4 * 4];
        slide_down_fade(&mut down, 4, 4, 2, 0.0);
        assert!(down[4 * 2 * 4..].iter().all(|b| *b == 0));
    }

    #[test]
    fn quint_curve_slide_duration_and_zoom_helpers_behave_cleanly() {
        assert_eq!(ease_out_quint(0.0), 0.0);
        assert_eq!(ease_out_quint(1.0), 1.0);
        assert!(ease_out_quint(0.5) > ease_out_cubic(0.5));

        let mut s = Slide::with_duration(0.0, WIN10_RAIL_SLIDE);
        let t0 = Instant::now();
        s.retarget(t0, 1.0, false);
        assert!(s.active(t0 + Duration::from_millis(80)));
        assert!(!s.active(t0 + WIN10_RAIL_SLIDE));
        s.snap(0.0);
        assert_eq!(s.duration, WIN10_RAIL_SLIDE);

        let src = vec![200u8; 8 * 8 * 4];
        let mut dst = vec![0u8; 8 * 8 * 4];
        zoom_from_source(&mut dst, &src, 8, 8, 1.0, (0.5, 0.5), 1.0);
        assert_eq!(dst, src);

        let mut scaled = vec![200u8; 8 * 8 * 4];
        scale_in_fade(&mut scaled, 8, 8, 0.5, (0.5, 0.5), 0.0);
        assert_eq!(scaled[..4], [0, 0, 0, 0]);
        let center_idx = (4 * 8 + 4) * 4;
        assert!(scaled[center_idx] > 0 && scaled[center_idx] < 200);

        let mut finished = vec![123u8; 8 * 8 * 4];
        scale_in_fade(&mut finished, 8, 8, 0.5, (0.5, 0.5), 1.0);
        assert!(finished.iter().all(|b| *b == 123));
    }
}
