"""kitemachines.containers: rows, compose grouping, ports, log frames, stats,
images, volumes, the Run form and pull progress."""
from kitemachines import containers as c


def api(name, state="running", project=None, ports=(), status=None, service=None, **labels):
    lab = dict(labels)
    if project:
        lab["com.docker.compose.project"] = project
        lab["com.docker.compose.project.working_dir"] = "/home/me/" + project
        lab["com.docker.compose.project.config_files"] = "/home/me/%s/compose.yaml" % project
        lab["com.docker.compose.service"] = service or name
    return {"Id": name * 8, "Names": ["/" + name], "State": state,
            "Status": status or ("Up 3 minutes" if state == "running" else "Exited (0) 2 hours ago"),
            "Image": "docker.io/library/nginx:alpine", "ImageID": "sha256:" + "f" * 64,
            "Ports": list(ports), "Labels": lab, "Created": 1700000000}


def test_row_words_and_image():
    row = c.container_row(api("web"))
    assert row["name"] == "web" and row["image"] == "nginx:alpine" and row["kind"] == "running"
    assert row["status"] == "Up 3 minutes" and row["state_words"] == "Running"
    stopped = c.container_row(api("db", "exited", status="Exited (137) 5 minutes ago"))
    assert stopped["status"] == "Stopped 5 minutes ago (exit code 137)"
    assert stopped["kind"] == "stopped" and not stopped["running"]
    assert c.container_row(api("x", "exited"))["status"] == "Stopped 2 hours ago"
    assert c.container_row(api("p", status="Up Less than a second"))["status"] == "Up less than a second"
    import time
    now = time.mktime((2026, 12, 21, 15, 0, 0, 0, 0, -1))
    started = time.mktime((2026, 12, 21, 12, 13, 0, 0, 0, -1))
    assert c.container_row(dict(api("p"), StartedAt=int(started)), now)["status"] == "Running since 12:13"
    gone = dict(api("q", "exited"), ExitedAt=int(started - 86400), ExitCode=137)
    assert c.container_row(gone, now)["status"] == "Stopped at yesterday 12:13 (exit code 137)"
    assert c.when_words(time.mktime((2026, 3, 2, 9, 0, 0, 0, 0, -1)), now) == "2 Mar"
    assert c.parse_time("2026-12-21T12:12:03.123456789Z") == 1797855123
    assert c.parse_time("2026-12-21T19:12:03+07:00") == 1797855123
    assert c.parse_time("0001-01-01T00:00:00Z") is None and c.parse_time("") is None
    assert c.when_words(time.mktime((2025, 3, 2, 9, 0, 0, 0, 0, -1)), now) == "2 Mar 2025"


