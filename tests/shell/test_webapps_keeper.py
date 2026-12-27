"""Web apps in the background, the shell's part (kiteshell/webapps.py): one
waker for all, one check at a time, what is cut off made again, connections
that come back. A pretended world: no processes, no clock."""
import json
import os

import pytest

from webapps_common import home, record
from kiteshell import checkin, webapps
from kitewebapps import lock, store

NOON = 1_800_000_000


class World:
    def __init__(self):
        self.time, self.jobs, self.timers, self.number = NOON, [], {}, 0
        self.set = 0                            # how far somebody has set the clock from the time that passes
        self.started, self.running, self.signals, self.followed = [], {}, [], []
        self.net, self.is_saving, self.has_browser = (True, False, False), False, True
        self.battery = False

    def now(self):
        return self.time + self.set

    def steady(self):
        return self.time

    def soon_after(self, seconds, window, callback):
        job = (checkin.snap(self.time + seconds, window, checkin.grid_for("saving" if self.is_saving else "")), callback)
        self.jobs.append(job)
        return job

    def cancel(self, job):
        if job in self.jobs:
            self.jobs.remove(job)

    def after(self, seconds, callback):
        self.number += 1
        self.timers[self.number] = (self.time + seconds, callback)
        return self.number

    def forget(self, timer):
        self.timers.pop(timer, None)

    def start(self, argv, done):
        self.number += 1
        pid = 100000 + self.number
        self.started.append((self.time, argv[1], argv[2]))
        self.running[pid] = (argv[1], argv[2], done)
        return pid

    def follow(self, pid, done):
        self.followed.append((pid, done))
        return True

    def signal(self, pid, sig):
        self.signals.append((pid, sig))

    def network(self):
        return self.net

    def saving(self):
        return self.is_saving

    def on_battery(self):
        return self.battery

    def browser(self):
        return self.has_browser

    # ---- the test's hands
    def go(self, seconds):
        """Time passes; what comes due happens."""
        end = self.time + seconds
        while True:
            due = [(when, 0, job) for job in self.jobs for when in [job[0]]] + [(w, 1, n) for n, (w, _c) in self.timers.items()]
            due = min((d for d in due if d[0] <= end), default=None, key=lambda d: d[:2])
            if due is None:
                break
            self.time = max(self.time, due[0])
            if due[1] == 0:
                self.jobs.remove(due[2])
                due[2][1]()
            else:
                self.timers.pop(due[2])[1]()
        self.time = end

    def end(self, ident, code=0, result="ok", took=25):
        """The process for IDENT ends as kite-webapp would."""
        pid = next(p for p, r in self.running.items() if r[1] == ident)
        what, _ident, done = self.running.pop(pid)
        if what == "check":
            if result == "killed":
                store.note(ident, running="check")
            elif code == 0:
                store.note(ident, when=self.now() - 1, result=result, running="")
        self.time += took
        done(code)

    def names(self):
        return [r[:2] for r in self.running.values()]


@pytest.fixture
def world(tmp_path, monkeypatch):
    home(tmp_path, monkeypatch)
    return World()


def keeper(world, *apps):
    for app in apps:
        record(store, app.pop("id"), created=NOON, **app)
    k = webapps.Keeper(world)
    k.changed()
    k.read()
    return k


def test_nothing_to_do_is_nothing_at_all(world):
    keeper(world, {"id": "chat1"}, {"id": "chat2"})
    assert world.jobs == [] and world.timers == {} and world.started == []


def test_one_waker_for_all_and_one_check_at_a_time(world):
    keeper(world, *({"id": "chat%d" % n, "background": "times", "every": 15} for n in range(3)))
    assert len(world.jobs) == 1
    world.go(899)
    assert world.started == []
    world.go(1)
    assert world.started == [(NOON + 900, "check", "chat0")] and world.jobs == []        # on the shared quarter of an hour
    world.end("chat0")
    assert world.names() == [("check", "chat1")]
    world.end("chat1")
    world.end("chat2")
    assert world.names() == [] and len(world.jobs) == 1
    assert world.jobs[0][0] == NOON + 1800                                               # the next one is together again


