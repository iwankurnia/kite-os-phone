# The modem

Calls, texts and mobile data on the Galaxy A8 (2018), through ModemManager. **Nothing here has met the phone yet.** It
compiles, and it is tested against modems made of software; what that proves and what it does not is said below.

```
ModemManager --AT--> ttySIPC0 --> kite-modemd --Samsung IPC--> umts_ipc0 --+
     |                                 |  \--NV data (a copy)--> umts_rfs0 --+-- shared memory --- modem ("CP")
NetworkManager --IP--> rmnet0 ---------|-------------------------------------+   + mailbox
sound service <-- /run/kite-modem/events
```

| Part | Where | Known by |
|---|---|---|
| Channels, start, `rmnet`, AT port | `chips/samsung-sipc` | any phone with a Shannon modem in shared memory |
| Power, mailbox, secure world, SIM trays | `socs/exynos7885/drivers/cp` | the Exynos 7885 |
| Mailbox registers, also for GNSS | overlay `linux/soc/samsung/exynos-mcu-ipc.h` | Exynos |
| Addresses | `devices/samsung-jackpotlte/dts/…-modem.dtsi` | this phone |
| Daemon, unit, udev rules, import | `modem/` (package `kite-modem`) | Shannon modems |

The modem is the Shannon 327AP inside the processor. Its **link is SBD** (rings of buffers with descriptors), like that
of the Galaxy S10: `mif,link_attrs = <0x7C9>` in Samsung's device tree has the bit, and `link_device_shmem.c` acts on
the bit, not on the option `LINK_DEVICE_WITH_SBD_ARCH`, which is off and used nowhere. The older ring of bytes serves
the boot loader only.

## How it starts

1. `HOLD`: a modem that runs is reset, the secure world gives its memory back.
2. The daemon writes BOOT and MAIN from the RADIO partition, VSS (voice software) if there is such a part, and the NV
   data from its own copy. It has the driver check and start them: signature check in the secure world, power on.
3. Handshake with the boot loader (`0x900d`/`0xa00d`, `0x9f00`/`0xaf00`), ring descriptors, `PIF_INIT_DONE`.
4. When `umts_ipc0` and `umts_rfs0` are open: clock table, `INIT_END`. The modem reports itself and wants its files.
5. Only now `ttySIPC0` and `rmnet0` appear, and ModemManager finds a modem. They go when the daemon or the modem does.

To ModemManager it is an Ericsson modem (plugin `mbm`): the one plugin that takes a static address for a network device
from AT commands, so there is no PPP and no plugin of ours to rebuild with each version.

**After a crash** the daemon starts it again: after 2, 4, 8, 16 s; the third failure in a row goes back to the NV copy the
modem last registered with, the fourth to the imported one, the fifth ends it (`systemctl status kite-modem`).

**Cost.** The daemon is one static Rust program with one thread in `poll()` and no timer of its own.
Measured in user-mode Linux on a PC's processor (`modem/test/inside.sh` prints it at every run): 2.6 MB; no wake-up in
20 s when nobody asks, 7 when ModemManager's check of the signal falls into them. ModemManager took 14.5 MB, and makes that
check every 30 s while the phone is awake: the first thing to look at if the idle phone uses too much. The kernel part has no timer except while a data ring is full, and holds the shared
regulator 4 ms per message sent. 136 MB of memory belong to the modem and cannot be used otherwise.

**Why Rust:** it parses what a radio brings in. No packages from elsewhere; all `unsafe` code is in `sys.rs`.

## What comes from where

