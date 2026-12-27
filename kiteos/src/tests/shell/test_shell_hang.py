"""kiteshell/hang.py and hangdialog.py: programs that stop responding (the
compositor's kite-hang events, the dialog's words, the apps that share
kite-apphost's process, the desktop file to start an app again, and the kill
sequence on a fake /proc). No screen, no compositor."""
import os
import signal
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
BIN = os.path.join(ROOT, "usr", "bin")
sys.path.insert(0, SHELL)
from kiteshell import hang  # noqa: E402

UID = 1000
HOST_PID = 4242


def view(vid, app_id, pid=HOST_PID, title="t"):
    return {"id": vid, "pid": pid, "app-id": app_id, "title": title}


def fake_proc(root, pid, start=12345, uid=UID, sigcgt=0, cmdline=("/usr/bin/python3",)):
    folder = os.path.join(root, str(pid))
    os.makedirs(folder, exist_ok=True)
    # comm with a space and a parenthesis, as real ones can have
    fields = ["S"] + ["0"] * 18 + [str(start)] + ["0"] * 10
    with open(os.path.join(folder, "stat"), "w") as f:
        f.write("%d (kite (apphost)) %s\n" % (pid, " ".join(fields)))
    with open(os.path.join(folder, "status"), "w") as f:
        f.write("Name:\tpython3\nUid:\t%d\t%d\t%d\t%d\nSigCgt:\t%016x\n" % (uid, uid, uid, uid, sigcgt))
    with open(os.path.join(folder, "cmdline"), "wb") as f:
        f.write(b"\0".join(c.encode() for c in cmdline) + b"\0")
    return folder


class Kills:
    def __init__(self):
        self.sent = []

    def __call__(self, pid, sig):
        self.sent.append((pid, sig))


class Later:
    def __init__(self):
        self.calls = []

    def __call__(self, ms, fn):
        self.calls.append((ms, fn))


def usr2_mask():
    return 1 << (signal.SIGUSR2 - 1)


# ------------------------------------------------------------------ events --
def test_registered_as_a_shell_module():
    from kiteshell import app
    assert "hang" in app.MODULES and "hang" not in app.FIRST


def test_events_from_the_plugin():
    ev = {"event": "kite-hang", "state": "hung", "view": {"id": 7, "pid": 99, "app-id": "kite-files", "title": "Home"}}
    assert hang.parse_event(ev) == ("hung", {"id": 7, "pid": 99, "app-id": "kite-files", "title": "Home"}, "")
    asked = dict(ev, state="close-asked", reason="click")
    assert hang.parse_event(asked)[0] == "close-asked" and hang.parse_event(asked)[2] == "click"
    for state in ("responding", "gone"):
        assert hang.parse_event(dict(ev, state=state))[0] == state
    assert hang.parse_event(dict(ev, state="sleepy")) is None
    assert hang.parse_event(dict(ev, event="kite-peek/closed")) is None
    assert hang.parse_event({"event": "kite-hang", "state": "hung", "view": {"id": "x"}}) is None
    assert hang.parse_event(None) is None
    # an X11 window without _NET_WM_PID
    nopid = hang.parse_event({"event": "kite-hang", "state": "hung", "view": {"id": 3, "pid": -1}})
    assert nopid[1]["pid"] == 0 and nopid[1]["app-id"] == ""


# ------------------------------------------------- apps sharing the process --
def test_apphost_siblings_are_named():
    hung = [view(1, "kite-files"), view(2, "kite-text"), view(3, "kite-files"), view(4, "kite-settings"),
            view(5, "foot", pid=777)]
    assert hang.others(view(1, "kite-files"), hung) == ["kite-text", "kite-settings"]
    assert hang.others(view(5, "foot", pid=777), hung) == []
    assert hang.others(view(9, "x", pid=0), hung) == []          # no pid, no siblings


def test_names_are_joined_as_in_a_sentence():
    assert hang.join_names([]) == ""
    assert hang.join_names(["Files"]) == "Files"
    assert hang.join_names(["Text Editor", "Settings"]) == "Text Editor and Settings"
    assert hang.join_names(["Files", "Text Editor", "Settings"]) == "Files, Text Editor and Settings"


def test_dialog_wording():
    title, sub = hang.wording("Files", ["Text Editor", "Settings"])
    assert title == "Files is not responding"
    assert sub == ("If you close it, Text Editor and Settings will close too, and any work in them "
                   "that is not saved will be lost.")
    title, sub = hang.wording("Terminal", [])
    assert sub == "If you close it, any work that is not saved will be lost."
    # its own name and repeats are not "others"
    assert hang.wording("Files", ["Files", "Settings", "Settings"])[1] == hang.SUB_SHARED % "Settings"
    assert hang.wording("", [])[0] == "This program is not responding"
    assert hang.wording("Brave", [], known_pid=False)[1] == hang.SUB_NO_PID
    for text in (hang.WAIT, hang.CLOSE, hang.REOPEN, hang.SUB_ALONE, hang.SUB_SHARED, hang.SUB_NO_PID):
        for american in ("color", "center", "canceled"):
            assert american not in text, (american, text)


