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

