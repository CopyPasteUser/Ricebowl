# Mockup to rice

This is the route from a reference (an AI-generated mockup, a screenshot of
another desktop, or an original sketch) to a rice you can preview, test, apply
and undo. It follows the "Mockup-to-rice authoring contract" in `AGENTS.md` and
only links what already exists; the detailed commands live in
[`WAYLAND_SESSION.md`](../WAYLAND_SESSION.md).

**Not implemented:** one-click conversion of an image into a rice. Creator can
compare against a reference PNG and propose reviewable mappings, but a person
(or an assistant they use) writes and checks the recipe. No AI service, cloud
account or network access is required, and none is used.

Everything here is for the opt-in Wayland/labwc session. The XFCE/X11 session
is unchanged. Artwork must be original or licensed; do not copy proprietary
logos, icon sets or system assets.

## 1. Decompose the reference

Write down the shell regions (panel, menu, desktop, notifications, settings),
the reusable components in each, layout constraints, typography, assets,
states (hover, pressed, disabled, error) and interactions. Mark which parts
need real system state. The read-only component catalog tells you what the
current backends can actually render; unsupported items are reported, not faked:

```bash
ricebowl de catalog --json
ricebowl de creator-api --json
```

See WAYLAND_SESSION.md, "RicePlate layout recipes (first data-only contract)".

## 2. Map the parts onto a recipe

Start from a validated template and edit data, not code:

```bash
ricebowl de recipe-init --base chrome --id my-rice --name "My Rice" --output "$HOME/my-rice.json"
```

- Recipe schema, panel composition, nested layouts and desktop widgets:
  WAYLAND_SESSION.md, "Nested panel layouts (schema v3)", "Schema-v4 shell
  composition preview", "Schema-v5 native desktop icons preview".
- Creator mapping and authoring operations (what each edit can and cannot do):
  [`docs/creator-authoring-contract.md`](creator-authoring-contract.md).
- Reference comparison and mapping in the Creator GUI: WAYLAND_SESSION.md,
  "Rice Creator 0.6 — private reference comparison" (load a local PNG),
  "Rice Creator 0.7 — reviewable reference mapping" and "Rice Creator 0.8 — manual region QA". These measure and propose; they do not generate a rice.
- Example rices to copy structure from: [`examples/wayland/`](../examples/wayland/README.md)
  (`xp-luna-columns.json`, `orbit-*`, `heritage-*`, `quick-controls.json`).
- If a needed primitive does not exist, add it once to the core with tests;
  do not embed a second shell in a rice (see `AGENTS.md`).

## 3. Bind actions to real capabilities

Visible actions must use the supported, allowlisted action and state bindings
(the catalog lists them). They must show real loading, unavailable, denied and
error states, be reachable by keyboard and have a sensible smaller-screen
layout. What the native RicePlate renderer honours today, and what is still
open, is tracked in
[`docs/creator-runtime-parity-qa.md`](creator-runtime-parity-qa.md)
(`ricebowl de creator-parity --recipe RECIPE --json`).

### Helper programs: terminal, launcher, opener

A rice never names a program. The terminal, the application launcher and the
"open this file or folder" opener come from one validated table,
`ricebowl/de/resources/helpers.json` (read by `ricebowl/de/helpers.py` and, from
the same file, by the native shell in `components/riceplate-wayland/src/helpers.rs`):

* **Default chain.** `foot` / `fuzzel` / `gio open` first, so a host that has
  them behaves as before; otherwise `xdg-terminal-exec`, `x-terminal-emulator`,
  `alacritty`, `kitty`, `wezterm`, `konsole`, `gnome-terminal`,
  `xfce4-terminal`, `xterm` (terminal), `wofi`, `rofi`, `tofi-drun`,
  `bemenu-run` (launcher) and `xdg-open` (opener). The first one that exists wins.
* **User override.** `~/.config/ricebowl/helpers.json` (owned by you, not
  writable by others, at most 16 KiB):

  ```json
  {"version": 1, "helpers": {
    "terminal": {"use": "kitty"},
    "launcher": {"argv": ["wofi", "--show", "drun", "--prompt", "Run"]},
    "open": {"argv": ["nemo", "{target}"]}}}
  ```

  `use` picks a built-in candidate by id. `argv` is an array, never a shell
  string. The only placeholders are whole elements: `{command}` (the program a
  terminal should run; must be the last element) and `{target}` (a path or
  URI). The terminal's optional `exec` form is the argv used to run a command
  (default: your `argv` followed by `-e {command}`). The program must be a
  plain name or a clean absolute path, must exist, and must not be a shell,
  interpreter or privilege wrapper (`sh`, `env`, `python3`, `sudo`, ...). The
  lock screen, screenshot, region and clipboard helpers have a fixed protocol
  and cannot be replaced. Any error rejects the whole file; defaults stay in
  effect and `ricebowl de helper` names the problem.
