//! Windows 10 notification area: tray glyphs, volume flyout and calendar look.
//!
//! The values and actions are the shared status cards' (`luna_popups`); only
//! the geometry of the volume flyout and the painting live here.

use crate::{
    calendar::{self, CalendarState},
    luna_popups::{self, Hit, Rect, View, ID_SLIDER, SINK_SLOTS, VOLUME_LEADING_ROWS},
    meridian_cards::{self, Pen},
    meridian_glyphs::{self as glyphs, Layers, Shape},
    meridian_menubar,
    power::PowerStatus,
    raster,
    recipe::{PanelStyle, Widget},
    system_status::{Audio, BluetoothRadio, SystemStatus},
    text_render::{draw_rice_text, rice_text_width},
    tray,
    ui_language::{self, t},
    win10_taskbar::Win10Prefs,
};
use chrono::{Datelike, NaiveDate};

/// Action Center button; its last 6 px belong to the Show desktop strip.
pub const ACTION_CENTER_WIDTH: u32 = 46;

/// Windows 10 vertical top-left volume/brightness OSD dimensions.
pub const WIN10_OSD_WIDTH: u32 = 64;
pub const WIN10_OSD_HEIGHT: u32 = 156;

/// Opacity of the unlit part of a glyph.
const DIM: f32 = 0.35;

/// Flat monochrome upward chevron (`^`) for the Windows 10 tray overflow button.
pub fn paint_overflow_chevron(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    x: u32,
    slot: u32,
    dark: bool,
    hovered: bool,
    pressed: bool,
) {
    let (ink, hover_bg, press_bg) = if dark {
        (0xffff_ffff, 0xff24_2424, 0xff32_3232)
    } else {
        (0xff11_1111, 0xffe2_e2e2, 0xffd0_d0d0)
    };
    if pressed {
        raster::fill_rect(canvas, width, height, x, 1, slot, height.saturating_sub(1), press_bg);
    } else if hovered {
        raster::fill_rect(canvas, width, height, x, 1, slot, height.saturating_sub(1), hover_bg);
    }
    let cx = x as f32 + slot as f32 / 2.0;
    let cy = height as f32 / 2.0;
    let chevron = [
        Shape::Seg {
            a: (cx - 4.5, cy + 2.0),
            b: (cx, cy - 2.5),
            w: 1.4,
        },
        Shape::Seg {
            a: (cx, cy - 2.5),
            b: (cx + 4.5, cy + 2.0),
            w: 1.4,
        },
    ];
    glyphs::paint(canvas, width, height, &chevron, ink, 1.0);
}

/// Put the Action Center button at the very end of the taskbar; idempotent.
pub fn insert_action_center(recipe: &mut PanelStyle) {
    fn insert(sections: &mut [Vec<Widget>; 3]) {
        if !sections
            .iter()
            .flatten()
            .any(|widget| *widget == Widget::Notifications)
        {
            sections[2].push(Widget::Notifications);
        }
    }
    insert(&mut recipe.sections);
    if let Some((_, sections)) = recipe.compact.as_mut() {
        insert(sections);
    }
}

/// Speech bubble of the Action Center.
fn bubble(cx: f32, cy: f32) -> Vec<Shape> {
    let line = |a, b| Shape::Seg { a, b, w: 1.2 };
    let (left, right, top, bottom) = (cx - 7.0, cx + 7.0, cy - 6.0, cy + 4.0);
    vec![
        line((left, top), (right, top)),
        line((left, top), (left, bottom)),
        line((right, top), (right, bottom)),
        line((left, bottom), (cx + 0.5, bottom)),
        line((cx + 4.0, bottom), (right, bottom)),
        line((cx + 0.5, bottom), (cx + 4.0, bottom + 3.5)),
        line((cx + 4.0, bottom + 3.5), (cx + 4.0, bottom)),
    ]
}

