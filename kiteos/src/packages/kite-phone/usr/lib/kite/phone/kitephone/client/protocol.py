"""The server-to-client side of scrcpy 5.0.1's protocol (doc/develop.md;
server Streamer.java and DesktopConnection.java; client demuxer.c,
server.c device_read_info, device_msg.c), and the sockets it runs on.

  video socket:   dummy byte (tunnel forward only), device name (64 bytes),
                  codec id (4), session header (12), then packets: a 12-byte
                  header and its payload, or another 12-byte session header
  control socket: device messages (clipboard, clipboard ack, UHID output)

Follows kite-phone-mac's StreamProtocol.swift, with the socket steps of
StreamSession.swift and Socket.swift (connect_video, read_video_start).
"""
import socket
import struct
import time
from collections import namedtuple

DEVICE_NAME_LENGTH = 64         # DEVICE_NAME_FIELD_LENGTH
HEADER_SIZE = 12                # SC_PACKET_HEADER_SIZE

# Streamer.PACKET_FLAG_* / demuxer.c SC_PACKET_FLAG_*
FLAG_SESSION = 1 << 63
FLAG_CONFIG = 1 << 62
FLAG_KEY_FRAME = 1 << 61
PTS_MASK = FLAG_KEY_FRAME - 1

# Codec ids: the name in ASCII (demuxer.c SC_CODEC_ID_*).
CODEC_ID_H264 = 0x68323634      # "h264"
CODEC_ID_H265 = 0x68323635      # "h265"
CODEC_ID_AV1 = 0x00617631       # "av1"

# What codec_id() says
CODEC_H264 = "h264"
CODEC_H265 = "h265"
CODEC_DISABLED = "disabled"                     # 0: the device could not capture
CODEC_CONFIGURATION_ERROR = "configuration-error"   # 1: stop
CODEC_UNSUPPORTED = "unsupported"

# server.c: 100 attempts 100 ms apart to reach the server behind the tunnel
CONNECT_ATTEMPTS = 100
CONNECT_DELAY = 0.1
# how long the dummy byte and the device name may take
DUMMY_BYTE_TIMEOUT = 5.0
DEVICE_INFO_TIMEOUT = 10.0

# A new video session: the frame size (a new display size, a rotation);
# client_resized: the size follows a RESIZE_DISPLAY of ours.
SessionHeader = namedtuple("SessionHeader", "width height client_resized")
# A media packet of SIZE bytes; config: codec configuration (SPS/PPS...),
# no picture of its own. PTS in microseconds (0 for config packets).
MediaHeader = namedtuple("MediaHeader", "pts config key_frame size")
# What read_video_start() found.
VideoStart = namedtuple("VideoStart", "device_name codec width height")

# Device messages (DeviceMessageWriter.java / device_msg.c)
Clipboard = namedtuple("Clipboard", "text")
AckClipboard = namedtuple("AckClipboard", "sequence")
UhidOutput = namedtuple("UhidOutput", "id data")
DEVICE_MSG_TYPE_CLIPBOARD = 0
DEVICE_MSG_TYPE_ACK_CLIPBOARD = 1
DEVICE_MSG_TYPE_UHID_OUTPUT = 2
DEVICE_MSG_MAX_SIZE = 1 << 18


class ProtocolError(Exception):
    """The stream cannot be followed: the message is in scrcpy's words."""


def be32(b, i=0):
    return struct.unpack_from(">I", b, i)[0]


def be64(b, i=0):
    return struct.unpack_from(">Q", b, i)[0]


def device_name(field):
    """The device name field: UTF-8 up to the first NUL (zero padded)."""
    field = bytes(field[:DEVICE_NAME_LENGTH])
    end = field.find(b"\0")
    return (field if end < 0 else field[:end]).decode("utf-8", "replace")


def codec_id(value):
    """The 4-byte codec id as one of the CODEC_* names."""
    return {0: CODEC_DISABLED, 1: CODEC_CONFIGURATION_ERROR,
            CODEC_ID_H264: CODEC_H264, CODEC_ID_H265: CODEC_H265}.get(value, CODEC_UNSUPPORTED)


def parse_header(b):
    """sc_demuxer_recv_header with sc_demuxer_parse_session /
    sc_demuxer_recv_packet: a SessionHeader or a MediaHeader, or None for
    fewer than 12 bytes."""
    if len(b) < HEADER_SIZE:
        return None
    if b[0] & 0x80:
        return SessionHeader(be32(b, 4), be32(b, 8), bool(b[3] & 1))
    pts_flags = be64(b, 0)
    config = bool(pts_flags & FLAG_CONFIG)
    return MediaHeader(0 if config else pts_flags & PTS_MASK, config,
                       bool(pts_flags & FLAG_KEY_FRAME), be32(b, 8))


