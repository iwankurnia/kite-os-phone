"""Quick settings' tiles: which ones, what each says and does. No GTK; the
shade draws them. A tile is asked for its face() each time something changed:

    {"on": bool, "words": "Home Wi-Fi", "icon": symbol, "here": False when this phone cannot}"""
import glob
import os

DEFAULT = ("wifi", "bluetooth", "data", "dnd", "torch", "rotate", "hotspot", "flight", "dark")
ALL = DEFAULT
NAMES = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth", "data": "Mobile data", "dnd": "Do not disturb", "torch": "Torch",
         "rotate": "Auto-rotate", "hotspot": "Hotspot", "flight": "Aeroplane mode", "dark": "Dark mode"}
PAGES = ("wifi", "bluetooth")       # their second half opens a page


def chosen(text):
    """The tiles in the person's order from "wifi,data,..." (shell.ini phone_tiles)."""
    if not text:
        return list(DEFAULT)
    out = []
    for name in text.split(","):
        name = name.strip()
        if name in ALL and name not in out:
            out.append(name)
    return out or list(DEFAULT)


def moved(order, name, by):
    """ORDER with NAME moved BY places."""
    order = list(order)
    if name in order:
        at = order.index(name)
        order.insert(max(0, min(len(order) - 1, at + by)), order.pop(at))
    return order


def torch_led(root="/sys/class/leds"):
    """The camera's light as a LED of the kernel, or None."""
    for pattern in ("*torch*", "*flash*"):
        for path in sorted(glob.glob(os.path.join(root, pattern))):
            if os.path.exists(os.path.join(path, "brightness")):
                return path
    return None


def read_number(path):
    try:
        with open(path, encoding="ascii") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return 0
