//! Modern Cobalt / Windows 10 power & sign-out dialog (Alt+F4 on the desktop,
//! or the Turn Off / Log Off action).
//!
//! Replaces the old overlapping grey dropdown with direct single-click Fluent
//! action cards (Sleep, Shut down, Restart, Sign out) that follow the
//! user's live dark/light mode and accent color from `Win10Prefs`.
//!
//! Shares `luna_dialog::State` with the XP dialog (the same honest logind
//! availability, busy and status handling). Safety: on open, keyboard focus
//! starts on Cancel (`ten_focus == 0`), so a stray Enter safely closes the
//! dialog instead of shutting down the computer.

use crate::luna_dialog::{self, Avail, Choice, Hit, Kind, Outcome, SessionKey, State};
use crate::raster::{fill_rect, fill_rounded_rect};
use crate::text_render::{draw_rice_text, rice_text_width};
use crate::ui_language::t;
use crate::PanelStyle;

const W: u32 = luna_dialog::WIDTH;
const CAPTION_H: u32 = 34;
const CLOSE_RECT: (u32, u32, u32, u32) = (W - 44, 0, 44, CAPTION_H);
const CARD_X: u32 = 20;
const CARD_W: u32 = W - 40;
const TURN_OFF_Y: u32 = 42;
const TURN_OFF_H: u32 = 42;
const TURN_OFF_GAP: u32 = 6;
const LOG_OFF_Y: u32 = 56;
const LOG_OFF_H: u32 = 48;

/// Four cards need more room than the shared dialog size.
pub fn height(kind: Kind) -> u32 {
    if kind == Kind::TurnOff {
        luna_dialog::HEIGHT + TURN_OFF_H + TURN_OFF_GAP
    } else {
        luna_dialog::HEIGHT
    }
}

fn cancel_rect(kind: Kind) -> (u32, u32, u32, u32) {
    (W - 104, height(kind) - 40, 84, 28)
}

struct Palette {
    bg: u32,
    border: u32,
    card: u32,
    card_hover: u32,
    card_press: u32,
    card_border: u32,
    btn: u32,
    btn_hover: u32,
    btn_press: u32,
    text: u32,
    sub: u32,
    disabled: u32,
    err: u32,
    accent: u32,
}

fn palette(dark: bool, accent: u32) -> Palette {
    if dark {
        Palette {
            bg: 0xff1f_1f1f,
            border: 0xff3d_3d3d,
            card: 0xff2b_2b2b,
            card_hover: 0xff36_3636,
            card_press: 0xff24_2424,
            card_border: 0xff3d_3d3d,
            btn: 0xff33_3333,
            btn_hover: 0xff3f_3f3f,
            btn_press: 0xff27_2727,
            text: 0xffff_ffff,
            sub: 0xffb0_b0b0,
            disabled: 0xff6e_6e6e,
            err: 0xffe8_5d5d,
            accent,
        }
    } else {
        Palette {
            bg: 0xfff3_f3f3,
            border: 0xffd0_d0d0,
            card: 0xffff_ffff,
            card_hover: 0xffe9_e9e9,
            card_press: 0xffde_dede,
            card_border: 0xffd6_d6d6,
            btn: 0xffe5_e5e5,
            btn_hover: 0xffd8_d8d8,
            btn_press: 0xffcb_cbcb,
            text: 0xff1a_1a1a,
            sub: 0xff60_6060,
            disabled: 0xff9a_9a9a,
            err: 0xffc4_2b1c,
            accent,
        }
    }
}

/// True for the dialogs this module draws in the Cobalt / Windows 10 rice.
pub fn handles(kind: Kind) -> bool {
    matches!(kind, Kind::TurnOff | Kind::LogOff)
}

/// Real actions displayed as direct cards (without Cancel). The power dialog
/// also offers signing out, last so the familiar three keep their place.
pub fn options(state: &State) -> Vec<Choice> {
    let extra = (state.kind == Kind::TurnOff).then_some(Choice::LogOff);
    state
        .choices()
        .iter()
        .copied()
        .filter(|choice| *choice != Choice::Cancel)
        .chain(extra)
        .collect()
}

