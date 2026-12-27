"""Making a web app, and changing what it looks like: what the window Web Apps
does, without the window (tests and `kite-webapp` use it too)."""
import os
import shutil
import tempfile

from . import fetch, lookup, pictures, store


def fetcher(proxy=None):
    """A Fetcher through the proxy PROXY (kiteproxy.env()'s answer: ask for it on the main thread)."""
    proxy = proxy or {}
    return fetch.Fetcher({k[:-6]: v for k, v in proxy.items() if k in ("http_proxy", "https_proxy")},
                         [h for h in proxy.get("no_proxy", "").split(",") if h])


def introduce(getter):
    """GETTER says who it is as the installed browser does (which is asked once for each version of it, half a second: on
    a thread)."""
    from . import brave, pipe
    browser = brave.find()
    try:
        known = brave.learn(browser) if browser else {}
    except (OSError, pipe.Gone):
        known = {}
    if known.get("agent"):
        getter.agent, getter.hints = known["agent"], known.get("hints") or {}
    return getter


def _place(ident, source):
    """SOURCE (a PNG of ours) as the app's icon, under a name of its own: what shows it keeps pictures by their name."""
    folder = store.data_dir(ident)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, path = tempfile.mkstemp(prefix="icon-", suffix=".png", dir=folder)
    os.close(fd)
    shutil.copyfile(source, path)
    os.chmod(path, 0o644)
    return os.path.basename(path)


def _tidy(app):
    """The app's earlier icons go."""
    folder = store.data_dir(app["id"])
    try:
        names = os.listdir(folder)
    except OSError:
        return
    for name in names:
        if name.startswith("icon-") and name != app["icon"]:
            try:
                os.unlink(os.path.join(folder, name))
            except OSError:
                pass


def dress(app, kind, source=None):
    """APP with another icon, saved. KIND: "theme" (SOURCE: its name), "site" or "own" (SOURCE: a PNG that pictures.py
    made), "letter"."""
    if kind == "theme":
        icon = source
    elif kind == "letter":
        with tempfile.TemporaryDirectory(prefix="kite-webapp-") as folder:
            icon = _place(app["id"], pictures.letter(app["name"], os.path.join(folder, "letter.png"), app["colour"]))
    else:
        icon = _place(app["id"], source)
    app = store.save(dict(app, icon=icon, icon_kind=kind))
    _tidy(app)
    return app


def add(url, name="", kind="letter", source=None, colour="", scope="", looked_up=True, **more):
    """A new app, with its launcher; its record."""
    name = store.clean(name, 60) or lookup.host_name(url)
    app = dict(store.DEFAULTS, id=store.new_id(name, store.ids()), url=url, name=name, colour=colour, scope=scope,
               created=int(store.now()), looked_up=looked_up, **more)
    if store.web_address(url) is None:
        raise ValueError("no address")
    return dress(app, kind, source)


def rename(app, name):
    """Another name; a letter icon follows it."""
    name = store.clean(name, 60)
    if not name or name == app["name"]:
        return app
    app = dict(app, name=name)
    return dress(app, "letter") if app["icon_kind"] == "letter" else store.save(app)


def look_again(ident, proxy=None):
    """An app that was added while its site could not be read gets its name and icon after all, unless the person has
    chosen them meanwhile. True when something was found."""
    app = store.load(ident)
    if app is None or app["looked_up"]:
        return False
    getter = fetcher(proxy)
    try:
        found = lookup.look_up(app["url"], introduce(getter))
    except fetch.Failed:
        return False
    if found.blocked in (fetch.UNREACHABLE,):
        return False
    with tempfile.TemporaryDirectory(prefix="kite-webapp-") as folder:
        icons = lookup.icons(found, folder, getter)
        app = store.load(ident)                 # (it may have been changed or removed while we looked)
        if app is None:
            return False
        if app["name"] == lookup.host_name(app["url"]) and found.name:
            app["name"] = found.name
        if not lookup.has_a_place(app["url"]) and found.start:
            app["url"] = found.start
        app.update(looked_up=True, colour=app["colour"] or found.colour, scope=app["scope"] or found.scope)
        if icons and app["icon_kind"] == "letter":
            dress(app, "site", icons[0]["file"])
        elif app["icon_kind"] == "letter":
            dress(app, "letter")
        else:
            store.save(app)
    return True
