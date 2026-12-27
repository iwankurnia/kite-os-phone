#!/usr/bin/python3
"""A small web proxy on port 3128 that writes down what it is asked for: proxy.py LOG"""
import http.server
import sys
import urllib.request


class Proxy(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open(sys.argv[1], "a", encoding="utf-8") as f:
            f.write(self.path + "\n")
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(self.path, timeout=20) as answer:
                body, kind = answer.read(), answer.headers.get("Content-Type", "text/html")
            self.send_response(200)
        except OSError as e:
            body, kind = str(e).encode(), "text/plain"
            self.send_response(502)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


http.server.ThreadingHTTPServer(("0.0.0.0", 3128), Proxy).serve_forever()
