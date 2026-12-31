//! The ONE UI-language catalog for every native shell label (WP P1-1).
//!
//! RiceBowl core owns functionality and its translated, state-bearing text; a
//! rice owns presentation. Every label the shell draws or exposes to assistive
//! technology is translated here, once, for every rice, instead of in a
//! per-rice string table. Only UI-owned labels are translated: status values
//! and notification content still come from verified Linux service readback,
//! never from a fabricated locale backend.
//!
//! Text is keyed by its English source string (gettext-style msgid). Program
//! state keeps the English msgid (stable for logic and tests); the painter or
//! accessibility boundary calls [`t`] / [`Language::tr`]. Unknown strings
//! (application names, SSIDs, file names) pass through unchanged. German uses
//! XP-era wording (roadmap decision O-3: "Arbeitsplatz", "Eigene Dateien",
//! "Netzwerkumgebung", "Papierkorb", "Ausschalten", "Abmelden").
//!
//! Dates use a fixed month/weekday table, never the C library locale, so a
//! German session shows "Dienstag, 1. Dezember 2026" even when no German
//! glibc locale is installed.
//!
//! The language is a snapshot taken once per process (session start), not
//! re-read per frame. English is the default and the fallback for every
//! locale that has no catalog.

use chrono::{Datelike, NaiveDate};
use std::collections::HashMap;
use std::fmt::Display;
use std::sync::OnceLock;

/// A language that has a catalog of core UI labels.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Language {
    #[default]
    English,
    German,
    French,
    Spanish,
    Italian,
    Portuguese,
    Dutch,
    Polish,
    Romanian,
}

impl Language {
    pub fn parse(locale: &str) -> Self {
        // GNU LANGUAGE can be a colon-delimited preference; the first entry
        // is the requested UI language. Never treat "debug" as German.
        let primary = locale.split(':').next().unwrap_or("");
        let language = primary.split(['_', '-', '.', '@']).next().unwrap_or("");
        if language.eq_ignore_ascii_case("de") {
            Self::German
        } else if language.eq_ignore_ascii_case("fr") {
            Self::French
        } else if language.eq_ignore_ascii_case("es") {
            Self::Spanish
        } else if language.eq_ignore_ascii_case("it") {
            Self::Italian
        } else if language.eq_ignore_ascii_case("pt") {
            Self::Portuguese
        } else if language.eq_ignore_ascii_case("nl") {
            Self::Dutch
        } else if language.eq_ignore_ascii_case("pl") {
            Self::Polish
        } else if language.eq_ignore_ascii_case("ro") {
            Self::Romanian
        } else {
            Self::English
        }
    }

    pub fn from_env() -> Self {
        // LC_ALL takes precedence over message/desktop locale and LANG.
        for key in ["LC_ALL", "LANGUAGE", "LC_MESSAGES", "LANG"] {
            if let Ok(value) = std::env::var(key) {
                if !value.is_empty() {
                    return Self::parse(&value);
                }
            }
        }
        Self::English
    }

    pub fn label(self, english: &'static str, german: &'static str) -> &'static str {
        match self {
            Self::English => english,
            Self::German => german,
            other => other.tr_static(english).unwrap_or(english),
        }
    }

    fn tr_static(self, msgid: &str) -> Option<&'static str> {
        match self {
            Self::English => None,
            Self::German => german_table().get(msgid).copied(),
            Self::French => french_table().get(msgid).copied(),
            Self::Spanish => spanish_table().get(msgid).copied(),
            Self::Italian => italian_table().get(msgid).copied(),
            Self::Portuguese => portuguese_table().get(msgid).copied(),
            Self::Dutch => dutch_table().get(msgid).copied(),
            Self::Polish => polish_table().get(msgid).copied(),
            Self::Romanian => romanian_table().get(msgid).copied(),
        }
    }

    /// The catalog text for an English msgid; unknown text passes through.
    pub fn tr(self, msgid: &str) -> &str {
        self.tr_static(msgid).unwrap_or(msgid)
    }

    /// Translate a template and fill its `{}` / `{name}` holes in order.
    pub fn trf(self, template: &str, args: &[&dyn Display]) -> String {
        fill(self.tr(template), args)
    }

    /// Clock tooltip: "Tuesday, December 1, 2026" / "Dienstag, 1. Dezember 2026".
    pub fn long_date(self, date: NaiveDate) -> String {
        let wd = date.weekday().num_days_from_monday() as usize;
        let m = date.month0() as usize;
        match self {
            Self::English => date.format("%A, %B %-d, %Y").to_string(),
            Self::German => format!(
                "{}, {}. {} {}",
                WEEKDAYS_DE[wd],
                date.day(),
                MONTHS_DE[m],
                date.year()
            ),
            Self::French => format!(
                "{} {} {} {}",
                WEEKDAYS_FR[wd],
                date.day(),
                MONTHS_FR[m],
                date.year()
            ),
            Self::Spanish => format!(
                "{}, {} de {} de {}",
                WEEKDAYS_ES[wd],
                date.day(),
                MONTHS_ES[m],
                date.year()
            ),
            Self::Italian => format!(
                "{} {} {} {}",
                WEEKDAYS_IT[wd],
                date.day(),
                MONTHS_IT[m],
                date.year()
            ),
            Self::Portuguese => format!(
                "{}, {} de {} de {}",
                WEEKDAYS_PT[wd],
                date.day(),
                MONTHS_PT[m],
                date.year()
            ),
            Self::Dutch => format!(
                "{} {} {} {}",
                WEEKDAYS_NL[wd],
                date.day(),
                MONTHS_NL[m],
                date.year()
            ),
            Self::Polish => format!(
                "{}, {} {} {}",
                WEEKDAYS_PL[wd],
                date.day(),
                MONTHS_PL[m],
                date.year()
            ),
            Self::Romanian => format!(
                "{}, {} {} {}",
                WEEKDAYS_RO[wd],
                date.day(),
                MONTHS_RO[m],
                date.year()
            ),
        }
    }

    /// Calendar heading: "December 2026" / "Dezember 2026" (short: "Dec"/"Dez").
    pub fn month_year(self, date: NaiveDate, short: bool) -> String {
        let m = date.month0() as usize;
        match (self, short) {
            (Self::English, false) => date.format("%B %Y").to_string(),
            (Self::English, true) => date.format("%b %Y").to_string(),
            (Self::German, false) => format!("{} {}", MONTHS_DE[m], date.year()),
            (Self::German, true) => format!("{} {}", MONTHS_SHORT_DE[m], date.year()),
            (Self::French, false) => format!("{} {}", MONTHS_FR[m], date.year()),
            (Self::French, true) => format!("{} {}", MONTHS_SHORT_FR[m], date.year()),
            (Self::Spanish, false) => format!("{} {}", MONTHS_ES[m], date.year()),
            (Self::Spanish, true) => format!("{} {}", MONTHS_SHORT_ES[m], date.year()),
            (Self::Italian, false) => format!("{} {}", MONTHS_IT[m], date.year()),
            (Self::Italian, true) => format!("{} {}", MONTHS_SHORT_IT[m], date.year()),
            (Self::Portuguese, false) => format!("{} {}", MONTHS_PT[m], date.year()),
            (Self::Portuguese, true) => format!("{} {}", MONTHS_SHORT_PT[m], date.year()),
            (Self::Dutch, false) => format!("{} {}", MONTHS_NL[m], date.year()),
            (Self::Dutch, true) => format!("{} {}", MONTHS_SHORT_NL[m], date.year()),
            (Self::Polish, false) => format!("{} {}", MONTHS_PL[m], date.year()),
            (Self::Polish, true) => format!("{} {}", MONTHS_SHORT_PL[m], date.year()),
            (Self::Romanian, false) => format!("{} {}", MONTHS_RO[m], date.year()),
            (Self::Romanian, true) => format!("{} {}", MONTHS_SHORT_RO[m], date.year()),
        }
    }

    /// Calendar day for assistive technology: "Tuesday 01 December 2026".
    pub fn day_name(self, date: NaiveDate) -> String {
        match self {
            Self::English => date.format("%A %d %B %Y").to_string(),
            _ => self.long_date(date),
        }
    }

    /// Compact date: "Tue 01 Dec 2026" / "Di 01. Dez 2026".
    pub fn short_date(self, date: NaiveDate) -> String {
        let wd = date.weekday().num_days_from_monday() as usize;
        let m = date.month0() as usize;
        match self {
            Self::English => date.format("%a %d %b %Y").to_string(),
            Self::German => format!(
                "{} {:02}. {} {}",
                WEEKDAYS_SHORT_DE[wd],
                date.day(),
                MONTHS_SHORT_DE[m],
                date.year()
            ),
            Self::French => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_FR[wd],
                date.day(),
                MONTHS_SHORT_FR[m],
                date.year()
            ),
            Self::Spanish => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_ES[wd],
                date.day(),
                MONTHS_SHORT_ES[m],
                date.year()
            ),
            Self::Italian => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_IT[wd],
                date.day(),
                MONTHS_SHORT_IT[m],
                date.year()
            ),
            Self::Portuguese => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_PT[wd],
                date.day(),
                MONTHS_SHORT_PT[m],
                date.year()
            ),
            Self::Dutch => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_NL[wd],
                date.day(),
                MONTHS_SHORT_NL[m],
                date.year()
            ),
            Self::Polish => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_PL[wd],
                date.day(),
                MONTHS_SHORT_PL[m],
                date.year()
            ),
            Self::Romanian => format!(
                "{} {:02} {} {}",
                WEEKDAYS_SHORT_RO[wd],
                date.day(),
                MONTHS_SHORT_RO[m],
                date.year()
            ),
        }
    }

    /// Calendar column heads, Monday first.
    pub fn weekday_heads(self) -> [&'static str; 7] {
        match self {
            Self::English => ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"],
            Self::German => WEEKDAYS_SHORT_DE,
            Self::French => WEEKDAYS_SHORT_FR,
            Self::Spanish => WEEKDAYS_SHORT_ES,
            Self::Italian => WEEKDAYS_SHORT_IT,
            Self::Portuguese => WEEKDAYS_SHORT_PT,
            Self::Dutch => WEEKDAYS_SHORT_NL,
            Self::Polish => WEEKDAYS_SHORT_PL,
            Self::Romanian => WEEKDAYS_SHORT_RO,
        }
    }

    /// Weekday abbreviation for the menu bar clock.
    pub fn menubar_weekday(self, index: usize) -> &'static str {
        const EN: [&str; 7] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
        match self {
            Self::English => EN[index % 7],
            Self::German => WEEKDAYS_SHORT_DE[index % 7],
            Self::French => WEEKDAYS_SHORT_FR[index % 7],
            Self::Spanish => WEEKDAYS_SHORT_ES[index % 7],
            Self::Italian => WEEKDAYS_SHORT_IT[index % 7],
            Self::Portuguese => WEEKDAYS_SHORT_PT[index % 7],
            Self::Dutch => WEEKDAYS_SHORT_NL[index % 7],
            Self::Polish => WEEKDAYS_SHORT_PL[index % 7],
            Self::Romanian => WEEKDAYS_SHORT_RO[index % 7],
        }
    }

    /// 3-letter localized month abbreviation (`month` is 1..=12).
    pub fn menubar_month(self, month: u32) -> &'static str {
        const EN: [&str; 12] = [
            "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
        ];
        let idx = month.saturating_sub(1).min(11) as usize;
        match self {
            Self::English => EN[idx],
            Self::German => MONTHS_SHORT_DE[idx],
            Self::French => MONTHS_SHORT_FR[idx],
            Self::Spanish => MONTHS_SHORT_ES[idx],
            Self::Italian => MONTHS_SHORT_IT[idx],
            Self::Portuguese => MONTHS_SHORT_PT[idx],
            Self::Dutch => MONTHS_SHORT_NL[idx],
            Self::Polish => MONTHS_SHORT_PL[idx],
            Self::Romanian => MONTHS_SHORT_RO[idx],
        }
    }
}

/// The session language, read once from the environment. Unit tests start in
/// English whatever the developer's locale; [`set_test_session`] overrides it
/// for the calling test thread only.
pub fn session() -> Language {
    #[cfg(test)]
    {
        TEST_SESSION.with(|cell| cell.get())
    }
    #[cfg(not(test))]
    {
        static SESSION: OnceLock<Language> = OnceLock::new();
        *SESSION.get_or_init(Language::from_env)
    }
}

#[cfg(test)]
thread_local! {
    static TEST_SESSION: std::cell::Cell<Language> = const { std::cell::Cell::new(Language::English) };
}

/// Test-only: run the calling thread's shell in `language`.
#[cfg(test)]
pub fn set_test_session(language: Language) {
    TEST_SESSION.with(|cell| cell.set(language));
}

/// Translate a msgid in the session language.
pub fn t(msgid: &str) -> &str {
    session().tr(msgid)
}

/// Translate a template in the session language and fill its holes.
pub fn tf(template: &str, args: &[&dyn Display]) -> String {
    session().trf(template, args)
}

/// Replace `{}` / `{name}` holes left to right; extra holes stay empty.
pub fn fill(template: &str, args: &[&dyn Display]) -> String {
    let mut out = String::with_capacity(template.len() + 16);
    let mut rest = template;
    let mut next = args.iter();
    while let Some(open) = rest.find('{') {
        out.push_str(&rest[..open]);
        let tail = &rest[open..];
        match tail.find('}') {
            Some(close)
                if tail[1..close]
                    .chars()
                    .all(|c| c.is_ascii_alphanumeric() || c == '_') =>
            {
                if let Some(arg) = next.next() {
                    out.push_str(&arg.to_string());
                }
                rest = &tail[close + 1..];
            }
            _ => {
                out.push('{');
                rest = &tail[1..];
            }
        }
    }
    out.push_str(rest);
    out
}

