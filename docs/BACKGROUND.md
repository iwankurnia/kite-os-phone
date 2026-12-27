# Apps in the background, and sleep

How apps live, pause and end on the phone, and when the phone itself sleeps. State of 26 December 2026.

**Nothing here has run on the phone.** "Proven" at the end says what ran in a virtual machine and what only the phone
can tell. The model is the design's (`design/screens/Audit.dc.html`, "The background model"); this page is the rule for the code.

## In short
- An app that has been off the screen for 10 seconds is **paused**: the kernel stops all its processes. It uses no
  processor time, keeps its memory, and is back where it was when it is shown.
- It is not paused while it is doing something somebody wants: playing, recording, copying, a command in Terminal.
- Apps set to "Wakes now and then" run for a few seconds at **check-ins** that they all share.
- **5 seconds after the screen goes off the phone sleeps**, unless something in the list below holds it.
- When memory runs short, paused apps end, the one left longest ago first.
- If the service crashes, every app goes on. Without it, or with sleep masked as in today's image, everything else works.

## Where it is

| Part | What |
|---|---|
| `kite-mobile`: `usr/lib/kite/mobile/kitelife` | the service (`service.py`, `sleeper.py`), the rules without any clock or bus (`policy.py`, `usage.py`, `windows.py`), what an app is doing (`activity.py`), control groups (`cgroups.py`), the ear on the bus (`buswatch.py`), files of the phone (`device.py`), **`client.py` for the screens** |
| `kite-powerd.service` (user unit) | runs all of it, inside kite-powerd; also while nobody is signed in (`front.py`) |
| `/usr/bin/kite-life` | `status`; `wake APP`; `thaw-all` (needs no service) |
| compositor plug-in `kite-rest` | lets an app go on before its window gets the keyboard or its clipboard is read; tells whether the screen is on; who keeps the screen on counts only while it is seen; the touch screen is on again with the screen |
| `kite-hang` (one line) | lets an app go on before it asks whether it still answers |

**Only on a phone:** the package may be anywhere; it acts where the device package says `handset` (`/etc/machine-info` `CHASSIS=`, or
`/usr/share/kite/device/chassis`, as kitemobile reads it). `KITE_LIFE=0` or `1` decides instead.

**One process.** kite-powerd already had the holds of apps (`org.kiteos.Power1`), the power mode, logind and the lock
before sleep. `powerd.py` loads kitelife when the package is installed; on a laptop nothing changes. On the phone it is a
unit of the user's systemd, not guarded by a second process of its own: `ExecStopPost` lets every app go on even after a `kill -9`.
However often it fails it is started again (at most 30 s later); one that hangs is ended after ten minutes (`WatchdogSec`), and every gesture lets an app go on
without it.

## When an app is paused
The unit is the app's systemd scope: every app is started in one (`kiteshell/appscope.py`). Apps in one process share
their fate: a browser with its web apps (each has its own background setting all the same: "Check-ins"), and KiteOS's small apps in `kite-apphost`. They run while one of them is in
sight, and the most awake of their settings counts.

**One app, two scopes.** Everything made from Chromium (Brave, every Electron app) moves its first process to a scope of its own,
`app-org.chromium.Chromium-PID.scope`; what it had started before, or the script that started it, stays in ours. `cgroups.same_app` puts them together
by the number in the name or by the script. **Terminal** is the other way round: VTE gives each shell a scope beside the terminal's. Those are never paused, and a
command in one keeps the terminal running, or it would stand still once nobody reads what it prints.
A service in `app.slice` is only paused when it is an app (`app-*`, `dbus-*`): not the portal that shows a file chooser now and then.

Ten seconds after its last window left the screen the service looks once. The app goes on if

