//! Native desktop shortcut context state, shared by pointer and keyboard input.
//! Actions are strictly allowlisted; recipes never inject commands into menus.
pub const WIDTH: u32 = 224;
pub const HEIGHT: u32 = 190;
const FIRST_ROW: u32 = 36;
const ROW_HEIGHT: u32 = 28;
pub const BACK_ROW: u32 = 150;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Action {
    Open,
    NextDisplay,
    AllDisplays,
    ResetPosition,
    Properties,
}

impl Action {
    pub const ALL: [Self; 5] = [
        Self::Open,
        Self::NextDisplay,
        Self::AllDisplays,
        Self::ResetPosition,
        Self::Properties,
    ];
    pub fn label(self) -> &'static str {
        match self {
            Self::Open => crate::ui_language::t("Open"),
            Self::NextDisplay => crate::ui_language::t("Next display"),
            Self::AllDisplays => crate::ui_language::t("All displays"),
            Self::ResetPosition => crate::ui_language::t("Reset position"),
            Self::Properties => crate::ui_language::t("Properties"),
        }
    }
    pub fn enabled(self, multi_output: bool, can_reset: bool) -> bool {
        match self {
            Self::NextDisplay => multi_output,
            Self::ResetPosition => can_reset,
            _ => true,
        }
    }
    pub fn index(self) -> usize {
        match self {
            Self::Open => 0,
            Self::NextDisplay => 1,
            Self::AllDisplays => 2,
            Self::ResetPosition => 3,
            Self::Properties => 4,
        }
    }
}

pub fn row(action: Action) -> u32 {
    FIRST_ROW + action.index() as u32 * ROW_HEIGHT
}

pub fn hit(x: f64, y: f64) -> Option<Action> {
    if !x.is_finite()
        || !y.is_finite()
        || x < 5.0
        || x >= f64::from(WIDTH - 5)
        || y < f64::from(FIRST_ROW)
        || y >= f64::from(FIRST_ROW + Action::ALL.len() as u32 * ROW_HEIGHT)
    {
        return None;
    }
    Action::ALL
        .get(((y as u32 - FIRST_ROW) / ROW_HEIGHT) as usize)
        .copied()
}

/// The read-only properties page only accepts a fixed, clearly visible Back
/// affordance; there is no hidden file operation or arbitrary action dispatch.
pub fn back_hit(x: f64, y: f64) -> bool {
    x.is_finite()
        && y.is_finite()
        && (5.0..f64::from(WIDTH - 5)).contains(&x)
        && (f64::from(BACK_ROW)..f64::from(BACK_ROW + ROW_HEIGHT)).contains(&y)
}

pub fn navigate(current: Action, delta: i32, multi_output: bool, can_reset: bool) -> Action {
    // Keep wraparound navigation safe for malformed/extreme input.
    let mut index = current.index() as i64;
    for _ in 0..Action::ALL.len() {
        index = (index + i64::from(delta)).rem_euclid(Action::ALL.len() as i64);
        let action = Action::ALL[index as usize];
        if action.enabled(multi_output, can_reset) {
            return action;
        }
    }
    current
}

/// Show only static metadata for an already validated desktop action. This is
/// NOT a filesystem stat and must not imply the target exists or is mounted.
pub fn details(action: &str) -> (&'static str, &'static str) {
    match action {
        "applications" => (
            crate::ui_language::t("Application"),
            crate::ui_language::t("App launcher"),
        ),
        "terminal" => (
            crate::ui_language::t("Application"),
            crate::ui_language::t("Terminal launcher"),
        ),
        "lock" => (
            crate::ui_language::t("System action"),
            crate::ui_language::t("Lock screen"),
        ),
        "trash" => (
            crate::ui_language::t("Virtual folder"),
            crate::ui_language::t("Trash via Gio"),
        ),
        "documents" => (
            crate::ui_language::t("User folder"),
            crate::ui_language::t("Documents via Gio"),
        ),
        "computer" => (
            crate::ui_language::t("Virtual folder"),
            crate::ui_language::t("Computer via Gio"),
        ),
        "network" => (
            crate::ui_language::t("Virtual folder"),
            crate::ui_language::t("Network via Gio"),
        ),
        _ => (
            crate::ui_language::t("Shortcut"),
            crate::ui_language::t("Supported action"),
        ),
    }
}

/// The Luna empty-desktop menu reuses the shortcut menu's five bounded rows.
/// Row N is the same slot, relabelled and mapped to a real desktop command.
/// Sort order inside the XP "Arrange Icons By" submenu.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ArrangeBy {
    Name,
    Size,
    Type,
    Modified,
}

impl ArrangeBy {
    pub const ALL: [Self; 4] = [Self::Name, Self::Size, Self::Type, Self::Modified];

    pub fn marked_label(self) -> &'static str {
        match self {
            Self::Name => crate::ui_language::t("&Name"),
            Self::Size => crate::ui_language::t("&Size"),
            Self::Type => crate::ui_language::t("&Type"),
            Self::Modified => crate::ui_language::t("&Modified"),
        }
    }
}

impl ArrangeBy {
    /// Stable on-disk name of the persisted choice.
    pub fn id(self) -> &'static str {
        match self {
            Self::Name => "name",
            Self::Size => "size",
            Self::Type => "type",
            Self::Modified => "modified",
        }
    }

    pub fn from_id(id: &str) -> Option<Self> {
        Self::ALL.into_iter().find(|order| order.id() == id)
    }
}

/// Live state shown by the empty-desktop menu: whether Paste has files to
/// paste and the check marks. Filled in by the caller when the menu opens.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RootFlags {
    pub paste: bool,
    pub auto_arrange: bool,
    pub icons_shown: bool,
    /// The last Arrange Icons By choice (drawn with a bullet).
    pub arranged_by: Option<ArrangeBy>,
}

