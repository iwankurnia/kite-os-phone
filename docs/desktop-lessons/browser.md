# From the phone's browser

## Settings do not make a browser smaller, letting tabs go does
- **What:** nine ways of making WebKit or Chromium smaller by a switch (cache model, no pages kept for "back", fewer collector and compiler
  threads, no FTL compiler, memory limits per process) changed 0 to 2 %, or made it larger (cache model "document viewer": +11 %). Pausing and unloading
  tabs out of sight took ten tabs from 1290 to 520 MB, and their processor time from about 400 to 15 ms a minute. A laptop's user would notice free memory and a quieter fan.
- **Evidence:** measured in CI, `docs/BROWSER.md` and `tools/browser-bench`; Brave is in the same table, also with its tabs discarded.
- **In kite-os today:** `kite-shell/etc/brave/policies/managed/kite.json` switches Memory Saver on (`HighEfficiencyModeEnabled`), without saying how eager it
  is; Brave's own middle setting waits for hours.
- **Change:** `"MemorySaverModeSavings": 2` (the most eager) beside it, perhaps only on machines with 4 GB. One line. What could go wrong: a tab loads
  again when one comes back to it, sooner than people are used to. How much sooner was not measured.
- **How to check:** `brave://policy` lists it; `brave://discards` shows tabs being discarded after a day of use.

## A test compositor and pages of one's own, in GitHub's free arm64 and x86 machines
- **What:** a whole graphical program is opened, touched, photographed and measured for each push, without the laptop.
- **Evidence:** `tests/browser`, `tests/mobile`: about ten minutes a run.
- **In kite-os today:** `tests/vm` does this for the whole system, with a virtual machine and more time.
- **Change:** tests only, medium. Good for kite-shell's and the apps' own windows.

## xdg-open opens every file in Brave
- **What:** `xdg-open report.pdf` (from a terminal, or a program that calls it) starts the web browser, whatever the file is. A person would get Preview, Notes or Files instead.
- **Evidence:** seen in the phone's image in QEMU, where a page opened in the wrong browser. xdg-open asks `mimetype` or `file` what a file is; neither is installed (Recommends are off), `xdg-mime query filetype`
  ends with 4, and xdg-open falls through to `x-www-browser`. The same answer (4) on a KiteOS laptop. GTK programs are not affected: they ask GLib.
- **In kite-os today:** no list in `live/config/package-lists` has `file` or `libfile-mimeinfo-perl`.
- **Change:** `file` in the package list and as a dependency of kite-shell, so that `kite-update` brings it. Small, one line each; about 10 MB on the disk. Links (http, mailto) already work.
- **How to check:** `xdg-mime query filetype some.pdf` says `application/pdf`; `xdg-open some.pdf` opens Preview.

## An app in a sandbox can record the microphone, and PipeWire's rules by name do not stop it
- **What:** a Flatpak that may play sound (`--socket=pulseaudio`, nearly every one) may record, too, without a question. PipeWire's Pulse server knows such a client (it looks for `/.flatpak-info`), and has a rule that refuses recording
  (`pulse.rules`, quirk `block-record-stream`), but it lets the client's own list of properties replace what it has found out itself: a client that sends `pipewire.client.access = "unrestricted"` is one. So a rule stops honest programs only.
- **Evidence:** PipeWire 1.4.2, `module-protocol-pulse/message.c` (`read_props`) and `pulse-server.c` (`do_set_client_name`), read; the phone's browser has a small program between its pages and the server instead (`docs/BROWSER.md`,
  "Security"), and `tests/browser/apart_test.py` tries it from inside.
- **In kite-os today:** the sign in the tray (`kiteshell/privacy.py`) shows who listens; nothing asks before.
- **Change:** none that is small. Worth a report to PipeWire's makers: properties that begin with `pipewire.` should not come from a client. With that mended, one rule in kite-shell's `wireplumber.conf.d` would do.
- **How to check:** in a Flatpak's shell, `parecord --property=pipewire.client.access=unrestricted x.wav`.

## The portal's "yes" to the camera is for good, and for the whole browser
- **What:** xdg-desktop-portal asks once "May this app use the camera?" and keeps the answer for the app. For a browser the app is all sites together.
- **Evidence:** read in its permission store (`org.freedesktop.impl.portal.PermissionStore`, table `devices`, `camera`). The phone's browser gives and takes back this answer itself (`kitebrowser/shut.py`).
- **In kite-os today:** Brave opens `/dev/video*` itself and asks for each site; nothing to change there. It matters for a Flatpak browser from App Centre.
- **Change:** a row in Settings that lists and clears those answers. Small to medium.

