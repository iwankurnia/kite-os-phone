"""Notes in git (kitenotes.sync) and the merge driver (kite-notes-merge).

Everything is offline: a bare repository in the scratch folder stands in for
GitHub and two clones for two computers. Only the scratch clones' own
settings are written (git -C clone config); the runner points
GIT_CONFIG_GLOBAL at a scratch file.
"""
import json
import os
import socket
import subprocess
import sys
import time

from kitenotes import model, sync


def git(cwd, *args):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout


def me(clone, name="Tester"):
    git(clone, "config", "user.name", name)
    git(clone, "config", "user.email", name.lower() + "@example.org")


def hub(tmp):
    bare = os.path.join(tmp, "hub.git")
    git(tmp, "init", "-q", "--bare", "-b", "main", bare)
    return bare


def computer(tmp, name, bare=None):
    path = os.path.join(tmp, name)
    git(tmp, "init", "-q", "-b", "main", path)
    me(path, name.capitalize())
    if bare:
        git(path, "remote", "add", "origin", bare)
    return path


def clone(tmp, name, bare):
    path = os.path.join(tmp, name)
    git(tmp, "clone", "-q", bare, path)
    me(path, name.capitalize())
    return path


def stroke(sid, x=0, t=1):
    return {"id": sid, "type": "stroke", "tool": "pen", "colour": "#000000", "width": 50,
            "points": [x, 0, 128, x + 100, 100, 128], "t": t}


def text(sid, words, t=1):
    return {"id": sid, "type": "text", "x": 0, "y": 1000, "w": 5000, "text": words, "size": 120,
            "bold": False, "colour": "#000000", "t": t}


def two_computers(tmp):
    """A notebook made on computer a and pushed; b is a clone of the hub."""
    bare = hub(tmp)
    a = computer(tmp, "a", bare)
    nb = model.create(a, "Shared")
    ga = sync.Git(a)
    assert ga.commit([nb.path], "New notebook")["committed"]
    assert ga.push()["pushed"]
    b = clone(tmp, "b", bare)
    return bare, a, b, nb.id


def no_markers(folder):
    for top, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            with open(os.path.join(top, name), encoding="utf-8", errors="replace") as f:
                body = f.read()
            assert "<<<<<<<" not in body and ">>>>>>>" not in body, os.path.join(top, name)


def test_not_a_repo_is_local(tmp):
    assert sync.repo_root(tmp) is None
    assert sync.repo_root(os.path.join(tmp, "missing")) is None
    g = sync.Git(tmp)
    nb = model.create(tmp, "Plain")
    assert g.commit([nb.path], "x") == {"ok": True, "committed": False, "error": None}
    assert g.push()["ok"] and g.pull()["ok"]
    assert g.status()["state"] == "local"
    assert g.status()["message"] == "Saved on this computer"
    assert not os.path.exists(os.path.join(tmp, ".git"))


def test_commit_only_the_notebook(tmp):
    repo = computer(tmp, "repo")
    with open(os.path.join(repo, "todo.txt"), "w") as f:
        f.write("one\n")
    git(repo, "add", "todo.txt")
    git(repo, "commit", "-q", "-m", "mine")
    notes = os.path.join(repo, "Notes")
    nb = model.create(notes, "Work")
    with open(os.path.join(repo, "todo.txt"), "w") as f:       # the person's own, not staged
        f.write("two\n")
    with open(os.path.join(repo, "staged.txt"), "w") as f:     # the person's own, staged
        f.write("staged\n")
    git(repo, "add", "staged.txt")
    g = sync.Git(notes)
    assert g.root == os.path.realpath(repo)
    res = g.commit([nb.path], "Work: page 1")
    assert res["ok"] and res["committed"]
    files = git(repo, "show", "--name-only", "--format=", "HEAD").split()
    assert files and all(f.startswith("Notes/" + nb.id + "/") for f in files), files
    assert git(repo, "log", "-1", "--format=%s") == "Work: page 1\n"
    st = git(repo, "status", "--porcelain")
    assert " M todo.txt" in st and "A  staged.txt" in st
    assert g.commit([nb.path], "again") == {"ok": True, "committed": False, "error": None}
    assert g.status()["state"] == "no-remote"
    # a deleted notebook is committed as deleted; a path never seen is ignored
    import shutil
    shutil.rmtree(nb.path)
    assert g.commit([nb.path, os.path.join(notes, "never")], "Deleted")["committed"]
    assert git(repo, "ls-files", "Notes") == ""
    assert "A  staged.txt" in git(repo, "status", "--porcelain")


