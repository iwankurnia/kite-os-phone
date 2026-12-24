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

## Where it is

| Part | What |
|---|---|
| `kiteos/src/packages/kite-browser` | the package: `kitebrowser/` in Python on the kit (`kitemobile`) |
| `engine.py` | WebKit set up; a tab; no widgets. `memory.py` which tab gives way; `filters.py` the lists; `address.py` addresses; `store.py` what is kept; `ime.py` the keyboard |
| `ui.py`, `pages.py`, `sheets.py`, `app.py` | the screens and the program |
| `share/page.js`, `reader.js` | run beside a page in a world of their own |
| `kiteos/src/browser/extension` (C, 67 kB) | the part inside each tab's process: counts what was blocked, cleans addresses |
| `kiteos/src/browser/filters` (Rust, 2.6 MB) | turns the lists into WebKit's rules with Brave's `adblock-rust`. Runs for seconds when lists are new, then ends |
| `scripts/build-browser.sh`, `fetch-browser-lists.sh` | before `build-packages.sh` |

**Why Python for the interface:** the kit is Python, and a second kit would be worse than the memory. The browser's own process has about 180 MB of the 340 with one tab open, most
of it WebKit's and GTK's libraries and pictures of pages. What a C program would save was not measured. What runs in every tab is C; what is heavy is Rust and does not stay.

## Shields: Brave's features
On for every site, off for one by the switch in the Shields sheet.

| | How |
|---|---|
| Advertisements and trackers | EasyList, EasyPrivacy, ABPindo (Indonesian and Malay sites): 121,000 network rules and 29,500 things to hide. WebKit compiles them; the 50 MB file is mapped once and shared by all tabs |
| Cookie banners | EasyList Cookie List, a switch in Settings, off as in Brave |
| Counts | for the page, and 30 days on the new tab page |
| https first | WebKit's own rule rewrites the address before anything is sent. No answer: a warning, and "open it all the same" for that host until the browser ends. A wrong certificate is never offered as http |
| Other sites' cookies and storage | refused, and WebKit's tracking prevention is on |
| Tracking parameters, pages that only pass one on | taken out (`utm_...`, `fbclid`, about 60) before the request leaves; after a tap on a link through Google, Facebook, YouTube, Reddit and others, that stop is skipped |
| Global Privacy Control | header and property |
| Fingerprinting | **less, not gone**: one name for every KiteOS phone, one language, no gamepads, voices, click measurement or list of cameras. Canvas, WebGL and fonts are not disguised: WebKitGTK has no such protection, and a script that fakes it is itself a mark |
| Forget this site when I close it | cookies, storage, permissions, history |
| Private tabs | in memory only, no history, cookies or site settings on the disk |

**What the translation loses:** 1,157 rules of 150,000 (redirects to harmless scripts, page scripts, rules for "google.*"). So adverts inside a video stream, as YouTube's, are not all
blocked where Brave's scripts do it. Of `adblock-rust`'s translation three things were mended: `||t.co^` also blocked t.com, exceptions to hiding had no effect, and every rule stood alone.

**Lists stay fresh** from their makers over https, at most once a day, while the browser is in use, on an unmetered connection; no timer. The makers sign nothing and publish no checksums (looked for on
25 December 2026). So each new list must be from the same place, have the same title, not be older and not have lost half its rules; compiled rules take over only when all worked. A bad list
could at worst hide or let through too much: it cannot run anything. The lists in the package come with KiteOS's own checksums.

**Left out:** Rewards, Wallet, Leo, News (Brave's services), VPN and Tor (a system's job), sync (needs a server; bookmarks go by file), Widevine (not for this engine: **no Netflix, Disney+ or
Spotify**), extensions.

## Memory
A tab is live, **paused** (its process stopped 20 s after it left the screen: no processor time, and the kernel can compress it), or **let go** (no process). Kept of a tab let go: its picture, history,
place on the page and form text, never passwords. Coming back, the picture stands there at once until the page is in its place again.

- **How many stay loaded** follows what is free: all pages may use what they have plus half of what is free beyond 400 MB, at most a third of the phone's memory, 12 tabs. In quiet times three
  stay whatever they need; when the kernel reports programs waiting for memory (PSI, no polling) the limit halves; when they stand still only the front tab and the one before it stay.
- **Never let go:** a tab that plays sound, uses camera or microphone, or has text typed and not sent.
- **Leaving the browser** saves the tabs and lets go of all but a few, because a program KiteOS has paused cannot give anything back. KiteOS ends paused apps when memory runs out;
  the browser then comes back with all tabs. It says so when there is unsent text (`org.kiteos.Life1`), and is then ended last.
- **One process for each site and tab**; up to five tabs of one site share one (465 MB in place of 616 for five) and leave it when they go elsewhere.
- **WebKit kept what we had left.** In this API it holds on to the processes of up to 30 earlier pages, and the cache model that switches this off only counts when it was set before the
  context was made. Ten sites opened, two kept: 10 processes and 667 MB; set in time: 2 and 209 (`tests/browser/probe`).
