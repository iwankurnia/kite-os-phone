# Phone apps on KiteOS: implementation plan (draft for the owner)

Source documents (2026-12-04, copied here): [phone-integration-handoff.md](phone-integration-handoff.md)
and [phone-integration-work-items.md](phone-integration-work-items.md). This plan maps them onto KiteOS 2.x.
Status: **draft, nothing built.** Written 2026-12-07 on the Windows laptop.

## 1. Assessment of the documents

What holds up and is kept:
- scrcpy 4 per-app virtual displays (`--new-display --start-app --flex-display`) as the streaming engine;
  no own Wayland client, no own ADB protocol.
- One agent owning all state, thin clients over D-Bus, sessions = scrcpy child processes.
- QR pairing with mDNS browsing started *before* the QR is shown.
- The spike-first order (M0 before any building), and the UNVERIFIED list as the spike's checklist.

What changes for KiteOS (decided by the owner on 2026-12-07, gates G1-G3 and focus):

| Document says | KiteOS does | Why |
|---|---|---|
| Mode A + Mode B (Android 11-16 companion toggle) | **Android 17 Wi-Fi 2.0 + USB**; Mode B postponed until the spike shows a need | Mode B is the OEM-flaky part (C-05, C-06 drop out) |
| Rust + zbus agent, toolkit open | **Python + Gio D-Bus** agent as a systemd user unit; manager app in **GTK 3 with kiteui**, like the other KiteOS apps | Same stack as kite-shell; no new toolchain |
| Package adb 37 and scrcpy 4 in the distro | **Opt-in `kite-phone`** that **carries** upstream scrcpy (5.0.1 now; its Linux release bundles adb 37 and the server), fetched at build time with a **pinned SHA-256** (`scripts/phone-tools.conf`). Until 1.1.0 it downloaded them on first use (the kite-face pattern); owner, 2026-12-07: inside the package | Not on the ISO (2 GiB limit, keep light); Debian has neither version |
| "No shell changes; cannot focus a running window" | The manager **focuses an already-running phone window** through Wayfire IPC (`kiteshell/wf.py`, ipc-rules `focus-view`); manager stays a standalone app | We own the compositor; ipc + ipc-rules + xdg-activation are enabled in KiteOS 2.x |
| Generic distro | KiteOS rules apply: **battery first**, British English UI, nothing always-on unasked, detect hardware instead of assuming | CLAUDE.md |

Corrections and risks the documents miss:
1. **Battery.** scrcpy decodes H.264 in software (FFmpeg, no VA-API in its SDL client). A 1080p 60 fps stream
   could cost a large share of a core. Plan: `--max-fps 30` and a smaller virtual display on battery, 15 fps in
   Battery saver (`/run/kite/power`), `--video-bit-rate` lowered; measured in the spike.
   The adb server + mDNS tracking must not run when no phone is paired, and stop in Battery saver unless a
   session is open.
2. **App-id matching.** The taskbar matches app-id to `.desktop` (`match_app`). Using `phone.<device>.<pkg>`
   needs the generated `.desktop` in `~/.local/share/applications` before the window opens, or the taskbar
   shows a generic icon for the first launch.
3. **Network.** Measured 2026-12-07: the Fujitsu's AX201 is region-locked to 5 GHz ch 149-161, the phones use a
   different router; Residence4 (2.4 GHz) does not isolate clients. The spike runs on Residence4 or the phone's
   hotspot. Idle phone ping up to 474 ms (Wi-Fi power save): the stream start may be slow.
4. **Icons without the companion.** `scrcpy --list-apps` gives package and label only. Icons need the companion
   APK (or extracting from the APK over adb, slower). Proposed: labels + a generic icon first, companion later.
5. **The companion is an Android project** with its own repo, signing key and CI. The owner already ships Android
   apps through GitHub Actions (files-android pattern): reuse it.
6. **Upstream scrcpy static build** links SDL3 and FFmpeg itself: its size (about 40 MB unpacked, to confirm),
   licence notices and the server jar's checksum go into kite-phone's manifest.

