# Android Phone Integration: Work Items

Companion to `phone-integration-handoff.md` (read it first for context, architecture, and sources). This file turns the plan into discrete, workable items for Claude Code.

## How to work this backlog

- Work in ID order within an epic unless a dependency says otherwise. Do not start an item before its **Depends on** items are done.
- **Gates (G1-G3)** are decisions that need the user. Stop at each gate and ask; do not choose for them.
- Items tagged **[UNVERIFIED]** exist to settle an assumption. Record real results; do not assume the outcome.
- Relative size: **S** = small (hours), **M** = medium (1-2 days), **L** = large (several days). These are rough guesses, not commitments.
- Every item ends with its **Done when** criteria. If you cannot meet them, report why instead of working around them.
- Global definition of done: code builds, has tests where practical, no secrets in the repo, and the relevant doc section is updated.

## Index

| ID | Item | Size | Depends on |
|---|---|---|---|
| **Epic 0: Feasibility spike** | | | |
| S-01 | Set up test environment | S | none |
| S-02 | Build device test matrix | S | none |
| S-03 | Verify adb mDNS and Wi-Fi 2.0 detection | S | S-01, S-02 |
| S-04 | Verify QR pairing flow | M | S-03 |
| S-05 | Test Wi-Fi 2.0 auto-connect behavior [UNVERIFIED] | M | S-04 |
| S-06 | Test `adb_wifi_enabled` toggling on Android 11-16 [UNVERIFIED] | M | S-04 |
| S-07 | Test scrcpy per-app virtual display [UNVERIFIED] | M | S-01, S-02 |
| S-08 | Test Wayland app-id via `SDL_APP_ID` [UNVERIFIED] | S | S-07 |
| S-09 | Test `adb forward` to an app-hosted socket [UNVERIFIED] | M | S-04 |
| S-10 | Record findings and decide gates | S | S-03 to S-09 |
| **G1-G3** | Decision gates | | S-10 |
| **Epic 1: Packaging foundation** | | | |
| P-01 | Package or bundle adb 37+ | M | G1 |
| P-02 | Package scrcpy 4.x and pin the server | M | G1 |
| P-03 | Runtime dependencies and udev rules | S | P-01 |
| **Epic 2: Agent core** | | | |
| A-01 | Agent skeleton, D-Bus interface, systemd unit | M | G2 |
| A-02 | adb wrapper | M | A-01, P-01 |
| A-03 | Device discovery via mDNS | M | A-02 |
| A-04 | QR pairing flow | M | A-03 |
| A-05 | Device registry and secret storage | M | A-01 |
| A-06 | Connection state machine and reconnect | M | A-03, A-05 |
| A-07 | Connection mode detection | S | A-03 |
| **Epic 3: Companion APK** | | | |
| C-01 | Android project skeleton and signing | S | G2 |
| C-02 | App catalog provider | M | C-01 |
| C-03 | Local socket protocol over `adb forward` | M | C-02, S-09 |
| C-04 | Agent installs and updates the companion | M | A-04, C-01 |
| C-05 | Mode B: permission grant and toggle | M | G1, C-04 |
| C-06 | Mode B: network trigger and boot receiver | M | C-05 |
| **Epic 4: Sessions** | | | |
| X-01 | Launch an app via scrcpy | M | A-06, P-02 |
| X-02 | Launch verification and retry | M | X-01 |
| X-03 | Per-app app-id and `.desktop` generation | M | X-01, S-08, C-03 |
| X-04 | Session tracking, no duplicates | M | X-01 |
| X-05 | Close sessions and clean up | S | X-04 |
| **Epic 5: Manager UI** | | | |
| U-01 | UI skeleton and D-Bus client | M | G2, A-01 |
| U-02 | Pairing wizard | M | U-01, A-04 |
| U-03 | Device list and state | S | U-01, A-06 |
| U-04 | App grid with search and offline cache | M | U-03, C-03 |
| U-05 | Launch, running sessions, close | M | U-04, X-04 |
| U-06 | Pin to desktop | S | U-04, X-03 |
| U-07 | Settings and revoke | M | U-03 |
| U-08 | `phonectl` CLI | S | A-01 |
| **Epic 6: Hardening and release** | | | |
| H-01 | Security review | M | most of Epics 2-5 |
| H-02 | Debian packaging | M | most of Epics 2-5 |
| H-03 | Multi-phone support | M | X-04, U-05 |
| H-04 | User and developer docs | S | H-02 |

