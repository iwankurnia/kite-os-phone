"""KiteOS Phone (packages/kite-phone): what adb and scrcpy print, QR pairing,
the per-user records, the scrcpy command line and launchers, and the
companion's catalogue. No phone, adb or GTK needed."""
import hashlib
import io
import json
import os
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PHONE = os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone")
sys.path.insert(0, PHONE)

from kitephone import adb, companion, pairing, registry, sessions  # noqa: E402


# ------------------------------------------------------------------ adb --
def test_devices_long_list():
    text = ("List of devices attached\n"
            "emulator-5554          device product:sdk_gphone64_x86_64 model:sdk_gphone64_x86_64 "
            "device:emu64xa transport_id:1\n"
            "192.168.1.20:41234     offline transport_id:3\n"
            "adb-R5CX1-AbCd._adb-tls-connect._tcp device product:x model:SH_M30 transport_id:4\n"
            "0123ABC                no permissions (missing udev rules? user is in the plugdev group); "
            "see [http://developer.android.com/tools/device.html]\n"
            "XYZ unauthorized usb:1-2 transport_id:5\n")
    d = adb.parse_devices(text)
    assert [x["serial"] for x in d] == ["emulator-5554", "192.168.1.20:41234",
                                        "adb-R5CX1-AbCd._adb-tls-connect._tcp", "0123ABC", "XYZ"]
    assert d[0]["state"] == "device" and d[0]["model"] == "sdk_gphone64_x86_64" and not d[0]["wifi"]
    assert d[1]["state"] == "offline" and d[1]["wifi"]
    assert d[2]["wifi"] and d[2]["model"] == "SH_M30"
    assert d[3]["state"] == "no-permissions"
    assert d[4]["state"] == "unauthorized" and d[4]["usb"] == "1-2"


def test_daemon_noise_is_skipped():
    text = "* daemon not running; starting now at tcp:5037\n* daemon started successfully\nList of devices attached\n"
    assert adb.parse_devices(text) == []


def test_track_blocks_split_across_reads():
    p = adb.TrackParser()
    block = "emulator-5554\tdevice\n"
    data = "%04x%s" % (len(block), block)
    assert p.feed(data[:3]) is None
    assert p.feed(data[3:10]) is None
    out = p.feed(data[10:])
    assert out == [{"serial": "emulator-5554", "state": "device", "wifi": False}]
    # an empty list (the phone went) is a block of length 0
    assert p.feed("0000") == []
    # two lists in one read: the newer wins
    b2 = "a\toffline\n"
    b3 = "a\tdevice\n"
    assert p.feed("%04x%s%04x%s" % (len(b2), b2, len(b3), b3))[0]["state"] == "device"


def test_track_plain_text_fallback():
    p = adb.TrackParser()
    assert p.feed("emulator-5554\tdevice\n")[0]["serial"] == "emulator-5554"


def test_mdns_services():
    text = ("List of discovered mdns services\n"
            "kiteos-ab12cd34\t_adb-tls-pairing._tcp\t192.168.1.20:37000\n"
            "adb-R5CX1-AbCd\t_adb-tls-connect._tcp.\t192.168.1.20:41234\n"
            "garbage line\n")
    s = adb.parse_mdns(text)
    assert s == [("kiteos-ab12cd34", "_adb-tls-pairing._tcp", "192.168.1.20:37000"),
                 ("adb-R5CX1-AbCd", "_adb-tls-connect._tcp", "192.168.1.20:41234")]
    assert pairing.find_service(s, "kiteos-ab12cd34") == "192.168.1.20:37000"
    assert pairing.find_service(s, "kiteos-other") is None
    assert pairing.connect_services(s) == {"adb-R5CX1-AbCd": "192.168.1.20:41234"}


def test_pair_and_connect_words():
    assert adb.pair_ok("Successfully paired to 192.168.1.20:37000 [guid=adb-R5CX1-AbCd]") == "adb-R5CX1-AbCd"
    assert adb.pair_ok("Successfully paired to 192.168.1.20:37000") == "paired"
    assert adb.pair_ok("Failed: Wrong password or connection was dropped.") is None
    assert adb.connect_ok("connected to 192.168.1.20:41234")
    assert adb.connect_ok("already connected to 192.168.1.20:41234")
    assert not adb.connect_ok("failed to connect to '192.168.1.20:41234': Connection refused")
    assert not adb.connect_ok("cannot connect to 192.168.1.20:41234: No route to host")


def test_typed_addresses():
    assert adb.valid_address("192.168.1.20:41234")
    for bad in ("192.168.1.20", "999.1.1.1:5555", "1.2.3.4:0", "1.2.3.4:70000", "host:5555",
                "1.2.3.4:5555; rm -rf ~", "1.2.3.4:5555\n", "", None):
        assert not adb.valid_address(bad), bad


# -------------------------------------------------------------- pairing --
class Fixed:
    def choice(self, seq):
        return seq[0]


def test_qr_payload():
    assert pairing.make_name(Fixed()) == "kiteos-aaaaaaaa"
    assert pairing.make_password(Fixed()) == "a" * 12
    assert pairing.qr_payload("kiteos-x", "pw") == "WIFI:T:ADB;S:kiteos-x;P:pw;;"
    assert pairing.qr_payload("a;b", 'c:"d') == 'WIFI:T:ADB;S:a\\;b;P:c\\:\\"d;;'


def test_names_are_random():
    names = {pairing.make_name() for _ in range(50)}
    pws = {pairing.make_password() for _ in range(50)}
    assert len(names) == 50 and len(pws) == 50
    assert all(p.isalnum() for p in pws)


# ------------------------------------------------------------- registry --
def test_ids_and_packages():
    assert registry.phone_id_for("R5CX1ABCD123") == "r5cx1abcd123"
    assert registry.phone_id_for("a-b-c-d-e-f-g-h-i-j-k-l-m-n-o-p-q") == "abcdefghijklmnop"
    hashed = registry.phone_id_for("unknown", "emulator-5554")
    assert registry.valid_id(hashed) and hashed != registry.phone_id_for("unknown", "emulator-5556")
    assert registry.valid_id(registry.phone_id_for("", "192.168.1.2:5555"))
    assert registry.phone_id_for("0123456789ABCDEF", "x") != "0123456789abcdef"   # a well-known fake serial
    assert registry.valid_package("com.whatsapp")
    assert registry.valid_package("org.mozilla.firefox_beta")
    for bad in ("whatsapp", "com..x", "../../etc", "com.x;rm", "com.x y", "com.x\n", ".com.x", "", None):
        assert not registry.valid_package(bad), bad
    assert not registry.valid_id("../x") and not registry.valid_id("ABC") and not registry.valid_id("")


def test_clean_text():
    assert registry.clean_text("  Whats\nApp\x00 ") == "Whats App"
    assert registry.clean_text("x" * 200) == "x" * 80
    assert registry.clean_text(None) == ""


def use_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))


