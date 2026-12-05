# Trying RiceBowl XP Luna (Wayland) on your own laptop

Status: opt-in preview. XFCE/X11 stays installed and is never changed by these steps.
CI evidence is software-only; **your trial is the first physical-device evidence**
(see `docs/xp-luna-first-acceptance.md` for the full matrix).

## 0. Before you start (10 min)
1. Laptop: Linux Mint 22 / Ubuntu 24.04, amd64, working XFCE session, a second way to
   get a shell (TTY: Ctrl+Alt+F3) and a backup of `~/.config` (`tar czf ~/cfg-backup.tgz ~/.config`).
2. Save all open work. Do not remove XFCE or change the default session.

## 1. Build the packages on the laptop (30–45 min, first time)
```bash
sudo apt update
sudo apt install -y git build-essential dpkg-dev curl labwc waybar foot fuzzel swaylock swayidle \
  swaybg mako-notifier xdg-desktop-portal xdg-desktop-portal-gtk xdg-desktop-portal-wlr xwayland \
  python3-gi gir1.2-gtk-3.0 wtype fonts-wine fonts-liberation
curl https://sh.rustup.rs -sSf | sh -s -- -y --default-toolchain 1.88.0 && . ~/.cargo/env
git clone https://github.com/CopyPasteUser/Ricebowl && cd Ricebowl
bash scripts/build_wayland_core_deb.sh
sh scripts/build_wayland_session_deb.sh
cargo build --release --manifest-path components/riceplate-wayland/Cargo.toml
sh scripts/build_riceplate_native_deb.sh "$PWD/components/riceplate-wayland/target/release/riceplate-native" \
    "$PWD/dist/ricebowl-riceplate-native_0.1.0~preview2_amd64.deb"
sh scripts/build_wayland_desktop_deb.sh
bash scripts/verify_wayland_package_set.sh dist/ricebowl-wayland-core_*.deb dist/ricebowl-wayland-session_*.deb \
  dist/ricebowl-riceplate-native_*.deb dist/ricebowl-wayland-desktop_*.deb
```
(Use the exact filenames printed by the builders.) `labwc` from Mint/Ubuntu is 0.7.1; that
is the tested path.

## 2. Check without changing anything (2 min)
```bash
ricebowl-wayland-app de check --json     # must report native_login_prerequisites_ready: true
ricebowl-wayland-app de start --nested --panel native --recipe xp-luna-columns   # window inside XFCE
```
The nested preview tests Start menu, taskbar, dialogs, Control Panel. It cannot test login,
lock/suspend, GPU portals. Close it with the panel's Log Off.

## 3. Install and log into it (15 min)
```bash
sudo apt install ./dist/ricebowl-wayland-core_*.deb ./dist/ricebowl-wayland-session_*.deb \
  ./dist/ricebowl-riceplate-native_*.deb ./dist/ricebowl-wayland-desktop_*.deb
ricebowl-wayland-app de creator-status --json
```
Log out → in the login screen pick **RiceBowl (Native Wayland Preview)** (session selector icon) →
log in. With no saved rice selection the full native login starts XP Luna; a rice you chose
earlier (via `ricebowl de` / Creator staging, see `WAYLAND_SESSION.md`, "Reviewed next-login
staging") is kept. Your normal XFCE entry stays the default.

## 4. What to test, in order (30–60 min)
Login, Start menu (search, All Programs, Recent Documents, Internet/E-mail defaults), taskbar
(windows, icons, right-click), tray (Wi-Fi/volume/battery), notifications, Lock (Win+L) and
unlock, Turn Off dialog **cancel first**, Stand By, lid close/open, external monitor plug/unplug,
keyboard layout/IME, Orca if you use it, then run
`python3 scripts/qa_xp_luna_first_pass.py --output "$HOME/ricebowl-xp-acceptance-01" --json` inside the session
and fill the matrix in `docs/xp-luna-first-acceptance.md` (PASS/FAIL/NOT RUN).
Do not use Turn Off / Restart for real until Stand By and Lock behave.

## 5. Always-available way back
- Log Off from the Start menu (or `Ctrl+Alt+F3` → `pkill -u $USER labwc`) → pick **Xfce Session** at login.
- Remove the preview: `sudo apt purge ricebowl-wayland-desktop ricebowl-wayland-core
  ricebowl-wayland-session ricebowl-riceplate-native` (your `~/.config/ricebowl` stays; XFCE untouched).
- Restore the config backup if anything looks wrong: `tar xzf ~/cfg-backup.tgz -C ~`.

## 6. If something fails
Stop on: unlock bypass, frozen input, lost files, no way back to XFCE. Keep logs
(`journalctl --user -b`, the QA folder), return to XFCE, and open an issue with the commit
(`ricebowl-wayland-app de check --json` prints the build info).

Collect one file for the issue (works from XFCE too, changes nothing):
```bash
ricebowl-wayland-app de support-bundle --out "$HOME/ricebowl-support-$(date +%Y%m%d-%H%M).json"
```
It writes a new owner-only (0600) JSON file and never overwrites an existing one. It holds
a redacted excerpt of this boot's `journalctl --user` lines from RiceBowl components
(RicePlate, RicePop, RiceSpice, labwc, Mako), the `de check --json` report, versions
(RiceBowl, Python, kernel, distribution, labwc, installed `ricebowl-*` packages) and the
active and previous rice id. If `journalctl` or a user journal is missing, the log section
says so and stays empty. It **refuses** to include passwords, Wi-Fi passwords or keys,
tokens, the contents of your home directory (no file listing, no config folders, documents or
keyrings), clipboard or notification history and screenshots; the promise is written into the
file. Lines that look like they carry a secret are withheld whole, and the home path, your
account name, the host name, Wi-Fi network names, e-mail, MAC and IP addresses are masked.
Redaction is best-effort: open the file and read it before you attach it. The only
user-state read is the rice selection (one id), through the same read-only call as
`de recipe-current`. Known platform differences:
flat titlebar colour, text-only Alt+Tab, GTK4/libadwaita apps keep their default look,
Tahoma only if `fonts-wine` is installed, Win+Shift+M restores all minimized windows.
