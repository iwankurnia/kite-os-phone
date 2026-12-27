"""KiteOS Phone's own scrcpy client, the protocol half (kitephone.client):
control messages byte for byte against scrcpy 5.0.1's own tests
(app/tests/test_control_msg_serialize.c, ControlMessageReaderTest.java),
the video socket's headers, device messages, the server's command line,
scrcpy's options as a request, keys, and coordinates. Ported from
kite-phone-mac's KitePhoneStreamTests. No phone, adb or GTK needed."""
import os
import socket
import struct
import sys
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PHONE = os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone")
sys.path.insert(0, PHONE)

from kitephone import sessions  # noqa: E402
from kitephone.client import android, control, geometry, protocol, server  # noqa: E402
from kitephone.client.android import Key, KeyAction, Meta, MotionAction, MotionButton  # noqa: E402
from kitephone.client.control import Position  # noqa: E402

ENC = sessions.ENCODER_OPTIONS


def raises(exc, fn, *a, **kw):
    try:
        fn(*a, **kw)
    except exc:
        return True
    return False


# ------------------------------------------------------------ control messages --
def test_inject_keycode():
    # test_serialize_inject_keycode: UP, ENTER, repeat 5, SHIFT_ON | SHIFT_LEFT_ON
    m = control.inject_keycode(KeyAction.UP, Key.ENTER, 5, Meta.SHIFT_ON | Meta.SHIFT_LEFT_ON)
    assert m == bytes([0x00, 0x01, 0x00, 0x00, 0x00, 0x42, 0x00, 0x00, 0x00, 0x05, 0x00, 0x00, 0x00, 0x41])


def test_inject_keycode_ctrl_as_the_server_reads_it():
    m = control.inject_keycode(KeyAction.UP, 66, 5, Meta.CTRL_ON)
    assert m == bytes([0x00, 0x01, 0, 0, 0, 66, 0, 0, 0, 5, 0x00, 0x00, 0x10, 0x00])


def test_inject_text():
    assert control.inject_text("hello, world!") == bytes([0x01, 0, 0, 0, 0x0d]) + b"hello, world!"


def test_inject_text_long_is_cut_at_300():
    b = control.inject_text("a" * 400)
    assert len(b) == 5 + 300
    assert b[:5] == bytes([0x01, 0x00, 0x00, 0x01, 0x2c])
    assert set(b[5:]) == {ord("a")}


def test_inject_text_cut_keeps_whole_characters_and_stops_at_nul():
    b = control.inject_text("a" * 299 + "é")        # 301 bytes: the é does not fit
    assert b[1:5] == struct.pack(">I", 299)
    assert control.inject_text("ab\0cd") == bytes([0x01, 0, 0, 0, 2]) + b"ab"    # C strlen


def test_inject_touch():
    # test_serialize_inject_touch_event
    m = control.inject_touch(MotionAction.DOWN, 0x1234567887654321, Position(100, 200, 1080, 1920),
                             1.0, MotionButton.PRIMARY, MotionButton.PRIMARY)
    assert m == bytes([
        0x02, 0x00,
        0x12, 0x34, 0x56, 0x78, 0x87, 0x65, 0x43, 0x21,
        0x00, 0x00, 0x00, 0x64, 0x00, 0x00, 0x00, 0xc8,
        0x04, 0x38, 0x07, 0x80,
        0xff, 0xff,
        0x00, 0x00, 0x00, 0x01,
        0x00, 0x00, 0x00, 0x01,
    ])


def test_inject_touch_mouse_pointer_and_released_pressure():
    m = control.inject_touch(MotionAction.UP, control.POINTER_ID_MOUSE, Position(-5, 7, 10, 20),
                             0.0, MotionButton.PRIMARY, 0)
    assert len(m) == 32
    assert m[2:10] == b"\xff" * 8
    assert m[10:14] == bytes([0xff, 0xff, 0xff, 0xfb])         # -5, two's complement
    assert m[22:24] == b"\x00\x00"
    # a negative pointer id is sent as its u64 (Java's -42)
    assert control.inject_touch(0, -42, Position(0, 0, 1, 1), 1.0)[2:10] == struct.pack(">q", -42)


def test_inject_scroll():
    # test_serialize_inject_scroll_event: 16 -> 0x7FFF, -16 -> 0x8000
    m = control.inject_scroll(Position(260, 1026, 1080, 1920), 16, -16, 1)
    assert m == bytes([
        0x03,
        0x00, 0x00, 0x01, 0x04, 0x00, 0x00, 0x04, 0x02,
        0x04, 0x38, 0x07, 0x80,
        0x7F, 0xFF,
        0x80, 0x00,
        0x00, 0x00, 0x00, 0x01,
    ])