def test_registry_round_trip_and_forget(tmp_path, monkeypatch):
    use_home(tmp_path, monkeypatch)
    r = registry.Registry()
    r.add("abc123def", "AQUOS sense10", "adb-X._adb-tls-connect._tcp", "17", "adb-X")
    r.add("abc123def", "AQUOS sense10", "ABC123DEF", "17")
    assert registry.Registry().phones["abc123def"]["serials"] == ["adb-X._adb-tls-connect._tcp", "ABC123DEF"]
    assert r.find_by_serial("ABC123DEF") == "abc123def"
    assert r.find_by_serial("adb-X-other._adb-tls-connect._tcp") == "abc123def"      # by the pairing guid
    assert r.find_by_serial("nobody") is None
    apps = r.save_apps("abc123def", [
        {"package": "com.b", "label": "beta"}, {"package": "com.a", "label": "Alpha"},
        {"package": "com.a", "label": "dup"}, {"package": "../evil", "label": "x"},
        {"package": "com.c", "label": ""}], "scrcpy")
    assert [a["package"] for a in apps] == ["com.a", "com.b", "com.c"]
    assert apps[2]["label"] == "com.c"
    os.makedirs(registry.icons_dir("abc123def"))
    open(os.path.join(registry.icons_dir("abc123def"), "com.a.png"), "wb").close()
    sessions.write_desktop("abc123def", "com.a", "Alpha", "AQUOS")
    other = sessions.write_desktop("zzz999", "com.a", "Alpha", "Other") if registry.valid_id("zzz999") else None
    removed = r.forget("abc123def")
    assert len(removed) == 3
    assert not os.path.exists(registry.icons_dir("abc123def"))
    assert "abc123def" not in registry.Registry().phones
    assert os.path.exists(other)                     # another phone's launcher stays


def test_corrupt_registry_is_empty(tmp_path, monkeypatch):
    use_home(tmp_path, monkeypatch)
    os.makedirs(registry.state_dir())
    with open(os.path.join(registry.state_dir(), "phones.json"), "w") as f:
        f.write("{not json")
    assert registry.Registry().phones == {}
    with open(os.path.join(registry.state_dir(), "phones.json"), "w") as f:
        json.dump({"phones": {"../x": {}, "good1": {"name": "A"}, "bad2": "str"}}, f)
    assert list(registry.Registry().phones) == ["good1"]


# ------------------------------------------------------------- sessions --
def test_power_modes(tmp_path):
    f = tmp_path / "power"
    for mode in ("saving", "balanced", "ac", "full"):
        f.write_text(mode + "\n")
        assert sessions.power_mode(str(f)) == mode
    f.write_text("weird\n")
    assert sessions.power_mode(str(f)) == "balanced"
    assert sessions.power_mode(str(tmp_path / "none")) == "balanced"


def test_scrcpy_args():
    a = sessions.scrcpy_args("emulator-5554", "com.whatsapp", "WhatsApp", "saving")
    assert "--serial=emulator-5554" in a and "--start-app=com.whatsapp" in a
    assert "--max-fps=30" in a and "--new-display=360x640/160" in a and "--flex-display" in a
    assert "--no-vd-system-decorations" in a
    # typing works from a real keyboard and from KiteOS's on-screen one (text)
    assert "--keyboard=sdk" in a and "--prefer-text" in a and "--display-ime-policy=hide" in a
    assert "--window-title=WhatsApp" in a and "--no-audio" not in a and "--turn-screen-off" not in a
    assert "--turn-screen-off" in sessions.scrcpy_args("s", "com.x", "X", screen_off=True)
    a = sessions.scrcpy_args("s", "com.x", "X\nY", "ac", audio=False, restart=True, size="720x1280/320")
    assert "--new-display=720x1280/320" in a
    assert "--start-app=+com.x" in a and "--max-fps=30" in a and "--no-audio" in a   # 30 at most
    assert "--video-bit-rate=8M" in a
    assert "--video-bit-rate=3M" in sessions.scrcpy_args("s", "com.x", "X", "ac", rate="3M")
    assert "--window-title=X Y" in a


def test_bit_rate_follows_the_connection():
    assert sessions.bit_rate("ac", "cable") == "16M"
    assert sessions.bit_rate("balanced", "cable") == "16M"                        # as a cable, outside Battery saver
    # Wi-Fi capped as before 2.1.9 (owner, 2026-12-09): 2 to 6 Mbit/s, the mode's most
    assert sessions.bit_rate("ac", "wifi", 65) == "6M"           # the Infinix on 2.4 GHz
    assert sessions.bit_rate("ac", "wifi", 19) == "2M"
    clean = {"rtt": 4.0, "jitter": 2.0, "loss": 0.0}
    assert sessions.bit_rate("ac", "wifi", 390, clean) == "6M"   # the Sense 10 on 5 GHz: never more than 6
    assert sessions.bit_rate("balanced", "wifi", 390, clean) == "4M"   # Balanced's most
    assert sessions.bit_rate("ac", "wifi", None) == "4M"         # not known
    assert sessions.bit_rate("ac", "wifi", 65, {"jitter": 120.0, "loss": 0.0}) == "4M"   # jittery: 2 less
    assert sessions.bit_rate("saving", "wifi", 65) == "2M"       # Battery saver's most
    assert sessions.bit_rate("saving", "cable") == "2M"


IW_24 = """Connected to 9c:53:22:aa:bb:cc (on wlp0s20f3)
	SSID: Residence3
	freq: 2442.0
	RX: 1061713 bytes (2962 packets)
	TX: 290227 bytes (1512 packets)
	signal: -59 dBm
	rx bitrate: 270.0 MBit/s MCS 15 40MHz short GI
	tx bitrate: 216.0 MBit/s MCS 13 40MHz
"""

ROUTE = """Iface	Destination	Gateway 	Flags	RefCnt	Use	Metric	Mask		MTU	Window	IRTT
enp1s0	00000000	0101A8C0	0003	0	0	700	00000000	0	0	0
wlp0s20f3	00000000	0101A8C0	0003	0	0	600	00000000	0	0	0
wlp0s20f3	0001A8C0	00000000	0001	0	0	600	00FFFFFF	0	0	0
"""


def test_laptop_wifi_is_read_from_iw():
    # the laptop's own Wi-Fi leg (owner, 2026-12-12): its band and sending speed
    assert sessions.parse_iw_link(IW_24) == {"freq": 2442.0, "tx_mbps": 216.0}
    assert sessions.parse_iw_link("Not connected.\n") is None
    assert sessions.parse_iw_link("freq: 5180\n") == {"freq": 5180.0, "tx_mbps": None}
    assert sessions.default_route_iface(ROUTE) == "wlp0s20f3"           # the lowest metric
    assert sessions.default_route_iface("Iface\tDestination\n") is None


def test_laptop_wifi_only_when_the_route_is_wireless(tmp_path):
    (tmp_path / "wlp0s20f3" / "wireless").mkdir(parents=True)
    (tmp_path / "enp1s0").mkdir()
    calls = []

    def run(argv):
        calls.append(argv)
        return IW_24
    host = sessions.host_wifi(route_text=ROUTE, sys_net=str(tmp_path), run=run)
    assert host == {"freq": 2442.0, "tx_mbps": 216.0, "iface": "wlp0s20f3"}
    assert calls == [[sessions.IW, "dev", "wlp0s20f3", "link"]]
    # a cable to the router: the laptop's side is not the slow part, iw is not asked
    wired = ROUTE.replace("\t600\t", "\t900\t")
    assert sessions.host_wifi(route_text=wired, sys_net=str(tmp_path), run=run) is None and len(calls) == 1
    assert sessions.host_wifi(route_text="", sys_net=str(tmp_path), run=run) is None
    assert sessions.host_wifi(route_text=ROUTE, sys_net=str(tmp_path), run=lambda a: None) is None


