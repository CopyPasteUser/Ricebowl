//! Window pictures for the Windows 10 window switcher and taskbar cards.
//!
//! labwc on wlroots 0.17 has no per-window capture. `zwlr_screencopy` copies a
//! whole output, so the shell takes one picture while a window is active and on
//! top, cuts the window out, and keeps a small copy until the window closes:
//!
//! * full screen: the whole output; maximized: the output without the taskbar;
//! * floating with a frame drawn by labwc: the rectangle outlined in the
//!   active frame colour;
//! * anything else (a floating window that draws its own frame): no picture.
//!   The switcher then shows the application icon instead of a guess.
//!
//! Pictures stay in memory, are never written anywhere, and nothing runs on a
//! timer while windows rest: a picture follows an activation or a switch.

use std::{
    rc::Rc,
    time::{Duration, Instant},
};

use smithay_client_toolkit::shm::slot::{Buffer, SlotPool};
use wayland_client::{
    protocol::{wl_output, wl_shm},
    Connection, Dispatch, Proxy, QueueHandle, WEnum,
};
use wayland_protocols_wlr::{
    foreign_toplevel::v1::client::zwlr_foreign_toplevel_handle_v1::ZwlrForeignToplevelHandleV1,
    screencopy::v1::client::{
        zwlr_screencopy_frame_v1::{self, ZwlrScreencopyFrameV1},
        zwlr_screencopy_manager_v1::{self, ZwlrScreencopyManagerV1},
    },
};

use crate::{recipe::Feature, RicePlate};

/// Largest kept picture; RGB, so at most 300 KB for one window.
const KEEP: (u32, u32) = (400, 250);
const MAX_KEPT: usize = 16;
/// A window that became active has drawn itself by then.
const SETTLE: Duration = Duration::from_millis(700);
/// After an activation a picture this young is still good enough.
const IDLE_AGE: Duration = Duration::from_secs(10);
/// Before the switcher opens or the pointer reaches the taskbar.
const SWITCH_AGE: Duration = Duration::from_secs(2);
/// The switcher never waits longer than this for its first picture.
const SWITCH_WAIT: Duration = Duration::from_millis(90);
/// A frame without an answer is dropped after this time.
const FRAME_LIMIT: Duration = Duration::from_secs(1);

#[derive(Debug)]
pub(crate) struct Preview {
    pub width: u32,
    pub height: u32,
    /// Tightly packed RGB rows.
    rgb: Vec<u8>,
}

impl Preview {
    pub fn pixel(&self, x: u32, y: u32) -> [u8; 4] {
        let at = ((y * self.width + x) * 3) as usize;
        self.rgb
            .get(at..at + 3)
            .map_or([0; 4], |p| [p[0], p[1], p[2], 255])
    }
}

/// Where the window is in the picture of its output.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Place {
    Full,
    /// Output without the taskbar: part of the height, at the top or bottom.
    Maximized {
        panel: u32,
        of: u32,
        top: bool,
    },
    Framed(u32),
}

struct Shot {
    frame: ZwlrScreencopyFrameV1,
    window: ZwlrForeignToplevelHandleV1,
    place: Place,
    started: Instant,
    inverted: bool,
    picture: Option<Copied>,
}

struct Copied {
    pool: SlotPool,
    buffer: Buffer,
    width: u32,
    height: u32,
    stride: u32,
    /// The first byte is red (the `*BGR8888` formats).
    red_first: bool,
}

struct Kept {
    window: ZwlrForeignToplevelHandleV1,
    preview: Rc<Preview>,
    taken: Instant,
}

/// A switcher that waits for the picture of the current window.
struct PendingSwitch {
    until: Instant,
    held: bool,
    back: bool,
}

#[derive(Default)]
pub(crate) struct Previews {
    manager: Option<ZwlrScreencopyManagerV1>,
    kept: Vec<Kept>,
    shot: Option<Shot>,
    due: Option<Instant>,
    pending: Option<PendingSwitch>,
}

