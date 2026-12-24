"""Super+P: how a second screen is used, as Windows' Win+P. Part of kite-shell.

A card with four choices, over the dimmed screen in use:

    PC screen only      the built-in screen; the other one is off
    Duplicate           the same picture on both
    Extend              the desktop goes on to the second screen, on the side
                        that one was on last (Settings > Display: left,
                        right, above or below)
    Second screen only  the other screen; the built-in one is off

The one in force has the accent and the keys. Super+P again, Tab and the
arrows go to the next one; Enter, Space or a click takes it; Escape leaves
everything as it is. It is applied at once. "Second screen only" then asks on
that screen whether to keep it, as Settings > Display does: a monitor that is
plugged in but switched off shows nothing, and without an answer in 15 seconds
everything goes back. When the only screen in use goes, the other comes on by
itself (kiteshell/lid.py).

With one screen the card says so. "Connect to a wireless display" opens the
Cast page; while casting without a cable, Super+P goes straight there, where
the cast's own four choices are.

What the choices do is Settings > Display's (kitesettings/arrange.py). Costs
nothing until it is pressed: no process, no watch; the screens are read once
per press, and the countdown's timer lives as long as its card.
"""
import threading

CHOICES = (("first-only", "computer-symbolic", "PC screen only"),
           ("mirror", "kite-cast-duplicate-symbolic", "Duplicate"),
           ("extend", "kite-cast-extend-symbolic", "Extend"),
           ("second-only", "kite-cast-second-symbolic", "Second screen only"))
KEEP_S = 15                     # seconds to say "Keep", as in Settings > Display


def log(text):
    print("kiteshell.project: %s" % text, flush=True)


# ---------------------------------------------------------------- logic

def current(first, second, settings):
    """The choice in force, from randr.arrangement_choice."""
    from kitesettings import randr
    where = randr.arrangement_choice(first, second, settings)
    return "extend" if where in randr.SIDES else where


def next_choice(value, names=None):
    """The choice after VALUE among NAMES (all of them), round and round."""
    names = names or [c[0] for c in CHOICES]
    return names[(names.index(value) + 1) % len(names)] if value in names else names[0]


def look():
    """What the card needs, off the main loop: {"pair", "settings", "now",
    "closed", "more"} ("pair" None with one screen; "now" the choice in
    force; "closed" the lid; "more" with three screens or more)."""
    from kitesettings import arrange, randr
    from . import castui, lid
    cast = castui.cast_outputs(castui.read_state())
    outputs = randr.read_outputs()
    if not outputs:
        raise RuntimeError("the screens could not be read")
    pair = arrange.pair(outputs, skip=cast)
    found = {"pair": pair, "settings": arrange.modes_of(pair) if pair else {}, "now": None, "closed": lid.lid_closed(),
             "more": len([o for o in outputs if o["name"] not in cast]) > 2}
    if pair:
        found["now"] = current(*arrange.behind_the_lid(pair, found["settings"], lid.read_state()))
    return found


def use(found, choice):
    """Apply CHOICE to the screens look() FOUND. Returns what was there
    before (arrange.apply takes it to go back), or None when nothing
    changed: it was in force already, or other screens are here now than on
    the card. Off the main loop."""
    from kitesettings import arrange
    from . import lid
    now = look()
    if not now["pair"] or [o["name"] for o in now["pair"]] != [o["name"] for o in found["pair"]]:
        log("the screens changed meanwhile: nothing done")
        return None
    if choice == now["now"] or (choice == "first-only" and now["closed"]):       # closed since the card came
        return None
    first, second = now["pair"]
    note = lid.read_state()
    if choice == "second-only" and note and note["name"] == first["name"]:
        arrange.apply(*arrange.plan(first, second, choice, now["settings"]))      # changes no screen: nothing to ask
        return None
    where = arrange.side(second) if choice == "extend" else choice
    return arrange.apply(*arrange.plan(first, second, where, now["settings"]))


def go_back(before):
    """What use() returned, in force again. Off the main loop."""
    from kitesettings import arrange
    arrange.apply(before)


# ---------------------------------------------------------------- the part

