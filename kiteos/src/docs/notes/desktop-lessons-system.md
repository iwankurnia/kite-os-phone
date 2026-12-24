# Desktop lessons, system track (builder C, 2026-12-21)

Three items from the phone-port plan's "Lessons for the KiteOS desktop":
1. line up wake-ups (the system side), 7. standard D-Bus APIs everywhere
(feedbackd), 8. keep crash logs from the last boot (pstore). Branch
`wip/desktop-system`.

Packages touched: **kite-system** (needs a version bump) and **kite-shell**
(needs a version bump). No new Depends, no new Debian package.

## 1. Line up wake-ups: the system side

### What was there
KiteOS ships no timers of its own; Debian's run (read with `systemctl cat`
on the owner's Fujitsu, systemd 257):

| timer | when (Debian) | runs on battery? |
|---|---|---|
| apt-daily | 6:00 and 18:00, each + random 0–12 h | no (ConditionACPower) |
| apt-daily-upgrade | 6:00 + random 0–60 min | no (ConditionACPower) |
| dpkg-db-backup | 00:00 | yes |
| logrotate | 00:00 + random 0–60 min | no (ConditionACPower) |
| systemd-tmpfiles-clean | 15 min after start, then every 24 h awake (monotonic) | yes |
| fstrim | Monday 00:00 + random 0–100 min, AccuracySec 1 h | yes |
| e2scrub_all | Sunday 03:10 + random 0–60 s | no (ConditionACPower) |
| fwupd-refresh | masked by KiteOS (live hook) | – |

No user-manager timers. Each timer elapses at its own time: **about 6.3
separate wake-ups a day** (6 daily, with dpkg-db-backup and logrotate
together only 1 day in 60, plus 2 weekly / 7). On a laptop that sleeps at
night they all fire at once at the morning wake-up anyway (calendar timers
catch up at resume); the separate wake-ups cost on computers that stay on.

### Research (systemd.timer(5), systemd 257 source)
- `AccuracySec` (default 1 min) is the coalescing window: PID 1's event loop
  wakes at one per-boot point (a "perturbation" from the boot ID inside the
  minute, then 10 s, 1 s, 250 ms) within the earliest window end, and every
  timer already due then fires in the same wake-up. Realtime (OnCalendar)
  and monotonic (OnBootSec/OnUnitActiveSec) timers are on different clocks
  and do not coalesce with each other.
- `RandomizedDelaySec` adds a random delay drawn **per timer** before the
  accuracy step: it exists to spread timers apart, the opposite of
  coalescing. `FixedRandomDelay=yes` makes the delay stable but derives it
  from machine ID + user + **timer name**, so timers still differ.
- `Persistent=true` catches a missed calendar time at the next start.
- apt.systemd.daily keeps stamps by **calendar day** (`check_stamp` compares
  midnights): `update` and `install` each do their work at most once a day,
  however often their timers fire. A run skipped by ConditionACPower leaves
  no stamp, so a later moment retries it.

So shared moments plus a per-machine spread cannot be static drop-ins: a
static file is the same on every computer (all KiteOS computers would ask
Debian's mirrors in the same minute), and the per-timer random delay is
exactly what keeps timers apart.

### What was built
`packages/kite-system/usr/lib/systemd/system-generators/kite-timers`, a
systemd generator (POSIX sh). At every start and `daemon-reload` it writes
`60-kite-moment.conf` drop-ins into systemd's generator folder in /run (never
on disk) for the installed timers:

- **day moment** = 10:00 + (first 8 hex digits of /etc/machine-id mod 360)
  minutes, so 10:00–15:59, the same every day on one computer; **night
  moment** = 12 hours later (22:00–03:59).
- apt-daily and apt-daily-upgrade: both moments. dpkg-db-backup, logrotate,
  systemd-tmpfiles-clean (keeps its OnBootSec=15min, not Persistent), and
  man-db / plocate-updatedb where installed: the day moment. fstrim and
  e2scrub_all: Mondays at the day moment.
