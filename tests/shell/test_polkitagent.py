"""KiteOS's own polkit agent (kiteshell/polkitagent.py, A1-20): the words of
the prompt, who is asking, who may allow it, and that MATE's agent is gone
from the session. Only the logic; no screen, no polkitd."""
import collections
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import polkitagent as pa  # noqa: E402

PW = collections.namedtuple("PW", "pw_name pw_uid pw_gecos pw_dir")
GR = collections.namedtuple("GR", "gr_mem")


# ---------------------------------------------------------------- the heading
@pytest.mark.parametrize("action,message,want", [
    ("org.freedesktop.timedate1.set-timezone", "Authentication is required to set the system timezone.",
     "Settings wants to change the time zone"),
    ("org.freedesktop.timedate1.set-time", "Authentication is required to set the system time.",
     "Settings wants to change the date and time"),
    ("org.freedesktop.NetworkManager.settings.modify.system",
     "System policy prevents modification of network settings for all users",
     "Settings wants to change a network for everyone on this computer"),
    ("org.freedesktop.NetworkManager.wifi.scan", "System policy prevents Wi-Fi scans",
     "Settings wants to change the network settings"),
    ("org.kiteos.power", "Changing the power mode needs your password",
     "Settings wants to change the power mode"),
])
def test_heading_for_known_actions(action, message, want):
    assert pa.heading("Settings", pa.phrase(action, message)) == want


def test_longest_prefix_wins():
    assert pa.phrase("org.freedesktop.NetworkManager.settings.modify.own", "") == "change your network settings"
    assert pa.phrase("org.freedesktop.udisks2.loop-setup", "") == "change a drive"
    assert pa.phrase("org.freedesktop.login1.reboot", "") == "restart the computer"


@pytest.mark.parametrize("message,want", [
    ("Authentication is required to set the system timezone.", "set the system timezone"),
    ("Authentication is needed to run `/bin/true' as the super user", "run `/bin/true' as an administrator"),
    ("Changing the graphics driver needs your password", "change the graphics driver"),
    ("Installing firmware needs your password", "install firmware"),
    ("Authentication is required to configure the VPN connection.", "configure the VPN connection"),
    ("Authentication is required to change GNOME settings", "change GNOME settings"),
    ("Privileges are required to mount a drive.", "mount a drive"),
    ("System policy prevents modification of network settings for all users", None),
    ("", None),
    ("Frobnicating the widget needs your password", None),
])
def test_message_phrase(message, want):
    assert pa.message_phrase(message) == want


def test_unknown_action_uses_the_message_then_a_general_line():
    assert pa.phrase("com.example.backup.start", "Authentication is required to start a backup.") == \
        "start a backup"
    assert pa.phrase("com.example.thing", "System policy prevents that") == pa.GENERIC
    assert pa.heading(None, pa.GENERIC) == "An app wants to make changes to this computer"


def test_pkexec_names_the_program():
    msg = "Authentication is needed to run `/usr/bin/gparted' as the super user"
    assert pa.program_of(msg) == "/usr/bin/gparted"
    assert pa.phrase("org.freedesktop.policykit.exec", msg) == "run the program \u201cgparted\u201d as an administrator"
    named = pa.phrase("org.freedesktop.policykit.exec", msg, name_of=lambda p: "GParted")
    assert pa.heading("Terminal", named) == "Terminal wants to run GParted as an administrator"
    assert pa.program_of("", {"program": "/usr/bin/x"}) == "/usr/bin/x"
    assert pa.phrase("org.freedesktop.policykit.exec", "") == "run a program as an administrator"


def test_every_kiteos_action_has_words():
    folders = [os.path.join(REPO, "packages", p, "usr", "share", "polkit-1", "actions")
               for p in ("kite-shell", "kite-system")]
    ids = []
    for folder in folders:
        for name in os.listdir(folder):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                for line in f:
                    if '<action id="' in line:
                        ids.append(line.split('"')[1])
    assert ids
    for action in ids:
        assert pa.phrase(action, "") != pa.GENERIC, action


# ---------------------------------------------------------------- who is asking
def test_app_found_through_shells_and_interpreters():
    chain = [["bash"], ["/usr/bin/python3", "/usr/lib/kite/apps/kite-terminal"], ["wayfire"]]
    assert pa.app_from_chain(chain, {}) ["name"] == "Terminal"
    chain = [["python3", "-u", "/usr/lib/kite/shell/kite-settings", "datetime"]]
    app = pa.app_from_chain(chain, {})
    assert app["name"] == "Settings" and app["program"] == "/usr/lib/kite/shell/kite-settings datetime"


