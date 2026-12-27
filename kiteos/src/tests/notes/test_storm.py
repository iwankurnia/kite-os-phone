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
