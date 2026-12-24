# Satellite positioning: the GNSS block of the Exynos 7885

**State:** kernel side written, not tried on a phone. User side: feasible with Samsung's own program, shown by others
on newer Exynos phones; not started here.

## What it is
The receiver ("KEPLER") is a processor inside the Exynos 7885. It has no link to the modem that we need. The AP gives it
4 MiB of memory at 0xffc00000, puts the firmware there, lets it out of reset and talks to it through a mailbox at
0x120d0000 (the same kind of block as the modem's at 0x12080000) and two rings in that memory.

Three layers, and who can write them:

| Layer | Known? | Here |
|---|---|---|
| Power, reset, memory, mailbox, rings, frames | Yes, GPL source from Samsung | `socs/exynos7885/drivers/gnss` |
| Firmware | Closed. No file for it in the vendor image list, so probably inside `gpsd`, as others found on the S22 | From the phone, never in this repository |
| What the messages say | Closed, undocumented | Samsung's `gpsd` |

`gpsd` here is Samsung's program `/vendor/bin/hw/gpsd`, not the well-known open one of the same name. In the phone's Android 9
(generation M) it is a 64-bit program of 4.8 MB, so the kernel needs no support for 32-bit ones, and there is no separate
firmware file beside it.

## The kernel driver
`/dev/gnss_ipc`, with the ioctls and habits of Samsung's kernel, because `gpsd` is a closed program that expects them.

**Why not mainline's gnss class?** `/dev/gnss0` passes a byte stream in a known protocol (NMEA, UBX, ...). Here nothing
flows until the closed program has loaded the firmware through ioctls and sent boot commands, the messages have edges
that a stream loses, and the protocol has no name. A `/dev/gnss0` that nobody can read would help nobody. If the
protocol is ever documented, the driver's lower half can move there.

Compared with Samsung's driver: the receiver goes back into reset when the last program closes the device (Samsung's ran
on after `gpsd` died), and only then the 4 MiB return to the system; if it is not seen to go down, they do not. Lengths
and pointers from the firmware are checked: a frame of length 0 was an endless loop in Samsung's, a bad one blocked the
ring for ever. The mailbox handling follows the modem driver's; both use one owner for the shared regulator vote.

**Cost on battery:** none while closed. While open, one interrupt per batch of messages.

Sources (`exynos7885-dev/kernel_samsung_exynos7885`, `lineage-18.1`): listed at the top of the driver. Two choices made
in Samsung's configuration were followed: `CONFIG_GNSS_PMUCAL` is off, `USE_SIMPLE_WAKE_LOCK` is on.

## User space: an honest estimate
**There is no open replacement for `gpsd`.** I found no published description of its messages. But others run Samsung's
program without Android:

- **Galaxy S22** (Exynos 2200, also Kepler), project [unumS22linux](https://github.com/corpunum/unumS22linux),
  `tools/hardware/gnss/GNSS.md`, October 2026: stock `gpsd` in a small root folder next to Linux. The receiver ran and
  tracked satellites; indoors with two of them, so no position yet at that point.
- **Pixel 9a** (Kepler in the modem, over SPI), [linux-omarchy-mobile, pull request 185](https://github.com/derekross/linux-omarchy-mobile/pull/185):
  reports positions (54 of 56 sentences with a fix) with Google's daemon and a kernel driver that offers the same
  `/dev/gnss_ipc`, on a 7.3 kernel.

These are their authors' reports; I have not repeated them, and both chips are newer than ours. What it would take here:

1. A folder with Android's linker and libraries (from the phone's own SYSTEM partition), `gpsd`, `gps.cfg`, and stubs
   where a library is missing. In its `/dev` only `null`, `zero`, `random`, `urandom` and `gnss_ipc`: the S22 project
   found that `gpsd` also opens a modem device and disturbs its state. Its own user, no network, seccomp.
2. `gpsd` alone does not navigate: a small client must load Samsung's HAL library (`vendor.samsung.hardware.gnss@2.0-impl.so`)
   and start a session. The S22 project has one, Apache-2.0, for version 2.1 of that interface.
3. A bridge from the client's NMEA to GeoClue, so that apps see a normal location service, started only while an app
   asks.

Effort: days, not weeks, if the version on this phone behaves like the S22's. Risk: medium. Two things differ and
nobody has tried them: Android 9 programs instead of 12 and later, and a 2017 receiver. A first position without help
takes minutes under open sky; Samsung shortens that with assistance data from the network, which costs privacy (it tells
a server roughly where you are) and is the owner's choice.

**Meanwhile**, GeoClue can already locate from Wi-Fi and mobile networks, with a server's help.

## Proven and not
- **Proven:** it compiles without a warning (build [51630453546](https://github.com/iwankurnia/kite-os-phone/actions/runs/51630453546), 24 December 2026).
- **Only the phone can tell:** whether the receiver starts and answers; whether it reports being down after a reset
  (register 0x02c4; if never, the log says `not seen to go down` and 4 MiB stay taken until a restart).

## Test plan on the phone
1. Over SSH, with `dmesg -w` open in a second window: `sudo sh -c 'sync; modprobe kite-dt-switch set=gnss'`.
   Good: `/dev/gnss_ipc` exists, and `grep gnss /proc/interrupts` shows three lines with count 0.
2. Memory comes and goes: `sudo sh -c 'exec 3<>/dev/gnss_ipc; sleep 1'`; three seconds later
   `cat /sys/bus/platform/devices/120d0000.gnss/state` says `offline`, no warnings. Ten times.
3. Stop here until the folder for `gpsd` exists. Without firmware the receiver must not be started.
4. With it: start `gpsd` under `strace -f -e ioctl,openat`, watch `state` go to `online`, `frames` count up. Compare the
   order of ioctls with the driver. Then stop it: `state` goes back to `offline`.
5. Are calls, Wi-Fi and Bluetooth still fine while it runs? They share a regulator and a crystal.
6. Under open sky, 15 minutes with the client: satellites, then a position.
7. Sleep with it running: `sudo rtcwake -m freeze -s 20`; `state` should not be `fault`.

## Open questions for the owner
Is Samsung's closed program in its own locked folder acceptable, or should positioning stay with Wi-Fi and mobile
networks? And may it fetch assistance data?
