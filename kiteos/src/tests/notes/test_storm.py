"""Two computers write into one notebook at once, page after page, each saving aside while git pulls and pushes: real git, the
window's own saving. Every stroke of both is there at the end, on both. And the power goes in the middle of saves."""
import os
import random
import signal
import subprocess
import sys
import threading
import time

from kitenotes import model, sync
from test_saving import Window, quiet_canvas, stroke
from test_sync import two_computers

STROKES = int(os.environ.get("KITE_STORM", "40"))


def computer(folder, nb_id):
    nb = model.open_notebook(os.path.join(folder, nb_id))
    w = Window(nb)
    w.canvas, w.syncer, w.keys, w.thumbs = quiet_canvas(), None, {}, {}
    w._schedule_save = lambda: None
    w.saved_nb = model.copy.deepcopy(nb.data)
    return w


def test_two_computers_at_once(tmp):
    _bare, a, b, nb_id = two_computers(tmp)
    rnd = random.Random(7)
    sides = [(computer(folder, nb_id), sync.Git(folder), name) for folder, name in ((a, "a"), (b, "b"))]
    for w, git, _name in sides:
        w.nb.guard = git.files              # as the window has it from its Syncer
        w.nb.page(w.nb.page_ids[0])
    ended, wrong = threading.Event(), []

    def exchange(w, git, name):             # as the Syncer's thread does, only without a pause
        while not ended.is_set():
            try:
                git.commit([w.nb.path], name)
                git.pull()
                git.push()
            except Exception as e:          # noqa: BLE001
                wrong.append(e)
                return
    threads = [threading.Thread(target=exchange, args=side) for side in sides]
    for t in threads:
        t.start()
    made = {"a": [], "b": []}
    try:
        for n in range(STROKES):
            for w, _git, name in sides:
                made[name].append("%s%d" % (name, n))
                w.write(w.nb.page_ids[0], stroke(made[name][-1], 100 * n, 500))
                if rnd.random() < .2:
                    assert w.save_now()
                else:
                    w._write_aside()        # (the next one waits for it: only as long as the disk takes)
                if n % 15 == 11:                # other paper: the whole page is written as it is here
                    w._written()
                    with _git.files:
                        w._news_first()
                        w.nb.page(w.nb.page_ids[0])["pattern"] = rnd.choice(("dots", "lines"))
                        w.nb.save_page(w.nb.page_ids[0])
                if n % 15 == 7:
                    w._written()
                    with _git.files:
                        w._news_first()
                        w.nb.add_page()
            time.sleep(rnd.random() * .05)
        for w, _git, _name in sides:
            assert w.save_now()
    finally:
        ended.set()
        for t in threads:
            t.join(60)
    assert not wrong, wrong
    for _round in range(3):
        for w, git, name in sides:
            git.commit([w.nb.path], name)
            git.pull()
            git.push()
    for w, _git, name in sides:
        nb = model.open_notebook(w.nb.path)
        there = {i["id"] for i in nb.page(nb.page_ids[0])["items"]}
        lost = [s for s in made["a"] + made["b"] if s not in there]
        assert not lost, "on %s: %d of %d are gone: %s" % (name, len(lost), 2 * STROKES, lost[:9])
        assert len(nb.page_ids) == 1 + 2 * len([n for n in range(STROKES) if n % 15 == 7]), nb.page_ids


GIT = """
import sys
sys.path[:0] = [%r]
from kitenotes import sync
git = sync.Git(sys.argv[1])
lock = sync.RepoLock(git)
lock.acquire()
print("go", flush=True)
git.commit([sys.argv[2]], "x"), git.pull(), git.push()
""" % os.path.dirname(os.path.dirname(os.path.abspath(model.__file__)))


