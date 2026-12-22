//! Deterministic icon placement in the logical dimensions of one Wayland output.
//! No file access, timers or per-frame work: recompute only on output changes.

use crate::recipe::{DesktopComposition, DesktopIcon, WindowRegion, ICON_HEIGHT, ICON_WIDTH};

const GAP: u32 = 8;

// Independent filesystem model, watch lifecycle and file-icon state. The
// compositor/seat glue is intentionally owned by the integration lane.
pub mod actions;
pub mod file_state;
pub mod inventory;
pub mod watcher;

pub const MAX_SAVED_POSITION: u32 = 16_384;

/// Cycle a keyboard selection through visible icon surfaces only. A hidden
/// icon must never receive Enter or keyboard-movement actions.
pub fn navigate(visible: &[bool], current: usize, delta: isize) -> Option<usize> {
    if visible.is_empty() || !visible.iter().any(|&item| item) {
        return None;
    }
    let mut next = current % visible.len();
    for _ in 0..visible.len() {
        next = (next as isize + delta).rem_euclid(visible.len() as isize) as usize;
        if visible[next] {
            return Some(next);
        }
    }
    None
}

/// Wayland pointer coordinates are surface-relative, including during a grab.
/// Use the current surface placement to prevent jumps as its margin moves.
pub fn dragged_to(current: (u32, u32), anchor: (f64, f64), pointer: (f64, f64)) -> (u32, u32) {
    let delta = (pointer.0 - anchor.0, pointer.1 - anchor.1);
    let next = (
        f64::from(current.0) + delta.0,
        f64::from(current.1) + delta.1,
    );
    // Treat the whole pointer motion atomically: one malformed axis must
    // not partially move an icon or turn a cancelled gesture into a jump.
    if ![
        anchor.0, anchor.1, pointer.0, pointer.1, delta.0, delta.1, next.0, next.1,
    ]
    .iter()
    .all(|v| v.is_finite())
    {
        return current;
    }
    (
        next.0.round().clamp(0.0, f64::from(MAX_SAVED_POSITION)) as u32,
        next.1.round().clamp(0.0, f64::from(MAX_SAVED_POSITION)) as u32,
    )
}

/// Right-aligned desktops (Meridian) store an icon's x as its margin from the
/// output's right edge, so moving the pointer right must *decrease* x.
pub fn dragged_to_mirrored(
    current: (u32, u32),
    anchor: (f64, f64),
    pointer: (f64, f64),
) -> (u32, u32) {
    dragged_to(current, (-anchor.0, anchor.1), (-pointer.0, pointer.1))
}

/// `cross_output_drop` for right-aligned desktops: positions are margins from
/// the right edge of the source / target output.
pub fn cross_output_drop_mirrored(
    source_origin: (i32, i32),
    source_width: u32,
    current: (u32, u32),
    pointer: (f64, f64),
    anchor: (f64, f64),
    target_origin: (i32, i32),
    target_size: (u32, u32),
) -> Option<(u32, u32)> {
    let left = source_width
        .saturating_sub(current.0)
        .saturating_sub(ICON_WIDTH);
    let (target_left, y) = cross_output_drop(
        source_origin,
        (left, current.1),
        pointer,
        anchor,
        target_origin,
        target_size,
    )?;
    let right = target_size
        .0
        .saturating_sub(target_left)
        .saturating_sub(ICON_WIDTH);
    Some((right.min(MAX_SAVED_POSITION), y))
}

/// Resolve a drop on a different logical output from the grabbed icon surface.
/// The implicit Wayland pointer grab continues delivering surface-relative
/// motion even after the cursor crosses the source output boundary.
pub fn cross_output_drop(
    source_origin: (i32, i32),
    current: (u32, u32),
    pointer: (f64, f64),
    anchor: (f64, f64),
    target_origin: (i32, i32),
    target_size: (u32, u32),
) -> Option<(u32, u32)> {
    if ![pointer.0, pointer.1, anchor.0, anchor.1]
        .iter()
        .all(|v| v.is_finite())
        || target_size.0 < ICON_WIDTH
        || target_size.1 < ICON_HEIGHT
    {
        return None;
    }
    let global = (
        f64::from(source_origin.0) + f64::from(current.0) + pointer.0,
        f64::from(source_origin.1) + f64::from(current.1) + pointer.1,
    );
    let local = (
        global.0 - f64::from(target_origin.0),
        global.1 - f64::from(target_origin.1),
    );
    if !(0.0..f64::from(target_size.0)).contains(&local.0)
        || !(0.0..f64::from(target_size.1)).contains(&local.1)
    {
        return None;
    }
    Some((
        (local.0 - anchor.0)
            .round()
            .clamp(0.0, f64::from(MAX_SAVED_POSITION)) as u32,
        (local.1 - anchor.1)
            .round()
            .clamp(0.0, f64::from(MAX_SAVED_POSITION)) as u32,
    ))
}

