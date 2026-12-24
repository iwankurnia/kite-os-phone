"""The system-side gaps of desktop 2 (audit 6): the power button, low-battery
warnings, sleep when idle, the lid with another screen, NetworkManager's
password prompts. Only their logic; no screen, no D-Bus."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

from kiteshell import battery, idlepolicy, lid, power, secrets  # noqa: E402

HELPER_SCRIPT = os.path.join(SHELL, "kite-idle-sleep")       # kept for sessions from before kite-powerd


# ---------------------------------------------------------------- power button
def test_power_choices_follow_logind():
    ids = [c[0] for c in power.choices({"CanSuspend": "yes", "CanHibernate": "yes",
                                        "CanPowerOff": "yes", "CanReboot": "yes"})]
    assert ids == ["sleep", "hibernate", "poweroff", "reboot"]


@pytest.mark.parametrize("answer", ["no", "na", "challenge", None])
def test_hibernate_only_when_really_set_up(answer):
    ids = [c[0] for c in power.choices({"CanSuspend": "yes", "CanHibernate": answer})]
    assert "hibernate" not in ids and "sleep" in ids


def test_shut_down_always_offered_and_no_sleep_when_refused():
    ids = [c[0] for c in power.choices({"CanSuspend": "na", "CanPowerOff": "no", "CanReboot": "no"})]
    assert ids == ["poweroff"]


@pytest.mark.parametrize("locked,open_,want", [(False, False, "menu"), (True, False, "sleep"),
                                               (False, True, "nothing"), (True, True, "nothing")])
def test_press_action(locked, open_, want):
    assert power.press_action(locked, open_) == want


def test_binding_request_and_events():
    req = power.binding_request()
    assert req == {"binding": "KEY_POWER", "exec-always": True}
    assert power.is_our_event({"event": "command-binding", "binding-id": 3}, 3)
    assert not power.is_our_event({"event": "command-binding", "binding-id": 4}, 3)
    assert not power.is_our_event({"event": "view-mapped"}, 3)
    assert not power.is_our_event("junk", 3)


# ---------------------------------------------------------------- low battery
def test_warns_once_at_low_then_critical_then_withdraws():
    w = battery.Warner()
    seq = [(50, True), (11, True), (10, True), (9, True), (6, True), (5, True), (4, True), (4, False), (3, False)]
    got = [w.update(p, d) for p, d in seq]
    assert got == [None, None, "low", None, None, "critical", None, "withdraw", None]


def test_login_already_low_goes_straight_to_the_right_stage():
    assert battery.Warner().update(3, True) == "critical"
    assert battery.Warner().update(8, True) == "low"


def test_upower_critical_level_counts_even_above_five_percent():
    w = battery.Warner()
    assert w.update(12, True, level=battery.LEVEL_CRITICAL) == "critical"


def test_upower_low_level_alone_does_not_warn_at_twenty_percent():
    assert battery.Warner().update(19, True, level=3) is None


def test_warns_again_after_a_charge():
    w = battery.Warner()
    assert w.update(9, True) == "low"
    assert w.update(30, False) == "withdraw"
    assert w.update(9, True) == "low"


def test_no_battery_no_warning():
    assert battery.Warner().update(None, True) is None


def test_messages():
    title, body, offer = battery.message("low", 9.6, 1500, saver_on=False)
    assert title == "Battery low" and body.startswith("10 % left (about 25 min)") and offer
    assert "Battery saver" in body
    assert battery.message("low", 9, 0, saver_on=True)[2] is False
    title, body, offer = battery.message("critical", 4, 300, False, "Hibernate")
    assert title == "Battery very low" and "hibernate" in body and not offer
    assert "switch off" in battery.message("critical", 4, 0, False, "PowerOff")[1]
    assert battery.minutes_text(20) == "less than a minute"
    assert battery.minutes_text(3 * 3600 + 5 * 60) == "about 3 h 5 min"


def test_saver_on(tmp_path):
    p = tmp_path / "power"
    p.write_text("saving\n")
    assert battery.saver_on(str(p))
    p.write_text("ac\n")
    assert not battery.saver_on(str(p))
    assert not battery.saver_on(str(tmp_path / "none"))


# ---------------------------------------------------------------- idle
def test_idle_defaults_as_1x(tmp_path):
    conf = idlepolicy.settings(str(tmp_path / "none"))
    assert conf["SLEEP_ON_BATTERY"] == 1800 and conf["SLEEP_PLUGGED_IN"] == 0 and conf["DIM_ON_BATTERY"] == 120
    assert idlepolicy.timeouts(conf) == [1800]


def test_idle_conf_read_not_run(tmp_path):
    p = tmp_path / "idle.conf"
    p.write_text("SLEEP_ON_BATTERY=600\nSLEEP_PLUGGED_IN = \"3600\" # mine\nDIM_ON_BATTERY=$(rm -rf /)\nBOGUS=5\n")
    conf = idlepolicy.settings(str(p))
    assert conf["SLEEP_ON_BATTERY"] == 600 and conf["SLEEP_PLUGGED_IN"] == 3600 and conf["DIM_ON_BATTERY"] == 120
    assert "BOGUS" not in conf
    assert idlepolicy.timeouts(conf) == [600, 3600]


@pytest.mark.parametrize("fired,battery_,inhibited,want", [
    (1800, True, False, True),
    (1800, False, False, False),         # plugged in: never
    (1800, True, True, False),           # something keeps it awake
    (900, True, False, False),           # not yet 30 min
    (3600, True, False, True),           # a later timeout after an unplug
])
def test_should_sleep(fired, battery_, inhibited, want):
    conf = dict(idlepolicy.DEFAULTS)
    assert idlepolicy.should_sleep(fired, battery_, conf, inhibited) is want


def test_sleep_plugged_in_when_asked():
    conf = dict(idlepolicy.DEFAULTS, SLEEP_PLUGGED_IN=3600)
    assert idlepolicy.should_sleep(3600, False, conf, False)
    assert not idlepolicy.should_sleep(1800, False, conf, False)


def test_sleep_command_hibernates_where_it_works():
    assert idlepolicy.sleep_command("yes", "yes") == ["systemctl", "hibernate"]
    assert idlepolicy.sleep_command("na", "yes") == ["systemctl", "suspend"]
    assert idlepolicy.sleep_command("no", "challenge") == ["systemctl", "suspend"]
    assert idlepolicy.sleep_command("no", "no") is None


def test_inhibitors():
    rows = [("handle-power-key", "KiteOS", "x", "block", 1000, 1),
            ("sleep", "NetworkManager", "x", "delay", 0, 2)]
    assert not idlepolicy.blocking(rows)
    assert idlepolicy.blocking(rows + [("idle", "Brave", "Playing video", "block", 1000, 3)])
    assert idlepolicy.blocking([("shutdown:sleep", "apt", "x", "block", 0, 4)])


def test_dim_target():
    assert idlepolicy.dim_target(100, 100) == 30
    assert idlepolicy.dim_target(30, 100) is None
    assert idlepolicy.dim_target(20, 100) is None
    assert idlepolicy.dim_target(937, 937) == 281


def test_power_source():
    assert idlepolicy.power_source(True) is True
    assert idlepolicy.power_source(False, [("Battery", False)]) is False
    assert idlepolicy.power_source(None, [("Battery", False), ("Mains", False)]) is True
    assert idlepolicy.power_source(None, [("Battery", False), ("Mains", True)]) is False
    assert idlepolicy.power_source(None, [("Mains", True)]) is False
    assert idlepolicy.power_source(None, []) is False


def test_one_sensor_time_for_every_sleep_time():
    """kite-powerd asks the compositor once, at the first stage; each source's
    sleep time is a stage of its own (kite-idle registered each once)."""
    from kiteshell import powerpolicy
    plan = powerpolicy.make_plan(idlepolicy.settings("/nonexistent"), "ac")
    assert plan.threshold() == 120 and (plan.lock, plan.sleep_battery, plan.sleep_plugged) == (600, 1800, 0)
    conf = dict(idlepolicy.settings("/nonexistent"), SLEEP_ON_BATTERY=900, SLEEP_PLUGGED_IN=900, DIM_ON_BATTERY=0)
    plan = powerpolicy.make_plan(conf, "saving")
    assert plan.threshold() == 300 and plan.dim == 0 and plan.sleep_after(True) == plan.sleep_after(False) == 900


def test_undim_puts_back_only_an_untouched_dim(tmp_path):
    panel = tmp_path / "panel"
    panel.mkdir()
    state = tmp_path / "kite-idle-dim"
    (panel / "brightness").write_text("300\n")
    state.write_text("%s 800 300\n" % panel)
    assert idlepolicy.undim_file(str(state)) and (panel / "brightness").read_text().strip() == "800"
    assert not state.exists()
    (panel / "brightness").write_text("500\n")                # someone chose a brightness meanwhile
    state.write_text("%s 800 300\n" % panel)
    assert not idlepolicy.undim_file(str(state)) and (panel / "brightness").read_text().strip() == "500"
    assert not idlepolicy.undim_file(str(state))               # nothing left to put back


def test_helper_help():
    done = subprocess.run([sys.executable, HELPER_SCRIPT, "--help"], stdout=subprocess.PIPE, universal_newlines=True)
    assert done.returncode == 0 and "dim" in done.stdout


# ---------------------------------------------------------------- lid
def test_internal_names():
    assert lid.is_internal("eDP-1", "") and lid.is_internal("LVDS-1", "") and lid.is_internal("DSI-1", "")
    assert not lid.is_internal("HDMI-A-1", "") and not lid.is_internal("DP-2", "")
    assert lid.is_internal("HEADLESS-1", "HEADLESS-1")


def look(closed, enabled, modes=None, note=None):
    """What lid.py would change: ENABLED {screen: on or off}, MODES the person's settings."""
    outs = [{"name": n, "enabled": on, "screen": n, "box": None} for n, on in enabled.items()]
    return lid.Look(outs, modes or {}, {}, closed, lid=note, internal="").decide()


