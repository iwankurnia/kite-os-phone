"""The docker command's context, so `docker`, `docker compose`, VS Code Dev
Containers and Testcontainers reach the engine Machines uses (no GTK).

KiteOS ships Debian's real docker CLI (docker-cli) without Docker Engine. A
docker context named kite-podman points it at Podman's user socket; when the
person installed Docker Engine and chose it in Settings, kite-docker points at
/run/docker.sock. The CLI keeps contexts in $DOCKER_CONFIG (~/.docker): the
current one in config.json ("currentContext"), each context in
contexts/meta/<sha256 of its name>/meta.json. They are written here directly,
in the CLI's own format, so nothing is started to do it (the CLI would take
about 100 ms per call).

    NAMES                      {"podman": "kite-podman", "docker": "kite-docker"}
    current()                  the current context's name ("default" when none)
    ensure(engine)             create or update the engine's context; its name
    use(name)                  make it the current one
    first_run(engine)          on Machines' first start: point the CLI at ENGINE
                               unless the person already chose something
                               (a context of their own, DOCKER_HOST, a
                               DOCKER_CONTEXT); returns what was done, in words
    socket_for(engine)         the engine's socket path
"""
import hashlib
import json
import os

NAMES = {"podman": "kite-podman", "docker": "kite-docker"}
DESCRIPTIONS = {"podman": "KiteOS Machines: Podman (this account, no root)",
                "docker": "KiteOS Machines: Docker Engine"}


def config_dir():
    return os.environ.get("DOCKER_CONFIG") or os.path.expanduser("~/.docker")


def socket_for(engine):
    if engine == "docker":
        return "/run/docker.sock"
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(runtime, "podman", "podman.sock")


class Unreadable(OSError):
    """config.json exists but is not JSON: never rewritten (it may hold the
    person's registry logins)."""


def _read_config(strict=False):
    path = os.path.join(config_dir(), "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        if strict:
            raise Unreadable("%s cannot be read (%s): it was left as it is." % (path, e))
        return {}
    if not isinstance(data, dict):
        if strict:
            raise Unreadable("%s is not a docker configuration: it was left as it is." % path)
        return {}
    return data


def _write_json(path, data):
    """Write as the docker CLI does: readable by this account only
    (config.json holds `docker login` credentials)."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, indent="\t")
        f.write("\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def current():
    return _read_config().get("currentContext") or "default"


def _meta_path(name):
    digest = hashlib.sha256(name.encode("utf-8")).hexdigest()
    return os.path.join(config_dir(), "contexts", "meta", digest, "meta.json")


def exists(name):
    return os.path.isfile(_meta_path(name))


def ensure(engine):
    """Write (or refresh: the runtime folder can differ) ENGINE's context."""
    name = NAMES[engine]
    meta = {
        "Name": name,
        "Metadata": {"Description": DESCRIPTIONS[engine]},
        "Endpoints": {"docker": {"Host": "unix://" + socket_for(engine), "SkipTLSVerify": False}},
    }
    _write_json(_meta_path(name), meta)
    return name


def use(name):
    """Make NAME the docker CLI's current context (other settings kept).
    Raises Unreadable (an OSError) when config.json cannot be parsed."""
    config = _read_config(strict=True)
    if name == "default":
        config.pop("currentContext", None)
    else:
        config["currentContext"] = name
    _write_json(os.path.join(config_dir(), "config.json"), config)


def ours(name):
    return name in NAMES.values()


def first_run(engine):
    """Point the CLI at ENGINE if the person has not chosen anything else.
    Returns "set", "kept" (their choice stays) or "env" (DOCKER_HOST or
    DOCKER_CONTEXT is set in the environment, which wins over any context)."""
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT"):
        return "env"
    now = current()
    if now != "default" and not ours(now):
        return "kept"
    if now == "default" and engine == "podman" and os.path.exists("/run/docker.sock") \
            and not os.environ.get("KITE_MACHINES_IGNORE_DOCKER_SOCK"):
        return "kept"                       # Docker Engine already answers "default"
    use(ensure(engine))
    return "set"


def switch(engine):
    """Settings changed the engine: follow it when the current context is
    ours or the default one."""
    now = current()
    if now == "default" or ours(now):
        use(ensure(engine))
        return True
    return False
