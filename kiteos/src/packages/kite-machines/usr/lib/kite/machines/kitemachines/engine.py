"""The container engine: a client for the Docker-compatible REST API on a
Unix socket (no GTK, no packages beyond Python's own).

Podman (rootless, $XDG_RUNTIME_DIR/podman/podman.sock, socket-activated by
podman.socket) and Docker Engine (/run/docker.sock, or $DOCKER_HOST) speak
the same "compat" API, so one client drives both. Every call opens its own
connection, so the client may be used from any thread; nothing is kept
open between calls (Podman's API service then leaves 5 s after the last
request: nothing runs while idle).

    connect(name, socket_path=None) -> Client     name: "podman" or "docker"
        raises Unavailable (str(e) says why in words for the person;
        e.reason is "not-installed", "not-running", "failed" (Podman's
        service exits: the journal's words), "no-permission" or
        "switched-off"; e.can_start is True when start(name) may help;
        e.fuse is True when use_fuse_storage() would fix it)
    start(name)            start the engine's socket (podman.socket), in a thread
    restart()              the same anew (its running containers go on)
    use_fuse_storage()     Podman's storage through fuse-overlayfs (home on overlayfs)
    socket_for(name)       where that engine's socket is (may not exist)

Client (all calls block: run them off the main loop):

    client.name            "podman" or "docker"
    client.socket_path, client.host_uri ("unix:///run/user/1000/podman/podman.sock")
    client.version()       {"name": "Podman", "version": "5.4.2", "api": "1.41",
                            "os": "linux", "arch": "amd64", "raw": {...}}
    client.info()          the engine's /info, as it sends it
    client.df()            disk use (the Overview's numbers), see DF below
    client.containers(all=True), container(id) (inspect), start/stop/restart/
        kill/pause/unpause(id), remove(id, force, volumes), rename(id, name),
        create(body, name) -> id
    client.images(), image(name), remove_image(name, force), tag_image(...),
        search(term, limit), history(name), save_image(names, path),
        load_image(path), commit(id, repo, tag)
    client.changes(id), top(id), update(id, memory, cpus, restart), export(id, path)
    client.exec_run(id, argv) -> (exit code, output, errors): a command in a running container
    client.archive_get(id, path, take) / archive_put(id, folder, tar)   files in and out (tar)
    client.recent_events(hours)
    client.volumes(), volume(name), create_volume(name), remove_volume(name, force)
    client.prune_containers(), prune_images(all=False), prune_volumes(),
        prune_build_cache()  each -> {"freed": bytes, "count": how many went}
    client.networks(), network(name), create_network(...), remove_network(name),
        connect_network(name, id), disconnect_network(name, id)
    client.exec_argv(id)   the argv of an interactive shell in the container
                           (podman exec -it / docker exec -it, bash or sh)
    client.cli_env()       os.environ for the engine's CLI and compose
                           (DOCKER_HOST at this socket)

Streams (a thread reads; the callbacks run ON THAT THREAD: a GTK caller
hands them to the main loop with GLib.idle_add). Each returns a Stream;
stream.close() ends it at once from any thread (the thread then ends
without calling on_end with an error):

    client.events(on_event, on_end=None, filters=None)     dicts, one per event
    client.stats(id, on_stats, on_end=None)                dicts, about 1 a second
    client.stats_all(on_stats, on_end=None, interval=2)    {container id: numbers} of every running
                                                            container, once per interval
    client.logs(id, on_data, on_end=None, follow=True, tail=5000,
                timestamps=False, since=None)               raw bytes (multiplexed
                                                            unless the container has a
                                                            TTY: containers.LogDemux)
    client.pull(ref, on_progress, on_end=None)             dicts (containers.PullProgress)
    client.pull_sync(ref, on_progress=None)               the same, waiting (in a thread)
    client.push_sync(ref, on_progress=None)               to its registry

on_end(error) gets None when the engine ended the stream, or the exception.

DF, what client.df() returns (sizes in bytes, -1 where the engine does not
know):

    {"images":      {"count": n, "size": b, "active": n, "reclaimable": b},
     "containers":  {"count": n, "running": n, "size": b, "reclaimable": b},
     "volumes":     {"count": n, "size": b, "active": n, "reclaimable": b},
     "build_cache": {"count": n, "size": b, "reclaimable": b},
     "total": b}

"active" is how many are used by a container; "reclaimable" is what Remove
unused would free (images not used by any container, stopped containers'
own layers, volumes no container uses, build cache not in use).

KITE_MACHINES_NO_ENGINES=1 (the tests) makes connect() without an explicit
socket path raise Unavailable, so no test can reach a real engine.
"""
import codecs
import http.client
import json
import os
import shutil
import socket
import subprocess
import threading
import urllib.parse

DEFAULT_TIMEOUT = 30
LIBPOD = "/v5.0.0/libpod"        # Podman's own API (any version prefix is taken)
FUSE_STORAGE = """# Written by KiteOS Machines ("Use FUSE storage"): the home folder is on
# a file system where the kernel's overlay cannot be used (a live session),
# so Podman layers images with fuse-overlayfs instead.
[storage]
driver = "overlay"

[storage.options.overlay]
mount_program = "/usr/bin/fuse-overlayfs"
"""
NAMES = {"podman": "Podman", "docker": "Docker"}


class Unavailable(Exception):
    """The engine cannot be used. str(e) says why, in words."""

    def __init__(self, text, reason="not-running", can_start=False):
        super().__init__(text)
        self.reason = reason
        self.can_start = can_start
        self.fuse = False                  # use_fuse_storage() would help


class Stopped(Exception):
    """Somebody pressed Cancel. str(e) says what is left of the work."""


