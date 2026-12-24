"""The docker CLI's context written by Machines (kitemachines.dockerctx)."""
import hashlib
import json
import os

from kitemachines import dockerctx


def _fresh(tmp):
    os.environ["DOCKER_CONFIG"] = os.path.join(tmp, ".docker")
    os.environ.pop("DOCKER_HOST", None)
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["KITE_MACHINES_IGNORE_DOCKER_SOCK"] = "1"


def test_first_run_points_the_cli_at_podman(tmp):
    _fresh(tmp)
    assert dockerctx.current() == "default"
    assert dockerctx.first_run("podman") == "set"
    assert dockerctx.current() == "kite-podman"
    digest = hashlib.sha256(b"kite-podman").hexdigest()
    with open(os.path.join(tmp, ".docker", "contexts", "meta", digest, "meta.json")) as f:
        meta = json.load(f)
    assert meta["Name"] == "kite-podman"
    host = meta["Endpoints"]["docker"]["Host"]
    assert host.startswith("unix://") and host.endswith("/podman/podman.sock"), host


def test_a_context_of_their_own_is_kept(tmp):
    _fresh(tmp)
    os.makedirs(os.path.join(tmp, ".docker"))
    with open(os.path.join(tmp, ".docker", "config.json"), "w") as f:
        json.dump({"currentContext": "work-remote", "auths": {"ghcr.io": {}}}, f)
    assert dockerctx.first_run("podman") == "kept"
    assert dockerctx.current() == "work-remote"
    assert not dockerctx.switch("docker")
    assert dockerctx.current() == "work-remote"


def test_other_settings_survive_and_switch_follows(tmp):
    _fresh(tmp)
    os.makedirs(os.path.join(tmp, ".docker"))
    with open(os.path.join(tmp, ".docker", "config.json"), "w") as f:
        json.dump({"auths": {"docker.io": {"auth": "x"}}}, f)
    dockerctx.first_run("podman")
    assert dockerctx.switch("docker")
    with open(os.path.join(tmp, ".docker", "config.json")) as f:
        config = json.load(f)
    assert config["currentContext"] == "kite-docker" and config["auths"] == {"docker.io": {"auth": "x"}}
    dockerctx.use("default")
    assert dockerctx.current() == "default"


def test_environment_wins(tmp):
    _fresh(tmp)
    os.environ["DOCKER_HOST"] = "tcp://example:2375"
    try:
        assert dockerctx.first_run("podman") == "env"
        assert dockerctx.current() == "default"
    finally:
        os.environ.pop("DOCKER_HOST", None)


def test_config_stays_private_and_an_unreadable_one_is_never_rewritten(tmp):
    """config.json holds registry logins (review 2026-12-21): written 0600,
    and a file that is not JSON is left exactly as it was."""
    import stat
    _fresh(tmp)
    dockerctx.first_run("podman")
    path = os.path.join(tmp, ".docker", "config.json")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    with open(path, "w") as f:
        f.write('{"auths": {"docker.io": {"auth": "x"}}, broken')
    try:
        dockerctx.use("kite-podman")
        raise AssertionError("an unreadable config.json was rewritten")
    except dockerctx.Unreadable:
        pass
    with open(path) as f:
        assert f.read().endswith("broken")