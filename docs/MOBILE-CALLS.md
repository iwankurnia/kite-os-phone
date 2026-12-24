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
| `Line` a{sv} | `calls`, `texts`, `emergency` (b: can such a call be tried), `why` ("", no-sim, pin, puk, flight, no-network, ...), `words` (for a person, with what to do), `operator`, `technology`, `signal`, `roaming`, `pin_left`, `puk_left`, `region`, `can_hold`, `urgent` (emergency numbers from the SIM card) |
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

## How it behaves
### Nothing is lost
| What happens | Then |
|---|---|
| A text comes | It is written and synced to the flash, **then** the modem is told to forget it, then it is announced |
| It comes while the service is down, or the phone sleeps | The modem keeps it; it is fetched at the next start. The modem wakes the phone (`POWER.md`) |
| The modem will not forget it, the service dies in between | It is recognised and kept once |
| A long text lacks a part | After 10 minutes a line says so; when the part comes it takes that line's place |
| The storage is full | Texts stay with the modem and one notification says why; calls ring and are written later |
| `phone.db` is damaged | It is put aside (`phone.db.broken-…`), a new one begun. `contacts.db` damaged: callers have no names |
| A call rings | It is in the log from the first ring. Ringtone, vibration and light are the service's, not the screen's |
| The service dies in a call | systemd starts it after 0.2 s. It takes the call up again; the sound card's old profile and the volume stand in files, so they come back afterwards |
| The screen for the call dies or does not come | It is started again, up to four times; after 3 s a notification has Answer and Decline |
| ModemManager or the modem goes | The call is closed in the log, texts wait; both start over by themselves |
| A text is to be sent without a network | It waits and goes when there is one. Refused: tried again after 5, 20, 60 s, then "Not sent" with Try again |
| The service dies while a text is on its way | "Perhaps not sent": it is not sent twice behind anybody's back |
| An alarm is due while the phone sleeps | The timer has `WakeSystem=true`, and kite-powerd sets the clock chip for the same timer: either is enough |
| systemd may not set the clock chip | The timer is made without it, so that it exists |
| Nobody answers an alarm | After 5 minutes it snoozes by itself, three times, then "Missed alarm" |
| The phone restarts | Alarms are enabled units; snoozes and running timers are set again (`kite-clock-restore.service`). What is up to 10 minutes late still rings |
| Nobody has signed in yet after a restart | The owner's services run all the same (`kite-mobile-linger.service`): alarms and calls ring, but **cannot be answered on the sign-in screen**; an alarm goes quiet after its time |
| The phone is switched off or its battery empty | It cannot ring. "Missed alarm" at the next start |

### Calls
- **Sound:** from the first dialling tone or the answer: profile "Voice Call", the two streams (`voicestreams.py`, a process that needs no wake-up while it
  runs), route, volume and mute to the modem over `/run/kite-modem/events`. Bluetooth, then headset, then earpiece; what is plugged in during
  the call is used at once. Music is paused and goes on.
- **At the ear:** near, in a call, on the earpiece: screen off by `kite-power-key` (which also deafens the touch panel), and a guard
  over the call's screen until 0.3 s after "far". The sensor may lie (`SENSORS.md`): the power key gives light and touches back until the
  next "far"; the end of the call always does; without a call "near" does nothing.
- **Second call:** hold needs `AT+CHLD`, which `kite-modemd` does not have yet. The first time it fails the service says so and offers "End, answer".
  Declining a waiting call could end the running one on this modem, so it is only silenced.
- **Emergency:** 112 always, the SIM card's own, and a list by country (`emergency.py`). Two touches at different places, the second one dead for 0.7 s and
  while something covers the sensor. Tried whatever the network says; in aeroplane mode the radio is switched on for it. When the phone
  cannot (no SIM card and so no voice in ModemManager, card locked, modem down) every screen says so before one tries.
- **Do not disturb:** favourites, and who calls twice within three minutes. Blocked callers are refused; their texts are kept, read and unannounced.
- **Codes** (`*123#`) are sent as such, with an answer field if the network asks back.

### Not there, and said so on the screen
MMS and group texts; contacts from the SIM card (neither ModemManager nor `kite-modemd` gives them out: move them as a `.vcf` file); knowing whether
there is voicemail (it is a number to call); video calls; VoLTE, so **no call without 2G** (`MODEM.md`); PUK and hold work here and in the stand-in, but
`kite-modemd` does not pass them on yet; two SIM cards; CardDAV (the store is ready for it: whole vCards with their UIDs).

### Privacy
`~/.local/share/kite/phone` is 0700, its files 0600, deleted texts are overwritten (`secure_delete`, and the search index tidied) an hour after they can no longer
be put back. No number, name, text, code or PIN goes to a log; the tests fail if one does. Links open only after a question that names the
place; pictures in vCards are never fetched. The storage of the phone itself is not encrypted yet (`IMAGE.md`).
The name is also the desktop's KiteOS Phone (kite-phone, which shows a phone on a computer): the two packages exclude each other, and
`kite-update --add kite-phone` says so on a phone.

Any program in the session can use `org.kiteos.Phone1`, as any program on a laptop can use the notifications: Flatpaks cannot unless told so.

### Paused apps, sleep and short memory
([BACKGROUND.md](BACKGROUND.md).) The service, the call's screen and Clock's ring are units in `session.slice`: never paused, among the last to end for memory. They ask
no app for anything. `Power1.StayAwake`, and logind's inhibitor beside it, while it rings, in a call, while a text is on its way and while an alarm rings. Clock's alarms stay timers of
the user's systemd, which is the way `kitelife` reads them and sets the clock chip: a `WakeFor` would be gone with a program that crashed. "Remind me" uses `WakeFor`, asked
again when `kitelife` starts anew. Phone, Messages and Contacts are ordinary apps and are paused.

