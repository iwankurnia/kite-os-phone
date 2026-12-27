"""KiteOS Notes: keeping the notes folder in git.

The person chooses a notes folder. When that folder is inside a git
repository, Notes commits every save (only the notebook folders it saved,
never anything else in the repository) and pushes in groups: the push waits
PUSH_DELAY seconds after the last save, and always happens when a notebook
or the app closes. Pages edited on two computers are merged item by item by
kite-notes-merge, which git runs through settings given on the command line
(-c ...): the person's settings and files are left alone. Only these
are ever written into the repository's .git folder: the upstream branch,
when Notes pushes a branch that tracks nothing yet (`git push -u`), and
three small files of its own (kite-notes.lock, kite-notes-files.lock, and
kite-notes-work while it works, see Git._after_a_cut). Notes never pushes the person's own
commits outside the notes folder, never runs hooks or signs commits (they
would prompt or hang), and waits while a merge, rebase, cherry-pick, revert
or bisect of the person's own is in progress. Notes uses the git credentials the computer already has (SSH keys,
gh, a credential store) and never asks for a password: a sign-in that fails
is reported, not prompted for.

When the folder is not in a git repository nothing about git happens: the
notes are "Saved on this computer".

Battery: no polling and no timers, apart from the one push delay after a
save. Git runs only when something was saved, a notebook was opened or
closed, or the person asked to sync.

Two layers:
    Git      the synchronous core: every method runs git and returns a dict,
             never raises for a git failure (tests drive it directly).
    Syncer   the GLib wrapper for the app: one worker thread runs the core's
             operations strictly in order and reports on the main thread.

Command line (the app uses "push" when it closes, so the window can go at
once while the push finishes):
    python3 -m kitenotes.sync push|pull|status FOLDER [-m MESSAGE] [PATH...]
"""
import collections
import contextlib
import fcntl
import glob
import json
import os
import pwd
import re
import shlex
import signal
import socket
import subprocess
import sys
import threading
import time

from kitenotes import model

PUSH_DELAY = 30                     # seconds after the last save
LOCAL_TIMEOUT = 20                  # seconds for a git command on this computer
NETWORK_TIMEOUT = 60                # seconds for one that talks to the server
LOCK_WAIT = 20                      # seconds the command line waits for another git command

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.dirname(HERE)         # /usr/lib/kite/notes (holds kitenotes/)
MERGE_DRIVER = os.path.join(LIB, "kite-notes-merge")


def share_dir():
    return os.environ.get("KITE_NOTES_SHARE") or os.path.normpath(
        os.path.join(HERE, "..", "..", "..", "..", "share", "kite", "notes"))


def attributes_file():
    return os.path.join(share_dir(), "gitattributes")


MESSAGES = {
    "local": "Saved on this computer",
    "idle": "Up to date",
    "committed": "Waiting to push",
    "pulling": "Getting changes\u2026",
    "pushing": "Pushing\u2026",
    "pushed": "Pushed",
    "no-remote": "Saved in git on this computer (no remote)",
}

# On every git command: hooks and commit signing would prompt or hang. And what git writes is on the disk before it has its
# name: without that a power cut leaves empty objects, and a repository nobody can use without a terminal.
SAFE_CONFIG = ("commit.gpgsign=false", "core.hooksPath=/dev/null", "core.fsync=all")
WORK = "kite-notes-work"            # in .git while Notes changes the repository: with what it merges, or empty
# Never committed: model.write_text's temporary files and add_asset's .part.
TEMP_EXCLUDES = (":(exclude,glob)**/.kite-notes-*", ":(exclude,glob)**/*.part")
# The person's own operations in progress (files in .git), and what to call them.
BUSY_MARKERS = (("MERGE_HEAD", "a git merge"), ("rebase-merge", "a rebase"), ("rebase-apply", "a rebase"),
                ("CHERRY_PICK_HEAD", "a cherry-pick"), ("REVERT_HEAD", "a revert"), ("BISECT_LOG", "a bisect"))

HOSTS = {"github.com": "GitHub", "gitlab.com": "GitLab", "bitbucket.org": "Bitbucket",
         "codeberg.org": "Codeberg"}


# ------------------------------------------------------------- helpers --
def _git_env():
    """git's environment: English messages (they are read below), and no
    prompt of any kind: no terminal, no askpass window, no SSH questions."""
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    env["GIT_ASKPASS"] = ""             # empty: git skips core.askPass and SSH_ASKPASS too
    env.pop("GIT_DIR", None)
    env.pop("GIT_WORK_TREE", None)
    return env


