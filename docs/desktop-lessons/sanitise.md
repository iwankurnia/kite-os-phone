# From the memory checker (28 December 2026)

## 1. Do first: Xwayland that ends can end the whole session
**What:** ten seconds after the last X11 program is closed, Xwayland ends. If the compositor is busy at that moment, the desktop is gone, with everything that was open. Nothing has to go wrong in any program.
**Evidence:** wlroots 0.18.2 closes one file twice; the second time its number is that of the compositor's own listening for X11 programs (`handover/sanitise.md` has it step by step). The phone's test recorded such an end (52173737487); two before it look the same.
`tools/local run OUT --late-x busy` ends Debian's own Wayfire each time (five of five, laptop, without any of our plug-ins' doing). Mended upstream in October 2025 (wlroots 879243e3), not in Debian 13's 0.18.2. Not seen on a laptop yet, or not known for it: it leaves "wayfire crashed" and nothing that points here.
**In kite-os today:** `xwayland = lazy`, the same Wayfire and wlroots, no mend.
**Change:** `kiteos/src/patches/wayfire/41-xwayland-that-ends.patch` as it is, kite-wayfire's revision up. Small. It changes one field of wlroots' public header at the right moment; wlroots stays Debian's. The same patch mends a client that is destroyed twice when Xwayland dies while it starts (a read after free, seen by the checker only).
**How to check it:** `--late-x busy`, `killed`, `starting` on the built package, as `together.yml` does. On a laptop: open and close xterm, `kill -STOP` the compositor for the ten seconds, then `-CONT`, from a text console.

## 2. Xwayland is woken though no X11 program is there
**What:** Mesa's Vulkan layer that puts the chosen one of several graphics chips first asks the X server for it. Whoever looks through GStreamer's plug-ins for the first time (its `vulkan` plug-in makes a Vulkan instance: the search's indexer, a player, Camera) starts Xwayland for ten seconds.
**Evidence:** tried on the laptop with a stand-in for the X server that writes down who comes: `gst-plugin-scanner`, twice, for `libgstvulkan.so`; nobody with `NODEVICE_SELECT=1`, and the plug-in has its ten elements all the same. In the phone's record Xwayland came 28 s after the indexer; that it was the indexer there is likely, not proven.
**In kite-os today:** the variable is not set, and `DISPLAY` is given to all of the user's services.
**Change:** kite-shell: `kite-session` sets `NODEVICE_SELECT=1` with one graphics chip (with two the layer has something to do and stays), and `localsearch-3.service.d/kite.conf` takes `DISPLAY` away. Small. Both are in our copy, with a check in `test-graphics.sh`. An external graphics chip plugged in later is not put first until the next sign-in.
**How to check it:** `rm ~/.cache/gstreamer-1.0/registry*`, open Video; `pgrep Xwayland` finds nothing.

## 3. A watcher for files that are closed by the wrong one
**What:** `tests/mobile/sanitise/watch.c`, one file, loaded before any Wayfire (`LD_PRELOAD`), no library built for it. It names, with the way there: a file closed twice, one of libwayland's closed by another, an epoll entry that cannot be taken out, an event source used after its end, a dispatch within a dispatch.
**Evidence:** on Debian's Wayfire it gives the whole story of number 1 in four entries; with the patch it is silent.
**Change:** `tests/` only; run the desktop's film tests with it once per release. Small.
