"""The phone's own state (kitephone/status.py): parsed from what a real
Infinix HOT 60 Pro+ (Android 16) printed on 2026-12-08, no phone needed."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone"))

from kitephone import status  # noqa: E402

INFINIX = """  AC powered: true
  USB powered: false
  Wireless powered: false
  status: 2
  level: 76
  Capacity level: 3
@@WIFI
mWifiInfo SSID: "Residence4", BSSID: 04:95:e6:30:d1:81, MAC: 46:bb:d7:37:e1:c3, IP: /192.168.0.181, RSSI: -51, Link speed: 19Mbps, Tx Link speed: 19Mbps, Max Supported Tx Link speed: 150Mbps, Rx Link speed: 65Mbps
@@TEL
    mServiceState={mVoiceRegState=3(POWER_OFF), mDataRegState=3(POWER_OFF), mOperatorAlphaLong=null, mOperatorAlphaShort=null}
    mSignalStrength=SignalStrength:{mAverageLevel=0mCdma=CellSignalStrengthCdma: level=0,mGsm=CellSignalStrengthGsm: rssi=2147483647 mLevel=0}
"""

ON_MOBILE = """  AC powered: false
  USB powered: false
  status: 3
  level: 41
@@WIFI
mWifiInfo SSID: <unknown ssid>, BSSID: <none>, RSSI: -127
@@TEL
    mServiceState={mVoiceRegState=0(IN_SERVICE), mDataRegState=0(IN_SERVICE), mOperatorAlphaLong=Telkomsel, mOperatorAlphaShort=TSEL}
    mSignalStrength=SignalStrength:{mLte=CellSignalStrengthLte: rssi=-61 level=3,mNr=CellSignalStrengthNr: level=0}