def test_scroll_one_notch_and_clamping():
    m = control.inject_scroll(Position(0, 0, 1, 1), 0, 1, 0)
    assert m[13:17] == bytes([0x00, 0x00, 0x08, 0x00])
    big = control.inject_scroll(Position(0, 0, 1, 1), -100, 100, 0)
    assert big[13:17] == bytes([0x80, 0x00, 0x7F, 0xFF])
    assert len(control.inject_scroll(Position(0, 0, 1, 1), float("inf"), float("nan"))) == 21


def test_back_or_screen_on():
    assert control.back_or_screen_on(KeyAction.UP) == bytes([0x04, 0x01])
    assert control.back_or_screen_on(KeyAction.DOWN) == bytes([0x04, 0x00])


def test_empty_messages():
    assert control.expand_notification_panel() == bytes([0x05])
    assert control.expand_settings_panel() == bytes([0x06])
    assert control.collapse_panels() == bytes([0x07])
    assert control.rotate_device() == bytes([0x0B])
    assert control.open_hard_keyboard_settings() == bytes([0x0F])
    assert control.reset_video() == bytes([0x11])


def test_get_clipboard():
    assert control.get_clipboard(control.COPY_KEY_COPY) == bytes([0x08, 0x01])


def test_set_clipboard():
    m = control.set_clipboard(0x0102030405060708, "hello, world!", True)
    assert m == bytes([0x09, 1, 2, 3, 4, 5, 6, 7, 8, 1, 0, 0, 0, 0x0d]) + b"hello, world!"


def test_set_clipboard_utf8_as_the_server_reads_it():
    b = control.set_clipboard(0x0102030405060708, "testé", True)
    assert b[10:14] == bytes([0, 0, 0, 6])
    assert b[14:].decode("utf-8") == "testé"


def test_set_clipboard_long_fills_the_message():
    b = control.set_clipboard(1, "a" * (control.CLIPBOARD_TEXT_MAX_LENGTH + 10), False)
    assert len(b) == control.MAX_SIZE
    assert b[10:14] == struct.pack(">I", control.CLIPBOARD_TEXT_MAX_LENGTH)


def test_set_display_power():
    assert control.set_display_power(True) == bytes([0x0A, 0x01])
    assert control.set_display_power(False) == bytes([0x0A, 0x00])


def test_start_app():
    assert control.start_app("firefox") == bytes([0x10, 7]) + b"firefox"
    assert control.start_app("+com.example.app") == bytes([0x10, 16]) + b"+com.example.app"
    assert control.start_app("a" * 300)[1] == 255


def test_resize_display():
    assert control.resize_display(1920, 1080) == bytes([0x15, 0x07, 0x80, 0x04, 0x38])


def test_scan_file():
    assert control.scan_file("/sdcard/Download") == bytes([0x16, 0, 0, 0, 0x10]) + b"/sdcard/Download"


def test_fixed_point():
    assert control.float_to_u16fp(1) == 0xffff
    assert control.float_to_u16fp(0) == 0
    assert control.float_to_u16fp(0.5) == 0x8000
    assert control.float_to_i16fp(1) == 0x7fff
    assert control.float_to_i16fp(-1) == -0x8000
    assert control.float_to_i16fp(0) == 0
    # as a C float: 0.3f * 65536 = 19660.8008 -> 19660
    assert control.float_to_u16fp(0.3) == 19660


def test_utf8_truncation_keeps_whole_characters():
    b = "aé".encode()               # 61 C3 A9
    assert control.utf8_truncation_index(b, 2) == 1
    assert control.utf8_truncation_index(b, 3) == 3
    assert control.utf8_truncation_index(b, 10) == 3


def test_droppable():
    p = Position(0, 0, 1, 1)
    assert control.is_droppable(control.inject_touch(MotionAction.MOVE, 0, p, 1, 0, 1))
    assert control.is_droppable(control.inject_touch(MotionAction.HOVER_MOVE, 0, p, 0, 0, 0))
    assert control.is_droppable(control.inject_scroll(p, 0, 1))
    assert not control.is_droppable(control.inject_touch(MotionAction.UP, 0, p, 0, 1, 0))
    assert not control.is_droppable(control.inject_keycode(KeyAction.UP, 4, 0, 0))


def test_describe_leaves_texts_out():
    assert control.describe(control.inject_keycode(0, 66, 0, 0x41)) == "key down code=66 repeat=0 meta=41"
    assert control.describe(control.inject_text("secret")) == "text (6 bytes)"
    assert control.describe(control.start_app("+com.x.y")) == 'start app "+com.x.y"'
    assert control.describe(control.resize_display(800, 1600)) == "resize display 800x1600"
    assert control.describe(control.inject_touch(0, 0, Position(3, 4, 10, 10), 1)) == "touch position=3,4"


# ------------------------------------------------------------ the video socket --
def test_session_header():
    h = bytes([0x80, 0, 0, 0x01, 0, 0, 0x04, 0x38, 0, 0, 0x09, 0x60])
    assert protocol.parse_header(h) == protocol.SessionHeader(1080, 2400, True)
    h2 = bytes([0x80, 0, 0, 0x00, 0, 0, 0x02, 0xD0, 0, 0, 0x05, 0x00])
    assert protocol.parse_header(h2) == protocol.SessionHeader(720, 1280, False)


