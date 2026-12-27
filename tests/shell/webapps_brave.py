#!/usr/bin/python3
"""A pretended Brave for the tests of Web Apps: it speaks the pipe as the real
one does (as far as kitewebapps/background.py asks), or stands there as a
window. What it was asked is written to $FAKE_BRAVE_LOG, one line of JSON each.

What the page does comes from the address: "#" is not used, the path says it:
  /quiet          loads one thing and is done
  /messages       tells two messages, one of them an attack
  /busy           asks for something new all the time
  /signin         goes to /login
  /gone           cannot be reached
  /hang           never answers the navigation
  /crash          the page crashes
  /popup          opens a window by itself, asks a question
  /half           sends half an emoji in a message, then an ordinary one
  /socket         opens a connection that says something new after 2 s
  /count          shows "(3)" in its title and tells nothing
  /badge          sets a number on its icon
  /502            is there and says 502 (/404, /429 too)
  /late-form      shows a field for a password after 0.3 s
  /new-form       shows one, and loads itself again every 0.5 s
  /form           shows a field for a password
  /reload         loads itself again after 0.3 s and finds nothing
  $FAKE_BRAVE_DOWN (a file): while it is there nothing can be reached
$FAKE_BRAVE_DEAF=1: it does not end when it is asked to."""
import json
import os
import select
import signal
import sys
import time

ARGS = sys.argv[1:]
LOG = os.environ.get("FAKE_BRAVE_LOG")
DEAF = bool(os.environ.get("FAKE_BRAVE_DEAF"))


def log(what, **more):
    if LOG:
        with open(LOG, "a") as f:
            f.write(json.dumps(dict(more, what=what, pid=os.getpid())) + "\n")


def option(name):
    return next((a.split("=", 1)[1] for a in ARGS if a.startswith(name + "=")), "")


if DEAF:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
log("start", args=ARGS, headless="--headless=new" in ARGS)

if "--headless=new" not in ARGS:                # a window
    lock = os.path.join(option("--user-data-dir"), "SingletonLock")
    os.symlink("here-%d" % os.getpid(), lock)
    end = time.time() + float(os.environ.get("FAKE_BRAVE_WINDOW", "60"))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        while time.time() < end:
            time.sleep(0.05)
    finally:
        os.unlink(lock)
        log("window gone")
    sys.exit(0)


def send(**message):
    os.write(4, json.dumps(message).encode() + b"\0")


def event(method, session=None, **params):
    send(method=method, params=params, **({"sessionId": session} if session else {}))


buffer, targets, binding, laters, at = b"", 0, "", [], ""
came = 0.0


def later(seconds, function):
    laters.append((time.time() + seconds, function))


def request(number, path, size=100, kind="Fetch"):
    event("Network.requestWillBeSent", "S2", requestId=str(number), type=kind, request={"url": "http://x" + path, "method": "GET"})
    event("Network.loadingFinished", "S2", requestId=str(number), encodedDataLength=size)


def word(**what):
    event("Runtime.bindingCalled", "S2", name=binding, payload=json.dumps(dict({"k": "show"}, **what)))


def page(url):
    """What the page does once it is there."""
    path = "/" + url.split("/", 3)[3].split("?")[0]
    event("Page.frameNavigated", "S2", frame={"id": "F", "url": url})
    if path == "/quiet":
        request(1, "/a", 5000)
        event("Network.requestWillBeSent", "S2", requestId="9", type="EventSource", request={"url": "http://x/events", "method": "GET"})
    elif path == "/messages":
        word(id="a", title="Ann", body="hello <b>there</b> & co", tag="ann", url=url.split("/messages")[0] + "/room/1", icon="")
        word(id="b", title="\u202eevil\nExec=x", body="x" * 9000, url="https://elsewhere.example/", icon="not base64!")
        event("Runtime.bindingCalled", "S2", name="_other", payload="{}")
        event("Runtime.bindingCalled", "S2", name=binding, payload="[1,2")
        event("Runtime.bindingCalled", "S2", name=binding, payload="[]")
    elif path == "/busy":
        def more(n=0):
            request(100 + n, "/new/%d" % n, 9000)
            later(0.2, lambda: more(n + 1))
        more()
    elif path == "/signin":
        event("Page.frameNavigated", "S2", frame={"id": "F", "url": url.replace("/signin", "/login")})
    elif path == "/strangers":
        event("Page.frameNavigated", "S2", frame={"id": "F", "url": "http://www.example.org/buy-it"})
    elif path == "/half":
        word(id="a", title="Ann \ud83d", body="see you \ud83d…", tag="t\ud83d", icon="", url="/x\ud83d")
        word(id="b", title="Second", body="", tag="", icon="", url="")
        word(id="c", title={"x": 1}, body=[1], tag=7, icon=5, url=None)
    elif path == "/socket":
        event("Network.webSocketCreated", "S2", requestId="77", url="ws://x/")
        for n in range(20):
            later(n / 10, lambda: event("Network.webSocketFrameReceived", "S2", requestId="77", response={"payloadData": "ping"}))
        later(2, lambda: event("Network.webSocketFrameReceived", "S2", requestId="77", response={"payloadData": "x" * 400}))
        later(2, lambda: word(id="a", title="Over the socket", body="", tag="", icon="", url=""))
    elif path == "/count":
        if int(os.environ.get("FAKE_BRAVE_COUNT", "3")):
            word(k="count", id="", n=int(os.environ.get("FAKE_BRAVE_COUNT", "3")))
    elif path == "/late-form":
        pass
    elif path == "/new-form":                   # a sign-in that renews itself
        later(0.5, lambda: page(url))
    elif path == "/badge":
        word(k="badge", id="", n=5)
    elif path == "/reload":
        later(0.3, lambda: reach(url))
    elif path == "/crash":
        event("Target.targetCrashed", targetId="T2")
    elif path == "/popup":
        event("Target.attachedToTarget", sessionId="S9", waitingForDebugger=True, targetInfo={"targetId": "T9", "type": "page", "url": "http://x/ad"})
        event("Page.javascriptDialogOpening", "S2", type="alert", message="hello")
        event("Target.attachedToTarget", sessionId="S5", waitingForDebugger=True, targetInfo={"targetId": "T5", "type": "service_worker", "url": "http://x/sw.js"})