def parse_device_message(b):
    """sc_device_msg_deserialize: (message, bytes used), or (None, 0) when
    B does not hold a whole message yet. An unknown type raises
    ProtocolError: the stream cannot be followed any more (scrcpy stops
    reading)."""
    if not b:
        return None, 0
    t = b[0]
    if t == DEVICE_MSG_TYPE_CLIPBOARD:
        if len(b) < 5:
            return None, 0
        n = be32(b, 1)
        if n > len(b) - 5:
            return None, 0
        return Clipboard(bytes(b[5:5 + n]).decode("utf-8", "replace")), 5 + n
    if t == DEVICE_MSG_TYPE_ACK_CLIPBOARD:
        if len(b) < 9:
            return None, 0
        return AckClipboard(be64(b, 1)), 9
    if t == DEVICE_MSG_TYPE_UHID_OUTPUT:
        if len(b) < 5:
            return None, 0
        uid, n = struct.unpack_from(">HH", b, 1)
        if n > len(b) - 5:
            return None, 0
        return UhidOutput(uid, bytes(b[5:5 + n])), 5 + n
    raise ProtocolError("Unknown device message type: %d" % t)


class DeviceMessageReader:
    """receiver.c: the control socket's bytes as they come, as messages.
    They are only read so the socket never fills up (with
    clipboard_autosync=false the server sends a clipboard only when asked)."""

    def __init__(self):
        self.buffer = bytearray()

    def feed(self, chunk):
        """The whole messages CHUNK completes; ProtocolError on an unknown
        type or a message larger than scrcpy allows."""
        self.buffer += chunk
        out = []
        while self.buffer:
            msg, used = parse_device_message(self.buffer)
            if msg is None:
                break
            del self.buffer[:used]
            out.append(msg)
        if len(self.buffer) > DEVICE_MSG_MAX_SIZE:
            raise ProtocolError("Device message too large")
        return out


# ------------------------------------------------------------- sockets --
def read_exact(sock, n):
    """Exactly N bytes, or None when the socket ends, fails or times out
    first (Socket.swift readExactly)."""
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except OSError:
            return None
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


def write_all(sock, data):
    """All of DATA, or False when the socket fails."""
    try:
        sock.sendall(data)
        return True
    except OSError:
        return False


def free_port():
    """A free local TCP port for the adb forward (Socket.swift freePort)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def connect(port, timeout=2.0):
    """A TCP connection to the forwarded port on this computer, or None."""
    try:
        s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError:
        return None
    s.settimeout(None)
    return s


def connect_video(port, attempts=CONNECT_ATTEMPTS, delay=CONNECT_DELAY, stopped=None, sleep=time.sleep):
    """server.c connect_to_server: the video socket, connected once the
    server's dummy byte arrives. adb accepts a connection on its forward
    even before the server listens (and then closes it), so every attempt
    reads the byte. STOPPED() -> True gives up early (the window closed,
    or the server's shell ended). None when every attempt failed."""
    for _ in range(attempts):
        if stopped and stopped():
            return None
        s = connect(port)
        if s is not None:
            s.settimeout(DUMMY_BYTE_TIMEOUT)
            if read_exact(s, 1) is not None:
                s.settimeout(None)
                return s
            s.close()
        sleep(delay)
    return None


def connect_control(port):
    """The control socket, connected after the video one on the same
    forwarded port, with Nagle off (key events go at once). None on error."""
    s = connect(port)
    if s is not None:
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    return s


def read_video_start(sock, info_timeout=DEVICE_INFO_TIMEOUT):
    """server.c device_read_info and the start of demuxer.c run_demuxer:
    the device name, the codec and the first session header, as a
    VideoStart. ProtocolError, in scrcpy's words, when any is missing or
    the stream is not one we can show."""
    sock.settimeout(info_timeout)
    field = read_exact(sock, DEVICE_NAME_LENGTH)
    if field is None:
        raise ProtocolError("Could not retrieve device information")
    sock.settimeout(None)
    raw = read_exact(sock, 4)
    if raw is None:
        raise ProtocolError("Demuxer 'video': stream disabled due to connection error")
    value = be32(raw)
    codec = codec_id(value)
    if codec == CODEC_DISABLED:
        raise ProtocolError("Demuxer 'video': stream explicitly disabled by the device")
    if codec == CODEC_CONFIGURATION_ERROR:
        raise ProtocolError("Demuxer 'video': stream configuration error on the device")
    if codec == CODEC_UNSUPPORTED:
        raise ProtocolError("Demuxer 'video': stream disabled due to unsupported codec 0x%x" % value)
    first = read_exact(sock, HEADER_SIZE)
    header = parse_header(first) if first else None
    if not isinstance(header, SessionHeader) or not header.width or not header.height:
        raise ProtocolError("Unexpected packet (not a session header)")
    return VideoStart(device_name(field), codec, header.width, header.height)


def read_packets(sock):
    """demuxer.c run_demuxer after the start: (SessionHeader, None) for a
    new session, (MediaHeader, payload) for a packet, until the socket
    ends. A packet of length 0 raises ProtocolError, as scrcpy stops there."""
    while True:
        raw = read_exact(sock, HEADER_SIZE)
        if raw is None:
            return
        header = parse_header(raw)
        if isinstance(header, SessionHeader):
            yield header, None
            continue
        if header.size == 0:
            raise ProtocolError("Invalid packet length: 0")
        payload = read_exact(sock, header.size)
        if payload is None:
            return
        yield header, payload