pub(crate) fn battery(cx: f32, cy: f32, power: &PowerStatus) -> Layers {
    // While charging, the lightning bolt sits left of the body with a clear gap, so the
    // whole glyph moves right to stay centred and never touches the outline.
    let charging = matches!(power, PowerStatus::Battery { charging: true, .. });
    let cx = if charging { cx + 3.0 } else { cx };
    let (x, _y) = (cx - 9.0, cy - 4.5);
    let mut layers = Layers {
        ink: vec![
            Shape::RRectLine {
                c: (x + 8.0, cy),
                half: (8.0, 4.5),
                r: 0.0,
                w: 1.1,
            },
            Shape::RRect {
                c: (x + 17.2, cy),
                half: (0.9, 2.0),
                r: 0.0,
            },
        ],
        dim: Vec::new(),
    };
    match power {
        PowerStatus::Battery { percent, charging } => {
            let half = 6.2 * f32::from((*percent).min(100)) / 100.0;
            if half > 0.2 {
                layers.ink.push(Shape::RRect {
                    c: (x + 1.8 + half, cy),
                    half: (half, 2.7),
                    r: 0.0,
                });
            }
            if *charging {
                // Crisp lightning bolt to the left of the battery with a clear gap.
                let bx = x - 4.4;
                layers.ink.push(Shape::Poly(vec![
                    (bx + 1.4, cy - 5.2),
                    (bx - 2.2, cy + 0.4),
                    (bx + 0.1, cy + 0.4),
                    (bx - 1.2, cy + 5.2),
                    (bx + 2.4, cy - 0.6),
                    (bx + 0.1, cy - 0.6),
                ]));
            }
        }
        PowerStatus::NotPresent | PowerStatus::Unknown => {
            layers.dim = std::mem::take(&mut layers.ink);
            layers.ink.push(Shape::Seg {
                a: (cx - 6.0, cy - 6.0),
                b: (cx + 6.0, cy + 6.0),
                w: 1.5,
            });
        }
    }
    layers
}

/// Glyph of a status widget from its real state; `None` draws nothing.
fn status_layers(
    widget: Widget,
    (cx, cy): (f32, f32),
    status: &SystemStatus,
    power: &PowerStatus,
) -> Option<Layers> {
    Some(match widget {
        Widget::Network => {
            let quality = glyphs::current_wifi_quality();
            glyphs::wifi_layers(cx, cy, meridian_menubar::wifi_glyph_state(status, quality))
        }
        Widget::Audio => {
            let (level, muted, available) = match status.audio {
                Audio::Volume(level) => (level, false, true),
                Audio::Muted => (0, true, true),
                Audio::Unavailable => (0, false, false),
            };
            glyphs::audio_layers(cx, cy, level, muted, available)
        }
        Widget::Battery => battery(cx, cy, power),
        Widget::Bluetooth if status.bluetooth == BluetoothRadio::Unavailable => return None,
        Widget::Bluetooth => {
            glyphs::bluetooth_layers(cx, cy, status.bluetooth == BluetoothRadio::Enabled)
        }
        Widget::Notifications => Layers {
            ink: bubble(cx, cy),
            dim: Vec::new(),
        },
        _ => return None,
    })
}

/// One status button: hover field, then the glyph in the taskbar's ink.
pub fn paint_status(
    canvas: &mut [u8],
    (width, height): (u32, u32),
    (x, slot): (u32, u32),
    widget: Widget,
    (status, power): (&SystemStatus, &PowerStatus),
    hovered: bool,
) {
    let (ink, hover) = if Win10Prefs::load_default().dark_mode {
        (0xffff_ffff, 0xff24_2424)
    } else {
        (0xff11_1111, 0xffe2_e2e2)
    };
    let visible = if widget == Widget::Notifications {
        slot.saturating_sub(crate::win10_taskbar::SHOW_DESKTOP_SLIVER_WIDTH)
    } else {
        slot
    };
    let centre = (x as f32 + visible as f32 / 2.0, height as f32 / 2.0);
    let Some(layers) = status_layers(widget, centre, status, power) else {
        return;
    };
    if hovered {
        raster::fill_rect(canvas, width, height, x, 1, visible, height - 1, hover);
    }
    glyphs::paint(canvas, width, height, &layers.dim, ink, DIM);
    glyphs::paint(canvas, width, height, &layers.ink, ink, 1.0);
}

// ---- volume flyout ----------------------------------------------------------

const W: i32 = tray::POPUP_WIDTH as i32;
const H: i32 = tray::POPUP_HEIGHT as i32;
const SINK_ROW: i32 = 24;
const TRACK: (i32, i32) = (56, 232);

struct Volume {
    card: Rect,
    mute: Rect,
    slider: Rect,
    link: Rect,
    sinks_top: i32,
}

fn sinks(rows: usize) -> usize {
    rows.saturating_sub(VOLUME_LEADING_ROWS + 2).min(SINK_SLOTS)
}

