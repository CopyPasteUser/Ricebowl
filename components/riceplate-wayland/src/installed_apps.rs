//! Bounded discovery of installed XDG desktop entries for native menu search.
//! Desktop-file Exec fields are never interpreted here: activation is delegated
//! to `gio launch` with the verified file path, without a shell.

use std::{
    collections::{HashMap, HashSet},
    env, fs,
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
};

pub const MAX_APPS: usize = 1024;
const MAX_FILES: usize = 8192;
const MAX_FILE_BYTES: u64 = 64 * 1024;
const MAX_DEPTH: usize = 3;

#[derive(Debug, Clone)]
pub struct App {
    pub action: String,
    pub name: String,
    pub search_text: String,
    pub path: PathBuf,
    /// All Programs group from the entry's `Categories=` (LX4).
    pub category: Category,
}

/// XP-style All Programs groups mapped from freedesktop *main* categories
/// (Desktop Menu Specification, Appendix A). Order = cascade order.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Category {
    Accessories,
    Education,
    Games,
    Graphics,
    Internet,
    Multimedia,
    Office,
    Programming,
    SystemTools,
    #[default]
    Other,
}

impl Category {
    pub const ALL: [Category; 10] = [
        Category::Accessories,
        Category::Education,
        Category::Games,
        Category::Graphics,
        Category::Internet,
        Category::Multimedia,
        Category::Office,
        Category::Programming,
        Category::SystemTools,
        Category::Other,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Category::Accessories => "Accessories",
            Category::Education => "Education",
            Category::Games => "Games",
            Category::Graphics => "Graphics",
            Category::Internet => "Internet",
            Category::Multimedia => "Multimedia",
            Category::Office => "Office",
            Category::Programming => "Programming",
            Category::SystemTools => "System Tools",
            Category::Other => "Other",
        }
    }

    /// The first registered main category in the list wins; additional
    /// categories and unknown/vendor `X-` names never move an entry.
    pub fn from_categories(value: &str) -> Category {
        value
            .split(';')
            .take(32)
            .find_map(|name| {
                Some(match name.trim() {
                    "Utility" | "Accessibility" | "TextEditor" => Category::Accessories,
                    "Education" | "Science" => Category::Education,
                    "Game" => Category::Games,
                    "Graphics" => Category::Graphics,
                    "Network" => Category::Internet,
                    "AudioVideo" | "Audio" | "Video" => Category::Multimedia,
                    "Office" => Category::Office,
                    "Development" => Category::Programming,
                    "System" | "Settings" => Category::SystemTools,
                    _ => return None,
                })
            })
            .unwrap_or(Category::Other)
    }
}

impl App {
    pub fn matches(&self, query: &str) -> bool {
        self.match_score(query).is_some()
    }

    /// Lower is better. Prefer the displayed name over desktop-file keywords,
    /// while letting users find an app with several words in any order.
    /// Search runs only against the bounded, already-parsed application index.
    pub fn match_score(&self, query: &str) -> Option<u8> {
        let query = query.trim().to_lowercase();
        if query.is_empty() {
            return None;
        }
        let words: Vec<_> = query.split_whitespace().collect();
        let name = self.name.to_lowercase();
        let all_contained = |haystack: &str| words.iter().all(|word| haystack.contains(word));
        let all_word_prefixes = |haystack: &str| {
            words.iter().all(|word| {
                haystack
                    .split(|ch: char| !ch.is_alphanumeric())
                    .any(|part| part.starts_with(word))
            })
        };

        if name == query {
            Some(0)
        } else if name.starts_with(&query) {
            Some(1)
        } else if all_word_prefixes(&name) {
            Some(2)
        } else if all_contained(&name) {
            Some(3)
        } else if all_word_prefixes(&self.search_text) {
            Some(4)
        } else if all_contained(&self.search_text) {
            Some(5)
        } else if is_subsequence(&query, &name) {
            // Typo tolerance: the typed letters appear in order in the name
            // ("frfx" -> "Firefox"). Always ranked below every real hit.
            Some(6)
        } else {
            None
        }
    }
}

/// Whether the letters of `needle` (whitespace ignored, at least three of
/// them so one or two keys never match half the list) occur in `haystack`
/// in order.
fn is_subsequence(needle: &str, haystack: &str) -> bool {
    let mut letters = needle.chars().filter(|ch| !ch.is_whitespace()).peekable();
    if letters.clone().count() < 3 {
        return false;
    }
    for ch in haystack.chars() {
        if letters.peek() == Some(&ch) {
            letters.next();
        }
    }
    letters.peek().is_none()
}

pub fn discover() -> Vec<App> {
    let mut roots = Vec::new();
    if let Some(path) = env::var_os("XDG_DATA_HOME").filter(|value| !value.is_empty()) {
        roots.push(PathBuf::from(path));
    } else if let Some(home) = env::var_os("HOME") {
        roots.push(PathBuf::from(home).join(".local/share"));
    }
    let dirs = env::var_os("XDG_DATA_DIRS")
        .filter(|value| !value.is_empty())
        .unwrap_or_else(|| "/usr/local/share:/usr/share".into());
    roots.extend(env::split_paths(&dirs));
    // Hermetic smokes and README pictures list only their own XDG dirs, not
    // the apps installed on the machine that runs them.
    let hermetic = env::var_os("RICEBOWL_APPS_HERMETIC").is_some_and(|value| value == "1");
    if let Some(home) = env::var_os("HOME").filter(|value| !value.is_empty() && !hermetic) {
        let user_flatpak = PathBuf::from(home).join(".local/share/flatpak/exports/share");
        if !roots.contains(&user_flatpak) {
            roots.push(user_flatpak);
        }
    }
    for extra in ["/var/lib/flatpak/exports/share", "/var/lib/snapd/desktop"] {
        let path = PathBuf::from(extra);
        if !hermetic && !roots.contains(&path) {
            roots.push(path);
        }
    }
    // RiceBowl's own System Settings entry, so Launchpad, Spotlight and the Dock list it like any
    // app. Meridian only: other rices keep their own settings entry points.
    if BUILTIN_SETTINGS_ENTRY.load(std::sync::atomic::Ordering::Relaxed) {
        if let Some(root) = env::var_os("XDG_RUNTIME_DIR")
            .map(PathBuf::from)
            .and_then(|runtime| builtin_entries_root(&runtime))
        {
            roots.push(root);
        }
    }
    let locale = ["LC_ALL", "LC_MESSAGES", "LANG"]
        .iter()
        .find_map(|key| env::var(key).ok().filter(|value| !value.is_empty()))
        .unwrap_or_default();
    scan_roots(
        &roots,
        env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().as_str(),
        &locale,
    )
}

/// Set once at startup when the running rice is Meridian.
pub static BUILTIN_SETTINGS_ENTRY: std::sync::atomic::AtomicBool =
    std::sync::atomic::AtomicBool::new(false);

pub(crate) const SYSTEM_SETTINGS_ENTRY: &str = "ricebowl-system-settings.desktop";