def test_ports_deduplicated_with_links():
    ports = [{"IP": "0.0.0.0", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"},
             {"IP": "::", "PrivatePort": 80, "PublicPort": 8080, "Type": "tcp"},
             {"PrivatePort": 443, "Type": "tcp"},
             {"IP": "127.0.0.1", "PrivatePort": 53, "PublicPort": 5353, "Type": "udp"},
             {"IP": "0.0.0.0", "PrivatePort": 443, "PublicPort": 8443, "Type": "tcp"}]
    links = c.port_links(ports)
    assert [p["text"] for p in links] == ["5353:53/udp", "8080:80", "8443:443"]
    assert links[1]["url"] == "http://localhost:8080"
    assert links[2]["url"] == "https://localhost:8443"
    assert links[0]["url"] is None


def test_compose_grouping_and_podman_label():
    rows = [c.container_row(x) for x in (
        api("lone"),
        api("shop-web-1", project="shop", service="web"),
        api("shop-db-1", "exited", project="shop", service="db"),
        api("blog_app_1", **{"io.podman.compose.project": "blog"}),
    )]
    groups = c.group_rows(rows)
    assert [g["project"] for g in groups] == [None, "blog", "shop"]
    shop = groups[2]
    assert [m["name"] for m in shop["containers"]] == ["shop-db-1", "shop-web-1"]
    assert shop["running"] == 1 and shop["total"] == 2
    assert shop["working_dir"] == "/home/me/shop"
    assert shop["config_files"] == ["/home/me/shop/compose.yaml"]
    assert c.matches(rows[1], "shop web") and not c.matches(rows[0], "shop")
    assert c.matches(rows[0], "NGINX")


def test_log_demux_frames_and_tty():
    def frame(stream, data):
        return bytes([stream, 0, 0, 0]) + len(data).to_bytes(4, "big") + data
    data = frame(1, b"one\n") + frame(1, b"tw") + frame(2, b"err\n") + frame(1, "\u00e9".encode()[:1])
    data += frame(1, "\u00e9".encode()[1:] + b"\n")
    d = c.LogDemux()
    out = []
    for i in range(0, len(data), 3):                # cut into tiny pieces
        out += d.feed(data[i:i + 3])
    assert d.tty is False
    assert "".join(t for s, t in out if s == 1) == "one\ntw\u00e9\n"
    assert [t for s, t in out if s == 2] == ["err\n"]
    raw = c.LogDemux()
    assert raw.feed(b"plain ") == []
    assert raw.feed(b"text from a tty\n") == [(0, "plain text from a tty\n")]
    assert raw.tty is True
    assert c.LogDemux(tty=True).feed(b"x") == [(0, "x")]


def test_stats_docker_formula():
    sample = {
        "read": "2026-12-21T10:00:02.000000000Z",
        "cpu_stats": {"cpu_usage": {"total_usage": 3_000_000_000}, "system_cpu_usage": 20_000_000_000,
                      "online_cpus": 4},
        "precpu_stats": {"cpu_usage": {"total_usage": 2_000_000_000}, "system_cpu_usage": 16_000_000_000},
        "memory_stats": {"usage": 300_000_000, "limit": 1_000_000_000, "stats": {"inactive_file": 100_000_000}},
        "networks": {"eth0": {"rx_bytes": 3000, "tx_bytes": 1000}, "eth1": {"rx_bytes": 1000, "tx_bytes": 0}},
        "blkio_stats": {"io_service_bytes_recursive": [{"op": "Read", "value": 4096}, {"op": "write", "value": 8192}]},
        "pids_stats": {"current": 7},
    }
    n = c.stats_numbers(sample)
    assert abs(n["cpu"] - 100.0) < 1e-6           # 1 s of 4 s of all processors, x4
    assert n["mem"] == 200_000_000 and n["mem_limit"] == 1_000_000_000 and abs(n["mem_percent"] - 20) < 1e-9
    assert (n["net_rx"], n["net_tx"], n["blk_read"], n["blk_write"], n["pids"]) == (4000, 1000, 4096, 8192, 7)
    later = dict(sample, read="2026-12-21T10:00:04.000000000Z",
                 networks={"eth0": {"rx_bytes": 7000, "tx_bytes": 1000}})
    m = c.stats_numbers(later, n)
    assert m["net_rx_rate"] == 1500.0 and m["net_tx_rate"] == 0.0
    unlimited = dict(sample, memory_stats={"usage": 10, "limit": 1 << 62})
    assert c.stats_numbers(unlimited)["mem_limit"] == 0
    # no precpu (first sample of some engines): from the previous numbers
    first = dict(sample, precpu_stats={})
    assert c.stats_numbers(first)["cpu"] == 0.0
    assert abs(c.stats_numbers(first, {"_cpu_total": 2_000_000_000, "_cpu_system": 16_000_000_000})["cpu"]
               - 100.0) < 1e-6


def test_history_keeps_last():
    h = c.History(3)
    for v in range(5):
        h.add(v)
    assert list(h) == [2.0, 3.0, 4.0] and h.peak(10) == 10 and h.peak() == 4.0


def test_image_rows():
    images = [{"Id": "sha256:" + "a" * 64, "RepoTags": ["docker.io/library/nginx:alpine", "localhost:5000/web"],
               "Size": 50_000_000, "Created": 1},
              {"Id": "sha256:" + "b" * 64, "RepoTags": ["<none>:<none>"],
               "RepoDigests": ["docker.io/library/redis@sha256:12"], "Size": 10, "Created": 2}]
    conts = [{"Names": ["/web"], "ImageID": "sha256:" + "a" * 64}]
    rows = c.image_rows(images, conts)
    assert [r["title"] for r in rows] == ["localhost:5000/web:latest", "nginx:alpine", "Untagged image"]
    nginx = rows[1]
    assert nginx["ref"] == "docker.io/library/nginx:alpine" and nginx["in_use"] and nginx["used_by"] == ["web"]
    assert rows[2]["dangling"] and rows[2]["repo"] == "redis" and not rows[2]["in_use"]
    assert rows[2]["short_id"] == "b" * 12


def test_parse_ref():
    assert c.parse_ref("nginx") == ("nginx", "latest", None)
    assert c.parse_ref("nginx:alpine") == ("nginx", "alpine", None)
    assert c.parse_ref("localhost:5000/a/b") == ("localhost:5000/a/b", "latest", None)
    assert c.parse_ref("localhost:5000/a/b:1.2") == ("localhost:5000/a/b", "1.2", None)
    assert c.parse_ref("alpine@sha256:abc") == ("alpine", None, "sha256:abc")
    for bad in ("", "a b", "nginx:", "-x", "x/"):
        try:
            c.parse_ref(bad)
        except ValueError as e:
            assert str(e)
        else:
            raise AssertionError(bad)


def test_volume_rows_and_mounts():
    vols = [{"Name": "data", "Driver": "local", "Mountpoint": "/m/data/_data"},
            {"Name": "e" * 64, "Driver": "local", "Mountpoint": "/m/e/_data"}]
    conts = [{"Names": ["/db"], "Mounts": [{"Type": "volume", "Name": "data"}]}]
    df = {"Volumes": [{"Name": "data", "UsageData": {"Size": 42, "RefCount": 1}}]}
    rows = c.volume_rows(vols, conts, df)
    assert rows[0]["name"] == "data" and rows[0]["used_by"] == ["db"] and rows[0]["size"] == 42
    assert rows[1]["anonymous"] and rows[1]["title"].startswith("Unnamed volume ") and rows[1]["size"] == -1
    mounts = c.mount_rows({"Mounts": [
        {"Type": "bind", "Source": "/home/me/site", "Destination": "/usr/share/nginx/html", "RW": False},
        {"Type": "volume", "Name": "data", "Source": "/m/data/_data", "Destination": "/data", "RW": True},
        {"Type": "tmpfs", "Destination": "/tmp"}]})
    assert [m["destination"] for m in mounts] == ["/data", "/tmp", "/usr/share/nginx/html"]
    assert mounts[2]["path"] == "/home/me/site" and not mounts[2]["writable"]
    assert mounts[1]["path"] is None


def test_run_form():
    assert c.parse_port("8080:80") == ("", 8080, 80, "tcp")
    assert c.parse_port("127.0.0.1:53:53/udp") == ("127.0.0.1", 53, 53, "udp")
    assert c.parse_port("80") == ("", 80, 80, "tcp")
    for bad in ("", "x:80", "8080:99999", "1:2:3:4", "80/xyz"):
        try:
            c.parse_port(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    assert c.parse_env("A=b=c") == ("A", "b=c") and c.parse_env("DEBUG") == ("DEBUG", "")
    assert c.parse_volume("/srv/site:/usr/share/nginx/html:ro") == ("/srv/site", "/usr/share/nginx/html", True)
    assert c.parse_volume("data:/data") == ("data", "/data", False)
    for bad in ("data", "data:rel", "bad name:/x"):
        try:
            c.parse_volume(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(bad)
    body = c.run_body("nginx:alpine", ports=[("", 8080, 80, "tcp")], env=[("A", "1")],
                      volumes=[("~/site", "/html", True), ("data", "/data", False)], restart="unless-stopped",
                      command="nginx -g 'daemon off;'", home="/home/me")
    assert body["Cmd"] == ["nginx", "-g", "daemon off;"]
    assert body["ExposedPorts"] == {"80/tcp": {}}
    assert body["HostConfig"]["PortBindings"] == {"80/tcp": [{"HostIp": "", "HostPort": "8080"}]}
    assert body["HostConfig"]["Binds"] == ["/home/me/site:/html:ro", "data:/data"]
    assert body["HostConfig"]["RestartPolicy"] == {"Name": "unless-stopped"}
    assert body["Env"] == ["A=1"]
    assert "HostConfig" not in c.run_body("alpine")
    assert c.valid_name(" web-1 ") == "web-1"
    try:
        c.valid_name("my web")
    except ValueError:
        pass
    else:
        raise AssertionError("space allowed")


def test_pull_progress_words():
    p = c.PullProgress()
    assert p.fraction() is None and p.words() == "Starting"
    p.feed({"status": "Pulling fs layer", "id": "a"})
    p.feed({"status": "Pulling fs layer", "id": "b"})
    p.feed({"status": "Downloading", "id": "a", "progressDetail": {"current": 1_000_000, "total": 2_000_000}})
    p.feed({"status": "Downloading", "id": "b", "progressDetail": {"current": 0, "total": 2_000_000}})
    assert p.fraction() == 0.25
    assert p.words() == "0 of 2 layers done, 1.0 MB of 4.0 MB"
    p.feed({"status": "Pull complete", "id": "a"})
    assert p.words().startswith("1 of 2 layers done")
    p.feed({"error": "manifest unknown", "errorDetail": {"message": "manifest unknown"}})
    assert p.error == "Manifest unknown" and p.words() == "Manifest unknown"


def test_pull_error_words():
    assert c.pull_error_words("x:1", "Denied: requested access to the resource is denied").startswith(
        "There is no image called x:1")
    assert "too many pulls" in c.pull_error_words("x", "toomanyrequests: You have reached your pull rate limit")
    assert c.pull_error_words("x", "dial tcp: lookup registry-1.docker.io: no such host").startswith("The registry")
    assert c.pull_error_words("x", "Something else") == "Something else"


def test_an_image_in_use_stays_but_not_each_of_its_names():
    def image(ident, tags, digests=None):
        return {"Id": ident, "RepoTags": tags, "RepoDigests": ["docker.io/library/x@sha256:1"] if digests is None else digests, "Size": 1}
    rows = c.image_rows([image("one", ["docker.io/library/a:1", "docker.io/library/a:2"]), image("two", ["docker.io/library/b:1"]),
                         image("mine", ["localhost/m:1"], ["localhost/m@sha256:2"]), image("old", [], [])],
                        [{"ImageID": "one", "Names": ["/web"]}])
    by = {r["title"]: r for r in rows}
    free, kept = c.images_to_delete([by["a:1"], by["b:1"]], rows)
    assert [r["title"] for r in free] == ["a:1", "b:1"] and kept == []
    free, kept = c.images_to_delete([by["a:1"], by["a:2"], by["b:1"]], rows)
    assert [r["title"] for r in free] == ["b:1"] and [r["title"] for r in kept] == ["a:1", "a:2"]
    assert c.again_words([by["a:1"]], rows).startswith("Only the name goes")
    assert "can be pulled again" in c.again_words([by["b:1"]], rows)
    assert by["m:1"]["made_here"] and by["Untagged image"]["made_here"] and not by["b:1"]["made_here"]
    assert "building it again" in c.again_words([by["m:1"]], rows)
    assert c.again_words([by["b:1"], by["m:1"]], rows) == "m:1 was made on this computer and cannot be pulled again."