| Reason (name in the interface) | How it is found | How its end is noticed |
|---|---|---|
| `sound`, `record`: a stream plays or records | `pw-dump`, once | `pactl subscribe`, only while there is such an app |
| `screen`: it gets a picture of the screen or a camera | `pw-dump` | looked at every 15 s |
| `command`: a program runs in a terminal beside the shell, a root shell too | terminal and session in `/proc/PID/stat` | the process ends (pidfd) |
| `system`: a process of another user, an installation (apt, dpkg, flatpak also in a terminal) | `/proc/PID/status` | the process ends |
| `transfer`: over 32 kB/s read, written, sent or received in the last 3 s | `/proc/PID/io`, sock_diag | looked at every 15 s |
| the same with a file that is not finished (`.crdownload`, `.part`...) | 1 kB/s is enough, and it may stand still for 5 min | the same |
| `hold`: it asked (`org.kiteos.Power1` StayAwake) | kite-powerd's list | the same |
| `always`: set to "Always runs" | the setting | the same |
| it is an X11 program and has the clipboard (not shown in the shade) | kite-rest | somebody else copies |

**KeepScreenOn is no reason.** It counts while the app is seen: behind another, or with the screen switched off by the key, it keeps neither the screen
nor the phone awake. A transfer without such a file counts for two hours in the dark, then it is a page that loads for ever.

**One that was asked for something is let finish.** KiteOS's small apps share a process: with its last window gone for ten seconds, or let go on for
a call, it was paused in the middle of building the next app's window. The call had been taken, so nothing let it go on, and the app did not come
(Settings and Screenshot in the image's test on slow machines, 27 December 2026; a phone short of memory is no faster). Now:
- the app host says when it begins and when it is done (`SetOpening`): not paused until then, a minute at most;
- a second passes between listening for calls and pausing: what had reached the app just before shows itself in it, and any call, `SetOpening`,
  window or second start of the same app puts the pause off;
- another app that was called or started again within the last minute and works in that second (more than 15 % of a processor) gets another 10 s.

After a reason ends it gets another 10 s (the next song). Never paused: anything outside the user's `app.slice` (shell,
compositor, sound, phone and messages services, input method), programs that never had a window ("helper"), and
everything while a screen reader runs, because that asks every app and waits for each answer.

## Who could wait for a paused app, and what happens
A paused program answers nothing. Each case found, and what is done:

| Somebody | would | so |
|---|---|---|
| the compositor's "does it answer?" (kite-hang) | show "Not responding" after 5 s | kite-hang lets it go on first |
| its window gets the keyboard | draw late | kite-rest lets it go on in the compositor itself |
| pasting what it copied, dropping what was dragged from it | wait for ever: the text is still in the app | kite-rest, on the request for the text |
| a button of its notification | nothing: `ActionInvoked` is said to everybody, and that wakes nobody | the shell asks for it: `ThawSender` |
| what is said to everybody on the bus for days | the bus's memory grows, a flood when it goes on | after 3 h it goes on for 2 s when the screen comes on, one app after the other |
| the compositor's messages to it | after about 280 the socket is full, then 4 kB later libwayland throws the app out | kite-rest raises that to 1 MB |
| a D-Bus call to it | wait 25 s | a monitor on the bus for calls to paused apps only; the first one lets it go on, and it answers |
| PipeWire | only the paused app's own stream stops, the others play on (seen, PipeWire 1.4) | never paused while a stream runs |
| the same app started again (every Chromium hands over on a socket, waits 20 s, then kills the old one) | lose the browser | a new scope of the same app lets the old one go on, whichever of its names it has; Brave's wrapper does it too |
| a file lock it holds | wait | looked for in `/proc/locks` a second after another app comes up |
| a server it started for others (adb, tmux) | hang | moved to a scope of its own |
| `SIGTERM` at sign-out | wait 90 s | the service lets all go on as it stops |
| anything not foreseen | hang | when an app stops answering, all paused ones go on for 10 s |
| **kitelife itself**, cut off from the compositor's news (more than 4 MB unread: `patches/wayfire/39`) | pause the app in front | all go on, nothing is paused until it hears again **and has been told how things stand**: a compositor that cuts one off is a busy one |

Not covered: the middle button of a mouse (the "primary" selection) with the app it was marked in paused; a program outside D-Bus and the list above that talks to a paused app over a
socket of its own while nothing on the screen hangs. HTTP/3 uploads are not counted as a transfer (UDP has no counters);
such an app needs `StayAwake`.

## Check-ins
| Setting | Gap |
|---|---|
| Often | 15 min |
| Normally | 15 min, and with the screen off 15, 15, 30, then 60 min |
| Rarely | 2 h |
| Only when I open the app | none |

