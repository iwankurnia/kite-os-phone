# Independent review: safety and what comes over the air

25 December 2026, two rounds on branch `wip/review`, a third by another reviewer on `wip/review3` and a fourth on `wip/review4`, over
what the third had changed. None of them wrote any of the reviewed code.
**Everything here comes from reading.** The fixes compile; nothing has been tried on a phone, and no fault was
reproduced with a real frame or a real modem. "Samsung" means the 4.4 kernel for this phone.

## Before the first start

- **Never start a build older than 63de475.** Before the power track was merged, the regulator node had the wrong address
  (at the right one its fixed voltages would have been applied unverified), the processors ran at 2288 and 1794 MHz where
  Samsung ends at 2184 and 1586, and the card slot could get 3.4 V instead of 3.0 V. All of that is gone from main.
- **Take the fixes below first**, at least "critical" and "high". Until then: Wi-Fi off, or only networks you own.
- The first start is the moment to read two lines in `dmesg`: `exynos7885-tmu ... hardware shutdown on/off at 115 C` and
  `energy model: ...`. The driver now arms that shutdown itself (0452). With "off" or "left off", the chip does not cut its
  own power when too hot and only Linux watches: do not leave the phone alone under load, and send the line.
- Leave `exynos7885_suspend.states`, `pmu_init`, `exynos7885_pmu.cpd` and `exynos7885_pd.allow_off` at their default, off.
- **A build without patch 0424 has no USB at all**: no network, console or adb over the cable. If you cannot see the phone from
  the PC, look at that first.
- The sensors have a new driver that no phone has seen (`SENSORS.md`). If they are silent, that is the driver, not a broken phone;
  leave `samsung_ssp_v2.flash_firmware` alone.
- Try USB adapters late, and watch `dmesg` for "OTG VBUS" when a charger or a computer is plugged in.
- **Do not start without 0508**, or keep the phone in sight under load: before it, "hardware shutdown on" may have been said of
  a shutdown that the power controller does not let through. The line `from S-Boot: ... PS_HOLD_CONTROL 0x8...` tells whether S-Boot
  had set that bit itself.
- **Use the development image for the first start** (`IMAGE.md`): the kernel's messages are on the screen then. In the normal
  image a kernel that stops early shows nothing. Take 0500 and 0503 first (below): without them a panic can end in a phone
  that stands still, and a wrong fuse in one that switches itself off a second after the logo.
- After two failed starts the third leaves out Wi-Fi, Bluetooth, sound, cameras, sensors and the graphics chip. That is meant so.
- `dmesg` is for root now (`sudo dmesg`).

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

Second round:

| | Fault | What it allowed | Commit |
|---|---|---|---|
| High | USB: the PHY's driver data lacked a field that Linux 7.3 needs (`n_phy_cfg`), so there was no PHY | no USB in either direction | 82e9474 (0424) |
| High | Sensor hub: a hub that does not answer counted as blank, its flash was erased and written at every start (if the firmware file was there). It never answers, the driver speaks another protocol | wear and, with an empty battery at the wrong moment, a hub without firmware | 0b95b6c (0421) |
| High | One list with the peers of all Wi-Fi interfaces, read by every sent frame, changed without a common lock | use after free by somebody who joins and leaves our hotspot, or when a second connection drops during traffic | 7edc458 (0425) |
| Medium | Regulatory rules of the firmware: room for 20, up to 50 taken | kernel memory overwritten by the firmware's configuration or a taken-over chip | 728b463 (0415) |
| Medium | Association answer without elements: NULL dereference when the packet filters are set, which is before each sleep | an AP crashes the phone when it goes to sleep | 67c6a7b (0417) |
| Medium | Country list and default country used without a look at type and length | reads past the end, or through a pointer the firmware chooses | 3d8cd4c (0416) |
| Medium | Sensor hub: works and a timer left running on freed memory after a failed probe, which is the normal case today | damage in kernel memory seconds after the start | 01fdb94 (0420) |
| Low | Login, DHCP and ARP frames came back with a header in front when the queue was full, or leaked a copy | lost frames, lost memory under load | 16fbf9d (0418) |
| Low | Sensor hub: late answer removed twice from a list, short frames read past the end, buffer freed too early | crash by a confused hub | 92ad95e (0422) |
| Low | Headset detection kept using the sound card after it was taken down | use after free, only when the card is removed or fails late | c803f40 (0423) |

