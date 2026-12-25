"""Settings > VPN: the VPN connections NetworkManager knows, on and off, and
adding one: import a file (WireGuard's .conf, which NetworkManager reads
itself, and the files of any VPN plug-in that is installed, OpenVPN's .ovpn
among them) or type a WireGuard VPN in by hand.

Adding goes through `nmcli connection import` (NetworkManager's own
importers, so a file is read exactly as nm-connection-editor would) and is
then set not to connect by itself, as Windows' VPNs. A VPN that asks for a
password or a one-time code each time is asked by the shell's secret agent
(kiteshell/secrets.py) when it is switched on.

libnm's client exists only while the page is on screen, as on the Network
page; nothing is polled.
"""
import os
import shutil
import tempfile

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import netconf, netdialogs, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

try:
    gi.require_version("NM", "1.0")
    from gi.repository import NM
    from .. import nmconn
except (ValueError, ImportError):
    NM = None
    nmconn = None

MAX_FILE = 1024 * 1024          # a VPN file is a few KB; anything this big is not one


def import_file(kind, path):
    """(ok, uuid or why) from `nmcli connection import`; the new connection
    is set not to connect by itself."""
    rc, out = util.run(["nmcli", "connection", "import", "type", kind, "file", path], timeout=60,
                       env=dict(os.environ, LC_ALL="C"))
    uuid = netconf.parse_import_uuid(out)
    if rc != 0 or uuid is None:
        return False, (out.strip().splitlines() or ["nmcli could not read the file"])[-1]
    util.run(["nmcli", "connection", "modify", uuid, "connection.autoconnect", "no"], timeout=30)
    return True, uuid


def add_wireguard(form):
    """Write FORM as a .conf in a private folder, import it, name it."""
    # the private key is in it: in memory (the session's own folder), not on the disk
    memory = os.environ.get("XDG_RUNTIME_DIR")
    folder = tempfile.mkdtemp(prefix="kite-wg-", dir=memory if memory and os.path.isdir(memory) else None)
    try:
        path = os.path.join(folder, netconf.interface_name(form["name"]) + ".conf")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(netconf.wireguard_conf(form))
        ok, found = import_file("wireguard", path)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if ok:
        util.run(["nmcli", "connection", "modify", found, "connection.id", form["name"].strip()], timeout=30)
    return ok, found


