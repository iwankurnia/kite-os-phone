#!/usr/bin/env python3
"""Measure one browser with the pages of pages.py: bench.py ENGINE RESULT_DIR [quick]

ENGINE: brave, brave-saver (its tabs but three discarded, as its Memory Saver does after hours), chromium,
chromium-low, webkit... (wk.py with the switches the name says), kite (kite-browser as it is installed), kite-open (the same with Shields down: what the blocking costs or saves).

Memory is PSS (each shared page counted by its share), added up over every
process the browser started, from /proc/PID/smaps_rollup.
"""
import collections
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request

import pages

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE, OUT = sys.argv[1], sys.argv[2]
QUICK = 'quick' in sys.argv[3:]
DATA = '/tmp/pages'
SITES = [f'http://{kind}{n}.test:{pages.PORT}/' for n in (1, 2) for kind in pages.KINDS]
CHROME = ['--ozone-platform=wayland', '--no-first-run', '--no-default-browser-check', '--password-store=basic',
          '--remote-debugging-port=9222', '--remote-allow-origins=*', '--autoplay-policy=no-user-gesture-required']
LOW = ['--enable-low-end-device-mode', '--process-per-site', '--renderer-process-limit=3', '--js-flags=--lite-mode',
       '--disable-features=SpareRendererForSitePerProcess', '--disable-site-isolation-trials']
ENV = dict(os.environ, HOME='/home/bench', XDG_RUNTIME_DIR='/tmp/run', WAYLAND_DISPLAY='wayland-1', GDK_BACKEND='wayland',
           LANG='C.UTF-8', NO_AT_BRIDGE='1', LD_PRELOAD='/usr/lib/libram.so')


SETPRIV = ['setpriv', '--reuid=bench', '--regid=bench', '--clear-groups']


def as_user(command, env=None, **more):
    return subprocess.Popen(['setpriv', '--reuid=bench', '--regid=bench', '--clear-groups', 'dbus-run-session', '--'] + command,
                            env=dict(ENV, **(env or {})), start_new_session=True, **more)


def tree(root):
    parents = collections.defaultdict(list)
    for pid in filter(str.isdigit, os.listdir('/proc')):
        try:
            with open(f'/proc/{pid}/stat', encoding='ascii', errors='replace') as f:
                parents[int(f.read().rsplit(')', 1)[1].split()[1])].append(int(pid))
        except OSError:
            pass
    found, todo = [], [root]
    while todo:
        pid = todo.pop()
        found.append(pid)
        todo += parents[pid]
    return found