def test_push_sets_upstream_and_no_remote(tmp):
    lone = computer(tmp, "lone")
    nb = model.create(lone, "Alone")
    g = sync.Git(lone)
    g.commit([nb.path], "x")
    res = g.push()
    assert res["ok"] and not res["pushed"]
    assert g.status()["state"] == "no-remote"

    bare = hub(tmp)
    a = computer(tmp, "a", bare)
    nb = model.create(a, "First")
    g = sync.Git(a)
    g.commit([nb.path], "First")
    assert g.status()["state"] == "committed"
    assert g.upstream() == (None, None)
    res = g.push()
    assert res["ok"] and res["pushed"], res
    assert g.upstream() == ("origin", "main")
    assert git(bare, "rev-parse", "main") == git(a, "rev-parse", "HEAD")
    st = g.status()
    assert st["state"] == "pushed" and st["when"] and st["error"] is None
    assert st["remote"] == bare[:-4]
    again = g.push()                    # nothing new: no network, still fine
    assert again["ok"] and not again["pushed"]


def test_strokes_from_two_computers_merge(tmp):
    bare, a, b, nb_id = two_computers(tmp)
    na, nb = model.open_notebook(os.path.join(a, nb_id)), model.open_notebook(os.path.join(b, nb_id))
    pid = na.page_ids[0]
    assert nb.page_ids == [pid]
    na.page(pid)["items"].append(stroke("from-a", 0, t=10))
    na.save_page(pid)
    nb.page(pid)["items"].append(stroke("from-b", 500, t=20))
    nb.save_page(pid)
    new_a = na.add_page(after=pid)           # both change notebook.json too
    new_b = nb.add_page(after=pid)
    ga, gb = sync.Git(a), sync.Git(b)
    assert ga.commit([na.path], "a")["committed"] and gb.commit([nb.path], "b")["committed"]
    assert ga.push()["pushed"]
    res = gb.push()                          # turned down, pulled (merged by the driver), pushed again
    assert res["ok"] and res["pushed"], res
    assert os.path.join(gb.root, nb_id, "pages", pid + ".json") in res["changed"]
    pulled = ga.pull()
    assert pulled["ok"], pulled
    assert os.path.join(ga.root, nb_id, "pages", pid + ".json") in pulled["changed"]
    for folder in (a, b):
        book = model.open_notebook(os.path.join(folder, nb_id))
        assert {i["id"] for i in book.page(pid)["items"]} == {"from-a", "from-b"}
        assert set(book.page_ids) == {pid, new_a, new_b}
        no_markers(folder)
    assert git(a, "rev-parse", "HEAD") == git(b, "rev-parse", "HEAD") == git(bare, "rev-parse", "main")
    assert git(b, "status", "--porcelain") == ""


def test_text_box_edited_on_both_keeps_both(tmp):
    bare, a, b, nb_id = two_computers(tmp)
    na = model.open_notebook(os.path.join(a, nb_id))
    pid = na.page_ids[0]
    na.page(pid)["items"].append(text("box", "shopping"))
    na.save_page(pid)
    ga, gb = sync.Git(a), sync.Git(b)
    ga.commit([na.path], "box")
    ga.push()
    assert gb.pull()["ok"]
    nb = model.open_notebook(os.path.join(b, nb_id))
    na.page(pid)["items"][0] = text("box", "shopping: milk", t=100)
    na.save_page(pid)
    nb.page(pid)["items"][0] = text("box", "shopping: bread", t=200)
    nb.save_page(pid)
    ga.commit([na.path], "a")
    gb.commit([nb.path], "b")
    assert ga.push()["pushed"]
    assert gb.push()["pushed"]
    assert ga.pull()["ok"]
    for folder in (a, b):
        items = model.open_notebook(os.path.join(folder, nb_id)).page(pid)["items"]
        assert sorted(i["text"] for i in items) == ["shopping: bread", "shopping: milk"]
        assert [i["text"] for i in items if i["id"] == "box"] == ["shopping: bread"]    # newer wins the id
        no_markers(folder)


