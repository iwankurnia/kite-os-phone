#!/usr/bin/env python3
"""Does a browser speak to the on-screen keyboard? ime.py ENGINE RESULT_DIR

Runs Wayfire as on the phone, with KiteOS's own keyboard client (oskwl.py) as
the keyboard, touches fields of fields.html with a finger and writes down what
the compositor tells the keyboard: opened or closed, and the kind of field.
"""
import json
import os
import socket
import struct
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE, OUT = sys.argv[1:3]
RUN = '/tmp/run'
ENV = dict(os.environ, HOME='/home/bench', XDG_RUNTIME_DIR=RUN, GDK_BACKEND='wayland', LANG='C.UTF-8', NO_AT_BRIDGE='1')
USER = ['setpriv', '--reuid=bench', '--regid=bench', '--clear-groups']
PURPOSE = 'normal alpha digits number phone url email name password date time datetime terminal'.split()
FIELDS = {'text': 38, 'email': 88, 'tel': 138, 'url': 188, 'number': 238, 'search': 288, 'pin': 338, 'password': 388, 'area': 438,
          'edit': 488, 'frame': 542}


class Wayfire:
    def __init__(self):
        path = [os.path.join(RUN, n) for n in os.listdir(RUN) if n.startswith('wayfire-') and n.endswith('.socket')][0]
        self.s = socket.socket(socket.AF_UNIX)
        self.s.connect(path)

    def ask(self, method, **data):
        text = json.dumps({'method': method, 'data': data}).encode()
        self.s.sendall(struct.pack('<I', len(text)) + text)
        size = struct.unpack('<I', self.s.recv(4, socket.MSG_WAITALL))[0]
        return json.loads(self.s.recv(size, socket.MSG_WAITALL))

    def tap(self, x, y):
        answer = self.ask('stipc/touch', finger=0, x=x, y=y)
        time.sleep(0.08)
        self.ask('stipc/touch_release', finger=0)
        return answer


def main():
    os.makedirs(RUN, mode=0o700, exist_ok=True)
    subprocess.run(['chown', 'bench:bench', RUN], check=True)
    subprocess.run('chmod a+rw /dev/dri/*', shell=True, check=False)
    with open('/tmp/wf.ini', 'w', encoding='ascii') as f:
        f.write('[core]\nplugins = ipc ipc-rules stipc input-method-v1 window-rules\nxwayland = false\n'
                '[output:HEADLESS-1]\nmode = 1080x2220@60000\nscale = 3\n'
                '[input-method-v1]\nenable_text_input_v3 = true\nenable_text_input_v1 = true\n'
                '[window-rules]\nfull = on created if type is "toplevel" then maximize\n')
    log = open(f'{OUT}/ime-{ENGINE}.log', 'w', encoding='utf-8')
    subprocess.Popen(USER + ['wayfire', '-c', '/tmp/wf.ini'], stdout=log, stderr=log, env=dict(
        ENV, WLR_BACKENDS='headless', WLR_LIBINPUT_NO_DEVICES='1', WLR_RENDERER_ALLOW_SOFTWARE='1', LIBGL_ALWAYS_SOFTWARE='1',
        WLR_RENDER_DRM_DEVICE='/dev/dri/renderD128'))
    time.sleep(5)
    display = [n for n in os.listdir(RUN) if n.startswith('wayland-') and not n.endswith('.lock')][0]
    ENV['WAYLAND_DISPLAY'] = os.environ['WAYLAND_DISPLAY'] = display
    os.environ['XDG_RUNTIME_DIR'] = RUN
    sys.path.insert(0, '/repo/kiteos/src/packages/kite-shell/usr/lib/kite/shell')
    from kiteshell import oskwl
    events = []
    keyboard = oskwl.ImeClient(lambda hint, purpose: events.append(('open', hint, PURPOSE[purpose])), lambda *a: events.append(('close',)))
    keyboard.on_content = lambda hint, purpose: events.append(('kind', hint, PURPOSE[purpose]))

    def listen():
        while True:
            keyboard.dispatch()
    threading.Thread(target=listen, daemon=True).start()

    said = []

    def serve():
        import http.server
        import urllib.parse

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                if self.path.startswith('/field?'):
                    said.append(urllib.parse.unquote(self.path[7:]))
                    body = b''
                else:
                    with open(f'{HERE}/fields.html', 'rb') as f:
                        body = f.read()
                self.send_response(200)
                self.send_header('Content-Type', 'text/html')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        http.server.ThreadingHTTPServer(('127.0.0.1', 8081), H).serve_forever()
    threading.Thread(target=serve, daemon=True).start()

    wayfire = Wayfire()
    result = {}

    def run(url):
        said.clear()
        events.clear()
        dbus = USER + ['dbus-run-session', '--']
        if ENGINE == 'webkit':
            p = subprocess.Popen(dbus + ['python3', f'{HERE}/wk.py', '--profile', '/tmp/ime-wk'], stdin=subprocess.PIPE, text=True, env=ENV,
                                 stdout=log, stderr=log)
            p.stdin.write(f'open {url}\n')
            p.stdin.flush()
        else:
            p = subprocess.Popen(dbus + ['chromium', '--user-data-dir=/tmp/ime-cr', '--ozone-platform=wayland', '--enable-wayland-ime',
                                         '--wayland-text-input-version=3', '--no-first-run', '--app=' + url], env=ENV, stdout=log, stderr=log)
        for _ in range(300):
            if 'ready' in said:
                break
            time.sleep(0.1)
        time.sleep(2)
        return p

    p = run('http://127.0.0.1:8081/#script')
    time.sleep(2)
    result['script sets the focus'] = {'said': list(said), 'keyboard': list(events)}
    subprocess.run(USER + ['grim', '-s', '1', f'/tmp/ime-{ENGINE}.png'], env=ENV, check=False)
    subprocess.run(['cp', f'/tmp/ime-{ENGINE}.png', OUT], check=False)
    for name, y in FIELDS.items():
        events.clear()
        said.clear()
        answer = wayfire.tap(150, y)
        time.sleep(0.8)
        first = list(events)
        keyboard.commit_text('7')
        time.sleep(0.5)
        result[name] = {'keyboard': first, 'said': list(said), 'touch': answer}
        if name == 'area':      # the same field again
            events.clear()
            wayfire.tap(150, y)
            time.sleep(0.8)
            result['same field again'] = {'keyboard': list(events)}
    print(json.dumps(result, indent=1))
    with open(f'{OUT}/ime-{ENGINE}.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=1)
    p.kill()


main()
os._exit(0)
