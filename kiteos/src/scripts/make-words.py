#!/usr/bin/python3
"""Makes the word list of the phone's keyboard, English and Indonesian in one:

    scripts/make-words.py FOLDER     FOLDER has (or gets) the sources; writes
                                     packages/kite-mobile/usr/share/kite/mobile/words/

Run it by hand when a source or words/*.txt changed, and commit what it wrote.

Sources
    FrequencyWords 2018 (Hermit Dave, from OpenSubtitles 2018), CC BY-SA 4.0: how often each word is said in films.
        https://github.com/hermitdave/FrequencyWords      en_50k.txt, id_50k.txt
    SCOWL (Kevin Atkinson and others, free for any use with its notice), Debian's wamerican-large and wbritish-large: which
        English words are words, and which have a capital letter.
    words/own.txt, unsaid.txt, wrong.txt, next.txt: by hand.
The list that comes out is CC BY-SA 4.0 with that attribution (words/LICENCE beside it).

The file (read in place by kitemobile/wordlist.py): a tree of letters, the children of a node side by side.
    "KWL1", nodes, words (u32 each), length of the alphabet (u32), the alphabet in UTF-8, filled up to 4
    u32 first child << 8 | how many children
    u8 letter   u8 en   u8 id   u8 best   u8 flags       five columns, one after the other
en, id: ten times -ln(how often) in that language, 255: not a word of it. best: the smallest of both in the whole branch.
flags: 1 a word, 2 with a capital, 4 never offered, 8 written in its own way (the list "ways" at the end, "node way" lines).
"""
import math
import os
import re
import struct
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "packages", "kite-mobile", "usr", "share", "kite", "mobile", "words")
WORD, CAPITAL, UNSAID, OWN_WAY = 1, 2, 4, 8
FREQUENCY = "https://raw.githubusercontent.com/hermitdave/FrequencyWords/master/content/2018/%s/%s_50k.txt"
SCOWL = "https://deb.debian.org/debian/pool/main/s/scowl/%s_2020.12.07-4_all.deb"
SHAPE = re.compile(r"[a-zéèëêáàâäíïóôöúüçñ]+(?:['-][a-zéèëêáàâäíïóôöúüçñ]+)*\Z")
ROOTS = ("fuck", "shit", "bitch", "cunt", "nigg", "whore", "faggot", "kontol", "ngentot", "bangsat")
LEAST = {"en": 400, "id": 45}               # rarer than this among the subtitles: mostly names and slips


def fetch(folder):
    os.makedirs(folder, exist_ok=True)
    for lang in ("en", "id"):
        path = os.path.join(folder, lang + "_50k.txt")
        if not os.path.exists(path):
            urllib.request.urlretrieve(FREQUENCY % (lang, lang), path)
    for name in ("wamerican-large", "wbritish-large"):
        place = os.path.join(folder, name)
        if not os.path.isdir(place):
            deb = place + ".deb"
            urllib.request.urlretrieve(SCOWL % name, deb)
            subprocess.run(["dpkg-deb", "-x", deb, place], check=True)


def lines(name):
    with open(os.path.join(HERE, "words", name), encoding="utf-8") as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                yield line.split()


def counts(folder, lang):
    out = {}
    with open(os.path.join(folder, lang + "_50k.txt"), encoding="utf-8") as f:
        for line in f:
            word, count = line.split()
            out[word] = int(count)
    return out


def one_off(word):
    """WORD with one letter left out, each way."""
    return {word[:i] + word[i + 1:] for i in range(len(word))}


def without_slips(words):
    """Leaves out what is most likely another word, written wrongly: one letter doubled or not ("miliku", "kelihatanya") beside a
    word five times as common, or one letter off a word three hundred times as common."""
    near = {}
    for word, count in words.items():
        for less in one_off(word) | {word}:
            near.setdefault(less, []).append((count, word))
    out = {}
    for word, count in words.items():
        slip = False
        if len(word) >= 5:
            for less in one_off(word) | {word}:
                for other_count, other in near.get(less, ()):
                    if other == word:
                        continue
                    doubled = re.sub(r"(.)\1", r"\1", word) == re.sub(r"(.)\1", r"\1", other)
                    if other_count > count * (5 if doubled else 300) and (doubled or word[:1] == other[:1] and word[-2:] == other[-2:]):
                        slip = True
        if not slip:
            out[word] = count
    return out