def test_conflict_in_other_file_is_aborted(tmp):
    bare, a, b, nb_id = two_computers(tmp)
    for folder, words in ((a, "from a\n"), (b, "from b\n")):
        with open(os.path.join(folder, "notes.txt"), "w") as f:
            f.write(words)
        git(folder, "add", "notes.txt")
        git(folder, "commit", "-q", "-m", "own")
    ga, gb = sync.Git(a), sync.Git(b)
    assert ga.push()["pushed"]
    before = git(b, "rev-parse", "HEAD")
    res = gb.push()
    assert not res["ok"]
    assert res["error"] == "Couldn't merge: notes.txt was changed on both computers"
    st = gb.status()
    assert st["state"] == "error" and st["error"] == res["error"] and st["message"] == res["error"]
    assert git(b, "rev-parse", "HEAD") == before
    assert not os.path.exists(os.path.join(b, ".git", "MERGE_HEAD"))
    assert git(b, "status", "--porcelain") == ""
    with open(os.path.join(b, "notes.txt")) as f:
        assert f.read() == "from b\n"
    # a later save still commits
    nb = model.open_notebook(os.path.join(b, nb_id))
    nb.page(nb.page_ids[0])["items"].append(stroke("s"))
    nb.save_page(nb.page_ids[0])
    assert gb.commit([nb.path], "after")["committed"]
    assert gb.status()["state"] == "committed"


def test_unreachable_remote_is_an_error_quickly(tmp):
    remotes = [os.path.join(tmp, "nowhere.git")]
    exec_path = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip()
    if os.path.exists(os.path.join(exec_path, "git-remote-http")):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()                                   # nothing listens there now
        remotes.append("http://127.0.0.1:%d/o/r.git" % port)
    for i, url in enumerate(remotes):
        repo = computer(tmp, "r%d" % i)
        git(repo, "remote", "add", "origin", url)
        nb = model.create(repo, "x")
        g = sync.Git(repo)
        g.commit([nb.path], "x")
        start = time.monotonic()
        res = g.push()
        assert not res["ok"]
        assert res["error"] == "Couldn't reach the server, will try again later", res
        assert g.pull()["error"] == "Couldn't reach the server, will try again later"
        assert time.monotonic() - start < 15
        assert g.status()["state"] == "error"


def test_timeout_is_reported_not_waited_for(tmp):
    repo = computer(tmp, "slow")
    script = os.path.join(tmp, "hang-ssh")
    with open(script, "w") as f:
        f.write("#!/bin/sh\nsleep 30\n")             # an SSH server that never answers
    os.chmod(script, 0o755)
    git(repo, "config", "core.sshCommand", script)      # the scratch clone's own setting
    git(repo, "remote", "add", "origin", "ssh://git@example.invalid/o/r.git")
    g = sync.Git(repo)
    assert "GIT_SSH_COMMAND" not in g.env or os.environ.get("GIT_SSH_COMMAND")   # theirs is kept
    old = sync.NETWORK_TIMEOUT
    sync.NETWORK_TIMEOUT = 1
    try:
        start = time.monotonic()
        res = g.pull()
    finally:
        sync.NETWORK_TIMEOUT = old
    assert time.monotonic() - start < 8
    assert res["error"] == "Couldn't reach the server in time, will try again later", res
    gone = subprocess.run(["pgrep", "-f", script], capture_output=True)
    assert gone.returncode == 1, "the stopped ssh is still running"


def test_display_remote():
    assert sync.display_remote("https://user:tok@github.com/o/r.git") == "github.com/o/r"
    assert sync.display_remote("https://x-access-token:ghp_abc@github.com/o/r") == "github.com/o/r"
    assert sync.display_remote("git@github.com:o/r.git") == "github.com/o/r"
    assert sync.display_remote("ssh://git@github.com:22/o/r.git") == "github.com/o/r"
    assert sync.display_remote("https://gitlab.com:8443/g/s/r.git/") == "gitlab.com/g/s/r"
    assert sync.display_remote("/srv/git/notes.git") == "/srv/git/notes"
    assert sync.display_remote("file:///srv/git/notes.git") == "/srv/git/notes"
    assert sync.display_remote("") == ""


