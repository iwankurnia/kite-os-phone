"""Home: the date and what is next, pages of apps on glass, the dock.

Two surfaces under every app: the wallpaper, drawn once, and what stands on it,
clear behind (Task view blurs the first and leaves the second out). Only what
changed is drawn again. While pages move, each page is one picture that was drawn
before the finger moved: 60 pictures a second would be too much for GTK here,
shifting two is not.

A long press on an app opens its sheet; moving on after the long press picks
it up. A long press on the wallpaper edits Home. Everything a drag does can
also be done from the sheet."""
import datetime

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

import kitemobile as km  # noqa: E402
from kitemobile import curves, hold, metrics, strips  # noqa: E402
from kitemobile.haptics import haptic  # noqa: E402
from kitemobile.touch import claim, lead, when  # noqa: E402

from . import arrange, cells, glance, log, look  # noqa: E402
from .surface import Layer, Surface  # noqa: E402

HOLD_FOLDER_MS = 450            # an app held this long over another goes into it
HOLD_EDGE_MS = 550              # ... at the side: the next page
EDGE = 28


class Pages(Gtk.Container):
    """The pages side by side: each cell is a widget, placed by arrange.Grid."""
    __gtype_name__ = "KitePhonePages"

    def __init__(self, home):
        super().__init__()
        self.set_has_window(False)
        self.home = home
        self.grid = None
        self.screens = []                       # [[Cell]] per screen
        self.at = 0.0                           # which screen is in the middle, a fraction while moving
        self.pictures = {}
        self.moving = False
        self.slides = strips.Slides(self)
        self._stop = None
        # A widget without a window of its own hears only of the fingers that land on its cells: between them and over
        # them, on the wallpaper, is this box (audit of 26 December 2026: a swipe there did nothing).
        self.ground = Gtk.EventBox()
        self.ground.set_visible_window(False)
        self.ground.add(self)
        self.drag = Gtk.GestureDrag.new(self.ground)
        self.drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.drag.connect("drag-begin", self._begin)
        self.drag.connect("drag-update", self._update)
        self.drag.connect("drag-end", self._end)
        self.drag.connect("cancel", lambda *_a: self.settle(round(self.at)))
        self.kite_takes_drag = Gtk.Orientation.HORIZONTAL

    # -- a container of our own
    def do_forall(self, _internals, callback, *data):
        for screen in list(self.screens):
            for cell in list(screen):
                callback(cell, *data)

    def do_add(self, _child):
        raise ValueError("fill() gives the pages their cells")

    def do_remove(self, child):
        for screen in self.screens:
            if child in screen:
                screen.remove(child)
                child.unparent()

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_get_preferred_width(self):
        return 200, 360

    def do_get_preferred_height(self):
        return 100, 740

    def fill(self, screens):
        for old in self.screens:
            for cell in list(old):
                if not any(cell in new for new in screens):
                    cell.unparent()
                    cell.destroy()
        self.screens = screens
        for screen in screens:
            for cell in screen:
                if cell.get_parent() is None:
                    cell.set_parent(self)
                    cell.show()
        self.at = float(max(0, min(len(screens) - 1, round(self.at))))
        self.forget()
        self.queue_resize()

    def forget(self):
        """The pages' pictures are out of date, or not needed any more. While they move new ones are made at once."""
        old, self.pictures = self.pictures, {}
        if self.moving:
            self.hold_pictures()
            self.lay()
        for picture in old.values():
            if isinstance(picture, strips.Picture):
                picture.close()

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        if self.grid is None:
            return
        for i, screen in enumerate(self.screens):
            near = abs(i - self.at) < 0.999
            for place, cell in enumerate(screen):
                cell.set_child_visible(near)
                x, y, w, h = cell.spot if cell.spot else self.grid.rect(place, len(screen))
                cell.home = (int(x), int(y))
                rect = Gdk.Rectangle()
                rect.x = allocation.x + int(round(x + (i - self.at) * allocation.width))
                rect.y, rect.width, rect.height = allocation.y + int(y), int(w), int(h)
                cell.size_allocate(rect)

    # -- drawing
    def picture(self, i):
        """Screen I as one picture of the size of the area apps can take, one clear px wider at each side; in memory the
        compositor can read where it moves them (SLIDES)."""
        found = self.pictures.get(i)
        if found is not None and isinstance(found, strips.Picture) != self.slides.ready():
            found = None                        # made where the window paints them itself, or the other way round
        if found is None and 0 <= i < len(self.screens):
            scale, area = self.get_scale_factor(), self.get_allocation()
            top, bottom = self.span()
            high = max(1, bottom - top)
            if self.slides.ready():
                found = self.slides.picture(area.width, high, scale)
                surface = found.surface
            else:
                found = surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, (area.width + 2) * scale, high * scale)
                found.set_device_scale(scale, scale)
            cr = cairo.Context(surface)
            cr.translate(1, 0)
            for place, cell in enumerate(self.screens[i]):
                x, y, _w, _h = self.grid.rect(place, len(self.screens[i]))
                cr.save()
                cr.translate(int(x), int(y) - top)
                cell.home = (int(x), int(y))
                cell.do_draw(cr)
                cr.restore()
            surface.flush()
            self.pictures[i] = found
        return found

    def lay(self):
        """The pages in sight under the window, where they are now; False where the window has to paint them."""
        if not self.slides.ready():
            return False
        width, scale = self.get_allocated_width(), self.get_scale_factor()
        near = [i for i in (int(self.at) - 1, int(self.at), int(self.at) + 1) if abs(i - self.at) < 1 and 0 <= i < len(self.screens)]
        # (on the screen's own pixels: between two of them a picture is blurred)
        self.slides.show({i: (self.picture(i), round((i - self.at) * width * scale) / scale) for i in near},
                         self.get_allocation().y + self.span()[0])
        return True

    def span(self):
        """The rows' part of the height (what is redrawn while pages move)."""
        most = max([len(s) for s in self.screens] or [1])
        return int(self.grid.rect(0, most)[1]) - 2, int(self.grid.dots_y)

    def do_draw(self, cr):
        if self.moving and self.grid is not None:
            if self.slides.layers:
                return False                    # they lie under the window
            width = self.get_allocated_width()
            top = self.span()[0]
            for i in (int(self.at), int(self.at) + 1):
                if abs(i - self.at) < 1 and 0 <= i < len(self.screens):
                    # whole pixels: a picture between two of them is blurred and slow
                    scale = self.get_scale_factor()
                    x = round((i - self.at) * width * scale) / scale
                    cr.set_source_surface(getattr(self.picture(i), "surface", None) or self.picture(i), x - 1, top)
                    cr.get_source().set_filter(cairo.FILTER_NEAREST)
                    cr.paint()
            return False
        for screen in self.screens:
            for cell in screen:
                if cell.get_child_visible() and not cell.lifted:
                    self.propagate_draw(cell, cr)
        return False

    # -- the finger
    def _begin(self, gesture, *_a):
        if self._stop:
            self._stop()
            self._stop = None
        self.sideways = False
        self.origin = self.at
        self.speed = curves.Speed()
        self.speed.add(when(gesture), 0.0)
        if len(self.screens) > 1 and not self.moving:
            GLib.idle_add(self._ready_soon, int(self.at))

    def _ready_soon(self, i):
        """A finger lies on Home and may move its pages in a moment: their pictures are made while it has not, one at a time."""
        if not self.moving and self.drag.is_active() and self.grid is not None and self.home.carrying is None:
            for n in (i, i + 1, i - 1):
                if 0 <= n < len(self.screens) and n not in self.pictures:
                    self.picture(n)
                    return True
        return False

    def _update(self, gesture, dx, dy):
        if self.home.carrying is not None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        if not self.sideways:
            if max(abs(dx), abs(dy)) < metrics.SLOP:
                return
            if abs(dy) >= abs(dx) or len(self.screens) < 2:
                gesture.set_state(Gtk.EventSequenceState.DENIED)
                return
            claim(gesture)
            self.sideways, self.start = True, lead(dx)
            self.hold_pictures()
        width = max(1, self.get_allocated_width())
        self.speed.add(when(gesture), dx)
        at = self.origin - (dx - self.start) / width
        last = len(self.screens) - 1
        if at < 0 or at > last:                  # past the end it gives a little
            over = at if at < 0 else at - last
            at = (0 if at < 0 else last) + over * .35
        self.move_to(at)

    def hold_pictures(self):
        if not self.moving:
            self.moving = True
            self._rows_again()                  # the cells go from the window, the pictures come under it: one frame
        for i in (int(self.at), int(self.at) + 1, int(self.at) - 1):
            self.picture(i)

    def _end(self, gesture, *_a):
        if not self.sideways:
            return
        width = max(1, self.get_allocated_width())
        speed = self.speed.value(when(gesture)) / width
        aim = round(self.at - speed * .15)
        aim = max(round(self.origin) - 1, min(round(self.origin) + 1, aim))
        self.settle(aim, -speed)

    def move_to(self, at):
        self.at = at
        if not self.lay():
            self._rows_again()
        self.home.paging()

    def _rows_again(self):
        top, bottom = self.span()
        area = self.get_allocation()
        self.queue_draw_area(area.x, area.y + top, area.width, bottom - top)

    def settle(self, screen, speed=0.0):
        """Glide on to SCREEN with the finger's speed; at once with reduced motion."""
        screen = max(0, min(len(self.screens) - 1, int(screen)))
        spring = curves.Spring(self.at, speed, screen, 0.34)

        def rest():
            self._stop = None
            self.at, self.moving = float(screen), False
            self.slides.hide()
            GLib.timeout_add_seconds(3, self._let_pictures_go)
            self.queue_allocate()
            self._rows_again()
            self.home.paging()
        if metrics.reduced_motion() or not self.get_mapped() or abs(self.at - screen) < .002:
            rest()
            return
        if not self.moving:
            self.hold_pictures()
        began = [None]
        # there when it is less than half of one of the screen's pixels away: more was seen as a step at the end
        still = .5 / max(1, self.get_allocated_width() * self.get_scale_factor())

        def tick(_w, clock):
            now = clock.get_frame_time() / 1e6
            if began[0] is None:
                began[0] = now
            t = now - began[0]
            at = spring.position(t)
            if (t > .08 and abs(at - screen) < still) or t > .9:
                rest()
                return False
            self.move_to(at)
            return True
        handle = self.add_tick_callback(tick)
        self._stop = lambda: self.remove_tick_callback(handle)

    def _let_pictures_go(self):
        if not self.moving:
            self.forget()
        return False

    def cell_at(self, x, y):
        i = int(round(self.at))
        for cell in (self.screens[i] if i < len(self.screens) else []):
            a, own = cell.get_allocation(), self.get_allocation()
            if a.x <= x + own.x < a.x + a.width and a.y <= y + own.y < a.y + a.height:
                return cell
        return None


