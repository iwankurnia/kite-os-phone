"""Wi-Fi Display (Miracast) messages and parameters. Pure: no sockets, no
GLib, so every part is tested on its own.

    parser = RtspParser(); parser.feed(data) -> [Message, ...]
    request("GET_PARAMETER", URL_WFD, 3, body=m3_body())
    params = parse_parameters(body)           {"wfd_video_formats": "...", ...}
    sink = SinkCaps.from_parameters(params)
    choice = choose(sink, battery_saver=False)
    m4_body(choice, sink, "192.168.49.1", sink.rtp_ports)

The tables and the message order follow the Wi-Fi Display Technical
Specification (v2.1, section 5 and 6) and what Windows, Android and GNOME
Network Displays do in practice. Sinks are loose: line ends may be LF only,
header names any case, parameters in any order, and keys we never asked for
appear; none of that may break parsing.
"""
import collections
import re

RTSP_PORT = 7236
URL_WFD = "rtsp://localhost/wfd1.0"
URL_STREAM = "rtsp://localhost/wfd1.0/streamid=0"
PUBLIC = "org.wfa.wfd1.0, SETUP, TEARDOWN, PLAY, PAUSE, GET_PARAMETER, SET_PARAMETER"
SESSION_TIMEOUT = 30           # seconds, as the specification suggests
KEEPALIVE = 25                 # M16 is sent this often while playing

# Our own WFD information element for NetworkManager (wifi-p2p.wfd-ies):
# sub-element 0 (device information), length 6: a source with a session
# available (0x0090), RTSP control port 7236 (0x1c44), 200 Mbit/s (0x00c8).
SOURCE_IES = bytes.fromhex("000006" "0090" "1c44" "00c8")

# H.264 profiles and levels as the bit fields of wfd_video_formats.
PROFILE_CBP = 0x01
PROFILE_CHP = 0x02
LEVELS = {0x01: "3.1", 0x02: "3.2", 0x04: "4", 0x08: "4.1", 0x10: "4.2"}

# (width, height, frames per second, interlaced) by bit, per table.
CEA = [(640, 480, 60, False), (720, 480, 60, False), (720, 480, 60, True), (720, 576, 50, False),
       (720, 576, 50, True), (1280, 720, 30, False), (1280, 720, 60, False), (1920, 1080, 30, False),
       (1920, 1080, 60, False), (1920, 1080, 60, True), (1280, 720, 25, False), (1280, 720, 50, False),
       (1920, 1080, 25, False), (1920, 1080, 50, False), (1920, 1080, 50, True), (1280, 720, 24, False),
       (1920, 1080, 24, False)]
VESA = [(800, 600, 30, False), (800, 600, 60, False), (1024, 768, 30, False), (1024, 768, 60, False),
        (1152, 864, 30, False), (1152, 864, 60, False), (1280, 768, 30, False), (1280, 768, 60, False),
        (1280, 800, 30, False), (1280, 800, 60, False), (1360, 768, 30, False), (1360, 768, 60, False),
        (1366, 768, 30, False), (1366, 768, 60, False), (1280, 1024, 30, False), (1280, 1024, 60, False),
        (1400, 1050, 30, False), (1400, 1050, 60, False), (1440, 900, 30, False), (1440, 900, 60, False),
        (1600, 900, 30, False), (1600, 900, 60, False), (1600, 1200, 30, False), (1600, 1200, 60, False),
        (1680, 1024, 30, False), (1680, 1024, 60, False), (1680, 1050, 30, False), (1680, 1050, 60, False),
        (1920, 1200, 30, False), (1920, 1200, 60, False)]
HH = [(800, 480, 30, False), (800, 480, 60, False), (854, 480, 30, False), (854, 480, 60, False),
      (864, 480, 30, False), (864, 480, 60, False), (640, 360, 30, False), (640, 360, 60, False),
      (960, 540, 30, False), (960, 540, 60, False), (848, 480, 30, False), (848, 480, 60, False)]
