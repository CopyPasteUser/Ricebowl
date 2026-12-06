//! Native RicePlate experiment: an input-capable, idle event-driven layer surface.
//! No session takeover: launch only inside an already running Wayland session.
#![allow(dead_code, clippy::too_many_arguments, clippy::type_complexity)]
#![cfg_attr(
    test,
    allow(clippy::field_reassign_with_default, clippy::assertions_on_constants)
)]

use std::{
    borrow::Cow,
    error::Error,
    io::Write,
    os::fd::{AsFd, FromRawFd, OwnedFd},
    process::{Command, Stdio},
    sync::mpsc,
    time::{Duration, Instant},
};

use accesskit::{ActionRequest, Role as AccessibleRole};
use chrono::{Local, Timelike};
mod accessibility;
mod app_icons;
mod auto_rotate;
mod bidi_layout;
mod bidi_mirroring;
mod bluetooth;
mod brightness;
mod calendar;
mod control_feedback;
mod desktop_context;
mod desktop_file_menu;
mod desktop_layout;
mod desktop_pointer;
mod desktop_selection;
mod dnd;
mod dnd_wayland;
mod external_launcher;
mod frame_scheduler;
mod icon_positions;
mod input_core;
mod installed_apps;
mod luna_chrome;
mod luna_clock;
mod luna_desktop_ipc;
mod luna_dialog;
mod luna_dim;
mod luna_keyboard;
mod luna_live_prefs;
mod luna_places;
mod luna_popups;
mod luna_start;
mod luna_taskbar;
mod media_keys;
mod menu_chrome;
mod menu_pins;
mod menu_recents;
mod native_clipboard;
mod native_ime;
mod native_menu;
mod native_shaping;
mod osd;
mod output_handoff;
mod output_watch;
mod overlay_renderer;
mod panel_chrome;
mod panel_tooltip;
mod power;
mod raster;
mod recent_documents;
mod recipe;
mod ricepop;
mod ricepop_text;
mod seat_routing;
mod shortcut_focus;
mod sni_recovery;
mod start_backends;
mod start_fonts;
mod style_art;
mod surface_scale;
mod system_fallback;
mod system_status;
mod task_groups;
mod task_menu;
mod task_navigation;
mod text_render;
mod touch_input;
mod tray;
mod ui_language;
mod window_close;
mod window_lifecycle;
mod xp_menu;
use control_feedback::ControlFeedback;
use frame_scheduler::FrameGate;
use input_core::{PanelKey, PanelPointerVisual, PointerSignal};
use native_menu::{Hit as MenuHit, MenuState};
#[cfg(test)]
use overlay_renderer::draw_notification_text;
use overlay_renderer::{paint_calendar, paint_compact_notifications, paint_notifications};
use power::PowerStatus;
use raster::{fill_rect, fill_rounded_rect};
use ricepop::{
    Intent as NotificationIntent, Request as NotificationRequest, State as NotificationState,
};
use seat_routing::ActivationSource;
use system_status::{Audio, ControlAction, SystemStatus};
use text_render::{
    draw_auxiliary_text, draw_rice_text, draw_text, fit_cells, fit_rice_text, rice_text_width,
    text_pixel_width,
};
use tray::{MenuChoice as TrayMenuChoice, MenuHit as TrayMenuHit, PopupHit as TrayHit};

enum StatusEvent {
    State(SystemStatus),
    /// Result of the Wi-Fi popup's background `nmcli` scan.
    Wifi(luna_popups::WifiList),
    WifiChanged {
        connecting: bool,
        result: Result<(), String>,
        list: luna_popups::WifiList,
    },
    /// A secured network without a saved profile was selected: ask for the key.
    WifiNeedsPassword(String),
    Control {
        action: ControlAction,
        success: bool,
        state: SystemStatus,
    },
    ObservedAudio(SystemStatus),
    /// The volume card's write was read back and holds: the card shows the value,
    /// so a stale "Change failed" notice from an earlier write is withdrawn.
    VolumeHeld(SystemStatus),
    /// Output devices read for the volume card.
    Sinks(system_status::SinkList),
    SinkChanged {
        result: Result<(), String>,
        list: system_status::SinkList,
    },
    /// A backlight uevent: the new level.
    Backlight(u16),
    /// The slider's last brightness write finished (`true` = accepted).
    BacklightWritten(bool),
    /// BlueZ read or toggled from the Bluetooth card.
    Bluetooth {
        state: bluetooth::State,
        error: Option<String>,
    },
    /// A Fn key (mic mute, media, Bluetooth) finished; shows its notice.
    Key(media_keys::Outcome),
    WorkerStopped,
}

/// Notify the Wayland event loop on *any* ordinary worker exit, including
/// unwind. The audio observer may keep another status sender alive, so merely
/// waiting for the channel's final Closed event is insufficient.
struct StatusWorkerExit(channel::Sender<StatusEvent>);

impl Drop for StatusWorkerExit {
    fn drop(&mut self) {
        let _ = self.0.send(StatusEvent::WorkerStopped);
    }
}

/// Fail closed without starting a replacement worker on the Wayland thread.
/// The opt-in session supervisor remains responsible for lifecycle recovery.
fn revoke_status_owner(app: &mut RicePlate, qh: &QueueHandle<RicePlate>) {
    let previously_available = app.control_sender.take().is_some();
    app.control_pending = None;
    app.control_result = None;
    app.system_status = SystemStatus::default();
    app.osd_state.forget_audio();
    app.menu_state.notice = Some("Hardware status unavailable");
    if previously_available {
        eprintln!("RicePlate: hardware status/control owner exited");
    }
    app.request_redraw(qh);
    app.redraw_widgets();
    if app.menu_state.visible {
        app.redraw_menu(qh);
    }
}

/// Preserve the zero-capacity control queue's backpressure. A full queue means
/// the receiver is alive but busy; a disconnected receiver means the native
/// shell must revoke its action capability until a new session starts.
fn try_queue_control(
    sender: &mut Option<mpsc::SyncSender<ControlAction>>,
    action: ControlAction,
) -> bool {
    match sender.as_ref().map(|worker| worker.try_send(action)) {
        Some(Ok(())) => true,
        Some(Err(mpsc::TrySendError::Disconnected(_))) => {
            *sender = None;
            false
        }
        _ => false,
    }
}
use calendar::{CalendarState, Hit as CalendarHit};
use desktop_context::Action as DesktopContextAction;
use recipe::{Hit, PanelStyle, Widget};
use smithay_client_toolkit::{
    compositor::{CompositorHandler, CompositorState, FrameCallbackData, Region},
    delegate_registry,
    output::{OutputHandler, OutputState},
    reexports::{
        calloop::{
            channel,
            generic::Generic,
            timer::{TimeoutAction, Timer},
            EventLoop, Interest, LoopHandle, Mode, PostAction, RegistrationToken,
        },
        calloop_wayland_source::WaylandSource,
    },
    registry::{ProvidesRegistryState, RegistryState},
    registry_handlers,
    seat::{
        keyboard::{KeyEvent, KeyboardHandler, Keysym, Modifiers, RawModifiers},
        pointer::{PointerEvent, PointerEventKind, PointerHandler},
        touch::TouchHandler,
        Capability, SeatHandler, SeatState,
    },
    shell::{
        wlr_layer::{
            Anchor, KeyboardInteractivity, Layer, LayerShell, LayerShellHandler, LayerSurface,
            LayerSurfaceConfigure,
        },
        WaylandSurface,
    },
    shm::{slot::SlotPool, Shm, ShmHandler},
};
use task_groups::{TaskGroup, WindowInfo};
use task_navigation::Target as KeyboardTarget;
use wayland_client::{
    globals::registry_queue_init,
    protocol::{
        wl_callback, wl_keyboard, wl_output, wl_pointer, wl_seat, wl_shm, wl_surface, wl_touch,
    },
    Connection, Dispatch, QueueHandle,
};
use wayland_protocols::wp::cursor_shape::v1::client::{
    wp_cursor_shape_device_v1::{self, Shape, WpCursorShapeDeviceV1},
    wp_cursor_shape_manager_v1::{self, WpCursorShapeManagerV1},
};
use wayland_protocols::wp::fractional_scale::v1::client::{
    wp_fractional_scale_manager_v1::{self, WpFractionalScaleManagerV1},
    wp_fractional_scale_v1::{self, WpFractionalScaleV1},
};
use wayland_protocols::wp::text_input::zv3::client::{
    zwp_text_input_manager_v3::{self, ZwpTextInputManagerV3},
    zwp_text_input_v3::{self, ChangeCause, ContentHint, ContentPurpose, ZwpTextInputV3},
};
use wayland_protocols::wp::viewporter::client::{
    wp_viewport::{self, WpViewport},
    wp_viewporter::{self, WpViewporter},
};
use wayland_protocols_wlr::foreign_toplevel::v1::client::{
    zwlr_foreign_toplevel_handle_v1::{self, ZwlrForeignToplevelHandleV1},
    zwlr_foreign_toplevel_manager_v1::{self, ZwlrForeignToplevelManagerV1},
};

const MAX_WIDTH: u32 = 16384;
const MAX_HEIGHT: u32 = 256;
const MAX_OUTPUT_PANELS: usize = 8;
const BTN_LEFT: u32 = 0x110;
const BTN_RIGHT: u32 = 0x111;
const BTN_MIDDLE: u32 = task_menu::BTN_MIDDLE;

fn luna_hover_target(hit: Option<Hit>) -> Option<Hit> {
    hit.filter(|target| matches!(target, Hit::Launcher | Hit::Task(_) | Hit::Action(_)))
}

#[derive(Debug, PartialEq, Eq)]
enum MenuSizeDecision {
    /// The configure matches the size we asked for.
    Accept,
    /// Our latest resize request has not been round-tripped yet, so this
    /// configure may have been queued before the compositor saw it.
    AwaitBarrier,
    /// The compositor has seen our request and still answers with another
    /// size: its configure is authoritative (layer-shell), adopt it.
    Adopt((u32, u32)),
}

/// Tracks one native menu layer's pending size request.
///
/// labwc sends a configure to every layer surface whenever any layer
/// surface commits, so several configures carrying the *old* size are
/// already queued to the client when it requests a bigger menu. Counting
/// mismatches (a previous attempt did) mistakes that burst for the
/// compositor refusing the size. Instead, every request is followed by a
/// `wl_display.sync` barrier: the compositor processes the request before
/// answering the sync, so every configure that arrives before the barrier
/// completes may predate the request, and the last one received before it
/// completes is the compositor's actual answer.
#[derive(Debug, Default)]
struct MenuResize {
    generation: u64,
    barrier: Option<u64>,
    /// Last mismatching size seen while the barrier was pending.
    last_offered: Option<(u32, u32)>,
}

impl MenuResize {
    /// A new size was requested; returns the barrier generation to wait for.
    fn begin(&mut self) -> u64 {
        self.generation += 1;
        self.barrier = Some(self.generation);
        self.last_offered = None;
        self.generation
    }

    fn on_configure(&mut self, expected: (u32, u32), offered: (u32, u32)) -> MenuSizeDecision {
        // A zero axis means "client's choice" in layer-shell: keep ours.
        let offered = (
            if offered.0 == 0 {
                expected.0
            } else {
                offered.0
            },
            if offered.1 == 0 {
                expected.1
            } else {
                offered.1
            },
        );
        if offered == expected {
            self.last_offered = None;
            MenuSizeDecision::Accept
        } else if self.barrier.is_some() {
            self.last_offered = Some(offered);
            MenuSizeDecision::AwaitBarrier
        } else {
            MenuSizeDecision::Adopt(offered)
        }
    }

    /// The barrier of `generation` completed. Returns the size to adopt when
    /// the compositor's final answer differed from the request. A barrier
    /// superseded by a newer request is ignored.
    fn barrier_done(&mut self, generation: u64) -> Option<(u32, u32)> {
        if self.barrier != Some(generation) {
            return None;
        }
        self.barrier = None;
        self.last_offered.take()
    }
}

struct MenuResizeBarrier {
    surface: wl_surface::WlSurface,
    generation: u64,
}

/// P2-5: XP Luna clock opens Date and Time Properties on a double-click within
/// 500 ms on the same panel, rather than opening a month panel on single click.
fn luna_clock_double_click(
    last: &mut Option<(Instant, Option<usize>)>,
    now: Instant,
    mirror: Option<usize>,
) -> bool {
    let double = last.is_some_and(|(when, prev)| {
        prev == mirror && now.saturating_duration_since(when) <= Duration::from_millis(500)
    });
    if double {
        *last = None;
        true
    } else {
        *last = Some((now, mirror));
        false
    }
}

fn clock_now(format: luna_clock::ClockFormat) -> String {
    luna_clock::format_time(Local::now().time(), format)
}

fn next_clock_timeout() -> Duration {
    let now = Local::now();
    let milliseconds =
        u64::from(60 - now.second()) * 1000 - u64::from(now.nanosecond() / 1_000_000);
    Duration::from_millis(milliseconds.max(50))
}

/// JSON panel geometry of one recipe at one logical output width (QA probe).
/// Each item reports the hit the real `recipe::hit` returns at the item's
/// centre, so "interactive" is what a pointer would actually reach.
fn print_layout(
    recipe_name: &str,
    width: &str,
    height: &str,
    tasks: &str,
) -> Result<String, Box<dyn Error>> {
    let width: u32 = width.parse().map_err(|_| "width must be an integer")?;
    let height: u32 = height.parse().map_err(|_| "height must be an integer")?;
    let tasks: usize = tasks.parse().map_err(|_| "tasks must be an integer")?;
    if !(1..=16_384).contains(&width) || !(1..=16_384).contains(&height) || tasks > 64 {
        return Err("width or task count out of range".into());
    }
    layout_report(&recipe::load(recipe_name)?, width, height, tasks)
}

fn layout_report(
    style: &recipe::PanelStyle,
    width: u32,
    height: u32,
    tasks: usize,
) -> Result<String, Box<dyn Error>> {
    let items: Vec<serde_json::Value> = recipe::layout(style, width, tasks)
        .iter()
        .map(|placed| {
            let centre = f64::from(placed.x) + f64::from(placed.width) / 2.0;
            let hit = recipe::hit(centre, width, tasks, 0, style);
            serde_json::json!({
                "widget": format!("{:?}", placed.widget),
                "x": placed.x,
                "width": placed.width,
                "interactive": hit.is_some(),
                "hit": hit.map(|value| format!("{value:?}")),
            })
        })
        .collect();
    // The same placement calls the live shell makes (all shortcuts visible).
    let visible = vec![true; style.desktop_icons.len()];
    let compact = style
        .compact
        .as_ref()
        .map_or(720, |(threshold, _)| *threshold);
    let (icon_places, widget_places) = match &style.composition {
        Some(composition) => desktop_layout::compose_visible(
            &style.desktop_icons,
            &visible,
            composition,
            width,
            height,
            style.top,
            style.height,
            compact,
        ),
        None => (
            desktop_layout::place_visible(
                &style.desktop_icons,
                &visible,
                width,
                height,
                style.top,
                style.height,
            ),
            Vec::new(),
        ),
    };
    let icons: Vec<serde_json::Value> = style
        .desktop_icons
        .iter()
        .zip(&icon_places)
        .map(|(icon, place)| {
            // The same fitting call the shortcut painter makes (plate = 100 px).
            let shown = fit_rice_text(&icon.label, 100, style);
            serde_json::json!({
                "label": icon.label,
                "label_shown": shown,
                "label_truncated": shown != icon.label,
                "label_ink_width": rice_text_width(&shown, style),
                "label_plate_width": 100,
                "action": icon.action,
                "x": place.map(|(x, _)| x),
                "y": place.map(|(_, y)| y),
                "width": recipe::ICON_WIDTH,
                "height": recipe::ICON_HEIGHT,
            })
        })
        .collect();
    let widgets: Vec<serde_json::Value> = style
        .composition
        .iter()
        .flat_map(|composition| &composition.widgets)
        .zip(&widget_places)
        .map(|(widget, place)| {
            serde_json::json!({
                "id": widget.id,
                "x": place.map(|(x, _)| x),
                "y": place.map(|(_, y)| y),
                "width": recipe::DESKTOP_WIDGET_WIDTH,
                "height": recipe::DESKTOP_WIDGET_HEIGHT,
            })
        })
        .collect();
    Ok(serde_json::json!({
        "layout_version": 2,
        "recipe": style.id,
        "logical_width": width,
        "logical_height": height,
        "panel_height": style.height,
        "top": style.top,
        "items": items,
        "icons": icons,
        "widgets": widgets,
    })
    .to_string())
}

fn main() -> Result<(), Box<dyn Error>> {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    // Explicit test entrypoint for CI and packagers; no Wayland connection.
    if matches!(arguments.as_slice(), [arg] if arg == "--version") {
        println!("riceplate-native 0.1.0 (experimental)");
        return Ok(());
    }
    if matches!(arguments.as_slice(), [arg] if arg == "--clear-luna-recents") {
        menu_recents::clear()?;
        println!("XP Luna recent applications cleared");
        return Ok(());
    }
    if let [flag, action] = arguments.as_slice() {
        if flag == "--desktop-command" {
            let request = luna_desktop_ipc::Request::parse(action)
                .ok_or("Unknown or unsafe desktop command")?;
            luna_desktop_ipc::send(request)?;
            return Ok(());
        }
    }
    if matches!(arguments.as_slice(), [arg] if arg == "--watch-outputs") {
        return output_watch::run();
    }
    if let [flag, recipe_name, width, height, tasks] = arguments.as_slice() {
        if flag == "--print-layout" {
            // Read-only geometry probe for visual QA: the real panel layout and
            // hit regions in logical pixels, no Wayland connection.
            println!("{}", print_layout(recipe_name, width, height, tasks)?);
            return Ok(());
        }
    }
    if matches!(arguments.as_slice(), [arg] if arg == "--help") {
        println!("Usage: riceplate-native [--recipe classic|chrome|/absolute/private.json [--preview-menu|--preview-calendar|--preview-osd|--preview-notifications|--preview-notification-detail|--preview-notifications-scroll]]\n       riceplate-native --watch-outputs (RiceBowl session only)\n       riceplate-native --print-layout RECIPE LOGICAL_WIDTH LOGICAL_HEIGHT TASKS (JSON geometry, no display)\n       riceplate-native --clear-luna-recents (clear private XP Luna app history)");
        return Ok(());
    }
    let (recipe_name, preview_menu, preview_calendar, preview_osd, preview_notifications,
         preview_notification_detail, preview_notifications_scroll) = match arguments.as_slice() {
        [] => ("classic", false, false, false, false, false, false),
        [flag, recipe] if flag == "--recipe" =>
            (recipe.as_str(), false, false, false, false, false, false),
        [flag, recipe, preview] if flag == "--recipe" && preview == "--preview-menu" =>
            (recipe.as_str(), true, false, false, false, false, false),
        [flag, recipe, preview] if flag == "--recipe" && preview == "--preview-calendar" =>
            (recipe.as_str(), false, true, false, false, false, false),
        [flag, recipe, preview] if flag == "--recipe" && preview == "--preview-osd" =>
            (recipe.as_str(), false, false, true, false, false, false),
        [flag, recipe, preview] if flag == "--recipe" && preview == "--preview-notifications" =>
            (recipe.as_str(), false, false, false, true, false, false),
        [flag, recipe, preview] if flag == "--recipe" && preview == "--preview-notification-detail" =>
            (recipe.as_str(), false, false, false, false, true, false),
        [flag, recipe, preview] if flag == "--recipe" && preview == "--preview-notifications-scroll" =>
            (recipe.as_str(), false, false, false, false, false, true),
        _ => {
            return Err(
                "Usage: riceplate-native [--recipe classic|chrome|/absolute/private.json [--preview-menu|--preview-calendar|--preview-osd|--preview-notifications|--preview-notification-detail|--preview-notifications-scroll]]".into(),
            )
        }
    };
    let mut recipe = recipe::load(recipe_name)?;
    // An inherited write-only pipe is the sole native shell readiness
    // channel. A compositor frame callback (not a timer or process poll)
    // authorizes the parent supervisor to commit the entire new rice.
    let ready_fd = match std::env::var("RICEBOWL_DE_READY_FD") {
        Ok(raw) => {
            if std::env::var("RICEBOWL_DE_SHELL_CHILD").as_deref() != Ok("1") {
                return Err(
                    "Native frame acknowledgement requires a RiceBowl-owned session".into(),
                );
            }
            let fd: i32 = raw
                .parse()
                .map_err(|_| "Invalid native frame pipe descriptor")?;
            if !(3..=65_535).contains(&fd) {
                return Err("Native frame pipe descriptor out of range".into());
            }
            // A numeric environment variable does not prove the descriptor
            // exists. Validate it before the unsafe ownership conversion.
            // For a production activation only our own supervisor supplies
            // the inherited FD through Popen(pass_fds=...).
            if unsafe { libc::fcntl(fd, libc::F_GETFD) } == -1 {
                return Err("Native frame pipe descriptor is not open".into());
            }
            // SAFETY: after F_GETFD, the private session supervisor has
            // transferred ownership of this live descriptor to the child.
            Some(std::fs::File::from(unsafe { OwnedFd::from_raw_fd(fd) }))
        }
        Err(std::env::VarError::NotPresent) => None,
        Err(_) => return Err("Invalid native frame descriptor environment".into()),
    };
    // Reading the owner-private setting is optional and confined to Luna.
    // Other rices always retain the exact existing 24-hour clock behavior.
    let mut clock_format = if recipe.id == "xp-luna-columns" {
        luna_clock::load()
    } else {
        luna_clock::ClockFormat::Hour24
    };
    let luna_options = if recipe.id == "xp-luna-columns" {
        luna_taskbar::load()
    } else {
        luna_taskbar::Options::default()
    };
    // P1-5: the layout indicator exists only in a Luna session that records a
    // real, switchable layout; it is injected into the layout here, before the
    // unfiltered copy below is taken, so Quick Launch toggles keep it.
    let keyboard = if recipe.id == "xp-luna-columns" {
        luna_keyboard::load()
    } else {
        None
    };
    if let Some(state) = keyboard.as_ref() {
        luna_taskbar::insert_keyboard_indicator(&mut recipe);
        recipe.keyboard_label = Some(luna_keyboard::label(&state.active));
    }
    // The unfiltered layout, so a live Quick Launch change can restore it.
    let full_layout = (recipe.sections.clone(), recipe.compact.clone());
    if recipe.id == "xp-luna-columns" && !luna_options.quick_launch {
        luna_taskbar::hide_quick_launch(&mut recipe);
    }
    if recipe.id == "xp-luna-columns"
        && recipe
            .sections
            .iter()
            .flatten()
            .any(|w| *w == Widget::Bluetooth)
        && !bluetooth::read().present()
    {
        // No adapter (or no BlueZ): the icon is hidden and reserves no space.
        for section in &mut recipe.sections {
            section.retain(|widget| *widget != Widget::Bluetooth);
        }
        if let Some((_, sections)) = recipe.compact.as_mut() {
            for section in sections {
                section.retain(|widget| *widget != Widget::Bluetooth);
            }
        }
    }
    if let Some(selection) = recipe.artwork.as_ref() {
        recipe.native_art = Some(style_art::load(selection, recipe.font_scale)?);
    }
    let icon_outputs = icon_positions::restore(&mut recipe).unwrap_or_else(|error| {
        eprintln!("RicePlate: ignored invalid saved desktop icon positions: {error}");
        icon_positions::OutputPositions::default()
    });
    let saved_menu_pins = recipe.menu.as_ref().map_or_else(Vec::new, |menu| {
        menu_pins::restore(&recipe.id, menu).unwrap_or_else(|error| {
            eprintln!("RicePlate: ignored invalid saved menu pins: {error}");
            Vec::new()
        })
    });
    let saved_menu_recents = menu_recents::restore(&recipe.id).unwrap_or_else(|error| {
        eprintln!("RicePlate: ignored invalid XP Luna recent applications: {error}");
        menu_recents::Frequency::default()
    });
    if (preview_menu
        || preview_notifications
        || preview_notification_detail
        || preview_notifications_scroll)
        && recipe.menu.is_none()
    {
        return Err("Native menu preview requires schema v4/v5".into());
    }
    let clock_present = recipe
        .sections
        .iter()
        .flatten()
        .any(|widget| *widget == Widget::Clock)
        || recipe.compact.as_ref().is_some_and(|(_, sections)| {
            sections
                .iter()
                .flatten()
                .any(|widget| *widget == Widget::Clock)
        });
    let status_present = |widget| {
        recipe.sections.iter().flatten().any(|&item| item == widget)
            || recipe
                .compact
                .as_ref()
                .is_some_and(|(_, sections)| sections.iter().flatten().any(|&item| item == widget))
    };
    // O-8: Luna's own network icon replaces nm-applet's duplicate SNI item.
    let hide_nm_applet =
        recipe.id == luna_popups::LUNA_RECIPE_ID && status_present(Widget::Network);
    let menu_controls: Vec<_> = recipe
        .menu
        .as_ref()
        .into_iter()
        .flat_map(|menu| menu.groups.iter())
        .flat_map(|group| group.actions.iter())
        .filter_map(|action| ControlAction::from_id(action))
        .collect();
    let has_notifications = recipe.menu.as_ref().is_some_and(|menu| {
        menu.groups
            .iter()
            .any(|group| group.actions.iter().any(|action| action == "notifications"))
    });
    let panel_controls: Vec<_> = recipe
        .actions
        .iter()
        .filter(|action| action.control)
        .filter_map(|action| ControlAction::from_id(&action.id))
        .collect();
    let desktop_controls: Vec<_> = recipe
        .composition
        .as_ref()
        .into_iter()
        .flat_map(|composition| composition.widgets.iter())
        .filter_map(|widget| match &widget.kind {
            recipe::DesktopWidgetKind::Action(action) => ControlAction::from_id(action),
            _ => None,
        })
        .collect();
    let desktop_network = recipe.composition.as_ref().is_some_and(|composition| {
        composition.widgets.iter().any(|widget| {
            matches!(
                &widget.kind,
                recipe::DesktopWidgetKind::System | recipe::DesktopWidgetKind::Network
            )
        })
    });
    let desktop_audio = recipe.composition.as_ref().is_some_and(|composition| {
        composition.widgets.iter().any(|widget| {
            matches!(
                &widget.kind,
                recipe::DesktopWidgetKind::System | recipe::DesktopWidgetKind::Audio
            )
        })
    });
    let poll_network = desktop_network
        || status_present(Widget::Network)
        || menu_controls.contains(&ControlAction::WifiToggle)
        || panel_controls.contains(&ControlAction::WifiToggle)
        || desktop_controls.contains(&ControlAction::WifiToggle);
    let desktop_bluetooth = recipe.composition.as_ref().is_some_and(|composition| {
        composition
            .widgets
            .iter()
            .any(|widget| matches!(&widget.kind, recipe::DesktopWidgetKind::Bluetooth))
    });
    let poll_bluetooth = desktop_bluetooth
        || status_present(Widget::Bluetooth)
        || menu_controls.contains(&ControlAction::BluetoothToggle)
        || panel_controls.contains(&ControlAction::BluetoothToggle)
        || desktop_controls.contains(&ControlAction::BluetoothToggle);
    // A native full desktop has volume OSD even when a rice omits the audio
    // indicator. Nested design previews retain the old opt-in behavior.
    let full_session = std::env::var("RICEBOWL_DE_NESTED").as_deref() != Ok("1");
    let poll_audio = preview_osd
        || full_session
        || desktop_audio
        || status_present(Widget::Audio)
        || menu_controls
            .iter()
            .chain(panel_controls.iter())
            .chain(desktop_controls.iter())
            .any(|action| {
                matches!(
                    action,
                    ControlAction::AudioMute | ControlAction::AudioUp | ControlAction::AudioDown
                )
            });
    let use_tray = status_present(Widget::Tray);
    if preview_calendar && !clock_present {
        return Err("Calendar preview requires a native clock widget".into());
    }
    // The file-backed XDG Desktop belongs only to a full session. Preview
    // captures and nested Creator compositors never inspect a user's files.
    let (file_desktop, file_snapshot) = if full_session {
        match desktop_layout::inventory::scan_current() {
            Ok((desktop_layout::inventory::DesktopLocation::Path(path), snapshot)) => {
                (Some(path), Some(snapshot))
            }
            Ok((desktop_layout::inventory::DesktopLocation::Disabled, snapshot)) => {
                (None, Some(snapshot))
            }
            Err(error) => {
                eprintln!("RicePlate: XDG Desktop inventory unavailable: {error}");
                (None, None)
            }
        }
    } else {
        (None, None)
    };
    let file_positions = if full_session {
        desktop_layout::file_state::FilePositions::default_path()
            .ok()
            .flatten()
            .and_then(|path| desktop_layout::file_state::FilePositions::load_at(&path).ok())
            .unwrap_or_default()
    } else {
        desktop_layout::file_state::FilePositions::default()
    };
    let file_watcher =
        file_desktop
            .as_ref()
            .and_then(|path| match desktop_layout::watcher::Watcher::new(path) {
                Ok(watcher) => Some(watcher),
                Err(error) => {
                    eprintln!("RicePlate: XDG Desktop watcher unavailable: {error}");
                    None
                }
            });
    let conn = Connection::connect_to_env()?;
    let (globals, event_queue) = registry_queue_init(&conn)?;
    let qh = event_queue.handle();
    let mut event_loop: EventLoop<RicePlate> = EventLoop::try_new()?;
    WaylandSource::new(conn.clone(), event_queue).insert(event_loop.handle())?;
    let compositor = CompositorState::bind(&globals, &qh)?;
    let layer_shell = LayerShell::bind(&globals, &qh)?;
    let shm = Shm::bind(&globals, &qh)?;
    let toplevel_manager: Option<ZwlrForeignToplevelManagerV1> = globals.bind(&qh, 1..=3, ()).ok();
    let text_input_manager: Option<ZwpTextInputManagerV3> = globals.bind(&qh, 1..=2, ()).ok();
    // LX4/P0-1: the native XP Luna shell (Start, taskbar, desktop, popups,
    // dialogs) renders at the preferred buffer scale; other rices stay 1:1.
    let start_native = recipe
        .menu
        .as_ref()
        .is_some_and(|menu| menu.start.is_some() && menu.palette.is_some());
    let fractional_manager: Option<WpFractionalScaleManagerV1> = start_native
        .then(|| globals.bind(&qh, 1..=1, ()).ok())
        .flatten();
    let viewporter: Option<WpViewporter> = start_native
        .then(|| globals.bind(&qh, 1..=1, ()).ok())
        .flatten();
    let cursor_shape_manager: Option<WpCursorShapeManagerV1> = globals.bind(&qh, 1..=1, ()).ok();
    // Core wl_data_device protocol: no clipboard helper process or data-control privilege.
    let clipboard_manager: Option<
        wayland_client::protocol::wl_data_device_manager::WlDataDeviceManager,
    > = globals.bind(&qh, 3..=3, ()).ok();
    if toplevel_manager.is_none() {
        eprintln!("RicePlate: compositor lacks wlr-foreign-toplevel-management; taskbar disabled");
    }
    // Honor Auto-hide from the first committed layer-shell frame; do not
    // briefly reserve 40 pixels until the pointer happens to leave.
    let initial_panel_height =
        luna_taskbar::panel_height(luna_options, luna_options.auto_hide, recipe.height);
    let initial_panel_collapsed = initial_panel_height < recipe.height;
    let layer = layer_shell.create_layer_surface(
        &qh,
        compositor.create_surface(&qh),
        Layer::Top,
        Some("riceplate-preview"),
        None,
    );
    let edge = if recipe.top {
        Anchor::TOP
    } else {
        Anchor::BOTTOM
    };
    layer.set_anchor(edge | Anchor::LEFT | Anchor::RIGHT);
    layer.set_size(0, initial_panel_height);
    layer.set_exclusive_zone(initial_panel_height as i32);
    layer.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
    layer.commit();

    // XP Luna only: one transparent Bottom-layer surface under the icons so a
    // click on empty desktop is a real event (rubber band, desktop menu). It
    // is created BEFORE the icons so they stack above it.
    let mut desktop_canvases = Vec::new();
    if recipe.id == "xp-luna-columns" {
        desktop_canvases.push(new_desktop_canvas(
            &layer_shell,
            &compositor,
            // With wp_fractional_scale_v1 the surface-scale registry owns the
            // surface's single wp_viewport (see present_desktop_canvas).
            viewporter.as_ref().filter(|_| fractional_manager.is_none()),
            &qh,
            None,
        ));
    }
    // One small Bottom-layer surface per icon.
    let mut icon_layers = Vec::new();
    for (recipe_index, icon) in recipe.desktop_icons.iter().enumerate() {
        let surface = layer_shell.create_layer_surface(
            &qh,
            compositor.create_surface(&qh),
            Layer::Bottom,
            Some("riceplate-desktop-icon"),
            None,
        );
        surface.set_anchor(Anchor::TOP | Anchor::LEFT);
        surface.set_size(recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
        surface.set_margin(icon.y as i32, 0, 0, icon.x as i32);
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        surface.commit();
        icon_layers.push(IconLayer {
            recipe_index,
            surface,
            pool: None,
            configured: false,
            output: None,
            bound_output: None,
            placed: Some((icon.x, icon.y)),
        });
    }
    // File surfaces are independent of the seven virtual recipe shortcuts.
    // Their hit regions remain bounded and start parked until output reflow.
    let mut file_layers = Vec::new();
    if let Some(snapshot) = file_snapshot.as_ref() {
        for entry in &snapshot.entries {
            file_layers.push(new_file_layer(
                &layer_shell,
                &compositor,
                &qh,
                entry.clone(),
                None,
            ));
        }
    }
    // Status/text widgets are input-transparent; explicitly action-bound
    // widgets alone own their bounded hit rectangle and on-demand keyboard focus.
    let mut widget_layers = Vec::new();
    if let Some(composition) = recipe.composition.as_ref() {
        let empty_input = Region::new(&compositor)?;
        for (recipe_index, widget) in composition.widgets.iter().enumerate() {
            let surface = layer_shell.create_layer_surface(
                &qh,
                compositor.create_surface(&qh),
                Layer::Bottom,
                Some("riceplate-desktop-widget"),
                None,
            );
            surface.set_anchor(Anchor::TOP | Anchor::LEFT);
            surface.set_size(recipe::DESKTOP_WIDGET_WIDTH, recipe::DESKTOP_WIDGET_HEIGHT);
            surface.set_margin(widget.y as i32, 0, 0, widget.x as i32);
            surface.set_exclusive_zone(-1);
            if matches!(&widget.kind, recipe::DesktopWidgetKind::Action(_)) {
                surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
            } else {
                surface.set_keyboard_interactivity(KeyboardInteractivity::None);
                surface
                    .wl_surface()
                    .set_input_region(Some(empty_input.wl_region()));
            }
            surface.commit();
            widget_layers.push(DesktopWidgetLayer {
                recipe_index,
                surface,
                pool: None,
                configured: false,
                output: None,
                bound_output: None,
                placed: Some((widget.x, widget.y)),
            });
        }
    }

    // The native start menu shares the validated schema-v4/v5 recipe and the
    // same process as the panel. When closed it is parked beyond the output,
    // not destroyed (a null buffer would invalidate its layer-shell role).
    let menu_layer = recipe.menu.as_ref().map(|_| {
        let surface = layer_shell.create_layer_surface(
            &qh,
            compositor.create_surface(&qh),
            Layer::Top,
            Some("riceplate-native-menu"),
            None,
        );
        surface.set_anchor(
            (if recipe.top {
                Anchor::TOP
            } else {
                Anchor::BOTTOM
            }) | Anchor::LEFT,
        );
        surface.set_size(native_menu::WIDTH, native_menu::HEIGHT);
        surface.set_margin(
            if recipe.top { recipe.height as i32 } else { 0 },
            0,
            if recipe.top { 0 } else { recipe.height as i32 },
            MAX_WIDTH as i32,
        );
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::None);
        surface.commit();
        MenuLayer {
            surface,
            pool: None,
            configured: false,
            resize: MenuResize::default(),
            output: None,
            size: (native_menu::WIDTH, native_menu::HEIGHT),
        }
    });
    let preview_secondary_menu = preview_menu
        && std::env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1")
        && std::env::var("RICEBOWL_DE_MENU_OUTPUT").as_deref() == Ok("secondary");

    // One owner-private calendar popup, idle and parked until the clock is used.
    let calendar_layer = clock_present.then(|| {
        let surface = layer_shell.create_layer_surface(
            &qh,
            compositor.create_surface(&qh),
            Layer::Top,
            Some("riceplate-native-calendar"),
            None,
        );
        surface.set_anchor(
            (if recipe.top {
                Anchor::TOP
            } else {
                Anchor::BOTTOM
            }) | Anchor::RIGHT,
        );
        surface.set_size(calendar::WIDTH, calendar::HEIGHT);
        surface.set_margin(
            if recipe.top { recipe.height as i32 } else { 0 },
            MAX_WIDTH as i32, // Park beyond the visible output while closed.
            if recipe.top { 0 } else { recipe.height as i32 },
            0,
        );
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::None);
        surface.commit();
        CalendarLayer {
            surface,
            pool: None,
            configured: false,
            output: None,
        }
    });
    // A single lazily painted Overlay surface belongs to RicePlate itself.
    // An EMPTY wl_region is essential: unlike a notification, an OSD must not
    // steal pointer/touch input from the window underneath it.
    let osd_layer = poll_audio
        .then(|| -> Result<OsdLayer, Box<dyn Error>> {
            let surface = layer_shell.create_layer_surface(
                &qh,
                compositor.create_surface(&qh),
                Layer::Overlay,
                Some("ricepop-audio-osd"),
                None,
            );
            surface.set_anchor(Anchor::TOP | Anchor::RIGHT);
            surface.set_size(osd::WIDTH, osd::HEIGHT);
            surface.set_margin(osd_top_margin(&recipe), MAX_WIDTH as i32, 0, 0);
            surface.set_exclusive_zone(-1);
            surface.set_keyboard_interactivity(KeyboardInteractivity::None);
            let empty_input = Region::new(&compositor)?;
            surface
                .wl_surface()
                .set_input_region(Some(empty_input.wl_region()));
            surface.commit();
            Ok(OsdLayer {
                surface,
                pool: None,
                configured: false,
            })
        })
        .transpose()?;
    let preview_secondary_calendar = preview_calendar
        && std::env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1")
        && std::env::var("RICEBOWL_DE_CALENDAR_OUTPUT").as_deref() == Ok("secondary");

    let tray_popup_layer = use_tray.then(|| {
        let surface = layer_shell.create_layer_surface(
            &qh,
            compositor.create_surface(&qh),
            luna_popups::tray_popup_layer(&recipe.id),
            Some("riceplate-native-tray-overflow"),
            None,
        );
        surface.set_anchor(
            (if recipe.top {
                Anchor::TOP
            } else {
                Anchor::BOTTOM
            }) | Anchor::RIGHT,
        );
        surface.set_size(tray::POPUP_WIDTH, tray::POPUP_HEIGHT);
        surface.set_margin(
            if recipe.top {
                recipe.height as i32 + 8
            } else {
                0
            },
            MAX_WIDTH as i32,
            if recipe.top {
                0
            } else {
                recipe.height as i32 + 8
            },
            0,
        );
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::None);
        surface.commit();
        TrayPopupLayer {
            surface,
            pool: None,
            configured: false,
            output: None,
        }
    });

    // Initial SNI connection is optional. If the private D-Bus host or its fd
    // cannot be opened, leave both unset and let the bounded reactor retry.
    // Waybar retains ownership of its own fallback tray.
    let (tray_host, tray_fd) = if use_tray {
        match open_native_sni() {
            Ok((host, fd)) => (Some(host), Some(fd)),
            Err(error) => {
                eprintln!("RicePlate: native SNI tray unavailable: {error}");
                (None, None)
            }
        }
    } else {
        (None, None)
    };

    let mut app = RicePlate {
        compositor,
        layer_shell,
        registry: RegistryState::new(&globals),
        outputs: OutputState::new(&globals, &qh),
        seats: SeatState::new(&globals, &qh),
        text_input_manager,
        native_ime: None,
        clipboard: native_clipboard::Clipboard::new(clipboard_manager),
        dnd: dnd_wayland::DropTarget::default(),
        shm,
        layer,
        mirrors: Vec::new(),
        icon_layers,
        file_layers,
        file_desktop,
        file_snapshot,
        file_positions,
        file_selection: desktop_layout::file_state::FileSelection::default(),
        file_watcher,
        file_pressed: None,
        file_drag: None,
        file_positions_dirty: false,
        file_last_click: None,
        clock_last_click: None,
        file_launches: Vec::new(),
        app_launches: Vec::new(),
        app_launch_fallbacks: std::collections::HashSet::new(),
        helper_launches: Vec::new(),
        file_last_reap: Instant::now(),
        external_launcher: external_launcher::ExternalLauncher::default(),
        desktop_keyboard_focus_layer: None,
        file_context: None,
        task_menu: None,
        task_menu_focused: false,
        loop_handle: event_loop.handle(),
        tooltip: None,
        tooltip_target: None,
        tooltip_timer: None,
        settings_pid: None,
        file_context_focused: false,
        file_dialog_target: None,
        drop_trash: None,
        desktop_keyboard_focus_lease: input_core::DesktopFocusLease::default(),
        widget_layers,
        menu_layer,
        menu_mirrors: Vec::new(),
        active_menu: None,
        preview_secondary_menu,
        calendar_layer,
        osd_layer,
        osd_state: osd::State::default(),
        audio_watcher: None,
        bluetooth_watcher: None,
        calendar_mirrors: Vec::new(),
        active_calendar: None,
        preview_secondary_calendar,
        menu_state: MenuState::with_pins_and_recents(saved_menu_pins, saved_menu_recents)
            .with_language(ui_language::Language::from_env()),
        start_fonts: None,
        start_font_logged: false,
        desktop_icon_pool: None,
        pending_start_outcome: None,
        start_pointer_consumed: false,
        notification_state: NotificationState::with_language(ui_language::Language::from_env()),
        notification_sender: None,
        power_sender: None,
        power_generation: 0,
        calendar_state: CalendarState::new(Local::now().date_naive()),
        calendar_focused: false,
        recipe: {
            let mut recipe = recipe;
            recipe.hide_battery = PowerStatus::current().hides_item();
            if recipe.hide_battery {
                eprintln!("RicePlate: no system battery; battery item hidden");
            }
            recipe
        },
        clock: clock_now(clock_format),
        power: PowerStatus::current(),
        system_status: SystemStatus::default(),
        control_pending: None,
        control_result: None,
        tray_host,
        tray_state: tray::State::default(),
        tray_popup_layer,
        tray_popup_mirrors: Vec::new(),
        active_tray_popup: None,
        tray_popup_state: tray::Popup::default(),
        tray_menu_state: tray::MenuPopup::default(),
        luna_status_widget: None,
        hide_nm_applet,
        luna_card: None,
        volume_writer: None,
        volume_requested: std::sync::Arc::new(std::sync::atomic::AtomicU16::new(0)),
        brightness_writer: None,
        backlight_listener: None,
        backlight_level: None,
        bluetooth_state: bluetooth::State::Loading,
        status_sender: None,
        tray_popup_focused: false,
        control_sender: None,
        pointer: None,
        cursor_shape_manager,
        cursor_shape_device: None,
        touch: None,
        touch_tracker: touch_input::Tracker::default(),
        touch_surface: None,
        auto_rotate: None,
        keyboard: None,
        focused_icon: None,
        keyboard_icon_surface: None,
        desktop_selection: desktop_selection::Selection::default(),
        selection_modifiers: Modifiers::default(),
        desktop_context: None,
        context_generation: 0,
        context_focused: false,
        luna_dialog: None,
        luna_dialog_focused: false,
        luna_dim: None,
        window_close: None,
        focused_widget: None,
        keyboard_widget_surface: None,
        pressed_widget: None,
        hovered_widget: None,
        focused_panel: None,
        focused_target: None,
        hovered_panel: None,
        pressed_panel: None,
        icon_drag: None,
        desktop_canvases,
        rubber_band: None,
        icon_position_dirty: false,
        icon_outputs,
        menu_focused: false,
        menu_focus_deadline: None,
        menu_focus_dismissed_at: None,
        seat_assignments: seat_routing::SeatAssignments::default(),
        primary_output: None,
        primary_output_seen: false,
        primary_output_handoff: output_handoff::PrimaryOutputHandoff::default(),
        toplevel_manager,
        surface_scales: surface_scale::SurfaceScales::new(
            start_native,
            fractional_manager.clone(),
            viewporter.clone(),
            qh.clone(),
        ),
        fractional_manager,
        viewporter,
        trace_window_events: std::env::var("RICEBOWL_DE_TRACE_WINDOWS").as_deref() == Ok("1"),
        trace_frames: std::env::var("RICEBOWL_DE_TRACE_FRAMES").as_deref() == Ok("1"),
        ready_fd,
        tasks: Vec::new(),
        show_desktop: window_lifecycle::ShowDesktop::default(),
        taskbar_actions: window_lifecycle::TaskbarWindowActions::default(),
        luna_options,
        layout_state: keyboard,
        luna_full_layout: full_layout,
        live_prefs: None,
        live_prefs_dirty: false,
        panel_collapsed: initial_panel_collapsed,
        panel_pointer_inside: false,
        task_offset: 0,
        // Refreshed when real task state is painted, not on mouse motion.
        cached_task_group_count: 0,
        pool: None,
        width: 0,
        height: 0,
        configured: false,
        closed: false,
        frame: FrameGate::default(),
        accessibility: None,
    };
    app.reload_touch_prefs();
    // The Start surface shares the shell's output-scale registry (like every
    // other surface); tracked from creation so its first paint already uses
    // the compositor's preference.
    if let Some(menu) = app.menu_layer.as_ref() {
        let (surface, size) = (menu.surface.wl_surface().clone(), menu.size);
        app.surface_scales.prepare(&surface, size);
    }
    if app.recipe.id == "xp-luna-columns" {
        app.arm_live_prefs(&event_loop.handle());
    }
    if let Some(watcher) = app.file_watcher.as_ref() {
        if let Err(error) = register_file_watch(&event_loop.handle(), watcher) {
            eprintln!("RicePlate: could not register XDG inotify fd: {error}");
            app.file_watcher = None;
        }
    }
    // The real login uses the legacy owner-private runtime socket. A nested
    // preview instead binds under its unique validated labwc config, so its
    // root-menu commands work without touching any full-login Luna session.
    let desktop_listener = if app.recipe.id == "xp-luna-columns" {
        match luna_desktop_ipc::bind() {
            Ok(listener) => Some(listener),
            Err(error) => {
                eprintln!("RicePlate: desktop context commands unavailable: {error}");
                None
            }
        }
    } else {
        None
    };
    if let Some(listener) = desktop_listener.as_ref() {
        let registered = listener.try_clone()?;
        let reader = listener.try_clone()?;
        let desktop_qh = qh.clone();
        event_loop.handle().insert_source(
            Generic::new(registered, Interest::READ, Mode::Level),
            move |_, _, app: &mut RicePlate| {
                loop {
                    match luna_desktop_ipc::receive_message(&reader) {
                        Ok(Some(luna_desktop_ipc::Message::Request(request))) => {
                            app.handle_luna_desktop_request(request, &desktop_qh)
                        }
                        Ok(Some(luna_desktop_ipc::Message::CloseWindows(reply))) => {
                            app.start_window_close(reply, &desktop_qh)
                        }
                        Ok(None) => break,
                        Err(error) => {
                            eprintln!("RicePlate: desktop context IPC closed: {error}");
                            return Ok(PostAction::Remove);
                        }
                    }
                }
                Ok(PostAction::Continue)
            },
        )?;
    }
    app.notification_state.configure_glyph_scale(
        if app
            .recipe
            .native_art
            .as_ref()
            .and_then(|art| art.font.as_ref())
            .is_some()
        {
            app.recipe.font_scale
        } else {
            1
        },
    );
    if preview_menu && !preview_secondary_menu {
        app.set_menu_visible(true, &qh);
    }
    if preview_notifications || preview_notification_detail || preview_notifications_scroll {
        // Real labwc/RicePlate surface with a fixed sample, entirely offline:
        // screenshots must not depend on or mutate the runner's Mako history.
        app.set_menu_visible(true, &qh);
        let sample = ricepop::Notice {
                id: 1, summary: "A message from RicePop".into(),
                app_name: "RiceBowl".into(),
                body: "Portable fonts are now shared by the native notification center, with readable wrapping and paging.".into(),
                urgency: "normal".into(),
                actions: vec![ricepop::Action { key: "open".into(), label: "Open message".into() }],
            };
        app.notification_state.show_preview(ricepop::Snapshot {
            owner_pid: None,
            active: if preview_notifications_scroll {
                // Visually distinct across pages: the framebuffer check must
                // detect actual changed rows, not just a trailing ID digit.
                [
                    ("New message from Alex", "Messages"),
                    ("Calendar meeting reminder", "Calendar"),
                    ("Download completed", "RiceField"),
                    ("System temperature warning", "Taskotto"),
                    ("Backup completed successfully", "Satella"),
                    ("Bluetooth headphones paired", "RiceSpice"),
                    ("Updates ready to install", "RiceBowl"),
                ]
                .into_iter()
                .enumerate()
                .map(|(index, (summary, app_name))| ricepop::Notice {
                    id: index as u32 + 1,
                    summary: summary.into(),
                    app_name: app_name.into(),
                    ..sample.clone()
                })
                .collect()
            } else {
                vec![sample]
            },
            history: Vec::new(),
        });
        if preview_notification_detail {
            app.notification_state.open_detail(0);
        }
        app.redraw_menu(&qh);
    }
    if preview_calendar && !preview_secondary_calendar {
        app.set_calendar_visible(true, &qh);
    }
    if preview_osd {
        // Deterministic, read-only native compositor proof. A production OSD
        // still comes exclusively from verified audio/brightness events; the
        // preview bypasses the 1.8s expiry only so CI can capture it reliably.
        app.osd_state.current = Some(osd::Notice {
            title: "Volume",
            value: "68%".into(),
            fill: Some(68),
            alert: false,
        });
        app.redraw_osd();
    }
    // Keep the native AT-SPI bridge entirely opt-in: the normal lightweight
    // panel never starts an accessibility D-Bus client or background executor.
    if std::env::var("RICEBOWL_DE_SCREEN_READER").as_deref() == Ok("1")
        && std::env::var("RICEBOWL_DE_NESTED").as_deref() != Ok("1")
    {
        let (sender, receiver) = channel::channel::<ActionRequest>();
        app.accessibility = Some(accessibility::Bridge::new(
            app.accessibility_model(),
            move |request| {
                let _ = sender.send(request);
            },
        ));
        let action_qh = qh.clone();
        event_loop
            .handle()
            .insert_source(receiver, move |event, _, app: &mut RicePlate| {
                if let channel::Event::Msg(request) = event {
                    app.handle_accessibility_action(&request, &action_qh);
                }
            })?;
    }
    if let Some(fd) = tray_fd {
        // Check the host before registering its duplicated fd. A connection
        // which already failed its initial read must not strand a Generic
        // watcher that could outlive the disconnected owner.
        if app.refresh_tray(&qh) {
            if let Err(error) = register_native_sni(&event_loop.handle(), fd, &qh) {
                // Tray loss must never abort the entire native desktop at
                // startup. Preserve the panel and retry the optional host.
                eprintln!("RicePlate: native SNI watcher unavailable: {error}");
                app.tray_host = None;
                app.tray_state = tray::State::default();
                app.set_tray_popup_visible(false, &qh);
                app.request_redraw(&qh);
            }
        }
    }
    let mut sni_retry = sni_recovery::Retry::new(use_tray, Instant::now());
    let mut audio_observer_sender = None;
    let mut audio_reconnect_after = Instant::now() + Duration::from_secs(5);
    let mut backlight = if full_session {
        brightness::Watcher::detect()
    } else {
        None
    };
    let mut next_backlight_check = Instant::now() + Duration::from_millis(800);
    app.backlight_level = backlight.as_ref().and_then(brightness::Watcher::level);
    if poll_network || poll_audio || poll_bluetooth {
        let (sender, receiver) = channel::channel::<StatusEvent>();
        app.status_sender = Some(sender.clone());
        // Zero-capacity rendezvous: repeated clicks cannot queue a burst of
        // Wi-Fi toggles while the hardware service is slow or unavailable.
        let (control_sender, controls) = mpsc::sync_channel::<ControlAction>(0);
        app.control_sender = Some(control_sender);
        let redraw_qh = qh.clone();
        event_loop
            .handle()
            .insert_source(receiver, move |event, _, app: &mut RicePlate| {
                if matches!(&event, channel::Event::Closed) {
                    revoke_status_owner(app, &redraw_qh);
                    return;
                }
                if let channel::Event::Msg(message) = event {
                    let control_completed = matches!(&message, StatusEvent::Control { .. });
                    let observed_audio = matches!(
                        &message,
                        StatusEvent::ObservedAudio(_) | StatusEvent::VolumeHeld(_)
                    );
                    let status = match message {
                        StatusEvent::Wifi(list) => {
                            app.apply_wifi_list(list, None);
                            return;
                        }
                        StatusEvent::WifiChanged {
                            connecting,
                            result,
                            list,
                        } => {
                            app.apply_wifi_list(list, Some((connecting, result)));
                            return;
                        }
                        StatusEvent::WifiNeedsPassword(ssid) => {
                            app.open_wifi_password_prompt(ssid);
                            return;
                        }
                        StatusEvent::State(status) => {
                            // A poll is not an announcement of a change.
                            app.osd_state.note_polled_audio(&status.audio);
                            status
                        }
                        StatusEvent::Sinks(list) => {
                            app.apply_sinks(list, None);
                            return;
                        }
                        StatusEvent::SinkChanged { result, list } => {
                            app.apply_sinks(list, Some(result));
                            return;
                        }
                        StatusEvent::Backlight(level) => {
                            app.apply_backlight(level);
                            return;
                        }
                        StatusEvent::BacklightWritten(ok) => {
                            app.backlight_written(ok);
                            return;
                        }
                        StatusEvent::Bluetooth { state, error } => {
                            app.apply_bluetooth(state, error);
                            return;
                        }
                        StatusEvent::Key(outcome) => {
                            app.apply_key(outcome);
                            return;
                        }
                        StatusEvent::WorkerStopped => {
                            revoke_status_owner(app, &redraw_qh);
                            return;
                        }
                        StatusEvent::VolumeHeld(observed) => {
                            app.osd_state.note_control_audio(&observed.audio);
                            if app.osd_state.dismiss_failure() {
                                app.hide_osd();
                            }
                            let mut updated = app.system_status.clone();
                            updated.audio = observed.audio;
                            updated.muted_level = observed.muted_level;
                            updated
                        }
                        StatusEvent::ObservedAudio(observed) => {
                            if app
                                .osd_state
                                .observe_external(&observed.audio, Instant::now())
                            {
                                app.redraw_osd();
                            }
                            let mut updated = app.system_status.clone();
                            updated.audio = observed.audio;
                            updated.muted_level = observed.muted_level;
                            updated
                        }
                        StatusEvent::Control {
                            action,
                            success,
                            state,
                        } => {
                            app.control_pending = None;
                            app.control_result = Some((action, success));
                            app.osd_state.note_control_audio(&state.audio);
                            app.menu_state.notice = Some(if success {
                                "Action applied"
                            } else {
                                "Unavailable or denied"
                            });
                            if app.osd_state.show(action, success, &state, Instant::now()) {
                                app.redraw_osd();
                            }
                            app.request_redraw(&redraw_qh);
                            app.redraw_widgets();
                            state
                        }
                    };
                    let status_changed = app.system_status != status;
                    let wifi_before = app.system_status.wifi;
                    if status_changed {
                        app.system_status = status;
                        app.request_redraw(&redraw_qh);
                        app.redraw_widgets();
                    }
                    if observed_audio {
                        app.settle_volume_override();
                    }
                    if app.system_status.wifi != wifi_before {
                        app.rescan_wifi_after_radio_change();
                    }
                    if status_changed || control_completed || observed_audio {
                        app.refresh_luna_status_menu();
                    }
                    // Commit the verified readback before painting the live menu.
                    // External radio/audio status changes must also refresh visible
                    // labels, even without a RicePlate-originated control action.
                    if (status_changed || control_completed) && app.menu_state.visible {
                        app.redraw_menu(&redraw_qh);
                    }
                }
            })?;
        if poll_audio && full_session {
            audio_observer_sender = Some(sender.clone());
            let observed = sender.clone();
            app.audio_watcher = system_status::AudioWatcher::start(move |audio| {
                observed.send(StatusEvent::ObservedAudio(audio)).is_ok()
            });
            if app.audio_watcher.is_none() {
                eprintln!("RicePop: pactl subscribe unavailable; external volume OSD disabled");
            }
        }
        if poll_bluetooth && full_session {
            let bt_events = sender.clone();
            app.bluetooth_watcher = system_status::BluetoothWatcher::start(move |state| {
                bt_events
                    .send(StatusEvent::Bluetooth { state, error: None })
                    .is_ok()
            });
        }
        if full_session {
            // Event-driven backlight: the kernel's uevents wake one sleeping
            // thread; without them (fixture or no netlink) the slow poll stays.
            if let Some(watcher) = brightness::Watcher::detect() {
                let watcher = std::sync::Mutex::new(watcher);
                let events = sender.clone();
                app.backlight_listener = brightness::UeventListener::start(move || {
                    let level = watcher.lock().ok().and_then(|mut w| w.changed());
                    if let Some(level) = level {
                        let _ = events.send(StatusEvent::Backlight(level));
                    }
                });
            }
        }
        // One sleeping worker, enabled only for rices using these widgets;
        // bounded subprocesses never block Wayland input or the frame loop.
        std::thread::spawn(move || {
            let _exit_notice = StatusWorkerExit(sender.clone());
            if sender
                .send(StatusEvent::State(SystemStatus::read(
                    poll_network,
                    poll_audio,
                    poll_bluetooth,
                )))
                .is_err()
            {
                return;
            }
            loop {
                match controls.recv_timeout(Duration::from_secs(30)) {
                    Ok(action) => {
                        let before = SystemStatus::read(poll_network, poll_audio, poll_bluetooth);
                        let applied = action.available(&before) && action.apply();
                        let state = SystemStatus::read(poll_network, poll_audio, poll_bluetooth);
                        let success = action.verified(&before, &state, applied);
                        if sender
                            .send(StatusEvent::Control {
                                action,
                                success,
                                state,
                            })
                            .is_err()
                        {
                            break;
                        }
                    }
                    Err(mpsc::RecvTimeoutError::Timeout) => {
                        if sender
                            .send(StatusEvent::State(SystemStatus::read(
                                poll_network,
                                poll_audio,
                                poll_bluetooth,
                            )))
                            .is_err()
                        {
                            break;
                        }
                    }
                    Err(mpsc::RecvTimeoutError::Disconnected) => break,
                }
            }
        });
    }
    if app
        .recipe
        .menu
        .as_ref()
        .is_some_and(|menu| menu.start.is_some())
    {
        let (sender, receiver) = channel::channel::<PowerEvent>();
        app.power_sender = Some(sender);
        event_loop
            .handle()
            .insert_source(receiver, move |event, _, app: &mut RicePlate| {
                if let channel::Event::Msg(event) = event {
                    app.handle_power_event(event);
                }
            })?;
    }
    if has_notifications {
        let (sender, receiver) =
            channel::channel::<(u64, Result<ricepop::Snapshot, &'static str>)>();
        let (request_sender, requests) = mpsc::sync_channel::<NotificationRequest>(1);
        app.notification_sender = Some(request_sender);
        let redraw_qh = qh.clone();
        event_loop
            .handle()
            .insert_source(receiver, move |event, _, app: &mut RicePlate| {
                if let channel::Event::Msg((revision, result)) = event {
                    if app.notification_state.update(revision, result) {
                        app.redraw_menu(&redraw_qh);
                    }
                }
            })?;
        // Only starts for a recipe with the native RicePop action. Sleeps on
        // requests; no background Mako polling or second notification owner.
        std::thread::spawn(move || {
            while let Ok(request) = requests.recv() {
                let revision = request.revision();
                if sender.send((revision, ricepop::run(&request))).is_err() {
                    break;
                }
            }
        });
    }
    while !app.closed {
        // Calloop sleeps on Wayland's fd and wakes at the next minute,
        // so the clock updates without any resident 1 Hz poll/frame loop.
        // RicePop's short refresh interval exists *only while its UI is open*.
        let osd_timeout = app.osd_state.timeout(Instant::now());
        let reconnect_timeout = (poll_audio && full_session)
            .then(|| audio_reconnect_after.saturating_duration_since(Instant::now()));
        let sni_timeout = sni_retry.timeout(app.tray_host.is_some(), Instant::now());
        let backlight_timeout = (backlight.is_some() && app.backlight_listener.is_none())
            .then(|| next_backlight_check.saturating_duration_since(Instant::now()));
        let timeout = [
            Some(next_clock_timeout()),
            osd_timeout,
            reconnect_timeout,
            sni_timeout,
            backlight_timeout,
            app.desktop_keyboard_focus_layer
                .as_ref()
                .map(|focus| focus.expires.saturating_duration_since(Instant::now())),
            // An unconfirmed 8px Exclusive surface must never outlive
            // the 1.5s lease acquisition deadline (the five-second
            // UI lifetime only applies after compositor confirmation).
            app.desktop_keyboard_focus_lease
                .pending_deadline()
                .map(|at| at.saturating_duration_since(Instant::now())),
            app.menu_focus_deadline
                .map(|at| at.saturating_duration_since(Instant::now())),
            app.primary_output_handoff
                .deadline()
                .map(|at| at.saturating_duration_since(Instant::now())),
            app.file_watcher
                .as_ref()
                .and_then(|w| w.next_deadline())
                .map(|at| at.saturating_duration_since(Instant::now())),
            app.touch_tracker
                .deadline()
                .map(|at| at.saturating_duration_since(Instant::now())),
            app.notification_state.refresh_timeout(Instant::now()),
            app.menu_state
                .hover_deadline()
                .map(|at| at.saturating_duration_since(Instant::now())),
            // Only while a Start-menu launch helper is pending: wake briefly
            // to learn whether it failed. Idle shells keep no poll.
            (!app.app_launches.is_empty() || !app.helper_launches.is_empty())
                .then_some(Duration::from_millis(250)),
            app.clipboard
                .paste_pending()
                .then_some(Duration::from_millis(16)),
            app.dnd.reading().then_some(Duration::from_millis(16)),
        ]
        .into_iter()
        .flatten()
        .min()
        .unwrap_or_else(next_clock_timeout);
        event_loop.dispatch(Some(timeout), &mut app)?;
        if app.live_prefs_dirty {
            app.live_prefs_dirty = false;
            clock_format = luna_clock::load();
            app.reload_keyboard_state();
            app.reload_touch_prefs();
            app.apply_luna_options(luna_taskbar::load(), clock_format, &qh);
        }
        app.process_touch_timer(&qh);
        app.process_clipboard_paste(&qh);
        app.process_dnd(&qh);
        app.process_menu_hover(&qh);
        app.escalate_menu_keyboard();
        // Only a genuinely unbound primary needs a mirror after the bounded
        // leave/enter handoff. Avoid creating and immediately destroying
        // focusable mirror panels during ordinary compositor reconfiguration.
        if app.primary_output_handoff.take_due(Instant::now()) && app.primary_output.is_none() {
            app.sync_mirrors(&qh);
        }
        app.reap_file_launches_if_due();
        app.reap_app_launches(&qh);
        app.reap_helper_launches();
        if let Err(error) = app.external_launcher.reap() {
            eprintln!("RicePlate: external launcher reap failed: {error}");
        }
        // A fatal D-Bus host error removes its Generic fd source. Reattach
        // both the host and its NEW owned fd only after the previous source
        // has returned PostAction::Remove; never reuse old menu/action IDs.
        if sni_retry.due(app.tray_host.is_some(), Instant::now()) {
            sni_retry.attempted(Instant::now());
            match open_native_sni() {
                Ok((host, fd)) => {
                    app.tray_host = Some(host);
                    // An immediately disconnected host is discarded before
                    // any fd source is installed. Never leak an orphan source
                    // across repeated failed reconnect attempts.
                    if app.refresh_tray(&qh) {
                        match register_native_sni(&event_loop.handle(), fd, &qh) {
                            Ok(()) => {
                                eprintln!("RicePlate: native SNI tray reconnected");
                                app.request_redraw(&qh);
                            }
                            Err(error) => {
                                eprintln!(
                                    "RicePlate: SNI watcher registration unavailable: {error}"
                                );
                                app.tray_host = None;
                                app.tray_state = tray::State::default();
                                app.set_tray_popup_visible(false, &qh);
                                app.request_redraw(&qh);
                            }
                        }
                    }
                }
                Err(error) => eprintln!("RicePlate: SNI reconnect deferred: {error}"),
            }
        }
        // Expire a still-pending keyboard lease independently of the longer
        // focused UI lifetime. Dropping the actual layer is essential: only
        // cancelling the lease could leave an unowned Exclusive input grab.
        if let Some(expires) = app
            .desktop_keyboard_focus_layer
            .as_ref()
            .map(|focus| focus.expires)
        {
            if app
                .desktop_keyboard_focus_lease
                .should_close_layer_at(expires, Instant::now())
            {
                app.close_desktop_keyboard_focus();
            }
        }
        // Calloop observes the inotify fd; a deadline exists only after a
        // kernel event. No resident desktop polling loop is introduced.
        if let Some(refresh) = app
            .file_watcher
            .as_mut()
            .and_then(|watcher| watcher.take_due(Instant::now()))
        {
            if refresh == desktop_layout::watcher::Refresh::RebuildWatch {
                // The old Generic fd source returned PostAction::Remove before
                // Watcher drops its original inotify descriptor.
                app.file_watcher = None;
            }
            app.refresh_file_desktop(&qh);
            if refresh == desktop_layout::watcher::Refresh::RebuildWatch {
                if let Some(path) = app.file_desktop.as_ref() {
                    if let Ok(watcher) = desktop_layout::watcher::Watcher::new(path) {
                        if let Err(error) = register_file_watch(&event_loop.handle(), &watcher) {
                            eprintln!("RicePlate: XDG inotify rearm refused: {error}");
                        } else {
                            app.file_watcher = Some(watcher);
                        }
                    }
                }
            }
        }
        if backlight.is_some()
            && app.backlight_listener.is_none()
            && Instant::now() >= next_backlight_check
        {
            if let Some(percent) = backlight.as_mut().and_then(brightness::Watcher::changed) {
                app.apply_backlight(percent);
            }
            next_backlight_check = Instant::now() + Duration::from_millis(800);
        }
        if poll_audio && full_session && Instant::now() >= audio_reconnect_after {
            if !app
                .audio_watcher
                .as_mut()
                .is_some_and(system_status::AudioWatcher::running)
            {
                app.audio_watcher.take();
                if let Some(sender) = audio_observer_sender.as_ref() {
                    let observed = sender.clone();
                    app.audio_watcher = system_status::AudioWatcher::start(move |audio| {
                        observed.send(StatusEvent::ObservedAudio(audio)).is_ok()
                    });
                }
                if app.audio_watcher.is_some() {
                    eprintln!("RicePop: volume observer reconnected");
                }
            }
            // No process spawning on every compositor frame, even when audio
            // has gone away. A silent 5s liveness check is sufficient.
            audio_reconnect_after = Instant::now() + Duration::from_secs(5);
        }
        if let Some(revision) = app.notification_state.begin_background(Instant::now()) {
            let queued = app.notification_sender.as_ref().is_some_and(|sender| {
                sender
                    .try_send(NotificationRequest::Refresh(revision))
                    .is_ok()
            });
            if !queued {
                app.notification_state
                    .update(revision, Err("RicePop worker busy"));
            }
        }
        // Expire first so the accessibility tree never announces a notice
        // that is no longer painted (no later event would resync it).
        if app.osd_state.expire(Instant::now()) {
            app.hide_osd();
        }
        if app.accessibility.is_some() {
            let model = app.accessibility_model();
            if let Some(bridge) = app.accessibility.as_mut() {
                bridge.sync(model);
            }
        }
        if app.live_prefs.is_none() && app.recipe.id == "xp-luna-columns" {
            // The private settings directory may be created after login.
            app.arm_live_prefs(&event_loop.handle());
            if app.live_prefs.is_some() {
                app.live_prefs_dirty = true;
            }
        }
        let current = clock_now(clock_format);
        if app.clock != current {
            app.clock = current;
            // The fixed sysfs power supply is read at most once per minute,
            // never on every pointer/frame event or from a resident helper.
            app.power = PowerStatus::current();
            let hide = app.power.hides_item();
            if hide != app.recipe.hide_battery && hide {
                eprintln!("RicePlate: no system battery; battery item hidden");
            }
            app.recipe.hide_battery = hide;
            app.request_redraw(&qh);
            app.redraw_widgets();
        }
        let today = Local::now().date_naive();
        if app.calendar_state.today != today {
            app.calendar_state.today = today;
            if app.calendar_state.visible {
                app.redraw_calendar(&qh);
            }
        }
    }
    app.save_icon_positions();
    // Drop all reactor registrations before the owned inotify descriptor.
    drop(event_loop);
    app.file_watcher = None;
    Ok(())
}

struct Task {
    handle: ZwlrForeignToplevelHandleV1,
    title: String,
    app_id: String,
    active: bool,
    minimized: bool,
    maximized: bool,
    ready: bool,
    /// Set by State, consumed by Done; metadata-only Done is not an ACK.
    state_seen: bool,
}

struct IconLayer {
    recipe_index: usize,
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    output: Option<wl_output::WlOutput>,
    bound_output: Option<wl_output::WlOutput>,
    placed: Option<(u32, u32)>,
}

struct FileIconLayer {
    entry: desktop_layout::inventory::Entry,
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    output: Option<wl_output::WlOutput>,
    bound_output: Option<wl_output::WlOutput>,
    placed: Option<(u32, u32)>,
}

/// Both real XDG files and XP's virtual shortcuts share ONE compositor-verified
/// short-lived focus lease. Target identity uses the actual wl_surface for
/// shortcut clones on different outputs, never an unstable recipe index.
#[derive(Clone)]
enum DesktopFocusTarget {
    File(desktop_layout::inventory::Key),
    Shortcut(wl_surface::WlSurface),
    // A panel gesture may acquire a temporary keyboard lease even when
    // labwc does not focus an OnDemand layer after clicking empty taskbar.
    Panel(wl_surface::WlSurface),
}

impl DesktopFocusTarget {
    fn kind(&self) -> input_core::DesktopFocusKind {
        match self {
            Self::File(_) => input_core::DesktopFocusKind::File,
            Self::Shortcut(_) => input_core::DesktopFocusKind::Shortcut,
            Self::Panel(_) => input_core::DesktopFocusKind::Panel,
        }
    }
}

/// Focus is granted only by a real wl_keyboard.enter after a user click.
/// This 8px overlay has a bounded hitbox and expires; no global grab exists.
struct DesktopKeyboardFocusLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    target: DesktopFocusTarget,
    expires: Instant,
    /// The expiry to restore when a panel lease's pointer leave turns out to
    /// be provisional (pointer back on the panel, or its capability removed).
    expiry_before_pointer_leave: Option<Instant>,
    typed: String,
    last_typed: Instant,
}

impl DesktopKeyboardFocusLayer {
    fn pointer_left_panel(&mut self, now: Instant) {
        if self.target.kind().releases_on_pointer_leave()
            && self.expiry_before_pointer_leave.is_none()
        {
            self.expiry_before_pointer_leave = Some(self.expires);
            self.expires = input_core::expiry_after_pointer_leave(self.expires, now);
        }
    }

    fn pointer_leave_was_provisional(&mut self) {
        if let Some(expires) = self.expiry_before_pointer_leave.take() {
            self.expires = expires;
        }
    }
}

struct DesktopWidgetLayer {
    recipe_index: usize,
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    output: Option<wl_output::WlOutput>,
    bound_output: Option<wl_output::WlOutput>,
    placed: Option<(u32, u32)>,
}

/// One transparent Bottom-layer surface per output (below every icon) that
/// receives clicks on the *empty* desktop. Its buffer stays untouched (zero)
/// except while a rubber band is drawn, so it costs no resident memory.
struct DesktopCanvasLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    bound_output: Option<wl_output::WlOutput>,
    size: (u32, u32),
    viewport: Option<WpViewport>,
}

/// Rubber-band gesture on the empty desktop. Always ends on release, Escape,
/// pointer-capability loss or output change; never a persistent grab.
struct RubberBand {
    canvas: usize,
    origin: (f64, f64),
    current: (f64, f64),
    active: bool,
    keep_before: bool,
    before: Vec<usize>,
}

struct IconDrag {
    index: usize,
    anchor: (f64, f64),
    started: (u32, u32),
    /// Where a moved Luna icon is drawn while held. It is NOT saved and takes
    /// no grid cell until the drop picks one.
    hover: (u32, u32),
    moved: bool,
    original_positions: icon_positions::OutputPositions,
}

/// An actual XDG file-icon move changes only presentation coordinates, never
/// filesystem paths. A snapshot is retained until the pointer releases so
/// hotplug, seat loss, save errors and invalid targets can restore the layout.
struct FileIconDrag {
    key: desktop_layout::inventory::Key,
    source_output: wl_output::WlOutput,
    anchor: (f64, f64),
    started: (u32, u32),
    /// The compositor's serial of the press that began this drag: the only
    /// thing that authorises a drag out to another application. 0 for a
    /// synthesized (touch) press, which never starts one.
    press_serial: u32,
    moved: bool,
    original_positions: desktop_layout::file_state::FilePositions,
}

/// P0-4: one close-all-windows request from `ricebowl de power`; the helper
/// waits on `reply` for the outcome.
struct WindowCloseJob {
    session: window_close::Session<ZwlrForeignToplevelHandleV1>,
    reply: std::path::PathBuf,
    timer: Option<RegistrationToken>,
}

struct LunaDialogLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    state: luna_dialog::State,
}

/// P2-3: the grey scrim under the Turn Off / Log Off dialog (`luna_dim`).
struct LunaDimLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    size: Option<(u32, u32)>,
    step: u8,
    timer: Option<RegistrationToken>,
}

/// P2-3 Run history file, under the XDG state directory.
fn run_history_path() -> Option<std::path::PathBuf> {
    luna_dialog::history_path(
        std::env::var_os("XDG_STATE_HOME").as_deref(),
        std::env::var_os("HOME").as_deref(),
    )
}

/// Remember one successfully started Run entry (most recent first).
fn remember_run_entry(entry: &str) {
    let Some(path) = run_history_path() else {
        return;
    };
    let mut history = luna_dialog::load_history(&path);
    if luna_dialog::push_history(&mut history, entry) {
        if let Err(error) = luna_dialog::save_history(&path, &history) {
            eprintln!("RicePlate: Run history not saved: {error}");
        }
    }
}

/// While the external chooser is open the Run dialog steps aside (bottom
/// layer, on-demand keyboard) so the chooser window is visible and typable;
/// it returns to the modal overlay afterwards.
fn set_run_dialog_browsing(surface: &LayerSurface, browsing: bool) {
    if let smithay_client_toolkit::shell::wlr_layer::SurfaceKind::Wlr(wlr) = surface.kind() {
        if wayland_client::Proxy::version(wlr) >= 2 {
            surface.set_layer(if browsing {
                Layer::Bottom
            } else {
                Layer::Overlay
            });
        }
    }
    surface.set_keyboard_interactivity(if browsing {
        KeyboardInteractivity::OnDemand
    } else {
        KeyboardInteractivity::Exclusive
    });
    surface.commit();
}

impl RicePlate {
    fn open_luna_dim(&mut self, output: &wl_output::WlOutput, qh: &QueueHandle<Self>) {
        self.close_luna_dim();
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-luna-dim"),
            Some(output),
        );
        surface.set_anchor(Anchor::TOP | Anchor::BOTTOM | Anchor::LEFT | Anchor::RIGHT);
        surface.set_size(0, 0);
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::None);
        // Never an input grab: the pointer passes through the scrim.
        if let Ok(region) = Region::new(&self.compositor) {
            surface
                .wl_surface()
                .set_input_region(Some(region.wl_region()));
        }
        surface.commit();
        self.luna_dim = Some(LunaDimLayer {
            surface,
            pool: None,
            size: None,
            step: 0,
            timer: None,
        });
    }

    fn close_luna_dim(&mut self) {
        if let Some(dim) = self.luna_dim.take() {
            if let Some(token) = dim.timer {
                self.loop_handle.remove(token);
            }
        }
    }

    fn configure_luna_dim(&mut self, size: (u32, u32)) {
        if size.0 == 0 || size.1 == 0 || size.0 > 16_384 || size.1 > 16_384 {
            self.close_luna_dim();
            return;
        }
        let Some(dim) = self.luna_dim.as_mut() else {
            return;
        };
        if dim.size != Some(size) || dim.pool.is_none() {
            match SlotPool::new((size.0 * size.1 * 4 * 2) as usize, &self.shm) {
                Ok(pool) => dim.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: screen fade unavailable: {error}");
                    self.close_luna_dim();
                    return;
                }
            }
            dim.size = Some(size);
        }
        if luna_dim::reduced_motion() {
            // Reduced motion: final opacity at once, no fade timer.
            dim.step = luna_dim::first_step(true);
        }
        let first = dim.timer.is_none() && dim.step == 0;
        self.redraw_luna_dim();
        if first {
            let timer = Timer::from_duration(luna_dim::STEP_DELAY);
            let token = self
                .loop_handle
                .insert_source(timer, |_, _, app: &mut RicePlate| {
                    let Some(dim) = app.luna_dim.as_mut() else {
                        return TimeoutAction::Drop;
                    };
                    let Some(step) = luna_dim::next_step(dim.step) else {
                        dim.timer = None;
                        return TimeoutAction::Drop;
                    };
                    dim.step = step;
                    let more = luna_dim::next_step(step).is_some();
                    if !more {
                        dim.timer = None;
                    }
                    app.redraw_luna_dim();
                    if more {
                        TimeoutAction::ToDuration(luna_dim::STEP_DELAY)
                    } else {
                        TimeoutAction::Drop
                    }
                })
                .ok();
            if let Some(dim) = self.luna_dim.as_mut() {
                dim.timer = token;
            }
        }
    }

    fn redraw_luna_dim(&mut self) {
        let Some(dim) = self.luna_dim.as_mut() else {
            return;
        };
        let (Some((w, h)), Some(pool)) = (dim.size, dim.pool.as_mut()) else {
            return;
        };
        let Ok((buffer, canvas)) =
            pool.create_buffer(w as i32, h as i32, (w * 4) as i32, wl_shm::Format::Argb8888)
        else {
            return;
        };
        raster::fill_rect_px(canvas, w, h, 0, 0, w, h, luna_dim::pixel(dim.step));
        let surface = dim.surface.wl_surface();
        surface.damage_buffer(0, 0, w as i32, h as i32);
        if buffer.attach_to(surface).is_ok() {
            dim.surface.commit();
        }
    }

    /// P2-3: Run's "Browse..." runs a real external chooser off-thread.
    fn browse_run(&mut self) {
        let generation = self.power_generation;
        let sender = self.power_sender.clone();
        let Some(dialog) = self
            .luna_dialog
            .as_mut()
            .filter(|dialog| dialog.state.kind == luna_dialog::Kind::Run)
        else {
            return;
        };
        if dialog.state.browse == luna_dialog::Browse::Running {
            return;
        }
        let tool = luna_dialog::find_chooser(std::env::var_os("PATH").as_deref());
        let (Some(tool), Some(sender)) = (tool, sender) else {
            dialog.state.browse = luna_dialog::Browse::Unavailable;
            dialog.state.notice = Some(luna_dialog::BROWSE_MISSING_NOTICE);
            self.redraw_luna_dialog();
            return;
        };
        let start = std::env::var("HOME")
            .ok()
            .filter(|home| home.starts_with('/'))
            .unwrap_or_else(|| "/".into());
        let argv = luna_dialog::chooser_argv(&tool, &start);
        let spawned = std::thread::Builder::new()
            .name("riceplate-browse".into())
            .spawn(move || {
                let output = Command::new(&tool)
                    .args(argv)
                    .stdin(Stdio::null())
                    .stderr(Stdio::null())
                    .output();
                let result = match output {
                    Ok(output) => {
                        luna_dialog::parse_chooser_output(output.status.success(), &output.stdout)
                    }
                    Err(_) => Err("The file chooser could not start"),
                };
                let _ = sender.send(PowerEvent::Browse(generation, result));
            });
        if spawned.is_err() {
            dialog.state.notice = Some("The file chooser could not start");
        } else {
            dialog.state.browse = luna_dialog::Browse::Running;
            dialog.state.notice = None;
            set_run_dialog_browsing(&dialog.surface, true);
        }
        self.redraw_luna_dialog();
    }

    fn finish_browse(&mut self, generation: u64, result: Result<Option<String>, &'static str>) {
        if generation != self.power_generation {
            return;
        }
        let Some(dialog) = self
            .luna_dialog
            .as_mut()
            .filter(|dialog| dialog.state.kind == luna_dialog::Kind::Run)
        else {
            return;
        };
        dialog.state.browse = luna_dialog::Browse::Ready;
        set_run_dialog_browsing(&dialog.surface, false);
        match result {
            Ok(Some(path)) => {
                dialog.state.insert_browsed(&path);
            }
            Ok(None) => {}
            Err(reason) => dialog.state.notice = Some(reason),
        }
        self.redraw_luna_dialog();
    }
}

/// The keyboard seat owns one text-input-v3 proxy for the exact focused
/// editable dialog or menu surface. Its associated text stays in memory.
struct NativeIme {
    seat: wl_seat::WlSeat,
    input: ZwpTextInputV3,
    focused_surface: Option<wl_surface::WlSurface>,
    enabled_surface: Option<wl_surface::WlSurface>,
    menu_view: Option<native_menu::View>,
    menu_query: String,
    menu_size: (u32, u32),
    committed_serial: u32,
    pending: native_ime::Pending,
    composing: bool,
    recent_commit: Option<native_ime::RecentCommit>,
}

impl NativeIme {
    fn accept_done(&mut self, pending: &native_ime::Pending, composing: bool) {
        self.composing = composing;
        if let Some(text) = pending.commit.as_ref().filter(|text| !text.is_empty()) {
            self.recent_commit = Some(native_ime::RecentCommit {
                at: Instant::now(),
                text: text.clone(),
            });
        } else if pending.preedit.is_some() {
            self.recent_commit = None;
        }
    }
}

/// LX5: taskbar-button context menu (Minimize/Restore, Close).
/// One hover tooltip (Start, clock). Pointer-transparent, dropped on leave.
struct TooltipLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    text: String,
    size: (u32, u32),
}

struct TaskMenuLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    handle: ZwlrForeignToplevelHandleV1,
    state: task_menu::WindowState,
    selected: usize,
    hovered: Option<usize>,
    pressed: Option<usize>,
}

struct FileContextLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    entry: desktop_layout::inventory::Key,
    kind: desktop_layout::inventory::Kind,
    selected: desktop_file_menu::Item,
    hovered: Option<desktop_file_menu::Item>,
    pressed: Option<desktop_file_menu::Item>,
    properties: Option<desktop_layout::actions::Properties>,
    back_hovered: bool,
    back_pressed: bool,
    notice: Option<&'static str>,
}

#[derive(Clone)]
struct FileContextVisual {
    kind: desktop_layout::inventory::Kind,
    selected: desktop_file_menu::Item,
    hovered: Option<desktop_file_menu::Item>,
    properties: Option<desktop_layout::actions::Properties>,
    back_hovered: bool,
    notice: Option<&'static str>,
}

struct DesktopContextLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    icon_index: usize,
    /// Empty-desktop menu (no shortcut): same rows, Luna desktop commands.
    root: bool,
    selected: DesktopContextAction,
    hovered: Option<DesktopContextAction>,
    pressed: Option<DesktopContextAction>,
    /// XP structure of the empty-desktop menu (parents, flyouts, focus).
    root_menu: desktop_context::RootMenu,
    root_pressed: Option<desktop_context::Focus>,
    can_move: bool,
    can_reset: bool,
    properties: bool,
    back_hovered: bool,
    back_pressed: bool,
}

struct MenuLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    resize: MenuResize,
    output: Option<wl_output::WlOutput>,
    size: (u32, u32),
}

impl MenuLayer {
    /// Request a new layer size and open a `wl_display.sync` barrier so
    /// configures queued before the compositor saw it are not mistaken for
    /// its answer (see `MenuResize`).
    fn request_size(&mut self, size: (u32, u32), qh: &QueueHandle<RicePlate>) {
        self.size = size;
        self.configured = false;
        self.pool = None;
        self.surface.set_size(size.0, size.1);
        self.surface.commit();
        let generation = self.resize.begin();
        let surface = self.surface.wl_surface().clone();
        if let Some(backend) = wayland_client::Proxy::backend(&surface).upgrade() {
            let _ = Connection::from_backend(backend).display().sync(
                qh,
                MenuResizeBarrier {
                    surface,
                    generation,
                },
            );
        } else {
            // No connection to round-trip on: nothing can be queued.
            self.resize.barrier = None;
        }
    }
}

struct CalendarLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    output: Option<wl_output::WlOutput>,
}

struct OsdLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
}

struct TrayPopupLayer {
    surface: LayerSurface,
    pool: Option<SlotPool>,
    configured: bool,
    output: Option<wl_output::WlOutput>,
}

fn osd_top_margin(recipe: &PanelStyle) -> i32 {
    if recipe.top {
        recipe.height as i32 + 16
    } else {
        16
    }
}

struct PanelMirror {
    output: wl_output::WlOutput,
    surface: LayerSurface,
    pool: Option<SlotPool>,
    width: u32,
    height: u32,
    configured: bool,
    frame: FrameGate,
    task_offset: usize,
}

struct RicePlate {
    compositor: CompositorState,
    layer_shell: LayerShell,
    registry: RegistryState,
    outputs: OutputState,
    seats: SeatState,
    shm: Shm,
    // Optional compositor-owned text-input-v3 (one editor on one keyboard seat).
    text_input_manager: Option<ZwpTextInputManagerV3>,
    native_ime: Option<NativeIme>,
    clipboard: native_clipboard::Clipboard,
    /// Drag-and-drop onto the desktop canvas; independent of the clipboard.
    dnd: dnd_wayland::DropTarget,
    layer: LayerSurface,
    mirrors: Vec<PanelMirror>,
    icon_layers: Vec<IconLayer>,
    file_layers: Vec<FileIconLayer>,
    file_desktop: Option<std::path::PathBuf>,
    file_snapshot: Option<desktop_layout::inventory::Snapshot>,
    file_positions: desktop_layout::file_state::FilePositions,
    file_selection: desktop_layout::file_state::FileSelection,
    file_watcher: Option<desktop_layout::watcher::Watcher>,
    file_pressed: Option<desktop_layout::inventory::Key>,
    file_drag: Option<FileIconDrag>,
    file_positions_dirty: bool,
    file_last_click: Option<(desktop_layout::inventory::Key, Instant, (f64, f64))>,
    /// P2-5: XP Luna clock opens Date and Time on double-click (no flat calendar on single click).
    clock_last_click: Option<(Instant, Option<usize>)>,
    file_launches: Vec<std::process::Child>,
    /// `gio launch` helpers for Start-menu applications, keyed by action ID so
    /// a failed start can be reported and removed from optimistic recents.
    app_launches: Vec<(String, std::process::Child)>,
    app_launch_fallbacks: std::collections::HashSet<String>,
    /// Fixed-argv helpers whose failure is shown to the user through the
    /// transient notice surface (see `WatchedLaunch`).
    helper_launches: Vec<WatchedLaunch>,
    file_last_reap: Instant,
    external_launcher: external_launcher::ExternalLauncher,
    desktop_keyboard_focus_layer: Option<DesktopKeyboardFocusLayer>,
    file_context: Option<FileContextLayer>,
    file_context_focused: bool,
    task_menu: Option<TaskMenuLayer>,
    task_menu_focused: bool,
    loop_handle: LoopHandle<'static, RicePlate>,
    tooltip: Option<TooltipLayer>,
    tooltip_target: Option<panel_tooltip::Target>,
    tooltip_timer: Option<RegistrationToken>,
    /// pid of the Luna settings window we started (single window per login).
    settings_pid: Option<u32>,
    file_dialog_target: Option<desktop_layout::inventory::Key>,
    /// Files another application dropped on the Recycle Bin, waiting on the
    /// same separate confirmation dialog the Desktop's own Trash uses.
    drop_trash: Option<Vec<std::path::PathBuf>>,
    desktop_keyboard_focus_lease:
        input_core::DesktopFocusLease<wl_seat::WlSeat, wl_output::WlOutput, wl_surface::WlSurface>,
    widget_layers: Vec<DesktopWidgetLayer>,
    menu_layer: Option<MenuLayer>,
    menu_mirrors: Vec<MenuLayer>,
    active_menu: Option<wl_surface::WlSurface>,
    preview_secondary_menu: bool,
    calendar_layer: Option<CalendarLayer>,
    osd_layer: Option<OsdLayer>,
    osd_state: osd::State,
    audio_watcher: Option<system_status::AudioWatcher>,
    bluetooth_watcher: Option<system_status::BluetoothWatcher>,
    calendar_mirrors: Vec<CalendarLayer>,
    active_calendar: Option<wl_surface::WlSurface>,
    preview_secondary_calendar: bool,
    menu_state: MenuState,
    /// LX4: a Start pointer event resolved to an action run after its redraw.
    pending_start_outcome: Option<native_menu::StartOutcome>,
    start_pointer_consumed: bool,
    /// LX4 Start faces (Tahoma if installed), loaded on the first Start paint.
    start_fonts: Option<start_fonts::StartFonts>,
    start_font_logged: bool,
    desktop_icon_pool: Option<SlotPool>,
    notification_state: NotificationState,
    notification_sender: Option<mpsc::SyncSender<NotificationRequest>>,
    /// LX3 Turn Off / Log Off results. Created only for a v13 Start menu; a
    /// short-lived thread per explicit request, never a resident worker.
    power_sender: Option<channel::Sender<PowerEvent>>,
    power_generation: u64,
    calendar_state: CalendarState,
    calendar_focused: bool,
    recipe: PanelStyle,
    clock: String,
    power: PowerStatus,
    system_status: SystemStatus,
    control_pending: Option<ControlAction>,
    control_result: Option<(ControlAction, bool)>,
    tray_host: Option<status_notifier::Host>,
    tray_state: tray::State,
    tray_popup_layer: Option<TrayPopupLayer>,
    tray_popup_mirrors: Vec<TrayPopupLayer>,
    active_tray_popup: Option<wl_surface::WlSurface>,
    tray_popup_state: tray::Popup,
    tray_menu_state: tray::MenuPopup,
    luna_status_widget: Option<Widget>,
    /// O-8: Luna's own network icon is present, so nm-applet's SNI is hidden.
    hide_nm_applet: bool,
    luna_card: Option<luna_popups::CardState>,
    volume_writer: Option<luna_popups::VolumeWriter>,
    /// Newest value the slider asked for; the writer thread verifies the read-back against it.
    volume_requested: std::sync::Arc<std::sync::atomic::AtomicU16>,
    brightness_writer: Option<luna_popups::VolumeWriter>,
    /// Kernel backlight uevents (no polling); `None` keeps the slow fixture poll.
    backlight_listener: Option<brightness::UeventListener>,
    backlight_level: Option<u16>,
    bluetooth_state: bluetooth::State,
    status_sender: Option<channel::Sender<StatusEvent>>,
    tray_popup_focused: bool,
    control_sender: Option<mpsc::SyncSender<ControlAction>>,
    pointer: Option<wl_pointer::WlPointer>,
    cursor_shape_manager: Option<WpCursorShapeManagerV1>,
    cursor_shape_device: Option<WpCursorShapeDeviceV1>,
    touch: Option<wl_touch::WlTouch>,
    touch_tracker: touch_input::Tracker,
    touch_surface: Option<wl_surface::WlSurface>,
    auto_rotate: Option<auto_rotate::Worker>,
    keyboard: Option<wl_keyboard::WlKeyboard>,
    focused_icon: Option<usize>,
    keyboard_icon_surface: Option<wl_surface::WlSurface>,
    desktop_selection: desktop_selection::Selection,
    selection_modifiers: Modifiers,
    desktop_context: Option<DesktopContextLayer>,
    // Invalidates pending AT-SPI actions when menus reopen or change views.
    context_generation: u64,
    context_focused: bool,
    luna_dialog: Option<LunaDialogLayer>,
    luna_dialog_focused: bool,
    /// P2-3: grey scrim under the Turn Off / Log Off dialog.
    luna_dim: Option<LunaDimLayer>,
    /// P0-4: the running close-all-windows request, if any.
    window_close: Option<WindowCloseJob>,
    focused_widget: Option<usize>,
    keyboard_widget_surface: Option<wl_surface::WlSurface>,
    pressed_widget: Option<usize>,
    hovered_widget: Option<usize>,
    focused_panel: Option<wl_surface::WlSurface>,
    focused_target: Option<KeyboardTarget>,
    // The only interactive taskbar cosmetics, scoped to the originating
    // layer surface so moving between outputs cannot leak hover highlights.
    hovered_panel: Option<(wl_surface::WlSurface, Hit)>,
    pressed_panel: Option<(wl_surface::WlSurface, Hit)>,
    icon_drag: Option<IconDrag>,
    desktop_canvases: Vec<DesktopCanvasLayer>,
    rubber_band: Option<RubberBand>,
    icon_position_dirty: bool,
    icon_outputs: icon_positions::OutputPositions,
    menu_focused: bool,
    /// Keyboard-opened Start menu: when to check that the compositor gave it
    /// the keyboard (see `input_core::menu_needs_exclusive_keyboard`).
    menu_focus_deadline: Option<Instant>,
    /// When a compositor `wl_keyboard.leave` last closed the Start menu: the
    /// pointer press right behind it is the closing click, not a toggle (see
    /// `input_core::press_ends_focus_dismissal`).
    menu_focus_dismissed_at: Option<Instant>,
    seat_assignments: seat_routing::SeatAssignments<wl_seat::WlSeat>,
    primary_output: Option<wl_output::WlOutput>,
    primary_output_seen: bool,
    primary_output_handoff: output_handoff::PrimaryOutputHandoff,
    toplevel_manager: Option<ZwlrForeignToplevelManagerV1>,
    fractional_manager: Option<WpFractionalScaleManagerV1>,
    viewporter: Option<WpViewporter>,
    /// P0-1: per-surface preferred buffer scale for every other shell surface.
    surface_scales: surface_scale::SurfaceScales<RicePlate>,
    trace_window_events: bool,
    trace_frames: bool,
    ready_fd: Option<std::fs::File>,
    tasks: Vec<Task>,
    // Only windows actually minimized by Show Desktop are restored.
    show_desktop: window_lifecycle::ShowDesktop<ZwlrForeignToplevelHandleV1>,
    taskbar_actions: window_lifecycle::TaskbarWindowActions<ZwlrForeignToplevelHandleV1>,
    luna_options: luna_taskbar::Options,
    /// Session layout state behind the taskbar indicator (P1-5).
    layout_state: Option<luna_keyboard::State>,
    /// P1-4: the loaded (unfiltered) layout, an inotify watch on the private
    /// settings directory and whether a watched file changed since last handled.
    luna_full_layout: luna_taskbar::FullLayout,
    live_prefs: Option<luna_live_prefs::Watch>,
    live_prefs_dirty: bool,
    panel_collapsed: bool,
    // Actual compositor pointer focus, not a timer or guessed screen coordinates.
    panel_pointer_inside: bool,
    task_offset: usize,
    cached_task_group_count: usize,
    pool: Option<SlotPool>,
    width: u32,
    height: u32,
    configured: bool,
    closed: bool,
    frame: FrameGate,
    accessibility: Option<accessibility::Bridge>,
}

fn new_file_layer(
    shell: &LayerShell,
    compositor: &CompositorState,
    qh: &QueueHandle<RicePlate>,
    entry: desktop_layout::inventory::Entry,
    output: Option<&wl_output::WlOutput>,
) -> FileIconLayer {
    let surface = shell.create_layer_surface(
        qh,
        compositor.create_surface(qh),
        Layer::Bottom,
        Some("riceplate-xdg-file"),
        output,
    );
    surface.set_anchor(Anchor::TOP | Anchor::LEFT);
    surface.set_size(recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
    surface.set_margin(MAX_WIDTH as i32, 0, 0, MAX_WIDTH as i32);
    surface.set_exclusive_zone(-1);
    surface.set_keyboard_interactivity(KeyboardInteractivity::None);
    surface.commit();
    FileIconLayer {
        entry,
        surface,
        pool: None,
        configured: false,
        output: output.cloned(),
        bound_output: output.cloned(),
        placed: None,
    }
}

// Dropping Child without wait leaks zombies for short-lived Gio launchers.
// Long-running RiceField windows remain tracked and are only polled on normal
// event-loop wakes (no idle spin or dedicated reaper thread).
fn reap_finished_file_openers(children: &mut Vec<std::process::Child>) {
    children.retain_mut(|child| match child.try_wait() {
        Ok(Some(_)) => false,
        Ok(None) => true,
        Err(error) => {
            eprintln!("RicePlate: could not reap desktop file opener: {error}");
            false
        }
    });
}

/// Reaps finished launch helpers and returns `(action, reason)` for every one
/// that did not exit successfully. Still-running helpers stay in the list.
fn reap_finished_app_launches(
    launches: &mut Vec<(String, std::process::Child)>,
) -> Vec<(String, String)> {
    let mut failed = Vec::new();
    launches.retain_mut(|(action, child)| match child.try_wait() {
        Ok(Some(status)) if status.success() => false,
        Ok(Some(status)) => {
            failed.push((action.clone(), status.to_string()));
            false
        }
        Ok(None) => true,
        Err(error) => {
            failed.push((action.clone(), format!("could not reap helper: {error}")));
            false
        }
    });
    failed
}

/// A fixed-argv helper started for a user gesture whose failure must reach the
/// user (the control that started it has usually closed by then). The child is
/// still reaped by the same bounded, event-loop-driven check as every other
/// helper; there is no thread and no timer while none is pending.
/// One `ricebowl de power` answer, tagged with the dialog generation that
/// asked so a stale answer never updates a newer dialog.
enum PowerEvent {
    Query(u64, Result<luna_dialog::Power, &'static str>),
    Action(u64, Result<(), &'static str>),
    /// P2-3: the Run dialog's external file chooser finished.
    Browse(u64, Result<Option<String>, &'static str>),
}

struct WatchedLaunch {
    failure: osd::Failure,
    started: Instant,
    /// `None`: a finite operation (trash) that is watched until it exits.
    /// `Some(window)`: only an exit inside the window is a failure; a helper
    /// that is still running afterwards (a settings window) is handed to the
    /// silent reaper so a long-lived window never keeps the loop waking.
    window: Option<Duration>,
    child: std::process::Child,
}

/// How long an early exit of a long-lived helper (settings, terminal) counts
/// as a failed start.
const HELPER_START_WINDOW: Duration = Duration::from_secs(5);

/// Reap finished watched helpers. Returns the failure of every one that did
/// not exit successfully. A helper that outlived its watch window moves to
/// `background` (silent reaping); a still-running one stays watched.
fn reap_watched_launches(
    launches: &mut Vec<WatchedLaunch>,
    now: Instant,
    background: &mut Vec<std::process::Child>,
) -> Vec<osd::Failure> {
    let mut failed = Vec::new();
    for mut launch in std::mem::take(launches) {
        match launch.child.try_wait() {
            Ok(Some(status)) if status.success() => {}
            Ok(Some(status)) => {
                eprintln!(
                    "RicePlate: helper for {:?} exited unsuccessfully: {status}",
                    launch.failure
                );
                failed.push(launch.failure);
            }
            Ok(None)
                if launch.window.is_some_and(|window| {
                    now.saturating_duration_since(launch.started) >= window
                }) =>
            {
                background.push(launch.child);
            }
            Ok(None) => launches.push(launch),
            Err(error) => {
                eprintln!("RicePlate: could not reap helper: {error}");
                failed.push(launch.failure);
            }
        }
    }
    failed
}

#[cfg(test)]
mod file_opener_lifecycle_tests {
    use super::*;

    #[test]
    fn failed_app_launch_helper_is_reported_and_successful_one_is_not() {
        let mut launches = vec![
            (
                "desktop:ok.desktop".to_owned(),
                Command::new("true").spawn().expect("true"),
            ),
            (
                "desktop:bad.desktop".to_owned(),
                Command::new("false").spawn().expect("false"),
            ),
            (
                "desktop:slow.desktop".to_owned(),
                Command::new("sleep").arg("5").spawn().expect("sleep"),
            ),
        ];
        let mut failed = Vec::new();
        for _ in 0..200 {
            failed.extend(reap_finished_app_launches(&mut launches));
            if launches.len() == 1 {
                break;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        assert_eq!(failed.len(), 1, "{failed:?}");
        assert_eq!(failed[0].0, "desktop:bad.desktop");
        assert_eq!(launches.len(), 1, "a still-running helper stays pending");
        assert_eq!(launches[0].0, "desktop:slow.desktop");
        let (_, mut child) = launches.remove(0);
        child.kill().unwrap();
        child.wait().unwrap();
    }

    fn watched(
        failure: osd::Failure,
        window: Option<Duration>,
        mut command: Command,
        started: Instant,
    ) -> WatchedLaunch {
        WatchedLaunch {
            failure,
            started,
            window,
            child: command.spawn().expect("spawn helper"),
        }
    }

    #[test]
    fn failed_watched_helper_is_reported_once_and_successful_or_running_ones_are_not() {
        let now = Instant::now();
        let mut slow = Command::new("sleep");
        slow.arg("5");
        let mut launches = vec![
            watched(
                osd::Failure::Settings,
                Some(HELPER_START_WINDOW),
                Command::new("true"),
                now,
            ),
            watched(osd::Failure::Trash, None, Command::new("false"), now),
            watched(osd::Failure::Command, Some(HELPER_START_WINDOW), slow, now),
        ];
        let mut background = Vec::new();
        let mut failed = Vec::new();
        for _ in 0..200 {
            failed.extend(reap_watched_launches(
                &mut launches,
                Instant::now(),
                &mut background,
            ));
            if launches.len() == 1 {
                break;
            }
            std::thread::sleep(Duration::from_millis(5));
        }
        assert_eq!(
            failed,
            vec![osd::Failure::Trash],
            "only the failed helper is reported"
        );
        assert_eq!(launches.len(), 1, "a running helper stays watched");
        // A later pass must not report the same failure again.
        assert!(reap_watched_launches(&mut launches, Instant::now(), &mut background).is_empty());
        // Past its window a still-running helper goes to the silent reaper
        // and no longer keeps the event loop waking.
        let later = now + HELPER_START_WINDOW;
        assert!(reap_watched_launches(&mut launches, later, &mut background).is_empty());
        assert!(launches.is_empty());
        assert_eq!(background.len(), 1);
        let mut child = background.remove(0);
        child.kill().unwrap();
        child.wait().unwrap();
    }

    #[test]
    fn a_finite_watched_operation_stays_watched_however_long_it_runs() {
        let now = Instant::now();
        let mut slow = Command::new("sleep");
        slow.arg("5");
        let mut launches = vec![watched(osd::Failure::Trash, None, slow, now)];
        let mut background = Vec::new();
        let far = now + Duration::from_secs(3600);
        assert!(reap_watched_launches(&mut launches, far, &mut background).is_empty());
        assert_eq!(
            launches.len(),
            1,
            "a trash in flight must keep refusing a second one"
        );
        assert!(background.is_empty());
        launches[0].child.kill().unwrap();
        launches[0].child.wait().unwrap();
    }

    #[test]
    fn finished_gio_style_launchers_do_not_accumulate_zombies() {
        let child = Command::new("true").spawn().expect("coreutils true");
        let mut children = vec![child];
        for _ in 0..100 {
            reap_finished_file_openers(&mut children);
            if children.is_empty() {
                return;
            }
            std::thread::sleep(Duration::from_millis(2));
        }
        panic!("completed child was never reaped");
    }
}

/// Own the D-Bus connection and a distinct fd registered with calloop. A
/// reconnect must never inherit the previous (disconnected) watcher source.
fn open_native_sni() -> Result<(status_notifier::Host, OwnedFd), Box<dyn Error>> {
    let host = status_notifier::Host::new()?;
    let fd = host.as_fd().try_clone_to_owned()?;
    Ok((host, fd))
}

fn register_native_sni(
    handle: &LoopHandle<'_, RicePlate>,
    fd: OwnedFd,
    qh: &QueueHandle<RicePlate>,
) -> Result<(), Box<dyn Error>> {
    let redraw_qh = qh.clone();
    handle.insert_source(
        Generic::new(fd, Interest::READ, Mode::Level),
        move |_, _, app: &mut RicePlate| {
            Ok(if app.refresh_tray(&redraw_qh) {
                PostAction::Continue
            } else {
                PostAction::Remove
            })
        },
    )?;
    Ok(())
}

fn register_file_watch(
    handle: &LoopHandle<'_, RicePlate>,
    watcher: &desktop_layout::watcher::Watcher,
) -> Result<(), Box<dyn Error>> {
    // Generic owns an independent duplicate. The original stays with Watcher.
    let raw = unsafe { libc::dup(watcher.fd()) };
    if raw < 0 {
        return Err(std::io::Error::last_os_error().into());
    }
    let fd = unsafe { OwnedFd::from_raw_fd(raw) };
    handle.insert_source(
        Generic::new(fd, Interest::READ, Mode::Level),
        |_, _, app: &mut RicePlate| {
            let action = match app.file_watcher.as_mut() {
                Some(watcher) => {
                    if let Err(error) = watcher.read_ready(Instant::now()) {
                        eprintln!("RicePlate: XDG inotify read failed: {error}");
                    }
                    if watcher.invalidated() {
                        PostAction::Remove
                    } else {
                        PostAction::Continue
                    }
                }
                None => PostAction::Remove,
            };
            Ok(action)
        },
    )?;
    Ok(())
}

impl RicePlate {
    // In compositor-only CI this previously exposed only "released", leaving
    // output reflow, keyboard-owner transition and pointer lifecycle failures
    // indistinguishable. Capture exact *source* callsite when explicit trace is
    // enabled; never log input text, user paths or private seat identifiers.
    #[track_caller]
    fn close_desktop_keyboard_focus(&mut self) {
        if let Some(layer) = self.desktop_keyboard_focus_layer.as_ref() {
            if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
                let caller = std::panic::Location::caller();
                match layer.target {
                    DesktopFocusTarget::File(_) => eprintln!(
                        "RicePlate: XDG file keyboard focus released at {}:{}",
                        caller.file(),
                        caller.line()
                    ),
                    DesktopFocusTarget::Shortcut(_) => eprintln!(
                        "RicePlate: Luna shortcut keyboard focus released at {}:{}",
                        caller.file(),
                        caller.line()
                    ),
                    DesktopFocusTarget::Panel(_) => eprintln!(
                        "RicePlate: panel keyboard focus released at {}:{}",
                        caller.file(),
                        caller.line()
                    ),
                }
            }
        }
        self.desktop_keyboard_focus_lease.cancel();
        // The compositor drops this 8px Exclusive surface on dismissal; no
        // background input-grab layer survives an app transition or timeout.
        self.desktop_keyboard_focus_layer = None;
    }

    fn begin_desktop_keyboard_focus(
        &mut self,
        position: (u32, u32),
        output: wl_output::WlOutput,
        target: DesktopFocusTarget,
        qh: &QueueHandle<Self>,
    ) {
        // Only a pointer gesture from the actual owning seat can request
        // focus. A separate virtual keyboard is never allowed to synthesize
        // pointer authority; it must wait for wl_keyboard.enter on this seat.
        let seat = match self.seat_assignments.focus_seat_for_pointer_gesture() {
            Ok(seat) => seat.clone(),
            Err(reason) => {
                if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
                    eprintln!("RicePlate: desktop focus refused: {reason:?}");
                }
                return;
            }
        };
        let Some((width, height)) = self.logical_output_size(&output) else {
            return;
        };
        // Place the on-demand panel focus witness away from the taskbar and
        // away from the pointer gesture. It is always only 8x8 and expires.
        let (x, y) = if matches!(&target, DesktopFocusTarget::Panel(_)) {
            (
                width.saturating_sub(8),
                if self.recipe.top {
                    height.saturating_sub(8)
                } else {
                    0
                },
            )
        } else {
            (
                position
                    .0
                    .saturating_add(recipe::ICON_WIDTH + 4)
                    .min(width.saturating_sub(8)),
                position.1.min(height.saturating_sub(8)),
            )
        };
        self.close_desktop_keyboard_focus();
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-desktop-keyboard-focus"),
            Some(&output),
        );
        surface.set_anchor(Anchor::TOP | Anchor::LEFT);
        surface.set_size(8, 8);
        surface.set_margin(y as i32, 0, 0, x as i32);
        surface.set_exclusive_zone(-1);
        // Do not map an Exclusive keyboard surface unless the same-seat
        // lease accepted THIS exact wl_surface. request() silently discarded
        // ReusedSurface/GenerationExhausted errors and could leave an
        // unowned overlay intercepting input without dispatch authorization.
        if let Err(reason) = self.desktop_keyboard_focus_lease.request_at(
            input_core::DesktopFocusIntent::PointerSelection,
            seat,
            output,
            surface.wl_surface().clone(),
            Instant::now(),
        ) {
            if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
                eprintln!("RicePlate: refusing unowned desktop keyboard focus: {reason:?}");
            }
            return; // The never-committed surface cannot steal application focus.
        }
        // Exclusive is used ONLY for this accepted adjacent 8x8 target;
        // original Bottom icons remain OnDemand/None. No full-screen grab.
        surface.set_keyboard_interactivity(KeyboardInteractivity::Exclusive);
        let source = match target {
            DesktopFocusTarget::File(_) => "XDG file",
            DesktopFocusTarget::Shortcut(_) => "Luna shortcut",
            DesktopFocusTarget::Panel(_) => "panel",
        };
        self.desktop_keyboard_focus_layer = Some(DesktopKeyboardFocusLayer {
            surface,
            pool: None,
            configured: false,
            target,
            expires: Instant::now() + Duration::from_secs(5),
            expiry_before_pointer_leave: None,
            typed: String::new(),
            last_typed: Instant::now(),
        });
        self.desktop_keyboard_focus_layer
            .as_ref()
            .unwrap()
            .surface
            .commit();
        if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
            eprintln!("RicePlate: {source} focus surface requested x={x} y={y}");
        }
    }

    fn open_file_keyboard_focus(&mut self, index: usize, qh: &QueueHandle<Self>) {
        let Some(layer) = self.file_layers.get(index) else {
            return;
        };
        let Some(position) = layer.placed else {
            return;
        };
        let key = layer.entry.key.clone();
        let Some(output) = layer
            .bound_output
            .as_ref()
            .or(layer.output.as_ref())
            .or(self.primary_output.as_ref())
            .cloned()
        else {
            return;
        };
        self.begin_desktop_keyboard_focus(position, output, DesktopFocusTarget::File(key), qh);
    }

    fn can_reuse_shortcut_keyboard_focus(&self, index: usize) -> bool {
        let Some(icon) = self.icon_layers.get(index) else {
            return false;
        };
        let Some(focus) = self.desktop_keyboard_focus_layer.as_ref() else {
            return false;
        };
        let DesktopFocusTarget::Shortcut(current) = &focus.target else {
            return false;
        };
        if current != icon.surface.wl_surface() || Instant::now() >= focus.expires {
            return false;
        }
        // The pointer action must belong to the SAME compositor seat and
        // output as the prior request. Reuse never grants pending input or
        // extends its timeout; real wl_keyboard.enter remains indispensable.
        let Ok(seat) = self.seat_assignments.focus_seat_for_pointer_gesture() else {
            return false;
        };
        let Some(output) = icon
            .bound_output
            .as_ref()
            .or(icon.output.as_ref())
            .or(self.primary_output.as_ref())
        else {
            return false;
        };
        let pending_is_live = self
            .desktop_keyboard_focus_lease
            .pending_deadline()
            .is_none_or(|deadline| Instant::now() < deadline);
        pending_is_live
            && self.desktop_keyboard_focus_lease.matches_live_request(
                seat,
                output,
                focus.surface.wl_surface(),
            )
    }

    fn open_shortcut_keyboard_focus(&mut self, index: usize, qh: &QueueHandle<Self>) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        if self.can_reuse_shortcut_keyboard_focus(index) {
            if self.desktop_keyboard_focus_lease.phase() == input_core::DesktopFocusPhase::Confirmed
                && std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1")
            {
                eprintln!("RicePlate: preserved compositor-confirmed Luna shortcut keyboard focus");
            }
            return;
        }
        let Some(layer) = self.icon_layers.get(index) else {
            return;
        };
        let Some(position) = layer.placed else {
            return;
        };
        let target = layer.surface.wl_surface().clone();
        let Some(output) = layer
            .bound_output
            .as_ref()
            .or(layer.output.as_ref())
            .or(self.primary_output.as_ref())
            .cloned()
        else {
            return;
        };
        self.begin_desktop_keyboard_focus(
            position,
            output,
            DesktopFocusTarget::Shortcut(target),
            qh,
        );
    }

    fn redraw_desktop_keyboard_focus(&mut self) {
        let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() else {
            return;
        };
        if !layer.configured {
            return;
        };
        let Some(pool) = layer.pool.as_mut() else {
            return;
        };
        let logical = (FOCUS_MARKER, FOCUS_MARKER);
        let plan = self
            .surface_scales
            .prepare(layer.surface.wl_surface(), logical);
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(buffer) => buffer,
            Err(error) => {
                eprintln!("RicePlate: deferring busy keyboard focus surface: {error}");
                return;
            }
        };
        if std::env::var_os("RICEBOWL_DE_TRACE_SCALE").is_some() {
            eprintln!(
                "RicePlate: keyboard focus marker at {}/120, buffer {}x{}",
                plan.scale120, plan.buffer.0, plan.buffer.1
            );
        }
        paint_keyboard_focus_marker(canvas, plan.scale120);
        let surface = layer.surface.wl_surface();
        self.surface_scales.apply(surface, logical, plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: keyboard focus surface attach refused: {error}");
            self.close_desktop_keyboard_focus();
            return;
        }
        layer.surface.commit();
    }

    /// Only compositor-placed file icons on the output of the confirmed
    /// temporary keyboard lease are legal navigation/activation targets.
    /// A removed/hotplugged output yields no peers and revokes stale focus.
    fn focused_visible_file_indices(&self) -> Vec<usize> {
        let Some(output) = self.desktop_keyboard_focus_lease.active_output() else {
            return Vec::new();
        };
        self.file_layers
            .iter()
            .enumerate()
            .filter_map(|(index, file)| {
                shortcut_focus::focus_output_matches(
                    Some(output),
                    file.bound_output.as_ref(),
                    file.output.as_ref(),
                    self.primary_output.as_ref(),
                    file.placed.is_some(),
                )
                .then_some(index)
            })
            .collect()
    }

    fn dispatch_desktop_keyboard_focus(
        &mut self,
        event: &KeyEvent,
        qh: &QueueHandle<Self>,
    ) -> bool {
        // The compositor-confirmed active overlay owns its keyboard events.
        // A stale desktop lease must not swallow Run, Rename, menus or
        // notification inputs before their own event handlers can process them.
        if self.luna_dialog_focused
            || self.file_context_focused
            || self.task_menu_focused
            || self.context_focused
            || self.menu_focused
            || self.calendar_focused
            || self.tray_popup_focused
        {
            return false;
        }
        let Some(layer) = self.desktop_keyboard_focus_layer.as_ref() else {
            return false;
        };
        let Some(seat) = self.seat_assignments.keyboard_owner() else {
            return false;
        };
        if !self
            .desktop_keyboard_focus_lease
            .can_dispatch(seat, layer.surface.wl_surface())
        {
            return false;
        }
        let selected = match &layer.target {
            DesktopFocusTarget::File(key) => key.clone(),
            DesktopFocusTarget::Shortcut(surface) => {
                return self.dispatch_shortcut_keyboard_focus(surface.clone(), event, qh)
            }
            DesktopFocusTarget::Panel(panel) => {
                // Never route an old lease into a freshly switched rice or
                // another output. The exact keyboard seat and temporary
                // wl_surface have already been checked above.
                let panel = panel.clone();
                let owner = if self.layer.wl_surface() == &panel {
                    self.primary_output.as_ref()
                } else {
                    self.mirrors
                        .iter()
                        .find(|mirror| mirror.surface.wl_surface() == &panel)
                        .map(|mirror| &mirror.output)
                };
                if self.panel_geometry(&panel).is_none()
                    || owner != self.desktop_keyboard_focus_lease.active_output()
                {
                    self.close_desktop_keyboard_focus();
                    return true;
                }
                // Only the compositor-confirmed temporary layer owns these
                // keys. A Tab starting from no selection chooses Launcher,
                // even if a different window was active before the gesture.
                // Escape on the panel also dismisses a visible failure notice.
                // The notice itself never takes keyboard focus away from where
                // the failure happened.
                if event.keysym == Keysym::Escape && self.osd_state.dismiss_failure() {
                    self.hide_osd();
                }
                let previous = self.focused_panel.replace(panel.clone());
                self.handle_panel_key(event.keysym, qh);
                if self.focused_panel.as_ref() == Some(&panel) {
                    self.focused_panel = previous;
                }
                // Do not hold keyboard focus while opening a launcher,
                // application, or another modal surface.
                if matches!(
                    event.keysym,
                    Keysym::Escape
                        | Keysym::Return
                        | Keysym::KP_Enter
                        | Keysym::space
                        | Keysym::Menu
                ) {
                    self.close_desktop_keyboard_focus();
                }
                return true;
            }
        };
        let peers = self.focused_visible_file_indices();
        if !peers
            .iter()
            .any(|&index| self.file_layers[index].entry.key == selected)
        {
            // The icon was removed, hidden or moved to another output after
            // the compositor granted the 8px keyboard focus overlay.
            self.close_desktop_keyboard_focus();
            return true;
        }
        match event.keysym {
            Keysym::Escape => self.close_desktop_keyboard_focus(),
            Keysym::F2 => {
                self.close_desktop_keyboard_focus();
                self.open_file_modal(&selected, luna_dialog::Kind::FileRename, qh);
            }
            Keysym::Delete => {
                self.close_desktop_keyboard_focus();
                self.open_file_modal(&selected, luna_dialog::Kind::FileTrash, qh);
            }
            Keysym::Menu => {
                self.close_desktop_keyboard_focus();
                if let Some(index) = shortcut_focus::visible_file_index(
                    peers
                        .iter()
                        .map(|&index| (index, &self.file_layers[index].entry.key)),
                    &selected,
                ) {
                    self.open_file_context(index, (52.0, 42.0), qh);
                }
            }
            Keysym::F10 if self.selection_modifiers.shift => {
                self.close_desktop_keyboard_focus();
                if let Some(index) = shortcut_focus::visible_file_index(
                    peers
                        .iter()
                        .map(|&index| (index, &self.file_layers[index].entry.key)),
                    &selected,
                ) {
                    self.open_file_context(index, (52.0, 42.0), qh);
                }
            }
            Keysym::Return | Keysym::KP_Enter => {
                self.close_desktop_keyboard_focus();
                self.activate_file_icon(&selected);
            }
            Keysym::Up | Keysym::Down | Keysym::Left | Keysym::Right => {
                let visible_entries: Vec<_> = peers
                    .iter()
                    .map(|&index| self.file_layers[index].entry.clone())
                    .collect();
                let visible: Vec<_> = visible_entries
                    .iter()
                    .map(|entry| entry.key.clone())
                    .collect();
                let backwards = matches!(event.keysym, Keysym::Up | Keysym::Left);
                let Some(key) = shortcut_focus::next_visible_file(&visible, &selected, backwards)
                else {
                    self.close_desktop_keyboard_focus();
                    return true;
                };
                if let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() {
                    layer.target = DesktopFocusTarget::File(key.clone());
                    layer.expires = Instant::now() + Duration::from_secs(5);
                }
                // This key arrived through the same-seat wl_keyboard lease.
                // Shift extends the output-local selection; plain arrows
                // replace it. The file engine owns both pointer and keyboard.
                let mode = if self.selection_modifiers.shift {
                    desktop_layout::file_state::ChooseMode::Range
                } else {
                    desktop_layout::file_state::ChooseMode::Replace
                };
                self.file_selection.choose(&key, mode, &visible_entries);
                for index in 0..self.file_layers.len() {
                    self.redraw_file_icon(index);
                }
            }
            _ => {
                if self.selection_modifiers.ctrl || self.selection_modifiers.alt {
                    return true;
                }
                let Some(character) = event
                    .utf8
                    .as_ref()
                    .filter(|text| shortcut_focus::is_single_grapheme_input(text))
                else {
                    return true;
                };
                let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() else {
                    return true;
                };
                if layer.last_typed.elapsed() > Duration::from_secs(1) {
                    layer.typed.clear();
                }
                if !shortcut_focus::append_grapheme_input(&mut layer.typed, character) {
                    return true;
                }
                layer.last_typed = Instant::now();
                layer.expires = Instant::now() + Duration::from_secs(5);
                let needle = layer.typed.clone();
                if let Some(key) = peers
                    .iter()
                    .map(|&index| &self.file_layers[index].entry)
                    .find(|item| shortcut_focus::label_has_grapheme_prefix(&needle, &item.label))
                    .map(|item| item.key.clone())
                {
                    self.file_selection.select(&key, false);
                    if let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() {
                        layer.target = DesktopFocusTarget::File(key);
                    }
                    for index in 0..self.file_layers.len() {
                        self.redraw_file_icon(index);
                    }
                }
            }
        }
        true
    }

    /// Executed only when the *same-seat, same-surface* compositor lease is
    /// already confirmed by wl_keyboard.enter in dispatch_desktop_keyboard_focus.
    fn dispatch_shortcut_keyboard_focus(
        &mut self,
        target: wl_surface::WlSurface,
        event: &KeyEvent,
        qh: &QueueHandle<Self>,
    ) -> bool {
        let confirmed = self.desktop_keyboard_focus_lease.active_output();
        let Some(index) = self.icon_layers.iter().position(|icon| {
            icon.surface.wl_surface() == &target
                && shortcut_focus::focus_output_matches(
                    confirmed,
                    icon.bound_output.as_ref(),
                    icon.output.as_ref(),
                    self.primary_output.as_ref(),
                    icon.placed.is_some(),
                )
        }) else {
            self.close_desktop_keyboard_focus();
            return true;
        };
        match event.keysym {
            Keysym::Escape => {
                if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
                    eprintln!("RicePlate: Luna shortcut keyboard focus canceled by Escape");
                }
                self.close_desktop_keyboard_focus();
                self.clear_luna_selection();
            }
            Keysym::Return | Keysym::KP_Enter | Keysym::space if !self.selection_modifiers.ctrl => {
                let action = self.recipe.desktop_icons[self.icon_layers[index].recipe_index]
                    .action
                    .clone();
                self.close_desktop_keyboard_focus();
                self.activate_action(&action, qh);
            }
            Keysym::Menu => {
                self.close_desktop_keyboard_focus();
                self.open_desktop_context(index, (52.0, 42.0), qh);
            }
            Keysym::F10 if self.selection_modifiers.shift => {
                self.close_desktop_keyboard_focus();
                self.open_desktop_context(index, (52.0, 42.0), qh);
            }
            Keysym::a | Keysym::A if self.selection_modifiers.ctrl => {
                self.select_all_luna_icons(index);
            }
            Keysym::Tab
            | Keysym::ISO_Left_Tab
            | Keysym::Left
            | Keysym::Right
            | Keysym::Up
            | Keysym::Down => {
                let backwards = matches!(
                    event.keysym,
                    Keysym::ISO_Left_Tab | Keysym::Left | Keysym::Up
                );
                let peers = self.luna_icon_peers(index);
                if let Some(next) =
                    desktop_layout::navigate(&peers, index, if backwards { -1 } else { 1 })
                {
                    let mode = if self.selection_modifiers.shift {
                        desktop_selection::Mode::Range
                    } else {
                        desktop_selection::Mode::Replace
                    };
                    self.select_luna_icon_mode(next, mode);
                    if let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() {
                        layer.target = DesktopFocusTarget::Shortcut(
                            self.icon_layers[next].surface.wl_surface().clone(),
                        );
                        layer.expires = Instant::now() + Duration::from_secs(5);
                        layer.typed.clear();
                    }
                }
            }
            _ => {
                if self.selection_modifiers.ctrl || self.selection_modifiers.alt {
                    return true;
                }
                let Some(character) = event
                    .utf8
                    .as_ref()
                    .filter(|text| shortcut_focus::is_single_grapheme_input(text))
                else {
                    return true;
                };
                let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() else {
                    return true;
                };
                if layer.last_typed.elapsed() > Duration::from_secs(1) {
                    layer.typed.clear();
                }
                if !shortcut_focus::append_grapheme_input(&mut layer.typed, character) {
                    return true;
                }
                layer.last_typed = Instant::now();
                layer.expires = Instant::now() + Duration::from_secs(5);
                let query = layer.typed.clone();
                let output = self.icon_layers[index]
                    .bound_output
                    .as_ref()
                    .or(self.icon_layers[index].output.as_ref())
                    .or(self.primary_output.as_ref());
                let peers = self.icon_layers.iter().map(|candidate| {
                    if shortcut_focus::focus_output_matches(
                        output,
                        candidate.bound_output.as_ref(),
                        candidate.output.as_ref(),
                        self.primary_output.as_ref(),
                        candidate.placed.is_some(),
                    ) {
                        self.recipe
                            .desktop_icons
                            .get(candidate.recipe_index)
                            .map(|icon| icon.label.as_str())
                    } else {
                        None
                    }
                });
                if let Some(next) = shortcut_focus::match_visible_prefix(&query, peers) {
                    self.select_luna_icon(next);
                    if let Some(layer) = self.desktop_keyboard_focus_layer.as_mut() {
                        layer.target = DesktopFocusTarget::Shortcut(
                            self.icon_layers[next].surface.wl_surface().clone(),
                        );
                    }
                    if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
                        // Log only an index, not text the user typed.
                        eprintln!("RicePlate: Luna shortcut prefix selected index={next}");
                    }
                }
            }
        }
        true
    }

    fn sync_file_layers(&mut self, qh: &QueueHandle<Self>) {
        let Some(snapshot) = self.file_snapshot.as_ref() else {
            return;
        };
        let live = &snapshot.entries;
        let connected: Vec<String> = self
            .outputs
            .outputs()
            .filter_map(|o| self.outputs.info(&o).and_then(|info| info.name))
            .collect();
        let extra: Vec<_> = self
            .outputs
            .outputs()
            .filter(|o| self.primary_output.as_ref() != Some(o))
            .filter(|o| self.logical_output_size(o).is_some())
            .take(MAX_OUTPUT_PANELS)
            .collect();
        self.file_layers.retain(|layer| {
            live.iter().any(|entry| entry.key == layer.entry.key)
                && layer
                    .bound_output
                    .as_ref()
                    .is_none_or(|o| extra.contains(o))
        });
        // Keep the primary surface count at most MAX_VISIBLE; on secondary
        // outputs allocate only files explicitly positioned there.
        for entry in live {
            if !self
                .file_layers
                .iter()
                .any(|l| l.entry.key == entry.key && l.bound_output.is_none())
            {
                self.file_layers.push(new_file_layer(
                    &self.layer_shell,
                    &self.compositor,
                    qh,
                    entry.clone(),
                    None,
                ));
            }
        }
        for output in extra {
            let Some(name) = self.outputs.info(&output).and_then(|info| info.name) else {
                continue;
            };
            for entry in live {
                if !self
                    .file_positions
                    .visible_on(&entry.key, &name, false, &connected)
                    || self.file_layers.iter().any(|l| {
                        l.entry.key == entry.key && l.bound_output.as_ref() == Some(&output)
                    })
                {
                    continue;
                }
                self.file_layers.push(new_file_layer(
                    &self.layer_shell,
                    &self.compositor,
                    qh,
                    entry.clone(),
                    Some(&output),
                ));
            }
        }
        for layer in &mut self.file_layers {
            if let Some(entry) = live.iter().find(|e| e.key == layer.entry.key) {
                layer.entry = entry.clone();
            }
        }
    }

    fn restore_file_drag(&mut self, qh: &QueueHandle<Self>) {
        if let Some(drag) = self.file_drag.take() {
            self.file_positions = drag.original_positions;
            self.sync_file_layers(qh);
            self.reflow_file_layers();
        }
        self.file_pressed = None;
        self.file_last_click = None;
    }

    /// Persist only a fully completed pointer gesture. Never write file
    /// positions on every motion or accept a non-private state file occupant.
    /// A failed disk commit restores the previous in-memory coordinates.
    fn persist_file_drag(
        &mut self,
        before: &desktop_layout::file_state::FilePositions,
        qh: &QueueHandle<Self>,
    ) {
        let result =
            desktop_layout::file_state::FilePositions::default_path().and_then(|path| match path {
                Some(path) => {
                    desktop_layout::file_state::FilePositions::prepare_storage(&path)?;
                    self.file_positions.save_at(&path)
                }
                None => Ok(()), // Explicit ephemeral nested preview.
            });
        if let Err(error) = result {
            eprintln!("RicePlate: XDG position save refused, restoring previous layout: {error}");
            self.file_positions = before.clone();
            self.sync_file_layers(qh);
            self.reflow_file_layers();
        }
        self.trace_desktop_layout();
    }

    /// A cross-output drop may only target an advertised, actually managed
    /// display. The icon is never moved between filesystem directories.
    fn transfer_file_drag(
        &mut self,
        drag: &FileIconDrag,
        pointer: (f64, f64),
        qh: &QueueHandle<Self>,
    ) -> bool {
        let Some(source) = self.file_layers.iter().find(|layer| {
            layer.entry.key == drag.key
                && layer
                    .bound_output
                    .as_ref()
                    .or(self.primary_output.as_ref())
                    .or(layer.output.as_ref())
                    == Some(&drag.source_output)
        }) else {
            return false;
        };
        let Some(current) = source.placed else {
            return false;
        };
        let Some(info) = self.outputs.info(&drag.source_output) else {
            return false;
        };
        let (Some(source_origin), Some(source_name)) = (info.logical_position, info.name.as_ref())
        else {
            return false;
        };
        let managed: Vec<_> = self
            .outputs
            .outputs()
            .filter(|output| self.logical_output_size(output).is_some())
            .filter(|output| self.primary_output.as_ref() != Some(output))
            .take(MAX_OUTPUT_PANELS)
            .chain(self.primary_output.iter().cloned())
            .collect();
        let target = managed.iter().find_map(|output| {
            if output == &drag.source_output {
                return None;
            }
            let info = self.outputs.info(output)?;
            let name = info.name.as_ref()?;
            if name == source_name {
                return None;
            }
            let coords = desktop_layout::cross_output_drop(
                source_origin,
                current,
                pointer,
                drag.anchor,
                info.logical_position?,
                self.logical_output_size(output)?,
            )?;
            Some((output.clone(), name.clone(), coords))
        });
        let Some((output, name, coords)) = target else {
            return false;
        };
        let mut next = drag.original_positions.clone();
        if let Err(error) = next.set(
            &drag.key,
            &name,
            icon_positions::Coordinates {
                x: coords.0,
                y: coords.1,
            },
        ) {
            eprintln!("RicePlate: XDG cross-output drop refused: {error}");
            return false;
        }
        self.file_positions = next;
        self.sync_file_layers(qh);
        self.reflow_file_layers();
        let visible = self.file_layers.iter().any(|layer| {
            layer.entry.key == drag.key
                && layer.placed.is_some()
                && layer
                    .bound_output
                    .as_ref()
                    .or(self.primary_output.as_ref())
                    .or(layer.output.as_ref())
                    == Some(&output)
        });
        if !visible {
            self.file_positions = drag.original_positions.clone();
            self.sync_file_layers(qh);
            self.reflow_file_layers();
            eprintln!("RicePlate: XDG drop target has no usable icon cell");
            return false;
        }
        if std::env::var("RICEBOWL_DE_TRACE_FILES").as_deref() == Ok("1") {
            eprintln!("RicePlate: XDG icon moved to another display");
        }
        true
    }

    fn refresh_file_desktop(&mut self, qh: &QueueHandle<Self>) {
        let Some(directory) = self.file_desktop.as_ref() else {
            return;
        };
        let next = match desktop_layout::inventory::scan(directory) {
            Ok(snapshot) => snapshot,
            Err(error) => {
                eprintln!("RicePlate: XDG Desktop refresh refused: {error}");
                return;
            }
        };
        // An inotify refresh can invalidate the drag's inode or geometry.
        // Discard transient pointer positions, then reconcile real file IDs.
        self.restore_file_drag(qh);
        if let Some(before) = self.file_snapshot.take() {
            self.file_selection.retain_after_refresh(&before, &next);
            self.file_positions.reconcile(&before, &next);
        }
        if std::env::var("RICEBOWL_DE_TRACE_FILES").as_deref() == Ok("1") {
            eprintln!(
                "RicePlate: XDG inventory refreshed entries={} status={:?}",
                next.entries.len(),
                next.status
            );
        }
        if self
            .desktop_keyboard_focus_layer
            .as_ref()
            .is_some_and(|focus| {
                matches!(&focus.target, DesktopFocusTarget::File(key)
                if !next.entries.iter().any(|item| item.key == *key))
            })
        {
            self.close_desktop_keyboard_focus();
        }
        self.file_snapshot = Some(next);
        self.file_pressed = None;
        self.file_last_click = None;
        if self.file_context.as_ref().is_some_and(|menu| {
            !self
                .file_snapshot
                .as_ref()
                .is_some_and(|s| s.entries.iter().any(|e| e.key == menu.entry))
        }) {
            self.close_file_context();
        }
        self.sync_file_layers(qh);
        self.reflow_file_layers();
    }

    fn reflow_file_layers(&mut self) {
        // Clone the bounded (at most 96) inventory once for this layout pass:
        // assigning/painting a surface mutates the shell and must not keep a
        // long-lived borrow of the snapshot across redraw_file_icon().
        let Some(entries) = self.file_snapshot.as_ref().map(|s| s.entries.clone()) else {
            return;
        };
        let connected: Vec<String> = self
            .outputs
            .outputs()
            .filter_map(|o| self.outputs.info(&o).and_then(|info| info.name))
            .collect();
        // Each display layout is shared by all file surfaces on that output.
        // Without this cache 96 files trigger 96 full bounded-placement scans
        // on every inotify event and output resize, a needless UI CPU spike.
        let mut layouts =
            std::collections::HashMap::<(String, bool), Vec<Option<(u32, u32)>>>::new();
        for index in 0..self.file_layers.len() {
            let layer = &self.file_layers[index];
            let output = layer
                .bound_output
                .as_ref()
                .or(layer.output.as_ref())
                .or(self.primary_output.as_ref());
            let Some((width, height)) = output.and_then(|o| self.logical_output_size(o)) else {
                continue;
            };
            let Some(name) = output
                .and_then(|o| self.outputs.info(o))
                .and_then(|info| info.name)
            else {
                continue;
            };
            let is_primary = layer.bound_output.is_none();
            let cache_key = (name.clone(), is_primary);
            let placements = layouts.entry(cache_key).or_insert_with(|| {
                // A held shortcut floats: it takes no cell until dropped.
                let held = self
                    .icon_drag
                    .as_ref()
                    .filter(|drag| drag.moved)
                    .map(|drag| drag.index);
                let static_cells: Vec<_> = self
                    .icon_layers
                    .iter()
                    .enumerate()
                    .filter(|(index, _)| Some(*index) != held)
                    .filter(|(_, icon)| icon.bound_output == layer.bound_output)
                    .map(|(_, icon)| icon.placed)
                    .collect();
                desktop_layout::place_files_on_grid(
                    &entries,
                    &self.file_positions,
                    &name,
                    is_primary,
                    &connected,
                    &static_cells,
                    width,
                    height,
                    self.recipe.top,
                    self.recipe.height,
                    self.recipe.id == "xp-luna-columns",
                )
            });
            let placement = entries
                .iter()
                .position(|e| e.key == layer.entry.key)
                .and_then(|i| placements.get(i).copied().flatten());
            let layer = &mut self.file_layers[index];
            if placement == layer.placed {
                continue;
            }
            layer.placed = placement;
            if let Some((x, y)) = placement {
                if std::env::var("RICEBOWL_DE_TRACE_FILES").as_deref() == Ok("1") {
                    eprintln!(
                        "RicePlate: XDG mapped x={x} y={y} kind={:?}",
                        layer.entry.kind
                    );
                }
                layer.surface.set_margin(y as i32, 0, 0, x as i32);
            } else {
                layer.surface.set_margin(
                    height.saturating_add(recipe::ICON_HEIGHT) as i32,
                    0,
                    0,
                    width.saturating_add(recipe::ICON_WIDTH) as i32,
                );
            }
            layer.surface.commit();
            if placement.is_some() && layer.configured {
                self.redraw_file_icon(index);
            }
        }
    }

    fn redraw_file_icon(&mut self, index: usize) {
        let Some(layer) = self.file_layers.get(index) else {
            return;
        };
        if !layer.configured || layer.placed.is_none() {
            return;
        }
        let (width, height) = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
        if self.desktop_icon_pool.is_none() {
            let bytes = width as usize * height as usize * 4 * 2;
            match SlotPool::new(bytes, &self.shm) {
                Ok(pool) => self.desktop_icon_pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: XDG file icon allocation refused: {error}");
                    return;
                }
            }
        }
        let Some(layer) = self.file_layers.get_mut(index) else {
            return;
        };
        let Some(pool) = self.desktop_icon_pool.as_mut() else {
            return;
        };
        let plan = self
            .surface_scales
            .prepare(layer.surface.wl_surface(), (width, height));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(buffer) => buffer,
            Err(error) => {
                eprintln!("RicePlate: XDG file icon buffer unavailable: {error}");
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_file_icon(
                canvas,
                &layer.entry,
                &self.recipe,
                self.file_selection.contains(&layer.entry.key),
            )
        });
        let surface = layer.surface.wl_surface();
        self.surface_scales.apply(surface, (width, height), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: XDG file icon attach failed: {error}");
            return;
        }
        layer.surface.commit();
    }

    // Reap only while the event loop is already awake. No permanent
    // SIGCHLD handler, polling thread or timer is introduced for file openers.
    fn reap_file_launches_if_due(&mut self) {
        if self.file_launches.is_empty() || self.file_last_reap.elapsed() < Duration::from_secs(2) {
            return;
        }
        self.file_last_reap = Instant::now();
        reap_finished_file_openers(&mut self.file_launches);
    }

    /// Non-blocking check of Start-menu launch helpers on ordinary event-loop
    /// wakes. A helper that exits unsuccessfully (for example `gio launch` for
    /// an entry whose program cannot start) is reported and withdrawn from the
    /// optimistic recent-programs list so a failed start is never shown as a
    /// successful launch.
    fn reap_app_launches(&mut self, qh: &QueueHandle<Self>) {
        if self.app_launches.is_empty() {
            return;
        }
        let failed = reap_finished_app_launches(&mut self.app_launches);
        if failed.is_empty() {
            return;
        }
        let mut changed = false;
        let mut any_hard_failure = false;
        for (action, detail) in failed {
            if self.app_launch_fallbacks.insert(action.clone()) {
                if let Some(path) = self
                    .menu_state
                    .app_path(&action)
                    .map(std::path::Path::to_path_buf)
                {
                    if let Some(child) = spawn_desktop_fallback(&path) {
                        eprintln!(
                            "RicePlate: gio launch failed ({action}: {detail}); retried via fallback"
                        );
                        self.app_launches.push((action, child));
                        continue;
                    }
                }
            }
            self.app_launch_fallbacks.remove(&action);
            eprintln!("RicePlate: desktop application launch failed ({action}): {detail}");
            changed |= self.menu_state.forget_app_launch(&action);
            any_hard_failure = true;
        }
        // The Start menu closed when the entry was activated; without this the
        // failure would be visible only in the log.
        if any_hard_failure {
            self.show_failure(osd::Failure::AppStart);
        }
        if changed && self.recipe.id == "xp-luna-columns" {
            if let Err(error) = menu_recents::save(&self.recipe.id, self.menu_state.frequency()) {
                eprintln!("RicePlate: cannot save XP Luna recents: {error}");
            }
        }
        if changed && self.menu_state.visible {
            self.redraw_menu(qh);
        }
    }

    /// Show a generic failure on the shared transient notice surface (the same
    /// input-transparent overlay as the volume OSD) and in the accessibility
    /// tree. No-op without that surface (nested design previews).
    fn show_failure(&mut self, failure: osd::Failure) {
        self.osd_state.show_failure(failure, Instant::now());
        self.redraw_osd();
    }

    /// Start a fixed-argv helper whose failure is reported. A spawn error is
    /// reported at once; a started helper is watched until it exits (or for
    /// `window`, see `WatchedLaunch`).
    fn watch_helper(
        &mut self,
        failure: osd::Failure,
        window: Option<Duration>,
        spawned: std::io::Result<std::process::Child>,
        what: &str,
    ) {
        match spawned {
            Ok(child) => self.helper_launches.push(WatchedLaunch {
                failure,
                started: Instant::now(),
                window,
                child,
            }),
            Err(error) => {
                eprintln!("RicePlate: cannot {what}: {error}");
                self.show_failure(failure);
            }
        }
    }

    fn trash_in_flight(&self) -> bool {
        self.helper_launches
            .iter()
            .any(|launch| launch.failure == osd::Failure::Trash)
    }

    fn reap_helper_launches(&mut self) {
        if self.helper_launches.is_empty() {
            return;
        }
        let failed = reap_watched_launches(
            &mut self.helper_launches,
            Instant::now(),
            &mut self.file_launches,
        );
        if let Some(failure) = failed.last() {
            self.show_failure(*failure);
        }
    }

    fn activate_file_icon(&mut self, key: &desktop_layout::inventory::Key) {
        let (Some(directory), Some(snapshot)) =
            (self.file_desktop.as_deref(), self.file_snapshot.as_ref())
        else {
            return;
        };
        let Some(entry) = snapshot.entries.iter().find(|e| &e.key == key) else {
            return;
        };
        // A `.desktop` shortcut launches only when its file name is the ID
        // of an application the session discovered itself; the shortcut's
        // own Exec line is never run. Anything else stays honestly refused.
        if let Some(action) =
            desktop_layout::actions::installed_launcher_action(entry, &self.menu_state.apps)
        {
            self.launch_installed_app(&action);
            return;
        }
        // Use the existing descriptor-validated action adapter immediately
        // before launch. Its fixed-argv RiceField -> Gio ENOENT fallback must
        // remain identical for keyboard, pointer and context-menu actions.
        match desktop_layout::actions::open(
            snapshot,
            directory,
            entry,
            desktop_layout::actions::OpenMode::Default,
        ) {
            Ok((_backend, child)) => self.file_launches.push(child),
            Err(error) => {
                eprintln!("RicePlate: desktop file activation refused: {error}");
                self.show_failure(osd::Failure::OpenFile);
            }
        }
    }

    fn activate_file_mode(
        &mut self,
        key: &desktop_layout::inventory::Key,
        mode: desktop_layout::actions::OpenMode,
    ) {
        let (Some(directory), Some(snapshot)) =
            (self.file_desktop.as_deref(), self.file_snapshot.as_ref())
        else {
            return;
        };
        let Some(entry) = snapshot.entries.iter().find(|entry| &entry.key == key) else {
            return;
        };
        match desktop_layout::actions::open(snapshot, directory, entry, mode) {
            Ok((_backend, child)) => self.file_launches.push(child),
            Err(error) => {
                eprintln!("RicePlate: XDG file operation refused: {error}");
                self.show_failure(osd::Failure::OpenFile);
            }
        }
    }

    fn cancel_tooltip(&mut self) {
        if let Some(token) = self.tooltip_timer.take() {
            self.loop_handle.remove(token);
        }
        self.tooltip = None;
        self.tooltip_target = None;
    }

    /// Pointer moved over the panel: arm (or keep, or drop) the tooltip timer.
    /// One-shot calloop timer; nothing runs while the pointer rests elsewhere.
    fn hover_tooltip(
        &mut self,
        hit: Option<Hit>,
        x: f64,
        mirror: Option<usize>,
        qh: &QueueHandle<Self>,
    ) {
        let target = panel_tooltip::target(hit);
        if target == self.tooltip_target {
            return;
        }
        self.cancel_tooltip();
        let Some(target) = target else {
            return;
        };
        self.tooltip_target = Some(target);
        let qh = qh.clone();
        let timer = Timer::from_duration(panel_tooltip::DELAY);
        self.tooltip_timer = self
            .loop_handle
            .insert_source(timer, move |_, _, app: &mut RicePlate| {
                app.tooltip_timer = None;
                app.show_tooltip(target, x, mirror, &qh);
                TimeoutAction::Drop
            })
            .ok();
    }

    fn tooltip_text(&self, target: panel_tooltip::Target) -> Option<String> {
        let raw = match target {
            panel_tooltip::Target::Start | panel_tooltip::Target::Clock => {
                panel_tooltip::text(target, Local::now().date_naive())
            }
            panel_tooltip::Target::Action(index) => {
                let action = self.recipe.actions.get(index as usize)?;
                ui_language::t(&action.label).to_owned()
            }
            panel_tooltip::Target::Task(index) => {
                let groups = self.grouped_tasks();
                let group = groups.get(index)?;
                if group.members.len() > 1 {
                    format!("{} ({})", group.label, group.members.len())
                } else {
                    group.label.clone()
                }
            }
            panel_tooltip::Target::Status(widget) => match widget {
                Widget::Audio => match self.system_status.audio {
                    Audio::Volume(percent) => {
                        format!("{}: {}%", ui_language::t("Volume"), percent)
                    }
                    Audio::Muted => {
                        format!("{}: {}", ui_language::t("Volume"), ui_language::t("Muted"))
                    }
                    Audio::Unavailable => ui_language::t("Volume").to_owned(),
                },
                Widget::Network => ui_language::t("Wireless Network Connection").to_owned(),
                Widget::Battery => match power::Detail::current() {
                    Some(detail) => format!("{}: {}%", ui_language::t("Battery"), detail.percent),
                    None => ui_language::t("Battery").to_owned(),
                },
                Widget::Bluetooth => ui_language::t("Bluetooth").to_owned(),
                Widget::Keyboard => match self.layout_state.as_ref() {
                    Some(state) => format!(
                        "{}: {}",
                        ui_language::t("Keyboard layout"),
                        luna_keyboard::label(&state.active)
                    ),
                    None => ui_language::t("Keyboard layout").to_owned(),
                },
                _ => return None,
            },
            panel_tooltip::Target::Tray(slot) => {
                if let Some(item) = self.tray_state.item_at(slot) {
                    item.title.clone()
                } else {
                    return None;
                }
            }
        };
        let clamped = panel_tooltip::clamp_text(raw.trim());
        (!clamped.is_empty()).then_some(clamped)
    }

    fn show_tooltip(
        &mut self,
        target: panel_tooltip::Target,
        pointer_x: f64,
        mirror: Option<usize>,
        qh: &QueueHandle<Self>,
    ) {
        if self.recipe.id != "xp-luna-columns"
            || self.tooltip_target != Some(target)
            || self.menu_state.visible
            || self.calendar_state.visible
            || self.task_menu.is_some()
            || self.tray_popup_open()
        {
            return;
        }
        let output = match mirror {
            Some(index) => self.mirrors.get(index).map(|panel| panel.output.clone()),
            None => self.primary_output.clone(),
        };
        let Some(output) = output else {
            return;
        };
        let Some((output_width, output_height)) = self.logical_output_size(&output) else {
            return;
        };
        let Some(text) = self.tooltip_text(target) else {
            return;
        };
        let width = panel_tooltip::width(
            text_render::rice_text_width(&text, &self.recipe),
            output_width,
        );
        let Some(x) = panel_tooltip::placement_x(pointer_x, width, output_width) else {
            return;
        };
        if output_height < panel_tooltip::HEIGHT + self.recipe.height + 4 {
            return;
        }
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-luna-tooltip"),
            Some(&output),
        );
        let top = self.recipe.top;
        surface.set_anchor(if top { Anchor::TOP } else { Anchor::BOTTOM } | Anchor::LEFT);
        surface.set_size(width, panel_tooltip::HEIGHT);
        let panel = self.recipe.height as i32 + 2;
        surface.set_margin(
            if top { panel } else { 0 },
            0,
            if top { 0 } else { panel },
            x as i32,
        );
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::None);
        match Region::new(&self.compositor) {
            Ok(empty) => surface
                .wl_surface()
                .set_input_region(Some(empty.wl_region())),
            Err(error) => {
                eprintln!("RicePlate: tooltip cannot be input-transparent: {error}");
                return;
            }
        }
        surface.commit();
        if self.trace_window_events {
            eprintln!("RicePlate tooltip shown text={text:?}");
        }
        self.tooltip = Some(TooltipLayer {
            surface,
            pool: None,
            configured: false,
            text,
            size: (width, panel_tooltip::HEIGHT),
        });
    }

    fn redraw_tooltip(&mut self) {
        let Some(tip) = self.tooltip.as_mut() else {
            return;
        };
        if !tip.configured {
            return;
        }
        let (w, h) = tip.size;
        let Some(pool) = tip.pool.as_mut() else {
            return;
        };
        let plan = self
            .surface_scales
            .prepare(tip.surface.wl_surface(), (w, h));
        let (pw, ph) = plan.buffer;
        let Ok((buffer, canvas)) = pool.create_buffer(
            pw as i32,
            ph as i32,
            (pw * 4) as i32,
            wl_shm::Format::Argb8888,
        ) else {
            self.tooltip = None;
            return;
        };
        canvas.fill(0);
        raster::with_paint_scale(plan.scale120, || {
            fill_rect(canvas, w, h, 0, 0, w, h, 0xff00_0000);
            fill_rect(canvas, w, h, 1, 1, w - 2, h - 2, 0xffff_ffe1);
            draw_rice_text(
                canvas,
                w,
                h,
                panel_tooltip::PAD_X,
                h.saturating_sub(8 * self.recipe.font_scale) / 2,
                &tip.text,
                0xff00_0000,
                &self.recipe,
            );
        });
        let surface = tip.surface.wl_surface();
        self.surface_scales.apply(surface, (w, h), plan);
        surface.damage_buffer(0, 0, pw as i32, ph as i32);
        if buffer.attach_to(surface).is_err() {
            self.tooltip = None;
            return;
        }
        tip.surface.commit();
    }

    fn close_task_menu(&mut self) {
        self.task_menu = None;
        self.task_menu_focused = false;
    }

    /// Open the XP-style task button menu next to the panel at the
    /// panel-local `pointer_x`. Luna only; other rices keep their behavior.
    fn open_task_menu(
        &mut self,
        group_index: usize,
        pointer_x: f64,
        mirror: Option<usize>,
        qh: &QueueHandle<Self>,
    ) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let groups = self.grouped_tasks();
        let Some(group) = groups.get(group_index) else {
            return;
        };
        let Some(task) = self.tasks.get(group.representative) else {
            return;
        };
        let handle = task.handle.clone();
        let state = task_menu::WindowState {
            minimized: task.minimized,
            maximized: task.maximized,
        };
        let output = match mirror {
            Some(index) => self.mirrors.get(index).map(|panel| panel.output.clone()),
            None => self.primary_output.clone(),
        };
        let Some(output) = output else {
            return;
        };
        let Some((output_width, output_height)) = self.logical_output_size(&output) else {
            return;
        };
        let Some(x) = task_menu::placement_x(pointer_x, output_width) else {
            return;
        };
        if output_height < task_menu::HEIGHT + self.recipe.height {
            return;
        }
        self.close_desktop_keyboard_focus();
        self.close_desktop_context();
        self.close_file_context();
        self.close_task_menu();
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if self.calendar_state.visible {
            self.set_calendar_visible(false, qh);
        }
        if self.tray_popup_open() {
            self.set_tray_popup_visible(false, qh);
        }
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-luna-task-menu"),
            Some(&output),
        );
        let top = self.recipe.top;
        surface.set_anchor(if top { Anchor::TOP } else { Anchor::BOTTOM } | Anchor::LEFT);
        surface.set_size(task_menu::WIDTH, task_menu::HEIGHT);
        let panel = self.recipe.height as i32;
        surface.set_margin(
            if top { panel } else { 0 },
            0,
            if top { 0 } else { panel },
            x as i32,
        );
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        surface.commit();
        self.task_menu = Some(TaskMenuLayer {
            surface,
            pool: None,
            configured: false,
            handle,
            state,
            selected: task_menu::first_enabled(state),
            hovered: None,
            pressed: None,
        });
    }

    fn choose_task_menu(&mut self, row: usize, qh: &QueueHandle<Self>) {
        let Some(menu) = self.task_menu.as_ref() else {
            return;
        };
        let Some(item) = task_menu::items()
            .get(row)
            .copied()
            .filter(|&item| task_menu::enabled(item, menu.state))
        else {
            return;
        };
        let handle = menu.handle.clone();
        self.close_task_menu();
        if self.trace_window_events {
            eprintln!("RicePlate task menu action={item:?}");
        }
        // Only act on a window that is still live and ready.
        let Some(task) = self
            .tasks
            .iter()
            .find(|task| task.handle == handle && task.ready)
        else {
            return;
        };
        let activate = |task: &Task, seats: &seat_routing::SeatAssignments<wl_seat::WlSeat>| {
            if let Some(seat) = seats.activation_seat_for(ActivationSource::Pointer) {
                task.handle.activate(seat);
            }
        };
        match item {
            task_menu::Item::Minimize => task.handle.set_minimized(),
            task_menu::Item::Restore => {
                if task.minimized {
                    task.handle.unset_minimized();
                }
                if task.maximized {
                    task.handle.unset_maximized();
                }
                activate(task, &self.seat_assignments);
            }
            task_menu::Item::Maximize => {
                if task.minimized {
                    task.handle.unset_minimized();
                }
                task.handle.set_maximized();
                activate(task, &self.seat_assignments);
            }
            task_menu::Item::Close => task.handle.close(),
        }
        self.request_redraw(qh);
    }

    fn redraw_task_menu(&mut self) {
        let Some(menu) = self.task_menu.as_mut() else {
            return;
        };
        if !menu.configured {
            return;
        }
        let (selected, hovered, state) = (menu.selected, menu.hovered, menu.state);
        let Some(pool) = menu.pool.as_mut() else {
            return;
        };
        let (w, h) = (task_menu::WIDTH, task_menu::HEIGHT);
        let plan = self
            .surface_scales
            .prepare(menu.surface.wl_surface(), (w, h));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(buffer) => buffer,
            Err(error) => {
                eprintln!("RicePlate: task menu framebuffer unavailable: {error}");
                self.close_task_menu();
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_task_menu(canvas, &self.recipe, state, selected, hovered)
        });
        let surface = menu.surface.wl_surface();
        self.surface_scales.apply(surface, (w, h), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: task menu attach failed: {error}");
            self.close_task_menu();
            return;
        }
        menu.surface.commit();
    }

    fn close_file_context(&mut self) {
        self.file_context = None;
        self.file_context_focused = false;
    }

    fn open_file_context(&mut self, index: usize, pointer: (f64, f64), qh: &QueueHandle<Self>) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let Some(icon) = self.file_layers.get(index) else {
            return;
        };
        let Some(position) = icon.placed else {
            return;
        };
        let Some(output) = shortcut_focus::resolved_output(
            icon.bound_output.as_ref(),
            icon.output.as_ref(),
            self.primary_output.as_ref(),
        )
        .cloned() else {
            return;
        };
        let Some(size) = self.logical_output_size(&output) else {
            return;
        };
        let Some((x, y)) = desktop_file_menu::placement(
            position,
            pointer,
            size,
            self.recipe.height,
            self.recipe.top,
        ) else {
            return;
        };
        let (key, kind) = (icon.entry.key.clone(), icon.entry.kind);
        self.close_desktop_keyboard_focus();
        self.close_desktop_context();
        self.close_file_context();
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if self.calendar_state.visible {
            self.set_calendar_visible(false, qh);
        }
        if self.tray_popup_open() {
            self.set_tray_popup_visible(false, qh);
        }
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-xdg-file-context"),
            Some(&output),
        );
        surface.set_anchor(Anchor::TOP | Anchor::LEFT);
        surface.set_size(desktop_file_menu::WIDTH, desktop_file_menu::HEIGHT);
        surface.set_margin(y as i32, 0, 0, x as i32);
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        surface.commit();
        self.file_context = Some(FileContextLayer {
            surface,
            pool: None,
            configured: false,
            entry: key,
            kind,
            selected: if desktop_file_menu::Item::Open.enabled(kind) {
                desktop_file_menu::Item::Open
            } else {
                desktop_file_menu::Item::Properties
            },
            hovered: None,
            pressed: None,
            properties: None,
            back_hovered: false,
            back_pressed: false,
            notice: None,
        });
        if std::env::var("RICEBOWL_DE_TRACE_FILES").as_deref() == Ok("1") {
            eprintln!("RicePlate: XDG context opened kind={kind:?} x={x} y={y}");
        }
    }

    fn choose_file_context(&mut self, item: desktop_file_menu::Item, qh: &QueueHandle<Self>) {
        let Some(menu) = self.file_context.as_ref() else {
            return;
        };
        if !item.enabled(menu.kind) {
            return;
        }
        let key = menu.entry.clone();
        if item == desktop_file_menu::Item::Properties {
            let result = (|| {
                let root = self.file_desktop.as_deref().ok_or(
                    desktop_layout::actions::ActionError::Disabled("No XDG Desktop"),
                )?;
                let snapshot = self.file_snapshot.as_ref().ok_or(
                    desktop_layout::actions::ActionError::Stale("No Desktop inventory"),
                )?;
                let entry = snapshot
                    .entries
                    .iter()
                    .find(|e| e.key == key)
                    .ok_or(desktop_layout::actions::ActionError::Stale("File changed"))?;
                desktop_layout::actions::properties(snapshot, root, entry)
            })();
            if let Some(menu) = self.file_context.as_mut() {
                match result {
                    Ok(properties) => {
                        menu.properties = Some(properties);
                        menu.notice = None;
                    }
                    Err(error) => {
                        eprintln!("RicePlate: XDG properties refused: {error}");
                        menu.notice = Some("File changed or access denied");
                    }
                }
                menu.pressed = None;
            }
            self.redraw_file_context();
            return;
        }
        self.close_file_context();
        match item {
            desktop_file_menu::Item::Open => {
                self.activate_file_mode(&key, desktop_layout::actions::OpenMode::Default)
            }
            desktop_file_menu::Item::Explorer => {
                self.activate_file_mode(&key, desktop_layout::actions::OpenMode::Explorer)
            }
            desktop_file_menu::Item::Rename => {
                self.open_file_modal(&key, luna_dialog::Kind::FileRename, qh)
            }
            desktop_file_menu::Item::Trash => {
                self.open_file_modal(&key, luna_dialog::Kind::FileTrash, qh)
            }
            desktop_file_menu::Item::Properties => unreachable!(),
        }
    }

    fn open_file_modal(
        &mut self,
        key: &desktop_layout::inventory::Key,
        kind: luna_dialog::Kind,
        qh: &QueueHandle<Self>,
    ) {
        let Some(entry) = self
            .file_snapshot
            .as_ref()
            .and_then(|snapshot| snapshot.entries.iter().find(|e| &e.key == key))
        else {
            return;
        };
        let Some(name) = entry.key.name.to_str() else {
            eprintln!("RicePlate: XDG rename cannot represent non-UTF8 name");
            return;
        };
        if kind == luna_dialog::Kind::FileRename
            && (name.is_empty()
                || name.chars().count() > luna_dialog::MAX_INPUT
                || name.chars().any(char::is_control))
        {
            eprintln!("RicePlate: XDG filename outside bounded editor");
            return;
        }
        let name = name.to_owned();
        self.close_file_context();
        self.close_desktop_keyboard_focus();
        self.open_luna_dialog(kind, qh);
        let Some(dialog) = self.luna_dialog.as_mut() else {
            return;
        };
        if kind == luna_dialog::Kind::FileRename {
            if !dialog.state.prefill_name(&name) {
                self.close_luna_dialog();
                return;
            }
        } else {
            dialog.state.input = name;
        }
        self.file_dialog_target = Some(key.clone());
        self.redraw_luna_dialog();
    }

    /// Ask whether to move files dropped on the Recycle Bin to Trash: the
    /// same `FileTrash` confirmation as for a Desktop file, showing the name
    /// (or the count). False when the dialog could not open.
    fn open_drop_trash_dialog(
        &mut self,
        paths: Vec<std::path::PathBuf>,
        qh: &QueueHandle<Self>,
    ) -> bool {
        self.close_file_context();
        self.close_desktop_keyboard_focus();
        self.open_luna_dialog(luna_dialog::Kind::FileTrash, qh);
        let Some(dialog) = self.luna_dialog.as_mut() else {
            return false;
        };
        if dialog.state.kind != luna_dialog::Kind::FileTrash {
            return false;
        }
        dialog.state.input = dnd::trash_label(&paths);
        self.drop_trash = Some(paths);
        self.redraw_luna_dialog();
        true
    }

    fn redraw_file_context(&mut self) {
        let Some(menu) = self.file_context.as_mut() else {
            return;
        };
        if !menu.configured {
            return;
        }
        // Snapshot paint-only fields before mutably borrowing the SHM pool.
        let view = FileContextVisual {
            kind: menu.kind,
            selected: menu.selected,
            hovered: menu.hovered,
            properties: menu.properties.clone(),
            back_hovered: menu.back_hovered,
            notice: menu.notice,
        };
        let Some(pool) = menu.pool.as_mut() else {
            return;
        };
        let (w, h) = (desktop_file_menu::WIDTH, desktop_file_menu::HEIGHT);
        let plan = self
            .surface_scales
            .prepare(menu.surface.wl_surface(), (w, h));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(buffer) => buffer,
            Err(error) => {
                eprintln!("RicePlate: XDG context framebuffer unavailable: {error}");
                self.close_file_context();
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_file_context(canvas, &self.recipe, &view)
        });
        let surface = menu.surface.wl_surface();
        self.surface_scales.apply(surface, (w, h), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: XDG context attach failed: {error}");
            self.close_file_context();
            return;
        }
        menu.surface.commit();
    }

    fn maybe_collapse_luna_panel(&mut self, qh: &QueueHandle<Self>) {
        let popup_open = self.menu_state.visible
            || self.calendar_state.visible
            || self.tray_popup_open()
            || self.luna_dialog.is_some()
            || self.desktop_context.is_some()
            || self.task_menu.is_some()
            || self.file_context.is_some();
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some()
            && self.recipe.id == "xp-luna-columns"
        {
            eprintln!(
                "RicePlate: Luna auto-hide pointer_inside={} popup_open={} collapsed={}",
                self.panel_pointer_inside, popup_open, self.panel_collapsed
            );
        }
        if luna_taskbar::should_collapse(self.luna_options, self.panel_pointer_inside, popup_open) {
            self.set_panel_collapsed(true, qh);
        }
    }

    /// Start watching the private Luna settings (idempotent; silent when the
    /// directory does not exist yet).
    fn arm_live_prefs(&mut self, handle: &LoopHandle<'_, RicePlate>) {
        if self.live_prefs.is_some() {
            return;
        }
        let Some(directory) = luna_live_prefs::directory() else {
            return;
        };
        let Ok(watch) = luna_live_prefs::Watch::new(&directory) else {
            return;
        };
        if let Some(session) = luna_keyboard::directory() {
            watch.add_directory(&session);
        }
        let Ok(fd) = watch.duplicate_fd() else {
            return;
        };
        let registered = handle.insert_source(
            Generic::new(fd, Interest::READ, Mode::Level),
            |_, _, app: &mut RicePlate| {
                let Some(watch) = app.live_prefs.as_mut() else {
                    return Ok(PostAction::Remove);
                };
                if watch.drain() {
                    app.live_prefs_dirty = true;
                }
                Ok(PostAction::Continue)
            },
        );
        match registered {
            Ok(_) => self.live_prefs = Some(watch),
            Err(error) => eprintln!("RicePlate: live settings watch unavailable: {error}"),
        }
    }

    /// Re-read the session layout after `keyboard-layout.json` changed. An
    /// unreadable file keeps the last known state: only a verified read changes
    /// the indicator, so it never shows a layout labwc was not given.
    fn reload_keyboard_state(&mut self) {
        if self.layout_state.is_none() {
            return;
        }
        if let Some(state) = luna_keyboard::load() {
            self.recipe.keyboard_label = Some(luna_keyboard::label(&state.active));
            self.layout_state = Some(state);
        }
    }

    /// Apply re-read Luna clock and taskbar preferences to the running panel.
    fn apply_luna_options(
        &mut self,
        options: luna_taskbar::Options,
        clock_format: luna_clock::ClockFormat,
        qh: &QueueHandle<Self>,
    ) {
        let old = self.luna_options;
        self.luna_options = options;
        if old.quick_launch != options.quick_launch {
            luna_taskbar::set_quick_launch(
                &mut self.recipe,
                &self.luna_full_layout,
                options.quick_launch,
            );
        }
        if self.panel_collapsed && !options.auto_hide {
            // Auto-hide was switched off while hidden: bring the panel back.
            self.panel_collapsed = false;
            self.apply_panel_height(qh);
        }
        self.clock = clock_now(clock_format);
        if options.auto_hide && !old.auto_hide {
            // Collapses now unless the pointer is on the panel or a popup is open.
            self.maybe_collapse_luna_panel(qh);
        }
        self.request_redraw(qh);
        self.redraw_widgets();
    }

    /// Set the same panel geometry across all active outputs. The compositor
    /// owns window work-area reflow; only the 3px reveal handle remains when
    /// Luna auto-hide is enabled. Hidden canvases never paint interactive rows.
    fn set_panel_collapsed(&mut self, collapsed: bool, qh: &QueueHandle<Self>) {
        if !self.luna_options.auto_hide || self.panel_collapsed == collapsed {
            return;
        }
        self.panel_collapsed = collapsed;
        self.apply_panel_height(qh);
    }

    fn apply_panel_height(&mut self, qh: &QueueHandle<Self>) {
        let height =
            luna_taskbar::panel_height(self.luna_options, self.panel_collapsed, self.recipe.height);
        self.configured = false;
        self.layer.set_size(0, height);
        self.layer.set_exclusive_zone(height as i32);
        self.layer.commit();
        for mirror in &mut self.mirrors {
            mirror.configured = false;
            mirror.surface.set_size(0, height);
            mirror.surface.set_exclusive_zone(height as i32);
            mirror.surface.commit();
        }
        self.request_redraw(qh);
    }

    /// P0-4: ask every window to close like its X button does. Nothing is
    /// signalled here; the helper is told the outcome on its reply socket.
    fn start_window_close(&mut self, reply: std::path::PathBuf, qh: &QueueHandle<Self>) {
        let answer = |reply: &std::path::Path, word: window_close::Reply| {
            if let Err(error) = luna_desktop_ipc::reply(reply, word.wire()) {
                eprintln!("RicePlate: close-windows reply failed: {error}");
            }
        };
        if self.recipe.id != "xp-luna-columns" || self.toplevel_manager.is_none() {
            answer(&reply, window_close::Reply::Unavailable);
            return;
        }
        if self.window_close.is_some() {
            // One request at a time: a second one is aborted, never merged.
            answer(&reply, window_close::Reply::Cancelled);
            return;
        }
        let windows = self
            .tasks
            .iter()
            .map(|task| {
                (
                    task.handle.clone(),
                    window_close::display_name(&task.title, &task.app_id),
                )
            })
            .collect();
        let session = window_close::Session::start(windows, Instant::now());
        for handle in session.targets() {
            handle.close();
        }
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!(
                "RicePlate: close-windows asked {} windows",
                session.targets().len()
            );
        }
        if let window_close::Phase::Finished(word) = session.phase() {
            answer(&reply, word);
            return;
        }
        let timer_qh = qh.clone();
        let timer = Timer::from_duration(window_close::GRACE);
        let token = self
            .loop_handle
            .insert_source(timer, move |_, _, app: &mut RicePlate| {
                if let Some(job) = app.window_close.as_mut() {
                    job.timer = None;
                }
                let update = app
                    .window_close
                    .as_mut()
                    .map(|job| job.session.tick(Instant::now()));
                if let Some(update) = update {
                    app.apply_window_close(update, &timer_qh);
                }
                TimeoutAction::Drop
            })
            .ok();
        self.window_close = Some(WindowCloseJob {
            session,
            reply,
            timer: token,
        });
    }

    /// Act on one state-machine update: show/repaint the waiting dialog or
    /// answer the helper.
    fn apply_window_close(&mut self, update: window_close::Update, qh: &QueueHandle<Self>) {
        match update {
            window_close::Update::Unchanged => {}
            window_close::Update::Ask => {
                let Some(names) = self
                    .window_close
                    .as_ref()
                    .map(|job| job.session.waiting_names())
                else {
                    return;
                };
                self.open_luna_dialog(luna_dialog::Kind::CloseApps, qh);
                match self.luna_dialog.as_mut() {
                    Some(dialog) if dialog.state.kind == luna_dialog::Kind::CloseApps => {
                        dialog.state.waiting = names;
                        self.redraw_luna_dialog();
                    }
                    // The dialog could not be shown (no output): never leave
                    // the helper hanging or end programs unasked.
                    _ => self.finish_window_close(window_close::Reply::Cancelled),
                }
            }
            window_close::Update::Redraw => {
                let names = self
                    .window_close
                    .as_ref()
                    .map(|job| job.session.waiting_names())
                    .unwrap_or_default();
                if let Some(dialog) = self
                    .luna_dialog
                    .as_mut()
                    .filter(|dialog| dialog.state.kind == luna_dialog::Kind::CloseApps)
                {
                    dialog.state.waiting = names;
                    self.redraw_luna_dialog();
                }
            }
            window_close::Update::Finished(reply) => self.finish_window_close(reply),
        }
    }

    /// End the job exactly once: answer the helper, drop the timer and the
    /// waiting dialog.
    fn finish_window_close(&mut self, word: window_close::Reply) {
        let Some(job) = self.window_close.take() else {
            return;
        };
        if let Some(token) = job.timer {
            self.loop_handle.remove(token);
        }
        if let Err(error) = luna_desktop_ipc::reply(&job.reply, word.wire()) {
            eprintln!("RicePlate: close-windows reply failed: {error}");
        }
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!("RicePlate: close-windows finished {word:?}");
        }
        if self
            .luna_dialog
            .as_ref()
            .is_some_and(|dialog| dialog.state.kind == luna_dialog::Kind::CloseApps)
        {
            self.close_luna_dialog();
        }
    }

    fn window_close_gone(&mut self, handle: &ZwlrForeignToplevelHandleV1, qh: &QueueHandle<Self>) {
        let update = self
            .window_close
            .as_mut()
            .map(|job| job.session.window_gone(handle));
        if let Some(update) = update {
            self.apply_window_close(update, qh);
        }
    }

    fn handle_luna_desktop_request(
        &mut self,
        request: luna_desktop_ipc::Request,
        qh: &QueueHandle<Self>,
    ) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        if std::env::var("RICEBOWL_DE_TRACE_SHORTCUTS").as_deref() == Ok("1") {
            eprintln!("RicePlate: Luna private IPC {request:?}");
        }
        use luna_desktop_ipc::Request;
        match request {
            Request::Arrange => {
                self.arrange_desktop_icons(desktop_context::ArrangeBy::Name, qh);
            }
            Request::NewFolder if std::env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1") => {
                // An XFCE-hosted nested preview has no file-backed desktop
                // inventory. Never write into the user's actual XDG Desktop
                // from a design preview, even if an IPC client bypassed the
                // intentionally omitted root-menu entry.
                eprintln!("RicePlate: New Folder is available only in the full Luna session");
            }
            Request::NewTextDocument
                if std::env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1") =>
            {
                eprintln!(
                    "RicePlate: New Text Document is available only in the full Luna session"
                );
            }
            Request::NewTextDocument => match luna_desktop_ipc::new_text_document() {
                Ok(path) => {
                    let same_desktop = self
                        .file_desktop
                        .as_deref()
                        .is_some_and(|root| path.parent() == Some(root));
                    if same_desktop {
                        self.refresh_file_desktop(qh);
                        let created = self.file_snapshot.as_ref().and_then(|snapshot| {
                            snapshot
                                .entries
                                .iter()
                                .find(|entry| {
                                    entry.kind == desktop_layout::inventory::Kind::File
                                        && path.file_name() == Some(entry.key.name.as_os_str())
                                })
                                .map(|entry| entry.key.clone())
                        });
                        if let Some(key) = created {
                            self.file_selection.select(&key, false);
                            for index in 0..self.file_layers.len() {
                                self.redraw_file_icon(index);
                            }
                            eprintln!("RicePlate: XDG created document selected on native desktop");
                        }
                    }
                }
                Err(error) => {
                    eprintln!("RicePlate: cannot create Desktop document: {error}");
                    self.show_failure(osd::Failure::NewDocument);
                }
            },
            Request::NewFolder => match luna_desktop_ipc::new_folder() {
                Ok(path) => {
                    // File-backed XDG icons now exist in full Luna sessions.
                    // Prefer the live native desktop over opening a second file
                    // manager window. Only accept an entry from the freshly
                    // scanned, owned Desktop root; never select by recipe data.
                    let same_desktop = self
                        .file_desktop
                        .as_deref()
                        .is_some_and(|root| path.parent() == Some(root));
                    if same_desktop {
                        self.refresh_file_desktop(qh);
                        let created = self.file_snapshot.as_ref().and_then(|snapshot| {
                            snapshot
                                .entries
                                .iter()
                                .find(|entry| {
                                    entry.kind == desktop_layout::inventory::Kind::Directory
                                        && path.file_name() == Some(entry.key.name.as_os_str())
                                })
                                .map(|entry| entry.key.clone())
                        });
                        if let Some(key) = created.filter(|key| {
                            self.file_layers
                                .iter()
                                .any(|layer| layer.entry.key == *key && layer.placed.is_some())
                        }) {
                            self.file_selection.select(&key, false);
                            for index in 0..self.file_layers.len() {
                                self.redraw_file_icon(index);
                            }
                            eprintln!("RicePlate: XDG created folder selected on native desktop");
                            return;
                        }
                        eprintln!("RicePlate: XDG created folder not visible; using file manager");
                    }
                    // Missing, disabled or saturated native Desktop: keep the
                    // established RiceField/Gio fallback instead of pretending
                    // the new folder is visible.
                    luna_places::open_created_folder(&path);
                }
                Err(error) => {
                    eprintln!("RicePlate: cannot create Desktop folder: {error}");
                    self.show_failure(osd::Failure::NewFolder);
                }
            },
            Request::Refresh => {
                self.menu_state.refresh_apps();
                self.reflow_icons();
                for index in 0..self.icon_layers.len() {
                    self.redraw_icon(index);
                }
                self.request_redraw(qh);
            }
            Request::Properties => self.launch_luna_settings("appearance"),
            // These three operations are the very same handlers as the real
            // Luna taskbar/menu buttons, never independent compositor state.
            Request::ShowDesktop => self.activate_action("show-desktop", qh),
            Request::Run => self.activate_action("run", qh),
            Request::Explorer => self.activate_action("computer", qh),
            // LX8: Ctrl+Esc toggles the real Start menu; Ctrl+Alt+F opens it on
            // its existing Find view (apps and actions; no file search).
            Request::StartMenu => {
                self.toggle_menu_for_panel(None, qh);
                self.arm_menu_focus_check();
            }
            // Power button: the real Turn Off dialog, never an immediate power off.
            Request::TurnOff => self.activate_action("turn-off", qh),
            Request::MicMute => self.run_key(media_keys::Key::MicMute),
            Request::MediaPlayPause => self.run_key(media_keys::Key::PlayPause),
            Request::MediaNext => self.run_key(media_keys::Key::Next),
            Request::MediaPrevious => self.run_key(media_keys::Key::Previous),
            Request::MediaStop => self.run_key(media_keys::Key::Stop),
            Request::BluetoothToggle => self.run_key(media_keys::Key::Bluetooth),
            Request::WifiToggle => self.run_key(media_keys::Key::WifiToggle),
            Request::Search => {
                if !self.menu_state.visible {
                    self.toggle_menu_for_panel(None, qh);
                    self.arm_menu_focus_check();
                }
                if self.menu_state.visible {
                    self.menu_state.start_search();
                    self.redraw_menu(qh);
                }
            }
        }
    }

    fn luna_icon_peers(&self, index: usize) -> Vec<bool> {
        let Some(source) = self.icon_layers.get(index) else {
            return Vec::new();
        };
        // Use the actual mapped output rather than matching unbound None
        // values or falling back to primary ahead of explicit surfaces.
        let output = source
            .bound_output
            .as_ref()
            .or(source.output.as_ref())
            .or(self.primary_output.as_ref());
        self.icon_layers
            .iter()
            .map(|icon| {
                shortcut_focus::focus_output_matches(
                    output,
                    icon.bound_output.as_ref(),
                    icon.output.as_ref(),
                    self.primary_output.as_ref(),
                    icon.placed.is_some(),
                )
            })
            .collect()
    }

    fn select_luna_icon_mode(&mut self, index: usize, mode: desktop_selection::Mode) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let peers = self.luna_icon_peers(index);
        for changed in self.desktop_selection.choose(index, mode, &peers) {
            self.redraw_icon(changed);
        }
    }

    fn select_luna_icon(&mut self, index: usize) {
        self.select_luna_icon_mode(index, desktop_selection::Mode::Replace);
    }

    fn select_all_luna_icons(&mut self, index: usize) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let peers = self.luna_icon_peers(index);
        for changed in self.desktop_selection.all_on_output(&peers, index) {
            self.redraw_icon(changed);
        }
    }

    fn clear_luna_selection(&mut self) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        for changed in self.desktop_selection.clear_all() {
            self.redraw_icon(changed);
        }
    }

    fn deactivate_ime(&mut self) {
        let Some(ime) = self.native_ime.as_mut() else {
            return;
        };
        if ime.enabled_surface.take().is_some() {
            ime.input.disable();
            ime.input.commit();
            ime.committed_serial = ime.committed_serial.wrapping_add(1);
        }
        ime.menu_view = None;
        ime.menu_query.clear();
        ime.pending.reset();
        ime.composing = false;
        ime.recent_commit = None;
        self.menu_state.preedit = None;
    }

    fn editable_menu_view(&self) -> Option<native_menu::View> {
        let view = self.menu_state.view;
        (self.menu_focused
            && self.menu_state.visible
            && !self.notification_state.open
            && matches!(
                view,
                native_menu::View::Search | native_menu::View::Programs
            ))
        .then_some(view)
    }

    /// Enter can precede keyboard focus, and Search and Programs share a
    /// surface with the noneditable menu. Reconcile both view and focus.
    fn sync_menu_ime(&mut self, cause: ChangeCause) {
        let Some(ime) = self.native_ime.as_ref() else {
            return;
        };
        let target = self
            .editable_menu_view()
            .zip(self.active_menu.as_ref())
            .filter(|(_, surface)| ime.focused_surface.as_ref() == Some(*surface));
        let Some((view, surface)) = target else {
            if ime.menu_view.is_some() {
                self.deactivate_ime();
            }
            return;
        };
        let enable = ime.menu_view != Some(view)
            || ime.enabled_surface.as_ref() != Some(surface)
            || (ime.composing && self.menu_state.preedit.is_none());
        let size = self.active_menu_size();
        if !enable
            && ime.menu_query == self.menu_state.search
            && ime.menu_size == size
            && cause == ChangeCause::Other
        {
            return;
        }
        let surface = surface.clone();
        if enable {
            self.deactivate_ime();
        }
        let (paint_size, origin) = if native_menu::compact_layout(size) {
            (
                size,
                (
                    8,
                    size.1.saturating_sub(native_menu::COMPACT_FOOTER_HEIGHT) + 8,
                ),
            )
        } else {
            let sidebar = self
                .recipe
                .menu
                .as_ref()
                .is_some_and(|menu| menu.presentation == recipe::MenuPresentation::Sidebar);
            let x = if sidebar {
                native_menu::SIDEBAR_WIDTH + 8
            } else {
                12
            };
            ((native_menu::WIDTH, native_menu::HEIGHT), (x, 91))
        };
        let width = paint_size.0.saturating_sub(origin.0 + 4);
        let caret = menu_preedit_line(&self.menu_state, width, &self.recipe)
            .and_then(|line| line.caret)
            .unwrap_or_else(|| {
                rice_text_width(
                    &format!("{}{}", menu_query_prefix(view), self.menu_state.search),
                    &self.recipe,
                )
            });
        let x = (origin.0 + caret.min(width)) * size.0 / paint_size.0.max(1);
        let y = origin.1 * size.1 / paint_size.1.max(1);
        let caret_height = 8 * self.recipe.font_scale * size.1 / paint_size.1.max(1);
        let ime = self.native_ime.as_mut().expect("checked above");
        if enable {
            ime.enabled_surface = Some(surface);
            ime.menu_view = Some(view);
            ime.input.enable();
            ime.input
                .set_content_type(ContentHint::PreeditShown, ContentPurpose::Normal);
        }
        let query = &self.menu_state.search;
        let end = query.len() as i32;
        ime.menu_query.clone_from(query);
        ime.menu_size = size;
        ime.input.set_surrounding_text(query.clone(), end, end);
        ime.input.set_text_change_cause(cause);
        ime.input
            .set_cursor_rectangle(x as i32, y as i32, 2, caret_height.max(1) as i32);
        ime.input.commit();
        ime.committed_serial = ime.committed_serial.wrapping_add(1);
    }

    /// Synchronize at the same logical edit/caret boundary used by the
    /// native renderer. This sends no private text to any persistence layer.
    fn refresh_ime_state(&mut self, cause: ChangeCause) {
        let Some(dialog) = self.luna_dialog.as_ref() else {
            return;
        };
        let Some(ime) = self.native_ime.as_mut() else {
            return;
        };
        if ime.enabled_surface.as_ref() != Some(dialog.surface.wl_surface())
            || ime.focused_surface.as_ref() != Some(dialog.surface.wl_surface())
        {
            return;
        }
        let (text, cursor, anchor) = dialog.state.surrounding_selection();
        let (_, x, _) = dialog.state.input_view_composing(
            282,
            |text| luna_dialog_text_width(&self.recipe, text),
            |text, base| luna_dialog_layout(&self.recipe, text, base),
        );
        ime.input.set_surrounding_text(text, cursor, anchor);
        ime.input.set_text_change_cause(cause);
        ime.input.set_cursor_rectangle(128 + x as i32, 120, 2, 16);
        ime.input.commit();
        ime.committed_serial = ime.committed_serial.wrapping_add(1);
    }

    /// Only a complete, valid real wl_data_offer transfer can reach the
    /// editor. A focus handoff, new dialog, or intervening local edit drops
    /// the stale paste without modifying commands or filenames.
    fn process_clipboard_paste(&mut self, _qh: &QueueHandle<Self>) {
        let Some(paste) = self.clipboard.poll(Instant::now()) else {
            return;
        };
        if !self.luna_dialog_focused {
            return;
        }
        let Some(dialog) = self.luna_dialog.as_mut() else {
            return;
        };
        if dialog.surface.wl_surface() != &paste.target
            || dialog.state.input != paste.prior_text
            || dialog.state.cursor != paste.prior_cursor
            || dialog.state.selection_anchor != paste.prior_anchor
            || dialog.state.preedit.is_some()
        {
            return;
        }
        if !dialog.state.paste_text(&paste.text) {
            dialog.state.notice = Some("Clipboard text rejected");
        }
        self.redraw_luna_dialog();
        self.refresh_ime_state(ChangeCause::Other);
    }

    fn close_luna_dialog(&mut self) {
        // Cancel, Escape or the X of the waiting dialog abort the log off.
        // End Now has already finished the job, so this finds none.
        if self
            .luna_dialog
            .as_ref()
            .is_some_and(|dialog| dialog.state.kind == luna_dialog::Kind::CloseApps)
        {
            self.luna_dialog = None;
            self.finish_window_close(window_close::Reply::Cancelled);
        }
        self.deactivate_ime();
        self.clipboard.cancel_paste();
        // Drop the real overlay surface on dismissal; no transparent
        // fullscreen input grab, background worker or hidden popup survives.
        self.luna_dialog = None;
        self.luna_dialog_focused = false;
        self.file_dialog_target = None;
        self.drop_trash = None;
        self.close_luna_dim();
    }

    fn open_luna_dialog(&mut self, kind: luna_dialog::Kind, qh: &QueueHandle<Self>) {
        // The opt-in themed two-column Start is the only source of these
        // actions; non-Luna and X11 profiles retain their original behavior.
        let menu_output = self.active_menu.as_ref().and_then(|surface| {
            self.menu_layer
                .iter()
                .chain(self.menu_mirrors.iter())
                .find(|menu| menu.surface.wl_surface() == surface)
                .and_then(|menu| menu.output.clone())
        });
        let output = menu_output
            .or_else(|| self.primary_output.clone())
            .or_else(|| self.outputs.outputs().next());
        let Some(output) = output else {
            self.menu_state.notice = Some("No monitor available");
            self.redraw_menu(qh);
            return;
        };
        let Some(size) = self.logical_output_size(&output) else {
            self.menu_state.notice = Some("Display unavailable");
            self.redraw_menu(qh);
            return;
        };
        let placed = if kind == luna_dialog::Kind::CloseApps {
            luna_dialog::position_top(size, self.recipe.height, self.recipe.top)
        } else {
            luna_dialog::position(size, self.recipe.height, self.recipe.top)
        };
        let Some((x, y)) = placed else {
            self.menu_state.notice = Some("Screen too small");
            self.redraw_menu(qh);
            return;
        };
        self.set_menu_visible(false, qh);
        self.close_desktop_context();
        self.close_file_context();
        self.close_luna_dialog();
        if luna_dim::wanted(kind) {
            // Created first, so the dialog maps above it on the same layer.
            self.open_luna_dim(&output, qh);
        }
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-luna-run-help"),
            Some(&output),
        );
        surface.set_anchor(Anchor::TOP | Anchor::LEFT);
        surface.set_size(luna_dialog::WIDTH, luna_dialog::HEIGHT);
        surface.set_margin(y as i32, 0, 0, x as i32);
        surface.set_exclusive_zone(-1);
        // This is an explicit modal dialog; only while open may it own
        // keystrokes. The normal desktop and other rices remain untouched.
        // The waiting dialog must not lock the keyboard away from the
        // program's own "Save changes?" prompt: only on demand.
        surface.set_keyboard_interactivity(if kind == luna_dialog::Kind::CloseApps {
            KeyboardInteractivity::OnDemand
        } else {
            KeyboardInteractivity::Exclusive
        });
        surface.commit();
        let mut state = luna_dialog::State::new(kind);
        state.logoff_enabled = logout_available();
        if kind == luna_dialog::Kind::Run {
            state.history = run_history_path()
                .map(|path| luna_dialog::load_history(&path))
                .unwrap_or_default();
            if luna_dialog::find_chooser(std::env::var_os("PATH").as_deref()).is_some() {
                state.browse = luna_dialog::Browse::Ready;
            }
        }
        self.luna_dialog = Some(LunaDialogLayer {
            surface,
            pool: None,
            configured: false,
            state,
        });
        self.power_generation = self.power_generation.wrapping_add(1);
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!("RicePlate: Luna dialog opened {kind:?}");
        }
        if kind == luna_dialog::Kind::TurnOff {
            // Read-only logind Can* query; the buttons stay "checking" until
            // it answers and are disabled with a reason if it cannot.
            self.spawn_power(None);
        }
    }

    /// Run one fixed `ricebowl de power` argv on a short-lived thread. `None`
    /// is the read-only query; `Some(verb)` only follows an explicit button
    /// activation in the open dialog (`luna_dialog::Outcome::Run`).
    fn spawn_power(&mut self, verb: Option<luna_dialog::PowerVerb>) {
        let generation = self.power_generation;
        let Some(sender) = self.power_sender.clone() else {
            let event = match verb {
                None => PowerEvent::Query(generation, Err("Power service unavailable")),
                Some(_) => PowerEvent::Action(generation, Err("Power service unavailable")),
            };
            self.handle_power_event(event);
            return;
        };
        let spawned = std::thread::Builder::new()
            .name("riceplate-power".into())
            .spawn(move || {
                let mut command = Command::new("ricebowl");
                command.args(["de", "power"]);
                match verb {
                    None => command.arg("--query"),
                    Some(verb) => command.args(["--action", verb.as_str()]),
                };
                let output = command.stdin(Stdio::null()).stderr(Stdio::null()).output();
                let stdout = output.map(|output| output.stdout).unwrap_or_default();
                let event = match verb {
                    None => PowerEvent::Query(generation, luna_dialog::parse_power_report(&stdout)),
                    Some(verb) => PowerEvent::Action(
                        generation,
                        luna_dialog::parse_action_result(&stdout, verb.as_str()),
                    ),
                };
                let _ = sender.send(event);
            });
        if spawned.is_err() {
            let event = match verb {
                None => PowerEvent::Query(generation, Err("Power service unavailable")),
                Some(_) => PowerEvent::Action(generation, Err("Power service unavailable")),
            };
            self.handle_power_event(event);
        }
    }

    fn handle_power_event(&mut self, event: PowerEvent) {
        if let PowerEvent::Browse(generation, result) = event {
            self.finish_browse(generation, result);
            return;
        }
        let current = self.power_generation;
        let dialog = self
            .luna_dialog
            .as_mut()
            .filter(|dialog| dialog.state.is_session());
        match event {
            PowerEvent::Query(generation, result) => {
                let Some(dialog) = dialog.filter(|_| generation == current) else {
                    return;
                };
                dialog.state.set_power(result.unwrap_or_else(|reason| {
                    luna_dialog::Power::all(luna_dialog::Avail::Disabled(reason))
                }));
                if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                    eprintln!("RicePlate: Luna power query {:?}", dialog.state.power);
                }
                self.redraw_luna_dialog();
            }
            PowerEvent::Action(generation, result) => {
                if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                    eprintln!("RicePlate: Luna power action result {result:?}");
                }
                match dialog.filter(|_| generation == current) {
                    Some(dialog) => {
                        if dialog.state.finish(result) {
                            self.close_luna_dialog();
                        } else {
                            self.redraw_luna_dialog();
                        }
                    }
                    None => {
                        // The dialog was cancelled while the request ran: a
                        // failure must still be visible, never silent.
                        if let Err(reason) = result {
                            if reason == luna_dialog::CANCELLED_NOTICE {
                                return;
                            }
                            eprintln!("RicePlate: power request failed: {reason}");
                            self.show_failure(osd::Failure::Command);
                        }
                    }
                }
            }
            PowerEvent::Browse(..) => {}
        }
    }

    /// Apply one session-dialog outcome from keyboard, pointer or AT-SPI.
    fn apply_session_outcome(&mut self, outcome: luna_dialog::Outcome) {
        match outcome {
            luna_dialog::Outcome::Ignored => {}
            luna_dialog::Outcome::Repaint => self.redraw_luna_dialog(),
            luna_dialog::Outcome::Close => self.close_luna_dialog(),
            luna_dialog::Outcome::Run(luna_dialog::Request::EndNow) => {
                // The only way programs are ended: an explicit End Now.
                let update = self.window_close.as_mut().map(|job| job.session.end_now());
                if let Some(window_close::Update::Finished(reply)) = update {
                    self.finish_window_close(reply);
                }
                self.close_luna_dialog();
            }
            luna_dialog::Outcome::Run(luna_dialog::Request::LogOff) => {
                self.close_luna_dialog();
                if !logout_available() {
                    return;
                }
                // Plays the optional LX9 chime, then the guarded labwc exit.
                self.watch_helper(
                    osd::Failure::Command,
                    Some(HELPER_START_WINDOW),
                    Command::new("ricebowl")
                        .args(["de", "power", "--action", "log-off"])
                        .stdin(Stdio::null())
                        .stdout(Stdio::null())
                        .spawn(),
                    "log off",
                );
            }
            luna_dialog::Outcome::Run(luna_dialog::Request::Power(verb)) => {
                if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                    eprintln!("RicePlate: Luna power confirmed {}", verb.as_str());
                }
                self.redraw_luna_dialog();
                self.spawn_power(Some(verb));
            }
        }
    }

    fn execute_luna_dialog(&mut self, qh: &QueueHandle<Self>) {
        let Some(kind) = self.luna_dialog.as_ref().map(|dialog| dialog.state.kind) else {
            return;
        };
        if matches!(
            kind,
            luna_dialog::Kind::TurnOff | luna_dialog::Kind::LogOff | luna_dialog::Kind::CloseApps
        ) {
            // Session dialogs have no generic Accept: only a specific button.
            return;
        }
        if matches!(
            kind,
            luna_dialog::Kind::FileRename | luna_dialog::Kind::FileTrash
        ) {
            // A trash helper is still running: a second confirmed operation
            // is refused (never queued or duplicated) and the dialog stays
            // open with a visible reason, so the user can retry afterwards.
            if self.trash_in_flight() {
                if let Some(dialog) = self.luna_dialog.as_mut() {
                    dialog.state.notice = Some("Another file operation is running");
                }
                self.redraw_luna_dialog();
                return;
            }
            let result = (|| {
                if kind == luna_dialog::Kind::FileTrash {
                    if let Some(paths) = self.drop_trash.as_ref() {
                        // Files dropped on the Recycle Bin: re-verified now,
                        // after the confirmation, then the same watched
                        // `gio trash` as for a Desktop file.
                        return desktop_layout::actions::trash_paths_confirmed(paths).map(Some);
                    }
                }
                let key = self.file_dialog_target.as_ref().ok_or(
                    desktop_layout::actions::ActionError::Stale("No selected file"),
                )?;
                let root = self.file_desktop.as_deref().ok_or(
                    desktop_layout::actions::ActionError::Disabled("No Desktop folder"),
                )?;
                let snapshot = self.file_snapshot.as_ref().ok_or(
                    desktop_layout::actions::ActionError::Stale("No Desktop inventory"),
                )?;
                let entry = snapshot
                    .entries
                    .iter()
                    .find(|entry| &entry.key == key)
                    .ok_or(desktop_layout::actions::ActionError::Stale(
                        "Selected file disappeared",
                    ))?;
                if kind == luna_dialog::Kind::FileRename {
                    let name = self
                        .luna_dialog
                        .as_ref()
                        .map(|dialog| dialog.state.input.as_str())
                        .unwrap_or_default();
                    desktop_layout::actions::rename(
                        snapshot,
                        root,
                        entry,
                        std::ffi::OsStr::new(name),
                    )
                    .map(|_| None)
                } else {
                    desktop_layout::actions::trash_confirmed(snapshot, root, entry).map(Some)
                }
            })();
            match result {
                Ok(child) => {
                    if let Some(child) = child {
                        // Watched until it exits: the dialog closes now, so a
                        // failing `gio trash` would otherwise be silent.
                        self.helper_launches.push(WatchedLaunch {
                            failure: osd::Failure::Trash,
                            started: Instant::now(),
                            window: None,
                            child,
                        });
                    }
                    self.close_luna_dialog();
                    if kind == luna_dialog::Kind::FileRename {
                        self.refresh_file_desktop(qh);
                    }
                    if std::env::var("RICEBOWL_DE_TRACE_FILES").as_deref() == Ok("1") {
                        eprintln!("RicePlate: XDG confirmed action dispatched kind={kind:?}");
                    }
                }
                Err(error) => {
                    eprintln!("RicePlate: XDG confirmed action refused: {error}");
                    if let Some(dialog) = self.luna_dialog.as_mut() {
                        use desktop_layout::actions::ActionError;
                        dialog.state.notice = Some(match error {
                            ActionError::InvalidName => "Invalid or unchanged file name",
                            ActionError::Conflict => "A file with that name already exists",
                            ActionError::Stale(_) => "File changed; close and retry",
                            ActionError::Disabled(_) => "This file action is not allowed",
                            ActionError::Io(_) => "Operation failed; check permissions",
                        });
                    }
                    self.redraw_luna_dialog();
                }
            }
            return;
        }
        let Some(dialog) = self.luna_dialog.as_mut() else {
            return;
        };
        if dialog.state.kind == luna_dialog::Kind::Help {
            self.close_luna_dialog();
            return;
        }
        let argv = match dialog.state.argv() {
            Ok(argv) => argv,
            Err(notice) => {
                dialog.state.notice = Some(notice);
                self.redraw_luna_dialog();
                return;
            }
        };
        // An explicit local user action, never recipe data. Pass literal argv
        // directly to execve via std::process::Command: no /bin/sh, pipes,
        // wildcard expansion, or potentially injected shell fragments.
        let entry = dialog.state.input.clone();
        let target = luna_dialog::run_target(&argv);
        let mut command = match &target {
            // P2-3: a folder or document opens with its default handler.
            luna_dialog::RunTarget::Open(path) => {
                let mut command = Command::new("gio");
                command.arg("open").arg(path);
                command
            }
            luna_dialog::RunTarget::Exec => {
                let mut command = Command::new(&argv[0]);
                command.args(argv.iter().skip(1));
                command
            }
        };
        match command.spawn() {
            Ok(child) => {
                if target == luna_dialog::RunTarget::Exec {
                    self.file_launches.push(child);
                } else {
                    // `gio open` exits at once; a missing handler is shown.
                    self.helper_launches.push(WatchedLaunch {
                        failure: osd::Failure::OpenFile,
                        started: Instant::now(),
                        window: None,
                        child,
                    });
                }
                remember_run_entry(&entry);
                self.close_luna_dialog();
            }
            Err(error) => {
                eprintln!("RicePlate: Run could not start the requested program: {error}");
                if let Some(dialog) = self.luna_dialog.as_mut() {
                    dialog.state.notice = Some("Program missing or denied");
                }
                self.redraw_luna_dialog();
            }
        }
    }

    fn redraw_luna_dialog(&mut self) {
        let Some(dialog) = self.luna_dialog.as_mut() else {
            return;
        };
        if !dialog.configured {
            return;
        }
        let Some(pool) = dialog.pool.as_mut() else {
            return;
        };
        let plan = self.surface_scales.prepare(
            dialog.surface.wl_surface(),
            (luna_dialog::WIDTH, luna_dialog::HEIGHT),
        );
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(value) => value,
            Err(error) => {
                eprintln!("RicePlate: Luna dialog buffer unavailable: {error}");
                self.close_luna_dialog();
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_luna_dialog(canvas, &self.recipe, &dialog.state)
        });
        let surface = dialog.surface.wl_surface();
        let logical = (luna_dialog::WIDTH, luna_dialog::HEIGHT);
        self.surface_scales.apply(surface, logical, plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: Luna dialog attach failed: {error}");
            self.close_luna_dialog();
            return;
        }
        dialog.surface.commit();
    }

    // ---- XP Luna empty-desktop gestures (rubber band, desktop menu) ----

    fn canvas_icon_peers(&self, canvas: usize) -> Vec<bool> {
        let output = self
            .desktop_canvases
            .get(canvas)
            .and_then(|layer| layer.bound_output.as_ref())
            .or(self.primary_output.as_ref());
        self.icon_layers
            .iter()
            .map(|icon| {
                shortcut_focus::focus_output_matches(
                    output,
                    icon.bound_output.as_ref(),
                    icon.output.as_ref(),
                    self.primary_output.as_ref(),
                    icon.placed.is_some(),
                )
            })
            .collect()
    }

    /// Show the band (Some) or a fully transparent buffer (None). The
    /// transparent buffer comes from a FRESH pool, so no pixel is ever written
    /// and no memory stays resident when no gesture is active.
    fn present_desktop_canvas(&mut self, index: usize, band: Option<desktop_pointer::Rect>) {
        let Some(canvas) = self.desktop_canvases.get_mut(index) else {
            return;
        };
        let (width, height) = canvas.size;
        if !canvas.configured || width == 0 || height == 0 {
            return;
        }
        // P0-1: a gesture buffer is painted at the output scale like every
        // other shell surface; coordinates (and the band) stay logical.
        let logical = (width, height);
        let surface = canvas.surface.wl_surface().clone();
        let plan = self.surface_scales.prepare(&surface, logical);
        let stretch = canvas
            .viewport
            .clone()
            .or_else(|| self.surface_scales.viewport(&surface));
        let (buf_w, buf_h) = canvas_buffer_size(plan, band.is_some(), stretch.is_some());
        if std::env::var_os("RICEBOWL_DE_TRACE_SCALE").is_some() {
            eprintln!(
                "RicePlate: desktop canvas {width}x{height} at {}/120, buffer {buf_w}x{buf_h}, band={}",
                plan.scale120,
                band.is_some()
            );
        }
        let bytes = (buf_w as usize) * (buf_h as usize) * 4;
        if band.is_none() || canvas.pool.is_none() {
            match SlotPool::new(bytes, &self.shm) {
                Ok(pool) => canvas.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: desktop canvas unavailable: {error}");
                    return;
                }
            }
        }
        let Some(pool) = canvas.pool.as_mut() else {
            return;
        };
        let (buffer, pixels) = match pool.create_buffer(
            buf_w as i32,
            buf_h as i32,
            (buf_w * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePlate: desktop canvas buffer unavailable: {error}");
                return;
            }
        };
        if let Some(band) = band {
            paint_rubber_band_scaled(pixels, logical, plan.scale120, &band);
        } else {
            pixels.fill(0);
        }
        // Registry-owned viewport (destination = logical size) or the integer
        // buffer scale; a canvas-owned viewport (no fractional protocol) only
        // stretches the tiny idle buffer.
        self.surface_scales.apply(&surface, logical, plan);
        if let Some(viewport) = canvas.viewport.as_ref() {
            if band.is_none() {
                viewport.set_destination(width as i32, height as i32);
            } else {
                viewport.set_destination(-1, -1);
            }
        }
        surface.damage_buffer(0, 0, buf_w as i32, buf_h as i32);
        if let Err(error) = buffer.attach_to(&surface) {
            eprintln!("RicePlate: desktop canvas attach failed: {error}");
            return;
        }
        canvas.surface.commit();
    }

    /// The rubber band of an active gesture on `canvas`, for a repaint
    /// after the output scale changed mid-gesture.
    fn active_rubber_band(&self, canvas: usize) -> Option<desktop_pointer::Rect> {
        self.rubber_band
            .as_ref()
            .filter(|gesture| gesture.canvas == canvas && gesture.active)
            .and_then(|gesture| {
                desktop_pointer::Rect::from_corners(gesture.origin, gesture.current)
            })
    }

    fn desktop_canvas_pointer(
        &mut self,
        canvas: usize,
        event: &PointerEvent,
        qh: &QueueHandle<Self>,
    ) {
        let position = event.position;
        match event.kind {
            PointerEventKind::Press { button, .. } => {
                match desktop_pointer::dispatch_press(desktop_pointer::Target::EmptyDesktop, button)
                {
                    desktop_pointer::Press::BeginRubberBand => {
                        self.close_desktop_context();
                        self.close_file_context();
                        self.close_desktop_keyboard_focus();
                        self.desktop_selection.cancel();
                        self.icon_drag = None;
                        let keep_before = self.selection_modifiers.ctrl;
                        let before = self.desktop_selection.indices();
                        if !keep_before {
                            self.clear_luna_selection();
                        }
                        self.rubber_band = Some(RubberBand {
                            canvas,
                            origin: position,
                            current: position,
                            active: false,
                            keep_before,
                            before,
                        });
                    }
                    desktop_pointer::Press::DesktopMenu => {
                        self.end_rubber_band(true);
                        self.clear_luna_selection();
                        self.open_desktop_root_menu(canvas, position, qh);
                    }
                    _ => {}
                }
            }
            PointerEventKind::Motion { .. } => {
                let Some(gesture) = self
                    .rubber_band
                    .as_mut()
                    .filter(|gesture| gesture.canvas == canvas)
                else {
                    return;
                };
                gesture.current = position;
                if !gesture.active {
                    if !desktop_pointer::exceeds_threshold(gesture.origin, position) {
                        return;
                    }
                    gesture.active = true;
                    self.open_canvas_keyboard_focus(canvas, qh);
                }
                let Some(gesture) = self.rubber_band.as_ref() else {
                    return;
                };
                let (origin, keep, before) =
                    (gesture.origin, gesture.keep_before, gesture.before.clone());
                let Some(band) = desktop_pointer::Rect::from_corners(origin, position) else {
                    return;
                };
                let peers = self.canvas_icon_peers(canvas);
                let positions: Vec<Option<(u32, u32)>> = self
                    .icon_layers
                    .iter()
                    .zip(&peers)
                    .map(|(layer, peer)| peer.then_some(layer.placed).flatten())
                    .collect();
                let mut wanted = desktop_pointer::icons_in_band(&positions, &band);
                if keep {
                    for index in before {
                        if !wanted.contains(&index) {
                            wanted.push(index);
                        }
                    }
                }
                for changed in self.desktop_selection.set_exact(&wanted, &peers) {
                    self.redraw_icon(changed);
                }
                self.present_desktop_canvas(canvas, Some(band));
            }
            PointerEventKind::Release {
                button: BTN_LEFT, ..
            } => {
                if self
                    .rubber_band
                    .as_ref()
                    .is_some_and(|gesture| gesture.canvas == canvas)
                {
                    // Releasing beyond the output edge cancels the gesture.
                    let size = self.desktop_canvases[canvas].size;
                    self.end_rubber_band(desktop_pointer::outside_output(position, size));
                }
            }
            _ => {}
        }
    }

    /// Bounded 8x8 keyboard witness for the duration of a desktop gesture so
    /// that Escape reaches us. It uses the panel-lease kind: labwc >= 0.7.2
    /// would drop a downgraded lease. Released when the gesture ends; expires
    /// on its own after a few seconds; never a full-screen grab.
    fn open_gesture_keyboard_focus(
        &mut self,
        surface: wl_surface::WlSurface,
        output: Option<wl_output::WlOutput>,
        qh: &QueueHandle<Self>,
    ) {
        let Some(output) = output.or_else(|| self.primary_output.clone()) else {
            return;
        };
        self.begin_desktop_keyboard_focus((0, 0), output, DesktopFocusTarget::Panel(surface), qh);
    }

    fn open_canvas_keyboard_focus(&mut self, canvas: usize, qh: &QueueHandle<Self>) {
        let Some(layer) = self.desktop_canvases.get(canvas) else {
            return;
        };
        let surface = layer.surface.wl_surface().clone();
        let output = layer.bound_output.clone();
        self.open_gesture_keyboard_focus(surface, output, qh);
    }

    /// Finish the rubber band; `restore` returns the pre-gesture selection.
    fn end_rubber_band(&mut self, restore: bool) {
        let Some(gesture) = self.rubber_band.take() else {
            return;
        };
        self.close_desktop_keyboard_focus();
        if gesture.active {
            trace_desktop(format_args!(
                "rubber band {} selected={:?}",
                if restore { "cancelled" } else { "committed" },
                if restore {
                    gesture.before.clone()
                } else {
                    self.desktop_selection.indices()
                }
            ));
        }
        if restore {
            let peers = self.canvas_icon_peers(gesture.canvas);
            for changed in self.desktop_selection.set_exact(&gesture.before, &peers) {
                self.redraw_icon(changed);
            }
        }
        if gesture.active {
            self.present_desktop_canvas(gesture.canvas, None);
        }
    }

    /// Escape (or loss of the pointer): abandon any in-flight desktop gesture
    /// and put everything back where it was. True when something was active.
    fn cancel_desktop_gestures(&mut self) -> bool {
        let mut active = false;
        if self.dnd.cancel_drag_out() {
            // The drag out was abandoned: the icon is already back at its
            // saved cell, so there is nothing to restore.
            trace_desktop(format_args!("drag out cancelled"));
            active = true;
        }
        if self.rubber_band.is_some() {
            self.end_rubber_band(true);
            active = true;
        }
        if self.icon_drag.as_ref().is_some_and(|drag| drag.moved) {
            if let Some(drag) = self.icon_drag.take() {
                if drag.index < self.icon_layers.len() {
                    trace_desktop(format_args!("icon drag cancelled"));
                    if self.recipe.id == "xp-luna-columns" {
                        // Nothing was saved while held: the saved cell is drawn.
                        self.reflow_icons();
                    } else {
                        self.move_icon(drag.index, drag.started);
                    }
                    self.save_icon_positions();
                }
                active = true;
            }
        }
        active
    }

    /// The Luna desktop model of the output `layer_index` shows: one request
    /// per recipe icon (saved cell, default, hidden or, while it is held, the
    /// floating dragged icon), the output size, and whether a layout is saved.
    /// Every placement, drop and normalization derives from this alone.
    fn luna_requests(
        &self,
        layer_index: usize,
        with_hover: bool,
    ) -> Option<(Vec<desktop_pointer::Request>, bool, (u32, u32))> {
        let layer = self.icon_layers.get(layer_index)?;
        let output = layer
            .bound_output
            .as_ref()
            .or(self.primary_output.as_ref())
            .or(layer.output.as_ref())?;
        let size = self.logical_output_size(output)?;
        let name = self.icon_output_name(layer_index);
        let count = self.recipe.desktop_icons.len();
        let connected: Vec<String> = self
            .icon_layers
            .iter()
            .filter_map(|other| {
                let output = other
                    .bound_output
                    .as_ref()
                    .or(self.primary_output.as_ref())
                    .or(other.output.as_ref())?;
                self.logical_output_size(output)?;
                self.outputs.info(output)?.name
            })
            .collect();
        let stored = name
            .as_deref()
            .and_then(|name| self.icon_outputs.for_output(name, count));
        let hover = self
            .icon_drag
            .as_ref()
            .filter(|drag| with_hover && drag.moved)
            .filter(|drag| self.icon_output_name(drag.index) == name)
            .and_then(|drag| {
                let slot = self.icon_layers.get(drag.index)?.recipe_index;
                Some((slot, drag.hover))
            });
        let requests = (0..count)
            .map(|slot| {
                let shown = self.icon_outputs.visible_on(
                    slot,
                    name.as_deref(),
                    layer.bound_output.is_none(),
                    &connected,
                );
                match (shown, stored) {
                    (false, _) => desktop_pointer::Request::Hidden,
                    _ if hover.is_some_and(|(held, _)| held == slot) => {
                        desktop_pointer::Request::Floating(hover.map_or((0, 0), |(_, at)| at))
                    }
                    (true, Some(positions)) => {
                        desktop_pointer::Request::At((positions[slot].x, positions[slot].y))
                    }
                    (true, None) => desktop_pointer::Request::Default,
                }
            })
            .collect();
        Some((requests, stored.is_some(), size))
    }

    /// Save the cell every shown icon of `name` currently occupies, once, so
    /// a first move changes only the moved icon and never re-derives the
    /// others from the recipe's pixel positions.
    fn luna_materialize_layout(&self, outputs: &mut icon_positions::OutputPositions, name: &str) {
        if self.recipe.id != "xp-luna-columns"
            || outputs
                .for_output(name, self.recipe.desktop_icons.len())
                .is_some()
        {
            return;
        }
        for other in 0..self.icon_layers.len() {
            if self.icon_output_name(other).as_deref() != Some(name) {
                continue;
            }
            let layer = &self.icon_layers[other];
            if let Some(cell) = layer.placed {
                let _ = outputs.set(
                    name,
                    &self.recipe.desktop_icons,
                    layer.recipe_index,
                    icon_positions::Coordinates {
                        x: cell.0,
                        y: cell.1,
                    },
                );
            }
        }
    }

    fn luna_materialize_for_drag(&mut self, index: usize) {
        let Some(name) = self.icon_output_name(index) else {
            return;
        };
        let mut outputs = self.icon_outputs.clone();
        self.luna_materialize_layout(&mut outputs, &name);
        if outputs != self.icon_outputs {
            self.icon_outputs = outputs;
            self.icon_position_dirty = true;
        }
    }

    /// Pixel positions of the file icons sharing this icon's output.
    fn luna_file_cells(&self, index: usize) -> Vec<(u32, u32)> {
        let bound = self.icon_layers.get(index).map(|icon| &icon.bound_output);
        self.file_layers
            .iter()
            .filter(|file| Some(&file.bound_output) == bound)
            .filter_map(|file| file.placed)
            .collect()
    }

    /// Keyboard move: take exactly `wanted` if it is a free cell, else stay.
    fn step_icon_to_cell(&mut self, index: usize, wanted: (u32, u32)) {
        if self.recipe.id != "xp-luna-columns" {
            self.move_icon(index, wanted);
            return;
        }
        let Some(slot) = self.icon_layers.get(index).map(|icon| icon.recipe_index) else {
            return;
        };
        let Some((requests, _, size)) = self.luna_requests(index, false) else {
            return;
        };
        let blocked = self.luna_file_cells(index);
        let grid = desktop_pointer::Grid::luna(self.recipe.top, self.recipe.height);
        let free = desktop_pointer::drop_cell(
            &requests,
            slot,
            wanted,
            &blocked,
            grid,
            size,
            self.recipe.top,
            self.recipe.height,
        );
        if free == Some(wanted) {
            self.move_icon(index, wanted);
            self.save_icon_positions();
        }
    }

    /// Drop a held icon: it takes the nearest cell free of every other icon.
    fn snap_icon_to_grid(&mut self, index: usize, dropped: (u32, u32)) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let Some(slot) = self.icon_layers.get(index).map(|icon| icon.recipe_index) else {
            return;
        };
        let Some((requests, _, size)) = self.luna_requests(index, false) else {
            return;
        };
        let blocked = self.luna_file_cells(index);
        let grid = desktop_pointer::Grid::luna(self.recipe.top, self.recipe.height);
        let target = desktop_pointer::drop_cell(
            &requests,
            slot,
            dropped,
            &blocked,
            grid,
            size,
            self.recipe.top,
            self.recipe.height,
        );
        match target {
            Some(cell) => trace_desktop(format_args!(
                "icon {index} dropped at {dropped:?} snapped to {cell:?}"
            )),
            None => trace_desktop(format_args!(
                "icon {index} dropped at {dropped:?}: no free cell"
            )),
        }
        match target {
            Some(cell) => self.move_icon(index, cell),
            None => self.reflow_icons(),
        }
        self.save_file_positions();
    }

    /// Give every unsaved file the cell it is drawn on (XP "auto arrange"
    /// off), so moving another icon never makes it slide into a freed cell.
    fn freeze_file_cells(&mut self) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let mut changed = false;
        for index in 0..self.file_layers.len() {
            let layer = &self.file_layers[index];
            let Some(cell) = layer.placed else { continue };
            let output = layer
                .bound_output
                .as_ref()
                .or(layer.output.as_ref())
                .or(self.primary_output.as_ref());
            let Some(name) = output
                .and_then(|output| self.outputs.info(output))
                .and_then(|info| info.name)
            else {
                continue;
            };
            let key = layer.entry.key.clone();
            if self.file_positions.coordinates(&key, &name).is_none()
                && self
                    .file_positions
                    .set(
                        &key,
                        &name,
                        icon_positions::Coordinates {
                            x: cell.0,
                            y: cell.1,
                        },
                    )
                    .is_ok()
            {
                changed = true;
            }
        }
        if changed {
            self.file_positions_dirty = true;
        }
    }

    /// A dropped file is saved on the cell it resolved to, never as the raw
    /// pixel it was released at.
    fn settle_file_on_cell(&mut self, key: &desktop_layout::inventory::Key) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let Some(layer) = self
            .file_layers
            .iter()
            .find(|layer| &layer.entry.key == key)
        else {
            return;
        };
        let Some(cell) = layer.placed else { return };
        let output = layer
            .bound_output
            .as_ref()
            .or(layer.output.as_ref())
            .or(self.primary_output.as_ref());
        let Some(name) = output
            .and_then(|output| self.outputs.info(output))
            .and_then(|info| info.name)
        else {
            return;
        };
        let coords = icon_positions::Coordinates {
            x: cell.0,
            y: cell.1,
        };
        if self.file_positions.set(key, &name, coords).is_ok() {
            self.file_positions_dirty = true;
        }
    }

    fn save_file_positions(&mut self) {
        if !self.file_positions_dirty {
            return;
        }
        let result =
            desktop_layout::file_state::FilePositions::default_path().and_then(|path| match path {
                Some(path) => {
                    desktop_layout::file_state::FilePositions::prepare_storage(&path)?;
                    self.file_positions.save_at(&path)
                }
                None => Ok(()),
            });
        match result {
            Ok(()) => self.file_positions_dirty = false,
            Err(error) => eprintln!("RicePlate: XDG position save refused: {error}"),
        }
    }

    fn open_desktop_root_menu(
        &mut self,
        canvas: usize,
        pointer: (f64, f64),
        qh: &QueueHandle<Self>,
    ) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let Some(layer) = self.desktop_canvases.get(canvas) else {
            return;
        };
        let output = layer
            .bound_output
            .clone()
            .or_else(|| self.primary_output.clone());
        let size = output
            .as_ref()
            .and_then(|output| self.logical_output_size(output))
            .unwrap_or(layer.size);
        let Some((x, y, flyout_left)) =
            desktop_context::root_placement_for(pointer, size, self.recipe.height, self.recipe.top)
        else {
            return;
        };
        self.icon_drag = None;
        self.close_desktop_keyboard_focus();
        self.desktop_selection.cancel();
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if self.calendar_state.visible {
            self.set_calendar_visible(false, qh);
        }
        if self.tray_popup_open() {
            self.set_tray_popup_visible(false, qh);
        }
        self.close_desktop_context();
        self.close_file_context();
        trace_desktop(format_args!("context menu opened at ({x}, {y})"));
        self.context_generation = self.context_generation.wrapping_add(1);
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-luna-desktop-context"),
            output.as_ref(),
        );
        surface.set_anchor(Anchor::TOP | Anchor::LEFT);
        surface.set_size(desktop_context::ROOT_WIDTH, desktop_context::ROOT_HEIGHT);
        surface.set_margin(y as i32, 0, 0, x as i32);
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        surface.commit();
        self.desktop_context = Some(DesktopContextLayer {
            surface,
            pool: None,
            configured: false,
            icon_index: usize::MAX,
            root: true,
            selected: DesktopContextAction::Open,
            hovered: None,
            pressed: None,
            root_menu: desktop_context::RootMenu::with_flyout_left(flyout_left),
            root_pressed: None,
            can_move: true,
            can_reset: true,
            properties: false,
            back_hovered: false,
            back_pressed: false,
        });
    }

    fn arrange_desktop_icons(
        &mut self,
        order: desktop_context::ArrangeBy,
        _qh: &QueueHandle<Self>,
    ) {
        use desktop_context::ArrangeBy;
        let mut snapshot: Vec<_> = self
            .icon_layers
            .iter()
            .enumerate()
            .filter_map(|(index, layer)| {
                layer.placed?;
                let output = layer
                    .bound_output
                    .as_ref()
                    .or(layer.output.as_ref())
                    .or(self.primary_output.as_ref())?;
                Some((
                    index,
                    self.icon_output_name(index),
                    self.logical_output_size(output)?,
                ))
            })
            .collect();
        // Sort shortcut icons by the requested XP Arrange Icons By criterion.
        snapshot.sort_by_cached_key(|(index, _, _)| {
            let icon = self
                .icon_layers
                .get(*index)
                .and_then(|layer| self.recipe.desktop_icons.get(layer.recipe_index));
            let label = icon.map(|i| i.label.to_lowercase()).unwrap_or_default();
            let action = icon.map(|i| i.action.to_lowercase()).unwrap_or_default();
            let idx = self
                .icon_layers
                .get(*index)
                .map_or(usize::MAX, |l| l.recipe_index);
            match order {
                ArrangeBy::Name => (0_usize, label, action),
                ArrangeBy::Type => (0_usize, action, label),
                ArrangeBy::Size => (label.len(), label, action),
                ArrangeBy::Modified => (idx, label, action),
            }
        });
        let mut groups: Vec<(Option<String>, (u32, u32), Vec<usize>)> = Vec::new();
        for (index, monitor, size) in snapshot {
            match groups.iter_mut().find(|group| group.0 == monitor) {
                Some(group) => group.2.push(index),
                None => groups.push((monitor, size, vec![index])),
            }
        }
        let grid = desktop_pointer::Grid::luna(self.recipe.top, self.recipe.height);
        for (monitor, size, members) in groups {
            let cells = desktop_pointer::arrange(
                &vec![desktop_pointer::Request::Default; members.len()],
                grid,
                size,
                self.recipe.top,
                self.recipe.height,
            );
            if let Some(name) = monitor.as_deref() {
                let mut outputs = self.icon_outputs.clone();
                self.luna_materialize_layout(&mut outputs, name);
                self.icon_outputs = outputs;
            }
            for (index, cell) in members.into_iter().zip(cells) {
                let Some((x, y)) = cell else { continue };
                let slot = self.icon_layers[index].recipe_index;
                match monitor.as_deref() {
                    Some(name) => {
                        let _ = self.icon_outputs.set(
                            name,
                            &self.recipe.desktop_icons,
                            slot,
                            icon_positions::Coordinates { x, y },
                        );
                    }
                    None => {
                        let icon = &mut self.recipe.desktop_icons[slot];
                        (icon.x, icon.y) = (x, y);
                    }
                }
            }
        }
        // Also re-sort file-backed desktop entries in memory according to `order`.
        if !self.file_layers.is_empty() {
            let root = self.file_desktop.clone();
            self.file_layers.sort_by_cached_key(|layer| {
                let name = layer.entry.key.name.to_string_lossy().to_lowercase();
                let kind_rank: u8 = match layer.entry.kind {
                    desktop_layout::inventory::Kind::Directory => 0,
                    desktop_layout::inventory::Kind::DesktopFile => 1,
                    desktop_layout::inventory::Kind::File => 2,
                    desktop_layout::inventory::Kind::Symlink => 3,
                };
                let ext = std::path::Path::new(&layer.entry.key.name)
                    .extension()
                    .and_then(|e| e.to_str())
                    .unwrap_or("")
                    .to_lowercase();
                let mtime_rev = root
                    .as_ref()
                    .and_then(|dir| std::fs::symlink_metadata(dir.join(&layer.entry.key.name)).ok())
                    .and_then(|m| m.modified().ok())
                    .and_then(|t| t.duration_since(std::time::UNIX_EPOCH).ok())
                    .map_or(u64::MAX, |d| u64::MAX.saturating_sub(d.as_secs()));
                match order {
                    ArrangeBy::Name => (0_u8, 0_u64, String::new(), name),
                    ArrangeBy::Size => (
                        kind_rank,
                        u64::MAX.saturating_sub(layer.entry.stamp.size),
                        String::new(),
                        name,
                    ),
                    ArrangeBy::Type => (kind_rank, 0_u64, ext, name),
                    ArrangeBy::Modified => (0_u8, mtime_rev, String::new(), name),
                }
            });
            self.file_positions = desktop_layout::file_state::FilePositions::default();
            self.file_positions_dirty = true;
        }
        self.icon_position_dirty = true;
        self.reflow_icons();
        self.save_icon_positions();
    }

    fn choose_desktop_root_command(
        &mut self,
        command: desktop_context::RootCommand,
        qh: &QueueHandle<Self>,
    ) {
        use desktop_context::RootCommand;
        use luna_desktop_ipc::Request;
        self.close_desktop_context();
        match command {
            RootCommand::ArrangeBy(order) => self.arrange_desktop_icons(order, qh),
            RootCommand::Refresh => self.handle_luna_desktop_request(Request::Refresh, qh),
            RootCommand::NewFolder => self.handle_luna_desktop_request(Request::NewFolder, qh),
            RootCommand::NewTextDocument => {
                self.handle_luna_desktop_request(Request::NewTextDocument, qh)
            }
            RootCommand::Properties => self.handle_luna_desktop_request(Request::Properties, qh),
        }
    }

    fn close_desktop_context(&mut self) {
        self.context_focused = false;
        // Drop the real, strictly bounded layer-shell surface. A hidden
        // full-output input region is never allocated or left behind.
        self.desktop_context = None;
    }

    fn open_desktop_context(&mut self, index: usize, pointer: (f64, f64), qh: &QueueHandle<Self>) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        let Some(icon) = self.icon_layers.get(index) else {
            return;
        };
        let Some(position) = icon.placed else {
            return;
        };
        let Some(output) = shortcut_focus::resolved_output(
            icon.bound_output.as_ref(),
            icon.output.as_ref(),
            self.primary_output.as_ref(),
        )
        .cloned() else {
            return;
        };
        let Some(size) = self.logical_output_size(&output) else {
            return;
        };
        let Some((x, y)) = desktop_context::placement(
            position,
            pointer,
            size,
            self.recipe.height,
            self.recipe.top,
        ) else {
            return;
        };
        let recipe_index = icon.recipe_index;
        let mut output_names: Vec<_> = self
            .icon_layers
            .iter()
            .filter(|layer| layer.recipe_index == recipe_index)
            .filter_map(|layer| {
                let output = layer
                    .bound_output
                    .as_ref()
                    .or(layer.output.as_ref())
                    .or(self.primary_output.as_ref())?;
                self.logical_output_size(output)?;
                self.outputs.info(output)?.name
            })
            .collect();
        output_names.sort();
        output_names.dedup();
        let can_move = output_names.len() > 1;
        // Only named-output overrides can be reset safely. Never claim to
        // restore source coordinates from an already mutated global recipe.
        let can_reset = self.icon_output_name(index).is_some_and(|name| {
            self.icon_outputs
                .can_reset_position(&name, &self.recipe.desktop_icons, recipe_index)
        });
        self.icon_drag = None;
        self.close_desktop_keyboard_focus();
        self.desktop_selection.cancel();
        self.select_luna_icon(index);
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if self.calendar_state.visible {
            self.set_calendar_visible(false, qh);
        }
        if self.tray_popup_open() {
            self.set_tray_popup_visible(false, qh);
        }
        self.close_desktop_context();
        self.close_file_context();
        self.context_generation = self.context_generation.wrapping_add(1);
        let surface = self.layer_shell.create_layer_surface(
            qh,
            self.compositor.create_surface(qh),
            Layer::Overlay,
            Some("riceplate-luna-shortcut-context"),
            Some(&output),
        );
        surface.set_anchor(Anchor::TOP | Anchor::LEFT);
        surface.set_size(desktop_context::WIDTH, desktop_context::HEIGHT);
        surface.set_margin(y as i32, 0, 0, x as i32);
        surface.set_exclusive_zone(-1);
        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
        surface.commit();
        self.desktop_context = Some(DesktopContextLayer {
            surface,
            pool: None,
            configured: false,
            icon_index: index,
            root: false,
            selected: DesktopContextAction::Open,
            hovered: None,
            pressed: None,
            root_menu: desktop_context::RootMenu::default(),
            root_pressed: None,
            can_move,
            can_reset,
            properties: false,
            back_hovered: false,
            back_pressed: false,
        });
    }

    fn choose_desktop_context(&mut self, action: DesktopContextAction, qh: &QueueHandle<Self>) {
        let Some(menu) = self.desktop_context.as_ref() else {
            return;
        };
        let index = menu.icon_index;
        if !action.enabled(menu.can_move, menu.can_reset) {
            return;
        }
        if menu.root {
            self.choose_desktop_root_command(desktop_context::root_command(action), qh);
            return;
        }
        if action == DesktopContextAction::Properties {
            self.context_generation = self.context_generation.wrapping_add(1);
            if let Some(menu) = self.desktop_context.as_mut() {
                menu.properties = true;
                menu.hovered = None;
                menu.pressed = None;
                menu.back_hovered = false;
                menu.back_pressed = false;
            }
            self.redraw_desktop_context();
            return;
        }
        let Some(icon) = self.icon_layers.get(index) else {
            self.close_desktop_context();
            return;
        };
        let icon_action = self.recipe.desktop_icons[icon.recipe_index].action.clone();
        self.close_desktop_context();
        match action {
            DesktopContextAction::Open => self.activate_action(&icon_action, qh),
            DesktopContextAction::NextDisplay => self.assign_icon_to_next_output(index),
            DesktopContextAction::AllDisplays => self.mirror_icon_on_all_outputs(index),
            DesktopContextAction::ResetPosition => self.reset_icon_position(index),
            DesktopContextAction::Properties => unreachable!("read-only view handled above"),
        }
    }

    fn redraw_desktop_context(&mut self) {
        let Some(menu) = self.desktop_context.as_mut() else {
            return;
        };
        if !menu.configured {
            return;
        }
        let Some(pool) = menu.pool.as_mut() else {
            return;
        };
        let logical = if menu.root {
            (desktop_context::ROOT_WIDTH, desktop_context::ROOT_HEIGHT)
        } else {
            (desktop_context::WIDTH, desktop_context::HEIGHT)
        };
        let plan = self
            .surface_scales
            .prepare(menu.surface.wl_surface(), logical);
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(value) => value,
            Err(error) => {
                eprintln!("RicePlate: desktop context buffer unavailable: {error}");
                self.close_desktop_context();
                return;
            }
        };
        let details = self
            .icon_layers
            .get(menu.icon_index)
            .and_then(|layer| self.recipe.desktop_icons.get(layer.recipe_index))
            .map(|icon| (icon.label.as_str(), icon.action.as_str()));
        raster::with_paint_scale(plan.scale120, || {
            if menu.root {
                paint_desktop_root(canvas, &self.recipe, &menu.root_menu);
                return;
            }
            paint_desktop_context(
                canvas,
                &self.recipe,
                menu.selected,
                menu.hovered,
                menu.can_move,
                menu.can_reset,
                menu.properties,
                details,
                menu.back_hovered,
                menu.root,
            )
        });
        let surface = menu.surface.wl_surface();
        if menu.root {
            // Only the visible column and open flyout take input; the rest of
            // the surface is transparent and click-through.
            if let Ok(region) = Region::new(&self.compositor) {
                for (x, y, w, h) in desktop_context::root_input_rects_for(
                    menu.root_menu.open,
                    menu.root_menu.flyout_left,
                ) {
                    region.add(x as i32, y as i32, w as i32, h as i32);
                }
                surface.set_input_region(Some(region.wl_region()));
            }
        }
        self.surface_scales.apply(surface, logical, plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: desktop context attach failed: {error}");
            self.close_desktop_context();
            return;
        }
        menu.surface.commit();
    }

    fn panel_pointer_visual(&self, surface: &wl_surface::WlSurface) -> PanelPointerVisual {
        if self.recipe.id != "xp-luna-columns" {
            return PanelPointerVisual::default();
        }
        let for_surface = |entry: &Option<(wl_surface::WlSurface, Hit)>| {
            entry
                .as_ref()
                .and_then(|(owner, hit)| (owner == surface).then_some(*hit))
        };
        PanelPointerVisual {
            hovered: for_surface(&self.hovered_panel),
            pressed: for_surface(&self.pressed_panel),
        }
    }

    fn active_menu_size(&self) -> (u32, u32) {
        self.active_menu
            .as_ref()
            .and_then(|active| {
                self.menu_layer
                    .iter()
                    .chain(self.menu_mirrors.iter())
                    .find(|layer| layer.surface.wl_surface() == active)
            })
            .map_or((native_menu::WIDTH, native_menu::HEIGHT), |layer| {
                layer.size
            })
    }

    fn accessibility_model(&self) -> accessibility::Model {
        use accessibility::{Model, Target, ROOT};

        let mut model = Model::new();
        let groups = self.grouped_tasks();
        let panels = std::iter::once((self.width, self.task_offset)).chain(
            self.mirrors
                .iter()
                .map(|panel| (panel.width, panel.task_offset)),
        );
        for (panel_index, (width, offset)) in panels.enumerate() {
            if width == 0 {
                continue;
            }
            let base = 10_000 + panel_index as u64 * 500;
            model.add(
                base,
                ROOT,
                AccessibleRole::Toolbar,
                format!("RicePlate panel on monitor {}", panel_index + 1),
                None,
            );
            let widgets = recipe::layout(&self.recipe, width, groups.len());
            for placed in widgets.into_iter().filter(|item| item.x < width) {
                match placed.widget {
                    Widget::Launcher => model.add(
                        base + 1,
                        base,
                        AccessibleRole::Button,
                        ui_language::t("Open applications"),
                        Some(Target::Launcher(panel_index)),
                    ),
                    Widget::Action(index) => {
                        if let Some(action) = self.recipe.actions.get(index as usize) {
                            let control = action
                                .control
                                .then(|| ControlAction::from_id(&action.id))
                                .flatten();
                            let feedback = control.map(|item| {
                                ControlFeedback::snapshot(
                                    item,
                                    &self.system_status,
                                    self.control_pending,
                                    self.control_result,
                                    self.control_sender.is_some(),
                                )
                            });
                            let name = if let Some((item, state)) = control.zip(feedback) {
                                format!(
                                    "{}, {}, {}",
                                    action.label,
                                    item.state_label(&self.system_status),
                                    ui_language::t(state.accessibility_label())
                                )
                            } else {
                                action.label.clone()
                            };
                            model.add(
                                base + 30 + index as u64,
                                base,
                                AccessibleRole::Button,
                                name,
                                feedback
                                    .is_none_or(ControlFeedback::is_actionable)
                                    .then(|| Target::PanelAction(action.id.clone())),
                            );
                        }
                    }
                    Widget::Clock => model.add(
                        base + 2,
                        base,
                        AccessibleRole::Button,
                        if self.recipe.id == "xp-luna-columns" {
                            ui_language::tf("Clock {}, open Date and Time", &[&self.clock])
                        } else {
                            ui_language::tf("Clock {}, open calendar", &[&self.clock])
                        },
                        Some(Target::Clock),
                    ),
                    Widget::Tasks => {
                        if let Some(view) =
                            recipe::task_view(&self.recipe, width, groups.len(), offset)
                        {
                            let end = (view.start + view.slots).min(groups.len());
                            for (offset_idx, group) in groups[view.start..end].iter().enumerate() {
                                let index = view.start + offset_idx;
                                model.add(
                                    base + 100 + index as u64,
                                    base,
                                    AccessibleRole::Button,
                                    format!(
                                        "{}{}",
                                        group.label,
                                        if group.active { ", active" } else { "" }
                                    ),
                                    Some(Target::Task(index)),
                                );
                            }
                        }
                    }
                    Widget::Tray => {
                        for slot in 0..self.tray_keyboard_slots() {
                            let (label, action) = if let Some(item) = self.tray_state.item_at(slot)
                            {
                                (
                                    ui_language::tf("System tray: {}", &[&item.title]),
                                    Some(Target::Tray(slot)),
                                )
                            } else if self.tray_state.overflow_count() > 0 {
                                (
                                    format!("{} more tray icons", self.tray_state.overflow_count()),
                                    Some(Target::Tray(slot)),
                                )
                            } else {
                                continue;
                            };
                            model.add(
                                base + 300 + slot as u64,
                                base,
                                AccessibleRole::Button,
                                label,
                                action,
                            );
                        }
                    }
                    Widget::Network | Widget::Audio | Widget::Battery | Widget::Bluetooth => {
                        let luna = self.recipe.id == "xp-luna-columns";
                        let (number, label) = match placed.widget {
                            Widget::Network => (
                                5,
                                ui_language::tf(
                                    "Network: {}",
                                    &[&self.system_status.network.label()],
                                ) + &self.failed_control_note(&[ControlAction::WifiToggle]),
                            ),
                            Widget::Audio => (
                                6,
                                ui_language::tf("Audio: {}", &[&self.system_status.audio.label()])
                                    + &self.failed_control_note(&[
                                        ControlAction::AudioMute,
                                        ControlAction::AudioDown,
                                        ControlAction::AudioUp,
                                    ]),
                            ),
                            Widget::Bluetooth => (
                                8,
                                ui_language::tf(
                                    "Bluetooth: {}",
                                    &[&self.system_status.bluetooth.label()],
                                ),
                            ),
                            _ => (7, ui_language::tf("Battery: {}", &[&self.power.label()])),
                        };
                        let opens_menu = luna;
                        model.add(
                            base + number,
                            base,
                            if opens_menu {
                                AccessibleRole::Button
                            } else {
                                AccessibleRole::Status
                            },
                            label,
                            opens_menu.then_some(Target::Status(placed.widget)),
                        );
                    }
                    Widget::Keyboard => model.add(
                        base + 9,
                        base,
                        AccessibleRole::Button,
                        ui_language::tf(
                            "Keyboard layout: {}",
                            &[&self
                                .layout_state
                                .as_ref()
                                .map_or_else(String::new, |state| {
                                    luna_keyboard::label(&state.active)
                                })],
                        ),
                        Some(Target::Status(Widget::Keyboard)),
                    ),
                    Widget::Label(index) => {
                        if let Some(label) = self.recipe.labels.get(index as usize) {
                            model.add(
                                base + 20 + index as u64,
                                base,
                                AccessibleRole::Label,
                                label.clone(),
                                None,
                            );
                        }
                    }
                    Widget::Gap(_) | Widget::Divider(_) => {}
                }
            }
        }
        // The transient notice/OSD is exposed exactly while it is painted: the
        // same text, as an alert for a failure and a passive status otherwise.
        if self.osd_layer.is_some() {
            if let Some(notice) = self.osd_state.current.as_ref() {
                // A fresh node ID per presented notice: AccessKit announces a
                // live node when it is ADDED, so a level change while the OSD
                // is up must replace the node rather than edit it in place.
                model.add_live(
                    70_000 + self.osd_state.generation() % 2,
                    ROOT,
                    if notice.alert {
                        AccessibleRole::Alert
                    } else {
                        AccessibleRole::Status
                    },
                    notice.accessible_label(),
                    if notice.alert {
                        accesskit::Live::Assertive
                    } else {
                        accesskit::Live::Polite
                    },
                );
            }
        }
        if self.icon_layers.iter().any(|layer| layer.placed.is_some()) {
            model.add(
                30_000,
                ROOT,
                AccessibleRole::Group,
                ui_language::t("Desktop shortcuts"),
                None,
            );
            for (index, icon) in self.icon_layers.iter().enumerate() {
                if icon.placed.is_none() {
                    continue;
                }
                if let Some(item) = self.recipe.desktop_icons.get(icon.recipe_index) {
                    let assignment = self
                        .icon_outputs
                        .owner(icon.recipe_index)
                        .map_or("mirrored on all displays", |_| "assigned to one display");
                    let selection_state = if self.recipe.id == "xp-luna-columns" {
                        if self.desktop_selection.is_selected(index) {
                            ", selected"
                        } else {
                            ", not selected"
                        }
                    } else {
                        ""
                    };
                    model.add(
                        30_100 + index as u64,
                        30_000,
                        AccessibleRole::Button,
                        format!(
                            "{}, {}{}; F6 next display, F7 all displays",
                            item.label, assignment, selection_state
                        ),
                        Some(Target::DesktopIcon(index)),
                    );
                }
            }
        }
        if let Some(menu) = self
            .file_context
            .as_ref()
            .filter(|menu| menu.properties.is_none())
        {
            // Same enabled set and effect as the painted XDG file menu. The
            // entry key binds each action to the exact file.
            model.add(
                33_000,
                ROOT,
                AccessibleRole::Menu,
                ui_language::t("File actions"),
                None,
            );
            for item in desktop_file_menu::Item::ALL {
                model.add(
                    33_100 + item.index() as u64,
                    33_000,
                    AccessibleRole::MenuItem,
                    item.label(),
                    item.enabled(menu.kind).then(|| Target::FileContextAction {
                        entry: menu.entry.clone(),
                        item,
                    }),
                );
            }
            if self.file_context_focused {
                model.focus = 33_100 + menu.selected.index() as u64;
            }
        }
        if let Some(menu) = self.desktop_context.as_ref() {
            if menu.properties {
                model.add(
                    32_000,
                    ROOT,
                    AccessibleRole::Dialog,
                    ui_language::t("Shortcut properties"),
                    None,
                );
                if let Some(item) = self
                    .icon_layers
                    .get(menu.icon_index)
                    .and_then(|layer| self.recipe.desktop_icons.get(layer.recipe_index))
                {
                    let (kind, destination) = desktop_context::details(&item.action);
                    model.add(
                        32_001,
                        32_000,
                        AccessibleRole::Label,
                        ui_language::tf(
                            "Name: {}; Type: {}; {}",
                            &[&item.label, &kind, &destination],
                        ),
                        None,
                    );
                }
                model.add(
                    32_900,
                    32_000,
                    AccessibleRole::Button,
                    ui_language::t("Back to shortcut actions"),
                    Some(Target::DesktopContextBack {
                        icon: menu.icon_index,
                        generation: self.context_generation,
                    }),
                );
                if self.context_focused {
                    model.focus = 32_900;
                }
            } else {
                model.add(
                    32_000,
                    ROOT,
                    AccessibleRole::Menu,
                    if menu.root {
                        ui_language::t("Desktop actions")
                    } else {
                        ui_language::t("Shortcut actions")
                    },
                    None,
                );
                for action in DesktopContextAction::ALL {
                    model.add(
                        32_100 + action.index() as u64,
                        32_000,
                        AccessibleRole::MenuItem,
                        if menu.root {
                            desktop_context::root_label(action)
                        } else {
                            action.label()
                        },
                        action.enabled(menu.can_move, menu.can_reset).then_some(
                            Target::DesktopContextAction {
                                icon: menu.icon_index,
                                generation: self.context_generation,
                                action,
                            },
                        ),
                    );
                }
                if self.context_focused {
                    model.focus = 32_100 + menu.selected.index() as u64;
                }
            }
        }
        if self
            .widget_layers
            .iter()
            .any(|layer| layer.placed.is_some())
        {
            model.add(
                31_000,
                ROOT,
                AccessibleRole::Group,
                ui_language::t("Desktop widgets"),
                None,
            );
            for (index, layer) in self.widget_layers.iter().enumerate() {
                if layer.placed.is_none() {
                    continue;
                }
                if let Some(widget) = self
                    .recipe
                    .composition
                    .as_ref()
                    .and_then(|composition| composition.widgets.get(layer.recipe_index))
                {
                    let description = match &widget.kind {
                        recipe::DesktopWidgetKind::Clock => {
                            ui_language::tf("Time: {}", &[&self.clock])
                        }
                        recipe::DesktopWidgetKind::Date => ui_language::tf(
                            "Date: {}",
                            &[&ui_language::session().short_date(Local::now().date_naive())],
                        ),
                        recipe::DesktopWidgetKind::System => ui_language::tf(
                            "Network: {}, Audio: {}",
                            &[
                                &self.system_status.network.label(),
                                &self.system_status.audio.label(),
                            ],
                        ),
                        recipe::DesktopWidgetKind::Network => {
                            ui_language::tf("Network: {}", &[&self.system_status.network.label()])
                        }
                        recipe::DesktopWidgetKind::Audio => {
                            ui_language::tf("Audio: {}", &[&self.system_status.audio.label()])
                        }
                        recipe::DesktopWidgetKind::Battery => {
                            ui_language::tf("Battery: {}", &[&self.power.label()])
                        }
                        recipe::DesktopWidgetKind::Bluetooth => ui_language::tf(
                            "Bluetooth: {}",
                            &[&self.system_status.bluetooth.label()],
                        ),
                        recipe::DesktopWidgetKind::Text(value) => value.clone(),
                        recipe::DesktopWidgetKind::Action(action) => {
                            format!(
                                "{}, {}",
                                widget.title.as_deref().unwrap_or(ui_language::t("Action")),
                                self.desktop_action_state(action)
                            )
                        }
                    };
                    let (role, target) = match &widget.kind {
                        recipe::DesktopWidgetKind::Text(_) => (AccessibleRole::Label, None),
                        recipe::DesktopWidgetKind::Action(action) => (
                            AccessibleRole::Button,
                            self.desktop_action_enabled(action)
                                .then_some(Target::DesktopWidget(index)),
                        ),
                        _ => (AccessibleRole::Status, None),
                    };
                    model.add(31_100 + index as u64, 31_000, role, description, target);
                }
            }
        }
        if self.menu_state.visible && self.active_menu.is_some() {
            if self.notification_state.open {
                let popup_size = self.active_menu_size();
                let compact = native_menu::compact_layout(popup_size);
                let lang = self.notification_state.language;
                model.add(
                    22_000,
                    ROOT,
                    AccessibleRole::Dialog,
                    ricepop_text::dialog_name(lang),
                    None,
                );
                if self.notification_state.detail_id.is_none() {
                    model.add(
                        22_100,
                        22_000,
                        AccessibleRole::Tab,
                        ricepop_text::tab_active_name(lang, self.notification_state.notices.len()),
                        Some(Target::NotificationTab(false)),
                    );
                    model.add(
                        22_101,
                        22_000,
                        AccessibleRole::Tab,
                        ricepop_text::tab_past_name(lang, self.notification_state.history.len()),
                        Some(Target::NotificationTab(true)),
                    );
                }
                if self.notification_state.sync_error {
                    model.add(
                        22_151,
                        22_000,
                        AccessibleRole::Status,
                        ricepop_text::host_unavailable_retrying(lang),
                        None,
                    );
                }
                if let Some((first, last, total)) = self
                    .notification_state
                    .list_page_status(compact.then_some(popup_size))
                {
                    model.add(
                        22_152,
                        22_000,
                        AccessibleRole::Status,
                        ricepop_text::page_status(lang, first, last, total),
                        None,
                    );
                }
                if self.notification_state.loading {
                    model.add(
                        22_150,
                        22_000,
                        AccessibleRole::Status,
                        ricepop_text::loading_name(lang),
                        None,
                    );
                } else if let Some(error) = self.notification_state.error {
                    model.add(
                        22_150,
                        22_000,
                        AccessibleRole::Alert,
                        ricepop_text::error(lang, error),
                        None,
                    );
                } else if let Some(detail) = self.notification_state.detail_notice() {
                    model.add(
                        22_160,
                        22_000,
                        AccessibleRole::Group,
                        ricepop_text::detail_group(lang, &detail.app_name),
                        None,
                    );
                    model.add(
                        22_161,
                        22_160,
                        AccessibleRole::Label,
                        detail.summary.clone(),
                        None,
                    );
                    model.add(
                        22_162,
                        22_160,
                        AccessibleRole::Label,
                        detail.body.clone(),
                        None,
                    );
                    if (if compact {
                        self.notification_state.compact_body_page_count(popup_size)
                    } else {
                        self.notification_state.body_page_count()
                    }) > 1
                    {
                        model.add(
                            22_163,
                            22_160,
                            AccessibleRole::Button,
                            ricepop_text::previous_page(lang),
                            Some(Target::NotificationBodyPage(-1)),
                        );
                        model.add(
                            22_164,
                            22_160,
                            AccessibleRole::Button,
                            ricepop_text::next_page(lang),
                            Some(Target::NotificationBodyPage(1)),
                        );
                    }
                    if !self.notification_state.show_history {
                        let first = if compact {
                            self.notification_state.compact_first_action_row(popup_size)
                        } else {
                            self.notification_state.first_action_row()
                        };
                        let rows = if compact {
                            ricepop::compact_action_rows(popup_size)
                        } else {
                            ricepop::VISIBLE_ROWS
                        };
                        for (index, action) in
                            detail.actions.iter().enumerate().skip(first).take(rows)
                        {
                            model.add(
                                22_300 + index as u64,
                                22_160,
                                AccessibleRole::Button,
                                action.label.clone(),
                                Some(Target::NotificationInvoke(detail.id, action.key.clone())),
                            );
                        }
                    }
                } else {
                    let first = if compact {
                        self.notification_state.compact_first_row(popup_size)
                    } else {
                        self.notification_state.first_row()
                    };
                    let rows = if compact {
                        ricepop::compact_rows(popup_size)
                    } else {
                        ricepop::VISIBLE_ROWS
                    };
                    for (index, notice) in self
                        .notification_state
                        .visible_notices()
                        .iter()
                        .enumerate()
                        .skip(first)
                        .take(rows)
                    {
                        model.add(
                            22_200 + index as u64,
                            22_000,
                            AccessibleRole::Button,
                            ricepop_text::view_row(lang, &notice.app_name, &notice.summary),
                            Some(Target::NotificationSelect(index)),
                        );
                        if let Some(node) = model.elements.last_mut() {
                            node.description = Some(
                                notice
                                    .body
                                    .chars()
                                    .filter(|character| !character.is_control())
                                    .take(512)
                                    .collect(),
                            );
                        }
                    }
                }
                model.add(
                    22_900,
                    22_000,
                    AccessibleRole::Button,
                    ricepop_text::back_name(lang, self.notification_state.detail_id.is_some()),
                    Some(Target::NotificationBack),
                );
                model.add(
                    22_901,
                    22_000,
                    AccessibleRole::Button,
                    ricepop_text::refresh_name(lang),
                    Some(Target::NotificationRefresh),
                );
                if let Some(id) = self.notification_state.selected_id() {
                    model.add(
                        22_902,
                        22_000,
                        AccessibleRole::Button,
                        ricepop_text::dismiss_name(lang),
                        Some(Target::NotificationDismiss(id)),
                    );
                }
                if self.menu_focused {
                    model.focus = if self.notification_state.detail_id.is_some() {
                        if self.notification_state.selected_action().is_some() {
                            22_300 + self.notification_state.selected_action as u64
                        } else {
                            22_900
                        }
                    } else if !self.notification_state.visible_notices().is_empty()
                        && self.notification_state.selected
                            < self.notification_state.visible_notices().len()
                        && !self.notification_state.loading
                        && self.notification_state.error.is_none()
                    {
                        22_200 + self.notification_state.selected as u64
                    } else {
                        22_900
                    };
                }
            } else if let Some(menu) = self.recipe.menu.as_ref() {
                model.add(20_000, ROOT, AccessibleRole::Menu, menu.title.clone(), None);
                let active_size = self
                    .active_menu
                    .as_ref()
                    .and_then(|active| {
                        self.menu_layer
                            .iter()
                            .chain(self.menu_mirrors.iter())
                            .find(|layer| layer.surface.wl_surface() == active)
                    })
                    .map(|layer| layer.size)
                    .unwrap_or((native_menu::WIDTH, native_menu::HEIGHT));
                let compact = native_menu::compact_layout(active_size);
                let columns = menu.presentation == recipe::MenuPresentation::Columns
                    && self.menu_state.view == native_menu::View::Groups
                    && !compact;
                let rows = if compact {
                    native_menu::compact_visible_actions(active_size)
                } else if columns {
                    8
                } else {
                    native_menu::VISIBLE_ACTIONS
                };
                let group_role =
                    if menu.presentation == recipe::MenuPresentation::Sidebar && !compact {
                        AccessibleRole::Button
                    } else {
                        AccessibleRole::Tab
                    };
                // Full two-column presentation contains section headings,
                // not interactive group tabs. Do not expose invisible controls.
                if !columns {
                    for (index, group) in menu.groups.iter().enumerate() {
                        model.add(
                            20_100 + index as u64,
                            20_000,
                            group_role,
                            group.title.clone(),
                            Some(Target::MenuGroup(index)),
                        );
                    }
                }
                if let Some(sections) = self.menu_state.composed_sections(menu).filter(|_| !compact)
                {
                    for (index, section) in sections.iter().enumerate() {
                        model.add(
                            20_300 + index as u64,
                            20_000,
                            AccessibleRole::Label,
                            section.title.to_string(),
                            None,
                        );
                    }
                }
                let menu_actions = self.menu_state.actions(menu);
                let selected_action_exists = self.menu_state.selected < menu_actions.len();
                let first = if columns {
                    0
                } else {
                    self.menu_state.first_action_row_for(rows)
                };
                // An open All Programs cascade is exposed by its own rows below.
                let listed = if menu.start.is_some() && self.menu_state.flyout().programs {
                    0
                } else {
                    rows
                };
                for (index, action) in menu_actions
                    .into_iter()
                    .enumerate()
                    .skip(first)
                    .take(listed)
                {
                    let pending = recipe::START_MENU_ACTIONS.contains(&action)
                        && !self.menu_state.action_available(action, logout_available());
                    let (label, enabled) = if pending {
                        (
                            match self.menu_state.unavailable_reason(action) {
                                Some(reason) => {
                                    format!(
                                        "{}, unavailable: {reason}",
                                        self.menu_state.label(action)
                                    )
                                }
                                None => format!("{}, unavailable", self.menu_state.label(action)),
                            },
                            false,
                        )
                    } else {
                        ControlFeedback::menu_accessibility(
                            action,
                            self.menu_state.label(action),
                            &self.system_status,
                            self.control_pending,
                            self.control_result,
                            self.control_sender.is_some(),
                            logout_available(),
                        )
                    };
                    model.add(
                        20_500 + index as u64,
                        20_000,
                        AccessibleRole::Button,
                        label,
                        enabled.then(|| Target::MenuAction(action.to_string())),
                    );
                }
                // Search and All Programs accept compositor-delivered text,
                // so expose a *real* transient TextInput/TextRun to AT-SPI,
                // not only a button with a dynamic announcement. Its caret is
                // at the editor's grapheme boundary; the query disappears
                // when the menu closes or returns to a nonediting view.
                if matches!(
                    self.menu_state.view,
                    native_menu::View::Search | native_menu::View::Programs
                ) {
                    let label = if self.menu_state.view == native_menu::View::Programs {
                        ui_language::t("Filter installed apps")
                    } else {
                        ui_language::t("Search applications and actions")
                    };
                    model.add_text_input(
                        20_950,
                        20_000,
                        label,
                        &self.menu_state.displayed_query(),
                        self.menu_state.search_caret(),
                        self.menu_state.search_anchor(),
                    );
                }
                model.add(
                    20_980,
                    20_000,
                    AccessibleRole::Label,
                    self.menu_state.accessible_summary(menu, rows),
                    None,
                );
                // LX4: cascade rows (categories, programs, recent documents).
                let mut cascade_focus = None;
                for (column_index, column) in
                    self.menu_state.flyout_columns(menu).iter().enumerate()
                {
                    let kind = match column.kind {
                        native_menu::FlyoutKind::Categories => ui_language::t("All Programs"),
                        native_menu::FlyoutKind::Programs => ui_language::t("Programs"),
                        native_menu::FlyoutKind::Recent => ui_language::t("My Recent Documents"),
                    };
                    let column_id = 21_000 + column_index as u64 * 100;
                    model.add(
                        column_id,
                        20_000,
                        AccessibleRole::Menu,
                        kind.to_owned(),
                        None,
                    );
                    for (visible, row) in column.rows.iter().enumerate() {
                        let index = column.first + visible;
                        let (label, target) = match row {
                            native_menu::FlyoutRow::Category(category, count) => (
                                ui_language::tf(
                                    "{} submenu, {} programs",
                                    &[&self.menu_state.category_label(*category), &count],
                                ),
                                Some(Target::StartFlyout(column_index as u8, index)),
                            ),
                            native_menu::FlyoutRow::App(action) => (
                                self.menu_state.label(action).to_owned(),
                                Some(Target::StartFlyout(column_index as u8, index)),
                            ),
                            native_menu::FlyoutRow::Document(document) => (
                                format!("{}, recent document", document.name),
                                Some(Target::StartFlyout(column_index as u8, index)),
                            ),
                            native_menu::FlyoutRow::Note(note) => ((*note).to_owned(), None),
                        };
                        let role = if target.is_some() {
                            AccessibleRole::Button
                        } else {
                            AccessibleRole::Label
                        };
                        // The category column keeps AT focus on the live
                        // All Programs filter field (type-to-filter).
                        if column.focused
                            && column.kind != native_menu::FlyoutKind::Categories
                            && column.selected == Some(index)
                            && target.is_some()
                        {
                            cascade_focus = Some(column_id + 1 + visible as u64);
                        }
                        model.add(
                            column_id + 1 + visible as u64,
                            column_id,
                            role,
                            label,
                            target,
                        );
                    }
                }
                if menu.start.is_none() {
                    model.add(
                        20_985,
                        20_000,
                        AccessibleRole::Button,
                        match self.menu_state.search_button_label() {
                            "Find" => ui_language::t("Find applications and actions"),
                            "Clear" => ui_language::t("Clear search query"),
                            _ => ui_language::t("Back to menu groups"),
                        },
                        Some(Target::MenuSearch),
                    );
                    model.add(
                        20_990,
                        20_000,
                        AccessibleRole::Button,
                        if self.menu_state.view == native_menu::View::Saved {
                            ui_language::t("Back to menu groups")
                        } else {
                            ui_language::t("Show saved actions")
                        },
                        Some(Target::MenuSaved),
                    );
                }
                // The opt-in full-size Luna footer contains two additional
                // genuine buttons. Expose their own AT-SPI nodes; compact and
                // palette-free menu trees must not announce invisible controls.
                if menu.presentation == recipe::MenuPresentation::Columns
                    && menu.palette.is_some()
                    && !compact
                {
                    model.add(
                        20_993,
                        20_000,
                        AccessibleRole::Button,
                        ui_language::t("Lock screen (Start footer)"),
                        Some(Target::MenuAction("lock".to_string())),
                    );
                    let can_logout = logout_available();
                    model.add(
                        20_994,
                        20_000,
                        AccessibleRole::Button,
                        if can_logout {
                            ui_language::t("Log off (Start footer)")
                        } else {
                            ui_language::t("Log off unavailable (Start footer)")
                        },
                        can_logout.then(|| Target::MenuAction("logout".to_string())),
                    );
                }
                model.add(
                    20_999,
                    20_000,
                    AccessibleRole::Button,
                    ui_language::t("Close menu"),
                    Some(Target::MenuClose),
                );
                if self.menu_focused {
                    // The menu surface has real wl_keyboard focus. While its
                    // query is editing, the semantic AT focus belongs to the
                    // live search field, not an unrelated selected result.
                    model.focus = if let Some(id) =
                        cascade_focus.filter(|_| self.menu_state.search.is_empty())
                    {
                        // Keyboard focus is in an open Start cascade row.
                        id
                    } else if matches!(
                        self.menu_state.view,
                        native_menu::View::Search | native_menu::View::Programs
                    ) {
                        20_950
                    } else if selected_action_exists {
                        20_500 + self.menu_state.selected as u64
                    } else {
                        20_999
                    };
                }
            }
        }
        if let Some(dialog) = self.luna_dialog.as_ref().filter(|dialog| dialog.configured) {
            // The editable modal is a real accessible text field with a
            // grapheme-aligned caret. Private Run text exists only inside this
            // transient AT-SPI tree while the modal is open and compositor
            // keyboard focus still controls editing and execution.
            let (title, label) = match dialog.state.kind {
                luna_dialog::Kind::Run => (ui_language::t("Run"), Some(ui_language::t("Command"))),
                luna_dialog::Kind::FileRename => (
                    ui_language::t("Rename File"),
                    Some(ui_language::t("File name")),
                ),
                luna_dialog::Kind::FileTrash => (ui_language::t("Move to Recycle Bin"), None),
                luna_dialog::Kind::Help => (ui_language::t("Help and Support"), None),
                luna_dialog::Kind::TurnOff => (ui_language::t("Turn Off Computer"), None),
                luna_dialog::Kind::LogOff => (ui_language::t("Log Off"), None),
                luna_dialog::Kind::CloseApps => (ui_language::t("Waiting for programs"), None),
            };
            model.add(60_000, ROOT, AccessibleRole::Dialog, title, None);
            if dialog.state.is_session() {
                // Every visible button, with its real state in its name. A
                // disabled or still-checking button has no action target.
                for (index, &choice) in dialog.state.choices().iter().enumerate() {
                    let id = 60_300 + index as u64;
                    let name = match dialog.state.availability(choice) {
                        luna_dialog::Avail::Enabled => choice.label().to_owned(),
                        luna_dialog::Avail::NeedsAuth => {
                            ui_language::tf("{} (asks for authorization)", &[&choice.label()])
                        }
                        luna_dialog::Avail::Loading => {
                            ui_language::tf("{} (checking)", &[&choice.label()])
                        }
                        luna_dialog::Avail::Disabled(reason) => ui_language::tf(
                            "{} (unavailable: {})",
                            &[&choice.label(), &ui_language::t(reason)],
                        ),
                    };
                    let usable = dialog.state.availability(choice).usable();
                    model.add(
                        id,
                        60_000,
                        AccessibleRole::Button,
                        name,
                        usable.then_some(Target::DialogChoice(dialog.state.kind, index as u8)),
                    );
                }
                model.add(
                    60_350,
                    60_000,
                    AccessibleRole::Label,
                    dialog.state.session_status(),
                    None,
                );
                if self.luna_dialog_focused {
                    model.focus = 60_300 + dialog.state.focus as u64;
                }
            }
            // The visible OK/Rename/Trash/Close and Cancel buttons are real
            // accessible controls with the same effect as the pointer.
            let primary = luna_dialog_primary_label(dialog.state.kind);
            if !dialog.state.is_session() {
                model.add(
                    60_200,
                    60_000,
                    AccessibleRole::Button,
                    primary,
                    Some(Target::DialogAccept(dialog.state.kind)),
                );
                if dialog.state.kind != luna_dialog::Kind::Help {
                    model.add(
                        60_201,
                        60_000,
                        AccessibleRole::Button,
                        ui_language::t("Cancel"),
                        Some(Target::DialogCancel(dialog.state.kind)),
                    );
                }
            }
            if let Some(label) = label {
                model.add_text_input(
                    60_100,
                    60_000,
                    label,
                    &dialog.state.input,
                    dialog.state.cursor,
                    dialog.state.selection_anchor,
                );
                if self.luna_dialog_focused {
                    model.focus = 60_100;
                }
            }
        }
        if self.calendar_state.visible && self.active_calendar.is_some() {
            model.add(
                40_000,
                ROOT,
                AccessibleRole::Dialog,
                ui_language::tf(
                    "Calendar {}",
                    &[&ui_language::session().month_year(self.calendar_state.month, false)],
                ),
                None,
            );
            model.add(
                40_100,
                40_000,
                AccessibleRole::Button,
                ui_language::t("Previous month"),
                Some(Target::CalendarPrevious),
            );
            model.add(
                40_101,
                40_000,
                AccessibleRole::Button,
                ui_language::t("Next month"),
                Some(Target::CalendarNext),
            );
            model.add(
                40_102,
                40_000,
                AccessibleRole::Button,
                ui_language::t("Go to today"),
                Some(Target::CalendarToday),
            );
            for (index, (day, in_month)) in self.calendar_state.cells().iter().enumerate() {
                let selected = *day == self.calendar_state.selected;
                model.add(
                    40_200 + index as u64,
                    40_000,
                    AccessibleRole::Button,
                    format!(
                        "{}{}{}",
                        ui_language::session().day_name(*day),
                        if selected {
                            ui_language::t(", selected")
                        } else {
                            ""
                        },
                        if !in_month {
                            ui_language::t(", adjacent month")
                        } else {
                            ""
                        }
                    ),
                    Some(Target::CalendarDay(*day)),
                );
                if self.calendar_focused && selected {
                    model.focus = 40_200 + index as u64;
                }
            }
        }
        if self.tray_menu_state.visible && self.active_tray_popup.is_some() {
            model.add(
                51_000,
                ROOT,
                AccessibleRole::Menu,
                self.tray_menu_state.title.clone(),
                None,
            );
            for (index, row) in self
                .tray_menu_state
                .rows()
                .iter()
                .enumerate()
                .skip(self.tray_menu_state.first)
                .take(tray::POPUP_ROWS)
            {
                model.add(
                    51_100 + index as u64,
                    51_000,
                    AccessibleRole::MenuItem,
                    if row.label.is_empty() {
                        ui_language::t("Separator").to_string()
                    } else {
                        row.label.clone()
                    },
                    row.selectable().then_some(Target::TrayMenuRow(index)),
                );
            }
            model.add(
                51_900,
                51_000,
                AccessibleRole::Button,
                ui_language::t("Back"),
                Some(Target::TrayMenuBack),
            );
            model.add(
                51_901,
                51_000,
                AccessibleRole::Button,
                ui_language::t("Previous page"),
                Some(Target::TrayMenuPage(-1)),
            );
            model.add(
                51_902,
                51_000,
                AccessibleRole::Button,
                ui_language::t("Next page"),
                Some(Target::TrayMenuPage(1)),
            );
            model.add(
                51_903,
                51_000,
                AccessibleRole::Button,
                ui_language::t("Close tray menu"),
                Some(Target::TrayMenuClose),
            );
            if self.tray_popup_focused {
                model.focus = 51_100 + self.tray_menu_state.selected as u64;
            }
        } else if self.tray_popup_state.visible && self.active_tray_popup.is_some() {
            model.add(
                50_000,
                ROOT,
                AccessibleRole::Dialog,
                ui_language::t("System tray overflow"),
                None,
            );
            for index in self.tray_popup_state.first
                ..(self.tray_popup_state.first + tray::POPUP_ROWS)
                    .min(self.tray_state.entries.len())
            {
                model.add(
                    50_100 + index as u64,
                    50_000,
                    AccessibleRole::Button,
                    self.tray_state.entries[index].title.clone(),
                    Some(Target::TrayPopupItem(index)),
                );
            }
            model.add(
                50_900,
                50_000,
                AccessibleRole::Button,
                ui_language::t("Previous tray page"),
                Some(Target::TrayPopupPage(-1)),
            );
            model.add(
                50_901,
                50_000,
                AccessibleRole::Button,
                ui_language::t("Next tray page"),
                Some(Target::TrayPopupPage(1)),
            );
            model.add(
                50_902,
                50_000,
                AccessibleRole::Button,
                ui_language::t("Close tray"),
                Some(Target::TrayPopupClose),
            );
            if self.tray_popup_focused {
                model.focus = 50_100 + self.tray_popup_state.selected as u64;
            }
        }
        if model.focus == accessibility::ROOT {
            if let Some(surface) = self.focused_panel.as_ref() {
                if let Some((mirror, _, _)) = self.panel_geometry(surface) {
                    let base = 10_000 + mirror.map_or(0, |index| index + 1) as u64 * 500;
                    model.focus = match self.focused_target {
                        Some(KeyboardTarget::Launcher) => base + 1,
                        Some(KeyboardTarget::Action(index)) => base + 30 + index as u64,
                        Some(KeyboardTarget::Task(index)) => base + 100 + index as u64,
                        Some(KeyboardTarget::Tray(index)) => base + 300 + index as u64,
                        Some(KeyboardTarget::Status(widget)) => {
                            base + match widget {
                                Widget::Network => 5,
                                Widget::Audio => 6,
                                Widget::Bluetooth => 8,
                                Widget::Keyboard => 9,
                                _ => 7,
                            }
                        }
                        Some(KeyboardTarget::Clock) => base + 2,
                        None => base,
                    };
                }
            } else if let Some(index) = self
                .focused_icon
                .filter(|_| self.keyboard_icon_surface.is_some())
            {
                model.focus = 30_100 + index as u64;
            } else if let Some(index) = self.focused_widget {
                if self.keyboard_widget_surface.is_some() {
                    model.focus = 31_100 + index as u64;
                }
            }
        }
        model.window_focused = self.menu_focused
            || self.calendar_focused
            || self.luna_dialog_focused
            || self.tray_popup_focused
            || self.context_focused
            || self.focused_panel.is_some()
            || self.keyboard_icon_surface.is_some()
            || self.keyboard_widget_surface.is_some();
        model
    }

    fn handle_accessibility_action(&mut self, request: &ActionRequest, qh: &QueueHandle<Self>) {
        use accessibility::Target;
        // An action from an old AT-SPI snapshot must not be rebound to a
        // different window, menu entry or notification after a state change.
        let old = self
            .accessibility
            .as_ref()
            .and_then(|bridge| bridge.action_for(request));
        if old.is_none() || old != self.accessibility_model().action_for(request) {
            return;
        }
        match old.unwrap() {
            Target::Launcher(panel) => {
                self.activate_launcher(if panel == 0 { None } else { Some(panel - 1) }, qh)
            }
            Target::PanelAction(action) => self.activate_action(&action, qh),
            Target::Task(index) => self.activate_group(index, ActivationSource::Assistive),
            Target::Clock => {
                if self.recipe.id == "xp-luna-columns" {
                    self.launch_luna_settings("timezone");
                } else {
                    self.toggle_calendar_for_panel(None, qh);
                }
            }
            Target::Status(widget) => {
                let source = self.layer.wl_surface().clone();
                self.open_luna_status_menu(widget, &source, qh);
            }
            Target::DesktopIcon(index) => {
                if let Some(icon) = self.icon_layers.get(index) {
                    if let Some(item) = self.recipe.desktop_icons.get(icon.recipe_index) {
                        let action = item.action.clone();
                        self.activate_action(&action, qh);
                    }
                }
            }
            Target::DesktopContextAction {
                icon,
                generation,
                action,
            } => {
                let valid = self.desktop_context.as_ref().is_some_and(|menu| {
                    menu.icon_index == icon
                        && self.context_generation == generation
                        && !menu.properties
                        && action.enabled(menu.can_move, menu.can_reset)
                });
                if valid {
                    self.choose_desktop_context(action, qh);
                }
            }
            Target::FileContextAction { entry, item } => {
                let valid = self
                    .file_context
                    .as_ref()
                    .is_some_and(|menu| menu.entry == entry && menu.properties.is_none());
                if valid {
                    self.choose_file_context(item, qh);
                }
            }
            Target::DialogAccept(kind) => {
                if self
                    .luna_dialog
                    .as_ref()
                    .is_some_and(|dialog| dialog.configured && dialog.state.kind == kind)
                {
                    self.execute_luna_dialog(qh);
                }
            }
            Target::DialogChoice(kind, index) => {
                let outcome = self
                    .luna_dialog
                    .as_mut()
                    .filter(|dialog| dialog.configured && dialog.state.kind == kind)
                    .map_or(luna_dialog::Outcome::Ignored, |dialog| {
                        dialog.state.activate(usize::from(index), false)
                    });
                self.apply_session_outcome(outcome);
            }
            Target::DialogCancel(kind) => {
                if self
                    .luna_dialog
                    .as_ref()
                    .is_some_and(|dialog| dialog.configured && dialog.state.kind == kind)
                {
                    self.close_luna_dialog();
                }
            }
            Target::DesktopContextBack { icon, generation } => {
                let valid = self.desktop_context.as_ref().is_some_and(|menu| {
                    menu.icon_index == icon
                        && self.context_generation == generation
                        && menu.properties
                });
                if valid {
                    if let Some(menu) = self.desktop_context.as_mut() {
                        menu.properties = false;
                        menu.back_hovered = false;
                        menu.back_pressed = false;
                    }
                    self.context_generation = self.context_generation.wrapping_add(1);
                    self.redraw_desktop_context();
                }
            }
            Target::DesktopWidget(index) => {
                if let Some(action) = self.widget_action(index).map(str::to_owned) {
                    if self.desktop_action_enabled(&action) {
                        self.activate_action(&action, qh);
                        self.redraw_widgets();
                    }
                }
            }
            Target::Tray(slot) => {
                if slot == tray::VISIBLE_ITEMS - 1 && self.tray_state.overflow_count() > 0 {
                    self.toggle_tray_popup_for_panel(None, qh);
                } else {
                    let surface = self.layer.wl_surface().clone();
                    let position = self.tray_screen_position(&surface, (0.0, 0.0));
                    self.activate_tray_item(slot, BTN_LEFT, position, &surface, qh);
                }
            }
            Target::MenuGroup(index) => {
                if let Some(menu) = self.recipe.menu.as_ref() {
                    self.menu_state.select_group(menu, index);
                }
                self.redraw_menu(qh);
            }
            Target::MenuAction(action) => self.activate_action(&action, qh),
            Target::MenuSearch => {
                self.menu_state.search_button();
                self.redraw_menu(qh);
            }
            Target::MenuClose => self.set_menu_visible(false, qh),
            Target::MenuSaved => {
                self.menu_state.show_saved();
                self.redraw_menu(qh);
            }
            Target::StartFlyout(column, row) => {
                if let Some(menu) = self.recipe.menu.as_ref() {
                    if let Some(outcome) = self.menu_state.flyout_activation(menu, column, row) {
                        self.start_outcome(outcome, qh);
                    }
                }
            }
            Target::CalendarPrevious => {
                self.calendar_state.shift(-1);
                self.redraw_calendar(qh);
            }
            Target::CalendarNext => {
                self.calendar_state.shift(1);
                self.redraw_calendar(qh);
            }
            Target::CalendarToday => {
                self.calendar_state.go_today(Local::now().date_naive());
                self.redraw_calendar(qh);
            }
            Target::CalendarDay(day) => {
                self.calendar_state.select(day);
                self.redraw_calendar(qh);
            }
            Target::NotificationTab(history) => {
                self.notification_state.select_tab(history);
                self.redraw_menu(qh);
            }
            Target::NotificationSelect(index) => {
                self.notification_state.open_detail(index);
                self.redraw_menu(qh);
            }
            Target::NotificationBodyPage(delta) => {
                let size = self.active_menu_size();
                if native_menu::compact_layout(size) {
                    self.notification_state
                        .change_compact_body_page(delta, size);
                } else {
                    self.notification_state.change_body_page(delta);
                }
                self.redraw_menu(qh);
            }
            Target::NotificationInvoke(id, key) => {
                let valid = self.notification_state.action_at(0).is_some()
                    && self
                        .notification_state
                        .detail_notice()
                        .is_some_and(|notice| {
                            notice.id == id && notice.actions.iter().any(|action| action.key == key)
                        });
                if valid {
                    self.request_notifications(NotificationIntent::Invoke(id, key), qh);
                }
            }
            Target::NotificationRefresh => {
                self.request_notifications(NotificationIntent::Refresh, qh)
            }
            Target::NotificationDismiss(id) => {
                if self.notification_state.selected_id() == Some(id) {
                    self.request_notifications(NotificationIntent::Dismiss(id), qh);
                }
            }
            Target::NotificationBack => {
                if self.notification_state.detail_id.is_some() {
                    self.notification_state.close_detail();
                } else {
                    self.notification_state.close();
                }
                self.redraw_menu(qh);
            }
            Target::TrayPopupItem(index) => {
                if let Some(surface) = self.active_tray_popup.clone() {
                    let position = self.tray_screen_position(&surface, (44.0, 60.0));
                    self.activate_tray_entry(index, BTN_LEFT, position, &surface, qh);
                }
            }
            Target::TrayPopupClose => self.set_tray_popup_visible(false, qh),
            Target::TrayPopupPage(delta) => {
                self.tray_popup_state
                    .page(delta as isize, self.tray_state.entries.len());
                self.redraw_tray_popup();
            }
            Target::TrayMenuRow(index) => self.choose_tray_menu_row(index, qh),
            Target::TrayMenuBack => self.back_tray_menu(qh),
            Target::TrayMenuClose => self.set_tray_popup_visible(false, qh),
            Target::TrayMenuPage(delta) => {
                self.tray_menu_state.page(delta as isize);
                self.redraw_tray_popup();
            }
        }
    }

    fn tray_keyboard_slots(&self) -> usize {
        self.tray_state.visible_count() + usize::from(self.tray_state.overflow_count() > 0)
    }

    fn panel_geometry(
        &self,
        surface: &wl_surface::WlSurface,
    ) -> Option<(Option<usize>, u32, usize)> {
        if surface == self.layer.wl_surface() {
            return Some((None, self.width, self.task_offset));
        }
        self.mirrors
            .iter()
            .enumerate()
            .find(|(_, mirror)| mirror.surface.wl_surface() == surface)
            .map(|(index, mirror)| (Some(index), mirror.width, mirror.task_offset))
    }

    fn activate_launcher(&mut self, mirror: Option<usize>, qh: &QueueHandle<Self>) {
        if self.menu_layer.is_some() {
            self.toggle_menu_for_panel(mirror, qh);
        } else {
            self.activate_action("applications", qh);
        }
    }

    fn toggle_show_desktop(&mut self, qh: &QueueHandle<Self>) {
        // Snapshot exact compositor handles, not fragile task-list indices.
        // A rapid double-toggle must not depend on a delayed State callback.
        let actions = self.show_desktop.toggle(
            self.tasks
                .iter()
                .map(|task| (task.handle.clone(), task.ready, task.minimized)),
        );
        for action in actions {
            match action {
                window_lifecycle::ShowDesktopAction::Minimize(handle) => {
                    self.taskbar_actions.closed(&handle);
                    if self
                        .tasks
                        .iter()
                        .any(|task| task.handle == handle && task.ready)
                    {
                        handle.set_minimized();
                    }
                }
                window_lifecycle::ShowDesktopAction::Restore(handle) => {
                    self.taskbar_actions.closed(&handle);
                    // Closed handles and newly opened windows are never restored.
                    if self
                        .tasks
                        .iter()
                        .any(|task| task.handle == handle && task.ready)
                    {
                        handle.unset_minimized();
                    }
                }
            }
        }
        self.request_redraw(qh);
    }

    /// Ask the group's representative window to close (live-handle checked).
    fn close_task_group(&mut self, index: usize, qh: &QueueHandle<Self>) {
        let groups = self.grouped_tasks();
        let Some(group) = groups.get(index) else {
            return;
        };
        if let Some(task) = self.tasks.get(group.representative).filter(|t| t.ready) {
            if self.trace_window_events {
                eprintln!("RicePlate task button action=Close (middle click)");
            }
            task.handle.close();
            self.request_redraw(qh);
        }
    }

    fn activate_group(&mut self, index: usize, source: ActivationSource) {
        let groups = self.grouped_tasks();
        if let Some(group) = groups.get(index) {
            let active_index = group
                .members
                .iter()
                .copied()
                .find(|&member| self.tasks[member].active);
            let (target, active_singleton) = task_groups::click_target(group, active_index);
            let task = &self.tasks[target];
            let action = self.taskbar_actions.click(
                &task.handle,
                active_singleton,
                task.minimized,
                Instant::now(),
            );
            if self.trace_window_events {
                eprintln!(
                    "RicePlate taskbar action={} app_id={:?} seat={} minimized={}",
                    match action {
                        window_lifecycle::TaskbarAction::Minimize => "minimize",
                        window_lifecycle::TaskbarAction::Restore => "restore",
                        window_lifecycle::TaskbarAction::Activate => "activate",
                    },
                    task.app_id,
                    self.seat_assignments.activation_seat_for(source).is_some(),
                    task.minimized
                );
            }
            match action {
                window_lifecycle::TaskbarAction::Minimize => task.handle.set_minimized(),
                window_lifecycle::TaskbarAction::Restore => {
                    // Unminimize does not require an activation seat.
                    task.handle.unset_minimized();
                    if let Some(seat) = self.seat_assignments.activation_seat_for(source) {
                        task.handle.activate(seat);
                    }
                }
                window_lifecycle::TaskbarAction::Activate => {
                    if let Some(seat) = self.seat_assignments.activation_seat_for(source) {
                        task.handle.activate(seat);
                    }
                }
            }
        }
    }

    fn handle_panel_key(&mut self, key: Keysym, qh: &QueueHandle<Self>) -> bool {
        let Some(surface) = self.focused_panel.as_ref() else {
            return false;
        };
        let Some((mirror, width, offset)) = self.panel_geometry(surface) else {
            return false;
        };
        let groups = self.grouped_tasks();
        let count = groups.len();
        match input_core::panel_key(key) {
            Some(PanelKey::Step(delta)) => {
                self.focused_target = task_navigation::advance(
                    &self.recipe,
                    width,
                    count,
                    self.focused_target,
                    delta,
                    self.tray_keyboard_slots(),
                );
                let next = task_navigation::reveal(
                    &self.recipe,
                    width,
                    count,
                    offset,
                    self.focused_target,
                );
                if let Some(index) = mirror {
                    self.mirrors[index].task_offset = next;
                } else {
                    self.task_offset = next;
                }
                self.request_redraw(qh);
            }
            Some(PanelKey::Invoke) => match self.focused_target {
                Some(KeyboardTarget::Launcher) if key != Keysym::Menu => {
                    self.activate_launcher(mirror, qh)
                }
                Some(KeyboardTarget::Action(index)) if key != Keysym::Menu => {
                    if let Some(action) = self.recipe.actions.get(index as usize) {
                        let action_id = action.id.clone();
                        self.activate_action(&action_id, qh);
                    }
                }
                Some(KeyboardTarget::Task(index)) if key != Keysym::Menu => {
                    self.activate_group(index, ActivationSource::Keyboard)
                }
                Some(KeyboardTarget::Status(widget)) => {
                    let source = surface.clone();
                    self.open_luna_status_menu(widget, &source, qh);
                }
                Some(KeyboardTarget::Clock) => {
                    if key == Keysym::Menu {
                        let source = surface.clone();
                        self.open_luna_status_menu(Widget::Clock, &source, qh);
                    } else if self.recipe.id == "xp-luna-columns" {
                        self.launch_luna_settings("timezone");
                    } else {
                        self.toggle_calendar_for_panel(mirror, qh);
                    }
                }
                Some(KeyboardTarget::Tray(slot)) => {
                    if slot == tray::VISIBLE_ITEMS - 1 && self.tray_state.overflow_count() > 0 {
                        self.toggle_tray_popup_for_panel(mirror, qh);
                    } else if let Some(placed) = recipe::layout(&self.recipe, width, count)
                        .into_iter()
                        .find(|p| p.widget == Widget::Tray)
                    {
                        let local = (
                            f64::from(placed.x + slot as u32 * tray::SLOT_WIDTH + 14),
                            f64::from(self.recipe.height / 2),
                        );
                        let position = self.tray_screen_position(surface, local);
                        let source = surface.clone();
                        let button = if key == Keysym::Menu {
                            BTN_RIGHT
                        } else {
                            BTN_LEFT
                        };
                        self.activate_tray_item(slot, button, position, &source, qh);
                    }
                }
                _ => {}
            },
            Some(PanelKey::Dismiss) => {
                self.focused_target = None;
                self.request_redraw(qh);
            }
            None => return false,
        }
        true
    }

    fn save_icon_positions(&mut self) {
        if !self.icon_position_dirty {
            return;
        }
        if let Err(error) = icon_positions::save(&self.recipe, &self.icon_outputs) {
            eprintln!("RicePlate: cannot persist desktop icon positions: {error}");
            return;
        }
        self.icon_position_dirty = false;
    }

    fn sync_mirrors(&mut self, qh: &QueueHandle<Self>) {
        // A transient primary-panel Leave is not proof of output removal.
        // Building a temporary mirror during the compositor's same-output
        // rebind can introduce a focusable panel, then destroy it on Enter.
        // Coalesce that handoff; real output destruction clears the guard.
        // Before first Enter, avoid redundant startup panels as before.
        if !self.primary_output_seen || self.primary_output_handoff.deadline().is_some() {
            return;
        }
        let outputs: Vec<_> = self
            .outputs
            .outputs()
            .filter(|output| self.primary_output.as_ref() != Some(output))
            .filter(|output| self.logical_output_size(output).is_some())
            .take(MAX_OUTPUT_PANELS)
            .collect();
        let old_count = self.mirrors.len();
        self.mirrors
            .retain(|mirror| outputs.contains(&mirror.output));
        if old_count != self.mirrors.len() {
            eprintln!(
                "RicePlate: secondary panels removed: {} -> {}",
                old_count,
                self.mirrors.len()
            );
        }
        for output in outputs.iter().cloned() {
            if self.mirrors.iter().any(|mirror| mirror.output == output) {
                continue;
            }
            eprintln!("RicePlate: creating secondary panel on {output:?}");
            let surface = self.layer_shell.create_layer_surface(
                qh,
                self.compositor.create_surface(qh),
                Layer::Top,
                Some("riceplate-output-panel"),
                Some(&output),
            );
            let edge = if self.recipe.top {
                Anchor::TOP
            } else {
                Anchor::BOTTOM
            };
            surface.set_anchor(edge | Anchor::LEFT | Anchor::RIGHT);
            let height = luna_taskbar::panel_height(
                self.luna_options,
                self.panel_collapsed,
                self.recipe.height,
            );
            surface.set_size(0, height);
            surface.set_exclusive_zone(height as i32);
            surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
            surface.commit();
            self.mirrors.push(PanelMirror {
                output,
                surface,
                pool: None,
                width: 0,
                height: 0,
                configured: false,
                frame: FrameGate::default(),
                task_offset: 0,
            });
        }
        // Desktop shortcut surfaces follow the same explicit secondary output
        // ownership as panels. No full-screen input-grabbing wallpaper layer.
        let before = self.icon_layers.len();
        self.icon_layers.retain(|icon| {
            icon.bound_output
                .as_ref()
                .is_none_or(|output| outputs.contains(output))
        });
        let icons_removed = before != self.icon_layers.len();
        if icons_removed {
            self.desktop_selection.clear();
            // Layer indices can shift after hot-unplug. Never leave an icon
            // keyboard target or drag pointing at a different surface.
            self.focused_icon = None;
            self.keyboard_icon_surface = None;
            self.icon_drag = None;
            self.save_icon_positions();
        }
        let before_canvases = self.desktop_canvases.len();
        self.desktop_canvases.retain(|canvas| {
            canvas
                .bound_output
                .as_ref()
                .is_none_or(|output| outputs.contains(output))
        });
        if before_canvases != self.desktop_canvases.len() {
            self.rubber_band = None;
        }
        for output in &outputs {
            if self.recipe.id == "xp-luna-columns"
                && !self
                    .desktop_canvases
                    .iter()
                    .any(|canvas| canvas.bound_output.as_ref() == Some(output))
            {
                self.desktop_canvases.push(new_desktop_canvas(
                    &self.layer_shell,
                    &self.compositor,
                    self.viewporter
                        .as_ref()
                        .filter(|_| self.fractional_manager.is_none()),
                    qh,
                    Some(output.clone()),
                ));
            }
            for (recipe_index, icon) in self.recipe.desktop_icons.iter().enumerate() {
                if self.icon_layers.iter().any(|layer| {
                    layer.recipe_index == recipe_index
                        && layer.bound_output.as_ref() == Some(output)
                }) {
                    continue;
                }
                let surface = self.layer_shell.create_layer_surface(
                    qh,
                    self.compositor.create_surface(qh),
                    Layer::Bottom,
                    Some("riceplate-output-desktop-icon"),
                    Some(output),
                );
                surface.set_anchor(Anchor::TOP | Anchor::LEFT);
                surface.set_size(recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
                surface.set_margin(icon.y as i32, 0, 0, icon.x as i32);
                surface.set_exclusive_zone(-1);
                surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
                surface.commit();
                self.icon_layers.push(IconLayer {
                    recipe_index,
                    surface,
                    pool: None,
                    configured: false,
                    output: Some(output.clone()),
                    bound_output: Some(output.clone()),
                    placed: Some((icon.x, icon.y)),
                });
            }
        }
        let prior_widgets = self.widget_layers.len();
        self.widget_layers.retain(|widget| {
            widget
                .bound_output
                .as_ref()
                .is_none_or(|output| outputs.contains(output))
        });
        if prior_widgets != self.widget_layers.len() {
            // Indices are unstable after unplug; never retarget focus or an
            // in-flight click to another widget.
            self.focused_widget = None;
            self.keyboard_widget_surface = None;
            self.pressed_widget = None;
            self.hovered_widget = None;
        }
        if let Some(composition) = self.recipe.composition.as_ref() {
            let empty_input = Region::new(&self.compositor);
            for output in &outputs {
                for (recipe_index, widget) in composition.widgets.iter().enumerate() {
                    if self.widget_layers.iter().any(|layer| {
                        layer.recipe_index == recipe_index
                            && layer.bound_output.as_ref() == Some(output)
                    }) {
                        continue;
                    }
                    let Ok(input) = &empty_input else {
                        eprintln!("RicePlate: cannot make desktop widgets input-transparent");
                        continue;
                    };
                    let surface = self.layer_shell.create_layer_surface(
                        qh,
                        self.compositor.create_surface(qh),
                        Layer::Bottom,
                        Some("riceplate-output-desktop-widget"),
                        Some(output),
                    );
                    surface.set_anchor(Anchor::TOP | Anchor::LEFT);
                    surface.set_size(recipe::DESKTOP_WIDGET_WIDTH, recipe::DESKTOP_WIDGET_HEIGHT);
                    surface.set_margin(widget.y as i32, 0, 0, widget.x as i32);
                    surface.set_exclusive_zone(-1);
                    if matches!(&widget.kind, recipe::DesktopWidgetKind::Action(_)) {
                        surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
                    } else {
                        surface.set_keyboard_interactivity(KeyboardInteractivity::None);
                        surface
                            .wl_surface()
                            .set_input_region(Some(input.wl_region()));
                    }
                    surface.commit();
                    self.widget_layers.push(DesktopWidgetLayer {
                        recipe_index,
                        surface,
                        pool: None,
                        configured: false,
                        output: Some(output.clone()),
                        bound_output: Some(output.clone()),
                        placed: Some((widget.x, widget.y)),
                    });
                }
            }
        }
        self.sync_file_layers(qh);
        self.reflow_icons();
        if icons_removed {
            // Existing icon surfaces may keep an old selection highlight even
            // when their placement did not change during unplug. Refresh the
            // survivors once; indices were invalidated by retain().
            for index in 0..self.icon_layers.len() {
                self.redraw_icon(index);
            }
        }
        self.menu_mirrors.retain(|menu| {
            menu.output
                .as_ref()
                .is_some_and(|output| outputs.contains(output))
        });
        if self.menu_layer.is_some() {
            for output in &outputs {
                if self
                    .menu_mirrors
                    .iter()
                    .any(|menu| menu.output.as_ref() == Some(output))
                {
                    continue;
                }
                let surface = self.layer_shell.create_layer_surface(
                    qh,
                    self.compositor.create_surface(qh),
                    Layer::Top,
                    Some("riceplate-output-menu"),
                    Some(output),
                );
                surface.set_anchor(
                    (if self.recipe.top {
                        Anchor::TOP
                    } else {
                        Anchor::BOTTOM
                    }) | Anchor::LEFT,
                );
                surface.set_size(native_menu::WIDTH, native_menu::HEIGHT);
                surface.set_margin(
                    if self.recipe.top {
                        self.recipe.height as i32
                    } else {
                        0
                    },
                    0,
                    if self.recipe.top {
                        0
                    } else {
                        self.recipe.height as i32
                    },
                    MAX_WIDTH as i32,
                );
                surface.set_exclusive_zone(-1);
                surface.set_keyboard_interactivity(KeyboardInteractivity::None);
                surface.commit();
                // Tracked from creation so the compositor's preference for
                // this Start surface is known before its first paint.
                self.surface_scales.prepare(
                    surface.wl_surface(),
                    (native_menu::WIDTH, native_menu::HEIGHT),
                );
                self.menu_mirrors.push(MenuLayer {
                    surface,
                    pool: None,
                    configured: false,
                    resize: MenuResize::default(),
                    output: Some(output.clone()),
                    size: (native_menu::WIDTH, native_menu::HEIGHT),
                });
            }
        }
        let default_menu_size = (native_menu::WIDTH, native_menu::HEIGHT);
        let luna_columns = self.recipe.menu.as_ref().is_some_and(|menu| {
            menu.presentation == recipe::MenuPresentation::Columns && menu.palette.is_some()
        });
        let panel_height = self.recipe.height;
        let fit = |width, height| {
            if luna_columns {
                native_menu::fitted_luna_size(width, height, panel_height)
            } else {
                native_menu::fitted_size(width, height, panel_height)
            }
        };
        let root_menu_size = self
            .primary_output
            .as_ref()
            .and_then(|output| self.logical_output_size(output))
            .map(|(width, height)| fit(width, height))
            .unwrap_or(default_menu_size);
        let mirror_menu_sizes: Vec<_> = outputs
            .iter()
            .filter_map(|output| {
                self.logical_output_size(output)
                    .map(|(width, height)| (output.clone(), fit(width, height)))
            })
            .collect();
        for menu in self
            .menu_layer
            .iter_mut()
            .chain(self.menu_mirrors.iter_mut())
        {
            let size = menu
                .output
                .as_ref()
                .and_then(|output| {
                    mirror_menu_sizes
                        .iter()
                        .find(|(name, _)| name == output)
                        .map(|(_, size)| *size)
                })
                .unwrap_or(root_menu_size);
            if menu.size != size {
                if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                    eprintln!(
                        "RicePlate: menu trace resize {:?} -> {:?}, active={}",
                        menu.size, size, self.menu_state.visible
                    );
                }
                menu.request_size(size, qh);
            }
        }
        if self.active_menu.as_ref().is_some_and(|surface| {
            self.menu_layer
                .as_ref()
                .is_none_or(|root| root.surface.wl_surface() != surface)
                && !self
                    .menu_mirrors
                    .iter()
                    .any(|menu| menu.surface.wl_surface() == surface)
        }) {
            self.active_menu = None;
            self.menu_state.close();
            self.menu_focused = false;
            self.sync_menu_ime(ChangeCause::Other);
        }
        if self.preview_secondary_menu {
            if let Some(surface) = self
                .menu_mirrors
                .first()
                .map(|menu| menu.surface.wl_surface().clone())
            {
                self.show_menu_at(surface, qh);
                self.preview_secondary_menu = false;
            }
        }
        self.calendar_mirrors.retain(|calendar| {
            calendar
                .output
                .as_ref()
                .is_some_and(|output| outputs.contains(output))
        });
        if self.calendar_layer.is_some() {
            for output in &outputs {
                if self
                    .calendar_mirrors
                    .iter()
                    .any(|calendar| calendar.output.as_ref() == Some(output))
                {
                    continue;
                }
                let surface = self.layer_shell.create_layer_surface(
                    qh,
                    self.compositor.create_surface(qh),
                    Layer::Top,
                    Some("riceplate-output-calendar"),
                    Some(output),
                );
                surface.set_anchor(
                    (if self.recipe.top {
                        Anchor::TOP
                    } else {
                        Anchor::BOTTOM
                    }) | Anchor::RIGHT,
                );
                surface.set_size(calendar::WIDTH, calendar::HEIGHT);
                surface.set_margin(
                    if self.recipe.top {
                        self.recipe.height as i32
                    } else {
                        0
                    },
                    MAX_WIDTH as i32,
                    if self.recipe.top {
                        0
                    } else {
                        self.recipe.height as i32
                    },
                    0,
                );
                surface.set_exclusive_zone(-1);
                surface.set_keyboard_interactivity(KeyboardInteractivity::None);
                surface.commit();
                self.calendar_mirrors.push(CalendarLayer {
                    surface,
                    pool: None,
                    configured: false,
                    output: Some(output.clone()),
                });
            }
        }
        if self.active_calendar.as_ref().is_some_and(|surface| {
            self.calendar_layer
                .as_ref()
                .is_none_or(|root| root.surface.wl_surface() != surface)
                && !self
                    .calendar_mirrors
                    .iter()
                    .any(|calendar| calendar.surface.wl_surface() == surface)
        }) {
            self.active_calendar = None;
            self.calendar_state.visible = false;
            self.calendar_focused = false;
        }
        if self.preview_secondary_calendar {
            if let Some(surface) = self
                .calendar_mirrors
                .first()
                .map(|calendar| calendar.surface.wl_surface().clone())
            {
                self.show_calendar_at(surface, qh);
                self.preview_secondary_calendar = false;
            }
        }
        self.tray_popup_mirrors.retain(|popup| {
            popup
                .output
                .as_ref()
                .is_some_and(|output| outputs.contains(output))
        });
        if self.tray_popup_layer.is_some() {
            for output in &outputs {
                if self
                    .tray_popup_mirrors
                    .iter()
                    .any(|popup| popup.output.as_ref() == Some(output))
                {
                    continue;
                }
                let surface = self.layer_shell.create_layer_surface(
                    qh,
                    self.compositor.create_surface(qh),
                    luna_popups::tray_popup_layer(&self.recipe.id),
                    Some("riceplate-output-tray-overflow"),
                    Some(output),
                );
                surface.set_anchor(
                    (if self.recipe.top {
                        Anchor::TOP
                    } else {
                        Anchor::BOTTOM
                    }) | Anchor::RIGHT,
                );
                surface.set_size(tray::POPUP_WIDTH, tray::POPUP_HEIGHT);
                surface.set_margin(
                    if self.recipe.top {
                        self.recipe.height as i32 + 8
                    } else {
                        0
                    },
                    MAX_WIDTH as i32,
                    if self.recipe.top {
                        0
                    } else {
                        self.recipe.height as i32 + 8
                    },
                    0,
                );
                surface.set_exclusive_zone(-1);
                surface.set_keyboard_interactivity(KeyboardInteractivity::None);
                surface.commit();
                self.tray_popup_mirrors.push(TrayPopupLayer {
                    surface,
                    pool: None,
                    configured: false,
                    output: Some(output.clone()),
                });
            }
        }
        if self.active_tray_popup.as_ref().is_some_and(|surface| {
            self.tray_popup_layer
                .as_ref()
                .is_none_or(|root| root.surface.wl_surface() != surface)
                && !self
                    .tray_popup_mirrors
                    .iter()
                    .any(|popup| popup.surface.wl_surface() == surface)
        }) {
            self.set_tray_popup_visible(false, qh);
        }
        if self
            .focused_panel
            .as_ref()
            .is_some_and(|surface| self.panel_geometry(surface).is_none())
        {
            self.focused_panel = None;
            self.focused_target = None;
        }
        // Hot-unplug must never retain a hover/press owner on a destroyed
        // layer, nor paint that interaction onto a surviving mirror.
        if self
            .hovered_panel
            .as_ref()
            .is_some_and(|(surface, _)| self.panel_geometry(surface).is_none())
        {
            self.hovered_panel = None;
        }
        if self
            .pressed_panel
            .as_ref()
            .is_some_and(|(surface, _)| self.panel_geometry(surface).is_none())
        {
            self.pressed_panel = None;
        }
    }

    fn redraw_mirror(&mut self, index: usize, qh: &QueueHandle<Self>) {
        let paint_started = self.trace_frames.then(Instant::now);
        let groups = self.grouped_tasks();
        self.cached_task_group_count = groups.len();
        let selected = if self.focused_panel.as_ref()
            == self
                .mirrors
                .get(index)
                .map(|mirror| mirror.surface.wl_surface())
        {
            self.focused_target
        } else {
            None
        };
        let visual = self
            .mirrors
            .get(index)
            .map(|mirror| self.panel_pointer_visual(mirror.surface.wl_surface()))
            .unwrap_or_default();
        let Some(mirror) = self.mirrors.get_mut(index) else {
            return;
        };
        if !mirror.configured || mirror.width == 0 || mirror.height == 0 {
            return;
        }
        let surface = mirror.surface.wl_surface();
        let Some(pool) = mirror.pool.as_mut() else {
            return;
        };
        let plan = self
            .surface_scales
            .prepare(surface, (mirror.width, mirror.height));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(value) => value,
            Err(error) => {
                eprintln!("RicePlate: deferring busy output panel buffer: {error}");
                surface.frame(qh, FrameCallbackData(surface.clone()));
                mirror.frame.buffer_busy();
                mirror.surface.commit();
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_panel_pointer(
                canvas,
                mirror.width,
                mirror.height,
                &self.recipe,
                &groups,
                &self.clock,
                &self.power,
                &self.system_status,
                &self.tray_state,
                mirror.task_offset,
                selected,
                self.control_pending,
                self.control_result,
                self.control_sender.is_some(),
                visual,
            )
        });
        let logical = (mirror.width, mirror.height);
        self.surface_scales.apply(surface, logical, plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: cannot attach output panel: {error}");
            return;
        }
        surface.frame(qh, FrameCallbackData(surface.clone()));
        mirror.frame.submitted();
        mirror.surface.commit();
        if let Some(started) = paint_started {
            let stats = mirror.frame.stats();
            eprintln!("RicePlate frame=mirror output={index} paint_us={} commits={} invalidations={} coalesced={} shm_retries={}",
                started.elapsed().as_micros(), stats.commits, stats.invalidations,
                stats.coalesced, stats.busy_retries);
        }
    }

    fn release_heap_pages() {
        #[cfg(target_env = "gnu")]
        {
            unsafe extern "C" {
                fn malloc_trim(pad: usize) -> std::ffi::c_int;
            }
            // SAFETY: `malloc_trim(0)` is a thread-safe glibc hint that returns
            // freed heap pages to the kernel without affecting live allocations.
            unsafe {
                malloc_trim(0);
            }
        }
    }

    fn set_menu_visible(&mut self, visible: bool, qh: &QueueHandle<Self>) {
        if visible {
            if let Some(surface) = self
                .menu_layer
                .as_ref()
                .map(|menu| menu.surface.wl_surface().clone())
            {
                self.show_menu_at(surface, qh);
            }
            return;
        }
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!("RicePlate: menu trace hide");
        }
        self.menu_state.close();
        self.notification_state.close();
        self.menu_focused = false;
        self.menu_focus_deadline = None;
        self.active_menu = None;
        self.reset_start_menu_size(qh);
        self.sync_menu_ime(ChangeCause::Other);
        app_icons::clear_start_cache();
        self.start_fonts = None;
        for layer in self
            .menu_layer
            .iter_mut()
            .chain(self.menu_mirrors.iter_mut())
        {
            if let Some(viewport) = self.surface_scales.viewport(layer.surface.wl_surface()) {
                if let Ok(mut tiny) = SlotPool::new(4, &self.shm) {
                    if let Ok((buffer, pixels)) =
                        tiny.create_buffer(1, 1, 4, wl_shm::Format::Argb8888)
                    {
                        pixels.fill(0);
                        viewport.set_destination(layer.size.0 as i32, layer.size.1 as i32);
                        let surface = layer.surface.wl_surface();
                        surface.damage_buffer(0, 0, 1, 1);
                        let _ = buffer.attach_to(surface);
                    }
                }
            }
            layer.pool = None;
            layer
                .surface
                .set_keyboard_interactivity(KeyboardInteractivity::None);
            layer.surface.set_margin(
                if self.recipe.top {
                    self.recipe.height as i32
                } else {
                    0
                },
                0,
                if self.recipe.top {
                    0
                } else {
                    self.recipe.height as i32
                },
                MAX_WIDTH as i32,
            );
            layer.surface.commit();
        }
        // Pointer Leave happened while Start was covering the taskbar.
        // Reconcile now: waiting for another Leave would pin the panel open.
        self.maybe_collapse_luna_panel(qh);
        Self::release_heap_pages();
    }

    fn show_menu_at(&mut self, surface: wl_surface::WlSurface, qh: &QueueHandle<Self>) {
        if !self
            .menu_layer
            .iter()
            .chain(self.menu_mirrors.iter())
            .any(|menu| menu.surface.wl_surface() == &surface)
        {
            return;
        }
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            let geometry = self
                .menu_layer
                .iter()
                .chain(self.menu_mirrors.iter())
                .find(|layer| layer.surface.wl_surface() == &surface)
                .map(|layer| (layer.size, layer.configured));
            eprintln!("RicePlate: menu trace show {geometry:?}");
        }
        if self.calendar_state.visible {
            self.set_calendar_visible(false, qh);
        }
        if self.tray_popup_open() {
            self.set_tray_popup_visible(false, qh);
        }
        self.menu_state.refresh_apps();
        if let Some(menu) = self.recipe.menu.as_ref() {
            self.menu_state.refresh_start_backends(menu);
        }
        self.menu_state.open();
        self.notification_state.close();
        self.menu_focused = false;
        self.active_menu = Some(surface.clone());
        for layer in self.menu_layer.iter().chain(self.menu_mirrors.iter()) {
            let active = layer.surface.wl_surface() == &surface;
            layer.surface.set_keyboard_interactivity(if active {
                KeyboardInteractivity::OnDemand
            } else {
                KeyboardInteractivity::None
            });
            layer.surface.set_margin(
                if self.recipe.top {
                    self.recipe.height as i32
                } else {
                    0
                },
                0,
                if self.recipe.top {
                    0
                } else {
                    self.recipe.height as i32
                },
                if active { 0 } else { MAX_WIDTH as i32 },
            );
            layer.surface.commit();
        }
        self.redraw_menu(qh);
    }

    /// A keyboard shortcut opened (or toggled) the Start menu: check shortly
    /// that the compositor really gave it the keyboard.
    fn arm_menu_focus_check(&mut self) {
        self.menu_focus_deadline = (self.menu_state.visible && !self.menu_focused)
            .then(|| Instant::now() + input_core::MENU_FOCUS_GRACE);
    }

    /// labwc >= 0.7.2 did not focus the keyboard-opened menu: take an
    /// Exclusive grab. It lasts until the menu closes (`set_menu_visible`
    /// commits `None`); a downgrade to OnDemand would drop the focus again.
    fn escalate_menu_keyboard(&mut self) {
        let deadline = self.menu_focus_deadline;
        let now = Instant::now();
        if deadline.is_some_and(|due| now >= due) {
            // One check per keyboard open, whatever its outcome (and no
            // zero-length wakeups once it has passed).
            self.menu_focus_deadline = None;
        }
        if !input_core::menu_needs_exclusive_keyboard(
            self.menu_state.visible,
            self.menu_focused,
            deadline,
            now,
        ) {
            return;
        }
        let Some(active) = self.active_menu.clone() else {
            return;
        };
        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!("RicePlate: menu trace keyboard not granted, requesting Exclusive");
        }
        for layer in self.menu_layer.iter().chain(self.menu_mirrors.iter()) {
            if layer.surface.wl_surface() == &active {
                layer
                    .surface
                    .set_keyboard_interactivity(KeyboardInteractivity::Exclusive);
                layer.surface.commit();
            }
        }
    }

    fn toggle_menu_for_panel(&mut self, mirror: Option<usize>, qh: &QueueHandle<Self>) {
        let target = match mirror {
            Some(index) => self
                .mirrors
                .get(index)
                .and_then(|panel| {
                    self.menu_mirrors
                        .iter()
                        .find(|menu| menu.output.as_ref() == Some(&panel.output))
                })
                .map(|menu| menu.surface.wl_surface().clone()),
            None => self
                .menu_layer
                .as_ref()
                .map(|menu| menu.surface.wl_surface().clone()),
        };
        let Some(target) = target else {
            return;
        };
        if self.menu_state.visible && self.active_menu.as_ref() == Some(&target) {
            self.set_menu_visible(false, qh);
        } else {
            self.show_menu_at(target, qh);
        }
    }

    /// Launch a discovered installed application by its `desktop:<id>`
    /// action. Terminal=true entries open in the configured Wayland terminal;
    /// GUI entries use `gio launch` with a non-shell `gtk-launch`/direct-Exec
    /// fallback when `gio launch` is unavailable or fails.
    fn launch_installed_app(&mut self, action: &str) {
        if let Some(path) = self
            .menu_state
            .app_path(action)
            .map(std::path::Path::to_path_buf)
        {
            self.app_launch_fallbacks.remove(action);
            let spec = installed_apps::parse_launch_spec(&path);
            let spawned = if let Some(spec) = spec.as_ref().filter(|s| s.terminal) {
                self.app_launch_fallbacks.insert(action.to_owned());
                spawn_terminal_desktop_spec(spec).ok_or_else(|| {
                    std::io::Error::new(
                        std::io::ErrorKind::NotFound,
                        "cannot launch terminal application",
                    )
                })
            } else {
                Command::new("gio")
                    .arg("launch")
                    .arg(&path)
                    .spawn()
                    .or_else(|err| {
                        self.app_launch_fallbacks.insert(action.to_owned());
                        spawn_desktop_fallback(&path).ok_or(err)
                    })
            };
            match spawned {
                Ok(child) => {
                    // Gio may exit immediately after activating its target.
                    // Dropping Child without wait would leak a zombie until
                    // RicePlate itself exits. Reuse the existing bounded
                    // desktop opener reaper instead of adding a new thread.
                    self.app_launches.push((action.to_owned(), child));
                    if self.menu_state.record_app_launch(action)
                        && self.recipe.id == "xp-luna-columns"
                    {
                        if let Err(error) =
                            menu_recents::save(&self.recipe.id, self.menu_state.frequency())
                        {
                            eprintln!("RicePlate: cannot save XP Luna recents: {error}");
                        }
                    }
                }
                Err(error) => {
                    eprintln!("RicePlate: cannot launch desktop application: {error}");
                    self.show_failure(osd::Failure::AppStart);
                }
            }
        }
    }

    fn activate_action(&mut self, action: &str, qh: &QueueHandle<Self>) {
        if action == "show-desktop" {
            if self.menu_state.visible {
                self.set_menu_visible(false, qh);
            }
            self.toggle_show_desktop(qh);
            return;
        }
        if matches!(action, "internet" | "email") {
            // Schema-v13 Start/Quick Launch: only a real discovered XDG
            // application is launched (see native_menu::BROWSER_APPS).
            self.menu_state.refresh_apps();
            if let Some(app) = self
                .menu_state
                .default_app(action)
                .map(|app| app.action.clone())
            {
                self.activate_action(&app, qh);
            } else {
                eprintln!("RicePlate: no installed application for {action}");
                self.menu_state.notice = Some(if action == "internet" {
                    "No web browser installed"
                } else {
                    "No e-mail app installed"
                });
                if self.menu_state.visible {
                    self.redraw_menu(qh);
                } else {
                    self.show_failure(osd::Failure::AppStart);
                }
            }
            return;
        }
        if action == "search" {
            if self.menu_state.visible {
                self.menu_state.start_search();
                self.redraw_menu(qh);
            }
            return;
        }
        if action == "recent-documents" {
            if self.menu_state.visible {
                self.menu_state.show_recent();
                self.redraw_menu(qh);
            }
            return;
        }
        // XP structure (P1-2): My Pictures / My Music are folder links. An
        // absent folder says so in the menu instead of opening something else.
        if matches!(action, "pictures" | "music") && self.menu_state.visible {
            if let Some(reason) = self.menu_state.unavailable_reason(action) {
                eprintln!("RicePlate: Start entry unavailable: {reason}");
                self.menu_state.notice = Some(reason);
                self.redraw_menu(qh);
                return;
            }
        }
        if let Some(command) = action.strip_prefix("start:") {
            self.activate_start_command(command, qh);
            return;
        }
        if action.starts_with("file:///") {
            // A Start Search hit on a recent document.
            self.open_recent_document(action, qh);
            return;
        }
        if action == "printers" {
            if let Some(tool) = self.menu_state.printer_tool().map(str::to_owned) {
                self.activate_action(&tool, qh);
            } else {
                let reason = self.menu_state.printers().reason();
                eprintln!("RicePlate: Printers and Faxes unavailable: {reason}");
                self.menu_state.notice = Some(reason);
                if self.menu_state.visible {
                    self.redraw_menu(qh);
                }
            }
            return;
        }
        if native_menu::START_PENDING_ACTIONS.contains(&action) {
            // Recent documents, printers and the Turn Off dialog land in
            // LX3/LX4. Say so; never close the menu as if something ran.
            eprintln!("RicePlate: {action} is not available in this build");
            self.menu_state.notice = Some("Not available yet");
            if self.menu_state.visible {
                self.redraw_menu(qh);
            }
            return;
        }
        // v13 footer identifiers (LX3): each only opens its confirmation
        // dialog. Nothing session- or power-related runs from here.
        if matches!(action, "turn-off" | "log-off") {
            if action == "log-off" && !logout_available() {
                eprintln!("RicePlate: log off unavailable outside a labwc-managed session");
                self.menu_state.notice = Some("Log Off is unavailable in previews");
                if self.menu_state.visible {
                    self.redraw_menu(qh);
                }
                return;
            }
            self.open_luna_dialog(
                if action == "turn-off" {
                    luna_dialog::Kind::TurnOff
                } else {
                    luna_dialog::Kind::LogOff
                },
                qh,
            );
            return;
        }
        if matches!(action, "run" | "help") {
            // The schema permits these only in the themed columns profile.
            if self.recipe.menu.as_ref().is_some_and(|menu| {
                menu.presentation == recipe::MenuPresentation::Columns && menu.palette.is_some()
            }) {
                if action == "help" {
                    // Help and Support is the Help page of the Luna Control
                    // Panel; the small native help dialog is only the
                    // fallback when the Control Panel cannot be started.
                    if self.menu_state.visible {
                        self.set_menu_visible(false, qh);
                    }
                    if self.try_launch_luna_settings("help") {
                        return;
                    }
                }
                self.open_luna_dialog(
                    if action == "run" {
                        luna_dialog::Kind::Run
                    } else {
                        luna_dialog::Kind::Help
                    },
                    qh,
                );
            }
            return;
        }
        if action == "notifications" {
            self.request_notifications(NotificationIntent::Refresh, qh);
            return;
        }
        if action == "settings" && self.recipe.id == "xp-luna-columns" {
            if self.menu_state.visible {
                self.set_menu_visible(false, qh);
            }
            self.launch_luna_settings("home");
            return;
        }
        if let Some(control) = ControlAction::from_id(action) {
            let supported = control.available(&self.system_status);
            let idle = self.control_pending.is_none();
            let sent = supported && idle && try_queue_control(&mut self.control_sender, control);
            if self.control_sender.is_none() {
                // A stale readback must never survive a verified disconnected
                // worker, or make subsequent menu/AT-SPI actions look enabled.
                self.system_status = SystemStatus::default();
                self.osd_state.forget_audio();
                self.control_pending = None;
            }
            if sent {
                self.control_pending = Some(control);
                self.control_result = None;
            } else if supported && idle {
                self.control_result = Some((control, false));
            }
            self.menu_state.notice = Some(if sent {
                "Applying..."
            } else if !supported {
                "Hardware unavailable"
            } else if !idle {
                "Control busy"
            } else if self.control_sender.is_none() {
                "Hardware backend disconnected"
            } else {
                "Unavailable or denied"
            });
            if self.menu_state.visible {
                self.redraw_menu(qh);
            }
            self.request_redraw(qh);
            self.redraw_widgets();
            return;
        }
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if action == "logout" && !logout_available() {
            eprintln!("RicePlate: log out unavailable outside a labwc-managed session");
            return;
        }
        if matches!(
            action,
            "documents" | "computer" | "pictures" | "music" | "network" | "trash"
        ) {
            luna_places::launch(action, self.recipe.id == "xp-luna-columns");
            return;
        }
        if action.starts_with("desktop:") {
            self.launch_installed_app(action);
            return;
        }
        // The external applications popup is a single session-owned child:
        // fast pointer/keyboard repeats must not create competing focus grabs.
        if action == "applications" {
            match self.external_launcher.activate() {
                Ok(true) => {}
                Ok(false) => eprintln!("RicePlate: external launcher already active"),
                Err(error) => {
                    eprintln!("RicePlate: cannot open application launcher: {error}");
                    self.show_failure(osd::Failure::Launcher);
                }
            }
            return;
        }
        if action == "terminal" {
            self.menu_state.refresh_apps();
            if let Some(app) =
                start_backends::default_terminal(|id| self.menu_state.app_path(id).is_some())
            {
                self.launch_installed_app(&app);
                return;
            }
        }
        let (program, args): (&str, &[&str]) = match action {
            "terminal" => ("foot", &[]),
            "settings" => ("ricebowl", &["de", "settings"]),
            // Strict, fixed argv: opens only the GTK browser, no watcher.
            "clip-history" => ("ricebowl", &["de", "clip", "--clip-op", "gui"]),
            "lock" => ("ricebowl", &["de", "lock"]),
            "logout" => ("labwc", &["--exit"]),
            _ => return, // Validated recipe contract disallows other IDs.
        };
        let failure = if action == "settings" {
            osd::Failure::Settings
        } else {
            osd::Failure::Command
        };
        self.watch_helper(
            failure,
            Some(HELPER_START_WINDOW),
            Command::new(program).args(args).spawn(),
            &format!("run {action}"),
        );
    }

    fn activate_menu_action(&mut self, action: &str, qh: &QueueHandle<Self>) {
        // Only the opt-in Luna columns rice replaces the external launcher
        // with an XP-style All Programs page. Desktop shortcuts and every
        // other menu presentation retain their existing fuzzel action.
        if action == "applications"
            && self.recipe.menu.as_ref().is_some_and(|menu| {
                menu.presentation == recipe::MenuPresentation::Columns && menu.palette.is_some()
            })
        {
            if self
                .recipe
                .menu
                .as_ref()
                .is_some_and(|menu| menu.start.is_some())
            {
                // LX4: All Programs ▸ cascade (typing still filters). The
                // keyboard opens it from `start_key`; a click or AT-SPI
                // activation gets the category column with nothing opened.
                if !self.menu_state.flyout().programs {
                    self.menu_state.show_programs_cascade_pointer();
                }
            } else {
                self.menu_state.show_programs();
            }
            self.redraw_menu(qh);
        } else {
            self.activate_action(action, qh);
        }
    }

    fn request_notifications(&mut self, intent: NotificationIntent, qh: &QueueHandle<Self>) {
        // Snapshot the exact reviewed row BEFORE begin() makes the view busy.
        // A numeric Mako ID alone can refer to an unrelated message after
        // replacement or a host restart. Even on delayed worker dispatch,
        // the Python bridge must verify both owner PID and full row fields.
        let guarded = match &intent {
            NotificationIntent::Refresh => None,
            NotificationIntent::Dismiss(id) | NotificationIntent::Invoke(id, _) => {
                self.notification_state.guarded_notice(*id)
            }
        };
        let revision = self.notification_state.begin();
        let request = match (intent, guarded) {
            (NotificationIntent::Refresh, _) => NotificationRequest::Refresh(revision),
            (NotificationIntent::Dismiss(id), Some((owner, expected))) => {
                NotificationRequest::Dismiss {
                    revision,
                    id,
                    owner,
                    expected,
                }
            }
            (NotificationIntent::Invoke(id, key), Some((owner, expected))) => {
                NotificationRequest::Invoke {
                    revision,
                    id,
                    key,
                    owner,
                    expected,
                }
            }
            _ => {
                self.notification_state
                    .update(revision, Err("Stale RicePop action; refresh"));
                self.redraw_menu(qh);
                return;
            }
        };
        if self
            .notification_sender
            .as_ref()
            .is_none_or(|sender| sender.try_send(request).is_err())
        {
            self.notification_state
                .update(revision, Err("RicePop busy or unavailable"));
        }
        self.redraw_menu(qh);
    }

    /// LX4: grow/shrink the active native Start surface for its open
    /// cascades and prepare faces. False while a resize is pending.
    fn sync_start_menu_size(&mut self, qh: &QueueHandle<Self>) -> bool {
        let Some(menu) = self.recipe.menu.as_ref() else {
            return true;
        };
        if menu.start.is_none() || menu.palette.is_none() || self.notification_state.open {
            return true;
        }
        let Some(active) = self.active_menu.clone() else {
            return true;
        };
        let output = self
            .menu_layer
            .iter()
            .chain(self.menu_mirrors.iter())
            .find(|layer| layer.surface.wl_surface() == &active)
            .and_then(|layer| layer.output.clone())
            .or_else(|| self.primary_output.clone());
        let available = output
            .as_ref()
            .and_then(|output| self.logical_output_size(output))
            .map_or(u32::MAX, |(width, _)| width.saturating_sub(8));
        let wanted = self.menu_state.start_logical_width(menu);
        let Some(layer) = self
            .menu_layer
            .iter_mut()
            .chain(self.menu_mirrors.iter_mut())
            .find(|layer| layer.surface.wl_surface() == &active)
        else {
            return true;
        };
        if native_menu::compact_layout(layer.size) {
            return true;
        }
        let base_width =
            (f64::from(native_menu::WIDTH) * luna_start::scale(layer.size)).round() as u32;
        let size = native_menu::start_surface_size((base_width, layer.size.1), wanted, available);
        let granted = (f64::from(size.0) / luna_start::scale(size)).floor() as u32;
        self.menu_state.set_start_viewport(granted);
        // The buffer the faces are prepared for: the shell-wide output scale
        // of this surface (`SurfaceScales`), like every other surface.
        let font_buffer = self.surface_scales.prepare(&active, size).buffer;
        let fonts = self.start_fonts.get_or_insert_with(|| {
            let fonts = start_fonts::StartFonts::load(
                self.recipe
                    .native_art
                    .as_ref()
                    .and_then(|art| art.font.as_ref()),
            );
            if !self.start_font_logged {
                self.start_font_logged = true;
                eprintln!("RicePlate: Start menu face {:?}", fonts.family());
            }
            fonts
        });
        luna_start::prepare_fonts(fonts, font_buffer);
        if size != layer.size && layer.configured {
            if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                eprintln!(
                    "RicePlate: menu trace start cascade {:?} -> {:?}",
                    layer.size, size
                );
            }
            layer.request_size(size, qh);
            return false;
        }
        true
    }

    /// Restore every Start surface to its base size (no cascade) when hidden.
    fn reset_start_menu_size(&mut self, qh: &QueueHandle<Self>) {
        if !self
            .recipe
            .menu
            .as_ref()
            .is_some_and(|menu| menu.start.is_some() && menu.palette.is_some())
        {
            return;
        }
        for layer in self
            .menu_layer
            .iter_mut()
            .chain(self.menu_mirrors.iter_mut())
        {
            if native_menu::compact_layout(layer.size) {
                continue;
            }
            let base = (
                (f64::from(native_menu::WIDTH) * luna_start::scale(layer.size)).round() as u32,
                layer.size.1,
            );
            if base != layer.size {
                layer.request_size(base, qh);
            }
        }
    }

    /// LX4 My Recent Documents: fixed argv `gio open <file URI>`, no shell.
    fn open_recent_document(&mut self, uri: &str, qh: &QueueHandle<Self>) {
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if !uri.starts_with("file:///") {
            return;
        }
        match Command::new("gio").arg("open").arg(uri).spawn() {
            Ok(child) => {
                eprintln!("RicePlate: opening recent document");
                self.app_launches
                    .push(("recent-document".to_owned(), child));
            }
            Err(error) => {
                eprintln!("RicePlate: cannot open recent document: {error}");
                self.show_failure(osd::Failure::AppStart);
            }
        }
    }

    /// Open the cascade whose hover delay elapsed (Start menu only).
    fn process_menu_hover(&mut self, qh: &QueueHandle<Self>) {
        let Some(cascade) = self.menu_state.take_hover_due(Instant::now()) else {
            return;
        };
        match cascade {
            native_menu::Cascade::Programs => {
                // Hover opens the category column only; a category opens
                // when the pointer reaches it.
                self.menu_state.show_programs_cascade_pointer();
                self.menu_state.selected = 0;
            }
            native_menu::Cascade::Recent => self.menu_state.show_recent(),
        }
        self.redraw_menu(qh);
    }

    /// LX4 Start pointer: hover opens cascades (XP), the wheel scrolls a
    /// cascade column, clicks on cascade rows launch/open. Returns whether
    /// to repaint. Left/right presses on base tiles fall through to the
    /// generic handler unless `start_pointer_consumed` is set.
    fn start_pointer(&mut self, kind: &PointerEventKind, pointer: (f64, f64)) -> bool {
        let Some(menu) = self.recipe.menu.as_ref() else {
            return false;
        };
        let hit = self.menu_state.start_hit(menu, pointer.0, pointer.1);
        match kind {
            PointerEventKind::Axis { vertical, .. } => {
                if let Some(MenuHit::Flyout(column, _)) = hit {
                    let steps = if vertical.discrete != 0 {
                        vertical.discrete
                    } else {
                        (vertical.absolute / 15.0).round() as i32
                    };
                    self.start_pointer_consumed = true;
                    return self.menu_state.scroll_flyout(menu, column, steps);
                }
                false
            }
            PointerEventKind::Leave { .. } => {
                self.menu_state.hover_cascade_anchor(None, Instant::now());
                self.menu_state.footer_hover.take().is_some()
            }
            PointerEventKind::Motion { .. } | PointerEventKind::Enter { .. } => {
                let hovered = match hit {
                    Some(MenuHit::FooterLock | MenuHit::FooterLogout | MenuHit::FooterTurnOff) => {
                        hit
                    }
                    _ => None,
                };
                let mut changed = self.menu_state.footer_hover != hovered;
                self.menu_state.footer_hover = hovered;
                match hit {
                    Some(MenuHit::Flyout(column, row)) => {
                        changed |= self.menu_state.hover_flyout(menu, column, row);
                    }
                    Some(MenuHit::Action(index)) => {
                        if self.menu_state.selected != index || self.menu_state.selection_hidden {
                            self.menu_state.selected = index;
                            self.menu_state.reveal_selection();
                            changed = true;
                        }
                        let tiles = self.menu_state.start_tiles(menu);
                        let tile = tiles.iter().find(|tile| tile.index == index);
                        let action = tile.map(|tile| tile.action);
                        let right = tile.is_some_and(|tile| tile.x >= native_menu::COLUMNS_SPLIT);
                        let anchor = match action {
                            Some("applications") => Some(native_menu::Cascade::Programs),
                            Some("recent-documents") => Some(native_menu::Cascade::Recent),
                            _ => None,
                        };
                        // XP opens a submenu only after the pointer rests on
                        // its anchor; leaving cancels the pending open.
                        changed |= self.menu_state.hover_cascade_anchor(anchor, Instant::now());
                        let item_flyout = self.menu_state.flyout().recent;
                        if anchor.is_none() && item_flyout && right {
                            self.menu_state.close_flyouts();
                            changed = true;
                        }
                    }
                    Some(MenuHit::StartBase(index)) => {
                        self.menu_state.hover_cascade_anchor(None, Instant::now());
                        let tiles = self.menu_state.start_tiles(menu);
                        if let Some(tile) = tiles.iter().find(|tile| tile.index == index) {
                            if tile.action != "applications" && tile.x < native_menu::COLUMNS_SPLIT
                            {
                                self.menu_state.back();
                                self.menu_state.selected = index;
                                changed = true;
                            }
                        }
                    }
                    _ => {}
                }
                changed
            }
            PointerEventKind::Press {
                button: BTN_LEFT, ..
            } => match hit {
                Some(MenuHit::Flyout(column, row)) => {
                    self.start_pointer_consumed = true;
                    self.pending_start_outcome =
                        self.menu_state.flyout_activation(menu, column, row);
                    false
                }
                Some(MenuHit::FlyoutBlank) => {
                    self.start_pointer_consumed = true;
                    if self.menu_state.cascade_open() {
                        self.menu_state.back();
                        self.menu_state.close_flyouts();
                        return true;
                    }
                    false
                }
                Some(MenuHit::StartBase(index)) => {
                    self.start_pointer_consumed = true;
                    let action = self
                        .menu_state
                        .start_tiles(menu)
                        .iter()
                        .find(|tile| tile.index == index)
                        .map(|tile| tile.action.to_owned());
                    if action.as_deref() == Some("applications") {
                        return false; // the open cascade's own anchor
                    }
                    self.menu_state.back();
                    self.menu_state.selected = index;
                    if let Some(action) = action {
                        self.pending_start_outcome =
                            Some(native_menu::StartOutcome::Launch(action));
                    }
                    true
                }
                Some(MenuHit::Action(index)) => {
                    // Clicking the already-open cascade's anchor keeps it.
                    let action = self
                        .menu_state
                        .start_tiles(menu)
                        .iter()
                        .find(|tile| tile.index == index)
                        .map(|tile| tile.action);
                    let flyout = self.menu_state.flyout();
                    let open = match action {
                        Some("recent-documents") => flyout.recent,
                        _ => false,
                    };
                    if open {
                        self.start_pointer_consumed = true;
                    }
                    false
                }
                _ => false,
            },
            _ => false,
        }
    }

    fn start_outcome(&mut self, outcome: native_menu::StartOutcome, qh: &QueueHandle<Self>) {
        match outcome {
            native_menu::StartOutcome::Redraw => self.redraw_menu(qh),
            native_menu::StartOutcome::Launch(action) => self.activate_menu_action(&action, qh),
            native_menu::StartOutcome::Open(uri) => self.open_recent_document(&uri, qh),
        }
    }

    fn redraw_menu(&mut self, qh: &QueueHandle<Self>) {
        self.sync_menu_ime(ChangeCause::Other);
        if !self.sync_start_menu_size(qh) {
            return; // a resized Start surface repaints on its configure
        }
        let Some(active) = self.active_menu.as_ref() else {
            return;
        };
        if self.notification_state.open {
            let size = self.active_menu_size();
            self.notification_state
                .set_compact_viewport(native_menu::compact_layout(size).then_some(size));
        }
        // The renderer and AT-SPI model consume one verified owner-worker snapshot.
        let controls = Some(MenuControlVisual {
            status: &self.system_status,
            pending: self.control_pending,
            result: self.control_result,
            worker_ready: self.control_sender.is_some(),
        });
        let layer = self
            .menu_layer
            .as_mut()
            .filter(|menu| menu.surface.wl_surface() == active)
            .or_else(|| {
                self.menu_mirrors
                    .iter_mut()
                    .find(|menu| menu.surface.wl_surface() == active)
            });
        let (Some(layer), Some(menu)) = (layer, self.recipe.menu.as_ref()) else {
            return;
        };
        if !layer.configured || !self.menu_state.visible {
            return;
        }
        let surface = layer.surface.wl_surface();
        let Some(pool) = layer.pool.as_mut() else {
            return;
        };
        let native_start = menu.start.is_some()
            && menu.palette.is_some()
            && menu.presentation == recipe::MenuPresentation::Columns
            && !self.notification_state.open
            && !native_menu::compact_layout(layer.size);
        // LX4/P0-1: the native Start (and the logical RicePop/compact menu
        // states) are painted at this surface's output scale from the shared
        // `SurfaceScales` registry, mapped back to the logical size. Only the
        // resampled "fit" state of odd sizes stays 1:1.
        let logical_state = native_menu::compact_layout(layer.size)
            || layer.size == (native_menu::WIDTH, native_menu::HEIGHT);
        let plan = self.surface_scales.prepare(surface, layer.size);
        let scaled = native_start || logical_state;
        let state_scale = if scaled && !native_start {
            plan.scale120
        } else {
            raster::UNIT_SCALE
        };
        let (width, height) = if scaled { plan.buffer } else { layer.size };
        if scaled {
            self.surface_scales.apply(surface, layer.size, plan);
        } else {
            self.surface_scales.apply_unscaled(surface);
        }
        let (buffer, canvas) = match pool.create_buffer(
            width as i32,
            height as i32,
            (width * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePlate: native menu buffer unavailable: {error}");
                return;
            }
        };
        if native_start {
            // LX4: XP Start painted at output resolution (luna_start).
            if let Some(fonts) = self.start_fonts.as_ref() {
                luna_start::paint(
                    canvas,
                    (width, height),
                    &luna_start::Inputs {
                        menu,
                        style: &self.recipe,
                        state: &self.menu_state,
                        fonts,
                        logout_enabled: logout_available(),
                        user: &start_user_name(),
                    },
                );
            }
        } else if self.notification_state.open && native_menu::compact_layout(layer.size) {
            raster::with_paint_scale(state_scale, || {
                paint_compact_notifications(
                    canvas,
                    &self.recipe,
                    &self.notification_state,
                    layer.size,
                )
            });
        } else if native_menu::compact_layout(layer.size) {
            // Keep the bitmap font at its native pixel size on rotated/small
            // outputs; actions and optional composed sections become a paged
            // list rather than shrinking into unreadable miniature tiles.
            raster::with_paint_scale(state_scale, || {
                paint_compact_menu_state(
                    canvas,
                    menu,
                    &self.recipe,
                    &self.menu_state,
                    layer.size,
                    controls,
                )
            });
        } else if layer.size == (native_menu::WIDTH, native_menu::HEIGHT) {
            raster::with_paint_scale(state_scale, || {
                if self.notification_state.open {
                    paint_notifications(canvas, &self.recipe, &self.notification_state);
                } else {
                    paint_menu_state(canvas, menu, &self.recipe, &self.menu_state, controls);
                }
            });
        } else {
            // The menu and RicePop detail states share a 320×304 logical hit
            // vocabulary. Fit that complete surface on small/rotated outputs
            // without silently clipping actions or changing keyboard order.
            let mut original = vec![0_u8; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
            if self.notification_state.open {
                paint_notifications(&mut original, &self.recipe, &self.notification_state);
            } else {
                paint_menu_state(
                    &mut original,
                    menu,
                    &self.recipe,
                    &self.menu_state,
                    controls,
                );
            }
            if self.recipe.id == "xp-luna-columns"
                && !self.notification_state.open
                && layer.size.0 > native_menu::WIDTH
                && layer.size.1 > native_menu::HEIGHT
            {
                // Historical 320px menu logic stays authoritative for input,
                // but enlarged Luna menus no longer use chunky nearest-neighbor
                // stretching of proportional glyphs and thin 1px borders.
                fit_luna_menu_pixels(&original, canvas, layer.size);
            } else {
                fit_menu_pixels(&original, canvas, layer.size);
            }
        }
        surface.damage_buffer(0, 0, width as i32, height as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: native menu attach failed: {error}");
            self.closed = true;
            return;
        }
        layer.surface.commit();
    }

    fn set_calendar_visible(&mut self, visible: bool, qh: &QueueHandle<Self>) {
        if visible {
            if let Some(surface) = self
                .calendar_layer
                .as_ref()
                .map(|calendar| calendar.surface.wl_surface().clone())
            {
                self.show_calendar_at(surface, qh);
            }
            return;
        }
        self.calendar_state.visible = false;
        self.calendar_focused = false;
        self.active_calendar = None;
        for layer in self
            .calendar_layer
            .iter_mut()
            .chain(self.calendar_mirrors.iter_mut())
        {
            layer.pool = None;
            layer
                .surface
                .set_keyboard_interactivity(KeyboardInteractivity::None);
            layer.surface.set_margin(
                if self.recipe.top {
                    self.recipe.height as i32
                } else {
                    0
                },
                MAX_WIDTH as i32,
                if self.recipe.top {
                    0
                } else {
                    self.recipe.height as i32
                },
                0,
            );
            layer.surface.commit();
        }
        self.maybe_collapse_luna_panel(qh);
    }

    fn show_calendar_at(&mut self, surface: wl_surface::WlSurface, qh: &QueueHandle<Self>) {
        if !self
            .calendar_layer
            .iter()
            .chain(self.calendar_mirrors.iter())
            .any(|calendar| calendar.surface.wl_surface() == &surface)
        {
            return;
        }
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if self.tray_popup_open() {
            self.set_tray_popup_visible(false, qh);
        }
        self.calendar_state.open(Local::now().date_naive());
        self.calendar_focused = false;
        self.active_calendar = Some(surface.clone());
        for layer in self
            .calendar_layer
            .iter()
            .chain(self.calendar_mirrors.iter())
        {
            let active = layer.surface.wl_surface() == &surface;
            layer.surface.set_keyboard_interactivity(if active {
                KeyboardInteractivity::OnDemand
            } else {
                KeyboardInteractivity::None
            });
            layer.surface.set_margin(
                if self.recipe.top {
                    self.recipe.height as i32
                } else {
                    0
                },
                if active { 8 } else { MAX_WIDTH as i32 },
                if self.recipe.top {
                    0
                } else {
                    self.recipe.height as i32
                },
                0,
            );
            layer.surface.commit();
        }
        self.redraw_calendar(qh);
    }

    fn toggle_calendar_for_panel(&mut self, mirror: Option<usize>, qh: &QueueHandle<Self>) {
        let target = match mirror {
            Some(index) => self
                .mirrors
                .get(index)
                .and_then(|panel| {
                    self.calendar_mirrors
                        .iter()
                        .find(|calendar| calendar.output.as_ref() == Some(&panel.output))
                })
                .map(|calendar| calendar.surface.wl_surface().clone()),
            None => self
                .calendar_layer
                .as_ref()
                .map(|calendar| calendar.surface.wl_surface().clone()),
        };
        let Some(target) = target else {
            return;
        };
        if self.calendar_state.visible && self.active_calendar.as_ref() == Some(&target) {
            self.set_calendar_visible(false, qh);
        } else {
            self.show_calendar_at(target, qh);
        }
    }

    fn redraw_calendar(&mut self, _qh: &QueueHandle<Self>) {
        let Some(active) = self.active_calendar.as_ref() else {
            return;
        };
        let layer = self
            .calendar_layer
            .as_mut()
            .filter(|calendar| calendar.surface.wl_surface() == active)
            .or_else(|| {
                self.calendar_mirrors
                    .iter_mut()
                    .find(|calendar| calendar.surface.wl_surface() == active)
            });
        let Some(layer) = layer else {
            return;
        };
        if !layer.configured || !self.calendar_state.visible {
            return;
        }
        let surface = layer.surface.wl_surface();
        // Keep the popup's shared-memory allocation lazy during idle sessions.
        if layer.pool.is_none() {
            let bytes = (calendar::WIDTH * calendar::HEIGHT * 4 * 2) as usize;
            match SlotPool::new(bytes, &self.shm) {
                Ok(pool) => layer.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: calendar allocation failed: {error}");
                    self.set_calendar_visible(false, _qh);
                    return;
                }
            }
        }
        let Some(pool) = layer.pool.as_mut() else {
            return;
        };
        let plan = self
            .surface_scales
            .prepare(surface, (calendar::WIDTH, calendar::HEIGHT));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePlate: calendar buffer unavailable: {error}");
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_calendar(canvas, &self.recipe, &self.calendar_state)
        });
        self.surface_scales
            .apply(surface, (calendar::WIDTH, calendar::HEIGHT), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: calendar attach failed: {error}");
            self.closed = true;
            return;
        }
        layer.surface.commit();
    }

    fn redraw_osd(&mut self) {
        let Some(notice) = self.osd_state.current.as_ref() else {
            return;
        };
        let Some(layer) = self.osd_layer.as_mut() else {
            return;
        };
        if !layer.configured {
            return;
        }
        if layer.pool.is_none() {
            let bytes = (osd::WIDTH * osd::HEIGHT * 4 * 2) as usize;
            match SlotPool::new(bytes, &self.shm) {
                Ok(pool) => layer.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePop: OSD allocation failed: {error}");
                    return;
                }
            }
        }
        let Some(pool) = layer.pool.as_mut() else {
            return;
        };
        let plan = self
            .surface_scales
            .prepare(layer.surface.wl_surface(), (osd::WIDTH, osd::HEIGHT));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePop: deferring busy OSD buffer: {error}");
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || paint_osd(canvas, &self.recipe, notice));
        layer
            .surface
            .set_margin(osd_top_margin(&self.recipe), 16, 0, 0);
        let surface = layer.surface.wl_surface();
        self.surface_scales
            .apply(surface, (osd::WIDTH, osd::HEIGHT), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePop: OSD attach failed: {error}");
            self.hide_osd();
            return;
        }
        layer.surface.commit();
    }

    fn hide_osd(&mut self) {
        if let Some(layer) = self.osd_layer.as_mut() {
            layer.pool = None;
            layer
                .surface
                .set_margin(osd_top_margin(&self.recipe), MAX_WIDTH as i32, 0, 0);
            layer.surface.commit();
        }
    }

    fn redraw_icon(&mut self, index: usize) {
        let Some(layer) = self.icon_layers.get(index) else {
            return;
        };
        if !layer.configured || layer.placed.is_none() {
            return;
        }
        let width = recipe::ICON_WIDTH;
        let height = recipe::ICON_HEIGHT;
        if self.desktop_icon_pool.is_none() {
            let bytes = width as usize * height as usize * 4 * 2;
            match SlotPool::new(bytes, &self.shm) {
                Ok(pool) => self.desktop_icon_pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: cannot allocate icon memory: {error}");
                    self.closed = true;
                    return;
                }
            }
        }
        let Some(layer) = self.icon_layers.get_mut(index) else {
            return;
        };
        let surface = layer.surface.wl_surface();
        let pool = self
            .desktop_icon_pool
            .as_mut()
            .expect("configured icon has pool");
        let plan = self.surface_scales.prepare(surface, (width, height));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePlate: desktop icon buffer unavailable: {error}");
                return;
            }
        };
        let icon = &self.recipe.desktop_icons[layer.recipe_index];
        let icon_index = match icon.action.as_str() {
            "applications" => Some(0),
            "terminal" => Some(1),
            "lock" => Some(2),
            _ => None,
        };
        let icon_pixels = icon_index.and_then(|which| {
            self.recipe
                .native_art
                .as_ref()
                .and_then(|art| art.icons[which].as_ref())
        });
        let focused = self.focused_icon == Some(index)
            || (self.recipe.id == "xp-luna-columns" && self.desktop_selection.is_selected(index));
        raster::with_paint_scale(plan.scale120, || {
            paint_icon(canvas, icon, &self.recipe, focused, icon_pixels)
        });
        self.surface_scales.apply(surface, (width, height), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: desktop icon attach failed: {error}");
            self.closed = true;
            return;
        }
        layer.surface.commit();
    }

    fn widget_action(&self, index: usize) -> Option<&str> {
        let layer = self.widget_layers.get(index)?;
        layer.placed?;
        let widget = self
            .recipe
            .composition
            .as_ref()?
            .widgets
            .get(layer.recipe_index)?;
        match &widget.kind {
            recipe::DesktopWidgetKind::Action(action) => Some(action),
            _ => None,
        }
    }

    fn desktop_action_enabled(&self, action: &str) -> bool {
        ControlAction::from_id(action).is_none_or(|control| {
            ControlFeedback::snapshot(
                control,
                &self.system_status,
                self.control_pending,
                self.control_result,
                self.control_sender.is_some(),
            )
            .is_actionable()
        })
    }

    fn desktop_action_state(&self, action: &str) -> &'static str {
        let Some(control) = ControlAction::from_id(action) else {
            return ui_language::t("Press Enter or click");
        };
        ControlFeedback::snapshot(
            control,
            &self.system_status,
            self.control_pending,
            self.control_result,
            self.control_sender.is_some(),
        )
        .desktop_hint()
    }

    fn redraw_widget(&mut self, index: usize) {
        let Some(widget) = self.recipe.composition.as_ref().and_then(|composition| {
            self.widget_layers
                .get(index)
                .and_then(|layer| composition.widgets.get(layer.recipe_index))
        }) else {
            return;
        };
        let (title, lines) = match &widget.kind {
            recipe::DesktopWidgetKind::Clock => (ui_language::t("Clock"), vec![self.clock.clone()]),
            recipe::DesktopWidgetKind::Date => (
                ui_language::t("Date"),
                vec![
                    ui_language::session()
                        .short_date(Local::now().date_naive())
                        .rsplit_once(' ')
                        .map_or_else(String::new, |(day, _)| day.to_owned()),
                    Local::now().format("%Y").to_string(),
                ],
            ),
            recipe::DesktopWidgetKind::System => (
                ui_language::t("System"),
                vec![
                    ui_language::tf("Network: {}", &[&self.system_status.network.label()]),
                    ui_language::tf("Audio: {}", &[&self.system_status.audio.label()]),
                ],
            ),
            recipe::DesktopWidgetKind::Network => (
                widget.title.as_deref().unwrap_or(ui_language::t("Network")),
                vec![self.system_status.network.label().to_string()],
            ),
            recipe::DesktopWidgetKind::Audio => (
                widget.title.as_deref().unwrap_or(ui_language::t("Audio")),
                vec![self.system_status.audio.label().to_string()],
            ),
            recipe::DesktopWidgetKind::Battery => (
                widget.title.as_deref().unwrap_or(ui_language::t("Battery")),
                vec![self.power.label().to_string()],
            ),
            recipe::DesktopWidgetKind::Bluetooth => (
                widget
                    .title
                    .as_deref()
                    .unwrap_or(ui_language::t("Bluetooth")),
                vec![self.system_status.bluetooth.label().to_string()],
            ),
            recipe::DesktopWidgetKind::Text(value) => (ui_language::t("Text"), vec![value.clone()]),
            recipe::DesktopWidgetKind::Action(action) => (
                widget.title.as_deref().unwrap_or(ui_language::t("Action")),
                vec![
                    action.replace('-', " "),
                    self.desktop_action_state(action).to_string(),
                ],
            ),
        };
        let interactive = matches!(&widget.kind, recipe::DesktopWidgetKind::Action(_));
        let disabled = matches!(&widget.kind, recipe::DesktopWidgetKind::Action(action)
            if !self.desktop_action_enabled(action));
        let focused = self.focused_widget == Some(index) && self.keyboard_widget_surface.is_some();
        let hovered = self.hovered_widget == Some(index);
        let Some(layer) = self.widget_layers.get_mut(index) else {
            return;
        };
        if !layer.configured || layer.placed.is_none() {
            return;
        }
        let width = recipe::DESKTOP_WIDGET_WIDTH;
        let height = recipe::DESKTOP_WIDGET_HEIGHT;
        let Some(pool) = layer.pool.as_mut() else {
            return;
        };
        let plan = self
            .surface_scales
            .prepare(layer.surface.wl_surface(), (width, height));
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePlate: desktop widget buffer unavailable: {error}");
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_desktop_widget(
                canvas,
                title,
                &lines,
                &self.recipe,
                interactive,
                focused,
                hovered,
                disabled,
            )
        });
        let surface = layer.surface.wl_surface();
        self.surface_scales.apply(surface, (width, height), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: desktop widget attach failed: {error}");
            return;
        }
        layer.surface.commit();
    }

    fn redraw_widgets(&mut self) {
        for index in 0..self.widget_layers.len() {
            self.redraw_widget(index);
        }
    }

    /// Allocate the buffer pool for a native menu at its settled size,
    /// mark it configured and repaint.
    fn settle_menu_layer(&mut self, surface: &wl_surface::WlSurface, qh: &QueueHandle<Self>) {
        let Some(menu_layer) = self
            .menu_layer
            .iter_mut()
            .chain(self.menu_mirrors.iter_mut())
            .find(|menu| menu.surface.wl_surface() == surface)
        else {
            return;
        };
        if self.menu_state.visible && menu_layer.pool.is_none() {
            let size = menu_layer.size;
            let byte_count = (size.0 * size.1 * 4 * 2) as usize;
            match SlotPool::new(byte_count, &self.shm) {
                Ok(pool) => menu_layer.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: cannot allocate native menu: {error}");
                    self.set_menu_visible(false, qh);
                    return;
                }
            }
        }
        menu_layer.configured = true;
        self.redraw_menu(qh);
    }

    fn logical_output_size(&self, output: &wl_output::WlOutput) -> Option<(u32, u32)> {
        let info = self.outputs.info(output)?;
        // xdg-output logical dimensions include fractional scale and rotation.
        // Old compositors may expose only physical mode and integer scale.
        let (width, height) = info.logical_size.or_else(|| {
            info.modes.iter().find(|mode| mode.current).map(|mode| {
                let scale = info.scale_factor.max(1);
                (mode.dimensions.0 / scale, mode.dimensions.1 / scale)
            })
        })?;
        if width <= 0 || height <= 0 {
            return None;
        }
        Some((width as u32, height as u32))
    }

    fn icon_output_name(&self, layer_index: usize) -> Option<String> {
        let layer = self.icon_layers.get(layer_index)?;
        let output = layer
            .bound_output
            .as_ref()
            .or(self.primary_output.as_ref())
            .or(layer.output.as_ref())?;
        self.outputs.info(output)?.name
    }

    fn move_icon(&mut self, layer_index: usize, desired: (u32, u32)) {
        let recipe_index = self.icon_layers[layer_index].recipe_index;
        let coords = icon_positions::Coordinates {
            x: desired.0,
            y: desired.1,
        };
        if let Some(output) = self.icon_output_name(layer_index) {
            // First move on this output: keep the displayed default grid
            // arrangement for the other icons instead of recipe pixels.
            let mut outputs = self.icon_outputs.clone();
            self.luna_materialize_layout(&mut outputs, &output);
            self.icon_outputs = outputs;
            if let Err(error) =
                self.icon_outputs
                    .set(&output, &self.recipe.desktop_icons, recipe_index, coords)
            {
                eprintln!("RicePlate: not saving display-specific icon position: {error}");
                return;
            }
        } else {
            // Compositors that hide output names still support legacy global
            // positions; never fabricate a supposedly stable monitor ID.
            let icon = &mut self.recipe.desktop_icons[recipe_index];
            (icon.x, icon.y) = desired;
        }
        self.reflow_icons();
        self.icon_position_dirty = true;
    }

    fn finish_cross_output_drag(&mut self, drag: &IconDrag, pointer: (f64, f64)) -> bool {
        let Some(source_layer) = self.icon_layers.get(drag.index) else {
            return false;
        };
        let Some(current) = source_layer.placed else {
            return false;
        };
        let Some(source_output) = source_layer
            .bound_output
            .as_ref()
            .or(source_layer.output.as_ref())
            .or(self.primary_output.as_ref())
        else {
            return false;
        };
        let Some(source_origin) = self
            .outputs
            .info(source_output)
            .and_then(|info| info.logical_position)
        else {
            return false;
        };
        let Some(source_name) = self.icon_output_name(drag.index) else {
            return false;
        };
        let recipe_index = source_layer.recipe_index;
        // Only currently configured, named shell outputs are valid targets.
        // Without xdg-output logical geometry retain the single-display drag.
        let target = self
            .icon_layers
            .iter()
            .enumerate()
            .find_map(|(index, layer)| {
                if index == drag.index || layer.recipe_index != recipe_index || !layer.configured {
                    return None;
                }
                let output = layer
                    .bound_output
                    .as_ref()
                    .or(layer.output.as_ref())
                    .or(self.primary_output.as_ref())?;
                let info = self.outputs.info(output)?;
                let name = info.name.as_ref()?;
                if name == &source_name {
                    return None;
                }
                let coords = desktop_layout::cross_output_drop(
                    source_origin,
                    current,
                    pointer,
                    drag.anchor,
                    info.logical_position?,
                    self.logical_output_size(output)?,
                )?;
                Some((index, name.clone(), coords))
            });
        let Some((target_index, name, desired)) = target else {
            return false;
        };
        // Discard transient moves against the source output. A cross-monitor
        // drop should not rewrite its previous layout or mirrored fallback.
        let mut next = drag.original_positions.clone();
        // The target display keeps the cells its icons already show.
        self.luna_materialize_layout(&mut next, &name);
        let transferred = match next.transfer(
            &self.recipe.desktop_icons,
            recipe_index,
            &name,
            icon_positions::Coordinates {
                x: desired.0,
                y: desired.1,
            },
        ) {
            Ok(()) => {
                self.icon_outputs = next;
                true
            }
            Err(error) => {
                eprintln!("RicePlate: cross-output icon drop refused: {error}");
                self.icon_outputs = drag.original_positions.clone();
                false
            }
        };
        self.focused_icon = None;
        self.keyboard_icon_surface = None;
        self.reflow_icons();
        if transferred && self.icon_layers[target_index].placed.is_none() {
            // A reserved window region or very small display can have no free
            // icon cell. Never save an assignment that hides the shortcut.
            self.icon_outputs = drag.original_positions.clone();
            self.reflow_icons();
            eprintln!("RicePlate: target display has no usable icon position");
        }
        self.icon_position_dirty = true;
        self.save_icon_positions();
        true
    }

    fn assign_icon_to_next_output(&mut self, layer_index: usize) {
        let Some(current) = self.icon_output_name(layer_index) else {
            return;
        };
        let recipe_index = self.icon_layers[layer_index].recipe_index;
        // Only offer outputs for which this process actually owns an icon
        // surface. The compositor may advertise more outputs than the bounded
        // secondary layer-shell allocation supports.
        let mut names: Vec<_> = self
            .icon_layers
            .iter()
            .filter(|layer| layer.recipe_index == recipe_index)
            .filter_map(|layer| {
                let output = layer
                    .bound_output
                    .as_ref()
                    .or(self.primary_output.as_ref())
                    .or(layer.output.as_ref())?;
                self.logical_output_size(output)?;
                self.outputs.info(output)?.name
            })
            .collect();
        names.sort();
        names.dedup();
        if names.len() < 2 {
            return;
        }
        let next = names
            .iter()
            .position(|name| name == &current)
            .map_or(0, |index| (index + 1) % names.len());
        if let Err(error) =
            self.icon_outputs
                .assign(&self.recipe.desktop_icons, recipe_index, Some(&names[next]))
        {
            eprintln!("RicePlate: cannot assign desktop icon to output: {error}");
            return;
        }
        // The old focused surface becomes invisible. Compositors own actual
        // keyboard focus; do not fake a keyboard enter on the new output.
        self.focused_icon = None;
        self.keyboard_icon_surface = None;
        self.reflow_icons();
        self.icon_position_dirty = true;
        self.save_icon_positions();
    }

    fn reset_icon_position(&mut self, layer_index: usize) {
        let Some(layer) = self.icon_layers.get(layer_index) else {
            return;
        };
        let recipe_index = layer.recipe_index;
        let Some(name) = self.icon_output_name(layer_index) else {
            return;
        };
        // The named layout is the only mutable target. Keep the recipe,
        // shortcuts on other displays, and cross-display ownership intact.
        match self
            .icon_outputs
            .reset_position(&name, &self.recipe.desktop_icons, recipe_index)
        {
            Ok(true) => {
                self.reflow_icons();
                self.icon_position_dirty = true;
                self.save_icon_positions();
            }
            Ok(false) => {}
            Err(error) => eprintln!("RicePlate: cannot reset icon position: {error}"),
        }
    }

    fn mirror_icon_on_all_outputs(&mut self, layer_index: usize) {
        let recipe_index = self.icon_layers[layer_index].recipe_index;
        if let Err(error) = self
            .icon_outputs
            .assign(&self.recipe.desktop_icons, recipe_index, None)
        {
            eprintln!("RicePlate: cannot restore mirrored desktop icon: {error}");
            return;
        }
        self.reflow_icons();
        self.icon_position_dirty = true;
        self.save_icon_positions();
    }

    fn reflow_icons(&mut self) {
        // A context menu is anchored to its original output coordinates.
        // Compositors also emit harmless output updates with no actual icon
        // movement. Do not tear down a compositor-confirmed shortcut keyboard
        // lease on such a no-op: this caused intermittent lost Type-to-Select.
        self.close_desktop_context();
        let shortcut_before = self
            .desktop_keyboard_focus_layer
            .as_ref()
            .and_then(|focus| {
                let DesktopFocusTarget::Shortcut(surface) = &focus.target else {
                    return None;
                };
                let placement = self
                    .icon_layers
                    .iter()
                    .find(|icon| icon.surface.wl_surface() == surface)
                    .and_then(|icon| {
                        let output = icon
                            .bound_output
                            .as_ref()
                            .or(icon.output.as_ref())
                            .or(self.primary_output.as_ref())?;
                        icon.placed.map(|position| (output.clone(), position))
                    });
                Some((surface.clone(), placement))
            });
        // Output reflow and icon dragging invalidate pending pointer timing.
        self.desktop_selection.cancel();
        // An advertised output without a shell surface must not swallow
        // shortcuts assigned to it: recover those on the primary instead.
        let connected: Vec<String> = self
            .icon_layers
            .iter()
            .filter_map(|layer| {
                let output = layer
                    .bound_output
                    .as_ref()
                    .or(self.primary_output.as_ref())
                    .or(layer.output.as_ref())?;
                self.logical_output_size(output)?;
                self.outputs.info(output)?.name
            })
            .collect();
        for index in 0..self.icon_layers.len() {
            let layer = &self.icon_layers[index];
            let output = layer
                .bound_output
                .as_ref()
                .or(self.primary_output.as_ref())
                .or(layer.output.as_ref());
            let Some((width, height)) = output.and_then(|o| self.logical_output_size(o)) else {
                continue;
            };
            let name = self.icon_output_name(index);
            // XP Luna: the desktop IS a mapping icon -> grid cell. The
            // placement of every icon derives from that mapping only (never
            // from recipe pixels, a displaced hover or a free position); a
            // held icon floats without taking a cell. Saved positions that
            // are not free cells are normalized and written back, so what
            // is saved is exactly what is drawn.
            let luna = if self.recipe.id == "xp-luna-columns" {
                self.luna_requests(index, true)
            } else {
                None
            };
            let placement = if let Some((requests, saved, size)) = luna {
                let arranged = desktop_pointer::arrange(
                    &requests,
                    desktop_pointer::Grid::luna(self.recipe.top, self.recipe.height),
                    size,
                    self.recipe.top,
                    self.recipe.height,
                );
                if let (true, Some(name)) = (saved, name.as_deref()) {
                    for (slot, cell) in arranged.iter().enumerate() {
                        let Some(cell) = *cell else { continue };
                        let held = matches!(requests[slot], desktop_pointer::Request::Floating(_));
                        let stored = self
                            .icon_outputs
                            .for_output(name, requests.len())
                            .and_then(|positions| positions.get(slot))
                            .map(|c| (c.x, c.y));
                        if !held && stored != Some(cell) {
                            let coords = icon_positions::Coordinates {
                                x: cell.0,
                                y: cell.1,
                            };
                            if self
                                .icon_outputs
                                .set(name, &self.recipe.desktop_icons, slot, coords)
                                .is_ok()
                            {
                                self.icon_position_dirty = true;
                            }
                        }
                    }
                }
                arranged[self.icon_layers[index].recipe_index]
            } else {
                let mut local_icons = self.recipe.desktop_icons.clone();
                if let Some(positions) = name
                    .as_deref()
                    .and_then(|name| self.icon_outputs.for_output(name, local_icons.len()))
                {
                    for (icon, position) in local_icons.iter_mut().zip(positions) {
                        (icon.x, icon.y) = (position.x, position.y);
                    }
                }
                let visible: Vec<_> = (0..local_icons.len())
                    .map(|icon| {
                        self.icon_outputs.visible_on(
                            icon,
                            name.as_deref(),
                            self.icon_layers[index].bound_output.is_none(),
                            &connected,
                        )
                    })
                    .collect();
                let recipe_index = self.icon_layers[index].recipe_index;
                if let Some(composition) = &self.recipe.composition {
                    desktop_layout::compose_visible(
                        &local_icons,
                        &visible,
                        composition,
                        width,
                        height,
                        self.recipe.top,
                        self.recipe.height,
                        self.recipe
                            .compact
                            .as_ref()
                            .map_or(720, |(threshold, _)| *threshold),
                    )
                    .0[recipe_index]
                } else {
                    desktop_layout::place_visible(
                        &local_icons,
                        &visible,
                        width,
                        height,
                        self.recipe.top,
                        self.recipe.height,
                    )[recipe_index]
                }
            };
            let restored = {
                let layer = &mut self.icon_layers[index];
                if layer.placed == placement {
                    continue;
                }
                let restored = layer.placed.is_none() && placement.is_some();
                layer.placed = placement;
                if let Some((x, y)) = placement {
                    layer.surface.set_margin(y as i32, 0, 0, x as i32);
                } else {
                    // Keep the layer-shell role mapped: a null-buffer commit
                    // would permanently destroy it under the protocol. Park
                    // the icon beyond the output until room is available.
                    layer.surface.set_margin(
                        height as i32 + recipe::ICON_HEIGHT as i32,
                        0,
                        0,
                        width as i32 + recipe::ICON_WIDTH as i32,
                    );
                }
                layer.surface.commit();
                restored && layer.configured
            };
            if restored {
                self.redraw_icon(index);
            }
        }
        if let Some((surface, before)) = shortcut_before {
            let after = self
                .icon_layers
                .iter()
                .find(|icon| icon.surface.wl_surface() == &surface)
                .and_then(|icon| {
                    let output = icon
                        .bound_output
                        .as_ref()
                        .or(icon.output.as_ref())
                        .or(self.primary_output.as_ref())?;
                    icon.placed.map(|position| (output.clone(), position))
                });
            if !shortcut_focus::preserves_focus_on_reflow(before, after) {
                self.close_desktop_keyboard_focus();
            }
        }
        // No stale selection is retained after output loss or a compact
        // layout hides its icon. This also invalidates a pending double click.
        let visible: Vec<bool> = self
            .icon_layers
            .iter()
            .map(|layer| layer.placed.is_some())
            .collect();
        for changed in self.desktop_selection.retain_visible(&visible) {
            self.redraw_icon(changed);
        }
        for index in 0..self.widget_layers.len() {
            let layer = &self.widget_layers[index];
            let output = layer
                .bound_output
                .as_ref()
                .or(self.primary_output.as_ref())
                .or(layer.output.as_ref());
            let Some((width, height)) = output.and_then(|o| self.logical_output_size(o)) else {
                continue;
            };
            let Some(composition) = self.recipe.composition.as_ref() else {
                break;
            };
            let name = output
                .and_then(|o| self.outputs.info(o))
                .and_then(|info| info.name);
            let mut local_icons = self.recipe.desktop_icons.clone();
            if let Some(positions) = name
                .as_deref()
                .and_then(|name| self.icon_outputs.for_output(name, local_icons.len()))
            {
                for (icon, position) in local_icons.iter_mut().zip(positions) {
                    (icon.x, icon.y) = (position.x, position.y);
                }
            }
            let visible: Vec<_> = (0..local_icons.len())
                .map(|icon| {
                    self.icon_outputs.visible_on(
                        icon,
                        name.as_deref(),
                        layer.bound_output.is_none(),
                        &connected,
                    )
                })
                .collect();
            let placement = desktop_layout::compose_visible(
                &local_icons,
                &visible,
                composition,
                width,
                height,
                self.recipe.top,
                self.recipe.height,
                self.recipe
                    .compact
                    .as_ref()
                    .map_or(720, |(threshold, _)| *threshold),
            )
            .1[layer.recipe_index];
            let restored = {
                let layer = &mut self.widget_layers[index];
                if layer.placed == placement {
                    continue;
                }
                let restored = layer.placed.is_none() && placement.is_some();
                layer.placed = placement;
                if let Some((x, y)) = placement {
                    layer.surface.set_margin(y as i32, 0, 0, x as i32);
                } else {
                    layer.surface.set_margin(
                        height as i32 + recipe::DESKTOP_WIDGET_HEIGHT as i32,
                        0,
                        0,
                        width as i32 + recipe::DESKTOP_WIDGET_WIDTH as i32,
                    );
                }
                layer.surface.commit();
                restored && layer.configured
            };
            if restored {
                self.redraw_widget(index);
            }
        }
        if self
            .focused_widget
            .is_some_and(|index| self.widget_action(index).is_none())
        {
            self.focused_widget = None;
            self.keyboard_widget_surface = None;
            self.pressed_widget = None;
            self.hovered_widget = None;
        }
        self.reflow_file_layers();
        self.trace_desktop_layout();
    }

    /// What is drawn, by recipe slot (primary output), for the smoke.
    fn trace_desktop_layout(&self) {
        if self.recipe.id == "xp-luna-columns"
            && std::env::var("RICEBOWL_DE_TRACE_DESKTOP").as_deref() == Ok("1")
        {
            let icons: Vec<_> = self
                .icon_layers
                .iter()
                .filter(|layer| layer.bound_output.is_none())
                .map(|layer| (layer.recipe_index, layer.placed))
                .collect();
            let files: Vec<_> = self.file_layers.iter().map(|layer| layer.placed).collect();
            trace_desktop(format_args!("layout icons={icons:?} files={files:?}"));
        }
    }

    fn grouped_tasks(&self) -> Vec<TaskGroup> {
        task_groups::group_windows(
            self.tasks
                .iter()
                .enumerate()
                .map(|(index, task)| WindowInfo {
                    index,
                    app_id: &task.app_id,
                    title: &task.title,
                    active: task.active,
                    minimized: task.minimized,
                    ready: task.ready,
                }),
        )
    }

    /// The SNI connection is registered with calloop's fd source, never a
    /// polling timer. Fatal bus errors remove the source and leave the shell
    /// usable with a visually empty tray.
    fn refresh_tray(&mut self, qh: &QueueHandle<Self>) -> bool {
        let remote_bus_name = (self.tray_menu_state.visible
            && !self.tray_menu_state.bus_name.is_empty())
        .then(|| self.tray_menu_state.bus_name.clone());
        let mut provider_replaced = false;
        let mut menu_refreshed = false;
        let mut action_failed = false;
        let processed = {
            let Some(host) = self.tray_host.as_mut() else {
                return false;
            };
            host.process_events(
                |name, _, event| {
                    if tray::revokes_remote_menu(remote_bus_name.as_deref(), &name, event) {
                        provider_replaced = true;
                    }
                    if matches!(event, status_notifier::Event::UpdatedMenu) {
                        menu_refreshed = true;
                    }
                },
                |error| {
                    eprintln!("RicePlate: SNI item error: {error}");
                    // Only a provider failing an action the user just asked for
                    // (Activate/ContextMenu or a menu click) is user-visible;
                    // background property or layout errors stay in the log.
                    if matches!(
                        error.operation,
                        status_notifier::Operation::ItemMethod
                            | status_notifier::Operation::MenuEvent
                    ) {
                        action_failed = true;
                    }
                },
                Some(Duration::ZERO),
            )
        };
        if action_failed {
            self.show_failure(osd::Failure::TrayProvider);
        }
        let Some(host) = self.tray_host.as_mut() else {
            return false;
        };
        if let Err(error) = processed {
            eprintln!("RicePlate: SNI host disconnected: {error}");
            self.tray_host = None;
            self.tray_state = tray::State::default();
            self.set_tray_popup_visible(false, qh);
            self.request_redraw(qh);
            return false;
        }
        let updated = tray::State::from_items_filtered(host.get_all_items(), self.hide_nm_applet);
        if menu_refreshed
            && std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1")
            && updated.entries.iter().any(|entry| {
                host.get_item(&entry.bus_name).is_some_and(|item| {
                    let mut check = tray::MenuPopup::default();
                    check.open(&entry.bus_name, &entry.title, &item.menu)
                })
            })
        {
            // A registered item is not necessarily menu-ready: the SNI
            // library first emits Added, then fetches DBusMenu separately.
            // Test-only readiness marks actual validated menu hydration.
            eprintln!("RicePlate: SNI DBusMenu snapshot ready");
        }
        if provider_replaced {
            // Never send close/hover/click to the new owner of the same bus
            // name. The replacement must be opened through new user input.
            // Invalidate before any remaining provider replies are inspected.
            self.tray_menu_state.close();
        }
        if self.tray_menu_state.visible && !self.tray_menu_state.is_local() {
            let bus_name = self.tray_menu_state.bus_name.clone();
            let stale = if let Some(item) = host.get_item(&bus_name) {
                let removed = self.tray_menu_state.sync(&item.menu);
                if !removed.contains(&self.tray_menu_state.root_id) {
                    for id in &removed {
                        if let Err(error) = host.menu_closed(&bus_name, *id) {
                            eprintln!("RicePlate: SNI menu close failed: {error}");
                        }
                    }
                }
                removed.contains(&self.tray_menu_state.root_id)
            } else {
                true
            };
            if stale {
                self.set_tray_popup_visible(false, qh);
            } else {
                self.redraw_tray_popup();
            }
        }
        if provider_replaced {
            self.set_tray_popup_visible(false, qh);
            self.request_redraw(qh);
        }
        if self.tray_state != updated {
            if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
                // CI diagnostics contain counts only, never remote item text.
                eprintln!(
                    "RicePlate: SNI inventory changed items={} visible={}",
                    updated.entries.len(),
                    updated.visible_count()
                );
            }
            self.tray_state = updated;
            if self.tray_popup_state.visible {
                if self.tray_state.overflow_count() == 0 {
                    self.set_tray_popup_visible(false, qh);
                } else {
                    self.tray_popup_state
                        .select(0, self.tray_state.entries.len());
                    self.redraw_tray_popup();
                }
            }
            self.request_redraw(qh);
        }
        true
    }

    fn tray_screen_position(
        &self,
        surface: &wl_surface::WlSurface,
        position: (f64, f64),
    ) -> (i32, i32) {
        let popup = self
            .tray_popup_layer
            .as_ref()
            .is_some_and(|layer| layer.surface.wl_surface() == surface)
            || self
                .tray_popup_mirrors
                .iter()
                .any(|layer| layer.surface.wl_surface() == surface);
        let output = self
            .mirrors
            .iter()
            .find(|panel| panel.surface.wl_surface() == surface)
            .map(|panel| &panel.output)
            .or_else(|| {
                self.tray_popup_mirrors
                    .iter()
                    .find(|layer| layer.surface.wl_surface() == surface)
                    .and_then(|layer| layer.output.as_ref())
            })
            .or(self.primary_output.as_ref());
        let Some(output) = output else {
            return (0, 0);
        };
        let Some(info) = self.outputs.info(output) else {
            return (0, 0);
        };
        let Some((output_width, output_height)) = self.logical_output_size(output) else {
            return (0, 0);
        };
        tray::screen_coords(
            info.logical_position.unwrap_or((0, 0)),
            (output_width, output_height),
            self.recipe.height,
            self.recipe.top,
            popup,
            position,
        )
    }

    fn tray_popup_open(&self) -> bool {
        self.tray_popup_state.visible || self.tray_menu_state.visible
    }

    /// Title and rows of a native Luna status menu: the layout indicator's own
    /// rows (P1-5) or the shared status rows of the other icons.
    fn luna_menu_content(
        &self,
        widget: Widget,
        card: Option<&luna_popups::CardState>,
    ) -> Option<(&'static str, Vec<tray::MenuRow>)> {
        if widget == Widget::Keyboard {
            let state = self.layout_state.as_ref()?;
            return Some((
                ui_language::t("Keyboard layout"),
                luna_keyboard::rows(state, ui_language::t("Keyboard Settings...").into()),
            ));
        }
        luna_status_rows(widget, &self.system_status, &self.power, card, |action| {
            self.control_feedback(action)
        })
    }

    /// Open a real native Wayland surface for XP's own status icons. The SNI
    /// host is deliberately not involved: local menu rows never emit D-Bus.
    fn open_luna_status_menu(
        &mut self,
        widget: Widget,
        source: &wl_surface::WlSurface,
        qh: &QueueHandle<Self>,
    ) {
        if self.recipe.id != "xp-luna-columns" {
            return;
        }
        // The Bluetooth icon exists only with a real adapter.
        if widget == Widget::Bluetooth
            && self.system_status.bluetooth == system_status::BluetoothRadio::Unavailable
        {
            return;
        }
        let Some(target) = self.tray_popup_target(source) else {
            return;
        };
        let mut card = match widget {
            Widget::Audio => Some(luna_popups::CardState::new(luna_popups::Kind::Volume)),
            Widget::Network => Some(luna_popups::CardState::new(luna_popups::Kind::Network)),
            Widget::Battery => Some(luna_popups::CardState::new(luna_popups::Kind::Power)),
            Widget::Bluetooth => Some(luna_popups::CardState::new(luna_popups::Kind::Bluetooth)),
            _ => None,
        };
        if let Some(card) = card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Volume)
        {
            card.brightness = brightness::read_level();
        }
        if let Some(card) = card.as_mut().filter(|c| c.kind == luna_popups::Kind::Power) {
            card.power = power::Detail::current();
        }
        let Some((title, rows)) = self.luna_menu_content(widget, card.as_ref()) else {
            return;
        };
        let mut popup = tray::MenuPopup::default();
        if !popup.open_local(title, rows) {
            return;
        }
        self.set_tray_popup_visible(false, qh);
        self.tray_menu_state = popup;
        self.luna_status_widget = Some(widget);
        let scan = card
            .as_ref()
            .is_some_and(|c| c.kind == luna_popups::Kind::Network);
        if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
            eprintln!(
                "RicePlate: Luna status card {:?}",
                card.as_ref().map(|c| c.kind)
            );
        }
        self.luna_card = card;
        self.show_tray_surface_at(target, qh);
        if scan {
            self.start_wifi_scan();
        }
        self.start_card_reads();
    }

    /// Output devices / Bluetooth are read when their card opens (no polling).
    fn start_card_reads(&mut self) {
        let Some(kind) = self.luna_card_kind() else {
            return;
        };
        let sender = self.status_sender.clone();
        let Some(card) = self.luna_card.as_mut() else {
            return;
        };
        match (kind, sender) {
            (luna_popups::Kind::Volume, Some(sender)) => {
                std::thread::spawn(move || {
                    let _ = sender.send(StatusEvent::Sinks(system_status::read_sinks()));
                });
            }
            (luna_popups::Kind::Volume, None) => {
                card.sinks = system_status::SinkList::Unavailable(
                    ui_language::t("Audio status service not running").into(),
                );
            }
            (luna_popups::Kind::Bluetooth, Some(sender)) => {
                std::thread::spawn(move || {
                    let _ = sender.send(StatusEvent::Bluetooth {
                        state: bluetooth::read(),
                        error: None,
                    });
                });
            }
            (luna_popups::Kind::Bluetooth, None) => {
                card.bluetooth = bluetooth::State::Unavailable(
                    ui_language::t("Status service not running").into(),
                );
            }
            _ => {}
        }
    }

    fn apply_sinks(&mut self, list: system_status::SinkList, changed: Option<Result<(), String>>) {
        if let Some(card) = self
            .luna_card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Volume)
        {
            card.sinks = list;
            card.sink_pending = None;
            card.sink_error = changed.and_then(Result::err);
        }
        // A new default sink has its own volume: re-read it.
        if let Some(sender) = self.status_sender.clone() {
            std::thread::spawn(move || {
                let _ = sender.send(StatusEvent::ObservedAudio(SystemStatus::read(
                    false, true, false,
                )));
            });
        }
        self.refresh_luna_status_menu();
    }

    fn choose_sink(&mut self, id: i32) {
        let Some(card) = self.luna_card.as_mut() else {
            return;
        };
        let Some(sink) = luna_popups::sink_for_row(card, id) else {
            return;
        };
        let system_status::SinkList::Ready(backend, _) = card.sinks.clone() else {
            return;
        };
        if sink.default || card.sink_pending.is_some() {
            return;
        }
        let Some(sender) = self.status_sender.clone() else {
            card.sink_error = Some(ui_language::t("Audio status service not running").into());
            return;
        };
        card.sink_pending = Some(sink.target.clone());
        card.sink_error = None;
        std::thread::spawn(move || {
            let result = system_status::set_default_sink(backend, &sink);
            let _ = sender.send(StatusEvent::SinkChanged {
                result,
                list: system_status::read_sinks(),
            });
        });
        self.refresh_luna_status_menu();
    }

    /// A backlight change (uevent, key, our own slider): OSD, card, state.
    fn apply_backlight(&mut self, level: u16) {
        self.backlight_level = Some(level);
        let own_write = self.brightness_writer.as_ref().is_some_and(|w| !w.idle());
        if !own_write {
            self.osd_state.show_brightness(level, Instant::now());
            self.redraw_osd();
        }
        if let Some(card) = self
            .luna_card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Volume)
        {
            if !own_write && !card.dragging_brightness {
                card.brightness = Some(level);
                card.brightness_override = None;
            }
        }
        self.refresh_luna_status_menu();
    }

    fn set_brightness_from_card(&mut self, level: u16) {
        let Some(sender) = self.status_sender.clone() else {
            return;
        };
        if self.brightness_writer.is_none() {
            self.brightness_writer = Some(luna_popups::VolumeWriter::start_with(
                |percent| brightness::set_percent(percent).is_ok(),
                move |ok| {
                    let _ = sender.send(StatusEvent::BacklightWritten(ok));
                },
            ));
        }
        if let Some(card) = self.luna_card.as_mut() {
            card.brightness_override = Some(level);
            card.brightness_error = false;
        }
        if let Some(writer) = self.brightness_writer.as_ref() {
            writer.set(level);
        }
        self.refresh_luna_status_menu();
    }

    /// The last slider write was applied (or refused): show the real level.
    fn backlight_written(&mut self, ok: bool) {
        let idle = self.brightness_writer.as_ref().is_none_or(|w| w.idle());
        let level = brightness::read_level();
        if let Some(level) = level {
            self.backlight_level = Some(level);
        }
        if let Some(card) = self
            .luna_card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Volume)
        {
            card.brightness_error = !ok;
            if idle && !card.dragging_brightness {
                card.brightness_override = None;
                card.brightness = level;
            }
        }
        self.refresh_luna_status_menu();
    }

    fn apply_bluetooth(&mut self, state: bluetooth::State, error: Option<String>) {
        self.system_status.bluetooth = match &state {
            bluetooth::State::Ready(a) if a.powered => system_status::BluetoothRadio::Enabled,
            bluetooth::State::Ready(_) => system_status::BluetoothRadio::Disabled,
            _ => system_status::BluetoothRadio::Unavailable,
        };
        self.bluetooth_state = state.clone();
        if let Some(card) = self
            .luna_card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Bluetooth)
        {
            card.bluetooth = state;
            card.bt_busy = false;
            card.bt_error = error;
        }
        self.redraw_widgets();
        self.refresh_luna_status_menu();
    }

    fn toggle_bluetooth_from_card(&mut self) {
        let Some(sender) = self.status_sender.clone() else {
            return;
        };
        let Some(card) = self.luna_card.as_mut() else {
            return;
        };
        if card.bt_busy || !card.bluetooth.present() {
            return;
        }
        card.bt_busy = true;
        card.bt_error = None;
        std::thread::spawn(move || {
            let (state, error) = bluetooth::toggle();
            let _ = sender.send(StatusEvent::Bluetooth { state, error });
        });
        self.refresh_luna_status_menu();
    }

    /// Fn keys with visible feedback: the work runs on a worker, the notice
    /// is built from the read-back outcome.
    fn run_key(&mut self, key: media_keys::Key) {
        let Some(sender) = self.status_sender.clone() else {
            self.show_failure(osd::Failure::Command);
            return;
        };
        std::thread::spawn(move || {
            let _ = sender.send(StatusEvent::Key(media_keys::run(key)));
        });
    }

    fn apply_key(&mut self, outcome: media_keys::Outcome) {
        if let media_keys::Outcome::Bluetooth { state, error } = &outcome {
            self.apply_bluetooth(state.clone(), error.clone());
        }
        let notice = media_keys::notice(&outcome, self.osd_state.language());
        if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
            eprintln!("RicePlate: key notice {}", notice.accessible_label());
        }
        self.osd_state.show_notice(notice, Instant::now());
        self.redraw_osd();
    }

    fn luna_card_kind(&self) -> Option<luna_popups::Kind> {
        self.luna_card
            .as_ref()
            .filter(|_| self.tray_menu_state.is_local())
            .map(|card| card.kind)
    }

    fn start_wifi_scan(&mut self) {
        let Some(sender) = self.status_sender.clone() else {
            if let Some(card) = self.luna_card.as_mut() {
                card.wifi = luna_popups::WifiList::Unavailable(
                    ui_language::t("Network status service is not running").into(),
                );
            }
            return;
        };
        if let Some(card) = self.luna_card.as_mut() {
            card.wifi = luna_popups::WifiList::Loading;
        }
        std::thread::spawn(move || {
            let _ = sender.send(StatusEvent::Wifi(luna_popups::scan_wifi()));
        });
    }

    /// NetworkManager list arrived (or a connect/disconnect finished).
    fn apply_wifi_list(
        &mut self,
        list: luna_popups::WifiList,
        change: Option<(bool, Result<(), String>)>,
    ) {
        let Some(card) = self
            .luna_card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Network)
        else {
            return;
        };
        card.wifi = list;
        match change {
            Some((_, Ok(()))) => card.busy = luna_popups::Busy::Idle,
            Some((_, Err(reason))) => card.busy = luna_popups::Busy::Failed(reason),
            None => {}
        }
        self.refresh_luna_status_menu();
    }

    /// Show the Luna network-key field for `ssid` (worker found no saved profile).
    fn open_wifi_password_prompt(&mut self, ssid: String) {
        let Some(card) = self
            .luna_card
            .as_mut()
            .filter(|c| c.kind == luna_popups::Kind::Network)
        else {
            return;
        };
        card.busy = luna_popups::Busy::Idle;
        card.prompt = Some(luna_popups::PasswordPrompt::new(&ssid));
        self.refresh_luna_status_menu();
    }

    /// Keyboard input for the open network-key field. The secret goes only
    /// into the prompt, then to nmcli's stdin; it is never logged or traced.
    fn handle_wifi_prompt_key(&mut self, key: luna_popups::PromptKey) -> bool {
        use luna_popups::PromptEffect;
        let Some(prompt) = self
            .luna_card
            .as_mut()
            .and_then(|card| card.prompt.as_mut())
        else {
            return false;
        };
        let effect = prompt.key(key);
        match effect {
            PromptEffect::None => {}
            PromptEffect::Edited => self.redraw_tray_popup(),
            PromptEffect::Cancel => {
                if let Some(card) = self.luna_card.as_mut() {
                    card.prompt = None;
                }
                self.refresh_luna_status_menu();
            }
            PromptEffect::Submit => {
                let Some(card) = self.luna_card.as_mut() else {
                    return true;
                };
                let Some(mut prompt) = card.prompt.take() else {
                    return true;
                };
                let ssid = prompt.ssid.clone();
                let mut secret = prompt.take_secret();
                let Some(sender) = self.status_sender.clone() else {
                    return true;
                };
                card.busy = luna_popups::Busy::Working {
                    ssid: ssid.clone(),
                    connecting: true,
                };
                self.refresh_luna_status_menu();
                std::thread::spawn(move || {
                    let result = luna_popups::connect_secured(&ssid, &secret);
                    secret.clear();
                    let list = luna_popups::scan_wifi();
                    let _ = sender.send(StatusEvent::WifiChanged {
                        connecting: true,
                        result,
                        list,
                    });
                });
            }
        }
        true
    }

    fn rescan_wifi_after_radio_change(&mut self) {
        if self
            .luna_card
            .as_ref()
            .is_some_and(|c| c.kind == luna_popups::Kind::Network)
            && self.system_status.wifi == system_status::WifiRadio::Enabled
        {
            self.start_wifi_scan();
        }
    }

    fn activate_wifi_row(&mut self, id: i32) {
        let Some(card) = self.luna_card.as_mut() else {
            return;
        };
        let luna_popups::WifiList::Ready(list) = &card.wifi else {
            return;
        };
        let Some(net) = usize::try_from(id - luna_popups::ID_WIFI_BASE)
            .ok()
            .and_then(|index| list.get(index))
            .cloned()
        else {
            return;
        };
        let Some(sender) = self.status_sender.clone() else {
            return;
        };
        let connecting = !net.active;
        card.prompt = None;
        card.busy = luna_popups::Busy::Working {
            ssid: net.ssid.clone(),
            connecting,
        };
        self.refresh_luna_status_menu();
        std::thread::spawn(move || {
            if connecting
                && luna_popups::connect_plan(&net, luna_popups::saved_profile_exists(&net.ssid))
                    == luna_popups::ConnectPlan::AskPassword
            {
                let _ = sender.send(StatusEvent::WifiNeedsPassword(net.ssid));
                return;
            }
            let result = if connecting {
                match luna_popups::connect_saved(&net.ssid, net.secured) {
                    luna_popups::ConnectOutcome::Connected => Ok(()),
                    luna_popups::ConnectOutcome::NeedsPassword => {
                        let _ = sender.send(StatusEvent::WifiNeedsPassword(net.ssid));
                        return;
                    }
                    luna_popups::ConnectOutcome::Failed(msg) => Err(msg),
                }
            } else {
                luna_popups::change_connection(&net.ssid, false)
            };
            let list = luna_popups::scan_wifi();
            let _ = sender.send(StatusEvent::WifiChanged {
                connecting,
                result,
                list,
            });
        });
    }

    /// Write the slider level through WirePlumber. The slider shows the
    /// requested level only until the real readback arrives.
    fn set_volume_from_card(&mut self, level: u16) {
        if self.writer_sender_missing() {
            return;
        }
        if self.volume_writer.is_none() {
            let Some(sender) = self.status_sender.clone() else {
                return;
            };
            let requested = self.volume_requested.clone();
            self.volume_writer = Some(luna_popups::VolumeWriter::start(move |ok| {
                let observed = SystemStatus::read(false, true, false);
                // Exit status 0 is not enough: the read-back must hold what was asked for.
                let held = observed.volume_level().is_some_and(|level| {
                    let wanted = requested.load(std::sync::atomic::Ordering::SeqCst);
                    level.abs_diff(wanted) <= 1
                });
                let ok = ok && held;
                if ok {
                    let _ = sender.send(StatusEvent::VolumeHeld(observed));
                } else {
                    // A refused wpctl write must be visible: the volume OSD says "Change
                    // failed" and the card falls back to the real (unchanged) level.
                    let _ = sender.send(StatusEvent::Control {
                        action: ControlAction::AudioUp,
                        success: false,
                        state: observed,
                    });
                    let _ = sender.send(StatusEvent::ObservedAudio(SystemStatus::read(
                        false, true, false,
                    )));
                }
            }));
        }
        if let Some(card) = self.luna_card.as_mut() {
            card.volume_override = Some(level);
        }
        self.volume_requested
            .store(level, std::sync::atomic::Ordering::SeqCst);
        if let Some(writer) = self.volume_writer.as_ref() {
            writer.set(level);
        }
        self.refresh_luna_status_menu();
    }

    fn writer_sender_missing(&self) -> bool {
        self.status_sender.is_none()
    }

    /// Once the last write has been read back, show the real value again.
    fn settle_volume_override(&mut self) {
        let idle = self.volume_writer.as_ref().is_none_or(|w| w.idle());
        if let Some(card) = self.luna_card.as_mut() {
            if idle && !card.dragging {
                card.volume_override = None;
            }
        }
    }

    fn handle_luna_card_pointer(
        &mut self,
        kind: luna_popups::Kind,
        event_kind: &PointerEventKind,
        position: (f64, f64),
        qh: &QueueHandle<Self>,
    ) {
        use luna_popups::Hit;
        let rows = self.tray_menu_state.rows().len();
        let first = self.tray_menu_state.first;
        let hit = luna_popups::hit(kind, rows, first, position.0, position.1);
        match event_kind {
            PointerEventKind::Press { button, .. } if tray::menu_activation_button(*button) => {
                match hit {
                    Hit::Outside | Hit::Close => self.set_tray_popup_visible(false, qh),
                    Hit::Inside => {}
                    Hit::Slider(level) => {
                        let enabled = self
                            .tray_menu_state
                            .rows()
                            .first()
                            .is_some_and(|row| row.id == luna_popups::ID_SLIDER && row.enabled);
                        if enabled {
                            self.tray_menu_state.selected = 0;
                            if let Some(card) = self.luna_card.as_mut() {
                                card.dragging = true;
                            }
                            self.set_volume_from_card(level);
                        }
                    }
                    Hit::Brightness(level) => {
                        let enabled = self
                            .tray_menu_state
                            .rows()
                            .get(1)
                            .is_some_and(|row| row.id == luna_popups::ID_BRIGHT && row.enabled);
                        if enabled {
                            self.tray_menu_state.selected = 1;
                            if let Some(card) = self.luna_card.as_mut() {
                                card.dragging_brightness = true;
                            }
                            self.set_brightness_from_card(level);
                        }
                    }
                    Hit::Row(index) => {
                        if self
                            .tray_menu_state
                            .rows()
                            .get(index)
                            .is_some_and(|row| row.selectable())
                        {
                            self.tray_menu_state.selected = index;
                            self.choose_tray_menu_row(index, qh);
                        }
                    }
                }
            }
            PointerEventKind::Motion { .. } => {
                let dragging = self.luna_card.as_ref().is_some_and(|c| c.dragging);
                let dragging_brightness = self
                    .luna_card
                    .as_ref()
                    .is_some_and(|c| c.dragging_brightness);
                if dragging_brightness {
                    self.set_brightness_from_card(luna_popups::brightness_slider_value(position.1));
                } else if dragging {
                    self.set_volume_from_card(luna_popups::slider_value(position.1));
                } else if let Hit::Row(index) = hit {
                    if self
                        .tray_menu_state
                        .rows()
                        .get(index)
                        .is_some_and(|row| row.selectable())
                        && self.tray_menu_state.selected != index
                    {
                        self.tray_menu_state.selected = index;
                        self.redraw_tray_popup();
                    }
                }
            }
            PointerEventKind::Release { .. } => {
                if let Some(card) = self.luna_card.as_mut() {
                    card.dragging = false;
                    card.dragging_brightness = false;
                }
                self.settle_volume_override();
                self.backlight_written(true);
                self.redraw_tray_popup();
            }
            PointerEventKind::Axis { vertical, .. } => match kind {
                luna_popups::Kind::Volume => {
                    if matches!(hit, Hit::Brightness(_)) {
                        let current = self.luna_card.as_ref().and_then(|c| c.shown_brightness());
                        if let Some(next) = current.and_then(|c| {
                            luna_popups::brightness_wheel_value(
                                c,
                                vertical.discrete,
                                vertical.absolute,
                            )
                        }) {
                            self.set_brightness_from_card(next);
                        }
                    } else {
                        let current = self
                            .luna_card
                            .as_ref()
                            .and_then(|card| card.shown_volume(&self.system_status));
                        if let Some(next) = current.and_then(|c| {
                            luna_popups::wheel_value(c, vertical.discrete, vertical.absolute)
                        }) {
                            self.set_volume_from_card(next);
                        }
                    }
                }
                luna_popups::Kind::Bluetooth => {}
                luna_popups::Kind::Network => {
                    let steps = if vertical.discrete != 0 {
                        vertical.discrete
                    } else {
                        (vertical.absolute / 15.0).round() as i32
                    };
                    let networks = rows.saturating_sub(2);
                    self.tray_menu_state.first =
                        luna_popups::scroll_first(first, steps as isize, networks);
                    self.redraw_tray_popup();
                }
                luna_popups::Kind::Power => {}
            },
            _ => {}
        }
    }

    /// Keys with card-specific meaning; `true` when consumed.
    fn handle_luna_card_key(
        &mut self,
        kind: luna_popups::Kind,
        key: Keysym,
        qh: &QueueHandle<Self>,
    ) -> bool {
        use luna_popups::{Kind, SliderKey};
        match kind {
            Kind::Volume => {
                let selected_row = self
                    .tray_menu_state
                    .rows()
                    .get(self.tray_menu_state.selected)
                    .map(|row| (row.id, row.enabled));
                let on_brightness = selected_row == Some((luna_popups::ID_BRIGHT, true));
                let on_slider = selected_row == Some((luna_popups::ID_SLIDER, true));
                let slider_key = match key {
                    Keysym::Right => SliderKey::Up,
                    Keysym::Left => SliderKey::Down,
                    Keysym::Prior => SliderKey::PageUp,
                    Keysym::Next => SliderKey::PageDown,
                    Keysym::Home => SliderKey::Home,
                    Keysym::End => SliderKey::End,
                    _ => return false,
                };
                if on_brightness {
                    if let Some(current) = self
                        .luna_card
                        .as_ref()
                        .and_then(|card| card.shown_brightness())
                    {
                        let next = luna_popups::brightness_value(current, slider_key);
                        if next != current {
                            self.set_brightness_from_card(next);
                        }
                    }
                    return true;
                }
                if !on_slider {
                    // Left/Right on a disabled slider must not close the popup.
                    return !matches!(key, Keysym::Left);
                }
                if let Some(current) = self
                    .luna_card
                    .as_ref()
                    .and_then(|card| card.shown_volume(&self.system_status))
                {
                    let next = luna_popups::key_value(current, slider_key);
                    if next != current {
                        self.set_volume_from_card(next);
                    }
                }
                true
            }
            Kind::Network => {
                let networks = self.tray_menu_state.rows().len().saturating_sub(2);
                match key {
                    Keysym::Up | Keysym::ISO_Left_Tab | Keysym::Down | Keysym::Tab => {
                        let delta = if matches!(key, Keysym::Up | Keysym::ISO_Left_Tab) {
                            -1
                        } else {
                            1
                        };
                        self.tray_menu_state.select(delta);
                        self.tray_menu_state.first = luna_popups::fix_first(
                            self.tray_menu_state.first,
                            self.tray_menu_state.selected,
                            networks,
                        );
                    }
                    Keysym::Prior | Keysym::Next => {
                        let delta = if key == Keysym::Prior {
                            -(luna_popups::NET_WINDOW as isize)
                        } else {
                            luna_popups::NET_WINDOW as isize
                        };
                        self.tray_menu_state.first =
                            luna_popups::scroll_first(self.tray_menu_state.first, delta, networks);
                    }
                    Keysym::Left => {
                        self.set_tray_popup_visible(false, qh);
                        return true;
                    }
                    _ => return false,
                }
                self.redraw_tray_popup();
                true
            }
            Kind::Power | Kind::Bluetooth => false,
        }
    }

    fn keyboard_layout_for_row(&self, id: i32) -> Option<String> {
        let state = self.layout_state.as_ref()?;
        luna_keyboard::code_for_row(state, id).map(str::to_owned)
    }

    /// Switch this session's layout through the one CLI path shared with the
    /// Control Panel and the switch key. The indicator changes only when the
    /// state file it re-reads changes; a refused switch is reported.
    fn switch_keyboard_layout(&mut self, code: &str) {
        let Some(args) = luna_keyboard::switch_args(code) else {
            return;
        };
        let spawned = Command::new("ricebowl")
            .args(args)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn();
        self.watch_helper(
            osd::Failure::Command,
            None,
            spawned,
            "switch keyboard layout",
        );
    }

    /// Row activation inside a native Luna status card.
    fn run_local_row(&mut self, id: i32, qh: &QueueHandle<Self>) {
        match id {
            luna_popups::ID_SLIDER | luna_popups::ID_BRIGHT => {}
            luna_keyboard::ID_SETTINGS => {
                self.set_tray_popup_visible(false, qh);
                self.launch_luna_settings("region");
            }
            id if self.keyboard_layout_for_row(id).is_some() => {
                self.set_tray_popup_visible(false, qh);
                if let Some(code) = self.keyboard_layout_for_row(id) {
                    self.switch_keyboard_layout(&code);
                }
            }
            luna_popups::ID_BT_TOGGLE => self.toggle_bluetooth_from_card(),
            luna_popups::ID_BT_LINK => {
                self.set_tray_popup_visible(false, qh);
                self.launch_luna_settings("bluetooth");
            }
            id if (luna_popups::ID_SINK_BASE
                ..luna_popups::ID_SINK_BASE + luna_popups::SINK_SLOTS as i32)
                .contains(&id) =>
            {
                self.choose_sink(id)
            }
            id if (luna_popups::ID_BT_DEVICE_BASE..luna_popups::ID_BT_DEVICE_BASE + 16)
                .contains(&id) => {}
            luna_popups::ID_MUTE | luna_popups::ID_NET_TOGGLE => {
                self.activate_luna_status_action(id, qh)
            }
            id if (luna_popups::ID_WIFI_BASE..luna_popups::ID_WIFI_BASE + 100).contains(&id) => {
                self.activate_wifi_row(id)
            }
            _ => {
                self.set_tray_popup_visible(false, qh);
                self.activate_luna_status_action(id, qh);
            }
        }
    }

    /// ", <state>" for the first listed control that is not ready, so the
    /// Luna status icon announces a failed or unavailable action too.
    fn failed_control_note(&self, actions: &[ControlAction]) -> String {
        actions
            .iter()
            .map(|&action| (action, self.control_feedback(action)))
            .find(|&(_, state)| state == ControlFeedback::Failed)
            .map_or_else(String::new, |(action, state)| {
                format!(
                    ", {} {}",
                    match action {
                        ControlAction::WifiToggle => ui_language::t("Wi-Fi change"),
                        ControlAction::AudioMute => ui_language::t("mute"),
                        ControlAction::AudioDown | ControlAction::AudioUp =>
                            ui_language::t("volume change"),
                        ControlAction::BluetoothToggle => ui_language::t("Bluetooth change"),
                    },
                    ui_language::t(state.accessibility_label())
                )
            })
    }

    fn control_feedback(&self, action: ControlAction) -> ControlFeedback {
        ControlFeedback::snapshot(
            action,
            &self.system_status,
            self.control_pending,
            self.control_result,
            self.control_sender.is_some(),
        )
    }

    /// A verified readback or control result must not leave an open native
    /// status menu showing a stale "(applying)" or "(failed)" state.
    fn refresh_luna_status_menu(&mut self) {
        let Some(widget) = self.luna_status_widget else {
            return;
        };
        if !self.tray_menu_state.is_local() {
            return;
        }
        let rows = self
            .luna_menu_content(widget, self.luna_card.as_ref())
            .map(|(_, rows)| rows);
        if rows.is_some_and(|rows| self.tray_menu_state.replace_local_rows(rows)) {
            if self.luna_card_kind() == Some(luna_popups::Kind::Network) {
                self.tray_menu_state.first = luna_popups::fix_first(
                    self.tray_menu_state.first,
                    self.tray_menu_state.selected,
                    self.tray_menu_state.rows().len().saturating_sub(2),
                );
            }
            self.redraw_tray_popup();
        }
    }

    /// Start flyout commands (`start:*`): fixed internal identifiers only.
    fn activate_start_command(&mut self, command: &str, qh: &QueueHandle<Self>) {
        let luna = self.recipe.id == "xp-luna-columns";
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        match command {
            "documents" | "pictures" | "music" => {
                luna_places::launch(command, luna);
            }
            "control-panel" => {
                self.launch_luna_settings("home");
            }
            "network" => {
                self.launch_luna_settings("network");
            }
            "printers" => {
                self.launch_luna_settings("printers");
            }
            "taskbar" => {
                self.launch_luna_settings("taskbar");
            }
            _ => {}
        }
    }

    fn launch_luna_settings(&mut self, page: &str) {
        self.try_launch_luna_settings(page);
    }

    /// `false` only when the Control Panel process could not be started.
    fn try_launch_luna_settings(&mut self, page: &str) -> bool {
        // Only hard-coded menu actions reach this path. The overview has no
        // --page argument; notification-area shortcuts keep their deep links.
        // One settings window at a time (P1-11): when it is still open the
        // new `ricebowl de settings` process hands its page to that window over
        // the private socket and exits, so a tray/Start click re-points the
        // open Control Panel instead of stacking another one.
        let mut already_open = false;
        if let Some(pid) = self.settings_pid {
            if luna_taskbar::pid_is_settings_window(pid) {
                if self.trace_window_events {
                    eprintln!("RicePlate: Luna settings already open; re-pointing it");
                }
                already_open = true;
            } else {
                self.settings_pid = None;
            }
        }
        let mut command = Command::new("ricebowl");
        command.args(["de", "settings", "--luna"]);
        if page != "home" {
            command.args(["--page", page]);
        }
        if let Ok(spawned) = command.spawn() {
            if !already_open {
                self.settings_pid = Some(spawned.id());
            }
            self.watch_helper(
                osd::Failure::Settings,
                Some(HELPER_START_WINDOW),
                Ok(spawned),
                &format!("open Luna settings page {page}"),
            );
            return true;
        }
        // Keep the Child: dropping it without wait leaves a zombie for every
        // settings window until RicePlate exits.
        let retry = command.spawn();
        let started = retry.is_ok();
        self.watch_helper(
            osd::Failure::Settings,
            Some(HELPER_START_WINDOW),
            retry,
            &format!("open Luna settings page {page}"),
        );
        started
    }

    fn activate_luna_status_action(&mut self, id: i32, qh: &QueueHandle<Self>) {
        match id {
            101 => self.activate_action("wifi-toggle", qh),
            103 => self.activate_action("audio-mute", qh),
            104 => self.activate_action("audio-down", qh),
            105 => self.activate_action("audio-up", qh),
            100 => self.launch_luna_settings("network"),
            102 => self.launch_luna_settings("audio"),
            106 => self.launch_luna_settings("power"),
            107 => self.launch_luna_settings("timezone"),
            108 => self.launch_luna_settings("taskbar"),
            _ => {}
        }
    }

    fn tray_popup_target(&self, source: &wl_surface::WlSurface) -> Option<wl_surface::WlSurface> {
        if self
            .tray_popup_layer
            .as_ref()
            .is_some_and(|layer| layer.surface.wl_surface() == source)
            || self
                .tray_popup_mirrors
                .iter()
                .any(|layer| layer.surface.wl_surface() == source)
        {
            return Some(source.clone());
        }
        if self.layer.wl_surface() == source {
            return self
                .tray_popup_layer
                .as_ref()
                .map(|layer| layer.surface.wl_surface().clone());
        }
        let output = self
            .mirrors
            .iter()
            .find(|panel| panel.surface.wl_surface() == source)
            .map(|panel| &panel.output)?;
        self.tray_popup_mirrors
            .iter()
            .find(|layer| layer.output.as_ref() == Some(output))
            .map(|layer| layer.surface.wl_surface().clone())
    }

    fn activate_tray_item(
        &mut self,
        slot: usize,
        button: u32,
        position: (i32, i32),
        source: &wl_surface::WlSurface,
        qh: &QueueHandle<Self>,
    ) {
        if self.tray_state.overflow_count() > 0 && slot == tray::VISIBLE_ITEMS - 1 {
            return;
        }
        if self.tray_state.item_at(slot).is_none() {
            return;
        }
        self.activate_tray_entry(slot, button, position, source, qh);
    }

    fn activate_tray_entry(
        &mut self,
        index: usize,
        button: u32,
        position: (i32, i32),
        source: &wl_surface::WlSurface,
        qh: &QueueHandle<Self>,
    ) {
        let Some(entry) = self.tray_state.entries.get(index).cloned() else {
            return;
        };
        if button == BTN_RIGHT || entry.is_menu {
            let mut popup = tray::MenuPopup::default();
            let has_menu = self
                .tray_host
                .as_ref()
                .and_then(|host| host.get_item(&entry.bus_name))
                .is_some_and(|item| popup.open(&entry.bus_name, &entry.title, &item.menu));
            if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
                let remote_rows = self
                    .tray_host
                    .as_ref()
                    .and_then(|host| host.get_item(&entry.bus_name))
                    .map(|item| match &item.menu {
                        status_notifier::MenuNode::Menu { children, .. } => children.len(),
                        _ => 0,
                    });
                eprintln!("RicePlate: SNI menu lookup slot={index} is_menu={} rows={remote_rows:?} snapshot={} target={}",
                    entry.is_menu, has_menu, self.tray_popup_target(source).is_some());
            }
            if has_menu {
                if let Some(target) = self.tray_popup_target(source) {
                    self.set_tray_popup_visible(false, qh);
                    self.tray_menu_state = popup;
                    self.show_tray_surface_at(target, qh);
                    if let Some(host) = self.tray_host.as_mut() {
                        if let Err(error) =
                            host.menu_opened(&entry.bus_name, self.tray_menu_state.root_id)
                        {
                            eprintln!("RicePlate: SNI menu opening failed: {error}");
                            self.show_failure(osd::Failure::TrayProvider);
                        }
                    }
                    return;
                }
            }
        }
        // ItemIsMenu declares the DBusMenu as this item's primary action.
        // An empty/revoked/invalid menu must not silently become a different
        // provider ContextMenu method or dispatch a stale action. Keep the
        // legacy secondary-click fallback only for ordinary tray items.
        if entry.is_menu {
            // A menu-only item's provider may return an empty or malformed
            // snapshot while its old native popup is still visible. Drop the
            // old keyboard selection and surface rather than leaving stale
            // action IDs accessible or falling back to ContextMenu.
            self.set_tray_popup_visible(false, qh);
            return;
        }
        let Some(host) = self.tray_host.as_mut() else {
            return;
        };
        let result = if button == BTN_RIGHT {
            host.item_context_menu(&entry.bus_name, position.0, position.1)
        } else {
            host.item_activate(&entry.bus_name, position.0, position.1)
        };
        if let Err(error) = result {
            eprintln!("RicePlate: SNI item action failed: {error}");
            self.show_failure(osd::Failure::TrayProvider);
        }
    }

    fn set_tray_popup_visible(&mut self, visible: bool, qh: &QueueHandle<Self>) {
        if !visible {
            if self.tray_menu_state.visible {
                if let Some(host) = self.tray_host.as_mut() {
                    for id in self.tray_menu_state.opened_ids().into_iter().rev() {
                        if let Err(error) = host.menu_closed(&self.tray_menu_state.bus_name, id) {
                            eprintln!("RicePlate: SNI menu close failed: {error}");
                        }
                    }
                }
            }
            self.tray_menu_state.close();
            self.luna_card = None;
            self.tray_popup_state.close();
            self.tray_popup_focused = false;
            self.active_tray_popup = None;
            for layer in self
                .tray_popup_layer
                .iter_mut()
                .chain(self.tray_popup_mirrors.iter_mut())
            {
                layer.pool = None;
                layer
                    .surface
                    .set_keyboard_interactivity(KeyboardInteractivity::None);
                layer.surface.set_margin(
                    if self.recipe.top {
                        self.recipe.height as i32 + 8
                    } else {
                        0
                    },
                    MAX_WIDTH as i32,
                    if self.recipe.top {
                        0
                    } else {
                        self.recipe.height as i32 + 8
                    },
                    0,
                );
                layer.surface.commit();
            }
            self.maybe_collapse_luna_panel(qh);
            return;
        }
        if let Some(surface) = self
            .tray_popup_layer
            .as_ref()
            .map(|layer| layer.surface.wl_surface().clone())
        {
            self.show_tray_popup_at(surface, qh);
        }
    }

    fn show_tray_popup_at(&mut self, surface: wl_surface::WlSurface, qh: &QueueHandle<Self>) {
        if self.tray_state.overflow_count() == 0
            || !self
                .tray_popup_layer
                .iter()
                .chain(self.tray_popup_mirrors.iter())
                .any(|layer| layer.surface.wl_surface() == &surface)
        {
            return;
        }
        self.set_tray_popup_visible(false, qh);
        self.tray_popup_state.open(self.tray_state.entries.len());
        self.show_tray_surface_at(surface, qh);
    }

    fn show_tray_surface_at(&mut self, surface: wl_surface::WlSurface, qh: &QueueHandle<Self>) {
        if self.menu_state.visible {
            self.set_menu_visible(false, qh);
        }
        if self.calendar_state.visible {
            self.set_calendar_visible(false, qh);
        }
        self.tray_popup_focused = false;
        self.active_tray_popup = Some(surface.clone());
        if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
            let ready = self
                .tray_popup_layer
                .iter()
                .chain(self.tray_popup_mirrors.iter())
                .find(|layer| layer.surface.wl_surface() == &surface)
                .map(|layer| layer.configured);
            eprintln!(
                "RicePlate: SNI popup show target configured={ready:?} menu_visible={}",
                self.tray_menu_state.visible
            );
        }
        for layer in self
            .tray_popup_layer
            .iter()
            .chain(self.tray_popup_mirrors.iter())
        {
            let active = layer.surface.wl_surface() == &surface;
            layer.surface.set_keyboard_interactivity(if !active {
                KeyboardInteractivity::None
            } else if self.tray_menu_state.visible {
                // An explicit tray-menu gesture must acquire keyboard focus
                // immediately, including after another rice released its
                // layer. OnDemand alone can leave nested menu actions inert.
                // The grab is released by set_tray_popup_visible(false) and
                // on wl_keyboard.leave; inactive outputs never grab keys.
                KeyboardInteractivity::Exclusive
            } else {
                KeyboardInteractivity::OnDemand
            });
            layer.surface.set_margin(
                if self.recipe.top {
                    self.recipe.height as i32 + 8
                } else {
                    0
                },
                if active { 8 } else { MAX_WIDTH as i32 },
                if self.recipe.top {
                    0
                } else {
                    self.recipe.height as i32 + 8
                },
                0,
            );
            layer.surface.commit();
        }
        self.redraw_tray_popup();
    }

    fn toggle_tray_popup_for_panel(&mut self, mirror: Option<usize>, qh: &QueueHandle<Self>) {
        let target = match mirror {
            Some(index) => self
                .mirrors
                .get(index)
                .and_then(|panel| {
                    self.tray_popup_mirrors
                        .iter()
                        .find(|popup| popup.output.as_ref() == Some(&panel.output))
                })
                .map(|popup| popup.surface.wl_surface().clone()),
            None => self
                .tray_popup_layer
                .as_ref()
                .map(|popup| popup.surface.wl_surface().clone()),
        };
        let Some(target) = target else {
            return;
        };
        if self.tray_popup_open() && self.active_tray_popup.as_ref() == Some(&target) {
            self.set_tray_popup_visible(false, qh);
        } else {
            self.show_tray_popup_at(target, qh);
        }
    }

    fn choose_tray_menu_row(&mut self, index: usize, qh: &QueueHandle<Self>) {
        if !self.tray_menu_state.visible {
            return;
        }
        if !self.tray_menu_state.is_local() {
            // A D-Bus owner may disappear or replace its menu after the last
            // event-loop tick but before Enter/pointer/AT-SPI activation.
            // Drain pending provider events and revalidate the live row/path
            // before sending an action to what might now be another owner.
            if !self.refresh_tray(qh) || !self.tray_menu_state.visible {
                return;
            }
        }
        if self.tray_menu_state.is_local() {
            if let Some(id) = self.tray_menu_state.local_choice(index) {
                self.run_local_row(id, qh);
            }
            return;
        }
        let choice = self.tray_menu_state.choice(index);
        match choice {
            TrayMenuChoice::None => (),
            TrayMenuChoice::Open(id) => {
                if let Some(host) = self.tray_host.as_mut() {
                    if let Err(error) = host.menu_opened(&self.tray_menu_state.bus_name, id) {
                        eprintln!("RicePlate: SNI submenu opening failed: {error}");
                        self.set_tray_popup_visible(false, qh);
                        self.show_failure(osd::Failure::TrayProvider);
                        return;
                    }
                }
                self.redraw_tray_popup();
            }
            TrayMenuChoice::Click(id) => {
                if let Some(host) = self.tray_host.as_mut() {
                    if let Err(error) = host.menu_clicked(&self.tray_menu_state.bus_name, id) {
                        eprintln!("RicePlate: SNI menu activation failed: {error}");
                        self.show_failure(osd::Failure::TrayProvider);
                    }
                }
                self.set_tray_popup_visible(false, qh);
            }
        }
    }

    fn back_tray_menu(&mut self, qh: &QueueHandle<Self>) {
        if let Some(closed) = self.tray_menu_state.back() {
            if let Some(host) = self.tray_host.as_mut() {
                if let Err(error) = host.menu_closed(&self.tray_menu_state.bus_name, closed) {
                    eprintln!("RicePlate: SNI submenu close failed: {error}");
                }
            }
            self.redraw_tray_popup();
        } else {
            self.set_tray_popup_visible(false, qh);
        }
    }

    fn redraw_tray_popup(&mut self) {
        if !self.tray_popup_open() {
            return;
        }
        let Some(active) = self.active_tray_popup.as_ref() else {
            return;
        };
        let layer = self
            .tray_popup_layer
            .as_mut()
            .filter(|layer| layer.surface.wl_surface() == active)
            .or_else(|| {
                self.tray_popup_mirrors
                    .iter_mut()
                    .find(|layer| layer.surface.wl_surface() == active)
            });
        let Some(layer) = layer else {
            return;
        };
        if !layer.configured {
            if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
                eprintln!("RicePlate: SNI popup awaiting compositor configure before first buffer");
            }
            return;
        }
        if layer.pool.is_none() {
            let bytes = (tray::POPUP_WIDTH * tray::POPUP_HEIGHT * 4 * 2) as usize;
            match SlotPool::new(bytes, &self.shm) {
                Ok(pool) => layer.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: tray popup allocation failed: {error}");
                    return;
                }
            }
        }
        let Some(pool) = layer.pool.as_mut() else {
            return;
        };
        let plan = self.surface_scales.prepare(
            layer.surface.wl_surface(),
            (tray::POPUP_WIDTH, tray::POPUP_HEIGHT),
        );
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            (plan.buffer.0 * 4) as i32,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                eprintln!("RicePlate: tray popup buffer unavailable: {error}");
                return;
            }
        };
        if let Some(card) = self
            .luna_card
            .as_ref()
            .filter(|_| self.tray_menu_state.is_local())
        {
            let volume = card.shown_volume(&self.system_status);
            let view = luna_popups::View {
                state: card,
                rows: self.tray_menu_state.rows(),
                selected: self.tray_menu_state.selected,
                first: self.tray_menu_state.first,
                volume,
                muted: self.system_status.audio == Audio::Muted,
                network_status: luna_popups::network_status_text(&self.system_status, card),
                wifi_radio: self.system_status.wifi,
            };
            raster::with_paint_scale(plan.scale120, || {
                luna_popups::paint(canvas, &self.recipe, &view)
            });
        } else if self.tray_menu_state.visible {
            raster::with_paint_scale(plan.scale120, || {
                paint_tray_menu(canvas, &self.recipe, &self.tray_menu_state)
            });
        } else {
            raster::with_paint_scale(plan.scale120, || {
                paint_tray_popup(
                    canvas,
                    &self.recipe,
                    &self.tray_state,
                    &self.tray_popup_state,
                )
            });
        }
        let surface = layer.surface.wl_surface();
        let logical = (tray::POPUP_WIDTH, tray::POPUP_HEIGHT);
        self.surface_scales.apply(surface, logical, plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: tray popup attach failed: {error}");
            return;
        }
        layer.surface.commit();
        if std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1") {
            eprintln!("RicePlate: SNI popup buffer committed to compositor");
        }
    }

    /// P0-1: repaint the one shell surface whose preferred scale changed.
    fn redraw_scaled_surface(&mut self, surface: &wl_surface::WlSurface, qh: &QueueHandle<Self>) {
        let is = |layer: &LayerSurface| layer.wl_surface() == surface;
        if is(&self.layer) || self.mirrors.iter().any(|mirror| is(&mirror.surface)) {
            self.request_redraw(qh);
        } else if let Some(index) = self.icon_layers.iter().position(|l| is(&l.surface)) {
            self.redraw_icon(index);
        } else if let Some(index) = self.file_layers.iter().position(|l| is(&l.surface)) {
            self.redraw_file_icon(index);
        } else if let Some(index) = self.widget_layers.iter().position(|l| is(&l.surface)) {
            self.redraw_widget(index);
        } else if self.menu_state.visible && self.active_menu.as_ref() == Some(surface) {
            // The Start / RicePop surface that is open now; a hidden one
            // paints at its new scale when it is next shown.
            self.redraw_menu(qh);
        } else if self.tooltip.as_ref().is_some_and(|l| is(&l.surface)) {
            self.redraw_tooltip();
        } else if self.task_menu.as_ref().is_some_and(|l| is(&l.surface)) {
            self.redraw_task_menu();
        } else if self.file_context.as_ref().is_some_and(|l| is(&l.surface)) {
            self.redraw_file_context();
        } else if self.luna_dialog.as_ref().is_some_and(|l| is(&l.surface)) {
            self.redraw_luna_dialog();
        } else if self
            .desktop_context
            .as_ref()
            .is_some_and(|l| is(&l.surface))
        {
            self.redraw_desktop_context();
        } else if self.osd_layer.as_ref().is_some_and(|l| is(&l.surface)) {
            self.redraw_osd();
        } else if self
            .desktop_keyboard_focus_layer
            .as_ref()
            .is_some_and(|l| is(&l.surface))
        {
            self.redraw_desktop_keyboard_focus();
        } else if let Some(index) = self
            .desktop_canvases
            .iter()
            .position(|canvas| is(&canvas.surface))
        {
            let band = self.active_rubber_band(index);
            self.present_desktop_canvas(index, band);
        } else if self
            .calendar_layer
            .iter()
            .chain(self.calendar_mirrors.iter())
            .any(|l| is(&l.surface))
        {
            self.redraw_calendar(qh);
        } else if self
            .tray_popup_layer
            .iter()
            .chain(self.tray_popup_mirrors.iter())
            .any(|l| is(&l.surface))
        {
            self.redraw_tray_popup();
        }
    }

    fn request_redraw(&mut self, qh: &QueueHandle<Self>) {
        if self.frame.invalidate() {
            self.redraw(qh);
        }
        for index in 0..self.mirrors.len() {
            if self.mirrors[index].frame.invalidate() {
                self.redraw_mirror(index, qh);
            }
        }
    }

    fn reveal_task(&mut self, index: usize) {
        let groups = self.grouped_tasks();
        let Some(group_index) = groups
            .iter()
            .position(|group| group.members.contains(&index))
        else {
            return;
        };
        let Some(view) =
            recipe::task_view(&self.recipe, self.width, groups.len(), self.task_offset)
        else {
            return;
        };
        if group_index < view.start {
            self.task_offset = group_index;
        } else if group_index >= view.start + view.slots {
            self.task_offset = group_index + 1 - view.slots;
        }
        for mirror in &mut self.mirrors {
            if let Some(view) =
                recipe::task_view(&self.recipe, mirror.width, groups.len(), mirror.task_offset)
            {
                if group_index < view.start {
                    mirror.task_offset = group_index;
                } else if group_index >= view.start + view.slots {
                    mirror.task_offset = group_index + 1 - view.slots;
                }
            }
        }
    }

    fn redraw(&mut self, qh: &QueueHandle<Self>) {
        if !self.configured || self.width == 0 || self.height == 0 {
            return;
        }
        let paint_started = self.trace_frames.then(Instant::now);
        let width = self.width;
        let height = self.height;
        let groups = self.grouped_tasks();
        self.cached_task_group_count = groups.len();
        let selected = if self.focused_panel.as_ref() == Some(self.layer.wl_surface()) {
            self.focused_target
        } else {
            None
        };
        let surface = self.layer.wl_surface();
        let visual = self.panel_pointer_visual(surface);
        let plan = self.surface_scales.prepare(surface, (width, height));
        let stride = (plan.buffer.0 * 4) as i32;
        let pool = self
            .pool
            .as_mut()
            .expect("configured surface has a memory pool");
        let (buffer, canvas) = match pool.create_buffer(
            plan.buffer.0 as i32,
            plan.buffer.1 as i32,
            stride,
            wl_shm::Format::Argb8888,
        ) {
            Ok(result) => result,
            Err(error) => {
                // Compositor may still own the last buffer; retry on its next
                // frame instead of killing the shell during a burst of events.
                eprintln!("RicePlate: deferring busy Wayland buffer: {error}");
                surface.frame(qh, FrameCallbackData(surface.clone()));
                self.frame.buffer_busy();
                self.layer.commit();
                return;
            }
        };
        raster::with_paint_scale(plan.scale120, || {
            paint_panel_pointer(
                canvas,
                width,
                height,
                &self.recipe,
                &groups,
                &self.clock,
                &self.power,
                &self.system_status,
                &self.tray_state,
                self.task_offset,
                selected,
                self.control_pending,
                self.control_result,
                self.control_sender.is_some(),
                visual,
            )
        });
        self.surface_scales.apply(surface, (width, height), plan);
        surface.damage_buffer(0, 0, plan.buffer.0 as i32, plan.buffer.1 as i32);
        if let Err(error) = buffer.attach_to(surface) {
            eprintln!("RicePlate: failed to attach Wayland buffer: {error}");
            self.closed = true;
            return;
        }
        surface.frame(qh, FrameCallbackData(surface.clone()));
        self.frame.submitted();
        self.layer.commit();
        if let Some(started) = paint_started {
            let stats = self.frame.stats();
            eprintln!("RicePlate frame=primary paint_us={} commits={} invalidations={} coalesced={} shm_retries={}",
                started.elapsed().as_micros(), stats.commits, stats.invalidations,
                stats.coalesced, stats.busy_retries);
        }
    }
}

#[cfg(test)]
fn paint_panel(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    groups: &[TaskGroup],
    clock: &str,
    power: &PowerStatus,
    status: &SystemStatus,
    tray_state: &tray::State,
    offset: usize,
    selected: Option<KeyboardTarget>,
    pending: Option<ControlAction>,
    result: Option<(ControlAction, bool)>,
) {
    paint_panel_pointer(
        canvas,
        width,
        height,
        style,
        groups,
        clock,
        power,
        status,
        tray_state,
        offset,
        selected,
        pending,
        result,
        true,
        PanelPointerVisual::default(),
    );
}

fn paint_panel_pointer(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    style: &PanelStyle,
    groups: &[TaskGroup],
    clock: &str,
    power: &PowerStatus,
    status: &SystemStatus,
    tray_state: &tray::State,
    offset: usize,
    selected: Option<KeyboardTarget>,
    pending: Option<ControlAction>,
    result: Option<(ControlAction, bool)>,
    worker_ready: bool,
    visual: PanelPointerVisual,
) {
    // Unrelated recipes and the original xp-luna preview retain byte-identical
    // historical framebuffers: native pointer effects are strictly opt in.
    let visual = if style.id == "xp-luna-columns" {
        visual
    } else {
        PanelPointerVisual::default()
    };
    if style.id == "xp-luna-columns" && height < style.height {
        // The auto-hidden reveal strip deliberately has no controls and
        // cannot run the full taskbar painter at a three-pixel height.
        for pixel in canvas.chunks_exact_mut(4) {
            pixel.copy_from_slice(&0xff4c_8beb_u32.to_le_bytes());
        }
        return;
    }
    let layout = recipe::layout(style, width, groups.len());
    panel_chrome::background(canvas, width, height, style, &layout);
    for placed in layout {
        match placed.widget {
            Widget::Launcher => {
                let luna_start = style.id == "xp-luna-columns" && style.launcher.is_some();
                if luna_start {
                    // Anti-aliased XP Luna Start capsule, seal and label.
                    luna_chrome::start_button(
                        canvas,
                        width,
                        height,
                        placed.x,
                        placed.width,
                        visual.button(Hit::Launcher),
                        style
                            .launcher
                            .as_ref()
                            .map_or("start", |item| item.label.as_str()),
                        style.native_art.as_ref().and_then(|art| art.font.as_ref()),
                    );
                } else if let Some(launcher) = style.launcher.as_ref() {
                    panel_chrome::launcher_visual(
                        canvas,
                        width,
                        height,
                        placed.x,
                        placed.width,
                        launcher,
                        visual.button(Hit::Launcher),
                    );
                    if style.id == "xp-luna-columns" {
                        panel_chrome::luna_launcher_finish(
                            canvas,
                            width,
                            height,
                            placed.x,
                            placed.width,
                            visual.button(Hit::Launcher),
                        );
                    }
                } else {
                    fill_rect(
                        canvas,
                        width,
                        height,
                        placed.x,
                        0,
                        placed.width,
                        height,
                        style.active,
                    );
                }
                let launcher_label = if luna_start {
                    ""
                } else {
                    style
                        .launcher
                        .as_ref()
                        .map_or(ui_language::t("Apps"), |item| item.label.as_str())
                };
                let label_width = rice_text_width(launcher_label, style);
                let label_x =
                    if style.launcher.is_some() && placed.width >= label_width.saturating_add(35) {
                        placed.x + 30 + (placed.width - 30 - label_width) / 2
                    } else {
                        placed.x + placed.width.saturating_sub(label_width) / 2
                    };
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    label_x,
                    height.saturating_sub(8 * style.font_scale) / 2
                        + u32::from(
                            visual.button(Hit::Launcher) == panel_chrome::ButtonVisual::Pressed,
                        ),
                    launcher_label,
                    style
                        .launcher
                        .as_ref()
                        .map_or(style.foreground, |item| item.foreground),
                    style,
                );
                if selected == Some(KeyboardTarget::Launcher) {
                    paint_focus_border(
                        canvas,
                        width,
                        height,
                        placed.x,
                        placed.width,
                        if style.focus != 0 {
                            style.focus
                        } else {
                            style.foreground
                        },
                    );
                }
            }
            Widget::Action(index) => {
                if let Some(action) = style.actions.get(index as usize) {
                    if style.id == "xp-luna-columns"
                        && matches!(
                            action.id.as_str(),
                            "applications" | "terminal" | "show-desktop"
                        )
                    {
                        // Actual 32px input targets; flat original 16 px
                        // glyphs with an XP hover/pressed bevel (P2-2).
                        luna_chrome::quick_launch(
                            canvas,
                            width,
                            height,
                            placed.x,
                            placed.width,
                            &action.id,
                            visual.button(Hit::Action(index)),
                        );
                        if selected == Some(KeyboardTarget::Action(index)) {
                            paint_focus_border(
                                canvas,
                                width,
                                height,
                                placed.x,
                                placed.width,
                                if style.focus != 0 {
                                    style.focus
                                } else {
                                    style.foreground
                                },
                            );
                        }
                        continue;
                    }
                    let control = action
                        .control
                        .then(|| ControlAction::from_id(&action.id))
                        .flatten();
                    let feedback = control.map(|item| {
                        ControlFeedback::snapshot(item, status, pending, result, worker_ready)
                    });
                    let available = feedback.is_none_or(ControlFeedback::is_actionable);
                    if available {
                        fill_rounded_rect(
                            canvas,
                            width,
                            height,
                            placed.x + 2,
                            3,
                            placed.width.saturating_sub(4),
                            height.saturating_sub(6),
                            style.task_radius,
                            style.active,
                        );
                    }
                    let second_line = control
                        .zip(feedback)
                        .map(|(item, state)| state.panel_caption(item, status));
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        placed.x + style.label_padding + 4,
                        if second_line.is_some() {
                            height.saturating_sub(20 * style.font_scale) / 2
                        } else {
                            height.saturating_sub(8 * style.font_scale) / 2
                        },
                        &action.label,
                        if available || style.disabled == 0 {
                            style.foreground
                        } else {
                            style.disabled
                        },
                        style,
                    );
                    if let Some(value) = second_line {
                        draw_rice_text(
                            canvas,
                            width,
                            height,
                            placed.x + style.label_padding + 4,
                            height / 2 + 2,
                            &value,
                            style.foreground,
                            style,
                        );
                    }
                    if selected == Some(KeyboardTarget::Action(index)) {
                        paint_focus_border(
                            canvas,
                            width,
                            height,
                            placed.x,
                            placed.width,
                            if style.focus != 0 {
                                style.focus
                            } else {
                                style.foreground
                            },
                        );
                    }
                }
            }
            Widget::Tasks => {
                let Some(view) = recipe::task_view(style, width, groups.len(), offset) else {
                    continue;
                };
                for (index, group) in groups.iter().skip(view.start).take(view.slots).enumerate() {
                    let consumed = (index as u32) * view.cell_width;
                    let x = placed.x + consumed;
                    let cell_width = if index + 1 == view.slots {
                        view.content_width - consumed
                    } else {
                        view.cell_width
                    };
                    let task_visual = visual.button(Hit::Task(view.start + index));
                    panel_chrome::task_button_visual(
                        canvas,
                        width,
                        height,
                        x,
                        cell_width,
                        group.active,
                        style,
                        task_visual,
                    );
                    let label = fitted_task_label(group, cell_width, style);
                    let luna_icon = style.id == "xp-luna-columns";
                    if luna_icon {
                        app_icons::blit(
                            canvas,
                            width,
                            x + 8,
                            height.saturating_sub(app_icons::SIZE) / 2
                                + u32::from(task_visual == panel_chrome::ButtonVisual::Pressed),
                            &app_icons::task_icon(&group.app_id),
                        );
                    }
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        x + if luna_icon { 28 } else { 10 },
                        height.saturating_sub(8 * style.font_scale) / 2
                            + u32::from(task_visual == panel_chrome::ButtonVisual::Pressed),
                        &label,
                        panel_chrome::task_label_color(style, group.minimized),
                        style,
                    );
                    if selected == Some(KeyboardTarget::Task(view.start + index)) {
                        paint_focus_border(
                            canvas,
                            width,
                            height,
                            x,
                            cell_width,
                            if style.focus != 0 {
                                style.focus
                            } else {
                                style.foreground
                            },
                        );
                    }
                }
                if view.prev {
                    draw_text(
                        canvas,
                        width,
                        height,
                        placed.x + view.content_width + 8,
                        height / 2 - 4,
                        "<",
                        style.foreground,
                    );
                }
                if view.next {
                    draw_text(
                        canvas,
                        width,
                        height,
                        placed.x + view.content_width + 32,
                        height / 2 - 4,
                        ">",
                        style.foreground,
                    );
                }
            }
            Widget::Clock => {
                // Center the shorter/longer Luna time inside its reserved slot.
                // The previous 24h 5x8 width remains unchanged for other rices.
                let label_width = if style.id == "xp-luna-columns" {
                    rice_text_width(clock, style)
                } else {
                    40 * style.font_scale
                };
                // P2-2: XP keeps the time right-aligned with ~11 px of padding.
                let left = if style.id == "xp-luna-columns" {
                    placed.x + placed.width.saturating_sub(label_width + 11)
                } else {
                    placed.x + placed.width.saturating_sub(label_width) / 2
                };
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    left,
                    height.saturating_sub(8 * style.font_scale) / 2,
                    clock,
                    style.foreground,
                    style,
                );
            }
            Widget::Battery => {
                let label = power.label();
                if style.id == "xp-luna-columns" {
                    panel_chrome::status_icon(
                        canvas,
                        width,
                        height,
                        placed.x,
                        28,
                        Widget::Battery,
                        matches!(power, PowerStatus::NotPresent | PowerStatus::Unknown),
                    );
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        placed.x + 30,
                        height.saturating_sub(8 * style.font_scale) / 2,
                        &label,
                        style.foreground,
                        style,
                    );
                } else {
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        placed.x
                            + placed
                                .width
                                .saturating_sub(text_pixel_width(&label, style.font_scale))
                                / 2,
                        height.saturating_sub(8 * style.font_scale) / 2,
                        &label,
                        style.foreground,
                        style,
                    );
                }
            }
            Widget::Keyboard => {
                if let Some(label) = style.keyboard_label.as_deref() {
                    let label_width = rice_text_width(label, style);
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        placed.x + placed.width.saturating_sub(label_width) / 2,
                        height.saturating_sub(8 * style.font_scale) / 2,
                        label,
                        style.foreground,
                        style,
                    );
                }
            }
            Widget::Bluetooth if style.id == "xp-luna-columns" => {
                // Present only with a real adapter; dimmed with a badge when off.
                if status.bluetooth != system_status::BluetoothRadio::Unavailable {
                    panel_chrome::status_icon(
                        canvas,
                        width,
                        height,
                        placed.x,
                        placed.width,
                        placed.widget,
                        status.bluetooth == system_status::BluetoothRadio::Disabled,
                    );
                }
            }
            Widget::Bluetooth => {
                // Status-only: radio switching is a distinct, verified control.
                // Never turn the indicator into a silent, unverified toggle.
                let label = format!("BT {}", status.bluetooth.label());
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    placed.x
                        + placed
                            .width
                            .saturating_sub(text_pixel_width(&label, style.font_scale))
                            / 2,
                    height.saturating_sub(8 * style.font_scale) / 2,
                    &label,
                    style.foreground,
                    style,
                );
            }
            Widget::Network | Widget::Audio => {
                if style.id == "xp-luna-columns" {
                    use system_status::Network;
                    let unavailable = if placed.widget == Widget::Network {
                        matches!(status.network, Network::Offline | Network::Unavailable)
                    } else {
                        matches!(status.audio, Audio::Muted | Audio::Unavailable)
                    };
                    panel_chrome::status_icon(
                        canvas,
                        width,
                        height,
                        placed.x,
                        placed.width,
                        placed.widget,
                        unavailable,
                    );
                    continue;
                }
                let label = if placed.widget == Widget::Network {
                    status.network.label().to_owned()
                } else {
                    status.audio.label()
                };
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    placed.x
                        + placed
                            .width
                            .saturating_sub(text_pixel_width(&label, style.font_scale))
                            / 2,
                    height.saturating_sub(8 * style.font_scale) / 2,
                    &label,
                    style.foreground,
                    style,
                );
            }
            Widget::Tray => {
                for (index, entry) in tray_state
                    .entries
                    .iter()
                    .take(tray_state.visible_count())
                    .enumerate()
                {
                    let x = placed.x + index as u32 * tray::SLOT_WIDTH;
                    if entry.needs_attention {
                        fill_rounded_rect(
                            canvas,
                            width,
                            height,
                            x,
                            3,
                            tray::SLOT_WIDTH,
                            height.saturating_sub(6),
                            style.task_radius,
                            style.active,
                        );
                    }
                    if let Some(icon) = &entry.icon {
                        tray::paint_icon(
                            canvas,
                            width,
                            height,
                            x + 4,
                            height.saturating_sub(20) / 2,
                            icon,
                        );
                    } else {
                        // Missing pixmap: label fallback is explicit, no
                        // guessed icon assets or untrusted path traversal.
                        let symbol = entry
                            .title
                            .chars()
                            .find(|c| c.is_ascii_alphanumeric())
                            .map(|c| c.to_ascii_uppercase())
                            .unwrap_or('?');
                        draw_text(
                            canvas,
                            width,
                            height,
                            x + 10,
                            height.saturating_sub(8) / 2,
                            &symbol.to_string(),
                            style.foreground,
                        );
                    }
                }
                let overflow = tray_state.overflow_count();
                if overflow > 0 {
                    if style.id == "xp-luna-columns" {
                        panel_chrome::tray_overflow_chevron(
                            canvas,
                            width,
                            height,
                            placed.x + tray::WIDTH - 28,
                        );
                    } else {
                        draw_text(
                            canvas,
                            width,
                            height,
                            placed.x + tray::WIDTH - 27,
                            height.saturating_sub(8) / 2,
                            &format!("+{overflow}"),
                            style.foreground,
                        );
                    }
                }
                if let Some(KeyboardTarget::Tray(slot)) = selected {
                    let slots =
                        tray_state.visible_count() + usize::from(tray_state.overflow_count() > 0);
                    if slot < slots {
                        paint_focus_border(
                            canvas,
                            width,
                            height,
                            placed.x + slot as u32 * tray::SLOT_WIDTH,
                            tray::SLOT_WIDTH,
                            if style.focus != 0 {
                                style.focus
                            } else {
                                style.foreground
                            },
                        );
                    }
                }
            }
            Widget::Gap(_) => {}
            Widget::Divider(_) => {
                let line_height = height.saturating_sub(16);
                fill_rect(
                    canvas,
                    width,
                    height,
                    placed.x + placed.width / 2,
                    (height - line_height) / 2,
                    1,
                    line_height,
                    style.foreground,
                );
            }
            Widget::Label(index) => {
                if let Some(label) = style.labels.get(index as usize) {
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        placed.x + style.label_padding,
                        height.saturating_sub(8 * style.font_scale) / 2,
                        label,
                        style.foreground,
                        style,
                    );
                }
            }
        }
    }
}

const OSD_ALERT_ACCENT: u32 = 0xffb2_302e;

/// Colours of the Luna status balloon; the fill, border colour and widths are
/// the ones `notification_prefs.LUNA_BALLOON` / `LUNA_CRITICAL` give Mako.
const BALLOON_FILL: u32 = 0xffff_ffe1;
const BALLOON_BORDER: u32 = 0xff00_0000;
const BALLOON_ALERT_BORDER: u32 = 0xffcc_0000;
const BALLOON_INFO_ICON: u32 = 0xff2f_6fd0;
const BALLOON_INFO_RING: u32 = 0xff12_3f8f;

/// Luna's transient status notice (Fn-key results, failures) in the look of
/// the XP balloon tip the session's Mako config draws: pale-yellow fill, dark
/// border, an icon and a bold title. It is a notice surface in the corner, not
/// a speech bubble: it has no tail to a tray icon and no close mark, and a
/// click goes through it (the surface takes no input), so neither is drawn.
fn paint_osd_balloon(canvas: &mut [u8], style: &PanelStyle, notice: &osd::Notice) {
    let (width, height) = (osd::WIDTH, osd::HEIGHT);
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&0_u32.to_le_bytes());
    }
    let (border_color, border) = if notice.alert {
        (BALLOON_ALERT_BORDER, 2)
    } else {
        (BALLOON_BORDER, 1)
    };
    fill_rounded_rect(canvas, width, height, 0, 0, width, height, 6, border_color);
    fill_rounded_rect(
        canvas,
        width,
        height,
        border,
        border,
        width - 2 * border,
        height - 2 * border,
        6 - border.min(5),
        BALLOON_FILL,
    );
    // Round icon, 28 px: blue "i" for a status, red "!" for a failure.
    let (icon_x, icon_y, icon) = (12_u32, (height - 28) / 2, 28_u32);
    let (ring, face) = if notice.alert {
        (0xff8e_1a10, BALLOON_ALERT_BORDER)
    } else {
        (BALLOON_INFO_RING, BALLOON_INFO_ICON)
    };
    fill_rounded_rect(canvas, width, height, icon_x, icon_y, icon, icon, 14, ring);
    fill_rounded_rect(
        canvas,
        width,
        height,
        icon_x + 2,
        icon_y + 2,
        icon - 4,
        icon - 4,
        12,
        face,
    );
    let white = 0xffff_ffff;
    let cx = icon_x + icon / 2 - 1;
    if notice.alert {
        fill_rect(canvas, width, height, cx, icon_y + 6, 3, 10, white);
        fill_rect(canvas, width, height, cx, icon_y + 19, 3, 3, white);
    } else {
        fill_rect(canvas, width, height, cx, icon_y + 6, 3, 3, white);
        fill_rect(canvas, width, height, cx, icon_y + 11, 3, 11, white);
    }
    // Text: a bold title and up to two wrapped lines, never cut off silently.
    let text_x = icon_x + icon + 10;
    let available = width - text_x - 12;
    let title = fit_rice_text(notice.title, available, style);
    let lines = text_render::wrap_rice_text(&notice.value, available, 2, style);
    let top = if lines.len() > 1 { 9 } else { 15 };
    for dx in 0..2 {
        draw_rice_text(
            canvas,
            width,
            height,
            text_x + dx,
            top,
            &title,
            BALLOON_BORDER,
            style,
        );
    }
    for (index, line) in lines.iter().enumerate() {
        draw_rice_text(
            canvas,
            width,
            height,
            text_x,
            top + 18 + index as u32 * 14,
            line,
            BALLOON_BORDER,
            style,
        );
    }
}

fn paint_osd(canvas: &mut [u8], style: &PanelStyle, notice: &osd::Notice) {
    let width = osd::WIDTH;
    let height = osd::HEIGHT;
    // Luna status notices (no level bar) are balloons. The volume and
    // brightness bar notices keep their stripe + bar layout, which the SG3
    // RicePop driver reads back pixel for pixel.
    if style.id == "xp-luna-columns"
        && notice.fill.is_none()
        && style
            .native_art
            .as_ref()
            .is_some_and(|art| art.font.is_some())
    {
        paint_osd_balloon(canvas, style, notice);
        return;
    }
    // Opaque, theme-consistent background; no compositor blur dependency.
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&style.background.to_le_bytes());
    }
    // A failure carries the same error accent as the Start-menu footer notice.
    let accent = if notice.alert {
        OSD_ALERT_ACCENT
    } else {
        style.active
    };
    fill_rect(canvas, width, height, 0, 0, 4, height, accent);
    draw_auxiliary_text(
        canvas,
        width,
        height,
        16,
        10,
        notice.title,
        style.foreground,
        style,
    );
    // Fixed generic text is fitted to the surface for any font or language.
    let native_face = style.id == "xp-luna-columns"
        && style
            .native_art
            .as_ref()
            .is_some_and(|art| art.font.is_some());
    let value: String = if notice.alert && native_face {
        fit_rice_text(&notice.value, width - 32, style)
    } else {
        // The bitmap face is one 8px cell per character on this surface.
        notice
            .value
            .chars()
            .take(((width - 32) / 8) as usize)
            .collect()
    };
    draw_auxiliary_text(
        canvas,
        width,
        height,
        16,
        29,
        &value,
        style.foreground,
        style,
    );
    if let Some(percent) = notice.fill {
        fill_rect(canvas, width, height, 16, 54, width - 32, 5, style.active);
        fill_rect(
            canvas,
            width,
            height,
            16,
            54,
            (width - 32) * u32::from(percent) / 100,
            5,
            style.foreground,
        );
    }
}

/// XP Luna's notification-area menus use the same portable typeface as
/// Start and the taskbar, rather than unscaled 5x7 legacy glyphs.
fn paint_popup_label(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    y: u32,
    label: &str,
    color: u32,
    style: &PanelStyle,
) {
    if style.id == "xp-luna-columns" {
        draw_rice_text(canvas, width, height, x, y, label, color, style);
    } else {
        draw_text(canvas, width, height, x, y, label, color);
    }
}

/// [`paint_popup_label`] for an app-provided label inside `[left, right)`:
/// an RTL paragraph (direction of the complete `source` label) aligns to the
/// trailing edge. LTR labels paint exactly as before.
#[allow(clippy::too_many_arguments)]
fn paint_popup_label_in(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    span: (u32, u32),
    y: u32,
    label: &str,
    source: &str,
    color: u32,
    style: &PanelStyle,
) {
    let base = text_render::label_direction(source);
    if base == bidi_layout::BaseDirection::Ltr {
        paint_popup_label(canvas, width, height, span.0, y, label, color, style);
    } else if style.id == "xp-luna-columns" {
        text_render::draw_rice_text_in(canvas, width, height, span, y, label, base, color, style);
    } else {
        let line = bidi_layout::LineLayout::from_visual_measure(label, base, |visual| {
            text_pixel_width(visual, 1)
        });
        let x = span.0 + line.align_offset(span.1.saturating_sub(span.0));
        text_render::draw_bitmap_text_dir(
            canvas, width, height, x, y, label, base, color, 1, false,
        );
    }
}

fn paint_tray_popup(
    canvas: &mut [u8],
    style: &PanelStyle,
    tray_state: &tray::State,
    popup: &tray::Popup,
) {
    let width = tray::POPUP_WIDTH;
    let height = tray::POPUP_HEIGHT;
    let luna = style.id == "xp-luna-columns";
    let bg = if luna { 0xfff8_f6ee } else { style.background };
    let fg = if luna { 0xff21_293c } else { style.foreground };
    let header = if luna { 0xff1a_56b0 } else { style.active };
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&bg.to_le_bytes());
    }
    fill_rect(canvas, width, height, 0, 0, width, 36, header);
    if luna {
        fill_rect(canvas, width, height, 0, 0, 2, height, 0xff0b_387e);
        fill_rect(canvas, width, height, width - 2, 0, 2, height, 0xff0b_387e);
        fill_rect(canvas, width, height, 0, height - 2, width, 2, 0xff0b_387e);
        fill_rect(canvas, width, height, 4, 36, width - 8, 2, 0xffa5_c9f2);
    }
    paint_popup_label(
        canvas,
        width,
        height,
        12,
        13,
        &ui_language::tf("Tray icons ({})", &[&tray_state.entries.len()]),
        style.foreground,
        style,
    );
    paint_popup_label(
        canvas,
        width,
        height,
        width - 24,
        13,
        "X",
        style.foreground,
        style,
    );
    for (row, entry) in tray_state
        .entries
        .iter()
        .skip(popup.first)
        .take(tray::POPUP_ROWS)
        .enumerate()
    {
        let top = tray::POPUP_ROW_TOP + row as u32 * tray::POPUP_ROW_HEIGHT;
        if popup.selected == popup.first + row {
            fill_rounded_rect(
                canvas,
                width,
                height,
                6,
                top + 1,
                width - 12,
                tray::POPUP_ROW_HEIGHT - 2,
                if luna { 2 } else { style.task_radius },
                if luna { 0xff31_6ac5 } else { style.active },
            );
        }
        if let Some(icon) = &entry.icon {
            tray::paint_icon(canvas, width, height, 12, top + 5, icon);
        } else {
            let initial = entry
                .title
                .chars()
                .find(|c| c.is_ascii_alphanumeric())
                .map(|c| c.to_ascii_uppercase())
                .unwrap_or('?');
            paint_popup_label(
                canvas,
                width,
                height,
                18,
                top + 10,
                &initial.to_string(),
                if luna && popup.selected == popup.first + row {
                    0xffff_ffff
                } else {
                    fg
                },
                style,
            );
        }
        let title: String = fit_cells(&entry.title, 26, style);
        paint_popup_label_in(
            canvas,
            width,
            height,
            (42, width.saturating_sub(18)),
            top + 11,
            &title,
            &entry.title,
            if luna && popup.selected == popup.first + row {
                0xffff_ffff
            } else {
                fg
            },
            style,
        );
        if entry.needs_attention {
            fill_rect(
                canvas,
                width,
                height,
                width - 12,
                top + 10,
                4,
                9,
                if luna { 0xffb7_3f2e } else { style.foreground },
            );
        }
    }
    let footer_top = 201;
    fill_rect(canvas, width, height, 0, footer_top, width, 1, style.active);
    let previous = popup.first > 0;
    let next = popup.first + tray::POPUP_ROWS < tray_state.entries.len();
    paint_popup_label(
        canvas,
        width,
        height,
        12,
        216,
        if previous {
            "< Previous"
        } else {
            "  First page"
        },
        fg,
        style,
    );
    paint_popup_label(
        canvas,
        width,
        height,
        169,
        216,
        if next {
            ui_language::t("Next >")
        } else {
            ui_language::t("Last page")
        },
        fg,
        style,
    );
}

/// XP notification-area menus use the same on-demand native popup as
/// StatusNotifier items, but with strictly local and capability-gated actions.
/// A native Luna status row uses the same shared control state as the v7
/// panel buttons and AT-SPI nodes: the visible label and the accessible name
/// are the same string and name any non-ready state ("(failed)"), and the row
/// is only actionable when the shared feedback says so.
fn luna_control_row(
    id: i32,
    label: &str,
    action: ControlAction,
    status: &SystemStatus,
    checked: bool,
    feedback: &impl Fn(ControlAction) -> ControlFeedback,
) -> tray::MenuRow {
    let state = feedback(action);
    tray::MenuRow {
        id,
        label: match state {
            ControlFeedback::Ready => label.to_owned(),
            other => format!("{label} ({})", ui_language::t(other.accessibility_label())),
        },
        enabled: action.available(status) && state.is_actionable(),
        kind: tray::MenuKind::Action {
            checked,
            radio: false,
        },
    }
}

fn luna_status_rows(
    widget: Widget,
    status: &SystemStatus,
    power: &PowerStatus,
    card: Option<&luna_popups::CardState>,
    feedback: impl Fn(ControlAction) -> ControlFeedback,
) -> Option<(&'static str, Vec<tray::MenuRow>)> {
    let row = |id: i32, label: String, enabled: bool, checked: bool| tray::MenuRow {
        id,
        label,
        enabled,
        kind: tray::MenuKind::Action {
            checked,
            radio: false,
        },
    };
    let fallback;
    let card = match (card, widget) {
        (Some(card), _) => card,
        (None, Widget::Audio) => {
            fallback = luna_popups::CardState::new(luna_popups::Kind::Volume);
            &fallback
        }
        (None, Widget::Battery) => {
            fallback = luna_popups::CardState::new(luna_popups::Kind::Power);
            &fallback
        }
        (None, Widget::Bluetooth) => {
            fallback = luna_popups::CardState::new(luna_popups::Kind::Bluetooth);
            &fallback
        }
        (None, _) => {
            fallback = luna_popups::CardState::new(luna_popups::Kind::Network);
            &fallback
        }
    };
    match widget {
        Widget::Network => {
            let mut rows = luna_popups::network_rows(status, card);
            rows.push(luna_control_row(
                luna_popups::ID_NET_TOGGLE,
                ui_language::t(if status.wifi == system_status::WifiRadio::Enabled {
                    "Turn Wi-Fi off"
                } else {
                    "Turn Wi-Fi on"
                }),
                ControlAction::WifiToggle,
                status,
                status.wifi == system_status::WifiRadio::Enabled,
                &feedback,
            ));
            rows.push(row(
                luna_popups::ID_NET_LINK,
                ui_language::t("Network Connections...").into(),
                true,
                false,
            ));
            Some((ui_language::t("Wireless Networks"), rows))
        }
        Widget::Audio => {
            let mute = luna_control_row(
                luna_popups::ID_MUTE,
                ui_language::t("Mute"),
                ControlAction::AudioMute,
                status,
                status.audio == Audio::Muted,
                &feedback,
            );
            Some((
                ui_language::t("Volume"),
                luna_popups::volume_rows(status, card, mute.label, mute.enabled),
            ))
        }
        Widget::Bluetooth => Some((
            ui_language::t("Bluetooth"),
            luna_popups::bluetooth_rows(card),
        )),
        Widget::Battery if luna_popups::power_popup_available(power) => {
            Some((ui_language::t("Power Meter"), luna_popups::power_rows(card)))
        }
        Widget::Clock => Some((
            ui_language::t("Date and Time"),
            vec![
                row(
                    107,
                    ui_language::t("Adjust Date/Time...").into(),
                    true,
                    false,
                ),
                row(
                    108,
                    ui_language::t("Taskbar Properties...").into(),
                    true,
                    false,
                ),
            ],
        )),
        _ => None,
    }
}

fn paint_tray_menu(canvas: &mut [u8], style: &PanelStyle, popup: &tray::MenuPopup) {
    let (width, height) = (tray::POPUP_WIDTH, tray::POPUP_HEIGHT);
    let luna = style.id == "xp-luna-columns";
    let bg = if luna { 0xfff8_f6ee } else { style.background };
    let fg = if luna { 0xff20_2020 } else { style.foreground };
    let header = if luna { 0xff1a_56b0 } else { style.active };
    let header_fg = if luna { 0xffff_ffff } else { style.foreground };
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&bg.to_le_bytes());
    }
    fill_rect(canvas, width, height, 0, 0, width, 36, header);
    if luna {
        fill_rect(canvas, width, height, 0, 0, 2, height, 0xff0b_387e);
        fill_rect(canvas, width, height, width - 2, 0, 2, height, 0xff0b_387e);
        fill_rect(canvas, width, height, 0, height - 2, width, 2, 0xff0b_387e);
        fill_rect(canvas, width, height, 4, 36, width - 8, 2, 0xffa5_c9f2);
    }
    if popup.parent_id() != popup.root_id {
        paint_popup_label(canvas, width, height, 12, 13, "<", header_fg, style);
    }
    let header: String = popup
        .title
        .chars()
        .take(if popup.parent_id() == popup.root_id {
            24
        } else {
            20
        })
        .collect();
    paint_popup_label(
        canvas,
        width,
        height,
        if popup.parent_id() == popup.root_id {
            12
        } else {
            36
        },
        13,
        &header,
        header_fg,
        style,
    );
    paint_popup_label(canvas, width, height, width - 24, 13, "X", header_fg, style);
    for (index, row) in popup
        .rows()
        .iter()
        .enumerate()
        .skip(popup.first)
        .take(tray::POPUP_ROWS)
    {
        let top = tray::POPUP_ROW_TOP + (index - popup.first) as u32 * tray::POPUP_ROW_HEIGHT;
        if matches!(&row.kind, tray::MenuKind::Separator) {
            fill_rect(
                canvas,
                width,
                height,
                12,
                top + 14,
                width - 24,
                1,
                style.active,
            );
            continue;
        }
        let selected = index == popup.selected && row.selectable();
        if selected {
            fill_rounded_rect(
                canvas,
                width,
                height,
                6,
                top + 1,
                width - 12,
                tray::POPUP_ROW_HEIGHT - 2,
                if luna { 2 } else { style.task_radius },
                if luna {
                    0xff31_6ac5
                } else if style.hover != 0 {
                    style.hover
                } else {
                    style.active
                },
            );
        }
        let marker = match &row.kind {
            tray::MenuKind::Action {
                checked: true,
                radio: true,
            } => "*",
            tray::MenuKind::Action { checked: true, .. } => "x",
            _ => "",
        };
        paint_popup_label(
            canvas,
            width,
            height,
            12,
            top + 11,
            marker,
            if luna && selected { header_fg } else { fg },
            style,
        );
        let label: String = fit_cells(&row.label, 25, style);
        let color = if !row.enabled && luna {
            0xff91_9191
        } else if row.enabled && luna && selected {
            header_fg
        } else if row.enabled {
            fg
        } else if style.disabled != 0 {
            style.disabled
        } else {
            let fg = fg.to_le_bytes();
            let bg = bg.to_le_bytes();
            u32::from_le_bytes([
                ((u16::from(fg[0]) + u16::from(bg[0])) / 2) as u8,
                ((u16::from(fg[1]) + u16::from(bg[1])) / 2) as u8,
                ((u16::from(fg[2]) + u16::from(bg[2])) / 2) as u8,
                255,
            ])
        };
        paint_popup_label_in(
            canvas,
            width,
            height,
            (32, width.saturating_sub(28)),
            top + 11,
            &label,
            &row.label,
            color,
            style,
        );
        if matches!(&row.kind, tray::MenuKind::Submenu(_)) {
            paint_popup_label(
                canvas,
                width,
                height,
                width - 20,
                top + 11,
                ">",
                color,
                style,
            );
        }
    }
    fill_rect(
        canvas,
        width,
        height,
        0,
        201,
        width,
        1,
        if luna { 0xffba_cae0 } else { style.active },
    );
    paint_popup_label(
        canvas,
        width,
        height,
        12,
        216,
        if popup.first > 0 {
            "< Previous"
        } else {
            ui_language::t("First page")
        },
        fg,
        style,
    );
    paint_popup_label(
        canvas,
        width,
        height,
        169,
        216,
        if popup.first + tray::POPUP_ROWS < popup.rows().len() {
            ui_language::t("Next >")
        } else {
            ui_language::t("Last page")
        },
        fg,
        style,
    );
}

fn paint_focus_border(
    canvas: &mut [u8],
    width: u32,
    height: u32,
    x: u32,
    cell_width: u32,
    color: u32,
) {
    if cell_width < 6 || height < 6 {
        return;
    }
    let inset = x.saturating_add(2);
    let inside = cell_width.saturating_sub(4);
    fill_rect(canvas, width, height, inset, 2, inside, 2, color);
    fill_rect(canvas, width, height, inset, height - 4, inside, 2, color);
    fill_rect(canvas, width, height, inset, 2, 2, height - 4, color);
    fill_rect(
        canvas,
        width,
        height,
        x.saturating_add(cell_width - 4),
        2,
        2,
        height - 4,
        color,
    );
}

fn logout_available() -> bool {
    // An isolated Creator render can inherit an outer labwc PID. Never let a
    // preview's menu terminate the real logged-in desktop.
    if std::env::var("RICEBOWL_DE_NESTED").as_deref() == Ok("1") {
        return false;
    }
    std::env::var("LABWC_PID")
        .ok()
        .and_then(|value| value.parse::<u32>().ok())
        .is_some_and(|pid| pid > 1)
}

/// The account banner name: `$USER`, sanitized and bounded, never a passwd read.
fn start_user_name() -> String {
    std::env::var("USER")
        .ok()
        .map(|value| {
            value
                .chars()
                .filter(|ch| ch.is_alphanumeric() || matches!(ch, '_' | '-' | '.'))
                .take(24)
                .collect::<String>()
        })
        .filter(|name| !name.is_empty())
        .unwrap_or_else(|| "RiceBowl".to_owned())
}

fn fit_menu_pixels(original: &[u8], canvas: &mut [u8], size: (u32, u32)) {
    let (width, height) = size;
    for y in 0..height {
        for x in 0..width {
            let source_x = x * native_menu::WIDTH / width;
            let source_y = y * native_menu::HEIGHT / height;
            let source = ((source_y * native_menu::WIDTH + source_x) * 4) as usize;
            let dest = ((y * width + x) * 4) as usize;
            canvas[dest..dest + 4].copy_from_slice(&original[source..source + 4]);
        }
    }
}

/// Smooth only the *upscaled* Luna menu image. Input coordinates, actions,
/// logical layout and small-output pixel-exact behavior are unchanged. In
/// particular, no extra surface, font atlas or per-frame image cache exists.
fn fit_luna_menu_pixels(original: &[u8], canvas: &mut [u8], size: (u32, u32)) {
    let (width, height) = size;
    debug_assert!(width > native_menu::WIDTH && height > native_menu::HEIGHT);
    let sw = native_menu::WIDTH;
    let sh = native_menu::HEIGHT;
    for y in 0..height {
        let fy = (f64::from(y) + 0.5) * f64::from(sh) / f64::from(height) - 0.5;
        let y0 = fy.floor().clamp(0.0, f64::from(sh - 1)) as u32;
        let y1 = (y0 + 1).min(sh - 1);
        let ty = (fy - f64::from(y0)).clamp(0.0, 1.0);
        for x in 0..width {
            let fx = (f64::from(x) + 0.5) * f64::from(sw) / f64::from(width) - 0.5;
            let x0 = fx.floor().clamp(0.0, f64::from(sw - 1)) as u32;
            let x1 = (x0 + 1).min(sw - 1);
            let tx = (fx - f64::from(x0)).clamp(0.0, 1.0);
            let p00 = ((y0 * sw + x0) * 4) as usize;
            let p10 = ((y0 * sw + x1) * 4) as usize;
            let p01 = ((y1 * sw + x0) * 4) as usize;
            let p11 = ((y1 * sw + x1) * 4) as usize;
            let dst = ((y * width + x) * 4) as usize;
            for channel in 0..4 {
                let upper = f64::from(original[p00 + channel]) * (1.0 - tx)
                    + f64::from(original[p10 + channel]) * tx;
                let lower = f64::from(original[p01 + channel]) * (1.0 - tx)
                    + f64::from(original[p11 + channel]) * tx;
                canvas[dst + channel] = (upper * (1.0 - ty) + lower * ty).round() as u8;
            }
        }
    }
}

/// The header controls are part of RicePlate's shared menu primitive. Their
/// rects come from native_menu, so the compact painter, pointer and AT expose
/// the same real actions across recipes without theme-specific hit regions.
fn paint_menu_header_controls(
    canvas: &mut [u8],
    size: (u32, u32),
    style: &PanelStyle,
    state: &MenuState,
    background: u32,
    foreground: u32,
    selection: u32,
    luna_columns: bool,
) {
    for (hit, text, active) in [
        (
            MenuHit::Search,
            state.search_button_label(),
            state.view == native_menu::View::Search
                || (state.view == native_menu::View::Programs && !state.search.is_empty()),
        ),
        (
            MenuHit::Saved,
            state.saved_button_label(),
            state.view == native_menu::View::Saved,
        ),
    ] {
        let Some((x, y, width, height)) = native_menu::header_button_rect(size, hit) else {
            continue;
        };
        if luna_columns {
            // X11-style account header: Find/Saved are still genuine, large
            // keyboard/pointer hit targets, but no longer compete with the
            // profile portrait as two prominent toolbar buttons.
            fill_rounded_rect(
                canvas,
                size.0,
                size.1,
                x + 2,
                y + 3,
                width - 4,
                height - 6,
                3,
                0xff0e_377d,
            );
            fill_rounded_rect(
                canvas,
                size.0,
                size.1,
                x + 3,
                y + 4,
                width - 6,
                height - 8,
                2,
                if active { 0xff37_6dbe } else { 0xff1b_4f99 },
            );
            fill_rect(
                canvas,
                size.0,
                size.1,
                x + 6,
                y + 4,
                width - 12,
                1,
                0xff81_b9f0,
            );
            fill_rect(
                canvas,
                size.0,
                size.1,
                x + 6,
                y + height - 5,
                width - 12,
                1,
                0xff0f_357b,
            );
        } else {
            fill_rounded_rect(
                canvas,
                size.0,
                size.1,
                x,
                y,
                width,
                height,
                style.task_radius.max(2),
                if active { selection } else { background },
            );
        }
        let characters = width.saturating_sub(12) / (8 * style.font_scale);
        // Too narrow for the whole word: the shared fitter keeps what fits
        // and marks the cut. With room for a single cell only, the initial
        // is the least misleading caption (the accessible name stays full).
        let caption = if characters >= 2 {
            fit_cells(text, characters, style)
        } else {
            text.chars().next().map(String::from).unwrap_or_default()
        };
        draw_rice_text(
            canvas,
            size.0,
            size.1,
            x + 6,
            y + height.saturating_sub(8 * style.font_scale) / 2,
            &caption,
            if luna_columns {
                0xffff_ffff
            } else {
                foreground
            },
            style,
        );
    }
}

#[derive(Clone, Copy)]
struct MenuControlVisual<'a> {
    status: &'a SystemStatus,
    pending: Option<ControlAction>,
    result: Option<(ControlAction, bool)>,
    worker_ready: bool,
}

/// Verified control presentation never advertises an unavailable backend
/// as a working action. Non-control labels and their hitboxes stay unchanged.
fn menu_control_presentation(
    action: &str,
    label: &str,
    visual: Option<MenuControlVisual<'_>>,
) -> (String, bool) {
    let Some((control, visual)) = ControlAction::from_id(action).zip(visual) else {
        return (label.to_string(), false);
    };
    let feedback = ControlFeedback::snapshot(
        control,
        visual.status,
        visual.pending,
        visual.result,
        visual.worker_ready,
    );
    match feedback {
        ControlFeedback::Ready => (
            format!("{label} ({})", control.state_label(visual.status)),
            false,
        ),
        ControlFeedback::Applying => (ui_language::tf("Wait: {label}", &[&label]), true),
        ControlFeedback::Busy => (ui_language::tf("Busy: {label}", &[&label]), true),
        ControlFeedback::Unavailable => (ui_language::tf("N/A: {label}", &[&label]), true),
        ControlFeedback::Failed => (ui_language::tf("Retry: {label}", &[&label]), false),
    }
}

#[cfg(test)]
fn paint_compact_menu(
    canvas: &mut [u8],
    menu: &recipe::NativeMenu,
    style: &PanelStyle,
    state: &MenuState,
    size: (u32, u32),
) {
    paint_compact_menu_state(canvas, menu, style, state, size, None);
}

fn menu_query_prefix(view: native_menu::View) -> &'static str {
    if view == native_menu::View::Programs {
        ui_language::t("Filter: ")
    } else {
        ui_language::t("Find: ")
    }
}

struct MenuPreeditLine {
    text: String,
    underline: (u32, u32),
    caret: Option<u32>,
}

fn menu_preedit_line(
    state: &MenuState,
    available: u32,
    style: &PanelStyle,
) -> Option<MenuPreeditLine> {
    use unicode_segmentation::UnicodeSegmentation;

    let preedit = state.preedit.as_ref()?;
    let prefix = menu_query_prefix(state.view);
    let remaining = available.saturating_sub(rice_text_width(prefix, style));
    let candidate = fit_rice_text(&preedit.text, remaining, style);
    let committed = fit_rice_text(
        &state.search,
        remaining.saturating_sub(rice_text_width(&candidate, style)),
        style,
    );
    let end_of_committed = prefix.len() + committed.len();
    let text = fit_rice_text(&format!("{prefix}{committed}{candidate}"), available, style);
    let points = text
        .grapheme_indices(true)
        .map(|(index, _)| index)
        .chain(std::iter::once(text.len()))
        .collect::<Vec<_>>();
    let layout = text_render::rice_line_layout(&text, bidi_layout::BaseDirection::Auto, style);
    let position = |cluster: usize| layout.caret_x(cluster).min(available.saturating_sub(1));
    let start = position(
        points
            .partition_point(|&byte| byte <= end_of_committed)
            .saturating_sub(1),
    );
    let end = position(points.len() - 1);
    let caret = preedit.cursor.map(|cursor| {
        let offset = end_of_committed + cursor;
        position(
            points
                .partition_point(|&byte| byte < offset)
                .min(points.len() - 1),
        )
    });
    Some(MenuPreeditLine {
        text,
        underline: (start.min(end), start.max(end)),
        caret,
    })
}

fn paint_menu_preedit(
    canvas: &mut [u8],
    size: (u32, u32),
    origin: (u32, u32),
    color: u32,
    style: &PanelStyle,
    state: &MenuState,
) -> bool {
    let Some(line) = menu_preedit_line(state, size.0.saturating_sub(origin.0 + 4), style) else {
        return false;
    };
    let (x, y) = origin;
    let (width, height) = size;
    let glyph_height = 8 * style.font_scale;
    draw_rice_text(canvas, width, height, x, y, &line.text, color, style);
    let (from, to) = line.underline;
    fill_rect(
        canvas,
        width,
        height,
        x + from,
        y + glyph_height + 1,
        to - from,
        1,
        color,
    );
    if let Some(caret) = line.caret {
        fill_rect(canvas, width, height, x + caret, y, 1, glyph_height, color);
    }
    true
}

fn paint_compact_menu_state(
    canvas: &mut [u8],
    menu: &recipe::NativeMenu,
    style: &PanelStyle,
    state: &MenuState,
    size: (u32, u32),
    visual: Option<MenuControlVisual<'_>>,
) {
    let (width, height) = size;
    let rows = native_menu::compact_visible_actions(size);
    let first = state.first_action_row_for(rows);
    let bg = menu
        .palette
        .map_or(style.background, |item| item.background);
    let fg = menu
        .palette
        .map_or(style.foreground, |item| item.foreground);
    let header = menu.palette.map_or(style.active, |item| item.header);
    let header_fg = menu
        .palette
        .map_or(style.foreground, |item| item.header_foreground);
    let selection = menu.palette.map_or(style.active, |item| item.selection);
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&bg.to_le_bytes());
    }
    fill_rect(canvas, width, height, 0, 0, width, 32, header);
    let heading = match state.view {
        native_menu::View::Groups => menu.title.as_str(),
        native_menu::View::Programs => ui_language::t("All Programs"),
        native_menu::View::Search => ui_language::t("Find applications & actions"),
        native_menu::View::Saved => ui_language::t("Saved actions"),
    };
    let heading_limit =
        width.saturating_sub(native_menu::HEADER_ACTIONS_WIDTH + 8) / (8 * style.font_scale);
    draw_rice_text(
        canvas,
        width,
        height,
        8,
        9,
        &fit_cells(heading, heading_limit, style),
        header_fg,
        style,
    );
    paint_menu_header_controls(canvas, size, style, state, bg, fg, selection, false);
    let groups = menu.groups.len().max(1) as u32;
    for (index, group) in menu.groups.iter().enumerate() {
        let x = index as u32 * width / groups;
        let end = (index as u32 + 1) * width / groups;
        let cell_width = end.saturating_sub(x);
        if state.view == native_menu::View::Groups && state.group == index {
            fill_rect(
                canvas,
                width,
                height,
                x,
                native_menu::COMPACT_TABS_TOP,
                cell_width,
                native_menu::COMPACT_TABS_HEIGHT,
                selection,
            );
        }
        let limit = cell_width.saturating_sub(12) / (8 * style.font_scale);
        draw_rice_text(
            canvas,
            width,
            height,
            x + 6,
            native_menu::COMPACT_TABS_TOP + 10,
            &fit_cells(&group.title, limit, style),
            fg,
            style,
        );
    }
    let actions = state.actions(menu);
    if actions.is_empty() {
        let label = if state.view == native_menu::View::Programs {
            if state.search.is_empty() {
                ui_language::t("No installed apps")
            } else {
                ui_language::t("No matching apps")
            }
        } else if state.view == native_menu::View::Saved {
            ui_language::t("No saved actions")
        } else if state.view == native_menu::View::Search {
            ui_language::t("No matching actions")
        } else {
            ui_language::t("No actions")
        };
        draw_rice_text(
            canvas,
            width,
            height,
            9,
            native_menu::COMPACT_ACTION_TOP + 14,
            label,
            fg,
            style,
        );
    }
    for (row, action) in actions.iter().skip(first).take(rows).enumerate() {
        let index = first + row;
        let y = native_menu::COMPACT_ACTION_TOP + row as u32 * native_menu::COMPACT_ACTION_HEIGHT;
        if index == state.selected {
            fill_rounded_rect(
                canvas,
                width,
                height,
                5,
                y + 2,
                width.saturating_sub(10),
                native_menu::COMPACT_ACTION_HEIGHT - 4,
                style.task_radius,
                selection,
            );
        }
        let logout_disabled = *action == "logout" && !logout_available();
        let (label, control_disabled) = menu_control_presentation(
            action,
            state.visible_label(menu, action, !logout_disabled),
            visual,
        );
        let pending = recipe::START_MENU_ACTIONS.contains(action)
            && !state.action_available(action, logout_available());
        let unavailable = logout_disabled || control_disabled || pending;
        let pinned = state.pins.iter().any(|pin| pin.as_str() == *action);
        let text = format!("{}{}", if pinned { "* " } else { "" }, label);
        let limit = width.saturating_sub(24) / (8 * style.font_scale);
        let color = if unavailable && style.disabled != 0 {
            style.disabled
        } else {
            fg
        };
        draw_rice_text(
            canvas,
            width,
            height,
            12,
            y + (native_menu::COMPACT_ACTION_HEIGHT - 8 * style.font_scale) / 2,
            &fit_cells(&text, limit, style),
            color,
            style,
        );
    }
    // A real footer hit target closes even an empty search or saved view;
    // the counter tells keyboard users when more actions are available.
    let footer_y = height - native_menu::COMPACT_FOOTER_HEIGHT;
    fill_rect(canvas, width, height, 0, footer_y, width, 1, header);
    let footnote = if let Some(notice) = state.notice {
        ui_language::t(notice).to_owned()
    } else if state.view == native_menu::View::Search {
        ui_language::tf("Find: {}", &[&state.search])
    } else if state.view == native_menu::View::Programs && !state.search.is_empty() {
        ui_language::tf("Filter: {}", &[&state.search])
    } else if state.view == native_menu::View::Programs && actions.is_empty() {
        ui_language::t("Esc: back").to_owned()
    } else if actions.is_empty() {
        ui_language::t("Esc: close").to_owned()
    } else if state.view == native_menu::View::Programs {
        format!(
            "{}-{} / {}  Esc: back",
            first + 1,
            (first + rows).min(actions.len()),
            actions.len()
        )
    } else {
        format!(
            "{}-{} / {}  F2 pin  Esc",
            first + 1,
            (first + rows).min(actions.len()),
            actions.len()
        )
    };
    if !paint_menu_preedit(canvas, (width, height), (8, footer_y + 8), fg, style, state) {
        draw_rice_text(
            canvas,
            width,
            height,
            8,
            footer_y + 8,
            &fit_cells(
                &footnote,
                width.saturating_sub(12) / (8 * style.font_scale),
                style,
            ),
            fg,
            style,
        );
    }
}

/// A single persistence boundary for F2 and menu pointer pin/unpin. Never
/// leave an in-memory favorite that failed owner-private storage validation.
fn toggle_menu_pin(state: &mut MenuState, recipe_id: &str, menu: &recipe::NativeMenu) {
    let previous = state.pins.clone();
    if !state.toggle_pin(menu) {
        state.notice = Some("Cannot pin this entry or Pinned list full");
        return;
    }
    let pinned = state.pins.len() > previous.len();
    if let Err(error) = menu_pins::save(recipe_id, menu, &state.pins) {
        eprintln!("RicePlate: cannot save native menu pins: {error}");
        state.pins = previous;
        state.notice = Some("Cannot save pins");
    } else {
        state.notice = Some(if pinned {
            "Action pinned"
        } else {
            "Pin removed"
        });
    }
}

#[cfg(test)]
fn paint_menu(canvas: &mut [u8], menu: &recipe::NativeMenu, style: &PanelStyle, state: &MenuState) {
    paint_menu_state(canvas, menu, style, state, None);
}

fn paint_menu_state(
    canvas: &mut [u8],
    menu: &recipe::NativeMenu,
    style: &PanelStyle,
    state: &MenuState,
    visual: Option<MenuControlVisual<'_>>,
) {
    let width = native_menu::WIDTH;
    let height = native_menu::HEIGHT;
    let bg = menu
        .palette
        .map_or(style.background, |item| item.background);
    let fg = menu
        .palette
        .map_or(style.foreground, |item| item.foreground);
    let header = menu.palette.map_or(style.active, |item| item.header);
    let header_fg = menu
        .palette
        .map_or(style.foreground, |item| item.header_foreground);
    let selection = menu.palette.map_or(style.active, |item| item.selection);
    for pixel in canvas.chunks_exact_mut(4) {
        pixel.copy_from_slice(&bg.to_le_bytes());
    }
    let luna_columns =
        menu.presentation == recipe::MenuPresentation::Columns && menu.palette.is_some();
    if luna_columns {
        menu_chrome::header(canvas, menu.palette.unwrap());
    } else {
        fill_rect(canvas, width, height, 0, 0, width, 38, header);
    }
    // The native X11 Luna menu identifies the logged-in user in its blue
    // account banner. Keep the same hierarchy without reading passwd files
    // or allowing control characters from an untrusted environment variable.
    let heading = if luna_columns {
        std::env::var("USER")
            .ok()
            .map(|value| {
                value
                    .chars()
                    .filter(|ch| ch.is_alphanumeric() || matches!(ch, '_' | '-' | '.'))
                    .take(18)
                    .collect::<String>()
            })
            .filter(|name| !name.is_empty())
            .unwrap_or_else(|| "RiceBowl".to_owned())
    } else {
        menu.title.clone()
    };
    draw_rice_text(
        canvas,
        width,
        height,
        if luna_columns { 43 } else { 16 },
        if style.font_scale == 1 { 15 } else { 11 },
        &fit_cells(
            &heading,
            width.saturating_sub(
                native_menu::HEADER_ACTIONS_WIDTH + if luna_columns { 43 } else { 16 },
            ) / (8 * style.font_scale),
            style,
        ),
        header_fg,
        style,
    );
    paint_menu_header_controls(
        canvas,
        (width, height),
        style,
        state,
        bg,
        fg,
        selection,
        luna_columns,
    );
    let sidebar = menu.presentation == recipe::MenuPresentation::Sidebar;
    let columns = menu.presentation == recipe::MenuPresentation::Columns
        && state.view == native_menu::View::Groups;
    let groups = menu.groups.len().max(1) as u32;
    if columns {
        // Two simultaneous regions: clear, navigable programs on cream and
        // system/session commands on a pale-blue right-hand shelf.
        if luna_columns {
            menu_chrome::shelf(canvas, menu.palette.unwrap());
            if menu.start.is_none() {
                menu_chrome::left_all_programs_rule(canvas);
            }
        } else {
            fill_rect(
                canvas,
                width,
                height,
                native_menu::COLUMNS_SPLIT,
                38,
                width - native_menu::COLUMNS_SPLIT,
                height - 66,
                selection,
            );
            fill_rect(
                canvas,
                width,
                height,
                native_menu::COLUMNS_SPLIT,
                38,
                2,
                height - 66,
                header,
            );
        }
    } else {
        if sidebar {
            fill_rect(
                canvas,
                width,
                height,
                native_menu::SIDEBAR_WIDTH - 2,
                39,
                2,
                height - 67,
                selection,
            );
        }
        for (index, group) in menu.groups.iter().enumerate() {
            let (x, y, section_width, section_height) = if sidebar {
                (
                    0,
                    native_menu::TAB_TOP + index as u32 * native_menu::SIDEBAR_ROW_HEIGHT,
                    native_menu::SIDEBAR_WIDTH - 2,
                    native_menu::SIDEBAR_ROW_HEIGHT,
                )
            } else {
                let x = index as u32 * width / groups;
                (
                    x,
                    native_menu::TAB_TOP,
                    (index as u32 + 1) * width / groups - x,
                    native_menu::TAB_HEIGHT,
                )
            };
            if state.view == native_menu::View::Groups && state.group == index {
                fill_rect(
                    canvas,
                    width,
                    height,
                    x,
                    y,
                    section_width,
                    section_height,
                    selection,
                );
            }
            let available = section_width.saturating_sub(16) / (8 * style.font_scale);
            let label: String = fit_cells(&group.title, available, style);
            draw_rice_text(
                canvas,
                width,
                height,
                x + 8,
                y + section_height.saturating_sub(8 * style.font_scale) / 2,
                &label,
                fg,
                style,
            );
        }
    }
    let content_x = if sidebar {
        native_menu::SIDEBAR_WIDTH + 8
    } else {
        12
    };
    let query_painted =
        paint_menu_preedit(canvas, (width, height), (content_x, 91), fg, style, state);
    if !query_painted && state.view == native_menu::View::Search {
        draw_rice_text(
            canvas,
            width,
            height,
            content_x,
            91,
            &ui_language::tf("Find: {}", &[&state.search]),
            fg,
            style,
        );
    } else if !query_painted && state.view == native_menu::View::Programs {
        draw_rice_text(
            canvas,
            width,
            height,
            content_x,
            91,
            &if state.search.is_empty() {
                ui_language::tf("All Programs ({})", &[&state.apps.len()])
            } else {
                ui_language::tf(
                    "Matches: {}  {}",
                    &[
                        &state.actions(menu).len(),
                        &state.search.chars().take(16).collect::<String>(),
                    ],
                )
            },
            fg,
            style,
        );
    } else if state.view == native_menu::View::Saved {
        draw_rice_text(
            canvas,
            width,
            height,
            content_x,
            91,
            &ui_language::tf("Saved actions: {}", &[&state.actions(menu).len()]),
            fg,
            style,
        );
    }
    if let Some(sections) = state.composed_sections(menu) {
        let mut right_group_seen = false;
        let start = columns && menu.start.is_some();
        if start {
            // XP etched rule above the real All Programs tile.
            menu_chrome::left_rule(canvas, native_menu::START_ALL_PROGRAMS_Y - 4);
        }
        for section in sections {
            if start {
                // v13 Start: no painted headings (titles stay AT-SPI names);
                // `top` is the separator line between consecutive blocks.
                if section.x >= native_menu::COLUMNS_SPLIT {
                    if right_group_seen {
                        menu_chrome::system_group_rule(canvas, section.top);
                    }
                    right_group_seen = true;
                } else if section.kind == recipe::MenuContentKind::Frequent
                    && section
                        .items
                        .first()
                        .is_some_and(|tile| tile.y > section.top + 1)
                {
                    menu_chrome::left_rule(canvas, section.top);
                }
            } else if luna_columns && columns && section.x >= native_menu::COLUMNS_SPLIT {
                if right_group_seen {
                    let dense = section.items.first().is_some_and(|tile| {
                        tile.height <= native_menu::COLUMNS_RIGHT_DENSE_ROW_HEIGHT
                    });
                    menu_chrome::system_group_rule(
                        canvas,
                        section.top.saturating_sub(if dense { 0 } else { 4 }),
                    );
                }
                right_group_seen = true;
            }
            // XP's frequent-program pane has no stacked section headings:
            // the white list begins directly below the account banner.
            // Other recipes and the blue system shelf retain their labels.
            if !(start || luna_columns && columns && section.x < native_menu::COLUMNS_SPLIT) {
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    section.x + 2,
                    section.top + 3,
                    section.title,
                    fg,
                    style,
                );
            }
            if section.items.is_empty() {
                let empty = match section.kind {
                    recipe::MenuContentKind::Favorites => ui_language::t("No favorites yet"),
                    recipe::MenuContentKind::AppsList | recipe::MenuContentKind::AppsGrid => {
                        ui_language::t("No installed apps")
                    }
                    recipe::MenuContentKind::Actions => ui_language::t("No actions"),
                    recipe::MenuContentKind::Pinned => ui_language::t("No pinned items"),
                    recipe::MenuContentKind::Frequent => ui_language::t("No programs yet"),
                };
                draw_rice_text(
                    canvas,
                    width,
                    height,
                    content_x + 5,
                    section.top + 28,
                    empty,
                    fg,
                    style,
                );
            }
            for tile in section.items {
                if tile.index == state.selected {
                    fill_rounded_rect(
                        canvas,
                        width,
                        height,
                        tile.x + 2,
                        tile.y + 2,
                        tile.width.saturating_sub(4),
                        tile.height.saturating_sub(4),
                        style.task_radius,
                        if columns { header } else { selection },
                    );
                }
                let (label, disabled_control) = menu_control_presentation(
                    tile.action,
                    state.visible_label(menu, tile.action, logout_available()),
                    visual,
                );
                let pending = recipe::START_MENU_ACTIONS.contains(&tile.action)
                    && !state.action_available(tile.action, logout_available());
                let tile_fg = if (disabled_control || pending) && style.disabled != 0 {
                    style.disabled
                } else if columns && tile.index == state.selected {
                    header_fg
                } else {
                    fg
                };
                let pinned = state.pins.iter().any(|pin| pin.as_str() == tile.action);
                if luna_columns && columns && !tile.grid {
                    let icon_y = if tile.height == native_menu::COLUMNS_RIGHT_XP_PARITY_ROW_HEIGHT {
                        tile.y + 2
                    } else if tile.height == native_menu::COLUMNS_RIGHT_DENSE_ROW_HEIGHT {
                        tile.y + 4
                    } else {
                        tile.y + 9
                    };
                    menu_chrome::action_icon(
                        canvas,
                        tile.x + 6,
                        icon_y,
                        tile.action,
                        tile.index == state.selected,
                    );
                    if tile.action == "applications" {
                        // Green XP-inspired glyph over the *real* All Programs
                        // action, not a duplicate or nonfunctional control.
                        menu_chrome::all_programs_chevron(
                            canvas,
                            tile.x + tile.width - 21,
                            tile.y + 7,
                            tile.index == state.selected,
                        );
                    }
                }
                if tile.grid {
                    // A compact letter tile, not a promise of themed app icons.
                    let initial: String =
                        label.chars().next().unwrap_or('?').to_uppercase().collect();
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        tile.x + 9,
                        tile.y + 9,
                        &initial,
                        tile_fg,
                        style,
                    );
                    let short: String = fit_cells(&label, 9, style);
                    draw_rice_text(
                        canvas,
                        width,
                        height,
                        tile.x + 9,
                        tile.y + 27,
                        &short,
                        tile_fg,
                        style,
                    );
                } else {
                    let text_inset = if luna_columns && columns { 25 } else { 10 };
                    let cap = (tile.width.saturating_sub(text_inset + 10) / (8 * style.font_scale))
                        as usize;
                    let prefix = if pinned { "* " } else { "" };
                    let short: String = if luna_columns && columns {
                        fit_rice_text(
                            &format!("{prefix}{label}"),
                            tile.width.saturating_sub(text_inset + 11),
                            style,
                        )
                    } else {
                        format!(
                            "{prefix}{}",
                            fit_cells(&label, cap.saturating_sub(prefix.len()) as u32, style)
                        )
                    };
                    let text_y = if luna_columns
                        && columns
                        && tile.height == native_menu::COLUMNS_RIGHT_XP_PARITY_ROW_HEIGHT
                    {
                        tile.y + (18_u32.saturating_sub(8 * style.font_scale)) / 2
                    } else if luna_columns
                        && columns
                        && tile.height == native_menu::COLUMNS_RIGHT_DENSE_ROW_HEIGHT
                    {
                        tile.y + 8
                    } else {
                        tile.y + 12
                    };
                    // An RTL app/action name aligns to the tile's trailing
                    // edge; its logical-end ellipsis then paints at the left.
                    text_render::draw_rice_text_in(
                        canvas,
                        width,
                        height,
                        (
                            tile.x + text_inset,
                            (tile.x + tile.width).saturating_sub(11),
                        ),
                        text_y,
                        &short,
                        text_render::label_direction(&label),
                        tile_fg,
                        style,
                    );
                }
            }
        }
    } else {
        let actions = state.actions(menu);
        if actions.is_empty() {
            draw_rice_text(
                canvas,
                width,
                height,
                content_x,
                135,
                if state.view == native_menu::View::Programs {
                    if state.search.is_empty() {
                        ui_language::t("No installed apps")
                    } else {
                        ui_language::t("No matching apps")
                    }
                } else if state.view == native_menu::View::Saved {
                    ui_language::t("No saved actions")
                } else {
                    ui_language::t("No matching actions")
                },
                fg,
                style,
            );
        } else {
            for (row, action) in actions
                .into_iter()
                .skip(state.first_action_row())
                .take(native_menu::VISIBLE_ACTIONS)
                .enumerate()
            {
                let action_index = state.first_action_row() + row;
                let top = native_menu::ACTION_TOP + row as u32 * native_menu::ACTION_HEIGHT;
                let action_x = if sidebar {
                    native_menu::SIDEBAR_WIDTH + 4
                } else {
                    8
                };
                if action_index == state.selected {
                    fill_rounded_rect(
                        canvas,
                        width,
                        height,
                        action_x,
                        top + 2,
                        width - action_x - 8,
                        native_menu::ACTION_HEIGHT - 4,
                        style.task_radius,
                        selection,
                    );
                }
                let pending = recipe::START_MENU_ACTIONS.contains(&action)
                    && !state.action_available(action, logout_available());
                let base_label = if action == "logout" && !logout_available() {
                    Cow::Borrowed(ui_language::t("Log out (unavailable)"))
                } else if pending {
                    Cow::Owned(format!("{} (unavailable)", state.label(action)))
                } else {
                    Cow::Borrowed(state.label(action))
                };
                let (label, disabled_control) =
                    menu_control_presentation(action, &base_label, visual);
                let pinned = state.pins.iter().any(|pin| pin.as_str() == action);
                let max_chars = (if sidebar {
                    if pinned {
                        19
                    } else {
                        21
                    }
                } else if pinned {
                    33
                } else {
                    35
                }) / style.font_scale as usize;
                let short_label: String = fit_cells(&label, max_chars as u32, style);
                text_render::draw_rice_text_in(
                    canvas,
                    width,
                    height,
                    (action_x + 12, width.saturating_sub(20)),
                    top + if style.font_scale == 1 {
                        16
                    } else {
                        native_menu::ACTION_HEIGHT.saturating_sub(8 * style.font_scale) / 2
                    },
                    &format!("{}{}", if pinned { "* " } else { "" }, short_label),
                    text_render::label_direction(&label),
                    if (label.contains("(unavailable)") || disabled_control) && style.disabled != 0
                    {
                        style.disabled
                    } else {
                        fg
                    },
                    style,
                );
            }
        }
    }
    if luna_columns && menu.start.is_some() {
        menu_chrome::start_footer(
            canvas,
            menu.palette.unwrap(),
            state.footer_hover,
            logout_available(),
        );
    } else if luna_columns {
        menu_chrome::footer(
            canvas,
            menu.palette.unwrap(),
            state.footer_hover,
            logout_available(),
        );
    } else if columns {
        fill_rect(canvas, width, height, 0, height - 28, width, 28, header);
    }
    if luna_columns {
        // Three original XP-style footer buttons, all backed by fixed native
        // actions. Avoid painting the legacy shortcut hint under real controls.
        let caption = |x: u32, value: &str, color: u32, canvas: &mut [u8]| {
            draw_rice_text(canvas, width, height, x, height - 16, value, color, style);
        };
        caption(31, ui_language::t("Lock"), header_fg, canvas);
        let logout_fg = if logout_available() {
            header_fg
        } else {
            0xffb9_c9e0
        };
        if menu.start.is_some() {
            // XP footer wording (LX3); each opens a confirmation dialog.
            caption(109, ui_language::t("Log Off"), logout_fg, canvas);
            caption(196, ui_language::t("Turn Off Computer"), header_fg, canvas);
        } else {
            caption(109, ui_language::t("Log off"), logout_fg, canvas);
            caption(261, ui_language::t("Close"), header_fg, canvas);
        }
        // Moving real controls into the footer must not silently remove the
        // action feedback / keyboard discovery it previously provided. The
        // left shelf has a free strip above its first action; bound text to
        // the pane so it cannot paint across the system column.
        let status = ui_language::t(state.notice.unwrap_or(match state.view {
            native_menu::View::Programs => ui_language::t("Enter open  Esc back"),
            native_menu::View::Search => ui_language::t("Find  F2 Pin"),
            native_menu::View::Saved => "F2 Remove  F3 Back",
            native_menu::View::Groups => "F2 Pin  F3 Saved",
        }));
        let page = state
            .page_status(menu, native_menu::VISIBLE_ACTIONS)
            .map(|(start, end, total)| format!("{start}-{end}/{total}"));
        // The v13 footer has no free gap (Turn Off Computer fills it), so
        // its range indicator joins the status strip instead.
        let start_page = page.as_ref().filter(|_| menu.start.is_some());
        if state.view != native_menu::View::Groups || state.notice.is_some() || start_page.is_some()
        {
            let available_chars = (native_menu::COLUMNS_SPLIT.saturating_sub(20)
                / (8 * style.font_scale.max(1))) as usize;
            let status = match start_page {
                Some(page) => Cow::Owned(format!("{status}  {page}")),
                None => Cow::Borrowed(status),
            };
            draw_rice_text(
                canvas,
                width,
                height,
                12,
                47,
                &fit_cells(&status, available_chars as u32, style),
                fg,
                style,
            );
        }
        // Keep the genuine range indicator visible on long search pages.
        if let Some(page) = page.filter(|_| menu.start.is_none()) {
            caption(190, &page, header_fg, canvas);
        }
        return;
    }
    // On a long list the visible row range must be discoverable without a
    // keyboard shortcut. Keep the counter right-aligned and bound the hint so
    // it never paints under the counter at either supported font scale.
    let page = state
        .page_status(menu, native_menu::VISIBLE_ACTIONS)
        .map(|(first, last, total)| format!("{first}-{last}/{total}"));
    let hint = ui_language::t(state.notice.unwrap_or(
        if state.view == native_menu::View::Programs {
            ui_language::t("Enter: open  Esc: back")
        } else if page.is_some() {
            "Find  Right/F2 Pin"
        } else {
            "Find  Right/F2 Pin  F3 Saved"
        },
    ));
    let glyph_width = 8 * style.font_scale;
    let hint_limit = if luna_columns {
        (width.saturating_sub(90) / glyph_width).min(28)
    } else if let Some(counter) = page.as_ref() {
        width.saturating_sub(28 + counter.chars().count() as u32 * glyph_width) / glyph_width
    } else {
        width / glyph_width
    };
    draw_rice_text(
        canvas,
        width,
        height,
        12,
        height - 16,
        &fit_cells(hint, hint_limit, style),
        if columns { header_fg } else { fg },
        style,
    );
    if let Some(counter) = page {
        let right = width.saturating_sub(
            (if luna_columns { 83 } else { 12 }) + counter.chars().count() as u32 * glyph_width,
        );
        draw_rice_text(
            canvas,
            width,
            height,
            right,
            height - 16,
            &counter,
            fg,
            style,
        );
    }
    if luna_columns {
        draw_rice_text(
            canvas,
            width,
            height,
            width - 62,
            height - 16,
            ui_language::t("Close"),
            header_fg,
            style,
        );
    }
}

// Keep Run text hit-testing pixel-aligned with its actual painter, including
// the selected private proportional font rather than assuming 8px cells.
fn luna_dialog_text_width(style: &PanelStyle, text: &str) -> u32 {
    style
        .native_art
        .as_ref()
        .and_then(|art| art.font.as_ref())
        .map_or_else(
            || text_pixel_width(text, style.font_scale.max(1)),
            |font| font.measure_text(text),
        )
}

/// The painted line geometry of the Run/Rename field: identical glyph
/// advances, run order and paragraph direction as `draw_rice_text_dir`.
fn luna_dialog_layout(
    style: &PanelStyle,
    text: &str,
    base: bidi_layout::BaseDirection,
) -> bidi_layout::LineLayout {
    text_render::rice_line_layout(text, base, style)
}

fn luna_dialog_primary_label(kind: luna_dialog::Kind) -> &'static str {
    match kind {
        luna_dialog::Kind::Run => "OK",
        luna_dialog::Kind::Help => ui_language::t("Close"),
        luna_dialog::Kind::FileRename => ui_language::t("Rename"),
        luna_dialog::Kind::FileTrash => ui_language::t("Trash"),
        luna_dialog::Kind::TurnOff | luna_dialog::Kind::LogOff | luna_dialog::Kind::CloseApps => {
            ui_language::t("Cancel")
        }
    }
}

/// Original XP-style session dialog: dark blue title and button bands, a
/// lighter blue body and three (or one) large hand-painted buttons. No
/// Microsoft artwork. Disabled buttons are grey and say why below.
fn paint_session_dialog(canvas: &mut [u8], style: &PanelStyle, state: &luna_dialog::State) {
    use luna_dialog::{Avail, Choice, Hit};
    let (w, h) = (luna_dialog::WIDTH, luna_dialog::HEIGHT);
    canvas.fill(0);
    fill_rect(canvas, w, h, 0, 0, w, h, 0xff00_2a8c);
    fill_rect(canvas, w, h, 0, 42, w, 132, 0xff5a_7edc);
    fill_rect(canvas, w, h, 0, 42, w, 2, 0xffd8_a530);
    fill_rect(canvas, w, h, 0, 172, w, 2, 0xff8c_a9ee);
    draw_rice_text(
        canvas,
        w,
        h,
        18,
        15,
        match state.kind {
            luna_dialog::Kind::TurnOff => ui_language::t("Turn off computer"),
            luna_dialog::Kind::CloseApps => ui_language::t("Waiting for programs"),
            _ => ui_language::t("Log Off RiceBowl"),
        },
        0xffff_ffff,
        style,
    );
    fill_rounded_rect(canvas, w, h, 414, 9, 24, 23, 3, 0xffd8_4039);
    draw_rice_text(canvas, w, h, 422, 16, "x", 0xffff_ffff, style);
    let choices = state.choices();
    if state.kind == luna_dialog::Kind::CloseApps {
        // P0-4: the programs that did not close when asked, as a plain list.
        draw_rice_text(
            canvas,
            w,
            h,
            18,
            56,
            ui_language::t("Waiting for:"),
            0xffff_ffff,
            style,
        );
        let lines = window_close::dialog_lines(&state.waiting);
        for (row, line) in lines.iter().enumerate() {
            draw_rice_text(
                canvas,
                w,
                h,
                34,
                76 + 20 * row as u32,
                line,
                0xffe8_eefc,
                style,
            );
        }
        let shade = if state.hover == Some(Hit::Choice(0)) {
            0xffff_fdf2
        } else {
            0xfff1_eee2
        };
        let end_x = luna_dialog::END_NOW_X as u32;
        if state.focus == 0 {
            fill_rounded_rect(canvas, w, h, end_x - 3, 185, 88, 36, 4, 0xffff_ffff);
        }
        fill_rounded_rect(canvas, w, h, end_x, 188, 82, 30, 3, 0xff00_3c74);
        fill_rounded_rect(canvas, w, h, end_x + 1, 189, 80, 28, 3, shade);
        draw_rice_text(
            canvas,
            w,
            h,
            end_x + 12,
            198,
            ui_language::t("End Now"),
            0xff10_2849,
            style,
        );
    }
    for (index, &choice) in choices.iter().enumerate() {
        if choice == Choice::Cancel || state.kind == luna_dialog::Kind::CloseApps {
            continue;
        }
        let avail = state.availability(choice);
        let usable = avail.usable();
        let center = luna_dialog::choice_center(state.kind, index);
        let (x, y) = (center - 24, 70);
        let tint = match choice {
            _ if !usable => 0xff8d_9bb5,
            Choice::StandBy | Choice::LogOff => 0xffe3_a01a,
            Choice::TurnOff => 0xffd2_4a26,
            _ => 0xff3a_a038,
        };
        let hovered = state.hover == Some(Hit::Choice(index as u8)) && usable;
        if state.focus == index {
            fill_rounded_rect(canvas, w, h, x - 4, y - 4, 56, 56, 12, 0xffff_ffff);
        }
        fill_rounded_rect(canvas, w, h, x - 1, y - 1, 50, 50, 10, 0xff1b_3f8f);
        fill_rounded_rect(
            canvas,
            w,
            h,
            x,
            y,
            48,
            48,
            9,
            if hovered {
                menu_chrome::blend(tint, 0xffff_ffff, 70)
            } else {
                tint
            },
        );
        fill_rect(
            canvas,
            w,
            h,
            x + 6,
            y + 3,
            36,
            2,
            menu_chrome::blend(tint, 0xffff_ffff, 140),
        );
        // Simple original glyphs: power ring + bar, restart arrow, key.
        let ink = if usable { 0xffff_ffff } else { 0xffd6_dcea };
        match choice {
            Choice::LogOff => {
                fill_rounded_rect(canvas, w, h, x + 10, y + 14, 16, 16, 8, ink);
                fill_rounded_rect(canvas, w, h, x + 14, y + 18, 8, 8, 4, tint);
                fill_rect(canvas, w, h, x + 25, y + 21, 14, 3, ink);
                fill_rect(canvas, w, h, x + 33, y + 24, 3, 6, ink);
            }
            Choice::Restart => {
                fill_rounded_rect(canvas, w, h, x + 11, y + 11, 26, 26, 13, ink);
                fill_rounded_rect(canvas, w, h, x + 15, y + 15, 18, 18, 9, tint);
                fill_rect(canvas, w, h, x + 24, y + 9, 12, 10, tint);
                fill_rect(canvas, w, h, x + 27, y + 9, 9, 3, ink);
                fill_rect(canvas, w, h, x + 33, y + 9, 3, 9, ink);
            }
            _ => {
                fill_rounded_rect(canvas, w, h, x + 11, y + 12, 26, 26, 13, ink);
                fill_rounded_rect(canvas, w, h, x + 15, y + 16, 18, 18, 9, tint);
                fill_rect(canvas, w, h, x + 20, y + 8, 8, 14, tint);
                fill_rect(canvas, w, h, x + 22, y + 8, 4, 16, ink);
            }
        }
        let label = choice.label();
        let label_width = luna_dialog_text_width(style, label);
        draw_rice_text(
            canvas,
            w,
            h,
            center.saturating_sub(label_width / 2),
            128,
            label,
            if usable { 0xffff_ffff } else { 0xffc9_d4ea },
            style,
        );
    }
    let status = state.session_status();
    let error = state
        .notice
        .is_some_and(|notice| notice != luna_dialog::BUSY_NOTICE)
        || matches!(
            choices
                .get(state.focus)
                .map(|choice| state.availability(*choice)),
            Some(Avail::Disabled(_))
        );
    draw_rice_text(
        canvas,
        w,
        h,
        18,
        152,
        &status.chars().take(56).collect::<String>(),
        if error { 0xffff_e27a } else { 0xffe8_eefc },
        style,
    );
    let cancel = choices.len() - 1;
    let shade = if state.pressed == Some(Hit::Cancel) {
        0xffc9_c4b0
    } else if state.hover == Some(Hit::Cancel) {
        0xffff_fdf2
    } else {
        0xfff1_eee2
    };
    if state.focus == cancel {
        fill_rounded_rect(canvas, w, h, 343, 185, 84, 36, 4, 0xffff_ffff);
    }
    fill_rounded_rect(canvas, w, h, 346, 188, 78, 30, 3, 0xff00_3c74);
    fill_rounded_rect(canvas, w, h, 347, 189, 76, 28, 3, shade);
    draw_rice_text(
        canvas,
        w,
        h,
        358,
        198,
        ui_language::t("Cancel"),
        0xff10_2849,
        style,
    );
}

fn paint_luna_dialog(canvas: &mut [u8], style: &PanelStyle, state: &luna_dialog::State) {
    if state.is_session() {
        paint_session_dialog(canvas, style, state);
        return;
    }
    let (w, h) = (luna_dialog::WIDTH, luna_dialog::HEIGHT);
    canvas.fill(0);
    fill_rect(canvas, w, h, 0, 0, w, h, 0xff1a_439c);
    fill_rect(canvas, w, h, 3, 3, w - 6, h - 6, 0xfff6_f3e9);
    fill_rect(canvas, w, h, 4, 4, w - 8, 34, 0xff1c_57c3);
    // Authentic-ish blue caption and a distinct red close glyph, all original.
    draw_rice_text(
        canvas,
        w,
        h,
        15,
        14,
        match state.kind {
            luna_dialog::Kind::Run => ui_language::t("Run"),
            luna_dialog::Kind::Help => ui_language::t("Help and Support"),
            luna_dialog::Kind::FileRename => ui_language::t("Rename File"),
            luna_dialog::Kind::FileTrash => ui_language::t("Move to Recycle Bin"),
            luna_dialog::Kind::TurnOff
            | luna_dialog::Kind::LogOff
            | luna_dialog::Kind::CloseApps => "",
        },
        0xffff_ffff,
        style,
    );
    fill_rounded_rect(canvas, w, h, 414, 9, 24, 23, 3, 0xffd8_4039);
    draw_rice_text(canvas, w, h, 422, 16, "x", 0xffff_ffff, style);

    match state.kind {
        luna_dialog::Kind::Run | luna_dialog::Kind::FileRename => {
            if state.kind == luna_dialog::Kind::Run {
                fill_rounded_rect(canvas, w, h, 25, 67, 67, 73, 8, 0xff2b_64ae);
                fill_rect(canvas, w, h, 38, 81, 41, 33, 0xffe2_f5ff);
                fill_rect(canvas, w, h, 44, 87, 29, 21, 0xff8a_d6ec);
                fill_rect(canvas, w, h, 50, 116, 17, 7, 0xffab_c6d7);
            }
            draw_rice_text(
                canvas,
                w,
                h,
                118,
                68,
                if state.kind == luna_dialog::Kind::Run {
                    ui_language::t("Type a program name, or a folder or document path,")
                } else {
                    ui_language::t("Edit the file name below.")
                },
                0xff17_315c,
                style,
            );
            draw_rice_text(
                canvas,
                w,
                h,
                118,
                87,
                if state.kind == luna_dialog::Kind::Run {
                    ui_language::t("and RiceBowl will open it for you.")
                } else {
                    ui_language::t("Existing files are protected.")
                },
                0xff4d_6284,
                style,
            );
            draw_rice_text(
                canvas,
                w,
                h,
                118,
                104,
                if state.kind == luna_dialog::Kind::Run {
                    ui_language::t("Open:")
                } else {
                    ui_language::t("Name:")
                },
                0xff17_315c,
                style,
            );
            fill_rect(canvas, w, h, 118, 111, 306, 32, 0xff75_879f);
            fill_rect(canvas, w, h, 120, 113, 302, 28, 0xffff_ffff);
            // Use the same font advances as actual glyph drawing: a
            // proportional selected font must not misplace the caret.
            // One layout (font advances, BiDi order, paragraph direction)
            // drives the painted text, its RTL right alignment, the caret,
            // the selection rectangles and the preedit underline.
            let view = state.view(
                282,
                |value| luna_dialog_text_width(style, value),
                |text, base| luna_dialog_layout(style, text, base),
            );
            for (left, right) in state.selection_pixels(
                282,
                |value| luna_dialog_text_width(style, value),
                |text, base| luna_dialog_layout(style, text, base),
            ) {
                if right > left {
                    // Pale selection remains legible with the ordinary
                    // dark ink, without changing the existing glyph raster.
                    fill_rect(canvas, w, h, 128 + left, 118, right - left, 20, 0xffa9_d0fa);
                }
            }
            text_render::draw_rice_text_dir(
                canvas,
                w,
                h,
                128 + view.text_x,
                122,
                &view.text,
                view.base,
                0xff10_2849,
                style,
            );
            for &(a, b) in &view.underline {
                // Underline only live, noncommitted preedit; not stored in the
                // command buffer, and never painted after a focus teardown.
                fill_rect(canvas, w, h, 128 + a, 138, (b - a).max(1), 1, 0xff19_61bb);
            }
            fill_rect(canvas, w, h, 128 + view.caret_x, 120, 2, 16, 0xff10_2849);
            // P2-3: a hovered, disabled Browse... explains itself.
            let browse_reason = (state.hover == Some(luna_dialog::Hit::Browse))
                .then(|| state.browse_reason())
                .flatten();
            let notice = ui_language::t(state.notice.or(browse_reason).unwrap_or(
                if state.kind == luna_dialog::Kind::Run {
                    ui_language::t("Up/Down recalls earlier entries; no shell is used.")
                } else {
                    ui_language::t("Rename stays within the Desktop; no overwrite.")
                },
            ));
            draw_rice_text(
                canvas,
                w,
                h,
                22,
                163,
                &notice.chars().take(50).collect::<String>(),
                if state.notice.is_some() || browse_reason.is_some() {
                    0xffb2_302e
                } else {
                    0xff4d_6284
                },
                style,
            );
        }
        luna_dialog::Kind::FileTrash => {
            draw_rice_text(
                canvas,
                w,
                h,
                25,
                72,
                ui_language::t("Move this item to the Recycle Bin?"),
                0xff17_315c,
                style,
            );
            let label: String = state.input.chars().take(48).collect();
            draw_rice_text(canvas, w, h, 25, 104, &label, 0xff17_315c, style);
            draw_rice_text(
                canvas,
                w,
                h,
                25,
                136,
                ui_language::t(
                    state
                        .notice
                        .unwrap_or("Gio manages Trash. Cancel leaves the item intact."),
                ),
                if state.notice.is_some() {
                    0xffb2_302e
                } else {
                    0xff4d_6284
                },
                style,
            );
        }
        luna_dialog::Kind::TurnOff | luna_dialog::Kind::LogOff | luna_dialog::Kind::CloseApps => {}
        luna_dialog::Kind::Help => {
            for (line, text) in [
                ui_language::t("Start menu: All Programs lists installed apps."),
                ui_language::t("Find searches real desktop entries and actions."),
                ui_language::t("F2 pins an action; F3 opens Saved."),
                ui_language::t("Double-click a shortcut to open it."),
                ui_language::t("Right-click a shortcut for display options."),
                ui_language::t("Run starts typed commands without a shell."),
            ]
            .iter()
            .enumerate()
            {
                draw_rice_text(
                    canvas,
                    w,
                    h,
                    23,
                    54 + line as u32 * 22,
                    text,
                    0xff17_315c,
                    style,
                );
            }
        }
    }
    if state.kind == luna_dialog::Kind::Run {
        // P2-3: Browse... is drawn greyed (never fake) without a chooser.
        let x = luna_dialog::BROWSE_X as u32;
        let label = ui_language::t("Browse...");
        let usable = state.browse_reason().is_none();
        let shade = if !usable {
            0xff8d_9bb5
        } else if state.pressed == Some(luna_dialog::Hit::Browse) {
            0xff1e_4d9a
        } else if state.hover == Some(luna_dialog::Hit::Browse) {
            0xff4e_8ddd
        } else {
            0xff37_6bbd
        };
        fill_rounded_rect(canvas, w, h, x, 188, 78, 30, 3, shade);
        fill_rect(canvas, w, h, x + 3, 190, 72, 1, 0xffc3_dffb);
        draw_rice_text(
            canvas,
            w,
            h,
            x + 78_u32.saturating_sub(luna_dialog_text_width(style, label)) / 2,
            198,
            label,
            if usable { 0xffff_ffff } else { 0xffe8_eefc },
            style,
        );
    }
    let primary = luna_dialog_primary_label(state.kind);
    for (x, label, hit) in [
        (260, primary, luna_dialog::Hit::Accept),
        (346, ui_language::t("Cancel"), luna_dialog::Hit::Cancel),
    ] {
        if state.kind == luna_dialog::Kind::Help && hit == luna_dialog::Hit::Cancel {
            continue;
        }
        let shade = if state.pressed == Some(hit) {
            0xff1e_4d9a
        } else if state.hover == Some(hit) {
            0xff4e_8ddd
        } else {
            0xff37_6bbd
        };
        fill_rounded_rect(canvas, w, h, x, 188, 78, 30, 3, shade);
        fill_rect(canvas, w, h, x + 3, 190, 72, 1, 0xffc3_dffb);
        draw_rice_text(
            canvas,
            w,
            h,
            x + 78_u32.saturating_sub(luna_dialog_text_width(style, label)) / 2,
            198,
            label,
            0xffff_ffff,
            style,
        );
    }
}

fn paint_task_menu(
    canvas: &mut [u8],
    style: &PanelStyle,
    state: task_menu::WindowState,
    selected: usize,
    hovered: Option<usize>,
) {
    // P2-4: the shared XP menu painter (frame, shadow, icons, mnemonics).
    let (w, h) = (task_menu::WIDTH, task_menu::HEIGHT);
    canvas.fill(0);
    xp_menu::frame(
        canvas,
        w,
        h,
        0,
        0,
        task_menu::BODY_WIDTH,
        task_menu::BODY_HEIGHT,
    );
    xp_menu::separator(
        canvas,
        w,
        h,
        0,
        task_menu::row_y(task_menu::SEPARATOR_BEFORE) - xp_menu::SEPARATOR,
        task_menu::BODY_WIDTH,
    );
    for (row, item) in task_menu::items().into_iter().enumerate() {
        let y = task_menu::row_y(row);
        let usable = task_menu::enabled(item, state);
        let active = usable && (selected == row || hovered == Some(row));
        if active {
            xp_menu::highlight(canvas, w, h, 0, y, task_menu::BODY_WIDTH);
        }
        let ink = xp_menu::ink(active, usable);
        xp_menu::glyph(
            canvas,
            w,
            h,
            xp_menu::ICON_X + 2,
            y + (xp_menu::ROW - 9) / 2,
            item.glyph(),
            ink,
        );
        paint_xp_menu_label(canvas, w, h, 0, y, item.marked_label(), ink, style);
    }
}

/// One XP menu label at row top `y`: plain text plus the mnemonic underline.
#[allow(clippy::too_many_arguments)]
fn paint_xp_menu_label(
    canvas: &mut [u8],
    w: u32,
    h: u32,
    x: u32,
    y: u32,
    marked: &str,
    color: u32,
    style: &PanelStyle,
) {
    let (plain, mnemonic) = xp_menu::split_mnemonic(marked);
    let glyph_h = 8 * style.font_scale;
    let text_y = y + xp_menu::ROW.saturating_sub(glyph_h) / 2;
    let text_x = x + xp_menu::TEXT_X;
    draw_rice_text(canvas, w, h, text_x, text_y, &plain, color, style);
    if let Some(index) = mnemonic {
        let prefix: String = plain.chars().take(index).collect();
        let letter: String = plain.chars().skip(index).take(1).collect();
        xp_menu::underline(
            canvas,
            w,
            h,
            text_x,
            text_y + glyph_h,
            luna_dialog_text_width(style, &prefix),
            luna_dialog_text_width(style, &letter),
            color,
        );
    }
}

fn paint_file_context(canvas: &mut [u8], style: &PanelStyle, menu: &FileContextVisual) {
    let (w, h) = (desktop_file_menu::WIDTH, desktop_file_menu::HEIGHT);
    let bw = desktop_file_menu::BODY_WIDTH;
    canvas.fill(0);
    if let Some(properties) = menu.properties.as_ref() {
        xp_menu::frame(canvas, w, h, 0, 0, bw, h - xp_menu::SHADOW);
        draw_rice_text(
            canvas,
            w,
            h,
            10,
            8,
            ui_language::t("File Properties"),
            0xff00_3c74,
            style,
        );
        xp_menu::separator(canvas, w, h, 0, 22, bw);
        let name: String = properties.name.to_string_lossy().chars().take(26).collect();
        let kind = match properties.kind {
            desktop_layout::inventory::Kind::File => ui_language::t("File"),
            desktop_layout::inventory::Kind::Directory => ui_language::t("Folder"),
            desktop_layout::inventory::Kind::DesktopFile => ui_language::t("Launcher (inert)"),
            desktop_layout::inventory::Kind::Symlink => ui_language::t("Symbolic link (inert)"),
        };
        for (index, line) in [
            ui_language::tf("Name: {name}", &[&name]),
            ui_language::tf("Type: {kind}", &[&kind]),
            ui_language::tf("Size: {} bytes", &[&properties.size]),
            ui_language::tf("Owner: UID {}", &[&properties.owner_uid]),
            ui_language::tf("Mode: {}", &[&format!("{:o}", properties.mode & 0o7777)]),
        ]
        .iter()
        .enumerate()
        {
            draw_rice_text(
                canvas,
                w,
                h,
                10,
                34 + index as u32 * 21,
                line,
                xp_menu::INK,
                style,
            );
        }
        xp_menu::separator(
            canvas,
            w,
            h,
            0,
            desktop_file_menu::BACK_ROW - xp_menu::SEPARATOR,
            bw,
        );
        if menu.back_hovered {
            xp_menu::highlight(canvas, w, h, 0, desktop_file_menu::BACK_ROW, bw);
        }
        let back_ink = xp_menu::ink(menu.back_hovered, true);
        draw_rice_text(
            canvas,
            w,
            h,
            xp_menu::TEXT_X,
            desktop_file_menu::BACK_ROW + (xp_menu::ROW.saturating_sub(8 * style.font_scale)) / 2,
            ui_language::t("Back"),
            back_ink,
            style,
        );
        return;
    }
    xp_menu::frame(canvas, w, h, 0, 0, bw, desktop_file_menu::BODY_HEIGHT);
    xp_menu::separator(canvas, w, h, 0, desktop_file_menu::separator_y(), bw);
    for item in desktop_file_menu::Item::ALL {
        let y = desktop_file_menu::row(item);
        let enabled = item.enabled(menu.kind);
        let active = (menu.selected == item || menu.hovered == Some(item)) && enabled;
        if active {
            xp_menu::highlight(canvas, w, h, 0, y, bw);
        }
        let ink = xp_menu::ink(active, enabled);
        paint_xp_menu_label(canvas, w, h, 0, y, item.marked_label(), ink, style);
    }
    if let Some(notice) = menu.notice {
        draw_rice_text(
            canvas,
            w,
            h,
            10,
            desktop_file_menu::MENU_HEIGHT + 6,
            ui_language::t(notice),
            0xffb2_302e,
            style,
        );
    }
}

/// Opt-in trace for the desktop-gesture smoke (no user data is logged).
fn trace_desktop(message: std::fmt::Arguments<'_>) {
    if std::env::var("RICEBOWL_DE_TRACE_DESKTOP").as_deref() == Ok("1") {
        eprintln!("RicePlate: desktop {message}");
    }
}

fn new_desktop_canvas(
    layer_shell: &LayerShell,
    compositor: &CompositorState,
    viewporter: Option<&WpViewporter>,
    qh: &QueueHandle<RicePlate>,
    output: Option<wl_output::WlOutput>,
) -> DesktopCanvasLayer {
    let wl_surface = compositor.create_surface(qh);
    let viewport = viewporter.map(|vp| vp.get_viewport(&wl_surface, qh, ()));
    let surface = layer_shell.create_layer_surface(
        qh,
        wl_surface,
        Layer::Bottom,
        Some("riceplate-desktop-canvas"),
        output.as_ref(),
    );
    surface.set_anchor(Anchor::TOP | Anchor::BOTTOM | Anchor::LEFT | Anchor::RIGHT);
    surface.set_size(0, 0);
    surface.set_exclusive_zone(-1);
    surface.set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
    surface.commit();
    DesktopCanvasLayer {
        surface,
        pool: None,
        configured: false,
        bound_output: output,
        size: (0, 0),
        viewport,
    }
}

/// Buffer extent of the empty-desktop canvas: a 1x1 transparent buffer a
/// viewport stretches while idle (no resident pixels), otherwise the
/// `ceil(logical x scale)` buffer of the surface plan.
fn canvas_buffer_size(plan: surface_scale::Plan, band: bool, stretch: bool) -> (u32, u32) {
    if !band && stretch {
        (1, 1)
    } else {
        plan.buffer
    }
}

/// The rubber band painted for a buffer at `scale120`: logical coordinates,
/// physical pixels (the 1 px border is one logical pixel wide).
fn paint_rubber_band_scaled(
    canvas: &mut [u8],
    logical: (u32, u32),
    scale120: u32,
    band: &desktop_pointer::Rect,
) {
    raster::with_paint_scale(scale120, || {
        paint_rubber_band(canvas, logical.0, logical.1, band);
    });
}

/// Logical size of the keyboard-focus marker surface.
const FOCUS_MARKER: u32 = 8;

/// The 6x6 keyboard-focus marker inside its 8x8 logical surface, painted for
/// a buffer at `scale120`.
fn paint_keyboard_focus_marker(canvas: &mut [u8], scale120: u32) {
    canvas.fill(0);
    raster::with_paint_scale(scale120, || {
        fill_rect(canvas, FOCUS_MARKER, FOCUS_MARKER, 1, 1, 6, 6, 0xfff7_de73);
    });
}

/// Translucent XP selection rectangle (premultiplied ARGB).
fn paint_rubber_band(canvas: &mut [u8], width: u32, height: u32, band: &desktop_pointer::Rect) {
    canvas.fill(0);
    let x = band.x.max(0.0) as u32;
    let y = band.y.max(0.0) as u32;
    let w = band.w as u32;
    let h = band.h as u32;
    if w == 0 || h == 0 {
        return;
    }
    fill_rect(canvas, width, height, x, y, w, h, 0x5511_2341);
    let edge = 0xff31_6ac5;
    fill_rect(canvas, width, height, x, y, w, 1, edge);
    fill_rect(
        canvas,
        width,
        height,
        x,
        y + h.saturating_sub(1),
        w,
        1,
        edge,
    );
    fill_rect(canvas, width, height, x, y, 1, h, edge);
    fill_rect(
        canvas,
        width,
        height,
        x + w.saturating_sub(1),
        y,
        1,
        h,
        edge,
    );
}

/// Luna-classic popup menu for the empty desktop: no title strip, 22 px rows,
/// separators, a cobalt highlight and a flyout for the two submenus.
fn paint_desktop_root(canvas: &mut [u8], style: &PanelStyle, menu: &desktop_context::RootMenu) {
    use desktop_context as dc;
    // P2-4: the shared XP menu painter; no title, mnemonic underlines and a
    // drop shadow on the column and its flyout (which flips left near the edge).
    let (w, h) = (dc::ROOT_WIDTH, dc::ROOT_HEIGHT);
    let mx = dc::main_column_x(menu.flyout_left);
    canvas.fill(0);
    let row =
        |canvas: &mut [u8], x: u32, y: u32, rw: u32, text: &str, active: bool, arrow: bool| {
            if active {
                xp_menu::highlight(canvas, w, h, x, y, rw);
            }
            let color = xp_menu::ink(active, true);
            paint_xp_menu_label(canvas, w, h, x, y, text, color, style);
            if arrow {
                let (ax, ay) = (x + rw - 14, y + 7);
                for step in 0..4 {
                    fill_rect(canvas, w, h, ax + step, ay + step, 1, 8 - 2 * step, color);
                }
            }
        };
    xp_menu::frame(canvas, w, h, mx, 0, dc::ROOT_MENU_W, dc::ROOT_MENU_H);
    for (index, focus) in dc::ROOT_TOP.iter().enumerate() {
        let y = dc::top_row_y(index);
        let parent = match focus {
            dc::Focus::Parent(parent) => Some(*parent),
            dc::Focus::Leaf(_) | dc::Focus::Arrange(_) => None,
        };
        // A parent stays highlighted while its flyout is open.
        let active = menu.focus == *focus || (parent.is_some() && menu.open == parent);
        row(
            canvas,
            mx,
            y,
            dc::ROOT_MENU_W,
            dc::marked_top_label(*focus),
            active,
            parent.is_some(),
        );
    }
    for after in dc::ROOT_SEPARATORS_AFTER {
        xp_menu::separator(canvas, w, h, mx, dc::separator_y(after), dc::ROOT_MENU_W);
    }
    if let Some(parent) = menu.open {
        let (fx, fy, fw, fh) = dc::flyout_rect_for(parent, menu.flyout_left);
        xp_menu::frame(canvas, w, h, fx, fy, fw, fh);
        for (index, entry) in parent.entries().iter().enumerate() {
            row(
                canvas,
                fx,
                dc::flyout_row_y(parent, index),
                fw,
                dc::marked_flyout_focus_label(*entry),
                menu.focus == *entry,
                false,
            );
        }
    }
}

fn paint_desktop_context(
    canvas: &mut [u8],
    style: &PanelStyle,
    selected: DesktopContextAction,
    hovered: Option<DesktopContextAction>,
    can_move: bool,
    can_reset: bool,
    properties: bool,
    details: Option<(&str, &str)>,
    back_hovered: bool,
    root: bool,
) {
    let (w, h) = (desktop_context::WIDTH, desktop_context::HEIGHT);
    canvas.fill(0);
    fill_rect(canvas, w, h, 0, 0, w, h, 0xff20_3f7e);
    fill_rect(canvas, w, h, 2, 2, w - 4, h - 4, 0xfffc_faf2);
    fill_rect(canvas, w, h, 3, 3, w - 6, 29, 0xff24_5ed3);
    draw_rice_text(
        canvas,
        w,
        h,
        12,
        11,
        if properties {
            ui_language::t("Properties")
        } else if root {
            ui_language::t("Desktop")
        } else {
            ui_language::t("Shortcut")
        },
        0xffff_ffff,
        style,
    );
    if properties {
        // Bounded, read-only metadata for validated actions; no stat calls,
        // untrusted command strings or guessed file targets.
        let (label, action) = details.unwrap_or((ui_language::t("Unknown"), ""));
        let (kind, target) = desktop_context::details(action);
        draw_rice_text(
            canvas,
            w,
            h,
            12,
            48,
            ui_language::t("Name:"),
            0xff1d_273d,
            style,
        );
        draw_rice_text(canvas, w, h, 68, 48, label, 0xff1d_273d, style);
        draw_rice_text(
            canvas,
            w,
            h,
            12,
            82,
            ui_language::t("Type:"),
            0xff1d_273d,
            style,
        );
        draw_rice_text(canvas, w, h, 68, 82, kind, 0xff1d_273d, style);
        draw_rice_text(canvas, w, h, 12, 116, target, 0xff1d_273d, style);
        let y = desktop_context::BACK_ROW;
        fill_rect(
            canvas,
            w,
            h,
            5,
            y,
            w - 10,
            27,
            if back_hovered {
                0xff36_6ac9
            } else {
                0xffe5_e9f2
            },
        );
        draw_rice_text(
            canvas,
            w,
            h,
            15,
            y + 8,
            ui_language::t("Back"),
            if back_hovered {
                0xffff_ffff
            } else {
                0xff1d_273d
            },
            style,
        );
        return;
    }
    for action in DesktopContextAction::ALL {
        let y = desktop_context::row(action);
        if action == selected || hovered == Some(action) {
            fill_rect(
                canvas,
                w,
                h,
                5,
                y,
                w - 10,
                27,
                if action.enabled(can_move, can_reset) {
                    0xff36_6ac9
                } else {
                    0xffdb_dfeb
                },
            );
        }
        let color = if !action.enabled(can_move, can_reset) {
            0xff7c_8291
        } else if action == selected || hovered == Some(action) {
            0xffff_ffff
        } else {
            0xff1d_273d
        };
        let label = if root {
            desktop_context::root_label(action)
        } else {
            action.label()
        };
        draw_rice_text(canvas, w, h, 15, y + 8, label, color, style);
    }
}

fn trash_has_items() -> bool {
    let data_home = std::env::var_os("XDG_DATA_HOME")
        .map(std::path::PathBuf::from)
        .filter(|p| p.is_absolute())
        .or_else(|| {
            std::env::var_os("HOME")
                .map(std::path::PathBuf::from)
                .map(|h| h.join(".local/share"))
        });
    let Some(trash_files) = data_home.map(|d| d.join("Trash/files")) else {
        return false;
    };
    let Ok(mut entries) = std::fs::read_dir(trash_files) else {
        return false;
    };
    entries.next().is_some()
}

fn paint_icon(
    canvas: &mut [u8],
    icon: &recipe::DesktopIcon,
    style: &PanelStyle,
    focused: bool,
    custom: Option<&style_art::IconPixels>,
) {
    let width = recipe::ICON_WIDTH;
    let height = recipe::ICON_HEIGHT;
    let active = style.active;
    let foreground = style.foreground;
    canvas.fill(0); // Leave the surrounding desktop visible.
    if focused && style.id != "xp-luna-columns" {
        // Other recipes retain their original focus frame. Classic Luna
        // highlights only the label, like its X11 counterpart, instead of
        // drawing a visible 104x88 box around every selected desktop icon.
        fill_rect(canvas, width, height, 0, 0, width, 2, foreground);
        fill_rect(canvas, width, height, 0, height - 2, width, 2, foreground);
        fill_rect(canvas, width, height, 0, 0, 2, height, foreground);
        fill_rect(canvas, width, height, width - 2, 0, 2, height, foreground);
    }
    let glyph = match icon.action.as_str() {
        "applications" => ui_language::t("Apps"),
        "terminal" => ">_",
        "lock" => ui_language::t("Lock"),
        "trash" => ui_language::t("Bin"),
        "computer" => "PC",
        "documents" => ui_language::t("Docs"),
        "network" => ui_language::t("Net"),
        "internet" => ui_language::t("Internet"),
        _ => return,
    };
    // The generic default is an original, fully vector-rasterized bin.
    // This still works without host icon themes or proprietary XP artwork.
    let native_bin = icon.action == "trash" && custom.is_none();
    if let Some(pixels) = custom {
        // Transparent 48px artwork sits in the existing, keyboard-reachable
        // 104x88 desktop icon surface. Wayland focus/label stay unchanged.
        style_art::paint_icon(canvas, width, pixels, 28, 4);
    } else if matches!(
        icon.action.as_str(),
        "computer" | "documents" | "network" | "internet"
    ) {
        // Dedicated original pixel-art silhouettes for fixed XP desktop places.
        // No host icon dependency and no proprietary Windows assets.
        match icon.action.as_str() {
            "computer" => {
                fill_rounded_rect(canvas, width, height, 30, 8, 44, 33, 4, 0xff4a_5870);
                fill_rect(canvas, width, height, 34, 11, 36, 25, 0xff8d_c9e3);
                fill_rect(canvas, width, height, 36, 13, 32, 20, 0xffd4_f0fd);
                fill_rect(canvas, width, height, 47, 41, 10, 6, 0xffb3_c4d7);
                fill_rounded_rect(canvas, width, height, 38, 47, 28, 4, 2, 0xff62_7088);
            }
            "documents" => {
                fill_rounded_rect(canvas, width, height, 27, 13, 50, 36, 4, 0xff9f_7c39);
                fill_rect(canvas, width, height, 33, 10, 24, 8, 0xffff_e6a0);
                fill_rounded_rect(canvas, width, height, 30, 20, 44, 27, 2, 0xfff7_cd62);
                fill_rect(canvas, width, height, 36, 27, 33, 3, 0xffff_eaa4);
                fill_rect(canvas, width, height, 36, 34, 26, 3, 0xffde_a644);
            }
            "network" => {
                for x in [30, 55] {
                    fill_rounded_rect(canvas, width, height, x, 8, 21, 21, 3, 0xff50_6784);
                    fill_rect(canvas, width, height, x + 3, 11, 15, 13, 0xff9b_dceb);
                    fill_rect(canvas, width, height, x + 8, 29, 5, 4, 0xffbd_c8d3);
                    fill_rect(canvas, width, height, x + 3, 33, 15, 3, 0xff60_7485);
                }
                fill_rect(canvas, width, height, 49, 22, 8, 4, 0xffe5_c456);
                fill_rect(canvas, width, height, 49, 36, 5, 8, 0xffe5_c456);
                fill_rect(canvas, width, height, 40, 42, 26, 4, 0xffe5_c456);
            }
            "internet" => {
                // Original blue-and-green globe silhouette (no browser logo).
                fill_rounded_rect(canvas, width, height, 31, 8, 42, 42, 21, 0xff1d_569e);
                fill_rounded_rect(canvas, width, height, 33, 10, 38, 38, 19, 0xff3b_96e8);
                fill_rounded_rect(canvas, width, height, 36, 13, 14, 10, 5, 0xff96_d6ff);
                // Continents and latitude/longitude arcs.
                fill_rounded_rect(canvas, width, height, 39, 22, 12, 14, 4, 0xff56_b45c);
                fill_rounded_rect(canvas, width, height, 54, 17, 11, 11, 4, 0xff49_a851);
                fill_rounded_rect(canvas, width, height, 55, 31, 10, 9, 3, 0xff56_b45c);
                fill_rect(canvas, width, height, 34, 28, 36, 2, 0xffc6_ecff);
                fill_rect(canvas, width, height, 51, 11, 2, 36, 0xffc6_ecff);
            }
            _ => unreachable!(),
        }
    } else if native_bin {
        let full = trash_has_items();
        // Original compact trash-can drawing, not a copied XP logo or asset.
        if full {
            // Crumpled paper sheets peeking out when Trash is non-empty.
            fill_rounded_rect(canvas, width, height, 39, 5, 13, 10, 2, 0xffff_fcf0);
            fill_rounded_rect(canvas, width, height, 48, 4, 14, 11, 2, 0xfff3_f6ff);
            fill_rect(canvas, width, height, 41, 8, 8, 1, 0xff8b_a4c4);
            fill_rect(canvas, width, height, 50, 7, 9, 1, 0xff8b_a4c4);
        }
        fill_rounded_rect(canvas, width, height, 35, 12, 34, 39, 5, 0xff48_719d);
        fill_rounded_rect(canvas, width, height, 37, 15, 30, 33, 4, 0xffd0_eaf8);
        fill_rect(canvas, width, height, 39, 18, 26, 28, 0xffac_d3e7);
        fill_rect(canvas, width, height, 40, 20, 4, 23, 0xffe6_f5ff);
        fill_rect(canvas, width, height, 48, 20, 3, 23, 0xff79_accf);
        fill_rect(canvas, width, height, 55, 20, 3, 23, 0xffe6_f5ff);
        fill_rect(canvas, width, height, 62, 20, 2, 23, 0xff79_accf);
        fill_rounded_rect(canvas, width, height, 32, 9, 40, 9, 4, 0xff41_6992);
        fill_rect(canvas, width, height, 35, 11, 34, 3, 0xffe7_f9ff);
        if !full {
            fill_rect(canvas, width, height, 47, 6, 11, 4, 0xff90_bdd8);
        }
        fill_rect(canvas, width, height, 43, 46, 18, 2, 0xff76_a5c5);
    } else {
        fill_rounded_rect(canvas, width, height, 24, 4, 56, 48, 10, active);
    }
    // Classic XP desktop labels float directly above the wallpaper, with a
    // small dark text shadow instead of permanent translucent black pills.
    // Selection alone receives a cobalt label background (#316ac5) + dotted focus.
    if style.id == "xp-luna-columns" {
        if focused {
            fill_rounded_rect(canvas, width, height, 2, 58, 100, 26, 4, 0xd025_5ed3);
            for dx in (3..101).step_by(2) {
                fill_rect(canvas, width, height, dx, 58, 1, 1, 0xffff_ffdc);
                fill_rect(canvas, width, height, dx, 83, 1, 1, 0xffff_ffdc);
            }
            for dy in (59..83).step_by(2) {
                fill_rect(canvas, width, height, 2, dy, 1, 1, 0xffff_ffdc);
                fill_rect(canvas, width, height, 101, dy, 1, 1, 0xffff_ffdc);
            }
        }
    } else {
        fill_rounded_rect(canvas, width, height, 2, 58, 100, 26, 6, 0xb020_2c36);
    }
    if custom.is_none()
        && !native_bin
        && !matches!(
            icon.action.as_str(),
            "computer" | "documents" | "network" | "internet"
        )
    {
        draw_rice_text(
            canvas,
            width,
            height,
            52_u32.saturating_sub(rice_text_width(glyph, style) / 2),
            24,
            glyph,
            foreground,
            style,
        );
    }
    // The label plate is 100 px wide. A label that does not fit (a rice with a
    // large `font_scale`) used to be cut off by the surface edge without any
    // marker; it now ends in an ellipsis, and a fitting label is unchanged.
    let label = fit_rice_text(&icon.label, 100, style);
    let label_x = width.saturating_sub(rice_text_width(&label, style)) / 2;
    if style.id == "xp-luna-columns" && !focused {
        draw_rice_text(
            canvas,
            width,
            height,
            label_x.saturating_add(1),
            67,
            &label,
            0xcc08_254b,
            style,
        );
    }
    draw_rice_text(
        canvas, width, height, label_x, 66, &label, foreground, style,
    );
}

/// The `Icon=` of an XDG launcher drawn from the installed icon themes at the
/// buffer scale (P1-3). False when the entry names no PNG icon, so the
/// caller keeps its own original launcher glyph.
fn paint_launcher_icon(
    canvas: &mut [u8],
    w: u32,
    entry: &desktop_layout::inventory::Entry,
) -> bool {
    let Some(source) = entry.icon_source.as_deref() else {
        return false;
    };
    let rect = raster::scaled_rect(28, 4, 48, 48);
    let Some(bitmap) = app_icons::start_icon(source, rect.2) else {
        return false;
    };
    let side = bitmap.size;
    let rgba = &bitmap.rgba;
    let width = raster::scale_len(w, raster::paint_scale());
    let rows = (canvas.len() / 4 / width.max(1) as usize) as u32;
    raster::blit_rgba_px(canvas, (width, rows), rect, (side, side), |x, y| {
        let at = ((y * side + x) * 4) as usize;
        rgba.get(at..at + 4)
            .map_or([0; 4], |p| [p[0], p[1], p[2], p[3]])
    });
    true
}

fn paint_file_icon(
    canvas: &mut [u8],
    entry: &desktop_layout::inventory::Entry,
    style: &PanelStyle,
    selected: bool,
) {
    let (w, h) = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
    canvas.fill(0);
    if style.id == "xp-luna-columns" {
        // Native file-backed Desktop icons now share the visual language of
        // Luna shortcut artwork: dimensional 48px symbols, no words painted
        // over the icon and no permanent translucent label pill.
        match entry.kind {
            desktop_layout::inventory::Kind::Directory => {
                // Recessed tab, ivory lip and layered golden folder front.
                fill_rounded_rect(canvas, w, h, 27, 14, 52, 37, 4, 0xff4b_5c72);
                fill_rect(canvas, w, h, 30, 11, 26, 9, 0xffa9_6c21);
                fill_rect(canvas, w, h, 32, 10, 22, 7, 0xffff_d781);
                fill_rect(canvas, w, h, 32, 12, 20, 2, 0xffff_efb1);
                fill_rect(canvas, w, h, 30, 19, 46, 26, 0xffe8_b74e);
                fill_rect(canvas, w, h, 31, 19, 44, 3, 0xffff_f4bd);
                fill_rounded_rect(canvas, w, h, 29, 23, 48, 26, 3, 0xffa8_6c21);
                for dy in 0..19 {
                    let tint = if dy < 8 { 0xffff_e18a } else { 0xffed_b746 };
                    fill_rect(canvas, w, h, 31, 25 + dy, 44, 1, tint);
                }
                fill_rect(canvas, w, h, 34, 26, 37, 1, 0xffff_f6c4);
                fill_rect(canvas, w, h, 34, 44, 38, 2, 0xffc0_8133);
            }
            desktop_layout::inventory::Kind::File => {
                // White document with a folded top-right corner and ink lines.
                fill_rounded_rect(canvas, w, h, 33, 6, 39, 47, 2, 0xff53_718d);
                fill_rect(canvas, w, h, 35, 8, 35, 42, 0xfff5_f8fc);
                fill_rect(canvas, w, h, 37, 10, 29, 1, 0xffff_ffff);
                fill_rect(canvas, w, h, 60, 8, 10, 10, 0xffbd_d1e5);
                fill_rect(canvas, w, h, 60, 8, 2, 8, 0xff73_91b7);
                fill_rect(canvas, w, h, 62, 17, 8, 1, 0xff6f_8bb0);
                for dy in [22_u32, 28, 34, 40] {
                    fill_rect(
                        canvas,
                        w,
                        h,
                        40,
                        dy,
                        if dy == 40 { 17 } else { 23 },
                        2,
                        0xff8c_b5d3,
                    );
                }
                fill_rect(canvas, w, h, 40, 45, 12, 1, 0xffc0_d0e0);
            }
            desktop_layout::inventory::Kind::DesktopFile
                if paint_launcher_icon(canvas, w, entry) => {}
            desktop_layout::inventory::Kind::DesktopFile => {
                // Inert launcher is recognizable as an application but has no
                // execution badge: file activation remains separately guarded.
                fill_rounded_rect(canvas, w, h, 28, 12, 49, 37, 4, 0xff37_5577);
                fill_rect(canvas, w, h, 30, 15, 45, 7, 0xff2d_6ab5);
                fill_rect(canvas, w, h, 32, 17, 25, 1, 0xffd8_effb);
                fill_rect(canvas, w, h, 30, 23, 45, 23, 0xfff4_f8f8);
                for (dx, dy, color) in [
                    (0, 0, 0xffdb_8e56),
                    (11, 0, 0xfff2_c85a),
                    (0, 11, 0xff79_b7d8),
                    (11, 11, 0xff81_b967),
                ] {
                    fill_rounded_rect(canvas, w, h, 41 + dx, 24 + dy, 9, 9, 2, color);
                }
                fill_rect(canvas, w, h, 35, 48, 33, 2, 0xff62_83a3);
            }
            desktop_layout::inventory::Kind::Symlink => {
                // Muted document plus a distinct shortcut arrow. Symlinks
                // stay inert regardless of what their target points at.
                fill_rounded_rect(canvas, w, h, 34, 6, 38, 46, 3, 0xff65_778c);
                fill_rect(canvas, w, h, 36, 8, 34, 40, 0xffda_e1e8);
                fill_rect(canvas, w, h, 40, 19, 24, 2, 0xffa0_b0c2);
                fill_rect(canvas, w, h, 40, 26, 21, 2, 0xffa0_b0c2);
                fill_rounded_rect(canvas, w, h, 23, 35, 25, 21, 4, 0xff3d_5c94);
                fill_rounded_rect(canvas, w, h, 25, 37, 21, 17, 3, 0xffe7_f2ff);
                fill_rect(canvas, w, h, 29, 44, 12, 3, 0xff2e_62b2);
                for step in 0..5 {
                    fill_rect(
                        canvas,
                        w,
                        h,
                        37 + step,
                        41 + step,
                        1,
                        9 - 2 * step,
                        0xff2e_62b2,
                    );
                }
            }
        }
        if selected {
            fill_rounded_rect(canvas, w, h, 2, 59, w - 4, 25, 3, 0xe722_5bb9);
        }
        let label = fit_rice_text(&entry.label, w.saturating_sub(9), style);
        let left = w.saturating_sub(rice_text_width(&label, style)) / 2;
        if !selected {
            draw_rice_text(canvas, w, h, left + 1, 68, &label, 0xdd0c_284c, style);
        }
        draw_rice_text(canvas, w, h, left, 67, &label, 0xffff_ffff, style);
        return;
    }
    let (fill, title) = match entry.kind {
        desktop_layout::inventory::Kind::Directory => (0xffe3_b751, ui_language::t("Folder")),
        desktop_layout::inventory::Kind::File => (0xffec_eee8, ui_language::t("File")),
        desktop_layout::inventory::Kind::DesktopFile => (0xffb8_c8d8, ui_language::t("App?")),
        desktop_layout::inventory::Kind::Symlink => (0xff8a_98a9, ui_language::t("Link")),
    };
    fill_rounded_rect(canvas, w, h, 27, 8, 50, 43, 3, 0xff4b_5b70);
    if entry.kind == desktop_layout::inventory::Kind::Directory {
        fill_rect(canvas, w, h, 30, 6, 26, 9, 0xffff_da73);
    }
    fill_rounded_rect(canvas, w, h, 30, 12, 44, 35, 3, fill);
    if entry.kind != desktop_layout::inventory::Kind::Directory {
        for dy in [21, 27, 33] {
            fill_rect(canvas, w, h, 37, dy, 27, 2, 0xff8a_98a9);
        }
    }
    draw_rice_text(
        canvas,
        w,
        h,
        52_u32.saturating_sub(rice_text_width(title, style) / 2),
        47,
        title,
        style.foreground,
        style,
    );
    if selected {
        fill_rounded_rect(canvas, w, h, 1, 59, 102, 26, 4, 0xff22_5ec3);
    } else {
        fill_rounded_rect(canvas, w, h, 1, 59, 102, 26, 4, 0x9b20_2b42);
    }
    let label = fit_cells(&entry.label, 16, style);
    let x = w.saturating_sub(rice_text_width(&label, style)) / 2;
    draw_rice_text(canvas, w, h, x, 67, &label, 0xffff_ffff, style);
}

fn paint_desktop_widget(
    canvas: &mut [u8],
    title: &str,
    lines: &[String],
    style: &PanelStyle,
    interactive: bool,
    focused: bool,
    hovered: bool,
    disabled: bool,
) {
    let width = recipe::DESKTOP_WIDGET_WIDTH;
    let height = recipe::DESKTOP_WIDGET_HEIGHT;
    canvas.fill(0);
    fill_rounded_rect(
        canvas,
        width,
        height,
        0,
        0,
        width,
        height,
        10,
        style.background,
    );
    if interactive {
        let outline = if focused {
            style.focus
        } else if disabled {
            style.disabled
        } else if hovered {
            style.hover
        } else {
            style.active
        };
        fill_rect(canvas, width, height, 0, 0, width, 2, outline);
        fill_rect(canvas, width, height, 0, height - 2, width, 2, outline);
        fill_rect(canvas, width, height, 0, 0, 2, height, outline);
        fill_rect(canvas, width, height, width - 2, 0, 2, height, outline);
    }
    fill_rect(canvas, width, height, 12, 31, width - 24, 2, style.active);
    draw_rice_text(
        canvas,
        width,
        height,
        12,
        if style.font_scale == 1 { 12 } else { 9 },
        &title
            .chars()
            .take((width / (8 * style.font_scale)).saturating_sub(3) as usize)
            .collect::<String>(),
        style.foreground,
        style,
    );
    for (index, line) in lines.iter().take(2).enumerate() {
        // The native 8px font has no word wrap. Keep every line inside the
        // bounded surface even when system providers expose long names.
        let clipped: String = line
            .chars()
            .take((width.saturating_sub(24) / (8 * style.font_scale)) as usize)
            .collect();
        draw_rice_text(
            canvas,
            width,
            height,
            12,
            if style.font_scale == 1 {
                43 + index as u32 * 20
            } else {
                40 + index as u32 * 23
            },
            &clipped,
            style.foreground,
            style,
        );
    }
}

/// The XP taskband must preserve a visible grouped-window count even when
/// a proportionally rendered title needs ellipsis inside the button geometry.
fn fitted_task_label(group: &task_groups::TaskGroup, cell: u32, style: &PanelStyle) -> String {
    if style.id != "xp-luna-columns" {
        return task_groups::visible_label(group, cell);
    }
    // LX5: the 16 px application icon and its gap precede the label.
    let cell = cell.saturating_sub(18);
    let label = task_groups::visible_label(group, cell);
    let available = cell.saturating_sub(22);
    if group.members.len() <= 1 {
        return fit_rice_text(&label, available, style);
    }
    let suffix = format!(" ({})", group.members.len());
    let suffix_width = rice_text_width(&suffix, style);
    if suffix_width >= available {
        return fit_rice_text(&suffix, available, style);
    }
    let title = label.strip_suffix(&suffix).unwrap_or(&label);
    format!(
        "{}{}",
        fit_rice_text(title, available - suffix_width, style),
        suffix
    )
}

impl CompositorHandler for RicePlate {
    fn scale_factor_changed(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        surface: &wl_surface::WlSurface,
        factor: i32,
    ) {
        // P0-1: integer fallback when wp_fractional_scale_v1 is missing.
        if self.surface_scales.integer(surface, factor) {
            self.redraw_scaled_surface(surface, qh);
        }
    }
    fn transform_changed(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_surface::WlSurface,
        _: wl_output::Transform,
    ) {
    }
    fn frame(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        surface: &wl_surface::WlSurface,
        _: u32,
    ) {
        if surface != self.layer.wl_surface() {
            if let Some(index) = self
                .mirrors
                .iter()
                .position(|mirror| mirror.surface.wl_surface() == surface)
            {
                if self.mirrors[index].frame.frame_ready() {
                    self.redraw_mirror(index, qh);
                }
            }
            return;
        }
        // This callback follows an attached SHM buffer that was accepted by
        // labwc. Report readiness *once* per process, never just because the
        // recipe parser succeeded or the process remained alive.
        if let Some(mut ready) = self.ready_fd.take() {
            if let Err(error) = ready.write_all(b"RICEPLATE_READY_V1\n") {
                eprintln!("RicePlate: native frame readiness write failed: {error}");
                self.closed = true;
                return;
            }
        }
        if self.frame.frame_ready() {
            self.redraw(qh);
        }
    }
    fn surface_enter(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        surface: &wl_surface::WlSurface,
        output: &wl_output::WlOutput,
    ) {
        if surface == self.layer.wl_surface() {
            eprintln!("RicePlate: primary panel entered {output:?}");
            self.primary_output = Some(output.clone());
            self.primary_output_seen = true;
            self.primary_output_handoff.clear();
            self.reflow_icons();
            self.sync_mirrors(qh);
            return;
        }
        if let Some(layer) = self
            .icon_layers
            .iter_mut()
            .find(|icon| icon.surface.wl_surface() == surface)
        {
            layer.output = Some(output.clone());
            self.reflow_icons();
        }
        if let Some(icon) = self
            .file_layers
            .iter_mut()
            .find(|icon| icon.surface.wl_surface() == surface)
        {
            icon.output = Some(output.clone());
            self.reflow_file_layers();
        }
    }
    fn surface_leave(
        &mut self,
        _: &Connection,
        _qh: &QueueHandle<Self>,
        surface: &wl_surface::WlSurface,
        output: &wl_output::WlOutput,
    ) {
        if surface == self.layer.wl_surface() {
            eprintln!("RicePlate: primary panel left {output:?}");
            if self.primary_output.as_ref() == Some(output) {
                self.primary_output = None;
                self.primary_output_handoff.left(Instant::now());
            }
            // A matching Enter cancels this pending handoff; a real removal
            // takes the immediate OutputHandler::output_destroyed path.
            return;
        }
        if let Some(layer) = self
            .icon_layers
            .iter_mut()
            .find(|icon| icon.surface.wl_surface() == surface)
        {
            if layer.output.as_ref() == Some(output) {
                layer.output = None;
            }
        }
        for icon in &mut self.file_layers {
            if icon.surface.wl_surface() == surface && icon.output.as_ref() == Some(output) {
                icon.output = None;
            }
        }
    }
}

impl LayerShellHandler for RicePlate {
    fn closed(&mut self, _: &Connection, qh: &QueueHandle<Self>, layer: &LayerSurface) {
        if self
            .luna_dim
            .as_ref()
            .is_some_and(|dim| dim.surface.wl_surface() == layer.wl_surface())
        {
            self.close_luna_dim();
            return;
        }
        if self
            .desktop_keyboard_focus_layer
            .as_ref()
            .is_some_and(|focus| focus.surface.wl_surface() == layer.wl_surface())
        {
            self.close_desktop_keyboard_focus();
            return;
        }
        if self.focused_panel.as_ref() == Some(layer.wl_surface()) {
            self.focused_panel = None;
            self.focused_target = None;
        }
        if self
            .luna_dialog
            .as_ref()
            .is_some_and(|dialog| dialog.surface.wl_surface() == layer.wl_surface())
        {
            self.close_luna_dialog();
        } else if self
            .desktop_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            self.close_desktop_context();
        } else if self
            .file_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            self.close_file_context();
        } else if self
            .task_menu
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            self.close_task_menu();
        } else if self
            .tooltip
            .as_ref()
            .is_some_and(|tip| tip.surface.wl_surface() == layer.wl_surface())
        {
            self.tooltip = None;
            self.tooltip_target = None;
        } else if layer.wl_surface() == self.layer.wl_surface() {
            self.closed = true;
        } else if let Some(index) = self
            .mirrors
            .iter()
            .position(|mirror| mirror.surface.wl_surface() == layer.wl_surface())
        {
            self.mirrors.remove(index);
        } else if self
            .menu_layer
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            self.menu_layer = None;
            if self.active_menu.as_ref() == Some(layer.wl_surface()) {
                self.set_menu_visible(false, qh);
            }
        } else if let Some(index) = self
            .menu_mirrors
            .iter()
            .position(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            self.menu_mirrors.remove(index);
            if self.active_menu.as_ref() == Some(layer.wl_surface()) {
                self.set_menu_visible(false, qh);
            }
        } else if self
            .calendar_layer
            .as_ref()
            .is_some_and(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
        {
            self.calendar_layer = None;
            if self.active_calendar.as_ref() == Some(layer.wl_surface()) {
                self.set_calendar_visible(false, qh);
            }
        } else if let Some(index) = self
            .calendar_mirrors
            .iter()
            .position(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
        {
            self.calendar_mirrors.remove(index);
            if self.active_calendar.as_ref() == Some(layer.wl_surface()) {
                self.set_calendar_visible(false, qh);
            }
        } else if self
            .osd_layer
            .as_ref()
            .is_some_and(|osd| osd.surface.wl_surface() == layer.wl_surface())
        {
            self.osd_layer = None;
        } else if self
            .tray_popup_layer
            .as_ref()
            .is_some_and(|popup| popup.surface.wl_surface() == layer.wl_surface())
        {
            self.tray_popup_layer = None;
            if self.active_tray_popup.as_ref() == Some(layer.wl_surface()) {
                self.set_tray_popup_visible(false, qh);
            }
        } else if let Some(index) = self
            .tray_popup_mirrors
            .iter()
            .position(|popup| popup.surface.wl_surface() == layer.wl_surface())
        {
            self.tray_popup_mirrors.remove(index);
            if self.active_tray_popup.as_ref() == Some(layer.wl_surface()) {
                self.set_tray_popup_visible(false, qh);
            }
        } else if let Some(canvas) = self
            .desktop_canvases
            .iter_mut()
            .find(|canvas| canvas.surface.wl_surface() == layer.wl_surface())
        {
            canvas.configured = false;
            self.rubber_band = None;
        } else if let Some(icon) = self
            .icon_layers
            .iter_mut()
            .find(|icon| icon.surface.wl_surface() == layer.wl_surface())
        {
            icon.configured = false;
        } else if let Some(file) = self
            .file_layers
            .iter_mut()
            .find(|file| file.surface.wl_surface() == layer.wl_surface())
        {
            file.configured = false;
            file.placed = None;
            self.file_pressed = None;
        } else if let Some(widget) = self
            .widget_layers
            .iter_mut()
            .find(|widget| widget.surface.wl_surface() == layer.wl_surface())
        {
            widget.configured = false;
        }
    }
    fn configure(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        layer: &LayerSurface,
        config: LayerSurfaceConfigure,
        _: u32,
    ) {
        if self
            .luna_dim
            .as_ref()
            .is_some_and(|dim| dim.surface.wl_surface() == layer.wl_surface())
        {
            self.configure_luna_dim(config.new_size);
            return;
        }
        if self
            .desktop_keyboard_focus_layer
            .as_ref()
            .is_some_and(|focus| focus.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (8, 8) {
                eprintln!("RicePlate: keyboard focus surface got invalid geometry");
                self.close_desktop_keyboard_focus();
                return;
            }
            if let Some(focus) = self.desktop_keyboard_focus_layer.as_mut() {
                if focus.pool.is_none() {
                    match SlotPool::new(8 * 8 * 4 * 2, &self.shm) {
                        Ok(pool) => focus.pool = Some(pool),
                        Err(error) => {
                            eprintln!("RicePlate: keyboard focus buffer unavailable: {error}");
                            self.close_desktop_keyboard_focus();
                            return;
                        }
                    }
                }
                focus.configured = true;
            }
            self.redraw_desktop_keyboard_focus();
            return;
        }
        if self
            .luna_dialog
            .as_ref()
            .is_some_and(|dialog| dialog.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (luna_dialog::WIDTH, luna_dialog::HEIGHT) {
                eprintln!("RicePlate: compositor proposed unsupported Luna dialog size");
                self.close_luna_dialog();
                return;
            }
            let dialog = self.luna_dialog.as_mut().expect("matched Luna dialog");
            if dialog.pool.is_none() {
                let bytes = (luna_dialog::WIDTH * luna_dialog::HEIGHT * 4 * 2) as usize;
                match SlotPool::new(bytes, &self.shm) {
                    Ok(pool) => dialog.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: cannot allocate Luna dialog: {error}");
                        self.close_luna_dialog();
                        return;
                    }
                }
            }
            dialog.configured = true;
            self.redraw_luna_dialog();
            return;
        }
        if let Some(index) = self
            .desktop_canvases
            .iter()
            .position(|canvas| canvas.surface.wl_surface() == layer.wl_surface())
        {
            let (width, height) = config.new_size;
            if width == 0 || height == 0 || width > 16_384 || height > 16_384 {
                return;
            }
            let canvas = &mut self.desktop_canvases[index];
            let resized = canvas.size != (width, height);
            canvas.size = (width, height);
            canvas.configured = true;
            if resized {
                // Output size/scale change: abandon any gesture on the old geometry.
                if self
                    .rubber_band
                    .as_ref()
                    .is_some_and(|gesture| gesture.canvas == index)
                {
                    self.rubber_band = None;
                }
                self.desktop_canvases[index].pool = None;
                self.present_desktop_canvas(index, None);
            }
            return;
        }
        if self
            .desktop_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            let expected = if self.desktop_context.as_ref().is_some_and(|m| m.root) {
                (desktop_context::ROOT_WIDTH, desktop_context::ROOT_HEIGHT)
            } else {
                (desktop_context::WIDTH, desktop_context::HEIGHT)
            };
            if config.new_size != expected {
                eprintln!("RicePlate: compositor rejected bounded desktop context");
                self.close_desktop_context();
                return;
            }
            let menu = self
                .desktop_context
                .as_mut()
                .expect("matched context layer");
            if menu.pool.is_none() {
                let bytes = (expected.0 * expected.1 * 4 * 2) as usize;
                match SlotPool::new(bytes, &self.shm) {
                    Ok(pool) => menu.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: desktop context allocation failed: {error}");
                        self.close_desktop_context();
                        return;
                    }
                }
            }
            menu.configured = true;
            self.redraw_desktop_context();
            return;
        }
        if self
            .tooltip
            .as_ref()
            .is_some_and(|tip| tip.surface.wl_surface() == layer.wl_surface())
        {
            let tip = self.tooltip.as_mut().expect("matched tooltip");
            if config.new_size != tip.size {
                self.tooltip = None;
                return;
            }
            if tip.pool.is_none() {
                match SlotPool::new((tip.size.0 * tip.size.1 * 4 * 2) as usize, &self.shm) {
                    Ok(pool) => tip.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: tooltip allocation failed: {error}");
                        self.tooltip = None;
                        return;
                    }
                }
            }
            tip.configured = true;
            self.redraw_tooltip();
            return;
        }
        if self
            .task_menu
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (task_menu::WIDTH, task_menu::HEIGHT) {
                eprintln!("RicePlate: compositor rejected task menu geometry");
                self.close_task_menu();
                return;
            }
            let menu = self.task_menu.as_mut().expect("matched task menu");
            if menu.pool.is_none() {
                let bytes = (task_menu::WIDTH * task_menu::HEIGHT * 4 * 2) as usize;
                match SlotPool::new(bytes, &self.shm) {
                    Ok(pool) => menu.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: task menu allocation failed: {error}");
                        self.close_task_menu();
                        return;
                    }
                }
            }
            menu.configured = true;
            self.redraw_task_menu();
            return;
        }
        if self
            .file_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (desktop_file_menu::WIDTH, desktop_file_menu::HEIGHT) {
                eprintln!("RicePlate: compositor rejected XDG file context geometry");
                self.close_file_context();
                return;
            }
            let menu = self.file_context.as_mut().expect("matched file context");
            if menu.pool.is_none() {
                let bytes = (desktop_file_menu::WIDTH * desktop_file_menu::HEIGHT * 4 * 2) as usize;
                match SlotPool::new(bytes, &self.shm) {
                    Ok(pool) => menu.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: XDG context allocation failed: {error}");
                        self.close_file_context();
                        return;
                    }
                }
            }
            menu.configured = true;
            self.redraw_file_context();
            return;
        }
        if let Some(index) = self
            .mirrors
            .iter()
            .position(|mirror| mirror.surface.wl_surface() == layer.wl_surface())
        {
            let width = config.new_size.0;
            let height = config.new_size.1;
            if width == 0 || width > MAX_WIDTH || height == 0 || height > MAX_HEIGHT {
                eprintln!("RicePlate: invalid extra-output panel geometry");
                self.mirrors.remove(index);
                return;
            }
            let mirror = &mut self.mirrors[index];
            if (width, height) != (mirror.width, mirror.height) {
                let byte_count = width as usize * height as usize * 4 * 2;
                match SlotPool::new(byte_count, &self.shm) {
                    Ok(pool) => mirror.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: cannot allocate extra-output panel: {error}");
                        self.mirrors.remove(index);
                        return;
                    }
                }
            }
            mirror.width = width;
            mirror.height = height;
            mirror.configured = true;
            self.redraw_mirror(index, qh);
            return;
        }
        if self
            .osd_layer
            .as_ref()
            .is_some_and(|osd| osd.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (osd::WIDTH, osd::HEIGHT) {
                eprintln!("RicePop: compositor proposed invalid OSD size");
                self.osd_layer = None;
                return;
            }
            if let Some(osd_layer) = self.osd_layer.as_mut() {
                osd_layer.configured = true;
            }
            self.redraw_osd();
            return;
        }
        if self
            .tray_popup_layer
            .as_ref()
            .is_some_and(|popup| popup.surface.wl_surface() == layer.wl_surface())
            || self
                .tray_popup_mirrors
                .iter()
                .any(|popup| popup.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (tray::POPUP_WIDTH, tray::POPUP_HEIGHT) {
                eprintln!("RicePlate: compositor proposed invalid SNI overflow size");
                if self
                    .tray_popup_layer
                    .as_ref()
                    .is_some_and(|popup| popup.surface.wl_surface() == layer.wl_surface())
                {
                    self.tray_popup_layer = None;
                } else {
                    self.tray_popup_mirrors
                        .retain(|popup| popup.surface.wl_surface() != layer.wl_surface());
                }
                if self.active_tray_popup.as_ref() == Some(layer.wl_surface()) {
                    self.set_tray_popup_visible(false, qh);
                }
                return;
            }
            if let Some(popup) = self
                .tray_popup_layer
                .as_mut()
                .filter(|popup| popup.surface.wl_surface() == layer.wl_surface())
            {
                popup.configured = true;
            } else if let Some(popup) = self
                .tray_popup_mirrors
                .iter_mut()
                .find(|popup| popup.surface.wl_surface() == layer.wl_surface())
            {
                popup.configured = true;
            }
            self.redraw_tray_popup();
            return;
        }
        if self
            .calendar_layer
            .as_ref()
            .is_some_and(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
            || self
                .calendar_mirrors
                .iter()
                .any(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (calendar::WIDTH, calendar::HEIGHT) {
                eprintln!("RicePlate: compositor proposed unsupported calendar dimensions");
                if self
                    .calendar_layer
                    .as_ref()
                    .is_some_and(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
                {
                    self.calendar_layer = None;
                } else {
                    self.calendar_mirrors
                        .retain(|calendar| calendar.surface.wl_surface() != layer.wl_surface());
                }
                if self.active_calendar.as_ref() == Some(layer.wl_surface()) {
                    self.set_calendar_visible(false, qh);
                }
                return;
            }
            if let Some(calendar_layer) = self
                .calendar_layer
                .as_mut()
                .filter(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
            {
                calendar_layer.configured = true;
            } else if let Some(calendar_layer) = self
                .calendar_mirrors
                .iter_mut()
                .find(|calendar| calendar.surface.wl_surface() == layer.wl_surface())
            {
                calendar_layer.configured = true;
            }
            self.redraw_calendar(qh);
            return;
        }
        if self
            .menu_layer
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == layer.wl_surface())
            || self
                .menu_mirrors
                .iter()
                .any(|menu| menu.surface.wl_surface() == layer.wl_surface())
        {
            let decision = {
                let menu = self
                    .menu_layer
                    .iter_mut()
                    .chain(self.menu_mirrors.iter_mut())
                    .find(|menu| menu.surface.wl_surface() == layer.wl_surface())
                    .expect("matched a live native menu layer");
                let expected = menu.size;
                let decision = menu.resize.on_configure(expected, config.new_size);
                if let MenuSizeDecision::Adopt(size) = decision {
                    eprintln!(
                        "RicePlate: compositor sets native menu to {size:?} (requested {expected:?}); adopting it"
                    );
                    menu.size = size;
                    menu.pool = None;
                }
                decision
            };
            if decision == MenuSizeDecision::AwaitBarrier {
                // A configure queued before the compositor saw our resize:
                // the answer arrives before the sync barrier completes.
                return;
            }
            self.settle_menu_layer(layer.wl_surface(), qh);
            return;
        }
        if let Some(index) = self
            .icon_layers
            .iter()
            .position(|icon| icon.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (recipe::ICON_WIDTH, recipe::ICON_HEIGHT) {
                eprintln!("RicePlate: compositor proposed unexpected desktop icon size");
                return;
            }
            let icon = &mut self.icon_layers[index];
            icon.configured = true;
            self.redraw_icon(index);
            return;
        }
        if let Some(index) = self
            .file_layers
            .iter()
            .position(|file| file.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (recipe::ICON_WIDTH, recipe::ICON_HEIGHT) {
                eprintln!("RicePlate: invalid file-icon surface geometry");
                self.file_layers[index].configured = false;
                return;
            }
            let file = &mut self.file_layers[index];
            file.configured = true;
            self.redraw_file_icon(index);
            return;
        }
        if let Some(index) = self
            .widget_layers
            .iter()
            .position(|widget| widget.surface.wl_surface() == layer.wl_surface())
        {
            if config.new_size != (recipe::DESKTOP_WIDGET_WIDTH, recipe::DESKTOP_WIDGET_HEIGHT) {
                eprintln!("RicePlate: compositor proposed unexpected desktop widget size");
                return;
            }
            let widget = &mut self.widget_layers[index];
            if widget.pool.is_none() {
                let bytes = recipe::DESKTOP_WIDGET_WIDTH as usize
                    * recipe::DESKTOP_WIDGET_HEIGHT as usize
                    * 4
                    * 2;
                match SlotPool::new(bytes, &self.shm) {
                    Ok(pool) => widget.pool = Some(pool),
                    Err(error) => {
                        eprintln!("RicePlate: desktop widget memory unavailable: {error}");
                        return;
                    }
                }
            }
            widget.configured = true;
            self.redraw_widget(index);
            return;
        }
        if layer.wl_surface() != self.layer.wl_surface() {
            return;
        }
        let width = config.new_size.0;
        let height = config.new_size.1;
        if width == 0 || width > MAX_WIDTH || height == 0 || height > MAX_HEIGHT {
            eprintln!("RicePlate: compositor proposed unsupported surface dimensions");
            self.closed = true;
            return;
        }
        if (width, height) != (self.width, self.height) {
            // Three slots permit updates while the compositor is still
            // reading earlier buffers. Allocation stays bounded to 48 MiB.
            let byte_count = width as usize * height as usize * 4 * 2;
            match SlotPool::new(byte_count, &self.shm) {
                Ok(pool) => self.pool = Some(pool),
                Err(error) => {
                    eprintln!("RicePlate: cannot allocate shared memory: {error}");
                    self.closed = true;
                    return;
                }
            }
        }
        self.width = width;
        self.height = height;
        self.configured = true;
        if let Some(index) = self.tasks.iter().position(|task| task.active && task.ready) {
            self.reveal_task(index);
        }
        self.request_redraw(qh);
    }
}

impl OutputHandler for RicePlate {
    fn output_state(&mut self) -> &mut OutputState {
        &mut self.outputs
    }
    fn new_output(&mut self, _: &Connection, qh: &QueueHandle<Self>, _: wl_output::WlOutput) {
        self.reflow_icons();
        self.sync_mirrors(qh);
    }
    fn update_output(&mut self, _: &Connection, qh: &QueueHandle<Self>, _: wl_output::WlOutput) {
        self.reflow_icons();
        self.sync_mirrors(qh);
    }
    fn output_destroyed(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        output: wl_output::WlOutput,
    ) {
        if self.desktop_keyboard_focus_lease.output_removed(&output) {
            self.close_desktop_keyboard_focus();
        }
        // Transient surfaces (Start menu, tray popup/menu, calendar) that lived
        // on the removed output are stranded by the compositor without a
        // reliable `closed`, and a stranded menu keeps keyboard focus: an
        // invisible Start menu would still launch its highlighted entry on
        // Return. They are closed; a fresh gesture reopens them on a live
        // output. One whose host output is a DIFFERENT, surviving output is
        // healthy and stays open. A host that cannot be resolved is treated
        // as the removed output (fail closed).
        let hosted_here = |layer_output: Option<&wl_output::WlOutput>| {
            layer_output
                .or(self.primary_output.as_ref())
                .is_none_or(|host| host == &output)
        };
        let host_of =
            |active: Option<&wl_surface::WlSurface>,
             layers: Vec<(&wl_surface::WlSurface, Option<&wl_output::WlOutput>)>| {
                active.is_none_or(|active| {
                    layers
                        .into_iter()
                        .find(|(surface, _)| *surface == active)
                        .is_none_or(|(_, layer_output)| hosted_here(layer_output))
                })
            };
        let close_menu = self.menu_state.visible
            && host_of(
                self.active_menu.as_ref(),
                self.menu_layer
                    .iter()
                    .chain(self.menu_mirrors.iter())
                    .map(|layer| (layer.surface.wl_surface(), layer.output.as_ref()))
                    .collect(),
            );
        let close_tray = (self.tray_menu_state.visible || self.active_tray_popup.is_some())
            && host_of(
                self.active_tray_popup.as_ref(),
                self.tray_popup_layer
                    .iter()
                    .map(|layer| (layer.surface.wl_surface(), layer.output.as_ref()))
                    .collect(),
            );
        let close_calendar = self.calendar_state.visible
            && host_of(
                self.active_calendar.as_ref(),
                self.calendar_layer
                    .iter()
                    .chain(self.calendar_mirrors.iter())
                    .map(|layer| (layer.surface.wl_surface(), layer.output.as_ref()))
                    .collect(),
            );
        if close_menu {
            self.set_menu_visible(false, qh);
        }
        if close_tray {
            self.set_tray_popup_visible(false, qh);
        }
        if close_calendar {
            self.set_calendar_visible(false, qh);
        }
        if self.primary_output.as_ref() == Some(&output) {
            self.primary_output = None;
        }
        for icon in &mut self.icon_layers {
            if icon.output.as_ref() == Some(&output) {
                icon.output = None;
            }
        }
        for icon in &mut self.file_layers {
            if icon.output.as_ref() == Some(&output) {
                icon.output = None;
            }
        }
        self.restore_file_drag(qh);
        self.primary_output_handoff.clear();
        self.reflow_icons();
        self.sync_mirrors(qh);
    }
}

impl SeatHandler for RicePlate {
    fn seat_state(&mut self) -> &mut SeatState {
        &mut self.seats
    }
    fn new_seat(&mut self, _: &Connection, _: &QueueHandle<Self>, seat: wl_seat::WlSeat) {
        self.seat_assignments.appeared(seat);
    }
    fn new_capability(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        seat: wl_seat::WlSeat,
        capability: Capability,
    ) {
        if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
            if capability == Capability::Keyboard {
                eprintln!("RicePlate: XDG seat keyboard announced: {seat:?}");
            } else if capability == Capability::Pointer {
                eprintln!("RicePlate: XDG seat pointer announced: {seat:?}");
            }
        }
        if capability == Capability::Keyboard && self.keyboard.is_none() {
            match self.seats.get_keyboard(qh, &seat, None) {
                Ok(keyboard) => {
                    self.seat_assignments.claim_keyboard(seat.clone());
                    self.clipboard.attach(&seat, qh);
                    if let Some(manager) = self.text_input_manager.as_ref() {
                        let input = manager.get_text_input(&seat, qh, ());
                        self.native_ime = Some(NativeIme {
                            seat: seat.clone(),
                            input,
                            focused_surface: None,
                            enabled_surface: None,
                            menu_view: None,
                            menu_query: String::new(),
                            menu_size: (0, 0),
                            committed_serial: 0,
                            pending: native_ime::Pending::default(),
                            composing: false,
                            recent_commit: None,
                        });
                    }
                    self.keyboard = Some(keyboard);
                }
                Err(error) => eprintln!("RicePlate: keyboard unavailable: {error}"),
            }
        }
        if capability == Capability::Touch && self.touch.is_none() {
            match self.seats.get_touch(qh, &seat) {
                Ok(touch) => self.touch = Some(touch),
                Err(error) => eprintln!("RicePlate: touch unavailable: {error}"),
            }
        }
        if capability == Capability::Pointer && self.pointer.is_none() {
            match self.seats.get_pointer(qh, &seat) {
                Ok(pointer) => {
                    self.seat_assignments.claim_pointer(seat.clone());
                    self.cursor_shape_device = self
                        .cursor_shape_manager
                        .as_ref()
                        .map(|manager| manager.get_pointer(&pointer, qh, ()));
                    self.pointer = Some(pointer);
                }
                Err(error) => eprintln!("RicePlate: pointer unavailable: {error}"),
            }
        }
    }
    fn remove_capability(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        seat: wl_seat::WlSeat,
        capability: Capability,
    ) {
        if capability == Capability::Touch {
            if let Some(touch) = self.touch.take() {
                touch.release();
            }
            self.touch_cancel(qh);
        }
        if capability == Capability::Pointer && self.seat_assignments.release_pointer(&seat) {
            // The pointer device vanished: the preceding wl_pointer.leave was
            // not the user moving to another surface.
            if let Some(focus) = self.desktop_keyboard_focus_layer.as_mut() {
                focus.pointer_leave_was_provisional();
            }
            if let Some(device) = self.cursor_shape_device.take() {
                device.destroy();
            }
            if let Some(pointer) = self.pointer.take() {
                pointer.release();
            }
            self.cancel_desktop_gestures();
            self.icon_drag = None;
            self.restore_file_drag(qh);
            self.desktop_selection.cancel();
            self.save_icon_positions();
        } else if capability == Capability::Keyboard
            && self.seat_assignments.release_keyboard(&seat)
        {
            self.desktop_keyboard_focus_lease.seat_removed(&seat);
            self.close_desktop_keyboard_focus();
            // A removed keyboard never sends release/modifier updates.
            self.selection_modifiers = Modifiers::default();
            self.desktop_selection.cancel();
            if let Some(ime) = self.native_ime.take() {
                ime.input.destroy();
            }
            self.clipboard.detach();
            self.dnd.cancel();
            if let Some(keyboard) = self.keyboard.take() {
                keyboard.release();
            }
            self.menu_focused = false;
            if self.menu_state.preedit.take().is_some() {
                self.redraw_menu(qh);
            }
            self.calendar_focused = false;
            self.luna_dialog_focused = false;
            self.keyboard_icon_surface = None;
            self.keyboard_widget_surface = None;
            self.pressed_widget = None;
            self.hovered_widget = None;
            if let Some(index) = self.focused_icon.take() {
                self.redraw_icon(index);
                self.save_icon_positions();
            }
            if let Some(index) = self.focused_widget.take() {
                self.redraw_widget(index);
            }
            self.focused_panel = None;
            self.focused_target = None;
            self.request_redraw(qh);
        }
    }
    fn remove_seat(&mut self, conn: &Connection, qh: &QueueHandle<Self>, seat: wl_seat::WlSeat) {
        // Some compositors remove a seat before the capability events.
        if self.seat_assignments.owns_pointer(&seat) {
            <Self as SeatHandler>::remove_capability(
                self,
                conn,
                qh,
                seat.clone(),
                Capability::Pointer,
            );
        }
        if self.seat_assignments.owns_keyboard(&seat) {
            <Self as SeatHandler>::remove_capability(
                self,
                conn,
                qh,
                seat.clone(),
                Capability::Keyboard,
            );
        }
        self.seat_assignments.forget_seat(&seat);
    }
}

impl KeyboardHandler for RicePlate {
    fn enter(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        keyboard: &wl_keyboard::WlKeyboard,
        surface: &wl_surface::WlSurface,
        _: u32,
        _: &[u32],
        _: &[Keysym],
    ) {
        if self.keyboard.as_ref() != Some(keyboard) {
            return;
        }
        if self.active_tray_popup.is_some()
            && std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1")
        {
            // Only surface categories; no user input or remote D-Bus strings.
            let owner = if self.active_tray_popup.as_ref() == Some(surface) {
                "tray-popup"
            } else if self.layer.wl_surface() == surface {
                "primary-panel"
            } else if self
                .menu_layer
                .as_ref()
                .is_some_and(|layer| layer.surface.wl_surface() == surface)
            {
                "native-menu"
            } else {
                "other"
            };
            eprintln!("RicePlate: SNI keyboard entered {owner}");
        }
        if let Some(seat) = self.seat_assignments.keyboard_owner().cloned() {
            if self.desktop_keyboard_focus_layer.is_some()
                && self
                    .desktop_keyboard_focus_layer
                    .as_ref()
                    .is_some_and(|layer| layer.surface.wl_surface() != surface)
                && std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1")
            {
                eprintln!("RicePlate: XDG focus lease observed keyboard enter elsewhere");
            }
            if self
                .desktop_keyboard_focus_lease
                .compositor_enter(&seat, surface)
            {
                // Exclusive is needed only for acquiring initial focus from
                // labwc when Bottom-layer desktop icons cannot focus directly.
                // (A panel lease is the exception, see DesktopFocusKind: on
                // labwc >= 0.7.2 the downgrade makes the compositor drop the
                // keyboard it just granted; it is released on pointer leave.)
                // Downgrade the confirmed, 8px temporary Overlay surface to
                // OnDemand immediately. Retaining Exclusive here can prevent
                // ordinary XDG toplevels from obtaining keyboard focus even
                // after they map and receive a real pointer gesture.
                // Ownership still requires the exact compositor-confirmed
                // wl_keyboard.enter, and Leave always revokes the lease.
                if let Some(focus) = self.desktop_keyboard_focus_layer.as_ref() {
                    if focus.surface.wl_surface() == surface
                        && focus.target.kind().downgrades_to_on_demand()
                    {
                        focus
                            .surface
                            .set_keyboard_interactivity(KeyboardInteractivity::OnDemand);
                        focus.surface.commit();
                    }
                }
                if std::env::var("RICEBOWL_DE_TRACE_FOCUS").as_deref() == Ok("1") {
                    match self
                        .desktop_keyboard_focus_layer
                        .as_ref()
                        .map(|l| &l.target)
                    {
                        Some(DesktopFocusTarget::File(_)) => {
                            eprintln!("RicePlate: compositor confirmed XDG file keyboard focus")
                        }
                        Some(DesktopFocusTarget::Shortcut(_)) => eprintln!(
                            "RicePlate: compositor confirmed Luna shortcut keyboard focus"
                        ),
                        Some(DesktopFocusTarget::Panel(_)) => {
                            eprintln!("RicePlate: compositor confirmed panel keyboard focus")
                        }
                        None => {}
                    }
                }
            } else if self.desktop_keyboard_focus_layer.is_some()
                && self.desktop_keyboard_focus_lease.phase() == input_core::DesktopFocusPhase::Idle
            {
                self.close_desktop_keyboard_focus();
            }
        }
        self.luna_dialog_focused = self
            .luna_dialog
            .as_ref()
            .is_some_and(|dialog| dialog.surface.wl_surface() == surface);
        if self.luna_dialog_focused && std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!("RicePlate: Luna Run/Help keyboard enter");
        }
        self.context_focused = self
            .desktop_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == surface);
        self.file_context_focused = self
            .file_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == surface);
        self.task_menu_focused = self
            .task_menu
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == surface);
        self.menu_focused = self.menu_state.visible && self.active_menu.as_ref() == Some(surface);
        self.sync_menu_ime(ChangeCause::Other);
        self.calendar_focused =
            self.calendar_state.visible && self.active_calendar.as_ref() == Some(surface);
        self.tray_popup_focused =
            self.tray_popup_open() && self.active_tray_popup.as_ref() == Some(surface);
        if self.tray_popup_focused && std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1")
        {
            eprintln!("RicePlate: compositor confirmed tray popup keyboard focus");
        }
        if let Some((mirror, width, offset)) = self.panel_geometry(surface) {
            let groups = self.grouped_tasks();
            let active = groups.iter().position(|group| group.active);
            self.focused_panel = Some(surface.clone());
            self.focused_target = task_navigation::initial(
                &self.recipe,
                width,
                groups.len(),
                active,
                self.tray_keyboard_slots(),
            );
            let next = task_navigation::reveal(
                &self.recipe,
                width,
                groups.len(),
                offset,
                self.focused_target,
            );
            if let Some(index) = mirror {
                self.mirrors[index].task_offset = next;
            } else {
                self.task_offset = next;
            }
            self.request_redraw(qh);
        } else if self.focused_panel.take().is_some() {
            self.focused_target = None;
            self.request_redraw(qh);
        }
        let next = self
            .icon_layers
            .iter()
            .position(|icon| icon.surface.wl_surface() == surface && icon.placed.is_some());
        self.keyboard_icon_surface = next.map(|_| surface.clone());
        if self.focused_icon != next {
            let previous = self.focused_icon;
            self.focused_icon = next;
            // The focused surface is not necessarily selected: pointer focus
            // arrives before the Ctrl-click. Selecting on focus-enter would
            // silently invert a fresh Ctrl-toggle. Pointer press and explicit
            // keyboard navigation own selection changes instead.
            if let Some(index) = previous {
                self.redraw_icon(index);
            }
            if let Some(index) = next {
                self.redraw_icon(index);
            }
            self.save_icon_positions();
        }
        let next_widget = self.widget_layers.iter().position(|layer| {
            layer.surface.wl_surface() == surface
                && layer.placed.is_some()
                && self
                    .recipe
                    .composition
                    .as_ref()
                    .and_then(|composition| composition.widgets.get(layer.recipe_index))
                    .is_some_and(|widget| {
                        matches!(&widget.kind, recipe::DesktopWidgetKind::Action(_))
                    })
        });
        self.keyboard_widget_surface = next_widget.map(|_| surface.clone());
        if self.focused_widget != next_widget {
            let previous = self.focused_widget;
            self.focused_widget = next_widget;
            if let Some(index) = previous {
                self.redraw_widget(index);
            }
            if let Some(index) = next_widget {
                self.redraw_widget(index);
            }
        }
    }

    fn leave(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        keyboard: &wl_keyboard::WlKeyboard,
        surface: &wl_surface::WlSurface,
        _: u32,
    ) {
        if self.keyboard.as_ref() != Some(keyboard) {
            return;
        }
        // Closing the ephemeral 8px desktop keyboard focus on the next mouse
        // Press generates an asynchronous wl_keyboard.leave. That event must
        // NOT erase the preceding mouse Release: otherwise a normal second
        // click can never be recognized as a double-click with a connected
        // keyboard. Different application/menu surfaces still invalidate it.
        // labwc >= 0.7.2 also focuses the clicked (OnDemand) shortcut layer
        // itself; RicePlate's own pending focus request then moves the
        // keyboard away from it. That Leave is not a foreign focus change.
        let temporary_desktop_leave = self.desktop_keyboard_focus_lease.was_last_surface(surface)
            || (self.desktop_keyboard_focus_lease.phase()
                == input_core::DesktopFocusPhase::AwaitingCompositor
                && self
                    .icon_layers
                    .iter()
                    .any(|layer| layer.surface.wl_surface() == surface));
        if let Some(seat) = self.seat_assignments.keyboard_owner().cloned() {
            if self
                .desktop_keyboard_focus_lease
                .compositor_leave(&seat, surface)
            {
                self.close_desktop_keyboard_focus();
            }
        }
        // Never retain Ctrl/Shift after compositor keyboard focus leaves.
        self.selection_modifiers = Modifiers::default();
        if !temporary_desktop_leave {
            self.desktop_selection.cancel();
        }
        if self
            .luna_dialog
            .as_ref()
            .is_some_and(|dialog| dialog.surface.wl_surface() == surface)
        {
            // A modal Run/Help dialog outlives temporary keyboard-seat
            // handovers (notably virtual-keyboard disconnect/reconnect).
            // Closing on wl_keyboard.leave silently discarded typed input
            // before the next input device could regain focus. Escape,
            // Cancel, successful Run, compositor close and session teardown
            // remain explicit, bounded dismissal paths.
            self.luna_dialog_focused = false;
            self.clipboard.cancel_paste();
            if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                eprintln!("RicePlate: Luna Run/Help keyboard leave, dialog retained");
            }
        }
        if self
            .desktop_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == surface)
            && self.context_focused
        {
            self.close_desktop_context();
        }
        if self
            .file_context
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == surface)
            && self.file_context_focused
        {
            self.close_file_context();
        }
        if self
            .task_menu
            .as_ref()
            .is_some_and(|menu| menu.surface.wl_surface() == surface)
            && self.task_menu_focused
        {
            self.close_task_menu();
        }
        if self.active_menu.as_ref() == Some(surface) && self.menu_focused {
            self.menu_focus_dismissed_at = Some(Instant::now());
            self.set_menu_visible(false, qh);
        }
        if self.active_calendar.as_ref() == Some(surface) && self.calendar_focused {
            self.set_calendar_visible(false, qh);
        }
        if self.active_tray_popup.as_ref() == Some(surface) && self.tray_popup_focused {
            self.set_tray_popup_visible(false, qh);
        }
        if self.keyboard_icon_surface.as_ref() == Some(surface) {
            self.keyboard_icon_surface = None;
            if let Some(index) = self.focused_icon.take() {
                self.redraw_icon(index);
            }
            self.save_icon_positions();
        }
        if self.keyboard_widget_surface.as_ref() == Some(surface) {
            self.keyboard_widget_surface = None;
            if let Some(index) = self.focused_widget.take() {
                self.redraw_widget(index);
            }
        }
        if self.focused_panel.as_ref() == Some(surface) {
            self.focused_panel = None;
            self.focused_target = None;
            self.request_redraw(qh);
        }
    }

    fn press_key(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        keyboard: &wl_keyboard::WlKeyboard,
        serial: u32,
        event: KeyEvent,
    ) {
        if self.keyboard.as_ref() != Some(keyboard) {
            return;
        }
        if event.keysym == Keysym::Escape && self.cancel_desktop_gestures() {
            return;
        }
        if self.dispatch_desktop_keyboard_focus(&event, qh) {
            return;
        }
        if self.luna_dialog_focused
            && self
                .luna_dialog
                .as_ref()
                .is_some_and(|dialog| dialog.state.is_session())
        {
            // LX3 Turn Off / Log Off: buttons only, no text and no IME.
            // Tab/arrows move focus, Enter/Space activate, Esc cancels.
            let shift = self.selection_modifiers.shift;
            let key = match event.keysym {
                Keysym::Escape => Some(luna_dialog::SessionKey::Cancel),
                Keysym::ISO_Left_Tab => Some(luna_dialog::SessionKey::Previous),
                Keysym::Tab if shift => Some(luna_dialog::SessionKey::Previous),
                Keysym::Tab | Keysym::Right | Keysym::Down => Some(luna_dialog::SessionKey::Next),
                Keysym::Left | Keysym::Up => Some(luna_dialog::SessionKey::Previous),
                Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                    Some(luna_dialog::SessionKey::Activate)
                }
                _ => None,
            };
            if let Some(key) = key {
                let outcome = self
                    .luna_dialog
                    .as_mut()
                    .map_or(luna_dialog::Outcome::Ignored, |dialog| {
                        dialog.state.session_key(key, shift)
                    });
                if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                    if let Some(dialog) = self.luna_dialog.as_ref() {
                        eprintln!(
                            "RicePlate: Luna session dialog key={key:?} focus={} outcome={outcome:?}",
                            dialog.state.focus
                        );
                    }
                }
                self.apply_session_outcome(outcome);
            }
            return;
        }
        if self.luna_dialog_focused {
            let current_dialog = self
                .luna_dialog
                .as_ref()
                .map(|layer| layer.surface.wl_surface());
            // While composing, native editor commands must not mutate the
            // underlying Run/Rename text. After Done, Escape is *never* a
            // stale keyboard echo: it must close the dialog immediately.
            let escape_key = event.keysym == Keysym::Escape;
            let editor_control = matches!(
                event.keysym,
                Keysym::Return
                    | Keysym::KP_Enter
                    | Keysym::Escape
                    | Keysym::BackSpace
                    | Keysym::Delete
                    | Keysym::Left
                    | Keysym::Right
                    | Keysym::Home
                    | Keysym::End
            ) || (self.selection_modifiers.ctrl
                && matches!(
                    event.keysym,
                    Keysym::a
                        | Keysym::A
                        | Keysym::c
                        | Keysym::C
                        | Keysym::x
                        | Keysym::X
                        | Keysym::v
                        | Keysym::V
                ));
            let return_key = matches!(event.keysym, Keysym::Return | Keysym::KP_Enter);
            // Compare a possible keyboard echo with the *actual* IME commit.
            // A different key immediately after Done is genuine user input.
            // Never classify Ctrl/Alt or editing controls as printable echoes.
            let echo_text = if editor_control
                || self.selection_modifiers.ctrl
                || self.selection_modifiers.alt
            {
                None
            } else {
                event
                    .utf8
                    .as_deref()
                    .filter(|text| !text.is_empty() && text.chars().all(|c| !c.is_control()))
            };
            let ime_handling_text = self.native_ime.as_mut().is_some_and(|ime| {
                ime.enabled_surface.is_some()
                    && ime.enabled_surface.as_ref() == current_dialog
                    && native_ime::owns_keyboard_edit(
                        ime.composing,
                        &mut ime.recent_commit,
                        Instant::now(),
                        echo_text,
                        return_key,
                        editor_control,
                        escape_key,
                    )
            });
            if ime_handling_text && editor_control {
                return;
            }
            // Do not log keysyms or UTF-8 from the Run dialog: they can
            // contain sensitive commands. Test diagnostics report only
            // cursor and character count after an edit below.
            let mut execute = false;
            let mut repaint = false;
            match event.keysym {
                Keysym::Escape => {
                    self.close_luna_dialog();
                    return;
                }
                Keysym::a | Keysym::A if self.selection_modifiers.ctrl => {
                    if let Some(dialog) = self.luna_dialog.as_mut() {
                        repaint = dialog.state.select_all();
                    }
                }
                Keysym::c | Keysym::C
                    if self.selection_modifiers.ctrl && !self.selection_modifiers.alt =>
                {
                    let selected = self
                        .luna_dialog
                        .as_ref()
                        .and_then(|dialog| dialog.state.selected_text())
                        .map(str::to_owned);
                    if let Some(text) = selected {
                        if !self.clipboard.copy(&text, serial, qh) {
                            if let Some(dialog) = self.luna_dialog.as_mut() {
                                dialog.state.notice = Some("Clipboard unavailable");
                                repaint = true;
                            }
                        }
                    }
                }
                Keysym::x | Keysym::X
                    if self.selection_modifiers.ctrl && !self.selection_modifiers.alt =>
                {
                    let selected = self
                        .luna_dialog
                        .as_ref()
                        .and_then(|dialog| dialog.state.selected_text())
                        .map(str::to_owned);
                    if let Some(text) = selected {
                        if self.clipboard.copy(&text, serial, qh) {
                            if let Some(dialog) = self.luna_dialog.as_mut() {
                                repaint = dialog.state.cut_selected();
                            }
                        } else if let Some(dialog) = self.luna_dialog.as_mut() {
                            dialog.state.notice = Some("Clipboard unavailable");
                            repaint = true;
                        }
                    }
                }
                Keysym::v | Keysym::V
                    if self.selection_modifiers.ctrl && !self.selection_modifiers.alt =>
                {
                    let accepted = self.luna_dialog.as_ref().is_some_and(|dialog| {
                        matches!(
                            dialog.state.kind,
                            luna_dialog::Kind::Run | luna_dialog::Kind::FileRename
                        ) && dialog.state.preedit.is_none()
                            && self
                                .clipboard
                                .begin_paste(dialog.surface.wl_surface(), &dialog.state)
                    });
                    if !accepted {
                        if let Some(dialog) = self.luna_dialog.as_mut() {
                            dialog.state.notice = Some("Clipboard has no text");
                            repaint = true;
                        }
                    }
                }
                Keysym::Return | Keysym::KP_Enter => execute = true,
                // P2-3: Up/Down recall Run history; Alt+B is Browse...
                Keysym::Up | Keysym::Down => {
                    if let Some(dialog) = self.luna_dialog.as_mut() {
                        repaint = dialog.state.history_step(event.keysym == Keysym::Up);
                    }
                }
                Keysym::b | Keysym::B
                    if self.selection_modifiers.alt && !self.selection_modifiers.ctrl =>
                {
                    self.browse_run();
                }
                Keysym::BackSpace => {
                    if let Some(dialog) = self.luna_dialog.as_mut() {
                        repaint = dialog.state.erase();
                    }
                }
                Keysym::Delete => {
                    if let Some(dialog) = self.luna_dialog.as_mut() {
                        repaint = dialog.state.delete();
                    }
                }
                Keysym::Left | Keysym::Right | Keysym::Home | Keysym::End => {
                    if let Some(dialog) = self.luna_dialog.as_mut() {
                        repaint = dialog.state.move_cursor_select(
                            match event.keysym {
                                Keysym::Left => luna_dialog::CursorMove::Left,
                                Keysym::Right => luna_dialog::CursorMove::Right,
                                Keysym::Home => luna_dialog::CursorMove::Home,
                                _ => luna_dialog::CursorMove::End,
                            },
                            self.selection_modifiers.shift,
                        );
                    }
                }
                _ => {
                    if !ime_handling_text
                        && !self.selection_modifiers.ctrl
                        && !self.selection_modifiers.alt
                    {
                        if let (Some(dialog), Some(text)) =
                            (self.luna_dialog.as_mut(), event.utf8.as_deref())
                        {
                            // Ctrl/Alt shortcuts must never be interpreted as
                            // literal text; only real printable key commits
                            // can replace a selected command or file name.
                            repaint = dialog.state.commit_text(text);
                        }
                    }
                }
            }
            if execute {
                self.execute_luna_dialog(qh);
            } else if repaint {
                // Any intervening local edit, caret move or selection update
                // invalidates an asynchronous paste that began earlier.
                self.clipboard.cancel_paste();
                self.redraw_luna_dialog();
                self.refresh_ime_state(ChangeCause::Other);
            }
            if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                if let Some(dialog) = self.luna_dialog.as_ref() {
                    // No command text in logs: only non-sensitive edit state
                    // for compositor/virtual-keyboard regression diagnosis.
                    eprintln!(
                        "RicePlate: Luna Run edit chars={} caret={}",
                        dialog.state.input.chars().count(),
                        dialog.state.cursor
                    );
                }
            }
            return;
        }
        if self.task_menu_focused {
            let mut invoke = None;
            let mut redraw = false;
            if let Some(menu) = self.task_menu.as_mut() {
                match event.keysym {
                    Keysym::Escape => {
                        self.close_task_menu();
                        return;
                    }
                    Keysym::Up | Keysym::ISO_Left_Tab => {
                        menu.selected = task_menu::navigate(menu.selected, -1, menu.state);
                        redraw = true;
                    }
                    Keysym::Down | Keysym::Tab => {
                        menu.selected = task_menu::navigate(menu.selected, 1, menu.state);
                        redraw = true;
                    }
                    Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                        invoke = Some(menu.selected)
                    }
                    other => {
                        // P2-4: the underlined letter runs its enabled row.
                        if let Some(row) = other
                            .key_char()
                            .and_then(|key| task_menu::mnemonic_row(key, menu.state))
                        {
                            menu.selected = row;
                            invoke = Some(row);
                        }
                    }
                }
            }
            if let Some(row) = invoke {
                self.choose_task_menu(row, qh);
            } else if redraw {
                self.redraw_task_menu();
            }
            return;
        }
        if self.file_context_focused {
            let mut invoke = None;
            let mut redraw = false;
            if let Some(menu) = self.file_context.as_mut() {
                if menu.properties.is_some() {
                    match event.keysym {
                        Keysym::Escape
                        | Keysym::BackSpace
                        | Keysym::Return
                        | Keysym::KP_Enter
                        | Keysym::space => {
                            menu.properties = None;
                            menu.back_hovered = false;
                            menu.back_pressed = false;
                            redraw = true;
                        }
                        _ => {}
                    }
                } else {
                    match event.keysym {
                        Keysym::Escape => {
                            self.close_file_context();
                            return;
                        }
                        Keysym::Up | Keysym::ISO_Left_Tab | Keysym::Down | Keysym::Tab => {
                            let delta = if matches!(event.keysym, Keysym::Up | Keysym::ISO_Left_Tab)
                            {
                                -1
                            } else {
                                1
                            };
                            menu.selected =
                                desktop_file_menu::navigate(menu.selected, delta, menu.kind);
                            redraw = true;
                        }
                        Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                            invoke = Some(menu.selected)
                        }
                        _ => {}
                    }
                }
            }
            if let Some(item) = invoke {
                self.choose_file_context(item, qh);
            } else if redraw {
                self.redraw_file_context();
            }
            return;
        }
        if self.context_focused {
            if self
                .desktop_context
                .as_ref()
                .is_some_and(|menu| menu.properties)
            {
                match event.keysym {
                    Keysym::Escape
                    | Keysym::BackSpace
                    | Keysym::Return
                    | Keysym::KP_Enter
                    | Keysym::space => {
                        if let Some(menu) = self.desktop_context.as_mut() {
                            menu.properties = false;
                            menu.back_hovered = false;
                            menu.back_pressed = false;
                        }
                        self.context_generation = self.context_generation.wrapping_add(1);
                        self.redraw_desktop_context();
                    }
                    _ => {}
                }
                return;
            }
            if self.desktop_context.as_ref().is_some_and(|menu| menu.root) {
                use desktop_context::RootKey;
                let mut chosen = None;
                let mut changed = false;
                let mut close = false;
                if let Some(menu) = self.desktop_context.as_mut() {
                    let rm = &mut menu.root_menu;
                    match event.keysym {
                        Keysym::Escape => {
                            if rm.escape() {
                                changed = true;
                            } else {
                                close = true;
                            }
                        }
                        Keysym::Up | Keysym::ISO_Left_Tab => {
                            rm.key(RootKey::Up);
                            changed = true;
                        }
                        Keysym::Down | Keysym::Tab => {
                            rm.key(RootKey::Down);
                            changed = true;
                        }
                        Keysym::Right => {
                            rm.key(RootKey::Right);
                            changed = true;
                        }
                        Keysym::Left => {
                            rm.key(RootKey::Left);
                            changed = true;
                        }
                        Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                            chosen = rm.activate_command();
                            changed = chosen.is_none();
                        }
                        other => {
                            // P2-4: mnemonic letters at the visible level.
                            if let Some(key) = other.key_char() {
                                let before = *rm;
                                chosen = rm.mnemonic_command(key);
                                changed = chosen.is_none() && *rm != before;
                            }
                        }
                    }
                }
                if close {
                    self.close_desktop_context();
                } else if let Some(command) = chosen {
                    self.choose_desktop_root_command(command, qh);
                } else if changed {
                    self.redraw_desktop_context();
                }
                return;
            }
            let mut action = None;
            let mut changed = false;
            match event.keysym {
                Keysym::Escape => {
                    self.close_desktop_context();
                    return;
                }
                Keysym::Up | Keysym::ISO_Left_Tab | Keysym::Down | Keysym::Tab => {
                    if let Some(menu) = self.desktop_context.as_mut() {
                        let delta = if matches!(event.keysym, Keysym::Up | Keysym::ISO_Left_Tab) {
                            -1
                        } else {
                            1
                        };
                        menu.selected = desktop_context::navigate(
                            menu.selected,
                            delta,
                            menu.can_move,
                            menu.can_reset,
                        );
                        changed = true;
                    }
                }
                Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                    action = self.desktop_context.as_ref().map(|menu| menu.selected);
                }
                _ => {}
            }
            if let Some(action) = action {
                self.choose_desktop_context(action, qh);
            } else if changed {
                self.redraw_desktop_context();
            }
            return;
        }
        if self.tray_popup_state.visible && self.tray_popup_focused {
            let count = self.tray_state.entries.len();
            match event.keysym {
                Keysym::Up | Keysym::ISO_Left_Tab => self.tray_popup_state.select(-1, count),
                Keysym::Down | Keysym::Tab => self.tray_popup_state.select(1, count),
                Keysym::Prior => self.tray_popup_state.page(-1, count),
                Keysym::Next => self.tray_popup_state.page(1, count),
                Keysym::Return
                | Keysym::KP_Enter
                | Keysym::space
                | Keysym::Menu
                | Keysym::Right => {
                    let index = self.tray_popup_state.selected;
                    let position = self
                        .active_tray_popup
                        .as_ref()
                        .map(|surface| self.tray_screen_position(surface, (44.0, 60.0)))
                        .unwrap_or((0, 0));
                    if let Some(surface) = self.active_tray_popup.clone() {
                        let button = if matches!(event.keysym, Keysym::Menu | Keysym::Right) {
                            BTN_RIGHT
                        } else {
                            BTN_LEFT
                        };
                        self.activate_tray_entry(index, button, position, &surface, qh);
                        if !self.tray_menu_state.visible {
                            self.set_tray_popup_visible(false, qh);
                        }
                    }
                    return;
                }
                Keysym::Escape => {
                    self.set_tray_popup_visible(false, qh);
                    return;
                }
                _ => return,
            }
            self.redraw_tray_popup();
            return;
        }
        if self.tray_menu_state.visible && self.tray_popup_focused {
            if let Some(kind) = self.luna_card_kind() {
                if self
                    .luna_card
                    .as_ref()
                    .is_some_and(|card| card.prompt.is_some())
                {
                    let text = event.utf8.clone().unwrap_or_default();
                    let key = match event.keysym {
                        Keysym::Return | Keysym::KP_Enter => Some(luna_popups::PromptKey::Enter),
                        Keysym::Escape => Some(luna_popups::PromptKey::Escape),
                        Keysym::BackSpace => Some(luna_popups::PromptKey::Backspace),
                        _ if !self.selection_modifiers.ctrl && !self.selection_modifiers.alt => {
                            Some(luna_popups::PromptKey::Text(&text))
                        }
                        _ => None,
                    };
                    if let Some(key) = key {
                        self.handle_wifi_prompt_key(key);
                    }
                    return;
                }
                if self.handle_luna_card_key(kind, event.keysym, qh) {
                    return;
                }
            }
            match event.keysym {
                Keysym::Up | Keysym::ISO_Left_Tab => self.tray_menu_state.select(-1),
                Keysym::Down | Keysym::Tab => self.tray_menu_state.select(1),
                Keysym::Prior => self.tray_menu_state.page(-1),
                Keysym::Next => self.tray_menu_state.page(1),
                Keysym::Return | Keysym::KP_Enter | Keysym::space | Keysym::Right => {
                    self.choose_tray_menu_row(self.tray_menu_state.selected, qh);
                    return;
                }
                Keysym::Left | Keysym::BackSpace => {
                    self.back_tray_menu(qh);
                    return;
                }
                Keysym::Escape => {
                    self.set_tray_popup_visible(false, qh);
                    return;
                }
                _ => return,
            }
            self.redraw_tray_popup();
            return;
        }
        if self.calendar_state.visible && self.calendar_focused {
            match event.keysym {
                Keysym::Left => self.calendar_state.move_selection(-1),
                Keysym::Right => self.calendar_state.move_selection(1),
                Keysym::Up => self.calendar_state.move_selection(-7),
                Keysym::Down => self.calendar_state.move_selection(7),
                Keysym::Prior => self.calendar_state.shift(-1),
                Keysym::Next => self.calendar_state.shift(1),
                Keysym::Home => self.calendar_state.go_today(Local::now().date_naive()),
                Keysym::Escape => {
                    self.set_calendar_visible(false, qh);
                    return;
                }
                _ => return,
            }
            self.redraw_calendar(qh);
            return;
        }
        if self.handle_panel_key(event.keysym, qh) {
            return;
        }
        if let Some(index) = self
            .focused_icon
            .filter(|_| self.keyboard_icon_surface.is_some())
        {
            match event.keysym {
                Keysym::Tab | Keysym::ISO_Left_Tab => {
                    let output = self.icon_layers[index].bound_output.as_ref();
                    let visible: Vec<_> = self
                        .icon_layers
                        .iter()
                        .map(|icon| icon.placed.is_some() && icon.bound_output.as_ref() == output)
                        .collect();
                    let delta = if event.keysym == Keysym::ISO_Left_Tab {
                        -1
                    } else {
                        1
                    };
                    if let Some(next) = desktop_layout::navigate(&visible, index, delta) {
                        self.focused_icon = Some(next);
                        let mode = if self.selection_modifiers.shift
                            && self.recipe.id == "xp-luna-columns"
                        {
                            desktop_selection::Mode::Range
                        } else {
                            desktop_selection::Mode::Replace
                        };
                        self.select_luna_icon_mode(next, mode);
                        self.redraw_icon(index);
                        self.redraw_icon(next);
                    }
                }
                Keysym::a | Keysym::A
                    if self.selection_modifiers.ctrl && self.recipe.id == "xp-luna-columns" =>
                {
                    self.select_all_luna_icons(index);
                }
                Keysym::space
                    if self.selection_modifiers.ctrl && self.recipe.id == "xp-luna-columns" =>
                {
                    self.select_luna_icon_mode(index, desktop_selection::Mode::Toggle);
                }
                Keysym::Menu if self.recipe.id == "xp-luna-columns" => {
                    self.open_desktop_context(index, (52.0, 42.0), qh);
                }
                Keysym::F10
                    if self.recipe.id == "xp-luna-columns" && self.selection_modifiers.shift =>
                {
                    // Standard keyboard equivalent of the context-menu key.
                    // The popup still targets just the focused shortcut.
                    self.open_desktop_context(index, (52.0, 42.0), qh);
                }
                Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                    let action = self.recipe.desktop_icons[self.icon_layers[index].recipe_index]
                        .action
                        .clone();
                    self.activate_action(&action, qh);
                }
                Keysym::Left | Keysym::Right | Keysym::Up | Keysym::Down => {
                    // One grid cell per key press; a blocked or off-screen
                    // neighbour leaves the icon where it is.
                    if let Some((x, y)) = self.icon_layers[index].placed {
                        let (step_x, step_y) = (
                            recipe::ICON_WIDTH + desktop_pointer::GRID_GAP,
                            recipe::ICON_HEIGHT + desktop_pointer::GRID_GAP,
                        );
                        let wanted = match event.keysym {
                            Keysym::Left => x.checked_sub(step_x).map(|x| (x, y)),
                            Keysym::Right => Some((x + step_x, y)),
                            Keysym::Up => y.checked_sub(step_y).map(|y| (x, y)),
                            _ => Some((x, y + step_y)),
                        };
                        if let Some(wanted) = wanted {
                            self.step_icon_to_cell(index, wanted);
                        }
                    }
                }
                Keysym::F6 => self.assign_icon_to_next_output(index),
                Keysym::F7 => self.mirror_icon_on_all_outputs(index),
                Keysym::Escape => {
                    self.clear_luna_selection();
                    self.save_icon_positions();
                }
                _ => {}
            }
            return;
        }
        if let Some(index) = self
            .focused_widget
            .filter(|_| self.keyboard_widget_surface.is_some())
        {
            match event.keysym {
                Keysym::Tab | Keysym::ISO_Left_Tab => {
                    let output = self.widget_layers[index].bound_output.as_ref();
                    let visible: Vec<_> = self
                        .widget_layers
                        .iter()
                        .enumerate()
                        .map(|(candidate, layer)| {
                            layer.bound_output.as_ref() == output
                                && self.widget_action(candidate).is_some()
                        })
                        .collect();
                    let delta = if event.keysym == Keysym::ISO_Left_Tab {
                        -1
                    } else {
                        1
                    };
                    if let Some(next) = desktop_layout::navigate(&visible, index, delta) {
                        self.focused_widget = Some(next);
                        self.redraw_widget(index);
                        self.redraw_widget(next);
                    }
                }
                Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                    if let Some(action) = self.widget_action(index).map(str::to_owned) {
                        if self.desktop_action_enabled(&action) {
                            self.activate_action(&action, qh);
                        }
                    }
                }
                _ => {}
            }
            return;
        }
        if !self.menu_state.visible || !self.menu_focused {
            return;
        }
        if self.notification_state.open {
            let size = self.active_menu_size();
            let compact = native_menu::compact_layout(size);
            let page_rows = if compact {
                ricepop::compact_rows(size)
            } else {
                ricepop::VISIBLE_ROWS
            };
            let page_actions = if compact {
                ricepop::compact_action_rows(size)
            } else {
                ricepop::VISIBLE_ROWS
            };
            let detail = self.notification_state.detail_id.is_some();
            match event.keysym {
                Keysym::Escape | Keysym::BackSpace => {
                    if detail {
                        self.notification_state.close_detail();
                    } else {
                        self.notification_state.close();
                    }
                }
                Keysym::Left if !detail => self.notification_state.select_tab(false),
                Keysym::Right if !detail => self.notification_state.select_tab(true),
                Keysym::Left if detail => {
                    if compact {
                        self.notification_state.change_compact_body_page(-1, size);
                    } else {
                        self.notification_state.change_body_page(-1);
                    }
                }
                Keysym::Right if detail => {
                    if compact {
                        self.notification_state.change_compact_body_page(1, size);
                    } else {
                        self.notification_state.change_body_page(1);
                    }
                }
                Keysym::Up => {
                    if detail {
                        self.notification_state.select_action(-1);
                    } else {
                        self.notification_state.select(-1);
                    }
                }
                Keysym::Down | Keysym::Tab => {
                    if detail {
                        self.notification_state.select_action(1);
                    } else {
                        self.notification_state.select(1);
                    }
                }
                Keysym::ISO_Left_Tab => {
                    if detail {
                        self.notification_state.select_action(-1);
                    } else {
                        self.notification_state.select(-1);
                    }
                }
                Keysym::Prior => {
                    if detail {
                        self.notification_state
                            .select_action(-(page_actions as isize));
                    } else {
                        self.notification_state.select(-(page_rows as isize));
                    }
                }
                Keysym::Next => {
                    if detail {
                        self.notification_state.select_action(page_actions as isize);
                    } else {
                        self.notification_state.select(page_rows as isize);
                    }
                }
                Keysym::r | Keysym::R => {
                    self.request_notifications(NotificationIntent::Refresh, qh);
                    return;
                }
                Keysym::Delete => {
                    if let Some(id) = self.notification_state.selected_id() {
                        self.request_notifications(NotificationIntent::Dismiss(id), qh);
                    }
                    return;
                }
                Keysym::Return | Keysym::KP_Enter => {
                    if detail {
                        if let Some((id, key)) = self
                            .notification_state
                            .selected_action()
                            .map(|(id, action)| (id, action.key.clone()))
                        {
                            self.request_notifications(NotificationIntent::Invoke(id, key), qh);
                        }
                        return;
                    }
                    self.notification_state
                        .open_detail(self.notification_state.selected);
                }
                _ => return,
            }
            self.redraw_menu(qh);
            return;
        }
        let Some(menu) = self.recipe.menu.as_ref() else {
            return;
        };
        if let Some(ime) = self
            .native_ime
            .as_mut()
            .filter(|ime| ime.menu_view.is_some())
        {
            // Candidate navigation, text and the accepting Return belong to
            // the IME while it composes. Escape still dismisses the menu view.
            if event.keysym != Keysym::Escape
                && (ime.composing
                    || native_ime::suppress_keyboard_echo(
                        false,
                        &mut ime.recent_commit,
                        Instant::now(),
                        event.utf8.as_deref(),
                        matches!(event.keysym, Keysym::Return | Keysym::KP_Enter),
                    ))
            {
                return;
            }
        }
        let active_compact = self
            .active_menu
            .as_ref()
            .and_then(|active| {
                self.menu_layer
                    .iter()
                    .chain(self.menu_mirrors.iter())
                    .find(|layer| layer.surface.wl_surface() == active)
            })
            .filter(|layer| native_menu::compact_layout(layer.size))
            .map(|layer| native_menu::compact_visible_actions(layer.size));
        let visible_rows = active_compact.unwrap_or(native_menu::VISIBLE_ACTIONS);
        if active_compact.is_none() && menu.start.is_some() {
            let key = match event.keysym {
                Keysym::Up => Some(native_menu::StartKey::Up),
                Keysym::Down => Some(native_menu::StartKey::Down),
                Keysym::Left => Some(native_menu::StartKey::Left),
                Keysym::Right => Some(native_menu::StartKey::Right),
                Keysym::Return | Keysym::KP_Enter => Some(native_menu::StartKey::Activate),
                Keysym::Escape => Some(native_menu::StartKey::Escape),
                Keysym::Tab | Keysym::ISO_Left_Tab => Some(native_menu::StartKey::Tab),
                _ => None,
            };
            if let Some(outcome) = key.and_then(|key| self.menu_state.start_key(menu, key)) {
                self.start_outcome(outcome, qh);
                return;
            }
        }
        let action = match event.keysym {
            Keysym::Escape => {
                if self.menu_state.back() {
                    None
                } else {
                    self.set_menu_visible(false, qh);
                    return;
                }
            }
            Keysym::BackSpace => {
                self.menu_state.backspace();
                None
            }
            Keysym::F2 => {
                toggle_menu_pin(&mut self.menu_state, &self.recipe.id, menu);
                None
            }
            Keysym::F3 => {
                self.menu_state.show_saved();
                None
            }
            Keysym::slash => {
                // Slash opens Search from Groups/Saved, but remains literal
                // query text inside an active Search or All Programs editor.
                if !self.menu_state.keyboard_text(
                    "/",
                    self.selection_modifiers.ctrl,
                    self.selection_modifiers.alt,
                ) {
                    return;
                }
                None
            }
            Keysym::Up => {
                self.menu_state.select_by(menu, -1);
                None
            }
            Keysym::Down | Keysym::Tab => {
                self.menu_state.select_by(menu, 1);
                None
            }
            Keysym::ISO_Left_Tab => {
                self.menu_state.select_by(menu, -1);
                None
            }
            Keysym::Home => {
                self.menu_state.select_edge(menu, false);
                None
            }
            Keysym::End => {
                self.menu_state.select_edge(menu, true);
                None
            }
            Keysym::Prior => {
                self.menu_state.page_by(menu, -(visible_rows as isize));
                None
            }
            Keysym::Next => {
                self.menu_state.page_by(menu, visible_rows as isize);
                None
            }
            Keysym::Left => {
                if active_compact.is_some() {
                    self.menu_state.group_by(menu, -1);
                } else {
                    self.menu_state.horizontal_by(menu, -1);
                }
                None
            }
            Keysym::Right => {
                if active_compact.is_some() {
                    self.menu_state.group_by(menu, 1);
                } else {
                    self.menu_state.horizontal_by(menu, 1);
                }
                None
            }
            Keysym::space
                if matches!(
                    self.menu_state.view,
                    native_menu::View::Search | native_menu::View::Programs
                ) =>
            {
                if !self.menu_state.keyboard_text(
                    " ",
                    self.selection_modifiers.ctrl,
                    self.selection_modifiers.alt,
                ) {
                    return;
                }
                None
            }
            Keysym::Return | Keysym::KP_Enter | Keysym::space => {
                self.menu_state.current_action(menu).map(str::to_owned)
            }
            _ => {
                if !event.utf8.as_deref().is_some_and(|input| {
                    self.menu_state.keyboard_text(
                        input,
                        self.selection_modifiers.ctrl,
                        self.selection_modifiers.alt,
                    )
                }) {
                    return;
                }
                None
            }
        };
        if let Some(action) = action {
            self.activate_menu_action(&action, qh);
        } else {
            self.redraw_menu(qh);
        }
    }

    fn repeat_key(
        &mut self,
        conn: &Connection,
        qh: &QueueHandle<Self>,
        keyboard: &wl_keyboard::WlKeyboard,
        serial: u32,
        event: KeyEvent,
    ) {
        // Never repeat Enter/Space: holding a key must not launch multiple apps.
        if matches!(
            event.keysym,
            Keysym::Left
                | Keysym::Right
                | Keysym::Up
                | Keysym::Down
                | Keysym::Tab
                | Keysym::ISO_Left_Tab
        ) || (self.luna_dialog_focused
            && matches!(event.keysym, Keysym::BackSpace | Keysym::Delete))
        {
            self.press_key(conn, qh, keyboard, serial, event);
        }
    }

    fn release_key(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        keyboard: &wl_keyboard::WlKeyboard,
        _: u32,
        event: KeyEvent,
    ) {
        if self.keyboard.as_ref() != Some(keyboard) {
            return;
        }
        if matches!(
            event.keysym,
            Keysym::Left | Keysym::Right | Keysym::Up | Keysym::Down
        ) {
            self.save_icon_positions();
        }
    }

    fn update_modifiers(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        keyboard: &wl_keyboard::WlKeyboard,
        _: u32,
        modifiers: Modifiers,
        _: RawModifiers,
        _: u32,
    ) {
        if self.keyboard.as_ref() != Some(keyboard) {
            return;
        }
        self.selection_modifiers = modifiers;
        // A held Ctrl/Shift modifier invalidates any pending plain double
        // click even if the focus stays on the same shortcut.
        if modifiers.ctrl || modifiers.shift {
            self.desktop_selection.cancel();
        }
    }
}

impl PointerHandler for RicePlate {
    fn pointer_frame(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        pointer: &wl_pointer::WlPointer,
        events: &[PointerEvent],
    ) {
        // Ignore queued events from a released seat's old pointer proxy.
        if self.pointer.as_ref() != Some(pointer) {
            return;
        }
        if let Some(device) = &self.cursor_shape_device {
            for event in events {
                if let PointerEventKind::Enter { serial } = event.kind {
                    device.set_shape(serial, Shape::Default);
                }
            }
        }
        self.handle_pointer_events(qh, events);
    }
}

impl RicePlate {
    /// Shared by the real pointer and by touch gestures, which are folded
    /// into the same pointer-equivalent events (P1-8).
    fn handle_pointer_events(&mut self, qh: &QueueHandle<Self>, events: &[PointerEvent]) {
        for event in events {
            // A popup Enter is authoritative Wayland evidence that the
            // pointer is no longer over the taskbar. Compositors need not
            // deliver the previous panel Leave before transferring focus
            // between separately managed layer-shell surfaces.
            if self.luna_options.auto_hide
                && matches!(
                    event.kind,
                    PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. }
                )
                && (self.active_menu.as_ref() == Some(&event.surface)
                    || self.active_calendar.as_ref() == Some(&event.surface)
                    || self.active_tray_popup.as_ref() == Some(&event.surface)
                    || self
                        .luna_dialog
                        .as_ref()
                        .is_some_and(|dialog| dialog.surface.wl_surface() == &event.surface))
            {
                self.panel_pointer_inside = false;
            }
            if self
                .luna_dialog
                .as_ref()
                .is_some_and(|dialog| dialog.surface.wl_surface() == &event.surface)
            {
                let mut activate = None;
                let mut repaint = false;
                if let Some(dialog) = self.luna_dialog.as_mut() {
                    let hit =
                        luna_dialog::hit(event.position.0, event.position.1, dialog.state.kind);
                    match event.kind {
                        PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                            if dialog.state.hover != hit {
                                dialog.state.hover = hit;
                                repaint = true;
                            }
                        }
                        PointerEventKind::Leave { .. } => {
                            dialog.state.hover = None;
                            dialog.state.pressed = None;
                            repaint = true;
                        }
                        PointerEventKind::Press {
                            button: BTN_LEFT, ..
                        } => {
                            dialog.state.pressed = hit;
                            repaint = true;
                        }
                        PointerEventKind::Release {
                            button: BTN_LEFT, ..
                        } => {
                            if dialog
                                .state
                                .pressed
                                .take()
                                .is_some_and(|start| Some(start) == hit)
                            {
                                activate = hit;
                            } else {
                                repaint = true;
                            }
                        }
                        _ => {}
                    }
                }
                match activate {
                    Some(luna_dialog::Hit::Choice(index)) => {
                        let shift = self.selection_modifiers.shift;
                        let outcome = self
                            .luna_dialog
                            .as_mut()
                            .map_or(luna_dialog::Outcome::Ignored, |dialog| {
                                dialog.state.activate(usize::from(index), shift)
                            });
                        self.apply_session_outcome(outcome);
                    }
                    Some(luna_dialog::Hit::Accept) => self.execute_luna_dialog(qh),
                    Some(luna_dialog::Hit::Cancel) => self.close_luna_dialog(),
                    Some(luna_dialog::Hit::Browse) => self.browse_run(),
                    Some(luna_dialog::Hit::Input) => {
                        // The cursor follows the real painted glyph advances.
                        // Only a completed click in the text field moves it;
                        // no synthetic key event or compositor focus grab.
                        let style = &self.recipe;
                        let moved = self.luna_dialog.as_mut().is_some_and(|dialog| {
                            dialog.state.place_cursor_at_bidi(
                                event.position.0 - 128.0,
                                282,
                                |text| luna_dialog_text_width(style, text),
                                |text, base| luna_dialog_layout(style, text, base),
                            )
                        });
                        if moved || repaint {
                            self.redraw_luna_dialog();
                            if moved {
                                self.refresh_ime_state(ChangeCause::Other);
                            }
                        }
                    }
                    None => {
                        if repaint {
                            self.redraw_luna_dialog();
                        }
                    }
                }
                continue;
            }
            if self
                .task_menu
                .as_ref()
                .is_some_and(|menu| menu.surface.wl_surface() == &event.surface)
            {
                let mut invoke = None;
                let mut repaint = false;
                let mut dismiss = false;
                let focused = self.task_menu_focused;
                if let Some(menu) = self.task_menu.as_mut() {
                    let hit = task_menu::hit(event.position.0, event.position.1, menu.state);
                    match event.kind {
                        PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                            if menu.hovered != hit {
                                menu.hovered = hit;
                                if let Some(row) = hit {
                                    menu.selected = row;
                                }
                                repaint = true;
                            }
                        }
                        PointerEventKind::Leave { .. } => {
                            menu.hovered = None;
                            menu.pressed = None;
                            repaint = true;
                            // An unfocused menu has no keyboard-leave to
                            // dismiss it; pointer departure does instead.
                            dismiss = !focused;
                        }
                        PointerEventKind::Press {
                            button: BTN_LEFT, ..
                        } => {
                            menu.pressed = hit;
                            repaint = true;
                        }
                        PointerEventKind::Release {
                            button: BTN_LEFT, ..
                        } => {
                            if menu
                                .pressed
                                .take()
                                .is_some_and(|pressed| Some(pressed) == hit)
                            {
                                invoke = hit;
                            } else {
                                repaint = true;
                            }
                        }
                        _ => {}
                    }
                }
                if dismiss {
                    self.close_task_menu();
                } else if let Some(row) = invoke {
                    self.choose_task_menu(row, qh);
                } else if repaint {
                    self.redraw_task_menu();
                }
                continue;
            }
            if self
                .file_context
                .as_ref()
                .is_some_and(|menu| menu.surface.wl_surface() == &event.surface)
            {
                let mut invoke = None;
                let mut repaint = false;
                if let Some(menu) = self.file_context.as_mut() {
                    if menu.properties.is_some() {
                        let back = desktop_file_menu::back_hit(event.position.0, event.position.1);
                        match event.kind {
                            PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                                if menu.back_hovered != back {
                                    menu.back_hovered = back;
                                    repaint = true;
                                }
                            }
                            PointerEventKind::Leave { .. } => {
                                menu.back_hovered = false;
                                menu.back_pressed = false;
                                repaint = true;
                            }
                            PointerEventKind::Press {
                                button: BTN_LEFT, ..
                            } => menu.back_pressed = back,
                            PointerEventKind::Release {
                                button: BTN_LEFT, ..
                            } => {
                                if menu.back_pressed && back {
                                    menu.properties = None;
                                    menu.back_hovered = false;
                                    repaint = true;
                                }
                                menu.back_pressed = false;
                            }
                            _ => {}
                        }
                    } else {
                        let hit =
                            desktop_file_menu::hit(event.position.0, event.position.1, menu.kind);
                        match event.kind {
                            PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                                if menu.hovered != hit {
                                    menu.hovered = hit;
                                    repaint = true;
                                }
                            }
                            PointerEventKind::Leave { .. } => {
                                menu.hovered = None;
                                menu.pressed = None;
                                repaint = true;
                            }
                            PointerEventKind::Press {
                                button: BTN_LEFT, ..
                            } => {
                                menu.pressed = hit;
                                if let Some(item) = hit {
                                    menu.selected = item;
                                }
                                repaint = true;
                            }
                            PointerEventKind::Release {
                                button: BTN_LEFT, ..
                            } => {
                                if menu
                                    .pressed
                                    .take()
                                    .is_some_and(|pressed| Some(pressed) == hit)
                                {
                                    invoke = hit;
                                } else {
                                    repaint = true;
                                }
                            }
                            _ => {}
                        }
                    }
                }
                if let Some(item) = invoke {
                    self.choose_file_context(item, qh);
                } else if repaint {
                    self.redraw_file_context();
                }
                continue;
            }
            if self
                .desktop_context
                .as_ref()
                .is_some_and(|menu| menu.surface.wl_surface() == &event.surface)
            {
                let mut activate = None;
                let mut activate_root = None;
                let mut repaint = false;
                if let Some(menu) = self.desktop_context.as_mut() {
                    if menu.properties {
                        let back = desktop_context::back_hit(event.position.0, event.position.1);
                        match event.kind {
                            PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                                if menu.back_hovered != back {
                                    menu.back_hovered = back;
                                    repaint = true;
                                }
                            }
                            PointerEventKind::Leave { .. } => {
                                menu.back_hovered = false;
                                menu.back_pressed = false;
                                repaint = true;
                            }
                            PointerEventKind::Press {
                                button: BTN_LEFT, ..
                            } => {
                                menu.back_pressed = back;
                            }
                            PointerEventKind::Release {
                                button: BTN_LEFT, ..
                            } => {
                                if menu.back_pressed && back {
                                    menu.properties = false;
                                    menu.back_hovered = false;
                                    self.context_generation =
                                        self.context_generation.wrapping_add(1);
                                    repaint = true;
                                }
                                menu.back_pressed = false;
                            }
                            _ => {}
                        }
                    } else if menu.root {
                        let hit = desktop_context::root_hit_for(
                            event.position.0,
                            event.position.1,
                            menu.root_menu.open,
                            menu.root_menu.flyout_left,
                        );
                        match event.kind {
                            PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                                if let Some(hit) = hit {
                                    if menu.root_menu.focus != hit {
                                        menu.root_menu.hover(hit);
                                        repaint = true;
                                    }
                                }
                            }
                            PointerEventKind::Press {
                                button: BTN_LEFT, ..
                            } => {
                                menu.root_pressed = hit;
                                if let Some(hit) = hit {
                                    menu.root_menu.hover(hit);
                                    repaint = true;
                                }
                            }
                            PointerEventKind::Release {
                                button: BTN_LEFT, ..
                            } => {
                                if menu.root_pressed.take().is_some_and(|p| Some(p) == hit) {
                                    match hit {
                                        Some(desktop_context::Focus::Leaf(action)) => {
                                            activate_root =
                                                Some(desktop_context::root_command(action));
                                        }
                                        Some(desktop_context::Focus::Arrange(order)) => {
                                            activate_root = Some(
                                                desktop_context::RootCommand::ArrangeBy(order),
                                            );
                                        }
                                        // A parent row only opens its flyout.
                                        _ => repaint = true,
                                    }
                                }
                            }
                            _ => {}
                        }
                    } else {
                        let hit = desktop_context::hit(event.position.0, event.position.1)
                            .filter(|action| action.enabled(menu.can_move, menu.can_reset));
                        match event.kind {
                            PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                                if menu.hovered != hit {
                                    menu.hovered = hit;
                                    repaint = true;
                                }
                            }
                            PointerEventKind::Leave { .. } => {
                                menu.hovered = None;
                                menu.pressed = None;
                                repaint = true;
                            }
                            PointerEventKind::Press {
                                button: BTN_LEFT, ..
                            } => {
                                menu.pressed = hit;
                                if let Some(selected) = hit {
                                    menu.selected = selected;
                                    repaint = true;
                                }
                            }
                            PointerEventKind::Release {
                                button: BTN_LEFT, ..
                            } => {
                                if menu
                                    .pressed
                                    .take()
                                    .is_some_and(|pressed| Some(pressed) == hit)
                                {
                                    activate = hit;
                                } else {
                                    repaint = true;
                                }
                            }
                            _ => {}
                        }
                    }
                }
                if let Some(command) = activate_root {
                    self.choose_desktop_root_command(command, qh);
                } else if let Some(action) = activate {
                    self.choose_desktop_context(action, qh);
                } else if repaint {
                    self.redraw_desktop_context();
                }
                continue;
            }
            if self.active_tray_popup.as_ref() == Some(&event.surface) {
                if let Some(kind) = self.luna_card_kind() {
                    self.handle_luna_card_pointer(kind, &event.kind, event.position, qh);
                    continue;
                }
                if self.tray_menu_state.visible {
                    match event.kind {
                        // Secondary clicks may open a provider's own context
                        // menu at its tray icon, but NEVER invoke a row here.
                        PointerEventKind::Press { button, .. }
                            if tray::menu_activation_button(button) =>
                        {
                            match self.tray_menu_state.hit(event.position.0, event.position.1) {
                                Some(TrayMenuHit::Row(index)) => {
                                    self.choose_tray_menu_row(index, qh)
                                }
                                Some(TrayMenuHit::Back) => self.back_tray_menu(qh),
                                Some(TrayMenuHit::Close) => self.set_tray_popup_visible(false, qh),
                                Some(TrayMenuHit::Previous) => {
                                    self.tray_menu_state.page(-1);
                                    self.redraw_tray_popup();
                                }
                                Some(TrayMenuHit::Next) => {
                                    self.tray_menu_state.page(1);
                                    self.redraw_tray_popup();
                                }
                                None => {}
                            }
                        }
                        PointerEventKind::Motion { .. } => {
                            if let Some(TrayMenuHit::Row(index)) =
                                self.tray_menu_state.hit(event.position.0, event.position.1)
                            {
                                if self
                                    .tray_menu_state
                                    .rows()
                                    .get(index)
                                    .is_some_and(|r| r.selectable())
                                    && self.tray_menu_state.selected != index
                                {
                                    self.tray_menu_state.selected = index;
                                    if let Some(id) = self.tray_menu_state.remote_hover_id(index) {
                                        if let Some(host) = self.tray_host.as_mut() {
                                            if let Err(error) = host
                                                .menu_hovered(&self.tray_menu_state.bus_name, id)
                                            {
                                                eprintln!(
                                                    "RicePlate: SNI menu hover failed: {error}"
                                                );
                                            }
                                        }
                                    }
                                    self.redraw_tray_popup();
                                }
                            }
                        }
                        _ => {}
                    }
                    continue;
                }
                if let PointerEventKind::Press { button, .. } = event.kind {
                    if button != BTN_LEFT && button != BTN_RIGHT {
                        continue;
                    }
                    let count = self.tray_state.entries.len();
                    match self
                        .tray_popup_state
                        .hit(event.position.0, event.position.1, count)
                    {
                        Some(TrayHit::Item(index)) => {
                            let coords = self.tray_screen_position(&event.surface, event.position);
                            self.activate_tray_entry(index, button, coords, &event.surface, qh);
                            if !self.tray_menu_state.visible {
                                self.set_tray_popup_visible(false, qh);
                            }
                        }
                        Some(TrayHit::Previous) => {
                            self.tray_popup_state.page(-1, count);
                            self.redraw_tray_popup();
                        }
                        Some(TrayHit::Next) => {
                            self.tray_popup_state.page(1, count);
                            self.redraw_tray_popup();
                        }
                        Some(TrayHit::Close) => self.set_tray_popup_visible(false, qh),
                        None => {}
                    }
                }
                continue;
            }
            if self.active_calendar.as_ref() == Some(&event.surface) {
                if let PointerEventKind::Press {
                    button: BTN_LEFT, ..
                } = event.kind
                {
                    match self.calendar_state.hit(event.position.0, event.position.1) {
                        Some(CalendarHit::Previous) => self.calendar_state.shift(-1),
                        Some(CalendarHit::Next) => self.calendar_state.shift(1),
                        Some(CalendarHit::Today) => {
                            self.calendar_state.go_today(Local::now().date_naive());
                        }
                        Some(CalendarHit::Day(day)) => self.calendar_state.select(day),
                        None => continue,
                    }
                    self.redraw_calendar(qh);
                }
                continue;
            }
            if self.active_menu.as_ref() == Some(&event.surface) {
                let menu_size = self
                    .menu_layer
                    .iter()
                    .chain(self.menu_mirrors.iter())
                    .find(|layer| layer.surface.wl_surface() == &event.surface)
                    .map_or((native_menu::WIDTH, native_menu::HEIGHT), |layer| {
                        layer.size
                    });
                let compact = native_menu::compact_layout(menu_size);
                let native_start = !compact
                    && !self.notification_state.open
                    && self
                        .recipe
                        .menu
                        .as_ref()
                        .is_some_and(|menu| menu.start.is_some() && menu.palette.is_some());
                let pointer = if compact {
                    event.position
                } else if native_start {
                    native_menu::start_input_coords(event.position, menu_size)
                } else {
                    native_menu::input_coords(event.position, menu_size)
                };
                let start_view = self.menu_state.view == native_menu::View::Groups
                    || self.menu_state.flyout().programs;
                if native_start && start_view {
                    if self.start_pointer(&event.kind, pointer) {
                        self.redraw_menu(qh);
                    }
                    if let Some(outcome) = self.pending_start_outcome.take() {
                        self.start_outcome(outcome, qh);
                    }
                    let consumed = std::mem::take(&mut self.start_pointer_consumed);
                    if consumed
                        || matches!(
                            event.kind,
                            PointerEventKind::Motion { .. }
                                | PointerEventKind::Enter { .. }
                                | PointerEventKind::Leave { .. }
                        )
                    {
                        continue;
                    }
                }
                if let PointerEventKind::Axis { vertical, .. } = event.kind {
                    if self.notification_state.open {
                        if self.notification_state.scroll_at(
                            pointer.0,
                            pointer.1,
                            vertical.discrete,
                            vertical.absolute,
                            if compact { Some(menu_size) } else { None },
                        ) {
                            self.redraw_menu(qh);
                        }
                    } else {
                        let body_top = if compact {
                            native_menu::COMPACT_ACTION_TOP
                        } else {
                            native_menu::ACTION_TOP
                        };
                        let footer = if compact {
                            native_menu::COMPACT_FOOTER_HEIGHT
                        } else {
                            28
                        };
                        let bottom = (if compact {
                            menu_size.1
                        } else {
                            native_menu::HEIGHT
                        })
                        .saturating_sub(footer);
                        if pointer.1 >= f64::from(body_top) && pointer.1 < f64::from(bottom) {
                            if let Some(menu) = self.recipe.menu.as_ref() {
                                let rows = if compact {
                                    native_menu::compact_visible_actions(menu_size)
                                } else {
                                    native_menu::VISIBLE_ACTIONS
                                };
                                if self.menu_state.scroll_pages(
                                    menu,
                                    vertical.discrete,
                                    vertical.absolute,
                                    rows,
                                ) {
                                    self.redraw_menu(qh);
                                }
                            }
                        }
                    }
                    continue;
                }
                // A pointer leaving the menu must not strand a lit footer
                // button when another window or output takes the hover.
                if matches!(event.kind, PointerEventKind::Leave { .. }) {
                    if self.menu_state.footer_hover.take().is_some() {
                        self.redraw_menu(qh);
                    }
                    continue;
                }
                // Hover and keyboard selection share one state. Update only
                // on a changed action to avoid repainting on every motion.
                if matches!(event.kind, PointerEventKind::Motion { .. })
                    && !self.notification_state.open
                {
                    if let Some(menu) = self.recipe.menu.as_ref() {
                        let hit = if compact {
                            self.menu_state
                                .compact_hit(menu, pointer.0, pointer.1, menu_size)
                        } else {
                            self.menu_state.hit(menu, pointer.0, pointer.1)
                        };
                        let hovered = if !compact
                            && menu.presentation == recipe::MenuPresentation::Columns
                            && menu.palette.is_some()
                        {
                            match hit {
                                Some(
                                    MenuHit::FooterLock
                                    | MenuHit::FooterLogout
                                    | MenuHit::FooterTurnOff
                                    | MenuHit::Close,
                                ) => hit,
                                _ => None,
                            }
                        } else {
                            None
                        };
                        let mut changed = self.menu_state.footer_hover != hovered;
                        self.menu_state.footer_hover = hovered;
                        if let Some(MenuHit::Action(index)) = hit {
                            if self.menu_state.selected != index {
                                self.menu_state.selected = index;
                                changed = true;
                            }
                        }
                        if changed {
                            self.redraw_menu(qh);
                        }
                    }
                    continue;
                }
                // Right-click pins a real action without executing it, and
                // right-clicking an entry inside Saved removes the pin. Use
                // the same validated, rollback-safe storage path as F2.
                if let PointerEventKind::Press {
                    button: BTN_RIGHT, ..
                } = event.kind
                {
                    if !self.notification_state.open {
                        if let Some(menu) = self.recipe.menu.as_ref() {
                            let hit = if compact {
                                self.menu_state
                                    .compact_hit(menu, pointer.0, pointer.1, menu_size)
                            } else {
                                self.menu_state.hit(menu, pointer.0, pointer.1)
                            };
                            if let Some(MenuHit::Action(index)) = hit {
                                self.menu_state.selected = index;
                                toggle_menu_pin(&mut self.menu_state, &self.recipe.id, menu);
                                self.redraw_menu(qh);
                            }
                        }
                    }
                    continue;
                }
                if let PointerEventKind::Press {
                    button: BTN_LEFT, ..
                } = event.kind
                {
                    if self.notification_state.open {
                        match if compact {
                            self.notification_state
                                .compact_hit(pointer.0, pointer.1, menu_size)
                        } else {
                            self.notification_state.hit(pointer.0, pointer.1)
                        } {
                            Some(ricepop::Hit::Row(index)) => {
                                self.notification_state.open_detail(index);
                                self.redraw_menu(qh);
                            }
                            Some(ricepop::Hit::Action(index)) => {
                                if let Some((id, key)) = self
                                    .notification_state
                                    .action_at(index)
                                    .map(|(id, action)| (id, action.key.clone()))
                                {
                                    self.request_notifications(
                                        NotificationIntent::Invoke(id, key),
                                        qh,
                                    );
                                }
                            }
                            Some(ricepop::Hit::BodyPage(delta)) => {
                                if compact {
                                    self.notification_state
                                        .change_compact_body_page(delta, menu_size);
                                } else {
                                    self.notification_state.change_body_page(delta);
                                }
                                self.redraw_menu(qh);
                            }
                            Some(ricepop::Hit::Tab(history)) => {
                                self.notification_state.select_tab(history);
                                self.redraw_menu(qh);
                            }
                            Some(ricepop::Hit::Back) => {
                                if self.notification_state.detail_id.is_some() {
                                    self.notification_state.close_detail();
                                } else {
                                    self.notification_state.close();
                                }
                                self.redraw_menu(qh);
                            }
                            Some(ricepop::Hit::Refresh) => {
                                self.request_notifications(NotificationIntent::Refresh, qh)
                            }
                            Some(ricepop::Hit::Dismiss) => {
                                if let Some(id) = self.notification_state.selected_id() {
                                    self.request_notifications(NotificationIntent::Dismiss(id), qh);
                                }
                            }
                            None => {}
                        }
                        continue;
                    }
                    if let Some(menu) = self.recipe.menu.as_ref() {
                        match if compact {
                            self.menu_state
                                .compact_hit(menu, pointer.0, pointer.1, menu_size)
                        } else {
                            self.menu_state.hit(menu, pointer.0, pointer.1)
                        } {
                            Some(MenuHit::Search) => {
                                self.menu_state.search_button();
                                self.redraw_menu(qh);
                            }
                            Some(MenuHit::Saved) => {
                                self.menu_state.show_saved();
                                self.redraw_menu(qh);
                            }
                            Some(MenuHit::Group(index)) => {
                                self.menu_state.select_group(menu, index);
                                self.redraw_menu(qh);
                            }
                            Some(MenuHit::Action(index)) => {
                                self.menu_state.selected = index;
                                if let Some(action) =
                                    self.menu_state.current_action(menu).map(str::to_owned)
                                {
                                    self.activate_menu_action(&action, qh);
                                }
                            }
                            Some(MenuHit::Close) => self.set_menu_visible(false, qh),
                            Some(
                                MenuHit::Flyout(..) | MenuHit::FlyoutBlank | MenuHit::StartBase(_),
                            ) => {}
                            Some(MenuHit::FooterLock) if !compact => {
                                self.activate_action("lock", qh);
                            }
                            Some(MenuHit::FooterLogout) if !compact => {
                                if menu.start.is_some() {
                                    // v13: confirmation dialog, never a
                                    // direct labwc exit.
                                    self.activate_action("log-off", qh);
                                } else if logout_available() {
                                    self.activate_action("logout", qh);
                                }
                            }
                            Some(MenuHit::FooterTurnOff) if !compact => {
                                self.activate_action("turn-off", qh);
                            }
                            Some(
                                MenuHit::FooterLock
                                | MenuHit::FooterLogout
                                | MenuHit::FooterTurnOff,
                            ) => {}
                            None => {}
                        }
                    }
                }
                continue;
            }
            if let Some(index) = self
                .file_layers
                .iter()
                .position(|file| &event.surface == file.surface.wl_surface())
            {
                if self.file_layers[index].placed.is_none() {
                    continue;
                }
                let key = self.file_layers[index].entry.key.clone();
                match event.kind {
                    PointerEventKind::Press {
                        button: BTN_LEFT,
                        serial: press_serial,
                        ..
                    } => {
                        if self.file_drag.is_some() {
                            self.restore_file_drag(qh);
                        }
                        self.close_desktop_keyboard_focus();
                        self.close_desktop_context();
                        self.close_file_context();
                        let mode = if self.selection_modifiers.ctrl {
                            desktop_layout::file_state::ChooseMode::Toggle
                        } else if self.selection_modifiers.shift {
                            desktop_layout::file_state::ChooseMode::Range
                        } else {
                            desktop_layout::file_state::ChooseMode::Replace
                        };
                        if let Some(snapshot) = self.file_snapshot.as_ref() {
                            // Restrict Shift/Ctrl to icons genuinely placed on
                            // this wl_output. The inventory contains files
                            // assigned to *all* outputs and is not a visible
                            // keyboard/pointer peer list.
                            let clicked_output = self.file_layers[index]
                                .bound_output
                                .as_ref()
                                .or(self.primary_output.as_ref())
                                .or(self.file_layers[index].output.as_ref());
                            let peers: Vec<_> = snapshot
                                .entries
                                .iter()
                                .filter(|entry| {
                                    self.file_layers.iter().any(|layer| {
                                        layer.placed.is_some()
                                            && layer.entry.key == entry.key
                                            && layer
                                                .bound_output
                                                .as_ref()
                                                .or(self.primary_output.as_ref())
                                                .or(layer.output.as_ref())
                                                == clicked_output
                                    })
                                })
                                .cloned()
                                .collect();
                            self.file_selection.choose(&key, mode, &peers);
                            for i in 0..self.file_layers.len() {
                                self.redraw_file_icon(i);
                            }
                        }
                        self.file_drag = if mode == desktop_layout::file_state::ChooseMode::Replace
                        {
                            self.file_layers[index].placed.and_then(|started| {
                                let output = self.file_layers[index]
                                    .bound_output
                                    .as_ref()
                                    .or(self.primary_output.as_ref())
                                    .or(self.file_layers[index].output.as_ref())?
                                    .clone();
                                Some(FileIconDrag {
                                    key: key.clone(),
                                    source_output: output,
                                    anchor: event.position,
                                    started,
                                    press_serial,
                                    moved: false,
                                    original_positions: self.file_positions.clone(),
                                })
                            })
                        } else {
                            None
                        };
                        self.file_pressed = Some(key);
                    }
                    PointerEventKind::Press {
                        button: BTN_RIGHT, ..
                    } => {
                        if self.file_drag.is_some() {
                            self.restore_file_drag(qh);
                        }
                        self.close_desktop_keyboard_focus();
                        if let Some(snapshot) = self.file_snapshot.as_ref() {
                            self.file_selection.choose(
                                &key,
                                desktop_layout::file_state::ChooseMode::Replace,
                                &snapshot.entries,
                            );
                            for i in 0..self.file_layers.len() {
                                self.redraw_file_icon(i);
                            }
                        }
                        // A real file has a separate, typed context menu; never
                        // route it through the virtual-shortcut action table.
                        self.open_file_context(index, event.position, qh);
                        self.file_drag = None;
                        self.file_pressed = None;
                        self.file_last_click = None;
                    }
                    PointerEventKind::Motion { .. } => {
                        let Some(drag) = self.file_drag.as_mut().filter(|drag| drag.key == key)
                        else {
                            continue;
                        };
                        let Some(current) = self.file_layers[index].placed else {
                            continue;
                        };
                        let desired =
                            desktop_layout::dragged_to(current, drag.anchor, event.position);
                        let mut newly_moved = false;
                        if desired.0.abs_diff(drag.started.0) + desired.1.abs_diff(drag.started.1)
                            >= 6
                        {
                            newly_moved = !drag.moved;
                            drag.moved = true;
                        }
                        let moved = drag.moved;
                        if newly_moved {
                            // Freeze every file at the cell it shows, so
                            // nothing slides into the cell this one leaves.
                            self.freeze_file_cells();
                        }
                        if moved && desired != current {
                            let output = self.file_layers[index]
                                .bound_output
                                .as_ref()
                                .or(self.primary_output.as_ref())
                                .or(self.file_layers[index].output.as_ref())
                                .and_then(|output| self.outputs.info(output))
                                .and_then(|info| info.name);
                            let result = output
                                .ok_or(std::io::ErrorKind::InvalidInput.into())
                                .and_then(|name: String| {
                                    self.file_positions.set(
                                        &key,
                                        &name,
                                        icon_positions::Coordinates {
                                            x: desired.0,
                                            y: desired.1,
                                        },
                                    )
                                });
                            match result {
                                Ok(()) => self.reflow_file_layers(),
                                Err(error) => {
                                    eprintln!("RicePlate: XDG file move refused: {error}");
                                    self.restore_file_drag(qh);
                                }
                            }
                        }
                        if moved {
                            // Into the taskbar band the reorder becomes a drag
                            // out of the desktop (no-op everywhere else).
                            self.maybe_begin_drag_out(index, desired, qh);
                        }
                    }
                    PointerEventKind::Release {
                        button: BTN_LEFT, ..
                    } => {
                        if let Some(drag) = self.file_drag.take() {
                            if drag.key != key {
                                // Defensive multi-pointer/seat mismatch: an
                                // unrelated release must never commit a drag
                                // owned by a different real file surface.
                                self.file_positions = drag.original_positions;
                                self.sync_file_layers(qh);
                                self.reflow_file_layers();
                                self.file_pressed = None;
                                self.file_last_click = None;
                                continue;
                            }
                            if drag.moved {
                                self.file_pressed = None;
                                self.file_last_click = None;
                                if !self.transfer_file_drag(&drag, event.position, qh) {
                                    self.settle_file_on_cell(&drag.key);
                                }
                                self.persist_file_drag(&drag.original_positions, qh);
                                if std::env::var("RICEBOWL_DE_TRACE_FILES").as_deref() == Ok("1") {
                                    eprintln!("RicePlate: XDG file icon drop committed");
                                }
                                continue;
                            }
                        }
                        if self.file_pressed.take().as_ref() == Some(&key) {
                            let now = Instant::now();
                            let activate = self.file_last_click.as_ref().is_some_and(
                                |(old, when, previous)| {
                                    old == &key
                                        && now.duration_since(*when) < Duration::from_millis(450)
                                        && (previous.0 - event.position.0).abs() < 12.0
                                        && (previous.1 - event.position.1).abs() < 12.0
                                },
                            );
                            if activate {
                                self.file_last_click = None;
                                self.activate_file_icon(&key);
                            } else {
                                self.file_last_click = Some((key, now, event.position));
                                self.open_file_keyboard_focus(index, qh);
                            }
                        }
                    }
                    PointerEventKind::Leave { .. } => {
                        self.file_pressed = None;
                    }
                    _ => {}
                }
                continue;
            }
            if let Some(canvas) = self
                .desktop_canvases
                .iter()
                .position(|layer| &event.surface == layer.surface.wl_surface())
            {
                self.desktop_canvas_pointer(canvas, event, qh);
                continue;
            }
            if let Some(index) = self
                .icon_layers
                .iter()
                .position(|icon| &event.surface == icon.surface.wl_surface())
            {
                if self.icon_layers[index].placed.is_none() {
                    continue;
                }
                match event.kind {
                    PointerEventKind::Press {
                        button: BTN_RIGHT, ..
                    } => {
                        self.open_desktop_context(index, event.position, qh);
                    }
                    PointerEventKind::Press {
                        button: BTN_LEFT, ..
                    } => {
                        self.close_desktop_context();
                        let mode = if self.recipe.id == "xp-luna-columns" {
                            if self.selection_modifiers.ctrl {
                                desktop_selection::Mode::Toggle
                            } else if self.selection_modifiers.shift {
                                desktop_selection::Mode::Range
                            } else {
                                desktop_selection::Mode::Replace
                            }
                        } else {
                            desktop_selection::Mode::Replace
                        };
                        // A second click on the same still-owned shortcut must
                        // not tear down its confirmed/pending 8px focus layer.
                        // Destructive gestures, modifiers, output changes and
                        // other-seat input always revoke it immediately.
                        if mode != desktop_selection::Mode::Replace
                            || !self.can_reuse_shortcut_keyboard_focus(index)
                        {
                            self.close_desktop_keyboard_focus();
                        }
                        self.select_luna_icon_mode(index, mode);
                        // Modified selections are not draggable and never
                        // count toward the plain double-click launch sequence.
                        self.icon_drag = None;
                        if mode == desktop_selection::Mode::Replace {
                            if let Some(position) = self.icon_layers[index].placed {
                                self.icon_drag = Some(IconDrag {
                                    index,
                                    anchor: event.position,
                                    started: position,
                                    hover: position,
                                    moved: false,
                                    original_positions: self.icon_outputs.clone(),
                                });
                            }
                        }
                    }
                    PointerEventKind::Motion { .. } => {
                        if let Some(drag) = self.icon_drag.as_mut().filter(|d| d.index == index) {
                            let current = self.icon_layers[index].placed.unwrap();
                            let desired =
                                desktop_layout::dragged_to(current, drag.anchor, event.position);
                            let mut first_move = false;
                            if desired.0.abs_diff(drag.started.0)
                                + desired.1.abs_diff(drag.started.1)
                                >= 6
                            {
                                first_move = !drag.moved;
                                drag.moved = true;
                            }
                            let moved = drag.moved;
                            if first_move {
                                // A bounded 8x8 keyboard witness lets Escape
                                // reach us while the icon is held; it is
                                // released at the drop.
                                let layer = &self.icon_layers[index];
                                let surface = layer.surface.wl_surface().clone();
                                let output = layer.bound_output.clone().or(layer.output.clone());
                                self.open_gesture_keyboard_focus(surface, output, qh);
                            }
                            if moved && self.recipe.id == "xp-luna-columns" {
                                if first_move {
                                    self.luna_materialize_for_drag(index);
                                    self.freeze_file_cells();
                                }
                                if desired != current || first_move {
                                    if let Some(drag) = self.icon_drag.as_mut() {
                                        drag.hover = desired;
                                    }
                                    self.reflow_icons();
                                }
                            } else if moved && desired != current {
                                self.move_icon(index, desired);
                            }
                        }
                    }
                    PointerEventKind::Release {
                        button: BTN_LEFT, ..
                    } => {
                        if let Some(drag) = self.icon_drag.take() {
                            if drag.index == index && !drag.moved {
                                // XP native-only: a first click selects, a
                                // second short click opens. Keyboard/AT-SPI
                                // activation remains immediate.
                                let open = if self.recipe.id == "xp-luna-columns" {
                                    self.desktop_selection.release(
                                        index,
                                        event.position,
                                        Instant::now(),
                                    )
                                } else {
                                    true
                                };
                                if open {
                                    self.close_desktop_keyboard_focus();
                                    let action = self.recipe.desktop_icons
                                        [self.icon_layers[index].recipe_index]
                                        .action
                                        .clone();
                                    self.activate_action(&action, qh);
                                } else if self.recipe.id == "xp-luna-columns" {
                                    // An ordinary first click explicitly selects this icon.
                                    // Request a bounded focus surface only AFTER release,
                                    // keeping double-click action semantics intact.
                                    self.open_shortcut_keyboard_focus(index, qh);
                                }
                            } else if drag.index == index {
                                self.desktop_selection.cancel();
                                if !self.finish_cross_output_drag(&drag, event.position) {
                                    let outside =
                                        self.icon_layers[index].placed.is_some_and(|placed| {
                                            self.icon_layers[index]
                                                .bound_output
                                                .as_ref()
                                                .or(self.icon_layers[index].output.as_ref())
                                                .or(self.primary_output.as_ref())
                                                .and_then(|output| self.logical_output_size(output))
                                                .is_some_and(|size| {
                                                    // A release is reported relative to the
                                                    // surface as the compositor last saw it,
                                                    // which lags a moved icon. The held icon
                                                    // and its grab offset are authoritative.
                                                    let at = if self.recipe.id == "xp-luna-columns"
                                                    {
                                                        (
                                                            f64::from(drag.hover.0) + drag.anchor.0,
                                                            f64::from(drag.hover.1) + drag.anchor.1,
                                                        )
                                                    } else {
                                                        (
                                                            f64::from(placed.0) + event.position.0,
                                                            f64::from(placed.1) + event.position.1,
                                                        )
                                                    };
                                                    desktop_pointer::outside_output(at, size)
                                                })
                                        });
                                    if outside {
                                        // Released beyond the output: cancel the move.
                                        trace_desktop(format_args!("icon drag cancelled"));
                                        if self.recipe.id == "xp-luna-columns" {
                                            // Nothing was saved while held.
                                            self.reflow_icons();
                                        } else {
                                            self.move_icon(index, drag.started);
                                        }
                                    } else {
                                        self.snap_icon_to_grid(index, drag.hover);
                                    }
                                    self.save_icon_positions();
                                }
                                self.close_desktop_keyboard_focus();
                            }
                        }
                    }
                    _ => {}
                }
                continue;
            }
            if let Some(index) = self
                .widget_layers
                .iter()
                .position(|layer| &event.surface == layer.surface.wl_surface())
            {
                // Read-only widget input regions are empty. Only declared
                // actions reach this branch from the compositor.
                let inside = event.position.0 >= 0.0
                    && event.position.1 >= 0.0
                    && event.position.0 < f64::from(recipe::DESKTOP_WIDGET_WIDTH)
                    && event.position.1 < f64::from(recipe::DESKTOP_WIDGET_HEIGHT);
                match event.kind {
                    PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                        let next = inside.then_some(index);
                        if self.hovered_widget != next {
                            let previous = self.hovered_widget;
                            self.hovered_widget = next;
                            if let Some(old) = previous {
                                self.redraw_widget(old);
                            }
                            self.redraw_widget(index);
                        }
                    }
                    PointerEventKind::Leave { .. } => {
                        if self.hovered_widget == Some(index) {
                            self.hovered_widget = None;
                            self.redraw_widget(index);
                        }
                    }
                    PointerEventKind::Press {
                        button: BTN_LEFT, ..
                    } => {
                        self.pressed_widget = self
                            .widget_action(index)
                            .filter(|action| inside && self.desktop_action_enabled(action))
                            .map(|_| index);
                    }
                    PointerEventKind::Release {
                        button: BTN_LEFT, ..
                    } => {
                        if self.pressed_widget.take() == Some(index) && inside {
                            if let Some(action) = self.widget_action(index).map(str::to_owned) {
                                if self.desktop_action_enabled(&action) {
                                    self.activate_action(&action, qh);
                                }
                            }
                        }
                    }
                    _ => {}
                }
                continue;
            }
            let mirror_index = self
                .mirrors
                .iter()
                .position(|mirror| &event.surface == mirror.surface.wl_surface());
            let (panel_width, panel_height, panel_offset) = if let Some(index) = mirror_index {
                let mirror = &self.mirrors[index];
                (mirror.width, mirror.height, mirror.task_offset)
            } else if &event.surface == self.layer.wl_surface() {
                (self.width, self.height, self.task_offset)
            } else {
                continue;
            };
            // A panel keyboard lease is anchored to the pointer being on that
            // panel: an Exclusive grab must not outlive the user moving on to
            // a window (labwc refuses to focus toplevels while it is held).
            // The leave is provisional for a short grace, see
            // input_core::POINTER_LEAVE_GRACE.
            if let Some(focus) = self.desktop_keyboard_focus_layer.as_mut() {
                if matches!(&focus.target, DesktopFocusTarget::Panel(panel) if panel == &event.surface)
                {
                    if matches!(event.kind, PointerEventKind::Leave { .. }) {
                        focus.pointer_left_panel(Instant::now());
                    } else {
                        focus.pointer_leave_was_provisional();
                    }
                }
            }
            if self.luna_options.auto_hide && self.recipe.id == "xp-luna-columns" {
                match event.kind {
                    PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                        self.panel_pointer_inside = true;
                        if self.panel_collapsed {
                            self.set_panel_collapsed(false, qh);
                            // A 3px reveal handle cannot activate controls.
                            continue;
                        }
                    }
                    PointerEventKind::Leave { .. } => {
                        self.panel_pointer_inside = false;
                        self.maybe_collapse_luna_panel(qh);
                        if self.panel_collapsed {
                            continue;
                        }
                    }
                    _ => {}
                }
                if panel_height < self.recipe.height {
                    continue;
                }
            }
            // Physical feedback is per surface, while the shared recipe hit
            // geometry stays authoritative for actual activation.
            if self.recipe.id == "xp-luna-columns" {
                let raw_hit = input_core::panel_hit(
                    &self.recipe,
                    panel_width,
                    panel_height,
                    event.position,
                    self.cached_task_group_count,
                    panel_offset,
                );
                match event.kind {
                    PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                        self.hover_tooltip(raw_hit, event.position.0, mirror_index, qh)
                    }
                    PointerEventKind::Leave { .. } | PointerEventKind::Press { .. } => {
                        self.cancel_tooltip()
                    }
                    _ => {}
                }
                let hit = luna_hover_target(raw_hit);
                let signal = match event.kind {
                    PointerEventKind::Enter { .. } | PointerEventKind::Motion { .. } => {
                        Some(PointerSignal::Hover)
                    }
                    PointerEventKind::Leave { .. } => Some(PointerSignal::Leave),
                    PointerEventKind::Press {
                        button: BTN_LEFT, ..
                    } => Some(PointerSignal::Press),
                    PointerEventKind::Release {
                        button: BTN_LEFT, ..
                    } => Some(PointerSignal::Release),
                    _ => None,
                };
                if signal.is_some_and(|signal| {
                    input_core::update_feedback(
                        &mut self.hovered_panel,
                        &mut self.pressed_panel,
                        &event.surface,
                        hit,
                        signal,
                    )
                }) {
                    self.request_redraw(qh);
                }
            }
            // XP: the wheel over the tray volume icon steps the volume.
            if let PointerEventKind::Axis { vertical, .. } = event.kind {
                if self.recipe.id == "xp-luna-columns"
                    && event.position.1 >= 0.0
                    && event.position.1 < f64::from(panel_height)
                    && matches!(
                        input_core::panel_hit(
                            &self.recipe,
                            panel_width,
                            panel_height,
                            event.position,
                            self.cached_task_group_count,
                            panel_offset,
                        ),
                        Some(Hit::Status(Widget::Audio))
                    )
                {
                    match system_status::wheel_volume_action(vertical.discrete, vertical.absolute) {
                        Some(ControlAction::AudioUp) => self.activate_action("audio-up", qh),
                        Some(_) => self.activate_action("audio-down", qh),
                        None => {}
                    }
                    continue;
                }
            }
            if let PointerEventKind::Press { button, .. } = event.kind {
                if (button == BTN_LEFT || button == BTN_RIGHT || button == BTN_MIDDLE)
                    && event.position.1 >= 0.0
                    && event.position.1 < f64::from(panel_height)
                {
                    self.close_task_menu();
                    if button == BTN_LEFT {
                        self.close_desktop_context();
                        self.clear_luna_selection();
                        // The previous panel focus lease must not keep an
                        // input grab when a different panel action is clicked.
                        if self
                            .desktop_keyboard_focus_layer
                            .as_ref()
                            .is_some_and(|focus| {
                                matches!(&focus.target, DesktopFocusTarget::Panel(_))
                            })
                        {
                            self.close_desktop_keyboard_focus();
                        }
                    }
                    let groups = self.grouped_tasks();
                    if self.recipe.id == "xp-luna-columns"
                        && std::env::var("RICEBOWL_DE_TRACE_TRAY").as_deref() == Ok("1")
                    {
                        // A real compositor pointer receipt, not an inferred
                        // pixel/layout position. Only geometry and counts.
                        eprintln!("RicePlate: Luna pointer button={button} local={:?} panel={}x{} hit={:?} tray_items={}",
                            event.position, panel_width, panel_height,
                            input_core::panel_hit(&self.recipe, panel_width,
                                panel_height, event.position, groups.len(), panel_offset),
                            self.tray_state.entries.len());
                    }
                    match input_core::panel_hit(
                        &self.recipe,
                        panel_width,
                        panel_height,
                        event.position,
                        groups.len(),
                        panel_offset,
                    ) {
                        // XP: middle-click closes the task's window. Nothing
                        // else on the panel reacts to the middle button.
                        Some(Hit::Task(index))
                            if task_menu::button_action(button)
                                == Some(task_menu::ButtonAction::Close) =>
                        {
                            self.close_task_group(index, qh);
                        }
                        _ if button == BTN_MIDDLE => {}
                        Some(Hit::Tray(slot)) => {
                            if slot == tray::VISIBLE_ITEMS - 1
                                && self.tray_state.overflow_count() > 0
                            {
                                self.toggle_tray_popup_for_panel(mirror_index, qh);
                            } else {
                                let coords =
                                    self.tray_screen_position(&event.surface, event.position);
                                self.activate_tray_item(slot, button, coords, &event.surface, qh);
                            }
                        }
                        Some(Hit::Status(widget)) => {
                            self.open_luna_status_menu(widget, &event.surface, qh);
                        }
                        Some(Hit::Clock)
                            if button == BTN_RIGHT && self.recipe.id == "xp-luna-columns" =>
                        {
                            self.open_luna_status_menu(Widget::Clock, &event.surface, qh);
                        }
                        Some(Hit::Task(index))
                            if button == BTN_RIGHT && self.recipe.id == "xp-luna-columns" =>
                        {
                            // LX5: the XP task button menu (Minimize/Restore,
                            // Close) replaces the settings shortcut here.
                            if self.focused_panel.as_ref() == Some(&event.surface) {
                                self.focused_target = Some(KeyboardTarget::Task(index));
                                self.request_redraw(qh);
                            }
                            self.open_task_menu(index, event.position.0, mirror_index, qh);
                        }
                        _ if button == BTN_RIGHT => {
                            if self.recipe.id == "xp-luna-columns" {
                                // Right-clicking empty taskbar opens
                                // the existing genuine RiceSpice taskbar page.
                                // Provider-owned tray and clock menus win above.
                                self.launch_luna_settings("taskbar");
                            }
                        }
                        Some(Hit::Launcher) => {
                            if self.focused_panel.as_ref() == Some(&event.surface) {
                                self.focused_target = Some(KeyboardTarget::Launcher);
                                self.request_redraw(qh);
                            }
                            // labwc >= 0.7.2 moved the keyboard to this taskbar
                            // before the press, which already closed the Start
                            // menu (keyboard leave): that was this click.
                            let closing_click = input_core::press_ends_focus_dismissal(
                                self.menu_focus_dismissed_at.take(),
                                Instant::now(),
                            );
                            if closing_click {
                                if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                                    eprintln!(
                                        "RicePlate: menu trace Start press ends a focus dismissal"
                                    );
                                }
                            } else {
                                self.activate_launcher(mirror_index, qh);
                            }
                            if self.menu_state.visible {
                                // Opened by the pointer: no pre-highlight.
                                self.menu_state.hide_selection();
                                self.redraw_menu(qh);
                            }
                        }
                        Some(Hit::Action(index)) => {
                            if self.focused_panel.as_ref() == Some(&event.surface) {
                                self.focused_target = Some(KeyboardTarget::Action(index));
                                self.request_redraw(qh);
                            }
                            if let Some(action) = self.recipe.actions.get(index as usize) {
                                let action_id = action.id.clone();
                                self.activate_action(&action_id, qh);
                            }
                        }
                        Some(Hit::Clock) => {
                            if button == BTN_LEFT {
                                if self.recipe.id == "xp-luna-columns" {
                                    // P2-5 (D-T5): XP shows a date tooltip on hover and opens
                                    // Date and Time Properties on double-click (no Win10 month panel).
                                    if luna_clock_double_click(
                                        &mut self.clock_last_click,
                                        Instant::now(),
                                        mirror_index,
                                    ) {
                                        self.launch_luna_settings("timezone");
                                    }
                                } else {
                                    self.toggle_calendar_for_panel(mirror_index, qh);
                                }
                            }
                        }
                        Some(Hit::Task(index)) => {
                            if self.focused_panel.as_ref() == Some(&event.surface) {
                                self.focused_target = Some(KeyboardTarget::Task(index));
                                self.request_redraw(qh);
                            }
                            self.activate_group(index, ActivationSource::Pointer);
                        }
                        Some(Hit::PreviousTasks) => {
                            if let Some(view) = recipe::task_view(
                                &self.recipe,
                                panel_width,
                                groups.len(),
                                panel_offset,
                            ) {
                                let next = view.start.saturating_sub(view.slots);
                                if let Some(index) = mirror_index {
                                    self.mirrors[index].task_offset = next;
                                } else {
                                    self.task_offset = next;
                                }
                                self.request_redraw(qh);
                            }
                        }
                        Some(Hit::NextTasks) => {
                            if let Some(view) = recipe::task_view(
                                &self.recipe,
                                panel_width,
                                groups.len(),
                                panel_offset,
                            ) {
                                let next = (view.start + view.slots)
                                    .min(groups.len().saturating_sub(view.slots));
                                if let Some(index) = mirror_index {
                                    self.mirrors[index].task_offset = next;
                                } else {
                                    self.task_offset = next;
                                }
                                self.request_redraw(qh);
                            }
                        }
                        None if button == BTN_LEFT => {
                            // Clicking neutral taskbar space is an explicit
                            // keyboard-focus gesture, not an application
                            // launch. OnDemand panels alone are not guaranteed
                            // keyboard focus by every compositor.
                            let output = match mirror_index {
                                Some(index) => {
                                    self.mirrors.get(index).map(|mirror| mirror.output.clone())
                                }
                                None => self.primary_output.clone(),
                            };
                            if let Some(output) = output {
                                self.focused_target = None;
                                self.begin_desktop_keyboard_focus(
                                    (0, 0),
                                    output,
                                    DesktopFocusTarget::Panel(event.surface.clone()),
                                    qh,
                                );
                            }
                        }
                        None => {}
                    }
                }
            }
        }
    }
}

impl RicePlate {
    /// Re-read `touch.json`: start or stop the opt-in auto-rotate worker.
    fn reload_touch_prefs(&mut self) {
        let want = auto_rotate::enabled();
        if want && self.auto_rotate.is_none() {
            self.auto_rotate = auto_rotate::Worker::start();
        } else if !want {
            self.auto_rotate = None;
        }
    }

    /// Hit slop: a touch anywhere in a panel's height reaches its button row.
    fn touch_position(&self, surface: &wl_surface::WlSurface, pos: (f64, f64)) -> (f64, f64) {
        let height = if let Some(mirror) = self
            .mirrors
            .iter()
            .find(|mirror| surface == mirror.surface.wl_surface())
        {
            mirror.height
        } else if surface == self.layer.wl_surface() {
            self.height
        } else {
            return pos;
        };
        touch_input::panel_slop_position(pos, height, self.recipe.height)
    }

    fn touch_dispatch(
        &mut self,
        qh: &QueueHandle<Self>,
        actions: Vec<touch_input::Action>,
        time: u32,
    ) {
        use touch_input::Action;
        let Some(surface) = self.touch_surface.clone() else {
            return;
        };
        let at = |app: &Self, p| app.touch_position(&surface, p);
        let button = |button, press: bool| {
            if press {
                PointerEventKind::Press {
                    time,
                    button,
                    serial: 0,
                }
            } else {
                PointerEventKind::Release {
                    time,
                    button,
                    serial: 0,
                }
            }
        };
        let mut events = Vec::new();
        for action in actions {
            let (position, kinds) = match action {
                Action::Hover(p) => (at(self, p), vec![PointerEventKind::Enter { serial: 0 }]),
                Action::Tap(p) => (
                    at(self, p),
                    vec![button(BTN_LEFT, true), button(BTN_LEFT, false)],
                ),
                Action::LongPress(p) => (
                    at(self, p),
                    vec![button(BTN_RIGHT, true), button(BTN_RIGHT, false)],
                ),
                Action::DragStart(p) => (at(self, p), vec![button(BTN_LEFT, true)]),
                Action::DragMove(p) => (at(self, p), vec![PointerEventKind::Motion { time }]),
                Action::DragEnd(p) => (at(self, p), vec![button(BTN_LEFT, false)]),
                Action::Leave => ((0.0, 0.0), vec![PointerEventKind::Leave { serial: 0 }]),
            };
            for kind in kinds {
                events.push(PointerEvent {
                    surface: surface.clone(),
                    position,
                    kind,
                });
            }
        }
        self.handle_pointer_events(qh, &events);
        if !self.touch_tracker.is_active() {
            self.touch_surface = None;
        }
    }

    fn touch_cancel(&mut self, qh: &QueueHandle<Self>) {
        let actions = self.touch_tracker.cancel();
        self.touch_dispatch(qh, actions, 0);
        self.touch_surface = None;
    }

    /// Fire a pending long press (the loop wakes at the tracker deadline).
    fn process_touch_timer(&mut self, qh: &QueueHandle<Self>) {
        let actions = self.touch_tracker.tick(Instant::now());
        if !actions.is_empty() {
            self.touch_dispatch(qh, actions, 0);
        }
    }
}

impl TouchHandler for RicePlate {
    fn down(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        touch: &wl_touch::WlTouch,
        _serial: u32,
        time: u32,
        surface: wl_surface::WlSurface,
        id: i32,
        position: (f64, f64),
    ) {
        if self.touch.as_ref() != Some(touch) {
            return;
        }
        let actions = self.touch_tracker.down(id, position, Instant::now());
        if !actions.is_empty() {
            self.touch_surface = Some(surface);
            self.touch_dispatch(qh, actions, time);
        }
    }
    fn up(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        _: &wl_touch::WlTouch,
        _serial: u32,
        time: u32,
        id: i32,
    ) {
        let actions = self.touch_tracker.up(id, Instant::now());
        self.touch_dispatch(qh, actions, time);
    }
    fn motion(
        &mut self,
        _: &Connection,
        qh: &QueueHandle<Self>,
        _: &wl_touch::WlTouch,
        time: u32,
        id: i32,
        position: (f64, f64),
    ) {
        let actions = self.touch_tracker.motion(id, position);
        self.touch_dispatch(qh, actions, time);
    }
    fn shape(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_touch::WlTouch,
        _: i32,
        _: f64,
        _: f64,
    ) {
    }
    fn orientation(
        &mut self,
        _: &Connection,
        _: &QueueHandle<Self>,
        _: &wl_touch::WlTouch,
        _: i32,
        _: f64,
    ) {
    }
    fn cancel(&mut self, _: &Connection, qh: &QueueHandle<Self>, _: &wl_touch::WlTouch) {
        self.touch_cancel(qh);
    }
}

// The text-input manager has no runtime events, but the proxy's typed
// dispatch must still be registered for wayland-client.
impl Dispatch<WpFractionalScaleManagerV1, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &WpFractionalScaleManagerV1,
        _: wp_fractional_scale_manager_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WpCursorShapeManagerV1, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &WpCursorShapeManagerV1,
        _: wp_cursor_shape_manager_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WpCursorShapeDeviceV1, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &WpCursorShapeDeviceV1,
        _: wp_cursor_shape_device_v1::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

fn spawn_terminal_desktop_spec(spec: &installed_apps::LaunchSpec) -> Option<std::process::Child> {
    if spec.exec_argv.is_empty() {
        return None;
    }
    for term in [
        "foot",
        "x-terminal-emulator",
        "alacritty",
        "kitty",
        "xfce4-terminal",
        "gnome-terminal",
        "konsole",
    ] {
        let mut cmd = Command::new(term);
        if term == "gnome-terminal" {
            cmd.arg("--").args(&spec.exec_argv);
        } else {
            cmd.arg("-e").args(&spec.exec_argv);
        }
        if let Some(dir) = spec.work_dir.as_ref().filter(|d| d.is_dir()) {
            cmd.current_dir(dir);
        }
        if let Ok(child) = cmd.spawn() {
            return Some(child);
        }
    }
    None
}

fn spawn_desktop_fallback(path: &std::path::Path) -> Option<std::process::Child> {
    let spec = installed_apps::parse_launch_spec(path)?;
    if spec.terminal {
        return spawn_terminal_desktop_spec(&spec);
    }
    if !spec.desktop_id.is_empty() {
        if let Ok(child) = Command::new("gtk-launch").arg(&spec.desktop_id).spawn() {
            return Some(child);
        }
    }
    let (program, args) = spec.exec_argv.split_first()?;
    let mut cmd = Command::new(program);
    cmd.args(args);
    if let Some(dir) = spec.work_dir.as_ref().filter(|d| d.is_dir()) {
        cmd.current_dir(dir);
    }
    cmd.spawn().ok()
}

impl Dispatch<WpViewporter, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &WpViewporter,
        _: wp_viewporter::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WpViewport, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &WpViewport,
        _: wp_viewport::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<WpFractionalScaleV1, wl_surface::WlSurface> for RicePlate {
    fn event(
        state: &mut Self,
        _: &WpFractionalScaleV1,
        event: wp_fractional_scale_v1::Event,
        surface: &wl_surface::WlSurface,
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        let wp_fractional_scale_v1::Event::PreferredScale { scale } = event else {
            return;
        };
        // Bounded: 0.5x..4x; anything else keeps 1:1 rendering.
        let scale = if (60..=480).contains(&scale) {
            scale
        } else {
            120
        };
        let menu_surface = state
            .menu_layer
            .iter()
            .chain(state.menu_mirrors.iter())
            .any(|layer| layer.surface.wl_surface() == surface);
        if menu_surface && std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
            eprintln!("RicePlate: menu trace preferred scale {scale}/120");
        }
        if state.surface_scales.preferred(surface, scale) {
            if std::env::var_os("RICEBOWL_DE_TRACE_SCALE").is_some() {
                eprintln!("RicePlate: surface preferred scale {scale}/120 {surface:?}");
            }
            state.redraw_scaled_surface(surface, qh);
        }
    }
}

impl Dispatch<ZwpTextInputManagerV3, ()> for RicePlate {
    fn event(
        _: &mut Self,
        _: &ZwpTextInputManagerV3,
        _: zwp_text_input_manager_v3::Event,
        _: &(),
        _: &Connection,
        _: &QueueHandle<Self>,
    ) {
    }
}

impl Dispatch<ZwpTextInputV3, ()> for RicePlate {
    fn event(
        state: &mut Self,
        proxy: &ZwpTextInputV3,
        event: zwp_text_input_v3::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if state
            .native_ime
            .as_ref()
            .is_none_or(|ime| ime.input != *proxy)
        {
            return;
        }
        match event {
            zwp_text_input_v3::Event::Enter { surface } => {
                let editable = state.luna_dialog.as_ref().is_some_and(|dialog| {
                    dialog.surface.wl_surface() == &surface
                        && matches!(
                            dialog.state.kind,
                            luna_dialog::Kind::Run | luna_dialog::Kind::FileRename
                        )
                });
                let ime = state.native_ime.as_mut().expect("checked above");
                ime.focused_surface = Some(surface.clone());
                ime.enabled_surface = None;
                ime.menu_view = None;
                ime.menu_query.clear();
                ime.pending.reset();
                ime.composing = false;
                ime.recent_commit = None;
                state.menu_state.preedit = None;
                if editable {
                    ime.enabled_surface = Some(surface);
                    ime.input.enable();
                    ime.input
                        .set_content_type(ContentHint::PreeditShown, ContentPurpose::Normal);
                    state.refresh_ime_state(ChangeCause::Other);
                } else {
                    // Some compositors retain the old enabled state when
                    // Leave overtakes our close. Reset it on this fresh Enter
                    // before allowing a different editor on the same surface.
                    ime.input.disable();
                    ime.input.commit();
                    ime.committed_serial = ime.committed_serial.wrapping_add(1);
                    state.sync_menu_ime(ChangeCause::Other);
                }
            }
            zwp_text_input_v3::Event::Leave { surface } => {
                let ime = state.native_ime.as_mut().expect("checked above");
                if ime.focused_surface.as_ref() != Some(&surface) {
                    return;
                }
                ime.focused_surface = None;
                // After Leave the protocol rejects requests until Enter:
                // do not issue a late disable/commit on the old surface.
                ime.enabled_surface = None;
                ime.menu_view = None;
                ime.menu_query.clear();
                ime.pending.reset();
                ime.composing = false;
                ime.recent_commit = None;
                if state.menu_state.preedit.take().is_some() {
                    state.redraw_menu(qh);
                }
                if let Some(dialog) = state.luna_dialog.as_mut() {
                    if dialog.surface.wl_surface() == &surface {
                        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                            eprintln!(
                                "RicePlate: Luna dialog IME leave dropped_preedit={}",
                                dialog.state.preedit.is_some()
                            );
                        }
                        dialog.state.preedit = None;
                        state.redraw_luna_dialog();
                    }
                }
            }
            zwp_text_input_v3::Event::PreeditString {
                text,
                cursor_begin,
                cursor_end,
            } => {
                if let Some(ime) = state.native_ime.as_mut() {
                    ime.pending.preedit(text, cursor_begin, cursor_end);
                }
            }
            zwp_text_input_v3::Event::CommitString { text } => {
                if let Some(ime) = state.native_ime.as_mut() {
                    ime.pending.commit(text);
                }
            }
            zwp_text_input_v3::Event::DeleteSurroundingText {
                before_length,
                after_length,
            } => {
                if let Some(ime) = state.native_ime.as_mut() {
                    ime.pending.delete(before_length, after_length);
                }
            }
            zwp_text_input_v3::Event::Done { serial } => {
                let (pending, owned, matches_serial, menu_view) = {
                    let ime = state.native_ime.as_mut().expect("checked above");
                    (
                        std::mem::take(&mut ime.pending),
                        ime.enabled_surface.clone(),
                        ime.committed_serial == serial,
                        ime.menu_view,
                    )
                };
                if menu_view.is_some() {
                    if matches_serial
                        && state.editable_menu_view() == menu_view
                        && owned.is_some()
                        && owned.as_ref() == state.active_menu.as_ref()
                        && state.menu_state.apply_ime(&pending)
                    {
                        state
                            .native_ime
                            .as_mut()
                            .expect("checked above")
                            .accept_done(&pending, state.menu_state.preedit.is_some());
                        state.sync_menu_ime(ChangeCause::InputMethod);
                        state.redraw_menu(qh);
                    }
                    return;
                }
                let matching = owned.as_ref().is_some_and(|surface| {
                    state
                        .luna_dialog
                        .as_ref()
                        .is_some_and(|dialog| dialog.surface.wl_surface() == surface)
                });
                if !matching {
                    return;
                }
                let updated = state
                    .luna_dialog
                    .as_mut()
                    .is_some_and(|dialog| dialog.state.apply_ime(&pending));
                if updated {
                    if let Some(ime) = state.native_ime.as_mut() {
                        let composing = state
                            .luna_dialog
                            .as_ref()
                            .is_some_and(|dialog| dialog.state.preedit.is_some());
                        if std::env::var_os("RICEBOWL_DE_TRACE_MENU").is_some() {
                            // Sizes only: never log editor or composition text.
                            let dialog = state.luna_dialog.as_ref().expect("matched above");
                            eprintln!(
                                "RicePlate: Luna dialog IME done preedit_chars={} chars={} caret={}",
                                dialog
                                    .state
                                    .preedit
                                    .as_ref()
                                    .map_or(0, |preedit| preedit.text.chars().count()),
                                dialog.state.input.chars().count(),
                                dialog.state.cursor,
                            );
                        }
                        ime.accept_done(&pending, composing);
                    }
                    state.redraw_luna_dialog();
                    // A mismatched Done is still an edit per protocol, but
                    // the IME-facing state must not be synchronized until
                    // the compositor catches up with the committed serial.
                    if matches_serial {
                        state.refresh_ime_state(ChangeCause::InputMethod);
                    }
                }
            }
            // Action events are not authority to execute a Run command.
            // Only explicit Return/key/click in the user's focused dialog can.
            _ => {}
        }
    }
}

impl Dispatch<ZwlrForeignToplevelManagerV1, ()> for RicePlate {
    fn event(
        state: &mut Self,
        _: &ZwlrForeignToplevelManagerV1,
        event: zwlr_foreign_toplevel_manager_v1::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        match event {
            zwlr_foreign_toplevel_manager_v1::Event::Toplevel { toplevel } => {
                // A newly created ordinary application must not be starved by
                // the 8px Exclusive desktop keyboard lease. Waiting for that
                // window to become active is circular: the lease can prevent
                // the compositor from granting its first keyboard focus.
                // Retire the lease on this actual compositor new-toplevel
                // event; the app still needs its own normal focus negotiation.
                if state.desktop_keyboard_focus_layer.is_some() {
                    state.close_desktop_keyboard_focus();
                }
                if state.tasks.len() >= recipe::MAX_TRACKED_TASKS {
                    toplevel.destroy();
                } else {
                    state.tasks.push(Task {
                        handle: toplevel,
                        title: String::new(),
                        app_id: String::new(),
                        active: false,
                        minimized: false,
                        maximized: false,
                        ready: false,
                        state_seen: false,
                    });
                }
            }
            zwlr_foreign_toplevel_manager_v1::Event::Finished => {
                if state.trace_window_events {
                    eprintln!("RicePlate window event=manager-finished");
                }
                state.toplevel_manager = None;
                state.finish_window_close(window_close::Reply::Unavailable);
                state.tasks.clear();
                state.show_desktop.reset();
                state.taskbar_actions.reset();
                state.task_offset = 0;
                state.request_redraw(qh);
            }
            _ => {}
        }
    }

    // The compositor creates a new handle in the `toplevel` *event*.
    // Without an event-created-child specialization, wayland-client panics
    // before our event handler can add the first real application window.
    wayland_client::event_created_child!(RicePlate, ZwlrForeignToplevelManagerV1, [
        zwlr_foreign_toplevel_manager_v1::EVT_TOPLEVEL_OPCODE => (ZwlrForeignToplevelHandleV1, ()),
    ]);
}

impl Dispatch<ZwlrForeignToplevelHandleV1, ()> for RicePlate {
    fn event(
        state: &mut Self,
        proxy: &ZwlrForeignToplevelHandleV1,
        event: zwlr_foreign_toplevel_handle_v1::Event,
        _: &(),
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if let zwlr_foreign_toplevel_handle_v1::Event::Closed = event {
            if let Some(index) = state.tasks.iter().position(|task| task.handle == *proxy) {
                // Preserve the selected group by real handle identity before
                // deleting an index: every following group can move left.
                let selected_handles = match state.focused_target {
                    Some(KeyboardTarget::Task(selected)) => {
                        state.grouped_tasks().get(selected).map(|group| {
                            group
                                .members
                                .iter()
                                .map(|&member| state.tasks[member].handle.clone())
                                .collect::<Vec<_>>()
                        })
                    }
                    _ => None,
                };
                if state.trace_window_events {
                    eprintln!(
                        "RicePlate window event=closed app_id={:?}",
                        state.tasks[index].app_id
                    );
                }
                state.tasks.remove(index).handle.destroy();
                state.window_close_gone(proxy, qh);
                // The restore transaction must never retain a destroyed
                // compositor proxy after a client exits.
                state.show_desktop.closed(proxy);
                state.taskbar_actions.closed(proxy);
                let groups = state.grouped_tasks();
                state.task_offset = state.task_offset.min(groups.len().saturating_sub(1));
                if matches!(state.focused_target, Some(KeyboardTarget::Task(_))) {
                    // A selection that was stale before Closed also fails closed.
                    let handles = selected_handles.unwrap_or_default();
                    let members: Vec<Vec<_>> = groups
                        .iter()
                        .map(|group| {
                            group
                                .members
                                .iter()
                                .map(|&member| state.tasks[member].handle.clone())
                                .collect()
                        })
                        .collect();
                    state.focused_target = task_navigation::remap_after_close(
                        state.focused_target,
                        &handles,
                        &members,
                    );
                }
                if let Some(active) = state
                    .tasks
                    .iter()
                    .position(|task| task.active && task.ready)
                {
                    state.reveal_task(active);
                }
                state.request_redraw(qh);
            }
            return;
        }
        if let Some(index) = state.tasks.iter().position(|task| task.handle == *proxy) {
            let task = &mut state.tasks[index];
            let mut refresh = false;
            let mut application_activated = false;
            match event {
                zwlr_foreign_toplevel_handle_v1::Event::Title { title } => {
                    task.title = title.chars().take(256).collect()
                }
                zwlr_foreign_toplevel_handle_v1::Event::AppId { app_id } => {
                    task.app_id = app_id.chars().take(256).collect()
                }
                zwlr_foreign_toplevel_handle_v1::Event::State { state: states } => {
                    let window_state = task_groups::decode_window_state(&states);
                    task.active = window_state.active;
                    task.minimized = window_state.minimized;
                    task.maximized = window_state.maximized;
                    task.state_seen = true;
                    application_activated = window_state.active;
                }
                zwlr_foreign_toplevel_handle_v1::Event::Done => {
                    task.ready = true;
                    if task.state_seen {
                        state.taskbar_actions.confirmed(proxy, task.minimized);
                        task.state_seen = false;
                    }
                    refresh = true;
                }
                _ => {}
            }
            // An application becoming active is authoritative compositor
            // evidence that desktop icon focus is no longer appropriate.
            // Drop the ephemeral Exclusive 8px focus lease immediately, rather
            // than leaving a stale keyboard owner until its five-second TTL.
            if application_activated {
                state.close_desktop_keyboard_focus();
            }
            if refresh {
                if state.trace_window_events {
                    let task = &state.tasks[index];
                    // App IDs are escaped; titles and user content are never traced.
                    eprintln!(
                        "RicePlate window event=ready app_id={:?} active={} minimized={} maximized={}",
                        task.app_id, task.active, task.minimized, task.maximized
                    );
                    eprintln!(
                        "RicePlate window group_count={} visible_windows={}",
                        state.grouped_tasks().len(),
                        state.tasks.iter().filter(|task| task.ready).count()
                    );
                }
                if state.tasks[index].active {
                    state.reveal_task(index);
                }
                state.request_redraw(qh);
            }
        }
    }
}

impl ShmHandler for RicePlate {
    fn shm_state(&mut self) -> &mut Shm {
        &mut self.shm
    }
}

impl Dispatch<wl_callback::WlCallback, MenuResizeBarrier> for RicePlate {
    fn event(
        state: &mut Self,
        _: &wl_callback::WlCallback,
        event: wl_callback::Event,
        barrier: &MenuResizeBarrier,
        _: &Connection,
        qh: &QueueHandle<Self>,
    ) {
        if !matches!(event, wl_callback::Event::Done { .. }) {
            return;
        }
        let Some(menu) = state
            .menu_layer
            .iter_mut()
            .chain(state.menu_mirrors.iter_mut())
            .find(|menu| menu.surface.wl_surface() == &barrier.surface)
        else {
            return;
        };
        let Some(size) = menu.resize.barrier_done(barrier.generation) else {
            return;
        };
        // The compositor saw our request and answered with another size.
        eprintln!(
            "RicePlate: compositor sets native menu to {size:?} (requested {:?}); adopting it",
            menu.size
        );
        menu.size = size;
        menu.pool = None;
        state.settle_menu_layer(&barrier.surface, qh);
    }
}

delegate_registry!(RicePlate);
impl ProvidesRegistryState for RicePlate {
    fn registry(&mut self) -> &mut RegistryState {
        &mut self.registry
    }
    registry_handlers![OutputState, SeatState];
}
smithay_client_toolkit::delegate_dispatch2!(RicePlate);

#[cfg(test)]
mod tests {
    #[test]
    fn print_layout_reports_real_hit_geometry_and_rejects_bad_input() {
        let path = "/nonexistent/recipe.json";
        let style = recipe::parse(
            include_str!("../../../examples/wayland/heritage-composer-v10.json"),
            None,
        )
        .unwrap();
        let report: serde_json::Value =
            serde_json::from_str(&layout_report(&style, 1366, 768, 0).unwrap()).unwrap();
        assert_eq!(report["logical_width"], 1366);
        let items = report["items"].as_array().unwrap();
        assert!(items.iter().any(|item| item["widget"] == "Launcher"
            && item["interactive"] == true
            && item["hit"] == "Launcher"));
        // Labels and gaps are drawn but never advertised as controls.
        assert!(items
            .iter()
            .filter(|item| item["interactive"] == false)
            .all(|item| item["hit"].is_null()));
        assert!(items.iter().all(|item| item["width"].as_u64().unwrap() > 0
            && item["x"].as_u64().unwrap() + item["width"].as_u64().unwrap() <= 1366));
        assert_eq!(report["icons"].as_array().unwrap().len(), 3);
        assert!(report["icons"].as_array().unwrap().iter().all(|icon| {
            icon["label_ink_width"].as_u64().unwrap() <= icon["label_plate_width"].as_u64().unwrap()
        }));
        assert!(report["icons"]
            .as_array()
            .unwrap()
            .iter()
            .all(|icon| icon["x"].as_u64().unwrap() + 104 <= 1366));
        // A compact output hides the declared widgets it cannot honestly host.
        let compact: serde_json::Value =
            serde_json::from_str(&layout_report(&style, 640, 480, 0).unwrap()).unwrap();
        assert!(compact["widgets"]
            .as_array()
            .unwrap()
            .iter()
            .any(|widget| widget["x"].is_null()));
        assert!(print_layout(path, "0", "768", "0").is_err());
        assert!(print_layout(path, "1366", "0", "0").is_err());
        assert!(print_layout(path, "wide", "768", "0").is_err());
        assert!(print_layout(path, "1366", "768", "9999").is_err());
        assert!(print_layout(path, "1366", "768", "0").is_err());
    }

    use super::*;

    #[test]
    fn menu_resize_ignores_queued_stale_configures_until_the_barrier() {
        // Nested labwc: the menu is asked for 400x380 but a burst of
        // configures for the old 320x304 is already queued (labwc configures
        // every layer on any layer commit). They are not a refusal.
        let old = (native_menu::WIDTH, native_menu::HEIGHT);
        let want = (400, 380);
        let mut resize = MenuResize::default();
        let generation = resize.begin();
        for _ in 0..16 {
            assert_eq!(
                resize.on_configure(want, old),
                MenuSizeDecision::AwaitBarrier
            );
        }
        // The compositor's answer to the request arrives before the barrier.
        assert_eq!(resize.on_configure(want, want), MenuSizeDecision::Accept);
        assert_eq!(resize.barrier_done(generation), None);
        assert_eq!(resize.on_configure(want, want), MenuSizeDecision::Accept);
    }

    #[test]
    fn menu_resize_adopts_a_real_compositor_clamp_exactly_once() {
        let old = (native_menu::WIDTH, native_menu::HEIGHT);
        let want = (400, 380);
        let mut resize = MenuResize::default();
        let generation = resize.begin();
        assert_eq!(
            resize.on_configure(want, old),
            MenuSizeDecision::AwaitBarrier
        );
        // Barrier completes without a matching configure: adopt the answer.
        assert_eq!(resize.barrier_done(generation), Some(old));
        assert_eq!(resize.barrier_done(generation), None);
        // Later mismatching configures are authoritative immediately.
        assert_eq!(
            resize.on_configure(old, (360, 342)),
            MenuSizeDecision::Adopt((360, 342))
        );
    }

    #[test]
    fn menu_resize_superseded_barrier_and_zero_axes() {
        let mut resize = MenuResize::default();
        let first = resize.begin();
        let second = resize.begin();
        assert_eq!(
            resize.on_configure((400, 380), (320, 304)),
            MenuSizeDecision::AwaitBarrier
        );
        // A barrier from an older request must not settle the newer one.
        assert_eq!(resize.barrier_done(first), None);
        assert_eq!(resize.barrier_done(second), Some((320, 304)));
        // Zero axes mean "client's choice" and are never adopted.
        let mut resize = MenuResize::default();
        assert_eq!(
            resize.on_configure((400, 380), (0, 0)),
            MenuSizeDecision::Accept
        );
        assert_eq!(
            resize.on_configure((400, 380), (0, 380)),
            MenuSizeDecision::Accept
        );
    }

    #[test]
    fn small_menu_raster_keeps_full_source_and_pointer_targets() {
        let width = native_menu::WIDTH;
        let height = native_menu::HEIGHT;
        let size = native_menu::fitted_size(320, 240, 36);
        let mut original = vec![0_u8; (width * height * 4) as usize];
        for y in 0..height {
            for x in 0..width {
                let offset = ((y * width + x) * 4) as usize;
                original[offset] = (x % 256) as u8;
                original[offset + 1] = (y % 256) as u8;
                original[offset + 3] = 255;
            }
        }
        let mut fitted = vec![0_u8; (size.0 * size.1 * 4) as usize];
        fit_menu_pixels(&original, &mut fitted, size);
        for (x, y) in [(0, 0), (size.0 / 2, size.1 / 2), (size.0 - 1, size.1 - 1)] {
            let dst = ((y * size.0 + x) * 4) as usize;
            let src_x = x * width / size.0;
            let src_y = y * height / size.1;
            let src = ((src_y * width + src_x) * 4) as usize;
            assert_eq!(&fitted[dst..dst + 4], &original[src..src + 4]);
        }
    }

    #[test]
    fn enlarged_luna_menu_interpolates_glyph_edges_without_changing_input_space() {
        let (sw, sh) = (native_menu::WIDTH, native_menu::HEIGHT);
        let mut original = vec![0_u8; (sw * sh * 4) as usize];
        for y in 0..sh {
            for x in 0..sw {
                let pos = ((y * sw + x) * 4) as usize;
                let light = if x < sw / 2 { 0 } else { 255 };
                original[pos..pos + 4].copy_from_slice(&[light, light, light, 255]);
            }
        }
        let size = (400, 380);
        let mut smooth = vec![0; (size.0 * size.1 * 4) as usize];
        let mut stepped = smooth.clone();
        fit_luna_menu_pixels(&original, &mut smooth, size);
        fit_menu_pixels(&original, &mut stepped, size);
        assert_ne!(smooth, stepped);
        assert!(smooth.chunks_exact(4).all(|pixel| pixel[3] == 255));
        // Interpolated edge values are new only at actual source transitions.
        assert!(smooth
            .chunks_exact(4)
            .any(|pixel| pixel[0] > 0 && pixel[0] < 255));
        assert_eq!(&smooth[0..4], &[0, 0, 0, 255]);
        assert_eq!(&smooth[smooth.len() - 4..], &[255, 255, 255, 255]);
        let center = native_menu::input_coords((200.0, 190.0), size);
        assert_eq!(center, (160.0, 152.0));
    }

    #[test]
    fn compact_native_menu_paints_readable_rows_at_output_resolution() {
        let source = include_str!("../../../tests/fixtures/riceplate-desktop-v5.json");
        let style = recipe::parse(source, Some("mockup-desktop")).unwrap();
        let menu = style.menu.as_ref().unwrap();
        let size = native_menu::fitted_size(320, 240, 36);
        assert!(native_menu::compact_layout(size));
        let mut state = native_menu::MenuState::default();
        state.open();
        let mut frame = vec![0_u8; (size.0 * size.1 * 4) as usize];
        paint_compact_menu(&mut frame, menu, &style, &state, size);
        let chosen = ((native_menu::COMPACT_ACTION_TOP + 14) * size.0 + size.0 - 16) as usize * 4;
        assert_eq!(
            &frame[chosen..chosen + 4],
            &if style.hover != 0 {
                style.hover
            } else {
                style.active
            }
            .to_le_bytes()
        );
        let mut next = frame.clone();
        state.select_by(menu, 1);
        paint_compact_menu(&mut next, menu, &style, &state, size);
        assert_ne!(frame, next);
        assert_eq!(
            state.compact_hit(menu, 12.0, 77.0, size),
            Some(MenuHit::Action(0))
        );
        assert_eq!(
            state.compact_hit(menu, 12.0, 111.0, size),
            Some(MenuHit::Action(1))
        );
    }

    #[test]
    fn native_start_menu_paints_distinct_schema_v6_sidebar_geometry() {
        let source = include_str!("../../../tests/fixtures/riceplate-desktop-v5.json");
        let mut data: serde_json::Value = serde_json::from_str(source).unwrap();
        data["schema_version"] = serde_json::json!(6);
        let tabs = recipe::parse(&data.to_string(), Some("mockup-desktop")).unwrap();
        data["menu"]["presentation"] = serde_json::json!("sidebar");
        let sidebar = recipe::parse(&data.to_string(), Some("mockup-desktop")).unwrap();
        let mut state = native_menu::MenuState::default();
        state.open();
        let mut tabs_frame = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        let mut sidebar_frame = tabs_frame.clone();
        paint_menu(&mut tabs_frame, tabs.menu.as_ref().unwrap(), &tabs, &state);
        paint_menu(
            &mut sidebar_frame,
            sidebar.menu.as_ref().unwrap(),
            &sidebar,
            &state,
        );
        fn pixel(frame: &[u8], x: usize, y: usize) -> &[u8] {
            let index = (y * native_menu::WIDTH as usize + x) * 4;
            &frame[index..index + 4]
        }
        // The old selected horizontal tab extends across x=140. A left
        // sidebar's group highlight does not paint into the right column.
        assert_eq!(pixel(&tabs_frame, 140, 50), &tabs.active.to_le_bytes());
        assert_eq!(
            pixel(&sidebar_frame, 140, 50),
            &sidebar.background.to_le_bytes()
        );
        assert_eq!(pixel(&sidebar_frame, 2, 50), &sidebar.active.to_le_bytes());
        assert_ne!(tabs_frame, sidebar_frame);
    }

    #[test]
    fn sidebar_menu_labels_that_overflow_at_font_scale_two_end_in_an_ellipsis() {
        // The Orbit Composer case: a 320 px sidebar menu at font_scale 2 has
        // room for ten cells; a longer label used to be cut with no marker.
        let source = include_str!("../../../tests/fixtures/riceplate-desktop-v5.json");
        let mut data: serde_json::Value = serde_json::from_str(source).unwrap();
        data["schema_version"] = serde_json::json!(6);
        data["menu"]["presentation"] = serde_json::json!("sidebar");
        let mut style = recipe::parse(&data.to_string(), Some("mockup-desktop")).unwrap();
        style.font_scale = 2;
        let menu = style.menu.as_ref().unwrap();
        let mut state = native_menu::MenuState::default();
        state.open();
        let actions = state.actions(menu);
        // Row 0 ("Applications") is selected and overflows ten cells.
        let label = state.label(actions[0]).to_owned();
        assert!(
            label.chars().count() > 10,
            "fixture label must overflow: {label}"
        );
        let shown = fit_cells(&label, 21 / 2, &style);
        assert!(shown.ends_with('…'), "{shown}");
        assert_eq!(shown.chars().count(), 10);
        assert_eq!(
            fit_cells(state.label(actions[1]), 21 / 2, &style),
            state.label(actions[1]),
            "labels that fit are untouched"
        );

        let width = native_menu::WIDTH;
        let height = native_menu::HEIGHT;
        let mut frame = vec![0; (width * height * 4) as usize];
        paint_menu(&mut frame, menu, &style, &state);
        // Reference: the same text alone on the selection colour.
        let x = native_menu::SIDEBAR_WIDTH + 4 + 12;
        let top = native_menu::ACTION_TOP;
        let y = top + native_menu::ACTION_HEIGHT.saturating_sub(16) / 2;
        let mut reference = vec![0; (width * height * 4) as usize];
        for pixel in reference.chunks_exact_mut(4) {
            pixel.copy_from_slice(&style.active.to_le_bytes());
        }
        draw_rice_text(
            &mut reference,
            width,
            height,
            x,
            y,
            &shown,
            style.foreground,
            &style,
        );
        let region = |buffer: &[u8]| -> Vec<u8> {
            let mut out = Vec::new();
            for row in y..y + 16 {
                let start = ((row * width + x) * 4) as usize;
                out.extend_from_slice(&buffer[start..start + 10 * 16 * 4]);
            }
            out
        };
        assert_eq!(region(&frame), region(&reference));
        // The marker is three real dots, not the '?' replacement cell.
        let mut question = vec![0; 16 * 16 * 4];
        let mut dots = question.clone();
        draw_rice_text(&mut question, 16, 16, 0, 0, "?", 0xffff_ffff, &style);
        draw_rice_text(&mut dots, 16, 16, 0, 0, "…", 0xffff_ffff, &style);
        assert_ne!(question, dots);
        assert!(dots.iter().any(|&byte| byte != 0));
    }

    #[test]
    fn composed_menu_paints_headers_and_real_app_grid_tiles() {
        let source = include_str!("../../../tests/fixtures/riceplate-composed-v6.json");
        let style = recipe::parse(source, Some("mockup-composed")).unwrap();
        let mut state = native_menu::MenuState::default();
        state.apps.push(installed_apps::App {
            action: "desktop:test.desktop".into(),
            name: "Test Editor".into(),
            search_text: "test editor".into(),
            path: "/usr/share/applications/test.desktop".into(),
            category: crate::installed_apps::Category::Other,
        });
        state.open();
        let mut frame = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        paint_menu(&mut frame, style.menu.as_ref().unwrap(), &style, &state);
        let first = (212 * native_menu::WIDTH + 200) as usize * 4;
        assert_eq!(&frame[first..first + 4], &style.background.to_le_bytes());
        state.select_by(style.menu.as_ref().unwrap(), 2);
        let mut selected = frame.clone();
        paint_menu(&mut selected, style.menu.as_ref().unwrap(), &style, &state);
        assert_eq!(&selected[first..first + 4], &style.active.to_le_bytes());
        assert_ne!(frame, selected);
    }

    #[test]
    fn native_tray_paints_live_pixmap_and_reserves_real_hit_regions() {
        let style = recipe::load("classic").unwrap();
        let width = 1024;
        let height = style.height;
        let mut canvas = vec![0; (width * height * 4) as usize];
        let view = tray::State {
            entries: vec![tray::Entry {
                bus_name: "org.test.SNI".into(),
                title: "Test".into(),
                icon: Some(tray::Icon {
                    width: 1,
                    height: 1,
                    argb: vec![255, 33, 88, 199],
                    larger: None,
                }),
                is_menu: false,
                needs_attention: false,
            }],
        };
        paint_panel(
            &mut canvas,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &view,
            0,
            None,
            None,
            None,
        );
        let region = recipe::layout(&style, width, 0)
            .into_iter()
            .find(|placed| placed.widget == Widget::Tray)
            .unwrap();
        assert_eq!(region.width, tray::WIDTH);
        assert_eq!(
            recipe::hit((region.x + 4) as f64, width, 0, 0, &style),
            Some(Hit::Tray(0))
        );
        let painted = ((height / 2 * width + region.x + 4) * 4) as usize;
        assert_ne!(
            &canvas[painted..painted + 4],
            &style.background.to_le_bytes()
        );
        assert_eq!(
            recipe::hit(
                (region.x + 4 * tray::SLOT_WIDTH + 1) as f64,
                width,
                0,
                0,
                &style
            ),
            None
        );
    }

    #[test]
    fn luna_overflow_chevron_is_backed_by_real_sni_popup_hit() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let view = tray::State {
            entries: (0..6)
                .map(|index| tray::Entry {
                    bus_name: format!("org.example.Test{index}"),
                    title: format!("Test {index}"),
                    icon: None,
                    is_menu: false,
                    needs_attention: false,
                })
                .collect(),
        };
        assert_eq!(view.visible_count(), tray::VISIBLE_ITEMS - 1);
        assert_eq!(view.overflow_count(), 3);
        let width = 1366;
        let height = style.height;
        let mut pixels = vec![0; (width * height * 4) as usize];
        paint_panel(
            &mut pixels,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &view,
            0,
            None,
            None,
            None,
        );
        let rect = recipe::layout(&style, width, 0)
            .into_iter()
            .find(|placed| placed.widget == Widget::Tray)
            .unwrap();
        let x = rect.x + tray::SLOT_WIDTH * (tray::VISIBLE_ITEMS - 1) as u32;
        assert_eq!(
            recipe::hit((x + 14) as f64, width, 0, 0, &style),
            Some(Hit::Tray(tray::VISIBLE_ITEMS - 1))
        );
        let colored = ((height / 2 * width + x + 14) * 4) as usize;
        assert_ne!(
            &pixels[colored..colored + 4],
            &style.background.to_le_bytes()
        );
        let mut empty = vec![0; pixels.len()];
        paint_panel(
            &mut empty,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        assert_ne!(pixels, empty);
    }

    #[test]
    fn tray_overflow_popup_draws_distinct_pages_and_selection() {
        let style = recipe::load("classic").unwrap();
        let mut state = tray::State::default();
        for index in 0..12 {
            state.entries.push(tray::Entry {
                bus_name: format!("org.test.Item{index}"),
                title: format!("App {index}"),
                icon: None,
                is_menu: false,
                needs_attention: index == 7,
            });
        }
        let mut popup = tray::Popup::default();
        popup.open(state.entries.len());
        let mut first = vec![0; (tray::POPUP_WIDTH * tray::POPUP_HEIGHT * 4) as usize];
        let mut second = first.clone();
        paint_tray_popup(&mut first, &style, &state, &popup);
        popup.page(1, state.entries.len());
        paint_tray_popup(&mut second, &style, &state, &popup);
        assert_ne!(first, second);
        assert_eq!(
            popup.hit(16.0, 44.0, state.entries.len()),
            Some(TrayHit::Item(8))
        );
        assert_eq!(&second[..4], &style.active.to_le_bytes());
    }

    #[test]
    fn dbusmenu_popup_paints_nested_pages_with_live_checkmark_state() {
        use status_notifier::{MenuNode, ToggleState, ToggleType};
        let style = recipe::load("classic").unwrap();
        let mut popup = tray::MenuPopup::default();
        let model = MenuNode::Menu {
            id: 0,
            label: "root".into(),
            enabled: true,
            visible: true,
            children: vec![MenuNode::Menu {
                id: 4,
                label: "Preferences".into(),
                enabled: true,
                visible: true,
                children: vec![MenuNode::Item {
                    id: 7,
                    label: "Enabled".into(),
                    enabled: true,
                    visible: true,
                    icon_name: String::new(),
                    icon_data: status_notifier::IconData(Vec::new()),
                    toggle_type: ToggleType::Checkmark,
                    toggle_state: ToggleState::On,
                }],
            }],
        };
        assert!(popup.open("org.test.menu", "Test application", &model));
        let mut root = vec![0; (tray::POPUP_WIDTH * tray::POPUP_HEIGHT * 4) as usize];
        let mut child = root.clone();
        paint_tray_menu(&mut root, &style, &popup);
        assert_eq!(popup.choice(0), TrayMenuChoice::Open(4));
        paint_tray_menu(&mut child, &style, &popup);
        assert_ne!(
            root, child,
            "submenu must render its own controls and back affordance"
        );
        assert_eq!(&child[..4], &style.active.to_le_bytes());
        assert_eq!(popup.hit(8.0, 14.0), Some(TrayMenuHit::Back));
    }

    #[test]
    fn ricepop_osd_renders_readback_volume_and_failure_distinctly() {
        let style = recipe::load("classic").unwrap();
        let mut filled = vec![0; (osd::WIDTH * osd::HEIGHT * 4) as usize];
        let mut error = filled.clone();
        paint_osd(
            &mut filled,
            &style,
            &osd::Notice {
                title: "Volume",
                value: "58%".into(),
                fill: Some(58),
                alert: false,
            },
        );
        paint_osd(
            &mut error,
            &style,
            &osd::Notice {
                title: "Volume",
                value: "Change failed".into(),
                fill: None,
                alert: false,
            },
        );
        assert_ne!(filled, error);
        let bar_pixel = |canvas: &[u8], x: u32| {
            let offset = ((54 * osd::WIDTH + x) * 4) as usize;
            u32::from_le_bytes(canvas[offset..offset + 4].try_into().unwrap())
        };
        assert_eq!(bar_pixel(&filled, 18), style.foreground);
        assert_eq!(bar_pixel(&filled, 220), style.active);
        assert_eq!(bar_pixel(&error, 18), style.background);
    }

    #[test]
    fn failure_notice_paints_the_error_accent_and_generic_text_in_both_rices() {
        let mut state = osd::State::default();
        for id in ["classic", "chrome"] {
            let style = recipe::load(id).unwrap();
            let mut plain = vec![0; (osd::WIDTH * osd::HEIGHT * 4) as usize];
            let mut alert = plain.clone();
            let accent = |canvas: &[u8]| {
                let offset = ((30 * osd::WIDTH + 1) * 4) as usize;
                u32::from_le_bytes(canvas[offset..offset + 4].try_into().unwrap())
            };
            state.show_failure(osd::Failure::NewFolder, Instant::now());
            let failure = state.current.clone().expect("failure notice");
            let mut passive = failure.clone();
            passive.alert = false;
            paint_osd(&mut plain, &style, &passive);
            paint_osd(&mut alert, &style, &failure);
            assert_eq!(accent(&plain), style.active, "{id}");
            assert_eq!(accent(&alert), OSD_ALERT_ACCENT, "{id}");
            assert_ne!(plain, alert, "{id}");
            // Even the longest English text stays inside the 248px surface:
            // the right-hand margin column carries only background.
            let edge = |canvas: &[u8]| {
                (0..osd::HEIGHT)
                    .map(|y| {
                        let offset = ((y * osd::WIDTH + osd::WIDTH - 8) * 4) as usize;
                        u32::from_le_bytes(canvas[offset..offset + 4].try_into().unwrap())
                    })
                    .all(|pixel| pixel == style.background)
            };
            assert!(edge(&alert), "{id}: notice text overflowed the surface");
        }
    }

    /// P0-1: the taskbar painted at 1, 1.25, 1.5 and 2 fills exactly its
    /// ceil(logical × scale) buffer, keeps the Start capsule at the scaled
    /// position, and the logical hit geometry is the same at every scale.
    #[test]
    fn luna_panel_paints_at_buffer_scale_with_unchanged_logical_hits() {
        let luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let (width, height) = (1280, luna.height);
        let hits_1x: Vec<_> = (0..width)
            .step_by(7)
            .map(|x| recipe::hit(f64::from(x), width, 2, 0, &luna))
            .collect();
        let mut reference_green = None;
        for scale in [120, 150, 180, 240] {
            let plan = surface_scale::plan((width, height), scale, true);
            let (pw, ph) = plan.buffer;
            assert_eq!(pw, (width * scale).div_ceil(120));
            assert_eq!(ph, (height * scale).div_ceil(120));
            let mut canvas = vec![0_u8; (pw * ph * 4) as usize];
            raster::with_paint_scale(plan.scale120, || {
                paint_panel(
                    &mut canvas,
                    width,
                    height,
                    &luna,
                    &[],
                    "12:00",
                    &PowerStatus::NotPresent,
                    &SystemStatus::default(),
                    &tray::State::default(),
                    0,
                    None,
                    None,
                    None,
                )
            });
            // Opaque everywhere: no seam, no unpainted last row/column.
            assert!(canvas.chunks_exact(4).all(|p| p[3] == 255), "{scale}");
            // Logical (3, 15) is inside the green Start capsule at every scale.
            let at = |x: u32, y: u32| {
                let i = (((y * scale / 120) * pw + x * scale / 120) * 4) as usize;
                [canvas[i + 2], canvas[i + 1], canvas[i]]
            };
            let green = at(3, 15);
            assert!(
                green[1] > green[0] && green[1] > green[2],
                "{scale}: {green:?}"
            );
            reference_green.get_or_insert(green);
            // Hit testing never sees the buffer: logical coordinates only.
            let hits: Vec<_> = (0..width)
                .step_by(7)
                .map(|x| recipe::hit(f64::from(x), width, 2, 0, &luna))
                .collect();
            assert_eq!(hits, hits_1x);
        }
        assert!(reference_green.is_some());
    }

    fn pixel(canvas: &[u8], width: u32, x: u32, y: u32) -> u32 {
        let at = ((y * width + x) * 4) as usize;
        u32::from_le_bytes(canvas[at..at + 4].try_into().unwrap())
    }

    /// P0-1: the rubber band is painted into a `ceil(logical x scale)` buffer
    /// at the same logical place, its border stays one logical pixel wide and
    /// nothing is painted outside the physical band; 1x is byte-identical to
    /// the unscaled painter.
    #[test]
    fn rubber_band_is_painted_at_the_surface_scale() {
        let band = desktop_pointer::Rect {
            x: 10.0,
            y: 20.0,
            w: 50.0,
            h: 30.0,
        };
        let logical = (200, 100);
        let (edge, fill) = (0xff31_6ac5, 0x5511_2341);
        for scale in [120_u32, 150, 180, 240] {
            let plan = surface_scale::plan(logical, scale, true);
            let (bw, bh) = plan.buffer;
            assert_eq!(plan.buffer, canvas_buffer_size(plan, true, true));
            let mut canvas = vec![0_u8; (bw * bh * 4) as usize];
            paint_rubber_band_scaled(&mut canvas, logical, scale, &band);
            let s = |v: u32| raster::scale_len(v, scale);
            let (x0, y0, x1, y1) = (s(10), s(20), s(60), s(50));
            // Corners and edges sit on the scaled logical rectangle.
            assert_eq!(pixel(&canvas, bw, x0, y0), edge, "{scale} top-left");
            assert_eq!(
                pixel(&canvas, bw, x1 - 1, y1 - 1),
                edge,
                "{scale} bottom-right"
            );
            assert_eq!(
                pixel(&canvas, bw, (x0 + x1) / 2, y0),
                edge,
                "{scale} top edge"
            );
            assert_eq!(
                pixel(&canvas, bw, x0, (y0 + y1) / 2),
                edge,
                "{scale} left edge"
            );
            assert_eq!(
                pixel(&canvas, bw, (x0 + x1) / 2, (y0 + y1) / 2),
                fill,
                "{scale} fill"
            );
            // The one logical pixel border is s(21) - s(20) physical rows thick.
            let border = s(21) - s(20);
            assert!(border >= 1, "{scale}");
            assert_eq!(
                pixel(&canvas, bw, (x0 + x1) / 2, y0 + border),
                fill,
                "{scale}"
            );
            // Nothing outside the band.
            let painted = (0..bh)
                .flat_map(|y| (0..bw).map(move |x| (x, y)))
                .filter(|&(x, y)| pixel(&canvas, bw, x, y) != 0)
                .filter(|&(x, y)| x < x0 || x >= x1 || y < y0 || y >= y1)
                .count();
            assert_eq!(painted, 0, "{scale}");
        }
        // 1x: the same bytes as the unscaled painter.
        let mut direct = vec![0_u8; 200 * 100 * 4];
        paint_rubber_band(&mut direct, 200, 100, &band);
        let mut scaled = vec![0_u8; 200 * 100 * 4];
        paint_rubber_band_scaled(&mut scaled, logical, 120, &band);
        assert_eq!(direct, scaled);
    }

    /// P0-1: the idle canvas stays a 1x1 buffer only when a viewport can
    /// stretch it; a band or a surface without viewport gets the scaled buffer.
    #[test]
    fn canvas_buffer_is_tiny_only_when_idle_and_stretchable() {
        let plan = surface_scale::plan((1280, 720), 240, true);
        assert_eq!(plan.buffer, (2560, 1440));
        assert_eq!(canvas_buffer_size(plan, false, true), (1, 1));
        assert_eq!(canvas_buffer_size(plan, false, false), (2560, 1440));
        assert_eq!(canvas_buffer_size(plan, true, true), (2560, 1440));
        assert_eq!(canvas_buffer_size(plan, true, false), (2560, 1440));
        let integer = surface_scale::plan((1280, 720), 150, false);
        assert_eq!(canvas_buffer_size(integer, true, false), (2560, 1440));
    }

    /// P0-1: the keyboard-focus marker fills its ceil(8 x scale) buffer with
    /// a marker covering exactly the scaled logical 6x6 square at (1, 1).
    #[test]
    fn keyboard_focus_marker_is_painted_at_the_surface_scale() {
        let color = 0xfff7_de73;
        for scale in [120_u32, 150, 180, 240] {
            let plan = surface_scale::plan((FOCUS_MARKER, FOCUS_MARKER), scale, true);
            let (bw, bh) = plan.buffer;
            assert_eq!(bw, (8 * scale).div_ceil(120));
            let mut canvas = vec![0xff_u8; (bw * bh * 4) as usize];
            paint_keyboard_focus_marker(&mut canvas, scale);
            let s = |v: u32| raster::scale_len(v, scale);
            let (lo, hi) = (s(1), s(7));
            let mut marker = 0;
            for y in 0..bh {
                for x in 0..bw {
                    let inside = (lo..hi).contains(&x) && (lo..hi).contains(&y);
                    let value = pixel(&canvas, bw, x, y);
                    assert_eq!(value, if inside { color } else { 0 }, "{scale} ({x},{y})");
                    marker += u32::from(inside);
                }
            }
            assert_eq!(marker, (hi - lo) * (hi - lo), "{scale}");
        }
        // 1x is the original 8x8 buffer with the 6x6 marker.
        let mut one = vec![0_u8; 8 * 8 * 4];
        paint_keyboard_focus_marker(&mut one, 120);
        assert_eq!(
            one.chunks_exact(4)
                .filter(|p| u32::from_le_bytes([p[0], p[1], p[2], p[3]]) == color)
                .count(),
            36
        );
    }

    /// P0-1: popups (task menu) are painted at 2x with real detail: the
    /// buffer holds twice the distinct edges of the 1x one, not a copy of it.
    #[test]
    fn task_menu_at_two_x_is_not_an_upscaled_one_x_buffer() {
        let luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let mut luna = luna;
        luna.native_art = Some(
            style_art::load(luna.artwork.as_ref().unwrap(), luna.font_scale)
                .expect("embedded Luna artwork"),
        );
        let state = task_menu::WindowState::default();
        let (w, h) = (task_menu::WIDTH, task_menu::HEIGHT);
        let mut one = vec![0_u8; (w * h * 4) as usize];
        paint_task_menu(&mut one, &luna, state, 0, None);
        let mut two = vec![0_u8; (w * h * 16) as usize];
        raster::with_paint_scale(240, || paint_task_menu(&mut two, &luna, state, 0, None));
        // Nearest-neighbour upscale of the 1x frame for comparison.
        let mut upscaled = vec![0_u8; two.len()];
        for y in 0..h * 2 {
            for x in 0..w * 2 {
                let src = (((y / 2) * w + x / 2) * 4) as usize;
                let dst = ((y * w * 2 + x) * 4) as usize;
                upscaled[dst..dst + 4].copy_from_slice(&one[src..src + 4]);
            }
        }
        let differing = two
            .chunks_exact(4)
            .zip(upscaled.chunks_exact(4))
            .filter(|(a, b)| a != b)
            .count();
        assert!(
            differing > 200,
            "2x text is re-rasterized ({differing} pixels differ)"
        );
        // Same background at the same logical place.
        assert_eq!(&two[..4], &upscaled[..4]);
    }

    #[test]
    fn luna_keyboard_indicator_is_injected_hit_testable_and_painted() {
        let mut luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let width = 1366;
        assert!(!recipe::layout(&luna, width, 2)
            .iter()
            .any(|p| p.widget == Widget::Keyboard));
        luna_taskbar::insert_keyboard_indicator(&mut luna);
        luna_taskbar::insert_keyboard_indicator(&mut luna); // idempotent
        let placed = recipe::layout(&luna, width, 2);
        assert_eq!(
            placed
                .iter()
                .filter(|p| p.widget == Widget::Keyboard)
                .count(),
            1
        );
        let item = placed
            .iter()
            .find(|p| p.widget == Widget::Keyboard)
            .copied()
            .unwrap();
        let clock = placed.iter().find(|p| p.widget == Widget::Clock).unwrap();
        assert!(
            item.x + item.width <= clock.x,
            "indicator sits left of the clock"
        );
        assert_eq!(
            recipe::hit(f64::from(item.x + 4), width, 2, 0, &luna),
            Some(Hit::Status(Widget::Keyboard))
        );
        // A Quick Launch toggle (restoring from the injected full layout) keeps it.
        let full = (luna.sections.clone(), luna.compact.clone());
        luna_taskbar::set_quick_launch(&mut luna, &full, false);
        assert!(recipe::layout(&luna, width, 2)
            .iter()
            .any(|p| p.widget == Widget::Keyboard));
        // The label changes real pixels; no label paints nothing.
        let paint = |style: &PanelStyle| {
            let mut canvas = vec![0; (width * style.height * 4) as usize];
            paint_panel(
                &mut canvas,
                width,
                style.height,
                style,
                &[],
                "12:00",
                &PowerStatus::NotPresent,
                &SystemStatus::default(),
                &tray::State::default(),
                0,
                None,
                None,
                None,
            );
            canvas
        };
        let none = paint(&luna);
        luna.keyboard_label = Some("DE".into());
        let de = paint(&luna);
        luna.keyboard_label = Some("US".into());
        let us = paint(&luna);
        assert_ne!(none, de);
        assert_ne!(de, us);
        // Other rices never get the indicator.
        assert!(!recipe::layout(
            &recipe::parse(
                include_str!("../../../examples/wayland/xp-luna.json"),
                Some("xp-luna")
            )
            .unwrap(),
            width,
            2
        )
        .iter()
        .any(|p| p.widget == Widget::Keyboard));
    }

    #[test]
    fn luna_quick_launch_uses_exact_real_input_slots_and_collapsed_handle_is_inert() {
        let luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let width = 1366;
        let placed = recipe::layout(&luna, width, 2);
        let commands: Vec<_> = placed
            .iter()
            .filter_map(|item| match item.widget {
                Widget::Action(index) => luna
                    .actions
                    .get(index as usize)
                    .map(|action| (action.id.as_str(), item.x, item.width, index)),
                _ => None,
            })
            .collect();
        assert_eq!(commands.len(), 3);
        assert_eq!(
            commands.iter().map(|slot| slot.0).collect::<Vec<_>>(),
            vec!["applications", "terminal", "show-desktop"]
        );
        for (_, x, span, index) in &commands {
            assert_eq!(*span, 32);
            assert_eq!(
                recipe::hit(f64::from(*x + 16), width, 2, 0, &luna),
                Some(Hit::Action(*index))
            );
        }
        let mut expanded = vec![0; (width * luna.height * 4) as usize];
        paint_panel(
            &mut expanded,
            width,
            luna.height,
            &luna,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        let mut collapsed = vec![0; (width * luna_taskbar::HANDLE_HEIGHT * 4) as usize];
        paint_panel(
            &mut collapsed,
            width,
            luna_taskbar::HANDLE_HEIGHT,
            &luna,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        assert!(collapsed.chunks_exact(4).all(|pixel| pixel[3] == 255));
        assert_ne!(&collapsed[..4], &expanded[..4]);
        let classic = recipe::load("classic").unwrap();
        assert!(!classic
            .actions
            .iter()
            .any(|action| action.id == "show-desktop"));
    }

    #[test]
    fn luna_taskbar_pointer_states_are_real_but_legacy_rices_are_unchanged() {
        let luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let classic_luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna.json"),
            Some("xp-luna"),
        )
        .unwrap();
        let groups = [TaskGroup {
            members: vec![0],
            representative: 0,
            label: "File Manager".into(),
            app_id: "thunar".into(),
            active: true,
            minimized: false,
        }];
        let render = |style: &PanelStyle, visual: PanelPointerVisual| {
            let width = 1366;
            let mut frame = vec![0; (width * style.height * 4) as usize];
            paint_panel_pointer(
                &mut frame,
                width,
                style.height,
                style,
                &groups,
                "12:00",
                &PowerStatus::NotPresent,
                &SystemStatus::default(),
                &tray::State::default(),
                0,
                None,
                None,
                None,
                true,
                visual,
            );
            frame
        };
        let idle = render(&luna, PanelPointerVisual::default());
        let launcher_hover = PanelPointerVisual {
            hovered: Some(Hit::Launcher),
            pressed: None,
        };
        let launcher_press = PanelPointerVisual {
            hovered: Some(Hit::Launcher),
            pressed: Some(Hit::Launcher),
        };
        let task_hover = PanelPointerVisual {
            hovered: Some(Hit::Task(0)),
            pressed: None,
        };
        let task_press = PanelPointerVisual {
            hovered: Some(Hit::Task(0)),
            pressed: Some(Hit::Task(0)),
        };
        assert_eq!(
            launcher_hover.button(Hit::Launcher),
            panel_chrome::ButtonVisual::Hovered
        );
        assert_eq!(
            launcher_press.button(Hit::Launcher),
            panel_chrome::ButtonVisual::Pressed
        );
        assert_eq!(
            launcher_press.button(Hit::Task(0)),
            panel_chrome::ButtonVisual::Normal
        );
        assert_eq!(
            PanelPointerVisual {
                pressed: Some(Hit::Launcher),
                hovered: None
            }
            .button(Hit::Launcher),
            panel_chrome::ButtonVisual::Normal
        );
        assert_eq!(luna_hover_target(Some(Hit::Task(0))), Some(Hit::Task(0)));
        assert_eq!(
            luna_hover_target(Some(Hit::Action(0))),
            Some(Hit::Action(0))
        );
        assert_eq!(luna_hover_target(Some(Hit::Clock)), None);
        assert_eq!(luna_hover_target(Some(Hit::Tray(0))), None);
        let hovered_launcher_frame = render(&luna, launcher_hover);
        let pressed_launcher_frame = render(&luna, launcher_press);
        let hovered_task_frame = render(&luna, task_hover);
        let pressed_task_frame = render(&luna, task_press);
        let action_hover = PanelPointerVisual {
            hovered: Some(Hit::Action(0)),
            pressed: None,
        };
        let action_press = PanelPointerVisual {
            hovered: Some(Hit::Action(0)),
            pressed: Some(Hit::Action(0)),
        };
        let hovered_action_frame = render(&luna, action_hover);
        let pressed_action_frame = render(&luna, action_press);
        assert_ne!(idle, hovered_action_frame);
        assert_ne!(idle, pressed_action_frame);
        assert_ne!(hovered_action_frame, pressed_action_frame);
        assert_ne!(idle, hovered_launcher_frame);
        assert_ne!(idle, pressed_launcher_frame);
        assert_ne!(hovered_launcher_frame, pressed_launcher_frame);
        assert_ne!(idle, hovered_task_frame);
        assert_ne!(idle, pressed_task_frame);
        assert_ne!(hovered_task_frame, pressed_task_frame);

        // No hover/press treatment is permitted to alter existing v12 Luna,
        // undecorated classic, or unrelated Creator recipes.
        let baseline = render(&classic_luna, PanelPointerVisual::default());
        assert_eq!(baseline, render(&classic_luna, launcher_press));
        assert_eq!(baseline, render(&classic_luna, task_press));
        assert_eq!(baseline, render(&classic_luna, action_press));
        let classic = recipe::load("classic").unwrap();
        assert_eq!(
            render(&classic, PanelPointerVisual::default()),
            render(&classic, task_press)
        );
    }

    #[test]
    fn luna_tray_popups_keep_the_ivory_background_and_cobalt_chrome() {
        let luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let (width, height) = (tray::POPUP_WIDTH, tray::POPUP_HEIGHT);
        let at = |frame: &[u8], x: u32, y: u32| {
            let i = ((y * width + x) * 4) as usize;
            u32::from_le_bytes(frame[i..i + 4].try_into().unwrap())
        };
        let mut icon_popup = tray::Popup::default();
        icon_popup.open(0);
        let mut icon_frame = vec![0; (width * height * 4) as usize];
        paint_tray_popup(&mut icon_frame, &luna, &tray::State::default(), &icon_popup);
        assert_eq!(at(&icon_frame, 0, 60), 0xff0b_387e);
        assert_eq!(at(&icon_frame, 5, 60), 0xfff8_f6ee);
        assert_eq!(at(&icon_frame, 5, 4), 0xff1a_56b0);
        let (title, rows) = luna_status_rows(
            Widget::Network,
            &SystemStatus::default(),
            &PowerStatus::NotPresent,
            None,
            |_| ControlFeedback::Ready,
        )
        .unwrap();
        let mut status_popup = tray::MenuPopup::default();
        assert!(status_popup.open_local(title, rows));
        let mut status_frame = vec![0; icon_frame.len()];
        paint_tray_menu(&mut status_frame, &luna, &status_popup);
        assert_eq!(at(&status_frame, 0, 60), 0xff0b_387e);
        assert_eq!(at(&status_frame, 5, 60), 0xfff8_f6ee);
        assert_eq!(at(&status_frame, 5, 4), 0xff1a_56b0);
    }

    #[test]
    fn luna_native_status_menus_have_real_capability_gates() {
        let unavailable = SystemStatus::default();
        let (_, network) = luna_status_rows(
            Widget::Network,
            &unavailable,
            &PowerStatus::NotPresent,
            None,
            |_| ControlFeedback::Ready,
        )
        .unwrap();
        // No adapter: no Wi-Fi rows at all, the switch is disabled and the
        // Network Connections page stays reachable.
        assert_eq!(network.len(), 2);
        assert!(!network[0].enabled);
        assert!(network[1].enabled);
        let (_, audio) = luna_status_rows(
            Widget::Audio,
            &unavailable,
            &PowerStatus::NotPresent,
            None,
            |_| ControlFeedback::Ready,
        )
        .unwrap();
        // Slider and Mute are disabled without audio; the Sound page link is
        // not (it opens settings, which explains the problem).
        assert!(audio[..2].iter().all(|row| !row.enabled));
        assert!(audio[2].enabled);
        let active = SystemStatus {
            network: system_status::Network::Global,
            audio: Audio::Volume(65),
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Unavailable,
            muted_level: None,
        };
        let (_, network) = luna_status_rows(
            Widget::Network,
            &active,
            &PowerStatus::NotPresent,
            None,
            |_| ControlFeedback::Ready,
        )
        .unwrap();
        assert!(network[0].enabled);
        let (_, volume) = luna_status_rows(
            Widget::Audio,
            &active,
            &PowerStatus::NotPresent,
            None,
            |_| ControlFeedback::Ready,
        )
        .unwrap();
        // The brightness row is disabled without a backlight device (honest).
        assert!(volume.iter().all(|row| row.enabled));
        assert_eq!(volume[0].label, "Volume 65%");
        assert_eq!(volume[2].id, 102);
        assert!(luna_status_rows(
            Widget::Tray,
            &active,
            &PowerStatus::NotPresent,
            None,
            |_| { ControlFeedback::Ready }
        )
        .is_none());
        // The battery popup exists only when a system battery does.
        assert!(luna_status_rows(
            Widget::Battery,
            &active,
            &PowerStatus::NotPresent,
            None,
            |_| { ControlFeedback::Ready }
        )
        .is_none());
        let battery = PowerStatus::Battery {
            percent: 50,
            charging: false,
        };
        let (title, power_rows) =
            luna_status_rows(Widget::Battery, &active, &battery, None, |_| {
                ControlFeedback::Ready
            })
            .unwrap();
        assert_eq!(title, "Power Meter");
        assert!(power_rows
            .iter()
            .any(|row| row.id == luna_popups::ID_BRIGHT && !row.enabled));
        assert_eq!(power_rows.last().map(|row| row.id), Some(106));
    }

    #[test]
    fn luna_status_menu_shows_shared_failed_pending_and_unavailable_feedback() {
        let status = SystemStatus {
            network: system_status::Network::Global,
            audio: Audio::Muted,
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Unavailable,
            muted_level: Some(40),
        };
        let rows = |widget, pending, result| {
            luna_status_rows(widget, &status, &PowerStatus::NotPresent, None, |action| {
                ControlFeedback::snapshot(action, &status, pending, result, true)
            })
            .unwrap()
            .1
        };
        // Ready: plain labels, as before.
        let ready = rows(Widget::Network, None, None);
        assert_eq!(ready[0].label, "Turn Wi-Fi off");
        assert!(ready[0].enabled);
        // A failed Wi-Fi write is named by the same word the v7 button and
        // AT-SPI use, and stays retryable (failure never disables a control).
        let wifi = ControlAction::WifiToggle;
        let failed = rows(Widget::Network, None, Some((wifi, false)));
        assert_eq!(failed[0].label, "Turn Wi-Fi off (failed)");
        assert!(failed[0].enabled);
        assert_eq!(failed[1].label, ready[1].label);
        // Pending: the row is named and not actionable; another control in
        // flight makes it busy.
        let applying = rows(Widget::Network, Some(wifi), None);
        assert_eq!(applying[0].label, "Turn Wi-Fi off (applying)");
        assert!(!applying[0].enabled);
        let busy = rows(Widget::Network, Some(ControlAction::AudioUp), None);
        assert_eq!(busy[0].label, "Turn Wi-Fi off (busy)");
        assert!(!busy[0].enabled);
        // The failure clears on the next successful action (of any control)
        // and when the pending state is replaced.
        for cleared in [
            rows(Widget::Network, None, Some((wifi, true))),
            rows(Widget::Network, None, Some((ControlAction::AudioUp, true))),
            rows(Widget::Network, None, None),
        ] {
            assert_eq!(cleared[0].label, "Turn Wi-Fi off");
        }
        // Only the failed control carries the failure; the others stay ready.
        let audio = rows(Widget::Audio, None, Some((ControlAction::AudioMute, false)));
        assert_eq!(audio[1].label, "Mute (failed)");
        assert!(audio[1].enabled, "a failed write stays retryable");
        assert_eq!(audio[0].label, "Volume 40%");
        // Unavailable hardware is named and not actionable.
        let missing = SystemStatus::default();
        let rows_missing = luna_status_rows(
            Widget::Network,
            &missing,
            &PowerStatus::NotPresent,
            None,
            |action| ControlFeedback::snapshot(action, &missing, None, None, true),
        )
        .unwrap()
        .1;
        assert_eq!(rows_missing[0].label, "Turn Wi-Fi on (unavailable)");
        assert!(!rows_missing[0].enabled);
        // Rows of an open native menu can be refreshed in place, but a
        // provider-owned or closed menu is never replaced.
        let mut popup = tray::MenuPopup::default();
        assert!(popup.open_local("Network Connections", ready));
        assert!(popup.replace_local_rows(failed));
        assert_eq!(popup.rows()[0].label, "Turn Wi-Fi off (failed)");
        let mut closed = tray::MenuPopup::default();
        assert!(!closed.replace_local_rows(rows(Widget::Network, None, None)));
    }

    #[test]
    fn bluetooth_status_panel_pixels_follow_adapter_power_without_fake_clicks() {
        let data: serde_json::Value = serde_json::from_str(include_str!(
            "../../../examples/wayland/quick-controls.json"
        ))
        .unwrap();
        // A read-only indicator must not become a hit target even when a
        // separate Bluetooth radio control exists in the menu.
        let style = recipe::parse(&data.to_string(), Some("quick-controls")).unwrap();
        let width = 1366;
        let height = style.height;
        let paint = |status: &SystemStatus| {
            let mut pixels = vec![0; (width * height * 4) as usize];
            paint_panel(
                &mut pixels,
                width,
                height,
                &style,
                &[],
                "12:00",
                &PowerStatus::NotPresent,
                status,
                &tray::State::default(),
                0,
                None,
                None,
                None,
            );
            pixels
        };
        let missing = SystemStatus::default();
        let mut powered = missing.clone();
        powered.bluetooth = system_status::BluetoothRadio::Enabled;
        let left = paint(&missing);
        let right = paint(&powered);
        let indicator = recipe::layout(&style, width, 0)
            .into_iter()
            .find(|p| p.widget == Widget::Bluetooth)
            .unwrap();
        assert!(
            (indicator.x..indicator.x + indicator.width).any(|x| (0..height).any(|y| {
                let offset = ((y * width + x) * 4) as usize;
                left[offset..offset + 4] != right[offset..offset + 4]
            }))
        );
        assert!(recipe::hit(
            f64::from(indicator.x + indicator.width / 2),
            width,
            0,
            0,
            &style
        )
        .is_none());
    }

    #[test]
    fn network_and_audio_status_pixels_follow_real_backend_results() {
        let style = recipe::load("classic").unwrap();
        let width = 1024;
        let height = style.height;
        let mut unavailable = vec![0; (width * height * 4) as usize];
        let mut connected = unavailable.clone();
        paint_panel(
            &mut unavailable,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        let current = SystemStatus {
            network: system_status::Network::Global,
            audio: system_status::Audio::Volume(58),
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Unavailable,
            muted_level: None,
        };
        paint_panel(
            &mut connected,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &current,
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        for widget in [Widget::Network, Widget::Audio] {
            let region = recipe::layout(&style, width, 0)
                .into_iter()
                .find(|item| item.widget == widget)
                .unwrap();
            assert!((region.x..region.x + region.width).any(|x| {
                (0..height).any(|y| {
                    let offset = ((y * width + x) * 4) as usize;
                    unavailable[offset..offset + 4] != connected[offset..offset + 4]
                })
            }));
        }
    }

    #[test]
    fn disconnected_hardware_worker_revokes_controls_but_full_queue_does_not() {
        let (sender, receiver) = mpsc::sync_channel::<ControlAction>(0);
        let mut available = Some(sender);
        // Zero-capacity backpressure is not equivalent to a dead worker.
        assert!(!try_queue_control(
            &mut available,
            ControlAction::WifiToggle
        ));
        assert!(available.is_some(), "busy receiver must remain available");

        drop(receiver);
        assert!(!try_queue_control(
            &mut available,
            ControlAction::WifiToggle
        ));
        assert!(
            available.is_none(),
            "disconnected receiver must be forgotten"
        );
        assert!(!try_queue_control(
            &mut available,
            ControlAction::WifiToggle
        ));

        let status = SystemStatus {
            network: system_status::Network::Global,
            audio: Audio::Volume(55),
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Enabled,
            muted_level: None,
        };
        assert_eq!(
            ControlFeedback::snapshot(
                ControlAction::WifiToggle,
                &status,
                None,
                None,
                available.is_some()
            ),
            ControlFeedback::Unavailable
        );
    }

    #[test]
    fn native_menu_pixels_follow_shared_control_worker_and_failure_state() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/quick-controls.json"),
            Some("quick-controls"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        state.group_by(menu, 3);
        assert_eq!(state.actions(menu), vec!["bluetooth-toggle"]);

        let status = SystemStatus {
            network: system_status::Network::Global,
            audio: Audio::Volume(50),
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Enabled,
            muted_level: None,
        };
        let visual = |worker_ready, pending, result| MenuControlVisual {
            status: &status,
            pending,
            result,
            worker_ready,
        };
        let label = "Toggle Bluetooth radio";
        assert_eq!(
            menu_control_presentation("bluetooth-toggle", label, Some(visual(true, None, None))),
            ("Toggle Bluetooth radio (On)".into(), false)
        );
        assert_eq!(
            menu_control_presentation("bluetooth-toggle", label, Some(visual(false, None, None))),
            ("N/A: Toggle Bluetooth radio".into(), true)
        );
        assert_eq!(
            menu_control_presentation(
                "bluetooth-toggle",
                label,
                Some(visual(false, Some(ControlAction::BluetoothToggle), None))
            ),
            ("N/A: Toggle Bluetooth radio".into(), true)
        );
        assert_eq!(
            menu_control_presentation(
                "bluetooth-toggle",
                label,
                Some(visual(true, Some(ControlAction::BluetoothToggle), None))
            ),
            ("Wait: Toggle Bluetooth radio".into(), true)
        );
        assert_eq!(
            menu_control_presentation(
                "bluetooth-toggle",
                label,
                Some(visual(true, Some(ControlAction::AudioUp), None))
            ),
            ("Busy: Toggle Bluetooth radio".into(), true)
        );
        assert_eq!(
            menu_control_presentation(
                "bluetooth-toggle",
                label,
                Some(visual(
                    true,
                    None,
                    Some((ControlAction::BluetoothToggle, false))
                ))
            ),
            ("Retry: Toggle Bluetooth radio".into(), false)
        );
        assert_eq!(
            menu_control_presentation("terminal", "Terminal", Some(visual(false, None, None))),
            ("Terminal".into(), false)
        );

        let full = |ready| {
            let mut frame = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
            paint_menu_state(
                &mut frame,
                menu,
                &style,
                &state,
                Some(visual(ready, None, None)),
            );
            frame
        };
        assert_ne!(
            full(true),
            full(false),
            "full menu needs real control feedback"
        );
        let compact = |ready| {
            let size = (280_u32, 200_u32);
            let mut frame = vec![0; (size.0 * size.1 * 4) as usize];
            paint_compact_menu_state(
                &mut frame,
                menu,
                &style,
                &state,
                size,
                Some(visual(ready, None, None)),
            );
            frame
        };
        assert_ne!(
            compact(true),
            compact(false),
            "compact menu needs the same availability feedback"
        );
    }

    #[test]
    fn declarative_controls_render_unavailable_live_pending_and_failed_states() {
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-controls-v7.json"),
            Some("mockup-controls"),
        )
        .unwrap();
        let width = 1280;
        let size = (width * style.height * 4) as usize;
        let render = |status: &SystemStatus, pending, result| {
            let mut frame = vec![0; size];
            paint_panel(
                &mut frame,
                width,
                style.height,
                &style,
                &[],
                "12:00",
                &PowerStatus::NotPresent,
                status,
                &tray::State::default(),
                0,
                None,
                pending,
                result,
            );
            frame
        };
        let unavailable = render(&SystemStatus::default(), None, None);
        let working = SystemStatus {
            network: system_status::Network::Offline,
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Unavailable,
            muted_level: None,
            audio: Audio::Volume(42),
        };
        let available = render(&working, None, None);
        assert_ne!(available, unavailable);
        assert_ne!(
            available,
            render(&working, Some(ControlAction::WifiToggle), None)
        );
        assert_ne!(
            available,
            render(&working, Some(ControlAction::AudioMute), None)
        );
        assert_ne!(
            available,
            render(&working, None, Some((ControlAction::WifiToggle, false)))
        );
        let muted = SystemStatus {
            audio: Audio::Muted,
            ..working
        };
        assert_ne!(available, render(&muted, None, None));
    }

    #[test]
    fn panel_paint_disables_controls_when_the_worker_is_missing() {
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-controls-v7.json"),
            Some("mockup-controls"),
        )
        .unwrap();
        let width = 1280;
        let status = SystemStatus {
            network: system_status::Network::Global,
            audio: Audio::Volume(45),
            wifi: system_status::WifiRadio::Enabled,
            bluetooth: system_status::BluetoothRadio::Unavailable,
            muted_level: None,
        };
        let render = |worker_ready| {
            let mut pixels = vec![0; (width * style.height * 4) as usize];
            paint_panel_pointer(
                &mut pixels,
                width,
                style.height,
                &style,
                &[],
                "12:00",
                &PowerStatus::NotPresent,
                &status,
                &tray::State::default(),
                0,
                None,
                None,
                None,
                worker_ready,
                PanelPointerVisual::default(),
            );
            pixels
        };
        let live = render(true);
        let missing_worker = render(false);
        let control = recipe::layout(&style, width, 0)
            .into_iter()
            .find(|item| matches!(item.widget, Widget::Action(_)))
            .expect("fixture must contain an actionable control");
        assert!(
            (control.x..control.x + control.width).any(|x| {
                (0..style.height).any(|y| {
                    let offset = ((y * width + x) * 4) as usize;
                    live[offset..offset + 4] != missing_worker[offset..offset + 4]
                })
            }),
            "an unavailable worker must change real control pixels"
        );
        assert_eq!(
            ControlFeedback::snapshot(ControlAction::WifiToggle, &status, None, None, false),
            ControlFeedback::Unavailable
        );
    }

    #[test]
    fn desktop_action_widgets_have_visible_focus_hover_disabled_and_existing_status_parity() {
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-desktop-actions-v9.json"),
            Some("desktop-actions"),
        )
        .unwrap();
        let widgets = &style.composition.as_ref().unwrap().widgets;
        assert_eq!(
            widgets[0].kind,
            recipe::DesktopWidgetKind::Action("settings".into())
        );
        assert_eq!(
            widgets[1].kind,
            recipe::DesktopWidgetKind::Action("wifi-toggle".into())
        );
        assert_eq!(widgets[2].kind, recipe::DesktopWidgetKind::Network);
        let len = (recipe::DESKTOP_WIDGET_WIDTH * recipe::DESKTOP_WIDGET_HEIGHT * 4) as usize;
        let render = |interactive, focused, hovered, disabled| {
            let mut canvas = vec![0_u8; len];
            paint_desktop_widget(
                &mut canvas,
                "Wi-Fi radio",
                &["Press Enter".into()],
                &style,
                interactive,
                focused,
                hovered,
                disabled,
            );
            canvas
        };
        let status = render(false, false, false, false);
        let ready = render(true, false, false, false);
        let focused = render(true, true, false, false);
        assert_ne!(status, ready);
        assert_ne!(ready, focused);
        assert_ne!(ready, render(true, false, true, false));
        assert_ne!(ready, render(true, false, false, true));
        assert_eq!(&focused[..4], &style.focus.to_le_bytes());
        assert_eq!(
            &render(true, false, false, true)[..4],
            &style.disabled.to_le_bytes()
        );
    }

    #[test]
    fn native_power_indicator_draws_real_state_in_allocated_panel_region() {
        let style = recipe::load("classic").unwrap();
        let width = 800;
        let height = style.height;
        let len = (width * height * 4) as usize;
        let mut without = vec![0; len];
        let mut charging = vec![0; len];
        paint_panel(
            &mut without,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        paint_panel(
            &mut charging,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::Battery {
                percent: 73,
                charging: true,
            },
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        let region = recipe::layout(&style, width, 0)
            .into_iter()
            .find(|item| item.widget == Widget::Battery)
            .unwrap();
        assert_eq!(region.width, 64);
        assert!(charging.chunks_exact(4).enumerate().any(|(index, pixel)| {
            let x = index as u32 % width;
            x >= region.x && x < region.x + region.width && pixel == style.foreground.to_le_bytes()
        }));
        assert_ne!(without, charging);
    }

    #[test]
    fn shared_panel_painter_renders_on_independent_output_buffers() {
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-desktop-v5.json"),
            Some("mockup-desktop"),
        )
        .unwrap();
        let width = 800;
        let height = style.height;
        let mut first = vec![0_u8; (width * height * 4) as usize];
        let mut second = vec![0_u8; (width * height * 4) as usize];
        paint_panel(
            &mut first,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        paint_panel(
            &mut second,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        assert_eq!(first, second);
        assert_eq!(
            &first[(width * (height / 2) + 400) as usize * 4..][..4],
            &style.background.to_le_bytes()
        );
        assert!(first
            .chunks_exact(4)
            .any(|pixel| pixel == style.active.to_le_bytes()));
    }

    #[test]
    fn luna_columns_render_separate_visible_panes_with_real_selection() {
        // The schema-v12 Luna layout stays supported for owner-private recipes.
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/recipe-v12/xp-luna-columns-v12.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = native_menu::MenuState::default();
        state.open();
        let width = native_menu::WIDTH;
        let height = native_menu::HEIGHT;
        let mut canvas = vec![0; (width * height * 4) as usize];
        paint_menu(&mut canvas, menu, &style, &state);
        let pixel = |buffer: &[u8], x: u32, y: u32| {
            let offset = ((y * width + x) * 4) as usize;
            u32::from_le_bytes(buffer[offset..offset + 4].try_into().unwrap())
        };
        let palette = menu.palette.unwrap();
        assert_ne!(pixel(&canvas, 120, 70), pixel(&canvas, 260, 70));
        assert_ne!(pixel(&canvas, 260, 70), palette.background);
        assert_ne!(pixel(&canvas, 260, 70), pixel(&canvas, 260, 240));
        assert_ne!(
            pixel(&canvas, native_menu::COLUMNS_SPLIT, 70),
            palette.header
        );
        assert_ne!(pixel(&canvas, 260, height - 10), palette.header);
        assert_eq!(pixel(&canvas, 12, 205), palette.header); // current Terminal row after four-app spacing

        state.select_group(menu, 1);
        paint_menu(&mut canvas, menu, &style, &state);
        assert_eq!(pixel(&canvas, 176, 80), palette.header); // current right action
        assert_ne!(pixel(&canvas, 12, 205), palette.header);
    }

    #[test]
    fn v13_start_bridge_paints_separators_and_disabled_pending_actions() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = native_menu::MenuState::default();
        state.open();
        let width = native_menu::WIDTH;
        let height = native_menu::HEIGHT;
        let mut canvas = vec![0; (width * height * 4) as usize];
        paint_menu(&mut canvas, menu, &style, &state);
        let pixel = |x: u32, y: u32| {
            let offset = ((y * width + x) * 4) as usize;
            u32::from_le_bytes(canvas[offset..offset + 4].try_into().unwrap())
        };
        let sections = state.composed_sections(menu).unwrap();
        let right: Vec<_> = sections
            .iter()
            .filter(|section| section.x >= native_menu::COLUMNS_SPLIT)
            .collect();
        for section in &right[1..] {
            assert_eq!(
                pixel(native_menu::COLUMNS_SPLIT + 20, section.top),
                0xffa7_c5e8
            );
        }
        // Etched rule above the real All Programs tile.
        assert_eq!(
            pixel(20, native_menu::START_ALL_PROGRAMS_Y - 4),
            0xffbd_bab0
        );
        let tile = |action: &str| {
            sections
                .iter()
                .flat_map(|section| section.items.iter())
                .find(|tile| tile.action == action)
                .map(|tile| (tile.x, tile.y, tile.width, tile.height))
                .unwrap()
        };
        let has_colour = |(x, y, w, h): (u32, u32, u32, u32), colour: u32| {
            (y..y + h).any(|row| (x..x + w).any(|column| pixel(column, row) == colour))
        };
        assert_ne!(style.disabled, 0);
        // LX4: printers are disabled until CUPS shows a queue; recent
        // documents have a real (read-only) backend.
        assert!(has_colour(tile("printers"), style.disabled));
        assert!(!has_colour(tile("recent-documents"), style.disabled));
        // No browser discovered in this test: Internet is shown unavailable.
        assert!(has_colour(tile("internet"), style.disabled));
        for real in ["documents", "settings", "run"] {
            assert!(!has_colour(tile(real), style.disabled), "{real}");
        }
        // XP has no section headings: the first right row starts directly
        // under the account banner instead of below a "Places" caption.
        assert_eq!(right[0].items[0].y, 44);
        assert_eq!(height, 304);
    }

    #[test]
    fn luna_footer_keeps_action_feedback_visible_without_repainting_real_buttons() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let frame = || vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        let mut state = native_menu::MenuState::default();
        state.open();
        let mut idle = frame();
        paint_menu(&mut idle, menu, &style, &state);
        let mut notice = frame();
        state.notice = Some("Action pinned");
        paint_menu(&mut notice, menu, &style, &state);
        let strip = |pixels: &[u8]| {
            (47_u32..63)
                .flat_map(|y| {
                    (12_u32..native_menu::COLUMNS_SPLIT).flat_map(move |x| {
                        let index = ((y * native_menu::WIDTH + x) * 4) as usize;
                        pixels[index..index + 4].to_vec()
                    })
                })
                .collect::<Vec<_>>()
        };
        assert_ne!(
            strip(&idle),
            strip(&notice),
            "Luna must retain menu feedback"
        );
        let footer = (native_menu::LUNA_FOOTER_Y * native_menu::WIDTH * 4) as usize;
        assert_eq!(
            &idle[footer..],
            &notice[footer..],
            "A transient notice must not corrupt real footer buttons"
        );
    }

    #[test]
    fn xp_luna_painter_separates_green_start_and_blue_menu_header() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna.json"),
            Some("xp-luna"),
        )
        .unwrap();
        let width = 1366;
        let height = style.height;
        let mut panel = vec![0; (width * height * 4) as usize];
        paint_panel(
            &mut panel,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        let launcher = style.launcher.as_ref().unwrap();
        let green = ((height / 2 * width + 10) * 4) as usize;
        let start_pixel = u32::from_le_bytes(panel[green..green + 4].try_into().unwrap());
        assert_ne!(start_pixel, style.background);
        assert_eq!(launcher.label, "start");
        let blue = ((height / 2 * width + 115) * 4) as usize;
        let upper_blue = ((width + 115) * 4) as usize;
        // Luna uses a graduated blue panel; verify its hue and reflection,
        // not the obsolete flat background pixel.
        assert!(panel[blue] > panel[blue + 1] && panel[blue + 1] > panel[blue + 2]);
        assert_ne!(&panel[blue..blue + 4], &style.background.to_le_bytes());
        assert_ne!(&panel[blue..blue + 4], &panel[upper_blue..upper_blue + 4]);

        let menu = style.menu.as_ref().unwrap();
        let mut state = native_menu::MenuState::default();
        state.open();
        let mut popup = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        paint_menu(&mut popup, menu, &style, &state);
        let palette = menu.palette.unwrap();
        assert_eq!(&popup[..4], &palette.header.to_le_bytes());
        let corner = (((native_menu::HEIGHT - 2) * native_menu::WIDTH + native_menu::WIDTH - 2) * 4)
            as usize;
        assert_eq!(
            &popup[corner..corner + 4],
            &palette.background.to_le_bytes()
        );
    }

    #[test]
    fn keyboard_focus_frame_only_marks_the_selected_panel_widget() {
        let style = recipe::load("classic").unwrap();
        let width = 960;
        let height = style.height;
        let len = (width * height * 4) as usize;
        let mut normal = vec![0; len];
        let mut selected = vec![0; len];
        paint_panel(
            &mut normal,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            None,
            None,
            None,
        );
        paint_panel(
            &mut selected,
            width,
            height,
            &style,
            &[],
            "12:00",
            &PowerStatus::NotPresent,
            &SystemStatus::default(),
            &tray::State::default(),
            0,
            Some(KeyboardTarget::Launcher),
            None,
            None,
        );
        assert_ne!(normal, selected);
        let launcher = recipe::layout(&style, width, 0)
            .into_iter()
            .find(|item| item.widget == Widget::Launcher)
            .unwrap();
        let pixel = ((2 * width + launcher.x + 10) * 4) as usize;
        assert_eq!(&selected[pixel..pixel + 4], &style.foreground.to_le_bytes());
    }

    #[test]
    fn calendar_painter_renders_actual_month_and_day_states() {
        let style = recipe::load("classic").unwrap();
        let today = chrono::NaiveDate::from_ymd_opt(2024, 2, 29).unwrap();
        let mut state = CalendarState::new(today);
        state.open(today);
        let mut february = vec![0; (calendar::WIDTH * calendar::HEIGHT * 4) as usize];
        let mut march = vec![0; february.len()];
        paint_calendar(&mut february, &style, &state);
        assert_eq!(&february[..4], &style.active.to_le_bytes());
        assert!(february
            .chunks_exact(4)
            .any(|pixel| pixel == style.foreground.to_le_bytes()));
        state.shift(1);
        paint_calendar(&mut march, &style, &state);
        assert_ne!(
            february, march,
            "real month names/days must change the pixels"
        );
    }

    #[test]
    fn native_ricepop_painter_distinguishes_loading_empty_and_live_alerts() {
        let style = recipe::load("classic").unwrap();
        let mut state = NotificationState::default();
        let mut loading = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        let mut empty = loading.clone();
        let mut active = loading.clone();
        let mut detail = loading.clone();
        let mut past = loading.clone();
        let revision = state.begin();
        paint_notifications(&mut loading, &style, &state);
        assert!(state.update(
            revision,
            Ok(ricepop::Snapshot {
                owner_pid: None,
                active: vec![],
                history: vec![],
            })
        ));
        paint_notifications(&mut empty, &style, &state);
        let revision = state.begin();
        assert!(state.update(
            revision,
            Ok(ricepop::Snapshot {
                owner_pid: None,
                active: vec![ricepop::Notice {
                    id: 1,
                    summary: "New message".into(),
                    body: "Private preview".into(),
                    app_name: "Mail".into(),
                    actions: vec![ricepop::Action {
                        key: "default".into(),
                        label: "Open".into(),
                    }],
                    ..ricepop::Notice::default()
                }],
                history: vec![ricepop::Notice {
                    id: 2,
                    summary: "Older message".into(),
                    body: "Past preview".into(),
                    ..ricepop::Notice::default()
                }],
            })
        ));
        paint_notifications(&mut active, &style, &state);
        assert!(state.open_detail(0));
        paint_notifications(&mut detail, &style, &state);
        state.select_tab(true);
        paint_notifications(&mut past, &style, &state);
        assert_ne!(loading, empty);
        assert_ne!(empty, active);
        assert_ne!(active, past);
        assert_ne!(active, detail);
        assert_ne!(past, detail);
        assert_eq!(state.selected_id(), None);
        state.close();
        assert!(state.notices.is_empty());
        assert!(state.history.is_empty());
    }

    #[test]
    fn native_ricepop_range_header_tracks_page_in_full_and_compact_painters() {
        let style = recipe::load("classic").unwrap();
        let mut state = NotificationState::default();
        state.show_preview(ricepop::Snapshot {
            owner_pid: None,
            active: (1..=7)
                .map(|id| ricepop::Notice {
                    id,
                    summary: format!("Message {id}"),
                    ..ricepop::Notice::default()
                })
                .collect(),
            history: vec![],
        });
        let mut first = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        let mut page = first.clone();
        paint_notifications(&mut first, &style, &state);
        state.select(3);
        paint_notifications(&mut page, &style, &state);
        let header_bytes = (native_menu::WIDTH * 38 * 4) as usize;
        assert_ne!(
            &first[..header_bytes],
            &page[..header_bytes],
            "visible range must change in the actual native header"
        );
        state.select(-3);
        let mut restored = first.clone();
        paint_notifications(&mut restored, &style, &state);
        assert_eq!(&first[..header_bytes], &restored[..header_bytes]);

        let size = (168, 144);
        let mut compact_first = vec![0; (size.0 * size.1 * 4) as usize];
        let mut compact_next = compact_first.clone();
        paint_compact_notifications(&mut compact_first, &style, &state, size);
        state.select(1);
        paint_compact_notifications(&mut compact_next, &style, &state, size);
        let compact_header_bytes = (size.0 * 28 * 4) as usize;
        assert_ne!(
            &compact_first[..compact_header_bytes],
            &compact_next[..compact_header_bytes]
        );
    }

    #[test]
    fn compact_ricepop_renders_full_resolution_list_and_detail_without_scaling() {
        let style = recipe::load("classic").unwrap();
        let size = (168, 144);
        let mut state = NotificationState::default();
        let revision = state.begin();
        let len = (size.0 * size.1 * 4) as usize;
        let mut loading = vec![0_u8; len];
        let mut list = vec![0_u8; len];
        let mut detail = vec![0_u8; len];
        paint_compact_notifications(&mut loading, &style, &state, size);
        assert!(state.update(
            revision,
            Ok(ricepop::Snapshot {
                owner_pid: None,
                active: vec![ricepop::Notice {
                    id: 31,
                    summary: "Compact message".into(),
                    app_name: "Messages".into(),
                    body: "A longer notification that must remain readable".into(),
                    actions: vec![ricepop::Action {
                        key: "open".into(),
                        label: "Open message".into(),
                    }],
                    ..ricepop::Notice::default()
                }],
                history: vec![],
            })
        ));
        paint_compact_notifications(&mut list, &style, &state, size);
        assert!(state.open_detail(0));
        paint_compact_notifications(&mut detail, &style, &state, size);
        assert_ne!(loading, list);
        assert_ne!(list, detail);
        assert_eq!(&detail[..4], &style.active.to_le_bytes());
        assert!(detail
            .chunks_exact(4)
            .any(|p| p == style.foreground.to_le_bytes()));

        // Reloading a detail must never leak stale cached message text into
        // the compact popup. The original full-size painter masks it.
        state.begin();
        let mut reloading_detail = vec![0_u8; len];
        paint_compact_notifications(&mut reloading_detail, &style, &state, size);
        let mut fresh = NotificationState::default();
        fresh.begin();
        let mut fresh_loading = vec![0_u8; len];
        paint_compact_notifications(&mut fresh_loading, &style, &fresh, size);
        assert_eq!(reloading_detail, fresh_loading);
    }

    fn ricepop_snapshot() -> ricepop::Snapshot {
        ricepop::Snapshot {
            owner_pid: None,
            active: vec![ricepop::Notice {
                id: 1,
                summary: "Hallo".into(),
                app_name: "Mail".into(),
                body: "Text".into(),
                actions: vec![ricepop::Action {
                    key: "open".into(),
                    label: "Open".into(),
                }],
                ..ricepop::Notice::default()
            }],
            history: vec![],
        }
    }

    /// True when `canvas` shows `text` drawn at (x, y) in the bitmap face:
    /// blank exactly that run with the flat `fill`, redraw it, and the whole
    /// canvas must be unchanged.
    fn shows_text(canvas: &[u8], width: u32, x: u32, y: u32, text: &str, fill: u32) -> bool {
        let height = (canvas.len() / 4) as u32 / width;
        let mut redrawn = canvas.to_vec();
        let cells = text.chars().count() as u32 * 8;
        raster::fill_rect(&mut redrawn, width, height, x, y, cells, 8, fill);
        text_render::draw_text(&mut redrawn, width, height, x, y, text, 0xffff_ffff);
        redrawn == canvas
    }

    #[test]
    fn german_ricepop_labels_come_from_the_shared_catalog_in_the_real_painters() {
        let mut style = recipe::load("classic").unwrap();
        style.foreground = 0xffff_ffff;
        let (width, height) = (native_menu::WIDTH, native_menu::HEIGHT);
        let paint = |language: ui_language::Language, detail: bool, tab_history: bool| {
            let mut state = NotificationState::with_language(language);
            state.show_preview(ricepop_snapshot());
            if tab_history {
                state.select_tab(true);
            }
            if detail {
                assert!(state.open_detail(0));
            }
            let mut canvas = vec![0; (width * height * 4) as usize];
            paint_notifications(&mut canvas, &style, &state);
            canvas
        };
        let english = ui_language::Language::English;
        let german = ui_language::Language::German;
        // English is the default and is byte-for-byte the historic painter.
        assert_eq!(paint(english, false, false), {
            let mut state = NotificationState::default();
            state.show_preview(ricepop_snapshot());
            let mut canvas = vec![0; (width * height * 4) as usize];
            paint_notifications(&mut canvas, &style, &state);
            canvas
        });
        let (list_en, list_de) = (paint(english, false, false), paint(german, false, false));
        assert_ne!(list_en, list_de);
        let (bg, active) = (style.background, style.active);
        for (language, canvas, title, tab, past, back, refresh, dismiss) in [
            (
                english,
                &list_en,
                "Notifications",
                "Active (1)",
                "Past (0)",
                "Esc Back",
                "R Refresh",
                "Del Dismiss",
            ),
            (
                german,
                &list_de,
                "Benachrichtigungen",
                "Aktiv (1)",
                "Früher (0)",
                "Esc Zurück",
                "R Neu laden",
                "Entf Schließen",
            ),
        ] {
            assert!(
                shows_text(canvas, width, 14, 15, title, active),
                "{language:?} title"
            );
            assert!(
                shows_text(canvas, width, 14, 54, tab, active),
                "{language:?} tab"
            );
            assert!(
                shows_text(canvas, width, 174, 54, past, bg),
                "{language:?} past"
            );
            assert!(
                shows_text(canvas, width, 14, 279, back, bg),
                "{language:?} back"
            );
            assert!(
                shows_text(canvas, width, 98, 279, refresh, bg),
                "{language:?} refresh"
            );
            assert!(
                shows_text(canvas, width, 193, 279, dismiss, bg),
                "{language:?} dismiss"
            );
        }
        // Detail view, the empty tab and a failure: translated UI text only.
        let detail_de = paint(german, true, false);
        assert!(shows_text(
            &detail_de,
            width,
            14,
            138,
            "Aktionen (1) - Enter zum Ausführen",
            bg
        ));
        assert!(shows_text(&detail_de, width, 14, 279, "Esc Liste", bg));
        let empty_de = paint(german, false, true);
        assert!(shows_text(
            &empty_de,
            width,
            14,
            120,
            "Keine früheren Meldungen",
            bg
        ));
        let mut failed = NotificationState::with_language(german);
        let revision = failed.begin();
        failed.update(revision, Err("Notification host unavailable"));
        let mut canvas = vec![0; (width * height * 4) as usize];
        paint_notifications(&mut canvas, &style, &failed);
        assert!(shows_text(
            &canvas,
            width,
            14,
            120,
            "Benachrichtigungsdienst nicht verfügbar",
            bg
        ));
        assert!(shows_text(
            &canvas,
            width,
            14,
            145,
            "Zum Wiederholen aktualisieren",
            bg
        ));
        // Notification content is data and is never translated.
        assert!(shows_text(&list_de, width, 18, 100, "Hallo", active));
    }

    #[test]
    fn german_ricepop_compact_popup_translates_and_keeps_narrow_footers_apart() {
        let mut style = recipe::load("classic").unwrap();
        style.foreground = 0xffff_ffff;
        for (size, back) in [((168, 144), "Esc"), ((320, 200), "Esc Zurück")] {
            let mut state = NotificationState::with_language(ui_language::Language::German);
            state.show_preview(ricepop_snapshot());
            let mut canvas = vec![0; (size.0 * size.1 * 4) as usize];
            paint_compact_notifications(&mut canvas, &style, &state, size);
            let footer = size.1 - ricepop::COMPACT_FOOTER_HEIGHT;
            assert!(shows_text(
                &canvas,
                size.0,
                8,
                10,
                "Benachrichtigungen",
                style.active
            ));
            assert!(shows_text(&canvas, size.0, 8, 43, "Aktiv 1", style.active));
            assert!(shows_text(
                &canvas,
                size.0,
                size.0 / 2 + 8,
                43,
                "Früher 0",
                style.background
            ));
            assert!(shows_text(
                &canvas,
                size.0,
                8,
                footer + 9,
                back,
                style.background
            ));
            assert!(shows_text(
                &canvas,
                size.0,
                size.0 / 3 + 4,
                footer + 9,
                "R Neu",
                style.background
            ));
        }
    }

    #[test]
    fn rtl_ricepop_summary_follows_unicode_bidi_runs_in_the_real_painter() {
        // The native inbox paints a notification summary through the shared
        // single-line BiDi layout: whole grapheme clusters in visual order,
        // independent of which strong character starts the logical string.
        // A Hebrew letter has no sprite in the 8x8 face, so it draws as one
        // '?' per cluster: the run order is what these canvases pin.
        let mut style = recipe::load("classic").unwrap();
        style.foreground = 0xffff_ffff;
        let (width, height) = (native_menu::WIDTH, native_menu::HEIGHT);
        let row = |summary: &str| {
            let mut state = NotificationState::default();
            state.show_preview(ricepop::Snapshot {
                owner_pid: None,
                active: vec![ricepop::Notice {
                    id: 1,
                    summary: summary.into(),
                    ..ricepop::Notice::default()
                }],
                history: vec![],
            });
            let mut canvas = vec![0; (width * height * 4) as usize];
            paint_notifications(&mut canvas, &style, &state);
            canvas
        };
        let ltr_paragraph = row("Abc אבג");
        let rtl_paragraph = row("אבג Abc");
        // Both paint "Abc", the space, then the Hebrew run reversed (three
        // cells) left to right. The LTR paragraph starts at the row inset;
        // the RTL paragraph (first strong letter Hebrew, UAX #9 P2/P3) is
        // aligned to the trailing edge, mirroring the 18px inset.
        assert!(shows_text(
            &ltr_paragraph,
            width,
            18,
            100,
            "Abc ???",
            style.active
        ));
        assert_ne!(ltr_paragraph, rtl_paragraph);
        assert!(shows_text(
            &rtl_paragraph,
            width,
            width - 18 - 7 * 8,
            100,
            "Abc ???",
            style.active
        ));
        // Painting never rewrites the logical summary.
        assert_eq!(&*crate::bidi_layout::visual_order("אבג Abc"), "Abc גבא");
        assert_ne!(row("Abc"), ltr_paragraph);
        // The inbox cuts a long summary at its logical end (35 graphemes);
        // for an RTL summary that keeps the right-aligned logical start.
        let long = row(&format!("{}Z", "א".repeat(40)));
        assert!(shows_text(
            &long,
            width,
            width - 18 - 35 * 8,
            100,
            &"?".repeat(35),
            style.active
        ));
        // A label wider than its budget ends in an ellipsis at the logical
        // end: the visual LEFT of an RTL paragraph, the right of an LTR one.
        let fitted = |label: &str| {
            let mut canvas = vec![0_u8; 120 * 8 * 4];
            overlay_renderer::draw_notification_text(
                &mut canvas,
                120,
                8,
                10,
                0,
                label,
                0xffff_ffff,
                &style,
            );
            canvas
        };
        let hebrew = fitted("אבגדהוזחטיכלמנס");
        assert!(shows_text(
            &hebrew,
            120,
            14,
            0,
            &format!("…{}", "?".repeat(11)),
            0
        ));
        assert!(shows_text(
            &fitted("Abcdefghijklmnopq"),
            120,
            10,
            0,
            "Abcdefghijklmnopq",
            0
        ));
    }

    #[test]
    fn native_notification_font_is_opt_in_for_list_detail_and_compact_layout() {
        let Some(face) = style_art::fixture_font(2) else {
            return;
        };
        let bitmap_style = recipe::load("classic").unwrap();
        let mut font_style = recipe::load("classic").unwrap();
        font_style.font_scale = 2;
        font_style.native_art = Some(style_art::LoadedArtwork {
            font: Some(face),
            icons: [None, None, None],
        });
        let mut state = NotificationState::default();
        state.show_preview(ricepop::Snapshot {
            owner_pid: None,
            active: vec![ricepop::Notice {
                id: 1,
                app_name: "Mail".into(),
                summary: "Font comparison".into(),
                body: "Portable Unicode Γραμματοσειρά with detailed message wrapping".into(),
                ..ricepop::Notice::default()
            }],
            history: vec![],
        });
        let make_canvas = |size: (u32, u32)| vec![0_u8; (size.0 * size.1 * 4) as usize];
        let full = (native_menu::WIDTH, native_menu::HEIGHT);
        let mut before = make_canvas(full);
        let mut after = make_canvas(full);
        paint_notifications(&mut before, &bitmap_style, &state);
        state.configure_glyph_scale(2);
        paint_notifications(&mut after, &font_style, &state);
        assert_ne!(before, after);
        assert!(state.open_detail(0));
        let mut detail_before = make_canvas(full);
        let mut detail_after = make_canvas(full);
        paint_notifications(&mut detail_before, &bitmap_style, &state);
        paint_notifications(&mut detail_after, &font_style, &state);
        assert_ne!(detail_before, detail_after);
        let compact = (168, 144);
        let mut compact_before = make_canvas(compact);
        let mut compact_after = make_canvas(compact);
        paint_compact_notifications(&mut compact_before, &bitmap_style, &state, compact);
        paint_compact_notifications(&mut compact_after, &font_style, &state, compact);
        assert_ne!(compact_before, compact_after);
        // A painter must not write outside its actual output-sized surface.
        assert_eq!(compact_after.len(), (168 * 144 * 4) as usize);
    }

    #[test]
    fn native_notification_text_without_private_font_is_byte_identical() {
        let style = recipe::load("classic").unwrap();
        let mut bitmap = vec![0_u8; 320 * 20 * 4];
        let mut notification = bitmap.clone();
        draw_text(
            &mut bitmap,
            320,
            20,
            14,
            3,
            "Alerts & status",
            style.foreground,
        );
        draw_notification_text(
            &mut notification,
            320,
            20,
            14,
            3,
            "Alerts & status",
            style.foreground,
            &style,
        );
        assert_eq!(bitmap, notification);
    }

    #[test]
    fn xp_run_help_and_error_have_distinct_native_framebuffers() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let size = (luna_dialog::WIDTH * luna_dialog::HEIGHT * 4) as usize;
        let mut run = vec![0_u8; size];
        let mut help = vec![0_u8; size];
        let mut error = vec![0_u8; size];
        paint_luna_dialog(
            &mut run,
            &style,
            &luna_dialog::State::new(luna_dialog::Kind::Run),
        );
        paint_luna_dialog(
            &mut help,
            &style,
            &luna_dialog::State::new(luna_dialog::Kind::Help),
        );
        let mut invalid = luna_dialog::State::new(luna_dialog::Kind::Run);
        invalid.notice = Some("Enter a program name");
        paint_luna_dialog(&mut error, &style, &invalid);
        assert_ne!(run, help);
        assert_ne!(run, error);
        assert_eq!(&run[..4], &0xff1a_439c_u32.to_le_bytes());
        let at = ((luna_dialog::WIDTH * 17 + 418) * 4) as usize;
        assert_eq!(&run[at..at + 4], &0xffd8_4039_u32.to_le_bytes());
        let mut text = luna_dialog::State::new(luna_dialog::Kind::Run);
        for ch in "foot -e true".chars() {
            assert!(text.enter(&ch.to_string()));
        }
        let mut typed = vec![0_u8; size];
        paint_luna_dialog(&mut typed, &style, &text);
        assert_ne!(typed, run);
    }

    #[test]
    fn luna_context_paint_marks_real_selected_and_disabled_rows() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let bytes = (desktop_context::WIDTH * desktop_context::HEIGHT * 4) as usize;
        let mut before = vec![0; bytes];
        let mut selected = vec![0; bytes];
        paint_desktop_context(
            &mut before,
            &style,
            DesktopContextAction::Open,
            None,
            false,
            false,
            false,
            None,
            false,
            false,
        );
        paint_desktop_context(
            &mut selected,
            &style,
            DesktopContextAction::AllDisplays,
            Some(DesktopContextAction::AllDisplays),
            false,
            false,
            false,
            None,
            false,
            false,
        );
        let pixel = |buffer: &[u8], x: u32, y: u32| -> u32 {
            let at = ((y * desktop_context::WIDTH + x) * 4) as usize;
            u32::from_le_bytes(buffer[at..at + 4].try_into().unwrap())
        };
        assert_eq!(
            pixel(
                &before,
                12,
                desktop_context::row(DesktopContextAction::Open)
            ),
            0xff36_6ac9
        );
        assert_eq!(
            pixel(
                &selected,
                12,
                desktop_context::row(DesktopContextAction::AllDisplays)
            ),
            0xff36_6ac9
        );
        assert_eq!(
            pixel(
                &before,
                12,
                desktop_context::row(DesktopContextAction::NextDisplay)
            ),
            0xfffc_faf2
        );
        assert_ne!(before, selected);
        let mut enabled = vec![0; bytes];
        paint_desktop_context(
            &mut enabled,
            &style,
            DesktopContextAction::NextDisplay,
            None,
            true,
            false,
            false,
            None,
            false,
            false,
        );
        assert_eq!(
            pixel(
                &enabled,
                12,
                desktop_context::row(DesktopContextAction::NextDisplay)
            ),
            0xff36_6ac9
        );
        let mut info = vec![0; bytes];
        paint_desktop_context(
            &mut info,
            &style,
            DesktopContextAction::Properties,
            None,
            false,
            false,
            true,
            Some(("Recycle Bin", "trash")),
            true,
            false,
        );
        assert_ne!(info, before);
        assert_eq!(pixel(&info, 10, desktop_context::BACK_ROW), 0xff36_6ac9);
        let mut reset = vec![0; bytes];
        paint_desktop_context(
            &mut reset,
            &style,
            DesktopContextAction::ResetPosition,
            None,
            false,
            true,
            false,
            None,
            false,
            false,
        );
        assert_eq!(
            pixel(
                &reset,
                12,
                desktop_context::row(DesktopContextAction::ResetPosition)
            ),
            0xff36_6ac9
        );
    }

    #[test]
    fn xp_icon_selection_changes_label_pixels_only_for_luna() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let icon = &style.desktop_icons[0];
        let mut plain = vec![0; (recipe::ICON_WIDTH * recipe::ICON_HEIGHT * 4) as usize];
        let mut highlighted = plain.clone();
        paint_icon(&mut plain, icon, &style, false, None);
        paint_icon(&mut highlighted, icon, &style, true, None);
        let at = ((64 * recipe::ICON_WIDTH + 10) * 4) as usize;
        assert_eq!(&plain[at..at + 4], &0_u32.to_le_bytes());
        assert_eq!(&highlighted[at..at + 4], &0xd025_5ed3_u32.to_le_bytes());
        let classic = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-desktop-v5.json"),
            Some("mockup-desktop"),
        )
        .unwrap();
        paint_icon(
            &mut highlighted,
            &classic.desktop_icons[0],
            &classic,
            true,
            None,
        );
        assert_eq!(&highlighted[at..at + 4], &0xb020_2c36_u32.to_le_bytes());
    }

    #[test]
    fn overflowing_shortcut_label_ends_in_an_ellipsis_inside_its_plate() {
        // Orbit Composer uses font_scale 2: "Console" is 112 px wide, wider than
        // the 100 px label plate and than the whole 104 px surface.
        let style = recipe::parse(
            include_str!("../../../examples/wayland/orbit-composer-v10.json"),
            None,
        )
        .unwrap();
        let (w, h) = (recipe::ICON_WIDTH, recipe::ICON_HEIGHT);
        let mut icon = style.desktop_icons[1].clone();
        assert_eq!(icon.label, "Console");
        let mut ink_columns = |label: &str| {
            icon.label = label.to_owned();
            let mut pixels = vec![0_u8; (w * h * 4) as usize];
            paint_icon(&mut pixels, &icon, &style, false, None);
            let mut columns = Vec::new();
            for x in 0..w {
                let ink = (58..84).any(|y| {
                    let at = ((y * w + x) * 4) as usize;
                    u32::from_le_bytes(pixels[at..at + 4].try_into().unwrap()) != 0
                        && u32::from_le_bytes(pixels[at..at + 4].try_into().unwrap()) != 0xb020_2c36
                });
                if ink {
                    columns.push(x);
                }
            }
            (columns, pixels)
        };
        let (columns, pixels) = ink_columns("Console");
        // Text stays inside the plate (x 2..102), nothing reaches the edge.
        assert!(columns.iter().all(|x| (2..102).contains(x)), "{columns:?}");
        // The plate's own fill still ends at x = 102: no overflow past it.
        let past_plate = ((70 * w + 102) * 4) as usize;
        assert_eq!(&pixels[past_plate..past_plate + 4], &[0; 4]);
        // A label that fits is untouched: same ink as an unclipped short label.
        let (short, _) = ink_columns("Lock");
        assert!(short.first().copied().unwrap() >= 20);
    }

    #[test]
    fn recycle_bin_uses_real_validated_desktop_icon_and_original_raster() {
        let style = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let icon = style
            .desktop_icons
            .iter()
            .find(|icon| icon.action == "trash")
            .unwrap();
        assert_eq!(icon.label, "Recycle Bin");
        let mut pixels = vec![0; (recipe::ICON_WIDTH * recipe::ICON_HEIGHT * 4) as usize];
        paint_icon(&mut pixels, icon, &style, false, None);
        assert_eq!(&pixels[..4], &[0, 0, 0, 0]);
        let pixel = |x: u32, y: u32| -> u32 {
            let index = ((y * recipe::ICON_WIDTH + x) * 4) as usize;
            u32::from_le_bytes(pixels[index..index + 4].try_into().unwrap())
        };
        assert_eq!(pixel(45, 35), 0xffac_d3e7);
        assert_ne!(pixel(45, 35), style.active);
        assert_ne!(pixel(40, 28), pixel(50, 28)); // Original bin vertical ribs
        assert!(
            pixels
                .chunks_exact(4)
                .skip((60 * recipe::ICON_WIDTH) as usize)
                .any(|pixel| pixel != [0, 0, 0, 0]),
            "accessible shortcut label must still be rendered"
        );
        let mut focused = vec![0; pixels.len()];
        paint_icon(&mut focused, icon, &style, true, None);
        // X11 Luna selects the shortcut label, not the complete 104x88
        // compositor surface. The raster and accessible label remain real.
        assert_eq!(&focused[..4], &[0, 0, 0, 0]);
        let selected_row = (60 * recipe::ICON_WIDTH * 4) as usize;
        let end = (84 * recipe::ICON_WIDTH * 4) as usize;
        assert_ne!(&focused[selected_row..end], &pixels[selected_row..end]);
        assert_eq!(pixel(45, 35), 0xffac_d3e7);
    }

    #[test]
    fn desktop_icon_paint_preserves_transparent_background() {
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-desktop-v5.json"),
            Some("mockup-desktop"),
        )
        .unwrap();
        let icon = recipe::DesktopIcon {
            label: "Terminal".into(),
            action: "terminal".into(),
            x: 32,
            y: 112,
        };
        let mut pixels = vec![255; (recipe::ICON_WIDTH * recipe::ICON_HEIGHT * 4) as usize];
        paint_icon(&mut pixels, &icon, &style, false, None);
        assert_eq!(&pixels[0..4], &[0, 0, 0, 0]);
        assert!(pixels
            .chunks_exact(4)
            .any(|pixel| pixel == 0xff4179aa_u32.to_le_bytes()));
        assert!(pixels
            .chunks_exact(4)
            .any(|pixel| pixel == 0xfff3f7fa_u32.to_le_bytes()));
        paint_icon(&mut pixels, &icon, &style, true, None);
        assert_eq!(&pixels[0..4], &0xfff3f7fa_u32.to_le_bytes());
        assert_eq!(
            &pixels[((recipe::ICON_HEIGHT - 1) * recipe::ICON_WIDTH * 4) as usize..][..4],
            &0xfff3f7fa_u32.to_le_bytes(),
        );
    }

    #[test]
    fn draw_clips_to_surface_bounds() {
        let mut pixels = vec![0_u8; 4 * 3 * 4];
        fill_rect(&mut pixels, 4, 3, 2, 1, 20, 20, 0xff4179aa);
        assert_eq!(&pixels[0..4], &[0, 0, 0, 0]);
        assert_eq!(
            &pixels[(2 * 4 + 3) * 4..(2 * 4 + 4) * 4],
            &0xff4179aa_u32.to_le_bytes()
        );
    }

    #[test]
    fn luna_grouped_task_badge_survives_visual_ellipsis() {
        let mut luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        luna.native_art =
            Some(style_art::load(luna.artwork.as_ref().unwrap(), luna.font_scale).unwrap());
        let group = task_groups::TaskGroup {
            members: vec![0, 1, 2],
            representative: 0,
            label: "An application title with a long name".into(),
            app_id: "app".into(),
            active: false,
            minimized: false,
        };
        for width in [90, 100, 124, 156] {
            let short = fitted_task_label(&group, width, &luna);
            assert!(
                short.ends_with(" (3)"),
                "lost group count at {width}: {short}"
            );
            assert!(rice_text_width(&short, &luna) <= width - 22);
        }
        let legacy = recipe::load("classic").unwrap();
        assert_eq!(
            fitted_task_label(&group, 156, &legacy),
            task_groups::visible_label(&group, 156)
        );
    }

    #[test]
    fn luna_font_metrics_clip_at_actual_pixel_width_and_keep_legacy_cells() {
        let mut luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let art = style_art::load(luna.artwork.as_ref().unwrap(), luna.font_scale)
            .expect("embedded Luna artwork");
        luna.native_art = Some(art);
        assert!(rice_text_width("WWW", &luna) > rice_text_width("iii", &luna));
        let long = "Mein sehr langes Fenster – Übung";
        for allowed in [0_u32, 8, 24, 40, 65, 100] {
            let clipped = fit_rice_text(long, allowed, &luna);
            assert!(
                rice_text_width(&clipped, &luna) <= allowed,
                "long text must never overpaint the neighbour at {allowed}px"
            );
            assert!(clipped.is_char_boundary(clipped.len()));
        }
        assert_eq!(fit_rice_text("OK", 100, &luna), "OK");
        let legacy = recipe::load("classic").unwrap();
        assert_eq!(
            rice_text_width("WWW", &legacy),
            text_pixel_width("WWW", legacy.font_scale)
        );
        assert_eq!(
            rice_text_width("WWW", &legacy),
            rice_text_width("iii", &legacy)
        );
    }

    #[test]
    fn menu_preedit_is_painted_with_a_bounded_caret_and_underline() {
        let classic = recipe::load("classic").unwrap();
        let mut luna = recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        luna.native_art = Some(
            style_art::load(luna.artwork.as_ref().unwrap(), luna.font_scale)
                .expect("embedded Luna artwork"),
        );
        for (style, width) in [(&classic, 140_u32), (&luna, 320_u32)] {
            let mut state = native_menu::MenuState::default();
            state.open();
            state.start_search();
            assert!(state.search_input("already typed filter"));
            let mut pending = native_ime::Pending::default();
            pending.preedit(Some("にほんご".into()), 6, 6);
            assert!(state.apply_ime(&pending));
            let line = menu_preedit_line(&state, width - 12, style).unwrap();
            assert!(line.text.ends_with("にほんご"));
            assert!(line.underline.0 < line.caret.unwrap());
            assert!(line.caret.unwrap() < line.underline.1);
            assert!(line.underline.1 < width - 12);
            let color = 0xff12_3456_u32;
            let mut pixels = vec![0; (width * 40 * 4) as usize];
            assert!(paint_menu_preedit(
                &mut pixels,
                (width, 40),
                (8, 4),
                color,
                style,
                &state
            ));
            let underline =
                ((5 + 8 * style.font_scale) * width + 8 + line.underline.0) as usize * 4;
            assert_eq!(&pixels[underline..underline + 4], &color.to_le_bytes());
            state.close();
            assert!(!paint_menu_preedit(
                &mut pixels,
                (width, 40),
                (8, 4),
                color,
                style,
                &state
            ));
        }
    }

    #[test]
    fn label_pixels_come_from_font_glyphs() {
        let mut pixels = vec![0_u8; 20 * 12 * 4];
        draw_text(&mut pixels, 20, 12, 0, 0, "A", 0xfff3f7fa);
        assert!(pixels
            .chunks_exact(4)
            .any(|color| color == 0xfff3f7fa_u32.to_le_bytes()));
    }

    #[test]
    fn auxiliary_text_keeps_legacy_pixels_when_no_private_font_is_selected() {
        let style = recipe::load("classic").unwrap();
        let mut original = vec![0_u8; 150 * 24 * 4];
        let mut auxiliary = original.clone();
        draw_text(
            &mut original,
            150,
            24,
            6,
            8,
            "November 2026",
            style.foreground,
        );
        draw_auxiliary_text(
            &mut auxiliary,
            150,
            24,
            6,
            8,
            "November 2026",
            style.foreground,
            &style,
        );
        assert_eq!(auxiliary, original);
    }

    #[test]
    fn unicode_text_is_measured_in_rendered_cells_not_utf8_bytes() {
        assert_eq!(text_pixel_width("Äpfel", 1), 5 * 8);
        assert_eq!(text_pixel_width("Γεια", 2), 4 * 16);
        assert_eq!(text_pixel_width("", 2), 0);
    }

    #[test]
    fn labels_are_bounded_and_have_fallbacks() {
        assert_eq!(
            task_groups::task_label("", "org.example.Terminal"),
            "org.example.Termin"
        );
        assert_eq!(task_groups::task_label("", ""), "Window");
        assert_eq!(task_groups::task_label("Readme", "org.example"), "Readme");
    }

    #[test]
    fn clock_format_is_fixed_width_and_minute_sized() {
        let time = chrono::NaiveTime::from_hms_opt(2, 3, 59).unwrap();
        assert_eq!(time.format("%H:%M").to_string(), "02:03");
        assert!(next_clock_timeout() <= Duration::from_secs(60));
        assert!(!clock_now(luna_clock::ClockFormat::Hour24).is_empty());
        assert!(text_pixel_width("9:07 PM", 1) <= 80);
    }

    #[test]
    fn luna_clock_double_click_requires_two_clicks_on_same_panel() {
        let mut last = None;
        let t0 = Instant::now();
        assert!(!luna_clock_double_click(&mut last, t0, None));
        assert!(luna_clock_double_click(
            &mut last,
            t0 + Duration::from_millis(250),
            None
        ));
        // Third click starts a fresh pair.
        assert!(!luna_clock_double_click(
            &mut last,
            t0 + Duration::from_millis(300),
            None
        ));
        // Slow second click does not trigger.
        assert!(!luna_clock_double_click(
            &mut last,
            t0 + Duration::from_millis(900),
            None
        ));
        // Different output mirror does not trigger.
        assert!(!luna_clock_double_click(
            &mut last,
            t0 + Duration::from_millis(1000),
            Some(0)
        ));
    }

    #[test]
    fn native_menu_draws_real_recipe_groups_without_opaque_overlay_elsewhere() {
        let style = recipe::parse(
            include_str!("../../../tests/fixtures/riceplate-desktop-v5.json"),
            Some("mockup-desktop"),
        )
        .unwrap();
        let menu = style.menu.as_ref().unwrap();
        let mut state = MenuState::default();
        state.open();
        let mut canvas = vec![0; (native_menu::WIDTH * native_menu::HEIGHT * 4) as usize];
        paint_menu(&mut canvas, menu, &style, &state);
        assert_eq!(&canvas[0..4], &style.active.to_le_bytes());
        assert_eq!(
            &canvas[(100 * native_menu::WIDTH * 4) as usize..][..4],
            &style.background.to_le_bytes()
        );
        assert_eq!(state.current_action(menu), Some("applications"));
        state.group_by(menu, 1);
        assert_eq!(state.current_action(menu), Some("lock"));
    }
}