def test_notes_is_ended_while_git_works(tmp):
    """The battery is empty, the memory short: git's locks and half a merge stay behind, and there is no terminal on a phone. The
    next start goes on, and nothing of either computer is lost."""
    rnd = random.Random(3)
    for n in range(int(os.environ.get("KITE_CUTS", "12"))):
        os.makedirs(os.path.join(tmp, str(n)))
        _bare, a, b, nb_id = two_computers(os.path.join(tmp, str(n)))
        ours, theirs = (model.open_notebook(os.path.join(folder, nb_id)) for folder in (a, b))
        pid, git, other = ours.page_ids[0], sync.Git(a), sync.Git(b)
        theirs.page(pid)["items"].append(stroke("theirs", 100, 100))
        theirs.save_page(pid)
        new = theirs.add_page()
        other.commit([theirs.path], "b")
        assert other.push()["pushed"]
        ours.page(pid)["items"].append(stroke("mine", 100, 900))
        ours.save_page(pid)
        ours.save_notebook()
        it = subprocess.Popen([sys.executable, "-c", GIT, a, ours.path], stdout=subprocess.PIPE, start_new_session=True)
        it.stdout.readline()
        time.sleep(rnd.random() * .3)
        it.kill()
        for _more in range(3):                  # whatever it had started
            for number in filter(str.isdigit, os.listdir("/proc")):
                try:
                    if os.readlink("/proc/%s/cwd" % number).startswith(a):
                        os.kill(int(number), signal.SIGKILL)
                except OSError:
                    continue
        it.wait()
        if n % 3 == 0:                          # each of git's ways to be cut off, also when the moment missed it
            with open(os.path.join(a, ".git", sync.WORK), "w"), open(os.path.join(a, ".git", rnd.choice(
                    ("index.lock", "HEAD.lock", "ORIG_HEAD.lock"))), "w"):
                pass
        ours = model.open_notebook(ours.path)
        ours.page(pid)["items"].append(stroke("after", 100, 1900))
        ours.save_page(pid)
        ours.save_notebook()
        assert git.commit([ours.path], "y")["ok"], git.error
        for each in (git, other):
            assert each.pull()["ok"] and each.push()["ok"], each.error
        for folder in (a, b):
            nb = model.open_notebook(os.path.join(folder, nb_id))
            assert sorted(i["id"] for i in nb.page(pid)["items"]) == ["after", "mine", "theirs"] and nb.page_ids == [pid, new]
        assert not os.path.exists(os.path.join(a, ".git", sync.WORK))


def test_what_git_had_half_written_is_not_kept(tmp):
    """The power goes as git has put a merge's files in their place: it does not wait for the disk, and they are cut short."""
    _bare, a, b, nb_id = two_computers(tmp)
    ours, theirs = (model.open_notebook(os.path.join(folder, nb_id)) for folder in (a, b))
    git, other, pid = sync.Git(a), sync.Git(b), ours.page_ids[0]
    theirs.page(pid)["items"].append(stroke("theirs", 100, 100))
    theirs.save_page(pid)
    new = theirs.add_page()
    picture = theirs.asset_path(theirs.add_asset(b"a picture" * 500, "png"))
    other.commit([theirs.path], "b")
    assert other.push()["pushed"]
    git._git(["fetch", "-q"])
    for name, there in (("pages/%s.json" % pid, b""), ("pages/%s.json" % new, b'{"items": ['), (os.path.relpath(picture, theirs.path), b"a pic")):
        os.makedirs(os.path.dirname(os.path.join(ours.path, name)), exist_ok=True)
        with open(os.path.join(ours.path, name), "wb") as f:
            f.write(there)
    with open(os.path.join(a, ".git", sync.WORK), "w", encoding="ascii") as f:
        f.write(git._out(["rev-parse", "origin/" + git.branch()]))
    assert git.commit([ours.path], "y")["ok"] and git.pull()["ok"], git.error
    ours = model.open_notebook(ours.path)
    assert [i["id"] for i in ours.page(pid)["items"]] == ["theirs"] and ours.page_ids == [pid, new]
    with open(ours.asset_path(os.path.relpath(picture, theirs.path)), "rb") as f:
        assert f.read() == b"a picture" * 500


def test_somebody_elses_lock_and_merge_stay(tmp):
    _bare, a, _b, _nb_id = two_computers(tmp)
    git = sync.Git(a)
    lock, head = os.path.join(a, ".git", "index.lock"), os.path.join(a, ".git", "MERGE_HEAD")
    with open(lock, "w"):
        pass
    assert not git.commit([a], "x")["ok"] and os.path.exists(lock)
    with open(head, "w", encoding="ascii") as f:
        f.write("0" * 40 + "\n")
    with open(os.path.join(a, ".git", sync.WORK), "w", encoding="ascii") as f:
        f.write(git.head())
    assert not git.pull()["ok"] and os.path.exists(head), "a merge of somebody else's was touched"


def test_a_git_that_somebody_runs_does_not_lose_what_was_cut(tmp):
    """A "git log" that stands open in a terminal: Notes waits, and still knows afterwards what it had begun."""
    _bare, a, _b, _nb_id = two_computers(tmp)
    git, lock, work = sync.Git(a), os.path.join(a, ".git", "index.lock"), os.path.join(a, ".git", sync.WORK)
    for path in (lock, work):
        open(path, "w").close()
    was, sync.LOCK_WAIT, git._somebody_runs_git = sync.LOCK_WAIT, 0, lambda: True
    try:
        nb = model.open_notebook(os.path.join(a, _nb_id))
        nb.page(nb.page_ids[0])["items"].append(stroke("one", 0, 0))
        nb.save_page(nb.page_ids[0])
        found = git.commit([nb.path], "x")
        assert not found["ok"] and "another git program" in found["error"] and os.path.exists(work)
    finally:
        sync.LOCK_WAIT = was
    del git._somebody_runs_git
    assert git.commit([nb.path], "x")["committed"] and not os.path.exists(lock), git.error