class Project:
    def __init__(self, app):
        self.app = app
        self.dialog = None
        self.tiles = {}
        self.busy = False            # the screens are being read or changed
        self.timer = 0               # the countdown's, while its card is open

    def pressed(self):
        """Super+P: the card, or the next choice on it."""
        if self.dialog is not None and self.dialog.is_open():
            self.step()
            return
        if self.busy:
            return
        self.busy = True
        self.work(look, self.show)

    def work(self, job, done):
        """JOB() in a thread, DONE(its result, or None) on the main loop."""
        from gi.repository import GLib

        def finish(result):
            self.busy = False
            done(result)
            return GLib.SOURCE_REMOVE

        def run():
            try:
                result = job()
            except Exception as e:               # noqa: BLE001  the shell runs on
                log("%s: %s" % (type(e).__name__, e))
                result = None
            GLib.idle_add(finish, result)
        threading.Thread(target=run, name="kite-project", daemon=True).start()

    def step(self):
        """The keys go to the next choice."""
        names = [c for c, tile in self.tiles.items() if tile.get_sensitive()]
        now = next((c for c in names if self.tiles[c].has_focus()), None)
        if names:
            self.tiles[next_choice(now, names)].grab_focus()

    @staticmethod
    def casting():
        from . import castui
        return castui.controller().model.casting

    def show(self, found):
        if found is None:
            return
        if not found["pair"] and self.casting():
            self.cast()
            return
        from gi.repository import Gtk
        from . import sysdialog
        from kitesettings import randr
        self.tiles = {}
        self.dialog = sysdialog.Dialog(self.app, "kite-project-dialog")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        focus = None
        if found["pair"]:
            second = found["pair"][1]
            sub = "How %s is used." % randr.title(second)
            if found["more"]:
                sub += " Only the first two screens are changed here."
            if found["closed"]:
                sub += " The computer's own screen is under the closed lid."
            box.pack_start(sysdialog.heading("Second screen", sub), False, False, 0)
            row = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
            now = found["now"]
            for choice, icon, label in CHOICES:
                tile = self.tile(icon, label, choice == now)
                tile.connect("clicked", lambda _b, c=choice: self.choose(found, c))
                tile.set_sensitive(not (choice == "first-only" and found["closed"]))
                row.pack_start(tile, False, False, 0)
                self.tiles[choice] = tile
            focus = self.tiles.get(now)
            box.pack_start(row, False, False, 0)
        else:
            box.pack_start(sysdialog.heading("No second screen", "Plug one in with a cable, or show this screen "
                                             "on a wireless display."), False, False, 0)
        foot = Gtk.Box(spacing=8)
        cast = sysdialog.button("Connect to a wireless display")
        cast.get_style_context().add_class("kite-dialog-link")
        cast.connect("clicked", lambda *_a: self.cast())
        foot.pack_start(cast, False, False, 0)
        if found["pair"]:                        # where the second screen is, among them
            more = sysdialog.button("Display settings")
            more.get_style_context().add_class("kite-dialog-link")
            more.connect("clicked", lambda *_a: self.settings())
            foot.pack_start(more, False, False, 0)
        cancel = sysdialog.button("Cancel" if found["pair"] else "Close")
        cancel.connect("clicked", lambda *_a: self.dialog.close())
        foot.pack_end(cancel, False, False, 0)
        box.pack_start(foot, False, False, 0)
        self.dialog.set_content(box)
        self.dialog.present(focus=focus or cancel)

    @staticmethod
    def tile(icon, label, chosen):
        """A power menu's tile; the choice in force says so to a screen reader too."""
        from .power import PowerButton
        tile = PowerButton.tile(icon, label)
        tile.get_style_context().add_class("kite-project-tile")
        if chosen:
            tile.get_style_context().add_class("current")
        tile.get_accessible().set_name(label + (", in use now" if chosen else ""))
        return tile

    def cast(self):
        if self.dialog is not None:
            self.dialog.close()
        from . import castui
        castui.open_page(self.app)

    def settings(self):
        """Settings > Display: which side the second screen is on."""
        from gi.repository import Gio, GLib
        self.dialog.close()
        try:
            Gio.Subprocess.new(["kite-settings", "display"], Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            log("kite-settings: %s" % e.message)

    def choose(self, found, choice):
        self.dialog.close()
        self.busy = True
        self.work(lambda: use(found, choice), lambda before: self.chosen(before, choice))

    def chosen(self, before, choice):
        from . import lid
        lid.look_again()
        if before and choice == "second-only":
            self.ask(before)

    # ---- keep it? ----
    def ask(self, before):
        """On the screen that is on now: Keep, or everything goes back."""
        from gi.repository import GLib, Gtk
        from . import sysdialog
        self.tiles = {}
        self.dialog = sysdialog.Dialog(self.app, "kite-project-dialog")
        left = KEEP_S
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.pack_start(sysdialog.heading("Keep these display settings?"), False, False, 0)
        text = Gtk.Label(xalign=0)
        text.get_style_context().add_class("kite-dialog-sub")
        box.pack_start(text, False, False, 0)
        foot = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        back = sysdialog.button("Go back")
        back.connect("clicked", lambda *_a: self.dialog.cancel())
        keep = sysdialog.button("Keep", accent=True)
        keep.connect("clicked", lambda *_a: (self.stop_timer(), self.dialog.close()))
        foot.pack_start(back, False, False, 0)
        foot.pack_start(keep, False, False, 0)
        box.pack_start(foot, False, False, 0)

        def say():
            text.set_text("The display goes back to how it was in %d second%s." % (left, "" if left == 1 else "s"))

        def tick():
            nonlocal left
            left -= 1
            if left > 0:
                say()
                return GLib.SOURCE_CONTINUE
            self.timer = 0
            self.dialog.cancel()
            return GLib.SOURCE_REMOVE

        def undo():                          # Go back, Escape, a press outside, no answer, the screen gone
            self.stop_timer()
            self.busy = True
            self.work(lambda: go_back(before), lambda _r: None)
        say()
        self.dialog.on_cancel = undo
        self.dialog.set_content(box)
        self.dialog.present(focus=back)      # as in Settings: Enter alone does not keep it
        self.timer = GLib.timeout_add_seconds(1, tick)

    def stop_timer(self):
        if self.timer:
            from gi.repository import GLib
            GLib.source_remove(self.timer)
            self.timer = 0


_part = None


def start(app):
    """The `project` action."""
    global _part
    from gi.repository import Gio
    _part = Project(app)
    action = Gio.SimpleAction.new("project", None)
    action.connect("activate", lambda *_a: _part.pressed())
    app.add_action(action)
    return _part


def stop(_app):
    if _part is not None and _part.dialog is not None:
        _part.stop_timer()
        _part.dialog.close()
