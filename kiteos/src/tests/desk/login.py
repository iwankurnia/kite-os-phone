"""The login page in the desk, filling the screen, with a pretend greetd and as many people as asked for:

    desk up login --app "python3 /desk/login.py [PEOPLE]"

kite has the password "kite", twostep "pw" and then the code 123456, everybody else's is always wrong
(tests/shell/test_greeter_mockgreetd.py)."""
import importlib.machinery
import importlib.util
import os
import sys

SHELL = "/usr/lib/kite/shell"
sys.path[:0] = [SHELL, "/tests/shell"]
import gi  # noqa: E402
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402
import test_greeter_mockgreetd as mock  # noqa: E402
from kitelock import people  # noqa: E402

NAMES = ["Kite", "Two Steps", "Maximiliana Konstantinopolitanskaya-Featherstonehaugh von und zu Guttenberg", "Li", "陈小明",
         "Guðrún Þorsteinsdóttir", "محمد عبد الرحمن", "Donaudampfschifffahrtsgesellschaftskapitaen", "O'Brien & <Sons>", "🪁 Kiter"]


def everyone(*_args):
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    found = []
    for n in range(count):
        user = ("kite", "twostep")[n] if n < 2 else "person%d" % n
        found.append(people.Person(user, NAMES[n] if n < len(NAMES) else "Person %d" % n, 1000 + n, "/home/" + user, None))
    return found


os.environ["GREETD_SOCK"] = os.environ["XDG_RUNTIME_DIR"] + "/greetd.sock"
server = mock.MockGreetd(os.environ["GREETD_SOCK"])
server.start()
people.people = everyone
Gtk.Window.set_default_size = lambda self, _w, _h: self.fullscreen()
loader = importlib.machinery.SourceFileLoader("kite_greeter", SHELL + "/kite-greeter")
greeter = importlib.util.module_from_spec(importlib.util.spec_from_loader("kite_greeter", loader))
loader.exec_module(greeter)
sys.exit(greeter.main(["--window"]))
