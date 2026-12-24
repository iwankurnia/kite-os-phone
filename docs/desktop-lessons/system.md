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
- **Evidence:** `kitefirewall/mobile.py`; tested with a real kernel, real scopes and real connections by the workflow "Mobile data by app". KiteOS already starts every app in its own scope.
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