impl Default for RootFlags {
    fn default() -> Self {
        Self {
            paste: false,
            auto_arrange: false,
            icons_shown: true,
            arranged_by: None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RootCommand {
    ArrangeBy(ArrangeBy),
    AutoArrange,
    ShowIcons,
    Paste,
    Refresh,
    NewFolder,
    NewTextDocument,
    Properties,
}

pub fn root_command(action: Action) -> RootCommand {
    match action {
        Action::Open => RootCommand::ArrangeBy(ArrangeBy::Name),
        Action::NextDisplay => RootCommand::Refresh,
        Action::AllDisplays => RootCommand::NewFolder,
        Action::ResetPosition => RootCommand::NewTextDocument,
        Action::Properties => RootCommand::Properties,
    }
}

pub fn root_label(action: Action) -> &'static str {
    match root_command(action) {
        RootCommand::ArrangeBy(_) => crate::ui_language::t("Arrange Icons By Name"),
        RootCommand::AutoArrange => crate::ui_language::t("Auto Arrange"),
        RootCommand::ShowIcons => crate::ui_language::t("Show Desktop Icons"),
        RootCommand::Paste => crate::ui_language::t("Paste"),
        RootCommand::Refresh => crate::ui_language::t("Refresh"),
        RootCommand::NewFolder => crate::ui_language::t("New Folder"),
        RootCommand::NewTextDocument => crate::ui_language::t("New Text Document"),
        RootCommand::Properties => crate::ui_language::t("Properties"),
    }
}

// ---------------------------------------------------------------------------
// Empty-desktop menu (P1-3): the XP structure, built from bounded slots plus
// the 4-way Arrange Icons By submenu and left/right flyout flipping. Row
// geometry/hit-testing/keyboard navigation are pure and unit-tested; the
// painter and the Wayland input glue only consume this model.
// ---------------------------------------------------------------------------

/// Width of the main column; the flyout sits to its right (or left near the right edge).
pub const ROOT_MENU_W: u32 = 184;
pub const ROOT_FLY_W: u32 = 152;
const ROOT_FLY_OVERLAP: u32 = 2;
/// The surface holds the menu and (when open) its flyout; input is clipped to
/// the visible rectangles with a wl_region, never the whole surface.
/// P2-4: both include the shared `xp_menu` drop shadow.
pub const ROOT_WIDTH: u32 = ROOT_MENU_W + ROOT_FLY_W - ROOT_FLY_OVERLAP + crate::xp_menu::SHADOW;
pub const ROOT_ROW_H: u32 = crate::xp_menu::ROW;
pub const ROOT_SEP_H: u32 = crate::xp_menu::SEPARATOR;
const ROOT_PAD: u32 = crate::xp_menu::PAD;
/// Height of the visible main column (the surface adds the shadow).
pub const ROOT_MENU_H: u32 = ROOT_PAD * 2 + ROOT_ROW_H * 5 + ROOT_SEP_H * 3;
/// The tallest flyout (Arrange Icons By) starts at the top row, so the
/// surface must hold whichever of the two is taller.
const ROOT_ARRANGE_H: u32 = ROOT_PAD * 2 + ROOT_ROW_H * 7 + ROOT_SEP_H * 2;
pub const ROOT_HEIGHT: u32 = (if ROOT_MENU_H > ROOT_ARRANGE_H {
    ROOT_MENU_H
} else {
    ROOT_ARRANGE_H
}) + crate::xp_menu::SHADOW;

/// A top-level row that opens a flyout instead of acting.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Parent {
    /// "Symbole anordnen nach ▸"
    Arrange,
    /// "Neu ▸"
    New,
}

/// Something that can hold the keyboard/pointer focus in the root menu.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Focus {
    Parent(Parent),
    Leaf(Action),
    Arrange(ArrangeBy),
    Paste,
    AutoArrange,
    ShowIcons,
}

impl Parent {
    pub fn label(self) -> &'static str {
        match self {
            Self::Arrange => crate::ui_language::t("Arrange Icons By"),
            Self::New => crate::ui_language::t("New"),
        }
    }
    /// Focus entries inside the flyout, in display order.
    pub fn entries(self) -> &'static [Focus] {
        match self {
            Self::Arrange => &[
                Focus::Arrange(ArrangeBy::Name),
                Focus::Arrange(ArrangeBy::Size),
                Focus::Arrange(ArrangeBy::Type),
                Focus::Arrange(ArrangeBy::Modified),
                Focus::AutoArrange,
                Focus::ShowIcons,
            ],
            Self::New => &[
                Focus::Leaf(Action::AllDisplays),
                Focus::Leaf(Action::ResetPosition),
            ],
        }
    }
    /// Separators drawn after these flyout entries (XP groups the sort
    /// orders, Auto Arrange and Show Desktop Icons).
    pub fn separators_after(self) -> &'static [usize] {
        match self {
            Self::Arrange => &[3, 4],
            Self::New => &[],
        }
    }
    /// Legacy bounded-slot view used by slot-coverage tests.
    pub fn items(self) -> &'static [Action] {
        match self {
            Self::Arrange => &[Action::Open],
            Self::New => &[Action::AllDisplays, Action::ResetPosition],
        }
    }
}

/// Top-level rows in display order; separators are drawn between groups.
pub const ROOT_TOP: [Focus; 5] = [
    Focus::Parent(Parent::Arrange),
    Focus::Leaf(Action::NextDisplay),
    Focus::Paste,
    Focus::Parent(Parent::New),
    Focus::Leaf(Action::Properties),
];

/// Separator after the top-level rows with these indices (Refresh, Paste, New).
pub const ROOT_SEPARATORS_AFTER: [usize; 3] = [1, 2, 3];

/// Flyout label with its XP mnemonic as `&` markup (P2-4).
pub fn marked_flyout_focus_label(focus: Focus) -> &'static str {
    match focus {
        Focus::Arrange(order) => order.marked_label(),
        Focus::Leaf(Action::AllDisplays) => crate::ui_language::t("&Folder"),
        Focus::Leaf(Action::ResetPosition) => crate::ui_language::t("&Text Document"),
        Focus::AutoArrange => crate::ui_language::t("Auto &Arrange"),
        Focus::ShowIcons => crate::ui_language::t("Show Desktop &Icons"),
        other => marked_top_label(other),
    }
}

/// Top-level label with its XP mnemonic as `&` markup (P2-4).
pub fn marked_top_label(focus: Focus) -> &'static str {
    match focus {
        Focus::Parent(Parent::Arrange) => crate::ui_language::t("Arrange &Icons By"),
        Focus::Parent(Parent::New) => crate::ui_language::t("Ne&w"),
        Focus::Paste => crate::ui_language::t("&Paste"),
        Focus::AutoArrange | Focus::ShowIcons => marked_flyout_focus_label(focus),
        Focus::Leaf(action) => match root_command(action) {
            RootCommand::Refresh => crate::ui_language::t("Refres&h"),
            RootCommand::Properties => crate::ui_language::t("P&roperties"),
            _ => top_label(focus),
        },
        Focus::Arrange(order) => order.marked_label(),
    }
}

