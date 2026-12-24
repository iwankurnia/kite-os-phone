"""Cast: the Wi-Fi Display session state machine, driven by a scripted
sink in memory and a fake clock (no sockets, no main loop)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell.cast import rtsp, wfd  # noqa: E402

M3_ANSWER = ("wfd_video_formats: 00 00 03 10 0001FFFF 1FFFFFFF 00000FFF 00 0000 0000 11 none none\r\n"
             "wfd_audio_codecs: AAC 00000001 00\r\n"
             "wfd_client_rtp_ports: RTP/AVP/UDP;unicast 1028 0 mode=play\r\n")


class Clock:
    def __init__(self):
        self.now, self.items, self.n = 0.0, {}, 0

    def add(self, seconds, fn):
        self.n += 1
        self.items[self.n] = (self.now + seconds, fn)
        return self.n

    def cancel(self, handle):
        self.items.pop(handle, None)

    def advance(self, seconds):
        end = self.now + seconds
        while True:
            due = sorted((t, h) for h, (t, _f) in self.items.items() if t <= end)
            if not due:
                break
            t, h = due[0]
            self.now = t
            _t, fn = self.items.pop(h)
            fn()
        self.now = end


class Sink:
    """Collects what the source writes and answers like a display would."""

    def __init__(self):
        self.parser = wfd.RtspParser()
        self.got = []
        self.cseq = 100

    def write(self, data):
        self.got += self.parser.feed(data)

    def last(self):
        return self.got[-1]

    def answer(self, msg, status=200, body="", headers=()):
        return wfd.response(status, msg.cseq, headers, body)

    def req(self, method, uri, headers=(), body=""):
        self.cseq += 1
        return wfd.request(method, uri, self.cseq, headers, body)


def make(battery=False):
    clock, sink = Clock(), Sink()
    s = rtsp.SourceSession(sink.write, "192.168.49.1", battery_saver=battery, timers=clock, session_id="12345678")
    events = []
    s.on_choice = lambda c: events.append(("choice", c.width, c.height))
    s.on_play = lambda t: events.append(("play", t["rtp_port"]))
    s.on_idr = lambda: events.append(("idr",))
    s.on_end = lambda r: events.append(("end", r))
    return s, sink, clock, events


def negotiate(s, sink, m2_first=False):
    s.start()
    m1 = sink.last()
    assert m1.method == "OPTIONS" and m1.uri == "*" and m1.get("Require") == "org.wfa.wfd1.0"
    if m2_first:                             # the sink asks before it answers
        s.feed(sink.req("OPTIONS", "*", [("Require", "org.wfa.wfd1.0")]))
        assert sink.last().status == 200 and "SETUP" in sink.last().get("Public")
        s.feed(sink.answer(m1, headers=[("Public", "org.wfa.wfd1.0, GET_PARAMETER, SET_PARAMETER")]))
    else:
        s.feed(sink.answer(m1, headers=[("Public", "org.wfa.wfd1.0, GET_PARAMETER, SET_PARAMETER")]))
        assert sink.last() is m1                         # no M3 before M2
        s.feed(sink.req("OPTIONS", "*", [("Require", "org.wfa.wfd1.0")]))
    m3 = sink.last()
    assert m3.method == "GET_PARAMETER" and m3.uri == wfd.URL_WFD and "wfd_video_formats" in m3.body
    s.feed(sink.answer(m3, body=M3_ANSWER))
    m4 = sink.last()
    assert m4.method == "SET_PARAMETER" and "wfd_presentation_URL: rtsp://192.168.49.1/wfd1.0/streamid=0 none" in m4.body
    s.feed(sink.answer(m4))
    m5 = sink.last()
    assert m5.body == "wfd_trigger_method: SETUP\r\n"
    s.feed(sink.answer(m5))
    s.feed(sink.req("SETUP", "rtsp://192.168.49.1/wfd1.0/streamid=0",
                    [("Transport", "RTP/AVP/UDP;unicast;client_port=1028-1029")]))
    m6 = sink.last()
    assert m6.status == 200 and m6.cseq == sink.cseq
    assert m6.get("Session") == "12345678;timeout=30"
    assert m6.get("Transport") == "RTP/AVP/UDP;unicast;client_port=1028-1029;server_port=19000-19001"
    s.feed(sink.req("PLAY", "rtsp://192.168.49.1/wfd1.0/streamid=0", [("Session", "12345678")]))
    assert sink.last().status == 200 and sink.last().get("Range") == "npt=now-"


def test_full_negotiation_both_orders():
    for m2_first in (False, True):
        s, sink, clock, events = make()
        negotiate(s, sink, m2_first)
        assert events == [("choice", 1920, 1080), ("play", 1028)], events
        assert s.state == "playing"


def test_battery_saver_chooses_720p():
    s, sink, clock, events = make(battery=True)
    negotiate(s, sink)
    assert events[0] == ("choice", 1280, 720)


def test_keepalive_every_25s_and_lost_when_unanswered():
    s, sink, clock, events = make()
    negotiate(s, sink)
    n = len(sink.got)
    clock.advance(25)
    m16 = sink.last()
    assert len(sink.got) == n + 1 and m16.method == "GET_PARAMETER" and m16.uri == wfd.URL_STREAM and not m16.body
    s.feed(sink.answer(m16))
    clock.advance(25)
    s.feed(sink.answer(sink.last()))
    assert ("end", "lost") not in events
    clock.advance(25 + 15)                    # the third is never answered
    assert events[-1] == ("end", "lost")


def test_sink_requests_answered_with_their_cseq():
    s, sink, clock, events = make()
    negotiate(s, sink)
    s.feed(sink.req("SET_PARAMETER", wfd.URL_WFD, body="wfd_idr_request\r\n"))
    assert sink.last().status == 200 and sink.last().cseq == sink.cseq and events[-1] == ("idr",)
    s.feed(sink.req("GET_PARAMETER", wfd.URL_STREAM))
    assert sink.last().status == 200 and sink.last().cseq == sink.cseq
    s.feed(sink.req("FROBNICATE", "*"))
    assert sink.last().status == 501
    s.feed(sink.req("TEARDOWN", "rtsp://192.168.49.1/wfd1.0/streamid=0"))
    assert sink.last().status == 200 and events[-1] == ("end", "teardown")


def test_our_stop_sends_teardown_trigger_and_waits():
    s, sink, clock, events = make()
    negotiate(s, sink)
    s.stop()
    assert sink.last().body == "wfd_trigger_method: TEARDOWN\r\n"
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("TEARDOWN", "rtsp://192.168.49.1/wfd1.0/streamid=0"))
    assert events[-1] == ("end", "stopped")
    # A sink that never sends TEARDOWN: ended after the wait anyway.
    s, sink, clock, events = make()
    negotiate(s, sink)
    s.stop()
    clock.advance(rtsp.TEARDOWN_WAIT + 0.1)
    assert events[-1] == ("end", "stopped")


def test_failures():
    # M3 never answered.
    s, sink, clock, events = make()
    s.start()
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("OPTIONS", "*"))
    clock.advance(rtsp.REQUEST_TIMEOUT + 1)
    assert events == [("end", "timeout")]
    # M4 refused.
    s, sink, clock, events = make()
    s.start()
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("OPTIONS", "*"))
    s.feed(sink.answer(sink.last(), body=M3_ANSWER))
    s.feed(sink.answer(sink.last(), status=303))
    assert events[-1] == ("end", "refused")
    # Video "none".
    s, sink, clock, events = make()
    s.start()
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("OPTIONS", "*"))
    s.feed(sink.answer(sink.last(), body="wfd_video_formats: none\r\n"))
    assert events == [("end", "format")]
    # Garbage, then a socket that closes.
    s, sink, clock, events = make()
    s.start()
    s.feed(b"RTSP/1.0 abc\r\n\r\n")
    assert events == [("end", "protocol")]
    s, sink, clock, events = make()
    s.start()
    s.peer_closed()
    s.peer_closed()
    assert events == [("end", "closed")]


def test_whole_setup_must_finish_in_time():
    s, sink, clock, events = make()
    s.start()
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("OPTIONS", "*"))
    s.feed(sink.answer(sink.last(), body=M3_ANSWER))
    s.feed(sink.answer(sink.last()))
    s.feed(sink.answer(sink.last()))           # M5 answered, SETUP never comes
    clock.advance(rtsp.SETUP_TIMEOUT + 1)
    assert events[-1] == ("end", "timeout")


def test_wrong_cseq_in_answer_still_counts():
    s, sink, clock, events = make()
    s.start()
    m1 = sink.last()
    s.feed(wfd.response(200, 999))             # a sink that numbers its own answers
    s.feed(sink.req("OPTIONS", "*"))
    assert sink.last().method == "GET_PARAMETER" and m1.cseq == 1


def test_setup_without_transport_ports_uses_m3_ports_and_single_port_reply():
    s, sink, clock, events = make()
    s.start()
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("OPTIONS", "*"))
    s.feed(sink.answer(sink.last(), body=M3_ANSWER))
    s.feed(sink.answer(sink.last()))
    s.feed(sink.answer(sink.last()))
    s.feed(sink.req("SETUP", "rtsp://x/wfd1.0/streamid=0", [("Transport", "RTP/AVP/UDP;unicast;client_port=24030")]))
    assert sink.last().get("Transport") == "RTP/AVP/UDP;unicast;client_port=24030;server_port=19000-19001"
    s2, sink2, _c, ev2 = make()
    s2.start()
    s2.feed(sink2.answer(sink2.last()))
    s2.feed(sink2.req("OPTIONS", "*"))
    s2.feed(sink2.answer(sink2.last(), body=M3_ANSWER))
    s2.feed(sink2.answer(sink2.last()))
    s2.feed(sink2.answer(sink2.last()))
    s2.feed(sink2.req("SETUP", "rtsp://x/wfd1.0/streamid=0", [("Transport", "RTP/AVP/UDP;unicast")]))
    s2.feed(sink2.req("PLAY", "rtsp://x/wfd1.0/streamid=0"))
    assert ev2[-1] == ("play", 1028)


def test_stop_ends_even_when_the_sink_answers_and_goes_silent():
    """Review finding 1: a 200 to the TEARDOWN trigger must not cancel the
    wait; nor may a late keep-alive answer (an unknown CSeq)."""
    s, sink, clock, events = make()
    negotiate(s, sink)
    clock.advance(25)                                     # an M16 is out, not yet answered
    m16 = sink.last()
    s.stop()
    trig = sink.last()
    assert "wfd_trigger_method: TEARDOWN" in trig.body
    s.feed(sink.answer(trig))                             # 200, then nothing more
    s.feed(wfd.response(200, 4242))                       # a stray answer with a CSeq of its own
    s.feed(sink.answer(m16))                              # the late M16 answer
    clock.advance(rtsp.TEARDOWN_WAIT + 0.1)
    assert events[-1] == ("end", "stopped"), events


def test_play_refused_while_stopping_or_after_the_end():
    """Review finding 4."""
    s, sink, clock, events = make()
    negotiate(s, sink)
    plays = len([e for e in events if e[0] == "play"])
    s.stop()
    s.feed(sink.req("PLAY", "rtsp://192.168.49.1/wfd1.0/streamid=0", [("Session", "12345678")]))
    assert sink.last().status == 455
    assert len([e for e in events if e[0] == "play"]) == plays
