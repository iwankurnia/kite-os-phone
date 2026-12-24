# Power: lessons for the desktop

From the power track of the phone's kernel, 24 December 2026. Checked against kite-os 96f97e38 and Debian's kernel
6.12.122 on a test laptop. None of this has been measured on a laptop yet. Best first.

## 1. Let RCU wait: `rcu_nocbs=all`
- **What.** The kernel frees memory in callbacks that wake processors which would otherwise sleep. "Lazy" RCU collects
  the ones that can wait for up to 10 s. Longer battery life with little going on: a dark or still screen, reading.
- **Evidence.** Expected. ChromeOS and Android run with it; its authors reported clearly fewer wake-ups and several per
  cent less power on idle Intel laptops. The phone's kernel has it on for every core (`kernel/config/base.config`).
- **In kite-os today.** Debian builds it (`CONFIG_RCU_LAZY=y`, not off by default), but it works only on processors
  whose callbacks are offloaded, and `CONFIG_RCU_NOCB_CPU_DEFAULT_ALL` is not set. `/proc/cmdline` on the test laptop and
  `packages/kite-system/etc/default/grub.d/kite.cfg` have no `rcu_nocbs`, so it does nothing.
- **Change.** kite-system, small: `rcu_nocbs=all` in `kite.cfg`, and the postinst runs `update-grub`. Under heavy load,
  callbacks in threads cost a little speed. The live stick has its own boot line.
- **How to check it.** `dmesg | grep -i 'offload RCU'` lists the processors. Compare `kite-power-check wakeups` and the
  battery's power draw over 15 minutes with the screen on and nothing moving, before and after.

## 2. Say what woke the laptop
- **What.** KiteOS notes how long a sleep was, what it cost and how deep it went. It does not say what ended it. A
  laptop that is warm in the bag has usually been woken, by its lid, a mouse, the network or its own firmware.
- **Evidence.** `/sys/power/pm_wakeup_irq` names the interrupt that ended the last sleep, and
  `/sys/class/wakeup/*/event_count` counts per device; the phone's `tools/power/kite-power-check sleep` reads both. Run
  on the test laptop it found the files; a sleep was not tried there.
- **In kite-os today.** `sleep_pre()` and `sleep_post()` in `packages/kite-system/usr/sbin/kite-power` keep time,
  battery and deep idle share. Nothing in `packages/` reads `pm_wakeup_irq` or the wake-up sources.
- **Change.** kite-system, small: note the counts before, compare after, add a "woken by" to the entry and to
  `kite-power sleep`. Later, in Settings (kite-shell): the devices that may wake the laptop, each with a switch
  (`power/wakeup`). For deep sleep (S3) the interrupt is often missing; then say so.
- **How to check it.** Sleep, wake with the lid, the power button, a USB mouse and `rtcwake`; the four must be told
  apart.

## 3. Works that need no processor of their own: `workqueue.power_efficient=1`
- **What.** Many kernel works do not mind which processor runs them. With this they go to one that is awake instead of
  waking the one they were queued on.
- **Evidence.** Expected, small gain. On in the phone's configuration. On the test laptop
  `/sys/module/workqueue/parameters/power_efficient` says `N`.
- **In kite-os today.** Not set anywhere; TLP does not set it either. It can only be given at boot.
- **Change.** The same line in `kite.cfg` as lesson 1, so take them together. Slightly worse cache use under load.
- **How to check it.** As lesson 1; the parameter must read `Y`.

## 4. The lockup detector wakes every processor every four seconds
- **What.** `kernel.watchdog` checks that no processor hangs, with a timer on each one that also fires while it sleeps.
  On eight processors that is two wake-ups a second for nothing on a healthy laptop.
- **Evidence.** The period is in the kernel (`watchdog_thresh` of 10 s, times two, divided by five). The phone's
  configuration leaves it to `debug.config`. On the test laptop `/proc/sys/kernel/watchdog` is 1 and `nmi_watchdog` 0: TLP
  switches off the other half only.
- **In kite-os today.** Nothing in `packages/` or `live/` touches it.
- **Change.** kite-system, small: `kite-power` sets `kernel.soft_watchdog` to 0 on battery and back to 1 on mains.
  What is lost on battery is a line in the log when a processor hangs for 20 s.
- **How to check it.** `kite-power-check wakeups` on an idle laptop: "Local timer interrupts" must drop.

## Looked at and left out
- zram, multi-gen LRU: KiteOS has zswap, which works with hibernation, and `lru_gen` with a `min_ttl_ms` already.
- uclamp and the teo idle governor: not in Debian's kernel (`CONFIG_UCLAMP_TASK`, `CONFIG_CPU_IDLE_GOV_TEO` are off).
- The measuring kit itself runs on a laptop as it is (`tools/power/kite-power-check`, tried on the test laptop); it could go
  into kite-os' `tests/measure` if the checks above are done.
