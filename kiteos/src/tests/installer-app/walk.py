#!/usr/bin/python3
"""Walk every page of the real installer app, off-screen (Gtk.OffscreenWindow:
nothing is ever shown), for each computer the stand-in back end describes,
pressing the buttons and choosing as a person would, and check what each
page says and what plan the back end is handed. With SHOTS, a PNG of every
page is saved there (1366 x 768, the full-screen look; one of the window).

    walk.py REPO [SHOTS]

Needs a display (GTK must start; nothing is put on it). The caller points
HOME and XDG_* at a scratch folder first (tests/test-installer-app.sh).
"""
import json
import os
import sys
import tempfile

REPO = sys.argv[1]
SHOTS = sys.argv[2] if len(sys.argv) > 2 else None
SHELL = os.path.join(REPO, "packages/kite-shell/usr/lib/kite")
INSTALLER = os.path.join(REPO, "live/config/includes.chroot/usr/lib/kite/installer")
sys.path[:0] = [INSTALLER, SHELL + "/ui", SHELL + "/shell"]
os.environ["KITE_UI_CSS"] = os.path.join(REPO, "packages/kite-shell/usr/share/kite/ui/kite-ui.css")
os.environ["KITE_INSTALL_RUN"] = os.path.join(REPO, "tests/installer-app/fake-install-run")
os.environ["KITE_INSTALLER_LOCK"] = os.path.join(tempfile.gettempdir(), "kite-installer-test.lock")
os.environ.pop("KITE_SESSION_UID", None)

import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

if not Gtk.init_check(None)[0]:
    print("walk: no display: skipped")
    sys.exit(0)

import kiteui as ui  # noqa: E402
from kiteinstaller import app  # noqa: E402

ui.init("kite-install")
W, H = (int(n) for n in os.environ.get("KITE_WALK_SIZE", "1366x768").split("x"))
passed = failed = 0
SECRET = "correct horse battery staple"


def check(what, ok):
    global passed, failed
    if ok:
        passed += 1
        print("ok   " + what)
    else:
        failed += 1
        print("FAIL " + what)


def pump(until=None, seconds=10.0):
    end = GLib.get_monotonic_time() + int(seconds * 1e6)
    while GLib.get_monotonic_time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        if until is None or until():
            if until is None:
                for _ in range(30):
                    while Gtk.events_pending():
                        Gtk.main_iteration_do(False)
            return True
        GLib.usleep(10000)
    return False