#[cfg(test)]
fn overlaps(x: u32, y: u32, other_x: u32, other_y: u32) -> bool {
    x.abs_diff(other_x) < ICON_WIDTH && y.abs_diff(other_y) < ICON_HEIGHT
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Rect {
    x: u32,
    y: u32,
    w: u32,
    h: u32,
}

impl Rect {
    fn intersects(self, other: Rect) -> bool {
        self.x < other.x + other.w
            && other.x < self.x + self.w
            && self.y < other.y + other.h
            && other.y < self.y + self.h
    }
}

fn reserved_region(region: WindowRegion, width: u32, height: u32) -> Rect {
    Rect {
        x: width * region.x / 100,
        y: height * region.y / 100,
        w: width * region.width / 100,
        h: height * region.height / 100,
    }
}

fn place_rects(
    requested: &[(u32, u32)],
    item_w: u32,
    item_h: u32,
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
    reserved: &[Rect],
) -> Vec<Option<(u32, u32)>> {
    let upper = if panel_top {
        panel_height.saturating_add(GAP)
    } else {
        GAP
    };
    let lower = if panel_top {
        GAP
    } else {
        panel_height.saturating_add(GAP)
    };
    let Some(max_y) = height.checked_sub(lower.saturating_add(item_h)) else {
        return vec![None; requested.len()];
    };
    let Some(max_x) = width.checked_sub(item_w) else {
        return vec![None; requested.len()];
    };
    if max_y < upper {
        return vec![None; requested.len()];
    }
    let mut placed = Vec::new();
    let mut result = Vec::with_capacity(requested.len());
    for &(x, y) in requested {
        let desired = (x.min(max_x), y.clamp(upper, max_y));
        let free = |(x, y): (u32, u32)| {
            let candidate = Rect {
                x,
                y,
                w: item_w,
                h: item_h,
            };
            reserved
                .iter()
                .chain(placed.iter())
                .all(|other| !candidate.intersects(*other))
        };
        let selected = if free(desired) {
            Some(desired)
        } else {
            // Search the full supported logical coordinate range, not just
            // the first N columns. On wide displays a reserved window region
            // can occupy that prefix, hiding icons despite free space on the
            // right. Cap compositor-reported dimensions to the same bounded
            // coordinate range as saved positions; malformed giant modes
            // must not cause millions of geometry checks or UI stalls.
            let step_x = item_w.saturating_add(GAP).max(1);
            let step_y = item_h.saturating_add(GAP).max(1);
            let search_max_x = max_x.min(MAX_SAVED_POSITION);
            let search_max_y = max_y.min(upper.saturating_add(MAX_SAVED_POSITION));
            let cols = search_max_x / step_x;
            let rows = (search_max_y - upper) / step_y;
            let mut best: Option<((u32, u32, u32), (u32, u32))> = None;
            for row in 0..=rows.saturating_add(1) {
                let y = if row > rows {
                    search_max_y
                } else {
                    upper + row * step_y
                };
                for col in 0..=cols.saturating_add(1) {
                    let x = if col > cols {
                        search_max_x
                    } else {
                        col * step_x
                    };
                    let candidate = (x, y);
                    if !free(candidate) {
                        continue;
                    }
                    let key = (x.abs_diff(desired.0) + y.abs_diff(desired.1), y, x);
                    if best.as_ref().is_none_or(|(current, _)| key < *current) {
                        best = Some((key, candidate));
                    }
                }
            }
            best.map(|(_, candidate)| candidate)
        };
        if let Some((x, y)) = selected {
            placed.push(Rect {
                x,
                y,
                w: item_w,
                h: item_h,
            });
        }
        result.push(selected);
    }
    result
}

/// Preserve each requested position if possible. Displaced icons use the
/// nearest free bounded grid cell; None means there is no safe hit area.
pub fn place(
    icons: &[DesktopIcon],
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
) -> Vec<Option<(u32, u32)>> {
    place_visible(
        icons,
        &vec![true; icons.len()],
        width,
        height,
        panel_top,
        panel_height,
    )
}

/// Hidden shortcuts must not occupy layout cells or prevent widgets from
/// using the freed space. Keep the returned indices aligned with the recipe.
pub fn place_visible(
    icons: &[DesktopIcon],
    visible: &[bool],
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
) -> Vec<Option<(u32, u32)>> {
    let active: Vec<_> = icons
        .iter()
        .enumerate()
        .filter(|(index, _)| visible.get(*index).copied().unwrap_or(false))
        .map(|(index, icon)| (index, (icon.x, icon.y)))
        .collect();
    let requests: Vec<_> = active.iter().map(|(_, pos)| *pos).collect();
    let placed = place_rects(
        &requests,
        ICON_WIDTH,
        ICON_HEIGHT,
        width,
        height,
        panel_top,
        panel_height,
        &[],
    );
    let mut result = vec![None; icons.len()];
    for ((index, _), position) in active.into_iter().zip(placed) {
        result[index] = position;
    }
    result
}

/// One deterministic cross-region plan. Client windows are not moved; the
/// declared region stays free of desktop items so labwc can place them there.
pub fn compose(
    icons: &[DesktopIcon],
    composition: &DesktopComposition,
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
    compact_max_width: u32,
) -> (Vec<Option<(u32, u32)>>, Vec<Option<(u32, u32)>>) {
    compose_visible(
        icons,
        &vec![true; icons.len()],
        composition,
        width,
        height,
        panel_top,
        panel_height,
        compact_max_width,
    )
}

pub fn compose_visible(
    icons: &[DesktopIcon],
    visible: &[bool],
    composition: &DesktopComposition,
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
    compact_max_width: u32,
) -> (Vec<Option<(u32, u32)>>, Vec<Option<(u32, u32)>>) {
    let region = reserved_region(composition.window_region, width, height);
    let active_icons: Vec<_> = icons
        .iter()
        .enumerate()
        .filter(|(index, _)| visible.get(*index).copied().unwrap_or(false))
        .map(|(index, icon)| (index, (icon.x, icon.y)))
        .collect();
    let icon_requests: Vec<_> = active_icons.iter().map(|(_, pos)| *pos).collect();
    // A widget-free XP desktop is not a static dashboard. The historical
    // window_region is advisory layout metadata, not a forbidden area for
    // movable icons when no widgets actually occupy it. Existing dashboard
    // compositions with widgets retain their collision-free work region.
    let region_storage = [region];
    let icon_exclusions: &[Rect] = if composition.widgets.is_empty() {
        &[]
    } else {
        &region_storage
    };
    let placed_icons = place_rects(
        &icon_requests,
        ICON_WIDTH,
        ICON_HEIGHT,
        width,
        height,
        panel_top,
        panel_height,
        icon_exclusions,
    );
    let mut icon_positions = vec![None; icons.len()];
    for ((index, _), position) in active_icons.into_iter().zip(placed_icons) {
        icon_positions[index] = position;
    }
    let widgets = place_widgets(
        icon_positions.iter().flatten().copied(),
        composition,
        width,
        height,
        panel_top,
        panel_height,
        compact_max_width,
    );
    (icon_positions, widgets)
}

/// Place the widgets around the work region and the icons that are really on
/// screen (`icons`: their top-left corners). On grid desktops the shortcut
/// icons are laid out by the shell's own grid, not by `compose_visible`;
/// reserving the positions `compose_visible` merely *computes* for them
/// leaves phantom icons in the widget column and squeezes out the tallest
/// widget (the 184 px calendar vanished on 800 px high outputs).
pub fn place_widgets(
    icons: impl IntoIterator<Item = (u32, u32)>,
    composition: &DesktopComposition,
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
    compact_max_width: u32,
) -> Vec<Option<(u32, u32)>> {
    let mut region = reserved_region(composition.window_region, width, height);
    // The region is a share of the width, the right column has a fixed one:
    // on small outputs the region gives way instead of scattering the column.
    let column = composition
        .widgets
        .iter()
        .filter(|widget| widget.anchor_right)
        .map(|widget| widget.x_on(width))
        .min();
    if let Some(column) = column.filter(|column| *column > region.x) {
        region.w = region.w.min(column - region.x);
    }
    let mut reserved = vec![region];
    for (x, y) in icons {
        reserved.push(Rect {
            x,
            y,
            w: ICON_WIDTH,
            h: ICON_HEIGHT,
        });
    }
    let active: Vec<_> = composition
        .widgets
        .iter()
        .enumerate()
        .filter(|(_, widget)| !composition.disabled_widgets.contains(&widget.id))
        .filter(|(_, widget)| {
            width > compact_max_width || !composition.compact_hide_widgets.contains(&widget.id)
        })
        .map(|(index, widget)| {
            (
                index,
                (widget.x_on(width), widget.y),
                composition.widget_size(widget),
            )
        })
        .collect();
    // One at a time, each at its own size; a placed widget reserves its rect.
    let mut widgets = vec![None; composition.widgets.len()];
    for (index, request, (w, h)) in active {
        let position = place_rects(
            &[request],
            w,
            h,
            width,
            height,
            panel_top,
            panel_height,
            &reserved,
        )[0];
        if let Some((x, y)) = position {
            reserved.push(Rect { x, y, w, h });
        }
        widgets[index] = position;
    }
    widgets
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::recipe::{
        DesktopWidget, DesktopWidgetKind, DESKTOP_WIDGET_HEIGHT, DESKTOP_WIDGET_WIDTH,
    };

    fn icon(x: u32, y: u32) -> DesktopIcon {
        DesktopIcon {
            label: "Apps".into(),
            action: "applications".into(),
            x,
            y,
        }
    }

    fn composition() -> DesktopComposition {
        DesktopComposition {
            widget_style: Default::default(),
            widgets: vec![
                DesktopWidget {
                    id: "desk-clock".into(),
                    kind: DesktopWidgetKind::Clock,
                    x: 32,
                    y: 320,
                    anchor_right: false,
                    title: None,
                },
                DesktopWidget {
                    id: "desk-system".into(),
                    kind: DesktopWidgetKind::System,
                    x: 32,
                    y: 432,
                    anchor_right: false,
                    title: None,
                },
            ],
            window_region: WindowRegion {
                x: 30,
                y: 8,
                width: 66,
                height: 84,
            },
            compact_hide_widgets: vec!["desk-system".into()],
            default_off_widgets: Vec::new(),
            disabled_widgets: Vec::new(),
        }
    }

    #[test]
    fn v8_avoids_window_workarea_and_cross_region_widget_collisions() {
        let icons = [icon(32, 96), icon(32, 208)];
        for (width, height) in [(1920, 1080), (1366, 768), (1093, 614), (640, 480)] {
            let (icon_placements, widget_placements) =
                compose(&icons, &composition(), width, height, true, 44, 840);
            assert_eq!(icon_placements.len(), icons.len());
            assert_eq!(widget_placements.len(), 2);
            let window = reserved_region(composition().window_region, width, height);
            let mut covered = Vec::new();
            for (x, y) in icon_placements.iter().flatten() {
                covered.push(Rect {
                    x: *x,
                    y: *y,
                    w: ICON_WIDTH,
                    h: ICON_HEIGHT,
                });
            }
            for (x, y) in widget_placements.iter().flatten() {
                covered.push(Rect {
                    x: *x,
                    y: *y,
                    w: DESKTOP_WIDGET_WIDTH,
                    h: DESKTOP_WIDGET_HEIGHT,
                });
            }
            for (index, region) in covered.iter().enumerate() {
                assert!(!region.intersects(window));
                assert!(region.x + region.w <= width);
                assert!(region.y + region.h <= height);
                assert!(covered
                    .iter()
                    .skip(index + 1)
                    .all(|other| !region.intersects(*other)));
            }
            if width <= 840 {
                assert!(widget_placements[1].is_none());
            }
        }
    }

    #[test]
    fn widget_free_luna_desktop_accepts_icons_across_the_entire_work_area() {
        let mut shell = composition();
        shell.widgets.clear();
        shell.compact_hide_widgets.clear();
        let icons = [icon(24, 88), icon(1000, 336), icon(1540, 720)];
        let (placed, widgets) = compose(&icons, &shell, 1920, 1080, false, 40, 1024);
        assert!(widgets.is_empty());
        assert_eq!(
            placed,
            vec![Some((24, 88)), Some((1000, 336)), Some((1540, 720))],
            "the historical window reservation may not move freely dragged Luna icons"
        );
        for (i, &p) in placed.iter().enumerate() {
            let (x, y) = p.expect("full Luna desktop has enough space");
            assert!(x + ICON_WIDTH <= 1920 && y + ICON_HEIGHT <= 1080 - 40 - GAP);
            for other in placed.iter().skip(i + 1).flatten() {
                assert!(!overlaps(x, y, other.0, other.1));
            }
        }
        // The legacy dashboard contract still preserves its window-safe region.
        let (reserved, _) = compose(
            &[icon(1000, 336)],
            &composition(),
            1920,
            1080,
            false,
            40,
            1024,
        );
        assert_ne!(reserved[0], Some((1000, 336)));
    }

    #[test]
    fn filtered_icons_free_space_for_visible_icons_and_widgets() {
        let icons = [icon(32, 96), icon(32, 96)];
        let standalone = place_visible(&icons, &[false, true], 800, 600, true, 44);
        assert_eq!(standalone, vec![None, Some((32, 96))]);
        let with_widgets = compose_visible(
            &icons,
            &[false, true],
            &composition(),
            800,
            600,
            true,
            44,
            640,
        );
        assert_eq!(with_widgets.0[0], None);
        assert_eq!(with_widgets.0[1], Some((32, 96)));
        assert!(with_widgets
            .1
            .iter()
            .flatten()
            .all(|(x, y)| !overlaps(*x, *y, 32, 96)));
        assert_eq!(
            place_visible(&icons, &[], 800, 600, true, 44),
            vec![None, None]
        );
    }

    #[test]
    fn keyboard_navigation_skips_hidden_icons_and_wraps() {
        let visible = [true, false, true, false];
        assert_eq!(navigate(&visible, 0, 1), Some(2));
        assert_eq!(navigate(&visible, 2, 1), Some(0));
        assert_eq!(navigate(&visible, 0, -1), Some(2));
        assert_eq!(navigate(&[false, false], 0, 1), None);
        assert_eq!(navigate(&[], 0, 1), None);
    }

    #[test]
    fn preserves_positions_on_large_output_without_hidden_overlaps() {
        let originals = [icon(32, 96), icon(32, 208), icon(152, 96)];
        assert_eq!(
            place(&originals, 1920, 1080, true, 40),
            vec![Some((32, 96)), Some((32, 208)), Some((152, 96))]
        );
    }

    #[test]
    fn clamps_at_small_and_fractionally_scaled_logical_output_boundaries() {
        let originals = [icon(990, 700), icon(4000, 4000), icon(32, 96)];
        for (width, height) in [(1024, 768), (1093, 614)] {
            let positions = place(&originals, width, height, true, 40);
            assert!(positions.iter().all(Option::is_some));
            for (index, position) in positions.iter().enumerate() {
                let (x, y) = position.unwrap();
                assert!(x + ICON_WIDTH <= width, "icon {index} exceeds width");
                assert!(y >= 48 && y + ICON_HEIGHT <= height - GAP);
            }
            for left in 0..positions.len() {
                for right in (left + 1)..positions.len() {
                    let (x, y) = positions[left].unwrap();
                    let (other_x, other_y) = positions[right].unwrap();
                    assert!(!overlaps(x, y, other_x, other_y));
                }
            }
        }
    }

    #[test]
    fn reserves_bottom_panel_and_hides_icons_if_no_safe_hit_area() {
        let original = [icon(32, 700), icon(32, 700)];
        let placed = place(&original, 640, 480, false, 48);
        assert!(placed.iter().all(Option::is_some));
        assert!(placed.iter().all(|p| p.unwrap().1 + ICON_HEIGHT <= 424));
        assert_eq!(place(&original, 90, 300, true, 40), vec![None, None]);
        assert_eq!(place(&original, 640, 120, false, 48), vec![None, None]);
    }

    #[test]
    fn bounded_search_never_maps_multiple_icons_onto_one_pixel_region() {
        let eight: Vec<_> = (0..8).map(|i| icon(i * 104, 96)).collect();
        let placed = place(&eight, 104, 480, true, 40);
        assert!(placed.iter().any(Option::is_none));
        let visible: Vec<_> = placed.into_iter().flatten().collect();
        for (index, &(x, y)) in visible.iter().enumerate() {
            assert!(visible
                .iter()
                .skip(index + 1)
                .all(|&(ox, oy)| !overlaps(x, y, ox, oy)));
        }
    }

    #[test]
    fn wide_output_reaches_free_cells_beyond_the_first_icon_columns() {
        let icons = [(64, 96), (64, 96)];
        let region = Rect {
            x: 0,
            y: 0,
            w: 3000,
            h: 2160,
        };
        let result = place_rects(
            &icons,
            ICON_WIDTH,
            ICON_HEIGHT,
            3840,
            2160,
            true,
            44,
            &[region],
        );
        let first = result[0].expect("free right-hand output area must stay reachable");
        let second = result[1].expect("second icon must also be placeable");
        assert!(first.0 >= 3000 && second.0 >= 3000);
        assert!(!overlaps(first.0, first.1, second.0, second.1));
        assert_eq!(
            result,
            place_rects(
                &icons,
                ICON_WIDTH,
                ICON_HEIGHT,
                3840,
                2160,
                true,
                44,
                &[region]
            ),
            "reflow must be deterministic"
        );
    }

    #[test]
    fn layout_reflow_recovers_after_output_mode_changes() {
        let icons = [(32, 96), (32, 96), (32, 96)];
        let region = Rect {
            x: 0,
            y: 0,
            w: 1500,
            h: 900,
        };
        let wide = place_rects(
            &icons,
            ICON_WIDTH,
            ICON_HEIGHT,
            1920,
            900,
            false,
            40,
            &[region],
        );
        assert!(wide.iter().all(Option::is_some));
        let small = place_rects(&icons, ICON_WIDTH, ICON_HEIGHT, 640, 480, false, 40, &[]);
        assert!(small.iter().all(Option::is_some));
        assert_eq!(
            wide,
            place_rects(
                &icons,
                ICON_WIDTH,
                ICON_HEIGHT,
                1920,
                900,
                false,
                40,
                &[region]
            )
        );
    }

    #[test]
    fn malformed_giant_output_does_not_expand_the_collision_search() {
        let region = Rect {
            x: 0,
            y: 0,
            w: 2048,
            h: 2048,
        };
        let icon = [(32, 96)];
        let result = place_rects(
            &icon,
            ICON_WIDTH,
            ICON_HEIGHT,
            1_000_000,
            1_000_000,
            true,
            44,
            &[region],
        );
        let (x, y) = result[0].expect("bounded coordinates still offer free space");
        assert!(x <= MAX_SAVED_POSITION && y <= MAX_SAVED_POSITION + 52);
        assert!(x >= 2048 || y >= 2048);
    }

    #[test]
    fn pointer_motion_translates_positions_without_underflow_or_jumps() {
        assert_eq!(dragged_to((32, 96), (20.0, 10.0), (60.0, 30.0)), (72, 116));
        // Mirrored (right-margin) coordinates: pointer right = smaller margin.
        assert_eq!(
            dragged_to_mirrored((100, 96), (20.0, 10.0), (60.0, 30.0)),
            (60, 116)
        );
        assert_eq!(
            dragged_to_mirrored((100, 96), (20.0, 10.0), (-30.0, 10.0)),
            (150, 96)
        );
        // Dragging left past the output edge keeps a valid positive margin.
        assert_eq!(
            dragged_to_mirrored((8, 96), (20.0, 10.0), (-400.0, 10.0)),
            (428, 96)
        );
        assert_eq!(dragged_to((72, 116), (20.0, 10.0), (20.0, 10.0)), (72, 116));
        assert_eq!(dragged_to((32, 96), (20.0, 10.0), (-200.0, -200.0)), (0, 0));
        assert_eq!(
            dragged_to((16_380, 16_380), (0.0, 0.0), (100.0, 100.0)),
            (MAX_SAVED_POSITION, MAX_SAVED_POSITION)
        );
    }

    #[test]
    fn invalid_pointer_motion_does_not_teleport_a_file_or_shortcut() {
        let current = (250, 400);
        for value in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            assert_eq!(dragged_to(current, (10.0, 20.0), (value, 20.0)), current);
            assert_eq!(dragged_to(current, (10.0, 20.0), (10.0, value)), current);
            assert_eq!(dragged_to(current, (value, 20.0), (10.0, 20.0)), current);
            assert_eq!(dragged_to(current, (10.0, value), (10.0, 20.0)), current);
        }
        assert_eq!(
            dragged_to(current, (-f64::MAX, 0.0), (f64::MAX, 0.0)),
            current
        );
        assert_eq!(
            dragged_to(current, (0.0, 0.0), (f64::NAN, 50.0)),
            current,
            "one invalid axis cannot partly commit the other"
        );
        // Normal movement still respects the bounded saved-coordinate range.
        assert_eq!(dragged_to(current, (10.0, 20.0), (20.0, 50.0)), (260, 430));
    }

    #[test]
    fn cross_monitor_drop_uses_logical_geometry_and_pointer_grab() {
        assert_eq!(
            cross_output_drop(
                (0, 0),
                (1880, 220),
                (190.0, 20.0),
                (20.0, 10.0),
                (1920, 0),
                (1280, 1024)
            ),
            Some((130, 230))
        );
        // A monitor left of the primary has a negative global origin.
        assert_eq!(
            cross_output_drop(
                (0, 0),
                (10, 30),
                (-40.0, 15.0),
                (15.0, 10.0),
                (-1280, 0),
                (1280, 800)
            ),
            Some((1235, 35))
        );
        // A cursor in the output gap is not a drop on either display.
        assert_eq!(
            cross_output_drop(
                (0, 0),
                (1880, 220),
                (190.0, 20.0),
                (20.0, 10.0),
                (2200, 0),
                (1280, 1024)
            ),
            None
        );
        assert_eq!(
            cross_output_drop(
                (0, 0),
                (1800, 220),
                (f64::NAN, 10.0),
                (20.0, 10.0),
                (1920, 0),
                (1280, 1024)
            ),
            None
        );
        assert_eq!(
            cross_output_drop(
                (0, 0),
                (1800, 220),
                (200.0, 10.0),
                (20.0, 10.0),
                (1920, 0),
                (40, 30)
            ),
            None
        );
    }
}

