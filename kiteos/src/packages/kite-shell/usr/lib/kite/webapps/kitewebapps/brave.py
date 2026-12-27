"""The browser behind the web apps: Brave, or another Chromium when that is
what is installed. Its command lines with and without a window, and the
settings of a profile that belongs to one app.

The same browser both times: without a window it calls itself
"HeadlessChrome", which some sites turn away, so it is told to give the name
it has with one (learn()). Nothing else about it is changed: a site that asks
navigator.webdriver is told the truth.

One profile can be used by one browser at a time. Whoever starts one here
holds the app's lock (kite-webapp), so what an earlier one left behind when
it was killed (Singleton*) can go: with another computer's name in it, the
computer having been renamed, Brave would ask instead of starting.
"""
import json
import os
import shutil
import signal
import time

from . import pipe, store

BROWSERS = ("brave-browser-stable", "brave-browser", "chromium", "google-chrome-stable", "google-chrome",
            "microsoft-edge-stable", "vivaldi-stable")
CACHE_SIZE = 100 << 20
COMMON = ("--no-first-run", "--no-default-browser-check")
# without a window: no sound, nothing it might like to do on the side (extensions, updates of its parts, sync)
HIDDEN = ("--headless=new", "--remote-debugging-pipe", "--mute-audio", "--disable-extensions", "--disable-sync",
          "--disable-component-update", "--disable-background-networking", "--disable-gpu", "--no-pings",
          "--deny-permission-prompts", "--window-size=1280,900")
HINTS = ("architecture", "bitness", "model", "platformVersion", "uaFullVersion", "fullVersionList", "wow64", "formFactors")


def find(which=shutil.which):
    """The browser's command, or None."""
    names = (os.environ["KITE_WEBAPPS_BROWSER"],) if os.environ.get("KITE_WEBAPPS_BROWSER") else BROWSERS
    return next((path for path in map(which, names) if path), None)


def common(browser, ident):
    return [browser, "--user-data-dir=" + store.profile_dir(ident), "--profile-directory=" + store.PREFIX + ident,
            "--disk-cache-dir=" + store.cache_dir(ident), "--disk-cache-size=%d" % CACHE_SIZE] + list(COMMON)


def window_command(browser, app, url=None):
    return common(browser, app["id"]) + ["--app=" + (url or app["url"])]


def hidden_command(browser, app, agent=""):
    return common(browser, app["id"]) + list(HIDDEN) + (["--user-agent=" + agent] if agent else []) + ["about:blank"]


# ---------------------------------------------------------- the profile --
def _merge(into, what):
    for key, value in what.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            _merge(into[key], value)
        else:
            into[key] = value
    return into


def origin(url):
    """"https://chat.example.org:443,*": how Chromium writes down whom a permission is for."""
    from urllib.parse import urlsplit
    parts = urlsplit(url)
    host = parts.hostname or ""
    return "%s://%s:%d,*" % (parts.scheme, "[%s]" % host if ":" in host else host,
                             parts.port or (443 if parts.scheme == "https" else 80))


def settings(app):
    """(Local State, Preferences): what is set in an app's profile at every start; the rest stays as the person has it."""
    allowed = {origin(app["url"]): {"setting": 1 if app["notifications"] else 2}}
    return ({"background_mode": {"enabled": False},             # it ends with its last window
             # one person with five web apps is not five people to Brave's counting
             "brave": {"p3a": {"enabled": False, "notice_acknowledged": True}, "stats": {"reporting_enabled": False}}},
            {"profile": {"exit_type": "Normal", "exited_cleanly": True, "name": app["name"],
                         "content_settings": {"exceptions": {"notifications": allowed}}},
             "browser": {"has_seen_welcome_page": True}})


def left_over(ident):
    """The pid of a browser that still has the app's profile though nobody holds the app's lock (its kite-webapp was
    killed), or 0."""
    top = store.profile_dir(ident)
    try:
        pid = int(os.readlink(os.path.join(top, "SingletonLock")).rsplit("-", 1)[1])
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            return pid if ("--user-data-dir=" + top).encode() in f.read() else 0
    except (OSError, ValueError, IndexError):
        return 0


