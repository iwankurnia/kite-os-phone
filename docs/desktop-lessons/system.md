# System apps: lessons for laptops

Read in kite-os's source as of 2026.12.16 (our copy, `kiteos/src`). Nothing here was tried on a laptop.

## 1. An installation dies with App Centre
- **What:** App Centre reads the output of `pkexec kite-storage ...` through a pipe. If its process goes (a crash, the out-of-memory killer, signing out), the next
  line apt or dpkg prints meets a closed pipe and ends it, in the middle of unpacking. The window cannot be closed meanwhile, but that covers one way only.
- **Evidence:** `kite-app-centre`, `stream()`: `subprocess.Popen(..., stdout=subprocess.PIPE)`. Expected from how pipes work, not provoked.
- **In kite-os today:** no protection; `kite-update --repair` mends what is left.
- **Change:** `kite-storage`, small: let the step write to a file in `$XDG_RUNTIME_DIR` and read that. Ours: `phonestore.py`, `Jobs` (steps outlive the app, wait for
  each other, and are found again). Risk: the progress is read twice a second instead of at once.
- **Check:** start a large installation, `kill -9` App Centre, `dpkg --audit` afterwards.

## 2. Settings > Sound records the microphone as long as the page is open
- **What:** the level meter runs `parec` all the time the page is in sight: the sign for the microphone in the status area comes on, and the sound chip stays awake,
  when somebody only wanted to change the volume.
- **Evidence:** `pages/sound.py`, `fill()` calls `start_meter()`; only Bluetooth microphones wait for a click on Test.
- **Change:** `kite-shell`, small: let every microphone wait for Test, as `phonesettings/pages/sound.py` does. What it saves is not measured.
- **Check:** `pactl list source-outputs` with the page open; powertop with and without.

## 3. A page whose question fails waits for ever
- **What:** when the work behind a page raises an error, the page keeps "Looking at this computer…" and its spinner; the reason goes to the log only.
- **Evidence:** `kitesettings/page.py`, `BasePage.later()`: `failed()` prints and does nothing else. `pages/drivers.py`, `pages/signin.py` show the waiting text before.
- **Change:** `kite-shell`, small: `later()` shows `widgets.error_card` with "Try again" in place of the page's content.
- **Check:** make `KITE_DRIVERS` a program that prints broken UTF-8 or a page's `gather()` raise.

## 4. Apps that may not use a connection that costs money
- **What:** the Firewall can keep single apps off one kind of connection, by their systemd scope, with one nftables rule and no program of its own. On a laptop with a mobile modem,
  or on a phone's hotspot, a sync client would wait for the next real network.
