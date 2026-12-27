"""kite-setup-apply against a scratch root, with stand-in programs: what it
writes, what it refuses, and that it never needs the real system."""
import os
import re
import stat
import subprocess

import fixture


def setup_tmp(tmp):
    root = fixture.make_root(tmp)
    fixture.make_bin(tmp)
    return root


def apply(tmp, *args, stdin=None, env=None):
    r = subprocess.run(["python3", fixture.HELPER] + list(args), input=(stdin or "").encode(),
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=fixture.helper_env(tmp, extra=env),
                       timeout=60)
    return r.returncode, r.stdout.decode()


def prepared(tmp):
    root = setup_tmp(tmp)
    rc, out = apply(tmp, "prepare")
    assert rc == 0, out
    return root


def test_prepare_makes_account_sudoers_flag_and_greetd(tmp):
    root = setup_tmp(tmp)
    rc, out = apply(tmp, "prepare")
    assert rc == 0, out
    passwd = fixture.read(root, "etc/passwd")
    line = next(l for l in passwd.splitlines() if l.startswith("_kitesetup:"))
    uid = int(line.split(":")[2])
    assert uid < 1000 and line.endswith(":/var/lib/kite/setup:/usr/sbin/nologin"), line
    sudoers = os.path.join(root, "etc/sudoers.d/kite-setup")
    assert stat.S_IMODE(os.stat(sudoers).st_mode) == 0o440
    text = fixture.read(root, "etc/sudoers.d/kite-setup")
    assert "_kitesetup ALL=(root) NOPASSWD: /usr/lib/kite/setup/kite-setup-apply\n" in text
    assert os.path.isfile(os.path.join(root, "var/lib/kite/setup/pending"))
    assert stat.S_IMODE(os.stat(os.path.join(root, "var/lib/kite/setup")).st_mode) == 0o700
    greetd = fixture.read(root, "etc/kite/greetd.toml")
    assert 'command = "/usr/lib/kite/setup/kite-setup-cage"' in greetd and 'user = "_kitesetup"' in greetd
    assert "initial_session" not in greetd and "vt = 7" in greetd
    dropin = fixture.read(root, "etc/systemd/system/greetd.service.d/kite.conf")
    assert "--config /etc/kite/greetd.toml" in dropin
    switch = [c for c in fixture.calls(tmp) if c["cmd"] == "kite-session-switch"]
    assert switch and switch[-1]["args"] == ["--root", root, "wayland"]


