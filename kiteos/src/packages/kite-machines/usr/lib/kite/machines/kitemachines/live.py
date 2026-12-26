"""Numbers that move, only while they are seen.

    LiveStats(client, on_numbers)       .start() .stop()    ON_NUMBERS({container id: numbers}) on the
                                        main loop, every 2 s (5 s in Battery saver)
    Totals()                            two tiles: processor and memory of every container together
    Spark(history, fixed_max=None)      a small line of the last minutes
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, details, util  # noqa: E402

POWER = "/run/kite/power"


def interval():
    try:
        with open(POWER, encoding="ascii") as f:
            return 5 if f.read().strip() == "saving" else 2
    except OSError:
        return 2


class LiveStats:
    def __init__(self, on_numbers):
        self.on_numbers = on_numbers
        self.stream = None
        self.turn = 0

    def start(self, client):
        if self.stream is not None:
            return
        self.turn += 1
        turn = self.turn
        try:
            self.stream = client.stats_all(lambda n: GLib.idle_add(self.take, turn, n),
                                           lambda _e: GLib.idle_add(self.ended, turn), interval())
        except Exception as e:              # noqa: BLE001 (numbers only: the list works without)
            print("kite-machines: stats: %s" % e)

    def take(self, turn, numbers):
        if turn == self.turn:
            self.on_numbers(numbers)
        return False

    def ended(self, turn):
        if turn == self.turn:
            self.stream = None
        return False

    def stop(self):
        self.turn += 1
        stream, self.stream = self.stream, None
        if stream is not None:
            stream.close()


def percent(value):
    return "%.0f %%" % value if value >= 10 else "%.1f %%" % value


class Spark(Gtk.DrawingArea):
    def __init__(self, history, fixed_max=None, height=20):
        super().__init__()
        self.history, self.fixed_max = history, fixed_max
        self.set_size_request(60, height)
        self.connect("draw", self.on_draw)

    def on_draw(self, widget, cr):
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        ok, colour = widget.get_style_context().lookup_color("theme_selected_bg_color")
        values = list(self.history)
        if not ok or len(values) < 2:
            return False
        top = max([self.fixed_max or 0] + values) * 1.05 or 1.0
        step = width / float(self.history.size - 1)
        left = width - step * (len(values) - 1)
        points = [(left + i * step, height - 1 - v / top * (height * 0.7)) for i, v in enumerate(values)]
        cr.move_to(points[0][0], height)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(points[-1][0], height)
        cr.close_path()
        cr.set_source_rgba(colour.red, colour.green, colour.blue, 0.10)
        cr.fill()
        cr.move_to(*points[0])
        for x, y in points[1:]:
            cr.line_to(x, y)
        cr.set_line_width(1.5)
        cr.set_source_rgba(colour.red, colour.green, colour.blue, 0.45)
        cr.stroke()
        return False


class Tile(Gtk.Grid):
    """A number with its name and what it is of; behind them, quietly, the last minutes."""

    def __init__(self, title, fixed_max=None, spark=True):
        super().__init__()
        kiteui.add_class(self, "kite-card", "kite-machines-tile-number")
        self.history = containers.History(60)
        self.spark = Spark(self.history, fixed_max) if spark else None
        if spark:
            self.spark.set_hexpand(True)
            self.spark.set_vexpand(True)
            self.attach(self.spark, 0, 0, 1, 1)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, hexpand=True)
        words.set_valign(Gtk.Align.CENTER)
        words.pack_start(kiteui.label(title, "kite-muted", "kite-small", ellipsize=True), False, False, 0)
        self.value = kiteui.label("–", "kite-machines-number", ellipsize=True)
        words.pack_start(self.value, False, False, 0)
        self.sub = kiteui.label("", "kite-muted", "kite-small", ellipsize=True)
        words.pack_start(self.sub, False, False, 0)
        kiteui.add_class(words, "kite-machines-tile-words")
        self.attach(words, 0, 0, 1, 1)
        self.set_vexpand(False)                 # (the spark's own stays inside)
        self.get_accessible().set_name(title)

    def set(self, value, sub, number=None):
        self.value.set_text(value)
        self.sub.set_text(sub)
        if number is not None and self.spark is not None:
            self.history.add(number)
            self.spark.queue_draw()


class Tiles(Gtk.FlowBox):
    """Tiles of one width, as many beside each other as there is room for."""

    def __init__(self, *tiles, most=4, width=190):
        super().__init__(homogeneous=True, min_children_per_line=1, max_children_per_line=most,
                         selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=12)
        kiteui.add_class(self, "kite-machines-tiles-row")
        for tile in tiles:
            tile.set_size_request(width, -1)
            self.add(tile)
            tile.get_parent().set_can_focus(False)


class Totals:
    """What every container takes together (Docker Desktop's two numbers over the list)."""

    def __init__(self):
        self.cpu = Tile("Processor", fixed_max=20)
        self.mem = Tile("Memory")
        self.host = {}

    def set_host(self, info):
        """The engine's /info: how much there is."""
        self.host = {"cpus": info.get("NCPU") or 0, "mem": info.get("MemTotal") or 0}

    def take(self, numbers):
        now = details.totals(numbers)
        cpus, mem = self.host.get("cpus") or 0, self.host.get("mem") or 0
        self.cpu.set(percent(now["cpu"]), "of %d %% (%s)" % (cpus * 100, util.plural(cpus, "processor")) if cpus else "", now["cpu"])
        self.mem.set(util.memory(now["mem"]), "of %s" % util.memory(mem) if mem else "", now["mem"])

    def nothing(self):
        for tile, words in ((self.cpu, "0 %"), (self.mem, "0 B")):
            tile.set(words, "Nothing is running")
