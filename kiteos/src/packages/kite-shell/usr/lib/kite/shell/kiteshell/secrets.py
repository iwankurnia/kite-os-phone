"""NetworkManager's password prompts (a secret agent). Part of kite-shell.

In KiteOS 1.x nm-applet answered when NetworkManager needed a password it
did not have: work Wi-Fi with a user name (802.1X: PEAP, TTLS, ...), a wired
network with 802.1X, a Wi-Fi password that is not stored, a VPN login or
one-time code. Desktop 2 left nm-applet out, so nobody answered and such a
connection failed in silence. This module is the agent:

* it registers with NetworkManager as a secret agent (libnm's
  NM.SecretAgentOld, identifier org.kiteos.shell, with VPN hints), again
  whenever NetworkManager restarts (libnm does that);
* when NetworkManager asks (and lets it ask the person), a card in the middle
  of the screen says which network wants what, with the fields it needs
  (user name, password, key, private-key password), "Remember this
  password" and Connect / Cancel;
* "Remember" stores the secret with the connection (system-owned, as
  Settings does for Wi-Fi passwords); otherwise it is used once and the
  connection is marked "ask every time";
* VPNs: the VPN plug-in's own auth dialog is asked which fields it needs
  (`--external-ui-mode`, as GNOME Shell does) and those are shown in the
  same card; a plug-in without that mode shows its own window.

Costs nothing while idle: a name on the system bus; nothing runs until
NetworkManager asks.
"""
import sys

from gi.repository import GLib

IDENTIFIER = "org.kiteos.shell"


def log(text):
    print("kiteshell.secrets: %s" % text, flush=True)


# ---------------------------------------------------------------- logic (no GTK, no libnm)

def field(setting, key, label, secret=True, value="", required=True):
    return {"setting": setting, "key": key, "label": label, "secret": secret,
            "value": value or "", "required": required}


def _wifi_name(conn):
    ssid = (conn.get("802-11-wireless") or {}).get("ssid")
    if isinstance(ssid, (bytes, bytearray)):
        return ssid.decode("utf-8", "replace")
    if isinstance(ssid, (list, tuple)):
        try:
            return bytes(ssid).decode("utf-8", "replace")
        except (TypeError, ValueError):
            return ""
    return ssid or ""


def network_name(conn):
    return _wifi_name(conn) or (conn.get("connection") or {}).get("id") or "the network"


def _eap_fields(conn):
    x = conn.get("802-1x") or {}
    eap = list(x.get("eap") or [])
    identity = field("802-1x", "identity", "User name", secret=False, value=x.get("identity", ""))
    if "tls" in eap and not any(m in eap for m in ("peap", "ttls", "fast", "pwd", "leap", "md5")):
        return [identity, field("802-1x", "private-key-password", "Private key password")]
    return [identity, field("802-1x", "password", "Password")]


