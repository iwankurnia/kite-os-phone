"""What the pages tell of one container or image in words (no GTK).

    run_command(info, image=None) -> str     the `docker run …` that makes this container again
                                             (IMAGE: its image's inspect answer, whose own settings
                                             are left out)
    inspect_groups(info) -> [(title, [(name, value)])]
    image_groups(info) -> the same for an image
    layer_rows(history) -> [{"words", "size", "created", "empty"}]     the last instruction first
    limits_of(info, cpus_here) -> {"memory", "cpus", "restart"}        0: no limit
    activity(events, limit) -> [{"when", "words", "kind", "icon", "page", "id"}]   newest first
    attention(rows, events) -> [(row, words)]    containers somebody should look at
    totals(stats) -> {"cpu", "mem"}          over every container of a stats_all() round
    EXAMPLES                                 ready containers for the Run dialog
"""
import re
import shlex

from . import containers, util

# What the engine itself puts in every container
ENGINE_ENV = ("container", "HOSTNAME", "HOME", "TERM")
DEFAULT_NETWORKS = ("", "default", "bridge", "pasta", "slirp4netns", "podman")

# name, what it is, and the Run dialog's fields; {password} is made up when the dialog opens
EXAMPLES = (
    {"id": "nginx", "title": "nginx", "text": "A web server", "image": "nginx:alpine", "name": "my-site",
     "ports": ["8080:80"], "volumes": []},
    {"id": "postgres", "title": "PostgreSQL", "text": "A database", "image": "postgres:17-alpine", "name": "my-postgres",
     "ports": ["5432:5432"], "env": ["POSTGRES_PASSWORD={password}"], "volumes": ["my-postgres-data:/var/lib/postgresql/data"]},
    {"id": "redis", "title": "Redis", "text": "A fast store and queue", "image": "redis:alpine", "name": "my-redis",
     "ports": ["6379:6379"], "volumes": ["my-redis-data:/data"]},
    {"id": "mariadb", "title": "MariaDB", "text": "A database, as MySQL", "image": "mariadb:lts", "name": "my-mariadb",
     "ports": ["3306:3306"], "env": ["MARIADB_ROOT_PASSWORD={password}"], "volumes": ["my-mariadb-data:/var/lib/mysql"]},
    {"id": "adminer", "title": "Adminer", "text": "Look into a database in the browser", "image": "adminer", "name": "my-adminer",
     "ports": ["8081:8080"], "volumes": []},
    {"id": "python", "title": "Python", "text": "A Python prompt to try things in", "image": "python:3-slim", "name": "my-python",
     "ports": [], "volumes": [], "tty": True},
)


def example(ident):
    return next((e for e in EXAMPLES if e["id"] == ident), None)


# ------------------------------------------------------------ docker run --
def _policy(host):
    policy = host.get("RestartPolicy") or {}
    name = policy.get("Name") or "no"
    if name == "on-failure" and policy.get("MaximumRetryCount"):
        return "on-failure:%d" % policy["MaximumRetryCount"]
    return name


