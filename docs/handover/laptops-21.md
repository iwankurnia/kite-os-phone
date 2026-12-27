# Hand-over: KiteOS 2026.12.21 in our copy (`wip/laptops-21`), 27 December 2026

`kiteos/src` goes from 2026.12.18 to 2026.12.21 (kite-os c92c32da, `git subtree merge --squash`, as 92196a83). 661 files upstream, 590 of ours, 145 on both sides, 82 with conflicts:
each solved by reading both. Afterwards every name the phone's code takes from the laptops' was looked up by a script, and every method that a phone's page overrides compared with
what it was: that found six faults no conflict showed (Start's search, the microphone's meter, a VPN's row, a Bluetooth row, Video's message, and a copy's reserve given as an archive's password).

## One thing in place of two
| What | Now | Why it matters on the phone |
|---|---|---|
| Apps off mobile data | `kitefirewall/metered.py`, the laptops' form of ours; polkit `org.kiteos.firewall.metered` | the modem always counts there, by name and for a VPN over it, also with "Save mobile data" off: by the laptops' rule such an app would have come back to it. A Wi-Fi with "Save data here" counts too; the page says so |
| Text Editor's drafts | `kiteapps/drafts.py`; ours has gone | a crash of the shared part loses nothing on either. New in it: the cursor's place, and at closing the new draft is written before the old one goes (it went first) |
| An answer typed into a notification | `kiteshell.notify`'s own | a chat app that has ended is no longer said to have got it: the button goes, or the words stay with a line that says so. `x-kite-lasting` is for our calls and texts, whose service takes answers after a restart |
| 12 or 24 hours | `ui/kitetime.py` | followed at once in open apps |
| Logs that stay small | `kiteshell/logsize.py` | |
| Finishing an update after a power cut | `kite-system`'s service and `kite-finish-picture`, with our word for the start screen | **both packages had the file: dpkg would have refused the image.** After two starts that fail it is left to "Repair updates" |
| Seen by Bluetooth, microphone tried on a tap | the laptops' (they took ours) | |

