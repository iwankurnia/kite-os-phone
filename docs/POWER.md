# Sleep and power

Galaxy A8 (2018), Exynos 7885, Linux 7.3. State of 24 December 2026.

**None of this branch has run on a phone.** What compiles, and what the port had already shown, is marked below. Values
come from Samsung's 4.4 kernel for this phone unless a comment next to them says "estimate".

## How the phone sleeps

Linux freezes the programs, suspends the devices and stops the CPUs. What happens next is one of three states
(`/sys/power/mem_sleep`):

| State | What stops | What wakes it | Here |
|---|---|---|---|
| `s2idle` | CPU cores powered down one by one (C2); memory at 420 MHz, buses at 107 MHz; screen, touch, sound path off | any armed interrupt | **default** |
| `shallow` | Samsung's SICD: clocks stop, memory refreshes itself, nothing loses its registers | any armed interrupt | off, `states=1` |
| `deep` | Samsung's SLEEP with the sound and display block kept on: everything else loses power | only what the PMU's masks let through | off, `states=2` |

`deep` is not Samsung's full SLEEP, because the display driver lives on what the boot loader programmed; without power
that would be lost. It is the state Samsung uses for a call with the screen off.

### What each part does

| Part | Going to sleep | Was wrong before |
|---|---|---|
| Sound (ABOX) | streams stop, amplifier off; DSP stays up in s2idle, is put down in the deeper states | started twice after a sleep: the "glitches" |
| Wi-Fi, Bluetooth (SCSC) | stays connected if wake on WLAN is set, firmware told the host sleeps; else a clean disconnect | its interrupt could not wake the phone, NetworkManager was told the card cannot do it |
| Screen | black frame, panel asleep, no frames sent; memory floor dropped | "off" was a black picture at 60 frames a second |
| Touch | controller asleep, no wake | never slept |
| Sensor hub | sensors off, told to sleep; held in reset if it does not answer (`SENSORS.md`) | a silent hub stopped every sleep |
| Charger | **refuses to sleep while charging**: its watchdog wants an answer every 80 s, and the temperature is watched | same, on purpose |
| USB-C, fuel gauge | interrupts armed as wake-up sources | USB-C was polled ten times a second |
| PMIC | RTC alarm wakes | addressed at the wrong SPEEDY device: no regulator request had ever worked, and there was no alarm |
| CPUs | unplugged cores lose power | they stayed on |

Wake-up sources: power key, RTC alarm, USB plug and charger, Wi-Fi and Bluetooth where user space asks for them, the
modem (its own driver). The headset jack shares the PMIC's line, so a plug may wake the phone too. Touch does not.

### What user space has to do
- Sleep is masked today by `sleep.conf.d/60-kite-jackpotlte.conf` in the image. Lift it when steps 1 to 4 below have passed: `sudo mkdir -p
  /etc/systemd/sleep.conf.d && sudo ln -s /dev/null /etc/systemd/sleep.conf.d/60-kite-jackpotlte.conf`, then a restart (the file itself would come back with the next update). Back: remove that link.
- Stay connected: NetworkManager `[connection] wifi.wake-on-wlan=2` ("any"). The phone then wakes for each packet the
  filters let through and must go back to sleep by itself.
- `systemctl suspend` does not look at kernel wake locks. Read `/sys/power/wakeup_count` before and write it back, or a
  message or call that arrives while falling asleep waits until the next wake-up.
- Screen off but not asleep: write 1 to the touch screen's `/sys/class/input/inputN/inhibited`, else it goes on
  scanning. The grip sensor measures only while a program has it open.
- Sleep is refused with "busy" while charging. That is no fault; do not retry in a loop.

## Awake
- **Memory clock** follows the CPUs and the GPU by Samsung's floors (420 to 1794 MHz); it was pinned at 1794 MHz. Up at
  once, down after 40 ms (`exynos7885_bus.down_delay_ms`). A driver that needs more asks with `dev_pm_qos`
  (`DEV_PM_QOS_MIN_FREQUENCY`, kHz) on the `mif_bus` device; the screen asks for 676 MHz,
  the modem for what its mailbox says. Camera streaming may need one.