def test_dialog_choices():
    import pytest
    pytest.importorskip("gi")
    try:
        from kiteshell import hangdialog
    except (ImportError, ValueError):            # no GtkLayerShell typelib here
        return
    assert hangdialog.choices() == [hang.WAIT, hang.CLOSE, hang.REOPEN]
    assert hangdialog.choices(can_reopen=False) == [hang.WAIT, hang.CLOSE]
    assert hangdialog.choices(can_close=False) == [hang.WAIT]
    assert hangdialog.choices()[0] == "Wait for the program to respond"     # the default comes first


# ------------------------------------------------------- reopening an app --
def write_desktop(folder, name, text):
    with open(os.path.join(folder, name), "w") as f:
        f.write(text)


def test_reopen_finds_the_desktop_file_as_task_manager_does():
    with tempfile.TemporaryDirectory() as apps:
        write_desktop(apps, "kite-files.desktop",
                      "[Desktop Entry]\nType=Application\nName=Files\nIcon=kite-files\nExec=kite-files %U\n")
        write_desktop(apps, "org.xfce.mousepad.desktop",
                      "[Desktop Entry]\nType=Application\nName=Mousepad\nExec=mousepad\n")
        write_desktop(apps, "brave-browser.desktop",
                      "[Desktop Entry]\nType=Application\nName=Brave Web Browser\nExec=brave\n"
                      "StartupWMClass=brave-browser\n")
        write_desktop(apps, "web-app.desktop",
                      "[Desktop Entry]\nType=Application\nName=Outlook\nExec=brave --app=x\n"
                      "StartupWMClass=brave-outlook\n")
        old = os.environ.get("KITE_APP_DIRS")
        os.environ["KITE_APP_DIRS"] = apps
        try:
            names = hang.AppNames(tasks_path=os.path.join(BIN, "kite-tasks"))
            assert names.desktop_id("kite-files") == "kite-files.desktop"
            assert names.name("kite-files") == "Files"
            assert names.icon("kite-files") == "kite-files"
            assert names.desktop_id("mousepad") == "org.xfce.mousepad.desktop"     # reverse-DNS stem
            assert names.desktop_id("brave-outlook") == "web-app.desktop"          # StartupWMClass
            assert names.desktop_id("nothing-like-it") is None
            assert names.name("nothing-like-it") == "nothing-like-it"
            assert names.name("") == ""
        finally:
            if old is None:
                os.environ.pop("KITE_APP_DIRS", None)
            else:
                os.environ["KITE_APP_DIRS"] = old


def test_without_task_manager_only_app_ids():
    names = hang.AppNames(tasks_path="/nowhere/kite-tasks")
    assert names.name("kite-files") == "kite-files"
    assert names.desktop_id("kite-files") is None


# ---------------------------------------------------- the kill sequence --
def test_start_time_reads_field_22_after_the_name():
    with tempfile.TemporaryDirectory() as proc:
        fake_proc(proc, 50, start=987654)
        assert hang.start_time(50, proc) == 987654
        assert hang.start_time(51, proc) is None


def test_python_kite_program_gets_its_stacks_dumped_first():
    with tempfile.TemporaryDirectory() as proc:
        fake_proc(proc, HOST_PID, sigcgt=usr2_mask(), cmdline=("/usr/bin/python3", "/usr/lib/kite/apps/kite-apphost"))
        kill, later = Kills(), Later()
        sent = hang.end_program(HOST_PID, kill, later, proc, uid=UID, own_pid=1)
        assert sent == [signal.SIGUSR2, signal.SIGTERM]
        assert kill.sent == [(HOST_PID, signal.SIGUSR2), (HOST_PID, signal.SIGTERM)]
        assert [ms for ms, _fn in later.calls] == [hang.TERM_GRACE_MS] == [3000]
        # still there 3 s later (stopped, or ignoring SIGTERM): SIGKILL
        later.calls[0][1]()
        assert kill.sent[-1] == (HOST_PID, signal.SIGKILL)


def test_other_programs_get_no_usr2():
    with tempfile.TemporaryDirectory() as proc:
        # catches SIGUSR2 for its own reasons: not a KiteOS program
        fake_proc(proc, 60, sigcgt=usr2_mask(), cmdline=("/usr/bin/foot",))
        kill = Kills()
        assert hang.end_program(60, kill, None, proc, uid=UID, own_pid=1) == [signal.SIGTERM]
        # a KiteOS program without a handler: SIGUSR2 would end it with no stacks
        fake_proc(proc, 61, sigcgt=0, cmdline=("/usr/bin/python3", "/usr/lib/kite/apps/kite-preview"))
        kill = Kills()
        assert hang.end_program(61, kill, None, proc, uid=UID, own_pid=1) == [signal.SIGTERM]


