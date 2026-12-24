"""The tray: icons of programs that run in the background (StatusNotifierItem).

The shell is the host, and the watcher too (`org.kde.StatusNotifierWatcher`
on the session bus) unless another program already is: then it registers
with that one, and takes the name over when it goes.

    icon            by name (symbolic when the theme has one) or by pixmap
    tooltip         the item's ToolTip, else its Title
    left click      Activate; items that are only a menu show the menu
    middle click    SecondaryActivate
    right click     the item's menu, through Dbusmenu
    scroll          Scroll

The menu is built when it is asked for and dropped a moment after it closes,
so the shell does not follow the menus of every background program.

Costs nothing while idle: it waits for D-Bus signals (an item appears, goes,
or changes its icon).

Try it: `python3 -m kiteshell.tray --test-item` shows a test icon in a
running shell's tray (it prints what is clicked).
"""
import os
import re

WATCHER = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
DEFAULT_PATH = "/StatusNotifierItem"
ICON = 16
NO_MENU = ("", "/", "/NO_DBUSMENU")

WATCHER_XML = """
<node>
  <interface name="org.kde.StatusNotifierWatcher">
    <method name="RegisterStatusNotifierItem"><arg type="s" direction="in" name="service"/></method>
    <method name="RegisterStatusNotifierHost"><arg type="s" direction="in" name="service"/></method>
    <property name="RegisteredStatusNotifierItems" type="as" access="read"/>
    <property name="IsStatusNotifierHostRegistered" type="b" access="read"/>
    <property name="ProtocolVersion" type="i" access="read"/>
    <signal name="StatusNotifierItemRegistered"><arg type="s" name="service"/></signal>
    <signal name="StatusNotifierItemUnregistered"><arg type="s" name="service"/></signal>
    <signal name="StatusNotifierHostRegistered"/>
    <signal name="StatusNotifierHostUnregistered"/>
  </interface>
</node>
"""


# ---------------------------------------------------------------- data

def item_address(service, sender=None):
    """(bus name, object path) of an item from what it registered with: a
    bus name, an object path (then the name is the sender's) or both glued
    together, as a watcher lists them (":1.42/StatusNotifierItem")."""
    service = service or ""
    if service.startswith("/"):
        return sender or "", service
    if "/" in service:
        name, path = service.split("/", 1)
        return name, "/" + path
    return service, DEFAULT_PATH


def item_id(name, path):
    return "%s%s" % (name, path)


def plain(text):
    """A tooltip's text without its markup."""
    text = re.sub(r"<[^>]+>", "", text or "")
    for entity, char in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'")):
        text = text.replace(entity, char)
    return text.strip()


def tooltip_text(props):
    """What to show under the pointer: the ToolTip's title and text, else
    the item's Title, else its Id."""
    tip = props.get("ToolTip")
    if isinstance(tip, (tuple, list)) and len(tip) >= 4:
        title, body = plain(tip[2]), plain(tip[3])
        if title and body and body != title:
            return "%s\n%s" % (title, body)
        if title or body:
            return title or body
    return plain(props.get("Title")) or plain(props.get("Id")) or ""


def icon_choice(props):
    """("name", icon name) or ("pixmap", [(width, height, bytes)]) or
    ("none", None). An item that asks for attention shows its attention icon."""
    order = [("IconName", "IconPixmap")]
    if props.get("Status") == "NeedsAttention":
        order.insert(0, ("AttentionIconName", "AttentionIconPixmap"))
    for name_key, pixmap_key in order:
        if props.get(name_key):
            return "name", props[name_key]
        if props.get(pixmap_key):
            return "pixmap", props[pixmap_key]
    return "none", None


def pick_pixmap(pixmaps, size):
    """The smallest picture that is at least SIZE wide, else the largest."""
    good = [p for p in pixmaps if p[0] > 0 and p[1] > 0 and len(p[2]) >= p[0] * p[1] * 4]
    if not good:
        return None
    enough = [p for p in good if p[0] >= size]
    return min(enough, key=lambda p: p[0]) if enough else max(good, key=lambda p: p[0])