def test_app_from_desktop_files_and_unknown_names():
    index = {"gparted": ("GParted", "gparted")}
    assert pa.app_from_chain([["sudo"], ["/usr/sbin/gparted"]], index) == \
        {"name": "GParted", "icon": "gparted", "program": "/usr/sbin/gparted"}
    assert pa.app_from_chain([["/opt/my-tool"]], {})["name"] == "My tool"
    assert pa.app_from_chain([["sh", "-c", "x"], ["kite-session"], ["foot"]], {})["name"] is None


def test_command_typed_in_a_terminal_is_put_down_to_the_terminal():
    chain = [["nmcli", "connection", "add"], ["bash"], ["python3", "/usr/lib/kite/apps/kite-terminal"]]
    app = pa.app_from_chain(chain, {})
    assert app["name"] == "Terminal" and app["program"] == "nmcli connection add"
    # without a shell between them it is the tool itself (started by an app, not typed)
    assert pa.app_from_chain([["nmcli"], ["python3", "/usr/lib/kite/apps/kite-terminal"]], {})["name"] == "Nmcli"
    # a named app is never put down to its parent
    index = {"gparted": ("GParted", "gparted")}
    assert pa.app_from_chain([["gparted"], ["bash"], ["kite-terminal"]], index)["name"] == "GParted"
    # nothing named above: the tool's own name
    assert pa.app_from_chain([["nmcli"], ["bash"], ["kite-session"]], {})["name"] == "Nmcli"
    assert pa.app_from_chain([], {})["name"] is None


def test_read_chain_climbs_parents(tmp_path):
    def proc(pid, ppid, argv, comm="x"):
        d = tmp_path / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
        (d / "stat").write_text("%d (%s) S %d 1 1 0" % (pid, comm, ppid))
    proc(40, 30, ["pkexec", "/bin/true"], comm="pk (exec) x")
    proc(30, 20, ["bash"])
    proc(20, 1, ["python3", "/usr/lib/kite/apps/kite-terminal"])
    chain = pa.read_chain(40, proc=str(tmp_path))
    assert [c[0] for c in chain] == ["pkexec", "bash", "python3"]
    assert pa.read_chain("nope", proc=str(tmp_path)) == []
    assert pa.read_chain(99, proc=str(tmp_path)) == []


def test_desktop_index(tmp_path):
    apps = tmp_path / "share" / "applications"
    apps.mkdir(parents=True)
    (apps / "a.desktop").write_text("[Desktop Entry]\nName=Settings\nName[de]=X\nExec=env FOO=1 kite-settings %u\n"
                                    "Icon=preferences-system\n[Desktop Action new]\nName=Other\nExec=other\n")
    (apps / "b.desktop").write_text("[Desktop Entry]\nName=Py\nExec=python3 /opt/tool.py\n")
    (apps / "c.desktop").write_text("[Desktop Entry]\nExec=nameless\n")
    index = pa.desktop_index([str(tmp_path / "missing"), str(tmp_path / "share")])
    assert index == {"kite-settings": ("Settings", "preferences-system"), "tool.py": ("Py", "")}


# ---------------------------------------------------------------- who may allow it
USERS = {0: PW("root", 0, "root", "/root"), 1000: PW("kite", 1000, "Kite User,,,", "/home/kite"),
         1001: PW("anna", 1001, "Anna Smith", "/home/anna"), 1002: PW("bob", 1002, "", "/home/bob")}
BY_NAME = {u.pw_name: u for u in USERS.values()}


def people(identities, me):
    return pa.people_from(identities, me, getpwuid=lambda uid: USERS[uid],
                          getgrgid=lambda gid: GR(["anna", "bob", "ghost"]), getpwnam=lambda n: BY_NAME[n])


def test_people_me_first_root_hidden():
    got = people([("unix-user", {"uid": 1001}), ("unix-user", {"uid": 0}), ("unix-user", {"uid": 1000})], 1000)
    assert [p["name"] for p in got] == ["kite", "anna"]
    assert got[0]["me"] and got[0]["full_name"] == "Kite User" and not got[1]["me"]


def test_people_groups_expanded_and_sorted():
    got = people([("unix-group", {"gid": 27}), ("unix-user", {"uid": 1001})], 1000)
    assert [p["name"] for p in got] == ["anna", "bob"]           # no one is "me"; by name; no duplicates
    assert got[1]["full_name"] == "bob"


