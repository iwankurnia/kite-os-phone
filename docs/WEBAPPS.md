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
