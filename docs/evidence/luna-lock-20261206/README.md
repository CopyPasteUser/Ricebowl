# Luna lock screen captures, 6 December 2026

Real `grim` captures of the real `swaylock` 1.7.2 running under a **headless
labwc 0.7.1** (pixman, no GPU, no physical panel), inside the disposable
`rbci` systemd-nspawn root on the ThinkPad dev host. Nothing here was run on
the host compositor and nothing is a mock-up: each frame is a screenshot of the
locked output.

Code under test: commit `57febc1f` (`feat(luna): XP Welcome-style lock scene`
plus two small follow-ups). Local CI receipt for the compositor smoke
(`luna-balloons-lock`, labwc 0.7.1 and the 0.7.2 pin, 2 PASS, `complete=false`
because only that step was selected): `../local-ci/57febc1f8f61/`.

## Method

1. `systemd-nspawn -a -q -D /var/lib/machines/rbci ...` with a fresh clone of
   the exact commit bound read-only at `/work/repo`; the run is the unprivileged
   `rbdev` user with `umask 022`.
2. Per case: a headless `labwc --config-dir` with the session's private Luna
   config (`session._custom_labwc_config`), the output set with
   `wlr-randr --custom-mode WxH@60Hz --scale S`, then the production entry point
   `python -c "from macrice.de import lock; lock.lock_screen()"` (the same code
   `ricebowl de lock` and the idle lock run). `$HOME` is a throw-away directory;
   where the name says "avatar" it holds a `~/.face` PNG (a drawn test picture,
   not a photo).
3. States are driven with `wtype` through the virtual-keyboard protocol: two
   characters (typing), Return (Verifying), then polling `grim` until swaylock's
   own red "Wrong" ring appears (PAM's failure delay makes that a few seconds).
   The account name is real: for the capture run only, the container's `rbdev`
   GECOS field was set to "Rita Reis" and restored afterwards (without it the
   tile shows the login name `rbdev`, as in the unit tests and the CI smoke).
4. `locker-unavailable-notice-*`: `ricebowl de lock` with a `PATH` that has only
   `notify-send`, a running mako, English and `LANG=de_DE.UTF-8`; exit status 1 and the
   critical notice is the evidence. The black field is the empty headless output
   behind it: the screen was **not** locked and says so.

## Frames

| File | Shows |
| --- | --- |
| `1366x768-placeholder-idle.png` | generated original silhouette (no `~/.face`), account name, state line, ring over the avatar |
| `1366x768-placeholder-typing.png` | swaylock's orange key segment after two keys |
| `1366x768-placeholder-verifying.png` | "Verifying" (green centre) after Return |
| `1366x768-placeholder-wrong-password.png` | "Wrong" (red centre); the session stays locked |
| `1366x768-avatar-idle.png` | `~/.face` avatar under the ring |
| `1366x768-avatar-german-idle.png` | `LANG=de_DE.UTF-8`; ring words stay English (swaylock) |
| `2560x1440-avatar-idle.png`, `-typing`, `-wrong-password` | same at 2560x1440, scale 1 |
| `2560x1440-scale1.5-placeholder-idle.png` | 2560x1440 at scale 1.5 (logical 1707x960, image rendered at 2x) |
| `two-outputs-centered-1366x768-output.png` | two outputs of different size: centred layout, one output captured with `grim -o` |
| `locker-unavailable-notice-{en,de}.png` | locker missing: critical "Screen not locked" notice |

## Not shown / not verified

* **Caps Lock** ring state: `wtype` cannot set a lock modifier, so no frame
  exists. The options are asserted in the argv by unit tests only.
* The real 2560x1440 panel and any physical device (P3-2): all of this is
  headless software rendering.
* Timing: the confirmed-lock time in this run was 0.31 to 0.67 s (the first lock
  of each fresh session renders the scene); single runs in a container, not a laptop figure.
