#!/usr/bin/python3
"""A made-up GitHub for kite-update, in a container that is thrown away: the real
program asks https://api.github.com as always, which is this computer here (/etc/hosts)
with a certificate made for it.

  hub.py setup            name, certificate, Debian mirror for apt (root; once)
  hub.py serve [FOLDER]   serve FOLDER (default /srv/hub) until it is ended

FOLDER/releases/<tag>/*: the files of each release (publish() adds the checksum list,
and signs it with KEYS); FOLDER/debian: a small archive for apt, on port 80.
"""
import functools
import hashlib
import http.server
import json
import os
import re
import ssl
import subprocess
import sys
import threading

HUB = "/srv/hub"
REPO = "iwankurnia/kite-os"
NAME = "api.github.com"
FILES = "https://%s/files/" % NAME
SUMS = "kite-packages.sha256"


def must(*args, **how):
    done = subprocess.run(args, capture_output=True, text=True, check=False, **how)
    if done.returncode:
        raise RuntimeError("%s: %s%s" % (" ".join(args), done.stdout, done.stderr))
    return done.stdout


def setup():
    if not (os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")):
        sys.exit("not here: this is for a container that is thrown away")
    os.makedirs(HUB + "/releases", exist_ok=True)
    os.makedirs(HUB + "/debian", exist_ok=True)
    with open("/etc/hosts", "a", encoding="ascii") as f:
        f.write("127.0.0.1 %s\n" % NAME)
    os.makedirs("/usr/local/share/ca-certificates", exist_ok=True)
    must("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=" + NAME, "-addext",
         "subjectAltName=DNS:" + NAME, "-keyout", HUB + "/key.pem", "-out", "/usr/local/share/ca-certificates/hub.crt")
    must("update-ca-certificates")


def releases(folder):
    out = []
    for tag in sorted(os.listdir(folder + "/releases"), reverse=True):
        here = "%s/releases/%s" % (folder, tag)
        if not os.path.exists(here + "/" + SUMS):
            continue
        out.append({"tag_name": tag, "draft": False, "prerelease": os.path.exists(here + "/prerelease"),
                    "assets": [{"name": n, "browser_download_url": FILES + tag + "/" + n}
                               for n in sorted(os.listdir(here)) if n != "prerelease"]})
    return out


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/repos/%s/releases" % REPO):
            data = json.dumps(releases(os.path.dirname(self.directory))).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.path = re.sub(r"^/files/", "/", self.path)
        super().do_GET()

    def log_message(self, *_args):
        pass


def serve(folder):
    http.server.ThreadingHTTPServer.allow_reuse_address = True
    debian = http.server.ThreadingHTTPServer(("127.0.0.1", 80), functools.partial(Handler, directory=folder + "/debian"))
    threading.Thread(target=debian.serve_forever, daemon=True).start()
    github = http.server.ThreadingHTTPServer(("127.0.0.1", 443), functools.partial(Handler, directory=folder + "/releases"))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain("/usr/local/share/ca-certificates/hub.crt", HUB + "/key.pem")
    github.socket = context.wrap_socket(github.socket, server_side=True)
    github.serve_forever()


def publish(tag, said=None, keys=()):
    """The checksum list of what is in the release's folder; SAID: another release's name in it."""
    here = "%s/releases/%s" % (HUB, tag)
    text = "# %s %s\n" % (REPO, said or tag)
    for name in sorted(n for n in os.listdir(here) if n.endswith(".deb")):
        with open(here + "/" + name, "rb") as f:
            text += "%s  %s\n" % (hashlib.sha256(f.read()).hexdigest(), name)
    with open(here + "/" + SUMS, "w", encoding="ascii") as f:
        f.write(text)
    if os.path.exists(here + "/" + SUMS + ".sig"):
        os.unlink(here + "/" + SUMS + ".sig")
    for key in keys:
        must("openssl", "pkeyutl", "-sign", "-inkey", key, "-rawin", "-in", here + "/" + SUMS, "-out", "/tmp/one.sig")
        with open("/tmp/one.sig", "rb") as one, open(here + "/" + SUMS + ".sig", "ab") as f:
            f.write(one.read())


if __name__ == "__main__":
    if sys.argv[1:2] == ["setup"]:
        setup()
    elif sys.argv[1:2] == ["serve"]:
        serve(sys.argv[2] if len(sys.argv) > 2 else HUB)
    elif sys.argv[1:2] == ["publish"]:
        publish(sys.argv[2])
    else:
        sys.exit(__doc__)