TABLES = {0: CEA, 1: HH, 2: VESA}

# What we cast, best first: CEA bit numbers. 1080p30 normally, 720p30 in
# Battery saver (a quarter less to capture, scale and encode), and the one
# mode every sink must take, 640x480p60.
CEA_1080P30, CEA_720P30, CEA_480P60 = 7, 5, 0
PREFERENCE = (CEA_1080P30, CEA_720P30, CEA_480P60)
PREFERENCE_SAVER = (CEA_720P30, CEA_1080P30, CEA_480P60)

# What M3 asks. Only what sinks answer in practice (GNOME Network Displays'
# list plus the connector type): a sink may answer "none" for any of them.
M3_PARAMETERS = ("wfd_video_formats", "wfd_audio_codecs", "wfd_client_rtp_ports", "wfd_display_edid",
                 "wfd_connector_type", "wfd_idr_request_capability", "microsoft_cursor")


class ProtocolError(ValueError):
    pass


# ------------------------------------------------------------------ RTSP --
class Message:
    """One RTSP message: a request (method, uri) or a response (status,
    reason). Header names are kept as sent; get() ignores their case."""

    def __init__(self, method=None, uri=None, status=None, reason="", headers=None, body=""):
        self.method, self.uri = method, uri
        self.status, self.reason = status, reason
        self.headers = list(headers or [])
        self.body = body

    @property
    def is_request(self):
        return self.method is not None

    def get(self, name, default=None):
        name = name.lower()
        for key, value in self.headers:
            if key.lower() == name:
                return value
        return default

    @property
    def cseq(self):
        try:
            return int((self.get("CSeq") or "").strip())
        except ValueError:
            return None

    def __repr__(self):
        if self.is_request:
            return "<%s %s CSeq %s>" % (self.method, self.uri, self.cseq)
        return "<%s %s CSeq %s>" % (self.status, self.reason, self.cseq)


def _encode(first, headers, body):
    body = body or ""
    data = body.encode("utf-8")
    lines = [first] + ["%s: %s" % kv for kv in headers]
    if data:
        lines.append("Content-Length: %d" % len(data))
    return ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + data


def request(method, uri, cseq, headers=(), body=""):
    """A request as bytes. A body gets Content-Type text/parameters unless
    HEADERS name one."""
    hdrs = [("CSeq", str(cseq))] + list(headers)
    if body and not any(k.lower() == "content-type" for k, _ in hdrs):
        hdrs.append(("Content-Type", "text/parameters"))
    return _encode("%s %s RTSP/1.0" % (method, uri), hdrs, body)


REASONS = {200: "OK", 400: "Bad Request", 404: "Not Found", 405: "Method Not Allowed",
           454: "Session Not Found", 455: "Method Not Valid In This State", 461: "Unsupported Transport",
           501: "Not Implemented", 551: "Option not supported"}


def response(status, cseq, headers=(), body=""):
    hdrs = [("CSeq", str(cseq))] + list(headers)
    if body and not any(k.lower() == "content-type" for k, _ in hdrs):
        hdrs.append(("Content-Type", "text/parameters"))
    return _encode("RTSP/1.0 %d %s" % (status, REASONS.get(status, "Unknown")), hdrs, body)


