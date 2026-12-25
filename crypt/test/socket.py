#!/usr/bin/python3
"""kite-crypt.socket's part where there is no systemd: one `kite-crypt serve` for each question."""
import os
import socket
import subprocess
import sys

path = sys.argv[1]
os.makedirs(os.path.dirname(path), exist_ok=True)
if os.path.exists(path):
    os.unlink(path)
with socket.socket(socket.AF_UNIX) as ear:
    ear.bind(path)
    os.chmod(path, 0o666)
    ear.listen(8)
    while True:
        one, _ = ear.accept()
        with one:
            subprocess.run(["/usr/sbin/kite-crypt", "serve"], stdin=one, stdout=one, check=False)