def gather(folder):
    """{written in small letters: [en count, id count, flags, way]}"""
    english = set()
    for name, file in (("wamerican-large", "american-english-large"), ("wbritish-large", "british-english-large")):
        with open(os.path.join(folder, name, "usr/share/dict", file), encoding="utf-8") as f:
            english |= {w.strip() for w in f}
    small = {w for w in english if w == w.lower()}
    names = {w.lower() for w in english if w[:1].isupper() and w[1:] == w[1:].lower() and "'" not in w} - small
    en, ind = counts(folder, "en"), counts(folder, "id")
    for more in lines("wrong.txt"):
        for word in more:
            for lang in (en, ind):
                lang.pop(word, None)
    total = {"en": sum(en.values()), "id": sum(ind.values())}
    words = {}

    def add(word, at, count, flags=0, way=None):
        entry = words.setdefault(word, [0, 0, 0, None])
        entry[at] = max(entry[at], count)
        entry[2] |= flags
        entry[3] = way or entry[3]
    for word, count in en.items():
        if count < LEAST["en"] or not SHAPE.match(word) or len(word) == 1 and word not in ("a", "i"):
            continue
        if word in small:
            add(word, 0, count)
        elif word in names and len(word) > 2 and count / total["en"] > ind.get(word, 0) / total["id"]:
            add(word, 0, count, CAPITAL)            # not Ada, Dan, Mata: those are words in Indonesian
    kept = {}
    for word, count in ind.items():
        if count < LEAST["id"] or not SHAPE.match(word) or len(word) < 2:
            continue
        # A word the English list has, too, and films in English say more often: somebody who was quoted
        if word in words and en.get(word, 0) / total["en"] > 0.3 * count / total["id"]:
            continue
        kept[word] = count
    for word, count in without_slips(kept).items():
        add(word, 1, count, CAPITAL if word in names and count < 500 else 0)
    for lang, count, *more in lines("own.txt"):
        for word in more:
            low = word.lower()
            plain = word in (low, low.capitalize())
            add(low, 0 if lang == "en" else 1, int(count), CAPITAL if word[:1].isupper() and plain else 0, None if plain else word)
    words["i"] = [en["i"], 0, CAPITAL, None]
    for more in lines("unsaid.txt"):
        for word in more:
            if word in words:
                words[word][2] |= UNSAID
            else:
                words[word] = [0, 50, UNSAID, None]
    for word, entry in words.items():
        if any(root in word for root in ROOTS):
            entry[2] |= UNSAID
    return words, total


def cost(count, total):
    return min(254, max(1, round(-10 * math.log(count / total)))) if count else 255


def pack(words, total):
    root = {}
    for word in words:
        node = root
        for letter in word:
            node = node.setdefault(letter, {})
        node[""] = word
    alphabet = "".join(sorted({c for w in words for c in w}))
    nodes = [("", root)]                      # breadth first: the children of one node lie side by side
    first, letters, en, ind, flags, ways = [], [], [], [], [], []
    at = 0
    while at < len(nodes):
        letter, node = nodes[at]
        children = sorted(c for c in node if c)
        first.append(len(nodes) << 8 | len(children) if children else 0)
        nodes.extend((c, node[c]) for c in children)
        letters.append(alphabet.index(letter) if letter else 0)
        word = node.get("")
        if word is None:
            en.append(255), ind.append(255), flags.append(0)
        else:
            e, i, flag, way = words[word]
            en.append(cost(e, total["en"]))
            ind.append(cost(i, total["id"]))
            flags.append(WORD | flag | (OWN_WAY if way else 0))
            if way:
                ways.append("%d %s" % (at, way))
        at += 1
    best = [min(e, i) if not f & UNSAID else 255 for e, i, f in zip(en, ind, flags)]
    for n in range(len(nodes) - 1, -1, -1):
        start, count = first[n] >> 8, first[n] & 255
        for child in range(start, start + count):
            best[n] = min(best[n], best[child])
    head = alphabet.encode("utf-8")
    head += b"\0" * (-len(head) % 4)
    data = b"KWL1" + struct.pack("<III", len(nodes), len(words), len(head)) + head
    data += struct.pack("<%dI" % len(nodes), *first)
    for column in (letters, en, ind, best, flags):
        data += bytes(column)
    return data + "\n".join(ways).encode("utf-8")


def main():
    folder = os.path.abspath(sys.argv[1])
    fetch(folder)
    words, total = gather(folder)
    data = pack(words, total)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "en-id.words"), "wb") as f:
        f.write(data)
    with open(os.path.join(OUT, "next.txt"), "w", encoding="utf-8") as f:
        f.writelines(" ".join(line) + "\n" for line in lines("next.txt"))
    print("%d words, %d kB" % (len(words), len(data) // 1024))


if __name__ == "__main__":
    main()
