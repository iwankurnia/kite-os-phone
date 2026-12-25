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
