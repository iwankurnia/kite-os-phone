# Independent review: safety and what comes over the air

25 December 2026, on branch `wip/review` (main at 63de475 merged in). The reviewer wrote none of the reviewed code.
**Everything here comes from reading.** The fixes compile; nothing has been tried on a phone, and no fault was
reproduced with a real frame or a real modem. "Samsung" means the 4.4 kernel for this phone.

## Before the first start

- **Never start a build older than 63de475.** Before the power track was merged, the regulator node had the wrong address
  (at the right one its fixed voltages would have been applied unverified), the processors ran at 2288 and 1794 MHz where
  Samsung ends at 2184 and 1586, and the card slot could get 3.4 V instead of 3.0 V. All of that is gone from main.
- **Take the fixes below first**, at least "critical" and "high". Until then: Wi-Fi off, or only networks you own.
- The first start is the moment to read two lines in `dmesg`: `exynos7885-tmu ... hardware shutdown on/off` and
  `energy model: ...`. With "off", the chip does not cut its own power when too hot and only Linux watches: do not
  leave the phone alone under load.
- Leave `exynos7885_suspend.states`, `pmu_init`, `exynos7885_pmu.cpd` and `exynos7885_pd.allow_off` at their default, off.
- Try USB adapters late, and watch `dmesg` for "OTG VBUS" when a charger or a computer is plugged in.

## Fixed

Patches are in `socs/exynos7885/patches`. "AP" is an access point, or somebody who pretends to be one.

| | Fault | What it allowed | Commit |
|---|---|---|---|
| Critical | WMM element of an association answer copied into an array of four without a limit | an AP writes up to 228 bytes of its choice into kernel memory when we connect or roam | 67660dc (0401) |
| Critical | Length of failed connections, disconnects, roams, scan results, action and TDLS frames not checked; one went negative | memory read or written past the end; same class as CVE-2024-27364 and -27368 | 06326a2 (0400) |
| High | A-MSDU subframes shorter than 8 bytes | write behind the buffer by somebody in the same network; also takes the known CVE-2020-24588 injection away | 35ddbe2 (0402) |
| High | RIC element with an error status in a roaming answer | endless loop with the network locks held: the network hangs until a restart | 5a223e8 (0403) |
| High | Each sent video or voice frame decremented a word outside its table | silent damage in kernel memory in normal use, no attacker needed | 50b956c (0404) |
| High | CPU cores of a cluster had lost their common clock setting (0109 dropped `opp-shared`) | cores fight over one clock, memory too slow under full load, wrong voltages in the energy model | 6d9a6da (0414) |
| Medium | Descriptors of the Wi-Fi firmware read twice, lengths believed | a taken-over radio chip reaches the kernel; includes CVE-2024-27365 | 64f319f (0405) |
| Medium | Block-ack buffer freed under a running session; configuration values and channel tables unchecked | use after free, reads past the end | 2136bf1 (0406) |
| Medium | Ring positions in shared memory believed (core, logging, crash record) | as 0405 | 886f4ac (0407) |
| Medium | Bluetooth: long IQ report, large handle, lock dropped while reading AVDTP | overflow by the chip; use after free by a paired device that disconnects at the right moment | 89170ee (0408) |
| Medium | Temperature sensor: always one-point trimming; no value at all without a fuse | throttling and shutdown at the wrong temperature, or never | dc75b23 (0409) |
| Medium | USB port: 5 V switched on although a charger feeds it, if an undocumented bit says "device" | two supplies against each other | 4e24c52 |
| Medium | Hotspot at 80 MHz: extended capabilities longer than 10 bytes | stack overflow, crash | ae43c7b (0411) |
| Low | Sound DSP: addresses, sizes and channel numbers in its messages believed | a crash of the DSP takes the phone down; way from the modem's voice software into the kernel | 513515a (0410) |
| Low | USB boost left on after a failed step | 5 V stays on, no charging | d9e7eed |
| Low | Lock released that was not taken; network names compared without their length | | 1b8ff13, b0493c0 (0412, 0413) |

## Read, nothing found

- **Charger, gauge, battery thermometer** against Samsung's code and battery data: limits, temperature zones, watchdog and
  charge voltage agree. An open or shorted thermometer blocks charging. The gauge does not reload its battery data after
  losing power completely, so the percentage can be wrong then; no danger.
- **Speaker amplifier:** boost off in every path, gain capped in the driver, register fields as in Samsung's header. That
  full scale stays within what the speaker takes is still a calculation; `AUDIO.md` test 2 comes first.