def test_config_packet_header():
    h = bytes([0x40, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 27])
    assert protocol.parse_header(h) == protocol.MediaHeader(0, True, False, 27)


def test_key_frame_packet_header():
    h = bytes([0x20, 0, 0, 0x01, 0x02, 0x03, 0x04, 0x05, 0x00, 0x01, 0x02, 0x03])
    assert protocol.parse_header(h) == protocol.MediaHeader(0x0102030405, False, True, 0x10203)


def test_plain_packet_header_and_short_header():
    h = bytes([0, 0, 0, 0, 0, 0, 0x03, 0xE8, 0, 0, 0x10, 0])
    assert protocol.parse_header(h) == protocol.MediaHeader(1000, False, False, 4096)
    assert protocol.parse_header(bytes([0, 1, 2])) is None


def test_codec_ids():
    assert protocol.codec_id(0x68323634) == protocol.CODEC_H264
    assert protocol.codec_id(0x68323635) == protocol.CODEC_H265
    assert protocol.codec_id(0) == protocol.CODEC_DISABLED
    assert protocol.codec_id(1) == protocol.CODEC_CONFIGURATION_ERROR
    assert protocol.codec_id(0x00617631) == protocol.CODEC_UNSUPPORTED
    assert protocol.be32(b"h264") == protocol.CODEC_ID_H264


def test_device_name():
    field = b"Pixel 9 Pro".ljust(64, b"\0")
    assert protocol.device_name(field) == "Pixel 9 Pro"
    assert len(protocol.device_name(b"x" * 64)) == 64


def test_device_message_clipboard():
    data = bytes([0x00, 0x00, 0x00, 0x00, 0x03, 0x41, 0x42, 0x43])
    assert protocol.parse_device_message(data) == (protocol.Clipboard("ABC"), 8)
    assert protocol.parse_device_message(data[:6]) == (None, 0)


def test_device_message_ack():
    data = bytes([0x01, 1, 2, 3, 4, 5, 6, 7, 8])
    assert protocol.parse_device_message(data) == (protocol.AckClipboard(0x0102030405060708), 9)


def test_device_message_uhid():
    data = bytes([0x02, 0, 42, 0, 5, 1, 2, 3, 4, 5, 0xAA])
    assert protocol.parse_device_message(data) == (protocol.UhidOutput(42, bytes([1, 2, 3, 4, 5])), 10)


def test_device_message_unknown():
    assert raises(protocol.ProtocolError, protocol.parse_device_message, bytes([0x09, 0]))
    assert protocol.parse_device_message(b"") == (None, 0)


def test_device_message_reader_across_chunks():
    r = protocol.DeviceMessageReader()
    assert r.feed(bytes([0x00, 0, 0, 0])) == []
    assert r.feed(bytes([2, 0x68, 0x69, 0x01, 0, 0, 0, 0, 0, 0, 0])) == [protocol.Clipboard("hi")]
    assert r.feed(bytes([9])) == [protocol.AckClipboard(9)]
    assert raises(protocol.ProtocolError, r.feed, bytes([7]))


def _video_start(codec=protocol.CODEC_ID_H264, w=320, h=640):
    return (b"Fake Phone".ljust(64, b"\0") + struct.pack(">I", codec)
            + bytes([0x80, 0, 0, 0]) + struct.pack(">II", w, h))


def test_read_video_start_and_packets():
    a, b = socket.socketpair()
    try:
        config = b"\0\0\0\x01\x67\x42"
        pic = b"\0\0\0\x01\x65\x88\x84"
        b.sendall(_video_start()
                  + struct.pack(">QI", protocol.FLAG_CONFIG, len(config)) + config
                  + struct.pack(">QI", 33333 | protocol.FLAG_KEY_FRAME, len(pic)) + pic
                  + bytes([0x80, 0, 0, 1]) + struct.pack(">II", 640, 320))
        b.close()
        start = protocol.read_video_start(a)
        assert start == protocol.VideoStart("Fake Phone", protocol.CODEC_H264, 320, 640)
        got = list(protocol.read_packets(a))
        assert got == [(protocol.MediaHeader(0, True, False, len(config)), config),
                       (protocol.MediaHeader(33333, False, True, len(pic)), pic),
                       (protocol.SessionHeader(640, 320, True), None)]
    finally:
        a.close()


