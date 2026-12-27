# Audit 24: Web Apps (27 December 2026)

Subject: branch claude/web-apps at 98aa3497 (diff from 8039e45d). Auditor: a helper who did not build it. No product code was changed.
Seen on a sandbox desk with the installed Brave 159 and a small site of its own, in the tests' container with the Keeper's pretended world, and (look-up only) with plain GETs to public sites.
Files: `K` = packages/kite-shell/usr/lib/kite, `W` = K/webapps/kitewebapps.

**In one sentence:** window, look, safety and taking turns are good; but the background, which is what the owner asked for, ends too early for chats, breaks on half an emoji, and says "Nothing new" or "Connected" when it does not know.

## Mend before a release

| # | Severity | What happens | How it was seen | Cause | Mend |
| --- | --- | --- | --- | --- | --- |
| 1 | High | **A message with half an emoji ends the check or the connection**, and it and all after it are lost. Sites cut previews by length (`text.slice(0, 34) + "…"`), and that cuts an emoji in two; page.js does it itself at 2000. A check is made again once with the same end; a connection comes back after 10 s, 1, 10, then 30 minutes | real Brave: page sends such a body, then "Second": exit 1, `UnicodeEncodeError: surrogates not allowed`, no notification, state left at "running: check". The same in a tag: the message comes, writing the state then fails | W/send.py:39 (body goes to GLib as it is; the title is cleaned), W/store.py:104, 266 (UnicodeEncodeError is no OSError); W/page.js:15 | in `on_word`, make every text whole once (`s.encode("utf-16", "surrogatepass").decode("utf-16", "replace")`), `toWellFormed()` in page.js; an error in one message must never end the browser |
| 2 | High | **Chats are cut off while they still fetch.** What comes over a WebSocket does not count, so the check ends after 20 s. The owner asked for 3 to 5 minutes; WhatsApp, Telegram and Teams work over WebSockets | page with a socket, a frame each second, the message at 26 s: check "ok" after 20.1 s, 0 messages, the site sees the socket cut at 21 s. With "Stay connected" the same message arrives | W/background.py:182 with W/rules.py:106 | count `Network.webSocketFrameReceived` as life (frames under some 100 bytes that repeat are a heartbeat); a longer least time (60 s) for a page that has opened a socket |
| 3 | High | **A slow connection: the check ends before the site has loaded**, and says "ok". Any request older than 10 s counts as "waiting for news", also the page's own script | a script that takes 24 s at 40 KB/s: "ok" after 20 s, script cut at 21 s, its message never comes | W/rules.py:13, 131, 139 | the 10 s only for Fetch/XHR; documents, scripts and styles count while they last (`Network.dataReceived`), up to the limit |
| 4 | High | **"Connected since 16:24" while the page is dead.** When a connected page reloads itself while the site is away (an update of the site, a short break), Brave's error page stays: up to 24 hours without a message, and the network's return does not help | page reloads after 15 s, site ended: state "ok", "Connected since …"; site back and SIGUSR1: 0 loads in 22 s | W/background.py:380 (`stands` looks at `failed` only, which only `load()` sets); `chrome-error://` is no failure | in `on_moved`: `unreachableUrl` or `chrome-error:` sets `failed`; try again by itself with a growing pause (1, 5, 15 minutes), not only when the network returns |
| 5 | High | **WhatsApp, the owner's first example, is not found:** name "web.whatsapp.com", "The site does not say what it is called" | look-up of the real site: 400. The same request with `Sec-Fetch-Mode/Dest/Site/User` and `Upgrade-Insecure-Requests`: 200. Without the word KiteOS-WebApps: still 400 | W/fetch.py:129 | send these headers for the page (navigate/document/none); besides that, names for the services in `lookup.DRAWN` (Gmail was "mail.google.com", Calendar "Google Workspace", Teams "Teams (PWA)") |
| 6 | Medium | **"Nothing new from WhatsApp" though nobody is signed in,** or though it shows "(3)". Only an address that looks like a sign-in counts; WhatsApp and Telegram keep theirs, Outlook goes to a page of www.microsoft.com. A site that only counts (title, `setAppBadge`) tells nothing at all | page with title "(3) Chat" and `setAppBadge(3)`: "ok", 0 messages; the rules asked with the services' addresses. With real accounts: unproved | W/words.py:35, W/rules.py:193, W/page.js (no badge, no title) | take `setAppBadge` and "(n)" at the title's start: more than at the last check is one message "3 unread"; and say "It was looked at, and it sent no message" instead of "Nothing new" |
| 7 | Medium | **The clock put back stops all checks** until the old time is reached; a new shell does not help. `rules.is_due` knows the case, but nobody asks it | Keeper: clock 30 days back: 0 checks in 6 hours, next in 29.8 days; the same after a restart of the shell, and for `not_before` | W/rules.py:66 (`due`), K/shell/kiteshell/webapps.py:247 to 249 | in `due`: a `when` later than now counts as now; the same for `not_before` |
| 8 | Medium | **"Disconnect" in Battery saver, or a paid connection: up to 30 minutes until it is connected again.** KiteOS's own ending is taken for a person's in Task Manager | Keeper: 1750 s after Battery saver went off, 1800 s after the paid connection went | webapps.py:404 (`ENDED` for each code 0) | remember on the link that we ended it ourselves; then no pause. For checks the same: up to 3500 s after a paid connection (`put_off`): forget `not_before` when metered or saver ends |
| 9 | Medium | **The address typed is not the one that is added.** The manifest's start replaces it: www.bbc.co.uk/news becomes www.bbc.co.uk/. Only a small grey line says so. The part after # is lost always, though the code means to keep "#/" | look-up of the real site; `address("https://site.org/#/inbox")` gives "https://site.org/" | W/lookup.py:193, 54; W/fetch.py:183 (`quoted` drops it) | keep what was typed when it has a path of its own, and offer the site's start beside it ("Start at: this page / the site's first page"); let `quoted` keep a fragment |
| 10 | Medium, unproved | **Too much memory ends everything, silently.** `own_scope` leaves out `OOMPolicy=continue`, which kite-run-app and appscope set for this very reason: systemd would end the whole scope with SIGTERM, kite-webapp calls that "opened" (exit 0): no failure is counted, a connection stays away for half an hour | read, and the Keeper with that ending: nothing told. The desk has no systemd, so the limit itself (0.7 to 2 GB) was never in effect in any test | W/background.py:314 | add the property; a renderer that dies then is "broken", as `on_crash` has it. Then once on a real laptop with a heavy page |

