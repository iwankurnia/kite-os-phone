# KiteOS Phone: mapped keys (port of the macOS edition's key mapper)

Written 2026-12-11 on the Mac. The macOS edition of KiteOS Phone
([kite-phone-mac](https://github.com/iwankurnia/kite-phone-mac) v1.0.0) has a key
mapper that the owner tried and liked; this is how to bring it to KiteOS.
Nothing here is built yet. Continue on the Fujitsu with the usual flow
(request → try on the device → owner's OK → commit, push, release).

## What it does on the Mac (the owner's choices, 2026-12-11)

- **Keys do touches, per app.** A mapped key plays touches on the phone:
  - **tap** at a point (a double tap optional),
  - **swipe** from A to B (speed: quick 120 ms, normal 180 ms, slow 400 ms),
  - **hold**: the finger stays down while the key is held,
  - **joystick**: four keys (up, left, down, right, e.g. W A S D) drag one
    finger from a centre by a radius; two held = diagonal; all let go = back
    to the centre and up,
  - **macro**: recorded taps and swipes played back with their timing.
- **An editor on the window.** A keyboard button on the title bar: its menu has
  **Mapped Keys** (on/off) and **Edit Keys…**. The editor draws the keys on the
  picture as markers (swipes as arrows, joysticks as a circle with four keys,
  macros with a ▶ badge). A strip at the top picks the kind (Tap · Swipe · Hold
  · Joystick · Macro), then: press the key, click (tap/hold), drag (swipe), drag
  out the circle then press its four keys (joystick), or Record … Stop (macro:
  nothing reaches the phone while recording). Drag a marker to move it;
  right-click: change key, double tap, swipe speed, delete. A key used twice is
  "Replaced". **Reset to Preset**, **Clear All**, **Done** (or Esc) saves.
- **Per app, with video presets.** TikTok (`com.ss.android.ugc.trill`,
  `com.zhiliaoapp.musically`), Instagram and YouTube start with: ↓ swipe up 40 %
  through the centre (next video), ↑ swipe down (previous), Space tap the
  centre (play/pause), ← / → a quick double tap at 25 % / 75 % of the width
  (YouTube's 10 s seek). A preset is copied into the app's own keymap the first
  time, then editable.
- **On with a toggle.** Mapped keys are on in apps that have keys; ⌃⌘K (and the
  button) switches them off to type, remembered per app; a short "Keys on /
  Keys off" note shows over the picture. When off, every key behaves as before.
- **Priority.** A mapped key (never a ⌘ combination; Shift ignored, so Shift+W
  still moves a joystick) is taken by the mapper; unmapped keys reach the app
  as today.
- **Points are fractions** (0…1) of the picture, so keys survive resizing, the
  fit switch and full screen. A joystick's radius is a fraction of the
  picture's shorter side, so it stays round.
- **No stuck fingers.** Every held touch is released when the window loses
  the keyboard, the mapper is switched off or the stream restarts.

## The saved format (keep it the same, so keymaps can be shared)

One JSON file per Android package (the same app on another phone shares it):
the Mac keeps them in `~/Library/Application Support/KitePhone/keys/<package>.json`;
KiteOS could use `~/.local/state/kite/phone/keys/<package>.json`.

```json
{ "version": 1, "enabled": true, "preset": "TikTok",
  "bindings": [
    { "kind": "tap", "keys": [49], "at": {"x": 0.5, "y": 0.5}, "taps": 1 },
    { "kind": "swipe", "keys": [125], "at": {"x": 0.5, "y": 0.7}, "to": {"x": 0.5, "y": 0.3}, "durationMs": 180 },
    { "kind": "hold", "keys": [3], "at": {"x": 0.8, "y": 0.8} },
    { "kind": "joystick", "keys": [13, 0, 1, 2], "at": {"x": 0.2, "y": 0.75}, "radius": 0.12 },
    { "kind": "macro", "keys": [46], "at": {"x": 0.5, "y": 0.5},
      "steps": [{"t": 0, "phase": "down", "x": 0.5, "y": 0.5}, {"t": 60, "phase": "up", "x": 0.5, "y": 0.5}] }
  ] }
```

`keys` are **macOS virtual key codes** on the Mac (49 Space, 123–126 arrows,
13/0/1/2 W/A/S/D). For KiteOS use Linux evdev codes, and add a `"key"` name
field (`"Space"`, `"W"`, `"Down"`) to both editions so a keymap moves between
them; the Mac would read the name when present.

Mac source to port from (Swift, with tests):
`Sources/KitePhoneCore/Keymap.swift` (model, presets, store),
`Sources/KitePhoneStream/KeyMapper.swift` (`KeyPlanner`: key event → timed
touches, pure; `TouchPlayer`: sends them, fractions → frame pixels at send
time, a pointer id per binding, 0x1000 + its place),
`Sources/KitePhoneStream/KeyEditorView.swift` (the editor overlay),
`Tests/KitePhoneStreamTests/KeyMapperTests.swift`.

## How to do it on KiteOS

The catch: KiteOS shows phone apps with the stock `scrcpy` program, which has
no way for another program to inject touches. Two ways:

**A. With KiteOS Phone's own client** (SMOOTHER-STREAMING.md §4). The client
owns the control socket, so the mapper sends `INJECT_TOUCH_EVENT` itself
(pointer ids per binding, multi-touch, exact timing), as the Mac does. Do the
mapper after §4 if §4 is going ahead: it is then mostly a port of
`KeyPlanner`/`TouchPlayer`.

**B. Before that, through the compositor.** kite-wayfire's `kite-phone-keys`
plug-in already takes keys from phone windows and plays a wheel step through
a virtual `wlr_pointer` of its own. Add a virtual **`wlr_touch`** device the
same way: taps, swipes, holds and the joystick become touch down / motion /
up at window coordinates; SDL hands them to scrcpy, which forwards them as
Android multi-touch. The plug-in reads the keymap file (inotify, no polling)
for the focused window's app id (`phone.<id>.<package>`).

**The editor** either way: a GTK overlay window (kite-phone's Python/GTK)
placed exactly over the phone window's picture (Wayfire IPC gives its
geometry), opened from a keyboard button kite-decor draws on the title bar
(next to Back, as `kite-phone-back.hpp` does), saving the JSON above. Ctrl+Alt+K
would be KiteOS's toggle (⌃⌘K on the Mac), shown as a short note over the
window.

**Battery** (KiteOS's battery-first rule): nothing runs unless a mapped key is
pressed; timers only while a swipe, hold, joystick or macro plays; the keymap
is read when the window opens and when the file changes.

## Built 2026-12-11 (way A, in KiteOS Phone's own window)

Tried on the Fujitsu with the owner in YouTube ("Editor works").

- `kitephone/client/keymap.py`: the model, presets (TikTok, Instagram,
  YouTube) and store, `~/.local/state/kite/phone/keys/<package>.json` in the
  Mac's format with evdev codes and a `"key"` name beside them ("Space",
  "Down", `["W","A","S","D"]`); a preset is written to the app's file on
  first load, as on the Mac. Tests: `tests/shell/test_phone_keymap.py`.
- `kitephone/client/keyplan.py`: `KeyPlanner` (key -> timed touches, pure)
  and `TouchPlayer`, wrapped as `KeyMapper` for the window; pointer ids
  0x1000 + the binding's place; every finger let go when the window loses
  the keyboard, the keys are switched off, edited, or the window closes.
  Ctrl, Alt, AltGr and Super combinations are never taken (Ctrl+Up/Down is
  kite-phone-keys'); Shift is ignored, as on the Mac.
- `kitephone/client/editor.py`: the editor, a see-through GTK pop-up over
  the live picture (the picture's own surface lies over the main window, a
  pop-up over both), ported from `KeyEditorView.swift`: Tap · Swipe · Hold ·
  Joystick · Macro, Record/Stop, Reset to preset, Clear all, Done; drag to
  move, right-click for double tap, swipe speed, change key, delete.
- The window (`window.py`): Ctrl+Alt+K switches the app's keys on and off,
  remembered per app, with a "Keys on" / "Keys off" note (a pop-over, so it
  shows over the picture); keys go to the editor while it is open.
- The title bar's keyboard button: kite-decor (plug-ins 0.5.24), left of the
  fit switch on app windows, runs `phonectl keys APP-ID` -> the agent's
  KeysMenu -> SIGUSR1 to the window, which shows its menu under the button
  (Mapped keys, Edit keys...). scrcpy's windows have no mapped keys (the
  agent says so).

Battery: nothing runs unless a mapped key is pressed; GLib timers only
while a tap, swipe, hold, joystick or macro plays.

## Suggested order (as planned)

1. The format and the presets (Python model + tests, sharing the Mac's JSON).
2. Playing keys: B (compositor `wlr_touch`) now, or A if the own client is
   being built; TikTok's presets first, tried on the Fujitsu.
3. The toggle and its note.
4. The editor overlay and the title-bar button.
5. Joystick and macro recording last (they need the editor).
