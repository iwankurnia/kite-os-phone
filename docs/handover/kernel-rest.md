# Hand-over: the kernel's open points, night light, the notification light

Branch `wip/kernel-rest`, 27 December 2026. Nothing here has run on a phone. Patches are in `socs/exynos7885/patches`.

## Done
| Point | What | Where |
|---|---|---|
| Night light | the panel's colour engine, with Samsung's eleven levels; the CRTC has a gamma table, so KiteOS's night light works as on a laptop | `chips/s6e3fa7`, `exynos7885-decon.c`, `kernel/patches/0001`, `POWER.md` ("Warmer colours in the evening") |
| | a tile for Quick settings that says when it changes by itself; Settings shows its page because there is a gamma table now | `phoneshell/{tiles,device,quickshade}.py`, `phonesettings/night.py` |
| | wlsunset started from Settings stood still as soon as Settings was out of sight (its scope is paused): now a part of the desktop | `kite-nightlight --restart` (in kite-shell) |
| Bluetooth | copies of what the chip shares, checked, and an end to each loop. **Found on the way: two faults that need no bad chip** (a full buffer, a channel closed from both ends) | 0510 |
| Wi-Fi | places of sent frames from our own numbers | 0511 |
| Sound DSP | a copy of its list of controls | 0512 |
| Power firmware | offsets kept to its SRAM. A channel that is of another type, unused or nonsense is left out and answers `-ENODEV`; so is a plug-in; the others go on. Without DVFS the clocks are fixed at the boot loader's rates: slow, but the screen, the graphics chip and the buses have theirs | 0513 |
| Notification light | this phone has one (Samsung's user manual for the SM-A530F, "LED indicator"; its device tree, `s2mu004_led`); it blinks for what came in the dark, by the chip itself, and goes out when the phone is switched off | `chips/s2mu004/leds-s2mu004-rgb.c`, `phoneshell/missed.py`, Settings > Notifications |
| Networks saw the factory's address | an address of its own for each | `60-kite-phone.conf` |
| Sensors' raw values | for root | `81-kite-jackpotlte-sensors.rules` |

## Decided, with the reason
- **uniLoader does not check the first kernel** (`UPDATES.md`, "A power cut while BOOT is written"): half a second to 1.5 at every start against one or two seconds of danger for each new kernel, and its own constants
  lie behind the kernels, so a cut would mostly hit them, too. A better way for later is written there: the order in which BOOT is written.
- **No bus speed asked for while decoding** (`VIDEO.md`, "Speed"): up to 1080p60 more is there already than Samsung asks for.
- **`RANDOMIZE_BASE` off, the permanent address visible to programs:** `SECURITY-REVIEW.md`, "Open".
- USB as a host drives its lines harder than Samsung's (`tx_vref`): left, the driver does not know its role; no danger.

## Tests
- `tests/drivers/run.sh [kernel source]`, also `tools/local drivers` (needs the image of `tools/local start`) and in the Kernel workflow: single driver files as ordinary programs with a made-up chip and the address sanitiser.
  `panel.c` compares every command with Samsung's tables (`samsung-mdnie.h`, unchanged from their file) and, with night light off, with a record of what the former driver sent (`panel-before.txt`).
  `acpm.c` starts the power firmware's driver with an SRAM of the phone's size: honest, each channel alone unusable in each of its fields, no table, a plug-in that does not fit.
  `bluetooth.c` runs the rings with an honest chip and one that lies; each part but the first fails with the former driver.
- The four tables and the power firmware's address were also looked up in the stock kernel of this phone's present firmware (A530FXXUMCZC1, March 2026): the same bytes.
- `test_shell_rules.py` (the light), `test_system.py` (night light's words and switch), `does.py` (tile, "All the time", the light's switch), pictures `shell-quick-night`, `set-page-notifications`.

## Only the phone can tell
- Night light: that the panel takes these commands from us as it takes brightness; how it looks; a cold frame when the screen comes on.
- `dmesg | grep -iE 'position out of bounds|invalid HCI|ACL data of|names a part|no frame of ours|left out|no DVFS|no table of channels'`: a line in normal use means that a check refuses something honest. Send it. (`channel N left out` for a channel nobody uses here is harmless: we use 1, frequencies, and 4, plug-ins.)
- Wi-Fi with an address for each network: NetworkManager gives this driver random ones for its searches already. If joining fails, take the last three lines out of `/usr/lib/NetworkManager/conf.d/60-kite-phone.conf` and restart.
- The notification light: that it blinks while the phone sleeps, and its brightness in a dark room.
- iio-sensor-proxy still reads the sensors (`monitor-sensor`), as root.

## Runs
| Workflow | Run | Result |
|---|---|---|
| Kernel, with `tests/drivers` | 52004243483 (9927a573) | green; boot image 17.6 MB, with a second kernel 25.9 of 33.5 |
| Kernel boot | 52004725554 | green |
| Sensor hub | 52004729213 | green |
| Kernel boot, once more | 52015073176 | green |
| Shell screens | 52006465065 (e67c00a5, before the merge of 27 December) | green |
| KiteOS tests, after the merge | 52036788103 (ae39e97b) | green |
| Phone screens, after the merge | 52036784849 (ae39e97b) | green at the second try, see below |
| Updates, Modem link | 52034866068, 52034866013 (e125dce0) | green |
| Image with the test in QEMU | 52034866254 (e125dce0) | green |

After a second merge of main (KiteOS 2026.12.22, 8ae56064): Phone screens 52046926778, Shell screens 52046929800 and KiteOS tests 52046932597, green at the first try. No image was made after it.

Neither merge changed anything in the kernel, so its runs count for the merged branch, too. ae39e97b is one change after the image's run: the time in the words of night light's tile.

After 0513 was reworked (09e5979d): Kernel 52049536776, with `tests/drivers/acpm.c`, and Kernel boot 52049572855, green.

Two things that were red once:
- **Settings did not open within 45 seconds** in the first image test (52006470530, before the merge), not explained: Home stood there, no exception in any log. In the next one it opened. Not brought about again.
- **"A file somebody sent is taken in"** (Contacts, `does_calls.py`): the sheet was gone and nobody was added. Red here once in two tries of the run, and once on `wip/laptops-21` (52010388107); green when run again and three times on the laptop.
  Explained and mended in main: a sheet opened before its window's first picture.

`tools/local round` was not run (no place on the laptop); `drivers`, `unit`, `lint`, `kiteos shell` and the cases of `--does` with a light or a tile were.
