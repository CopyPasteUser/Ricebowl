# Owner backlog, 19 December 2026

Notes from the owner, with the decisions taken in the follow-up questions.
Folded into `ROADMAP.md` once the roadmaps are compressed.

| # | Item | Decision / status |
|---|------|-------------------|
| 1 | Win10 cannot shut down or restart: "Power service unavailable" | Fixed `cdea1f5c`: the Win10 recipe has no `menu.start`, so the power channel was never created |
| 2 | System sounds per rice | Original synthesized sounds per rice (no Microsoft/Apple audio); on/off and volume in settings |
| 3 | Rename "XP Luna" to "Luna" | Display name only; stored ids stay |
| 4 | Taskotto Win10 must be a 1:1 rebuild of the Windows 10 Task Manager | "More details" view by default, all tabs |
| 5 | Roadmaps are huge | One short `ROADMAP.md` (~150 lines, open items only); old roadmaps/handoffs deleted (kept in git history) |
| 6 | Own update service replacing mintUpdate | **RiceCooker**: apt first; Flatpak and other package managers are a later goal. Settings page per rice; mintUpdate removed only after it works |
| 7 | Ricepaper, shared riceable text editor | `CopyPasteUser/Ricepaper`, Rust/egui like Taskotto; Notepad/TextEdit level; pushed to main |
| 8 | Which basic apps are still missing | Suggestions in `ROADMAP.md` |
| 9 | Cobalt: the Spaces picker next to the search field looks like Meridian's | Rice it for Cobalt |
| 10 | Plan: disk usage analyzer with a rice-weight pun | **RiceSack** (planned app) |
| 11 | Fingerprint is too prominent in rice settings | Optional sub-item, only shown when a reader exists |
| 12 | Luna system settings look messy | Clean up |
| 13 | Luna icons do not look enough like the original | Closer original artwork in the same style (no copied assets) |
| 14 | Network settings need VPN | VPN section via NetworkManager |
| 15 | Widgets | Engine capability first; Meridian proof of concept with real quality: clock (analog/digital), month calendar, battery + system load |
| 16 | Meridian login/lock screen looks like Luna | Make it Meridian-like |
| 17 | Desktop icon right-click menu per rice | Rice-specific context menu |
| 18 | Custom desktop icons | Per icon ("Change icon…") and an icon theme per rice; resettable |
| 19 | Claude Desktop asks to log in after every restart | Fixed with `/usr/local/bin/claude-desktop` wrapper adding `--password-store=basic` (the app rewrites its own .desktop file on update) |
| 20 | RiceClip in Meridian only takes full screenshots | Region selection |