def test_a_check_that_was_cut_off_is_made_again_once(world):
    keeper(world, {"id": "chat1", "background": "times"}, {"id": "chat2", "background": "times"})
    world.go(900)
    world.end("chat1", code=-9, result="killed")
    assert world.names() == [("check", "chat2")]
    world.end("chat2")
    assert world.names() == [("check", "chat1")]
    world.end("chat1", code=-9, result="killed")
    assert world.names() == [] and store.state("chat1")["result"] == "cut" and len(world.jobs) == 1
    before = len(world.started)
    world.go(600)
    assert len(world.started) == before


def test_a_round_is_one_waking_up_all_day(world):
    """Three apps of 40 s each: not the first on the quarter and the others each at a time of its own."""
    keeper(world, *({"id": "chat%d" % n, "background": "times", "every": 15} for n in range(3)))
    wakings = 0
    for _ in range(96):
        world.go(900 - world.time % 900 if world.time % 900 else 0)
        if not world.running:
            world.go(900)
        wakings += 1
        while world.running:
            world.end(next(iter(world.running.values()))[1], took=40)
        assert len(world.jobs) == 1 and world.jobs[0][0] % 900 == 0
    counts = [len([s for s in world.started if s[2] == "chat%d" % n]) for n in range(3)]
    assert counts == [96, 96, 96]


@pytest.mark.parametrize("battery,part", [(True, .26), (False, .51)])
def test_a_browser_does_not_run_all_day(world, battery, part):
    """Twenty apps of 80 s every five minutes: on battery a quarter of the time at most, each in its turn."""
    world.battery = battery
    keeper(world, *({"id": "chat%02d" % n, "background": "times", "every": 5} for n in range(20)))
    busy = 0
    while world.time < NOON + 12 * 3600:
        if world.running:
            world.end(next(iter(world.running.values()))[1], took=80)
            busy += 80
        else:
            world.go(10)
    assert busy / (12 * 3600) < part
    counts = [len([s for s in world.started if s[2] == "chat%02d" % n]) for n in range(20)]
    assert max(counts) - min(counts) <= 1 and min(counts) >= (6 if battery else 12)


def test_the_rest_holds_when_the_network_comes_back(world):
    world.battery = True
    k = keeper(world, {"id": "chat1", "background": "times", "every": 5})
    world.go(300)
    world.end("chat1", took=200)
    for _ in range(10):
        world.net = (False, False, False)
        k.changed()
        world.go(20)
        world.net = (True, False, False)
        k.changed()
        world.go(20)
    assert len(world.started) == 1
    world.battery = False                               # plugged in: a shorter rest
    k.window_gone()
    world.go(400)
    assert len(world.started) == 2


def test_too_many_for_one_round_take_turns(world):
    """Twenty apps every five minutes, 40 s each: nobody waits for ever, nobody is asked twice as often."""
    keeper(world, *({"id": "chat%02d" % n, "background": "times", "every": 5} for n in range(20)))
    while world.time < NOON + 6 * 3600:
        if world.running:
            world.end(next(iter(world.running.values()))[1], took=40)
        else:
            world.go(30)
    counts = [len([s for s in world.started if s[2] == "chat%02d" % n]) for n in range(20)]
    assert max(counts) - min(counts) <= 1 and min(counts) >= 12          # (13 minutes of it, and as long a rest)


@pytest.mark.parametrize("by", [-30 * 86400, -3600, 30 * 86400])
def test_a_clock_that_is_set_stops_nothing(world, by):
    k = keeper(world, {"id": "chat1", "background": "times"})
    world.go(900)
    world.end("chat1")
    world.set = by
    k.read()                                            # (another shell, a changed setting)
    before = len(world.started)
    for _ in range(8):
        world.go(900)
        if world.running:
            world.end("chat1")
    assert 7 <= len(world.started) - before <= 9
    again = webapps.Keeper(world)                       # and the same after a new sign-in
    again.changed()
    again.read()
    before = len(world.started)
    world.go(1300)
    assert len(world.started) > before


def test_a_state_from_the_future(world):
    """The clock was wrong when it was written down, and a new session finds it."""
    record(store, "chat1", background="times", created=NOON)
    store.note("chat1", when=NOON + 30 * 86400, result="ok")
    k = webapps.Keeper(world)
    k.changed()
    k.read()
    world.go(1300)
    assert world.names() == [("check", "chat1")]