Battery saver makes any of them at least an hour. They fall on the quarter hours that kite-powerd's `WakeAt` and KiteOS's
own jobs use as well (`kiteshell/checkin.py`), so one wake serves all. All apps set to check in run together for 8 s,
longer while they still transfer, 30 s at most; without a network they are left alone. When the phone is awake anyway
and one is nearly due, or somebody switches the screen on and the last one is long enough ago, it happens then.
A chat app that was ended to save memory gets no messages: such apps are ended last.

**Web apps** have a setting each (Settings > Apps, or their own page), and are not part of those 8 s: at the same check-in the browser is asked to look at one after the other, each until it is quiet, and is started for it when it does not run
(`kitelife/webapps.py`, [WEBAPPS.md](WEBAPPS.md)). A round is followed by a rest ten times as long. One that stays connected lets the browser go on (reason `connected`) and **does not keep the phone awake**.

## Sleep
The phone sleeps 5 s after the screen went off (2 s after the last hold ended). It stays awake for: a call (from
ModemManager, whether or not the phone app lives), sound playing or recording, the hotspot, `StayAwake` and logind's
inhibitors against sleep (not those against idleness), transfers, installations, an app set to "Always runs". A command in a terminal does not hold it: that sleeps
with the phone and goes on afterwards. Navigation must ask with `StayAwake`.

**No call may be lost on the way.** An event between the decision and the sleep would wait until the next wake-up. So the kernel's
`/sys/power/wakeup_count` is read first, then everybody is asked, then it is written back: refused if anything came
since, and from then on the kernel stops the sleep itself. The read waits while the modem's driver is still busy.
It holds for Sleep in the power menu, too. (Nothing else may write the count: a copy in the image, now gone, accepted events nobody had seen.)

**No alarm either.** The clock chip wakes the phone ten seconds before an alarm (`ALARM_LEAD`), and it stays up until the alarm has rung and
ended: systemd says that the ring's service runs or is about to, long before that program can ask for anything itself. When systemd does not say when
the next alarm is, or the clock chip does not take it, the phone stays awake and tries again after a minute. That costs battery, and an
alarm is worth more. Who says "sleep" from outside (`systemctl suspend`) gets the alarm read and set before logind goes on.
**There is one clock chip and there may be several people**, each with a kite-powerd (lingering) for their own alarms: each writes when it wants to be awake to `/run/kite-wakes/UID`, and whoever sets the chip
takes the first of all. Woken for its own alarm, each holds a lock at logind until the ring has begun, for the one that decides about sleep knows only its own alarms.

**Timers and snoozes and a clock that is set.** They are systemd's by the clock on the wall. systemd's other kind (`OnActiveSec=` with `WakeSystem=true`) uses the clock that goes on in sleep and that nobody can set, and rings
on time after a sleep; but at each `daemon-reload`, which Clock causes with every alarm that is changed, systemd 257 works out its end anew from a moment kept in the clock that stands still in sleep (`src/core/timer.c`,
`timer_enter_waiting`): after 53 s of sleep and a reload it rang 70 s late in the test machine (Debian 13, run 52008379120). In the source it does the same when the clock is set. So the wall's timers stay, and when the clock was
really set kitelife has Clock make them anew: it hears of it from the kernel, as before, and compares the wall's time with the time since the start, so that no program starts after an ordinary sleep.

**Mobile data stays, too.** NetworkManager takes every network down before each sleep and builds it anew after it (`nm-manager.c`, `do_sleep_wake`; Wake-on-LAN only moves that to after the sleep), without a setting against it: no
message could have woken the phone, and each check-in would begin with a new connection. `kite-modem`'s policy for the system bus (`60-kite-modem-sleep.conf`) keeps the word of logind from it, and its lock, for which
logind would wait 5 s each time. Wi-Fi is let go and taken up again as before, by a hook of systemd's (`system-sleep/kite-wifi`; what a broken-off sleep has left let go is taken up after the next one, and a network its owner has left stays left), unless wake on WLAN is set: left to the kernel, a sleep that comes while the phone
joins a network would look like a wrong password to NetworkManager. To have it all as it was, take both files away.