- All: `OnCalendar=` reset, `RandomizedDelaySec=0`, `AccuracySec=15min`
  (also folds them into any other PID 1 timer due within the quarter hour),
  `Persistent=true`.
- No usable machine ID (missing, empty, "uninitialized"): nothing written,
  Debian's times stay. A timer that is not installed gets no drop-in.
- Static drop-ins: `dpkg-db-backup.service.d/60-kite-moment.conf` and
  `logrotate.service.d/60-kite-moment.conf` add
  `After=apt-daily-upgrade.service` (order only), so at the shared moment
  the jobs run one after another on a slow eMMC: lists, security install,
  then backup and log rotation of the packages as they now are.
- An administrator overrides with a later-named drop-in in
  `/etc/systemd/system/<timer>.d/`, or masks the timer.

Security updates: before, the install ran once (6:00–7:00) with lists up to
about a day old (worst case near 48 h from publication to install). Now the
lists are fetched and the security updates installed **back to back, twice
a day**; with apt's per-day stamps the worst case is about 24 h and usually
under 12 h, and a laptop that was on battery or asleep at one moment gets
a second chance 12 h later. Not later than before in any case.

Mirror politeness: computers still spread over six hours by machine ID (was
12 h random for apt-daily). Debian's mirrors are a CDN; KiteOS computers are
few.

Also in kite-system:
- `usr/lib/systemd/journald.conf.d/60-kite.conf`: `SyncIntervalSec=15min`
  (Debian 5 min). journald only arms this after a write, so on an idle
  computer that logs now and then it is up to 96 fsyncs a day instead of
  288. Lines still reach the disk through normal writeback (TLP's
  MAX_LOST_WORK_SECS: 15 s mains, 60 s battery); crit/alert/emerg are still
  written through at once. Applies from the next start (journald is not
  restarted by postinst).
- `usr/lib/systemd/timesyncd.conf.d/60-kite.conf`: `PollIntervalMaxSec=4h`
  (Debian 2048 s): the poll interval only grows while the offset stays
  under 50 ms (timesyncd halves it otherwise), so the clock stays as
  right; at most ~6 NTP round trips a day instead of 42 (each wakes the
  processor and the Wi-Fi). postinst try-restarts timesyncd.
- logind: no periodic wake-up of its own to tune (IdleAction is unset).

### Wake-ups a day, before → after
| source | before | after |
|---|---|---|
| system timers (distinct moments) | ~6.3 | **2** (day: all; night: apt only) |
| of those doing work on battery | dpkg-db-backup, tmpfiles daily, fstrim weekly | day moment only (night moment: one ConditionACPower check, nothing runs) |
| timesyncd polls | 42 | ≤ 6 |
| journald fsync (only while logging) | ≤ 288 | ≤ 96 |

Battery cost: none added; savings are small per wake-up (a CPU and disk
ramp-up each), measured only by counting from the timer definitions. Only
the device could put a figure in mWh.

Tests: `tests/test-system.sh`, block "kite-timers" (generator with a fake
machine ID and unit folder: drop-in contents, both moments, wrap past
midnight, other machine IDs, bad IDs, no folder; `systemd-analyze calendar`
on every calendar written when available; service drop-ins; journald and
timesyncd values). Run locally in isolation: 18/18. The drop-ins were also
checked with `SYSTEMD_UNIT_PATH=<copy> systemd-analyze verify` on copies of
Debian's units (clean apart from missing man pages).

Not exercised: the generator running as a real generator at boot (no sudo;
needs a VM or an installed machine: `systemctl list-timers` after
`daemon-reload` should show all of them at the same two times).

## 8. Keep crash logs from the last boot

### Research
- Debian 13 kernel: `CONFIG_PSTORE=y`, `EFI_VARS_PSTORE=m` (on by default),
  `PSTORE_RAM=m`, `CHROMEOS_PSTORE=m`, `PSTORE_BLK=m`, kmsg_bytes 10240,
  deflate. pstore takes **one** back end at a time
  (`/sys/module/pstore/parameters/backend`, 0444; on the Fujitsu:
  `efi_pstore`).