def test_read_video_start_errors_in_scrcpy_words():
    cases = [(b"short", "Could not retrieve device information"),
             (_video_start(codec=0), "stream explicitly disabled by the device"),
             (_video_start(codec=1), "stream configuration error on the device"),
             (_video_start(codec=protocol.CODEC_ID_AV1), "unsupported codec 0x617631"),
             (b"x" * 64 + struct.pack(">I", protocol.CODEC_ID_H264) + bytes(12), "not a session header")]
    for data, words in cases:
        a, b = socket.socketpair()
        b.sendall(data)
        b.close()
        try:
            protocol.read_video_start(a)
            assert False, words
        except protocol.ProtocolError as e:
            assert words in str(e), (words, str(e))
        finally:
            a.close()


def test_a_packet_of_length_zero_stops_the_stream():
    a, b = socket.socketpair()
    b.sendall(struct.pack(">QI", 1, 0))
    b.close()
    try:
        assert raises(protocol.ProtocolError, list, protocol.read_packets(a))
    finally:
        a.close()


def test_read_exact_and_write_all():
    a, b = socket.socketpair()
    assert protocol.write_all(b, b"abc")
    assert protocol.read_exact(a, 2) == b"ab"
    b.close()
    assert protocol.read_exact(a, 2) is None        # one byte, then the end
    a.close()
    assert not protocol.write_all(a, b"x")


def test_connect_video_waits_for_the_dummy_byte():
    # the first connection closes without the byte (adb's forward before the
    # server listens), the second gets it; then the control socket connects
    lsock = socket.socket()
    lsock.bind(("127.0.0.1", 0))
    lsock.listen(4)
    port = lsock.getsockname()[1]
    accepted = []

    def serve():
        c1, _ = lsock.accept()
        c1.close()
        c2, _ = lsock.accept()
        c2.sendall(b"\0")
        c3, _ = lsock.accept()
        accepted.extend([c2, c3])

    t = threading.Thread(target=serve)
    t.start()
    sleeps = []
    video = protocol.connect_video(port, attempts=5, delay=0.01, sleep=sleeps.append)
    control_sock = protocol.connect_control(port)
    t.join(5)
    lsock.close()
    try:
        assert video is not None and control_sock is not None
        assert len(sleeps) == 1
        assert control_sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)
        accepted[0].sendall(b"name")
        assert protocol.read_exact(video, 4) == b"name"
    finally:
        for s in [video, control_sock] + accepted:
            if s:
                s.close()


def test_connect_video_gives_up():
    port = protocol.free_port()                     # nothing listens there
    assert protocol.connect_video(port, attempts=3, delay=0, sleep=lambda _: None) is None
    calls = []
    assert protocol.connect_video(port, stopped=lambda: calls.append(1) or True) is None
    assert calls == [1]


# ------------------------------------------------------------ the server's command line --
def make_request(package="com.example.app", flex=True, codec="h264", codec_options=ENC,
                 start_app="com.example.app", screen_off=False, max_size=0):
    return server.StreamRequest(
        serial="R5CT1234ABC", package=package, start_app=start_app,
        display_width=0 if package is None else 1080, display_height=0 if package is None else 2160,
        display_dpi=0 if package is None else 320, flex=flex, max_size=max_size, max_fps=60,
        video_codec=codec, video_bit_rate=8000000, codec_options=codec_options, turn_screen_off=screen_off)


def test_app_on_its_own_flex_display():
    assert server.server_options(make_request(), 0x1234abcd) == [
        "5.0.1", "scid=1234abcd", "log_level=info", "audio=false", "video_bit_rate=8000000", "max_fps=60",
        "tunnel_forward=true", "video_codec_options=priority:int=0,i-frame-interval:int=60,latency:int=1",
        "clipboard_autosync=false", "new_display=1080x2160/320", "flex_display=true",
        "display_ime_policy=hide", "vd_system_decorations=false",
    ]


def test_phone_size_h265_without_options():
    a = server.server_options(make_request(flex=False, codec="h265", codec_options="", max_size=1600), 7)
    assert "video_codec=h265" in a
    assert "max_size=1600" in a
    assert "scid=00000007" in a
    assert "flex_display=true" not in a
    assert not any(x.startswith("video_codec_options=") for x in a)


def test_the_phones_own_screen():
    a = server.server_options(make_request(package=None, flex=False, start_app=None, max_size=1920), 1)
    assert not any(x.startswith(("new_display", "display_ime_policy", "vd_")) for x in a)
    assert "max_size=1920" in a
    assert server.start_app_message(make_request(package=None, start_app=None)) is None


def test_unsafe_codec_options_and_missing_size_are_refused():
    assert raises(server.BuildError, server.server_options, make_request(codec_options="a=1;reboot"), 1)
    r = make_request()
    r.display_width = 0
    assert raises(server.BuildError, server.server_options, r, 1)


