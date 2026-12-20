//! The helper-program table: terminal, application launcher and opener.
//!
//! The same data file (`ricebowl/de/resources/helpers.json`) and the same strict
//! rules as `ricebowl/de/helpers.py`; `tests/fixtures/helpers-conformance.json`
//! runs against both. A recipe never reaches this module: only the built-in
//! candidate chain and the user's own `~/.config/ricebowl/helpers.json` do.
//! Commands are argv arrays (never a shell), the only placeholders are the
//! whole-element tokens `{command}` (spliced, last) and `{target}`, and an
//! executable that does not exist is reported unavailable with a reason.
//! Resolution happens on a click or key press, never in a resident poll.

use std::{
    fmt, fs,
    marker::PhantomData,
    os::unix::fs::{MetadataExt, PermissionsExt},
    path::{Path, PathBuf},
    sync::OnceLock,
};

use serde::{
    de::{self, MapAccess, Visitor},
    Deserialize, Deserializer,
};

const TABLE_JSON: &str = include_str!("../../../ricebowl/de/resources/helpers.json");
const MAX_CONFIG_BYTES: u64 = 16 * 1024;
const MAX_ARGV: usize = 24;
const MAX_ELEMENT: usize = 256;
const MAX_PATH: usize = 1024;
const MAX_COMMAND_WORDS: usize = 64;
/// (name, is_list). A list placeholder is spliced and must be the last element.
const PLACEHOLDERS: [(&str, bool); 2] = [("command", true), ("target", false)];
const DENIED: &[&str] = &[
    "sh", "bash", "dash", "zsh", "fish", "ksh", "csh", "tcsh", "ash", "busybox", "env", "xargs",
    "nohup", "setsid", "script", "sudo", "doas", "su", "pkexec", "eval", "exec", "python",
    "python2", "python3", "perl", "ruby", "node", "nodejs", "lua", "php",
];

/// An object whose duplicate keys are an error (serde's maps keep the last).
struct UniqueMap<T>(Vec<(String, T)>);

