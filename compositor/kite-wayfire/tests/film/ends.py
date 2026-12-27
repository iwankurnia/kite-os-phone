"""What ended the session once, each done on purpose (found by tests/film/crowd). One scene each, so that Debian's
Wayfire or an old build can be shown to fall over each; most need the address sanitiser to be caught every time."""
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

import film as F
import puppet as P
from film import H, W

BLUE, GREY, RED = (50, 80, 200), (70, 70, 74), (200, 40, 40)


def stands(s, what):
    """Wayfire is there, and still shows a window that opens."""
    s.settle()
    w = s.window("after", BLUE)
    s.ok(what, s.view("after")["mapped"])
    s.windows.pop("after").gone()
    s.settle()
    return w


KEPT = []


def program(s):
    """Another program. Never thrown away: pywayland's own tidying up can crash."""
    KEPT.append(P.Client(s.out))
    return KEPT[-1]


def closed_menu(s):
    """A menu that is closed because another program's window came, and its program that uses its surface once more."""
    other = program(s)
    for _ in range(4):
        w = P.Window(other, "with a menu", GREY)
        menu = P.Popup(w, (20, 20, 200, 150))
        s.settle()
        other.sync()
        s.ok("the menu is open", menu.drawn != (0, 0) and not menu.closed)
        s.window("comes", BLUE)
        s.wait(lambda: other.sync() or menu.closed)
        s.ok("another program's window closes it", menu.closed)
        for _ in range(20):                     # what the freed menu lay in is used for something else
            s.window(f"n{_}", GREY, size=(60, 60))
        token = other.token(menu.surface)
        other.activation.activate(token, menu.surface)
        wish = other.inhibitors.create_inhibitor(menu.surface)
        other.sync()
        wish.destroy()
        menu.gone()
        w.gone()
        s.reset()
    stands(s, "its surface asks for the keyboard and to keep the screen on")


def menu_in_a_menu(s):
    """Menus of menus, opened while Alt+Tab's card, or Task view, has the keyboard: when it is given back they are closed, each once."""
    other = program(s)
    s.window("one", BLUE)
    s.window("two", GREY)
    for how, begin, end in (("Alt+Tab", "kite-switcher/next", "kite-switcher/cancel"), ("Task view", "kite-overview/open", "kite-overview/close"),
                            ("a program closes them", None, None)):
        w = P.Window(other, "with menus", GREY)
        s.wait(lambda: other.sync() or s.view("with menus") is not None)
        s.ipc.ask("window-rules/focus-view", id=s.view("one")["id"])
        if begin:
            s.ipc.ask(begin)
            s.settle()
        menus = [P.Popup(w, (20, 20, 200, 150), grab=True)]
        for _ in range(3):
            menus.append(P.Popup(menus[-1], (100, 40, 180, 150), BLUE, grab=True))
        s.settle()
        other.sync()
        if end:
            s.ipc.ask(end)
        else:
            for m in reversed(menus):
                m.gone()
        s.settle()
        for _ in range(3):
            other.sync()
        s.ok(f"{how}: the window's program goes on", s.view("with menus") is not None)
        if how == "Alt+Tab":                    # (after Task view the keyboard may be this program's again, and they stay)
            s.ok(f"{how}: its menus are closed", all(m.closed for m in menus), str([m.closed for m in menus]))
        if end:
            for m in reversed(menus):
                m.gone()
        w.gone()
    s.reset()
    stands(s, "windows open as ever")


def half_a_window(s):
    """A window that closes while it has been asked for another size, and whose program takes its time between the two halves of the end."""
    for wait in (0.05, 0.7):
        w = s.window("half", BLUE, (100, 100, 400, 300))
        s.ipc.ask("window-rules/configure-view", id=w.id, geometry=dict(x=50, y=50, width=700, height=500))
        w.top.destroy()
        s.c.sync()
        end = time.monotonic() + wait
        while time.monotonic() < end:           # the time the size may take runs out in here
            s.film("-").step(keep=False)
            s.ipc.ask("window-rules/list-views")
            time.sleep(0.01)
        w.xs.destroy()
        P.Surface.gone(s.windows.pop("half"))
        stands(s, f"{wait} s between the two")


