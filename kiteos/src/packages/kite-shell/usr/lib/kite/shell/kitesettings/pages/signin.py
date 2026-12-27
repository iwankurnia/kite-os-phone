"""Settings > Sign-in options: a fingerprint and a face, as Windows 11's
Sign-in options show Windows Hello: one card per way in, which opens to set
it up, remove it, and choose where it is used.

The X11 desktop had two windows for this (kite-fingerprint-settings,
kite-face-settings); the page drives the same tools (see ../signin.py) with
the same rules: an administrator's password for every change to where a
method is used (pkexec, polkit org.kiteos.signin) and for installing or
changing face sign-in (org.kiteos.face); nothing is switched on until it is
switched on here; the password always works.

Nothing is read until the page is shown, and then once; nothing listens.
"""
import getpass
import signal
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import signin, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


def gather(user):
    return {"finger": signin.fingerprint_state(user), "face": signin.face_state(), "on": signin.places_on()}


class Method:
    """One card: a heading row that opens and closes, and the rows below it."""

    def __init__(self, page, key, icon, title):
        self.page = page
        self.card = kiteui.Card()
        self.open = False
        self.arrow = kiteui.icon_image("pan-down-symbolic")
        self.head = page.row(key, "", self.arrow, icon=icon, on_activate=self.toggle, title=title)
        self.card.add_row(self.head)
        self.rows = []
        self.switches = {}

    def toggle(self):
        if self.rows:
            self.set_open(not self.open)

    def set_open(self, open_):
        self.open = open_ and bool(self.rows)
        self.arrow.set_from_icon_name("pan-up-symbolic" if self.open else "pan-down-symbolic", Gtk.IconSize.BUTTON)
        self.arrow.set_visible(bool(self.rows))
        for row in self.rows:
            row.set_visible(self.open and not getattr(row, "idle", False))

    def clear(self):
        for row in self.rows:
            self.card.remove(row)
        self.rows = []
        self.switches = {}

    def add(self, row):
        row.set_no_show_all(False)
        row.show_all()
        self.card.add_row(row)
        self.rows.append(row)
        return row

    def place_rows(self, method, on, usable):
        """One switch per place; a place can always be switched off."""
        for place, title, note in signin.PLACES:
            switch = widgets.switch(place in on, lambda active, p=place: self.page.on_place(method, p, active))
            switch.set_sensitive(usable or place in on)
            self.switches[place] = switch
            self.add(kiteui.Row("Use it at the %s" % title.lower() if place != "admin" else "Use it for %s"
                                % title.lower(), note, control=switch))