def end_left_over(ident, patience=5.0):
    """Two browsers on one profile spoil it: such a one is ended before another begins."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        end = time.monotonic() + patience
        while time.monotonic() < end:
            pid = left_over(ident)
            if not pid:
                return
            try:
                os.kill(pid, sig)
            except OSError:
                return
            time.sleep(0.1)


def prepare(app):
    """The profile's folder and settings, before a start. The app's lock is held."""
    ident = app["id"]
    top = store.profile_dir(ident)
    end_left_over(ident)
    os.makedirs(top, mode=0o700, exist_ok=True)
    os.chmod(top, 0o700)
    os.makedirs(store.cache_dir(ident), mode=0o700, exist_ok=True)
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        try:
            os.unlink(os.path.join(top, name))
        except OSError:
            pass
    state, preferences = settings(app)
    for path, wanted in ((os.path.join(top, "Local State"), state),
                         (os.path.join(top, store.PREFIX + ident, "Preferences"), preferences)):
        have = store.read_json(path)
        text = json.dumps(_merge(have, wanted), ensure_ascii=False, separators=(",", ":"))
        try:
            store.write(path, text)
        except (OSError, UnicodeEncodeError):
            pass                        # it starts with what it has


# ------------------------------------------------- who it says it is --
def _stamp(browser):
    try:
        st = os.stat(os.path.realpath(browser))
        real = "/opt/brave.com/brave/brave"
        more = os.stat(real).st_mtime_ns if "brave" in os.path.basename(browser) and os.path.exists(real) else 0
        return "%s %d %d" % (browser, st.st_mtime_ns, more)
    except OSError:
        return browser


def learn(browser, start=pipe.Browser):
    """{"agent": the user agent of its windows, "hints": the client hints'}: asked of the browser itself, once for each
    version of it (half a second)."""
    path = os.path.join(store.cache_dir(), "browser.json")
    known = store.read_json(path)
    if known.get("stamp") == _stamp(browser) and isinstance(known.get("agent"), str):
        return known
    import tempfile
    with tempfile.TemporaryDirectory(prefix="kite-webapps-", ignore_cleanup_errors=True) as folder:
        b = start([browser, "--user-data-dir=" + folder, *COMMON, *HIDDEN, "--password-store=basic", "about:blank"])
        try:
            agent = str(b.ask("Browser.getVersion", timeout=30).get("userAgent") or "").replace("HeadlessChrome", "Chrome")
            target = b.ask("Target.createTarget", url="chrome://version").get("targetId")
            session = b.ask("Target.attachToTarget", targetId=target, flatten=True).get("sessionId")
            hints = {}
            for _again in range(80):            # (a busy computer: the page is not there yet)
                answer = b.ask("Runtime.evaluate", session=session, awaitPromise=True, returnByValue=True,
                               expression="navigator.userAgentData ? navigator.userAgentData.getHighEntropyValues(%s) : null"
                               % json.dumps(HINTS))
                hints = (answer.get("result") or {}).get("value") or {}
                if hints:
                    break
                b.step(0.1)
        finally:
            b.close()
    if hints:
        hints = {"brands": hints.get("brands") or [], "fullVersionList": hints.get("fullVersionList") or [],
                 "fullVersion": hints.get("uaFullVersion") or "", "platform": hints.get("platform") or "Linux",
                 "platformVersion": hints.get("platformVersion") or "", "architecture": hints.get("architecture") or "",
                 "model": hints.get("model") or "", "mobile": bool(hints.get("mobile")),
                 "bitness": hints.get("bitness") or "", "wow64": bool(hints.get("wow64")),
                 "formFactors": hints.get("formFactors") or []}
    known = {"stamp": _stamp(browser), "agent": agent, "hints": hints}
    if agent and hints:
        store.write(path, json.dumps(known) + "\n")
    return known
