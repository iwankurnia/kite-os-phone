"""Weather: now, the hours, the week, of places somebody chose.

    kite-weather [--place NUMBER] | --fetch"""
import datetime as dt
import time

import kitemobile as km

km.PhoneWindow
import kiteui  # noqa: E402
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402
from kitemobile import metrics  # noqa: E402
from kiteplan.run import App  # noqa: E402

from . import data  # noqa: E402

UMBRELLA = "weather-showers-symbolic"
UV = ((3, "Low"), (6, "Moderate"), (8, "High"), (11, "Very high"), (99, "Extreme"))


class WeatherApp(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Weather")
        self.settings = data.settings()
        self.at = 0
        self.weather, self.busy = {}, set()
        self.page = PlacePage(self)
        self.push(self.page)
        self.connect("notify::is-active", lambda *_: self.is_active() and self.page.look(True))

    @property
    def places(self):
        return self.settings["places"]

    @property
    def place(self):
        return self.places[self.at] if self.at < len(self.places) else None

    def arrive(self, arguments):
        if "--place" in arguments[:-1] and arguments[arguments.index("--place") + 1].isdigit():
            self.show_place(int(arguments[arguments.index("--place") + 1]))

    def show_place(self, number):
        self.at = max(0, min(number, len(self.places) - 1))
        self.page.look(True)

    def known(self, place):
        key = data.key_of(place)
        if key not in self.weather:
            self.weather[key] = data.kept(place)
        return self.weather[key]

    def fetch(self, place, done):
        """DONE(words or None)"""
        key = data.key_of(place)
        if key in self.busy:
            return
        self.busy.add(key)

        def work():
            try:
                return data.fetch(place), None
            except data.Trouble as e:
                return None, str(e)

        def got(result):
            self.busy.discard(key)
            weather, trouble = result if isinstance(result, tuple) else (None, "Open-Meteo sent something else than the weather.")
            if weather is not None:
                self.weather[key] = weather
                if self.places and place == self.places[0]:
                    data.write_line(weather)
            done(trouble)
        kiteui.run_async(work, got)

    def save(self, **changes):
        self.settings.update(changes)
        try:
            data.save(self.settings)
        except OSError as e:
            self.snack("Not saved: %s" % (e.strerror or e))
        data.tidy(self.places)
        data.write_line(self.known(self.places[0]) if self.places else None)

    def add(self, place):
        places = [p for p in self.places if data.key_of(p) != data.key_of(place)] + [place]
        self.save(places=places)
        self.at = len(places) - 1
        self.pop(self.page)
        self.page.look(True)

    def choose_place(self):
        self.push(FindPage(self))


class Strip(Gtk.DrawingArea):
    """The hours side by side: hour, symbol, degrees, chance of rain."""
    EACH, HIGH = 56, 116

    def __init__(self, hours, clock, f):
        super().__init__()
        self.hours, self.clock, self.f = hours, clock, f
        self.larger = min(1.3, km.text_scale())
        self.each = int(self.EACH * self.larger)
        self.set_size_request(self.each * len(hours), int(self.HIGH * (1 + (self.larger - 1) * 0.7)))
        self.symbols = {}
        self.connect("draw", self._draw)
        km.set_name(self, "The next hours: " + ", ".join("%s %s, %s" % (clock(h["at"]), data.degrees(h["temp"], f), data.means(h["code"])[0]) for h in hours[:12]))

    def _words(self, cr, text, x, y, px, colour, weight=Pango.Weight.NORMAL):
        layout = self.create_pango_layout(text)
        font = Pango.FontDescription("Inter")
        font.set_absolute_size(px * self.larger * Pango.SCALE)
        font.set_weight(weight)
        layout.set_font_description(font)
        width, height = layout.get_pixel_size()
        cr.set_source_rgba(*colour)
        cr.move_to(x + (self.each - width) / 2, y - height / 2)
        PangoCairo.show_layout(cr, layout)

    def _symbol(self, cr, name, x, y, colour):
        size, scale = metrics.ICON, self.get_scale_factor()
        if name not in self.symbols:
            info = Gtk.IconTheme.get_default().lookup_icon_for_scale(name, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
            self.symbols[name] = Gdk.cairo_surface_create_from_pixbuf(info.load_symbolic(Gdk.RGBA(*colour), None, None, None)[0], scale, None) if info else None
        if self.symbols[name] is not None:
            cr.set_source_surface(self.symbols[name], round(x + (self.each - size) / 2), round(y - size / 2))
            cr.paint()

    def _colour(self, name):
        _found, c = self.get_style_context().lookup_color(name)
        return c.red, c.green, c.blue, c.alpha

    def _draw(self, _w, cr):
        high = self.get_allocated_height()
        ink, second, accent = (self._colour(n) for n in ("theme_fg_color", "km_second", "km_accent_words"))
        ok, clip = Gdk.cairo_get_clip_rectangle(cr)
        for i, hour in enumerate(self.hours):
            x = i * self.each
            if ok and not clip.x - self.each < x < clip.x + clip.width:
                continue
            now = i == 0
            self._words(cr, "Now" if now else self.clock(hour["at"]).replace(" ", ""), x, high * 0.13, 13, ink if now else second,
                        Pango.Weight.SEMIBOLD if now else Pango.Weight.NORMAL)
            self._symbol(cr, data.means(hour["code"], hour["day"] != 0)[1], x, high * 0.39, ink)
            self._words(cr, data.degrees(hour["temp"], self.f), x, high * 0.65, 16, ink)
            if (hour["chance"] or 0) >= 20:
                self._words(cr, "%d%%" % hour["chance"], x, high * 0.87, 12, accent, Pango.Weight.MEDIUM)
        return False


def hours_card(strip):
    """The strip in a card, sideways under a finger."""
    from kitemobile.scroll import Kinetic
    view = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vscrollbar_policy=Gtk.PolicyType.NEVER)
    if getattr(view, "kite_kinetic", None) is None:
        Kinetic(view)
    strip.set_margin_start(metrics.HAIR)
    strip.set_margin_end(metrics.HAIR)
    view.add(strip)
    card = Gtk.Box()
    kiteui.add_class(card, "kite-card")
    card.pack_start(view, True, True, 0)
    view.set_margin_top(metrics.SMALL)
    view.set_margin_bottom(metrics.SMALL)
    return card


class PlacePage(km.Page):
    def __init__(self, window):
        self.of = window
        self.stamp = None
        super().__init__("Weather", on_refresh=self.pulled, actions=[km.IconButton("mark-location-symbolic", "Places", lambda: window.push(PlacesPage(window)))])
        self.look(True)

    def pulled(self):
        self.ask(True)

    def ask(self, whole=False):
        place = self.of.place
        if place is None:
            self.refreshed()
            return
        weather = self.of.known(place)
        if not whole and weather is not None and time.time() - weather.fetched < data.FRESH:
            return

        def done(trouble):
            self.refreshed()
            if self.of.place != place:
                return
            if trouble and self.of.known(place) is None:
                self.clear()
                self.set_state("offline", "No weather yet", trouble, button=("Try again", lambda: self.look(True)))
            else:
                self.look()
                if trouble and whole:
                    self.of.snack(trouble)
        self.of.fetch(place, done)

    def look(self, ask=False):
        place = self.of.place
        if place is None:
            self.set_title("Weather")
            self.clear()
            self.set_state("empty", "The weather where?", "You say the place; the phone does not look where it is. Open-Meteo.com, who know the weather, hear of it "
                           "rounded to about 10 km.", icon="kite-weather", button=("Choose a place", self.of.choose_place))
            return
        weather, now = self.of.known(place), time.time()
        self.set_title(place["name"])
        if weather is None:
            self.clear()
            self.set_state("loading")
        else:
            stamp = data.key_of(place), weather.fetched, int(now // 600), data.fahrenheit(self.of.settings["units"])
            if stamp != self.stamp or self.state is not None:
                self.stamp = stamp
                self.set_state("ready")
                self.build(weather, now)
        if ask:
            self.ask()

    def build(self, weather, now):
        self.clear()
        f = data.fahrenheit(self.of.settings["units"])
        clock, c = data.wall(weather), weather.current(now)
        words, symbol = data.means(c["code"], c["day"])
        late = now - weather.fetched
        today = next((d for d in reversed(weather.days) if d["at"] <= now), weather.days[0])

        head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=km.SMALL)
        line = Gtk.Box(spacing=km.MARGIN, halign=Gtk.Align.CENTER)
        image = Gtk.Image.new_from_icon_name(symbol, Gtk.IconSize.DIALOG)
        image.set_pixel_size(48)
        line.pack_start(image, False, False, 0)
        line.pack_start(km.Label(data.degrees(c["temp"], f), use="number"), False, False, 0)
        km.set_name(line, "%s, %s" % (words, data.degrees(c["temp"], f)))
        head.pack_start(line, False, False, 0)
        head.pack_start(km.Label(words, use="body", xalign=0.5), False, False, 0)
        about = ["%s to %s today" % (data.degrees(today["low"], f), data.degrees(today["high"], f))]
        if c["feels"] is not None and abs(c["feels"] - c["temp"]) >= 1.5:
            about.insert(0, "Feels like %s" % data.degrees(c["feels"], f))
        head.pack_start(km.Label(" · ".join(about), use="second", xalign=0.5, lines=2), False, False, 0)
        if late > 3600:
            head.pack_start(km.Label("As it was said %s" % ("at " + clock(weather.fetched) if late < 86400 else "more than a day ago"), use="second", xalign=0.5), False, False, 0)
        self.add(head)

        rain = data.rain_words(weather, now, clock)
        if rain:
            self.add(km.Card(km.Row(rain, icon=UMBRELLA)))
        hours = weather.coming(now)
        if hours:
            self.add(km.Section("Next hours"), hours_card(Strip([dict(hours[0], temp=c["temp"], code=c["code"], day=c["day"] and 1.0), *hours[1:]], clock, f)))
        rows = []
        for day in weather.days:
            if day["at"] + 86400 <= now:
                continue
            there = weather.there(day["at"] + 43200)
            name = "Today" if day is today else dt.date(*there[:3]).strftime("%A")
            said, icon = data.means(day["code"])
            chance = (day["chance"] or 0) >= 20 and (", %d%% likely" if (day["code"] or 0) >= 51 else ", rain %d%%") % day["chance"]
            rows.append(km.Row(name, said + (chance or ""), icon=icon, value="%s  %s" % (data.degrees(day["low"], f), data.degrees(day["high"], f))))
        self.add(km.Section("Next days"), km.Card(*rows))
        more = []
        if today["rise"] and today["set"]:
            more.append(km.Row("Sun", value="%s to %s" % (clock(today["rise"]), clock(today["set"]))))
        if today["uv"] is not None:
            more.append(km.Row("Sun's strength (UV)", value="%d, %s" % (round(today["uv"]), next(w.lower() for top, w in UV if today["uv"] < top))))
        more += [km.Row("Humidity", value="%d%%" % c["humid"] if c["humid"] is not None else "–"), km.Row("Wind", value=data.speed(c["wind"], f))]
        self.add(km.Section("Today"), km.Card(*more))
        self.add(km.Card(km.Row("Weather data by Open-Meteo.com", "CC BY 4.0. Forecasts can be wrong; for warnings listen to BMKG", chevron=True, lines=2,
                                on_activate=lambda: open_link(self.of, data.HOME))))


def open_link(window, address):
    try:
        Gio.AppInfo.launch_default_for_uri(address, None)
    except GLib.Error:
        window.snack("There is no browser to open it with")


class PlacesPage(km.Page):
    def __init__(self, window):
        self.of = window
        super().__init__("Places", foot=km.BigButton("Add a place", window.choose_place))
        self.build()

    def build(self):
        self.clear()
        places = self.of.places
        f = data.fahrenheit(self.of.settings["units"])
        if places:
            rows = []
            for i, place in enumerate(places):
                weather = self.of.known(place)
                now = weather.current(time.time()) if weather and time.time() - weather.fetched < data.LASTS else None
                rows.append(km.Row(place["name"], " · ".join(t for t in ("On Home and the lock screen" if i == 0 else None, place["about"] or None) if t),
                                   icon=data.means(now["code"], now["day"])[1] if now else "mark-location-symbolic",
                                   control=None, menu=lambda i=i: self.menu(i), on_activate=lambda i=i: (self.of.pop(), self.of.show_place(i))))
            self.add(km.Card(*rows))
        self.add(km.Section("Degrees"), km.Segmented([("C", "Celsius"), ("F", "Fahrenheit")], self.units, "F" if f else "C", name="Degrees"))
        self.add(km.Label("Asked for when you look, at most every few hours, and never while the phone lies there. Open-Meteo.com hears the place, rounded to about 10 km, "
                          "and your internet address, and keeps them for 90 days.", use="hint", lines=6))

    def units(self, units):
        self.of.save(units=units)
        self.of.page.look()

    def menu(self, i):
        places = self.of.places
        items = [("go-up-symbolic", "Show on Home", lambda: self.first(i))] if i else []
        km.ActionSheet(self.of, places[i]["name"], [*items, ("edit-delete-symbolic", "Remove", lambda: self.gone(i), "danger")]).open()

    def first(self, i):
        places = list(self.of.places)
        places.insert(0, places.pop(i))
        self.set_places(places)

    def gone(self, i):
        before = list(self.of.places)
        self.set_places(before[:i] + before[i + 1:])
        self.of.snack("Removed", undo=lambda: self.set_places(before))

    def set_places(self, places):
        self.of.at = 0
        self.of.save(places=places)
        self.build()
        self.of.page.look(True)


class FindPage(km.Page):
    """A place by its name; asked a moment after the last letter."""

    def __init__(self, window):
        self.of, self.timer, self.turn = window, 0, 0
        self.field = km.SearchField("City or district", self.typed)
        super().__init__("Choose a place", top=self.field)
        self.typing = True
        self.on_shown = self.field.grab_focus
        self.on_left = self.stop
        self.typed("")

    def stop(self):
        self.turn += 1
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def typed(self, words):
        self.stop()
        if len(words.strip()) < 2:
            self.clear()
            guess = self.guess()
            if guess:
                self.set_state("ready")
                self.add(km.Section("Perhaps"), km.Card(km.Row(guess, icon="edit-find-symbolic", chevron=False, on_activate=lambda: self.field.set_text(guess))))
            else:
                self.set_state("empty", "Which place?", "A city, a district or a village.", icon="mark-location-symbolic")
            return
        self.timer = GLib.timeout_add(450, self.ask, words.strip())

    @staticmethod
    def guess():
        """The city of the phone's time zone."""
        from kiteplan import ics
        zone = ics.local_name() or ""
        return zone.rsplit("/", 1)[-1].replace("_", " ") if "/" in zone and not zone.startswith("Etc/") else ""

    def ask(self, words):
        self.timer = 0
        turn = self.turn
        language = "id" if GLib.get_language_names()[0][:2] == "id" else "en"

        def work():
            try:
                return data.search(words, language), None
            except data.Trouble as e:
                return [], str(e)

        def got(result):
            if turn != self.turn:
                return
            found, trouble = result if isinstance(result, tuple) else ([], "Open-Meteo could not be reached.")
            self.clear()
            if trouble:
                self.set_state("offline", "Not found just now", trouble, button=("Try again", lambda: self.typed(words)))
            elif not found:
                self.set_state("empty", "No such place", "Try a larger one near it, or another way to write it.", icon="mark-location-symbolic")
            else:
                self.set_state("ready")
                self.add(km.Card(*(km.Row(p["name"], p["about"] or None, icon="mark-location-symbolic", chevron=False, on_activate=lambda p=p: self.of.add(p))
                                   for p in found)), km.Label("Places from GeoNames.org, CC BY 4.0", use="hint"))
        kiteui.run_async(work, got)
        return False


def main(argv):
    if "--help" in argv or "-h" in argv:
        print(__doc__.split("\n\n")[1].strip())
        return 0
    return App("org.kiteos.Weather", WeatherApp, "kite-weather").run(argv)
