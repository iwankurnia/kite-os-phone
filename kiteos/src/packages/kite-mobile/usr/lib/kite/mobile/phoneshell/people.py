"""Whose phone it is, and the people in Contacts for Start's search."""
import os
import pwd


def my_name():
    entry = pwd.getpwuid(os.getuid())
    return (entry.pw_gecos.split(",")[0].strip() or entry.pw_name)


def search(words, count):
    """[{"name", "number", "mail", "uri"}] from Contacts (the package that has
    them offers kitecontacts.search(words, count)); [] without it. Off the
    main loop: it reads files."""
    try:
        import kitecontacts
        return list(kitecontacts.search(words, count))[:count]
    except Exception:                       # not installed, or no contacts yet
        return []
