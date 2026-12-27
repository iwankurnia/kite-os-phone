"""The hotel: every address leads to its page until somebody accepts. What it
is asked goes to /tmp/hotel.log; /tmp/hotel-mode says "portal", "open" or
"dead" (the way out is cut: no answer from the internet)."""
import http.server
import time

HOST = "login.hotel.test"


def mode():
    with open("/tmp/hotel-mode") as f:
        return f.read().strip()


class Hotel(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        host, now = self.headers.get("Host", ""), mode()
        with open("/tmp/hotel.log", "a") as f:
            f.write("%.1f %s %s %s %d\n" % (time.time(), now, host, self.path, len(str(self.headers))))
        if host == HOST:
            if self.path == "/accept":
                with open("/tmp/hotel-mode", "w") as f:
                    f.write("open")
            return self.answer(200, b"<title>Hotel</title><h1>Welcome</h1><a href=/accept>Accept</a>")
        if now == "portal":
            return self.answer(302, b"", ("Location", "http://%s/welcome" % HOST))
        if now == "dead":
            self.close_connection = True                # cut off without a word
            return None
        self.answer(200, b"NetworkManager is online\n", ("X-NetworkManager-Status", "online"))

    def answer(self, code, body, *headers):
        self.send_response(code)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


http.server.ThreadingHTTPServer(("10.9.0.1", 80), Hotel).serve_forever()