fn system_settings_entry(program: &str, is_luna: bool) -> String {
    if is_luna {
        format!(
            "[Desktop Entry]\nType=Application\nName=Control Panel\nName[de]=Systemsteuerung\nName[ro]=Panou de control\n\
             Comment=Change settings, themes, users, network, sound and more\n\
             Comment[de]=Einstellungen, Designs, Benutzer, Netzwerk, Ton und mehr ändern\n\
             Comment[ro]=Schimbați setările, temele, utilizatorii, rețeaua, sunetul și altele\n\
             Exec={program} de settings\nIcon=ricebowl-settings\nCategories=Settings;\n\
             Keywords=control panel;systemsteuerung;settings;preferences;einstellungen;systemeinstellungen;setari;setări;luna;\n\
             StartupWMClass=ricebowl-settings\nStartupNotify=false\n"
        )
    } else {
        format!(
            "[Desktop Entry]\nType=Application\nName=System Settings\nName[de]=Systemeinstellungen\nName[ro]=Setări de sistem\n\
             Comment=Appearance, Dock, network, sound and more\nComment[de]=Erscheinungsbild, Dock, Netzwerk, Ton und mehr\n\
             Comment[ro]=Aspect, Dock, rețea, sunet și altele\n\
             Exec={program} de settings\nIcon=ricebowl-settings\nCategories=Settings;\n\
             Keywords=settings;preferences;einstellungen;setari;setări;control panel;systemsteuerung;\n\
             StartupWMClass=ricebowl-settings\nStartupNotify=false\n"
        )
    }
}

/// Write the built-in System Settings entry into a private directory below the session's
/// runtime directory (tmpfs, owner-only, gone at logout) and return the data root to scan.
/// Nothing is written to the profile or to system directories.
pub fn builtin_entries_root(runtime: &Path) -> Option<PathBuf> {
    use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
    if !runtime.is_absolute() || !runtime.is_dir() {
        return None;
    }
    let root = runtime.join("ricebowl-builtin-apps");
    let apps = root.join("applications");
    for dir in [&root, &apps] {
        match fs::DirBuilder::new().mode(0o700).create(dir) {
            Ok(()) => {}
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(_) => return None,
        }
        let meta = fs::symlink_metadata(dir).ok()?;
        if !meta.is_dir() || meta.permissions().mode() & 0o022 != 0 {
            return None;
        }
    }
    let program = [
        "/usr/bin/ricebowl-wayland-app",
        "/usr/lib/ricebowl-wayland/bin/ricebowl",
    ]
    .into_iter()
    .find(|candidate| Path::new(candidate).is_file())
    .unwrap_or("ricebowl");
    let is_luna = env::var("RICEBOWL_DE_RECIPE")
        .map(|r| r.contains("xp-luna"))
        .unwrap_or(false);
    let target = apps.join(SYSTEM_SETTINGS_ENTRY);
    let text = system_settings_entry(program, is_luna);
    if fs::read_to_string(&target).ok().as_deref() != Some(text.as_str()) {
        let temporary = apps.join(".system-settings.tmp");
        fs::write(&temporary, &text).ok()?;
        fs::rename(&temporary, &target).ok()?;
    }
    Some(root)
}

fn scan_roots(roots: &[PathBuf], current_desktop: &str, locale: &str) -> Vec<App> {
    let mut seen = HashSet::new();
    let mut apps = Vec::new();
    let mut visited_files = 0;
    for root in roots {
        let dir = root.join("applications");
        if !dir.is_absolute() {
            continue;
        }
        scan_dir(
            &dir,
            &dir,
            0,
            current_desktop,
            locale,
            &mut seen,
            &mut apps,
            &mut visited_files,
        );
        if visited_files >= MAX_FILES {
            break;
        }
    }
    apps.sort_by(|a, b| {
        a.name
            .to_lowercase()
            .cmp(&b.name.to_lowercase())
            .then(a.action.cmp(&b.action))
    });
    let mut seen_screenshots = HashSet::new();
    apps.retain(|app| {
        if let Some(args) =
            parse_launch_spec(&app.path).and_then(|spec| native_screenshot_args(&spec.exec_argv))
        {
            return seen_screenshots.insert(args);
        }
        true
    });
    apps.truncate(MAX_APPS);
    apps
}

fn scan_dir(
    root: &Path,
    dir: &Path,
    depth: usize,
    current_desktop: &str,
    locale: &str,
    seen: &mut HashSet<String>,
    apps: &mut Vec<App>,
    visited: &mut usize,
) {
    if depth > MAX_DEPTH || *visited >= MAX_FILES {
        return;
    }
    let Ok(items) = fs::read_dir(dir) else {
        return;
    };
    let mut entries: Vec<_> = items.filter_map(Result::ok).take(MAX_FILES).collect();
    entries.sort_by_key(|entry| entry.file_name());
    for entry in entries {
        if *visited >= MAX_FILES {
            break;
        }
        let path = entry.path();
        // Follow links, as the Desktop Entry consumers do: Flatpak exports
        // every application as a symlink. A dangling link has no metadata and
        // therefore neither lists an app nor masks a lower-priority one.
        let Ok(metadata) = fs::metadata(&path) else {
            continue;
        };
        if metadata.is_dir() {
            scan_dir(
                root,
                &path,
                depth + 1,
                current_desktop,
                locale,
                seen,
                apps,
                visited,
            );
            continue;
        }
        if !metadata.is_file() || path.extension().is_none_or(|ext| ext != "desktop") {
            continue;
        }
        *visited += 1;
        let Ok(relative) = path.strip_prefix(root) else {
            continue;
        };
        let Some(id) = desktop_id(relative) else {
            continue;
        };
        // Even a hidden or invalid high-priority entry masks a system entry.
        if !seen.insert(id.clone()) {
            continue;
        }
        if metadata.len() > MAX_FILE_BYTES {
            continue;
        }
        let Ok(data) = fs::read_to_string(&path) else {
            continue;
        };
        if let Some((name, search_text)) = parse_entry(&data, current_desktop, locale) {
            apps.push(App {
                action: format!("desktop:{id}"),
                name,
                search_text,
                path,
                category: entry_category(&data),
            });
        }
    }
}

fn desktop_id(relative: &Path) -> Option<String> {
    let segments: Vec<_> = relative
        .components()
        .map(|piece| piece.as_os_str().to_str())
        .collect::<Option<_>>()?;
    if segments.is_empty() {
        return None;
    }
    let id = segments.join("-");
    valid_desktop_id(&id).then_some(id)
}

/// The taskbar pin of an application action: its desktop ID without suffix.
pub fn pin_id(action: &str) -> &str {
    let file = action.strip_prefix("desktop:").unwrap_or(action);
    file.strip_suffix(".desktop").unwrap_or(file)
}

/// A desktop-file ID is a file name (subdirectories joined with `-`) and is
/// only ever used to look an entry up in the scanned catalog. Real apps use
/// spaces, `;`, `+` and non-ASCII letters, so only paths and control
/// characters are refused.
pub fn valid_desktop_id(id: &str) -> bool {
    id.len() <= 160 && id.ends_with(".desktop") && !id.chars().any(|c| c == '/' || c.is_control())
}

