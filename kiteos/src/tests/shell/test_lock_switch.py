"""kite-session-switch on a fake root with a fake systemctl."""
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SWITCH = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "sbin", "kite-session-switch"))

FAKE_SYSTEMCTL = """#!/bin/sh
# fake systemctl: state in $FAKE_SD/UNIT (enabled|disabled); FAIL_ON=VERB:UNIT fails
for a; do case $a in --root=*) shift ;; esac; done
verb=$1 unit=$2
echo "$verb $unit" >> "$FAKE_SD/calls"
if [ "${FAIL_ON:-}" = "$verb:$unit" ]; then echo "Failed to $verb $unit."; exit 1; fi
case $verb in
    is-enabled) cat "$FAKE_SD/$unit" 2>/dev/null || echo disabled ;;
    enable) echo enabled > "$FAKE_SD/$unit" ;;
    disable) echo disabled > "$FAKE_SD/$unit" ;;
esac
"""


def make_root(tmp_path, lightdm=True, greetd=True):
    root = tmp_path / "root"
    files = ["usr/lib/kite/shell/kite-greeter", "usr/share/kite/shell/greetd.toml"]
    if greetd:
        files += ["usr/sbin/greetd", "usr/bin/cage", "usr/lib/systemd/system/greetd.service"]
    if lightdm:
        files += ["usr/sbin/lightdm", "usr/lib/systemd/system/lightdm.service"]
    for f in files:
        p = root / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x\n")
    if lightdm:
        (root / "etc/X11").mkdir(parents=True)
        (root / "etc/X11/default-display-manager").write_text("/usr/sbin/lightdm\n")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "systemctl").write_text(FAKE_SYSTEMCTL)
    os.chmod(str(bin_dir / "systemctl"), 0o755)
    sd = tmp_path / "sd"
    sd.mkdir()
    if lightdm:
        (sd / "lightdm.service").write_text("enabled\n")
    return root, bin_dir, sd


def switch(tmp_path, root, bin_dir, sd, *args, fail_on=None):
    env = dict(os.environ, PATH="%s:%s" % (bin_dir, os.environ.get("PATH", "")), FAKE_SD=str(sd))
    if fail_on:
        env["FAIL_ON"] = fail_on
    return subprocess.run(["python3", SWITCH, "--root", str(root)] + list(args), env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)


def state(sd, unit):
    p = sd / unit
    return p.read_text().strip() if p.exists() else "disabled"


def test_status_then_wayland_then_back(tmp_path):
    root, bin_dir, sd = make_root(tmp_path)
    assert "x11: LightDM" in switch(tmp_path, root, bin_dir, sd, "status").stdout

    r = switch(tmp_path, root, bin_dir, sd, "wayland")
    assert r.returncode == 0, r.stdout
    assert "sudo kite-session-switch x11" in r.stdout
    dropin = (root / "etc/systemd/system/greetd.service.d/kite.conf").read_text()
    assert "ExecStart=\nExecStart=/usr/sbin/greetd --config /usr/share/kite/shell/greetd.toml" in dropin
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/sbin/greetd\n"
    assert state(sd, "lightdm.service") == "disabled" and state(sd, "greetd.service") == "enabled"
    assert "wayland: greetd" in switch(tmp_path, root, bin_dir, sd, "status").stdout
    assert "already" in switch(tmp_path, root, bin_dir, sd, "wayland").stdout

    r = switch(tmp_path, root, bin_dir, sd, "x11")
    assert r.returncode == 0, r.stdout
    assert not (root / "etc/systemd/system/greetd.service.d/kite.conf").exists()
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/sbin/lightdm\n"
    assert state(sd, "lightdm.service") == "enabled" and state(sd, "greetd.service") == "disabled"


def test_own_greetd_config_is_preferred(tmp_path):
    root, bin_dir, sd = make_root(tmp_path)
    (root / "etc/kite").mkdir(parents=True)
    (root / "etc/kite/greetd.toml").write_text("[initial_session]\n")
    assert switch(tmp_path, root, bin_dir, sd, "wayland").returncode == 0
    assert "--config /etc/kite/greetd.toml" in (root / "etc/systemd/system/greetd.service.d/kite.conf").read_text()


def test_missing_parts_change_nothing(tmp_path):
    root, bin_dir, sd = make_root(tmp_path, greetd=False)
    r = switch(tmp_path, root, bin_dir, sd, "wayland")
    assert r.returncode == 1 and "nothing changed" in r.stdout and "/usr/sbin/greetd" in r.stdout
    assert not (root / "etc/systemd").exists()
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/sbin/lightdm\n"
    assert not (sd / "calls").exists()

    root2, bin2, sd2 = make_root(tmp_path / "b", lightdm=False)
    r = switch(tmp_path, root2, bin2, sd2, "x11")
    assert r.returncode == 1 and "LightDM is not installed" in r.stdout


def test_failure_half_way_is_put_back(tmp_path):
    root, bin_dir, sd = make_root(tmp_path)
    r = switch(tmp_path, root, bin_dir, sd, "wayland", fail_on="enable:greetd.service")
    assert r.returncode == 1 and "putting back" in r.stdout
    assert not (root / "etc/systemd/system/greetd.service.d/kite.conf").exists()
    assert (root / "etc/X11/default-display-manager").read_text() == "/usr/sbin/lightdm\n"
    assert state(sd, "lightdm.service") == "enabled"
    assert state(sd, "greetd.service") == "disabled"


def test_usage(tmp_path):
    root, bin_dir, sd = make_root(tmp_path)
    assert switch(tmp_path, root, bin_dir, sd, "sideways").returncode == 2
    assert "kite-session-switch" in switch(tmp_path, root, bin_dir, sd, "--help").stdout