| Fact | Source |
|---|---|
| Registers, power sequences, mailbox words, descriptors, frame headers | Samsung's 4.4 kernel (GPL-2.0): `modem_v1`, `mcu_ipc`, `usim_det`, `pmu-cp.c`, `cal-if/exynos7885`. The code is written new |
| Order of loading, `0x900d`… | `libsamsung-ipc`, `herolte.c` (Galaxy S7, GPL-2.0-or-later); the same from Samsung's `cbd` in the S10 project |
| RAM logging must be off, or the modem crashes 300 ms after `INIT_END` | S10 project (`docs/results/02`, GPL-2.0) |
| Service domain and attach profile are both needed for data; message lengths; a text's receipt must echo its type | `samsungipcd` and `libsamsung-ipc` branch `shannon-lte-data` (Galaxy J4, Exynos 7570, on Telkomsel) |
| Call, text and USSD layouts, file service answers, the Ericsson idea | S10 project, `cp-modemd.py` |
| Several calls: `SS_MANAGE_CALL` (`0x0c07`, 85 bytes: type, call, number), types 1 refuse or end what is held, 2 end and take, 3 end one, 4 hold and take; emergency call: type 7 in `CALL_OUTGOING`; `SEC_LOCK_INFORMATION` with nine bytes: how many tries are left | what Samsung's own `libsec-ril` sends to the Shannon of a Galaxy Tab S2, read by elkir0/omarchy-tab-s2 (`ipc41_catalogue.md`, GPL-2.0). Dodaskot/a22x-mainline (Galaxy A22, GPL-2.0) holds calls with the same message on the device; type 3 also in starbite-project/starbite (Galaxy S9) |
| The PUK: `SEC_PIN_STATUS`, type 3, **the new PIN first, the PUK second** | Replicant's `samsung-ril` (`sim.c`), oFono's `samsungipcmodem` (`sim.c`), the first `samsung-ril` (`sec.c`). a22x-mainline has them the other way round, without a word that it was tried |
| Files of the SIM card: `SEC_RSIM_ACCESS` (`0x0505`), without the folder a file lies in | libsamsung-ipc, `sec.h`; oFono's `samsungipcmodem` and Replicant's `samsung-ril` (both `sim.c`) read cards with it |
| `CALL_ECC_LIST` (`0x0216`): emergency numbers of card and network | starbite, `sbm_link.c` |
| `CP_CTRL` answers `0xb` until a firmware was accepted; starting through uniLoader is no obstacle | `debian_j4lte`, `bringup_analysis/MODEM.md` (J4 on mainline 7.2: starts, texts and data work) |

The J4 has the same control driver (`ss310ap`) one chip generation earlier. That is the best reason to expect this to work.

## Proven and not

| | |
|---|---|
| **Compiles** | driver, device tree, daemon (arm64): GitHub Actions |
| **Tested in software** | `chips/samsung-sipc/sipc-test.c` (KUnit, KASAN, lock checking): start and every way it can fail, both directions, long and split messages, impossible lengths and pointers, full rings, crash and restart, packets. `modem/kite-modemd` tests: both message layouts, NV copy and power cuts, noise. `modem/test`: driver, daemon and the real ModemManager together in user-mode Linux: found by its Ericsson plugin, registered, 2,000 pings over `rmnet0` without a loss, a text each way, a call taken and ended, a second call held, changed, taken back and ended alone, a crash of the modem and one of the daemon, the NV copy intact |
| **What that is worth** | the simulated modem says what other people's notes say a Shannon says. It proves that our parts fit together and survive bad input, **not** that this modem speaks like that |
| **Never tried** | everything the chip does: `exynos7885-cp.c` as a whole, the secure world's answers, the interrupts, sleep, and whether this modem's firmware agrees with the J4's or the S10's messages |

Known from the firmware of March 2026 (A530FXXUMCZC1): the image has a VSS part (2.2 MB, at offset 0x7900000) and 1 MiB of NV.
Only the phone can tell: which message layout fits (the daemon
tries the other one once by itself); whether unknown file commands matter; whether calls need more than `CALL_OUTGOING`;
whether holding, the PUK's field order and a call for help without a SIM card work as read; whether the SIM lock (`AT+CLCK`, `+CPWD`) and the choice of a network (`+COPS`) are answered as our own modem in software answers them; how often the modem wakes a sleeping phone; whether the second SIM slot answers on `umts_ipc1` only (it is not used).

## The IMEI and the NV data

The one thing that cannot be bought again is in **EFS**: `nv_data.bin` holds calibration, IMEI and settings, and the
modem writes to it all the time.

- The daemon does not know EFS. `kite-modem-import` copies the file once, from a partition it has locked
  (`blockdev --setro`) and mounted with `noload`: a plain `mount -o ro` replays ext4's journal, which **writes**.
- The udev rule of the package locks EFS, CPEFS and RADIO at every start of the phone.
- In `/var/lib/kite-modem`: `nv.orig` (never written again), `nv.bin` (in use), `nv.good`, `nv.bad`. Writes go through a
  journal, so a power cut leaves the old or the new data, never half of each.
- The modem asks to write only inside the NV data; everything else it asks of files is answered "no such file".
- The secure world runs only firmware signed by Samsung. Nothing here changes RADIO.
- No IMEI, SIM number, phone number, PIN or text goes to the log.

What remains: the modem works on the copy, so **a phone going back to Android** has the NV data of the day of the import,
which is what it was made with. That is fine. Never copy `nv.bin` back into EFS.

