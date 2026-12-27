#!/usr/bin/python3
"""A QR code as a picture in the test's home: qrcode_picture.py WORDS [FILE]. WORDS may be one of the names below; nobody's data."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("KITE_MOBILE_LIB") or os.path.join(HERE, "../../../kiteos/src/packages/kite-mobile/usr/lib/kite/mobile"))
KNOWN = {
    "link": "https://kite.example/festival?from=poster",
    "wifi": "WIFI:T:WPA;S:Kite Café;P:paper\\;sky 12;;",
    "person": "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Wulandari;Laras;;;\r\nFN:Laras Wulandari\r\nORG:Kite Club\r\nTEL;TYPE=CELL:+6285500002001\r\n"
              "EMAIL:laras@example.org\r\nEND:VCARD\r\n",
    "pay": "00020101021126540014ID.EXAMPLE.WWW0118936000000000000001021000000000005204581253033605405250005802ID5910WARUNG AYU"
           "6007JAKARTA61051211063041A2B",
    "words": "Table 12\nPlease order at the counter",
}


def image(words, one=0, quiet=4):
    from PIL import Image
    from kiteqr.draw import points
    rows = points(words)
    side = len(rows) + 2 * quiet
    one = one or max(3, 340 // side)            # as large as the test camera's picture has room for
    small = Image.new("L", (side, side), 255)
    for y, row in enumerate(rows):
        for x, dark in enumerate(row):
            if dark:
                small.putpixel((x + quiet, y + quiet), 0)
    return small.resize((side * one, side * one), Image.NEAREST)


if __name__ == "__main__":
    what = sys.argv[1]
    path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.environ["HOME"], "code.png")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image(KNOWN.get(what, what)).convert("RGB").save(path)