- UEFI computers: `systemd-pstore.service` Wants `modprobe@efi_pstore`, and
  udev loads it for the `efivars` platform device. The kernel writes on
  oops and panic only (no `printk.always_kmsg_dump`), and keeps an EFI
  variable reserve since the Samsung-bricking fixes.
- Chromebooks: `chromeos_pstore` autoloads on ACPI `GOOG9999` or Google's
  own firmware (DMI `bvn*coreboot*:bvr*Google_*`) and registers a platform
  device `ramoops`; the `ramoops` module has **only OF aliases**, so it never
  loads by itself. MrChromebox's UEFI firmware reports `MrChromebox-…` as
  BIOS version (no DMI match); whether it keeps GOOG9999 is unknown here.
  Under its UEFI firmware the Chromebook most likely uses efi_pstore like
  any UEFI computer. Legacy-BIOS computers have neither (ERST on some
  desktops).
- systemd-pstore 257: `Storage=external` and `Unlink=yes` by default; EFI
  parts are joined into `/var/lib/systemd/pstore/dmesg-efi-<seconds>/<count>/dmesg.txt`
  (mode 0640), raw files copied 0600, ramoops files (`dmesg-ramoops-N`) left
  as they are at the top ("unknown backend"). tmpfiles removes records after
  14 days. The journal gets a "PStore …" entry too (readable by adm only;
  the owner's account is not in adm, it is in sudo).

### What was built
kite-system:
- `usr/lib/systemd/pstore.conf.d/60-kite-pstore.conf`: `Storage=external`,
  `Unlink=yes` written out (records kept as files; firmware space freed at
  once so a later crash finds room). No always_kmsg_dump (a flash write at
  every shutdown), no crash_kexec_post_notifiers (no kdump).
- `usr/lib/systemd/system/systemd-pstore.service.d/60-kite.conf`:
  `ExecStartPost=-/usr/lib/kite/kite-pstore-share`.
- `usr/lib/kite/kite-pstore-share`: files under /var/lib/systemd/pstore →
  group sudo, 0640 (files only, links never followed). Decision: a group
  rather than a pkexec helper, so Report a problem needs no password
  question; sudo members can read everything with sudo anyway; the records
  are an earlier start's kernel messages (addresses meaningless after the
  restart, KASLR re-randomised); the report scrubs them like the journal.
  A tmpfiles default ACL would not work: systemd-pstore creates files with
  0600, which masks inherited ACL entries out.
- `usr/lib/udev/rules.d/90-kite-pstore.rules`: load `ramoops` when the
  platform device `ramoops` appears (only where chromeos_pstore made it). If
  efi_pstore registered first, ramoops stays unused: records are kept
  either way. Choosing ramoops over EFI on such a Chromebook would need a
  `pstore.backend=` kernel parameter by detection (kite-hardware's GRUB
  area, another builder's): not done.
- postinst: `systemctl enable systemd-pstore.service` (Debian enables it;
  made sure), runs kite-pstore-share once for records already archived.

kite-shell:
- `kitesettings/report.py`: new checklist section **"Crash records from
  earlier starts"** (key `pstore`; the checklist in problems.py is built
  from SECTIONS, so the UI gets the tick box by itself). Up to the 5 newest
  records, each up to its last 256 KiB, as `crash records/<record>.txt` with
  a header: when it happened (from the EFI name), when it was kept, and what
  it is (Panic = the computer stopped; Oops = serious kernel error). Scrubbed
  by the same Scrubber. README notes: none found (and which back end would
  keep them), no back end at all, unreadable (only administrators'
  accounts), older ones left out.
- `kiteshell/crashnotice.py` (new shell part, in MODULES): at the shell's
  start, if a record moved there during **this** start (mtime ≥ btime − 2
  min) says Panic/Emergency and is readable, one notification "KiteOS
  stopped unexpectedly last time" with "Report a problem" (opens
  `kite-settings troubleshoot`). Told-about record names kept in
  `~/.local/state/kite/crash-notice`. Oops records get no notification.
  Cost: one look into a folder that is empty on nearly every start; no
  timer, no watch.