def test_shell_command():
    c = server.shell_command(make_request(), 0xff)
    assert c[:7] == ["-s", "R5CT1234ABC", "shell", "CLASSPATH=/data/local/tmp/kitephone-000000ff.jar",
                     "app_process", "/", "com.genymobile.scrcpy.Server"]
    assert c[7] == "5.0.1"
    assert c[8] == "scid=000000ff"
    # every word quoted for the phone's sh (safe ones stay as they are)
    assert "video_codec_options=x=1,y=2" in server.shell_command(make_request(codec_options="x=1,y=2"), 1)
    r = make_request()
    r.serial = "adb-R5CX1-AbCd._adb-tls-connect._tcp"
    assert server.shell_command(r, 1)[1] == r.serial            # adb's own argument: not quoted


def test_start_app_message():
    assert server.start_app_message(make_request()) == control.start_app("com.example.app")
    assert server.start_app_message(make_request(start_app="+com.example.app")) == control.start_app("+com.example.app")
    assert raises(server.BuildError, server.start_app_message, make_request(start_app="x; rm -rf /"))


def test_after_connect_messages_screen_off_first():
    assert server.after_connect_messages(make_request(screen_off=True)) == [
        control.set_display_power(False), control.start_app("com.example.app")]
    assert server.after_connect_messages(make_request(package=None, start_app=None)) == []


def test_socket_name_and_scid():
    assert server.socket_name(0x1234abcd) == "scrcpy_1234abcd"
    assert server.hex8(0) == "00000000"
    assert all(0 <= server.random_scid() <= 0x7FFFFFFF for _ in range(50))


def test_shell_quote():
    q = server.shlex.quote
    assert q("max_fps=60") == "max_fps=60"
    assert q("a b") == "'a b'"
    assert q("it's") == "'it'\"'\"'s'"
    assert q("") == "''"


def test_package_names():
    assert server.valid_package("com.whatsapp")
    assert server.valid_package("org.telegram.messenger_beta")
    assert not server.valid_package("whatsapp")
    assert not server.valid_package("com.x;ls")


def test_start_steps_in_order():
    r = make_request()
    steps = server.start_steps(r, 0xab, 27183, "/usr/lib/kite/phone/tools/scrcpy-server")
    assert [s for s, _ in steps] == ["push", "forward", "shell"]
    assert steps[0][1] == ["-s", "R5CT1234ABC", "push", "/usr/lib/kite/phone/tools/scrcpy-server",
                           "/data/local/tmp/kitephone-000000ab.jar"]
    assert steps[1][1] == ["-s", "R5CT1234ABC", "forward", "tcp:27183", "localabstract:scrcpy_000000ab"]
    assert steps[2][1] == server.shell_command(r, 0xab)
    assert server.forward_remove_command(r, 27183) == ["-s", "R5CT1234ABC", "forward", "--remove", "tcp:27183"]


# ------------------------------------------------------------ scrcpy's options as a request --
def test_request_from_the_agents_app_args():
    argv = sessions.scrcpy_args("R5CT1234ABC", "com.example.app", "Example", mode="balanced", audio=False,
                                size="1080x2160/320", screen_off=True, rate="4M", codec="h265", buffer_ms=50,
                                fps=30)
    r, c = server.request_from_scrcpy_args(argv)
    assert r == server.StreamRequest(
        serial="R5CT1234ABC", package="com.example.app", start_app="com.example.app",
        display_width=1080, display_height=2160, display_dpi=320, flex=True, max_size=0, max_fps=30,
        video_codec="h265", video_bit_rate=4000000, codec_options=ENC, server_version="5.0.1",
        turn_screen_off=True)
    assert c.window_title == "Example"
    assert c.video_buffer_ms == 50
    assert c.prefer_text and not c.raw_key_events and c.print_fps
    assert c.key_mode == android.MODE_TEXT
    assert c.keyboard == "sdk"
    assert c.ignored == []
    assert "new_display=1080x2160/320" in server.server_options(r, 1)


def test_request_restart_with_window_and_audio():
    argv = sessions.scrcpy_args("emulator-5554", "org.x.y", "X", restart=True, size="360x640/160",
                                window=(360, 720), encoder_options=False)
    r, c = server.request_from_scrcpy_args(argv)
    assert r.start_app == "+org.x.y" and r.package == "org.x.y"
    assert r.max_size == 720 and not r.flex
    assert r.codec_options == ""
    assert server.start_app_message(r) == control.start_app("+org.x.y")
    # the audio options are not ours: ignored
    assert any(x.startswith("--audio-bit-rate=") for x in c.ignored)


def test_request_from_the_agents_mirror_args():
    argv = sessions.mirror_args("R5CT1234ABC", "My phone", window=(540, 1200), rate="8M", buffer_ms=0)
    r, c = server.request_from_scrcpy_args(argv)
    assert r.package is None and r.start_app is None
    assert r.max_size == 1200
    assert r.video_bit_rate == 8000000
    assert c.window_title == "My phone"
    opts = server.server_options(r, 1)
    assert "max_size=1200" in opts and not any(x.startswith("new_display") for x in opts)