impl<'de, T: Deserialize<'de>> Deserialize<'de> for UniqueMap<T> {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        struct Walk<T>(PhantomData<T>);
        impl<'de, T: Deserialize<'de>> Visitor<'de> for Walk<T> {
            type Value = UniqueMap<T>;
            fn expecting(&self, formatter: &mut fmt::Formatter) -> fmt::Result {
                formatter.write_str("an object")
            }
            fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Self::Value, A::Error> {
                let mut items: Vec<(String, T)> = Vec::new();
                while let Some((key, value)) = map.next_entry::<String, T>()? {
                    if items.iter().any(|(seen, _)| *seen == key) {
                        return Err(de::Error::custom(format!("duplicate key {key}")));
                    }
                    items.push((key, value));
                }
                Ok(UniqueMap(items))
            }
        }
        deserializer.deserialize_map(Walk(PhantomData))
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawTable {
    format: String,
    version: u32,
    helpers: UniqueMap<RawHelper>,
    #[allow(dead_code)]
    fixed: serde_json::Value,
    roles: UniqueMap<RawRole>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawHelper {
    label: String,
    overridable: bool,
    forms: UniqueMap<RawForm>,
    candidates: Vec<RawCandidate>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawForm {
    allow: Vec<String>,
    #[serde(default)]
    require: Vec<String>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawCandidate {
    id: String,
    argv: Vec<String>,
    #[serde(default)]
    exec: Option<Vec<String>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawRole {
    #[allow(dead_code)]
    label: String,
    #[allow(dead_code)]
    mime: String,
    desktop_ids: Vec<String>,
}

#[derive(Clone)]
struct Form {
    allow: Vec<String>,
    require: Vec<String>,
}

struct Candidate {
    id: String,
    argv: Vec<String>,
    exec: Vec<String>,
}

struct Spec {
    id: String,
    label: String,
    #[allow(dead_code)]
    overridable: bool,
    argv_form: Form,
    exec_form: Option<Form>,
    candidates: Vec<Candidate>,
}

struct Table {
    helpers: Vec<Spec>,
    roles: Vec<(String, Vec<String>)>,
}

fn placeholder_name(item: &str) -> Option<&'static str> {
    let inner = item.strip_prefix('{')?.strip_suffix('}')?;
    PLACEHOLDERS
        .iter()
        .find(|(name, _)| *name == inner)
        .map(|(name, _)| *name)
}

fn is_list(name: &str) -> bool {
    PLACEHOLDERS
        .iter()
        .any(|(placeholder, list)| *placeholder == name && *list)
}

fn has_control(text: &str) -> bool {
    text.chars().any(|c| (c as u32) < 32 || c as u32 == 127)
}

fn check_executable(name: &str) -> Result<(), String> {
    let bare = !name.is_empty()
        && name.len() <= 64
        && name
            .chars()
            .next()
            .is_some_and(|c| c.is_ascii_alphanumeric())
        && name
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | '+' | '-'));
    let base = if bare {
        name
    } else if name.starts_with('/') && name.chars().count() <= MAX_PATH {
        let parts: Vec<&str> = name.split('/').skip(1).collect();
        if parts
            .iter()
            .any(|p| p.is_empty() || *p == "." || *p == "..")
            || has_control(name)
        {
            return Err(format!(
                "executable path {name:?} is not a clean absolute path"
            ));
        }
        parts[parts.len() - 1]
    } else {
        return Err(format!(
            "executable {name:?} must be a plain program name or an absolute path"
        ));
    };
    if DENIED.contains(&base) {
        return Err(format!(
            "{base:?} is a shell, interpreter or privilege wrapper and is not allowed"
        ));
    }
    Ok(())
}

fn validate_argv(argv: &[String], form: &Form, label: &str) -> Result<(), String> {
    if argv.is_empty() || argv.len() > MAX_ARGV {
        return Err(format!("{label} must be a list of 1 to {MAX_ARGV} strings"));
    }
    let mut seen: Vec<&str> = Vec::new();
    for (index, item) in argv.iter().enumerate() {
        let chars = item.chars().count();
        if chars == 0 || chars > MAX_ELEMENT {
            return Err(format!(
                "{label}[{index}] must be 1 to {MAX_ELEMENT} characters"
            ));
        }
        if has_control(item) {
            return Err(format!("{label}[{index}] contains a control character"));
        }
        if let Some(name) = placeholder_name(item) {
            if !form.allow.iter().any(|allowed| allowed == name) {
                return Err(format!(
                    "{label}[{index}]: placeholder {item} is not allowed here"
                ));
            }
            if index == 0 {
                return Err(format!("{label}[0] must be a program, not a placeholder"));
            }
            if seen.contains(&name) {
                return Err(format!("{label}: placeholder {item} may appear only once"));
            }
            if is_list(name) && index != argv.len() - 1 {
                return Err(format!("{label}: {item} must be the last element"));
            }
            seen.push(name);
        } else if item.contains('{') || item.contains('}') {
            return Err(format!(
                "{label}[{index}]: only whole-element placeholders are allowed"
            ));
        }
    }
    check_executable(&argv[0])?;
    for need in &form.require {
        if !seen.contains(&need.as_str()) {
            return Err(format!("{label} must contain {{{need}}}"));
        }
    }
    Ok(())
}

fn id_ok(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= 32
        && id.chars().next().is_some_and(|c| c.is_ascii_lowercase())
        && id
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-')
}

fn parse_table(text: &str) -> Result<Table, String> {
    let raw: RawTable = serde_json::from_str(text).map_err(|e| format!("helper table: {e}"))?;
    if raw.format != "ricebowl-helpers" || raw.version != 1 {
        return Err("unsupported helper table version".into());
    }
    let mut helpers = Vec::new();
    for (id, helper) in raw.helpers.0 {
        if !id_ok(&id) {
            return Err(format!("bad helper id {id:?}"));
        }
        let mut argv_form = None;
        let mut exec_form = None;
        for (name, form) in helper.forms.0 {
            let form = Form {
                allow: form.allow,
                require: form.require,
            };
            match name.as_str() {
                "argv" => argv_form = Some(form),
                "exec" => exec_form = Some(form),
                _ => return Err(format!("{id}: forms must be argv and optionally exec")),
            }
        }
        let argv_form = argv_form.ok_or_else(|| format!("{id}: missing argv form"))?;
        let mut candidates: Vec<Candidate> = Vec::new();
        for item in helper.candidates {
            if !id_ok(&item.id) || candidates.iter().any(|c| c.id == item.id) {
                return Err(format!("{id}: bad or duplicate candidate id {:?}", item.id));
            }
            validate_argv(&item.argv, &argv_form, &format!("{id}.{}.argv", item.id))?;
            let exec = match (&exec_form, item.exec) {
                (Some(form), Some(exec)) => {
                    validate_argv(&exec, form, &format!("{id}.{}.exec", item.id))?;
                    exec
                }
                (Some(_), None) => return Err(format!("{id}.{}: missing exec", item.id)),
                (None, _) => Vec::new(),
            };
            candidates.push(Candidate {
                id: item.id,
                argv: item.argv,
                exec,
            });
        }
        if candidates.is_empty() {
            return Err(format!("{id}: no candidates"));
        }
        helpers.push(Spec {
            id,
            label: helper.label,
            overridable: helper.overridable,
            argv_form,
            exec_form,
            candidates,
        });
    }
    let roles = raw
        .roles
        .0
        .into_iter()
        .map(|(name, role)| (name, role.desktop_ids))
        .collect();
    Ok(Table { helpers, roles })
}

fn table() -> &'static Table {
    static TABLE: OnceLock<Table> = OnceLock::new();
    TABLE.get_or_init(|| {
        parse_table(TABLE_JSON).expect("the embedded helper table is validated by tests")
    })
}

