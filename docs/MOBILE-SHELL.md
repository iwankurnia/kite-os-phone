# The phone's shell

Home, the bars, Start, both shades, Task view's frame, volume, power menu, share sheet, the shell's questions, the lock
screen, the sign-in after a restart and the first start. Rules for looks and behaviour: [PHONE-UX.md](PHONE-UX.md). Who
moves what: [MOTION-CONTRACT.md](MOTION-CONTRACT.md). **Everything here ran in CI only, never on the phone.**

## Programs
| Program | Runs | Code (`kiteos/src/packages/kite-mobile/usr/lib/kite/mobile`) |
|---|---|---|
| `kite-mobile-shell` | as `org.kiteos.Shell`, in kite-shell's place: `kite-shell` starts it where `kitemobile.active()`, so `kite-shell-guard` looks after it | `phoneshell/` |
| `kite-lock` | unchanged: PAM, the watcher, "covered" before sleep. On a phone it takes its screen from `phonelock`; after two faults in a row from the laptops (`KITE_LOCK_PLAIN`): plain, a little too wide, but it locks and opens. The sign-in does so after one | `phonelock/` |
| `kite-greeter` | unchanged: greetd. The same screen, after a restart | `phonelock/` |
| `kite-setup` | the first start; root's part stays in `kite-setup-apply` | `phonesetup/` |

kite-shell's **services are used as modules, not its views**: `notify` (server, list on disk, Do not disturb), `quick.Status`
and `Bluetooth`, `mpris`, `media`, `flight`, `hotspot`, `power`, `battery`, `polkitagent`, `secrets`, `hang`, `tablet` (rotation),
`autobright`, `thememode`, `mica`. `indexer` and `backup` run as on a laptop (Battery saver pauses or postpones them; a backup into a folder on the network
does not start by itself over a connection that costs money). Their dialogs all go through `sysdialog.Dialog`, which the shell replaces with
`cards.PhoneDialog`: a card at the thumb.

## Files of `phoneshell`
| Without GTK, tested in `tests/mobile/test_shell_rules.py` | |
|---|---|
| `arrange.py` | Home's pages, folders, dock; the grid's numbers |
| `notes.py` | what comes up, groups, what the lock may show |
| `tiles.py`, `words.py`, `pinpad.py` (rules), `radios.read_modem`, `glance.py` | |

| Surfaces | Role | |
|---|---|---|
| `home.py`, `cells.py` | home | two surfaces: the wallpaper (`kite-paper`, background) and what stands on it, clear behind |
| `drawer.py` | start | |
| `noteshade.py`, `quickshade.py` | shade_left, shade_right | |
| `taskview.py` | task_view | count, memory, Close all; the compositor draws the cards. `TooWide`: Fit / Actual size |
| `cards.py`, `share.py`, `ask.py`, `emergency.py` | card | come and go: mapped only while they show |
| `statusbar.py` | none (found by name) | `kite-statusbar`, `kite-gesturebar` |