BOTH = {"eDP-1": True, "HDMI-A-1": True}
NOTE = {"name": "eDP-1", "had": "1920x1080@60000", "copies": []}


def test_docked_lid_closed_switches_builtin_off():
    found = look(True, BOTH)
    assert found.changes == [("eDP-1", "mode", "off")] and found.lid["had"] is None


def test_lid_closed_alone_is_logind_s():
    assert look(True, {"eDP-1": True}).changes == []


def test_external_present_but_off_is_not_docked():
    assert look(True, {"eDP-1": True, "HDMI-A-1": False}, {"HDMI-A-1": "off"}).changes == []


def test_lid_open_restores_what_we_switched_off():
    outs, off = {"eDP-1": False, "HDMI-A-1": True}, {"eDP-1": "off"}
    assert look(False, outs, off, NOTE).changes == [("eDP-1", "mode", "1920x1080@60000")]
    assert look(False, outs, off).changes == []                  # the user's own choice: left alone


def test_monitor_unplugged_with_lid_closed_restores():
    assert look(True, {"eDP-1": False}, {"eDP-1": "off"}, NOTE).changes == [("eDP-1", "mode", "1920x1080@60000")]


def test_already_off_nothing_to_do():
    assert look(True, {"eDP-1": False, "HDMI-A-1": True}, {"eDP-1": "off"}, NOTE).changes == []