def test_who_has_waited_longest_is_first(world):
    for n, ago in enumerate((1000, 5000, 3000)):
        record(store, "chat%d" % n, background="times", created=NOON - ago)
    k = webapps.Keeper(world)
    k.changed()
    k.read()
    world.go(1300)
    for _ in range(3):
        world.end(next(iter(world.running.values()))[1])
    assert [s[2] for s in world.started] == ["chat1", "chat2", "chat0"]


def test_after_battery_saver_or_a_paid_connection_it_goes_on_soon(world):
    k = keeper(world, {"id": "chat1", "background": "times", "every": 60}, {"id": "chat2", "background": "times", "saver": "off"})
    world.net = (True, False, True)
    k.changed()
    world.go(3700)
    assert world.started == []
    world.net = (True, False, False)
    k.changed()
    world.go(60)
    assert world.names() == [("check", "chat1")] or world.names() == [("check", "chat2")]
    while world.running:
        world.end(next(iter(world.running.values()))[1])
    world.is_saving = True
    k.changed()
    before = len(world.started)
    world.go(2000)
    assert len(world.started) == before
    world.is_saving = False
    k.changed()
    world.go(60)
    assert world.names() == [("check", "chat2")]


def test_an_opened_keyring_is_noticed(world):
    k = keeper(world, {"id": "chat1", "background": "times", "every": 60}, {"id": "chat2", "background": "always"})
    world.go(webapps.BETWEEN)
    world.end("chat2", code=3, took=0)
    while ("check", "chat1") not in world.names():
        world.go(10)
    world.end("chat1", code=3, took=0)
    world.end("chat2", code=3, took=0) if ("stay", "chat2") in world.names() else None
    k.unlocked()
    world.go(60)
    assert sorted(world.names()) == [("check", "chat1"), ("stay", "chat2")]


def test_nothing_while_offline_and_soon_once_when_back(world):
    k = keeper(world, {"id": "chat1", "background": "times", "every": 5})
    world.net = (False, False, False)
    k.changed()
    world.go(4000)
    assert world.started == []
    world.net = (True, True, False)                 # a hotel's page is not the internet
    k.changed()
    world.go(60)
    assert world.started == []
    world.net = (True, False, False)
    k.changed()
    k.changed()
    world.go(webapps.SOON)
    assert [s[1:] for s in world.started] == [("check", "chat1")]
    world.end("chat1")
    world.go(100)
    assert len(world.started) == 1


def test_signed_in_while_offline(world):
    world.net = (False, False, False)
    k = keeper(world, {"id": "chat1", "background": "times"})
    world.go(1000)
    assert world.started == []
    world.net = (True, False, False)
    k.changed()
    world.go(webapps.SOON)
    assert [s[2] for s in world.started] == ["chat1"]


def test_after_a_sleep_it_waits_for_the_network(world):
    keeper(world, {"id": "chat1", "background": "times"})
    when, callback = world.jobs.pop()
    world.time = when + 7200                        # the computer slept through its moment
    callback()
    assert world.started == []
    world.go(webapps.SOON)
    assert len(world.started) == 1


def test_metered_saver_and_an_open_window(world):
    k = keeper(world, {"id": "chat1", "background": "times"}, {"id": "chat2", "background": "times", "metered": True},
               {"id": "chat3", "background": "times", "saver": "off", "metered": True})
    world.net = (True, False, True)
    world.go(900)
    assert world.names() == [("check", "chat2")]
    world.end("chat2")
    world.end("chat3")
    assert world.names() == []
    world.is_saving = True
    k.changed()
    start = len(world.started)
    world.go(3600)
    assert [s[2] for s in world.started[start:]] == ["chat2"]        # twice as rare; chat1 is metered, chat3 not at all


def test_while_the_window_is_open_nobody_looks(world):
    keeper(world, {"id": "chat1", "background": "times"})
    fd = lock.take("chat1", "window")
    try:
        world.go(2000)
        assert world.started == []
    finally:
        os.close(fd)
    world.go(1000)
    assert len(world.started) == 1


def test_not_now_is_no_reason_to_ask_again_and_again(world):
    """The keyring is locked: kite-webapp says 3."""
    keeper(world, {"id": "chat1", "background": "times", "every": 15})
    world.go(900)
    world.end("chat1", code=3, took=1)
    world.go(800)
    assert len(world.started) == 1
    world.go(200)
    assert len(world.started) == 2