def before_the_beginning(s):
    """Nothing is said to a window or a menu before its first commit, or its program could do what wlroots takes for impossible."""
    s.window("under", GREY)
    for kind in ("window", "maximised", "menu"):
        surface = s.c.compositor.create_surface()
        xs = s.c.wm.get_xdg_surface(surface)
        told = []
        xs.dispatcher["configure"] = lambda _xs, serial: told.append(serial)
        if kind == "menu":
            place = s.c.wm.create_positioner()
            place.set_size(100, 100)
            place.set_anchor_rect(1, 1, 10, 10)
            role = xs.get_popup(s.windows["under"].xs, place)
        else:
            role = xs.get_toplevel()
            if kind == "maximised":
                role.set_maximized()
        deco = s.c.decorations.get_toplevel_decoration(role) if kind != "menu" else None
        modes = []
        if deco:
            deco.dispatcher["configure"] = lambda _d, mode: modes.append(int(mode))
        for _ in range(3):
            s.c.sync()
        s.ok(f"a {kind}: nothing before its first commit", not told, str(told))
        if told:                                # drawn and hidden again: an assertion in wlroots 0.18
            xs.ack_configure(told[-1])
            surface.attach(s.c.buffer(P.plain(60, 60, BLUE)), 0, 0)
            surface.commit()
            surface.attach(None, 0, 0)
            surface.commit()
            s.c.sync()
        else:
            surface.commit()
            s.c.sync()
            s.c.sync()
            s.ok(f"a {kind}: told after it", bool(told))
            if deco:                            # (it did not say who draws its title bar: kite-decor does, from the start)
                s.ok(f"a {kind}: and with it who draws the title bar", modes == [2], str(modes))
        if deco:
            deco.destroy()
        role.destroy()
        xs.destroy()
        surface.destroy()
        s.c.sync()
    s.reset()
    stands(s, "windows open as ever")


def moved_before_the_beginning(s):
    """A menu that is moved before its first commit gets a configure from wlroots itself: its program is cut off if it draws on that."""
    c = program(s)
    w = P.Window(c, "under a menu", GREY)
    surface = c.compositor.create_surface()
    xs = c.wm.get_xdg_surface(surface)
    told = []
    xs.dispatcher["configure"] = lambda _xs, serial: told.append(serial)
    place = c.wm.create_positioner()
    place.set_size(100, 100)
    place.set_anchor_rect(1, 1, 10, 10)
    menu = xs.get_popup(w.xs, place)
    menu.reposition(place, 1)
    for _ in range(3):
        c.sync()
    s.ok("a configure too early", bool(told))
    xs.ack_configure(told[-1])
    surface.attach(c.buffer(P.plain(60, 60, BLUE)), 0, 0)
    surface.commit()
    surface.attach(None, 0, 0)
    surface.commit()
    try:
        c.sync()
        s.ok("the program is cut off", False)
    except (EOFError, RuntimeError):
        s.ok("the program is cut off", True)
    stands(s, "and the others go on")


def each_others_parent(s):
    """A question is hidden and shown again, and then made the parent of its own window."""
    main = s.window("main", GREY)
    q = s.window("question", BLUE, parent=main, size=(300, 200))
    q.surface.attach(None, 0, 0)
    q.surface.commit()
    s.settle()
    q.surface.commit()
    s.c.sync()
    s.c.sync()
    q.drawn = (0, 0)
    s.wait(lambda: s.view("question")["mapped"])
    main.top.set_parent(q.top)
    s.c.sync()
    s.settle()
    chain, v = [], s.view("main")
    while v and len(chain) < 5:
        chain.append(v["title"])
        v = next((w for w in s.ipc.ask("window-rules/list-views") if w["id"] == v["parent"]), None)
    s.ok("the parents come to an end", len(chain) < 5, str(chain))
    s.ipc.ask("window-rules/focus-view", id=main.id)
    s.reset()
    stands(s, "windows open as ever")