impl Previews {
    pub fn new(manager: Option<ZwlrScreencopyManagerV1>) -> Self {
        Self {
            manager,
            ..Self::default()
        }
    }

    pub fn get(&self, window: &ZwlrForeignToplevelHandleV1) -> Option<Rc<Preview>> {
        self.kept
            .iter()
            .find(|kept| kept.window == *window)
            .map(|kept| kept.preview.clone())
    }

    pub fn closed(&mut self, window: &ZwlrForeignToplevelHandleV1) {
        self.kept.retain(|kept| kept.window != *window);
        if self
            .shot
            .as_ref()
            .is_some_and(|shot| shot.window == *window)
        {
            self.drop_shot();
        }
    }

    /// Next moment at which something has to happen; `None` while idle.
    pub fn deadline(&self) -> Option<Instant> {
        [
            self.due,
            self.pending.as_ref().map(|pending| pending.until),
            self.shot.as_ref().map(|shot| shot.started + FRAME_LIMIT),
        ]
        .into_iter()
        .flatten()
        .min()
    }

    fn drop_shot(&mut self) {
        if let Some(shot) = self.shot.take() {
            shot.frame.destroy();
        }
    }

    fn keep(&mut self, window: ZwlrForeignToplevelHandleV1, preview: Preview) {
        self.kept.retain(|kept| kept.window != window);
        if self.kept.len() >= MAX_KEPT {
            self.kept.remove(0);
        }
        self.kept.push(Kept {
            window,
            preview: Rc::new(preview),
            taken: Instant::now(),
        });
    }
}

struct Raw<'a> {
    data: &'a [u8],
    width: u32,
    height: u32,
    stride: u32,
    red_first: bool,
    inverted: bool,
}

