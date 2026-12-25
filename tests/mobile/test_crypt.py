"""kitecrypt without a screen: the answers of kite-crypt, the words, the card."""
import json
import os
import socket
import sys
import threading
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../kiteos/src/packages/kite-mobile/usr/lib/kite/mobile"))
from kitecrypt import card, client, words  # noqa: E402

KEY = "K7QM-2WXR-9FHD-TB4N-6PZC-VY3J-8GSL-5EAU"


def answering(path, answer):
    ear = socket.socket(socket.AF_UNIX)
    ear.bind(str(path))
    ear.listen(1)
    heard = []

    def work():
        one, _ = ear.accept()
        with one:
            while True:
                some = one.recv(4096)
                if not some:
                    break
                heard.append(some)
            one.sendall(answer)
        ear.close()
    threading.Thread(target=work, daemon=True).start()
    return heard


@pytest.mark.parametrize("answer, wanted", [
    (b"ok\nK7QM\n", ("ok", ["K7QM"])), (b"wrong\n", ("wrong", [])), (b"", ("failed", [])), (b"nonsense\n", ("failed", [])), (b"\xff\xfe\n", ("failed", []))])
def test_answers(tmp_path, monkeypatch, answer, wanted):
    monkeypatch.setattr(client, "SOCKET", str(tmp_path / "s"))
    heard = answering(tmp_path / "s", answer)
    assert client.ask("recovery", "sam", "204118") == wanted
    assert b"".join(heard) == b"recovery\nsam\n204118\n"


def test_nobody_there_and_no_second_line(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "SOCKET", str(tmp_path / "none"))
    assert client.ask("status", "sam") == ("failed", [])
    assert client.state("sam") == {"encrypted": False, "open": False, "saved": False, "possible": False, "keyfiles": 0}
    assert client.ask("check", "sam", "204118\nrecover") == ("failed", [])


def test_state():
    found = client.read_state(["encrypted=yes", "open=no", "keyfiles=2", "saved=no", "possible=yes", "", "x"])
    assert found == {"encrypted": True, "open": False, "saved": False, "possible": True, "keyfiles": 2}


def test_words():
    assert "hours" in words.worth(6) and "six" in words.worth(6) and "days" in words.worth(8) and "four random words" in words.worth(0)
    assert words.looks_whole(KEY) and words.looks_whole(KEY.lower().replace("-", " ")) and not words.looks_whole(KEY[:-1])
    assert words.new_problem("12345") and words.new_problem("abcdefg") and not words.new_problem("204118", "204118")
    assert words.new_problem("204118", "204119") and words.new_problem("x" * 501)
    assert words.spelled("K7QM-2WXR") == "K 7 Q M, 2 W X R"
    for what in client.ANSWERS:
        assert words.answer(what).endswith(".")


def test_a_damaged_key_is_said():
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gtk", "3.0")
        from kitecrypt import page
    except (ImportError, ValueError):
        pytest.skip("no GTK here")
    said = []
    row = types.SimpleNamespace(set_subtitle=said.append)
    state = {"encrypted": True, "open": True, "saved": True, "possible": True, "keyfiles": 0}
    page.set_state(row, state)
    page.set_state(row, dict(state, keyfiles=1))
    page.set_state(row, dict(state, encrypted=False))
    assert "damaged" in said[0] and "recovery key" in said[0] and "damaged" not in said[1] and "damaged" not in said[2]


def test_no_call_screen_without_a_screen(tmp_path):
    """Before the sign-in it ended at once and was started again and again, all night"""
    import re
    import shlex
    import subprocess
    unit = open(os.path.join(HERE, "../../kiteos/src/packages/kite-mobile/usr/lib/systemd/user/kite-call-screen.service"), encoding="utf-8").read()
    line = re.search(r"^ExecCondition=(.*)$", unit, re.M)[1].replace("%t", str(tmp_path)).replace("$$", "$")
    assert subprocess.run(shlex.split(line)).returncode == 1
    (tmp_path / "wayland-1.lock").touch()
    assert subprocess.run(shlex.split(line)).returncode == 1
    with socket.socket(socket.AF_UNIX) as s:
        s.bind(str(tmp_path / "wayland-1"))
        assert subprocess.run(shlex.split(line)).returncode == 0


OWN = {"path": "/dev/mmcblk0", "type": "disk", "rm": False, "hotplug": True, "children": [
    {"path": "/dev/mmcblk0p3", "type": "part", "fstype": "ext4", "label": "KiteOS", "mountpoints": ["/"], "hotplug": True},
    {"path": "/dev/mmcblk0p1", "type": "part", "fstype": "ext4", "label": "EFS", "mountpoints": [None], "hotplug": True}]}
CARD = {"path": "/dev/mmcblk1", "type": "disk", "rm": False, "hotplug": True, "children": [
    {"path": "/dev/mmcblk1p1", "type": "part", "fstype": "exfat", "label": "PHOTOS", "mountpoints": [None], "hotplug": True, "rm": False}]}


def listed(*disks):
    return lambda *_a, **_k: types.SimpleNamespace(stdout=json.dumps({"blockdevices": list(disks)}))


def test_never_the_phones_own_storage():
    assert card.partitions(listed(OWN)) == []           # an eMMC says "hotplug" as well
    assert card.partitions(listed(OWN, CARD)) == [{"device": "/dev/mmcblk1p1", "label": "PHOTOS", "mounted": ""}]
    whole = {"path": "/dev/sda", "type": "disk", "tran": "usb", "fstype": "vfat", "label": None, "mountpoints": ["/media/x"]}
    assert card.partitions(listed(OWN, whole)) == [{"device": "/dev/sda", "label": "Memory card", "mounted": "/media/x"}]
    assert card.partitions(listed(dict(whole, ro=True))) == []


def test_the_file_on_the_card(tmp_path):
    names = [card.write(str(tmp_path), KEY, "Sam's phone") for _ in range(2)]
    assert len(set(names)) == 2
    text = (tmp_path / names[0]).read_text()
    assert KEY in text and "Sam's phone" in text and "Forgot your PIN?" in text
    with pytest.raises(OSError):
        card.write(str(tmp_path / "gone"), KEY, "x")