def test_root_only_when_nobody_else():
    got = people([("unix-user", {"uid": 0}), ("unix-user", {"uid": 4242})], 1000)
    assert [p["name"] for p in got] == ["root"]


def test_ask_line_and_prompt_label():
    assert pa.ask_line({"me": True, "full_name": "Kite"}) == "Enter your password to allow this."
    assert pa.ask_line({"me": False, "full_name": "Anna Smith"}) == "Enter Anna Smith's password to allow this."
    assert "administrator" in pa.ask_line(None)
    assert pa.prompt_label("Password: ") == "Password"
    assert pa.prompt_label("") == "Password"
    assert pa.prompt_label("one-time code:") == "One-time code"
    assert pa.WRONG == "That password isn't right"


# ---------------------------------------------------------------- the session and the package
def test_the_shell_starts_the_agent():
    from kiteshell import app
    assert "polkitagent" in app.MODULES and "polkitagent" not in app.FIRST


def test_other_agents_are_not_autostarted(tmp_path):
    auto = tmp_path / "xdg" / "autostart"
    auto.mkdir(parents=True)
    (auto / "polkit-mate-authentication-agent-1.desktop").write_text(
        "[Desktop Entry]\nType=Application\nExec=/usr/libexec/polkit-mate-authentication-agent-1\n"
        "NotShowIn=GNOME;KDE;\n")
    (auto / "polkit-gnome-authentication-agent-1.desktop").write_text(
        "[Desktop Entry]\nType=Application\nExec=/usr/lib/polkit-gnome/agent\n")
    (auto / "other.desktop").write_text("[Desktop Entry]\nType=Application\nExec=/usr/bin/other\n")
    env = dict(os.environ, XDG_CONFIG_HOME=str(tmp_path / "home"), XDG_CONFIG_DIRS=str(tmp_path / "xdg"),
               KITE_AUTOSTART_SKIP=os.path.join(REPO, "packages", "kite-shell", "usr", "share", "kite", "shell",
                                                "autostart-skip"))
    out = subprocess.run([sys.executable, os.path.join(SHELL, "kite-autostart"), "--list"], env=env,
                         capture_output=True, text=True, check=True).stdout
    assert out.split("\t")[0] == "other.desktop" and "polkit" not in out


def test_package_provides_the_agent_and_drops_mate():
    with open(os.path.join(REPO, "packages", "kite-shell", "DEBIAN", "control"), encoding="utf-8") as f:
        control = f.read()
    assert "polkit-1-auth-agent" in control.split("Provides:")[1].split("\n")[0]
    depends = control.split("Depends:")[1].split("\nRecommends:")[0]
    assert "gir1.2-polkit-1.0" in depends and "polkitd" in depends and "mate-polkit" not in control
    with open(os.path.join(REPO, "packages", "kite-storage", "DEBIAN", "control"), encoding="utf-8") as f:
        assert "mate-polkit" not in f.read()
    lists = os.path.join(REPO, "live", "config", "package-lists")
    for name in os.listdir(lists):
        with open(os.path.join(lists, name), encoding="utf-8") as f:
            words = [line.strip() for line in f if line.strip() and not line.startswith("#")]
        assert "mate-polkit" not in words, name


# ------------------------------------------------- a finger or a face first
POLKIT_ON = """#%PAM-1.0
# KiteOS sign-in (kite-signin): begin. Do not edit between these lines; use Settings.
auth	[success=4 default=ignore]	pam_exec.so quiet /usr/lib/kite/kite-auth-notice skip-face
auth	optional	pam_exec.so quiet /usr/lib/kite/kite-auth-notice face
auth	[success=ok default=1]	/lib/security/howdy/pam_howdy.so
auth	[success=done default=ignore]	pam_exec.so quiet /usr/lib/kite/kite-auth-notice face-ok
auth	optional	pam_exec.so quiet /usr/lib/kite/kite-auth-notice face-failed
auth	[success=4 default=ignore]	pam_exec.so quiet /usr/lib/kite/kite-auth-notice skip-fingerprint
auth	optional	pam_exec.so quiet /usr/lib/kite/kite-auth-notice fingerprint
auth	[success=ok default=1]	pam_fprintd.so max-tries=1 timeout=10
auth	[success=done default=ignore]	pam_exec.so quiet /usr/lib/kite/kite-auth-notice fingerprint-ok
auth	optional	pam_exec.so quiet /usr/lib/kite/kite-auth-notice fingerprint-failed
# KiteOS sign-in (kite-signin): end
@include common-auth
"""