/// File-backed Desktop icon placement. The static recipe surfaces remain
/// independent; their occupied cells are passed in as reserved rectangles.
/// Coordinates are logical/output-local and no file I/O occurs during layout.
///
/// This deliberately uses a bounded first-fit scan rather than the recipe
/// nearest-candidate search: bursts of newly created files must not stall a
/// Wayland frame on small or very large logical outputs.
#[allow(dead_code)]
pub fn place_files(
    entries: &[inventory::Entry],
    saved: &file_state::FilePositions,
    output_name: &str,
    is_primary: bool,
    connected: &[String],
    static_positions: &[Option<(u32, u32)>],
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
) -> Vec<Option<(u32, u32)>> {
    place_files_on_grid(
        entries,
        saved,
        output_name,
        is_primary,
        connected,
        static_positions,
        width,
        height,
        panel_top,
        panel_height,
        false,
    )
}

/// Like `place_files`; with `snap_grid` remembered positions are snapped to
/// the nearest free Luna grid cell instead of being kept as free pixels.
pub fn place_files_on_grid(
    entries: &[inventory::Entry],
    saved: &file_state::FilePositions,
    output_name: &str,
    is_primary: bool,
    connected: &[String],
    static_positions: &[Option<(u32, u32)>],
    width: u32,
    height: u32,
    panel_top: bool,
    panel_height: u32,
    snap_grid: bool,
) -> Vec<Option<(u32, u32)>> {
    let mut result = vec![None; entries.len()];
    let upper = if panel_top {
        panel_height.saturating_add(GAP)
    } else {
        GAP
    };
    let lower = if panel_top {
        GAP
    } else {
        panel_height.saturating_add(GAP)
    };
    let Some(max_x) = width.checked_sub(ICON_WIDTH.saturating_add(GAP)) else {
        return result;
    };
    let Some(max_y) = height.checked_sub(ICON_HEIGHT.saturating_add(lower)) else {
        return result;
    };
    if upper > max_y {
        return result;
    }
    let step_x = ICON_WIDTH.saturating_add(GAP);
    let step_y = ICON_HEIGHT.saturating_add(GAP);
    let mut occupied: Vec<Rect> = static_positions
        .iter()
        .flatten()
        .map(|&(x, y)| Rect {
            x,
            y,
            w: ICON_WIDTH,
            h: ICON_HEIGHT,
        })
        .collect();
    // Cap both dimensions even if the compositor reports absurd geometry.
    let max_x = max_x.min(MAX_SAVED_POSITION);
    let max_y = max_y.min(MAX_SAVED_POSITION);
    if snap_grid {
        // The Luna desktop is a mapping item -> cell. A remembered position
        // that already is a free cell is authoritative and is placed first,
        // so a held, legacy or colliding position can never push a settled
        // file away; only those remaining are snapped, in entry order.
        let grid = crate::desktop_pointer::Grid::luna(panel_top, panel_height);
        for (index, entry) in entries.iter().take(inventory::MAX_VISIBLE).enumerate() {
            if !saved.visible_on(&entry.key, output_name, is_primary, connected) {
                continue;
            }
            let Some(at) = saved
                .coordinates(&entry.key, output_name)
                .map(|p| (p.x, p.y))
            else {
                continue;
            };
            let rect = Rect {
                x: at.0,
                y: at.1,
                w: ICON_WIDTH,
                h: ICON_HEIGHT,
            };
            if grid.on_grid(at)
                && at.0 <= max_x
                && at.1 >= upper
                && at.1 <= max_y
                && occupied.iter().all(|other| !rect.intersects(*other))
            {
                result[index] = Some(at);
                occupied.push(rect);
            }
        }
    }
    for (index, entry) in entries.iter().take(inventory::MAX_VISIBLE).enumerate() {
        if result[index].is_some()
            || !saved.visible_on(&entry.key, output_name, is_primary, connected)
        {
            continue;
        }
        let is_free = |x: u32, y: u32, occupied: &[Rect]| {
            let rect = Rect {
                x,
                y,
                w: ICON_WIDTH,
                h: ICON_HEIGHT,
            };
            occupied.iter().all(|other| !rect.intersects(*other))
        };
        let remembered = saved
            .coordinates(&entry.key, output_name)
            .map(|p| (p.x.min(max_x), p.y.clamp(upper, max_y)))
            .and_then(|(x, y)| {
                if !snap_grid {
                    return Some((x, y));
                }
                let cells: Vec<(u32, u32)> = occupied.iter().map(|r| (r.x, r.y)).collect();
                crate::desktop_pointer::snap(
                    crate::desktop_pointer::Grid::luna(panel_top, panel_height),
                    (x, y),
                    (width, height),
                    panel_top,
                    panel_height,
                    &cells,
                )
            })
            .filter(|&(x, y)| is_free(x, y, &occupied));
        let mut chosen = remembered;
        if chosen.is_none() {
            let mut x = GAP;
            'columns: while x <= max_x {
                let mut y = upper;
                while y <= max_y {
                    if is_free(x, y, &occupied) {
                        chosen = Some((x, y));
                        break 'columns;
                    }
                    let next = y.saturating_add(step_y);
                    if next <= y {
                        break;
                    }
                    y = next;
                }
                let next = x.saturating_add(step_x);
                if next <= x {
                    break;
                }
                x = next;
            }
        }
        if let Some((x, y)) = chosen {
            result[index] = Some((x, y));
            occupied.push(Rect {
                x,
                y,
                w: ICON_WIDTH,
                h: ICON_HEIGHT,
            });
        }
    }
    result
}

