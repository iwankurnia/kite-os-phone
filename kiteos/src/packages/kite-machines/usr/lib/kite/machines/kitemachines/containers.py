"""Containers, images and volumes as the pages show them (no GTK).

    container_row(api_dict, now=None) -> dict      one row of the Containers page
    group_rows(rows) -> [group]                    compose projects, then the rest
    matches(row, text)                             the search field's test
    port_links(api_ports) -> [port]                published ports, with their URL
    LogDemux(tty=None).feed(bytes) -> [(stream, text)]
                                                   the 8-byte frames of a log stream
    stats_numbers(sample, previous=None) -> dict   CPU %, memory, network, disk
    History(size)                                  the last SIZE values, for a graph
    image_rows(images, containers) -> [dict]       one row per tag
    volume_rows(volumes, containers, df=None) -> [dict]
    network_rows(networks, containers) -> [dict]
    mount_rows(inspect) -> [dict]                  a container's mounts
    parse_ref(ref) -> (name, tag, digest)
    parse_port(spec), parse_env(text), parse_volume(spec)
                                                   the Run dialog's fields; ValueError
                                                   with words for the person
    run_body(...) -> dict                          the body of POST /containers/create
    PullProgress().feed(event)                     a pull's progress, summarised
    STATE_WORDS, state_kind(state)
"""
import codecs
import collections
import re
import shlex
import time

import kitetime         # /usr/lib/kite/ui

from . import util

STATE_WORDS = {
    "running": "Running", "exited": "Stopped", "stopped": "Stopped", "created": "Created",
    "configured": "Created", "initialized": "Created", "paused": "Paused",
    "restarting": "Restarting", "removing": "Deleting", "dead": "Failed", "unknown": "Unknown",
}
HELPER_LABEL = "org.kiteos.machines.helper"      # the app's own short-lived ones (files.Helper): never shown
PROJECT_LABELS = ("com.docker.compose.project", "io.podman.compose.project")
SERVICE_LABELS = ("com.docker.compose.service", "io.podman.compose.service")
WORKDIR_LABEL = "com.docker.compose.project.working_dir"
FILES_LABEL = "com.docker.compose.project.config_files"
RESTART_POLICIES = (("no", "Never"), ("unless-stopped", "Unless stopped"),
                    ("always", "Always"), ("on-failure", "When it fails"))


def state_kind(state):
    """A state's colour group: "running", "paused", "busy", "failed" or "stopped"."""
    state = (state or "").lower()
    if state == "running":
        return "running"
    if state == "paused":
        return "paused"
    if state in ("restarting", "removing"):
        return "busy"
    if state == "dead":
        return "failed"
    return "stopped"


# ------------------------------------------------------------- containers --
def _name(api):
    names = api.get("Names") or []
    if names:
        return names[0].lstrip("/")
    return (api.get("Name") or "").lstrip("/") or util.short_id(api.get("Id"))


def _labels(api):
    labels = api.get("Labels")
    return labels if isinstance(labels, dict) else {}


def _first(labels, keys):
    for key in keys:
        value = labels.get(key)
        if value:
            return value
    return None


# Ports of databases, queues, mail and the like: a browser cannot do anything with them
NOT_WEB = {21, 22, 23, 25, 53, 110, 143, 389, 465, 587, 636, 993, 995, 1433, 1521, 1883, 2181, 2379, 3306, 3389, 4222, 5432,
           5433, 5671, 5672, 5900, 6379, 6380, 8883, 9042, 9092, 11211, 26257, 27017, 33060, 50051}


def port_links(ports):
    """Published ports, one per host port and protocol (Docker lists the
    IPv4 and IPv6 binding of each): [{"host": 8080, "container": 80,
    "proto": "tcp", "ip": "0.0.0.0", "text": "8080:80", "url":
    "http://localhost:8080" or None}]. Unpublished ports are left out."""
    out = []
    seen = set()
    for p in ports or []:
        if not isinstance(p, dict):
            continue
        host = p.get("PublicPort") or p.get("host_port") or 0
        inner = p.get("PrivatePort") or p.get("container_port") or 0
        proto = (p.get("Type") or p.get("protocol") or "tcp").lower()
        ip = p.get("IP") or p.get("host_ip") or ""
        try:
            host, inner = int(host), int(inner)
        except (TypeError, ValueError):
            continue
        if not host:
            continue
        key = (host, inner, proto)
        if key in seen:
            continue
        seen.add(key)
        url = None
        if proto == "tcp" and inner not in NOT_WEB:
            where = "localhost" if ip in ("", "0.0.0.0", "::", "127.0.0.1", "::1") else ip
            if ":" in where:
                where = "[%s]" % where
            url = "%s://%s:%d" % ("https" if inner in (443, 8443) else "http", where, host)
        text = "%d:%d" % (host, inner) + ("" if proto == "tcp" else "/" + proto)
        out.append({"host": host, "container": inner, "proto": proto, "ip": ip, "text": text, "url": url})
    out.sort(key=lambda p: (p["host"], p["proto"]))
    return out


