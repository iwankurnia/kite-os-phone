# From the audit of the phone's compositor and kit

## 1. An X11 window that draws before it is announced stays invisible (do this first)
- **What:** Xwayland names a window's picture on its X11 connection and sends the picture on its Wayland connection, and nothing orders the two. When the picture is first,
  wlroots 0.18 pairs them and then waits for the *next* picture before it shows the window. A program that draws once is there, runs, and is not seen.
- **Evidence:** Motion 51788932178, job "sanitiser", scene `x_menu`: Wayfire's log has the menu of the test program and never its main window, whose properties it was changing all the
  same. One red run among many green ones, not reproduced at will: the slower the compositor is at that moment, the likelier. Same fault, same mend in wlroots of 14 October 2026
  (08a9f9f1, "fix association/map race"); Debian 13 has 0.18.2 without it.
- **In kite-os today:** the same Wayfire 0.9.0-5 on the same wlroots; no patch for it among `patches/wayfire/01` to `15`.
- **Change:** small. Copy `kiteos/src/patches/wayfire/16-x11-window-drawn-too-soon.patch` and raise the revision in `scripts/build-patched.sh` (here `+kite3`). It does in Wayfire what
  wlroots now does itself, at the same moment, and does no harm beside a mended wlroots.
- **How to check it:** `x_menu` in the films, on kite-wayfire; on a laptop start an X11 program that draws once (`xmessage`) as the first after signing in, twenty times.

## 2. Copies to the graphics chip wait for a frame that may not come
- **What:** while a full-screen window goes to the screen by itself (a film, a game) or the screen is off, Wayfire draws no frame, and the driver keeps every copy that windows drawn in
  memory still cause. The lock screen is also copied whole for every blink, as `kite-damage` watches only views and the lock screen is none.
- **Evidence:** measured on Intel's driver with a headless screen: 790 MB in eight seconds, all free at the first flush; the numbers are in `../handover/audit-kit.md`. On a laptop's
  real screen it is **expected**, not seen: it takes a window that goes on drawing while another one has the screen for itself.
- **Change:** small, `kite-damage.cpp` and `kite-damage-rule.hpp` as they are here (`watch_lock_screen()`, `flush_now()`).
- **How to check it:** `drm-total-system0` in `/proc/$(pidof wayfire)/fdinfo/*` during a film in full screen with a drawing GTK window behind it.

## The others
| What | Why on a laptop | Where |
|---|---|---|
| Flatpaks are not shown the layer shell, screen copies, data control, virtual input, input method and session lock | The same Wayfire has no filter there either: a Flatpak can copy the screen, read the clipboard from behind and lie over everything | `kite-sandbox.hpp`, two calls in a plug-in that is never unloaded |
| A pop-up of an X11 program must not be closed with `view->close()` | `wlr_xwayland_surface_close` ends the whole program when the window does not know `WM_DELETE_WINDOW`. To check: every plug-in that closes views of the role "unmanaged" | `tuck_away()` in `kite-motion-phone.hpp` |
| An app's id is no file name | `kite::preview::app_icon` opens what the id says; with `/` in it that is any file, and a pipe stops the compositor | `icon_name()` in `kite-motion-parts.hpp`; better in `app_icon` itself |
| A memory test has to go on until the caches are full, and to prove itself on a made-up leak | half of the growth per page in a soak test was the first 16 openings | `tests/mobile/soak.py` |

Checked against the copy in `kiteos/src` only by reading; nothing was tried on a laptop.
