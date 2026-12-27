"""A Brave without a window, driven over its two pipes (--remote-debugging-pipe:
it reads file descriptor 3 and writes 4, each message a line of JSON that ends
with a nul). Only the program that started it has the other ends: nothing
listens on the network, and no other program of the computer can reach it.

    b = pipe.Browser(argv)              # argv with --remote-debugging-pipe in it
    b.on("Target.attachedToTarget", fn) # fn(params, session)
    b.ask("Browser.getVersion")         # waits for the answer
    b.tell("Page.enable", session=s)    # does not
    b.step(5)                           # hand out what comes in within 5 s
    b.close()

One thread, no GTK. A message larger than BIGGEST ends it: a page has nothing
that large to say to us.
"""
import json
import os
import select
import signal
import subprocess
import time

BIGGEST = 32 << 20              # bytes a single message may have


class Gone(Exception):
    """Brave has ended, or does not answer."""


def _plumb(read_end, write_end):
    """In the child, before Brave starts: our pipes to 3 and 4, nothing else open."""
    r, w = os.dup2(read_end, 250, False), os.dup2(write_end, 251, False)    # (either may itself be 3 or 4)
    os.dup2(r, 3)
    os.dup2(w, 4)
    os.closerange(5, 1024)


class Late(Gone):
    """It is there and has not answered in time."""


class Browser:
    def __init__(self, argv, env=None, log=None):
        ours_r, theirs_w = os.pipe()
        theirs_r, ours_w = os.pipe()
        self.r, self.w = ours_r, ours_w
        self.buffer, self.scanned, self.number = bytearray(), 0, 0
        self.answers, self.handlers = {}, {}
        self.waiting = set()
        self.wake = None                # (a descriptor, a function): called when something comes in there, also in ask()
        out = log if log is not None else subprocess.DEVNULL
        try:
            self.process = subprocess.Popen(
                argv, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=out, close_fds=False,
                start_new_session=True, preexec_fn=lambda: _plumb(theirs_r, theirs_w))
        except (OSError, subprocess.SubprocessError):
            os.close(ours_r)
            os.close(ours_w)
            raise
        finally:
            os.close(theirs_r)
            os.close(theirs_w)
        os.set_blocking(self.w, False)

    # ---- talking
    def on(self, method, handler):
        self.handlers.setdefault(method, []).append(handler)

    def _write(self, data, timeout=10):
        end = time.monotonic() + timeout
        view = memoryview(data)
        while view:
            try:
                view = view[os.write(self.w, view):]
            except BlockingIOError:
                if time.monotonic() > end:
                    raise Gone("it does not read")
                select.select([], [self.w], [], 0.5)
            except OSError as e:
                raise Gone(str(e))

    def tell(self, method, session=None, wanted=False, **params):
        """Send, and do not wait. WANTED: the answer is kept for ask()."""
        self.number += 1
        message = {"id": self.number, "method": method, "params": params}
        if session:
            message["sessionId"] = session
        if wanted:
            self.waiting.add(self.number)
        self._write(json.dumps(message).encode() + b"\0")
        return self.number

    def ask(self, method, session=None, timeout=15, **params):
        """Send and wait. The answer's result; {"error": words} when it was refused; Gone without one."""
        number = self.tell(method, session, wanted=True, **params)
        end = time.monotonic() + timeout
        while number not in self.answers:
            left = end - time.monotonic()
            if left <= 0:
                self.waiting.discard(number)
                raise Late("no answer to %s" % method)
            self.step(left)
        answer = self.answers.pop(number)
        if "error" in answer:
            return {"error": str(answer["error"].get("message"))}
        return answer.get("result") or {}

    def step(self, timeout):
        """Read what is there (or comes within TIMEOUT s; None: whenever) and hand it out; False when nothing came."""
        ready = select.select([self.r] + ([self.wake[0]] if self.wake else []), [], [],
                              None if timeout is None else max(0, timeout))[0]
        if self.wake and self.wake[0] in ready:
            self.wake[1]()
        if self.r not in ready:
            return False
        try:
            got = os.read(self.r, 1 << 16)
        except OSError as e:
            raise Gone(str(e))
        if not got:
            raise Gone("it ended")
        self.buffer += got
        while True:
            end = self.buffer.find(b"\0", self.scanned)
            if end < 0:
                self.scanned = len(self.buffer)
                if self.scanned > BIGGEST:
                    raise Gone("it says too much at once")
                return True
            raw = bytes(self.buffer[:end])
            del self.buffer[:end + 1]
            self.scanned = 0
            try:
                message = json.loads(raw)
            except ValueError:
                continue
            number = message.get("id")
            if number is not None:
                if number in self.waiting:
                    self.waiting.discard(number)
                    self.answers[number] = message
                continue
            for handler in self.handlers.get(message.get("method"), ()):
                handler(message.get("params") or {}, message.get("sessionId"))

    # ---- the end
    def close(self, timeout=6):
        """Ask it to end in order (what the site stored is written down), then see to it.
        True when it went by itself."""
        try:
            self.tell("Browser.close")
            end = time.monotonic() + timeout
            while self.process.poll() is None and time.monotonic() < end:
                self.step(min(0.2, max(0, end - time.monotonic())))
        except Gone:
            pass
        return self.end(2)

    def end(self, wait=0):
        """Gone for certain, its helpers too."""
        by_itself = True
        try:
            self.process.wait(wait)
        except subprocess.TimeoutExpired:
            by_itself = False
            for sig, patience in ((signal.SIGTERM, 2), (signal.SIGKILL, 5)):
                try:
                    os.killpg(self.process.pid, sig)
                except OSError:
                    pass
                try:
                    self.process.wait(patience)
                    break
                except subprocess.TimeoutExpired:
                    pass
        try:                                    # what it may have left behind (the group is ours)
            os.killpg(self.process.pid, signal.SIGKILL)
        except OSError:
            pass
        for fd in (self.r, self.w):
            if fd >= 0:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self.r = self.w = -1
        return by_itself
