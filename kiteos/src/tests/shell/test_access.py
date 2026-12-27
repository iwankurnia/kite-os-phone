"""kiteshell.access: an app's permission questions as the shell's own cards."""
import configparser
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr")
sys.path.insert(0, os.path.normpath(os.path.join(PKG, "lib", "kite", "shell")))
pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from kiteshell import access  # noqa: E402


class Bus:
    def __init__(self):
        self.objects, self.last = {}, 0

    def register_object(self, path, _info, call, _get, _set):
        self.last += 1
        self.objects[self.last] = (path, call)
        return self.last

    def unregister_object(self, ident):
        del self.objects[ident]


class Call:
    said = None

    def return_value(self, value):
        assert self.said is None, "answered twice"
        self.said = value.unpack() if value is not None else ()


@pytest.fixture
def portal():
    cards = []

    class Card:
        def __init__(self, _app, question, answer):
            self.question, self.answer, self.open = question, answer, True
            cards.append(self)

        def close(self):
            self.open = False
    part = access.Access(None, Card)
    part.start(Bus())
    part.cards = cards
    return part


def ask(part, name, **options):
    call = Call()
    part.on_call(part.bus, ":1.9", access.OBJECT_PATH, "", "AccessDialog",
                 GLib.Variant("(osssssa{sv})", ("/r/" + name, "org." + name, "", "Allow %s?" % name, "", "", options)), call)
    return call


def test_one_question_after_the_other(portal):
    one, two = ask(portal, "one"), ask(portal, "two")
    assert len(portal.cards) == 1 and one.said is None
    portal.cards[0].answer(access.GRANTED)
    assert one.said == (0, {}) and not portal.cards[0].open and two.said is None
    assert portal.cards[1].question.app_id == "org.two"
    portal.cards[1].answer(access.DENIED)
    portal.cards[1].answer(access.GRANTED)              # too late
    assert two.said == (1, {})
    assert [path for path, _call in portal.bus.objects.values()] == [access.OBJECT_PATH]


def test_an_app_takes_its_question_back(portal):
    one, two = ask(portal, "one"), ask(portal, "two")
    closing = [call for path, call in portal.bus.objects.values() if path == "/r/two"][0]
    back = Call()
    closing(None, "", "/r/two", "", "Close", None, back)
    assert back.said == () and two.said == (2, {}) and one.said is None and len(portal.cards) == 1
    portal.stop()
    assert one.said == (2, {}) and not portal.cards[0].open


def test_choices_come_back(portal):
    call = ask(portal, "one", choices=GLib.Variant("a(ssa(ss)s)", [("remember", "Always", [], "false")]),
               grant_label=GLib.Variant("s", "_Yes"))
    question = portal.cards[0].question
    assert question.choices == [("remember", "Always", [], "false")] and (question.grant, question.deny) == ("_Yes", "Don’t allow")
    portal.cards[0].answer(access.GRANTED, [("remember", "true")])
    assert call.said == (0, {"choices": [("remember", "true")]})


def test_the_portal_asks_here_first():
    folder = os.path.join(PKG, "share", "xdg-desktop-portal")
    conf, kite = configparser.ConfigParser(), configparser.ConfigParser()
    conf.read(os.path.join(folder, "kiteos-portals.conf"))
    kite.read(os.path.join(folder, "portals", "kite.portal"))
    assert conf["preferred"]["org.freedesktop.impl.portal.Access"] == "kite-phone;kite;gtk"        # (the first is a phone's)
    assert "org.freedesktop.impl.portal.Access" in kite["portal"]["Interfaces"].split(";")