def test_a_cut_merge_with_a_conflict_and_somebody_who_writes_on(tmp):
    """The person's own file differs on both computers, Notes was ended before it could take its merge back, and a page is written
    before that is noticed: git's --abort refuses then, and nothing was synced any more."""
    _bare, a, b, nb_id = two_computers(tmp)
    ours, theirs = (model.open_notebook(os.path.join(folder, nb_id)) for folder in (a, b))
    git, other, pid = sync.Git(a), sync.Git(b), ours.page_ids[0]
    own = os.path.join(a, "list.txt")
    for folder, words in ((b, "theirs"), (a, "ours")):
        with open(os.path.join(folder, "list.txt"), "w", encoding="ascii") as f:
            f.write(words + "\n")
    theirs.page(pid)["items"].append(stroke("theirs", 100, 100))
    theirs.save_page(pid)
    new = theirs.add_page()
    other.commit([b], "b")
    assert other.push()["pushed"]
    ours.page(pid)["items"].append(stroke("ours", 200, 200))
    ours.save_page(pid)
    git.commit([a], "a")
    git._git(["fetch", "-q"])
    merged = git._out(["rev-parse", "origin/" + git.branch()])
    git._git(["merge", "-q", "--no-edit", "--allow-unrelated-histories", merged], config=git._merge_config())
    assert os.path.exists(os.path.join(a, ".git", "MERGE_HEAD"))
    with open(os.path.join(a, ".git", sync.WORK), "w", encoding="ascii") as f:
        f.write(merged)
    page = model.open_notebook(ours.path)
    page.page(pid)["items"].append(stroke("since", 300, 300))
    page.save_page(pid)
    found = git.commit([ours.path], "x")
    assert found["ok"] and not git.busy(), found
    with open(own, encoding="ascii") as f:
        assert f.read() == "ours\n"
    there = model.open_notebook(ours.path)
    assert {"ours", "since"} <= {i["id"] for i in there.page(pid)["items"]}
    assert "list.txt" in git.pull()["error"]                # said, and nothing of it left behind
    with open(own, "w", encoding="ascii") as f:             # settled by the person
        f.write("theirs\n")
    git.commit([a], "as there")
    assert git.pull()["ok"] and git.push()["ok"], git.error
    there = model.open_notebook(ours.path)
    assert {i["id"] for i in there.page(pid)["items"]} == {"ours", "theirs", "since"} and new in there.page_ids


CUT = """
import os, signal, sys
sys.path[:0] = [%r, %r]
from kitenotes import model
steps = int(sys.argv[2])
def counted(real):
    def call(*args, **named):
        global steps
        steps -= 1
        if steps < 0:
            os.kill(os.getpid(), signal.SIGKILL)
        return real(*args, **named)
    return call
nb = model.open_notebook(sys.argv[1])
if sys.argv[3] == "change":
    nb.unlock("secret words")
pid = nb.page_ids[0]
nb.page(pid)
for name in ("replace", "fsync", "unlink", "fdopen", "makedirs"):
    setattr(os, name, counted(getattr(os, name)))
if sys.argv[3] == "save":
    nb.page(pid)["items"].append(dict(nb.page(pid)["items"][0], id="two"))
    nb.save_page(pid)
    nb.save_notebook()
elif sys.argv[3] == "encrypt":
    nb.encrypt("secret words")
else:
    nb.change_password("other words")
""" % (os.path.dirname(os.path.dirname(os.path.abspath(model.__file__))), os.path.dirname(os.path.abspath(__file__)))


def test_the_power_goes_at_every_step(tmp):
    import shutil
    for what in ("save", "encrypt", "change"):
        for steps in range(200):
            nb = model.create(os.path.join(tmp, what, str(steps)), "Test")
            pid = nb.page_ids[0]
            nb.page(pid)["items"] = [stroke("one", 0, 0), {"id": "pic", "type": "image", "asset": nb.add_asset(b"a picture", "png"), "x": 0, "y": 0, "w": 9, "h": 9, "t": 1}]
            nb.save_page(pid)
            if what == "change":
                nb.encrypt("secret words")
            done = subprocess.run([sys.executable, "-B", "-c", CUT, nb.path, str(steps), what], capture_output=True, text=True)
            again = model.open_notebook(nb.path)
            if again.encrypted:
                for words in ("secret words", "other words"):
                    try:
                        again.unlock(words)
                        break
                    except Exception:       # noqa: BLE001  (crypt.WrongPassword)
                        continue
                assert again.codec is not None, (what, steps, "no password opens it")
            page = again.page(pid)
            ids = [i["id"] for i in page["items"]]
            assert ids[:2] == ["one", "pic"] and not any("enc" in i for i in page["items"]) and not again.damaged, (what, steps, ids, again.damaged)
            assert again.asset_bytes(page["items"][1]["asset"]) == b"a picture", (what, steps)
            shutil.rmtree(nb.path)
            if done.returncode != -signal.SIGKILL:
                assert done.returncode == 0, done.stderr
                break
        assert 4 < steps < 199, (what, steps)
