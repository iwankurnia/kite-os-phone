"""kitemobile/motion.py against the protocol file, and against a small Wayland
server that speaks the wire format itself: what the client sends arrives as it
should, in order, and what the server says reaches the callbacks."""
import ctypes
import os
import socket
import struct
import threading
import xml.etree.ElementTree as ET

import pytest

gi = pytest.importorskip("gi")
try:
    import kitemobile
    motion = kitemobile._load("motion")
except (ImportError, ValueError) as e:
    pytest.skip(str(e), allow_module_level=True)

HERE = os.path.dirname(os.path.abspath(__file__))
XML = os.path.join(HERE, "..", "..", "kiteos", "src", "compositor", "protocols", "kite-motion-v1.xml")
LETTER = {"uint": "u", "int": "i", "new_id": "n", "object": "o", "string": "s", "fixed": "f", "fd": "h", "array": "a"}


def interface(name):
    return next(i for i in ET.parse(XML).getroot() if i.get("name") == name)


def table(node, kind):
    return tuple((m.get("name"), "".join(LETTER[a.get("type")] for a in m.findall("arg"))) for m in node.findall(kind))


def test_the_tables_are_the_protocols():
    surface = interface("kite_motion_surface_v1")
    assert table(surface, "request") == motion.REQUESTS
    assert table(surface, "event") == motion.EVENTS
    assert table(interface("kite_motion_manager_v1"), "request") == (("destroy", ""), ("get_surface", "no"))
    enums = {e.get("name"): {v.get("name"): int(v.get("value")) for v in e.findall("entry")} for e in surface.findall("enum")}
    assert enums["role"] == motion.ROLES and enums["page"] == motion.PAGES and enums["back"] == motion.BACKS
    assert enums["dismiss"] == {k: v for k, v in motion.DISMISS.items() if k != "all"}
    assert sorted(enums["reason"], key=enums["reason"].get) == list(motion.REASONS)
    assert sorted(enums["visibility"], key=enums["visibility"].get) == list(motion.VISIBILITY)


