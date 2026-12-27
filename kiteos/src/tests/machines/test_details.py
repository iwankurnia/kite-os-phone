"""kitemachines.details: the docker run command, the readable groups, what needs a look, activity."""
from kitemachines import containers, details

IMAGE = {"Config": {"Env": ["PATH=/bin", "V=1"], "Cmd": ["serve", "-g", "daemon off;"], "Entrypoint": ["/start.sh"], "WorkingDir": "/"}}
INFO = {"Id": "d169dc3e0206" + "0" * 52, "Name": "/web", "Created": "2026-12-25T12:25:44.680285444Z",
        "State": {"Status": "exited", "ExitCode": 3, "StartedAt": "0001-01-01T00:00:00Z"},
        "HostConfig": {"PortBindings": {"80/tcp": [{"HostIp": "0.0.0.0", "HostPort": "8080"}], "53/udp": [{"HostIp": "127.0.0.1", "HostPort": "53"}]},
                       "RestartPolicy": {"Name": "on-failure", "MaximumRetryCount": 3}, "Memory": 100 << 20, "NanoCpus": 1500000000,
                       "NetworkMode": "pasta"},
        "Mounts": [{"Type": "volume", "Name": "data", "Source": "/x/data/_data", "Destination": "/d", "RW": False},
                   {"Type": "bind", "Source": "/home/me/my site", "Destination": "/s", "RW": True}],
        "Config": {"Hostname": "d169dc3e0206", "Env": ["PATH=/bin", "V=1", "A=b c", "HOME=/root", "container=podman"], "Image": "docker.io/library/nginx:alpine",
                   "Cmd": ["serve", "-g", "daemon off;"], "Entrypoint": ["/start.sh"], "WorkingDir": "/", "Labels": {"x": "y"}}}


def test_run_command_leaves_out_what_the_image_says():
    said = details.run_command(INFO, IMAGE)
    assert said == ("docker run -d --name web -p 127.0.0.1:53:53/udp -p 8080:80 -e 'A=b c' -v data:/d:ro -v '/home/me/my site:/s' "
                    "--memory 100m --cpus 1.5 --restart on-failure:3 nginx:alpine")
    other = dict(INFO, Config=dict(INFO["Config"], Entrypoint=["/bin/sh"], Cmd=["-c", "echo 'hi'"], Tty=True, OpenStdin=True))
    said = details.run_command(other, IMAGE)
    assert " -it " in said and said.endswith("--entrypoint /bin/sh nginx:alpine -c 'echo '\"'\"'hi'\"'\"''"), said
    assert "--cpus" not in details.run_command(dict(INFO, HostConfig={"NanoCpus": 8000000000}), IMAGE, cpus_here=8)


def test_inspect_groups_say_only_what_there_is():
    groups = dict(details.inspect_groups(INFO))
    general = dict(groups["General"])
    assert general["Name"] == "web" and general["Exit code"] == "3" and "Started" not in general
    assert dict(groups["Ports"]) == {"80/tcp": "Not opened on this computer"} or dict(groups["Ports"])["80/tcp"] == "0.0.0.0:8080"
    assert dict(groups["Limits"])["Memory"] == "100 MB"
    assert "Health" not in groups
    assert details.inspect_groups({}) == [("What it runs", [("Starts again", "Never")]),
                                          ("Limits", [("Memory", "No limit"), ("Processors", "No limit")])]


def test_layers_without_the_shell_around_them():
    rows = details.layer_rows([{"CreatedBy": "/bin/sh -c #(nop)  CMD [\"sh\"]", "Size": 0},
                               {"CreatedBy": "RUN /bin/sh -c apk   add curl # buildkit", "Size": 5},
                               {"CreatedBy": "|1 A=b /bin/sh -c make", "Size": 1}, {}])
    assert [r["words"] for r in rows] == ['CMD ["sh"]', "RUN apk add curl", "RUN make", "(not said)"]
    assert [r["empty"] for r in rows] == [True, False, False, True]