---

## Epic 0: Feasibility spike

Goal: replace assumptions with measured results before building. Output lives in `docs/spike/`.

### S-01: Set up test environment
- **Do:** Install upstream platform-tools 37.0.0 and scrcpy 4.x (not Debian's older packages). Run your Wayfire session. Note exact versions.
- **Done when:** `adb version` reports 37.0.0 or higher; `adb server-status` shows `mdns_enabled: true` and `mdns_backend: LIBADBMDNS`; `scrcpy --version` reports 4.x. Versions are recorded in `docs/spike/environment.md`.

### S-02: Build device test matrix
- **Do:** List the phones available for testing with brand, model, Android version, and security patch level. Aim for at least one Android 17 phone, one Android 14-16, and one Android 11-13, covering Pixel, Samsung, and Xiaomi if possible.
- **Done when:** `docs/spike/devices.md` has a table, one row per device. If fewer than three phones are available, say so; do not invent rows.

### S-03: Verify adb mDNS and Wi-Fi 2.0 detection
- **Do:** For each device, enable Wireless debugging and run `adb mdns track-services --proto-text`. Capture the `_adb-tls-connect._tcp` entry, including `mdns_service_version`.
- **Done when:** a table records, per device, whether a tls service appears and whether `mdns_service_version` is `2.0` or higher. An empty output is recorded as "network does not support mDNS" along with the network type.

### S-04: Verify QR pairing flow
- **Do:** Implement a throwaway script (any language) that generates a service name and password, prints the QR payload `WIFI:T:ADB;S:<name>;P:<password>;;`, starts browsing mDNS for `_adb-tls-pairing._tcp` **before** showing the QR, then runs `adb pair <ip>:<port> <password>` when the instance named `<name>` appears. Scan from Developer options > Wireless debugging > Pair device with QR code.
- **Done when:** pairing succeeds on at least one device, and the script's mDNS-first ordering is confirmed necessary or unnecessary (record which). Failures are logged with cause.

### S-05: Test Wi-Fi 2.0 auto-connect behavior [UNVERIFIED]
- **Depends on:** an Android 17 device paired in S-04.
- **Do:** Tick "Always allow on this network". Then test in sequence: leave and rejoin the Wi-Fi network; toggle Wi-Fi; reboot the phone; join a different, untrusted network and return. After each, check whether wireless debugging is on and whether `adb devices` lists the phone without manual steps.
- **Done when:** results for each scenario are recorded, including whether the "Always allow" prompt reappears after reboot and whether the pairing survives a week-long idle (note as "not tested" if time does not allow).

### S-06: Test `adb_wifi_enabled` toggling on Android 11-16 [UNVERIFIED]
- **Do:** Install the F-Droid app DevSwitch (or any similar app) on an Android 11-16 phone, grant it once with `adb shell pm grant app.devswitch android.permission.WRITE_SECURE_SETTINGS`, then toggle Wireless debugging through it. Test: toggling while on Wi-Fi, after a Wi-Fi network change, and after a reboot. Note that writing `adb_wifi_enabled` from the host restarts adbd and drops the transport; avoid chaining commands after it.
- **Done when:** per device, results state whether the toggle works silently, whether it persists across reboot and network change, and whether any prompts appear. Brand-specific blockers (for example, vendor resets at boot) are recorded.

### S-07: Test scrcpy per-app virtual display [UNVERIFIED]
- **Do:** On each device, run `scrcpy --new-display=1080x1920/420 --start-app=<package> --flex-display` for at least three apps (one built-in like Settings, one browser, one third-party). Repeat each launch about 20 times. Try `--no-vd-system-decorations`, `--keep-active`, audio, keyboard and mouse input, IME, and resizing the window.
- **Done when:** a table records per device and app: success rate over the runs, count of "empty home screen" failures, resize behavior, audio and input status, and whether any FLAG_SECURE app renders black. The minimum Android version where `--new-display` works is stated from your results, not assumed. On Xiaomi, note whether the "USB debugging (Security settings)" option was required.

### S-08: Test Wayland app-id via `SDL_APP_ID` [UNVERIFIED]
- **Do:** Run `SDL_APP_ID=phone.test.<package> scrcpy --new-display --start-app=<package>` under Wayfire. Confirm the app-id using `WAYLAND_DEBUG=1 scrcpy ... 2>&1 | grep set_app_id` and, if the `ipc-rules` plugin is enabled, `window-rules/list-views` over `WAYFIRE_SOCKET`. Create a `.desktop` file named `phone.test.<package>.desktop` and check that your panel/taskbar shows its name and icon.
- **Done when:** the observed app-id and the taskbar/launcher result are recorded, along with whether SDL3 or SDL2 was used by the scrcpy build under test.

### S-09: Test `adb forward` to an app-hosted socket [UNVERIFIED]
- **Do:** Build a toy Android app that listens on a local (Unix domain) socket and replies with a fixed string. From the host, create a forward (`adb forward tcp:<port> localabstract:<name>`, or `local:` if abstract does not work) and read the reply.
- **Done when:** the working forward syntax is recorded, and the app is confirmed to need no network permission for this.

### S-10: Record findings and decide gates
- **Do:** Consolidate S-01 to S-09 into `docs/spike/findings.md`: what worked, what did not, per device. Update the **UNVERIFIED** list in `phone-integration-handoff.md` section 16.
- **Done when:** the findings file exists and the three gates below have a recommendation attached.

---

## Decision gates (stop and ask the user)

- **G1: Mode scope.** Android 17+ only (Mode A, simplest), or also Android 11-16 (Mode B, needs the companion toggle)? Present S-05 and S-06 results with your recommendation.
- **G2: Stack.** Language for the agent, UI toolkit for the standalone manager app, and how the companion APK is distributed.
- **G3: Binary sourcing.** Ship upstream-built adb and scrcpy binaries or build them in the distro's pipeline (affects P-01 and P-02).

---

## Epic 1: Packaging foundation

### P-01: Package or bundle adb 37+
- **Context:** Debian testing/unstable ships adb 34.0.5-13; Wi-Fi 2.0 needs 37.0.0.
- **Do:** Produce a package (or bundle) of platform-tools 37+ in the distro's repo, per G3. Install it under a path the agent uses explicitly.
- **Done when:** a clean install provides adb 37+; `adb server-status` shows the expected values from S-01; the agent will always run this binary and nothing else.

### P-02: Package scrcpy 4.x and pin the server
- **Context:** Debian's scrcpy is in `contrib`, and its packaging notes say the server jar uses the prebuilt upstream binary.
- **Do:** Package scrcpy 4.x plus the matching scrcpy-server. Pin its checksum, or build the server from source in your pipeline (per G3). Ensure scrcpy is launched with `ADB=<path to the adb from P-01>`.
- **Done when:** `scrcpy --version` is 4.x, the server version matches the client, and the checksum or build recipe is documented.

### P-03: Runtime dependencies and udev rules
- **Do:** Add `libdecor` (for Wayland decorations) and the Android udev rules package (`android-sdk-platform-tools-common`) as dependencies.
- **Done when:** USB-connected phones are visible to a non-root user, and scrcpy windows have decorations under your Wayfire session.

---

## Epic 2: Agent core

### A-01: Agent skeleton, D-Bus interface, systemd unit
- **Do:** Create `agent/` with the chosen stack. Write the D-Bus interface XML in `dbus/` from `phone-integration-handoff.md` section 7 (Manager and Device objects, properties, signals). Provide a systemd **user** unit.
- **Done when:** the agent starts as a user service, exposes the interface on the session bus, and `busctl --user introspect` shows the methods and signals (stubs return "not implemented").

### A-02: adb wrapper
- **Do:** Implement a module that runs the pinned adb binary: start/stop server, `connect`, `pair`, `devices`, `forward`, `install`, `shell`. Always use the pinned path and set the environment consistently.
- **Done when:** unit tests with a fake adb binary cover success, failure, and timeout; the real adb is exercised in an integration test against one phone.

### A-03: Device discovery via mDNS
- **Do:** Use adb's mDNS (`adb mdns track-services --proto-text` or equivalent) as the primary source for `_adb-tls-connect._tcp` and `_adb-tls-pairing._tcp`. Emit `DeviceAdded/Removed`. Detect an empty result as "mDNS not working on this network" and surface it.
- **Done when:** plugging a phone onto the network produces a `DeviceAdded` signal within a reasonable time; leaving produces `DeviceRemoved`.

### A-04: QR pairing flow
- **Do:** Implement `StartPairing()` returning the QR payload, using the sequence validated in S-04 (browse first, then show QR). Emit `PairingResult`. Support `CancelPairing()` and a timeout.
- **Done when:** a clean phone can be paired end to end through D-Bus calls only; the password and service name are random and single-use.

### A-05: Device registry and secret storage
- **Do:** Persist device records (ID, name, model, mode, trusted networks, companion version, cached app list path). Store any secrets in libsecret/keyring. Note that adb's own key store location may be managed by adb itself; see the open item in handoff section 16.
- **Done when:** records survive an agent restart; secrets are not written to plain files; `Forget()` removes the record and any related cache.

### A-06: Connection state machine and reconnect
- **Do:** Implement the states `Unpaired -> Pairing -> Paired(offline) -> Discovered -> ADB-connected -> Companion-ready -> Streaming`, with backoff reconnect and the `State` property.
- **Done when:** a test toggling Wireless debugging off and on moves the device offline and back to ready without manual action, and the state changes are visible via D-Bus signals.

### A-07: Connection mode detection
- **Do:** Read `mdns_service_version` for each device (Mode A if `2.0` or higher) and set the `Mode` property.
- **Done when:** the property is correct on an Android 17 phone and on an older one.

---

## Epic 3: Companion APK

### C-01: Android project skeleton and signing
- **Do:** Create `companion/` (Kotlin, Gradle). Set up release signing with a key stored outside the repo. Declare only the permissions actually needed (initially `QUERY_ALL_PACKAGES`). Do not request any network or local-network permission.
- **Done when:** a signed APK builds reproducibly from CI or a script; the manifest is reviewed for unnecessary permissions.

### C-02: App catalog provider
- **Do:** Enumerate launchable activities with labels, package names, and version codes via `PackageManager`; render icons to 128 px PNG bitmaps (including adaptive icons).
- **Done when:** a test activity lists apps on the phone and produces valid PNGs; results are correct for at least 20 installed apps.

### C-03: Local socket protocol over `adb forward`
- **Depends on:** the forward syntax recorded in S-09.
- **Do:** Define a small versioned protocol (request: list apps / get icon; response: data). Serve it on the local socket from C-02. Agent side: set up the forward, fetch the catalog, cache by package name and version code.
- **Done when:** the agent's `ListApps()` returns the phone's apps with icon file paths; protocol version mismatch is handled with a clear error.

### C-04: Agent installs and updates the companion
- **Do:** After pairing, the agent installs the APK over adb, verifies the APK signature against the pinned signing certificate first, and updates it when its version is older than the agent expects.
- **Done when:** a freshly paired phone gets the companion automatically; a tampered APK is rejected in a test.

### C-05: Mode B: permission grant and toggle (only if G1 includes Mode B)
- **Do:** During pairing, the agent runs `adb shell pm grant <pkg> android.permission.WRITE_SECURE_SETTINGS`. The companion gets a function to set `Settings.Global` `adb_wifi_enabled`, wrapping reads in exception handling (reads can throw `SecurityException` on Android 12+).
- **Done when:** with the permission granted, the companion can turn Wireless debugging on without a dialog on the devices where S-06 showed this works; devices where it did not are documented as unsupported for Mode B.

### C-06: Mode B: network trigger and boot receiver (only if G1 includes Mode B)
- **Do:** Register a network callback (include `FLAG_INCLUDE_LOCATION_INFO` if reading the SSID, with location permission) and a boot receiver. On a trusted network, call the C-05 toggle. Decide from S-06 results whether a foreground service is needed; add one only if required.
- **Done when:** after reboot and joining a trusted network, Wireless debugging turns on with no user action on the S-06 devices where that was feasible.

---

## Epic 4: Sessions

### X-01: Launch an app via scrcpy
- **Do:** Implement `LaunchApp(package, options)`: spawn `scrcpy --new-display=<W>x<H>/<DPI> --start-app=<pkg> --flex-display --window-title=<label>`, with `ADB` pointing at the pinned adb, and `-s <serial>` for the target device. Pass options such as DPI and audio on/off.
- **Done when:** calling `LaunchApp` over D-Bus opens a window for the app on the test phone.

### X-02: Launch verification and retry
- **Do:** Watch scrcpy's output for failure to start the app (the "empty home screen" case seen in prior art). On failure, retry starting the app on the display. The retry syntax comes from S-07 results; do not guess it.
- **Done when:** in a test running 20 launches, the success rate is measured and improved over the baseline from S-07, or the limitation is documented.

### X-03: Per-app app-id and `.desktop` generation
- **Do:** Set `SDL_APP_ID=phone.<device-id>.<package>` for each scrcpy process. Generate `phone.<device-id>.<package>.desktop` with the app label, icon (from C-02), and an `Exec` that calls the agent's `LaunchApp`. Install into `~/.local/share/applications`.
- **Done when:** launched windows show the correct name and icon in the taskbar and launcher, matching S-08 results; entries are removed when the device is forgotten.

### X-04: Session tracking, no duplicates
- **Do:** Track each session by its scrcpy child process. Emit `SessionStarted` and `SessionEnded`. If `LaunchApp` is called for an already-running (device, app), return the existing session instead of starting another.
- **Done when:** launching the same app twice yields one window; killing scrcpy or closing the window emits `SessionEnded`.

### X-05: Close sessions and clean up
- **Do:** Implement `CloseSession(id)`: terminate scrcpy cleanly. Decide per option whether to destroy app content on close (default) or use `--no-vd-destroy-content`.
- **Done when:** closing leaves no orphan scrcpy processes or virtual displays, verified by a test.

---

## Epic 5: Manager UI (standalone app, not shell-integrated)

### U-01: UI skeleton and D-Bus client
- **Do:** Create `ui/` with the toolkit chosen at G2. Connect to the agent on the session bus, subscribe to signals, and handle the agent not running.
- **Done when:** the app opens, shows "agent not running" or the device list, and updates without polling.

### U-02: Pairing wizard
- **Do:** Call `StartPairing()`, render the QR code, show clear instructions (including the warning that pairing grants shell-level access to the phone), react to `PairingResult`.
- **Done when:** a clean phone can be paired using the GUI only.

### U-03: Device list and state
- **Do:** Sidebar listing devices with state (offline, connecting, ready, streaming) and mode.
- **Done when:** states update live as the phone connects and disconnects.

### U-04: App grid with search and offline cache
- **Do:** Grid or list with icons and labels, search, pinned and recent. Show cached entries greyed out when the device is offline.
- **Done when:** the list renders instantly from cache, refreshes on `AppsChanged`, and filters by search text.

### U-05: Launch, running sessions, close
- **Do:** Launch button per app with per-app options (size/DPI, audio, flex display). A running-sessions view with close buttons. If an app has an active session, show "already running" and disable duplicate launch.
- **Done when:** the full launch-and-close flow works from the GUI.

### U-06: Pin to desktop
- **Do:** A "pin" action that creates (or ensures) the `.desktop` entry from X-03.
- **Done when:** a pinned app appears in the launcher and launches correctly even when the manager UI is closed.

### U-07: Settings and revoke
- **Do:** Show trusted networks, companion version, and a "Forget device" action. Explain that the user should also remove the workstation on the phone (Wireless debugging > Paired devices > Forget, or "Revoke adb debugging authorizations").
- **Done when:** forgetting a device removes the registry entry, cache, and `.desktop` files, and shows the phone-side instructions.

### U-08: `phonectl` CLI
- **Do:** Commands for list devices, list apps, launch, close, forget, using only the D-Bus API.
- **Done when:** each command works and returns non-zero exit codes on failure.

---

## Epic 6: Hardening and release

### H-01: Security review
- **Do:** Review against handoff section 9: per-device trust, keyring storage, APK signing and verification, no listening sockets on the phone, session-bus-only exposure on the laptop, no legacy `adb tcpip`. Write a short threat note.
- **Done when:** each requirement is marked met or has an open issue.

### H-02: Debian packaging
- **Do:** Produce `.deb` packages for the agent, UI, CLI, and companion APK, with correct dependencies (pinned adb, scrcpy, libdecor), the systemd user unit, and `.desktop` templates.
- **Done when:** a clean install of the distro plus the packages works end to end with a real phone, following only the user docs.

### H-03: Multi-phone support
- **Do:** Verify the registry, sessions, app-ids, and UI handle two phones at once (the device ID is already part of the app-id).
- **Done when:** two phones can be connected and streaming different apps simultaneously with no cross-talk.

### H-04: User and developer docs
- **Do:** User guide (pairing, trusted network, troubleshooting mDNS and client isolation, OEM settings such as Xiaomi's extra USB debugging option) and a developer guide (architecture, protocol, testing).
- **Done when:** a new user can pair and launch an app by following only the guide.

---

## Suggested first five items

1. S-01 and S-02 (environment and device matrix) in parallel.
2. S-03 (mDNS check).
3. S-07 (virtual display test), which does not depend on pairing if a phone is connected by USB.
4. S-04 (QR pairing script).
5. S-10, then ask the user for G1-G3.