class RtspParser:
    """Bytes in, whole messages out. Copes with LF-only line ends, any case
    in header names, extra headers, and a body split over several reads.
    MAX bounds a message so a confused peer cannot fill the memory."""
    MAX = 64 * 1024

    def __init__(self):
        self.buf = b""

    def feed(self, data):
        self.buf += data
        out = []
        while True:
            msg = self._one()
            if msg is None:
                break
            out.append(msg)
        if len(self.buf) > self.MAX:
            self.buf = b""
            raise ProtocolError("message too long")
        return out

    def _one(self):
        # Interleaved RTP/RTCP ($ framing) is not used by WFD; skip blank lines.
        while self.buf[:2] == b"\r\n" or self.buf[:1] == b"\n":
            self.buf = self.buf[2:] if self.buf[:2] == b"\r\n" else self.buf[1:]
        m = re.search(rb"\r?\n\r?\n", self.buf)
        if not m:
            return None
        head = self.buf[:m.start()].decode("utf-8", "replace")
        rest = self.buf[m.end():]
        lines = [line.rstrip("\r") for line in head.split("\n")]
        headers = []
        for line in lines[1:]:
            if not line.strip():
                continue
            if line[0] in " \t" and headers:             # folded header line
                key, value = headers[-1]
                headers[-1] = (key, value + " " + line.strip())
                continue
            key, sep, value = line.partition(":")
            if sep:
                headers.append((key.strip(), value.strip()))
        length = 0
        for key, value in headers:
            if key.lower() == "content-length":
                try:
                    length = max(0, int(value))
                except ValueError:
                    raise ProtocolError("bad Content-Length: %r" % value)
        if len(rest) < length:
            return None
        body = rest[:length].decode("utf-8", "replace")
        self.buf = rest[length:]
        first = lines[0].strip()
        parts = first.split(None, 2)
        if first.upper().startswith("RTSP/"):
            try:
                status = int(parts[1])
            except (IndexError, ValueError):
                raise ProtocolError("bad status line: %r" % first)
            return Message(status=status, reason=parts[2] if len(parts) > 2 else "", headers=headers, body=body)
        if len(parts) < 2:
            raise ProtocolError("bad request line: %r" % first)
        return Message(method=parts[0].upper(), uri=parts[1], headers=headers, body=body)


# ------------------------------------------------------------ parameters --
def parse_parameters(body):
    """'key: value' lines of a text/parameters body into {key: value}; key
    names lower case. Lines without a colon are names alone (a GET_PARAMETER
    request) and map to None."""
    out = collections.OrderedDict()
    for raw in (body or "").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        key, sep, value = line.partition(":")
        out[key.strip().lower()] = value.strip() if sep else None
    return out


def m3_body():
    return "".join("%s\r\n" % name for name in M3_PARAMETERS)


def _hex(token):
    return int(token, 16)


VideoCodec = collections.namedtuple("VideoCodec", "profile level cea vesa hh latency min_slice slice_enc "
                                                  "frame_rate_control max_h max_v")


def parse_video_formats(value):
    """(native, preferred, [VideoCodec]) from a wfd_video_formats value;
    None for "none". Codecs that cannot be read are left out; ProtocolError
    when nothing usable is there."""
    value = (value or "").strip()
    if not value or value.lower() == "none":
        return None
    parts = value.split(None, 2)
    if len(parts) < 3:
        raise ProtocolError("wfd_video_formats too short: %r" % value)
    try:
        native, preferred = _hex(parts[0]), _hex(parts[1])
    except ValueError:
        raise ProtocolError("wfd_video_formats: bad native: %r" % value)
    codecs = []
    for desc in parts[2].split(","):
        tok = desc.split()
        if len(tok) < 9:
            continue
        try:
            profile, level = _hex(tok[0]), _hex(tok[1])
            cea, vesa, hh = _hex(tok[2]), _hex(tok[3]), _hex(tok[4])
            latency, min_slice, slice_enc, frc = _hex(tok[5]), _hex(tok[6]), _hex(tok[7]), _hex(tok[8])
        except ValueError:
            continue
        max_h = tok[9] if len(tok) > 9 else "none"
        max_v = tok[10] if len(tok) > 10 else "none"
        if not profile & (PROFILE_CBP | PROFILE_CHP):
            continue
        codecs.append(VideoCodec(profile, level, cea, vesa, hh, latency, min_slice, slice_enc, frc, max_h, max_v))
    if not codecs:
        raise ProtocolError("wfd_video_formats: no H.264 profile we know: %r" % value)
    return native, preferred, codecs