- **Evidence:** `kitefirewall/metered.py`; tested with a real kernel, real scopes and real connections by the workflow "Mobile data by app". KiteOS already starts every app in its own scope.
- **In kite-os today:** only what comes in is looked at.
- **Change:** `kite-firewall`, medium: the interfaces would come from NetworkManager's "metered" instead of the modem's names, and be written again when the network changes.
- **What could go wrong:** apps in one process (KiteOS's small ones, web apps) cannot be told apart, so they must not be offered.
- **Check:** `tests/mobile/mobile-data.sh` (as root, on a machine to throw away).

## 5. "Check for updates" does not ask Debian
- **What:** the button asks KiteOS's releases and Flathub, but shows Debian's updates from the last run of apt's timer. A note under the list says so; the button promises more.
- **Evidence:** `kite-app-centre`, `refresh_updates()` and `collect_system_updates()` (`apt list --upgradable`).
- **Change:** `kite-storage`, small: `kite-storage refresh` (in our copy) from that button. It asks for the password, which may be why it was left out.

## 6. Settings > Network keeps listening after it is closed
- **What:** the page connects to signals of each network device when it opens and tries to let go of them when it closes. For a device, `disconnect()` is not the signal's: it is NetworkManager's
  own `disconnect`, which refuses the number with a TypeError, and that error is swallowed. So every opening adds listeners that stay. Each returns at once while the page is closed, so what it costs
  is small; the listeners of a page that is gone keep the page in memory.
- **Evidence:** `pages/network.py`, `hidden()`: `obj.disconnect(handler)` in `try/except TypeError`. The same call without the `except` raised in our pictures ("argument cancellable: Expected
  Gio.Cancellable, but got int").
- **In our copy:** mended with `GObject.signal_handler_disconnect(obj, handler)`.
- **Check:** open and close the page ten times, then count the calls of `queue_refresh` for one scan.

## 7. Settings > Appearance shows the wallpaper in use twice
- **What:** the picture in use stands first as "Your picture" and again among KiteOS's own, and both are framed as chosen.
- **Evidence:** `pages/appearance.py`: `fill_state()` calls `mark_current()`, which adds the picture when it is not in the list yet; `load_thumbnails()` answers later and adds it again under the same name. Seen in
  every picture of our page, which uses the same code; which answer comes first depends on the machine.
- **Change:** `kite-shell`, small: `add_thumbnail()` takes away the one that is there (ours: `phonesettings/pages/appearance.py`).

## 8. The firewall can end up with the rules of a moment ago
- **What:** `kite-firewall-helper` reads its settings and only then waits for its lock. NetworkManager starts it at every connection; if that happens while somebody changes something, the later one writes or loads
  settings of before: a network stays private, or the firewall says "off" and the rules are still there, or the other way round.
- **Evidence:** `main()`: `conf = config.load()` before `fd = lock()`. In our test twelve changes at once kept fewer than twelve; with the lock first, all.
- **Change:** `kite-firewall`, small: take the lock, then read. Ours: `kite-firewall-helper`, `change()`.
- **Check:** `test_two_changes_at_once_both_count` in `tests/mobile/test_system.py`.

## 9. An access point can write a line of nmcli's answer
- **What:** `kitefirewall/network.py` asks nmcli for the connections with their names. A name comes from the network itself and may hold a line end; what follows it reads as one more connection. With the UUID of a
  network that is trusted (random, so it must be known first) the interface would get the rules of a private network.
- **Evidence:** `active()` splits the output into lines; test with a made-up nmcli. That NetworkManager keeps the line end in the name was not tried.
- **Change:** `kite-firewall`, small: ask for UUID, type and device without names, and for the names apart. The other callers of `nmcli -t` with names only show them.

## 10. What was cleared from "Blocked" hides new entries after a restart
- **What:** "Clear" remembers a number of the list; the list lives in `/run` and starts again at 1. Until it has passed that number, blocked apps do not show in the Firewall's window.
- **Evidence:** `config.save_prefs()` (`cleared` in `~/.config`), `config.BLOCKED` in `/run/kite/firewall`.
- **Change:** `kite-firewall`, small: keep the boot ID with it.

## 11. A .deb may be exchanged between the question and the installation
- **What:** App Centre reads the package in Downloads, asks, and `kite-storage` then copies and installs what is there by that time. For Flatpak files the copy is checked against what was shown; for .deb files not. The package's own
  name also became part of a path as root, unchecked.
- **Change:** `kite-storage`, small: `install --expect-sha256`, and a check of the name. Ours: both, and App Centre passes the sum.
- **Risk:** none seen; a file that changes while it is looked at is refused.

## 12. Settings > Bluetooth says the computer can be found, and does not make it so
- **What:** "On. This computer is seen as … while this page is open": the page searches, but sets BlueZ's `Discoverable` only in the window that receives files. A phone that looks for the laptop does not see it.
- **Evidence:** `pages/bluetooth.py`: the only `set_visible()` is given to `btfiles.Receiver`. BlueZ's default is not discoverable.
- **Change:** `kite-shell`, small: set it when the page is shown and take it back when it is left (ours: `phonesettings/pages/bluetooth.py`, `be_seen`).

## 13. Lists that are made anew while a finger or the pointer is on them
- **What:** while the Bluetooth page searches, BlueZ tells the strength of each device again and again, and each signal rebuilds all rows; a click in that moment gets lost, and the processor works for nothing. The Network page does it at each scan.
- **Evidence:** `interface-proxy-properties-changed` leads to `refresh()`, which clears both cards. How often on a real adapter was not measured. The spinner alone wakes the program 125 times a second (measured in CI), also
  behind another window: `hidden()` does not stop it.
- **Change:** `kite-shell`, small: compare what the rows would show with what they show (`looks()`), stop the spinner in `hidden()`, search for half a minute.

## 14. The hotspot beside a connected modem
- **What:** with Wi-Fi and a mobile modem both connected, a Wi-Fi card that cannot do both refuses the hotspot, although the modem could be shared once Wi-Fi is left.
- **Evidence:** `kiteshell/hotspot.py`, `facts()`: only a connection with the default route counts, and that is Wi-Fi's.
- **Change:** `kite-shell`, small: count a modem's connection as the one to share after Wi-Fi (`spare`), with the same question as for a cable.

## 15. A disk that holds apps may bring programs with root's rights
- **What:** `kite-storage setup` mounts the external disk with `defaults`: a set-uid program put on it in another computer runs as root here.
- **Change:** `kite-storage`, small: `nosuid,nodev` in the line for `/etc/fstab`. A disk set up before keeps its line; a migration in the package would be needed. Risk: an app with a set-uid helper of its own (Chromium's old sandbox) falls back
  to the kernel's namespaces, which Debian allows.


## 16. What was in a scroller stays in the memory
- **What:** GTK 3 destroys what a closed window holds, but not the content of a `Gtk.ScrolledWindow` that made its own viewport: `gtk_scrolled_window_remove` takes the content out first, so it is only unparented. If the
  program keeps the box in an attribute and a button in it calls the program back (nearly every dialog and page), both stay until the program ends: Python's collector cannot see references that GTK holds.
- **Evidence:** measured with GTK 3.24 and PyGObject 3.50 on a laptop, no KiteOS code: six dialogs with a kept box and one button, opened and closed: none left without a scroller, all six left with one. On the phone every page of Settings stayed, up to 3 MB each.
- **In kite-os today:** the pattern is in `kitesettings/formdialog.py` (`self.box`: a form's text and passwords stay as well), `kitefiles/properties.py` (`p.box` of each page), and App Centre's app page. Lists and text
  that scroll by themselves (`IconView`, `TreeView`, `TextView`) are not concerned. It matters in programs that run for long: Files, Settings left open. A method given to `set_header_func` (`kitefiles/sidebar.py`) keeps its list in the same way.
- **Change:** `kite-shell`, small: one helper in `kiteui` that every scroller goes through, which destroys the content in the scroller's `destroy` signal (ours: `_destroy_content` in `kitemobile/scroll.py`). Risk: code that takes the
  content out of a scroller it closes, to use it again, must `remove()` it first.
- **How to check:** `tests/mobile/tools/leak.py` shows the way: open and close, `gc.collect()`, count.


## 17. The proxy in Settings reaches nobody
- **What:** Settings > Network > Proxy is saved and nothing uses it: in an office that lets nothing out but its proxy, no KiteOS app is online.
- **Evidence:** measured on a KiteOS laptop, 26 December 2026: with the proxy set in GSettings, `Gio.ProxyResolver.get_default().lookup("https://debian.org/")` says `direct://` under `XDG_CURRENT_DESKTOP=KiteOS` and names the proxy
  under `KiteOS:GNOME`. GLib's resolver (`glib-networking`) and libproxy (`config-gnome.c`) both ask the desktop's name first; no variable gets round it.
- **In kite-os today:** `kite-session` exports `XDG_CURRENT_DESKTOP=KiteOS`. Brave asks the same variable in its own way (expected, not looked at).
- **Change:** `kite-shell`, small: the second name for the programs that go online (App Centre, the portal: a drop-in for `xdg-desktop-portal.service` with `KiteOS:GNOME`; `kiteos-portals.conf` still comes first). For the whole session it
  would also show launchers meant for GNOME only.
- **How to check:** the two lines above.

## 18. High contrast in dark mode, and a new wallpaper
- **What:** GTK's `HighContrast` is a light theme. In dark mode KiteOS's dark surfaces stay and the theme's dark words stand on them (1.1 to 1 on the phone, before it was mended). There is a second one, `HighContrastInverse`.
- **Evidence:** measured on the phone's kit; on a laptop expected from the same style sheets (`kite-dark.css` above the theme, `kite-ui-contrast.css` below it).
- **Change:** `kite-shell`, small: `kite-accent` picks one of the two by the mode (ours: `CONTRAST` there, for phones only so far), `kite-ui-contrast.css` in both.
- **How to check:** dark mode, then High contrast on: read Settings.

## 19. Printers on the Wi-Fi are not in Settings
- **What:** Settings > Printers lists what `lpstat -p` knows: printers with a queue. One that only says on the network that it is there (nearly all since 2015) is used by print dialogs, but the page says "No printers yet".
- **In kite-os today:** `kitesettings/printers.py`; `cups-browsed`, which would make queues, is not in the package lists. The firewall drops their answers on a public network, and every new network is public.
- **Change:** `kite-shell`, small: `lpstat -l -e` as well (five seconds, off the main loop), and the sentence about a public network.