* **Rice suggestions.** A rice pack may at most suggest a built-in candidate id
  (`helpers.validate_suggestions`: `{"terminal": "alacritty"}`), weaker than the
  user file, used only when that program is installed. It can never carry a
  command, an argv or a path. The recipe schema has no field for this yet, so
  no shipped rice suggests anything today.
* **Honest unavailable states.** With nothing installed the helper is
  unavailable, never guessed: native menus grey the Terminal / Applications
  entries with a reason, native buttons and keys show a failure notice (and log the reason),
  labwc/Waybar entries say "(unavailable)" and run
  `ricebowl de helper --helper-id <id>`, which re-checks at the time of the
  key press and raises a balloon (EN/DE) naming what to install. A missing
  terminal or launcher no longer blocks the login; `ricebowl de helper [--json]`
  and `ricebowl de check` report the state.

A new rice therefore never ships a `foot` or `fuzzel` string: it uses the
`terminal` and `applications` actions and inherits whatever the user's table
resolves.

## 4. Preview before applying, and test

```bash
ricebowl de recipes --recipe "$HOME/my-rice.json" --json   # validate
ricebowl de start --nested --panel native --recipe "$HOME/my-rice.json"
```

The nested preview runs inside your current desktop and changes nothing.
Check more than one output size, input and focus behaviour, and real app
windows. Keep visual comparisons rooted in real captures of a running session.
Platform differences you cannot remove (labwc owns window management; GTK4 and
browser client-side decorations keep their own look; Alt+Tab, titlebar gradients
and re-fitting after a scale change are labwc 0.7 limits) are listed in
`../ROADMAP.md` section 4.

## 5. Apply and restore

- Next login, with a review fingerprint: WAYLAND_SESSION.md, "Reviewed
  next-login staging (no live switch)" (`creator-stage`, `creator-rollback`).
- Plain selection with one-level undo: `ricebowl de recipe-select` and
  `ricebowl de recipe-restore`.
- Inside a running RiceBowl session: "Explicit live Rice switching (opt-in
  Wayland session only)" (`creator-live-apply`, `creator-live-restore`, and
  `creator-live-recovery` after an interrupted switch).

## 6. Package, share and import

`ricebowl de recipe-export` writes a recipe; `.ricepack` archives carry assets
with checksums and provenance. Packs are validated data: no scripts are run.
See WAYLAND_SESSION.md, "Portable Wayland RicePacks and Creator API
(experimental)", [`RICEPACK_SPEC.md`](../RICEPACK_SPEC.md) and
[`docs/sg4-creator-export-review-qa.md`](sg4-creator-export-review-qa.md)
(reviewed export; this QA document does not close the SG4 lane).

## 7. For AI assistants: schema and catalog

Two static files let an assistant (or a person) work offline, without running
`ricebowl`:

- [`docs/component-catalog.json`](component-catalog.json): every stable id a
  recipe may use (shell regions, panel widgets/actions/controls, menu and
  desktop-icon actions, desktop widget kinds with size, looks, states, backing
  capability), the capability backends, numeric limits and an `unsupported`
  list. Use it in step 1-2: map each region and control of the mockup to a
  catalog entry. If no entry fits, say so; do not invent an id.
- [`schemas/rice-recipe.schema.json`](../schemas/rice-recipe.schema.json): JSON
  Schema 2020-12 for recipe schema versions 1-14, including version-gated
  fields. Validate the draft with it before `ricebowl de recipes --recipe ... --json`.

The schema is necessary, not sufficient: `ricebowl/de/recipes.py` stays
authoritative for cross-field rules (unique ids, node budgets, icon overlap,
component references, Start menu budgets, the 64 KiB limit). The catalog
reflects what exists today; `tests/test_rice_recipe_schema.py` fails when
either file drifts from `recipes.py`.

Honest limits: there is no one-click conversion of an image into a rice; the
assistant only drafts data that you review, preview in the nested session and
apply or restore as in sections 4-5. Using an AI is optional and no AI service
or account is needed to use RiceBowl. Missing backends show up as
`unavailable` states in the rice, not as faked values.
