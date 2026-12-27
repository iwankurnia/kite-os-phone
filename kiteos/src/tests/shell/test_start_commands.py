"""KiteOS Start: commands (">"), the programs, the last commands, ending an app
as Task Manager does, the table of ways to start one, and Settings' pages. No
screen."""
import ast
import json
import os
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr"))
SHELL = os.path.join(PACKAGE, "lib", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import startcommands as sc, startpages  # noqa: E402

ME = os.getuid()


# ------------------------------------------------------------- what is typed --
def test_a_command_is_taken_as_it_is_typed():
    assert sc.command_of("code") is None
    typed = """  echo "a  b" $HOME '*' | wc -c # x"""
    assert sc.command_of(">" + typed) == typed
    argv = sc.terminal_argv(typed, "/bin/bash")
    assert argv[:3] == ["kite-terminal", "-e", "/bin/bash"] and argv[-1] == typed
    assert not any(typed in part for part in argv[:-1])
    assert sc.terminal_argv(typed, "/usr/bin/fish")[-2:] == ["-C", typed]
    assert sc.terminal_argv(typed, "/opt/nu")[1:] == ["--hold", "-e", "/opt/nu", "-c", typed]
    assert sc.quiet_argv(typed, "/bin/sh") == ["/bin/sh", "-c", typed]


def test_the_terminal_understands_it():
    sys.path.insert(0, os.path.join(PACKAGE, "lib", "kite", "apps"))
    from kiteapps import termargs
    got = termargs.parse_args(sc.terminal_argv("ls --help -e x", "/bin/sh")[1:])
    assert got["command"][0] == "/bin/sh" and got["command"][-1] == "ls --help -e x"


def test_the_shell_runs_it_and_stays():
    """In a shell without a terminal: the words as typed, then a prompt's shell."""
    argv = sc.terminal_argv("""printf '%s|' "a  b" '$HOME' # not this""", "/bin/bash")[2:]
    out = subprocess.run(argv, input="echo next\n", capture_output=True, text=True, timeout=20, start_new_session=True).stdout
    assert out.startswith("a  b|$HOME|") and "next" in out


def test_history():
    cfg = {}
    for c in ["ls", "git status", " secret", "ls", "", "   "] + ["c%d" % n for n in range(30)]:
        cfg = sc.remember(cfg, c)
    assert sc.history(cfg)[0] == "c29" and len(sc.history(cfg)) == sc.KEEP
    cfg = sc.remember(sc.remember({}, "ls"), " secret")
    assert sc.history(cfg) == ["ls"]                    # one that begins with a space is not kept
    assert sc.history({"commands": "x"}) == [] and sc.history({"commands": [1, "a", ""]}) == ["a"]


def test_programs(tmp_path):
    for name in ("git", "git-shell", "gio", "Git", ".hidden"):
        (tmp_path / name).write_text("")
    p = sc.Programs("%s:/nowhere:" % tmp_path)
    assert p.beginning("git") == ["git", "git-shell"] and p.beginning("g") == ["gio", "git", "git-shell"]
    assert p.beginning("") == [] and p.beginning("./x") == [] and p.beginning("zz") == []
    (tmp_path / "zz").write_text("")
    os.utime(str(tmp_path), (1, 1))
    assert p.beginning("zz") == ["zz"]                  # the folder changed: read again


def test_suggestions(tmp_path):
    (tmp_path / "git").write_text("")
    p = sc.Programs(str(tmp_path))
    past = ["git status", "ls", "make"]
    assert sc.suggestions("gi", p, past) == (["git"], ["git status"])
    assert sc.suggestions("git st", p, past) == ([], ["git status"])        # the program is written: no more of them
    assert sc.suggestions("", p, past) == ([], past)


def test_tab_writes_out_a_program_or_only_a_space(tmp_path):
    for name in ("git", "git-shell", "gitk"):
        (tmp_path / name).write_text("")
    p = sc.Programs(str(tmp_path))
    assert sc.completion("git", p) == "git" and sc.completion("git-", p) == "git-shell" and sc.completion("gi", p) == "git"
    assert sc.completion("git ", p) is None and sc.completion("git sh", p) is None and sc.completion("", p) is None


def test_what_wipes_or_switches_off_is_never_offered():
    for command in ("poweroff", "reboot", "halt", "shutdown now", "telinit 0", "init", "mkfs", "mkfs.ext4 /dev/x", "dd if=a", "wipefs -a", "fdisk", "sfdisk",
                    "cfdisk", "parted", "userdel x", "groupdel", "rm -rf x", "/usr/bin/rm x", "shred", "sudo rm x", "sudo -u root dd", "A=1 rm x",
                    "cd x && rm -rf y", "ls | sudo dd of=x", "systemctl poweroff", "systemctl -i reboot"):
        assert sc.risky(command), command
    for command in ("ls", "git rm", "echo reboot", "mkfifo x", "format", "systemctl status", "initdb", "firmware", "ddrescue", ""):
        assert not sc.risky(command), command


def test_words_for_the_power_menu():
    first = {"power": "Power", "restart": "Restart", "reboot": "Restart", "reb": "Restart", "shut": "Shut down", "shut down": "Shut down",
             "Shutdown": "Shut down", "power off": "Shut down", "sleep": "Sleep", "lock": "Lock", "sign out": "Sign out", "log out": "Sign out"}
    for words, entry in first.items():
        assert sc.power_entries(words)[0] == entry, words
    for words in ("", "po", "re", "mkf", "dd", "clock", "powerpoint"):
        assert sc.power_entries(words) == [], words
    with open(os.path.join(SHELL, "kiteshell", "startfoot.py"), encoding="utf-8") as f:
        text = f.read()
    menu = next(ast.literal_eval(n.value) for n in ast.parse(text).body if isinstance(n, ast.Assign) and n.targets[0].id == "POWER")
    assert set(sc.POWER) - {"Power"} == {words for _icon, words, _do in menu}
    assert [h["row"] for h in startpages.Index().search("power mode", 1)] == ["mode"]


def test_a_secret_is_not_kept():
    for command in ("mysql -u root -pHunter2 db", "mysqldump -psecret db", "psql --password=x", "tool --password x", "x --token=abc", "TOKEN=abc ./run",
                    "curl -H 'Authorization: Basic eA=='", "curl -u me:pw http://x", "git clone https://me:pw@host/x", "sshpass -p x ssh h", "API_KEY=1 x"):
        assert sc.remember({}, command) == {}, command
        assert sc.history({"commands": [command, "ls"]}) == ["ls"]
    for command in ("mysql -u root -p", "ssh -p 22 host", "mkdir -p x", "git log --author=me", "passwd", "tar -pxf x", "curl https://host:80/x"):
        assert sc.history(sc.remember({}, command)) == [command], command


def test_a_pasted_command_on_one_line():
    assert sc.one_line(" a\n  b\n") == "a ↵ b" and len(sc.one_line("x" * 5000)) == 601


# ------------------------------------------------- known safe ways to start an app --
def test_the_table_that_ships():
    path = os.path.join(PACKAGE, "share", "kite", "shell", "start-commands.json")
    rows = sc.load_table(path)
    with open(path) as f:
        assert len(rows) == len(json.load(f)["actions"]) > 0
    for r in rows:
        assert all(isinstance(p, str) and "/" not in p for p in r["programs"])
        assert all(a.startswith("-") and not set(a) & set(" ;|&$`<>") for a in r["args"]), r
        assert r["words"][0].isupper() and not r["words"].endswith(".")
    assert sc.load_table("/nowhere") == []


def test_actions():
    table = [{"programs": ["code"], "args": ["--x"], "words": "W"}, {"programs": ["b"], "args": ["-y"], "words": "V", "alone": True}]
    assert sc.actions(table, "/usr/share/code/code", lambda n: "/usr/bin/" + n) == [("code --x", "W", ["/usr/bin/code", "--x"], False)] \
        or os.path.exists("/usr/share/code/code")
    assert sc.actions(table, "b", lambda n: None) == [] and sc.actions(table, "", lambda n: n) == []
    assert sc.actions(table, "b", lambda n: "/bin/b")[0][3] is True


# ------------------------------------------------------------------ processes --
def proc(pid, name, ppid=1, cgroup="", start=1, comm=None):
    return pid, {"ppid": ppid, "start": start, "name": name, "comm": comm or name[:15], "cgroup": cgroup}


CODE = {"id": "com.microsoft.VSCode.desktop", "name": "Visual Studio Code", "command": "/usr/share/code/code %F",
        "wmclass": "com.microsoft.VSCode"}


def test_an_apps_processes_and_what_they_started():
    procs = dict([proc(10, "code"), proc(11, "code", 10), proc(12, "bash", 11), proc(13, "make", 12), proc(20, "code"),
                  proc(30, "brave"), proc(31, "kite-shell"), proc(32, "make", 30)])
    assert sc.running(CODE, procs, own=99) == ([10, 11, 12, 13, 20], 2)
    assert sc.running(CODE, {}, own=99) == ([], 0)


def test_by_window_and_by_scope():
    brave = {"id": "brave-browser.desktop", "name": "Brave", "command": "/usr/bin/brave-browser-stable %U", "wmclass": "brave-browser"}
    procs = dict([proc(5, "brave"), proc(6, "brave", 5)])
    assert sc.running(brave, procs, own=9) == ([], 0)
    assert sc.running(brave, procs, [(5, "Brave-browser")], own=9) == ([5, 6], 1)
    scope = "0::/user.slice/app.slice/app-kite-brave\\x2dbrowser-5.scope"
    assert sc.running(brave, dict([proc(5, "brave", 1, scope), proc(6, "brave", 5, scope)]), own=9) == ([5, 6], 1)


def test_what_was_typed_in_a_terminal_is_not_the_terminal():
    """An editor started there and let go of stands in the terminal's scope."""
    terminal = {"id": "kite-terminal.desktop", "name": "Terminal", "command": "kite-terminal"}
    scope = "0::/app.slice/app-kite-kite\\x2dterminal-50.scope"
    procs = dict([proc(50, "kite-terminal", 1, scope), proc(51, "bash", 50, scope), proc(60, "code", 1, scope)])
    assert sc.running(terminal, procs, own=9) == ([50, 51], 1)


def test_never_the_desktop_a_container_or_the_shared_host():
    box = "0::/user.slice/libpod-%s.scope" % ("a" * 64)
    procs = dict([proc(1, "systemd"), proc(3, "wayfire"), proc(4, "kite-shell"), proc(5, "code", 4), proc(6, "conmon", 5),
                  proc(7, "code", 6, box), proc(8, "code", 1, box), proc(9, "kite-apphost"), proc(10, "kite-files", 9)])
    assert sc.running(CODE, procs, own=99) == ([5], 1)
    shell = {"id": "x.desktop", "name": "x", "command": "kite-shell"}
    assert sc.running(shell, procs, own=99) == ([], 0)
    host = {"id": "kite-settings.desktop", "name": "Settings", "command": "kite-settings"}
    assert sc.running(host, procs, [(9, "kite-settings")], own=99) == ([], 0)       # ending it would close Files too
    assert sc.running(CODE, procs, own=5) == ([], 0)


def test_what_cannot_be_ended_here():
    web = {"id": "brave-abc-Default.desktop", "name": "WhatsApp", "command": "/opt/brave/brave --profile-directory=Default --app-id=abc"}
    assert not sc.can_end(web) and sc.running(web, dict([proc(5, "brave")]), [(5, "brave-abc-Default")], own=9) == ([], 0)
    assert not sc.can_end({"id": "phone.a.b.desktop", "command": "kite-phone open b"}) and sc.can_end(CODE)


def test_kill_by_name():
    apps = [CODE, {"id": "f.desktop", "name": "Files", "command": "flatpak run org.f"}]
    assert sc.named_app("kill code", apps) is CODE and sc.named_app(" kill visual studio code ", apps) is CODE
    assert sc.named_app("kill files", apps)["id"] == "f.desktop"
    for command in ("kill 123", "kill -9 code", "kill %1", "kill", "killall code", "kill other"):
        assert sc.named_app(command, apps) is None, command


def task_manager_set(name):
    """A set of names written in kite-tasks, which runs only with GTK."""
    with open(os.path.join(PACKAGE, "bin", "kite-tasks"), encoding="utf-8") as f:
        for node in ast.parse(f.read()).body:
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name:
                return ast.literal_eval(node.value)


def test_as_task_manager_has_it():
    assert sc.DESKTOP == task_manager_set("DESKTOP_SHELL")
    assert sc.ENGINES == task_manager_set("MACHINE_PROGRAMS") | task_manager_set("MACHINE_HELPERS")


def test_ending_asks_first_and_only_the_same_process():
    child = subprocess.Popen(["sleep", "60"])
    stubborn = subprocess.Popen(["sh", "-c", "trap '' TERM; echo on; while :; do sleep 0.05; done"], stdout=subprocess.PIPE)
    stubborn.stdout.readline()
    try:
        procs = sc.processes()
        assert child.pid in procs and procs[child.pid]["name"] == "sleep"
        later = []
        other = {child.pid: dict(procs[child.pid], start=1)}
        assert sc.end([child.pid], other, lambda ms, f: later.append(f)) == [] and child.poll() is None
        assert sc.end([child.pid, stubborn.pid], procs, lambda ms, f: later.append((ms, f))) == [child.pid, stubborn.pid]
        assert child.wait(5) == -signal.SIGTERM and stubborn.poll() is None and later[0][0] == sc.KILL_AFTER_MS
        later[0][1]()
        assert stubborn.wait(5) == -signal.SIGKILL
    finally:
        for p in (child, stubborn):
            if p.poll() is None:
                p.kill()
        stubborn.stdout.close()


# ------------------------------------------------------------- Settings' pages --
def test_settings_pages_are_read_as_settings_has_them():
    from kitesettings import PAGES
    index = startpages.Index()
    assert set(index.load()) == set(PAGES)
    keyboard = index.pages["keyboard"]
    assert keyboard.title == "Keyboard" and keyboard.icon and len(keyboard.rows) > 5
    first = index.search("clipboard")[0]
    assert (first["page"], first["row"], first["under"]) == ("keyboard", "clipboard", "Keyboard")
    assert index.search("  ") == [] and len(index.search("a", limit=3)) == 3
