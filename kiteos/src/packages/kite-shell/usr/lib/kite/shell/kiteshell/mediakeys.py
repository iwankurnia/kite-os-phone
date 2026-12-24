"""The media keys: play/pause, next, previous and stop go to an MPRIS player.

    python3 -m kiteshell.mediakeys play-pause | next | previous | stop

Run by `kite-shell-action media-...` from the compositor's key bindings, once
per key press (nothing stays running). The player: the one playing; else
the one paused; else the first that can be controlled.
"""
import sys

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
METHODS = {"play-pause": "PlayPause", "next": "Next", "previous": "Previous", "stop": "Stop"}


def choose(players):
    """PLAYERS: [(bus name, PlaybackStatus, CanControl)] -> the bus name to
    send the key to, or None."""
    controllable = [p for p in players if p[2]]
    for status in ("Playing", "Paused"):
        for name, st, _can in controllable:
            if st == status:
                return name
    return controllable[0][0] if controllable else None


def main(argv):
    method = METHODS.get(argv[1] if len(argv) > 1 else "")
    if method is None:
        print("usage: python3 -m kiteshell.mediakeys play-pause|next|previous|stop", file=sys.stderr)
        return 2
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        names = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
                              None, GLib.VariantType("(as)"), Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
    except GLib.Error as e:
        print("kiteshell.mediakeys: %s" % e.message, file=sys.stderr)
        return 1
    players = []
    for name in sorted(n for n in names if n.startswith(PREFIX)):
        try:
            props = bus.call_sync(name, PATH, "org.freedesktop.DBus.Properties", "GetAll",
                                  GLib.Variant("(s)", (PLAYER,)), GLib.VariantType("(a{sv})"),
                                  Gio.DBusCallFlags.NONE, 1000, None).unpack()[0]
        except GLib.Error:
            continue
        players.append((name, props.get("PlaybackStatus", "Stopped"), props.get("CanControl", True)))
    target = choose(players)
    if target is None:
        return 1
    try:
        bus.call_sync(target, PATH, PLAYER, method, None, None, Gio.DBusCallFlags.NONE, 1000, None)
    except GLib.Error as e:
        print("kiteshell.mediakeys: %s" % e.message, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
