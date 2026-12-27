"""The indexer follows the power mode and Settings > Search's switch
(kiteshell/indexer.py): started with the session by D-Bus activation,
paused with PauseForProcess in Battery saver, resumed with its cookie,
paused again when it comes back, ended when switched off.

A fake LocalSearch (the org.freedesktop.Tracker3.Miner methods of 3.8.2,
as introspected from the real one) runs on a private bus of its own, so
nothing reaches the session's real indexer; the power mode and shell.ini
are files in a scratch folder."""
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.abspath(SHELL))

from gi.repository import Gio, GLib  # noqa: E402

from kiteshell import indexer, shellconf  # noqa: E402

FAKE = r'''
import json, os, signal, sys
from gi.repository import Gio, GLib
LOG = sys.argv[1]
MODE = LOG + ".mode"
def mode():
    try:
        return open(MODE).read().strip()
    except OSError:
        return ""
XML = """<node><interface name="org.freedesktop.Tracker3.Miner">
<method name="GetStatus"><arg type="s" direction="out"/></method>
<method name="Pause"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="i" direction="out"/></method>
<method name="PauseForProcess"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="i" direction="out"/></method>
<method name="Resume"><arg type="i" direction="in"/></method>
<method name="GetPauseDetails"><arg type="as" direction="out"/><arg type="as" direction="out"/></method>
<signal name="Paused"/><signal name="Resumed"/>
</interface></node>"""
pauses, nxt, own_id = {}, [1], [0]
def log(**what):
    with open(LOG, "a") as f:
        f.write(json.dumps(dict(pid=os.getpid(), **what)) + "\n")
def call(conn, sender, path, iface, method, params, inv):
    args = params.unpack()
    log(method=method, args=list(args))
    if method in ("Pause", "PauseForProcess"):
        m = mode()
        if m == "fail-once":
            os.remove(MODE)
            inv.return_dbus_error("org.freedesktop.Tracker3.Miner.Error", "not now")
            return
        cookie = nxt[0]; nxt[0] += 1; pauses[cookie] = args
        if m == "slow":
            # gives the name up at once (a newer indexer takes it), answers later
            os.remove(MODE)
            Gio.bus_unown_name(own_id[0])
            log(method="unowned")
            GLib.timeout_add(600, lambda: (inv.return_value(GLib.Variant("(i)", (cookie,))), False)[1])
        else:
            inv.return_value(GLib.Variant("(i)", (cookie,)))
    elif method == "Resume":
        if args[0] not in pauses:
            inv.return_dbus_error("org.freedesktop.Tracker3.Miner.Error", "Cookie not recognized to resume paused miner")
        else:
            del pauses[args[0]]; inv.return_value(None)
    elif method == "GetStatus":
        inv.return_value(GLib.Variant("(s)", ("Paused" if pauses else "Idle",)))
    else:
        inv.return_value(GLib.Variant("(asas)", ([p[0] for p in pauses.values()], [p[1] for p in pauses.values()])))
loop = GLib.MainLoop()
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
bus.register_object("/org/freedesktop/Tracker3/Miner/Files", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], call)
own_id[0] = Gio.bus_own_name_on_connection(bus, "org.freedesktop.LocalSearch3", Gio.BusNameOwnerFlags.NONE,
                                           lambda *a: log(method="owned"), lambda *a: None)
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (log(method="SIGTERM"), loop.quit(), False)[2])
loop.run()
'''


