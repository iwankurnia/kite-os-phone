# Review of the imported drivers

24 December 2026, by reading, against Samsung's 4.4 kernel for this phone (`k44`). **All of it compiles (run 51628918328
on `wip/audio`), nothing has been tried on the phone.** Each fix is its own commit with the reasoning.

## Charging and speaker: read this first

The port's charger could have harmed the battery. Compared with `battery_data_jackpotlte_common.dtsi`:

| | Samsung | Port | Now |
|---|---|---|---|
| Current into the battery | 2100 mA, at most 2150 | **2300** (the 6000 mAh tablet's) | 2100 / 2150 |
| Charge voltage | 4.35 V new, 4.24 V after 1000 cycles, written | **never written** | 4.24 V (device tree), 4.35 V at most (driver) |
| End of charge | 150 mA, then off; again 70 mV lower | **never written**, chip restarts by itself | as Samsung |
| Temperature | thermistor, ADC channel 1 | **not read at all** | as Samsung, below |
| Time limit | 4 h, 10 h on USB current | **none** | as Samsung |
| Watchdog | 80 s | only fed if S-Boot had set it | 80 s, always |

| Battery | Charging |
|---|---|
| 0 C and below, 50 C and above | none (again from 5 C / up to 45 C) |
| up to 5 C, from 41 C | to 4.15 V with 700 / 1050 mA, started below 4.0 V (until 10 C / 39 C) |
| up to 15 C | 700 mA (until 20 C) |
| no reading | none |

Samsung lowers the voltage with age (4.33 V after 200 cycles, 4.24 V after 1000). The cycle count is on the EFS
partition, so the oldest battery is assumed: 4.24 V, about a tenth less charge than a new battery would hold.
Not taken over: Samsung's limits by the charger's own temperature; the chip switches itself off when too hot.

**Speaker:** the boost converter was left to chance and the gain went to 21 dB, with no protection. See `AUDIO.md`.

## Fixed

| Driver | Fault | What it did |
|---|---|---|
| `sec-thermistor` | first of five samples missing from the sum, still divided by three | two thirds of the ADC value: 25 C read as about 44 C |
| `s2mu005-gauge` | charge below zero read as unsigned | an empty battery shows up to 399 %: no shutdown |
| `s2mu004-charger` | the table above; watchdog recovery could switch the OTG boost to charging | |
| `s2mu004-typec` | interrupt requested as an edge, though the line stays low until all status is read | "stops firing", hence I2C polling ten times a second for ever |
| `s2mu004-typec` | PD asked for all the charger offers | now at most 2 A and 15 W |
| `s2mu004-haptic` | strength up to 0x7f; Samsung's limit is 0x5c | motor driven too hard |
| `leds-s2mu004-rgb` | 255 for every colour; Samsung's full scale is 18, 7, 45 | green at 36 times its current |
| `exynos7885-decon` | the A8's copy was made before patch 0026 | 60 interrupts a second, also idle and with the screen off |
| `exynos7885-decon` | work queued before probe could still fail | use after free |
| `exynos7885-csis` | one settle count (19) for all cameras | below: rear camera |
| `sr846` | uninitialised error variable when stopping: the stop command was skipped by chance | second front camera could go on sending |
| `sr846` | one link rate for both modes; the binned one runs at half | wrong settle count in the receiver |
| `scsc_bluez` | nothing done when the firmware crashes | Bluetooth dead until a reboot |
| `scsc_bt` | call memory mapped at every start, never unmapped | leak (only with call sound on) |
| `abox` | 512 bytes copied from a short string; firmware size unchecked | read and write past the end |
| Codec node | values of the Galaxy A7 (2018) | see `AUDIO.md` |

## For the power track

- CPU at 2288 and 1794 MHz ("Eureka's overclock" in `-display.dtsi`). Samsung's tables end at **2184 and 1586 MHz**
  (`qos,table` in `exynos7885-jackpotlte_common.dtsi`; 1690 MHz, which `exynos7885.dtsi` of the port has, is not in it
  either). The GPU's 1100 MHz is stock.
- `samsung,mif-freq` pins the memory bus at 1794 MHz, screen off included.
- Screen "off" only shows black: DECON, DSIM and the panel keep running. No brightness control for this panel.
- `s6sy761` never lets the touch controller sleep, `a96t3x6` runs the grip sensor whether anyone listens or not.
- The charger keeps the phone awake while a cable is in: watchdog and temperature need it. Leave that in.
- The PMIC's interrupt line (`gpa2-0`) is shared. `cod3035x-jack.c` masks the PMIC's own source as long as the PMIC node
  has no interrupt. Whoever adds one (RTC alarm, power key) requests it `IRQF_SHARED | IRQF_ONESHOT`, level low.

## Rear camera (S5K2P6)

The sensor driver's three register tables were compared with Samsung's `setfile_B` by script: identical. What differed is
the receiver: how long its D-PHY waits for a lane to settle. Samsung: 32 at 1443 Mbit/s and 30 at 1352 (`2p6`), 32 at
1456 (`3p8sp`, front), 16 for the SR846. The port: 19 for all, right for about 860 Mbit/s. That fits "no reliable
frames" well, but is **not proven to be the reason**. The driver now computes it from the sensor's link rate.
The register tables of the two front cameras match Samsung's as well (`3p8sp` set B, `sr846` set A).
Next suspects if it stays unreliable: the PDAF stream on virtual channel 1, which the port turns off although Samsung
never streams without it, and set file A for older sensors (`fimc-is-cis-2p6.c` chooses by revision).

## Looked at, nothing found

`a96t3x6`, `s6sy761` (apart from power), `exynos7885_tmu` and its trip points, the SPEEDY bus, SD card voltages, ADC v3,
the flash LED. `ssp` flashes the sensor hub when its firmware is missing or another revision, as Samsung does; it only
does that if the file is there, and the hub's ROM loader can always be reached again.
**Not read:** the SCSC Wi-Fi driver and core (95,000 lines, Samsung's), most of ABOX, the USB PHY.

## Tests on the phone, in this order

Stay with the phone for the first hour of charging. **Unplug at once if the battery reads above 45 C or 4.30 V, or the
phone gets hot to the touch.**

```bash
P=/sys/class/power_supply
# 1. Without a cable: does the thermometer tell the truth? Room temperature after an hour of rest: 20 to 30 C.
grep . /sys/class/hwmon/hwmon*/name /sys/class/hwmon/hwmon*/temp1_input; cat $P/s2mu005-fuel-gauge/temp  # tenths
#    Off by more than 5 C: do not charge under this kernel; send the raw value:
cat /sys/bus/iio/devices/iio:device*/in_voltage1_raw
#    Warm the back with a hand for a minute: it must rise.

# 2. PC cable, then a charger. Within two seconds:
dmesg | grep s2mu004-charger            # "VBUS on", "input 500 mA, battery 500 mA up to 4240 mV"; charger: 1800, 2100
watch -n 5 "grep . $P/s2mu00*/{status,health,temp,voltage_now,current_now,constant_charge_*} 2>/dev/null"
#    current_now is positive and never above 2150000; voltage_now never above 4260000.

# 3. Unplug: "VBUS off" within two seconds. Plug in ten times quickly: still right afterwards?
# 4. A USB stick on an adapter: works, and s2mu004-charger/online stays 0. Unplug it: a charger still charges.
# 5. To full: status "Full", current about 0. Leave it two hours: starts again below 4.17 V.
# 6. Idle: neither line may run away
grep -E 's2mu004|cod3035|decon' /proc/interrupts; sleep 60; grep -E 's2mu004|cod3035|decon' /proc/interrupts
# 7. Vibration (fftest), LED (echo 255 255 255 > /sys/class/leds/s2mu004:rgb/multi_intensity: white, not glaring)
# 8. Cameras: front first, it worked before
v4l2-ctl --list-devices; dmesg | grep -i csis   # then 100 frames each; count errors
```