def argb_to_rgba(data):
    """StatusNotifierItem pixmaps are ARGB in network byte order; GdkPixbuf
    wants RGBA."""
    data = bytes(data)
    out = bytearray(len(data) - len(data) % 4)
    n = len(out)
    out[0::4] = data[1:n:4]
    out[1::4] = data[2:n:4]
    out[2::4] = data[3:n:4]
    out[3::4] = data[0:n:4]
    return bytes(out)


def read_properties(variant):
    """An a{sv} of an item as a plain dict; pixmaps become
    [(width, height, bytes)] without unpacking every byte into a Python int."""
    out = {}
    for i in range(variant.n_children()):
        entry = variant.get_child_value(i)
        key = entry.get_child_value(0).get_string()
        value = entry.get_child_value(1).get_variant()
        out[key] = read_value(key, value)
    return out


def read_value(key, value):
    if key.endswith("Pixmap"):
        pixmaps = []
        if value.get_type_string() == "a(iiay)":
            for j in range(value.n_children()):
                one = value.get_child_value(j)
                pixmaps.append((one.get_child_value(0).get_int32(), one.get_child_value(1).get_int32(),
                                one.get_child_value(2).get_data_as_bytes().get_data() or b""))
        return pixmaps
    if key == "ToolTip":
        if value.get_type_string() == "(sa(iiay)ss)":
            return ("", [], value.get_child_value(2).get_string(), value.get_child_value(3).get_string())
        return None
    return value.unpack()


# ---------------------------------------------------------------- the host

