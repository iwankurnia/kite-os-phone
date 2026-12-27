#!/usr/bin/env python3
"""The page that a hotel's Wi-Fi shows before it lets anybody through: whatever page is asked for, the answer is this one's address."""
import http.server

PAGE = b"<!doctype html><title>Harbour Hotel</title><meta name=viewport content='width=device-width'><h1>Welcome aboard</h1><p>Read and agree.</p>"


class Door(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        with open("/run/kite-test/door.log", "a") as log:
            log.write("%s %s %s\n" % (self.client_address[0], self.headers.get("Host"), self.path))
        if self.path.startswith("/welcome"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(PAGE)))
            self.end_headers()
            self.wfile.write(PAGE)
        else:
            self.send_response(302)
            self.send_header("Location", "http://192.168.77.1:8081/welcome")
            self.send_header("Content-Length", "0")
            self.end_headers()


http.server.ThreadingHTTPServer(("", 8081), Door).serve_forever()