#[cfg(test)]
mod desktop_file_layout_tests {
    use super::*;
    use std::ffi::OsString;

    fn files(count: usize) -> Vec<inventory::Entry> {
        (0..count)
            .map(|n| inventory::Entry {
                key: inventory::Key {
                    device: 1,
                    inode: n as u64 + 1000,
                    name: OsString::from(format!("file-{n}")),
                },
                kind: inventory::Kind::File,
                label: format!("File {n}"),
                icon_source: None,
                stamp: inventory::Stamp::default(),
                birth: None,
            })
            .collect()
    }

    #[test]
    fn zero_one_hundred_and_excess_entries_are_bounded() {
        let outputs = ["eDP-1".to_string()];
        for count in [0, 1, 100, 1000] {
            let entries = files(count);
            let placed = place_files(
                &entries,
                &file_state::FilePositions::default(),
                "eDP-1",
                true,
                &outputs,
                &[],
                1024,
                768,
                true,
                40,
            );
            assert_eq!(placed.len(), count);
            assert!(placed
                .iter()
                .skip(inventory::MAX_VISIBLE)
                .all(Option::is_none));
            let positions: Vec<_> = placed.iter().flatten().collect();
            assert!(positions
                .iter()
                .all(|&&(x, y)| x + ICON_WIDTH <= 1024 && y >= 48 && y + ICON_HEIGHT <= 760));
            for (i, &&(x, y)) in positions.iter().enumerate() {
                assert!(positions.iter().skip(i + 1).all(|&&(ox, oy)| x.abs_diff(ox)
                    >= ICON_WIDTH
                    || y.abs_diff(oy) >= ICON_HEIGHT));
            }
        }
    }

