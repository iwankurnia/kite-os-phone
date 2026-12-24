"""Signing in with a finger or a face on the Wayland desktop: kite-signin's
PAM edits for greetd and the lock screen, what the lock and login screens
read from them, and the lock screen's own PAM conversation (pamconv)
against real Linux-PAM with stand-in modules (pam_exec)."""
import importlib.machinery
import importlib.util
import os
import shutil
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)

from kitelock import pamconv, signin  # noqa: E402

GREETD = "#%PAM-1.0\n@include login\n\n-auth        optional        pam_gnome_keyring.so\n" \
         "-session     optional        pam_gnome_keyring.so auto_start\n"
LIGHTDM = "#%PAM-1.0\nauth    requisite       pam_nologin.so\n@include common-auth\n@include common-account\n"


def load_tool(tmp_path, monkeypatch):
    pam = tmp_path / "pam.d"
    vendor = tmp_path / "vendor"
    configs = tmp_path / "pam-configs"
    for d in (pam, vendor, configs):
        d.mkdir()
    (configs / "fprintd").write_text("Name: Fingerprint authentication\n")
    (configs / "howdy").write_text("Auth:\n\t[success=end default=ignore]\t/lib/security/pam_howdy.so\n")
    (pam / "greetd").write_text(GREETD)
    shutil.copy(os.path.join(PKG, "etc", "pam.d", "kite-lock-signin"), str(pam / "kite-lock-signin"))
    (pam / "lightdm").write_text(LIGHTDM)
    for name, value in (("KITE_PAM_DIR", pam), ("KITE_PAM_VENDOR", vendor), ("KITE_PAM_CONFIGS", configs)):
        monkeypatch.setenv(name, str(value))
    monkeypatch.setenv("KITE_IR_LIGHT", str(tmp_path / "no-such-tool"))              # never this computer's camera
    path = os.path.join(PKG, "usr", "lib", "kite", "kite-signin")
    loader = importlib.machinery.SourceFileLoader("kite_signin_under_test", path)
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    calls = []
    run = module.subprocess.CompletedProcess
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: calls.append(a) or run(a, 1))   # never pam-auth-update
    return module, pam


def test_login_block_goes_before_the_login_stack_with_nologin(tmp_path, monkeypatch):
    tool, pam = load_tool(tmp_path, monkeypatch)
    assert tool.switch("fingerprint", "login", True) == 0
    rows = (pam / "greetd").read_text().split("\n")
    begin = rows.index(tool.BEGIN)
    assert rows[begin + 1] == "auth\trequisite\tpam_nologin.so"         # never skipped by a finger
    assert rows[begin + 2] == "auth\tsufficient\tpam_fprintd.so max-tries=1 timeout=10"
    assert rows[begin + 3] == tool.END
    assert rows[begin + 4] == "@include login"                         # the password stack follows
    assert tool.state()[("fingerprint", "login")] is True
    assert tool.switch("fingerprint", "login", False) == 0
    assert (pam / "greetd").read_text() == GREETD                       # as Debian shipped it


def test_lock_block_goes_before_pam_deny_and_comes_off_cleanly(tmp_path, monkeypatch):
    tool, pam = load_tool(tmp_path, monkeypatch)
    shipped = (pam / "kite-lock-signin").read_text()
    assert signin.lock_methods(str(pam)) == set()
    assert tool.switch("face", "lock", True) == 0
    assert tool.switch("fingerprint", "lock", True) == 0
    text = (pam / "kite-lock-signin").read_text()
    assert text.index("pam_howdy.so") < text.index("pam_fprintd.so") < text.index("pam_deny.so")
    assert "pam_nologin" not in text
    assert signin.lock_methods(str(pam)) == {"face", "fingerprint"}
    tool.switch("face", "lock", False)
    tool.switch("fingerprint", "lock", False)
    assert (pam / "kite-lock-signin").read_text() == shipped


