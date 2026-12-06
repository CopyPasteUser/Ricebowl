//! P0-4: ask every open window to close, the same as clicking its X, before a
//! Log Off / Turn Off / Restart. Programs with unsaved work then show their
//! own "Save changes?" prompt and stay open; nothing is signalled or killed
//! here. The state machine is pure (generic over the window identity, no
//! Wayland types) so it is unit-tested without a compositor:
//!
//! `Closing` (each window got `close`; a bounded grace period) -> `Asking`
//! (some refused or are still prompting: the waiting dialog is shown) ->
//! `Finished(reply)`. Cancel is possible in both phases; End Now only while
//! asking. Windows that close on their own at any time shrink the list, and
//! the last one closing finishes the session with `Closed`.
use std::time::{Duration, Instant};

/// How long windows get to close (or to show their own save prompt) before
/// the "Waiting for" dialog appears.
pub const GRACE: Duration = Duration::from_secs(6);
/// Longest name shown for one program.
pub const MAX_NAME: usize = 40;
/// Names listed in the dialog; the rest are summarised.
pub const MAX_LISTED: usize = 3;

/// What the requesting `ricebowl de power` helper is told.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Reply {
    /// Every window closed itself: nothing is left that could be lost.
    Closed,
    /// The owner chose End Now: the helper may now SIGTERM what is left.
    EndNow,
    /// The owner cancelled (or another request was already running): abort.
    Cancelled,
    /// This compositor offers no window list: the helper must not guess.
    Unavailable,
}

impl Reply {
    pub fn wire(self) -> &'static [u8] {
        match self {
            Self::Closed => b"closed",
            Self::EndNow => b"end-now",
            Self::Cancelled => b"cancelled",
            Self::Unavailable => b"unavailable",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Phase {
    Closing { deadline: Instant },
    Asking,
    Finished(Reply),
}

/// What the caller must do after one event.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Update {
    Unchanged,
    /// The grace period ended with windows still open: show the dialog.
    Ask,
    /// Asking, and the list of waiting programs changed: repaint.
    Redraw,
    Finished(Reply),
}

#[derive(Debug)]
pub struct Session<I> {
    open: Vec<(I, String)>,
    phase: Phase,
}

/// A short, single-line display name; never empty.
pub fn display_name(title: &str, app_id: &str) -> String {
    let raw = if title.trim().is_empty() {
        app_id
    } else {
        title
    };
    let clean: String = raw
        .chars()
        .filter(|c| !c.is_control())
        .take(MAX_NAME)
        .collect();
    let clean = clean.trim();
    if clean.is_empty() {
        crate::ui_language::t("Unnamed program").to_owned()
    } else {
        clean.to_owned()
    }
}

impl<I: PartialEq + Clone> Session<I> {
    /// Begin with the windows that were asked to close. No windows at all is
    /// already finished: there is nothing to wait for.
    pub fn start(windows: Vec<(I, String)>, now: Instant) -> Self {
        let phase = if windows.is_empty() {
            Phase::Finished(Reply::Closed)
        } else {
            Phase::Closing {
                deadline: now + GRACE,
            }
        };
        Self {
            open: windows,
            phase,
        }
    }

    pub fn phase(&self) -> Phase {
        self.phase
    }

    pub fn is_finished(&self) -> bool {
        matches!(self.phase, Phase::Finished(_))
    }

    /// The windows that must receive the close request.
    pub fn targets(&self) -> Vec<I> {
        self.open.iter().map(|(id, _)| id.clone()).collect()
    }

    pub fn deadline(&self) -> Option<Instant> {
        match self.phase {
            Phase::Closing { deadline } => Some(deadline),
            _ => None,
        }
    }

    /// Distinct names of the programs still open, in first-seen order.
    pub fn waiting_names(&self) -> Vec<String> {
        let mut names: Vec<String> = Vec::new();
        for (_, name) in &self.open {
            if !names.contains(name) {
                names.push(name.clone());
            }
        }
        names
    }

    /// A window went away (its client closed it, or exited).
    pub fn window_gone(&mut self, id: &I) -> Update {
        if self.is_finished() {
            return Update::Unchanged;
        }
        let before = self.open.len();
        self.open.retain(|(open, _)| open != id);
        if self.open.is_empty() {
            return self.finish(Reply::Closed);
        }
        if self.open.len() != before && self.phase == Phase::Asking {
            Update::Redraw
        } else {
            Update::Unchanged
        }
    }

    /// Time passed. The grace period ending with windows open starts asking.
    pub fn tick(&mut self, now: Instant) -> Update {
        match self.phase {
            Phase::Closing { deadline } if now >= deadline => {
                self.phase = Phase::Asking;
                Update::Ask
            }
            _ => Update::Unchanged,
        }
    }

    /// The owner chose End Now. Only meaningful while the dialog is shown:
    /// before that nothing may be ended, after that it is already decided.
    pub fn end_now(&mut self) -> Update {
        if self.phase == Phase::Asking {
            self.finish(Reply::EndNow)
        } else {
            Update::Unchanged
        }
    }

    /// Cancel (button, Escape, or a second request): abort the log off.
    pub fn cancel(&mut self) -> Update {
        if self.is_finished() {
            Update::Unchanged
        } else {
            self.finish(Reply::Cancelled)
        }
    }

    fn finish(&mut self, reply: Reply) -> Update {
        self.phase = Phase::Finished(reply);
        Update::Finished(reply)
    }
}

/// The dialog body: up to `MAX_LISTED` names, then "and N more".
pub fn dialog_lines(names: &[String]) -> Vec<String> {
    let mut lines: Vec<String> = names.iter().take(MAX_LISTED).cloned().collect();
    if names.len() > MAX_LISTED {
        lines.push(format!("and {} more", names.len() - MAX_LISTED));
    }
    lines
}

#[cfg(test)]
mod tests {
    use super::*;

