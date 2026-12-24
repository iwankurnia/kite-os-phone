# Calls, texts, contacts and the clock

Phone, Messages, Contacts, Clock and the screens of a call, for KiteOS on a phone. **Nothing here has met the phone.** It is
tested against a modem, sensors, a sound card and a desktop made of software (below); how far that goes is said there.

```
ModemManager --D-Bus--> kite-callsd (org.kiteos.Phone1, org.kiteos.Contacts1) <---- Phone, Messages, Contacts
iio-sensor-proxy ------>   |   |   \--> notifications, feedbackd, kite-powerd           |
kite-modemd <--route, volume, mute--/   \--starts--> kite-call-screen                    |
                     phone.db, contacts.db <---- read directly ------------------------- /
systemd timer --> kite-clock --ring ----> org.kiteos.Phone1.AlarmBegin --> whoever shows calls
```

| Part | Where (`packages/kite-mobile/usr/lib/kite/mobile`) |
|---|---|
| The resident service, 1 process, no GTK, no window | `kite-callsd`, `kitecalls/service.py`; user unit `kite-calls.service` |
| ModemManager; sound; sensors; screen; notifications | `kitecalls/mm.py`, `sound.py` + `voicestreams.py`, `sensors.py`, `screen.py`, `notes.py` |
| Calls and texts; people; numbers; emergency numbers; codes and links | `store.py`, `contacts.py` + `vcard.py`, `numbers.py`, `emergency.py`, `texts.py` |
| Screens | `callscreens.py`, `phoneapp.py`, `pad.py`, `simui.py`, `emergencyui.py`, `messages.py`, `contactsui.py`; Clock: `kiteclock/` |

## For the shell and the lock screen
### Whoever shows calls
The service owns the truth and rings whether or not anything is drawn. Somebody draws: the lock program while the phone is
locked (nobody else can), else `kite-call-screen`, a window that the service starts. Both use the same widget:

```python
sys.path.insert(0, "/usr/lib/kite/mobile")
from kitecalls.callscreens import CallOverlay

over = CallOverlay(shown=self.call_shown, locked=True)      # a Gtk.Overlay, the size of the screen; keep it for good
def call_shown(self, yes): ...                              # put it over everything (yes) or away (no): back to the lock, never past it
```
- It shows incoming, waiting, running, held, second and ended calls, the keypad for tones, the ways for the sound, answers by text,
  "Remind me", and alarms and timers that ring. It lies over the lock's own picture and paints its own ground.
- It tells the service "I show calls" (`Host`) as long as it exists. Then the service starts no window. It need not
  exist before the first lock; create it with the lock and destroy it with the unlock: a call that goes on then gets its window.
- With `locked=True` nothing leads past the lock: no contacts, no notes, no second call, only the ready-made answers.
- Its window must take touches and, for the keypad and a slide, keys. **Ending a call hides it; the lock is as it was.**
- Emergency call from the lock: your own pad with `Dial(number, {"confirmed": true})`, or `kitecalls.emergencyui.EmergencyView(done)`, a
  widget with the country's numbers, a pad that takes only emergency numbers, and the question. The call itself is shown by `CallOverlay`.

### Keys
Before you act on them, ask: `Key("power")`, `Key("volume-up")`, `Key("volume-down")`, `Key("volume-mute")` -> `true` when it was used up (it
silenced the ringing, snoozed an alarm, changed the call's volume, gave light back at the ear). The power key gives light during a call even
if nobody asks: the service listens to `kite-power-key/watch` meanwhile.

### org.kiteos.Phone1, session bus, /org/kiteos/Phone1
| Method | |
|---|---|
| `Dial(s number, a{sv} options) -> u` | options `confirmed` (b): an emergency number was confirmed by a person. Errors below |
| `Answer(u, s how)` | how: "", or with another call going on "hold" or "end" |
| `Decline(u, s text)`, `HangUp(u)`, `Hold()`, `Tone(s)` | text "" for none. Hold: hold, take back, change between two |
| `Mute(b)`, `Route(s)`, `Volume(u)`, `Silence()`, `Remind(s number, u minutes)` | routes: `earpiece`, `speaker`, `headset`, `bluetooth` |
| `Key(s) -> b`, `Host(s kind)`, `Unhost()`, `ShowCalls()`, `Touched()` | |
| `SendText(s number, s text) -> x`, `Retry(x)`, `ReadThread(x)`, `Block(s, b)`, `SeeCalls()` | |
| `Code(s) -> (s answer, b more)`, `CancelCode()`, `Unlock(s pin)`, `Unblock(s puk, s pin)` | codes such as `*123#`; the SIM card |
| `Set(s, v)`, `Try(s ringtone)` | settings, see `kitecalls/conf.py` |
| `AlarmBegin(a{sv}) -> u`, `AlarmEnd(u)`, `AlarmAnswer(u, s)` | for Clock |

| Property | |
|---|---|
| `Calls` aa{sv} | `id`, `number`, `shown` (for reading), `name`, `uid`, `label`, `photo`, `known`, `incoming`, `state` (dialling, ringing out, ringing, waiting, active, held, ended), `ringing`, `ignored`, `answered` (ms), `words` (how it ended), `emergency` |
| `Audio` a{sv} | `route`, `routes`, `bluetooth` (its name), `muted`, `volume` |
| `Line` a{sv} | `calls`, `texts`, `emergency` (b: can such a call be tried), `why` ("", no-sim, pin, puk, flight, no-network, ...), `words` (for a person, with what to do), `operator`, `technology`, `signal`, `roaming`, `pin_left`, `puk_left`, `region`, `can_hold` |
| `Unseen` a{sv} | `missed`, `texts`: for badges |
| `Alarm` a{sv}, `Sounding` b, `Near` b, `RingMode` s (read and write), `Settings` a{sv} | |

Signals: `PropertiesChanged`, `Show`, `Said(s)`, `LogChanged()`, `TextsChanged(x thread)`, `AlarmAnswered(u, s)`.
Errors are `org.kiteos.Phone1.Error.*` with words to show as they are: `Line` (see `Line.why`), `Confirm` (an emergency number: ask
first), `Emergency` (this phone cannot call for help now), `Code` (a network code: use `Code()`), `Number`, `Room`.

From Python: `kitecalls.client.get()` has all of it as attributes, `do(method, signature, ...)` and `follow(callback)`.

### People
- Start's search: `import kitecontacts; kitecontacts.search("rin", 5)` -> `[{"name", "number", "mail", "uri"}]`, no GTK, from any thread;
  open one with `kite-contacts URI`.
- `org.kiteos.Contacts1` (/org/kiteos/Contacts1): `Search(s, u) -> aa{sv}`, `Who(s number) -> a{sv}`, `Photo(s uid) -> ay`, signal `Changed`.

### Shared settings
`ring_mode` in `shell.ini`, `sound-levels.json` {"call", "ring", "alarm"}: whoever changes them writes the file, the service follows. Do not disturb is
the shell's (`notifications.json`): then only favourites ring, and who calls a second time within three minutes; alarms always.

### Notifications the service sends
Categories `call.unanswered` (Call back, Message), `call.incoming` (Answer, Decline; only when nobody draws the call), `call.ongoing` (quiet,
resident), `im.received` (reply field if the server says `inline-reply`, answered by the signal `NotificationReplied`; "Copy 482913"; Mark
as read), `im.error` (Try again), `x-kite.reminder`. The hint `x-kite-private` says that the words are not for a locked screen.
