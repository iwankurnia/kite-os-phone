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

## 2. Battery saver may outlast the charger
- **What:** `kite-power.service` is started at each change of the power supply. While it runs, another start is forgotten; after five in ten seconds systemd refuses.
  Plugging in brings several changes within a second, so the last may be missed, and the laptop stays in the mode before until the battery says something again.
- **Evidence:** image run 52035118293: charger in, `/run/kite/power` "saving" two minutes later. On a laptop: expected, not seen.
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