Tests: `tests/test-system.sh` block "crash records" (share script with a
made-up archive and the test user's group, link not followed, no folder or
group; config lines; udev rule; postinst); `tests/shell/test_settings_problems.py`
(made-up archive: newest-first listing, reason and time, text and notes,
long record keeps its kind and end, none / no back end, unreadable as a
non-root user, scrubbed in the zip, README; existing tests now give the
report a made-up empty archive); `tests/shell/test_crashnotice.py`. All
run locally with a sandboxed stand-in (HOME and XDG_* in a temp folder, no
display, no session bus): pass.

Not exercised: a real panic (would need a VM: `echo c > /proc/sysrq-trigger`
with efi_pstore under OVMF, then check /var/lib/systemd/pstore, the group,
the report and the notification); the Chromebook's actual back end.

## 7. Standard D-Bus APIs everywhere

### feedbackd
Research: Debian 13 package `feedbackd` (D-Bus activated on the session bus:
`/usr/share/dbus-1/services/org.sigxcpu.Feedback.service`). Interface
`org.sigxcpu.Feedback` at `/org/sigxcpu/Feedback`:
`TriggerFeedback(s app_id, s event, a{sv} hints, i timeout) → u id`
(timeout −1 once, 0 loop, >0 seconds), `EndFeedback(u)`, signal
`FeedbackEnded(u, u)`, property `Profile` (full ⊃ quiet ⊃ silent: sound,
vibration, LED). Hints: `profile` (use a lower level for this event),
`important` (through the global level), `sound-file`. Events from its naming
spec; the default theme: key-pressed, camera-shutter, screen-capture,
alarm-clock-elapsed, timeout-completed have sounds (full) and buzzes
(quiet); notification-new-generic only a buzz; battery-caution an LED.

Built: `kiteshell/feedback.py` (no GTK; Gio/GLib). Whether feedbackd is
there is asked **once per process** (NameHasOwner, else
ListActivatableNames, 1 s limit, answered by the bus daemon itself); after
that every trigger without feedbackd is one test of a stored answer. The
session bus is never started (no bus address and no `$XDG_RUNTIME_DIR/bus`:
nothing, e.g. at the login screen). Calls are asynchronous, never waited
for; any error → False and the caller's old behaviour.

Rule: KiteOS's own sounds stay as they are, played by KiteOS as before.
Where KiteOS already makes a sound, feedbackd is asked only at the quiet
level (buzz/LED, no second sound); where KiteOS makes no sound, feedbackd
follows its own profile.

| event | where | how |
|---|---|---|
| key-pressed | `oskclick.Click.play()` (desktop, lock screen; login screen has no bus) | quiet; only when Key sounds is on and the tap plays |
| alarm-clock-elapsed / timeout-completed | `kiteapps/clockring.py` | quiet + important, for the ring's length, EndFeedback when answered |
| camera-shutter | `kite-camera` when a photo is taken | feedbackd's profile |
| screen-capture | `kite-screenshot-app` when taken; `shell/kite-screenshot` (Print Screen) | profile; the script only calls `gdbus` when feedbackd's service file exists (one stat, no process otherwise) |
| notification-new-generic | `notify.py` when a card comes up (shown, queued, summarised) | not under Do not disturb / quiet hint / replaced; not for KiteOS's own Battery, Clock, Screenshot (they send their own) |
| battery-caution / battery-low | `battery.py` low (10 %) / critical (5 %) warning | profile |

Not handed over: sticky keys' ticks (an accessibility signal must be heard
whatever feedbackd's profile says). Do not disturb and Battery saver: as the
current sounds (DnD holds back notification feedback; nothing checks
Battery saver today, and neither does this).

Cost without feedbackd: two bus-daemon answers per process at the first
event, nothing per event after. With feedbackd: one async call per event.