def test_parse_outputs():
    text = '[{"name": "eDP-1", "enabled": true, "modes": [{"width": 1920, "height": 1200, "current": true}], ' \
           '"make": "Unknown", "model": null, "scale": 1.25}, ' \
           '{"name": "DP-1", "enabled": false, "make": "Dell", "model": "U2419H", "serial": "7"}]'
    # which screen it is: maker, model and serial, else where it is plugged in
    assert lid.parse_outputs(text) == [{"name": "eDP-1", "enabled": True, "screen": "eDP-1", "box": (0, 0, 1536, 960)},
                                       {"name": "DP-1", "enabled": False, "screen": "Dell|U2419H|7", "box": None}]
    assert lid.parse_outputs("not json") == [] and lid.parse_outputs("{}") == []


def test_state_file_round_trip(tmp_path):
    p = str(tmp_path / "kite" / "lid-output.json")
    assert lid.read_state(p) is None
    lid.write_state({"name": "eDP-1", "had": "1920x1080@60000"}, p)
    assert lid.read_state(p) == {"name": "eDP-1", "had": "1920x1080@60000"}
    lid.write_state(None, p)
    assert lid.read_state(p) is None


def test_own_choices():
    listing = "[output:eDP-1]\nmode = 1920x1080@60000\nscale = 1.25\n\n[input]\nxkb_layout = us\nmode = no\n"
    assert lid.own_choices(listing, "mode") == {"eDP-1": "1920x1080@60000"}
    assert lid.own_choices(listing, "position") == {}
    assert lid.own_choices("", "mode") == {}