def reach(url):
    """The page is loaded (again): there, or Brave's own page that says it is not."""
    if os.path.exists(os.environ.get("FAKE_BRAVE_DOWN", "/nonexistent")):
        event("Page.frameNavigated", "S2", frame={"id": "F", "url": "chrome-error://chromewebdata/", "unreachableUrl": url})
        return
    page(url)


def answer(message):
    global at, came, targets, binding
    method, params, session = message["method"], message.get("params") or {}, message.get("sessionId")
    log("ask", method=method, params=params, session=session)
    result = {}
    if method == "Browser.getVersion":
        result = {"userAgent": "Mozilla/5.0 HeadlessChrome/159.0.0.0 Safari/537.36"}
    elif method == "Target.getTargets":
        result = {"targetInfos": [{"targetId": "T1", "type": "page", "url": "about:blank"}]}
    elif method == "Target.createTarget":
        result = {"targetId": "T2"}
    elif method == "Target.attachToTarget":
        result = {"sessionId": "S1"}
    elif method == "Runtime.evaluate":
        if "querySelectorAll" in params["expression"]:
            result = {"result": {"value": {"status": next((n for n in (404, 502, 429) if "/%d" % n in at), 200), "title": "",
                                           "asks": "/form" in at or "/new-form" in at or "/late-form" in at and time.time() > came + 0.3}}}
        else:
            result = {"result": {"value": {"brands": [{"brand": "Brave", "version": "159"}], "platform": "Linux"}}}
    elif method == "Page.createIsolatedWorld":
        result = {"executionContextId": 9}
    elif method == "Target.setAutoAttach" and session is None:
        send(id=message["id"], result={})
        for n in ("1", "2"):
            event("Target.attachedToTarget", sessionId="S" + n, waitingForDebugger=False,
                  targetInfo={"targetId": "T" + n, "type": "page", "url": "about:blank"})
        return
    elif method == "Runtime.addBinding":
        binding = params["name"]
    elif method == "Page.navigate":
        url = at = params["url"]
        came = time.time()
        if "/hang" in url:
            return
        if "/gone" in url or os.path.exists(os.environ.get("FAKE_BRAVE_DOWN", "/nonexistent")):
            event("Page.frameNavigated", "S2", frame={"id": "F", "url": "chrome-error://chromewebdata/", "unreachableUrl": url})
            result = {"errorText": "net::ERR_NAME_NOT_RESOLVED"}
        else:
            later(0.02, lambda: page(url))
    elif method == "Runtime.runIfWaitingForDebugger" and session == "S5":
        event("Debugger.paused", "S5", reason="instrumentation")
    elif method == "Browser.close":
        send(id=message["id"], result={})
        if not DEAF:
            log("closed")
            sys.exit(0)
        return
    send(id=message["id"], result=result)


while True:
    wait = max(0, min([when for when, _f in laters], default=time.time() + 30) - time.time())
    if select.select([3], [], [], wait)[0]:
        got = os.read(3, 65536)
        if not got:
            log("pipe gone")
            sys.exit(0)
        buffer += got
        while b"\0" in buffer:
            one, buffer = buffer.split(b"\0", 1)
            answer(json.loads(one))
    for item in [i for i in laters if i[0] <= time.time()]:
        laters.remove(item)
        try:
            item[1]()
        except BrokenPipeError:
            sys.exit(0)