- **CPU** limits are the stock ones again (A73 2184, A53 1586 MHz; the port ran 2288 and 1794). The energy model lets the
  scheduler choose the cheaper core. Voltages come from the firmware's table when it can be read, else they are estimates;
  the capacitance per MHz is the hi3660's (same cores, other process): an estimate.
- **Screen**: frames only while the picture changes. Brightness works through the panel ("panel" in
  `/sys/class/backlight`).
- **Sensors** run only while somebody reads them: nothing with rotation and automatic brightness off, about six interrupts
  a second with both on.
- **Interrupts**: idle ticks off, RCU callbacks lazy and offloaded, lockup detector only in the debug kernel, temperature
  every 2 s (0.25 s when hot). Interrupts of the temperature sensor instead of a timer are the next step there.
- **Power domains** of ISP, camera and GPU stay on unless allowed to go (below). The codec's belongs to the video
  track (`VIDEO.md`) and stays as the boot loader left it until `kite-dt-switch set=video`.
- **Memory**: zram and multi-gen LRU are built in; the image chooses the sizes.

**Is there internet, or a sign-in page?** NetworkManager asks Debian's server (`21-kite-connectivity.conf`, one page of a few hundred bytes) at each new connection, by event, which is when a hotel's Wi-Fi has to be noticed. After
that once an hour, and after 1, 2, 4 ... seconds, up to the hour, while there is none. Its timer is an ordinary one of glib's: it stands still while the phone sleeps and never wakes it, so an hour is an hour awake. While the page
of such a network is open it is asked after each page that has come (`kite-network-page`), by event. Settings, Network, "Internet check" switches it off.

## Kernel size
Before (main 33e9f5e, run 51629599432) and after (with modem, video and GNSS on top, as modules; run 51636965492):

| | Before | After |
|---|---|---|
| Image | 30,218,248 | 16,748,552 bytes |
| Boot image without an initramfs (limit 33,554,432) | 30,328,832 | 16,865,280 bytes |
| text / data / bss | 21,876,846 / 8,064,910 / 542,096 | 12,442,766 / 4,073,448 / 368,248 bytes |

About 13 MB less memory taken at start, and 16 MB of room for the initramfs instead of 3. What finds faults (lock
checking, lockup detector, debugfs, tracing) is in `kernel/config/debug.config`; that kernel's Image is 26 MB, which
leaves about 7 MB for its initramfs.

## Switches, all off by default
Each can hang the phone; hold power and volume down for ten seconds to get out. Nothing survives a restart.
Files are in `/sys/module/<module>/parameters/`.

| Switch | What it does | What could go wrong |
|---|---|---|
| `exynos7885_pd.allow_off` = 4, 1, 2 | GPU, ISP, camera lose power when unused | a driver touches a register without power: hang. Camera needs runtime PM in `csis` first |
| `exynos7885_pmu.cpd` = 1 | an idle CPU cluster loses power | hang in idle |
| `exynos7885_suspend.pmu_init` = 1 | Samsung's boot-time PMU and clock gating setup | hang at once |
| `exynos7885_suspend.states` = 1, 2 | `shallow`, `deep`; runs `pmu_init` too | no wake-up; with `deep`, a block that comes back without its registers |
| `snd_soc_abox.suspend_dsp` = 1 | DSP put down in s2idle too | no sound after a sleep |

`clk_ignore_unused` is still on the kernel's command line. The clocks known to be needed are marked now, so it can go;
that is step 8, because a missing one hangs the boot.

## On the phone, in this order