Tests: `tests/shell/test_feedback.py` (stand-in bus: asked once, failing
bus, running and activatable feedbackd, exact TriggerFeedback args and
hints, EndFeedback, no session bus never started; notify's event rule;
battery events; camera and screenshot hooks; sticky keys untouched;
Print Screen script with stand-in grim/gdbus, with and without the service
file); `test_osk_click.py` (buzz with each tap, none when Key sounds off,
default buzz = quiet key-pressed); `test_apps_clock.py` (quiet, important,
ring-length buzz; the Clock reaches the shell's client). Run locally with
the sandboxed stand-in: pass (the stand-in has no pytest fixtures, so other
modules' fixture-based tests could not be run here; CI runs them).

Not exercised: a real feedbackd (not installed; must not be without the
owner's say). To try: install `feedbackd` in a VM, `fbcli` to watch, then
type on the on-screen keyboard, take a screenshot, ring a Clock timer.

### Audit: hardware read directly where a standard service exists
| area | KiteOS today | decision |
|---|---|---|
| sensors (rotation, light) | tablet.py, autobright.py: iio-sensor-proxy | already standard |
| battery level/state (shell) | battery.py, quick.py: UPower | already standard |
| battery in kite-tasks, sysinfo.has_battery, batteryhealth.py | /sys/class/power_supply | keep: the same kernel interface UPower reads, one-shot reads; batteryhealth needs design capacity, cycles, charge thresholds that sysfs has directly |
| battery in kite-idle-sleep | sysfs | another builder's file: not touched |
| brightness | media.py: logind SetBrightness, brightnessctl fallback | already standard |
| keyboard backlight | kite-power (root) writes /sys/class/leds at mode changes | keep: root service; UPower's KbdBacklight is the user-side API, nothing in the session sets it today. kite-power is the power builder's area |
| lid | lid.py: UPower LidIsClosed | already standard |
| rfkill | flight.py: /dev/rfkill + NetworkManager WirelessEnabled/WwanEnabled, BlueZ | keep: /dev/rfkill is the standard interface (no session D-Bus API); NM and BlueZ are used where they exist |
| power profiles | TLP + kite-power (platform_profile) | keep: power-profiles-daemon conflicts with TLP; TLP 1.9's tlp-pd (power-profiles API) is not in trixie (1.8.0) |
| haptics / event sounds | own pw-play | feedbackd added, see above |
| modem | none | see below |

No conversions were needed inside this track's area: everything that has a
standard service already used it.

### ModemManager
NetworkManager drives WWAN modems only through ModemManager, which is a
Recommends of network-manager and therefore **not installed on KiteOS**
(checked: `dpkg -l modemmanager` → not installed; the ISO lists don't name
it). So a laptop with a WWAN modem has no mobile broadband today; flight
mode already handles WWAN through NetworkManager and rfkill, the polkit
agent already words ModemManager's actions, and nm-applet (on the ISO) can
set up a mobile-broadband connection once ModemManager is there.
Decision: **no code in this track.** ModemManager is an always-running
daemon that probes serial ports; installing it everywhere would cost every
computer for the few with a modem. Proposal for the owner: kite-drivers
(another builder's file) installs `modemmanager` only on computers that have
a WWAN device (`/sys/class/wwan`, an rfkill of type wwan, or a bound
`cdc_mbim`/`qmi_wwan`/`mhi` driver), needing his permission for the package.
No UI added (nothing could be exercised without hardware).

## Upgrade, removal, other computers
- Upgrade: postinst daemon-reload runs the generator (new timer times at
  once), try-restarts timesyncd, enables systemd-pstore, shares old records.
  journald's interval and the udev rule apply from the next start.
- Removal: postrm daemon-reloads on remove, so Debian's timer times come
  back; records keep their group (harmless).
- Computers without a battery: timers unchanged in behaviour (ConditionACPower
  true on mains); battery.py events never fire. Live session: random machine
  ID per boot → its own moment each boot; no records normally. Chromebook:
  same timers; pstore as described; no extra process anywhere.
- First boot with an uninitialised machine ID: systemd mounts a transient ID
  before generators run; if unreadable, Debian's times stay.

## For the coordinator
- Bump **kite-system** and **kite-shell**.
- No Depends added; no new tool needed in the test container
  (`systemd-analyze` is used by the timer test only when present).
- Local runs left nothing: `~/.config/kite` mtimes compared before/after
  (unchanged), no process left.