def test_explain_messages():
    e = sync.explain
    gh = "github.com/o/r"
    assert e("push", "git@github.com: Permission denied (publickey).\nfatal: Could not read from remote repository.",
             gh) == "Couldn't push: GitHub refused the sign-in (check your git credentials)"
    assert e("push", "fatal: could not read Username for 'https://github.com': terminal prompts disabled", gh) \
        == "Couldn't push: GitHub refused the sign-in (check your git credentials)"
    assert e("pull", "fatal: Authentication failed for 'https://git.example.org/r'", "git.example.org/r") \
        == "Couldn't get changes: The server refused the sign-in (check your git credentials)"
    assert e("push", "fatal: unable to access 'https://github.com/o/r/': Could not resolve host: github.com", gh) \
        == "Couldn't reach the server, will try again later"
    assert e("push", "ssh: connect to host github.com port 22: Network is unreachable", gh) \
        == "Couldn't reach the server, will try again later"
    assert e("push", "timed out", gh) == "Couldn't reach the server in time, will try again later"
    assert "SSH key is not known" in e("push", "Host key verification failed.", gh)
    assert e("push", "remote: Repository not found.\nfatal: repository 'https://github.com/o/r/' not found", gh) \
        == "Couldn't push: GitHub can't find the repository, or it needs a sign-in"


def test_identity_fallback_is_never_saved(tmp):
    repo = os.path.join(tmp, "anon")
    git(tmp, "init", "-q", "-b", "main", repo)
    assert subprocess.run(["git", "config", "user.email"], cwd=repo, capture_output=True).stdout == b""
    nb = model.create(repo, "Who")
    res = sync.Git(repo).commit([nb.path], "x")
    assert res["committed"], res
    name, email = sync._identity()
    assert git(repo, "log", "-1", "--format=%an|%ae") == "%s|%s\n" % (name, email)
    assert email.endswith("@" + socket.gethostname())
    assert subprocess.run(["git", "config", "user.email"], cwd=repo, capture_output=True).stdout == b""
    with open(os.path.join(repo, ".git", "config")) as f:
        assert "[user]" not in f.read()
    assert not os.path.exists(os.environ["GIT_CONFIG_GLOBAL"]) or "user" not in open(os.environ["GIT_CONFIG_GLOBAL"]).read()


def test_attributes_match_our_files_only(tmp):
    repo = computer(tmp, "attrs")
    args = ["check-attr", "merge", "--", "abc/notebook.json", "abc/pages/p1.json", "x/y/abc/pages/p.json",
            "notebook.json", "abc/assets/a.json", "abc/pages/sub/p.json", "readme.md", "pages.json"]
    out = git(repo, "-c", "core.attributesFile=" + sync.attributes_file(), *args)
    got = dict(line.rsplit(": merge: ", 1) for line in out.splitlines())
    ours = {"abc/notebook.json", "abc/pages/p1.json", "x/y/abc/pages/p.json", "notebook.json"}
    for path, value in got.items():
        assert value == ("kite-notes" if path in ours else "unspecified"), (path, value)
    assert os.access(sync.MERGE_DRIVER, os.X_OK)
    with open(os.path.join(repo, ".git", "config")) as f:
        assert "kite-notes" not in f.read()


def test_merge_driver_alone(tmp):
    def write(name, body):
        path = os.path.join(tmp, name)
        with open(path, "w") as f:
            f.write(body)
        return path
    base = write("base", model.dumps_page({"id": "p", "items": [stroke("a")]}))
    ours = write("ours", model.dumps_page({"id": "p", "items": [stroke("a"), stroke("b")]}))
    theirs = write("theirs", model.dumps_page({"id": "p", "items": [stroke("a"), stroke("c")]}))
    run = subprocess.run([sys.executable, sync.MERGE_DRIVER, base, ours, theirs], capture_output=True)
    assert run.returncode == 0, run.stderr
    with open(ours) as f:
        assert [i["id"] for i in json.load(f)["items"]] == ["a", "b", "c"]
    # someone else's notebook.json: git's line merge, a conflict when both changed one line
    base = write("b2", '{"x": 1}\n')
    ours = write("o2", '{"x": 2}\n')
    theirs = write("t2", '{"x": 3}\n')
    run = subprocess.run([sys.executable, sync.MERGE_DRIVER, base, ours, theirs], capture_output=True)
    assert run.returncode == 1
    with open(ours) as f:
        assert "<<<<<<<" in f.read()


