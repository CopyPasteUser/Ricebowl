//! Unified 10-option language setting and locale resolution shared by all Riceware apps.

use serde::{Deserialize, Serialize};
use std::path::PathBuf;

/// User-facing language preference stored in app configs (`#[serde(rename_all = "kebab-case")]`).
#[derive(Clone, Copy, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "kebab-case")]
pub enum Language {
    #[default]
    Auto,
    English,
    German,
    Romanian,
    French,
    Spanish,
    Italian,
    Portuguese,
    Dutch,
    Polish,
}

impl Language {
    pub const ALL: [Self; 10] = [
        Self::Auto,
        Self::English,
        Self::German,
        Self::Romanian,
        Self::French,
        Self::Spanish,
        Self::Italian,
        Self::Portuguese,
        Self::Dutch,
        Self::Polish,
    ];

    pub const fn native_label(self) -> &'static str {
        match self {
            Self::Auto => "Automatic",
            Self::English => "English",
            Self::German => "Deutsch",
            Self::Romanian => "Română",
            Self::French => "Français",
            Self::Spanish => "Español",
            Self::Italian => "Italiano",
            Self::Portuguese => "Português",
            Self::Dutch => "Nederlands",
            Self::Polish => "Polski",
        }
    }

    pub const fn is_partial(self) -> bool {
        matches!(
            self,
            Self::French
                | Self::Spanish
                | Self::Italian
                | Self::Portuguese
                | Self::Dutch
                | Self::Polish
        )
    }

    pub const fn iso_code(self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::English => "en",
            Self::German => "de",
            Self::Romanian => "ro",
            Self::French => "fr",
            Self::Spanish => "es",
            Self::Italian => "it",
            Self::Portuguese => "pt",
            Self::Dutch => "nl",
            Self::Polish => "pl",
        }
    }
}

/// Resolved concrete UI language (never `Auto`).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u8)]
pub enum Lang {
    En = 0,
    De = 1,
    Ro = 2,
    Fr = 3,
    Es = 4,
    It = 5,
    Pt = 6,
    Nl = 7,
    Pl = 8,
}

impl Lang {
    pub const fn from_u8(code: u8) -> Option<Self> {
        match code {
            0 => Some(Self::En),
            1 => Some(Self::De),
            2 => Some(Self::Ro),
            3 => Some(Self::Fr),
            4 => Some(Self::Es),
            5 => Some(Self::It),
            6 => Some(Self::Pt),
            7 => Some(Self::Nl),
            8 => Some(Self::Pl),
            _ => None,
        }
    }

    /// Parse a POSIX locale or GNU `LANGUAGE` list strictly (rejects `"debug"`, `"C"`, `"POSIX"`).
    pub fn from_locale(locale: &str) -> Self {
        let primary = locale.split(':').next().unwrap_or("");
        let code = primary.split(['_', '-', '.', '@']).next().unwrap_or("");
        if code.eq_ignore_ascii_case("de") {
            Self::De
        } else if code.eq_ignore_ascii_case("ro") {
            Self::Ro
        } else if code.eq_ignore_ascii_case("fr") {
            Self::Fr
        } else if code.eq_ignore_ascii_case("es") {
            Self::Es
        } else if code.eq_ignore_ascii_case("it") {
            Self::It
        } else if code.eq_ignore_ascii_case("pt") {
            Self::Pt
        } else if code.eq_ignore_ascii_case("nl") {
            Self::Nl
        } else if code.eq_ignore_ascii_case("pl") {
            Self::Pl
        } else {
            Self::En
        }
    }

    pub fn resolve(setting: Language) -> Self {
        Self::resolve_with_prefs(
            setting,
            |key| std::env::var(key).ok(),
            read_ricebowl_ui_language(),
        )
    }

    pub fn resolve_with(setting: Language, var: impl Fn(&str) -> Option<String>) -> Self {
        Self::resolve_with_prefs(setting, var, None)
    }

    /// Resolution order for `Auto`:
    /// `LC_ALL` > `LC_MESSAGES` > `LANGUAGE` > `ui-language.json` > `LANG` > `En`.
    pub fn resolve_with_prefs(
        setting: Language,
        var: impl Fn(&str) -> Option<String>,
        ricebowl_pref: Option<String>,
    ) -> Self {
        match setting {
            Language::English => Self::En,
            Language::German => Self::De,
            Language::Romanian => Self::Ro,
            Language::French => Self::Fr,
            Language::Spanish => Self::Es,
            Language::Italian => Self::It,
            Language::Portuguese => Self::Pt,
            Language::Dutch => Self::Nl,
            Language::Polish => Self::Pl,
            Language::Auto => {
                for key in ["LC_ALL", "LC_MESSAGES", "LANGUAGE"] {
                    if let Some(val) = var(key).filter(|v| !v.is_empty()) {
                        return Self::from_locale(&val);
                    }
                }
                if let Some(pref) = ricebowl_pref.filter(|v| !v.is_empty() && v != "auto") {
                    return Self::from_locale(&pref);
                }
                if let Some(val) = var("LANG").filter(|v| !v.is_empty()) {
                    return Self::from_locale(&val);
                }
                Self::En
            }
        }
    }
}

/// Safely read `$XDG_CONFIG_HOME/ricebowl/ui-language.json` (rejects symlinks & oversized files).
pub fn read_ricebowl_ui_language() -> Option<String> {
    let base = std::env::var_os("XDG_CONFIG_HOME")
        .filter(|v| !v.is_empty())
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".config")))?;
    let path = base.join("ricebowl").join("ui-language.json");
    let meta = std::fs::symlink_metadata(&path).ok()?;
    if !meta.file_type().is_file() || meta.len() > 1024 {
        return None;
    }
    let text = std::fs::read_to_string(&path).ok()?;
    if !text.contains("\"version\": 1") && !text.contains("\"version\":1") {
        return None;
    }
    let (_, after) = text.split_once("\"language\"")?;
    let after = after.trim_start().strip_prefix(':')?.trim_start();
    let rest = after.strip_prefix('"')?;
    let (code, _) = rest.split_once('"')?;
    (code != "auto" && !code.is_empty()).then(|| code.to_owned())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolves_order_and_rejects_debug_prefix() {
        let none = |_k: &str| None;
        assert_eq!(Lang::from_locale("debug"), Lang::En);
        assert_eq!(Lang::from_locale("C"), Lang::En);
        assert_eq!(Lang::from_locale("ro:en"), Lang::Ro);
        assert_eq!(Lang::from_locale("fr_FR.UTF-8"), Lang::Fr);
        assert_eq!(
            Lang::resolve_with_prefs(Language::Auto, none, Some("es".to_owned())),
            Lang::Es
        );
        assert_eq!(
            Lang::resolve_with_prefs(
                Language::Auto,
                |k| (k == "LANGUAGE").then(|| "de:en".to_owned()),
                Some("pl".to_owned())
            ),
            Lang::De
        );
        assert_eq!(Lang::resolve_with(Language::Dutch, none), Lang::Nl);
    }

    #[test]
    fn language_metadata_is_consistent() {
        assert_eq!(Language::ALL.len(), 10);
        assert!(!Language::German.is_partial());
        assert!(!Language::Romanian.is_partial());
        assert!(Language::French.is_partial());
        assert_eq!(Language::Romanian.native_label(), "Română");
    }
}