def test_bit_rate_follows_the_slower_wifi_leg():
    clean = {"jitter": 5.0, "loss": 0.0}
    laptop_24 = {"freq": 2442.0, "tx_mbps": 216.0}
    laptop_5 = {"freq": 5180.0, "tx_mbps": 30.0}
    # the phone on 5 GHz at 259 Mbit/s, the laptop on 2.4 GHz: 3 at most
    assert sessions.bit_rate("ac", "wifi", 259, clean, host=laptop_24) == "3M"
    assert sessions.bit_rate("ac", "wifi", 259, {"jitter": 120.0, "loss": 0.0}, host=laptop_24) == "2M"
    # the laptop's own link is the slower one: a tenth of it
    assert sessions.bit_rate("ac", "wifi", 259, clean, host=laptop_5) == "3M"
    assert sessions.bit_rate("ac", "wifi", 259, clean, host={"freq": 5180.0, "tx_mbps": 866.0}) == "6M"
    assert sessions.bit_rate("ac", "wifi", None, clean, host={"freq": 5180.0, "tx_mbps": None}) == "4M"
    # not on Wi-Fi itself (None), or the phone on a cable: as before
    assert sessions.bit_rate("ac", "wifi", 259, clean, host=None) == "6M"
    assert sessions.bit_rate("ac", "cable", None, None, host=laptop_24) == "16M"
    assert sessions.bit_rate("saving", "wifi", 259, clean, host=laptop_24) == "2M"
    assert sessions.slower_link(259, laptop_5) == 30 and sessions.slower_link(None, laptop_5) == 30
    assert sessions.slower_link(65, None) == 65 and sessions.slower_link(None, None) is None
    # a laptop link under 20 Mbit/s is a poor link: 20 fps
    fps, rate, _buf = sessions.stream_profile("ac", "wifi", 259, clean, host={"freq": 2412.0, "tx_mbps": 11.0})
    assert (fps, rate) == (20, "2M")
    fps, rate, _buf = sessions.stream_profile("ac", "wifi", 259, clean, host=laptop_24)
    assert (fps, rate) == (30, "3M")


def test_scrcpy_env():
    env = sessions.scrcpy_env({"WAYLAND_DISPLAY": "wayland-1", "HOME": "/h"}, "abc", "com.x", "/opt/adb", "/opt/srv",
                              drivers=set())
    assert env["SDL_APP_ID"] == "phone.abc.com.x" and env["ADB"] == "/opt/adb"
    assert env["ANDROID_ADB_SERVER_PORT"] == adb.PORT != "5037"
    remote = sessions.scrcpy_env({"ADB_SERVER_SOCKET": "tcp:h:5037"}, "a", "b.c", "/adb", drivers=set())
    assert "ANDROID_ADB_SERVER_PORT" not in remote
    assert env["SCRCPY_SERVER_PATH"] == "/opt/srv" and env["SDL_VIDEO_DRIVER"] == "wayland"
    assert "SDL_VIDEO_DRIVER" not in sessions.scrcpy_env({}, "a", "b.c", "/adb", drivers=set())
    assert "LIBGL_ALWAYS_SOFTWARE" not in sessions.scrcpy_env({}, "a", "b.c", "/adb", drivers={"i915"})
    assert sessions.scrcpy_env({}, "a", "b.c", "/adb", drivers={"vmwgfx"})["LIBGL_ALWAYS_SOFTWARE"] == "1"
    assert sessions.scrcpy_env({}, "a", "b.c", "/adb", drivers=set())["SDL_VIDEO_WAYLAND_SCALE_TO_DISPLAY"] == "1"


def test_gpu_drivers(tmp_path):
    drm = tmp_path / "class" / "drm"
    for card, driver in (("card0", "vmwgfx"), ("card1", "i915")):
        (drm / card / "device").mkdir(parents=True)
        (tmp_path / driver).mkdir()
        os.symlink(str(tmp_path / driver), str(drm / card / "device" / "driver"))
    (drm / "card0-Virtual-1").mkdir()
    assert sessions.gpu_drivers(str(tmp_path)) == {"vmwgfx", "i915"}
    assert sessions.gpu_drivers(str(tmp_path / "none")) == set()


def test_desktop_entry_matches_window(tmp_path, monkeypatch):
    use_home(tmp_path, monkeypatch)
    path = sessions.write_desktop("abc123", "com.whatsapp", "WhatsApp\nExec=evil", "AQUOS")
    text = open(path).read()
    assert os.path.basename(path) == "phone.abc123.com.whatsapp.desktop"
    assert "StartupWMClass=phone.abc123.com.whatsapp" in text
    assert "Exec=phonectl launch abc123 com.whatsapp" in text
    assert [l for l in text.splitlines() if l.startswith("Exec=")] == ["Exec=phonectl launch abc123 com.whatsapp"]
    assert "Name=WhatsApp Exec=evil" in text
    assert "Icon=phone" in text and "TryExec=phonectl" in text
    assert "Categories=X-KiteOS-Phone;" in text and "X-KiteOS-Phone-Name=AQUOS" in text
    try:
        sessions.write_desktop("abc123", "../x", "x", "y")
        assert False
    except ValueError:
        pass
    # the taskbar finds the launcher from the window's app id
    sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))
    from kiteshell import taskbar
    index = taskbar.build_index([("phone.abc123.com.whatsapp.desktop", "phone.abc123.com.whatsapp",
                                  "phonectl launch abc123 com.whatsapp")])
    assert taskbar.match_app(["phone.abc123.com.whatsapp"], index) == "phone.abc123.com.whatsapp.desktop"


def test_list_apps_and_failures():
    text = ("[server] INFO: List of apps:\n"
            " * Settings                        com.android.settings\n"
            " - WhatsApp                        com.whatsapp\n"
            " - Two  Spaces  Name               org.example.two\n"
            " - bad                             ../../x\n")
    apps = sessions.parse_list_apps(text)
    assert apps == [{"package": "com.android.settings", "label": "Settings", "system": True},
                    {"package": "com.whatsapp", "label": "WhatsApp", "system": False},
                    {"package": "org.example.two", "label": "Two  Spaces  Name", "system": False}]
    assert "not connected" in sessions.failure_reason("ERROR: Could not find any ADB device")
    assert "allowed" in sessions.failure_reason("adb: device unauthorized.")
    assert sessions.failure_reason("ERROR: Something odd\nERROR: Server died") == "Server died"
    assert sessions.failure_reason("") == "The app could not be opened."


# ------------------------------------------------------------ companion --
def test_companion_catalogue():
    assert companion.parse_version("package:org.kiteos.phone.companion versionCode:3\n") == 3
    assert companion.parse_version("package:org.kiteos.phone.companionx versionCode:3\n") == 0
    assert companion.parse_version("") == 0
    doc = {"version": 1, "apps": [{"package": "com.a", "label": "A", "system": False, "icon_hash": "ab"},
                                  {"label": "no package"}, "junk"]}
    assert companion.parse_catalog(json.dumps(doc).encode()) == [
        {"package": "com.a", "label": "A", "system": False, "icon_hash": "ab"}]
    assert companion.parse_catalog(b"Error: no such provider") is None
    assert companion.parse_catalog(b"\xff\xfe") is None
    assert companion.parse_catalog(b"[]") is None
    assert companion.good_png(companion.PNG_MAGIC + b"x")
    assert not companion.good_png(b"GIF89a") and not companion.good_png(companion.PNG_MAGIC + b"x" * 600000)
    assert companion.icon_uri("com.a") == "content://org.kiteos.phone.companion/icon/com.a"


