# Android Phone Integration: Planning Handoff (v2, researched)

Research date: 2026-12-04. Version 1 contained assumptions; this version replaces them with findings from primary sources where possible. Section 16 lists what was verified (with sources) and what is **still unverified**. Items marked **UNVERIFIED** must be tested before you rely on them.

## 0. How to use this document (for Claude Code)

- Treat sections 2 and 3 as requirements and decisions. Do not re-litigate them without asking.
- Start with **Milestone 0 (feasibility spike)**. Report findings before starting M1.
- Anything marked **UNVERIFIED** must be confirmed against real devices or source before use.
- Ask the user about section 14 (open questions) before making choices that depend on them.
- Prefer small, testable increments. Each milestone has acceptance criteria.

## 0.1 What the research changed (read first)

1. **Android 17 + adb 37.0.0 ("ADB Wi-Fi 2.0") now does most of what the companion APK was going to do.** Google documents that the device automatically connects to the workstation when it joins a *wireless-debugging trusted network* ("Always allow on this network"), and adbd turns Wi-Fi debugging off on untrusted networks and re-enables it on trusted ones. So the design needs **two connection modes**: native Wi-Fi 2.0 (Android 17+) and a legacy fallback (Android 11-16) using the companion APK to toggle Wireless debugging.
2. **Debian's adb is too old for Wi-Fi 2.0.** Debian testing/unstable ships adb 34.0.5-13 (35.0.2 only in experimental); Wi-Fi 2.0 needs platform-tools 37.0.0. Your distro must package or bundle adb 37+.
3. **scrcpy 4.0 added `--flex-display` (`-x`)**, which resizes the virtual display with the window, and moved to **SDL3**. Version 1's idea of writing a custom client mainly to get resizing is largely obsolete.
4. **QR pairing direction is confirmed:** the *phone* advertises `_adb-tls-pairing._tcp` after scanning; the host browses for it and runs `adb pair`. (Version 1 of this doc had this reversed at one point.)
5. **Android 17 adds a local-network permission** (`ACCESS_LOCAL_NETWORK`) for apps targeting SDK 37+. Design the companion so it **never touches the LAN** (use `adb forward` only), so it needs no such permission.
6. **A prior project does almost exactly this** (scrcpy `--new-display` plus `--flex-display`, per-app Wayland app-id plus `StartupWMClass`). See section 16 for the link; read it before building.

## 1. Context

- The user develops a **Debian-based Linux distro** with its **own desktop environment on Wayland and Wayfire**.
- Goal: Apple-Continuity-style integration for **Android phones**. First feature: **stream individual phone apps to the laptop** as windows.
- The user accepts a custom **host agent** on the laptop and a small **companion APK** on the phone.

## 2. Desired user experience (requirements)

1. Pair once (one guided step).
2. Afterwards, whenever phone and laptop are on the same trusted Wi-Fi, the phone **appears automatically** on the laptop, with no manual ADB steps.
3. The user sees the **phone's app list** (labels and icons) and can **start/open any app**, which appears as its own window.
4. A **standalone desktop manager app** lists devices and apps, shows running sessions, handles pairing, and manages trust and settings.
5. Phone apps appear as ordinary desktop windows with the correct name and icon via standard app-id/`.desktop` matching. No shell or compositor changes are required.

## 3. Decisions already made

- Companion APK on the phone and a host agent on the laptop are acceptable.
- The desktop manager is a **standalone custom app**. It is **not integrated into the shell** (no panel widget, tray requirement, settings-page integration, or shell extension).
- Target desktop: the user's own DE on Wayland/Wayfire. The design must work without Wayfire-specific code; Wayfire integration is optional and post-v1.
- Streaming uses ADB-level privileges (scrcpy server). A normal Android app (MediaProjection) cannot create per-app virtual displays.

## 4. Architecture

```
Companion APK  <--ADB over TLS-->  phone-agent (systemd user service)  <--D-Bus-->  Desktop manager app (standalone)
 (Kotlin)                          (device registry, adb, mDNS,                    <--D-Bus-->  phonectl (CLI)
                                    scrcpy sessions)
                                        |
                                        +-- scrcpy processes --> ordinary Wayland windows (app-id phone.<device>.<pkg>)
```

Principles:
- The **agent owns all state and logic**. UIs are thin D-Bus clients. Closing the GUI must not kill running streams.
- Do **not** reimplement the ADB TLS protocol. Use a single, pinned `adb` binary (see section 12 on version conflicts).
- No extra network listener on the phone. Companion-to-laptop data goes through `adb forward` (documented to work with `tcp:` and `local:` targets).