/// A recipe's desktop/menu label is resolved by its key in the catalog: a
/// stock English label of a shell action ("My Computer") shows the session
/// wording ("Arbeitsplatz"); a rice's own custom label is kept verbatim.
pub fn recipe_label(language: Language, label: &str) -> String {
    language.tr(label).to_owned()
}

/// XP-era German Start menu wording, keyed by the recipe action id (O-3).
/// `None` means the English label is also used in German.
pub fn german_start_label(action: &str) -> Option<&'static str> {
    Some(match action {
        "internet" => "Internet",
        "email" => "E-Mail",
        "applications" => "Alle Programme",
        "settings" => "Systemsteuerung",
        "help" => "Hilfe und Support",
        "run" => "Ausführen...",
        "documents" => "Eigene Dateien",
        "computer" => "Arbeitsplatz",
        "pictures" => "Eigene Bilder",
        "music" => "Eigene Musik",
        "recent-documents" => "Zuletzt verwendete Dokumente",
        "printers" => "Drucker und Faxgeräte",
        "search" => "Suchen",
        "network" => "Netzwerkumgebung",
        "notifications" => "Benachrichtigungen",
        "turn-off" => "Ausschalten",
        "log-off" => "Abmelden",
        "lock" => "Sperren",
        "terminal" => "Terminal",
        _ => return None,
    })
}

const MONTHS_DE: [&str; 12] = [
    "Januar",
    "Februar",
    "März",
    "April",
    "Mai",
    "Juni",
    "Juli",
    "August",
    "September",
    "Oktober",
    "November",
    "Dezember",
];
const MONTHS_SHORT_DE: [&str; 12] = [
    "Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez",
];
const WEEKDAYS_DE: [&str; 7] = [
    "Montag",
    "Dienstag",
    "Mittwoch",
    "Donnerstag",
    "Freitag",
    "Samstag",
    "Sonntag",
];
const WEEKDAYS_SHORT_DE: [&str; 7] = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"];

fn german_table() -> &'static HashMap<&'static str, &'static str> {
    static TABLE: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    TABLE.get_or_init(|| CATALOG.iter().copied().collect())
}

const MONTHS_FR: [&str; 12] = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
];
const MONTHS_SHORT_FR: [&str; 12] = [
    "janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.",
    "déc.",
];
const WEEKDAYS_FR: [&str; 7] = [
    "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
];
const WEEKDAYS_SHORT_FR: [&str; 7] = ["lu", "ma", "me", "je", "ve", "sa", "di"];

const MONTHS_ES: [&str; 12] = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
];
const MONTHS_SHORT_ES: [&str; 12] = [
    "ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic",
];
const WEEKDAYS_ES: [&str; 7] = [
    "lunes",
    "martes",
    "miércoles",
    "jueves",
    "viernes",
    "sábado",
    "domingo",
];
const WEEKDAYS_SHORT_ES: [&str; 7] = ["lu", "ma", "mi", "ju", "vi", "sá", "do"];

const MONTHS_IT: [&str; 12] = [
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
];
const MONTHS_SHORT_IT: [&str; 12] = [
    "gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic",
];
const WEEKDAYS_IT: [&str; 7] = [
    "lunedì",
    "martedì",
    "mercoledì",
    "giovedì",
    "venerdì",
    "sabato",
    "domenica",
];
const WEEKDAYS_SHORT_IT: [&str; 7] = ["lu", "ma", "me", "gi", "ve", "sa", "do"];

const MONTHS_PT: [&str; 12] = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
];
const MONTHS_SHORT_PT: [&str; 12] = [
    "jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez",
];
const WEEKDAYS_PT: [&str; 7] = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
];
const WEEKDAYS_SHORT_PT: [&str; 7] = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];

const MONTHS_NL: [&str; 12] = [
    "januari",
    "februari",
    "maart",
    "april",
    "mei",
    "juni",
    "juli",
    "augustus",
    "september",
    "oktober",
    "november",
    "december",
];
const MONTHS_SHORT_NL: [&str; 12] = [
    "jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec",
];
const WEEKDAYS_NL: [&str; 7] = [
    "maandag",
    "dinsdag",
    "woensdag",
    "donderdag",
    "vrijdag",
    "zaterdag",
    "zondag",
];
const WEEKDAYS_SHORT_NL: [&str; 7] = ["ma", "di", "wo", "do", "vr", "za", "zo"];

const MONTHS_PL: [&str; 12] = [
    "stycznia",
    "lutego",
    "marca",
    "kwietnia",
    "maja",
    "czerwca",
    "lipca",
    "sierpnia",
    "września",
    "października",
    "listopada",
    "grudnia",
];
const MONTHS_SHORT_PL: [&str; 12] = [
    "sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru",
];
const WEEKDAYS_PL: [&str; 7] = [
    "poniedziałek",
    "wtorek",
    "środa",
    "czwartek",
    "piątek",
    "sobota",
    "niedziela",
];
const WEEKDAYS_SHORT_PL: [&str; 7] = ["pn", "wt", "śr", "cz", "pt", "so", "nd"];

const MONTHS_RO: [&str; 12] = [
    "ianuarie",
    "februarie",
    "martie",
    "aprilie",
    "mai",
    "iunie",
    "iulie",
    "august",
    "septembrie",
    "octombrie",
    "noiembrie",
    "decembrie",
];
const MONTHS_SHORT_RO: [&str; 12] = [
    "ian.", "feb.", "mar.", "apr.", "mai", "iun.", "iul.", "aug.", "sept.", "oct.", "nov.", "dec.",
];
const WEEKDAYS_RO: [&str; 7] = [
    "luni",
    "marți",
    "miercuri",
    "joi",
    "vineri",
    "sâmbătă",
    "duminică",
];
const WEEKDAYS_SHORT_RO: [&str; 7] = ["lu", "ma", "mi", "jo", "vi", "sâ", "du"];

/// Complete like the German catalog; in its own file for its size.
fn romanian_table() -> &'static HashMap<&'static str, &'static str> {
    static TABLE: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    TABLE.get_or_init(|| crate::ui_language_ro::CATALOG_RO.iter().copied().collect())
}

fn french_table() -> &'static HashMap<&'static str, &'static str> {
    static T: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    T.get_or_init(|| {
        HashMap::from([
            ("System Settings", "Réglages Système"),
            ("Control Center", "Centre de contrôle"),
            ("Notifications", "Notifications"),
            ("Do Not Disturb", "Ne pas déranger"),
            ("Wi-Fi", "Wi-Fi"),
            ("Bluetooth", "Bluetooth"),
            ("Sound", "Son"),
            ("Display", "Moniteur"),
            ("Keyboard", "Clavier"),
            ("Battery", "Batterie"),
            ("Lock Screen", "Écran verrouillé"),
            ("Log Out", "Fermer la session"),
            ("Restart", "Redémarrer"),
            ("Shut Down", "Éteindre"),
            ("Sleep", "Suspendre"),
            ("Cancel", "Annuler"),
            ("Trash", "Corbeille"),
            ("Desktop", "Bureau"),
            ("Documents", "Documents"),
            ("Downloads", "Téléchargements"),
            ("Pictures", "Images"),
            ("Music", "Musique"),
            ("Applications", "Applications"),
            ("Search", "Rechercher"),
            ("Remove Trash from Dock", "Retirer la Corbeille du Dock"),
            ("Show Trash", "Afficher la Corbeille"),
            ("Show Running Apps", "Afficher les apps actives"),
            ("Show App Indicators", "Afficher les indicateurs"),
            ("Add to Desktop", "Ajouter au Bureau"),
            ("Open", "Ouvrir"),
            ("Unlock", "Déverrouiller"),
            ("Password", "Mot de passe"),
        ])
    })
}

fn spanish_table() -> &'static HashMap<&'static str, &'static str> {
    static T: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    T.get_or_init(|| {
        HashMap::from([
            ("System Settings", "Ajustes del Sistema"),
            ("Control Center", "Centro de control"),
            ("Notifications", "Notificaciones"),
            ("Do Not Disturb", "No molestar"),
            ("Sound", "Sonido"),
            ("Display", "Pantalla"),
            ("Keyboard", "Teclado"),
            ("Battery", "Batería"),
            ("Lock Screen", "Pantalla de bloqueo"),
            ("Log Out", "Cerrar sesión"),
            ("Restart", "Reiniciar"),
            ("Shut Down", "Apagar"),
            ("Sleep", "Suspender"),
            ("Cancel", "Cancelar"),
            ("Trash", "Papelera"),
            ("Desktop", "Escritorio"),
            ("Documents", "Documentos"),
            ("Downloads", "Descargas"),
            ("Pictures", "Imágenes"),
            ("Music", "Música"),
            ("Applications", "Aplicaciones"),
            ("Search", "Buscar"),
            ("Remove Trash from Dock", "Quitar Papelera del Dock"),
            ("Show Trash", "Mostrar Papelera"),
            ("Show Running Apps", "Mostrar apps abiertas"),
            ("Show App Indicators", "Mostrar indicadores"),
            ("Add to Desktop", "Añadir al Escritorio"),
            ("Open", "Abrir"),
            ("Unlock", "Desbloquear"),
            ("Password", "Contraseña"),
        ])
    })
}

fn italian_table() -> &'static HashMap<&'static str, &'static str> {
    static T: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    T.get_or_init(|| {
        HashMap::from([
            ("System Settings", "Impostazioni di Sistema"),
            ("Control Center", "Centro di controllo"),
            ("Notifications", "Notifiche"),
            ("Do Not Disturb", "Non disturbare"),
            ("Sound", "Suono"),
            ("Display", "Schermo"),
            ("Keyboard", "Tastiera"),
            ("Battery", "Batteria"),
            ("Lock Screen", "Schermata di blocco"),
            ("Log Out", "Esci"),
            ("Restart", "Riavvia"),
            ("Shut Down", "Spegni"),
            ("Sleep", "Stop"),
            ("Cancel", "Annulla"),
            ("Trash", "Cestino"),
            ("Desktop", "Scrivania"),
            ("Documents", "Documenti"),
            ("Downloads", "Download"),
            ("Pictures", "Immagini"),
            ("Music", "Musica"),
            ("Applications", "Applicazioni"),
            ("Search", "Cerca"),
            ("Remove Trash from Dock", "Rimuovi Cestino dal Dock"),
            ("Show Trash", "Mostra Cestino"),
            ("Show Running Apps", "Mostra app attive"),
            ("Show App Indicators", "Mostra indicatori"),
            ("Add to Desktop", "Aggiungi alla Scrivania"),
            ("Open", "Apri"),
            ("Unlock", "Sblocca"),
            ("Password", "Password"),
        ])
    })
}

fn portuguese_table() -> &'static HashMap<&'static str, &'static str> {
    static T: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    T.get_or_init(|| {
        HashMap::from([
            ("System Settings", "Definições do Sistema"),
            ("Control Center", "Central de controlo"),
            ("Notifications", "Notificações"),
            ("Do Not Disturb", "Não incomodar"),
            ("Sound", "Som"),
            ("Display", "Monitor"),
            ("Keyboard", "Teclado"),
            ("Battery", "Bateria"),
            ("Lock Screen", "Ecrã bloqueado"),
            ("Log Out", "Terminar sessão"),
            ("Restart", "Reiniciar"),
            ("Shut Down", "Desligar"),
            ("Sleep", "Suspender"),
            ("Cancel", "Cancelar"),
            ("Trash", "Lixo"),
            ("Desktop", "Ambiente de trabalho"),
            ("Documents", "Documentos"),
            ("Downloads", "Transferências"),
            ("Pictures", "Imagens"),
            ("Music", "Música"),
            ("Applications", "Aplicações"),
            ("Search", "Pesquisar"),
            ("Remove Trash from Dock", "Remover Lixo da Dock"),
            ("Show Trash", "Mostrar Lixo"),
            ("Show Running Apps", "Mostrar apps abertas"),
            ("Show App Indicators", "Mostrar indicadores"),
            ("Add to Desktop", "Adicionar ao ambiente"),
            ("Open", "Abrir"),
            ("Unlock", "Desbloquear"),
            ("Password", "Palavra-passe"),
        ])
    })
}

fn dutch_table() -> &'static HashMap<&'static str, &'static str> {
    static T: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    T.get_or_init(|| {
        HashMap::from([
            ("System Settings", "Systeeminstellingen"),
            ("Control Center", "Bedieningspaneel"),
            ("Notifications", "Meldingen"),
            ("Do Not Disturb", "Niet storen"),
            ("Sound", "Geluid"),
            ("Display", "Beeldscherm"),
            ("Keyboard", "Toetsenbord"),
            ("Battery", "Batterij"),
            ("Lock Screen", "Toegangsscherm"),
            ("Log Out", "Log uit"),
            ("Restart", "Herstart"),
            ("Shut Down", "Zet uit"),
            ("Sleep", "Sluimerstand"),
            ("Cancel", "Annuleer"),
            ("Trash", "Prullenmand"),
            ("Desktop", "Bureaublad"),
            ("Documents", "Documenten"),
            ("Downloads", "Downloads"),
            ("Pictures", "Afbeeldingen"),
            ("Music", "Muziek"),
            ("Applications", "Apps"),
            ("Search", "Zoek"),
            ("Remove Trash from Dock", "Verwijder Prullenmand uit Dock"),
            ("Show Trash", "Toon Prullenmand"),
            ("Show Running Apps", "Toon actieve apps"),
            ("Show App Indicators", "Toon app-indicatoren"),
            ("Add to Desktop", "Zet op bureaublad"),
            ("Open", "Open"),
            ("Unlock", "Ontgrendel"),
            ("Password", "Wachtwoord"),
        ])
    })
}

