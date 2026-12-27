"""Between a page's sign-in and the saved passwords: what the part beside the page (signin.js) says, checked against what
WebKit says. No widgets.

Which site it is comes from the address WebKit has loaded into the tab and from its certificate, never from the page. A
page's process that somebody has taken over can still say anything here: it can ask for its own site's password, and gets
it only when a person taps on the button that names it. It cannot ask for another's."""
import json
import time

import gi

gi.require_version("JavaScriptCore", "4.1")
from gi.repository import GLib, JavaScriptCore  # noqa: E402

from . import address  # noqa: E402

HANDLER = "kitesignin"
LARGEST = 16000                 # signs in one message
AFTER_LOAD = 1500               # ms a new page has to show its form again
LONGEST_LOAD = 10000            # ms, for a page that never finishes
SOON = 20                       # seconds between the sign-in and the end of a window that was opened for it
VALID = 90                      # seconds between the sign-in and the page that follows it
NAME_KEPT = 600                 # seconds between a first step with the name and a second with the password
MOST_ASKED = (25, 5)            # fields in so many seconds: no finger does more
MOST_MADE = 5                   # times a page may send a strong password again, with another name (the first was taken)
ONCE = 600                      # seconds in which "Not now" counts for the very same sign-in


def _plain(text):
    """A name without what no keyboard types. What only turns a line around stays in it and is taken out where it is shown."""
    return "".join(c for c in text if c.isprintable() or c in "\u200c\u200d").strip()


class Ask:
    """A field has the finger, and may be filled in. FOR: "login" or "new"; ANSWER goes to that very frame, once."""

    def __init__(self, place, message, reply, context):
        self.place, self._reply, self._context = place, reply, context
        self.held = False                       # a sheet or the PIN has the focus for it: the page has only lost that
        self.wants = "new" if message.get("for") == "new" else "login"
        longest = message.get("longest")
        self.longest = longest if isinstance(longest, int) and 0 < longest < 10000 else 0
        self.framed = bool(message.get("chain"))
        self.mark = (str(message.get("frame"))[:20], message.get("number") if type(message.get("number")) is int else 0)
        self.sends = None                       # the site a form's content goes to, when that is another one
        self.only_name = self.wants == "login" and message.get("secret") is not True

    @property
    def open(self):
        return self._reply is not None

    def answer(self, what=None):
        """WHAT: {"name", "secret"} or {"fresh"}; None: nothing, which the page does not hear of."""
        reply, self._reply = self._reply, None
        if reply is not None:
            reply.return_value(JavaScriptCore.Value.new_string(self._context, json.dumps(what)))


class Attempt:
    """What was sent with a sign-in, until it is known whether it worked."""

    def __init__(self, place, role, name, secret, old):
        self.place, self.role, self.name, self.secret, self.old = place, role, name, secret, old
        self.at = time.monotonic()
        self.made = None                        # with a strong password of ours: {"id": what it is kept as}


def nobody(value, reply):
    """A page that is on its way out."""
    Ask("", {}, reply, value.get_context()).answer()
    return True


def _words(value, most):
    return value[:most] if isinstance(value, str) else ""


