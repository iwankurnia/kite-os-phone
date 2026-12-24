"""The system's apps on a phone, as far as they need no screen: what the modem says in words,
whether an app fits, a laptop's words on a phone, who may use mobile data, the parts of a phone."""
import importlib
import os
import subprocess
import sys
import time

import pytest

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "kiteos", "src", "packages")
MOBILE = os.path.join(SRC, "kite-mobile", "usr", "lib", "kite", "mobile")
FIREWALL = os.path.join(SRC, "kite-firewall", "usr", "lib", "kite", "firewall")
for folder in (FIREWALL, MOBILE):
    if folder not in sys.path:
        sys.path.insert(0, folder)

modem = importlib.import_module("phonesettings.modem")
index = importlib.import_module("phonesettings.index")
parts = importlib.import_module("phonesettings.parts")
phonefit = importlib.import_module("phonefit")


# ----------------------------------------------------------------- modem --
def test_the_state_of_the_sim_card_in_words():
    ready = {"State": 8, "UnlockRequired": 1, "AccessTechnologies": 1 << 14, "SignalQuality": (68, True)}
    home = {"RegistrationState": 1, "OperatorName": "Example Mobile"}
    assert modem.state(ready, home) == ("Example Mobile", "4G, good signal")
    assert modem.state(ready, dict(home, RegistrationState=5))[1] == "4G, good signal, roaming"
    assert modem.state(ready, home, flight=True)[0] == "Flight mode"
    assert modem.state({}, {})[0] == "No modem"
    assert modem.state({"State": -1, "StateFailedReason": 2}, {})[0] == "No SIM card"
    assert modem.state({"State": 2, "UnlockRequired": 2}, {})[0] == "SIM card locked"
    assert modem.state({"State": 2, "UnlockRequired": 4}, {})[0] == "SIM card blocked"
    assert modem.state(ready, {"RegistrationState": 8})[0] == "Emergency calls only"
    assert modem.state({"State": 6}, {"RegistrationState": 2})[0] == "Looking for a network"


def test_a_card_that_only_lacks_its_second_pin_is_open():
    """Many cards say "PIN2 required" for ever: that locks nothing here."""
    assert modem.lock_of({"State": 8, "UnlockRequired": 3}) == ""
    assert modem.lock_of({"State": 2, "UnlockRequired": 2}) == "pin"


def test_tries_left():
    locked = {"UnlockRetries": {2: 1, 4: 10}}
    assert modem.tries(locked, "pin") == 1
    assert modem.tries_words(1).startswith("One try left. After that")
    assert modem.tries_words(3).startswith("3 tries left.")
    assert modem.tries_words(None) == ""


def test_network_types_say_when_nobody_can_call():
    choices = modem.mode_choices([(2, 0), (4, 0), (8, 0), (6, 4), (14, 8), (12, 8)])
    words = {c[1]: (c[2] if len(c) > 2 else "") for c in choices}
    assert choices[0][1] == "4G, else 3G, 2G" and words["4G, else 3G, 2G"] == ""
    assert "No calls" in words["4G only"] and "3G" in words["4G, else 3G"] and "3G" in words["3G only"]
    assert words["2G only"] == ""
    assert modem.modes_words(0xFFFFFFFF) == "Automatic"


def test_pins():
    assert modem.check_pin("1234") == "" and modem.check_pin("123") and modem.check_pin("12a4")
    assert modem.check_pin("12345678", "PUK") == "" and modem.check_pin("1234567", "PUK")
    assert modem.check_apn({"apn": "internet.example"}) == "" and modem.check_apn({"apn": "a b"})


def test_access_points_of_an_operator(tmp_path):
    path = tmp_path / "providers.xml"
    path.write_text("""<serviceproviders><country code="xx">
      <provider><name>Example Mobile</name><gsm><network-id mcc="001" mnc="01"/>
        <apn value="internet.example"><usage type="internet"/><name>Internet</name><username>u</username></apn>
        <apn value="mms.example"><usage type="mms"/></apn></gsm></provider>
      <provider><name>Other</name><gsm><network-id mcc="001" mnc="02"/><apn value="other"/></gsm></provider>
      </country></serviceproviders>""")
    assert modem.read_apns("00101", str(path)) == [
        {"name": "Internet", "apn": "internet.example", "user": "u", "password": ""}]
    assert modem.read_apns("00109", str(path)) == [] and modem.read_apns("", str(path)) == []


