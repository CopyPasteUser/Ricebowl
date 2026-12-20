# Security policy

Please report security issues through GitHub's private vulnerability reporting
feature rather than a public issue. Include a reproducible description and
affected component, but remove credentials, private logs and host identifiers.

MacRice is a user-local XFCE application suite. It does not need to run as root,
and its installer never changes firewall, VPN, network or other system settings.
Configuration backups remain private in the user's home directory.

Only install downloaded releases from the project's repository. If a required
system package is missing, install it through your distribution's package
manager after reviewing the command yourself.

## Wayland session and rice packs: threat model

This section covers the opt-in native Wayland session (labwc + RicePlate) and
the rice packs and recipes it loads. It does not cover the existing XFCE/X11
path, which keeps the policy above. Status: software-level design and local
tests; no external security review and no physical-laptop verification.

### What a rice pack is, and what it cannot do

A `.ricepack` is a ZIP of fixed, named entries: `ricepack.json`, `recipe.json`
and optionally one wallpaper PNG, up to three 48x48 icon PNGs and one TrueType
font (`ricebowl/de/pack.py`, `assets.py`, `style_assets.py`). Recipes are data
(`ricebowl/de/recipes.py`), never plugins.

* **No scripts, no code, no commands.** There is no entry type for a script,
  shell fragment, plugin, URL or executable path. Recipe actions come from
  closed vocabularies; a rice never supplies a command line. The labwc
  keybindings the Luna session writes use fixed strings from
  `ricebowl/de/luna_hotkeys.py` (the user can rebind keys, never choose a
  command), and RicePlate answers only a fixed list of private IPC requests.
  Importing a pack does not run anything from it.
* **Helper programs are data, validated twice.** The terminal, launcher and
  opener the session starts come from one table
  (`ricebowl/de/resources/helpers.json`) plus an optional user file
  `~/.config/ricebowl/helpers.json` (`ricebowl/de/helpers.py`, and the same
  rules in Rust, `components/riceplate-wayland/src/helpers.rs`, tested against
  one shared fixture). The user file is the only place a command line can
  come from besides the built-in table; a rice or pack still cannot supply
  one (at most it may suggest a built-in candidate id, never argv or a path).
  The file must be a regular file you own and nobody else can write, at most
  16 KiB, parsed with a strict schema (unknown or duplicate keys, bad types and
  wrong versions reject the whole file). Commands are argv arrays executed
  without a shell; the executable must exist and may not be a shell,
  interpreter or privilege wrapper; only whole-element `{command}` / `{target}`
  placeholders exist, filled with values that cannot start with `-`. A
  same-user attacker who can write that file can already do the same through
  autostart; the checks defend against typos and files from elsewhere.
* **Bounded archive.** At most 7 entries with exact allowed names (no
  duplicates, no `../` or absolute paths, no subdirectories), stored only (no
  compression, no encryption), regular files only (no symlink entries), at most
  6 MiB in total, 16 KiB manifest, 64 KiB recipe. Declared sizes are checked
  before any entry is read, so a compressed "zip bomb" is refused without being
  inflated.
* **Bounded art.** PNG: at most 2 MiB, 4096 per side and 4096x2160 pixels,
  8-bit RGB/RGBA, non-interlaced, every chunk checksum verified, unknown
  critical chunks refused, and the compressed raster is inflated against its
  exact expected size (a small file that expands is rejected). Icons: exactly
  48x48 RGBA, at most 128 KiB. Fonts: TrueType outlines only (`.ttf`), at most
  1 MiB, with a checked table directory (bounds, no duplicate or overlapping
  tables, required tables present). Assets are content-addressed by SHA-256;
  the manifest digest must match the bytes, and a recipe may only name an
  asset by that identifier, never by a path.
* **Hostile files on disk.** Files the user picks (packs, wallpapers, icons,
  fonts, reference screenshots) are opened with `O_NOFOLLOW | O_NONBLOCK`, so a
  symlink is refused and a FIFO or device cannot make an import wait forever,
  and must then be a regular file, owned by the current user, within the size
  limit, with a private-store copy at mode 0600 in a 0700 directory whose hash
  is re-verified on every read.
* **`trusted_source` rule** (`ricebowl/de/trusted_source.py`). A user-chosen
  import source is refused when it is world-writable, and when it is
  group-writable unless the group is the user's own private group (Mint and
  Ubuntu save downloads as 0664 in such a group, so that case is accepted).
  Files owned by someone else are refused; the one exception is a font under
  the distribution's own font directories that no unprivileged user can modify.
* **Unprivileged session.** The Wayland session refuses to start as root and
  never writes to `~/.config/labwc`, system files or the XFCE configuration
  (it uses a private, disposable config directory under `XDG_RUNTIME_DIR`).

### What is NOT protected

* **Same-user attackers.** Anything already running as your user can edit your
  recipes, hotkeys, autostart entries, the private asset store and the
  RicePlate IPC socket. The checks above defend against files and packs you
  receive, not against a compromised account.
* **Provenance and authenticity.** Packs are not signed. Author, licence and
  origin are declarations; RiceBowl rejects malformed or direction-spoofing
  text but never verifies or certifies ownership, licence or safety of the art.
  Only open packs from sources you trust, and use the preview before applying.
* **Image and font decoders.** Validation is structural and bounded; the pixels
  and glyphs are still decoded later by the toolkit's image loader and by
  FreeType/Pango. A memory-safety bug in those libraries is not excluded by
  anything here. Glyph programs are not interpreted by RiceBowl.
* **Presentation is rice-controlled.** A rice decides labels, icons and layout,
  so a pack can look like something it is not (for example mislabelled
  buttons). Real actions still go through the same fixed, allowlisted backends,
  but the wording and artwork are not verified.
* **The compositor's trust model.** labwc does not sandbox Wayland clients from
  each other. Any program in your session can use the protocols labwc exposes
  (screen capture, virtual input, layer surfaces) unless you add a policy
  yourself. Third-party windows draw their own decorations and are outside a
  rice's control.
* **Local denial of service.** Limits make parsing fast and small; they do not
  stop a user from importing thousands of valid packs or filling their own disk.
* **Race windows by the same user** between a check and a later read of a file
  in a directory that user's other processes can write to.

### Tests

`tests/test_asset_robustness.py` feeds deterministic fuzz-style input to the
pack, PNG, icon and TrueType parsers: every truncation of valid files,
seeded random mutations (with and without recomputed checksums), hostile
headers and dimensions, decompression bombs, malformed archives and
FIFO/symlink/oversized/world-writable files. The contract is a clean module
error within a time bound, never another exception, crash or hang. It is not
coverage-guided fuzzing (no libFuzzer or AFL run) and does not cover the Rust
side of the recipe reader.
