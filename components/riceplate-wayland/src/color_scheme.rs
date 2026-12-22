//! System color-scheme preference (`org.gnome.desktop.interface color-scheme`)
//! plus owner-private manual override
//! (`~/.config/ricebowl/meridian-appearance.json`).
//!
//! Only activated for recipes that declare a schema v14 `"theme"` block.
//! The preference is read with `gsettings`: it is the value the GTK portal
//! backend hands out as `org.freedesktop.appearance color-scheme`, and asking
//! the portal would start its services (~25 MiB PSS) at login for this alone.
//! The portal is asked only where `gsettings` cannot answer.
//! Zero polling: the initial state is read once with a bounded timeout,
//! runtime changes arrive through an event-driven `gsettings monitor` (or
//! `gdbus monitor`) child process that wakes the calloop event loop,
//! and manual override edits arrive through the existing inotify watch.

use std::{
    env,
    fs::{self, OpenOptions},
    io::{self, BufRead, BufReader, Read, Write},
    os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::OnceLock,
    thread,
};

use serde::Deserialize;

use crate::recipe::{ColorScheme, ThemeMode};

const MAX_PREFS_BYTES: u64 = 1024;
const PORTAL_TIMEOUT_MS: u64 = 1500;
const PORTAL_DEST: &str = "org.freedesktop.portal.Desktop";
const PORTAL_PATH: &str = "/org/freedesktop/portal/desktop";
const PORTAL_IFACE: &str = "org.freedesktop.portal.Settings";
const APPEARANCE_NS: &str = "org.freedesktop.appearance";
const COLOR_SCHEME_KEY: &str = "color-scheme";
const DESKTOP_SCHEMA: &str = "org.gnome.desktop.interface";

#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct AppearanceOverride {
    pub mode: Option<ThemeMode>,
    pub accent: Option<u32>,
    /// `mode: "auto"`: dark between two local times. `mode` is `None` then.
    pub auto: Option<AutoSchedule>,
    /// Settings > Appearance "Reduce motion" (absent = off).
    pub reduce_motion: Option<bool>,
    /// Settings > Appearance "Reduce transparency" (absent = off).
    pub reduce_transparency: Option<bool>,
    /// Documented session-setup opt-outs. The shell only keeps them when it rewrites the file.
    pub cursor_theme: Option<bool>,
    pub app_font_inter: Option<bool>,
}

impl AppearanceOverride {
    pub fn reduce_motion(&self) -> bool {
        self.reduce_motion.unwrap_or(false)
    }

    pub fn reduce_transparency(&self) -> bool {
        self.reduce_transparency.unwrap_or(false)
    }
}

/// Fixed daily dark-mode window in minutes since local midnight (wraps past midnight).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct AutoSchedule {
    pub dark_from: u16,
    pub dark_to: u16,
}

impl AutoSchedule {
    pub fn parse_time(value: &str) -> Option<u16> {
        let (hours, minutes) = value.split_once(':')?;
        if hours.len() != 2 || minutes.len() != 2 {
            return None;
        }
        let (hours, minutes): (u16, u16) = (hours.parse().ok()?, minutes.parse().ok()?);
        (hours < 24 && minutes < 60).then_some(hours * 60 + minutes)
    }

    /// `None` when the two times are equal (no window) or either is malformed.
    pub fn parse(from: &str, to: &str) -> Option<Self> {
        let (dark_from, dark_to) = (Self::parse_time(from)?, Self::parse_time(to)?);
        (dark_from != dark_to).then_some(Self { dark_from, dark_to })
    }

    pub fn scheme_at(&self, minute: u16) -> ColorScheme {
        let dark = if self.dark_from < self.dark_to {
            (self.dark_from..self.dark_to).contains(&minute)
        } else {
            minute >= self.dark_from || minute < self.dark_to
        };
        if dark {
            ColorScheme::Dark
        } else {
            ColorScheme::Light
        }
    }

    /// Seconds from `now_secs` (since local midnight) to the next switch, at least 1.
    pub fn seconds_until_change(&self, now_secs: u32) -> u32 {
        let current = self.scheme_at((now_secs / 60) as u16);
        let next = match current {
            ColorScheme::Dark => self.dark_to,
            ColorScheme::Light => self.dark_from,
        };
        let target = u32::from(next) * 60;
        let wait = if target > now_secs {
            target - now_secs
        } else {
            target + 86_400 - now_secs
        };
        wait.max(1)
    }