### 4.1 Two connection modes (new)

| | Mode A: native Wi-Fi 2.0 | Mode B: legacy fallback |
|---|---|---|
| Phone | Android 17+ | Android 11-16 |
| Host adb | 37.0.0+ | 37.0.0+ recommended (works with older, but see section 12) |
| Auto-enable on trusted network | Done by the OS (user ticks "Always allow on this network" once) | Done by the companion APK (needs `WRITE_SECURE_SETTINGS`) |
| Auto-connect | adb server with new mDNS stack | Agent resolves `_adb-tls-connect._tcp` via mDNS |
| Detection | `mdns_service_version: "2.0"` in `adb mdns track-services --proto-text` | absent or lower |

The agent detects the mode per device and records it. Mode B code can be deferred if the user only targets Android 17+ (open question).

## 5. Components

### 5.1 Companion APK (Kotlin)

Responsibilities (reduced from v1):
- **App catalog provider (all modes):** read launchable activities, labels, and icons from `PackageManager` (needs `QUERY_ALL_PACKAGES`; acceptable for sideload/F-Droid/own-repo distribution). Render adaptive icons to bitmaps (e.g., 128 px PNG). Serve over a **local socket only**, reached by the agent via `adb forward`. This avoids parsing APKs with `aapt2`.
- **Mode B only, network trigger:** register a network callback (the `registerNetworkCallback(NetworkRequest, PendingIntent)` overload exists; **UNVERIFIED** whether it reliably wakes a stopped app on all OEMs) plus a `BOOT_COMPLETED` receiver. On a trusted Wi-Fi network, enable Wireless debugging by writing `Settings.Global` key `adb_wifi_enabled` (needs `WRITE_SECURE_SETTINGS`, see below).
- **Mode B only, SSID check:** reading the SSID needs location permission and `FLAG_INCLUDE_LOCATION_INFO` (API 31+) on the network callback. Treat SSID as a coarse gate; ADB's TLS key pinning is the real authentication.
- **No LAN access.** Do not advertise NSD services or open sockets. Presence is derived from adb's own mDNS service. (Android 17 requires `ACCESS_LOCAL_NETWORK` for apps targeting SDK 37+ that use LAN TCP/UDP/mDNS; legacy-target apps with INTERNET get it implicitly.)
- **Distribution:** installed by the agent over ADB during pairing; updates via the agent. Verify APK signature on the host side before install.

`WRITE_SECURE_SETTINGS` facts (verified): it cannot be granted by a dialog; grant once with `adb shell pm grant <pkg> android.permission.WRITE_SECURE_SETTINGS` (or via Shizuku/root). Existing apps (e.g., DevSwitch on F-Droid, adb-auto-enable) use exactly this to toggle `adb_wifi_enabled`. Caveats reported in the wild:
- Some vendor builds reset the setting at boot (reported on Meta Quest and Chromecast with Google TV); behavior on phones is **UNVERIFIED** per OEM.
- Writing `adb_wifi_enabled` from the host restarts adbd and drops the transport mid-command; do not chain other commands after it in the same shell.
- On Android 12+ reading some hidden settings can throw `SecurityException`; wrap reads.
- Users report the "Always allow on this network" prompt reappearing after reboot; the "Disable adb authorization timeout" developer option is the commonly suggested mitigation (**UNVERIFIED** for Android 17).

### 5.2 Host agent (systemd user service)

Suggested stack: Rust + `zbus` (**open question**).

Responsibilities:
- **mDNS discovery:** use adb's own mDNS (`adb mdns track-services --proto-text` / `adb mdns services`) as the primary source, since Wi-Fi 2.0's adb server has a new mDNS stack. Alternatively Avahi via D-Bus. Check `adb server-status` for `version`, `mdns_enabled: true`, and `mdns_backend` (see section 12).
- **Pairing:** see section 6.
- **Device registry:** device ID/serial, name/model, connection mode, trusted networks, cached app list and icons, companion version. Keep ADB key material in libsecret/keyring where possible (note: the adb server reads its own key from `~/.android`; **UNVERIFIED** how to relocate it safely).
- **App catalog:** from the companion via `adb forward`; cache keyed by package name and version code. Fallback: `scrcpy --list-apps` (verified to exist since scrcpy 3.0; name lookup with a `?` prefix is slow, so use package names).
- **Session manager:** one scrcpy process per (device, app). Command shape, verified against scrcpy docs:
  `scrcpy --new-display=<W>x<H>/<DPI> --start-app=<pkg> --flex-display --window-title=<label>` plus `--no-vd-system-decorations` when the device shows a broken launcher UI.
  Needs scrcpy >= 3.0 for virtual display and >= 4.0 for `--flex-display`. By default closing the display destroys the app; `--no-vd-destroy-content` moves apps to the main display instead.
  **Known failure mode from the prior art:** if the phone is slow to create the display, `--start-app` can fail and the window shows an empty home screen. The agent should watch scrcpy's log and retry starting the app (e.g., via `adb shell am start --display <id> ...`, **UNVERIFIED** syntax) instead of assuming success.
