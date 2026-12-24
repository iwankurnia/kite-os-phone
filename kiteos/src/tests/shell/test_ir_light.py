"""kite-ir-light: the infrared light of cameras that have to be told. No
camera is touched: /sys is a folder made here and the camera's answers are a
stand-in for fcntl.ioctl."""
import errno
import importlib.machinery
import importlib.util
import os
import re
import subprocess
import sys
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
TOOL = os.path.join(PKG, "usr", "lib", "kite", "kite-ir-light")
TABLE = os.path.join(PKG, "usr", "share", "kite", "hardware", "ir-lights")
VALUE = bytes([1, 3, 2, 0, 0, 0, 0, 0, 0])


class Camera:
    """What the camera would do: says a length, keeps what it is sent."""

    def __init__(self, length=9, error=None):
        self.length, self.error, self.sent, self.opened = length, error, [], []

    def ioctl(self, _fd, request, query):
        assert request == 0xC0107521                    # UVCIOC_CTRL_QUERY on 64-bit
        if self.error:
            raise OSError(self.error, os.strerror(self.error))
        if query.query == 0x85:                         # GET_LEN
            assert query.size == 2
            query.data[0], query.data[1] = self.length & 255, self.length >> 8
        else:
            assert query.query == 0x01                  # SET_CUR, and nothing else ever
            self.sent.append((query.unit, query.selector, bytes(query.data[i] for i in range(query.size))))


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_SYS", str(tmp_path / "sys"))
    monkeypatch.setenv("KITE_DEV", str(tmp_path / "dev"))
    monkeypatch.setenv("KITE_IR_LIGHTS", TABLE)
    loader = importlib.machinery.SourceFileLoader("kite_ir_light_under_test", TOOL)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    module.in_its_own_process = module.in_time
    monkeypatch.setattr(module, "in_time", lambda work: work())        # the stand-in camera is this process's
    (tmp_path / "dev").mkdir()
    return module


def plug(tmp_path, usb, nodes):
    """A USB camera: nodes = [(video number, interface, index)]."""
    whole = tmp_path / "sys" / "devices" / ("usb-" + usb.replace(":", "-"))
    whole.mkdir(parents=True)
    vendor, product = usb.split(":")
    (whole / "idVendor").write_text(vendor + "\n")
    (whole / "idProduct").write_text(product + "\n")
    for number, interface, index in nodes:
        part = whole / ("1-7:1." + str(int(interface)))
        part.mkdir(exist_ok=True)
        (part / "bInterfaceNumber").write_text(interface + "\n")
        node = tmp_path / "sys" / "class" / "video4linux" / ("video%d" % number)
        node.mkdir(parents=True)
        (node / "index").write_text("%d\n" % index)
        os.symlink(str(part), str(node / "device"))
        (tmp_path / "dev" / ("video%d" % number)).write_text("")


YOGA = [(0, "00", 0), (1, "00", 1), (2, "02", 0), (3, "02", 1)]


def test_the_yogas_camera_gets_its_setting_on_the_infrared_part_only(tool, tmp_path, monkeypatch):
    plug(tmp_path, "04f2:b7f5", YOGA)
    camera = Camera()
    monkeypatch.setattr(tool.fcntl, "ioctl", camera.ioctl)
    assert [row[0] for row in tool.listed()] == [str(tmp_path / "dev" / "video2")]
    assert tool.main([]) == 0
    assert camera.sent == [(14, 6, VALUE)]


def test_needed_changes_nothing(tool, tmp_path, monkeypatch):
    camera = Camera()
    monkeypatch.setattr(tool.fcntl, "ioctl", camera.ioctl)
    assert tool.main(["--needed"]) == 1                 # no camera at all
    plug(tmp_path, "04f2:b7f5", YOGA)
    assert tool.main(["--needed"]) == 0
    assert camera.sent == []


def test_a_camera_that_is_not_in_the_table_is_never_written_to(tool, tmp_path, monkeypatch):
    plug(tmp_path, "04f2:b7f6", YOGA)
    camera = Camera()
    monkeypatch.setattr(tool.fcntl, "ioctl", camera.ioctl)
    assert tool.main([]) == 1 and tool.main(["--needed"]) == 1
    assert camera.sent == []


