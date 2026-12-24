"""Compose projects: which program runs them and with what arguments (no GTK).

Docker Compose v2 (`docker-compose`, Debian's Go build) is used first: it
reads every compose.yaml people write; podman-compose is the fallback. Both
are pointed at the engine the window uses (DOCKER_HOST at its socket).

    program() -> Program or None        what is installed
    is_compose_file(path)                compose.y*ml, docker-compose.y*ml (and -override)
    project_argv(prog, project, action) the argv for a project the engine knows
                                         (project: a containers.group_rows group)
    file_argv(prog, path, action)       the argv for a compose file (Open a compose file)
    cwd_for(project_or_path)            the folder to run it in
    env(client)                         the environment (client.cli_env() + no colours)
    ACTIONS                             "up", "down", "stop", "start", "restart", "pull", "logs"

Program: .kind ("docker-compose" or "podman-compose"), .argv0 (a list:
["docker-compose"], or ["/usr/libexec/docker/cli-plugins/docker-compose"],
or ["podman-compose"]), .title ("Docker Compose").
"""
import os
import re
import shutil

PLUGIN_DIRS = ("/usr/libexec/docker/cli-plugins", "/usr/lib/docker/cli-plugins",
               "/usr/local/lib/docker/cli-plugins")
ACTIONS = ("up", "down", "stop", "start", "restart", "pull", "logs")
_FILE = re.compile(r"^(docker-)?compose(\.[A-Za-z0-9_-]+)?\.ya?ml$")


class Program:
    def __init__(self, kind, argv0):
        self.kind = kind
        self.argv0 = list(argv0)
        self.title = "Docker Compose" if kind == "docker-compose" else "podman-compose"

    def __repr__(self):
        return "<compose.Program %s %s>" % (self.kind, self.argv0)


def program(path=None):
    """The compose program to use, or None. PATH: the PATH to search (tests)."""
    found = shutil.which("docker-compose", path=path)
    if found:
        return Program("docker-compose", [found])
    if path is None:
        for folder in PLUGIN_DIRS + (os.path.expanduser("~/.docker/cli-plugins"),):
            plugin = os.path.join(folder, "docker-compose")
            if os.access(plugin, os.X_OK):
                return Program("docker-compose", [plugin])
    found = shutil.which("podman-compose", path=path)
    if found:
        return Program("podman-compose", [found])
    return None


def is_compose_file(path):
    return bool(_FILE.match(os.path.basename(path or "")))


def _globals(prog):
    if prog.kind == "docker-compose":
        # plain lines for the output pane: no colours, no cursor movement
        return ["--ansi", "never", "--progress", "plain"]
    return []


def _action_args(prog, action):
    if action not in ACTIONS:
        raise ValueError("Unknown compose action %r" % action)
    if action == "up":
        return ["up", "-d"] + (["--remove-orphans"] if prog.kind == "docker-compose" else [])
    if action == "logs":
        return ["logs", "--no-color", "--tail", "200"]
    return [action]


def project_argv(prog, project, action):
    """PROJECT: {"project": name, "working_dir": ..., "config_files": [...]}
    (a group from containers.group_rows). The files the project was started
    from are named with -f when they are still there; else compose finds
    compose.yaml in the working folder itself."""
    argv = list(prog.argv0) + _globals(prog)
    name = project.get("project")
    if name:
        argv += ["-p", name]
    for f in project.get("config_files") or []:
        if os.path.isabs(f) or project.get("working_dir"):
            path = f if os.path.isabs(f) else os.path.join(project.get("working_dir") or "", f)
            if os.path.exists(path):
                argv += ["-f", path]
    return argv + _action_args(prog, action)


def file_argv(prog, path, action="up"):
    return list(prog.argv0) + _globals(prog) + ["-f", os.path.abspath(path)] + _action_args(prog, action)


def cwd_for(project_or_path):
    if isinstance(project_or_path, dict):
        folder = project_or_path.get("working_dir")
        if folder and os.path.isdir(folder):
            return folder
        for f in project_or_path.get("config_files") or []:
            if os.path.isabs(f) and os.path.isdir(os.path.dirname(f)):
                return os.path.dirname(f)
        return os.path.expanduser("~")
    return os.path.dirname(os.path.abspath(project_or_path))


def can_run(project):
    """Up, pull and logs need the project's files; stop, start, restart and
    down only its name (compose finds the containers by their labels)."""
    for f in project.get("config_files") or []:
        path = f if os.path.isabs(f) else os.path.join(project.get("working_dir") or "", f)
        if os.path.exists(path):
            return True
    folder = project.get("working_dir")
    if folder and os.path.isdir(folder):
        return any(is_compose_file(n) for n in os.listdir(folder))
    return False


def env(client=None):
    base = client.cli_env() if client is not None else dict(os.environ)
    base["NO_COLOR"] = "1"
    base["COMPOSE_ANSI"] = "never"
    base["COMPOSE_MENU"] = "false"
    base["PYTHONUNBUFFERED"] = "1"            # podman-compose's lines as they come
    return base