## Smaller

| # | What | Where | Mend |
| --- | --- | --- | --- |
| 11 | Three apps at 15 minutes with 40 s each: 156 wake-ups a day instead of 96, and 87 checks each instead of 96. The second and third count from their own start, miss the shared quarter by more than 60 s and wake alone | rules.py:10, 66 | count a round from its first check (one `when` for the round) |
| 12 | Twenty apps every 5 minutes: some get half as many turns as others when the round is longer than the step | webapps.py `due` | sort by the oldest check |
| 13 | "Soon, once" after unlocking (WEBAPPS.md) is not there: a connection asks again after 600 s, a check at its next moment | webapps.py:404 | wait for the collection's PropertiesChanged, or change the document |
| 14 | An app at account.…, id.… or auth.… counts as "asks for your sign-in" at each page but its first | rules.py:193 | only when the host is another one than the app's |
| 15 | A connection shows pictures of twelve people, then none for the rest of the day | background.py:236 | forget the oldest; a limit per minute |
| 16 | SIGTERM while Brave is asked who it is (the very first check, the window opened meanwhile) leaves a folder kite-webapps-* in /tmp: 3 of 9 tries | brave.py:153 | set the signal handlers before `Page()`; or a fixed folder in the cache |
| 17 | `<meta refresh>` from an https page to http or a home address is followed; for redirects https to http is refused. One GET without anything in it. By reading only | lookup.py:234 | the same rule as in `fetch.get` |
| 18 | In "Use an address without a safe connection?" Enter says yes | kite-webapps `look` | Cancel as the default |
| 19 | "Stay connected" also stays in Battery saver unless one chooses otherwise. It says so honestly; as a default it is against "battery first" | store.DEFAULTS | "Disconnect" as the default for Stay connected |