def request(setting_name, conn, hints=(), again=False):
    """What to ask for. AGAIN: what was typed or saved did not work (NetworkManager
    wants new secrets), and the card says so. CONN is the connection as a dict of settings (what
    NM.Connection.to_dbus gives, unpacked). Returns {"title", "message",
    "fields", "kind"}; kind is "vpn" when the VPN plug-in has to be asked."""
    ctype = (conn.get("connection") or {}).get("type", "")
    name = network_name(conn)
    wired = ctype == "802-3-ethernet"
    if setting_name == "vpn" or ctype == "vpn":
        return {"kind": "vpn", "title": "Sign in to %s" % name,
                "message": "The VPN %s needs you to sign in." % name, "fields": []}
    title = "Sign in to the network" if wired else "Sign in to %s" % name
    fields = []
    if setting_name == "802-11-wireless-security":
        sec = conn.get("802-11-wireless-security") or {}
        mgmt = sec.get("key-mgmt", "")
        if sec.get("auth-alg") == "leap":
            fields = [field(setting_name, "leap-username", "User name", secret=False,
                            value=sec.get("leap-username", "")),
                      field(setting_name, "leap-password", "Password")]
        elif mgmt in ("wpa-psk", "sae", "wpa-none"):
            fields = [field(setting_name, "psk", "Password")]
        elif mgmt == "none":
            idx = int(sec.get("wep-tx-keyidx", 0) or 0)
            fields = [field(setting_name, "wep-key%d" % idx, "Key")]
        elif mgmt in ("wpa-eap", "ieee8021x", "wpa-eap-suite-b-192"):
            fields = _eap_fields(conn)
    elif setting_name == "802-1x":
        fields = _eap_fields(conn)
    elif setting_name == "pppoe":
        p = conn.get("pppoe") or {}
        fields = [field("pppoe", "username", "User name", secret=False, value=p.get("username", "")),
                  field("pppoe", "password", "Password")]
    elif setting_name == "gsm" and "pin" in (hints or ()):
        return {"kind": "plain", "title": "SIM card locked", "message": "That PIN was not right. After three wrong ones the card is blocked."
                if again else "Enter the SIM card's PIN to use mobile data.", "fields": [field("gsm", "pin", "PIN")]}
    elif setting_name in ("gsm", "cdma"):
        fields = [field(setting_name, "password", "Password")]
    elif setting_name == "wireguard":
        fields = [field("wireguard", "private-key", "Private key")]
    if not fields:
        for hint in hints or ():
            if hint and not hint.startswith("x-"):
                fields.append(field(setting_name, hint, hint.replace("-", " ").capitalize()))
    if not fields:
        fields = [field(setting_name, "password", "Password")]
    if any(not f["secret"] for f in fields):
        what = "a user name and password"
    elif fields[0]["key"].startswith("wep-key"):
        what = "its key"
    else:
        what = "a password"
    where = "The wired network %s" % name if wired else name
    message = "%s did not take %s. Check it and type it again." % (where, {
        "a user name and password": "this user name and password"}.get(what, what.replace("its", "this").replace("a ", "this "))) if again else \
        "%s asks for %s." % (where, what)
    return {"kind": "plain", "title": title, "message": message,
            "fields": fields}


def answers(fields, values):
    """{setting: {key: value}} from the fields and what was typed (by
    position)."""
    out = {}
    for f, value in zip(fields, values):
        out.setdefault(f["setting"], {})[f["key"]] = value
    return out


def ready(fields, values):
    return all(v for f, v in zip(fields, values) if f.get("required", True))


# ---- VPN plug-ins' auth dialogs ----

def auth_dialog_input(data, secrets):
    """What a VPN auth dialog reads on its standard input."""
    text = []
    for k, v in sorted((data or {}).items()):
        text.append("DATA_KEY=%s\nDATA_VAL=%s\n\n" % (k, v))
    for k, v in sorted((secrets or {}).items()):
        text.append("SECRET_KEY=%s\nSECRET_VAL=%s\n\n" % (k, v))
    text.append("DONE\n\n")
    return "".join(text)


def parse_external_ui(text):
    """The keyfile an auth dialog prints in --external-ui-mode:
    (title, message, [field]) with only the fields it says to ask."""
    groups, group = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            group = line[1:-1]
            groups.setdefault(group, {})
        elif "=" in line and group is not None:
            k, v = line.split("=", 1)
            groups[group][k.strip()] = v.strip()
    head = groups.pop("VPN Plugin UI", {})
    fields = []
    for key, g in groups.items():
        if g.get("ShouldAsk", "false").lower() != "true":
            continue
        label = (g.get("Label") or key).rstrip(":")
        fields.append(field("vpn", key, label, secret=g.get("IsSecret", "true").lower() == "true",
                            value=g.get("Value", "")))
    return head.get("Title", ""), head.get("Description", ""), fields


def parse_auth_output(text):
    """A plug-in's own dialog answers "key\\nvalue\\n" pairs, then a blank line."""
    lines = text.split("\n")
    out = {}
    i = 0
    while i + 1 < len(lines) and lines[i]:
        out[lines[i]] = lines[i + 1]
        i += 2
    return out


# ---------------------------------------------------------------- the agent

def _nm():
    import gi
    gi.require_version("NM", "1.0")
    from gi.repository import NM
    return NM


def make_agent_class():
    NM = _nm()

    class Agent(NM.SecretAgentOld):
        def __init__(self, owner):
            super().__init__(identifier=IDENTIFIER, auto_register=True,
                             capabilities=NM.SecretAgentCapabilities.VPN_HINTS)
            self.owner = owner

        def do_get_secrets(self, connection, connection_path, setting_name, hints, flags, callback, data=None):
            self.owner.ask(self, connection, connection_path, setting_name, list(hints or []), flags,
                           callback, data)

        def do_cancel_get_secrets(self, connection_path, setting_name):
            self.owner.cancel(connection_path, setting_name)

        def do_save_secrets(self, connection, connection_path, callback, data=None):
            callback(self, connection, None)          # nothing kept by the agent itself

        def do_delete_secrets(self, connection, connection_path, callback, data=None):
            callback(self, connection, None)

    return Agent