/// Desktop Entry Specification locale fallbacks: language_country@modifier,
/// language_country, language@modifier, language, then the untranslated key.
fn locale_fallbacks(locale: &str) -> Vec<String> {
    if locale.len() > 64 || locale.is_empty() {
        return Vec::new();
    }
    let (base, modifier) = locale
        .split_once('@')
        .map_or((locale, None), |(base, modifier)| (base, Some(modifier)));
    let base = base.split('.').next().unwrap_or("");
    let (language, country) = base
        .split_once('_')
        .map_or((base, None), |(language, country)| {
            (language, Some(country))
        });
    if matches!(language, "C" | "POSIX")
        || language.is_empty()
        || !language.bytes().all(|ch| ch.is_ascii_alphabetic())
        || country.is_some_and(|value| {
            value.is_empty() || !value.bytes().all(|ch| ch.is_ascii_alphanumeric())
        })
        || modifier.is_some_and(|value| {
            value.is_empty()
                || !value
                    .bytes()
                    .all(|ch| ch.is_ascii_alphanumeric() || ch == b'_' || ch == b'-')
        })
    {
        return Vec::new();
    }
    let mut keys = Vec::new();
    if let Some(country) = country {
        if let Some(modifier) = modifier {
            keys.push(format!("{language}_{country}@{modifier}"));
        }
        keys.push(format!("{language}_{country}"));
    }
    if let Some(modifier) = modifier {
        keys.push(format!("{language}@{modifier}"));
    }
    keys.push(language.to_owned());
    keys
}

fn localized_value(
    fields: &HashMap<&str, &str>,
    key: &str,
    locales: &[String],
    limit: usize,
) -> Option<String> {
    // A broken translation must not hide a valid app; walk progressively
    // less-specific translations before using the mandatory plain key.
    locales
        .iter()
        .filter_map(|locale| fields.get(format!("{key}[{locale}]").as_str()))
        .chain(fields.get(key))
        .filter_map(|value| display_text(value, limit))
        .find(|value| !value.is_empty())
}

/// Decode standard desktop-file text escaping without exposing control chars
/// to the native menu's bounded text layout or search renderer.
fn display_text(value: &str, limit: usize) -> Option<String> {
    let mut text = String::new();
    let mut count = 0;
    let mut chars = value.chars();
    while let Some(ch) = chars.next() {
        let decoded = if ch == '\\' {
            match chars.next()? {
                's' | 'n' | 't' | 'r' => ' ',
                '\\' => '\\',
                ';' => ';',
                _ => return None,
            }
        } else if ch.is_control() {
            ' '
        } else {
            ch
        };
        if count >= limit {
            break;
        }
        text.push(decoded);
        count += 1;
    }
    Some(text.trim().to_owned())
}

fn parse_entry(data: &str, current_desktop: &str, locale: &str) -> Option<(String, String)> {
    let mut in_section = false;
    let mut seen_section = false;
    let mut fields = HashMap::new();
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_section = line == "[Desktop Entry]";
            if in_section {
                if seen_section {
                    return None;
                }
                seen_section = true;
            }
            continue;
        }
        if !in_section || line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        if fields.insert(key.trim(), value.trim()).is_some() {
            return None;
        }
    }
    let field = |key: &str| fields.get(key).copied().unwrap_or("");
    let only_show = field("OnlyShowIn");
    let not_show = field("NotShowIn");
    let try_exec = field("TryExec");
    if field("Type") != "Application"
        || (field("Exec").is_empty() && field("DBusActivatable") != "true")
        || field("Hidden") == "true"
        || field("NoDisplay") == "true"
        || (!only_show.is_empty() && !desktop_matches(only_show, current_desktop))
        || (!not_show.is_empty() && desktop_matches(not_show, current_desktop))
        || (!try_exec.is_empty() && !executable_exists(try_exec))
    {
        return None;
    }
    let locales = locale_fallbacks(locale);
    if !fields.contains_key("Name") {
        return None;
    }
    let name = localized_value(&fields, "Name", &locales, 80)?;
    // Search remains useful with the untranslated app name and keywords too.
    let mut terms = vec![name.clone()];
    for key in ["Name", "GenericName", "Keywords"] {
        for value in [
            localized_value(&fields, key, &locales, 1024),
            fields.get(key).and_then(|value| display_text(value, 1024)),
        ]
        .into_iter()
        .flatten()
        {
            terms.push(value.replace(';', " "));
        }
    }
    let search_text = terms.join(" ").to_lowercase();
    Some((name, search_text))
}

/// `Categories=` of the main `[Desktop Entry]` group only.
fn entry_category(data: &str) -> Category {
    let mut in_section = false;
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_section = line == "[Desktop Entry]";
            continue;
        }
        if in_section {
            if let Some(value) = line.strip_prefix("Categories=") {
                return Category::from_categories(value);
            }
        }
    }
    Category::Other
}

fn desktop_matches(list: &str, current: &str) -> bool {
    current
        .split(':')
        .any(|desktop| !desktop.is_empty() && list.split(';').any(|item| item == desktop))
}

fn executable_exists(value: &str) -> bool {
    let is_executable = |path: &Path| {
        fs::metadata(path)
            .is_ok_and(|metadata| metadata.is_file() && metadata.permissions().mode() & 0o111 != 0)
    };
    if value.contains('/') {
        return Path::new(value).is_absolute() && is_executable(Path::new(value));
    }
    env::split_paths(&env::var_os("PATH").unwrap_or_default())
        .chain(std::iter::once(PathBuf::from("/snap/bin")))
        .any(|dir| dir.is_absolute() && is_executable(&dir.join(value)))
}

/// The installed application a toplevel `app_id` belongs to, for a file
/// dropped on its task button. The `app_id` is only ever *compared* (it comes
/// from an untrusted window), never used to build a path. Order: the exact
/// desktop-file ID (`foot` -> `foot.desktop`), the same ignoring case, a
/// reverse-DNS ID ending in the `app_id` (`org.gnome.Nautilus.desktop` for
/// `nautilus`), then a `StartupWMClass=` match. None when nothing installed
/// matches: the caller reports that honestly instead of guessing.
pub fn app_for_app_id<'a>(apps: &'a [App], app_id: &str) -> Option<&'a App> {
    let wanted = app_id.trim();
    if wanted.is_empty() || wanted.len() > 128 || wanted.contains(['/', '\0']) {
        return None;
    }
    let lower = wanted.to_lowercase();
    let id_of = |app: &'a App| app.action.strip_prefix("desktop:").map(str::to_owned);
    let by_id = |matches: &dyn Fn(&str) -> bool| {
        apps.iter()
            .find(|app| id_of(app).is_some_and(|id| matches(&id)))
    };
    by_id(&|id| id == format!("{wanted}.desktop"))
        .or_else(|| by_id(&|id| id.to_lowercase() == format!("{lower}.desktop")))
        .or_else(|| {
            by_id(&|id| {
                let stem = id.strip_suffix(".desktop").unwrap_or(id).to_lowercase();
                stem.matches('.').count() >= 2
                    && stem.rsplit_once('.').is_some_and(|(_, last)| last == lower)
            })
        })
        .or_else(|| {
            apps.iter()
                .find(|app| startup_wm_class(&app.path).is_some_and(|c| c.to_lowercase() == lower))
        })
}

