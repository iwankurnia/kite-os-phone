"""Cast (Miracast source): the Wi-Fi Display messages and parameters, pure.
Sink answers are real ones where they are published (marked so) and
otherwise in the shape the sinks are known to use."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell.cast import wfd  # noqa: E402

# A Samsung phone acting as sink (stagefright), M3 answer as published in a
# capture walk-through (cloud.tencent.com/developer/article/1678701): CHP
# only, level 3.2, LPCM only, one RTP port, vendor keys we never asked for.
ANDROID_STAGEFRIGHT = (
    "wfd_video_formats: 48 00 02 02 0001DEFF 157C7FFF 00000FFF 00 0000 0000 00 none none\r\n"
    "wfd_audio_codecs: LPCM 00000003 00\r\n"
    "wfd_content_protection: none\r\n"
    "wfd_coupled_sink: 00 none\r\n"
    "wfd_uibc_capability: none\r\n"
    "wfd_standby_resume_capability: none\r\n"
    "wfd_lg_dlna_uuid: none\r\n"
    "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 15550 0 mode=play\r\n")

# Windows' Wireless Display app (Miracast receiver) in its usual shape: CBP
# and CHP, level 4.2, AAC and LPCM, the Microsoft extensions answered, LF
# line ends only (seen from several receivers).
WINDOWS_RECEIVER = (
    "wfd_video_formats: 00 00 03 10 0001FFFF 1FFFFFFF 00000FFF 00 0000 0000 11 none none\n"
    "wfd_audio_codecs: LPCM 00000002 00, AAC 00000007 00\n"
    "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 1028 0 mode=play\n"
    "wfd_display_edid: none\n"
    "wfd_connector_type: 05\n"
    "wfd_idr_request_capability: 1\n"
    "microsoft_cursor: full 0080 0080 0f0f\n")

# An LG/Samsung TV in the shape their firmware answers: two codec
# descriptors (CBP then CHP), 720p and 1080p, native 1080p60.
TV_TWO_CODECS = (
    "wfd_video_formats: 40 00 01 10 000101C3 00208006 00000000 00 0000 0000 00 none none, "
    "02 10 000101C3 00208006 00000000 00 0000 0000 00 none none\r\n"
    "wfd_audio_codecs: AAC 00000001 00, LPCM 00000002 00\r\n"
    "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 19000 0 mode=play\r\n"
    "wfd_display_edid: 0001 00ffffffffffff00\r\n")

# A cheap Android HDMI dongle: 720p only, CBP level 3.1, AAC.
DONGLE_720 = (
    "wfd_video_formats: 30 00 01 01 00000021 00000000 00000000 00 0000 0000 00 none none\r\n"
    "wfd_audio_codecs: AAC 00000001 00\r\n"
    "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 1990 0 mode=play\r\n")


def caps(body):
    return wfd.SinkCaps.from_parameters(wfd.parse_parameters(body))


def test_cea_table_is_the_specifications():
    assert wfd.CEA[0] == (640, 480, 60, False)
    assert wfd.CEA[5] == (1280, 720, 30, False)
    assert wfd.CEA[7] == (1920, 1080, 30, False)
    assert wfd.CEA[10] == (1280, 720, 25, False)            # GND has 1290 here
    assert wfd.CEA[16] == (1920, 1080, 24, False)           # GND has 25 here
    assert wfd.VESA[25] == (1680, 1024, 60, False) and wfd.VESA[29] == (1920, 1200, 60, False)
    assert len(wfd.HH) == 12


def test_source_ies_say_source_session_available_port_7236():
    info = wfd.parse_wfd_ies(wfd.SOURCE_IES)
    assert info == {"type": "source", "available": True, "port": 7236, "throughput": 200}


def test_peer_ies_samsung_tv_from_wpa_supplicant():
    # wfd_subelems of a Samsung UE60J6200 as wpa_supplicant listed it
    # (github.com/albfan/miraclecast issue 4): dual-role, available.
    tv = bytes.fromhex("00000601131c440036")
    info = wfd.parse_wfd_ies(tv)
    assert info == {"type": "dual-role", "available": True, "port": 7236, "throughput": 54}
    assert wfd.is_display(tv)
    assert not wfd.is_display(wfd.SOURCE_IES)                 # another laptop casting
    assert not wfd.is_display(b"")                            # no WFD at all: a phone
    assert wfd.is_display(bytes.fromhex("0000"))              # unreadable: shown anyway
    assert wfd.is_display(bytes.fromhex("0100020000" "00000601111c440032"))   # after another sub-element


def test_parser_crlf_lf_split_reads_and_bodies():
    p = wfd.RtspParser()
    data = (b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\nRequire: org.wfa.wfd1.0\r\n\r\n"
            b"RTSP/1.0 200 OK\ncseq: 2\ncontent-length: 4\ncontent-type: text/parameters\n\nabcd"
            b"GET_PARAMETER rtsp://localhost/wfd1.0 RTSP/1.0\r\nCSeq: 3\r\nContent-Length: 5\r\n\r\nhel")
    out = p.feed(data)
    assert [repr(m) for m in out] == ["<OPTIONS * CSeq 1>", "<200 OK CSeq 2>"]
    assert out[0].get("require") == "org.wfa.wfd1.0" and out[1].body == "abcd"
    assert p.feed(b"l") == []
    more = p.feed(b"o")
    assert len(more) == 1 and more[0].body == "hello" and more[0].method == "GET_PARAMETER"


def test_parser_body_one_byte_at_a_time_and_garbage():
    msg = wfd.request("SET_PARAMETER", wfd.URL_WFD, 4, body=wfd.trigger_body("SETUP"))
    p = wfd.RtspParser()
    got = []
    for i in range(len(msg)):
        got += p.feed(msg[i:i + 1])
    assert len(got) == 1 and got[0].body == "wfd_trigger_method: SETUP\r\n"
    assert got[0].get("Content-Type") == "text/parameters"
    with pytest.raises(wfd.ProtocolError):
        wfd.RtspParser().feed(b"RTSP/1.0 2x0 OK\r\n\r\n")
    with pytest.raises(wfd.ProtocolError):
        wfd.RtspParser().feed(b"RTSP/1.0 200 OK\r\nContent-Length: x\r\n\r\n")
    big = wfd.RtspParser()
    with pytest.raises(wfd.ProtocolError):
        big.feed(b"A" * (wfd.RtspParser.MAX + 10))


def test_request_and_response_bytes():
    assert wfd.request("OPTIONS", "*", 1, [("Require", "org.wfa.wfd1.0")]) == \
        b"OPTIONS * RTSP/1.0\r\nCSeq: 1\r\nRequire: org.wfa.wfd1.0\r\n\r\n"
    r = wfd.response(200, 7, [("Public", wfd.PUBLIC)])
    assert r.startswith(b"RTSP/1.0 200 OK\r\nCSeq: 7\r\nPublic: org.wfa.wfd1.0, SETUP, TEARDOWN")
    body = wfd.m3_body()
    m = wfd.request("GET_PARAMETER", wfd.URL_WFD, 2, body=body)
    assert b"Content-Length: %d\r\n" % len(body) in m and m.endswith(body.encode())
    assert body.split("\r\n")[:3] == ["wfd_video_formats", "wfd_audio_codecs", "wfd_client_rtp_ports"]
    assert wfd.parse_parameters(body)["microsoft_cursor"] is None


def test_android_sink_chp_only_lpcm_only():
    s = caps(ANDROID_STAGEFRIGHT)
    assert len(s.codecs) == 1 and s.codecs[0].profile == wfd.PROFILE_CHP
    assert s.rtp_ports == (15550, 0) and not s.aac()
    assert wfd.native_mode(s.native) == (1920, 1080, 60, True)       # 0x48: CEA bit 9
    c = wfd.choose(s)
    assert (c.width, c.height, c.fps, c.profile, c.level, c.audio) == (1920, 1080, 30, wfd.PROFILE_CHP, 0x02, False)
    body = wfd.m4_body(c, "192.168.49.1", s.rtp_ports)
    assert body == ("wfd_video_formats: 00 00 02 02 00000080 00000000 00000000 00 0000 0000 00 none none\r\n"
                    "wfd_presentation_URL: rtsp://192.168.49.1/wfd1.0/streamid=0 none\r\n"
                    "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 15550 0 mode=play\r\n")


def test_windows_receiver_cbp_aac_and_battery_saver():
    s = caps(WINDOWS_RECEIVER)
    assert s.aac() and s.idr and s.rtp_ports == (1028, 0)
    c = wfd.choose(s)
    assert (c.width, c.height, c.profile, c.level) == (1920, 1080, wfd.PROFILE_CBP, 0x10)
    assert wfd.video_descriptor(c) == "00 00 01 10 00000080 00000000 00000000 00 0000 0000 01 none none"
    assert "wfd_audio_codecs: AAC 00000001 00\r\n" in wfd.m4_body(c, "10.0.0.2", s.rtp_ports)
    saver = wfd.choose(s, battery_saver=True)
    assert (saver.width, saver.height, saver.fps, saver.cea_bit) == (1280, 720, 30, 5)
    assert s.params["microsoft_cursor"] == "full 0080 0080 0f0f"     # kept, unused


def test_tv_two_codecs_prefers_cbp_descriptor():
    s = caps(TV_TWO_CODECS)
    assert [c.profile for c in s.codecs] == [1, 2]
    c = wfd.choose(s)
    assert c.profile == wfd.PROFILE_CBP and c.cea_bit == 7 and c.level == 0x10 and c.audio


def test_dongle_720_only():
    s = caps(DONGLE_720)
    c = wfd.choose(s)
    assert (c.width, c.height, c.fps, c.level) == (1280, 720, 30, 0x01)
    assert wfd.choose(s, battery_saver=True).cea_bit == 5


def test_only_vesa_or_nothing_listed_falls_back_to_vga():
    s = caps("wfd_video_formats: 00 00 01 01 00000000 00000002 00000000 00 0000 0000 00 none none\r\n")
    c = wfd.choose(s)
    assert (c.width, c.height, c.fps, c.cea_bit) == (640, 480, 60, 0)
    s = caps("wfd_audio_codecs: AAC 00000001 00\r\n")           # video not answered at all
    assert wfd.choose(s).cea_bit == 0 and s.rtp_ports is None
    with pytest.raises(wfd.ProtocolError):
        caps("wfd_video_formats: none\r\n")
    with pytest.raises(wfd.ProtocolError):
        caps("wfd_video_formats: 00 00 04 01 00000080 0 0 00 0000 0000 00 none none\r\n")   # 3D/unknown profile only


def test_value_parsers_are_tolerant():
    assert wfd.parse_rtp_ports("RTP/AVP/UDP;unicast 19000 0 mode=play") == (19000, 0)
    assert wfd.parse_rtp_ports("rtp/avp/udp;unicast 1028 1029") == (1028, 1029)
    assert wfd.parse_rtp_ports("none") is None and wfd.parse_rtp_ports("RTP/AVP/UDP;unicast x 0") is None
    assert wfd.parse_rtp_ports("RTP/AVP/UDP;unicast 70000 0 mode=play") is None
    assert wfd.parse_audio_codecs("LPCM 00000003 00, AAC 00000001 00") == [
        wfd.AudioCodec("LPCM", 3, 0), wfd.AudioCodec("AAC", 1, 0)]
    assert wfd.parse_audio_codecs("none") == [] and wfd.parse_audio_codecs("AAC zz 00") == []
    assert wfd.parse_transport("RTP/AVP/UDP;unicast;client_port=15550-15551") == (15550, 15551)
    assert wfd.parse_transport("RTP/AVP/UDP;unicast;client_port=24030") == (24030, None)   # AOSP sink
    assert wfd.parse_transport("RTP/AVP/TCP;interleaved=0-1") is None
    p = wfd.parse_parameters("A_Key : value with: colon\n\nname_only\r\n")
    assert p == {"a_key": "value with: colon", "name_only": None}


def test_m4_without_rtp_ports_uses_the_default():
    s = caps(DONGLE_720)
    body = wfd.m4_body(wfd.choose(s), "192.168.173.1", None)
    assert body.endswith("wfd_client_rtp_ports: RTP/AVP/UDP;unicast 19000 0 mode=play\r\n")