    fn windows(names: &[&str]) -> Vec<(u32, String)> {
        names
            .iter()
            .enumerate()
            .map(|(index, name)| (index as u32, (*name).to_owned()))
            .collect()
    }

    #[test]
    fn no_windows_is_already_closed() {
        let session = Session::start(Vec::<(u32, String)>::new(), Instant::now());
        assert_eq!(session.phase(), Phase::Finished(Reply::Closed));
        assert!(session.targets().is_empty());
    }

    #[test]
    fn all_windows_closing_inside_the_grace_period_finishes_without_asking() {
        let now = Instant::now();
        let mut session = Session::start(windows(&["a", "b"]), now);
        assert_eq!(session.targets(), vec![0, 1]);
        assert_eq!(session.window_gone(&0), Update::Unchanged);
        assert_eq!(session.window_gone(&1), Update::Finished(Reply::Closed));
        // A late timer for a finished session changes nothing.
        assert_eq!(session.tick(now + GRACE * 2), Update::Unchanged);
        assert_eq!(session.end_now(), Update::Unchanged);
        assert_eq!(session.phase(), Phase::Finished(Reply::Closed));
    }

    #[test]
    fn one_window_that_refuses_makes_the_dialog_appear_after_the_grace_period() {
        let now = Instant::now();
        let mut session = Session::start(windows(&["Text Editor", "Terminal"]), now);
        assert_eq!(session.deadline(), Some(now + GRACE));
        assert_eq!(session.window_gone(&1), Update::Unchanged);
        // Not yet: the program may still be showing its own prompt.
        assert_eq!(
            session.tick(now + GRACE - Duration::from_millis(1)),
            Update::Unchanged
        );
        assert_eq!(session.tick(now + GRACE), Update::Ask);
        assert_eq!(session.phase(), Phase::Asking);
        assert_eq!(session.waiting_names(), vec!["Text Editor".to_owned()]);
        // Asking is announced once.
        assert_eq!(session.tick(now + GRACE * 3), Update::Unchanged);
        assert_eq!(session.deadline(), None);
    }

    #[test]
    fn the_owner_saving_and_closing_while_the_dialog_is_up_finishes_it() {
        let now = Instant::now();
        let mut session = Session::start(windows(&["Editor", "Notes", "Mail"]), now);
        assert_eq!(session.tick(now + GRACE), Update::Ask);
        assert_eq!(session.window_gone(&0), Update::Redraw);
        assert_eq!(session.window_gone(&7), Update::Unchanged);
        assert_eq!(session.window_gone(&1), Update::Redraw);
        assert_eq!(session.window_gone(&2), Update::Finished(Reply::Closed));
    }

    #[test]
    fn end_now_only_works_after_asking_and_never_before() {
        let now = Instant::now();
        let mut session = Session::start(windows(&["Editor"]), now);
        assert_eq!(session.end_now(), Update::Unchanged);
        assert_eq!(
            session.phase(),
            Phase::Closing {
                deadline: now + GRACE
            }
        );
        assert_eq!(session.tick(now + GRACE), Update::Ask);
        assert_eq!(session.end_now(), Update::Finished(Reply::EndNow));
        // Decided once: a following cancel or window event cannot flip it.
        assert_eq!(session.cancel(), Update::Unchanged);
        assert_eq!(session.window_gone(&0), Update::Unchanged);
        assert_eq!(session.phase(), Phase::Finished(Reply::EndNow));
    }

    #[test]
    fn cancel_aborts_in_either_phase_and_is_final() {
        let now = Instant::now();
        let mut early = Session::start(windows(&["Editor"]), now);
        assert_eq!(early.cancel(), Update::Finished(Reply::Cancelled));
        assert_eq!(early.tick(now + GRACE), Update::Unchanged);
        let mut asking = Session::start(windows(&["Editor"]), now);
        asking.tick(now + GRACE);
        assert_eq!(asking.cancel(), Update::Finished(Reply::Cancelled));
        assert_eq!(asking.end_now(), Update::Unchanged);
        assert_eq!(asking.window_gone(&0), Update::Unchanged);
        assert_eq!(asking.phase(), Phase::Finished(Reply::Cancelled));
    }

    #[test]
    fn names_are_deduplicated_cleaned_and_bounded() {
        let now = Instant::now();
        let session = Session::start(
            vec![
                (1, "Notes".to_owned()),
                (2, "Notes".to_owned()),
                (3, "Mail".to_owned()),
            ],
            now,
        );
        assert_eq!(session.waiting_names(), ["Notes", "Mail"]);
        assert_eq!(display_name("", "org.example.Editor"), "org.example.Editor");
        assert_eq!(display_name("  ", ""), "Unnamed program");
        assert_eq!(display_name("a\nb\u{1b}c", ""), "abc");
        assert_eq!(display_name(&"x".repeat(200), "").chars().count(), MAX_NAME);
        let many: Vec<String> = (0..6).map(|n| format!("p{n}")).collect();
        assert_eq!(dialog_lines(&many), ["p0", "p1", "p2", "and 3 more"]);
        assert_eq!(dialog_lines(&many[..2]), ["p0", "p1"]);
    }

    #[test]
    fn reply_wire_words_are_fixed() {
        assert_eq!(Reply::Closed.wire(), b"closed");
        assert_eq!(Reply::EndNow.wire(), b"end-now");
        assert_eq!(Reply::Cancelled.wire(), b"cancelled");
        assert_eq!(Reply::Unavailable.wire(), b"unavailable");
    }
}
