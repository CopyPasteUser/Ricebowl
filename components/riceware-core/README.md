# riceware-core

Shared zero-GUI crate for the 7 Riceware desktop applications (`Ricepaper`,
`Riceview`, `Ricecalc`, `Ricebale`, `Ricesack`, `Taskotto`, `Ricefield`),
living inside `CopyPasteUser/Ricebowl` under `components/riceware-core/`.

## Modules
- `language` — unified 10-option `Language` enum (`auto`, `en`, `de`, `ro`, `fr`, `es`, `it`, `pt`, `nl`, `pl`), `Lang` resolution (`LC_ALL > LC_MESSAGES > LANGUAGE > ~/.config/ricebowl/ui-language.json > LANG > En`), and zero-dependency `read_ricebowl_ui_language()`.
- `system_scheme` — shared `RICEBOWL_COLOR_SCHEME` / `GTK_THEME` light/dark parsing.
