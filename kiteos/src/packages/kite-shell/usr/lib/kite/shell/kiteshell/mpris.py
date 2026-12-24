"""Now playing: the MPRIS media players on the session bus, for the card over
quick settings (as Windows 11's media flyout).

    players = mpris.Players(on_change)
    players.start()            list the players and follow them
    players.current()          the one to show (a dict, see below) or None
    players.command("PlayPause" | "Next" | "Previous")
    players.stop()             forget them, listen to nothing

Which one is shown: the player that started playing most recently; when none
plays, the one paused most recently (so a paused song keeps its card and can
be resumed); a stopped player or one with no title is not shown.

Costs: nothing while quick settings is closed (it calls stop() then). While
it is open, it waits for D-Bus signals only: NameOwnerChanged for players
that come and go, PropertiesChanged for what they play. No polling, and the
position is never asked for.
"""

PREFIX = "org.mpris.MediaPlayer2."
PATH = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"
PROPERTIES = "org.freedesktop.DBus.Properties"


# ---------------------------------------------------------------- data

def text_of(value):
    """A metadata value as one line: lists joined with ", "."""
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v).strip() for v in value if str(v).strip())
    return str(value).strip() if value is not None else ""


def read_metadata(metadata):
    """MPRIS Metadata (a dict) -> title, artist, album, art (a URI or "")."""
    metadata = metadata if isinstance(metadata, dict) else {}
    return {"title": text_of(metadata.get("xesam:title")),
            "artist": text_of(metadata.get("xesam:artist") or metadata.get("xesam:albumArtist")),
            "album": text_of(metadata.get("xesam:album")),
            "art": text_of(metadata.get("mpris:artUrl"))}


def app_name(bus_name):
    """org.mpris.MediaPlayer2.kitevideo -> "kitevideo"; ...brave.instance42 -> "brave"."""
    rest = bus_name[len(PREFIX):] if bus_name.startswith(PREFIX) else bus_name
    return rest.split(".")[0]


def apply(player, props):
    """Fold PROPS (MPRIS property names -> plain values) into PLAYER."""
    if "Identity" in props:
        player["identity"] = text_of(props["Identity"])
    if "DesktopEntry" in props:
        player["desktop"] = text_of(props["DesktopEntry"])
    if "PlaybackStatus" in props:
        player["status"] = text_of(props["PlaybackStatus"])
    if "Metadata" in props:
        player.update(read_metadata(props["Metadata"]))
    for prop, key in (("CanGoNext", "can_next"), ("CanGoPrevious", "can_previous"),
                      ("CanPlay", "can_play"), ("CanPause", "can_pause"), ("CanControl", "can_control")):
        if prop in props:
            player[key] = bool(props[prop])
    return player


def new_player(bus_name):
    return {"name": bus_name, "identity": "", "desktop": "", "status": "Stopped", "title": "",
            "artist": "", "album": "", "art": "", "can_next": False, "can_previous": False,
            "can_play": False, "can_pause": False, "can_control": True, "stamp": 0}


def pick(players):
    """The player to show (see the module's text), or None."""
    shown = [p for p in players if p.get("title") and p.get("status") in ("Playing", "Paused")]
    if not shown:
        return None
    playing = [p for p in shown if p["status"] == "Playing"]
    return max(playing or shown, key=lambda p: p.get("stamp", 0))


# ---------------------------------------------------------------- D-Bus

