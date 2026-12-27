"""The system's apps on a phone, as far as they need no screen: what the modem says in words,
whether an app fits, a laptop's words on a phone, who may use mobile data, the parts of a phone."""
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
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
    assert modem.state(ready, home, flight=True)[0] == "Aeroplane mode"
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


def test_mobile_data_that_does_not_start_is_said():
    from phonesettings import celldata
    assert celldata.words(True, True, False, True, False) == "In use now"
    assert celldata.words(True, False, True, True, False) == "Connecting…"
    assert "access point" in celldata.words(True, False, False, True, False)
    assert celldata.words(True, False, False, True, True) == "Off while roaming"
    assert celldata.words(False, False, False, True, False) == celldata.words(True, False, False, False, False) == celldata.OUTSIDE


def test_app_centre_offers_what_can_move():
    """It offered XTerm, and said "is on the card" when nothing had moved."""
    import phonestore
    assert phonestore.can_move("xterm:\ntides:\n       6 MiB  /opt/tides\nchess:\n") == {"tides"}


def test_a_vpn_is_removed_by_the_client_of_now(monkeypatch):
    """The page had rested while its row stayed: "could not be removed: Object is no longer in the client cache"."""
    import types
    pytest.importorskip("gi")
    monkeypatch.syspath_prepend(os.path.join(SRC, "kite-shell/usr/lib/kite/shell"))
    vpn = importlib.import_module("kitesettings.pages.vpn")
    gone, now = types.SimpleNamespace(get_uuid=lambda: "7"), object()
    page = types.SimpleNamespace(client=types.SimpleNamespace(get_connection_by_uuid={"7": now}.get))
    assert vpn.Page.known(page, gone) is now
    page.client = None
    assert vpn.Page.known(page, gone) is gone
    later = []                                  # the page woke this moment: no client yet, so a little later
    monkeypatch.setattr(vpn.GLib, "timeout_add", lambda _ms, call, conn: later.append(conn))
    page.on_screen, page.remove = True, None
    assert vpn.Page.remove(page, gone) is False and later == [gone]


def test_a_page_that_was_left_rests_before_settings_is_paused(monkeypatch):
    """Paused ten seconds after it left the screen, Settings never came to take "others can find this phone" back."""
    monkeypatch.syspath_prepend(os.path.join(SRC, "kite-shell/usr/lib/kite/shell"))
    from kitelife import policy
    assert importlib.import_module("phonesettings.app").REST_AFTER <= policy.LEAVE / 2


def test_a_page_that_waits_for_a_network_does_not_rest(monkeypatch):
    """The shell's card asks for another password, in a window of its own: the page behind it forgot what it had begun, and a network
    that never worked was kept without a word."""
    import types
    monkeypatch.syspath_prepend(os.path.join(SRC, "kite-shell/usr/lib/kite/shell"))
    app = importlib.import_module("phonesettings.app")
    later, rested = [], []
    monkeypatch.setattr(app.GLib, "timeout_add_seconds", lambda after, _what: later.append(after) or 7)
    monkeypatch.setattr(app.Gtk.Window, "list_toplevels", lambda: [])

    class Host:
        def __init__(self, pending):
            self.page = types.SimpleNamespace(pending=pending)

        def rest(self):
            rested.append(self.page.pending)
    monkeypatch.setattr(app.host, "Host", Host)
    for pending in (("Harbour", None, True), None):
        app.SettingsWindow.rest(types.SimpleNamespace(running=Host(pending), rest=None, rest_timer=1))
    assert rested == [None] and len(later) == 1


def test_digits_that_are_none_to_a_sim_card():
    """Each wrong PIN costs one of three tries: what cannot be one is not sent."""
    assert modem.check_pin("12\u00b34") and modem.check_pin("\u0661\u0662\u0663\u0664")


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


def test_a_network_that_is_only_a_number_gets_its_name(tmp_path):
    path = tmp_path / "providers.xml"
    path.write_text("""<serviceproviders><country code="xx">
      <provider><name>Lantern Telecom</name><gsm><network-id mcc="001" mnc="02"/><network-id mcc="001" mnc="03"/></gsm></provider>
      <provider><name>Lantern by another name</name><gsm><network-id mcc="001" mnc="02"/></gsm></provider></country></serviceproviders>""")
    assert modem.network_names(["00102", "00103", "00109", ""], str(path)) == {"00102": "Lantern Telecom", "00103": "Lantern Telecom"}
    assert modem.network_names([], str(path)) == {} == modem.network_names(["00102"], str(tmp_path / "none"))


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
    # a part whose silence the device package explains is no fault that a restart would mend
    conf.write_text('card = "In the tray"\n[[part]]\nname = "Cameras"\nworks = ["/sys/none*"]\nsilent = "Not finished"\n')
    assert [(p["state"], p["words"]) for p in parts.read(str(conf))] == [("none", "Not finished")]
    monkeypatch.setattr(parts, "CONF", str(conf))
    assert parts.about("card", "x") == "In the tray" and parts.about("force", "x") == "x"


