"""What the keyboard makes of the letters: three words over the keys, a slip put right with
the space after it, the words a person taught it. No GTK, no Wayland (tests/mobile/test_words.py);
osk.py starts it, keyboard.py shows what it says.

What it does and what it leaves alone
    A word it knows is never changed, in either language. So is one with a capital somebody
    set by hand, with a digit in it, or typed on the page of signs.
    A changed word comes back with the next Backspace, and is known from then on.
    Two words are offered only after the app said what stands before the cursor, and only a
    word that is really there is taken away: an app that says nothing gets letters, no more.
    Not in passwords, addresses, numbers (keymodel.secret) and terminals; in a private tab nothing is learned.
    A piece of something else (x7kqzt9, name@somewhere, a/path) is no word: it is neither changed nor learned.

What it keeps: ~/.local/share/kite/keyboard/words.json, for its owner to read only: words it did
not know that were typed twice, and which word followed which. Never sentences, nothing leaves the phone.
What was typed once is known to this program only, and gone with it: it may have been a password a page shows.
Settings > Keyboard shows, switches off and forgets it.
"""
import json
import os
import time

try:
    from . import keymodel as K, wordlist as W
except ImportError:                         # the tests, by themselves
    import keymodel as K
    import wordlist as W

FOLDER = "/usr/share/kite/mobile/words"
LETTERS_IN = "'-"
MARKS = ".,?!:;)"
OPENS = "\"'([{<\u201c\u201e\u2018\u00ab\u00bf\u00a1-\u2013\u2014*~"     # may stand right before a word; a digit, @, / or _ makes it a piece of something else
DOTS = "\u25cf\u2022\u2219\u2217\u2731\u26ab*"                         # what a hidden field shows for a letter
LANGUAGES = ("en", "id")
OTHER = 26                                  # what a word of the language costs that was not written lately
KNOWN_AT_MOST, PAIRS_AT_MOST = 1500, 3000
SAVE_AFTER = 40                             # words, and whenever the keyboard goes
STALE_S, TRAIL = 10, 200                    # how long an app may be late with its news, and how many letters behind


def data_path():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "kite", "keyboard", "words.json")


def settings_path():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "kite", "keyboard.json")


def _zone():
    try:
        return os.path.realpath("/etc/localtime").split("zoneinfo/", 1)[1]
    except IndexError:
        return ""


def usual(locale=None, zone=None):
    """The languages somebody gets who has chosen none: what the phone speaks, and in Indonesia both. Another language than these
    two has no list: its words would all be taken for slips."""
    locale = locale if locale is not None else os.environ.get("LC_ALL") or os.environ.get("LANG") or "C"
    zone = zone if zone is not None else _zone()
    speaks = locale[:2].lower()
    if speaks not in ("en", "id", "c", "c.", "po"):
        return []
    there = speaks == "id" or locale[3:5] == "ID" or zone in ("Asia/Jakarta", "Asia/Pontianak", "Asia/Makassar", "Asia/Jayapura")
    return ["id", "en"] if speaks == "id" else ["en", "id"] if there else ["en"]


def settings():
    """{"suggest", "correct", "learn", "languages"}"""
    out = {"suggest": True, "correct": True, "learn": True, "languages": usual()}
    try:
        with open(settings_path(), encoding="utf-8") as f:
            said = json.load(f)
        for key in ("suggest", "correct", "learn"):
            if isinstance(said.get(key), bool):
                out[key] = said[key]
        if isinstance(said.get("languages"), list):
            out["languages"] = [x for x in said["languages"] if x in LANGUAGES]
    except (OSError, ValueError, AttributeError):
        pass
    return out


def save_settings(**changes):
    now = settings()
    now.update(changes)
    _write(settings_path(), now)


def _write(path, what):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    new = "%s.%d" % (path, os.getpid())
    try:
        with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(what, f, ensure_ascii=False)
        os.replace(new, path)
    except OSError:
        if os.path.exists(new):
            os.unlink(new)
        raise


