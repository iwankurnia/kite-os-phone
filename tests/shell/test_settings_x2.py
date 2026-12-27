"""Settings, the second gap round (audit 6 "nice" rows, x-s2): flight mode and
the mobile hotspot, Bluetooth file transfer, balance and sound card modes,
other accounts, region and language and the clock's date order; and the
Files grid's highlight that hugs the icon and its name. Only what needs no
screen."""
import os
import stat
import subprocess
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
APPS = os.path.join(ROOT, "usr", "lib", "kite", "apps")
sys.path.insert(0, SHELL)
sys.path.insert(0, APPS)
from kitesettings import accounts, hotspot, locales, obex, pactl, sound, util  # noqa: E402
from kitefiles import hug  # noqa: E402

SHELL_CONFIG = os.path.abspath(os.path.join(ROOT, "usr", "bin", "kite-shell-config"))


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    # the real kite-shell-config, run by this Python (the checkout may lack the x bit)
    wrapper = tmp_path / "kite-shell-config"
    wrapper.write_text("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, SHELL_CONFIG))
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("KITE_SHELL_CONFIG", str(wrapper))
    return tmp_path


def script(path, body):
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


# ----------------------------------------------------- hotspot, flight mode --
def test_hotspot_name_and_password():
    assert hotspot.default_name("kite-laptop") == "kite-laptop"
    assert hotspot.default_name("  ") == "KiteOS"
    assert len(hotspot.default_name("x" * 40).encode()) == 32
    assert len(hotspot.default_name("é" * 40).encode()) <= 32
    password = hotspot.new_password()
    assert len(password) == 12 and all(c in hotspot.PASSWORD_LETTERS for c in password)   # about 59 bits
    assert not set("01ilo") & set(hotspot.PASSWORD_LETTERS)
    assert hotspot.new_password() != hotspot.new_password()


def test_hotspot_form_checks():
    good = {"ssid": "Kite", "password": "abcdefgh", "band": ""}
    assert hotspot.check_hotspot(good) == ""
    assert "name" in hotspot.check_hotspot(dict(good, ssid=" "))
    assert "32" in hotspot.check_hotspot(dict(good, ssid="x" * 33))
    assert "8" in hotspot.check_hotspot(dict(good, password="short"))
    assert "63" in hotspot.check_hotspot(dict(good, password="x" * 64))
    assert "accented" in hotspot.check_hotspot(dict(good, password="pässwörter"))
    assert hotspot.check_hotspot(dict(good, band="a")) == "" and hotspot.check_hotspot(dict(good, band="x"))
    # 2.4 GHz unless 5 GHz is chosen (and allowed); "" from 2.1.0's "Automatic" reads as 2.4 GHz
    assert hotspot.band_words("bg") == "2.4 GHz" and hotspot.band_words("") == "2.4 GHz"
    assert hotspot.band_words("a") == "5 GHz" and [b for b, _w in hotspot.BANDS] == ["bg", "a"]


def test_flight_mode_reads_the_shell_and_asks_it(home, monkeypatch):
    assert hotspot.flight_mode() is None                     # the shell has never said
    util.wf_set("kite-shell", "flight_mode", "true")
    assert hotspot.flight_mode() is True
    util.wf_set("kite-shell", "flight_mode", "false")
    assert hotspot.flight_mode() is False
    log = home / "asked"
    monkeypatch.setenv("KITE_SHELL_ACTION", script(home / "action", 'echo "$@" > %s\n' % log))
    assert hotspot.set_flight_mode(True) == (True, "")
    assert log.read_text().split() == ["flight-mode", "on"]
    monkeypatch.setenv("KITE_SHELL_ACTION", script(home / "broken", "exit 1\n"))
    ok, why = hotspot.set_flight_mode(False)
    assert not ok and "shell" in why
    monkeypatch.setenv("KITE_SHELL_ACTION", str(home / "missing"))
    assert hotspot.set_flight_mode(False)[0] is False


# ------------------------------------------------------- Bluetooth files --
def test_obex_names_are_safe_and_unique(tmp_path):
    assert obex.safe_name("../../.bashrc") == "bashrc"
    assert obex.safe_name("C:\\Users\\a\\photo.jpg") == "photo.jpg"
    assert obex.safe_name("\x00\x1f") == "Received file"
    folder = str(tmp_path)
    assert obex.unique_path(folder, "photo.jpg") == os.path.join(folder, "photo.jpg")
    open(os.path.join(folder, "photo.jpg"), "w").close()
    assert obex.unique_path(folder, "photo.jpg") == os.path.join(folder, "photo (2).jpg")
    open(os.path.join(folder, "photo (2).jpg"), "w").close()
    assert obex.unique_path(folder, "photo.jpg") == os.path.join(folder, "photo (3).jpg")
    open(os.path.join(folder, "notes.tar.gz"), "w").close()
    assert obex.unique_path(folder, "notes.tar.gz") == os.path.join(folder, "notes (2).tar.gz")


def test_obex_words_and_availability(tmp_path):
    assert obex.progress_words(1200000, 3400000) == "1.2 MB of 3.4 MB"
    assert obex.progress_words(512, 0) == "512 B"
    assert obex.fraction(5, 10) == 0.5 and obex.fraction(20, 10) == 1.0 and obex.fraction(1, 0) == 0.0
    assert not obex.available([str(tmp_path)])
    services = tmp_path / "dbus-1" / "services"
    services.mkdir(parents=True)
    (services / "org.bluez.obex.service").write_text("[D-BUS Service]\nName=org.bluez.obex\n")
    assert obex.available([str(tmp_path)])


# --------------------------------------------------------- balance, cards --
STEREO = "front-left: 32768 /  50% / -18.06 dB,   front-right: 65536 / 100% / 0.00 dB"
CARDS = """Card #42
\tName: alsa_card.pci-0000_00_1f.3
\tDriver: alsa
\tProperties:
\t\tdevice.description = "Built-in Audio"
\t\tdevice.bus = "pci"
\tProfiles:
\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)
\t\toutput:analog-stereo+input:analog-stereo: Analogue Stereo Duplex (sinks: 1, sources: 1, priority: 6565, available: yes)
\t\toutput:hdmi-stereo: Digital Stereo (HDMI) Output (sinks: 1, sources: 0, priority: 5900, available: no)
\t\toutput:hdmi-stereo-extra1: Digital Stereo (HDMI 2) Output (sinks: 1, sources: 0, priority: 5800, available: yes)
\tActive Profile: output:analog-stereo+input:analog-stereo
\tPorts:
\t\tanalog-output-speaker: Speakers (type: Speaker, priority: 10000, available)

Card #43
\tName: bluez_card.AA_BB
\tProperties:
\t\tdevice.description = "Iwan’s headphones"
\t\tdevice.bus = "bluetooth"
\tProfiles:
\t\ta2dp-sink: High Fidelity Playback (A2DP Sink) (sinks: 1, sources: 0, priority: 40, available: yes)
\t\theadset-head-unit: Headset Head Unit (HSP/HFP) (sinks: 1, sources: 1, priority: 30, available: yes)
\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)
\tActive Profile: a2dp-sink
"""


def test_balance_from_channels():
    channels = pactl.channel_volumes(STEREO)
    assert channels == [("front-left", 50), ("front-right", 100)]
    assert pactl.has_balance(channels) and pactl.level(channels) == 100
    assert pactl.balance(channels) == pytest.approx(0.5)
    assert pactl.balance([("front-left", 80), ("front-right", 40)]) == pytest.approx(-0.5)
    assert pactl.balance([("mono", 70)]) == 0.0 and not pactl.has_balance([("mono", 70)])
    assert pactl.balanced_volumes(channels, 80, 0.5) == [40, 80]
    assert pactl.balanced_volumes(channels, 80, -0.25) == [80, 60]
    assert pactl.balanced_volumes(channels, 80, 0.0) == [80, 80]
    surround = [("front-left", 1), ("front-right", 1), ("front-center", 1), ("lfe", 1)]
    assert pactl.balanced_volumes(surround, 60, 1.0) == [0, 60, 60, 60]


def test_listing_carries_channels():
    text = "Sink #1\n\tName: s\n\tDescription: Speakers\n\tMute: no\n\tVolume: %s\n\tChannel Map: front-left,front-right\n" % STEREO
    device = sound.parse_listing(text)[0]
    assert device["percent"] == 100 and device["balance"] == pytest.approx(0.5)
    assert device["channels"] == [("front-left", 50), ("front-right", 100)]
    assert pactl.parse_listing(text)[0]["channel_map"] == ["front-left", "front-right"]


def test_set_volume_keeps_the_balance(monkeypatch):
    calls = []
    monkeypatch.setattr(sound.util, "run", lambda argv, **kw: (calls.append(argv), (0, ""))[1])
    channels = [("front-left", 50), ("front-right", 100)]
    sound.set_volume("s", 80, False, channels, 0.5)
    sound.set_volume("s", 80, False, channels, 0.0)
    sound.set_volume("m", 30, True)
    sound.set_card_profile("alsa_card.x", "output:hdmi-stereo")
    assert calls == [["pactl", "set-sink-volume", "s", "40%", "80%"], ["pactl", "set-sink-volume", "s", "80%"],
                     ["pactl", "set-source-volume", "m", "30%"],
                     ["pactl", "set-card-profile", "alsa_card.x", "output:hdmi-stereo"]]


def test_cards_and_their_modes():
    cards = pactl.parse_cards(CARDS)
    assert [c["description"] for c in cards] == ["Built-in Audio", "Iwan’s headphones"]
    built_in, phones = cards
    assert built_in["active"] == "output:analog-stereo+input:analog-stereo" and built_in["bus"] == "pci"
    assert len(built_in["profiles"]) == 4 and phones["bus"] == "bluetooth"
    # available ones by priority, Off last; an unplugged HDMI is left out
    assert pactl.profile_choices(built_in) == [
        ("output:analog-stereo+input:analog-stereo", "Analogue Stereo Duplex"),
        ("output:hdmi-stereo-extra1", "Digital Stereo (HDMI 2) Output"), ("off", "Off")]
    assert [p for p, _w in pactl.profile_choices(phones)] == ["a2dp-sink", "headset-head-unit", "off"]
    assert pactl.parse_cards("") == []


# --------------------------------------------------------------- accounts --
def test_user_names():
    assert accounts.suggest_user_name("Siti Nur Aisyah") == "siti"
    assert accounts.suggest_user_name("Zoë Müller") == "zoe"
    assert accounts.suggest_user_name("Siti", taken={"siti"}) == "siti2"
    assert accounts.suggest_user_name("Root") == "root2"          # never a system name
    assert accounts.suggest_user_name("123") == ""
    taken = {"budi"}
    form = {"full_name": "Budi", "user_name": "budi2", "password": "secret123", "again": "secret123"}
    assert accounts.check_new_account(form, taken) == ""
    assert "taken" in accounts.check_new_account(dict(form, user_name="budi"), taken)
    assert "taken" in accounts.check_new_account(dict(form, user_name="root"), taken)
    assert "small letter" in accounts.check_new_account(dict(form, user_name="Budi"), taken)
    assert "name" in accounts.check_new_account(dict(form, full_name=" "), taken)
    assert "8" in accounts.check_new_account(dict(form, password="short", again="short"), taken)
    assert "same" in accounts.check_new_account(dict(form, again="other"), taken)


def test_password_hash_is_what_shadow_takes():
    hashed = accounts.hash_password("correct horse")
    assert hashed.startswith(("$y$", "$6$"))
    assert accounts.verify_password("correct horse", hashed)
    assert not accounts.verify_password("wrong horse", hashed)
    assert accounts.hash_password("correct horse") != hashed           # a new salt every time


def test_accounts_order_and_last_administrator():
    people = [{"uid": 1001, "real_name": "zed", "me": False, "admin": True},
              {"uid": 1000, "real_name": "Ann", "me": True, "admin": True},
              {"uid": 1002, "real_name": "bob", "me": False, "admin": False}]
    assert [p["uid"] for p in accounts.sort_accounts(people)] == [1000, 1002, 1001]
    assert accounts.admins_left(people, 1001) == 1
    assert accounts.admins_left([people[0]], 1001) == 0
    assert accounts.type_words(True) == "Administrator"


# ---------------------------------------------------- region and language --
def test_locale_names():
    assert locales.normalise("en_GB.utf8") == "en_GB.UTF-8"
    assert locales.normalise("sr_RS.utf8@latin") == "sr_RS.UTF-8@latin"
    assert locales.normalise("C.utf8") is None and locales.normalise("POSIX") is None
    assert locales.normalise("en_GB.iso88591") is None
    assert locales.parse_installed("C\nC.utf8\nPOSIX\nid_ID.utf8\nen_GB.utf8\nen_GB.UTF-8\n") == \
        ["en_GB.UTF-8", "id_ID.UTF-8"]


def test_locale_words_and_examples():
    info = locales.parse_keywords('language="English"\nterritory="United Kingdom"\ndecimal_point="."\n'
                                  'thousands_sep=","\nmon_decimal_point="."\nmon_thousands_sep=","\n'
                                  'currency_symbol="£"\np_cs_precedes=1\np_sep_by_space=0\n')
    assert locales.label_for(("English (Ireland)", "English (Ireland)")) == "English (Ireland)"
    assert locales.label_for(("Deutsch (Belgien)", "German (Belgium)")).endswith("·  German (Belgium)")
    assert locales.fallback_words("de_DE.UTF-8") == "de (DE)"
    assert locales.number_example(info) == "1,234,567.89"
    assert locales.money_example(info) == "£1,234.50"
    german = {"decimal_point": ",", "thousands_sep": ".", "currency_symbol": "€", "p_cs_precedes": "0",
              "p_sep_by_space": "1", "mon_decimal_point": ",", "mon_thousands_sep": "."}
    assert locales.number_example(german) == "1.234.567,89"
    assert locales.money_example(german) == "1.234,50 €"
    assert locales.date_order_of("%d/%m/%y") == "dmy"
    assert locales.date_order_of("%m/%d/%Y") == "mdy"
    assert locales.date_order_of("%Y-%m-%d") == "ymd"
    assert locales.date_order_of("%e.%m.%Y") == "dmy"
    assert locales.date_order_of("%x") == "dmy"
    assert locales.date_order_of("%Oy/%Om/%Od") == "ymd"            # Persian: its own digits
    assert locales.date_order_of("%b %-d, %Y") == "mdy"


def test_short_dates_as_the_clock_writes_them():
    assert locales.short_date("dmy", 2026, 12, 2) == "02/12/2026"
    assert locales.short_date("mdy", 2026, 12, 2) == "12/02/2026"
    assert locales.short_date("ymd", 2026, 12, 2) == "2026-12-02"


def test_your_language_and_formats(home, monkeypatch):
    monkeypatch.setenv("LANG", "C.UTF-8")
    for key in locales.FORMAT_KEYS:
        monkeypatch.delenv(key, raising=False)
    assert locales.read_choice()["LANG"] == ""
    locales.write_choice(language="id_ID.UTF-8")
    locales.write_choice(formats="en_GB.UTF-8")
    conf = util.read_conf(locales.conf_path())
    assert conf["LANG"] == "id_ID.UTF-8"
    assert all(conf[key] == "en_GB.UTF-8" for key in locales.FORMAT_KEYS)
    assert locales.read_choice()["LC_TIME"] == "en_GB.UTF-8"
    assert locales.pending()                    # this session has neither yet: it takes signing out
    monkeypatch.setenv("LANG", "id_ID.UTF-8")
    for key in locales.FORMAT_KEYS:
        monkeypatch.setenv(key, "en_GB.utf8")
    assert not locales.pending()
    system = home / "default-locale"
    system.write_text('LANG="en_GB.UTF-8"\n')
    monkeypatch.setenv("KITE_SYSTEM_LOCALE", str(system))
    assert locales.system_language() == "en_GB.UTF-8"


def test_date_order_goes_to_the_shell(home):
    assert locales.date_order() == "dmy"
    assert locales.set_date_order("mdy")
    assert locales.date_order() == "mdy"
    assert "date_order" in (home / "config" / "kite" / "shell.ini").read_text()
    # the shell's own section never reaches the file Wayfire reads
    built = home / "config" / "kite" / "wayfire.ini"
    assert not built.exists() or "date_order" not in built.read_text()
    with pytest.raises(ValueError):
        locales.set_date_order("dym")


def test_region_page_is_listed():
    import kitesettings
    assert "region" in kitesettings.PAGES
    assert kitesettings.PAGES.index("region") == kitesettings.PAGES.index("datetime") + 1


# ------------------------------------------------------ Files grid highlight --
def test_highlight_hugs_icon_and_name():
    # a short name: as wide as the icon and the padding, centred in the cell
    x, y, w, h = hug.hug_box(100, 112, 20, 64, 64, 90, 30, 16)
    assert (w, h) == (64 + 2 * hug.PAD_X, (90 + 16) - 20 + 2 * hug.PAD_Y)
    assert x == 100 + (112 - w) // 2 and y == 20 - hug.PAD_Y
    # a long name: as wide as the name, never wider than the cell
    assert hug.hug_box(100, 112, 20, 64, 64, 90, 90, 48)[2] == 104
    assert hug.hug_box(100, 112, 20, 64, 64, 90, 140, 48)[2] == 112


def test_scripts_compile():
    for path in ("kitesettings/hotspot.py", "kitesettings/obex.py", "kitesettings/btfiles.py",
                 "kitesettings/accounts.py", "kitesettings/locales.py", "kitesettings/pages/region.py"):
        subprocess.run([sys.executable, "-m", "py_compile", os.path.join(SHELL, path)], check=True,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPYCACHEPREFIX="/tmp/kite-pyc"))


def test_highlight_icon_top_at_any_scale():
    # measured in the VM at GTK scale 2 (screen scale 1.5): cell 134,18 100x88,
    # 64x64 pixbuf drawn at the cell's bottom, so its top is 42 at every scale
    assert hug.icon_top(18, 88, 0, 64) == 42
    # the box must start at the icon, not half an icon lower (the old bug: 32)
    assert hug.hug_box(134, 100, hug.icon_top(18, 88, 0, 64), 64, 64, 110, 60, 15)[1] == 42 - hug.PAD_Y