# ----------------------------------------------------- fits a phone or not --
@pytest.mark.parametrize("relations, custom, answer", [
    ([("requires", "display_length", "ge", 360), ("recommends", "control", "eq", "touch")], (), "fits"),
    ([("requires", "display_length", "ge", 360)], (), "unknown"),               # nobody says that fingers work
    ([("requires", "display_length", "ge", 1024), ("supports", "control", "eq", "touch")], (), "wide"),
    ([("recommends", "display_length", "ge", 640), ("requires", "display_length", "ge", 360),
      ("supports", "control", "eq", "touch")], (), "fits"),
    ([("supports", "control", "eq", "touch")], (), "fits"),
    ([("recommends", "control", "eq", "keyboard")], (), "unknown"),
    ([], (("Purism::form_factor", "workstation, mobile"),), "fits"),
    ([], (), "unknown")])
def test_only_what_the_maker_says_counts(relations, custom, answer):
    assert phonefit.judge(relations, custom) == answer


def test_built_for_this_processor():
    assert phonefit.runs_here({"ref": "app/org.example.A/aarch64/stable"}, "aarch64")
    assert not phonefit.runs_here({"ref": "app/org.example.A/x86_64/stable"}, "aarch64")
    assert phonefit.runs_here({"pkg": "example"}, "aarch64")


# --------------------------------------------------------------- Settings --
def test_addresses():
    assert index.route("battery/sleep") == ("battery", "sleep")
    assert index.route("apps/org.example.Chat") == ("apps", "org.example.Chat")
    assert index.route("signin") == ("security", None) and index.route("users") == ("account", None)
    assert index.route("nonsense") == (None, None) and index.route("") == (None, None)


def test_every_page_of_the_laptop_leads_somewhere():
    sys.path.insert(0, os.path.join(SRC, "kite-shell", "usr", "lib", "kite", "shell"))
    from kitesettings import PAGES
    for page in PAGES:
        assert index.route(page)[0], page


def test_parts_of_a_phone(tmp_path, monkeypatch):
    conf = tmp_path / "parts.conf"
    conf.write_text('folder = "x"\n[[part]]\nname = "Wi-Fi"\nfiles = ["a.bin"]\nworks = ["/sys/net/wlan*"]\n'
                    '[[part]]\nname = "Finger"\nnone = "No driver yet"\n')
    monkeypatch.setattr(parts, "ROOT", str(tmp_path))
    states = lambda: [p["state"] for p in parts.read(str(conf))]          # noqa: E731
    assert states() == ["missing", "none"]
    (tmp_path / "usr/lib/firmware/x").mkdir(parents=True)
    (tmp_path / "usr/lib/firmware/x/a.bin").write_text("")
    assert states() == ["silent", "none"]
    (tmp_path / "sys/net/wlan0").mkdir(parents=True)
    assert states() == ["works", "none"]
    assert parts.read(str(tmp_path / "nothing")) == []


# ----------------------------------------------------- mobile data, by app --
def test_scopes_and_the_rule(tmp_path, monkeypatch):
    from kitefirewall import config, mobile, rules
    assert mobile.app_of(r"app-kite-brave\x2dbrowser-812.scope") == "brave-browser"
    assert mobile.app_of("app-flatpak-org.example.Drive-4711.scope") == "org.example.Drive"
    assert mobile.app_of("app-org.example.Drive-4711.scope") == "org.example.Drive"
    assert mobile.app_of("session.slice") is None
    slice_ = tmp_path / "user.slice/user-1000.slice/user@1000.service/app.slice"
    for name in ("app-flatpak-org.example.Drive-1.scope", "app-kite-other-2.scope"):
        (slice_ / name).mkdir(parents=True)
    assert mobile.scopes(["org.example.Drive"], str(tmp_path)) == [
        "user.slice/user-1000.slice/user@1000.service/app.slice/app-flatpak-org.example.Drive-1.scope"]
    conf = config.clean({"wifi_only": ["org.example.Drive", 'bad" name', 7, "../x"]})
    assert conf["wifi_only"] == ["org.example.Drive"]
    script = rules.build(conf, [])
    assert 'oifname "rmnet*" socket cgroupv2 level 5 @wifi_only reject' in script and "chain input" in script
    off = rules.build(dict(conf, enabled=False), [])
    assert "@wifi_only" in off and "chain input" not in off
    none = config.clean({})
    assert "wifi_only" not in rules.build(none, []) and rules.build(dict(none, enabled=False), []) == rules.disable_script()


def test_a_new_scope_is_heard(tmp_path):
    from kitefirewall import mobile
    (tmp_path / "user.slice").mkdir()
    ear = mobile.Scopes(str(tmp_path))
    assert ear.new() == []
    user = tmp_path / "user.slice/user-1000.slice"
    user.mkdir()
    ear.new()
    service = user / "user@1000.service"
    service.mkdir()
    ear.new()
    (service / "app.slice/app-kite-early-1.scope").mkdir(parents=True)
    first = ear.new()
    assert [os.path.basename(s) for s in first] == ["app-kite-early-1.scope"]
    (service / "app.slice/app-kite-late-2.scope").mkdir()
    assert [os.path.basename(s) for s in ear.new()] == ["app-kite-late-2.scope"]
    os.close(ear.fd)