def native_mode(native):
    """The sink's native resolution from the 'native' byte: (w, h, fps,
    interlaced) or None."""
    table = TABLES.get(native & 0x07)
    index = native >> 3
    if table is None or index >= len(table):
        return None
    return table[index]


AudioCodec = collections.namedtuple("AudioCodec", "name modes latency")


def parse_audio_codecs(value):
    """[AudioCodec] from a wfd_audio_codecs value ('LPCM 00000003 00, AAC
    00000001 00'); [] for none or anything unreadable."""
    out = []
    value = (value or "").strip()
    if not value or value.lower() == "none":
        return out
    for desc in value.split(","):
        tok = desc.split()
        if len(tok) < 2:
            continue
        try:
            modes = _hex(tok[1])
            latency = _hex(tok[2]) if len(tok) > 2 else 0
        except ValueError:
            continue
        out.append(AudioCodec(tok[0].upper(), modes, latency))
    return out


def parse_rtp_ports(value):
    """(rtp port 0, rtp port 1) from 'RTP/AVP/UDP;unicast 19000 0
    mode=play'; None when it is not that."""
    tok = (value or "").split()
    if len(tok) < 3 or not tok[0].upper().startswith("RTP/AVP/UDP"):
        return None
    try:
        p0, p1 = int(tok[1]), int(tok[2])
    except ValueError:
        return None
    if not 0 < p0 < 65536 or not 0 <= p1 < 65536:
        return None
    return p0, p1


def parse_transport(value):
    """The client_port range from a SETUP Transport header: (first, last
    or None); None when the header has none."""
    m = re.search(r"client_port=(\d+)(?:-(\d+))?", value or "")
    if not m:
        return None
    first = int(m.group(1))
    last = int(m.group(2)) if m.group(2) else None
    return (first, last) if 0 < first < 65536 else None


class SinkCaps:
    """What a sink told us in M3."""

    def __init__(self, native=None, codecs=None, audio=None, rtp_ports=None, idr=False, params=None):
        self.native = native
        self.codecs = codecs or []
        self.audio = audio or []
        self.rtp_ports = rtp_ports
        self.idr = idr
        self.params = params or {}

    @classmethod
    def from_parameters(cls, params):
        video = params.get("wfd_video_formats")
        if video is None:
            # Not answered at all: the specification's mandatory mode.
            native, codecs = 0, [VideoCodec(PROFILE_CBP, 0x01, 1 << CEA_480P60, 0, 0, 0, 0, 0, 0, "none", "none")]
        else:
            parsed = parse_video_formats(video)
            if parsed is None:
                raise ProtocolError("the display takes no video")
            native, _preferred, codecs = parsed
        return cls(native=native, codecs=codecs, audio=parse_audio_codecs(params.get("wfd_audio_codecs")),
                   rtp_ports=parse_rtp_ports(params.get("wfd_client_rtp_ports")),
                   idr=(params.get("wfd_idr_request_capability") or "").strip() == "1", params=params)

    def aac(self):
        """AAC LC 48 kHz stereo (mode bit 0) offered?"""
        return any(a.name == "AAC" and a.modes & 0x1 for a in self.audio)

    def cea_bits(self):
        bits = 0
        for c in self.codecs:
            bits |= c.cea
        return bits


Choice = collections.namedtuple("Choice", "cea_bit width height fps profile level codec audio")


