//! XP Luna taskbar tooltips (Start button, Quick Launch, Task buttons,
//! Tray icons, Clock). Pure policy only: which panel target has a tooltip,
//! its text and its geometry. The shell shows one on a one-shot calloop timer
//! (no polling) and drops it on leave or click.

use crate::recipe::{Hit, Widget};
use crate::ui_language::Language;
use chrono::NaiveDate;
use std::time::Duration;

/// Hover time before a tooltip appears.
pub const DELAY: Duration = Duration::from_millis(500);
pub const HEIGHT: u32 = 22;
pub const PAD_X: u32 = 6;
pub const MAX_TEXT: usize = 64;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Target {
    Start,
    Clock,
    Action(u8),
    Task(usize),
    Status(Widget),
    Tray(usize),
}

pub fn target(hit: Option<Hit>) -> Option<Target> {
    match hit? {
        Hit::Launcher => Some(Target::Start),
        Hit::Clock => Some(Target::Clock),
        Hit::Action(index) => Some(Target::Action(index)),
        Hit::Task(index) => Some(Target::Task(index)),
        Hit::Status(widget) => Some(Target::Status(widget)),
        Hit::Tray(slot) => Some(Target::Tray(slot)),
        Hit::Search | Hit::TaskView | Hit::PreviousTasks | Hit::NextTasks => None,
    }
}

pub fn clamp_text(raw: &str) -> String {
    raw.chars().take(MAX_TEXT).collect()
}

/// "Monday, November 30, 2026" / "Montag, 30. November 2026": the shell's
/// UI language, from the fixed `ui_language` month/day table.
pub fn clock_text(language: Language, date: NaiveDate) -> String {
    language.long_date(date)
}

pub fn text(target: Target, today: NaiveDate) -> String {
    text_in(crate::ui_language::session(), target, today)
}

pub fn text_in(language: Language, target: Target, today: NaiveDate) -> String {
    let raw = match target {
        Target::Start => language.tr("Click here to begin").to_owned(),
        Target::Clock => clock_text(language, today),
        Target::Action(_) => String::new(),
        Target::Task(_) => String::new(),
        Target::Status(widget) => match widget {
            Widget::Audio => language.tr("Volume").to_owned(),
            Widget::Network => language.tr("Wireless Network Connection").to_owned(),
            Widget::Bluetooth => language.tr("Bluetooth").to_owned(),
            Widget::Battery => language.tr("Battery").to_owned(),
            Widget::Keyboard => language.tr("Keyboard layout").to_owned(),
            Widget::Notifications => language.tr("Notifications").to_owned(),
            _ => String::new(),
        },
        Target::Tray(_) => String::new(),
    };
    clamp_text(&raw)
}

/// Surface width for a measured text width, bounded to the output.
pub fn width(text_width: u32, output_width: u32) -> u32 {
    (text_width + PAD_X * 2 + 2).clamp(24, output_width.max(24))
}

/// Left margin: centered on the pointer, kept inside the output.
pub fn placement_x(pointer_x: f64, width: u32, output_width: u32) -> Option<u32> {
    if !pointer_x.is_finite() || pointer_x < 0.0 || width > output_width {
        return None;
    }
    let left = (pointer_x.round() as i64 - i64::from(width) / 2).max(0) as u32;
    Some(left.min(output_width - width))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn start_clock_actions_tasks_and_tray_have_targets() {
        assert_eq!(target(Some(Hit::Launcher)), Some(Target::Start));
        assert_eq!(target(Some(Hit::Clock)), Some(Target::Clock));
        assert_eq!(target(Some(Hit::Action(0))), Some(Target::Action(0)));
        assert_eq!(target(Some(Hit::Task(2))), Some(Target::Task(2)));
        assert_eq!(
            target(Some(Hit::Status(Widget::Audio))),
            Some(Target::Status(Widget::Audio))
        );
        assert_eq!(target(Some(Hit::Tray(1))), Some(Target::Tray(1)));
        assert_eq!(target(Some(Hit::PreviousTasks)), None);
        assert_eq!(target(None), None);
    }

    #[test]
    fn clock_tooltip_shows_the_full_date() {
        let day = NaiveDate::from_ymd_opt(2026, 11, 30).unwrap();
        assert_eq!(text(Target::Clock, day), "Monday, November 30, 2026");
        let day = NaiveDate::from_ymd_opt(2027, 3, 5).unwrap();
        assert_eq!(text(Target::Clock, day), "Friday, March 5, 2027");
        assert_eq!(text(Target::Start, day), "Click here to begin");
    }

    #[test]
    fn placement_is_centered_and_clamped() {
        assert_eq!(placement_x(500.0, 100, 1024), Some(450));
        assert_eq!(placement_x(10.0, 100, 1024), Some(0));
        assert_eq!(placement_x(1020.0, 100, 1024), Some(924));
        assert_eq!(placement_x(f64::NAN, 100, 1024), None);
        assert_eq!(placement_x(5.0, 2000, 1024), None);
        assert_eq!(width(80, 1024), 94);
        assert_eq!(width(5000, 300), 300);
    }
}
