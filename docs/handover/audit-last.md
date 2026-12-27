# Hand-over: the round after the audit of 27 December 2026 (`wip/audit-last`)

By somebody who wrote none of it. What it looked at: the mends of [audit-new.md](audit-new.md), `enhance-2`, `slow`, and the pages and scripts between the owner and a broken phone. Rules: [../AUDITS.md](../AUDITS.md).
**Nothing of it has run on the phone.** Every finding was mended here; each test failed on main's code of 18:00 (9351dce7).

## Found
| | Where | What, and how to bring it about | Now | Test |
|---|---|---|---|---|
| **high** | The development image, the one for the first start | **No computer could get in over the cable, so no step with a 💻 of the first day could have been done.** NetworkManager leaves a USB gadget's adapter alone (Debian's `85-nm-unmanaged.rules`): the phone's end never had an address. And KiteOS's firewall, on by itself, dropped every connection there | a udev rule, and `firewall/doors.d`: a port a package needs, on the interface it brings and nowhere else | `modem/test/inside.sh` (real NetworkManager and udev, without and with the rule), `test-firewall.sh` (real nftables) |
| **high** | Notes, `sync.py` | Ended while its git worked (battery, short memory, "Force stop"), it left git's locks or half a merge behind: nothing was saved to git or sent any more, for good, and a phone has no terminal. 73 of 140 random moments did it. After a power cut git's objects and the files of a merge could be empty, and an empty page would have been committed and sent | what Notes itself had begun, and only that, is brought to its end; git writes to the disk before it gives a name; half-written files are fetched again | `test_notes_is_ended_while_git_works`, `test_what_git_had_half_written_is_not_kept`, `test_somebody_elses_lock_and_merge_stay` |
| **high** | Emergency calls from the lock and the sign-in | "End call" before the modem had made the call ended nothing: it was dialled all the same, with "Call ended" on the page and no button to end it. Pressed while it was dialled, the call for help went out a second time, past ModemManager | nothing is dialled after it | `test_ended_before_the_modem_was_ready` |
| medium | Joining Wi-Fi from a QR code | libnm's client was let go as soon as the network had been asked for: after 45 s a network that was joined "did not answer", and one with a wrong password stayed, to be tried for ever | held until it is over | `test_the_phone_hears_how_the_joining_went` |
| medium | `kitelife`, the new second before a pause | an app that got a reason to go on in just that second ("keep going", a download) was paused with it, and the phone stayed awake for an app that stood still | the pause is off | `test_a_reason_that_comes_as_it_is_about_to_be_paused` |
| medium | Calendar | with a full disk "said until" could not be written: the next reminder was not planned, and none came until the next start | said, and the next timer lies in memory | `test_a_full_disk_and_the_next_reminder` |
| medium | Calendar | one day of a row of whole days, moved to an hour and named by a time: deleting it ended the app. Days left out by their date (`EXDATE;VALUE=DATE`) in a row of hours stood there all the same. Found by the random attack on main, run 52097784500 | a day and a time in one row are brought to the row's kind | `test_a_day_named_by_its_date_...`, the file itself in `test_attacks.py` |
| medium | Notes, `window.py` | other paper, or a password, chosen while a pull's news was on its way: whole pages were written as they were here, the other computer's strokes gone | the pages are looked at, too | `test_strokes_that_a_pull_has_just_brought_...` |
| low | Notes | a password changed on the other computer was asked for twice, one question over the other | once | `test_a_password_changed_elsewhere_is_asked_for_once` |
| low | `kitelife`, `SetOpening` | two windows at once in one process: the first that was done ended the other's minute | counted | `test_two_windows_at_once` |
| low | An old phone's file | elements in one another, or one text of endless parts, filled the memory | bounded | `test_what_would_fill_the_memory` |
| low | Emergency information | a file that could not be read showed an empty page, and the first word written took its place | kept beside it | `test_one_that_cannot_be_read_is_kept` |

## The pages, read against the code
- **PREPARE-PHONE.md** did not say which of the two images to take, nor that the first start shows a recovery key once. "The folder of any KiteOS image" for the kernel alone: another image's kernel finds none of its drivers on the phone.
- **FIRST-DAY.md**: how the computer gets in (step 6); `kite-modem` is not switched on after steps 1 to 6 (step 11 of MODEM.md is), so there would have been no network after the first restart; sleep stays off until somebody lifts a file, which three pages said in three
  ways and none with a command. New: contacts from the SIM card and the old phone, one's own ringtone, emergency information and its call at the sign-in, words over the keys, calendar, mobile data and Wi-Fi through a sleep, QR codes, a backup, printing, weather. The steps have new numbers.