    #[test]
    fn a_held_file_never_displaces_a_settled_file_on_the_luna_grid() {
        let entries = files(3);
        let outputs = ["eDP-1".to_string()];
        let grid = crate::desktop_pointer::Grid::luna(true, 40);
        let (home, hover) = (
            (grid.origin.0, grid.origin.1),
            (grid.origin.0 + 5, grid.origin.1 + 7),
        );
        let mut saved = file_state::FilePositions::default();
        let set = |saved: &mut file_state::FilePositions, index: usize, at: (u32, u32)| {
            saved
                .set(
                    &entries[index].key,
                    "eDP-1",
                    crate::icon_positions::Coordinates { x: at.0, y: at.1 },
                )
                .unwrap();
        };
        // File 0 is held (raw pixels) over the cell file 2 has settled on.
        set(&mut saved, 0, hover);
        set(&mut saved, 1, (home.0 + 112, home.1));
        set(&mut saved, 2, home);
        let placed = place_files_on_grid(
            &entries,
            &saved,
            "eDP-1",
            true,
            &outputs,
            &[],
            1024,
            768,
            true,
            40,
            true,
        );
        assert_eq!(placed[2], Some(home), "settled file moved");
        assert_eq!(
            placed[1],
            Some((home.0 + 112, home.1)),
            "settled file moved"
        );
        assert!(placed[0].is_some_and(|cell| grid.on_grid(cell) && cell != home));
    }