impl Raw<'_> {
    fn rgb(&self, x: u32, y: u32) -> [u8; 3] {
        let row = if self.inverted {
            self.height - 1 - y
        } else {
            y
        };
        let at = row as usize * self.stride as usize + x as usize * 4;
        match self.data.get(at..at + 3) {
            Some(p) if self.red_first => [p[0], p[1], p[2]],
            Some(p) => [p[2], p[1], p[0]],
            None => [0; 3],
        }
    }

    fn crop(&self, place: Place) -> Option<Rect> {
        let all = Rect {
            x: 0,
            y: 0,
            w: self.width,
            h: self.height,
        };
        match place {
            Place::Full => Some(all),
            Place::Maximized { panel, of, top } => {
                let cut = (u64::from(self.height) * u64::from(panel.min(of)) / u64::from(of.max(1)))
                    as u32;
                (cut < self.height).then(|| Rect {
                    y: if top { cut } else { 0 },
                    h: self.height - cut,
                    ..all
                })
            }
            Place::Framed(colour) => self.outlined(colour),
        }
    }

    /// The first rectangle whose four edges are drawn in `colour`. At a
    /// fractional scale labwc blends the sides and the corners of the title
    /// bar. So the search starts at the lower edge, follows the sides up to
    /// the title bar, and takes the next long line above as the upper edge.
    fn outlined(&self, colour: u32) -> Option<Rect> {
        const MIN: u32 = 100;
        const SLACK: u32 = 3;
        /// Title bar of 30 at twice the size, and its edge.
        const TITLE: u32 = 64;
        let [b, g, r, _] = colour.to_le_bytes();
        let is = |x: u32, y: u32| {
            let [pr, pg, pb] = self.rgb(x, y);
            pr.abs_diff(r) <= 2 && pg.abs_diff(g) <= 2 && pb.abs_diff(b) <= 2
        };
        let side_top = |x: u32, y: u32| {
            let columns = x.saturating_sub(2)..=(x + 2).min(self.width - 1);
            let length = |x: u32| (0..=y).rev().take_while(|y| is(x, *y)).count() as u32;
            y + 1 - columns.map(length).max().unwrap_or(0)
        };
        for y in MIN..self.height {
            let mut x = 0;
            while x < self.width {
                // Any run of MIN pixels covers a multiple of MIN.
                if !is(x, y) {
                    x = (x / MIN + 1) * MIN;
                    continue;
                }
                let start = (0..x).rev().take_while(|x| is(*x, y)).last().unwrap_or(x);
                let end = (x..self.width)
                    .take_while(|x| is(*x, y))
                    .last()
                    .unwrap_or(x);
                x = (end / MIN + 1) * MIN;
                if end - start < MIN {
                    continue;
                }
                let (left, right) = (side_top(start, y), side_top(end, y));
                let sides = left.max(right);
                if y + 1 < sides + MIN / 2 || left.abs_diff(right) > SLACK {
                    continue;
                }
                let long = |row: u32| {
                    let drawn = (start..=end).filter(|x| is(*x, row)).count() as u32;
                    drawn > (end - start) / 10 * 6
                };
                let edge = (sides.saturating_sub(TITLE)..=sides)
                    .rev()
                    .find(|row| long(*row));
                let top = edge.and_then(|row| (0..=row).rev().take_while(|row| long(*row)).last());
                if let Some(top) = top.filter(|top| y - top >= MIN) {
                    return Some(Rect {
                        x: start,
                        y: top,
                        w: end - start + 1,
                        h: y - top + 1,
                    });
                }
            }
        }
        None
    }

    fn shrink(&self, crop: Rect) -> Preview {
        let fit = |w: u32, h: u32| {
            let by_width = (KEEP.0, (h * KEEP.0 / w.max(1)).max(1));
            if w <= KEEP.0 && h <= KEEP.1 {
                (w, h)
            } else if by_width.1 <= KEEP.1 {
                by_width
            } else {
                ((w * KEEP.1 / h.max(1)).max(1), KEEP.1)
            }
        };
        let (width, height) = fit(crop.w, crop.h);
        let mut rgb = Vec::with_capacity((width * height * 3) as usize);
        for y in 0..height {
            let (y0, y1) = (crop.h * y / height, (crop.h * (y + 1) / height).max(1));
            for x in 0..width {
                let (x0, x1) = (crop.w * x / width, (crop.w * (x + 1) / width).max(1));
                let mut sum = [0_u32; 3];
                let mut count = 0;
                for sy in (y0..y1).step_by(((y1 - y0) / 3).max(1) as usize) {
                    for sx in (x0..x1).step_by(((x1 - x0) / 3).max(1) as usize) {
                        let pixel = self.rgb(crop.x + sx, crop.y + sy);
                        for (slot, value) in sum.iter_mut().zip(pixel) {
                            *slot += u32::from(value);
                        }
                        count += 1;
                    }
                }
                rgb.extend(sum.map(|value| (value / count.max(1)) as u8));
            }
        }
        Preview { width, height, rgb }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
struct Rect {
    x: u32,
    y: u32,
    w: u32,
    h: u32,
}

impl RicePlate {
    /// The active window changed or grew: take its picture once it has settled.
    pub(crate) fn window_settles(&mut self) {
        if self.previews.manager.is_some() {
            self.previews.due = Some(Instant::now() + SETTLE);
        }
    }

    /// The pointer reached the taskbar: the next click may hide this window.
    pub(crate) fn window_may_leave(&mut self, qh: &QueueHandle<Self>) {
        self.take_window_picture(SWITCH_AGE, qh);
    }

    /// Open the switcher, at most [`SWITCH_WAIT`] later, so that the current
    /// window has a fresh picture. `false`: nothing to wait for.
    pub(crate) fn switch_after_picture(
        &mut self,
        held: bool,
        back: bool,
        qh: &QueueHandle<Self>,
    ) -> bool {
        if self.previews.pending.take().is_some() || !self.take_window_picture(SWITCH_AGE, qh) {
            return false;
        }
        self.previews.pending = Some(PendingSwitch {
            until: Instant::now() + SWITCH_WAIT,
            held,
            back,
        });
        true
    }

    pub(crate) fn tick_window_previews(&mut self, qh: &QueueHandle<Self>) {
        let now = Instant::now();
        if self.previews.due.is_some_and(|at| now >= at) {
            self.previews.due = None;
            self.take_window_picture(IDLE_AGE, qh);
        }
        if (self.previews.pending.as_ref()).is_some_and(|pending| now >= pending.until) {
            self.open_pending_switch(qh);
        }
        if (self.previews.shot.as_ref()).is_some_and(|shot| now >= shot.started + FRAME_LIMIT) {
            self.previews.drop_shot();
        }
    }

    fn open_pending_switch(&mut self, qh: &QueueHandle<Self>) {
        let Some(pending) = self.previews.pending.take() else {
            return;
        };
        if pending.held {
            self.show_app_switcher_held(qh, pending.back);
        } else {
            self.show_app_switcher(qh);
        }
    }

    /// Something of the shell lies over the windows.
    fn shell_covers_windows(&self) -> bool {
        self.menu_state.visible
            || self.calendar_state.visible
            || self.tray_popup_open()
            || self.task_menu.is_some()
            || self.tooltip.is_some()
            || self.app_switcher.is_some()
            || self.mission_control.is_some()
            || self.spotlight.is_some()
            || self.notif_drawer.is_some()
            || self.luna_dialog.is_some()
    }

    /// `true` while a new picture is on its way.
    fn take_window_picture(&mut self, max_age: Duration, qh: &QueueHandle<Self>) -> bool {
        let Some(manager) = self.previews.manager.clone() else {
            return false;
        };
        if self.shell_covers_windows() {
            return false;
        }
        let Some(task) = self
            .tasks
            .iter()
            .find(|task| task.active && task.ready && !task.minimized)
        else {
            return false;
        };
        let window = task.handle.clone();
        if let Some(shot) = &self.previews.shot {
            if shot.window == window {
                return true;
            }
            self.previews.drop_shot();
        }
        if self
            .previews
            .kept
            .iter()
            .any(|kept| kept.window == window && kept.taken.elapsed() < max_age)
        {
            return false;
        }
        let Some(output) = task.output.clone().or_else(|| self.primary_output.clone()) else {
            return false;
        };
        // A turned output is copied unturned; better an icon than a tilted window.
        let upright = self
            .outputs
            .info(&output)
            .is_some_and(|info| info.transform == wl_output::Transform::Normal);
        let Some((_, of)) = self.logical_output_size(&output).filter(|_| upright) else {
            return false;
        };
        let place = if task.fullscreen {
            Place::Full
        } else if task.maximized {
            Place::Maximized {
                panel: self.height,
                of,
                top: self.recipe.top,
            }
        } else {
            let prefs = crate::win10_taskbar::Win10Prefs::load_default();
            let (dark, _, accent_title) = prefs.frame_colours();
            Place::Framed(if accent_title || !dark {
                prefs.accent_argb()
            } else {
                // Same value as `ten_chrome.themerc`.
                0x3a_3a3a
            })
        };
        self.previews.shot = Some(Shot {
            frame: manager.capture_output(0, &output, qh, ()),
            window,
            place,
            started: Instant::now(),
            inverted: false,
            picture: None,
        });
        true
    }

    fn window_picture_done(&mut self, ready: bool, qh: &QueueHandle<Self>) {
        if let Some(mut shot) = self.previews.shot.take() {
            shot.frame.destroy();
            // The picture belongs to a window only while that one is on top.
            let on_top = self.tasks.iter().any(|task| {
                task.handle == shot.window
                    && task.active
                    && !task.minimized
                    && task.maximized == matches!(shot.place, Place::Maximized { .. })
                    || task.handle == shot.window && task.fullscreen
            });
            let preview = (shot.picture.as_mut())
                .filter(|_| ready && on_top)
                .and_then(|picture| {
                    let raw = Raw {
                        width: picture.width,
                        height: picture.height,
                        stride: picture.stride,
                        red_first: picture.red_first,
                        inverted: shot.inverted,
                        data: picture.pool.canvas(&picture.buffer)?,
                    };
                    raw.crop(shot.place).map(|crop| raw.shrink(crop))
                });
            if self.trace_window_events {
                eprintln!(
                    "RicePlate window picture size={:?}",
                    preview.as_ref().map(|p| (p.width, p.height))
                );
            }
            if let Some(preview) = preview {
                self.previews.keep(shot.window, preview);
            }
        }
        self.open_pending_switch(qh);
    }
}

impl Dispatch<ZwlrScreencopyManagerV1, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &ZwlrScreencopyManagerV1,
        _: zwlr_screencopy_manager_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<ZwlrScreencopyFrameV1, ()> for RicePlate {
    fn event(
        state: &mut Self,
        frame: &ZwlrScreencopyFrameV1,
        event: zwlr_screencopy_frame_v1::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        use zwlr_screencopy_frame_v1::{Event, Flags};
        let Some(shot) = (state.previews.shot.as_mut()).filter(|shot| shot.frame == *frame) else {
            return;
        };
        match event {
            Event::Buffer {
                format: WEnum::Value(format),
                width,
                height,
                stride,
            } => {
                let red_first = match format {
                    wl_shm::Format::Xrgb8888 | wl_shm::Format::Argb8888 => false,
                    wl_shm::Format::Xbgr8888 | wl_shm::Format::Abgr8888 => true,
                    _ => return state.window_picture_done(false, qh),
                };
                let sane = (1..=16_384).contains(&width)
                    && (1..=16_384).contains(&height)
                    && stride >= width * 4
                    && stride <= 16_384 * 8;
                let picture = sane
                    .then(|| SlotPool::new((stride * height) as usize, &state.shm).ok())
                    .flatten()
                    .and_then(|mut pool| {
                        let (buffer, _) = pool
                            .create_buffer(width as i32, height as i32, stride as i32, format)
                            .ok()?;
                        Some(Copied {
                            pool,
                            buffer,
                            width,
                            height,
                            stride,
                            red_first,
                        })
                    });
                match picture {
                    Some(picture) => {
                        frame.copy(picture.buffer.wl_buffer());
                        shot.picture = Some(picture);
                    }
                    None => state.window_picture_done(false, qh),
                }
            }
            Event::Flags {
                flags: WEnum::Value(flags),
            } => shot.inverted = flags.contains(Flags::YInvert),
            Event::Ready { .. } => state.window_picture_done(true, qh),
            Event::Failed => state.window_picture_done(false, qh),
            _ => {}
        }
    }
}

/// Bound only for the rice that shows window pictures.
pub(crate) fn bind(
    globals: &wayland_client::globals::GlobalList,
    recipe: &crate::recipe::PanelStyle,
    qh: &QueueHandle<RicePlate>,
) -> Previews {
    // Version 1 offers exactly one shared-memory format and needs no
    // `buffer_done`; the later versions only add GPU buffers.
    let manager = (recipe.has(Feature::Win10Taskbar) || recipe.has(Feature::MeridianDock))
        .then(|| globals.bind(qh, 1..=1, ()).ok())
        .flatten();
    if let Some(manager) = &manager {
        debug_assert!(Proxy::is_alive(manager));
    }
    Previews::new(manager)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn picture(width: u32, height: u32, colour: impl Fn(u32, u32) -> [u8; 3]) -> Vec<u8> {
        (0..height)
            .flat_map(|y| (0..width).map(move |x| (x, y)))
            .flat_map(|(x, y)| {
                let [r, g, b] = colour(x, y);
                [b, g, r, 255]
            })
            .collect()
    }

    fn raw(data: &[u8], width: u32, height: u32) -> Raw<'_> {
        Raw {
            data,
            width,
            height,
            stride: width * 4,
            red_first: false,
            inverted: false,
        }
    }

    const FRAME: [u8; 3] = [0x3a; 3];

    fn framed(x: u32, y: u32) -> [u8; 3] {
        let inside = (70..370).contains(&x) && (40..240).contains(&y);
        let edge = x == 70 || x == 369 || y == 40 || y == 239;
        match (inside, edge) {
            (true, true) => FRAME,
            (true, false) => [200, 10, 20],
            // A line of the same colour alone is no window.
            _ if y == 20 => FRAME,
            _ => [0, 0, 90],
        }
    }

    #[test]
    fn the_framed_window_is_cut_out_of_the_output() {
        let data = picture(500, 300, framed);
        let raw = raw(&data, 500, 300);
        let rect = raw.crop(Place::Framed(0x3a_3a3a)).expect("window");
        assert_eq!((rect.x, rect.y, rect.w, rect.h), (70, 40, 300, 200));
        let preview = raw.shrink(rect);
        assert_eq!((preview.width, preview.height), (300, 200));
        assert_eq!(preview.pixel(150, 100), [200, 10, 20, 255]);
        assert_eq!(raw.crop(Place::Framed(0x00_78d7)), None);
    }

    #[test]
    fn blended_title_sides_at_a_fractional_scale_do_not_hide_the_window() {
        let data = picture(500, 300, |x, y| {
            let title = (41..86).contains(&y);
            match x {
                _ if y == 40 && !(100..340).contains(&x) => [1, 2, 3],
                70 | 369 if title => [0, 18, 33],
                71 | 368 if title => [129, 188, 235],
                _ => framed(x, y),
            }
        });
        let rect = raw(&data, 500, 300).crop(Place::Framed(0x3a_3a3a));
        assert_eq!(rect.map(|r| (r.x, r.y, r.w, r.h)), Some((70, 40, 300, 200)));
    }

    #[test]
    fn a_covered_or_cut_off_window_gives_no_picture() {
        let data = picture(500, 300, |x, y| {
            if (300..500).contains(&x) && (100..160).contains(&y) {
                [255; 3]
            } else {
                framed(x, y)
            }
        });
        assert_eq!(raw(&data, 500, 300).crop(Place::Framed(0x3a_3a3a)), None);
    }

    #[test]
    fn a_maximized_window_ends_at_the_taskbar() {
        let data = picture(200, 150, |_, y| if y >= 135 { [0; 3] } else { [9; 3] });
        let raw = raw(&data, 200, 150);
        let place = |top| Place::Maximized {
            panel: 10,
            of: 100,
            top,
        };
        let rect = raw.crop(place(false)).expect("rest");
        assert_eq!((rect.y, rect.h), (0, 135));
        let rect = raw.crop(place(true)).expect("rest");
        assert_eq!((rect.y, rect.h), (15, 135));
    }

    #[test]
    fn byte_order_and_direction_follow_the_compositor() {
        let data = [10, 20, 30, 255, 40, 50, 60, 255];
        let mut raw = raw(&data, 1, 2);
        assert_eq!(raw.rgb(0, 0), [30, 20, 10]);
        raw.red_first = true;
        raw.inverted = true;
        assert_eq!(raw.rgb(0, 0), [40, 50, 60]);
    }

    #[test]
    fn large_windows_shrink_and_keep_their_shape() {
        let data = picture(1600, 900, |_, _| [7, 8, 9]);
        let raw = raw(&data, 1600, 900);
        let preview = raw.shrink(raw.crop(Place::Full).expect("all"));
        assert_eq!((preview.width, preview.height), (400, 225));
        assert_eq!(preview.pixel(399, 224), [7, 8, 9, 255]);
        assert_eq!(preview.pixel(399, 225), [0; 4]);
    }
}