Use the debug kernel (workflow "Kernel", `extra_config=kernel/config/debug.config`) for steps 1 to 5, the normal one from
6 on. `kite-power-check` is on the phone. **Unplug it**: it does not sleep while charging. The development image's ssh listens on the cable only: type the steps in Terminal, or, on a Wi-Fi
of your own and until the next restart, `sudo mkdir -p /run/sshd; sudo /usr/sbin/sshd -p 2222` with the Firewall off. After each step save `dmesg`, and stop at
the first that fails. No step writes to flash beyond ordinary files.

1. **Awake.** `kite-power-check all`. Screen on and off by the power key ten times; the picture comes back, brightness
   moves, touch works. `kite-power-check wakeups` with the screen off: no `decon`, no `s2mu004` counting up.
2. **Regulators.** They take effect for the first time, so before anything else: `grep . /sys/class/regulator/*/microvolts`
   against the ranges in `exynos7885-jackpotlte-wifibt.dtsi`, SD card and Wi-Fi still work, nothing gets warm.
3. **Sleep in parts.** `echo N > /sys/power/pm_test; echo mem > /sys/power/state` with `s2idle` selected, for N =
   `freezer`, `devices`, `platform`. Each comes back after 5 s. After each: Wi-Fi, sound, touch, screen.
4. **Real s2idle.** `echo none > /sys/power/pm_test`, then `kite-power-check sleep 1`: wakes by the alarm. Then by power
   key, USB plug, charger. Then twenty times in a row, then with music playing, then `sleep 60`.
5. **Wi-Fi and modem.** A call and a text from `s2idle`. A fast download over the mobile network:
   `/sys/class/devfreq/*/cur_freq` follows the modem. With wake on WLAN: a ping from
   the laptop wakes it, and it is still connected after an hour. Without: it reconnects.
6. **Drain.** `kite-power-check drain` with screen on, screen off, and `sleep 60`. These are the numbers to beat.
7. **Awake extras**, one at a time, with a day in between: `allow_off=4`, then 5, then `cpd=1`. Measure each.
8. **`clk_ignore_unused`** off the command line, on a boot image that can be replaced from download mode.
9. **Deeper sleep.** `pmu_init=1` alone, use the phone for an hour. Then `states=1`, `echo shallow > /sys/power/mem_sleep`,
   steps 3 (add `processors`, `core`) and 4. Only when that holds: `states=2`, `deep`. The kernel prints what woke it
   ("exynos7885-suspend: slept, woken by ..."). "did not sleep" with a request bit set names the block that kept memory on.
   After `deep`, compare a checksum of a large file in `/dev/shm` from before.

## Shared with the modem and Wi-Fi
PMU registers (offsets from 0x11c80000) this branch uses and others may read or write:
- 0x0644, 0x0648, 0x064c, 0x0650, 0x0654: wake-up masks. Written before a deep sleep with the
  values of Samsung's device tree for this phone, whose modem uses the same interrupts (SPI 55, 19, 217). Which bit is
  which interrupt is written down nowhere: that a call wakes the phone from `deep` has to be tried.
- 0x0628: who may hold the memory clock, including modem, GNSS and Wi-Fi. Written with Samsung's value.
- 0x8400: the same for the power processor (APM): modem and GNSS let through. 0x00d4: requests, only read. CENTRAL_SEQ of the AP: only on the way into `shallow`/`deep`.
- 0x3648 bit 2, the vote for the shared regulator, has one owner (`exynos7885-shared-reg.c`). Samsung's boot-time setup
  clears it; `pmu_init` here leaves it alone, since the modem or Wi-Fi may hold it by then.
- The modem's own sequencer (0x0280) and reset registers (0x1320 to 0x1338) are not touched here.

The modem can hold the memory awake. If `deep` saves nothing, look at 0x00d4 first.

## Screen: what is there and what is open
There: panel sleep in and out with Samsung's commands, brightness 0 to 255, frames only when something changes. Open:
- Nothing of it has been seen on a panel. It relies on the command path that the boot loader left running; when that does
  not work, the log says "command FIFO is stuck" and the screen stays lit as before.
