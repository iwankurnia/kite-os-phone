#!/usr/bin/python3
"""Taps text fields in programs of every toolkit and types on the phone's
keyboard: typing_toolkits.py OUT. Does it come, does what is typed arrive, does the
app make room, does it go, does it stay away when it should?"""
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, "/usr/lib/kite/mobile/kitemobile")
import keymodel as K  # noqa: E402
from inside import SILK, Session, make_look  # noqa: E402

results = []


def check(what, good, more=""):
    results.append(bool(good))
    print("%s %s %s" % ("ok  " if good else "FAIL", what, more if not good else ""), flush=True)
    return good


class Phone:
    def __init__(self, out, name, xwayland=False):
        self.out, self.name = out, name
        self.session = Session(xwayland=xwayland)
        self.session.settings("light", 1.0)
        if xwayland:
            answer = self.session.call("stipc/get_display")
            print("     displays: %s" % answer, flush=True)
            self.session.env["DISPLAY"] = str(answer.get("xwayland"))
        self.session.env["KITE_KEYBOARD_LOG"] = "1"
        self.board, self.top = self.session.keyboard(), 0

    def cost(self):
        """How long from the lift to the keyboard on the screen, and its memory."""
        self.session.tap(180, 100 + self.top)
        began = time.monotonic()
        while self.session.keyboard_top() is None and time.monotonic() - began < 2:
            time.sleep(0.004)
        took = (time.monotonic() - began) * 1000
        with open("/proc/%d/smaps_rollup" % self.board.pid, encoding="ascii") as f:
            pss = next(int(line.split()[1]) for line in f if line.startswith("Pss:"))
        print("     keyboard on the screen %d ms after the lift, %d MB (PSS)" % (took, pss // 1024), flush=True)
        time.sleep(0.4)

    def program(self, *command, **env):
        self.file = os.path.join(self.session.dir, "fields")
        self.session.start(list(command), FIELDS_OUT=self.file, **env)
        self.session.wait(lambda: any(v.get("title") == "Fields" and v.get("mapped") for v in
                                      self.session.call("window-rules/list-views")), 12, "%s did not open" % self.name)
        time.sleep(0.8)
        self.session.caught_up()
        view = next(v for v in self.session.call("window-rules/list-views") if v.get("title") == "Fields")
        self.top = view["geometry"]["y"]                # an app that knows nothing of the bars stands between them

    def fields(self):
        try:
            with open(self.file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def up(self, wanted=True, seconds=2.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if (self.session.keyboard_top() is not None) == wanted:
                time.sleep(0.25)
                return (self.session.keyboard_top() is not None) == wanted
            time.sleep(0.03)
        return False

    def tap(self, x, y, rest=0.35):
        """A tap at X, Y of the program's window."""
        self.session.tap(x, y + self.top)
        time.sleep(rest)

    def type(self, words, page=K.LETTERS, purpose=K.NORMAL):
        """Press the keys of WORDS where they are drawn."""
        top = self.session.keyboard_top()
        board = K.places(K.layout(page, purpose), 360, purpose=purpose)
        for letter in words:
            for line in board:
                for key, x, y, w, h in line:
                    if key.text == letter or (letter == "\b" and key.kind == K.BACK) or (letter == "\n" and key.kind == K.ENTER) or \
                            (letter == " " and key.kind == K.SPACE):
                        self.session.tap(x + w / 2, top + y + h / 2)
                        time.sleep(0.05)
        time.sleep(0.35)

    def press(self, name):
        """A key of the terminal's row."""
        top = self.session.keyboard_top()
        for key, x, y, w, h in K.places(K.layout(K.LETTERS), 360, purpose=K.TERMINAL)[0]:
            if name in (key.text, key.label):
                self.session.tap(x + w / 2, top + y + h / 2)
        time.sleep(0.15)

    def picture(self, what):
        self.session.picture(os.path.join(self.out, "%s-%s.png" % (self.name, what)))

    def end(self):
        text = self.session.log_text()
        self.session.close()
        print("     " + "\n     ".join(line[-160:] for line in text.splitlines() if line.startswith("kite-mobile-keyboard: ") or
                                       "xdg_" in line and "popup" not in line)[-5000:],
              flush=True)
        if "Traceback" in text:
            check("%s: an exception" % self.name, False, text[text.index("Traceback"):][:1800])


def toolkit(out, name, *command, xwayland=False, **env):
    phone = Phone(out, name, xwayland)
    try:
        phone.program(*command, **env)
        check("%s: nothing comes up by itself" % name, phone.session.keyboard_top() is None)
        phone.tap(180, 100)
        came = phone.up()
        check("%s: a tap into a field brings the keyboard" % name, came)
        phone.picture("tapped")
        if came:
            phone.type("hallo dia")
            check("%s: what is typed arrives" % name, phone.fields().get("first", "").lower() == "hallo dia", phone.fields())
            phone.type("\b")
            check("%s: Backspace takes a letter away" % name, phone.fields().get("first", "").lower() == "hallo di", phone.fields())
            check("%s: the window makes room" % name, phone.fields().get("height", 740) <= 740 - phone.top - K.height() + 2, phone.fields())
            top = phone.session.keyboard_top()
            phone.session.tap(330, top + 20)
            check("%s: the button on the strip puts it away" % name, phone.up(False))
            check("%s: the window has its height back" % name, phone.fields().get("height", 0) > 660, phone.fields())
            phone.cost()
            check("%s: a tap into the field that has the focus brings it again" % name, phone.up())
            phone.tap(180, 200)
            if name.startswith("Qt"):       # Qt 6.8 does not say that a button took the focus from a field
                phone.session.back()
                check("%s: Back sends it away" % name, phone.up(False))
            else:
                check("%s: a tap on something else sends it away" % name, phone.up(False))
        phone.tap(180, 600)
        came = phone.up()
        check("%s: a field at the foot, where the keyboard comes" % name, came)
        if came:
            phone.type("ya")
            check("%s: typed there too" % name, phone.fields().get("second", "").lower() == "ya", phone.fields())
        phone.picture("foot")
    except Exception as e:
        check("%s: %s" % (name, e), False)
        traceback.print_exc()
        phone.picture("error")
    phone.end()


def x11(out):
    """An X11 program cannot say that a field has the focus: the shell offers a
    button (Deaf, Toggle), and what is typed arrives as keys."""
    phone = Phone(out, "X11", xwayland=True)
    session = phone.session
    try:
        phone.program("python3", os.path.join(HERE, "typing", "fields.py"), "gtk3", GDK_BACKEND="x11")
        phone.tap(180, 100, 0.8)
        import subprocess
        answer = subprocess.run(["gdbus", "call", "--session", "--dest", "org.kiteos.Keyboard", "--object-path", "/org/kiteos/Keyboard",
                                 "--method", "org.freedesktop.DBus.Properties.Get", "org.kiteos.Keyboard", "Deaf"], env=session.env,
                                stdout=subprocess.PIPE, text=True).stdout
        check("X11: the keyboard knows that this program cannot tell", "true" in answer, answer)
        session.ask_keyboard("Toggle")
        came = phone.up()
        check("X11: the button brings it", came)
        if came:
            phone.type("hallo")
            check("X11: what is typed arrives as keys", phone.fields().get("first", "").lower() == "hallo", phone.fields())
        phone.picture("typed")
    except Exception as e:
        check("X11: %s" % e, False)
        traceback.print_exc()
        phone.picture("error")
    phone.end()


def kit(out):
    phone = Phone(out, "kit")
    session = phone.session
    try:
        app = session.app("kite-mobile-gallery fields")
        app.quiet(300)
        session.caught_up()
        check("kit: a page with fields does not bring it up", session.keyboard_top() is None)
        for name, purpose, words in (("Name", K.NAME, "ayu"), ("Email", K.EMAIL, "@"), ("Password", K.PASSWORD, "geheim")):
            session.tap(*app.find(name))
            if not check("kit: %s brings it" % name, phone.up()):
                session.tell(app)
            app.quiet()
            phone.type(words, K.first_page(purpose), purpose)
            if name == "Name":
                words = [w.get("text") for w in app.tree()["windows"][0]["widgets"] if w["type"] == "Entry"]
                check("kit: no capital in the middle of a name", any((w or "").endswith("Morganayu") for w in words), words)
            focus = [w["focus"] for w in app.tree()["windows"] if w["focus"]]
            top = session.keyboard_top()
            check("kit: the field %s stays in sight" % name, focus and focus[0][1] > 60 and focus[0][1] + focus[0][3] <= top - 12, (focus, top))
            phone.picture(name.lower())
        phone.type("\n", K.LETTERS, K.PASSWORD)      # Next: the field below, out of sight till now
        time.sleep(0.4)
        focus = [w["focus"] for w in app.tree()["windows"] if w["focus"]]
        top = session.keyboard_top()
        check("kit: Next brings the next field into sight", focus and top and focus[0][1] + focus[0][3] <= top, (focus, top))
        phone.type("+62", K.PAD, K.PHONE)
        words = [w.get("text") for w in app.tree()["windows"][0]["widgets"] if w["type"] == "Entry"]
        check("kit: a telephone number gets the dial", "+62" in words, words)
        phone.picture("phone")
        session.back()
        check("kit: Back closes only the keyboard", phone.up(False) and "Fields" in [
            w.get("text") for w in app.tree()["windows"][0]["widgets"]])
        app.end()
        app = session.app("kite-mobile-gallery ask")
        app.quiet(500)
        check("kit: a question for words brings it by itself", phone.up())
        phone.picture("ask")
        top = session.keyboard_top()
        rename = app.find("Rename")
        check("kit: the sheet stands on the keyboard with its buttons", rename[1] < top, (rename, top))
        session.touch(180, top + 20)
        for i in range(1, 12):
            time.sleep(0.016)
            session.touch(180, top + 20 + 8 * i)
        session.lift()
        check("kit: pulled down by its strip it goes", phone.up(False))
        app.end()
    except Exception as e:
        check("kit: %s" % e, False)
        traceback.print_exc()
        phone.picture("error")
    phone.end()


def terminal(out):
    phone = Phone(out, "terminal")
    session = phone.session
    try:
        app = session.app("kite-terminal")
        app.quiet(500)
        session.caught_up()
        phone.tap(180, 400, 0.6)
        check("Terminal: a tap brings the keyboard", phone.up())
        if session.keyboard_top():
            check("Terminal: it has the terminal's keys", session.keyboard_top() == 740 - K.height(K.TERMINAL), session.keyboard_top())
            phone.type("tee note\n", purpose=K.TERMINAL)
            phone.type("ab", purpose=K.TERMINAL)
            phone.press("Tab")
            phone.type("c", purpose=K.TERMINAL)
            phone.press("-")
            phone.type("\n", purpose=K.TERMINAL)
            phone.press("Ctrl")
            phone.picture("ctrl")
            phone.type("d", purpose=K.TERMINAL)     # the end of what tee reads
            time.sleep(0.3)
            try:
                with open(os.path.join(session.home, "note"), encoding="utf-8") as f:
                    note = f.read()
            except OSError as e:
                note = str(e)
            check("Terminal: letters, Tab, - and Ctrl+D arrive", note == "ab\tc-\n", repr(note))
            phone.press("Up")
            phone.type("\n", purpose=K.TERMINAL)
            phone.press("Ctrl")
            phone.type("c", purpose=K.TERMINAL)     # stops whatever the arrow brought back
            phone.type("tee two\n", purpose=K.TERMINAL)
            time.sleep(0.3)
            check("Terminal: Ctrl+C gives the prompt back", os.path.exists(os.path.join(session.home, "two")))
        phone.picture("typed")
        app.end()
    except Exception as e:
        check("Terminal: %s" % e, False)
        traceback.print_exc()
        phone.picture("error")
    phone.end()


def main():
    out = sys.argv[1]
    make_look(("light", SILK))
    program = os.path.join(HERE, "typing", "fields.py")
    kit(out)
    toolkit(out, "GTK 3", "python3", program, "gtk3")
    toolkit(out, "GTK 4", "python3", program, "gtk4", GSK_RENDERER="cairo", WAYLAND_DEBUG="client")
    toolkit(out, "Qt 6", "python3", program, "qt6", QT_QPA_PLATFORM="wayland")
    x11(out)
    terminal(out)
    print("%d checks, %d failed" % (len(results), results.count(False)))
    return 1 if False in results else 0


if __name__ == "__main__":
    sys.exit(main())