def test_companion_keep_awake_commands():
    assert companion.MIN_VERSION >= 2          # the keep-awake screen came in version 2
    assert companion.awake_args("start", 300) == [
        "am", "start", "--display", "0", "-n", "org.kiteos.phone.companion/.AwakeActivity", "--ei", "for", "300"]
    # renew and stop are broadcasts: they never open the screen again
    for what in ("renew", "stop"):
        args = companion.awake_args(what, 300)
        assert args[:4] == ["am", "broadcast", "-a", "org.kiteos.phone.companion." + what.upper()]
        assert "-p" in args and "start" not in args
    assert companion.awake_args("other") is None


# ---------------------------------------------------------------- tools --
# kite-phone carries scrcpy and adb: scripts/fetch-phone-tools.sh puts the
# pinned release (scripts/phone-tools.conf) into the package tree at build time.
FETCH = os.path.join(ROOT, "scripts", "fetch-phone-tools.sh")


def release_tar(files, top="scrcpy-linux-x86_64-v5.0.1"):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name, data in files.items():
            info = tarfile.TarInfo((top + "/" if top else "") + name)
            info.size = len(data)
            info.mode = 0o755
            t.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def run_fetch(tmp_path, data, sha=None):
    import subprocess
    (tmp_path / "release.tar.gz").write_bytes(data)
    conf = tmp_path / "phone-tools.conf"
    conf.write_text("SCRCPY_VERSION=5.0.1\nSCRCPY_ASSET=s.tar.gz\nSCRCPY_SHA256=%s\n"
                    % (sha or hashlib.sha256(data).hexdigest()))
    env = dict(os.environ, PHONE_TOOLS_CONF=str(conf), SCRCPY_URL="file://%s" % (tmp_path / "release.tar.gz"),
               KITE_PHONE_TOOLS_CACHE=str(tmp_path / "cache"))
    dest = tmp_path / "tools"
    p = subprocess.run(["bash", FETCH, str(dest)], env=env, capture_output=True, text=True)
    return p, dest


def test_the_pinned_release_goes_into_the_package(tmp_path):
    good = release_tar({"adb": b"ADB", "scrcpy": b"SCRCPY", "scrcpy-server": b"JAR", "LICENSE": b"Apache",
                        "icon.png": b"P"})
    p, dest = run_fetch(tmp_path, good)
    assert p.returncode == 0, p.stderr
    assert (dest / "adb").read_bytes() == b"ADB" and os.access(str(dest / "scrcpy"), os.X_OK)
    assert not os.access(str(dest / "scrcpy-server"), os.X_OK)
    assert (dest / "licences" / "LICENSE").read_bytes() == b"Apache"
    assert "scrcpy 5.0.1" in (dest / "README").read_text()
    assert not (dest / "icon.png").exists()
    # the cached copy is used again without a download
    (tmp_path / "release.tar.gz").unlink()
    p, _ = run_fetch(tmp_path, good)
    assert p.returncode == 0, p.stderr


def test_a_tampered_or_incomplete_release_changes_nothing(tmp_path):
    good = release_tar({"adb": b"ADB", "scrcpy": b"SCRCPY", "scrcpy-server": b"JAR"})
    p, dest = run_fetch(tmp_path, good + b"x", sha=hashlib.sha256(good).hexdigest())
    assert p.returncode != 0 and "checksum" in p.stderr
    assert not dest.exists() and not os.listdir(str(tmp_path / "cache"))
    p, dest = run_fetch(tmp_path, release_tar({"adb": b"a", "scrcpy": b"s"}))       # no server
    assert p.returncode != 0 and "scrcpy-server" in p.stderr and not dest.exists()


def test_the_tools_are_found_in_the_package():
    assert adb.OPT == "/usr/lib/kite/phone/tools" or os.environ.get("KITE_PHONE_OPT")
    assert companion.APK.endswith("/tools/kite-phone-companion.apk") or os.environ.get("KITE_PHONE_COMPANION")
    build = open(os.path.join(ROOT, "build.sh")).read()
    assert "rm -f live/config/packages.chroot/kite-phone_*.deb" in build       # not on the ISO


def test_launcher_for_every_app_and_none_for_gone(tmp_path, monkeypatch):
    use_home(tmp_path, monkeypatch)
    apps = [{"package": "com.a", "label": "A"}, {"package": "com.b", "label": "B"}]
    assert sessions.sync_launchers("abc123", apps, "AQUOS") == (3, 0)          # and "Phone screen"
    assert sessions.sync_launchers("abc123", apps, "AQUOS") == (0, 0)          # nothing rewritten
    sessions.write_desktop("zzz999", "com.a", "A", "Other")
    assert sessions.sync_launchers("abc123", apps[:1], "AQUOS sense10") == (2, 1)   # renamed phone, b gone
    names = sorted(os.listdir(registry.apps_dir()))
    assert names == ["phone.abc123.com.a.desktop", "phone.abc123.screen.desktop", "phone.zzz999.com.a.desktop"]
    assert "X-KiteOS-Phone-Name=AQUOS sense10" in open(sessions.desktop_path("abc123", "com.a")).read()
    screen = open(os.path.join(registry.apps_dir(), "phone.abc123.screen.desktop")).read()
    assert "Exec=phonectl screen abc123" in screen and "StartupWMClass=phone.abc123.screen" in screen
    assert sessions.sync_launchers("abc123", [], "") == (0, 2)        # phone away: all of its go
    assert sorted(os.listdir(registry.apps_dir())) == ["phone.zzz999.com.a.desktop"]


def test_settings_file(tmp_path, monkeypatch):
    NEW = {"link": True, "notifications": True, "clipboard": True, "vibrate": True,     # owner, 2026-12-08
           "active": "", "quality": 0, "max_fps": 0}                                                    # owner, 2026-12-15
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert sessions.load_settings() == {"screen_off": False, "sound": True, "prefer_cable": True, **NEW}
    saved = sessions.save_settings({"screen_off": True, "evil": 1, "sound": "no"})
    assert saved == {"screen_off": True, "sound": True, "prefer_cable": True, **NEW}
    assert sessions.load_settings() == {"screen_off": True, "sound": True, "prefer_cable": True, **NEW}
    (tmp_path / "kite" / "phone.json").write_text("not json")
    assert sessions.load_settings() == {"screen_off": False, "sound": True, "prefer_cable": True, **NEW}
    (tmp_path / "kite" / "phone.json").write_text('{"screen_off": "yes", "sound": false}')
    assert sessions.load_settings() == {"screen_off": False, "sound": False, "prefer_cable": True, **NEW}


def test_display_follows_screen_scale():
    assert sessions.display_size() == "360x640/160"
    assert sessions.display_size(2) == "720x1280/320"
    assert sessions.display_size(1.25) == "448x800/200"                 # multiples of 8
    assert sessions.display_size(1, room=700) == "344x608/152"          # a short screen: all of it smaller
    assert sessions.display_size(1, room=300) == "216x384/96"           # never under 0.6 point per dp
    assert sessions.display_size(0.25) == "176x320/80"                   # never under half a pixel a point
    assert sessions.display_size(None) == "360x640/160"