def event(action, name="web", at=1, kind="container", **more):
    return {"Type": kind, "Action": action, "time": at, "Actor": {"ID": name * 4, "Attributes": dict(more, name=name)}}


def test_activity_tells_a_crash_loop_once():
    events = [event("create")] + [event(a, at=n, containerExitCode="1") for n in range(5) for a in ("start", "died")]
    said = details.activity(events)
    assert [a["words"] for a in said] == ["web stopped (exit code 1)", "web started", "web was made"]
    assert said[0]["times"] == 5 and said[0]["look"] == "bad"
    assert details.activity([event("die", exitCode="137")])[0]["words"] == "web stopped"
    assert details.activity([event("build", " ", kind="image")])[0]["words"] == "An image was built"
    assert details.activity([event("exec_died"), event("cleanup")]) == []


def test_attention():
    def row(state, **api):
        return containers.container_row(dict({"Id": "web" * 4, "Names": ["/web"], "State": state}, **api))
    dies = [event("die") for _ in range(4)]
    assert details.attention([row("running", StartedAt=5)], dies, now=9000) == []       # it has run for long since
    assert details.attention([row("running", StartedAt=8900)], dies, now=9000)[0][1].startswith("Stopped and started again 4 times")
    assert details.attention([row("exited", ExitCode=3)], [])[0][1] == "Stopped with exit code 3"
    assert details.attention([row("exited", ExitCode=0), row("exited", ExitCode=137), row("running")], []) == []
    assert details.attention([row("running", Status="Up 2 minutes (unhealthy)")], [])[0][1] == "Its health check fails"


def test_examples_fill_the_run_form():
    for e in details.EXAMPLES:
        containers.parse_ref(e["image"])
        assert containers.valid_name(e["name"])
        for port in e["ports"]:
            containers.parse_port(port)
        for volume in e["volumes"]:
            containers.parse_volume(volume)
        for pair in e.get("env", ()):
            containers.parse_env(pair)


def test_many_of_one_kind_are_one_line():
    def event(n, action="remove", kind="container"):
        return {"Type": kind, "Action": action, "time": 1000 + n, "Actor": {"ID": "id%d" % n, "Attributes": {"name": "box%d" % n}}}
    said = details.activity([event(n) for n in range(7)] + [event(8, "start"), event(9, "start")], 30)
    lines = [a["words"] for a in details.joined(said)]
    assert lines[:2] == ["box9 " + said[0]["words"].split(" ", 1)[1], "box8 " + said[1]["words"].split(" ", 1)[1]]
    assert lines[2:] == ["7 containers were deleted"]
    assert [a["words"] for a in details.joined(details.activity([event(n) for n in range(90)], None))] == ["90 containers were deleted"]
    assert details.joined([]) == []
    volumes = details.joined(details.activity([event(n, "create", "volume") for n in range(3)], 30))
    assert [a["words"] for a in volumes] == ["3 volumes were made"]


def test_a_pattern_from_the_keyboard():
    import time
    import pytest
    from kitemachines import util
    find = util.Pattern("err(or)?|wärn").found
    for line, words in (("an Error, WÄRN err", ["Error", "WÄRN", "err"]), ("ü€𝄞 Error, WÄRN", ["Error", "WÄRN"]),
                        ("plain ERROR", ["ERROR"]), ("", []), ("nothing", []), ("errerr", ["err", "err"])):
        assert [line[a:b] for a, b in find(line)] == words
    assert util.Pattern("^a").found("aaa") == [(0, 1)]
    with pytest.raises(ValueError, match="Not a pattern"):
        util.Pattern("(")
    assert util.Pattern("x*").found("abc") == []
    begun = time.monotonic()                    # one that takes for ever: it gives up
    util.Pattern("(a+)+$").found("a" * 3000 + "!")
    assert time.monotonic() - begun < 5
