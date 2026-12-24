"""The notification after a start that followed a kernel crash
(kiteshell/crashnotice.py). Everything in tmp_path: a made-up pstore
archive, a made-up /proc/stat and a stand-in for the session bus."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "shell"))

from kiteshell import crashnotice  # noqa: E402

BOOT = 1766312500                  # this start


def archive(tmp_path, kind="Panic", moved=BOOT + 5, name="dmesg-efi-1766312345"):
    root = tmp_path / "pstore"
    record = root / name / "001"
    record.mkdir(parents=True)
    (record / "dmesg.txt").write_text("%s#1 Part1\n<0>Kernel panic - not syncing\n" % kind)
    os.utime(str(record / "dmesg.txt"), (moved, moved))
    return root


def proc_stat(tmp_path, btime=BOOT):
    path = tmp_path / "stat"
    path.write_text("cpu  1 2 3\nbtime %d\nprocesses 9\n" % btime)
    return str(path)


def test_boot_time(tmp_path):
    assert crashnotice.boot_time(proc_stat(tmp_path)) == BOOT
    assert crashnotice.boot_time(str(tmp_path / "missing")) is None


def test_a_panic_moved_there_in_this_start_is_new(tmp_path):
    root = archive(tmp_path)
    assert crashnotice.new_crashes(str(root), BOOT) == ["dmesg-efi-1766312345/001"]
    assert crashnotice.new_crashes(str(root), BOOT, seen={"dmesg-efi-1766312345/001"}) == []
    assert crashnotice.new_crashes(str(root), None) == []          # no start time: nothing said


def test_an_older_record_or_an_oops_says_nothing(tmp_path):
    old = archive(tmp_path / "a", moved=BOOT - 3 * 86400)          # from a start days ago
    assert crashnotice.new_crashes(str(old), BOOT) == []
    oops = archive(tmp_path / "b", kind="Oops")                    # the computer may have run on
    assert crashnotice.new_crashes(str(oops), BOOT) == []
    assert crashnotice.new_crashes(str(tmp_path / "none"), BOOT) == []


class Bus:
    def __init__(self):
        self.calls = []

    def signal_subscribe(self, *a):
        return 7

    def signal_unsubscribe(self, _id):
        pass

    def call(self, name, path, iface, method, params, *rest):
        self.calls.append((method, params.unpack()))


class App:
    def __init__(self, bus):
        self.bus = bus

    def get_dbus_connection(self):
        return self.bus


def test_told_once_then_kept_quiet(tmp_path):
    root = archive(tmp_path)
    state = tmp_path / "state" / "crash-notice"
    bus = Bus()
    crashnotice.Notice(App(bus), str(root), proc_stat(tmp_path), str(state)).start()
    assert [c[0] for c in bus.calls] == ["Notify"]
    app_name, _id, _icon, title, _body, actions, _hints, _timeout = bus.calls[0][1]
    assert title == "KiteOS stopped unexpectedly last time" and actions == ["report", "Report a problem"]
    assert state.read_text() == "dmesg-efi-1766312345/001\n"
    bus2 = Bus()                                                   # the shell again, same start
    crashnotice.Notice(App(bus2), str(root), proc_stat(tmp_path), str(state)).start()
    assert bus2.calls == []


def test_nothing_to_tell_touches_nothing(tmp_path):
    (tmp_path / "pstore").mkdir()
    state = tmp_path / "state" / "crash-notice"
    bus = Bus()
    crashnotice.Notice(App(bus), str(tmp_path / "pstore"), proc_stat(tmp_path), str(state)).start()
    assert bus.calls == [] and not state.exists()


def test_the_shell_starts_it_and_it_never_polls():
    from kiteshell import app
    assert "crashnotice" in app.MODULES and "crashnotice" not in app.FIRST
    text = open(crashnotice.__file__, encoding="utf-8").read()
    assert "timeout_add" not in text and "file_monitor" not in text
