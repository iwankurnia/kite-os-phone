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
By the one who wrote it, 26 December 2026, reading and running. "Before" is what was there or what the first version did.

| | Before | What it would have done | Now |
|---|---|---|---|
| High | ModemManager forgets the modem at each sleep (its "full suspend/resume", Debian's default), in a session as well | a call wakes the phone and rings only when the modem has been found and switched on again, mostly never | `modem/files/ModemManager.conf`. Read in its source; that a call then rings only the phone can tell |
| High | The button on the sign-in page gave the order to sleep itself, past every rule | the clock chip was not set: no alarm that night | the page only darkens; `test_sign_in.py`, `try.py signin` |
| High | systemd did not answer when the next alarm is: taken for "there is none" | the same | awake, asked again after a minute |
| High | The clock chip did not take the alarm: a line in the journal, and asleep | the same | awake, tried again after a minute; without an alarm it sleeps |
| High | Sleep ordered by somebody else used the alarm as it was last known | an alarm set since then was missed | read again and set while logind waits |
| Medium | Between the timer's end and the ring's first word, some seconds on a small processor, nothing held the phone | asleep on top of a ring that begins | systemd's word for the ring's service, and a timer that came due less than two minutes ago |
| Medium | Woken exactly on time | late by as long as waking takes | ten seconds earlier |
| Medium | Asleep while the modem starts, or before the network has told the time after an empty battery | in no network, so no calls; an alarm by a wrong clock | awake for 3 and 5 minutes at most |
| Medium | Snoozes and timers from before the restart that are still to be set again were not waited for | missed | a job that waits counts as one that runs |
| Medium | The sign-in screen's account has a systemd of its own, and with it a second calls service | rings twice; texts taken from the modem into a home nobody reads | `ConditionUser=!@system` |
| Medium | A wake of unknown cause: 3 s | ModemManager may need longer to say that somebody calls | 5 s, as for the modem |
| Low | The power menu, the emergency pad and the recovery key's page kept the screen lit for ever | battery | dark after five minutes; an emergency call that goes on keeps it lit |
| Low | The end of a ring was noticed up to a minute later | battery | at once: logind tells |
| Low | The page's clock stood where it was before the sleep; the seconds of a wait after wrong PINs were counted in the dark | | right at once; stands still in the dark |

What keeps the processor awake there otherwise: nothing of ours. A minute with the page dark, awake on the charger, in the image test: neither the page, cage (it draws only when something changes),
kite-powerd nor the calls service is among the 22 that wake up most; what is there (NetworkManager, udisks, polkit, the kernel) is the same as at Home. It costs memory: kite-powerd's 20 MB, before the
sign-in, too.

## Runs
| | |
|---|---|
| Image 51838652916, `only=second_start` (0f44a282) | green, all checks, 19 of them for the sleep |
| Background apps 51838656321 (0f44a282) | every sleep test green, and the session's 200 checks; one red in "with the gestures": "switching: let go before the finger is" (510 ms), the outlier the background's hand-over knows (104 ms there). The second try of the same run is green throughout |
| Background apps 51837861156, `only=test_before_the_sign_in` | green: slept 45 s, awake 9.6 s before the alarm |
| The laptop | `kiteos shell` 3,940 passed; all of `tests/calls` (183) and `tests/life` (89), `--lock signin` green. `round`: all green but for `screens`, where the laptop was busy ("no window", a contrast, a button's place: 8 of 284 pictures, none of the sign-in); the same screens alone: 0 findings |

After the Image run only `phonelock/dark.py` changed (the button's wake told apart when logind's news comes late), tried on the laptop.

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
