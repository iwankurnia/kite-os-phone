"""The setup app walked page by page, off screen (Gtk.OffscreenWindow:
nothing shows on any desktop), with the real helper working on a scratch
root and stand-ins for nmcli, kite-update, dpkg-query and the hardware.
Skipped where there is no display to draw with (the CI container).

KITE_SETUP_SHOTS=DIR saves a PNG of every page there.
"""
import json
import os
import shlex
import sys
import time

import fixture

sys.path.insert(0, os.path.join(fixture.REPO, "tests", "shell"))
import test_greeter_mockgreetd as mockgreetd  # noqa: E402

# the accounts the walks make, with the passwords they type
mockgreetd.ACCOUNTS.update({"sam": [("secret", "Password: ", "rahasia")],
                            "siti": [("info", "Welcome", None), ("secret", "Password: ", "x")]})
SESSION = "[Desktop Entry]\nName=KiteOS\nExec=/usr/lib/kite/shell/kite-session\nType=Application\nDesktopNames=KiteOS\n"

W, H = 1366, 768
SHOTS = os.environ.get("KITE_SETUP_SHOTS", "")
WIFI = (":90:WPA2:Rumah-5G\n:62:WPA1 WPA2:Rumah\n:40::Kopi Kenangan\n:35:WPA2 802.1X:Kantor\n"
        ":20:WPA2:Odd\\:Name \\\\ $(id)\n:55:WPA2:Rumah-5G\n:10:WPA2:\n")
UPDATES = {"state": "updates", "tag": "v2.8.0", "packages": [
    ["kite-shell", "2.1.71", "2.1.72"], ["kite-system", "1.5.13", "1.5.14"], ["kite-storage", "1.3.15", "1.3.16"],
    ["kite-phone", "1.3.18", "1.3.19"], ["kite-desktop", "2.0.0", "2.0.1"]]}


KEEP = []