class Tray:
    def __init__(self, app):
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, Gtk
        self.app = app
        self.Gtk = Gtk
        self.icon_size = ICON
        # On the bar: up to INLINE icons, or one chevron that opens a card
        # with all of them (see relayout).
        self.widget = Gtk.Box(spacing=0)
        self.widget.get_style_context().add_class("tray")
        self.widget.set_no_show_all(True)
        self.inline = Gtk.Box(spacing=0)
        self.widget.pack_start(self.inline, False, False, 0)
        self.more = Gtk.Button()
        self.more.set_valign(Gtk.Align.CENTER)
        self.more.get_style_context().add_class("tray-more")
        chevron = Gtk.Image.new_from_icon_name("pan-up-symbolic", Gtk.IconSize.MENU)
        chevron.set_pixel_size(ICON)
        self.chevron = chevron
        self.more.add(chevron)
        self.more.set_tooltip_text("Show hidden icons")
        self.more.connect("clicked", lambda b: overflow(self).toggle(b))
        self.widget.pack_start(self.more, False, False, 0)
        chevron.show()                          # the chevron itself waits for relayout: with
                                                # no icons yet it stood alone and opened an empty card
        self.inline.show()
        self.items = {}                         # item id -> Item
        self.order = []                         # item ids, as they came
        self.watching = {}                      # bus name -> subscription
        self.foreign = []                       # subscriptions on another watcher
        self.is_watcher = False
        self.bus = app.get_dbus_connection() or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        node = Gio.DBusNodeInfo.new_for_xml(WATCHER_XML)
        self.registration = self.bus.register_object(WATCHER_PATH, node.interfaces[0],
                                                     self.on_call, self.on_get, None)
        self.owner = Gio.bus_own_name_on_connection(self.bus, WATCHER, Gio.BusNameOwnerFlags.NONE,
                                                    self.on_acquired, self.on_lost)
        self.add_signs()
        self.relayout()                         # a share or a call already on when the shell started

    def add_signs(self):
        """The signs, at the front of the tray's box, so they go with the tray to the
        tablet layout's status bar: casting to a wireless display (kiteshell/castui.py),
        "Your screen is being shared" (kiteshell/screenshare.py), then the microphone
        and the camera in use (kiteshell/privacy.py)."""
        self.sign = None
        self.signs = []
        self.cast_sign = None
        try:
            # Casting to a wireless display (kiteshell/castui.py), at the very front
            from . import castui
            self.cast_sign = castui.Sign(self)
            self.widget.pack_start(self.cast_sign.widget, False, False, 0)
            self.widget.reorder_child(self.cast_sign.widget, 0)
            self.signs.append(self.cast_sign)
        except Exception as e:
            print("kiteshell.tray: cast sign: %s" % e, flush=True)
        try:
            from . import screenshare
            self.sign = screenshare.Sign(self)
            self.widget.pack_start(self.sign.widget, False, False, 0)
            self.widget.reorder_child(self.sign.widget, len(self.signs))
            self.signs.append(self.sign)
        except Exception as e:
            print("kiteshell.tray: screen-sharing sign: %s" % e, flush=True)
        self.privacy = None
        try:
            from . import privacy
            self.privacy = privacy.Signs(self, position=len(self.signs))
            self.signs.extend(self.privacy.signs)
        except Exception as e:
            print("kiteshell.tray: microphone and camera signs: %s" % e, flush=True)

    def set_icon_size(self, px):
        """The icons' size in px: they follow Settings' Taskbar size (panel.size_dock)."""
        if px == self.icon_size:
            return
        self.icon_size = px
        self.chevron.set_pixel_size(px)
        for sign in self.signs:
            sign.set_icon_size(px)
        for item in self.items.values():
            if item.props:                      # else it is drawn once it has answered
                item.update()                   # a picture of its own is scaled again

    # ---- being the watcher ----
    def on_acquired(self, _bus, _name):
        self.is_watcher = True
        for sub in self.foreign:
            self.bus.signal_unsubscribe(sub)
        self.foreign = []
        for key in list(self.items):
            self.remove(key)                    # they register again with the new watcher
        self.emit("StatusNotifierHostRegistered", None)

    def on_lost(self, _bus, _name):
        """Somebody else is the watcher: be a host of theirs."""
        from gi.repository import Gio, GLib
        self.is_watcher = False
        if self.foreign:
            return
        for signal, handler in (("StatusNotifierItemRegistered", self.on_foreign_added),
                                ("StatusNotifierItemUnregistered", self.on_foreign_removed)):
            self.foreign.append(self.bus.signal_subscribe(WATCHER, WATCHER, signal, WATCHER_PATH, None,
                                                          Gio.DBusSignalFlags.NONE, handler))
        self.bus.call(WATCHER, WATCHER_PATH, WATCHER, "RegisterStatusNotifierHost",
                      GLib.Variant("(s)", (self.bus.get_unique_name(),)), None,
                      Gio.DBusCallFlags.NONE, 5000, None, None)
        self.bus.call(WATCHER, WATCHER_PATH, "org.freedesktop.DBus.Properties", "Get",
                      GLib.Variant("(ss)", (WATCHER, "RegisteredStatusNotifierItems")),
                      GLib.VariantType.new("(v)"), Gio.DBusCallFlags.NONE, 5000, None, self.on_foreign_items)

    def on_foreign_items(self, bus, result):
        from gi.repository import GLib
        try:
            services = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        for service in services:
            self.add(*item_address(service))

    def on_foreign_added(self, _bus, _sender, _path, _iface, _signal, params):
        self.add(*item_address(params.unpack()[0]))

    def on_foreign_removed(self, _bus, _sender, _path, _iface, _signal, params):
        self.remove(item_id(*item_address(params.unpack()[0])))

    def emit(self, signal, params):
        from gi.repository import GLib
        try:
            self.bus.emit_signal(None, WATCHER_PATH, WATCHER, signal, params)
        except GLib.Error:
            pass

    def on_call(self, _bus, sender, _path, _iface, method, params, invocation):
        from gi.repository import GLib
        if method == "RegisterStatusNotifierItem":
            name, path = item_address(params.unpack()[0], sender)
            invocation.return_value(None)
            if name and self.add(name, path):
                self.emit("StatusNotifierItemRegistered", GLib.Variant("(s)", (item_id(name, path),)))
        elif method == "RegisterStatusNotifierHost":
            invocation.return_value(None)
            self.emit("StatusNotifierHostRegistered", None)
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def on_get(self, _bus, _sender, _path, _iface, prop):
        from gi.repository import GLib
        if prop == "RegisteredStatusNotifierItems":
            return GLib.Variant("as", sorted(self.items))
        if prop == "IsStatusNotifierHostRegistered":
            return GLib.Variant("b", True)
        if prop == "ProtocolVersion":
            return GLib.Variant("i", 0)
        return None

    # ---- items ----
    def add(self, name, path):
        from gi.repository import Gio
        key = item_id(name, path)
        if not name or key in self.items:
            return False
        if name not in self.watching:
            self.watching[name] = self.bus.signal_subscribe(
                "org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                "/org/freedesktop/DBus", name, Gio.DBusSignalFlags.NONE, self.on_owner_changed)
        item = Item(self, name, path)
        self.items[key] = item
        self.order.append(key)
        self.relayout()
        return True

    def remove(self, key):
        from gi.repository import GLib
        item = self.items.pop(key, None)
        if item is None:
            return
        if key in self.order:
            self.order.remove(key)
        item.destroy()
        self.relayout()
        if not any(i.name == item.name for i in self.items.values()):
            sub = self.watching.pop(item.name, None)
            if sub is not None:
                self.bus.signal_unsubscribe(sub)
        if self.is_watcher:
            self.emit("StatusNotifierItemUnregistered", GLib.Variant("(s)", (key,)))

    def on_owner_changed(self, _bus, _sender, _path, _iface, _signal, params):
        name, _old, new = params.unpack()
        if not new:
            for key in [k for k, i in self.items.items() if i.name == name]:
                self.remove(key)

    # ---- inline or behind the chevron ----
    def relayout(self):
        """Up to INLINE icons sit on the bar; with more, all of them go into
        the chevron's card (rows of four)."""
        keys = [k for k in self.order if k in self.items]
        tucked = len(keys) > INLINE
        card = overflow(self) if tucked else _overflow.get(id(self))
        target = card.grid if tucked else self.inline
        for key in keys:
            button = self.items[key].button
            parent = button.get_parent()
            if parent is not None and parent is not target:
                parent.remove(button)
        if tucked:
            for child in card.grid.get_children():
                card.grid.remove(child)
            for i, key in enumerate(keys):
                card.grid.attach(self.items[key].button, i % OVERFLOW_COLUMNS, i // OVERFLOW_COLUMNS, 1, 1)
        else:
            for position, key in enumerate(keys):
                button = self.items[key].button
                if button.get_parent() is None:
                    self.inline.pack_start(button, False, False, 0)
                self.inline.reorder_child(button, position)
            if card is not None:
                card.close(animate=False)
        self.more.set_visible(tucked)
        self.inline.set_visible(not tucked)
        self.widget.set_visible(bool(keys) or any(sign.on for sign in getattr(self, "signs", ())))


class Item:
    WANTED = ("Id", "Title", "Status", "IconName", "IconPixmap", "AttentionIconName",
              "AttentionIconPixmap", "ToolTip", "ItemIsMenu", "Menu", "IconThemePath")

    def __init__(self, tray, name, path):
        from gi.repository import Gdk, Gio, Gtk
        self.tray = tray
        self.bus = tray.bus
        self.name, self.path = name, path
        self.props = {}
        self.loading = False
        self.again = False
        self.menu = None
        self.menu_drop = 0
        self.pending = None
        self.wait = 0
        self.tries = 0
        self.wanted = False
        self.seen = -1                  # entries at the last look (popup_menu)
        self.refit_source = 0
        self.refits = 0
        self.alive = True
        self.button = Gtk.Button()
        self.button.set_valign(Gtk.Align.CENTER)
        self.button.get_style_context().add_class("tray-item")
        self.image = Gtk.Image()
        self.image.set_pixel_size(self.tray.icon_size)
        self.button.add(self.image)
        self.button.add_events(Gdk.EventMask.SCROLL_MASK)
        self.button.connect("button-press-event", self.on_press)
        self.button.connect("clicked", self.on_clicked)
        self.button.connect("scroll-event", self.on_scroll)
        self.subscription = self.bus.signal_subscribe(name, ITEM, None, path, None,
                                                      Gio.DBusSignalFlags.NONE, self.on_signal)
        self.load()

    def destroy(self):
        from gi.repository import GLib
        self.alive = False
        self.bus.signal_unsubscribe(self.subscription)
        if self.menu_drop:
            GLib.source_remove(self.menu_drop)
            self.menu_drop = 0
        if self.refit_source:
            GLib.source_remove(self.refit_source)
            self.refit_source = 0
        if self.menu is not None:
            destroy_menu(self.menu)
            self.menu = None
        self.button.destroy()

    # ---- what the item says ----
    def load(self):
        from gi.repository import Gio, GLib
        if self.loading:
            self.again = True
            return
        self.loading = True
        self.bus.call(self.name, self.path, "org.freedesktop.DBus.Properties", "GetAll",
                      GLib.Variant("(s)", (ITEM,)), GLib.VariantType.new("(a{sv})"),
                      Gio.DBusCallFlags.NONE, 5000, None, self.on_loaded)

    def on_loaded(self, bus, result):
        from gi.repository import GLib
        self.loading = False
        if not self.alive:
            return
        try:
            self.props = read_properties(bus.call_finish(result).get_child_value(0))
        except GLib.Error:
            self.load_one_by_one()              # some items cannot answer GetAll
            return
        self.update()
        if self.again:
            self.again = False
            self.load()

    def load_one_by_one(self):
        from gi.repository import Gio, GLib
        for key in self.WANTED:
            self.bus.call(self.name, self.path, "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", (ITEM, key)), GLib.VariantType.new("(v)"),
                          Gio.DBusCallFlags.NONE, 5000, None, self.on_one, key)

    def on_one(self, bus, result, key):
        from gi.repository import GLib
        if not self.alive:
            return
        try:
            value = bus.call_finish(result).get_child_value(0).get_variant()
        except GLib.Error:
            return
        self.props[key] = read_value(key, value)
        self.update()

    def on_signal(self, _bus, _sender, _path, _iface, signal, params):
        if signal == "NewStatus" and params is not None and params.n_children():
            self.props["Status"] = params.unpack()[0]
            self.update()
        else:
            self.load()

    def update(self):
        from gi.repository import Gtk
        kind, value = icon_choice(self.props)
        shown = False
        if kind == "name":
            shown = self.show_named(value)
        if not shown and self.props.get("IconPixmap"):
            shown = self.show_pixmap(self.props["IconPixmap"])
        elif not shown and kind == "pixmap":
            shown = self.show_pixmap(value)
        if not shown:
            self.image.set_from_icon_name("application-x-executable-symbolic", Gtk.IconSize.MENU)
        self.image.set_pixel_size(self.tray.icon_size)
        from . import tips
        tips.set_text(self.button, tooltip_text(self.props) or None)
        self.button.show_all()

    def show_named(self, name):
        from gi.repository import GdkPixbuf, GLib, Gtk
        theme = Gtk.IconTheme.get_default()
        if os.path.isabs(name):
            try:
                side = self.tray.icon_size * self.image.get_scale_factor()
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(name, side, side, True)
            except GLib.Error:
                return False
            self.show_pixbuf(pixbuf)
            return True
        folder = self.props.get("IconThemePath")
        if folder and os.path.isdir(folder) and folder not in theme.get_search_path():
            theme.append_search_path(folder)
        for candidate in ((name,) if name.endswith("-symbolic") else (name + "-symbolic", name)):
            if theme.has_icon(candidate):
                self.image.set_from_icon_name(candidate, Gtk.IconSize.MENU)
                return True
        return False

    def show_pixmap(self, pixmaps):
        from gi.repository import GdkPixbuf, GLib
        side = self.tray.icon_size * self.image.get_scale_factor()
        best = pick_pixmap(pixmaps, side)
        if best is None:
            return False
        width, height, data = best
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(argb_to_rgba(data[:width * height * 4])),
                                                 GdkPixbuf.Colorspace.RGB, True, 8, width, height, width * 4)
        if width != side or height != side:
            pixbuf = pixbuf.scale_simple(side, side, GdkPixbuf.InterpType.BILINEAR)
        self.show_pixbuf(pixbuf)
        return True

    def show_pixbuf(self, pixbuf):
        from gi.repository import Gdk
        surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, self.image.get_scale_factor(),
                                                       self.image.get_window())
        self.image.set_from_surface(surface)

    # ---- clicks ----
    def call(self, method, params, on_error=None):
        from gi.repository import Gio, GLib

        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error:
                if on_error is not None and self.alive:
                    on_error()
        self.bus.call(self.name, self.path, ITEM, method, params, None,
                      Gio.DBusCallFlags.NONE, 5000, None, done)

    def on_clicked(self, _button):
        from gi.repository import GLib, Gtk
        event = Gtk.get_current_event()
        if self.props.get("ItemIsMenu"):
            self.show_menu(event)
        else:
            self.call("Activate", GLib.Variant("(ii)", (0, 0)), lambda: self.show_menu(event))

    def on_press(self, _button, event):
        from gi.repository import GLib
        if event.button == 2:
            self.call("SecondaryActivate", GLib.Variant("(ii)", (0, 0)))
            return True
        if event.button == 3:
            self.show_menu(event)
            return True
        return False

    def on_scroll(self, _button, event):
        from gi.repository import Gdk, GLib
        step = {Gdk.ScrollDirection.UP: -1, Gdk.ScrollDirection.DOWN: 1}.get(event.direction)
        if step is None and event.direction == Gdk.ScrollDirection.SMOOTH:
            step = int(round(event.delta_y)) or None
        if step:
            self.call("Scroll", GLib.Variant("(is)", (step * 120, "vertical")))
        return True

    # ---- the menu ----
    def show_menu(self, event=None):
        from gi.repository import GLib
        path = self.props.get("Menu") or ""
        if path in NO_MENU:
            self.call("ContextMenu", GLib.Variant("(ii)", (0, 0)))
            return
        if self.menu_drop:
            GLib.source_remove(self.menu_drop)
            self.menu_drop = 0
        self.pending = event.copy() if event is not None else None
        self.wanted = True
        if self.menu is None:
            import gi
            gi.require_version("DbusmenuGtk3", "0.4")
            from gi.repository import DbusmenuGtk3
            self.menu = DbusmenuGtk3.Menu.new(self.name, path)
            self.menu.get_style_context().add_class("kite-menu")
            self.menu.set_reserve_toggle_size(False)
            menu_window(self.menu)
            self.menu.attach_to_widget(self.button, None)
            self.menu.connect("hide", self.on_menu_hidden)
            # Its entries arrive a moment later, not always with a
            # "layout-updated" after them: look again every 50 ms for at most
            # a second (only while a menu has been asked for). A program may
            # also change the entries while the menu is open (on its
            # about-to-show): see on_layout_updated.
            self.menu.get_client().connect("layout-updated", lambda *_a: GLib.idle_add(self.on_layout_updated))
        self.tries = 0
        self.seen = -1
        if not self.popup_menu() and not self.wait:
            self.wait = GLib.timeout_add(50, self.on_wait)

    def on_wait(self):
        self.tries += 1
        source, self.wait = self.wait, 0         # popup_menu must not remove this source
        if self.popup_menu() or not self.wanted or self.tries >= 20:
            self.wanted = False
            return False
        self.wait = source
        return True

    def popup_menu(self):
        """Show the menu once its entries have stopped arriving; True when it
        was shown."""
        from gi.repository import GLib
        menu = self.menu
        if menu is None or not self.alive or not self.wanted or not menu.get_children():
            return False
        # The entries come one reply at a time. A menu opened on the first
        # ones cannot grow on Wayland: it stays at that height, cut off by a
        # scroll arrow. So it opens when a 50 ms look finds no new entry (or
        # after the second's tries, with what it has).
        count = len(menu.get_children())
        if count != self.seen and self.tries < 20:
            self.seen = count
            return False
        if self.wait:
            GLib.source_remove(self.wait)
            self.wait = 0
        self.wanted = False
        event, self.pending = self.pending, None
        self.refits = 0
        self.place_menu(event)
        return True

    def place_menu(self, event=None):
        from gi.repository import Gdk
        menu = self.menu
        # No empty column for icons and ticks the menu does not have (A2-15):
        # dbusmenu turns it back on as it builds the items.
        menu.set_reserve_toggle_size(needs_toggle_room(menu))
        menu.set_property("rect-anchor-dy", -4)
        menu.popup_at_widget(self.button, Gdk.Gravity.NORTH, Gdk.Gravity.SOUTH, event)

    def on_layout_updated(self):
        """The program changed the menu's entries: open it if it is waiting
        to open, or fit it to them if it is open already."""
        menu = self.menu
        if menu is not None and self.alive and menu.get_mapped():
            # At most twice per opening: a program that rebuilds its menu each
            # time it is shown must not keep it blinking.
            if needs_refit(menu) and not self.refit_source and self.refits < 2:
                self.refits += 1
                self.refit()
        else:
            self.popup_menu()
        return False

    def refit(self):
        """Close the open menu and open it again at its new height: a
        Wayland pop-up keeps the size it was opened at."""
        from gi.repository import GLib
        self.refit_source = GLib.timeout_add(80, self.on_refit)
        self.menu.popdown()

    def on_refit(self):
        self.refit_source = 0
        if self.menu is not None and self.alive and not self.menu.get_mapped() and self.menu.get_children():
            self.place_menu()
        return False

    def on_menu_hidden(self, _menu):
        from gi.repository import GLib, Gtk
        if self.refit_source:           # closed only to open again at its new size
            return
        self.button.unset_state_flags(Gtk.StateFlags.PRELIGHT | Gtk.StateFlags.ACTIVE)
        if not self.menu_drop:
            self.menu_drop = GLib.timeout_add_seconds(3, self.drop_menu)

    def drop_menu(self):
        self.menu_drop = 0
        if self.menu is not None and not self.menu.get_mapped():
            destroy_menu(self.menu)
            self.menu = None
        return False