class Page(BasePage):
    id = "signin"
    title = "Sign-in options"
    icon = "system-lock-screen-symbolic"
    keywords = ("fingerprint", "finger", "face", "camera", "infrared", "hello", "howdy", "login", "lock",
                "unlock", "sign in", "password", "biometric", "sudo")
    rows = (("fingerprint", "Fingerprint recognition", "finger reader enrol add"),
            ("face", "Facial recognition", "face camera infrared howdy"))

    def build(self):
        self.user = getpass.getuser()
        self.state = None
        self.busy = False
        self.enrolling = None           # fprintd-enroll while a finger is being added
        self.finger = Method(self, "fingerprint", signin.ICONS["fingerprint"], "Fingerprint recognition")
        self.face = Method(self, "face", signin.ICONS["face"], "Facial recognition (infrared camera)")
        self.result = widgets.note("")
        widgets.show(self.result, False)
        self.result.set_selectable(True)
        self.spinner = Gtk.Spinner()
        loading = Gtk.Box(spacing=10)
        loading.pack_start(self.spinner, False, False, 0)
        self.loading_label = kiteui.label("Looking at this computer…", "kite-muted")
        loading.pack_start(self.loading_label, False, False, 0)
        self.loading = loading
        ways = widgets.section("Ways to sign in", self.finger.card, self.face.card)
        footer = widgets.note("Your password always works too. Every change here asks for an administrator's "
                              "password.")
        return widgets.column(self.loading, ways, self.result, footer)

    def shown(self):
        if self.busy:
            return
        self.spinner.start()
        widgets.show(self.loading)
        self.later(lambda: gather(self.user), self.fill)

    def hidden(self):
        """Nobody touches the reader for a page that is not there: the reader
        would wait for ever, awake."""
        self.spinner.stop()
        self.stop_enrol()

    def stop_enrol(self):
        if self.enrolling is not None:
            self.enrolling.terminate()          # fprintd lets go of the reader when its caller ends

    # ----------------------------------------------------------------- showing --
    def fill(self, state, keep_open=True):
        self.state = state
        self.spinner.stop()
        widgets.show(self.loading, False)
        self.fill_finger(state["finger"], state["on"]["fingerprint"])
        self.fill_face(state["face"], state["on"]["face"])
        for method in (self.finger, self.face):
            method.set_open(method.open if keep_open else False)

    def fill_finger(self, f, on):
        m = self.finger
        m.clear()
        if not f["reader"]:
            m.head.set_subtitle("This computer has no fingerprint reader KiteOS can use" if f.get("installed", True)
                                else "Fingerprint support (fprintd) is not installed")
        else:
            m.head.set_subtitle(("%s · " % f["name"] if f["name"] else "") + signin.finger_summary(f) + signin.used_words(on))
            free = [k for k, _l in signin.FINGERS if k not in f["fingers"]] or [signin.FINGERS[0][0]]
            choice = widgets.speak(widgets.dropdown(signin.FINGERS, free[0], None, width=190), "Finger")
            add = kiteui.pill_button("Add", suggested=not f["fingers"])
            add.connect("clicked", lambda _b: self.on_enrol(choice.get_active_id(), progress))
            box = widgets.buttons(choice, add)
            m.add(kiteui.Row("Add a fingerprint", signin.FINGER_ABOUT, control=box))
            waiting = Gtk.Spinner()
            stop = kiteui.pill_button("Cancel", compact=True)
            stop.connect("clicked", lambda _b: self.stop_enrol())
            progress = m.add(kiteui.Row("Touch the reader", None, control=widgets.buttons(waiting, stop)))
            progress.spinner = waiting
            progress.idle = True        # shown only while a finger is being added
            if f["fingers"]:
                remove = kiteui.pill_button("Remove", destructive=False)
                remove.connect("clicked", lambda _b: self.on_forget_fingers())
                m.add(kiteui.Row("Remove all my fingerprints", signin.finger_summary(f), control=remove))
        if f["reader"] or on:
            m.place_rows("fingerprint", on, f["reader"] and bool(f["fingers"]))
        m.set_open(m.open)
        if f["reader"]:
            progress.hide()             # shown while a finger is being added

    def fill_face(self, f, on):
        m = self.face
        m.clear()
        m.head.set_subtitle(signin.face_summary(f) + signin.used_words(on) if f["tool"] else "Face sign-in is not part of this system")
        if not f["tool"]:
            pass
        elif not f["installed"]:
            if f["ir"] is False:
                m.head.set_subtitle("This computer has no infrared camera")
                m.add(kiteui.Row("Why not an ordinary camera?", signin.FACE_NO_CAMERA))
            else:
                setup = kiteui.pill_button("Set up", suggested=True)
                setup.connect("clicked", lambda _b: self.face_job(
                    "Setting up. Where Howdy has to be downloaded and built this takes several minutes; "
                    "leave Settings open…", "install"))
                m.add(kiteui.Row("Set up face sign-in", signin.FACE_COST, control=setup))
        else:
            m.add(kiteui.Row("For convenience, not security", signin.FACE_WARNING,
                             icon=kiteui.icon_image("dialog-warning-symbolic", 20)))
            add = kiteui.pill_button("Add again" if f["face"] else "Add my face", suggested=not f["face"])
            add.set_sensitive(f["camera"])
            add.connect("clicked", lambda _b: self.face_job("Look straight at the camera…", "add"))
            m.add(kiteui.Row("Your face", "Added. Adding it again in other light helps it know you"
                             if f["face"] else "Look straight at the camera when asked", control=add))
        if f["installed"] or on:
            m.place_rows("face", on, f["installed"] and f["face"])
        if f["installed"]:
            # Howdy's three settings, folded away under one row
            arrow = kiteui.icon_image("pan-down-symbolic")
            tuning = []

            def fold():
                show = tuning[0].idle
                arrow.set_from_icon_name("pan-up-symbolic" if show else "pan-down-symbolic", Gtk.IconSize.BUTTON)
                for row in tuning:
                    row.idle = not show
                    row.set_visible(show)
            m.add(kiteui.Row("If it gives up too soon", "How long it looks, in how much light, how strictly",
                             control=arrow, on_activate=fold))
            spins = {}
            for key, title, note, low, high, step, digits in signin.TUNING:
                spin = Gtk.SpinButton.new_with_range(low, high, step)
                spin.set_digits(digits)
                spin.set_valign(Gtk.Align.CENTER)
                spins[key] = spin
                tuning.append(m.add(kiteui.Row(title, note, control=spin)))
            seconds, dark, strict = f["tuning"]
            spins["scan-time"].set_value(seconds)
            spins["dark"].set_value(dark)
            spins["strictness"].set_value(strict)
            apply = kiteui.pill_button("Apply")
            apply.connect("clicked", lambda _b: self.face_job(
                "", "set", "scan-time=%d" % spins["scan-time"].get_value_as_int(),
                "dark=%d" % spins["dark"].get_value_as_int(), "strictness=%.1f" % spins["strictness"].get_value()))
            tuning.append(m.add(kiteui.Row("Use these values", "Howdy reads them at the next sign-in",
                                           control=apply)))
            for row in tuning:
                row.idle = True
            if f["face"]:
                forget = kiteui.pill_button("Forget")
                forget.connect("clicked", lambda _b: self.face_job("", "clear"))
                m.add(kiteui.Row("Forget my face", "Face sign-in stops working for you until you add it again",
                                 control=forget))
            remove = kiteui.pill_button("Remove", destructive=False)
            remove.connect("clicked", lambda _b: self.face_job("Removing…", "remove"))
            m.add(kiteui.Row("Remove face sign-in", "Takes Howdy off this computer; every sign-in takes the "
                                                    "password", control=remove))
        m.set_open(m.open)

    def say(self, text):
        self.result.set_text(text.strip())
        widgets.show(self.result, bool(text.strip()))

    # ----------------------------------------------------------------- changes --
    def set_busy(self, busy):
        self.busy = busy
        for method in (self.finger, self.face):
            for row in method.rows:
                if row.control is not None:
                    row.control.set_sensitive(not busy)

    def after(self, words=""):
        """A change is done: show what the tool said, read everything again."""
        self.set_busy(False)
        self.say(words)
        if self.on_screen:
            self.later(lambda: gather(self.user), self.fill)

    def on_place(self, method, place, active):
        if self.busy:
            return
        self.set_busy(True)
        kiteui.run_async(lambda: signin.pkexec(signin.signin_tool(), method, place, "on" if active else "off",
                                               timeout=180),
                         lambda result: self.after("" if result[0] == 0 else result[1]))

    def face_job(self, waiting, *command):
        if self.busy:
            return
        self.set_busy(True)
        self.say(waiting)

        def done(result):
            words = result[1][-1500:]
            if "only black frames" in result[1]:
                words += "\n\n" + signin.FACE_DARK
            self.after(words)
        kiteui.run_async(lambda: signin.pkexec(signin.face_tool(), *command), done)

    def on_enrol(self, finger, progress):
        if self.busy or not finger:
            return
        self.set_busy(True)
        progress.title.set_text("Touch the reader with your %s" % signin.FINGER_NAMES[finger].lower())
        progress.set_subtitle("")
        progress.idle = False
        progress.control.set_sensitive(True)
        progress.show_all()
        progress.spinner.start()

        def step(words):
            progress.set_subtitle(words)
            return False

        def work():
            last = ""
            try:
                p = self.enrolling = subprocess.Popen(["fprintd-enroll", "-f", finger, self.user],
                                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for line in p.stdout:
                    words = signin.step_words(line)
                    if words:
                        last = words
                        GLib.idle_add(step, words)
                if p.wait() == -signal.SIGTERM:
                    last = "No finger was added."
            except OSError as e:
                last = str(e)
            self.enrolling = None
            GLib.idle_add(lambda: (progress.spinner.stop(), self.after(last), False)[2])
        threading.Thread(target=work, daemon=True).start()

    def on_forget_fingers(self):
        if self.busy or not kiteui.confirm(self.window, "Remove all your fingerprints?",
                                           "The fingerprint reader stops signing you in until you add a "
                                           "finger again.", ok="Remove", destructive=True):
            return
        self.set_busy(True)
        kiteui.run_async(lambda: signin.run_all(["fprintd-delete", self.user], timeout=30),
                         lambda result: self.after("Your fingerprints are removed." if result[0] == 0
                                                   else result[1]))
