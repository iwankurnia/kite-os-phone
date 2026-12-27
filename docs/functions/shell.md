# What the shell, the first start, the lock, the keyboard and the browser offer

Audit of 26 December 2026, from the code and the pictures. Paths without a folder: `kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/phoneshell/`; `kiteshell/` is the laptop's,
used as a module. Tests: `together` = tests/mobile/together/together.py, `locks`, `rings` beside it; `does` = tests/mobile/does.py (tap, then what the services were asked); `rules` =
tests/mobile/test_shell_rules.py; `engine`, `app_test` = tests/browser. "read" names the place that has the effect. "phone": only the phone can tell.

## Home
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Date, weather, event | a tap opens Clock, or the app that wrote the line; Weather and Calendar write them, for a day and two weeks ahead | read `home.Head._open`; rules, test_weather, test_calendar (the line) | Shell.launch, `glance/*.json` | ok |
| An app's tile, the dock's four | opens it; an open one comes forward | touch: together "opened", locks | compositor's state, a new scope | ok |
| Start's sign in the dock | Start | together, read `home.fill` | panel `start` | ok |
| A folder | its apps in a sheet; Rename | rules (folders), read `open_folder` | home.json | ok |
| Pages, dots | sideways to the next | read `Pages._end`; films | the page stays, icons told to the compositor | ok |
| Long press on an app: its launcher's own entries | starts the app with that action | read `Apps.launch` (launch_action) | process | ok |
| ... App info | Settings > Apps > this app | read `Shell.app_info`, `index.route` | page `apps/ID` | ok |
| ... Move back, Move forward | one place on, over the page's end | rules (a step that leads nowhere) | home.json | mended: offered at both ends, where they did nothing |
| ... Put into a folder, Take out of the folder | with another app or into a folder | rules (folders) | home.json | mended: a full folder (24) was offered and refused in silence |
| ... Put into the dock, Edit Home, Remove from Home | as said, with Undo | rules (moving) | home.json | ok |
| Edit: the minus, drag to a place, a page, a folder, the dock | as said; Back or Done ends it | together (edit), rules (moving, grid) | home.json, written 0.4 s later and at the end | ok |
| Edit: Wallpaper | Settings > Appearance | read `choose_wallpaper` | page `appearance` | ok |
| Badges, the open mark | unread, open | rules (counts), read `Home._marks` | notify's list | ok |
| An app is installed or goes | Start shows it; Home keeps the place of one that comes back | rules (an app that goes) | home.json "lost" | ok |

## Start
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Recent apps, All apps | open | together, read `drawer.launch` | recent-apps.json | ok |
| Long press: launcher's entries, Add to Home (Undo), App info, Uninstall | Uninstall leads to the app's page, which asks | read `drawer.menu` | home.json; page `apps/ID` | ok |
| Search: apps, people, settings, files, web | a tap opens what was found | together (typing), rules (settings), read `people.search`, `filesearch` | app, `tel:`/`mailto:`, Settings page, default app, browser | ok |
| Enter | what stands first | does: Enter in Start | Settings page | mended: with a person or a setting on top it searched the web or opened a file |
| Nothing found | says so, offers the web | picture, read `_fill_found` | browser | mended: said "no file" also with file search switched off |
| Name and picture | Your account | read `index.ALSO` users -> account | Settings page | ok |
| Settings, Power | Settings, the power menu | together (power menu) | | ok |

## Notifications: shade, card, lock
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Clock, date, week, arrow to the month | first day by the region | read `noteshade._week` | | ok |
| Running in the background: Stop | the app ends | read `Shell.stop_app` -> Life1.Stop (kiteos/src/tests/life) | control group | ok |
| A tap on a notification | what the sender opens; else its app | does: has nothing to open opens its app; locks (from the lock) | ActionInvoked, the app's window | mended: without an action of its own a tap only took it away unless the app ran |
| Its buttons | the sender hears | read `notify.invoke` | ActionInvoked | ok |
| Reply | goes to the app | does: an answer that is typed | NotificationReplied | mended: any other message that came meanwhile took the typed words away, on the card and in the shade |
| "3 more", Show less; swipe either way, Clear, Clear all | folded, cleared, Undo brings them back | rings (cleared), rules (groups) | notification-list.json | ok |
| Long press: Mark as read, Turn off for APP, Notification settings, Clear | as said | read `Shell.mute_app`, `notifyprefs` | notifications.conf | mended: "Turn off" said nothing and had no Undo |
| What rings (call, alarm, timer) | nothing here ends it; a card leads back | rings | ringer's door, Life | ok |
| The card over an app | 5 s, 8 s with buttons; up: away, sideways: cleared; not in Do not disturb or over a film unless urgent | rules (what comes up), rings | | ok |
| On the lock: a tap | unlocks, then opens it | locks | PhoneShell1.Unlocked | ok |
| On the lock: words, count, nothing | as Settings > Notifications says | rules (the lock keeps words) | lock_notifications | ok |
| Low battery 20 %: Battery saver; 10 %: Undo; 5 % | power mode; a tap leads to Settings > Battery | rules (battery), read `lowbattery.py` | kite-power | mended: a tap did nothing; a power mode that cannot be changed is said now |