## What held
- **Site against KiteOS:** the way out is not visible in the page, a frame, srcdoc or a sandboxed frame. A page that replaces JSON.stringify can only send what it may send anyway; javascript:, file: and another origin's address are dropped, markup is shown as text.
- **Sandbox:** no --no-sandbox; seccomp 2 and no_new_privs in every renderer, with and without a window. The pipe is in kite-webapp, Brave's start script and Brave's main process, in no zygote, renderer or helper process. No network port.
- **Files:** all folders 0700, launcher 0644 without anything of the site in Exec. Removing during a check left only `checks.lock`, which all apps share.
- **Turns:** window opened 0 to 8 s after a check began, nine times (three more do not count: the test page was an error and the check had ended): always one browser, the window within 1.4 s. Spoiled Local State, Preferences and Cookies: it opens. Home full to the last byte: the check ran, the window came.
- **Nothing set up:** no job, no timer, one folder watched.
- **notify.py:** a new sender called Brave costs 5.7 ms with a web app there, 2.2 without; other apps 2 to 4 ms. A Brave without a web app's profile keeps its name.
- **Window:** light, dark at 125 % with large text, 400 px; Arabic, Chinese, long names: nothing cut, no fault found by `desk check`. Wording plain.
- **Look-up, real sites:** Teams, Outlook, Telegram, BBC, Reddit, Discord: name (Teams with "(PWA)") and icons found in 1 to 7 s.
- 192 tests of web apps, notifications and taskbar pass (test_webapps_background and _window were not run again).

## Not proved
- **Real sites in Brave.** The desk has no network by design, and no way was made around it. So whether WhatsApp, Teams, Outlook and Telegram show the same page without a window is open. What differs for a site: `navigator.webdriver` is true, no WebGL (--disable-gpu), screen 1440 x 900. Look here first on the laptop.
- Memory limit, real sleep, real metered connection, Battery saver by the real switch. No heavy page was run, as without the scope nothing would have held it on this laptop.
- High contrast, a finger, and keyboard only beyond opening, looking up and Enter. Task Manager, Start and the window switcher: only the builder's tests.
- Brave updated or removed while it runs.

## Mended (27 December 2026, by the builder)

Tests that fail without the mend: tests/shell/test_webapps_{rules,background,keeper,lookup,store,window}.py, test_checkin.py; with the real Brave: tests/webapps/run.