def test_windows_take_the_phones_shape():
    infinix = sessions.parse_phone_screen("Physical size: 1080x2400\nPhysical density: 420")
    assert infinix == (1080, 2400, 420) and sessions.phone_screen_dp(infinix) == (411, 914)
    # the phone's own screen as the display (apps such as TikTok size things
    # by the main screen), the video scaled to this laptop's window
    assert sessions.new_display(infinix, 1.25, 864.0, follow=False) == ("1080x2400/420", (432, 968))
    # following the window (the default): KiteOS's own size, one dp a point
    # in the screen's pixels (200 dpi at 125 %), the phone's 411 dp wide, as
    # tall as the screen allows
    assert sessions.new_display(infinix, 1.25, 864.0) == ("512x968/200", None)
    assert sessions.window_points(1.25, 864.0, (411, 914), follow=True) == (410, 774)
    assert sessions.follow_display(1, None, (411, 914)) == "408x912/160"         # room enough: the phone's height
    assert sessions.window_points(1.25, 864.0, sessions.phone_screen_dp(infinix)) == (346, 774)
    assert sessions.new_display(None, 1.25) == ("448x800/200", None)
    over = "Physical size: 1080x2400\nOverride size: 720x1600\nPhysical density: 420\nOverride density: 320"
    assert sessions.parse_phone_screen(over) == (720, 1600, 320)             # its own Display size setting
    assert sessions.parse_phone_screen("Physical size: 2400x1080\nPhysical density: 420") == (1080, 2400, 420)
    assert sessions.parse_phone_screen("") is None
    a = sessions.scrcpy_args("s", "com.x", "X", size="1080x2400/420", window=(432, 968))
    assert "--new-display=1080x2400/420" in a and "--max-size=968" in a      # the video, not the display
    assert "--flex-display" not in a                         # the display keeps the phone's size
    assert "--flex-display" in sessions.scrcpy_args("s", "com.x", "X")


def test_parse_wlr_randr():
    text = json.dumps([
        {"name": "eDP-1", "enabled": True, "scale": 1.5, "transform": "normal",
         "modes": [{"width": 2880, "height": 1800, "current": True}, {"width": 1920, "height": 1080}]},
        {"name": "HDMI-A-1", "enabled": False, "scale": 3.0, "modes": []},
        {"name": "DP-1", "enabled": True, "scale": 1.0, "transform": "90",
         "modes": [{"width": 1920, "height": 1080, "current": True}]}])
    scale, room = sessions.parse_outputs(text)
    assert scale == 1.5 and room == 1200
    assert sessions.parse_outputs("garbage") == (1.0, None)
    assert sessions.parse_outputs("[]") == (1.0, None)


def test_own_adb_port():
    assert adb.Adb(path="/x", env={}).env["ANDROID_ADB_SERVER_PORT"] == adb.PORT
    assert "ANDROID_ADB_SERVER_PORT" not in adb.Adb(path="/x", env={"ADB_SERVER_SOCKET": "tcp:h:1"}).env


def test_auto_connect_grant():
    assert companion.grant_args() == ["pm", "grant", "org.kiteos.phone.companion",
                                      "android.permission.WRITE_SECURE_SETTINGS"]


def test_away_phone_found_by_its_announced_name():
    services = [("adb-15516705CT003604-CurjuY", "_adb-tls-connect._tcp.", "192.168.0.181:46025"),
                ("adb-OTHER123-Ab", "_adb-tls-connect._tcp", "192.168.0.9:41000"),
                ("adb-15516705CT003604-CurjuY", "_adb-tls-pairing._tcp", "192.168.0.181:37000")]
    by_name = {"15516705ct003604": {"serials": ["adb-15516705CT003604-CurjuY._adb-tls-connect._tcp"]}}
    assert pairing.away_targets(services, by_name, set()) == [
        ("15516705ct003604", "adb-15516705CT003604-CurjuY._adb-tls-connect._tcp")]
    by_serial = {"15516705ct003604": {"serials": ["192.168.0.181:37727"]}}       # never seen by name
    assert pairing.away_targets(services, by_serial, set())[0][0] == "15516705ct003604"
    assert pairing.away_targets(services, by_name, {"15516705ct003604"}) == []   # connected
    assert pairing.away_targets([], by_name, set()) == []
    stranger = {"aq1serial": {"serials": ["adb-AQ1SERIAL-x._adb-tls-connect._tcp"]}}
    assert pairing.away_targets(services, stranger, set()) == []


def test_companion_link_words():
    no = {"usb_on_demand": False}
    assert companion.read_state(b'{"auto_connect":true,"lock":true}') == dict(no, auto_connect=True, lock=True)
    assert companion.read_state(b'{"auto_connect":true}') == dict(no, auto_connect=True, lock=False)
    assert companion.read_state(b"") == dict(no, auto_connect=False, lock=False)
    assert companion.read_state(b'{"auto_connect":true,"lock":true,"usb_on_demand":true}')["usb_on_demand"]
    args = companion.connected_args(150, "eyvan's laptop")
    assert args[:4] == ["am", "broadcast", "-a", "org.kiteos.phone.companion.CONNECTED"]
    assert args[4:10] == ["-p", "org.kiteos.phone.companion", "--ei", "for", "150", "--es"]
    assert args[11] == "'eyvan'\"'\"'s laptop'"                    # quoted for adb's shell
    assert companion.setup_args() == ["am", "start", "-n", "org.kiteos.phone.companion/.SetupActivity"]


def test_phone_address_from_its_announcement():
    services = [("adb-15516705CT003604-CurjuY", "_adb-tls-connect._tcp", "192.168.0.181:43727")]
    rec = {"serials": ["adb-15516705CT003604-CurjuY._adb-tls-connect._tcp"]}
    assert pairing.address_of(services, "15516705ct003604", rec) == "192.168.0.181:43727"
    assert pairing.address_of([], "15516705ct003604", rec) is None


def test_codec_from_the_phones_encoders():
    infinix = """    --video-codec=h264 --video-encoder=c2.mtk.avc.encoder             (hw) [vendor]
    --video-codec=h264 --video-encoder=c2.android.avc.encoder         (sw)
    --video-codec=h265 --video-encoder=c2.mtk.hevc.encoder            (hw) [vendor]
    --video-codec=h265 --video-encoder=c2.android.hevc.encoder        (sw)
    --video-codec=av1 --video-encoder=c2.android.av1.encoder          (sw)
"""
    assert sessions.parse_encoders(infinix) == {"h264", "h265"}
    assert sessions.best_codec(sessions.parse_encoders(infinix)) == "h265"
    assert sessions.best_codec({"h264"}) == "h264"              # software H.265 is not used
    assert sessions.best_codec(sessions.parse_encoders("")) == "h264"
    assert "--video-codec=h265" in sessions.scrcpy_args("s", "com.x", "X", codec="h265")
    assert "--video-codec=h264" in sessions.scrcpy_args("s", "com.x", "X", codec="vp9")


def test_video_buffer_only_over_wifi():
    assert sessions.video_buffer("wifi") == 50 and sessions.video_buffer("cable") == 0
    assert "--video-buffer=50" in sessions.scrcpy_args("s", "com.x", "X", buffer_ms=50)
    assert "--video-buffer=0" in sessions.scrcpy_args("s", "com.x", "X")


PING = """--- 192.168.0.181 ping statistics ---
6 packets transmitted, 6 received, +12 duplicates, 0% packet loss, time 1002ms
rtt min/avg/max/mdev = 15.039/70.793/155.649/57.465 ms
"""


def test_link_measured_by_ping():
    assert sessions.parse_ping(PING) == {"rtt": 70.793, "jitter": 57.465, "loss": 0.0, "rtts": []}
    assert sessions.parse_ping("ping: connect: Network is unreachable") is None


PING_LINES = """PING 192.168.0.189 (192.168.0.189) 56(84) bytes of data.
64 bytes from 192.168.0.189: icmp_seq=1 ttl=64 time=31.2 ms
64 bytes from 192.168.0.189: icmp_seq=2 ttl=64 time=29.0 ms
64 bytes from 192.168.0.189: icmp_seq=2 ttl=64 time=33.5 ms (DUP!)
64 bytes from 192.168.0.189: icmp_seq=3 ttl=64 time=140 ms
64 bytes from 192.168.0.189: icmp_seq=4 ttl=64 time=35.9 ms

--- 192.168.0.189 ping statistics ---
4 packets transmitted, 4 received, +1 duplicates, 0% packet loss, time 602ms
rtt min/avg/max/mdev = 29.0/53.9/140/43.1 ms
"""


