# Hand-over: audit of calls, texts, contacts, SIM, alarms and the modem daemon (branch wip/audit-calls)

Independent audit, 25 December 2026, from main 50e7eddf. Nothing here has run on the phone. Method: [AUDITS.md](../AUDITS.md); behaviour: [MOBILE-CALLS.md](../MOBILE-CALLS.md),
[MODEM.md](../MODEM.md). Each finding was mended with a test, unless it says otherwise.

## Found and mended
**High**
| What | Consequence | Now |
|---|---|---|
| `kite-modemd` said "NO CARRIER" at the end of any call | the second caller hangs up and ModemManager takes the **first** call for ended: it goes on, unseen, and nobody can end it | only when no call is left |
| "End" before the modem had reported the call | ModemManager was told yes, nothing was ended, the other phone rang and was answered | it is ended as soon as the modem speaks of it |
| A call that needs over 2 s to begin (LTE to 2G) | ModemManager found it in no list and took it for ended, while it rang there | it is in the list from the dialling on |
| A second tap on "Call" while ModemManager prepared the first | two calls | one |
| Clock saved before it rang | full storage: **no alarm** | it rings; what changes stays in memory |
| Clock and calls put the loudness back without asking each other | a call that comes during an alarm rang with the music's loudness, or muted | they share a file that says who still rings |
| ModemManager's names of texts repeat after a restart of the phone | a new text was taken for an old one and **deleted**, or put into another conversation | the name holds the bus's own mark |
| Halves of long texts were kept for ever; 255 places | anybody could fill them: no text arrives any more | 20 at most, 3 days; the daemon drops the oldest piece before it refuses a text |
| `phone.db` damaged while it is in use | an exception before the ringing: silence | it rings, then the file is put aside and somebody is told |
| The place named for a link (`http://evil\@bank`, `evil#@bank`, look-alike letters, hidden characters) | the question said "Open bank?", the browser went elsewhere | read as a browser does |
| Calls went to any connected Bluetooth headset by themselves | that way has never carried a sound (`AUDIO.md`): a silent call | offered; used by itself once it was chosen in a call |
| "Decline and send a text" at 160 % text | one answer in sight, no Back | scrolls, Back always there |

**Medium**
- A declined call could ring once more; a waiting call only knocked after the first had ended; "is busy" was never said (ModemManager does not know).
- Another program that writes to `phone.db`, or is paused doing so, kept the phone silent for 10 s a time.
- An alarm in the hour that summer time skips never rang; a snooze systemd refuses was lost; one that cannot be read from its file did not ring, and was written over;
  the end of the service in a call left an alarm without sound.
- Ringing and alarms went only to a connected headset, which may lie in a bag.
- A contacts file that is opened took its names in unasked (a name decides whose call it seems to be); a photo in thousands of lines hung the import; character sets, line
  breaks inside values and PNG files that unpack to gigabytes.
- `tel:` links could put a network code (call diversion) on the keypad; an extension became part of the number ("ext. 12").
- MMS, WAP push and texts without words showed as empty texts.
- The PUK and its tries, hold and "Add call" were offered and could not work.
- The round button covered the end of Clock's alarms and Phone's recents: mended in the kit for every app, with a check at each page's end.

**Second round, over what the first had changed**
- High: `phone.db` with a whole first page and damage behind it: the service fell at every start (reminders were read unguarded), so nothing rang at all.
- Medium: a declined call with a text went on ringing when the text could not be kept; "Answer" in a notification failed with a damaged file; halves of texts were judged by a clock
  that may be wrong; the answers by text were still out of reach (measured before they were shown): the picture tests now find any button under the screen's edge that nothing scrolls to.

**Low:** the time of a call with a clock that is set meanwhile; the answer on a dirty sensor; words cut at 160 %; numbers shortened at their end; roles for the screen reader; the
sixth fall of the call's screen.

## Built
Hold, change, take back, a second call out, refuse, end one of two; the PUK; tries left; emergency calls as such; **help without a SIM card** past ModemManager
(`direct.py`, `emergency N` on the daemon's socket). Hold ran against the real ModemManager with a modem in software. Sources: `MODEM.md`.

## Not mended, and why
- Any program of the owner may dial, write and enter PINs over `org.kiteos.Calls1`: it could ask ModemManager as well. Flatpaks and web pages cannot.
- Before the first sign-in after a restart it rings, but nobody can answer: that is the sign-in screen's (shell).
- A countdown follows the clock: if the clock is set meanwhile, it ends early or late (systemd's timers by wall time; the other clock stops in sleep).
- A ringtone of one's own cannot be chosen yet; if `ringtone` names a file that cannot be played, the usual one rings.

## Only the phone can tell
Whether `SS_MANAGE_CALL` does here what it does on a Galaxy Tab S2 and A22, above all "end one of two" (the call's number may count from 1); the PUK's field order (**try once,
with a card that may be lost**); whether any network takes a call without a SIM card (**never try it**); whether the loudspeaker can ring while a headset is plugged in;
how long the modem says nothing after a number was dialled.

## Runs
All green. The last commit with code is 03132d53 (main 4dfa1d73 merged in); a run of an older commit is named where nothing it tests has changed since.

| Workflow | Run | Shows |
|---|---|---|
| Phone screens | 51749654505 (03132d53) | every screen without a finding, light, dark, 160 %, at the page's end; the keyboard |
| Phone apps | 51749654522 (03132d53) | the media apps and tools with the new check |
| KiteOS tests | 51749654484 (03132d53) | |
| Calls and texts | 51747698166 (70a64157) | the service, the clock, the parts, and the laptop's Clock |
| Background apps, by hand | 51747739996 (70a64157) | a call, a text and a timer while all apps are frozen |
| Modem link | 51745735415 (fad13fc0) | hold, change, take back, end one, "End, answer" through the real ModemManager |
| Modem daemon | 51737146484 (ff230651) | its own tests |

The kit's `clear_of` had a fault of its own, found by "Back closes only the keyboard" (medium): the strip for the round button was kept while the keyboard was up. Mended in 03132d53.

## Next
1. The main session reads and merges. In the kit: `window.py` (`clear_of`). In the picture tests: buttons under the screen's edge, and what lies under the round button at a page's end.
2. The shell: an answer on the sign-in screen; `Line.emergency_note` beside its emergency pad.
3. The phone: `MODEM.md` steps 8 and 9, then the 12 steps of `MOBILE-CALLS.md`.