If the phone ever shows no IMEI (`mmcli -m any` without *equipment id*): stop, change nothing, and compare
`sha256sum /var/lib/kite-modem/nv.orig` with the file in the backup.

## On the phone, in this order

Stop at the first thing that differs and keep the output, **without** the lines that hold an IMEI or a number.
A second connection (`ssh` over USB) with `dmesg -w` is worth having all the time.

**0. Before anything:** the backup of `docs/PREPARE-PHONE.md`, step 6, in two places. EFS and RADIO must be in it.
Take the SIM card's PIN off in another phone first; a SIM with little on it is best.

**1. The driver is there** (touches no hardware)
```bash
sudo modprobe exynos7885-cp; dmesg | grep -i 'cp:\|modem'
# exynos7885-cp 12080000.modem: memory 0x00000000f5400000 + 0x8800000, board revision N
ls /dev/umts_*          # umts_at umts_boot0 umts_ipc0 umts_ipc1 umts_rfs0 umts_router
```
**2. First look at the hardware** (reads only)
```bash
sudo cat /sys/kernel/debug/sipc/status
```
Expected: `state offline`, `mailbox:` with numbers, `reset sequencer 0x0` or `0x5`, **no** `CP_CTRL` lines (the secure world
does not answer before a firmware was accepted). *If the phone hangs here*, the mailbox's clock is off: hold Volume down +
Power, and `echo 'blacklist exynos7885-cp' | sudo tee /etc/modprobe.d/no-modem.conf`.

**3. The import** (EFS is locked first and only read; better still from the backup file)
```bash
sudo kite-modem-import                     # or: kite-modem-import a8-backup-1/EFS.img
# imported 2097152 bytes …   (1048576 would be fine, too)
# SIM trays according to EFS: 2
sudo /usr/libexec/kite-modemd --check
```
`--check` lists BOOT, MAIN, NV and maybe VSS. NV must not be larger than what was imported. If the phone has one tray, set
`sim_slots = 1` in `/etc/kite/modem.conf`: the modem is told how many there are.

**4. The first start, by hand, flight-mode equivalent** (the radio stays off until ModemManager enables it)
```bash
sudo systemctl stop ModemManager
sudo /usr/libexec/kite-modemd --debug 2>&1 | tee ~/modem-1.log
# modem started in 2000 to 5000 ms
```
Then `ipc < 0101`, `ipc < 0407` and lines from `rfs:`. **Keep every `rfs: unknown command`.** Leave it for two minutes, then
Ctrl+C: `asked to stop`, and it ends within 8 s without `did not switch off in time`.

| It says | It means |
|---|---|
| `secure world refuses the firmware: 0x5` or other small numbers | sizes or places are wrong; the list is `smc_err_string` in Samsung's `link_device_shmem.c` |
| `start failed at power on` | the PMU sequence; `dmesg` names the register |
| `start failed at the boot loader: -110` | it does not see our words: shared memory at the wrong place |
| `start failed at the main program` | loaded but not happy: NV, `sim_slots`, board revision |
| `this firmware wants its shared part at …` | the image brings its own map: put those numbers into the device tree |
| `it reported a crash` 0.3 s after the start | something it was told is wrong: clock table, dual SIM bits |

**5. Stop and start it five times** (step 4 again). Each must work: a restart goes through the reset and the secure world.

**6. The SIM and the network.** Put the SIM in **tray 1**, start both services.
```bash
sudo systemctl start ModemManager; sudo systemctl start kite-modem; sleep 15
mmcli -m any | grep -v 'equipment id\|imsi\|own'
sudo mmcli -m any --enable; sleep 20; mmcli -m any | grep -i 'state\|operator\|signal\|tech'
```
Expected: `registered`, the operator, `lte`. If the SIM is not seen: tray 2 (on the J4 only the second one works).

**7. Data**, with Wi-Fi off:
```bash
nmcli connection add type gsm ifname '*' con-name Mobile gsm.apn internet ipv6.method disabled
nmcli connection up Mobile; ping -c 5 -I rmnet0 1.1.1.1; curl --interface rmnet0 -sI https://debian.org | head -1
```
(Telkomsel, Indosat and XL take `internet`; IPv4 only for now.)

