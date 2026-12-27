# Calendar

`kite-calendar`, in the package kite-mobile. A month with its days, what comes, reminders, calendar files, Indonesia's holidays, birthdays. **Nothing here has run on the phone.**

| Part (`kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/kiteplan`) | |
|---|---|
| `ics.py` | reads and writes `.ics` (RFC 5545). What it does not know stays in the file as it was. Repeats by day, week, month, year, with all of BYDAY, BYMONTHDAY, BYMONTH, BYSETPOS, COUNT, UNTIL, EXDATE, RDATE and changed single days |
| `store.py` | which files, holidays, birthdays, search |
| `remind.py` | the next reminder, the line on Home. No GTK |
| `month.py`, `app.py` | the screens |

## Where things are
| | |
|---|---|
| `~/.local/share/kite/calendar/*.ics` | one file, one calendar; `mine.ics` is this phone's own. A sync to come, or a person, may put others beside it. Backups have them |
| `~/.config/kite/calendar.json` | holidays, joint leave, birthdays on or off; the usual reminder |
| `/usr/share/kite/mobile/holidays/ID.json` | the holidays of the ministers' decree, and joint leave ("cuti bersama"). **The next year's come out each September: add them then**, with "until" |
| `~/.cache/kite/glance/event.json` | the line on Home for two weeks ahead |
| `~/.config/systemd/user/kite-clock-calendar.timer` | the next reminder |

## Reminders
One systemd timer for the next one, no process. It is called like Clock's, because kite-powerd looks for `kite-clock-*` to set the clock chip and to keep the phone up until such a
service has ended (BACKGROUND.md). What it starts says all that is due as a notification with the sound of a text (silent mode and Do not disturb count), sets the timer to the one after and ends.
**The timer is set anew** at each start (`kite-clock-restore.service`), when the clock is set and when the time zone changes (`kitelife`): lost once, no reminder would ever come again. A reminder that nobody showed (the shell was not
there yet) is tried again after two minutes, without waking the phone. Several at one time have one sound.
Persistent: what passed while the phone was off is said at the next start, once, if the event is not over. If systemd may not set the clock chip, the timer stands without it.

**Cost:** nothing between reminders. For each one the phone is awake as for an alarm: some seconds. Without any reminder in two weeks the timer goes off once in 13 days, without waking the phone, to
write the next two weeks of Home's line. Calendar itself: 57 MB while it is open and 10 ms of processor time in ten seconds of rest (laptop, `--apps`), as the other apps.

## What was decided
- **Holidays are on by themselves in Indonesia** (the region or the time zone says so), red as on a wall calendar, Sundays too. Joint leave has a switch of its own: many offices do not follow it.
- "Only this day" takes the day out of the row and makes an event of its own of it. Simple files, and every other calendar reads them.
- Undo everywhere; a file is written beside the old one and flushed first. A file that cannot be read is never written over, but put aside.
- **A stranger's file** can neither stop the app nor the reminders: years from 1000 to 9000, ten reminders for an event, 20,000 events and 20 MB a file; an event that cannot be worked out is left out by itself.
  A zone with a name of its own is read from the file (VTIMEZONE).
- **News of one day of a row** (Outlook and Google send only that day) change that day, or take it out; the row stays.
- An edit finds its event as it is then: what a sync, an invitation or an Undo changed meanwhile stays, and an event that was deleted meanwhile is added anew with what was written.
- An invitation is taken into the calendar; the answer to who sent it goes by the mail it came with. KiteOS has no mail app.
- No calendar in the cloud yet (ENHANCE.md).

## Tests
`tests/mobile/test_calendar.py` (repeats against the RFC's own examples, other people's files, summer time, broken files, the timer, the line), `tests/mobile/screens/cal-*.screen` with made-up events
(`data/agenda.py`), `tests/mobile/does_apps.py` (an event by touch, then its file).

## Only the phone can tell
That it wakes for a reminder at the right minute, sounds, and sleeps again; the month under a finger at 60 pictures a second.
