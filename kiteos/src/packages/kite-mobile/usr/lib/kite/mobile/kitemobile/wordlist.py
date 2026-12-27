"""The keyboard's words: which exist, how common they are, and which one somebody meant
who hit the keys beside it. No GTK (tests/mobile/test_words.py).

The list (scripts/make-words.py in kiteos/src describes the file) is a tree of letters that
is read where it lies: opened with mmap, so only what is looked at is in memory, and the
kernel may drop it at any time.

Costs count tenths of a natural logarithm, smaller is likelier: a word said once in 20,000
costs 99. What was typed wrongly is on the same scale, so the two can be added.

    list = Words(path)
    search = Search(list)
    search.add({letter: cost})      a touch: each letter it may have meant (near() makes that)
    search.back()                   Backspace
    search.found(...)               [(score, error, word)], the best first
"""
import heapq
import mmap
import struct

WORD, CAPITAL, UNSAID, OWN_WAY = 1, 2, 4, 8
NONE = 255

MISSED, MISSED_FIRST = 58, 80       # a letter that was not typed
TWICE = 32                          # ... or the second of a double one; or one typed twice
EXTRA = 62                          # a letter too many
SWAPPED = 42                        # two in the wrong order
SIGN = {"'": 6, "-": 26}            # left out: "dont", "satu satunya"
ACCENT = 6
LIMIT = 125                         # more than two slips is another word
WIDTH = 70                          # how many places in the tree are followed at once
WEIGHT = 0.6                        # of how common a word is, against what was touched

ACCENTS = {"a": "áàâä", "c": "ç", "e": "éèëê", "i": "íï", "n": "ñ", "o": "óôö", "u": "úüñ"}


class Words:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.map = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        magic, self.nodes, self.count, head = struct.unpack("<4sIII", self.map[:16])
        if magic != b"KWL1":
            raise ValueError("not a list of words")
        self.alphabet = self.map[16:16 + head].rstrip(b"\0").decode("utf-8")
        self.index = {c: i for i, c in enumerate(self.alphabet)}
        view, at, n = memoryview(self.map), 16 + head, self.nodes
        self.first = view[at:at + 4 * n].cast("I")
        at += 4 * n
        self.letter, self.en, self.id, self.best, self.flags = (view[at + i * n:at + (i + 1) * n] for i in range(5))
        self.ways = {}
        for line in self.map[at + 5 * n:].decode("utf-8").splitlines():
            node, way = line.split(" ", 1)
            self.ways[int(node)] = way

    def children(self, node):
        packed = self.first[node]
        start = packed >> 8
        return range(start, start + (packed & 255))

    def find(self, word):
        """Its node, or None when it is no word."""
        node = 0
        for c in word:
            want = self.index.get(c)
            for child in self.children(node):
                if self.letter[child] == want:
                    node = child
                    break
            else:
                return None
        return node if self.flags[node] & WORD else None

    def written(self, node, word):
        """WORD (small letters) as it is always written."""
        flags = self.flags[node]
        if flags & OWN_WAY:
            return self.ways[node]
        return word[:1].upper() + word[1:] if flags & CAPITAL else word

    def spelled(self, node):
        """The letters that lead to NODE. The tree has no way up: the numbers of the nodes grow with the letters, so each step is
        looked for by where it must lie."""
        out, at = [], 0
        while at != node:
            # Among the children of AT, breadth first: the last one whose branch begins at or before NODE, level by level
            for child in self.children(at):
                if self._holds(child, node):
                    out.append(self.alphabet[self.letter[child]])
                    at = child
                    break
            else:
                return None
        return "".join(out)

    def _holds(self, top, node):
        """Whether NODE lies in the branch of TOP: its nodes of one level lie side by side."""
        first, low, high = self.first, top, top
        while True:
            if low <= node <= high:
                return True
            if low > node:
                return False
            start = next((first[n] >> 8 for n in range(low, high + 1) if first[n]), None)
            if start is None:
                return False
            last = next(n for n in range(high, low - 1, -1) if first[n])
            low, high = start, (first[last] >> 8) + (first[last] & 255) - 1


def near(places, x, y, chosen):
    """{letter: cost} for a touch at X, Y that the keyboard took for the letter CHOSEN. PLACES: {letter: (x, y)} the middles of the
    keys. X None: nobody knows where; the middle of the key then."""
    if chosen not in places:
        return {chosen: 0}
    if x is None:
        x, y = places[chosen]
    costs = {letter: ((px - x) / 11.0) ** 2 * 5 + ((py - y) / 14.0) ** 2 * 5 for letter, (px, py) in places.items()
             if abs(px - x) < 60 and abs(py - y) < 80}
    least = min(costs.values(), default=0)
    out = {letter: int(cost - least) + (4 if letter != chosen else 0) for letter, cost in costs.items() if cost - least <= 80}
    out[chosen] = 0
    return out


