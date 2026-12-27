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


def test_a_choice_is_kept_that_cups_did_not_keep(tmp_path, monkeypatch):
    """lpoptions -d says that all went well and writes nothing while CUPS has no queue: on a phone the choice never held."""
    monkeypatch.setenv("HOME", str(tmp_path))
    says = [0]
    monkeypatch.setattr(printers.util, "run", lambda *_a, **_k: (says[0], ""))
    assert printers.set_default("Hall_printer") is True and printers.own_default() == "Hall_printer"
    with open(tmp_path / ".cups" / "lpoptions", "a", encoding="utf-8") as f:
        f.write("Dest Study sides=two-sided\n")
    assert printers.set_default("Study") is True and printers.own_default() == "Study"
    assert "Dest Study sides=two-sided" in (tmp_path / ".cups" / "lpoptions").read_text()
    says[0] = 1                             # a printer nobody knows
    assert printers.set_default("Attic") is False and printers.own_default() == "Study"
