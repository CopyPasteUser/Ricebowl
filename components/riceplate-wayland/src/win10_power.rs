//! The Windows 10 "Shut Down" dialog (Alt+F4 on the desktop, the Turn Off
//! command): a white caption, a blue band with the RiceBowl name, "What do you
//! want the computer to do?", a list box with Sleep / Shut down / Restart (or
//! Sign out), a line that explains the choice, and OK / Cancel. All artwork is
//! drawn here; no Microsoft logo or asset.
//!
//! It shares `luna_dialog::State` with the XP dialog (the same honest logind
//! availability, busy and status handling). Safety: opening never focuses OK,
//! so an Enter that arrives with the dialog only opens the list box.

use crate::luna_dialog::{self, Avail, Choice, Hit, Kind, Outcome, SessionKey, State};
use crate::raster::{fill_rect, fill_rounded_rect};
use crate::text_render::{draw_rice_text, rice_text_width};
use crate::ui_language::t;
use crate::PanelStyle;

const W: u32 = luna_dialog::WIDTH;
const H: u32 = luna_dialog::HEIGHT;
const CAPTION: u32 = 32;
const BAND: (u32, u32) = (CAPTION, 56);
const LIST: (u32, u32, u32, u32) = (24, 120, 300, 26);
const ROW: u32 = 22;
const OK: (u32, u32, u32, u32) = (260, 192, 78, 26);
const CANCEL: (u32, u32, u32, u32) = (346, 192, 78, 26);
const CLOSE: (u32, u32, u32, u32) = (402, 0, 46, CAPTION);

const BLUE: u32 = 0xff00_78d7;
const DARK_BLUE: u32 = 0xff00_5a9e;
const FACE: u32 = 0xfff0_f0f0;
const INK: u32 = 0xff00_0000;
const GREY_INK: u32 = 0xff6d_6d6d;
const LINE: u32 = 0xffad_adad;

/// True for the dialogs this module draws in the Windows 10 rice.
pub fn handles(kind: Kind) -> bool {
    matches!(kind, Kind::TurnOff | Kind::LogOff)
}

/// Real actions of the list box, without Cancel.
pub fn options(state: &State) -> Vec<Choice> {
    state
        .choices()
        .iter()
        .copied()
        .filter(|choice| *choice != Choice::Cancel)
        .collect()
}

fn inside((x, y, w, h): (u32, u32, u32, u32), px: f64, py: f64) -> bool {
    (f64::from(x)..f64::from(x + w)).contains(&px) && (f64::from(y)..f64::from(y + h)).contains(&py)
}

/// Pointer hits: the list box is `Input`, an open list row is `Choice`, OK is
/// `Accept`, Cancel and the caption close box as in the XP dialog.
pub fn hit(state: &State, x: f64, y: f64) -> Option<Hit> {
    if !x.is_finite() || !y.is_finite() || !inside((0, 0, W, H), x, y) {
        return None;
    }
    if inside(CLOSE, x, y) {
        return Some(Hit::Close);
    }
    if state.list_open {
        let (lx, ly, lw, lh) = LIST;
        for index in 0..options(state).len() as u32 {
            if inside((lx, ly + lh + index * ROW, lw, ROW), x, y) {
                return Some(Hit::Choice(index as u8));
            }
        }
    }
    if inside(LIST, x, y) {
        return Some(Hit::Input);
    }
    if inside(OK, x, y) {
        return Some(Hit::Accept);
    }
    inside(CANCEL, x, y).then_some(Hit::Cancel)
}

fn usable(state: &State, index: usize) -> bool {
    options(state)
        .get(index)
        .is_some_and(|choice| state.availability(*choice).usable())
}

/// OK runs the chosen action through the shared gate; nothing else does.
fn run_pick(state: &mut State, shift: bool) -> Outcome {
    let Some(choice) = options(state).get(state.pick).copied() else {
        return Outcome::Ignored;
    };
    let Some(index) = state.choices().iter().position(|c| *c == choice) else {
        return Outcome::Ignored;
    };
    state.activate(index, shift)
}

/// A finished click on the dialog surface.
pub fn click(state: &mut State, hit: Hit, shift: bool) -> Outcome {
    match hit {
        Hit::Input => {
            state.list_open = !state.list_open;
            state.ten_focus = 0;
            Outcome::Repaint
        }
        Hit::Choice(index) => {
            state.pick = usize::from(index).min(options(state).len().saturating_sub(1));
            state.list_open = false;
            state.notice = None;
            Outcome::Repaint
        }
        Hit::Accept if !state.list_open && usable(state, state.pick) && !state.busy => {
            run_pick(state, shift)
        }
        Hit::Accept => Outcome::Ignored,
        Hit::Cancel | Hit::Close => Outcome::Close,
        Hit::Browse => Outcome::Ignored,
    }
}