/// Label of a top-level row.
pub fn top_label(focus: Focus) -> &'static str {
    match focus {
        Focus::Parent(parent) => parent.label(),
        Focus::Leaf(action) => root_label(action),
        Focus::Arrange(order) => order.marked_label(),
        Focus::Paste => crate::ui_language::t("Paste"),
        Focus::AutoArrange => crate::ui_language::t("Auto Arrange"),
        Focus::ShowIcons => crate::ui_language::t("Show Desktop Icons"),
    }
}

/// Top y of the top-level row `index`.
pub fn top_row_y(index: usize) -> u32 {
    let separators = ROOT_SEPARATORS_AFTER.iter().filter(|a| **a < index).count() as u32;
    ROOT_PAD + index as u32 * ROOT_ROW_H + separators * ROOT_SEP_H
}

pub fn separator_y(after: usize) -> u32 {
    top_row_y(after) + ROOT_ROW_H
}

fn parent_index(parent: Parent) -> usize {
    ROOT_TOP
        .iter()
        .position(|f| *f == Focus::Parent(parent))
        .unwrap_or(0)
}

/// Left x of the main menu column inside the surface (0 when flyout opens right,
/// shifted right when flyout opens left near the right screen edge).
pub fn main_column_x(flyout_left: bool) -> u32 {
    if flyout_left {
        ROOT_FLY_W - ROOT_FLY_OVERLAP
    } else {
        0
    }
}

/// Flyout rectangle `(x, y, w, h)` aligned with its parent row.
pub fn flyout_rect_for(parent: Parent, flyout_left: bool) -> (u32, u32, u32, u32) {
    let rows = parent.entries().len() as u32;
    let seps = parent.separators_after().len() as u32;
    let x = if flyout_left {
        0
    } else {
        ROOT_MENU_W - ROOT_FLY_OVERLAP
    };
    (
        x,
        top_row_y(parent_index(parent)).saturating_sub(ROOT_PAD),
        ROOT_FLY_W,
        ROOT_PAD * 2 + rows * ROOT_ROW_H + seps * ROOT_SEP_H,
    )
}

pub fn flyout_rect(parent: Parent) -> (u32, u32, u32, u32) {
    flyout_rect_for(parent, false)
}

/// Separators drawn above flyout entry `index`.
fn flyout_seps_above(parent: Parent, index: usize) -> u32 {
    parent
        .separators_after()
        .iter()
        .filter(|after| **after < index)
        .count() as u32
}

pub fn flyout_row_y(parent: Parent, index: usize) -> u32 {
    flyout_rect_for(parent, false).1
        + ROOT_PAD
        + index as u32 * ROOT_ROW_H
        + flyout_seps_above(parent, index) * ROOT_SEP_H
}

/// Top y of the separator after flyout entry `after`.
pub fn flyout_separator_y(parent: Parent, after: usize) -> u32 {
    flyout_row_y(parent, after) + ROOT_ROW_H
}

/// Rectangles that accept pointer input: the column, plus the open flyout.
pub fn root_input_rects_for(open: Option<Parent>, flyout_left: bool) -> Vec<(u32, u32, u32, u32)> {
    let mut rects = vec![(main_column_x(flyout_left), 0, ROOT_MENU_W, ROOT_MENU_H)];
    if let Some(parent) = open {
        rects.push(flyout_rect_for(parent, flyout_left));
    }
    rects
}

pub fn root_input_rects(open: Option<Parent>) -> Vec<(u32, u32, u32, u32)> {
    root_input_rects_for(open, false)
}

/// What is under the pointer. The flyout (when open) wins in the overlap.
pub fn root_hit_for(x: f64, y: f64, open: Option<Parent>, flyout_left: bool) -> Option<Focus> {
    if !x.is_finite() || !y.is_finite() || x < 0.0 || y < 0.0 {
        return None;
    }
    let (x, y) = (x as u32, y as u32);
    if let Some(parent) = open {
        let (fx, fy, fw, fh) = flyout_rect_for(parent, flyout_left);
        if x >= fx && x < fx + fw && y >= fy + ROOT_PAD && y < fy + fh - ROOT_PAD {
            return (0..parent.entries().len())
                .find(|i| {
                    (flyout_row_y(parent, *i)..flyout_row_y(parent, *i) + ROOT_ROW_H).contains(&y)
                })
                .map(|i| parent.entries()[i]);
        }
    }
    let mx = main_column_x(flyout_left);
    if x < mx || x >= mx + ROOT_MENU_W {
        return None;
    }
    (0..ROOT_TOP.len())
        .find(|i| (top_row_y(*i)..top_row_y(*i) + ROOT_ROW_H).contains(&y))
        .map(|i| ROOT_TOP[i])
}

pub fn root_hit(x: f64, y: f64, open: Option<Parent>) -> Option<Focus> {
    root_hit_for(x, y, open, false)
}

/// Keyboard/pointer state of the empty-desktop menu.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RootMenu {
    pub focus: Focus,
    /// Opened by the pointer and not touched yet: `focus` is not shown.
    pub fresh: bool,
    pub open: Option<Parent>,
    /// True when the menu was opened near the right screen edge so flyouts open
    /// to the left instead of pushing the whole menu far away from the pointer.
    pub flyout_left: bool,
    pub flags: RootFlags,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RootKey {
    Up,
    Down,
    Left,
    Right,
}

impl Default for RootMenu {
    fn default() -> Self {
        Self {
            focus: ROOT_TOP[0],
            fresh: false,
            open: None,
            flyout_left: false,
            flags: RootFlags::default(),
        }
    }
}

impl RootMenu {
    pub fn with_flyout_left(flyout_left: bool) -> Self {
        Self {
            flyout_left,
            ..Self::default()
        }
    }

    pub fn with_flags(mut self, flags: RootFlags) -> Self {
        self.flags = flags;
        self
    }

    /// The command a row runs, or `None` for a parent row or a disabled row
    /// (Paste without files on the clipboard).
    pub fn command_for(&self, focus: Focus) -> Option<RootCommand> {
        match focus {
            Focus::Leaf(action) => Some(root_command(action)),
            Focus::Arrange(order) => Some(RootCommand::ArrangeBy(order)),
            Focus::AutoArrange => Some(RootCommand::AutoArrange),
            Focus::ShowIcons => Some(RootCommand::ShowIcons),
            Focus::Paste => self.flags.paste.then_some(RootCommand::Paste),
            Focus::Parent(_) => None,
        }
    }

    pub fn row_enabled(&self, focus: Focus) -> bool {
        !matches!(focus, Focus::Paste) || self.flags.paste
    }