class Search:
    """Follows what is typed through the tree, one touch after the other."""

    def __init__(self, words):
        self.words = words
        self.touches = []
        self.stages = [self._missing({0: 0}, 0)]

    def __len__(self):
        return len(self.touches)

    def add(self, touch):
        index = self.words.index
        known = {}
        for letter, cost in touch.items():
            if letter in index:
                known[index[letter]] = min(cost, known.get(index[letter], 999))
            for accent in ACCENTS.get(letter, ""):
                if accent in index:
                    known[index[accent]] = cost + ACCENT
        self.touches.append(known)
        self.stages.append(self._step(known))

    def back(self):
        if self.touches:
            self.touches.pop()
            self.stages.pop()

    def _step(self, touch):
        first, letters, before = self.words.first, self.words.letter, self.stages[-1]
        new = {}
        # The letter is one too many: cheap when it only says the one before again
        last = self.touches[-2] if len(self.touches) > 1 else None
        same = last is not None and min(last, key=last.get, default=-1) == min(touch, key=touch.get, default=-2)
        extra = TWICE if same else EXTRA
        for node, cost in before.items():
            if node and cost + extra <= LIMIT:
                new[node] = cost + extra
        for node, cost in before.items():
            packed = first[node]
            start = packed >> 8
            for child in range(start, start + (packed & 255)):
                more = touch.get(letters[child])
                if more is not None and cost + more < new.get(child, LIMIT):
                    new[child] = cost + more
        if last is not None:                    # two letters in the wrong order
            for node, cost in self.stages[-2].items():
                if cost + SWAPPED >= LIMIT:
                    continue
                for child in self.words.children(node):
                    one = touch.get(letters[child])
                    if one is None or one > 12:
                        continue
                    for grandchild in self.words.children(child):
                        two = last.get(letters[grandchild])
                        if two is not None and two <= 12 and letters[grandchild] != letters[child] and \
                                cost + SWAPPED + one + two < new.get(grandchild, LIMIT):
                            new[grandchild] = cost + SWAPPED + one + two
        return self._missing(new, len(self.touches))

    def _missing(self, stage, typed):
        """Adds the places one gets to with a letter that was left out, and keeps the best."""
        letters, alphabet = self.words.letter, self.words.alphabet
        if len(stage) > WIDTH:
            stage = dict(heapq.nsmallest(WIDTH, stage.items(), key=lambda item: item[1]))
        out = dict(stage)
        for node, cost in stage.items():
            for child in self.words.children(node):
                letter = alphabet[letters[child]]
                price = SIGN.get(letter)
                if price is None:
                    price = MISSED_FIRST if not typed else TWICE if node and letters[child] == letters[node] else MISSED
                if cost + price < out.get(child, LIMIT):
                    out[child] = cost + price
        return out

    def found(self, count=4, en=0, id=0, longer=True):
        """[(score, error, node, length)], the best first. EN, ID: what each language costs extra just now (255: it is not wanted).
        LONGER: words that only begin so, too; their length is over that of what was typed."""
        words, flags = self.words, self.words.flags

        def common(node):
            return min(words.en[node] + en if words.en[node] != NONE and en < NONE else 999,
                       words.id[node] + id if words.id[node] != NONE and id < NONE else 999)
        stage = self.stages[-1]
        best = {}
        for node, cost in stage.items():
            if flags[node] & WORD and not flags[node] & UNSAID:
                often = common(node)
                if often < 999:
                    best[node] = (cost + WEIGHT * often, cost, node, 0)
        if longer and self.touches:
            queue = [(cost + 12 + WEIGHT * words.best[node], cost, node, 0) for node, cost in stage.items()
                     if cost < 60 and words.best[node] != NONE]
            heapq.heapify(queue)
            looked, whole = 0, 0
            while queue and looked < 90 and whole < count + 2:
                _score, cost, node, more = heapq.heappop(queue)
                looked += 1
                for child in words.children(node):
                    if words.best[child] == NONE:
                        continue
                    price = 12 + 2.5 * (more + 1)
                    if flags[child] & WORD and not flags[child] & UNSAID:
                        often = common(child)
                        if often < 999:
                            entry = (cost + price + WEIGHT * often, cost, child, more + 1)
                            if child not in best or entry < best[child]:
                                best[child] = entry
                                whole += 1
                    heapq.heappush(queue, (cost + price + WEIGHT * words.best[child], cost, child, more + 1))
        return heapq.nsmallest(count, best.values())