fn polish_table() -> &'static HashMap<&'static str, &'static str> {
    static T: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    T.get_or_init(|| {
        HashMap::from([
            ("System Settings", "Ustawienia systemowe"),
            ("Control Center", "Centrum sterowania"),
            ("Notifications", "Powiadomienia"),
            ("Do Not Disturb", "Nie przeszkadzać"),
            ("Sound", "Dźwięk"),
            ("Display", "Ekran"),
            ("Keyboard", "Klawiatura"),
            ("Battery", "Bateria"),
            ("Lock Screen", "Ekran blokady"),
            ("Log Out", "Wyloguj"),
            ("Restart", "Uruchom ponownie"),
            ("Shut Down", "Wyłącz"),
            ("Sleep", "Uśpij"),
            ("Cancel", "Anuluj"),
            ("Trash", "Kosz"),
            ("Desktop", "Biurko"),
            ("Documents", "Dokumenty"),
            ("Downloads", "Pobrane"),
            ("Pictures", "Obrazy"),
            ("Music", "Muzyka"),
            ("Applications", "Aplikacje"),
            ("Search", "Szukaj"),
            ("Remove Trash from Dock", "Usuń Kosz z Docka"),
            ("Show Trash", "Pokaż Kosz"),
            ("Show Running Apps", "Pokaż uruchomione"),
            ("Show App Indicators", "Pokaż wskaźniki"),
            ("Add to Desktop", "Dodaj na biurko"),
            ("Open", "Otwórz"),
            ("Unlock", "Odblokuj"),
            ("Password", "Hasło"),
        ])
    })
}

/// Words that are the same in German; a catalog entry may repeat them.
pub const SAME_IN_GERMAN: &[&str] = &[
    "Bluetooth",
    "Offline",
    "Night Shift",
    "Touchpad",
    "Controller",
    "Touchscreen",
    "Name",
    "&Name",
    "Internet",
    "Terminal",
    "Status",
    "Text",
    "OK",
    "Esc",
    "System",
    "Name:",
    "Desktop",
    "Audio",
    "Filter",
    "Status",
    "Multimedia",
    "Kernel",
    "Launchpad",
];