def test_off_also_clears_the_x11_desktops_file_and_migrate_carries_ticks(tmp_path, monkeypatch):
    tool, pam = load_tool(tmp_path, monkeypatch)
    # a block the X11 desktop's kite-signin wrote into lightdm
    (pam / "lightdm").write_text(tool.with_block(LIGHTDM, "lightdm", {"fingerprint"}))
    assert tool.state()[("fingerprint", "login")] is False              # the new place is not on by itself
    assert tool.migrate() == 0
    assert tool.state()[("fingerprint", "login")] is True
    assert tool.state()[("face", "login")] is False                     # nothing more than was ticked
    tool.switch("fingerprint", "login", False)
    assert (pam / "lightdm").read_text() == LIGHTDM
    assert (pam / "greetd").read_text() == GREETD


POLKIT = "#%PAM-1.0\n@include common-auth\n@include common-account\n@include common-password\n"


def test_refresh_adds_the_skip_lines_to_an_old_admin_block(tmp_path, monkeypatch):
    """An upgrade (kite-shell's postinst): a polkit-1 block written before the
    "Use your password instead" lines gets them, for the methods already on,
    and nothing else changes."""
    tool, pam = load_tool(tmp_path, monkeypatch)
    (tmp_path / "vendor" / "polkit-1").write_text(POLKIT)
    (pam / "sudo").write_text("#%PAM-1.0\n@include common-auth\n@include common-account\n")
    assert tool.refresh() == []                                          # nothing on: nothing changes
    assert not (pam / "polkit-1").exists()
    assert tool.switch("face", "admin", True) == 0 and tool.switch("fingerprint", "admin", True) == 0
    today = (pam / "polkit-1").read_text()
    sudo = (pam / "sudo").read_text()
    assert today.count("kite-auth-notice skip-") == 2
    old = "\n".join(row for row in today.split("\n") if "skip-" not in row)
    (pam / "polkit-1").write_text(old)                                   # as an earlier kite-signin left it
    os.chmod(str(pam / "polkit-1"), 0o644)
    assert tool.refresh() == [str(pam / "polkit-1")]
    assert (pam / "polkit-1").read_text() == today
    assert oct(os.stat(str(pam / "polkit-1")).st_mode)[-3:] == "644"
    assert (pam / "sudo").read_text() == sudo                            # already in today's form
    assert tool.refresh() == []                                          # idempotent
    text = (pam / "polkit-1").read_text()
    assert text.index(tool.END) < text.index("@include common-auth")     # the password path stays
    assert tool.state()[("face", "admin")] and tool.state()[("fingerprint", "admin")]


def with_light(tool, monkeypatch, needed=True):
    """This computer's camera needs (or not) to be told to light up."""
    class Done:
        returncode = 0 if needed else 1
    monkeypatch.setattr(tool.subprocess, "run", lambda *a, **k: Done())


def test_infrared_light_goes_on_just_before_the_face_and_is_ignored_by_pam(tmp_path, monkeypatch):
    tool, pam = load_tool(tmp_path, monkeypatch)
    (tmp_path / "vendor" / "polkit-1").write_text(POLKIT)
    (pam / "sudo").write_text("#%PAM-1.0\n@include common-auth\n@include common-account\n")
    with_light(tool, monkeypatch)
    for place in ("login", "lock", "admin"):
        assert tool.switch("face", place, True) == 0 and tool.switch("fingerprint", place, True) == 0
    for name in ("greetd", "kite-lock-signin", "sudo", "polkit-1"):
        rows = (pam / name).read_text().split("\n")
        light = [i for i, row in enumerate(rows) if "kite-ir-light" in row]
        assert len(light) == 1, name                                     # for the face, not for the finger
        assert rows[light[0]] == "auth\t[default=ignore]\tpam_exec.so quiet /usr/lib/kite/kite-ir-light"
        assert "pam_howdy.so" in rows[light[0] + 1], name
    # "Use your password instead" still jumps over the whole method: the
    # line it lands on is the next method's (or the block's end)
    rows = (pam / "polkit-1").read_text().split("\n")
    for method, jump in (("face", 5), ("fingerprint", 4)):
        at = next(i for i, row in enumerate(rows) if row.endswith("skip-" + method))
        assert "[success=%d default=ignore]" % jump in rows[at]
        assert rows[at + jump].endswith(method + "-failed")
    assert tool.state()[("face", "admin")] and tool.refresh() == []
    for place in ("login", "lock", "admin"):
        tool.switch("face", place, False)
        tool.switch("fingerprint", place, False)
    assert (pam / "greetd").read_text() == GREETD


