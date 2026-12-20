# Contributing

Thank you for helping improve RiceBowl, an opt-in Wayland/labwc desktop; see
[WAYLAND.md](WAYLAND.md) and the contributor rules in [AGENTS.md](AGENTS.md).

1. Open an issue for observable bugs or compatibility concerns.
2. Make focused changes; avoid replacing the tested component installers.
3. Run `/usr/bin/python3 -m unittest discover -s tests -v` from the root.
4. For native Wayland/RicePlate changes, run
   `cargo test --manifest-path components/riceplate-wayland/Cargo.toml` and
   the relevant headless Wayland checks (`scripts/local_ci.sh`; GitHub Actions
   are not used).
5. Keep screenshots free of usernames, SSIDs, IP addresses, private notes and desktop notifications.

For bug reports, name the rice, the Linux distribution, the login manager,
the labwc version and relevant Python/Rust versions. Changes that affect the
user's default session must remain opt-in and have a documented rollback.
Never claim physical Wayland acceptance from headless CI alone.
