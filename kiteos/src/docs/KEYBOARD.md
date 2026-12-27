# On-screen keyboard (KiteOS 2.x)

A keyboard like Android's or iOS's. Switch it on with the **Keyboard** tile in
quick settings (tooltip "On-screen keyboard"). While it is on, it slides up
from the bottom of the screen when a text field gets the focus and slides away
when the focus leaves the field. Switched off, it never appears.

In tablet mode (2026-12-04) the keyboard works by itself, without the tile: see
"Tablet mode" below. On any computer with a touch screen it also comes by itself
whenever no physical keyboard is attached, and it steps aside when you type on a
physical keyboard: see "Automatic" below.

## What it does

- **Layout**: QWERTY letters; **Shift** (tap once for one capital, tap twice
  quickly for Caps Lock, tap again to turn it off); a **123** page (numbers and
  common punctuation); a **#+=** page of more symbols; Backspace (hold to
  repeat), Enter (as wide as Backspace), space, comma, full stop. The bottom
  row is symmetric on every page (page key + comma on the left, full stop +
  Enter on the right) so the space bar is exactly in the middle. There is no hide strip on the board: the
  **hide keyboard** button is a thin chevron-down at the very left of the taskbar (see below). A field
  that wants a number, digits or a phone number opens on the 123 page.