class Page(BasePage):
    id = "vpn"
    title = "VPN"
    icon = "network-vpn-symbolic"
    keywords = ("vpn", "wireguard", "openvpn", "ovpn", "tunnel", "remote", "office", "virtual private network",
                "import")
    rows = (("vpns", "VPN connections", "on off connect disconnect"),
            ("import", "Import a VPN file", "wireguard conf openvpn ovpn file"),
            ("wireguard", "Add a WireGuard VPN by hand", "wireguard keys endpoint"))

    def available(self):
        return NM is not None

    def build(self):
        self.client = None
        self.handlers = []
        self.queued = 0
        self.busy = {}              # uuid -> "Connecting…" while asked
        self.plugins = []
        self.message = Gtk.Box()
        widgets.show(self.message, False)
        self.list = kiteui.Card()
        self.list_section = self.anchor("vpns", widgets.section("VPN connections", self.list))
        import_button = kiteui.pill_button("Import…", compact=True)
        import_button.connect("clicked", self.on_import)
        wg_button = kiteui.pill_button("Add…", compact=True)
        wg_button.connect("clicked", self.on_wireguard)
        add = kiteui.Card()
        self.import_row = add.add_row(self.row("import", "", import_button, icon="document-open-symbolic"))
        add.add_row(self.row("wireguard", "Type in the keys and the server your VPN provider gave you",
                             wg_button, icon="network-vpn-symbolic"))
        self.add_section = widgets.section("Add a VPN", add)
        self.empty = Gtk.Box()
        widgets.show(self.empty, False)
        return widgets.column(self.message, self.empty, self.list_section, self.add_section)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        if NM is None:
            return
        self.plugins = nmconn.vpn_plugins()
        kinds = ["WireGuard (.conf)"] + [netconf.vpn_kind_words("vpn", s) for _n, s in self.plugins]
        self.import_row.set_subtitle("This computer reads: %s" % ", ".join(kinds))
        NM.Client.new_async(None, self.on_client)

    def on_client(self, _source, result):
        try:
            client = NM.Client.new_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.show_empty("The network service is not running", e.message)
            return
        if not self.on_screen:
            return
        self.client = client
        for signal in ("connection-added", "connection-removed", "notify::active-connections",
                       "active-connection-added", "active-connection-removed"):
            self.handlers.append((client, client.connect(signal, self.queue_refresh)))
        self.refresh()

    def hidden(self):
        if self.queued:
            GLib.source_remove(self.queued)
            self.queued = 0
        for obj, handler in self.handlers:
            try:
                obj.disconnect(handler)
            except TypeError:
                pass
        self.handlers = []
        self.client = None
        self.busy = {}

    # ----------------------------------------------------------------- showing --
    def queue_refresh(self, *_):
        if not self.queued and self.on_screen:
            self.queued = GLib.idle_add(self.refresh)

    def show_empty(self, title, text):
        for child in self.empty.get_children():
            self.empty.remove(child)
        self.empty.pack_start(kiteui.empty_state("network-vpn-symbolic", title, text), True, True, 0)
        widgets.show(self.empty)
        widgets.show(self.list_section, False)
        widgets.show(self.add_section, False)

    def say(self, text, kind=None):
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            close = kiteui.round_button("window-close-symbolic", "Dismiss", compact=True)
            close.connect("clicked", lambda *_: self.say(""))
            self.message.pack_start(kiteui.banner(text, kind, close), True, True, 0)
        widgets.show(self.message, bool(text))

    def refresh(self, *_):
        self.queued = 0
        if self.client is None or not self.on_screen:
            return False
        if not self.client.get_nm_running():
            self.show_empty("The network service is not running",
                            "NetworkManager has to be running to use a VPN.")
            return False
        widgets.show(self.empty, False)
        widgets.show(self.add_section)
        widgets.show(self.list_section)
        for ac in self.client.get_active_connections():
            if getattr(ac, "kite_watched", False):
                continue
            ac.kite_watched = True
            self.handlers.append((ac, ac.connect("notify::state", self.queue_refresh)))
        active = {ac.get_uuid(): ac for ac in self.client.get_active_connections()}
        vpns = sorted((c for c in self.client.get_connections() if nmconn.is_vpn(c)),
                      key=lambda c: (c.get_id() or "").lower())
        self.list.clear()
        if not vpns:
            self.list.add_row(kiteui.Row("No VPN yet", "Import the file your VPN provider or IT team gave "
                                         "you, or add a WireGuard VPN by hand.", icon="network-vpn-symbolic"))
        for conn in vpns:
            self.list.add_row(self.vpn_row(conn, active.get(conn.get_uuid())))
        self.list.show_all()
        return False

    def vpn_row(self, conn, ac):
        kind = netconf.vpn_kind_words(conn.get_connection_type(), nmconn.vpn_service(conn))
        state = ac.get_state() if ac is not None else None
        if state == NM.ActiveConnectionState.ACTIVATED:
            words, on = "Connected", True
            self.busy.pop(conn.get_uuid(), None)
        elif state == NM.ActiveConnectionState.ACTIVATING or conn.get_uuid() in self.busy:
            words, on = "Connecting…", True
        elif state == NM.ActiveConnectionState.DEACTIVATING:
            words, on = "Disconnecting…", False
        else:
            words, on = "Not connected", False
        switch = widgets.switch(on, lambda value, c=conn: self.on_switch(c, value))
        forget = kiteui.round_button("user-trash-symbolic", "Remove this VPN", compact=True)
        forget.connect("clicked", lambda *_: self.forget(conn))
        controls = widgets.buttons(forget, switch)
        row = kiteui.Row(conn.get_id() or kind, "%s · %s" % (kind, words), icon="network-vpn-symbolic",
                         control=controls)
        if state == NM.ActiveConnectionState.ACTIVATED:
            kiteui.add_class(row.get_child().get_children()[0], "kite-accent-icon")
        return row

    # ----------------------------------------------------------------- on, off --
    def on_switch(self, conn, on):
        if self.client is None:
            return
        self.say("")
        if on:
            self.busy[conn.get_uuid()] = True
            self.client.activate_connection_async(conn, None, None, None, self.on_activated, conn.get_id())
        else:
            for ac in self.client.get_active_connections():
                if ac.get_uuid() == conn.get_uuid():
                    self.client.deactivate_connection_async(ac, None, self.on_deactivated, conn.get_id())
        self.queue_refresh()

    def on_activated(self, client, result, name):
        try:
            client.activate_connection_finish(result)
        except GLib.Error as e:
            self.busy = {}
            if self.on_screen:
                self.say("“%s” could not connect: %s" % (name, net_error(e.message)), "error")
        self.queue_refresh()

    def on_deactivated(self, client, result, name):
        try:
            client.deactivate_connection_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("“%s” could not be switched off: %s" % (name, net_error(e.message)), "error")
        self.queue_refresh()

    def forget(self, conn):
        if not kiteui.confirm(self.window, "Remove “%s”?" % conn.get_id(),
                              "Its settings and keys are removed from this computer.", ok="Remove",
                              destructive=True):
            return
        conn.delete_async(None, self.on_deleted, None)

    def on_deleted(self, conn, result, _data):
        try:
            conn.delete_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("The VPN could not be removed: %s" % net_error(e.message), "error")
        self.queue_refresh()

    # ----------------------------------------------------------------- adding --
    def on_import(self, _button):
        installed = [name for name, _service in self.plugins]
        chooser = Gtk.FileChooserNative(title="Import a VPN file", transient_for=self.window,
                                        action=Gtk.FileChooserAction.OPEN, accept_label="Import")
        for name, patterns in netconf.import_filters(installed):
            wanted = Gtk.FileFilter()
            wanted.set_name(name)
            for pattern in patterns:
                wanted.add_pattern(pattern)
            chooser.add_filter(wanted)
        path = chooser.get_filename() if chooser.run() == Gtk.ResponseType.ACCEPT else None
        chooser.destroy()
        if not path:
            return
        try:
            if os.path.getsize(path) > MAX_FILE:
                raise OSError("the file is too large to be a VPN's settings")
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError as e:
            self.say("The file could not be read: %s" % e, "error")
            return
        kind = netconf.guess_vpn_type(os.path.basename(path), text, installed)
        if kind is None:
            self.say("“%s” is not a VPN file this computer can read. WireGuard files can always be "
                     "imported; other kinds need their NetworkManager plug-in." % os.path.basename(path), "warning")
            return
        self.say("Importing “%s”…" % os.path.basename(path))
        kiteui.run_async(lambda: import_file(kind, path), self.added,
                         lambda e: self.added((False, str(e))))

    def on_wireguard(self, _button):
        form = netdialogs.ask_wireguard(self.window)
        if form is None:
            return
        self.say("Adding “%s”…" % form["name"].strip())
        kiteui.run_async(lambda: add_wireguard(form), self.added, lambda e: self.added((False, str(e))))

    def added(self, result):
        ok, detail = result
        if not self.on_screen:
            return
        if ok:
            self.say("The VPN is added. Switch it on to connect.")
        else:
            self.say("The VPN could not be added: %s" % net_error(detail), "error")
        self.queue_refresh()


def net_error(text):
    """NetworkManager's error without its D-Bus prefix."""
    text = (text or "").strip()
    for prefix in ("GDBus.Error:", "Error:"):
        if text.startswith(prefix):
            text = text.split(":", 2)[-1].strip() if prefix == "GDBus.Error:" else text[len(prefix):].strip()
    return text or "unknown error"
