#!/usr/bin/python3
"""For test_web_chat (inside.py): a chat as a web app, and what stands between it and a person.

    chat.py serve       as root: https://chat.test, its certificate and its name; a line in /tmp/chat/say is a new message,
                        what the page asks for stands in /tmp/chat/asked
    chat.py install     as the user: the site as a web app that may send notifications; prints its id
    chat.py notes       as the user: the phone's own notification server (phoneshell/noteserver.py), without the shell around it.
                        What it has stands in /tmp/chat/notes, and SIGUSR1 is a finger on the newest one"""
import http.server
import json
import os
import signal
import ssl
import subprocess
import sys
import time

FOLDER = "/tmp/chat"
PAGE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Chat</title><h1>Chat</h1><p id=p>-</p><script>
let last = 0;
const look = async () => {
  try {
    const news = await (await fetch('/news?' + last, {cache: 'no-store'})).json();
    if (news.n > last) {
      last = news.n; p.textContent = news.text;
      const note = new Notification('Ben', {body: news.text, tag: 'n' + last});
      note.onclick = () => { fetch('/clicked?' + last); };
    }
  } catch (e) {}
  setTimeout(look, 1000);
};
fetch('/permission?' + Notification.permission);
look();
</script>"""


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def do_GET(self):  # noqa: N802
        with open(FOLDER + "/asked", "a", encoding="utf-8") as f:
            f.write("%.1f %s\n" % (time.time(), self.path))
        if self.path.startswith("/news"):
            try:
                with open(FOLDER + "/say", encoding="utf-8") as f:
                    said = f.read().splitlines()
            except OSError:
                said = []
            data, kind = json.dumps({"n": len(said), "text": said[-1] if said else ""}).encode(), "application/json"
        else:
            data, kind = PAGE.encode() if self.path == "/" else b"", "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve():
    os.makedirs(FOLDER, exist_ok=True)
    os.chmod(FOLDER, 0o777)
    with open("/etc/hosts", "a", encoding="ascii") as f:
        f.write("127.0.0.1 chat.test localhost\n")
    ca = "/root/chat-ca"
    os.makedirs(ca, exist_ok=True)
    for command in ("openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.crt -days 3 -subj '/CN=Chat test' "
                    "-addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign",
                    "openssl req -newkey rsa:2048 -nodes -keyout a.key -out a.csr -subj /CN=chat.test",
                    "printf 'subjectAltName=DNS:chat.test\\nextendedKeyUsage=serverAuth\\n' > ext",
                    "openssl x509 -req -in a.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 2 -extfile ext -out a.crt",
                    "cp ca.crt /usr/local/share/ca-certificates/chat.crt && update-ca-certificates"):
        subprocess.run(command, shell=True, check=True, cwd=ca, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 443), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(ca + "/a.crt", ca + "/a.key")
    server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    print("ready", flush=True)
    server.serve_forever()


def install():
    for folder in ("/usr/lib/kite/ui", "/usr/lib/kite/mobile", "/usr/lib/kite/browser"):
        sys.path.insert(0, folder)
    from gi.repository import GLib
    from kitebrowser import address, store, webapps
    kept = store.Store(os.path.join(GLib.get_user_data_dir(), "kite-browser"))
    kept.set_site(address.place_of("https://chat.test/"), "notifications", True)       # what somebody has said yes to
    kept.close()
    print(webapps.install("Chat", "https://chat.test/", "chat.test"))


def notes():
    sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/shell", "/usr/lib/kite/ui"]
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    from phoneshell import noteserver
    app, there = Gtk.Application(application_id="org.kiteos.Shell.Test.Notify"), []

    def write(*_):
        with open(FOLDER + "/notes.new", "w", encoding="utf-8") as f:
            json.dump([{k: r.get(k) for k in ("id", "summary", "body", "actions")} for r in there[0].history()], f, default=str)
        os.replace(FOLDER + "/notes.new", FOLDER + "/notes")

    def tapped():
        newest = max(there[0].history(), key=lambda r: r["id"], default=None)
        if newest:
            there[0].invoke(newest["id"])
        return True

    def startup(_app):
        app.hold()
        there.append(noteserver.NoteServer(app, lambda _note: None, write))
        write()
    app.connect("startup", startup)
    app.connect("activate", lambda _a: None)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, tapped)
    sys.exit(app.run(["notes"]))


{"serve": serve, "install": install, "notes": notes}[sys.argv[1]]()
