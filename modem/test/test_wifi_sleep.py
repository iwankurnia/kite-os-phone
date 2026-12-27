"""Wi-Fi is let go before a sleep and taken up again after it (files/kite-wifi-sleep), also when a sleep is broken off, and
what its owner has switched off or left stays so. NetworkManager is a made-up one: inside.sh has the real one."""
import json
import os
import subprocess

import pytest

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "files", "kite-wifi-sleep")
BUSCTL = """#!/usr/bin/python3
import json, sys
nm = json.load(open("%s"))
what, args = sys.argv[1], sys.argv[2:]
if nm["dead"]:
    sys.exit(1)
if what == "call":
    print('o "/dev/%%s"' %% args[-1] if args[-1] in nm["devices"] else sys.exit(1))
elif args[1].startswith("/org"):
    print("u 70")
else:
    device = nm["devices"].get(args[1][5:]) or sys.exit(1)
    if what == "get-property":
        print("u %%d" %% (device["state"] if device["managed"] else 10) if args[3] == "State" else "b %%s" %% str(device["auto"]).lower())
    else:
        device["managed"] = args[-1] == "true"
        with open("%s", "w") as f:
            json.dump(nm, f)
        if nm.get("cut"):
            import os
            os.kill(os.getppid(), 9)
"""


class Phone:
    def __init__(self, folder):
        self.file, self.kept = str(folder / "nm.json"), str(folder / "kept")
        (folder / "bin").mkdir()
        (folder / "bin" / "busctl").write_text(BUSCTL % (self.file, self.file))
        os.chmod(folder / "bin" / "busctl", 0o755)
        (folder / "sys" / "class" / "net" / "wlan0" / "phy80211").mkdir(parents=True)
        self.env = dict(os.environ, PATH="%s:%s" % (folder / "bin", os.environ["PATH"]), KITE_WIFI_KEPT=self.kept, KITE_SYS=str(folder / "sys"))
        self.put(100)

    def put(self, state, auto=True, managed=True, dead=False):
        with open(self.file, "w") as f:
            json.dump({"dead": dead, "devices": {"wlan0": {"state": state, "auto": auto, "managed": managed}}}, f)

    def hook(self, when):
        subprocess.run(["sh", HOOK, when, "suspend"], env=self.env, check=True)
        with open(self.file) as f:
            return json.load(f)["devices"].get("wlan0", {}).get("managed")


@pytest.fixture
def phone(tmp_path):
    return Phone(tmp_path)


def test_let_go_and_taken_up_again(phone):
    assert phone.hook("pre") is False and phone.hook("post") is True and not os.path.exists(phone.kept)


@pytest.mark.parametrize("state, auto", [(20, True), (30, False)])
def test_what_is_off_or_was_left_is_not_touched(phone, state, auto):
    phone.put(state, auto)
    assert phone.hook("pre") is True and phone.hook("post") is True


def test_a_sleep_that_was_broken_off(phone):
    """systemd-sleep was killed between the two halves: Wi-Fi was let go for ever, as the next sleep did not know of it."""
    assert phone.hook("pre") is False
    assert phone.hook("pre") is False and phone.hook("post") is True


@pytest.mark.parametrize("half", ["pre", "post"])
def test_it_is_killed_the_moment_it_has_said_so(phone, half):
    if half == "post":
        phone.hook("pre")
    with open(phone.file) as f:
        nm = json.load(f)
    with open(phone.file, "w") as f:
        json.dump(dict(nm, cut=True), f)
    assert subprocess.run(["sh", HOOK, half, "suspend"], env=phone.env).returncode == -9
    with open(phone.file) as f:
        nm = json.load(f)
    with open(phone.file, "w") as f:
        json.dump(dict(nm, cut=False), f)
    phone.hook("pre")
    assert phone.hook("post") is True and not os.path.exists(phone.kept)


def test_nobody_answers_after_the_sleep(phone):
    phone.hook("pre")
    phone.put(100, managed=False, dead=True)
    phone.hook("post")
    phone.put(100, managed=False)
    assert phone.hook("pre") is False and phone.hook("post") is True and not os.path.exists(phone.kept)


def test_a_device_that_has_gone_is_forgotten(phone):
    phone.hook("pre")
    with open(phone.file, "w") as f:
        json.dump({"dead": False, "devices": {}}, f)
    phone.hook("post")
    assert not os.path.exists(phone.kept)
