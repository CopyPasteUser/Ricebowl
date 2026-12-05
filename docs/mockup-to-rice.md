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
`docs/xp-luna-daily-driver-roadmap.md` section 4.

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