# ----------------------------------------------------- mobile data, by app --
def test_scopes_and_the_rule(tmp_path, monkeypatch):
    from kitefirewall import config, metered, rules
    assert metered.app_of(r"app-kite-brave\x2dbrowser-812.scope") == "brave-browser"
    assert metered.app_of("app-flatpak-org.example.Drive-4711.scope") == "org.example.Drive"
    assert metered.app_of("app-org.example.Drive-4711.scope") == "org.example.Drive"
    assert metered.app_of("session.slice") is None
    slice_ = tmp_path / "user.slice/user-1000.slice/user@1000.service/app.slice"
    for name in ("app-flatpak-org.example.Drive-1.scope", "app-kite-other-2.scope"):
        (slice_ / name).mkdir(parents=True)
    assert metered.scopes(["org.example.Drive"], str(tmp_path)) == [
        "user.slice/user-1000.slice/user@1000.service/app.slice/app-flatpak-org.example.Drive-1.scope"]
    conf = config.clean({"wifi_only": ["org.example.Drive", 'bad" name', 7, "../x"]})
    assert conf["wifi_only"] == ["org.example.Drive"]
    monkeypatch.setattr(config, "_MOBILE", str(tmp_path / "none"))
    assert "rmnet" not in rules.build(conf, [], ["wlan0"])           # a laptop: NetworkManager's word alone
    monkeypatch.setattr(config, "_MOBILE", str(tmp_path))
    script = rules.build(conf, [])
    assert 'oifname "rmnet*" socket cgroupv2 level 5 @wifi_only reject' in script and "chain input" in script
    off = rules.build(dict(conf, enabled=False), [])
    assert "@wifi_only" in off and "chain input" not in off
    none = config.clean({})
    assert "wifi_only" not in rules.build(none, []) and rules.build(dict(none, enabled=False), []) == rules.disable_script()


def test_a_new_scope_is_heard(tmp_path):
    from kitefirewall import metered
    (tmp_path / "user.slice").mkdir()
    ear = metered.Scopes(str(tmp_path))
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


def test_a_name_with_a_line_end_is_none():
    """In Python "$" also matches before a last line end: such a name would go into the rules."""
    from kitefirewall import config, metered, rules
    assert config.valid_app("org.example.Drive") and not config.valid_app("org.example.Drive\n")
    assert config.valid_uuid("1" * 8) and not config.valid_uuid("1" * 8 + "\n")
    assert rules.valid_ifname("wlan0") and not rules.valid_ifname("wlan0\n")
    assert metered.app_of("app-kite-x-1.scope\n") is None


def test_two_changes_at_once_both_count():
    from kitefirewall import config
    folder = tempfile.mkdtemp()                 # not pytest's: it lets nobody but root in
    env = dict(os.environ, KITE_FIREWALL_TEST="1", KITE_FIREWALL_CONF=folder + "/firewall.json",
               KITE_FIREWALL_RUN=folder + "/run", KITE_NFT="/bin/true", KITE_NMCLI="/bin/false")
    os.chmod(folder, 0o777)
    root = {"user": 65534} if os.geteuid() == 0 else {}         # root's helper takes no other folder

    def helper(*words):
        return subprocess.Popen([sys.executable, os.path.join(FIREWALL, "kite-firewall-helper"), *words], env=env, **root)
    running = [helper("metered", "org.example.App%d" % i, "off") for i in range(12)] + [helper("apply") for _ in range(4)]
    assert [p.wait() for p in running] == [0] * 16
    assert len(config.load(folder + "/firewall.json")["wifi_only"]) == 12
    shutil.rmtree(folder, ignore_errors=True)