fn step_pick(state: &mut State, forward: bool) -> bool {
    let count = options(state).len();
    if count == 0 {
        return false;
    }
    let before = state.pick;
    state.pick = if forward {
        (state.pick + 1).min(count - 1)
    } else {
        state.pick.saturating_sub(1)
    };
    state.notice = None;
    state.pick != before
}

/// Keys: Up/Down change the list box, Tab moves between list box, OK and
/// Cancel, Enter/Space activate the focused control, Escape closes the open
/// list first and then the dialog.
pub fn key(state: &mut State, key: SessionKey, vertical: Option<bool>, shift: bool) -> Outcome {
    if let Some(down) = vertical {
        if state.ten_focus == 0 || state.list_open {
            state.ten_focus = 0;
            return if step_pick(state, down) {
                Outcome::Repaint
            } else {
                Outcome::Ignored
            };
        }
    }
    match key {
        SessionKey::Cancel if state.list_open => {
            state.list_open = false;
            Outcome::Repaint
        }
        SessionKey::Cancel => Outcome::Close,
        SessionKey::Next | SessionKey::Previous => {
            state.list_open = false;
            state.ten_focus = if key == SessionKey::Next {
                (state.ten_focus + 1) % 3
            } else {
                (state.ten_focus + 2) % 3
            };
            Outcome::Repaint
        }
        SessionKey::Activate => match state.ten_focus {
            0 => {
                state.list_open = !state.list_open;
                Outcome::Repaint
            }
            1 => click(state, Hit::Accept, shift),
            _ => Outcome::Close,
        },
    }
}

fn label(choice: Choice) -> &'static str {
    match choice {
        Choice::StandBy => t("Sleep"),
        Choice::TurnOff => t("Shut down"),
        Choice::Restart => t("Restart"),
        Choice::LogOff => t("Sign out"),
        Choice::EndNow => t("End Now"),
        Choice::Cancel => t("Cancel"),
    }
}

fn explain(choice: Choice) -> &'static str {
    match choice {
        Choice::StandBy => t("The PC stays on but uses low power. Apps stay open."),
        Choice::TurnOff => t("Closes all apps and turns off the PC."),
        Choice::Restart => t("Closes all apps, turns off the PC and turns it on again."),
        Choice::LogOff => t("Closes your apps and signs you out."),
        Choice::EndNow | Choice::Cancel => "",
    }
}

fn outline(canvas: &mut [u8], (x, y, w, h): (u32, u32, u32, u32), color: u32) {
    fill_rect(canvas, W, H, x, y, w, 1, color);
    fill_rect(canvas, W, H, x, y + h - 1, w, 1, color);
    fill_rect(canvas, W, H, x, y, 1, h, color);
    fill_rect(canvas, W, H, x + w - 1, y, 1, h, color);
}

fn centred(
    canvas: &mut [u8],
    rect: (u32, u32, u32, u32),
    text: &str,
    color: u32,
    style: &PanelStyle,
) {
    let (x, y, w, h) = rect;
    let tw = rice_text_width(text, style);
    draw_rice_text(
        canvas,
        W,
        H,
        x + w.saturating_sub(tw) / 2,
        y + h / 2 - 7,
        text,
        color,
        style,
    );
}

fn button(
    canvas: &mut [u8],
    state: &State,
    rect: (u32, u32, u32, u32),
    text: &str,
    which: Hit,
    (enabled, focused, default): (bool, bool, bool),
    style: &PanelStyle,
) {
    let over = enabled && state.hover == Some(which);
    let down = over && state.pressed == Some(which);
    let (x, y, w, h) = rect;
    let fill = if down {
        0xffcc_e4f7
    } else if over {
        0xffe5_f1fb
    } else {
        0xffe1_e1e1
    };
    fill_rect(canvas, W, H, x, y, w, h, fill);
    let edge = if !enabled {
        0xffbf_bfbf
    } else if over || default || focused {
        BLUE
    } else {
        LINE
    };
    outline(canvas, rect, edge);
    if default && enabled {
        outline(canvas, (x + 1, y + 1, w - 2, h - 2), BLUE);
    }
    if focused {
        // Dotted keyboard cue inside the button.
        for dx in (x + 4..x + w - 4).step_by(2) {
            fill_rect(canvas, W, H, dx, y + 3, 1, 1, INK);
            fill_rect(canvas, W, H, dx, y + h - 4, 1, 1, INK);
        }
    }
    centred(
        canvas,
        rect,
        text,
        if enabled { INK } else { 0xffa0_a0a0 },
        style,
    );
}