def agent_error(code, text):
    NM = _nm()
    return GLib.Error.new_literal(NM.SecretAgentError.quark(), text, int(code))


def unpack(connection):
    NM = _nm()
    try:
        return connection.to_dbus(NM.ConnectionSerializationFlags.ALL).unpack()
    except Exception:
        return {}


class Request:
    def __init__(self, agent, connection, path, setting_name, hints, flags, callback, data):
        self.agent, self.connection, self.path = agent, connection, path
        self.setting_name, self.hints, self.flags = setting_name, hints, flags
        self.callback, self.data = callback, data
        self.done = False
        self.process = None

    def reply(self, secrets=None, error=None):
        if self.done:
            return
        self.done = True
        variant = None
        if secrets is not None:
            variant = GLib.Variant("a{sa{sv}}", {
                s: {k: (GLib.Variant("a{ss}", v) if isinstance(v, dict) else GLib.Variant("s", v))
                    for k, v in keys.items()} for s, keys in secrets.items()})
        try:
            self.callback(self.agent, self.connection, variant, error)
        except Exception as e:
            log("answer: %s: %s" % (type(e).__name__, e))


pin_elsewhere = False           # a phone opens its SIM card itself (notification, Settings): no card about it here


class Secrets:
    def __init__(self, app):
        self.held = []
        self.app = app
        self.agent = None
        self.queue = []
        self.current = None
        self.dialog = None

    def start(self):
        try:
            Agent = make_agent_class()
            self.agent = Agent(self)
            self.agent.init_async(GLib.PRIORITY_DEFAULT, None, self.on_init)
        except Exception as e:
            log("no NetworkManager agent (%s: %s)" % (type(e).__name__, e))
        return self

    def on_init(self, agent, result):
        try:
            agent.init_finish(result)
            log("registered with NetworkManager" if agent.get_registered()
                else "waiting for NetworkManager")
        except GLib.Error as e:
            log("agent: %s" % e.message)

    def stop(self):
        for req in [self.current] + self.queue:
            if req is not None:
                req.reply(error=agent_error(_nm().SecretAgentError.AGENTCANCELED, "The desktop is closing"))
        self.queue = []
        self.current = None
        if self.dialog is not None:
            self.dialog.close()
        if self.agent is not None:
            try:
                self.agent.unregister(None)
            except Exception:
                pass

    # ---- requests ----
    def ask(self, agent, connection, path, setting_name, hints, flags, callback, data):
        NM = _nm()
        req = Request(agent, connection, path, setting_name, hints, flags, callback, data)
        if not flags & NM.SecretAgentGetSecretsFlags.ALLOW_INTERACTION:
            req.reply(error=agent_error(NM.SecretAgentError.NOSECRETS, "No secrets stored by the desktop"))
            return
        log("%s asks for %s" % (connection.get_id(), setting_name))
        if pin_elsewhere and setting_name == "gsm" and "pin" in req.hints:
            self.held.append(req)               # no answer: NetworkManager takes this one back and connects when the card is open,
            return                              # and "none" would keep it from trying again
        self.queue.append(req)
        self.next()

    def cancel(self, path, setting_name):
        NM = _nm()
        for req in self.queue + self.held:
            if req.path == path and req.setting_name == setting_name:
                (self.held if req in self.held else self.queue).remove(req)
                req.reply(error=agent_error(NM.SecretAgentError.AGENTCANCELED, "Cancelled"))
        req = self.current
        if req is not None and req.path == path and req.setting_name == setting_name:
            if req.process is not None:
                try:
                    req.process.force_exit()
                except Exception:
                    pass
            req.reply(error=agent_error(NM.SecretAgentError.AGENTCANCELED, "Cancelled"))
            self.finish()

    def next(self):
        if self.current is not None or not self.queue:
            return
        self.current = self.queue.pop(0)
        req = self.current
        conn = unpack(req.connection)
        what = request(req.setting_name, conn, req.hints,
                       bool(req.flags & _nm().SecretAgentGetSecretsFlags.REQUEST_NEW))
        if what["kind"] == "vpn":
            self.ask_vpn(req, conn, what)
        else:
            self.show(req, what)

    def finish(self):
        if self.dialog is not None:
            self.dialog.on_cancel = None
            self.dialog.close()
            self.dialog = None
        self.current = None
        GLib.idle_add(lambda: (self.next(), False)[1])

    # ---- VPN ----
    def ask_vpn(self, req, conn, what):
        """Ask the VPN plug-in's auth dialog: in external-UI mode it prints
        the fields to ask and ends; otherwise it shows its own window and
        prints "key\nvalue" pairs and a blank line, then waits for QUIT."""
        from gi.repository import Gio
        NM = _nm()
        vpn = conn.get("vpn") or {}
        service = vpn.get("service-type", "")
        info = None
        try:
            info = NM.VpnPluginInfo.list_find_by_service(NM.VpnPluginInfo.list_load(), service)
        except Exception:
            info = None
        dialog = info.lookup_property("GNOME", "auth-dialog") if info is not None else None
        if not dialog:
            log("no VPN plug-in for %s" % service)
            req.reply(error=agent_error(NM.SecretAgentError.NOSECRETS,
                                        "The VPN plug-in for %s is not installed" % service))
            self.finish()
            return
        external = (info.lookup_property("GNOME", "supports-external-ui-mode") or "").lower() in ("true", "yes", "1")
        cid = conn.get("connection") or {}
        argv = [dialog, "-u", cid.get("uuid", ""), "-n", cid.get("id", ""), "-s", service, "-i"]
        if req.flags & NM.SecretAgentGetSecretsFlags.REQUEST_NEW:
            argv.append("-r")
        for hint in req.hints:
            argv += ["-t", hint]
        if external:
            argv.append("--external-ui-mode")
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE
                                      | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            log("VPN auth dialog: %s" % e.message)
            req.reply(error=agent_error(NM.SecretAgentError.FAILED, e.message))
            self.finish()
            return
        req.process = proc
        stdin = proc.get_stdin_pipe()
        stdin.write_all(auth_dialog_input(vpn.get("data") or {}, vpn.get("secrets") or {}).encode(), None)
        reader = Gio.DataInputStream.new(proc.get_stdout_pipe())
        lines = []

        def give_up(text):
            req.reply(error=agent_error(NM.SecretAgentError.USERCANCELED, text))
            self.finish()

        def on_line(stream, result):
            if req.done:
                return
            try:
                line, _n = stream.read_line_finish_utf8(result)
            except GLib.Error as e:
                give_up(e.message)
                return
            if line is None:                                 # the dialog ended
                if external:
                    title, message, fields = parse_external_ui("\n".join(lines))
                    if not fields:
                        req.reply({"vpn": {"secrets": {}}})
                        self.finish()
                        return
                    asked = dict(what, fields=fields, message=message or what["message"])
                    req.process = None
                    self.show(req, asked, vpn=True)
                else:
                    give_up("Cancelled")
                return
            lines.append(line)
            if not external and line == "" and (len(lines) - 1) % 2 == 0:
                # pairs complete (or nothing at all): the answer is in
                got = parse_auth_output("\n".join(lines))
                try:
                    stdin.write_all(b"QUIT\n\n", None)
                except GLib.Error:
                    pass
                req.process = None
                if got:
                    req.reply({"vpn": {"secrets": got}})
                else:
                    req.reply(error=agent_error(NM.SecretAgentError.USERCANCELED, "Cancelled"))
                self.finish()
                return
            stream.read_line_async(GLib.PRIORITY_DEFAULT, None, on_line)

        if external:
            stdin.close(None)
        reader.read_line_async(GLib.PRIORITY_DEFAULT, None, on_line)

    # ---- the card ----
    def show(self, req, what, vpn=False):
        from gi.repository import Gtk
        from . import sysdialog
        fields = what["fields"]
        self.dialog = sysdialog.Dialog(self.app, "kite-secret-dialog")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        head = Gtk.Box(spacing=12)
        icon = Gtk.Image.new_from_icon_name("network-vpn-symbolic" if vpn else
                                            "network-wired-symbolic" if "wired" in what["message"].lower()
                                            else "network-wireless-symbolic", Gtk.IconSize.DND)
        icon.set_pixel_size(24)
        icon.set_valign(Gtk.Align.START)
        icon.get_style_context().add_class("kite-dialog-icon")
        head.pack_start(icon, False, False, 0)
        head.pack_start(sysdialog.heading(what["title"], what["message"]), True, True, 0)
        box.pack_start(head, False, False, 0)
        entries = []
        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        for f in fields:
            caption = Gtk.Label(label=f["label"], xalign=0)
            caption.get_style_context().add_class("kite-dialog-caption")
            form.pack_start(caption, False, False, 0)
            entry = Gtk.Entry(text=f["value"], activates_default=True)
            entry.get_style_context().add_class("kite-dialog-entry")
            entry.get_accessible().set_name(f["label"])
            if f["secret"]:
                entry.set_visibility(False)
                entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
                entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "view-reveal-symbolic")
                entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Show password")
                entry.connect("icon-press", self.on_peek)
            form.pack_start(entry, False, False, 0)
            entries.append(entry)
            if f is not fields[-1]:
                form.pack_start(Gtk.Box(height_request=6), False, False, 0)
        box.pack_start(form, False, False, 0)
        remember = Gtk.CheckButton(label="Remember this password")
        remember.set_active(True)
        remember.get_style_context().add_class("kite-dialog-check")
        if not vpn:
            box.pack_start(remember, False, False, 0)
        foot = Gtk.Box(spacing=8, homogeneous=True)
        connect = sysdialog.button("Connect", accent=True)
        connect.set_can_default(True)
        cancel = sysdialog.button("Cancel")
        foot.pack_start(connect, True, True, 0)
        foot.pack_start(cancel, True, True, 0)
        box.pack_start(foot, False, False, 4)

        def values():
            return [e.get_text() for e in entries]

        def refresh(*_a):
            connect.set_sensitive(ready(fields, values()))

        for e in entries:
            e.connect("changed", refresh)
        refresh()

        def on_connect(*_a):
            if not ready(fields, values()):
                return
            got = answers(fields, values())
            if vpn:
                req.reply({"vpn": {"secrets": got.get("vpn", {})}})
            else:
                req.reply(got)
                self.store(req, fields, got, remember.get_active())
            self.finish()

        def on_cancel(*_a):
            NM = _nm()
            req.reply(error=agent_error(NM.SecretAgentError.USERCANCELED, "Cancelled"))
            self.finish()

        connect.connect("clicked", on_connect)
        cancel.connect("clicked", on_cancel)
        self.dialog.on_cancel = on_cancel
        self.dialog.set_content(box)
        first = next((e for e, f in zip(entries, fields) if not f["value"]), entries[0] if entries else connect)
        self.dialog.present(focus=first)
        win = self.dialog.window
        if win is not None:
            win.set_default(connect)

    @staticmethod
    def on_peek(entry, _pos, _event):
        from gi.repository import Gtk
        show = not entry.get_visibility()
        entry.set_visibility(show)
        entry.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY,
                                      "view-conceal-symbolic" if show else "view-reveal-symbolic")
        entry.set_icon_tooltip_text(Gtk.EntryIconPosition.SECONDARY, "Hide password" if show else "Show password")

    def store(self, req, fields, got, remember):
        """Keep the secret with the connection, or mark it "ask every time".
        A user name typed here is kept either way."""
        NM = _nm()
        try:
            from . import quick
            client = quick.status().client or NM.Client.new(None)       # (making one holds the shell up)
            remote = client.get_connection_by_path(req.path)
        except Exception as e:
            log("cannot keep the answer (%s)" % e)
            return
        if remote is None:
            return
        try:
            conn = NM.SimpleConnection.new_clone(remote)
            for f in fields:
                setting = conn.get_setting_by_name(f["setting"])
                if setting is None:
                    continue
                value = got.get(f["setting"], {}).get(f["key"], "")
                if not f["secret"]:
                    setting.set_property(f["key"], value)
                    continue
                flags = NM.SettingSecretFlags.NONE if remember else NM.SettingSecretFlags.NOT_SAVED
                setting.set_secret_flags(f["key"], flags)
                setting.set_property(f["key"], value if remember else None)
            remote.update2(conn.to_dbus(NM.ConnectionSerializationFlags.ALL),
                           NM.SettingsUpdate2Flags.TO_DISK, None, None, self.on_stored, None)
        except Exception as e:
            log("cannot keep the answer (%s: %s)" % (type(e).__name__, e))

    @staticmethod
    def on_stored(remote, result, _data):
        try:
            remote.update2_finish(result)
        except GLib.Error as e:
            log("keeping the answer: %s" % e.message)


_part = None


def start(app):
    global _part
    _part = Secrets(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("secrets"))