class Players:
    def __init__(self, on_change):
        self.on_change = on_change
        self.bus = None
        self.players = {}                     # well-known name -> player dict
        self.owners = {}                      # unique name -> well-known name
        self.subscriptions = []
        self.cancellable = None
        self.clock = 0                        # orders the players' last changes

    # ---- starting and stopping ----
    def start(self):
        from gi.repository import Gio, GLib
        if self.cancellable is not None:
            return
        self.cancellable = Gio.Cancellable()
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error as e:
            print("kiteshell.mpris: %s" % e.message)
            self.bus = None
            return
        self.subscriptions.append(self.bus.signal_subscribe(
            "org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged", "/org/freedesktop/DBus",
            "org.mpris.MediaPlayer2", Gio.DBusSignalFlags.MATCH_ARG0_NAMESPACE, self.on_owner))
        self.subscriptions.append(self.bus.signal_subscribe(
            None, PROPERTIES, "PropertiesChanged", PATH, None, Gio.DBusSignalFlags.NONE, self.on_properties))
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames",
                      None, GLib.VariantType("(as)"), Gio.DBusCallFlags.NONE, -1, self.cancellable,
                      self.on_names)

    def stop(self):
        if self.cancellable is not None:
            self.cancellable.cancel()
            self.cancellable = None
        if self.bus is not None:
            for sub in self.subscriptions:
                self.bus.signal_unsubscribe(sub)
        self.subscriptions = []
        self.players, self.owners = {}, {}

    def current(self):
        return pick(list(self.players.values()))

    def command(self, method):
        """PlayPause, Next or Previous on the player shown."""
        from gi.repository import Gio
        player = self.current()
        if player is None or self.bus is None:
            return
        self.bus.call(player["name"], PATH, PLAYER, method, None, None, Gio.DBusCallFlags.NONE, -1,
                      None, self.on_done)

    # ---- answers and signals ----
    def on_done(self, bus, result):
        from gi.repository import GLib
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            print("kiteshell.mpris: %s" % e.message)

    def on_names(self, bus, result):
        from gi.repository import GLib
        try:
            names = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        for name in names:
            if name.startswith(PREFIX):
                self.add(name, None)

    def on_owner(self, _bus, _sender, _path, _iface, _signal, params):
        name, old, new = params.unpack()
        if not name.startswith(PREFIX):
            return
        if old:
            self.owners.pop(old, None)
        if new:
            self.add(name, new)
        elif self.players.pop(name, None) is not None:
            self.changed()

    def add(self, name, owner):
        """A player appeared (or was there): learn its owner and everything."""
        from gi.repository import Gio, GLib
        if self.bus is None or self.cancellable is None:
            return
        player = self.players.setdefault(name, new_player(name))
        if owner:
            self.owners[owner] = name
        else:
            self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "GetNameOwner", GLib.Variant("(s)", (name,)), GLib.VariantType("(s)"),
                          Gio.DBusCallFlags.NONE, -1, self.cancellable, self.on_name_owner, name)
        for iface in (ROOT, PLAYER):
            self.bus.call(name, PATH, PROPERTIES, "GetAll", GLib.Variant("(s)", (iface,)),
                          GLib.VariantType("(a{sv})"), Gio.DBusCallFlags.NONE, -1, self.cancellable,
                          self.on_all, player)

    def on_name_owner(self, bus, result, name):
        from gi.repository import GLib
        try:
            self.owners[bus.call_finish(result).unpack()[0]] = name
        except GLib.Error:
            pass

    def on_all(self, bus, result, player):
        from gi.repository import GLib
        try:
            props = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        if self.players.get(player["name"]) is not player:
            return                              # it left meanwhile
        self.update(player, props)

    def on_properties(self, _bus, sender, _path, _iface, _signal, params):
        iface, props, invalidated = params.unpack()
        if iface not in (ROOT, PLAYER):
            return
        name = self.owners.get(sender)
        player = self.players.get(name) if name else None
        if player is None:
            return
        if invalidated:
            self.add(name, sender)              # read them all again
        self.update(player, props)

    def update(self, player, props):
        before = player.get("status")
        apply(player, props)
        if player.get("status") != before or "Metadata" in props:
            self.clock += 1
            player["stamp"] = self.clock
        self.changed()

    def changed(self):
        try:
            self.on_change()
        except Exception as e:                  # the card must not break the bus handler
            print("kiteshell.mpris: %s" % e)
