"""The pages of a notebook as pictures that the compositor moves, while a finger
scrolls or two zoom.

GTK draws with the processor: each step of a scroll painted the whole window, 20 ms
on a laptop and three times that on a phone. The canvas keeps each page as a picture
already; here that picture is in memory the compositor reads as well (Sheet), and
moving, cutting and scaling it is a message with a few numbers (photo.Layer).

    at rest     the window has the pages, painted from the same pictures: writing,
                lasso and typing are drawn there as ever, nothing lies between a
                finger and its line
    moving      the window is clear where the canvas is, but for what lies over a page
                (what is chosen, the box one types in); the pages are under it
    again still first the sharp picture for the new size, drawn on another thread, then
                the window has the pages again

A page that is not drawn yet is drawn small first, on another thread, and sharp as soon
as there is time; the three before and after what is in sight are there small already,
the nearest one sharp. Only who throws a long notebook sees white paper. Memory: PIXELS for all pictures
together, but always for what is in sight; and the pages of a long notebook that were
read are let go again (forget_far).

A page that was zoomed further than one picture can hold has a second one of what is in
sight (Near), drawn on another thread too: people zoom in to write.

Without the compositor's part (photo.Layer.usable) all is as on a laptop.
"""
import math

import cairo
import kiteui
from gi.repository import GLib, Gtk

from kitemobile import strips
from kitenotes import canvas, edit, model, render

from . import photo, under

EDGE = 3                        # px of ground round a page in its picture: surfaces stand on whole px, a page does not
SOFT = 0.08                     # the soft edge of the paper, as canvas._draw has it at rest
PIXELS = 9_000_000              # in all pictures together: 36 MB
SLACK = 2_000_000               # and for the small ones around them
SMALL = 3                       # a page that is needed at once is drawn at a third of its size first
AHEAD = 3                       # so many pages before and after those in sight are there small
COOL = 5                        # s after the last finger the compositor lets go of its copies
LONGEST_WAIT = 1500             # ms for the sharp picture; then the window draws it itself
READ = 9                        # pages of a notebook that stay read


class Sheet(under.Pixels):
    """A page's picture. It is gone when nobody has it any more, not when the
    compositor's copy goes."""

    def close(self):
        pass

    def __del__(self):
        under.Pixels.close(self)


class Near:
    """What is in sight of a page that is too large for one picture, and a bit round it."""

    def __init__(self, scale, version, box, surface):
        self.scale, self.version, self.box, self.surface = scale, version, box, surface