## Quick settings
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Brightness, volume | set at once | read `Level._send` -> logind SetBrightness, pactl | | mended: a muted sound stayed muted while its slider moved |
| Automatic brightness | follows the light | read `autobright.available` | auto_brightness | mended: could be switched "on" without a light sensor; phone: does it follow |
| Where sound comes out | the outputs | read `ask.output` | pactl set-default-sink | ok |
| Wi-Fi, its second half: list, search again, connect, password, disconnect, forget | as said, wrong password said | read `radios.Wifi`; does (the same service in Settings) | NetworkManager | ok |
| Bluetooth, its second half: list, search 20 s, pair, code, connect | as said | read `quick.Bluetooth`, agent only while the page is open | BlueZ | ok |
| **Mobile data** | the internet away from Wi-Fi; calls and texts go on | does: the modem stays on | NetworkManager's connection, WwanEnabled untouched | mended (critical): it switched the whole modem off; no call and no text came in |
| Mobile data, first time | makes the connection with the provider's access point | read `celldata.switch`, setup test (the same file) | connection "Mobile data" | mended: did nothing; phone: with a real card |
| Mobile data with a locked card | Settings, where the PIN is asked for | read `press` | page `mobile` | ok |
| Do not disturb, Dark mode | as said | read `noteserver.set_dnd`, `thememode.switch` | notifications.json, theme_mode | ok |
| Torch | on, off | read `set_torch` | logind SetBrightness on the LED | mended: a refusal was silent; phone: is it the right light |
| **Auto-rotate** | the picture turns with the phone, or stays | rules (the phone turns only when) | the sensor is claimed or not | mended (high): the phone always turned, whatever the tile and Settings said |
| Hotspot | on, off; asks before it leaves a Wi-Fi | does: the hotspot asks | NetworkManager | mended: when it could not start the tile fell back without a word, and stood on "Starting"; its made-up password was mentioned nowhere |
| Aeroplane | every radio off, and back as it was | read `kiteshell/flight.py` | NetworkManager, BlueZ, flight_restore | ok; left: Bluetooth comes on by itself after a restart in this mode (BlueZ's AutoEnable, as on the laptop) |
| Long press on a tile | its page in Settings (Torch has none) | does: a tile's page | page | ok |
| Edit tiles: up, down, away, show | kept in this order | does: a tile that goes away | phone_tiles | mended: several writers at once, and a slow phone showed the old order again |
| Power mode: Saving, Balanced, Full | kite-power | read `_run_power` | /run/kite/power | mended: a failure is said |
| Battery and time left, Settings, Power | | pictures | | ok |
| Media: play, pause, next | the player | read `mpris.Players.command` | MPRIS | ok |

## Cards and questions
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Volume keys | media; Phone first while it rings; a photo in Camera | together (volume), calls tests (Key) | pactl, Calls1.Key | ok |
| Volume: Ring, Vibrate, Silent; All levels (4); Output; Sound settings | as said | read `set_ring_mode`, `Levels`; does (ring_mode) | shell.ini, feedbackd's profile, sound-levels.json (kitecalls/sound.py) | ok; phone: the motor |
| Power menu: Shut down, Restart | logind | rules (why the phone stays on) | logind | mended: a refusal (kernel being written) was silent; work that is not saved is asked about, as the text in the code promised |
| Power menu: Lock down | no face, no finger until the PIN | read `phonelock.DOWN` | the mark in the runtime folder | ok |
| Power menu: Screenshot, Emergency call | | read | kite-screenshot; Phone's page | ok |
| **"Hold Power and Volume up for 4 seconds for Safety options"** | a way out when the shell hangs | touch: together `safety` | kite-safety's card | mended (high): it said 8, and without a shell logind switches the phone off after 5; nothing listened for it, and the card was 512 wide with a laptop's words |
| Safety options: Task Manager, Restart Home, Lock, Restart, Shut down; "Home keeps stopping" | as said | kiteos test_recovery (on a phone) | kite-desktop-restart, kite-lock, logind | mended with it |
| Screenshot's card: Share, Edit, Delete | | read `ShotCard` | trash | mended: the deleted picture's notification stayed, a failure was silent |
| Share: apps | opens it there | read `Apps.launch` with uris | process | mended: a failure was only in the log |
| Share: Copy | one picture as a picture, all else as files | read `share.copy` | clipboard | mended: of several only the first; other files as the words of their path |
| Share: Show in Files / Save to Files | the file in its folder / a copy in Documents | does: Save to Files | kite-files | mended: "Save to Files" saved nothing |
| Share: **Print** | to a printer that CUPS found | does: Print prints | lp | mended (high): called an option Preview does not have; not offered for what cannot be printed; phone: a real printer |
| Too wide: Fit, Actual size, turn, "Got it" | | read `TooWide`, `Mover.zoom` | compositor | mended: turned by hand there was no way back when the app then fitted |
| May APP keep working (3 answers) | | together (demo), life tests | Life1.SetPolicy | ok |
| Camera, microphone, place for a Flatpak | Allow, Do not allow; refused while locked | picture, read `ask.Access` | the portal's answer | ok; phone: with a real Flatpak |
| Password question; Wi-Fi password; not responding: Wait, Close, Close and reopen | | together (password), kiteos tests | polkit, NetworkManager, the process | ok |
| "Updates are ready", "KiteOS stopped unexpectedly", Backup's, a disk that is full | their buttons lead there | read `updates.py`, `crashnotice.py`, `backup.py`: App Centre `--page updates`, Settings `troubleshoot`, `backup` | pages exist (`index.route`) | ok |

## Task view and gestures
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Up: Home; again: Start; up and slow: Task view; along the foot: next app; from a side: Back; down left, down right | as told in the first start and in Settings > Gestures | together, film tests, Settings' and the first start's words compared | compositor's state | ok; phone: feel |
| Cards: open, up to close, Close all; an app closed for memory opens again | | together (task view), read `close_all`, `on_said` | Life1.CloseAll | ok |
| Reduced motion | a fade instead | read `kite-shell-config phone_layer` | kite-mobile-motion | ok |

## Lock screen and sign-in
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Swipe or tap up, PIN pad, Use a password / PIN, waits after 5 | | locks, pin/real.sh | PAM, /var/lib/kite/tries | ok |
| Torch, Camera, Phone (without a torch) | after the PIN for the two apps | read `_torch`, `leaving` | logind, process | mended: Camera opened from here belonged to the desktop and was never paused when left |
| Media, charging, low battery, "2 more" | | pictures | MPRIS | ok |
| Power: Shut down, Restart, Emergency call, Cancel | | locks, rules | logind | mended: a refusal was silent |
| Emergency call before anybody signed in | only emergency numbers | lock/try.py, read `emergency.Caller` | ModemManager | mended: said "Connected" as soon as it was dialled, and "End call" stayed when the other side had hung up |
| Calls and alarms over the lock and the sign-in | Answer, Decline, Snooze, slide | lock/try.py, rings | | ok |
| Forgot your PIN? key, new PIN | opens the home | crypt tests | kite-crypt | ok |
| The clock after a restart | | read `kite-greeter.twelve_hour` | | left: always 24 hours there; the choice lies in the person's own, still shut home |

## First start
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Languages (5, More languages) | dates, numbers, web pages, apps | rules, setup tests | /etc/default/locale | mended: KiteOS itself stays English, which is said now, in the language chosen; the keyboard's layout follows |
| Accessibility: Larger text | everywhere, also in the session | locks (first start) | first-run.json -> text-scaling-factor | mended: forgotten by the first start itself after a power cut |
| Accessibility: **Less movement** | fades | locks (first start: calm=on), setup tests | first-run.json -> enable-animations, reduce_motion | mended (high): read by nobody |
| Emergency call | | as on the sign-in | | ok |
| Wi-Fi: networks, password, Look again | | locks (first start) | NetworkManager | ok |
| **Use mobile data** | online without Wi-Fi | setup test (mobile) | connection "Mobile data" | mended (high): nothing was made, and the page said "You are online"; a failure is said; it can be refused as well; phone: with a real card |
| Clock, SIM (PIN, PUK, none, failed) | | pictures, rules (month) | timedatectl, ModemManager | ok |
| Name, picture | lock screen, Settings, Start | locks (first start), setup tests | account, AccountsService | ok |
| PIN, again, Start over, a password; too easy ones refused | | locks (first start), crypt tests | account, /var/lib/kite/pins | ok |
| Recovery key: I wrote it down, Later, memory card | | crypt tests | kite-crypt | ok |
| Check for new messages (3) | Life's check-ins | setup tests | first-run.json -> Life1 `checkins` | ok (mended before this audit) |
| **Automatic security updates** | a switch, "change it later in Settings" | read: nobody read it, Settings has none | /etc/apt/apt.conf.d/60kite-updates | mended (high): no switch any more; the page says what is so: they install while the phone charges on Wi-Fi |
| Time zone | | locks (first start), setup tests | /etc/localtime | ok |
| Gone back; a power cut at any page | the same page, nothing lost | read `Setup.start`, `state.save`; setup tests | state.json | ok |

## Keyboard
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Letters, ?123, #+=, pads for digits, dial, PIN, date; @ and .com | by the field | test_keys, typing_toolkits (GTK 3, 4, Qt, X11, Terminal) | the field's words | ok |
| **Layouts** (Settings > Keyboard: Add a language or layout) | | test_keys (the letters stand as) | xkb_layout | mended: the keyboard on the screen was QWERTY whatever was chosen; now QWERTZ and AZERTY too, and Settings says what the list does. Left: other alphabets |
| Held letters: digits, accents; Shift, twice: locked; Backspace held; along the space bar | | test_keys, typing_toolkits | | ok |
| Strip: Paste, left, right, away; pulled down; Back | | typing_toolkits | | ok |
| Opens by itself; the button on the gesture bar | Settings' switch counts | together (keyboard by button) | osk_auto | ok |
| Emoji: seven groups, those used last, sideways to the next page | | screens keys-emoji | what is typed arrives as other letters do | ok |
| Words over the keys; a slip put right with the space, Backspace brings it back; two spaces for a full stop | in ordinary text, nowhere else | test_words (typed, late apps, private tabs), typing_toolkits (GTK 3, GTK 4, Qt 6, in the middle of a text too) | the field's words, `keyboard/words.json` | ok; needs kite-wayfire +kite7; not on a screen that lies on its side |

## Browser
| Where | What it offers and promises | How it was tried | Where its effect was seen | Result |
|---|---|---|---|---|
| Address, search, suggestions, copy, open what you copied | | engine (address), app_test | | mended: on a slow phone the keyboard did not come with the page (asked for now); the same for Find |
| Reload, stop, back, forward, tabs, new, close, Undo, Close all, private tabs | | engine, app_test, drag_test | tabs in the store | ok |
| Shields, what was blocked, Forget this site, permissions of a site | | engine | store, WebKit | ok |
| Menu: Bookmark, Share, Downloads, Find, Reader, Zoom, Desktop site, Install as an app | | engine, screens, app_test (web app) | store, .desktop file | ok |
| Share | the shell's sheet: message, mail, other browsers, Copy | phone_test (share), screen `shell-share-link` | `kite-share --text` | ok |
| A page's questions (8), alert, confirm, prompt, sign-in, files, colours, lists | | engine, screens | | ok |
| Print (menu, a page's own button) | a printer, a PDF in Downloads | phone_test (print), screens `browser-print*` | a printer that is a program, `pdftotext` | ok; a real printer: only the phone |
| A page wants a photo | Camera, photos, files | phone_test (a photo), screens `browser-photo-*`, `camera-for-photo` | the page has the file | ok |
| A page known for fraud | a warning, Go back, open it all the same | phone_test (known fraud), test_kept | | ok |
| Downloads: open, try again, stop, off the list, to the bin; there after a restart | | engine, phone_test (downloads), test_kept | Downloads folder | mended: a failed one (no room, no folder) was silent; the bin was offered for a file that never came |
| History, Clear (4 spans), Bookmarks, import, export | | engine (forgotten), test_address | store | mended: times in 24 hours whatever was chosen |
| Settings: search with, default browser, text size, keep tabs, lists, cookie questions, web apps | | screens, read `pages.Settings` | store, mimeapps.list | mended: a default that could not be set was silent |
| Video calls, films with Widevine | not offered | docs/BROWSER.md | | known |

## Actions of org.kiteos.Shell
`home start start-search notifications calendar quick-settings task-view back close-popups volume-* mic-mute brightness-* power-menu screenshot torch lock osk-toggle share restart`, and of the
services `flight-mode theme-mode backup-now backup-stop screen-reader do-not-disturb`: each registered in `Shell.actions` or by its service (read, together): ok. The laptop's others (`taskbar`, `desktop-*`,
`clipboard`, `emoji`, `cast`, `project`) are not there, and nothing on a phone calls them but keys of a connected keyboard, which then do nothing: left.
