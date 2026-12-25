# From the calls and clock track

## An alarm that rings although the shell is not well
- **What:** Clock's ring gives up after 30 s when there is no notification server ("not rung"). It should make its sound first and ask for the card beside it.
- **Evidence:** read, `kiteapps/clockring.py`, `no_server()`. The phone's `kiteclock/ring.py` rings without the shell and is tested so (`test_clock.py`,
  `test_without_the_phones_service`).
- **In kite-os today:** as described.
- **Change:** kite-shell, small: start `Sound` before `bus_watch_name`. Nothing to lose: the sound ends after five minutes as now.
- **Check:** `pkill -STOP -f kite-shell`, let an alarm come due, listen.

## Alarms may wake a laptop, if its owner wants that
- **What:** since systemd 254 a user's timers may set the clock chip (`WakeSystem=true`), so a sleeping laptop can wake for an alarm. A switch in Clock, off by default: a
  laptop in a bag must not wake.
- **Evidence:** expected (systemd's release notes); on the phone's side the timers are made this way with a fallback when it is refused (`clockdata.sync_units`).
- **In kite-os today:** `clockdata.py` says "an alarm does not wake a sleeping laptop".
- **Change:** kite-shell, small: the code is in `clockdata.py` behind `on_phone()` already.
- **Check:** `systemctl --user show … -p WakeSystem`, sleep, wait.

## The alarm in the hour that summer time skips
- **What:** where clocks are put forward, an alarm at 02:30 does not ring that day at all: systemd leaves out a time that does not exist, and Clock promises 03:30.
- **Evidence:** measured with systemd 257 of Debian 13: `TZ=Europe/Berlin systemd-analyze calendar --base-time="2027-03-27 12:00" "*-*-* 02:30:00"` names 29 March next.
  Tested on the phone's side (`test_clock.py`, `test_the_day_summer_time_begins`).
- **In kite-os today:** as described (`clockdata.on_calendar`); `next_ring` says the hour after.
- **Change:** kite-shell, small: `clockdata.skipped()` adds the day as a line of its own; it is there behind `on_phone()`.
- **Check:** the command above with the line it adds.

## An alarm with a full disk
- **What:** the ring saves the settings before it makes a sound; without room that is an exception, and nothing rings.
- **Evidence:** read and tested (`test_a_full_disk`); `clockring.main()`, `cd.save(data)`.
- **In kite-os today:** as described.
- **Change:** kite-shell, small: catch `OSError` there; the phone also keeps the settings in memory meanwhile (`clockdata.spare_path`).
- **Check:** `bash -c "ulimit -f 0; trap '' XFSZ; kite-clock --ring alarm ID"` with an alarm that is due.
