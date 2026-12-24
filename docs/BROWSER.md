# The browser

The owner, 25 December 2026: "for browser make the one that have better memory management with brave features".
`kite-browser` is WebKitGTK from Debian with an interface of our own for one thumb. Nothing of it has run on the phone.

## Why WebKit: measured before choosing
Run [51648793922](https://github.com/iwankurnia/kite-os-phone/actions/runs/51648793922), 24 December 2026, `tools/browser-bench`: GitHub's arm64
machine (4 cores), Debian 13, sway without a screen at 1080 x 2220, scale 3. Pages made for it (news with 14 advertising and tracking hosts, chat with 2500
messages in React, map with 300 markers, film, search results; ten tabs = each twice), served from the machine itself. Memory is PSS from
`smaps_rollup`, summed over every process. A small library tells each engine that the machine has 3.6 GB. All **software drawing**, **one run each**.

| MB | 1 tab | 5 | 10 | 10, after 5 minutes unseen | CPU then, ms a minute | cold start, s |
|---|---|---|---|---|---|---|
| Brave 1.101, its own blocking | 587 | 856 | 1154 | 1044 | 308 | 1.3, 1.4 |
| Chromium 156 | 655 | 946 | 1345 | 1236 | 474 | 1.1, 1.2 |
| Chromium, low-memory flags | 548 | 793 | 1049 | failed | failed | 0.8, 0.9 |
| WebKitGTK 2.54, blocking, all tabs loaded | 344 | 791 | 1288 | 1292 | 402 | 1.4, 0.8 |
| WebKitGTK, blocking, at most 3 loaded | 335 | 526 | 528 | 468 | 12 | 1.6, 1.1 |

What this says, and what it does not:
- WebKit starts about 240 MB lower. **Each open tab costs more than in Brave** (about 105 MB against 63): with 7 or more tabs loaded Brave is
  the smaller one. We win by not keeping them loaded.
- A tab let go loads again when it is opened: 0.2 to 0.9 s here, from a server on the same machine. On the phone, over a network, longer.
- Squeezed to about 500 MB of free memory, no browser lost a tab.
- With WebKit's default drawing the same ten tabs took 2.7 GB: the machine has no graphics chip, and every tab carried a software OpenGL
  (llvmpipe). On the phone Panfrost draws. What a tab costs there is unknown, and it is the first thing to measure on it.
- The low-memory flags give up site isolation; they are no way to run a browser.

Beside the numbers:
- **Interface.** Debian's Chromium lays pages out 520 wide and cuts them off on our 360. Brave fits. Neither can have its bars at the
  bottom, sheets or large targets without being built by us, for every security update.
- **Security updates** of WebKitGTK come from Debian's security archive, as Chromium's do.
- **Keyboard.** WebKitGTK speaks text-input to Wayfire. With KiteOS's own keyboard client (`oskwl.py`) as the listener: a tap opens it with the right kind for
  text, mail, telephone, address, number, digits and password; a page's script that sets the focus does not (`tests/browser/ime.py`). Chromium was not tested for this.
- **Against WebKit:** some sites are only tested with Chromium; no Widevine; no extensions; its site isolation is unfinished and off.