**8. Texts:** one in, one out, then five in a row: that is what crashed the J4's modem before its receipts were right.
```bash
S=$(mmcli -m any --messaging-create-sms="text='test',number='+62…'" | grep -o '/org[^ ]*'); mmcli -s "$S" --send
mmcli -m any --messaging-list-sms
```
**9. Calls** (no sound expected yet; does the other phone ring, does this one?): `mmcli -m any --voice-create-call=number=…`,
`mmcli -o 0 --start`, `--hangup`; then the other way, `--accept`. `udevadm monitor` and
`socat - UNIX:/run/kite-modem/events` show what the sound service will get. **Do not test emergency numbers.**

Then a second call: during one that goes on, call from a third phone: `mmcli -m any --voice-list-calls` shows it as `waiting`; `mmcli -m any
--voice-hold-and-accept`, twice more to change; end each from its own phone. The journal has `call N: does not end` if the modem did not do as told.
Compare `ipc > 0c07` with the answer in `--debug`: a refusal shows as `0c07 refused, code …`.

**10. Sleep.** With 6 to 9 working: `sudo rtcwake -m mem -s 600`, call the phone after a minute. It must wake and ring.
Then a night: `cat /sys/kernel/debug/wakeup_sources | grep -i modem` and the count of wake-ups.

**11.** `sudo systemctl enable kite-modem`.

## Calls: which ways there are