fn card_rect(state: &State, index: usize) -> (u32, u32, u32, u32) {
    if state.kind == Kind::LogOff {
        (CARD_X, LOG_OFF_Y, CARD_W, LOG_OFF_H)
    } else {
        let y = TURN_OFF_Y + index as u32 * (TURN_OFF_H + TURN_OFF_GAP);
        (CARD_X, y, CARD_W, TURN_OFF_H)
    }
}

fn inside((x, y, w, h): (u32, u32, u32, u32), px: f64, py: f64) -> bool {
    (f64::from(x)..f64::from(x + w)).contains(&px) && (f64::from(y)..f64::from(y + h)).contains(&py)
}

/// Pointer hits: Close button, each action card directly, or Cancel.
pub fn hit(state: &State, x: f64, y: f64) -> Option<Hit> {
    if !x.is_finite() || !y.is_finite() || !inside((0, 0, W, height(state.kind)), x, y) {
        return None;
    }
    if inside(CLOSE_RECT, x, y) {
        return Some(Hit::Close);
    }
    for index in 0..options(state).len() {
        if inside(card_rect(state, index), x, y) {
            return Some(Hit::Choice(index as u8));
        }
    }
    inside(cancel_rect(state.kind), x, y).then_some(Hit::Cancel)
}

fn usable(state: &State, index: usize) -> bool {
    options(state)
        .get(index)
        .is_some_and(|choice| state.availability(*choice).usable())
}

fn run_index(state: &mut State, option_index: usize, shift: bool) -> Outcome {
    let Some(choice) = options(state).get(option_index).copied() else {
        return Outcome::Ignored;
    };
    state.run(choice, shift)
}

/// A card that cannot run says why; the shared line covers the rest.
fn status(state: &State) -> &'static str {
    let hovered = match state.hover {
        Some(Hit::Choice(index)) => Some(usize::from(index)),
        _ => usize::from(state.ten_focus).checked_sub(1),
    };
    let choice = hovered.and_then(|index| options(state).get(index).copied());
    match choice.map(|choice| state.availability(choice)) {
        Some(Avail::Disabled(reason)) if state.notice.is_none() => t(reason),
        _ => t(state.session_status()),
    }
}

/// A finished pointer click directly activates an action card, or closes.
pub fn click(state: &mut State, hit: Hit, shift: bool) -> Outcome {
    match hit {
        Hit::Choice(index) => {
            let idx = usize::from(index);
            if state.busy || !usable(state, idx) {
                return Outcome::Ignored;
            }
            state.pick = idx;
            state.ten_focus = (idx + 1) as u8;
            state.notice = None;
            run_index(state, idx, shift)
        }
        Hit::Cancel | Hit::Close => Outcome::Close,
        Hit::Input | Hit::Accept | Hit::Browse => Outcome::Ignored,
    }
}

/// Keyboard navigation: `ten_focus == 0` is Cancel (safe default on open),
/// `1..=opts.len()` are the action cards. Up/Down and Tab cycle cleanly;
/// Enter/Space activates the focused control; Escape closes.
pub fn key(state: &mut State, key: SessionKey, vertical: Option<bool>, shift: bool) -> Outcome {
    let total = (options(state).len() + 1) as u8; // Cancel + each action card
    if let Some(down) = vertical {
        state.ten_focus = if down {
            (state.ten_focus + 1) % total
        } else {
            (state.ten_focus + total - 1) % total
        };
        if state.ten_focus > 0 {
            state.pick = usize::from(state.ten_focus - 1);
        }
        state.notice = None;
        return Outcome::Repaint;
    }
    match key {
        SessionKey::Cancel => Outcome::Close,
        SessionKey::Next => {
            state.ten_focus = (state.ten_focus + 1) % total;
            if state.ten_focus > 0 {
                state.pick = usize::from(state.ten_focus - 1);
            }
            Outcome::Repaint
        }
        SessionKey::Previous => {
            state.ten_focus = (state.ten_focus + total - 1) % total;
            if state.ten_focus > 0 {
                state.pick = usize::from(state.ten_focus - 1);
            }
            Outcome::Repaint
        }
        SessionKey::Activate => {
            if state.ten_focus == 0 {
                Outcome::Close
            } else {
                click(state, Hit::Choice(state.ten_focus - 1), shift)
            }
        }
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
        Choice::StandBy => t("Low power, apps stay open."),
        Choice::TurnOff => t("Closes all apps and turns off the PC."),
        Choice::Restart => t("Closes all apps and restarts the PC."),
        Choice::LogOff => t("Closes your apps and signs you out."),
        Choice::EndNow | Choice::Cancel => "",
    }
}