def test_sudoers_file_passes_visudo(tmp):
    root = prepared(tmp)
    visudo = [c for c in fixture.calls(tmp) if c["cmd"] == "visudo"]
    assert visudo and visudo[-1]["args"][-1] == os.path.join(root, "etc/sudoers.d/kite-setup")
    for folder in ("/usr/sbin", "/sbin"):
        if os.access(os.path.join(folder, "visudo"), os.X_OK):
            r = subprocess.run([os.path.join(folder, "visudo"), "-c", "-q", "-f",
                                os.path.join(root, "etc/sudoers.d/kite-setup")],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            assert r.returncode == 0, r.stdout


def test_prepare_twice_changes_nothing(tmp):
    root = prepared(tmp)
    before = {rel: fixture.read(root, rel) for rel in ("etc/passwd", "etc/group", "etc/kite/greetd.toml",
                                                       "etc/sudoers.d/kite-setup")}
    rc, out = apply(tmp, "prepare")
    assert rc == 0, out
    for rel, text in before.items():
        assert fixture.read(root, rel) == text, rel
    assert fixture.read(root, "etc/passwd").count("_kitesetup:") == 1


def test_everything_but_prepare_waits_for_pending(tmp):
    setup_tmp(tmp)
    for args in (["timezone", "Asia/Jakarta"], ["hostname", "box"], ["finish", "sam"], ["update"],
                 ["keyboard", "gb"], ["locale", "en_GB.UTF-8"]):
        rc, out = apply(tmp, *args, stdin="x\n")
        assert rc == 1 and "setup is finished" in out, (args, out)


def test_setup_account_cannot_reset_or_cleanup_or_point_elsewhere(tmp):
    root = prepared(tmp)
    # as sudo would run it for _kitesetup: the test settings are ignored, so
    # it works on "/" and, not being root there, stops before anything
    env = fixture.helper_env(tmp)
    env["SUDO_USER"] = "_kitesetup"
    r = subprocess.run(["python3", fixture.HELPER, "hostname", "evil"], env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    assert r.returncode != 0
    assert fixture.read(root, "etc/hostname") == "kiteos\n"
    env["SUDO_USER"] = "someone"
    r = subprocess.run(["python3", fixture.HELPER, "cleanup"], env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    assert r.returncode == 2 and b"start-up" in r.stdout


def test_locale_switches_on_and_makes_it(tmp):
    root = prepared(tmp)
    rc, out = apply(tmp, "locale", "en_GB.UTF-8", "id_ID.UTF-8")
    assert rc == 0, out
    gen = fixture.read(root, "etc/locale.gen")
    assert "\nen_GB.UTF-8 UTF-8\n" in "\n" + gen and "\nid_ID.UTF-8 UTF-8\n" in "\n" + gen
    assert "# en_GB.UTF-8" not in gen
    locale = fixture.read(root, "etc/default/locale")
    assert os.readlink(os.path.join(root, "etc/default/locale")) == "../locale.conf"      # Debian's link, not a second file
    assert "LANG=en_GB.UTF-8\n" in locale and "LC_TIME=id_ID.UTF-8\n" in locale and "LC_MONETARY=id_ID.UTF-8" in locale
    assert any(c["cmd"] == "locale-gen" for c in fixture.calls(tmp))
    # again: already made, locale-gen not run again
    n = sum(c["cmd"] == "locale-gen" for c in fixture.calls(tmp))
    rc, out = apply(tmp, "locale", "en_GB.UTF-8", "id_ID.UTF-8")
    assert rc == 0 and sum(c["cmd"] == "locale-gen" for c in fixture.calls(tmp)) == n
    # one language: no LC_ lines
    rc, out = apply(tmp, "locale", "be_BY.UTF-8@latin")
    assert rc == 0, out
    assert fixture.read(root, "etc/default/locale").splitlines()[1:] == ["LANG=be_BY.UTF-8@latin"]
    assert "be_BY@latin UTF-8" in fixture.read(root, "etc/locale.gen")


def test_locale_refuses_unknown_names(tmp):
    prepared(tmp)
    for bad in ("en_GB", "xx_XX.UTF-8", "en_GB.UTF-8; rm -rf /", "../etc", "en_GB ISO-8859-1", ""):
        rc, out = apply(tmp, "locale", bad)
        assert rc == 2, (bad, out)


def test_timezone(tmp):
    root = prepared(tmp)
    rc, out = apply(tmp, "timezone", "Asia/Jakarta")
    assert rc == 0, out
    assert os.readlink(os.path.join(root, "etc/localtime")) == "/usr/share/zoneinfo/Asia/Jakarta"
    assert fixture.read(root, "etc/timezone") == "Asia/Jakarta\n"
    for bad in ("Asia/Nowhere", "../../etc/passwd", "/etc/passwd", "Asia", "", "Asia/Jakarta/.."):
        rc, out = apply(tmp, "timezone", bad)
        assert rc == 2, (bad, out)


def test_keyboard(tmp):
    root = prepared(tmp)
    rc, out = apply(tmp, "keyboard", "gb")
    assert rc == 0, out
    text = fixture.read(root, "etc/default/keyboard")
    assert 'XKBLAYOUT="gb"' in text and 'XKBMODEL="pc105"' in text and 'XKBOPTIONS=""' in text
    rc, out = apply(tmp, "keyboard", "gb,us", ",dvorak")
    assert rc == 0, out
    text = fixture.read(root, "etc/default/keyboard")
    assert 'XKBLAYOUT="gb,us"' in text and 'XKBVARIANT=",dvorak"' in text
    assert 'XKBOPTIONS="grp:alt_shift_toggle"' in text
    for bad in (["zz"], ["gb,us,de"], ["gb", "dvorak"], ['gb"; echo x'], ["gb", "extd,x"]):
        rc, out = apply(tmp, "keyboard", *bad)
        assert rc == 2, (bad, out)


def test_hostname(tmp):
    root = prepared(tmp)
    rc, out = apply(tmp, "hostname", "sam-laptop")
    assert rc == 0, out
    assert fixture.read(root, "etc/hostname") == "sam-laptop\n"
    hosts = fixture.read(root, "etc/hosts")
    assert "127.0.1.1\tsam-laptop" in hosts and "kiteos" not in hosts and "::1" in hosts
    for bad in ("-x", "x-", "Sam", "a_b", "a.b", "a" * 64, "", "sam laptop"):
        rc, out = apply(tmp, "hostname", bad)
        assert rc == 2, (bad, out)


def test_user_made_with_groups_password_and_picture(tmp):
    root = prepared(tmp)
    picture = os.path.join(root, "usr/share/kite/avatars/cat.svg")
    rc, out = apply(tmp, "user", "sam", "Sam Taylor", picture, stdin="s3cret pass:with colon\n")
    assert rc == 0, out
    line = next(l for l in fixture.read(root, "etc/passwd").splitlines() if l.startswith("sam:"))
    assert ":Sam Taylor:/home/sam:/bin/bash" in line and int(line.split(":")[2]) >= 1000
    group = fixture.read(root, "etc/group")
    for g in ("sudo", "audio", "video", "netdev", "plugdev"):
        assert any(l.startswith(g + ":") and l.endswith("sam") or ",sam" in l and l.startswith(g + ":")
                   for l in group.splitlines()), g
    import hashlib
    assert "sam:%s" % hashlib.sha256(b"s3cret pass:with colon").hexdigest() in fixture.read(root, "etc/shadow")
    assert open(os.path.join(root, "var/lib/AccountsService/icons/sam"), "rb").read().startswith(b"<svg")
    assert "Icon=/var/lib/AccountsService/icons/sam" in fixture.read(root, "var/lib/AccountsService/users/sam")
    assert os.path.isfile(os.path.join(root, "home/sam/.face"))
    assert fixture.read(root, "home/sam/.config/kite/picture").strip() == "/usr/share/kite/avatars/cat.svg"
    import re
    assert re.search(r"^account sam 1001 /home/sam \d{4}-\d\d-\d\dT[\d:]+$",
                     fixture.read(root, "var/lib/kite/setup-records"), re.M)
    # no password on any command line
    for c in fixture.calls(tmp):
        assert not any("s3cret" in a for a in c["args"]), c


def test_user_again_with_another_name_replaces_it(tmp):
    root = prepared(tmp)
    assert apply(tmp, "user", "sam", "Sam Taylor", stdin="pw\n")[0] == 0
    rc, out = apply(tmp, "user", "samt", "Sam Taylor", stdin="pw2\n")
    assert rc == 0, out
    names = [l.split(":")[0] for l in fixture.read(root, "etc/passwd").splitlines()]
    assert "samt" in names and "sam" not in names and "old" in names
    assert not os.path.exists(os.path.join(root, "home/sam"))
    rec = fixture.read(root, "var/lib/kite/setup-records")
    assert "account samt " in rec and "account sam " not in rec
    # the same name again: kept, the full name changed
    rc, out = apply(tmp, "user", "samt", "Samuel Taylor", stdin="pw3\n")
    assert rc == 0, out
    assert ":Samuel Taylor:" in fixture.read(root, "etc/passwd")


def test_a_phone_never_ends_with_two_pins(tmp):
    """The home was encrypted with an earlier try's PIN and cannot be made again now: a password in
    /etc/shadow beside it would open nothing."""
    root = prepared(tmp)
    with open(os.path.join(tmp, "bin", "kite-crypt"), "w") as f:
        f.write("#!/bin/sh\ncase $1 in\n    status) printf 'encrypted=%s\\nopen=yes\\n' \"$(cat '" + tmp + "/state')\" ;;\n"
                "    auth) [ \"$(cat)\" = 204118 ] ;;\n    create) exit 4 ;;\nesac\n")
    os.chmod(f.name, 0o755)
    for state, pin, good, hashed in (("no", "951327", True, True), ("yes", "777123", False, True), ("yes", "204118", True, True)):
        with open(os.path.join(tmp, "state"), "w") as f:
            f.write(state)
        before = fixture.read(root, "etc/shadow")
        rc, out = apply(tmp, "user", "sam", "Sam Taylor", stdin=pin + "\n")
        assert (rc == 0) == good, (state, pin, out)
        assert ("sam:" in fixture.read(root, "etc/shadow")) == hashed
        if state == "yes":
            assert fixture.read(root, "etc/shadow") == before
        if not good:
            assert "could not be set" in out


def test_user_refusals(tmp):
    root = prepared(tmp)
    for args, stdin in ((["old", "Old"], "pw\n"), (["root", "R"], "pw\n"), (["_kitesetup", "S"], "pw\n"),
                        (["Sam", "Sam"], "pw\n"), (["9sam", "Sam"], "pw\n"), (["sam;id", "Sam"], "pw\n"),
                        (["sam", "Sam:Taylor"], "pw\n"), (["sam", ""], "pw\n"), (["sam", "Sam"], "\n"),
                        (["sam", "Sam", "/etc/shadow"], "pw\n"),
                        (["sam", "Sam", os.path.join(root, "usr/share/kite/avatars/../../../../etc/passwd")], "pw\n"),
                        (["a" * 33, "A"], "pw\n")):
        rc, out = apply(tmp, "user", *args, stdin=stdin)
        assert rc == 2, (args, out)
    assert "sam:" not in fixture.read(root, "etc/passwd")


def test_wifi_keyfile_keeps_odd_names_safe(tmp):
    root = prepared(tmp)
    odd = "Café \"Kopi\" $(id);\\ 'x' -n"
    rc, out = apply(tmp, "wifi", odd, "wpa-psk", stdin="pass word\\1\n")
    assert rc == 0, out
    folder = os.path.join(root, "etc/NetworkManager/system-connections")
    files = os.listdir(folder)
    assert len(files) == 1 and stat.S_IMODE(os.stat(os.path.join(folder, files[0])).st_mode) == 0o600
    text = open(os.path.join(folder, files[0]), encoding="utf-8").read()
    expected = ";".join(str(b) for b in odd.encode("utf-8"))
    assert "ssid=%s;" % expected in text
    assert "psk=pass\\sword\\\\1\n" in text and "key-mgmt=wpa-psk" in text
    up = [c for c in fixture.calls(tmp) if c["cmd"] == "nmcli" and "up" in c["args"]]
    assert up and not any("pass" in a for a in up[-1]["args"])
    # an open network has no security section; a hidden one says so
    rc, out = apply(tmp, "wifi", "Open Cafe", "none", "--hidden")
    assert rc == 0, out
    texts = [open(os.path.join(folder, f), encoding="utf-8").read() for f in os.listdir(folder)]
    opened = next(t for t in texts if "hidden=true" in t)
    assert "wifi-security" not in opened


def test_wifi_wrong_password_and_refusals(tmp):
    root = prepared(tmp)
    rc, out = apply(tmp, "wifi", "Home", "wpa-psk", stdin="wrongpassword\n")
    assert rc == 1 and "Check the password" in out, out
    # the same network again: the same file, now with the right password
    rc, out = apply(tmp, "wifi", "Home", "wpa-psk", stdin="rightpassword\n")
    assert rc == 0, out
    assert len(os.listdir(os.path.join(root, "etc/NetworkManager/system-connections"))) == 1
    for args, stdin in ((["x" * 33, "wpa-psk"], "password1\n"), (["Home", "wep"], "password1\n"),
                        (["Home", "wpa-psk"], "short\n"), (["", "none"], ""), (["Home"], "")):
        rc, out = apply(tmp, "wifi", *args, stdin=stdin)
        assert rc == 2, (args, out)


def test_extras_and_update(tmp):
    prepared(tmp)
    rc, out = apply(tmp, "extras", "kite-phone", "kite-notes")
    assert rc == 0 and "EXTRA kite-phone ok" in out and "EXTRA kite-notes ok" in out, out
    rc, out = apply(tmp, "extras", "kite-phone", "kite-firewall", env={"STANDIN_FAIL": "kite-firewall"})
    assert rc == 1 and "EXTRA kite-firewall failed" in out and "App Centre" in out, out
    for bad in (["vim"], ["kite-phone", "kite-phone"], [], ["--add"]):
        rc, out = apply(tmp, "extras", *bad)
        assert rc == 2, (bad, out)
    rc, out = apply(tmp, "update")
    assert rc == 0 and "kite-shell 2.1.71 -> 2.1.72" in out, out
    assert not [c for c in fixture.calls(tmp) if c["cmd"] == "kite-language"]


def test_the_languages_letters_come_with_the_first_update(tmp):
    prepared(tmp)
    assert apply(tmp, "locale", "en_GB.UTF-8", "de_DE.UTF-8")[0] == 0
    assert apply(tmp, "update")[0] == 0
    assert [c["args"] for c in fixture.calls(tmp) if c["cmd"] == "kite-language"] == \
        [["add", "--letters", "en_GB.UTF-8", "de_DE.UTF-8"]]


def test_signin_needs_the_account_and_enrols_it(tmp):
    prepared(tmp)
    rc, out = apply(tmp, "signin", "add", "face")
    assert rc == 2, out
    assert apply(tmp, "user", "sam", "Sam", stdin="pw\n")[0] == 0
    rc, out = apply(tmp, "signin", "add", "face")
    assert rc == 0 and "Scan complete" in out, out
    face = [c for c in fixture.calls(tmp) if c["cmd"] == "kite-face"][-1]
    assert face["args"] == ["add"] and int(face["sudo_uid"]) >= 1000
    rc, out = apply(tmp, "signin", "add", "fingerprint")
    assert rc == 0, out
    finger = [c for c in fixture.calls(tmp) if c["cmd"] == "fprintd-enroll"][-1]
    assert finger["args"] == ["-f", "right-index-finger", "sam"]
    assert apply(tmp, "signin", "use", "face", "lock", "on")[0] == 0
    assert [c for c in fixture.calls(tmp) if c["cmd"] == "kite-signin"][-1]["args"] == ["face", "lock", "on"]
    for bad in (["use", "face", "everywhere", "on"], ["use", "voice", "lock", "on"], ["add", "voice"]):
        assert apply(tmp, "signin", *bad)[0] == 2, bad


def test_finish_leaves_the_normal_login_screen_and_switches_setup_off(tmp):
    root = prepared(tmp)
    assert apply(tmp, "finish", "sam")[0] == 2          # no account made yet
    assert apply(tmp, "user", "sam", "Sam", stdin="pw\n")[0] == 0
    assert apply(tmp, "finish", "old")[0] == 2          # not the account setup made
    rc, out = apply(tmp, "finish", "sam")
    assert rc == 0, out
    # what a normal install has: no greetd file of our own, the drop-in naming the packaged one
    assert not os.path.exists(os.path.join(root, "etc/kite/greetd.toml"))
    dropin = fixture.read(root, "etc/systemd/system/greetd.service.d/kite.conf")
    assert "--config /usr/share/kite/shell/greetd.toml" in dropin
    assert not os.path.exists(os.path.join(root, "etc/sudoers.d/kite-setup"))
    assert not os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
    # no one-time login, no greetd restart: the app logs the account in through greetd
    assert not os.path.exists(os.path.join(root, "etc/systemd/system/multi-user.target.wants/kite-setup-cleanup.service"))
    assert not [c for c in fixture.calls(tmp) if c["cmd"] == "systemd-run"]
    # finished: everything is refused now
    assert apply(tmp, "hostname", "again")[0] == 1
    assert apply(tmp, "finish", "sam")[0] == 1


def test_cleanup_without_reset_changes_nothing(tmp):
    root = prepared(tmp)
    apply(tmp, "user", "sam", "Sam", stdin="pw\n")
    apply(tmp, "finish", "sam")
    rc, out = apply(tmp, "cleanup")
    assert rc == 0, out
    assert "sam:" in fixture.read(root, "etc/passwd")
    assert not os.path.exists(os.path.join(root, "etc/kite/greetd.toml"))


def test_mobile_data_of_a_phone(tmp):
    root = prepared(tmp)
    os.makedirs(os.path.join(root, "usr/share/mobile-broadband-provider-info"), exist_ok=True)
    with open(os.path.join(root, "usr/share/mobile-broadband-provider-info/serviceproviders.xml"), "w", encoding="utf-8") as f:
        f.write('<serviceproviders><country code="xx"><provider><name>Lantern</name><gsm><network-id mcc="001" mnc="02"/>'
                '<apn value="internet.lantern"><usage type="internet"/><username>web</username></apn></gsm></provider></country></serviceproviders>')
    folder = os.path.join(root, "etc/NetworkManager/system-connections")
    phone = os.path.isdir("/usr/lib/kite/mobile/phonesettings")     # (its list of access points is that package's)
    rc, out = apply(tmp, "mobile", "00102")
    assert rc == 0 and "Online" in out, out
    names = os.listdir(folder)
    text = fixture.read(root, "etc/NetworkManager/system-connections/" + names[0])
    assert len(names) == 1 and "id=Mobile data" in text and "type=gsm" in text and "home-only=true" in text and "metered=1" in text
    assert ("apn=internet.lantern" in text and "username=web" in text) if phone else "auto-config=true" in text
    assert apply(tmp, "mobile", "")[0] == 0 and os.listdir(folder) == names         # the same one again
    assert "auto-config=true" in fixture.read(root, "etc/NetworkManager/system-connections/" + names[0])
    for bad in ("1", "0010x", "00101; reboot"):
        assert apply(tmp, "mobile", bad)[0] == 2


def test_what_the_first_session_takes_over(tmp):
    root = prepared(tmp)
    assert apply(tmp, "choices", "checkins=rarely", "large-text=on", "calm=on")[0] == 0
    import json
    assert json.loads(fixture.read(root, "var/lib/kite/first-run.json")) == {"checkins": "rarely", "large-text": "on", "calm": "on"}
    assert apply(tmp, "choices", "updates=off")[0] == 2            # nobody would read it


def test_cleanup_leaves_the_setup_screen_alone(tmp):
    root = prepared(tmp)
    before = fixture.read(root, "etc/kite/greetd.toml")
    assert apply(tmp, "cleanup")[0] == 0
    assert fixture.read(root, "etc/kite/greetd.toml") == before


def test_reset_asks_then_removes_at_the_next_start(tmp):
    root = prepared(tmp)
    apply(tmp, "user", "sam", "Sam", stdin="pw\n")
    apply(tmp, "wifi", "Home", "wpa-psk", stdin="rightpassword\n")
    apply(tmp, "finish", "sam")
    rc, out = apply(tmp, "reset", stdin="no\n")
    assert rc == 1 and "Nothing was changed" in out and "sam (/home/sam)" in out and "Kept" in out, out
    assert not os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
    rc, out = apply(tmp, "reset", stdin="yes\n")
    assert rc == 0, out
    assert os.path.exists(os.path.join(root, "var/lib/kite/setup/pending"))
    assert "kite-setup-cage" in fixture.read(root, "etc/kite/greetd.toml")
    assert "sam:" in fixture.read(root, "etc/passwd")        # removed only at the next start
    rc, out = apply(tmp, "cleanup")
    assert rc == 0, out
    names = [l.split(":")[0] for l in fixture.read(root, "etc/passwd").splitlines()]
    assert "sam" not in names and "old" in names and "_kitesetup" in names
    assert not os.listdir(os.path.join(root, "etc/NetworkManager/system-connections"))
    assert "kite-setup-cage" in fixture.read(root, "etc/kite/greetd.toml")      # setup shows next
    signin_off = [c["args"] for c in fixture.calls(tmp) if c["cmd"] == "kite-signin"]
    assert ["face", "all", "off"] in signin_off and ["fingerprint", "all", "off"] in signin_off


def test_reset_refused_for_the_setup_account(tmp):
    prepared(tmp)
    env = fixture.helper_env(tmp)
    env["SUDO_USER"] = "_kitesetup"
    env["KITE_SETUP_ROOT"] = "/nonexistent"
    r = subprocess.run(["python3", fixture.HELPER, "reset"], env=env, input=b"yes\n", stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    assert r.returncode != 0


def test_a_missing_stand_in_is_an_error_not_the_real_program(tmp):
    root = setup_tmp(tmp)
    os.remove(os.path.join(tmp, "bin", "useradd"))
    rc, out = apply(tmp, "prepare")
    assert rc == 2 and "no stand-in for useradd" in out, out
    assert "_kitesetup" not in fixture.read(root, "etc/passwd")


def test_cli_wrapper_and_cage_script():
    cli = os.path.join(fixture.PKG, "usr/bin/kite-setup")
    r = subprocess.run(["sh", cli, "--help"], stdout=subprocess.PIPE)
    assert r.returncode == 0 and b"--reset" in r.stdout
    assert subprocess.run(["sh", cli, "--bogus"], stderr=subprocess.DEVNULL).returncode == 2
    cage = os.path.join(fixture.SETUP, "kite-setup-cage")
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".kb", delete=False) as f:
        f.write('XKBMODEL="pc105"\nXKBLAYOUT="gb,us"\nXKBVARIANT=",dvorak"\nXKBOPTIONS="grp:alt_shift_toggle"\n'
                'XKBLAYOUT_EVIL="$(id)"\n')
    env = dict(os.environ, KITE_KEYBOARD_FILE=f.name)
    r = subprocess.run(["sh", cage, "--print"], env=env, stdout=subprocess.PIPE)
    os.remove(f.name)
    out = r.stdout.decode()
    assert "XKB_DEFAULT_LAYOUT=gb,us" in out and "XKB_DEFAULT_VARIANT=,dvorak" in out, out
    assert "XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle" in out and "cage -s -d -- /usr/lib/kite/setup/kite-setup" in out


def test_units_and_package():
    unit = open(os.path.join(fixture.PKG, "usr/lib/systemd/system/kite-setup-cleanup.service")).read()
    assert "Before=greetd.service" in unit and "ExecStart=/usr/lib/kite/setup/kite-setup-apply cleanup" in unit
    assert "Type=oneshot" in unit and "one-time" not in unit
    for d in ("pipewire.service.d", "pipewire.socket.d", "pipewire-pulse.service.d", "pipewire-pulse.socket.d",
              "wireplumber.service.d"):
        assert "ConditionUser=!_kitesetup" in open(os.path.join(fixture.PKG, "usr/lib/systemd/user", d,
                                                               "kite-setup.conf")).read()
    control = open(os.path.join(fixture.PKG, "DEBIAN/control")).read()
    # first-start setup came with kite-shell 2.1.72: any version from there up
    version = re.search(r"^Version: ([0-9.]+)$", control, re.M).group(1)
    assert tuple(int(x) for x in version.split(".")) >= (2, 1, 72), version
    for name in ("kite-setup", "kite-setup-apply", "kite-setup-cage"):
        assert os.access(os.path.join(fixture.SETUP, name), os.X_OK), name


def standin(tmp, *argv):
    """Run a stand-in program by hand (someone changing the accounts later)."""
    env = fixture.helper_env(tmp)
    r = subprocess.run([os.path.join(tmp, "bin", argv[0])] + list(argv[1:]), env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert r.returncode == 0, r.stdout


def made_and_finished(tmp):
    root = prepared(tmp)
    assert apply(tmp, "user", "sam", "Sam", stdin="pw\n")[0] == 0
    assert apply(tmp, "finish", "sam")[0] == 0
    return root


def test_reset_keeps_a_later_account_that_took_the_name(tmp):
    root = made_and_finished(tmp)
    # sam is removed by hand; later a new "sam" (another uid) is made
    standin(tmp, "userdel", "--remove", "sam")
    standin(tmp, "useradd", "--create-home", "--comment", "Someone Else", "dummy")
    standin(tmp, "useradd", "--create-home", "--comment", "New Sam", "sam")
    os.makedirs(os.path.join(root, "home/sam/Documents"), exist_ok=True)
    uid = int(next(l for l in fixture.read(root, "etc/passwd").splitlines() if l.startswith("sam:")).split(":")[2])
    assert uid != 1001
    rc, out = apply(tmp, "reset", stdin="yes\n")
    assert rc == 0, out
    assert "Not removed: sam is not the account setup made any more" in out, out
    assert "removed then" not in out
    assert "account " not in (fixture.read(root, "var/lib/kite/setup-remove"))
    rc, out = apply(tmp, "cleanup")
    assert rc == 0, out
    assert ":New Sam:/home/sam:" in fixture.read(root, "etc/passwd")
    assert os.path.isdir(os.path.join(root, "home/sam/Documents"))
    removals = [c for c in fixture.calls(tmp) if c["cmd"] == "userdel" and c["args"] == ["--remove", "sam"]]
    assert len(removals) == 1, removals         # only the removal by hand above


def test_cleanup_checks_again_at_the_next_start(tmp):
    """Reset listed sam; before the restart sam was replaced by another
    account of the same name: cleanup keeps it."""
    root = made_and_finished(tmp)
    rc, out = apply(tmp, "reset", stdin="yes\n")
    assert rc == 0 and "sam (/home/sam)" in out, out
    standin(tmp, "userdel", "--remove", "sam")
    standin(tmp, "useradd", "--create-home", "--comment", "Another", "x1")
    standin(tmp, "useradd", "--create-home", "--comment", "Other Sam", "sam")
    rc, out = apply(tmp, "cleanup")
    assert rc == 0 and "Kept sam" in out, out
    assert ":Other Sam:/home/sam:" in fixture.read(root, "etc/passwd")


def test_same_uid_but_another_home_is_kept(tmp):
    root = made_and_finished(tmp)
    lines = fixture.read(root, "etc/passwd").replace(":Sam:/home/sam:", ":Sam:/home/elsewhere:")
    fixture.write(os.path.join(root, "etc/passwd"), lines)
    rc, out = apply(tmp, "reset", stdin="yes\n")
    assert rc == 0 and "Not removed: sam" in out, out
    assert apply(tmp, "cleanup")[0] == 0
    assert "sam:" in fixture.read(root, "etc/passwd")


def test_a_name_reused_during_setup_is_not_setups(tmp):
    """While setup is pending, an account of the recorded name with another
    uid is not "the account setup made": sign-in, finish and replacing it
    are refused or leave it alone."""
    root = prepared(tmp)
    assert apply(tmp, "user", "sam", "Sam", stdin="pw\n")[0] == 0
    standin(tmp, "userdel", "--remove", "sam")
    standin(tmp, "useradd", "--create-home", "--comment", "Another", "x1")
    standin(tmp, "useradd", "--create-home", "--comment", "Other Sam", "sam")
    assert apply(tmp, "signin", "add", "face")[0] == 2
    assert apply(tmp, "finish", "sam")[0] == 2
    rc, out = apply(tmp, "user", "sam", "Sam", stdin="pw\n")
    assert rc == 2 and "used already" in out, out
    rc, out = apply(tmp, "user", "samuel", "Sam", stdin="pw\n")
    assert rc == 0, out
    assert ":Other Sam:/home/sam:" in fixture.read(root, "etc/passwd")


def test_cleanup_ignores_what_setup_did_not_record(tmp):
    root = made_and_finished(tmp)
    fixture.write(os.path.join(root, "var/lib/kite/setup-remove"), "account old 1000 /home/old -\n"
                  "wifi 00000000-0000-0000-0000-000000000000\n")
    rc, out = apply(tmp, "cleanup")
    assert rc == 0, out
    assert "old:" in fixture.read(root, "etc/passwd") and "sam:" in fixture.read(root, "etc/passwd")