    pub fn now_secs() -> u32 {
        use chrono::Timelike;
        chrono::Local::now().time().num_seconds_from_midnight()
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct SavedAppearance {
    version: u8,
    mode: String,
    #[serde(default)]
    accent: Option<String>,
    #[serde(default)]
    auto_from: Option<String>,
    #[serde(default)]
    auto_to: Option<String>,
    #[serde(default)]
    reduce_motion: Option<bool>,
    #[serde(default)]
    reduce_transparency: Option<bool>,
    #[serde(default)]
    cursor_theme: Option<bool>,
    #[serde(default)]
    app_font_inter: Option<bool>,
}

fn parse_hex_color(value: &str) -> Option<u32> {
    let bytes = value.as_bytes();
    if bytes.len() != 7 || bytes[0] != b'#' {
        return None;
    }
    let rgb = u32::from_str_radix(&value[1..], 16).ok()?;
    Some(0xff00_0000 | rgb)
}

fn parse_override(data: &[u8]) -> Option<AppearanceOverride> {
    let saved: SavedAppearance = serde_json::from_slice(data).ok()?;
    if saved.version != 1 {
        return None;
    }
    let accent = match saved.accent.as_deref() {
        Some(raw) => Some(parse_hex_color(raw)?),
        None => None,
    };
    if saved.mode == "auto" {
        let auto = AutoSchedule::parse(
            saved.auto_from.as_deref().unwrap_or("19:00"),
            saved.auto_to.as_deref().unwrap_or("07:00"),
        )?;
        return Some(AppearanceOverride {
            mode: None,
            accent,
            auto: Some(auto),
            reduce_motion: saved.reduce_motion,
            reduce_transparency: saved.reduce_transparency,
            cursor_theme: saved.cursor_theme,
            app_font_inter: saved.app_font_inter,
        });
    }
    let mode = ThemeMode::parse(&saved.mode)?;
    Some(AppearanceOverride {
        mode: Some(mode),
        accent,
        auto: None,
        reduce_motion: saved.reduce_motion,
        reduce_transparency: saved.reduce_transparency,
        cursor_theme: saved.cursor_theme,
        app_font_inter: saved.app_font_inter,
    })
}

fn override_path() -> Option<PathBuf> {
    let root = env::var_os("XDG_CONFIG_HOME")
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".config")))?;
    root.is_absolute()
        .then(|| root.join("ricebowl/meridian-appearance.json"))
}

fn read_override_at(path: &Path) -> io::Result<Option<AppearanceOverride>> {
    let Some(directory) = path.parent() else {
        return Ok(None);
    };
    let parent = fs::symlink_metadata(directory)?;
    let uid = unsafe { libc::geteuid() };
    if !parent.is_dir() || parent.uid() != uid || parent.permissions().mode() & 0o022 != 0 {
        return Ok(None);
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC)
        .open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file()
        || meta.uid() != uid
        || meta.permissions().mode() & 0o077 != 0
        || meta.len() > MAX_PREFS_BYTES
    {
        return Ok(None);
    }
    let mut content = Vec::with_capacity(meta.len() as usize);
    file.take(MAX_PREFS_BYTES + 1).read_to_end(&mut content)?;
    if content.len() as u64 > MAX_PREFS_BYTES {
        return Ok(None);
    }
    Ok(parse_override(&content))
}

/// Read the owner-private appearance override (`meridian-appearance.json`).
/// Invalid or missing files degrade honestly to default (follow recipe/portal).
pub fn load_override() -> AppearanceOverride {
    let Some(path) = override_path() else {
        return AppearanceOverride::default();
    };
    match read_override_at(&path) {
        Ok(Some(value)) => value,
        Ok(None) => AppearanceOverride::default(),
        Err(error) if error.kind() == io::ErrorKind::NotFound => AppearanceOverride::default(),
        Err(error) => {
            eprintln!("RicePlate: Meridian appearance override ignored: {error}");
            AppearanceOverride::default()
        }
    }
}

/// Atomically persist the owner-private `meridian-appearance.json` override
/// (`0o700` dir, `0o600` temp + `O_NOFOLLOW` + rename), preserving `accent`.
pub fn save_override(mode: ThemeMode, accent: Option<u32>) -> io::Result<()> {
    let path = override_path()
        .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "missing config dir"))?;
    save_override_at(&path, mode, accent)
}