fn centred(
    canvas: &mut [u8],
    canvas_h: u32,
    (x, y, w, h): (u32, u32, u32, u32),
    text: &str,
    color: u32,
    style: &PanelStyle,
) {
    let tw = rice_text_width(text, style);
    draw_rice_text(
        canvas,
        W,
        canvas_h,
        x + w.saturating_sub(tw) / 2,
        y + h / 2 - 7,
        text,
        color,
        style,
    );
}

fn draw_icon(canvas: &mut [u8], h: u32, choice: Choice, cx: u32, cy: u32, color: u32, bg: u32) {
    match choice {
        Choice::TurnOff => {
            // Simple power ring + vertical bar
            fill_rounded_rect(canvas, W, h, cx - 7, cy - 6, 14, 14, 7, color);
            fill_rounded_rect(canvas, W, h, cx - 5, cy - 4, 10, 10, 5, bg);
            fill_rect(canvas, W, h, cx - 2, cy - 7, 4, 5, bg);
            fill_rect(canvas, W, h, cx - 1, cy - 8, 2, 8, color);
        }
        Choice::Restart => {
            // Circular arrow glyph
            fill_rounded_rect(canvas, W, h, cx - 7, cy - 7, 14, 14, 7, color);
            fill_rounded_rect(canvas, W, h, cx - 5, cy - 5, 10, 10, 5, bg);
            fill_rect(canvas, W, h, cx + 2, cy - 7, 5, 5, bg);
            fill_rect(canvas, W, h, cx + 3, cy - 6, 4, 2, color);
            fill_rect(canvas, W, h, cx + 5, cy - 6, 2, 4, color);
        }
        Choice::StandBy => {
            // Crescent moon
            fill_rounded_rect(canvas, W, h, cx - 6, cy - 6, 12, 12, 6, color);
            fill_rounded_rect(canvas, W, h, cx - 2, cy - 7, 10, 10, 5, bg);
        }
        Choice::LogOff => {
            // Minimal doorway + arrow
            fill_rect(canvas, W, h, cx - 6, cy - 7, 7, 14, color);
            fill_rect(canvas, W, h, cx - 4, cy - 5, 5, 10, bg);
            fill_rect(canvas, W, h, cx - 1, cy - 1, 7, 2, color);
            fill_rect(canvas, W, h, cx + 4, cy - 3, 2, 6, color);
        }
        Choice::EndNow | Choice::Cancel => {}
    }
}

pub fn paint(canvas: &mut [u8], style: &PanelStyle, state: &State) {
    let prefs = crate::win10_taskbar::Win10Prefs::load_default();
    paint_with_palette(canvas, style, state, prefs.dark_mode, prefs.accent_argb());
}