class Stopper(list):
    """What a long piece of work is told by its Cancel button: the work puts the streams it waits on
    in it (Cancel closes them), and asks check() between its steps."""

    def __init__(self, on_hold=None):
        super().__init__()
        self.stopped = False
        self.on_hold = on_hold                  # told when a step begins that cannot be stopped any more

    def append(self, stream):
        super().append(stream)
        if self.stopped:
            stream.close()

    def stop(self):
        self.stopped = True
        for stream in list(self):
            stream.close()

    def check(self, words="Stopped"):
        if self.stopped:
            raise Stopped(words)

    def hold(self):
        """From here on it goes on to its end: half done would be worse. (Cancel pressed before counts.)"""
        self.check()
        if self.on_hold is not None:
            self.on_hold()


class EngineError(Exception):
    """A call the engine refused or could not answer. str(e) is its words."""

    def __init__(self, text, status=0):
        super().__init__(text)
        self.status = status


# ------------------------------------------------------------- finding it --
def runtime_dir():
    return os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()


def socket_for(name):
    if name == "docker":
        host = os.environ.get("DOCKER_HOST", "")
        if host.startswith("unix://"):
            return host[len("unix://"):]
        for path in ("/run/docker.sock", "/var/run/docker.sock"):
            if os.path.exists(path):
                return path
        return "/run/docker.sock"
    return os.path.join(runtime_dir(), "podman", "podman.sock")


def installed(name):
    if name == "docker":
        return bool(shutil.which("dockerd") or os.path.exists("/usr/sbin/dockerd")
                    or os.path.exists(socket_for("docker")))
    return bool(shutil.which("podman"))


