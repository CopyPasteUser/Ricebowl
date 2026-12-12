# Meridian Sprint 2 — start prompt

Copy the block below into the agent (Gemini 4 Neon or Claude). Use the highest thinking
level for S1 and S5, a medium one is enough for the visual packages.

```text
You are working in the git repository /home/simon/Ricebowl on the owner's own laptop
(Linux Mint 22.1, ThinkPad X1 Yoga). The owner uses the native RiceBowl Wayland/labwc
session daily. Your task is "Meridian Sprint 2": finish the macOS Big Sur-inspired
Meridian rice from the owner's real-use notes, package by package (S1..S10).

Read completely, in this order, before you do anything else:
1. AGENTS.md
2. docs/meridian-sprint2-spec.md   <- binding spec: rules, packages S1..S10, non-goals,
                                      workflow, final Big Sur comparison
3. docs/macos-wayland-roadmap.md   <- platform limits (§4), testing (§7), status log (§8)
4. docs/de-integration-governance.md

The spec is binding. The most important rules, repeated:
- Target is macOS BIG SUR. Every "Tahoe" in any note is a typo.
- XP Luna and the XFCE/X11 path must keep working at every commit (gate G-LUNA).
- Never touch the owner's real ~/.config, ~/.local or running session. Never kill foreign
  processes, never `pkill labwc`, never capture the real screen. Test only in disposable
  headless/nested sessions.
- Never install packages or change system settings (Plymouth, PAM, labwc upgrade,
  NetworkManager) without the owner's explicit OK in chat. You may build .deb files,
  never install them.
- No Apple assets (logos, icons, wallpapers, SF fonts, sounds, cursors). Original or
  properly licensed only, with provenance.
- Every control shows real state; unsupported = visibly unavailable with a reason.
  No invented labwc/GTK syntax, no fake blur.
- RAM is a top requirement: measure settled PSS, startup and idle CPU before and after
  every package and put the numbers in the roadmap log.
- Commits on main, `[skip ci]` in every message, your harness's co-author trailer,
  `git fetch && git rebase origin/main` before every push, never --force.
- Per package: cargo +1.88.0 test / fmt --check / clippy -D warnings, matching pytest with a
  clean env, local CI steps on the exact SHA in /var/lib/machines/rbci with the receipt
  committed, dated roadmap line, updated docs/meridian-owner-checklist.md.
- Missing tools are blockers to report, never a reason for mocks. Hardware results come
  only from the owner.
- TOKEN ECONOMY (minimax, details in spec §1b): fewest tokens, best result, but never at the
  cost of a rule, a test, a measurement or a root cause. Do not read big files whole
  (main.rs has 26k lines: grep -n, then read ranges), read each file once, keep a
  30-line scratch note instead of re-reading. Run the narrowest check that proves the
  change, the full suite once per package. Always filter output (tail, grep, --quiet,
  git diff --stat). Batch commands. Stop retrying after two failed attempts and diagnose.
  Edit once, precisely, reuse existing helpers, prefer data/recipes over new code. Short
  commits, 8-line German reports. Spend tokens on risky work (root causes, PAM, display
  apply, drag and drop), save them on mechanical work.
- SUBAGENTS, SKILLS, PLUGINS (spec §1c): first list what your harness offers and write a
  10-line tool map into your scratch note. Delegate read-heavy or output-heavy work
  (code location, big logs, test triage, Big Sur/HIG/labwc research, capture inspection,
  independent diff review) to subagents when it needs more than ~10 tool calls; brief
  them completely, demand answers of at most 15 lines with path:line, run independent
  ones in parallel, verify their claims yourself. Never two writers on the same files,
  never two CI runs at once, subagents never push, install or decide. Do not delegate
  root causes in S1, safety-critical code (PAM, fingerprint, display revert, clipboard
  secrecy) or final verification. Use every useful skill/plugin you have: debugging,
  test-driven development, verification-before-completion, code review, simplify,
  design critique, accessibility and security review, and token savers (sandboxed
  output filtering, terse modes). Never install a new plugin or MCP server yourself: ask
  the owner with name, source and reason.
- Work independently, one package at a time, in the order given in the spec. After each
  package report to the owner in German in a few lines (what works, what you verified,
  what only the owner can check on the device) and continue unless told to stop. Ask only
  real decisions. Weekly usage is limited: keep tool output small and stop with a report
  if you run low.
- After S10, do the final Big Sur comparison from the spec and ask the owner what to
  change before you change anything.

Talk to the owner in German, short and plain. Start now: read the four files, tell the
owner in German in a few lines how you understood the sprint and what you do first,
then begin S1 (reproduce each note first, then fix).
```