- **Vibration, LEDs, flash:** within Samsung's limits (flash 300 mA of its 1200, torch 70 of its 75).
- **Regulators:** names, registers and ranges at the new address. The step size of each LDO was not compared one by one.
- **Clocks (0106 to 0109, `bus`, `cpu-volt`):** CPU, GPU and memory levels end where Samsung's do (2184, 1586, 1100, 1794 MHz)
  and memory never goes below its 420 MHz. The floors per CPU and GPU clock match. Nothing in Linux sets a voltage for
  them: the numbers in the device tree only feed the energy model, the firmware sets the real ones.
- **Sleep and power domains:** the register tables were compared with Samsung's by script. Identical but for one bit
  that another driver owns on purpose, and for added checks that a block has power. All off by default.
- **Screen:** panel commands byte for byte Samsung's; DECON and DSI driver.
- **Modem link** (`samsung-sipc`, `cp`): positions and sizes from shared memory are read once and checked, frames copied
  before they are looked at. **`kite-modemd`:** every length checked, texts from the network cannot inject AT answers,
  overflow checks on.
- **IMEI:** the firmware partition is only opened for reading, the EFS partition is set read-only and mounted without its
  journal, and the modem writes to a copy. No kernel driver writes to a partition. What remains is a person or a program
  with root rights writing to the whole disk: the locks are per partition. Keep a copy of EFS off the phone.

## Known holes of this Wi-Fi driver

CVE-2024-27364, -27365 and -27368 are in this copy and fixed above; -27366 is caught by an older check. CVE-2024-27387,
-49197, CVE-2025-52908 and -52909 are in Android's vendor commands and NAN, which are not built; the array sized by
`num_rings` is there, too. The private ioctls (`ioctl.c`) are built but this kernel never calls them. For CVE-2020-12749,
CVE-2019-20541 and -20531 no public description names the code, so nothing can be said.

## Open, with the risk

- **The radio chips' firmware** is Samsung's, at the latest from January 2023, and gets no more updates. Faults inside it cannot be mended here,
  FragAttacks included. A taken-over Wi-Fi chip has fewer ways into Linux now, but not none: descriptors of frames being
  sent are still read from shared memory, and Bluetooth loops can be made to spin.
- **A possible race** over one saved scan result between a scan and a disconnect (`mlme_scan_ind_skb`). Not proven; a crash
  at worst, hard to hit on purpose.
- **USB host detection** still trusts the undocumented bit; only the 5 V are guarded. It wants a test with real adapters.
- **Hardware shutdown** at 115 C is armed by Samsung's kernel; here the boot loader is trusted with it (see above).
- **Sound DSP:** a DSP that changes a description after it was checked is not caught.
- **The kernel's own safety nets are mostly off:** `FORTIFY_SOURCE`, `SLAB_FREELIST_HARDENED`, `LIST_HARDENED` and
  `RANDOMIZE_BASE` are not set, and `HARDENED_USERCOPY` is built but idle without `HARDENED_USERCOPY_DEFAULT_ON`. With 95,000
  lines of vendor code that parses radio frames, the first three and the last are worth their small cost; the first would
  have stopped some of the overflows above. Not changed here: they concern every driver and want a measurement.
- `/proc/driver/unifi*/mac_addr` can be read by every user of the phone.

## Not read

- Wi-Fi: most of `mlme.c`, `cfg80211_ops.c` and `mgt.c` apart from the parsers, `scsc_wifi_fcq.c`, `tx.c`, `udi.c`, `cm_if.c`, `dev.c`,
  `fw_test.c`. Core: `scsc_service.c`, most of `mxman.c`, `mifproc`, the log ring. Bluetooth: most of `scsc_bt_module.c`.
- ABOX apart from its interrupt handlers, log, crash dump and patches 0201 and 0205 (call sound); the codec, headset jack.
- USB PHY: only the two small patches (0003, 0004), which touch signal tuning and add no parser. dwc3 is mainline's.
- 0100 and 0101 (sound and sensor hub in sleep), the video codec, cameras, GNSS, sensor hub.
- The image, start-up and flashing track: only its `init` and firmware list were looked at. They write to KiteOS's partition
  only and lock the others. Its parsers of Samsung's partitions were not read.

## Proof so far

The patches apply without fuzz and the kernel with the configuration of main compiles: Kernel run 51639697367 on 6d9a6da
(before it 51638367542 and 51638937509 for the first parts, with the older, larger configuration). The modem code was not
changed, so its workflows did not run on this branch. What the phone has to show:

```bash
cat /sys/devices/system/cpu/cpufreq/policy*/related_cpus    # two lines: 0 1 2 3 4 5 and 6 7
dmesg | grep -E 'exynos7885-tmu|energy model|OTG VBUS|Mbulk|mbulk|the DSP names'
```

A line with "Mbulk", "mbulk" or "the DSP names" in normal use means that one of the new checks refuses something honest:
send it.