def test_nothing_is_sent_when_the_camera_says_another_length(tool, tmp_path, monkeypatch, capsys):
    plug(tmp_path, "04f2:b7f5", YOGA)
    camera = Camera(length=8)
    monkeypatch.setattr(tool.fcntl, "ioctl", camera.ioctl)
    assert tool.main([]) == 1
    assert camera.sent == [] and "another length" in capsys.readouterr().err


def test_a_camera_that_refuses_or_is_busy_is_said_and_no_more(tool, tmp_path, monkeypatch, capsys):
    plug(tmp_path, "04f2:b7f5", YOGA)
    monkeypatch.setattr(tool.fcntl, "ioctl", Camera(error=errno.ENOENT).ioctl)
    assert tool.main([]) == 1
    os.remove(str(tmp_path / "dev" / "video2"))
    assert tool.main([]) == 1
    assert capsys.readouterr().err.count("kite-ir-light: ") == 2


def test_wrong_words_are_refused(tool):
    assert tool.main(["--search"]) == 2


def test_the_table_is_whole_and_half_lines_are_left_out(tool, tmp_path):
    with open(TABLE, encoding="utf-8") as f:
        lines = [line for line in f.read().split("\n") if line and not line.startswith("#")]
    assert len(tool.table()) == len(lines) >= 1
    for usb, interface, _unit, _selector, _value in tool.table():
        assert re.match(r"^[0-9a-f]{4}:[0-9a-f]{4}$", usb) and re.match(r"^\d\d$", interface)
    broken = tmp_path / "broken"
    broken.write_text("04f2:b7f5\t02\t14\t6\n04f2:b7f5\t02\tx\t6\t01\n04f2:b7f5\t02\t14\t6\tzz\n"
                      "04f2:b7f5\t02\t0\t6\t01\n04f2:b7f5\t02\t14\t6\t\n")
    assert tool.table(str(broken)) == []
    assert tool.table(str(tmp_path / "none")) == []


def test_a_camera_that_does_not_answer_holds_nothing_up(tool, capfd):
    """The kernel waits up to 5 s for one request, and no signal ends that."""
    started = time.monotonic()
    assert tool.in_its_own_process(lambda: time.sleep(3) or 0, seconds=0.3) == 1
    assert time.monotonic() - started < 1.5
    assert "does not answer" in capfd.readouterr().err


def test_the_one_left_behind_holds_on_to_nothing_of_the_sign_ins(tool):
    """A caller that reads our output (kite-face) must see its end at once."""
    code = ("import importlib.machinery,importlib.util,time,sys\n"
            "l=importlib.machinery.SourceFileLoader('t',%r)\n"
            "m=importlib.util.module_from_spec(importlib.util.spec_from_loader('t',l)); l.exec_module(m)\n"
            "sys.exit(m.in_time(lambda: time.sleep(4) or 0, 0.2))" % TOOL)
    started = time.monotonic()
    done = subprocess.run([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
    assert done.returncode == 1 and time.monotonic() - started < 2.5


def test_what_the_process_of_its_own_says_comes_through(tool, capfd):
    assert tool.in_its_own_process(lambda: 0) == 0
    assert tool.in_its_own_process(lambda: print("no such setting", file=sys.stderr) or 1) == 1
    assert "no such setting" in capfd.readouterr().err
    assert tool.in_its_own_process(lambda: 1 // 0) == 1                # a fault of ours is no sign-in's


def test_a_caller_without_descriptors_or_ears_for_its_children(tool):
    """SIGCHLD ignored, 0 to 2 closed: an answer all the same, in time."""
    code = ("import importlib.machinery,importlib.util,os,signal,sys,time\n"
            "l=importlib.machinery.SourceFileLoader('t',%r)\n"
            "m=importlib.util.module_from_spec(importlib.util.spec_from_loader('t',l)); l.exec_module(m)\n"
            "signal.signal(signal.SIGCHLD, signal.SIG_IGN)\n"
            "[os.close(fd) for fd in (0, 1)]\n"
            "good = m.in_time(lambda: 0, 2)\n"
            "t = time.monotonic(); late = m.in_time(lambda: time.sleep(4) or 0, 0.3)\n"
            "os._exit(0 if good == 0 and late == 1 and time.monotonic() - t < 1.5 else 3)" % TOOL)
    assert subprocess.run([sys.executable, "-B", "-c", code], timeout=15).returncode == 0