def test_a_vpn_over_the_modem_is_mobile_data_too(tmp_path, monkeypatch):
    """Also with an unlimited plan, when "Save mobile data" is off (METERED: no)."""
    from kitefirewall import config, network
    monkeypatch.setattr(config, "_MOBILE", str(tmp_path))
    monkeypatch.setattr(network, "NM_RUN", str(tmp_path))
    fake = tmp_path / "nmcli"
    monkeypatch.setattr(network, "NMCLI", str(fake))
    monkeypatch.setattr(network, "ROUTES", str(tmp_path / "route"))

    def device(name, kind, metered="no", state="100 (connected)"):
        return "GENERAL.DEVICE:%s\nGENERAL.TYPE:%s\nGENERAL.IP-IFACE:%s\nGENERAL.METERED:%s\nGENERAL.STATE:%s\n" % (
            name, kind, name, metered, state)

    def paid(*devices, shared=()):
        (tmp_path / "devices").write_text("\n".join(devices))
        fake.write_text("#!/bin/sh\ncat %s/devices\n" % tmp_path)
        fake.chmod(0o755)
        return network.metered(shared)
    modem_, vpn, wifi = device("rmnet0", "gsm"), device("wg0", "wireguard"), device("wlan0", "wifi")
    assert paid(modem_, vpn) == ["rmnet0", "wg0"]
    assert paid(modem_, vpn, wifi, shared=["wlan0"]) == ["rmnet0", "wg0"]       # the hotspot is no way out
    assert paid(modem_, vpn, wifi) == ["rmnet0"] and paid(vpn) == []
    assert paid(device("wlan0", "wifi", "yes"), vpn) == ["wg0", "wlan0"]        # "Save data here" on a Wi-Fi
    # beside a Wi-Fi that leads nowhere the internet comes by the modem: so does the VPN's
    head = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
    (tmp_path / "route").write_text(head + "wlan0 00000000 0101A8C0 0003 0 0 20600 00000000 0 0 0\nrmnet0 00000000 0 0001 0 0 700 00000000 0 0 0\n"
                                           "wg0 00000000 0 0001 0 0 50 00000000 0 0 0\n")
    assert paid(modem_, vpn, wifi) == ["rmnet0", "wg0"]
    (tmp_path / "route").write_text(head + "wlan0 00000000 0101A8C0 0003 0 0 600 00000000 0 0 0\nrmnet0 00000000 0 0001 0 0 700 00000000 0 0 0\n")
    assert paid(modem_, vpn, wifi) == ["rmnet0"]
    monkeypatch.setattr(config, "_MOBILE", str(tmp_path / "none"))
    assert paid(modem_, vpn) == []                                              # a laptop goes by the settings


def test_the_way_out(tmp_path):
    from kitefirewall import network
    routes = tmp_path / "route"
    head = "Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
    row = "%s\t%s\t0101A8C0\t0003\t0\t0\t%d\t%s\t0\t0\t0\n"
    routes.write_text(head + row % ("wlan0", "00000000", 20600, "00000000") + row % ("rmnet0", "00000000", 700, "00000000") +
                      row % ("tun0", "00000000", 50, "00000000") + row % ("wlan0", "0001A8C0", 600, "00FFFFFF"))
    assert network.way_out({"tun0"}, str(routes)) == "rmnet0"
    routes.write_text(head)
    assert network.way_out((), str(routes)) is None and network.way_out((), str(tmp_path / "none")) is None


def test_the_name_of_a_network_is_not_read_as_a_connection(tmp_path, monkeypatch):
    """An access point may be called "x", line end, and what nmcli would print for your trusted network."""
    from kitefirewall import network
    trusted = "11111111-1111-4111-8111-111111111111"
    here = "22222222-2222-4222-8222-222222222222"
    fake = tmp_path / "nmcli"
    fake.write_text("#!/bin/sh\ncase \"$*\" in\n*TYPE*NAME*) printf '%%s:802-11-wireless:wlan0:x\\n%%s:802-11-wireless:wlan0:Home\\n' %s %s ;;\n"
                    "*NAME*) printf '%%s:x\\n%%s:802-11-wireless:wlan0:Home\\n' %s %s ;;\n"
                    "*--active*) echo %s:802-11-wireless:wlan0 ;;\nesac\n" % (here, trusted, here, trusted, here))
    fake.chmod(0o755)
    monkeypatch.setattr(network, "NMCLI", str(fake))
    monkeypatch.setattr(network, "NM_RUN", str(tmp_path))
    assert network.active() == [{"uuid": here, "name": "x", "kind": "wifi", "device": "wlan0"}]
    used = network.with_profiles({"networks": {trusted: "private"}}, network.active())
    assert [c["profile"] for c in used] == ["public"]