/// RiceBowl's own mark for the band: a bowl of rice with two chopsticks.
fn bowl(canvas: &mut [u8], x: u32, y: u32) {
    const RICE: u32 = 0xffff_ffff;
    const STICK: u32 = 0xffb8_dcf6;
    // Chopsticks: two straight strokes rising to the right.
    for step in 0..12u32 {
        fill_rect(canvas, W, H, x + 17 + step, y + 11 - step, 2, 2, STICK);
        fill_rect(canvas, W, H, x + 21 + step, y + 13 - step, 2, 2, STICK);
    }
    // Rice dome, rim and bowl.
    fill_rounded_rect(canvas, W, H, x + 5, y + 5, 20, 12, 6, RICE);
    fill_rect(canvas, W, H, x + 1, y + 13, 28, 2, RICE);
    fill_rounded_rect(canvas, W, H, x + 3, y + 12, 24, 13, 11, RICE);
    fill_rect(canvas, W, H, x + 3, y + 12, 24, 4, RICE);
}

pub fn paint(canvas: &mut [u8], style: &PanelStyle, state: &State) {
    canvas.fill(0);
    fill_rect(canvas, W, H, 0, 0, W, H, FACE);
    outline(canvas, (0, 0, W, H), BLUE);
    // Caption: white, black title, the Win10 close box.
    fill_rect(canvas, W, H, 1, 1, W - 2, CAPTION - 1, 0xffff_ffff);
    let title = match state.kind {
        Kind::LogOff => t("Sign out of RiceBowl"),
        _ => t("Shut Down RiceBowl"),
    };
    draw_rice_text(canvas, W, H, 12, 9, title, INK, style);
    let over_close = state.hover == Some(Hit::Close);
    if over_close {
        let red = if state.pressed == Some(Hit::Close) {
            0xfff1_707a
        } else {
            0xffe8_1123
        };
        fill_rect(canvas, W, H, CLOSE.0, 1, CLOSE.2 - 1, CAPTION - 1, red);
    }
    let ink = if over_close { 0xffff_ffff } else { INK };
    let (cx, cy) = (CLOSE.0 + CLOSE.2 / 2, CAPTION / 2);
    for step in 0..10u32 {
        fill_rect(canvas, W, H, cx - 5 + step, cy - 5 + step, 1, 1, ink);
        fill_rect(canvas, W, H, cx + 4 - step, cy - 5 + step, 1, 1, ink);
    }
    // Blue band with the RiceBowl name.
    let (band_y, band_h) = BAND;
    fill_rect(canvas, W, H, 1, band_y, W - 2, band_h, BLUE);
    fill_rect(canvas, W, H, 1, band_y + band_h - 2, W - 2, 2, DARK_BLUE);
    bowl(canvas, 26, band_y + 14);
    crate::raster::with_paint_zoom(2, || {
        draw_rice_text(
            canvas,
            W / 2,
            H / 2,
            33,
            (band_y + 13) / 2,
            "RiceBowl",
            0xffff_ffff,
            style,
        );
    });

    let opts = options(state);
    let pick = opts.get(state.pick).copied();
    draw_rice_text(
        canvas,
        W,
        H,
        LIST.0,
        98,
        t("What do you want the computer to do?"),
        INK,
        style,
    );
    // List box.
    let focus_list = state.ten_focus == 0;
    fill_rect(canvas, W, H, LIST.0, LIST.1, LIST.2, LIST.3, 0xffff_ffff);
    let hovered = state.hover == Some(Hit::Input);
    outline(
        canvas,
        LIST,
        if focus_list || hovered || state.list_open {
            BLUE
        } else {
            LINE
        },
    );
    if let Some(choice) = pick {
        let usable = state.availability(choice).usable();
        if focus_list && !state.list_open {
            fill_rect(
                canvas,
                W,
                H,
                LIST.0 + 3,
                LIST.1 + 3,
                LIST.2 - 30,
                LIST.3 - 6,
                BLUE,
            );
        }
        let color = if focus_list && !state.list_open {
            0xffff_ffff
        } else if usable {
            INK
        } else {
            GREY_INK
        };
        draw_rice_text(
            canvas,
            W,
            H,
            LIST.0 + 8,
            LIST.1 + 6,
            label(choice),
            color,
            style,
        );
    }
    // Chevron.
    let (vx, vy) = (LIST.0 + LIST.2 - 18, LIST.1 + 11);
    for step in 0..5u32 {
        fill_rect(canvas, W, H, vx + step, vy + step, 2, 1, INK);
        fill_rect(canvas, W, H, vx + 8 - step, vy + step, 2, 1, INK);
    }
    let status = state.session_status();
    let note = match pick {
        Some(choice)
            if matches!(state.availability(choice), Avail::Enabled) && state.notice.is_none() =>
        {
            explain(choice)
        }
        _ => status,
    };
    draw_rice_text(canvas, W, H, LIST.0, 158, note, GREY_INK, style);
    let ok_enabled = pick.is_some_and(|c| state.availability(c).usable()) && !state.busy;
    button(
        canvas,
        state,
        OK,
        t("OK"),
        Hit::Accept,
        (ok_enabled, state.ten_focus == 1, true),
        style,
    );
    button(
        canvas,
        state,
        CANCEL,
        t("Cancel"),
        Hit::Cancel,
        (true, state.ten_focus == 2, false),
        style,
    );
    // The open list lies over the note and the buttons.
    if state.list_open {
        let (lx, ly, lw, lh) = LIST;
        let top = ly + lh;
        let rows = opts.len() as u32;
        fill_rect(canvas, W, H, lx, top, lw, rows * ROW + 2, 0xffff_ffff);
        outline(canvas, (lx, top, lw, rows * ROW + 2), LINE);
        for (index, choice) in opts.iter().enumerate() {
            let y = top + 1 + index as u32 * ROW;
            let marked = state.hover == Some(Hit::Choice(index as u8))
                || (!matches!(state.hover, Some(Hit::Choice(_))) && index == state.pick);
            if marked {
                fill_rect(canvas, W, H, lx + 1, y, lw - 2, ROW, BLUE);
            }
            let usable = state.availability(*choice).usable();
            let color = if marked {
                0xffff_ffff
            } else if usable {
                INK
            } else {
                GREY_INK
            };
            draw_rice_text(canvas, W, H, lx + 8, y + 4, label(*choice), color, style);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::luna_dialog::Power;

    fn ready() -> State {
        let mut state = State::new(Kind::TurnOff);
        state.set_power(Power {
            suspend: Avail::Enabled,
            poweroff: Avail::Enabled,
            reboot: Avail::Enabled,
            hibernate: Avail::Disabled("no"),
        });
        state
    }

    #[test]
    fn opening_enter_never_runs_an_action() {
        let mut state = ready();
        assert_eq!(
            options(&state),
            vec![Choice::StandBy, Choice::TurnOff, Choice::Restart]
        );
        assert_eq!(state.pick, 1, "Shut down is preselected, as in Windows");
        assert_eq!(
            key(&mut state, SessionKey::Activate, None, false),
            Outcome::Repaint
        );
        assert!(state.list_open, "Enter on the list box only opens it");
        assert_eq!(
            key(&mut state, SessionKey::Cancel, None, false),
            Outcome::Repaint
        );
        assert!(!state.list_open);
        assert_eq!(
            key(&mut state, SessionKey::Cancel, None, false),
            Outcome::Close
        );
    }

    #[test]
    fn arrows_pick_and_ok_runs_only_the_pick() {
        let mut state = ready();
        assert_eq!(
            key(&mut state, SessionKey::Next, Some(true), false),
            Outcome::Repaint
        );
        assert_eq!(options(&state)[state.pick], Choice::Restart);
        assert_eq!(
            key(&mut state, SessionKey::Next, Some(true), false),
            Outcome::Ignored
        );
        key(&mut state, SessionKey::Next, None, false);
        assert_eq!(state.ten_focus, 1);
        match key(&mut state, SessionKey::Activate, None, false) {
            Outcome::Run(_) => {}
            other => panic!("OK did not run the restart: {other:?}"),
        }
    }

    #[test]
    fn ok_is_dead_while_the_system_answer_is_missing() {
        let mut state = State::new(Kind::TurnOff);
        assert_eq!(click(&mut state, Hit::Accept, false), Outcome::Ignored);
    }

    #[test]
    fn pointer_hits_follow_the_painted_layout() {
        let mut state = ready();
        assert_eq!(hit(&state, 100.0, 130.0), Some(Hit::Input));
        assert_eq!(hit(&state, 300.0, 200.0), Some(Hit::Accept));
        assert_eq!(hit(&state, 380.0, 200.0), Some(Hit::Cancel));
        assert_eq!(hit(&state, 430.0, 10.0), Some(Hit::Close));
        click(&mut state, Hit::Input, false);
        assert_eq!(hit(&state, 100.0, 150.0), Some(Hit::Choice(0)));
        assert_eq!(hit(&state, 100.0, 196.0), Some(Hit::Choice(2)));
        assert_eq!(click(&mut state, Hit::Choice(0), false), Outcome::Repaint);
        assert_eq!(options(&state)[state.pick], Choice::StandBy);
        assert!(!state.list_open);
    }

    #[test]
    fn paints_without_panicking_open_and_closed() {
        let style = crate::recipe::load("win10").expect("builtin recipe");
        let mut canvas = vec![0u8; (W * H * 4) as usize];
        let mut state = ready();
        paint(&mut canvas, &style, &state);
        state.list_open = true;
        state.hover = Some(Hit::Choice(2));
        paint(&mut canvas, &style, &state);
        assert!(
            canvas.chunks(4).any(|p| p == [0xd7, 0x78, 0x00, 0xff]),
            "blue present"
        );
    }
}
