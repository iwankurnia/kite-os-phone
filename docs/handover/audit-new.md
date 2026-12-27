# Hand-over: an audit of everything merged on 27 December 2026 (`wip/audit-new`)

By somebody who wrote none of it, in two rounds. Rules: [../AUDITS.md](../AUDITS.md). **Nothing of it has run on the phone.** Every finding was mended here. The tests named were run against main's code of before (73ce4648): each failed there, or hung; a few of them only because they call what is new, and there the fault was read.

## First round
| | Where | What, and how to bring it about | Now | Test |
|---|---|---|---|---|
| **high** | Calendar | Outlook and Google send news of one day of a row as that day alone. Taking it in deleted the whole row and left the day; "called off" for one day took all | the day is changed, or left out | `test_news_of_one_day_leaves_the_row_alone` |
| **high** | Calendar | one event with a year like 9999, or a reminder "99999999999 weeks before", in any file: the app did not open any more, and no reminder of any event came | the years 1000 to 9000; each event is worked out by itself | `test_no_file_of_a_stranger_stops_the_calendar` (21 such files, alone and together) |
| **high** | Calendar | the timer of the next reminder is set by the one before. A power cut in between, two that plan at once, a reminder that passes while the timer is set, a clock set back, another time zone: no reminder came until somebody opened Calendar. CALENDAR.md said it was set at the sign-in; nobody did | set at each start, at a set clock and a new zone; one at a time; never in the past | `test_the_timer_is_set_at_each_start`, `..._passes_while_the_timer_is_set` |
| **high** | Calendar | a clock that once stood in 2030 (an empty battery, a wrong hand): what was "said until 2030" stayed silent until then | said anew | `test_a_clock_that_went_ahead_...` |
| **high** | Notes, `_write_aside` | a pull that came in between the look at a page and the new file in its place (now as long as the disk takes, each second while one writes) was written over: the other computer's strokes; with `notebook.json` its new pages, **and the password it had put on, without which nobody opens what it encrypted** | `notebook.json` is looked at before, both once more in the last moment; merged and written again | three tests in `test_saving.py` |
| **high** | `kite-lock`, `kite-greeter` | a fault in the phone's page that comes each time (it reads notifications, weather, pictures): five tries, then the phone stayed open; or black and shut with nothing to open it, until a restart; at the sign-in for good | after two faults the laptops' page: plain, but it locks and opens; the sign-in after one; the movement to the PIN's page is no reason not to show it | `--lock-busy broken`, `test_a_lock_screen_that_always_fails_...` |
| **high** | Photos to a web page | "Choose from photos" gave a page the photo with the place it was taken, to a few metres, without a word. Share asks | the same question | `phone_test.py`, "a photo for a page" |
| medium | Keyboard | in a private tab the pictures (emoji) used were kept; and with a busy compositor (it is waited for two seconds) the whole field was a usual one | nothing is kept; what counts is when the field got the focus | `test_a_private_tab_whose_compositor_is_slow` |
| medium | Keyboard | on a busy compositor a password field counted as one for words until it said what it was | letters only until somebody has said it | `test_a_field_nobody_knows_yet` |
| medium | Keyboard | words typed once lay on the disk, though the documents said twice: a password a page shows, pieces of licence keys and addresses | twice, whole words only; on a page nothing after its password field | `test_what_was_typed_once_...`, `test_a_piece_of_something_else_...` |
| medium | Keyboard | a tap moves the cursor, the app is busy, the space comes: letters were taken away at the new place | nothing is taken away until the app has said where the cursor is | `test_a_finger_has_moved_the_cursor` |
| medium | Calendar | an edit of an event that had been read anew meanwhile (a sync, an invitation, Undo) said "Saved" and went nowhere | it finds the event as it is now | `test_an_event_that_was_read_anew_...` |
| medium | Calendar | a file that could not be opened for a moment counted as damaged, was put aside, and an empty calendar took its place | nothing is saved over it, it is read the next time | `test_a_file_that_cannot_be_opened_just_now_...` |
| medium | Calendar | a reminder at the first second after a start had nobody to show it, and was gone | waits for the shell, then tries again | `test_a_reminder_nobody_showed_...` |
| medium | Calendar | files with thousands of days that never come, or an alarm for each minute: minutes of work, a phone that wakes each minute | bounded | `test_a_thousand_days_that_never_come`, `test_an_alarm_for_each_minute_...` |
| medium | Calendar | a zone of the file's own ("Customized Time Zone") counted as the phone's: the wrong hour | read from the file | `test_a_file_with_a_zone_of_its_own` |
| medium | `kite-wifi-sleep` | a sleep broken off between its halves left Wi-Fi let go for ever; a network its owner had left was joined again after the next sleep | taken up after the next one; left alone | `test_wifi_sleep.py`, and with the real NetworkManager in `inside.sh` |
| medium | Weather | an answer with numbers no weather has was kept, and the app did not open any more; one that drips held the phone awake without end; a redirection could send the place without encryption | refused, 45 s in all, encryption only | `test_no_answer_stops_the_app` and three more |
| medium | `kiteapps/place.py` | places that stayed in, and nobody was told: behind a PNG or WebP, Samsung's film behind a HEIC, `exif:GPSLatitude` as a PNG's text, signed notes (C2PA), XMP of two bytes a letter, Apple's place in another form, a HEIC's parts inside others | taken out, or told that it cannot be | `test_places_where_nobody_looked` |
| medium | `kitefiles/engine.py` | a drive that goes can say "that was all" in the middle: half a file counted, and a move deleted the source | compared with the source's size | `test_a_drive_that_says_the_end_too_early_...` |
| medium | Screen recording | a piece that could not be read just then was deleted as unplayable | kept | `test_apps_screenrec.py` |
| medium | Locked PDF | its kept changes were thrown away when the key could not be made at once (no memory), or put into another PDF opened meanwhile | they stay | read, not tried |
| low | `kite-browser-sound` | a page could say it was another program, by a line after the end of its list or on the stream itself; KiteOS pauses apps by that number | only our word counts | Rust test `nobody_says_who_a_stream_is_but_us` |
| low | Two people | an alarm time of the other's that was over woke the phone two seconds after each time it slept | ignored | `test_two_people_and_one_clock_chip` |
| low | others | photos taken for a page lay in the cache until something was shared again; a download that was all there when the browser was killed counted as cut off; restoring from the trash to another drive; notes of interrupted copies thrown away when they could not be opened; a reminder's place could hold a link; U+2028 in an event cut the rest off; App Centre's password box did not say what it was | mended | most with a test |