`surface.py` is one surface (role, parked or mapped, the kit's pages and sheets inside); `mover.py` speaks to the plug-in over
Wayfire's socket; `device.py` is the state of the phone for bars and tiles; `look.py` glass and inks; `app.py` ties it together.
Without the plug-in everything still opens and closes, without movement.

## The numbers of Home, Start and Quick settings
    Home, Start, folders   360 = 16 + 4 x 64 + 3 x 24 + 16     icons 48; a cell is 88 wide, its name centred under it
    dock                   328 = 16 + 5 x 40 + 4 x 24 + 16     72 high, 16 all round, radius 24; labels, 16, dots, 16, dock, 12, gesture bar
    Quick settings         328 = 16 + 3 x 88 + 2 x 16 + 16     and 16 + 140 + 16 + 140 + 16 for the two with halves
    power menu             328 = 158 + 12 + 158
    PIN pad                264 = 3 x 72 + 2 x 24, centred
A wider screen gets wider gaps, never other margins.

## Who can talk to it
**Actions** of `org.kiteos.Shell` (`kite-shell-action NAME`): `home`, `start`, `start-search`, `notifications` (also `calendar`),
`quick-settings`, `task-view`, `back`, `close-popups`, `volume-up`, `volume-down`, `volume-mute`, `mic-mute`, `brightness-up`,
`brightness-down`, `power-menu`, `screenshot`, `torch`, `flight-mode`, `theme-mode`, `restart`, `share` (paths; or `kite-share FILE...`), `share-text` (words or a title and a link; or `kite-share --text WORDS`).

**Files other programs write or read**
| | |
|---|---|
| `~/.cache/kite/glance/weather.json`, `event.json` | `{"text", "icon", "app", "until"}`: a line on Home and on the lock screen; or `"lines"`, one for each hour ahead (`glance.py`). Weather and Calendar write them ([WEATHER.md](WEATHER.md), [CALENDAR.md](CALENDAR.md)) |
| `~/.config/kite/sound-levels.json` | `{"call", "ring", "alarm"}` in percent, for who makes the sound |
| `shell.ini [kite-shell]` | `ring_mode` ring, vibrate, silent; `phone_tiles`; `lock_notifications` show, hide (default), none; `lock_private` apps that never show words; `rotation_unlocked`; `battery_percentage` false: no number beside the battery (the laptop's key; a phone shows it until then) |
| `~/.config/kite/pin` | digits of the PIN, 0 for a password (0600); for the sign-in after a restart `/var/lib/kite/pins` |
| `~/.config/kite/home.json` | Home's arrangement |
| `~/.config/kite/idle.conf` | written once with a phone's times: darker after 45 s, dark after 60 s, locked right after; Settings > Battery changes them |
| `kitecontacts.search(words, count)` | people in Start's search, if that module is there |

**`org.kiteos.PhoneShell1`** (session bus, `/org/kiteos/PhoneShell1`) is all the lock screen gets to know: `Notes()`, `Glance()`,
`Unlocked(note)`, signal `NotesChanged`. The shell leaves hidden words out before it answers.

**Calls and alarms** are kitecalls' (MOBILE-CALLS.md): the lock screen lays its `CallOverlay` over itself, volume keys ask it first,
and Emergency call opens its page. **The overlay must not take part in the window's `show_all()`**: shown without a call it is an empty ground over the
keys, and the phone could not be unlocked (found on 25 December 2026, `locks.py` looks for it). Where it is not installed, and on the sign-in screen, the shell's own plain pad is used.
A call before the first sign-in: `phonelock/ringing.py` shows its number with Answer and Decline and asks ModemManager, because the owner's service cannot be reached from there.
An **alarm** before the first sign-in is on the same screen, with Snooze and the slide to stop: `kiteclock/door.py`. While something rings, and only then, who rings it keeps a
socket in `/run/kite-alarm/UID/` that says `alarm 06:30 snooze stop` (no name) and takes one of those two words. The folder is made before the person's
services start (`user@.service.d/kite-alarm-door.conf`, 2750, the person and `_greetd`), and both ends look at who the other is (SO_PEERCRED).
The same way with an encrypted home: the ringer is the same one.

**From `org.kiteos.Life1`**: `Running` (the shade's list with Stop), `ListApps` (chips on the cards), `AskBackground` (a question once for
each app), `Ended` (Closed to save memory). Without it the shell shows less and works.

**Volume keys take the photo** in an app whose launcher has `X-KiteOS-Shutter=<its name on the bus>` and which has an action `shutter` (Camera). A key that is
held down counts once.

**After a sign-in** its picture ("Welcome") lies over the screen until Home has drawn (`kiteshell.cover`, `Shell.lift_cover`); the shell's other parts start after that. On a phone it may stay for a minute (`KITE_COVER_LIMIT` in `kite-session`, `--limit` for kite-splash before it);
on a laptop for 12 s. When the shell keeps stopping, `kite-safety` takes it away for its card.

## The compositor's settings
`kite-shell-config build` writes `~/.config/kite/wayfire.ini` at every sign-in and change. On a phone it takes the laptop's settings, replaces the
list of plug-ins by the one of `kite-mobile/usr/share/kite/mobile/wayfire.ini` (the same as the compositor's `phone.ini`, a test compares them)
and sets reduced motion, text size and the Back bubble's colours for `kite-mobile-motion`. Of the laptop's plug-ins only those stay that move no
windows (`WITH_PHONE`), `autostart` among them: it starts the session, and so this shell.

## Task view's order
The app in front has the first place, **top right**; the one before it is at its left, and older ones follow below in the same order, from right to left, as they
lie along the bottom edge. With an odd number of apps the last place, at the left of the last row, stays empty: that is meant so. It belongs to the next older
app, and filling the row from the left would change the side of an app each time one is opened or closed (`tasks_layout`, `kite-motion-layout.hpp`).

## Keyboard
`phoneshell/keys.py` starts `kite-mobile-keyboard` ([MOBILE-KIT.md](MOBILE-KIT.md)) and starts it again when it ends, three times a minute at most. The
gesture bar gets a keyboard button over a program that does not say when a text field has the focus, or when "Open it by itself" is off.
- On the shell's own surfaces (Start's search, a password question) it opens by a tap as in an app: the plug-in `kite-keyboard` tells of taps there
  too (`"layer": true`), but not of a finger that the compositor kept for a gesture.
- The lock screen, the sign-in and the first start have it inside their own window (`EntryKeyboard`): nothing of the session may lie over the lock.

## Questions
A card as large as the screen (a password question, "not responding", the power menu, the share sheet) is asked before anything else goes on: no
shade comes over it, the keyboard stands on top of it, Back closes the keyboard first and then the card, and a swipe up or Home
puts the card away as unanswered. Volume, a notification and a screenshot are smaller cards and stop nothing.
A system question has a phone's words (`PhoneDialog.said`): "this phone", and "PIN" where the password is one. A program without a name of its own is "the program “id”".

## Names
A name under an icon has 84. In Start a longer one takes a second line and its row is that much higher; on Home it ends in "…". A launcher may
have a shorter name for both, the one its window has: `X-KiteOS-Short-Name=Recorder`. Search finds the long one too.

## The lock screen and the sign-in
- The foot has Torch at the left and Camera at the right; on a phone without a torch Phone is at the left, so that the row does not lean.
- **The sign-in goes dark by itself** (`phonelock/dark.py`) after a minute without a touch: nobody's idle times count before the first sign-in, and after a restart in the
  night it would be bright until the morning. Black over everything, which is off on such a display; a touch, a key, the power button, a call or an alarm bring it back, and that touch presses nothing.
  The button on a lit page darkens it. Lit by something else than a touch it stays for 15 s; the recovery key's page, read from paper, for five minutes. While it is dark the phone may sleep,
  which is kite-powerd's to decide (BACKGROUND.md, "Before the first sign-in"); what wakes it for a moment lights nothing.

## Notifications
- A notification stays alive for its sender until it is read or put away (the laptop ends it when its card goes), so that Reply and
  buttons still work an hour later. `inline-reply` answers with the signal `NotificationReplied`, as KDE does it.
- One card over the app, the newest: 5 s, 8 s with buttons. Not for the app in front, not in Do not disturb or over full screen,
  unless it is urgent.
- As decided for the laptop (16 December 2026) nothing leaves the list but by the person's hand; what its sender takes back is
  marked as read.

**The battery** (`lowbattery.py`, in place of the laptop's two warnings): at 20 % "20 % left" with a button for Battery saver, at 10 % it is switched on and the card has "Undo", at
5 % a card that stays. Each once on the way down; plugged in, the card leaves the list too, and what was undone may come again.

## PIN
- Six digits or more, or a password. Too easy ones (`123456`, `121212`) are refused at the first start.
- **Guessing is slowed down in the login stack itself**: `kite-pin-guard` around the password check of everything (PAM profiles
  `kite-phone-guard`, `-count`, `-right`). Five wrong ones are free, then 30 s, 1, 5, 15, 30 min, 1 h for each. The count survives a
  restart (`/var/lib/kite/tries`); root's programs keep their own, which the person's programs cannot reset. The screen only reads it.
- Debian's PAM refuses six digits as "too simple"; `kite-phone-pin` allows them. `kite-phone-pam on` puts all four profiles in place, only
  where the device package or `/etc/machine-info` says `handset`: when the package is set up, when that file comes, and before the first start
  makes the account. A laptop with this package keeps its rules.
- Emergency call is there on the lock screen, the PIN pad, the power menu and the first start, and calls nothing but emergency
  numbers (the SIM's, the network's, the known ones), straight through ModemManager.

## Costs
- Idle: one wake a minute for the clock, more only when something changes. Bluetooth, battery, network and players arrive as signals;
  volume is followed only while Quick settings or the volume card shows.
- Drawing: glass is the frosted wallpaper (a few kB, made once) under a tint; Home's pages are drawn once, lie as pictures under Home's window while they move, and the compositor moves them (`strips.Slides`);
  Start's search keeps the rows that are found again, and its page's height while somebody types;
  the frosted ground is scaled up only where something is redrawn.
- Measured numbers are in the log of the workflow **Shell and motion** (memory with everything ready, after 200 notifications, wake-ups).

## Tests
```bash
tests/mobile/shell/demo.py home|start|notes|quick|lock-pin|setup-sim.puk|...   # the real shell with made-up data
tests/mobile/screens/shell-*.screen          # a picture of each, light, dark, 160 %; small and on its side
tests/mobile/test_shell_rules.py             # arrangement, notification rules, counts, icons, PIN guard
tests/mobile/together/together.py            # with the plug-in: a finger opens and closes everything; memory; wake-ups; all services
tests/mobile/together/locks.py               # the real kite-lock with PAM, the real sign-in, the first start to its end
tests/mobile/together/film_lock.py           # every frame of the real lock screen coming and going (tools/local run OUT --film)
tests/mobile/lock/try.py                     # calls and alarms over the lock and on the sign-in screen, and its dark
tests/mobile/pin/real.sh                     # a real account and real PAM
```
Workflows: **Shell screens** (artifacts `shell-home`, `shell-lock`, `shell-setup`), **Shell and motion** (`together`).

## Proven, and not
In CI, in a compositor without a screen: everything under Tests. Memory with everything ready 111 MB (Pss), idle 3 to 6 wake-ups in 20 s, Home after about
0.1 s and all parts after 0.7 s on the CI's fast machine. **Nothing has run on the phone.** Only there: whether Home stands within a second, whether
its pages and the shades move at 60 pictures a second, the power key, the torch, haptics, the modem's words, a real greetd start.

## Not there
- Double tap to wake. Samsung's driver has a low power mode with gestures (`TO_LOWPOWER_MODE` in `sec_ts.c`), but the port's `s6sy761.c` found that the
  controller raises no interrupt when it sleeps, and in suspend its supplies are off. It would need the chip awake, its power on and a
  wake-up line for each touch in a pocket; what that costs can only be measured on the phone. The power key wakes it meanwhile.
- The desktop layout on an external screen: nothing here stands in its way (surfaces are made for the first screen, sizes come from it).
