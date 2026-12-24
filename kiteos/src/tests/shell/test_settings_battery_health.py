"""Settings > Battery: battery health (kitesettings/batteryhealth.py). The
maths and the words from a fake /sys and made-up UPower properties; the
page's section only where there is a display.

The Fujitsu values are the real ones of the owner's Fujitsu (battery CMB1,
charge_* in µAh, no energy_* files; UPower turns them into Wh)."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite"))
sys.path.insert(0, os.path.join(LIB, "shell"))
sys.path.insert(0, os.path.join(LIB, "ui"))

from kitesettings import batteryhealth as bh  # noqa: E402


def supply(base, name, **files):
    d = base / "class" / "power_supply" / name
    d.mkdir(parents=True)
    for key, value in files.items():
        (d / key).write_text("%s\n" % value)
    return d


def fujitsu(base, **more):
    files = dict(type="Battery", present=1, technology="Li-ion", cycle_count=169, charge_full_design=3420000,
                 charge_full=2971000, charge_now=2407000, model_name="CP785375-03", manufacturer="Fujitsu")
    files.update(more)
    return supply(base, "CMB1", **files)


def upower_battery(**more):
    props = {"Type": 2, "PowerSupply": True, "IsPresent": True, "NativePath": "CMB1",
             "path": "/org/freedesktop/UPower/devices/battery_CMB1", "EnergyFull": 32.9781,
             "EnergyFullDesign": 37.962, "Capacity": 86.8713, "ChargeCycles": 169, "Vendor": "Fujitsu",
             "Model": "CP785375-03", "Technology": 1}
    props.update(more)
    return props


# ------------------------------------------------------------------- maths --
def test_health_is_full_over_design_rounded():
    assert bh.health(32.9781, 37.962) == 87
    assert bh.health(2971, 3420) == 87
    assert bh.health(42, 50) == 84


def test_health_without_design_is_none_not_a_division_by_zero():
    for full, design in ((30, 0), (30, None), (0, 50), (None, 50), (-1, 50), (30, -5)):
        assert bh.health(full, design) is None


def test_health_above_design_is_capped_at_100():
    assert bh.health(52.1, 50.0) == 100
    assert bh.explanation(100) == "Holds as much charge as it did when new"


@pytest.mark.parametrize("percent, word", [(100, "Good"), (80, "Good"), (79, "Fair"), (60, "Fair"),
                                           (59, "Worn"), (12, "Worn"), (None, "")])
def test_verdicts(percent, word):
    assert bh.verdict(percent) == word


def test_explanations():
    assert bh.explanation(84) == "Holds 84 % of the charge it held when new"
    assert bh.explanation(70).startswith("Holds 70 % of the charge it held when new. ")
    assert "sooner" in bh.explanation(70)
    assert "longer" in bh.explanation(45)
    assert bh.explanation(None) == ""


# ------------------------------------------------------------------- /sys --
def test_sysfs_charge_only_battery_is_in_mah(tmp_path):
    fujitsu(tmp_path)
    [battery] = bh.read(root=str(tmp_path), devices=[])
    assert battery["unit"] == "mAh" and battery["name"] == "CMB1"
    words = bh.describe(battery)
    assert words["percent"] == 87
    assert words["health"] == ("Good, 87 %", "Holds 87 % of the charge it held when new")
    assert words["capacity"][0] == "2,971 mAh of 3,420 mAh"
    assert words["cycles"] == "169"
    assert words["maker"] == ("Model", "Fujitsu CP785375-03", "Lithium-ion")


def test_sysfs_energy_battery_is_in_wh(tmp_path):
    supply(tmp_path, "BAT0", type="Battery", energy_full=41200000, energy_full_design=50000000,
           charge_full=3000000, charge_full_design=3500000, technology="Li-poly")
    [battery] = bh.read(root=str(tmp_path), devices=[])
    assert battery["unit"] == "Wh"
    words = bh.describe(battery)
    assert words["capacity"][0] == "41.2 Wh of 50.0 Wh"
    assert words["health"][0] == "Good, 82 %"
    assert words["maker"] == ("Type", "Lithium polymer", "")


def test_zero_design_hides_the_percentage(tmp_path):
    supply(tmp_path, "BAT0", type="Battery", energy_full=41200000, energy_full_design=0)
    [battery] = bh.read(root=str(tmp_path), devices=[])
    words = bh.describe(battery)
    assert words["percent"] is None and words["health"] is None
    assert words["capacity"][0] == "41.2 Wh"


@pytest.mark.parametrize("cycles", ["0", "-1", None, "garbage"])
def test_cycle_count_hidden_when_not_known(tmp_path, cycles):
    if cycles is None:
        fujitsu(tmp_path)
        os.remove(tmp_path / "class" / "power_supply" / "CMB1" / "cycle_count")
    else:
        fujitsu(tmp_path, cycle_count=cycles)
    [battery] = bh.read(root=str(tmp_path), devices=[])
    assert bh.describe(battery)["cycles"] is None


def test_mice_absent_batteries_and_chargers_are_left_out(tmp_path):
    supply(tmp_path, "AC", type="Mains", online=1)
    supply(tmp_path, "hidpp_battery_0", type="Battery", scope="Device", capacity=40)
    supply(tmp_path, "BAT1", type="Battery", present=0, energy_full=1, energy_full_design=2)
    assert bh.read(root=str(tmp_path), devices=[]) == []


def test_no_battery_no_health(tmp_path):
    supply(tmp_path, "AC", type="Mains", online=1)
    line_power = {"Type": 1, "PowerSupply": True, "NativePath": "AC", "path": "/x/line_power_AC"}
    headset = {"Type": 17, "PowerSupply": False, "NativePath": "/org/bluez/hci0/dev_77", "Percentage": 100.0}
    assert bh.read(root=str(tmp_path), devices=[line_power, headset]) == []
    assert bh.read(root=str(tmp_path / "nothing"), devices=[]) == []


def test_two_batteries_each_get_their_own(tmp_path):
    supply(tmp_path, "BAT0", type="Battery", energy_full=20000000, energy_full_design=24000000, cycle_count=300)
    supply(tmp_path, "BAT1", type="Battery", energy_full=60000000, energy_full_design=72000000, cycle_count=12)
    batteries = bh.read(root=str(tmp_path), devices=[])
    assert [b["name"] for b in batteries] == ["BAT0", "BAT1"]
    assert [bh.describe(b)["percent"] for b in batteries] == [83, 83]
    assert [bh.describe(b)["cycles"] for b in batteries] == ["300", "12"]


# ------------------------------------------------------------------ UPower --
def test_upower_comes_first(tmp_path):
    fujitsu(tmp_path)
    [battery] = bh.read(root=str(tmp_path), devices=[upower_battery()])
    assert battery["unit"] == "Wh" and battery["path"].endswith("battery_CMB1")
    words = bh.describe(battery)
    assert words["capacity"][0] == "33.0 Wh of 38.0 Wh"
    assert words["health"][0] == "Good, 87 %"
    assert words["cycles"] == "169"


def test_upower_gaps_are_filled_from_sysfs(tmp_path):
    fujitsu(tmp_path)
    device = upower_battery(EnergyFullDesign=0.0, ChargeCycles=-1, Model="", Technology=0)
    [battery] = bh.read(root=str(tmp_path), devices=[device])
    # the two capacities come as a pair, so they are in the same unit
    assert (battery["full"], battery["design"], battery["unit"]) == (2971.0, 3420.0, "mAh")
    assert battery["cycles"] == 169
    assert bh.describe(battery)["maker"] == ("Model", "Fujitsu CP785375-03", "Lithium-ion")


def test_upower_capacity_alone_still_gives_a_health():
    battery = bh.from_upower(upower_battery(EnergyFull=0.0, EnergyFullDesign=0.0, Capacity=64.4))
    words = bh.describe(battery)
    assert words["health"][0] == "Fair, 64 %" and words["capacity"] is None


def test_upower_absent_or_other_devices_are_not_batteries():
    assert bh.from_upower(upower_battery(IsPresent=False)) is None
    assert bh.from_upower(upower_battery(PowerSupply=False)) is None
    assert bh.from_upower({"Type": 1, "PowerSupply": True}) is None


def test_maker_words():
    assert bh.maker_words({"vendor": "SMP", "model": "SMP L19M3PF6", "technology": ""}) == ("SMP L19M3PF6", "")
    assert bh.describe({"vendor": bh._name("Unknown"), "model": "", "technology": ""})["maker"] is None


def test_only_health_values_wake_the_page():
    assert "EnergyFull" in bh.HEALTH_KEYS and "ChargeCycles" in bh.HEALTH_KEYS
    for every_half_minute in ("Percentage", "Energy", "EnergyRate", "TimeToEmpty", "Voltage", "UpdateTime"):
        assert every_half_minute not in bh.HEALTH_KEYS


# -------------------------------------------------------------- the page --
def _page(monkeypatch, tmp_path):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_POWER", "/nonexistent/kite-power")
    from kitesettings.pages import battery
    page = battery.Page(None)
    page.build()
    return page


def test_search_finds_battery_health():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from kitesettings import search
    from kitesettings.pages import battery
    index = search.build_index([battery.Page])
    for words in ("battery health", "health", "cycle", "capacity", "worn"):
        hits = search.search(index, words)
        assert hits and hits[0].page == "battery", words
    assert any(h.row == "health" for h in search.search(index, "battery health"))


def test_page_has_no_health_section_without_a_battery(tmp_path, monkeypatch):
    page = _page(monkeypatch, tmp_path)
    page.show_health([])
    assert not page.health_section.get_visible()
    assert page.health_box.get_children() == []


def test_page_shows_a_card_per_battery(tmp_path, monkeypatch):
    fujitsu(tmp_path)
    supply(tmp_path, "BAT1", type="Battery", energy_full=20000000, energy_full_design=40000000)
    page = _page(monkeypatch, tmp_path)
    page.show_health(bh.read(root=str(tmp_path), devices=[]))
    assert page.health_section.get_visible()
    cards = page.health_box.get_children()
    assert len(cards) == 2
    titles = [[row.title.get_text() for row in card.get_children()] for card in cards]
    # in name order: BAT1 (energy only), then CMB1
    assert titles[0] == ["Battery 1 health", "Full charge"]
    assert titles[1] == ["Battery 2 health", "Full charge", "Charge cycles", "Model"]
    page.show_health([])
    assert not page.health_section.get_visible()