def test_no_light_line_where_the_camera_does_not_need_it(tmp_path, monkeypatch):
    tool, pam = load_tool(tmp_path, monkeypatch)
    with_light(tool, monkeypatch, needed=False)
    assert tool.switch("face", "lock", True) == 0
    assert "kite-ir-light" not in (pam / "kite-lock-signin").read_text()


def test_refresh_never_drops_a_method_whose_module_is_gone(tmp_path, monkeypatch):
    tool, pam = load_tool(tmp_path, monkeypatch)
    (tmp_path / "vendor" / "polkit-1").write_text(POLKIT)
    assert tool.switch("face", "admin", True) == 0
    old = "\n".join(row for row in (pam / "polkit-1").read_text().split("\n") if "skip-" not in row)
    (pam / "polkit-1").write_text(old)
    (tmp_path / "pam-configs" / "howdy").unlink()                        # Howdy removed since
    assert tool.refresh() == []
    assert (pam / "polkit-1").read_text() == old


def test_postinst_refreshes_only_an_old_polkit_block():
    with open(os.path.join(PKG, "DEBIAN", "postinst"), encoding="utf-8") as f:
        post = f.read()
    at = post.index("kite-signin --refresh")
    guard = post[post.rindex("if [", 0, at):at]
    assert "/etc/pam.d/polkit-1" in post[post.rindex("pk=", 0, at):at]
    assert "grep -q '^# KiteOS sign-in (kite-signin): begin'" in guard   # a block is there
    assert "! grep -q 'kite-auth-notice skip-'" in guard                 # without the skip lines
    assert post.index('if [ "$1" = configure ]') < at


def test_postinst_gives_face_sign_in_the_light_line_only_where_needed():
    with open(os.path.join(PKG, "DEBIAN", "postinst"), encoding="utf-8") as f:
        post = f.read()
    part = post[post.index("# Face sign-in switched on before KiteOS knew"):]
    part = part[:part.index("\n    fi\n")]
    assert "kite-ir-light --needed" in part[:part.index("for f in")]      # this computer's camera first
    for name in ("greetd", "kite-lock-signin", "sudo", "sudo-i", "polkit-1"):
        assert name in part
    assert part.index("pam_howdy") < part.index("! grep -qs 'kite-ir-light'") < part.index("kite-signin --refresh")


def test_kind_of_messages():
    assert signin.kind_of("Place your right index finger on the fingerprint reader") == "fingerprint"
    assert signin.kind_of("Swipe your right index finger across the fingerprint reader") == "fingerprint"
    assert signin.kind_of("Attempting facial authentication") == "face"
    assert signin.kind_of("Password: ") is None
    assert signin.kind_of("Hello", {"face"}) == "face"
    assert signin.is_failure("Failed to match fingerprint")
    assert signin.is_failure("Failure, timeout reached")
    assert not signin.is_failure("Place your finger on the reader")


# ---------------------------------------------------------- pamconv, real PAM --
def pam_service(tmp_path, script_text, exit_code, expose=False):
    script = tmp_path / "stand-in"
    script.write_text("#!/bin/sh\n%s\nexit %d\n" % (script_text, exit_code))
    script.chmod(0o755)
    conf = tmp_path / "conf"
    conf.mkdir(exist_ok=True)
    (conf / "test-signin").write_text(
        "auth sufficient pam_exec.so %s %s\nauth required pam_deny.so\naccount required pam_permit.so\n"
        % ("expose_authtok" if expose else "stdout", script))
    return str(conf)


