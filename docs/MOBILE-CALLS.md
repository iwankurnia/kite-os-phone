# Calls, texts, contacts and the clock

Phone, Messages, Contacts, Clock and the screens of a call, for KiteOS on a phone. **Nothing here has met the phone.** It is
tested against a modem, sensors, a sound card and a desktop made of software (below); how far that goes is said there.

```
ModemManager --D-Bus--> kite-callsd (org.kiteos.Calls1, org.kiteos.Contacts1) <---- Phone, Messages, Contacts
iio-sensor-proxy ------>   |   |   \--> notifications, feedbackd, kite-powerd           |
kite-modemd <--route, volume, mute--/   \--starts--> kite-call-screen                    |
                     phone.db, contacts.db <---- read directly ------------------------- /
systemd timer --> kite-clock --ring ----> org.kiteos.Calls1.AlarmBegin --> whoever shows calls
```

| Part | Where (`packages/kite-mobile/usr/lib/kite/mobile`) |
|---|---|
| The resident service, 1 process, no GTK, no window | `kite-callsd`, `kitecalls/service.py`; user unit `kite-calls.service` |
| ModemManager; sound; sensors; screen; notifications | `kitecalls/mm.py`, `sound.py` + `voicestreams.py`, `sensors.py`, `screen.py`, `notes.py` |
| Calls and texts; people; numbers; emergency numbers; codes and links | `store.py`, `contacts.py` + `vcard.py`, `numbers.py`, `emergency.py`, `texts.py` |
| Sounds of one's own; contacts on the SIM card | `tones.py`; `simcard.py` |
| Screens | `callscreens.py`, `phoneapp.py`, `pad.py`, `simui.py`, `emergencyui.py`, `messages.py`, `contactsui.py`, `tonesui.py`; Clock: `kiteclock/` |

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
Before you act on them, ask (`phoneshell.app.phones_key` does): `Key("power")`, `Key("volume-up")`, `Key("volume-down")`, `Key("volume-mute")` -> `true` when it was used up (it
silenced the ringing, snoozed an alarm, changed the call's volume, gave light back at the ear). The power key gives light during a call even
if nobody asks: the service listens to `kite-power-key/watch` meanwhile.

### org.kiteos.Calls1, session bus, /org/kiteos/Calls1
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
Errors are `org.kiteos.Calls1.Error.*` with words to show as they are: `Line` (see `Line.why`), `Confirm` (an emergency number: ask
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
| A long text lacks a part | After 10 minutes a line says so; when the part comes it takes that line's place. After three days, or with more than 20 such, the modem forgets the oldest: its places are few |
| What comes has no words | MMS: a line says that it waits at the operator. Anything else for a program: one line, without a sound |
| The storage is full | Texts stay with the modem and one notification says why; calls ring and are written later |
| `phone.db` is damaged, also while it is in use | It rings all the same. Then the file is put aside (`phone.db.broken-…`), a new one begun, and a notification says so. `contacts.db`: the same at the next start; until then callers have no names |
| Another program writes to it, or was paused doing so | It waits a second and rings; texts are taken 2 s later |
| A call rings | It is in the log from the first ring. Ringtone, vibration and light are the service's, not the screen's |
| The service dies in a call | systemd starts it after 0.2 s. It takes the call up again; the sound card's old profile and the volume stand in files, so they come back afterwards |
| The screen for the call dies or does not come | It is started again, up to four times; after 3 s a notification has Answer and Decline |
| ModemManager or the modem goes | The call is closed in the log, texts wait; both start over by themselves |
| A text is to be sent without a network | It waits and goes when there is one. Refused: tried again after 5, 20, 60 s, then "Not sent" with Try again |
| The service dies while a text is on its way | "Perhaps not sent": it is not sent twice behind anybody's back |
| Somebody sets the clock, or the network does, while a timer or a snooze runs | It goes on for as long as it would have: it knows its end by the time since the start (`clockdata.hold`), and kite-powerd has systemd's timers made anew (`kite-clock --clock-set`). The stopwatch does not jump either. One from before a restart has only the wall's time |
| Two people with accounts each have an alarm | The clock chip gets the first of all (`/run/kite-wakes`), and a lock at logind keeps the phone awake until the ring has begun |
| An alarm is due while the phone sleeps | The timer has `WakeSystem=true`, and kite-powerd sets the clock chip for the same timer: either is enough |
| systemd may not set the clock chip | The timer is made without it, so that it exists |
| The storage is full when an alarm is due | It rings; what changes is kept in memory (`$XDG_RUNTIME_DIR/kite/clock.json`) until there is room |
| `clock.json` cannot be read | An alarm that systemd still knows rings, without its name; none is taken away |
| systemd does not take a snooze | The ring waits itself, keeps the phone awake and rings again |
| Summer time begins and the alarm's hour does not exist | It rings an hour later by the clock (systemd would leave the day out) |
| An alarm and a call ring together, or one ends the other | They share the loudspeaker's settings (`ring-sound.json`, who rings): the last one puts them back |
| The shell, the service or the phone starts anew while notifications are in the list | Their buttons go on working: which is whose stands in `calls/notes.json` |
| The phone restarts in a night that Bedtime keeps quiet | Do not disturb ends in the morning all the same (`bedtime-quiet`); one that somebody switched on stays on |
| The SIM card is locked, after each start of the phone | A notification leads to the PIN |
| A headset is connected and lies in a bag | Calls and alarms ring on the phone's own loudspeaker too |
| Nobody answers an alarm | After 5 minutes it snoozes by itself, three times, then "Missed alarm" |
| The phone restarts | Alarms are enabled units; snoozes and running timers are set again (`kite-clock-restore.service`). What is up to 10 minutes late still rings |
| Nobody has signed in yet after a restart | The owner's services run all the same (`kite-mobile-linger.service`): alarms and calls ring, and a call can be answered or declined on the sign-in screen, through ModemManager, with the number and no name (`phonelock/ringing.py`). An alarm is snoozed or stopped there, through a small door that its ringer keeps open meanwhile (`kiteclock/door.py`) |
| The phone is switched off or its battery empty | It cannot ring. "Missed alarm" at the next start |

### Calls
- **Sound:** from the first dialling tone or the answer: profile "Voice Call", the two streams (`voicestreams.py`, a process that needs no wake-up while it
  runs), route, volume and mute to the modem over `/run/kite-modem/events`. Headset, then earpiece; what is plugged in during
  the call is used at once. A Bluetooth headset is offered, and used by itself from the call after the one in which it was chosen: nobody has heard a call on one
  yet ([AUDIO.md](AUDIO.md)), and a call without sound is worse than one at the ear. Music is paused and goes on.
- **At the ear:** near, in a call, on the earpiece: screen off by `kite-power-key` (which also deafens the touch panel), and a guard
  over the call's screen until 0.3 s after "far". The sensor may lie (`SENSORS.md`): the power key gives light and touches back until the
  next "far"; the end of the call always does; without a call "near" does nothing.
- **Second call:** hold, answer; change between two; take back; end one (`kite-modemd`, `AT+CHLD`). Never tried on the phone: the first time the network
  refuses, the service says so, offers "End, answer" and dials no second number. A waiting call that is put aside is only silenced: the first one must never
  end by mistake.
- **Emergency:** 112 always, the SIM card's own, and a list by country (`emergency.py`). Two touches at different places, the second one dead for 0.7 s and
  while something covers the sensor. Tried whatever the network says; in aeroplane mode the radio is switched on for it. Without
  a SIM card, or with a locked one, ModemManager has no calls: then the service asks the modem's daemon itself (`direct.py`, [MODEM.md](MODEM.md)), and every screen
  says before one tries that it may not work. Without the daemon they say that this phone cannot call.
- **Do not disturb:** favourites, and who calls twice within three minutes. Blocked callers are refused; their texts are kept, read and unannounced.
- **Codes** (`*123#`) are sent as such, with an answer field if the network asks back.

### Sounds of one's own
Phone's and Settings' "Ringtone" and "Text sound", an alarm's "Sound" and "Ringtone" on a person's page open the same page (`tonesui.py`): KiteOS's sounds, one's own, and "Add a song from Music";
every row has a button to listen. A song that is chosen is **copied**: its first 30 seconds (5 for texts) without the silence before them, as a WAV file in `~/.local/share/kite/sounds`,
some 3 MB. So it rings at once, with the song deleted or its card taken out, and it was played through once before anybody relies on it. A copy that is gone or cannot be played: the usual sound.
`ringtone`, `text_tone` and an alarm's `sound` hold a name of KiteOS's or the copy's path; `tones` has whose calls sound otherwise, by the contact's UID.
**Before the first sign-in** a second copy of what is in use lies in the clear ([ENCRYPTION.md](ENCRYPTION.md)); a person's own ringtone is not used there, as nobody has a name yet.

### Emergency information
What a helper should know when its owner cannot say it: name, birth, blood group, allergies, medicines, illnesses, and up to five people. Written in Contacts (Manage; Settings, Security leads there too), read from the emergency
page of the lock screen, the power menu, Phone, and the sign-in after a restart (`helpinfo.py`, `helpui.py`, `phoneshell/emergency.py`).
- **Two files:** the owner's own in the encrypted home (`~/.config/kite/emergency-info.json`), and, only while "Show it when locked" is on, a copy in `/var/lib/kite/help/UID/info.json`: a folder that root makes before the owner's services start
  (2750, the person and `_greetd`), so that no other account reads it. The page says in plain words that whoever holds the phone can read it and that the copy lies outside the encryption. The calls service puts the copy right at each sign-in.
- **Calling them:** one tap. On the lock the owner's service calls and shows the call. At the sign-in the page itself asks ModemManager and has "End call"; without a line it says so. **It never goes the way of an emergency call** (`emergency NUMBER` at the modem's
  daemon): that is for the services. No pad there takes an ordinary number, and codes with `*` or `#` and the emergency services' own numbers cannot be put on the page.
- Costs nothing at rest: a file read when the emergency page opens.

### From an old Android phone
Contacts, Manage, "Move from an Android phone" (also in Messages' menu and Settings, Backup) has the steps, and takes the files that the free app "SMS Backup & Restore" writes: `sms-….xml`, `calls-….xml` (`oldphone.py`, `moveui.py`, `Store.bring`).
- **What is in the file is said before anything is added**, and what stays behind, counted: pictures in texts, texts to groups, drafts, what cannot be read. Add, Stop, Undo. The same file twice makes nothing double (number, time, direction and words).
- **Nothing is sent.** What waited or failed on the old phone comes as "Not sent". All of it counts as read and seen: no badge for years of texts.
- **The file is a stranger's.** It is read in pieces of 256 kB; a picture (one attribute of many megabytes) is cut out before the reader of XML sees it. No document type, so no entities; 300,000 entries, 96 MB of words, 20,000 letters for a text, 8 GB at most. Emoji in two halves,
  which older versions write and which is no XML, are joined. A file that ends too early gives what is whole, and says so.
- It is added 400 at a time, so that a call that comes meanwhile is written, too.
- **Not tried with a real file of the app:** written after its maker's description. Its .zip and encrypted backups are not read; the page says which kind to take.

### Numbers beside Arabic and Hebrew names
A number's groups would turn round there ("4417 0000 0812"), in an English KiteOS as well. On the screen each stands between two marks of Unicode's that keep it as it is (`numbers.apart`); what is copied, dialled
or said by the screen reader has none.

### Not there, and said so on the screen
MMS and group texts; delivery reports, choice of the operator, warnings by cell broadcast (`MODEM.md`, "Limits", says why); knowing whether
there is voicemail (it is a number to call); video calls; VoLTE, so **no call without 2G** (`MODEM.md`); two SIM cards; CardDAV (the store is ready for it: whole vCards with their UIDs).

### Privacy
`~/.local/share/kite/calls` is 0700, its files 0600, deleted texts are overwritten (`secure_delete`, and the search index tidied) an hour after they can no longer
be put back. No number, name, text, code or PIN goes to a log; the tests fail if one does. Links open only after a question that names the
place; pictures in vCards are never fetched. The home is encrypted; before the first sign-in after a restart the service runs in a waiting home ([ENCRYPTION.md](ENCRYPTION.md)): texts stay with the modem, callers have no names.
Any program of the owner can use `org.kiteos.Calls1`, dial and write: Flatpaks and the browser's pages cannot unless told so. Asking it for a press on the screen would protect
nothing: the same program may speak to ModemManager itself (`60-kite-calls.rules`, so that calls work while the phone is locked). Links never dial, send or take a code
with `*` or `#`; a contacts file is shown before it is taken in; the place named for a link is the one a browser goes to.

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

1. **It runs.** `systemctl --user status kite-calls`; `busctl --user get-property org.kiteos.Calls1 /org/kiteos/Calls1 org.kiteos.Calls1 Line`: `calls` true, the operator's name.
   Memory (`systemctl --user show -p MemoryCurrent kite-calls`) and, after ten minutes at rest, `voluntary_ctxt_switches` in its `/proc/…/status`.
2. **SIM.** With a PIN set in another phone: Phone says it is locked, opens the PIN page; one wrong PIN (it must say how many tries are left), then the right one. The
   PUK only with a card that may be lost: three wrong PINs, then the PUK **once**. If the right PUK is refused, stop: the order of its fields would be wrong (`MODEM.md`).
3. **Texts** in and out; one of 400 characters both ways; one with emoji; five in a row; one while the phone sleeps (it must buzz within seconds); answer one from its
   notification. Then `mmcli -m any --messaging-list-sms`: empty.
4. **A call in**, unlocked, locked, and locked and asleep for ten minutes. How long from the other phone's first tone to ours, and to the picture? Does it start softly and
   vibrate? Once more while a finger scrolls a page: is the call in front, and that page again after it? With the phone on its side? Silence it by volume key, by power key, by turning it over.
5. **Sound**, both ways, in this order: earpiece, speaker, wired headset plugged in during the call, Bluetooth headset. Volume keys. Mute: does the other side hear nothing?
   After the call: music, and `pactl list cards | grep 'Active Profile'` says HiFi.
6. **At the ear:** dark at once, light when taken away, cheek and ear press nothing. Then tape over the sensor: the power key gives light and touches; so does the end of the call.
7. **A call out**, answered, busy, not answered, and where there is no 2G (or `mmcli -m any --set-allowed-modes=4g`): are the words right? Tones in a voicemail menu.
8. **A second caller** during a call: ignore; then once more: Hold, answer; Change; end one, take the other back; End, answer. The first call must never end by itself.
   "Add call" during a call. If a word says that the network cannot hold, keep the daemon's journal.
9. **Break it:** `systemctl --user kill -s KILL kite-calls` in a call: the call and its sound go on. `sudo systemctl restart ModemManager` at rest: calls and texts work again.
10. **Alarms:** in 3 minutes with the phone asleep; on silent; during a call; `systemctl --user show kite-clock-alarm-*.timer -p WakeSystem`: `yes`. Restart the phone at two minutes before
    one and leave it at the sign-in. Change the time zone. Snooze by the volume key. A night with a real one, and a second alarm clock beside it until ten have rung.
    Then set the clock by hand while a timer runs, with a sleep in between: it must ring on time. And a song as the ringtone, also after a restart at the sign-in.
11. **Emergency page:** open it from the lock, press a number, look at the question, press "Not now". Nothing more.
12. **Contacts** from the SIM card (Manage; `sim no` in the daemon's journal with `--debug`: keep the lines `0505`), and from the old phone as a `.vcf`; the caller's name for `+62…` and `0…`; how fast the list opens and scrolls with all of them.

## Open
- Everything above that only the phone can show, above all: whether hold, waiting calls, the PUK and a call for help without a SIM card work as read from other people's work; how long the call's screen needs to start on
  the slow cores (the lock program has it ready; the unlocked phone starts a program, during which it already rings).
- The screen is lit by `kite-power-key/screen-on`; `wlr-randr` only where the plug-in is older than the service.
- The feedback daemon's theme decides the vibration's pattern; whether this phone's motor can do more than buzz is not known.
