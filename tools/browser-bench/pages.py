#!/usr/bin/env python3
"""The pages the browsers are measured with, and the server for them.

Made here, nothing copied from a live site: a news page with advertisements, a
chat, a map, a video page and a page of search results, each about as heavy as
the real ones (docs/BROWSER.md has the weights). Advertisements and trackers come
from host names that the usual filter lists know; the test machine's hosts file
points them here, so nothing leaves the machine.

  pages.py make DIR      write pictures, tiles, the film and the scripts
  pages.py serve DIR     serve on port 8080, one line per request in DIR/requests.log
"""
import http.server
import io
import json
import os
import random
import socketserver
import subprocess
import sys
import time
import urllib.parse

ADS = ['securepubads.g.doubleclick.net', 'pagead2.googlesyndication.com', 'ib.adnxs.com', 'static.criteo.net',
       'cdn.taboola.com', 'widgets.outbrain.com', 'c.amazon-adsystem.com', 'ads.pubmatic.com']
TRACKERS = ['www.google-analytics.com', 'www.googletagmanager.com', 'sb.scorecardresearch.com', 'static.hotjar.com',
            'connect.facebook.net', 'cdn.segment.com']
KINDS = ['news', 'chat', 'map', 'video', 'search']
PORT = 8080
WORDS = ('the wind rose over the harbour and every kite in town went up at once while children ran along the sand and '
         'somebody counted colours until the light was gone and the last boat came home with its lamps lit').split()
LIBS = {'jquery.js': ['/usr/share/javascript/jquery/jquery.js'],
        'react.js': ['/usr/share/nodejs/react/umd/react.production.min.js'],
        'react-dom.js': ['/usr/share/nodejs/react-dom/umd/react-dom.production.min.js'],
        'lodash.js': ['/usr/share/javascript/lodash/lodash.js'],
        'leaflet.js': ['/usr/share/javascript/leaflet/leaflet.js', '/usr/share/javascript/leaflet/leaflet-src.js'],
        'leaflet.css': ['/usr/share/javascript/leaflet/leaflet.css']}


def text(r, n):
    return ' '.join(r.choice(WORDS) for _ in range(n)).capitalize() + '.'


