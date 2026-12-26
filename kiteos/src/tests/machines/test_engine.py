"""kitemachines.engine against a fake engine on a Unix socket in the scratch
folder: plain calls, errors in words, chunked JSON streams cut anywhere, a
multiplexed log stream, closing a stream that waits, and connect()'s refusals."""
import http.server
import json
import os
import socketserver
import threading
import time

from kitemachines import containers, engine

EVENTS = [
    {"Type": "container", "Action": "start", "Actor": {"ID": "abc", "Attributes": {"name": "web"}}},
    {"Type": "image", "Action": "pull", "Actor": {"ID": "nginx:alpine", "Attributes": {}}},
]


def frame(stream, text):
    data = text.encode()
    return bytes([stream, 0, 0, 0]) + len(data).to_bytes(4, "big") + data


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    calls = []

    def log_message(self, *_args):
        pass

    def _json(self, obj, status=200):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _empty(self, status=204):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _chunks(self, pieces, hold=None):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        for piece in pieces:
            self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
            self.wfile.flush()
            time.sleep(0.02)
        if hold is not None:
            hold.wait(5)                     # the client closes first
            return
        self.wfile.write(b"0\r\n\r\n")
        self.wfile.flush()

    def do_GET(self):
        Handler.calls.append(("GET", self.path))
        path = self.path.split("?")[0]
        if path == "/_ping":
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"OK")
        elif path == "/version":
            self._json({"Version": "5.4.2", "ApiVersion": "1.41", "Os": "linux", "Arch": "amd64",
                        "Components": [{"Name": "Podman Engine", "Version": "5.4.2"}]})
        elif path == "/containers/json":
            # Podman's compat list: a compose container's port without its host port
            self._json([{"Id": "abc" * 10, "Names": ["/web"], "State": "running", "Status": "Up 3 minutes",
                         "Image": "docker.io/library/nginx:alpine", "Ports": [{"PrivatePort": 80, "Type": "tcp"}],
                         "Labels": {"com.docker.compose.project": "shop"}},
                        {"Id": "def" * 10, "Names": ["/db"], "State": "exited", "Ports": [], "Labels": {}}])
        elif path == "/v5.0.0/libpod/containers/json":
            self._json([{"Id": "abc" * 10, "PodName": "", "Ports": [
                {"host_ip": "", "container_port": 80, "host_port": 8080, "range": 1, "protocol": "tcp"},
                {"host_ip": "127.0.0.1", "container_port": 9000, "host_port": 9000, "range": 2, "protocol": "udp"}]},
                        {"Id": "def" * 10, "Ports": None}])
        elif path == "/containers/missing/json":
            self._json({"message": "no such container"}, 404)
        elif path == "/system/df":
            self._json({"LayersSize": 1000,
                        "Images": [{"Size": 600, "SharedSize": 100, "Containers": 1},
                                   {"Size": 400, "SharedSize": 0, "Containers": 0}],
                        "Containers": [{"SizeRw": 10, "State": "running"}, {"SizeRw": 5, "State": "exited"}],
                        "Volumes": [{"Name": "a", "UsageData": {"Size": 50, "RefCount": 1}},
                                    {"Name": "b", "UsageData": {"Size": 30, "RefCount": 0}}],
                        "BuildCache": []})
        elif path == "/events":
            whole = b"".join(json.dumps(e).encode() + b"\n" for e in EVENTS)
            # cut inside the first event and inside the second
            self._chunks([whole[:17], whole[17:90], whole[90:]], hold=self.server.hold)
        elif path == "/containers/abc/logs":
            data = frame(1, "hello\n") + frame(2, "oops\n") + frame(1, "wörld\n")
            self._chunks([data[:5], data[5:20], data[20:]])
        elif path == "/images/search":
            self._json([{"name": "docker.io/library/nginx", "description": "Official build of Nginx.",
                         "star_count": 20000, "is_official": True}])
        elif path == "/volumes":
            self._json({"Volumes": [{"Name": "data", "Driver": "local", "Mountpoint": "/v/data/_data"}]})
        else:
            self._json({"message": "page not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        Handler.calls.append(("POST", self.path, body))
        path = self.path.split("?")[0]
        if path == "/containers/abc/start":
            self._empty()
        elif path == "/containers/abc/stop":
            self._json({"message": "container already stopped"}, 304) if False else self._empty()
        elif path == "/containers/create":
            self._json({"Id": "new123", "Warnings": []}, 201)
        elif path == "/images/create":
            lines = [{"status": "Pulling from library/alpine", "id": "latest"},
                     {"status": "Pulling fs layer", "id": "l1"},
                     {"status": "Downloading", "id": "l1", "progressDetail": {"current": 50, "total": 100}},
                     {"status": "Pull complete", "id": "l1"},
                     {"status": "Status: Downloaded newer image for alpine:latest"}]
            whole = b"".join(json.dumps(l).encode() + b"\r\n" for l in lines)
            self._chunks([whole[i:i + 33] for i in range(0, len(whole), 33)])
        elif path == "/images/prune":
            self._json({"ImagesDeleted": [{"Deleted": "sha256:1"}, {"Untagged": "x"}], "SpaceReclaimed": 1234})
        elif path == "/containers/busy/start":
            self._json({"cause": "port is already allocated"}, 500)
        else:
            self._json({"message": "page not found"}, 404)

    def do_DELETE(self):
        Handler.calls.append(("DELETE", self.path))
        if self.path.startswith("/containers/abc"):
            self._empty()
        else:
            self._json({"message": "no such container"}, 404)


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def fake(tmp):
    path = os.path.join(tmp, "engine.sock")
    server = Server(path, Handler)
    server.hold = threading.Event()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, path


def stop(server):
    server.hold.set()
    server.shutdown()
    server.server_close()


def test_connect_refuses_real_engines():
    assert os.environ.get("KITE_MACHINES_NO_ENGINES") == "1"
    for name in ("podman", "docker"):
        try:
            engine.connect(name)
        except engine.Unavailable as e:
            assert e.reason == "switched-off"
        else:
            raise AssertionError("connect() reached a real engine")


def test_connect_missing_socket(tmp):
    try:
        engine.connect("podman", socket_path=os.path.join(tmp, "nothing.sock"))
    except engine.Unavailable as e:
        assert e.reason == "not-running"
        assert "does not answer" in str(e) or "not running" in str(e)
    else:
        raise AssertionError("no Unavailable")


def test_calls_and_version(tmp):
    server, path = fake(tmp)
    try:
        client = engine.connect("podman", socket_path=path)
        assert client.host_uri == "unix://" + path
        v = client.version()
        assert v["name"] == "Podman" and v["version"] == "5.4.2" and v["api"] == "1.41"
        rows = client.containers()
        assert rows[0]["Names"] == ["/web"]
        # the host ports come from the libpod list (Podman only)
        assert rows[0]["Ports"] == [{"PublicPort": 8080, "PrivatePort": 80, "Type": "tcp", "IP": ""},
                                    {"PublicPort": 9000, "PrivatePort": 9000, "Type": "udp", "IP": "127.0.0.1"},
                                    {"PublicPort": 9001, "PrivatePort": 9001, "Type": "udp", "IP": "127.0.0.1"}]
        assert containers.container_row(rows[0])["ports"][0]["url"] == "http://localhost:8080"
        assert rows[1]["Ports"] == []
        docker_rows = engine.Client("docker", path).containers()
        assert docker_rows[0]["Ports"] == [{"PrivatePort": 80, "Type": "tcp"}]
        assert sum(1 for c in Handler.calls if "libpod" in c[1]) == 1
        client.start("abc")
        new = client.create({"Image": "alpine"}, name="t1")
        assert new == "new123"
        assert any(c[0] == "POST" and c[1] == "/containers/create?name=t1" for c in Handler.calls)
        client.remove("abc", force=True, volumes=True)
        assert ("DELETE", "/containers/abc?force=true&v=true") in Handler.calls
        hits = client.search("nginx")
        assert hits == [{"name": "nginx", "description": "Official build of Nginx.", "stars": 20000,
                         "official": True}]
        assert client.prune_images(all=True) == {"freed": 1234, "count": 1}
        assert client.volumes()[0]["Name"] == "data"
    finally:
        stop(server)


def test_errors_in_words(tmp):
    server, path = fake(tmp)
    try:
        client = engine.Client("podman", path)
        try:
            client.container("missing")
        except engine.EngineError as e:
            assert e.status == 404 and str(e) == "No such container"
        else:
            raise AssertionError("no error")
        try:
            client.start("busy")
        except engine.EngineError as e:
            assert str(e) == "Port is already allocated"
    finally:
        stop(server)
    # the engine gone: words, not a traceback
    try:
        engine.Client("podman", os.path.join(tmp, "gone.sock")).containers()
    except engine.EngineError as e:
        assert str(e) == "The container engine is not running."


def test_df(tmp):
    server, path = fake(tmp)
    try:
        df = engine.Client("podman", path).df()
    finally:
        stop(server)
    assert df["images"] == {"count": 2, "size": 1000, "active": 1, "reclaimable": 400}
    assert df["containers"] == {"count": 2, "running": 1, "size": 15, "reclaimable": 5}
    assert df["volumes"] == {"count": 2, "size": 80, "active": 1, "reclaimable": 30}
    assert df["build_cache"]["count"] == 0
    assert df["total"] == 1000 + 15 + 80


def test_events_stream_cut_anywhere_and_closed(tmp):
    server, path = fake(tmp)
    got = []
    ended = []
    arrived = threading.Event()

    def on_event(e):
        got.append(e)
        if len(got) == 2:
            arrived.set()
    try:
        client = engine.Client("podman", path)
        stream = client.events(on_event, on_end=ended.append)
        assert arrived.wait(5), "events did not arrive"
        assert got == EVENTS
        stream.close()                         # the server is still holding it open
        stream.join(5)
        assert not stream.thread.is_alive()
        assert ended == []                     # closed by us: no on_end
    finally:
        stop(server)


def test_log_stream_multiplexed(tmp):
    server, path = fake(tmp)
    demux = containers.LogDemux()
    out = []
    ended = threading.Event()
    errors = []
    try:
        client = engine.Client("podman", path)
        client.logs("abc", lambda data: out.extend(demux.feed(data)),
                    on_end=lambda err: (errors.append(err), ended.set()))
        assert ended.wait(5)
    finally:
        stop(server)
    assert errors == [None]
    assert demux.tty is False
    text = "".join(t for _s, t in out)
    assert text == "hello\noops\nwörld\n"
    assert [s for s, _t in out if "oops" in _t] == [2]


def test_pull_stream(tmp):
    server, path = fake(tmp)
    progress = containers.PullProgress()
    fractions = []
    ended = threading.Event()

    def on(e):
        progress.feed(e)
        fractions.append(progress.fraction())
    try:
        engine.Client("podman", path).pull("alpine", on, on_end=lambda _e: ended.set())
        assert ended.wait(5)
    finally:
        stop(server)
    post = [c for c in Handler.calls if c[0] == "POST" and c[1].startswith("/images/create")][-1]
    assert post[1] == "/images/create?fromImage=alpine&tag=latest"
    assert 0.5 in fractions
    assert progress.done and progress.error is None and progress.fraction() == 1.0


def test_json_lines_noise_and_halves():
    parser = engine.JsonLines()
    assert parser.feed(b'{"a": 1}\n{"b"') == [{"a": 1}]
    assert parser.feed(b': 2}\nnot json\n{"c": 3}') == [{"b": 2}, {"c": 3}]
    assert parser.feed("{\"d\": \"\u00e9\"}".encode()[:8]) == []
    assert parser.feed("{\"d\": \"\u00e9\"}".encode()[8:]) == [{"d": "\u00e9"}]


def test_exec_argv_and_env(tmp):
    client = engine.Client("docker", os.path.join(tmp, "d.sock"))
    argv = client.exec_argv("abc")
    assert argv[:3] == ["docker", "exec", "-it"] and "abc" in argv
    assert argv[-3:-1] == ["sh", "-c"] and "bash" in argv[-1]
    marked = client.exec_argv("abc", mark="7-1")
    assert marked[marked.index("abc") - 1] == "KITE_TERMINAL=7-1"       # end_terminal finds the shell by it
    env = client.cli_env()
    assert env["DOCKER_HOST"] == "unix://" + os.path.join(tmp, "d.sock")


def test_start_refused_in_tests():
    assert engine.start("podman")


def test_failure_words_and_fuse_storage(tmp):
    journal = """Starting podman.service - Podman API Service...
time="2026-12-21T10:00:00Z" level=error msg="'overlay' is not supported over overlayfs, a mount_program is required: backing file system is unsupported for this graph driver"
podman.service: Main process exited, code=exited, status=125/n/a
podman.service: Failed with result 'exit-code'."""
    why, fuse = engine.failure_words(journal)
    assert fuse
    assert why.startswith("'overlay' is not supported over overlayfs, a mount_program is required")
    why, fuse = engine.failure_words("Error: database is locked\n")
    assert why == "database is locked" and not fuse
    assert engine.failure_words("") == (None, False)
    conf = os.path.join(tmp, "containers", "storage.conf")
    os.makedirs(os.path.dirname(conf))
    with open(conf, "w") as f:
        f.write("[storage]\ndriver = \"vfs\"\n")
    assert engine.use_fuse_storage(config_home=tmp) is None
    with open(conf) as f:
        text = f.read()
    assert 'mount_program = "/usr/bin/fuse-overlayfs"' in text and 'driver = "overlay"' in text
    with open(conf + ".kite-backup") as f:
        assert "vfs" in f.read()


def test_docker_is_told_the_login_with_a_pull(tmp):
    import base64
    before = os.environ.get("DOCKER_CONFIG")
    os.environ["DOCKER_CONFIG"] = tmp
    try:
        docker, podman = engine.Client("docker", "/x"), engine.Client("podman", "/x")
        assert docker._pull_headers("ghcr.io/me/app:1") is None                 # nobody is signed in there
        with open(os.path.join(tmp, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"auths": {"ghcr.io": {"auth": base64.b64encode(b"me:not-a-real-one").decode()}}}, f)
        said = json.loads(base64.urlsafe_b64decode(docker._pull_headers("ghcr.io/me/app:1")["X-Registry-Auth"]))
        assert said["username"] == "me" and docker._pull_headers("nginx") is None
        assert podman._pull_headers("ghcr.io/me/app:1") is None                 # it looks for itself
    finally:
        os.environ["DOCKER_CONFIG"] = before or ""


def test_a_stopper_closes_what_waits_and_what_comes_late():
    class Wait:
        closed = False

        def close(self):
            self.closed = True
    first, late, box = Wait(), Wait(), engine.Stopper()
    box.append(first)
    box.check()
    box.stop()
    box.append(late)
    assert first.closed and late.closed
    for step in (box.check, box.hold):
        try:
            step()
            raise AssertionError("went on")
        except engine.Stopped:
            pass