"""


def test_infinix_on_wifi_without_mobile():
    st = status.parse(INFINIX)
    assert st == {"battery": 76, "charging": True, "wifi": "Residence4", "wifi_bars": 4,
                  "mobile": None, "mobile_bars": 0, "wifi_link": 65, "media": None, "ringer": None}
    assert status.phone_words(st) == "Battery 76 %, charging · Wi-Fi Residence4 · No mobile network"


def test_on_mobile_without_wifi():
    st = status.parse(ON_MOBILE)
    assert st["battery"] == 41 and not st["charging"]
    assert st["wifi"] is None and st["wifi_bars"] == 0
    assert st["mobile"] == "Telkomsel" and st["mobile_bars"] == 3


def test_nothing_answered():
    assert status.parse("")["battery"] is None
    assert status.phone_words({}) == ""


def test_wifi_bars_and_link_words():
    assert [status.wifi_bars(r) for r in (-40, -60, -70, -80, -95, None)] == [4, 3, 2, 1, 0, 0]
    assert status.link_words({"connected": True, "how": "wifi", "ms": 204}) == \
        "Connected by Wi-Fi · 204 ms"
    assert status.link_words({"connected": True, "how": "cable", "ms": None}) == "Connected by cable"
    assert status.link_words({"connected": False}) == "Not connected"


def test_status_bar_icons():
    st = status.parse(INFINIX)
    assert status.wifi_icon(st) == "network-wireless-signal-excellent-symbolic"
    assert status.mobile_icon(st) == "network-cellular-signal-none-symbolic"     # (hidden without one)
    assert status.battery_icon(st) == "battery-level-80-charging-symbolic"
    st = status.parse(ON_MOBILE)
    assert status.wifi_icon(st) == "network-wireless-offline-symbolic"
    assert status.mobile_icon(st) == "network-cellular-signal-good-symbolic"
    assert status.battery_icon(st) == "battery-level-40-symbolic"
    assert status.battery_icon({"battery": 100, "charging": True}) == "battery-level-100-charged-symbolic"
    assert status.battery_icon({}) == "battery-missing-symbolic"


def test_taskbar_phone_icon_and_tooltip():
    sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))
    from kiteshell import panel, phonelink
    net = {"icon": "network-wireless-signal-excellent-symbolic", "detail": "Residence4"}
    vol = {"icon": "audio-volume-high-symbolic"}
    bat = {"icon": "battery-level-90-charging-symbolic"}
    assert panel.status_icons(net, vol, bat) == [net["icon"], vol["icon"], bat["icon"]]      # no phone
    phone = {"name": "Iwan's HOT 60 Pro+", "connected": True, "wifi": True, "battery": 82, "charging": True}
    assert panel.status_icons(net, vol, bat, phone=phone) == ["phone-symbolic", net["icon"], vol["icon"], bat["icon"]]
    # not connected: no phone on the taskbar at all
    assert panel.status_icons(net, vol, bat, phone=dict(phone, connected=False)) == [net["icon"], vol["icon"], bat["icon"]]
    assert phonelink.tooltip_line(phone) == "Iwan's HOT 60 Pro+: connected by Wi-Fi, battery 82 %, charging"
    assert phonelink.tooltip_line(dict(phone, connected=False)) == "Iwan's HOT 60 Pro+: not connected"
    assert phonelink.tooltip_line(dict(phone, wifi=False, battery=None)) == "Iwan's HOT 60 Pro+: connected by cable"
    assert phonelink.tooltip_line(None) == ""


def test_taskbar_phone_response_time():
    sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))
    from kiteshell import phonelink
    phone = {"name": "HOT", "connected": True, "wifi": True, "speed": 72, "ms": 41, "battery": 82, "charging": False}
    assert phonelink.response_text(phone) == "41 ms"
    assert phonelink.response_text(dict(phone, wifi=False)) == "USB"
    assert phonelink.response_text(dict(phone, ms=None)) == ""
    assert phonelink.response_text(dict(phone, ms=0)) == "0 ms"
    assert phonelink.response_text(dict(phone, connected=False)) == ""
    assert phonelink.response_text(None) == ""
    assert phonelink.tooltip_line(phone) == "HOT: connected by Wi-Fi 72 Mbit/s · 41 ms, battery 82 %"


def test_now_playing_from_the_sessions_stack():
    lines = """      package=com.iwankurnia.music
      active=true
      state=PlaybackState {state=PLAYING(3), position=57461, buffered position=124917, speed=1.0}
      metadata: size=38, description=Rose Petals, S. Carey, Hundred Acres
      package=com.android.bluetooth
      active=false
      state=PlaybackState {state=ERROR(7), position=0}
      metadata: size=0, description=null""".splitlines()
    m = status.parse_media(lines)
    assert m == {"package": "com.iwankurnia.music", "title": "Rose Petals", "artist": "S. Carey",
                 "album": "Hundred Acres", "playing": True}
    paused = [x.replace("PLAYING(3)", "PAUSED(2)") for x in lines]
    assert status.parse_media(paused)["playing"] is False
    assert status.parse_media(lines[4:]) is None                    # nothing playing or paused
    assert status.parse_media([]) is None
    assert status.parse("@@MEDIA\n" + "\n".join(lines))["media"]["title"] == "Rose Petals"
    assert status.media_key_args("next") == ["cmd", "media_session", "dispatch", "next"]
    assert status.media_key_args("rm -rf") is None


def test_frame_rate_with_the_link():
    sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))
    from kiteshell import phonelink
    assert status.link_words({"connected": True, "how": "wifi", "ms": 5, "fps": 30}) == \
        "Connected by Wi-Fi · 5 ms · 30 fps"
    assert status.link_words({"connected": True, "how": "wifi", "ms": 5, "fps": None}) == "Connected by Wi-Fi · 5 ms"
    phone = {"name": "S", "connected": True, "wifi": True, "ms": 5, "fps": 30}
    assert phonelink.response_text(phone) == "5 ms · 30 fps"
    assert phonelink.response_text(dict(phone, fps=None)) == "5 ms"
    assert phonelink.response_text(dict(phone, wifi=False)) == "USB · 30 fps"


def test_status_read_succeeds_with_nothing_playing():
    # found 2026-12-08: with no media session the last grep found nothing, the
    # read's exit code was 1 and the whole status was dropped
    assert status.COMMAND.rstrip().endswith("true")


def test_no_phone_without_kite_phone(tmp_path):
    # owner, 2026-12-09: KiteOS Phone removed, the Phone tile stayed in Quick
    # settings (its pairing is kept in the state folder for a reinstall)
    sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))
    from kiteshell import phonelink
    phones = tmp_path / "phones.json"
    phones.write_text('{"phones": {"p1": {"name": "Sense 10"}}}')
    agent = tmp_path / "kite-phoned"
    assert not phonelink.paired(str(phones), str(agent))          # not installed
    agent.write_text("")
    assert phonelink.paired(str(phones), str(agent))              # installed and paired
    phones.write_text('{"phones": {}}')
    assert not phonelink.paired(str(phones), str(agent))          # installed, none paired
