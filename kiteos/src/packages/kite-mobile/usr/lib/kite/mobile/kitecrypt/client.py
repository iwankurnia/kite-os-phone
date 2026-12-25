"""Questions to kite-crypt.socket. They block (a PIN takes about two seconds): call
them in a thread. No GTK."""
import os
import pwd
import socket

SOCKET = os.environ.get("KITE_CRYPT_SOCKET", "/run/kite-crypt/socket")
ANSWERS = ("ok", "wrong", "plain", "damaged", "failed", "wait", "kept")


def me():
    return pwd.getpwuid(os.getuid()).pw_name


def ask(*lines):
    """-> (answer, [the lines after it]); "failed" when nobody answers"""
    if any("\n" in line for line in lines):
        return "failed", []
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(130)
            s.connect(SOCKET)
            s.sendall(("\n".join(lines) + "\n").encode("utf-8"))
            s.shutdown(socket.SHUT_WR)
            said = b""
            while len(said) < 4096:
                some = s.recv(4096)
                if not some:
                    break
                said += some
    except OSError:
        return "failed", []
    found = said.decode("utf-8", "replace").splitlines()
    return (found[0], found[1:]) if found and found[0] in ANSWERS else ("failed", [])


def read_state(lines):
    """{"encrypted", "open", "saved", "possible": bool, "keyfiles": int}"""
    found = dict(line.split("=", 1) for line in lines if "=" in line)
    out = {name: found.get(name) == "yes" for name in ("encrypted", "open", "saved", "possible")}
    out["keyfiles"] = int(found["keyfiles"]) if found.get("keyfiles", "").isdigit() else 0
    return out


def state(name=None):
    return read_state(ask("status", name or me())[1]) if os.path.exists(SOCKET) else read_state([])


def recovery(pin):
    """-> (answer, the key or "")"""
    answer, lines = ask("recovery", me(), pin)
    return answer, lines[0] if answer == "ok" and lines else ""


def saved():
    return ask("saved", me())[0] == "ok"


def recover(name, key, pin):
    return ask("recover", name, key, pin)[0]