/// The installed application whose desktop-file ID is `file`'s name: a
/// `.desktop` file dropped on the Start button pins that installed entry.
/// Decision D7 applies: only the ID is compared, the dropped file's own
/// contents (Exec and all) are never read or executed.
pub fn app_for_desktop_file<'a>(apps: &'a [App], file: &Path) -> Option<&'a App> {
    let name = file.file_name()?.to_str()?;
    if !name.ends_with(".desktop") {
        return None;
    }
    let action = format!("desktop:{name}");
    apps.iter().find(|app| app.action == action)
}

fn desktop_entry_fields(path: &Path) -> Option<HashMap<String, String>> {
    let meta = fs::metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_FILE_BYTES {
        return None;
    }
    let data = fs::read_to_string(path).ok()?;
    let mut in_section = false;
    let mut fields = HashMap::new();
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_section = line == "[Desktop Entry]";
        } else if in_section {
            if let Some((key, value)) = line.split_once('=') {
                fields
                    .entry(key.trim().to_owned())
                    .or_insert_with(|| value.trim().to_owned());
            }
        }
    }
    Some(fields)
}

pub(crate) fn startup_wm_class(path: &Path) -> Option<String> {
    desktop_entry_fields(path)?
        .remove("StartupWMClass")
        .filter(|class| !class.is_empty())
}

/// Does launching this entry with file arguments mean anything? Only an
/// `Exec=` that carries a file or URL field code (`%f %F %u %U`) takes files,
/// and a `Terminal=true` entry is not handled here. A false answer means a
/// drop on that task button is refused instead of launching the app blind.
pub fn accepts_files(path: &Path) -> bool {
    let Some(fields) = desktop_entry_fields(path) else {
        return false;
    };
    if fields
        .get("Terminal")
        .is_some_and(|value| value.eq_ignore_ascii_case("true"))
    {
        return false;
    }
    fields
        .get("Exec")
        .is_some_and(|exec| exec_takes_files(exec))
}

fn exec_takes_files(exec: &str) -> bool {
    let mut chars = exec.chars();
    while let Some(ch) = chars.next() {
        if ch == '%' {
            if let Some('f' | 'F' | 'u' | 'U') = chars.next() {
                return true;
            }
        }
    }
    false
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LaunchSpec {
    pub exec_argv: Vec<String>,
    pub terminal: bool,
    pub work_dir: Option<PathBuf>,
    pub desktop_id: String,
}

/// X11/GNOME screenshot programs that cannot capture under labwc (gnome-screenshot falls back
/// to X11 and renders nothing). The shell runs RiceBowl's own grim/slurp capture instead.
/// Returns the `ricebowl de screenshot` arguments: `--window` when the program was asked for a
/// window or area, otherwise a full-screen shot. Anything else returns `None`.
pub fn native_screenshot_args(exec_argv: &[String]) -> Option<Vec<&'static str>> {
    let program = exec_argv.first()?;
    let name = program.rsplit('/').next().unwrap_or(program);
    if !matches!(name, "gnome-screenshot" | "xfce4-screenshooter") {
        return None;
    }
    let pick_region = exec_argv[1..].iter().any(|arg| {
        matches!(
            arg.as_str(),
            "-w" | "--window" | "-a" | "--area" | "-r" | "--region"
        )
    });
    if pick_region {
        return Some(vec!["de", "screenshot", "--window"]);
    }
    let interactive = exec_argv[1..]
        .iter()
        .any(|arg| matches!(arg.as_str(), "-i" | "--interactive"))
        || (name == "xfce4-screenshooter" && exec_argv.len() == 1);
    Some(if interactive {
        vec!["de", "screenshot", "--shot-ui"]
    } else {
        vec!["de", "screenshot"]
    })
}

/// Standalone terminal emulator launchers (`foot`, `kitty`, `alacritty`) with no extra flags
/// are routed through `ricebowl de terminal` so the active rice skin and fetch always apply.
pub fn native_terminal_args(exec_argv: &[String]) -> Option<Vec<&'static str>> {
    if exec_argv.len() != 1 {
        return None;
    }
    let name = exec_argv[0].rsplit('/').next().unwrap_or(&exec_argv[0]);
    matches!(name, "foot" | "kitty" | "alacritty").then(|| vec!["de", "terminal"])
}

/// Parse `[Desktop Entry]` `Exec=`, `Terminal=` and `Path=` for fallback
/// launching (`Terminal=true` apps via the configured Wayland terminal, or
/// direct argv spawn when `gio launch` fails). Never invokes a shell.
pub fn parse_launch_spec(path: &Path) -> Option<LaunchSpec> {
    let meta = fs::metadata(path).ok()?;
    if meta.len() > MAX_FILE_BYTES {
        return None;
    }
    let data = fs::read_to_string(path).ok()?;
    let mut in_section = false;
    let mut exec_raw: Option<String> = None;
    let mut terminal = false;
    let mut work_dir: Option<PathBuf> = None;
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            in_section = line == "[Desktop Entry]";
            continue;
        }
        if !in_section {
            continue;
        }
        if let Some(v) = line.strip_prefix("Exec=") {
            exec_raw = Some(v.trim().to_owned());
        } else if let Some(v) = line.strip_prefix("Terminal=") {
            terminal = v.trim().eq_ignore_ascii_case("true");
        } else if let Some(v) = line.strip_prefix("Path=") {
            let trimmed = v.trim();
            if !trimmed.is_empty() {
                work_dir = Some(PathBuf::from(trimmed));
            }
        }
    }
    let exec_argv = parse_desktop_exec(exec_raw.as_deref()?)?;
    let desktop_id = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("")
        .to_owned();
    Some(LaunchSpec {
        exec_argv,
        terminal,
        work_dir,
        desktop_id,
    })
}

/// Localized `Comment=` from `[Desktop Entry]` for Meridian's "About <app>"
/// dialog (M4-2). Returns `None` if absent, empty, or oversized.
pub fn app_comment(path: &Path) -> Option<String> {
    let fields = desktop_entry_fields(path)?;
    let comment = match crate::ui_language::session() {
        crate::ui_language::Language::German => fields
            .get("Comment[de]")
            .or_else(|| fields.get("Comment[de_DE]")),
        crate::ui_language::Language::Romanian => fields.get("Comment[ro]"),
        _ => None,
    }
    .or_else(|| fields.get("Comment"));
    comment
        .map(|s| s.trim())
        .filter(|s| !s.is_empty() && !s.chars().any(char::is_control))
        .map(str::to_owned)
}

