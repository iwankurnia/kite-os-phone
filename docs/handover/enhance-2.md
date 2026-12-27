# Hand-over: the next three from the list (branch `wip/enhance-2`, 27 December 2026)

The list and its reasons: [../ENHANCE.md](../ENHANCE.md). **Nothing has run on the phone.**

| | What | Read |
|---|---|---|
| 1 | Emergency information on the lock screen, in the power menu, in Phone and at the sign-in after a restart; its people called with one tap | [../MOBILE-CALLS.md](../MOBILE-CALLS.md), "Emergency information"; [../ENCRYPTION.md](../ENCRYPTION.md), "What stays in the clear" |
| 2 | Texts and the list of calls from an old Android phone, and a page with the steps | the same, "From an old Android phone" |
| 3 | QR codes in Camera and in a photo; one's Wi-Fi and a contact as a code | [../MOBILE-APPS.md](../MOBILE-APPS.md), "QR codes" |
| 4 | Two open points of `enhance`: words on a screen that lies on its side; the browser tells the keyboard about fields for account names | [../MOBILE-KIT.md](../MOBILE-KIT.md), "Words" |

Nothing else of the list was begun, and why: ENHANCE.md, the end of "Built".

## Read closely
- `phoneshell/emergency.py`: `Caller.call` was taken apart. An emergency number still goes past ModemManager when that does not take it; `call_person` never does. `test_help.py` holds both.
- `user@.service.d/kite-alarm-door.conf` makes a second folder, `/var/lib/kite/help/UID`. It is there from the next start of the owner's services on; until then the page says so.
- `kitecalls/oldphone.py`: a stranger's file. The part that cuts pictures out before the reader of XML is tested with pieces of every size from 1 to 59 bytes.
- `signin.js` says two things more (that a name field has the focus is `field`, which was there; `plain` is new). Neither gives the page anything.

## Where others are touched
| What | Whose |
|---|---|
| `phoneshell/emergency.py`, `phonelock/screen.py` (one call) | the shell |
| `kitemedia/camera.py`, `preview.py`; `kite-camera` (a picture before the test camera, `KITE_CAMERA_TEST_PICTURE`) | media |
| `kitebrowser/ime.py`, `signin.py`, `signin.js` | the browser |
| `kitemobile/keyboard.py`, `keymodel.py` | the kit |
| `phonesettings/pages/security.py`, `backup.py`, `network.py` | Settings |
| `tests/vm/encryption.py`: the copy is read by the sign-in's account with the home shut, and by nobody else | the image |
| `kiteos/src/tests/calls/standin.py`: a call's `StateChanged`, as ModemManager sends it | the tests |

## Decided
- **What a helper sees comes before the numbers** on the lock's emergency page, as one row: a person who finds somebody reads from the top. At the sign-in it is a button over the digits, gone as soon as a number is typed.
- **No question before a call to one of the people**: "one tap", and three taps lead there (the PIN's page, Emergency call, Emergency information).
- **The page is written in Contacts**, where the people are; Settings leads to it.
- **Undo for an import** instead of a second question; pictures and group texts stay behind, since Messages can show neither.
- **ZXing, not zbar**; a look at every photo in Preview would cost for nothing, so it is asked for.
- **A payment code is words**: this phone has no bank's app, and a name in a code proves nothing.

## Runs
| | What | Result |
|---|---|---|
| Laptop | unit tests; the calls service with everything new | 473 passed; 221 passed |
| Laptop | KiteOS's shell tests | 4,334 passed, after two symbols got their 20 px form (GitHub had found that) |
| Laptop | every new page, light, dark, 160 % | 0 findings, each looked at |
| Laptop | browser: engine, fields, 211 checks of saved passwords | green |
| GitHub | Phone screens 52069677631 (all), Browser 52069686734 | green |
| GitHub | KiteOS tests 52073648434, Calls and texts 52073645868, Phone apps 52073643052 | green |
| GitHub | Phone screens 52073651073 | one red: "a code in a photo". It was right: see below; mended after it |
| GitHub | Image 52069695953 | all but one check. The two new ones pass in the real system: the copy is there (2750, 640, the person and `_greetd`), and with the home shut `_greetd` reads it and `nobody` does not. Red: "and the new PIN signs in", the one of OPEN.md: its
picture shows the page still at "One moment…" when the test types the PIN. `wip/slow` has the mending |
| Laptop, last code | unit 473; 236 screens (all of Contacts, Phone, Messages, calls, lock and sign-in, Settings, Camera, Preview, keyboard, Calendar, Clock, Weather, Text); touch 156 checks; together; PIN | 0 findings, green |
| Laptop, last code | touch cases ("does") | 219 ok; "an accent of one's own" red once under load, ok alone and on GitHub |
| Laptop, last code | typing | 66 checks, 0 failed with this branch's plug-ins. Four failed with main's of the day before, which lack patch 26: `tools/local plugins` first in a new checkout |
| GitHub, after the merge of the audit (`audit-new`) | Phone screens 52088051534 (the last code), Phone apps 52086604947, Calls and texts 52086608391, Browser 52086611958, KiteOS tests 52086615845 | green |
| Laptop, after that merge | unit 522, typing 66 of 66, the keyboard's pictures, the browser's fields | green |
| Laptop, after that merge | the browser's passwords, whole, twice, with other sessions' tests beside it | a red one each time, never the same: "no picture is kept of a page on which it can be read" once; "Save saves it" and "the same once more is not asked about" once (the password was there when the line was printed, a moment after it was compared). Both sections alone three times: 30 of 30 each; green on GitHub. Taken for the test's short waits on a loaded laptop, not proven |
| Laptop | not run: soak, perf, chip, `slow`, films | nothing here moves differently |

## Found on the way
- **Preview's "Read a QR code in it" had never worked** (a name that was not imported, then the last row of GdkPixbuf's data, which is shorter than ZXing wants), and the touch case said "ok": the tests' step `see WORDS` only scrolled to the words
  and did not mind when they were not there. It minds now; the seven older cases that use it passed.
- A page that is hidden inside another comes back with the next `show_all`: the emergency page takes its list out instead of hiding it.

## Only the phone can tell
1. At the sign-in, with the home shut: call one of the people (somebody who knows). Is there sound both ways, does "End call" end it, and is the call in the log after the sign-in?
2. A file that the app itself has written: count its texts and calls against what is said here; how long 10,000 texts take.
3. QR codes through the lens: near, far, on a screen, in poor light; whether the picture still moves evenly while it looks; what a look costs (`top -H`, the thread `qr`).
4. A network with WPA3 from a code; a code of ours read by an Android phone and an iPhone.
