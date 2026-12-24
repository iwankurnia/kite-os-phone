# Work package K: our own compositor plug-in (window animations like Windows)

Container `kite2-k`, port 6089, screenshot prefix `k-`. Read `CLAUDE.md` and all
of `docs/DESKTOP2.md` first; its "Rules for an agent working on a package" bind
you (one exception below: you may propose values for `wayfire.ini`, which the
main session applies).

Your files: a new package source `compositor/kite-wayfire/**` (C++ and meson),
`scripts/build-compositor.sh` (builds the .deb in a debian:trixie container,
in the manner of `scripts/build-patched.sh` and `scripts/build-packages.sh`),
`tests/shell/test_compositor_*.py`, and a notes file
`compositor/kite-wayfire/README.md`.

## Why

The owner, watching the live rig: "window animation should like windows".
KiteOS's compositor is Debian's Wayfire 0.9.0. Its `animate` plug-in only
offers zoom (from one third of the size, far more dramatic than Windows),
fade and fire, and its `decoration` plug-in writes titles in white on any bar
and draws no shadow. The owner asked for "our own window compositor"; the
agreed design is Wayfire plus plug-ins of our own. This is the first one.

## What to build

A Wayfire plug-in `kite-animate` (shared object `libkite-animate.so`, metadata
XML `kite-animate.xml`), built against Debian 13's Wayfire development files
(find the package: `apt-get update && apt-cache search wayfire | grep -i dev`;
install it, a C++ compiler, meson, ninja and what its pkg-config file asks for
in YOUR container and list them all in the report). It replaces `animate` for
app windows with Windows 11's motion:

- **Open**: the window grows from about 92 % to 100 % of its size around its
  centre while fading in, about 180 ms, fast at first and easing out
  (cubic-bezier 0.1, 0.9, 0.2, 1).
- **Close**: shrinks to about 92 % while fading out, about 150 ms.
- **Minimise**: shrinks and moves towards its taskbar button while fading
  (the "minimise target" rectangle a panel sets through the foreign-toplevel
  protocol, which Wayfire keeps as the view's minimise hint; towards the
  bottom centre of the screen when there is none), about 220 ms. **Restore**:
  the reverse.
- **Maximise, restore, snap to a half or quarter**: the window's frame moves
  and resizes smoothly to the new place in about 200 ms (study how Wayfire's
  `grid` plug-in animates with `type = crossfade`; if `grid` already does this
  acceptably, configure it and do not duplicate it; say which you chose and
  why).
- Shell surfaces (layer-shell: the bar, Start, pop-ups, notifications) are not
  touched: they animate themselves. Menus, tooltips and other unmanaged
  surfaces: a 100 ms fade or nothing.
- Options in the metadata, read live: the durations, the start scale, an
  `enabled` switch, and `reduce_motion` (fades only). Battery saver may later
  set `reduce_motion`; just make the option exist.
- No per-frame work when nothing animates: hooks are connected for the
  duration of an animation only, damage is limited to the animated view.
- It must never crash the compositor: guard against views that vanish
  mid-animation, outputs that go away, and a second animation starting on the
  same view (the new one starts from the current state).

Learn the plug-in API from the headers the dev package installs and from
Wayfire 0.9.0's own `plugins/animate` source (`apt-get source wayfire` in your
container; it is the reference for how view transformers, the render hooks and
the minimise hint are used in exactly this version). Write original code.

If time allows after the animations are solid, a second small plug-in is
wanted but optional: `kite-decor`, a title bar for the windows that do not
draw their own (dark text on a light bar, in the theme's colours given as
options, the three buttons, 30 px high, a soft shadow around the window). Say
clearly in the report whether you started it.

## Packaging

`compositor/kite-wayfire/` builds with meson into
`/usr/lib/x86_64-linux-gnu/wayfire/` and `/usr/share/wayfire/metadata/`.
`scripts/build-compositor.sh [OUT_DIR]` produces
`kite-wayfire-plugins_<version>_amd64.deb` (Depends on the exact Wayfire ABI:
`wayfire (>= 0.9.0), wayfire (<< 0.10~)`), so an ISO build and `kite-update`
can carry it. The plug-in is only loaded when listed in `[core] plugins`: tell
the main session the exact `wayfire.ini` lines to use (plug-in list, the
`[kite-animate]` section, what to remove from `[animate]` and `[grid]`).

## Proving it

In your container: build, install, add the plug-in with
`kite-shell-config set core plugins "..."` and settings with
`kite-shell-config set kite-animate KEY VALUE`, restart the session
(`rig-session kite`), open, close, minimise, maximise and snap windows
(`rig-env kite-wf call ...` for minimise and tiling, `wtype` for the keys) and
record what happens: take bursts of screenshots during an animation (a small
script calling `grim` in a loop while you trigger the action, or slow the
durations ten times for the recording) and LOOK at the frames: the scale and
opacity steps must be there and the last frame must be the plain window. Run
each action fifty times in a loop and confirm the compositor is still alive
(`pgrep wayfire`, `rig-log "crash|segfault|EE"`), also closing windows while
they animate. The rig draws with software OpenGL: speed is not measurable
there; correctness and stability are.

Tests in `tests/shell/test_compositor_*.py`: the metadata XML parses and every
option the code reads is declared; the build script is shellcheck-clean; the
easing function's table (if you put it in a header with a tiny test program)
gives 0 at 0 and 1 at 1 and never overshoots.

Report (up to 400 words): what you built, the packages needed to build it, the
exact wayfire.ini lines, what you SAW in the frame bursts (name the files),
the fifty-times loops' result, what is not done.
