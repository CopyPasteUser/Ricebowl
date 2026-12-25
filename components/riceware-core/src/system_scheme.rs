//! Shared light/dark color-scheme parsing for Riceware apps.

/// Parse a `RICEBOWL_COLOR_SCHEME` / portal preference string (`Some(true)` = dark).
pub fn parse_color_scheme(value: &str) -> Option<bool> {
    match value.trim().to_ascii_lowercase().as_str() {
        "prefer-dark" | "dark" | "1" => Some(true),
        "prefer-light" | "light" | "0" => Some(false),
        _ => None,
    }
}

/// Read the desktop color scheme from `RICEBOWL_COLOR_SCHEME` or `GTK_THEME`.
pub fn env_color_scheme() -> Option<bool> {
    if let Ok(val) = std::env::var("RICEBOWL_COLOR_SCHEME")
        && let Some(parsed) = parse_color_scheme(&val)
    {
        return Some(parsed);
    }
    if let Ok(theme) = std::env::var("GTK_THEME") {
        let low = theme.to_ascii_lowercase();
        if low.ends_with(":dark") || low.contains("-dark") {
            return Some(true);
        }
        if low.ends_with(":light") || low.contains("-light") {
            return Some(false);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_scheme_tokens() {
        assert_eq!(parse_color_scheme("prefer-dark"), Some(true));
        assert_eq!(parse_color_scheme("prefer-light"), Some(false));
        assert_eq!(parse_color_scheme("default"), None);
    }
}
