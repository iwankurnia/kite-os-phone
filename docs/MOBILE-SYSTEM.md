# The system's apps on the phone

Settings, App Centre, Task Manager, Firewall and Drivers. State of 25 December 2026. **None of it has run on the phone**: "Proven"
at the end says what the pictures and tests in CI show, and what only the phone can tell.

## How they are built
On a phone (`kitemobile.active()`) each program hands over to a module of `kite-mobile`; on a laptop the hand-over is one look at a folder,
and everything below it is as it was.

| Program | On a phone | Uses |
|---|---|---|
| `kite-settings` (`kitesettings/app.py`) | `phonesettings/` | `kitesettings`: its pages, or their code without a screen |
| `kite-tasks` | `phonetasks.py` | the program's own reading of `/proc`, handed over as a namespace |
| `kite-app-centre` | `phonestore.py`, `phonefit.py` | its catalogue, sizes, steps; `kite-storage` as root |
| `kite-firewall` | `phonefirewall.py` | `kitefirewall`, `kite-firewall-helper` |
| `kite-drivers --window` | Settings > Drivers | `phonesettings/parts.py`, `kite-drivers` |

`phoneparts.py` has what they share: `Body` (the grid's distances between parts that come and go), `Head`, `note`, `fold`.
If a phone module cannot be loaded, the laptop's window opens in the kit's one-column form.

### A page of Settings
`phonesettings/pages/NAME.py` with a class `Page`; `index.py` lists them (names, symbols, search words) so that the list needs none of them.
A page is imported and built when it is opened, destroyed when it is left, and listens to the phone only while it is the one in sight; 15 s
after another app came to the front it rests too. Most pages are the laptop's class with another `build()`:

```python
desk = desktop.module("pages.vpn")
class Page(desk.Page):
    def build(self): ...
```
`desktop.py` gives such a page the phone's parts: a button at the end of a row becomes the row, several a sheet, a slider goes under the words, a
long value under the name; forms and long lists are pages (`forms.py`); "computer", "taskbar", "click" read as phone, status bar, tap (`words.py`).

Addresses: `kite-settings PAGE[/PART]`, also through the action `open-page`. `battery/sleep`, `battery/use`, `apps/ID` have pages of their own. The
laptop's names lead to the nearest page (`signin` to Security).

### Left out on a phone, and why
Mouse and touchpad, taskbar, pointer, several screens, resolution, window keys, shortcuts, lid, hibernation (none here); other accounts and the
login screen's picture (one person); Graphics (one chip); Firmware (fwupd knows no phone); NetworkManager's editor (a laptop's window).

## What decides what
| Setting | Kept in | Done by |
|---|---|---|
| Mobile data, roaming, access point | NetworkManager's connection "Mobile data" (`autoconnect`, `gsm.home-only`, `gsm.apn`) | NetworkManager. **The switch never turns the modem off**: calls and texts go on |
| Network type, provider, SIM PIN | the modem and the card | ModemManager |
| Background, check-ins | `org.kiteos.Life1` | `BACKGROUND.md` |
| Ringing | `~/.config/kite/calls.json` | the calls service; the section shows only when it is installed |
| Brightness by itself, rotation | `shell.ini`: `auto_brightness`, `rotation_unlocked` | the shell |
| Screen off, lock | `idle.conf` | kite-powerd |
| Text size, letters, high contrast | GSettings `org.gnome.desktop.interface` | GTK; for the compositor's words and Qt apps the shell passes them on (`phoneshell/looks.py`). High contrast has two sides, GTK's `HighContrast` and `HighContrastInverse`; `kite-accent` changes them with the mode, the kit adds its own greys (`kitemobile/look.py`) |
| Proxy | GSettings `org.gnome.system.proxy` | GLib, only under a desktop called GNOME: the browser and the portal (apps from Flathub) carry that name beside KiteOS's |
| Memory cards | nowhere | the shell opens them, after a start and an unlock too (`phoneshell/cardslot.py`), never the phone's own storage (`ownstorage.py`, and a udev rule) |
| Printers | `~/.cups/lpoptions` (the first) | CUPS, which looks around when the page is opened (`lpstat -e`); a public network hides them |

**No switch that does nothing.** Three of the laptop's switches are not here because the phone's shell and keyboard do not follow them: the clipboard's history, the sound of keys and the
wallpaper's slideshow. Night light is offered only where the display has a gamma table (`phonesettings/gamma.py`); the A8 has one since 27 December 2026, made of its panel's colour engine (`POWER.md`, "Warmer colours in the evening"). Its tile for Quick settings is there to be added, and says when it goes on or off by itself. The layouts of the Keyboard page are a connected keyboard's; the one on
the screen has its own letters. Every control and where its effect was seen: [functions/settings.md](functions/settings.md). "Show battery percentage" is on unless it was switched off (`battery_percentage`, on a laptop the other way round); it, "Index files" and "Back up automatically" are followed by the shell of `wip/mobile-shell`. App info offers only what is enforced: pausing (the kernel), notifications (the shell), mobile data (the firewall,
only for apps with a process of their own), and for apps from Flathub network, files, devices, and sound with the microphone (Flatpak's box). Folders an
app may use without a switch are named; where an app can start programs outside its box, or write to its own rights, the page says that the switches hold back
only an honest one. An app from Debian runs with the rights of its user; the page says so and shows no camera switch. The fingerprint reader says what is true today: not yet. Encryption: [ENCRYPTION.md](ENCRYPTION.md). KiteOS's updates and the kernel: `UPDATES.md`.

## Apps that wait for Wi-Fi
`kitefirewall/metered.py` (the same as on laptops since 2026.12.21, there "metered networks"). The settings hold a list of apps; the kernel refuses what their control groups send over the modem, and over a Wi-Fi on which "Save data here" is on:

    oifname "rmnet*" socket cgroupv2 level 5 @wifi_only reject

Every app has a systemd scope of its own. `kite-firewall-watch`, which runs anyway while the firewall is on, hears of a new scope (inotify on the
control groups' folder) and puts a listed app's into the set. While mobile data is the only way out, a VPN's device counts as the modem's: the app would
else leave through the tunnel. Without a listed app there is no rule, no set and no watch. It holds
with the firewall switched off too. Not covered: KiteOS's small apps (one process) and web apps (the browser counts); so neither is offered. It asks for no
PIN, so it holds back greedy apps, not hostile ones: a program from Debian runs with your rights and could switch itself on again; one from
Flathub cannot reach the switch.

## App Centre
- **"Fits a phone"** comes from the maker's own words in the catalogue: a width of 360 or less with touch, which is Flathub's rule for its mobile mark. An
  app that says nothing is "Made for computers": it installs, but is not on Home. "Too wide" is only said when the maker asks for more.
- **"Runs on ARM":** Debian's and Flathub's lists hold only what is built for this processor; the page says it, and refuses a file that is not.
- **Installing goes on without the app.** Jobs run one after another; a step writes to a file, not to a pipe, so it ends properly even if App Centre is
  closed; the process stays while one runs, the phone is kept awake, a notification tells the end, and the next start of App Centre finds it.
- On a connection that costs money it asks before a download of more than 50 MB, before one whose size nobody says, and before "Update all"; before installing it
  looks whether there is room.
- **A file** (.deb) is installed only if it is still the one the question was about: its SHA-256 goes along and `kite-storage` checks its own copy.
- **A memory card** is what says that it is one (`SD`). The built-in storage and its boot areas are never offered, and refused by `kite-storage` too.
- Four tabs, not the drawing's five: with five, two names do not fit at 360. Categories are on Home.
- `kite-storage refresh` is new: a fresh image has no lists of apps until apt's timer ran.

## Differences from the drawings
| Drawing | Built | Why |
|---|---|---|
| Task Manager: choose a row, then "End task" at the foot | a tap opens a sheet with what it is and End task | nothing that ends an app lies beside what is tapped all the time |
| Firewall: Public and Private beside each network | a sheet with both, each explained | at 360 the names of networks had no room |
| Settings: Mouse and touchpad, Firmware | left out; SIM, hotspot, gestures, sensors, storage, updates added | see above |
| Drivers: Debian packages | the phone's parts | its firmware is Samsung's own, copied from the phone |


## A Wi-Fi without internet
NetworkManager asks a page of Debian's whether there is an internet behind a network (kite-shell's `21-kite-connectivity.conf`): straight after joining, then twice as
long each time until it is fine, then every hour (its own default is five minutes; read in its source, `concheck_periodic_schedule_set`), and at once when
Settings > Network is opened. The timer does not wake a phone that sleeps. Debian's server, because the phone updates from Debian anyway: nobody new hears that it is
awake. A Wi-Fi without internet stops being the way out: NetworkManager puts 20000 on its route, and mobile data is the way, if it is on. This is what Android does, too.
The firewall's "Apps that wait for Wi-Fi" and a VPN are looked at again at that moment (`way_out()`).

A Wi-Fi with a page of its own (a hotel): a card "Sign in to ...", and "Sign in" on the network's page in Settings, open it in a window of
its own (`kite-network-page` of kite-browser: nothing is kept, and an address without https is not refused as in the browser, where only the very first one is let through)
(`phoneshell/weblogin.py`, `phonesettings/internet.py`). With mobile data on, the browser would leave by that and never see the page: mobile data waits, and goes on when
the network lets the phone through or is left, or the window is closed. The price: whoever blocks Debian's page in their network is "without internet" here.

## What it costs
Nothing while closed. Settings' list asks each service once when it comes into sight. Wi-Fi looks for networks every 20 s while Network is open; Bluetooth
searches for half a minute, then on a tap; the microphone is measured only on a tap (the laptop does it all the time on Sound). Task Manager is the one that
works while open, by its nature, and stops when another app is in front. Measured in CI (`tests/mobile/soak.py`): at rest no page of Settings wakes up at all, Task Manager
2 to 3 times a second, and behind another app all of them once in six seconds. A page that is
left goes out of the memory with everything in it: `soak.py` opens and leaves every page twenty times, and every part of the kit.

## What the image must carry
`kite-mobile`, `kite-firewall`, `mobile-broadband-provider-info` (access points by provider), `gir1.2-nm-1.0`, `iio-sensor-proxy`, `feedbackd`; the device package's
`parts.conf`. The kernel has `NFT_SOCKET`.

## Proven, and not
In CI (GitHub Actions, a headless Wayfire at the phone's size, a made-up phone from `tests/mobile/data/phone.py`):
- **Every page opens** in light, dark, with text at 160 %, at its end (`end`) and, where something is typed, with a keyboard; also without any service, SIM card,
  sensors or network (`set-bare-*`, `bare-*`). Margins, rows, targets and contrast are measured; the pictures were looked at, the main pages beside
  their drawings.
- **"Apps that wait for Wi-Fi"**: the rule with a real kernel, real control groups and real connections (`mobile-data.yml`), also for an app that starts later.
- **Controls do what they say** (`does.py`): some thirty of Settings, App Centre, the Firewall and Task Manager are tapped, and what reaches the services, or would run as
  root, is compared; the firewall's helper really runs, on made-up settings. Four pages go on after the service behind them has crashed and come back.
- **App Centre's root part when something goes wrong** (`install.sh`, a real dpkg in a container): a power cut while a package is set up and its repair, a full disk, a file
  exchanged after the question.
- **App Centre's jobs** one after another, a failed step, and a step a former App Centre left running (`test_system.py`, with real processes).
- The laptop's own tests (`kiteos-tests.yml`) pass on the changed programs.
- **Start, warm:** 0.3 s from nothing to the first picture on the test machine (Settings: Python and GTK 0.12 s, its own part 0.18 s; a page opened directly 0.20 s). The
  phone's fast cores are perhaps a third as quick (an estimate), so about 1 s: near the goal, not proven. Memory of its own: 40 MB (App Centre 54 MB).

Only the phone can tell: everything that talks to its real modem, Wi-Fi, Bluetooth, sensors, light and sound; `passwd` with a PIN and the polkit questions; a real
installation that outlives App Centre, a real memory card; how scrolling feels.

## Audits
### Independent, second round, 25 December 2026
Over what the first round changed, and what it had not looked at.
- **Memory.** Every page that was opened stayed in the memory (up to 3 MB each time). GTK 3 destroys what a window holds, but the content of a scroller is only taken out of it: `gtk_scrolled_window_remove` empties the
  viewport it made itself first. With one attribute or callback that leads back to the page, which nearly every page has, neither GTK nor Python can free it. A card held itself through a method given to `set_header_func`; a
  sheet that had asked something stayed with its window, with the text typed in it. Mended in the kit for every app.
- **Power.** Each blocked connection made all pages of the Firewall anew, also behind another app; now the one in sight, the others when they are opened.
- **Truth.** On a connection that costs money App Centre asked nothing when Install was tapped before the size was known, nor before "Update all". Ringing had other words than in the Phone app, a ringtone
  of one's own had no name, and one that was tried went on after the page was left.
  Six switches did nothing on a phone (see "What decides what"). The question whether a network is trusted no longer pushes towards Private.
- **Use.** All pictures looked at, 100 screens in light, dark, at 160 % and on their side: "Installed" and sizes squeezed an app's words at 160 %, an update's row did not look as if a tap did something, hours in the
  battery's chart nearly touched, capitals for emphasis, a title over the margin.
- **Security.** `kite-storage` and `kite-firewall-helper` read again, line by line: nothing found. One thing was known, and is mended since 27 December: while Wi-Fi is connected but has no internet, a VPN may move to mobile data, and an app that waits for Wi-Fi moved with it.

### Independent, 25 December 2026
By somebody who did not write it; pictures looked at, every finding fixed (`wip/audit-system`), the important ones each with a test.
- **Security.** The firewall read its settings before it took its lock: two changes at once lost one, or loaded the rules of before "off" and "on". An access point's
  name with a line end could read as a second connection, also of a trusted network. A .deb could be exchanged between the question and the installation. A name with a
  line end passed every check of a name. The boot areas of the built-in storage were kept out of "Set up a card" only by what `lsblk` says of them. A picture of an app
  could fill the memory. A card with apps is mounted `nosuid,nodev` now.
- **Reliability.** From the second page opened on, Settings raised an exception at each change of page: Back was not announced to the compositor and pages did not rest
  behind another app. Apps kept off mobile data were let through when they started before `user.slice` was there, after dropped events, and once the list was changed five times
  in ten seconds. A job that could not write its log "installed" for ever; a late answer of kite-powerd kept the phone awake for ever. A page whose question failed stayed
  empty: it says so and offers to try again. End task could reach another program that had got the number. Installed, Storage and Updates showed the state of before an installation.
- **Truth.** App info offered mobile data for apps nothing can keep off it; "whatever it tries" and "the microphone it must ask for" were not so; Battery saver promised limits
  for processor and graphics that exist for Intel's chips only; the screen's times do not depend on the mode; "Others can find this phone" was not so; Bluetooth devices, songs
  and folders with "computer" or "laptop" in their names were shown as "phone"; the hotspot asked for a cable instead of using mobile data; Drivers advised a restart for
  a driver that is not written; any program without a picture was "Part of KiteOS"; one storage had two sizes; what was cleared from Blocked hid new entries after a restart.
- **Use.** The same setting under two names on one path (metered), a title cut off by a network's name, no picture in landscape or on a small screen. Rows that were made anew under
  the finger several times a second (Bluetooth, Wi-Fi) are kept now when nothing on them changed.
- **Speed and power.** See "What it costs". The Bluetooth page drew 60 pictures a second, also behind another app. App Centre opened its catalogue on the main loop.

**Power mode.** A laptop goes into Battery saver when it is unplugged; a phone nearly always is, and Battery saver means messages once an hour and no
blur. So `kite-device-phone` names Balanced as the usual mode, on the charger too (`POWER_MODE` in `/usr/share/kite/device/power.conf`, read by
`kite-power`). A mode somebody chooses holds until the charger is plugged in or out. TLP leaves Bluetooth on (`62-kite-phone.conf`).

### The track's own
Two rounds, 25 December 2026. **First** (does each control do what it says, also as an ordinary user and with nothing there?): D-Bus answers were lost to a wrong
flag; pages took parts from a column that was thrown away; Notifications and App Centre's categories broke when opened, or opened a second time; leaving a network's page called
the wrong `disconnect`; a window closed with a question open kept the program alive; pictures of an app came twice; "3G only" said that nobody can call; how an installation ended could get lost, and the
next one then never began (found by the test, in two of four runs); the Firewall said "protected" when its service did not run; "Go back to the previous version" offered
what a phone does not have. **Second** (`PHONE-UX.md` on every page): words cut off at 160 %, "Wi-" and "Fi" on two lines, pages wider than the screen, bars
of unequal length, chips that squeezed the words, values without room (they go under the words now), two pictures framed as chosen, sliders without names. All fixed; each
has a picture or a test.

Known and left: the tab pill shortens its words at 160 % (the kit's decision); the switch for haptics is not offered (nothing reads it yet); access points by provider need
`mobile-broadband-provider-info` in the image.