fn paint_with_palette(
    canvas: &mut [u8],
    style: &PanelStyle,
    state: &State,
    dark: bool,
    accent: u32,
) {
    let pal = palette(dark, accent);
    let h = height(state.kind);
    let cancel = cancel_rect(state.kind);
    canvas.fill(0);
    fill_rect(canvas, W, h, 0, 0, W, h, pal.border);
    fill_rect(canvas, W, h, 1, 1, W - 2, h - 2, pal.bg);

    // Header title + Close X
    let title = match state.kind {
        Kind::LogOff => t("Sign out of RiceBowl"),
        _ => t("Power"),
    };
    draw_rice_text(canvas, W, h, 20, 11, title, pal.text, style);

    let over_close = state.hover == Some(Hit::Close);
    if over_close {
        let red = if state.pressed == Some(Hit::Close) {
            0xfff1_707a
        } else {
            0xffe8_1123
        };
        fill_rect(
            canvas,
            W,
            h,
            CLOSE_RECT.0,
            1,
            CLOSE_RECT.2 - 1,
            CAPTION_H - 1,
            red,
        );
    }
    let close_ink = if over_close { 0xffff_ffff } else { pal.sub };
    let (cx, cy) = (CLOSE_RECT.0 + CLOSE_RECT.2 / 2, CAPTION_H / 2);
    for step in 0..10u32 {
        fill_rect(canvas, W, h, cx - 5 + step, cy - 5 + step, 1, 1, close_ink);
        fill_rect(canvas, W, h, cx + 4 - step, cy - 5 + step, 1, 1, close_ink);
    }

    // Direct action cards
    let opts = options(state);
    for (index, choice) in opts.iter().enumerate() {
        let rect = card_rect(state, index);
        let (rx, ry, rw, rh) = rect;
        let hit_id = Hit::Choice(index as u8);
        let enabled = !state.busy && state.availability(*choice).usable();
        let hovered = enabled && state.hover == Some(hit_id);
        let pressed = hovered && state.pressed == Some(hit_id);
        let focused = usize::from(state.ten_focus) == index + 1;

        let card_bg = if pressed {
            pal.card_press
        } else if hovered {
            pal.card_hover
        } else {
            pal.card
        };
        let border_color = if focused || hovered {
            pal.accent
        } else {
            pal.card_border
        };
        fill_rect(canvas, W, h, rx, ry, rw, rh, border_color);
        fill_rect(canvas, W, h, rx + 1, ry + 1, rw - 2, rh - 2, card_bg);

        let icon_color = if enabled {
            if *choice == Choice::TurnOff {
                0xffe8_5d5d
            } else if *choice == Choice::Restart {
                pal.accent
            } else {
                pal.text
            }
        } else {
            pal.disabled
        };
        draw_icon(
            canvas,
            h,
            *choice,
            rx + 22,
            ry + rh / 2,
            icon_color,
            card_bg,
        );

        let title_color = if enabled { pal.text } else { pal.disabled };
        let sub_color = if enabled { pal.sub } else { pal.disabled };
        draw_rice_text(
            canvas,
            W,
            h,
            rx + 42,
            ry + 6,
            label(*choice),
            title_color,
            style,
        );
        draw_rice_text(
            canvas,
            W,
            h,
            rx + 42,
            ry + 22,
            explain(*choice),
            sub_color,
            style,
        );
    }

    // Footer status / error message
    let status = status(state);
    if !status.is_empty() {
        let color = if state.notice.is_some() {
            pal.err
        } else {
            pal.sub
        };
        let room = cancel.0.saturating_sub(28);
        let fitted = crate::text_render::fit_rice_text(status, room, style);
        draw_rice_text(canvas, W, h, 20, h - 32, &fitted, color, style);
    }

    // Cancel button (safe default focus)
    let cancel_over = state.hover == Some(Hit::Cancel);
    let cancel_down = cancel_over && state.pressed == Some(Hit::Cancel);
    let cancel_bg = if cancel_down {
        pal.btn_press
    } else if cancel_over {
        pal.btn_hover
    } else {
        pal.btn
    };
    let cancel_border = if state.ten_focus == 0 || cancel_over {
        pal.accent
    } else {
        pal.card_border
    };
    let (bx, by, bw, bh) = cancel;
    fill_rect(canvas, W, h, bx, by, bw, bh, cancel_border);
    fill_rect(canvas, W, h, bx + 1, by + 1, bw - 2, bh - 2, cancel_bg);
    centred(canvas, h, cancel, t("Cancel"), pal.text, style);
}

pub fn paint_close_apps(canvas: &mut [u8], style: &PanelStyle, state: &State) {
    let prefs = crate::win10_taskbar::Win10Prefs::load_default();
    paint_close_apps_with_palette(canvas, style, state, prefs.dark_mode, prefs.accent_argb());
}