def test_what_was_cleared_before_a_restart_says_nothing_after_it(tmp_path, monkeypatch):
    from kitefirewall import config
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(config, "BOOT_ID", str(tmp_path / "boot"))
    (tmp_path / "boot").write_text("one\n")
    config.save_prefs({"quiet": ["tcp/1/x"], "cleared": 40})
    assert config.load_prefs() == {"quiet": ["tcp/1/x"], "cleared": 40}
    (tmp_path / "boot").write_text("two\n")
    assert config.load_prefs() == {"quiet": ["tcp/1/x"], "cleared": 0}


def test_scopes_are_heard_when_nobody_is_signed_in_yet(tmp_path):
    """kite-firewall-watch starts with the phone: user.slice may come after it."""
    from kitefirewall import metered
    ear = metered.Scopes(str(tmp_path))
    (tmp_path / "system.slice").mkdir()
    scope = tmp_path / "user.slice/user-1000.slice/user@1000.service/app.slice/app-kite-first-1.scope"
    scope.mkdir(parents=True)
    assert [os.path.basename(s) for s in ear.new()] == ["app-kite-first-1.scope"]
    (scope.parent / "app-kite-second-2.scope").mkdir()
    assert [os.path.basename(s) for s in ear.new()] == ["app-kite-second-2.scope"]
    # and when the kernel had to drop events, everything there is counts as new
    import struct
    os.close(ear.fd)
    ear.fd, end = os.pipe()
    os.write(end, struct.pack("iIII", -1, metered.IN_Q_OVERFLOW, 0, 0))
    follow, ear._follow = ear._follow, lambda folder: None
    assert len(ear.new()) == 2
    os.close(ear.fd)
    os.close(end)


def test_only_an_app_of_its_own_can_be_kept_off_mobile_data(monkeypatch):
    appinfo = pytest.importorskip("phonesettings.appinfo")

    class Firewall:
        modem = staticmethod(lambda: True)
        allowed = staticmethod(lambda app: True)
    monkeypatch.setattr(appinfo, "_firewall", lambda: Firewall)
    assert appinfo.mobile_data("org.example.Drive") is True and appinfo.mobile_data("kite-browser") is True
    assert appinfo.mobile_data("kite-clock") is None
    assert appinfo.mobile_data("brave-abcdefghijklmnopabcdefghijklmnop-Default") is None


def test_what_the_box_of_a_flatpak_is_worth():
    appinfo = pytest.importorskip("phonesettings.appinfo")
    read = appinfo.parse_permissions
    assert not appinfo.leaky(read("[Context]\nsockets=wayland;pulseaudio;\nfilesystems=xdg-music;home:ro;\n"))
    assert appinfo.leaky(read("[Context]\nshared=network;\n\n[Session Bus Policy]\norg.freedesktop.Flatpak=talk\n"))
    assert not appinfo.leaky(read("[Session Bus Policy]\norg.freedesktop.Flatpak=none\norg.freedesktop.Notifications=talk\n"))
    assert appinfo.leaky(read("[Context]\nfilesystems=home;\n")) and appinfo.leaky(read("[Context]\nsockets=session-bus;\n"))
    own = read("[Context]\nsockets=pulseaudio;\nfilesystems=xdg-music:ro;xdg-download/x;/run/media;xdg-config/a;\n")
    assert [r[0] for r in appinfo.rights(own, {})] == ["sound"]                 # the microphone is not asked for each time
    assert appinfo.folders(own, {}) == " It may use without asking: Downloads, Music, memory cards."
    assert appinfo.folders(own, read("[Context]\nfilesystems=!xdg-music;\n")) == " It may use without asking: Downloads, memory cards."
    for ref in ("org.example.App", "com.a-b.C_d"):
        assert appinfo.REF.fullmatch(ref)
    for ref in ("../../x", "--user", "app", "org.example.App\n", "a/b.c"):
        assert not appinfo.REF.fullmatch(ref)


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
    ("Show this screen on a TV (Super+K)", "Show this screen on a TV"), ("", ""), (None, None),
    # names are left alone: devices, networks, songs, folders, drives
    *((name, name) for name in ("Alex's laptop", "Laptop", "My computer", "Computer Love", "Laptop backup", "Click", "Taskbar",
                                "Mobile Broadband Forum")),
    ("Connected to Computer Club", "Connected to Computer Club"),
    ("English (computer default)", "English (phone default)"), ("Whole computer", "Whole phone"),
    ("This Wi-Fi card cannot share the Wi-Fi network it is connected to. Connect a cable, or a phone by USB, to share that "
     "instead.", "The phone cannot share the Wi-Fi network it is on. Turn mobile data on, and it shares that instead."),
    ("Sharing mobile broadband.", "Sharing mobile data."),
    # one's own password is the PIN here; a network's or a site's is not
    ("Asks for your password and uses the internet.", "Asks for your PIN or password and uses the internet."),
    ("This takes a few minutes; your password is asked for first.", "This takes a few minutes; your PIN or password is asked for first."),
    ("Your password is asked for.", "Your PIN or password is asked for."),
    ("The system's messages need your password.", "The system's messages need your PIN or password."),
    ("it asks for your password once more.", "it asks for your PIN or password once more."),
    ("and could give your password away", "and could give your password away"),
    ("The desktop was started again.", "Home and the shades were started again."),
    ("The desktop could not be restarted", "Home could not be restarted"),
    ("Starting the desktop again…", "Starting Home again…"), ("Used when you sign in", "Used first"),
    ("Apps and the desktop use it where they are translated", "Apps and KiteOS use it where they are translated"),
    ("The desktop session, the start before", "The session, the start before")])
