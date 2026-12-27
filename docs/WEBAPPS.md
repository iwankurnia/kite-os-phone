# Web apps

The owner, 27 December 2026: "since we rely on web apps for mobile apps support". On this phone a web page takes the place of the app
people know from Android. The laptops' [WEBAPPS.md](../kiteos/src/docs/WEBAPPS.md) has the research and the library `kitewebapps`; this page has what is
different on a phone, whose browser is WebKitGTK. **Nothing here has run on the phone.**

## In short
- A web app has a window, a name, an icon, **a sign-in of its own** and **a background setting of its own**: Off, Now and then, Stay connected.
- All live in the browser's one process; each has one page at most, whether a window shows it or not.
- kitelife wakes the phone for all of them at once, on the quarter hours everything else uses, and the browser looks at one after the other.
- Four chats looked at every hour are the plan; the page of each app says how often it really is, and what it costs.

## Decisions, with their reasons
**A sign-in of its own is the default; together with the browser is a choice.** Two systems have shown people two ways: Chrome on Android shares its jar with the apps made from it, Safari gives each its own and
[copies the site's cookies](https://developer.apple.com/wwdc23/10120) when the app is made ([Apple's words](https://support.apple.com/en-au/104996): nothing is shared afterwards). We do as Safari does:
- "Clear browsing data" or "Forget this site" would sign one out of WhatsApp, and to sign in again takes a second device. No app on a phone behaves like that.
- WebKit's tracking prevention deletes what a site has stored that nobody has touched for seven days of use ([WebKit](https://bugs.webkit.org/show_bug.cgi?id=211775)). A chat that is only looked at in the background would lose its
  sign-in. In an app's own jar it is off: there is one site in it, and other sites' cookies are refused as everywhere.
- Two accounts of one service are two apps.
- What surprises: a page one is signed in to asks again when it becomes an app. So its cookies come along when it is made from the browser's menu. What keeps its sign-in elsewhere (WhatsApp, Telegram) asks once more; the page says so
  ("Where the site goes by cookies"). Not done: copying the rest of a site's storage; WebKitGTK gives no access to it.
- The apps of the browser's first version stay as they are: together with the browser.

**What holds in it as in the browser.** The same code makes both (`Engine._context`): sandbox, one process for each site and tab, Shields, https first, fraud list, sound and camera guards, tracking parameters, certificates. Saved passwords
are the person's and offered by host, whichever app asks. Its own: cookies, storage, cache, HSTS, answers about camera, microphone and place, Shields and zoom of its site. No history is written. "Notifications" is a switch of the app and
the site's permission in one: the site does not ask.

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

