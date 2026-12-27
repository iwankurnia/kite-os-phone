# Web Apps: a web page as an app of its own, awake in the background when it should be

Owner, 27 December 2026: "why dont we make an apps that utize brave browser engine that already there to create web apps, I can input the url, it fetch the icon/i can assign the icon, then I can configure background worker. If I enable background worker the engine will wake up the app in the background for 3 - 5 minute periodically to let apps fetch notification or etca (you can research what is better in the internet). ... please do research and complete my idea then implement".

## What the research says
- **A closed browser gets nothing.** Web push reaches Chromium and Brave on Linux only while their program runs (web.dev, "Why doesn't push work when the browser is closed?"; Brave's forum has the same for closed web apps, also with "Continue running background apps" ticked). So something has to run, now and then or always.
- **The web's own way is no help:** Chrome's Periodic Background Sync runs at most about every 12 hours, only for installed apps with enough "engagement" (Chromium's Intent to Experiment; developer.chrome.com).
- **Phones:** Android's WorkManager repeats at most every 15 minutes, later when the battery needs it (developer.android.com); iOS gives a refresh up to 30 seconds and decides itself how often (developer.apple.com, "Choosing background strategies"). Both say: short, at the system's moments, and push where it has to be at once.
- So: a check that ends **as soon as the app is quiet**, with the owner's 3 to 5 minutes as the upper limit; the system chooses the exact moment; and a second way, always connected, for chats that must not wait.
- Others: Linux Mint's WebApp Manager and Web App Hub make launchers with a profile of their own; neither does anything in the background.

## Tried here (Brave 159, a sandbox desk, a small site)
- `--headless=new` with `--remote-debugging-pipe` (two file descriptors, no network port) and `Target.createTarget(url, background=true)`: no window; `document.visibilityState` is "hidden" and `hasFocus()` false, so sites do notify; timers keep their second; service workers run; ready after 0.4 s, gone 0.2 s after `Browser.close`; about 300 MB (PSS) while it runs; 0.8 % of a core with a page that asks its server every second.
- Notifications reach org.freedesktop.Notifications, but as "Brave", without the app's launcher, and nobody answers a click once Brave has gone.
- It calls itself "HeadlessChrome": some sites (WhatsApp Web) turn that away; the same browser must introduce itself the same way with and without a window.
- `Target.createTarget(hidden=true)` is refused over the pipe; two addresses on the command line are refused in headless mode.
- One profile cannot be used by two Braves: the window and the background must take turns.

## Design
**App "Web Apps"** (kite-shell; `kite-webapps`, org.kiteos.WebApps; in Start, found by "web app, pwa, website, url, brave"), and the program behind it `kite-webapp open|check|stop|closed ID`.

1. **Adding.** An address is typed or pasted (https added when missing; http only after a word). KiteOS looks the page up itself: name (manifest `short_name`/`name`, `application-name`, title), start address (manifest `start_url` within the scope), colour, and every icon it names (manifest, incl. maskable; apple-touch-icon; mask-icon; favicon.svg/ico). The best is taken; the others are offered; also a picture of one's own (cropped to the icon's form) and a letter on a colour. Offline or refused: name and letter icon, tried again later. Name can be changed. Everything can be changed later.
2. **Its own Brave.** Each app has its own profile, `~/.local/share/kite/webapps/ID/profile` (0700), so one can be signed in twice (work and private); caches in ~/.cache/kite/webapps/ID. Window: `--app=URL`. Launcher `~/.local/share/applications/kite-webapp-ID.desktop` with actions (Check now, Settings), icon in the person's icon folder; taskbar, Start, Recent, notifications and badges know it by that name (window's app id: find out what Brave gives on Wayland, `--class` or StartupWMClass). Links to other sites open in the usual browser if that can be done cleanly; else as Brave does.
3. **In the background**, for each app:
   - **Off** (default).
   - **Now and then:** every 5, 15 (default), 30 or 60 minutes; it ends when the page has been quiet (nothing on its way, nothing arrived and no message for 10 s, at least 20 s in all; a chat's open connection gets 30 to 60 s), at the latest after 1, 3 (default) or 5 minutes.
   - **Stay connected:** Brave stays after the window is closed, and starts with the desktop: messages at once; the page says what it costs ("about 300 MB of memory while you are signed in").
   - Common rules: one check at a time; moments shared with the shell's other work (kiteshell/checkin.py, timers aligned), never on a timer of its own per app; none while offline, behind a hotel's sign-in page, on a metered connection (a switch), while the keyring is locked (it would ask for a password out of nowhere), while the app's window is open; Battery saver: twice as rare, or not at all (choice; a connection ends unless the person wants it to stay); after waking, unlocking and coming online: soon, once. A check never wakes a sleeping computer. Memory limit and lower priority (a scope of its own, `Nice`, `CPUWeight`, `MemoryMax`); a check that hangs is ended.
   - "Check now", and a line: "Last check 14:02, 25 seconds, 1.2 MB". A site that cannot be reached or wants a new sign-in three times running says so once.
4. **Notifications.** While in the background the messages are taken over the pipe (page and service worker: `Notification`, `ServiceWorkerRegistration.showNotification`, `close`, tags) and sent by KiteOS itself, with the app's name, icon and launcher, so they stay when Brave has gone; a click opens the app (at the notification's address when it has one). With a window open Brave sends them: KiteOS gives them the app's name and icon by the sender's process. Permission is given with the app's own switch "Notifications" (on), no question by the site; off means off.
5. **Removing** asks, says that the sign-in and what the site has stored here go, and leaves nothing behind (launcher, icon, profile, cache, pins, background). "Clear its data" keeps the app.
6. **Safety.** What a site names is a stranger's: names cut and escaped, icons decoded with limits (bytes, pixels, SVG without outside references), redirects not to file: or other schemes, launchers written without anything of the site in `Exec` but the ID. The pipe is only between KiteOS and its own Brave. The same browser with or without a window: user agent and client hints as Brave's own window gives them, nothing else about it is changed. Passwords store the same as the window's (gnome-libsecret).
7. **Without Brave** (removed): says so, offers App Centre; Chromium is taken when it is there.

