"""Settings > Sign-in options, Graphics and Firmware: the tools' words in
data (kitesettings/signin.py, graphics.py, firmware.py). No screen."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite",
                                                "shell")))

from kitesettings import firmware, graphics, signin  # noqa: E402


# ---------------------------------------------------------------- sign-in --
def test_fprintd_list_words():
    none = "found 0 devices\nNo devices available"
    assert signin.reader(none) == (False, "", [])
    empty = "found 1 devices\nDevice at /net/reactivated/Fprint/Device/0\nUsing device /net/...\n" \
            "User kite has no fingers enrolled for Goodix MOC Fingerprint Sensor."
    assert signin.reader(empty) == (True, "Goodix MOC Fingerprint Sensor", [])
    two = "found 1 devices\nDevice at /net/reactivated/Fprint/Device/0\n" \
          "Fingerprints for user kite on Synaptics Sensors (press):\n - #0: right-index-finger\n - #1: left-thumb\n"
    found, name, fingers = signin.reader(two)
    assert found and name == "Synaptics Sensors" and fingers == ["right-index-finger", "left-thumb"]
    assert signin.finger_summary({"reader": True, "fingers": fingers}) == "Added: Right index finger, Left thumb"
    assert signin.step_words("Enroll result: enroll-stage-passed") == signin.STEPS["enroll-stage-passed"]
    assert signin.step_words("Enrolling right-index-finger finger.") is None


def test_places_and_face_words():
    text = "face admin off\nface lock on\nface login off\nfingerprint admin on\nfingerprint lock on\n"
    assert signin.ticked(text, "face") == {"lock"}
    assert signin.ticked(text, "fingerprint") == {"admin", "lock"}
    words = ("Face sign-in: installed (Howdy 3.0.2, KiteOS's own build)\nRecognition models: there\n"
             "Infrared camera: Integrated IR Camera (/dev/video2)\nHowdy uses: /dev/v4l/by-path/x\n"
             "Your face: added\nUsed for: the lock screen\n"
             "Looks for 8 s; skips frames darker than 70 %; strictness 3.5")
    state = signin.face_words(words)
    assert state["installed"] and state["face"] and state["camera"] and state["tuning"] == (8, 70, 3.5)
    assert signin.face_words("Face sign-in: not installed")["installed"] is False
    assert signin.face_summary({"installed": False, "ir": False}) == "Needs an infrared camera"


# --------------------------------------------------------------- graphics --
def pci(tmp_path, devices):
    for addr, (vendor, cls) in devices.items():
        d = tmp_path / "sys" / "bus" / "pci" / "devices" / addr
        d.mkdir(parents=True)
        (d / "vendor").write_text(vendor + "\n")
        (d / "class").write_text(cls + "\n")
    return str(tmp_path / "sys")


def test_graphics_page_only_with_two_chips_or_nvidia(tmp_path):
    one = pci(tmp_path / "a", {"0000:00:02.0": ("0x8086", "0x030000"), "0000:00:1f.3": ("0x8086", "0x040300")})
    assert not graphics.worth_showing(one)
    two = pci(tmp_path / "b", {"0000:00:02.0": ("0x8086", "0x030000"), "0000:01:00.0": ("0x1002", "0x038000")})
    assert graphics.worth_showing(two)
    nvidia = pci(tmp_path / "c", {"0000:01:00.0": ("0x10de", "0x030000")})
    assert graphics.worth_showing(nvidia)


def test_kite_gpu_words():
    text = ("Chip: Intel UHD Graphics | integrated | i915 | awake | the desktop\n"
            "Chip: NVIDIA GeForce RTX 3050 | dedicated | nouveau | asleep | other\n"
            "Dedicated chip: NVIDIA GeForce RTX 3050, asleep\n"
            "Power mode: Balanced: listed apps use the dedicated chip\n"
            "App: steam.desktop | Steam | ok\n")
    state = graphics.gpu_state(text)
    assert state["choice"] and state["asleep"] and not state["saving"]
    assert state["apps"] == [("steam.desktop", "Steam", "ok")]
    assert graphics.summary(state) == "Two graphics chips: the dedicated one is asleep"
    assert graphics.about(state) == graphics.TWO
    assert graphics.chip_line(state["chips"][1]) == "dedicated, driver nouveau, asleep"
    nv = graphics.nvidia_state("NVIDIA chip: GeForce RTX 3050 (10de:25a2)\nNVIDIA's own driver: not installed\n"
                               "Driver in use: nouveau\nSecure Boot: on\nSigning key: none\nLive session: no\n")
    assert nv["chip"] and nv["open"] and graphics.needs_password(nv)
    assert graphics.driver_words(nv).startswith("KiteOS drives this chip with the open driver")


# --------------------------------------------------------------- firmware --
def test_fwupd_json():
    devices = {"Devices": [
        {"Name": "System Firmware", "Vendor": "LENOVO", "Version": "0.1.23", "Flags": ["internal", "updatable"]},
        {"Name": "Samsung SSD", "Vendor": "Samsung", "Version": "4B2QJXD7", "Flags": ["internal"]},
        {"Name": "Thunderbolt Dock", "Vendor": "Lenovo", "Version": "1.0", "Flags": ["updatable"]}]}
    found = firmware.devices("WARNING: something\n" + json.dumps(devices))
    assert [d["name"] for d in found] == ["System Firmware", "Thunderbolt Dock", "Samsung SSD"]
    assert firmware.device_line(found[0]) == "LENOVO · version 0.1.23"
    assert firmware.devices("not json") is None
    ups = firmware.updates(json.dumps({"Devices": [{"Name": "System Firmware", "Version": "0.1.23",
                                                    "Releases": [{"Version": "0.1.25", "Summary": "BIOS"}]}]}))
    assert ups == [{"name": "System Firmware", "current": "0.1.23", "new": "0.1.25", "summary": "BIOS"}]
    assert firmware.verdict(0, "x", ups) == "Updates are available"
    assert firmware.verdict(2, "No updatable devices", []) == "Everything is up to date"
    assert firmware.verdict(127, "", None) == "Not available"
    assert firmware.verdict(1, "error", None) == "Could not check"


def test_virtual_chips_are_no_choice(tmp_path):
    wsl = pci(tmp_path, {"63a2:00:00.0": ("0x1414", "0x030200"), "f153:00:00.0": ("0x1414", "0x030200")})
    assert not graphics.worth_showing(wsl)
