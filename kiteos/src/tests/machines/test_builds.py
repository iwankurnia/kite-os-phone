"""kitemachines.builds: finding the files, the command, the record of a build that ends well, badly or is
stopped, and what the logs of the three builders say."""
import os
import time

from kitemachines import builds, engine

PODMAN = """[1/2] STEP 1/4: FROM alpine AS one
[1/2] STEP 2/4: RUN echo hello
--> Using cache b572c10cb5bf7863e5ecfee951e491244e7fcd3d3eaf74cc1cccead650648d8d
[2/2] STEP 1/3: FROM alpine
[2/2] STEP 3/3: CMD ["cat"]
Successfully tagged localhost/site:1
""" + "d" * 64 + "\n"
BUILDKIT = """#1 [internal] load build definition from Dockerfile
#5 [2/3] RUN echo x
#5 CACHED
#6 [3/3] RUN false
#6 ERROR: process "/bin/sh -c false" did not complete successfully: exit code: 1
"""


def test_summary_of_each_builder():
    assert builds.summary(PODMAN) == {"steps": 5, "of": 7, "cached": 1, "image": "d" * 64, "error": ""}
    said = builds.summary(BUILDKIT)
    assert (said["steps"], said["of"], said["cached"], said["image"]) == (3, 3, 1, "")
    old = builds.summary("Step 1/2 : FROM a\n ---> Using cache\nStep 2/2 : RUN x\nSuccessfully built 5dcc6667627f\n")
    assert (old["steps"], old["of"], old["cached"], old["image"]) == (2, 2, 1, "5dcc6667627f")
    assert builds.summary("Error: no such file") == {"steps": 0, "of": 0, "cached": 0, "image": "", "error": "Error: no such file"}


def test_files_and_command(tmp):
    for name in ("web.Dockerfile", "Dockerfile", "Dockerfile.dev", "x.txt", "Dockerfile.dockerignore"):
        open(os.path.join(tmp, name), "w").close()
    assert builds.find_files(tmp) == ["Dockerfile", "Dockerfile.dev", "web.Dockerfile"]
    assert builds.find_files(os.path.join(tmp, "nothing")) == []
    client = engine.Client("docker", "/x.sock")
    said = builds.argv(client, {"folder": tmp, "file": "Dockerfile", "tag": "a:1", "args": ["A=b c"], "target": "one", "fresh": True})
    assert said == ["docker", "build", "-f", tmp + "/Dockerfile", "-t", "a:1", "--build-arg", "A=b c", "--target", "one", "--no-cache", tmp]


def wait_for(ident, *states):
    for _ in range(100):
        record = next(r for r in builds.records() if r["id"] == ident)
        if record["state"] in states:
            return record
        time.sleep(0.05)
    raise AssertionError(record)


def test_records_of_builds_that_end_well_badly_and_early(tmp):
    client = engine.Client("docker", "/x.sock")
    wanted = {"folder": tmp, "file": "Dockerfile", "tag": "a:1"}
    good = builds.start(client, wanted, command=["sh", "-c", "echo 'Step 1/1 : FROM a'; echo oops >&2"])
    good.process.wait()
    record = wait_for(good.id, "done")
    assert record["code"] == 0 and record["ended"] >= int(record["started"])
    text, offset = builds.read_log(good.id)
    assert "oops" in text and builds.read_log(good.id, offset) == ("", offset)
    bad = builds.start(client, wanted, command=["sh", "-c", "exit 3"])
    bad.process.wait()
    assert wait_for(bad.id, "failed")["code"] == 3
    slow = builds.start(client, wanted, command=["sleep", "60"])
    assert wait_for(slow.id, "running")["pid"] == slow.process.pid
    slow.stop()
    slow.process.wait()
    assert wait_for(slow.id, "stopped")
    for build in (good, bad, slow):
        builds.forget(build.id)
    assert builds.records() == []