def parse_time(text):
    """An engine's RFC 3339 time ("2026-12-21T12:12:03.5Z", "...+07:00")
    as a unix time, or None (also for Docker's "0001-01-01T00:00:00Z")."""
    match = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?", text or "")
    if not match or match.group(1) == "0001":
        return None
    import calendar
    t = calendar.timegm([int(x) for x in match.groups()[:6]])
    zone = match.group(8)
    if zone and zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        digits = zone[1:].replace(":", "")
        t -= sign * (int(digits[:2]) * 3600 + int(digits[2:]) * 60)
    return t


def when_width():
    """The width of a column with when_words() in it: "yesterday 12:05 pm" is longer."""
    return 138 if kitetime.twelve() else 118


def when_words(when, now=None):
    """A moment as words that stay true without a timer: "12:13" today,
    "yesterday 18:02", "20 Dec", "20 Dec 2025"."""
    now = now or time.time()
    t = time.localtime(when)
    today = time.localtime(now)
    if t[:3] == today[:3]:
        return kitetime.clock(t)
    yesterday = time.localtime(now - 86400)
    if t[:3] == yesterday[:3]:
        return "yesterday " + kitetime.clock(t)
    day = "%d %s" % (t.tm_mday, time.strftime("%b", t))
    return day if t.tm_year == today.tm_year else "%s %d" % (day, t.tm_year)


_HEALTH_WORDS = {"healthy": ", healthy", "unhealthy": ", not healthy"}
_SPANS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800, "month": 2592000, "year": 31536000}


def _start_of(api, now):
    """When it last started, as a unix time (0: never). Docker's list says it only in words."""
    started = api.get("StartedAt")
    if isinstance(started, (int, float)):
        return started if started > 0 else 0
    match = re.match(r"up (?:about )?(an?|\d+) (second|minute|hour|day|week|month|year)", (api.get("Status") or "").lower())
    if match:
        return int(now - (1 if match.group(1) in ("a", "an") else int(match.group(1))) * _SPANS[match.group(2)])
    return 0


def _exit_code(api, state):
    if state not in ("exited", "stopped", "dead"):
        return None
    if isinstance(api.get("ExitCode"), int):
        return api["ExitCode"]
    match = re.search(r"Exited \((-?\d+)\)", api.get("Status") or "")
    return int(match.group(1)) if match else None


def _health(api):
    if api.get("Health"):
        return api["Health"]
    match = re.search(r"\((health: )?(healthy|unhealthy|starting)\)", api.get("Status") or "")
    return match.group(2) if match else None


def _status_words(api, state, now):
    """How long a container has run, as words that do not go stale (the
    page has no timer): "Running since 12:13", "Stopped at 09:02 (exit code
    1)". Docker's own "Up 3 minutes" only when the start time is unknown."""
    status = api.get("Status") or ""
    started = api.get("StartedAt")
    if state == "running":
        if isinstance(started, (int, float)) and started > 0:
            return "Running since %s%s" % (when_words(started, now), _HEALTH_WORDS.get(_health(api), ""))
        if status.lower().startswith("up "):
            rest = status[3:].split(" (")[0]            # Podman: "Up Less than a second"
            return "Up " + rest[:1].lower() + rest[1:]
        return "Running"
    if state in ("exited", "stopped"):
        exited = api.get("ExitedAt")
        code = api.get("ExitCode")
        if isinstance(exited, (int, float)) and exited > 0:
            words = "Stopped at %s" % when_words(exited, now)
            if code:
                words += " (exit code %s)" % code
            return words
        match = re.search(r"Exited \((-?\d+)\) (.+)", status)
        if match:
            code, when = match.group(1), match.group(2)
            if code == "0":
                return "Stopped %s" % when
            return "Stopped %s (exit code %s)" % (when, code)
        return "Stopped"
    return STATE_WORDS.get(state, state.capitalize() or "Unknown")


