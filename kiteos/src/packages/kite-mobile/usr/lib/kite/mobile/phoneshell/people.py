"""Whose phone it is, and the people in Contacts for Start's search."""
import os
import pwd


def my_name():
    entry = pwd.getpwuid(os.getuid())
    return (entry.pw_gecos.split(",")[0].strip() or entry.pw_name)


def my_picture():
    """(the file of the account's picture or None, when it was made): Settings > Your account writes it."""
    path = os.path.expanduser("~/.face")
    try:
        return path, os.stat(path).st_mtime_ns
    except OSError:
        return None, 0


def search(words, count):
    """[{"name", "number", "mail", "uri"}] from Contacts (the package that has
    them offers kitecontacts.search(words, count)); [] without it. Off the
    main loop: it reads files."""
    try:
        import kitecontacts
        return list(kitecontacts.search(words, count))[:count]
    except Exception:                       # not installed, or no contacts yet
        return []
