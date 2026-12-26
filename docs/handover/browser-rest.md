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
| The chain of a web app's notification | tested as one in the machine of `life.yml` with the real browser | `tests/life/vm/chat.py`, `test_web_chat` | itself |
| Which app opens what | 40 kinds asked of the image; files are opened as Files does it, archives in Files | `image/check-rootfs.sh`, `sheets.open_file` | the image's build |
| Adverts in films | YouTube's, by a script of our own of 30 lines; the lists bring no scripts, and why | `player.js`, BROWSER.md "Why the lists bring no scripts" | "films without adverts" (made-up answers) |
| Known fraud | a warning, by a list on the phone, 300 kB, no address sent | `fraud.py` | "known fraud", `test_kept.py` |
| The kit's page with `top` | KIT |
| Passwords | the one before was there already (the last six); the box of HTTP offers what is saved for the very host and asks to save | `sheets.password` | "sign-in box" |

## Found on the way
RUNS

## In others' areas, small
- **Shell** (`smooth`): action `share-text`, `ShareSheet(words=)`, `kite-share --text`. `kitemedia.share.text` looked for exactly that and uses it from now on, for Text Editor and Calculator too.
- **Calls** (`calls-rest`): `kite-messages "sms:?body=..."` without a number asks to whom, with the words; it did nothing.
- **Camera**: `--for`, for the phone only.
- **Kernel** (`kernel-rest`): `CONFIG_SECURITY`, `CONFIG_SECURITY_LANDLOCK`, `CONFIG_LSM="landlock"`.
- **Saved passwords** (`passwords-audit`): only `sheets.password`, `ui._on_password` and `engine.passed` (hosts whose wrong certificate was let pass); none of `vault.py`, `keeper.py`, `signin.py`, `signin.js`.
