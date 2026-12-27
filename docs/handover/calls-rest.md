# Hand-over: what was left of calls, Clock and the modem (branch wip/calls-rest)

27 December 2026, from main 8a0f9b06. Nothing here has run on the phone. How it behaves: [MOBILE-CALLS.md](../MOBILE-CALLS.md), [MODEM.md](../MODEM.md), [BACKGROUND.md](../BACKGROUND.md).

## Mended or built
| Point | Now | Where | Test that fails without it |
|---|---|---|---|
| No ringtone, text or alarm sound of one's own | a page to choose, each row with a button to listen: KiteOS's (two new ones for texts), one's own, songs from Music; for one person, too. The first 30 s (5 for texts) are copied as WAV, without the silence before them and, if quiet, louder: rings when the song is gone, begins at once, was played before anybody relies on it | `kitecalls/tones.py`, `tonesui.py`; `sound.py`, `conf.py` (`tones`, `text_tone`), `clockdata.own_sound` | parts `test_a_song_becomes_a_ringtone`, `test_what_is_no_song`; service `test_a_ringtone_of_their_own` (listens to what is played) |
| ... before the first sign-in | a copy under a name of figures in `/var/lib/kite/waiting/UID`, only of what is in use | `kite-waiting` | `crypt/test/test_waiting.py` |
| A file played once that failed was silent (texts) | the usual sound at once | `sound.Player._retry` | |
| A countdown followed the wall's clock; a snooze too: set forward, it became a "Missed alarm" | goes on as long as it would have; the stopwatch too | `clockdata.hold`, `follow_clock`; `ring.clock_set`; `kitelife/service.countdowns` | `test_a_countdown_and_the_clock` and two more; `test_clock_set` in the test machine |
| Two people, one clock chip | the first alarm of all; a lock at logind until the ring has begun | `device.first_of_all`, `sleeper.lock_for_alarm`, `/run/kite-wakes` | `test_two_people_and_one_clock_chip`, `test_two_people_with_accounts` |
| A phone whose screen went dark while anything blocked sleep (a copy, an update) stayed awake until the screen came on again: logind says then that there is no sleep at all, and was asked once only (found by this work's own fault in the test machine) | asked again when the lock is gone | `sleeper.logind_changed` | `test_the_page_goes_dark_while_somebody_blocks_sleep` |
| Telephone numbers turned round beside Arabic and Hebrew names | stay as they are, in every row; not in what is copied or said | `numbers.apart` | `test_a_number_beside_an_arabic_name` (asks Pango where each digit stands) |
| Before the first sign-in nobody could answer | was done already (`phonelock/ringing.py`, `kiteclock/door.py`) | | |
| `emergency_note` beside the sign-in's pad | was said for no radio at all only. Now also for no or a locked SIM card, **and the pad then really calls**, through the modem's daemon; `_greetd` joins the group `audio` for its socket. The pad is laid out anew: with 160 % text its words had pushed 0 and Call off the screen | `phoneshell/emergency.py` | `test_the_emergency_pad_calls_past_modem_manager` |
| NetworkManager took mobile data down at each sleep | it does not hear of the sleep: a policy for the system bus in `kite-modem`. Wi-Fi alone is let go and taken up again, as it did, by a hook of systemd's: else a sleep in the middle of joining looks like a wrong password (its source) | `modem/files/dbus-sleep.conf`, `kite-wifi-sleep` | `modem/test/test_sleep_policy.py` (real dbus-daemon); `modem/test/inside.sh`: the real NetworkManager, ModemManager, daemon and driver, without and with it |
| Contacts from the SIM card | Contacts, Manage: read, shown, added after a tap. It only reads | `card.rs`, `kitecalls/simcard.py` | `contacts_on_the_sim_card`, `test_reading_a_sim_card`, and the page's own case |

**Why countdowns are no monotonic systemd timers** (the obvious way): they do count through a sleep, but a `daemon-reload` after one makes them late by it (seen: 70 s). BACKGROUND.md, "Sleep".

## Left, with its reason
- **Delivery reports, choice of the operator, cell broadcast, IPv6, a password in the S10's layout:** the table in MODEM.md, "Limits known today". Either nobody has written the message down, or trying it can cost calls or data.
- MMS, VoLTE: out.
- On the sign-in screen no key silences a call (Decline does): that screen may not speak to the owner's service, and one more door for it is not worth it for the hour after a restart.
- A reminder ("Remind me in 30 minutes") goes by the wall's clock, as it names an hour.
- A song outside the folders of Music cannot be chosen: move it there with Files.

## What it costs
- Mobile data that stays: a packet that comes while the phone sleeps wakes it, and it stays up for five seconds, as for a call: the driver has one wake-up source for both, and shorter could cost a call. Networks send little to a phone
  that asks for nothing, but how much here only the phone can tell (`wakeup_sources` after a night, with and without `nmcli connection down Mobile`). It saves a new connection at each check-in.
- A ringtone: 3 MB, twice when the home is encrypted. The page with songs reads the names of Music's files when it is opened. No new process, timer or poll; `kite-clock --clock-set` runs only when the clock is really set.

## Only the phone can tell
Whether this modem finds the SIM card's contacts without being told the folder; whether the data connection is alive after an hour of sleep (the network may have ended it; ModemManager then says so and NetworkManager connects
again); whether Wi-Fi is back after a sleep as fast as before (the hook costs two short programs a sleep); how a song sounds from this loudspeaker.

## Runs
| Workflow | Run | Shows |
|---|---|---|
| Modem link | 52010554866 | the real NetworkManager and ModemManager over the driver: without the policy mobile data goes as the phone falls asleep, with it packets go on; Wi-Fi (an access point in software) let go and back, once in the middle of joining, without a question for the password; the calls service on top |
| Modem daemon | 52010554835 | its tests, the SIM card's contacts among them; the package |
| Phone screens, all of it | 52034879854 | every screen, touch, typing, the apps' own cases. The sign-in's emergency pad changed after it: `shell-login-emergency` (three, 160 % too) and `--lock signin` on the laptop, green |
| KiteOS tests, Encryption, Updates | 52034882659, 52034885538, 52034873510 | after the merge of 2026.12.21 |
| Background apps | 52006987824 | the clock set under a running timer, by the real systemd; 52008379120: what `daemon-reload` does to a monotonic timer |
| Background apps, all of it | 52034876994 | red: "and then it sleeps again" before the sign-in. A fault of this branch (its own lock refused its own sleep), and an older one beside it; both mended in 9a35ca15 |
| Background apps, all of it, after that | 52039962461 | the session's tests and every sleep test green. First try red in the part with the gestures: the compositor once did not answer within two seconds, and three checks after it looked at the app that was left over; second try: green |
| Calls and texts | 52034873659; after the last change 52042653391 | the service, the clock, the parts, the sign-in |
| The laptop | | `tests/calls/test_sign_in.py` and all of `tests/life` after the last change: 103 passed |
