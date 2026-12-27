"""Web Apps: when a check runs, when it is over, what of its messages is told
(kitewebapps/rules.py, words.py). Nothing but logic."""
import webapps_common  # noqa: F401
from kitewebapps import rules as R
from kitewebapps import store, words
from kiteshell import checkin

NOON = 1_800_000_000                    # on the shared grid (a multiple of 3600)


def app(**more):
    return dict(store.DEFAULTS, id="chat1", name="Chat", url="https://chat.example.org/", background=store.TIMES, created=NOON - 9999, **more)


def state(**more):
    return dict(store.STATE, **more)


def test_what_stands_in_the_way():
    now = R.Now
    assert R.reason(app(), now()) is None
    for moment, why in ((now(browser=False), R.NO_BROWSER), (now(window=True), R.WINDOW), (now(portal=True), R.SIGN_IN), (now(online=False), R.OFFLINE),
                        (now(locked=True), R.KEYRING), (now(metered=True), R.METERED)):
        assert R.reason(app(), moment) == why and words.REASON[why]
    assert R.reason(app(metered=True), now(metered=True)) is None
    assert R.reason(app(), now(saving=True)) is None and R.reason(app(saver="off"), now(saving=True)) == R.SAVER
    # a person who presses Check now has decided about the money and the battery, not about what is impossible
    assert R.reason(app(saver="off"), now(metered=True, saving=True), asked=True) is None
    assert R.reason(app(), now(locked=True), asked=True) == R.KEYRING and R.reason(app(), now(window=True), asked=True) == R.WINDOW


def moment(a, age):
    """When APP is looked at, its last round having begun AGE s before NOON."""
    wait, window = R.due(a, age)
    return checkin.snap(NOON + wait, window)


def test_checks_share_the_moments_of_the_rest_of_the_desktop():
    for minutes in (15, 30, 60):
        a = app(every=minutes)
        assert moment(a, -3) == NOON + minutes * 60, minutes        # the last one began a little late: on the grid again
        wait, window = R.due(a, 200)
        assert moment(a, 200) in (NOON + minutes * 60, NOON + wait + window)
    assert NOON + 240 <= moment(app(every=5), 0) <= NOON + 300
    assert R.due(app(every=5), 99999)[0] == 0


def test_battery_saver_is_twice_as_rare_and_a_connection_ends():
    assert R.interval(app(every=15), True) == 1800 and R.interval(app(every=15)) == 900
    a = app(every=15)
    assert R.is_due(a, 900) and not R.is_due(a, 900, saving=True) and R.is_due(a, 1800, saving=True)
    assert not R.is_due(dict(a, background=store.ALWAYS), 9999) and not R.is_due(dict(a, background=store.OFF), 9999)
    # nobody has chosen: what suits each way; chosen: that
    always = dict(a, background=store.ALWAYS)
    assert R.reason(always, R.Now(saving=True)) == R.SAVER and R.reason(a, R.Now(saving=True)) is None
    assert R.reason(dict(always, saver="rare"), R.Now(saving=True)) is None


def test_three_in_a_row_are_told_once():
    s, told = state(), []
    for result in (R.UNREACHABLE, R.UNREACHABLE, R.CUT, R.OPENED, R.UNREACHABLE, R.UNREACHABLE, R.SIGNED_OUT):
        s, tell = R.after(s, result, NOON)
        told.append(tell)
    assert told == [False, False, False, False, True, False, False]
    s, tell = R.after(s, R.OK, NOON)
    assert not tell and s["failed"] == 0 and not s["told"]
    title, text = words.failing(app(), R.SIGNED_OUT)
    assert title == "Chat wants you to sign in again" and text


# ---- quiet
def quiet(longest=180):
    return R.Quiet(0.0, longest)


def test_a_page_that_loads_and_is_done():
    q = quiet()
    q.begin(1, "GET", "https://a/", 0.1, "Document")
    q.done(1, 2.0, 30_000)
    assert q.left(2.0) == R.MINIMUM - 2.0                           # twenty seconds at least
    q.begin(2, "GET", "https://a/list", 15.0)
    q.done(2, 16.0, 50_000)
    assert q.left(20.0) == 6.0 and q.left(26.0) == 0 and q.bytes == 80_000


def test_a_message_gives_it_more_time():
    q = quiet()
    q.message(19.0)
    assert q.left(20.0) == 9.0


def test_what_only_waits_for_news_does_not_count():
    q = quiet()
    q.begin("poll", "GET", "https://a/wait?after=7", 1.0)              # an answer that is held back until there is news
    assert q.left(20.0) == 0
    for n in range(40):                                             # every second the same small question
        q.begin(n, "GET", "https://a/new?t=%d" % n, float(n))
        q.part(n, 13, n + 0.04)
        q.done(n, n + 0.05, 40)
        if q.left(n + 0.1) == 0:
            break
    assert n <= 22


