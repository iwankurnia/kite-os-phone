#!/usr/bin/python3
"""Made-up people, calls and texts behind the pictures of tests/mobile: scene.py [WHAT ...]
A .screen file runs it as its `setup`; it comes back once all is in place, and
stays behind the test's session until that ends. Names and numbers are nobody's.

    nobody (no people, calls or texts)   incoming  unknown  talking  speaker  held  waiting  two  dialling
    busy  refused  alarm  timer  help  oldphone  nosim  nosim-help  card  pin  puk  oneleft  nonetwork  flight  failed-text  headset  file"""
import datetime
import io
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import conftest  # noqa: E402,F401  (the import paths)
from gi.repository import Gio, GLib  # noqa: E402
from kitecalls import contacts, store, vcard  # noqa: E402
from rig import Rig  # noqa: E402

RINA = "+6281200004417"
PEOPLE = (("Rina", "0812-0000-4417", 1), ("Dad", "0811-0000-2222", 1), ("Mum", "0811-0000-3333", 1), ("Ayu", "0813-0000-1111", 1),
          ("Adi Pratama", "0855-0000-1001", 0), ("Agus Wibowo", "0855-0000-1002", 0), ("Bayu Santoso", "0855-0000-1003", 0),
          ("Dewi Lestari", "0855-0000-1004", 0), ("Dimas Hakim", "0855-0000-1005", 0), ("Eka Putri", "0855-0000-1006", 0),
          ("Fajar Nugroho", "0855-0000-1007", 0), ("Gita Maharani", "0855-0000-1008", 0), ("Hendra Wijaya", "0855-0000-1009", 0),
          ("Intan Permata", "0855-0000-1010", 0), ("Joko Susilo", "0855-0000-1011", 0), ("Kartika Sari", "0855-0000-1012", 0),
          ("Lukman Arif", "0855-0000-1013", 0), ("Maya Anggraini", "0855-0000-1014", 0), ("Nadia Utami", "0855-0000-1015", 0),
          ("Oka Mahendra", "0855-0000-1016", 0), ("Putu Ariani", "0855-0000-1017", 0), ("Rizky Ramadhan", "0855-0000-1018", 0),
          ("Siti Aminah", "0855-0000-1019", 0), ("Teguh Prakoso", "0855-0000-1020", 0), ("Wayan Sudarma", "0855-0000-1021", 0))


# as a SIM card has them: a name of 14 bytes, then the number's length, kind and digits
CARD = [name.ljust(14, b"\xff") + number.ljust(14, b"\xff") for name, number in (
    (b"Laras", b"\x07\x91\x26\x18\x00\x00\x20\x13"), (b"Uncle Budi", b"\x07\x81\x80\x91\x00\x00\x40\x12"),
    (b"\x81\x03\x27\xb0\xbd\xbd", b"\x04\x81\x51\x55\xf0"))]


HELP = {"name": "Sam Example", "born": "1 May 1990", "blood": "O−", "allergies": "Penicillin, peanuts", "medicines": "Salbutamol inhaler, two puffs when needed",
        "other": "Asthma", "people": [{"name": "Rina", "number": RINA}, {"name": "Dad", "number": "+6281100002222"}]}