class Walk:
    def __init__(self, computer, host="offscreen", size=(W, H), fail="", delay="0"):
        os.environ["KITE_FAKE_PROBE"] = computer
        os.environ["KITE_FAKE_FAIL"] = fail
        os.environ["KITE_FAKE_DELAY"] = delay
        self.out = tempfile.mkdtemp(prefix="kite-fake-out-")
        os.environ["KITE_FAKE_OUT"] = self.out
        self.inst = app.Installer(host, size)
        self.win = Gtk.OffscreenWindow()
        self.win.set_size_request(*size)
        self.win.set_default_size(*size)
        self.win.add(self.inst.build())
        if self.inst.full:
            # what the corner shows on a laptop (logind and UPower are not asked in a test)
            self.inst.set_network(("network-wireless-signal-good-symbolic", "Connected to Wi-Fi"))
            self.inst.set_battery((82, False, "battery-good-symbolic"))
            self.inst.add_power("restart")
            self.inst.add_power("shutdown")
        self.win.show_all()
        pump()
        pump(lambda: self.inst.probe is not None or self.inst.probe_error is not None)

    def page(self):
        return self.inst.page_widgets[self.inst.current]

    def title(self):
        return self.page().kx_title

    def widgets(self, kind, root=None):
        found = []

        def walk(w):
            if isinstance(w, kind) and w.get_mapped():
                found.append(w)
            if isinstance(w, Gtk.Container):
                w.forall(walk)
        walk(root or self.page())
        return found

    def words(self):
        return [w.get_text() for w in self.widgets(Gtk.Label)]

    def button(self, label):
        for b in self.widgets(Gtk.Button):
            if isinstance(b, Gtk.RadioButton) or isinstance(b, Gtk.CheckButton):
                continue
            if b.get_label() == label or label in [w.get_text() for w in self.widgets(Gtk.Label, b)]:
                return b
        return None

    def press(self, label):
        b = self.button(label)
        if b is None or not b.get_sensitive():
            return False
        b.clicked()
        pump()
        return True

    def choose(self, title):
        for r in self.widgets(Gtk.RadioButton):
            if r.get_accessible().get_name() == title:
                if not r.get_sensitive():
                    return False
                r.set_active(True)
                pump()
                return True
        return False

    def tab_order(self):
        """What Tab reaches on this page, in order, worked out as GTK 3 does
        it (an off-screen window takes no real key focus): each container
        orders its children by their middle, top to bottom, then left to
        right; of a group of radio buttons only the chosen one is a stop."""
        order = []

        def name_of(w):
            name = w.get_accessible().get_name()
            if not name and isinstance(w, Gtk.Button):
                name = w.get_label()
                if not name:
                    labels = [lab.get_text() for lab in self.widgets(Gtk.Label, w)]
                    name = labels[0] if labels else None
            if isinstance(w, Gtk.Entry) and not name:
                name = w.get_placeholder_text()
            return "%s [%s]" % (name or "?", type(w).__name__.replace("Text", ""))

        def stop(w):
            if isinstance(w, Gtk.RadioButton):
                active = [r for r in w.get_group() if r.get_active()]
                return w.get_active() or not active or not active[0].get_mapped()
            return True

        def visit(w):
            if not (w.get_visible() and w.get_mapped() and w.is_sensitive()):
                return
            leaf = isinstance(w, (Gtk.Button, Gtk.Entry, Gtk.Switch, Gtk.Range, Gtk.ComboBox, Gtk.TextView))
            if leaf:
                if w.get_can_focus() or isinstance(w, Gtk.ComboBox):
                    if stop(w):
                        order.append(name_of(w))
                return
            if w.get_can_focus() and isinstance(w, Gtk.ListBoxRow):
                order.append(name_of(w))
            if isinstance(w, Gtk.Container):
                kids = [c for c in w.get_children() if c.get_visible() and c.get_mapped()]

                def key(c):
                    a = c.get_allocation()
                    x, y = c.translate_coordinates(w, 0, 0) or (a.x, a.y)
                    return (y + a.height // 2, x)
                for c in sorted(kids, key=key):
                    visit(c)
        visit(self.inst.root)
        return order

    def shot(self, name):
        if not SHOTS:
            return
        pump()
        # CSS transitions (a button turning sensitive, the stack's cross-fade)
        # take a moment of real time
        end = GLib.get_monotonic_time() + 450000
        while GLib.get_monotonic_time() < end:
            while Gtk.events_pending():
                Gtk.main_iteration_do(False)
            GLib.usleep(10000)
        pb = self.win.get_pixbuf()
        pb.savev(os.path.join(SHOTS, name + ".png"), "png", [], [])

    def install(self):
        if not self.press("Install"):
            return False
        return pump(lambda: self.inst.current in ("done", "failed") and not self.inst.installing, 30)

    def plan(self):
        with open(os.path.join(self.out, "plan.json")) as f:
            return json.load(f)

    def stdin(self):
        with open(os.path.join(self.out, "stdin")) as f:
            return f.read()

    def argv(self):
        with open(os.path.join(self.out, "argv")) as f:
            return f.read()

    def close(self):
        self.win.destroy()
        pump()


tabs = {}

# -------------------------------------------- Windows 11: alongside, encrypted --
w = Walk("windows")
check("welcome: title", w.title() == "Welcome to KiteOS")
check("welcome: language, keyboard layout, Try KiteOS banner, Next",
      {"Language for the installer", "Keyboard layout", "Variant"} <= set(w.words())
      and w.button("Try KiteOS") is not None and w.button("Next") is not None and w.button("Back") is None)
check("welcome: the corner shows the battery, Restart and Shut down; no dead Accessibility/Keyboard buttons",
      "82 %" in [lab.get_text() for lab in w.widgets(Gtk.Label, w.inst.root)]
      and w.button("Accessibility") is None and w.inst.power.get_visible())
tabs["Welcome"] = w.tab_order()
w.shot("01-welcome")
check("Next goes to Where", w.press("Next") and w.title() == "Where should KiteOS go?")
check("where: the three choices, alongside first and chosen",
      [r.get_accessible().get_name() for r in w.widgets(Gtk.RadioButton)] ==
      ["Install alongside Windows 11", "Erase the disk and install KiteOS", "Choose a partition"]
      and w.widgets(Gtk.RadioButton)[0].get_active())
check("where: the disk shown by its name and what is on it",
      "Samsung SSD 980 512GB · 512 GB" in w.words())
tabs["Where (one disk)"] = w.tab_order()
w.shot("02-where")
check("alongside → Share the disk", w.press("Next") and w.title() == "Share the disk")
scale = w.widgets(Gtk.Scale)[0]
adj = scale.get_adjustment()
check("share: the slider runs within kite_min..kite_max", adj.get_lower() == 20 * 1024 ** 3 and adj.get_upper() == 176e9)
adj.set_value(120e9)
pump()
check("share: the rows follow the slider", any(t.startswith("120 GB · at least") for t in w.words())
      and any(t.startswith("292 GB · 216 GB in use") for t in w.words()))
tabs["Share the disk"] = w.tab_order()
w.shot("03-share")
check("Share → Encrypt", w.press("Next") and w.title() == "Encrypt KiteOS?")
check("encrypt: off at first, Next allowed", not w.inst.encrypt_switch.get_active() and w.button("Next").get_sensitive())
w.inst.encrypt_switch.set_active(True)
pump()
check("encrypt on: Next waits for a passphrase", not w.button("Next").get_sensitive())
w.inst.pass1.set_text("short")
w.inst.pass2.set_text("short")
pump()
check("encrypt: a short passphrase is refused, in words", not w.button("Next").get_sensitive()
      and any("Too short" in t for t in w.words()))
w.inst.pass1.set_text(SECRET)
w.inst.pass2.set_text(SECRET + "x")
pump()
check("encrypt: two different passphrases are refused", not w.button("Next").get_sensitive()
      and any("not the same" in t for t in w.words()))
w.inst.pass2.set_text(SECRET)
pump()
check("encrypt: the same strong passphrase twice: Strong, Next allowed", w.button("Next").get_sensitive()
      and any(t.startswith("Strong · keyboard:") for t in w.words()))
tabs["Encrypt (on)"] = w.tab_order()
w.shot("04-encrypt")
check("Encrypt → Ready", w.press("Next") and w.title() == "Ready to install")
check("ready: the plain sentence, the start-up menu row, Install", any("Windows 11 will be shrunk to 292 GB" in t
                                                                      for t in w.words())
      and "Start-up menu" in w.words() and "Encrypted" in w.words() and w.button("Install") is not None)
tabs["Ready"] = w.tab_order()
w.shot("05-ready")
check("Back from Ready goes to Encrypt, the passphrase kept", w.press("Back") and w.title() == "Encrypt KiteOS?"
      and w.inst.pass1.get_text() == SECRET)
w.press("Next")
check("Install → the back end runs → Done", w.install() and w.title() == "KiteOS is installed")
plan = w.plan()
check("plan: alongside, the Windows partition, 120 GB in whole MiB, encrypted",
      plan["mode"] == "alongside" and plan["disk"] == "/dev/nvme0n1" and plan["encrypt"] is True
      and plan["shrink"] == {"partition": "/dev/nvme0n1p3", "kite_size": int(120e9) // 1048576 * 1048576})
check("the passphrase went only to stdin (first line), not in the plan or the command line",
      w.stdin() == SECRET + "\n" and SECRET not in json.dumps(plan) and SECRET not in w.argv())
check("the passphrase boxes are emptied once it is handed over", w.inst.pass1.get_text() == "")
check("done: Restart and Try KiteOS; the corner keeps only Shut down", w.button("Restart") is not None
      and w.button("Try KiteOS") is not None and not w.inst.power_buttons["restart"].get_visible()
      and w.inst.power_buttons["shutdown"].get_visible())
tabs["Done"] = w.tab_order()
w.shot("07-done")
w.press("Restart")
check("Restart asks for a restart (never done in a test)", getattr(w.inst, "power_requested", None) == "restart")
w.close()

# ------------------------------------------------- the Installing page itself --
w = Walk("windows", delay="0.25")
w.press("Next")
w.press("Next")
w.press("Next")
w.press("Next")
w.press("Install")
pump(lambda: w.inst.fraction >= 0.4, 20)
check("installing: progress and the current step shown while it runs", w.title() == "Installing KiteOS"
      and w.inst.installing and w.inst.progress.get_fraction() >= 0.4 and w.button("Back") is None)
check("installing: no Restart / Shut down in the corner while the disk is written", not w.inst.power.get_visible())
check("installing: the steps list in words", {"Sharing the disk", "Copying KiteOS", "Start-up menu",
                                             "Finishing"} <= set(w.words()))
tabs["Installing"] = w.tab_order()
w.inst.restart_after = False
w.shot("06-installing")
w.inst.quit()
check("installing: it cannot be closed or left", w.inst.installing)
pump(lambda: not w.inst.installing, 30)
w.close()

# --------------------------------------------- Windows 11: erase, not encrypted --
w = Walk("windows")
w.press("Next")
w.choose("Erase the disk and install KiteOS")
check("erase → Encrypt directly", w.press("Next") and w.title() == "Encrypt KiteOS?")
w.press("Next")
check("ready: everything on the disk will be erased",
      any(t.startswith("Everything on Samsung SSD 980 512GB (512 GB) will be erased") for t in w.words())
      and "Not encrypted" in w.words() and "Start-up menu" not in w.words())
w.shot("05b-ready-erase")
check("installed", w.install() and w.title() == "KiteOS is installed")
check("plan: erase, not encrypted, nothing on stdin", w.plan()["mode"] == "erase" and w.plan()["encrypt"] is False
      and w.stdin() == "")
w.close()

# --------------------------------------------- Windows 11: choose a partition --
w = Walk("windows")
w.press("Next")
w.choose("Choose a partition")
check("choose a partition → its page", w.press("Next") and w.title() == "Choose a partition")
radios = w.widgets(Gtk.RadioButton)
check("partition: none chosen at first, Next waits", not any(r.get_active() for r in radios)
      and not w.button("Next").get_sensitive())
check("partition: a partition too small cannot be chosen",
      [r.get_sensitive() for r in radios] == [True, False, True])
check("partition: space not in use is offered", w.choose("Space not in use · 99 GB"))
tabs["Choose a partition"] = w.tab_order()
w.shot("03c-partition")
w.press("Next")
w.press("Next")
w.install()
check("plan: the space not in use, by start and size", w.plan()["mode"] == "partition"
      and set(w.plan()["target"]) == {"free_start", "size"})
w.close()
w = Walk("windows")
w.press("Next")
w.choose("Choose a partition")
w.press("Next")
w.choose("nvme0n1p3 · 412 GB")
w.press("Next")
w.press("Next")
check("ready: the partition formatted for KiteOS", any("nvme0n1p3 (412 GB) will be erased" in t for t in w.words()))
w.install()
check("plan: an existing partition", w.plan()["target"] == {"partition": "/dev/nvme0n1p3"})
w.close()

# ---------------------------------------------- BitLocker: can't shrink --
w = Walk("bitlocker")
w.press("Next")
check("bitlocker: alongside offered and chosen", w.widgets(Gtk.RadioButton)[0].get_active())
check("bitlocker: Next → Can't shrink", w.press("Next") and w.title() == "Windows 11 can’t be shrunk yet")
check("can't shrink: the reason in words, the other ways, Next waits for a choice",
      any("BitLocker is on" in t for t in w.words()) and not w.button("Next").get_sensitive()
      and [r.get_accessible().get_name() for r in w.widgets(Gtk.RadioButton)] ==
      ["Erase the disk and install KiteOS", "Choose a partition"])
tabs["Can't shrink"] = w.tab_order()
w.shot("03b-cant-shrink")
w.choose("Erase the disk and install KiteOS")
check("can't shrink → erase → Encrypt", w.press("Next") and w.title() == "Encrypt KiteOS?")
check("Back twice reaches Where again", w.press("Back") and w.press("Back") and w.title() == "Where should KiteOS go?")
w.close()

# --------------------------------------------- an encrypted Linux: look first --
w = Walk("luks")
w.press("Next")
radios = w.widgets(Gtk.RadioButton)
check("encrypted Linux: nothing is chosen, Next waits",
      [r.get_accessible().get_name() for r in radios] == ["Erase the disk and install KiteOS", "Choose a partition"]
      and not any(r.get_active() for r in radios) and not w.button("Next").get_sensitive())
check("encrypted Linux: said what is there and what erasing removes",
      any("Encrypted Linux partition" in t for t in w.words())
      and "Removes an encrypted Linux partition and every file on this disk." in w.words())
tabs["Where (encrypted Linux)"] = w.tab_order()
w.shot("02d-where-luks")
w.choose("Erase the disk and install KiteOS")
check("encrypted Linux: erase once it is chosen", w.press("Next") and w.title() == "Encrypt KiteOS?")
w.close()

# ------------------------------------- room for KiteOS made in Windows before --
w = Walk("room")
w.press("Next")
w.press("Next")
adj = w.widgets(Gtk.Scale)[0].get_adjustment()
note = "KiteOS takes only room that is not in use yet. Windows 11 is not shrunk."
check("room made before: the slider starts at it, Windows is not shrunk",
      w.title() == "Share the disk" and adj.get_value() == 100 * 1024 ** 3 and note in w.words())
w.shot("03c-share-room")
adj.set_value(130 * 10 ** 9)
pump()
check("room made before: beyond it, the note says that Windows is shrunk for the rest",
      note not in w.words() and any("is shrunk for the rest" in t for t in w.words()))
adj.set_value(100 * 1024 ** 3)
w.press("Next")
w.press("Next")
check("room made before: Ready says that Windows stays as it is",
      any(t.startswith("Windows 11 stays as it is") for t in w.words()))
w.close()

# ------------------------------------------------------------- an empty disk --
w = Walk("empty")
w.press("Next")
check("empty disk: erase (chosen) and choose a partition only",
      [r.get_accessible().get_name() for r in w.widgets(Gtk.RadioButton)] ==
      ["Erase the disk and install KiteOS", "Choose a partition"] and w.widgets(Gtk.RadioButton)[0].get_active())
w.shot("02c-where-empty")
w.press("Next")
w.press("Next")
w.install()
check("plan: erase /dev/sda", w.plan()["disk"] == "/dev/sda" and w.plan()["mode"] == "erase")
w.close()

# ---------------------------------------------------------------- two disks --
w = Walk("two")
w.press("Next")
names = [r.get_accessible().get_name() for r in w.widgets(Gtk.RadioButton)]
check("two disks: both disks to choose from, then the choices", names[:2] ==
      ["Samsung SSD 980 512GB · 512 GB", "WDC WD10EZEX · 1.0 TB"] and "Install alongside Windows 11" in names)
tabs["Where (two disks)"] = w.tab_order()
w.shot("02b-where-two-disks")
w.choose("WDC WD10EZEX · 1.0 TB")
names = [r.get_accessible().get_name() for r in w.widgets(Gtk.RadioButton)]
check("two disks: the empty one chosen: erase and choose a partition", "Install alongside Windows 11" not in names
      and "Erase the disk and install KiteOS" in names)
w.press("Next")
w.press("Next")
check("ready: Windows stays on the other disk: the start-up menu offers it", "Start-up menu" in w.words())
w.install()
check("plan: the second disk", w.plan()["disk"] == "/dev/sda")
w.close()

# --------------------------------------------- no disk, a disk too small --
w = Walk("none")
w.press("Next")
check("no disk: says so, Look again works, Next waits", "No disk found" in w.words()
      and w.button("Look again") is not None and not w.button("Next").get_sensitive())
w.shot("09-no-disk")
w.close()
w = Walk("small")
w.press("Next")
check("a disk too small: says so", "No disk is big enough for KiteOS" in w.words())
w.close()

# ------------------------------------------------------------------- failed --
w = Walk("empty", fail="copy")
w.press("Next")
w.press("Next")
w.press("Next")
check("a failed install → the Failed page", w.install() and w.title() == "KiteOS could not be installed")
check("failed: the back end's message, where it stopped, Show the log, Restart, Try KiteOS",
      any("disk is full" in t for t in w.words()) and any("It stopped at “Copying KiteOS”" in t for t in w.words()) and w.button("Show the log") is not None
      and w.button("Restart") is not None and w.button("Try KiteOS") is not None)
w.press("Show the log")
view = w.widgets(Gtk.TextView)
buf = view[0].get_buffer() if view else None
check("Show the log shows what the back end printed", buf is not None and
      "No space left" in buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False))
tabs["Failed"] = w.tab_order()
w.shot("08-failed")
w.close()

# --------------------------------------------------------- as a window --
w = Walk("windows", host="window", size=(1040, 600))
check("window: no Try KiteOS banner (the desktop is right there), no corner", w.button("Try KiteOS") is None
      and not hasattr(w.inst, "corner"))
w.shot("10-window-welcome")
w.press("Next")
w.shot("10b-window-where")
w.close()

print("TAB ORDER")
for page, order in tabs.items():
    print("  %s: %s" % (page, " → ".join(order)))
print("%d checks, %d failed" % (passed + failed, failed))
sys.exit(1 if failed else 0)