def test_switched_off_while_it_waits(world):
    k = keeper(world, {"id": "chat1", "background": "times"}, {"id": "chat2", "background": "times"})
    world.go(900)
    store.change("chat2", background="off")
    k.read()
    world.end("chat1")
    assert world.names() == []
    store.remove("chat1")
    k.read()
    assert world.jobs == []


# ---- connected
def test_connections_begin_one_after_the_other_and_come_back(world):
    keeper(world, *({"id": "chat%d" % n, "background": "always"} for n in range(3)))
    world.go(webapps.BETWEEN)
    assert world.names() == [("stay", "chat0")]
    world.go(webapps.BETWEEN * 2)
    assert len(world.names()) == 3 and world.jobs == []
    world.end("chat1", code=4, took=0)                                  # it broke
    world.go(5)
    assert len(world.names()) == 2
    world.go(webapps.BACK_OFF[0] + webapps.BETWEEN)
    assert len(world.names()) == 3
    for wait in webapps.BACK_OFF[1:] + webapps.BACK_OFF[-1:]:           # and again: ever more slowly
        world.end("chat1", code=4, took=0)
        world.go(wait - 5)
        assert len(world.names()) == 2
        world.go(10 + webapps.BETWEEN)
        assert len(world.names()) == 3


def test_the_window_takes_it_and_it_comes_back_after(world):
    k = keeper(world, {"id": "chat1", "background": "always"})
    world.go(webapps.BETWEEN)
    fd = lock.take("chat1", "window")
    world.end("chat1", code=0, took=0)
    k.window_gone()
    world.go(5000)
    assert world.names() == []
    os.close(fd)
    k.window_gone()
    world.go(webapps.BETWEEN)
    assert world.names() == [("stay", "chat1")]


def test_ended_by_a_person_it_is_not_back_at_once(world):
    keeper(world, {"id": "chat1", "background": "always"})
    world.go(webapps.BETWEEN)
    world.end("chat1", code=0, took=0)
    world.go(webapps.ENDED - 10)
    assert world.names() == []
    world.go(20 + webapps.BETWEEN)
    assert world.names() == [("stay", "chat1")]


def test_other_settings_begin_it_again(world):
    k = keeper(world, {"id": "chat1", "background": "always"})
    world.go(webapps.BETWEEN)
    pid = next(iter(world.running))
    store.change("chat1", every=30)                                     # nothing to it
    k.read()
    assert world.signals == []
    store.change("chat1", url="https://other.example.org/")
    k.read()
    assert world.signals == [(pid, 15)]
    world.end("chat1", code=0, took=0)
    world.go(webapps.BETWEEN)
    assert world.names() == [("stay", "chat1")]


def test_a_connection_on_money_or_battery(world):
    k = keeper(world, {"id": "chat1", "background": "always", "saver": "off"})
    world.go(webapps.BETWEEN)
    pid = next(iter(world.running))
    world.net = (True, False, True)
    k.changed()
    assert (pid, 15) in world.signals
    world.end("chat1", code=0, took=0)
    world.net, world.is_saving = (True, False, False), True
    k.changed()
    world.go(600)
    assert world.names() == []
    world.is_saving = False
    k.changed()
    world.go(webapps.BETWEEN)                                           # at once: it was not a person who ended it
    assert world.names() == [("stay", "chat1")]


def test_back_online_it_is_told(world):
    k = keeper(world, {"id": "chat1", "background": "always"})
    world.go(webapps.BETWEEN + 60)
    world.net = (False, False, False)
    k.changed()
    assert [s for _p, s in world.signals] == [12]                       # "Connected" is not said any more
    world.net = (True, False, False)
    k.changed()
    k.changed()
    assert [s for _p, s in world.signals] == [12, 10]
    k.woke()
    assert [s for _p, s in world.signals] == [12, 10, 10]               # after a sleep: does the site still answer?


def test_a_shell_that_starts_again_finds_its_connections(world):
    fd = lock.take("chat1", "stay")
    try:
        k = keeper(world, {"id": "chat1", "background": "always"})
        world.go(60)
        assert world.started == [] and [p for p, _d in world.followed] == [os.getpid()]
        store.change("chat1", background="off")
        k.read()
        assert world.signals == [(os.getpid(), 15)]
    finally:
        os.close(fd)