- **POWER.md** asked for ssh over Wi-Fi, where nothing listens, with the cable out.
- `flash.sh`, `backup.sh`, `common.sh`, `pack.sh`: every command in the pages was compared with them, and nothing was wrong. The folder now has every page a step leads to; `test-flash.sh` holds that.

## Tried, and nothing found
- Can an app stay awake for good, or be paused for good, by what `slow` added? `SetOpening` counts for a minute from the last time it is said; an app that says it for ever stays awake, as one that says `SetUnsaved` or holds a lock does: only a program without a sandbox can. `wanted` gives ten seconds, `asked` a minute.
- QR codes: 720,000 made-up ones: nothing but a link by http(s), a number without `*` or `#`, a contact or a text that is shown first. Nothing happens before a tap.
- Calendar: 97,000 made-up files in four time zones; 20,000 repeating events are planned in 2.4 s on the laptop.
- Notes: 300 strokes of two computers at once, with other paper meanwhile, twice; and 330 ends in the middle of git's work, 210 of them with the last code.
- Read: the keyboard's words, `kite-lock` and `kite-greeter`, `kite-wifi-sleep`, Files' engine and trash, photos for a page, Weather, `place.py`, `firstrun.py`, `_forward`.

## Is another round needed?
Yes, a small one, over what this one changed: `sync.py` (`_after_a_cut` deletes git's locks and restores files), `Caller` in `phoneshell/emergency.py`, `firewall/doors.d`, `ics.as_ours`. Three high findings after a round with eight say that the rule of
[../AUDITS.md](../AUDITS.md) is not met yet. Two of the three lay in places no round had tried for real (the cable, an end in the middle of git); they were not made by the mends of the round before, in which nothing high was found.

## Decided
- What a cut left is only touched when `.git/kite-notes-work` says that Notes was at work, and no git runs there. Somebody's own merge and lock stay.
- The day the calendar means when a time stands in a row of whole days: the date in the zone it is written in, or here for UTC.

## Left
- **From the image for the first start to the usual one** without erasing the phone is written nowhere: the kernel's messages, the rescue shell that opens by itself and `kite-device-phone-dev` stay until then. The likely way is `flash.sh kernel` with the usual image of the same
  commit and `sudo apt purge kite-device-phone-dev`; whether `kite-kernel` then knows what BOOT holds has to be tried in the image's test first (`tests/vm`, not this track's).

## Only the phone can tell
1. FIRST-DAY.md, step 6: that the cable's other end gets in. The adapter in the test is a made-up one that calls itself a gadget; the phone's USB port has never been a device.
2. "End call" at once, with the phone's own modem.

## Runs
| | |
|---|---|
| GitHub | Phone screens 52102746934, Phone apps 52102749889, Background apps 52102752985, Calls and texts 52102756660, KiteOS tests 52102759664, Modem link 52101124690 (the cable, without and with the rule), Image, development, `only=opens` 52102762753: green. After them only `sync.py`'s `_end_merge` was moved under the lock (Notes' tests, 124, green on the laptop) |
| Laptop, `round` | every step green but two. `lint`: two lines of this branch's own test, mended, green after it. `turns`, "normal-to-90: evenly": red with the same figures on `wip/services`, and nothing of the compositor is changed here. The film was looked at: the picture turns evenly; the measure takes the other of two pictures for one frame while they fade. `services` is at it |
| Laptop, beside it | `--lock-busy broken`: 9 of 9 |
| At rest, `--rest`, after the keyboard was up three times | compositor 101.6 MB, awake 2 times in half a minute; shell 82.7 MB, 2; keyboard 43.5 MB, 0; no processor time that is counted. The table of `audit-new.md` has 92.6 and 82.0, 80.3 and 77.2, 42.9 and 37.8: two rounds of tests ran beside this one, and nothing of these three was changed |
| New at rest | nothing: no process, no timer. A commit of Notes takes some 40 ms more (it waits for the disk), in its own thread |
| Not run | the whole image in QEMU; an image with this branch on a real computer's USB port |