Third round (video codec, cameras, GNSS, ABOX, codec, what is new since; the first start; the configuration):

| | Fault | What it allowed | Commit |
|---|---|---|---|
| High | From the second start on the DAC would have been muted: a mixer control read the opposite of what it wanted, and `alsactl` writes back what it read | earpiece and headphones silent, in calls too | 447de7c (0502) |
| High | Cameras: sensors took a new picture size while a pipeline started. The receiver writes to physical memory, without an IOMMU | any program that may use the camera overwrites up to 24 MB behind its buffer, unless the receiver has a limit nobody wrote down | a72d0f8 (0504, `chips/s5k*`, `sr846`) |
| Medium | A kernel panic restarted the sound DSP first: with a lock a stopped CPU may hold, and register reads that hang the bus | no restart after a panic, and its messages lost | ca633da (0500) |
| Medium | The hardware shutdown at 115 C was armed in the same write that changes how the temperature is measured | with a wrong fuse or other settings in S-Boot, power off at each start, without a word | 2cd8af0 (0503) |
| Medium | ABOX: tables filled by the DSP written one entry too far, gear 0 as index -1, names without an end, 96 KiB of foreign memory mapped for call streams | from the DSP, and so the modem's voice software, into the kernel | 576dae5 (0501) |
| Medium | A probe of ABOX that failed half way left a pointer to freed memory for Bluetooth and the modem | memory damage on a phone whose sound does not start, as may be on a first day | 576dae5 (0501) |
| Medium | The firewall's rules use `log`, whose target was not in the configuration; `nft` loads all or nothing | no firewall at all once it is installed | 8503267 |
| Medium | Calls: the lower microphone on both sides, where Samsung's voice software gets two different ones | noise suppression without anything to go by; at worst it takes the voice away | dcd3beb |
| Medium | S-Boot was not told that a restart is one (`INFORM2`), as Samsung's kernel does each time | with a cable in, a restart taken for a phone switched off on its charger | 04a77ec (0506) |
| Low | Bluetooth call streams: up to 128 KiB in a ring of 8 KiB | the DSP stops, and with it all sound | f734fe2 (0505) |
| Low | Cameras: a control refused while the sensor was still awake kept the link rate of the last mode | no picture when a photo follows the preview within a second (`sr846`) | a72d0f8 |
| Low | A second camera took the first one's DMA memory; nothing stopped a camera for a system sleep | broken pictures; full power through the night | a72d0f8 (0504) |
| Low | No multicast (finding printers and speakers), `dmesg` readable by all (names and addresses of everybody's Wi-Fi around), controls without a look at their range | | 8503267 |

Start-up (4ffc193): a start that fails twice is followed by a careful one, the rescue mode can be asked for with Volume up, and
the development image shows the kernel's messages. Before, a driver that stops the phone would have done so for ever.

Fourth round (0500 to 0506, the careful start, switching off):

| | Fault | What it did | Fixed in |
|---|---|---|---|
| High | The shutdown at 115 C is raised by the temperature sensor and carried out by the power controller, if bit 31 of `PS_HOLD_CONTROL` lets it. Samsung sets that bit at each start; our kernel has it in a table that is off by default | the last protection against overheating announced as on and possibly without effect, unless S-Boot sets the bit | 0508 |
| High | Switching off with a charger in did not work: a second's wait, a panic, KiteOS again after ten seconds | the phone could not be switched off while it charges. With 0506 S-Boot was even told that it was a restart | 0507 |
| Medium | The port's 5 V for USB devices stayed on when the phone was switched off: the chip runs from the battery | a memory stick left in it empties the battery; a charger plugged in instead meets our 5 V | `s2mu004-typec.c` |
| Medium | A reset waits for blocks that hang, without the time limit Samsung sets | a restart after a hang may hang, too | 0507 |
| Medium | Started at 100 C or more, the hardware shutdown stayed off until the next restart | no last protection just when the phone comes back from an overheating | 0508 |
| Medium | A start that fails for good was repeated for ever, and a fault screen stayed lit for ever | an empty battery overnight | `init` |
| Low | The rescue mode ended every `dd` once an hour and at each press of a button | a copy of a partition cut off without a word | `init` |
| Low | Asking for the rescue mode counted as a failed start | a careful start nobody needed | `init` |
| Low | A process that listens to the buttons could outlive the start-up image | the input device open in KiteOS, for 20 seconds at most | `init` |
| Low | No reading with Samsung's settings of the sensor passed as "cool" | no throttling at all | 0508 |
| Low | The switch-off wrote the reset value of other Exynos chips over all of `PS_HOLD_CONTROL` and did not wait for the power key | the phone may start again when the key is held | 0507 |

What 0508 does when a reading makes no sense, in this order: (1) S-Boot's own settings already show the limit or more, or the fuses give
no usable limit: nothing is changed and bit 31 is not touched. (2) With Samsung's settings the sensor shows nothing, or less than 15
degrees below the limit: S-Boot's settings come back, the shutdown stays off, bit 31 is not touched, and the log says so. If it was
S-Boot's reading too that was high, it is tried again below 85 C. (3) Only when both are plausible is the shutdown armed, and then
bit 31 set. Samsung sets the bit without any such look, before its sensor driver starts.

Does anything but a charger count as one when the phone is switched off? No. Only the S2MU004 says "online" in this kernel, and not while it
feeds the port itself (USB devices); a keyboard's or mouse's battery is of the type "battery" and is not asked; a hotspot has none. For a
second after a USB device is pulled out the old answer may still stand: the phone then restarts, sees no charger, and starts KiteOS.

The rest of Samsung's start-up table for the power controller, which we leave out, was looked through group by group: `POWER.md`, last part.

Read again without a finding: the patches 0500, 0502, 0504 to 0506 and the sensors' drivers do what their text says, also when they fail half
way (a second probe of the sound card, a camera that does not start again after sleep, a format changed in the middle). The names in
`careful.conf` are those of the modules. `alsa-restore` without its end, and the microphones of a call, are as described.
`loglevel=7` costs the development image an estimated 5 to 10 seconds, as each line is drawn, and shows the names and addresses of the
Wi-Fi networks around on the screen: not a photograph to publish.

Samsung's private ioctls, 4,000 lines that this kernel can never call, are no longer built, nor is `/proc/driver/unifi*/big_data`,
which went on with a NULL device and could show 100 bytes and more of the stack (16dcc1d, 0419).

Closed afterwards on `wip/sensors`, by another author; also by reading and compiling only:

| | Fault | What it allowed | Patch |
|---|---|---|---|
| High | The sensors' driver spoke another protocol | no sensors; replaced by `chips/samsung-ssp-v2`, with tests. 0055, 0069, 0071, 0072, 0101, 0420, 0421 and 0422 are gone with the old one. The flash is written only if the owner asks for it **and** the hub does not start | `SENSORS.md` |
| Medium | Two locks taken in opposite order when the Wi-Fi firmware dies (`slsi_start_mutex`, the core's own). The window was not microseconds: closing the service held the lock for up to 30 seconds while it waited for the work that wanted it | Wi-Fi and Bluetooth dead until a restart | 0450 |
| Medium | Hardware shutdown at 115 C left to the boot loader | nobody knew whether it is armed; now set as Samsung does, at each start and after each sleep, registers compared one by one | 0452 |
| Medium | USB host detection trusted an undocumented bit | 5 V against a charger, but for the guard. The bit counts only when the CC pins show a sink; three registers of Samsung's setup were missing and are the likely reason for the odd answer | `s2mu004-typec.c` |
| Low | Mixer control "OVP Tuning Value" | every program with the sound card could change the headphone output's over-voltage protection. Our own sound profile set it too, and would have got 0x64 where Samsung has 0xf5. Now fixed in the device tree | 0451 |
| Low | `/proc/driver/unifi*` readable by all | the phone's Wi-Fi address and those of others in the network | 0453 |

Fifth round, 27 December 2026 (`wip/kernel-rest`): the points that were open, and what had not been read. Bluetooth's were brought about with a made-up chip and the
address sanitiser (`tests/drivers/bluetooth.c`: each part fails with the former driver); the others by reading.

| | Fault | What it allowed | Patch |
|---|---|---|---|
| High | Bluetooth: events are gathered into a buffer of 1029 bytes; when they filled it to the last byte the next one was written behind it, up to 258 bytes | damage in kernel memory in normal use, by many reports at once: a room full of beacons. No attacker needed, though one could aim for it | 0510 |
| High | Bluetooth: our "close" and theirs for the headphones' channel at the same moment | the same memory freed twice, by a paired device that hangs up when we do | 0510 |
| Medium | Bluetooth: waiting for a connection's first event, the reader returned the time left as a number of bytes | up to 250 bytes of an old buffer read as events | 0510 |
| Medium | Bluetooth: positions, lengths and handles checked in the shared memory and read there again; a crash that is only claimed | a taken-over radio chip: endless loops, reading past the memory, writing into a table at an index of its choice | 0510 |
| Medium | Wi-Fi: where a sent frame goes was read back from the descriptor in shared memory; the same for the length of its IP header | a taken-over chip has a frame, up to 64 KB of it, written behind the shared memory, or a checksum taken over 4 GB | 0511 |
| Medium | Sound DSP: the list of its controls was checked where it lies and used from there for ever | names, limits and numbers changed after the check | 0512 |
| Low | Bluetooth: an event handed out early was remembered beyond the end of the service | an event of the next start swallowed: a start that does not answer | 0510 |
| Low | Wi-Fi: an interface used after the lock that keeps it was let go, for a frame given back while a hotspot ends; a descriptor at the very end of the memory; a segment lost; a lock released twice on an error path; a mutex waited for inside an RCU section when the self-test reports | use after free in a window of microseconds | 0511, 0514 |
| Low | Power firmware: channels and plug-ins followed without a look whether they lie in its SRAM | with another firmware than the one Samsung's kernel knows, a bus error before the screen comes. The stock kernel of March 2026 has the same address, so nothing of the kind is expected. A channel or a plug-in that does not fit is left out, the others go on; without DVFS the clocks stay as the boot loader left them. The name of a plug-in's file at an odd address was an unaligned access: read by words now | 0513, `tests/drivers/acpm.c` |
| Low | Every Wi-Fi network saw the factory's address | places that share what they see can follow the phone | `60-kite-phone.conf`: an address of its own for each network, the same each time |
| Low | Raw values of the movement sensors readable by all | typing can be guessed from them, and reading switches the sensor on | `81-kite-jackpotlte-sensors.rules`: for root; programs ask iio-sensor-proxy |

Read in this round without a finding: the USB PHY (0003 to 0005, 0424): its tuning is Samsung's for this phone byte for byte in device mode (`usb_hs_tune` in `exynos7885-jackpotlte_common.dtsi`); as a host Samsung uses
a lower voltage reference (`tx_vref` 1 for 13), we do not: a stronger signal than needed, no danger. Processor idle, power-down and frequency (0012, 0027 to 0030, 0105 to 0107, 0414, `exynos7885-bus`, `exynos7885-cpu-volt`):
nothing in Linux sets a voltage there; each core writes its own register, the clusters stay on. ABOX's power on, off, sleep and voice area: when the DSP does not start, two of its clocks stay on until the next restart.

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

- **Video codec** (0300 to 0307, `cmu-mfcmscl`, off until switched on): sizes, counts and planes from the firmware are bounded, its
  memory is behind a SysMMU of its own, power and clock sequences are Samsung's (`pmucal_local_exynos7885.h`), and closing, idle
  and sleep exclude each other. Not checked: that a SysMMU interrupt stays away while an access is held.
- **GNSS transport** (off until switched on): lengths and pointers from the receiver are checked, its memory goes back only when
  it is seen to be down, and `/dev/gnss_ipc` is root's.
- **Camera sensors, headset jack, sensor hub and its flash path:** supplies, order and limits as Samsung's; the hub's flash is out of
  reach without the owner's switch, a hub that does not start, a file of this phone, and a charger.
- **Regulators, second look:** first voltage and step of all 19 LDOs of the S2MPU08 are Samsung's.
- **Speaker** against `Tfa9872.cnt`: `AUDIO.md`. Samsung's own calibration runs it from the battery at 12 dB; we stay at 6.
- **USB-C**, since the change of its CC settings: 5 V go out only when the CC pins show a sink and nothing else feeds the port.

## Known holes of this Wi-Fi driver

CVE-2024-27364, -27365 and -27368 are in this copy and fixed above; -27366 is caught by an older check. CVE-2024-27387,
-49197, CVE-2025-52908 and -52909 are in Android's vendor commands and NAN, which are not built; the array sized by
`num_rings` is there, too. The private ioctls (`ioctl.c`) are not built any more. For CVE-2020-12749,
CVE-2019-20541 and -20531 no public description names the code, so nothing can be said.

## Open, with the risk

- **The radio chips' firmware** is Samsung's, at the latest from January 2023, and gets no more updates. Faults inside it cannot be mended here,
  FragAttacks included. No way from a taken-over chip into Linux is known any more; it can still
  keep a processor busy by ringing without end, and it sees and changes everything that goes over the air.
- **USB host detection** wants a test with real adapters and chargers. If an adapter is not found, the line "PLUG_MON1 ...
  PLUG_MON2 ..." in `dmesg` says what the pins saw.
- **Switching off with a charger in** rests on S-Boot doing for us what it does for Samsung's kernel. If it does not, KiteOS starts again.
  Samsung also stops the power controller's own processor (`exynos_acpm_reboot()`) before each restart and switch-off; we do not, as the
  port restarted well without.
- **Hardware shutdown** is armed by our driver, but that the chip really switches off at 115 C is not something to try out.
- **Sensors:** a program of the person at the phone can still ask iio-sensor-proxy for light, position and proximity, as on every Linux computer. The raw movement is for root.
- The kernel's own safety nets are on since the first round (`FORTIFY_SOURCE`, hardened lists, slab and user copies, stacks with
  guard pages, memory cleared on allocation).
- **`RANDOMIZE_BASE` is not on, and should not be before the first start.** It moves the kernel to an address nobody can guess, against somebody who is in a program already and has a hole in the kernel.
  It needs a random number from the boot loader (`/chosen/kaslr-seed`); without one the kernel says so and stays where it is. S-Boot hands none over, the cores have no instruction for it, and a
  number made of the serial number would be the same at each start. Samsung's EL3 has one (`SMC_CMD_RANDOM`, 0x82001012 in `include/linux/smc.h`): uniLoader could ask. That is a call into a closed
  program from the first code that runs, and a kernel that relocates itself before it can say anything, for a protection that a single address leaked elsewhere takes away. Worth a try once the phone starts
  every day; on by itself it does nothing.
- **The phone's own Wi-Fi address is shown to every program**, as the interface's permanent address (`ip -d link`, `/sys/class/ieee80211`). There is no simple honest way to hide it: it would have to go from three places
  of the kernel, and a program would find the phone again by `/etc/machine-id`, the storage's number (`/sys/block/mmcblk0/device/cid`) or the name of the phone. Android closes all of these with a system of
  permissions. Networks do not see it any more (above).

Not a fault after all: the suspected race over a saved scan result (`mlme_scan_ind_skb`). Everything that writes, reads or frees
it runs from one ordered work queue of the interface, and taking the interface down empties that first.

## Buffers on the stack and DMA

`VMAP_STACK` breaks drivers that hand a buffer on their stack to DMA. None in this build does. Searched: every `dma_map_*`,
`sg_init_one`, `virt_to_phys`, `virt_to_page`, SPI and I2C transfer in the code that is not mainline's, and in its Exynos SPI, I2C and
ADC drivers. The new sensor hub driver has buffers of its own for each direction, also for the flash. ABOX maps only buffers from the DMA allocator; its
compressed playback, which would use `virt_to_phys` wrongly, is not built. SCSC, ACPM and SPEEDY copy to registers and
shared memory.

## Not read

- Wi-Fi: debug code (test functions behind `/dev/s5n2560udi0`, which only root can open; `fw_test.c` was read and is
  reached that way only). The core's log ring is not in the build at all, nor are its collector and `mxlogger.c`: the messages
  go to the kernel log. The rest of what is built was read, in the three rounds together.
- ABOX: its compressed playback (not built), its dump and effect files (not built), and the route tables, which a script compared.
- The codec's mixer tables have been compared with Samsung's by script since: 50 of 52 are identical, the other two differ on
  purpose (supply widgets for the microphones, the OVP control). So are the register writes of 58 functions; the few that
  differ are writes Samsung's own register map refuses (0x7D) or that belong to its TV aerial.
- What the closed firmware of codec, GNSS, sound and radio does with what it is given.
- dwc3, V4L2, ALSA and the rest of mainline's own code.
- The image, start-up and flashing track: only its `init` and firmware list were looked at. They write to KiteOS's partition
  only and lock the others. Its parsers of Samsung's partitions were not read.

## Proof so far

Third round: tests/kernel starts a small Debian 13 on the phone's configuration in QEMU, on a Cortex-A53, and looks at systemd,
sandboxes, the firewall, encrypted disks, compressed memory and every module (workflow "Kernel boot"). Run 51667741335:
all of it good, with 164 modules loaded and unloaded and no warning from the kernel. It found one gap by itself (squashfs files with
zlib). The mended drivers compile and nothing more: none of 0500 to 0506 has met the hardware.
Kernel run 51667741319 is the last of the kernel's sources. Image run 51667935044, with the new start-up: 37 of 38 checks good, the rescue mode by button and
the careful start's way to the sign-in among them. The one that failed asks whether that start really left the firmware out and
said so; it looked before the service that writes the notice had run, most likely. The test was changed (82c7c08), and **its next run
was cancelled before it got there: that check is still open.**

The patches apply without fuzz and the kernel with the configuration of main compiles: Kernel run 51647285842 for the second round,
51639697367 for the first, 51653792885 for `wip/sensors`. The modem code was not changed, so its workflows did not run on this branch. The USB, sensor hub
and list faults are as unproven on a phone as the rest. What it has to show:

```bash
cat /sys/devices/system/cpu/cpufreq/policy*/related_cpus    # two lines: 0 1 2 3 4 5 and 6 7
dmesg | grep -E 'exynos7885-tmu|energy model|OTG VBUS|Mbulk|mbulk|the DSP names'
dmesg | grep -E 'usbdrd|dwc3|samsung-ssp-v2|Bad (regulatory|country|default)'
```

A line with "Mbulk", "mbulk", "the DSP names" or "Bad ..." in normal use means that one of the new checks refuses something honest:
send it.