- Brightness shortens the time the pixels are lit. Samsung also lowers the gamma, by a table it computes from data read
  out of the panel. Without that, dark levels may flicker or shift in colour. To be judged by eye; needs reading over DSI.
- No outdoor boost (HBM), no always-on display.
- "Off" is the panel asleep and no frames. Panel supplies, DECON, DSIM and their power domain stay on; switching those
  off needs both drivers to start from nothing. `kite-power-check drain` says what that would be worth.

## Warmer colours in the evening
DECON has no gamma table. The panel's own chip can tint what it shows: Samsung's colour engine (mDNIe), with a night mode of eleven levels made for this
panel (`s6e3fa7_jackpot_mdnie.h`, `night_mode_data`). `chips/s6e3fa7` sends those tables and no others, byte for byte (`tests/drivers`; the same bytes are in the
stock kernel of March 2026).

- **How it is asked for:** the CRTC has a `GAMMA_LUT` of 256 entries ("samsung,panel-white-point" in the device tree). What the table makes of white goes to the panel, which takes the
  nearest level, by colour; wlsunset's 2500 to 6500 K land one after the other on Samsung's. A table with a bend in it is shown as a straight one. Nothing in KiteOS knows that this display is special.
- **What is sent:** three commands between the keys of level 2, under the lock that brightness uses, when the level changes and after each waking of the panel, after "display on", as
  Samsung does. The panel goes over to a new level in soft steps by itself. Off again: Samsung's "bypass", once.
- **Never switched on, not one byte more goes to the panel than before** (tested against a record of the former driver). A command that fails is not repeated with every picture.
- **Cost:** none while the colour stays; wlsunset sleeps between evening and morning. Screenshots and recordings do not show the tint.
- Only the phone can tell: how it looks, and whether a frame of cold white is to be seen when the screen comes on at night (the chip's supplies stay on in its sleep, so it should have kept the level).

## Not solved
- Full SLEEP: needs DECON, DSIM and the panel to be set up from nothing.
- Camera runtime PM; temperature sensor interrupts; whether USB may use `power/control=auto`.

## What `pmu_init` leaves out while it is off
Samsung runs the whole table at each start (`pmucal_lpm_init[]`, lines 3 to 97 of `pmucal_system_exynos7885.h`). Looked through on
25 December 2026 for what matters without deep sleep. The names are Samsung's; what a register does is read from its name and
use, not from a manual.

| Lines | What | Without it |
|---|---|---|
| 52, 53 | `PS_HOLD_CONTROL`: hardware shutdown, hold the power | **safety**: bit 31 is set by the sensor's driver now (0508). Bit 8 is set already, or the phone would not stay on |
| 59, 60 | `RESET_LPI_TIMEOUT`: how long a reset waits for blocks that do not answer | **a restart out of a hang** may hang itself: set by the PMU driver now (0507) |
| 97 | `WDTRESET_LPI`: the same for a reset by the watchdog | nothing: this kernel has no watchdog driver |
| 58 | `UP_SCHEDULER`: the cores' power comes up one after another | the port runs without; the first suspect if the phone crashes when many cores wake at once |
| 3 to 35 | how cores, clusters and L2 go down and come back | as 58; C2 works without it in the port, clusters stay on |
| 36 to 51 | feedback of the power domains and their memories | nothing while the domains stay on (`allow_off` is off) |
| 54 to 57, 72, 73 | how long regulators and the crystal need after deep sleep | a crash on waking from `shallow` or `deep`; `states` runs the table first |
| 61, 62 | modem: time limit for its memory dump | no dump of a crashed modem, which we do not take |
| 63 | `APM_MASK_PMU_IF`: what the power firmware is told | not known; nothing seen in the port |
| 64 to 71, 74 to 96 | clocks of idle buses stop by themselves | a little more current. This is the part that can hang the phone at once |
