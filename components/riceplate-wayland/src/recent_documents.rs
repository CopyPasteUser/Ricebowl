//! "My Recent Documents" from the shared XDG `recently-used.xbel` (LX4).
//!
//! Read-only and bounded: the file is opened with `O_NOFOLLOW` (a symlinked
//! xbel is refused), must be a regular file of at most `MAX_BYTES`, and at
//! most `MAX_SCANNED` bookmarks are parsed. Only `file://` URIs are kept,
//! newest first, capped at `MAX_ITEMS`. Nothing is written; opening an
//! entry is the caller's fixed-argv `gio open <uri>`.

use std::{env, path::PathBuf};

pub const MAX_BYTES: u64 = 1024 * 1024;
pub const MAX_ITEMS: usize = 15;
const MAX_SCANNED: usize = 2000;
const MAX_URI: usize = 2048;
const MAX_LABEL: usize = 80;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Document {
    pub uri: String,
    /// Display name: the decoded file name, control characters removed.
    pub name: String,
    modified: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub enum Recent {
    #[default]
    NotLoaded,
    /// The file is missing, refused or malformed: an honest empty state.
    Unavailable(&'static str),
    Items(Vec<Document>),
}

pub fn xbel_path() -> Option<PathBuf> {
    env::var_os("XDG_DATA_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .or_else(|| env::var_os("HOME").map(|home| PathBuf::from(home).join(".local/share")))
        .filter(|path| path.is_absolute())
        .map(|path| path.join("recently-used.xbel"))
}

pub fn load() -> Recent {
    let Some(path) = xbel_path() else {
        return Recent::Unavailable("No recent documents");
    };
    load_from(&path)
}

pub fn load_from(path: &std::path::Path) -> Recent {
    match crate::start_backends::read_small(path, MAX_BYTES) {
        Some(text) => match parse(&text) {
            Some(items) if items.is_empty() => Recent::Unavailable("No recent documents"),
            Some(items) => Recent::Items(items),
            None => Recent::Unavailable("Recent documents list unreadable"),
        },
        None if path.exists() || path.symlink_metadata().is_ok() => {
            Recent::Unavailable("Recent documents list unreadable")
        }
        None => Recent::Unavailable("No recent documents"),
    }
}

fn attribute<'a>(tag: &'a str, name: &str) -> Option<&'a str> {
    let mut rest = tag;
    while let Some(at) = rest.find(name) {
        let before = rest[..at].chars().next_back();
        let after = &rest[at + name.len()..];
        if before.is_some_and(char::is_whitespace) {
            if let Some(value) = after.strip_prefix("=\"") {
                return value.split_once('"').map(|(value, _)| value);
            }
        }
        rest = after;
    }
    None
}

fn unescape(value: &str) -> String {
    value
        .replace("&quot;", "\"")
        .replace("&apos;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
}

fn percent_decode(value: &str) -> Option<String> {
    let bytes = value.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while index < bytes.len() {
        if bytes[index] == b'%' {
            let hex = value.get(index + 1..index + 3)?;
            out.push(u8::from_str_radix(hex, 16).ok()?);
            index += 3;
        } else {
            out.push(bytes[index]);
            index += 1;
        }
    }
    String::from_utf8(out).ok()
}

fn display_name(uri: &str) -> Option<String> {
    let path = percent_decode(uri.strip_prefix("file://")?)?;
    let name = path.rsplit('/').find(|part| !part.is_empty())?;
    let clean: String = name
        .chars()
        .filter(|ch| {
            !ch.is_control() && !matches!(ch, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}')
        })
        .take(MAX_LABEL)
        .collect();
    (!clean.trim().is_empty()).then_some(clean)
}

/// Decode a local `file:///...` URI to an absolute `PathBuf` (rejecting
/// control characters and non-absolute paths). Used by Spotlight Super+Enter.
pub fn uri_to_local_path(uri: &str) -> Option<PathBuf> {
    let rest = uri.strip_prefix("file://")?;
    if !rest.starts_with('/') {
        return None;
    }
    let decoded = percent_decode(rest)?;
    if decoded.chars().any(char::is_control) {
        return None;
    }
    let path = PathBuf::from(decoded);
    path.is_absolute().then_some(path)
}

/// `None` = not an xbel document. Malformed bookmarks are skipped.
pub fn parse(text: &str) -> Option<Vec<Document>> {
    if !text.contains("<xbel") {
        return None;
    }
    let mut items: Vec<Document> = Vec::new();
    for chunk in text.split("<bookmark").skip(1).take(MAX_SCANNED) {
        // Only the start tag; reject chunks that are not `<bookmark ...>`.
        if !chunk.starts_with(char::is_whitespace) {
            continue;
        }
        let Some(tag) = chunk.split_once('>').map(|(tag, _)| tag) else {
            continue;
        };
        let Some(href) = attribute(tag, "href").map(unescape) else {
            continue;
        };
        if href.len() > MAX_URI
            || !href.starts_with("file:///")
            || href.chars().any(|ch| ch.is_control() || ch == ' ')
        {
            continue;
        }
        let Some(name) = display_name(&href) else {
            continue;
        };
        let modified = attribute(tag, "visited")
            .or_else(|| attribute(tag, "modified"))
            .or_else(|| attribute(tag, "added"))
            .unwrap_or("")
            .chars()
            .take(40)
            .collect::<String>();
        if let Some(existing) = items.iter_mut().find(|item| item.uri == href) {
            if modified > existing.modified {
                existing.modified = modified;
            }
            continue;
        }
        items.push(Document {
            uri: href,
            name,
            modified,
        });
    }
    // ISO-8601 UTC stamps sort lexically; newest first, stable for ties.
    items.sort_by(|a, b| b.modified.cmp(&a.modified));
    items.truncate(MAX_ITEMS);
    Some(items)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn bookmark(uri: &str, stamp: &str) -> String {
        format!(
            "<bookmark href=\"{uri}\" added=\"{stamp}\" modified=\"{stamp}\" visited=\"{stamp}\">\n<info/></bookmark>\n"
        )
    }

    #[test]
    fn newest_local_documents_first_with_decoded_names() {
        let text = format!(
            "<?xml version=\"1.0\"?>\n<xbel version=\"1.0\">\n{}{}{}{}</xbel>",
            bookmark("file:///home/u/Report%20Q3.odt", "2026-11-01T10:00:00Z"),
            bookmark("https://example.com/x", "2026-11-29T10:00:00Z"),
            bookmark("file:///home/u/a&amp;b.txt", "2026-11-20T10:00:00Z"),
            bookmark("file:///home/u/Report%20Q3.odt", "2026-11-25T10:00:00Z"),
        );
        let items = parse(&text).unwrap();
        let names: Vec<_> = items.iter().map(|item| item.name.as_str()).collect();
        assert_eq!(names, ["Report Q3.odt", "a&b.txt"]);
        assert_eq!(items[1].uri, "file:///home/u/a&b.txt");
    }

    #[test]
    fn malformed_huge_and_symlinked_lists_are_safe() {
        assert_eq!(parse("not xml"), None);
        let broken = "<xbel><bookmark href=\"file:///x%ZZ\"></bookmark><bookmarkfoo href=\"file:///y\"><bookmark href=\"file:///ctl\u{7}\"><bookmark href=\"file:///ok.txt\"";
        assert!(parse(broken).unwrap().is_empty());
        let many: String = (0..5000)
            .map(|n| {
                bookmark(
                    &format!("file:///d/{n}.txt"),
                    &format!("2026-01-01T00:{:02}:00Z", n % 60),
                )
            })
            .collect();
        let items = parse(&format!("<xbel>{many}</xbel>")).unwrap();
        assert_eq!(items.len(), MAX_ITEMS);

        let dir = env::temp_dir().join(format!("rb-xbel-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let real = dir.join("real.xbel");
        std::fs::write(
            &real,
            format!(
                "<xbel>{}</xbel>",
                bookmark("file:///d/a.txt", "2026-01-01T00:00:00Z")
            ),
        )
        .unwrap();
        assert!(matches!(load_from(&real), Recent::Items(items) if items.len() == 1));
        let link = dir.join("recently-used.xbel");
        std::os::unix::fs::symlink(&real, &link).unwrap();
        assert_eq!(
            load_from(&link),
            Recent::Unavailable("Recent documents list unreadable")
        );
        let huge = dir.join("huge.xbel");
        std::fs::write(&huge, vec![b' '; (MAX_BYTES + 1) as usize]).unwrap();
        assert_eq!(
            load_from(&huge),
            Recent::Unavailable("Recent documents list unreadable")
        );
        assert_eq!(
            load_from(&dir.join("missing.xbel")),
            Recent::Unavailable("No recent documents")
        );
        std::fs::write(&real, "<xbel></xbel>").unwrap();
        assert_eq!(load_from(&real), Recent::Unavailable("No recent documents"));
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