| # | | How |
| --- | --- | --- |
| 1 | mended in ed929a51 | `store.whole()` makes every text from a page whole (pairs joined, halves replaced, control and turning signs gone) before the bus, a file or a comparison; `toWellFormed` in page.js; `store.write` cannot fail on half a character; an error in one message is noted and the next is taken. Looked through: message, tag, address, title, manifest (names, start, icons, data: addresses), state and launcher |
| 2 | mended in ed929a51, 70fad8ed | frames and pieces of answers are life unless they are small and come again at the same pace; an open connection gets 30 s, one that says something 60 s; also in dedicated and shared workers. The auditor's page: 60.5 s, its message comes |
| 3 | mended in ed929a51 | page, scripts and styles are waited for while something arrives in 30 s; only questions (fetch, XHR) without an answer count as waiting after 10 s; the navigation itself may take the person's whole time. The script of 24 s: 34 s, its message comes. A page that is quiet: 20 to 21 s as before |
| 4 | mended in ed929a51 | an error page is noticed at each navigation, a 4xx/5xx by asking the page (`Page.look`); tried again after 10 s, 1, 5, 15 minutes, at once when the network is back (SIGUSR1), not while there is none (SIGUSR2: "Waiting for your connection to come back") |
| 5 | mended in ed929a51 | headers, language and user agent of the installed Brave (`brave.learn`); names in `lookup.CALLED` |
| 6 | mended in ed929a51, 70fad8ed | `setAppBadge` and "(3)" at the title's start: more than before and no message of the site: one message "3 unread". "Nothing new" only from a site that has told something before; else "It showed no message ... If you are not signed in there, open it". A field for a password or name, or another site than when it last told something (Outlook), is a sign-in |
| 7 | mended in ed929a51 | ages instead of times of day, by CLOCK_BOOTTIME; `checkin.after()` and `every()` go with a clock that is set (that helps the backup too) |
| 8 | mended in ed929a51 | `Connection.ours`; what was put off for a reason is looked at 12 s after the reason is over |
| 9 | mended in ed929a51 | what was typed stays when it names a page; both starts are offered; "#..." is kept |
| 10 | mended in ed929a51 | `OOMPolicy=continue`. The limit itself still has not been in effect in a test (no systemd in desk and container) |
| 11, 12 | mended in ed929a51 | a round counts from its first check; who waited longest is first (96 wakings a day for three apps, twenty apps take even turns) |
| 13 | mended in ed929a51 | the keyring's CollectionChanged/PropertiesChanged. Seen from the real gnome-keyring when it is locked; the opening by PAM was not tried |
| 14, 15, 16, 17, 18, 19 | mended in ed929a51 | as proposed. 19: "Disconnect" in Battery saver unless the person chooses otherwise |

**The number as a badge of its own: left out.** Badges show unread notifications, and "3 unread" is one of them. A second number would be wrong as soon as the messages are read on the phone, until the next check, and nothing in KiteOS could clear it.

### Real sites, without signing in (Brave 159, a container of its own with network, fresh profiles, nothing pressed or typed)

Each compared with an ordinary window (picture under Xvfb): **the same page every time, never "browser not supported"**.

| | What it shows | Loaded after | The check | Received | Processor (*) | Memory at most | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| web.whatsapp.com | "Scan to log in" | 1.6 s | 69 to 71 s | 7.9 MB | 2.2 to 3.0 s | 575 MB | no message |
| web.telegram.org/a | "Log in to Telegram by QR Code" | 2.5 s | 98 to 101 s | 0.9 to 1.8 MB | 1.3 to 1.7 s | 340 to 430 MB | no message |
| web.telegram.org/k | nothing at first, see below; then "Log in by QR Code" | 2.4 s | 86 s | 1.6 MB | 1.7 s | 430 MB | no message |
| teams.microsoft.com | Microsoft's sign-in | 3.8 s | 44 s | 13.5 MB | 3.5 s | 600 MB | asks for the sign-in |
| outlook.office.com | Microsoft's sign-in | 1.8 s | 40 s | 2.5 MB | 1.6 s | 340 MB | asks for the sign-in |
| outlook.live.com | Microsoft's page about Outlook | 0.6 s | 41 s | 12.9 MB | 3.1 s | 400 MB | no message |
| bbc.co.uk/news | the news | 2.3 s | 21 s | 3.5 MB | 2.6 s | 260 MB | no message |

- (*) **Too low:** counted from the ended children only, and Brave does not hand on what its own helpers used. Read from /proc: WhatsApp 6.8 s, Telegram 2.7, Teams 7.2, BBC 6.5.
- **Found: Telegram's second client (/k) stood still** without a window: no connection, an empty page. It waits for two animation frames, and a hidden page gets none. page.js gives the first 200 (70fad8ed). Which of the two clients one gets is Telegram's choice.
- **Found: the first check right after the network came up said "unreachable" after 0.6 s.** It tries once more after 8 s now.
- `navigator.webdriver` is true and there is no WebGL; none of these sites minded before the sign-in.
- **Still unproved:** all of this with somebody signed in: whether they tell their messages, and how long a check with real chats lasts.

## Second look (27 December 2026, by the auditor, at ae81afe0)

