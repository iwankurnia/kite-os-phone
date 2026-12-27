# From using everything with real services (27 December 2026)

Found on the phone's machine, in programs that laptops share. Read in kite-os 2026.12.21; nothing was tried on a laptop.

## 1. "Eject" in Files ends with an error
- **What:** UDisks runs the program `eject` to push a stick or card out. KiteOS installs no Recommends, and `eject` is only recommended by `udisks2`.
- **Evidence:** the phone's machine: "Error spawning command-line `eject '/dev/sda'`: Failed to execute child process" (image run 52035122591), after everything had been
  written and closed. An installed KiteOS laptop has no `eject` either (`dpkg -l eject`: not installed).
- **In kite-os today:** neither in `live/config/package-lists` nor in a package's `Depends`.
- **Change:** kite-shell depends on `eject` (60 KB), and Files counts a drive as taken out when none of its volumes is open any more (a card reader without a motor
  fails also with the program): `kitemedia/files/drives.py`, `nothing_open`. Small.
- **Check:** a stick, Eject: no error; `findmnt` has nothing of it.

## 1b. No login keyring on the first day
- **What:** at the first sign-in of a new account `gnome-keyring-daemon` (48.0) writes `login.keyring` and opens it, but its Secret Service has no collection "login" until the
  daemon is started again. What wants to keep a password (a browser, Git Credential Manager, GVfs with "Remember") is asked to make a new keyring, or waits for ever.
- **Evidence:** `test_keyring_first.py`, `test_without_it_there_is_none`: a laptop's own gnome-keyring in a scratch folder; and the phone's machine (image run 52065915388).
- **Change:** kite-shell: `kite-keyring-first`, run by PAM before the session opens. Small. It goes when that test fails.

## 2. No network printer is ever found
- **What:** avahi is not started with the system but "when CUPS or the printer settings ask for it" (`0700-kite-peripherals.hook.chroot`: `systemctl disable avahi-daemon.service`).
  Disabling also removes `/etc/systemd/system/dbus-org.freedesktop.Avahi.service`, the name by which D-Bus starts it; CUPS and `lpstat` ask over D-Bus, not over avahi's socket.
- **Evidence:** the phone's machine, image run 52061558318: "Activation via systemd failed for unit 'dbus-org.freedesktop.Avahi.service': not found", no printer. An installed KiteOS
  laptop has the service disabled and no such name either.
- **And then it cannot be reached:** such a printer is called `something.local`, which only `libnss-mdns` can look up (avahi says so in the journal: "No NSS support for mDNS
  detected"; CUPS: "Unable to connect to router.local: Temporary failure in name resolution"). `avahi-daemon` only recommends it, and a KiteOS laptop has none (`/etc/nsswitch.conf`: `hosts: files dns`).
- **Change:** kite-system makes the name as a link to `avahi-daemon.service` (postinst), and depends on `libnss-mdns`. Small; test in `test-system.sh`. The phone also lets avahi end after a
  quarter of an hour.
- **Check:** `systemctl is-active avahi-daemon` (inactive), `lpstat -e` with a printer in the Wi-Fi made private: it is listed.

## 2b. Battery saver may outlast the charger
- **What:** `kite-power.service` is started at each change of the power supply. While it runs, another start is forgotten; after five in ten seconds systemd refuses.
  Plugging in brings several changes within a second, so the last may be missed, and the laptop stays in the mode before until the battery says something again.
- **Evidence:** read in the unit and the rule; not seen (what looked like it in a run was the test's own: a second charger that was never unplugged).
- **Change:** kite-system: `follow()` in `kite-power`, `StartLimitIntervalSec=0`. Small; test in `test-hardware.sh`.

## 3. A refused Wi-Fi password is asked for again without a word
- **What:** NetworkManager says that it wants *new* secrets; the card said "Harbour asks for a password" as if for the first time.
- **Change:** kite-shell, `kiteshell/secrets.py`, `request(again=)`. Small.

## 4. Wi-Fi without internet, and a hotel's sign-in page
- **What:** nothing tells a laptop that the network it is on leads nowhere, or wants a page to be filled in. NetworkManager can (`[connectivity]`), and gives another
  connection precedence then.
- **Evidence:** no `connectivity` setting in kite-os. On the phone: [MOBILE-SYSTEM.md](../MOBILE-SYSTEM.md), "A Wi-Fi without internet".
- **Change:** kite-shell: the setting with half an hour instead of five minutes, the words in Settings, the card with a button. Medium. It asks a server of Debian's, which
  `apt` does anyway: the owner's choice.

## Files sent to a laptop by Bluetooth never arrive
- **What:** Settings > Bluetooth > Receive files waits, and the sender is told that this computer takes no files. obexd 5.82 (Debian's, with the address book of Evolution) asks for
  Evolution while it starts (plug-ins `irmc` and `pbap`), which turns its main loop: "BlueZ is there" comes before obexd has made its list of services, so it registers none of them.
- **Evidence:** `test_obexd.py`, `test_debians_own_way_offers_nothing`: the laptop's own obexd with a made-up BlueZ; image run 52072560326.
- **Change:** `kite-shell`: `usr/lib/systemd/user/obex.service.d/kite.conf` starts it without these two, and without what nobody means to offer (folders, messages, PC suite). Small.

## A pairing begun on the other device is never asked about
- **What:** the Bluetooth page registers an agent, but not as the default one; BlueZ asks only that one when nobody here has begun. **Change:** `RequestDefaultAgent`, one call. `does.py`.

## A SIM card's PIN is asked for as "Sign in to ... asks for a password"
- **What:** laptops with a modem: NetworkManager asks for `gsm.pin`; the card did not know that one. **Change:** `kiteshell/secrets.py` `request`: "SIM card locked".

## The first printer cannot be chosen while CUPS has no queue
- **What:** `lpoptions -d NAME` for a printer that is only in the network answers 0 and writes no `~/.cups/lpoptions`: `cupsSetDests2` (CUPS 2.4) gives up when the server knows no printer at all.
- **Evidence:** the source; image run 52084889281. **Change:** `set_default` looks whether it was kept and writes the line itself. Small; `test_printers_network.py`.