def test_command_line(tmp):
    bare = hub(tmp)
    a = computer(tmp, "a", bare)
    nb = model.create(a, "CLI")
    env = dict(os.environ, PYTHONPATH=sync.LIB)

    def cli(*args):
        return subprocess.run([sys.executable, "-m", "kitenotes.sync"] + list(args), env=env,
                              capture_output=True, text=True, timeout=60)
    run = cli("push", a, "-m", "From the command line", "--", nb.path)
    assert run.returncode == 0, run.stdout + run.stderr
    assert run.stdout.strip() == "Pushed"
    assert git(bare, "log", "-1", "--format=%s", "main") == "From the command line\n"
    run = cli("status", a)
    assert run.returncode == 0 and bare[:-4] in run.stdout
    assert cli("status", tmp).stdout.strip() == "Saved on this computer"
    git(a, "remote", "set-url", "origin", os.path.join(tmp, "gone.git"))
    run = cli("pull", a)
    assert run.returncode == 1 and run.stdout.strip() == "Couldn't reach the server, will try again later"


# ------------------------------------------------------------- the GLib side --
def _loop_until(GLib, done, seconds=20):
    loop = GLib.MainLoop()

    def check():
        if done():
            loop.quit()
            return False
        return True
    GLib.timeout_add(20, check)
    GLib.timeout_add(seconds * 1000, loop.quit)
    loop.run()


def test_syncer_commits_then_pushes_after_the_delay(tmp):
    from gi.repository import GLib
    bare = hub(tmp)
    a = computer(tmp, "a", bare)
    nb = model.create(a, "Live")
    seen = []
    old = sync.PUSH_DELAY
    sync.PUSH_DELAY = 0.3
    try:
        s = sync.Syncer(a, seen.append)
        s.saved([nb.path], "Live: page 1")
        s.saved([nb.path], "Live: page 1")              # nothing new: no second commit
        _loop_until(GLib, lambda: any(x["state"] == "pushed" for x in seen))
        s.close()
        if s.detached:
            s.detached.wait(timeout=60)
    finally:
        sync.PUSH_DELAY = old
    states = [x["state"] for x in seen]
    assert "committed" in states and "pushing" in states and states[-1] == "pushed", states
    assert states.index("committed") < states.index("pushing")
    assert git(bare, "rev-list", "--count", "main") == "1\n"
    assert seen[-1]["remote"] == bare[:-4] and seen[-1]["when"]
    assert all(set(x) == {"state", "message", "when", "remote", "error", "changed"} for x in seen)


def test_syncer_close_pushes_in_a_detached_process(tmp):
    from gi.repository import GLib
    bare = hub(tmp)
    a = computer(tmp, "a", bare)
    nb = model.create(a, "Bye")
    seen = []
    s = sync.Syncer(a, seen.append)                     # PUSH_DELAY is 30 s: the timer never fires here
    s.saved([nb.path], "Bye: page 1")
    s.close()                                           # returns at once
    assert s._timer is None
    assert s.detached is not None
    assert s.detached.wait(timeout=60) == 0
    s._thread.join(timeout=20)
    assert not s._thread.is_alive()
    assert git(bare, "log", "-1", "--format=%s", "main") == "Bye: page 1\n"
    assert git(a, "status", "--porcelain") == ""
    s.saved([nb.path], "after close")                   # ignored
    ctx = GLib.MainContext.default()
    while ctx.pending():
        ctx.iteration(False)
    assert seen == [] or all(x["state"] != "error" for x in seen)


def test_syncer_outside_git_reports_local(tmp):
    from gi.repository import GLib
    seen = []
    s = sync.Syncer(tmp, seen.append)
    s.saved([tmp], "x")
    s.sync_now()
    _loop_until(GLib, lambda: bool(seen), seconds=5)
    s.close()
    assert [x["state"] for x in seen] == ["local"]
    assert seen[0]["message"] == "Saved on this computer"
    assert s.detached is None and s._thread is None