def test_each_round_trip_is_kept():
    q = sessions.parse_ping(PING_LINES)
    assert q["rtts"] == [31.2, 29.0, 33.5, 140.0, 35.9] and q["jitter"] == 43.1


def test_link_spread_is_how_late_the_slow_replies_came():
    assert sessions.link_spread([29.0, 31.2, 33.5, 35.9, 140.0]) == 140.0 - 29.0
    assert sessions.link_spread([10.0] * 9 + [500.0]) == 0.0        # one in ten late: under the 90th
    assert sessions.link_spread([10.0, 12.0]) is None               # too few to tell


def test_video_buffer_follows_the_last_minutes_not_one_ping():
    clean = {"rtt": 4.0, "jitter": 1.0, "loss": 0.0, "rtts": [4.0, 4.2, 4.1, 4.3, 4.0, 4.4]}
    rough = {"rtt": 60.0, "jitter": 40.0, "loss": 0.0, "rtts": [30.0, 35.0, 150.0, 210.0, 40.0, 33.0]}
    # a clean measurement just before a window no longer hides a rough minute before it
    q = sessions.pooled_quality([(100.0, rough), (160.0, clean)], 161.0)
    assert q["rtt"] == 4.0 and q["spread"] == 150.0 - 4.0     # 90th of the twelve replies, less the best
    assert sessions.stream_profile("ac", "wifi", 80, q)[2] == 150
    # older than LINK_MEMORY is forgotten
    q = sessions.pooled_quality([(100.0, rough), (500.0, clean)], 501.0)
    assert q["spread"] < 1 and sessions.stream_profile("ac", "wifi", 80, q)[2] == 0
    assert sessions.pooled_quality([(1.0, rough)], 1000.0) is None
    # the spread counts before ping's jitter, and never past the most
    assert sessions.stream_profile("ac", "wifi", 80, {"jitter": 5.0, "loss": 0.0, "spread": 120.0})[2] == 120
    assert sessions.stream_profile("ac", "wifi", 80, {"jitter": 5.0, "loss": 0.0, "spread": 900.0})[2] == 250


def test_stream_adjusts_to_the_connection():
    infinix = sessions.parse_ping(PING)                      # 2.4 GHz, 65 Mbit/s, jitter 57 ms
    assert sessions.stream_profile("ac", "wifi", 65, infinix) == (30, "6M", 60)
    assert sessions.stream_profile("ac", "cable") == (60, "16M", 0)          # steady: the best
    assert sessions.stream_profile("saving", "cable") == (30, "2M", 0)       # 30 in Battery saver
    clean = {"rtt": 4.0, "jitter": 2.0, "loss": 0.0}
    # Wi-Fi as before 2.1.9 (owner, 2026-12-09): 30 fps and 6 Mbit/s at most, the cable keeps 60 and 16
    assert sessions.stream_profile("ac", "wifi", 400, clean) == (30, "6M", 0)
    assert sessions.stream_profile("ac", "wifi", 80, {"jitter": 20.0, "loss": 0.0}) == (30, "6M", 20)
    jittery = {"rtt": 150.0, "jitter": 180.0, "loss": 3.0}
    assert sessions.stream_profile("ac", "wifi", 65, jittery) == (30, "4M", 180)
    assert sessions.stream_profile("ac", "wifi", 65, dict(jittery, jitter=900.0))[2] == 250   # the most
    poor = {"rtt": 90.0, "jitter": 40.0, "loss": 6.0}
    assert sessions.stream_profile("ac", "wifi", 19, poor) == (20, "2M", 40)
    assert sessions.stream_profile("saving", "wifi", 65, infinix) == (30, "2M", 60)
    assert sessions.stream_profile("ac", "wifi", None, None) == (30, "4M", 50)   # not measured yet
    a = sessions.scrcpy_args("s", "com.x", "X", "ac", fps=20, rate="2M", buffer_ms=40)
    assert "--max-fps=20" in a and "--video-bit-rate=2M" in a and "--video-buffer=40" in a
    assert "--max-fps=30" in sessions.scrcpy_args("s", "com.x", "X", "saving")
    assert "--max-fps=60" in sessions.scrcpy_args("s", "com.x", "X", "saving", fps=60)   # one chosen in Settings
    assert "--max-fps=60" in sessions.mirror_args("s", "P", "saving", fps=60)


def test_connected_says_whether_the_computer_shows_apps():
    assert companion.connected_args(75, "k")[-15:-12] == ["--ez", "streaming", "false"]
    assert companion.connected_args(75, "k", True)[-15:-12] == ["--ez", "streaming", "true"]
    # low-latency Wi-Fi on the phone only over Wi-Fi (companion 1.0.40)
    assert companion.connected_args(75, "k", True)[-12:-9] == ["--ez", "wifi_link", "false"]
    assert companion.connected_args(75, "k", True, wifi_link=True)[-12:-9] == ["--ez", "wifi_link", "true"]
    # vibrate while connected (owner, 2026-12-08), sent with every renewal
    assert companion.connected_args(75, "k")[-9:-6] == ["--ez", "vibrate", "false"]
    assert companion.connected_args(75, "k", vibrate=True)[-9:-6] == ["--ez", "vibrate", "true"]


def test_managed_sleep_words():
    # owner, 2026-12-14: managed sleep instead of the KiteOS lock (companion
    # 1.0.41); the companion holds the screen on only while the phone is dark
    assert companion.MIN_VERSION >= 41
    assert companion.connected_args(75, "k")[-6:] == ["--ez", "managed_sleep", "true", "--ez", "dark", "false"]
    assert companion.connected_args(75, "k", dark=True)[-3:] == ["--ez", "dark", "true"]
    assert "app_process / org.kiteos.phone.companion.ScreenBridge" in companion.SCREEN_COMMAND
    assert companion.SCREEN_COMMAND.startswith("CLASSPATH=$(pm path org.kiteos.phone.companion ")
    assert (companion.SCREEN_DARK, companion.SCREEN_LIGHT, companion.SCREEN_END) == ("DARK\n", "LIGHT\n", "END\n")
    assert companion.parse_screen_line("READY") == ("ready", None)
    assert companion.parse_screen_line("DARK\r") == ("dark", None)
    assert companion.parse_screen_line(" LIGHT") == ("light", None)
    assert companion.parse_screen_line("ERROR lock nope") == ("error", "lock nope")
    assert companion.parse_screen_line("ERROR") == ("error", "")
    for junk in ("", None, "DEBUG display on=true", "dark", "LIGHTS", "END"):
        assert companion.parse_screen_line(junk) is None, junk


def test_audio_follows_the_connection_and_the_picture():
    assert sessions.audio_settings("cable") == ("256K", 50)
    assert sessions.audio_settings("wifi", 72, {"jitter": 20.0, "loss": 0.0}, 20) == ("128K", 50)
    assert sessions.audio_settings("wifi", 390, {"jitter": 2.0, "loss": 0.0}, 0) == ("128K", 50)    # Wi-Fi's most
    assert sessions.audio_settings("wifi", 72, {"jitter": 120.0, "loss": 0.0}, 120) == ("128K", 120)  # in step
    assert sessions.audio_settings("wifi", 19, None, 50) == ("64K", 50)                              # poor link
    assert sessions.audio_settings("wifi", 72, {"loss": 6.0}, 60) == ("64K", 60)
    assert sessions.audio_settings("cable", mode="saving") == ("64K", 50)
    a = sessions.scrcpy_args("s", "com.x", "X", audio_rate="64K", audio_buffer_ms=120)
    assert "--audio-bit-rate=64K" in a and "--audio-buffer=120" in a
    a = sessions.scrcpy_args("s", "com.x", "X", audio=False)
    assert "--no-audio" in a and not [x for x in a if x.startswith("--audio-")]