pub fn save_override_at(path: &Path, mode: ThemeMode, accent: Option<u32>) -> io::Result<()> {
    let parent = path
        .parent()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "missing parent dir"))?;
    fs::DirBuilder::new()
        .recursive(true)
        .mode(0o700)
        .create(parent)?;
    let tmp = parent.join(".meridian-appearance.json.tmp");
    let _ = fs::remove_file(&tmp);
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&tmp)?;
    let mode_str = match mode {
        ThemeMode::Light => "light",
        ThemeMode::Dark => "dark",
        ThemeMode::System => "system",
    };
    // Keep the other owner choices stored in the same file (Reduce motion/transparency and the
    // two session opt-outs); a file that cannot be read safely simply starts from defaults.
    let kept = read_override_at(path).ok().flatten().unwrap_or_default();
    let mut map = serde_json::Map::new();
    map.insert("version".into(), 1.into());
    map.insert("mode".into(), mode_str.into());
    if let Some(rgb) = accent {
        map.insert(
            "accent".into(),
            format!("#{:06x}", rgb & 0x00ff_ffff).into(),
        );
    }
    for (key, value) in [
        ("reduce_motion", kept.reduce_motion),
        ("reduce_transparency", kept.reduce_transparency),
        ("cursor_theme", kept.cursor_theme),
        ("app_font_inter", kept.app_font_inter),
    ] {
        if let Some(value) = value {
            map.insert(key.into(), value.into());
        }
    }
    let body = format!("{}\n", serde_json::Value::Object(map));
    file.write_all(body.as_bytes())?;
    file.sync_all()?;
    fs::rename(&tmp, path)
}

/// Convert XDG Desktop Portal `org.freedesktop.appearance color-scheme` uint32:
/// `0` = No preference (Light), `1` = Prefer dark (Dark), `2` = Prefer light (Light).
pub fn portal_value_to_scheme(value: u32) -> Option<ColorScheme> {
    match value {
        0 | 2 => Some(ColorScheme::Light),
        1 => Some(ColorScheme::Dark),
        _ => None,
    }
}

/// Parse `busctl --user --json=short call ... Settings Read ...` JSON output.
/// Example: `{"type":"v","data":[{"type":"v","data":{"type":"u","data":1}}]}`
/// or `{"type":"v","data":[{"type":"u","data":1}]}`.
pub fn parse_busctl_read(output: &str) -> Option<ColorScheme> {
    let value: serde_json::Value = serde_json::from_str(output.trim()).ok()?;
    fn extract_u32(node: &serde_json::Value, depth: u8) -> Option<u32> {
        if depth > 6 {
            return None;
        }
        if let Some(num) = node.as_u64() {
            return u32::try_from(num).ok();
        }
        if let Some(arr) = node.as_array() {
            for item in arr {
                if let Some(found) = extract_u32(item, depth + 1) {
                    return Some(found);
                }
            }
        }
        if let Some(obj) = node.as_object() {
            if let Some(inner) = obj.get("data") {
                return extract_u32(inner, depth + 1);
            }
        }
        None
    }
    extract_u32(&value, 0).and_then(portal_value_to_scheme)
}

/// Parse `gdbus call --session ... Settings.Read ...` or `gdbus monitor` line.
/// Examples:
/// - `(<<uint32 1>>,)`
/// - `/org/freedesktop/portal/desktop: org.freedesktop.portal.Settings.SettingChanged ('org.freedesktop.appearance', 'color-scheme', <uint32 1>)`
pub fn parse_gdbus_value(output: &str) -> Option<ColorScheme> {
    let marker = "uint32 ";
    let idx = output.find(marker)?;
    let rest = &output[idx + marker.len()..];
    let digits: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
    let num: u32 = digits.parse().ok()?;
    portal_value_to_scheme(num)
}

pub fn parse_gdbus_signal_line(line: &str) -> Option<ColorScheme> {
    if !line.contains("SettingChanged")
        || !line.contains(APPEARANCE_NS)
        || !line.contains(COLOR_SCHEME_KEY)
    {
        return None;
    }
    parse_gdbus_value(line)
}