## 2. Phases

Each phase ends with a checkpoint for the owner. Sizes: S hours, M 1-2 days, L several days.

### Phase 0: Spike on the Fujitsu with real phones (M)  — work items S-01..S-10
- Download scrcpy 4.x upstream (adb 37 inside) into a scratch folder **with the owner's yes** (it installs
  nothing system-wide).
- S-03 mDNS + `mdns_service_version`, S-04 QR pairing script (Python, throw-away), S-05 Wi-Fi 2.0 reconnect
  after Wi-Fi toggle and reboot, S-07 20 launches x 3 apps (empty-home-screen rate, resize, audio, IME,
  FLAG_SECURE), S-08 `SDL_APP_ID` seen by Wayfire (`kite-wf` list-views) and the taskbar icon, plus
  **battery: CPU % of scrcpy at 60/30/15 fps** and the agent-idle cost.
- S-06 (Mode B) skipped; S-09 (`adb forward` to a toy app's local socket) is IN: the companion is in v1.
- Output: `docs/phone/spike/findings.md`, one row per phone. **Stop and report.**

### Phase 1: `kite-phone` package and installer (M)  — P-01..P-03
- New package `packages/kite-phone` (built by `scripts/build-debs.sh`, on the release, NOT on the ISO, offered in
  App Centre): Python agent, manager app, `phonectl`, udev rules for USB (`android-sdk-platform-tools-common`).
- ~~`kite-phone-tools install|remove|status`~~ (1.0.0, removed in 1.1.0): since 1.1.0
  `scripts/fetch-phone-tools.sh` puts the pinned scrcpy release (checked against its SHA-256) into
  `/usr/lib/kite/phone/tools` inside the package at build time; adb used only from there (`ADB=` for every scrcpy
  start). scrcpy's adb is Google's prebuilt platform-tools r37.0.1, shipped as scrcpy ships it; its README and
  the release's licence files are in `tools/`.
- Tests: checksum refusal, install/remove leaves nothing behind (rig container).

### Phase 2: Agent `kite-phoned` (L)  — A-01..A-07 (A-07 reduced)
- `org.kiteos.Phone1` on the session bus, D-Bus activated (starts on first use, not at login), systemd user unit.
- adb wrapper with a fake-adb test double; mDNS via `adb mdns track-services --proto-text`; QR pairing
  (`StartPairing` returns the payload, browse first); registry in `~/.local/state/kite/phone/` (adb keeps its own
  key in `~/.android`, left there); state machine with backoff.
- **Battery:** the adb server and mDNS tracking run only while at least one phone is paired and the screen is
  unlocked; Battery saver stops tracking when no session is open; the agent exits after 5 minutes with nothing
  to do.

### Phase 3: Sessions and the desktop (M)  — X-01..X-05
- `LaunchApp` spawns scrcpy with `SDL_APP_ID=phone.<id>.<pkg>`, `--window-title=<label>`, fps and size from the
  power mode; watches the log for the empty-home-screen failure and retries (syntax from the spike).
- `.desktop` per app written before the first start (taskbar name and icon); removed on Forget.
- No duplicates: a second launch focuses the window through `wf.call("window-rules/focus-view")`.

### Phase 4: The Phone app (M)  — U-01..U-08
- GTK 3 + kiteui, the family look: sidebar of phones with state, pairing wizard with the QR (python3-qrcode,
  already in Debian: a new dependency to confirm), app grid with search and recent, running sessions with Close,
  Forget with the phone-side instructions, the security warning ("pairing gives this computer full control of
  the phone") in the wizard. `phonectl` CLI for tests.

### Phase 5: Companion APK (L, IN v1 by the owner's choice; built alongside phases 2-3, needed by phase 4's app grid)  — C-01..C-04
- Own repo `iwankurnia/kite-phone-companion`, Kotlin, GitHub Actions build and signing (files-android pattern);
  only `QUERY_ALL_PACKAGES`; catalog + 128 px icons over `adb forward localabstract:`; kite-phone fetches the
  pinned APK and installs it after pairing.

### Phase 6: Hardening and release (M)  — H-01..H-04
- Threat note, user guide page, release notes; release through the normal tag flow. H-03 (several phones) is
  OUT of v1: one phone at a time (owner); the phone's ID stays in app-ids and records so a later version can lift it.

## 3. Where it is built and tested
- Code on either laptop; **phones and the spike need the Fujitsu** (Linux, Wayfire, Wi-Fi). The Windows VMware VM
  can take a phone over USB passthrough (USB mode only; its NAT network blocks mDNS).
- Every change tried on the Fujitsu before commit, as for 2.x so far; commit only on the owner's word.

## 3a. Test phones (owner, 2026-12-07)
- **Sharp AQUOS sense10 on Android 17**: the Wi-Fi 2.0 phone (Mode A: S-03, S-05 auto-reconnect, S-07, S-08).
- **Infinix HOT 60 Pro+ (Transsion, XOS) on Android 16**: no Wi-Fi 2.0; tested over USB and manual Wireless
  debugging (QR pairing works from Android 11), which switches itself off after a reboot or a Wi-Fi change. It shows
  what Android 16 users get without Mode B; whether Mode B is worth building is asked again after the spike.
- Infinix/XOS: expect an aggressive battery manager and possibly extra developer options for input injection (as
  Xiaomi's "USB debugging (Security settings)"): the spike records it. Two brands, no Pixel, no Samsung: the
  findings table says so.

## 3b. Status (2026-12-07, all uncommitted on v2.x)
- Phases 1-5 built. Tested in the Windows VMware VM against the Android 17 emulator (adb reached over an ssh
  reverse tunnel). Not yet on a real phone or on the Fujitsu.
- `tests/shell/test_phone_core.py` and `test_phone_agent.py`: 75 pass in the VM.
- **Built since the plan:**
  - keyboard through `--keyboard=sdk --prefer-text` (uhid loses the on-screen keyboard's text);
  - a Phone settings page (connection, Disconnect, Connect by address, screen-off and sound switches);
  - launchers in Start only while the phone is connected (20 s grace);
  - the agent autostarts at login when a phone is paired and stays while one is.
- **Locked phone:** a locked phone sleeps about 10 s after it is woken, and nothing sent over adb holds it
  awake. Tried and failed: raising `screen_off_timeout`, and injected key presses every 3 or 7 s. The companion
  (version 2, `MIN_VERSION = 2`) has a keep-awake screen (AwakeActivity: `FLAG_KEEP_SCREEN_ON`,
  `showWhenLocked`, direct-boot aware, DUMP-guarded).
  - The agent opens it with the first window, renews it every 2 minutes by broadcast and stops it by
    broadcast. It closes itself 5 minutes after the last renewal.
  - Verified: locked emulator awake for 45 s or more with YouTube live; asleep about 10 s after the last window
    closes; together with screen-off, panel `powerMode=Off` while awake.
- **After a restart, before the first unlock** (`am get-started-user-state` says RUNNING_LOCKED), no ordinary app
  runs. The window would be blank, so the agent says "Unlock … once".
- User guide: [USING.md](USING.md).
- **Open:**
  - the companion repo `iwankurnia/kite-phone-companion` is not created yet, and nothing is in git there;
  - pinning the companion APK for the package;
  - real phones (Sharp on Wi-Fi, Infinix over USB);
  - phase 6 release notes.

## 4. Open questions for the owner
1. Which phones (model, Android version) can be used? Without an Android 17 phone, Wi-Fi 2.0 cannot be tested and
   v1 would be USB + manual Wi-Fi pairing.
2. ~~Companion APK in v1?~~ **Yes, in v1** (owner, 2026-12-07): real icons from the start.
3. ~~Several phones?~~ **One at a time** in v1 (owner, 2026-12-07).