**The modem is not forgotten.** ModemManager by itself takes every modem out when the computer sleeps, and looks for it anew when it wakes: a call would have
rung half a minute late, mostly not at all. `kite-modem` tells it to leave the modem alone (`ModemManager.service.d/60-kite-modem.conf`). While the modem starts, up to three
minutes, the phone does not sleep: in no network nobody could call it.

**What cannot hold it for ever.** An app that is called so often that it is never paused holds the phone for a minute; a sound server that does not
answer, three times. An order to sleep of which nothing comes in 90 s is forgotten. A call counts until ModemManager says it is over, not until somebody
deletes it. When the clock is set, everything planned by it is planned again.

Woken by: power key, modem, network (if wake on WLAN is set), charger, and the clock chip for the next check-in,
alarm of Clock (read from the user's systemd timers) or `WakeFor`. It goes back to sleep after 5 s for the modem or a key,
2 s for the network, unless something holds it. The kernel refuses while charging; so nobody tries. After a refusal it
is tried again after 5, 10, 20 s up to 10 min. With the screen off the touch screen is `inhibited`.

Under one lock screen the phone sleeps many times: kite-lock is started only for the first.

### Before the first sign-in
After a restart, until the PIN has been typed, and after signing out, the same daemon with the same rules decides: `kite-powerd.service` of the owner's
lingering systemd, which also runs the alarms and the calls then (ENCRYPTION.md, "Before the first sign-in"). It has no compositor there; the rest of
kitelife rests. The session starts it anew. No second set of rules and no process that did not exist: the session's one runs earlier.

**When:** the page goes dark a minute after the last touch, or 15 s after the button, a call or an alarm lit it and nobody has touched it; the phone sleeps
5 s later, as in a session, where the screen's time and the sleep's are the same two. The minute is for the person before the page (a session's screen has
a minute, too); once it is dark nobody needs more time than there.

**How it knows that the page is dark:** the page takes the power button from logind while it is dark, so that a press lights it. That inhibitor of the
sign-in's account is the word; logind tells of each that comes or goes. Anything else means "awake": a lit page, a PIN that is checked, the first
start, the way into the session, a page that has crashed.

| | wakes the phone | lights the page | then |
|---|---|---|---|
| alarm, timer, snooze | the clock chip, 10 s before | when it rings | awake while it rings; sleeps a few seconds after |
| call | the modem | when it rings | awake until it is over |
| text | the modem | no | sounds; 5 s |
| power button | yes | yes, also when its press was lost on the way | dark after 15 s without a touch |
| charger | yes | no, as in a session | awake while it charges |
| touch | no, the panel sleeps with the phone; dark but awake a touch lights the page | | |

Awake besides the list above: while the modem starts, and for up to five minutes after the start as long as the network has not told the time (after an empty battery
the clock may be wrong, and the alarm with it). An update that was cut off is finished before the page comes.

## Memory
- **Our own rule, not earlyoom or systemd-oomd.** Both look many times a second (earlyoom 1 to 10, systemd-oomd every second for pressure
  and 0.15 s for swap); neither can end the app that was used longest ago; and their `SIGTERM` does nothing to a
  paused app. Here the kernel reports when work stood still for 100 ms in 2 s (`/proc/pressure/memory`); nothing runs
  between two such reports. While memory stays short, the next app ends as soon as the last one has gone.
- Looked at when the kernel reports, and whenever another app comes to the front. Under 10 % available (or 20 % with the swap full): the first paused app is asked to end and has 2 s; under 5 %: at
  once. Order: left longest ago first; then apps that check for messages; last those with unsaved work. Never the open
  one, nor one that runs in the background.
- Every paused app has an out-of-memory score in the same order (950 down to 600; background 400, open 200). So the
  kernel, if it must act first, or while the service restarts, ends the same one.
- zram: half of the memory, zstd, `vm.page-cluster=0` as the image has it. `vm.swappiness=150` (kite-system has 100 for a
  swap file): reading back from compressed memory is several times faster than from the flash.
- earlyoom does not start where kitelife is installed.

## The interface: org.kiteos.Life1
Session bus, `/org/kiteos/Life1`. In Python use `kitelife.client.Life`. App ids are desktop file names without `.desktop`.

| Method | |
|---|---|
| `ListApps() -> aa{sv}` | all that run, and those ended to save memory: see below |
| `GetApp(s app) -> a{sv}` | one, also when it does not run |
| `SetPolicy(s app, s policy)` | `paused`, `checkin`, `always`, or empty for the default. A web app's goes into its own record |
| `Thaw(s app)` | let it go on now: before showing it, closing its window or giving it anything to do |
| `ThawSender(s bus_name)` | for whoever shows notifications: a button of one was pressed that this connection sent |
| `Stop(s app)` | the Stop button: ask it to end, make it end after 2 s. In a shared process: close its windows |
| `Forget(s app)` | its "Closed to save memory" card was swiped away |
| `CloseAll()` | Task view's button: closes the windows of all but what runs in the background, as if by hand: one with unsaved work may ask |
| `SetUnsaved(b)` | an app about itself: it has unsaved work |
| `SetOpening(b)` | a process about itself: it works on a window (`true`), and is done (`false`): not paused in between, a minute at most |
| `RequestBackground(s app, s policy) -> b` | an app (or the shell for it, at its first notification) wants `checkin` or `always`: true if the person will be asked. Once per app |
| `SetSetting(s name, v value)` | `checkins`: often, normal, rarely, never; `charging`: stay awake while charging; `pause`: pausing at all |
| `CheckNow()` | a check-in now, all web apps too |
| `CheckWebApp(s id)` | one web app now, whatever the rest says |
| `KeptAwake() -> a(sss)` | like `Awake`, but asks sound, inhibitors and hotspot first |
| `Usage(u hours) -> a{sv}` | up to 48 hours: see below |
| `LastNight() -> a{sv}` | see below; empty when there was none |
| `WakeFor(s app, t unix_time, s reason) -> u`, `ReleaseWake(u)` | wake the phone at that minute (a reminder); then the caller gets `WakeDue(u)`. Gone when the caller leaves the bus |

| Signal | |
|---|---|
| `AppsChanged(as)` | these apps: ask again |
| `Ended(s app, s why)` | `memory` |
| `AskBackground(s app, s policy)` | show the question of `BackgroundAsk`, answer with `SetPolicy` |
| `WakeDue(u)` | to the caller of `WakeFor` only |

| Property (with PropertiesChanged unless noted) | |
|---|---|
| `Running a(sss)` | (app, reason, words): "Running in the background" in the shade |
| `Awake a(sss)` | (kind, app or empty, words): what keeps the phone awake now |
| `SleepState s` | `awake` (screen on), `waiting`, `checking`, `held`, `charging`, `off` (masked), `asleep` |
| `NextCheckIn t` | 0: none |
| `Settings a{sv}` | `checkins`, `charging`, `pause` |
| `MemoryFree t`, `MemoryTotal t` | bytes; read when asked, no signal |

An app: `id`, `state` (`open`, `leaving` in its ten seconds, `paused`, `running`, `checking`, `helper`, `ending`, `ended`
to save memory, `closed`), `reasons` (words), `policy`, `chosen` (or is it the default), `shared-with` (the browser of a web app), `together` (others in
its process), `windows` (the compositor's numbers), `memory` (bytes, compressed ones at full size), `since`, `unsaved`, `unit`, `units` (a browser has two).

`Usage`: `totals` (seconds `screen`, `dark` = awake with the screen off, `asleep`, `charging`; `drop` = per cent used), `apps` (`app`, `open`,
`background`, `cpu-open`, `cpu-background` in seconds, `percent`; the app `system` is the screen and KiteOS), `levels` (`time`, `percent`), `saved` (per cent,
an estimate). `LastNight`: `from`, `to`, `asleep`, `used`, `parts` (`from`, `to`, `why`), `woke` ({`check-in`: 11, `modem`: 2, ...}).

**What a figure is worth.** Times and processor seconds are counted by the kernel. Per cent per app are an estimate: the battery's
fall, shared by assumed watts for screen, processor and idle (`usage.py`). The total is the battery's.

### With the phone's gestures (kite-mobile-motion, `MOTION.md`)
| | The app |
|---|---|
| Home, Task view | out of sight at once: 10 s, then paused. Its card is the last picture it drew |
| under a shade or Start | still the open one: a shade is up for seconds and what is under it must be there when it goes |
| under the lock screen, or the screen off | out of sight; back at the unlock |
| an icon tapped, `kite-mobile/launch` | goes on before the answer |
| a finger sideways along the bottom | the app beside goes on after 12 of movement, while the finger is still down; not on the way Home |
| a finger on its card | goes on at the touch: tapped it comes to the front, thrown away it hears that it is to close |
| Back out of Task view | goes on as Back begins |
| Back from page to page | the app in front, which is never paused; the picture of the page below is the compositor's |

The compositor writes the 0 itself in all of these (`kite-thaw.hpp`). To Task view the service says "Paused", "Playing" or "Running" for the cards;
before it ends an app to make room it asks for its card to stay, with its last picture and "Closed to save memory".

### What a screen has to do
- Bring an app back: nothing. At the first pixel of a gesture `client.about_to_show(pid=...)` saves a few milliseconds.
- Close a window from the shell: `client.close(view, pid)`, never the compositor's `close-view` alone.
- Brave's card says "ended": start it with `--restore-last-session --hide-crash-restore-bubble`.
- An app with a long job of its own: `Power1.StayAwake(app, reason)` until it is done (`kiteapps.awake.Work`, as Files does now). One with unsaved text:
  `client.unsaved(True)`.
- The phone, messages and alarm services: units in `session.slice`, not scopes in `app.slice`; `StayAwake` while it rings
  or a call lasts.

## What it costs
Measured in the test machine (x86-64, Debian 13; the phone's small cores are several times slower):

| | |
|---|---|
| Idle, one app open, one paused | **0 wake-ups in a minute** |
| Memory | 36 MB resident, 23 MB its own share, for kite-powerd and kitelife together (kite-powerd alone on a laptop: 17 MB + 5 MB for its guard, which the phone does not need) |
| To pause, to let go | one write each: about 75 µs, 20 to 80 µs |
| An app brought back | the compositor lets it go before it gives it the keyboard: never late in ten changes |
| A D-Bus call to a paused app | answered after 2 ms |
| Processes started | one `pw-dump` when an app is about to be paused and before a sleep; `pactl subscribe` while an app plays unseen |
| Writes to the flash | the accounts, about 20 kB, every 30 min of use and at sign-out; once a minute at most to memory |

## Proven, and not
`.github/workflows/life.yml`: rules and parts by themselves, then a **virtual machine** with Debian's systemd 257, kernel 6.12, Wayfire 0.9,
PipeWire 1.4, D-Bus and logind, two gigabytes of memory, zram, and a clock chip that wakes it from sleep to memory
(`kiteos/src/tests/life/vm`). A container would not do: no sleep, no clock chip, someone else's memory.

**Seen there:** pausing after 10 s and back with the focus; every line of the table "Who could wait" but the adb server; signals to all wake nobody (3000 of
them); the reasons sound, recording, command, system, transfer, an app's own `StayAwake` and "Always runs", and
their end (the camera has only its unit test); check-ins; apps ended in the right order, by us and by the kernel; one page of an
app ended and the app alive; the daemon killed and every app running again after 0.4 s; signing out and shutting down with paused
apps without a wait; sleep refused when masked, on the charger, when held; asleep and woken by the clock chip for a reminder, a check-in and Clock's alarm; an event during
the questions stops the sleep.

(QEMU sleeps properly once a start, so each way to wake up has a machine of its own.)

**With the gestures** (`life=phone`): the phone's own plug-in list on a screen of 1080 x 2220, a finger made with uinput, and a stand-in shell with Home,
shades and a lock screen. Everything in the table of "With the phone's gestures" was seen there. Milliseconds from the finger's first touch, on a PC that draws in software:

| | The app goes on | Its first new frame | Finger up |
|---|---|---|---|
| Icon tapped (from the request) | 1 to 2 | 8 to 9 | |
| Finger sideways along the bottom | 8 (it was 17 to 104: the app was called at the finger's second word, which waited behind the first frame) | 21 | 253 to 260 |
| The same as the very first movement after a start | 232 (it was 494 to 526). This machine has no sign-in picture, under which the rest is used beforehand: MOTION.md, "The first movement" | | |
| Card tapped | 0 to 1 | 2 to 3 | 80 |
| Back out of Task view | 17 | 23 to 57 | 164 to 167 |
| Unlocked (from the unlock) | 1 | 3 to 6 | |

**Before the first sign-in** (`test_before_the_sign_in`, real logind, polkit and clock chip, a sign-in screen of another account played by `greeter.py`): awake while the page is lit
and on the charger, asleep when dark, awake 9.6 s before an alarm that then rang on time, not asleep while it rang, asleep again 3 s later; the session's daemon takes over, and signed out it
waits again. With played buses and the real daemon and calls service: `tests/calls/test_sign_in.py`. On the image: `tests/vm/nap.py`, where the last step of the sleep is played.

Also there: the app under a shade stays open; under the lock screen it pauses and no gesture wakes it; the touch screen goes off and on with the screen; a thrown away
card of a paused app is heard; two apps ended for memory leave darker cards, one was opened again from its card, one thrown away; Close all reaches every paused app; a film
keeps the screen on in front and not from behind; kite-hang called nobody hung.

**After the second audit**, in the same machine: a browser in two scopes pauses, goes on and is started again; a command in a real terminal (VTE); a button of a notification; forty more apps
(paused in 10 s for 0.3 to 0.5 s of processor time, a change of the app in front costs 7 to 10 ms, all running again 0.1 s after the daemon was killed);
the clock set an hour ahead; the compositor's news missed; a call, a text and a timer with everything paused and the memory short (`tests/calls/vm.py`).

(Run 51738724994, 204 checks, none failed; the milliseconds from it and 51734417650.)

**Not seen together yet:** NetworkManager, ModemManager and a hotspot, the real Brave, X11 apps, `kite-rest` with an X11 clipboard.

**Only the phone can tell:**
- sleep itself (masked in the image until step 4 of `POWER.md`): here it was S3 of a PC, there `s2idle`; how long falling
  asleep and waking takes; what woke it (the names in `device.py` come from our drivers' sources);
- whether 5 s after a modem wake-up are enough for ModemManager and the phone app to start ringing;
- how early the phone has to wake for an alarm (10 s is a guess with room);
- Brave: that it takes the freezer well, keeps its web apps' connections or makes them anew within a check-in of 8 to 30 s;
- memory: the limits of 10 and 5 % with 4 GB and this flash; whether apps come back quickly from zram;
- what any of it saves.

### On the phone, in this order
`kite-life status` shows everything; `journalctl --user -u kite-powerd -f` what happens. For every pause and thaw:
`systemctl --user edit kite-powerd`, `Environment=KITE_LIFE_DEBUG=1`.

1. **Pausing, sleep still masked.** Open Files, Settings, Brave, Terminal; go Home; after 10 s `kite-life status` says paused for all.
   Swipe between them: no blank page, no "Not responding". Leave them for an hour, then again. Rotate 20 times in between.
2. **Not paused:** music with the screen off for 10 min; a download in Brave; a copy in Files; `sleep 60` in Terminal; the camera.
   Each stands in the shade and goes once it is done.
3. **Clipboard and links:** copy in Notes, wait 30 s, paste in Brave. Open a link from Messages with Brave paused.
4. **Crash:** `pkill -9 -f kite-powerd`: every app goes on at once.
5. **Memory:** open Brave with ten pages and every KiteOS app. Which ends, does the phone stay quick, does its card say so?
6. **What it saves:** `kite-power-check drain` (screen on, reading, three apps behind) with pausing, then with `SetSetting pause false`. An hour each.
7. **Sleep**, once `POWER.md` 1 to 4 have passed: lift `sleep.conf.d/60-kite-jackpotlte.conf` (POWER.md, "What user space has to do"). Screen off, unplugged:
   asleep after 5 s. Woken by key, a text, a call (it must ring; twenty times), Clock's alarm, a check-in. After each `busctl --user call
   org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 LastNight`: is the reason right?
8. **The race:** call the phone at the moment the screen goes off, again and again, 3 to 7 s after. No call may be missed.
9. **Before the first sign-in**, unplugged: `handover/signin-sleep.md`, "On the phone".
10. **A night** with WhatsApp set to "Wakes now and then": about 11 check-ins, per cent used, messages there in the morning.