def container_row(api, now=None):
    """One container from GET /containers/json, as the page shows it."""
    now = now or time.time()
    labels = _labels(api)
    state = (api.get("State") or "").lower()
    if isinstance(api.get("State"), dict):                # an inspect answer
        state = (api["State"].get("Status") or "").lower()
    project = _first(labels, PROJECT_LABELS)
    files = labels.get(FILES_LABEL) or ""
    image = api.get("Image") or ""
    if image.startswith("sha256:"):
        image = util.short_id(image)
    return {
        "id": api.get("Id") or api.get("ID") or "",
        "short_id": util.short_id(api.get("Id") or api.get("ID")),
        "name": _name(api),
        "state": state,
        "kind": state_kind(state),
        "state_words": STATE_WORDS.get(state, state.capitalize() or "Unknown"),
        "status": _status_words(api, state, now),
        "image": _short_image(image),
        "image_full": image,
        "image_id": api.get("ImageID") or "",
        "ports": port_links(api.get("Ports")),
        "project": project,
        "service": _first(labels, SERVICE_LABELS),
        "working_dir": labels.get(WORKDIR_LABEL) or None,
        "config_files": [f for f in files.split(",") if f],
        "created": api.get("Created") or 0,
        "running": state == "running",
        "paused": state == "paused",
        "pod": api.get("PodName") or None,
        "started": _start_of(api, now),
        "exit_code": _exit_code(api, state),
        "health": _health(api),
        "auto_remove": bool(api.get("AutoRemove")),
        "restarts": api.get("Restarts") or 0,
        "command": " ".join(api["Command"]) if isinstance(api.get("Command"), list) else api.get("Command") or "",
    }


def _short_image(image):
    """docker.io/library/nginx:alpine -> nginx:alpine, as Docker shows it."""
    for prefix in ("docker.io/library/", "docker.io/", "localhost/"):       # (localhost/: Podman's for what is built here)
        if image.startswith(prefix):
            return image[len(prefix):]
    return image


def group_rows(rows):
    """Containers grouped as Docker Desktop does: the containers of no
    compose project first (project None), then each project by name. A
    group: {"project", "containers" (by service, then name), "running",
    "total", "working_dir", "config_files"}."""
    single = []
    projects = collections.OrderedDict()
    for row in rows:
        if row["project"]:
            projects.setdefault(row["project"], []).append(row)
        else:
            single.append(row)
    groups = []
    if single:
        single.sort(key=lambda r: r["name"].lower())
        groups.append(_group(None, single))
    for name in sorted(projects, key=str.lower):
        members = sorted(projects[name], key=lambda r: ((r["service"] or r["name"]).lower(), r["name"]))
        groups.append(_group(name, members))
    return groups


def _group(project, members):
    working_dir = next((m["working_dir"] for m in members if m["working_dir"]), None)
    files = next((m["config_files"] for m in members if m["config_files"]), [])
    return {"project": project, "containers": members,
            "running": sum(1 for m in members if m["running"]), "total": len(members),
            "working_dir": working_dir, "config_files": files}


def matches(row, text):
    text = (text or "").strip().lower()
    if not text:
        return True
    hay = " ".join(str(x) for x in (row.get("name"), row.get("image"), row.get("project"),
                                     row.get("short_id"), row.get("state_words"),
                                     " ".join(p["text"] for p in row.get("ports") or [])))
    return all(word in hay.lower() for word in text.split())


# -------------------------------------------------------------------- logs --
class LogDemux:
    """Split a log stream into (stream, text): stream 1 is stdout, 2 stderr,
    0 for a TTY container's raw stream. TTY None: found from the first bytes
    (a frame header starts 0/1/2, 0, 0, 0)."""

    def __init__(self, tty=None, raw=False):
        self.tty = tty
        self.raw = raw                          # bytes as they are, not text (a file's contents)
        self.buf = b""
        self.decoders = {}

    def _text(self, stream, data):
        if self.raw:
            return data
        dec = self.decoders.get(stream)
        if dec is None:
            dec = self.decoders[stream] = codecs.getincrementaldecoder("utf-8")("replace")
        return dec.decode(data)

    def feed(self, data):
        if self.tty is None:
            probe = self.buf + data
            if len(probe) < 8:
                self.buf = probe
                return []
            self.tty = not (probe[0] in (0, 1, 2) and probe[1:4] == b"\0\0\0")
            data, self.buf = probe, b""
        if self.tty:
            text = self._text(0, data)
            return [(0, text)] if text else []
        self.buf += data
        out = []
        while len(self.buf) >= 8:
            stream = self.buf[0]
            size = int.from_bytes(self.buf[4:8], "big")
            if len(self.buf) < 8 + size:
                break
            payload = self.buf[8:8 + size]
            self.buf = self.buf[8 + size:]
            text = self._text(stream, payload)
            if text:
                if out and out[-1][0] == stream:
                    out[-1] = (stream, out[-1][1] + text)
                else:
                    out.append((stream, text))
        return out


# ------------------------------------------------------------------- stats --
def _sum_blkio(sample):
    read = write = 0
    blk = sample.get("blkio_stats") or {}
    for entry in blk.get("io_service_bytes_recursive") or []:
        op = (entry.get("op") or "").lower()
        if op == "read":
            read += entry.get("value") or 0
        elif op == "write":
            write += entry.get("value") or 0
    return read, write