class Memory:
    """What this person writes: {word: times}, [word, next]: times."""

    def __init__(self, path=None):
        self.path = path or data_path()
        self.words, self.pairs, self.unsaved = {}, {}, 0
        self.stamp, self.unread = None, False
        self.load()

    def load(self):
        self.unread = False
        try:
            with open(self.path, encoding="utf-8") as f:
                self.stamp = os.fstat(f.fileno()).st_mtime_ns
                said = json.load(f)
            self.words = {str(w): int(n) for w, n in said["words"].items()}
            self.pairs = {str(w): {str(x): int(n) for x, n in more.items()} for w, more in said["pairs"].items()}
        except FileNotFoundError:
            self.words, self.pairs = {}, {}
        except OSError as e:                    # it is there: not to be written over with the little that is known since
            self.words, self.pairs, self.unread = {}, {}, True
            print("kite-mobile-keyboard: the words cannot be read: %s" % e, flush=True)
        except (ValueError, KeyError, AttributeError, TypeError):
            self.words, self.pairs = {}, {}

    def again(self):
        """Settings may have forgotten it all, or a backup brought it back."""
        try:
            now = os.stat(self.path).st_mtime_ns
        except OSError:
            now = None
        if now != self.stamp or self.unread:
            self.unsaved = 0
            self.load()
            self.stamp = now

    def heard(self, word, times=1):
        self.words[word] = min(99, self.words.get(word, 0) + times)
        if len(self.words) > KNOWN_AT_MOST:             # the rare ones go, and the older of them first
            for old in sorted(self.words, key=self.words.get)[:KNOWN_AT_MOST // 10]:
                del self.words[old]
        self.unsaved += 1

    def followed(self, word, after):
        more = self.pairs.pop(word, {})
        self.pairs[word] = more                         # used last: at the end
        more[after] = min(99, more.get(after, 0) + 1)
        if len(more) > 8:
            del more[min(more, key=more.get)]
        while len(self.pairs) > PAIRS_AT_MOST:
            del self.pairs[next(iter(self.pairs))]
        self.unsaved += 1

    def knows(self, word):
        return self.words.get(word, 0) >= 2 or self.words.get(word.lower(), 0) >= 2

    def save(self):
        if self.unsaved and not self.unread:
            self.unsaved = 0
            try:
                _write(self.path, {"words": {w: n for w, n in self.words.items() if n >= 2}, "pairs": self.pairs})
                self.stamp = os.stat(self.path).st_mtime_ns
            except OSError as e:
                print("kite-mobile-keyboard: the words are not kept: %s" % e, flush=True)


def forget():
    for path in (data_path(), _used_path()):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass


def pictures(folder=None):
    """{group: [emoji]}"""
    out = {}
    try:
        with open(os.path.join(folder or os.environ.get("KITE_WORDS") or FOLDER, "emoji.txt"), encoding="utf-8") as f:
            for line in f:
                name, sign, many = line.partition(":")
                if sign and not line.startswith("#"):
                    out[name] = many.split()
    except OSError:
        pass
    return out


def _used_path():
    return os.path.join(os.path.dirname(data_path()), "emoji.json")


def used_pictures():
    try:
        with open(_used_path(), encoding="utf-8") as f:
            return [p for p in json.load(f) if isinstance(p, str)][:24]
    except (OSError, ValueError, TypeError):
        return []


def keep_used_pictures(used):
    try:
        _write(_used_path(), used)
    except OSError as e:
        print("kite-mobile-keyboard: %s" % e, flush=True)


_names = [None]


def names(now=frozenset()):
    """The words of the names in Contacts, in small letters: nobody's name is a slip. Read again only when somebody was added."""
    path = os.environ.get("KITE_CONTACTS_DB") or os.path.join(os.path.dirname(os.path.dirname(data_path())), "calls", "contacts.db")
    try:
        stamp = max(os.stat(p).st_mtime_ns for p in (path, path + "-wal") if os.path.exists(p))
    except ValueError:
        return set()
    if stamp == _names[0]:
        return now
    import sqlite3
    out = set()
    try:
        book = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=0.2)
        try:
            for (name,) in book.execute("SELECT name FROM people WHERE deleted IS NULL LIMIT 5000"):
                out.update(w.lower() for w in (name or "").replace("-", " ").split() if len(w) >= 3 and w.isalpha())
        finally:
            book.close()
    except sqlite3.Error:
        return now
    _names[0] = stamp
    return out