# ------------------------------------------------------------- review fixes --
def _add_stroke(folder, nb_id, sid, page_index=0):
    book = model.open_notebook(os.path.join(folder, nb_id))
    pid = book.page_ids[page_index]
    book.page(pid)["items"].append(stroke(sid))
    book.save_page(pid)
    return book, pid


def test_waits_for_the_persons_own_merge_or_rebase(tmp):
    repo = computer(tmp, "busy")
    nb = model.create(repo, "Busy")
    g = sync.Git(repo)
    g.commit([nb.path], "first")
    with open(os.path.join(repo, "todo.txt"), "w") as f:
        f.write("one\n")
    git(repo, "add", "todo.txt")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "side")
    with open(os.path.join(repo, "todo.txt"), "w") as f:
        f.write("side\n")
    git(repo, "commit", "-q", "-am", "side")
    git(repo, "checkout", "-q", "main")
    with open(os.path.join(repo, "todo.txt"), "w") as f:
        f.write("main\n")
    git(repo, "commit", "-q", "-am", "main")
    assert subprocess.run(["git", "merge", "-q", "side"], cwd=repo, capture_output=True).returncode != 0
    merge_head = os.path.join(repo, ".git", "MERGE_HEAD")
    assert os.path.exists(merge_head)
    _add_stroke(repo, nb.id, "s")
    waiting = "Waiting: a git merge is in progress in this repository"
    for res in (g.commit([nb.path], "x"), g.pull(), g.push()):
        assert not res["ok"] and res["error"] == waiting, res
    assert g.status()["state"] == "error" and g.status()["message"] == waiting
    assert os.path.exists(merge_head)                     # the person's merge is untouched
    with open(os.path.join(repo, "todo.txt")) as f:
        assert "<<<<<<<" in f.read()
    git(repo, "merge", "--abort")
    assert g.commit([nb.path], "x")["committed"]
    os.makedirs(os.path.join(repo, ".git", "rebase-merge"))
    assert g.pull()["error"] == "Waiting: a rebase is in progress in this repository"
    os.rmdir(os.path.join(repo, ".git", "rebase-merge"))


def test_hooks_and_signing_are_off(tmp):
    repo = computer(tmp, "hooks")
    hook = os.path.join(repo, ".git", "hooks", "pre-commit")
    with open(hook, "w") as f:
        f.write("#!/bin/sh\nsleep 30\nexit 1\n")
    os.chmod(hook, 0o755)
    git(repo, "config", "commit.gpgsign", "true")          # the scratch clone's own setting
    git(repo, "config", "user.signingkey", "NO-SUCH-KEY")
    nb = model.create(repo, "Hooks")
    start = time.monotonic()
    res = sync.Git(repo).commit([nb.path], "x")
    assert res["committed"], res
    assert time.monotonic() - start < 10


def test_a_stopped_command_leaves_no_lock(tmp):
    repo = computer(tmp, "locks")
    g = sync.Git(repo)
    lock = os.path.join(repo, ".git", "index.lock")
    real = sync._run

    def hangs(*args, **kwargs):
        open(lock, "w").close()                           # the command took the lock and was stopped
        return None, "", "timed out"
    sync._run = hangs
    try:
        g._git(["status"])
        assert not os.path.exists(lock)
        open(lock, "w").close()                           # someone else's lock: left alone
        g._git(["status"])
        assert os.path.exists(lock)
    finally:
        sync._run = real
        os.unlink(lock)

    # a real one: a merge driver that never ends is stopped, and git leaves no lock
    bare, a, b, nb_id = two_computers(tmp)
    _add_stroke(a, nb_id, "from-a")
    _add_stroke(b, nb_id, "from-b")
    ga, gb = sync.Git(a), sync.Git(b)
    ga.commit([os.path.join(a, nb_id)], "a")
    gb.commit([os.path.join(b, nb_id)], "b")
    assert ga.push()["pushed"]
    slow = os.path.join(tmp, "slow-driver")
    with open(slow, "w") as f:
        f.write("import time\ntime.sleep(30)\n")      # run by python, like the real driver
    os.chmod(slow, 0o755)
    old_driver, old_timeout = sync.MERGE_DRIVER, sync.NETWORK_TIMEOUT
    sync.MERGE_DRIVER, sync.NETWORK_TIMEOUT = slow, 2
    try:
        start = time.monotonic()
        res = gb.pull()
    finally:
        sync.MERGE_DRIVER, sync.NETWORK_TIMEOUT = old_driver, old_timeout
    assert time.monotonic() - start < 15
    assert res["error"] == "Couldn't merge: git took too long", res
    assert not os.path.exists(os.path.join(b, ".git", "index.lock"))
    assert subprocess.run(["pgrep", "-f", slow], capture_output=True).returncode == 1
    assert gb.pull()["ok"]                                # and the next try works
    book = model.open_notebook(os.path.join(b, nb_id))
    assert {i["id"] for i in book.page(book.page_ids[0])["items"]} == {"from-a", "from-b"}