def gtk():
    """Gtk, or None where nothing can be drawn."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk
    except (ImportError, ValueError):
        return None
    return Gtk if Gtk.init_check([])[0] else None


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(path, mode)


def environment(tmp, wired=False, face="1", finger="0", online_check=None, pen=True, intel=True, world="/"):
    root = fixture.make_root(tmp)
    rc = os.system("KITE_SETUP_ROOT=%s KITE_SETUP_BIN=%s python3 %s prepare >/dev/null 2>&1" % (
        shlex.quote(root), shlex.quote(fixture.make_bin(tmp)), shlex.quote(fixture.HELPER)))
    assert rc == 0
    bin_ = os.path.join(tmp, "bin")
    write(os.path.join(bin_, "nmcli-read"),
          "#!/bin/sh\ncase \"$*\" in\n  *wifi*) printf '%%s' %s ;;\n  *) printf '%%s' %s ;;\nesac\n" % (
              shlex.quote(WIFI if not wired else ""),
              shlex.quote("eth0:ethernet:connected:Wired 1\n" if wired else
                          "wlan0:wifi:disconnected:\neth0:ethernet:unavailable:\n")), 0o755)
    write(os.path.join(bin_, "kite-update-check"),
          "#!/bin/sh\nsleep 0.2\nprintf '%%s\\n' %s\n" % shlex.quote(json.dumps(online_check or UPDATES)), 0o755)
    write(os.path.join(bin_, "dpkg-query-standin"), "#!/bin/sh\necho 'kite-firewall ii '; echo 'kite-phone un '\n", 0o755)
    sysdir = os.path.join(tmp, "sys")
    os.makedirs(os.path.join(sysdir, "class/net/wlan0/wireless"), exist_ok=True)
    os.makedirs(os.path.join(sysdir, "drivers", "iwlwifi" if intel else "ath10k_pci"), exist_ok=True)
    os.makedirs(os.path.join(sysdir, "class/net/wlan0/device"), exist_ok=True)
    os.symlink(os.path.join(sysdir, "drivers", "iwlwifi" if intel else "ath10k_pci"),
               os.path.join(sysdir, "class/net/wlan0/device/driver"))
    proc = os.path.join(tmp, "proc")
    pen_block = ('I: Bus=0018\nN: Name="ELAN9008:00 04F3:2C82 Stylus"\nH: Handlers=event9\n'
                 'B: PROP=2\nB: EV=1b\nB: KEY=c03 1 0 0 0 0\nB: ABS=1000d000003\n\n') if pen else ""
    write(os.path.join(proc, "bus/input/devices"), pen_block + 'I: Bus=0011\nN: Name="AT keyboard"\n'
          'H: Handlers=sysrq kbd event0\nB: PROP=0\nB: EV=120013\nB: KEY=1\n\n')
    os.environ.update({
        "KITE_SETUP_STATE": os.path.join(tmp, "state.json"),
        "KITE_SETUP_HELPER": "%s %s" % (sys.executable, fixture.HELPER),
        "KITE_SETUP_ROOT": root, "KITE_SETUP_BIN": bin_,
        "KITE_SETUP_NMCLI": os.path.join(bin_, "nmcli-read"),
        "KITE_UPDATE": os.path.join(bin_, "kite-update-check"),
        "KITE_SETUP_DPKG": os.path.join(bin_, "dpkg-query-standin"),
        "KITE_SETUP_SYS": sysdir, "KITE_SETUP_PROC": proc,
        "KITE_SETUP_FACE": face, "KITE_SETUP_FINGER": finger,
        "KITE_SETUP_WORLD": world,
        "STANDIN_SLOW": "2",
        "KITE_OSK_SOUND": os.path.join(tmp, "no-sound.wav"),
        "KITE_AVATARS": os.path.join(root, "usr/share/kite/avatars"),
        "KITE_UI_CSS": os.path.join(fixture.PKG, "usr/share/kite/ui/kite-ui.css"),
        "KITE_SETUP_CSS": os.path.join(fixture.PKG, "usr/share/kite/shell/setup.css"),
        "KITE_LOCK_CSS": os.path.join(fixture.PKG, "usr/share/kite/shell/lock.css"),
    })
    write(os.path.join(tmp, "sessions", "kite.desktop"), SESSION)
    os.environ["KITE_SETUP_SESSIONS"] = os.path.join(tmp, "sessions")
    environment.greetd = mockgreetd.MockGreetd(os.path.join(tmp, "greetd.sock")).start()
    os.environ["GREETD_SOCK"] = environment.greetd.path
    background = "/var/lib/kite/login-background.jpg"
    os.environ["KITE_SETUP_BACKGROUND"] = background if os.path.isfile(background) else \
        "/usr/share/backgrounds/kite/aurora.jpg"
    return root


class Walk:
    """One setup app in an off-screen window."""

    def __init__(self, Gtk, password=None, size=(W, H)):
        from kitesetup import app, view
        import kiteui
        self.Gtk = Gtk
        settings = Gtk.Settings.get_default()
        if os.path.isfile("/usr/share/icons/KiteOS/index.theme"):
            settings.set_property("gtk-icon-theme-name", "KiteOS")
        settings.set_property("gtk-font-name", "Inter 10")
        kiteui.init("kite-setup-test")
        view.load_css()
        self.quits = 0
        self.window = Gtk.OffscreenWindow()
        self.window.set_default_size(*size)
        self.window.set_size_request(*size)
        self.app = app.Setup(self.window, quit=self.quit, events=False)
        self.window.show_all()
        self.app.password = password
        self.app.start()
        self.pump(0.3)

    def quit(self):
        self.quits += 1

    def pump(self, seconds=0.0, until=None, limit=20.0):
        from gi.repository import GLib
        ctx = GLib.MainContext.default()
        end = time.time() + seconds
        stop = time.time() + limit
        while True:
            while ctx.pending():
                ctx.iteration(False)
            if until is not None:
                if until():
                    return True
                if time.time() > stop:
                    raise AssertionError("waited %.0f s for %s" % (limit, until))
            elif time.time() >= end:
                return True
            time.sleep(0.01)

    @property
    def page(self):
        return self.app.current

    def shot(self, name):
        if not SHOTS:
            return
        os.makedirs(SHOTS, exist_ok=True)
        frosted = self.app.frame.backdrop
        try:
            self.pump(until=lambda: frosted.frosted is not None or not frosted.path, limit=30)
        except AssertionError:
            pass
        self.pump(0.4)
        self.window.queue_draw()
        self.pump(0.2)
        self.window.get_pixbuf().savev(os.path.join(SHOTS, name + ".png"), "png", [], [])

    def visible_words(self):
        """Every label shown on the card (what OCR would read), in order."""
        out = []

        def walk(widget):
            if not widget.get_visible() or not widget.get_child_visible():
                return
            if isinstance(widget, self.Gtk.Label) and widget.get_text():
                out.append(widget.get_text())
            if isinstance(widget, self.Gtk.Button) and widget.get_label():
                out.append(widget.get_label())
            if isinstance(widget, self.Gtk.Container):
                for child in widget.get_children():
                    walk(child)
        walk(self.app.frame)
        return out

    def buttons(self):
        f = self.app.frame
        return [b.get_label() for b in (f.back, f.skip, f.primary) if b.get_visible()]

    def next(self):
        assert self.app.frame.primary.get_visible() and self.app.frame.primary.get_sensitive(), self.page.id
        self.app.frame.primary.clicked()
        self.pump(0.1)

    def close(self):
        # Hidden and kept, not destroyed: destroying an off-screen window
        # that held these widgets crashed GTK (a segfault in the test run).
        self.window.hide()
        KEEP.append(self)
        self.pump(0.1)


def wait_page(walk, page_id, limit=20):
    try:
        walk.pump(until=lambda: walk.page.id == page_id and not walk.app.frame.spinner.get_visible(), limit=limit)
    except AssertionError:
        raise AssertionError("waited for page %s; on %s, the bar says %r" % (
            page_id, walk.page.id, walk.app.frame.status.get_text()))


def test_full_walk_online(tmp):
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    root = environment(tmp)
    walk = Walk(Gtk)
    try:
        # Region
        assert walk.page.id == "region" and walk.buttons() == ["Next"]
        region = walk.page
        region.chooser.choose("ID")
        walk.pump(0.1)
        assert walk.app.frame.title.get_text() == "Is this the right country or region?"
        walk.shot("10-setup-region")
        region.chooser.search.set_text("king")
        walk.pump(0.2)
        walk.shot("10a-setup-region-search")
        region.chooser.search.set_text("indo")
        walk.pump(0.1)
        region.chooser.search.activate()                # Enter picks the first match
        assert region.chooser.chosen == "ID"
        region.chooser.search.set_text("")
        walk.pump(0.1)
        region.chooser.search.activate()                # Enter in an empty box = Next
        walk.pump(0.1)
        assert walk.app.state["country"] == "ID"
        # Language and formats
        wait_page(walk, "language")
        walk.pump(until=lambda: walk.page.fields is not None)
        assert walk.app.state["zone"] == "Asia/Jakarta" and walk.app.state["formats"] == "id_ID.UTF-8"
        assert walk.app.state["language"] == "en_GB.UTF-8"
        words = walk.visible_words()
        assert "English (United Kingdom)" in words and any(w.startswith("Jakarta (GMT+7") for w in words), words
        walk.shot("10b-setup-language")
        walk.page.open("zone")
        walk.pump(0.2)
        assert walk.buttons() == ["Back"]
        walk.shot("10c-setup-zone-list")
        walk.page.choosers["zone"].choose("Asia/Jakarta")
        walk.pump(0.1)
        walk.next()
        # Keyboard: a new layout saves, quits and comes back at the same page
        wait_page(walk, "keyboard")
        walk.pump(until=lambda: len(walk.page.list.get_children()) > 1)
        walk.shot("11-setup-keyboard")
        row = next(r for r in walk.page.list.get_children() if r.key == "gb")
        walk.page.list.emit("row-activated", row)
        walk.pump(until=lambda: walk.quits == 1, limit=20)
        assert 'XKBLAYOUT="gb"' in fixture.read(root, "etc/default/keyboard")
        assert walk.app.state["page"] == "keyboard" and walk.app.state["layouts"] == ["gb"]
    finally:
        walk.close()
    walk = Walk(Gtk)
    try:
        wait_page(walk, "keyboard")
        walk.pump(until=lambda: len(walk.page.list.get_children()) > 1)
        ticked = [r.key for r in walk.page.list.get_children() if r.tick.get_visible()]
        assert ticked == ["gb"], ticked
        assert walk.window.get_focus() is walk.page.test
        walk.next()
        # Network
        wait_page(walk, "network")
        walk.pump(until=lambda: walk.page.found, limit=10)
        names = [n["ssid"] for n in walk.page.found]
        assert names[0] == "Rumah-5G" and "Odd:Name \\ $(id)" in names and names.count("Rumah-5G") == 1
        assert walk.buttons() == ["Back", "I don’t have internet", "Next"]
        assert not walk.app.frame.primary.get_sensitive()
        walk.page.pick("Rumah-5G")
        walk.pump(0.1)
        walk.page.password.set_text("katasandi1")
        walk.page.password.grab_focus_without_selecting()
        walk.page.password.set_position(-1)
        walk.page.look()                                # the list comes again while somebody types
        walk.pump(until=lambda: not walk.page.looking)
        assert walk.window.get_focus() is walk.page.password and not walk.page.password.get_selection_bounds()
        assert walk.page.password.get_text() == "katasandi1" and walk.page.selected == "Rumah-5G"
        walk.shot("12-setup-network")
        walk.page.connect_selected()
        walk.pump(until=lambda: "Connected to Rumah-5G." == walk.app.frame.status.get_text(), limit=20)
        files = os.listdir(os.path.join(root, "etc/NetworkManager/system-connections"))
        assert len(files) == 1
        walk.app.on_net({"State": 70, "PrimaryConnectionType": "802-11-wireless"})
        walk.pump(0.2)
        assert walk.app.online and walk.buttons() == ["Back", "Next"]
        walk.next()
        # Updates: checked, installed, then Next
        walk.pump(until=lambda: walk.page.id == "updates")
        walk.pump(until=lambda: walk.page.phase != "checking", limit=10)
        assert walk.page.phase == "installing", (walk.page.phase, walk.page.words.get_text())
        assert walk.page.words.get_text() == "kite-shell 2.1.72 · kite-system 1.5.14 · 3 more"
        assert walk.buttons() == []
        walk.shot("13-setup-updates")
        walk.pump(until=lambda: walk.page.phase == "done", limit=20)
        assert walk.buttons() == ["Back", "Next"] and walk.app.frame.title.get_text() == "KiteOS is up to date"
        walk.shot("13b-setup-updates-done")
        walk.next()
        # Account
        wait_page(walk, "account")
        page = walk.page
        # Tab goes through the boxes in reading order, then to Back (and Next)
        from gi.repository import Gtk as G
        page.full.grab_focus()
        order = []
        for _n in range(5):
            walk.window.child_focus(G.DirectionType.TAB_FORWARD)
            order.append(walk.window.get_focus())
        # (an off-screen window moves the focus no further than the first button)
        assert order == [page.user, page.pw1, page.pw2, page.host, walk.app.frame.back], order
        page.full.grab_focus()
        page.full.set_text("Sam Taylor")
        assert page.user.get_text() == "sam" and page.host.get_text().startswith("sam-")
        page.pw1.set_text("rahasia")
        page.pw2.set_text("rahasiax")
        walk.next()
        assert walk.page.id == "account" and "not the same" in walk.app.frame.status.get_text()
        page.pw2.set_text("rahasia")
        page.on_picture(None, page.pictures.get_children()[3])
        walk.pump(0.1)
        assert walk.app.frame.status.get_text() == ""          # typing cleared the complaint
        walk.shot("14-setup-account")
        walk.app.show_keyboard(True)
        walk.pump(0.5)
        walk.shot("14b-setup-account-keyboard")
        walk.app.show_keyboard(False)
        walk.pump(0.3)
        page.pw2.activate()                                     # Enter in a box = Next
        wait_page(walk, "signin", limit=20)
        assert ":Sam Taylor:/home/sam:" in fixture.read(root, "etc/passwd")
        assert os.path.isfile(os.path.join(root, "var/lib/AccountsService/icons/sam"))
        # Sign-in (a face camera, no fingerprint reader)
        assert walk.app.frame.title.get_text() == "Sign in with your face?"
        assert walk.buttons() == ["Back", "Later", "Next"]
        walk.shot("15-setup-signin")
        walk.page.enrol("face")
        walk.pump(until=lambda: "face" in walk.page.added, limit=20)
        walk.next()
        wait_page(walk, "extras", limit=20)
        # the places are switched on only after greetd has had the password
        assert not [c for c in fixture.calls(tmp) if c["cmd"] == "kite-signin"]
        # Extras: a pen and Intel Wi-Fi here, the firewall already installed
        rows = {pkg: s.get_active() for pkg, s in walk.page.switches.items()}
        assert rows == {"kite-phone": True, "kite-firewall": True, "kite-notes": True,
                        "kite-machines": False, "kite-git-credentials": False,
                        "kite-wifi-channels": False}, rows
        assert not walk.page.switches["kite-firewall"].get_sensitive()
        walk.shot("16-setup-extras")
        walk.next()
        # Getting ready
        wait_page(walk, "ready")
        walk.pump(0.05)
        walk.shot("17-setup-ready")
        walk.pump(until=lambda: walk.quits == 1, limit=60)
        assert walk.app.state.get("finished")
        assert walk.app.state["extras"] == ["kite-phone", "kite-notes"]
        added = [c["args"] for c in fixture.calls(tmp) if c["cmd"] == "kite-update" and c["args"][:1] == ["--add"]]
        assert added == [["--add", "kite-phone"], ["--add", "kite-notes"]], added
        assert fixture.read(root, "etc/hostname") == "%s\n" % walk.app.state["host"]
        assert "LANG=en_GB.UTF-8" in fixture.read(root, "etc/default/locale")
        assert os.readlink(os.path.join(root, "etc/localtime")).endswith("Asia/Jakarta")
        # logged in through greetd with the typed password, KiteOS's session started
        mock = environment.greetd
        assert mock.started == ("sam", ["/usr/lib/kite/shell/kite-session"],
                                ["XDG_SESSION_TYPE=wayland", "XDG_SESSION_DESKTOP=kite",
                                 "XDG_CURRENT_DESKTOP=KiteOS"]), mock.started
        kinds = [k for k, _f in mock.log]
        assert kinds == ["create_session", "post_auth_message_response", "start_session"], mock.log
        uses = [c["args"] for c in fixture.calls(tmp) if c["cmd"] == "kite-signin"]
        assert ["face", "login", "on"] in uses and ["face", "admin", "off"] in uses
        assert not os.path.exists(os.path.join(root, "etc/kite/greetd.toml"))
        assert not os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
        assert "rahasia" not in open(os.environ["KITE_SETUP_STATE"]).read()
        mock.stop()
    finally:
        walk.close()


def test_offline_walk_skips_updates_signin_and_extras(tmp):
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    root = environment(tmp, face="0", finger="0", world=os.path.join(tmp, "root"))
    walk = Walk(Gtk)
    try:
        assert walk.page.id == "region" and walk.page.chooser.chosen == "GB"
        walk.next()
        wait_page(walk, "language")
        walk.pump(until=lambda: walk.page.fields is not None)
        assert walk.app.state["zone"] == "Europe/London" and walk.app.state["formats"] == "en_GB.UTF-8"
        walk.next()
        wait_page(walk, "keyboard")
        walk.next()
        wait_page(walk, "network")
        walk.pump(until=lambda: walk.page.found, limit=10)
        walk.app.frame.skip.clicked()
        wait_page(walk, "account")
        assert walk.app.state["offline"] is True
        walk.page.full.set_text("Siti Nur")
        walk.page.pw1.set_text("x")
        walk.page.pw2.set_text("x")
        walk.next()
        wait_page(walk, "ready", limit=20)
        walk.pump(until=lambda: walk.quits == 1, limit=60)
        assert not any(c["cmd"] == "kite-update" for c in fixture.calls(tmp))
        assert environment.greetd.started and environment.greetd.started[0] == "siti"
        assert not os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
        assert walk.buttons() == []
        environment.greetd.stop()
    finally:
        walk.close()


def test_wired_network_goes_straight_on_and_back_works(tmp):
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    environment(tmp, wired=True, world=os.path.join(tmp, "root"),
                online_check={"state": "current", "tag": "v2.8.0", "packages": [], "message": ""})
    json.dump({"page": "network", "country": "GB", "language": "en_GB.UTF-8", "formats": "en_GB.UTF-8",
               "zone": "Europe/London"}, open(os.environ["KITE_SETUP_STATE"], "w"))
    walk = Walk(Gtk)
    try:
        wait_page(walk, "network")
        walk.pump(until=lambda: walk.page.devices.get("wired"), limit=10)
        assert walk.app.frame.primary.get_sensitive() and walk.buttons() == ["Back", "Next"]
        assert "Connected by cable" in walk.visible_words()
        walk.shot("12b-setup-network-wired")
        walk.app.on_net({"State": 70, "PrimaryConnectionType": "802-3-ethernet"})
        walk.next()
        wait_page(walk, "updates")
        walk.pump(until=lambda: walk.page.phase == "done", limit=10)
        assert walk.page.words.get_text().startswith("KiteOS is up to date")
        walk.app.frame.back.clicked()
        wait_page(walk, "network")
        walk.app.frame.back.clicked()
        wait_page(walk, "keyboard")
    finally:
        walk.close()


def test_resume_after_a_power_cut_on_the_account_page(tmp):
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    environment(tmp, world=os.path.join(tmp, "root"))
    json.dump({"page": "account", "country": "GB", "offline": True, "full_name": "Sam Taylor", "user": "sammy",
               "host": "sammy-laptop"}, open(os.environ["KITE_SETUP_STATE"], "w"))
    walk = Walk(Gtk)
    try:
        assert walk.page.id == "account"
        assert walk.page.full.get_text() == "Sam Taylor" and walk.page.user.get_text() == "sammy"
        walk.page.full.set_text("Sam Taylor Jr")           # the user name was typed by hand: it stays
        assert walk.page.user.get_text() == "sammy"
        assert walk.page.pw1.get_text() == ""
    finally:
        walk.close()


def resumed_at_ready(tmp):
    """A scratch system where the account is made and setup stopped on
    Getting ready (a power cut): the password is gone with the app."""
    root = environment(tmp, world=os.path.join(tmp, "root"))
    env = fixture.helper_env(tmp)
    import subprocess
    r = subprocess.run([sys.executable, fixture.HELPER, "user", "sam", "Sam Taylor"], input=b"rahasia\n", env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert r.returncode == 0, r.stdout
    json.dump({"page": "ready", "country": "GB", "offline": True, "account_made": "sam", "host": "sam-pc",
               "language": "en_GB.UTF-8", "zone": "Europe/London"}, open(os.environ["KITE_SETUP_STATE"], "w"))
    return root


def test_resumed_without_the_password_finishes_and_leaves_it_to_the_login_screen(tmp):
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    root = resumed_at_ready(tmp)
    walk = Walk(Gtk)
    try:
        walk.pump(until=lambda: walk.quits == 1, limit=60)
        assert environment.greetd.log == [] and environment.greetd.started is None
        assert not os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
        assert fixture.read(root, "etc/hostname") == "sam-pc\n"
    finally:
        walk.close()
        environment.greetd.stop()


def test_greetd_refusing_the_password_still_finishes(tmp):
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    root = resumed_at_ready(tmp)
    walk = Walk(Gtk, password="not the password")
    try:
        walk.pump(until=lambda: walk.quits == 1, limit=60)
        mock = environment.greetd
        assert mock.started is None and ("create_session", {"username": "sam"}) in mock.log, mock.log
        assert not os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
        assert not os.path.exists(os.path.join(root, "etc/sudoers.d/kite-setup"))
    finally:
        walk.close()
        environment.greetd.stop()


def test_login_module_against_a_stand_in_greetd(tmp):
    """kitesetup/login.py alone (no display needed)."""
    from kitesetup import login
    mock = mockgreetd.MockGreetd(os.path.join(tmp, "g.sock")).start()
    os.environ["GREETD_SOCK"] = mock.path
    os.environ["KITE_SETUP_SESSIONS"] = os.path.join(tmp, "none")       # no sessions there: KiteOS's own
    try:
        try:
            login.authenticate("sam", "wrong")
            raise AssertionError("a wrong password was taken")
        except login.LoginFailed:
            pass
        attempt = login.authenticate("siti", "x")
        login.start(attempt)
        assert mock.started[0] == "siti" and mock.started[1] == ["/usr/lib/kite/shell/kite-session"]
        try:
            login.authenticate("twostep", "pw")         # a code after the password: not for setup
            raise AssertionError("a second question was answered")
        except login.LoginFailed:
            pass
    finally:
        mock.stop()


def test_the_card_fits_every_screen(tmp):
    """The card stays on the screen, above the corners' row and the on-screen keyboard, whatever is on it."""
    Gtk = gtk()
    if Gtk is None:
        print("     (skipped: no display)")
        return
    environment(tmp)
    from kitesetup import state, view
    for size, large in (((1366, 768), False), ((1024, 600), True), ((853, 480), False), ((853, 480), True),
                        ((800, 1280), True), ((720, 1280), False)):
        state.save({"country": "GB", "account_made": "sam", "page": "region"})
        walk = Walk(Gtk, size=size)
        walk.app.online = True
        walk.app.large.set_active(large)
        try:
            for keys in (False, True):
                walk.app.show_keyboard(keys)
                for page in ("region", "language", "keyboard", "network", "account", "signin", "extras"):
                    walk.app.go(page, animate=False)
                    walk.pump(0.25)
                    walk.app.frame.say("A computer name has only small letters, numbers and - (not at the start or the end), "
                                       "at most 63." if page == "account" else None)
                    walk.pump(0.25)
                    walk.shot("fit-%dx%d-%s-%s%s" % (size + ("large" if large else "plain", page, "-keys" if keys else "")))
                    card, frame = walk.app.frame.card.get_allocation(), walk.app.frame
                    x, y = frame.card.translate_coordinates(frame, 0, 0)
                    where = "%s at %s, large %s, keys %s: %d x %d at %d, %d" % (page, size, large, keys, card.width, card.height,
                                                                        x, y)
                    assert x >= 0 and y >= 0 and x + card.width <= size[0], where
                    assert y + card.height <= size[1] - frame.keys - view.CORNERS, where
                    assert walk.window.get_allocated_width() == size[0], where
        finally:
            walk.app.large.set_active(False)
            walk.close()