def test_a_slow_line_gets_its_time():
    """A script of 1 MB at 40 KB a second: the page has not begun before it is there."""
    q = quiet()
    q.begin(1, "GET", "https://a/", 0.0, "Document")
    q.done(1, 1.0, 900)
    q.begin(2, "GET", "https://a/app.js", 1.0, "Script")
    for t in range(2, 27):
        assert q.left(float(t)) > 0
        q.part(2, 40_000, float(t))
    q.done(2, 27.0, 1_000_000)
    assert q.left(27.0) == 10.0 and q.left(37.0) == 0
    q = quiet()                                                     # the first piece takes long, too
    q.begin(1, "GET", "https://a/app.js", 1.0, "Script")
    assert q.left(25.0) > 0 and q.left(1.0 + R.STALL) == 0            # but nobody waits for ever for one that never comes
    q = quiet(60)
    q.begin(1, "GET", "https://a/", 0.0, "Document")
    for t in range(1, 60):
        q.part(1, 16_000, float(t))
    assert q.left(60.0) == 0                                        # never more than the person's own time


def test_an_answer_that_is_still_arriving_is_no_waiting():
    q = quiet()
    q.begin(1, "GET", "https://a/history", 5.0)
    for t in range(6, 40, 3):
        q.part(1, 9000 + t, float(t))
        assert q.left(float(t)) > 0
    assert q.left(39.0) == 10.0


def test_an_open_connection_gets_the_time_to_bring_what_is_new():
    q = quiet()
    q.connect("ws", 2.0)
    assert q.left(25.0) == 2.0 + R.OPEN - 25.0 and q.left(2.0 + R.OPEN) == 0     # one that never says a word
    q = quiet()
    q.connect("ws", 2.0)
    for t in range(3, 90):                                          # a ping each second, the message after 26 s
        q.part("ws", 24, float(t))
        if t == 26:
            q.part("ws", 700, 26.0)
        if q.left(float(t)) == 0:
            break
    assert t == 2 + R.TALKS                                         # pings alone do not keep it open longer


def test_frames_that_differ_are_life_and_pings_are_not():
    q = quiet()
    q.connect("ws", 1.0)
    for t in range(2, 100, 5):                                      # a chat that fetches its history
        q.part("ws", 300 + 37 * t, float(t))
        assert q.left(float(t)) > 0
    assert q.left(110.0) == 0
    q = quiet()
    assert [q.is_regular("ws", 40, t) for t in (0.0, 20.0, 40.0, 60.0, 80.0)] == [False, False, True, True, True]
    assert not q.is_regular("ws", 40, 83.0)                         # the same size, but out of step: something has happened


def test_a_page_that_never_gets_quiet_is_ended():
    q, t = quiet(60), 0.0
    while q.left(t) > 0:
        q.begin(t, "GET", "https://a/%s" % t, t)
        q.done(t, t + 0.1, 9000)
        t += 0.5
        assert t < 61
    assert t >= 60
    q = quiet(180)                                                  # nor does a picture that hangs hold it for ever
    q.begin(1, "GET", "https://ads/pixel.gif", 1.0, "Image")
    assert q.left(21.0) == 0


def test_the_same_address_with_much_in_it_counts():
    """One address for everything (GraphQL): what is large is not a question for news."""
    q = quiet()
    for n in range(12):
        q.begin(n, "POST", "https://a/graphql", n * 2.0)
        q.done(n, n * 2.0 + 0.5, 60_000)
    assert q.left(23.0) > 5


def test_a_rest_goes_by_the_round():
    assert R.rest(100, False) == 100 and R.rest(100, True) == 300
    a = app(every=5)
    others = [(dict(a, id=str(n)), 70) for n in range(4)]
    assert R.pace(a, others[:1], False) == (70, 300)                    # one chat: as chosen
    took, real = R.pace(a, others, True)
    assert took == 280 and 1115 <= real <= 1125                         # four: a quarter of the time on battery
    assert 555 <= R.pace(a, others, False)[1] <= 565
    slow = [(a, 70)] + [(dict(app(every=60), id="x"), 70)] * 2                # what is asked rarely takes little of it
    assert R.pace(a, slow, True)[1] < 340 and R.pace(slow[1][0], slow, True)[1] == 3600
    assert R.pace(a, [], True) == (R.USUAL, 300)


def test_the_page_says_what_comes_of_it():
    a = app(every=5)
    few = words.explained(app(every=15), 21, 21, 900, 900)
    assert "little power" in few and "With these apps" not in few
    much = words.explained(a, 70, 280, 560, 1120)
    assert "With these apps a check takes about 5 minutes, so each is looked at about every 19 minutes on battery and every 9 on mains." in much
    assert "little power" not in words.explained(a, 70, 70, 300, 300) and "about a quarter of the time" in words.explained(a, 70, 70, 300, 300)
    assert "power" in words.better_connected(a, 70) and "MB of memory" in words.better_connected(a, 70)
    assert words.better_connected(app(every=15), 70) is None and words.better_connected(a, 21) is None
    assert R.usual(state(), 60) == 60 and R.usual(state(usual=60), 90) == 70