    /// Check mark / bullet state of a flyout row.
    pub fn row_checked(&self, focus: Focus) -> bool {
        match focus {
            Focus::AutoArrange => self.flags.auto_arrange,
            Focus::ShowIcons => self.flags.icons_shown,
            _ => false,
        }
    }

    pub fn row_bullet(&self, focus: Focus) -> bool {
        matches!(focus, Focus::Arrange(order) if self.flags.arranged_by == Some(order))
    }

    /// Pointer hover: a parent opens its flyout, a plain row closes it.
    pub fn hover(&mut self, hit: Focus) {
        self.focus = hit;
        match hit {
            Focus::Parent(parent) => self.open = Some(parent),
            Focus::Leaf(_)
            | Focus::Arrange(_)
            | Focus::Paste
            | Focus::AutoArrange
            | Focus::ShowIcons => {
                if !self.open.is_some_and(|p| p.entries().contains(&hit)) {
                    self.open = None;
                }
            }
        }
    }

    fn flyout_parent(&self) -> Option<Parent> {
        self.open.filter(|p| p.entries().contains(&self.focus))
    }

    pub fn key(&mut self, key: RootKey) {
        let (open_dir, close_dir) = if self.flyout_left {
            (RootKey::Left, RootKey::Right)
        } else {
            (RootKey::Right, RootKey::Left)
        };
        match (key, self.flyout_parent()) {
            (RootKey::Up | RootKey::Down, Some(parent)) => {
                let items = parent.entries();
                let at = items.iter().position(|i| *i == self.focus).unwrap_or(0);
                let step = if key == RootKey::Down {
                    1
                } else {
                    items.len() - 1
                };
                self.focus = items[(at + step) % items.len()];
            }
            (RootKey::Up | RootKey::Down, None) => {
                let at = ROOT_TOP.iter().position(|f| *f == self.focus).unwrap_or(0);
                let step = if key == RootKey::Down {
                    1
                } else {
                    ROOT_TOP.len() - 1
                };
                self.focus = ROOT_TOP[(at + step) % ROOT_TOP.len()];
                self.open = None;
            }
            (k, None) if k == open_dir => {
                if let Focus::Parent(parent) = self.focus {
                    self.open = Some(parent);
                    self.focus = parent.entries()[0];
                }
            }
            (k, Some(parent)) if k == close_dir => {
                self.focus = Focus::Parent(parent);
                self.open = None;
            }
            _ => {}
        }
    }

    /// Enter/Space on the focused row: a leaf/arrange runs, a parent opens its flyout.
    pub fn activate_command(&mut self) -> Option<RootCommand> {
        match self.focus {
            Focus::Parent(parent) => {
                self.open = Some(parent);
                self.focus = parent.entries()[0];
                None
            }
            focus => self.command_for(focus),
        }
    }

    /// Legacy action view used by existing unit tests.
    pub fn activate(&mut self) -> Option<Action> {
        match self.activate_command()? {
            RootCommand::ArrangeBy(_)
            | RootCommand::AutoArrange
            | RootCommand::ShowIcons
            | RootCommand::Paste => Some(Action::Open),
            RootCommand::Refresh => Some(Action::NextDisplay),
            RootCommand::NewFolder => Some(Action::AllDisplays),
            RootCommand::NewTextDocument => Some(Action::ResetPosition),
            RootCommand::Properties => Some(Action::Properties),
        }
    }

    /// A mnemonic letter in the visible level (flyout first): a leaf runs,
    /// a parent opens its flyout like Enter. Unknown letters do nothing.
    pub fn mnemonic_command(&mut self, key: char) -> Option<RootCommand> {
        if let Some(parent) = self.open {
            let items = parent.entries();
            let index = crate::xp_menu::find_mnemonic(
                items.iter().map(|f| marked_flyout_focus_label(*f)),
                key,
            )?;
            self.focus = items[index];
            return self.activate_command();
        }
        let index =
            crate::xp_menu::find_mnemonic(ROOT_TOP.iter().map(|f| marked_top_label(*f)), key)?;
        self.focus = ROOT_TOP[index];
        self.activate_command()
    }

    pub fn mnemonic(&mut self, key: char) -> Option<Action> {
        match self.mnemonic_command(key)? {
            RootCommand::ArrangeBy(_)
            | RootCommand::AutoArrange
            | RootCommand::ShowIcons
            | RootCommand::Paste => Some(Action::Open),
            RootCommand::Refresh => Some(Action::NextDisplay),
            RootCommand::NewFolder => Some(Action::AllDisplays),
            RootCommand::NewTextDocument => Some(Action::ResetPosition),
            RootCommand::Properties => Some(Action::Properties),
        }
    }

    /// Escape closes an open flyout first (true), the whole menu second.
    pub fn escape(&mut self) -> bool {
        match self.open.take() {
            Some(parent) => {
                self.focus = Focus::Parent(parent);
                true
            }
            None => false,
        }
    }
}

/// Top-left of the empty-desktop menu and whether flyouts should flip left.
/// When opened near the right screen edge, flips flyouts left so the main
/// column stays anchored near the pointer instead of jumping far left.
pub fn root_placement_for(
    pointer: (f64, f64),
    output: (u32, u32),
    panel: u32,
    top: bool,
) -> Option<(u32, u32, bool)> {
    if !pointer.0.is_finite() || !pointer.1.is_finite() {
        return None;
    }
    let (upper, lower) = if top { (panel, 0) } else { (0, panel) };
    let max_x = output.0.checked_sub(ROOT_WIDTH)?;
    let max_y = output.1.checked_sub(lower.saturating_add(ROOT_HEIGHT))?;
    if max_y < upper {
        return None;
    }
    let px = pointer.0.max(0.0) as u32;
    let fly_shift = ROOT_FLY_W - ROOT_FLY_OVERLAP;
    let flyout_left = px.saturating_add(ROOT_WIDTH) > output.0 && px >= fly_shift;
    let x = if flyout_left {
        px.saturating_sub(fly_shift).min(max_x)
    } else {
        px.min(max_x)
    };
    Some((
        x,
        (pointer.1.max(0.0) as u32).clamp(upper, max_y),
        flyout_left,
    ))
}

/// Top-left of the empty-desktop menu: at the pointer, shifted back inside the
/// work area so the menu *and* its flyout fit. None when the output is too small.
pub fn root_placement(
    pointer: (f64, f64),
    output: (u32, u32),
    panel: u32,
    top: bool,
) -> Option<(u32, u32)> {
    let (x, y, _) = root_placement_for(pointer, output, panel, top)?;
    Some((x, y))
}