def destroy_menu(menu):
    """Destroy a Dbusmenu MENU, with its client's hold on it cut first.

    libdbusmenu connects the menu to its client's "root-changed" and never
    disconnects it. The client outlives the menu while a click waits for its
    answer (up to a second), and a program that ends on its own "Exit" never
    answers: the client then told a freed menu that the program had gone, and
    the whole shell crashed."""
    from gi.repository import GObject
    client = menu.get_client()
    if client is not None:
        signal = GObject.signal_lookup("root-changed", client)
        handler = GObject.signal_handler_find(client, GObject.SignalMatchType.ID, signal, 0, None, None, None)
        if handler:                     # the menu's own: nobody else connects to it
            client.disconnect(handler)
    menu.destroy()


def needs_toggle_room(menu):
    """Whether any item of MENU has a tick, a radio dot or an icon."""
    from gi.repository import Gtk
    for child in menu.get_children():
        if isinstance(child, Gtk.CheckMenuItem):
            return True
        if isinstance(child, Gtk.ImageMenuItem) and child.get_image() is not None                 and child.get_image().get_visible():
            return True
    return False


def needs_refit(menu):
    """Whether open MENU's entries no longer fit the height it opened at (it
    shows a scroll arrow) or leave room under them."""
    want = menu.get_preferred_height()[1]
    return abs(want - menu.get_allocated_height()) > 1


