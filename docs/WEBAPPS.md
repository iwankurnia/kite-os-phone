# Web apps

The owner, 27 December 2026: "since we rely on web apps for mobile apps support". On this phone a web page takes the place of the app
people know from Android. The laptops' [WEBAPPS.md](../kiteos/src/docs/WEBAPPS.md) has the research and the library `kitewebapps`; this page has what is
different on a phone, whose browser is WebKitGTK. **Nothing here has run on the phone.**

## In short
- A web app has a window, a name, an icon and **a background setting of its own**: Off, Now and then, Stay connected.
- All live in the browser's one process; each has one page at most, whether a window shows it or not.
- kitelife wakes the phone for all of them at once, on the quarter hours everything else uses, and the browser looks at one after the other.
- Four chats looked at every hour are the plan; the page of each app says how often it really is, and what it costs.

## Decisions, with their reasons
**Signed in together with the browser; its own sign-in is a choice, for a second account.** The owner, 27 December 2026, after an evening with one browser for each app on a laptop: "each app should sharing runtime and session with brave, like brave web apps".
(On the first day it was the other way round here, as Safari does it; apps from then stay as they are.)
- Signed in in the browser is signed in in the app, and the other way round. Its cookies and storage are there once, not once for each app.
- **Clearing the browser's data signs these apps out.** The sheet that clears names them, and so does "Forget this site when I close it".
- **Tracking prevention would have signed out a chat that is only looked at:** WebKit deletes what a site has stored that nobody has touched for 30 days of use (7 after a link with a tracker's mark in it), and counts taps only
  (`ResourceLoadStatisticsStore.cpp`, 2.54). So a look counts as use of its site (`Engine.in_use`): the date is written where WebKit keeps it, for the sites of apps that do something in the background and for no others. WebKitGTK has no call for that.
  Tested with a date of 60 days ago: the app's storage stays, another site's goes. If a later WebKit keeps it elsewhere nothing breaks but this, and the test says so. What it costs in privacy: `BROWSER.md`, "Shields".
- **The same address a second time** needs its own sign-in: two pages of one account throw each other out. The page says that the first is there and offers the other way only.
- With its own sign-in one signs in there once more, in a jar of its own where tracking prevention is off (there is one site in it). "Notifications" of an app that shares the browser's sign-in gives its site the permission; switched off, the app is silent and the browser's tabs stay as they are.
- **A look is no visit:** what a page does while nobody sees it stands in no history.
- **Later:** profiles as on the laptops (`kiteos/src/docs/WEBAPPS-SHARED.md` from 2026.12.25): "Work" with several apps in one second session, named, moved, cleared together. `Own` is that already for one app; what is missing is the page, and records that name a profile.

**A question of a page that nobody sees waits** (place, camera, microphone) until the app is opened, and is not taken for a "no". **A connected page whose process ends** is loaded again, twice in ten minutes at most; until it is there "Connected" is not said.

**What holds in it as in the browser.** The same code makes both (`Engine._context`): sandbox, one process for each site and tab, Shields, https first, fraud list, sound and camera guards, tracking parameters, certificates. Saved passwords
are the person's and offered by host, whichever app asks. An app with its own sign-in has for itself: cookies, storage, cache, HSTS, answers about camera, microphone and place, Shields and zoom of its site. "Notifications" is a switch of the app: the site does not ask.

**One page for each app, in the browser's process.** A second page of a chat throws the first one out ("WhatsApp is open in another window"). So a look at an app whose window stands behind others goes on with that very page: it leaves its window for the
time (its picture stands there) and comes back into it. With a process for each app the interface, WebKit's libraries and its network process would be there for each: about 110 and 30 MB, measured with nothing open.

**A page must know that nobody looks.** WebKitGTK calls a view hidden that no window shows; one in a window behind others counts as visible, and sites then say nothing. Its first animation frames come from us (`app.js`), else Telegram's
second client never begins; and it gets a phone's size, else it is 0 wide.

**When a look is over** say the laptops' rules (`rules.Quiet`): 20 s at least, 10 s of quiet; an open connection gets 30 s, one that says something 60. WebKit tells of requests, not of WebSockets: `app.js` counts their pieces. What a worker does nobody can see,
so a page with one gets the minute. Limit: two minutes unless one chooses otherwise.

**The waker is kitelife** (`kitelife/webapps.py`). At a check-in it hands the browser one app after the other and keeps the phone awake meanwhile; nobody has a timer of their own, and no process runs in between (the browser ends when no window is open and nothing
stays connected). Rules on top of the laptops':
- An hour is the default, not a quarter of one; 15 minutes, 30 and three hours can be had. With the screen off it is never oftener than the phone's own check-ins, which grow to an hour (`BACKGROUND.md`).
- An app that is nearly due goes along with the others, so that it does not wake the phone by itself.
- After a round nothing runs for ten times as long as it took (laptops: three times). The app's page says how often it really comes to.
- No network: they count as looked at, and are looked at once 12 s after there is one again. Mobile data counts as a network like any other (one switch in each app): a phone is mostly on it.
- One that was cut off is done again once, after the others. "Look now" goes past the rest.
- Before the first sign-in after a restart nothing runs: there is no home to look into. Saved passwords are not touched by any of this, so nothing asks for the keyring.

**Stay connected does not keep the phone awake.** A phone that never sleeps is empty in a day. While it is awake or charges a message comes at once; asleep, whatever wakes it (a call, the network where the chip can) lets the page go on, and a check-in at least once an hour
looks whether the connection still stands. The page says that. Whoever wants it otherwise has "Always runs" for the browser in Settings > Apps, which does hold the phone awake.

**What goes first when memory is short:** pages kept only for the next look, then tabs, longest unseen first; a connected app's page last, and only when programs stand still.

**Firefox OS and KaiOS** are why one waker does all of it, one at a time and with a limit: broadcasts that started twenty apps at once, and apps ended in the middle of a message, are in their bug reports (`kiteos/src/docs/lessons/web-apps-phone.md`).

**There is no push.** WebKitGTK has no `PushManager` (asked: 27 December 2026). A push service of the phone's own (UnifiedPush and the like) would help only sites that support it, and none of the chats people want does; the owner decided against one on 21 December.

## Where it is

| | |
|---|---|
| `kitewebapps` (kite-shell) | the laptops' library: records, launchers, look-up of names and icons, rules, words. New for both: `share.py` (words shared into an app), `host.json` (a computer with another browser says how its launchers begin and what stands there at first) |
| `kitebrowser/behind.py` | an app's page without a window: a look, a connection, its messages |
| `kitebrowser/webapps.py`, `apppages.py` | the records' side in the browser, those of the first version; the pages: all apps, adding one, one app |
| `kitebrowser/engine.py`, `Own` | an app's own jar |
| `share/app.js` | runs in the pages of web apps among their own scripts. It talks to `page.js`'s world by an event with a random name; the page sees no object of ours |
| `kitelife/webapps.py` | whose turn it is, a round, the browser's life while something stays connected |

`kite-browser --app=ID [ADDRESS]`, `--check=ID`, `--webapps[=ID]`, `--background`. On the bus: `org.kiteos.Browser.WebApps1` (`Check(id, tell) -> result`, `Connect()`), `org.kiteos.Life1.CheckWebApp(id)`.

## Messages
Under the app's name and icon, sent by KiteOS, so they stay when the browser has gone. Their address ends in `#kite-note-N`: when the page that sent it is still there it hears of the tap (`notificationclick`), else the app opens at the address the message named.
The same greeting at each start goes to the list only; twenty a minute at most; a number in the title or `setAppBadge` becomes "3 unread" when no message says more. Home's badge counts what stands in the shade, as for every app.
What a site sends through its service worker comes as the app's when the page sends it; **one that the worker sends by itself** WebKit shows without asking us, under the browser's name. Without push nothing starts a worker by itself, so this should be rare.

## What it costs
Measured on 27 December 2026. **The laptop's cores are several times faster than the phone's**: read the processor time as "at least".

| `tests/browser/webapps_test.py` | arm64 machine of GitHub ([52114959244](https://github.com/iwankurnia/kite-os-phone/actions/runs/52114959244)) | laptop |
|---|---|---|
| One look at a small chat (60 s, one connection): processor | 0.17 s | 0.3 to 0.7 s |
| ... memory of the whole browser at most, and after it | 278 MB, 217 | 231 to 254, 167 |
| Three apps one after the other: processor, memory at most | 0.49 s, 300 MB | 0.8 s, 254 MB |
| Connected, one small chat | | 242 MB, 30 ms of processor in 30 s |
| A message over an open connection, until it stands in the shade | | under 0.1 s |
| Between looks | no process, no timer: the browser ends 20 s after the last one | |

**The internet's own sites, nobody signed in** (laptop, `tools/local browser OUT webapps=real:HOST`; memory is the whole browser's, some 140 MB of it without any page):

| | One look | Processor | Memory at most | As a page on a phone |
|---|---|---|---|---|
| WhatsApp | 74 to 79 s | 10 s | 600 to 630 MB | wider than a phone: comes at 60 % size, then the sign-in fits. Its two columns after it: not seen |
| Telegram /a, /k | 64 s | 2.3 s, 3.8 s | 354, 422 MB | made for phones |
| Teams | 68 s | 14 s | 834 MB | turns phones away ("your browser version isn't supported"); so it asks for the page for computers by itself. Then its sign-in begins |
| Instagram | 27 s | 4.9 s | 466 MB | fits |
| Discord | 68 s | 6.4 s | 645 MB | its sign-in fits |
| BBC News | 22 s | 6.6 s | 570 MB | leads from bbc.co.uk to bbc.com, so the bar stands there |
| outlook.live.com | ended after 14 s | 7.5 s | 814 MB (1.8 GB before there was a limit) | its page for strangers fills the memory, in a window too (1.7 GB after 12 s; drawn in software). Not looked into: WebKit's or the page's |

**A night with four chats, made up** (`kiteos/src/tests/life/test_webapps.py`: 70, 95, 45 and 40 s a look, every hour): the phone is woken 9 times, 36 looks, **37 minutes awake in 8 hours**, 8 % of the night. Asked for every 15 minutes the rest after each round makes it 7 rounds and 42 minutes.
What that is in per cent of the battery only the phone can tell: `LastNight` in Settings > Battery has it in the morning.

**A page that nobody sees and that grows** is ended at a sixth of the phone's memory (600 MB). It is looked at every 2 s while a check runs; some grow by a gigabyte in between, so the kernel is told to end this process first. Films do not play in it.

## Proven, and not
| | Where |
|---|---|
| Looked at without a window, quiet or not, its message, its address, a tap on it (page there, page gone), behind another window without a second load, connected, its process killed, half an emoji, a flood, a greeting, a bare number, a sign-in, no answer, a jar each, removal, the browser ends | the real browser, x86 and arm64: `webapps_test.py`, `chat_site.py` |
| Paused by KiteOS, a check-in, the message in the phone's own shade, a finger on it, paused again | a virtual machine: `test_web_chat` in [52114956236](https://github.com/iwankurnia/kite-os-phone/actions/runs/52114956236) |
| Whose turn it is, rests, a clock that is set, Battery saver, paid connections, cut off, a browser that keeps ending | `test_webapps.py` (life), a played browser |
| Those of the first version, launchers, words shared | `tests/browser/test_webapps.py` |

**Not tried anywhere:** any real service with somebody signed in; whether WhatsApp's page after the sign-in can be used at this width; a real sleep with a connection standing; mobile data.

## First day on the phone
1. Add Telegram from Web Apps, sign in, set it to "Now and then", close it, "Look now": how long, and what `kite-life status` says meanwhile. Then WhatsApp.
2. Write to oneself from another device, leave the phone dark for an hour: is the message there, and when did it come?
3. "Stay connected" for a night, "Now and then" for the next: per cent in Settings > Battery, both.
4. Open the app from its message, with the app closed and with it open behind another.
