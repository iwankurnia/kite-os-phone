"""greetd's IPC, as the KiteOS login screen speaks it.

The wire format (greetd-ipc(7)): a 4-byte length in the machine's byte order,
then that many bytes of JSON. The login screen sends one request and reads
one answer, in turn, over the UNIX socket named by $GREETD_SOCK.

  create_session {username}            start logging someone in
  post_auth_message_response {response}  answer what PAM asked
  start_session {cmd, env}             the session to start once logged in
  cancel_session                       give up the attempt

  success | error {error_type, description}
  auth_message {auth_message_type: visible|secret|info|error, auth_message}

`Login` turns that into steps for a screen: ask something, or ready, or
failed. PAM conversations of several steps (a password, then a code) come
out as one `ask` after the other; PAM's notes in between are collected.
"""
import collections
import json
import os
import socket
import struct

MAX_MESSAGE = 1 << 20   # nothing greetd says is anywhere near this long


class GreetdError(Exception):
    """The connection to greetd broke, or it sent something unreadable."""


def pack(message):
    """A message (a dict with "type") as bytes for the wire."""
    payload = json.dumps(message, separators=(",", ":")).encode("utf-8")
    return struct.pack("=I", len(payload)) + payload


def unpack(read):
    """Read one message with read(n) -> exactly n bytes (or fewer at the
    end of the stream)."""
    head = read(4)
    if len(head) != 4:
        raise GreetdError("greetd closed the connection")
    (length,) = struct.unpack("=I", head)
    if length > MAX_MESSAGE:
        raise GreetdError("greetd sent a message of %d bytes" % length)
    body = read(length)
    if len(body) != length:
        raise GreetdError("greetd closed the connection in the middle of a message")
    try:
        message = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise GreetdError("greetd sent something that is not JSON: %s" % e)
    if not isinstance(message, dict) or "type" not in message:
        raise GreetdError("greetd sent a message without a type")
    return message


class Client:
    """One connection to greetd: call(type, **fields) -> the answer."""

    def __init__(self, path=None, sock=None):
        self.path = path or os.environ.get("GREETD_SOCK", "")
        self.sock = sock

    def connect(self):
        if self.sock is None:
            if not self.path:
                raise GreetdError("GREETD_SOCK is not set: this program is started by greetd")
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(self.path)
            except OSError as e:
                s.close()
                raise GreetdError("cannot reach greetd at %s: %s" % (self.path, e))
            self.sock = s
        return self.sock

    def _read(self, n):
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                break
            data += chunk
        return data

    def call(self, kind, **fields):
        message = dict(fields, type=kind)
        try:
            self.connect().sendall(pack(message))
            return unpack(self._read)
        except OSError as e:
            self.close()
            raise GreetdError("lost greetd: %s" % e)

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None


# What the screen does next.
#   ask      show `text` and a box (`secret`: dots, not letters); answer()
#   ready    logged in: start() the session
#   started  the session is on its way: the login screen exits
#   failed   show `text`; the attempt is over (begin() again for a new one)
# `notes` are PAM's remarks on the way ([(text, is_error)]).
Step = collections.namedtuple("Step", "kind text secret notes")

WRONG = "That password is not right. Try again."
WRONG_ANSWER = "That is not right. Try again."       # a code, or whatever else PAM asked for


class Login:
    """One person logging in. Every method returns a Step; none raises for
    an answer greetd may give (GreetdError is for a broken connection)."""

    def __init__(self, client, on_note=None):
        self.client = client
        # on_note(text, is_error) as each note arrives, from the thread that
        # talks to greetd: a fingerprint reader or a camera keeps PAM busy
        # for seconds after saying "Touch the reader", and the screen must
        # show that while it waits.
        self.on_note = on_note
        self.open = False      # a session is being set up at greetd
        self.asked = False     # PAM asked for something in this attempt
        self.question = ""     # ... and this was the last of it

    def begin(self, username):
        """A fresh attempt for this person (any earlier one is cancelled)."""
        self.cancel()
        self.asked = False
        self.open = True
        return self._step(self.client.call("create_session", username=username))

    def answer(self, text=None):
        """The answer to what was asked."""
        if text is None:
            return self._step(self.client.call("post_auth_message_response"))
        return self._step(self.client.call("post_auth_message_response", response=text))

    def start(self, command, env=()):
        """Start the session of the person who is logged in."""
        reply = self.client.call("start_session", cmd=list(command), env=list(env))
        if reply.get("type") == "success":
            self.open = False
            return Step("started", "", False, [])
        self.cancel()
        return Step("failed", _describe(reply, "The session could not be started."), False, [])

    def cancel(self):
        """Drop the attempt. greetd wants this before a new create_session,
        also after it refused a password."""
        if self.open:
            self.open = False
            try:
                self.client.call("cancel_session")
            except GreetdError:
                pass

    def _step(self, reply):
        notes = []
        while True:
            kind = reply.get("type")
            if kind == "success":
                return Step("ready", "", False, notes)
            if kind == "auth_message":
                what = reply.get("auth_message_type")
                text = (reply.get("auth_message") or "").strip()
                if what in ("info", "error"):
                    # PAM only tells us something: note it and go on.
                    if text:
                        notes.append((text, what == "error"))
                        if self.on_note is not None:
                            self.on_note(text, what == "error")
                    reply = self.client.call("post_auth_message_response")
                    continue
                self.asked = True
                self.question = text
                return Step("ask", text, what != "visible", notes)
            # "error", or something this program does not know: the attempt is over.
            wrong = reply.get("error_type") == "auth_error"
            text = (WRONG if prompt_label(self.question).lower().startswith("password") else WRONG_ANSWER) \
                if wrong and self.asked else _describe(reply, "Logging in did not work.")
            self.cancel()
            return Step("failed", text, False, notes)


def _describe(reply, fallback):
    text = (reply.get("description") or "").strip()
    if reply.get("error_type") == "auth_error" and not text:
        return WRONG
    return text[:1].upper() + text[1:] if text else fallback


def prompt_label(text):
    """PAM's question as a hint inside the box: "Password: " -> "Password"."""
    text = (text or "").strip().rstrip(":").strip()
    return text or "Password"
