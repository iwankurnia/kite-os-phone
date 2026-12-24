# Lessons for the desktop from the audio and driver track

Checked against kite-os on 24 December 2026. Best first.

## 1. Show what wakes the computer, not only what uses the processor

- **What:** `kite-resource-report` gets a section "Wake-ups": interrupts per second for each device, and which of them go
  on while nothing happens. A laptop's owner notices longer battery life once such a fault is found; today it only shows
  as "the battery is empty sooner".
- **Evidence:** two of the worst power faults here cost next to no processor time and showed only as interrupts or bus
  traffic: a display interrupt left on (60 a second, screen off too, `exynos7885-decon.c`) and a USB-C chip asked ten
  times a second because its interrupt was set up wrongly (`s2mu004-typec.c`). Found by reading; the saving is not
  measured. The desktop had the same kind: 753 display interrupts a second for a covered window
  (kite-os `docs/HANDOFF.md`, line 2120).
- **In kite-os today:** `packages/kite-system/usr/bin/kite-resource-report` reads memory and `/proc/stat` time, no
  interrupts. No package reads `/proc/interrupts`; `docs/FOOTPRINT-v1-v2.md` asks for powertop runs by hand.
- **Change:** kite-system, small: `/proc/interrupts` before and after the pause the report makes anyway, the ten busiest
  as "per second", with the device's name. Risk: names differ between kernels, so print them as they are. Once normal
  values are known, the VM test could fail on an idle desktop that is above them.
- **How to check:** idle desktop on battery: single digits per device apart from timers. Play a video: the graphics line
  rises to the frame rate. It has to agree with powertop.

## 2. No extra loudness for speakers whose protection did not load

- **What:** many newer laptops have "smart" amplifiers (Cirrus CS35L41 and CS35L56, TI TAS2781) that protect the
  speakers with firmware of the exact model. When that file is missing, KiteOS should say so in Settings > Drivers and
  leave out its own loudness boost. The user gets a reason for thin or crackling sound, and speakers are not pushed.
- **Evidence:** this phone is the plain case: same amplifier chip, but without Samsung's protection it may only have a
  fraction of the power (`docs/AUDIO.md`, "Speaker safety"). For laptops it is expected, not seen: what each driver does
  without its file has to be read in the kernel first.
- **In kite-os today:** `kite-speaker` picks its profile by the computer's name (`choose_profile`) and knows nothing of
  the amplifier; the general profile adds 6 dB of `makeup` (`speakers/general.conf`). `kite-drivers` offers Cirrus
  firmware as a package; a search found nothing that notices a model's amplifier file that failed to load.
- **Change:** kite-system and kite-shell, medium: look for these drivers and their firmware error in the kernel log; tell
  `kite-speaker`, which then drops `makeup` and the lifts and keeps high pass and limit. Risk: a false alarm makes good
  speakers quieter, so match exact driver messages only.
- **How to check:** on a laptop with such an amplifier, move its firmware file away and restart: the message appears and
  `kite-speaker status` shows the plain profile. Put it back: as before. Whether one of the owner's machines has such an
  amplifier was not checked.

## 3. Offer the charge limit when the battery has aged

- **What:** one notification, once, on a laptop with a charge limit that is off: "This battery has 200 charge cycles.
  Stopping at 80 % makes it last longer", with a button to Settings > Battery.
- **Evidence:** Samsung does more than offer: it lowers this phone's charging voltage for good at 200, 250, 300 and 1000
  cycles (`battery,age_data`, 4.35 V down to 4.24 V). Read in its device tree; the gain on a laptop is expected only.
- **In kite-os today:** the switch is there (`pages/battery.py`, "Stop charging at about 80 %") and
  `batteryhealth.py` already reads the cycle count. A search found nothing that connects the two.
- **Change:** kite-shell, small, checked when the charger is plugged in, so no timer. Risk: nagging: once per computer,
  never again after "no".
- **How to check:** `batteryhealth.py` against a made-up folder with `cycle_count` 200 and a `charge_control_end_threshold`.