def test_a_laptops_words_on_a_phone(laptop, phone):
    assert importlib.import_module("phonesettings.words").phone_words(laptop) == phone


# ----------------------------------------------- what the screen, the slot and the printers say --
def test_night_light_only_with_a_gamma_table():
    """The kernel's answers, made up: a display with one output, the table's size told the old way, the new way, or none."""
    import ctypes
    import struct
    gamma = importlib.import_module("phonesettings.gamma")

    def kernel(old=0, new=None):
        names = {7: b"ACTIVE", 9: b"GAMMA_LUT_SIZE"} if new is not None else {7: b"ACTIVE"}

        def ioctl(_fd, what, said):
            if what == gamma.RESOURCES:
                where = struct.unpack_from("=Q", said, 8)[0]
                if where:
                    ctypes.c_uint32.from_address(where).value = 41
                struct.pack_into("=I", said, 36, 1)
            elif what == gamma.CRTC:
                assert struct.unpack_from("=I", said, 12)[0] == 41
                struct.pack_into("=I", said, 28, old)
            elif what == gamma.PROPERTIES:
                ids, values = struct.unpack_from("=QQ", said, 0)
                assert struct.unpack_from("=I", said, 20)[0] == 41
                for i, number in enumerate(names if ids else ()):
                    ctypes.c_uint32.from_address(ids + 4 * i).value = number
                    ctypes.c_uint64.from_address(values + 8 * i).value = new if number == 9 else 1
                struct.pack_into("=I", said, 16, len(names))
            else:
                name = names[struct.unpack_from("=I", said, 16)[0]]
                said[24:24 + len(name)] = name
        return ioctl
    assert gamma.sizes(3, kernel(old=256)) == [256]
    assert gamma.sizes(3, kernel(new=1024)) == [1024]
    assert gamma.sizes(3, kernel()) == [0]
    assert not gamma.there([os.devnull], lambda _fd: [0])
    assert gamma.there([os.devnull], lambda _fd: [0, 256])
    assert gamma.there(["/nowhere"]) and gamma.there([os.devnull], lambda _fd: [])      # nobody to ask


def test_night_light_says_when(monkeypatch):
    """The tile's words: its name, or the time at which it changes by itself. The sun by day and place, hours over midnight."""
    import datetime
    night = importlib.import_module("phonesettings.night")
    jakarta = (-6.1667, 106.8)
    monkeypatch.setattr(night.kitetime, "_twelve", False)
    monkeypatch.setattr(night.nightlight, "sun_times", lambda lat, lon, day=None: ("05:37", "18:02") if lat < 60 else None)

    def at(hour, minute=0):
        return datetime.datetime(2026, 12, 27, hour, minute)
    choices = {"ENABLED": "1", "SCHEDULE": "sun", "FROM": "21:00", "TO": "07:00", "WARMTH": "50"}
    assert night.words(dict(choices, ENABLED="0"), jakarta, at(22)) == "Night light"
    assert [night.words(choices, jakarta, at(h)) for h in (3, 12, 22)] == ["Until 05:37", "At 18:02", "Until 05:37"]
    assert night.words(choices, None, at(20)) == "At 21:00"                         # a time zone without a place
    assert night.words(choices, (78, 16), at(22)) == "Until 07:00"                  # a sun that does not come up
    hours = dict(choices, SCHEDULE="hours", FROM="13:00", TO="14:00")
    assert [night.words(hours, jakarta, at(h)) for h in (12, 13, 14)] == ["At 13:00", "Until 14:00", "At 13:00"]
    monkeypatch.setattr(night.kitetime, "_twelve", True)                            # who chose a clock of 12 hours
    assert [night.words(choices, jakarta, at(h)) for h in (12, 22)] == ["At 6:02 pm", "Until 5:37 am"]
    assert night.words(dict(hours, TO="13:00"), jakarta, at(5)) == night.words(dict(choices, SCHEDULE="always"), None, at(5)) == "Night light"