def test_what_flatpak_lets_an_app_do(tmp_path):
    appinfo = pytest.importorskip("phonesettings.appinfo")
    own = appinfo.parse_permissions("[Context]\nshared=network;ipc;\nfilesystems=home;xdg-music;\ndevices=dri;\n")
    rights = {r[0]: r[4] for r in appinfo.rights(own, {})}
    assert rights == {"network": True, "files": True}
    mine = appinfo.parse_permissions("[Context]\nshared=!network;\n")
    assert {r[0]: r[4] for r in appinfo.rights(own, mine)} == {"network": False, "files": True}
    file = tmp_path / "org.example.A"
    file.write_text("[Context]\nshared=!network;\nfilesystems=!home;xdg-music;\n")
    assert appinfo.give_back(str(file), "filesystems", {"!home", "!host"})
    assert appinfo.parse_permissions(file.read_text()) == {"shared": {"!network"}, "filesystems": {"xdg-music"}}
    assert appinfo.give_back(str(file), "shared", {"!network"})
    assert "shared" not in appinfo.parse_permissions(file.read_text())


# ----------------------------------------------------------------- words --
@pytest.mark.parametrize("laptop, phone", [
    ("This computer has no Bluetooth", "This phone has no Bluetooth"),
    ("To a paired phone, tablet or computer", "To a paired phone, tablet or computer"),
    ("The name phones, headphones and other computers see.", "The name phones, headphones and other computers see."),
    ("the laptop's infrared camera", "the phone's infrared camera"),
    ("Restart the computer if something still looks wrong.", "Restart the phone if something still looks wrong."),
    ("Or click the layout on the taskbar", "Or tap the layout on the status bar"),
    ("Show this screen on a TV (Super+K)", "Show this screen on a TV"), ("", ""), (None, None)])
def test_a_laptops_words_on_a_phone(laptop, phone):
    assert importlib.import_module("phonesettings.words").phone_words(laptop) == phone


# ------------------------------------------------------------ App Centre's jobs --
class _Held:
    """The application, as Jobs sees it."""
    held = 0

    def hold(self):
        self.held += 1

    def release(self):
        self.held -= 1

    def get_dbus_connection(self):
        return None


def _until(done, seconds=10):
    from gi.repository import GLib
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "it did not come to an end"
        context.iteration(False)
        time.sleep(0.01)


def _jobs(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("KITE_MOBILE", "1")
    import runpy
    import types
    data = types.SimpleNamespace(**runpy.run_path(os.path.join(SRC, "kite-storage/usr/bin/kite-app-centre"), run_name="data"))
    import phonestore
    seen, app = [], _Held()
    return phonestore, data, app, phonestore.Jobs(data, app, lambda job: seen.append((job.key, job.state))), seen


def test_jobs_wait_for_each_other_and_a_failed_one_stops(monkeypatch, tmp_path):
    store, data, app, jobs, seen = _jobs(monkeypatch, tmp_path)

    def step(script):
        return [data.AS_USER, "sh", "-c", script]
    one = store.Job("one", "One", "done", "failed", [step("echo first"), step("echo second")], ping=False)
    two = store.Job("two", "Two", "done", "failed", [step("echo no room; exit 3"), step("touch %s/never" % tmp_path)], ping=False)
    jobs.add(one)
    jobs.add(two)
    jobs.add(two)                               # asked for twice: once is enough
    assert app.held == 1 and two.state == "waiting"
    _until(lambda: jobs.now is None)
    assert (one.state, two.state) == ("done", "failed") and app.held == 0
    assert "no room" in jobs.words() and not (tmp_path / "never").exists()
    assert not os.path.exists(jobs.left)


def test_what_a_former_app_centre_left_running_is_found_again(monkeypatch, tmp_path):
    store, data, app, jobs, seen = _jobs(monkeypatch, tmp_path)
    child = subprocess.Popen(["sleep", "0.6"], start_new_session=True)
    store.write_json(jobs.left, {"pid": child.pid, "start": store.began(child.pid), "title": "Installing Tides", "key": "tides",
                                 "done": "Tides is installed"})
    found = jobs.resume()
    assert found.title == "Installing Tides" and jobs.find("tides") is found and app.held == 1
    _until(lambda: jobs.now is None)
    assert found.state == "over" and app.held == 0
    child.wait()
    store.write_json(jobs.left, {"pid": os.getpid(), "start": 1, "title": "x", "key": "x", "done": "x"})
    assert jobs.resume() is None                # that number belongs to another program by now