/// Parse a `gsettings get` answer (`'prefer-dark'`) or a `gsettings monitor`
/// line (`color-scheme: 'prefer-dark'`). `default` means "no preference",
/// which the portal reports as 0 and RiceBowl shows as light.
pub fn parse_gsettings_line(line: &str) -> Option<ColorScheme> {
    let line = line.trim();
    let value = match line.split_once(": ") {
        Some((COLOR_SCHEME_KEY, value)) => value,
        Some(_) => return None,
        None => line,
    };
    match value.trim() {
        "'prefer-dark'" => Some(ColorScheme::Dark),
        "'prefer-light'" | "'default'" => Some(ColorScheme::Light),
        _ => None,
    }
}

/// True if `profile` is the session's own dconf profile. It pins the scheme
/// the shell has already resolved, so reading through it would answer the
/// question with the question.
fn is_session_profile(profile: Option<&Path>, session_config: Option<&Path>) -> bool {
    match (profile, session_config) {
        (Some(profile), Some(config)) => {
            !config.as_os_str().is_empty() && profile.starts_with(config)
        }
        _ => false,
    }
}

/// `gsettings` reading the user's own database instead of the session's.
fn gsettings(verb: &str) -> Command {
    let mut command = Command::new("gsettings");
    command.args([verb, DESKTOP_SCHEMA, COLOR_SCHEME_KEY]);
    let var = |name| env::var_os(name).map(PathBuf::from);
    if is_session_profile(
        var("DCONF_PROFILE").as_deref(),
        var("RICEBOWL_DE_SESSION_CONFIG").as_deref(),
    ) {
        command.env_remove("DCONF_PROFILE");
    }
    command
}

fn read_desktop_scheme() -> Option<ColorScheme> {
    match crate::system_status::run_bounded(&mut gsettings("get"), 128, PORTAL_TIMEOUT_MS) {
        Some((true, out)) => parse_gsettings_line(&out),
        _ => None,
    }
}

/// Whether `gsettings` can answer on this machine; decided by the first read.
static GSETTINGS_ANSWERS: OnceLock<bool> = OnceLock::new();

/// The desktop's light/dark preference, read once with a bounded timeout.
pub fn query_system_scheme() -> Option<ColorScheme> {
    let scheme = read_desktop_scheme();
    if *GSETTINGS_ANSWERS.get_or_init(|| scheme.is_some()) {
        return scheme;
    }
    query_portal_scheme()
}

/// Read the current `org.freedesktop.appearance color-scheme` from the session
/// portal once, with a bounded timeout. Returns `None` if no session bus or
/// portal is running.
fn query_portal_scheme() -> Option<ColorScheme> {
    env::var_os("DBUS_SESSION_BUS_ADDRESS")?;
    if let Some((true, out)) = crate::system_status::spawn_bounded_with(
        "busctl",
        &[
            "--user",
            "--json=short",
            "call",
            PORTAL_DEST,
            PORTAL_PATH,
            PORTAL_IFACE,
            "Read",
            "ss",
            APPEARANCE_NS,
            COLOR_SCHEME_KEY,
        ],
        true,
        512,
        PORTAL_TIMEOUT_MS,
    ) {
        if let Some(scheme) = parse_busctl_read(&out) {
            return Some(scheme);
        }
    }
    if let Some((true, out)) = crate::system_status::spawn_bounded_with(
        "gdbus",
        &[
            "call",
            "--session",
            "--dest",
            PORTAL_DEST,
            "--object-path",
            PORTAL_PATH,
            "--method",
            "org.freedesktop.portal.Settings.Read",
            APPEARANCE_NS,
            COLOR_SCHEME_KEY,
        ],
        true,
        512,
        PORTAL_TIMEOUT_MS,
    ) {
        return parse_gdbus_value(&out);
    }
    None
}

/// True only when the effective theme mode depends on the system preference.
/// Fixed Light/Dark and timed Auto modes need neither the read nor the monitor.
pub fn follows_system(recipe_mode: ThemeMode, prefs: &AppearanceOverride) -> bool {
    prefs.auto.is_none() && prefs.mode.unwrap_or(recipe_mode) == ThemeMode::System
}

/// Resolve the active `ColorScheme` from recipe default, manual override, and
/// live portal preference:
/// - An explicit manual override (`Light` / `Dark`) always wins.
/// - Manual override `System` follows the portal (defaulting to `Light`).
/// - With no manual override, follow `recipe_mode`: `Light` / `Dark` is fixed,
///   `System` follows the portal (defaulting to `Light`).
pub fn resolve_scheme(
    recipe_mode: ThemeMode,
    override_mode: Option<ThemeMode>,
    portal_scheme: Option<ColorScheme>,
) -> ColorScheme {
    let effective_mode = override_mode.unwrap_or(recipe_mode);
    match effective_mode {
        ThemeMode::Light => ColorScheme::Light,
        ThemeMode::Dark => ColorScheme::Dark,
        ThemeMode::System => portal_scheme.unwrap_or(ColorScheme::Light),
    }
}