/// Parse `[Desktop Action new-window]` only when `[Desktop Entry]` lists
/// `new-window` in `Actions=` (M4-2). Never invokes a shell.
pub fn new_window_launch_spec(path: &Path) -> Option<LaunchSpec> {
    let meta = fs::metadata(path).ok()?;
    if !meta.is_file() || meta.len() > MAX_FILE_BYTES {
        return None;
    }
    let data = fs::read_to_string(path).ok()?;
    let mut section = "";
    let mut has_new_window_action = false;
    let mut entry_terminal = false;
    let mut entry_work_dir: Option<PathBuf> = None;
    let mut action_exec: Option<String> = None;
    let mut action_terminal: Option<bool> = None;
    let mut action_work_dir: Option<PathBuf> = None;
    for line in data.lines() {
        let line = line.trim();
        if line.starts_with('[') && line.ends_with(']') {
            section = line;
            continue;
        }
        if section == "[Desktop Entry]" {
            if let Some(v) = line.strip_prefix("Actions=") {
                has_new_window_action = v.split(';').any(|part| part.trim() == "new-window");
            } else if let Some(v) = line.strip_prefix("Terminal=") {
                entry_terminal = v.trim().eq_ignore_ascii_case("true");
            } else if let Some(v) = line.strip_prefix("Path=") {
                let trimmed = v.trim();
                if !trimmed.is_empty() {
                    entry_work_dir = Some(PathBuf::from(trimmed));
                }
            }
        } else if section == "[Desktop Action new-window]" {
            if let Some(v) = line.strip_prefix("Exec=") {
                action_exec = Some(v.trim().to_owned());
            } else if let Some(v) = line.strip_prefix("Terminal=") {
                action_terminal = Some(v.trim().eq_ignore_ascii_case("true"));
            } else if let Some(v) = line.strip_prefix("Path=") {
                let trimmed = v.trim();
                if !trimmed.is_empty() {
                    action_work_dir = Some(PathBuf::from(trimmed));
                }
            }
        }
    }
    if !has_new_window_action {
        return None;
    }
    let exec_argv = parse_desktop_exec(action_exec.as_deref()?)?;
    let desktop_id = path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("")
        .to_owned();
    Some(LaunchSpec {
        exec_argv,
        terminal: action_terminal.unwrap_or(entry_terminal),
        work_dir: action_work_dir.or(entry_work_dir),
        desktop_id,
    })
}