## How it is built (27 December 2026)

| Where | What |
| --- | --- |
| `usr/lib/kite/webapps/kite-webapp` | the program behind it: `open ID [ADDRESS]`, `check ID [--now [--tell]]`, `stay ID`, `stop ID`, `closed ID` |
| `usr/lib/kite/webapps/kitewebapps/` | `store` (records, launchers), `rules` (when, how long, what is told), `fetch`, `lookup`, `pictures`, `made`, `words`, `lock`: **no GTK and no browser in these**, KiteOS on the phone can take them as they are. `brave`, `pipe`, `page.js`, `background`, `moment`, `send`: Brave's and the desktop's |
| `usr/lib/kite/apps/kite-webapps` | the window (in kite-apphost) |
| `kiteshell/webapps.py` | the one waker, and whose window or process something is |
| `kiteshell/notify.py` | an open window's messages get the app's name (by the sender's process); the hint `x-kite-address`: a click hands the address to the app's launcher |

An app's files: `~/.config/kite/webapps/ID.json` (settings), `~/.local/share/kite/webapps/ID/` (profile, icon), `~/.cache/kite/webapps/ID`, `~/.local/state/kite/webapps/ID.json` (last check), its launcher; while something runs, `$XDG_RUNTIME_DIR/kite/webapps/ID.lock`. ID: letters and digits only ("whatsapp3f2a").

## What was found out, with the installed Brave 159 (Chromium's numbers may move; tests/webapps/run asks again)

1. **App ids.** `--class`, `--name` and CHROME_DESKTOP count for nothing on Wayland. The app id is `brave-HOST__PATH-PROFILEFOLDER`, so the *profile folder's* name is ours to choose: `--profile-directory=kite-webapp-ID`. Two apps of one address are told apart by the end of the app id, whatever page the window began with (`webapps.of_window`; the same in Task Manager and in the plug-ins' `kite-web-icon.hpp`).
2. **Messages over the pipe.** Taken in the page, in frames and workers, from `push`, after a reload. Three things to know:
   - `Runtime.addBinding` is forgotten at the next page unless `Runtime.enable` was called in that session.
   - In a service worker that waits for the debugger, `ServiceWorkerRegistration` is not there yet. It is held once more just before its first own line (`Debugger.setInstrumentationBreakpoint("beforeScriptExecution")`), and there `showNotification` is replaced. Asked "right after it runs" is too early as well.
   - A service worker that is looked at in this way is not put to sleep by Brave: it stays in memory, and events come at once.
