"""The login screen's GTK-free parts: greetd's IPC (framing and the login
conversation, against a pretend greetd), the session list, the cage wrapper."""
import io
import os
import socket
import struct
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)
sys.path.insert(0, HERE)

from kitelock import greetd, sessions  # noqa: E402
from test_greeter_mockgreetd import MockGreetd  # noqa: E402


# -------------------------------------------------------------- framing --
def test_pack_is_native_length_then_json():
    data = greetd.pack({"type": "create_session", "username": "kite"})
    (length,) = struct.unpack("=I", data[:4])
    assert length == len(data) - 4
    assert data[4:] == b'{"type":"create_session","username":"kite"}'


def test_unpack_round_trip_and_errors():
    stream = io.BytesIO(greetd.pack({"type": "success"}) + greetd.pack({"type": "error", "error_type": "auth_error"}))
    assert greetd.unpack(stream.read) == {"type": "success"}
    assert greetd.unpack(stream.read)["error_type"] == "auth_error"
    with pytest.raises(greetd.GreetdError):
        greetd.unpack(stream.read)                      # end of stream
    for bad in (struct.pack("=I", 10) + b"abc",          # cut short
                struct.pack("=I", 3) + b"{x}",           # not JSON
                struct.pack("=I", 2) + b"[]",            # no type
                struct.pack("=I", greetd.MAX_MESSAGE + 1)):
        with pytest.raises(greetd.GreetdError):
            greetd.unpack(io.BytesIO(bad).read)


def test_prompt_label():
    assert greetd.prompt_label("Password: ") == "Password"
    assert greetd.prompt_label("Verification code:") == "Verification code"
    assert greetd.prompt_label("") == "Password"


# --------------------------------------------------------- conversation --
@pytest.fixture
def mock(tmp_path):
    m = MockGreetd(str(tmp_path / "greetd.sock")).start()
    yield m
    m.stop()


def login(mock):
    return greetd.Login(greetd.Client(mock.path))


def test_password_login_and_start(mock):
    l = login(mock)
    step = l.begin("kite")
    assert step.kind == "ask" and step.secret and greetd.prompt_label(step.text) == "Password"
    assert l.answer("kite").kind == "ready"
    step = l.start(["/usr/lib/kite/shell/kite-session"], ["XDG_SESSION_TYPE=wayland"])
    assert step.kind == "started"
    assert mock.started == ("kite", ["/usr/lib/kite/shell/kite-session"], ["XDG_SESSION_TYPE=wayland"])


def test_wrong_password_fails_and_a_fresh_attempt_works(mock):
    l = login(mock)
    l.begin("kite")
    step = l.answer("wrong")
    assert step.kind == "failed" and step.text == greetd.WRONG
    assert ("cancel_session", {}) in mock.log
    assert mock.started is None
    assert l.begin("kite").kind == "ask"
    assert l.answer("kite").kind == "ready"


def test_never_started_without_authentication(mock):
    l = login(mock)
    l.begin("kite")
    step = l.start(["sh"])
    assert step.kind == "failed" and mock.started is None


def test_multi_step_conversation_collects_notes(mock):
    l = login(mock)
    assert l.begin("twostep").kind == "ask"
    step = l.answer("pw")
    assert step.kind == "ask" and step.secret is False and greetd.prompt_label(step.text) == "Code"
    assert step.notes == [("A code has been sent to your phone.", False)]
    assert l.answer("123456").kind == "ready"


def test_a_wrong_code_is_not_called_a_wrong_password(mock):
    l = login(mock)
    l.begin("twostep")
    l.answer("pw")
    assert l.answer("000000").text == greetd.WRONG_ANSWER
    l.begin("twostep")
    assert l.answer("no").text == greetd.WRONG


def test_no_password_account(mock):
    l = login(mock)
    step = l.begin("nopass")
    assert step.kind == "ready" and not l.asked
    assert l.start(["sh"]).kind == "started"


def test_unknown_person_is_just_a_wrong_password(mock):
    l = login(mock)
    assert l.begin("nobody-here").kind == "ask"
    assert l.answer("x").text == greetd.WRONG


def test_begin_cancels_an_open_attempt(mock):
    l = login(mock)
    l.begin("kite")
    assert l.begin("twostep").kind == "ask"     # no "already being configured" error
    kinds = [k for k, _ in mock.log]
    assert kinds == ["create_session", "cancel_session", "create_session"]


