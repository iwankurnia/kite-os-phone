"""Printers that only say on the network that they are there (Settings > Printers)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from kitesettings import printers  # noqa: E402

# word for word from CUPS 2.4.10 beside CUPS' own ippeveprinter
SAID = """Acme_Laser_9_in_the_hall network none ipps://Acme%20Laser%209%20in%20the%20hall._ipps._tcp.local/
Desk_Jet permanent ipp://localhost/printers/Desk_Jet file:/dev/null
"""


def test_those_without_a_queue():
    assert [p["title"] for p in printers.parse_network(SAID)] == ["Acme Laser 9 in the hall"]
    assert printers.parse_network(SAID, ["acme_laser_9_in_the_hall"]) == []            # it has one already
    assert printers.parse_network(SAID + SAID) == printers.parse_network(SAID)
    assert printers.parse_network("") == printers.parse_network("lpstat: Error - no destinations") == []


def test_names_have_one_space_between_words():
    said = "EPSON_ET_2850_Series__USB_ network none ipp://x/\n"
    assert printers.parse_network(said) == [{"name": "EPSON_ET_2850_Series__USB_", "title": "EPSON ET 2850 Series USB"}]
    assert printers.shown("Office") == "Office" and printers.shown("__") == "__"


def test_no_answer_is_none(monkeypatch):
    monkeypatch.setattr(printers, "available", lambda: True)
    monkeypatch.setattr(printers.util, "run", lambda *_a, **_k: (124, SAID))
    assert printers.on_network() == []
