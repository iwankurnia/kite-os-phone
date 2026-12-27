"""Emergency information: what a helper sees, where it lies, and whom they can call. The data and its copy outside the
home (kitecalls/helpinfo.py), and the sign-in screen's call to one of those people, over the stand-in's ModemManager."""
import json
import os
import pwd
import stat

import pytest
from kitecalls import conf, helpinfo
from rig import Rig

ME = pwd.getpwuid(os.getuid()).pw_name
INFO = {"show": True, "name": "Sam Example", "born": "1 May 1990", "blood": "O−", "allergies": "Penicillin", "medicines": "", "other": "",
        "people": [{"name": "Rina", "number": "+6281200004417"}]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("config", "run", "run/locked", "help/%d" % os.getuid()):
        (tmp_path / name).mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_CRYPT_RUN", str(tmp_path / "run"))
    monkeypatch.setattr(helpinfo, "FOLDER", str(tmp_path / "help"))
    return tmp_path


def copy():
    path = helpinfo.shown_file(os.getuid())
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else None


def test_shown_at_the_sign_in(home):
    os.umask(0o077)                                     # as the apps run
    assert helpinfo.save(INFO)
    assert helpinfo.shown(ME) == INFO == helpinfo.shown() == helpinfo.load()
    # the sign-in's account reads it as the folder's group; what was left empty is not in it
    assert stat.S_IMODE(os.stat(helpinfo.shown_file(os.getuid())).st_mode) == 0o640
    assert stat.S_IMODE(os.stat(helpinfo.own_file()).st_mode) == 0o600
    assert "medicines" not in copy() and copy()["account"] == ME


def test_not_shown(home):
    helpinfo.save(INFO)
    helpinfo.save(dict(INFO, show=False))
    assert copy() is None and helpinfo.shown(ME) is None and helpinfo.shown() is None
    assert helpinfo.load()["name"] == "Sam Example"     # kept, for when it is switched on again
    helpinfo.save(INFO)
    helpinfo.save({})
    assert copy() is None and helpinfo.shown() is None
    assert os.listdir(home / "help" / str(os.getuid())) == []


def test_no_place_for_the_copy_yet(home):
    os.rmdir(home / "help" / str(os.getuid()))
    assert helpinfo.save(INFO) is False and helpinfo.shown() == INFO and helpinfo.shown(ME) is None


def test_with_each_sign_in(home):
    """The calls service asks for it: a home that came back from a backup, and a phone that had no folder."""
    helpinfo.save(INFO)
    path = helpinfo.shown_file(os.getuid())
    os.unlink(path)
    helpinfo.publish()
    assert helpinfo.shown(ME) == INFO
    (home / "run/locked" / ME).touch()                  # the home is shut: the one in its place knows nothing
    os.rename(helpinfo.own_file(), str(home / "away"))
    helpinfo.publish()
    assert helpinfo.shown(ME) == INFO
    (home / "run/locked" / ME).unlink()
    with open(helpinfo.own_file(), "w", encoding="ascii") as f:
        f.write('{"name": "Sa')                         # half a file: no reason to take away what helps
    helpinfo.publish()
    assert helpinfo.shown(ME) == INFO
    os.unlink(helpinfo.own_file())
    helpinfo.publish()
    assert copy() is None


def test_whose_it_is(home):
    helpinfo.save(INFO)
    path = helpinfo.shown_file(os.getuid())
    about = copy()
    json.dump(dict(about, account="somebody-before"), open(path, "w", encoding="utf-8"))
    assert helpinfo.shown(ME) is None
    json.dump(about, open(str(home / "elsewhere"), "w", encoding="utf-8"))
    os.unlink(path)
    os.symlink(str(home / "elsewhere"), path)
    assert helpinfo.shown(ME) is None
    assert helpinfo.shown("nobody-of-that-name") is None and helpinfo.shown("") is None


@pytest.mark.parametrize("text", ["", "[]", "null", "{", "[" * 30000, '{"name": 5, "people": {"a": 1}, "show": "x"}', '{"people": [1, {"number": []}, null]}',
                                  "x" * (helpinfo.LARGEST + 1)])
def test_a_strange_file(home, text):
    os.makedirs(conf.folder(), exist_ok=True)
    with open(helpinfo.own_file(), "w", encoding="utf-8") as f:
        f.write(text)
    assert helpinfo.shown() is None
    assert helpinfo.load()["people"] == []


def test_what_can_be_called(home):
    wrong = ("", None, 7, "Rina", "*123#", "*21*0812#", "#31#0812", "112", "110", "999", "911")
    helpinfo.save(dict(INFO, people=[{"name": "x", "number": n} for n in wrong] + [{"name": "", "number": "0812 0000 4417"}] * 9))
    people = helpinfo.shown(ME)["people"]
    assert people == [{"name": "081200004417", "number": "081200004417"}] * helpinfo.PEOPLE


def test_long_words_and_marks(home):
    helpinfo.save(dict(INFO, allergies="nuts\n\x1b[2J\u202eabc" * 100, name="S" * 500))
    shown = helpinfo.shown(ME)
    assert len(shown["name"]) == 80 and len(shown["allergies"]) <= 400
    assert "\x1b" not in shown["allergies"] and "\u202e" not in shown["allergies"] and "\n" in shown["allergies"]


# ------------------------------------------------ the sign-in's call --
@pytest.fixture
def rig(tmp_path):
    one = Rig(env={"KITE_CALL_STREAMS": "null null", "KITE_LOG": str(tmp_path / "sound"), "KITE_TEST_SPEED": "0.01"})
    one.wait(lambda: one.get("Line")["calls"], "the network")
    yield one
    one.close()


def caller(rig):
    from phoneshell import emergency
    one = emergency.Caller.__new__(emergency.Caller)
    one.numbers, one.path, one.bus, one.looked = [], None, rig.buses["system"], lambda: None
    one.look()
    rig.spin(0.3)
    return one


def test_a_person_from_the_sign_in(rig):
    said, over, one = [], [], caller(rig)
    one.call_person("+6281200004417", said.append, lambda: over.append(1))
    rig.wait(lambda: rig.seen("dial"), "it is dialled")
    assert rig.seen("dial")[0]["number"] == "+6281200004417" and said == ["Calling +6281200004417…"]
    rig.wait(lambda: rig.talk(state="ringing out"), "ringing there")        # (the service sees it, too, and makes it heard)
    rig.world("pick_up")
    rig.wait(lambda: len(said) == 2, "the answer")
    one.hang_up()
    rig.wait(lambda: over, "the end")
    assert said[1:] == ["Connected to +6281200004417", "Call ended"]


def test_a_person_is_no_call_for_help(rig, monkeypatch):
    """Without a line it says so. It never asks the modem's daemon, whose one word is "emergency"."""
    said, over, one = [], [], caller(rig)
    monkeypatch.setattr(one, "call_past_mm", lambda *_a: pytest.fail("an ordinary number went as an emergency call"))
    one.path = None
    one.call_person("+6281200004417", said.append, lambda: over.append(1))
    assert over and "Use another phone" in said[-1]
    said, over = [], []
    one.path = "/no/such/modem"
    one.call_person("+6281200004417", said.append, lambda: over.append(1))
    rig.wait(lambda: over, "the end")
    assert "Use another phone" in said[-1]


def test_the_service_calls_them_like_anybody(rig):
    rig.calls("Dial", "(sa{sv})", INFO["people"][0]["number"], {})
    assert rig.talk(number="+6281200004417")["emergency"] is False
