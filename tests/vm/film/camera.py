#!/usr/bin/python3
"""camera.py QMP_SOCKET OUTDIR SECONDS : films a QEMU screen from outside. Each picture that differs from the one
before is kept (NNNN-MS.png, half size) with a line in film.tsv: ms, width, height, mean, share black, share of the most
frequent colour, share changed. Ends early when OUTDIR/stop is there."""
import json, os, socket, sys, time
import numpy as np
from PIL import Image

sock, out, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])
os.makedirs(out, exist_ok=True)
tmp = "/dev/shm/cam-%d.ppm" % os.getpid()
s = socket.socket(socket.AF_UNIX); s.connect(sock); f = s.makefile("rw")
f.readline()
def ask(cmd, **args):
    f.write(json.dumps({"execute": cmd, "arguments": args}) + "\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "return" in r or "error" in r:
            return r
ask("qmp_capabilities")
def picture():
    r = ask("screendump", filename=tmp)
    if "error" in r:
        return None
    with open(tmp, "rb") as g:
        d = g.read()
    parts, i = [], 0
    while len(parts) < 4:
        j = i
        while d[j:j+1] not in b" \n\t": j += 1
        parts.append(d[i:j]); i = j + 1
    w, h = int(parts[1]), int(parts[2])
    return np.frombuffer(d, np.uint8, w * h * 3, i).reshape(h, w, 3)
log = open(out + "/film.tsv", "w", buffering=1)
t0, last, n, shots = time.monotonic(), None, 0, 0
print("t0 %.3f" % time.time(), file=log)
while time.monotonic() - t0 < secs and not os.path.exists(out + "/stop"):
    t = time.monotonic()
    try:
        p = picture()
    except (BrokenPipeError, ValueError, json.JSONDecodeError):
        print("%d\tend" % ((t - t0) * 1000), file=log); break
    if p is None:
        time.sleep(.005); continue
    shots += 1
    same = last is not None and last.shape == p.shape
    diff = 1.0 if not same else float((np.abs(p[::2, ::2].astype(np.int16) - last[::2, ::2]).max(axis=2) > 6).mean())
    if diff > 0.0002:
        small = p[::4, ::4].reshape(-1, 3)
        black = float((small.max(axis=1) < 12).mean())
        q = (small >> 3).astype(np.uint32); key = q[:, 0] << 10 | q[:, 1] << 5 | q[:, 2]
        most = float(np.bincount(key).max()) / len(key)
        name = "%04d-%07d" % (n, (t - t0) * 1000)
        print("%d\t%d\t%d\t%s\t%.3f\t%.3f\t%.4f\t%s" % ((t - t0) * 1000, p.shape[1], p.shape[0], "%02x%02x%02x" % tuple(int(v) for v in small.mean(axis=0)), black, most, diff, name), file=log)
        Image.fromarray(p[::2, ::2]).save("%s/%s.png" % (out, name), compress_level=1)
        n, last = n + 1, p.copy()
    wait = .016 - (time.monotonic() - t)
    if wait > 0:
        time.sleep(wait)
print("shots %d in %.1f s" % (shots, time.monotonic() - t0), file=log)
os.path.exists(tmp) and os.unlink(tmp)