    #[test]
    fn saved_coordinates_static_icons_and_output_hotplug_are_respected() {
        let entries = files(2);
        let mut saved = file_state::FilePositions::default();
        saved
            .set(
                &entries[0].key,
                "HDMI-A-1",
                crate::icon_positions::Coordinates { x: 250, y: 300 },
            )
            .unwrap();
        let both = ["eDP-1".into(), "HDMI-A-1".into()];
        let primary = place_files(
            &entries,
            &saved,
            "eDP-1",
            true,
            &both,
            &[Some((8, 48))],
            1280,
            800,
            true,
            40,
        );
        assert_eq!(primary[0], None);
        assert!(primary[1].is_some_and(|pos| pos != (8, 48)));
        let external = place_files(
            &entries,
            &saved,
            "HDMI-A-1",
            false,
            &both,
            &[],
            1280,
            800,
            true,
            40,
        );
        assert_eq!(external[0], Some((250, 300)));
        assert_eq!(external[1], None);
        let disconnected = place_files(
            &entries,
            &saved,
            "eDP-1",
            true,
            &["eDP-1".into()],
            &[],
            1280,
            800,
            true,
            40,
        );
        assert!(disconnected[0].is_some());
    }

    /// Cobalt's calendar tile (200x184, the tallest widget) vanished on a
    /// 1280x800 output: the composer reserved the spots it computed for the
    /// shortcut icons inside the right-hand widget strip, although the
    /// shell's grid draws them on the left. Only drawn icons may block it.
    #[test]
    fn cobalt_calendar_is_placed_around_the_icons_that_are_really_drawn() {
        use crate::recipe::DesktopWidgetKind;
        let style = crate::recipe::load("win10").expect("win10 recipe");
        let composition = style.composition.as_ref().expect("composition");
        let calendar = composition
            .widgets
            .iter()
            .position(|w| w.kind == DesktopWidgetKind::Calendar)
            .expect("calendar widget");
        let compact = style.compact.as_ref().map_or(720, |c| c.0);
        for (w, h, scale) in [
            (1920, 1080, 1),
            (3840, 2160, 2),
            (2560, 1440, 1),
            (1280, 800, 1),
            (1366, 768, 1),
            (1280, 720, 1),
            (1536, 864, 1),
        ] {
            let (w, h) = (w / scale, h / scale);
            // The shell's grid: one column at the left edge.
            let drawn: Vec<_> = (0..5).map(|row| (8, 8 + row * 96)).collect();
            let placed = place_widgets(
                drawn.iter().copied(),
                composition,
                w,
                h,
                style.top,
                style.height,
                compact,
            );
            let at = placed[calendar].unwrap_or_else(|| panic!("calendar missing at {w}x{h}"));
            let (cw, ch) = DesktopWidgetKind::Calendar.size();
            assert!(at.0 + cw <= w && at.1 + ch <= h, "{w}x{h}: {at:?}");
            // No overlap with any other placed widget.
            for (index, other) in placed.iter().enumerate() {
                let Some(other) = other else { continue };
                if index == calendar {
                    continue;
                }
                let (ow, oh) = composition.widget_size(&composition.widgets[index]);
                assert!(
                    at.0 + cw <= other.0
                        || other.0 + ow <= at.0
                        || at.1 + ch <= other.1
                        || other.1 + oh <= at.1,
                    "{w}x{h}: calendar overlaps widget {index}"
                );
            }
        }
    }