The same reproductions again: the real Brave on the desk, the Keeper's pretended world, look-ups of the real sites. 253 tests pass (check-in, web apps without _window, notifications).

| # | | Seen now |
| --- | --- | --- |
| 1 | holds | both halves of an emoji and the tag: message and "Second" come, "ok" |
| 2 | holds | the socket page: 60.9 s, its message comes. Small frames at an uneven pace go on to the person's limit |
| 3 | holds | the script of 24 s: 36 s, its message comes |
| 4 | holds | "does not answer since", connected again by itself within 12 s of the site's return; 503: said so (that the tries grow rarer is by reading) |
| 5 | holds | the real WhatsApp: name and icons; Gmail, Google Calendar, Teams by their names |
| 6 | holds for checks, **not for "Stay connected"** | "3 unread" once, not at the second and third check. See 20 to 23 |
| 7 | holds | clock 30 days back, 30 on, 72 minutes back, each also with a new shell: 24 checks in 6 hours |
| 8 | holds | 4 s after Battery saver or the paid connection; a check after 12 s |
| 9 | holds | both starts are offered, the typed one first; "#..." stays |
| 10 | by reading only | the property is there; no systemd in desk or container |
| 11, 12 | hold | three apps with 40 or 90 s: 95 to 96 checks each; twenty apps: even turns. See 24 |
| 13 | holds in the Keeper | 4 and 12 s after the keyring's signal; a real unlocking was not tried |
| 14, 16, 18, 19 | hold | 16: five openings during the very first check, nothing left in /tmp |
| 15, 17 | by reading | |

### New

| # | Severity | What happens | How it was seen | Cause | Mend |
| --- | --- | --- | --- | --- | --- |
| 20 | Medium | **"Wants you to sign in again" at every reload of the page** (Stay connected). A sign-in page that renews itself tells it again and again | page with a password field that reloads each 24 s: three notifications in 80 s | background.py `on_moved` sets `asks = False`, so `stands` writes "ok" and `told = False` until `look()` 15 s later | after a load nothing is known until the first `look()`: write neither "ok" nor `told = False` before it |
| 21 | Medium | **The same message for an app where nobody was ever signed in**, seconds after it was added with "Stay connected" | form that appears after 3 s: first "Connected", 15 s later "wants you to sign in again" | the same early "ok" sets `inside` | as 20 |
| 22 | Medium | **"3 unread" does not come while connected** when the site says it in its title only. Brave reports a title (`targetInfoChanged`) at navigations, not when a script changes it | title "(3) Chat" after 8 s: nothing told in 80 s; the event with that title came only at the reload after 25 s. The pretended Brave of the tests does send it | background.py `on_info`; `look()` takes the title without `counted()` | tell the title from page.js (MutationObserver on the title). Then mind titles that blink ("(1) Chat", "Ann wrote"): a count that goes and comes back within a minute is no news |
| 23 | Low | **"2 unread" again after each closing of the window**, for a site that counts on its icon only | `setAppBadge(2)`: told at the first check, and after both of two openings | rules.py `closed_with`: a title without a number counts as 0 | when the count came from the icon last time: -1 (not known) |
| 24 | Medium | **No pause between rounds, and nobody is told.** What takes longer than the interval begins again at once | with the builder's times, WhatsApp, Telegram, Teams, Outlook every 5 minutes: a browser runs 83 % of the day (every 15: 27 %). Twenty apps with 80 s: 88 % at 15 minutes, 96 % at 5, up to 53 minutes without a pause; each app's turn comes after 27 to 30 minutes, though the page says "every 5 minutes" and "little power" | webapps.py `plan` | rest at least as long as the round took; when the interval cannot be kept, say how often it really is, and offer "Stay connected" or a longer one |
| 25 | Low | A site that answers 404 or 403 and works all the same (some one-page apps) is "not reached": told after three checks, loaded anew every 15 minutes when connected | page with 404 whose message even came: "unreachable" | background.py `look`, status >= 400 | only 5xx, 408, 429; or none when the page has told something or opened a connection |
| 26 | Low | A search for people with `autocomplete="username"` counts as a sign-in. Newsletter, search and hidden password fields do not | "signed-out" | background.py `LOOK` | username only together with a password field or in a form of its own |
| 27 | Low | In titles and app names the newest emoji (Unicode 16) vanish and England's flag turns black; texts are whole: Arabic, Hebrew, families, skin, flags unchanged | `clean("face 🫩")` gives "face" | store.py `clean`: categories Cn and Cf | let Cn and U+E0020 to E007F pass |
| 28 | Low | The two "Starts at" choices are 20 px high, 2 px apart: small for a finger. In high contrast the empty one is a pale grey disc without an edge | `desk check`, pictures | kite-webapps `offer_starts` | rows of 32 px or more; an outline in kite-ui-contrast.css |
| 29 | Low | A network signal in the first tenth of a second ends a connection that is just starting; it is back after 10 s | SIGUSR1 after 0.05 s: exit -10; after 0.2 s and later: nothing | the handlers come with `run()` | ignore both signals as the first thing in kite-webapp |