def test_the_number_in_a_title():
    for title, count in (("(3) Chat", 3), ("(12+) WhatsApp", 12), ("Inbox (4) - a@example.org - Mail", 4), ("Chat", 0), ("", 0), (None, 0),
                         ("Report (2024) - Archive", 0), ("Episode (3)", 0), ("About (12) monkeys", 0), ("(x) Chat", 0), ("((3)) Chat", 0)):
        assert R.count_of(title) == count, title
    assert R.closed_with(state(), "(2) Chat")["count"] == 2 and R.closed_with(state(), None)["count"] == -1


# ---- messages
def test_a_greeting_that_comes_every_time_is_quiet_the_second_time():
    m = R.Messages(0.0)
    assert m.take(("", "3 new messages", ""), 2.0) == "show"
    again = R.Messages(1000.0, m.greeted())
    assert again.take(("", "3 new messages", ""), 1002.0) == "quiet"
    assert again.take(("", "4 new messages", ""), 1003.0) == "show"
    assert again.take(("", "3 new messages", ""), 1100.0) == "show"       # said later: that is a message
    third = R.Messages(2000.0, again.greeted())
    assert third.take(("", "3 new messages", ""), 2001.0) == "quiet"       # it goes on greeting


def test_no_site_can_cover_the_screen():
    m = R.Messages(0.0)
    got = [m.take(("", "Spam %d" % n, ""), 1.0 + n / 100) for n in range(500)]
    assert got.count("show") == R.Messages.MANY and m.take(("", "later", ""), 90.0) == "show" and len(m.greeted()) <= 30


def test_does_it_ask_who_one_is():
    start = "https://chat.example.org/inbox"
    for end in ("https://chat.example.org/login?next=/inbox", "https://accounts.google.com/v3/x", "https://login.microsoftonline.com/common/oauth2",
                "https://chat.example.org/users/sign_in", "https://chat.example.org/auth/realms"):
        assert R.looks_signed_out(start, end), end
    assert not R.looks_signed_out("https://bank.example/", "https://bank.example/accounts/overview")
    for end in (start, start + "/", "https://chat.example.org/inbox/7", "https://chat.example.org/t/author/login-problems", "about:blank"):
        assert not R.looks_signed_out(start, end), end
    assert not R.looks_signed_out("https://a.example/login", "https://a.example/login")
    # an app whose own address is one of those
    assert not R.looks_signed_out("https://account.example.org/", "https://account.example.org/devices")
    assert not R.looks_signed_out("https://a.example/auth/", "https://a.example/auth/keys")
    assert R.looks_signed_out("https://account.example.org/", "https://account.example.org/login")


def test_nothing_new_is_said_only_of_a_site_that_can_tell():
    a = app()
    assert words.asked(a, "", state(result=R.OK, proved=True, took=40))[0] == "Nothing new from Chat"
    title, text = words.asked(a, "", state(result=R.OK, took=40))
    assert title == "Chat showed no message" and "signed in" in text
    assert words.asked(a, "", state(result=R.LIMIT, proved=True, took=180))[0] == "Chat showed no message"
    assert words.asked(a, "", state(result=R.OK, proved=True, count=3))[0] == "3 unread in Chat"
    assert "sign-in" in words.asked(a, "", state(result=R.SIGNED_OUT, proved=True))[0]


def test_a_connections_line():
    def clock(when):
        return "%d:00" % when
    line = state(running="stay", started=3, when=5, result=R.OK)
    assert words.connected(dict(line, result=""), clock) == "Connecting…"
    assert words.connected(line, clock) == "Connected since 5:00" and words.connected(state(), clock) == "Not connected now"
    for result in (R.UNREACHABLE, R.OFFLINE, R.SIGNED_OUT):
        assert "Connected" not in words.connected(dict(line, result=result), clock)


# ---- words
def test_the_last_checks_line():
    def clock(_when):
        return "14:02"
    assert words.last_check(state(), clock) == "Not checked yet"
    assert words.last_check(state(when=5), clock) == "Open until 14:02"
    assert words.last_check(state(when=5, took=25.4, bytes=1_230_000, result=R.OK), clock) == "Last check 14:02, 25 seconds, 1.2 MB"
    assert words.last_check(state(when=5, took=1, bytes=300, messages=1, result=R.OK), clock) == "Last check 14:02, 1 second, 1 KB, 1 message"
    assert words.last_check(state(when=5, took=180, result=R.LIMIT), clock) == "Last check 14:02, 3 minutes. It took all its time"
    assert words.every(60) == "hour" and words.every(5) == "5 minutes" and words.seconds(61) == "1 minute 1 second"