def test_no_sigkill_for_a_process_that_went_or_was_replaced():
    with tempfile.TemporaryDirectory() as proc:
        folder = fake_proc(proc, 70, start=100)
        kill, later = Kills(), Later()
        hang.end_program(70, kill, later, proc, uid=UID, own_pid=1)
        fake_proc(proc, 70, start=200)                  # the pid now belongs to another process
        later.calls[0][1]()
        assert (70, signal.SIGKILL) not in kill.sent
        kill2, later2 = Kills(), Later()
        fake_proc(proc, 71, start=300)
        hang.end_program(71, kill2, later2, proc, uid=UID, own_pid=1)
        for name in os.listdir(os.path.join(proc, "71")):
            os.remove(os.path.join(proc, "71", name))
        os.rmdir(os.path.join(proc, "71"))              # it ended on SIGTERM
        later2.calls[0][1]()
        assert (71, signal.SIGKILL) not in kill2.sent
        assert folder                                   # (the first one stays for the record)


def test_never_someone_elses_or_the_shell_or_init():
    with tempfile.TemporaryDirectory() as proc:
        fake_proc(proc, 80, uid=0)
        fake_proc(proc, 81)
        fake_proc(proc, 1)
        kill = Kills()
        assert hang.end_program(80, kill, None, proc, uid=UID, own_pid=2) == []     # root's
        assert hang.end_program(81, kill, None, proc, uid=UID, own_pid=81) == []    # the shell itself
        assert hang.end_program(1, kill, None, proc, uid=UID, own_pid=2) == []      # init
        assert hang.end_program(99, kill, None, proc, uid=UID, own_pid=2) == []     # no such process
        assert hang.end_program("x", kill, None, proc, uid=UID, own_pid=2) == []
        assert kill.sent == []


def test_a_process_that_is_gone_at_sigterm_needs_no_timer():
    with tempfile.TemporaryDirectory() as proc:
        fake_proc(proc, 90)

        def gone(_pid, _sig):
            raise ProcessLookupError

        later = Later()
        assert hang.end_program(90, gone, later, proc, uid=UID, own_pid=1) == []
        assert later.calls == []


def test_kill_sequence_on_a_real_stopped_process():
    """A throwaway sleep of our own, stopped with SIGSTOP as a hung app
    would be: SIGTERM stays pending, SIGKILL ends it."""
    import subprocess
    import time
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    try:
        os.kill(child.pid, signal.SIGSTOP)
        os.waitid(os.P_PID, child.pid, os.WSTOPPED)         # it has stopped, not only been told to
        later = Later()
        sent = hang.end_program(child.pid, os.kill, later)
        assert sent == [signal.SIGTERM]
        time.sleep(0.2)
        assert child.poll() is None, "a stopped process does not act on SIGTERM"
        assert later.calls and later.calls[0][1]() is True
        assert child.wait(timeout=5) == -signal.SIGKILL
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()


# ------------------------------------------------------------ the taskbar --
def test_taskbar_asks_before_closing():
    calls = []

    def call(method, data, timeout=2.0):
        calls.append((method, data))
        return {"result": "ok", "hung": data["id"] == 5}

    assert hang.ask_before_close(5, call) is True
    assert hang.ask_before_close(6, call) is False
    assert calls == [("kite-hang/ping", {"id": 5, "close": True}), ("kite-hang/ping", {"id": 6, "close": True})]

    def missing(method, data, timeout=2.0):
        from kiteshell import wf
        raise wf.Error("kite-hang/ping: No such method found!")

    assert hang.ask_before_close(5, missing) is False


def test_taskbar_close_goes_through_the_check():
    with open(os.path.join(SHELL, "kiteshell", "taskbar.py"), encoding="utf-8") as f:
        text = f.read()
    start = text.index("    def close_windows(self):")
    body = text[start:text.index("\n    def ", start + 10)]
    assert "hang.close_checks(self.window_facts())" in body
    assert body.index("close_checks") < body.index("window.close(stamp)")


def test_without_the_shell_part_nothing_is_hung():
    assert hang._part is None or hang._part.watch is None
    if hang._part is None:
        assert hang.close_checks([(["kite-files"], "Home", 1)]) == [False]


# ------------------------------------------------------- Task Manager --
def test_task_manager_marks_not_responding_rows():
    import importlib.machinery
    import importlib.util
    loader = importlib.machinery.SourceFileLoader("kite_tasks_hang_test", os.path.join(BIN, "kite-tasks"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    kt = importlib.util.module_from_spec(spec)
    loader.exec_module(kt)
    assert kt.group_label("Files", [5], set()) == "Files"
    assert kt.group_label("KiteOS apps", [5, 6, 7], {6}) == "KiteOS apps (3) (Not responding)"
    assert kt.group_label("Brave", [8, 9], {5}) == "Brave (2)"
    assert kt.NOT_RESPONDING == hang_suffix()


def hang_suffix():
    """The words kite-decor adds to a hung window's title."""
    path = os.path.join(os.path.dirname(__file__), "..", "..", "compositor", "kite-wayfire", "src",
                        "kite-hang-mark.hpp")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    marker = 'TITLE_SUFFIX = "'
    i = text.index(marker) + len(marker)
    return text[i:text.index('"', i)]
