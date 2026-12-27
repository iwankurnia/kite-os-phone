# Hand-over: what was only read, used for real (`wip/services`), 27 December 2026

Every row of `docs/functions/` that said "read" or "only the phone", but whose service can run in a machine, is used from the phone's own pages, by touch, and its effect
looked at where it happens: a guest on the hotspot, a file on the card, a server's log. The machine and how to start it: [IMAGE.md](../IMAGE.md), "The services".

## Found and mended
| What | Where | Test |
|---|---|---|
| **Format, check and repair of a card did nothing at all** on the phone: Files' drive tools ask the window's jobs for `task()`, and the phone's had none (an exception in the journal, no word on the screen) | `kitemedia/files/jobs.py` | `tests/media/test_drives.py`; cards |
| **A card or stick could never be "taken out safely"**: UDisks calls the program `eject`, which was not in the image; and a card's slot has nothing to push it out with, so that fails also with the program. Everything written and closed counts now | `image/packages.list`, `kitemedia/files/drives.py` | `test_drives.py`; cards |
| **A laptop's long form** (Format) lay with its title under the status bar and its buttons under the edge; with the keyboard still less was left. It scrolls between title and buttons | `kitemobile/adapt.py` | picture `files-format` |
| **An OpenVPN file could not be chosen**: the file chooser took only the first of an app's filters. What any of them takes can be chosen | `kitemobile/chooser.py` | vpn |
| **A wrong Wi-Fi password** was asked for again without a word that the first was refused | `kiteshell/secrets.py` | wifi |
| **A Wi-Fi without internet was never noticed**: it stayed the way out while mobile data stood ready; and nothing led to a hotel's sign-in page. [MOBILE-SYSTEM.md](../MOBILE-SYSTEM.md), "A Wi-Fi without internet" | `50-kite-connectivity.conf`, `phonesettings/internet.py`, `phoneshell/weblogin.py` | `test_shell_rules.py`; wifi, mobile; picture `set-network-door` |
| **On the first day the login keyring was not there**: gnome-keyring makes its file at the first sign-in and does not offer it until it is started again. The browser could not keep a password, a locked stick did not open, until the next restart | `kite-shell`: `kite-keyring-first`, a profile of PAM's | `test_keyring_first.py` (one of them shows gnome-keyring's own fault); keys; the ordinary run |
| **No printer in the network was ever found**: avahi starts only when somebody asks, and the name by which D-Bus starts it was gone (an older test started it by hand). And one that is found has a name in `.local`, which nothing here could look up. avahi ends again after a quarter of an hour | `kite-system`'s postinst; `libnss-mdns` in `image/packages.list`; `kite-mobile`: `avahi-daemon.service.d` | `test-system.sh`; shares; `otherwise.py` |
| **The printer that is printed to first could not be chosen**: `lpoptions` says that all went well and writes nothing as long as CUPS has no queue, which on a phone is always | `kitesettings/printers.py` `set_default` | `test_printers_network.py`; shares |
| **The SIM card's PIN was refused by our own daemon** with a real ModemManager: that has chosen UCS2 for text and writes a PIN as it is | `modem/kite-modemd` `code_at` | its conversation test; mobile |
| **A switch that asks something first froze its whole window** ("Ask for its PIN" of the SIM card): GTK turns a switch inside the frame that ends its slide, and the question waited there for its answer, so no frame came any more and the question was never to be seen | `kitemobile/adapt.py` `_switches` (every program of the phone) | does "a switch that asks first" (red without); mobile |
| **Mobile data that the network refused was not said**: NetworkManager's "yes" is only the beginning. The line under the switch says "Connecting…", "Did not start. The access point (APN) may be wrong", "Off while roaming" | `phonesettings/celldata.py`, `pages/mobile.py` | `test_system.py`; mobile |
| A Wi-Fi network that had never worked was kept after it was given up: while the shell's card asked for another password, Settings' page went to rest and forgot what it had begun | `phonesettings/app.py` `rest`; `kitesettings/pages/network.py` | `test_system.py` (red without); wifi |
| **"Sign in to Mobile data" after each start with a locked SIM card**, and after that no mobile data although the PIN had been typed: the answer "none" keeps NetworkManager from trying again | `kiteshell/secrets.py`, `phoneshell/device.py`, `celldata.after_the_pin`; laptops say "SIM card locked" now | `test_shell_rules.py`; mobile |
| **No file could be sent to a KiteOS computer by Bluetooth**: obexd (5.82) registers none of its services when Evolution's address book is not there. Now "send a file" is, and only that | `kite-shell`: `obex.service.d/kite.conf` | `test_obexd.py` (one of them shows obexd's own fault); bluetooth |
| **The phone stayed visible to every Bluetooth device after its page was left** (until BlueZ's own three minutes were over): Settings rests a page after fifteen seconds, and is paused after ten | `phonesettings/app.py` `REST_AFTER` | `test_system.py`; bluetooth |
| A pairing that the other device begins never came to the person | `kitesettings/pages/bluetooth.py`: BlueZ's default agent while the page is open | does "a device that begins the pairing"; bluetooth |
| A server met for the first time was "Identity Verification Failed ... contact the system administrator" | `kitemedia/files/drives.py` `met_first` | `test_drives.py`; shares |
| Files said "Error unlocking /dev/sda3: Failed to activate device" of a wrong password | `kitemedia/files/drives.py` | cards |
| **App Centre offered apps that cannot move** to the card (small, or their files shared with others) and then said "is on the card" of them | `phonestore.py` `can_move` | `test_system.py`; cards |
| A card that takes longer than five seconds to be read did not open by itself (GVfs' own limit; here a minute, and not after it was let go of) | `phoneshell/cardslot.py` | `test_system.py`; cards, rest |
| **A form of the laptop's did not grow** with what came into it: files to be sent by Bluetooth, and why they were not, could not be seen | `kitemobile/adapt.py` | does "a form that grows"; picture `dialog-grows` |
| The first file sent by Bluetooth failed: obexd has its name on the bus before it answers | `kitesettings/btfiles.py` | bluetooth |
| An app paused in the middle of what it was called for (a window that takes longer than ten seconds) | track `slow`'s `SetOpening`, merged here; this track's own mend is taken out again | `test_service.py`; open() in every group |
| BlueZ's own words ("br-connection-page-timeout") on the page | `kitesettings/pages/bluetooth.py` | bluetooth |
| A card pulled out while the last of it was written was called broken, and the rest was not offered again | `kitefiles/engine.py` | `test_files_engine.py`; cards |
| A name or password refused by a computer at home was asked for again without a word | `kitemedia/files/drives.py` | shares |
| **The status bar did not show a VPN** | `phoneshell/device.py` | vpn |
| Settings: leaving a page destroyed the drop-downs of the page that took its place (Sound: "This page could not be read") | `phonesettings/host.py` | does "a page that takes another's place" (red without the change) |
| "Rename this computer", and other questions of the laptop's, in a phone's words | `phonesettings/desktop.py` | does "the phone's name" (red without) |
| The word over a page's foot left its shadow behind when it went | `kitemobile/widgets.py` | does "goes with its shadow" (red without) |
| An app that drew its old size once more, late, stayed as short as the keyboard had made it, with Home under it | `kite-motion-phone.hpp` | film `typing` (red without: run 52042263127) |
| An app that is open and is asked for stayed behind Home when the compositor took more than two seconds to answer | `slow`'s way (`kitemobile/window.py`), merged; this track's longer wait is gone | open() in every group |
| A VPN could not be removed after Settings had rested for a while: "Object is no longer in the client cache" | `kitesettings/pages/vpn.py` `known` | `test_system.py`; vpn |
| A VPN beside a Wi-Fi that leads nowhere did not count as mobile data, so apps that wait for Wi-Fi went out by the modem | `kitefirewall/network.py`, the dispatcher | `test_system.py`; mobile |
| Cards set up before 27 December had no `nosuid,nodev` | `kite-storage/DEBIAN/postinst` | cards |
| Nobody but root could `ping`, and the kernel's settings that Debian means were missing (`linux-sysctl-defaults`) | `image/packages.list` | mobile |
| (read, not seen) Plugged in while `kite-power` still works, the phone would stay in Battery saver until the battery has something to say again; after five changes in ten seconds systemd refuses | `kite-power`, its service | `test-hardware.sh` (184 passed) |
| The modem's daemon knew no SIM lock (on, off, another PIN), no search for networks, no choice of one | `modem/kite-modemd` | its conversation test; mobile |
| Networks known only by number get their provider's name | `phonesettings/modem.py` | `test_system.py` |

## What this means for the laptops
`docs/desktop-lessons/services.md` has eight points with their evidence. Three matter to people there today: no file can be received by Bluetooth, no network printer is found, and on the
first day of an account no password can be kept.

## What track `slow` asked
- **An app of KiteOS's without a window:** seen many times here (Settings and Files, up to 90 s, in runs 52055539446, 52057394113 and 52072560326), each time asked for about ten seconds after
  another app of the same process had been left, or while the process was paused in the middle of building its window. `slow` found the
  same cause and mended it at both ends (`SetOpening`). That one is kept: `wip/slow` is merged into `wip/services`, and this track's smaller mend (`still_answers`) is gone.
- **Home late after the new PIN:** not seen here. In `keys` the new PIN was typed at the sign-in and Home came, in both of its runs.

## Open: the compositor died once
Image run 52092111093 (`wifi`, 27 December): as the first password sheet and the first keyboard after a sign-in came, Wayfire went, and with it the session; the login page came back.
Nothing had kept its trace: the test read only the last lines of the journal, and none was written to the kernel's log. The desktop knows one of the same kind (a stress run, 26 December, log lost,
never seen again in 60 runs). Not explained, and nothing was changed on a guess. This track had made one change to the compositor (`geometry_changed`: an app *lower* than its place is asked again,
too), which runs at such a moment; the address sanitiser's films of it are green. What was done:
- compared with what KiteOS 2026.12.23 mended ("the desktop session could end", patches 27 to 38 of `patches/wayfire`, not in the image that crashed): 34 (what is told of a
  touch takes itself away over it) and the text-input one fit the moment; neither can be proved without a trace. Patch 33 writes one from now on, and the test collects it, too;
- the services' tests keep a core, gdb's trace, Wayfire's own words and the journal from now on, and end the group (`phone.py` `alive`);
- `only=services:stress` repeats just that moment, sign-in after sign-in: 14 more sign-ins, and it did not come again. On the laptop, 140 fresh sessions with a sheet or the
  keyboard: neither. So: once in about 60 emulated sign-ins, no trace. To do when `wip/laptops-24` (patches 27 to 38) is in: that group once more; what dies then leaves its record.

## Left, with the reason
- The proxy for updates and App Centre is asked for with the PIN each time it changes: a rule of polkit's, meant so.
- GVfs opens nothing by itself that it needed longer than five seconds for; the shell does it now for a minute after the card came. A card slower than that is opened by a tap.
- `rename this phone` changes the name others see by Bluetooth and on the hotspot, not the machine's own name.

## Only the phone can tell
- Whether its modem takes `AT+CLCK`, `+CPWD` and `+COPS` (lock on and off, another PIN, search for and choice of a network), and says it as the modem in software does.
- Whether its Wi-Fi can be an access point beside a network, or only instead of one.
- That mobile data takes over from a Wi-Fi without internet: NetworkManager puts that Wi-Fi behind (seen), but the modem in software has no web behind it either and stood as far back.
- A pairing that the **other** device begins: the emulated air tells it "authenticated" and never asks this phone. That the page asks BlueZ for these questions is tested; that they come is not.
- Everything of its Bluetooth chip: `btvirt` has no air, no strength, and one code (000000) for every pairing.
- How long a real server, printer or card takes to answer: times here are of an emulated processor.

## Runs
| | |
|---|---|
| Image, `services:`, the merged state (eb3963ae) | hotspot 52099866723, rest 52099873219, wifi 52099850835, mobile 52099853807, vpn 52099870001: green; bluetooth 52099877335: green |
| Image, `services:`, before the merge (c5a87574) | keys 52092123149, cards 52092120127, shares 52092117149: green; the merge touched none of their code, so they were not run again |
| stress | 52101118289 (7 sign-ins) and 52101781291 (7): some 98 first sheets with the keyboard, the compositor lived |
| on eb3963ae | Phone screens 52098233565, Background apps 52098236230, KiteOS tests 52098239172, Motion with the sanitiser 52098242045, Browser 52098245828: green |
| on c5a87574 | Modem daemon 52092190882, Shell and motion 52092197135, Phone apps 52092200101, Mobile data by app 52092202879: green |
| red, and why | Phone screens 52092180002: one new test of this track asked for a call that the page makes before the test listens; mended. Background apps 52092187371: `kite-splash-draw` once, green when run again |
| on the laptop | `tools/local round` on eb3963ae: 21 of 22 green (537 unit, 350 screens, touch 156, typing 66, does, soak, perf, KiteOS's own). Red: `turns`, one frame in the middle of a quarter turn 10° the wrong way, now and then; the same at the same frame in `wip/audit-last`, which has nothing of this branch |

Two image runs with the same `only=` end each other (`concurrency`): "cancelled" is that, not a time limit.