# ---------------------------------------------------------------- secrets
def wifi(mgmt, **sec):
    conn = {"connection": {"id": "Office", "type": "802-11-wireless", "uuid": "u"},
            "802-11-wireless": {"ssid": list(b"CorpWiFi")},
            "802-11-wireless-security": dict({"key-mgmt": mgmt}, **sec)}
    return conn


def keys(req):
    return [(f["setting"], f["key"], f["secret"]) for f in req["fields"]]


def test_wpa_personal_asks_a_password():
    req = secrets.request("802-11-wireless-security", wifi("wpa-psk"))
    assert keys(req) == [("802-11-wireless-security", "psk", True)]
    assert req["title"] == "Sign in to CorpWiFi" and "a password" in req["message"]


def test_wep_asks_the_key_in_use():
    req = secrets.request("802-11-wireless-security", wifi("none", **{"wep-tx-keyidx": 2}))
    assert keys(req) == [("802-11-wireless-security", "wep-key2", True)]


@pytest.mark.parametrize("eap", [["peap"], ["ttls"], ["peap", "ttls"]])
def test_enterprise_asks_user_and_password(eap):
    conn = wifi("wpa-eap")
    conn["802-1x"] = {"eap": eap, "identity": "iwan", "phase2-auth": "mschapv2"}
    for setting in ("802-1x", "802-11-wireless-security"):
        req = secrets.request(setting, conn)
        assert keys(req) == [("802-1x", "identity", False), ("802-1x", "password", True)]
        assert req["fields"][0]["value"] == "iwan" and "user name and password" in req["message"]


def test_tls_asks_the_private_key_password():
    conn = wifi("wpa-eap")
    conn["802-1x"] = {"eap": ["tls"], "identity": "me"}
    assert keys(secrets.request("802-1x", conn))[1] == ("802-1x", "private-key-password", True)


def test_wired_8021x_title():
    conn = {"connection": {"id": "Wired connection 1", "type": "802-3-ethernet"},
            "802-1x": {"eap": ["peap"]}}
    req = secrets.request("802-1x", conn)
    assert req["title"] == "Sign in to the network" and req["message"].startswith("The wired network")


def test_vpn_goes_to_the_plugin():
    conn = {"connection": {"id": "Work VPN", "type": "vpn"},
            "vpn": {"service-type": "org.freedesktop.NetworkManager.openvpn"}}
    assert secrets.request("vpn", conn)["kind"] == "vpn"


def test_unknown_setting_uses_hints():
    req = secrets.request("macsec", {"connection": {"id": "x", "type": "macsec"}}, ["mka-cak", "x-foo"])
    assert keys(req) == [("macsec", "mka-cak", True)]


def test_answers_and_ready():
    req = secrets.request("802-1x", dict(wifi("wpa-eap"), **{"802-1x": {"eap": ["peap"]}}))
    assert not secrets.ready(req["fields"], ["iwan", ""])
    assert secrets.ready(req["fields"], ["iwan", "secret"])
    assert secrets.answers(req["fields"], ["iwan", "secret"]) == {"802-1x": {"identity": "iwan", "password": "secret"}}


def test_auth_dialog_protocol():
    text = secrets.auth_dialog_input({"remote": "vpn.example.com"}, {"password": "x"})
    assert text == ("DATA_KEY=remote\nDATA_VAL=vpn.example.com\n\n"
                    "SECRET_KEY=password\nSECRET_VAL=x\n\nDONE\n\n")
    assert secrets.parse_auth_output("password\nhunter2\ncert-pass\nabc\n\n\n") == {
        "password": "hunter2", "cert-pass": "abc"}
    assert secrets.parse_auth_output("\n\n") == {}


def test_external_ui_keyfile():
    text = ("[VPN Plugin UI]\nVersion=2\nDescription=You need to authenticate to access the VPN “Work”.\n"
            "Title=Authenticate VPN Work\n\n"
            "[password]\nValue=\nLabel=Password:\nIsSecret=true\nShouldAsk=true\n\n"
            "[cert-pass]\nValue=\nLabel=Certificate password:\nIsSecret=true\nShouldAsk=false\n\n"
            "[username]\nValue=iwan\nLabel=Username:\nIsSecret=false\nShouldAsk=true\n")
    title, message, fields = secrets.parse_external_ui(text)
    assert title == "Authenticate VPN Work" and "authenticate" in message
    assert [(f["key"], f["label"], f["secret"], f["value"]) for f in fields] == [
        ("password", "Password", True, ""), ("username", "Username", False, "iwan")]
