# Hand-over: the rest of the browser (branch `wip/browser-rest`, 27 December 2026)

What the browser is and why: [BROWSER.md](../BROWSER.md), brought up to date with this. **Nothing of it has run on the phone.**

## The points, one by one
| Point | Now | Where | Test |
|---|---|---|---|
| Printing | a phone's sheet with the pages, printers of the house, or a PDF in Downloads | `printing.py` | `phone_test.py` "print": a real CUPS and `ippeveprinter`; the PDF's words by `pdftotext` |
| A photo straight from the camera | Camera, photos (by month) or files; Camera asks "Use this photo?" | `sheets.files`, `kitemedia/pick.py`, `kitemedia/camera.py`, `kite-camera --for` | "a photo for a page"; pictures `browser-photo-*`, `camera-for-photo` |
| Downloads after a restart | listed; cut off ones say so and can be tried again; no private ones | `downloads.py`, `store.py` | "downloads after a restart", `test_kept.py` |
| A private film's name on the lock screen | **was not so any more**: WebKit 2.54.6 tells the system nothing of a private session, with and without a name the page gives (`HTMLMediaElement::mediaSessionTitle`). A test holds it. The price: no Pause on the lock screen for a private tab | | `apart_test.py` |
| The shell's share sheet | `kite-share --text`, new in the shell: apps that take words, other browsers for a link, Copy | `phoneshell/share.py`, `usr/bin/kite-share` | "share", picture `shell-share-link` |
| Microphone, cameras | out of reach of a page that has taken over its process, unless somebody has said yes to that page | `shut.py`, `browser/sound`, `kite-web.c` | `apart_test.py` runs an intruder in the page's own process |
| A page with a film | the reason (GStreamer's list) was mended in the audit; now the list is there from the first second, and is made anew when the chip's decoder comes | `engine.media_right`, `DEBIAN/postinst`, `triggers` | `probe/film.py` (it had been broken: its server answered nothing) |
| The chain of a web app's notification | tested as one in the machine of `life.yml` with the real browser, and mended: **after a start no site knew any more that it may send notifications**, so a chat was silent until somebody allowed it anew | `tests/life/vm/chat.py`, `test_web_chat` | itself |
| Which app opens what | 40 kinds asked of the image; files are opened as Files does it, archives in Files | `image/check-rootfs.sh`, `sheets.open_file` | the image's build |
| Adverts in films | YouTube's, by a script of our own of 30 lines; the lists bring no scripts, and why | `player.js`, BROWSER.md "Why the lists bring no scripts" | "films without adverts" (made-up answers) |
| Known fraud | a warning, by a list on the phone, 300 kB, no address sent | `fraud.py` | "known fraud", `test_kept.py` |
| The kit's page with `top` | mended in the kit: a margin set while GTK lays out was forgotten, and the second asking found it "right" already | `kitemobile/window.py`, `_settle` | `does.py` "begins below that", picture `kit-top` |
| Passwords | the one before was there already (the last six); the box of HTTP offers what is saved for the very host and asks to save | `sheets.password` | "sign-in box" |

## Found on the way
| | What | Now |
|---|---|---|
| **high** | WebKit asks for the sites that may send notifications each time a process for pages begins (`initialize-notification-permissions`); nobody answered. `Notification.permission` was "default" after each start, and a page may ask again only after a tap | answered with all sites that may. (First with those of open tabs only; but WebKit keeps a process ready before anybody knows for which site, so whoever came from another page was "default" again.) One that was allowed after that process was made asks once more by itself, and we answer |
| medium (read, not seen) | An app opened from Downloads lived in the browser's scope: paused and ended with it | a scope of its own |
| medium | PipeWire's own rules cannot keep a sandboxed client from recording: its Pulse server believes what the client says of itself | our program between; `desktop-lessons/browser.md` |
| medium, only while it was built | a page's own Print button brought the page's process down when its pages were asked for inside the signal; a page's sound was no longer known as the browser's, so that KiteOS would have paused it | asked for a moment later; the true process number is told |
| **high** | A web app's window never had a name of its own: `gdk_wayland_window_set_application_id` does nothing before a window is shown (GTK 3.24, `is_realized_toplevel`), and it was called on "realize". For Task view, Start and "to the front" a web app was the browser | called after "map"; `app_test.py`, `test_web_chat` |
| **high**, only while it was built | the camera: WebKit looks for cameras from the page's process, through the portal, before it asks for permission. With pages told "no" at the portal no page would ever have had one | the portal's question comes to the browser (BROWSER.md, "Security"); `apart_test.py` with a real portal and PipeWire |
| **high** (older than this work) | no camera was found in a page's process that had looked for a microphone or a camera before: GStreamer's part for PipeWire says "started" when it could not connect, and is then not started with the way the portal gives | the part inside the process takes it out of that search (`kite-web.c`, `ready_for_camera`); worth a report to PipeWire and WebKit |
| medium | A notification that came during Do not disturb, or a quiet one, was "expired" for its sender at once. GApplication forgets it then, so a tap an hour later opened the app but not the conversation or the page (every app with `Gio.Notification`: Messages, web apps) | on a phone its sender hears the end only when it is read, cleared or taken back (`kiteshell/notify.py` `keep_alive`, only where `kitelife` is); `test_notify_reply.py` |
| medium | The box of HTTP compared the host only: a part of a page from another port of the same host was offered the password of the usual port | host and port, as saved passwords know it (`sheets._place_of_box`); "sign-in box" |
| medium | "X11" in our name for sites: YouTube, Facebook and others sent the pages for a computer | "Linux; aarch64" without it; asked with curl, all three then send the pages for a phone |
| low | `probe/film.py`, `hiding.py`, `flash.py` had measured nothing since the saved passwords came (their servers failed at each request) | mended |

## In others' areas, small
- **Shell** (`smooth`): action `share-text`, `ShareSheet(words=)`, `kite-share --text`. `kitemedia.share.text` looked for exactly that and uses it from now on, for Text Editor too.
- **Shell** (`smooth`), `Shell.show_app_of`: a tapped notification of the browser no longer brings the browser's own window forward first; the browser brings the window it is for, also a web app's.
- **Notifications** (`kiteshell/notify.py`, KiteOS's own file): `keep_alive` and `takes_answer`, only where apps are paused (a phone).
- **Shell** (`smooth`), `phoneshell/ask.py`: the portal's question about `org.kiteos.Browser.Pages` goes on to the browser, which asks with the site's name; anything but the camera is refused.
- **Calls** (`calls-rest`): `kite-messages "sms:?body=..."` without a number asks to whom, with the words; it did nothing.
- **Camera**: `--for`, for the phone only.
- **Kernel** (`kernel-rest`): `CONFIG_SECURITY`, `CONFIG_SECURITY_LANDLOCK`, `CONFIG_LSM="landlock"`.
- **Saved passwords** (`passwords-audit`): only `sheets.password`, `ui._on_password` and `engine.passed` (hosts whose wrong certificate was let pass); none of `vault.py`, `keeper.py`, `signin.py`, `signin.js`.

## Left, and why
- **YouTube's films have not been seen to play**: YouTube asks machines of a data centre to sign in ("not a bot"). What is seen there: its page for a phone comes, loads, and its player is told of no adverts with Shields up, of some with Shields
  down. Whether a film then runs: `tests/browser/probe/player.py` from a line at home, or the phone.
- YouTube's page for a computer ("Desktop site") falls with WebKitGTK 2.54.6 on the test machine, also without anything of ours in it (BROWSER.md, "Video and drawing").
- Scripts of the blockers' lists stay out, and with them adverts in films of other sites (BROWSER.md, "Why the lists bring no scripts").
- While one page films with somebody's consent, another page that has taken over its process can film as well: the portal and WirePlumber know only "the browser's pages".
- A page that opens the camera by itself as soon as it is there, before anybody has touched it, hears of none; a tap on its "try again" asks. (Fraud scripts look at the devices of everybody who comes by, in the same words to WebKit.)
- Frames of other sites inside a page share its process: WebKit's own gap, as before.

## Only the phone can tell
- That Landlock works in our kernel: a page's process says `the cameras are not shut away from this page` in the log when it does not.
- That a page sees the phone's own cameras (libcamera behind the portal), and how long the first look for them takes.
- A real printer on the Wi-Fi; the chip's film decoder, for which the list of codecs is made anew at the first start.
- What `kite-browser-sound` costs while a film plays (a copy of the sound; 1.2 MB of memory were measured here, no timer).

## Runs (GitHub, 27 December 2026)
| Run | What | |
|---|---|---|
| [52050099608](https://github.com/iwankurnia/kite-os-phone/actions/runs/52050099608) | the whole browser: engine, `apart`, `phone`, passwords, PIN, 71 pictures without a finding, the program, fields, the package | all good but one: `drag_test.py` waited for our old Share sheet |
| [52054083828](https://github.com/iwankurnia/kite-os-phone/actions/runs/52054083828) | that test, mended | good |
| [52050124942](https://github.com/iwankurnia/kite-os-phone/actions/runs/52050124942) | the chat as a web app, in the phone's own session | good |
| [52050106485](https://github.com/iwankurnia/kite-os-phone/actions/runs/52050106485), [52050112787](https://github.com/iwankurnia/kite-os-phone/actions/runs/52050112787), [52050119068](https://github.com/iwankurnia/kite-os-phone/actions/runs/52050119068) | phone screens, shell screens, KiteOS's tests | good |
| [52039646659](https://github.com/iwankurnia/kite-os-phone/actions/runs/52039646659), [52039652916](https://github.com/iwankurnia/kite-os-phone/actions/runs/52039652916), [52039659292](https://github.com/iwankurnia/kite-os-phone/actions/runs/52039659292) | phone apps, calls and texts, shell and motion | good |
| [52050180318](https://github.com/iwankurnia/kite-os-phone/actions/runs/52050180318) | the kernel, with Landlock | good |
| [52039633727](https://github.com/iwankurnia/kite-os-phone/actions/runs/52039633727) | the image, with the table of what opens what | the table, and all but one of the machine's checks: "the new PIN signs in" after a forgotten PIN gave up waiting for Home. Nothing here touches that; main's own run [52044970147](https://github.com/iwankurnia/kite-os-phone/actions/runs/52044970147) passed it and failed another. Started again: [52054132264](https://github.com/iwankurnia/kite-os-phone/actions/runs/52054132264), not awaited |
| [52007816425](https://github.com/iwankurnia/kite-os-phone/actions/runs/52007816425) | the measurements against Brave | BROWSER.md |
| [52055125290](https://github.com/iwankurnia/kite-os-phone/actions/runs/52055125290), [52055128229](https://github.com/iwankurnia/kite-os-phone/actions/runs/52055128229), [52056404860](https://github.com/iwankurnia/kite-os-phone/actions/runs/52056404860) | after main's media and shell came in: `phone` and pictures, phone apps, shell and motion | good |

On the laptop `tools/local round`: lint, unit, 305 screens, touch, typing, together, lock, PIN, does and soak good. `first`, `turns` and `deaf` red there: they ask for the shell's newest plug-ins, and the laptop's are from the day before
(`tools/local plugins`); on GitHub, with today's, they are good. What comes after soak (frame times, KiteOS's tests, the browser) was left out; GitHub had the last two.

A tab's memory: 50 tabs open, few loaded, 714 MB (722 on main before); at most 984 while it goes through them.

## Read these closely
- `kite-browser-sound` (`kiteos/src/browser/sound`): it stands between every page and the sound server, and reads what a page sends.
- `kite-web.c`, `wall_off` (Landlock in each thread) and `ready_for_camera` (GStreamer's functions by name).
- `phoneshell/ask.py`, `ask_browser`, and `shut.speaks_for`: how the browser finds out which page the portal asks for.
- `kiteshell/notify.py`, `keep_alive`: every app's notifications on a phone now stay open for their sender until they are read or cleared.
- `kitemobile/window.py`, `_settle`: every page of every app goes through it.