class Server(threading.Thread):
    """wl_display, a registry with wl_compositor and our manager, surfaces."""

    def __init__(self, offer=True):
        super().__init__(daemon=True)
        self.end, client = socket.socketpair(socket.AF_UNIX)
        self.client_fd = client.detach()
        self.offer, self.said, self.kinds = offer, [], {1: "wl_display"}
        self.motion = None
        self.got = threading.Condition()
        self.start()

    def send(self, thing, opcode, body=b""):
        self.end.sendall(struct.pack("<II", thing, (8 + len(body)) << 16 | opcode) + body)

    @staticmethod
    def string(text):
        raw = text.encode() + b"\0"
        return struct.pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)

    def run(self):
        data = b""
        while True:
            part = self.end.recv(4096)
            if not part:
                return
            data += part
            while len(data) >= 8:
                thing, word = struct.unpack("<II", data[:8])
                size = word >> 16
                if len(data) < size:
                    break
                self.handle(thing, word & 0xffff, data[8:size])
                data = data[size:]

    def handle(self, thing, opcode, body):
        kind = self.kinds.get(thing)
        words = struct.unpack("<%dI" % (len(body) // 4), body)
        if kind == "wl_display" and opcode == 0:            # sync
            self.send(words[0], 0, struct.pack("<I", 1))
            self.send(1, 1, struct.pack("<I", words[0]))
        elif kind == "wl_display":                          # get_registry
            self.kinds[words[0]] = "wl_registry"
            names = ["wl_compositor"] + (["kite_motion_manager_v1"] if self.offer else [])
            for i, name in enumerate(names):
                self.send(words[0], 0, struct.pack("<I", i + 1) + self.string(name) + struct.pack("<I", 1))
        elif kind == "wl_registry":                         # bind: name, interface, version, id
            self.kinds[words[-1]] = "wl_compositor" if words[0] == 1 else "manager"
        elif kind == "wl_compositor" and opcode == 0:
            self.kinds[words[0]] = "wl_surface"
        elif kind == "manager" and opcode == 1:
            self.motion = words[0]
            self.kinds[words[0]] = "motion"
            self.note(("get_surface", self.kinds.get(words[1])))
        elif kind == "motion":
            self.note((motion.REQUESTS[opcode][0], *words))
        elif kind == "wl_surface":
            self.note(("surface", opcode))

    def note(self, what):
        with self.got:
            self.said.append(what)
            self.got.notify_all()

    def wait(self, count):
        with self.got:
            assert self.got.wait_for(lambda: len(self.said) >= count, 5), self.said
            return list(self.said)


class Connection:
    def __init__(self, server):
        wl = self.wl = ctypes.CDLL("libwayland-client.so.0")
        for name, res, args in (("wl_display_connect_to_fd", ctypes.c_void_p, [ctypes.c_int]),
                                ("wl_display_roundtrip", ctypes.c_int, [ctypes.c_void_p]),
                                ("wl_display_flush", ctypes.c_int, [ctypes.c_void_p]),
                                ("wl_display_dispatch", ctypes.c_int, [ctypes.c_void_p]),
                                ("wl_display_get_error", ctypes.c_int, [ctypes.c_void_p])):
            getattr(wl, name).restype, getattr(wl, name).argtypes = res, args
        self.display = wl.wl_display_connect_to_fd(server.client_fd)
        self.client = motion.Client(self.display)

    def surface(self):
        """A wl_surface made by hand: registry, bind, create_surface."""
        wl, marshal = self.wl, self.client.marshal

        def address(name):
            return ctypes.c_void_p(ctypes.addressof(ctypes.c_void_p.in_dll(wl, name + "_interface")))
        u, p = ctypes.c_uint32, ctypes.c_void_p
        registry = marshal(p(self.display), u(1), address("wl_registry"), u(1), u(0), p(None))
        found = []
        listener = motion._RegistryListener(motion._GLOBAL(lambda _d, _r, name, what, _v: what == b"wl_compositor" and
                                                           found.append(name)), motion._REMOVE(lambda *_a: None))
        self.keep = listener
        wl.wl_proxy_add_listener(registry, ctypes.byref(listener), None)
        wl.wl_display_roundtrip(self.display)
        compositor = marshal(p(registry), u(0), address("wl_compositor"), u(1), u(0), u(found[0]),
                             ctypes.c_char_p(b"wl_compositor"), u(1), p(None))
        return marshal(p(compositor), u(0), address("wl_surface"), u(1), u(0), p(None))


def test_without_the_plug_in_nothing_is_there():
    server = Server(offer=False)
    connection = Connection(server)
    assert connection.client.manager is None
    assert connection.wl.wl_display_get_error(connection.display) == 0


def test_requests_arrive_in_order_and_events_come_back():
    server = Server()
    connection = Connection(server)
    client = connection.client
    assert client.manager
    heard = []
    listener = motion._SurfaceListener(
        motion._ONE(lambda _d, _p, v: heard.append(("page_done", v))), motion._ONE(lambda _d, _p, v: heard.append(("back", v))),
        motion._ONE(lambda _d, _p, v: heard.append(("dismissed", v))), motion._ONE(lambda _d, _p, v: heard.append(("visibility", v))),
        motion._FOUR(lambda _d, _p, *v: heard.append(("insets", *v))))
    surface = connection.surface()
    proxy = client.surface(surface, listener)
    client.send(proxy, "set_role", motion.ROLES["sheet"])
    client.send(proxy, "page", 7, motion.PAGES["push"])
    client.marshal(ctypes.c_void_p(surface), ctypes.c_uint32(6), ctypes.c_void_p(None), ctypes.c_uint32(1),
                   ctypes.c_uint32(0))                      # wl_surface.commit, on the same connection
    client.send(proxy, "set_back", motion.BACKS["page"])
    client.send(proxy, "set_page_colour", 0xF3F3F3)
    client.send(proxy, "follow_finger")
    connection.wl.wl_display_flush(connection.display)
    assert server.wait(7) == [("get_surface", "wl_surface"), ("set_role", 1), ("page", 7, 0), ("surface", 6),
                              ("set_back", 1), ("set_page_colour", 0xF3F3F3), ("follow_finger",)]
    server.send(server.motion, 0, struct.pack("<I", 7))
    server.send(server.motion, 1, struct.pack("<I", 3))
    server.send(server.motion, 2, struct.pack("<I", 0))
    server.send(server.motion, 3, struct.pack("<I", 2))
    server.send(server.motion, 4, struct.pack("<iiii", 36, 0, 24, 0))
    connection.wl.wl_display_roundtrip(connection.display)
    assert heard == [("page_done", 7), ("back", 3), ("dismissed", 0), ("visibility", 2), ("insets", 36, 0, 24, 0)]
    client.send(proxy, "destroy")
    connection.wl.wl_display_flush(connection.display)
    assert server.wait(8)[-1] == ("destroy",)
    assert connection.wl.wl_display_get_error(connection.display) == 0
