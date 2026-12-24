"""Reduce motion: the shell's own moves become fades.

`kite-shell-config set kite-shell reduce_motion true` (Settings) asks for
it; kite-shell-config then also puts the compositor's [kite-animate]
reduce_motion on (windows fade, nothing zooms or slides). The shell's parts
ask here before they move something:

    motion.reduced()                  True when only fades are wanted
    motion.slide(px)                  PX, or 0 when reduced (a pop-up's travel)
    motion.revealer(kind)             a Gtk.RevealerTransitionType: KIND, or
                                      CROSSFADE when reduced
    motion.stack(kind)                the same for a Gtk.Stack
    motion.duration(ms)               MS (fades may stay; the same length)

The answer follows shell.ini through kiteshell.shellconf (one watch for the
whole shell): the next pop-up, notification or page opened uses it.

Costs nothing: a dictionary look-up when something is about to move.
"""
from . import shellconf

KEY = "reduce_motion"


def reduced():
    return shellconf.get_bool(KEY)


def slide(px):
    return 0 if reduced() else px


def duration(ms):
    return ms


def revealer(kind):
    from gi.repository import Gtk
    T = Gtk.RevealerTransitionType
    if reduced() and kind not in (T.NONE, T.CROSSFADE):
        return T.CROSSFADE
    return kind


def stack(kind):
    from gi.repository import Gtk
    T = Gtk.StackTransitionType
    if reduced() and kind not in (T.NONE, T.CROSSFADE):
        return T.CROSSFADE
    return kind