def _sum_net(sample):
    rx = tx = 0
    for net in (sample.get("networks") or {}).values():
        rx += net.get("rx_bytes") or 0
        tx += net.get("tx_bytes") or 0
    return rx, tx


def stats_numbers(sample, previous=None):
    """One sample of GET /containers/ID/stats as numbers (Docker's own
    formula, as `docker stats`): cpu (percent of one processor, so 4 busy
    processors are 400), cpus (online processors), mem, mem_limit,
    mem_percent, net_rx, net_tx, blk_read, blk_write (totals since start)
    and the rates per second against PREVIOUS (the numbers of the sample
    before): net_rx_rate, net_tx_rate, blk_read_rate, blk_write_rate."""
    cpu = sample.get("cpu_stats") or {}
    pre = sample.get("precpu_stats") or {}
    total = (cpu.get("cpu_usage") or {}).get("total_usage") or 0
    system = cpu.get("system_cpu_usage") or 0
    pre_total = (pre.get("cpu_usage") or {}).get("total_usage") or 0
    pre_system = pre.get("system_cpu_usage") or 0
    if (not pre_system) and previous:
        pre_total, pre_system = previous.get("_cpu_total", 0), previous.get("_cpu_system", 0)
    cpus = cpu.get("online_cpus") or len((cpu.get("cpu_usage") or {}).get("percpu_usage") or []) or 1
    cpu_delta = total - pre_total
    system_delta = system - pre_system
    percent = 0.0
    if cpu_delta > 0 and system_delta > 0 and pre_system:
        percent = cpu_delta / system_delta * cpus * 100.0
    mem = sample.get("memory_stats") or {}
    usage = mem.get("usage") or 0
    details = mem.get("stats") or {}
    # page cache is not the container's own memory (docker stats leaves it out)
    for key in ("inactive_file", "total_inactive_file"):
        if key in details and details[key] < usage:
            usage -= details[key]
            break
    else:
        if "cache" in details and details["cache"] < usage:
            usage -= details["cache"]
    limit = mem.get("limit") or 0
    if limit >= 1 << 60:                       # "no limit"
        limit = 0
    rx, tx = _sum_net(sample)
    br, bw = _sum_blkio(sample)
    out = {"cpu": percent, "cpus": cpus, "mem": usage, "mem_limit": limit,
           "mem_percent": (usage / limit * 100.0) if limit else 0.0,
           "net_rx": rx, "net_tx": tx, "blk_read": br, "blk_write": bw,
           "pids": (sample.get("pids_stats") or {}).get("current") or 0,
           "_cpu_total": total, "_cpu_system": system, "_time": _sample_time(sample)}
    return with_rates(out, previous)


def with_rates(out, previous):
    for key in ("net_rx", "net_tx", "blk_read", "blk_write"):
        rate = 0.0
        if previous:
            span = out["_time"] - previous.get("_time", 0)
            if span <= 0 or span > 60:
                span = 1.0
            rate = max(0.0, (out[key] - previous.get(key, 0)) / span)
        out[key + "_rate"] = rate
    return out


def one_numbers(sample, previous=None):
    """stats_numbers for either engine's sample (client.stats)."""
    if "Stats" not in sample:
        return stats_numbers(sample, previous)
    for s in sample.get("Stats") or []:
        out = libpod_stats({"Stats": [s]})[s.get("ContainerID") or ""]
        out.update(cpus=0, mem_percent=out["mem"] / out["mem_limit"] * 100.0 if out["mem_limit"] else 0.0,
                   _time=(s.get("SystemNano") or 0) / 1e9 or time.time())
        return with_rates(out, previous)
    return None


def libpod_stats(report):
    """One report of Podman's own stats of every container, as {id: numbers} (see stats_numbers)."""
    out = {}
    for s in report.get("Stats") or []:
        nets = (s.get("Network") or {}).values() if isinstance(s.get("Network"), dict) else ()
        limit = s.get("MemLimit") or 0
        out[s.get("ContainerID") or ""] = {
            "cpu": max(0.0, float(s.get("CPU") or 0)), "mem": s.get("MemUsage") or 0,
            "mem_limit": 0 if limit >= 1 << 60 else limit, "pids": s.get("PIDs") or 0,
            "net_rx": sum(n.get("RxBytes") or 0 for n in nets), "net_tx": sum(n.get("TxBytes") or 0 for n in nets),
            "blk_read": s.get("BlockInput") or 0, "blk_write": s.get("BlockOutput") or 0}
    return out


