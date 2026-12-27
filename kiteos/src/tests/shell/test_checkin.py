"""Shared check-ins (kiteshell/checkin.py): the grid every process shares,
Battery saver's wider grid, never later than a job allows, and the jobs
checked again on waking (a wall clock, not GLib's monotonic one)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

from kiteshell import checkin as C  # noqa: E402

BASE = 1_800_000_000                      # a multiple of 3600 (and of 900)


def test_snap_to_the_shared_grid():
    assert BASE % 3600 == 0
    assert C.snap(BASE + 100, 900) == BASE + 900               # the next quarter hour
    assert C.snap(BASE + 900, 900) == BASE + 900               # on the grid already
    assert C.snap(BASE + 100, 0) == BASE + 100                 # no window: its own time
    assert C.snap(BASE + 100, 300) == BASE + 400               # no grid point in the window: its end
    assert C.snap(BASE + 1, 899) == BASE + 900


def test_two_processes_line_up():
    a = C.snap(BASE + 37, 1200)
    b = C.snap(BASE + 610, 600)
    assert a == b == BASE + 900


def test_battery_saver_grid_is_an_hour_but_never_past_the_window():
    grid = C.grid_for("saving")
    assert grid == 3600 and C.grid_for("ac") == C.grid_for("balanced") == C.grid_for("") == 900
    assert C.snap(BASE + 100, 7200, grid) == BASE + 3600
    assert C.snap(BASE + 100, 900, grid) == BASE + 1000        # the hour is too far: its latest time


class Fake:
    def __init__(self, now=BASE, power="ac"):
        self.now, self.power = now, power
        self.timers = {}
        self.next_id = 1

    def add(self, seconds, fn):
        tid = self.next_id
        self.next_id += 1
        self.timers[tid] = (seconds, fn)
        return tid

    def remove(self, tid):
        self.timers.pop(tid, None)

    def scheduler(self):
        return C.Scheduler(clock=lambda: self.now, add_timer=self.add, remove_timer=self.remove,
                           power_state=lambda: self.power)

    def armed(self):
        return sorted(s for s, _ in self.timers.values())


def test_one_timer_for_the_nearest_job():
    f = Fake()
    s = f.scheduler()
    ran = []
    s.after(120, 900, lambda: ran.append("backup"))
    s.after(3000, 0, lambda: ran.append("later"))
    assert f.armed() == [900]                                  # one timer, to the shared point
    f.now = BASE + 900
    s.check()
    assert ran == ["backup"] and f.armed() == [2100]


def test_a_repeating_job_runs_again_until_it_says_no():
    f = Fake()
    s = f.scheduler()
    count = []
    s.every(3600, 900, lambda: (count.append(1), len(count) < 2)[1])
    for _ in range(3):
        f.now += 3600 + 900
        s.check()
    assert len(count) == 2 and s.pending() == []


def test_a_wake_from_sleep_runs_what_came_due_meanwhile():
    """GLib's timer would come due an hour after waking (its clock stopped
    while asleep); check() on waking runs the job at once."""
    f = Fake()
    s = f.scheduler()
    ran = []
    s.after(600, 300, lambda: ran.append(1))
    f.now += 8 * 3600                                          # a night asleep
    s.check()
    assert ran == [1] and f.timers == {}


def test_a_clock_set_back_only_rearms():
    f = Fake()
    s = f.scheduler()
    ran = []
    s.after(600, 300, lambda: ran.append(1))
    f.now -= 3600
    s.check()
    assert ran == [] and f.armed() == [4500]


def test_battery_saver_moves_jobs_to_the_hour():
    f = Fake(power="saving")
    s = f.scheduler()
    s.after(100, 7200, lambda: None)
    assert f.armed() == [3600]
    f.power = "ac"
    s.check()
    assert f.armed() == [900]


def test_a_failing_job_does_not_stop_the_others():
    f = Fake()
    s = f.scheduler()
    ran = []
    s.after(0, 0, lambda: 1 / 0)
    s.after(0, 0, lambda: ran.append(1))
    s.check()
    assert ran == [1]


def test_cancel():
    f = Fake()
    s = f.scheduler()
    job = s.after(100, 0, lambda: None)
    s.cancel(job)
    assert s.pending() == [] and f.timers == {}


def test_a_far_job_sets_the_timer_a_day_ahead_at_most():
    f = Fake()
    s = f.scheduler()
    s.at(BASE + 400 * 86400, 0, lambda: None)
    assert f.armed() == [C.LONGEST]
    f.now += C.LONGEST
    s.check()                                                  # not due: set again
    assert f.armed() == [C.LONGEST] and len(s.pending()) == 1


def test_a_clock_that_is_set_takes_the_jobs_with_it():
    """"In an hour" stays an hour; "at three o'clock" stays three o'clock."""
    f, ran = Fake(), []
    steady = [1000.0]
    s = C.Scheduler(clock=lambda: f.now, add_timer=f.add, remove_timer=f.remove, power_state=lambda: "ac", steady=lambda: steady[0])
    s.after(3600, 60, lambda: ran.append("after"))
    s.at(BASE + 7200, 60, lambda: ran.append("at"))
    f.now -= 30 * 86400                                 # put back a month, as after a flat battery
    s.check()
    f.now, steady[0] = f.now + 3660, steady[0] + 3660
    s.check()
    assert ran == ["after"]
    f.now, steady[0] = BASE + 7260, steady[0] + 3600
    s.check()
    assert ran == ["after", "at"]