fn volume(rows: usize) -> Volume {
    let h = 122 + SINK_ROW * sinks(rows) as i32;
    let y = H - h;
    let rect = |x, y, w, h| Rect { x, y, w, h };
    Volume {
        card: rect(0, y, W, h),
        mute: rect(8, y + 36, 40, 40),
        slider: rect(TRACK.0 - 6, y + 36, TRACK.1 - TRACK.0 + 12, 40),
        sinks_top: y + 84,
        link: rect(1, H - 33, W - 2, 32),
    }
}

impl Volume {
    fn sink(&self, index: usize) -> Rect {
        Rect {
            x: 1,
            y: self.sinks_top + index as i32 * SINK_ROW,
            w: W - 2,
            h: SINK_ROW,
        }
    }
}

/// Pointer x to a 0..=100 level.
pub fn volume_value(x: f64) -> u16 {
    if !x.is_finite() {
        return 0;
    }
    let fraction = (x - f64::from(TRACK.0)) / f64::from(TRACK.1 - TRACK.0);
    (fraction.clamp(0.0, 1.0) * 100.0).round() as u16
}

/// `rows` is the number of rows `luna_popups::volume_rows` built.
pub fn volume_hit(rows: usize, x: f64, y: f64) -> Hit {
    let layout = volume(rows);
    let count = sinks(rows);
    if !x.is_finite() || !y.is_finite() || !layout.card.contains(x, y) {
        Hit::Outside
    } else if layout.slider.contains(x, y) {
        Hit::Slider(volume_value(x))
    } else if layout.mute.contains(x, y) {
        Hit::Row(VOLUME_LEADING_ROWS + count)
    } else if layout.link.contains(x, y) {
        Hit::Row(VOLUME_LEADING_ROWS + count + 1)
    } else if let Some(index) = (0..count).find(|&index| layout.sink(index).contains(x, y)) {
        Hit::Row(VOLUME_LEADING_ROWS + index)
    } else {
        Hit::Inside
    }
}

pub fn paint_volume(canvas: &mut [u8], style: &PanelStyle, view: &View) {
    canvas.fill(0);
    let mut pen = Pen::new(canvas, style);
    let colors = pen.colors;
    let layout = volume(view.rows.len());
    let (card, count) = (layout.card, sinks(view.rows.len()));
    let mute_row = VOLUME_LEADING_ROWS + count;
    pen.card_frame(card);

    let devices = luna_popups::visible_sinks(view.state);
    let heading = luna_popups::sink_status_text(view.state)
        .or_else(|| {
            let device = devices.iter().find(|sink| sink.default)?;
            Some(device.label.clone())
        })
        .unwrap_or_else(|| t("Output device").to_owned());
    let heading = pen.fit(&heading, (W - 32) as u32);
    pen.text(16, card.y + 14, &heading, colors.ink);

    if view.selected == mute_row {
        pen.rect(
            layout.mute.x,
            layout.mute.y,
            layout.mute.w,
            layout.mute.h,
            colors.pill_bg,
        );
    }
    let middle = layout.mute.y + layout.mute.h / 2;
    pen.glyph(&glyphs::audio_layers(
        (layout.mute.x + layout.mute.w / 2) as f32,
        middle as f32,
        view.volume.unwrap_or(0),
        view.muted,
        view.volume.is_some(),
    ));
    if let Some(level) = view.volume {
        let thumb = TRACK.0 + i32::from(level.min(100)) * (TRACK.1 - TRACK.0) / 100;
        let fill = if view.muted {
            colors.muted
        } else {
            colors.accent
        };
        pen.rect(
            TRACK.0,
            middle - 1,
            TRACK.1 - TRACK.0,
            2,
            colors.slider_rest,
        );
        pen.rect(TRACK.0, middle - 1, thumb - TRACK.0, 2, fill);
        let focused = view
            .rows
            .get(view.selected)
            .is_some_and(|r| r.id == ID_SLIDER);
        let handle = if focused { colors.ink } else { fill };
        pen.rounded(
            Rect {
                x: thumb - 4,
                y: middle - 12,
                w: 8,
                h: 24,
            },
            4,
            handle,
        );
        pen.text_right(W - 16, middle - 7, &level.to_string(), colors.ink);
    } else {
        pen.text(TRACK.0, middle - 7, t("unavailable"), colors.muted);
    }

    pen.rect(1, card.y + 79, W - 2, 1, colors.divider);
    for (index, sink) in devices.iter().take(count).enumerate() {
        let row = layout.sink(index);
        if view.selected == VOLUME_LEADING_ROWS + index {
            pen.rect(row.x, row.y, row.w, row.h, colors.pill_bg);
        }
        if sink.default {
            pen.rect(row.x, row.y + 4, 3, row.h - 8, colors.accent);
        }
        let label = pen.fit(&sink.label, (W - 32) as u32);
        let ink = if view
            .rows
            .get(VOLUME_LEADING_ROWS + index)
            .is_some_and(|r| r.enabled)
        {
            colors.ink
        } else {
            colors.muted
        };
        pen.text(16, row.y + 5, &label, ink);
    }
    let link = layout.link;
    pen.rect(1, link.y - 1, W - 2, 1, colors.divider);
    if view.selected == mute_row + 1 {
        pen.rect(link.x, link.y, link.w, link.h, colors.pill_bg);
    }
    pen.text(16, link.y + 9, t("Sound settings"), colors.accent_text);
}

