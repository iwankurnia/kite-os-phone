# sanitise: the whole compositor under a memory checker, and read
27 and 28 December 2026, branch `wip/sanitise` from `wip/audit-final`. The question: why the compositor died twice in the image's test (52092111093, 52137245690; `OPEN.md`).

## 28 December, 08:00: mended
**`patches/wayfire/41-xwayland-that-ends.patch`** (kite-wayfire +kite9; plug-ins 0.5.47 for the mend in `pre_unmap`). The ways there, each looked at:
| Way | Before | Now |
|---|---|---|
| Xwayland ends, its own connection first (`--late-x busy`) | the file closed twice, the session ends | the server forgets the number in its own `ready`, right after wlroots' handler gave it to `xwm_create` |
| ... the window manager's connection first (`killed`, `idle`) | closed twice too, nothing in between: harmless | once |
| `xwm_create` fails | xcb has closed it, the server does it again | the same line: the server's `ready` comes whether or not the window manager's was made (that of `wlr_xwayland` would not). If `calloc` itself fails the file stays open: a leak then, no fault |
| Xwayland ends before it was ready (`--late-x starting`) | wlroots destroys the client a second time, from the handler of its pipe: a read after free, **found by the checker only**, a second fault | a listener on that client forgets it as it goes |
| A restart | a new pair of sockets each time | unchanged, both listeners stay |
| The end of the session | | both are taken off before `wlr_xwayland_destroy`; `fini_xwayland` forgets the handle first |

Upstream's 879243e3 sets the same field in `xwayland_mark_ready` and closes the file if `calloc` fails.

**Who wakes Xwayland** on a phone without X11 programs: Mesa's Vulkan layer for several graphics chips, out of `gst-plugin-scanner` as it looks at `libgstvulkan.so` (tried on the laptop with a stand-in for the X server; with `NODEVICE_SELECT=1` nobody comes). `kite-session` sets that with one graphics chip, for services too; the indexer has no `DISPLAY` any more. Not yet seen on the image: the line "Starting Xwayland" should be gone from its log.

**What the tests had not:** `KITE_TEST_REAL=1` now takes the settings `kite-shell-config build` makes on the phone. Against what the tests' sessions had, these were missing: `xwayland = lazy` (the one that mattered), `force_xwayland_scaling`, `all_dialogs_modal`, `[idle] dpms_timeout = 300`, all of `[command]`'s keys, `autostart`, the pointer's theme, key repeat, `focus_buttons*`, `background_color`; and `[place]` was there though the phone has no such plug-in. X11 programs come and go meanwhile (`late_x.Visitors`).
(The films had `xwayland = lazy` already, but no X11 program that goes and another ten seconds later.) Left out still: `kite-autostart`, since the tests start the shell themselves.

**Whose file is it:** `sanitise/watch.c`, `WATCH=1` before `tools/local run`, `KITE_WATCH` on GitHub. Loaded before any Wayfire, Debian's too: a file closed twice, libwayland's own closed, shut down or written over by another, an epoll entry that will not go, an event source used after its end, a dispatch within a dispatch. On Debian's Wayfire `--late-x busy` gives four entries that tell the whole story above; on ours none.
For the image's test machine: `/usr/lib/kite-watch.so` (one gcc line in the file's head), `LD_PRELOAD` and `KITE_WATCH_LOG` in the environment of `kite-session`'s `exec wayfire`; it turns itself off in every other program.

### What came of it, with patch 41, the phone's settings, X11 programs coming and going, the checker and the watcher at once
| | |
|---|---|
| Laptop: `--late-x busy`, `killed`, `starting`, `idle` | green; on Debian's Wayfire `busy` is red each time, and `starting` a read after free on ours before the patch |
| Laptop: `--together` (77 checks), `--moments both` (14 sessions, 83 rounds, Xwayland started 35 times; without the watcher), `--short`, `--turns`, `--typing` | green, the checker silent; the watcher, on in `busy`, `--together` and `--short`, too |
| GitHub, arm64, 52190899153: `moments apps` and `moments both` on the kernel's screen | 33 sessions, 243 rounds, Xwayland started 117 times: both silent |
| ... all our tests | both silent. Red by time or memory, as before: a throw and what follows it, the deaf listeners' memory, "makes nothing ahead"; and eight of `turns`, new, green on the laptop with the same settings (a turn has five frames there). One was the test's: an X11 program is laid out smaller with the phone's settings, and the tap missed its field (mended). That run's jobs are red besides because the watcher's script ended with 1 when it had found nothing (mended, checked on the laptop only) |
| ... the films, 52189043833 | green, both silent |
| `together.yml` with KiteOS's own Wayfire package, 52192256327 | green, `late-x` busy, killed, starting among it |