def test_request_option_forms_and_refusals():
    r, c = server.request_from_scrcpy_args(["scrcpy", "-s", "ABC", "--max-fps", "15", "-b2M", "--raw-key-events",
                                            "--unknown-thing", "-S", "--new-display=/240", "--start-app=com.a.b"])
    assert (r.serial, r.max_fps, r.video_bit_rate, r.turn_screen_off) == ("ABC", 15, 2000000, True)
    assert (r.display_width, r.display_height, r.display_dpi) == (0, 0, 240)
    assert c.key_mode == android.MODE_RAW and c.ignored == ["--unknown-thing"]
    bad = [["--serial=A", "--prefer-text", "--raw-key-events"],
           ["--max-fps=60"],
           ["--serial=A", "--max-fps=fast"],
           ["--serial=A", "--video-bit-rate=2.5M"],
           ["--serial=A", "--new-display=big", "--start-app=com.a.b"],
           ["--serial=A", "--new-display=100x200"],
           ["--serial=A", "--start-app=com.a.b"],
           ["--serial"]]
    for argv in bad:
        assert raises(server.BuildError, server.request_from_scrcpy_args, argv), argv


def test_bits_per_second():
    assert server.bits_per_second("4M") == 4000000
    assert server.bits_per_second("128k") == 128000
    assert server.bits_per_second("800000") == 800000


# ------------------------------------------------------------ retries --
def test_retry_after_end():
    R = server
    # quick, with options: once without them; then once more with the app stopped, H.264 from H.265
    assert R.retry_after_end(2.0, False, codec="h265") == (R.RETRY_WITHOUT_OPTIONS, "h265")
    assert R.retry_after_end(2.0, False, encoder_options=False, codec="h265") == (R.RESTART, "h264")
    assert R.retry_after_end(2.0, False, encoder_options=False, restarted=True) == (R.FINISH, "h264")
    # slow but no picture: still quick
    assert R.retry_after_end(30.0, False, encoder_options=False)[0] == R.RESTART
    # a picture for a long time: over
    assert R.retry_after_end(30.0, True)[0] == R.FINISH
    assert R.retry_after_end(sessions.QUICK_FAIL - 1, True)[0] == R.RETRY_WITHOUT_OPTIONS
    # closed, ended cleanly, or the phone gone: over
    assert R.retry_after_end(1.0, False, closing=True)[0] == R.FINISH
    assert R.retry_after_end(1.0, False, ok=True)[0] == R.FINISH
    assert R.retry_after_end(1.0, False, connected=False)[0] == R.FINISH


# ------------------------------------------------------------ keys --
def test_special_keys_in_every_mode():
    for mode in (android.MODE_TEXT, android.MODE_MIXED, android.MODE_RAW):
        assert android.key_event_keycode(android.GDK_RETURN, 0, mode) == Key.ENTER
        assert android.key_event_keycode(android.GDK_BACKSPACE, 0, mode) == Key.DEL
        assert android.key_event_keycode(android.GDK_DELETE, 0, mode) == Key.FORWARD_DEL
        assert android.key_event_keycode(android.GDK_LEFT, 0, mode) == Key.DPAD_LEFT
        assert android.key_event_keycode(android.GDK_PAGE_DOWN, 0, mode) == Key.PAGE_DOWN
        assert android.key_event_keycode(android.GDK_ESCAPE, 0, mode) == Key.ESCAPE
        assert android.key_event_keycode(android.GDK_ISO_LEFT_TAB, 0, mode) == Key.TAB
        assert android.key_event_keycode(android.GDK_F1 + 11, 0, mode) == Key.F1 + 11
        assert android.key_event_keycode(android.GDK_CONTROL_L, 0, mode) == Key.CTRL_LEFT


def test_letters_follow_the_mode():
    a = ord("a")
    assert android.key_event_keycode(a, 0, android.MODE_TEXT) is None            # as text
    assert android.key_event_keycode(a, android.GDK_CONTROL_MASK, android.MODE_TEXT) == Key.A
    assert android.key_event_keycode(ord("C"), android.GDK_CONTROL_MASK | android.GDK_SHIFT_MASK,
                                     android.MODE_TEXT) == Key.C
    assert android.key_event_keycode(a, 0, android.MODE_MIXED) == Key.A
    assert android.key_event_keycode(ord("z"), 0, android.MODE_RAW) == Key.A + 25
    assert android.key_event_keycode(android.GDK_SPACE, 0, android.MODE_MIXED) == Key.SPACE


