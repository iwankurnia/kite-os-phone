"""kite-waiting: what lies in the clear, what waiting finds, what comes back. The
real clock's and calls' own modules, in a home of the test's."""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
PACKAGES = HERE.parents[1] / "kiteos/src/packages"
os.environ["KITE_APPS_DIR"] = str(PACKAGES / "kite-shell/usr/lib/kite/apps")
os.environ["KITE_MOBILE_DIR"] = str(PACKAGES / "kite-mobile/usr/lib/kite/mobile")
os.environ["KITE_MOBILE"] = "1"
loader = importlib.machinery.SourceFileLoader("kite_waiting", str(HERE.parent / "files/usr/lib/kite/crypt/kite-waiting"))
waiting = importlib.util.module_from_spec(importlib.util.spec_from_loader("kite_waiting", loader))
sys.dont_write_bytecode = True
loader.exec_module(waiting)
from kiteapps import clockdata as cd  # noqa: E402
from kitecalls import conf, store  # noqa: E402

SECRET = "Oncology, Dr Smith"


class Phone:
    def __init__(self, folder, monkeypatch):
        self.folder, self.patch = folder, monkeypatch
        for name in ("clear/%d" % os.getuid(), "run/locked", "run/came", "home", "memory", "rt"):
            (folder / name).mkdir(parents=True)
        monkeypatch.setattr(waiting, "CLEAR", str(folder / "clear"))
        monkeypatch.setattr(waiting, "RUN", str(folder / "run"))
        monkeypatch.setenv("XDG_RUNTIME_DIR", str(folder / "rt"))
        for name in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "KITE_CLOCK_UNIT_DIR", "KITE_CLOCK_STAMP_DIR"):
            monkeypatch.delenv(name, raising=False)
        self.lock = folder / "run/locked" / waiting.me()
        self.home("home")

    def home(self, name):
        self.patch.setenv("HOME", str(self.folder / name))
        self.patch.setenv("KITE_CONFIG_DIR", str(self.folder / name / ".config/kite"))

    @property
    def clear(self):
        return self.folder / ("clear/%d/waiting.json" % os.getuid())

    def restart(self):
        self.lock.touch()
        self.home("memory")
        assert waiting.main(["before"]) == 0

    def sign_in(self):
        self.lock.unlink()
        (self.folder / "memory").rename(self.folder / ("run/came/%d" % os.getuid()))
        self.home("home")
        assert waiting.main(["before"]) == 0


@pytest.fixture
def phone(tmp_path, monkeypatch):
    p = Phone(tmp_path, monkeypatch)
    once, daily = cd.new_alarm(6, 30, SECRET, sound="chimes" if "chimes" in dict(cd.SOUNDS) else cd.DEFAULT_SOUND), cd.new_alarm(7, 0, "Work", days=range(5))
    off = cd.new_alarm(9, 0, "Not today", on=False)
    timer = cd.new_timer(600, SECRET)
    timer["deadline"], timer["unit"] = 4e9, "x"
    p.once, p.daily, p.off, p.timer = once, daily, off, timer
    cd.save({"alarms": [once, daily, off], "timers": [timer, cd.new_timer(60, "Eggs")], "stopwatch": {}, "cities": [{"zone": "Asia/Tokyo"}],
             "snoozed": {daily["id"]: {"until": 3.9e9, "unit": "y", "round": 2}}, "tab": "alarm"})
    os.makedirs(cd.stamp_dir())
    pathlib.Path(waiting.stamp(cd, daily["id"])).touch()
    os.utime(waiting.stamp(cd, daily["id"]), (1.7e9, 1.7e9))
    conf.save(dict(conf.DEFAULTS, ringtone="tide", replies=[SECRET], voicemail="+44123"))
    conf.set_level("alarm", 95)
    (pathlib.Path(conf.folder()) / "shell.ini").write_text("[kite-shell]\nring_mode = vibrate\n")
    (pathlib.Path(conf.folder()) / "notifications.json").write_text('{"do-not-disturb": true}')
    assert waiting.main(["keep"]) == 0
    return p


def test_nothing_private_lies_in_the_clear(phone):
    text = phone.clear.read_text()
    for word in (SECRET, "Work", "Eggs", "Tokyo", "44123", "Not today"):
        assert word not in text
    assert phone.clear.stat().st_mode & 0o77 == 0


def test_a_sound_of_ones_own_rings_while_waiting(phone):
    """The home is shut then: a copy, whose name says nothing, and no more copies than are used."""
    own = phone.folder / "home/.local/share/kite/sounds/ring" / (SECRET + ".wav")
    own.parent.mkdir(parents=True)
    own.write_bytes(b"RIFF a song")
    conf.save(dict(conf.load(), ringtone=str(own), text_tone="drop"))
    data = cd.load()
    data["alarms"][0]["sound"] = str(own)
    cd.save(data)
    waiting.main(["keep"])
    text = phone.clear.read_text()
    assert SECRET not in text and "kite/sounds" not in text
    copies = list(phone.clear.parent.glob("*.wav*"))
    assert len(copies) == 1 and copies[0].read_bytes() == b"RIFF a song" and copies[0].stat().st_mode & 0o77 == 0
    before = copies[0].stat().st_ino
    waiting.main(["keep"])
    assert copies[0].stat().st_ino == before
    phone.restart()
    from kitecalls import sound
    settings = conf.load()
    assert sound.tone(settings["ringtone"]) == str(copies[0]) == cd.sound_file(cd.load()["alarms"][0]["sound"]) and settings["text_tone"] == "drop"
    phone.sign_in()
    assert conf.load()["ringtone"] == str(own) == cd.load()["alarms"][0]["sound"]
    own.unlink()
    waiting.main(["keep"])
    assert not list(phone.clear.parent.glob("*.wav*"))                          # it is gone: the usual one
    assert json.loads(phone.clear.read_text())["calls"]["ringtone"] == "breeze"


