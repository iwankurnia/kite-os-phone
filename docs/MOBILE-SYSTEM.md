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
| Ringing | `~/.config/kite/phone.json` | the calls service; the section shows only when it is installed |
| Brightness by itself, rotation | `shell.ini`: `auto_brightness`, `rotation_unlocked` | the shell |
| Screen off, lock | `idle.conf` | kite-powerd |

**No switch that does nothing.** App info offers only what is enforced: pausing (the kernel), notifications (the shell), mobile data (the firewall),
and for apps from Flathub network, files and devices (Flatpak's box). An app from Debian runs with the rights of its user; the page says so
and shows no camera switch. Encryption, fingerprint reader and KiteOS updates say what is true today: not yet.

## Apps that wait for Wi-Fi
`kitefirewall/mobile.py`. The settings hold a list of apps; the kernel refuses what their control groups send over the modem:

    oifname "rmnet*" socket cgroupv2 level 5 @wifi_only reject

Every app has a systemd scope of its own. `kite-firewall-watch`, which runs anyway while the firewall is on, hears of a new scope (inotify on the
control groups' folder) and puts a listed app's into the set. Without a listed app there is no rule, no set and no watch. It holds
with the firewall switched off too. Not covered: KiteOS's small apps (one process) and web apps (the browser counts); so neither is offered.

## App Centre
- **"Fits a phone"** comes from the maker's own words in the catalogue: a width of 360 or less with touch, which is Flathub's rule for its mobile mark. An
  app that says nothing is "Made for computers": it installs, but is not on Home. "Too wide" is only said when the maker asks for more.
- **"Runs on ARM":** Debian's and Flathub's lists hold only what is built for this processor; the page says it, and refuses a file that is not.
- **Installing goes on without the app.** Jobs run one after another; a step writes to a file, not to a pipe, so it ends properly even if App Centre is
  closed; the process stays while one runs, the phone is kept awake, a notification tells the end, and the next start of App Centre finds it.
- Large downloads ask on a connection that costs money; before installing it looks whether there is room.
- Four tabs, not the drawing's five: with five, two names do not fit at 360. Categories are on Home.
- `kite-storage refresh` is new: a fresh image has no lists of apps until apt's timer ran.

## Differences from the drawings
| Drawing | Built | Why |
|---|---|---|
| Task Manager: choose a row, then "End task" at the foot | a tap opens a sheet with what it is and End task | nothing that ends an app lies beside what is tapped all the time |
| Firewall: Public and Private beside each network | a sheet with both, each explained | at 360 the names of networks had no room |
| Settings: Mouse and touchpad, Firmware | left out; SIM, hotspot, gestures, sensors, storage, updates added | see above |
| Drivers: Debian packages | the phone's parts | its firmware is Samsung's own, copied from the phone |

## What it costs
Nothing while closed. Settings' list asks each service once when it comes into sight. Wi-Fi looks for networks every 20 s while Network is open; the microphone
is measured only on a tap (the laptop does it all the time on Sound). Task Manager is the one that works while open, by its nature.

## What the image must carry
`kite-mobile`, `kite-firewall`, `mobile-broadband-provider-info` (access points by provider), `gir1.2-nm-1.0`, `iio-sensor-proxy`, `feedbackd`; the device package's
`parts.conf`. The kernel has `NFT_SOCKET`.