def _run(args, cwd, env=None, timeout=LOCAL_TIMEOUT, config=()):
    """Run git; (returncode, stdout, stderr). returncode None: it took
    longer than timeout and was stopped (with anything it started, such as
    ssh); -1: git could not be run at all."""
    cmd = ["git"]
    for item in config:
        cmd += ["-c", item]
    cmd += list(args)
    try:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env or _git_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    except OSError as exc:
        return -1, "", "git could not be run: %s" % exc
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        # politely first (git removes its own lock files on SIGTERM), then for good
        for sig, wait in ((signal.SIGTERM, 2), (signal.SIGKILL, 5)):
            try:
                os.killpg(proc.pid, sig)
            except OSError:
                pass
            try:
                proc.communicate(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                continue
        return None, "", "timed out"
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def repo_root(folder):
    """The top folder of the git repository holding folder, or None (not in a
    repository, the folder is missing, or git is not installed)."""
    if not folder or not os.path.isdir(folder):
        return None
    rc, out, _err = _run(["rev-parse", "--show-toplevel"], cwd=folder)
    if rc != 0 or not out.strip():
        return None
    return out.strip()


def display_remote(url):
    """A remote URL as people read it: "github.com/owner/repo", with any
    user name or token taken out."""
    url = (url or "").strip()
    if not url:
        return ""
    m = re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://(.*)$", url)
    if m and not url.startswith("file://"):
        rest = m.group(1)
        host, _, path = rest.partition("/")
        host = host.rpartition("@")[2]              # user:token@ goes
        host = re.sub(r":\d*$", "", host)            # so does a port
        out = host + ("/" + path if path else "")
    elif url.startswith("file://"):
        out = url[len("file://"):]
    else:
        m = re.match(r"^(?:[^@/]+@)?([^:/]+):(?!/)(.*)$", url)     # scp form: git@host:owner/repo
        out = "%s/%s" % (m.group(1), m.group(2)) if m else url
    out = out.rstrip("/")
    if out.endswith(".git"):
        out = out[:-4]
    return out


def _host_name(display):
    host = display.split("/", 1)[0].lower()
    return HOSTS.get(host, "The server")


def explain(action, stderr, remote=""):
    """git's error text as one short line for people. action: "push",
    "pull", "merge" or "commit"."""
    err = stderr or ""
    low = err.lower()
    who = _host_name(remote)
    verb = {"push": "Couldn't push", "pull": "Couldn't get changes", "merge": "Couldn't merge",
            "commit": "Couldn't save to git"}.get(action, "Couldn't sync")
    if err == "timed out":
        if action in ("commit", "merge"):
            return "%s: git took too long" % verb
        return "Couldn't reach the server in time, will try again later"
    if err.startswith("git could not be run"):
        return "%s: git is not installed" % verb
    if "host key verification failed" in low:
        return "%s: the server's SSH key is not known yet (connect once in a terminal)" % verb
    auth = ("permission denied (publickey", "authentication failed", "could not read username",
            "could not read password", "terminal prompts disabled", "invalid username or password",
            "http basic: access denied", "the requested url returned error: 403",
            "the requested url returned error: 401", "permission to ", "access denied",
            "invalid credentials", "bad credentials")
    if any(s in low for s in auth):
        return "%s: %s refused the sign-in (check your git credentials)" % (verb, who)
    if "repository not found" in low or ("not found" in low and "remote:" in low):
        return "%s: %s can't find the repository, or it needs a sign-in" % (verb, who)
    network = ("could not resolve host", "connection refused", "connection timed out", "network is unreachable",
               "failed to connect", "could not connect", "unable to access", "connection reset",
               "does not appear to be a git repository", "could not read from remote repository",
               "operation timed out", "no route to host", "temporary failure in name resolution",
               "early eof", "the remote end hung up")
    if any(s in low for s in network):
        return "Couldn't reach the server, will try again later"
    if "index.lock" in low:
        return "%s: another git program is busy in this folder" % verb
    if "would be overwritten by merge" in low:
        files = re.findall(r"^\t(.+)$", err, re.M)
        what = ", ".join(files[:3]) if files else "some files"
        return "%s: %s has changes not committed in git" % (verb, what)
    first = next((ln.strip() for ln in err.splitlines()
                  if ln.strip() and not ln.lower().startswith(("hint:", "warning:"))), "")
    first = re.sub(r"^(fatal|error):\s*", "", first)
    return "%s: %s" % (verb, first[:160]) if first else verb


def _notes_kind(path):
    """"notebook" or "page" for a repository path shaped like one of ours
    (the merge attributes' patterns), None otherwise."""
    parts = path.split("/")
    if parts[-1] == "notebook.json":
        return "notebook"
    if len(parts) >= 2 and parts[-2] == "pages" and parts[-1].endswith(".json"):
        return "page"
    return None


def _identity():
    """(name, email) for commits when the repository has none: the account's
    real name (or login) and login@hostname. Given with -c, never saved."""
    try:
        entry = pwd.getpwuid(os.getuid())
        login = entry.pw_name
        name = (entry.pw_gecos or "").split(",")[0].strip() or login
    except KeyError:
        login = os.environ.get("USER") or "kite"
        name = login
    host = socket.gethostname() or "localhost"
    return name, "%s@%s" % (login, host)


class Files:
    """Whose turn it is with the files of the notes: git's while it merges, or
    the window's while a file it has written gets its name. Git looks whether
    a file is as it was committed, runs the merge driver for a moment, and then
    puts the merge in its place, whatever was saved there meanwhile: that was
    gone, and at the next save it counted as deleted by the other computer. An
    flock on .git/kite-notes-files.lock, as the push process left behind by a
    closed window merges, too; and for the threads of this one."""

    def __init__(self, gitdir):
        self.path = os.path.join(gitdir, "kite-notes-files.lock") if gitdir else None
        self.turn, self.depth, self.fd = threading.RLock(), 0, None

    def __enter__(self):
        self.turn.acquire()
        self.depth += 1
        if self.depth == 1 and self.path:
            try:
                self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
                fcntl.flock(self.fd, fcntl.LOCK_EX)
            except OSError:
                pass                    # (a full disk: at least among our own threads)
        return self

    def __exit__(self, *_why):
        self.depth -= 1
        if self.depth == 0 and self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.turn.release()


# ------------------------------------------------------------- the core --
class Git:
    """Git for one notes folder, synchronous. Every method returns a dict
    with at least "ok" and "error"; the state for the side column is in
    status(). on_changed, when set, is called with the files a merge
    brought in as soon as the merge is done (before a push is tried again)."""

    def __init__(self, folder):
        self.folder = os.path.abspath(os.path.expanduser(folder))
        self.root = repo_root(self.folder)
        self.env = _git_env()
        self.when = None                # time.time() of the last good push or pull
        self.error = None
        self.on_changed = None
        self.state = "local" if self.root is None else "idle"
        self.gitdir = ""
        if self.root:
            self.gitdir = self._out(["rev-parse", "--absolute-git-dir"])
            ssh = self._out(["config", "--get", "core.sshCommand"])
            if not ssh and "GIT_SSH_COMMAND" not in os.environ and "GIT_SSH" not in os.environ:
                self.env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes -o ConnectTimeout=15"
        self.files = Files(self.gitdir)
        self.working = False

    # -- running git --
    def _git(self, args, timeout=LOCAL_TIMEOUT, config=()):
        """Run git in the repository, hooks and signing off (they prompt or
        hang; Notes' commits are its own). After a command that had to be
        stopped, an index.lock it left behind is removed, never one that was
        there before it started."""
        lock = os.path.join(self.gitdir, "index.lock") if self.gitdir else None
        lock_before = bool(lock) and os.path.exists(lock)
        rc, out, err = _run(args, cwd=self.root, env=self.env, timeout=timeout,
                            config=list(SAFE_CONFIG) + list(config))
        if rc is None and lock and not lock_before and os.path.exists(lock):
            try:
                os.unlink(lock)
            except OSError:
                pass
        return rc, out, err

    def _out(self, args):
        rc, out, _err = self._git(args)
        return out.strip() if rc == 0 else ""

    def _merge_config(self):
        python = sys.executable or "python3"
        return ["merge.kite-notes.name=KiteOS Notes",
                "merge.kite-notes.driver=%s %s %%O %%A %%B %%P" % (shlex.quote(python), shlex.quote(MERGE_DRIVER)),
                "core.attributesFile=" + attributes_file()]

    def _identity_config(self):
        conf = []
        name, email = _identity()
        if not self._out(["config", "--get", "user.name"]):
            conf.append("user.name=" + name)
        if not self._out(["config", "--get", "user.email"]):
            conf.append("user.email=" + email)
        return conf

    # -- facts --
    @property
    def is_repo(self):
        return self.root is not None

    def branch(self):
        return self._out(["symbolic-ref", "--short", "-q", "HEAD"])

    def head(self):
        return self._out(["rev-parse", "-q", "--verify", "HEAD^{commit}"])

    def remotes(self):
        return self._out(["remote"]).split()

    def upstream(self):
        """(remote, remote branch) the branch tracks, or (None, None)."""
        branch = self.branch()
        if not branch:
            return None, None
        remote = self._out(["config", "--get", "branch.%s.remote" % branch])
        merge = self._out(["config", "--get", "branch.%s.merge" % branch])
        if not remote or remote == "." or not merge.startswith("refs/heads/"):
            return None, None
        return remote, merge[len("refs/heads/"):]

    def _target(self):
        """(remote, remote branch, has upstream) this folder syncs with."""
        remote, rbranch = self.upstream()
        if remote:
            return remote, rbranch, True
        remotes = self.remotes()
        if not remotes:
            return None, None, False
        remote = "origin" if "origin" in remotes else remotes[0] if len(remotes) == 1 else None
        return remote, self.branch() or None, False

    def remote_url(self):
        remote, _b, _u = self._target() if self.root else (None, None, False)
        return self._out(["remote", "get-url", remote]) if remote else ""

    def _tracking_ref(self, remote, rbranch):
        ref = "refs/remotes/%s/%s" % (remote, rbranch)
        return ref if self._out(["rev-parse", "-q", "--verify", ref + "^{commit}"]) else None

    def _unsent(self):
        """Revision arguments for the commits here the server does not have
        yet (as last seen), or None when there is nothing at all."""
        if not self.head():
            return None
        remote, rbranch, _u = self._target()
        ref = self._tracking_ref(remote, rbranch) if remote and rbranch else None
        if ref:
            return ["HEAD", "^" + ref]
        if remote:
            return ["HEAD", "--not", "--remotes=" + remote]
        return ["HEAD"]

    def ahead(self):
        """How many commits here the server does not have yet."""
        revs = self._unsent()
        if revs is None:
            return 0
        out = self._out(["rev-list", "--count"] + revs)
        return int(out) if out.isdigit() else 0

    # -- cut off in the middle --
    @contextlib.contextmanager
    def _at_work(self, merging=""):
        """Says in .git that Notes is changing something there, until it is done."""
        path, outer = os.path.join(self.gitdir, WORK), self.working
        self.working = True
        try:
            if merging or not outer:
                with open(path, "w", encoding="ascii") as f:
                    f.write(merging)
        except OSError:
            pass                        # (a full disk: git will say so)
        try:
            yield
        finally:
            self.working = outer
            if not outer:
                try:
                    os.unlink(path)
                except OSError:
                    pass

    def _somebody_runs_git(self):
        """Does a git of this account work in this repository just now?"""
        root = os.path.realpath(self.root)
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open("/proc/%s/comm" % pid, encoding="utf-8", errors="replace") as f:
                    if re.match(r"git(-.*)?$", f.read().strip()) and (os.readlink("/proc/%s/cwd" % pid) + "/").startswith(root + "/"):
                        return True
            except OSError:
                continue
        return False

    def _after_a_cut(self):
        """Notes was ended in the middle of its git work: by the battery, by a phone whose memory was short, by "Force stop". Git's
        locks then stay for good, and a merge half done: nothing was ever saved to git or sent again, and nobody on a phone has a
        terminal. What Notes itself had begun, and only that, is brought to its end. -> why it has to wait, or None: whoever
        went on would write over what is known of it, and the locks and the merge would stay for good after all."""
        path = os.path.join(self.gitdir, WORK)
        if not self.gitdir or self.working or not os.path.exists(path):
            return None
        end = time.monotonic() + LOCK_WAIT
        while self._somebody_runs_git():        # one that outlived the window: it may still come to its end
            if time.monotonic() > end:
                return "Waiting: another git program is busy in this folder"
            time.sleep(0.2)
        try:
            with open(path, encoding="ascii") as f:
                merging = f.read().strip()
        except (OSError, ValueError):
            merging = ""
        git, refs = glob.escape(self.gitdir), "refs/**/*.lock"
        for lock in glob.glob(git + "/*.lock") + glob.glob(os.path.join(git, refs), recursive=True):
            if not os.path.basename(lock).startswith("kite-notes"):
                try:
                    os.unlink(lock)
                except OSError:
                    pass
        if re.fullmatch("[0-9a-f]{40,64}", merging):
            with self.files:                    # the window may be open and writing already
                self._end_merge(merging)
        try:
            os.unlink(path)
        except OSError:
            pass
        return None

    def _end_merge(self, merging):
        self._half_files(merging)
        try:
            with open(os.path.join(self.gitdir, "MERGE_HEAD"), encoding="ascii") as f:
                ours = f.read().split()[:1] == [merging]
        except (OSError, ValueError):
            ours = False
        if ours and not self._settle_deletions(merging) and (
                self._unmerged() or self._git(["commit", "-q", "--no-verify", "--no-edit"], config=self._identity_config())[0] != 0):
            self._abort_merge(merging)
            if os.path.exists(os.path.join(self.gitdir, "MERGE_HEAD")):
                self._leave_merge()

    def _leave_merge(self):
        """As git's own --abort, which refuses once a file of the merge was written since (somebody has opened Notes and gone
        on): everything saved would then wait for that merge for ever. What was written since stays as it is."""
        def names(*args):
            return set(filter(None, self._git([*args, "-z"])[1].split("\0")))
        merged, since, unsettled = names("diff", "--cached", "--name-only", "HEAD"), names("ls-files", "-m"), set(self._unmerged())
        if self._git(["reset", "-q"])[0] not in (0, 1):
            return
        for name in merged:
            path = os.path.join(self.root, name)
            if name in since and (name not in unsettled or _notes_kind(name) and self._whole(path)):
                continue
            if self._git(["checkout", "-q", "HEAD", "--", name])[0] != 0:       # one that the merge had brought
                try:
                    os.unlink(path)
                except OSError:
                    pass

    @staticmethod
    def _whole(path):
        try:
            model.read_json(path)
        except (OSError, ValueError):
            return False
        return True

    def _half_files(self, merging):
        """Git writes the files of a merge in their place, without waiting for the disk: one may be cut short or empty."""
        folder = self._relpaths([self.folder]) or ["."]
        known = set(self._git(["ls-files", "-z", "--"] + folder)[1].split("\0"))
        theirs = set(self._git(["ls-tree", "-r", "-z", "--name-only", merging])[1].split("\0"))
        found = self._git(["ls-files", "-z", "-m", "-o", "--"] + folder)[1].split("\0")
        for name in dict.fromkeys(filter(None, found)):
            path = os.path.join(self.root, name)
            if _notes_kind(name):
                try:
                    model.read_json(path)       # (whatever is in it: somebody's own file may be called like one of ours)
                    continue                    # whole: the merge's, or what was written since
                except FileNotFoundError:
                    continue                    # deleted
                except ValueError:
                    pass
                except OSError:
                    continue
            elif os.path.basename(os.path.dirname(name)) != "assets" or not os.path.exists(path):
                continue                        # (a picture is named by its contents and never changes)
            if name in known:
                self._git(["checkout", "-q", "--", name])
            elif name in theirs:
                try:
                    os.unlink(path)             # the merge brings it again
                except OSError:
                    pass

    def _on_the_disk(self, paths):
        """What a merge has put in its place: git does not wait for the disk."""
        for path in paths:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
            except OSError:
                continue
            try:
                os.fsync(fd)
            except OSError:
                pass
            finally:
                os.close(fd)

    def busy(self):
        """The person's own git operation in progress here, as a short line,
        or None. Notes waits for it and never touches it."""
        if not self.gitdir:
            return None
        for name, what in BUSY_MARKERS:
            if os.path.exists(os.path.join(self.gitdir, name)):
                return "Waiting: %s is in progress in this repository" % what
        return None

    def status(self):
        remote = display_remote(self.remote_url()) if self.root else ""
        state = self.state
        message = self.error if state == "error" else MESSAGES.get(state, "")
        return {"state": state, "message": message, "when": self.when, "remote": remote,
                "error": self.error if state == "error" else None}

    def _fail(self, message, **extra):
        self.state = "error"
        self.error = message
        out = {"ok": False, "error": message}
        out.update(extra)
        return out

    def _settle(self):
        """The state after a good commit or pull."""
        waiting = self.busy()
        if waiting:
            self.state, self.error = "error", waiting
            return
        self.error = None
        if not self.remotes():
            self.state = "no-remote"
        else:
            self.state = "committed" if self.ahead() else ("pushed" if self.state == "pushed" else "idle")

    # -- commit --
    def _relpaths(self, paths):
        rel = []
        for path in paths or ():
            path = os.path.realpath(os.path.join(self.folder, path))
            r = os.path.relpath(path, os.path.realpath(self.root))
            if r == ".." or r.startswith(".." + os.sep) or os.path.isabs(r):
                continue                                # not in this repository
            if r not in rel:
                rel.append(r)
        return rel

    def commit(self, paths, message):
        """Commit the given notebook folders (or files), and nothing else:
        the person's own changes elsewhere in the repository, staged or not,
        stay as they were, and Notes' temporary files are never committed.
        Nothing changed is not an error."""
        if not self.root:
            return {"ok": True, "committed": False, "error": None}
        waiting = self._after_a_cut() or self.busy()
        if waiting:
            return self._fail(waiting, committed=False)
        with self._at_work():
            return self._commit(paths, message)

    def _commit(self, paths, message):
        rel = self._relpaths(paths)
        if rel:
            rc, tracked, _err = self._git(["ls-files", "-z", "--"] + rel)
            known = set(tracked.split("\0")) if rc == 0 else set()
            rel = [p for p in rel if os.path.lexists(os.path.join(self.root, p))
                   or any(k == p or k.startswith(p.rstrip("/") + "/") for k in known)]
        if not rel:
            return {"ok": True, "committed": False, "error": None}
        spec = ["--"] + rel + list(TEMP_EXCLUDES)
        rc, _out, err = self._git(["add", "-A"] + spec)
        if rc != 0:
            return self._fail(explain("commit", err), committed=False)
        rc, _out, err = self._git(["diff", "--cached", "--quiet"] + spec)
        if rc == 0:
            return {"ok": True, "committed": False, "error": None}
        rc, _out, err = self._git(["commit", "-q", "--no-verify", "--no-edit", "-m", message or "Notes"] + spec,
                                  config=self._identity_config())
        if rc != 0:
            return self._fail(explain("commit", err), committed=False)
        self.state = "committed" if self.remotes() else "no-remote"
        self.error = None
        return {"ok": True, "committed": True, "error": None}

    # -- pull --
    def _abort_merge(self, merged):
        """Abort the merge Notes started (MERGE_HEAD is the commit it merged),
        never one of the person's own."""
        try:
            with open(os.path.join(self.gitdir, "MERGE_HEAD")) as f:
                current = f.read().split()
        except OSError:
            return
        if current and current[0] == merged:
            self._git(["merge", "--abort"])

    def _changed(self, old, new):
        if not new or old == new:
            return []
        if old:
            rc, out, _err = self._git(["diff", "--name-only", "-z", old, new])
        else:
            rc, out, _err = self._git(["ls-tree", "-r", "--name-only", "-z", new])
        if rc != 0:
            return []
        return [os.path.join(self.root, p) for p in out.split("\0") if p]

    def _unmerged(self):
        """{path: {stage: blob}} of the files the merge left conflicted."""
        rc, out, _err = self._git(["ls-files", "-u", "-z"])
        files = {}
        for entry in out.split("\0") if rc == 0 else ():
            if "\t" not in entry:
                continue
            info, path = entry.split("\t", 1)
            _mode, blob, stage = info.split()
            files.setdefault(path, {})[int(stage)] = blob
        return files

    def _blob_json(self, blob):
        rc, out, _err = self._git(["cat-file", "blob", blob])
        try:
            data = json.loads(out) if rc == 0 else None
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def _settle_deletions(self, merged):
        """A page or notebook deleted on one computer and changed on the
        other: keep the changed one (nothing written is lost), with its page
        back in the notebook's page list. True when every conflict was one
        of those and the merge is committed; False leaves the rest alone."""
        files = self._unmerged()
        if not files:
            return False
        plan = []
        for path, stages in files.items():
            kind = _notes_kind(path)
            if not kind or 2 in stages and 3 in stages or not (2 in stages or 3 in stages):
                return False                    # changed on both sides, or not ours
            side = 2 if 2 in stages else 3
            data = self._blob_json(stages[side])
            if data is None or kind == "notebook" and data.get("kind") != model.KIND \
                    or kind == "page" and not isinstance(data.get("items"), list):
                return False
            plan.append((0 if kind == "notebook" else 1, path, kind, side, stages[side]))
        plan.sort()
        for _order, path, kind, side, blob in plan:
            rc, text, _err = self._git(["cat-file", "blob", blob])
            if rc != 0:
                return False
            full = os.path.join(self.root, path)
            model.write_text(full, text)
            to_add = [path]
            if kind == "page":
                nb_rel = os.path.join(os.path.dirname(os.path.dirname(path)), "notebook.json")
                nb_full = os.path.join(self.root, nb_rel)
                if not os.path.exists(nb_full):         # the notebook went with it: bring it back
                    rev = "HEAD" if side == 2 else merged
                    rc, nb_text, _err = self._git(["show", "%s:%s" % (rev, nb_rel)])
                    if rc != 0:
                        return False
                    model.write_text(nb_full, nb_text)
                try:
                    nb = model.read_json(nb_full)
                except (OSError, ValueError):
                    return False
                page_id = os.path.basename(path)[:-len(".json")]
                pages = nb.setdefault("pages", [])
                if page_id not in pages:
                    pages.append(page_id)
                    model.write_text(nb_full, model.dumps_notebook(nb))
                to_add.append(nb_rel)
            rc, _out, _err = self._git(["add", "--"] + to_add)
            if rc != 0:
                return False
        if self._unmerged():
            return False
        rc, _out, _err = self._git(["commit", "-q", "--no-verify", "--no-edit"], config=self._identity_config())
        return rc == 0

    def pull(self):
        """Fetch and merge the server's changes (pages merged item by item);
        "changed" lists the files that changed here (absolute paths), so the
        app can read those notebooks again."""
        if not self.root:
            return {"ok": True, "changed": [], "error": None}
        waiting = self._after_a_cut() or self.busy()
        if waiting:
            return self._fail(waiting, changed=[])
        with self._at_work():
            return self._pull()

    def _pull(self):
        remote, rbranch, _has_up = self._target()
        if not remote:
            self._settle()
            return {"ok": True, "changed": [], "error": None}
        url = display_remote(self._out(["remote", "get-url", remote]))
        rc, _out, err = self._git(["fetch", "-q", "--no-write-fetch-head", remote], timeout=NETWORK_TIMEOUT)
        if rc != 0:
            return self._fail(explain("pull", err, url), changed=[])
        with self.files:
            return self._merge(remote, rbranch, url)

    def _saved_meanwhile(self):
        """What the window has saved since the last commit is committed, or git would refuse to merge over it: while somebody
        writes there is always something."""
        rc, out, _err = self._git(["diff", "--name-only", "-z", "HEAD", "--"] + (self._relpaths([self.folder]) or ["."]))
        ours = [os.path.join(self.root, p) for p in out.split("\0") if p and _notes_kind(p)] if rc == 0 else []
        if ours:
            self.commit(ours, "Notes")

    def _merge(self, remote, rbranch, url):
        ref = self._tracking_ref(remote, rbranch) if rbranch else None
        self._saved_meanwhile()
        old = self.head()
        if ref is None or (old and self._git(["merge-base", "--is-ancestor", ref, "HEAD"])[0] == 0):
            self.when = time.time()
            self._settle()
            return {"ok": True, "changed": [], "error": None}
        merged = self._out(["rev-parse", ref + "^{commit}"])
        with self._at_work(merged):
            return self._merge_it(merged, old, url)

    def _merge_it(self, merged, old, url):
        rc, _out, err = self._git(["merge", "-q", "--no-edit", "--no-stat", "--allow-unrelated-histories", merged],
                                  timeout=NETWORK_TIMEOUT, config=self._merge_config() + self._identity_config())
        if rc != 0 and not self._settle_deletions(merged):
            files = sorted(self._unmerged())
            self._abort_merge(merged)
            if files:
                names = ", ".join(files[:3]) + (" and %d more" % (len(files) - 3) if len(files) > 3 else "")
                verb = "was" if len(files) == 1 else "were"
                return self._fail("Couldn't merge: %s %s changed on both computers" % (names, verb), changed=[])
            return self._fail(explain("merge", err, url), changed=[])
        self.when = time.time()
        self._settle()
        changed = self._changed(old, self.head())
        self._on_the_disk(changed)
        if changed and self.on_changed:
            self.on_changed(changed)
        return {"ok": True, "changed": changed, "error": None}

    # -- push --
    def _others_unsent(self):
        """Paths outside the notes folder touched by commits not sent yet
        (the person's own work, which Notes must not publish)."""
        revs = self._unsent()
        if revs is None:
            return []
        rc, out, _err = self._git(["log", "--no-merges", "--format=", "--name-only", "-z"] + revs + ["--"])
        if rc != 0:
            return []
        inside = os.path.relpath(os.path.realpath(self.folder), os.path.realpath(self.root))
        prefix = "" if inside == "." else inside.rstrip("/") + "/"
        return sorted({p.strip("\n") for p in out.split("\0")
                       if p.strip("\n") and not p.strip("\n").startswith(prefix)})

    def push(self):
        """Send the commits to the server: first the upstream branch, or
        `push -u origin HEAD` when the branch tracks nothing yet (git then
        records the upstream in the repository's settings). A push the
        server turns down because it has newer commits is pulled (merged)
        and tried once more. Commits touching anything outside the notes
        folder are never pushed."""
        if not self.root:
            return {"ok": True, "pushed": False, "changed": [], "error": None}
        waiting = self._after_a_cut() or self.busy()
        if waiting:
            return self._fail(waiting, pushed=False, changed=[])
        with self._at_work():
            return self._push()

    def _push(self):
        remote, rbranch, has_up = self._target()
        if not remote:
            if self.remotes():
                return self._fail("Couldn't push: the branch tracks no remote and there is no origin",
                                  pushed=False, changed=[])
            self.state, self.error = "no-remote", None
            return {"ok": True, "pushed": False, "changed": [], "error": None}
        if not self.branch():
            return self._fail("Couldn't push: the notes folder is not on a branch", pushed=False, changed=[])
        if not self.head() or (has_up and not self.ahead()):
            self.state, self.error = ("pushed" if self.state == "pushed" else "idle"), None
            return {"ok": True, "pushed": False, "changed": [], "error": None}
        if self._others_unsent():
            return self._fail("Not pushed: this branch has other commits not sent yet", pushed=False, changed=[])
        url = display_remote(self._out(["remote", "get-url", remote]))
        changed = []
        for attempt in (1, 2):
            if has_up:
                args = ["push", "--porcelain", remote, "HEAD:refs/heads/" + rbranch]
            else:
                args = ["push", "--porcelain", "-u", remote, "HEAD"]
            rc, out, err = self._git(args, timeout=NETWORK_TIMEOUT)
            if rc == 0:
                if not has_up:
                    self._out(["fetch", "-q", "--no-write-fetch-head", remote])  # tracking ref, cheap
                self.state, self.error, self.when = "pushed", None, time.time()
                return {"ok": True, "pushed": True, "changed": changed, "error": None}
            text = (out + "\n" + err).lower()
            rejected = ("[rejected]" in text or "non-fast-forward" in text or "fetch first" in text
                        or "! " in out and "rejected" in text)
            if attempt == 2 or not rejected:
                return self._fail(explain("push", err or out, url), pushed=False, changed=changed)
            pulled = self.pull()
            if not pulled["ok"]:
                return dict(pulled, pushed=False, changed=changed)
            changed = pulled["changed"]
        return self._fail("Couldn't push", pushed=False, changed=changed)


# ------------------------------------------------------------- the app's side --
class Syncer:
    """Git for the app: one worker thread runs the operations in order (never
    two git commands at once) and notify(status) is called on the GTK main
    thread with the status dict (Git.status() plus "changed": the files a
    merge just brought in, absolute paths, sent in a status of their own as
    soon as the merge is done; empty otherwise).

        saved(paths, message)   after a save: commit, push PUSH_DELAY s later
        push_now()              a notebook closed: push now
        pull()                  a notebook opened (or the app started)
        sync_now()              the Sync button: pull, then push
        close()                 the app is closing: returns at once
    """

    def __init__(self, folder, notify):
        from gi.repository import GLib
        self._glib = GLib
        self.folder = os.path.abspath(os.path.expanduser(folder))
        self.notify = notify
        self.git = Git(self.folder)
        self.status = {"state": "local", "message": MESSAGES["local"], "when": None, "remote": "",
                       "error": None, "changed": []}
        self.detached = None            # the push process close() started (for tests)
        self._timer = None
        self._ops = collections.deque()
        self._cond = threading.Condition()
        self._closing = False
        self._closed = False
        self._current = None
        self._thread = None
        if not self.git.is_repo:
            GLib.idle_add(self._deliver, dict(self.status))
            return
        self._op_state = None
        self.git.on_changed = lambda changed: self._report(changed, state=self._op_state)
        self._thread = threading.Thread(target=self._work, name="kite-notes-git", daemon=True)
        self._thread.start()
        self._queue(("status",))

    @property
    def is_repo(self):
        return self.git.is_repo

    # -- the worker --
    def _queue(self, op):
        with self._cond:
            if self._closing:
                return
            self._ops.append(op)
            self._cond.notify()

    def _work(self):
        lock = RepoLock(self.git)
        while True:
            with self._cond:
                self._current = None
                while not self._ops and not self._closing:
                    self._cond.wait()
                if self._closing:
                    lock.close()
                    return
                op = self._current = self._ops.popleft()
            lock.acquire()                  # one git user at a time, this app or the push it left behind
            try:
                self._do(op)
            except Exception as exc:         # noqa: BLE001 (a bug must not stop the worker)
                self.git.state, self.git.error = "error", "Couldn't sync: %s" % exc
                self._report()
            finally:
                lock.release()

    def _report(self, changed=(), state=None):
        status = self.git.status()
        if state:
            status["state"], status["message"] = state, MESSAGES[state]
        status["changed"] = list(changed)
        self._glib.idle_add(self._deliver, status)

    def _do(self, op):
        kind = op[0]
        if kind == "commit":
            self.git.commit(op[1], op[2])
            self._report()
        elif kind in ("pull", "push"):
            # files a merge brought in reach the window through on_changed,
            # at once, before a push is tried again
            self._op_state = "pulling" if kind == "pull" else "pushing"
            self._report(state=self._op_state)
            try:
                self.git.pull() if kind == "pull" else self.git.push()
            finally:
                self._op_state = None
            self._report()
        elif kind == "status":
            self.git._settle()
            self._report()

    def _deliver(self, status):
        if self._closed:
            return False
        self.status = status
        self.notify(status)
        return False

    # -- the timer --
    def _cancel_timer(self):
        if self._timer is not None:
            self._glib.source_remove(self._timer)
            self._timer = None

    def _timer_fired(self):
        self._timer = None
        self._queue(("push",))
        return False

    def _start_timer(self):
        self._cancel_timer()
        delay = PUSH_DELAY
        if delay >= 1:
            self._timer = self._glib.timeout_add_seconds(int(delay), self._timer_fired)
        else:
            self._timer = self._glib.timeout_add(max(1, int(delay * 1000)), self._timer_fired)

    # -- what the app calls (main thread) --
    def saved(self, paths, message):
        if not self.git.is_repo or self._closing:
            return
        self._queue(("commit", list(paths), message))
        self._start_timer()

    def push_now(self):
        if not self.git.is_repo or self._closing:
            return
        self._cancel_timer()
        self._queue(("push",))

    def pull(self):
        if self.git.is_repo:
            self._queue(("pull",))

    def sync_now(self):
        if not self.git.is_repo or self._closing:
            return
        self._cancel_timer()
        self._queue(("pull",))
        self._queue(("push",))

    def close(self):
        """Stop at once: the worker ends after the git command it is running,
        and saves not committed yet are committed and pushed by a detached
        process (python3 -m kitenotes.sync push), so the window can close
        while that finishes."""
        if self._closing:
            return
        self._cancel_timer()
        with self._cond:
            self._closing = True
            pending = list(self._ops)
            if self._current is not None:
                # the worker may be about to start it: the push process
                # commits those paths too (a second commit finds nothing)
                pending.insert(0, self._current)
            self._ops.clear()
            self._cond.notify_all()
        self._closed = True
        if not self.git.is_repo:
            return
        paths, message = [], None
        for op in pending:
            if op[0] == "commit":
                paths += [p for p in op[1] if p not in paths]
                message = op[2]
        self.detached = spawn_push(self.folder, paths, message)


def spawn_push(folder, paths=(), message=None):
    """Start `python3 -m kitenotes.sync push FOLDER` in its own session, not
    waited for; it outlives the app."""
    args = [sys.executable or "python3", "-m", "kitenotes.sync", "push", folder]
    if paths:
        args += ["-m", message or "Notes", "--"] + list(paths)
    env = dict(os.environ)
    env["PYTHONPATH"] = LIB + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    try:
        return subprocess.Popen(args, env=env, cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
    except OSError:
        return None


# ------------------------------------------------------------- command line --
class RepoLock:
    """Notes' own lock on a repository (an flock on .git/kite-notes.lock), so
    the app's worker and a push process it left behind never run git at the
    same time. The lock goes with the process: a crash cannot leave it held."""

    def __init__(self, git):
        self.fd = None
        gitdir = git._out(["rev-parse", "--absolute-git-dir"]) if git.root else ""
        if gitdir:
            try:
                self.fd = os.open(os.path.join(gitdir, "kite-notes.lock"), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
            except OSError:
                self.fd = None

    def acquire(self, timeout=None):
        """Wait for the lock (for ever, or timeout seconds); True when held."""
        if self.fd is None:
            return True
        if timeout is None:
            fcntl.flock(self.fd, fcntl.LOCK_EX)
            return True
        end = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True
            except OSError:
                if time.monotonic() >= end:
                    return False
                time.sleep(0.2)

    def release(self):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def _wait_for_lock(git):
    """The app's worker may still be finishing: wait for Notes' own lock,
    then for any git command still holding the index (one the app started
    just before it quit)."""
    lock = RepoLock(git)
    lock.acquire(timeout=LOCK_WAIT + 2 * NETWORK_TIMEOUT)
    gitdir = git._out(["rev-parse", "--absolute-git-dir"])
    index = os.path.join(gitdir, "index.lock") if gitdir else None
    end = time.monotonic() + LOCK_WAIT
    while index and os.path.exists(index) and time.monotonic() < end:
        time.sleep(0.2)
    return lock


def main(argv):
    usage = "usage: python3 -m kitenotes.sync push|pull|status FOLDER [-m MESSAGE] [-- PATH...]\n"
    if len(argv) < 3 or argv[1] not in ("push", "pull", "status"):
        sys.stderr.write(usage)
        return 2
    action, folder, rest = argv[1], argv[2], argv[3:]
    message, paths = None, []
    while rest:
        if rest[0] == "-m" and len(rest) > 1:
            message, rest = rest[1], rest[2:]
        elif rest[0] == "--":
            paths += rest[1:]
            rest = []
        else:
            paths.append(rest[0])
            rest = rest[1:]
    git = Git(folder)
    if not git.is_repo:
        print(MESSAGES["local"])
        return 0
    if action == "status":
        git._settle()
        st = git.status()
        print("%s%s" % (st["message"], " (%s)" % st["remote"] if st["remote"] else ""))
        return 0
    lock = _wait_for_lock(git)          # held until this process ends
    if paths:
        res = git.commit(paths, message or "Notes")
        if not res["ok"]:
            print(res["error"])
            return 1
    res = git.pull() if action == "pull" else git.push()
    st = git.status()
    print(res["error"] if not res["ok"] else st["message"])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