- **With Start and the cards** (2026-12-25): the keyboard's button does not close Start, Quick settings or another
  open card, whose search box or password it is wanted for; they fit themselves in above the taskbar
  (`autohide.taken()`), and the open network of the Wi-Fi list stays in view. In the tablet layout a shade
  pulled down sends the keyboard away, and while one of its text fields has the focus the floating keyboard
  button lies over the shade. Every sign of a US keyboard can be typed (the backtick is on the #+= page).
- **Keys**: large (about a thirteenth of the screen's height each, 44 to 76 px;
  the whole keyboard never takes more than about 40 % of the screen's height,
  and keys are never taller than 1.4 times their width, so a portrait screen
  gets a keyboard in proportion; it follows a screen that turns while shown),
  rounded, drawn in the shell's colours: light, dark and mixed mode and the
  accent colour apply like everywhere else (Enter and an active Shift take the
  accent). The key under a finger is magnified in a pop-up above it, as on
  phones. A character is typed when the finger lifts on it, so a finger can
  slide to the right key first; several fingers can type at once.
- **Hide button** (in the taskbar): hides the keyboard until the focus leaves the field and enters a
  field again (Wayland tells the keyboard about focus changes, not about a tap in
  a field that already has it).
- **Not covering the field**: the keyboard's layer-shell exclusive zone is its
  height, so maximised and snapped windows shrink above it and the taskbar moves
  up with them. **Floating windows are not moved**: Wayfire does not move them
  for a layer-shell zone, so a floating window low on the screen can be covered;
  drag it up. (Move-the-window-into-view is the first follow-up if you want it.)
- Not done: long-press accents, other languages' layouts, word suggestions,
  swipe typing, the lock and sign-in screens.

## How it works, and why this shape

Wayfire 0.9 (Debian 13) has no input-method-v2. Its stock `input-method-v1`
plug-in relays **text-input-v3** (GTK 3 and 4, Chromium/Brave, kite apps) and
text-input-v1 from the focused program to **one** program that bound the old
weston `zwp_input_method_v1`: `activate` when a text field gets the focus,
`deactivate` when it loses it, and the program answers with `commit_string`.
That is exactly "show on focus, hide on leave", and it works for every program
that speaks text-input, with no per-application work.

```
 focused app  --text-input-v3-->  Wayfire input-method-v1 plug-in
                                     |  activate / deactivate / content type
                                     v
   kite-osk (this keyboard) --commit_string--> the field (text)
                            --virtual-keyboard-v1--> Backspace, Enter (keys)
```

Shapes considered:

| Shape | Verdict |
|---|---|
| **kite-osk**: its own small program, layer-shell window, talks input-method-v1 and virtual-keyboard directly in plain ctypes over libwayland-client | **Chosen.** Nothing new installed, looks like the shell (same CSS names), a crash cannot take the shell down, nothing exists while the tile is off |
| A Wayfire plug-in that reports focus over IPC | Not needed: the stock plug-in already does the focus part, and C++ would add a compiled piece to keep in step with Wayfire's ABI |
| squeekboard / wvkbd | They speak input-method-v2 (squeekboard) or virtual-keyboard only (wvkbd), neither of which Wayfire 0.9 can drive for show-on-focus; they would not follow the kite-ui look; and each is a new package |
| pywayland (`python3-pywayland`) | A new dependency (the bindings are about 1.5 MB installed); ctypes over the library GTK already needs does the same for ~300 lines |

Files (all in `kite-shell`, package `packages/kite-shell/`):

| File | What |
|---|---|
| `usr/lib/kite/shell/kite-osk` | the program (dies with the shell) |
| `kiteshell/oskview.py` | the window, drawing, touch and mouse, slide, show/hide timing |
| `kiteshell/oskmodel.py` | layouts, Shift/Caps, visibility rule, sizes (no GTK) |
| `kiteshell/oskwl.py` | input-method-v1 and virtual-keyboard in ctypes |
| `kiteshell/osk.py` | the setting, starting and stopping kite-osk, the tablet-mode condition |
| `kiteshell/tablet.py` | tablet mode and auto-rotate |
| `kiteshell/quick.py` | the Keyboard tile |
| `usr/bin/kite-shell-config` | puts `input-method-v1` in the plug-in list |
| `usr/share/kite/shell/osk.css` | colour names for the keys |
| `tests/shell/test_osk_*.py` | tests |

The setting is `[kite-shell] osk = true` in `~/.config/kite/shell.ini`
(`kite-shell-config set kite-shell osk true`), so it survives a restart. The
shell watches the file (its shared inotify monitor); on `true` it starts
`kite-osk`, on `false` it stops it. If `kite-osk` dies it is started again,
at most three times a minute.

### Why the compositor plug-in is loaded even when the tile is off

A program binds the text-input interface when it starts. One that started
before the plug-in was loaded (checked in the test VM with a GTK 3 window, and
with the Text Editor's shared host) never sees it and never reports text
focus, so a plug-in loaded only when the tile goes on would leave every open
window, and the Start menu, without a keyboard until restarted. So
`kite-shell-config` keeps Wayfire's `input-method-v1` in the plug-in list
whenever `kite-osk` is installed. With the tile off nothing binds the input
method, so the plug-in only sees programs enable and disable text-input and
relays them to nobody. **After an update from a version without the keyboard,
sign out and in once** so that every program starts with the plug-in loaded.

Chromium/Brave needed no flag (checked: omnibox shows the keyboard, page focus
hides it, typing works). Brave must also have been started after the plug-in
was loaded.

### Tablet mode

`kiteshell/tablet.py` decides when the computer is a tablet and calls
`osk.set_condition("tablet", True)` (False when the keyboard is back).

Decision (owner to confirm): **while tablet mode lasts, the keyboard works without the
Keyboard tile**; the tile shows as on, and clicking it in tablet mode switches the
keyboard off (and on again) until tablet mode ends. That choice is for the session only
and is never written to `shell.ini`; in laptop mode the tile is exactly as before
(`osk = true|false`, saved). Rather than switching the saved tile on by itself, this
leaves the owner's own setting alone and needs no "turn it back off" step.
Any other named condition passed to `set_condition` is still an extra "and".

Where tablet mode comes from:

| Source | Used when | How |
|---|---|---|
| the kernel's `SW_TABLET_MODE` switch (what "Intel HID switches" sends on a detachable) | a switch device exists (`/sys/class/input/eventN/device/capabilities/sw` bit 1) | the shell opens the evdev node, asks once (`EVIOCGSW`) and then waits in the main loop for the next toggle; `71-kite-input.rules` tags switches `uaccess` so the signed-in user may read them |
| no keyboard (no device with the keyboard handler, LEDs and key repeat in `/proc/bus/input/devices`) | no such switch **and** `/sys/class/dmi/id/chassis_type` is 30, 31 or 32 | inotify on `/dev/input`, looked at again 600 ms after the last change |
| nothing | everything else (the Chromebook, ordinary laptops) | `tablet.py` starts nothing |

logind does not expose the switch and Wayfire 0.9 does not pass it on over IPC, so the
direct evdev read is the cleanest event-driven source that needs no compiled piece.

Entering tablet mode also turns on auto-rotate (Rotation lock tile, quick settings,
only with an accelerometer); leaving it turns it off and puts the screen back as the
owner had it. Rotation: `iio-sensor-proxy` (`net.hadess.SensorProxy`,
`AccelerometerOrientation`) is claimed only while rotation is on; the built-in screen
(eDP, LVDS, DSI) is turned with `[output:NAME] transform`, as Settings > Display does; the
compositor plug-in kite-touch keeps the built-in touch screen and pen mapped to that screen, so
that wlroots turns their input with it (and a second screen does not stretch it). The owner's
own transform is noted in `~/.local/state/kite/rotate.json` and put back when rotation stops (or at the next start, if
a session ended turned). Unlocking rotation in laptop mode is `[kite-shell] rotation_unlocked`.

## Size, pop-up and order (2026-12-04)

**Key height.** By physical size where the output reports it (`KITE_OSK_MM`
overrides it for tests): 7.5 mm up to a 190 mm diagonal (phones), 9.0 mm from
300 mm (tablets), linear between; a report that gives under 40 or over 600 dpi
is ignored. Without a usable report: screen height / 18, clamped to 40-60 px.
The board never takes more than 40 % of the screen height, and never more than
1.4 times its width in portrait. Icon strokes are `max(1.2, 0.42 * key height * 0.085)`
px, the weight of the key font.

**Pop-up.** Shown over a held key only when the key is too small to read under
a finger: physical width under 8 mm, or (no size reported) narrower than 2.2
font heights. On a laptop panel the keys are larger and no pop-up shows.

**Order, bottom up: keyboard, taskbar, windows, with one resize each way.**
Wayfire stacks reserved areas (exclusive zone above 0) in the order they
registered, so a keyboard that reserved its own space sat ABOVE the taskbar.
The first fix swapped them by dancing the zones (taskbar 0, keyboard zone,
taskbar zone), and that was the glitch the owner saw (2026-12-04): a maximised
window was resized three times in about 120 ms (958, 998, 745, 705 px high),
and the taskbar vanished under the sliding keyboard and popped up above it a
moment later (frames: `before_slow_open.png`). Now the keyboard NEVER reserves
space (zone -1: the screen's edge, over everything) and the taskbar carries its
space. State file `$XDG_RUNTIME_DIR/kite/osk-state`, one line
`<state> <height> <from> <to> <ms> <t0>` (inotify in the shell, nothing while idle):
`opening` at the start of the slide (from and to are the window's offsets, ms its
length, t0 its start in CLOCK_MONOTONIC microseconds): the taskbar's surface is
made tall (the keyboard's height more, see-through, input only on the bar) and
the bar is lifted by the keyboard's visible height on the same curve and clock
(`oskmodel.lift_at`), so they move as one; `shown`: the taskbar's zone becomes
its own plus the keyboard's height, so windows resize once, hidden behind the
keyboard; `closing`: the zone is its own again at once (windows grow once, while
the keyboard still covers that space) and the bar lowers in step; `hidden`: the
surface is normal again (also what the shell assumes when kite-osk dies).
Trade-off: the taskbar surface is as tall as the keyboard while it is up (cheap,
the extra is transparent and takes no input), and the taskbar and keyboard run
two animations on one clock, so they can differ by a frame, where one
transaction would not; Wayland has no way to move two surfaces of two clients in
one. An auto-hiding bar is not lifted (the keyboard just reserves its space).
Measured at real speed (maximised window, VM): one resize on open (at the end
of the slide), one on close (at its start), none in between.

**Start-up.** A layer-shell window mapped for the first time by a text field's
focus does not always get its first frame. kite-osk therefore maps its window
once, invisibly, 700 ms after start (for 250 ms) and queues focus events until
then, in order. This also fixed the keyboard not appearing when a field was
already focused as the tile was switched on.

**Test-only hooks (off by default, never set by the shell):** `KITE_OSK_MM=WxH`,
`KITE_OSK_SLOW=N` (slide N times slower), `KITE_OSK_FRAMELOG=1` (per-frame log).

## Audit (2026-12-04)

Animation, frame by frame (slowed 12 times, 104 screenshots, frame log):
ease-out cubic, 180 ms; the first frame is at the starting offset (no jump);
offsets are monotonic with no gaps (the longest 33 ms between frames at 12 times
slow in the VM, which has no vsync); closing starts from the current offset;
no wrongly sized first frame once the start-up mapping is in place; windows
and taskbar resize once, at the end of opening and the start of closing, not per
frame. Close timing: the 120 ms deferral still holds between fields. Contact
sheets: scratchpad `contact_slide_up.png`, `contact_slide_down.png`.

Open: screen-reader names on the keys and a touch screen were not checked (contrast and
the dark/mixed review are in the colour audit below); Text Editor windows wider
than the portrait screen still do not fit (cause not found).

## Hide button in the taskbar (2026-12-04)

The button is `hide-keyboard` in `kiteshell/panel.py`, packed at the very left of the
bar, 40 x 36 like an app's button, a thin (1.4 px) chevron-down drawn with cairo in
the bar's text colour (so it follows light, dark and mixed mode), tooltip and
accessible name "Hide keyboard". It is visible while the keyboard state is `opening`
or `shown` and gone on `hidden` (`oskmodel.hide_button_visible`), which includes a
kite-osk that died (the shell publishes `hidden` when the process ends) and a shell
that restarts while the keyboard is up (one look at the state file at start).
Because the taskbar group is the bar's centre widget, GTK centres it on the whole
bar: the button never moves it (checked with a pixel diff of the centre group, shown
against hidden: 0 of 19 440 pixels differ, in light and in dark/mixed mode). In the
left-aligned layout the group sits after the button, so there it does shift.

Click: the shell sends SIGUSR1 to kite-osk (`osk.hide_keyboard`, the Runner's process),
which runs the same `hide_key` as the old chevron: the same slide, the zone hand-back
and the `hidden` state, so the taskbar returns to the edge as before. Event-driven; no
polling, no extra socket. The board lost its 30+ px strip and its zone is that much
smaller.

## Colour audit, light / dark / mixed (2026-12-04)

The keyboard takes the shell's tokens (osk.css: `shell_tile`, `shell_surface`,
`shell_accent`), so it follows the mode. In mixed mode the shell is dark and windows
are light: the keyboard matches the SHELL (dark), because it is a shell surface that
sits directly under the taskbar; a light board under a dark bar would split the bottom
edge in two. Measured on screenshots (VM, 2026-12-04), worst pixel against the key:

| mode | letter key | special key (Shift, page, Backspace) | Enter |
| --- | --- | --- | --- |
| light | #212121 on #FFFFFF, 16.1 | #1A1B1B on #C8CDD1, 10.8 | #FFFFFF on #0473E2, 4.6 |
| dark and mixed | #FFFFFF on #373737, 11.9 | #FFFFFF on #474747, 9.3 | #000000 on #59A8F6, 8.4 |

All pass AA (4.5 for text, 3 for icons). The pressed key (mix of the key and the
accent, 40 %) works out at about 9.0 (light) and 6.2 (dark), also above AA. The taskbar
chevron is the bar's own text colour on its surface (about 14 or more).

### Automatic: a touch screen without a keyboard (2026-12-04)

Owner's decisions, built as written.

- **Scope.** On any computer with a touch screen the keyboard is on whenever no
  physical keyboard is attached. A USB or Bluetooth keyboard counts as attached; a
  laptop's own keyboard is always there, so a laptop never changes. Tablet mode
  (switch or tablet chassis, above) counts as "automatic on" too. A touch screen is a
  direct input (`INPUT_PROP_DIRECT`) that reports fingers (multi-touch, or a single
  touch that is not a pen); a pen digitiser alone is not one
  (`tablet.touch_screens()`). It is looked for once, when the shell starts.
- **One watch, not two.** `tablet.KeyboardWatcher` (inotify on `/dev/input`, looked at
  again 600 ms after the last change, `has_keyboard()` from `/proc/bus/input/devices`)
  now serves every listener: tablet mode on a chassis without the switch, and the
  keyboard. It runs only while there is a touch screen and Automatic is on, stops with
  its last listener, and nothing at all runs on a computer without a touch screen, a
  tablet chassis or an accelerometer. The keyboard's condition is `osk.set_condition(
  "detached", ...)` and is separate from rotation: rotation still follows tablet mode
  only.
- **The switch.** `[kite-shell] osk_auto = true|false` (missing: true), written by
  Settings > Keyboard > On-screen keyboard > "Show the on-screen keyboard
  automatically" (`kite-shell-config set kite-shell osk_auto ...`; the shell follows
  at once, no restart). Automatic off: the tile is exactly what it was (the saved
  `osk`), and tablet mode no longer forces the keyboard.
- **The tile while Automatic is in force** (a touch screen exists and the switch is on).
  The keyboard is on when something automatic says so (tablet mode, or no keyboard on a
  touch screen) or the saved tile is on (so a touch laptop that had the tile on keeps
  it). Tapping the tile forces it on or off **for the session** and writes nothing; the
  next keyboard attach or detach, a change of tablet mode, or a change of the switch
  hands control back to Automatic. The tile always shows what is in force now.
  Without a touch screen the tile is the saved `osk`, as before.
- **A restart allowance.** `kite-osk`'s crash limiter (three starts a minute) is reset
  by these changes, so plugging a keyboard in and out is never mistaken for a crash loop.

### Hiding while you type on a physical keyboard (2026-12-04)

While a text field is active, a key press on a physical keyboard hides the board until
the next text field is entered (the Android behaviour). A modifier key alone (Shift,
Ctrl, Alt, Super, locks) does not count.

- **Mechanism: `zwp_input_method_context_v1.grab_keyboard`.** Checked in Wayfire 0.9.0's
  source, `plugins/protocols/input-method-v1.cpp` (the tag's file): `grab_keyboard()`
  (lines 128 to 135) creates the `wl_keyboard` resource and connects two signals;
  `on_keyboard_key` (lines 163 to 177), on `pre_client_input_event_signal`, sends the key
  to the grab and sets `ev->carried_out = true`, so **the application gets nothing from the
  keyboards while the grab is on: every key must be passed back** with `context.key`
  (`handle_im_key`, lines 107 to 112, `wlr_seat_keyboard_notify_key`); `on_keyboard_modifiers`
  (lines 179 to 190) sends modifiers, `check_send_keymap` (192 to 217) sends the keymap of
  the keyboard in use (a `wl_keyboard` v1 object: no `repeat_info`, so repeat stays the
  application's own, from the seat's `wl_keyboard`, exactly as now).
  `core/seat/keyboard.cpp` (lines 36 to 80) sets the seat's keyboard (and so the keymap
  the application uses) before the signal for every keyboard, so passing keys back keeps
  the right keymap. Compositor shortcuts are handled before the signal and never reach
  the grab.
- **kite-osk's own virtual keyboard comes back through the grab** (it is one more keyboard
  to Wayfire, same code path). Backspace, Enter and the arrows from the board are
  therefore passed back like any key, and told apart from typing by (key, time): the
  board chooses the time of each press it sends and remembers the last 32. Typing on the
  board never hides it (checked in the VM: Backspace on the board leaves it up). Letters
  from the board are `commit_string`, which is not a key at all.
- **Always passed back first, unchanged** (time, key, state; modifiers with their four
  masks), then looked at (`oskmodel.Grab`). The modifiers event is sent by the
  compositor directly as well; passing it back keeps it in order with the keys that were
  delayed by the extra hop, so Shift+letter cannot lose its Shift. An error in the
  hiding is caught and printed; the key has already gone on.
- **When it is on.** The grab is taken for each new text-field context and ends with it
  (Wayfire destroys it on deactivate; a killed kite-osk releases held keys,
  `deactivate(im_killed)`). After a physical key hid the board the grab stays, passing
  keys back, until the field is left. `KITE_OSK_NOGRAB=1` in kite-osk's environment turns
  the grab off (a diagnosis switch: no hiding, nothing else changes).
- **Risk to know about.** With the grab on, every key of a focused text field goes through
  kite-osk (one extra hop through a Python process, a fraction of a millisecond when the
  process is idle). If kite-osk is stuck, typing stalls until it recovers; if it dies,
  Wayfire destroys the grab and keys flow normally again. The VM check typed
  "hello World" over the virtual keyboard (`wtype`) with Shift and key timing intact;
  only a real keyboard, a real touch screen and a Chromebook can show the feel.

## Battery

Automatic adds, only on a computer with a touch screen and with the switch on, one inotify
watch on `/dev/input` (the same one tablet mode already used on a tablet chassis): the shell
wakes when an input device comes or goes, with one 600 ms one-shot per change, and never
otherwise. On a computer without a touch screen nothing is added. The keyboard grab costs
no wake-ups while no key is pressed; each key press in a focused text field, with the
board's process running, is two extra messages through kite-osk (the process is the same
59 MB as before and only exists while the keyboard is wanted).

Event-driven only. Tile off: no keyboard process, no timer, no animation; the
only thing that stays is the idle plug-in (a little extra protocol traffic when
a GTK program's text field gains focus: a few messages, nothing continuous).
Tile on: one extra Python+GTK process, **about 59 MB resident**, sleeping in
`poll` until the compositor reports a focus change. Measured in the test VM
over 40 s with the keyboard on screen and idle: 0 CPU ticks and 0 voluntary
context switches, which is the same as hidden. The only timers are a 120 ms
one-shot after a field loses the focus (so a move from one field to another does
not blink) and, while a finger holds Backspace, the repeat timer. Showing and
hiding slide for 180 ms on the frame clock (a single jump with Reduce motion);
the tick callback is removed when it ends. Not measured: the slide's cost on the
Chromebook's panel and what the extra 59 MB does to a 4 GB machine under
memory pressure (only the device can tell). The resident cost could be cut to
nothing by starting `kite-osk` on first activate, if you want that.

## Tested

Automatic and the grab (2026-12-04): unit tests for the wanted() rule with Automatic on
and off, the tile override and its hand-back, touch-screen and keyboard detection from
`/proc/bus/input/devices` text (touch laptop, pen only, touchpad, single-touch panel),
the shared watcher's listeners, and the grab's forwarding, hiding and echo logic
(`test_osk_model.py`, `test_osk_shell.py`, `test_tablet.py`). In the test VM, with a fake
`/proc/bus/input/devices` (`KITE_PROC`) and a fake `/dev/input` directory (`KITE_DEV_INPUT`)
to stand in for a touch screen: no keyboard starts kite-osk with the saved tile off; attach
stops it, detach starts it, again and again (no crash-limiter lock-out); the tile forces
it off with the keyboard detached and on with one attached, and a new attach or detach
hands control back; Automatic off makes the tile write the saved `osk` again; the Settings
switch writes `osk_auto` and the shell follows. On the real shell, typing "hello World"
through `wtype` into the Text Editor with the board up passed every key and the Shift
through and hid the board; tapping the board's letter and Backspace did not hide it.
**Only a real device can show:** a real touch screen being found, a real USB or Bluetooth
keyboard coming and going, the feel of typing through the grab on a Chromebook, a Qt or
GTK 4 field.

Earlier unit tests: `tests/shell/test_osk_model.py`, `test_osk_wl.py`,
`test_osk_shell.py` (36 tests). Live, in the VMware test VM (2026-12-04): the
tile switches `kite-osk` on and off; the keyboard shows on focus and hides on
leave in a GTK 3 window, the Text Editor, the Start menu's search box and
Brave's address bar; letters, Shift, the 123 page, Backspace (virtual keyboard)
and the Hide button work; a maximised window ends above the keyboard; dark mode
restyles it live; the screen turned to portrait (998 x 1668, 90 degrees):
letters, 123 and #+= pages, a maximised window above the keyboard. **Not tried:** a touch screen (the VM has none; the touch
handler is written but unseen), the Chromebook and the Yoga, a Qt program,
GTK 4 apps, Brave page text fields, the lock screen.