def choose(sink, battery_saver=False):
    """The mode to cast: 1080p30 when the sink lists it, else 720p30, else
    640x480p60 (which every sink must take); 720p30 first in Battery saver.
    Our stream is always Constrained Baseline (no CABAC, no B-frames, one
    slice); a sink that lists only Constrained High decodes it too, so the
    M4 then names CHP. The level is the sink's own for that profile."""
    order = PREFERENCE_SAVER if battery_saver else PREFERENCE
    for bit in order:
        for want in (PROFILE_CBP, PROFILE_CHP):
            for c in sorted(sink.codecs, key=lambda c: -c.level):
                if c.profile & want and (c.cea >> bit) & 1:
                    w, h, fps, _ = CEA[bit]
                    return Choice(bit, w, h, fps, want, _top_bit(c.level) or 0x01, c, sink.aac())
    # No CEA bit we can use (a sink listing only VESA/HH modes): the
    # mandatory mode with the first codec, which every sink must accept.
    c = sink.codecs[0]
    want = PROFILE_CBP if c.profile & PROFILE_CBP else PROFILE_CHP
    w, h, fps, _ = CEA[CEA_480P60]
    return Choice(CEA_480P60, w, h, fps, want, _top_bit(c.level) or 0x01, c, sink.aac())


def _top_bit(value):
    bit = 0
    while value >> (bit + 1):
        bit += 1
    return (1 << bit) if value else 0


def video_descriptor(choice):
    """'00 00 PP LL CCCCCCCC VVVVVVVV HHHHHHHH LL SSSS SSSS FF none none':
    native and preferred 0, our profile and the sink's level, the one
    chosen CEA bit, the sink's latency and minimum slice size, slice
    encoding 0 (one slice), and frame skipping only if the sink allows it."""
    c = choice.codec
    return "00 00 %02X %02X %08X %08X %08X %02X %04X %04X %02X none none" % (
        choice.profile, choice.level, 1 << choice.cea_bit, 0, 0, c.latency & 0xFF,
        c.min_slice & 0xFFFF, 0, c.frame_rate_control & 0x01)


def presentation_url(local_ip):
    return "rtsp://%s/wfd1.0/streamid=0 none" % local_ip


def m4_body(choice, local_ip, rtp_ports):
    """SET_PARAMETER M4: the chosen video mode, AAC when the sink takes it
    (otherwise no sound is sent and it stays on this computer), where the
    stream is, and the sink's RTP port."""
    p0, p1 = rtp_ports or (19000, 0)
    lines = ["wfd_video_formats: %s" % video_descriptor(choice)]
    if choice.audio:
        lines.append("wfd_audio_codecs: AAC 00000001 00")
    lines.append("wfd_presentation_URL: %s" % presentation_url(local_ip))
    lines.append("wfd_client_rtp_ports: RTP/AVP/UDP;unicast %d %d mode=play" % (p0, p1))
    return "".join(line + "\r\n" for line in lines)


def trigger_body(method):
    return "wfd_trigger_method: %s\r\n" % method


# -------------------------------------------------- Wi-Fi Direct peers --
DEVICE_TYPES = {0: "source", 1: "primary-sink", 2: "secondary-sink", 3: "dual-role"}


def parse_wfd_ies(data):
    """A peer's WFD information elements (NM's wfd-ies, the sub-elements
    without the vendor header): the device information sub-element as
    {"type", "available", "port", "throughput"}, or None if absent."""
    data = bytes(data or b"")
    i = 0
    while i + 3 <= len(data):
        sub_id, length = data[i], (data[i + 1] << 8) | data[i + 2]
        body = data[i + 3:i + 3 + length]
        if len(body) < length:
            return None
        if sub_id == 0 and length >= 6:
            info = (body[0] << 8) | body[1]
            return {"type": DEVICE_TYPES[info & 0x3], "available": ((info >> 4) & 0x3) == 1,
                    "port": (body[2] << 8) | body[3], "throughput": (body[4] << 8) | body[5]}
        i += 3 + length
    return None


def is_display(data):
    """A peer we can cast to: its WFD information says sink or dual-role.
    Information we cannot read counts as a display (better a row that
    fails to connect than a TV that never shows)."""
    if not data:
        return False
    info = parse_wfd_ies(data)
    return info is None or info["type"] != "source"
