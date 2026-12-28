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
        os.makedirs(os.path.join(self.session.home, ".config", "kite"), exist_ok=True)
        with open(os.path.join(self.session.home, ".config", "kite", "keyboard.json"), "w", encoding="utf-8") as f:
            json.dump({"languages": ["id", "en"]}, f)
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
        board = K.places(K.layout(page, purpose), 360)
        for letter in words:
            for line in board:
                for key, x, y, w, h in line:
                    if key.text == letter or (letter == "\b" and key.kind == K.BACK) or (letter == "\n" and key.kind == K.ENTER) or \
                            (letter == " " and key.kind == K.SPACE):
                        self.session.tap(x + w / 2, top + y + h / 2)
                        time.sleep(0.05)
        time.sleep(0.35)

    def along_the_space(self, dx):
        """The cursor goes one letter every ten."""
        x, y = 180, self.session.keyboard_top() + K.STRIP + 3 * (K.KEY + K.ROW_GAP) + K.KEY / 2
        self.session.touch(x, y)
        for i in range(1, 9):
            time.sleep(0.02)
            self.session.touch(x + dx * i / 8, y)
        self.session.lift()
        time.sleep(0.4)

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
            phone.type("\b" * 12)
            phone.type("besol ")
            check("%s: a slip is put right with the space" % name, phone.fields().get("first", "").lower() == "besok ", phone.fields())
            phone.picture("words")
            phone.type("\b")
            check("%s: Backspace brings back what was typed" % name, phone.fields().get("first", "").lower() == "besol", phone.fields())
            phone.type(" terima")
            time.sleep(0.3)
            phone.type(" ")
            time.sleep(0.3)
            phone.session.tap(200, phone.session.keyboard_top() + 22)        # the one word that is offered after it
            time.sleep(0.3)
            check("%s: a word of the strip is put there" % name, phone.fields().get("first", "").lower() == "besol terima kasih ",
                  phone.fields())
            phone.type("\b" * 20)
            # between two words: what stands behind the cursor is nobody's business (kite-wayfire's patch 26)
            phone.type("satu dua")
            phone.along_the_space(-44)
            phone.type(" pengturan ")      # (besol is known by now)
            check("%s: a slip in the middle, and nothing behind it goes" % name, phone.fields().get("first", "").lower() == "satu pengaturan  dua",
                  phone.fields())
            phone.along_the_space(54)
            phone.type("\b" * 20)
            top = phone.session.keyboard_top()
            phone.session.tap(330, top + 20)
            check("%s: the button on the strip puts it away" % name, phone.up(False))
            end = time.monotonic() + 3              # the app draws itself once more: on a busy machine a moment after the keyboard went
            while phone.fields().get("height", 0) <= 660 and time.monotonic() < end:
                time.sleep(0.1)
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
        # with the phone's own settings (inside.py) its text is as large as always and its margins a third, so all is higher up
        phone.tap(*((60, 36) if os.environ.get("KITE_TEST_REAL") else (180, 100)), 0.8)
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
        down = phone.up(False)
        words = [w.get("text") for w in app.tree()["windows"][0]["widgets"] if w.get("text")]
        check("kit: Back closes only the keyboard", down and "Fields" in words, (down, session.keyboard_top(), words))
        # The lowest field, half under the tabs, with no keyboard there: the page is on its way to show it as the keyboard
        # comes, and goes on to where it has to be then (it went where it had been going to, under the keyboard)
        session.drag(180, 250, 180, 600, 160)
        time.sleep(1.5)
        session.tap(*app.find("Phone number"))
        check("kit: a tap into the lowest field brings it", phone.up())
        app.quiet(600)
        focus = [w["focus"] for w in app.tree()["windows"] if w["focus"]]
        top = session.keyboard_top()
        check("kit: the lowest field stays in sight", focus and top and focus[0][1] > 60 and focus[0][1] + focus[0][3] <= top - 12, (focus, top))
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
            phone.type("ls\n")
            time.sleep(0.4)
            top, feet = session.keyboard_top(), {}
            for window in app.tree()["windows"]:
                for w in window["widgets"]:
                    if w.get("name") in ("Escape", "Pipe", "Control", "Right"):
                        feet[w["name"]] = window["at"][1] + w["rect"][1] + w["rect"][3]
            check("Terminal: its own two rows of keys stand above the keyboard, %s of %d" % (feet, top),
                  len(feet) == 4 and max(feet.values()) <= top - 4)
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