def _sample_time(sample):
    read = sample.get("read") or ""
    match = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(\.\d+)?", read)
    if not match or read.startswith("0001"):
        return time.time()
    import calendar
    parts = [int(x) for x in match.groups()[:6]]
    frac = float(match.group(7) or 0)
    return calendar.timegm(parts) + frac


class History:
    """The last SIZE values of one number, for a little graph."""

    def __init__(self, size=60):
        self.values = collections.deque(maxlen=size)
        self.size = size

    def add(self, value):
        self.values.append(float(value))

    def clear(self):
        self.values.clear()

    def peak(self, floor=0.0):
        return max([floor] + list(self.values))

    def __len__(self):
        return len(self.values)

    def __iter__(self):
        return iter(self.values)


# ------------------------------------------------------------------ images --
def image_rows(images, containers=()):
    """One row per tag (an untagged image is one row): {"id", "short_id",
    "ref" (what to run or delete: the tag, or the id), "title", "repo",
    "tag", "size", "created", "dangling", "in_use", "used_by"}."""
    users = collections.defaultdict(list)
    for c in containers or []:
        image_id = c.get("ImageID") or ""
        if image_id:
            users[_bare(image_id)].append(_name(c))
    rows = []
    for img in images or []:
        ident = img.get("Id") or ""
        tags = [t for t in (img.get("RepoTags") or []) if t and "<none>" not in t]
        used_by = users.get(_bare(ident), [])
        if not used_by and img.get("Containers", 0) and img.get("Containers", 0) > 0:
            used_by = ["%d" % img["Containers"]]
        base = {"id": ident, "short_id": util.short_id(ident), "size": img.get("Size") or 0,
                "created": img.get("Created") or 0, "in_use": bool(used_by),
                "used_by": [u for u in used_by if not u.isdigit()],
                "digests": img.get("RepoDigests") or [], "made_here": made_here(img)}
        if not tags:
            row = dict(base, ref=ident, title="Untagged image", repo="", tag="", dangling=True)
            digest = (img.get("RepoDigests") or [""])[0]
            if digest and "@" in digest:
                row["repo"] = _short_image(digest.split("@")[0])
            rows.append(row)
            continue
        for tag in tags:
            repo, _sep, version = tag.rpartition(":")
            if "/" in version:                        # "host:5000/name" without a tag
                repo, version = tag, "latest"
            short = _short_image(repo)
            rows.append(dict(base, ref=tag, title="%s:%s" % (short, version), repo=short, tag=version,
                             dangling=False))
    rows.sort(key=lambda r: (r["dangling"], r["title"].lower()))
    return rows


def made_here(image):
    """Whether no registry is known to have the IMAGE (an entry of /images/json): built or saved here."""
    names = [d.split("@")[0] for d in image.get("RepoDigests") or []]
    tags = [t for t in image.get("RepoTags") or [] if t and "<none>" not in t]
    return not [n for n in names if not n.startswith("localhost/")] or bool(tags) and all(t.startswith("localhost/") for t in tags)


def images_to_delete(rows, every):
    """What of the image ROWS can go: (free, kept). An image that a container uses (also one that does not
    run) stays, but for a name of it beside others: only that name goes. EVERY: all rows there are."""
    chosen = collections.Counter(r["id"] for r in rows)
    names = collections.Counter(r["id"] for r in every)
    free, kept = [], []
    for r in rows:
        (kept if r["in_use"] and chosen[r["id"]] >= names[r["id"]] else free).append(r)
    return free, kept


def again_words(rows, every):
    """How the image ROWS that are deleted can be had again, in a sentence."""
    chosen, names = collections.Counter(r["id"] for r in rows), collections.Counter(r["id"] for r in every)
    gone = [r for r in rows if chosen[r["id"]] >= names[r["id"]]]
    if not gone:
        return "Only the name goes; the image stays under its other name." if len(rows) == 1 else "Only the names go; the images stay under others."
    here = [r for r in gone if r["made_here"]]
    if not here:
        return "If %s from a registry, %s can be pulled again." % (("it came", "it") if len(gone) == 1 else ("they came", "they"))
    if len(here) == len(gone):
        return "%s made on this computer: only building %s again brings %s back." % (("It was", "it", "it") if len(gone) == 1 else ("They were", "them", "them"))
    return "%s made on this computer and cannot be pulled again." % (", ".join(r["title"] if not r["dangling"] else r["short_id"] for r in here[:4]) + (
        " was" if len(here) == 1 else " and %d more were" % (len(here) - 4) if len(here) > 4 else " were"))


def _bare(ident):
    return ident[7:] if ident.startswith("sha256:") else ident


