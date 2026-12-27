"""The contacts on a SIM card: asked of the modem's daemon (docs/MODEM.md), as ModemManager does not
give them out, and read as the card keeps them (3GPP TS 31.102, 4.4.2.3 and its annex A). Only read:
the daemon has no way to change the card."""
from gi.repository import GLib

from . import direct, vcard

WAIT_S = 90                     # 250 of them, one after the other
TAIL = 14                       # behind the name: length, kind, ten bytes of digits, two references
# 3GPP TS 23.038, the letters of old telephones
LETTERS = ("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞ\x1bÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿"
           "abcdefghijklmnopqrstuvwxyzäöñüà")
MORE = {0x14: "^", 0x28: "{", 0x29: "}", 0x2f: "\\", 0x3c: "[", 0x3d: "~", 0x3e: "]", 0x40: "|", 0x65: "€"}
DIGITS = "0123456789*#"         # 0xa and 0xb; a pause (0xc) and what follows it is no part of the number


def old_letters(data):
    out, more = "", False
    for byte in data:
        if byte == 0xff:
            break
        if more:
            out, more = out + MORE.get(byte, ""), False
        elif byte == 0x1b:
            more = True
        else:
            out += LETTERS[byte & 0x7f]
    return out


def name(data):
    kind = data[0] if data else 0xff
    if kind == 0x80:                                    # two bytes a letter
        whole = data[1:len(data) - (len(data) - 1) % 2]
        end = next((i for i in range(0, len(whole), 2) if whole[i:i + 2] == b"\xff\xff"), len(whole))
        return whole[:end].decode("utf-16-be", "replace")
    if kind in (0x81, 0x82):                            # one byte a letter, from 128 of one script
        if len(data) < 3 + (kind == 0x82):
            return ""
        base, at = (data[2] << 7, 3) if kind == 0x81 else (data[2] << 8 | data[3], 4)
        return "".join(chr(base + (b & 0x7f)) if b & 0x80 else old_letters([b]) for b in data[at:at + data[1]])
    return old_letters(data)


def number(data):
    length, kind = data[0], data[1]
    if not 2 <= length <= 11:
        return ""
    out = ""
    for half in (n for b in data[2:1 + length] for n in (b & 15, b >> 4)):
        if half >= len(DIGITS):
            break
        out += DIGITS[half]
    return "+" + out if out and kind & 0x70 == 0x10 else out


def person(record):
    """The contact in RECORD, or None: it has no name and no number, or makes no sense."""
    if len(record) < TAIL:
        return None
    who = " ".join("".join(c if c.isprintable() else " " for c in name(record[:-TAIL])).split())
    phone = number(record[-TAIL:])
    return vcard.Person(who, [["Mobile", phone]] if phone else []) if who or phone else None


class Reader:
    """DONE(people), or DONE(None) when the card or the modem does not give them out."""

    def __init__(self, done):
        self.done, self.people = done, []
        self.daemon = direct.Direct(self.told)
        self.timer = GLib.timeout_add_seconds(WAIT_S, lambda: self.end(None) and False)
        if not self.daemon.say("sim contacts"):
            GLib.idle_add(lambda: self.end(None) and False)

    def told(self, words):
        if words[:2] == ["sim", "contact"] and len(words) == 3:
            try:
                found = person(bytes.fromhex(words[2]))
            except (ValueError, IndexError):
                return
            if found is not None:
                self.people.append(found)
        elif words == ["sim", "end"]:
            self.end(self.people)
        elif words in (["sim", "no"], ["gone"], ["modem", "offline"]):
            self.end(None)

    def end(self, people):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
            self.daemon.close()
            self.done(people)