def test_passwords_are_not_in_the_request_log(mock):
    l = login(mock)
    l.begin("kite")
    l.answer("kite")
    assert ("post_auth_message_response", {"response": "***"}) in mock.log


def test_broken_connection_raises_greetd_error(tmp_path):
    with pytest.raises(greetd.GreetdError):
        greetd.Login(greetd.Client(str(tmp_path / "none.sock"))).begin("kite")
    a, b = socket.socketpair()
    b.close()
    with pytest.raises(greetd.GreetdError):
        greetd.Client(sock=a).call("create_session", username="kite")


def test_no_socket_named():
    with pytest.raises(greetd.GreetdError):
        greetd.Client(path="").connect()


# ------------------------------------------------------------- sessions --
def write(folder, name, text):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


def test_session_list(tmp_path):
    d = tmp_path / "wayland-sessions"
    write(d, "kite.desktop", "[Desktop Entry]\nName=KiteOS (Wayland)\nExec=/usr/lib/kite/shell/kite-session\n"
                             "TryExec=wayfire\nType=Application\nDesktopNames=KiteOS\n")
    write(d, "labwc.desktop", "[Desktop Entry]\nName=labwc\nExec=labwc %U\nDesktopNames=labwc;wlroots;\n")
    write(d, "hidden.desktop", "[Desktop Entry]\nName=Hidden\nExec=x\nNoDisplay=true\n")
    write(d, "missing.desktop", "[Desktop Entry]\nName=Gone\nExec=gone\nTryExec=gone\n")
    write(d, "noexec.desktop", "[Desktop Entry]\nName=Nothing\n")
    write(d, "aaa.desktop", "[Other]\nExec=x\n[Desktop Entry]\nName=Alpha\nExec='/opt/a b/run' --flag\n")
    write(d, "README", "not a session")
    found = sessions.load((str(d),), which=lambda name: name != "gone")
    assert [s.id for s in found] == ["kite", "aaa", "labwc"]
    assert found[1].command == ["/opt/a b/run", "--flag"]
    assert found[2].command == ["labwc"]
    assert sessions.environment(found[2]) == ["XDG_SESSION_TYPE=wayland", "XDG_SESSION_DESKTOP=labwc",
                                              "XDG_CURRENT_DESKTOP=labwc:wlroots"]


def test_session_list_first_directory_wins_and_missing_dirs(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write(a, "x.desktop", "[Desktop Entry]\nName=From A\nExec=a\n")
    write(b, "x.desktop", "[Desktop Entry]\nName=From B\nExec=b\n")
    found = sessions.load((str(tmp_path / "none"), str(a), str(b)), which=lambda n: True)
    assert [s.name for s in found] == ["From A"]


# --------------------------------------------------------- cage wrapper --
CAGE = os.path.join(SHELL, "kite-greeter-cage")


def test_cage_wrapper_passes_the_keyboard_layout(tmp_path):
    kb = tmp_path / "keyboard"
    kb.write_text('# KEYBOARD CONFIGURATION FILE\nXKBMODEL="pc105"\nXKBLAYOUT="gb,us"\nXKBVARIANT=""\n'
                  'XKBOPTIONS="grp:alt_shift_toggle"\nXKBLAYOUT="$(touch %s)"\n' % (tmp_path / "ran"))
    env = {"PATH": os.environ["PATH"], "KITE_KEYBOARD_FILE": str(kb)}
    out = subprocess.run(["sh", CAGE, "--print"], env=env, stdout=subprocess.PIPE, universal_newlines=True).stdout
    assert "XKB_DEFAULT_LAYOUT=gb,us" in out
    assert "XKB_DEFAULT_MODEL=pc105" in out
    assert "XKB_DEFAULT_OPTIONS=grp:alt_shift_toggle" in out
    assert "XKB_DEFAULT_VARIANT" not in out
    assert "cage -s -d -- /usr/lib/kite/shell/kite-greeter" in out
    assert not (tmp_path / "ran").exists()


def test_cage_wrapper_without_keyboard_file(tmp_path):
    env = {"PATH": os.environ["PATH"], "KITE_KEYBOARD_FILE": str(tmp_path / "none")}
    out = subprocess.run(["sh", CAGE, "--print"], env=env, stdout=subprocess.PIPE, universal_newlines=True).stdout
    assert out.strip() == "cage -s -d -- /usr/lib/kite/shell/kite-greeter"