def no_room(s):
    """Panels with margins larger than the screen, and one that changes its layer first of all."""
    for zone in (0, 100):
        p = P.Layer(s.c, "kite-popup", "top", size=(0, 0) if zone == 0 else (0, 100), anchor=15 if zone == 0 else 1 | 4 | 8, zone=zone,
                    margin=(H, W, H, W))
        s.settle()
        s.ok("told its least size", p.size[0] >= 1 and p.size[1] >= 1, str(p.size))
        p.draw(P.plain(40, 40, GREY))
        s.settle()
        p.gone()
        s.settle()
    p = P.Layer(s.c, "kite-popup", "top", size=(100, 100), anchor=0, zone=0)
    p.draw(P.plain(100, 100, GREY))
    p.ls.set_layer(0)
    p.surface.commit()
    s.c.sync()
    p.gone()
    for _ in range(3):
        q = P.Layer(s.c, "kite-popup", "top", size=(100, 100), anchor=0, zone=0)      # all panels are arranged anew
        q.draw(P.plain(100, 100, GREY))
        q.gone()
    stands(s, "panels came and went")


def fill_the_other_screen(s):
    """A question that asks to fill the other screen fills the one its window is on; asked to go there, its window goes along."""
    there = s.ipc.ask("wayfire/create-headless-output", width=640, height=480)["output"]
    try:
        s.c.outputs.clear()
        s.c.registry.dispatcher["global"] = s.c._global
        s.c.sync()
        main = s.window("main", GREY)
        q = s.window("question", BLUE, parent=main, size=(300, 200))
        here = s.view("main")["output-id"]
        for out in s.c.all_outputs():
            q.top.set_fullscreen(out)
            s.settle()
            s.ok("it stays on its window's screen", s.view("question")["output-id"] == here)
            q.top.unset_fullscreen()
            s.settle()
        s.ipc.ask("window-rules/configure-view", id=q.id, output_id=there["id"])
        s.settle()
        s.ok("sent there: both go", {s.view(n)["output-id"] for n in ("main", "question")} == {there["id"]})
    finally:
        s.ipc.ask("wayfire/destroy-headless-output", output=there["name"])
    s.settle()
    s.reset()
    stands(s, "the other screen has gone again")