@pytest.fixture
def world(tmp_path, monkeypatch):
    daemon = shutil.which("dbus-daemon")
    if daemon is None:
        pytest.skip("no dbus-daemon")
    services = tmp_path / "services"
    services.mkdir()
    fake = tmp_path / "fake_localsearch.py"
    fake.write_text(FAKE)
    log = tmp_path / "calls.log"
    (services / "org.freedesktop.LocalSearch3.service").write_text(
        "[D-BUS Service]\nName=org.freedesktop.LocalSearch3\nExec=%s %s %s\n" % (sys.executable, fake, log))
    conf = tmp_path / "bus.conf"
    conf.write_text("""<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen><auth>EXTERNAL</auth>
<servicedir>%s</servicedir>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy>
</busconfig>""" % services)
    proc = subprocess.Popen([daemon, "--config-file=%s" % conf, "--nofork", "--print-address=1"],
                            stdout=subprocess.PIPE, text=True)
    address = proc.stdout.readline().strip()
    # the activated fake reaches this bus, never the session's
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    bus = Gio.DBusConnection.new_for_address_sync(
        address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    power = tmp_path / "run" / "power"
    power.parent.mkdir()
    power.write_text("ac\n")
    monkeypatch.setenv("KITE_POWER_STATE", str(power))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(shellconf, "_watch", None)
    followers = []
    yield {"bus": bus, "power": power, "log": log, "followers": followers,
           "ini": tmp_path / "config" / "kite" / "shell.ini"}
    for f in followers:
        f.stop()
    for line in read(log):
        try:
            os.kill(line["pid"], 15)
        except OSError:
            pass
    bus.close_sync(None)
    proc.terminate()
    proc.wait(5)


def read(log):
    try:
        with open(log) as f:
            return [json.loads(line) for line in f if line.strip()]
    except OSError:
        return []


def calls(w, method=None):
    return [c for c in read(w["log"]) if method is None or c["method"] == method]


def spin(until, seconds=5.0):
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        while ctx.iteration(False):
            pass
        if until():
            return True
        time.sleep(0.01)
    return until()


def set_power(w, mode):
    tmp = str(w["power"]) + ".new"
    with open(tmp, "w") as f:
        f.write(mode + "\n")
    os.replace(tmp, w["power"])          # as kite-power writes it


def follower(w):
    f = indexer.Follower(bus=w["bus"], delay=0)
    w["followers"].append(f)
    assert f.start()
    return f


# ------------------------------------------------------------------ plain --
def test_wanted_pause_and_switch():
    assert indexer.wanted_pause("saving") and not indexer.wanted_pause("balanced")
    assert not indexer.wanted_pause("ac") and not indexer.wanted_pause("")
    assert not indexer.wanted_pause("saving", is_enabled=False)
    assert indexer.enabled({}) and indexer.enabled({"search_index": ""})
    assert not indexer.enabled({"search_index": "false"}) and indexer.enabled({"search_index": "true"})


def test_installed_follows_the_service_file(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_INDEXER_SERVICE_FILE", str(tmp_path / "none.service"))
    assert not indexer.installed()
    assert indexer.start(None) is None                    # left out, quietly
    (tmp_path / "none.service").write_text("")
    assert indexer.installed()


def test_the_shell_module_is_listed():
    from kiteshell import app
    assert "indexer" in app.MODULES and "indexer" not in app.FIRST


# ---------------------------------------------------- with a fake indexer --
def test_started_on_ac_and_not_paused(world):
    f = follower(world)
    assert spin(lambda: f.owner is not None), "the indexer was not started by D-Bus activation"
    spin(lambda: False, 0.3)
    assert calls(world, "PauseForProcess") == [] and f.cookie is None


def test_battery_saver_pauses_and_leaving_it_resumes_with_the_cookie(world):
    f = follower(world)
    assert spin(lambda: f.owner is not None)
    set_power(world, "saving")
    assert spin(lambda: f.cookie is not None), "not paused in Battery saver"
    pause = calls(world, "PauseForProcess")
    assert [c["args"] for c in pause] == [["KiteOS", "Battery saver"]]
    set_power(world, "balanced")
    assert spin(lambda: calls(world, "Resume"))
    assert calls(world, "Resume")[0]["args"] == [1]          # the cookie the pause gave
    assert spin(lambda: f.cookie is None and not f.busy)
    # back and forth: one pause per Battery saver, never two at once
    set_power(world, "saving")
    set_power(world, "saving")
    assert spin(lambda: f.cookie is not None and not f.busy)
    spin(lambda: False, 0.3)
    assert len(calls(world, "PauseForProcess")) == 2


def test_started_in_battery_saver_is_paused_at_once(world):
    set_power(world, "saving")
    f = follower(world)
    assert spin(lambda: f.cookie is not None)
    assert len(calls(world, "PauseForProcess")) == 1


def test_a_restarted_indexer_is_paused_again(world):
    set_power(world, "saving")
    f = follower(world)
    assert spin(lambda: f.cookie is not None)
    first = calls(world, "owned")[0]["pid"]
    os.kill(first, 15)
    assert spin(lambda: f.owner is None)
    assert f.cookie is None                    # the old cookie died with it
    f.start_indexer()                          # (systemd's Restart=on-failure in real life)
    assert spin(lambda: f.cookie is not None)
    assert len(calls(world, "PauseForProcess")) == 2
    assert calls(world, "PauseForProcess")[1]["pid"] != first


def test_switching_off_ends_it_and_on_starts_it(world):
    f = follower(world)
    assert spin(lambda: f.owner is not None)
    world["ini"].parent.mkdir(parents=True, exist_ok=True)
    world["ini"].write_text("[kite-shell]\nsearch_index = false\n")
    assert spin(lambda: calls(world, "SIGTERM") and f.owner is None), "not ended when switched off"
    world["ini"].write_text("[kite-shell]\nsearch_index = true\n")
    assert spin(lambda: f.owner is not None), "not started again when switched on"


def test_switched_off_at_sign_in_it_is_never_started(world):
    world["ini"].parent.mkdir(parents=True, exist_ok=True)
    world["ini"].write_text("[kite-shell]\nsearch_index = false\n")
    f = follower(world)
    spin(lambda: False, 0.5)
    assert f.owner is None and calls(world) == []


def test_a_failed_pause_is_tried_again(world):
    """Review 2026-12-20: an error from Pause left the indexer running in
    Battery saver for good."""
    with open(str(world["log"]) + ".mode", "w") as f:
        f.write("fail-once")
    set_power(world, "saving")
    f = follower(world)
    assert spin(lambda: f.cookie is not None), "not paused after the first pause failed"
    assert len(calls(world, "PauseForProcess")) == 2


def test_a_reply_from_an_indexer_that_has_gone_is_ignored(world):
    """Review 2026-12-20: a newer indexer took the name while a pause was on
    its way to the old one: the new one must be paused too, and the old
    one's late answer (its cookie) not kept."""
    f = follower(world)
    assert spin(lambda: f.owner is not None)
    with open(str(world["log"]) + ".mode", "w") as fh:
        fh.write("slow")
    assert spin(lambda: calls(world, "owned"))                # it writes that down a moment after it has the name
    first = calls(world, "owned")[0]["pid"]
    set_power(world, "saving")
    assert spin(lambda: calls(world, "unowned"))              # the old one let go, answer pending
    f.start_indexer()                                         # D-Bus starts a new one
    assert spin(lambda: len(calls(world, "owned")) == 2)
    assert spin(lambda: [c for c in calls(world, "PauseForProcess") if c["pid"] != first]), \
        "the new indexer got no pause"
    assert spin(lambda: f.cookie is not None and not f.busy)
    spin(lambda: False, 0.8)                                  # the old one's late answer comes
    assert f.cookie is not None and f.owner is not None
    assert len([c for c in calls(world, "PauseForProcess") if c["pid"] != first]) == 1