class Paper(Surface):
    """The wallpaper alone, under Home."""

    def __init__(self, shell):
        super().__init__(shell, "kite-paper", layer=Layer.BACKGROUND, frame=False)
        look.backdrop().follow(self)

    def ground(self, cr):
        cr.set_source_surface(look.backdrop().sharp(self.get_scale_factor(), keep=False), 0, 0)
        cr.get_source().set_filter(cairo.FILTER_NEAREST)
        cr.paint()


class Home(Surface):
    def __init__(self, shell):
        super().__init__(shell, "kite-home", "home", layer=Layer.BOTTOM, keys=True)
        self.apps = shell.apps
        self.layout = arrange.load()
        fresh = self.layout is None
        self.layout = arrange.sync(self.layout or arrange.first(set(self.apps.all)), set(self.apps.all))
        if fresh:
            self._save()
        self.editing = False
        self.carrying = None                    # {"item", "cell", "x", "y", "dx", "dy", "from"}
        self.counts, self.open_ids = {}, set()
        self.said = []
        self._folder_sheet = None
        self._minute = 0
        base = self.kite_phone.base
        self.fixed = Gtk.Overlay()
        base.pack_start(self.fixed, True, True, 0)
        self.pages = Pages(self)
        self.fixed.add(self.pages.ground)
        self.head = Head(self)
        self.head.set_halign(Gtk.Align.START)
        self.head.set_valign(Gtk.Align.START)
        self.fixed.add_overlay(self.head)
        self.dock = Gtk.Box()                   # the group of icons, in the middle of the glass
        self.dock.set_halign(Gtk.Align.CENTER)
        self.dock_glass = Gtk.Box()
        self.dock_glass.set_halign(Gtk.Align.CENTER)
        self.dock_glass.set_valign(Gtk.Align.END)
        self.dock_glass.set_center_widget(self.dock)
        self.dock_glass.connect("draw", self._draw_dock)
        self.fixed.add_overlay(self.dock_glass)
        self.bar = None                         # what editing puts at the foot
        self.over = Gtk.DrawingArea()           # an app under the finger
        self.over.set_no_show_all(True)
        self.over.connect("draw", self._draw_carried)
        self.fixed.add_overlay(self.over)
        self.fixed.set_overlay_pass_through(self.over, True)
        self.fixed.connect("size-allocate", self._sized)
        self.connect("draw", self._draw_dots)

        self.press = Gtk.GestureLongPress.new(self)
        self.press.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        hold.long_press(self.press, self._long_press)
        self.carry = Gtk.GestureDrag.new(self)
        self.carry.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.carry.connect("drag-begin", self._carry_begin)
        self.carry.connect("drag-update", self._carry_update)
        self.carry.connect("drag-end", self._carry_end)
        self.carry.connect("cancel", lambda *_a: self._drop(False))
        self.carry.group(self.press)            # the finger that pressed is the one that carries
        self.grid = None
        self.glance = glance.Glance(self.say)
        look.backdrop().listeners.append(self._new_wallpaper)
        self.apps.listeners.append(self._apps_changed)
        Gtk.Settings.get_default().connect("notify::gtk-xft-dpi", lambda *_a: self._again())
        self.say()
        self.base_box = base
        base.show_all()

    def _new_wallpaper(self):
        self.pages.forget()
        self._inks()
        self.queue_draw()

    def _inks(self):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        if width < 10 or self.grid is None:
            return
        backdrop = look.backdrop()
        self.head_ink = backdrop.ink(0, 36, width * .8, 120)
        # one ink for all names: the glow helps the ones on the other half of the picture
        names = backdrop.ink(0, self.grid.top, width, self.grid.dots_y - self.grid.top)
        for screen in self.pages.screens:
            for cell in screen:
                cell.dark_ink = names
        self.dots_ink = backdrop.ink(width * .4, self.grid.dots_y, width * .2, 20)
        self.head.queue_draw()

    # -- the date, the weather, what is next
    def say(self):
        now = datetime.datetime.now()
        lines = [("date", {"text": glance.date_text(now), "icon": "", "app": ""})] + self.glance.lines()
        if lines != self.said:
            self.said = lines
            self.head.set_lines(lines)
        return False

    # -- the cells
    def _sized(self, _w, area):
        size = (area.width, area.height)
        if self.grid is None or (self.grid.width, self.grid.height) != size:
            GLib.idle_add(self._again, priority=GLib.PRIORITY_HIGH_IDLE)

    def _again(self):
        width, height = self.fixed.get_allocated_width(), self.fixed.get_allocated_height()
        if width < 50:
            return False
        top, right, bottom, left = self.get_insets()
        cell = 8 + 64 + 8 + cells.name_height()
        self.grid = arrange.Grid(width, height, top, bottom, cell, left=left, right=right)
        self.pages.grid = self.grid
        self.head.set_margin_top(top + (16 if not self.grid.land else 6))
        self.head.set_margin_start(16 + left)
        self.head.set_visible(not self.grid.land)
        self.dock_glass.set_margin_bottom(bottom + self.grid.DOCK_GAP)
        self.dock_glass.set_size_request(self.grid.dock_w, self.grid.DOCK_H)
        self.dock.set_spacing(self.grid.DOCK_ICON + self.grid.dock_gap - self.grid.dock_cell)
        self.fill()
        return False

    def fill(self):
        """Cells for the layout as it is; the ones that stay are kept."""
        if self.grid is None:
            return
        old = {c.item: c for s in self.pages.screens for c in s}
        screens = []
        self.flowed = arrange.flow(self.layout["pages"], self.grid.capacity)
        for _page, _start, items in self.flowed:
            screens.append([self._cell(old, item) for item in items])
        self.pages.fill(screens)
        for child in self.dock.get_children():
            child.destroy()
        start = StartButton(self.apps)
        start.set_size_request(self.grid.dock_cell, -1)
        start.connect("clicked", lambda *_a: self.shell.start.bring())
        self.dock.pack_start(start, False, False, 0)
        for item in self.layout["dock"]:
            cell = self._make(item, "dock")
            cell.set_size_request(self.grid.dock_cell, -1)
            self.dock.pack_start(cell, False, False, 0)
        self.dock.show_all()
        self._inks()
        self._marks()
        self.tell_places()
        self.queue_draw()

    def _cell(self, old, item):
        cell = old.get(item)
        if arrange.is_folder(item):
            folder = self.layout["folders"][item[len(arrange.FOLDER):]]
            if cell is None or cell.members != folder["apps"] or cell.label != folder["name"]:
                cell = self._make(item, "tile", folder["name"], folder["apps"])
        elif cell is None or cell.label != self.apps.all[item].name:
            cell = self._make(item, "tile")
        cell.spot = None
        cell.lifted = self.carrying is not None and self.carrying["item"] == item
        return cell

    def _make(self, item, kind, name=None, members=None):
        cell = cells.Cell(self.apps, item, name or self.apps.all[item].name, kind, members)
        cell.spot = None
        cell.connect("clicked", self._tapped)
        cell.get_accessible().set_description("Hold for more")
        return cell

    def _all_cells(self):
        for screen in self.pages.screens:
            yield from screen
        for child in self.dock.get_children():
            if isinstance(child, cells.Cell):
                yield child

    def _marks(self):
        """Badges, what is open, and the remove signs while editing."""
        for cell in self._all_cells():
            if cell.members is not None:
                cell.set_count(sum(self.counts.get(a, 0) for a in cell.members))
            else:
                cell.set_count(self.counts.get(cell.item, 0))
                cell.set_open(cell.item in self.open_ids)
            wanted = self.editing and cell.members is None and cell.kind == "tile"
            if cell.removable != wanted:
                cell.removable = wanted
                cell.queue_draw()
        self.pages.forget()

    def set_counts(self, counts):
        if counts != self.counts:
            self.counts = counts
            self._marks()

    def set_open(self, ids):
        if ids != self.open_ids:
            self.open_ids = ids
            self._marks()

    def _apps_changed(self):
        self.layout = arrange.sync(self.layout, set(self.apps.all))
        self._save()
        self.fill()

    def change(self, layout, undo=None):
        if layout is self.layout:
            return
        before, self.layout = self.layout, layout
        self._save()
        self.fill()
        if undo:
            self.kite_phone.snack(undo, undo=lambda: self.change(before))

    # Written a moment later and off the main loop: the flash may take a tenth
    # of a second, and a finger may be on its way already.
    _save_due, _saving = 0, None

    def _save(self):
        if not self._save_due:
            self._save_due = GLib.timeout_add(400, self._save_now)

    def _save_now(self):
        if self._saving is not None and self._saving.is_alive():
            return True                         # one after the other
        import threading
        self._save_due = 0
        self._saving = threading.Thread(target=self._write, args=(self.layout,), name="home-json", daemon=True)
        self._saving.start()
        return False

    @staticmethod
    def _write(layout):
        try:
            arrange.save(layout)
        except OSError as e:
            log("home.json: %s" % e)

    def flush(self):
        """The shell ends: what waits is written now."""
        if self._saving is not None:
            self._saving.join(3)
        if self._save_due:
            GLib.source_remove(self._save_due)
            self._save_due = 0
            self._write(self.layout)

    def tell_places(self):
        """The compositor needs to know where an app goes when it closes."""
        if self.grid is None:
            return
        places = {}
        i = int(round(self.pages.at))
        shown = self.pages.screens[i] if i < len(self.pages.screens) else []
        for place, cell in enumerate(shown):
            x, y, w, _h = self.grid.rect(place, len(shown))
            rect = (x + (w - 64) / 2, y + 8, 64, 64)
            for item in (cell.members or [cell.item]):
                app = self.apps.all.get(item)
                if app:
                    places[app.key] = rect
        for cell in self.dock.get_children():
            if isinstance(cell, cells.Cell) and cell.get_mapped() and cell.item in self.apps.all:
                places[self.apps.all[cell.item].key] = cell.on_screen()
        self.shell.mover.icons(places)

    # -- dots and dock
    def paging(self):
        if self.grid is not None:
            wide = 16 * len(self.pages.screens) + 16
            self.queue_draw_area((self.get_allocated_width() - wide) // 2, int(self.grid.dots_y) + 12, wide, 16)
        if not self.pages.moving:
            self.tell_places()

    def _draw_dots(self, _w, cr):
        count = len(self.pages.screens)
        if self.grid is None or count < 2 or self.editing:
            return False
        middle, y = self.get_allocated_width() / 2.0, self.grid.dots_y + 16
        ink = look.INK if getattr(self, "dots_ink", True) else look.PAPER
        for i in range(count):
            near = max(0.0, 1.0 - abs(i - self.pages.at))
            look.rounded(cr, middle + (i - (count - 1) / 2.0) * 16 - 4, y, 8, 8, 4)
            cr.set_source_rgba(*ink, .35 + .65 * near)
            cr.fill()
        return False

    def _draw_dock(self, box, cr):
        w, h = box.get_allocated_width(), box.get_allocated_height()
        at = box.translate_coordinates(self, 0, 0) or (0, 0)
        look.glass(cr, "dock", 0, 0, w, h, 24, at)
        return False

    # -- a tap
    def _tapped(self, cell):
        if self.carrying is not None:
            return
        if self.editing:
            event = Gtk.get_current_event()
            spot = event.get_coords() if event is not None else (False, 0, 0)
            x = cell.icon_rect()[0]
            if cell.removable and spot[0] and spot[1] < x + 20 and spot[2] < 30:
                self.change(arrange.remove(self.layout, cell.item), "Removed from Home. It is still in Start.")
            else:
                self.menu(cell.item)
        elif cell.members is not None:
            self.open_folder(cell.item)
        else:
            self.shell.launch(cell.item, cell.on_screen())

    def open_folder(self, item):
        key = item[len(arrange.FOLDER):]
        folder = self.layout["folders"].get(key)
        if folder is None:
            return
        grid = CellGrid(4)
        sheet = km.Sheet(self, folder["name"], on_closed=lambda _r: setattr(self, "_folder_sheet", None))
        for app in folder["apps"]:
            cell = self._make(app, "plain")
            cell.set_count(self.counts.get(app, 0))
            cell.connect("clicked", lambda *_a: sheet.close())
            km.on_long_press(cell, lambda a=app: (sheet.close(), GLib.idle_add(lambda: self.menu(a) and False)))
            grid.put(cell)
        grid.set_margin_start(4)
        grid.set_margin_end(4)
        sheet.add(grid)
        rename = km.TextButton("Rename", lambda: (sheet.close(), GLib.idle_add(lambda: self.rename(item) and False)),
                               "main")
        rename.set_halign(Gtk.Align.CENTER)
        sheet.add(rename)
        self._folder_sheet = sheet.open()

    def rename(self, item):
        folder = self.layout["folders"].get(item[len(arrange.FOLDER):])
        if folder:
            name = km.ask_text(self, "Name of the folder", value=folder["name"], ok="Rename")
            if name:
                self.change(arrange.rename(self.layout, item, name))

    # -- the sheet of an app
    def menu(self, item):
        app = self.apps.all.get(item)
        spot = arrange.where(self.layout, item)
        items = []
        if app is not None:
            for action, words in app.actions()[:4]:
                items.append(("go-next-symbolic", words, lambda a=action: self.shell.launch(item, None, a)))
            items.append(("dialog-information-symbolic", "App info", lambda: self.shell.app_info(item)))
        if spot and spot[0] == "page":
            shift = [("go-previous-symbolic", "Move back", -1), ("go-next-symbolic", "Move forward", 1)]
            for icon, words, step in shift:
                if arrange.stepped(self.layout, item, step) is not self.layout:
                    items.append((icon, words, lambda s=step: self.change(arrange.stepped(self.layout, item, s))))
            if app is not None:
                items.append(("folder-symbolic", "Put into a folder", lambda: self.choose_folder(item)))
        if spot and spot[0] == "folder":
            items.append(("go-up-symbolic", "Take out of the folder",
                          lambda: self.change(arrange.out_of_folder(self.layout, item))))
        if arrange.is_folder(item):
            items.append(("document-edit-symbolic", "Rename", lambda: self.rename(item)))
        if spot and spot[0] != "dock" and app is not None:
            items.append(("view-pin-symbolic", "Put into the dock",
                          lambda: self.change(arrange.to_dock(self.layout, item, arrange.DOCK), "Moved to the dock")))
        if not self.editing:
            items.append(("view-app-grid-symbolic", "Edit Home", self.edit))
        items.append(("list-remove-symbolic", "Remove from Home",
                      lambda: self.change(arrange.remove(self.layout, item), "Removed from Home. It is still in Start.")))
        title = app.name if app else self.layout["folders"][item[len(arrange.FOLDER):]]["name"]
        km.ActionSheet(self, title, items).open()

    def choose_folder(self, item):
        folders = [(arrange.FOLDER + k, f["name"]) for k, f in self.layout["folders"].items() if len(f["apps"]) < arrange.FOLDER_MAX]
        page = self.layout["pages"][arrange.where(self.layout, item)[1]]
        near = [(i, "New folder with %s" % self.apps.all[i].name) for i in page if i != item and i in self.apps.all]
        km.choose(self, "Put into a folder", folders + near[:8], None,
                  lambda target: self.change(arrange.into(self.layout, item, target)))

    # -- editing
    def edit(self):
        if self.editing:
            return
        self.editing = True
        self.dock_glass.hide()
        bar = self.bar = Gtk.Box(spacing=12, homogeneous=True)
        bar.set_halign(Gtk.Align.CENTER)
        bar.set_size_request(self.grid.dock_w, -1)      # two halves, from margin to margin
        bar.set_valign(Gtk.Align.END)
        bar.get_style_context().add_class("ms-edit-bar")
        paper = km.BigButton("Wallpaper", self.shell.choose_wallpaper, "preferences-desktop-wallpaper-symbolic", "plain")
        paper.get_style_context().add_class("ms-on-wallpaper")
        done = km.BigButton("Done", self.done)
        bar.pack_start(paper, True, True, 0)
        bar.pack_start(done, True, True, 0)
        bar.set_margin_bottom(self.get_insets()[2] + self.grid.DOCK_GAP + 8)
        self.fixed.add_overlay(bar)
        bar.show_all()
        self._marks()
        self.kite_phone.back_changed()
        self.queue_draw()

    def deeper(self):
        return self.editing

    def done(self):
        if not self.editing:
            return
        self.editing = False
        self.bar.destroy()
        self.bar = None
        self.dock_glass.show()
        self.kite_phone.back_changed()
        self.layout = arrange.tidy(self.layout)
        self._save()
        self.fill()

    def back(self):
        if self.editing:
            self.done()
            return True
        return True                             # Home is as far back as it goes

    def put_away(self):
        """Home stays; what is open in it closes."""
        for sheet in list(self.kite_phone.sheets):
            sheet.dismissed("back")
        self.done()

    # -- picking an app up
    def _long_press(self, x, y):
        if self.kite_phone.sheets or self.carrying:
            return
        cell = self.pages.cell_at(x, y)
        dock = next((c for c in self.dock.get_children() if isinstance(c, cells.Cell) and self.dock_glass.get_visible() and
                     _holds(c, self, x, y)), None)
        found = cell or dock
        if found is None and (self.bar is not None or _holds(self.dock_glass, self, x, y)):
            return
        haptic("long-press")
        claim(self.press)
        if found is None:
            self.edit()
            return
        self.picked = found
        at = found.translate_coordinates(self, 0, 0)
        self.carry_from = (x, y, x - at[0], y - at[1])
        self.wait_for_lift = True

    wait_for_lift = False

    def _carry_begin(self, _gesture, _x, _y):
        self.wait_for_lift = False
        self.picked = None

    def _carry_update(self, gesture, dx, dy):
        if self.carrying is None:
            if not self.wait_for_lift or max(abs(dx), abs(dy)) < metrics.SLOP or self.picked is None:
                return
            claim(gesture)
            self._pick_up()
        _ok, x, y = gesture.get_start_point()
        self._carry_to(x + dx, y + dy)

    def _carry_end(self, _gesture, *_a):
        if self.carrying is not None:
            self._drop(True)
        elif self.wait_for_lift and self.picked is not None:
            item, self.picked, self.wait_for_lift = self.picked.item, None, False
            self.menu(item)

    def _pick_up(self):
        cell = self.picked
        self.wait_for_lift = False
        self.edit()
        x, y, dx, dy = self.carry_from
        scale = self.get_scale_factor()
        width, height = cell.get_allocated_width(), cell.get_allocated_height()
        picture = cairo.ImageSurface(cairo.FORMAT_ARGB32, width * scale, height * scale)
        picture.set_device_scale(scale, scale)
        lifted = self._make(cell.item, "tile", cell.label, cell.members)
        lifted.dark_ink = cell.dark_ink
        lifted.home = cell.home or (0, 0)
        lifted.set_parent(self.pages)
        area = Gdk.Rectangle()
        area.x, area.y, area.width, area.height = -500, 0, width, height
        lifted.size_allocate(area)
        lifted.do_draw(cairo.Context(picture))
        lifted.unparent()
        self.carrying = {"item": cell.item, "picture": picture, "x": x, "y": y, "dx": dx, "dy": dy, "before": self.layout,
                         "aim": None, "timer": 0, "target": None}
        cell.lifted = True
        self.over.show()
        self.queue_draw()

    def _carry_to(self, x, y):
        held = self.carrying
        held["x"], held["y"] = x, y
        self.over.queue_draw()
        i = int(round(self.pages.at))
        width = self.get_allocated_width()
        if x < EDGE or x > width - EDGE:
            self._aim(("edge", -1 if x < EDGE else 1), HOLD_EDGE_MS)
            return
        if y > self.grid.dock_y - 10 and not arrange.is_folder(held["item"]):
            self._aim(("dock", self.grid.dock_place(x)), 0)
            return
        shown = self.pages.screens[i] if i < len(self.pages.screens) else []
        place, near = self.grid.place_at(x, y - held["dy"] + 36, len(shown))
        over = shown[place] if place < len(shown) else None
        if over is not None and over.item != held["item"] and near > .45 and not arrange.is_folder(held["item"]):
            self._aim(("into", over.item), HOLD_FOLDER_MS)
            return
        self._aim(("place", i, place), 0)

    def _aim(self, aim, wait):
        held = self.carrying
        if aim == held["aim"]:
            return
        held["aim"], held["target"] = aim, None
        self._light(None)
        if held["timer"]:
            GLib.source_remove(held["timer"])
            held["timer"] = 0
        if wait:
            held["timer"] = GLib.timeout_add(wait, self._aimed, aim)
        else:
            self._aimed(aim)

    def _light(self, item):
        for cell in self._all_cells():
            if cell.aimed != (cell.item == item):
                cell.aimed = cell.item == item
                cell.queue_draw()

    def _aimed(self, aim):
        held = self.carrying
        if held is None:
            return False
        held["timer"], held["target"] = 0, aim
        kind = aim[0]
        if kind == "edge":
            haptic("tick")
            i = int(round(self.pages.at)) + aim[1]
            if i >= len(self.pages.screens) and self.pages.screens and len(self.pages.screens[-1]) > 1:
                self.layout = arrange.move(self.layout, held["item"], len(self.layout["pages"]), 0, keep_pages=True)
                self.fill()
            self.pages.settle(i)
            held["aim"] = None
        elif kind == "into":
            haptic("tick")
            self._light(aim[1])
        elif kind == "place":
            page, start, items = self.flowed[min(aim[1], len(self.flowed) - 1)]
            if held["item"] in items and items.index(held["item"]) == min(aim[2], len(items) - 1):
                return False
            self.layout = arrange.move(self.layout, held["item"], page, start + aim[2], keep_pages=True)
            self._glide()
        return False

    def _glide(self):
        """The neighbours slide to their new places: 200 ms, small."""
        i = int(round(self.pages.at))
        before = {c.item: self.grid.rect(p, len(s)) for s in self.pages.screens[i:i + 1] for p, c in enumerate(s)}
        self.fill()
        screen = self.pages.screens[i] if i < len(self.pages.screens) else []
        goals = {c.item: self.grid.rect(p, len(screen)) for p, c in enumerate(screen)}

        def step(t):
            for cell in screen:
                a, b = before.get(cell.item), goals[cell.item]
                cell.spot = tuple(p + (q - p) * t for p, q in zip(a, b)) if a and t < 1 else None
            self.pages.queue_allocate()
            self.pages.queue_draw()
        metrics.animate(self.pages, 200, step)

    def _drop(self, done):
        held, self.carrying = self.carrying, None
        self.wait_for_lift, self.picked = False, None
        if held is None:
            return
        if held["timer"]:
            GLib.source_remove(held["timer"])
        self.over.hide()
        self._light(None)
        target = held["target"]
        if not done:
            self.layout = held["before"]
        elif target and target[0] == "into":
            self.layout = arrange.into(self.layout, held["item"], target[1])
        elif target and target[0] == "dock":
            self.layout = arrange.to_dock(self.layout, held["item"], target[1])
        self.layout = arrange.sync(self.layout, set(self.apps.all))     # tidy, and an app may have gone meanwhile
        haptic("tick")
        self._save()
        self.fill()

    def _draw_carried(self, _w, cr):
        held = self.carrying
        if held is None:
            return False
        cr.translate(held["x"] - held["dx"], held["y"] - held["dy"] - 6)
        cr.set_source_surface(held["picture"], 0, 0)
        cr.paint_with_alpha(.94)
        return False


def _holds(widget, top, x, y):
    at = widget.translate_coordinates(top, 0, 0)
    return at is not None and at[0] <= x < at[0] + widget.get_allocated_width() and \
        at[1] <= y < at[1] + widget.get_allocated_height()


class Head(Gtk.Button):
    """The date, the weather, the next event, over the apps: 8 between the
    lines. One target; a tap opens the app of the line it meant."""
    ICON, GAP = 20, 8

    def __init__(self, home):
        super().__init__()
        self.home, self.lines = home, []
        self.get_style_context().add_class("ms-cell")
        self.connect("clicked", self._open)

    def set_lines(self, lines):
        self.lines = [(kind, line, self.home.apps.by_key(line["app"]) or
                       (self.home.apps.by_key("kite-clock") if kind == "date" else None)) for kind, line in lines]
        self.get_accessible().set_name(", ".join(line["text"] for _k, line, _a in self.lines))
        self.queue_resize()

    def rows(self):
        """[(layout, icon app, height)], as wide as the page between its margins."""
        width = max(100, (self.home.get_allocated_width() or 360) - 32)
        out = []
        for kind, line, app in self.lines:
            size, weight = (18, look.BOLD) if kind == "date" else (14, Pango.Weight.MEDIUM)
            shown = app if line["icon"] else None
            # a long line at a large text size shrinks a little instead of ending in dots
            scale = look.text_scale()
            layout = look.layout_of(self, line["text"], size, weight)
            wide = layout.get_pixel_size()[0]
            room = width - (28 if shown else 0)
            if wide > room:
                layout = look.layout_of(self, line["text"], size, weight, room, max(1.0, scale * room / wide - .01))
            out.append((layout, shown, max(self.ICON if shown else 0, layout.get_pixel_size()[1])))
        return out

    def do_get_preferred_width(self):
        width = max([r[0].get_pixel_size()[0] + (28 if r[1] else 0) for r in self.rows()] or [48])
        return max(64, width), max(64, width)

    def do_get_preferred_height(self):
        rows = self.rows()
        height = max(64, sum(r[2] for r in rows) + self.GAP * max(0, len(rows) - 1))
        return height, height

    def do_draw(self, cr):
        y = 0
        for layout, app, height in self.rows():
            if app is not None:
                cr.set_source_surface(self.home.apps.icon(app.id, self.ICON, self.get_scale_factor()), 0,
                                      y + (height - self.ICON) // 2)
                cr.paint()
            look.words_on_picture(cr, layout, 28 if app else 0, y + (height - layout.get_pixel_size()[1]) / 2.0,
                                  getattr(self.home, "head_ink", True))
            y += height + self.GAP
        return False

    def _open(self, *_a):
        event = Gtk.get_current_event()
        spot = event.get_coords() if event is not None else (False, 0, 0)
        y, at = 0, 0
        for i, (_layout, _app, height) in enumerate(self.rows()):
            if spot[0] and spot[2] >= y:
                at = i
            y += height + self.GAP
        app = self.lines[at][2] if self.lines else None
        if app is not None:
            self.home.shell.launch(app.id, None)


class StartButton(Gtk.Button):
    """KiteOS's Start sign: the first of the dock's five."""
    NAMES = ("kite-launcher", "kite-start", "view-app-grid-symbolic")

    def __init__(self, apps):
        super().__init__()
        self.apps = apps
        self.get_style_context().add_class("ms-cell")
        self.set_focus_on_click(False)
        self.get_accessible().set_name("Start, all apps")
        theme = Gtk.IconTheme.get_default()
        self.sign = next((n for n in self.NAMES if theme.has_icon(n)), self.NAMES[0])

    def do_get_preferred_height(self):
        return 72, 72

    def do_draw(self, cr):
        x, y = (self.get_allocated_width() - 40) / 2.0, 16
        if self.get_state_flags() & Gtk.StateFlags.ACTIVE:
            look.rounded(cr, x - 8, y - 8, 56, 56, 16)
            cr.set_source_rgba(*(look.PAPER if look.dark() else look.INK), .08)
            cr.fill()
        cr.set_source_surface(self.apps.even(self.sign, 40, self.get_scale_factor()), x, y)
        cr.paint()
        if self.has_visible_focus():
            look.rounded(cr, x - 6, y - 6, 52, 52, 16)
            Gdk.cairo_set_source_rgba(cr, cells.accent(self))
            cr.set_line_width(2)
            cr.stroke()
        return False


class CellGrid(Gtk.Grid):
    """Cells in COLUMNS of one width: put it 4 from the screen's sides and its
    four columns are Home's (arrange.Grid)."""

    def __init__(self, columns=4):
        super().__init__(column_homogeneous=True, row_spacing=8)
        self.columns, self.count = columns, 0
        self.set_hexpand(True)
        self.kite_bleeds = True                 # in a sheet: its names may stand over the margin of 16
        for column in range(columns):           # one app stands where the first of four would
            room = Gtk.Box()
            room.set_hexpand(True)
            self.attach(room, column, 1000, 1, 1)

    def put(self, cell):
        self.put_at(cell, self.count)
        self.count += 1

    def put_at(self, cell, place):
        """CELL as the PLACEth, from another place perhaps."""
        column, row = place % self.columns, place // self.columns
        if cell.get_parent() is None:
            cell.set_hexpand(True)
            self.attach(cell, column, row, 1, 1)
        elif self.child_get_property(cell, "left-attach") != column or self.child_get_property(cell, "top-attach") != row:
            self.child_set_property(cell, "left-attach", column)
            self.child_set_property(cell, "top-attach", row)