def test_digits_and_punctuation_only_in_raw():
    assert android.key_event_keycode(ord("5"), 0, android.MODE_MIXED) is None
    assert android.key_event_keycode(ord("5"), 0, android.MODE_RAW) == Key.DIGIT_0 + 5
    assert android.key_event_keycode(ord("!"), android.GDK_SHIFT_MASK, android.MODE_RAW) == Key.DIGIT_0 + 1
    assert android.key_event_keycode(ord("@"), 0, android.MODE_RAW) == Key.AT
    assert android.key_event_keycode(ord("/"), 0, android.MODE_RAW) == Key.SLASH
    assert android.key_event_keycode(0xffb7, 0, android.MODE_RAW) == Key.NUMPAD_0 + 7     # KP_7
    assert android.key_event_keycode(0xff95, 0, android.MODE_TEXT) == Key.MOVE_HOME      # KP_Home
    assert android.key_event_keycode(0x20ac, 0, android.MODE_RAW) is None               # EuroSign
    assert android.android_keycode(ord("q")) == Key.A + 16
    assert android.android_keycode(0x20ac) == Key.UNKNOWN


def test_meta_state():
    assert android.meta_state(0) == 0
    assert android.meta_state(android.GDK_SHIFT_MASK) == Meta.SHIFT_ON | Meta.SHIFT_LEFT_ON
    assert android.meta_state(android.GDK_CONTROL_MASK | android.GDK_MOD1_MASK) == (
        Meta.CTRL_ON | Meta.CTRL_LEFT_ON | Meta.ALT_ON | Meta.ALT_LEFT_ON)
    assert android.meta_state(android.GDK_SUPER_MASK) == Meta.META_ON | Meta.META_LEFT_ON
    assert android.meta_state(android.GDK_LOCK_MASK | android.GDK_MOD2_MASK) == (
        Meta.CAPS_LOCK_ON | Meta.NUM_LOCK_ON)
    # a modifier key's own event: GDK's state is from before it
    assert android.meta_state(0, android.GDK_SHIFT_R, pressed=True) == Meta.SHIFT_ON | Meta.SHIFT_RIGHT_ON
    assert android.meta_state(android.GDK_SHIFT_MASK, android.GDK_SHIFT_L, pressed=False) == 0
    assert android.meta_state(android.GDK_CONTROL_MASK, ord("c")) == Meta.CTRL_ON | Meta.CTRL_LEFT_ON


def test_text_is_injected():
    assert android.text_is_injected("a", android.MODE_TEXT)
    assert android.text_is_injected("é", android.MODE_MIXED)
    assert android.text_is_injected("5", android.MODE_MIXED)
    assert not android.text_is_injected("a", android.MODE_MIXED)
    assert not android.text_is_injected(" ", android.MODE_MIXED)
    assert not android.text_is_injected("a", android.MODE_RAW)
    assert not android.text_is_injected("", android.MODE_TEXT)


# ------------------------------------------------------------ coordinates --
def test_fit_rect_letterboxes():
    # a 1080x2400 frame in a 500x800 view: height leads (scale 1/3)
    x, y, w, h = geometry.fit_rect(1080, 2400, 500, 800)
    assert abs(w - 360) < 0.001 and abs(h - 800) < 0.001
    assert abs(x - 70) < 0.001 and y == 0
    assert geometry.fit_rect(0, 0, 300, 200) == (0.0, 0.0, 300.0, 200.0)


def test_frame_point():
    assert geometry.frame_point(270, 600, 540, 1200, 1080, 2400) == (540, 1200)
    assert geometry.frame_point(0, 0, 540, 1200, 1080, 2400) == (0, 0)
    # in the letterbox: outside the frame (the server drops it)
    assert geometry.frame_point(10, 400, 500, 800, 1080, 2400)[0] < 0


def test_position():
    assert geometry.position(100, 50, 200, 100, 400, 200) == Position(200, 100, 400, 200)
    assert geometry.position(0, 0, 1, 1, 0, 0) is None
    assert geometry.position(0, 0, 1, 1, 70000, 10) is None


def test_scroll():
    assert geometry.scroll_amount(0, -1) == (0, 1)              # a wheel notch up
    assert geometry.scroll_amount(1, 0) == (1, 0)               # right
    h, v = geometry.scroll_amount(3.2, 6.4, touchpad=True)
    assert abs(h - 0.5) < 1e-9 and abs(v + 1) < 1e-9
    assert geometry.scroll_amount(0, -100) == (0, 16)
    assert geometry.scroll_direction_amount(geometry.GDK_SCROLL_UP) == (0, 1)
    assert geometry.scroll_direction_amount(geometry.GDK_SCROLL_LEFT) == (-1, 0)
    assert geometry.scroll_direction_amount(geometry.GDK_SCROLL_SMOOTH) == (0, 0)


def test_display_pixels():
    assert geometry.display_pixels(400, 820, 2) == (800, 1640)
    assert geometry.display_pixels(0, 0, 2) is None
    # 2058x1292 shrinks to 1920x1206, keeping its shape
    assert geometry.display_pixels(1470, 923, 1.4) == (1920, 1206)


def test_keep_aspect():
    # dragging the side: width leads; the bottom: height leads; never under the smallest width
    assert geometry.keep_aspect(450, 800, 360, 800, 1080, 2400, 240) == (450, 1000)
    assert geometry.keep_aspect(360, 1000, 360, 800, 1080, 2400, 240) == (450, 1000)
    assert geometry.keep_aspect(100, 800, 360, 800, 1080, 2400, 240)[0] == 240


