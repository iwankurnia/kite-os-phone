"""Settings' pages as Start finds them: page, title, symbol, what else people
call it. No GTK. The list is Settings' own (phonesettings.index).
And a laptop's sentences in a phone's words."""
import re

from phonesettings import index


def settings_found(words):
    """[(page, title, symbol)] for WORDS: titles that start so first."""
    parts = words.casefold().split()
    if not parts:
        return []
    found = []
    for place, (page, title, icon, also, _module) in enumerate(index.PAGES.values()):
        name = title.casefold()
        known = name.replace("-", "").split() + name.split() + also.replace("-", "").split() + also.split()
        if all(any(w.startswith(p) for w in known) for p in parts):
            found.append((0 if name.startswith(parts[0]) else 1, place, (page, title, icon)))
    return [row for _rank, _place, row in sorted(found, key=lambda f: f[:2])]


def in_phone_words(text, pin=False):
    """A laptop's sentence for a phone; PIN: the password it speaks of is one."""
    text = re.sub(r"\b([Tt]his|[Tt]he) computer\b", r"\1 phone", text)
    return re.sub(r"\b[Pp]assword\b", "PIN", text) if pin else text