def test_only_written_when_something_is_new(phone):
    before = phone.clear.stat().st_ino
    waiting.main(["keep"])
    assert phone.clear.stat().st_ino == before
    phone.home("home")
    data = cd.load()
    data["alarms"][0]["hour"] = 5
    cd.save(data)
    waiting.main(["keep"])
    assert json.loads(phone.clear.read_text())["alarms"][0]["hour"] == 5


def test_a_half_written_clock_does_not_cost_the_alarms(phone):
    pathlib.Path(cd.settings_path()).write_text("{")
    before = phone.clear.read_text()
    waiting.main(["keep"])
    assert phone.clear.read_text() == before


def test_the_waiting_home_rings(phone):
    phone.restart()
    data = cd.load()
    assert [(a["hour"], a["minute"], a["name"], a["on"]) for a in data["alarms"]] == [(6, 30, "Alarm", True), (7, 0, "Alarm", True)]
    assert data["alarms"][0]["sound"] == phone.once["sound"]
    assert [t["deadline"] for t in data["timers"]] == [4e9]
    assert data["snoozed"][phone.daily["id"]]["round"] == 2
    units = pathlib.Path(cd.unit_dir())
    for alarm in (phone.once, phone.daily):
        base = cd.unit_base(alarm["id"])
        timer = (units / (base + ".timer")).read_text()
        assert "OnCalendar=" in timer and "WakeSystem=true" in timer and "Persistent=true" in timer
        assert "--ring alarm " + alarm["id"] in (units / (base + ".service")).read_text()
        assert (units / "timers.target.wants" / (base + ".timer")).resolve() == (units / (base + ".timer"))
    assert os.stat(waiting.stamp(cd, phone.daily["id"])).st_mtime == 1.7e9
    settings = conf.load()
    assert settings["ringtone"] == "tide" and settings["ring_mode"] == "vibrate" and settings["alarm_volume"] == 95
    assert settings["replies"] == conf.DEFAULTS["replies"]
    assert json.loads((pathlib.Path(conf.folder()) / "notifications.json").read_text()) == {"do-not-disturb": True}


def test_what_is_kept_is_not_touched_while_waiting(phone):
    before = phone.clear.read_text()
    phone.restart()
    data = cd.load()
    data["alarms"] = []
    cd.save(data)
    waiting.main(["keep"])
    assert phone.clear.read_text() == before


def test_an_alarm_that_rang_meanwhile(phone):
    phone.restart()
    data = cd.load()
    data["alarms"][0]["on"] = False             # it rings once
    data["timers"] = [dict(data["timers"][0], deadline=None, left=600.0)]
    data["snoozed"] = {phone.once["id"]: {"until": 3.8e9, "unit": "z", "round": 0}}
    cd.save(data)
    os.utime(waiting.stamp(cd, phone.daily["id"]), (1.8e9, 1.8e9))
    phone.sign_in()
    data = cd.load()
    assert [(a["name"], a["on"]) for a in data["alarms"]] == [(SECRET, False), ("Work", True), ("Not today", False)]
    assert data["snoozed"] == {phone.once["id"]: {"until": 3.8e9, "unit": "", "round": 0}}
    assert data["timers"][0]["deadline"] is None and data["timers"][0]["name"] == SECRET and data["timers"][1]["name"] == "Eggs"
    assert data["cities"][0]["zone"] == "Asia/Tokyo"
    assert os.stat(waiting.stamp(cd, phone.daily["id"])).st_mtime == 1.8e9


def calls():
    s = store.Store()
    s.close_calls()                             # as the service does shortly after its start
    try:
        return [(r["number"], r["result"], r["seen"]) for r in s.calls()]
    finally:
        s.close()


def test_calls_come_into_the_log_once(phone):
    s = store.Store()
    s.end_call(s.begin_call("+6281111", True, 1000), "answered", now=2000)
    s.close()
    phone.restart()
    s = store.Store()
    s.end_call(s.begin_call("+6282222", True, 5000), "missed", now=6000)
    s.begin_call("+6283333", True, 7000)        # rang while the PIN was typed
    s.close()
    phone.sign_in()
    wanted = [("+6283333", "missed", 0), ("+6282222", "missed", 0), ("+6281111", "answered", 1)]
    assert calls() == wanted
    waiting.main(["before"])                    # the manager starts a second time
    assert calls() == wanted


def test_a_waiting_home_without_anything(phone):
    phone.clear.unlink()
    phone.restart()
    phone.sign_in()
    assert len(cd.load()["alarms"]) == 3


@pytest.mark.parametrize("text", ["", "{", "[]", '{"alarms": 3}', "{}"])
def test_a_damaged_file_does_not_stop_the_start(phone, text):
    phone.clear.write_text(text)
    phone.restart()