## Second round, over the mends and what the first look missed
- **Medium:** the lock screen's weather was asked for once, as it locked: in the morning it said last evening's rain. Now with the clock's minute, only while the screen is lit.
- **Medium:** a password field with "Show" is one for words (above, "on a page").
- **High:** strokes gone although both sides merge. Git looks whether a page is as it was committed, runs our merge program for a moment, and then puts the result in its place, whatever Notes saved there meanwhile; at the next save the stroke
  counted as deleted by the other computer. Found by two computers writing at once with real git (`test_storm.py`: 14 of 80 strokes gone; none of 500 now). Git's merge and Notes' new names take turns (`sync.Files`, a lock beside git's own), and what was
  saved since the last commit is committed before the merge, which git refused until now while somebody wrote.
- **Medium, partly mine:** the keyboard and an app that is seconds late. My first mend for a tap was not enough: news of before the tap came after it, and letters went at the wrong place. An app and a pair of thumbs made up at random
  (`test_attacks.py`) found five ways to it, one after the other. After a tap the news of before is known as such; when the app says something nobody expected, nothing is taken away until it has agreed twice. Some three thousand more of them found nothing.
- **Medium:** places again: 1,500 pictures put together at random found four more ways for one to stay (a PNG's or WebP's behind another picture, Exif under another part's mark, words behind a JPEG that are in no known form, a JPEG without parts).
- **Low:** the Wi-Fi hook, killed between "let go" and writing that down: let go for ever. Written down first now.
- **Low:** a full disk left half a file of words or weather behind at each try; a fault of any other kind in Notes' writing thread would have counted as saved.
- Tried by the thousand and found nothing more: strangers' calendars made up from the standard's own words, with parts broken (read, written, read again, changed, deleted: the same days each time); broken weather; the power gone (kill -9) at every step of a new
  event, a reminder, a saved page, a password put on and changed; ten planners at once; no room on the disk; 20,000 rounds of nonsense to the sound's guard in pieces of any size.
- **Low, mine:** `place.py` called a text about GPS a photo; the reminder's timer would have been written into the waiting home before the first sign-in; a shadowed name in a test.

## Read, and nothing found
Wayfire's patches 25 and 26; the rehearsal; `covered.py`; the D-Bus policy; own ringtones (a clear copy of what rings, under figures, for its owner only, as ENCRYPTION.md says) and `kite-waiting`; the SIM card's reader; the fraud list; downloads'
list; the HTTP box; YouTube's script; Landlock's wall; the camera's question; `journal.py` and Undo beyond the rows above (killed at every step already by `test_files_journal.py`); `sealed.py`.

## At rest, against main of 26 December (1d599b9b)
`tools/local run OUT --rest`, new: the compositor, the shell and the keyboard, on the laptop's graphics chip, half a minute each.

| After the keyboard was up three times | 26 December | now, two runs |
|---|---|---|
| Compositor | 80.6 MB, awake 2 times | 92.6 and 82.0 MB, 0 times |
| Shell | 78.8 MB, 2 | 80.3 and 77.2 MB, 0 |
| Keyboard | 39.6 MB, 0 | 42.9 and 37.8 MB, 0 |

The figures count shared pages by how many share them, so what else runs on the laptop moves them by more than what changed: no difference can be shown. Processor time in that half minute: below what is counted (10 ms), for all of them, before and now. Nothing new stays resident but `kite-browser-sound` while the browser runs (1.3 MB, no timer; its author's figure). Calendar and Weather have no process;
a start of the phone and a set clock cost one short Python program each more (the calendar's timer), and `kitelife` one watch on `/etc`.

## Left, with the reason
- **Reminders between a restart and the first sign-in** do not come until it: the calendar is in the encrypted home, and its titles are nobody's business outside. Alarms do ring then.
- A merge somebody makes by hand in a terminal, while Notes is open, takes no turns with it: only Notes' own does.
- A recording's join is not compared in length with its pieces: a quiet screen's transport stream is mostly filling, so sizes say nothing.
- A server that lists fraud wrongly can stop a site until "Open all the same": as before.

## Only the phone can tell
1. Calendar: a reminder in two minutes, then the phone off and on again; it still comes.
2. Set another time zone: the line on Home follows.
3. Wi-Fi after ten sleeps, one of them broken off by the power button at once; and a network that was left stays left.

## Runs
| | |
|---|---|
| GitHub, the last code | KiteOS tests 52081301997, Modem link 52081304857 (a network that was left stays left, real NetworkManager), Phone screens 52079103254, Phone apps 52079106245: green. Browser 52083476246, Shell and motion 52083479271: green, too |
| GitHub, first round | Background apps 52069676582, Calls and texts 52069679225: green, and nothing of theirs changed since |
| Red on the way | Phone screens 52069669938: "Its reminder has a timer" fails in the last quarter of each hour, since `enhance`: the proposed event's reminder had passed. Mended in the app: an hour whose reminder still comes. `app-chooser-rtl`: the connection to the program was reset; cause not seen, green in the next two runs and on the laptop. Browser 52079094789, 52081299079 and Shell and motion 52069682202: this audit's own tests. Shell and motion 52079109276: a cut-off listener "costs nothing" was 8 MB with a limit below 8; malloc keeps it once in some runs, and the test now asks whether it grows with four more |
| Laptop | unit 460, KiteOS's shell tests 4,336, notes with the storm (500 strokes once), `life`, typing in six toolkits 66 of 66, `--lock-busy quick`, pictures with "lock" in the name, the browser's `engine` and `phone` |
| Not run | the whole `round` in one go (four agents shared the laptop), the image in QEMU |
