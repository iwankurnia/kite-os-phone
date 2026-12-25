"""People for the search of Start and of other programs, without GTK:

    kitecontacts.search("rin", 5) -> [{"name", "number", "mail", "uri"}, ...]

NUMBER is for reading, "" when there is none; URI opens the person
(`xdg-open kite-contact:...`, or `kite-contacts URI`). It opens the file each time (a
few milliseconds), so it may be called from any thread."""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.append(_HERE)


def search(words, count=5):
    from kitecalls import conf, contacts, numbers, vcard
    if not words.strip() or not os.path.exists(contacts.path()):
        return []
    region = conf.region(conf.load())
    book = contacts.Contacts(region=region)
    try:
        out = []
        for row in book.search(words, count):
            card = book.db.execute("SELECT card FROM people WHERE uid = ?", (row["uid"],)).fetchone()["card"]
            mails = [m for _l, m in vcard.read(card)[0].emails] if "EMAIL" in card else []
            out.append({"name": row["name"], "number": numbers.pretty(row["number"], region) if row["number"] else "",
                        "mail": mails[0] if mails else "", "uri": "kite-contact:" + row["uid"]})
        return out
    finally:
        book.close()
