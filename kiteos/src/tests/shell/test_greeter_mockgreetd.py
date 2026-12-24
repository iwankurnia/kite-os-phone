#!/usr/bin/python3
"""A pretend greetd for testing the KiteOS login screen (kite-greeter).

It speaks greetd's IPC (greetd-ipc(7)) on a UNIX socket and runs a made-up
PAM conversation per account:

  kite      password "kite"
  twostep   password "pw", a note, then a code "123456" (visible)
  nopass    nothing to type
  anyone else: asked for a password, which is always wrong

Used by the pytest files (MockGreetd in a thread) and by hand in the rig:

  python3 tests/shell/test_greeter_mockgreetd.py /tmp/greetd.sock

Every request is printed (the passwords as ***) and kept in `log`.
This module has no tests of its own; it is named so that it belongs to the
greeter's test files.
"""
import json
import os
import socket
import struct
import sys
import threading

ACCOUNTS = {
    "kite": [("secret", "Password: ", "kite")],
    "twostep": [("secret", "Password: ", "pw"),
                ("info", "A code has been sent to your phone.", None),
                ("visible", "Code: ", "123456")],
    "nopass": [],
}


def _read(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            return None
        data += chunk
    return data


def _send(conn, message):
    payload = json.dumps(message).encode()
    conn.sendall(struct.pack("=I", len(payload)) + payload)


class MockGreetd:
    def __init__(self, path):
        self.path = path
        self.log = []               # (type, fields without secrets)
        self.started = None         # (username, cmd, env) once start_session succeeded
        self._stop = False
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if os.path.exists(path):
            os.unlink(path)
        self.server.bind(path)
        self.server.listen(4)
        self.thread = None

    # -- the conversation of one connection --
    def _serve(self, conn):
        user, steps, authed = None, None, False
        while True:
            head = _read(conn, 4)
            if head is None:
                return
            body = _read(conn, struct.unpack("=I", head)[0])
            if body is None:
                return
            req = json.loads(body)
            kind = req.get("type")
            shown = {k: ("***" if k == "response" and v else v) for k, v in req.items() if k != "type"}
            self.log.append((kind, shown))
            print("mock greetd:", kind, shown, flush=True)
            if kind == "create_session":
                if user is not None:
                    _send(conn, {"type": "error", "error_type": "error",
                                 "description": "a session is already being configured"})
                    continue
                user = req.get("username", "")
                steps = list(ACCOUNTS.get(user, [("secret", "Password: ", object())]))
                authed = False
                self._next(conn, steps)
                if self._current is None:       # nothing to ask: logged in
                    authed = True
                continue
            if kind == "post_auth_message_response":
                if user is None or self._current is None:
                    _send(conn, {"type": "error", "error_type": "error", "description": "no auth in progress"})
                    continue
                what, _text, expect = self._current
                if what in ("secret", "visible") and req.get("response") != expect:
                    user, steps = None, None
                    self._current = None
                    _send(conn, {"type": "error", "error_type": "auth_error",
                                 "description": "pam_authenticate: AUTH_ERR"})
                    continue
                self._next(conn, steps)
                if self._current is None:
                    authed = True
                continue
            if kind == "start_session":
                if not authed:
                    _send(conn, {"type": "error", "error_type": "error", "description": "session not authenticated"})
                    continue
                self.started = (user, req.get("cmd"), req.get("env"))
                _send(conn, {"type": "success"})
                continue
            if kind == "cancel_session":
                user, steps, authed, self._current = None, None, False, None
                _send(conn, {"type": "success"})
                continue
            _send(conn, {"type": "error", "error_type": "error", "description": "unknown request"})

    def _next(self, conn, steps):
        if steps:
            self._current = steps.pop(0)
            what, text, _expect = self._current
            _send(conn, {"type": "auth_message", "auth_message_type": what, "auth_message": text})
        else:
            self._current = None
            _send(conn, {"type": "success"})

    _current = None

    def serve_forever(self):
        while not self._stop:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                self._current = None
                self._serve(conn)

    def start(self):
        self.thread = threading.Thread(target=self.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self._stop = True
        try:
            self.server.close()
        finally:
            if os.path.exists(self.path):
                os.unlink(self.path)


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/greetd-mock.sock"
    mock = MockGreetd(path)
    os.chmod(path, 0o777)
    print("mock greetd on", path, flush=True)
    try:
        mock.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        mock.stop()