def _split(text):
    """The word at the end of TEXT."""
    at = len(text)
    while at and (text[at - 1].isalpha() or text[at - 1] in LETTERS_IN and at > 1 and text[at - 2].isalpha()):
        at -= 1
    return text[at:]


class Typist:
    """One field after the other. The keyboard tells what happens; the answers are None (do as usual) or
    (LETTERS to take away before the cursor, TEXT to put there)."""

    def __init__(self, folder=None, memory=None, chosen=None):
        folder = folder or os.environ.get("KITE_WORDS") or FOLDER
        self.words = W.Words(os.path.join(folder, "en-id.words"))
        self.next = {}
        try:
            with open(os.path.join(folder, "next.txt"), encoding="utf-8") as f:
                for line in f:
                    word, _, more = line.partition(":")
                    self.next.setdefault(word, []).extend(more.split())
        except OSError:
            pass
        self.memory = memory if memory is not None else Memory()
        self.names = set()                              # people's, from Contacts: known, and offered
        self.bias = 0.0                                 # over 0: English lately, under: Indonesian
        self.places = {}
        self.chosen = chosen or settings()
        self.on = False
        self.reset()

    # -- the field
    def choose_settings(self, chosen):
        self.chosen = chosen
        self.reset()

    def field(self, purpose=K.NORMAL, hints=0, fresh=True, search=False, since=None):
        """Another field, or other news of this one. SEARCH: one looks for names of all kinds there, and nothing is put right.
        SINCE: when it got the focus; a busy compositor may take seconds to say what it is for."""
        self.on = bool(not self.unsure and self.chosen["suggest"] and self.chosen["languages"] and purpose in (K.NORMAL, K.ALPHA, K.NAME) and
                       not K.secret(purpose, hints))
        self.name = purpose == K.NAME or search         # nobody's name is a slip
        self.hidden = False
        if fresh:
            self.quiet = self.kept_out > (since if since is not None else time.monotonic()) - 1.0
            self.reset()

    def reset(self):
        self.text = None                                # before the cursor, as far as we know; None: nobody said
        self.told = False                               # the app says what stands there
        self.open, self.stale = True, []                # the cursor's place is not known: text is what was typed since; STALE: what stood
        #                                                 there before, and news of it may still be on its way
        self.lost, self.doubt, self.agreed = False, 0, ""                 # so often the app has to agree with us before it is told; what it last agreed to
        self.behind = ""
        self.past = []                                  # (when, text) as it was: news of the app that is late
        self.search, self.word = W.Search(self.words), ""
        self.by_hand = False                            # a capital somebody set
        self.undo = None                                # (what stands there now, what was typed)
        self.spaced = False                             # the last space came with a word that was tapped
        self.shown = None
        self.jumped, self.begun = 0.0, time.monotonic() # when the app said that the cursor is somewhere else; when the field was entered

    def left(self):
        """The focus is on its way to another field: what is known of this one counts no longer, and what that one is for nobody
        has said yet."""
        self.on, self.unsure = False, True
        self.reset()

    def tapped(self, when):
        """A finger was in the app at WHEN, and may have moved the cursor: until the app says where it is nothing is taken away
        that might stand somewhere else by now. It may have been quicker than the news of the tap."""
        if max(self.jumped, self.begun) < when - 0.6:
            self.moved()

    def keys_at(self, places):
        self.places = places

    def said(self, before, behind="", marked=False):
        """The app: the text BEFORE the cursor (None: it does not say) and BEHIND it; MARKED: something is selected."""
        if before is None or marked:
            self.told = False
            self._begin(None)
            return
        now = time.monotonic()
        if self.open:
            self._found_again(before, behind, now)
            return
        self.behind = behind
        if self.text is not None and self._same(before, self.text):
            if self.doubt and self.agreed != before[-64:]:
                self.doubt, self.agreed = self.doubt - 1, before[-64:]
            self.text, self.told = before, not self.doubt
            return
        self.past = [(t, x) for t, x in self.past if now - t < STALE_S]
        if any(self._same(before, x) for _t, x in self.past):
            return                                      # how it was a moment ago: more has been typed since
        # Something else than we thought. If the app has put it there it is right; if it is only late, more of what was typed is on
        # its way: nothing is taken away until it has agreed with us twice.
        in_flight = bool(self.past or self.doubt)
        self.jumped = now
        self.hidden = self.hidden or bool(self.word) and before[-1:] in tuple(DOTS)     # hidden, and GTK 3 does not say so by itself
        self._begin(before)
        self.doubt, self.told = 2 * in_flight, not in_flight

    def _found_again(self, before, behind, now):
        """The first news after the cursor was put somewhere: not that of before (a busy app is seconds late), and what was typed
        since may be in it or still on its way. Where that cannot be told nothing is taken away, until the next news."""
        typed = self.text or ""
        if any(self._same(before, x) for x in self.stale):
            return
        known = next((x for x in (typed, *(x for _t, x in reversed(self.past))) if before.endswith(x)), "")
        if len(known) == 1 or not typed.startswith(known):
            return
        begin, word, lost = before[:len(before) - len(known)], self.word, self.lost
        search, by_hand = self.search, self.by_hand
        self.behind = behind
        self._begin(before + typed[len(known):])
        if word and self.word == word:                          # with the places it was touched at
            self.search, self.by_hand = search, by_hand
        self.past = [(now, (begin + typed[:n])[-64:]) for n in range(len(known), len(typed))]
        self.doubt = 2 if lost else 1 if typed else 0
        self.told, self.jumped = not self.doubt, now

    @staticmethod
    def _same(one, other):
        size = min(len(one), len(other), 48)
        return one[len(one) - size:] == other[len(other) - size:] and (len(one) == len(other) or size == 48)

    def _begin(self, text):
        """The cursor is somewhere else; TEXT None: nobody has said where."""
        # (put elsewhere before we had found it again: news of the place before may come first)
        self.lost = text is None and (self.open or self.doubt > 0)
        self.open, self.doubt, self.agreed = text is None, 0, (text or "")[-64:]
        self.stale = [*self.stale, *(x for _t, x in self.past), (self.text or "")[-64:]][-TRAIL:] if self.open else []
        self.text, self.undo, self.spaced, self.shown = text, None, False, None
        self.past = []
        self.search, self.word, self.by_hand = W.Search(self.words), "", False
        if text and not self.behind[:1].isalpha():
            for letter in _split(text):
                self._letter(letter)
            self.by_hand = self.word[1:] != self.word[1:].lower()

    def _put(self, text):
        self.past = [*self.past[-TRAIL:], (time.monotonic(), (self.text or "")[-64:])]
        self.text = (self.text or "") + text

    quiet, kept_out, hidden, unsure = False, -9.0, False, False
    gone = ""                                           # the letters taken away last: the protocol counts them in bytes

    def _cut(self, count):
        self.gone = (self.text or "")[-count:] if count else ""
        self.past = [*self.past[-TRAIL:], (time.monotonic(), (self.text or "")[-64:])]
        self.text = (self.text or "")[:-count or None]

    def _letter(self, letter, x=None, y=None):
        small = letter.lower()
        self.word += letter
        self.search.add(W.near(self.places, x, y, small) if small in self.places else {small: 0})

    # -- what is typed
    def typed(self, text, x=None, y=None, by_hand=False):
        """TEXT is about to be typed by a key touched at X, Y. BY_HAND: with a capital the person asked for."""
        if not self.on or self.hidden:
            return None
        self.shown = None
        undo, self.undo = self.undo, None
        spaced, self.spaced = self.spaced, False
        if len(text) == 1 and (text.isalpha() or text in LETTERS_IN and self.word):
            self.by_hand = self.by_hand or by_hand and text.isupper()
            self._letter(text, x, y)
            self._put(text)
            return None
        if spaced and text in MARKS and self._ends(" "):        # "word ." after a word that was tapped
            self._cut(1)
            self._put(text)
            return 1, text
        if text == " " and self.text and self.told and not self.word and len(self.text) > 1 and self.text[-1] == " " and \
                self.text[-2].isalnum() and self.chosen["correct"] and undo is None and self._twice():
            self._cut(1)
            self._put(". ")
            return 1, ". "
        self.space_at = time.monotonic() if text == " " else 0.0
        answer = None
        if self.word and (text == " " or text in MARKS or text == "\n"):
            better = self.better()
            if better is not None:
                was = self.word
                answer = len(was), better + text
                self._learn(better, sure=False)
                self._cut(len(was))
                self._put(better + text)
                self.search, self.word, self.by_hand = W.Search(self.words), "", False
                self.undo = better + text, was
                return answer
        self._done(text == " " or text in MARKS or text == "\n")
        self._put(text)
        return None

    def _piece(self):
        """The word hangs on something that is none: the rest of a password, an address, a number of an order."""
        before = (self.text or "")[:-len(self.word) or None] if self.word else (self.text or "")
        return bool(before) and not before[-1].isspace() and before[-1] not in OPENS

    space_at = 0.0

    def _twice(self):
        return time.monotonic() - self.space_at < 0.6

    def _ends(self, text):
        return self.told and (self.text or "").endswith(text)

    def _done(self, whole=True):
        """The word stands as it is. WHOLE: what comes after it ends a word."""
        if self.word and whole:
            self._learn(self.word, sure=True)
        self.search, self.word, self.by_hand = W.Search(self.words), "", False

    def backspace(self):
        if not self.on or self.hidden:
            return None
        self.shown, self.spaced = None, False
        undo, self.undo = self.undo, None
        if undo and self._ends(undo[0]):
            put, was = undo
            self._cut(len(put))
            self._put(was)
            for letter in was:
                self._letter(letter)
            if self.learns():
                self.memory.heard(was.lower(), 2)               # said twice: with the letters, and by taking ours back
            return len(put), was
        if self.text:
            gone = self.text[-1]
            self._cut(1)
            if self.word and gone == self.word[-1]:
                self.word = self.word[:-1]
                self.search.back()
                self.by_hand = self.by_hand and bool(self.word)
            else:                                               # back into the word before
                self.search, self.word = W.Search(self.words), ""
                for letter in _split(self.text):
                    self._letter(letter)
        else:
            self.word, self.search, self.lost = "", W.Search(self.words), True     # a letter went, and nobody knows which
        return None

    def moved(self):
        """The cursor was moved from the keyboard: the app says where it is."""
        self._begin(None)
        self.told = False

    # -- what it thinks
    def _costs(self):
        chosen = self.chosen["languages"]
        en = 0 if self.bias >= 0 else -self.bias * OTHER
        ind = 0 if self.bias <= 0 else self.bias * OTHER
        return (en if "en" in chosen else W.NONE), (ind if "id" in chosen else W.NONE)

    def known(self, word=None):
        word = (self.word if word is None else word).lower()
        if not word or self.memory.knows(word) or word in self.names:
            return True
        node = self.words.find(word)
        if node is None:
            return False
        en, ind = self._costs()
        return (en != W.NONE and self.words.en[node] != W.NONE) or (ind != W.NONE and self.words.id[node] != W.NONE)

    def _like(self, word):
        """WORD with the capitals that were typed."""
        typed = self.word
        if len(typed) > 1 and typed.isupper():
            return word.upper()
        return word[:1].upper() + word[1:] if typed[:1].isupper() else word

    def _found(self):
        en, ind = self._costs()
        out = []
        for score, error, node, more in self.search.found(5, en, ind):
            word = self.words.spelled(node)
            if word:
                out.append((score, error, self._like(self.words.written(node, word)), more))
        begun = self.word.lower()
        if len(begun) >= 2:
            for word, times in self.memory.words.items():
                if times >= 2 and word.startswith(begun) and word != begun:
                    out.append((52 - 2 * min(times, 10) + 2.5 * (len(word) - len(begun)), 0, self._like(word), 1))
            for name in self.names:
                if name.startswith(begun) and name != begun:
                    out.append((70 + 2.5 * (len(name) - len(begun)), 0, self._like(name[:1].upper() + name[1:]), 1))
        out.sort(key=lambda entry: entry[0])
        return out

    def better(self):
        """The word to put in place of what was typed, or None."""
        word = self.word
        if not self.on or not self.chosen["correct"] or self.name or not self.told or not self._ends(word) or self.behind[:1].isalnum() or \
                self._piece():
            return None
        node = self.words.find(word.lower())
        if self.known():
            if node is None or self.memory.knows(word) or self.by_hand:
                return None
            written = self._like(self.words.written(node, word.lower()))
            return written if written != word and not word.isupper() else None      # monday, i
        if self.by_hand or len(word) < 2 or len(word) > 24:
            return None
        whole = [f for f in self._found() if not f[3]]
        if not whole:
            return None
        score, error, best, _more = whole[0]
        size = len(word)
        allowed = 8 if size < 3 else 45 if size == 3 else 62 if size < 6 else 75 if size < 8 else 118
        often = (score - error) / W.WEIGHT
        if error > allowed or often > (75 if size <= 3 else 110 if size < 6 else 140):
            return None
        if len(whole) > 1 and whole[1][0] - score < 7:          # it could be either
            return None
        return best

    def offers(self):
        """[(word, kind)] for the strip: "typed" what stands there and would be changed, "sure" what the space will put there,
        "word" all else. At most three, the best in the middle of three."""
        if not self.on or self.hidden:
            return []
        if self.shown is None:
            self.shown = self._offers()
        return self.shown

    def _offers(self):
        if self.text is None or not self.told and not self.word:
            return []
        if not self.word:
            return [(w, "word") for w in self._follows()]
        if not self.told or not self._ends(self.word) or self.behind[:1].isalnum():
            return []
        better = self.better()
        if better is not None:
            more = [w for *_x, w, _more in self._found() if w not in (better, self.word)]
            return [(self.word, "typed"), (better, "sure"), *[(w, "word") for w in more[:1]]]
        out = []
        for _score, error, word, more in self._found():
            if word != self.word and word not in out and (more or error <= 62) and not (self.known() and error > 45):
                out.append(word)
        out = out[:3]
        if len(out) == 3:
            out = [out[1], out[0], out[2]]
        return [(w, "word") for w in out]

    def _follows(self):
        """What may come next: this person's own habit first."""
        text = (self.text or "")
        if not text.endswith(" ") or len(text) < 2 or not (text[-2].isalpha()):
            return []
        last = _split(text[:-1]).lower()
        own = self.memory.pairs.get(last, {})
        out = [w for w, n in sorted(own.items(), key=lambda item: -item[1]) if n >= 2]
        en, ind = self._costs()
        for word in self.next.get(last, ()):
            node = self.words.find(word.lower())
            if node is not None and word not in out and (en != W.NONE and self.words.en[node] != W.NONE or
                                                         ind != W.NONE and self.words.id[node] != W.NONE):
                out.append(word)
        out = out[:3]
        return [out[1], out[0], out[2]] if len(out) == 3 else out

    def choose(self, word):
        """WORD of the strip was tapped. "typed" stands as it is, and is known from now on."""
        count = len(self.word)
        if not self.on or not self.told or count and not self._ends(self.word):
            return None
        same = word == self.word
        if same and self.learns():
            self.memory.heard(word.lower(), 2)
        self._learn(word, sure=not same)
        gap = "" if self.behind[:1].isspace() else " "
        self.search, self.word, self.by_hand, self.undo, self.shown = W.Search(self.words), "", False, None, None
        self._cut(count)
        self._put(word + gap)
        self.spaced = bool(gap)
        return count, word + gap

    # -- what it learns
    def private(self):
        """The app: this field is in a private tab. (GTK 3 has no hint for that.) Its word may be here before the field's."""
        self.kept_out = time.monotonic()
        self.quiet = True

    def learns(self):
        return self.chosen["learn"] and not self.quiet

    def _learn(self, word, sure):
        low = word.lower().strip(LETTERS_IN)
        node = self.words.find(low)
        if node is not None:
            en, ind = self.words.en[node], self.words.id[node]
            says = (1 if ind == W.NONE else -1 if en == W.NONE else max(-1.0, min(1.0, (ind - en) / 25.0)))
            self.bias = max(-1.0, min(1.0, 0.75 * self.bias + 0.35 * says))
        if not self.learns() or not low or self.name or self._piece():
            return
        if node is None and sure and self.told and 2 <= len(low) <= 24 and not (len(word) > 1 and word.isupper()):
            self.memory.heard(low)
        text = self.text or ""
        before = text[:len(text) - len(self.word)] if self.word and text.endswith(self.word) else text
        if before.endswith(" ") and self.told:
            last = _split(before[:-1]).lower()
            if last and (node is not None or self.memory.knows(low)) and not (node is not None and self.words.flags[node] & W.UNSAID):
                self.memory.followed(last, self.words.written(node, low) if node is not None else low)
        if self.memory.unsaved >= SAVE_AFTER:
            self.memory.save()
