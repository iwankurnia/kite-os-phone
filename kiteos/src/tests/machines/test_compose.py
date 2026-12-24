"""kitemachines.compose: finding the program, the argv for a project and a
file, and the environment pointed at the engine's socket."""
import os

from kitemachines import compose, engine


def tool(folder, name):
    path = os.path.join(folder, name)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(path, 0o755)
    return path


def test_program_order(tmp):
    bin_dir = os.path.join(tmp, "bin")
    os.makedirs(bin_dir)
    assert compose.program(path=bin_dir) is None
    pc = tool(bin_dir, "podman-compose")
    prog = compose.program(path=bin_dir)
    assert prog.kind == "podman-compose" and prog.argv0 == [pc]
    dc = tool(bin_dir, "docker-compose")
    prog = compose.program(path=bin_dir)
    assert prog.kind == "docker-compose" and prog.argv0 == [dc] and prog.title == "Docker Compose"


def test_compose_file_names():
    for good in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.override.yaml",
                 "/x/compose.dev.yaml"):
        assert compose.is_compose_file(good), good
    for bad in ("compose.json", "my-compose.yaml", "Dockerfile", ""):
        assert not compose.is_compose_file(bad), bad


def test_project_argv(tmp):
    work = os.path.join(tmp, "shop")
    os.makedirs(work)
    yaml = os.path.join(work, "compose.yaml")
    open(yaml, "w").close()
    project = {"project": "shop", "working_dir": work, "config_files": [yaml, os.path.join(work, "gone.yaml")]}
    dc = compose.Program("docker-compose", ["/usr/bin/docker-compose"])
    argv = compose.project_argv(dc, project, "up")
    assert argv == ["/usr/bin/docker-compose", "--ansi", "never", "--progress", "plain", "-p", "shop",
                    "-f", yaml, "up", "-d", "--remove-orphans"]
    pc = compose.Program("podman-compose", ["podman-compose"])
    assert compose.project_argv(pc, project, "down") == ["podman-compose", "-p", "shop", "-f", yaml, "down"]
    assert compose.project_argv(pc, project, "logs")[-4:] == ["logs", "--no-color", "--tail", "200"]
    assert compose.cwd_for(project) == work
    assert compose.can_run(project)
    assert not compose.can_run({"project": "x", "working_dir": os.path.join(tmp, "none"), "config_files": []})
    try:
        compose.project_argv(dc, project, "explode")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown action accepted")


def test_file_argv_and_env(tmp):
    path = os.path.join(tmp, "app", "docker-compose.yml")
    dc = compose.Program("docker-compose", ["docker-compose"])
    assert compose.file_argv(dc, path) == ["docker-compose", "--ansi", "never", "--progress", "plain",
                                           "-f", path, "up", "-d", "--remove-orphans"]
    assert compose.cwd_for(path) == os.path.join(tmp, "app")
    client = engine.Client("podman", os.path.join(tmp, "p.sock"))
    env = compose.env(client)
    assert env["DOCKER_HOST"] == "unix://" + os.path.join(tmp, "p.sock")
    assert env["NO_COLOR"] == "1" and "DOCKER_CONTEXT" not in env