def photo():
    """A picture of nobody: a hill under an evening sky."""
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (256, 256))
    draw = ImageDraw.Draw(image)
    for y in range(256):
        draw.line([(0, y), (256, y)], fill=(240 - y // 3, 150 + y // 6, 110 + y // 3))
    draw.ellipse([150, 50, 200, 100], fill=(255, 236, 190))
    draw.polygon([(0, 210), (90, 120), (170, 190), (256, 140), (256, 256), (0, 256)], fill=(56, 84, 92))
    out = io.BytesIO()
    image.save(out, "JPEG")
    return out.getvalue()


def fill(rig):
    people = contacts.Contacts(region="ID")
    cards = [vcard.Person(name, [["Mobile", number]], favourite=bool(star)) for name, number, star in PEOPLE]
    cards[0].emails, cards[0].org, cards[0].birthday, cards[0].groups = [["Home", "rina@example.org"]], "Kite Club", "--05-17", ["Friends"]
    cards[0].phones.append(["Work", "021 555 0123"])
    cards[0].note = "Has my blue kite"
    cards[2].photo = photo()
    cards.append(vcard.Person("Bike repair, Gita", [["Work", "021 555 0177"]], org="Roda Dua"))
    cards.append(vcard.Person("Dad mobile", [["Mobile", "+62 811 0000 2222"]]))
    people.save_all(cards)
    people.close()
    book = store.Store(region="ID")
    now = datetime.datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def at(days, hour, minute):
        when = today - datetime.timedelta(days=days) + datetime.timedelta(hours=hour, minutes=minute)
        return int(when.timestamp() * 1000) if days else min(int(when.timestamp() * 1000), int(time.time() * 1000) - 60000 * (24 - hour))
    for number, incoming, when, minutes, result in (
            (RINA, 0, at(0, 9, 52), 6, "out"), ("+6221555019", 1, at(0, 8, 15), 0, "missed"), ("081100002222", 1, at(0, 7, 40), 12, "answered"),
            ("081300001111", 0, at(1, 17, 5), 3, "out"), ("081300001111", 0, at(1, 17, 1), 0, "noanswer"), ("081100003333", 1, at(1, 20, 30), 24, "answered"),
            ("+6591234567", 1, at(3, 11, 0), 0, "missed"), ("085500001013", 0, at(3, 9, 0), 0, "failed"), ("", 1, at(9, 12, 0), 0, "blocked")):
        call = book.begin_call(number, incoming, when)
        if minutes:
            book.answer_call(call, when)
        book.end_call(call, result, now=when + minutes * 60000)
    book.see_calls()
    read = ((RINA, 1, "Hi! Are you free for lunch on Saturday?", at(0, 9, 48)),
            (RINA, 1, "There's a kite festival on North Beach in the afternoon. We could go after! https://kite.example/festival", at(0, 9, 49)),
            (RINA, 0, "Yes, I'd love that! Where shall we eat?", at(0, 9, 50)), (RINA, 1, "The café by the pier? 12:30?", at(0, 9, 51)),
            (RINA, 0, "Perfect. I'll bring my old kite, the blue one", at(0, 9, 52)), (RINA, 0, "See you there!", at(0, 9, 52)),
            ("081100002222", 1, "Call me when you are home", at(1, 18, 0)), ("081300001111", 1, "Thank you!", at(2, 10, 0)),
            ("+6281900005050", 1, "Good afternoon, is the bicycle still for sale? I could come by today, and pay at once.", at(4, 15, 0)))
    for number, came, words, when in read:
        if came:
            book.add_in(number, words, when, read=True, now=when)
        else:
            row, _t = book.add_out(number, words, now=when)
            book.set_state(row, "sent")
    book.add_in("KITEBANK", "Your code is 482913. Never tell it to anybody, not even us.", None, now=at(0, 10, 2))
    book.set_draft(book.thread("081300001111"), "Shall we say")
    book.block("+6281900009999")
    book.close()


def play(rig, what):
    if what in ("incoming", "headset"):
        if what == "headset":                   # calls have been heard on it before
            rig.calls("Set", "(sv)", "bluetooth_first", GLib.Variant("b", True))
        rig.world("ring", number=RINA)
    elif what == "unknown":
        rig.world("ring", number="+6591234567")
    elif what in ("talking", "speaker", "held", "waiting", "two"):
        rig.world("ring", number=RINA)
        t = rig.wait(lambda: rig.talk(ringing=True), "ringing")
        rig.calls("Answer", "(us)", t["id"], "")
        rig.wait(lambda: rig.talk(state="active"), "the call")
        if what == "speaker":
            rig.calls("Route", "(s)", "speaker")
            rig.calls("Mute", "(b)", True)
        if what == "held":
            rig.calls("Hold")
        if what in ("waiting", "two"):
            rig.world("ring", number="+6281100002222")
            second = rig.wait(lambda: rig.talk(state="waiting"), "the second")
            if what == "two":
                rig.calls("Answer", "(us)", second["id"], "hold")
    elif what == "help":                        # what the owner wrote for a helper
        from kitecalls import helpinfo
        helpinfo.save(HELP)
    elif what == "oldphone":                    # what the old phone wrote
        begun = 1690000000000
        with open("/tmp/kite-old-phone.xml", "w", encoding="utf-8") as f:
            f.write("<?xml version='1.0' encoding='UTF-8' standalone='yes' ?>\n<smses count=\"1204\">\n")
            for i in range(1204):
                f.write('<sms address="+62855000010%02d" date="%d" type="%d" body="Text %d from the old phone" read="1"/>\n' % (
                    1 + i % 17, begun + i * 80000000, 1 + i % 2, i))
            f.write('<mms address="0811" date="%d" msg_box="1"><parts>%s</parts></mms>\n' % (begun, '<part ct="image/jpeg" data="AAAA"/>' * 8))
            f.write('<mms address="0811~0812" date="%d" msg_box="1"><parts><part ct="text/plain" text="All"/></parts></mms>\n' % begun * 3 + "</smses>")
    elif what == "file":                        # a contacts file somebody has sent
        with open("/tmp/kite-contacts-test.vcf", "w", encoding="utf-8") as f:
            f.write("".join(vcard.write(vcard.Person(n, [["Mobile", p]])) for n, p in (
                ("Laras Wulandari", "0855-0000-2001"), ("Kite Bank", "0855-0000-2002"), ("Surya", ""))))
    elif what == "dialling":
        rig.calls("Dial", "(sa{sv})", RINA, {})
    elif what in ("busy", "refused"):
        rig.world("rule", name="dial", value={"busy": "busy", "refused": "refuse"}[what])
        rig.calls("Dial", "(sa{sv})", RINA, {})
    elif what in ("alarm", "timer"):
        rig.keep = rig.calls("AlarmBegin", "(a{sv})", {k: GLib.Variant("i" if isinstance(v, int) else "s", v) for k, v in (
            dict(kind="alarm", time="06:30", title="Work", text="Weekdays", snooze=10) if what == "alarm" else
            dict(kind="timer", time="04:00", title="Tea", text="Timer done")).items()})
    elif what == "nosim-help":                  # the modem's daemon is there and can be asked
        import socket
        rig.keep = socket.socket(socket.AF_UNIX)
        rig.keep.bind(rig.env["KITE_MODEM_EVENTS"])
        rig.keep.listen()
        rig.world("modem", state=-1, reason=2, voice=False)
    elif what == "card":                        # a SIM card with contacts on it
        import socket
        rig.keep = socket.socket(socket.AF_UNIX)
        events = os.environ.get("KITE_MODEM_EVENTS") or rig.env["KITE_MODEM_EVENTS"]   # the app asks it, not the service
        if os.path.exists(events):
            os.unlink(events)
        rig.keep.bind(events)
        rig.keep.listen()

        def asked(*_):
            peer = rig.keep.accept()[0]
            if peer.recv(99) == b"sim contacts\n":
                peer.sendall(b"modem online\n" + b"".join(b"sim contact %s\n" % record.hex().encode() for record in CARD) + b"sim end\n")
            return True
        GLib.io_add_watch(rig.keep.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN, asked)
    elif what == "nosim":
        rig.world("modem", state=-1, reason=2, voice=False)
    elif what in ("pin", "puk", "oneleft"):
        rig.world("modem", state=2, lock=4 if what == "puk" else 2, voice=False)
        if what == "oneleft":
            for _ in range(2):
                try:
                    rig.calls("Unlock", "(s)", "0000")
                except GLib.Error:
                    pass
    elif what == "nonetwork":
        rig.world("network", on=False)
    elif what == "flight":
        rig.world("wwan", on=False)
    elif what == "failed-text":
        rig.world("rule", name="texts", value="refuse")
        rig.calls("SendText", "(ss)", RINA, "I am on my way, ten minutes")
        rig.wait(lambda: any(e["title"] == "Text not sent" for e in rig.notes()), "it fails")


def end_the_last():
    """Each variant of a picture begins anew: the scene of the one before goes."""
    note = os.path.join(os.environ["XDG_RUNTIME_DIR"], "scene.pid")
    if os.path.exists(note):
        with open(note, encoding="ascii") as f:
            pid = int(f.read())
        try:
            os.kill(pid, 15)
            for _ in range(200):
                os.kill(pid, 0)
                time.sleep(0.05)
        except ProcessLookupError:
            pass
    import shutil
    shutil.rmtree(os.path.dirname(store.path()), ignore_errors=True)
    return note


def main():
    what = sys.argv[1:]
    note = end_the_last()
    read, write = os.pipe()
    if os.fork():
        os.close(write)
        ok = os.read(read, 10) == b"ready"
        return 0 if ok else 1
    os.close(read)
    os.setsid()
    with open(note, "w", encoding="ascii") as f:
        f.write(str(os.getpid()))
    asked = os.path.join(os.environ["HOME"], "fake", "asked.log")
    os.makedirs(os.path.dirname(asked), exist_ok=True)
    env = {"KITE_TEST_SPEED": "0.01", "KITE_CALL_SCREEN": "/bin/true", "KITE_STANDIN_LOG": asked}
    if "headset" in what:
        env["KITE_PACTL"] = os.path.join(HERE, "pactl-headset")
    rig = Rig(session=os.environ["DBUS_SESSION_BUS_ADDRESS"], env=env, service=False)
    if "nobody" not in what:
        fill(rig)
    rig.start_service()
    rig.wait(lambda: rig.get("Line")["calls"], "the network")
    for one in what:
        if one != "nobody":
            play(rig, one)
    rig.spin(0.5)
    os.write(write, b"ready")
    os.close(write)
    loop = GLib.MainLoop()
    GLib.unix_signal_add(GLib.PRIORITY_HIGH, 15, lambda: loop.quit() or False)
    rig.buses["session"].connect("closed", lambda *_: loop.quit())
    if not rig.buses["session"].is_closed():
        loop.run()
    rig.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
