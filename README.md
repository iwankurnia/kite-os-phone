# KiteOS for phones

KiteOS on phones, starting with the Samsung Galaxy A8 (2018), SM-A530F, `jackpotlte`.
Linux 7.3 (mainline) with our own patches and drivers. **Nothing here has been built or booted yet.**

Start with [docs/HANDOFF.md](docs/HANDOFF.md).

| Folder | Holds | A second phone needs |
|---|---|---|
| `kernel/` | what every phone shares: base configuration, general patches, build scripts | nothing |
| `socs/<name>/` | one chip family: patches, configuration, files that replace kernel files (`overlay/`) | a folder only if its processor is new |
| `chips/<name>/` | one part (charger, amplifier, sensor) as a driver with its own Kconfig and Makefile | a folder per new part |
| `devices/<name>/` | one phone: device tree, configuration, sound card, boot loader patch | always one folder |

The imported kernel work is from
[NotAndrej/linux-samsung-jackpotlte](https://github.com/NotAndrej/linux-samsung-jackpotlte) at `92e6db4b21c5`
(GPL-2.0) and carries drivers from Samsung's published 4.4 kernel. Licence: GPL-2.0, see `LICENSE`.
Vendor firmware and anything that identifies one phone (EFS, IMEI, MAC addresses) never go into this repository.