class SignIn:
    """One tab's. Tells it through `tab.on`: "signin-field" (Ask), "signin-left", "signed-in" (Attempt), "signin-made"
    (Attempt with the strong password we made: it is kept at once, whatever the site says)."""

    def __init__(self, tab):
        self.tab = tab
        self.ask = self.attempt = None
        self.made = None                        # (place, strong password, {"id", "times"}) put into this page's fields
        self.filled = 0.0                       # when we last filled something in
        self.arrived = 0.0                      # when this page came
        self.asked = []                         # when it last asked for something
        self.sent = {}                          # what was sent with a sign-in, whatever page it was: when
        self.declined = {}                      # sign-ins that were not to be saved now (their hash alone): when
        self.named = None                       # (site, name, when) of a first step
        self.loads = 0                          # which load a timer belongs to
        self.form_at = 0.0
        self.shown = set()                      # frames in which a password can be read

    # --- who is speaking -----------------------------------------------------------------
    def place(self, message):
        """host[:port] of the frame that speaks, or None when nothing may be filled in or saved there: the page has a
        good certificate, and it is the page itself or a frame of the same site with nobody else's frame in between."""
        from .engine import site_of
        tab = self.tab
        if tab.view is None or tab.trouble or tab.secure is not True or not tab.there.startswith("https://"):
            return None
        origin, chain = message.get("origin"), message.get("chain")
        if not isinstance(origin, str) or not isinstance(chain, list) or len(chain) > 20:
            return None
        top = address.place_of(tab.there)
        site = site_of(address.host_of(tab.there))
        for one in [origin, *chain]:
            parts = address.split(one) if isinstance(one, str) else None
            if parts is None or parts.scheme != "https" or not parts.hostname or parts.username or site_of(parts.hostname.lower()) != site:
                return None
        place = address.place_of(origin)
        return place if chain or place == top else None

    def sends(self, message):
        """Where the form around the field sends what is in it: None for the site itself (or nobody says), the name of
        another site, or False when it goes there without encryption. Scripts can still do as they like: this is for a
        form that somebody has put into another's page."""
        from .engine import site_of
        goals, other = message.get("action"), None
        if not isinstance(goals, list) or len(goals) > 20:
            return False
        for goal in goals:
            if goal in ("javascript:", "about:"):
                continue                        # (nothing that leads anywhere)
            parts = address.split(goal) if isinstance(goal, str) else None
            if parts is None or parts.scheme != "https" or not parts.hostname:
                return False                    # without encryption, by mail, into another app, or not to be read
            site = site_of(parts.hostname.lower())
            if site != site_of(address.host_of(self.tab.there)):
                other = site
        return other

    # --- what it says -----------------------------------------------------------------------
    def heard(self, value, reply):
        """script-message-with-reply-received: each is answered, most of them with nothing."""
        ask = Ask("", {}, reply, value.get_context())
        text = value.to_string() if value.is_string() else ""
        try:
            message = json.loads(text) if len(text) <= LARGEST else None
        except (ValueError, RecursionError):
            message = None
        kind = message.get("kind") if isinstance(message, dict) else None
        if kind == "field" and self._too_many():
            self._put_away()
        elif kind == "field":
            place, sends = self.place(message), self.sends(message)
            ime = self.tab.ime
            if ime is not None and self.tab.in_sight and message.get("for") != "new":
                ime.name_field()                # whether or not a name is kept for it: the keyboard puts nothing right there
            if self.ask is not None and self.ask.held and self.ask.open:
                pass                            # (the sheet or the PIN's card has just gone: its answer is still on its way)
            elif place and sends is not False and self.tab.in_sight and ime is not None and ime.by_hand():
                self._put_away()
                ask = self.ask = Ask(place, message, reply, value.get_context())
                ask.sends = sends
                self.tab.on("signin-field", ask)
                return True
        elif kind == "plain":
            if self.tab.ime is not None:
                self.tab.ime.name_field(False)
        elif kind == "left":
            if self.ask is not None and not self.ask.held:
                self._put_away()
        elif kind in ("tried", "named", "again", "worked", "form", "shown"):
            getattr(self, "_" + kind)(message)
        ask.answer()
        return True

    def give(self, ask, what):
        """WHAT goes into the page, if the page in this tab says that the question is its own. A window and the page that has
        opened it speak to us through one door, also when WebKit has given each a process of its own (window.open with
        "noopener"): without this a page behind, its process taken over, could ask in the name of the one in front."""
        if not ask.open or self.tab.view is None:
            return ask.answer()

        def told(view, result):
            try:
                own = view.evaluate_javascript_finish(result).to_string() == "true"
            except GLib.Error:
                own = False
            ask.answer(what if own else None)
        return self.tab.view.evaluate_javascript("String(!!globalThis.kiteSignin&&kiteSignin.asks(%s,%d,%s))" % (
            json.dumps(ask.mark[0]), ask.mark[1], json.dumps(ask.framed)), -1, "kite", None, None, told)

    def _too_many(self):
        now = time.monotonic()
        self.asked = [at for at in self.asked if now - at < MOST_ASKED[1]][-MOST_ASKED[0]:] + [now]
        return len(self.asked) > MOST_ASKED[0]

    def _put_away(self):
        ask, self.ask = self.ask, None
        if ask is not None:
            ask.answer()
            self.tab.on("signin-left")

    def _tried(self, message):
        place, secret, ime = self.place(message), _words(message.get("secret"), 4000), self.tab.ime
        if not secret:
            return
        now = time.monotonic()
        self.sent = {s: at for s, at in list(self.sent.items())[-5:] if now - at < VALID}
        for one in (secret, _words(message.get("old"), 4000)):
            if len(one) > 3:                    # (such an address is not written down, wherever it leads)
                self.sent[one] = now
        self.tab.sent()
        if not place or self.tab.private or max(ime.wrote if ime is not None else 0, self.filled) < self.arrived:
            return                              # (nobody has written anything on this page, and neither have we)
        from .engine import site_of
        name = _plain(_words(message.get("name"), 400))
        if not name and self.named and self.named[0] == site_of(place.partition(":")[0]) and time.monotonic() - self.named[2] < NAME_KEPT:
            name = self.named[1]
        role = message.get("role") if message.get("role") in ("login", "new", "change") else "login"
        attempt = Attempt(place, role, name, secret, _words(message.get("old"), 4000))
        if self.made is not None and self.made[:2] == (place, secret):
            self.attempt, attempt.made = None, self.made[2]
            attempt.made["times"] += 1
            if attempt.made["times"] <= MOST_MADE:
                self.tab.on("signin-made", attempt)
        else:
            self.attempt = attempt

    def _named(self, message):
        from .engine import site_of
        place, name = self.place(message), _plain(_words(message.get("name"), 400))
        if place and name:
            self.named = (site_of(place.partition(":")[0]), name, time.monotonic())

    def _again(self, message):
        if self.attempt is not None and self.attempt.place == self.place(message):
            self.attempt.at = time.monotonic()

    def _worked(self, message):
        """The page is where it was, and has no field for a password any more."""
        if self.attempt is not None and self.attempt.place == self.place(message):
            self._done()

    def _form(self, message):
        if self.place(message):
            self.form_at = time.monotonic()

    def _shown(self, message):
        where = str(message.get("frame"))[:20]
        (self.shown.add if message.get("on") is True and len(self.shown) < 50 else self.shown.discard)(where)

    def _done(self):
        attempt, self.attempt = self.attempt, None
        now = time.monotonic()
        self.declined = {k: at for k, at in self.declined.items() if now - at < ONCE}
        if attempt is not None and now - attempt.at < VALID and self._same(attempt) not in self.declined:
            self.tab.on("signed-in", attempt)

    @staticmethod
    def _same(attempt):
        return hash((attempt.place, attempt.name, attempt.secret))

    def not_now(self, attempt):
        """A page that sends the same again and again does not ask again and again."""
        self.declined[self._same(attempt)] = time.monotonic()

    # --- what WebKit says ---------------------------------------------------------------------
    def committed(self):
        """Another page is in the tab. Did the sign-in lead here?"""
        self._put_away()
        self.shown.clear()
        self.made, self.form_at, self.arrived = None, 0.0, time.monotonic()
        self.loads += 1
        if self.attempt is not None:
            if time.monotonic() - self.attempt.at > VALID:
                self.attempt = None
            else:
                self._look_after(LONGEST_LOAD)

    def finished(self):
        if self.attempt is not None:
            self._look_after(AFTER_LOAD)

    def _look_after(self, wait):
        load, attempt = self.loads, self.attempt

        def look():
            view = self.tab.view
            if load == self.loads and self.attempt is attempt and view is not None and not self.tab.trouble:
                view.evaluate_javascript("String(!!globalThis.kiteSignin&&kiteSignin.there())", -1, "kite", None, None, looked)
            return False

        def looked(view, result):
            try:
                again = view.evaluate_javascript_finish(result).to_string() != "false"
            except GLib.Error:
                again = True
            if load != self.loads or self.attempt is not attempt:
                return
            resource = view.get_main_resource()
            answer = resource.get_response() if resource is not None else None
            if again or self.form_at or (answer is not None and answer.get_status_code() >= 400):
                self.attempt = None             # the same question once more, or a refusal: it did not work
            else:
                self._done()
        GLib.timeout_add(wait, look)

    def holds(self, url):
        """Whether the password that was just sent stands in an address (a form that sends it that way)."""
        found = [*self.sent, *([self.made[1]] if self.made else [])]
        parts = address.split(url)
        forms = [parts.path + "?" + parts.query + "#" + parts.fragment if parts else url]
        for _ in range(3 if found else 0):      # (the page after it may carry the whole of it once more: ?from=%2Fin%3Fpass...)
            forms += [address.up.unquote_plus(forms[-1]), address.up.unquote(forms[-1])]
        return any(s in form for s in found for form in forms)

    def fill_named(self, place, name):
        """A first step has its name from us: the second is about the same one."""
        from .engine import site_of
        self.named = (site_of(place.partition(":")[0]), name, time.monotonic())

    def closing(self):
        """A page that closes its own window right after a sign-in in it ("sign in with ...") has got what it wanted."""
        if self.attempt is not None and time.monotonic() - self.attempt.at < SOON:
            self._done()

    def strong(self, ask, secret):
        """The strong password goes into the page."""
        self.made = (ask.place, secret, {"id": None, "times": 0})
        self.filled = time.monotonic()
        self.give(ask, {"fresh": secret})

    def grown_old(self):
        """What was typed for a sign-in that led nowhere is not kept."""
        now = time.monotonic()
        if self.attempt is not None and now - self.attempt.at > VALID:
            self.attempt = None
        self.sent = {s: at for s, at in self.sent.items() if now - at < VALID}

    def end(self):
        """The page's process is gone, or the tab."""
        self._put_away()
        self.attempt = self.made = None
        self.sent = {}
        self.loads += 1