def test_scroll_axis_lock():
    lock = geometry.ScrollAxisLock(decide_after=3)
    # a sideways swipe with a little vertical drift: held back until 3, then horizontal only
    assert lock.filter(1, 0.5, began=True) == (0, 0)
    assert lock.filter(2, 0.5) == (3, 0) and lock.axis == lock.HORIZONTAL
    assert lock.filter(4, 2) == (4, 0)
    assert lock.filter(1, 1.5) == (1, 0)
    # the next gesture decides again
    assert lock.filter(0.5, 5, began=True) == (0, 5)
    assert lock.axis == lock.VERTICAL
    # a mouse wheel passes as it is
    assert lock.filter(1, 1, touchpad=False) == (1, 1)
    assert geometry.ScrollAxisLock().decide_after == 0.3


def test_display_id_shows_an_existing_display():
    # for comparing two clients on one app: --display-id mirrors its display
    r, c = server.request_from_scrcpy_args(["--serial=S", "--display-id=150", "--no-audio"])
    assert r.package is None and r.display_id == 150
    assert "display_id=150" in server.server_options(r, 1)
    r, c = server.request_from_scrcpy_args(["--serial=S", "--display-id", "7"])
    assert r.display_id == 7
    r, c = server.request_from_scrcpy_args(["--serial=S"])
    assert not any(o.startswith("display_id") for o in server.server_options(r, 1))


# Back at an app's first screen must not leave its window empty (owner,
# 2026-12-15). The lines as Android 17 (AQUOS sense10) lists them.
SHOWN = """Display #62 (activities from top to bottom):
  * Task{2a5ca40 #546 type=standard A=10378:jp.naver.line.android U=0 visible=true visibleRequested=true mode=fullscreen translucent=false sz=1}
Display #0 (activities from top to bottom):
  * Task{b296143 #1 type=home U=0 visible=true visibleRequested=false mode=fullscreen translucent=false sz=1}
    * Task{3344528 #403 type=home I=jp.co.sharp.android.launcher3/.uioverrides.QuickstepLauncher U=0 rootTaskId=1 visible=true visibleRequested=false mode=fullscreen translucent=false sz=1}
  * Task{aa4e14a #530 type=standard A=10361:com.microsoft.teams U=0 visible=false visibleRequested=false mode=fullscreen translucent=true sz=1}
"""


def test_app_shown_on_its_own_display():
    assert server.display_id_of("[server] INFO: New display: 1080x2400/420 (id=62)") == 62
    assert server.display_id_of("INFO: 30 fps") is None and server.display_id_of(None) is None
    assert server.app_shown(SHOWN, 62, "jp.naver.line.android")
    # put behind (Android 12+ at a launcher task's root): listed, not visible
    behind = SHOWN.replace("visible=true visibleRequested=true", "visible=false visibleRequested=false")
    assert not server.app_shown(behind, 62, "jp.naver.line.android")
    # closed: the display lists no task
    closed = SHOWN.replace(SHOWN.splitlines()[1] + "\n", "")
    assert not server.app_shown(closed, 62, "jp.naver.line.android")
    # another display's tasks, or another app's, do not count
    assert not server.app_shown(SHOWN, 0, "jp.naver.line.android")
    assert not server.app_shown(SHOWN, 62, "jp.naver.line")
    assert not server.app_shown(SHOWN, 6, "jp.naver.line.android")         # "Display #62" is not #6
    # an activity-named task (I=package/activity)
    assert server.app_shown(SHOWN, 0, "jp.co.sharp.android.launcher3")
    assert server.shown_command(server.StreamRequest(serial="s1", server_version="x"))[:3] == ["-s", "s1", "shell"]


def test_started_again_as_it_is_never_stopped_first():
    r = server.StreamRequest(serial="s1", server_version="x")
    r.package, r.start_app = "jp.naver.line.android", "+jp.naver.line.android"
    msg = server.start_again_message(r)
    assert describe_start(msg) == "jp.naver.line.android"
    r.package = None
    assert server.start_again_message(r) is None


def describe_start(msg):
    assert msg[0] == control.TYPE_START_APP
    return msg[2:2 + msg[1]].decode()


def test_window_checks_once_after_back():
    with open(os.path.join(PHONE, "kitephone", "client", "window.py")) as f:
        source = f.read()
    button = source[source.index("    def on_button(self"):source.index("        if ev.button == 2:")]
    assert "self.back_check_soon()" in button and "if not down:" in button
    soon = source[source.index("    def back_check_soon"):source.index("    def on_button(self")]
    assert "GLib.source_remove" in soon and "server.BACK_CHECK_MS" in soon      # the last Back only
    lines = source[source.index("    def _server_lines"):source.index("    def app_shown")]
    assert "server.display_id_of(line)" in lines
