"""Registries: who is signed in where, and a mirror for Docker Hub (no GTK).

    logins(home=None) -> [(registry, user)]      from docker login's and podman login's files; no secrets
    logout(registry)                             forget it, in each of those files
    mirror() -> "host" or ""                     Podman's mirror for Docker Hub, as set here
    set_mirror("host[/path]" or "")              ValueError with words when it is not an address

The mirror is a file of Machines' own among Podman's settings (registries.conf.d): the engine's service
reads it when it starts next, five seconds after it was last used.
"""
import base64
import json
import os
import re

HUB = ("https://index.docker.io/v1/", "index.docker.io", "docker.io", "registry-1.docker.io")
TEXT = """# Written by KiteOS Machines (Settings > A mirror for Docker Hub).
[[registry]]
prefix = "docker.io"
location = "docker.io"

[[registry.mirror]]
location = "%s"
"""


def config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")


def login_files():
    docker = os.environ.get("DOCKER_CONFIG") or os.path.expanduser("~/.docker")
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return [os.path.join(docker, "config.json"), os.path.join(runtime, "containers", "auth.json"),
            os.path.join(config_home(), "containers", "auth.json")]


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _plain(registry):
    return "docker.io" if registry in HUB else registry.replace("https://", "").rstrip("/")


def logins():
    found = {}
    for path in login_files():
        auths = _read(path).get("auths")
        for registry, entry in (auths if isinstance(auths, dict) else {}).items():
            try:
                user = base64.b64decode((entry or {}).get("auth") or "").decode("utf-8", "replace").partition(":")[0]
            except (ValueError, AttributeError):
                user = ""
            found.setdefault(_plain(registry), user)
    return sorted(found.items())


def logout(registry):
    for path in login_files():
        data = _read(path)
        auths = data.get("auths")
        if not isinstance(auths, dict):
            continue
        keep = {k: v for k, v in auths.items() if _plain(k) != registry}
        if keep != auths:
            data["auths"] = keep
            with open(os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(data, f, indent="\t")
            os.replace(path + ".tmp", path)


def mirror_file():
    return os.path.join(config_home(), "containers", "registries.conf.d", "60-kite-machines-mirror.conf")


def mirror():
    try:
        with open(mirror_file(), encoding="utf-8") as f:
            match = re.search(r'\[\[registry\.mirror\]\]\s*location = "([^"]*)"', f.read())
    except OSError:
        return ""
    return match.group(1) if match else ""


def set_mirror(text):
    text = re.sub(r"^https://", "", (text or "").strip()).rstrip("/")
    path = mirror_file()
    if not text:
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        return ""
    if text.startswith("http://") or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*(:\d{1,5})?(/[A-Za-z0-9._/-]+)?", text) or "." not in text and ":" not in text:
        raise ValueError("%s is not a mirror's address, such as mirror.gcr.io." % text)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(TEXT % text)
    os.replace(path + ".tmp", path)
    return text
