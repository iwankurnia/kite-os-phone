# Hand-over: KiteOS 2026.12.24 in our copy (`wip/laptops-24`), 27 December 2026

`kiteos/src` goes from 2026.12.22 to 2026.12.24 (kite-os 9397b034, `git subtree merge`): 377 files upstream, 22 with conflicts, each read. Versions: kite-shell 2.1.94, kite-system 1.5.27, kite-storage 1.3.23,
kite-firewall 1.2.1, kite-notes 1.1.10, plug-ins 0.5.46, kite-wayfire 0.9.0-5+kite8.

## Decided in the merge
- **Wayfire's patches**: the laptops' new ones are 25 to 38, so ours 25 (IPC waits for slow readers) and 26 (only before the cursor) are **39** and **40** now. Older hand-overs still say 25 and 26.
- **Video**: subtitles were rebuilt upstream (words and pictures, read by our own code and not by playbin). The phone's page has the pictures' layer, a second label for signs at the top, the languages of a file in its list.
- **Preview** saves on a thread of its own and calls back; the phone's question about a photo another app changed, and "Keep the changes?", go with that. What is kept of a PDF has the form's fields too (JSON has no pairs as keys).
  A signed PDF, or one another app changed, is copied beside itself. Its forms cannot be filled in on the phone yet (second part).
- **Screenshot** saves off the main loop. **Region**: any of Debian's languages can be fetched; it is used after a restart, as nobody signs out of a phone.
- **PAM**: a fourth profile of the laptops, `kite-password-ask`, stays out where `kite-phone-guard` is ("Conflicts:").
- **Not on a phone**: `kite-farewell.service` (masked; `kite-picture-off` does it), Web Apps' window and what starts Brave (`kiteos/build.sh`; the module `kitewebapps` stays for `web-apps`).
- The laptops' films of the compositor stay theirs (`tests/film` is the phone's); `motion.yml`, job `laptops-ends`, fetches them from the release we are at and tries them on our compositor.
- **A hotel's Wi-Fi**: `services` had built it meanwhile and seen it with a real access point; its flow stays (`weblogin.py`, `phonesettings/internet.py`), the laptops' notification (`netsignin`) stays off the phone. What was missing is
  added: see below. One setting for NetworkManager's check, the laptops' `21-kite-connectivity.conf`.