#[cfg(test)]
mod root_menu_tests {
    use super::*;

    #[test]
    fn root_menu_maps_every_row_to_a_distinct_real_command() {
        let commands: Vec<_> = Action::ALL.iter().map(|a| root_command(*a)).collect();
        for (i, a) in commands.iter().enumerate() {
            for b in &commands[i + 1..] {
                assert_ne!(a, b);
            }
        }
        assert_eq!(root_label(Action::NextDisplay), "Refresh");
        assert_ne!(root_label(Action::Open), Action::Open.label());
    }

    #[test]
    fn root_menu_placement_stays_inside_the_work_area() {
        assert_eq!(
            root_placement((100.0, 100.0), (1024, 768), 30, false),
            Some((100, 100))
        );
        let (x, y) = root_placement((1020.0, 760.0), (1024, 768), 30, false).unwrap();
        assert!(x + ROOT_WIDTH <= 1024 && y + ROOT_HEIGHT <= 768 - 30);
        let (_, y) = root_placement((5.0, 2.0), (1024, 768), 30, true).unwrap();
        assert_eq!(y, 30);
        assert_eq!(
            root_placement((f64::NAN, 0.0), (1024, 768), 30, false),
            None
        );
        assert_eq!(root_placement((0.0, 0.0), (100, 100), 30, false), None);
    }

    #[test]
    fn xp_structure_has_two_submenus_two_separators_and_no_title() {
        let labels: Vec<_> = ROOT_TOP.iter().map(|f| top_label(*f)).collect();
        assert_eq!(
            labels,
            ["Arrange Icons By", "Refresh", "Paste", "New", "Properties"]
        );
        assert_eq!(ROOT_SEPARATORS_AFTER.len(), 3);
        // Rows start at the top padding: no title strip is reserved.
        assert_eq!(top_row_y(0), 3);
        assert_eq!(top_row_y(2), 3 + 2 * ROOT_ROW_H + ROOT_SEP_H);
        assert_eq!(
            top_row_y(4) + ROOT_ROW_H + 3,
            ROOT_MENU_H,
            "layout fills the menu body exactly"
        );
        // Every one of the five bounded slots is reachable exactly once.
        let mut slots: Vec<_> = ROOT_TOP
            .iter()
            .flat_map(|f| match f {
                Focus::Leaf(a) => vec![*a],
                Focus::Parent(p) => p.items().to_vec(),
                Focus::Arrange(_) | Focus::Paste | Focus::AutoArrange | Focus::ShowIcons => {
                    Vec::new()
                }
            })
            .collect();
        slots.sort_by_key(|a| a.index());
        assert_eq!(slots, Action::ALL);
        for parent in [Parent::Arrange, Parent::New] {
            let (x, y, w, h) = flyout_rect(parent);
            assert!(x + w <= ROOT_WIDTH && y + h <= ROOT_HEIGHT);
        }
    }

    #[test]
    fn xp_menu_shadow_and_mnemonics_open_flyouts_or_run_leaves() {
        assert!(ROOT_HEIGHT >= ROOT_MENU_H + crate::xp_menu::SHADOW);
        for parent in [Parent::Arrange, Parent::New] {
            let (x, y, w, h) = flyout_rect(parent);
            assert!(x + w + crate::xp_menu::SHADOW <= ROOT_WIDTH);
            assert!(y + h + crate::xp_menu::SHADOW <= ROOT_HEIGHT);
        }
        // Plain labels are the markup without '&'.
        for focus in ROOT_TOP {
            let (plain, index) = crate::xp_menu::split_mnemonic(marked_top_label(focus));
            assert_eq!(plain, top_label(focus));
            assert!(index.is_some());
        }
        let mut menu = RootMenu::default();
        assert_eq!(menu.mnemonic('h'), Some(Action::NextDisplay));
        let mut menu = RootMenu::default();
        assert_eq!(menu.mnemonic('W'), None);
        assert_eq!(menu.open, Some(Parent::New));
        assert_eq!(menu.mnemonic('t'), Some(Action::ResetPosition));
        let mut menu = RootMenu::default();
        assert_eq!(menu.mnemonic('q'), None);
        assert_eq!(menu, RootMenu::default());
    }

    #[test]
    fn xp_menu_rows_follow_state_paste_greyed_checks_and_flyout_layout() {
        let flyout: Vec<_> = Parent::Arrange
            .entries()
            .iter()
            .map(|f| marked_flyout_focus_label(*f))
            .collect();
        assert_eq!(
            flyout,
            [
                "&Name",
                "&Size",
                "&Type",
                "&Modified",
                "Auto &Arrange",
                "Show Desktop &Icons"
            ]
        );
        assert_eq!(Parent::Arrange.separators_after(), [3, 4]);
        // Separators push later rows down and never overlap hit areas.
        assert_eq!(
            flyout_row_y(Parent::Arrange, 4),
            flyout_row_y(Parent::Arrange, 3) + ROOT_ROW_H + ROOT_SEP_H
        );
        let (fx, _, _, fh) = flyout_rect(Parent::Arrange);
        assert!(fh + crate::xp_menu::SHADOW <= ROOT_HEIGHT);
        let x = f64::from(fx) + 20.0;
        for (index, entry) in Parent::Arrange.entries().iter().enumerate() {
            let y = f64::from(flyout_row_y(Parent::Arrange, index)) + 3.0;
            assert_eq!(root_hit(x, y, Some(Parent::Arrange)), Some(*entry));
        }
        let gap = f64::from(flyout_separator_y(Parent::Arrange, 3)) + 3.0;
        assert_eq!(root_hit(x, gap, Some(Parent::Arrange)), None);

        // Paste is greyed and inert without clipboard files, live with them.
        let mut menu = RootMenu::default();
        assert!(!menu.row_enabled(Focus::Paste));
        assert_eq!(menu.command_for(Focus::Paste), None);
        menu.focus = Focus::Paste;
        assert_eq!(menu.activate_command(), None);
        let mut menu = menu.with_flags(RootFlags {
            paste: true,
            ..RootFlags::default()
        });
        assert!(menu.row_enabled(Focus::Paste));
        assert_eq!(menu.activate_command(), Some(RootCommand::Paste));
        // Check marks and the sort bullet reflect the stored state.
        let flags = RootFlags {
            paste: false,
            auto_arrange: true,
            icons_shown: false,
            arranged_by: Some(ArrangeBy::Size),
        };
        let menu = RootMenu::default().with_flags(flags);
        assert!(menu.row_checked(Focus::AutoArrange));
        assert!(!menu.row_checked(Focus::ShowIcons));
        assert!(menu.row_bullet(Focus::Arrange(ArrangeBy::Size)));
        assert!(!menu.row_bullet(Focus::Arrange(ArrangeBy::Name)));
        assert_eq!(
            menu.command_for(Focus::AutoArrange),
            Some(RootCommand::AutoArrange)
        );
        assert_eq!(
            menu.command_for(Focus::ShowIcons),
            Some(RootCommand::ShowIcons)
        );
        // Keyboard: Down from Refresh reaches Paste, mnemonic P runs it only when live.
        let mut menu = RootMenu::default();
        menu.key(RootKey::Down);
        menu.key(RootKey::Down);
        assert_eq!(menu.focus, Focus::Paste);
        let mut menu = RootMenu::default().with_flags(RootFlags {
            paste: true,
            ..RootFlags::default()
        });
        assert_eq!(menu.mnemonic_command('p'), Some(RootCommand::Paste));
        assert_eq!(ArrangeBy::from_id("modified"), Some(ArrangeBy::Modified));
        assert_eq!(ArrangeBy::from_id("x"), None);
    }

