# The browser

The owner, 25 December 2026: "for browser make the one that have better memory management with brave features".
`kite-browser` is WebKitGTK from Debian with an interface of our own for one thumb. Nothing of it has run on the phone.

## Against Brave, measured
`tools/browser-bench` on GitHub's arm64 machines (4 cores), 25 December 2026: Debian 13, a compositor without a screen at 1080 x 2220, scale 3. Pages made for it (news with 14 advertising and tracking hosts,
chat with 2500 messages in React, map with 300 markers, film, search results; ten tabs = each twice), served from the machine itself. PSS from `smaps_rollup` over every process, engines told
the machine has 3.6 GB. **Everything drawn in software**, for both. Median of three runs (lowest to highest), run [51769149391](https://github.com/iwankurnia/kite-os-phone/actions/runs/51769149391).

| Memory, MB | 1 tab | 5 | 10 | 10, five minutes later, another app in front |
|---|---|---|---|---|
| Brave 1.101 | 583 (568-585) | 852 (841-857) | 1152 (1140-1156) | 1062 (1044-1062) |
| Brave, all but three tabs discarded, as its Memory Saver does after hours (the day before, 51655570589) | 585 | 734 | 754 | 699 |
| **kite-browser**, three of ten loaded | 398 (395-406) | 596 (595-596) | 596 (593-598) | 596 (592-597) |

| In those five minutes | woken a second | processor time, ms a minute |
|---|---|---|
| Brave | 20.0 (18.2-22.3) | 286 (238-484) |
| Brave, all but three discarded (the day before) | not known: counted wrongly then | 100 |
| **kite-browser** | **0.5 (0.5-0.6)** | **6 (6-6)** |

| Time to draw a page, ms, by the page's own clock, on machines of the same speed | news | chat | map | film | search |
|---|---|---|---|---|---|
| Brave, two runs (the third had a machine a quarter faster) | 451, 487 | 712, 737 | 253, 258 | 401, 415 | 77, 82 |
| kite-browser, three runs | 333 (319-343) | **917** (875-984) | 320 (286-325) | **1614** (1291-1755) | 94 (89-99) |
| The same page a second time in the browser's life: Brave | 433, 435 | 707, 686 | 232, 251 | 354, 375 | 96, 88 |
| kite-browser | 327 | **890** | 282 | **562** | 88 |

What this says, and what it does not:
- About half of Brave's memory as one meets it, a fifth less than Brave with its tabs discarded.
- **A loaded tab is not smaller than Brave's.** With every tab loaded WebKit took 1286 MB, more than Brave: about 105 MB for each further tab against 63. We win by a smaller start and by not keeping tabs loaded.
- **The price:** a tab let go loads again when it is opened, 0.2 to 0.9 s here from a server on the same machine; on the phone, over a network, longer.
- **Slower than Brave:** a page of many elements built by a script (chat) by a quarter. That is the engine: with and without our rules it takes the same (`tests/browser/probe/hiding.py`). News is quicker, as less is let
  through; the map is a little slower, search alike.
- **A page with a film: the reason is found and gone, after these measurements.** A page's process looked through all of GStreamer's plug-ins before it drew its first letter, at the mere sight of a `<video>` or `<audio>`: it
  has the plug-ins under another path than other programs, so it took the list of codecs they had made for an old one. Now it takes the list as it is, and the browser keeps it right. On the laptop, the same page before and
  after (`tests/browser/probe/film.py`): drawn after 590-1460 ms, now 220-480, by how busy the laptop was. On GitHub's arm64 machine, 27 December 2026
  ([52006461899](https://github.com/iwankurnia/kite-os-phone/actions/runs/52006461899)), several runs of the same page: without a list 490-520 ms and the first letter after 395, with it 290-350 and 75-200; a page without a film 65 and 55. A hundred of what is left is the search for
  a sound server, which that machine has none of (`no useless sinks`: 195-210). The package brings a list (`DEBIAN/postinst`), so that the very first film does not wait either.
- **All of it again on 27 December 2026**, with the guard before the sound, the list of codecs, YouTube's script and the fraud list
  ([52007816425](https://github.com/iwankurnia/kite-os-phone/actions/runs/52007816425), three runs each on machines of one speed, Brave's middle in brackets): 1 tab 405 MB (566), 5 tabs 594 (840), 10 tabs 605 (1134), five minutes later 604 (1047),
  woken 0.5 times a second (19.7). The film's page 646 ms (396) where it had been 1614; news 332 (476), chat 942 (699), map 283 (239), search 93 (96). So nine MB more than two days before, seven of them already with one tab: the program itself, not its tabs.
- **What a tab costs:** 8 to 10 MB of its 105 are the 25,000 things to hide, kept once in each page's process. Looking them up by a script instead would save most of it and show some adverts for a moment; not done.
- **From the command to the page** it is another 200 to 550 ms, for the hand-over (110 ms) and the new site's own process. Brave opened its tabs by its own interface in 5 to 30 ms more than the page took, with a process kept
  ready. Start of the browser, files not in memory: 1.4 to 2.7 s against 1.2 to 2.3; warm 0.65 to 0.72 against 0.45 to 0.51.
- **One of the 14 advertising hosts was asked,** `connect.facebook.net`: EasyPrivacy names its scripts by path (`/fbevents.js` and others), and the measurement's path is another. Since then KiteOS's own short list
  (`kite.txt`) blocks the whole host but for the script that signs people in, and three more like it.
- **Software drawing** also hides something: with WebKit's default on this machine ten loaded tabs took 2.7 GB, as every tab carried a software OpenGL (llvmpipe). On the phone Panfrost draws.
  What a tab costs there is unknown, decides whether this holds, and is the first thing to measure on it.
- Squeezed to about 500 MB of free memory, no browser lost a tab (one run, with the engines alone).

**What ticked** (58 wake-ups a second on the first day): the spinner of a hidden screen of ours, 60 a second; the page in front, which went on after one had left; and the test's own watch, 20 a second, which was counted with them.
Now 13 in a minute with four tabs (`tests/browser/app_test.py` fails above 120): 12 of them WebKit's look at the free memory. Older wake-up numbers in this repository's history are differences of sums over threads; a thread
that ends takes its count along, so they were too low.

## Why WebKit
The engines alone, one run each except where a range stands ([51648793922](https://github.com/iwankurnia/kite-os-phone/actions/runs/51648793922) and others), ten tabs: Chromium 156 1345 MB, with its low-memory flags 1049
(they give up site isolation and are no way to run a browser), WebKitGTK 2.54 1286 (1285-1288), with at most three tabs loaded 525 (522-526).

Beside the numbers:
- **Only `kite-browser` is in the image** (owner, 25 December 2026: "no, just use our browser"). Brave can be installed from App Centre; the build checks that it could.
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
| `printing.py`, `downloads.py`, `fraud.py` | the sheet that prints; files coming in, and the list of them; pages known for fraud |
| `shut.py` | the microphone, the sound chips and the cameras, kept from pages |
| `share/page.js`, `signin.js`, `reader.js` | run beside a page in a world of their own; `player.js` in YouTube's pages only, among their scripts |
| `vault.py`, `keys.py`, `csvfile.py` | saved passwords: the file, its key in the keyring, other browsers' files. No widgets |
| `signin.py`, `keeper.py`, `passpages.py` | what a page says of a sign-in, checked; the row, the card, the PIN and the clipboard; the pages in Settings |
| `kiteos/src/browser/extension` (C, 67 kB) | the part inside each tab's process: counts what was blocked, cleans addresses, shuts the cameras away |
| `kiteos/src/browser/sound` (Rust, nothing but its own code) | stands between pages and the sound server |
| `kiteos/src/browser/filters` (Rust, 2.6 MB) | turns the lists into WebKit's rules with Brave's `adblock-rust`. Runs for seconds when lists are new, then ends |
| `scripts/build-browser.sh`, `fetch-browser-lists.sh` | before `build-packages.sh` |

**Why Python for the interface:** the kit is Python, and a second kit would be worse than the memory. The browser's own process has about 180 MB of the 340 with one tab open, most
of it WebKit's and GTK's libraries and pictures of pages. What a C program would save was not measured. What runs in every tab is C; what is heavy is Rust and does not stay.

## Shields: Brave's features
On for every site, off for one by the switch in the Shields sheet.

| | How |
|---|---|
| Advertisements and trackers | EasyList, EasyPrivacy, ABPindo (Indonesian and Malay sites), a few rules of our own: 121,000 network rules and 29,500 things to hide. WebKit compiles them; the 50 MB file is mapped once and shared by all tabs |
| This phone and the house | a site of the internet cannot ask this phone's own ports, the router, printer or disks (by address, `.local`, `.lan` and the like). Pages of the house may ask each other. Not covered: a name on the internet that leads to an address in the house |
| Cookie banners | EasyList Cookie List, a switch in Settings, off as in Brave |
| Counts | for the page, and 30 days on the new tab page |
| https first | WebKit's own rule rewrites the address before anything is sent. No answer: a warning, and "open it all the same" for that host until the browser ends. A wrong certificate is offered as http only when the link itself was http |
| Other sites' cookies and storage | refused, and WebKit's tracking prevention is on. It forgets sites nobody has touched for 30 days of use; **the sites of web apps that look for messages count as touched** at each look ([WEBAPPS.md](WEBAPPS.md)). The price: such a site, and it alone, keeps what it has stored as if one opened it every day. It still gets no cookies inside other pages |
| Tracking parameters, pages that only pass one on | taken out (`utm_...`, `fbclid`, about 60) before the request leaves; after a tap on a link through Google, Facebook, YouTube, Reddit and others, that stop is skipped |
| Global Privacy Control | header and property |
| Fingerprinting | **less, not gone**: one name for every KiteOS phone, one language, no gamepads, voices, click measurement or list of cameras. Canvas, WebGL and fonts are not disguised: WebKitGTK has no such protection, and a script that fakes it is itself a mark |
| Forget this site when I close it | cookies, storage, permissions, history |
| Clear browsing data | for an hour, a day, a week or all. WebKitGTK cannot tell how old a cookie is; for a time all cookies of the sites used in it go, older ones of theirs too |
| Private tabs | in memory only, no history, cookies or site settings on the disk |

| Adverts inside YouTube's films | `player.js`, 30 lines of our own: the player is told of its adverts in one answer, and they are taken out of it. In YouTube's pages only |
| Pages known for fraud | a warning before them, looked up on this phone in a list that is fetched once a day; "Fraud" below |

**What the translation loses:** 1,157 rules of 150,000 (redirects to harmless scripts, page scripts, rules for "google.*").

**Missing against Brave, in plain words:**
- Its extra lists (uBlock's filters and its own), and the scripts and stand-ins they put into pages: "please switch off your ad blocker", adverts in the films of other sites than YouTube, some newspapers. Why not: below.
- Trackers that hide behind a name of the site itself (CNAME): WebKit tells nobody where a name leads.
- Disguise of canvas, WebGL, fonts, sound and screen size. A site that wants to can still tell this phone from others.
- Safe Browsing as Google runs it, minutes fresh and with millions of addresses. What is here is a list of yesterday (below). Read the address.
- One store of cookies for each pair of sites: we refuse the cookies of others altogether, which is stricter and breaks a few embedded sign-ins; Shields do not change that.

Of `adblock-rust`'s translation four things were mended: `||t.co^` also blocked t.com, exceptions to hiding had no effect, every rule stood alone, and
2,900 rules of the Indonesian list (`[href^=...]`, `[title^=...]`) were asked of every element of every page: a page of 17,000 elements took 1.6 s in place of 0.2 s until they were asked of links and
pictures only (`tests/browser/probe/hiding.py`). And WebKit went through all rules that name a site for every picture a page asks for, 0.17 ms each: 0.4 s for the chat's 2500, until those rules were asked for pages and frames only
(0.02 to 0.03 s since; Browser probe 51743435317 and 51745018784).

**Lists stay fresh** from their makers over https, at most once a day, while the browser is in use, on an unmetered connection; no timer. The makers sign nothing and publish no checksums (looked for on
25 December 2026). So each new list must be from the same place, have the same title, not be older and not have lost half its rules; compiled rules take over only when all worked. A bad list
could at worst hide or let through too much: it cannot run anything. The lists in the package come with KiteOS's own checksums.

### Why the lists bring no scripts
Decided on 27 December 2026, after looking at uBlock Origin's lists of that day (10,827 rules that put a script into pages).
- **They would run foreign code in pages, unchecked.** 428 of the rules are of the "trusted" kind and 149 more replace words in a page's own scripts by words that stand in the list: whoever can change the
  list writes code into YouTube, or into a bank. The makers sign nothing. Without those kinds what is left can still set any value, cookie or stored word of any page; that is enough to break a sign-in or to end one.
- **And without those kinds YouTube's own rules are half.** For its desktop site 15 rules are trusted ones, and they change weekly.
- For the page a phone gets (`m.youtube.com`) the working part is one thing: leave `adPlacements`, `adSlots` and `playerAds` out of what the player is told. That is `player.js`: ours, reviewed, in the package, renewed with KiteOS and by no list. It runs in four
  hosts and nowhere else, so no other page is slower or can tell. When YouTube changes the names adverts are back until an update; when it refuses to play, Shields off for that site takes the script away.
- uBlock's scripts are under the GPL, version 3; nothing of theirs is copied here.
- The other sites stay as they were: a wall that asks to switch the blocker off is passed by the switch in the Shields sheet, for that site.

### Fraud
`fraud.py`, on unless Settings > "Warn of known fraud" is switched off. The list is malware-filter's Phishing URL Blocklist (CC BY-SA 4.0; from OpenPhish, PhishTank and IPThreat, without hosts that very many people use): 38,000 hosts and single pages.
Fetched with the other lists, once a day at most, not on a metered connection, and checked like them; it is not in the package, as one of last month would be worthless. **No address leaves the phone.** Of each entry eight bytes of a hash are kept,
sorted, in a file of 300 kB that is mapped: a look takes 0.1 ms, and no tab gets larger. A known page does not come; "Go back" is the large button, "Open it all the same" asks once more and counts for the host until the browser ends.
**Most such pages live for hours**, so many are not in it. Others were looked at: Phishing Army (not for commercial use), HaGeZi's (125,000 hosts, trackers and malware among them: a warning before those would teach to pass warnings), Safe Browsing (needs a
key and an account with Google, and each hit is asked there).

**Left out:** Rewards, Wallet, Leo, News (Brave's services), VPN and Tor (a system's job), sync (needs a server; bookmarks go by file), Widevine (not for this engine: **no Netflix, Disney+ or
Spotify**), extensions.

## Memory
A tab is live, **paused** (its process stopped 20 s after it left the screen: no processor time, and the kernel can compress it), or **let go** (no process). Kept of a tab let go: its picture, history,
place on the page and form text, never passwords. Coming back, the picture stands there at once until the page is in its place again.

- **How many stay loaded** follows what is free: all pages may use what they have plus half of what is free beyond 600 MB, at most an eighth of the phone's memory (450 MB, about four pages). In quiet times three
  stay whatever they need; when the kernel reports programs waiting for memory (PSI, no polling) the limit halves; when they stand still only the front tab and the one before it stay.
- **Never let go:** a tab that plays sound, uses camera or microphone, or has text typed and not sent.
- **Leaving the browser** saves the tabs, lets go of all but a few after 4 s, because a program KiteOS has paused cannot give anything back, and stops the others, **the page in front too**. KiteOS
  ends paused apps when memory runs out; the browser then comes back with all tabs. It says so when there is unsent text (`org.kiteos.Life1`), and is then ended last.
- **What goes on out of sight:** what one can hear, a camera or microphone in use, a download (it has no page), and the page a window shows when its site may send notifications (a chat as a web app).
  KiteOS still pauses the whole browser after 10 s unless Settings > Apps says "Wakes now and then" or "Always runs"; those settings are what makes such a chat work. Two windows, a web app and the browser behind
  it: only the one in front runs. (**Web apps**, their own sign-in, background and messages: [WEBAPPS.md](WEBAPPS.md).) A film that filled the screen no longer keeps it lit after one has left.
- **One process for each site and tab**; up to five tabs of one site share one (465 MB in place of 616 for five) and leave it when they go elsewhere.
- **WebKit kept what we had left.** In this API it holds on to the processes of up to 30 earlier pages, and the cache model that switches this off only counts when it was set before the
  context was made. Ten sites opened, two kept: 10 processes and 667 MB; set in time: 2 and 209 (`tests/browser/probe`).
- **What did not help** (three runs each, ten tabs, against 1286 MB): fewer collector and compiler threads 1278, without the last compiler 1261, no pages kept for "back" 1285, cache model "document browser" 1294,
  "document viewer" 1435. A memory limit per process saved 8 % and made hidden pages work four times as hard. None is used.

## Security
- Each tab's process sits in WebKit's sandbox (bubblewrap: own files, processes and users, no network; seccomp). Checked in CI by trying: it can write nothing that anybody else reads, and sees neither history, cookies nor
  the cache.
- **The microphone, the sound chips and the cameras** WebKitGTK gives to the process of every page, and it has no switch for it (`BubblewrapLauncher.cpp`: the sound server's socket, `/dev/snd`, every `/dev/videoN` and `/dev/mediaN`). An
  ordinary page never got near them without a question; one that had taken over its process did. Since 27 December 2026 it does not (`tests/browser/apart_test.py` runs an intruder in the page's own process and lets it try):
  - **Sound:** a page gets a socket of ours in place of the server's. `kite-browser-sound` stands behind it, knows from the kernel which process has connected, and hands on what is needed to play. To record (the microphone, or what other apps play) is refused
    unless somebody has said yes to the page in that very process, and only until the page has gone; lists of other programs, their streams and volumes are refused, too. A rule in PipeWire or WirePlumber would not hold: its Pulse server
    takes what a client says of itself over what it has found out (`message.c`, `read_props`), so a page could call itself what it likes. It costs a copy of what is played, no timer, and 1.3 MB.
  - **Cameras and chips:** the part inside the process gives up the right to open them before the first page is in it (Landlock, which no process can take back). The chip's film decoder is a "video device" as well: the browser asks each what it is and
    lets that one stay. On the phone this needs `CONFIG_SECURITY_LANDLOCK` (`kernel/config/base.config`); with a kernel that has none it says so in the log and is as before.
  - **The portal**, by which a page gets the camera, remembers one answer for each app, for good, and WebKit's part in the page's own process asks it before anybody has asked us (`UserMediaPermissionRequestManagerProxyGLib.cpp`: devices are looked for
    there). So pages go by a name of their own at the portal (`org.kiteos.Browser.Pages`), which it has to ask about each time; the shell hands that question to the browser (`phoneshell/ask.py`, `org.kiteos.Browser1`), and the browser finds out which page it
    is by the page's own door to the bus, and asks "news.test wants to use the camera". One question, not two. Whoever has not touched the page yet is not asked, and the page hears of no camera: scripts that only want to know what a device has look for
    cameras as well. A page out of sight gets none. (WebKit's own search for devices spoils the way of the portal for the rest of the process; the part inside the process takes GStreamer's PipeWire out of it, `kite-web.c`.) A yes lasts until the page goes, and
    stands with the portal as long, because PipeWire's session manager goes by the same note: while one page films, another that has taken over its process could film as well.
- **What such a page still gets:** the graphics chip; the film decoder; a window of its own on the screen. Of the compositor's protocols only those an app in a sandbox may have (kite-wayfire knows it by `/.flatpak-info`): no pictures of the screen, no
  keyboard, no clipboard in the background.
- **Which sites may send notifications** every process for pages is told when it begins, all of them: WebKit keeps one ready before anybody knows for which site, and a page that is not told finds its permission gone. A page that has taken over
  its process could read those names; WebKit has no way to tell each its own.
- **Each site has a process of its own, checked, not assumed.** WebKitGTK does this only when it is asked to in this API. `tests/browser/engine_test.py` walks one tab between sites (typed, link, redirect of the page and of
  the server, back, forward, let go and brought back, restored from the last start, a shared process) and writes down for every process which sites it has shown in its life: never more than one.
- **The price against Chromium, in plain words.** If a page finds a hole in the engine and takes over its process, it can reach everything in that process. In Chromium that is one site. Here it is also
  **the frames of other sites inside the page** (an embedded map, a payment form, a "sign in with" box: it could read and act in them), and **a window that a script on the page opened** until
  somebody types another address in it. WebKit's own isolation for frames is unfinished and switched off; Safari has the same gap. What stands against it: the sandbox around each process, blocking of most third-party frames before
  they load, other sites' cookies refused inside frames, and Debian's updates. For a bank it is a real difference; Brave can be installed beside this browser.
- Nothing of ours can be reached from a page: no address of our own (new tab, errors and settings are not web pages), no object in its scripts. `page.js` lives in a separate world. (In the pages of web apps, and there only, `app.js` runs among their own scripts, as `player.js` does in YouTube's. It speaks by an event with a random name; what a page could say that way is only about itself.)
- The bar shows the address of the page that is there; another one only while a person has asked for it. International names that could be mistaken stay `xn--`. When the bar gives way a line with the site's name stays.
- A question names the site that asks (a frame of another site by its own name); a "yes" counts only after 0.6 s; three questions, three downloads, one new tab a tap, then no more. Answers are kept for host and
  port. A frame learns what the page around it may do only when the page shares that with it (`allow="geolocation"`), as the web's rules have it.
- Certificates: a wrong one can be passed "all the same" after a second question, for that host until the browser ends; **not** when the site has said on an earlier visit that it always has a good one (HSTS).
  That goes for names under such a site, too, when it has said so (`includeSubDomains`). There is no list of such sites made beforehand, so a first visit is not covered.
- Something without encryption on an https page takes the sign of the secure connection away.
- Downloads get a harmless name, are never opened by themselves; programs, by name or by what is in the file, are not opened from the browser at all. The file remembers the site it is from, not the
  address (WebKit would write the whole of it there), and nothing when it is from a private tab.
- Private tabs: no history, cookies, answers, icons, downloads or allowed hosts on the disk, no notifications, "Private tab" as the window's title. What plays in one is on neither the lock screen nor in the shade: WebKit 2.54 tells the
  system nothing of a private session (looked for with a film, with and without a name of its own), and so there are no buttons for it there either. What remains: the files somebody saves, and Task view's picture
  of the page while the window is open.
- A web app has no bars on its own site only; anywhere else, or without encryption, its window says where one is, like the browser.
- **`~/.cache` stays out.** WebKitGTK (2.52, 2.54 and its newest source on 25 December 2026) means to share the list of codecs (`~/.cache/gstreamer-1.0`) with every page, for writing, and shares the folder above it (`BubblewrapLauncher.cpp`, `bindGStreamerData`): all of
  `~/.cache`, with the addresses of every page one has visited, other sites' stored pages, and files that Music and Camera load as programs. Our own share "to read only" lay underneath it, and the test looked at that one. Now WebKit
  is told of a place that does not exist (`kitebrowser/__init__.py`), pages see the list of codecs alone, to read, and the test tries to write. **Every program with WebKitGTK's sandbox has this**; worth a report to its makers.
- Not in a sandbox: the browser itself and WebKit's network process (that is how WebKitGTK is made). A page reaches them only through its own process.
- Fixes for the engine come from Debian's security archive with the system's updates. The browser notices that its library was replaced and starts anew by itself when it is left or the next tab is opened, unless something would be lost.

## Passwords
The owner said yes on 26 December 2026. Nothing of it has run on the phone.

**What one meets.** After a sign-in that seems to have worked, a card over the foot of the page: "Save the password for example.org?", or "Update ...", with Save, Not now, Never here. A tap into a
field for the name or the password: the saved name stands in the address bar's place, right over the keyboard, and one tap fills both; several come as a list. A form for a new account offers a strong
password (three groups of six letters and digits, 107 bits) and keeps it the moment it is sent. A code asked for next, with the keyboard open, is not covered: the card waits until the keyboard has gone. "Not now" counts for ten minutes for the very same sign-in.
Settings > Passwords: search, one after the PIN, copy, edit, delete with Undo, sites never asked about, in from
a CSV file of Chrome, Brave, Edge, Firefox, Bitwarden or Safari, out to one. A switch there asks for the PIN before every filling in; it is off, as in Chrome and Safari's own.

### Where they are kept, and why there
**Decided: a file of our own, encrypted with AES-256-GCM (Debian's `python3-cryptography`), and its key, 32 random bytes, in the login keyring** (gnome-keyring, through libsecret). Chromium does the same on Linux.

| | Everything in gnome-keyring | **Own file, key in the keyring** | Own file, key made from the PIN |
|---|---|---|---|
| Runs all the time | the keyring, which every KiteOS session has already | the same; nothing new, no timer | nothing |
| Who can read them | every program of the owner's that asks on the bus | the same: they get the key and the file | whoever tries a million PINs, in minutes |
| PIN changed | the keyring follows (PAM) | the same | all to be written anew |
| PIN forgotten, recovery key used | the keyring stays open: its password hangs on the recovery key (`ENCRYPTION.md`) | the same | **lost** |
| 500 brought in from another browser | the keyring's whole file written and synced 500 times | one write | one write |
| Power cut, full disk, damaged file | written aside and renamed (its source says so); no older copy; shared with everything else that is kept there | written aside, synced, **read back and opened**, renamed; the one before is kept | the same |
| New package | none | `python3-cryptography` with cffi and bcrypt, 4.7 MB, and libsecret's 43 kB for Python | the same |

So the protection is the keyring's in the first two; the second loses nothing by a mistake and is fast. The third protects from the owner's own programs, and costs a PIN for each filling in and all
passwords with a forgotten one, for a secret of six digits.

- **The file:** `~/.local/share/kite-browser/passwords.kite`, for its owner's eyes, and `passwords.kite.before`, the same one change earlier. Filled up to 4 kB steps, so that the size says little. A damaged file or
  one that somebody has changed is noticed (GCM); then the one before it is used and the browser says so. A file that only cannot be read just now (too many open files, no memory) says so and waits: it never counts as an empty one. What cannot be opened at all is put aside under another name, never written over. A change that cannot be
  written has not happened, and "Not saved" says why. **The last six passwords before a new one stay with it** ("The password before", they can change places): a strong one is kept the moment it is sent, before anybody
  knows whether the site takes it. If it cannot be kept (a full phone), the browser says that the site may have it already, and the question "Save?" stays over the page until it is saved. Deleted ones leave the older file, too, when the seven seconds of Undo are over.
- **In memory** they are only while the browser is in front: it forgets them and the key when one leaves, as far as Python lets go of memory (it cannot wipe a string). There are no memory dumps of this program.
- **A shut keyring** (signed in without the PIN, or a PIN replaced past the keyring on a phone without encryption) is reported and opened in our own sheet with the PIN it had. The browser never makes the keyring ask by itself.
  If nobody knows that PIN any more one can start with none: the keyring's file and ours get another name, and after a restart passwords are saved again.
- **A copy.** They are on this phone only; nothing is sent anywhere. "Save all to a file" makes one, readable by anybody, that this browser and others can bring in again. A lost or broken phone without such a
  file, or without a backup of the home folder and the PIN it was made under, means lost passwords.
- **A file brought in** may be damaged: what would become a wrong password (a missing quotation mark swallows the lines after it) is left out and counted, and one line too many does not keep the others out. A file
  that is not in UTF-8 does not say which letters it means: it is read as Western European, and the sheet says so before it offers to delete the file.

### What it does not protect from, in plain words
| Who | Can they read the saved passwords? |
|---|---|
| Another program that runs as the owner | **Yes.** It can ask the keyring as we do. Linux has no wall there |
| A Flatpak | Only one that was given the keyring (`org.freedesktop.secrets`) and the files of the home folder; most have neither |
| A page | No. It gets the password of its **own** site, and only when somebody taps the button; see below for frames |
| A page that has found a hole in the engine and taken over its process | **What is filled in within that process**, after the tap: its own site's, and that of another site whose window a script of it has opened ("sign in with ..."), as long as both share a process ("Security" above). Where WebKit has given that window a process of its own (`noopener`), the browser asks the page in front first whether the question is its own: `SignIn.give`. Nothing by itself, and no list |
| Somebody with the stolen phone, before the first PIN | With the home encrypted (`ENCRYPTION.md`): as hard as the PIN, which for six digits is under an hour for an expert. **Without: easy.** The keyring's own file stretches its password only 1,000 to 4,000 times, so six digits hold for about a second |
| Somebody with the phone in hand, unlocked | Can have them **filled in** and be signed in, and on a page with "show the password" read one, unless "PIN before filling in" is on. **The list in Settings, sites and names, stands open to them**, as in Chrome; each password, copying it, changing it and the file need the PIN, with its waits after wrong ones, and a right one counts for two minutes or until the browser is left, also on a page that is still open: showing and copying then ask again. Taking over another file's passwords ("Bring in from a file") and "Update" after a sign-in ask for none; the ones before stay |
| An app that is in front while a password is on the clipboard | Yes, for 45 seconds, a Flatpak too: that is what copying is for |
| The keyboard | KiteOS's learns no words, suggests none and writes nothing down; another one may |
| A backup of the home folder | Has the file and the keyring's file: as good as the PIN it was made under. The file alone is worth nothing |
| Root, or somebody who changed the system | Yes |
| Somebody who sees the screen, or a program that may copy it | What is shown |

The PIN in Settings is a door in the program, not a lock on the file: it stops a person, not a program.

### Which site gets which password
- **Only the exact host** (and port) it was saved for is offered with one tap. Another host of the same registrable name (`login.example.org` for one saved at `example.org`) is offered too, as Chrome and Safari do, but
  never with one tap: a sheet names the host it is from. What belongs together says the public suffix list (libsoup's, private part included: two names under `github.io` are two sites). Another port is another server.
- **Only over https with a good certificate.** Not on http, not after "open it all the same", not on a page with parts that came without encryption, so not on a router's page either. A password brought in for an http address counts for the
  same host with https.
- **Only in the page itself or a frame of the same site** with nobody else's frame in between.
- **Only into fields that can be seen:** size, transparency (filters and all parents together), clipping, position, something over them. Not noticed: a picture drawn over a field that lets fingers through. **Only after a tap** on our button, half a second at least after it appeared. Never by itself.
- **The site comes from WebKit**, from the address that was loaded and its certificate. What the page's side says is checked against that, and what does not agree gets nothing.
- **Not into a form that sends it without encryption,** by mail or into another app. Each button's own address counts, a picture as a button too, and it is looked at once more after the tap: a form that has turned
  elsewhere meanwhile gets nothing and is asked about anew. One that sends it to another site (somebody has put it into this one's page, or the site uses another for signing in) says so and fills in nothing with one tap.
- **A page learns nothing before the tap.** The row has exactly the address bar's height, gives way when the bar would, and the card takes no focus: tested by letting a page write down all it notices, scrolling
  by itself, with and without a saved password, and comparing. A web app has no bar, so there the row comes for every sign-in field, saved or not.
- **A page that has taken over its process** can say, while one of its frames has the finger, that it has a frame of another host of its own site, and be offered what is saved for that one: the row names the host, and it takes a tap. No other site's.
- **What is offered to be saved** somebody has typed on that page, or we have filled in: a page can put words into a field and send them, and gets no question for it before anybody has typed anything there. The name is what the page's field says. One strong
  password is one entry, however often a page sends it, and asking is limited to 25 times in five seconds, so a page that throws the focus about keeps only itself busy.
- **What talks to the page** (`signin.js`) lives in the browser's own script world, in each frame; the page cannot see or call it. The answer goes to the very frame that asked. Only events a person caused count.
- **What was typed on a page that was let go** (never a password) goes back into it only on the same server: not when that sends one on to another site, and not without encryption where there was some.
- **After the tap** the page has the password, and so has every script the site lets into its page, as with every password manager.

### Not in a log, a session or a history
Tests look for the password in everything the browser has written, in what it prints and in the arguments of all programs. That found a fault older than this feature: **WebKit's record of a tab, which we keep for the next
start, holds the text of all fields, a password too once "show the password" has made it readable, and every form that was sent, password included.** `engine.without_typed` takes both out before anything is written
(our own record of form text never had passwords). A site that sends the password in its address: neither history nor tabs get it, also when the server sends one on or the next page carries it along, and what WebKit itself has stored under it
(its stored pages, the list of icons: found by the audit) is deleted five seconds later or when the browser is left (all stored pages: WebKit clears only all or none, whatever it is asked for, so "Clear browsing data" and forgetting a site do the same now). Of a page on which a password can be read no picture is kept
for the list of tabs. **Left over:** a password in a page's text, such as a mail that has one, and Task view, which shows every window as it is.

### What it does not handle
- Sign-ins without a password: passkeys and security keys (WebKitGTK has none), one-time codes (neither kept nor made), links by mail.
- http sites and devices of the house. (The box of HTTP itself offers what is saved for the very host and port, over https; a tap fills the box, and "Sign in" sends it.)
- A name and a password in fields a site has made of something else than `<input>`; fields in closed shadow trees, drawn on a canvas, or split into one box for each sign; three or more things asked at once (a bank's branch, account and PIN: the name nearest to the password is taken).
- A name that is asked for in the page and the password in a frame of another site.
- Pages that write themselves anew when they have loaded (`document.open`), an old habit: our part of the page is gone with it.
- Whether it worked is a guess: no field for a password on the next page, no error from the server; or the field gone from a page that stays, within 20 s. A site that answers a wrong password with a page without a form is
  believed. A site slower than that is not asked about: "Add a password" in Settings.
- A site's own rules for a new password (`passwordrules`, `pattern`) are not read; only the length is. Where fewer than twelve signs fit none is offered.
- "Never here" and what is offered count for a host, not for all of a site.

### On the battery
Nothing runs. The keyring is asked when a sign-in field is tapped or a sign-in has worked (some 15 ms on a laptop), the file read then and written when something changes, and once a day for each password that is used, to
know the order. From the first use on the browser is about 6 MB larger (the encryption's library, measured on a laptop); who has no passwords never loads it.

## Words of a page
A finger that stays on a word marks it; two handles take more or less, the page follows at the edges, and Copy, Paragraph, Search and Share stand in the bar's place (`choose.py`; the page cannot see or
move the handles). In a frame of another page only the word or its paragraph can be had.

## Keyboard
Opens on a tap into any field, frames included, with the page's `type` and `inputmode`; not when a script sets the focus. The text around the cursor is told, so suggestions can work. The field scrolls into sight.
Passwords come with the "hidden, sensitive" hints. **Not there:** `enterkeyhint`, because the protocol has no word for the Enter key; a field in another site's frame may stay under the keyboard.

## Video and drawing
GStreamer decodes; when the phone's decoder is switched on (`VIDEO.md`) `v4l2h264dec` is there for it, untried. Drawing goes to the graphics chip; `KITE_BROWSER_SOFTWARE=1` draws without.
**What sites hear of us** is a phone with Linux, not "X11": with that word YouTube, Facebook and others sent the pages for a computer (asked on 27 December 2026). "Desktop site" in the menu asks for those. **YouTube's page for a computer brings its own process down** (abort, a few seconds after it has loaded; on GitHub's arm64 machine, drawn in software, with nothing of ours in the page's process either: `tests/browser/probe/player.py`). The browser says that the page has stopped. So it is WebKitGTK 2.54.6 or that machine; not looked into further, the page for a phone does not do it.
**No video calls:** Debian builds WebKitGTK without WebRTC.

The list of codecs is made with the package (`DEBIAN/postinst`, and again when a plug-in is updated), so that a film in the first seconds of a new phone does not wait for it either; the browser makes one of its own when the chip has a decoder,
which was not there when the image was built.

## Printing, files, sharing
- **Print** (menu, or a page's own button; `printing.py`): WebKit makes the pages as a PDF in the sign-in's memory folder, the sheet shows them, one at a time. Printers are those Settings has, and those that say on the Wi-Fi that they are there (five
  seconds); the one used last is chosen the next time. Or "Save as PDF", into Downloads. GTK's own dialogue is a laptop's and would stand still until CUPS answers. What was printed stays with CUPS for a day, for root's eyes.
- **A page wants a photo:** Camera, the photos on the phone (by month, to look at) or files. Camera then has a window of its own that asks "Use this photo?" (`kite-camera --for`); what it takes lies in the folder of things that are only there to be handed on, not among
  one's photos, and goes after a day. `capture` is not told by WebKit; `page.js` does, and the sheet says so.
- **Downloads** are listed again after a restart (`browser.db`; 200, half a year, not the private ones, and of what has come only the site it is from). One the end of the browser has cut off says so, its beginnings are gone, and a tap tries again: from the
  start, WebKit cannot go on in the middle. What a form has sent, or a page made itself, cannot be asked for again. "Clear browsing data" clears the list with the history.
- **What opens what:** as in Files (`kitemedia/launch.py`): the usual app, archives in Files, else a sheet with the way to App Centre. `image/check-rootfs.sh` asks the image for 40 kinds. Nobody here opens Word's, Excel's and PowerPoint's files, e-books and
  MIDI. An app that is opened from here lives in a scope of its own.
- **Share** is the shell's sheet, by the call every app uses (`kite-share --text`).

## Tests
`.github/workflows/browser.yml`, arm64, on every push that touches the browser:

| What | Where |
|---|---|
| Addresses, memory plan, store, a full disk | `tests/browser/test_address.py` (runs anywhere) |
| The engine against servers with made-up sites and certificates: blocking, https, cookies, processes and sites, pausing, letting go, crashes, 50 tabs, sandbox, address bar | `tests/browser/engine_test.py` |
| What a page's process is kept from, tried from inside it, with a real PipeWire; what plays, on the lock screen | `tests/browser/apart_test.py`, `taken_over.c` |
| Printing to a real CUPS and a printer that is a program, photos, downloads, sharing, the box of HTTP, fraud, YouTube's player | `tests/browser/phone_test.py` |
| Web apps in the whole program: looked at without a window, connected, hostile sites, a jar each, what it costs; `real:HOST` looks at the internet's own | `tests/browser/webapps_test.py`, `chat_site.py`; records: `test_webapps.py` |
| A chat as a web app: paused by KiteOS, a message, the check-in, its notification, a finger on that | `kiteos/src/tests/life/vm`, `test_web_chat` (`life.yml`) |
| Fields and KiteOS's keyboard, with a finger | `tests/browser/ime.py` |
| Saved passwords: the file, a power cut after each step, a full disk, other browsers' files | `tests/browser/test_passwords.py` |
| ... in the whole program, with a finger and a real keyring, on honest and hostile pages | `tests/browser/passwords_test.py`, `signin_pages.py` |
| ... the PIN through a real polkitd and PAM | `tests/browser/pin_test.sh` |
| Every screen, light, dark, 160 % words, with the kit's measured checks | `tests/browser/screens`, `screens.sh` |
| A finger dragging in a sheet, on the tabs, and a handle of chosen words | `tests/browser/drag_test.py` |
| The whole program: tabs at rest, the way from a web app to the browser and back | `tests/browser/app_test.py` |

`tools/browser-bench` has the memory measurements, `tests/browser/probe` single questions to the engine (`film`, `hiding`, `flash`, `textures`, `processes`). `tools/local browser OUT film engine screens=menu,find` runs some of them on
the laptop; all pictures at once and the fields need more memory than a test may have there: GitHub.

## First day on the phone
1. `python3 tools/browser-bench/phone.py`, about ten minutes, nothing else open. It prints what 1, 3, 6 and 10 tabs cost with and without the graphics chip, counted three ways, and the frames while
   scrolling. Write the numbers into this file. Before switching to `KITE_BROWSER_SOFTWARE=1`, look at what the compositor holds
   (`tests/browser/probe/textures.py`): each frame of a page is then copied to the chip.
2. Text fields, a video, a call to a neighbour's web server without https, a real bank page to look at, not to use.
3. Leave the browser for a minute, come back; open 20 tabs of ordinary sites; `kite-life status`.

## Not done
- A key of the owner's could sign lists that KiteOS itself collects. Not needed for safety as said above; it would hide from the lists' makers which phones ask.

## Audits
The fourth, independent round is in `handover/audit-browser.md`.

| Round | Question | Found, all mended |
|---|---|---|
| 1, by the track | what can a page do? | a tab kept its process across sites (the engine must be asked); a page could stand for a moment under the address of a site that did not load; questions named the address asked for, not the asker; a link to another site opened inside the page's process; private tabs left Shields and zoom of a site on the disk; one frame's empty field could hide another's unsent text |
| 2, by the track | does it hold in daily use? | WebKit kept up to 30 left processes; tabs were not paused at all in the finished program; a tab could be stopped with its neighbour while on screen; 2 MB of pictures written after every page; an answer to a certificate warning could count for another site; an update of the engine under a running browser; a full disk; hiding rules (above) |
| 3, by its second keeper, who had not written it | what can a hostile page reach; what do private tabs leave behind? | hosts opened without encryption stood in a rules file on the disk, private ones too, for good; WebKit wrote every file's whole address onto it, from private tabs too; a wrong certificate could be passed where the site forbids it; a frame that wants its stored data asked under the page's name; answers counted for every port; a web app that had led elsewhere hid its address after scrolling; private notifications; the icons' database kept the history that was deleted; a sheet's switch could count for the page that had taken the place of the one it named; "Leave this page?" could be used to hold somebody; WebKit lets pages write GStreamer's list of plug-ins, which other apps load from: a way out of the sandbox for a page that has taken over its process. No other way found from a page to the browser, its files or another site's process |
| 4, independent, two rounds | security, privacy, use, speed | `handover/audit-browser.md` |
| 5, of the saved passwords, two rounds by their writer | what can a hostile page, form or program get or find out? | `handover/passwords.md` |
| 6, of the saved passwords, by two others, each two rounds | the same, and what is lost | `handover/passwords.md`, `handover/passwords-audit.md` |