def menu_window(menu):
    """The menu's own pop-up window: round corners and the shell's soft
    shadow, as the desktop's menus (shell.css: window.kite-menu-window)."""
    top = menu.get_toplevel()
    if top is not None and top is not menu:
        top.get_style_context().add_class("kite-menu-window")


INLINE = 3                      # more icons than this go behind the chevron
OVERFLOW_COLUMNS = 4
_overflow = {}                  # id(tray) -> its card


def overflow(tray):
    """The chevron's card for TRAY (made on first use)."""
    card = _overflow.get(id(tray))
    if card is None:
        card = _make_overflow(tray)
        _overflow[id(tray)] = card
    return card


def _make_overflow(tray):
    from gi.repository import Gtk
    from . import popup

    class Overflow(popup.Popup):
        """A small card above the chevron with the tray's icons in rows of
        four. It stays open while an icon's menu is used."""
        name = "tray"

        def __init__(self, app):
            super().__init__(app)
            self.grid = Gtk.Grid(column_spacing=2, row_spacing=2, column_homogeneous=True)

        def build(self):
            return self.grid

    return Overflow(tray.app)


def start(app):
    """Run alone (python3 -m kiteshell.tray): the tray in a small window."""
    from gi.repository import Gtk
    tray = Tray(app)
    window = Gtk.Window(title="Tray")
    window.add(tray.widget)
    window.show_all()
    app.add_window(window)
    return tray