/// Resolve with the saved appearance file. The second value is, for the `auto`
/// mode only, how many seconds until the scheme must be resolved again: the next
/// switch, re-checked at least once a minute because the monotonic clock stands
/// still while the machine is suspended.
pub fn resolve_with_override(
    recipe_mode: ThemeMode,
    prefs: &AppearanceOverride,
    portal_scheme: Option<ColorScheme>,
) -> (ColorScheme, Option<u64>) {
    match prefs.auto {
        Some(auto) => {
            let now = AutoSchedule::now_secs();
            (
                auto.scheme_at((now / 60) as u16),
                Some(u64::from(auto.seconds_until_change(now).min(60))),
            )
        }
        None => (resolve_scheme(recipe_mode, prefs.mode, portal_scheme), None),
    }
}

/// Event-driven observer of the system preference: `gsettings monitor`, or
/// `gdbus monitor` on the portal where `gsettings` cannot answer. Zero idle
/// wakeups; child is terminated on drop.
pub struct SchemeWatcher {
    child: Child,
}

impl SchemeWatcher {
    pub fn start(callback: impl Fn(ColorScheme) -> bool + Send + 'static) -> Option<Self> {
        let direct = *GSETTINGS_ANSWERS.get_or_init(|| read_desktop_scheme().is_some());
        let mut command = if direct {
            gsettings("monitor")
        } else {
            env::var_os("DBUS_SESSION_BUS_ADDRESS")?;
            let mut command = Command::new("gdbus");
            command.args([
                "monitor",
                "--session",
                "--dest",
                PORTAL_DEST,
                "--object-path",
                PORTAL_PATH,
            ]);
            command
        };
        let mut child = crate::child_lifetime::die_with_parent(&mut command)
            .env("LC_ALL", "C")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .spawn()
            .ok()?;
        let output = child.stdout.take()?;
        let parse = if direct {
            parse_gsettings_line
        } else {
            parse_gdbus_signal_line
        };
        thread::spawn(move || {
            for line in BufReader::new(output).lines() {
                let Ok(line) = line else {
                    break;
                };
                if let Some(scheme) = parse(&line) {
                    if !callback(scheme) {
                        break;
                    }
                }
            }
        });
        Some(Self { child })
    }
}

impl Drop for SchemeWatcher {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::{symlink, DirBuilderExt};
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn auto_schedule_wraps_past_midnight_and_rejects_bad_input() {
        let night = AutoSchedule::parse("19:00", "07:00").unwrap();
        assert_eq!(night.scheme_at(18 * 60 + 59), ColorScheme::Light);
        assert_eq!(night.scheme_at(19 * 60), ColorScheme::Dark);
        assert_eq!(night.scheme_at(0), ColorScheme::Dark);
        assert_eq!(night.scheme_at(7 * 60), ColorScheme::Light);
        let day = AutoSchedule::parse("08:00", "18:00").unwrap();
        assert_eq!(day.scheme_at(12 * 60), ColorScheme::Dark);
        assert_eq!(day.scheme_at(20 * 60), ColorScheme::Light);
        assert!(AutoSchedule::parse("07:00", "07:00").is_none());
        assert!(AutoSchedule::parse("24:00", "07:00").is_none());
        assert!(AutoSchedule::parse("7:00", "07:00").is_none());
        assert!(AutoSchedule::parse("19:60", "07:00").is_none());
    }

    #[test]
    fn auto_schedule_waits_until_the_next_switch() {
        let night = AutoSchedule::parse("19:00", "07:00").unwrap();
        assert_eq!(night.seconds_until_change(18 * 3600), 3600);
        assert_eq!(night.seconds_until_change(23 * 3600), 8 * 3600);
        assert_eq!(night.seconds_until_change(6 * 3600 + 59 * 60), 60);
    }

