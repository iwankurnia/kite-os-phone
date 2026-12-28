import re, socket, sys, time
cmd, limit = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 25
s = socket.create_connection(("172.16.42.1", 23), 5); s.settimeout(.5)
def clean(b): return re.sub(rb"\xff[\xfb-\xfe].|\xff\xfa.*?\xff\xf0|\xff[\xf0-\xf9]", b"", b, flags=re.S)
def read(until, t):
    buf, end = b"", time.time() + t
    while time.time() < end and not until(clean(buf)):
        try: d = s.recv(65536)
        except socket.timeout: continue
        if not d: break
        buf += d
    return clean(buf)
read(lambda b: b.rstrip().endswith((b"#", b"$")), 3)
s.sendall(b"stty -echo 2>/dev/null; PS1=; export COLUMNS=400\n"); time.sleep(.4)
s.sendall(b"echo KITE-BE''GIN; { " + cmd.encode() + b"\n} 2>&1; echo KITE-E''ND:$?\n")
o = read(lambda b: re.search(rb"KITE-END:\d+", b), limit).decode("utf-8", "replace").replace("\r", "")
o = o.split("KITE-BEGIN", 1)[-1]
print(re.sub(r"\n?KITE-END:(\d+).*", r"\n[exit \1]", o, flags=re.S).strip() if "KITE-END:" in o else o.strip() + "\n[NO END]")
s.close()
