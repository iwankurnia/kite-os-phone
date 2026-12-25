# Hand-over: the independent audit of the browser (branch `wip/audit-browser`, 25 December 2026)

By an agent that had not written it: two rounds, the second over its own changes. Nothing of it has run on the phone. `docs/BROWSER.md` says how things are now.

## Found and mended
| | What | What it meant | Now |
|---|---|---|---|
| **high** | WebKitGTK 2.54 shares all of `~/.cache` with every page's process, for writing (it means the list of codecs and takes the folder above). Our "to read only" lay under it, and the test looked at that one | a page that had taken over its process could read the addresses of all visited pages and other sites' stored pages, and write what Music and Camera load as programs: out of the sandbox | WebKit is told of a place that does not exist; pages see the list of codecs, to read. The test tries to write |
| **high** | "Clear browsing data" for an hour (what stands there at first), a day or a week kept every cookie and said "Cleared" | who handed the phone on was still signed in everywhere | cookies of the sites used in that time go |
| **high** | A page with a `<video>` or `<audio>` looked through all of GStreamer's plug-ins before it drew a letter | the slow films; every page with a sound, too | three times faster, `BROWSER.md`; the reason was a path, `/lib` for `/usr/lib` |
| medium | Tapping a link to another site in a web app opened it in the browser's window, behind | nothing seemed to happen | the browser comes forward, Back and a sign-in window that closes itself lead home |
| medium | Tapping a site's notification opened an empty browser, not the chat | | its page, in its window, and the page hears of it |
| medium | After three files saved by hand from one page the fourth was refused ("this page sends one file after the other") | photos | a tap counts once |
| medium | Any typed address that could not be found was called "no secure connection", with the offer to open it without | wrong, and it teaches to pass warnings | "There is no site ...", "This network does not answer", "... takes too long" |
| medium | New lists asked for while others were being made: never answered. "Hide cookie questions" switched on in the first minute had no effect, Settings said "Looking" for ever; a full disk stopped the lists until the next start | | asked again when the first are done |
| medium | A download under 32 kB/s was stopped 10 s after one had left the browser: KiteOS did not know WebKit's name for unfinished files (`.wkdownload`) | large files over a slow network | known (`kitelife/activity.py`) |
| medium | Only one word or the whole paragraph could be copied | | two handles, `choose.py` |
| medium | A site could ask this phone's own ports and the devices of the house | marks that tell people apart, routers | refused, a part of the Shields |
| medium | A wrong certificate could be passed for a name under a site that forbids it | | not any more |
| medium | Across, the tabs had 100 px between title and button | | four in a row, "New tab" in the title row |
| low | What was deleted from the history, and closed tabs, stayed in the log beside the database | | gone at once |
| low | Meta's scripts under other paths; LinkedIn's, Branch's, CleverTap's | | `kite.txt` |
| low | An old complaint about a list stayed in Settings; Shields said "up" without any rules | | |
| low | At 160 % two of the menu's four buttons were cut off; the find field touched the bar's edge; a new tab was white in dark mode until its page came | | |

## What is left, and why
- **A password store.** Not a fault but the first thing one will miss. It needs a decision of the owner's: own store, or gnome-keyring's.
- A page that has taken over its process still reaches the microphone through the sound server, and the video devices. WebKitGTK has no switch for it. KiteOS could refuse recording to such clients in WirePlumber.
- The `~/.cache` fault stands in WebKitGTK's newest source, too. A report to its makers would help everybody; it is the owner's to send.
- A long chat stays a quarter slower than in Brave: not our rules (measured with and without), the engine.
- A tab's 105 MB: 8 to 10 are the things to hide, see `BROWSER.md`.

- **Tests on the laptop:** `engine`, `film`, `hiding`, `flash` and single pictures run there. `fields` and all pictures at once do not always: pictures the compositor of the test container keeps on the laptop's graphics chip fill the
  memory a test may have (90 to 2000 MB within seconds while a page loads, then it is killed). Main's browser before this audit does the same, side by side. On GitHub, where no chip is, all is green (run numbers below).

## What only the phone can tell
- Whether drawings (shaders) that each page's process now makes for itself cost time: before, they were kept in `~/.cache/mesa_shader_cache` by the same fault. Compare the first scroll of a new page with the second.
- Scrolling, films with the phone's decoder, what a tab costs with Panfrost (`tools/browser-bench/phone.py`), the handles under a real finger, the microphone.
- A chat's notification with KiteOS's shade, tapped while the browser is paused.

## Runs
Browser on GitHub: 51810181004, 51813913009, and over the merge with main the newest on this branch. Laptop: `browser engine` all good; `round`: everything green but one touch check that is open on main
("pulled down in one jump it goes too", good in the second run) and the Wi-Fi field of the first start, which failed only while main's new plug-ins ran with this branch's older shell (good after the merge).