def _size_flag(n):
    for unit, word in ((1 << 30, "g"), (1 << 20, "m"), (1 << 10, "k")):
        if n % unit == 0:
            return "%d%s" % (n // unit, word)
    return str(n)


def run_command(info, image=None, program="docker", cpus_here=0):
    config, host = info.get("Config") or {}, info.get("HostConfig") or {}
    own = (image or {}).get("Config") or {}
    out = [program, "run", "-d"]

    def flag(name, value=None):
        out.append(name if value is None else "%s %s" % (name, shlex.quote(str(value))))
    if config.get("Tty") or config.get("OpenStdin"):
        flag("-" + ("i" if config.get("OpenStdin") else "") + ("t" if config.get("Tty") else ""))
    name = (info.get("Name") or "").lstrip("/")
    if name:
        flag("--name", name)
    hostname = config.get("Hostname") or ""
    if hostname and not (info.get("Id") or "").startswith(hostname) and hostname != name:
        flag("--hostname", hostname)
    for key, bindings in sorted((host.get("PortBindings") or {}).items()):
        inner = key[:-4] if key.endswith("/tcp") else key
        for b in bindings or []:
            ip = b.get("HostIp") or ""
            ip = "" if ip in ("0.0.0.0", "::") else "[%s]:" % ip if ":" in ip else ip + ":" if ip else ""
            flag("-p", "%s%s:%s" % (ip, b.get("HostPort") or "", inner))
    known = set(own.get("Env") or [])
    for pair in config.get("Env") or []:
        if pair not in known and pair.partition("=")[0] not in ENGINE_ENV:
            flag("-e", pair)
    mounts = set()
    for m in info.get("Mounts") or []:
        kind = m.get("Type")
        source = (m.get("Name") if kind == "volume" else m.get("Source")) or ""
        if kind in ("volume", "bind") and source and m.get("Destination"):
            mounts.add(m["Destination"])
            flag("-v", "%s:%s%s" % (source, m["Destination"], "" if m.get("RW", True) else ":ro"))
    for where in sorted(host.get("Tmpfs") or {}):
        if where not in mounts:
            flag("--tmpfs", where)
    network = host.get("NetworkMode") or ""
    if network not in DEFAULT_NETWORKS and not network.startswith("container:"):
        flag("--network", network)
    for key, name in (("Dns", "--dns"), ("ExtraHosts", "--add-host"), ("CapAdd", "--cap-add"), ("CapDrop", "--cap-drop")):
        for value in host.get(key) or []:
            flag(name, value)
    if (host.get("Memory") or 0) > 0:
        flag("--memory", _size_flag(host["Memory"]))
    if limits_of(info, cpus_here)["cpus"]:
        flag("--cpus", "%g" % limits_of(info, cpus_here)["cpus"])
    if _policy(host) != "no":
        flag("--restart", _policy(host))
    if host.get("Privileged"):
        flag("--privileged")
    if host.get("ReadonlyRootfs"):
        flag("--read-only")
    if host.get("Init"):
        flag("--init")
    if host.get("AutoRemove"):
        flag("--rm")
    if config.get("User") and config.get("User") != own.get("User"):
        flag("--user", config["User"])
    if config.get("WorkingDir") and config["WorkingDir"] != (own.get("WorkingDir") or "/"):
        flag("-w", config["WorkingDir"])
    entry, own_entry = config.get("Entrypoint") or [], own.get("Entrypoint") or []
    if isinstance(entry, str):
        entry = shlex.split(entry)
    rest = []
    if entry != own_entry and entry and image is not None:
        flag("--entrypoint", entry[0])
        rest = list(entry[1:])
    out.append(shlex.quote(containers._short_image(config.get("Image") or info.get("Image") or "")))
    command = config.get("Cmd") or []
    if command and (rest or image is None or command != (own.get("Cmd") or []) or entry != own_entry):
        rest += command
    out += [shlex.quote(a) for a in rest]
    return " ".join(out)


# --------------------------------------------------------------- inspect --
def limits_of(info, cpus_here=0):
    host = info.get("HostConfig") or {}
    cpus = max(0, host.get("NanoCpus") or 0) / 1e9
    if cpus_here and cpus >= cpus_here:         # every processor there is: no limit (engine.update)
        cpus = 0
    return {"memory": max(0, host.get("Memory") or 0), "cpus": cpus,
            "restart": (host.get("RestartPolicy") or {}).get("Name") or "no"}


def _moment(text):
    import kitetime
    when = containers.parse_time(text)
    return kitetime.at("%-d %b %Y, ", when, seconds=True) if when else ""


def _join(argv):
    if isinstance(argv, str):
        return argv
    return " ".join(shlex.quote(a) for a in argv or [])


def _labels(labels):
    return sorted((k, str(v)) for k, v in (labels or {}).items())


def _env(pairs):
    return sorted(((p.partition("=")[0], p.partition("=")[2]) for p in pairs or []), key=lambda kv: kv[0].lower())


def inspect_groups(info, cpus_here=0):
    config, host, state = info.get("Config") or {}, info.get("HostConfig") or {}, info.get("State") or {}
    if not isinstance(state, dict):
        state = {}
    groups = []

    def group(title, rows):
        rows = [(k, str(v)) for k, v in rows if v not in (None, "", [], {})]
        if rows:
            groups.append((title, rows))
    restart = _policy(host)
    words = dict(containers.RESTART_POLICIES).get(restart.split(":")[0], restart)
    group("General", [
        ("Name", (info.get("Name") or "").lstrip("/")), ("ID", info.get("Id")), ("Image", config.get("Image")),
        ("Image ID", info.get("Image")), ("Created", _moment(info.get("Created"))),
        ("Started", _moment(state.get("StartedAt"))),
        ("Stopped", "" if state.get("Running") else _moment(state.get("FinishedAt"))),
        ("Exit code", state.get("ExitCode") if state.get("Status") in ("exited", "stopped") else None),
        ("Why it stopped", state.get("Error") or ("It ran out of memory" if state.get("OOMKilled") else "")),
        ("Restarted by the engine", "%d times" % info["RestartCount"] if info.get("RestartCount") else "")])
    health = state.get("Health") or {}
    last = (health.get("Log") or [{}])[-1] or {}
    if health.get("Status"):
        group("Health", [("State", {"healthy": "Healthy", "unhealthy": "Not healthy", "starting": "Not known yet"}.get(
            health["Status"], health["Status"])), ("Failures in a row", health.get("FailingStreak") or ""),
            ("Last check", _moment(last.get("Start"))), ("It said", (last.get("Output") or "").strip()[:2000]),
            ("The check", _join((config.get("Healthcheck") or {}).get("Test")))])
    group("What it runs", [
        ("Entrypoint", _join(config.get("Entrypoint"))), ("Command", _join(config.get("Cmd"))),
        ("Working folder", config.get("WorkingDir")), ("User", config.get("User")),
        ("Terminal", "Yes" if config.get("Tty") else ""), ("Starts again", words)])
    ports = []
    published = (info.get("NetworkSettings") or {}).get("Ports") or host.get("PortBindings") or {}
    for key in sorted(set(published) | set(config.get("ExposedPorts") or {}),
                      key=lambda k: (int(re.sub(r"\D.*", "", k) or 0), k)):
        where = ["%s:%s" % (b.get("HostIp") or "0.0.0.0", b.get("HostPort")) for b in published.get(key) or []]
        ports.append((key, ", ".join(where) or "Not opened on this computer"))
    group("Ports", ports)
    nets = []
    networks = (info.get("NetworkSettings") or {}).get("Networks") or {}
    for name, n in sorted(networks.items()):
        nets.append((name, " · ".join(x for x in (
            n.get("IPAddress") and "%s/%s" % (n["IPAddress"], n.get("IPPrefixLen") or 0),
            n.get("Gateway") and "gateway %s" % n["Gateway"], n.get("MacAddress"),
            "also called " + ", ".join(n["Aliases"]) if n.get("Aliases") else "") if x) or "Connected"))
    if not nets:
        nets = [("Mode", host.get("NetworkMode"))]
    group("Networks", nets)
    limits = limits_of(info, cpus_here)
    group("Limits", [("Memory", util.memory(limits["memory"]) if limits["memory"] else "No limit"),
                     ("Processors", "%g" % limits["cpus"] if limits["cpus"] else "No limit"),
                     ("Processes", "At most %d" % host["PidsLimit"] if (host.get("PidsLimit") or 0) > 0 else ""),
                     ("Rights", "Privileged" if host.get("Privileged") else ""),
                     ("Added rights", ", ".join(host.get("CapAdd") or [])),
                     ("Files", "Read only" if host.get("ReadonlyRootfs") else "")])
    group("Environment variables", _env(config.get("Env")))
    group("Labels", _labels(config.get("Labels")))
    return groups


def image_groups(info):
    config = info.get("Config") or {}
    groups = []

    def group(title, rows):
        rows = [(k, str(v)) for k, v in rows if v not in (None, "", [], {})]
        if rows:
            groups.append((title, rows))
    group("General", [
        ("Names", ", ".join(containers._short_image(t) for t in info.get("RepoTags") or [])), ("ID", info.get("Id")),
        ("Size", util.size(info.get("Size") or 0)), ("Made", _moment(info.get("Created"))),
        ("For", "/".join(x for x in (info.get("Os"), info.get("Architecture"), info.get("Variant")) if x)),
        ("By", info.get("Author")), ("Digests", ", ".join(d.split("@")[-1] for d in info.get("RepoDigests") or []))])
    group("What it runs", [
        ("Entrypoint", _join(config.get("Entrypoint"))), ("Command", _join(config.get("Cmd"))),
        ("Working folder", config.get("WorkingDir")), ("User", config.get("User")),
        ("Ports", ", ".join(sorted(config.get("ExposedPorts") or {}))),
        ("Folders for volumes", ", ".join(sorted(config.get("Volumes") or {})))])
    group("Environment variables", _env(config.get("Env")))
    group("Labels", _labels(config.get("Labels")))
    return groups


_SHELL = re.compile(r"^(RUN )?(\|\d+ (\S+=\S* )*)?/bin/sh -c (#\(nop\)\s*)?")


def layer_rows(history):
    """The steps an image was made in, as Docker Desktop's Layers."""
    out = []
    for h in history or []:
        said = (h.get("CreatedBy") or h.get("Comment") or "").strip()
        nop = "#(nop)" in said
        words = _SHELL.sub("" if nop else "RUN ", said).replace("# buildkit", "")
        words = re.sub(r"\s+", " ", words).strip() or "(not said)"
        size = h.get("Size") or 0
        out.append({"words": words, "size": size, "created": h.get("Created") or 0, "empty": not size})
    return out


# -------------------------------------------------------------- activity --
_SAID = {
    ("container", "start"): ("%s started", "start"), ("container", "died"): ("%s stopped", "stop"),
    ("container", "die"): ("%s stopped", "stop"), ("container", "remove"): ("%s was deleted", "delete"),
    ("container", "destroy"): ("%s was deleted", "delete"), ("container", "pause"): ("%s was paused", "pause"),
    ("container", "unpause"): ("%s goes on", "start"), ("container", "create"): ("%s was made", "new"),
    ("container", "oom"): ("%s ran out of memory", "bad"), ("image", "pull"): ("%s was pulled", "pull"),
    ("image", "remove"): ("%s was deleted", "delete"), ("image", "delete"): ("%s was deleted", "delete"),
    ("image", "build"): ("%s was built", "new"), ("image", "push"): ("%s was pushed", "push"),
    ("image", "loadfromarchive"): ("%s was imported", "pull"), ("image", "load"): ("%s was imported", "pull"),
    ("volume", "create"): ("Volume %s was made", "new"), ("volume", "remove"): ("Volume %s was deleted", "delete"),
    ("volume", "destroy"): ("Volume %s was deleted", "delete"), ("network", "create"): ("Network %s was made", "new"),
    ("network", "remove"): ("Network %s was deleted", "delete"), ("network", "destroy"): ("Network %s was deleted", "delete"),
}


def activity(events, limit=8, hidden=()):
    """The newest events in words. One that comes again and again (a container that
    crashes and is started again) is told once, with how often. LIMIT None: all of them (joined() counts)."""
    out, seen = [], {}
    for e in reversed(events or []):
        kind = e.get("Type") or "container"
        action = (e.get("Action") or e.get("status") or "").split(":")[0].lower()
        said = _SAID.get((kind, action))
        if said is None:
            continue
        actor = e.get("Actor") or {}
        attributes = actor.get("Attributes") or {}
        ident = actor.get("ID") or e.get("id") or ""
        name = attributes.get("network") if kind == "network" else attributes.get("name")
        name = (name or "").strip()             # (Podman calls what it just built " ")
        if kind == "image" and (name.startswith("/") or action == "build" and not name):      # the engine's own name for the file it came in
            name = "An image"
        name = name or (attributes.get("image") if kind == "image" else "") or util.short_id(ident)
        if name in hidden or any((attributes.get(k) or "") for k in hidden):
            continue
        words, look = said
        words %= containers._short_image(name)
        code = str(attributes.get("containerExitCode") or attributes.get("exitCode") or e.get("exitCode") or "")
        if action in ("die", "died") and code not in ("", "0", "137", "143"):       # (137, 143: it was told to stop)
            words, look = "%s (exit code %s)" % (words, code), "bad"
        key = (kind, action, name)
        if key in seen:
            seen[key]["times"] += 1
            continue
        if limit is not None and len(out) >= limit:
            continue
        seen[key] = {"when": e.get("time") or (e.get("timeNano") or 0) // 10 ** 9, "words": words, "kind": kind, "look": look,
                     "id": ident, "name": name, "shown": containers._short_image(name), "times": 1}
        out.append(seen[key])
    return out


def joined(said, least=3):
    """activity()'s list with LEAST or more of one kind that follow each other as
    one line: "7 containers were deleted"."""
    out, i = [], 0
    while i < len(said):
        first = said[i]
        ending = first["words"].replace(first["shown"], "", 1)
        same = [first]
        while i + len(same) < len(said):
            nxt = said[i + len(same)]
            if nxt["kind"] != first["kind"] or nxt["words"].replace(nxt["shown"], "", 1) != ending:
                break
            same.append(nxt)
        if len(same) >= least and first["shown"] and first["words"].count(first["shown"]):
            many = "%d %ss " % (len(same), first["kind"])
            verb = ending.split()
            verb = verb[1:] if verb[0].lower() == first["kind"] else verb           # "Volume X was made"
            words = many + " ".join({"was": "were", "is": "are"}.get(w, w) for w in verb)
            out.append(dict(first, words=words, times=1, id="", name=""))
        else:
            out += same
        i += len(same)
    return out


def attention(rows, events, now=None):
    """Containers somebody should look at: [(row, words)]. One that ends with an error and is started
    again and again, one that stopped with an error, one that says it is not healthy."""
    import time
    now = now or time.time()
    ends = {}
    for e in events or []:
        if (e.get("Type") or "container") == "container" and (e.get("Action") or "").split(":")[0] in ("die", "died"):
            ident = (e.get("Actor") or {}).get("ID") or e.get("id")
            ends[ident] = ends.get(ident, 0) + 1
    out = []
    for row in rows:
        times = ends.get(row["id"], 0) if now - row["started"] < 600 else 0
        if times >= 3 and row["kind"] in ("running", "busy"):
            out.append((row, "Stopped and started again %d times in the last day" % times))
        elif row["health"] == "unhealthy":
            out.append((row, "Its health check fails"))
        elif row["kind"] in ("stopped", "failed") and row["exit_code"] not in (0, None, 137, 143):
            out.append((row, "Stopped with exit code %d" % row["exit_code"]))
    return out


def totals(stats):
    return {"cpu": sum(s["cpu"] for s in stats.values()), "mem": sum(s["mem"] for s in stats.values())}