def test_page_deleted_here_and_edited_there_is_kept(tmp):
    bare, a, b, nb_id = two_computers(tmp)
    na = model.open_notebook(os.path.join(a, nb_id))
    pid = na.page_ids[0]
    second = na.add_page(after=pid)
    ga, gb = sync.Git(a), sync.Git(b)
    ga.commit([na.path], "second page")
    ga.push()
    assert gb.pull()["ok"]
    na.delete_page(second)                                 # deleted on a
    _add_stroke(b, nb_id, "kept", page_index=1)            # written on b
    ga.commit([na.path], "delete")
    gb.commit([os.path.join(b, nb_id)], "write")
    assert ga.push()["pushed"]
    res = gb.push()
    assert res["ok"] and res["pushed"], res
    assert ga.pull()["ok"]
    for folder in (a, b):
        book = model.open_notebook(os.path.join(folder, nb_id))
        assert second in book.page_ids
        assert [i["id"] for i in book.page(second)["items"]] == ["kept"]
        assert git(folder, "status", "--porcelain") == ""
        no_markers(folder)


def test_notebook_deleted_here_and_edited_there_is_kept(tmp):
    import shutil
    bare, a, b, nb_id = two_computers(tmp)
    ga, gb = sync.Git(a), sync.Git(b)
    shutil.rmtree(os.path.join(a, nb_id))
    ga.commit([os.path.join(a, nb_id)], "delete notebook")
    _book, pid = _add_stroke(b, nb_id, "kept")
    gb.commit([os.path.join(b, nb_id)], "write")
    assert ga.push()["pushed"]
    res = gb.push()
    assert res["ok"] and res["pushed"], res
    assert ga.pull()["ok"]
    for folder in (a, b):
        book = model.open_notebook(os.path.join(folder, nb_id))
        assert book.page_ids == [pid]
        assert [i["id"] for i in book.page(pid)["items"]] == ["kept"]
        assert git(folder, "status", "--porcelain") == ""


def test_never_pushes_the_persons_other_commits(tmp):
    bare = hub(tmp)
    repo = computer(tmp, "mixed", bare)
    notes = os.path.join(repo, "Notes")
    nb = model.create(notes, "Mine")
    g = sync.Git(notes)
    g.commit([nb.path], "notes")
    assert g.push()["pushed"]
    with open(os.path.join(repo, "secret-plan.txt"), "w") as f:
        f.write("not for the server\n")
    git(repo, "add", "secret-plan.txt")
    git(repo, "commit", "-q", "-m", "my own work")
    _add_stroke(notes, nb.id, "s")
    g.commit([nb.path], "more notes")
    before = git(bare, "rev-parse", "main")
    res = g.push()
    assert not res["ok"] and res["error"] == "Not pushed: this branch has other commits not sent yet"
    assert g.status()["state"] == "error"
    assert git(bare, "rev-parse", "main") == before
    # with no upstream yet, the whole history counts
    os.makedirs(os.path.join(tmp, "empty"))
    lone_bare = hub(os.path.join(tmp, "empty"))
    git(repo, "remote", "set-url", "origin", lone_bare)
    git(repo, "config", "--unset", "branch.main.remote")
    git(repo, "config", "--unset", "branch.main.merge")
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    assert sync.Git(notes).push()["error"] == "Not pushed: this branch has other commits not sent yet"
    assert git(lone_bare, "for-each-ref") == ""


