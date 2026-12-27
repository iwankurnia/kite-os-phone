"""A Wi-Fi with a sign-in page on a phone (phoneshell/hotel.py): seen also behind mobile data, which makes room for the page."""
import types

import pytest

from phoneshell import hotel


class Client:
    def __init__(self):
        self.active, self.calls, self.conn = [], [], None

    def get_active_connections(self):
        return self.active

    def deactivate_connection_async(self, active, _cancel, _done, _finish):
        self.calls.append("off")
        self.active.remove(active)

    def get_connection_by_uuid(self, uuid):
        return self.conn if uuid == "u-1" else None

    def activate_connection_async(self, conn, *_more):
        self.calls.append("on")


def modem(client, autoconnect=True):
    client.active.append(types.SimpleNamespace(get_connection_type=lambda: "gsm", get_uuid=lambda: "u-1"))
    client.conn = types.SimpleNamespace(get_setting_connection=lambda: types.SimpleNamespace(get_autoconnect=lambda: autoconnect))
    return client


@pytest.fixture
def note(tmp_path):
    return str(tmp_path / "kite" / "aside")


def test_mobile_data_makes_room_and_comes_back(note):
    client = modem(Client())
    aside = hotel.Aside(lambda: client, note)
    aside.go()
    assert client.calls == ["off"]
    aside.back()
    aside.back()                                # once
    assert client.calls == ["off", "on"]


def test_it_comes_back_after_the_shell_ended_in_between(note):
    client = modem(Client())
    hotel.Aside(lambda: client, note).go()
    hotel.Aside(lambda: client, note).back()
    assert client.calls == ["off", "on"]


def test_not_when_there_was_none_or_somebody_switched_it_off(note):
    client = Client()
    aside = hotel.Aside(lambda: client, note)
    aside.go()
    aside.back()
    assert client.calls == []
    modem(client, autoconnect=False)
    aside.go()
    aside.back()
    assert client.calls == ["off"]


def test_without_a_note_mobile_data_stays(tmp_path):
    (tmp_path / "kite").write_text("a file where the folder should be")
    client = modem(Client())
    hotel.Aside(lambda: client, str(tmp_path / "kite" / "aside")).go()
    assert client.calls == []


def test_what_is_behind_the_wifi_and_not_behind_the_phone():
    from kiteshell import netcheck
    assert [hotel.behind(types.SimpleNamespace(get_connectivity=lambda _family, n=n: n)) for n in range(5)] == \
        [None, netcheck.LIMITED, netcheck.PORTAL, netcheck.LIMITED, netcheck.FULL]
    assert hotel.behind(None) is None


def test_the_notification_comes_from_the_wifis_own_side(monkeypatch):
    """Mobile data is the network in use, and fine: the laptops' part alone would say nothing."""
    from kiteshell import netcheck, netsignin
    side = types.SimpleNamespace(network={"connection": "/a/1", "internet": netcheck.PORTAL, "ssid": "Hotel"}, client=None,
                                 listen=lambda _c: None, unlisten=lambda _c: None)
    said, opened = [], []
    netsignin.SignIn(side, lambda title, body, **_more: said.append(title), lambda: None, lambda done: opened.append(done),
                     by_hand=lambda ssid: ssid == "Hotel")
    assert said == ["\u201cHotel\u201d wants you to sign in"] and len(opened) == 1