def opening_as_the_screen_goes(s):
    """Windows that are just opening (maximised, and slow with that size), with questions older than they are, on a screen that is unplugged."""
    there = s.ipc.ask("wayfire/create-headless-output", width=W, height=H)["output"]
    c = program(s)
    try:
        s.ipc.ask("stipc/move_cursor", x=there["geometry"]["x"] + W // 2, y=there["geometry"]["y"] + H // 2)
        s.ipc.ask("stipc/feed_button", combo="BTN_LEFT", mode="full")
        s.settle()
        for _ in range(3):
            older = [P.Window(c, "question", BLUE, size=(200, 100)) for _ in range(2)]
            main = P.Window.__new__(P.Window)
            P.Surface.__init__(main, c, "opening")
            main.xs = c.wm.get_xdg_surface(main.surface)
            main.top = main.xs.get_toplevel()
            asked = []
            main.xs.dispatcher["configure"] = lambda _xs, serial, asked=asked: asked.append(serial)
            main.top.set_maximized()
            main.surface.commit()
            c.sync()
            c.sync()
            main.xs.ack_configure(asked[-1])
            main.draw(P.plain(300, 200, GREY))  # not the size it was asked for: Wayfire waits for that, half a second
            for q in older:
                q.top.set_parent(main.top)
            c.sync()
    finally:
        s.ipc.ask("wayfire/destroy-headless-output", output=there["name"])
    s.wait(lambda: c.sync(), 1.2)
    left = [v for v in s.ipc.ask("window-rules/list-views") if v["title"] == "question"]
    s.ok("the questions are on the other one", len(left) == 6 and all(v["output-id"] not in (-1, there["id"]) for v in left), str([v["output-id"] for v in left]))
    c.display.disconnect()
    s.wait(lambda: not any(v["title"] == "question" for v in s.ipc.ask("window-rules/list-views")))
    s.park()
    s.reset()
    stands(s, "windows open as ever")


def the_other_screen_instead(s):
    """Super+P from "only this screen" to "only that one": Task view goes along, and an only screen that goes closes it."""
    def configure(**modes):
        s.ipc.ask("wayfire/set-config-options", **{f"output:{n}/mode": m for n, m in modes.items()})
        s.wait(lambda: False, 0.5)

    def state():
        return s.ipc.ask("kite-overview/state")

    there = s.ipc.ask("wayfire/create-headless-output", width=W, height=H)["output"]["name"]
    here = "HEADLESS-1"
    try:
        s.window("one", BLUE)
        configure(**{there: "off"})
        s.ipc.ask("kite-overview/open")
        s.settle()
        s.ok("Task view is open", state()["open"], str(state()))
        configure(**{here: "off", there: f"{W}x{H}"})
        s.ok("open on the other screen", state()["open"] and [o["name"] for o in s.ipc.ask("window-rules/list-outputs")][0] == there, str(state()))
        s.wait(lambda: False, 1.2)               # Wayfire's stand-in has gone too
        s.ok("and stays", state()["open"])
        configure(**{here: "%dx%d@60000" % (F.PW, F.PH), there: "off"})
        s.ok("and back", state()["open"])
        s.ipc.ask("kite-overview/close")
        s.settle()
        s.ok("it closes as ever", not state()["open"])
    finally:
        configure(**{here: "%dx%d@60000" % (F.PW, F.PH), there: "off"})
        s.wait(lambda: False, 1.2)
    s.reset()
    stands(s, "windows open as ever")


def a_pen_comes_near(s):
    """A window is moved, or resized, with the mouse, and a pen comes near and is put down: the window stays where it was."""
    ask = s.ipc.ask
    for button in ("BTN_LEFT", "BTN_RIGHT"):
        w = s.window("held", BLUE, (100, 100, 400, 300))
        ask("stipc/move_cursor", x=450, y=350)
        ask("stipc/feed_key", key="KEY_LEFTMETA", state=True)
        ask("stipc/feed_button", combo=button, mode="press")
        for i in range(6):
            ask("stipc/move_cursor", x=450 + 10 * i, y=350)
            s.film("-").step(keep=False)
        ask("stipc/feed_key", key="KEY_LEFTMETA", state=False)
        s.settle()
        pen = dict(pressure=0.5)
        ask("stipc/tablet/tool_proximity", x=900, y=600, proximity_in=True)
        s.settle()
        there = s.view("held")["geometry"]
        s.ok(f"{button}: it has been let go of", 145 <= there["x"] + there["width"] - 400 <= 151 and there["y"] == 100, str(there))
        ask("stipc/tablet/tool_tip", x=900, y=600, state=True)
        for i in range(8):
            ask("stipc/tablet/tool_axis", x=900 - 20 * i, y=600 - 10 * i, **pen)
            s.film("-").step(keep=False)
        ask("stipc/tablet/tool_tip", x=760, y=530, state=False)
        ask("stipc/tablet/tool_proximity", x=760, y=530, proximity_in=False)
        ask("stipc/feed_button", combo=button, mode="release")
        s.settle()
        s.ok(f"{button}: and hangs on nothing", s.view("held")["geometry"] == there, str(s.view("held")["geometry"]))
        ask("stipc/move_cursor", x=300, y=300)
        s.settle()
        s.ok(f"{button}: not on the mouse either", s.view("held")["geometry"] == there, str(s.view("held")["geometry"]))
        s.windows.pop("held").gone()
    s.park()
    stands(s, "windows open as ever")


def locked_while_the_screen_goes(s):
    """The only screen is switched off and on while locked: the same lock screen goes on, and the desktop is never seen."""
    def screen(on):
        s.ipc.ask("wayfire/set-config-options", **{"output:HEADLESS-1/mode": "%dx%d@60000" % (F.PW, F.PH) if on else "off"})

    s.window("secret", RED, (0, 0, W, H - 48))
    c = program(s)
    c.lock()
    c.lock_page.draw(P.plain(*c.lock_size, BLUE))
    s.wait(lambda: False, 0.3)
    s.ok("locked", F.share(s.picture(), BLUE, 6) > 0.99)
    for _ in range(3):
        old = c.lock_page, c.lock_role
        c.outputs.clear()
        screen(False)
        s.wait(lambda: False, 0.2)
        screen(True)
        s.wait(lambda: c.sync() or len(c.outputs) > 1)
        s.ok("the desktop is not seen while there is no page", F.share(s.picture(), RED, 40) == 0)
        c.names["wl_output"] = (c.outputs[-1], 1)
        c.page_again()                          # (the old page is taken away later, or never: gtk-session-lock)
        c.lock_page.draw(P.plain(*c.lock_size, BLUE))
        s.wait(lambda: F.share(s.picture(), BLUE, 6) > 0.99)
        s.ok("the page is back, by the same program", F.share(s.picture(), BLUE, 6) > 0.99)
        old[1].destroy()
        old[0].gone()
    c.unlock()
    s.wait(lambda: False, 1.2)
    s.ok("unlocked", F.share(s.picture(), RED, 40) > 0.5)
    s.reset()
    stands(s, "windows open as ever")


def raw(s):
    k = socket.socket(socket.AF_UNIX)
    k.settimeout(10)
    k.connect(s.path)

    def ask(**m):
        b = json.dumps(m).encode()
        k.sendall(struct.pack("=I", len(b)) + b)
    return k, ask


def read(k):
    """Messages until the connection ends; whether each of them was whole."""
    data, out = b"", []
    try:
        while True:
            part = k.recv(1 << 20)
            if not part:
                break
            data += part
    except TimeoutError:
        return out, False
    while len(data) >= 4 and len(data) >= 4 + struct.unpack("=I", data[:4])[0]:
        n = struct.unpack("=I", data[:4])[0]
        out.append(json.loads(data[4:4 + n]))
        data = data[4 + n:]
    return out, True


def odd_requests(s):
    """Requests over IPC that cannot be used are answered; who does not read is cut off, and not left with a part."""
    k, ask = raw(s)
    ipc = F.Ipc(s.path)
    for method, data in ((5, {}), (None, {}), ("window-rules/list-views", 3), ("window-rules/focus-view", {"id": "x"}), ("wayfire/set-config-options", [1])):
        ask(method=method, data=data)
        n = struct.unpack("=I", k.recv(4, socket.MSG_WAITALL))[0]
        answer = json.loads(k.recv(n, socket.MSG_WAITALL))
        s.ok(f"{method} {data}: an answer", isinstance(answer, (dict, list)))
    k.close()
    ipc.ask("window-rules/list-views")

    k, ask = raw(s)
    ask(method="window-rules/events/watch", data={"events": ["view-title-changed"]})
    w = s.window("talks", BLUE)
    for n in range(600):                        # nobody reads
        w.top.set_title(f"talks {n}")
        if n % 20 == 0:
            s.c.sync()
    s.c.sync()
    s.settle()
    got, ended = read(k)
    s.ok("who stood still is cut off", ended and 20 < len(got) < 600, f"{len(got)} {ended}")
    names = [m["view"]["title"] for m in got if "view" in m and m["view"]["title"].startswith("talks ")]
    s.ok("and has heard all until then", names == [f"talks {n}" for n in range(len(names))], str(names[:3]))
    k.close()
    s.reset()
    stands(s, "the others go on")


X_HIDES = """
import sys
from Xlib import X, display
d = display.Display()
w = d.screen().root.create_window(0, 0, 300, 200, 0, X.CopyFromParent, background_pixel=0x3250c8)
w.set_wm_name("once")
w.map()
d.sync()
print("there", flush=True)
sys.stdin.readline()
w.unmap()
d.sync()
print("hidden", flush=True)
sys.stdin.readline()
"""


X_BLINKS = """
import sys
from Xlib import X, display
d = display.Display()
w = d.screen().root.create_window(0, 0, 300, 200, 0, X.CopyFromParent, background_pixel=0x3250c8)
w.set_wm_name("once")
w.map()
d.sync()
print("there", flush=True)
for line in sys.stdin:
    w.unmap()
    d.sync()
    w.map()
    d.sync()
    print("back", flush=True)
"""


def x_hides_and_is_back(s):
    """An X11 window hides and is shown again while it is being resized: nothing is written to the surface it had
    (the sanitiser sees that, lists.c; otherwise the session ends later, or not)."""
    display = s.ipc.ask("stipc/get_xwayland_display")["display"]
    x = subprocess.Popen([sys.executable, "-c", X_BLINKS], env=dict(os.environ, DISPLAY=display), text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    x.stdout.readline()
    s.wait(lambda: s.view("once") is not None and s.view("once")["mapped"])
    server = int(subprocess.run(["pgrep", "-n", "Xwayland"], capture_output=True, text=True).stdout)
    for n in range(8):
        os.kill(server, signal.SIGSTOP)         # it hears of the new size and of the rest at once
        threading.Timer(0.15, os.kill, (server, signal.SIGCONT)).start()
        x.stdin.write("\n")
        x.stdin.flush()
        s.ipc.ask("window-rules/configure-view", id=s.view("once")["id"], geometry=dict(x=40, y=40, width=500 + 10 * n, height=400))
        x.stdout.readline()
        s.wait(lambda: False, 0.3 + 0.1 * (n % 4))      # (before, and after, the half second that Wayfire waits)
    s.wait(lambda: False, 0.6)
    v = s.view("once")
    s.ok("the window is there", v is not None and v["mapped"], str(v))
    x.kill()
    x.wait()
    s.wait(lambda: s.view("once") is None)
    stands(s, "windows open as ever")


def types_at_once(s):
    """An X11 window hides while it is being resized; just then a program with a text field starts."""
    display = s.ipc.ask("stipc/get_xwayland_display")["display"]
    fields = []
    for _ in range(4):
        x = subprocess.Popen([sys.executable, "-c", X_HIDES], env=dict(os.environ, DISPLAY=display), text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        x.stdout.readline()
        s.wait(lambda: s.view("once") is not None and s.view("once")["activated"])
        server = int(subprocess.run(["pgrep", "-n", "Xwayland"], capture_output=True, text=True).stdout)
        s.settle()
        once = s.view("once")["id"]
        os.kill(server, signal.SIGSTOP)         # it hears of the size and of the end at once, and never draws the size
        # (Wayfire may be waiting for an answer of the X server's, and so would this: hence the timer.)
        threading.Timer(0.15, os.kill, (server, signal.SIGCONT)).start()
        x.stdin.write("\n")
        x.stdin.flush()
        s.ipc.ask("window-rules/configure-view", id=once, geometry=dict(x=40, y=40, width=700, height=500))
        x.stdout.readline()
        for _ in range(30):                     # (the window is let go of after half a second)
            fields.append(s.c.new_field())
            s.c.sync()
            s.ipc.ask("window-rules/list-views")
            time.sleep(0.02)
        x.kill()
        x.wait()
        s.wait(lambda: s.view("once") is None)
    for f in fields:
        f.destroy()
    stands(s, "windows open as ever")


ENDS = [closed_menu, menu_in_a_menu, half_a_window, before_the_beginning, moved_before_the_beginning, each_others_parent, no_room, fill_the_other_screen, opening_as_the_screen_goes, the_other_screen_instead, a_pen_comes_near, locked_while_the_screen_goes, odd_requests, types_at_once, x_hides_and_is_back]