needs_pam = pytest.mark.skipif(not os.path.exists("/usr/lib/x86_64-linux-gnu/security/pam_exec.so")
                               and not os.path.exists("/lib/x86_64-linux-gnu/security/pam_exec.so"),
                               reason="Linux-PAM's pam_exec is not here")


@needs_pam
def test_pamconv_shows_messages_and_lets_in(tmp_path):
    conf = pam_service(tmp_path, "echo 'Place your right index finger on the fingerprint reader'", 0)
    seen = []
    ok, code = pamconv.authenticate("test-signin", "root", lambda kind, text: seen.append((kind, text)),
                                    confdir=conf)
    assert ok and code == 0
    assert ("info", "Place your right index finger on the fingerprint reader") in seen


@needs_pam
def test_pamconv_no_match_is_refused(tmp_path):
    conf = pam_service(tmp_path, "echo 'Failed to match fingerprint'", 1)
    ok, code = pamconv.authenticate("test-signin", "root", lambda *_: None, confdir=conf)
    assert not ok and code != 0


@needs_pam
def test_pamconv_never_answers_a_password_prompt(tmp_path):
    # a module that wants the password (expose_authtok asks for it) gets none
    conf = pam_service(tmp_path, "cat >/dev/null", 0, expose=True)
    asked = []
    ok, _code = pamconv.authenticate("test-signin", "root", lambda *_: None, confdir=conf)
    assert not ok
    ok, _code = pamconv.authenticate("test-signin", "root", lambda *_: None,
                                     answer=lambda text, secret: asked.append(text) or None, confdir=conf)
    assert not ok and asked


@needs_pam
@pytest.mark.parametrize("face, light, skip, lets_in, ran", [
    (0, 0, False, True, ["light", "face"]),             # a match signs in
    (0, 1, False, True, ["light", "face"]),             # the light's own trouble does not matter
    (1, 0, False, False, ["light", "face"]),            # the light going on never signs anybody in
    (1, 1, False, False, ["light", "face"]),
    (0, 0, True, False, []),                            # "Use your password instead": neither is run
])
def test_password_prompt_block_with_the_light_in_real_pam(tmp_path, monkeypatch, face, light, skip, lets_in, ran):
    """polkit-1's block as kite-signin writes it, with stand-ins for Howdy,
    the light and the card; pam_deny stands where the password is asked for."""
    tool, _pam = load_tool(tmp_path, monkeypatch)
    with_light(tool, monkeypatch)
    log = tmp_path / "ran"
    for name, body in (("face", "echo face >> %s; exit %d" % (log, face)),
                       ("light", "echo light >> %s; exit %d" % (log, light)),
                       ("notice", "case $1 in skip-*) exit %d ;; esac; exit 0" % (0 if skip else 1))):
        (tmp_path / name).write_text("#!/bin/sh\n" + body + "\n")
        (tmp_path / name).chmod(0o755)
    text = tool.with_block("#%PAM-1.0\n@include common-auth\naccount required pam_permit.so\n", "polkit-1", {"face"})
    for old, new in (("@include common-auth", "auth required pam_deny.so"), (tool.NOTICE, str(tmp_path / "notice")),
                     (tool.LIGHT, str(tmp_path / "light")),
                     ("/lib/security/pam_howdy.so", "pam_exec.so quiet %s" % (tmp_path / "face"))):
        assert old in text
        text = text.replace(old, new)
    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "test-signin").write_text(text)
    ok, _code = pamconv.authenticate("test-signin", "root", lambda *_: None, confdir=str(conf))
    assert ok is lets_in
    assert (log.read_text().split() if log.exists() else []) == ran