- **VoLTE**: no. The modem carries it as packets, but the program that speaks IMS (registration, SIP) is Samsung's, on
  the Android side. The free ones (`imsd`, 81voltd, Osmocom's client, OpenIMSd) are for Qualcomm modems or a laptop;
  none works with a Shannon. A second packet channel (`rmnet1`) is kept for the day one does.
- **Falling back to 2G** ("CSFB"): the way calls go here. The phone sits on LTE, a call moves it to 2G, data pauses, and
  it returns afterwards. It needs an attach for calls *and* packets, which the daemon asks for.
- **Indonesia, December 2026:** 3G is gone (Telkomsel finished in June 2023), so 2G is the only network left to fall back
  to. All three operators, Telkomsel, Indosat and XLSmart, still run it; there is no date for its end, but it is being
  discussed: a GSMA and ATSI round table on 8 December 2026, 8 to 10 % of users still on 2G. **When it goes, this phone
  makes no calls without VoLTE.** Smartfren's own network was LTE only, so expect no calls with its SIMs.
  Sources: [selular.id, October 2026](https://selular.id/2026/10/setelah-3g-haruskah-operator-selular-juga-matikan-2g/),
  [bisnis.com, September 2026](https://teknologi.bisnis.com/read/20260928/101/2007655/atsi-suntik-mati-jaringan-2g-perlu-dukungan-insentif),
  [GSMA agenda](https://www.gsma.com/about-us/regions/asia-pacific/wp-content/uploads/2026/12/GSMA-2G-Sunset-RT-Agenda-v2.pdf)
  (read as search results, not in full). That CSFB is used, and how well, is general knowledge, not measured here.
- Calls through apps (WhatsApp in the browser and the like) use data and do not need any of this.
- Being called while on LTE costs a few seconds, and a place without 2G has no calls at all, emergency calls included.
  **Until step 9 has worked, this is not a phone to rely on in an emergency.**

## For the sound track

Call sound does not pass through Linux: the modem's voice software (VSS) runs on the sound DSP. What each side does:

| When | Kernel | User space |
|---|---|---|
| before each start of the modem, and when it falls over | `abox_modem_reset()` | |
| the modem is up | `abox_modem_online()` | `modem online` |
| a call exists (dialling or ringing) | | `call start <n> out` or `in` |
| somebody has answered | | `call active <n>` |
| the call is over, for whatever reason | | `call end <n>`, before it `call busy <n>` if the other side was busy |
| somebody connects | | `modem online` or `modem offline`, at once |
| no network took the call for help | | `emergency no` |
| the modem is gone | | `call end` for each, then `modem offline` |

The lines come from `/run/kite-modem/events` (a stream socket, group `audio`); a program connects and reads, there is
nothing to poll. On the first `call start … out`, or `call active` for an incoming call: profile "Voice Call", start the
two streams, **then** send back on the same socket `route handset|headset|headphone|speaker|bluetooth`, `volume 0-255`,
`mute 0|1`. The daemon turns them into the modem's own messages (IPC SND `0x0903`, `0x0901`, `0x0902`; the numbers are
libsamsung-ipc's for older Samsung phones). Two more words are for a phone without a SIM card that works, for which ModemManager
has no calls and leaves the radio off (the sign-in screen's pad says them as well, its account is in `audio` for that): `emergency 112` (2 to 6 digits) switches the radio on, dials as soon as some network is seen, tries again
for 45 s and gives the radio back afterwards; `hangup` ends that. And `sim contacts` reads the contacts on the SIM card, one after the other: `sim contact HEX` for each (a record of EF_ADN as the card has it), then `sim end`, or `sim no`. Keep the phone from sleeping from `call start` to `call end`. On `call end`
undo it all in the opposite order.

The driver finds `abox_modem.h` by itself (`__has_include`). `abox_modem_online()` never comes after the
`abox_modem_reset()` of a later crash: both run in one queue. The voice area is the node
`modem_voice` in the device tree; both tracks define the same one. Other kernel drivers can use
`sipc_register_notifier()` (`SIPC_EVENT_ONLINE`, `SIPC_EVENT_STOPPED`), and udev gets `SIPC_STATE=` with a change event.

## For the power track

- The modem's interrupts (SPI 55, 19, 217) and the SIM trays are armed as wake-up sources in the driver's `suspend`. For
  a sleep deeper than s2idle their bits must be open in the PMU's wake-up mask.
- Before sleep the modem is told that the AP sleeps (mailbox word 2, bit 5) and what time it is; Android does the same.
- After a message the driver holds the phone awake for 0.5 s (0.1 s for a packet): time for the daemon and
  ModemManager to act on it. During a start of the modem, and while the modem asks for it, sleep is held off as well.
- ModemManager would forget the modem at each sleep and look for it anew after it (its "full suspend/resume", Debian's default): `ModemManager.service.d/60-kite-modem.conf`
  starts it with `--test-no-suspend-resume`. The port and the daemon lose nothing while the phone sleeps. Seen with the real ModemManager in "Modem link": without it the
  modem, and mobile data with it, is gone within a second of logind's word; with it both stay. Not yet seen with a call on the phone.
- NetworkManager would take mobile data down at each sleep and connect anew after it: `system.d/60-kite-modem-sleep.conf` keeps logind's word from it (`BACKGROUND.md`, "Sleep"); `system-sleep/kite-wifi` does for Wi-Fi alone what it did. Tested with the real NetworkManager over
  the driver and a modem in software: without the file the connection goes, with it 10.20.30.40 answers before, during and after the word. **Only the phone can tell** what a network's packets for nobody cost: look at
  `wakeup_sources` after a night; if it is much, `nmcli connection down Mobile` at bedtime shows the difference.
- The vote for the shared regulator (PMU `0x3648`, bit 2) has one owner now: `exynos7885-shared-reg.c`. Wi-Fi uses it, too.
- The modem asks for a memory clock (mailbox word 6: a level of the clock table, counted from 1, 0 for none). The driver
  passes it on to the memory bus (`exynos7885-bus.c`) as a floor; a level it does not know becomes the highest. Look at
  `sipc/status` and at `/sys/class/devfreq/*/cur_freq` during a fast download.

## Limits known today

IPv4 only; one SIM; no conference and no handing over of calls; no choice of operator or band; no cell broadcast (disaster warnings do **not**
arrive); one APN at a time, so no MMS beside data; a password for the APN only in the J4's layout, which is the one tried first.

Looked at again on 27 December 2026, whether the sources above are enough to build it without a guess:
| | What is known | So |
|---|---|---|
| Contacts from the SIM card | the message, used by two other programs; the file from 3GPP. It only reads | **built** (`card.rs`); whether this modem finds the file without its folder only the phone can tell, and it says so if not |
| Warnings (cell broadcast) | two numbers, `0x040D` and `0x040E`, and nobody's layout | not built: it would be a guess, and a warning that is promised and does not come is worse than none |
| Delivery reports | what one would look like, from notes; nobody has seen one from a Shannon. A Galaxy J4's modem fell over after a receipt of the wrong type for a text | not built: a modem that falls over loses calls; some operators ask money for them |
| Choice of the operator | lists and requests of phones from before LTE (`net.h`); the numbers for LTE in them are not known | not built: the modem keeps the choice in its NV data, and a wrong one is a phone without calls. It chooses by itself |
| IPv6 | samsungipcd asks for both (protocol 6) and falls back when the modem refuses, as some do; ModemManager's Ericsson way has one address of one kind | not built: every connection would begin with a request that may be refused, and Indonesia's networks all give IPv4 |
| A password with the S10's layout | nothing | stays: only if the modem refuses the J4's layout **and** the operator wants a password |
The firmware is Samsung's, at the latest from January 2023 (A530FXXUMCWA1), and gets no more fixes. A modem has access to its own memory
and what we share with it; the driver checks what comes out of it, but it is not a wall.