def start(name="podman"):
    """Start the engine's socket. Podman: `systemctl --user start
    podman.socket` (and enable it, so it is there at the next sign-in).
    Returns None, or the words of what went wrong. Blocks up to 20 s."""
    if os.environ.get("KITE_MACHINES_NO_ENGINES") == "1":
        return "Engines are switched off here."
    if name != "podman":
        return "Docker Engine is started by the system (sudo systemctl start docker)."
    if not shutil.which("systemctl"):
        return "There is no systemd user session to start Podman's socket."
    try:
        # after a failed start podman.socket stops at its trigger limit
        subprocess.run(["systemctl", "--user", "reset-failed", "podman.socket", "podman.service"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        out = subprocess.run(["systemctl", "--user", "enable", "--now", "podman.socket"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20,
                             universal_newlines=True)
    except (OSError, subprocess.SubprocessError) as e:
        return str(e)
    if out.returncode != 0:
        return ((out.stdout or "").strip().splitlines() or ["systemctl failed."])[-1]     # (what it did before that is no reason)
    return None


def restart():
    """Podman's API service and its socket anew (containers run on: each has a process of its own).
    None, or the words of what went wrong."""
    if os.environ.get("KITE_MACHINES_NO_ENGINES") != "1" and shutil.which("systemctl"):
        try:
            subprocess.run(["systemctl", "--user", "stop", "podman.service", "podman.socket"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        except (OSError, subprocess.SubprocessError) as e:
            return str(e)
    return start("podman")


def podman_failure():
    """Why podman.service could not start, from the user journal: (words
    or None, fuse) where FUSE is True when the kernel's overlay cannot be
    used under the home folder (use_fuse_storage() then helps)."""
    if os.environ.get("KITE_MACHINES_NO_ENGINES") == "1" or not shutil.which("journalctl"):
        return None, False
    try:
        out = subprocess.run(["journalctl", "--user", "-u", "podman.service", "-n", "5", "-o", "cat",
                              "--no-pager"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10,
                             universal_newlines=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None, False
    return failure_words(out)


def failure_words(journal):
    """(the line that says why, fuse needed) from podman.service's last lines."""
    lines = [l.strip() for l in (journal or "").splitlines() if l.strip()]
    fuse = any("not supported over overlayfs" in l or "mount_program is required" in l for l in lines)
    why = None
    # the program's own error first; systemd's "Failed with result" says little
    for test in (lambda l: "level=error" in l or l.startswith("Error:"),
                 lambda l: "error" in l.lower() or "not supported" in l,
                 lambda l: "failed" in l.lower()):
        why = next((l for l in reversed(lines) if test(l)), None)
        if why:
            break
    if why:
        for prefix in ('level=error msg="', "Error: "):
            if prefix in why:
                why = why.split(prefix, 1)[1].rstrip('"')
                break
    return why, fuse


def use_fuse_storage(config_home=None):
    """Write ~/.config/containers/storage.conf for fuse-overlayfs (an
    existing one is kept as storage.conf.kite-backup), then start Podman's
    socket again. Returns None or the words of what went wrong."""
    base = config_home or os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    folder = os.path.join(base, "containers")
    path = os.path.join(folder, "storage.conf")
    try:
        os.makedirs(folder, exist_ok=True)
        if os.path.exists(path):
            os.replace(path, path + ".kite-backup")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            f.write(FUSE_STORAGE)
        os.replace(path + ".tmp", path)
    except OSError as e:
        return "Could not write %s: %s" % (path, e.strerror)
    if config_home is not None:
        return None
    return start("podman")


def connect(name="podman", socket_path=None, timeout=DEFAULT_TIMEOUT):
    """A Client for engine NAME, checked with /_ping; raises Unavailable."""
    if name not in NAMES:
        name = "podman"
    if socket_path is None:
        if os.environ.get("KITE_MACHINES_NO_ENGINES") == "1":
            raise Unavailable("Container engines are switched off here (KITE_MACHINES_NO_ENGINES).",
                              "switched-off")
        socket_path = socket_for(name)
        if not os.path.exists(socket_path):
            if not installed(name):
                if name == "podman":
                    raise Unavailable("Podman, the container engine, is not installed. "
                                      "Install KiteOS Machines again from App Centre.", "not-installed")
                raise Unavailable("Docker Engine is not installed on this computer. "
                                  "Choose Podman in Settings, or install Docker Engine.", "not-installed")
            if name == "podman":
                start("podman")
            if not os.path.exists(socket_path):
                if name == "podman":
                    raise Unavailable("Podman is not running: its socket (podman.socket) is not switched on.",
                                      "not-running", can_start=True)
                raise Unavailable("Docker Engine is not running (sudo systemctl start docker).",
                                  "not-running")
    client = Client(name, socket_path, timeout)
    try:
        client.ping()
    except PermissionError:
        raise Unavailable(_no_permission(name), "no-permission") from None
    except EngineError as e:
        if e.status == 13:
            raise Unavailable(_no_permission(name), "no-permission") from None
        if name == "podman" and socket_path == socket_for("podman"):
            why, fuse = podman_failure()
            if why or fuse:
                error = Unavailable("The container engine could not start: %s" % (
                    why or "its storage cannot be used here."), "failed", can_start=True)
                error.fuse = fuse
                raise error from None
        raise Unavailable("The container engine does not answer: %s" % e, "not-running",
                          can_start=(name == "podman")) from None
    return client


def _no_permission(name):
    if name == "docker":
        return ("You are not allowed to use Docker Engine. Add yourself to the docker group "
                "(it gives root's rights), or choose Podman in Settings.")
    return "You are not allowed to use the container engine's socket."


def _os_words(e):
    if isinstance(e, FileNotFoundError) or isinstance(e, ConnectionRefusedError):
        return "The container engine is not running."
    if isinstance(e, PermissionError):
        return "You are not allowed to use the container engine."
    if isinstance(e, socket.timeout):
        return "The container engine did not answer in time."
    if isinstance(e, (ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected)):
        return "The container engine closed the connection."
    return getattr(e, "strerror", None) or str(e) or type(e).__name__


def _message(data, status):
    try:
        obj = json.loads(data.decode("utf-8", "replace"))
        text = (obj.get("message") or obj.get("error") or (obj.get("errorDetail") or {}).get("message")
                or obj.get("cause") or "")
    except (ValueError, AttributeError):
        text = data.decode("utf-8", "replace").strip()[:400]
    if not text:
        text = {404: "Not found.", 409: "It is in use.", 500: "The engine failed."}.get(
            status, "The engine answered %d." % status)
    return text[:1].upper() + text[1:]


def _query(query):
    if not query:
        return ""
    pairs = []
    for key, value in query.items() if isinstance(query, dict) else query:
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, (dict, list)):
            value = json.dumps(value)
        pairs.append((key, str(value)))
    return ("?" + urllib.parse.urlencode(pairs)) if pairs else ""


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__("localhost", timeout=timeout)
        self.unix_path = path

    def connect(self):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        try:
            sock.connect(self.unix_path)
        except OSError:
            sock.close()
            raise
        # http.client lets go of its own when an answer has no length (an exec's): this one still stops it
        self.sock = self.wire = sock


# ---------------------------------------------------------------- streams --
class JsonLines:
    """Objects out of a stream of JSON values (one per line, or simply one
    after another), however the bytes are cut up."""

    def __init__(self):
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self.text = ""
        self.json = json.JSONDecoder()

    def feed(self, data):
        self.text += self.decoder.decode(data)
        out = []
        pos = 0
        n = len(self.text)
        while True:
            while pos < n and self.text[pos] in " \t\r\n":
                pos += 1
            if pos >= n:
                break
            try:
                obj, end = self.json.raw_decode(self.text, pos)
            except ValueError:
                # a value cut in two: wait for the rest; a whole line that
                # is not JSON at all (noise) is skipped
                nl = self.text.find("\n", pos)
                if nl >= 0 and self.text[pos] not in "{[\"":
                    pos = nl + 1
                    continue
                break
            out.append(obj)
            pos = end
        self.text = self.text[pos:]
        return out


class Stream:
    """One streamed answer. Read it with chunks() on a thread; close() from
    anywhere ends it."""

    def __init__(self, client, method, path, query=None, body=None, headers=None):
        self.client = client
        self.headers = headers or {}
        self.method = method
        self.url = path + _query(query)
        self.body = body
        self.conn = None
        self.response = None
        self.closed = False
        self.thread = None
        self.lock = threading.Lock()

    def open(self):
        conn = _UnixConnection(self.client.socket_path, self.client.timeout)
        with self.lock:
            if self.closed:
                raise EngineError("Closed.")
            self.conn = conn
        headers = dict(self.headers)
        payload = None
        if self.body is not None:
            payload = json.dumps(self.body).encode()
            headers["Content-Type"] = "application/json"
        try:
            conn.request(self.method, self.url, body=payload, headers=headers)
            response = conn.getresponse()
        except OSError as e:
            if self.closed:
                raise EngineError("Closed.") from None
            raise EngineError(_os_words(e)) from None
        except http.client.HTTPException as e:
            raise EngineError(_os_words(e)) from None
        if response.status >= 400:
            data = response.read()
            raise EngineError(_message(data, response.status), response.status)
        conn.wire.settimeout(None)                # a stream may be quiet for hours
        self.response = response
        return self

    def chunks(self, size=65536):
        response = self.response
        while not self.closed:
            try:
                data = response.read1(size)
            except (OSError, ValueError, http.client.HTTPException) as e:
                if self.closed:
                    return
                if isinstance(e, http.client.IncompleteRead):
                    return
                raise EngineError(_os_words(e)) from None
            if not data:
                return
            yield data

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            conn = self.conn
        if conn is not None:
            sock = getattr(conn, "wire", None)
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            try:
                conn.close()
            except Exception:              # noqa: BLE001 (closing only)
                pass

    def join(self, timeout=None):
        if self.thread is not None:
            self.thread.join(timeout)


# ----------------------------------------------------------------- client --
class Client:
    def __init__(self, name, socket_path, timeout=DEFAULT_TIMEOUT):
        self.name = name
        self.socket_path = socket_path
        self.timeout = timeout
        self.host_uri = "unix://" + socket_path

    def __repr__(self):
        return "<engine.Client %s %s>" % (self.name, self.socket_path)

    def close(self):
        """Nothing is held open between calls; here for the Context."""

    @property
    def title(self):
        return NAMES.get(self.name, self.name)

    # ---- plain calls ----
    def request(self, method, path, query=None, body=None, timeout=None, expect_json=True, kind=None):
        conn = _UnixConnection(self.socket_path, timeout or self.timeout)
        headers = {}
        payload = None
        if body is not None:
            payload = body if isinstance(body, bytes) else json.dumps(body).encode()
            headers["Content-Type"] = kind or "application/json"
        elif method in ("POST", "PUT"):
            payload = b""
        try:
            conn.request(method, path + _query(query), body=payload, headers=headers)
            response = conn.getresponse()
            data = response.read()
        except PermissionError:
            raise
        except OSError as e:
            raise EngineError(_os_words(e)) from None
        except http.client.HTTPException as e:
            raise EngineError(_os_words(e)) from None
        finally:
            conn.close()
        if response.status >= 400:
            raise EngineError(_message(data, response.status), response.status)
        if not expect_json:
            return data
        if not data.strip():
            return None
        try:
            return json.loads(data.decode("utf-8", "replace"))
        except ValueError:
            # some answers are JSON lines (a pull without streaming): the last
            values = JsonLines().feed(data)
            return values[-1] if values else None

    def get(self, path, query=None, **kw):
        return self.request("GET", path, query, **kw)

    def post(self, path, query=None, body=None, **kw):
        return self.request("POST", path, query, body, **kw)

    def delete(self, path, query=None, **kw):
        return self.request("DELETE", path, query, **kw)

    # ---- system ----
    def ping(self):
        try:
            data = self.request("GET", "/_ping", expect_json=False, timeout=self.timeout)
        except PermissionError:
            raise
        return data.decode("ascii", "replace").strip() == "OK"

    def version(self):
        raw = self.get("/version") or {}
        name = self.title
        for comp in raw.get("Components") or []:
            cname = (comp.get("Name") or "")
            if "podman" in cname.lower():
                name = "Podman"
                break
        else:
            if "podman" in json.dumps(raw).lower():
                name = "Podman"
            elif raw.get("Platform", {}).get("Name", "").lower().startswith("docker"):
                name = "Docker"
        return {"name": name, "version": raw.get("Version", ""), "api": raw.get("ApiVersion", ""),
                "os": raw.get("Os", ""), "arch": raw.get("Arch", ""), "raw": raw}

    def info(self):
        return self.get("/info") or {}

    def df(self):
        return summarise_df(self.get("/system/df", timeout=120) or {})

    # ---- containers ----
    def containers(self, all=True, helpers=False):            # noqa: A002 (the API's word)
        """GET /containers/json. With Podman, the compat list leaves the host
        port out of compose containers' Ports ("80/tcp" for "8080:80"), so
        their Ports (and PodName, StartedAt, ExitedAt, ExitCode) come from
        the libpod list too. HELPERS: the app's own (files.Helper) instead."""
        rows = self.get("/containers/json", {"all": all}) or []
        if self.name == "podman" and rows:
            try:
                native = self.get(LIBPOD + "/containers/json", {"all": all}) or []
            except EngineError:
                native = []
            merge_libpod_ports(rows, native)
        from . import containers
        return [r for r in rows if helpers == (containers.HELPER_LABEL in (r.get("Labels") or {}))]

    def container(self, ident):
        return self.get("/containers/%s/json" % _q(ident)) or {}

    def start(self, ident):
        self.post("/containers/%s/start" % _q(ident), expect_json=False)

    def stop(self, ident, timeout=10):
        self.post("/containers/%s/stop" % _q(ident), {"t": timeout}, expect_json=False,
                  timeout=timeout + DEFAULT_TIMEOUT)

    def restart(self, ident, timeout=10):
        self.post("/containers/%s/restart" % _q(ident), {"t": timeout}, expect_json=False,
                  timeout=timeout + DEFAULT_TIMEOUT)

    def kill(self, ident):
        self.post("/containers/%s/kill" % _q(ident), expect_json=False)

    def pause(self, ident):
        self.post("/containers/%s/pause" % _q(ident), expect_json=False)

    def unpause(self, ident):
        self.post("/containers/%s/unpause" % _q(ident), expect_json=False)

    def remove(self, ident, force=False, volumes=False):
        self.delete("/containers/%s" % _q(ident), {"force": force, "v": volumes}, expect_json=False,
                    timeout=60)

    def rename(self, ident, name):
        self.post("/containers/%s/rename" % _q(ident), {"name": name}, expect_json=False)

    def create(self, body, name=None):
        answer = self.post("/containers/create", {"name": name or None}, body) or {}
        return answer.get("Id") or answer.get("id") or ""

    def prune_containers(self):
        """Delete every stopped container: {"freed": bytes, "count": n}."""
        answer = self.post("/containers/prune", timeout=120) or {}
        return {"freed": answer.get("SpaceReclaimed") or 0, "count": len(answer.get("ContainersDeleted") or [])}

    def changes(self, ident):
        """What the container changed in its image's files: [{"Path", "Kind"}] (0 changed, 1 added, 2 deleted)."""
        return self.get("/containers/%s/changes" % _q(ident), timeout=60) or []

    def top(self, ident):
        """{"Titles": [...], "Processes": [[...]]}"""
        return self.get("/containers/%s/top" % _q(ident)) or {}

    def update(self, ident, memory=0, cpus=0, restart="no"):
        """The limits of a container that is there: MEMORY in bytes, CPUS as a number (0: no limit);
        RESTART a policy's name."""
        body = {"Memory": memory or -1, "MemorySwap": memory * 2 if memory else -1,      # as `docker run --memory`
                "RestartPolicy": {"Name": restart, "MaximumRetryCount": 5 if restart == "on-failure" else 0}}
        if self.name == "podman":
            # "no limit" (-1) comes out as 1 % of one processor with crun 1.21, also when only the
            # memory was to change: every processor there is, said as a limit, is none
            cpus = cpus or self.info().get("NCPU") or os.cpu_count() or 1
            body.update(CpuPeriod=100000, CpuQuota=int(cpus * 100000))
        else:
            body.update(NanoCpus=int(cpus * 1e9))
        return self.post("/containers/%s/update" % _q(ident), body=body)

    def commit(self, ident, repo, tag="latest"):
        """A new image from the container as it is now; its id."""
        answer = self.post("/commit", {"container": ident, "repo": repo, "tag": tag}, body={}, timeout=600) or {}
        return answer.get("Id") or ""

    def export(self, ident, path, box=None):
        """The container's files as a .tar on this computer."""
        self.download("/containers/%s/export" % _q(ident), None, path, box)

    def exec_run(self, ident, argv, user=None, timeout=20, limit=4 << 20, box=None):
        """Run ARGV in the running container and wait: (exit code, output, errors) as bytes."""
        from . import containers
        body = {"AttachStdout": True, "AttachStderr": True, "Cmd": list(argv)}
        if user is not None:
            body["User"] = user
        made = self.post("/containers/%s/exec" % _q(ident), body=body) or {}
        exec_id = made.get("Id") or ""
        stream = Stream(self, "POST", "/exec/%s/start" % _q(exec_id), None, {"Detach": False, "Tty": False})
        if box is not None:
            box.append(stream)
        out = {1: [], 2: []}
        size = 0
        demux = containers.LogDemux(False, raw=True)
        try:
            stream.open()
            stream.conn.wire.settimeout(timeout)
            for chunk in stream.chunks():
                size += len(chunk)
                if size > limit:
                    raise EngineError("The answer is too long.")
                for which, data in demux.feed(chunk):
                    out.setdefault(which, []).append(data)
            if stream.closed:
                raise EngineError("Stopped.")
        finally:
            stream.close()
        code = (self.get("/exec/%s/json" % _q(exec_id)) or {}).get("ExitCode")
        return code, b"".join(out[1]), b"".join(out[2])

    # ---- files in and out (tar) ----
    def archive_get(self, ident, path, take, box=None):
        """The tar of PATH in the container, running or not: TAKE(file object) reads it."""
        self._read("/containers/%s/archive" % _q(ident), {"path": path}, take, box)

    def archive_put(self, ident, folder, tar, timeout=600, box=None):
        """Unpack TAR (bytes, or an open file) into FOLDER in the container."""
        self.upload("PUT", "/containers/%s/archive" % _q(ident), {"path": folder}, tar, timeout, box=box)

    def _read(self, path, query, take, box=None):
        stream = Stream(self, "GET", path, query)
        if box is not None:
            box.append(stream)
        try:
            stream.open()
            stream.conn.wire.settimeout(120)
            take(stream.response)
        except (OSError, http.client.HTTPException) as e:
            raise EngineError("Stopped." if stream.closed else _os_words(e)) from None
        finally:
            stream.close()

    def download(self, path, query, target, box=None):
        """A long answer into the file TARGET, which appears only when it is whole. BOX (a list)
        gets the stream: close() it from another thread to stop."""
        part = target + ".part"

        box = [] if box is None else box

        def take(response):
            with open(part, "wb") as f:
                shutil.copyfileobj(response, f, 1 << 20)
            if box[-1].closed:                  # stopped: the end of the data is not the end of the file
                raise EngineError("Stopped.")
        try:
            self._read(path, query, take, box)
            os.replace(part, target)
        finally:
            if os.path.exists(part):
                os.unlink(part)

    def upload(self, method, path, query, data, timeout=600, kind="application/x-tar", box=None):
        """DATA (bytes, or an open file) as the body; the answer, or None."""
        conn = _UnixConnection(self.socket_path, timeout)
        if box is not None:
            box.append(_Cutter(conn))
        headers = {"Content-Type": kind}
        if hasattr(data, "fileno"):
            headers["Content-Length"] = str(os.fstat(data.fileno()).st_size)
        try:
            conn.request(method, path + _query(query), body=data, headers=headers)
            response = conn.getresponse()
            answer = response.read()
        except (OSError, http.client.HTTPException) as e:
            raise EngineError(_os_words(e)) from None
        finally:
            conn.close()
        if response.status >= 400:
            raise EngineError(_message(answer, response.status), response.status)
        return JsonLines().feed(answer)

    # ---- images ----
    def images(self):
        return self.get("/images/json") or []

    def image(self, name):
        return self.get("/images/%s/json" % _q(name)) or {}

    def remove_image(self, name, force=False):
        return self.delete("/images/%s" % _q(name), {"force": force}, timeout=120)

    def tag_image(self, name, repo, tag="latest"):
        self.post("/images/%s/tag" % _q(name), {"repo": repo, "tag": tag}, expect_json=False)

    def prune_images(self, all=False):         # noqa: A002 (docker image prune --all)
        """Delete untagged images (ALL: every image no container uses):
        {"freed": bytes, "count": n}."""
        filters = {"dangling": ["false" if all else "true"]}
        answer = self.post("/images/prune", {"filters": filters}, timeout=300) or {}
        deleted = answer.get("ImagesDeleted") or []
        count = sum(1 for d in deleted if isinstance(d, dict) and d.get("Deleted"))
        return {"freed": answer.get("SpaceReclaimed") or 0, "count": count or len(deleted)}

    def history(self, name):
        """The image's layers, newest first: [{"Id", "Created", "CreatedBy", "Size", "Comment"}]."""
        return self.get("/images/%s/history" % _q(name)) or []

    def save_image(self, names, path, box=None):
        """Images (tags) into one .tar that `docker load` reads."""
        self.download("/images/get", [("names", n) for n in names], path, box)

    def load_image(self, path, box=None):
        """The images in a .tar (also .gz, .xz): their names."""
        with open(path, "rb") as f:
            said = self.upload("POST", "/images/load", None, f, box=box)
        names = []
        for item in said:
            if not isinstance(item, dict):
                continue
            if item.get("error"):
                raise EngineError(str(item["error"]))
            for line in str(item.get("stream") or "").splitlines():
                if ":" in line and line.lower().startswith("loaded image"):
                    names += [n.strip() for n in line.split(":", 1)[1].split(",") if n.strip()]
        return names

    def search(self, term, limit=25):
        answer = self.get("/images/search", {"term": term, "limit": limit}, timeout=60) or []
        return [_search_row(r) for r in answer if isinstance(r, dict)]

    # ---- volumes ----
    def volumes(self):
        answer = self.get("/volumes") or {}
        return answer.get("Volumes") or []

    def volume(self, name):
        return self.get("/volumes/%s" % _q(name)) or {}

    def create_volume(self, name=None):
        return self.post("/volumes/create", body={"Name": name or ""}) or {}

    def remove_volume(self, name, force=False):
        self.delete("/volumes/%s" % _q(name), {"force": force}, expect_json=False)

    def prune_volumes(self):
        """Delete every volume no container uses: {"freed": bytes, "count": n}."""
        # Docker 23+ prunes only anonymous volumes unless asked for all;
        # Podman prunes every unused one and refuses a filter it does not know.
        query = {"filters": {"all": ["true"]}} if self.name == "docker" else None
        answer = self.post("/volumes/prune", query, timeout=300) or {}
        return {"freed": answer.get("SpaceReclaimed") or 0, "count": len(answer.get("VolumesDeleted") or [])}

    def prune_build_cache(self):
        """Delete the build cache: {"freed": bytes, "count": n} (nothing when
        the engine has no build cache to prune)."""
        try:
            answer = self.post("/build/prune", timeout=300) or {}
        except EngineError as e:
            if e.status in (404, 405, 501):
                return {"freed": 0, "count": 0}
            raise
        return {"freed": answer.get("SpaceReclaimed") or 0, "count": len(answer.get("CachesDeleted") or [])}

    # ---- networks ----
    def networks(self):
        return self.get("/networks") or []

    def network(self, name):
        return self.get("/networks/%s" % _q(name)) or {}

    def create_network(self, name, subnet="", internal=False):
        body = {"Name": name, "Driver": "bridge", "Internal": bool(internal), "CheckDuplicate": True}
        if subnet:
            body["IPAM"] = {"Driver": "default", "Config": [{"Subnet": subnet}]}
        return self.post("/networks/create", body=body) or {}

    def remove_network(self, name):
        self.delete("/networks/%s" % _q(name), expect_json=False)

    def connect_network(self, name, ident):
        self.post("/networks/%s/connect" % _q(name), body={"Container": ident}, expect_json=False)

    def disconnect_network(self, name, ident):
        self.post("/networks/%s/disconnect" % _q(name), body={"Container": ident}, expect_json=False)

    def prune_networks(self):
        answer = self.post("/networks/prune", timeout=60) or {}
        return {"freed": 0, "count": len(answer.get("NetworksDeleted") or [])}

    def recent_events(self, hours=24, now=None):
        """What happened in the last HOURS, oldest first."""
        import time
        now = int(now or time.time())
        query = {"since": now - hours * 3600}
        # Podman ends at "now" only when it is told not to stream; Docker needs the end
        query.update({"stream": False} if self.name == "podman" else {"until": now})
        data = self.get("/events", query, expect_json=False, timeout=20)
        return [e for e in JsonLines().feed(data) if isinstance(e, dict)]

    # ---- the CLI ----
    def cli(self):
        if self.name == "podman" and shutil.which("podman"):
            return "podman"
        return "docker"

    def cli_env(self):
        env = dict(os.environ)
        env["DOCKER_HOST"] = self.host_uri
        env.pop("DOCKER_CONTEXT", None)
        if self.name == "podman":
            env.setdefault("PODMAN_COMPOSE_WARNING_LOGS", "false")
        return env

    def exec_argv(self, ident, shell=None, mark=""):
        if shell:
            command = [shell]
        else:
            command = ["sh", "-c", "command -v bash >/dev/null 2>&1 && exec bash || exec sh"]
        # Podman through the socket the window uses, not a storage of its own idea
        engine = ["--url", self.host_uri] if self.cli() == "podman" else []
        return [self.cli()] + engine + ["exec", "-it", "-e", "TERM=xterm-256color"] + (
            ["-e", "KITE_TERMINAL=" + mark] if mark else []) + [ident] + command

    def end_terminal(self, ident, mark):
        """End the shell exec_argv(mark=MARK) started, and what it runs. Neither engine does that when the terminal
        goes: the shell stayed in the container for ever. A process of its own, as the app may be closing."""
        engine = ["--url", self.host_uri] if self.cli() == "podman" else []
        script = 'for p in /proc/[0-9]*; do grep -qs "KITE_TERMINAL=$1" "$p/environ" && kill -HUP "${p#/proc/}"; done'
        try:
            subprocess.Popen([self.cli()] + engine + ["exec", ident, "sh", "-c", script, "sh", mark], env=self.cli_env(),
                             start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    # ---- streams ----
    def stream(self, method, path, query=None, body=None, on_data=None, on_end=None, headers=None):
        """Read a streamed answer on a thread: ON_DATA(bytes) for every piece,
        ON_END(None or the error) once at the end; both on that thread."""
        stream = Stream(self, method, path, query, body, headers)

        def run():
            error = None
            try:
                stream.open()
                for chunk in stream.chunks():
                    if on_data is not None:
                        on_data(chunk)
            except Exception as e:             # noqa: BLE001 (handed to on_end)
                if not stream.closed:
                    error = e
            finally:
                was_closed = stream.closed
                stream.close()
                if on_end is not None and not was_closed:
                    on_end(error)
        stream.thread = threading.Thread(target=run, daemon=True, name="kite-machines-stream")
        stream.thread.start()
        return stream

    def _json_stream(self, method, path, query, body, on_item, on_end, headers=None):
        parser = JsonLines()

        def data(chunk):
            for obj in parser.feed(chunk):
                on_item(obj)
        return self.stream(method, path, query, body, data, on_end, headers)

    def events(self, on_event, on_end=None, filters=None):
        return self._json_stream("GET", "/events", {"filters": filters or None}, None, on_event, on_end)

    def stats(self, ident, on_stats, on_end=None, interval=2):
        """One container's samples: containers.one_numbers reads them. (Podman's Docker-like answer comes
        every 5 s only, so its own is asked.)"""
        if self.name == "podman":
            return self._json_stream("GET", LIBPOD + "/containers/stats",
                                     {"stream": True, "interval": interval, "containers": ident}, None, on_stats, on_end)
        return self._json_stream("GET", "/containers/%s/stats" % _q(ident), {"stream": True}, None,
                                 on_stats, on_end)

    def stats_all(self, on_stats, on_end=None, interval=2):
        """ON_STATS({container id: numbers}) for every running container, each INTERVAL seconds:
        numbers are containers.stats_numbers' cpu, mem, mem_limit, net_rx, net_tx, blk_read,
        blk_write, pids (totals; no rates)."""
        from . import containers
        if self.name == "podman":
            def item(obj):
                if isinstance(obj, dict) and obj.get("Stats") is not None:
                    on_stats(containers.libpod_stats(obj))
            return self._json_stream("GET", LIBPOD + "/containers/stats", {"stream": True, "interval": interval},
                                     None, item, on_end)
        return _StatsRounds(self, on_stats, on_end, interval)

    def logs(self, ident, on_data, on_end=None, follow=True, tail=5000, timestamps=False, since=None):
        query = {"stdout": True, "stderr": True, "follow": follow, "timestamps": timestamps,
                 "tail": "all" if tail is None else tail, "since": since}
        return self.stream("GET", "/containers/%s/logs" % _q(ident), query, None, on_data, on_end)

    def log_whole(self, ident, take, timestamps=False, box=None):
        """Every line there is, once: TAKE(file object) reads it (as logs()' bytes)."""
        self._read("/containers/%s/logs" % _q(ident), {"stdout": True, "stderr": True, "follow": False, "tail": "all",
                                                       "timestamps": timestamps}, take, box)

    @staticmethod
    def _pull_query(ref):
        from . import containers
        name, tag, digest = containers.parse_ref(ref)
        return {"fromImage": name + ("@" + digest if digest else ""), "tag": None if digest else tag}

    def _pull_headers(self, ref):
        """Docker is told the login with each pull, or a private image "does not exist"; Podman finds it itself."""
        from . import containers
        auth = registry_auth(containers.parse_ref(ref)[0], none=None)
        return {"X-Registry-Auth": auth} if auth and self.name == "docker" else None

    def pull(self, ref, on_progress, on_end=None):
        return self._json_stream("POST", "/images/create", self._pull_query(ref), None, on_progress, on_end,
                                 headers=self._pull_headers(ref))

    def pull_sync(self, ref, on_progress=None, stream_box=None):
        """Pull REF and wait (call it off the main loop). ON_PROGRESS(dict)
        for every message, on this thread. Raises EngineError with the
        pull's own words when it fails. STREAM_BOX (a list) gets the Stream,
        so another thread can close() it to cancel."""
        self._transfer(Stream(self, "POST", "/images/create", self._pull_query(ref), headers=self._pull_headers(ref)),
                       "The pull was cancelled.",
                       on_progress, stream_box)

    def push_sync(self, ref, on_progress=None, stream_box=None):
        """Push REF (a tag of an image here) to its registry, waiting as pull_sync does."""
        from . import containers
        name, tag, _digest = containers.parse_ref(ref)
        self._transfer(Stream(self, "POST", "/images/%s/push" % urllib.parse.quote(name, safe="/:"), {"tag": tag},
                              headers={"X-Registry-Auth": registry_auth(name)}), "Stopped.", on_progress, stream_box)

    @staticmethod
    def _transfer(stream, stopped, on_progress, stream_box):
        if stream_box is not None:
            stream_box.append(stream)
        parser = JsonLines()
        failure = None
        try:
            stream.open()
            for chunk in stream.chunks():
                for obj in parser.feed(chunk):
                    if isinstance(obj, dict) and (obj.get("error") or obj.get("errorDetail")):
                        failure = obj.get("error") or (obj.get("errorDetail") or {}).get("message")
                    if on_progress is not None:
                        on_progress(obj)
        finally:
            closed = stream.closed
            stream.close()
        if closed:
            raise EngineError(stopped)
        if failure:
            raise EngineError(failure[:1].upper() + failure[1:])


class _Cutter:
    """close() ends an upload that another thread is sending."""

    def __init__(self, conn):
        self.conn = conn

    def close(self):
        try:
            self.conn.wire.shutdown(socket.SHUT_RDWR)
        except (AttributeError, OSError):       # not begun, or over
            pass


class _StatsRounds:
    """Docker has no one answer for every container's numbers: one question for each, in rounds,
    until close()."""

    def __init__(self, client, on_stats, on_end, interval):
        self.client, self.on_stats, self.on_end, self.interval = client, on_stats, on_end, interval
        self.stopped = threading.Event()
        self.closed = False
        self.before = {}
        self.thread = threading.Thread(target=self.run, daemon=True, name="kite-machines-stats")
        self.thread.start()

    def one(self, ident):
        from . import containers
        try:
            sample = self.client.get("/containers/%s/stats" % _q(ident), {"stream": False, "one-shot": True}) or {}
        except EngineError:
            return ident, None                  # it stopped meanwhile
        return ident, containers.stats_numbers(sample, self.before.get(ident))

    def run(self):
        import concurrent.futures
        error = None
        try:
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                while not self.closed:
                    ids = [c.get("Id") for c in self.client.get("/containers/json") or []]
                    numbers = {i: n for i, n in pool.map(self.one, ids) if n}
                    if not self.closed and self.before:
                        self.on_stats(numbers)
                    first, self.before = not self.before, numbers
                    self.stopped.wait(1 if first else self.interval)
        except Exception as e:                  # noqa: BLE001 (handed to on_end)
            error = e
        if self.on_end is not None and not self.closed:
            self.on_end(error)

    def close(self):
        self.closed = True
        self.stopped.set()


def registry_auth(name, home=None, none=""):
    """The X-Registry-Auth header for pushing to image NAME's registry: what `docker login` keeps
    in ~/.docker/config.json, else an empty one (Podman then looks in its own login file). NONE=None:
    None when nobody is signed in there."""
    import base64
    first = name.split("/", 1)[0]
    registry = first if "/" in name and ("." in first or ":" in first or first == "localhost") else "docker.io"
    keys = [registry, "https://" + registry]
    if registry == "docker.io":
        keys += ["https://index.docker.io/v1/", "index.docker.io"]
    folder = os.environ.get("DOCKER_CONFIG") or os.path.join(home or os.path.expanduser("~"), ".docker")
    login = {}
    try:
        with open(os.path.join(folder, "config.json"), encoding="utf-8") as f:
            auths = json.load(f).get("auths") or {}
        coded = next((auths[k]["auth"] for k in keys if (auths.get(k) or {}).get("auth")), None)
        if coded:
            user, _colon, secret = base64.b64decode(coded).decode().partition(":")
            login = {"username": user, "password": secret, "serveraddress": registry}
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    if not login and none is None:
        return None
    return base64.urlsafe_b64encode(json.dumps(login).encode()).decode()


def _q(ident):
    return urllib.parse.quote(str(ident), safe="")


def _search_row(row):
    def pick(*keys, default=""):
        for key in keys:
            if key in row and row[key] is not None:
                return row[key]
        return default
    official = pick("is_official", "IsOfficial", "Official", default=False)
    if isinstance(official, str):
        official = official.lower() in ("true", "[ok]", "ok", "yes")
    name = pick("name", "Name")
    # Podman says "docker.io/library/nginx"; Docker says "nginx"
    for prefix in ("docker.io/library/", "docker.io/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    stars = pick("star_count", "StarCount", "Stars", default=0)
    try:
        stars = int(stars)
    except (TypeError, ValueError):
        stars = 0
    return {"name": name, "description": (pick("description", "Description") or "").strip(),
            "stars": stars, "official": bool(official)}


def merge_libpod_ports(rows, native):
    """Put the libpod list's Ports (host_port, container_port, protocol,
    host_ip, range) into compat rows whose Ports have no host port, as
    compat entries (PublicPort, PrivatePort, Type, IP)."""
    by_id = {}
    for n in native or []:
        if isinstance(n, dict) and (n.get("Id") or n.get("ID")):
            by_id[n.get("Id") or n.get("ID")] = n
    for row in rows:
        n = by_id.get(row.get("Id"))
        if n is None:
            continue
        if n.get("PodName") and not row.get("PodName"):
            row["PodName"] = n["PodName"]
        for key in ("StartedAt", "ExitedAt", "ExitCode"):     # unix times: words that never go stale
            if isinstance(n.get(key), int) and key not in row:
                row[key] = n[key]
        if n.get("Status") in ("healthy", "unhealthy", "starting"):         # its health check, not its state
            row["Health"] = n["Status"]
        if n.get("AutoRemove"):
            row["AutoRemove"] = True
        if isinstance(n.get("Restarts"), int):
            row["Restarts"] = n["Restarts"]
        there = [p for p in row.get("Ports") or [] if (p or {}).get("PublicPort")]
        ports = []
        for p in n.get("Ports") or []:
            host, inner = p.get("host_port") or 0, p.get("container_port") or 0
            if not host:
                continue
            for i in range(max(1, int(p.get("range") or 1))):
                ports.append({"PublicPort": host + i, "PrivatePort": inner + i,
                              "Type": p.get("protocol") or "tcp", "IP": p.get("host_ip") or ""})
        if len(ports) > len(there):             # (of several, the compat list may name one)
            row["Ports"] = ports
    return rows


def summarise_df(raw):
    """The engine's /system/df in the shape DF (module docstring) says."""
    def num(value):
        try:
            return int(value)
        except (TypeError, ValueError):
            return -1

    images = raw.get("Images") or []
    image_size = 0
    image_active = 0
    image_reclaim = 0
    layers = raw.get("LayersSize")
    for img in images:
        size = max(0, num(img.get("Size")))
        shared = max(0, num(img.get("SharedSize")))
        used = num(img.get("Containers")) > 0
        image_size += size
        if used:
            image_active += 1
        else:
            image_reclaim += max(0, size - shared)
    if isinstance(layers, (int, float)) and layers > 0:
        image_size = int(layers)
    conts = raw.get("Containers") or []
    cont_size = 0
    cont_reclaim = 0
    running = 0
    for c in conts:
        size = max(0, num(c.get("SizeRw")))
        cont_size += size
        if (c.get("State") or "").lower() == "running":
            running += 1
        else:
            cont_reclaim += size
    vols = raw.get("Volumes") or []
    vol_size = 0
    vol_active = 0
    vol_reclaim = 0
    vol_unknown = False
    for v in vols:
        usage = v.get("UsageData") or {}
        size = num(usage.get("Size"))
        refs = num(usage.get("RefCount"))
        if size < 0:
            vol_unknown = True
            size = 0
        vol_size += size
        if refs > 0:
            vol_active += 1
        else:
            vol_reclaim += size
    cache = raw.get("BuildCache") or []
    cache_size = 0
    cache_reclaim = 0
    for b in cache:
        size = max(0, num(b.get("Size")))
        cache_size += size
        if not b.get("InUse"):
            cache_reclaim += size
    result = {
        "images": {"count": len(images), "size": image_size, "active": image_active,
                   "reclaimable": image_reclaim},
        "containers": {"count": len(conts), "running": running, "size": cont_size,
                       "reclaimable": cont_reclaim},
        "volumes": {"count": len(vols), "size": -1 if vol_unknown and not vol_size else vol_size,
                    "active": vol_active, "reclaimable": vol_reclaim},
        "build_cache": {"count": len(cache), "size": cache_size, "reclaimable": cache_reclaim},
    }
    result["total"] = sum(max(0, part["size"]) for part in result.values())
    return result
