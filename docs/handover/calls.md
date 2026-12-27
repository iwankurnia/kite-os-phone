# Hand-over: calls, texts, contacts, clock (branch wip/mobile-calls)

State of 25 December 2026. Nothing here has run on the phone. Read [MOBILE-CALLS.md](../MOBILE-CALLS.md) first: interface, behaviour,
tests, the on-phone plan in 12 steps. For laptops: [desktop-lessons/calls.md](../desktop-lessons/calls.md).

## Done
- `kite-callsd` = `org.kiteos.Calls1` and `org.kiteos.Contacts1` (unit `kite-calls.service`). Renamed from Phone1, which is KiteOS Phone's;
  the settings are `~/.config/kite/calls.json`, the data `~/.local/share/kite/calls`.
- `kitecalls/` in `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile`: service, sound, sensors, screen, Phone, Messages, Contacts, SIM,
  emergency page, call and alarm screens (`callscreens.CallOverlay`, for the session and for the lock). `kitecontacts.py`: search for the shell.
- Clock on a phone: `kiteclock/`, `kiteapps/clockdata.py` (`on_phone()`); the ring runs in `session.slice`.
- Paused apps and short memory: a call, a text and a timer pass in kitelife's virtual machine.
- Every screen in pictures: light, dark, 160 %, keyboard, low, and those a call needs lying on its side.

## Half done
- Nothing is open in the middle of a file. Not looked at: the pictures of the last run (51729558370) with the kit's newest version.
- The shell must use the new name in `phoneshell/app.py` (its branch), and host `CallOverlay` in its lock (it does there).

## Faults and limits
- Hold, a second call and the PUK need `kite-modemd`: no `AT+CHLD`, no PUK passed on. `AT+CHUP` may end both calls.
- A SIM's own contacts cannot be read (ModemManager has no phonebook).
- Before the first sign-in after a restart it rings, but nobody can answer.
- `kite-power-key/screen-on` exists since 26 December and the service uses it; `wlr-randr --on` is the way with an older plug-in (tested).
- KiteOS tests 51729558409 were red in the tests of `kite-update`; main b05db1f0 was red in that workflow too. Main 61a463d8, merged since,
  changes those files; no run has shown yet that it cures them.

## Found out, not written elsewhere
- A window on the lock must have `set_decorated(False)`, else GTK draws its frame and shadow inside the screen.
- A page that is higher than the screen makes `get_allocated_height()` larger than the screen: `ui.is_wide` takes the monitor's height.
- The pictures' probe types without moving the caret: a caret before the word in a picture is no fault.
- In CI `kite-calls: sound: ValueError` or `Error` only says that GStreamer or a sound server is missing there.
- `WakeSystem=true` is accepted for the user's timers in Debian 13 (virtual machine); the fallback without it is tested as well.
- Clock's timers stay systemd's: `kitelife` reads `kite-clock-*.timer`; `WakeFor` ends with the program that asked.

## Runs
| | Green | Red or unfinished |
|---|---|---|
| Calls and texts | 51729558421 (ec96249) | |
| Modem link (real ModemManager) | 51675972172 (06aa517, with the new name) | |
| Phone screens | 51729558370, parts 2 and 3 (the lock, a call among apps) | parts 1 and 4 were queued |
| Background apps | 51675972140: all checks of the calls themselves | red for two faults of the test, mended in ec96249; 51729558371 was running |
| KiteOS tests | 51675972058 (06aa517) | 51729558409, see above |

## Next
1. See how 51729558370 and 51729558371 ended (or start them again), look at the pictures `phone-*`, `call-*`, `messages-*`, `contacts-*`,
   `clock-*`, `sim-*`, run KiteOS tests on the merged main; then merge this branch.
2. `kite-modemd`: `+CHLD` and the PUK; then hold and waiting calls with `modem/test/service.py`.
3. The 12 steps on the phone. They need a second phone and a SIM without a PIN.
