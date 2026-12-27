"""Web apps: a site with a window, a name and a sign-in of its own (docs/WEBAPPS.md). The records, icons and launchers are
KiteOS's own on every computer (kitewebapps, no GTK); here is what this browser adds: the launchers of an earlier version,
the sign-in that comes along, an address handed over to an app, what goes when it is removed.

An app is called "kite-webapp-ID" outside (its launcher, its window), ID inside."""
import os
import sys
from urllib.parse import urlsplit

from gi.repository import GLib

from . import address

sys.path += [os.environ.get("KITE_WEBAPPS_LIB", "/usr/lib/kite/webapps"), "/usr/lib/kite/shell"]    # (kiteshell.checkin: the power mode)
from kitewebapps import store as records  # noqa: E402

OLD = "org.kiteos.Browser.app-"


def ident_of(name):
    """ID for "kite-webapp-ID", "kite-webapp-ID.desktop" or ID itself; None for anything else, and for one that is not there."""
    name = (name or "").removesuffix(".desktop").removeprefix(records.PREFIX)
    return name if records.is_id(name) and records.load(name) else None


def outside(ident):
    return records.PREFIX + ident


def read(name):
    ident = ident_of(name)
    return records.load(ident) if ident else None


def installed():
    return records.every_app()


def install(name, url, scope=None, pixbuf=None, shared=True, icon=None, ident=None, **more):
    """Returns its record. ICON: (kind, file or the theme's name), as kitewebapps.made has them; PIXBUF: a picture of ours."""
    parts = address.split(url)
    if not parts or parts.scheme not in ("https", "http") or not parts.hostname or not records.web_address(url):
        raise ValueError("not a web page")
    ident = ident or records.new_id(name, records.ids())
    app = records.save(dict(more, id=ident, name=address.safe_text(name)[:60] or address.host_of(url), url=url, scope=scope or "",
                            created=int(records.now()), shared=bool(shared)))
    if pixbuf is not None:
        folder = GLib.dir_make_tmp("kite-webapp-XXXXXX")
        path = os.path.join(folder, "icon.png")
        pixbuf.savev(path, "png", [], [])
        icon = ("own", path)
    app = dress(app, *(icon or ("letter",)))
    if pixbuf is not None:
        os.unlink(path)
        os.rmdir(folder)
    return app


def dress(app, kind, source=None):
    from kitewebapps import made
    try:
        return made.dress(app, kind, source)
    except (OSError, ValueError) as why:
        print("kite-browser: no icon for %s: %s" % (app["id"], why), file=sys.stderr, flush=True)
        return app


def beside(url):
    """The app that is signed in together with the browser at this very address, or None. A second one there would be the same
    account twice, and most chats throw one of two pages out."""
    def plain(address_):
        parts = urlsplit(address_)
        return parts.scheme, parts.hostname, parts.port, parts.path.rstrip("/"), parts.query
    return next((a for a in installed() if a["shared"] and plain(a["url"]) == plain(url)), None)


def with_the_browser(site=None, site_of=None):
    """The names of the apps that are signed in together with the browser, or of those at SITE."""
    return [a["name"] for a in installed() if a["shared"] and (site is None or site_of(a["url"]) == site)]


def scope_of(app):
    """The host an app belongs to: a page elsewhere shows where one is."""
    return urlsplit(app["scope"] or app["url"]).hostname or ""


def belongs(app, url):
    """URL when it may be opened in APP's window (it is on its own server), else None."""
    url = records.web_address(url or "")
    if url is None:
        return None
    a, b = urlsplit(url), urlsplit(app["url"])
    return url if (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port) else None


def remove(name):
    ident = ident_of(name)
    if not ident:
        return False
    records.remove(ident)
    return True


def _removed():
    return os.path.join(records.state_dir(), "removed.names")


def is_gone(ident):
    """IDENT was removed while the browser had its page: WebKit writes on for a while after that, its cookies last of all.
    Written down, so that what comes after this program has ended goes at its next start."""
    try:
        records.write(_removed(), "".join(i + "\n" for i in sorted({*_gone(), ident})))
    except OSError:
        pass


def _gone():
    try:
        with open(_removed(), encoding="ascii") as f:
            return {line.strip() for line in f if records.is_id(line.strip())}
    except (OSError, ValueError):
        return set()


def sweep():
    """Whatever has come of those that were removed. Only those: a folder without a record alone proves nothing."""
    for ident in _gone():
        if not os.path.exists(os.path.join(records.config_dir(), ident + ".json")):
            records.remove(ident)
    return False


# ---- the web apps of the browser's first version: one record each in ~/.local/share/kite-browser/apps
def bring_over(kept):
    """They become ones of today. Their sign-in is the browser's, and stays there ("shared"); one whose site may send
    notifications keeps the setting the browser had for all of them (KEPT: the browser's store, POLICY: kitelife's word for
    it). Home's and the shade's pages know them by a new name: {old: new} is written down for them."""
    data = GLib.get_user_data_dir()
    folder = os.path.join(data, "kite-browser", "apps")
    if not os.path.isdir(folder):
        return {}
    moved, background = {}, {"checkin": records.TIMES, "always": records.ALWAYS}.get(_browser_policy(), records.OFF)
    for name in sorted(os.listdir(folder)):
        found = records.read_json(os.path.join(folder, name))
        old = name.removesuffix(".json")
        if not name.endswith(".json") or not old.startswith(OLD):
            continue
        icon = os.path.join(data, "icons", "hicolor", "192x192", "apps", old + ".png")
        if records.web_address(found.get("url", "")):
            tells = kept.site(address.place_of(found["url"]), "notifications") is True
            app = install(found.get("name", "").replace("\\\\", "\\"), found["url"], shared=True, background=background if tells else records.OFF,
                          icon=("own", icon) if os.path.isfile(icon) else None)
            moved[old] = outside(app["id"])
        for path in (os.path.join(folder, name), icon, os.path.join(data, "applications", old + ".desktop")):
            try:
                os.unlink(path)
            except OSError:
                pass
    try:
        os.rmdir(folder)
    except OSError:
        pass
    return moved


def write_moved(moved):
    """For Home, which keeps its icons by the launchers' names (phoneshell/arrange.py reads this)."""
    path = os.path.join(records.state_dir(), "moved.names")
    records.write(path, "".join("%s.desktop %s.desktop\n" % pair for pair in moved.items()))


def _browser_policy():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    policies = records.read_json(os.path.join(base, "kite", "life.json")).get("apps")
    return policies.get("org.kiteos.Browser") if isinstance(policies, dict) else None