# ---------------------------------------------------------------- a test item

TEST_ITEM_XML = """
<node>
  <interface name="org.kde.StatusNotifierItem">
    <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
    <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
    <property name="Category" type="s" access="read"/>
    <property name="Id" type="s" access="read"/>
    <property name="Title" type="s" access="read"/>
    <property name="Status" type="s" access="read"/>
    <property name="IconName" type="s" access="read"/>
    <property name="IconPixmap" type="a(iiay)" access="read"/>
    <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
    <property name="ItemIsMenu" type="b" access="read"/>
    <property name="Menu" type="o" access="read"/>
    <signal name="NewIcon"/>
    <signal name="NewToolTip"/>
    <signal name="NewStatus"><arg type="s"/></signal>
  </interface>
</node>
"""


def test_pixmap(size=32, colour=(0x1A, 0x9E, 0x6A)):
    """A filled circle as ARGB bytes (network order)."""
    data = bytearray()
    middle = (size - 1) / 2.0
    for y in range(size):
        for x in range(size):
            inside = (x - middle) ** 2 + (y - middle) ** 2 <= (size / 2.0 - 1) ** 2
            data += bytes((0xFF if inside else 0,) + (colour if inside else (0, 0, 0)))
    return size, size, bytes(data)


def test_item(icon_name=None):
    """A StatusNotifierItem with a pixmap (or a named icon), a tooltip and a
    two-entry menu. Prints what happens to it."""
    import gi
    gi.require_version("Dbusmenu", "0.4")
    from gi.repository import Dbusmenu, Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()
    clicks = {"n": 0}

    def say(text):
        print("test item: %s" % text, flush=True)

    def on_call(_bus, _sender, _path, _iface, method, params, invocation):
        say("%s %s" % (method, params.unpack()))
        invocation.return_value(None)
        if method == "Activate":
            clicks["n"] += 1
            bus.emit_signal(None, DEFAULT_PATH, ITEM, "NewToolTip", None)

    def on_get(_bus, _sender, _path, _iface, prop):
        width, height, data = test_pixmap()
        pixmaps = [] if icon_name else [(width, height, data)]
        values = {
            "Category": GLib.Variant("s", "ApplicationStatus"),
            "Id": GLib.Variant("s", "kite-test-item"),
            "Title": GLib.Variant("s", "Test item"),
            "Status": GLib.Variant("s", "Active"),
            "IconName": GLib.Variant("s", icon_name or ""),
            "IconPixmap": GLib.Variant("a(iiay)", pixmaps),
            "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], "Test item", "Clicked %d times" % clicks["n"])),
            "ItemIsMenu": GLib.Variant("b", False),
            "Menu": GLib.Variant("o", "/MenuBar"),
        }
        return values.get(prop)

    node = Gio.DBusNodeInfo.new_for_xml(TEST_ITEM_XML)
    bus.register_object(DEFAULT_PATH, node.interfaces[0], on_call, on_get, None)
    server = Dbusmenu.Server.new("/MenuBar")
    root = Dbusmenu.Menuitem.new()
    for label, action in (("Say hello", lambda *_a: say("menu: hello")),
                          ("Quit the test item", lambda *_a: (say("menu: quit"), loop.quit()))):
        entry = Dbusmenu.Menuitem.new()
        entry.property_set(Dbusmenu.MENUITEM_PROP_LABEL, label)
        entry.connect("item-activated", action)
        root.child_append(entry)
    server.set_root(root)
    try:
        bus.call_sync(WATCHER, WATCHER_PATH, WATCHER, "RegisterStatusNotifierItem",
                      GLib.Variant("(s)", (DEFAULT_PATH,)), None, Gio.DBusCallFlags.NONE, 5000, None)
    except GLib.Error as e:
        say("no tray to register with: %s" % e.message)
        return 1
    say("registered as %s" % bus.get_unique_name())
    loop.run()
    return 0


if __name__ == "__main__":
    import sys
    if "--test-item" in sys.argv:
        names = [a for a in sys.argv[1:] if not a.startswith("-")]
        sys.exit(test_item(names[0] if names else None))
    from kiteshell import app as _app
    sys.exit(_app.run_alone("tray"))
