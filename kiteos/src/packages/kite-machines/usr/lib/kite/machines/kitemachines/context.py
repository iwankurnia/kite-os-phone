"""What every page of the Machines window shares (GTK, but no widgets of its
own beyond the toast). One Context per main window.

    ctx.app, ctx.window
    ctx.prefs                    dict (kitemachines.prefs); ctx.save_prefs()
    ctx.containers()             the container engine client, or raises
                                 engine.Unavailable (its str() says why, in
                                 words for the person)
    ctx.reset_containers()       forget it (the engine was switched)
    ctx.vms()                    the virtual machine manager (virt.Manager),
                                 or raises virt.Unavailable
    ctx.show_page(page_id, **kw) go to a page (page.open(**kw) if given)
    ctx.toast(text, button=None, callback=None)
                                 a short message at the window's foot
    ctx.open_console(name)       the VM's screen in its own window
    ctx.open_uri(uri)            a link (a container's port) in the browser
    ctx.run(work, done=None, failed=None)
                                 kiteui.run_async: WORK in a thread, DONE or
                                 FAILED back on the main loop
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import prefs as prefs_mod  # noqa: E402


class Context:
    def __init__(self, app, window):
        self.app = app
        self.window = window
        self.prefs = prefs_mod.load()
        self._containers = None
        self._vms = None
        self.first_start()

    def first_start(self):
        """Once per account: point the docker command at Machines' engine,
        unless the person already chose something (kitemachines.dockerctx)."""
        if self.prefs.get("context_done") or not self.prefs.get("kite_context", True):
            return
        from . import dockerctx
        try:
            done = dockerctx.first_run(self.prefs.get("engine", "podman"))
        except OSError as e:                  # an unreadable ~/.docker/config.json: left alone
            print("kite-machines: docker context: %s" % e)
            done = "kept"
        self.prefs["kite_context"] = done == "set"
        self.prefs["context_done"] = True
        self.save_prefs()

    def save_prefs(self):
        try:
            prefs_mod.save(self.prefs)
        except OSError as e:
            self.toast("Could not save the settings: %s" % e.strerror)

    # ---- engines ----
    def containers(self):
        if self._containers is None:
            from . import engine
            self._containers = engine.connect(self.prefs.get("engine", "podman"))
        return self._containers

    def reset_containers(self):
        client, self._containers = self._containers, None
        close = getattr(client, "close", None)
        if close:
            close()

    def vms(self):
        if self._vms is None:
            from . import virt
            self._vms = virt.Manager()
        return self._vms

    # ---- the window ----
    def show_page(self, page_id, **kw):
        self.window.show_page(page_id, **kw)

    def toast(self, text, button=None, callback=None):
        toast = getattr(self.window, "toast_label", None) and getattr(self.window, "toast", None)
        if toast:
            toast(text, button, callback)
        else:                                   # no main window (yet): the session log
            print("kite-machines: %s" % text)

    def open_console(self, name):
        self.app.open_console(name)

    def open_uri(self, uri):
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error as e:
            self.toast("Could not open %s: %s" % (uri, e.message))

    def run(self, work, done=None, failed=None):
        return kiteui.run_async(work, done, failed)


def toast_bar():
    """The toast's widgets: (revealer, label, button)."""
    revealer = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_UP,
                            transition_duration=150, valign=Gtk.Align.END, halign=Gtk.Align.CENTER)
    box = Gtk.Box(spacing=12)
    kiteui.add_class(box, "kite-machines-toast")
    label = kiteui.label("", wrap=True)
    label.set_max_width_chars(60)
    button = kiteui.pill_button("")
    button.set_no_show_all(True)
    box.pack_start(label, True, True, 0)
    box.pack_end(button, False, False, 0)
    revealer.add(box)
    revealer.set_margin_bottom(16)
    return revealer, label, button