class Canvas(canvas.Canvas):
    def __init__(self, *args, **how):
        self.gliding = False            # the pages are under the window
        self.stop = None                # ends a throw
        self.layer = None               # photo.Layer
        self.given = {}                 # page id -> (surface, count of changes, Sheet, its scale) as the compositor has it
        self.sheets = []                # (surface, Sheet) of the pictures in the cache
        self.fresh = {}                 # id(surface) -> the same, for what is being drawn
        self.near = {}                  # page id -> Near
        self.near_due = set()
        self.drawing = False            # a page is being drawn on another thread
        self.failed = set()             # (page id, version) that cannot be drawn
        self.over = self.hole = None
        self.step_due = self.cool = self.waiting = 0
        self.ground = (0.95, 0.95, 0.95)
        super().__init__(*args, **how)
        self.area.connect("unmap", lambda *_: self._let_go())

    # -- pictures
    def _usable(self):
        if self.layer is None:
            self.layer = photo.Layer(self.area)
        return self.layer.usable

    def _colour(self):
        """The canvas's own colour, as it is now (light, dark)."""
        dot = cairo.ImageSurface(cairo.FORMAT_RGB24, 1, 1)
        Gtk.render_background(self.area.get_style_context(), cairo.Context(dot), -8, -8, 16, 16)
        dot.flush()
        blue, green, red = bytes(dot.get_data()[:3])
        return red / 255.0, green / 255.0, blue / 255.0

    def _new_picture(self, w_mm, h_mm, scale, factor):
        if not self._usable():
            return super()._new_picture(w_mm, h_mm, scale, factor)
        w, h = w_mm * scale, h_mm * scale
        sheet = Sheet(int(math.ceil(w * factor)) + 2 * EDGE * factor, int(math.ceil(h * factor)) + 2 * EDGE * factor)
        surface = sheet.surface()
        surface.set_device_scale(factor, factor)
        surface.set_device_offset(EDGE * factor, EDGE * factor)
        cr = cairo.Context(surface)
        cr.set_source_rgb(*self.ground)
        cr.paint()
        cr.set_source_rgba(0, 0, 0, SOFT)
        cr.rectangle(-1, -1, w + 2, h + 3)
        cr.fill()
        self.fresh[id(surface)] = (surface, sheet)      # nobody's yet: it may be made on another thread
        return surface

    def _keep_picture(self, pid, scale, version, surface):
        super()._keep_picture(pid, scale, version, surface)
        self._make_room()
        held, made = {id(entry[2]) for entry in self.cache.values()}, self.fresh.pop(id(surface), None)
        self.sheets = [pair for pair in self.sheets + ([made] if made else []) if id(pair[0]) in held]

    def _too_many(self):
        """(_keep_picture asks:) no; _make_room() knows better which."""
        return False

    def _make_room(self):
        """When there are more than PIXELS: the pages furthest away go, then the large pictures that are not in sight.
        Never what _needed() would ask for again at once: that would go round and round."""
        seen = [self._page_index(pid) for pid, *_rest in self._in_sight()] or [self._page_index(self.current)]
        first, last = min(seen), max(seen)

        def away(pid):
            index = self._page_index(pid)
            return max(first - index, index - last, 0)

        def total():
            return sum(size_of(entry[2]) for entry in self.cache.values())
        for pid in sorted(self.cache, key=away, reverse=True):
            if total() <= PIXELS or away(pid) <= AHEAD:
                break
            del self.cache[pid]
        for pid in sorted(self.cache, key=away, reverse=True):
            if total() <= PIXELS + SLACK or not away(pid):
                break
            if size_of(self.cache[pid][2]) > SLACK / (2 * AHEAD):
                del self.cache[pid]

    def _in_sight(self):
        """[(page id, x, y, w, h)] in the view, on the screen's own pixels."""
        fine, (_vw, vh) = self.area.get_scale_factor(), self._view_size()
        return [(pid, round(self.page_x(w) * fine) / fine, round((y - self.sy) * fine) / fine, w, h)
                for pid, y, w, h in self.layout if y - self.sy < vh and y - self.sy + h > 0]

    def _wanted(self, w, h):
        """The scale of a page's picture at this zoom, and whether that is all the screen can show."""
        room = w * h * self.area.get_scale_factor() ** 2
        return (self.scale, True) if room <= self.cache_pixels else (self.scale * math.sqrt(self.cache_pixels / room), False)

    def _sheet(self, pid):
        """(surface, Sheet, its scale) of a page as it is now, sharp or not; or None."""
        entry = self.cache.get(pid)
        if entry is None or entry[1] != self._page_version(pid):
            return None
        return next(((s, sheet, entry[0]) for s, sheet in self.sheets if s is entry[2]), None)

    # -- under the window
    def _moved(self):
        if self.gliding:
            self._ask()
        elif self._moving() and self.nb is not None and self.area.get_mapped() and self._usable():
            self.gliding = True
            if self._lay():
                top = self.area.get_toplevel()
                top.kite_gliding = True
                # with whatever the window paints: a word that is laid out anew closes the hole for the compositor
                self.hole = (top, top.connect_after("draw", lambda *_: strips.see_through(self.area)))
                self.area.queue_draw()          # the hole, in the window's next frame
            else:
                self.gliding = False
                super()._moved()
        else:
            super()._moved()

    def _queue_page(self, pid, box=None):
        super()._queue_page(pid, box)
        if self.gliding:                # it looks otherwise: with the next frame, there
            self._ask()

    def _still_soon(self):
        """No finger is there any more."""
        if self.gliding:
            self._mark_moving()

    def _ask(self):
        """The new places with the next frame; several fingers' news make one."""
        if not self.step_due:
            self.step_due = self.area.add_tick_callback(self._step)

    def at_once(self):
        """For what is itself called for each frame: no frame later."""
        if self.step_due:
            self.area.remove_tick_callback(self.step_due)
            self._step()

    def _step(self, *_):
        self.step_due = 0
        if self.gliding:
            self._lay()
        return False

    def warm(self):
        """A finger has landed: the pictures are given to the compositor before they have to move. Nobody sees them there."""
        if not self.gliding and self.nb is not None and self.area.get_mapped() and self._usable():
            self._lay(ahead=True)
        return False

    def _lay(self, ahead=False):
        """Every page in sight in its place. AHEAD: the window still has them, only what is there already."""
        layer, fine, places = self.layer, self.area.get_scale_factor(), []
        if layer.under is None:
            layer.colour = self._look()
            self.given.clear()
            if not layer.attach():
                return False
        self._cool_later()
        missing = False
        for pid, x, y, w, h in self._in_sight():
            found = self._sheet(pid)
            if found is None:
                if ahead:
                    continue
                missing = True
                if pid in self.given and layer.has(pid):        # as it was a moment ago
                    _surface, _count, sheet, scale = self.given[pid]
                    places.append(self._place(pid, sheet, scale, x, y))
                    continue
                key = ("paper", pid)
                if not layer.has(key):
                    layer.put(key, self._blank())
                places.append((key, x, y, w, h))
                continue
            surface, sheet, scale = found
            count, was = self.versions.get(pid, 0), self.given.get(pid)
            if was is None or was[0] is not surface or not layer.has(pid):
                if not layer.put(pid, sheet):
                    return False
                layer.drop(("paper", pid))
            elif was[1] != count:
                layer.changed(pid)
            self.given[pid] = (surface, count, sheet, scale)
            missing = missing or abs(scale / self._wanted(w, h)[0] - 1) > .5
            places.append(self._place(pid, sheet, scale, x, y))
        layer.show(places)
        for key in [k for k in layer.sprites if (k[1] if isinstance(k, tuple) else k) not in self.cache and
                    k not in {place[0] for place in places}]:
            layer.drop(key)
            self.given.pop(key, None)
        if missing and not ahead:
            self._work()
        return True

    def _place(self, pid, sheet, scale, x, y):
        k, fine = self.scale / scale, self.area.get_scale_factor()
        return pid, x - EDGE * k, y - EDGE * k, sheet.width / fine * k, sheet.height / fine * k

    def _look(self):
        """The ground's colour; when it is another one (light has become dark), the edges of the pictures are, too."""
        now = self._colour()
        if now != self.ground:
            self.ground = now
            self.cache.clear()
            self.sheets = []
        return now

    def _blank(self):
        """White paper, for a page that is not drawn yet."""
        dot = under.Pixels(1, 1)
        cr = cairo.Context(dot.surface())
        cr.set_source_rgb(*render.hex_rgb((self.nb.data.get("paper") or {}).get("colour", "#ffffff"), (1, 1, 1)))
        cr.paint()
        cr.get_target().flush()
        return dot

    def _draw(self, area, cr):
        if not self.gliding or self.nb is None:
            if self.nb is not None and self._usable():
                self._look()
            return super()._draw(area, cr)
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)
        for pid, x, y, w, h in self._in_sight():
            cr.save()
            cr.translate(x, y)
            self._draw_overlays(cr, pid, w, h)
            cr.restore()
        return False

    def _after_scroll(self):
        super()._after_scroll()
        if self.gliding:
            now = self._over()
            for box in (self.over, now):
                if box is not None:
                    self.area.queue_draw_area(*box)
            self.over = now

    def _over(self):
        """Where the window has something that goes along with a page: what is chosen, the box one types in; or None."""
        if self.editing and self.editor:
            x, y = self.editor.get_margin_start(), self.editor.get_margin_top()
            w, h = self.editor.get_size_request()
        elif self.selection and self.page_rect(self.selection["page"]):
            box = edit.bounds(self._selected_items())
            if not box:
                return None
            x, y = self.to_view(self.selection["page"], *box[:2])
            w, h = ((box[n + 2] - box[n]) * self.scale / model.UNIT for n in (0, 1))
        else:
            return None
        return int(x) - 12, int(y) - 12, int(w) + 28, int(h) + 28

    # -- still again
    def _still(self):
        if not self._usable() or self.nb is None:
            super()._still()
        elif not self.gliding:
            self._sharpen()             # (a wheel, a page asked for by name)
            super()._still()
        elif not self.touches and self.stop is None:
            self._rest_when_sharp()
        else:                           # a finger is still there: sharp under it
            self._sharpen()

    def _sharpen(self):
        """Is what is in sight as sharp as it gets? What is missing is drawn."""
        done = True
        for pid, _x, _y, w, h in self._in_sight():
            want, whole = self._wanted(w, h)
            found = self._sheet(pid)
            if found is None or abs(found[2] - want) > 1e-6:
                done = done and (pid, self._page_version(pid)) in self.failed
            if not whole and not self._near_ready(pid):
                self._near_later(pid)
                done = False
        self._work()
        return done

    # -- drawn aside: one page at a time, what is needed most
    def _render_later(self, *_what):
        self._work()

    def _work(self):
        if self.drawing or self.nb is None or not self.area.get_mapped() or not self._usable():
            return
        job = self._needed()
        if job is None:
            return
        pid, scale = job
        self.drawing = True
        nb, version, fine, skip = self.nb, self._page_version(pid), self.area.get_scale_factor(), self._skip_ids(pid)
        known = nb.pages.get(pid)
        if known is not None:                   # as it is now: edits replace the list, they never change it
            known = dict(known, items=list(known.get("items", ())))

        def work():
            seen = model.mark(nb.page_path(pid))
            page = known if known is not None else nb.read_page(pid)
            surface = self._new_picture(*model.page_size_mm(nb.data, page), scale, fine)
            render.draw_page_items(cairo.Context(surface), nb, pid, page, scale, skip=skip)
            return page, surface, seen

        def done(found):
            self.drawing = False
            if self.nb is nb and pid in nb.page_ids:
                page, surface, seen = found
                if known is None:
                    nb.take(pid, page, seen)
                if self._page_version(pid) == version:
                    self._keep_picture(pid, scale, version, surface)
                    self._picture_came(pid)
            self.fresh.pop(id(found[1]), None)
            self._work()

        def failed(_error):
            self.drawing = False
            self.fresh.clear()
            if self.nb is nb and pid in nb.page_ids:
                if known is None:
                    nb.page(pid)                # it says there what is wrong with it, and is drawn with that
                else:
                    self.failed.add((pid, version))
            self._work()
        kiteui.run_async(work, done, failed)

    def _needed(self):
        """(page id, scale) of the picture to draw next, or None. A page in sight that has none comes first, small: that
        takes a third of the time. Then the sharp ones, then those around."""
        seen = self._in_sight()
        if not seen:
            return None

        def lacks(pid):
            return self._sheet(pid) is None and (pid, self._page_version(pid)) not in self.failed
        for pid, _x, _y, w, h in seen:
            if lacks(pid):
                return pid, self._wanted(w, h)[0] / (SMALL if self._moving() else 1)
        if self.gesture is None:                # (two fingers: the size is another one in a moment)
            for pid, _x, _y, w, h in seen:
                found, want = self._sheet(pid), self._wanted(w, h)[0]
                if found is not None and abs(found[2] - want) > 1e-6 and (pid, self._page_version(pid)) not in self.failed:
                    return pid, want
        ids, sizes = self.nb.page_ids, {pid: (w, h) for pid, _y, w, h in self.layout}
        first, last = self._page_index(seen[0][0]), self._page_index(seen[-1][0])
        fine = self.area.get_scale_factor()
        held = sum(size_of(self.cache[p][2]) for p, *_rest in seen if p in self.cache)
        for step in range(1, AHEAD + 1):
            for index in (last + step, first - step):
                if not 0 <= index < len(ids) or ids[index] not in sizes:
                    continue
                pid, (w, h) = ids[index], sizes[ids[index]]
                want, whole = self._wanted(w, h)
                found = self._sheet(pid)
                if step == 1 and not self.gliding and whole and (found is None or abs(found[2] - want) > 1e-6) and \
                        held + 2 * w * h * fine ** 2 <= PIXELS and (pid, self._page_version(pid)) not in self.failed:
                    return pid, want
                if lacks(pid):
                    return pid, min(want, self._fit_zoom(self.area.get_allocated_width()) * canvas.PPMM) / SMALL
        return None

    def _page_surface(self, cr, pid, w, h, moving=False):
        """At rest. A page without a picture is drawn small at once, and sharp a moment later."""
        entry = self.cache.get(pid)
        if self._usable() and (entry is None or entry[1] != self._page_version(pid)):
            scale = self._wanted(w, h)[0] / SMALL
            surface = self._new_picture(*self.nb.size_mm(pid), scale, self.area.get_scale_factor())
            render.draw_page(cairo.Context(surface), self.nb, pid, scale, skip=self._skip_ids(pid))
            self._keep_picture(pid, scale, self._page_version(pid), surface)
            GLib.idle_add(self._work)
            return surface, scale, True
        return super()._page_surface(cr, pid, w, h, moving)

    def _rest_when_sharp(self):
        if self._sharpen():
            self.rest()
        elif not self.waiting:
            self.waiting = GLib.timeout_add(LONGEST_WAIT, self._waited)

    def _waited(self):
        self.waiting = 0
        if not self.touches and self.stop is None:
            self.rest()
        return False

    def _picture_came(self, pid):
        if not self.gliding:
            super()._picture_came(pid)
            return
        self._ask()
        if not self._moving() and not self.touches and self.stop is None and self._sharpen():
            self.rest()

    def rest(self):
        """The window has the pages again."""
        if self.waiting:
            GLib.source_remove(self.waiting)
            self.waiting = 0
        if not self.gliding:
            return
        self.gliding = False
        if self.hole is not None:
            self.hole[0].kite_gliding = False
            self.hole[0].disconnect(self.hole[1])
            self.hole = None
        strips.solid(self.area)
        self.area.queue_draw()
        self._cool_later()
        GLib.idle_add(self._work)

    def _cool_later(self):
        if self.cool:
            GLib.source_remove(self.cool)
        self.cool = GLib.timeout_add_seconds(COOL, self._cooled)

    def _cooled(self):
        self.cool = 0
        if self.gliding:
            self._cool_later()
        else:
            self._let_go()
        return False

    def _let_go(self):
        """The compositor's copies go: the window has it all."""
        if self.cool:
            GLib.source_remove(self.cool)
            self.cool = 0
        self.rest()
        if self.cool:
            GLib.source_remove(self.cool)
            self.cool = 0
        if self.layer is not None:
            self.layer.detach()
        self.given.clear()

    # -- what is in sight of a page zoomed far in
    def _near_ready(self, pid):
        near = self.near.get(pid)
        return near is not None and near.scale == self.scale and near.version == self._page_version(pid) and \
            holds(near.box, self._seen_of(pid))

    def _seen_of(self, pid):
        """The part of a page that is in sight, in px from its corner."""
        x, y, w, h = self.page_rect(pid)
        vw, vh = self._view_size()
        return max(0, -x), max(0, -y), min(w, vw - x), min(h, vh - y)

    def _near_later(self, pid):
        """Draw what is in sight of a page and a quarter of the view more, on another thread."""
        version, scale, factor, nb = self._page_version(pid), self.scale, self.area.get_scale_factor(), self.nb
        _x, _y, w, h = self.page_rect(pid)
        seen, (vw, vh) = self._seen_of(pid), self._view_size()
        key = (pid, version, scale, seen)
        if key in self.near_due or seen[2] - seen[0] < 1 or seen[3] - seen[1] < 1:
            return
        self.near_due.add(key)
        box = tuple(math.floor(v) for v in (max(0, seen[0] - vw / 4), max(0, seen[1] - vh / 4))) + \
            tuple(math.ceil(v) for v in (min(w, seen[2] + vw / 4), min(h, seen[3] + vh / 4)))
        k = model.UNIT / scale
        page, skip = self._page_near(pid, tuple(v * k for v in box)), self._skip_ids(pid)

        def work():
            surface = cairo.ImageSurface(cairo.FORMAT_RGB24, int((box[2] - box[0]) * factor), int((box[3] - box[1]) * factor))
            surface.set_device_scale(factor, factor)
            surface.set_device_offset(-box[0] * factor, -box[1] * factor)
            render.draw_page_items(cairo.Context(surface), nb, pid, page, scale, skip=skip)
            return surface

        def done(surface):
            self.near_due.discard(key)
            if self.nb is nb and pid in nb.page_ids and scale == self.scale and version == self._page_version(pid):
                self.near = {p: n for p, n in self.near.items() if p in {s[0] for s in self._in_sight()}}
                self.near[pid] = Near(scale, version, box, surface)
                self._picture_came(pid)

        def failed(_error):
            self.near_due.discard(key)
        kiteui.run_async(work, done, failed)

    def _draw_near(self, cr, pid, skip):
        if self._near_ready(pid):
            cr.set_source_surface(self.near[pid].surface, 0, 0)
            cr.get_source().set_filter(cairo.FILTER_NEAREST)
            cr.paint()
            return
        super()._draw_near(cr, pid, skip)
        if not self._moving() and not self.active:
            self._near_later(pid)

    def _grow_cache(self, pid, item):
        near, before = self.near.get(pid), self._page_version(pid)
        super()._grow_cache(pid, item)
        if near is not None and near.version == before:
            render.draw_stroke(cairo.Context(near.surface), item, near.scale)
            near.version = self._page_version(pid)

    def _mend(self, pid, old, box):
        near = self.near.get(pid)
        if near is not None and near.version == (old, frozenset(self._skip_ids(pid))):
            self._draw_part(near.surface, pid, near.scale, box, self._skip_ids(pid))
            near.version = (old + 1, near.version[1])
        return super()._mend(pid, old, box)

    # -- memory
    def set_notebook(self, *args, **how):
        self.halt()
        self.rest()
        super().set_notebook(*args, **how)
        self.near.clear()
        self.failed.clear()

    def forget_far(self, keep):
        """Pages of a long notebook that were read and are far away go from the memory, but for KEEP (changed, not on the disk)."""
        nb = self.nb
        if nb is None or len(nb.pages) <= READ:
            return
        here = self._page_index(self.current)
        far = sorted(nb.pages, key=lambda pid: -abs(self._page_index(pid) - here))
        for pid in far[:len(far) - READ]:
            if pid not in keep and not (self.active and self.active.get("page") == pid) and \
                    not (self.editing and self.editing["page"] == pid) and not (self.selection and self.selection["page"] == pid):
                nb.let_go(pid)

    def halt(self):
        if self.stop:
            self.stop()
            self.stop = None

    def _begin(self, *args, **how):
        self.rest()                     # what is written is drawn in the window
        if self.layer is not None and self.layer.under is not None:
            if self.cool:               # nothing lies under it then: the compositor paints no more than the line. After the
                GLib.source_remove(self.cool)       # window's next frame: until then one looks through it
            self.cool = GLib.timeout_add(120, self._cooled)
        super()._begin(*args, **how)

    def reset_input(self, *args):
        self.halt()
        super().reset_input(*args)
        self.rest()


def size_of(surface):
    return surface.get_width() * surface.get_height()


def holds(outer, inner):
    return outer[0] <= inner[0] + .5 and outer[1] <= inner[1] + .5 and outer[2] >= inner[2] - .5 and outer[3] >= inner[3] - .5
