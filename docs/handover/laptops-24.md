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
- The laptops' films of the compositor are not taken (`tests/film` is the phone's).
