# From the audit of the phone's compositor and kit

| What | Why on a laptop | Where |
|---|---|---|
| Flatpaks are not shown the layer shell, screen copies, data control, virtual input, input method and session lock | The same Wayfire has no filter there either: a Flatpak can copy the screen, read the clipboard from behind and lie over everything | `kite-sandbox.hpp`, two calls in a plug-in that is never unloaded |
| A pop-up of an X11 program must not be closed with `view->close()` | `wlr_xwayland_surface_close` ends the whole program when the window does not know `WM_DELETE_WINDOW`. To check: every plug-in that closes views of the role "unmanaged" | `tuck_away()` in `kite-motion-phone.hpp` |
| An app's id is no file name | `kite::preview::app_icon` opens what the id says; with `/` in it that is any file, and a pipe stops the compositor | `icon_name()` in `kite-motion-parts.hpp`; better in `app_icon` itself |
| A memory test has to go on until the caches are full, and to prove itself on a made-up leak | half of the growth per page in a soak test was the first 16 openings | `tests/mobile/soak.py` |

Checked against the copy in `kiteos/src` only by reading; nothing was tried on a laptop.
