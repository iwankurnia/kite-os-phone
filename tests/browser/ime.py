#!/usr/bin/env python3
"""Does a browser speak to the on-screen keyboard? ime.py ENGINE RESULT_DIR

Runs Wayfire as on the phone, with KiteOS's own keyboard client (oskwl.py) as
the keyboard, touches fields of fields.html with a finger and writes down what
the compositor tells the keyboard: opened or closed, and the kind of field.
"""
import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wayfire  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE, OUT = sys.argv[1:3]
USER, ENV = wayfire.USER, wayfire.env()
PURPOSE = 'normal alpha digits number phone url email name password date time datetime terminal'.split()
TOP = 36            # over the page: GTK's title bar, or the phone's status bar
FIELDS = {'text': 38, 'email': 88, 'tel': 138, 'url': 188, 'number': 238, 'search': 288, 'pin': 338, 'password': 388, 'area': 438,
          'edit': 488, 'frame': 545, 'account': 583}
WANT = {'text': 'normal', 'email': 'email', 'tel': 'phone', 'url': 'url', 'number': 'number', 'search': 'normal', 'pin': 'digits',
        'password': 'password', 'area': 'normal', 'edit': 'normal', 'frame': 'normal',
        # the name of an account is plain text to WebKit; the browser knows better: "@" at hand, nothing put right, nothing learned
        'account': 'email' if ENGINE == 'kite' else 'normal'}


def main():
    log = open(f'{OUT}/ime-{ENGINE}.log', 'w', encoding='utf-8')
    screen = wayfire.Wayfire(f'{OUT}/wayfire.log')
    ENV['WAYLAND_DISPLAY'] = os.environ['WAYLAND_DISPLAY'] = screen.display
    os.environ['XDG_RUNTIME_DIR'] = wayfire.RUN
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

    result = {}

    def run(url):
        said.clear()
        events.clear()
        dbus = USER + ['dbus-run-session', '--']
        if ENGINE == 'kite':
            p = subprocess.Popen(dbus + ['kite-browser', url], stdout=log, stderr=log,
                                 env=dict(ENV, KITE_MOBILE='1', WAYLAND_DEBUG='client', KITE_BROWSER_SOFTWARE='1'))
        elif ENGINE == 'webkit':
            p = subprocess.Popen(dbus + ['python3', f'/repo/tools/browser-bench/wk.py', '--profile', '/tmp/ime-wk'], stdin=subprocess.PIPE, text=True, env=ENV,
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
    screen.picture(f'{OUT}/ime-{ENGINE}.png')
    p.kill()
    subprocess.run('pkill -KILL -u kite -f "wk.py|kite-browser|WebKit"', shell=True, check=False)
    time.sleep(2)
    p = run('http://127.0.0.1:8081/')            # (the script's focus had scrolled the page)
    for name, y in FIELDS.items():
        events.clear()
        said.clear()
        answer = screen.tap(150, y + TOP)
        time.sleep(0.8)
        first = list(events)
        keyboard.commit_text('7')
        for _ in range(40):                     # half a second is enough on a machine that is free
            time.sleep(0.1)
            if any(w.startswith('input') and '7' in w for w in said):
                break
        result[name] = {'keyboard': first, 'said': list(said), 'touch': answer}
        if name == 'area':      # the same field again
            events.clear()
            screen.tap(150, y + TOP)
            time.sleep(0.8)
            result['same field again'] = {'keyboard': list(events)}
    print(json.dumps(result, indent=1))
    bad = [] if not result['script sets the focus']['keyboard'] else ['a script opened the keyboard']
    kind = 'closed'
    for name, want in WANT.items():
        for event in result[name]['keyboard']:
            kind = 'closed' if event[0] == 'close' else event[2]
        if kind != want or not any(w.startswith('input') and '7' in w for w in result[name]['said']):
            bad.append(f'{name}: the keyboard shows {kind}, not {want}, or its letter did not arrive')
    log.flush()
    if ENGINE == 'kite':
        with open(f'{OUT}/ime-{ENGINE}.log', encoding='utf-8', errors='replace') as f:
            around = [line for line in f if 'set_surrounding_text' in line]
        if not any('hello world' in line for line in around):
            bad.append('the text around the cursor is not told')
        print('around the cursor:', *[line.strip()[-120:] for line in around[:3]], sep='\n  ')
    print('all good' if not bad else 'FAILED: ' + '; '.join(bad), flush=True)
    with open(f'{OUT}/ime-{ENGINE}.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=1)
    p.kill()
    os._exit(1 if bad else 0)


sys.exit(main())