3. **Who it says it is.** Without a window only the word "HeadlessChrome" in the user agent differs; the client hints are the same. But both ways to change the user agent (`--user-agent`, `Emulation.setUserAgentOverride`) wipe the client hints unless they are given with it. So: the browser is asked once per version what it says (`chrome://version` is a secure page and has `navigator.userAgentData`), kept in the cache; `--user-agent` for the first request of workers, the override with the hints for the rest, and the page is opened from about:blank so that its first request has them too. `navigator.webdriver` stays true: the site is told the truth there.
4. **Keyring.** Window and headless Brave choose gnome-libsecret by themselves (cookies are written "v11" by both) and read each other's cookies and storage. Locked: Brave would show the keyring's question, or start without the cookies' key. So it is asked first over the bus (`Locked` of the default collection, nothing is unlocked): locked or none made yet = no check. No secret service installed at all: neither uses one, checks run.
5. **Taking turns.** The background ends in 0.1 to 0.25 s in order (storage written), the window is there 0.6 to 1.3 s after the click on this busy laptop. Six starts at once: one browser. Brave killed: the next start 0.5 to 1.1 s. A lock left by a killed Brave, also with another computer name in it, is taken away; a Brave that lives on without its program is ended first. When kite-webapp is killed, its Brave ends within half a second (the pipe closes).
6. **Costs** (a small page with a server's events and a timer each second; PSS):

   | | processor | memory |
   | --- | --- | --- |
   | one check of a quiet page (20 s) | 1.2 to 1.5 s in all: every 15 minutes that is 0.15 % of a core | up to 390 MB for these seconds |
   | one check of a real one (32 to 98 s) | WhatsApp 6.8 s, Telegram 2.7, Teams 7.2, BBC 6.5: every 15 minutes 0.3 to 0.8 % | 410 to 600 MB |
   | WhatsApp or Telegram connected (nobody signed in) | 0.3 to 1.8 s a minute after the first: 0.4 to 3 % of a core | 390 to 570 MB |
   | connected, one app | 0.1 to 0.2 % of a core | 330 MB at first, 170 to 250 MB after some minutes |
   | connected, three apps | 0.5 % of a core together | 500 to 550 MB |
   | kite-webapp itself | nothing measurable | 22 MB |
   | the shell, with no app in the background | nothing: one file monitor | |
   | while the window is open: the sh that waits for it | nothing | that of a sh |

   Real chats are heavier. **Freezing brings nothing:** `Page.setWebLifecycleState("frozen")` is not applied to such a page (no freeze event, the same figures), and Brave throttles a hidden page by itself: after a minute its timers run once a minute, while a server's message still arrives within 5 ms.

## Decided on the way

- **Hidden for real:** the empty page Brave starts with stays in front. With it closed, the app's page counts as visible and in focus, and sites do not notify.
- **Quiet** (`rules.Quiet`) does not count what only waits for news or keeps a connection alive: a question that hangs for 10 s, a small answer from an address asked three times already, small frames of the same size at the same pace. Everything else that arrives counts, the page and its scripts as long as a piece comes every 30 s. An open connection gets 30 s to say something, 60 s when it does. Measured: a news page 21 to 32 s, a chat 70 to 100 s.
- **Rounds rest:** after a round no browser runs for as long as it took, on battery three times as long (at most a quarter of the time), whatever has come due and whatever the network does. When the chosen times cannot be kept, the app's page says how often it really is (`rules.pace`, from what each app's checks take), says "little power" only below a twentieth of the time, and offers Stay connected to one that is asked often and takes long: that costs about as much then, not less (measured above), and messages come at once.
- **"Wants you to sign in again"** once a day at most, only of an app that has told something or was found signed in, not in its first five minutes. Of a page that has only just come nothing is said before it was looked at (15 s): "Connecting…".
- **Animation frames:** a hidden page gets none, and some sites begin only after one or two (Telegram's client "k" stood still). page.js gives the first 200 without drawing anything.
- **"Connected"** is said of a site that has answered, not of an open browser: an error page, a 5xx, no network and a sign-in each have words of their own. "Nothing new" is said only of a site that has told something before.
- **A bare number** ("(3)" in the title, the icon's badge) becomes one message, "3 unread", when it has grown and the site sends no message itself. What the window showed when it was closed is known already (the taskbar writes its last title down).
- **Time** is counted by a clock nobody can set; whatever put a check off (no network, a paid connection, Battery saver, a locked keyring) is waited for by its own signal, and then it is looked at within 12 s.
- **The start** is the page that was typed when it names one, else the site's own; both are offered when they differ.
- **A greeting** ("3 new messages") that comes with the same words at each check goes to the list only from the second time on. At most 20 messages a minute.
- **Not in the background:** sound, microphone, camera, place, downloads, windows, extensions, updates of Brave's parts. Questions of the page are answered with no.
- **The window is an ordinary Brave** without the pipe. A link to another site opens as Brave does it: in a window of the app's own Brave. Handing it to the everyday browser would need the pipe (and so `navigator.webdriver`) in the window too, which some sites turn away.
- **Well-known services** get KiteOS's own drawing first (by their address, `lookup.DRAWN`), the site's icons beside it.
- **A connection that a person ends** in Task Manager stays ended for half an hour, or until its window has been open.
- **A sign-in that is asked for** counts as a failure only after a check has once been signed in.
- **Counting:** Brave's usage statistics are off in these profiles: one person with five web apps is one person.
- **Backup** has the profiles without what is fetched again (usr/share/kite/backup/excludes). The cookies' key is in the keyring, which is in the backup too; restored without it, one signs in again.

## Open

- Web push from a server (Google's service) is off in Brave as KiteOS leaves it; sites that rely on it alone say nothing while hidden. The page itself mostly does. Not tried: no real account, no real push.
- Real services were tried without signing in (docs/lessons/audit-24-webapps.md): the same pages as in a window. With somebody signed in nothing has been tried: the first thing to do on the owner's laptop.
- Brave keeps lists of its own per profile (Shields): some ten MB each once a window has been open for a while. Not measured, no internet here.
- An icon that is changed later shows in the window switcher only after the next sign-in (the plug-in keeps pictures by app id).