### Attacked, and it held
- **Network gone and back every 5 s for an hour:** 15 checks at a step of 5 minutes, one connection throughout, no timer left over.
- **Endless pages:** advertisements, a film, uneven small frames: ended at the person's limit (3 minutes) or before. Regular pings: 61 s; small questions every 2 s: 20 s. The rules alone, with made-up events; of these only the uneven frames also with the real Brave (still running after 120 s, when the test stopped it).
- **Signals to somebody else:** a child's number stays taken until the shell has heard of its end, and an adopted one is followed by a pidfd. By reading; the gap left is some milliseconds.
- **200 animation frames:** a heavy canvas loop had them within 0.55 s, then rests (201 in 9 s).
- **checkin.py:** "in an hour" stays an hour when the clock goes 30 days back or 60 on; "at" keeps the clock's time. Its only other user is the backup's reminder, which wants the first. Sleep is counted by both clocks alike (by reading: no real sleep was tried).
- **Keyboard only:** from Start to a finished app and its settings, everything reached in order; Escape goes back; Enter on both questions means Cancel. **Finger:** rows, switch, drop-down, the three ways, scrolling. **High contrast:** readable, ring visible, but for 28.

Still open: anything signed in, real sleep, the memory limit, how much a second and third WhatsApp check downloads (7.9 MB the first time; at that rate 760 MB a day).

## Second look, mended (27 December 2026, by the builder)

| # | | How |
| --- | --- | --- |
| 20, 21 | mended | a page that has only just come is not known: neither "connected" nor a sign-in is written before `look()` (`Page.sure`); one that loads itself again is taken for what it was. `rules.may_say_signed_out`: only after a message, a number or an earlier signed-in look, not in the first five minutes, once a day |
| 22 | mended | page.js watches the title element and tells a number when it grows, and a smaller one when it has stood for a minute (seen at the next change of the title, no timer) |
| 23 | mended | `on_icon`: then a window's title without a number says "not known" |
| 24 | mended | `Keeper.rest`, `rules.pace`; twenty apps of 80 s: under 26 % of the time on battery, under 51 % on mains, turns even. The page's words: `words.explained`, `better_connected`. Measured: connected is not cheaper than every 5 minutes, but about the same; so the hint says that |
| 25 | mended | 5xx, 408 and 429 only, and not when the page has told something |
| 26 | mended | a name counts in a form of its own only, not in a search |
| 27 | mended | unassigned characters and flag tags pass, noncharacters do not |
| 28 | mended | rows of 36 px; check boxes and radio buttons have an edge in high contrast, in every KiteOS app (kiteui, above gtk-apps.css) |
| 29 | mended | both signals are ignored from the first line of kite-webapp, and the shell sends none in a connection's first 2 s |

Tests: tests/shell/test_webapps_{background,keeper,rules,store}.py, tests/webapps/run ("numbers and sign-ins while connected").