// ---- calendar ---------------------------------------------------------------

/// Same grid as every other calendar; only Previous/Next sit in the month row.
pub fn paint_calendar(canvas: &mut [u8], style: &PanelStyle, state: &CalendarState, clock: &str) {
    let (w, h) = (calendar::WIDTH, calendar::HEIGHT);
    let colors = meridian_cards::palette(style);
    let language = ui_language::session();
    raster::fill_rect(canvas, w, h, 0, 0, w, h, colors.border);
    raster::fill_rect(canvas, w, h, 1, 1, w - 2, h - 2, colors.surface);

    // Crisp vector clock at the top of the Windows 10 calendar flyout.
    crate::text_render::draw_rice_text_sized(canvas, w, h, 16, 10, 34.0, clock, colors.ink, style);
    let today: NaiveDate = state.today;
    raster::fill_rect(canvas, w, h, 1, 66, w - 2, 1, colors.divider);
    let mut text = |x: u32, y: u32, text: &str, color: u32| {
        draw_rice_text(canvas, w, h, x, y, text, color, style);
    };
    text(16, 48, &language.long_date(today), colors.accent_text);
    text(16, 72, &language.month_year(state.month, false), colors.ink);
    for (column, head) in language.weekday_heads().iter().enumerate() {
        let x = calendar::GRID_X + column as u32 * calendar::CELL_WIDTH;
        let indent = calendar::CELL_WIDTH.saturating_sub(rice_text_width(head, style)) / 2;
        text(x + indent, 90, head, colors.ink);
    }
    for (index, (day, in_month)) in state.cells().into_iter().enumerate() {
        let x = calendar::GRID_X + (index as u32 % 7) * calendar::CELL_WIDTH;
        let y = calendar::GRID_Y + (index as u32 / 7) * calendar::CELL_HEIGHT;
        let is_today = day == today;
        let (cw, ch) = (calendar::CELL_WIDTH - 2, calendar::CELL_HEIGHT - 2);
        if is_today {
            raster::fill_rect(canvas, w, h, x + 1, y + 1, cw, ch, colors.accent);
        }
        if day == state.selected {
            let ring = if is_today {
                colors.surface
            } else {
                colors.accent
            };
            let inset = if is_today { 3 } else { 1 };
            let (rx, ry, rw, rh) = (x + inset, y + inset, cw + 2 - 2 * inset, ch + 2 - 2 * inset);
            for (ex, ey, ew, eh) in [
                (rx, ry, rw, 2),
                (rx, ry + rh - 2, rw, 2),
                (rx, ry, 2, rh),
                (rx + rw - 2, ry, 2, rh),
            ] {
                raster::fill_rect(canvas, w, h, ex, ey, ew, eh, ring);
            }
        }
        let label = day.day().to_string();
        let ink = if is_today {
            colors.on_accent
        } else if in_month {
            colors.ink
        } else {
            colors.muted
        };
        let lx = x + calendar::CELL_WIDTH.saturating_sub(rice_text_width(&label, style)) / 2;
        draw_rice_text(
            canvas,
            w,
            h,
            lx,
            y + (calendar::CELL_HEIGHT - 14) / 2,
            &label,
            ink,
            style,
        );
    }
    raster::fill_rect(canvas, w, h, 1, 314, w - 2, 1, colors.divider);
    draw_rice_text(canvas, w, h, 16, 328, t("Today"), colors.accent_text, style);
    for (cx, tip) in [(265.0_f32, 1.0_f32), (309.0, -1.0)] {
        let cy = 76.0;
        let chevron = [
            Shape::Seg {
                a: (cx - 5.0, cy + 2.5 * tip),
                b: (cx, cy - 2.5 * tip),
                w: 1.4,
            },
            Shape::Seg {
                a: (cx, cy - 2.5 * tip),
                b: (cx + 5.0, cy + 2.5 * tip),
                w: 1.4,
            },
        ];
        glyphs::paint(canvas, w, h, &chevron, colors.ink, 1.0);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::system_status::{Network, WifiRadio};

    #[test]
    fn volume_hits_follow_the_row_order_of_the_shared_card() {
        // Slider, two devices, Mute, link.
        let rows = 5;
        let layout = volume(rows);
        let centre = |r: Rect| (f64::from(r.x + r.w / 2), f64::from(r.y + r.h / 2));
        let at = |r: Rect| {
            let (x, y) = centre(r);
            volume_hit(rows, x, y)
        };
        assert_eq!(at(layout.sink(0)), Hit::Row(1));
        assert_eq!(at(layout.sink(1)), Hit::Row(2));
        assert_eq!(at(layout.mute), Hit::Row(3));
        assert_eq!(at(layout.link), Hit::Row(4));
        assert!(matches!(at(layout.slider), Hit::Slider(49..=51)));
        assert_eq!(
            volume_hit(rows, 10.0, f64::from(layout.card.y - 1)),
            Hit::Outside
        );
        assert_eq!(volume_hit(rows, f64::NAN, 1.0), Hit::Outside);
    }

    #[test]
    fn volume_layout_fits_and_never_overlaps() {
        for rows in 3..=3 + SINK_SLOTS + 2 {
            let layout = volume(rows);
            assert!(layout.card.y >= 0, "{rows} rows do not fit");
            let last = sinks(rows);
            let end = layout.sinks_top + last as i32 * SINK_ROW;
            assert!(end < layout.link.y);
            assert!(layout.mute.x + layout.mute.w <= layout.slider.x + 2);
        }
    }

    #[test]
    fn volume_value_is_clamped_to_the_track() {
        assert_eq!(volume_value(-50.0), 0);
        assert_eq!(volume_value(f64::from(TRACK.0)), 0);
        assert_eq!(volume_value(f64::from(TRACK.1)), 100);
        assert_eq!(volume_value(4000.0), 100);
        assert_eq!(volume_value(f64::NAN), 0);
    }

    #[test]
    fn a_missing_bluetooth_adapter_draws_nothing() {
        let status = SystemStatus {
            network: Network::Offline,
            audio: Audio::Unavailable,
            wifi: WifiRadio::Unavailable,
            bluetooth: BluetoothRadio::Unavailable,
            muted_level: None,
        };
        let layers = |widget| status_layers(widget, (14.0, 20.0), &status, &PowerStatus::Unknown);
        assert!(layers(Widget::Bluetooth).is_none());
        for widget in [
            Widget::Network,
            Widget::Audio,
            Widget::Battery,
            Widget::Notifications,
        ] {
            assert!(!layers(widget).unwrap().ink.is_empty(), "{widget:?}");
        }
    }

    #[test]
    fn charging_battery_bolt_stays_clear_of_body_and_fill_stays_inside() {
        let base_cx = 14.0_f32;
        let x = base_cx + 3.0 - 9.0;
        for percent in [0, 50, 100] {
            let layers = battery(
                base_cx,
                20.0,
                &PowerStatus::Battery {
                    percent,
                    charging: true,
                },
            );
            let mut saw_bolt = false;
            for shape in &layers.ink {
                match shape {
                    Shape::Poly(verts) => {
                        saw_bolt = true;
                        for &(vx, _vy) in verts {
                            assert!(
                                vx <= x - 1.5,
                                "bolt vertex {vx} too close to battery left edge {x}"
                            );
                        }
                    }
                    Shape::RRect { c, half, .. } if half.1 > 2.1 => {
                        let left = c.0 - half.0;
                        let right = c.0 + half.0;
                        assert!(
                            left >= x + 1.5 && right <= x + 14.5,
                            "fill [{left}, {right}] escaped battery body [{}, {}]",
                            x + 1.5,
                            x + 14.5
                        );
                    }
                    _ => {}
                }
            }
            assert!(saw_bolt, "missing lightning bolt for percent={percent}");
        }
    }
}
