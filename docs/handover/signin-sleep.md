# Hand-over: the phone sleeps before the first sign-in (branch `wip/signin-sleep`, 26 December 2026)

What it does and why so: [../BACKGROUND.md](../BACKGROUND.md), "Before the first sign-in" and "Sleep". Nothing has run on a phone, and sleep is still masked in the image
(`sleep.conf.d/60-kite-jackpotlte.conf`): until that file goes nothing of this happens there but the dark page.

## Where it is
| | |
|---|---|
| `kiteshell/powerd.py` | `waiting`: no compositor on a phone is a sign-in, not an end. Exit status 5: "start me again, waiting" |
| `kitelife/front.py` | lit or dark, from logind's list of inhibitors |
| `kitelife/sleeper.py`, `policy.py` | the alarm's lead, what is not known keeps awake, the modem's start, the network's time |
| `phonelock/dark.py` | the page: dark, lit, by whom; decides nothing about sleep any more |
| `systemd/user/kite-powerd.service` | `default.target`, not for system accounts; `KITE_POWERD_WAITS=1` |
| `polkit-1/rules.d/60-kite-calls.rules` | the owner may suspend without a session |
| `modem/files/ModemManager.conf` | ModemManager keeps the modem while the phone sleeps |

## Tests
| | |
|---|---|
| `tools/local unit kiteos/src/tests/life/test_rules.py kiteos/src/tests/life/test_service.py` | the rules |
| `tools/local unit kiteos/src/tests/calls/test_sign_in.py` (four minutes) | the real kite-powerd and calls service; logind, ModemManager, UPower and systemd played: dark, lit, a text, the button, an alarm to its end, no answer from systemd, no clock chip, a call, the charger, the modem starting, a crashed page |
| `tools/local run OUT --lock signin` | the real page: what it says to logind, what lights it |
| `life.yml`, `only=test_before_the_sign_in` | real logind, polkit, clock chip and sleep (S3 of a PC) |
| `image.yml`, `only=second_start` | the real page, encrypted home and alarm; the last step of the sleep is played (`tests/vm/nap.py`) |

## Audit of this work: how could it make somebody miss an alarm or a call?
AUDIT

## Runs
RUNS

## On the phone
Sleep must have passed `POWER.md` 1 to 4 first, then remove the mask. Unplugged, each time from a restart, left at the sign-in:
1. `ssh` over Wi-Fi is asleep with it, so look afterwards: `journalctl -b -t kite-powerd _SYSTEMD_USER_UNIT=kite-powerd.service`: "nobody is signed in", then "slept N s, woken by ...".
   Is the name after "woken by" right for the button, a text, a call, the charger? "unknown" is listed with the kernel's own name: add it to `device.py`, `WHY`.
2. **An alarm in ten minutes**, restart, leave it. It must ring on the minute. How many seconds before does the journal say it woke? Repeat with a timer and a snooze. Then a night.
3. **Twenty calls**, some just as the page goes dark and up to ten seconds after. Every one must ring. `journalctl -u ModemManager`: it must not look for the modem anew after a sleep.
4. A text: it sounds, the page stays dark, asleep again after some 5 s.
5. The button: lit at the first press? Dark after 15 s, asleep after 20. If the first press lights nothing, `cat /sys/class/wakeup/*/name` and see 1.
6. A restart in aeroplane mode, and one without a SIM card: asleep after three minutes and a half at the latest.
7. The charger in and out while it sleeps.
8. A night at the sign-in, unplugged: per cent used; compare with a night in a session.

## Open
- **Two people with accounts on one phone:** both have a kite-powerd before a sign-in, and each sets the one clock chip for its own alarm. Clock's timers also ask the kernel themselves (`WakeSystem=true`), which keeps
  the earliest; that has not been tried. In a session the other person's alarms hang on the same thread. KiteOS on the phone makes one account.
- NetworkManager takes the mobile data down at each sleep, here as in a session (its own doing, read, not seen).
- A page of the first start sleeps never (nobody has an account then).