    #[test]
    fn root_hit_prefers_the_flyout_and_ignores_transparent_area() {
        assert_eq!(root_hit(10.0, 5.0, None), Some(ROOT_TOP[0]));
        assert_eq!(root_hit(10.0, 60.0, None), Some(ROOT_TOP[2]));
        // Separator rows and the area right of the column are not targets.
        assert_eq!(root_hit(10.0, f64::from(separator_y(1)) + 2.0, None), None);
        assert_eq!(root_hit(f64::from(ROOT_MENU_W) + 20.0, 10.0, None), None);
        let (fx, fy, _, _) = flyout_rect(Parent::New);
        let inside = (f64::from(fx) + 30.0, f64::from(fy) + 8.0);
        assert_eq!(root_hit(inside.0, inside.1, None), None);
        assert_eq!(
            root_hit(inside.0, inside.1, Some(Parent::New)),
            Some(Focus::Leaf(Action::AllDisplays))
        );
        assert_eq!(root_hit(f64::NAN, 1.0, None), None);
        assert_eq!(root_input_rects(None).len(), 1);
        assert_eq!(root_input_rects(Some(Parent::New)).len(), 2);
    }

    #[test]
    fn root_keyboard_opens_navigates_and_closes_flyouts() {
        let mut menu = RootMenu::default();
        assert_eq!(menu.focus, Focus::Parent(Parent::Arrange));
        menu.key(RootKey::Down);
        assert_eq!(menu.focus, Focus::Leaf(Action::NextDisplay));
        menu.key(RootKey::Down);
        assert_eq!(menu.focus, Focus::Paste);
        menu.key(RootKey::Down);
        assert_eq!(menu.focus, Focus::Parent(Parent::New));
        menu.key(RootKey::Right);
        assert_eq!(menu.open, Some(Parent::New));
        assert_eq!(menu.focus, Focus::Leaf(Action::AllDisplays));
        menu.key(RootKey::Down);
        assert_eq!(menu.focus, Focus::Leaf(Action::ResetPosition));
        menu.key(RootKey::Down);
        assert_eq!(menu.focus, Focus::Leaf(Action::AllDisplays), "wraps");
        assert_eq!(menu.activate(), Some(Action::AllDisplays));
        menu.key(RootKey::Left);
        assert_eq!((menu.focus, menu.open), (Focus::Parent(Parent::New), None));
        // Enter on a parent opens it instead of acting.
        assert_eq!(menu.activate(), None);
        assert!(menu.escape());
        assert!(!menu.escape(), "second Escape closes the whole menu");
        menu.key(RootKey::Up);
        assert_eq!(menu.focus, Focus::Paste);
    }

    #[test]
    fn root_hover_opens_a_parent_and_plain_rows_close_it() {
        let mut menu = RootMenu::default();
        menu.hover(Focus::Parent(Parent::New));
        assert_eq!(menu.open, Some(Parent::New));
        menu.hover(Focus::Leaf(Action::ResetPosition));
        assert_eq!(
            menu.open,
            Some(Parent::New),
            "moving into the flyout keeps it"
        );
        menu.hover(Focus::Leaf(Action::Properties));
        assert_eq!(menu.open, None);
    }
}

/// Position in the chosen wl_output's logical coordinates, never outside its
/// work area; no global pointer coordinates or cross-output assumptions.
pub fn placement(
    icon: (u32, u32),
    pointer: (f64, f64),
    output: (u32, u32),
    panel_height: u32,
    top_panel: bool,
) -> Option<(u32, u32)> {
    if !pointer.0.is_finite()
        || !pointer.1.is_finite()
        || pointer.0 < 0.0
        || pointer.1 < 0.0
        || pointer.0 >= f64::from(crate::recipe::ICON_WIDTH)
        || pointer.1 >= f64::from(crate::recipe::ICON_HEIGHT)
    {
        return None;
    }
    let upper = if top_panel { panel_height } else { 0 };
    let bottom = if top_panel { 0 } else { panel_height };
    if output.0 < WIDTH || output.1 < HEIGHT.saturating_add(upper).saturating_add(bottom) {
        return None;
    }
    let x = icon
        .0
        .saturating_add(pointer.0.round() as u32)
        .min(output.0 - WIDTH);
    let y = icon
        .1
        .saturating_add(pointer.1.round() as u32)
        .clamp(upper, output.1 - HEIGHT - bottom);
    Some((x, y))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rows_disabled_navigation_and_back_are_bounded() {
        for action in Action::ALL {
            assert_eq!(hit(20.0, f64::from(row(action) + 14)), Some(action));
        }
        for (x, y) in [
            (-1.0, 46.0),
            (224.0, 46.0),
            (7.0, 35.0),
            (7.0, 190.0),
            (f64::NAN, 40.0),
            (50.0, f64::INFINITY),
        ] {
            assert_eq!(hit(x, y), None);
        }
        assert!(!Action::NextDisplay.enabled(false, true));
        assert!(!Action::ResetPosition.enabled(true, false));
        assert!(Action::Properties.enabled(false, false));
        assert_eq!(navigate(Action::Open, 1, false, false), Action::AllDisplays);
        assert_eq!(
            navigate(Action::AllDisplays, 1, false, false),
            Action::Properties
        );
        assert_eq!(
            navigate(Action::Properties, -1, false, true),
            Action::ResetPosition
        );
        assert_eq!(navigate(Action::Open, -1, true, true), Action::Properties);
        assert!(Action::ALL.contains(&navigate(Action::Open, i32::MAX, true, true)));
        assert!(Action::ALL.contains(&navigate(Action::Open, i32::MIN, true, true)));
        assert!(back_hit(20.0, f64::from(BACK_ROW + 12)));
        for (x, y) in [
            (2.0, 163.0),
            (224.0, 163.0),
            (20.0, 149.0),
            (20.0, 178.0),
            (f64::NAN, 160.0),
        ] {
            assert!(!back_hit(x, y));
        }
    }

    #[test]
    fn metadata_is_allowlisted_and_never_treated_as_file_attributes() {
        assert_eq!(details("trash"), ("Virtual folder", "Trash via Gio"));
        assert_eq!(details("network"), ("Virtual folder", "Network via Gio"));
        assert_eq!(details("terminal"), ("Application", "Terminal launcher"));
        assert_eq!(
            details("dangerous arbitrary shell string"),
            ("Shortcut", "Supported action")
        );
    }

    #[test]
    fn popup_stays_within_logical_output_and_clear_of_panel() {
        assert_eq!(
            placement((24, 400), (44.0, 35.0), (1366, 768), 40, false),
            Some((68, 435))
        );
        assert_eq!(
            placement((1000, 700), (100.0, 80.0), (1024, 768), 40, false),
            Some((800, 538))
        );
        assert_eq!(
            placement((0, 0), (2.0, 2.0), (224, 250), 40, true),
            Some((0, 40))
        );
        assert_eq!(placement((0, 0), (2.0, 2.0), (200, 250), 40, false), None);
        assert_eq!(placement((0, 0), (2.0, 2.0), (224, 200), 40, true), None);
        assert_eq!(
            placement((0, 0), (f64::NAN, 2.0), (1366, 768), 40, false),
            None
        );
        assert_eq!(placement((0, 0), (-1.0, 0.0), (1366, 768), 40, false), None);
    }
}

