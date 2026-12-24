"""kite-powerd's idle timeline (kiteshell/powerpolicy.py): events in, actions
out. No GLib, no D-Bus, no clock: the tests say what time it is."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

from kiteshell import idlepolicy, powerpolicy as P  # noqa: E402


def kinds(actions, drop=("timer", "state", "watch", "inhibit")):
    return [a for a in actions if a[0] not in drop]


def timer(actions):
    return [a[1] for a in actions if a[0] == "timer"][-1]


def states(actions):
    return [a[1] for a in actions if a[0] == "state"]


def machine(on_battery=True, **plan):
    m = P.Machine(P.Plan(**plan), on_battery=on_battery)
    first = m.start(0)
    return m, first


# ------------------------------------------------------------------ the plan --
def test_defaults_are_kiteos_1x_times():
    plan = P.make_plan(idlepolicy.settings("/nonexistent"), "ac")
    assert (plan.lock, plan.dim, plan.sleep_battery, plan.sleep_plugged) == (600, 120, 1800, 0)
    assert P.make_plan(idlepolicy.settings("/nonexistent"), "balanced").lock == 300
    assert P.make_plan(idlepolicy.settings("/nonexistent"), "saving").lock == 300
    assert plan.dpms(True) is None                        # no per-source keys: the compositor's one time


def test_live_plan_never_locks_or_sleeps():
    conf = dict(idlepolicy.settings("/nonexistent"), LOCK_AFTER=60, SLEEP_PLUGGED_IN=60)
    plan = P.make_plan(conf, "ac", live=True, screen_default=300)
    assert (plan.lock, plan.sleep_battery, plan.sleep_plugged, plan.dim) == (0, 0, 0, 120)
    assert plan.dpms(True) is None and plan.screen_off(True) == 0


def test_screen_off_per_source():
    plan = P.Plan(screen_battery=120, screen_plugged=0, screen_default=300)
    assert plan.dpms(True) == 120 and plan.dpms(False) == -1
    assert plan.screen_off(True) == 120 and plan.screen_off(False) == 0
    assert P.Plan(screen_default=300).screen_off(False) == 300


def test_threshold_is_the_first_stage_of_any_source():
    assert P.Plan(dim=120, lock=600).threshold() == 120
    assert P.Plan(dim=0, lock=0, sleep_battery=0, sleep_plugged=3600).threshold() == 3600
    assert P.Plan(dim=0, lock=0, sleep_battery=0, sleep_plugged=0).threshold() is None
    assert P.Plan(dim=0, lock=0, sleep_battery=0, screen_default=60).threshold() == 60


# ------------------------------------------------------------ the timeline --
def test_start_asks_the_compositor_for_the_first_stage():
    m, first = machine()
    assert ("watch", 120) in first and states(first) == ["active"] and timer(first) is None


def test_on_battery_dim_then_lock_then_sleep():
    m, _ = machine()
    out = m.idle(120, 120)                                 # the compositor: idle for 120 s
    assert kinds(out) == [("dim",)] and states(out) == ["dimmed"]
    assert timer(out) == pytest.approx(480)                # the lock at 600
    out = m.tick(600)
    assert kinds(out) == [("lock",)]
    m.set_locked(True, 601)
    out = m.tick(1800)
    assert kinds(out) == [("sleep",)] and timer(out) is None


def test_plugged_in_no_dim_and_no_sleep():
    m, _ = machine(on_battery=False)
    out = m.idle(120, 120)
    assert kinds(out) == [] and timer(out) == pytest.approx(480)
    assert kinds(m.tick(600)) == [("lock",)]
    assert timer(m.tick(601)) is None                      # nothing more while plugged in


def test_someone_back_undims_and_starts_again():
    m, _ = machine()
    m.idle(120, 120)
    out = m.active(130)
    assert kinds(out) == [("undim",)] and states(out) == ["active"] and timer(out) is None
    out = m.idle(300, 120)                                 # a new stretch: everything again
    assert kinds(out) == [("dim",)]


def test_unplugging_after_a_long_idle_sleeps_after_the_grace():
    """kite-idle's timeouts fired once: a charger pulled after 30 minutes idle
    never slept the computer. Now it sleeps GRACE seconds later."""
    m, _ = machine(on_battery=False)
    m.idle(120, 120)
    m.tick(600)
    m.set_locked(True, 600)
    out = m.set_battery(True, 3000)
    assert kinds(out) == [] and timer(out) == pytest.approx(P.GRACE)
    assert kinds(m.tick(3000 + P.GRACE)) == [("dim",), ("sleep",)]


def test_plugging_in_undims_and_cancels_the_sleep():
    m, _ = machine()
    m.idle(120, 120)
    out = m.set_battery(False, 200)
    assert kinds(out) == [("undim",)]
    m.set_locked(True, 600)
    assert ("sleep",) not in kinds(m.tick(5000))


def test_new_times_count_at_once():
    m, _ = machine()
    m.idle(120, 120)
    out = m.set_plan(P.Plan(lock=0, dim=0, sleep_battery=0), 200)
    assert kinds(out) == [("undim",)] and ("watch", None) in out and timer(out) is None
    out = m.set_plan(P.Plan(lock=150), 210)                # already past 150 s: after the grace
    assert timer(out) == pytest.approx(P.GRACE)


def test_a_screen_hold_stops_everything_and_holds_the_inhibitor():
    m, _ = machine()
    m.idle(120, 120)
    out = m.set_holds(True, False, 130)
    assert ("inhibit", True) in out and kinds(out) == [("undim",)] and timer(out) is None
    assert kinds(m.tick(10000)) == []
    out = m.set_holds(False, False, 10000)
    assert ("inhibit", False) in out


def test_stay_awake_lets_the_screen_go_but_not_the_computer():
    m, _ = machine(sleep_battery=900)
    m.set_holds(False, True, 0)
    m.idle(120, 120)
    assert kinds(m.tick(600)) == [("lock",)]
    assert ("sleep",) not in kinds(m.tick(5000))
    out = m.set_holds(False, False, 5000)                  # the copy is done: sleep after the grace
    assert timer(out) == pytest.approx(P.GRACE)
    assert kinds(m.tick(5000 + P.GRACE)) == [("sleep",)]


def test_a_sleep_held_off_is_tried_again():
    m, _ = machine(lock=0, dim=0, sleep_battery=1800)
    out = m.idle(1800, 1800)                               # the only stage: due at once
    assert kinds(out) == [("sleep",)]
    out = m.sleep_blocked(1801)                             # a player plays
    assert timer(out) == pytest.approx(P.RETRY)
    assert kinds(m.tick(1801 + P.RETRY)) == [("sleep",)]


def test_lock_before_sleep_and_the_delay_again_on_waking():
    m, _ = machine()
    out = m.prepare_sleep(True, 50)
    assert kinds(out) == [("lock-before-sleep",)] and states(out) == ["asleep"]
    out = m.prepare_sleep(False, 51)
    assert kinds(out) == [("resumed",)] and states(out) == ["active"]


def test_live_session_never_locks_before_sleep():
    m = P.Machine(P.Plan(live=True))
    m.start(0)
    assert kinds(m.prepare_sleep(True, 1)) == []


def test_woken_without_anyone_there_sleeps_again():
    m, _ = machine(lock=600, dim=120, sleep_battery=1800)
    m.idle(120, 120)
    m.tick(600)
    m.set_locked(True, 600)
    m.tick(1800)                                           # sleep asked
    m.prepare_sleep(True, 1800)
    out = m.prepare_sleep(False, 1801)                     # a network wake: nobody touched anything
    assert timer(out) == pytest.approx(1800)               # a fresh stretch (dimmed already, locked)
    assert kinds(m.tick(3601)) == [("sleep",)]


def test_the_lid_opening_undims_but_keeps_the_timeline():
    m, _ = machine()
    m.set_lid(True, 0)
    m.idle(120, 120)
    out = m.set_lid(False, 130)
    assert kinds(out) == [("undim",)] and timer(out) == pytest.approx(470)


def test_dpms_given_to_the_compositor_only_when_it_changes():
    m = P.Machine(P.Plan(screen_battery=60, screen_plugged=600), on_battery=True, dpms_now=60)
    assert [a for a in m.start(0) if a[0] == "dpms"] == []
    assert [a for a in m.set_battery(False, 1) if a[0] == "dpms"] == [("dpms", 600)]
    assert [a for a in m.set_battery(False, 2) if a[0] == "dpms"] == []
    assert [a for a in m.set_plan(P.Plan(screen_battery=60, screen_plugged=0), 3) if a[0] == "dpms"] == [("dpms", -1)]


def test_state_reports_screen_off_from_the_compositor_time():
    m = P.Machine(P.Plan(lock=0, dim=0, sleep_battery=0, screen_default=300), on_battery=True)
    m.start(0)
    out = m.idle(300, 300)
    assert states(out) == ["screen-off"]
    assert states(m.active(301)) == ["active"]


def test_order_follows_the_times():
    m, _ = machine(dim=120, lock=60, sleep_battery=90)
    out = m.idle(60, 60)
    assert kinds(out) == [("lock",)]
    assert kinds(m.tick(90)) == [("sleep",)]
    assert kinds(m.tick(120)) == [("dim",)]