def test_night_lights_switch(monkeypatch, tmp_path):
    night = importlib.import_module("phonesettings.night")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("KITE_NIGHTLIGHT", "/there/kite-nightlight")
    started = []
    night.switch(started.append)
    assert night.nightlight.read()["ENABLED"] == "1" and started == [["/there/kite-nightlight", "--restart"]]
    night.switch(started.append)
    assert night.nightlight.read()["ENABLED"] == "0" and len(started) == 2


def test_the_phones_own_chip_is_no_card(tmp_path):
    own = importlib.import_module("ownstorage")
    blocks = tmp_path / "devices" / "mmc" / "block"
    links = tmp_path / "dev" / "block"
    links.mkdir(parents=True)
    for number, place in (("179:0", "mmcblk0"), ("179:20", "mmcblk0/mmcblk0p20"), ("179:96", "mmcblk1"), ("179:97", "mmcblk1/mmcblk1p1")):
        (blocks / place).mkdir(parents=True)
        if "/" in place:
            (blocks / place / "partition").write_text("1\n")
        (links / number).symlink_to(blocks / place)
    found = {n: own.disk_of(os.makedev(179, n), str(tmp_path)) for n in (0, 20, 96, 97, 5)}
    assert found == {0: "mmcblk0", 20: "mmcblk0", 96: "mmcblk1", 97: "mmcblk1", 5: None}


def test_a_card_opens_by_itself_unless_the_phone_is_locked(monkeypatch):
    pytest.importorskip("gi")
    import types
    slot = importlib.import_module("phoneshell.cardslot")
    opened = []

    class Volume:
        def __init__(self, own):
            self.own = own

        def get_drive(self):
            return types.SimpleNamespace(is_removable=lambda: True, is_media_removable=lambda: True)

        def mount(self, *_how):
            opened.append(self)
        can_eject = should_automount = lambda self: True
        get_mount = lambda self: None
        get_identifier = lambda self, _kind: "/dev/none"
    monkeypatch.setattr(slot.ownstorage, "built_in", lambda volume: volume.own)
    card, chip = Volume(False), Volume(True)
    here = slot.CardSlot.__new__(slot.CardSlot)
    here.app, here.announce = types.SimpleNamespace(locked=True), set()
    here.monitor = types.SimpleNamespace(get_volumes=lambda: [chip, card])
    here.consider(card)
    here.consider(chip)
    assert not opened
    here.app.locked = False
    here.phone_unlocked()
    assert opened == [card]                     # and never the phone's own partitions
    here.consider(chip)
    # GVfs gives up what it could not read within five seconds; here it opens for a minute after its drive came
    slow, now = Volume(False), [100.0]
    drive = type("Drive", (), {"is_removable": lambda _s: True, "is_media_removable": lambda _s: True})()
    slow.should_automount, slow.get_drive = lambda: False, lambda: drive
    monkeypatch.setattr(slot.time, "monotonic", lambda: now[0])
    here.consider(slow)
    here.came = {drive: 20.0}
    here.consider(slow)
    assert opened == [card]
    here.came = {drive: 90.0}
    here.consider(slow)
    assert opened == [card, slow]
    opened.remove(slow)
    here.phone_unlocked()                             # ejected meanwhile, or not: nothing is opened a second time
    assert opened == [card]


def test_a_card_slot_leaves_the_laptops_own_names_alone():
    """KiteOS 2026.12.21 has a method of the same name, called by the bus with three words: an exception at each start of the shell."""
    pytest.importorskip("gi")
    slot = importlib.import_module("phoneshell.cardslot")
    assert {n for n in vars(slot.CardSlot) if n in vars(slot.drives.Drives) and not n.startswith("__")} == {"consider", "just_come"}


def test_printers_that_only_say_that_they_are_there():
    pytest.importorskip("gi")
    try:
        page = importlib.import_module("phonesettings.pages.printers")
    except (ImportError, ValueError):
        pytest.skip("no GTK")
    assert page.parse_around("Hall permanent ipp://localhost/printers/Hall ipps://hall/ipp\nStudy_LaserJet network none ipps://s/ipp\n"
                             "lpstat: something else\n\n") == ["Hall", "Study_LaserJet"]