## Found with the merge, and mended
| What | Where | Seen by |
|---|---|---|
| **Our sanitiser looked at Debian's Wayfire**, never at the one the phone runs | `motion.yml` | - |
| A hotel whose page moves on to `http://login...` ran into the browser's "https first" (only the first address was let through) | a window of its own, `kite-network-page` (nothing kept, no downloads, no camera) | `browser-network-page` |
| NetworkManager heard of the sign-in only at its next look, minutes later; and mobile data stayed off when somebody gave up and closed the page | asked after each page that has come (no timer); `internet.go_on` when the window closes | `test_shell_rules.py` |
| The shade did not say that a Wi-Fi wants a sign-in, nor offer it | `quickshade.py` | `shell-wifi-door` |
| **Dates were English everywhere on the phone**, whatever the region: "7 December" for "December 7" and "7. Dezember" | `kitedate` in 14 files; the reminder without GTK sets the locale itself | `test_dates.py` (one test starts each module as the phone does: `kitemobile` has to say where `kitedate` is) |
| Calculator's "." key where people write 1,5: the answer had a comma, and "1.125" typed with it was read as 1125 | `kitemedia/calc.py` `typed` | `test_dates.py` |
| A menu that ends before it has drawn could end a **laptop's** session (freed memory in `kite-place`, which a phone does not load; released laptops have it) | `kite-place.cpp` `drop_popup`; `desktop-lessons/laptops-24.md` | the laptops' `crowd`: red in 52117536319, through in 52118601022 |
| Files: formatting, checking and ejecting a drive ended in an exception at its last word (`window.say`) | `kitemedia/files/window.py` | `test_drives.py` |
| Pairing: a code that is no number was dropped, and the device waited for nothing (the laptops' Q1) | `quickshade.py` `ask` | read |
| Backup's list of what was left out scrolled inside the page, and said "external disk" | `pages/backup.py` | `set-backup-left`, `set-backup-left-all` |
| Screenshot had no clock (it is made with the recording's page) | `kitemedia/screenshot.py` | `shot-*` |
| An edited photo could not be saved (`keepinfo` took a function from a file of ours that has none) | `kiteapps/keepinfo.py` | `preview-*` |
| Notifications: names of apps, networks and callers were taken for markup | ring, shade, low battery, calls, browser | tests of the shell |
| Pages from right to left could not be tested any more (.24 keeps KiteOS's English windows left to right in every language) | `tests/mobile/probe.py` | the `rtl` pictures |

## The laptops' two audits, held against our own code (`docs/lessons/audit-22*`, `24*`)
- **An account without administrator rights could take over the computer (S1)**: `kite-storage`, which the phone has too (apps on the memory card). It came with the merge; their `test-storage-owner.sh` belongs to it. None of the phone's own programs
  that run as root takes a path in somebody's home.
- In shared code, so mended by the merge: S2 to S10, G1 (Files' own accessible objects: the phone's lists have none), K1, J1, B1, L1, U1, U2, A1, V1; the subtitles' 1 to 18 (the phone's Video uses the same readers); of the PDF findings 1 to 4 (a full
  disk, a file renamed or changed meanwhile, an export over the opened file).
- Was in ours too: S4 (markup), Q1, K1 (Backup's list), L1 (dates): above.
- Not on the phone: Machines, Cast's page, Files' drag and drop, the wake switches, the sign-in window in Brave (S3, S5, S6: ours opens on a tap only, downloads nothing, keeps nothing).

## "The compositor died once" (`services.md`): which of the new patches could explain it
The moment was the first sheet with a field, and the first keyboard, after a sign-in: an app's window that is new, a field that asks for the keyboard, an input method that begins. No trace, so this is an order by how well each fits, not a proof.
1. **26** (the plug-in of the input method, always loaded): it kept a surface that has the keyboard after that surface was freed, and used a context the input method had already taken away. The next program that makes its text input reads it. The
   place is right and so is "only once". What its text names as the way there (an X11 window that is resized, an unplugged screen) a phone hardly has; the input method's own context it has at each first keyboard.
2. **27**: a window was told its size, place or decoration before its first commit; a program that answers, draws and hides again meets an assertion of wlroots', which ends the session. A sheet is such a window, and `services`' own change
   (`geometry_changed`) asks apps again at that very time.
3. **34**: what is told of a touch takes itself away over it (a card that closes when it is tapped), and the rest of the call reads freed memory.
4. Little: 25 (who gets the keyboard; no crash), 28, 31, 32, 37, 38 (X11, a second screen, films), 29 (a panel without room: only with a turned screen), 30 (a request over IPC with a wrong value: the shell sends none, but an exception did end the session), 36 (the lock screen's program,
   not the compositor). `kite-place`'s fault, found here, cannot be it: a phone does not load it.

The fifteen ways of the laptops' `ends.py`, and their crowd, were tried on our compositor under the address sanitiser and hold; so do our own films, for the first time on KiteOS's Wayfire (job `sanitiser`). 33 leaves a record of any other from now on.

## PDF forms and signatures: what it would take
Not small, so not done. Reading, saving and drawing the fields is shared already (`pdfform.py`, `signatures.py`; what is filled in on a laptop is shown). The rest is made for a mouse and a keyboard (`formview.py` 1,191 lines, `signing.py` 371):
1. live fields over the phone's page, which pans and zooms under the finger: a tap on a field zooms to it and brings it over the keyboard; "Previous" and "Next" over the keys; choices as a sheet (about 300 lines beside `formview.Layer`, which would have to be parted into what it knows and how it is touched);
2. a mark (words, date, tick, signature) moved and sized by finger, with a handle of 48 (about 150);
3. making a signature: a sheet with a pad across the whole width, turned if need be, from a photo, or typed (about 200);
4. the notices about signed files in a phone's words, and some twenty pictures.
Until then the phone says nothing wrong: a form is shown, a signed PDF is copied beside itself before it is changed.

## Compared with main
1,195 pictures and the words of every screen of `mobile`, `media` and `shell` against main's: none missing. What differs is meant (Region: "First day of the week") or was still moving (Notes' scroll, the password card, Terminal). The Screenshot app was red
in the first round and is mended.

## Runs
| | |
|---|---|
| Image, whole test in QEMU, all of Wayfire's patches in one package | 52115415115, green |
| Motion: films, `sanitiser` on our own Wayfire, `laptops-ends` | 52120125098, green |
| KiteOS's own tests | 52120121715, green |
| Phone screens / Phone apps / Shell screens / Browser | 52117683641 / 52120128637 / 52115418551 / 52117676628, green |

## Only the phone can tell
- A real hotel: whether its page comes, whether what it asks (a text message, a voucher) can be filled in, and that mobile data comes back by itself.
- Whether the network of the SIM card takes mobile data away and gives it again as quickly as the modem in software.
