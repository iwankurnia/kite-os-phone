"""Images built here, and the record of each build (no GTK).

The engine keeps no history of builds: Machines keeps its own, for the builds started in it, as two files in
~/.local/state/kite/machines/builds: ID.json (what was asked) and ID.log (what it said). The build is a
process of its own that writes both, so it goes on when the window is closed, and its end is on record.

    find_files(folder) -> [names]                    Dockerfile, Containerfile, *.Dockerfile …
    argv(client, record) -> [str]                    the command
    start(client, record) -> Build                   runs it; Build has .id, .pid, .stop()
    records(now=None) -> [record]                    the newest first; "state": running, done, failed, stopped
    read_log(ident, offset=0) -> (text, offset)
    summary(text) -> {"steps", "of", "cached", "image", "error"}      from the log
    forget(ident)                                    delete the record

A record: {"id", "tag", "folder", "file", "args" ["A=b"], "target", "fresh" (no cache), "pull", "started",
"ended", "code", "engine", "pid", "state"}.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import time

KEEP = 50                       # records; older ones go
LOG_SHOWN = 4 << 20             # bytes of a log read at once
NAMES = re.compile(r"^((docker|container)file([._-].+)?|.+\.(docker|container)file)$", re.IGNORECASE)


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "kite", "machines", "builds")


def find_files(path):
    """The build files in PATH, the usual name first."""
    try:
        names = [n for n in os.listdir(path) if NAMES.match(n) and not n.endswith(".dockerignore") and os.path.isfile(os.path.join(path, n))]
    except OSError:
        return []
    return sorted(names, key=lambda n: (n.lower() not in ("dockerfile", "containerfile"), n.lower()))


def argv(client, record):
    # (Podman through the window's own socket, as the terminal does)
    out = ["podman", "--url", client.host_uri, "build", "--layers"] if client.cli() == "podman" else ["docker", "build"]
    out += ["-f", os.path.join(record["folder"], record["file"])]
    if record.get("tag"):
        out += ["-t", record["tag"]]
    for pair in record.get("args") or ():
        out += ["--build-arg", pair]
    if record.get("target"):
        out += ["--target", record["target"]]
    if record.get("fresh"):
        out.append("--no-cache")
    if record.get("pull"):
        out.append("--pull")
    return out + [record["folder"]]


def _path(ident, ending):
    if not re.match(r"^[0-9a-z-]+$", ident):
        raise ValueError(ident)
    return os.path.join(folder(), ident + ending)


def _write(record):
    path = _path(record["id"], ".json")
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1)
    os.replace(path + ".tmp", path)


class Build:
    def __init__(self, record, process):
        self.id, self.process = record["id"], process

    def stop(self):
        stop(self.process.pid)

    def running(self):
        return self.process.poll() is None


def _started_at(pid):
    """When process PID began, in the kernel's ticks: a number that is used again is another process."""
    try:
        with open("/proc/%d/stat" % pid, encoding="ascii", errors="replace") as f:
            return int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return 0


def stop(pid):
    try:
        os.killpg(pid, signal.SIGTERM)
    except (OSError, ProcessLookupError):
        pass


def start(client, record, command=None):
    os.makedirs(folder(), mode=0o700, exist_ok=True)
    record = dict(record, id="%d-%d" % (int(time.time()), os.getpid() % 1000), started=time.time(), engine=client.name)
    while os.path.exists(_path(record["id"], ".json")):
        record["id"] += "x"
    _write(record)
    log = _path(record["id"], ".log")
    env = client.cli_env()
    env.update(DOCKER_BUILDKIT=env.get("DOCKER_BUILDKIT", "0" if not shutil.which("docker-buildx") else "1"), NO_COLOR="1", BUILDKIT_PROGRESS="plain")
    script = '"$@" >"$0" 2>&1; code=$?; echo "$code $(date +%s)" >"$0.end.tmp" && mv "$0.end.tmp" "${0%.log}.end"'
    process = subprocess.Popen(["sh", "-c", script, log] + (command or argv(client, record)), env=env, start_new_session=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               cwd=record["folder"] if os.path.isdir(record["folder"]) else None)
    record.update(pid=process.pid, ticks=_started_at(process.pid))
    _write(record)
    tidy()
    return Build(record, process)


def _state(record):
    try:
        with open(_path(record["id"], ".end"), encoding="ascii") as f:
            code, ended = f.read().split()
        record.update(code=int(code), ended=float(ended))
        record["state"] = "done" if code == "0" else "failed"
    except (OSError, ValueError):
        pid = record.get("pid") or 0
        alive = pid and _started_at(pid) == record.get("ticks") and record.get("ticks")
        record["state"] = "running" if alive else "stopped"
    return record


def records():
    out = []
    try:
        names = os.listdir(folder())
    except OSError:
        return out
    for name in names:
        if name.endswith(".json"):
            try:
                with open(os.path.join(folder(), name), encoding="utf-8") as f:
                    record = json.load(f)
                if isinstance(record, dict) and record.get("id") and record.get("started"):
                    out.append(_state(record))
            except (OSError, ValueError):
                continue
    return sorted(out, key=lambda r: -r["started"])


def tidy():
    for record in records()[KEEP:]:
        if record["state"] != "running":
            forget(record["id"])


def forget(ident):
    for ending in (".json", ".log", ".end"):
        try:
            os.unlink(_path(ident, ending))
        except OSError:
            pass


def read_log(ident, offset=0):
    """What the log says after OFFSET (bytes), and the offset to go on from; a very long one from near its end."""
    try:
        with open(_path(ident, ".log"), "rb") as f:
            size = os.fstat(f.fileno()).st_size
            f.seek(max(offset, size - LOG_SHOWN))
            data = f.read()
    except OSError:
        return "", offset
    cut = data.rfind(b"\n") + 1 if offset or data else 0
    data = data[:cut] if cut else data          # whole lines only, so no letter is cut in two
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", data.decode("utf-8", "replace")), max(offset, size - LOG_SHOWN, 0) + len(data)


_STEP = re.compile(r"^(?:\[(\d+)/\d+\] )?(?:STEP|Step) (\d+)/(\d+) ?:|^#\d+ \[(?:(\S+) +)??(\d+)/(\d+)\]", re.MULTILINE)


def summary(text):
    """How far a build is, from its words (Podman's, Docker's older ones, BuildKit's): steps done
    or begun, of how many in the stages that have begun."""
    stages = {}
    for match in _STEP.finditer(text):
        g = match.groups()
        stage, step, of = (g[0], g[1], g[2]) if g[2] else (g[3], g[4], g[5])
        done, _of = stages.get(stage, (0, 0))
        stages[stage] = (max(done, int(step)), int(of))
    step, of = sum(s[0] for s in stages.values()), sum(s[1] for s in stages.values())
    cached = len(re.findall(r"^\s*-+> Using cache|^#\d+ CACHED", text, re.MULTILINE))
    image = re.findall(r"^([0-9a-f]{64})$|^Successfully built ([0-9a-f]{12,64})|writing image sha256:([0-9a-f]{64})", text, re.MULTILINE)
    error = [line.strip() for line in text.splitlines() if re.match(r"\s*(error|ERROR)\b", line, re.IGNORECASE)]
    return {"steps": step, "of": of, "cached": cached, "image": next((g for g in image[-1] if g), "") if image else "",
            "error": error[-1][:500] if error else ""}