def test_what_the_compositor_was_told(tmp_path):
    pytest.importorskip("gi")
    looks = importlib.import_module("phoneshell.looks")
    file = tmp_path / "look.ini"
    assert looks.told(str(file)) == 1.0
    file.write_text("[kite-look]\naccent = #2a71ea\nscale = 1.3\n\n[kite-switcher]\nscale = 9\n")
    assert looks.told(str(file)) == 1.3


def test_search_finds_no_page_for_what_is_not_there():
    found = importlib.import_module("phoneshell.words").settings_found
    assert not found("magnifier") and not found("night light")
    assert [row[0] for row in found("contrast")] == ["accessibility"]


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


def test_a_job_that_cannot_begin_ends_and_the_next_one_runs(monkeypatch, tmp_path):
    """A full disk: "Installing" for ever would hold up everything after it."""
    store, data, app, jobs, seen = _jobs(monkeypatch, tmp_path)
    good, jobs.log = jobs.log, str(tmp_path / "missing" / "log")
    one = store.Job("one", "One", "done", "failed", [[data.AS_USER, "true"]], ping=False)
    jobs.add(one)
    assert one.state == "failed" and jobs.now is None and app.held == 0
    jobs.log = good
    two = store.Job("two", "Two", "done", "failed", [[data.AS_USER, "true"]], ping=False)
    jobs.add(two)
    _until(lambda: jobs.now is None)
    assert two.state == "done" and app.held == 0


def test_a_fault_of_the_screen_does_not_stop_a_job(monkeypatch, tmp_path):
    store, data, app, jobs, seen = _jobs(monkeypatch, tmp_path)

    def broken(job):
        raise RuntimeError("a row that is gone")
    jobs.tell = broken
    one = store.Job("one", "One", "done", "failed", [[data.AS_USER, "sh", "-c", "echo 10%"]], ping=False)
    jobs.add(one)
    _until(lambda: jobs.now is None)
    assert one.state == "done" and app.held == 0


def test_an_answer_that_comes_too_late_does_not_keep_the_phone_awake(monkeypatch, tmp_path):
    store, data, app, jobs, seen = _jobs(monkeypatch, tmp_path)
    calls = []

    class Bus:
        def call(self, _name, _path, _interface, method, args, *_rest):
            calls.append((method, args.unpack(), _rest[-1]))

        def call_finish(self, _result):
            return type("Answer", (), {"unpack": staticmethod(lambda: (7,))})
    bus = Bus()
    app.get_dbus_connection = lambda: bus
    jobs._hold(True)
    jobs._hold(False)                           # over before kite-powerd has answered
    calls[0][2](bus, None)
    assert [c[:2] for c in calls] == [("StayAwake", ("kite-apps", "Installing apps")), ("Release", (7,))]
    assert not jobs.cookie and app.held == 0
    jobs._hold(True)
    calls[-1][2](bus, None)
    assert jobs.cookie == 7
    jobs._hold(False)
    assert calls[-1][:2] == ("Release", (7,)) and app.held == 0


def test_why_an_installation_failed(monkeypatch, tmp_path):
    store, *_rest = _jobs(monkeypatch, tmp_path)
    assert "full" in store.reason("E: You don't have enough free space in /var/cache/apt/archives/.")
    assert "full" in store.reason("dpkg: error: failed to write: No space left on device")
    assert "something else" in store.reason("E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 1")
    assert "Repair" in store.reason("E: dpkg was interrupted, you must manually run 'dpkg --configure -a'")


def test_the_size_of_a_card_as_printed_on_it(monkeypatch, tmp_path):
    store, *_rest = _jobs(monkeypatch, tmp_path)
    assert [store.card_size(s) for s in ("59.5G", "119,1G", "29.8G", "?", "")] == ["64 GB", "128 GB", "32 GB", "?", ""]


