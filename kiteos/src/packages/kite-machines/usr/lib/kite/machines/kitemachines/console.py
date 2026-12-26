"""A virtual machine's screen in its own window ("Debian 13" in the taskbar).

SPICE through spice-gtk 0.42, embedded: libvirt hands us a socket to QEMU's
SPICE server (virDomainOpenGraphicsFD, the machine's graphics listen on
nothing), Spice.Session.open_fd() takes it, and every further channel asks
for its own socket ("open-fd"). No TCP port, no password, no viewer process.

The guest's resolution follows the window (resize-guest; needs the SPICE
agent, spice-vdagent, in the guest), the picture scales when it cannot, the
keyboard is grabbed while the screen has the focus (Ctrl+Alt lets it go),
the pointer is absolute (USB tablet), and the clipboard is shared.

Title bar: Pause/Resume, the power menu (Shut down, Restart, Force off),
Take snapshot, USB devices (a pop-over of spice-gtk's own device list),
Send keys (Ctrl+Alt+Del ...), Full screen (Ctrl+Alt+Enter leaves it). When
the machine is off: its state and a big Start; it reconnects by itself when
the machine starts again (libvirt's lifecycle events, no polling).
"""
import os
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, GObject, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import ui_vms  # noqa: E402

try:
    gi.require_version("SpiceClientGLib", "2.0")
    gi.require_version("SpiceClientGtk", "3.0")
    from gi.repository import SpiceClientGLib, SpiceClientGtk  # noqa: E402
    SPICE_ERROR = None
except (ValueError, ImportError) as e:
    SpiceClientGLib = SpiceClientGtk = None
    SPICE_ERROR = str(e)

SEND_KEYS = (
    ("Ctrl+Alt+Del", ("Control_L", "Alt_L", "Delete")),
    ("Ctrl+Alt+Backspace", ("Control_L", "Alt_L", "BackSpace")),
    None,
    ("Ctrl+Alt+F1", ("Control_L", "Alt_L", "F1")),
    ("Ctrl+Alt+F2", ("Control_L", "Alt_L", "F2")),
    ("Ctrl+Alt+F3", ("Control_L", "Alt_L", "F3")),
    ("Ctrl+Alt+F4", ("Control_L", "Alt_L", "F4")),
    ("Ctrl+Alt+F5", ("Control_L", "Alt_L", "F5")),
    ("Ctrl+Alt+F6", ("Control_L", "Alt_L", "F6")),
    ("Ctrl+Alt+F7", ("Control_L", "Alt_L", "F7")),
    None,
    ("Print Screen", ("Print",)),
)