/// English msgid → XP-era German. Sorted by area, not alphabetically.
pub const CATALOG: &[(&str, &str)] = &[
    // Start menu, footer and search.
    ("start", "Start"),
    ("All Programs", "Alle Programme"),
    ("All Programs: {}", "Alle Programme: {}"),
    ("All Programs ({})", "Alle Programme ({})"),
    ("Programs", "Programme"),
    ("Applications", "Anwendungen"),
    ("Terminal", "Terminal"),
    ("RiceSpice settings", "Systemsteuerung"),
    ("Control Panel", "Systemsteuerung"),
    ("Best match", "Höchste Übereinstimmung"),
    ("Top apps", "Top-Apps"),
    ("Recent", "Zuletzt verwendet"),
    ("Type here to search", "Zur Suche Text hier eingeben"),
    ("Open file location", "Dateispeicherort öffnen"),
    ("Most used", "Meistverwendet"),
    ("{}, most used", "{}, meistverwendet"),
    ("Notifications & actions", "Benachrichtigungen und Aktionen"),
    ("Power & sleep", "Netzbetrieb und Energiesparen"),
    ("Bluetooth & other devices", "Bluetooth- und andere Geräte"),
    ("Printers & scanners", "Drucker und Scanner"),
    ("Background", "Hintergrund"),
    ("Colors", "Farben"),
    ("Desktop icons", "Desktopsymbole"),
    ("Lockscreen", "Sperrbildschirm"),
    ("Themes", "Designs"),
    ("Taskbar", "Taskleiste"),
    ("Default apps", "Standard-Apps"),
    ("Your info", "Ihre Infos"),
    ("Sign-in options", "Anmeldeoptionen"),
    ("Language & region", "Sprache und Region"),
    ("Ease of Access", "Erleichterte Bedienung"),
    ("System updates", "Systemaktualisierungen"),
    ("Status", "Status"),
    ("Date & time", "Datum und Uhrzeit"),
    ("About", "Info"),
    ("Settings", "Einstellungen"),
    ("Doc", "Dok"),
    ("Pic", "Bld"),
    ("Set", "Ein"),
    ("Pwr", "Aus"),
    ("Night light", "Nachtmodus"),
    ("Focus assist", "Nicht stören"),
    ("Dark mode", "Dunkelmodus"),
    ("Screen snip", "Bildschirmausschnitt"),
    ("All settings", "Alle Einstellungen"),
    ("Action Center", "Info-Center"),
    (
        "Brightness cannot be changed here",
        "Helligkeit ist hier nicht einstellbar",
    ),
            ("Caps Lock is on", "Feststelltaste aktiv"),
            ("Shut down", "Herunterfahren"),
            ("Sign out", "Abmelden"),
            ("Shut Down RiceBowl", "RiceBowl herunterfahren"),
            ("Sign out of RiceBowl", "Von RiceBowl abmelden"),
            ("What do you want the computer to do?", "Was soll der Computer tun?"),
            ("The PC stays on but uses low power. Apps stay open.", "Der PC bleibt an, braucht aber wenig Strom. Apps bleiben offen."),
            ("Closes all apps and turns off the PC.", "Schließt alle Apps und schaltet den PC aus."),
            ("Closes all apps and restarts the PC.", "Schließt alle Apps und startet den PC neu."),
            ("Low power, apps stay open.", "Wenig Strom, Apps bleiben offen."),
            ("Power", "Ein/Aus"),
            ("Closes all apps, turns off the PC and turns it on again.", "Schließt alle Apps, schaltet den PC aus und wieder ein."),
            ("Closes your apps and signs you out.", "Schließt deine Apps und meldet dich ab."),
    ("Type your password", "Passwort eingeben"),
    ("Enter Password", "Passwort eingeben"),
    (
        "Touch the fingerprint reader or enter your password",
        "Fingerabdrucksensor berühren oder Passwort eingeben",
    ),
    ("Type your password or use your finger", "Passwort eingeben oder Finger auflegen"),
    ("To continue, type your password", "Zum Fortfahren Passwort eingeben"),
    ("or put your finger on the reader", "oder Finger auf den Sensor legen"),
    ("That did not work. Try again.", "Das hat nicht geklappt. Bitte erneut versuchen."),
    ("Fingerprint not recognized", "Fingerabdruck nicht erkannt"),
            ("Password", "Passwort"),
    ("Quiet", "Ruhemodus"),
    ("Browser", "Webbrowser"),
    ("Editor", "Texteditor"),
    ("Help and Support", "Hilfe und Support"),
    ("Help & Support", "Hilfe und Support"),
    ("Run...", "Ausführen..."),
    ("Run", "Ausführen"),
    ("RiceClip history", "RiceClip-Verlauf"),
    ("My Documents", "Eigene Dateien"),
    ("My Computer", "Arbeitsplatz"),
    ("My Pictures", "Eigene Bilder"),
    ("Home Folder", "Persönlicher Ordner"),
    ("Drives", "Laufwerke"),
    ("My Music", "Eigene Musik"),
    ("My Network", "Netzwerkumgebung"),
    ("My Network Places", "Netzwerkumgebung"),
    ("My Recent Documents", "Zuletzt verwendete Dokumente"),
    ("Recycle Bin", "Papierkorb"),
    ("Printers and Faxes", "Drucker und Faxgeräte"),
    ("Lock screen", "Computer sperren"),
    ("Lock", "Sperren"),
    ("Log out of RiceBowl", "Von RiceBowl abmelden"),
    ("Log out", "Abmelden"),
    ("Log out (N/A)", "Abmelden (n. v.)"),
    ("Log out (unavailable)", "Abmelden (nicht verfügbar)"),
    ("Log Off", "Abmelden"),
    ("Log off", "Abmelden"),
    ("Turn Off Computer", "Ausschalten"),
    ("Toggle Wi-Fi radio", "WLAN ein-/ausschalten"),
    ("Toggle Bluetooth radio", "Bluetooth ein-/ausschalten"),
    ("Toggle speaker mute", "Lautsprecher stumm schalten"),
    ("Volume +5%", "Lautstärke +5%"),
    ("Volume -5%", "Lautstärke -5%"),
    ("Notifications", "Benachrichtigungen"),
    ("Internet", "Internet"),
    ("E-mail", "E-Mail"),
    ("Search", "Suchen"),
    ("Unsupported", "Nicht unterstützt"),
    ("Menu", "Menü"),
    ("Find", "Suchen"),
    ("Find: {}", "Suchen: {}"),
    ("Find: {query}", "Suchen: {query}"),
    ("Find: ", "Suchen: "),
    ("Filter: ", "Filter: "),
    ("Filter: {}", "Filter: {}"),
    ("Saved", "Gespeichert"),
    ("Saved actions", "Gespeicherte Aktionen"),
    ("Saved actions: {}", "Gespeicherte Aktionen: {}"),
    ("Search: {}", "Suchen: {}"),
    ("Matches: {}  {}", "Treffer: {}  {}"),
    ("Clear", "Leeren"),
    ("Back", "Zurück"),
    ("Close", "Schließen"),
    ("Close menu", "Menü schließen"),
    ("All apps", "Alle Apps"),
    ("{}, tile", "{}, Kachel"),
    ("No matching apps", "Keine passenden Programme"),
    ("No installed apps", "Keine installierten Programme"),
    ("No matching actions", "Keine passenden Aktionen"),
    ("No saved actions", "Keine gespeicherten Aktionen"),
    ("No available actions", "Keine verfügbaren Aktionen"),
    ("No actions", "Keine Aktionen"),
    ("No favorites yet", "Noch keine Favoriten"),
    ("No pinned items", "Keine angehefteten Einträge"),
    ("No programs yet", "Noch keine Programme"),
    ("No installed programs", "Keine installierten Programme"),
    ("No matching programs", "Keine passenden Programme"),
    ("No recent documents", "Keine zuletzt verwendeten Dokumente"),
    ("No Pictures folder", "Kein Ordner „Eigene Bilder“"),
    ("No Music folder", "Kein Ordner „Eigene Musik“"),
    ("No folder", "Kein Ordner"),
    ("Checking…", "Prüfe…"),
    ("No service", "Kein Dienst"),
    ("No printers", "Keine"),
    ("No tool", "Kein Tool"),
    ("No web browser installed", "Kein Webbrowser installiert"),
    ("No e-mail app installed", "Kein E-Mail-Programm installiert"),
    ("No terminal installed", "Kein Terminal installiert"),
    (
        "No application launcher installed",
        "Kein Anwendungsstarter installiert",
    ),
    (
        "Selected application is no longer available",
        "Das ausgewählte Programm ist nicht mehr verfügbar",
    ),
    ("{}–{} of {}", "{}–{} von {}"),
    ("{first}–{last} of {total}", "{first}–{last} von {total}"),
    (
        "Showing {noun} {first} through {last} of {total}",
        "{noun} {first} bis {last} von {total}",
    ),
    ("{count} available {}", "{count} verfügbar: {}"),
    ("apps", "Programme"),
    ("app", "Programm"),
    ("actions", "Aktionen"),
    ("action", "Aktion"),
    (
        "Type to filter installed apps; Backspace edits; Enter opens the selected application; Escape returns to the menu",
        "Tippen filtert installierte Programme; Rücktaste bearbeitet; Eingabe öffnet das gewählte Programm; Esc kehrt zum Menü zurück",
    ),
    (
        "Searches programs, menu actions and recent documents, not file contents or the whole disk. Type to refine, Backspace deletes; F2 or right click saves an action",
        "Durchsucht Programme, Menüeinträge und zuletzt verwendete Dokumente, nicht Dateiinhalte oder die ganze Festplatte. Tippen verfeinert, Rücktaste löscht; F2 oder Rechtsklick speichert eine Aktion",
    ),
    (
        "Type to search; F2 or right click pins actions; F3 opens Saved",
        "Tippen sucht; F2 oder Rechtsklick heftet Aktionen an; F3 öffnet „Gespeichert“",
    ),
    (
        "F2 or right click removes saved actions; F3 returns to menu",
        "F2 oder Rechtsklick entfernt gespeicherte Aktionen; F3 kehrt zum Menü zurück",
    ),
    (" Status: {}.", " Status: {}."),
    (
        "Searches programs, menu actions and recent documents.",
        "Durchsucht Programme, Menüeinträge und zuletzt verwendete Dokumente.",
    ),
    (
        "Not file contents or the whole disk.",
        "Nicht Dateiinhalte und nicht die ganze Festplatte.",
    ),
    ("Find applications and actions", "Programme und Aktionen suchen"),
    ("Find applications & actions", "Programme und Aktionen suchen"),
    ("Clear search query", "Suchbegriff löschen"),
    ("Back to menu groups", "Zurück zu den Menügruppen"),
    ("Show saved actions", "Gespeicherte Aktionen anzeigen"),
    ("Filter installed apps", "Installierte Programme filtern"),
    ("Search applications and actions", "Programme und Aktionen suchen"),
    ("Lock screen (Start footer)", "Computer sperren (Startmenü)"),
    ("Log off (Start footer)", "Abmelden (Startmenü)"),
    ("Log off unavailable (Start footer)", "Abmelden nicht verfügbar (Startmenü)"),
    ("Open applications", "Programme öffnen"),
    ("Task View", "Taskansicht"),
    ("Esc: back", "Esc: zurück"),
    ("Esc: close", "Esc: schließen"),
    ("Enter open  Esc back", "Eingabe öffnen  Esc zurück"),
    ("Find  F2 Pin", "Suchen  F2 Anheften"),
    ("Enter: open  Esc: back", "Eingabe: öffnen  Esc: zurück"),
    ("Cannot pin this entry or Pinned list full", "Eintrag nicht anheftbar oder Liste voll"),
    ("Cannot save pins", "Angeheftete Einträge nicht gespeichert"),
    ("Action pinned", "Aktion angeheftet"),
    ("Pin removed", "Angeheftet entfernt"),
    ("Wait: {label}", "Warten: {label}"),
    ("Busy: {label}", "Beschäftigt: {label}"),
    ("Retry: {label}", "Wiederholen: {label}"),
    ("Not available yet", "Noch nicht verfügbar"),
    ("Log Off is unavailable in previews", "Abmelden ist in der Vorschau nicht verfügbar"),
    ("Hardware status unavailable", "Hardwarestatus nicht verfügbar"),
    ("Press Enter or click", "Eingabe drücken oder klicken"),
    ("Recent documents list unreadable", "Liste der zuletzt verwendeten Dokumente nicht lesbar"),
    ("{} submenu, {} programs", "Untermenü {}, {} Programme"),
    ("{} (asks for authorization)", "{} (fragt nach Berechtigung)"),
    ("{} (checking)", "{} (wird geprüft)"),
    ("{} (unavailable: {})", "{} (nicht verfügbar: {})"),
    (", selected", ", ausgewählt"),
    (", adjacent month", ", Nachbarmonat"),
    ("F2 Remove  F3 Back", "F2 Entfernen  F3 Zurück"),
    ("F2 Pin  F3 Saved", "F2 Anheften  F3 Gespeichert"),
    ("Find  Right/F2 Pin", "Suchen  Rechts/F2 Anheften"),
    ("Find  Right/F2 Pin  F3 Saved", "Suchen  Rechts/F2 Anheften  F3 Gespeichert"),
    ("F2 pins an action; F3 opens Saved.", "F2 heftet eine Aktion an; F3 öffnet „Gespeichert“."),
    // All Programs categories (freedesktop main categories).
    ("Accessories", "Zubehör"),
    ("Education", "Bildung"),
    ("Games", "Spiele"),
    ("Graphics", "Grafik"),
    ("Multimedia", "Multimedia"),
    ("Office", "Büro"),
    ("Programming", "Entwicklung"),
    ("System Tools", "Systemwerkzeuge"),
    ("Other", "Sonstige"),
    // Session dialogs (Turn Off, Log Off, Run, file dialogs, Help).
    ("Turn off computer", "Computer ausschalten"),
    ("Log Off RiceBowl", "Von RiceBowl abmelden"),
    ("Waiting for programs", "Warten auf Programme"),
    ("Waiting for:", "Warten auf:"),
    ("Stand By", "Standby"),
    ("Turn Off", "Ausschalten"),
    ("Restart", "Neu starten"),
    ("End Now", "Sofort beenden"),
    ("Cancel", "Abbrechen"),
    ("OK", "OK"),
    ("Rename", "Umbenennen"),
    ("Trash", "Papierkorb"),
    ("Rename File", "Datei umbenennen"),
    ("Move to Recycle Bin", "In den Papierkorb verschieben"),
    ("Command", "Befehl"),
    ("File name", "Dateiname"),
    ("Type a program name.", "Geben Sie den Namen eines Programms ein."),
    ("Edit the file name below.", "Ändern Sie unten den Dateinamen."),
    ("No shell expansion.", "Keine Shell-Erweiterung."),
    ("Existing files are protected.", "Vorhandene Dateien bleiben geschützt."),
    ("Open:", "Öffnen:"),
    // P2-3 Run dialog.
    (
        "Type a program name, or a folder or document path,",
        "Programmname oder Pfad eines Ordners/Dokuments,",
    ),
    ("and RiceBowl will open it for you.", "RiceBowl öffnet ihn für Sie."),
    (
        "Up/Down recalls earlier entries; no shell is used.",
        "Pfeil auf/ab: frühere Eingaben; keine Shell.",
    ),
    ("Browse...", "Durchsuchen..."),
    (
        "Browse needs zenity or kdialog installed",
        "Durchsuchen braucht zenity oder kdialog",
    ),
    ("Waiting for the file chooser...", "Warte auf die Dateiauswahl..."),
    ("That path cannot be used here", "Dieser Pfad ist hier nicht verwendbar"),
    ("The chosen path is not valid text", "Der gewählte Pfad ist kein gültiger Text"),
    ("The file chooser failed", "Die Dateiauswahl ist fehlgeschlagen"),
    (
        "The file chooser returned an unusable path",
        "Die Dateiauswahl lieferte einen unbrauchbaren Pfad",
    ),
    ("The file chooser could not start", "Die Dateiauswahl konnte nicht starten"),
    ("Name:", "Name:"),
    ("Type:", "Typ:"),
    (
        "Executes a command directly as your user.",
        "Führt einen Befehl direkt als Ihr Benutzer aus.",
    ),
    (
        "Rename stays within the Desktop; no overwrite.",
        "Umbenennen bleibt auf dem Desktop; nichts wird überschrieben.",
    ),
    (
        "Move this item to the Trash?",
        "Dieses Element in den Papierkorb legen?",
    ),
    (
        "Move this item to the Recycle Bin?",
        "Dieses Element in den Papierkorb verschieben?",
    ),
    (
        "Gio manages Trash. Cancel leaves the item intact.",
        "Gio verwaltet den Papierkorb. Abbrechen lässt das Element unverändert.",
    ),
    (
        "Start menu: All Programs lists installed apps.",
        "Startmenü: „Alle Programme“ zeigt installierte Programme.",
    ),
    (
        "Find searches real desktop entries and actions.",
        "„Suchen“ durchsucht echte Desktop-Einträge und Aktionen.",
    ),
    (
        "Double-click a shortcut to open it.",
        "Doppelklicken Sie auf eine Verknüpfung, um sie zu öffnen.",
    ),
    (
        "Right-click a shortcut for display options.",
        "Rechtsklick auf eine Verknüpfung zeigt Anzeigeoptionen.",
    ),
    (
        "Run starts typed commands without a shell.",
        "„Ausführen“ startet Befehle ohne Shell.",
    ),
    ("Checking what this computer allows...", "Prüfe, was dieser Computer erlaubt..."),
    ("Waiting for the system...", "Warte auf das System..."),
    ("Unavailable in preview sessions", "In der Vorschau nicht verfügbar"),
    (
        "The system will ask for authorization.",
        "Das System fragt nach einer Berechtigung.",
    ),
    (
        "End Now closes them without saving.",
        "„Sofort beenden“ schließt sie ohne Speichern.",
    ),
    (
        "Close your programs and end this session.",
        "Schließen Sie Ihre Programme und beenden Sie die Sitzung.",
    ),
    (
        "Hold Shift with Stand By to hibernate.",
        "Umschalt + Standby wechselt in den Ruhezustand.",
    ),
    (
        "Save your work before turning off.",
        "Speichern Sie Ihre Arbeit vor dem Ausschalten.",
    ),
    (
        "Hibernate is not available on this computer",
        "Ruhezustand ist auf diesem Computer nicht verfügbar",
    ),
    ("Not permitted on this system", "Auf diesem System nicht erlaubt"),
    ("Not supported by this computer", "Von diesem Computer nicht unterstützt"),
    ("The power service did not answer", "Der Energiedienst hat nicht geantwortet"),
    ("Power service unavailable", "Energiedienst nicht verfügbar"),
    ("Cancelled; nothing was changed", "Abgebrochen; nichts wurde geändert"),
    (
        "Request failed; nothing was confirmed",
        "Anfrage fehlgeschlagen; nichts wurde bestätigt",
    ),
    (
        "Permission denied; nothing was changed",
        "Zugriff verweigert; nichts wurde geändert",
    ),
    ("The system did not answer in time", "Das System hat nicht rechtzeitig geantwortet"),
    ("Pinned", "Angeheftet"),
    (
        "Close open programs first; nothing was changed",
        "Offene Programme zuerst schließen; nichts wurde geändert",
    ),
    (
        "Request refused; nothing was changed",
        "Anfrage abgelehnt; nichts wurde geändert",
    ),
    (
        "Command too long or contains control characters",
        "Befehl zu lang oder mit Steuerzeichen",
    ),
    ("Shell operators are not supported", "Shell-Operatoren werden nicht unterstützt"),
    ("Too many arguments", "Zu viele Argumente"),
    ("Unclosed quote or escape", "Offenes Anführungszeichen oder Escape"),
    ("Enter a program name", "Geben Sie einen Programmnamen ein"),
    (
        "Use an executable name or absolute path",
        "Programmname oder absoluten Pfad verwenden",
    ),
    ("Not a Run dialog", "Kein Ausführen-Dialog"),
    ("Program missing or denied", "Programm fehlt oder wurde verweigert"),
    ("Clipboard text rejected", "Text aus der Zwischenablage abgelehnt"),
    ("Clipboard unavailable", "Zwischenablage nicht verfügbar"),
    ("Clipboard has no text", "Zwischenablage enthält keinen Text"),
    ("Another file operation is running", "Ein anderer Dateivorgang läuft"),
    ("Invalid or unchanged file name", "Ungültiger oder unveränderter Dateiname"),
    (
        "A file with that name already exists",
        "Eine Datei mit diesem Namen ist bereits vorhanden",
    ),
    ("File changed; close and retry", "Datei geändert; schließen und erneut versuchen"),
    ("This file action is not allowed", "Dieser Dateivorgang ist nicht erlaubt"),
    (
        "Operation failed; check permissions",
        "Vorgang fehlgeschlagen; Berechtigungen prüfen",
    ),
    ("No XDG Desktop", "Kein XDG-Desktop"),
    ("No Desktop inventory", "Kein Desktop-Inhalt"),
    ("No Desktop folder", "Kein Desktop-Ordner"),
    ("No selected file", "Keine Datei ausgewählt"),
    ("Selected file disappeared", "Ausgewählte Datei ist verschwunden"),
    ("File changed", "Datei geändert"),
    ("File changed or access denied", "Datei geändert oder Zugriff verweigert"),
    ("No monitor available", "Kein Bildschirm verfügbar"),
    ("Display unavailable", "Anzeige nicht verfügbar"),
    ("Screen too small", "Bildschirm zu klein"),
    // Window/task menu.
    ("Restore", "Wiederherstellen"),
    ("Minimize", "Minimieren"),
    ("Maximize", "Maximieren"),
    // Desktop menus and properties.
    ("Open", "Öffnen"),
    ("Next display", "Nächster Bildschirm"),
    // Windows 10 desktop menus and dialogs.
    ("View", "Ansicht"),
    ("Sort by", "Sortieren nach"),
    ("Item type", "Elementtyp"),
    ("Date modified", "Änderungsdatum"),
    ("Display settings", "Anzeigeeinstellungen"),
    ("Personalize", "Anpassen"),
    ("Switch desktop design", "Desktop-Design wechseln"),
    ("Change Design...", "Design wechseln..."),
    ("Show desktop icons", "Desktopsymbole anzeigen"),
    ("Desktop icon settings", "Desktopsymboleinstellungen"),
    ("Empty Recycle Bin", "Papierkorb leeren"),
    ("Empty", "Leeren"),
    ("Delete", "Löschen"),
    ("Delete File", "Datei löschen"),
    ("This PC", "Dieser PC"),
    ("Documents", "Dokumente"),
    ("Permanently delete everything in the Recycle Bin?", "Alles im Papierkorb endgültig löschen?"),
    ("Deleted items cannot be restored.", "Gelöschte Elemente lassen sich nicht zurückholen."),
    ("Move this file to the Recycle Bin?", "Diese Datei in den Papierkorb verschieben?"),
    ("You can restore it from the Recycle Bin.", "Sie lässt sich aus dem Papierkorb wiederherstellen."),
    ("All displays", "Alle Bildschirme"),
    ("Reset position", "Position zurücksetzen"),
    ("Properties", "Eigenschaften"),
    ("Arrange Icons By Name", "Symbole nach Namen anordnen"),
    ("Arrange Icons By", "Symbole anordnen nach"),
    ("New", "Neu"),
    ("Name", "Name"),
    ("Text Document", "Textdokument"),
    ("Paste", "Einfügen"),
    ("&Paste", "Ein&fügen"),
    ("Auto Arrange", "Automatisch anordnen"),
    ("Auto &Arrange", "&Automatisch anordnen"),
    ("Show Desktop Icons", "Desktopsymbole anzeigen"),
    ("Show Desktop &Icons", "Desktopsymbole an&zeigen"),
    ("Copy of", "Kopie von"),
    ("Copy ({}) of", "Kopie ({}) von"),
    ("Refresh", "Aktualisieren"),
    // P2-4 menu mnemonics (`&` marks the underlined letter).
    ("&Restore", "&Wiederherstellen"),
    ("Mi&nimize", "Mi&nimieren"),
    ("Ma&ximize", "Ma&ximieren"),
    ("&Close", "&Schließen"),
    ("Move &Left", "Nach &links"),
    ("Move &Right", "Nach &rechts"),
    ("Add to &Quick Launch", "Zum &Schnellstart hinzufügen"),
    ("Remove from &Quick Launch", "Aus &Schnellstart entfernen"),
    ("Restore &Default Buttons", "Stan&dard wiederherstellen"),
    ("P&in to Start menu", "Ans Start&menü anheften"),
    ("Unp&in from Start menu", "Vom Start&menü lösen"),
    ("Make tile &wide", "&Breite Kachel"),
    ("Make tile &medium", "Mittlere &Kachel"),
    ("Pin to &taskbar", "An &Taskleiste anheften"),
    ("Add to &Desktop", "Zum &Desktop hinzufügen"),
    ("Open file &location", "Dateispeicher&ort öffnen"),
    ("&Remove from list", "Aus Liste &entfernen"),
    ("&Remove from Desktop", "Vom Desktop &entfernen"),
    ("&Uninstall", "Dei&nstallieren"),
    ("Uninstall", "Deinstallieren"),
    ("Unpin from &taskbar", "Von &Taskleiste lösen"),
    ("Close &all windows", "&Alle Fenster schließen"),
    ("Show &search box", "&Suchfeld anzeigen"),
    ("Show window &labels", "Fenster&titel anzeigen"),
    ("Show the &desktop", "&Desktop anzeigen"),
    ("Tas&k Manager", "Tas&k-Manager"),
    ("&Taskbar settings", "Taskleisteneinst&ellungen"),
    ("File Manager", "Dateimanager"),
    ("Arrange &Icons By", "&Symbole anordnen nach"),
    ("Refres&h", "A&ktualisieren"),
    ("Ne&w", "&Neu"),
    ("P&roperties", "&Eigenschaften"),
    ("&Name", "&Name"),
    ("&Size", "&Größe"),
    ("&Type", "&Typ"),
    ("&Modified", "G&eändert am"),
    ("&Folder", "&Ordner"),
    ("&Text Document", "&Textdokument"),
    ("&Open", "&Öffnen"),
    ("Open in Rice&Field", "In Rice&Field öffnen"),
    ("Re&name  (F2)", "&Umbenennen  (F2)"),
    ("Move to &Trash  (Del)", "&Löschen  (Entf)"),
    ("New Folder", "Neuer Ordner"),
    ("New Text Document", "Neues Textdokument"),
    ("Open in RiceField", "In RiceField öffnen"),
    ("Rename  (F2)", "Umbenennen  (F2)"),
    ("Move to Trash  (Del)", "Löschen  (Entf)"),
    ("Application", "Anwendung"),
    ("App launcher", "Programmstarter"),
    ("Terminal launcher", "Terminalstarter"),
    ("System action", "Systemaktion"),
    ("Virtual folder", "Virtueller Ordner"),
    ("Trash via Gio", "Papierkorb über Gio"),
    ("User folder", "Benutzerordner"),
    ("Documents via Gio", "Dokumente über Gio"),
    ("Computer via Gio", "Computer über Gio"),
    ("Network via Gio", "Netzwerk über Gio"),
    ("Shortcut", "Verknüpfung"),
    ("Supported action", "Unterstützte Aktion"),
    (
        "Desktop entry is not an executable file target",
        "Der Desktop-Eintrag verweist auf keine ausführbare Datei",
    ),
    ("Select exactly one Desktop item", "Genau ein Desktop-Element auswählen"),
    (
        "Use RiceField for this item or operation",
        "Für dieses Element oder diesen Vorgang RiceField verwenden",
    ),
    ("Unsupported file action", "Nicht unterstützter Dateivorgang"),
    ("File Properties", "Dateieigenschaften"),
    ("Desktop File", "Desktop-Datei"),
    ("File", "Datei"),
    ("Folder", "Ordner"),
    ("Launcher (inert)", "Starter (inaktiv)"),
    ("Symbolic link (inert)", "Symbolische Verknüpfung (inaktiv)"),
    ("Name: {name}", "Name: {name}"),
    ("Type: {kind}", "Typ: {kind}"),
    ("Size: {} bytes", "Größe: {} Byte"),
    ("Owner: UID {}", "Besitzer: UID {}"),
    ("Mode: {}", "Modus: {}"),
    ("Desktop", "Desktop"),
    ("Unknown", "Unbekannt"),
    ("Link", "Verknüpfung"),
    ("Apps", "Programme"),
    ("Bin", "Papierkorb"),
    ("Docs", "Dokumente"),
    ("Net", "Netzwerk"),
    ("Desktop shortcuts", "Desktopverknüpfungen"),
    ("File actions", "Dateiaktionen"),
    ("Shortcut properties", "Verknüpfungseigenschaften"),
    ("Name: {}; Type: {}; {}", "Name: {}; Typ: {}; {}"),
    ("Back to shortcut actions", "Zurück zu den Verknüpfungsaktionen"),
    ("Desktop actions", "Desktopaktionen"),
    ("Shortcut actions", "Verknüpfungsaktionen"),
    ("Desktop widgets", "Desktop-Widgets"),
    ("Luna shortcut", "Luna-Verknüpfung"),
    // Taskbar, tray and status popups.
    ("Click here to begin", "Klicken Sie hier, um zu beginnen"),
    ("Volume", "Lautstärke"),
    ("Brightness", "Helligkeit"),
    ("Mute", "Ton aus"),
    ("Muted", "Stumm"),
    ("Audio service", "Audiodienst"),
    ("unavailable", "nicht verfügbar"),
    ("N/A", "n. v."),
    (
        "Audio service (wpctl/pactl) not responding",
        "Audiodienst (wpctl/pactl) antwortet nicht",
    ),
    ("Audio service not responding", "Audiodienst antwortet nicht"),
    ("Bluetooth service answered unreadably", "Bluetooth-Dienst antwortete unlesbar"),
    ("No Bluetooth adapter found", "Kein Bluetooth-Adapter gefunden"),
    ("busctl (systemd) is not installed", "busctl (systemd) ist nicht installiert"),
    ("Bluetooth service (bluetoothd) not running", "Bluetooth-Dienst (bluetoothd) läuft nicht"),
    ("Change failed", "Änderung fehlgeschlagen"),
    ("No backlight", "Keine Hintergrund-"),
    ("device found", "beleuchtung gefunden"),
    ("Output device", "Ausgabegerät"),
    ("Sound settings", "Soundeinstellungen"),
    ("Sound settings...", "Soundeinstellungen..."),
    ("Bluetooth", "Bluetooth"),
    ("Bluetooth unavailable", "Bluetooth nicht verfügbar"),
    ("Bluetooth Settings", "Bluetooth-Einstellungen"),
    ("Bluetooth Settings...", "Bluetooth-Einstellungen..."),
    ("Wireless Networks", "Drahtlose Netzwerke"),
    ("Wireless Network Connection", "Drahtlose Netzwerkverbindung"),
    ("Connected", "Verbunden"),
    ("Connect", "Verbinden"),
    ("Disconnect", "Trennen"),
    ("Type the network key:", "Geben Sie den Netzwerkschlüssel ein:"),
    ("Enter: Connect   Esc: Cancel", "Eingabe: Verbinden   Esc: Abbrechen"),
    ("Turn Wi-Fi off", "WLAN ausschalten"),
    ("Turn Wi-Fi on", "WLAN einschalten"),
    ("Network Connections...", "Netzwerkverbindungen..."),
    ("Power Meter", "Energieanzeige"),
    ("Power Options", "Energieoptionen"),
    (
        "Network & Internet settings",
        "Netzwerk- und Interneteinstellungen",
    ),
    ("Network Settings...", "Netzwerkeinstellungen..."),
    ("Battery settings", "Akkueinstellungen"),
    ("Battery Settings...", "Batterieeinstellungen..."),
    (
        "Turn Wi-Fi on to see networks nearby.",
        "WLAN einschalten, um Netze in der Nähe zu sehen.",
    ),
    ("Power Options...", "Energieoptionen..."),
    ("Date and Time", "Datum und Uhrzeit"),
    ("Adjust Date/Time...", "Datum/Uhrzeit ändern..."),
    ("Taskbar Properties...", "Eigenschaften von Taskleiste..."),
    ("Keyboard Settings...", "Tastatureinstellungen..."),
    ("Keyboard layout", "Tastaturlayout"),
    ("Today", "Heute"),
    ("Esc to close", "Esc zum Schließen"),
    ("Esc", "Esc"),
    (
        "Wrong password: enter the network key again",
        "Falsches Passwort: Netzwerkschlüssel erneut eingeben",
    ),
    ("NetworkManager (nmcli) is not available", "NetworkManager (nmcli) ist nicht verfügbar"),
    ("NetworkManager could not list networks", "NetworkManager konnte keine Netzwerke auflisten"),
    (
        "Use Network Connections for this network",
        "Für dieses Netzwerk „Netzwerkverbindungen“ verwenden",
    ),
    (
        "Could not connect (a password may be needed: use Network Connections)",
        "Verbindung fehlgeschlagen (evtl. Kennwort nötig: „Netzwerkverbindungen“ verwenden)",
    ),
    ("No connected Wi-Fi device found", "Kein verbundenes WLAN-Gerät gefunden"),
    ("NetworkManager refused to disconnect", "NetworkManager hat das Trennen abgelehnt"),
    (
        "Could not connect to {ssid}: check the password and try again",
        "Keine Verbindung mit {ssid}: Kennwort prüfen und erneut versuchen",
    ),
    ("NetworkManager did not respond", "NetworkManager hat nicht geantwortet"),
    ("{} requires a network key", "{} erfordert einen Netzwerkschlüssel"),
    (
        "No Wi-Fi adapter or NetworkManager not running",
        "Kein WLAN-Adapter oder NetworkManager nicht aktiv",
    ),
    ("Wi-Fi is turned off", "WLAN ist ausgeschaltet"),
    ("No networks to show", "Keine Netzwerke zum Anzeigen"),
    (
        "Connect a Wi-Fi adapter or start NetworkManager, then open this window again.",
        "Schließen Sie einen WLAN-Adapter an oder starten Sie NetworkManager und öffnen Sie dieses Fenster erneut.",
    ),
    (
        "Use the button below to turn Wi-Fi on.",
        "Schalten Sie WLAN mit der Schaltfläche unten ein.",
    ),
    ("Scanning...", "Suche läuft..."),
    (
        "Networks in range will appear here.",
        "Netzwerke in Reichweite erscheinen hier.",
    ),
    (
        "The scan did not finish. Close and reopen this window to try again.",
        "Die Suche wurde nicht beendet. Fenster schließen und erneut öffnen.",
    ),
    (
        "No wireless network was found nearby.",
        "In der Nähe wurde kein drahtloses Netzwerk gefunden.",
    ),
    ("Secured", "Gesichert"),
    ("Open network", "Offenes Netz"),
    ("Known network", "Bekanntes Netz"),
    ("Use Stacks", "Stapel verwenden"),
    ("Sort By Name", "Nach Name sortieren"),
    ("Sort By Kind", "Nach Art sortieren"),
    ("Sort By Date Modified", "Nach Änderungsdatum sortieren"),
    ("Sort By Size", "Nach Größe sortieren"),
    ("Clean Up", "Aufräumen"),
    ("Show View Options", "Darstellungsoptionen einblenden"),
    (", known network", ", bekanntes Netz"),
    ("applying", "wird angewendet"),
    ("busy", "beschäftigt"),
    ("failed", "fehlgeschlagen"),
    ("Connecting to {}...", "Verbindung mit {} wird hergestellt..."),
    ("Disconnecting from {}...", "Verbindung mit {} wird getrennt..."),
    ("Scanning for wireless networks...", "Suche nach drahtlosen Netzwerken..."),
    ("No wireless networks in range", "Keine drahtlosen Netzwerke in Reichweite"),
    ("1 wireless network available", "1 drahtloses Netzwerk verfügbar"),
    ("{} wireless networks available", "{} drahtlose Netzwerke verfügbar"),
    ("{}, signal {}%", "{}, Signal {}%"),
    (", secured", ", gesichert"),
    (", open", ", offen"),
    (", connected", ", verbunden"),
    (", default", ", Standard"),
    ("Volume {}%", "Lautstärke {}%"),
    ("Brightness {}%", "Helligkeit {}%"),
    (
        "Volume unavailable: audio service (wpctl) not responding",
        "Lautstärke nicht verfügbar: Audiodienst (wpctl) antwortet nicht",
    ),
    (
        "Brightness unavailable: no backlight device",
        "Helligkeit nicht verfügbar: keine Hintergrundbeleuchtung",
    ),
    ("Output device {}{}", "Ausgabegerät {}{}"),
    ("Switching output device...", "Ausgabegerät wird gewechselt..."),
    ("Reading output devices...", "Ausgabegeräte werden gelesen..."),
    ("No output devices found", "Keine Ausgabegeräte gefunden"),
    (
        "Could not connect to {}",
        "Keine Verbindung mit {}",
    ),
    (
        "Could not disconnect from {}",
        "{} konnte nicht getrennt werden",
    ),
    ("Changing Bluetooth state...", "Bluetooth-Status wird geändert..."),
    ("Reading Bluetooth adapter...", "Bluetooth-Adapter wird gelesen..."),
    // Notification-area card (luna_notifications / luna_popups).
    ("Reading notifications...", "Benachrichtigungen werden gelesen..."),
    ("No new notifications", "Keine neuen Benachrichtigungen"),
    ("1 new notification", "1 neue Benachrichtigung"),
    ("{} new notifications", "{} neue Benachrichtigungen"),
    (
        "History is not available in this Mako version",
        "Der Verlauf ist in dieser Mako-Version nicht verfügbar",
    ),
    (
        "1 earlier notification in history",
        "1 frühere Benachrichtigung im Verlauf",
    ),
    (
        "{} earlier notifications in history",
        "{} frühere Benachrichtigungen im Verlauf",
    ),
    (
        "Do Not Disturb needs a full RiceBowl login",
        "Nicht stören erfordert eine vollständige RiceBowl-Anmeldung",
    ),
    (
        "Do Not Disturb: notification service not verified",
        "Nicht stören: Benachrichtigungsdienst nicht überprüft",
    ),
    (
        "Do Not Disturb needs the jq tool for this Mako version",
        "Nicht stören benötigt bei dieser Mako-Version das Programm jq",
    ),
    (
        "Do Not Disturb state could not be read",
        "Nicht-stören-Status konnte nicht gelesen werden",
    ),
    ("Do Not Disturb", "Nicht stören"),
    ("Do Not Disturb unavailable", "Nicht stören nicht verfügbar"),
    ("Clear all ({})", "Alle löschen ({})"),
    ("Clear all", "Alle löschen"),
    ("Notification Center...", "Benachrichtigungscenter..."),
    ("Notification Center", "Benachrichtigungscenter"),
    (
        "No RiceBowl notification service found",
        "Kein RiceBowl-Benachrichtigungsdienst gefunden",
    ),
    (
        "Notification service is not reachable",
        "Benachrichtigungsdienst nicht erreichbar",
    ),
    (
        "Notification service sent unreadable data",
        "Benachrichtigungsdienst lieferte unlesbare Daten",
    ),
    (
        "Notification service restarted; open again",
        "Benachrichtigungsdienst neu gestartet; erneut öffnen",
    ),
    (
        "Notifications could not be read",
        "Benachrichtigungen konnten nicht gelesen werden",
    ),
    ("RiceBowl command not found", "RiceBowl-Befehl nicht gefunden"),
    (
        "Do Not Disturb changed meanwhile; check again",
        "Nicht stören wurde zwischenzeitlich geändert; erneut prüfen",
    ),
    (
        "The change was not confirmed; check again",
        "Die Änderung wurde nicht bestätigt; erneut prüfen",
    ),
    (
        "Do Not Disturb could not be changed",
        "Nicht stören konnte nicht geändert werden",
    ),
    (
        "Notifications could not be cleared",
        "Benachrichtigungen konnten nicht gelöscht werden",
    ),
    ("Bluetooth is turned off", "Bluetooth ist ausgeschaltet"),
    ("No devices connected", "Keine Geräte verbunden"),
    ("1 device connected", "1 Gerät verbunden"),
    ("{} devices connected", "{} Geräte verbunden"),
    ("{}, connected", "{}, verbunden"),
    ("Turn Bluetooth off", "Bluetooth ausschalten"),
    ("Turn Bluetooth on", "Bluetooth einschalten"),
    (
        "Battery status unavailable: kernel supply not readable",
        "Akkustatus nicht verfügbar: Kernel-Angaben nicht lesbar",
    ),
    ("Charge: {}%", "Ladung: {}%"),
    ("State: {}", "Status: {}"),
    ("Time left: {}", "Restzeit: {}"),
    ("Full in: {}", "Voll in: {}"),
    ("Time left: not reported", "Restzeit: nicht gemeldet"),
    ("Time left: not applicable", "Restzeit: entfällt"),
    ("{} hr {} min", "{} Std. {} Min."),
    ("{} min", "{} Min."),
    ("Charging", "Wird geladen"),
    ("Discharging", "Wird entladen"),
    ("Fully charged", "Vollständig geladen"),
    ("Not charging", "Wird nicht geladen"),
    ("Applying...", "Wird angewendet..."),
    ("Hardware unavailable", "Hardware nicht verfügbar"),
    ("Control busy", "Steuerung beschäftigt"),
    ("Hardware backend disconnected", "Hardwaredienst getrennt"),
    ("Unavailable or denied", "Nicht verfügbar oder verweigert"),
    ("Action applied", "Aktion ausgeführt"),
    ("Audio status service not running", "Audiostatusdienst läuft nicht"),
    ("Status service not running", "Statusdienst läuft nicht"),
    ("Network status service is not running", "Netzwerkstatusdienst läuft nicht"),
    ("Wi-Fi change", "WLAN-Änderung"),
    ("Bluetooth change", "Bluetooth-Änderung"),
    // Status words, generic-panel controls and fallbacks (language-coverage audit).
    ("mute", "Stummschaltung"),
    ("volume change", "Lautstärkeänderung"),
    ("ready", "bereit"),
    ("Busy", "Beschäftigt"),
    ("Unavailable", "Nicht verfügbar"),
    ("Action failed", "Aktion fehlgeschlagen"),
    ("Failed", "Fehlgeschlagen"),
    ("Output device not selectable", "Ausgabegerät nicht wählbar"),
    ("Audio service refused the change", "Der Audiodienst hat die Änderung abgelehnt"),
    ("On", "Ein"),
    ("Off", "Aus"),
    ("Local", "Lokal"),
    ("Wait", "Warten"),
    ("BAT ?", "Akku ?"),
    ("N/A: {label}", "n. v.: {label}"),
    ("Unnamed program", "Unbenanntes Programm"),
    ("Window", "Fenster"),
    ("Active", "Aktiv"),
    ("Minimized", "Minimiert"),
    ("Maximized", "Maximiert"),
    ("Running", "Läuft"),
    ("{} windows", "{} Fenster"),
    ("+{} more", "+{} weitere"),
    ("RiceBowl desktop", "RiceBowl-Desktop"),
    ("Unnamed device", "Unbenanntes Gerät"),
    ("Not a Bluetooth adapter", "Kein Bluetooth-Adapter"),
    ("Bluetooth could not be turned on (blocked or refused)", "Bluetooth konnte nicht eingeschaltet werden (blockiert oder abgelehnt)"),
    ("Bluetooth radio could not be unblocked", "Der Bluetooth-Funk konnte nicht entsperrt werden"),
    ("rfkill is not installed", "rfkill ist nicht installiert"),
    ("Bluetooth adapter did not appear after unblocking", "Der Bluetooth-Adapter erschien nach dem Entsperren nicht"),
    ("Bluetooth could not be turned off", "Bluetooth konnte nicht ausgeschaltet werden"),
    ("Bluetooth did not change state", "Bluetooth hat den Zustand nicht gewechselt"),
    ("Checking printers", "Drucker werden geprüft"),
    ("No printing service (CUPS) found", "Kein Druckdienst (CUPS) gefunden"),
    ("No printers found", "Keine Drucker gefunden"),
    ("No printer settings tool installed", "Kein Programm für Druckereinstellungen installiert"),
    ("Tray icons ({})", "Infobereichsymbole ({})"),
    ("Previous", "Zurück"),
    ("Next", "Weiter"),
    ("Next >", "Weiter >"),
    ("First page", "Erste Seite"),
    ("Last page", "Letzte Seite"),
    ("Previous page", "Vorherige Seite"),
    ("Next page", "Nächste Seite"),
    ("Close tray menu", "Infobereichsmenü schließen"),
    ("System tray overflow", "Weitere Infobereichsymbole"),
    ("Previous tray page", "Vorherige Infobereichseite"),
    ("Next tray page", "Nächste Infobereichseite"),
    ("Close tray", "Infobereich schließen"),
    ("Separator", "Trennlinie"),
    ("Clock {}, open calendar", "Uhr {}, Kalender öffnen"),
    ("Clock {}, open Date and Time", "Uhr {}, Datum und Uhrzeit öffnen"),
    ("System tray: {}", "Infobereich: {}"),
    ("Network: {}", "Netzwerk: {}"),
    ("Audio: {}", "Audio: {}"),
    ("Bluetooth: {}", "Bluetooth: {}"),
    ("Keyboard layout: {}", "Tastaturlayout: {}"),
    ("Battery: {}", "Akku: {}"),
    ("Network: {}, Audio: {}", "Netzwerk: {}, Audio: {}"),
    ("Time: {}", "Uhrzeit: {}"),
    ("Date: {}", "Datum: {}"),
    ("Calendar {}", "Kalender {}"),
    ("Previous month", "Vorheriger Monat"),
    ("Next month", "Nächster Monat"),
    ("Go to today", "Gehe zu heute"),
    ("Clock", "Uhr"),
    ("Date", "Datum"),
    ("System", "System"),
    ("Network", "Netzwerk"),
    ("Audio", "Audio"),
    ("Battery", "Akku"),
    ("Text", "Text"),
    ("Action", "Aktion"),
    ("RicePlate panel on monitor {}", "RicePlate-Leiste auf Bildschirm {}"),
    ("Keep in Dock", "Im Dock behalten"),
    ("Drag here to keep in Dock", "Hierher ziehen, um im Dock zu behalten"),
    ("Drag here to put on the Desktop", "Hierher ziehen für den Schreibtisch"),
    ("Release to put on the Desktop", "Loslassen für den Schreibtisch"),
    ("Release to keep in Dock", "Loslassen, um im Dock zu behalten"),
    ("Remove from Dock", "Aus dem Dock entfernen"),
    ("Show in File Manager", "Im Dateimanager anzeigen"),
    ("Quit", "Beenden"),
    ("Open Trash", "Papierkorb öffnen"),
    ("Add to Desktop", "Auf den Schreibtisch hinzufügen"),
    ("Remove Trash from Dock", "Papierkorb aus dem Dock entfernen"),
    ("Show Trash", "Papierkorb anzeigen"),
    ("Show Running Apps", "Laufende Apps anzeigen"),
    ("Show App Indicators", "App-Indikatoren anzeigen"),
    ("Home", "Persönlich"),
    ("Pictures", "Bilder"),
    ("Music", "Musik"),
    ("Turn Hiding On", "Automatisch ausblenden ein"),
    ("Turn Hiding Off", "Automatisch ausblenden aus"),
    ("Turn Magnification On", "Vergrößerung ein"),
    ("Turn Magnification Off", "Vergrößerung aus"),
    ("Position: Bottom", "Position: Unten"),
    ("Position: Left", "Position: Links"),
    ("Position: Right", "Position: Rechts"),
    // Meridian Menu Bar & modals (M4)
    ("Files", "Dateien"),
    ("About This Computer", "Über diesen Computer"),
    ("System Settings...", "Systemeinstellungen..."),
    ("Force Quit...", "Sofort beenden..."),
    ("Sleep", "Ruhezustand"),
    ("Restart...", "Neustart..."),
    ("Shut Down...", "Ausschalten..."),
    ("Lock Screen", "Bildschirm sperren"),
    ("Log Out {}...", "{} abmelden..."),
    ("About {}", "Über {}"),
    ("Hide {}", "{} ausblenden"),
    ("Hide Others", "Andere ausblenden"),
    ("Show All", "Alle einblenden"),
    ("Quit {}", "{} beenden"),
    ("New Window", "Neues Fenster"),
    ("Close Window", "Fenster schließen"),
    ("Zoom", "Zoomen"),
    ("Tile Window to Left of Screen", "Fenster links anordnen"),
    ("Tile Window to Right of Screen", "Fenster rechts anordnen"),
    ("Bring All to Front", "Alle nach vorne bringen"),
    ("No description available.", "Keine Beschreibung verfügbar."),
    ("Hostname", "Rechnername"),
    ("Operating System", "Betriebssystem"),
    ("Kernel", "Kernel"),
    ("Processor", "Prozessor"),
    ("Memory", "Arbeitsspeicher"),
    ("Display", "Anzeige"),
    ("Force Quit Applications", "Programme sofort beenden"),
    ("Select an application to close its windows.", "Wählen Sie ein Programm aus, um seine Fenster zu schließen."),
    ("No running applications.", "Keine laufenden Programme."),
    ("Force Quit", "Sofort beenden"),
    ("Control Center", "Kontrollzentrum"),
    ("Super+Alt+Left", "Super+Alt+Links"),
    ("Super+Alt+Right", "Super+Alt+Rechts"),
    // Meridian M5: App Switcher, Mission Control, Spaces, Hot Corners
    ("Space {}", "Schreibtisch {}"),
    ("Desktop {}", "Desktop {}"),
    ("New desktop", "Neuer Desktop"),
    ("Add Space", "Schreibtisch hinzufügen"),
    ("Remove Space", "Schreibtisch entfernen"),
    ("No open windows", "Keine offenen Fenster"),
    ("Press Esc to close", "Esc zum Schließen drücken"),
    ("Mission Control", "Fensterübersicht"),
    // Meridian M6: Control Center
    ("Wi-Fi", "WLAN"),
    ("Focus", "Fokus"),
    ("Dark Mode", "Dunkelmodus"),
    ("Night Shift", "Night Shift"),
    ("Light Mode", "Hellmodus"),
    ("Sound", "Ton"),
    ("Keyboard Brightness", "Tastaturhelligkeit"),
    ("Now Playing", "Aktuelle Wiedergabe"),
    ("Loading...", "Wird geladen..."),
    ("Media", "Medien"),
    ("Paused", "Pausiert"),
    ("Playing", "Wiedergabe"),
    // Meridian M7: Spotlight, Launchpad, Notification Center
    ("Spotlight Search", "Spotlight-Suche"),
    ("Meridian menu bar", "Meridian-Menüleiste"),
    ("RiceBowl menu", "RiceBowl-Menü"),
    ("Notification Center, {}", "Mitteilungszentrale, {}"),
    ("Meridian Dock", "Meridian-Dock"),
    ("Search applications", "Anwendungen durchsuchen"),
    ("App Switcher", "App-Umschalter"),
    ("Log Out", "Abmelden"),
    ("Search apps, settings, recent files, or math...", "Programme, Einstellungen, Dateien oder Rechnungen..."),
    ("Calculator", "Rechner"),
    ("Recent Document", "Zuletzt verwendet"),
    ("No results", "Keine Ergebnisse"),
    ("Enter: Open   Super+Enter: Show in File Manager", "Enter: Öffnen   Super+Enter: Im Dateimanager"),
    ("Launchpad", "Launchpad"),
    ("Search applications...", "Programme suchen..."),
    ("No notifications", "Keine Benachrichtigungen"),
    ("Clear All", "Alle löschen"),
    ("Earlier", "Früher"),
    ("Displays", "Bildschirme"),
    ("Accessibility", "Barrierefreiheit"),
    ("Date & Time", "Datum & Uhrzeit"),
    ("Appearance", "Erscheinungsbild"),
    ("Language & Region", "Sprache & Region"),
    ("Users", "Benutzer"),
    ("Updates", "Aktualisierungen"),
    ("Printers", "Drucker"),
    ("Keyboard & Mouse", "Tastatur & Maus"),
    ("System Settings", "Systemeinstellungen"),
    ("Desktop & Screen Saver", "Schreibtisch & Bildschirmschoner"),
    ("Users & Groups", "Benutzer & Gruppen"),
    ("Fingerprint", "Fingerabdruck"),
    ("Keyboard", "Tastatur"),
    ("Input", "Eingabe"),
    ("Mouse", "Maus"),
    ("Touchpad", "Touchpad"),
    ("Controller", "Controller"),
    ("Touchscreen", "Touchscreen"),
    ("Keyboard shortcuts", "Tastenkombinationen"),
    ("Dock & Menu Bar", "Dock & Menüleiste"),
    ("General · About", "Allgemein · Über"),
    // Meridian M8: Desktop context menu, Get Info, Removable drives
    ("Get Info", "Informationen"),
    ("Change Desktop Background...", "Schreibtischhintergrund ändern..."),
    ("Move to Trash", "In den Papierkorb legen"),
    ("Duplicate", "Duplizieren"),
    ("Nothing playing", "Keine Wiedergabe"),
    // Power mode and next track in the quick menus of every rice
    ("Power mode", "Energiemodus"),
    ("Power Mode", "Energiemodus"),
    ("Power saver", "Sparen"),
    ("Balanced", "Ausgewogen"),
    ("Performance", "Leistung"),
    ("Next track", "Nächster Titel"),
    ("playerctl not installed", "playerctl nicht installiert"),
    ("Weather off \u{2014} set a place in Settings", "Wetter aus \u{2013} Ort in den Einstellungen festlegen"),
    ("Weather unavailable \u{2014} offline", "Wetter nicht verf\u{fc}gbar \u{2013} offline"),
    ("offline, {}", "Offline, {}"),
    ("{} min ago", "vor {} Min."),
    ("{} h ago", "vor {} Std."),
    ("{} d ago", "vor {} T."),
    ("Clear sky", "Klar"),
    ("Partly cloudy", "Teilweise bew\u{f6}lkt"),
    ("Cloudy", "Bew\u{f6}lkt"),
    ("Fog", "Nebel"),
    ("Rain", "Regen"),
    ("Snow", "Schnee"),
    ("Thunderstorm", "Gewitter"),
    ("Load", "Auslastung"),
    ("No battery", "Kein Akku"),
    ("Copy", "Kopieren"),
    ("&Copy", "&Kopieren"),
    ("Change Icon...", "Symbol ändern …"),
    ("Change &Icon...", "&Symbol ändern …"),
    ("Change icon...", "Symbol ändern …"),
    ("Eject", "Auswerfen"),
    ("Removable Drive", "Wechseldatenträger"),
    ("Kind", "Art"),
    ("Location", "Ort"),
    ("Size", "Größe"),
    ("Items", "Objekte"),
    ("Storage", "Speicher"),
    ("Offline", "Offline"),
    ("Sticky note", "Notizzettel"),
    ("Click to edit note", "Klicken zum Bearbeiten"),
    ("Break", "Pause"),
    ("Done!", "Fertig!"),
    ("Reset", "Zurücksetzen"),
    ("Not checked", "Nicht geprüft"),
    ("Up to date", "Aktuell"),
    ("No updates", "Keine Updates"),
    ("Security", "Sicherheit"),
    ("Click to check", "Klicken zum Prüfen"),
    ("Click to review", "Klicken zum Prüfen"),
    ("Click to install", "Klicken zum Installieren"),
];

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn locale_selection_is_exact_and_never_reinterprets_untrusted_prefixes() {
        for locale in ["de", "de_DE.UTF-8", "de-AT", "de:en", "de_DE@euro"] {
            assert_eq!(Language::parse(locale), Language::German, "{locale}");
        }
        for locale in ["C", "C.UTF-8", "en_US.UTF-8", "debug", "", "ja_JP", "en:de"] {
            assert_eq!(Language::parse(locale), Language::English, "{locale}");
        }
    }

    #[test]
    fn english_is_the_default_and_label_selects_by_language() {
        assert_eq!(Language::default(), Language::English);
        assert_eq!(Language::English.label("Volume", "Lautstärke"), "Volume");
        assert_eq!(Language::German.label("Volume", "Lautstärke"), "Lautstärke");
        assert_eq!(Language::English.tr("Volume"), "Volume");
        assert_eq!(Language::German.tr("Volume"), "Lautstärke");
        // Unknown text (an SSID, an app name) passes through unchanged.
        assert_eq!(Language::German.tr("HomeNet-5G"), "HomeNet-5G");
        assert_eq!(session(), Language::English);
        set_test_session(Language::German);
        assert_eq!(t("Cancel"), "Abbrechen");
        set_test_session(Language::English);
        assert_eq!(t("Cancel"), "Cancel");
    }

    #[test]
    fn catalog_is_unique_and_every_entry_is_really_german() {
        let mut seen = std::collections::HashSet::new();
        for (english, german) in CATALOG {
            assert!(seen.insert(*english), "duplicate msgid {english:?}");
            assert!(!german.is_empty(), "{english:?}");
            if english == german {
                assert!(
                    english.chars().all(|c| !c.is_alphabetic())
                        || SAME_IN_GERMAN
                            .iter()
                            .any(|word| english.trim_start().starts_with(word)),
                    "untranslated catalog entry {english:?}"
                );
            }
            // Templates keep the same holes, in the same order.
            let holes = |s: &str| {
                let mut out = Vec::new();
                let mut rest = s;
                while let Some(open) = rest.find('{') {
                    let close = rest[open..].find('}').map_or(rest.len(), |c| open + c);
                    out.push(rest[open..=close.min(rest.len() - 1)].to_owned());
                    rest = &rest[(close + 1).min(rest.len())..];
                }
                out
            };
            assert_eq!(holes(english), holes(german), "{english:?}");
        }
    }

    #[test]
    fn xp_era_wording_per_decision_o3() {
        let de = Language::German;
        for (english, german) in [
            ("My Computer", "Arbeitsplatz"),
            ("My Documents", "Eigene Dateien"),
            ("My Network", "Netzwerkumgebung"),
            ("Recycle Bin", "Papierkorb"),
            ("Turn Off", "Ausschalten"),
            ("Log Off", "Abmelden"),
            ("Control Panel", "Systemsteuerung"),
            ("My Recent Documents", "Zuletzt verwendete Dokumente"),
        ] {
            assert_eq!(de.tr(english), german);
        }
        assert_eq!(
            german_start_label("recent-documents"),
            Some("Zuletzt verwendete Dokumente")
        );
        assert_eq!(recipe_label(de, "My Computer"), "Arbeitsplatz");
        // A rice's own label is not a catalog key and stays verbatim.
        assert_eq!(recipe_label(de, "Console"), "Console");
    }

    #[test]
    fn fixed_german_date_tables_do_not_depend_on_libc_locales() {
        let day = NaiveDate::from_ymd_opt(2026, 12, 1).unwrap();
        assert_eq!(
            Language::English.long_date(day),
            "Tuesday, December 1, 2026"
        );
        assert_eq!(
            Language::German.long_date(day),
            "Dienstag, 1. Dezember 2026"
        );
        assert_eq!(Language::German.month_year(day, false), "Dezember 2026");
        assert_eq!(Language::German.month_year(day, true), "Dez 2026");
        assert_eq!(Language::English.month_year(day, false), "December 2026");
        assert_eq!(Language::German.short_date(day), "Di 01. Dez 2026");
        let march = NaiveDate::from_ymd_opt(2027, 3, 7).unwrap();
        assert_eq!(Language::German.long_date(march), "Sonntag, 7. März 2027");
        assert_eq!(
            Language::German.weekday_heads(),
            ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
        );
    }

    #[test]
    fn templates_fill_in_order_and_survive_translation() {
        assert_eq!(fill("Volume {}%", &[&42]), "Volume 42%");
        assert_eq!(
            Language::German.trf("Connecting to {}...", &[&"Cafe"]),
            "Verbindung mit Cafe wird hergestellt..."
        );
        assert_eq!(
            Language::German.trf("{first}–{last} of {total}", &[&1, &8, &20]),
            "1–8 von 20"
        );
        assert_eq!(fill("{ not a hole", &[]), "{ not a hole");
    }

    /// Language-coverage audit: status words, fallbacks and printer reasons
    /// that were English in a German session now reach the screen in German,
    /// and stay the stable English msgids in an English one.
    #[test]
    fn status_words_and_fallbacks_follow_the_session_language() {
        use crate::power::PowerStatus;
        use crate::start_backends::Printers;
        use crate::system_status::{Audio, BluetoothRadio, Network, WifiRadio};
        set_test_session(Language::German);
        assert_eq!(Network::Local.label(), "Lokal");
        assert_eq!(Network::Connecting.label(), "Warten");
        assert_eq!(Network::Offline.label(), "Aus");
        assert_eq!(WifiRadio::Enabled.label(), "Ein");
        assert_eq!(BluetoothRadio::Disabled.label(), "Aus");
        assert_eq!(Audio::Muted.label(), "Ton aus");
        assert_eq!(Audio::Unavailable.label(), "n. v.");
        assert_eq!(Audio::Volume(40).label(), "40%");
        assert_eq!(PowerStatus::Unknown.label(), "Akku ?");
        assert_eq!(
            crate::window_close::display_name("", ""),
            "Unbenanntes Programm"
        );
        assert_eq!(crate::task_groups::task_label("", ""), "Fenster");
        // The start-menu notice keeps the English msgid and is translated at paint time.
        for (reason, german) in [
            (Printers::Unknown, "Drucker werden geprüft"),
            (Printers::NoCups, "Kein Druckdienst (CUPS) gefunden"),
            (Printers::NoPrinters, "Keine Drucker gefunden"),
            (
                Printers::NoSettingsTool,
                "Kein Programm für Druckereinstellungen installiert",
            ),
        ] {
            assert_eq!(Language::German.tr(reason.reason()), german);
        }
        set_test_session(Language::English);
        assert_eq!(Network::Local.label(), "Local");
        assert_eq!(WifiRadio::Enabled.label(), "On");
        assert_eq!(Audio::Muted.label(), "Mute");
        assert_eq!(crate::window_close::display_name("", ""), "Unnamed program");
        assert_eq!(crate::task_groups::task_label("", ""), "Window");
    }

    /// The catalog is really wired: each Luna boundary speaks German in a
    /// German session (D-L1 … D-L6), and English stays byte-identical.
    #[test]
    fn german_session_reaches_every_luna_boundary() {
        use crate::{desktop_context, desktop_file_menu, luna_dialog, luna_popups, panel_tooltip};
        set_test_session(Language::German);
        // D-L1: recipe desktop labels resolved by key, custom labels kept.
        let style = crate::recipe::parse(
            include_str!("../../../examples/wayland/xp-luna-columns.json"),
            Some("xp-luna-columns"),
        )
        .unwrap();
        let labels: Vec<_> = style
            .desktop_icons
            .iter()
            .map(|icon| icon.label.as_str())
            .collect();
        for german in [
            "Arbeitsplatz",
            "Eigene Dateien",
            "Netzwerkumgebung",
            "Papierkorb",
        ] {
            assert!(labels.contains(&german), "{labels:?}");
        }
        // D-L2: task menu, desktop menus, tray popups.
        assert_eq!(crate::task_menu::Item::Restore.label(), "Wiederherstellen");
        assert_eq!(crate::task_menu::Item::Close.label(), "Schließen");
        assert_eq!(
            desktop_context::root_label(desktop_context::Action::Open),
            "Symbole nach Namen anordnen"
        );
        assert_eq!(desktop_file_menu::Item::Properties.label(), "Eigenschaften");
        assert_eq!(
            luna_popups::power_lines(None),
            ["Akkustatus nicht verfügbar: Kernel-Angaben nicht lesbar"]
        );
        assert_eq!(luna_popups::format_minutes(134), "2 Std. 14 Min.");
        // D-L3: clock tooltip from the fixed table.
        let day = NaiveDate::from_ymd_opt(2026, 12, 1).unwrap();
        assert_eq!(
            panel_tooltip::text(panel_tooltip::Target::Clock, day),
            "Dienstag, 1. Dezember 2026"
        );
        assert_eq!(
            panel_tooltip::text(panel_tooltip::Target::Start, day),
            "Klicken Sie hier, um zu beginnen"
        );
        // D-L4: session dialogs.
        assert_eq!(luna_dialog::Choice::StandBy.label(), "Standby");
        assert_eq!(luna_dialog::Choice::Restart.label(), "Neu starten");
        assert_eq!(luna_dialog::Choice::Cancel.label(), "Abbrechen");
        let dialog = luna_dialog::State::new(luna_dialog::Kind::LogOff);
        assert!(
            !dialog.session_status().is_ascii(),
            "{}",
            dialog.session_status()
        );
        set_test_session(Language::English);
        assert_eq!(crate::task_menu::Item::Restore.label(), "Restore");
        assert_eq!(
            panel_tooltip::text(panel_tooltip::Target::Clock, day),
            "Tuesday, December 1, 2026"
        );
    }

    /// String-table test: no English literal in a Luna UI path under `de`.
    /// Every UI-looking string literal in the Luna shell sources is either a
    /// catalog msgid (translated at its paint/AT-SPI boundary), German itself,
    /// an `(english, german)` pair, or a reviewed non-UI string below.
    #[test]
    fn no_english_literal_in_luna_ui_paths_under_german() {
        const SOURCES: &[(&str, &str)] = &[
            ("luna_popups.rs", include_str!("luna_popups.rs")),
            ("luna_start.rs", include_str!("luna_start.rs")),
            ("luna_dialog.rs", include_str!("luna_dialog.rs")),
            ("task_menu.rs", include_str!("task_menu.rs")),
            ("desktop_context.rs", include_str!("desktop_context.rs")),
            ("desktop_file_menu.rs", include_str!("desktop_file_menu.rs")),
            ("panel_tooltip.rs", include_str!("panel_tooltip.rs")),
            ("overlay_renderer.rs", include_str!("overlay_renderer.rs")),
            ("native_menu.rs", include_str!("native_menu.rs")),
            ("power.rs", include_str!("power.rs")),
            ("main.rs", include_str!("main.rs")),
        ];
        let missing = missing_literals(SOURCES);
        assert!(
            missing.is_empty(),
            "English UI literals without a German catalog entry:\n{}",
            missing.join("\n")
        );
    }

    /// Source files that are checked by `no_english_literal_in_luna_ui_paths_under_german`
    /// (listed there with `include_str!`) or reviewed as never drawing UI text.
    /// Every OTHER file in `src/` is scanned automatically, so a new module with
    /// an untranslated user-visible literal fails here without anyone having to
    /// remember to add it to a list. Reasons are per file:
    const REVIEWED_NO_UI_TEXT: &[(&str, &str)] = &[
        (
            "ui_language_ro.rs",
            "the Romanian catalog itself, checked for completeness on its own",
        ),
        (
            "crash_guard.rs",
            "argument and log messages of a process without a window",
        ),
        ("ui_language.rs", "the catalog itself"),
        ("night_shift.rs", "parses the fixed English status line printed by the Python CLI; no UI text"),
        ("recipe.rs", "recipe validation errors go to stderr / `de` CLI, never a shell surface"),
        ("luna_desktop_ipc.rs", "socket/directory safety errors for the local IPC"),
        ("menu_pins.rs", "private-file safety errors written to stderr"),
        ("quick_launch.rs", "private-file safety errors written to stderr"),
        ("menu_recents.rs", "private-file safety errors written to stderr"),
        ("icon_positions.rs", "private-file safety errors written to stderr"),
        ("output_watch.rs", "opt-in guard message on stderr"),
        ("supervisor.rs", "session supervisor IPC/wire errors, no shell surface"),
        ("supervisor_watchers.rs", "UPower/UDisks2 messages, translated at the call site with Language::label"),
        ("installed_apps.rs", "XDG .desktop keys and category ids"),
        ("ricepop.rs", "fixed failure literals of the notification host; ricepop_text::ERRORS translates them and ricepop_text has its own coverage test"),
        ("style_art.rs", "private asset validation errors on stderr"),
        ("ricepop_text.rs", "carries its own English/German pairs and ERRORS table, with a coverage test of its own"),
        ("brightness.rs", "errors dropped by the caller; the card shows only a generic failed state"),
        ("color_scheme.rs", "D-Bus portal method/signal names and stderr diagnostics only; no UI text"),
        ("wallpaper_layer.rs", "Wayland background layer and stderr diagnostics only; no UI text"),
        ("night_light.rs", "windowless gamma helper; stderr diagnostics only, no UI text"),
        ("controller.rs", "windowless input helper; stderr diagnostics only, no UI text"),
        ("lock_screen.rs", "Native lockscreen with German SDDM-matching UI strings and PAM status only"),
    ];

    #[test]
    fn no_english_literal_in_the_rest_of_the_shell_under_german() {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
        let linted_by_the_explicit_list = [
            "luna_popups.rs",
            "luna_start.rs",
            "luna_dialog.rs",
            "task_menu.rs",
            "desktop_context.rs",
            "desktop_file_menu.rs",
            "panel_tooltip.rs",
            "overlay_renderer.rs",
            "native_menu.rs",
            "power.rs",
            "main.rs",
        ];
        let mut files = Vec::new();
        for entry in std::fs::read_dir(&dir).expect("src directory") {
            let path = entry.expect("directory entry").path();
            let name = path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("")
                .to_owned();
            if path.extension().is_some_and(|e| e == "rs")
                && !linted_by_the_explicit_list.contains(&name.as_str())
                && !REVIEWED_NO_UI_TEXT.iter().any(|(file, _)| *file == name)
            {
                files.push((
                    name,
                    std::fs::read_to_string(&path).expect("readable source"),
                ));
            }
        }
        assert!(
            files.len() >= 10,
            "source scan found only {} files",
            files.len()
        );
        let borrowed: Vec<(&str, &str)> = files
            .iter()
            .map(|(n, s)| (n.as_str(), s.as_str()))
            .collect();
        let missing = missing_literals(&borrowed);
        assert!(
            missing.is_empty(),
            "English UI literals without a German catalog entry (translate them through \
             ui_language, or review the file into REVIEWED_NO_UI_TEXT / the literal into \
             NOT_UI):\n{}",
            missing.join("\n")
        );
        // The exclusion list must not rot: every reviewed file still exists.
        for (file, _reason) in REVIEWED_NO_UI_TEXT {
            assert!(
                dir.join(file).exists(),
                "reviewed file {file} no longer exists"
            );
        }
    }

    /// English/German pairs given to `Language::label` or `ui` in the sources.
    fn call_site_labels() -> Vec<(String, String)> {
        let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("src");
        let mut out = Vec::new();
        for entry in std::fs::read_dir(dir).expect("src directory") {
            let path = entry.expect("directory entry").path();
            if path.extension().is_none_or(|kind| kind != "rs") || path.ends_with("ui_language.rs")
            {
                continue;
            }
            let source = std::fs::read_to_string(&path).expect("readable source");
            let source = source.split("#[cfg(test)]\nmod tests").next().unwrap_or("");
            for marker in [".label(", ".ui("] {
                for call in source.split(marker).skip(1) {
                    let call = call.trim_start();
                    let Some(end) = call.starts_with('"').then(|| call.find(')')).flatten() else {
                        continue;
                    };
                    let mut found = string_literals(&call[..end].replace('\n', " ")).into_iter();
                    if let (Some(english), Some(german)) = (found.next(), found.next()) {
                        out.push((english, german));
                    }
                }
            }
        }
        assert!(out.len() > 60, "found only {} labels", out.len());
        out
    }

    /// UI-looking literals in `sources` that are neither catalogued, German,
    /// an `(english, german)` pair nor a reviewed non-UI string.
    fn missing_literals(sources: &[(&str, &str)]) -> Vec<String> {
        // Reviewed literals that are never shown as shell UI text: protocol
        // values, XDG directory names, internal errors and the fixed sample
        // notifications of the developer preview.
        const NOT_UI: &[&str] = &[
            "RiceBowl-Phantom-Icons",
            "RiceHub-Ten-Penguin",
            "Mint-Y",
            "Mint-L",
            "Yaru",
            "Humanity",
            "WhiteSur",
            "Paired",
            "MemTotal:",
            "MemAvailable:",
            // Property names of the power-profiles service.
            "Profile",
            "Profiles",
            "ActiveProfile",
            // Lines that wlr-randr prints and output_home reads.
            "Enabled: yes",
            "Enabled: no",
            "Active",
            "NeedsAttention",
            "Documents",
            "Downloads",
            "Pictures",
            "Music",
            "RiceBowl",
            "RiceField",
            "RiceSpice",
            "RicePop worker busy",
            "RicePop busy or unavailable",
            "Stale RicePop action; refresh",
            "Unknown or unsafe desktop command",
            "Native frame acknowledgement requires a RiceBowl-owned session",
            "Invalid native frame pipe descriptor",
            "Native frame pipe descriptor out of range",
            "Native frame pipe descriptor is not open",
            "Invalid native frame descriptor environment",
            "Calendar preview requires a native clock widget",
            "Portable fonts are now shared by the native notification center, with readable wrapping and paging.",
            "Open message",
            "New message from Alex",
            "Messages",
            "Calendar meeting reminder",
            "Calendar",
            "Download completed",
            "Taskotto",
            "System temperature warning",
            "Backup completed successfully",
            "Satella",
            "Bluetooth headphones paired",
            "Updates ready to install",
            "App?",
            "A message from RicePop",
            "XDG file",
            "Device",
            "Full",
            "PC",
            // Process output and D-Bus names parsed, never shown.
            "Volume:",
            "Volume: ",
            "Playing",
            "Paused",
            "Stopped",
            "Powered:",
            "Sinks:",
            "Powered",
            "Alias",
            "Address",
            "GetManagedObjects",
            "Accelerometer orientation changed:",
            "RicePlate",
            "RiceHub-Luna-Icons",
            "RiceBowl-Meridian-Icons",
            "Papirus",
            "Papirus-Dark",
            "Adwaita",
        ];
        let german: std::collections::HashSet<&str> = CATALOG
            .iter()
            .map(|(_, de)| *de)
            .chain((0..1).flat_map(|_| {
                [
                    "internet",
                    "email",
                    "applications",
                    "settings",
                    "help",
                    "run",
                    "documents",
                    "computer",
                    "pictures",
                    "music",
                    "recent-documents",
                    "printers",
                    "search",
                    "network",
                    "notifications",
                    "turn-off",
                    "log-off",
                    "lock",
                    "terminal",
                ]
                .into_iter()
                .filter_map(german_start_label)
            }))
            .collect();
        let mut missing = Vec::new();
        for (file, source) in sources {
            for (line_no, line, literal) in ui_literals(source) {
                let ok = german_table().contains_key(literal.as_str())
                    || german.contains(literal.as_str())
                    || NOT_UI.contains(&literal.as_str())
                    || line.contains(".label(\"")
                    || line.contains(".ui(\"")
                    || line.contains("RicePlate:")
                    || line.contains("println!");
                if !ok {
                    missing.push(format!("{file}:{line_no}: {literal:?}"));
                }
            }
        }
        missing
    }

    /// UI-looking literals outside `#[cfg(test)]` modules and comments.
    fn ui_literals(source: &str) -> Vec<(usize, String, String)> {
        let mut out = Vec::new();
        let mut test_depth: Option<i64> = None;
        let mut pending_test = false;
        for (index, line) in source.lines().enumerate() {
            let trimmed = line.trim_start();
            if trimmed.starts_with("#[cfg(test)]") {
                pending_test = true;
                continue;
            }
            if pending_test {
                pending_test = false;
                if line.contains('{') {
                    let depth = line.matches('{').count() as i64 - line.matches('}').count() as i64;
                    if depth > 0 {
                        test_depth = Some(depth);
                    }
                    continue;
                }
                if trimmed.ends_with(';') {
                    continue;
                }
            }
            if let Some(depth) = test_depth.as_mut() {
                *depth += line.matches('{').count() as i64 - line.matches('}').count() as i64;
                if *depth <= 0 {
                    test_depth = None;
                }
                continue;
            }
            if trimmed.starts_with("//")
                || [
                    "eprintln!",
                    "println!",
                    "debug_struct",
                    "panic!",
                    ".expect(",
                    "env::var",
                    "assert",
                ]
                .iter()
                .any(|skip| line.contains(skip))
            {
                continue;
            }
            for literal in string_literals(line) {
                let mut chars = literal.chars();
                let first_upper = chars.next().is_some_and(|c| c.is_ascii_uppercase());
                let has_lower = literal.chars().any(|c| c.is_ascii_lowercase());
                if first_upper && has_lower && !literal.contains(['/', '_', '=', '#', '\\']) {
                    out.push((index + 1, line.to_owned(), literal));
                }
            }
        }
        out
    }

    fn string_literals(line: &str) -> Vec<String> {
        let mut out = Vec::new();
        let bytes: Vec<char> = line.chars().collect();
        let mut i = 0;
        while i < bytes.len() {
            if bytes[i] == '\'' && i + 2 < bytes.len() && bytes[i + 2] == '\'' {
                i += 3;
                continue;
            }
            if bytes[i] == '"'
                && (i == 0 || !(bytes[i - 1].is_alphanumeric() || bytes[i - 1] == '#'))
            {
                let mut j = i + 1;
                let mut text = String::new();
                while j < bytes.len() && bytes[j] != '"' {
                    if bytes[j] == '\\' && j + 1 < bytes.len() {
                        text.push(bytes[j]);
                        text.push(bytes[j + 1]);
                        j += 2;
                        continue;
                    }
                    text.push(bytes[j]);
                    j += 1;
                }
                out.push(text);
                i = j + 1;
            } else {
                i += 1;
            }
        }
        out
    }

    #[test]
    fn romanian_covers_everything_the_german_catalog_does() {
        let table = romanian_table();
        assert_eq!(table.len(), crate::ui_language_ro::CATALOG_RO.len());
        let holes = |s: &str| {
            s.split('{')
                .skip(1)
                .map(|part| part.split('}').next().unwrap_or("").to_owned())
                .collect::<Vec<_>>()
        };
        let mut missing: Vec<&str> = CATALOG
            .iter()
            .map(|(english, _)| *english)
            .filter(|english| !table.contains_key(english))
            .collect();
        // Labels that carry their German text at the call site.
        for (english, _) in call_site_labels() {
            if !table.contains_key(english.as_str()) {
                missing.push(Box::leak(english.into_boxed_str()));
            }
        }
        assert!(missing.is_empty(), "no Romanian text: {missing:#?}");
        for (english, romanian) in crate::ui_language_ro::CATALOG_RO {
            assert!(!romanian.is_empty(), "{english:?}");
            assert!(
                !romanian.contains(['ş', 'ţ', 'Ş', 'Ţ']),
                "cedilla in {romanian:?}"
            );
            assert_eq!(holes(english), holes(romanian), "{english:?}");
        }
    }

    #[test]
    fn eu_languages_parse_dates_and_catalog() {
        let cases = [
            ("fr_FR.UTF-8", Language::French, "mardi", "décembre"),
            ("es_ES.UTF-8", Language::Spanish, "martes", "diciembre"),
            ("it_IT.UTF-8", Language::Italian, "martedì", "dicembre"),
            (
                "pt_PT.UTF-8",
                Language::Portuguese,
                "terça-feira",
                "dezembro",
            ),
            ("nl_NL.UTF-8", Language::Dutch, "dinsdag", "december"),
            ("pl_PL.UTF-8", Language::Polish, "wtorek", "grudnia"),
            ("ro_RO.UTF-8", Language::Romanian, "marți", "decembrie"),
        ];
        let d = NaiveDate::from_ymd_opt(2026, 12, 1).unwrap();
        for (locale, expected_lang, wd, month) in cases {
            let lang = Language::parse(locale);
            assert_eq!(lang, expected_lang);
            let long = lang.long_date(d);
            assert!(long.contains(wd) && long.contains(month), "{long}");
            assert_ne!(lang.tr("System Settings"), "System Settings");
        }
        assert_eq!(Language::parse("debug"), Language::English);
    }
}