/// File-backed desktop actions are not recipe commands. This typed policy is
/// separate from the original seven virtual shortcuts and does not invoke a
/// process or mutate user files. The integration lane owns the UI/confirmation.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FileAction {
    Open,
    OpenInExplorer,
    Rename,
    MoveToTrash,
    Properties,
    // Complex file transfers belong to RiceField's own file-operation UX.
    Move,
    Copy,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FilePermission {
    Disabled,
    Ready,
    UserEdit,
    ExplicitConfirmation,
}

#[allow(dead_code)]
pub fn file_permission(
    action: FileAction,
    kind: crate::desktop_layout::inventory::Kind,
) -> FilePermission {
    use crate::desktop_layout::inventory::Kind;
    use FileAction::*;
    use FilePermission::*;
    match (action, kind) {
        (Properties, _) => Ready,
        (MoveToTrash, Kind::File | Kind::Directory | Kind::DesktopFile) => ExplicitConfirmation,
        (_, Kind::DesktopFile | Kind::Symlink) => Disabled,
        (Open | OpenInExplorer, Kind::File | Kind::Directory) => Ready,
        (Rename, Kind::File | Kind::Directory) => UserEdit,
        (Move | Copy, _) => Disabled,
    }
}

/// Activation describes a verified file intent, not an executable command.
/// The returned pathname is advisory; the caller must revalidate right before
/// Gio/RiceField handoff, especially if another process can change the Desktop.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FileOpenIntent {
    DefaultApplication(std::path::PathBuf),
    DirectoryInRiceField(std::path::PathBuf),
}

#[allow(dead_code)]
pub fn file_open_intent(
    snapshot: &crate::desktop_layout::inventory::Snapshot,
    desktop: &std::path::Path,
    entry: &crate::desktop_layout::inventory::Entry,
    explorer: bool,
) -> std::io::Result<FileOpenIntent> {
    use crate::desktop_layout::inventory::Kind;
    let action = if explorer {
        FileAction::OpenInExplorer
    } else {
        FileAction::Open
    };
    if file_permission(action, entry.kind) != FilePermission::Ready {
        return Err(std::io::Error::new(
            std::io::ErrorKind::PermissionDenied,
            "Desktop entry is not an executable file target",
        ));
    }
    // Reuse the descriptor-bound action validator; no second filesystem
    // security policy is permitted in the context-menu renderer.
    let mode = if explorer {
        crate::desktop_layout::actions::OpenMode::Explorer
    } else {
        crate::desktop_layout::actions::OpenMode::Default
    };
    let _plan = crate::desktop_layout::actions::prepare_open(snapshot, desktop, entry, mode)
        .map_err(crate::desktop_layout::actions::ActionError::into_io)?;
    let path = desktop.join(&entry.key.name);
    if explorer || entry.kind == Kind::Directory {
        let destination = if entry.kind == Kind::Directory {
            path
        } else {
            path.parent()
                .ok_or(std::io::ErrorKind::InvalidInput)?
                .to_path_buf()
        };
        Ok(FileOpenIntent::DirectoryInRiceField(destination))
    } else {
        Ok(FileOpenIntent::DefaultApplication(path))
    }
}

#[cfg(test)]
mod file_action_tests {
    use super::*;
    use crate::desktop_layout::inventory::{scan, Kind};
    use std::{
        env, fs,
        os::unix::fs::symlink,
        time::{SystemTime, UNIX_EPOCH},
    };

    #[test]
    fn typed_context_is_not_arbitrary_exec_or_destructive_without_confirmation() {
        assert_eq!(
            file_permission(FileAction::Open, Kind::File),
            FilePermission::Ready
        );
        assert_eq!(
            file_permission(FileAction::Open, Kind::Directory),
            FilePermission::Ready
        );
        assert_eq!(
            file_permission(FileAction::Rename, Kind::Directory),
            FilePermission::UserEdit
        );
        assert_eq!(
            file_permission(FileAction::MoveToTrash, Kind::File),
            FilePermission::ExplicitConfirmation
        );
        for kind in [Kind::DesktopFile, Kind::Symlink] {
            assert_eq!(
                file_permission(FileAction::Open, kind),
                FilePermission::Disabled
            );
            assert_eq!(
                file_permission(FileAction::OpenInExplorer, kind),
                FilePermission::Disabled
            );
            assert_eq!(
                file_permission(FileAction::Properties, kind),
                FilePermission::Ready
            );
        }
    }