    #[test]
    fn auto_mode_file_parses_with_defaults_and_keeps_accent() {
        let parsed =
            parse_override(br##"{"version":1,"mode":"auto","accent":"#2fa44f"}"##).unwrap();
        assert_eq!(parsed.mode, None);
        assert_eq!(parsed.auto, AutoSchedule::parse("19:00", "07:00"));
        assert_eq!(parsed.accent, Some(0xff2f_a44f));
        let custom =
            parse_override(br#"{"version":1,"mode":"auto","auto_from":"20:30","auto_to":"06:15"}"#)
                .unwrap();
        assert_eq!(custom.auto, AutoSchedule::parse("20:30", "06:15"));
        assert!(parse_override(
            br#"{"version":1,"mode":"auto","auto_from":"20:30","auto_to":"20:30"}"#
        )
        .is_none());
        assert!(
            parse_override(br#"{"version":1,"mode":"dark","auto_from":"20:30"}"#)
                .unwrap()
                .auto
                .is_none()
        );
    }

    #[test]
    fn resolve_scheme_respects_manual_override_over_recipe_and_portal() {
        assert_eq!(
            resolve_scheme(ThemeMode::System, None, Some(ColorScheme::Dark)),
            ColorScheme::Dark
        );
        assert_eq!(
            resolve_scheme(ThemeMode::System, None, Some(ColorScheme::Light)),
            ColorScheme::Light
        );
        assert_eq!(
            resolve_scheme(ThemeMode::System, None, None),
            ColorScheme::Light
        );
        assert_eq!(
            resolve_scheme(
                ThemeMode::System,
                Some(ThemeMode::Light),
                Some(ColorScheme::Dark)
            ),
            ColorScheme::Light
        );
        assert_eq!(
            resolve_scheme(
                ThemeMode::Light,
                Some(ThemeMode::Dark),
                Some(ColorScheme::Light)
            ),
            ColorScheme::Dark
        );
        assert_eq!(
            resolve_scheme(
                ThemeMode::Dark,
                Some(ThemeMode::System),
                Some(ColorScheme::Light)
            ),
            ColorScheme::Light
        );
    }

    #[test]
    fn parses_gsettings_answers_and_monitor_lines() {
        let read = parse_gsettings_line;
        assert_eq!(read("'prefer-dark'\n"), Some(ColorScheme::Dark));
        assert_eq!(read("'prefer-light'\n"), Some(ColorScheme::Light));
        assert_eq!(read("'default'\n"), Some(ColorScheme::Light));
        assert_eq!(read("color-scheme: 'prefer-dark'"), Some(ColorScheme::Dark));
        assert_eq!(read("gtk-theme: 'prefer-dark'"), None);
        assert_eq!(read(""), None);
        assert_eq!(read("No such schema"), None);
    }

    #[test]
    fn only_the_sessions_own_dconf_profile_is_bypassed() {
        let own = |profile: Option<&str>, config: Option<&str>| {
            is_session_profile(profile.map(Path::new), config.map(Path::new))
        };
        let config = Some("/run/user/1000/ricebowl-x");
        assert!(own(
            Some("/run/user/1000/ricebowl-x/meridian-dconf/profile"),
            config
        ));
        assert!(!own(Some("/etc/dconf/profile/site"), config));
        assert!(!own(Some("site"), config));
        assert!(!own(None, config));
        assert!(!own(Some("/etc/dconf/profile/site"), Some("")));
        assert!(!own(Some("/etc/dconf/profile/site"), None));
    }

    #[test]
    fn parses_busctl_and_gdbus_portal_outputs() {
        let busctl_dark = r#"{"type":"v","data":[{"type":"v","data":{"type":"u","data":1}}]}"#;
        let busctl_light = r#"{"type":"v","data":[{"type":"u","data":2}]}"#;
        let busctl_none = r#"{"type":"v","data":[{"type":"u","data":0}]}"#;
        assert_eq!(parse_busctl_read(busctl_dark), Some(ColorScheme::Dark));
        assert_eq!(parse_busctl_read(busctl_light), Some(ColorScheme::Light));
        assert_eq!(parse_busctl_read(busctl_none), Some(ColorScheme::Light));
        assert_eq!(parse_busctl_read("not json"), None);

        assert_eq!(
            parse_gdbus_value("(<<uint32 1>>,)"),
            Some(ColorScheme::Dark)
        );
        assert_eq!(
            parse_gdbus_value("(<<uint32 2>>,)"),
            Some(ColorScheme::Light)
        );
        let signal = "/org/freedesktop/portal/desktop: org.freedesktop.portal.Settings.SettingChanged ('org.freedesktop.appearance', 'color-scheme', <uint32 1>)";
        assert_eq!(parse_gdbus_signal_line(signal), Some(ColorScheme::Dark));
        let unrelated = "/org/freedesktop/portal/desktop: org.freedesktop.portal.Settings.SettingChanged ('org.freedesktop.appearance', 'contrast', <uint32 1>)";
        assert_eq!(parse_gdbus_signal_line(unrelated), None);
    }

    #[test]
    fn override_reader_parses_valid_private_file_and_rejects_unsafe_ones() {
        let stamp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = env::temp_dir().join(format!("riceplate-meridian-scheme-{stamp}"));
        fs::DirBuilder::new()
            .mode(0o700)
            .create(&dir)
            .expect("create temp dir");
        let path = dir.join("meridian-appearance.json");
        fs::write(&path, r##"{"version":1,"mode":"dark","accent":"#3a7ff5"}"##).unwrap();
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        let loaded = read_override_at(&path).unwrap().unwrap();
        assert_eq!(loaded.mode, Some(ThemeMode::Dark));
        assert_eq!(loaded.accent, Some(0xff3a_7ff5));

        // Reject world-readable files.
        fs::set_permissions(&path, fs::Permissions::from_mode(0o644)).unwrap();
        assert_eq!(read_override_at(&path).unwrap(), None);

        // Reject unknown fields or bad hex.
        fs::set_permissions(&path, fs::Permissions::from_mode(0o600)).unwrap();
        fs::write(&path, r#"{"version":1,"mode":"dark","cmd":"evil"}"#).unwrap();
        assert_eq!(read_override_at(&path).unwrap(), None);
        fs::write(&path, r#"{"version":1,"mode":"dark","accent":"red"}"#).unwrap();
        assert_eq!(read_override_at(&path).unwrap(), None);

        // Reject symlinks.
        let link = dir.join("link.json");
        symlink(&path, &link).unwrap();
        assert!(read_override_at(&link).is_err());

        // Atomic save round-trip preserves mode & accent.
        let saved = dir.join("saved.json");
        save_override_at(&saved, ThemeMode::Light, Some(0xff2b_6ef2)).unwrap();
        let reloaded = read_override_at(&saved).unwrap().unwrap();
        assert_eq!(reloaded.mode, Some(ThemeMode::Light));
        assert_eq!(reloaded.accent, Some(0xff2b_6ef2));

        // The two Appearance switches and the opt-outs are accepted and survive a re-save.
        let flags = dir.join("flags.json");
        fs::write(
            &flags,
            r#"{"version":1,"mode":"dark","reduce_motion":true,"reduce_transparency":false,"cursor_theme":false,"app_font_inter":false}"#,
        )
        .unwrap();
        fs::set_permissions(&flags, fs::Permissions::from_mode(0o600)).unwrap();
        let loaded = read_override_at(&flags).unwrap().unwrap();
        assert!(loaded.reduce_motion());
        assert!(!loaded.reduce_transparency());
        save_override_at(&flags, ThemeMode::Light, None).unwrap();
        let kept = read_override_at(&flags).unwrap().unwrap();
        assert_eq!(kept.mode, Some(ThemeMode::Light));
        assert_eq!(kept.reduce_motion, Some(true));
        assert_eq!(kept.reduce_transparency, Some(false));
        assert_eq!(kept.cursor_theme, Some(false));
        assert_eq!(kept.app_font_inter, Some(false));
        // Not a boolean: the whole file is refused, like any other unknown shape.
        fs::write(
            &flags,
            r#"{"version":1,"mode":"dark","reduce_motion":"yes"}"#,
        )
        .unwrap();
        assert_eq!(read_override_at(&flags).unwrap(), None);

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn follows_system_only_when_effective_mode_is_system() {
        let none = AppearanceOverride::default();
        assert!(follows_system(ThemeMode::System, &none));
        assert!(!follows_system(ThemeMode::Light, &none));
        assert!(!follows_system(ThemeMode::Dark, &none));

        let dark = AppearanceOverride {
            mode: Some(ThemeMode::Dark),
            ..Default::default()
        };
        assert!(!follows_system(ThemeMode::System, &dark));

        let system = AppearanceOverride {
            mode: Some(ThemeMode::System),
            ..Default::default()
        };
        assert!(follows_system(ThemeMode::Dark, &system));

        let auto = AppearanceOverride {
            auto: AutoSchedule::parse("19:00", "07:00"),
            ..Default::default()
        };
        assert!(!follows_system(ThemeMode::System, &auto));
    }
}