- **Session tracking:** track each session by its scrcpy child process (start, exit, crash). No compositor support needed. Optional `WindowControl` interface for Wayfire later (default: no-op).
- **Per-app app-id:** set `SDL_APP_ID=phone.<device-id>.<package>` in the scrcpy process environment (SDL3 hint; SDL hints can be overridden by an environment variable named like the hint). The generated `.desktop` file name must match the app-id exactly. For an SDL2 build of scrcpy (e.g., Debian's 3.3.4), the Wayland equivalent is `SDL_VIDEO_WAYLAND_WMCLASS`. Verify against the scrcpy build you actually ship.
- **Wayland client settings:** SDL3 prefers Wayland by default; older SDL2 scrcpy builds need `SDL_VIDEODRIVER=wayland`, and `libdecor` may need to be installed for window decorations.

### 5.3 Desktop manager app (standalone)

- A normal standalone desktop app and a thin D-Bus client of the agent. Not integrated into the shell. Toolkit is an **open question** (section 14).
- Views: device sidebar with connection state; pairing wizard with QR code; app grid/list with search, pinned and recent apps, offline cache greyed out; running sessions with close buttons; per-app launch options (window size/DPI, audio on/off, flex display on/off); settings (trusted networks, revoke device, companion status/version).
- "Pin to desktop" generates a `.desktop` file.
- Also provide a `phonectl` CLI. No tray icon in v1; the agent keeps connections and sessions alive whether or not the app window is open.
- The app cannot ask the compositor to focus an existing window, so it shows "already running" for apps with an active session and disables duplicate launches.

### 5.4 Wayfire integration (optional, post-v1)

Not required for the standalone-app design. Verified building blocks if wanted later:
- Wayfire's IPC socket is found via `WAYFIRE_SOCKET`. The `ipc-rules` plugin exposes `window-rules/list-views`, `window-rules/view-info`, `window-rules/focus-view`, `window-rules/get-focused-view`, `window-rules/close-view`, and `window-rules/events/watch` (with an `events` list). The exact field name for a view's app-id in responses is **UNVERIFIED**.
- Wayfire ships an `xdg-activation` plugin implementing xdg-activation-v1, and supports fractional-scale-v1 (added in 0.8.x). Whether your shipped plugin set enables them is **UNVERIFIED**.

## 6. Pairing and connection flow

Verified QR flow (used by Android Studio and several open-source tools):
1. The agent generates a one-time service name (Android Studio uses `studio-<random>`) and a random password, and renders a QR with payload `WIFI:T:ADB;S:<name>;P:<password>;;`.
2. User opens Developer options > Wireless debugging > Pair device with QR code and scans it. (The stock camera app will not start pairing.)
3. **The phone then advertises** `_adb-tls-pairing._tcp` with instance name `<name>`. The agent **browses** mDNS for that instance (the advert is short-lived, so start browsing *before* showing the QR) and runs `adb pair <ip>:<port> <password>`.
4. After pairing, the phone advertises `_adb-tls-connect._tcp` (the port differs from the pairing port and changes whenever Wireless debugging is toggled). The agent runs `adb connect` or relies on the adb server's auto-connect.
5. Agent installs the companion APK; in Mode B also grants `WRITE_SECURE_SETTINGS` and records trusted network(s).
6. Mode A: user ticks "Always allow on this network" once. Afterwards the OS re-enables and reconnects automatically on that network (per Google's documentation).

Official pairing-code fallback: `adb pair ipaddr:port` then enter the 6-digit code.
Pairing lasts until the user forgets the workstation or revokes authorizations on the phone. Some reports say authorization can expire after a week of non-use unless "Disable adb authorization timeout" is on (**UNVERIFIED** for Android 17).

Network requirement: multicast must work between laptop and phone; the Wear OS docs and tool docs warn that AP/client isolation breaks this. Detect with `adb mdns track-services` returning empty.

## 7. D-Bus API draft (`org.yourdistro.Phone1`, session bus)

Manager:
- Methods: `ListDevices()`, `StartPairing() -> qr_payload`, `CancelPairing()`
- Signals: `DeviceAdded`, `DeviceRemoved`, `PairingResult(success, device_id, error)`

Device object:
- Properties: `Id`, `Name`, `Model`, `State` (`offline | discovered | connecting | ready | streaming`), `Mode` (`wifi2 | legacy`), `TrustedNetworks`, `CompanionVersion`
- Methods: `ListApps() -> a(sssu)` (package, label, icon_path, version_code), `LaunchApp(package, options a{sv})`, `ListSessions()`, `CloseSession(id)`, `Forget()`
- Signals: `AppsChanged`, `SessionStarted`, `SessionEnded`
- Return icon **file paths** in the agent cache directory rather than bytes. Use standard `PropertiesChanged`; the UI never polls.

## 8. Device state machine

`Unpaired -> Pairing -> Paired(offline) -> Discovered -> ADB-connected -> Companion-ready -> Streaming`

Reconnect with backoff. Revoke clears both sides (agent registry/key and the phone's paired-devices entry where possible).

## 9. Security requirements

- An authorized ADB key is effectively shell-level control of the phone. Pairing UX must say so clearly.
- Per-device trust records; revocable from both sides.
- Trusted-network binding: Mode A relies on the OS's trusted-network list. In Mode B use SSID plus gateway identity (SSID alone is spoofable; evil-twin risk) and only auto-enable on trusted networks.
- No additional listening sockets on the phone beyond ADB; companion IPC via `adb forward` only. The agent exposes only a session-bus D-Bus API.
- Sign the companion APK; define the update channel; the agent verifies the signature before install.
- Any later feature that auto-grants sensitive permissions (for example notification access through secure settings) must be explicit, opt-in, and explained.
- Avoid legacy `adb tcpip 5555` (no TLS).

## 10. Known limitations to design around

- **FLAG_SECURE:** secure content renders black. Since Android 12 this is enforced even for the shell user; scrcpy's maintainer says the only workarounds are root or rebuilding the app without the flag. Treat as out of scope; show a clear message.
- Apps may misbehave on secondary displays; OEMs differ. Minimum Android version and OEM behavior for `--new-display` are **UNVERIFIED** (the docs do not state it); test in M0.
- Xiaomi and some other devices need the extra **"USB debugging (Security settings)"** developer option for input injection (a reboot may be needed after enabling it).
- Wireless debugging requires Android 11+ on phones. Audio forwarding needs Android 11+, camera mirroring Android 12+ (scrcpy docs).
- Without Wi-Fi 2.0, Wireless debugging turns off on reboot and when switching Wi-Fi networks (reported by Shizuku-related docs and users).
- Client isolation on guest/public Wi-Fi breaks mDNS and direct connections. The phone-hotspot case is usually most reliable.
- Aggressive OEM battery managers may kill the companion's background work (Mode B). Test Samsung and Xiaomi in particular.
- Focusing an existing window on Wayland needs compositor cooperation. v1 avoids this by preventing duplicate sessions.

## 11. Milestones and acceptance criteria

**M0: Feasibility spike (manual commands, minimal code)**
Test on at least: an Android 17 phone, an Android 14-16 phone, and an Android 11-13 phone; include a Pixel, a Samsung, and a Xiaomi if possible. Use adb 37.0.0 and scrcpy >= 4.0 from upstream.
- Wi-Fi 2.0: does the phone auto-enable Wireless debugging and auto-connect after reboot and after leaving/rejoining a trusted network? Does the "Always allow" prompt reappear after reboot?
- Legacy mode: can a granted `WRITE_SECURE_SETTINGS` app set `adb_wifi_enabled` silently, and does it persist after reboot and Wi-Fi changes?
- `scrcpy --new-display --start-app --flex-display` per app: start reliability (the "empty home screen" failure), resize behavior, audio, input, IME, FLAG_SECURE apps.
- `adb forward` to a socket served by a minimal test app.
- `SDL_APP_ID` effect on the Wayland app-id under your Wayfire build.
- Deliverable: a findings table per device and Android version in `docs/spike/`. Stop and report.

**M1: Agent core.** adb 37 bundling, mDNS discovery, QR pairing, connect, device registry. Acceptance: pair from a clean state using only the agent; reconnect after Wireless debugging is toggled.

**M2: Companion APK.** Catalog provider over `adb forward`; Mode B trigger and permission grant if in scope. Acceptance: agent returns labels and icons for all launchable apps; (Mode B) Wireless debugging re-enables on a trusted network after reboot without user action.

**M3: Sessions and desktop integration.** Session manager with launch verification and retry, per-app app-ids, `.desktop` generation, D-Bus API. Acceptance: launching an already-running app does not create a duplicate session; closing the window ends the session; taskbar and launcher show the correct name and icon.

**M4: Manager UI and `phonectl`.** Acceptance: full flow from pairing to launching an app using only the GUI.

**M5: Hardening and packaging.** Revocation, multi-phone, `.deb` packages (adb 37, scrcpy, scrcpy-server), APK signing and update channel, systemd/AppArmor hardening.

## 12. Packaging and dependency facts (new, verified unless noted)

- **adb:** Debian testing/unstable has `android-platform-tools` 34.0.5-13; 35.0.2 is only in experimental (as of the tracker snapshots in 2026). Upstream platform-tools is 37.0.0. Wi-Fi 2.0 needs 37.0.0+. The distro should package or bundle adb 37+. In adb 37 the default and recommended mDNS backend is `libadbmdns` (older community tools force `ADB_MDNS_OPENSCREEN=1`; do not copy that advice with adb 37). `ADB_MDNS=1` enables mDNS if `adb server-status` reports it disabled.
- **scrcpy:** Debian places it in `contrib`. Snapshots show 3.3.4-1 in sid/testing (with an autoremoval warning), 4.0-1 appearing on the tracker but not yet in testing, and trixie only via backports (3.3.4). Check the current state before depending on it. Features you need: virtual display and `--start-app` (3.0+), `--flex-display` and SDL3 (4.0+). v4.0 also bundles platform-tools 37.0.0 in upstream release packages.
- **scrcpy-server:** the Debian packaging notes say the server jar cannot be built with Debian's android-sdk and the prebuilt upstream binary is used. For a distro this is a supply-chain/reproducibility decision: pin a checksum and mirror it, or build the server from source in your own pipeline.
- **adb version conflicts:** scrcpy and your agent must talk to the **same adb server version**, or one kills the other's server. scrcpy honors the `ADB` environment variable to select the binary; set it for every scrcpy launch.
- Install `libdecor` where needed for Wayland window decorations (scrcpy FAQ notes this).
- Phone-side udev rules: Debian's `adb` recommends `android-sdk-platform-tools-common`.

## 13. Suggested repository layout

```
phone-integration/
  agent/          # Rust daemon (zbus): adb/scrcpy/mDNS/session logic
  companion/      # Android app (Kotlin, Gradle)
  ui/             # standalone desktop manager app
  cli/            # phonectl
  dbus/           # interface XML (single source of truth)
  packaging/      # debian/, systemd units, .desktop templates
  docs/spike/     # M0 findings
```

## 14. Open questions (ask the user)

- Target Android versions: Android 17+ only (Mode A, simplest) or also 11-16 (Mode B)? This is the biggest scope decision.
- Phone brands to support (OEM handling).
- Language/stack for the agent, and the UI toolkit for the standalone manager app.
- How the companion APK is distributed (own apt-like repo, F-Droid, direct).
- Whether to ship upstream-built scrcpy/adb binaries or build them in the distro's pipeline.
- Whether multiple simultaneous phones are needed in v1.

## 15. Later ideas (out of scope for v1)

- Optional shell/compositor integration: Wayfire IPC window tracking and focus, `window-rules` for phone windows, a `wf-shell` panel widget, a settings-page entry, a tray icon.
- Phone notification forwarding via a notification listener to `org.freedesktop.Notifications` with an "Open app" action calling `LaunchApp`.
- A custom Wayland client instead of scrcpy's SDL client, only if M0/M3 show real limits (flex display already covers resizing as of scrcpy 4.0). The scrcpy wire protocol is not a stable public API.
- KDE Connect / Valent protocol for clipboard, SMS, file send, media control; LocalSend/RQuickShare for file transfer; phone-as-webcam (scrcpy camera plus `v4l2loopback`); USB tethering; Miracast/Cast output.
- Base-system plumbing for the above: kernel NCM/RNDIS options, `v4l2loopback-dkms`, MTP (`gvfs-backends`/`libmtp`), BlueZ + `bluez-obexd`, PipeWire HFP.

## 16. Research log

Verified (source):
- scrcpy virtual display, `--start-app`, `--no-vd-system-decorations`, `--no-vd-destroy-content`: scrcpy docs `virtual-display.md`; v3.0 release notes (`--list-apps`, `--start-app=?name` slow).
- scrcpy 4.0: SDL3 migration, `--flex-display`/`-x`, platform-tools 37.0.0: https://github.com/Genymobile/scrcpy/releases/tag/v4.0
- scrcpy requirements/FAQ (Android 5.0+, audio 11+, camera 12+, Xiaomi security setting, `SDL_VIDEODRIVER=wayland`, libdecor, `ADB` env var): https://github.com/Genymobile/scrcpy and its FAQ.md
- ADB Wi-Fi 2.0 (Android 17, adb 37.0.0, auto-connect on trusted network, new mDNS stack, adbd on/off by network trust): https://android-developers.googleblog.com/2026/09/wireless-debugging-adb-wifi-2.html and https://developer.android.com/tools/adb
- adb diagnostics (`adb server-status`, `mdns_service_version: "2.0"`, `ADB_MDNS`, `ADB_MDNS_OPENSCREEN`, `adb forward ... local:`): https://developer.android.com/tools/adb
- Pre-release reporting of the trusted-network auto-enable (Canary builds, Dec 2025): https://androidauthority.com/android-wireless-adb-auto-reconnect-3624945
- QR pairing flow and payload: https://pypi.org/project/adb-qr/ , https://github.com/lindevhard/wadb , https://github.com/matevosashot/adb-wifi-python
- `adb_wifi_enabled` + `WRITE_SECURE_SETTINGS`: https://f-droid.org/en/packages/app.devswitch/ , https://github.com/project-SIMPLE/adb-auto-enable , https://github.com/Jocala/wifiadb ; Shizuku notes: https://github.com/GitMag/UnknownAuto/wiki
- Android 17 local network permission: https://developer.android.com/privacy-and-security/local-network-permission
- `FLAG_INCLUDE_LOCATION_INFO` (API 31) for SSID in network callbacks: https://developer.android.com/reference/android/net/ConnectivityManager.NetworkCallback
- Wayfire IPC methods: https://sources.debian.org/src/wayfire/0.10.0-1/plugins/ipc-rules/ipc-rules.cpp and the pywayfire IPC client; xdg-activation plugin: https://sources.debian.org/src/wayfire/0.9.0-5/plugins/protocols/xdg-activation.cpp ; releases: https://github.com/WayfireWM/wayfire/releases
- SDL: `SDL_APP_ID` hint and matching `.desktop` name (SDL3), Wayland favored by default in SDL3: https://wiki.libsdl.org/SDL3/README-wayland ; SDL2 `SDL_VIDEO_WAYLAND_WMCLASS`: SDL commit "Wayland: Set class for each window".
- Debian packaging state: https://tracker.debian.org/pkg/src:scrcpy , https://tracker.debian.org/pkg/android-platform-tools , https://ftp-master.debian.org/new/scrcpy_3.3.2-1.html
- FLAG_SECURE black content, enforced since Android 12: https://github.com/Genymobile/scrcpy/issues/4160 , https://github.com/Genymobile/scrcpy/issues/3049
- Prior art (read this): https://github.com/losos-project/desktop/wiki/Android-app-support (scrcpy `--new-display`, `--flex-display`, app-id `android.PACKAGE`, `StartupWMClass`, empty-home-screen failure workaround).

Still **UNVERIFIED** (test in M0 or confirm in source):
- Whether Wi-Fi 2.0 re-enables Wireless debugging after a reboot without a new prompt, and whether Android 16 QPR3 also has it.
- Behavior of `adb_wifi_enabled` writes per phone OEM and Android version; persistence across reboot and Wi-Fi changes.
- Minimum Android version and OEM variance for `scrcpy --new-display`; reliability of `--start-app` timing.
- `registerNetworkCallback(..., PendingIntent)` waking a stopped companion app on all OEMs; whether a foreground service is needed and which type.
- ADB authorization timeout behavior on Android 17.
- Wayfire view-info field name for app-id; whether xdg-activation and IPC plugins are enabled in the shipped DE.
- `SDL_APP_ID` taking effect through the environment for the exact scrcpy build you ship.
- Exact `adb shell am start --display` syntax for the retry path; how to relocate the adb server key store.
