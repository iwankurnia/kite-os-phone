"""What tests/webapps/run does inside the desk: each line one thing that was
seen to be so with the real Brave. Exit status 1 when one was not."""
import glob
import json
import os
import signal
import subprocess
import sys
import time

sys.path[:0] = ["/usr/lib/kite/webapps", "/usr/lib/kite/shell", "/tests/shell"]
from kitewebapps import background, brave, lock, pipe, store  # noqa: E402

PROGRAM = "/usr/lib/kite/webapps/kite-webapp"
FOLDER = "/tmp/webapps-site"
PORT = 8123
failed = []


def say(ok, words):
    print("  %s   %s" % ("ok  " if ok else "FAIL", words), flush=True)
    if not ok:
        failed.append(words)


def until(true, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = true()
        if got:
            return got
        time.sleep(0.05)
    return None


def windows():
    out = subprocess.run(["kite-wf", "call", "window-rules/list-views"], stdout=subprocess.PIPE, text=True).stdout
    return [v for v in json.loads(out or "[]") if v.get("role") == "toplevel"]


def window_of(ident):
    return next((v for v in windows() if store.of_window(v.get("app-id")) == "kite-webapp-" + ident), None)


def pages():
    """What the site's page said of itself, each time it was opened."""
    try:
        lines = open(FOLDER + "/log").read().split("\n")
    except OSError:
        return []
    return [json.loads(line.split(" page=", 1)[1]) for line in lines if " page=" in line]


def log():
    try:
        return open(FOLDER + "/log").read()
    except OSError:
        return ""


def notes():
    try:
        return json.load(open(os.path.expanduser("~/.local/state/kite/notification-list.json")))["notes"]
    except (OSError, ValueError, KeyError):
        return []


def write(words):
    with open(FOLDER + "/say.tmp", "w") as f:
        f.write(words)
    os.rename(FOLDER + "/say.tmp", FOLDER + "/say")


def app(ident, path="/", **more):
    return store.save(dict({"id": ident, "name": "App " + ident, "url": "http://localhost:%d%s" % (PORT, path), "created": 1}, **more))


def run(*argv):
    return subprocess.Popen([PROGRAM] + list(argv), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def browsers(ident):
    found = []
    for path in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            words = open(path, "rb").read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if "/%s/profile" % ident in words and "--type=" not in words and "/opt/" in words.split(" ")[0]:
            found.append(int(path.split("/")[2]))
    return found


os.makedirs(FOLDER, exist_ok=True)
SITE = [sys.executable, "-B", "/tests/shell/webapps_site.py", str(PORT), FOLDER]
site = subprocess.Popen(SITE)
subprocess.run("printf pw | gnome-keyring-daemon --replace --unlock --components=secrets", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
time.sleep(1)
try:
    print("== windows")
    app("chat1")
    app("chat2")
    started = time.monotonic()
    run("open", "chat1")
    say(until(lambda: window_of("chat1")), "a window, and its app id ends in the app's name (%.1f s)" % (time.monotonic() - started))
    run("open", "chat2")
    say(until(lambda: window_of("chat2")) and window_of("chat1")["app-id"] != window_of("chat2")["app-id"], "two apps of one address are told apart")
    if not until(lambda: len(pages()) >= 2, 60):
        print(log(), windows())
        sys.exit("the pages did not come up")
    seen = pages()[0]
    say(seen["perm"] == "granted", "the site need not ask about notifications")
    write("From a window")
    note = until(lambda: next((n for n in notes() if n["summary"] == "From a window"), None))
    say(note and note["app_name"].startswith("App chat") and note["desktop_entry"].startswith("kite-webapp-chat") and note["body"] == "through the worker",
        "a window's message has the app's name")
    run("open", "chat1").wait(10)
    say(len(browsers("chat1")) == 1 and len([v for v in windows() if "chat1" in v["app-id"]]) == 1, "opened again it comes to the front, no second one")
    subprocess.run([PROGRAM, "stop", "chat2"])

    print("== a check")
    subprocess.run([PROGRAM, "stop", "chat1"])
    before = len(pages())
    check = run("check", "chat1", "--now")
    page = until(lambda: len(pages()) > before and pages()[-1])
    say(page and page["vis"] == "hidden" and not page["focus"], "the page knows that nobody looks at it")
    say(page and page["agent"] == seen["agent"] and page["brands"] == seen["brands"] and "Headless" not in page["agent"], "it is the same browser to the site")
    say(page and page["cookie"].startswith("c") and page["seen"] == "x", "what the window stored is there: cookies, storage")
    say(page and page["trace"] == [], "the way out cannot be seen by the site")
    say(not window_of("chat1"), "no window")
    write("From a check")
    note = until(lambda: next((n for n in notes() if n["summary"] == "From a check"), None))
    say(note and note["app_name"] == "App chat1" and note.get("address", "").endswith("/room/7") and note.get("picture"),
        "a message: the app's name, its address, its picture%s" % ("" if note and note.get("picture") and note.get("address") else ": %r" % (note,)))
    say(until(lambda: next((n for n in notes() if n["summary"] == "Page: From a check"), None)), "and one the page itself made")
    say(until(lambda: "shown=Page: From a check" in log() and "list=1" in log(), 5), "the site sees that they were shown")
    code = check.wait(60)
    state = store.state("chat1")
    say(code == 0 and state["result"] == "ok" and 18 < state["took"] < 60 and browsers("chat1") == [], "it ends by itself when the page is quiet (%s s, %s bytes)" % (
        state["took"], state["bytes"]))

    print("== what a chat needs")

    def checked(ident, path, longest=3):
        """One check of that page from its start to its end: (its state, what it sent)."""
        app(ident, path, longest=longest)
        before = {n["id"] for n in notes()}
        subprocess.run([PROGRAM, "check", ident, "--now"], timeout=240, stdout=subprocess.DEVNULL)
        time.sleep(1.5)
        return store.state(ident), [n["summary"] for n in notes() if n["id"] not in before]
    state, sent = checked("half1", "/half")
    say(state["result"] == "ok" and sorted(sent) == ["Half", "Second"], "half an emoji in a message costs neither it nor the next: %s" % sent)
    state, sent = checked("sock1", "/socket-page")
    say(sent == ["Over the socket"] and 55 < state["took"] < 80, "a message after 26 s over a socket comes; the check took %s s" % state["took"])
    state, sent = checked("slow1", "/slow-page")
    say("After a slow line" in sent and 24 < state["took"] < 50, "a script that takes 24 s is waited for; the check took %s s" % state["took"])
    state, sent = checked("count1", "/count")
    say(sent == ["3 unread"] and state["took"] < 30, "a bare number is told (%s s)" % state["took"])
    checked("frames1", "/frames")
    drawn = int((log().rsplit("drawn=", 1) + ["0"])[1].split("\n")[0])
    say("frames=hidden" in log() and "cancelled" not in log() and 2 < drawn < 210, "a page that waits for its first frames begins, and then rests (%d)" % drawn)

    state, _sent = checked("people1", "/people")
    say(state["result"] == "ok", "a search for people is no sign-in, and a 404 that works is no failure")
    state, _sent = checked("name1", "/name-first")
    say(state["result"] == "signed-out", "a form that wants a name first is one")

    print("== numbers and sign-ins while connected")
    before = {n["id"] for n in notes()}
    app("blink1", "/blink")
    app("renew1", "/renew")
    store.note("renew1", proved=True)
    both = [run("stay", "blink1"), run("stay", "renew1")]

    def told(ident):
        return [n["summary"] for n in reversed(notes()) if n["id"] not in before and n["desktop_entry"] == "kite-webapp-" + ident]
    say(until(lambda: told("blink1") == ["3 unread"], 25), "a number that a script puts into the title")
    say(until(lambda: told("renew1") == ["App renew1 wants you to sign in again"], 30), "a sign-in is told")
    more = until(lambda: told("blink1") != ["3 unread"], 40)
    time.sleep(25)
    say(more and told("blink1")[-1:] == ["4 unread"] and len(told("blink1")) <= 2 and len(told("renew1")) == 1,
        "a title that blinks counts once, a sign-in that renews itself too: %s %s" % (told("blink1"), told("renew1")))
    for ident in ("blink1", "renew1"):
        subprocess.run([PROGRAM, "stop", ident])

    print("== a connection whose site goes away")
    app("away1", "/away")
    link = run("stay", "away1")
    until(lambda: "away=1" in log(), 20)
    say(until(lambda: store.state("away1")["result"] == "ok", 30), "connected")
    site.terminate()
    site.wait()
    say(until(lambda: store.state("away1")["result"] == "unreachable", 20), "the site has gone and the page loaded itself again: not connected")
    site = subprocess.Popen(SITE)
    until(lambda: subprocess.run(["python3", "-c", "import socket; socket.create_connection(('127.0.0.1', %d))" % PORT], stderr=subprocess.DEVNULL).returncode == 0)
    started = time.monotonic()
    say(until(lambda: store.state("away1")["result"] == "ok", 80), "back by itself after %.0f s" % (time.monotonic() - started))
    subprocess.run([PROGRAM, "stop", "away1"])

    print("== taking turns")
    app("chat1", background="always")               # the shell sees the file and connects by itself
    say(until(lambda: lock.holder("chat1") == "stay" and store.state("chat1")["running"] == "stay", 25), "the shell connects it")
    write("While connected")
    say(until(lambda: next((n for n in notes() if n["summary"] == "While connected"), None), 8), "a message at once")
    started = time.monotonic()
    run("open", "chat1")
    say(until(lambda: window_of("chat1")), "its window after %.1f s" % (time.monotonic() - started))
    say(len(browsers("chat1")) == 1, "one browser")
    os.kill(int(os.readlink(store.profile_dir("chat1") + "/SingletonLock").rsplit("-", 1)[1]), signal.SIGTERM)
    say(until(lambda: lock.holder("chat1") == "stay", 25), "closed, it is connected again")
    for pid in browsers("chat1"):
        os.kill(pid, signal.SIGKILL)
    started = time.monotonic()
    run("open", "chat1")
    say(until(lambda: window_of("chat1")), "killed, it opens all the same (%.1f s)" % (time.monotonic() - started))
    app("chat1", background="off")
    subprocess.run([PROGRAM, "stop", "chat1"])

    print("== a worker")
    there = background.Page(store.load("chat1"), brave.find(), 60)
    got = []
    there.show = lambda word: got.append(word["title"])
    known = {}
    there.b.on("ServiceWorker.workerRegistrationUpdated", lambda p, _s: known.update({r["registrationId"]: 1 for r in p["registrations"]}))
    there.open()
    until(lambda: there.b.step(0.2) and False, 2)
    there.b.ask("ServiceWorker.enable", session=there.session)
    until(lambda: there.b.step(0.1) and False or known, 5)
    for n in range(2):
        for number in known:
            there.b.ask("ServiceWorker.deliverPushMessage", session=there.session, origin="http://localhost:%d" % PORT, registrationId=number, data="hello")
        until(lambda: there.b.step(0.1) and False or len(got) > n, 5)
        there.b.ask("Page.reload", session=there.session)
        until(lambda: there.b.step(0.1) and False, 1)
    say(got == ["Push", "Push"], "a push to the service worker is taken, after a reload too: %s" % got)
    there.close()

    print("== a site that takes liberties")
    app("bad01", "/naughty", longest=1)
    before = {tuple(sorted(os.listdir(os.path.expanduser("~/" + d)))) for d in ("Downloads", "Desktop", "")}
    count, count_notes = len(windows()), len(notes())
    subprocess.run([PROGRAM, "check", "bad01", "--now"], timeout=120)
    said = log()
    say(len(windows()) == count, "it opened no window")
    say({tuple(sorted(os.listdir(os.path.expanduser("~/" + d)))) for d in ("Downloads", "Desktop", "")} == before and
        not glob.glob(os.path.expanduser("~/**/evil.sh*"), recursive=True), "it saved nothing")
    say("after-alert=1" in said, "a question does not hold it up")
    say("media=" in said and "media=yes" not in said and "place=yes" not in said, "no microphone, camera or place")
    say(0 < len(notes()) - count_notes <= 20, "a hundred messages became %d" % (len(notes()) - count_notes))
    app("busy1", "/never", longest=1)
    subprocess.run([PROGRAM, "check", "busy1", "--now"], timeout=120)
    state = store.state("busy1")
    say(state["result"] == "limit" and 58 < state["took"] < 75, "a page that never rests is ended (%s s)" % state["took"])
    app("gone1", "/")
    store.change("gone1", url="http://localhost:9/")
    subprocess.run([PROGRAM, "check", "gone1", "--now"], timeout=60)
    say(store.state("gone1")["result"] == "unreachable" and store.state("gone1")["took"] < 20, "one that is not there: said so")

    print("== the keyring")
    subprocess.run(["busctl", "--user", "call", "org.freedesktop.secrets", "/org/freedesktop/secrets", "org.freedesktop.Secret.Service", "Lock", "ao", "1",
                    "/org/freedesktop/secrets/collection/login"], stdout=subprocess.DEVNULL)
    said = subprocess.run([PROGRAM, "check", "chat1", "--now"], stderr=subprocess.PIPE, text=True, timeout=30)
    time.sleep(2)
    say(said.returncode == 3 and "passwords" in said.stderr and not any("gcr" in v["app-id"] for v in windows()), "locked: no check and no question")
except pipe.Gone as e:
    say(False, "Brave has gone: %s" % e)
finally:
    for ident in store.ids():
        subprocess.run([PROGRAM, "stop", ident])
    site.terminate()
print("%d failed" % len(failed) if failed else "all of it")
sys.exit(bool(failed))