def test_the_end_of_the_session(world):
    k = keeper(world, {"id": "chat1", "background": "always"}, {"id": "chat2", "background": "times"})
    world.go(webapps.BETWEEN)
    pid = next(iter(world.running))
    k.stop()
    assert world.signals == [(pid, 15)] and world.jobs == [] and world.timers == {}
    world.end("chat1", code=0)
    world.go(9999)
    assert world.names() == []


def test_after_the_sign_in_the_desktop_comes_first(world):
    for n in (1, 2):
        record(store, "chat%d" % n, background="always")
    k = webapps.Keeper(world, early=True)
    k.changed()
    k.read()
    world.go(webapps.SIGNED_IN - 1)
    assert world.started == []
    world.go(1 + webapps.BETWEEN)
    assert len(world.names()) == 2


def test_one_that_cannot_connect_holds_up_nobody(world):
    keeper(world, {"id": "chat1", "background": "always"}, {"id": "chat2", "background": "always"})
    fd = lock.take("chat1", "window")                   # opened in the seconds before its turn
    world.go(webapps.BETWEEN * 2)
    os.close(fd)
    assert world.names() == [("stay", "chat2")]


def test_what_is_no_news_does_nothing(world, monkeypatch):
    k = keeper(world, {"id": "chat1", "background": "always"})
    asked = []
    monkeypatch.setattr(k, "connect", lambda: asked.append(1))
    for _ in range(50):
        k.changed()                                     # quick.Status tells of each step of the volume
    assert asked == []


# ---- whose is it
def test_a_connection_that_is_only_starting_is_left_alone(world):
    """It has no ears yet: a signal would end it."""
    k = keeper(world, {"id": "chat1", "background": "always"})
    world.go(webapps.BETWEEN)
    world.net = (False, False, False)
    k.changed()
    assert world.signals == []


def test_the_last_title_says_what_was_left_unread(tmp_path, monkeypatch):
    home(tmp_path, monkeypatch)
    webapps.left_with(["brave-a.example__-kite-webapp-chat1"], "(2) Chat")
    webapps.left_with(["brave-browser"], "(9) Not ours")
    webapps.left_with([], "x")
    assert os.listdir(store.run_dir()) == ["chat1.title"]


def test_whose_window_and_whose_process():
    assert webapps.of_window("brave-a.example.org__room_7-kite-webapp-chat3f2a") == "kite-webapp-chat3f2a"
    assert webapps.of_window("brave-browser") is None and webapps.of_window(None) is None
    profile = "--user-data-dir=/home/a b/.local/share/kite/webapps/chat3f2a/profile"
    assert webapps.of_command(["/usr/bin/brave", profile, "--app=x"]) == "kite-webapp-chat3f2a"
    assert webapps.of_command(["/opt/brave.com/brave/brave --enable-features=X %s --app=x" % profile]) == "kite-webapp-chat3f2a"
    assert webapps.of_command(["/usr/bin/python3", "-I", "/usr/lib/kite/webapps/kite-webapp", "stay", "chat3f2a"]) == "kite-webapp-chat3f2a"
    for other in (["brave", "--user-data-dir=/home/a/.config/Brave"], [], ["brave", profile + "-other"], ["kite-webapp", "stay", "../x"]):
        assert webapps.of_command(other) is None


def test_the_part_loads_nothing_without_an_app(tmp_path, monkeypatch):
    home(tmp_path, monkeypatch)
    assert not webapps.is_any()
    record(store)
    assert webapps.is_any()
    from kiteshell import taskbar
    monkeypatch.setattr(taskbar, "pins_path", lambda: str(tmp_path / "taskbar.json"))
    with open(tmp_path / "taskbar.json", "w") as f:
        json.dump({"pins": ["kite-files.desktop", "kite-webapp-gone1.desktop", "kite-webapp-chat1.desktop"]}, f)
    part = webapps.Part.__new__(webapps.Part)
    part.store = store
    part.tidy_pins()
    assert taskbar.load_pins() == ["kite-files.desktop", "kite-webapp-chat1.desktop"]