def test_other_projects_pages_are_not_merged_as_notes(tmp):
    bare = hub(tmp)
    a = computer(tmp, "a", bare)
    proj = os.path.join(a, "site", "pages")
    os.makedirs(proj)
    page = {"format": 1, "id": "home", "items": [{"id": "x", "v": 1}]}
    with open(os.path.join(proj, "home.json"), "w") as f:
        f.write(json.dumps(page, indent=1) + "\n")
    git(a, "add", "site")
    git(a, "commit", "-q", "-m", "site")
    ga = sync.Git(a)
    assert ga.push()["pushed"]
    b = clone(tmp, "b", bare)
    for folder, value in ((a, 2), (b, 3)):
        page["items"][0]["v"] = value
        with open(os.path.join(folder, "site", "pages", "home.json"), "w") as f:
            f.write(json.dumps(page, indent=1) + "\n")
        git(folder, "commit", "-q", "-am", "edit %d" % value)
    assert ga.push()["pushed"]
    res = sync.Git(b).pull()
    assert res["error"] == "Couldn't merge: site/pages/home.json was changed on both computers", res
    assert git(b, "status", "--porcelain") == ""
    # the driver alone: the same page beside a notebook of ours is merged
    work = os.path.join(tmp, "work")
    os.makedirs(os.path.join(work, "nb", "pages"))
    with open(os.path.join(work, "nb", "notebook.json"), "w") as f:
        f.write(model.dumps_notebook({"kind": model.KIND, "id": "nb", "pages": ["p"]}))
    files = []
    for name, items in (("base.json", [stroke("a")]), ("ours.json", [stroke("a"), stroke("b")]),
                        ("theirs.json", [stroke("a"), stroke("c")])):
        files.append(os.path.join(tmp, name))
        with open(files[-1], "w") as f:
            f.write(model.dumps_page({"format": 1, "id": "p", "items": items}))
    run = subprocess.run([sys.executable, sync.MERGE_DRIVER] + files + ["nb/pages/p.json"], cwd=work,
                         capture_output=True)
    assert run.returncode == 0, run.stderr
    with open(files[1]) as f:
        assert [i["id"] for i in json.load(f)["items"]] == ["a", "b", "c"]


def test_temporary_files_are_never_committed(tmp):
    repo = computer(tmp, "temps")
    nb = model.create(repo, "Temps")
    for name in (".kite-notes-abc123", os.path.join("pages", ".kite-notes-x"), os.path.join("assets", "f.png.part")):
        path = os.path.join(nb.path, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("half written")
    assert sync.Git(repo).commit([nb.path], "x")["committed"]
    files = git(repo, "ls-files").split()
    assert files and not any(".kite-notes-" in f or f.endswith(".part") for f in files), files
    assert any(f.endswith("notebook.json") for f in files)


def test_syncer_reports_merged_files_before_the_push(tmp):
    from gi.repository import GLib
    bare, a, b, nb_id = two_computers(tmp)
    _add_stroke(a, nb_id, "from-a")
    ga = sync.Git(a)
    ga.commit([os.path.join(a, nb_id)], "a")
    ga.push()
    seen = []
    s = sync.Syncer(b, seen.append)
    s.saved([os.path.join(b, nb_id)], "nothing new")      # nothing to commit
    _add_stroke(b, nb_id, "from-b")
    s.saved([os.path.join(b, nb_id)], "b")
    s.push_now()
    _loop_until(GLib, lambda: any(x["state"] in ("pushed", "error") for x in seen))
    s.close()
    if s.detached:
        s.detached.wait(timeout=60)
    with_changes = [i for i, x in enumerate(seen) if x["changed"]]
    assert with_changes, seen
    first = seen[with_changes[0]]
    assert first["state"] == "pushing"
    assert any(p.endswith(".json") and nb_id in p for p in first["changed"])
    assert seen[-1]["state"] == "pushed" and not seen[-1]["changed"]
    assert with_changes[0] < len(seen) - 1