def parse_ref(ref):
    """An image reference -> (name, tag, digest): "nginx" -> ("nginx",
    "latest", None); "host:5000/a/b:1.2" -> ("host:5000/a/b", "1.2", None);
    "alpine@sha256:..." -> ("alpine", None, "sha256:...")."""
    ref = (ref or "").strip()
    if not ref:
        raise ValueError("Type the name of an image, such as nginx or alpine:3.20.")
    if any(ch.isspace() for ch in ref):
        raise ValueError("An image name has no spaces.")
    digest = None
    if "@" in ref:
        ref, digest = ref.split("@", 1)
        if not digest:
            raise ValueError("The image's digest is missing after @.")
    name, tag = ref, None
    slash = ref.rfind("/")
    colon = ref.rfind(":")
    if colon > slash:
        name, tag = ref[:colon], ref[colon + 1:]
        if not tag:
            raise ValueError("The image's tag is missing after the colon.")
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/:-]*$", name) or name.endswith("/"):
        raise ValueError("%s is not an image name." % ref)
    if tag is not None and not re.match(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$", tag):
        raise ValueError("%s is not a tag." % tag)
    if digest is None and tag is None:
        tag = "latest"
    return name, tag, digest


# ----------------------------------------------------------------- volumes --
_ANON = re.compile(r"^[0-9a-f]{64}$")


def volume_rows(volumes, containers=(), df=None):
    """{"name", "title", "driver", "mountpoint", "size" (-1: unknown),
    "created", "used_by" ([container names]), "anonymous", "labels"}."""
    users = collections.defaultdict(list)
    for c in containers or []:
        for m in c.get("Mounts") or []:
            if (m.get("Type") or "") == "volume" and m.get("Name"):
                users[m["Name"]].append(_name(c))
    sizes = {}
    for v in (df or {}).get("Volumes") or []:
        usage = v.get("UsageData") or {}
        if v.get("Name") is not None and usage.get("Size") is not None:
            sizes[v["Name"]] = usage["Size"]
    rows = []
    for v in volumes or []:
        name = v.get("Name") or ""
        anonymous = bool(_ANON.match(name))
        labels = v.get("Labels") if isinstance(v.get("Labels"), dict) else {}
        project = _first(labels, PROJECT_LABELS)
        title = name
        if anonymous:
            title = "Unnamed volume %s" % name[:12]
        rows.append({"name": name, "title": title, "driver": v.get("Driver") or "local",
                     "mountpoint": v.get("Mountpoint") or "", "size": sizes.get(name, -1),
                     "created": v.get("CreatedAt") or "", "used_by": sorted(users.get(name, [])),
                     "anonymous": anonymous, "labels": labels, "project": project})
    rows.sort(key=lambda r: (r["anonymous"], r["name"].lower()))
    return rows


def network_rows(networks, containers=()):
    """{"name", "id", "driver", "subnet", "gateway", "internal", "created", "own" (the engine's: it
    stays), "used_by" ([container rows]), "project"}."""
    users = collections.defaultdict(list)
    for c in containers or []:
        for name in ((c.get("NetworkSettings") or {}).get("Networks") or {}):
            users[name].append(c)
    rows = []
    for n in networks or []:
        name = n.get("Name") or ""
        config = ((n.get("IPAM") or {}).get("Config") or [{}])[0] or {}
        labels = n.get("Labels") if isinstance(n.get("Labels"), dict) else {}
        rows.append({"name": name, "id": n.get("Id") or name, "driver": n.get("Driver") or "", "subnet": config.get("Subnet") or "",
                     "gateway": config.get("Gateway") or "", "internal": bool(n.get("Internal")),
                     "created": parse_time(n.get("Created")) or 0, "own": name in ("bridge", "podman", "host", "none"),
                     "used_by": [container_row(c) for c in users.get(name, []) + (users.get("podman", []) if name == "bridge" else [])],
                     "project": _first(labels, PROJECT_LABELS)})
    rows.sort(key=lambda r: (not r["own"], r["name"].lower()))
    return rows


def mount_rows(inspect):
    """A container's mounts from its inspect answer: {"type" ("volume",
    "bind", "tmpfs"), "name", "source", "destination", "writable",
    "path" (a folder this computer can open, or None)}."""
    out = []
    for m in inspect.get("Mounts") or []:
        kind = (m.get("Type") or "").lower()
        source = m.get("Source") or ""
        path = source if kind in ("bind", "volume") and source.startswith("/") else None
        out.append({"type": kind, "name": m.get("Name") or "", "source": source,
                    "destination": m.get("Destination") or "", "writable": bool(m.get("RW", True)),
                    "path": path})
    out.sort(key=lambda r: r["destination"])
    return out


# --------------------------------------------------------------- run form --
def parse_port(spec):
    """"8080:80", "8080:80/udp", "127.0.0.1:8080:80", "80" (the same port
    on both sides) -> (host_ip, host_port, container_port, proto)."""
    spec = (spec or "").strip()
    if not spec:
        raise ValueError("Type a port, such as 8080:80.")
    proto = "tcp"
    if "/" in spec:
        spec, proto = spec.rsplit("/", 1)
        proto = proto.lower()
        if proto not in ("tcp", "udp", "sctp"):
            raise ValueError("A port's protocol is tcp or udp.")
    parts = spec.split(":")
    host_ip = ""
    if len(parts) == 3:
        host_ip, host, inner = parts
    elif len(parts) == 2:
        host, inner = parts
    elif len(parts) == 1:
        host = inner = parts[0]
    else:
        raise ValueError("Write a port as THIS-COMPUTER:CONTAINER, such as 8080:80.")
    numbers = []
    for value in (host, inner):
        if not value.isdigit() or not 1 <= int(value) <= 65535:
            raise ValueError("%s is not a port (1 to 65535)." % (value or "An empty part"))
        numbers.append(int(value))
    return host_ip, numbers[0], numbers[1], proto


def parse_env(text):
    """"KEY=value" -> (KEY, value); a bare KEY means an empty value."""
    text = (text or "").strip()
    key, _eq, value = text.partition("=")
    key = key.strip()
    if not key or not re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*$", key):
        raise ValueError("%s is not a variable's name (letters, digits and _)." % (key or "An empty name"))
    return key, value


def parse_volume(spec):
    """"name:/data", "/home/me/site:/usr/share/nginx/html:ro" ->
    (source, destination, read_only). The source is a volume's name or a
    folder on this computer (starting with / or ~)."""
    spec = (spec or "").strip()
    parts = spec.split(":")
    read_only = False
    if len(parts) == 3 and parts[2] in ("ro", "rw"):
        read_only = parts[2] == "ro"
        parts = parts[:2]
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError("Write a volume as SOURCE:FOLDER-IN-CONTAINER, such as data:/data.")
    source, dest = parts
    if not dest.startswith("/"):
        raise ValueError("The folder in the container must start with /.")
    if not source.startswith(("/", "~")) and not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$", source):
        raise ValueError("%s is neither a volume's name nor a folder." % source)
    return source, dest, read_only


def run_body(image, ports=(), env=(), volumes=(), restart="no", command="", tty=False, home=None, memory=0, cpus=0,
             network="", workdir="", user="", remove=False, read_only=False):
    """The body of POST /containers/create for the Run dialog. PORTS are
    parse_port tuples, ENV (key, value) pairs, VOLUMES parse_volume tuples,
    COMMAND a shell-like string (split as the shell would), MEMORY in bytes
    and CPUS a number (0: no limit)."""
    if workdir and not workdir.startswith("/"):
        raise ValueError("The working folder must start with /.")
    if network == "host" and ports:
        raise ValueError("On this computer's own network every port of the container is open already: remove the ports.")
    if remove and restart not in ("", "no"):
        raise ValueError("A container that is deleted when it stops cannot be started again: choose one of the two.")
    body = {"Image": image, "Tty": bool(tty), "OpenStdin": bool(tty), "AttachStdout": False,
            "AttachStderr": False}
    if command:
        try:
            body["Cmd"] = shlex.split(command)
        except ValueError as e:
            raise ValueError("The command is not complete: %s." % e) from None
    if env:
        body["Env"] = ["%s=%s" % kv for kv in env]
    host = {}
    if ports:
        exposed = {}
        bindings = {}
        for host_ip, host_port, inner, proto in ports:
            key = "%d/%s" % (inner, proto)
            exposed[key] = {}
            bindings.setdefault(key, []).append({"HostIp": host_ip, "HostPort": str(host_port)})
        body["ExposedPorts"] = exposed
        host["PortBindings"] = bindings
    if volumes:
        import os
        binds = []
        for source, dest, read_only in volumes:
            if source.startswith("~"):
                source = os.path.expanduser(source) if home is None else home + source[1:]
            binds.append("%s:%s%s" % (source, dest, ":ro" if read_only else ""))
        host["Binds"] = binds
    if restart and restart != "no":
        host["RestartPolicy"] = {"Name": restart}
        if restart == "on-failure":
            host["RestartPolicy"]["MaximumRetryCount"] = 5
    if memory:
        host.update(Memory=int(memory), MemorySwap=int(memory) * 2)
    if cpus:
        host["NanoCpus"] = int(cpus * 1e9)
    if network:
        host["NetworkMode"] = network
    if remove:
        host["AutoRemove"] = True
    if read_only:
        host["ReadonlyRootfs"] = True
    if workdir:
        body["WorkingDir"] = workdir
    if user:
        body["User"] = user
    if host:
        body["HostConfig"] = host
    return body


def valid_name(name):
    """A container's or volume's name: empty (the engine picks one) or
    letters, digits, _ . - (starting with a letter or digit)."""
    name = (name or "").strip()
    if name and not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$", name):
        raise ValueError("A name is letters, digits, _ . and -, starting with a letter or digit.")
    return name


# ------------------------------------------------------------------- pull --
def pull_error_words(ref, text):
    """A registry's answer to a failed pull in words: Docker Hub says
    "denied" or "manifest unknown" for an image that is not there."""
    low = (text or "").lower()
    if any(w in low for w in ("requested access to the resource is denied", "manifest unknown",
                              "repository does not exist", "not found: manifest", "name unknown")):
        return "There is no image called %s, or it is private. Check the name (Search Docker Hub helps)." % ref
    if any(w in low for w in ("toomanyrequests", "rate limit")):
        return "Docker Hub has had too many pulls from this network for now. Try again in a few hours."
    if any(w in low for w in ("no such host", "network is unreachable", "i/o timeout", "dial tcp",
                              "temporary failure in name resolution")):
        return "The registry cannot be reached. Is this computer online?"
    return text


def push_error_words(ref, text):
    low = (text or "").lower()
    registry = ref.split("/", 1)[0] if "/" in ref and ("." in ref.split("/", 1)[0] or ":" in ref.split("/", 1)[0]) else "docker.io"
    if any(w in low for w in ("unauthorized", "denied", "authentication required", "no basic auth", "forbidden", "401", "403")):
        return ("%s refused it. Sign in first (docker login%s in a terminal), and give the image a name of yours there, such as "
                "%syour-name/app:1.0." % (registry, "" if registry == "docker.io" else " " + registry,
                                          "" if registry == "docker.io" else registry + "/"))
    if any(w in low for w in ("connection refused", "no such host", "network is unreachable", "dial tcp", "i/o timeout")):
        return "%s cannot be reached. Is this computer online, and is the name right?" % registry
    return text


class PullProgress:
    """A pull's JSON messages summarised: fraction (0..1, None while not
    known), words ("Downloading 3 of 5 layers, 12 MB of 40 MB"), done,
    error (words or None)."""

    def __init__(self):
        self.layers = collections.OrderedDict()   # id -> {"status", "current", "total"}
        self.status = "Starting"
        self.error = None
        self.done = False
        self.digest = None

    def feed(self, event):
        if not isinstance(event, dict):
            return
        if event.get("error") or event.get("errorDetail"):
            detail = event.get("errorDetail") or {}
            text = event.get("error") or detail.get("message") or "The pull failed."
            self.error = text[:1].upper() + text[1:]
            return
        status = event.get("status") or event.get("stream") or ""
        ident = event.get("id")
        detail = event.get("progressDetail") or {}
        low = status.lower()
        if low.startswith("digest:"):
            self.digest = status.split(":", 1)[1].strip()
        if low.startswith("status:") or low.startswith("downloaded newer") or "up to date" in low:
            self.done = True
            self.status = status
            return
        # Podman's compat pull says "Pulling fs layer", "Downloading",
        # "Download complete", "Pull complete" (layers), or "Copying blob ..."
        if ident and ident not in ("latest",) and not low.startswith(("pulling from", "trying to pull")):
            layer = self.layers.setdefault(ident, {"status": "", "current": 0, "total": 0})
            layer["status"] = low
            if detail.get("total"):
                layer["total"] = detail["total"]
            if detail.get("current") is not None:
                layer["current"] = detail["current"]
            if low in ("download complete", "pull complete", "already exists", "verifying checksum",
                       "extracting") and layer["total"]:
                layer["current"] = layer["total"]
        elif status:
            self.status = status.strip()

    def _finished(self, layer):
        return layer["status"] in ("pull complete", "already exists", "download complete",
                                   "extracting", "verifying checksum")

    def fraction(self):
        if self.done:
            return 1.0
        total = sum(l["total"] for l in self.layers.values())
        if not total:
            if self.layers:
                finished = sum(1 for l in self.layers.values() if self._finished(l))
                return finished / len(self.layers) if finished else None
            return None
        current = sum(min(l["current"], l["total"]) if l["total"] else 0 for l in self.layers.values())
        return max(0.0, min(1.0, current / total))

    def words(self):
        if self.error:
            return self.error
        if self.done:
            return "Done"
        if not self.layers:
            return self.status or "Starting"
        n = len(self.layers)
        finished = sum(1 for l in self.layers.values() if self._finished(l))
        total = sum(l["total"] for l in self.layers.values())
        current = sum(min(l["current"], l["total"]) if l["total"] else 0 for l in self.layers.values())
        text = "%d of %s done" % (finished, util.plural(n, "layer"))
        if total:
            text += ", %s of %s" % (util.size(current), util.size(total))
        return text
