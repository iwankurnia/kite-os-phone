"""What Files on the phone lends the laptop's drive tools (format, check, repair), and when a card may be taken out."""
import os
import re
import threading
import time
import types

import pytest
from gi.repository import GLib

import ownstorage
from kitefiles import udisks
from kitemedia.files import jobs, window

TOOLS = os.path.join(os.path.dirname(udisks.__file__), "drivetools.py")


def test_the_drive_tools_find_what_they_ask_the_window_for():
    """Format, Check and Repair did nothing at all on the phone: its Jobs had no task()."""
    with open(TOOLS, encoding="utf-8") as f:
        text = f.read()
    asked = set(re.findall(r"\bwindow\.jobs\.([a-z_]+)", text))
    assert asked and not [name for name in asked if not hasattr(jobs.Jobs, name)]
    asked = set(re.findall(r"\bwindow\.([a-z_]+)\(", text))
    assert asked and not [name for name in asked if not hasattr(window.FilesWindow, name)]


@pytest.fixture
def work(monkeypatch):
    monkeypatch.setattr(jobs, "awake", None)
    monkeypatch.setattr(jobs, "Line", lambda *_a, **_k: types.SimpleNamespace(show=lambda *a, **k: None, close=lambda: None))
    said = []
    monkeypatch.setattr(jobs.km, "Sheet", lambda _w, title, text="", **_k: types.SimpleNamespace(open=lambda: said.append((title, text))))
    app = types.SimpleNamespace(hold=lambda: None, release=lambda: None)
    out = jobs.Jobs(app, lambda _make: types.SimpleNamespace(is_active=lambda: True))
    out.said = said
    return out


def run(work, what, progress):
    over = []
    job = work.task("Checking “CAMERA”", "icon", "check “CAMERA”", what, progress, udisks.Cancel(), lambda *r: over.append(r))
    words = []
    end = time.monotonic() + 10
    while not over:
        assert time.monotonic() < end
        words.append((job.fraction(), job.words()))
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)
    return over[0], words


def test_a_card_is_checked_as_a_job(work):
    progress, on = udisks.Progress("Checking the file system…"), threading.Event()
    progress.fraction = 0.5

    def check(cancel):
        assert not cancel.is_set()
        on.wait(0.05)
        return True
    result, words = run(work, check, progress)
    assert result == (True, None) and words[0] == (0.5, "Checking the file system 50 %")

    def fails(_cancel):
        raise udisks.DriveError("The card is write-protected.")
    result, _words = run(work, fails, udisks.Progress())
    assert isinstance(result[1], udisks.DriveError) and work.said == [("Could not check “CAMERA”", "The card is write-protected.")]


def test_a_card_that_cannot_be_pushed_out_can_be_taken_out(tmp_path):
    """A card's slot has no motor: "eject" fails, after everything was written and closed."""
    node = "/dev/null"                          # 1:3
    drive = types.SimpleNamespace(get_volumes=lambda: [types.SimpleNamespace(get_identifier=lambda _kind: node)])
    table = tmp_path / "mountinfo"
    table.write_text("36 35 8:1 / /media/robin/BOOTS rw - vfat /dev/sda1 rw\n")
    assert ownstorage.nothing_open(drive, str(table))
    table.write_text("36 35 1:3 / /media/robin/CANON rw - vfat /dev/mmcblk0p1 rw\n")
    assert not ownstorage.nothing_open(drive, str(table))
    assert not ownstorage.nothing_open(object(), str(table))


def test_a_server_nobody_has_met_is_asked_about_in_plain_words():
    from kitemedia.files import drives
    said = ("Identity Verification Failed\nVerifying the identity of “192.168.77.1 (192.168.77.1)” failed, this happens when you log in to a "
            "computer the first time.\n\nThe identity sent by the remote computer is “SHA256:abc/def”. If you want to be absolutely sure it is "
            "safe to continue, contact the system administrator.")
    words, choices = drives.met_first(said, ["Log In Anyway", "Cancel Login"])
    assert words.startswith("Is this the right computer?\n") and "192.168.77.1 before" in words and "SHA256:abc/def" in words
    assert choices == ["It is the right one", "Cancel"]             # in the order they were asked: the number is the answer
    assert drives.met_first("In use\nby Notes", ["Unmount Anyway", "Cancel"]) == ("In use\nby Notes", ["Unmount Anyway", "Cancel"])