**Together on KiteOS's own Wayfire is red where the processor draws** ("a throw up leads Home": Task view instead; twice of twice, 52187203183 and 52191141575), green on the laptop's graphics chip. Our patch 03 waits for each frame there, so each step of the made-up finger takes a frame and the throw becomes a slow pull. That is read from the code, not measured. That step has Debian's Wayfire as before; all after it has ours.

Also read: every `wl_event_loop_add_fd` and `close` in Wayfire, wlroots and our plug-ins. libwayland waits on a copy of its own everywhere, so closing one's file first is right. The X11 clipboard, security contexts, IPC, `core.run`, kite-rest's clipboard: each file has one owner. No other of this kind was found by reading.

**`tools/local round` as a whole was not run** after this; `unit`, `lint` and KiteOS's own tests were (on GitHub 52192277542 green; here the PDF tests fail, the laptop's image is older than their `qpdf`: `tools/local setup`).

**Not done of the list:** libseat and logind, udev and libinput with a device that goes, a drag between apps, screencopy, kitelife's own freezer together with all this. The image has those; the watcher there would see them.

## 28 December, 06:00: the cause, and it dies on purpose now
**wlroots 0.18.2 closes one file twice when Xwayland ends, and the second time it is somebody else's.** `tools/local run OUT --late-x busy`: the compositor dies each time (five of five), on Debian's own Wayfire and on ours.
Under the memory checker, once: read after free in `wl_event_loop_dispatch` (event-loop.c:1104, where the image's record, 52173737487, has it); the source was made by `server_start_lazy` out of `handle_client_destroy` out of `wl_client_destroy`, and freed at the end of a dispatch.
1. `xwayland/xwayland.c` `xwayland_mark_ready` gives `server->wm_fd[0]` to `xwm_create`, and xcb closes it in `xcb_disconnect` (`xwm_destroy`). `xwayland/server.c` keeps the number and closes it as well, in `server_finish_process`.
2. Xwayland starts with the first X11 program and ends ten seconds after the last. The compositor then hears that two connections have ended. Usually the window manager's comes first: closed twice, but nothing has taken the number in between. **When Xwayland's own (Wayland) is handled first** - a busy compositor hears of
   both at once, and Xwayland had said something else on the second before - `server_finish_process` closes number N, `server_start_lazy` listens on the X11 sockets again, and libwayland's copy of such a socket gets N. Then `xwm_destroy` comes: xcb **shuts N down and closes it**.
3. The X11 socket is shut down, so there is an event for it for ever: "Starting Xwayland" though nobody asked. `wl_event_source_remove` cannot take N out of epoll any more (it is closed), the source is freed, and the next look at epoll gives the freed one: the crash in `wl_event_loop_dispatch`.
4. The record says just that: 22:43:24.7 "Restarting Xwayland (lazy)", 25.4 "Starting Xwayland on :0", 26 the end.

Mended upstream on 20 October 2025, wlroots 879243e3 "xwm: Fix double-close" ("in my case leading to use-after-free and segfaults"); 0.18.3 has it not. **Laptops have it too** (`xwayland = lazy` there as well).

Why in the first minutes: nobody on a phone needs X11, but something asks for it once. The indexer (`localsearch-3`) was started 48 s before the end in the second death and 48 s before it in the recorded one; Xwayland came up 28 s after it in the latter. Its first run has GStreamer look at all its plug-ins, some of which open a display:
that part is likely, not proven. Why none of the runs below saw it: our own sessions had Xwayland switched off.

Where to mend it: in Wayfire (`xwayland.cpp`, as wlroots says that Xwayland is ready: `server->wm_fd[0] = -1`, a field of wlroots' public header), so that wlroots stays Debian's. `--late-x` has three ways, `busy`, `killed` and `idle`; only `busy` dies. It also asks the kernel whether each entry of the compositor's epoll is still the file it was made for.

## Before that (28 December, 04:30)
No trace of those two deaths, and no convincing cause. One real fault was found and mended; it can have been neither of the two (below). What was done, what it rules out, and what it does not:

## Found and mended
| What | Where | Seen by | Could it have been the one? |
|---|---|---|---|
| **A sheet of the shell's (a folder, an app's menu, the PIN question) whose program takes its motion object back before the surface goes left a listener on the freed `wlr_surface`**; tidying up afterwards wrote two pointers into memory that somebody else may have by then. Phones only | `kite-motion-phone.hpp` `pre_unmap`: asked is what was seen as the sheet came (`pops->holds`), no longer what its program says of it now | `--moments unsaid` with the checker: dead in each of five sessions before, alive after | **No, as far as the reports say.** It needs a sheet of the shell's that has gone in this order. The kit takes the surface away first; the other order comes with a program that ends (the numbers of its objects are used again, and they go by number). In the first death Settings' own sheet, an ordinary window, was just coming, in the second there was none |

## What there is now
- `tests/mobile/sanitise`: libwayland, wlroots 0.18.2, wf-config, Wayfire with patches 01 to 40 and the phone's plug-ins, all with AddressSanitizer and UndefinedBehaviorSanitizer and `_GLIBCXX_ASSERTIONS` (gcc). The job `sanitiser` of `motion.yml` has it in our plug-ins only, on a Wayfire and a wlroots that
  hide what they read themselves. `tools/local sanitised` (ten minutes, then one), then `SAN=1 tools/local run OUT ...` for any of our tests; `WITHOUT=1` and `KITE_SAN_UNDER="valgrind ..."` for valgrind. GitHub: `sanitise.yml`, by hand.
- `tests/mobile/together/moments.py` (`--moments`): both moments, again and again, by seed: the real shell, keyboard, app host, apps, kitelife's stand-in; App Centre or an app that stands still for ten seconds, Home (or a swipe, Back, Task view) while it loads, the next app 0 to 3 s later by a token as the image's test asks for it,
  killed and stopped apps, the question for a PIN at the first moment of a session with the cover over the screen; the programs or the compositor stopped for up to 88 % of the time, or the compositor for 3 s; programs that ask over IPC and are gone before the answer (`kite-wf` gives up after 3 s); the settings written anew all the while, with plug-ins that go and come.
  With `KITE_TEST_DRM` on a screen of the kernel's (vkms).
- The films (`container.sh`) run on that compositor too, when it is there.

## What came of it
| | |
|---|---|
| Films (`hostile` with 20 seeds, `crowded`, `unplugged`, `lock_dies`, `x_menu` and 26 more), amd64 and arm64, 52168310741 | 376 checks each, nothing from the checker |
| Our tests on it, both kinds of processor, 52168310741: `together`, `starts`, `starts again`, `short`, `deaf`, `turns`, `lock-busy`, `touch`, `typing`, `rest`, `lock` | nothing from the checker. Red are four checks that go by time or memory (a throw that a slow phone takes for Task view, one flick, what is made ahead, and the memory after deaf listeners, which the checker keeps) |
| The moments, drawn by the processor, no kernel screen, 52164082325 (25 minutes each) | 48 sessions with 717 rounds of the second moment, 457 sessions of the first: nothing |
| The moments with a kernel's screen (vkms, 1024 x 768), 52166453573 and 52168310741 | 231 sessions, 1,239 rounds: nothing |
| The same with programs that do not wait for an answer and settings written anew, 52170714401: without a kernel's screen, and with one of the phone's size (1080 x 2220, scale 3) | 266 sessions, 640 rounds; 272 sessions, 671 rounds: nothing |
| The laptop, its graphics chip: the moments, all tests, 95 screens of Settings | nothing |
| valgrind (also what is read before it was written), 14 sessions of both moments on the laptop | nothing. Asked on purpose about the fault above it says "Invalid write of size 8" twice, and the session goes on: that is how such a fault looks without a checker |
| One false alarm: `strndup` of an X11 atom's name (`strict_string_checks`), left out in `build.sh` | |
| The laptop, ordinary (no checker, the mend in): `together`, `short`, `unit`, `lint` | green |
| ... and `touch`, twice | one red check of 156 the first time ("after a long press only the menu opens"), another the second (**the test's app, not the compositor, was gone** in `early`, without the phone's plug-ins, touched as it came). Each was right in the other run; with the checker all 156 were. The laptop had other work both times. Not followed up |

## Read
All of `kite-motion-*.hpp`, `kite-cover`, `kite-damage`, `kite-rest`, `kite-hang`, `kite-rotate`, `kite-power-key`, `kite-touch`, the taps of `kite-keyboard`; patches 21, 25 to 40; of Wayfire transactions, timers, signals, scene, transformers, render manager, seat, touch, xdg-shell, layer-shell, subsurfaces, input-method-v1, IPC, activation, foreign-toplevel, gtk-shell; of wlroots xdg-surface, layer-shell, surface, presentation, activation, client buffers. Of wlroots' DRM backend and session only how a frame is handed over and how they end. Not read: `kite-a11y-keys`, session-lock beyond its patches.
- **`tasks`, `sheets`, `bars` do not change under a loop.** Tasks and sheets are taken out only in `settle()` and `thin_out()`, both from idle calls. `place()` can end in `geometry_changed` at once (a transaction with nothing to wait for), but not in the end of a window: an unmap waits in a transaction of its own, and `pre_unmap` only marks. The second `place()` in `geometry_changed` is bounded by `reminded`, `least` and `waited`.
- **A timer that sets itself anew from its own call frees that call** (`wl_timer`). `ask_laggards`, the rehearsal's steps and `alarm` do it as their last act, so nothing is read afterwards. Whoever adds a line behind such a call makes a fault of it.
- **Render instances are raw pointers for the length of a frame**: nothing that is called while a frame is painted (`paint` of our nodes, `practise`, kite-cover's hook) changes the scene.
- **IPC**: a program that is gone before the answer is only marked (`cut_off`), and taken away by the event loop; every plug-in's list of listeners hears of it. What a method throws is caught.
- **Assertions a program could reach**: wlroots' for a window that shows itself with its first commit and hides (patch 27 closes it for xdg-shell; layer-shell's own is behind its reset and cannot fail), `wlr_text_input_v3_send_enter/leave` (patch 26 closes it), two for a dialog's screen (31, 38), "transformer is missing a parent" (each of ours is taken off once). No other was found in the two moments.

## What the two deaths have in common, from what was kept of them
- Both came within the first minutes of a session: the second 169 s after the shell began, at 17:51:25 by the shell's log, within seconds of Calculator being asked for. Both as something was moved for the first time that had not been before (a sheet with the keyboard; a card on its way to its icon), on a machine without KVM.
- Memory was not short in the second (2.4 of 3 GB free half a minute later). Nothing in KiteOS ends a compositor that is slow: the packages' scripts were searched for whoever sends signals or ends sessions. The compositor has no real-time priority, so no limit of that kind either.
- **Two ways in which wlroots gives up a real screen by itself**, neither of which a headless run can take: the read of the kernel's screen events fails (`backend/drm/drm.c` `handle_drm_event`: "drmHandleEvent failed"), or logind's connection does (`backend/session/session.c` `libseat_event`: "Failed to dispatch libseat"). Either
  takes the whole backend away under a running compositor. Each says so in the session's log first: look for these words beside the record. Nothing says that it was one of them.
- What no run here has: QEMU's emulated processor. New movements mean new drawing programs, which llvmpipe compiles as it goes; a fault of the emulator or of llvmpipe's there would look like this, and would not be the phone's. **This is a guess**: only a record from the image can say it (`audit-final` keeps them now).

## Only the phone can tell
Its own graphics driver and its DRM backend.
