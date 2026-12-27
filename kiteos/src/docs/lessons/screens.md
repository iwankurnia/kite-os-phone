# From power-on to power-off without a gap (27 December 2026, for 2026.12.24)

Owner: "please check screen continuity from booting to login screen and from desktop to shutdown/restart".

## What was seen (released 2026.12.23, filmed from outside a virtual machine, about 36 pictures a second)
- **Start to login page:** clean. The kite appears in one go and stays until it fades into the page.
- **Sign-in:** "Welcome", then the desktop; no gap.
- **Shut down, Restart:** the desktop was cut off in one picture, then a second of plain blue with "The system will power off now!", then the kite.

## How it is now
1. `kiteshell/farewell.py` (the shell) and `kitelock/leaving.py` (the login page) hold logind's shutdown **delay**. When it says PrepareForShutdown, whoever asked (Start, power key, Terminal, an update), the screen fades into the start screen's picture (0.25 s) and only then the delay is given back: 900 ms at most, at once when there is no picture or no compositor.
2. `kite-farewell.service`, first in each way out (poweroff, reboot, halt, kexec), draws the same picture on the console **before** the compositor goes, keeps the console from drawing (`kite-splash --until-off`) and ends when Plymouth's screen, which looks the same, takes over.
3. `systemctl --no-wall`: no message to every terminal.

## Learnt
- **What is written into a framebuffer's mapping reaches the screen up to 50 ms later** (deferred I/O); `write()` is refused while the console is kept quiet. `fsync()` on the framebuffer brings it there at once.
- **What was drawn while a compositor had the screen** is in the framebuffer's memory, but some drivers never carried it over: stripes, or the ring without its kite. So the whole picture is drawn again when the console gets the screen, and 20, 60 and 150 ms later.
- **Never give the console back while switching off** (FBINFO state 1 to 0 makes it draw its text), not at a limit and not when everything is ended.
- **A picture's name in a unit file:** `%` is written `%%`.
- **QEMU's standard card (bochs) still shows stripes** now and then for one picture (longer when the laptop is very busy) when a compositor goes: its memory is moved at that moment. With another card (`KITEVM_GPU=virtio-vga`) the lock screen's and the login page's way out had no stripes in a film each. A fault seen on bochs alone is looked for on virtio first. On real graphics nobody has filmed it yet.
- **Test's own faults to know:** a serial console on the kernel's line shows systemd's text; the first command typed after signing in on the serial line can lose letters (a "shutdown that took 45 seconds" was one that was never asked for).

The rig: `tests/vm/film/take.sh`, then `read.py DIR` (phases) and `sheet.py OUT.png DIR NAMES...`.
Cost on battery: nothing runs; one bus signal is waited for.

## After the audit (8 findings, all mended)
- **logind waits up to 30 seconds for a delay here**, not five: unattended-upgrades sets `InhibitDelayMaxSec=30`. So the delay is given back by a thread of its own after 1.5 s, whatever the main loop does. A shell that is stopped altogether (SIGSTOP) still costs the 30 seconds (filmed): only another process could let go for it.
- While something else delays the shutdown (an update that finishes), the cover is asked for again every 12 s: it would end by itself after 20 and show a desktop that is about to go. Filmed: the kite for 33 s without a gap.
- A screen without a picture of its size goes black (`kite-cover/show` with `"black": true`); before, it waited 0.9 s for nothing.
- Without `splash` on the kernel's line kite-farewell.service does nothing: that person wants the text. Whoever looks at another terminal, or waits two minutes without a shutdown screen, gets the console back.
- `kite-splash-draw` tries `--until-off` step by step; the tests of farewell.py have a bus that calls from two threads.