    #[test]
    fn right_column_keeps_its_margin_on_every_width() {
        for name in ["win10", "xp-luna-columns", "phantom"] {
            let style = crate::recipe::load(name).expect("recipe");
            let composition = style.composition.as_ref().expect("composition");
            for (width, height) in [
                (1280, 720),
                (1366, 768),
                (1707, 960),
                (1920, 1080),
                (2560, 1440),
            ] {
                let placed =
                    place_widgets([], composition, width, height, style.top, style.height, 720);
                for (widget, at) in composition.widgets.iter().zip(placed) {
                    let Some((x, _)) = at else { continue };
                    assert_eq!(1920 - widget.x, width - x, "{name} {} {width}", widget.id);
                }
            }
        }
    }

    #[test]
    fn switched_off_widgets_get_no_place_and_free_their_space() {
        let style = crate::recipe::load("win10").expect("win10 recipe");
        let mut composition = style.composition.clone().expect("composition");
        let all = place_widgets([], &composition, 1920, 1080, style.top, style.height, 1024);
        composition.disabled_widgets = vec!["date-tile".into()];
        let off = place_widgets([], &composition, 1920, 1080, style.top, style.height, 1024);
        assert!(all[1].is_some());
        assert_eq!(off[1], None);
        assert_eq!(off[0], all[0]);
    }
}
