# From the sleep before the first sign-in

## 1. A laptop at its login screen never dims, goes dark or sleeps
- **What.** Somebody restarts a laptop on battery (an update) or signs out, and leaves it with the lid open: the login screen stands at full brightness until the battery is empty.
- **Evidence.** On the phone the same page kept screen and processor awake all night. The times for dimming, the dark screen and sleep are the session's (`kite-powerd`), and before a session nobody has any.
- **In kite-os today** (read, 26 December 2026): `kite-greeter` has no idle time, cage switches no screen off, and no `logind.conf.d` of KiteOS sets `IdleAction=`; Debian's default is `ignore`. Closing the lid does sleep.
- **Change.** kite-shell, small: the greeter tells logind that nobody is there (`SetIdleHint` of its session after five minutes without a key, a touch or the pointer) and goes black, and a file in kite-system
  sets `IdleAction=suspend`, `IdleActionSec=5min`. Then logind does it, and inhibitors still count (an update that installs). What could go wrong: a session that never sets the hint would never be idle, one that sets it wrongly
  sleeps: `IdleAction` looks at every session, so the desktop's own session has to be checked first (nothing in KiteOS sets the hint; a session without it counts as busy).
- **How to check it.** Sign out on battery, wait five minutes; again with a session left open on another console.

## 2. "Sleep when idle" and an alarm
- Not for laptops as they are: Clock says there that an alarm does not wake a sleeping computer. Should that change one day, `kitelife/sleeper.py` has the parts: ask systemd for Clock's next timer, wake ten
  seconds earlier, and do not sleep when the clock chip does not take the alarm.