def _png(width, height):
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = zlib.compress(b"\0" * ((width // 8 + 1) * min(height, 1000)))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)) + \
        chunk(b"IDAT", rows) + chunk(b"IEND", b"")


def test_a_picture_from_the_internet_never_fills_the_memory(monkeypatch, tmp_path):
    store, *_rest = _jobs(monkeypatch, tmp_path)
    fine = store.read_shot(_png(1600, 900), 300)
    assert fine.get_height() == 300 and fine.get_width() == 533
    assert store.read_shot(_png(30000, 30000), 300) is None
    assert store.read_shot(b"no picture", 300) is None and store.read_shot(OSError("offline"), 300) is None


def test_ending_a_task_never_ends_another_program(monkeypatch):
    """The sheet stays open while the process ends and its number goes to somebody else."""
    monkeypatch.setenv("KITE_MOBILE", "1")
    phonetasks = pytest.importorskip("phonetasks")
    import types
    other = subprocess.Popen(["sleep", "30"])
    said = []
    window = types.SimpleNamespace(life=None, lives={}, snack=said.append, measure=lambda: None, data=types.SimpleNamespace(
        read_proc=lambda pid: types.SimpleNamespace(start=2)))
    group = {"name": "Tides", "unit": "", "pids": [other.pid], "starts": {other.pid: 1}}
    phonetasks.TaskManager.end_task(window, group)
    time.sleep(0.2)
    assert other.poll() is None and said == ["Tides has ended already"]
    group["starts"][other.pid] = 2
    phonetasks.TaskManager.end_task(window, group)
    assert other.wait(5) == -15


def test_only_what_is_protected_is_called_a_part_of_kiteos(monkeypatch):
    monkeypatch.setenv("KITE_MOBILE", "1")
    phonetasks = pytest.importorskip("phonetasks")
    group = {"hung": False, "unit": "", "restart": None, "icon": None, "kind": "background", "endable": True}
    assert phonetasks.words_for(group, {}) == "In the background"               # anybody's program
    assert phonetasks.words_for(dict(group, endable=False), {}) == "Part of KiteOS"


STORAGE = os.path.join(SRC, "kite-storage", "usr", "sbin", "kite-storage")


def _bash(tmp_path, script):
    return subprocess.run(["bash", "-c", 'source "$1"; set +e; ' + script, "_", STORAGE], capture_output=True, text=True,
                          env=dict(os.environ, KITE_SYS_BLOCK=str(tmp_path), KITE_STORAGE_CONF="/nonexistent"))


def test_the_built_in_storage_is_never_taken_for_a_card(tmp_path):
    for disk, kind in (("mmcblk0", "MMC"), ("mmcblk1", "SD"), ("mmcblk0boot0", "SD")):
        (tmp_path / disk / "device").mkdir(parents=True)
        (tmp_path / disk / "device/type").write_text(kind + "\n")
    said = _bash(tmp_path, "for d in mmcblk0 mmcblk1 mmcblk0boot0 mmcblk0rpmb mmcblk7; do disk_is_external $d && echo $d; done")
    assert said.stdout.split() == ["mmcblk1"], said.stderr


@pytest.mark.skipif(os.geteuid() != 0, reason="installing is root's")
def test_a_package_that_changed_after_the_question_is_not_installed(tmp_path):
    folder = tmp_path / "p/DEBIAN"
    folder.mkdir(parents=True)
    (folder / "control").write_text("Package: kite-test-nothing\nVersion: 1\nArchitecture: all\nMaintainer: x <x@example.org>\n"
                                    "Description: nothing\n")
    file = tmp_path / "a.deb"
    subprocess.run(["dpkg-deb", "-b", str(tmp_path / "p"), str(file)], check=True, stdout=subprocess.DEVNULL)
    for expected in ("0" * 64,):
        done = subprocess.run(["bash", STORAGE, "install", "--expect-sha256", expected, "--user", "root", str(file)],
                              capture_output=True, text=True, env=dict(os.environ, KITE_STORAGE_CONF="/nonexistent"))
        assert done.returncode and "has changed since you were asked" in done.stderr, done.stderr
    # a name that is a path would be written there as root
    (folder / "control").write_text((folder / "control").read_text().replace("kite-test-nothing", "../../tmp/kite-evil"))
    subprocess.run(["dpkg-deb", "--nocheck", "-b", str(tmp_path / "p"), str(file)], check=True, stdout=subprocess.DEVNULL)
    done = subprocess.run(["bash", STORAGE, "install", "--user", "root", str(file)], capture_output=True, text=True,
                          env=dict(os.environ, KITE_STORAGE_CONF="/nonexistent"))
    assert done.returncode and "not a package file" in done.stderr and not os.path.exists("/tmp/kite-evil.deb"), done.stderr


def test_a_battery_history_of_a_clock_that_was_set_back():
    source = open(os.path.join(MOBILE, "phonesettings", "pages", "battery.py"), encoding="utf-8").read()
    space = {}
    exec(source[source.index("def in_order("):source.index("class Chart(")], space)
    assert space["in_order"]([(100, 90), (9000, 80), (200, 70)]) == [(100, 90), (200, 70)]