class ConsoleWindow(kiteui.Window):
    def __init__(self, app, ctx, name):
        super().__init__(application=app, title=name, default_size=kiteui.fit_to_screen(1100, 760))
        ui_vms.load_css()
        kiteui.add_class(self, "kite-machines-console")
        self.set_icon_name("kite-machines")
        self.ctx = ctx
        self.name = name
        self.manager = None
        self.uuid = None
        self.token = None
        self.state = None
        self.session = None
        self.display = None
        self.usb_widget = None
        self.connecting = False
        self.closing = False
        self.grabbed = False
        self.full = False
        self.hint_source = 0
        self.toast_source = 0
        self.connect_gen = 0

        # ---- title bar ----
        self.pause_button = kiteui.round_button("media-playback-pause-symbolic", "Pause")
        self.pause_button.connect("clicked", lambda _b: self.toggle_pause())
        self.power_button = kiteui.round_button("system-shutdown-symbolic", "Shut down, restart")
        self.power_button.connect("clicked", self.power_menu)
        self.snap_button = kiteui.round_button("camera-photo-symbolic", "Take snapshot")
        self.snap_button.connect("clicked", lambda _b: self.take_snapshot())
        self.usb_button = Gtk.MenuButton()
        self.usb_button.add(kiteui.icon_image("drive-removable-media-usb-symbolic"))
        self.usb_button.set_tooltip_text("USB devices")
        kiteui.add_class(self.usb_button, "kite-round", "flat")
        self.usb_button.set_valign(Gtk.Align.CENTER)
        self.usb_pop = Gtk.Popover()
        kiteui.add_class(self.usb_pop, "kite-menu")
        self.usb_button.set_popover(self.usb_pop)
        self.keys_button = kiteui.round_button("input-keyboard-symbolic", "Send keys")
        self.keys_button.connect("clicked", self.keys_menu)
        for b in (self.pause_button, self.power_button, self.snap_button, self.usb_button, self.keys_button):
            self.header.pack_start(b)
        self.full_button = kiteui.round_button("view-fullscreen-symbolic", "Full screen (Ctrl+Alt+Enter)")
        self.full_button.connect("clicked", lambda _b: self.toggle_full())
        self.header.pack_end(self.full_button)
        self.grab_hint = kiteui.label("Ctrl+Alt releases the keyboard", "kite-tag")
        self.grab_hint.set_valign(Gtk.Align.CENTER)
        self.grab_hint.set_no_show_all(True)
        self.header.pack_end(self.grab_hint)

        # ---- the screen and the states around it ----
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(100)
        self.screen_box = Gtk.EventBox()
        kiteui.add_class(self.screen_box, "kite-machines-screen")
        self.stack.add_named(self.screen_box, "screen")
        self.stack.add_named(self.build_state_page(), "state")
        overlay = Gtk.Overlay()
        overlay.add(self.stack)
        # the paused card and the full-screen hint: hidden widgets have no input area
        self.paused_card = self.build_paused_card()
        self.paused_card.set_no_show_all(True)
        overlay.add_overlay(self.paused_card)
        self.full_hint = kiteui.label("Full screen: Ctrl+Alt+Enter leaves it", "kite-machines-console-note")
        self.full_hint.set_halign(Gtk.Align.CENTER)
        self.full_hint.set_valign(Gtk.Align.START)
        self.full_hint.set_margin_top(12)
        self.full_hint.set_no_show_all(True)
        overlay.add_overlay(self.full_hint)
        overlay.set_overlay_pass_through(self.full_hint, True)
        self.toast = kiteui.label("", "kite-machines-console-note")
        self.toast.set_halign(Gtk.Align.CENTER)
        self.toast.set_valign(Gtk.Align.END)
        self.toast.set_margin_bottom(16)
        self.toast.set_no_show_all(True)
        overlay.add_overlay(self.toast)
        overlay.set_overlay_pass_through(self.toast, True)
        self.add(overlay)
        overlay.show_all()
        self.header.show_all()
        self.grab_hint.hide()
        self.set_buttons(None)
        self.show_state("Connecting…", "", busy=True)

        self.connect("key-press-event", self.on_key)
        self.connect("window-state-event", self.on_window_state)
        self.connect("destroy", self.on_destroy)
        self.start_watching()

    # ---- pages inside ----
    def build_state_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        kiteui.add_class(box, "kite-machines-console-state")
        self.state_thumb = ui_vms.Thumb(384, 240)
        self.state_thumb.set_halign(Gtk.Align.CENTER)
        box.pack_start(self.state_thumb, False, False, 0)
        self.state_title = kiteui.label("", "kite-machines-task-title", wrap=True, xalign=0.5)
        self.state_title.set_justify(Gtk.Justification.CENTER)
        self.state_title.set_halign(Gtk.Align.CENTER)
        box.pack_start(self.state_title, False, False, 0)
        self.state_text = kiteui.label("", "kite-muted", wrap=True, xalign=0.5)
        self.state_text.set_justify(Gtk.Justification.CENTER)
        self.state_text.set_halign(Gtk.Align.CENTER)
        box.pack_start(self.state_text, False, False, 0)
        self.state_spinner = Gtk.Spinner()
        box.pack_start(self.state_spinner, False, False, 0)
        self.start_button = kiteui.pill_button("Start", icon="media-playback-start-symbolic", suggested=True)
        kiteui.add_class(self.start_button, "kite-machines-big-button")
        self.start_button.set_halign(Gtk.Align.CENTER)
        self.start_button.connect("clicked", lambda _b: self.start())
        box.pack_start(self.start_button, False, False, 0)
        self.again = None                       # what "Try again" does
        self.again_button = kiteui.pill_button("Try again")
        self.again_button.set_halign(Gtk.Align.CENTER)
        self.again_button.connect("clicked", lambda _b: self.again())
        box.pack_start(self.again_button, False, False, 0)
        box.set_margin_start(24)
        box.set_margin_end(24)
        return box

    def build_paused_card(self):
        card = Gtk.Box(spacing=12)
        kiteui.add_class(card, "kite-machines-paused-card")
        card.set_halign(Gtk.Align.CENTER)
        card.set_valign(Gtk.Align.CENTER)
        card.pack_start(kiteui.icon_image("media-playback-pause-symbolic", 20), False, False, 0)
        card.pack_start(kiteui.label("Paused"), False, False, 0)
        resume = kiteui.pill_button("Resume", suggested=True)
        resume.connect("clicked", lambda _b: self.toggle_pause())
        card.pack_start(resume, False, False, 0)
        for child in card.get_children():
            child.show_all()                  # the card itself stays hidden until paused
        return card

    def show_state(self, title, text, busy=False, can_start=False, again=None):
        self.state_title.set_text(title)
        self.state_text.set_text(text)
        self.state_text.set_visible(bool(text))
        if busy:
            self.state_spinner.show()
            self.state_spinner.start()
        else:
            self.state_spinner.stop()
            self.state_spinner.hide()
        self.start_button.set_visible(can_start)
        self.again = again
        self.again_button.set_visible(again is not None)
        self.stack.set_visible_child_name("state")

    def note(self, text, seconds=4):
        self.toast.set_text(text)
        self.toast.show()
        if self.toast_source:
            GLib.source_remove(self.toast_source)

        def hide():
            self.toast_source = 0
            self.toast.hide()
            return False
        self.toast_source = GLib.timeout_add_seconds(seconds, hide)

    # ---- the machine ----
    def start_watching(self):
        def work():
            m = self.ctx.vms()
            return m, m.info(self.name)

        def done(result):
            if self.closing:
                return
            self.manager, info = result
            self.token = self.manager.watch(self.on_event)
            self.uuid = info["uuid"]
            path = ui_vms.thumb_path(info["uuid"])
            if os.path.isfile(path):
                self.state_thumb.set_picture(path)
            self.set_state(info["state"])

        def failed(error):
            self.show_state("The screen cannot open", ui_vms.words(error), again=self.start_watching)
            return False
        self.ctx.run(work, done, failed)

    def on_event(self, name, state):
        if self.closing:
            return
        if state == "disconnected":
            self.disconnect_spice()
            self.show_state("The virtual machine service stopped", "Trying again…", busy=True)
            GLib.timeout_add(800, lambda: (self.refresh_state(), False)[1])
            return
        if name != self.name:
            return
        if state == "undefined":
            self.show_state("This machine was deleted", "")
            self.set_buttons(None)
            return
        self.refresh_state()

    def refresh_state(self):
        def work():
            return (self.manager or self.ctx.vms()).state(self.name)

        def failed(error):
            self.show_state("The screen cannot open", ui_vms.words(error), again=self.refresh_state)
            return False
        self.ctx.run(work, self.set_state, failed)

    def set_state(self, state):
        if self.closing:
            return
        self.state = state
        self.set_buttons(state)
        self.paused_card.set_visible(state == "paused")
        if state in ("running", "paused"):
            if self.session is None:
                self.connect_spice()
            else:
                self.stack.set_visible_child_name("screen")
            return
        self.disconnect_spice()
        texts = {
            "off": ("%s is off" % self.name, "", True),
            "suspended": ("%s is suspended" % self.name, "Its memory is saved to disk: it carries on where it "
                          "left off.", True),
            "crashed": ("%s stopped unexpectedly" % self.name, "", True),
            "stopping": ("%s is shutting down…" % self.name, "", False),
            "saving": ("Saving %s…" % self.name, "Its memory is being written to disk.", False),
            "starting": ("Starting %s…" % self.name, "", False),
            "sleeping": ("%s is asleep" % self.name, "The system inside put itself to sleep.", False),
        }
        title, text, can_start = texts.get(state, (self.name, state, True))
        self.show_state(title, text, busy=state in ("stopping", "saving", "starting"), can_start=can_start)

    def set_buttons(self, state):
        on = state in ("running", "paused")
        self.pause_button.set_sensitive(on)
        icon = "media-playback-start-symbolic" if state == "paused" else "media-playback-pause-symbolic"
        self.pause_button.get_child().set_from_icon_name(icon, Gtk.IconSize.BUTTON)
        self.pause_button.set_tooltip_text("Resume" if state == "paused" else "Pause")
        self.power_button.set_sensitive(on or state == "stopping")
        self.snap_button.set_sensitive(state in ("running", "paused", "off", "suspended"))
        self.usb_button.set_sensitive(on and self.session is not None and SpiceClientGtk is not None)
        self.keys_button.set_sensitive(state == "running")

    def run(self, work, done_words=None):
        name = self.name

        def go():
            return work(self.manager or self.ctx.vms(), name)

        def done(_r):
            if done_words and not self.closing:
                self.note(done_words)
            self.refresh_state()

        def failed(error):
            if not self.closing:
                self.note(ui_vms.words(error), 6)
                self.refresh_state()            # "Starting…" does not stay for ever
            return False
        self.ctx.run(go, done, failed)

    def start(self):
        self.show_state("Starting %s…" % self.name, "", busy=True)
        self.run(lambda m, n: m.start(n))

    def toggle_pause(self):
        if self.state == "paused":
            self.run(lambda m, n: m.resume(n))
        elif self.state == "running":
            self.run(lambda m, n: m.pause(n))

    def power_menu(self, button):
        on = self.state in ("running", "paused")
        ui_vms.menu_at(button, [
            ("Shut down", lambda: self.run(lambda m, n: m.shutdown(n), "Asked the system to shut down"),
             self.state == "running", "system-shutdown-symbolic"),
            ("Restart", lambda: self.run(lambda m, n: m.reboot(n), "Asked the system to restart"),
             self.state == "running", "system-reboot-symbolic"),
            ("Suspend", lambda: self.run(lambda m, n: m.suspend(n)), on, "system-hibernate-symbolic"),
            None,
            ("Force off", self.force_off, on or self.state == "stopping", None),
        ])

    def force_off(self):
        if kiteui.confirm(self, "Force %s off?" % self.name,
                          "Like pulling the plug: anything not saved inside the machine is lost.",
                          ok="Force off", destructive=True):
            self.run(lambda m, n: m.force_off(n))

    def take_snapshot(self):
        label = kiteui.ask_text(self, "Take a snapshot of %s" % self.name,
                                "What is running is kept too; the machine stops for a moment while its memory "
                                "is written." if self.state in ("running", "paused") else None,
                                value=time.strftime("Snapshot %-d %b %H:%M"), ok="Take snapshot")
        if label is None:
            return
        self.note("Taking the snapshot…", 30)
        self.run(lambda m, n: m.snapshots(n).take(label.strip() or None), "Snapshot taken")

    def keys_menu(self, button):
        items = []
        for entry in SEND_KEYS:
            if entry is None:
                items.append(None)
                continue
            label, keys = entry
            items.append((label, lambda k=keys: self.send_keys(k), self.display is not None))
        ui_vms.menu_at(button, items)

    def send_keys(self, names):
        if self.display is None:
            return
        keyvals = [Gdk.keyval_from_name(n) for n in names]
        self.display.send_keys(keyvals, SpiceClientGtk.DisplayKeyEvent.CLICK)

    # ---- SPICE ----
    def connect_spice(self):
        if SpiceClientGtk is None:
            self.show_state("The screen cannot be shown", "spice-gtk is missing (gir1.2-spiceclientgtk-3.0): %s"
                            % SPICE_ERROR)
            return
        if self.connecting:
            return
        self.connecting = True
        self.connect_gen += 1
        gen = self.connect_gen
        self.show_state("Connecting to the screen…", "", busy=True)

        def work():
            return self.manager.open_graphics_fd(self.name)

        def done(fd):
            self.connecting = False
            if self.closing or gen != self.connect_gen:
                os.close(fd)
                return
            session = SpiceClientGLib.Session()
            session.set_property("enable-audio", True)
            session.set_property("enable-usbredir", True)
            gtk_session = SpiceClientGtk.GtkSession.get(session)
            gtk_session.set_property("auto-clipboard", True)
            gtk_session.set_property("auto-usbredir", False)
            # Spice.Session and Spice.Channel have connect() methods of their
            # own (to the server): signals go through GObject's
            GObject.Object.connect(session, "channel-new", self.on_channel_new)
            GObject.Object.connect(session, "channel-destroy", self.on_channel_destroy)
            self.session = session
            if not session.open_fd(fd):
                os.close(fd)
                self.session = None
                self.show_state("The screen cannot open", "SPICE refused the connection.", again=self.connect_spice)
                return
            self.set_buttons(self.state)

        def failed(error):
            self.connecting = False
            if not self.closing:
                self.show_state("The screen cannot open", ui_vms.words(error), again=self.connect_spice)
            return False
        self.ctx.run(work, done, failed)

    def on_channel_new(self, session, channel):
        GObject.Object.connect(channel, "open-fd", self.on_open_fd)
        if isinstance(channel, SpiceClientGLib.MainChannel):
            GObject.Object.connect(channel, "channel-event", self.on_main_event)
        elif isinstance(channel, SpiceClientGLib.DisplayChannel):
            if self.display is not None:
                return                                # one monitor
            cid = channel.get_property("channel-id")
            display = SpiceClientGtk.Display.new(session, cid)
            display.set_property("resize-guest", True)
            display.set_property("scaling", True)
            display.set_property("grab-keyboard", True)
            display.set_property("grab-mouse", False)
            display.connect("keyboard-grab", self.on_keyboard_grab)
            self.display = display
            child = self.screen_box.get_child()
            if child is not None:
                self.screen_box.remove(child)
            self.screen_box.add(display)
            display.show()
            self.stack.set_visible_child_name("screen")
            display.grab_focus()
        elif isinstance(channel, SpiceClientGLib.UsbredirChannel):
            self.ensure_usb_widget()

    def on_open_fd(self, channel, _with_tls):
        gen = self.connect_gen

        def work():
            return self.manager.open_graphics_fd(self.name)

        def done(fd):
            if self.closing or gen != self.connect_gen or self.session is None:
                os.close(fd)
                return
            channel.open_fd(fd)

        def failed(error):
            print("kite-machines: a SPICE channel could not open: %s" % error)
            return False
        self.ctx.run(work, done, failed)

    def on_main_event(self, _channel, event):
        if event in (SpiceClientGLib.ChannelEvent.CLOSED, SpiceClientGLib.ChannelEvent.ERROR_CONNECT,
                     SpiceClientGLib.ChannelEvent.ERROR_IO, SpiceClientGLib.ChannelEvent.ERROR_LINK):
            # the machine stopped, or QEMU went away: libvirt's event says which
            self.disconnect_spice()
            if not self.closing:
                self.refresh_state()

    def on_channel_destroy(self, _session, channel):
        if isinstance(channel, SpiceClientGLib.DisplayChannel) and self.display is not None:
            if channel.get_property("channel-id") == self.display.get_property("channel-id"):
                self.drop_display()

    def drop_display(self):
        if self.display is not None:
            self.keep_last_frame()
            parent = self.display.get_parent()
            if parent is not None:
                parent.remove(self.display)
            self.display.destroy()
            self.display = None
        self.on_keyboard_grab(None, False)

    def keep_last_frame(self):
        """The screen's last picture becomes the machine's thumbnail (shown
        on the state page and the tiles): nothing has to wake the machine
        later to fetch one."""
        try:
            pixbuf = self.display.get_pixbuf()
        except Exception:                         # noqa: BLE001
            pixbuf = None
        if pixbuf is None or self.uuid is None:
            return
        width = 2 * ui_vms.DETAIL_W
        if pixbuf.get_width() > width:
            pixbuf = pixbuf.scale_simple(width, max(1, int(pixbuf.get_height() * width / float(pixbuf.get_width()))),
                                         2)            # GdkPixbuf.InterpType.BILINEAR
        self.state_thumb.set_picture(pixbuf)
        ui_vms.save_thumb(pixbuf, ui_vms.thumb_path(self.uuid))

    def disconnect_spice(self):
        self.connect_gen += 1
        self.drop_display()
        if self.usb_widget is not None:
            self.usb_pop.remove(self.usb_widget)
            self.usb_widget.destroy()
            self.usb_widget = None
        if self.session is not None:
            session, self.session = self.session, None
            try:
                SpiceClientGLib.Session.disconnect(session)
            except Exception as e:                # noqa: BLE001
                print("kite-machines: SPICE disconnect: %s" % e)
        self.connecting = False

    def ensure_usb_widget(self):
        if self.usb_widget is not None or self.session is None:
            return
        widget = SpiceClientGtk.UsbDeviceWidget.new(self.session, None)
        widget.set_margin_top(12)
        widget.set_margin_bottom(12)
        widget.set_margin_start(12)
        widget.set_margin_end(12)
        widget.set_size_request(320, -1)
        self.usb_widget = widget
        self.usb_pop.add(widget)
        widget.show_all()
        self.usb_button.set_sensitive(True)

    def on_keyboard_grab(self, _display, grabbed):
        self.grabbed = bool(grabbed)
        self.grab_hint.set_visible(self.grabbed and not self.full)

    # ---- window ----
    def on_key(self, _w, event):
        mods = event.state & Gtk.accelerator_get_default_mod_mask()
        if (mods == (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.MOD1_MASK)
                and event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)):
            self.toggle_full()
            return True
        return False

    def toggle_full(self):
        if self.full:
            self.unfullscreen()
        else:
            self.fullscreen()

    def on_window_state(self, _w, event):
        full = bool(event.new_window_state & Gdk.WindowState.FULLSCREEN)
        if full != self.full:
            self.full = full
            self.grab_hint.set_visible(self.grabbed and not full)
            if self.hint_source:
                GLib.source_remove(self.hint_source)
                self.hint_source = 0
            if full:
                self.full_hint.show()

                def hide():
                    self.hint_source = 0
                    self.full_hint.hide()
                    return False
                self.hint_source = GLib.timeout_add_seconds(3, hide)
            else:
                self.full_hint.hide()
        return False

    def on_destroy(self, *_a):
        self.closing = True
        for source in (self.hint_source, self.toast_source):
            if source:
                GLib.source_remove(source)
        self.hint_source = self.toast_source = 0
        if self.token is not None and self.manager is not None:
            self.manager.unwatch(self.token)
            self.token = None
        self.disconnect_spice()