/// Desktop IDs the table lists for a role (`browser`, `mail`, `files`).
#[cfg(test)]
pub fn role_desktop_ids(role: &str) -> Vec<&'static str> {
    table()
        .roles
        .iter()
        .find(|(name, _)| name == role)
        .map(|(_, ids)| ids.iter().map(String::as_str).collect())
        .unwrap_or_default()
}

// --- the user file ------------------------------------------------------------

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawConfig {
    version: u32,
    helpers: UniqueMap<RawOverride>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct RawOverride {
    #[serde(rename = "use")]
    use_candidate: Option<String>,
    argv: Option<Vec<String>>,
    exec: Option<Vec<String>>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Override {
    use_candidate: Option<String>,
    argv: Vec<String>,
    exec: Vec<String>,
}

/// Validate the user file as a whole: any problem rejects every entry.
pub fn parse_config(text: &str) -> Result<Vec<(String, Override)>, String> {
    if text.len() as u64 > MAX_CONFIG_BYTES {
        return Err("helper file is larger than 16 KiB".into());
    }
    let raw: RawConfig =
        serde_json::from_str(text).map_err(|e| format!("helper file is not valid: {e}"))?;
    if raw.version != 1 {
        return Err("unsupported helper file version (expected 1)".into());
    }
    let mut out = Vec::new();
    for (id, item) in raw.helpers.0 {
        let Some(spec) = table().helpers.iter().find(|spec| spec.id == id) else {
            return Err(format!("unknown or fixed helper {id:?}"));
        };
        if let Some(chosen) = item.use_candidate {
            if item.argv.is_some() || item.exec.is_some() {
                return Err(format!("{id}: use cannot be combined with argv"));
            }
            if !spec.candidates.iter().any(|c| c.id == chosen) {
                return Err(format!("{id}: use must name a built-in candidate"));
            }
            out.push((
                id,
                Override {
                    use_candidate: Some(chosen),
                    argv: vec![],
                    exec: vec![],
                },
            ));
            continue;
        }
        let argv = item.argv.ok_or_else(|| format!("{id}: argv is required"))?;
        validate_argv(&argv, &spec.argv_form, &format!("{id}.argv"))?;
        let exec = match (&spec.exec_form, item.exec) {
            (Some(form), Some(exec)) => {
                validate_argv(&exec, form, &format!("{id}.exec"))?;
                exec
            }
            (Some(form), None) => {
                let mut derived = argv.clone();
                derived.push("-e".into());
                derived.push("{command}".into());
                validate_argv(&derived, form, &format!("{id}.exec"))?;
                derived
            }
            (None, Some(_)) => return Err(format!("{id} has no run-a-command form")),
            (None, None) => Vec::new(),
        };
        out.push((
            id,
            Override {
                use_candidate: None,
                argv,
                exec,
            },
        ));
    }
    Ok(out)
}

fn config_path() -> Option<PathBuf> {
    let base = match std::env::var_os("XDG_CONFIG_HOME") {
        Some(dir) if Path::new(&dir).is_absolute() => PathBuf::from(dir),
        _ => PathBuf::from(std::env::var_os("HOME")?).join(".config"),
    };
    Some(base.join("ricebowl").join("helpers.json"))
}

/// `(overrides, error)`: an absent file is fine, a bad one yields no overrides.
fn host_config() -> (Vec<(String, Override)>, String) {
    let Some(path) = config_path() else {
        return (Vec::new(), String::new());
    };
    let Ok(meta) = fs::symlink_metadata(&path) else {
        return (Vec::new(), String::new());
    };
    let name = "helpers.json";
    if !meta.file_type().is_file() {
        return (Vec::new(), format!("{name} is not a regular file"));
    }
    if meta.uid() != unsafe { libc::geteuid() } || meta.mode() & 0o022 != 0 {
        return (
            Vec::new(),
            format!("{name} must be owned by you and not writable by others"),
        );
    }
    if meta.len() > MAX_CONFIG_BYTES {
        return (Vec::new(), format!("{name} is larger than 16 KiB"));
    }
    match fs::read_to_string(&path) {
        Ok(text) => match parse_config(&text) {
            Ok(parsed) => (parsed, String::new()),
            Err(error) => (Vec::new(), error),
        },
        Err(error) => (Vec::new(), format!("cannot read {name}: {error}")),
    }
}

// --- resolution ----------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Source {
    Override,
    Default,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Found {
    pub argv: Vec<String>,
    pub exec: Vec<String>,
    pub source: Source,
    pub candidate: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Unavailable {
    pub reason: String,
}

impl fmt::Display for Unavailable {
    fn fmt(&self, formatter: &mut fmt::Formatter) -> fmt::Result {
        formatter.write_str(&self.reason)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Resolution {
    pub outcome: Result<Found, Unavailable>,
    pub notes: Vec<String>,
}

fn resolve_core(
    helper: &str,
    overrides: &[(String, Override)],
    config_error: &str,
    exists: &dyn Fn(&str) -> bool,
) -> Result<Resolution, String> {
    let spec = table()
        .helpers
        .iter()
        .find(|spec| spec.id == helper)
        .ok_or_else(|| format!("unknown helper {helper:?}"))?;
    let mut notes = Vec::new();
    if !config_error.is_empty() {
        notes.push(format!("helpers.json is ignored: {config_error}"));
    }
    if let Some((_, item)) = overrides.iter().find(|(id, _)| id == helper) {
        let (argv, exec, candidate) = match &item.use_candidate {
            Some(chosen) => {
                let found = spec.candidates.iter().find(|c| &c.id == chosen);
                (
                    found.map(|c| c.argv.clone()).unwrap_or_default(),
                    found.map(|c| c.exec.clone()).unwrap_or_default(),
                    chosen.clone(),
                )
            }
            None => (item.argv.clone(), item.exec.clone(), "custom".to_owned()),
        };
        if argv.first().is_some_and(|program| exists(program)) {
            return Ok(Resolution {
                outcome: Ok(Found {
                    argv,
                    exec,
                    source: Source::Override,
                    candidate,
                }),
                notes,
            });
        }
        notes.push(format!(
            "helpers.json: the {} override is ignored, {} was not found",
            spec.id,
            argv.first().map_or(candidate.as_str(), String::as_str)
        ));
    }
    for candidate in &spec.candidates {
        if exists(&candidate.argv[0]) {
            return Ok(Resolution {
                outcome: Ok(Found {
                    argv: candidate.argv.clone(),
                    exec: candidate.exec.clone(),
                    source: Source::Default,
                    candidate: candidate.id.clone(),
                }),
                notes,
            });
        }
    }
    let mut tools: Vec<&str> = Vec::new();
    for candidate in &spec.candidates {
        if !tools.contains(&candidate.argv[0].as_str()) {
            tools.push(&candidate.argv[0]);
        }
    }
    Ok(Resolution {
        outcome: Err(Unavailable {
            reason: format!(
                "{}: no supported program is installed (looked for: {})",
                spec.label,
                tools.join(", ")
            ),
        }),
        notes,
    })
}

/// Test seam: resolve against the user file text and an explicit existence probe.
#[cfg(test)]
pub fn resolve_with(
    helper: &str,
    config_text: Option<&str>,
    exists: &dyn Fn(&str) -> bool,
) -> Result<Resolution, String> {
    let (overrides, error) = match config_text.map(parse_config) {
        None => (Vec::new(), String::new()),
        Some(Ok(parsed)) => (parsed, String::new()),
        Some(Err(error)) => (Vec::new(), error),
    };
    resolve_core(helper, &overrides, &error, exists)
}

fn access_executable(path: &Path) -> bool {
    use std::os::unix::ffi::OsStrExt;
    let Ok(meta) = fs::metadata(path) else {
        return false;
    };
    if !meta.is_file() || meta.permissions().mode() & 0o111 == 0 {
        return false;
    }
    std::ffi::CString::new(path.as_os_str().as_bytes())
        .map(|c| unsafe { libc::access(c.as_ptr(), libc::X_OK) } == 0)
        .unwrap_or(false)
}

/// Whether a program exists: an absolute path, or a bare name on `$PATH`.
pub fn exists_on_host(name: &str) -> bool {
    if name.starts_with('/') {
        return access_executable(Path::new(name));
    }
    let Some(paths) = std::env::var_os("PATH") else {
        return false;
    };
    std::env::split_paths(&paths)
        .filter(|dir| !dir.as_os_str().is_empty())
        .any(|dir| access_executable(&dir.join(name)))
}

/// Resolve a helper for this host: the user file first, then the built-in chain.
pub fn resolve(helper: &str) -> Result<Found, Unavailable> {
    let (overrides, error) = host_config();
    match resolve_core(helper, &overrides, &error, &exists_on_host) {
        Ok(resolution) => {
            for note in &resolution.notes {
                eprintln!("RicePlate: {note}");
            }
            resolution.outcome
        }
        Err(reason) => Err(Unavailable { reason }),
    }
}

/// Fill the whole-element placeholders. A bad value is an error, never quoted.
pub fn expand(
    template: &[String],
    command: Option<&[String]>,
    target: Option<&str>,
) -> Result<Vec<String>, String> {
    let mut out = Vec::new();
    for item in template {
        match placeholder_name(item) {
            Some("command") => {
                let words = command.ok_or("no value for {command}")?;
                if words.is_empty()
                    || words.len() > MAX_COMMAND_WORDS
                    || words.iter().any(|w| w.is_empty() || w.contains('\0'))
                    || words[0].starts_with('-')
                {
                    return Err("the command to run is not a clean argv list".into());
                }
                out.extend(words.iter().cloned());
            }
            Some(_) => {
                let value = target.ok_or("no value for {target}")?;
                let scheme = value.split_once(':').is_some_and(|(scheme, _)| {
                    (2..=32).contains(&scheme.len())
                        && scheme.starts_with(|c: char| c.is_ascii_alphabetic())
                        && scheme
                            .chars()
                            .all(|c| c.is_ascii_alphanumeric() || matches!(c, '+' | '.' | '-'))
                });
                if value.is_empty()
                    || value.contains('\0')
                    || value.len() > 4096
                    || !(value.starts_with('/') || scheme)
                {
                    return Err("the target must be an absolute path or a URI".into());
                }
                out.push(value.to_owned());
            }
            None => out.push(item.clone()),
        }
    }
    Ok(out)
}

/// Every executable name the built-in chains can start (diagnostics, tests).
#[cfg(test)]
pub fn tool_names() -> Vec<String> {
    use std::collections::HashSet;
    let mut seen = HashSet::new();
    table()
        .helpers
        .iter()
        .flat_map(|spec| spec.candidates.iter().map(|c| c.argv[0].clone()))
        .filter(|name| seen.insert(name.clone()))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::Value;

    fn strings(value: &Value) -> Vec<String> {
        value
            .as_array()
            .expect("array")
            .iter()
            .map(|v| v.as_str().expect("string").to_owned())
            .collect()
    }

    #[test]
    fn the_embedded_table_is_valid_and_chains_start_with_todays_programs() {
        let table = table();
        let first = |id: &str| {
            table
                .helpers
                .iter()
                .find(|spec| spec.id == id)
                .map(|spec| spec.candidates[0].argv[0].clone())
        };
        assert_eq!(first("terminal").as_deref(), Some("foot"));
        assert_eq!(first("launcher").as_deref(), Some("fuzzel"));
        assert!(tool_names().contains(&"x-terminal-emulator".to_owned()));
    }

    #[test]
    fn the_rust_start_menu_lists_match_the_table_roles() {
        let browser: Vec<String> = role_desktop_ids("browser")
            .iter()
            .map(|id| format!("desktop:{id}"))
            .collect();
        let mail: Vec<String> = role_desktop_ids("mail")
            .iter()
            .map(|id| format!("desktop:{id}"))
            .collect();
        assert_eq!(browser, crate::native_menu::browser_app_ids());
        assert_eq!(mail, crate::native_menu::mail_app_ids());
    }

    #[test]
    fn conformance_fixture_matches_the_python_resolver() {
        let fixture: Value = serde_json::from_str(include_str!(
            "../../../tests/fixtures/helpers-conformance.json"
        ))
        .expect("fixture");
        for case in fixture["cases"].as_array().expect("cases") {
            let name = case["name"].as_str().expect("name");
            let path = strings(&case["path"]);
            let exists = |program: &str| {
                if program.starts_with('/') {
                    access_executable(Path::new(program))
                } else {
                    path.iter().any(|p| p == program)
                }
            };
            let config = case["config"].as_str();
            if case["config_error"].as_bool().unwrap_or(false) {
                assert!(
                    parse_config(config.expect("config")).is_err(),
                    "{name}: accepted"
                );
            }
            for (helper, expect) in case["expect"].as_object().expect("expect") {
                let resolution = resolve_with(helper, config, &exists).expect(name);
                match (
                    &resolution.outcome,
                    expect["state"].as_str().expect("state"),
                ) {
                    (Ok(found), "ok") => {
                        assert_eq!(found.argv, strings(&expect["argv"]), "{name}/{helper} argv");
                        assert_eq!(found.exec, strings(&expect["exec"]), "{name}/{helper} exec");
                        let source = expect["source"].as_str().expect("source");
                        assert_eq!(
                            if found.source == Source::Override {
                                "override"
                            } else {
                                "default"
                            },
                            source,
                            "{name}/{helper} source"
                        );
                        assert_eq!(found.candidate, expect["candidate"].as_str().expect("c"));
                    }
                    (Err(_), "unavailable") => {}
                    (other, state) => panic!("{name}/{helper}: {other:?} but expected {state}"),
                }
                if case["config_error"].as_bool().unwrap_or(false) {
                    assert!(
                        !resolution.notes.is_empty(),
                        "{name}: rejection is not reported"
                    );
                }
            }
        }
    }

    #[test]
    fn malformed_user_files_are_rejected_whole() {
        let bad = [
            "",
            "[]",
            "{}",
            r#"{"version":1}"#,
            r#"{"version":2,"helpers":{}}"#,
            r#"{"version":1,"helpers":{},"extra":1}"#,
            r#"{"version":1,"helpers":{"nope":{"use":"foot"}}}"#,
            r#"{"version":1,"helpers":{"lock":{"argv":["swaylock"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"use":"emacs"}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"use":"foot","argv":["foot"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":"foot"}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":[]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["sh","-c","evil"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["/usr/bin/env","foot"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot; rm -rf ~"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["../foot"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["/usr/../bin/foot"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot","{command}"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot","--title={command}"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot"],"exec":["foot","{command}","-x"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot"],"exec":["foot","-e"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot"],"exec":["foot","{target}"]}}}"#,
            r#"{"version":1,"helpers":{"launcher":{"argv":["fuzzel"],"exec":["fuzzel"]}}}"#,
            r#"{"version":1,"helpers":{"open":{"argv":["xdg-open"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"argv":["foot\u0007"]}}}"#,
            r#"{"version":1,"helpers":{"terminal":{"use":"foot"},"terminal":{"use":"xterm"}}}"#,
            r#"{"version":true,"helpers":{}}"#,
            r#"{"version":1.0,"helpers":{}}"#,
        ];
        for text in bad {
            assert!(parse_config(text).is_err(), "accepted: {text}");
        }
        let oversized = format!(
            r#"{{"version":1,"helpers":{{}},"pad":"{}"}}"#,
            "a".repeat(20_000)
        );
        assert!(parse_config(&oversized).is_err());
    }

    #[test]
    fn expansion_never_passes_option_like_or_relative_values() {
        let terminal = vec!["foot".to_owned(), "{command}".to_owned()];
        let ok = expand(&terminal, Some(&["passwd".to_owned()]), None).unwrap();
        assert_eq!(ok, ["foot", "passwd"]);
        for bad in [
            vec![],
            vec!["-e".to_owned()],
            vec![String::new()],
            vec!["a\0b".to_owned()],
        ] {
            assert!(expand(&terminal, Some(&bad), None).is_err());
        }
        assert!(expand(&terminal, None, None).is_err());
        let open = vec!["gio".to_owned(), "open".to_owned(), "{target}".to_owned()];
        assert_eq!(
            expand(&open, None, Some("file:///tmp/a b")).unwrap(),
            ["gio", "open", "file:///tmp/a b"]
        );
        for bad in ["-rf", "relative/path", "", "a\0b", "x:y"] {
            assert!(expand(&open, None, Some(bad)).is_err(), "accepted {bad:?}");
        }
    }

    #[test]
    fn an_override_whose_program_is_missing_is_reported_and_the_chain_still_works() {
        let config = r#"{"version":1,"helpers":{"launcher":{"argv":["nonexistent-launcher"]}}}"#;
        let only_wofi = |name: &str| name == "wofi";
        let resolution = resolve_with("launcher", Some(config), &only_wofi).unwrap();
        let found = resolution.outcome.unwrap();
        assert_eq!(found.argv, ["wofi", "--show", "drun"]);
        assert_eq!(found.source, Source::Default);
        assert!(resolution.notes.iter().any(|n| n.contains("was not found")));
        let none = |_: &str| false;
        let gone = resolve_with("launcher", None, &none).unwrap();
        assert!(gone.outcome.unwrap_err().reason.contains("fuzzel"));
        assert!(resolve_with("lock", None, &none).is_err());
    }
}
