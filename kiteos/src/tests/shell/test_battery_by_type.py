"""Batteries are found by type, not by name (Fujitsu ARROWS Tab Q7311: the
battery is CMB1 and reports charge_* in uA/uAh, with no energy_* files).
A fake /sys; no screen."""
import importlib.machinery
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)


def supply(base, name, **files):
    d = base / "class" / "power_supply" / name
    d.mkdir(parents=True)
    for key, value in files.items():
        (d / key).write_text("%s\n" % value)


def tasks(monkeypatch, sys_dir):
    monkeypatch.setenv("KITE_SYS", str(sys_dir))
    loader = importlib.machinery.SourceFileLoader("kt_battery", os.path.join(ROOT, "packages", "kite-shell", "usr", "bin", "kite-tasks"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    kt = importlib.util.module_from_spec(spec)
    loader.exec_module(kt)
    return kt


def test_tasks_battery_cmb1(tmp_path, monkeypatch):
    supply(tmp_path, "ADP1", type="Mains", online=1)
    supply(tmp_path, "hidpp_battery_0", type="Battery", scope="Device", capacity=11, status="Discharging")
    supply(tmp_path, "CMB1", type="Battery", capacity=64, status="Charging", charge_now=2000000, charge_full=4000000)
    assert tasks(monkeypatch, tmp_path).battery() == {"capacity": 64, "status": "Charging"}


def test_tasks_battery_without_capacity_file(tmp_path, monkeypatch):
    supply(tmp_path, "CMB1", type="Battery", status="Discharging", charge_now=1000000, charge_full=4000000)
    assert tasks(monkeypatch, tmp_path).battery() == {"capacity": 25, "status": "Discharging"}


def test_tasks_no_battery(tmp_path, monkeypatch):
    supply(tmp_path, "AC", type="Mains", online=1)
    supply(tmp_path, "mouse", type="Battery", scope="Device", capacity=50)
    assert tasks(monkeypatch, tmp_path).battery() is None


def test_has_battery_cmb1(tmp_path, monkeypatch):
    from kitesettings import sysinfo
    monkeypatch.setenv("KITE_SYS", str(tmp_path))
    supply(tmp_path, "CMB1", type="Battery", charge_now=1, charge_full=2)
    assert sysinfo.has_battery() is True


def test_usb_c_charger_counts_as_mains():
    from kiteshell import idlepolicy
    assert idlepolicy.power_source(None, [("Battery", False), ("USB_PD", True)]) is False
    assert idlepolicy.power_source(None, [("Battery", False), ("USB_PD", False)]) is True


def test_kite_power_wh_from_charge_files(tmp_path, monkeypatch):
    monkeypatch.setenv("KITE_SYS", str(tmp_path))
    supply(tmp_path, "CMB1", type="Battery", charge_now=2000000, charge_full=4000000,
           charge_full_design=4400000, voltage_min_design=7600000)
    loader = importlib.machinery.SourceFileLoader("kp_battery", os.path.join(ROOT, "packages", "kite-system", "usr", "sbin", "kite-power"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    kp = importlib.util.module_from_spec(spec)
    loader.exec_module(kp)
    now, full = kp.battery_wh()
    assert round(now, 2) == 15.2 and round(full, 2) == 30.4
