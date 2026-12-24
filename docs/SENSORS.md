# Sensors

**Nothing here has run on a phone.** The driver compiles and its tests pass against a hub in software that behaves as
the real one's program does, as far as that could be read. What only the phone can tell is listed below.

## What is in the Galaxy A8 (2018)

All sensors hang on a small processor of their own, an STM32F410 ("sensor hub"), on SPI:

| Sensor | Chip | What Linux sees |
|---|---|---|
| Accelerometer | LSM6DSL | IIO `ssp-accel`, 8 g range |
| Gyroscope | LSM6DSL | IIO `ssp-gyro`, 1000 °/s |
| Magnetometer | AK09918C | IIO `ssp-magn`, calibrated by AKM's library in the hub |
| Light | TMD3725 | IIO `ssp-light`, lux |
| Proximity | TMD3725 | input device `ssp-proximity`, switch `SW_FRONT_PROXIMITY` |
| Pressure, temperature | LPS22HB | IIO `ssp-pressure` |

From Samsung's configuration, device tree and the hub's firmware; the driver registers only what the hub reports at its
start (the list is in `dmesg`). The grip sensor and the cover switch are not on the hub.

## How it works

`chips/samsung-ssp-v2`, module `samsung-ssp-v2`, our own code, GPL-2.0. Mainline's `ssp_sensors` speaks the protocol of
older hubs; it and its eight patches are gone from the configuration.

- `ssp2-parse.c` takes messages apart and does nothing else. No length from the hub is believed.
- `ssp2-core.c` talks to the hub: handshake, sensors on and off, reset, sleep.
- `ssp2-iio.c` is what programs see, `ssp2-spi.c` the wiring, `ssp2-flash.c` the way to the hub's flash (below).

**A sensor runs only while somebody wants it.** Reading a value from sysfs switches the sensor on (first value at 20 ms,
then the hub's slowest, 320 ms) and it goes off 3 seconds after the last read. With an IIO buffer it runs while the
buffer is on, at the rate asked for, rounded up to one of 3.125, 6.25, 12.5, 25, 50, 100 and 200 Hz. The driver has no
timer of its own and polls nothing: the hub's interrupt brings each value.

**Proximity** runs while its input device is open. The hub decides about near and far and speaks up only when that
changes, so a call costs next to nothing and the change arrives at once. iio-sensor-proxy 3.7 (Debian 13) finds the
switch by itself and waits for its events; as an IIO channel it would look every 0.7 seconds, too slow for the ear.
Whenever proximity is switched on, the switch says "far" until the hub says otherwise, and also when the hub fails: the
screen must never stay dark because of it.

**Sleep.** All sensors are switched off, the hub is told that the phone sleeps, and its own program then rests. If it does
not answer it is held in reset until the phone wakes. Its interrupt can wake the phone in both cases that matter: a
message that nobody fetches makes the hub restart every two seconds, which would cost more than one wake-up. Proximity
can stay on in a sleep, for a phone in a pocket during a call; off by default (`power/wakeup`, below). The firmware can
also wake on motion; not built, nothing in KiteOS would use it.

**Trouble.** A command that fails, a hub that restarts by itself and three unreadable messages in a row lead to a reset, after
which the hub is told everything again. Six resets in ten minutes are the end: it is held in reset, and gets another
chance after ten minutes when somebody asks for a sensor. One silent sensor causes one reset and no more, and does not
delay the others.
Not noticed: a hub that stops dead without a word while only proximity is on. The switch then keeps its last word until the
call ends or another sensor is read. The power key must therefore always light the screen, also during a call.

**No batching.** Samsung's protocol has a field for it, but this firmware overwrites it with the rate (read in all three
revisions). At 200 Hz the phone is interrupted 200 times a second.

### Axes and scales
The hub turns its values into Android's frame (x right, y up, z out of the screen) with the positions from Samsung's
device tree. `ssp-accel` has a mount matrix from there to the frame of iio-sensor-proxy. **Gyroscope and magnetometer
have none:** they are in Android's frame. Scales are from the firmware's arithmetic: 4096 per g, 0.035 °/s, 0.06 µT, 4096
per hPa. Samsung's factory test of the gyroscope counts with 0.07; the range the firmware sets says 0.035.

### The hub's flash
The hub starts from its own flash. The driver never writes that by itself, and the image does not fetch Samsung's file.
All of these must be true, in this order, before anything is erased:

1. the module was loaded with `samsung_ssp_v2.flash_firmware=1`;
2. the hub did not start in three attempts;
3. the owner has put the file where the kernel finds it (default name `ssp_stmf410_a2018_P.fw`);
4. its size, start vector and version are those of one of the three revisions for this phone (18061200, 18120500, 19010800);
5. a charger is connected.

It has never been run. Do not try it on a hub that works: the driver would refuse, and there is nothing to gain.