def measure(root):
    total = collections.Counter(pss=0, cpu=0, switches=0)
    names = collections.Counter()
    for pid in tree(root):
        try:
            with open(f'/proc/{pid}/comm', encoding='utf-8') as f:
                name = f.read().strip()
            with open(f'/proc/{pid}/smaps_rollup', encoding='ascii') as f:
                fields = {line.split(':')[0]: int(line.split()[1]) for line in f if ':' in line and 'kB' in line}
            with open(f'/proc/{pid}/stat', encoding='ascii', errors='replace') as f:
                stat = f.read().rsplit(')', 1)[1].split()
            switches = 0
            for task in os.listdir(f'/proc/{pid}/task'):
                with open(f'/proc/{pid}/task/{task}/status', encoding='utf-8') as f:
                    switches += sum(int(line.split()[1]) for line in f if line.startswith('voluntary'))
        except OSError:
            continue
        for key, short in (('Pss', 'pss'), ('Pss_Anon', 'anon'), ('Pss_File', 'file'), ('Pss_Shmem', 'shmem'), ('SwapPss', 'swap')):
            total[short] += fields.get(key, 0)
        total['cpu'] += (int(stat[11]) + int(stat[12])) * 10
        total['switches'] += switches
        total['processes'] += 1
        names[name] += fields.get('Pss', 0) // 1024
    result = {k: (v // 1024 if k in ('pss', 'anon', 'file', 'shmem', 'swap') else v) for k, v in total.items()}
    result['by_name'] = dict(names.most_common(8))
    return result


def watch(root, seconds):
    """How often every thread of ROOT and all it has started was woken, and its processor time, over SECONDS. Looked at
    every 5 s: a thread that ends takes its counters with it, so that the plain difference of two sums came out below
    nought. What a thread does between the last look and its end is missed."""
    def now():
        found = {}
        for pid in tree(root):
            try:
                with open(f'/proc/{pid}/comm', encoding='utf-8') as f:
                    name = f.read().strip()
                for task in os.listdir(f'/proc/{pid}/task'):
                    with open(f'/proc/{pid}/task/{task}/status', encoding='utf-8') as f:
                        lines = dict(line.rstrip('\n').split(':\t', 1) for line in f if ':\t' in line)
                    with open(f'/proc/{pid}/task/{task}/stat', encoding='utf-8', errors='replace') as f:
                        stat = f.read().rsplit(')', 1)[1].split()
                    found[pid, task] = ('tab' if name.startswith('tab-') else name) + '/' + lines['Name'], \
                        int(lines['voluntary_ctxt_switches']), (int(stat[11]) + int(stat[12])) * 10
            except (OSError, KeyError):
                continue
        return found
    woken, busy, before, end = collections.Counter(), collections.Counter(), now(), time.time() + seconds
    while time.time() < end:
        time.sleep(5)
        after = now()
        for key, (name, turns, ms) in after.items():
            _name, turns0, ms0 = before.get(key, (name, 0, 0))
            woken[name] += turns - turns0
            busy[name] += ms - ms0
        before = after
    return woken, busy


def detail(root):
    """Where the memory of each process lies: its largest kinds of mapping."""
    out = []
    for pid in tree(root):
        kinds, name = collections.Counter(), ''
        try:
            with open(f'/proc/{pid}/comm', encoding='utf-8') as f:
                comm = f.read().strip()
            with open(f'/proc/{pid}/smaps', encoding='utf-8', errors='replace') as f:
                for line in f:
                    words = line.split()
                    if '-' in words[0] and not words[0].endswith(':'):
                        name = (os.path.basename(words[5]) if len(words) > 5 else 'anon ' + words[1])[:40]
                    elif words[0] == 'Pss:':
                        kinds[name] += int(words[1])
        except OSError:
            continue
        if sum(kinds.values()) > 20000:
            out.append([comm, sum(kinds.values()) // 1024, {k: v // 1024 for k, v in kinds.most_common(9) if v > 2000}])
    return out


def requests():
    try:
        with open(f'{DATA}/requests.log', encoding='utf-8') as f:
            return [json.loads(line) for line in f]
    except OSError:
        return []


def wait_painted(host, count, limit=90):
    end = time.time() + limit
    while time.time() < end:
        hits = [r for r in requests() if r['host'] == host and r['path'].startswith('/painted')]
        if len(hits) > count:
            return hits[-1]
        time.sleep(0.05)
    return None


def painted(host):
    return sum(r['host'] == host and r['path'].startswith('/painted') for r in requests())


class Browser:
    """One running browser; the engines differ only in how a tab is opened."""

    def __init__(self, profile):
        self.profile, self.ids = profile, []
        os.makedirs(profile, exist_ok=True)
        shutil.chown(profile, 'bench', 'bench')
        self.log = open(f'{OUT}/{ENGINE}.log', 'a', encoding='utf-8')
        self.webkit = ENGINE.startswith('webkit')
        more = {}
        self.kite = ENGINE.startswith('kite')
        if self.webkit:
            extra = [] if ENGINE == 'webkit' else ['--block', '/tmp/block.json']
            if 'cpu' in ENGINE:
                extra += ['--cpu']
            for word in ('viewer', 'browser', 'no-back', 'share'):
                if word in ENGINE:
                    extra += ['--' + word]
            if 'gc1' in ENGINE:         # one thread for the collector and for each compiler
                more.update(JSC_numberOfGCMarkers='1', JSC_numberOfDFGCompilerThreads='1', JSC_numberOfFTLCompilerThreads='1')
            if 'noftl' in ENGINE:       # without the last, largest compiler
                more.update(JSC_useFTLJIT='0')
            if 'limit' in ENGINE:
                extra += ['--limit', '200']
            if 'managed' in ENGINE or ENGINE == 'webkit-light':
                extra += ['--live', '3']
            if ENGINE == 'webkit-light':
                extra += ['--light']
            self.process = as_user(['python3', f'{HERE}/wk.py', '--profile', profile] + extra, more, stdin=subprocess.PIPE, text=True,
                                   stdout=self.log, stderr=self.log)
        elif self.kite:
            self.process = None             # started with its first address, as by a tap on a link
        else:
            self.process = as_user(['brave-browser' if 'brave' in ENGINE else 'chromium', f'--user-data-dir={profile}'] + CHROME
                                   + (LOW if 'low' in ENGINE else [])
                                   + (['--host-rules=' + ','.join(f'MAP {h} ~NOTFOUND' for h in pages.ADS + pages.TRACKERS)] if 'block' in ENGINE else []) + ['about:blank'], stdout=self.log, stderr=self.log)
            for _ in range(600):
                try:
                    self.call('version', 'GET')
                    break
                except OSError:
                    time.sleep(0.1)

    def phone_memory(self):
        """/proc/meminfo of a phone with 3.6 GB of which 2.4 are free without the browser."""
        while self.process.poll() is None:
            left = 2400 - measure(self.process.pid)['pss']
            with open('/tmp/meminfo.new', 'w', encoding='ascii') as f:
                f.write(f'MemTotal: {3600 << 10} kB\nMemAvailable: {max(50, left) << 10} kB\n')
            os.replace('/tmp/meminfo.new', '/tmp/meminfo')
            time.sleep(0.5)

    def leave(self):
        """Another app comes to the front."""
        subprocess.run(SETPRIV + ['sh', '-c', 'foot >/dev/null 2>&1 &'], env=ENV, check=False)

    def call(self, what, method='PUT'):
        with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:9222/json/{what}', method=method), timeout=30) as f:
            return f.read().decode()

    def open(self, url):
        if self.webkit:
            self.process.stdin.write(f'open {url}\n')
            self.process.stdin.flush()
        elif self.kite:
            command = SETPRIV + ['kite-browser', url]
            if self.process is None:
                self.process = subprocess.Popen(command, env=ENV, start_new_session=True, stdout=self.log, stderr=self.log)
                threading.Thread(target=self.phone_memory, daemon=True).start()
            else:
                subprocess.run(command, env=ENV, check=False, stdout=self.log, stderr=self.log, timeout=30)
        else:
            self.ids.append(json.loads(self.call('new?' + url))['id'])

    def show(self, n):
        if self.webkit:
            self.process.stdin.write(f'show {n}\n')
            self.process.stdin.flush()
        else:
            self.call('activate/' + self.ids[n], 'GET')

    def discard(self, keep):
        """What Memory Saver does to tabs unused for hours, now: the page chrome://discards has a
        button for each tab. All but the last KEEP."""
        import websockets.sync.client
        page = json.loads(self.call('new?chrome://discards'))
        time.sleep(4)
        script = '''(() => { const all = (r) => [...r.querySelectorAll('*')].flatMap(e => [e, ...(e.shadowRoot ? all(e.shadowRoot) : [])]);
            const rows = all(document).filter(e => e.tagName === 'TR' && /[.]test/.test(e.innerText));
            const out = rows.map(r => r.innerText.replace(/\\s+/g, ' ').slice(0, 300));
            for (const r of rows) { if (KEEP.some(k => r.innerText.includes(k))) continue;
                const b = [...r.querySelectorAll('*')].find(e => /^.?Urgent Discard.?$/i.test(e.innerText || '')); if (b) b.click(); else out.push('no button: ' + r.innerHTML.slice(-600)); }
            return JSON.stringify(out) })()'''.replace('KEEP', json.dumps(keep), 1)
        with websockets.sync.client.connect(page['webSocketDebuggerUrl'], max_size=None) as ws:
            ws.send(json.dumps({'id': 1, 'method': 'Runtime.evaluate', 'params': {'expression': script}}))
            print('discards', ws.recv()[:1500], flush=True)
        time.sleep(8)
        self.call('close/' + page['id'], 'GET')
        time.sleep(5)

    def stop(self):
        pids = tree(self.process.pid)
        for sig, seconds in ((signal.SIGTERM, 15), (signal.SIGKILL, 5)):
            for pid in pids:
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass
            for _ in range(seconds * 10):
                self.process.poll()
                pids = [p for p in pids if os.path.exists(f'/proc/{p}/fd') and os.path.exists(f'/proc/{p}/exe')]
                if not pids:
                    break
                time.sleep(0.1)
        self.process.wait()


def shot(name):
    subprocess.run(['setpriv', '--reuid=bench', '--regid=bench', '--clear-groups', 'grim', '-s', '1', f'/tmp/{name}.png'], env=ENV, check=False)
    if os.path.exists(f'/tmp/{name}.png'):
        shutil.copy(f'/tmp/{name}.png', f'{OUT}/{name}.png')


def machine_ms():
    """A fixed piece of work: GitHub's machines differ by half and more, and times only compare on machines alike."""
    times = []
    for _ in range(7):
        t0 = time.perf_counter()
        sum(i * i % 7 for i in range(1500000))
        times.append((time.perf_counter() - t0) * 1000)
    return round(sorted(times)[3])


def host(url):
    return url.split('/')[2].split(':')[0]


def available():
    with open('/proc/meminfo', encoding='ascii') as f:
        return {line.split(':')[0]: int(line.split()[1]) // 1024 for line in f}['MemAvailable']


# The lists compiled once; nothing kept from one start to the next; http as it is (the pages have no certificates).
PROFILE = '''import sys, os
sys.path.insert(0, "/usr/lib/kite/browser")
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib
from kitebrowser import engine, filters, store
s = store.Store("/tmp/kite-home/.local/share/kite-browser"); s.set("keep tabs", False)
for host in sys.argv[1:]: s.set_site(host, "shields", False)
s.close()
f = filters.Filters("/tmp/kite-home/.cache/kite-browser/filters"); loop = GLib.MainLoop(); f.start(loop.quit); loop.run()
cache = "/tmp/kite-home/.cache/kite-browser"; os.makedirs(cache + "/media", exist_ok=True)
os.environ["GST_REGISTRY"] = cache + "/media/registry.bin"          # as the browser makes it 20 s after its first start
engine.media_register(cache, loop.quit); loop.run()
print("lists", f.counts, f.problem, os.listdir(cache + "/media"), flush=True); os._exit(0 if f.main else 1)
'''
HOG = '''import ctypes,mmap,sys
libc=ctypes.CDLL(None,use_errno=True);open("/proc/self/oom_score_adj","w").write("-900")
keep=[]
for line in sys.stdin:
    n=int(line)<<20;m=mmap.mmap(-1,n);b=(ctypes.c_char*n).from_buffer(m)
    print(libc.mlock(b,ctypes.c_size_t(n)),flush=True);keep.append((m,b))
'''


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(DATA, exist_ok=True)
    os.makedirs('/tmp/run', mode=0o700, exist_ok=True)
    shutil.chown('/tmp/run', 'bench', 'bench')
    with open('/etc/hosts', 'a', encoding='ascii') as f:
        for name in [host(s) for s in SITES] + pages.ADS + pages.TRACKERS + ['blank.test']:
            f.write(f'127.0.0.1 {name}\n')
    with open('/tmp/block.json', 'w', encoding='ascii') as f:
        json.dump([{'trigger': {'url-filter': '^https?://' + h.replace('.', '\\.') + '[:/]'}, 'action': {'type': 'block'}}
                   for h in pages.ADS + pages.TRACKERS], f)
    subprocess.run([sys.executable, f'{HERE}/pages.py', 'make', DATA], check=True)
    server = subprocess.Popen([sys.executable, f'{HERE}/pages.py', 'serve', DATA])
    with open('/tmp/sway.conf', 'w', encoding='ascii') as f:
        f.write('output HEADLESS-1 mode --custom 1080x2220@60Hz\noutput HEADLESS-1 scale 3\nxwayland disable\n'
                'default_border none\nfor_window [app_id=".*"] fullscreen enable\n')
    sway = subprocess.Popen(['setpriv', '--reuid=bench', '--regid=bench', '--clear-groups', 'sway', '-c', '/tmp/sway.conf'],
                            env=dict(ENV, WLR_BACKENDS='headless', WLR_RENDERER='pixman', WLR_LIBINPUT_NO_DEVICES='1'),
                            stdout=open(f'{OUT}/sway.log', 'w', encoding='utf-8'), stderr=subprocess.STDOUT)
    time.sleep(3)
    if ENGINE.startswith('kite'):
        for name in ('kite-shell', 'kite-mobile', 'kite-browser'):
            subprocess.run(f'cp -a --no-preserve=ownership /repo/kiteos/src/packages/{name}/usr/. /usr/', shell=True, check=True)
        bus = subprocess.run(SETPRIV + ['dbus-daemon', '--session', '--fork', '--print-address=1'], env=ENV, stdout=subprocess.PIPE, text=True, check=True)
        ENV.update(DBUS_SESSION_BUS_ADDRESS=bus.stdout.strip(), KITE_MOBILE='1', KITE_BROWSER_SOFTWARE='1', KITE_MEMINFO='/tmp/meminfo')
        with open('/tmp/meminfo', 'w', encoding='ascii') as f:
            f.write(f'MemTotal: {3600 << 10} kB\nMemAvailable: {2400 << 10} kB\n')
        subprocess.run([sys.executable, '-c', PROFILE] + ([host(u) for u in SITES] if 'open' in ENGINE else []), env={k: v for k, v in dict(ENV, HOME='/tmp/kite-home').items() if k != 'XDG_RUNTIME_DIR'}, check=True)
    result = {'engine': ENGINE, 'machine_ms': machine_ms(), 'tabs': {}, 'start_ms': []}

    if 'brave' in ENGINE:       # its filter lists come from Brave's servers after the first start
        b = Browser('/tmp/profile-brave')
        time.sleep(150)
        b.stop()
        subprocess.run('find /tmp/profile-brave -maxdepth 3 -name "*.txt" -o -name "list*" | head -20; du -sh /tmp/profile-brave', shell=True, check=False)
    base = '/tmp/profile-brave' if 'brave' in ENGINE else None

    def profile(n):
        path = f'/tmp/profile-{n}'
        shutil.rmtree(path, ignore_errors=True)
        if ENGINE.startswith('kite'):
            subprocess.run(f'rm -rf /home/bench/.local /home/bench/.cache; cp -a /tmp/kite-home/. /home/bench/; chown -R bench /home/bench', shell=True, check=True)
        if base:
            subprocess.run(['cp', '-a', base, path], check=True)
            subprocess.run(f'rm -f {path}/Singleton*', shell=True, check=True)      # "in use on another computer"
        return path

    # From the command to the first page drawn; files not in memory the first time.
    for i in range(4):
        path = profile('start')
        if i < 2:
            subprocess.run('sync; echo 3 > /proc/sys/vm/drop_caches', shell=True, check=False)
        before = painted('search1.test')
        t0 = time.time()
        b = Browser(path)
        b.open(SITES[4])
        hit = wait_painted('search1.test', before)
        result['start_ms'].append(round((hit['at'] - t0) * 1000) if hit else None)
        b.stop()

    for count in (1, 5, 10):
        open(f'{DATA}/requests.log', 'w', encoding='utf-8').close()
        b = Browser(profile('tabs'))
        time.sleep(3)
        load, by_page, size = {}, {}, None      # from the command, and by the page's own clock
        for url in SITES[:count]:
            before, t0 = painted(host(url)), time.time()
            b.open(url)
            hit = wait_painted(host(url), before)
            load[host(url)] = round((hit['at'] - t0) * 1000) if hit else None
            size = hit and hit['path']
            by_page[host(url)] = int(size.rsplit('t=', 1)[1]) if hit else None
            time.sleep(6)
            if count == 5:
                shot(f'{ENGINE}-{host(url)}')
        time.sleep(20)
        if 'saver' in ENGINE and count > 3:
            b.discard([host(u) for u in SITES[:count][-3:]])
        now = measure(b.process.pid)
        ads = [r for r in requests() if r['host'] in pages.ADS + pages.TRACKERS]
        result['tabs'][count] = {'now': now, 'load_ms': load, 'page_ms': by_page, 'viewport': size, 'ad_requests': len(ads),
                                   'advertisers_asked': sorted({r['host'] for r in ads})}
        print(ENGINE, count, json.dumps(result['tabs'][count]), flush=True)
        if count == 5:
            for line in detail(b.process.pid):
                print('  detail', json.dumps(line), flush=True)
        if count == 10 and ENGINE.startswith('kite'):
            result['loaded'] = now['by_name']
            b.leave()
        elif count == 10:
            b.open('http://blank.test:8080/')
        if count == 10:
            time.sleep(5)
            woken, busy = watch(b.process.pid, 300)
            result['background'] = {'after': measure(b.process.pid), 'cpu_ms_per_min': sum(busy.values()) / 5,
                                    'switches_per_s': round(sum(woken.values()) / 300, 1),
                                    # which of its threads: times woken, ms of processor time, in the 300 s
                                    'woken': dict(woken.most_common(20)), 'busy': {k: v for k, v in busy.most_common(12) if v}}
            print(ENGINE, 'background', json.dumps(result['background']), flush=True)
        b.stop()

    if 'share' in ENGINE or ENGINE == 'webkit-cpu':     # five pages of one site
        b = Browser(profile('same'))
        time.sleep(3)
        for n in range(5):
            before = painted('news1.test')
            b.open(SITES[0] + '?' + str(n))
            wait_painted('news1.test', before)
            time.sleep(4)
        time.sleep(20)
        result['same_site'] = measure(b.process.pid)
        print(ENGINE, 'same site', json.dumps(result['same_site']), flush=True)
        b.stop()
    if QUICK:
        with open(f'{OUT}/{ENGINE}.json', 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=1)
        return
    # A phone with 4 GB: about 2300 MB left for apps, then another app takes most of it.
    subprocess.run('swapoff -a; modprobe zram; echo zstd > /sys/block/zram0/comp_algorithm; echo 2G > /sys/block/zram0/disksize; '
                   'mkswap /dev/zram0 && swapon /dev/zram0; cat /proc/swaps', shell=True, check=False)
    hog = subprocess.Popen([sys.executable, '-c', HOG], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def leave(target):
        amount = available() - target
        if amount > 0:
            hog.stdin.write(f'{amount}\n')
            hog.stdin.flush()
            print('hog', amount, hog.stdout.readline().strip(), 'available', available(), flush=True)
    leave(2300)
    open(f'{DATA}/requests.log', 'w', encoding='utf-8').close()
    b = Browser(profile('pressure'))
    time.sleep(3)
    for url in SITES:
        b.open(url)
        wait_painted(host(url), 0)
        time.sleep(4)
    time.sleep(10)
    full = measure(b.process.pid)
    left = available()
    leave(250)
    time.sleep(60)
    squeezed = measure(b.process.pid)
    counts = {url: painted(host(url)) for url in SITES}
    back = {}
    for n, url in enumerate(SITES):
        t0 = time.time()
        try:
            b.show(n)
        except OSError as why:
            print('show', url, why)
        time.sleep(4)
        hits = [r for r in requests() if r['host'] == host(url) and r['path'].startswith('/painted')]
        back[host(url)] = round((hits[-1]['at'] - t0) * 1000) if len(hits) > counts[url] else 'kept'
    result['pressure'] = {'tabs10': full, 'available_after_tabs': left, 'squeezed': squeezed, 'available_squeezed': available(),
                          'coming_back': back, 'hog_alive': hog.poll() is None}
    print(ENGINE, 'pressure', json.dumps(result['pressure']), flush=True)
    b.stop()
    hog.kill()
    with open(f'{OUT}/{ENGINE}.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, indent=1)
    sway.terminate()
    server.terminate()


main()
os._exit(0)