### Among the other apps
The call's window is an app to the compositor ([MOTION.md](MOTION.md)). One that comes while a finger is at work would stay behind; it asks
(`kite-mobile/open`) until it was in front once. When the call ends, the app it came over is in front again, not Home. Tested with a
stand-in for the compositor's answers, not yet with the plug-in itself.

### What it costs
The service waits on D-Bus and has no timer while nothing happens: `test_idle_costs_nothing` allows two wake-ups in five seconds. Memory on a PC in CI: 31 MB resident, of which
15 MB its own. The databases stay in milliseconds with 50,000 texts on a PC (`test_fifty_thousand_texts`); the phone is perhaps ten times slower. The list of
contacts builds only what is near the screen.

## Tests
| Where | What |
|---|---|
| `kiteos/src/tests/calls/test_parts.py` | numbers, texts, vCards, both stores, 50,000 texts |
| `test_service.py`, `test_clock.py` | the real service and the real ring between two private buses, with ModemManager, sensors, sound card, compositor and desktop played by `standin.py`: every row of the table above |
| `modem/test/service.py` | the same service over the **real ModemManager**, `kite-modemd` and the kernel driver in user-mode Linux: texts both ways, a call each way, a crash of the modem |
| `vm.py`, run by `tests/life/vm` | the installed units in a virtual machine with systemd, Wayfire and `kitelife`: a call, a text and a timer while everything in `app.slice` is frozen and 130 MB of memory are left |
| `tests/mobile/lock` | a call and an alarm over the compositor's real lock protocol: the dark screen lights up, a finger answers, a cheek does not hang up |
| `tests/mobile/screens/{phone,call,messages,contacts,clock,sim,alarm,timer}-*` | every screen in light, dark, 160 % text, with the keyboard, at 360 x 640, and the ones a call needs lying on its side |

No test dials: the stand-in refuses the world's emergency numbers with an error, and the tests use 000999 in their place (`KITE_EMERGENCY_TEST`).

## On the phone, in this order
After `MODEM.md` up to step 8, `AUDIO.md` up to step 5 and `SENSORS.md` step 4. **Do not dial emergency numbers to try them.** Help from a second phone.
`journalctl --user -u kite-calls -f` in a second connection; send it with each failure (there is no number in it).

1. **It runs.** `systemctl --user status kite-calls`; `busctl --user get-property org.kiteos.Phone1 /org/kiteos/Phone1 org.kiteos.Phone1 Line`: `calls` true, the operator's name.
   Memory (`systemctl --user show -p MemoryCurrent kite-calls`) and, after ten minutes at rest, `voluntary_ctxt_switches` in its `/proc/…/status`.
2. **SIM.** With a PIN set in another phone: Phone says it is locked, opens the PIN page; one wrong PIN, then the right one. Not the PUK: it is not passed on yet.
3. **Texts** in and out; one of 400 characters both ways; one with emoji; five in a row; one while the phone sleeps (it must buzz within seconds); answer one from its
   notification. Then `mmcli -m any --messaging-list-sms`: empty.
4. **A call in**, unlocked, locked, and locked and asleep for ten minutes. How long from the other phone's first tone to ours, and to the picture? Does it start softly and
   vibrate? Once more while a finger scrolls a page: is the call in front, and that page again after it? With the phone on its side? Silence it by volume key, by power key, by turning it over.
5. **Sound**, both ways, in this order: earpiece, speaker, wired headset plugged in during the call, Bluetooth headset. Volume keys. Mute: does the other side hear nothing?
   After the call: music, and `pactl list cards | grep 'Active Profile'` says HiFi.
6. **At the ear:** dark at once, light when taken away, cheek and ear press nothing. Then tape over the sensor: the power key gives light and touches; so does the end of the call.
7. **A call out**, answered, busy, not answered, and where there is no 2G (or `mmcli -m any --set-allowed-modes=4g`): are the words right? Tones in a voicemail menu.
8. **A second caller** during a call: what does ModemManager show (`mmcli -m any --voice-list-calls`)? Ignore, then End and answer. The first call must never end by itself.
9. **Break it:** `systemctl --user kill -s KILL kite-calls` in a call: the call and its sound go on. `sudo systemctl restart ModemManager` at rest: calls and texts work again.
10. **Alarms:** in 3 minutes with the phone asleep; on silent; during a call; `systemctl --user show kite-clock-alarm-*.timer -p WakeSystem`: `yes`. Restart the phone at two minutes before
    one and leave it at the sign-in. Change the time zone. Snooze by the volume key. A night with a real one, and a second alarm clock beside it until ten have rung.
11. **Emergency page:** open it from the lock, press a number, look at the question, press "Not now". Nothing more.
12. **Contacts** from the old phone as a `.vcf`; the caller's name for `+62…` and `0…`; how fast the list opens and scrolls with all of them.

## Open
- Everything above that only the phone can show, above all: whether hold, waiting calls and the PUK work once `kite-modemd` passes them on; how long the call's screen needs to start on
  the slow cores (the lock program has it ready; the unlocked phone starts a program, during which it already rings).
- `kite-power-key/screen-on` does not exist yet: the service falls back to `wlr-randr`, tested. The method would be a few lines beside `screen-off`.
- The feedback daemon's theme decides the vibration's pattern; whether this phone's motor can do more than buzz is not known.