fn paint_close_apps_with_palette(
    canvas: &mut [u8],
    style: &PanelStyle,
    state: &State,
    dark: bool,
    accent: u32,
) {
    let pal = palette(dark, accent);
    let h = luna_dialog::HEIGHT;
    canvas.fill(0);
    fill_rect(canvas, W, h, 0, 0, W, h, pal.border);
    fill_rect(canvas, W, h, 1, 1, W - 2, h - 2, pal.bg);
    fill_rect(canvas, W, h, 1, 38, W - 2, 1, pal.card_border);

    draw_rice_text(
        canvas,
        W,
        h,
        20,
        11,
        t("Waiting for programs"),
        pal.text,
        style,
    );

    // Close X matches luna_dialog::hit (414..438, 9..32).
    let close_rect = (414u32, 9u32, 24u32, 23u32);
    let over_close = state.hover == Some(Hit::Close);
    if over_close {
        let red = if state.pressed == Some(Hit::Close) {
            0xfff1_707a
        } else {
            0xffe8_1123
        };
        fill_rect(
            canvas,
            W,
            h,
            close_rect.0,
            close_rect.1,
            close_rect.2,
            close_rect.3,
            red,
        );
    }
    let close_ink = if over_close { 0xffff_ffff } else { pal.sub };
    let (cx, cy) = (close_rect.0 + close_rect.2 / 2, close_rect.1 + close_rect.3 / 2);
    for step in 0..10u32 {
        fill_rect(canvas, W, h, cx - 5 + step, cy - 5 + step, 1, 1, close_ink);
        fill_rect(canvas, W, h, cx + 4 - step, cy - 5 + step, 1, 1, close_ink);
    }

    draw_rice_text(canvas, W, h, 20, 48, t("Waiting for:"), pal.sub, style);
    for (row, line) in crate::window_close::dialog_lines(&state.waiting)
        .iter()
        .enumerate()
    {
        let fitted = crate::text_render::fit_rice_text(line, W - 48, style);
        draw_rice_text(canvas, W, h, 28, 68 + 20 * row as u32, &fitted, pal.text, style);
    }

    let note = t(state.session_status());
    if !note.is_empty() {
        let color = if state.notice.is_some() {
            pal.err
        } else {
            pal.sub
        };
        let fitted = crate::text_render::fit_rice_text(note, W - 40, style);
        draw_rice_text(canvas, W, h, 20, 156, &fitted, color, style);
    }

    // Buttons match luna_dialog::hit(..., Kind::CloseApps) coordinates identically.
    for (rect, label, hit_id, focused) in [
        (
            (luna_dialog::END_NOW_X as u32, 188u32, 82u32, 30u32),
            t("End Now"),
            Hit::Choice(0),
            state.focus == 0,
        ),
        (
            (346u32, 188u32, 78u32, 30u32),
            t("Cancel"),
            Hit::Cancel,
            state.focus == 1,
        ),
    ] {
        let over = state.hover == Some(hit_id);
        let down = over && state.pressed == Some(hit_id);
        let bg = if down {
            pal.btn_press
        } else if over {
            pal.btn_hover
        } else {
            pal.btn
        };
        let border = if focused || over {
            pal.accent
        } else {
            pal.card_border
        };
        let (bx, by, bw, bh) = rect;
        fill_rect(canvas, W, h, bx, by, bw, bh, border);
        fill_rect(canvas, W, h, bx + 1, by + 1, bw - 2, bh - 2, bg);
        centred(canvas, h, rect, label, pal.text, style);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::luna_dialog::{Avail, Power, PowerVerb, Request};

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
    fn opening_enter_closes_safely_without_running_action() {
        let mut state = ready();
        assert_eq!(state.ten_focus, 0, "Cancel is focused by default");
        assert_eq!(
            key(&mut state, SessionKey::Activate, None, false),
            Outcome::Close
        );
        assert_eq!(
            key(&mut state, SessionKey::Cancel, None, false),
            Outcome::Close
        );
    }

    #[test]
    fn arrows_navigate_cards_and_enter_triggers_restart() {
        let mut state = ready();
        assert_eq!(
            options(&state),
            vec![
                Choice::StandBy,
                Choice::TurnOff,
                Choice::Restart,
                Choice::LogOff
            ]
        );
        // 0=Cancel -> 1=Sleep -> 2=Shut down -> 3=Restart
        key(&mut state, SessionKey::Next, Some(true), false);
        key(&mut state, SessionKey::Next, Some(true), false);
        key(&mut state, SessionKey::Next, Some(true), false);
        assert_eq!(state.ten_focus, 3);
        assert_eq!(
            key(&mut state, SessionKey::Activate, None, false),
            Outcome::Run(Request::Power(PowerVerb::Reboot))
        );
    }

    #[test]
    fn direct_card_click_runs_action_and_blocks_while_checking() {
        let mut waiting = State::new(Kind::TurnOff);
        assert_eq!(click(&mut waiting, Hit::Choice(2), false), Outcome::Ignored);

        let mut state = ready();
        assert_eq!(
            hit(
                &state,
                100.0,
                (TURN_OFF_Y + 2 * (TURN_OFF_H + TURN_OFF_GAP) + 10) as f64
            ),
            Some(Hit::Choice(2))
        );
        assert_eq!(
            click(&mut state, Hit::Choice(2), false),
            Outcome::Run(Request::Power(PowerVerb::Reboot))
        );
    }

    #[test]
    fn sign_out_is_the_last_card_and_says_why_it_cannot_run() {
        let mut state = ready();
        let y = f64::from(card_rect(&state, 3).1 + 5);
        assert_eq!(hit(&state, 100.0, y), Some(Hit::Choice(3)));
        state.hover = Some(Hit::Choice(3));
        assert_eq!(status(&state), t("Unavailable in preview sessions"));
        assert_eq!(
            click(&mut state, Hit::Choice(3), false),
            Outcome::Ignored,
            "no labwc session to end"
        );
        state.logoff_enabled = true;
        assert_eq!(
            click(&mut state, Hit::Choice(3), false),
            Outcome::Run(Request::LogOff)
        );
    }

    #[test]
    fn cards_end_above_the_cancel_button() {
        for kind in [Kind::TurnOff, Kind::LogOff] {
            let state = State::new(kind);
            let (_, y, _, h) = card_rect(&state, options(&state).len() - 1);
            assert!(y + h < cancel_rect(kind).1);
        }
    }

    #[test]
    fn pointer_hits_close_and_cancel() {
        let state = ready();
        assert_eq!(hit(&state, (W - 20) as f64, 15.0), Some(Hit::Close));
        assert_eq!(
            hit(
                &state,
                (cancel_rect(state.kind).0 + 20) as f64,
                (cancel_rect(state.kind).1 + 10) as f64
            ),
            Some(Hit::Cancel)
        );
        assert_eq!(click(&mut ready(), Hit::Cancel, false), Outcome::Close);
    }

    #[test]
    fn paints_dark_and_light_without_panicking() {
        let style = crate::recipe::load("win10").expect("builtin recipe");
        let mut canvas = vec![0u8; (W * height(Kind::TurnOff) * 4) as usize];
        let mut state = ready();
        paint_with_palette(&mut canvas, &style, &state, true, 0xff00_78d7);
        state.hover = Some(Hit::Choice(2));
        paint_with_palette(&mut canvas, &style, &state, false, 0xff00_78d7);
        // Check accent color byte sequence (BGRA) appears in hover border
        assert!(
            canvas.chunks(4).any(|p| p == [0xd7, 0x78, 0x00, 0xff]),
            "accent color present"
        );
    }

    #[test]
    fn close_apps_paints_dark_and_light_without_panicking() {
        let style = crate::recipe::load("win10").expect("builtin recipe");
        let mut canvas = vec![0u8; (W * luna_dialog::HEIGHT * 4) as usize];
        let mut state = State::new(Kind::CloseApps);
        state.waiting = vec!["Text Editor".to_owned()];
        paint_close_apps_with_palette(&mut canvas, &style, &state, true, 0xff00_78d7);
        state.hover = Some(Hit::Choice(0));
        state.focus = 0;
        paint_close_apps_with_palette(&mut canvas, &style, &state, false, 0xff00_78d7);
        assert!(
            canvas.chunks(4).any(|p| p == [0xd7, 0x78, 0x00, 0xff]),
            "accent color present on focused/hovered button"
        );
    }
}
