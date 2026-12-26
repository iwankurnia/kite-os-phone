# Audits

The owner wants several audits, every finding fixed, until there is good reason to trust the result.

## How
1. The track checks its own work before it hands over.
2. The main session reads it before the merge. What could harm the phone is compared with Samsung's sources again.
3. **Independent rounds** on main, by an agent that did not write the code, with one question each:

| Round | Question |
|---|---|
| Harm | Can it damage the phone, the battery, the IMEI, or lose data? |
| Security | What can a stranger do: over the air, with a file or web page, with the phone in hand? |
| Reliability | Races, crashes, what happens after 30 days, a full disk, a power cut, no network, a changed clock |
| Use | Every screen against PHONE-UX.md, looked at: light, dark, large text, landscape, screen reader; every motion |
| Speed and power | Start time, memory, wake-ups, frames, what runs when nothing happens |
| Whole | Do the parts fit: documents, packages, updates, first start, going back |

4. Findings are fixed, each with a test where one is possible. What is not fixed is listed below with its risk.
5. The round is repeated on what changed. **An area is done when a round finds nothing critical, high or medium**, and at least two
   rounds have looked at it.

Reading and tests in the cloud cannot replace the phone: "clean" here means ready to be tried, not proven.

## Record
| Date | Area | Round | Found | State |
|---|---|---|---|---|
| 25 Dec 2026 | Imported drivers, charging | track's own | port charged too hard, no temperature; 15 more | fixed, `DRIVER-REVIEW.md` |
| 25 Dec 2026 | Charging, PMIC, IMEI protection, flash scripts | main session | battery age; secure memory left open to Linux | fixed |
| 25 Dec 2026 | Kernel: harm, security | independent, first | 2 critical, 4 high, 7 medium, low ones | fixed, `SECURITY-REVIEW.md` |
| 25 Dec 2026 | Kernel: the rest of the Wi-Fi code, USB, sensor hub | independent, second | 1 high (hotspot), no USB at all, sensor chip erased at each start, 6 more; sensors need a new driver | fixed; the driver on `wip/sensors` |
| 25 Dec 2026 | New sensor driver, open points of the review | track's own, two | stuck "near", a wake-up lost while falling asleep, hub firmware file fetched for nothing; small ones | fixed, `SENSORS.md` |
| 25 Dec 2026 | Image, start-up, partition locks, backup and flash scripts, guide | independent, first | 1 high (an image could hold an old kernel), 4 medium, 2 low; no way found to write to another partition | fixed, `IMAGE-REVIEW.md`; what changed wants a second look |
| 25 Dec 2026 | Phone's shell, lock, first start | track's own, first: every screen against PHONE-UX.md, looked at in light, dark, 160 %, 360 x 640 and on its side | corners under 64, words cut off at 160 %, SIM steps too tall, laptop dialogs too wide, everything on its side wrong, a phone's screens lit for 5 minutes | fixed |
| 25 Dec 2026 | The same | track's own, second: crashes, races, waste, nothing there | half-second timer left by GTK's scroll bars; six-digit PINs would have been allowed on laptops; no list of compositor plug-ins for phones (no shell would have started); an app updated while in a folder lost its place; flash written 50 times a second while a volume is dragged; frosted wallpaper dark at the foot | fixed; tests for each but the flash writes |
| 25 Dec 2026 | Kernel: video codec, cameras, GNSS, ABOX, codec, all that is new since; first start; configuration | independent, third | 2 high (headphones and earpiece silent from the second start on, camera format changed under the receiver), 7 medium, 4 low; no way to a careful start | fixed, `SECURITY-REVIEW.md`; what this round changed wants a second look |
| 25 Dec 2026 | Kernel, start-up: what the third round changed; switching off and charging while off | independent, fourth | 2 high (the hardware shutdown perhaps without effect, no switching off with a charger in), 4 medium, 5 low | fixed, `SECURITY-REVIEW.md`; new and not read by anybody else yet: 0507, 0508, uniLoader's second patch, the charging screen |
| 25 Dec 2026 | Settings, App Centre, Task Manager, Firewall, Drivers | track's own, two | pages that broke or hung when opened, controls that promised what a phone cannot do, words cut off at 160 % | fixed, `MOBILE-SYSTEM.md` |
| 25 Dec 2026 | Settings, App Centre, Task Manager, Firewall, Drivers | independent, first | 5 high, about 12 medium, more low ones | fixed, `MOBILE-SYSTEM.md` |
| 25 Dec 2026 | The same, and what the first round changed; the kit's memory | independent, second | 1 high (every page that was opened stayed in the memory, in every app), 5 medium (switches that nothing on a phone follows, no question before large downloads, pages made anew behind another app, rows of networks and processes that stayed), more low ones | fixed, `MOBILE-SYSTEM.md`; three switches wait for `wip/mobile-shell` |
| 25 Dec 2026 | Apps in the background, sleep, with the gestures | independent, second | 3 high (Brave would have lost its tabs at a second start and been paused by half, a command in Terminal stood still, a button of a notification did nothing), 9 medium (six ways to keep the phone awake or the screen on for ever, the clock, slow downloads, news missed), low ones | fixed, `BACKGROUND.md`, `handover/background.md`; the changes themselves want a look by somebody else |
| 25 Dec 2026 | Files, Camera, Music, Video, Preview, Notes, Text Editor, Terminal, Calculator, Screenshot, Sound Recorder, Paint, Font Viewer | independent, two | 6 high (files moved to a card gone when it is pulled out, a photo half on the disk, one picture or one song's title that stops an app each time it starts, a film and Find that do not come back a second time), about 20 medium, low ones | fixed but for what `handover/audit-media.md` lists, each with a test where one is possible |
| 25 Dec 2026 | Calls, texts, contacts, SIM, alarms, `kite-modemd` | independent, two | first: 12 high (a call that went on unseen, no alarm with a full disk, texts lost after a restart, forged places of links, ...), about 14 medium; second, over what changed: 1 high (no service at all with a damaged file), 4 medium. Hold, a second call, the PUK and help without a SIM card built | fixed, [handover/audit-calls.md](handover/audit-calls.md) with what is left and what only the phone can tell |
| 25 and 26 Dec 2026 | Encryption of the owner's home, waits after wrong PINs, the start before the sign-in | independent, three | first: 2 high, 3 medium; second: two of those fixes did not hold; third, over all of it: 2 high (a second alarm that could not be stopped lay over the PIN; releases without `kite-crypt`), 7 medium (waits ended by a clock put forward, a caller's control group that freezes the check, a kernel without encryption, two PINs after a failed second try, a damaged key only the journal knew, a screen started without end before the sign-in, the lock's keys after a change in the terminal), low ones | fixed, each with a test, [handover/encryption.md](handover/encryption.md); what only the phone can tell stands there |
| 25 Dec 2026 | Updates on the phone: `kite-update`, `kite-kernel`, `boot-partition`, putting back in the start-up image, uniLoader's second kernel, release and signing | track's own | 2 high (half a kernel in BOOT after the writer was killed, and the advice to restart; TWRP unable to write to the root file system after a crash, just when it is the way back), 4 medium, low ones | fixed, `UPDATES.md`, `handover/updates.md`; had its independent round, next row |
| 25 Dec 2026 | The same, and signing, which was built in this audit | independent, two | first: no way to write to another partition; 2 high (a writer that was killed counted as "nothing was written", in kite-kernel and in the start-up image: half a kernel in BOOT and nobody told), 4 medium (a power cut during an update that only a working desktop could mend, two updates at once, no look whether TWRP is there, lines of the list to be signed that nobody is shown), about 10 low; second, over what changed: 1 medium (an update cut between two packages left KiteOS half new), 2 low | fixed, each with a test but for two low ones, [handover/audit-updates.md](handover/audit-updates.md) with what only the phone can tell. **What the second round changed, and signing, nobody else has read yet** |
| 25 Dec 2026 | Browser: what a hostile page reaches, what private tabs leave behind | by its second keeper, who had not written it | 1 high (a taken-over page could write the list of plug-ins that Music and Camera load), 5 medium (hosts opened without encryption, private ones too, kept on the disk; whole addresses written onto saved files; a certificate passed where the site forbids it; a web app that led elsewhere hid where it was; private notifications), 5 low | fixed, `BROWSER.md`; what this round changed wants a second look |
| 25 Dec 2026 | Browser, on the whole: security, privacy, use, speed | independent, two | 3 high (every page's process could read and write all of `~/.cache`, a fault of WebKitGTK that our test did not see; "Clear browsing data" for a time kept all cookies; a page with a film looked through all codecs before it drew), 10 medium, 4 low ones. Second, over what changed: 1 medium, 2 low | fixed, [handover/audit-browser.md](handover/audit-browser.md) with what is left and what only the phone can tell |
| 26 Dec 2026 | Saved passwords in the browser | track's own, two; then independent, two | track's own: `handover/passwords.md`. Independent: 2 high (a strong password that the site did not take replaced the right one for good; sign-ins that send the password in the address left it in WebKit's stored pages), 8 medium (among them "Clear browsing data" for an hour that cleared no stored page, a form that turns to another site before the tap, words of a page offered as a password, damaged CSV files, no way on after a forgotten PIN), low ones; two sentences in BROWSER.md that promised too much. Second, over what changed: 1 high (one password before was not enough: a site can refuse two strong ones in a row), 3 low. Third: nothing | fixed, each with a test where one is possible, [handover/passwords.md](handover/passwords.md) with what is left and what only the phone can tell |
| 25 Dec 2026 | Compositor's plug-ins for the phone, the kit, the keyboard | independent, two | first: 5 high (an X11 program ended with its open menu on the way Home; no way out of an app if the graphics driver refuses a shader; a Flatpak could draw over everything, copy the screen and be the keyboard; a dialog that does not close lay unseen in the finger's way; a question under a sheet with a hole could be answered), about 12 medium. Second, over what changed: 3 medium (pop-ups from under the lock, X11 menus over the wrong program, pictures of closed windows without a limit), and titles on the edge in right-to-left | fixed, [handover/audit-kit.md](handover/audit-kit.md) with what is left and what only the phone can tell |
| 25 Dec 2026, night | The same, after the merge: graphics memory, pulled sheets, X11 windows | the same, from findings of others | 4 medium: every frame of the lock screen was copied whole to the graphics chip; copies piled up without end while Wayfire draws no frame of its own (1.1 GB in eight seconds, laptop's chip); a pull on a sheet lost what the finger did while the app was busy; an X11 window that draws once could stay invisible (wlroots). 2 low: a pull from the sheet's content without the plug-ins, a grey row under a resting finger. All mended, each with a test but the X11 one, which cannot be brought about at will |
| 26 Dec 2026 | **Function: everything that is offered**, 478 rows ([FUNCTIONS.md](FUNCTIONS.md)) | independent, by five who had written none of it | 3 critical (mobile data off took the whole modem off the network; high contrast in the dark unreadable, its own switch too; the page of a call did not come, brought in and found in this audit), about 25 high (hidden numbers: everybody refused; an answer to a chat app could go out as a text to somebody else after a restart; Do not disturb for ever after a night with a restart; what rings left with no way back; after a start with a busy compositor no gestures and a power button that did not lock, until the next one; an open app that was asked for again stayed behind; Print, Save, Copy in the share sheet; Notes not in the image; printers and cards that never appeared; a switch for updates nobody read), about 60 medium, more low ones | fixed, each with a test where one is possible; what only the phone can tell is [FIRST-DAY.md](FIRST-DAY.md) |
| 26 Dec 2026 | **Fluidity, on the whole**: every movement of the shell, lock, first start, kit, keyboard, apps and calls filmed on a graphics chip; also dark, 160 %, reduced motion, Battery saver, on its side, ten apps, a slow app, hurried hands | independent, two | 8 high (Home's pages turned only from an icon; a notification swept away opened its app, on the lock screen after the PIN too; the lock screen did not follow the finger; the reply's field lay under the keyboard; Start and the notifications sent the whole screen to the chip in each frame of a scroll; folders and menus came in two frames of 50 ms; every first glide stood still for 0.2 s; the turn of the screen upside down, dark, and half a screen of nothing), about 20 medium, low ones | fixed, each with a scene, a test or a limit where one is possible; [handover/audit-fluid.md](handover/audit-fluid.md) with the table of movements, what is left and what only the phone can tell |
| 27 Dec 2026 | Kernel: open points of the reviews (Bluetooth, Wi-Fi, sound DSP), what had not been read (USB PHY, idle, frequency, power firmware) | independent, fifth | 2 high (events written behind a full buffer; a channel's memory freed twice when both ends hang up), 4 medium, 5 low | fixed, `SECURITY-REVIEW.md`; the Bluetooth ones each with a test that failed before (`tests/drivers`) |

## The last two, on the whole (owner, 25 December 2026: "do functional and ui fluid audit at the end")
After every branch is on main, in the full image, by agents that wrote none of it. No image for the owner before both have passed.

**Function: does everything do what it says?** A list of every app, page, button, switch and gesture, made from the screens and the code; each is used by touch in the
running image as a person would, and its effect is looked at where it happens (a file, a service, a sound, the next start), not only on the screen. With whole days in it:
first start, a call during music, an alarm at night, a text answered from the lock screen, a photo taken, edited and shared, a page read on a train without a network, a full
disk, a flat battery, ten apps open. Whatever cannot be tried without the phone goes on a list for the first day with it. Passed: nothing that is offered fails, and nothing is
offered that does nothing.

**Fluidity: does everything move as it should?** Films of every transition (motion.yml's camera) and of whole ways through the system: Home, Start, opening and closing
apps, switching, shades, Task view, sheets, pages, the keyboard, lists, turning the phone, light and dark, also with apps that are slow to draw, short memory and Battery saver.
Looked for: a jump, a flash, an empty or stretched picture, a frame that stands still, movement that starts late or does not follow the finger, two things that move against each other, an
ending that snaps. Counted: work and repainted area of each frame, late frames, time from the touch to the first change (goal 50 ms) and to a screen that can be used. Compared with
PHONE-UX.md, movement by movement. Passed: no such fault left in the films, and every count within its limit. How it feels at 60 Hz only the phone can say: its counter of late
frames (`kite-mobile/frames`) is read on the first day.

## What runs by itself
| Workflow | Shows |
|---|---|
| Kernel, Sensor hub, Modem | it compiles, every option asked for is there, the drivers with a hub and a modem in software |
| Kernel, last steps | what uniLoader makes of S-Boot's device tree, good and damaged (`tests/boot`) |
| Kernel boot | Debian 13 starts on the phone's own configuration (QEMU): systemd, sandboxes, firewall, encrypted disks, every module |
| (the laptop) `tools/local run OUT --fluid` | every movement on film on a graphics chip, with what each frame cost and limits for what is copied to the chip |
| Motion | every gesture on film; the same with the address sanitiser and random hands (windows, pop-ups, strips, clipboard, lock), on KiteOS's own Wayfire, and without shaders |
| Image | the whole system, on Debian's kernel: first start, desktop, power cut, failed starts, charging screen |

## Open, with the reason
- Samsung's radio firmware gets no more updates: faults in it cannot be mended here.
- Encrypted is the owner's home, not the system, and six digits do not stop an expert (`ENCRYPTION.md`; decided by the owner: Wi-Fi passwords outside, one PIN for both).
- A program installed as a package can use every protocol of the compositor and write to the shell's files: only a sandbox (Flatpak) is a wall. X11 programs
  see each other's windows and keys, also from a Flatpak that is given X11.
- The keyboard's keys are one picture to a screen reader. Nothing on the phone reads the screen aloud yet; when it does, each key needs a name of its own.
- KiteOS has no translation written from right to left. The kit is ready for one (picture variant `rtl`), telephone numbers in rows are not: they would
  need a mark that keeps their order.