def test_methods_come_from_the_password_prompts_pam_file(tmp_path):
    assert pa.pam_text(str(tmp_path)) == ""                       # the vendor's file: password only
    assert pa.admin_methods("") == [] and not pa.can_skip("")
    (tmp_path / "polkit-1").write_text(POLKIT_ON)
    text = pa.pam_text(str(tmp_path))
    assert pa.admin_methods(text) == ["face", "fingerprint"]      # PAM's order: a face needs no touch
    assert pa.can_skip(text)
    old = "\n".join(line for line in POLKIT_ON.splitlines() if "skip-" not in line)
    assert pa.admin_methods(old) == ["face", "fingerprint"] and not pa.can_skip(old)
    finger = "\n".join(line for line in POLKIT_ON.splitlines() if "howdy" not in line)
    assert pa.admin_methods(finger) == ["fingerprint"]


@pytest.mark.parametrize("text,current,want", [
    ("Place your right index finger on the fingerprint reader", None, ("wait", "fingerprint")),
    ("Swipe your right index finger across the fingerprint reader", None, ("wait", "fingerprint")),
    ("Failed to match fingerprint", None, ("failed", "fingerprint")),
    ("Verification timed out", "fingerprint", ("timeout", "fingerprint")),
    ("Attempting facial authentication", None, ("wait", "face")),
    ("Unknown face", None, ("failed", "face")),
    ("Face detection timeout reached", None, ("timeout", "face")),
    ("Verification timed out", None, (None, None)),               # about nothing known
    ("You are required to change your password immediately", "fingerprint", (None, None)),
    ("", "face", (None, None)),
])
def test_pam_messages_about_a_finger_or_a_face(text, current, want):
    assert pa.bio_event(text, current) == want


def test_what_a_choice_leaves_out():
    both = ["face", "fingerprint"]
    assert pa.skip_for(None, both) == []                           # PAM's order, all of them
    assert pa.skip_for("password", both) == both
    assert pa.skip_for("fingerprint", both) == ["face"]
    assert pa.skip_for("face", both) == ["fingerprint"]
    assert pa.skip_for("password", []) == []


def test_the_link_to_the_other_ways_in():
    assert pa.switch_label("password", []) is None                 # nothing switched on: no link at all
    assert pa.switch_label("bio", ["fingerprint"]) == "Use your password instead"
    assert pa.switch_label("password", ["fingerprint"]) == "Use your fingerprint instead"
    assert pa.switch_label("password", ["face"]) == "Use your face instead"
    assert pa.switch_label("bio", ["face", "fingerprint"]) == "More choices"
    assert pa.switch_label("password", ["face", "fingerprint"]) == "More choices"
    assert pa.BIO_WAIT == {"fingerprint": "Touch the fingerprint reader", "face": "Looking for your face…"}
    assert pa.BIO_FAILED["fingerprint"] == "Fingerprint not recognised"


def test_the_skip_file(tmp_path):
    path = str(tmp_path / "kite-polkit-skip")
    pa.write_skip(["face", "fingerprint"], path, pid=4242)
    assert open(path).read() == "4242 face fingerprint\n"
    assert oct(os.stat(path).st_mode)[-3:] == "644"
    pa.write_skip([], path)
    assert not os.path.exists(path)
    pa.write_skip([], path)                                        # gone already: fine


NOTICE = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "kite-auth-notice")


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="needs /proc")
def test_kite_auth_notice_leaves_out_only_what_the_prompt_asked(tmp_path):
    """The PAM lines' question: yes only when the process that started the
    helper (here: this test, the script's parent) wrote the file and named
    the method; anything else is no, and PAM tries the method."""
    def ask(method, service="polkit-1"):
        env = dict(os.environ, PAM_SERVICE=service, KITE_RUNTIME_DIR=str(tmp_path),
                   KITE_AUTH_HELPER=str(os.getpid()))
        return subprocess.run(["sh", NOTICE, "skip-" + method], env=env).returncode
    agent = os.getppid()                  # the helper's parent = this process's parent
    skip = tmp_path / "kite-polkit-skip"
    assert ask("face") == 1                                        # no file: try it
    skip.write_text("%d fingerprint\n" % agent)
    assert ask("fingerprint") == 0 and ask("face") == 1
    skip.write_text("%d face fingerprint\n" % agent)
    assert ask("face") == 0 and ask("fingerprint") == 0
    assert ask("face", service="sudo") == 1                        # only the password prompts
    skip.write_text("%d face fingerprint\n" % (agent + 100000))
    assert ask("face") == 1                                        # another process's wish
    skip.write_text("garbage")
    assert ask("face") == 1