def picture(seed, w, h, quality=80):
    from PIL import Image, ImageDraw, ImageFilter
    r = random.Random(seed)
    small = Image.new('RGB', (w // 8, h // 8))
    small.putdata([(r.randrange(256), r.randrange(256), r.randrange(256)) for _ in range(small.width * small.height)])
    img = small.filter(ImageFilter.GaussianBlur(3)).resize((w, h), Image.BICUBIC)
    d = ImageDraw.Draw(img)
    for _ in range(40):
        x, y, s = r.randrange(w), r.randrange(h), r.randrange(10, max(11, w // 5))
        d.polygon([(x, y - s), (x + s, y), (x, y + s), (x - s, y)], fill=tuple(r.randrange(256) for _ in range(3)))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=quality)
    return out.getvalue()


def bundle(seed, functions, items):
    """A script like a built web app: many small functions, some run, some data kept."""
    r = random.Random(seed)
    out = ['(function(){"use strict";var S={},R=[];']
    for i in range(functions):
        a, b, c = r.randrange(1, 999), r.randrange(1, 999), r.randrange(2, 9)
        out.append(f'function f{i}(p,q){{var t={{id:{i},name:"component-{i}",props:{{a:{a},b:"{r.choice(WORDS)}{b}"}},'
                   f'children:[]}};for(var k=0;k<{c};k++){{t.children.push({{k:k,v:(p||0)*{a}+k,s:"{r.choice(WORDS)}"+k}})}}'
                   f'if(q&&t.children.length>{c + 1}){{throw new Error("unreachable {i}")}}return t}}R.push(f{i});')
    out.append(f'for(var i=0;i<R.length;i+=2)S["c"+i]=R[i](i);var d=[];for(var j=0;j<{items};j++)'
               'd.push({id:j,title:"Item "+j,when:Date.now()-j*1000,tags:["a"+j%7,"b"+j%11],n:{x:j,y:j*2}});'
               f'window.__app{seed}={{S:S,d:d}};}})();')
    return '\n'.join(out)


def make(folder):
    os.makedirs(f'{folder}/s', exist_ok=True)

    def save(name, data):
        with open(f'{folder}/s/{name}', 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode())
    for i in range(24):
        save(f'photo{i}.jpg', picture(i, 1200, 800))
    for i in range(40):
        save(f'thumb{i}.jpg', picture(100 + i, 480, 270, 75))
    for i in range(24):
        save(f'face{i}.jpg', picture(200 + i, 96, 96, 75))
    for i in range(64):
        save(f'tile{i}.jpg', picture(300 + i, 512, 512, 70))
    for i in range(16):
        save(f'ad{i}.jpg', picture(500 + i, 600, 500, 80))
    save('news.js', bundle(1, 6000, 8000))
    save('chat.js', bundle(2, 9000, 60000))
    save('map.js', bundle(3, 5000, 10000))
    save('video.js', bundle(4, 8000, 15000))
    save('search.js', bundle(5, 1500, 1000))
    for i in range(len(ADS)):
        save(f'ad{i}.js', bundle(20 + i, 1500, 6000) + '\nsetInterval(function(){var e=document.querySelector("i");'
             'if(e)e.style.opacity=(Date.now()/1000%1)},1000);')
    for i in range(len(TRACKERS)):
        save(f'track{i}.js', bundle(40 + i, 500, 1500) + '\nsetInterval(function(){new Image().src='
             f'"http://{TRACKERS[i]}:{PORT}/beacon?"+Date.now()}},15000);')
    for name, places in LIBS.items():
        for place in places:
            if os.path.exists(place):
                with open(place, 'rb') as f:
                    save(name, f.read())
                break
        else:
            sys.exit(f'{name}: not found')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', 'testsrc2=s=1280x720:r=30:d=30', '-f', 'lavfi', '-i',
                    'sine=f=440:d=30', '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-b:v', '1500k', '-c:a',
                    'libopus', f'{folder}/s/film.webm'], check=True)


CSS = ('body{margin:0;font:16px/1.5 Inter,sans-serif;color:#1b1b1b;background:#fff}header{position:sticky;top:0;background:#fff;'
       'border-bottom:1px solid #ddd;padding:12px 16px;font-weight:700;z-index:2}main{padding:0 16px}img{max-width:100%;'
       'border-radius:8px}h2{font-size:20px;line-height:1.25}iframe{border:0;width:100%;height:280px}')
# Says that the page has been drawn, once everything in it has arrived.
DONE = ('<script>addEventListener("load",function(){requestAnimationFrame(function(){requestAnimationFrame(function(){'
        'fetch("/painted?w="+innerWidth+"&d="+devicePixelRatio+"&h="+location.hostname+"&t="+Math.round(performance.now()))})})})</script>')


def page(kind, seed):
    r = random.Random(seed)
    head = (f'<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            f'<title>{kind} {seed}</title><style>{CSS}</style>')
    out = [head]
    if kind == 'news':
        out += [f'<script src="http://{h}:{PORT}/track{i}.js" async></script>' for i, h in enumerate(TRACKERS)]
        out += [f'<script src="/s/{s}"></script>' for s in ('jquery.js', 'lodash.js', 'news.js')]
        out.append('<header>The Kite Post</header><main>')
        for i in range(24):
            out.append(f'<article><h2>{text(r, 9)}</h2><img src="/s/photo{i}.jpg?{seed}" alt="" width=1200 height=800 style="height:auto">')
            out += [f'<p>{text(r, 45)} <a href="#">{text(r, 3)}</a></p>' for _ in range(5)]
            out.append('</article>')
            if i % 3 == 1:
                n = i // 3
                out.append(f'<div class="ad-slot"><iframe src="http://{ADS[n]}:{PORT}/adframe{n}.html"></iframe></div>')
        out.append('</main>')
    elif kind == 'chat':
        out += ['<div id=app></div>'] + [f'<script src="/s/{s}"></script>' for s in ('react.js', 'react-dom.js', 'lodash.js', 'chat.js')]
        out.append('''<script>
var W=%s,e=React.createElement,M=[];for(var i=0;i<2500;i++){var t=[];for(var k=0;k<14;k++)t.push(W[(i*7+k*13)%%W.length]);
M.push({id:i,me:i%%3==0,who:i%%24,text:t.join(" "),at:i,reactions:i%%5?[]:[1,2]})}
function Msg(p){var m=p.m;return e("div",{style:{display:"flex",gap:8,padding:"6px 12px",flexDirection:m.me?"row-reverse":"row"}},
e("img",{src:"/s/face"+m.who+".jpg",width:36,height:36,style:{borderRadius:18},loading:"lazy"}),
e("div",{style:{background:m.me?"#d9e6ff":"#f0f0f0",borderRadius:14,padding:"8px 12px",maxWidth:"70%%"}},e("div",null,m.text),
m.reactions.length?e("small",null,m.reactions.length+" reactions"):null,e("small",{style:{color:"#666"}},m.at)))}
function App(){var s=React.useState(M),l=s[0],set=s[1];React.useEffect(function(){var t=setInterval(function(){
fetch("/poll").then(function(r){return r.text()}).then(function(x){set(function(l){return l.slice(1).concat([{id:Date.now(),me:false,who:3,text:x,at:0,reactions:[]}])})})},10000);
return function(){clearInterval(t)}},[]);return e("div",null,e("header",null,"Kite club"),l.map(function(m){return e(Msg,{key:m.id,m:m})}))}
ReactDOM.createRoot(document.getElementById("app")).render(e(App));</script>''' % json.dumps(WORDS))
    elif kind == 'map':
        out += ['<link rel=stylesheet href="/s/leaflet.css"><div id=map style="position:fixed;inset:0"></div>',
                '<script src="/s/leaflet.js"></script><script src="/s/map.js"></script>',
                '''<script>var m=L.map("map").setView([-6.2,106.8],13);L.tileLayer("/tile/{z}/{x}/{y}.jpg",{tileSize:256,keepBuffer:4}).addTo(m);
for(var i=0;i<300;i++)L.marker([-6.2+Math.sin(i)*.05,106.8+Math.cos(i*2)*.05],{icon:L.divIcon({html:"&#9670;"})}).addTo(m);
setTimeout(function(){m.panBy([300,200])},800);setTimeout(function(){m.setZoom(14)},1600)</script>''']
    elif kind == 'video':
        out += [f'<script src="http://{h}:{PORT}/track{i}.js" async></script>' for i, h in enumerate(TRACKERS[:3])]
        out.append('<header>KiteTube</header><video src="/s/film.webm" muted autoplay playsinline controls style="width:100%"></video><main>')
        out += [f'<script src="/s/{s}"></script>' for s in ('react.js', 'react-dom.js', 'video.js')]
        out.append(f'<div class="ad-slot"><iframe src="http://{ADS[0]}:{PORT}/adframe0.html"></iframe></div>')
        for i in range(40):
            out.append(f'<h2>{text(r, 7)}</h2><img src="/s/thumb{i}.jpg?{seed}" alt=""><p>{text(r, 14)}</p>')
        out.append('</main><script>setTimeout(function(){document.querySelector("video").pause()},4000)</script>')
    else:
        out += [f'<script src="http://{TRACKERS[0]}:{PORT}/track0.js" async></script><script src="/s/search.js"></script>',
                '<header>kites near me</header><main>']
        out += [f'<h2><a href="#">{text(r, 6)}</a></h2><p>{text(r, 30)}</p>' for _ in range(30)]
        out.append('</main>')
    return ''.join(out) + DONE


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def do_GET(self):  # noqa: N802
        host = (self.headers.get('Host') or '').split(':')[0]
        url = urllib.parse.urlsplit(self.path)
        with open(f'{self.server.folder}/requests.log', 'a', encoding='utf-8') as f:
            f.write(json.dumps({'at': time.time(), 'host': host, 'path': self.path}) + '\n')
        body, kind = b'', 'text/html; charset=utf-8'
        name = url.path.rsplit('/', 1)[-1]
        if url.path == '/':
            word = host.split('.')[0].rstrip('0123456789')
            seed = int(''.join(c for c in host if c.isdigit()) or 0)
            body = page(word, seed).encode() if word in KINDS else b'<!doctype html><title>blank</title>'
        elif name.startswith('adframe'):
            n = int(''.join(c for c in name if c.isdigit()))
            body = (f'<!doctype html><script src="/ad{n}.js"></script><i>Advertisement</i><img src="/ad{n}.jpg">'
                    f'<img src="/ad{n + 8}.jpg">').encode()
        elif url.path.startswith('/tile/'):
            z, x, y = (int(v.split('.')[0]) for v in url.path.split('/')[2:5])
            body, kind = self.file(f'tile{(x * 7 + y * 13 + z) % 64}.jpg')
        elif name.rsplit('.', 1)[-1] in ('js', 'jpg', 'css', 'webm'):
            body, kind = self.file(name)
        elif url.path == '/poll':
            body, kind = b'a new message', 'text/plain'
        elif url.path == '/favicon.ico':
            body, kind = b'', 'image/x-icon'
        # A film is asked for in parts.
        wanted, total = self.headers.get('Range'), len(body)
        if wanted and wanted.startswith('bytes='):
            first, _, last = wanted[6:].partition('-')
            start, end = int(first or 0), min(int(last or total - 1), total - 1)
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
            body = body[start:end + 1]
        else:
            self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Cache-Control', 'max-age=3600' if '/s/' in url.path or url.path.startswith('/tile/') else 'no-store')
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def file(self, name):
        kinds = {'js': 'text/javascript', 'jpg': 'image/jpeg', 'css': 'text/css', 'webm': 'video/webm'}
        try:
            with open(f'{self.server.folder}/s/{os.path.basename(name)}', 'rb') as f:
                return f.read(), kinds[name.rsplit('.', 1)[-1]]
        except OSError:
            return b'', 'text/plain'


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 256


if __name__ == '__main__':
    if sys.argv[1] == 'make':
        make(sys.argv[2])
    else:
        with Server(('127.0.0.1', PORT), Handler) as server:
            server.folder = sys.argv[2]
            server.serve_forever()