    #[test]
    fn file_and_folder_intents_are_validated_and_stale_items_are_revoked() {
        let n = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("ricebowl-file-actions-{}-{n}", std::process::id()));
        fs::create_dir(&dir).unwrap();
        fs::write(dir.join("notes.txt"), b"text").unwrap();
        fs::create_dir(dir.join("Folder")).unwrap();
        fs::write(dir.join("untrusted.desktop"), b"Exec=sh -c bad").unwrap();
        symlink("notes.txt", dir.join("link")).unwrap();
        let snap = scan(&dir).unwrap();
        let file = snap
            .entries
            .iter()
            .find(|e| e.label == "notes.txt")
            .unwrap();
        let folder = snap.entries.iter().find(|e| e.label == "Folder").unwrap();
        let desktop = snap
            .entries
            .iter()
            .find(|e| e.kind == Kind::DesktopFile)
            .unwrap();
        let link = snap
            .entries
            .iter()
            .find(|e| e.kind == Kind::Symlink)
            .unwrap();
        assert_eq!(
            file_open_intent(&snap, &dir, file, false).unwrap(),
            FileOpenIntent::DefaultApplication(dir.join("notes.txt"))
        );
        assert_eq!(
            file_open_intent(&snap, &dir, file, true).unwrap(),
            FileOpenIntent::DirectoryInRiceField(dir.clone())
        );
        assert_eq!(
            file_open_intent(&snap, &dir, folder, false).unwrap(),
            FileOpenIntent::DirectoryInRiceField(dir.join("Folder"))
        );
        assert!(file_open_intent(&snap, &dir, desktop, false).is_err());
        assert!(file_open_intent(&snap, &dir, link, false).is_err());
        fs::remove_file(dir.join("notes.txt")).unwrap();
        assert!(file_open_intent(&snap, &dir, file, false).is_err());
        fs::remove_dir_all(dir).unwrap();
    }
}

/// The compositor translates actual seat-owned input into these intents.
/// This model does not generate key events or claim focus itself.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FileGesture {
    DoubleClick,
    Enter,
    F2,
    RightClick,
    Context(FileAction),
    Escape,
}

/// No filesystem mutation occurs during gesture resolution. A destructive
/// action must enter a separate confirmation state in the integration UI.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum FileUiIntent {
    Open(crate::desktop_layout::actions::OpenMode),
    ShowProperties,
    EditName,
    ShowContextMenu,
    ConfirmTrashDelegation,
    Cancelled,
    Disabled(&'static str),
}

#[derive(Debug)]
pub enum FileActionFeedback {
    Ready(FileUiIntent),
    Started(crate::desktop_layout::actions::Backend, u32),
    Renamed(crate::desktop_layout::actions::RenameReceipt),
    Failed(crate::desktop_layout::actions::ActionError),
    Cancelled,
    Disabled(&'static str),
}

/// One-file actions always require exactly one selected, visible file item.
/// Right-click may show a menu without starting any operation. Ctrl/Shift
/// multi-selection remains possible, but no implicit batch launch/delete.
#[allow(dead_code)]
pub fn file_gesture_intent(
    gesture: FileGesture,
    kind: crate::desktop_layout::inventory::Kind,
    selected_count: usize,
) -> FileUiIntent {
    use FileGesture::*;
    use FileUiIntent as Intent;
    let chosen = match gesture {
        Escape => return Intent::Cancelled,
        RightClick => return Intent::ShowContextMenu,
        DoubleClick | Enter => FileAction::Open,
        F2 => FileAction::Rename,
        Context(action) => action,
    };
    if selected_count != 1 {
        return Intent::Disabled("Select exactly one Desktop item");
    }
    match file_permission(chosen, kind) {
        FilePermission::Disabled => Intent::Disabled("Use RiceField for this item or operation"),
        FilePermission::Ready => match chosen {
            FileAction::Open => Intent::Open(crate::desktop_layout::actions::OpenMode::Default),
            FileAction::OpenInExplorer => {
                Intent::Open(crate::desktop_layout::actions::OpenMode::Explorer)
            }
            FileAction::Properties => Intent::ShowProperties,
            _ => Intent::Disabled("Unsupported file action"),
        },
        FilePermission::UserEdit => Intent::EditName,
        FilePermission::ExplicitConfirmation => Intent::ConfirmTrashDelegation,
    }
}

#[cfg(test)]
mod file_gesture_tests {
    use super::*;
    use crate::desktop_layout::{actions::OpenMode, inventory::Kind};

    #[test]
    fn direct_input_is_pure_and_requires_exactly_one_selected_file() {
        assert_eq!(
            file_gesture_intent(FileGesture::DoubleClick, Kind::File, 1),
            FileUiIntent::Open(OpenMode::Default)
        );
        assert_eq!(
            file_gesture_intent(FileGesture::Enter, Kind::Directory, 1),
            FileUiIntent::Open(OpenMode::Default)
        );
        assert_eq!(
            file_gesture_intent(FileGesture::F2, Kind::File, 1),
            FileUiIntent::EditName
        );
        assert_eq!(
            file_gesture_intent(FileGesture::RightClick, Kind::File, 3),
            FileUiIntent::ShowContextMenu
        );
        for count in [0, 2, 96] {
            assert!(matches!(
                file_gesture_intent(FileGesture::Enter, Kind::File, count),
                FileUiIntent::Disabled(_)
            ));
            assert!(matches!(
                file_gesture_intent(FileGesture::F2, Kind::Directory, count),
                FileUiIntent::Disabled(_)
            ));
        }
    }

    #[test]
    fn no_implicit_execute_trash_or_batch_operation() {
        assert_eq!(
            file_gesture_intent(
                FileGesture::Context(FileAction::Properties),
                Kind::Symlink,
                1
            ),
            FileUiIntent::ShowProperties
        );
        for kind in [Kind::DesktopFile, Kind::Symlink] {
            for gesture in [
                FileGesture::DoubleClick,
                FileGesture::Enter,
                FileGesture::F2,
            ] {
                assert!(matches!(
                    file_gesture_intent(gesture, kind, 1),
                    FileUiIntent::Disabled(_)
                ));
            }
        }
        assert_eq!(
            file_gesture_intent(FileGesture::Context(FileAction::MoveToTrash), Kind::File, 1),
            FileUiIntent::ConfirmTrashDelegation
        );
        for action in [FileAction::Move, FileAction::Copy] {
            assert!(matches!(
                file_gesture_intent(FileGesture::Context(action), Kind::File, 1),
                FileUiIntent::Disabled(_)
            ));
        }
        assert_eq!(
            file_gesture_intent(FileGesture::Escape, Kind::File, 1),
            FileUiIntent::Cancelled
        );
    }
}