def test_phone_wifi_address():
    out = """30: wlan0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc mq state UP group default qlen 3000
    inet 192.168.0.181/24 brd 192.168.0.255 scope global wlan0
       valid_lft forever preferred_lft forever"""
    assert sessions.parse_wlan_ip(out) == "192.168.0.181"
    assert sessions.parse_wlan_ip('Device "wlan0" does not exist.') is None


def test_fit_is_remembered_per_app(tmp_path):
    path = str(tmp_path / "kite" / "phone-fit")
    assert sessions.kept_phone_size(path) == set()                 # every app follows its window
    sessions.keep_phone_size("com.zhiliaoapp.musically", True, path)
    sessions.keep_phone_size("com.instagram.android", True, path)
    assert sessions.kept_phone_size(path) == {"com.zhiliaoapp.musically", "com.instagram.android"}
    sessions.keep_phone_size("com.instagram.android", False, path)
    assert open(path).read() == "com.zhiliaoapp.musically\n"        # one a line: kite-decor reads it
    with open(path, "a") as f:
        f.write("not a package!\n")
    assert sessions.kept_phone_size(path) == {"com.zhiliaoapp.musically"}


def test_encoder_settings_for_a_steady_stream():
    a = sessions.scrcpy_args("s", "com.x", "X", size="512x968/200")
    assert "--video-codec-options=priority:int=0,i-frame-interval:int=60,latency:int=1" in a
    b = sessions.scrcpy_args("s", "com.x", "X", size="512x968/200", encoder_options=False)
    assert not any(x.startswith("--video-codec-options") for x in b)


def test_close_task_command():
    cmd = sessions.close_task_command("com.twitter.android")
    assert "am stack remove" in cmd and "com\\.twitter\\.android[ }]" in cmd
    assert "*' com.twitter.android/'*) exit 0" in cmd        # in use on the phone's own screen: left alone


def test_mirror_and_wallpaper_words():
    a = sessions.mirror_args("s", "Iwan's Sense 10", window=(432, 968), codec="h265", fps=30, rate="4M",
                             buffer_ms=40, audio_rate="128K", audio_buffer_ms=50)
    assert "--max-size=968" in a and "--no-audio" in a and "--video-codec=h265" in a
    assert not any(x.startswith(("--new-display", "--start-app", "--flex-display")) for x in a)
    assert "--turn-screen-off" in sessions.mirror_args("s", "P", screen_off=True)
    assert companion.mirror_args(True)[-2:] == ["on", "true"] and companion.mirror_args(False)[-1] == "false"
    assert companion.wallpaper_grant_args() == ["appops", "set", "org.kiteos.phone.companion",
                                                "MANAGE_EXTERNAL_STORAGE", "allow"]
    assert companion.good_jpeg(b"\xff\xd8\xffx") and not companion.good_jpeg(b"\x89PNG")


# The Sense 10 (Android 17), TikTok on a protected video in its window (display 65)
PROTECTED = """      2: name=a27a87b com.ss.android.ugc.trill/com.ss.android.ugc.aweme.splash.SplashActivity, id=28179, displayId=65, inputConfig=DROP_INPUT | SENSITIVE_FOR_PRIVACY, alpha=1, frame=[0,0][488,968], globalScale=1, applicationInfo.name=ActivityRecord{127938366 u0 com.ss.android.ugc.trill/com.ss.android.ugc.aweme.splash.SplashActivity t751}, applicationInfo.token=0xb4000077d734c7f0, touchableRegion=[0,0][488,968], ownerPid=15205, ownerUid=10386, dispatchingTimeout=5000ms, token=0xb400007747579850, touchOcclusionMode=BLOCK_UNTRUSTED, canOccludePresentation
      6: name=Background for abadf66 SurfaceView[com.ss.android.ugc.trill/com.ss.android.ugc.aweme.splash.SplashActivity]#28189, id=28189, displayId=65, inputConfig=NO_INPUT_CHANNEL | NOT_VISIBLE | DROP_INPUT | SENSITIVE_FOR_PRIVACY, alpha=1"""


def test_protected_video_seen_and_left():
    assert sessions.app_windows(PROTECTED, "com.ss.android.ugc.trill") == [
        {"display": 65, "task": 751, "sensitive": True, "drop": True}]
    on_phone = PROTECTED.replace("displayId=65, inputConfig=DROP_INPUT | SENSITIVE_FOR_PRIVACY",
                                 "displayId=0, inputConfig=SENSITIVE_FOR_PRIVACY")
    assert sessions.app_windows(on_phone, "com.ss.android.ugc.trill")[0] == \
        {"display": 0, "task": 751, "sensitive": True, "drop": False}
    normal = PROTECTED.replace("inputConfig=DROP_INPUT | SENSITIVE_FOR_PRIVACY", "inputConfig=0x0")
    assert not sessions.app_windows(normal, "com.ss.android.ugc.trill")[0]["sensitive"]
    assert sessions.app_windows(PROTECTED, "com.other") == []
    dropped = ("W/InputDispatcher( 2666): Dropping MOTION event targeting f9af83d com.ss.android.ugc.trill/"
               "com.ss.android.ugc.aweme.splash.SplashActivity as requested by the input configuration "
               "{DROP_INPUT | SENSITIVE_FOR_PRIVACY}")
    assert sessions.dropped_package(dropped) == "com.ss.android.ugc.trill"
    assert sessions.dropped_package("W/InputDispatcher( 2666): channel is unrecoverably broken") is None


def test_frame_rate_read_from_scrcpy():
    assert sessions.fps_of("INFO: 30 fps") == 30
    assert sessions.fps_of("INFO: 58 fps (+2 frames skipped)") == 58
    assert sessions.fps_of("INFO: Renderer: opengl") is None and sessions.fps_of(None) is None
    assert "--print-fps" in sessions.scrcpy_args("s", "com.x", "X") and "--print-fps" in sessions.mirror_args("s", "P")


def test_scrcpy_lines_come_as_they_are_written():
    assert sessions.line_buffered(["scrcpy", "-x"], lambda n: "/usr/bin/stdbuf") == ["/usr/bin/stdbuf", "-oL", "scrcpy", "-x"]
    assert sessions.line_buffered(["scrcpy"], lambda n: None) == ["scrcpy"]


def test_front_page_can_restart_the_phone_link():
    """Restart the phone link (owner, 2026-12-10; moved from Phone settings to
    the front page above Phone settings, 2026-12-15): the agent's user
    service, run off the main loop, the button busy until it is back."""
    with open(os.path.join(PHONE, "kite-phone"), encoding="utf-8") as f:
        app = f.read()
    assert 'RESTART_COMMAND = ["systemctl", "--user", "restart", "kite-phoned.service"]' in app
    front = app[app.index("def build_main") if "def build_main" in app else 0:app.index("def build_settings")]
    assert 'pill_button("Restart the phone link"' in front and "foot.pack_start(self.restart_button" in front
    assert "control=self.restart_button" not in app      # no longer a Phone settings row
    body = app[app.index("def on_restart_link"):app.index("def show_state_line")]
    assert "Gio.Subprocess.new(RESTART_COMMAND" in body and "wait_check_async" in body
    assert 'restart_label.set_text("Restarting the phone link…")' in body and "set_sensitive(False)" in body
    assert "subprocess.run" not in body          # never blocks the window
    # the unit it restarts is the one the package ships
    unit = os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "systemd", "user", "kite-phoned.service")
    assert os.path.isfile(unit)