### On KiteOS's side
- Rotation: `tablet.py` through iio-sensor-proxy (looks every 0.7 s). `81-kite-jackpotlte-sensors.rules` makes it read
  from sysfs, 3 samples a second instead of 10 or more. Turning the picture can take up to about a second.
- Automatic brightness: `autobright.py` reads `in_illuminance_input`.
- The same rules file hides the proximity switch from logind and the compositor: opening it is what switches it on.

## Sources
- Samsung's 4.4 kernel for this phone (GPL-2.0): `drivers/sensorhub/stm_v2` (`ssp_comm.c`, `ssp_dev.c`, `ssp_data.c`,
  `ssp_cmd_define.h`, `ssp_sensorlist.h`, `ssp_firmware.c`) and `exynos7885-jackpotlte_eur_open_03.dts` to `_07.dts`.
- The hub's three firmware revisions in the same kernel, read in their machine code: queue, repeats, rates, scales, what it
  does in a sleep. They are not in this repository.
- iio-sensor-proxy 3.7: `orientation.c`, `drv-iio-poll-accel.c`, `drv-input-proximity.c`.

## Proven, and not
**By tests** (workflow "Sensor hub", run 51653792933: user-mode Linux with KASAN and lockdep, 17 tests): the parser with good, bad and random
frames; on and off, rates, two readers at once; proximity; sleep with a hub that answers, is silent or is being reset;
crash, a crash without a restart, crash loop, nonsense, a hub that never answers, one dead sensor; all of it at once.

**By compiling only** (Kernel run 51653792885): SPI and GPIO wiring, the interrupt, the flash path.

**Only the phone can tell:**
- whether the hub answers at all, and which sensors it lists;
- that the axes and signs are right (tests 2 and 3);
- how near "near" is behind this glass: Samsung calibrates each phone and keeps the result on EFS, which we do not read. The same
  goes for the accelerometer's offsets (some hundredths of a g);
- whether the light value fits a lux meter;
- what it costs on battery. Expected: nothing measurable with all sensors off; with rotation and automatic brightness about
  six interrupts a second while the screen is on.

## Test plan
**Before Android goes:** dial `*#0*#` and open "Sensor": it shows every sensor alive, and the names of the chips. If one is
dead there, it is not our driver.

Then under KiteOS, as root, in this order:

```bash
cd /sys/bus/iio/devices
dev() { dirname "$(grep -lx "$1" */name)"; }
ACC=$(dev ssp-accel) GYR=$(dev ssp-gyro) MAG=$(dev ssp-magn) LUX=$(dev ssp-light) BAR=$(dev ssp-pressure)

# 1. The hub answers. Expect one line with a version and six sensors, no "resetting"
dmesg | grep -E 'samsung-ssp-v2|ssp2'
grep . */name

# 2. Accelerometer. Upright: y about 4096. Left side up: x about -4096. Face up: z about 4096
grep . $ACC/in_accel_?_raw

# 3. Rotation as KiteOS sees it: normal, left-up, right-up, bottom-up
monitor-sensor --accel

# 4. Proximity: hand over the top edge, and away. Expect an event at once, in both directions
evtest "/dev/input/$(basename "$(dirname "$(dirname "$(grep -l ssp-proximity /sys/class/input/event*/device/name)")")")"
#    Then five minutes against the ear in a call: no flicker, and no dark screen afterwards
monitor-sensor --proximity

# 5. Light: top edge covered (about 0), a lamp, the window
cat $LUX/in_illuminance_input

# 6. Gyroscope: about 0 while it lies still. Magnetometer: x, y, z times 0.06 make 25 to 65 uT together, away
#    from metal. Pressure: raw / 4096 is about 1013 hPa, 12 less for each 100 m of height
grep . $GYR/in_anglvel_?_raw $MAG/in_magn_?_raw $BAR/in_pressure_raw $BAR/in_temp_raw

# 7. Off when nobody reads: the second count is the same as the first
systemctl stop iio-sensor-proxy; sleep 5
I=$(basename /sys/bus/spi/drivers/samsung-ssp-v2/spi*)
grep "$I" /proc/interrupts; sleep 10; grep "$I" /proc/interrupts
systemctl start iio-sensor-proxy

# 8. Sleep: ten times, 20 seconds each, no earlier wake-up, and tests 2 to 5 work afterwards
for i in $(seq 10); do rtcwake -m freeze -s 20; done; dmesg | grep -E 'samsung-ssp-v2|PM: '

# 9. Only if wanted: proximity may wake the phone
echo enabled > /sys/bus/spi/drivers/samsung-ssp-v2/$I/power/wakeup

# 10. With the debug kernel: each near and far, and what the hub says about itself
echo 'module samsung_ssp_v2 +p' > /sys/kernel/debug/dynamic_debug/control
```

If test 1 says "the hub does not start" or "does not tell its version": send `dmesg`, and do not use `flash_firmware`.