## Kept apart, because both at once do harm
- **Wrong PINs.** The laptops' `kite-password-guard` counts in the same file as `kite-pin-guard`: one wrong PIN would have been two, and the wait the wrong one. PAM has one of
  them ("Conflicts:" in the phone's profile), and the other does nothing where ours is. `tools/local pin`: real PAM, also when another package is installed later.
- **ModemManager.** `kite-system` takes it out of the start now, for computers without a modem. On the phone that is: no calls. `kite-device-phone` puts it back, `check-rootfs.sh` looks.
- `kitelock/dark.py` (ours knows of calls and alarms), `kiteglide.py` (ours is `kitemobile/scroll.py`), `memorder.py` (kitelife sees to the memory): not on a phone.
- The way a film gets on the screen: `kiteapps/under.py` is the laptops', the phone's `kitemedia/under.py` is called "own" in the shared code.
- Wayfire's patches 20 and 23, and the laptops' films of the compositor (`tests/film` is the phone's), as before.
- Start is the laptops' new one, whole; ours for narrow screens was for the first image, before the phone had its own.

Not on the image, as before: Machines, Phone, Chromebook, Wi-Fi channels, Git Credential Manager, fix packages (`kiteos/build.sh`). New on it through Depends: `file`, `libheif-plugin-libde265`.
`PHONE_REVISION` is 4.


## Found by comparing with main, not by a red test
All 674 pictures and all words of the screens were laid beside main's (GitHub, runs 52004773873 and 51899961651). 26 pictures differed; four of them were faults:
| Fault | Mended in | Test, red on the pictures of before |
|---|---|---|
| High contrast was white in dark mode: the laptops force light, as GTK's theme has no dark side | `kitetheme.CONTRAST_HAS_DARK`, said by the kit | a screen in dark mode has to be dark (`checks.look`) |
| Region said no language and no format, Date and time no zone: the laptops write into the label inside a button now | `phonesettings/desktop.py`, `_words` | `says = WORDS` in a `.screen` file |
| Bluetooth, Notifications: the lines between rows began at the symbols: GTK says nothing of a row that is put in between | the kit's `Card.insert` | the grid's rule |

**Music did not get further than the song itself**: the laptops' one-second tick asks the window for its label with the time, which the phone's window has not: an exception at each start of a song, no small player and no
player page after the first time (run 52008712819). `kitemedia/music.py`, `_Pace`: it waits for the window's own paint, and draws nothing of its own.

**No calls: found by the image's check** (run 52004782516). `kite-device-phone` stands in for printer drivers that `kite-system` asks for, and asks for `kite-system`: a circle, in which dpkg set
`kite-system` up last, and that took ModemManager out of the start again. It now leaves it alone on a phone; `test-system.sh`.

## Mended on the way (some of it was for later on the list)
- **One journal for interrupted copies**: `kitefiles/journal.py`, ours has gone. Kept: a copy whose card is away is shown ("put it back in", `interrupted(away=True)`, `missing()`). What does not fit, a card that went
  and a stick that has not taken the last of it are the engine's words now, for Undo too; the phone's own storage keeps 200 MB free (`Job.leave`) and has a copy before "Copied" is said.
- A zip with a password asks for it; what was unpacked can be undone.
- **The hotspot with the modem's internet** (step 2 of the list): the plan and the phone's page had it; the tile in Quick settings did not. The first tap reads what the Wi-Fi chip can do, so the question ("this leaves your
  Wi-Fi") came later than the tap and nobody asked it: with Wi-Fi and mobile data on, the tile did nothing. Pictures: `set-hotspot-data`, `set-hotspot-ask`. Sharing itself, NetworkManager with a modem, needs the phone.
- The Network page says when updates and App Centre do not follow the proxy yet. Printing needs nothing: Share, Print asks for the printer; Notes goes there as a PDF.
- A question for the PIN (an administrator's) says how long to wait after wrong ones: it read the laptops' counts, and said "Trying again" every three seconds.
- A notification of a hundred lines was a card taller than the screen.
- `kite-update` looked at the room of `/var/cache`, not of its own folder there.
- An answer to a notification stays in the saved list only for who takes one after a restart (our calls and texts).
- App Centre's words for a wrong clock and for an update that is not signed yet.

## In others' areas, small
`phoneshell/noteshade.py`, `notes.py`, `apps.py`, `mover.py` (phoneshell); `kitecalls/notes.py` (one hint), `kiteclock/` (names of the shared clock) (calls); `kite-pin-guard` (root's count can be read) (lock); `tests/mobile/inside.py`,
`checks.py` (two rules). The compositor's plug-ins are 0.5.45 with the laptops' changes; the phone's own (`kite-mobile-*`) are untouched.

## For `media-rest`
The laptops' `kiteapps/place.py` came from our `kitemedia/place.py` and knows more: a JPEG with a second picture or a film behind it (it gives the first picture only: ours hands the rest on, with its place), and `unsure()` for the
kinds it does not look at (HEIC, AVIF, WebP, PNG, RAW). One of the two should go. Their Text Editor's drafts, `write_over` and the engine are the shared ones now.

## Only the phone can tell
The hotspot: that others get the modem's internet, and that the phone goes back to its Wi-Fi afterwards. A copy to a card that is taken out half-way and put back in. High contrast in the sun.

## Runs
GitHub, on this branch: Phone screens 52015853306, Phone apps 52015850087, KiteOS tests 52015857592, Shell screens 52015861533 (all at 2d5daa58); Background apps 52008709351, Shell and motion 52008755950, Encryption 52008723498,
Updates 52008716345 (44cb831b); Calls and texts 52008796263 (50196a8b); Motion 52004790265, Mobile data by app 52004785902. Image 52008700168: the root file system is made and passes its check, the test in QEMU was running when this was written.
Laptop: plug-ins, unit (278), lint, pin, together, touch (152 checks), typing (54). The other steps of the round (all screens, what controls do, soak, perf, kiteos) ran on GitHub, as five agents shared the laptop.
Browser 52015864675: everything passed but two pictures of white web pages, by the new rule for dark mode; allowed since, not run again.
"A file somebody sent is taken in" (contacts) was red once on GitHub (52010388107) and green before, after and alone on the laptop: not explained.

# Second part, 27 December, morning
- **KiteOS 2026.12.22** is in (`git subtree merge`): one change, the laptops' Start counts every app that is opened under Recent; the phone's own Start does that already. kite-shell 2.1.92, `KITEOS_TAG` v2026.12.22.
- **"A file somebody sent is taken in": a fault of the kit, not of the test.** The picture of that run shows the question over the whole screen, as a page. GTK names a window's parent when the window is made, and cannot name one that is
  not there yet; without a parent the compositor takes a sheet for a page. So any app that asks something at its start could get it wrong when the machine was busy (Contacts with a file). `Frame.when_seen`: a sheet waits for its window's first
  picture, at most 3 s. Tests: `gallery-sheet-first` forces the order; `checks.look` calls any sheet as high as the screen a fault. 120 repeats had not shown it (`does WORDS x40`, new; also by hand in `mobile.yml`).
- **iPhone photos (HEIC)**: tried with a made-up one, built as an iPhone's (`kiteos/src/tests/shell/heif/make.py`): found, upright. But GdkPixbuf's reader unpacks all 12 megapixels to say the size, and again for the thumbnail and the page.
  `kitefiles/heif.py` asks libheif for the size (from the head) and for the small picture the photo carries: 0.06 s and 36 MB in place of 1 s and 150 MB on the laptop, for each photo of a grid. Without a small picture it goes the long way.
  For the laptops too (`thumbs.info`, Preview).
- **Undo**: stays the button on the message, for what was just done. Thirty steps are for Ctrl+Z; a phone has no place for a list of them, and what is deleted lies in the trash. Mended: an Undo that was stopped half-way said "Undone".
- **Memory and rest after the laptops' 21** (GitHub, 52015853306 against main's 51899961651): each app +0.2 MB (Settings 79.9 MB in place of 79.7), first pictures the same within 4 ms, no page of 33 stays behind, nothing wakes at rest.
  `chip` on the laptop: within the limits.
- **Browser** once more: 52034809119, green.
- **Runs of the second part**: KiteOS tests 52038599040, Phone apps 52038605645, Shell screens 52038608766, Calls and texts 52038611752, Shell and motion 52038617783, Phone screens 52038602201, Browser 52038614778.
  Laptop: unit (279), lint, `kiteos shell`, `chip`, the sheet without and with the mend. The tests of HEIC photos need `tools/local setup` once more on the laptop (its picture of the tools lacks the reader); on GitHub they ran.