def test_own_window_only_where_it_works(monkeypatch):
    calls = []

    class Done:
        def __init__(self, code):
            self.returncode = code

    def run(argv, **kw):
        calls.append(argv[1:])
        return Done(0 if argv[-1] == "h265" else 1)

    monkeypatch.setattr(sessions.os, "access", lambda path, mode: True)
    assert sessions.own_window_works("h265", env={}, run=run)
    assert not sessions.own_window_works("h264", env={}, run=run)
    assert calls == [["--check", "h265"], ["--check", "h264"]]
    # KITE_PHONE_WINDOW=scrcpy keeps scrcpy, without asking
    assert not sessions.own_window_works("h265", env={"KITE_PHONE_WINDOW": "scrcpy"}, run=run)
    assert len(calls) == 2


def test_own_window_draws_at_80_per_cent():
    # the own window: 80 % of the screen's pixels a point, never under one
    assert sessions.own_draw_scale(1.25) == 1.0      # the Fujitsu: one pixel a point
    assert sessions.own_draw_scale(1.0) == 1.0       # the Chromebook: as it was
    assert abs(sessions.own_draw_scale(2.0) - 1.6) < 1e-9
    # the window's size in points stays: the display is 80 % in pixels and dpi
    assert sessions.follow_display(1.0, 864, (411, 914)) == "408x776/160"


def test_picture_quality_per_window():
    # the title bar's quality menu (owner, 2026-12-12): the phone draws at a
    # share of the screen's pixels, the window keeps its size in points
    assert sessions.QUALITY_STEPS == (100, 90, 80, 70, 60, 50)
    # 80 % when the window opens, unless that is under one pixel a point
    assert sessions.default_quality(1.25) == 80        # the Fujitsu: as before (1.0)
    assert sessions.default_quality(1.0) == 100        # the Chromebook: as before (1.0)
    assert sessions.default_quality(1.2) == 90         # the next step that keeps one pixel a point
    assert sessions.default_quality(2.0) == 80
    # a step chosen by hand goes under one pixel a point, never under half
    assert sessions.own_draw_scale(1.25, 60) == 0.75
    assert sessions.own_draw_scale(1.0, 50) == 0.5
    assert sessions.own_draw_scale(1.0, 10) == sessions.MIN_DRAW == 0.5
    assert sessions.own_draw_scale(1.25, 100) == 1.25
    # the same layout in dp, fewer pixels: 60 % of 1.25 draws 0.75 a point
    assert sessions.follow_display(0.75, None, (411, 914)) == "312x688/120"
    # the window's answer from its menu
    assert sessions.quality_of("QUALITY: 60") == 60
    assert sessions.quality_of("QUALITY: 65") is None          # not a step
    assert sessions.quality_of("INFO: 30 fps") is None and sessions.quality_of(None) is None


def test_maximum_frame_rate_setting(tmp_path, monkeypatch):
    # Settings' "Maximum frame rate" (owner, 2026-12-16)
    clean = {"rtt": 3.0, "jitter": 1.0, "loss": 0.0}

    def fps(mode, how, most, link=390):
        return sessions.stream_profile(mode, how, link, clean, max_fps=most)[0]
    for mode in ("ac", "full", "balanced"):
        assert (fps(mode, "wifi", 0), fps(mode, "cable", 0)) == (30, 60)           # automatic: as before
        assert [fps(mode, "wifi", m) for m in (60, 45, 15)] == [60, 45, 15]        # up as well as down
        assert [fps(mode, "cable", m) for m in (60, 30, 15)] == [60, 30, 15]
    # owner, the same day: "battery saver, poor link and wifi fps only apply when I choose automatic"
    assert [fps("saving", how, 0) for how in ("wifi", "cable")] == [30, 30] and fps("ac", "wifi", 0, link=11) == 20
    assert [fps("saving", how, 60) for how in ("wifi", "cable")] == [60, 60] and fps("ac", "wifi", 60, link=11) == 60
    assert fps("saving", "wifi", 45, link=11) == 45 and fps("saving", "cable", 15) == 15
    assert sessions.stream_profile("saving", "wifi", 390, clean, max_fps=60)[1] == "2M"    # its bit rate stays
    # the rest of the profile is the connection's
    assert sessions.stream_profile("ac", "wifi", 390, clean, max_fps=60)[1:] == \
        sessions.stream_profile("ac", "wifi", 390, clean)[1:]
    assert "--max-fps=45" in sessions.scrcpy_args("s", "com.x", "X", "ac", fps=45)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert sessions.save_settings({"max_fps": 45})["max_fps"] == 45
    assert sessions.save_settings({"max_fps": 50})["max_fps"] == 45                 # not a step: kept as it was
    assert sessions.save_settings({"quality": 70})["max_fps"] == 45
    (tmp_path / "kite" / "phone.json").write_text('{"max_fps": 1000}')
    assert sessions.load_settings()["max_fps"] == 0


def test_default_picture_quality_setting(tmp_path, monkeypatch):
    # Settings' "Picture quality" (owner, 2026-12-15): every window opens at
    # the step chosen; 0 is Automatic, as before
    assert sessions.default_quality(1.25, 60) == 60 and sessions.default_quality(1.0, 50) == 50
    assert sessions.default_quality(1.25, 0) == 80 and sessions.default_quality(1.0, 0) == 100
    assert sessions.default_quality(1.25, 65) == 80                 # not a step: automatic
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert sessions.save_settings({"quality": 70})["quality"] == 70
    assert sessions.load_settings()["quality"] == 70
    assert sessions.save_settings({"quality": 65})["quality"] == 70     # not a step: kept as it was
    assert sessions.save_settings({"quality": True})["quality"] == 70
    (tmp_path / "kite" / "phone.json").write_text('{"quality": 55}')
    assert sessions.load_settings()["quality"] == 0
    (tmp_path / "kite" / "phone.json").write_text('{"quality": true}')
    assert sessions.load_settings()["quality"] == 0


def test_launch_splash_has_no_title_bar_line():
    # owner, 2026-12-15: a 1 px white line above the splash's icon was its
    # empty title bar, shown and drawn by the theme; it stays hidden now
    with open(os.path.join(PHONE, "kite-phone-splash")) as f:
        source = f.read()
    init = source[source.index("class Splash"):source.index("    def tick")]
    assert "bar.set_no_show_all(True)" in init and "self.set_titlebar(bar)" in init
    css = source[source.index('CSS = b"""'):source.index('"""', source.index('CSS = b"""') + 10)]
    assert "window.kite-phone-splash .titlebar" in css and "min-height: 0" in css


def test_messages_are_put_where_they_show():
    """The boxes for them show themselves on "add", which Gtk.Box.pack_start() does not emit: from
    12 to 25 December 2026 no message of the Phone app was ever seen."""
    app = open(os.path.join(PHONE, "kite-phone"), encoding="utf-8").read()
    assert 'box.connect("add", lambda b, _child: b.show())' in app
    assert "self.msg_box.add(b)" in app and "self.other_box.add(b)" in app
    assert "msg_box.pack_start" not in app and "other_box.pack_start" not in app
