"""Words shared into a web app: a site says in its manifest which page of its own takes them (share_target; only those that
take them in the address: GET). No GTK, no browser. Kept beside the app's icon: share.json."""
import json
import os
import re
from urllib.parse import quote, urljoin, urlsplit

from . import store

NAMES = ("title", "text", "url")


def _same_server(a, b):
    a, b = urlsplit(a), urlsplit(b)
    return (a.scheme, a.hostname, a.port) == (b.scheme, b.hostname, b.port)


def of_manifest(data, base):
    """{"action", "params"} of a manifest's DATA (read from the address BASE), or None."""
    says = data.get("share_target")
    if not isinstance(says, dict) or str(says.get("method") or "GET").upper() != "GET" or not isinstance(says.get("params"), dict):
        return None
    action = urljoin(base, str(says.get("action") or ""))
    names = {k: says["params"][k] for k in NAMES if isinstance(says["params"].get(k), str) and re.fullmatch(r"[\w.\[\]-]{1,60}", says["params"][k])}
    return {"action": action, "params": names} if names and store.web_address(action) and _same_server(action, base) else None


def _file(ident):
    return os.path.join(store.data_dir(ident), "share.json")


def target(ident):
    how = store.read_json(_file(ident)) if store.is_id(ident) else {}
    return how if isinstance(how.get("params"), dict) and isinstance(how.get("action"), str) else None


def keep(app, how):
    """HOW: of_manifest()'s answer for APP."""
    if how and _same_server(how["action"], app["url"]):
        store.write(_file(app["id"]), json.dumps(how))
    elif os.path.exists(_file(app["id"])):
        os.unlink(_file(app["id"]))


def address(app, words):
    """The address that hands WORDS (a text, a link, or both) to APP; None when its site takes none."""
    how = target(app["id"])
    if how is None or not words.strip() or not _same_server(how["action"], app["url"]):
        return None
    lines = [line.strip() for line in store.whole(words).strip().split("\n") if line.strip()]
    link = next((line for line in reversed(lines) if store.web_address(line)), "")
    rest = "\n".join(line for line in lines if line != link)
    names, said = how["params"], {"title": "", "text": rest, "url": link}
    if link and "url" not in names:
        said["text"] = (rest + "\n" + link).strip()
    if "text" not in names or link and rest and "\n" not in rest:
        said["title"] = rest
    parts = ["%s=%s" % (quote(names[k], safe=""), quote(said[k][:1500], safe="")) for k in NAMES if k in names and said[k]]
    made = how["action"].split("#")[0] + ("&" if "?" in how["action"] else "?") + "&".join(parts)
    return store.web_address(made[:4000]) if parts else None