/// Tokenize an XDG `Exec=` value without a shell, unquoting and stripping
/// XDG field codes (`%f`, `%F`, `%u`, `%U`, `%i`, `%c`, `%k`, etc.).
pub fn parse_desktop_exec(raw: &str) -> Option<Vec<String>> {
    let mut tokens = Vec::new();
    let mut cur = String::new();
    let mut in_token = false;
    let mut quote: Option<char> = None;
    let mut chars = raw.chars().peekable();
    while let Some(ch) = chars.next() {
        match quote {
            Some('"') => {
                if ch == '\\' {
                    if let Some(next) = chars.next() {
                        cur.push(next);
                    }
                } else if ch == '"' {
                    quote = None;
                } else {
                    cur.push(ch);
                }
            }
            Some('\'') => {
                if ch == '\'' {
                    quote = None;
                } else {
                    cur.push(ch);
                }
            }
            Some(_) => unreachable!(),
            None => {
                if ch.is_ascii_whitespace() {
                    if in_token {
                        tokens.push(std::mem::take(&mut cur));
                        in_token = false;
                    }
                } else if ch == '"' || ch == '\'' {
                    quote = Some(ch);
                    in_token = true;
                } else if ch == '\\' {
                    in_token = true;
                    if let Some(next) = chars.next() {
                        cur.push(next);
                    }
                } else {
                    in_token = true;
                    cur.push(ch);
                }
            }
        }
    }
    if quote.is_some() {
        return None;
    }
    if in_token {
        tokens.push(cur);
    }
    let mut out = Vec::with_capacity(tokens.len());
    for tok in tokens {
        if matches!(
            tok.as_str(),
            "%f" | "%F"
                | "%u"
                | "%U"
                | "%d"
                | "%D"
                | "%n"
                | "%N"
                | "%i"
                | "%c"
                | "%k"
                | "%v"
                | "%m"
        ) {
            continue;
        }
        let cleaned = tok.replace("%%", "%");
        if !cleaned.is_empty() {
            out.push(cleaned);
        }
    }
    if out.is_empty() {
        None
    } else {
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    #[test]
    fn categories_map_to_xp_all_programs_groups() {
        for (value, expected) in [
            (
                "GTK;Utility;TerminalEmulator;System;",
                Category::Accessories,
            ),
            ("Network;WebBrowser;", Category::Internet),
            ("GNOME;GTK;AudioVideo;Player;", Category::Multimedia),
            ("Office;WordProcessor;", Category::Office),
            ("Game;ArcadeGame;", Category::Games),
            ("Settings;HardwareSettings;", Category::SystemTools),
            ("Development;IDE;", Category::Programming),
            ("X-Vendor;Qt;", Category::Other),
            ("", Category::Other),
        ] {
            assert_eq!(Category::from_categories(value), expected, "{value}");
        }
        let entry = "[Desktop Entry]\nType=Application\nName=A\nExec=a\nCategories=Graphics;\n[Desktop Action x]\nCategories=Game;\n";
        assert_eq!(entry_category(entry), Category::Graphics);
        assert_eq!(
            entry_category("[Other]\nCategories=Game;\n"),
            Category::Other
        );
        assert_eq!(Category::ALL.len(), 10);
        assert_eq!(Category::SystemTools.label(), "System Tools");
    }

    #[test]
    fn filters_hidden_and_desktop_specific_entries() {
        let sample = "[Desktop Entry]\nType=Application\nExec=player\nName=Player\nGenericName=Media tool\nKeywords=video;music;\nOnlyShowIn=RiceBowl;GNOME;\n";
        let (name, query) = parse_entry(sample, "RiceBowl:XFCE", "de_DE.UTF-8").unwrap();
        assert_eq!(name, "Player");
        assert!(query.contains("video music"));
        assert!(parse_entry(sample, "KDE", "").is_none());
        assert!(parse_entry(
            &sample.replace("Name=Player", "Name=Player\nHidden=true"),
            "RiceBowl",
            ""
        )
        .is_none());
        assert!(parse_entry(
            &sample.replace("Name=Player", "Name=Player\nNoDisplay=true"),
            "RiceBowl",
            ""
        )
        .is_none());
        assert!(parse_entry(
            &sample.replace("Type=Application", "Type=Link"),
            "RiceBowl",
            ""
        )
        .is_none());
        assert!(parse_entry(
            &sample.replace("OnlyShowIn=RiceBowl;GNOME;", "NotShowIn=RiceBowl;"),
            "RiceBowl",
            ""
        )
        .is_none());
    }

    #[test]
    fn only_valid_ids_and_entries_are_indexed() {
        assert_eq!(
            desktop_id(Path::new("org/example.desktop")),
            Some("org-example.desktop".into())
        );
        assert_eq!(
            desktop_id(Path::new("name with spaces.desktop")),
            Some("name with spaces.desktop".into())
        );
        assert!(desktop_id(Path::new("control\tchar.desktop")).is_none());
        assert!(desktop_id(Path::new("not-a-desktop.txt")).is_none());
        assert!(parse_entry(
            "[Desktop Entry]\nType=Application\nExec=visible\nName=Visible",
            "",
            ""
        )
        .is_some());
        assert!(parse_entry("[Desktop Entry]\nType=Application\nName=Visible", "", "").is_none());
        assert!(parse_entry(
            "[Desktop Entry]\nType=Application\nDBusActivatable=true\nName=Visible",
            "",
            ""
        )
        .is_some());
        assert!(parse_entry("[Desktop Entry]\nType=Application\nExec=visible\nName=Visible\nTryExec=missing-impossible-app-xyz", "", "").is_none());
    }

    #[test]
    fn desktop_file_sections_cannot_replace_main_name() {
        let data = "[Desktop Entry]\nType=Application\nExec=good\nName=Good\n[Desktop Action Evil]\nName=Bad\n";
        assert_eq!(parse_entry(data, "", "").unwrap().0, "Good");
    }

    #[test]
    fn user_hidden_entry_masks_system_app_and_nested_ids_are_stable() {
        let suffix = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let base = env::temp_dir().join(format!(
            "riceplate-app-catalog-{}-{suffix}",
            std::process::id()
        ));
        let user = base.join("user");
        let system = base.join("system");
        let user_apps = user.join("applications");
        let system_apps = system.join("applications/org");
        fs::create_dir_all(&user_apps).unwrap();
        fs::create_dir_all(&system_apps).unwrap();
        fs::write(
            user_apps.join("org-Editor.desktop"),
            "[Desktop Entry]\nType=Application\nHidden=true\n",
        )
        .unwrap();
        fs::write(
            system_apps.join("Editor.desktop"),
            "[Desktop Entry]\nType=Application\nExec=editor\nName=System Editor\n",
        )
        .unwrap();
        fs::write(system_apps.join("Browser.desktop"),
                  "[Desktop Entry]\nType=Application\nExec=browser\nName=Browser\nKeywords=web;internet;\n").unwrap();
        let apps = scan_roots(&[user, system], "RiceBowl", "de_DE.UTF-8");
        assert_eq!(apps.len(), 1);
        assert_eq!(apps[0].action, "desktop:org-Browser.desktop");
        assert!(apps[0].matches("internet"));
        fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn locale_fallback_order_and_posix_locale() {
        assert_eq!(
            locale_fallbacks("sr_RS.UTF-8@latin"),
            ["sr_RS@latin", "sr_RS", "sr@latin", "sr"]
        );
        assert_eq!(locale_fallbacks("de_DE.UTF-8"), ["de_DE", "de"]);
        for locale in ["C", "C.UTF-8", "POSIX", "", "de;unsafe", "de_", "de@"] {
            assert!(locale_fallbacks(locale).is_empty(), "{locale}");
        }
    }

    #[test]
    fn localized_names_generic_names_and_keywords_remain_searchable() {
        let sample = "[Desktop Entry]\nType=Application\nExec=player\nName=File Manager\nName[de]=Dateimanager\nName[de_DE]=Dateiverwaltung\nGenericName=Browse Files\nGenericName[de]=Dateien durchsuchen\nKeywords=files;folders;\nKeywords[de]=Dateien;Ordner;\n";
        let (name, search) = parse_entry(sample, "RiceBowl", "de_DE.UTF-8").unwrap();
        assert_eq!(name, "Dateiverwaltung");
        for term in [
            "dateiverwaltung",
            "file manager",
            "dateien",
            "ordner",
            "browse files",
            "folders",
        ] {
            assert!(search.contains(term), "missing {term}: {search}");
        }
        assert_eq!(
            parse_entry(sample, "RiceBowl", "de_AT.UTF-8").unwrap().0,
            "Dateimanager"
        );
        assert_eq!(
            parse_entry(sample, "RiceBowl", "fr_FR.UTF-8").unwrap().0,
            "File Manager"
        );
        assert_eq!(
            parse_entry(sample, "RiceBowl", "C.UTF-8").unwrap().0,
            "File Manager"
        );
    }

    #[test]
    fn malformed_localization_falls_back_without_rendering_controls() {
        let sample = "[Desktop Entry]\nType=Application\nExec=player\nName=File\\sManager\nName[de_DE]=Broken\\qTranslation\nName[de]=Datei\\sManager\nKeywords=audio\\;video;playlists;\n";
        let (name, search) = parse_entry(sample, "", "de_DE.UTF-8").unwrap();
        assert_eq!(name, "Datei Manager");
        assert!(search.contains("file manager"));
        assert!(search.contains("audio video"));
        assert_eq!(parse_entry(sample, "", "C").unwrap().0, "File Manager");
        assert!(parse_entry(
            "[Desktop Entry]\nType=Application\nExec=player\nName=Broken\\q",
            "",
            ""
        )
        .is_none());
    }

    #[test]
    fn malformed_duplicates_and_repeated_main_section_are_rejected() {
        let prefix = "[Desktop Entry]\nType=Application\nExec=player\nName=Player\n";
        assert!(parse_entry(&format!("{prefix}Name=Shadow"), "", "").is_none());
        assert!(parse_entry(
            &format!("{prefix}Name[de]=Erste\nName[de]=Zweite"),
            "",
            "de"
        )
        .is_none());
        assert!(parse_entry(
            &format!("{prefix}[Other]\nName=Other\n[Desktop Entry]\nName=Shadow"),
            "",
            ""
        )
        .is_none());
    }

    #[test]
    fn search_ranks_visible_names_before_generic_keywords() {
        let app = |name: &str, search: &str| App {
            action: "desktop:test.desktop".into(),
            name: name.into(),
            search_text: search.into(),
            path: "/usr/share/applications/test.desktop".into(),
            category: Category::Other,
        };
        let exact = app("File Manager", "file manager browse folders");
        let prefix = app("File Manager Pro", "file manager pro browse folders");
        let words = app("Manager File", "manager file browse folders");
        let contained = app("MyFileManager", "myfilemanager browse folders");
        let generic = app("Explorer", "explorer browse file manager");
        let no_match = app("Music", "music audio songs");
        assert_eq!(exact.match_score(" FILE manager "), Some(0));
        assert_eq!(prefix.match_score("file manager"), Some(1));
        assert_eq!(words.match_score("file manager"), Some(2));
        assert_eq!(contained.match_score("file manager"), Some(3));
        assert_eq!(generic.match_score("file manager"), Some(4));
        assert_eq!(no_match.match_score("file manager"), None);
        assert!(!no_match.matches("file manager"));
        assert_eq!(exact.match_score("  "), None);
    }

    #[test]
    fn search_handles_unicode_and_noncontiguous_words() {
        let app = App {
            action: "desktop:office.desktop".into(),
            name: "Büro Verwaltung".into(),
            search_text: "büro verwaltung office dokumente".into(),
            path: "/usr/share/applications/office.desktop".into(),
            category: Category::Other,
        };
        assert_eq!(app.match_score("VERWALT büro"), Some(2));
        assert_eq!(app.match_score("Office dokumente"), Some(4));
        assert_eq!(app.match_score("office irrelevant"), None);
    }

    #[test]
    fn typo_tolerance_is_a_subsequence_match_ranked_below_real_hits() {
        let mut app = App {
            action: "desktop:firefox.desktop".into(),
            name: "Firefox".into(),
            search_text: "web browser".into(),
            path: "/usr/share/applications/firefox.desktop".into(),
            category: Category::Internet,
        };
        assert_eq!(app.match_score("firefox"), Some(0));
        assert_eq!(app.match_score("fire"), Some(1));
        assert_eq!(app.match_score("fox"), Some(3));
        assert_eq!(app.match_score("frfx"), Some(6));
        assert_eq!(app.match_score("ffx"), Some(6));
        assert!(app.matches("frfox"));
        // Too short, out of order, or not in the name: no match.
        assert_eq!(app.match_score("fx"), None);
        assert_eq!(app.match_score("xof"), None);
        assert_eq!(app.match_score("fzx"), None);
        // Keywords are never fuzzy matched.
        assert_eq!(app.match_score("wbr"), None);
        app.name = "Files".into();
        assert_eq!(app.match_score("fls"), Some(6));
    }

    #[test]
    fn try_exec_must_be_an_executable_file() {
        let suffix = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let base = env::temp_dir().join(format!("riceplate-exec-{}-{suffix}", std::process::id()));
        fs::create_dir_all(&base).unwrap();
        let binary = base.join("launcher");
        fs::write(&binary, "#!/bin/sh\n").unwrap();
        let data = format!(
            "[Desktop Entry]\nType=Application\nExec=player\nName=Player\nTryExec={}\n",
            binary.display()
        );
        assert!(parse_entry(&data, "", "").is_none());
        fs::set_permissions(&binary, fs::Permissions::from_mode(0o755)).unwrap();
        assert!(parse_entry(&data, "", "").is_some());
        assert!(!executable_exists("relative/fake"));
        fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn parse_desktop_exec_strips_field_codes_and_handles_quotes() {
        assert_eq!(
            parse_desktop_exec("\"/usr/bin/my app\" --open %U --flag %f"),
            Some(vec![
                "/usr/bin/my app".into(),
                "--open".into(),
                "--flag".into(),
            ])
        );
        assert_eq!(
            parse_desktop_exec("htop %%100"),
            Some(vec!["htop".into(), "%100".into()])
        );
        assert_eq!(parse_desktop_exec("\"unterminated"), None);
    }

    fn app_at(id: &str, path: &str) -> App {
        App {
            action: format!("desktop:{id}"),
            name: id.into(),
            search_text: id.into(),
            path: path.into(),
            category: Category::Other,
        }
    }

    #[test]
    fn app_id_resolves_through_id_case_reverse_dns_then_wm_class() {
        let dir = env::temp_dir().join(format!("rb-appid-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let fox = dir.join("org.mozilla.firefox.desktop");
        fs::write(
            &fox,
            "[Desktop Entry]\nType=Application\nName=Fox\nExec=fox %u\nStartupWMClass=Navigator\n",
        )
        .unwrap();
        let apps = vec![
            app_at("foot.desktop", "/nonexistent/foot.desktop"),
            app_at("Gimp.desktop", "/nonexistent/Gimp.desktop"),
            app_at(
                "org.gnome.Nautilus.desktop",
                "/nonexistent/org.gnome.Nautilus.desktop",
            ),
            app_at("org.mozilla.firefox.desktop", fox.to_str().unwrap()),
        ];
        let find = |id: &str| app_for_app_id(&apps, id).map(|app| app.action.as_str());
        assert_eq!(find("foot"), Some("desktop:foot.desktop"));
        assert_eq!(find("gimp"), Some("desktop:Gimp.desktop"));
        assert_eq!(find("nautilus"), Some("desktop:org.gnome.Nautilus.desktop"));
        assert_eq!(
            find("navigator"),
            Some("desktop:org.mozilla.firefox.desktop")
        );
        assert_eq!(find("firefox"), Some("desktop:org.mozilla.firefox.desktop"));
        // No match, or something that must never reach a lookup: None.
        assert_eq!(find("unknown-app"), None);
        assert_eq!(find(""), None);
        assert_eq!(find("  "), None);
        assert_eq!(find("../foot"), None);
        assert_eq!(find("org"), None, "a reverse-DNS prefix is not an app id");
        assert_eq!(find(&"a".repeat(200)), None);
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn dropped_desktop_files_match_an_installed_id_only_by_name() {
        let apps = vec![app_at(
            "firefox.desktop",
            "/usr/share/applications/firefox.desktop",
        )];
        let find = |p: &str| app_for_desktop_file(&apps, Path::new(p)).map(|a| a.action.as_str());
        assert_eq!(
            find("/usr/share/applications/firefox.desktop"),
            Some("desktop:firefox.desktop")
        );
        // The ID is the name: a copy elsewhere maps to the installed entry,
        // and its (possibly hostile) contents are never consulted.
        assert_eq!(
            find("/tmp/x/firefox.desktop"),
            Some("desktop:firefox.desktop")
        );
        assert_eq!(find("/tmp/x/evil.desktop"), None);
        assert_eq!(find("/tmp/x/firefox.txt"), None);
        assert_eq!(find("/tmp/x/firefox"), None);
    }

    #[test]
    fn only_a_file_or_url_field_code_means_the_app_takes_files() {
        assert!(exec_takes_files("foot %F"));
        assert!(exec_takes_files("viewer --new-window %u"));
        assert!(exec_takes_files("a %f"));
        assert!(exec_takes_files("a %U"));
        assert!(!exec_takes_files("htop"));
        assert!(!exec_takes_files("app --icon %i --name %c"));
        assert!(!exec_takes_files("app 100%%f"), "%% is a literal percent");
        assert!(!exec_takes_files("app trailing%"));
        let dir = env::temp_dir().join(format!("rb-acceptsfiles-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let write = |name: &str, body: &str| {
            let path = dir.join(name);
            fs::write(&path, body).unwrap();
            path
        };
        assert!(accepts_files(&write(
            "a.desktop",
            "[Desktop Entry]\nType=Application\nName=A\nExec=a %F\n"
        )));
        assert!(!accepts_files(&write(
            "b.desktop",
            "[Desktop Entry]\nType=Application\nName=B\nExec=b\n"
        )));
        assert!(!accepts_files(&write(
            "c.desktop",
            "[Desktop Entry]\nType=Application\nName=C\nExec=c %F\nTerminal=true\n"
        )));
        assert!(!accepts_files(&write(
            "d.desktop",
            "[Other]\nExec=d %F\n[Desktop Entry]\nName=D\n"
        )));
        assert!(!accepts_files(&dir.join("missing.desktop")));
        let _ = fs::remove_dir_all(dir);
    }

    #[test]
    fn finds_flatpak_style_links_and_real_world_file_names() {
        use std::os::unix::fs::symlink;
        let suffix = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let base = env::temp_dir().join(format!(
            "riceplate-app-links-{}-{suffix}",
            std::process::id()
        ));
        let user_apps = base.join("user/applications");
        let apps_dir = base.join("system/applications");
        let deploy = base.join("deploy");
        let linked_dir = base.join("linked-dir");
        for dir in [&user_apps, &apps_dir, &deploy, &linked_dir] {
            fs::create_dir_all(dir).unwrap();
        }
        let entry =
            |name: &str| format!("[Desktop Entry]\nType=Application\nExec=app\nName={name}\n");
        // Flatpak exports every application as a relative symlink.
        fs::write(deploy.join("zapzap.desktop"), entry("ZapZap")).unwrap();
        symlink(
            "../../deploy/zapzap.desktop",
            apps_dir.join("com.rtosta.zapzap.desktop"),
        )
        .unwrap();
        fs::write(linked_dir.join("tool.desktop"), entry("Linked Folder Tool")).unwrap();
        symlink(&linked_dir, apps_dir.join("vendor")).unwrap();
        for (file, name) in [
            ("LCE Emerald Launcher.desktop", "LCE Emerald Launcher"),
            ("STEINS;GATE.desktop", "STEINS;GATE"),
            ("notepad++.desktop", "Notepad++"),
            ("Pok\u{e9}mon (demo).desktop", "Pokemon Demo"),
        ] {
            fs::write(apps_dir.join(file), entry(name)).unwrap();
        }
        // A dangling user link is not an entry and must not hide the system one.
        symlink(base.join("gone.desktop"), user_apps.join("steam.desktop")).unwrap();
        fs::write(apps_dir.join("steam.desktop"), entry("Steam")).unwrap();
        // Links to things that are not regular files are ignored, not read.
        symlink("/dev/zero", apps_dir.join("zero.desktop")).unwrap();
        // A link must not bypass the size limit.
        fs::write(
            deploy.join("huge.desktop"),
            entry("Huge") + &"#".repeat(70_000),
        )
        .unwrap();
        symlink(deploy.join("huge.desktop"), apps_dir.join("huge.desktop")).unwrap();

        let apps = scan_roots(&[base.join("user"), base.join("system")], "RiceBowl", "C");
        let names: Vec<_> = apps.iter().map(|app| app.name.as_str()).collect();
        assert_eq!(
            names,
            [
                "LCE Emerald Launcher",
                "Linked Folder Tool",
                "Notepad++",
                "Pokemon Demo",
                "Steam",
                "STEINS;GATE",
                "ZapZap",
            ]
        );
        for app in &apps {
            let id = app.action.strip_prefix("desktop:").unwrap();
            assert!(valid_desktop_id(id), "{id}");
        }
        fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn desktop_ids_are_names_never_paths() {
        for bad in [
            "",
            "plain",
            "a/b.desktop",
            "line\nbreak.desktop",
            "nul\0.desktop",
        ] {
            assert!(!valid_desktop_id(bad), "{bad:?}");
        }
        assert!(!valid_desktop_id(&format!("{}.desktop", "x".repeat(160))));
    }

    #[test]
    fn app_comment_and_new_window_action_parse_honestly() {
        let base =
            std::env::temp_dir().join(format!("riceplate-m4-desktop-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(&base).unwrap();
        let with_action = base.join("demo.desktop");
        fs::write(
            &with_action,
            "[Desktop Entry]\nType=Application\nName=Demo\nComment=Fast demo editor\nComment[de]=Schneller Demo-Editor\nExec=demo %F\nActions=new-window;prefs;\n\n[Desktop Action new-window]\nName=New Window\nExec=demo --new-window\n",
        )
        .unwrap();
        assert_eq!(
            app_comment(&with_action).as_deref(),
            Some("Fast demo editor")
        );
        let spec = new_window_launch_spec(&with_action).expect("new-window spec");
        assert_eq!(spec.exec_argv, vec!["demo", "--new-window"]);
        assert!(!spec.terminal);

        let without_action = base.join("plain.desktop");
        fs::write(
            &without_action,
            "[Desktop Entry]\nType=Application\nName=Plain\nExec=plain\n\n[Desktop Action new-window]\nName=Orphan\nExec=plain --new\n",
        )
        .unwrap();
        assert_eq!(app_comment(&without_action), None);
        assert_eq!(new_window_launch_spec(&without_action), None);
        fs::remove_dir_all(&base).unwrap();
    }

    #[test]
    fn screenshot_programs_map_to_native_capture() {
        let argv = |parts: &[&str]| parts.iter().map(|p| (*p).to_owned()).collect::<Vec<_>>();
        assert_eq!(
            native_screenshot_args(&argv(&["gnome-screenshot", "--interactive"])),
            Some(vec!["de", "screenshot", "--shot-ui"])
        );
        assert_eq!(
            native_screenshot_args(&argv(&["gnome-screenshot"])),
            Some(vec!["de", "screenshot"])
        );
        assert_eq!(
            native_screenshot_args(&argv(&["/usr/bin/gnome-screenshot", "-w"])),
            Some(vec!["de", "screenshot", "--window"])
        );
        assert_eq!(
            native_screenshot_args(&argv(&["xfce4-screenshooter"])),
            Some(vec!["de", "screenshot", "--shot-ui"])
        );
        assert_eq!(
            native_screenshot_args(&argv(&["xfce4-screenshooter", "-f"])),
            Some(vec!["de", "screenshot"])
        );
        assert_eq!(native_screenshot_args(&argv(&["foot"])), None);
        assert_eq!(native_screenshot_args(&[]), None);
    }

    #[test]
    fn deduplicates_native_screenshot_wrappers() {
        let base = std::env::temp_dir().join(format!("rb-shot-dedup-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        let apps_dir = base.join("applications");
        fs::create_dir_all(&apps_dir).unwrap();
        fs::write(
            apps_dir.join("org.gnome.Screenshot.desktop"),
            "[Desktop Entry]\nType=Application\nName=Screenshot\nExec=gnome-screenshot --interactive\n",
        )
        .unwrap();
        fs::write(
            apps_dir.join("xfce4-screenshooter.desktop"),
            "[Desktop Entry]\nType=Application\nName=Screenshot\nExec=xfce4-screenshooter\n",
        )
        .unwrap();
        let apps = scan_roots(&[base.clone()], "", "C");
        assert_eq!(apps.len(), 1);
        fs::remove_dir_all(&base).unwrap();
    }

    #[test]
    fn terminal_programs_map_to_skinned_launcher() {
        let argv = |parts: &[&str]| parts.iter().map(|p| (*p).to_owned()).collect::<Vec<_>>();
        assert_eq!(
            native_terminal_args(&argv(&["foot"])),
            Some(vec!["de", "terminal"])
        );
        assert_eq!(
            native_terminal_args(&argv(&["/usr/bin/kitty"])),
            Some(vec!["de", "terminal"])
        );
        assert_eq!(
            native_terminal_args(&argv(&["alacritty"])),
            Some(vec!["de", "terminal"])
        );
        assert_eq!(native_terminal_args(&argv(&["foot", "-e", "htop"])), None);
        assert_eq!(native_terminal_args(&argv(&["firefox"])), None);
    }

    #[test]
    fn builtin_system_settings_entry_is_listed_from_a_private_runtime_directory() {
        use std::os::unix::fs::PermissionsExt;
        let runtime = std::env::temp_dir().join(format!("rb-builtin-{}", std::process::id()));
        let _ = fs::remove_dir_all(&runtime);
        fs::create_dir_all(&runtime).unwrap();
        let root = builtin_entries_root(&runtime).expect("root");
        let apps = scan_roots(&[root.clone()], "", "de_DE.UTF-8");
        let app = apps
            .iter()
            .find(|app| app.action == "desktop:ricebowl-system-settings.desktop")
            .expect("System Settings is listed");
        assert!(matches!(
            app.name.as_str(),
            "Systemeinstellungen" | "Systemsteuerung"
        ));
        let again = scan_roots(&[root.clone()], "", "C");
        assert!(matches!(
            again[0].name.as_str(),
            "System Settings" | "Control Panel"
        ));
        assert_eq!(
            fs::metadata(&root).unwrap().permissions().mode() & 0o777,
            0o700
        );
        // Rewriting is idempotent and a relative or missing runtime directory is refused.
        assert!(builtin_entries_root(&runtime).is_some());
        assert!(builtin_entries_root(Path::new("relative")).is_none());
        assert!(builtin_entries_root(&runtime.join("missing")).is_none());
        fs::remove_dir_all(&runtime).unwrap();
    }
}