- **What did not help** (three runs each, ten tabs, against 1286 MB): fewer collector and compiler threads 1278, without the last compiler 1261, no pages kept for "back" 1285, cache model "document browser" 1294,
  "document viewer" 1435. A memory limit per process saved 8 % and made hidden pages work four times as hard. None is used.

## Security
- Each tab's process sits in WebKit's sandbox (bubblewrap: own files, processes and users; seccomp). Checked in CI: it sees neither history nor cookies.
- **Each site has a process of its own, checked, not assumed.** WebKitGTK does this only when it is asked to in this API. `tests/browser/engine_test.py` walks one tab between sites (typed, link, redirect of the page and of
  the server, back, forward, let go and brought back, restored from the last start, a shared process) and writes down for every process which sites it has shown in its life: never more than one.
- **The price against Chromium, in plain words.** If a page finds a hole in the engine and takes over its process, it can reach everything in that process. In Chromium that is one site. Here it is also
  **the frames of other sites inside the page** (an embedded map, a payment form, a "sign in with" box: it could read and act in them), and **a window that a script on the page opened** until
  somebody types another address in it. WebKit's own isolation for frames is unfinished and switched off; Safari has the same gap. What stands against it: the sandbox around each process, blocking of most third-party frames before
  they load, other sites' cookies refused inside frames, and Debian's updates. For a bank it is a real difference; Brave can be installed beside this browser.
- Nothing of ours can be reached from a page: no address of our own (new tab, errors and settings are not web pages), no object in its scripts. `page.js` lives in a separate world.
- The bar shows the address of the page that is there; another one only while a person has asked for it. International names that could be mistaken stay `xn--`. When the bar gives way a line with the site's name stays.
- A question names the site that asks; a "yes" counts only after 0.6 s; three questions, three downloads, one new tab a tap, then no more.
- Downloads get a harmless name, are never opened by themselves; programs (`.desktop`, `.sh`, `.deb` and the like) are not opened from the browser at all.
- Fixes for the engine come from Debian's security archive with the system's updates. The browser notices that its library was replaced and starts anew by itself when it is left or the next tab is opened, unless something would be lost.

## Keyboard
Opens on a tap into any field, frames included, with the page's `type` and `inputmode`; not when a script sets the focus. The text around the cursor is told, so suggestions can work. The field scrolls into sight.
Passwords come with the "hidden, sensitive" hints. **Not there:** `enterkeyhint`, because the protocol has no word for the Enter key; a field in another site's frame may stay under the keyboard.

## Video and drawing
GStreamer decodes; when the phone's decoder is switched on (`VIDEO.md`) `v4l2h264dec` is there for it, untried. Drawing goes to the graphics chip; `KITE_BROWSER_SOFTWARE=1` draws without.
**No video calls:** Debian builds WebKitGTK without WebRTC.

## Tests
`.github/workflows/browser.yml`, arm64, on every push that touches the browser:

| What | Where |
|---|---|
| Addresses, memory plan, store, a full disk | `tests/browser/test_address.py` (runs anywhere) |
| The engine against servers with made-up sites and certificates: blocking, https, cookies, processes and sites, pausing, letting go, crashes, 50 tabs, sandbox, address bar | `tests/browser/engine_test.py` |
| Fields and KiteOS's keyboard, with a finger | `tests/browser/ime.py` |
| Every screen, light, dark, 160 % words, with the kit's measured checks | `tests/browser/screens`, `screens.sh` |
| A finger dragging in a sheet and on the tabs | `tests/browser/drag_test.py` |

`tools/browser-bench` has the memory measurements, `tests/browser/probe` single questions to the engine.

## First day on the phone
1. `python3 tools/browser-bench/phone.py`, about ten minutes, nothing else open. It prints what 1, 3, 6 and 10 tabs cost with and without the graphics chip, counted three ways, and the frames while
   scrolling. **If a tab costs more with the chip than about 200 MB, or scrolling is slower with it, start the browser with `KITE_BROWSER_SOFTWARE=1`** and write the numbers into this file.
2. Text fields, a video, a call to a neighbour's web server without https, a real bank page to look at, not to use.
3. Leave the browser for a minute, come back; open 20 tabs of ordinary sites; `kite-life status`.

## Not done
- Camera as a source for a file upload (only files); printing; a password store or filling in passwords; real text selection with handles (a long press offers the word and the paragraph).
- `kitelife/policy.py` does not know that the web apps `org.kiteos.Browser.app-...` belong to this browser: their background setting should follow it.
- KiteOS's share sheet: asked for as `org.kiteos.Share1`, `ShareText(title, address)`; until the shell offers it, a sheet of our own.
- A key of the owner's could sign lists that KiteOS itself collects. Not needed for safety as said above; it would hide from the lists' makers which phones ask.
