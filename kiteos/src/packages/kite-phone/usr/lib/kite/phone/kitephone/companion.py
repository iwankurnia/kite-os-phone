"""The KiteOS companion app on the phone (repo iwankurnia/kite-phone-companion).

Android only tells adb the package names and labels of apps; the icons need
an app on the phone. The companion has no internet permission and nothing
running when it is not in use. Only adb's shell may use it (it asks for
android.permission.DUMP, which ordinary apps cannot hold). It has a content
provider with two files:

  content://org.kiteos.phone.companion/catalog    JSON: {"version": 1, "apps":
        [{"package", "label", "system", "icon_hash"}]}
  content://org.kiteos.phone.companion/icon/<package>   128 px PNG

`adb exec-out content read --uri ...` copies them out. Without the companion
the app list comes from `scrcpy --list-apps` and every app gets the
generic phone icon.

Since version 2 it also has the keep-awake screen (AwakeActivity): a black
screen over the lock screen that keeps the phone from sleeping while its
apps are open here (a sleeping phone switches every display off and the
windows go black). See awake_args.
"""
import json
import os
import re
import shlex

PACKAGE = "org.kiteos.phone.companion"
AUTHORITY = PACKAGE
CATALOG_URI = "content://%s/catalog" % AUTHORITY
# companion 5+: {"auto_connect": true|false}, whether the KiteOS tile is on
STATE_URI = "content://%s/state" % AUTHORITY
APK = os.environ.get("KITE_PHONE_COMPANION", "/usr/lib/kite/phone/tools/kite-phone-companion.apk")
MIN_VERSION = 44      # 44 (1.0.44): notifications already in the tray sent as "earlier" when the computer connects; 43 (1.0.43): double tap to wake while dark (ScreenBridge.Taps); 42 (1.0.42): app displays kept from timing out (ScreenBridge); 41 (1.0.41): managed sleep (ScreenBridge, managed_sleep, dark); 40 (1.0.40): low-latency Wi-Fi only over Wi-Fi (wifi_link), one lock; 39 (1.0.39): the real media volume, full while streaming; 38 (1.0.38): the full-volume hold always released; 37 (1.0.37): MEDIA, the media volume in hello and media events; 36 (1.0.36): media volume full while windows are open; 35 (1.0.35): no app-window detection, keys untouched; 31 (1.0.31): also looks every 2 s while streaming (X); 30 (1.0.30): looks again for videos (Shorts); 29 (1.0.29): what the apps shown here are doing (window keys); 28 (1.0.28): a computer's USB-C cable that charges fast is a computer's; 27 (1.0.27):
                      # notifications, clipboard, ringer, photos, packages; 26: the wallpaper,
                      # MIRROR; 25: the KiteOS lock, icon bundles, debugging on demand
# Auto-connect (companion 4+, the "KiteOS" Quick Settings tile): the companion
# switches Wireless debugging on whenever the phone joins Wi-Fi. That needs
# WRITE_SECURE_SETTINGS, which no app can ask for; the computer grants it
# over adb once the phone is paired. The companion writes no other setting.
GRANT = "android.permission.WRITE_SECURE_SETTINGS"


def read_state(data):
    """The state file -> {"auto_connect", "lock", "usb_on_demand"}, all
    False for anything unexpected (an older companion has no state, no lock,
    or switches no USB debugging itself: 1.0.24 and later do, on with a
    computer's cable and off without)."""
    try:
        state = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError, AttributeError):
        state = None
    if not isinstance(state, dict):
        state = {}
    return {"auto_connect": state.get("auto_connect") is True, "lock": state.get("lock") is True,
            "usb_on_demand": state.get("usb_on_demand") is True}


def parse_state(data):
    """Is auto-connect on (the KiteOS tile)?"""
    return read_state(data)["auto_connect"]


# Companion 9+: its accessibility service (KiteService) knows a computer is
# connected. The computer says so, renewed every LINK_RENEW s and lapsing
# LINK_FOR s after the last word. Before 1.0.41 it kept the phone from
# sleeping and showed the KiteOS lock after a quiet spell; with managed_sleep
# (1.0.41+, this agent always says it) there is no KiteOS lock: ScreenBridge
# runs the phone's sleep instead, and the companion holds the screen on only
# while the bridge has the phone dark.
SETUP_ACTIVITY = PACKAGE + "/.SetupActivity"


def connected_args(seconds, name, streaming=False, vibrate=False, wifi_link=False, dark=False):
    """`adb shell` words: this computer (NAME) is connected for SECONDS;
    STREAMING: it shows the phone's apps now (companion 1.0.36+: media volume
    full meanwhile); WIFI_LINK: over Wi-Fi, not a cable (companion 1.0.40+:
    Wi-Fi power saving off only while streaming over Wi-Fi; over a cable the
    low-latency lock broke the phone's own Wi-Fi, 2026-12-10); VIBRATE: a
    ringing phone vibrates instead while connected and rings again when the
    computer goes (companion 1.0.27+). managed_sleep: no KiteOS lock,
    ScreenBridge runs the phone's sleep instead (companion 1.0.41+; owner,
    2026-12-14); DARK: ScreenBridge has the phone dark now, so the companion
    holds the screen on (Android's timeout would really put it to sleep)."""
    return ["am", "broadcast", "-a", PACKAGE + ".CONNECTED", "-p", PACKAGE,
            "--ei", "for", str(int(seconds)), "--es", "name", shlex.quote(name or "KiteOS"),
            "--ez", "streaming", "true" if streaming else "false",
            "--ez", "wifi_link", "true" if wifi_link else "false",
            "--ez", "vibrate", "true" if vibrate else "false",
            "--ez", "managed_sleep", "true",
            "--ez", "dark", "true" if dark else "false"]


def disconnected_args():
    return ["am", "broadcast", "-a", PACKAGE + ".DISCONNECTED", "-p", PACKAGE]


def setup_args():
    """Open the companion's setup on the phone (after a first pairing)."""
    return ["am", "start", "-n", SETUP_ACTIVITY]


def grant_args():
    """The adb shell command that lets the companion switch Wireless debugging."""
    return ["pm", "grant", PACKAGE, GRANT]


def wallpaper_grant_args():
    """Lets the companion read the wallpaper (Android 14+: only with "all
    files" access, an app op; companion 1.0.26+ asks for nothing else with it)."""
    return ["appops", "set", PACKAGE, "MANAGE_EXTERNAL_STORAGE", "allow"]


WALLPAPER_URI = "content://%s/wallpaper" % AUTHORITY
MAX_WALLPAPER = 2 * 1024 * 1024


def good_jpeg(data):
    return isinstance(data, bytes) and data[:3] == b"\xff\xd8\xff" and len(data) <= MAX_WALLPAPER


def mirror_args(on):
    """Companion 1.0.26+: the computer mirrors the phone's own screen (ON):
    the KiteOS lock closes and stays away; off: it shows again at once. (With
    managed sleep there is no KiteOS lock; ScreenBridge's LIGHT and DARK
    light the phone or put it dark around such moments.)"""
    return ["am", "broadcast", "-a", PACKAGE + ".MIRROR", "-p", PACKAGE,
            "--ez", "on", "true" if on else "false"]
AWAKE_ACTIVITY = PACKAGE + "/.AwakeActivity"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_ICON = 512 * 1024


def awake_args(what, seconds=300):
    """The `adb shell` command for the keep-awake screen: "start" opens it
    (or renews it if open) for `seconds`; "renew" and "stop" are broadcasts,
    so they never open it again once it was closed (Back on the phone, or
    its time ran out). Unknown `what` -> None."""
    if what == "start":
        return ["am", "start", "--display", "0", "-n", AWAKE_ACTIVITY, "--ei", "for", str(int(seconds))]
    if what in ("renew", "stop"):
        return ["am", "broadcast", "-a", "%s.%s" % (PACKAGE, what.upper()), "-p", PACKAGE,
                "--ei", "for", str(int(seconds))]
    return None


def icon_uri(package):
    return "content://%s/icon/%s" % (AUTHORITY, package)


ICONS_AT_ONCE = 40      # icons in one read (companion 1.0.23 and later); the companion takes up to 60


def icons_uri(packages):
    """Several icons in one read: a round trip each took minutes over Wi-Fi."""
    return "content://%s/icons/%s" % (AUTHORITY, "+".join(packages))


def parse_icon_bundle(data):
    """The icons read's bytes -> {package: png}: for each, the name's length
    (4 bytes, big-endian), the name, the PNG's length, the PNG. Whatever is
    not that (an older companion's error text, a cut-off read) ends it."""
    out = {}
    if not isinstance(data, bytes):
        return out
    i = 0
    while i + 4 <= len(data):
        n = int.from_bytes(data[i:i + 4], "big")
        if not 0 < n <= 255 or i + 4 + n + 4 > len(data):
            break
        try:
            name = data[i + 4:i + 4 + n].decode("ascii")
        except UnicodeDecodeError:
            break
        i += 4 + n
        size = int.from_bytes(data[i:i + 4], "big")
        if size > MAX_ICON or i + 4 + size > len(data):
            break
        png = data[i + 4:i + 4 + size]
        i += 4 + size
        if good_png(png):
            out[name] = png
    return out


def parse_version(text):
    """`pm list packages --show-versioncode PACKAGE` -> versionCode or 0."""
    for line in text.splitlines():
        m = re.match(r"^package:(\S+)\s+versionCode:(\d+)", line.strip())
        if m and m.group(1) == PACKAGE:
            return int(m.group(2))
    return 0


def parse_catalog(data):
    """The catalog's bytes -> [{package, label, system, icon_hash}] or None
    when it is not the companion's JSON (an old companion, an error text)."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("apps"), list):
        return None
    out = []
    for a in doc["apps"]:
        if isinstance(a, dict) and isinstance(a.get("package"), str):
            out.append({"package": a["package"], "label": str(a.get("label") or ""),
                        "system": bool(a.get("system")), "icon_hash": str(a.get("icon_hash") or "")})
    return out


def good_png(data):
    return isinstance(data, bytes) and data.startswith(PNG_MAGIC) and len(data) <= MAX_ICON


# ---------------------------------------------------------- companion 1.0.27
# What the computer asks between the connection's signals: explicit
# broadcasts to CommandReceiver, which only adb's shell may send (DUMP).
COMMANDS = PACKAGE + "/.CommandReceiver"
LISTENER = PACKAGE + "/" + PACKAGE + ".PhoneNotifications"
RINGER_MODES = ("normal", "vibrate", "silent")


def command_args(action, strings=(), ints=()):
    """`adb shell` words for one command (ACTION: DISMISS, PRESS),
    its string and integer extras as (name, value) pairs. Values are quoted
    for the phone's shell (a notification's key has | in it)."""
    args = ["am", "broadcast", "-n", COMMANDS, "-a", "%s.%s" % (PACKAGE, action)]
    for name, value in strings:
        args += ["--es", name, shlex.quote(str(value))]
    for name, value in ints:
        args += ["--ei", name, str(int(value))]
    return args


def ringer_args(mode):
    """Ring, vibrate or silent, set by the phone's shell (owner, 2026-12-08:
    silent is a plain mute). An app's silent (the companion's
    AudioManager) turns Do Not Disturb on instead; the shell's does not
    (checked on the Infinix: zen_mode 0, mode_ringer 0)."""
    if mode not in RINGER_MODES:
        raise ValueError(mode)
    return ["cmd", "audio", "set-ringer-mode", mode.upper()]


def volume_args(level):
    """The media volume from the Phone app's slider (owner, 2026-12-10); while
    phone windows hold it at full, the companion keeps it for afterwards."""
    return command_args("MEDIA", ints=[("level", max(0, int(level)))])


def dismiss_args(key):
    return command_args("DISMISS", strings=[("key", key)])


def press_args(key, index):
    return command_args("PRESS", strings=[("key", key)], ints=[("index", index)])


def listener_args(allow):
    """Let the companion see the phone's notifications (or no longer)."""
    return ["cmd", "notification", "allow_listener" if allow else "disallow_listener", LISTENER]


def usage_grant_args():
    """The sizes of apps' data for the app manager (usage access, an app op)."""
    return ["appops", "set", PACKAGE, "GET_USAGE_STATS", "allow"]


EVENTS_URI = "content://%s/events" % AUTHORITY
PACKAGES_URI = "content://%s/packages" % AUTHORITY


def media_uri(offset, count):
    return "content://%s/media/%d/%d" % (AUTHORITY, int(offset), int(count))


THUMBS_AT_ONCE = 40     # thumbnails in one read; the companion takes up to 60


def thumb_name(item):
    """A photo or video of media_uri's list -> its name in a thumbs read."""
    return ("v" if item.get("kind") == "video" else "i") + str(int(item["id"]))


def thumbs_uri(names):
    return "content://%s/thumbs/%s" % (AUTHORITY, "+".join(names))


# The clipboard bridge: run as adb's shell from the companion's own APK (only
# the app in front, or the shell, may read Android's clipboard).
CLIP_COMMAND = ("CLASSPATH=$(pm path %s | sed -n 's/^package://p' | head -n 1) "
                "exec app_process / %s.ClipBridge" % (PACKAGE, PACKAGE))
MAX_CLIP = 256 * 1024


# Managed sleep (companion 1.0.41+; owner, 2026-12-14): ScreenBridge, run as
# adb's shell from the companion's APK for as long as the phone is linked. It
# turns every sleep Android would take (its screen timeout, the power button)
# into a locked phone that stays awake with its panel off, so the windows here
# keep working (a sleeping phone switches every display off). One line each
# way: the computer says DARK (lock it and switch the panel off now), LIGHT
# (the panel on again) or END (the computer lets go: a dark phone sleeps for
# real, then the bridge ends); the bridge says READY, DARK, LIGHT or
# ERROR <what>.
SCREEN_COMMAND = ("CLASSPATH=$(pm path %s | sed -n 's/^package://p' | head -n 1) "
                  "exec app_process / %s.ScreenBridge" % (PACKAGE, PACKAGE))
SCREEN_DARK = "DARK\n"
SCREEN_LIGHT = "LIGHT\n"
SCREEN_END = "END\n"


def parse_screen_line(line):
    """A line from ScreenBridge -> ("ready", None), ("dark", None),
    ("light", None), ("error", what) or None for anything else (its DEBUG
    lines, say)."""
    line = (line or "").strip()
    if line in ("READY", "DARK", "LIGHT"):
        return (line.lower(), None)
    if line.startswith("ERROR"):
        return ("error", line[5:].strip())
    return None


def clip_line(text):
    """Text for the phone's clipboard -> the bridge's input line, or None
    when it is empty or too long."""
    import base64
    if not text or len(text) > MAX_CLIP:
        return None
    return "S " + base64.b64encode(text.encode("utf-8")).decode("ascii") + "\n"


def parse_clip_line(line):
    """A line from the bridge -> ("clip", text), ("ready", None),
    ("error", what) or None."""
    import base64
    import binascii
    line = (line or "").strip()
    if line == "READY":
        return ("ready", None)
    if line.startswith("ERROR"):
        return ("error", line[5:].strip())
    if line.startswith("C "):
        try:
            text = base64.b64decode(line[2:], validate=True).decode("utf-8")
        except (binascii.Error, ValueError, UnicodeDecodeError):
            return None
        return ("clip", text[:MAX_CLIP]) if text else None
    return None


def _int(v):
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_event(line):
    """One line of the events stream -> a dict with "type" ("hello", "posted",
    "removed", "ringer", "media"), or None for anything else (an older
    companion's "apps" too). hello and ringer carry "ringer" (normal, vibrate,
    silent or None); hello and media carry "volume" and "volume_max" (the
    media volume as chosen, 0..max, or None; companion 1.0.37). A posted notification has key,
    package, app, title, text, when (the phone's time, ms), actions
    [{index, title}], earlier (True: it was already in the phone's tray when
    the stream opened; companion 1.0.44) and maybe a picture (PNG in base64)."""
    try:
        doc = json.loads(line)
    except (ValueError, TypeError):
        return None
    if not isinstance(doc, dict) or doc.get("type") not in ("hello", "posted", "removed", "ringer", "media"):
        return None
    if doc["type"] == "media":
        return {"type": "media", "ringer": None, "volume": _int(doc.get("level")), "volume_max": _int(doc.get("max"))}
    if doc["type"] in ("hello", "ringer"):
        # the ringer as it is when the stream opens, and each time it changes
        mode = doc.get("ringer" if doc["type"] == "hello" else "mode")
        out = {"type": doc["type"], "ringer": mode if mode in RINGER_MODES else None}
        if doc["type"] == "hello":
            out["volume"] = _int(doc.get("media"))
            out["volume_max"] = _int(doc.get("mediaMax"))
        return out
    if not isinstance(doc.get("key"), str) or not doc["key"]:
        return None
    if doc["type"] == "removed":
        return {"type": "removed", "key": doc["key"]}
    actions = []
    for a in doc.get("actions") or []:
        if isinstance(a, dict) and isinstance(a.get("index"), int) and str(a.get("title") or "").strip():
            actions.append({"index": a["index"], "title": str(a["title"]).strip()[:40]})
    return {"type": "posted", "key": doc["key"], "package": str(doc.get("package") or ""),
            "app": str(doc.get("app") or doc.get("package") or "Phone"),
            "title": str(doc.get("title") or ""), "text": str(doc.get("text") or ""),
            "when": doc.get("when") if isinstance(doc.get("when"), int) else 0,
            "actions": actions[:3], "picture": doc.get("picture") if isinstance(doc.get("picture"), str) else None,
            "earlier": doc.get("earlier") is True}


JPEG_MAGIC = b"\xff\xd8\xff"
MAX_THUMB = 512 * 1024


PACKAGE_RE = re.compile(r"[A-Za-z0-9_.]{1,200}")


def parse_frames(data, good, max_size):
    """A bundle read (icons, thumbs): for each item, its name's length (4
    bytes, big-endian), the name, the data's length, the data -> {name:
    data}, keeping only what GOOD accepts. Whatever is not that (an error
    text, a cut-off read) ends it."""
    out = {}
    if not isinstance(data, bytes):
        return out
    i = 0
    while i + 4 <= len(data):
        n = int.from_bytes(data[i:i + 4], "big")
        if not 0 < n <= 255 or i + 4 + n + 4 > len(data):
            break
        try:
            name = data[i + 4:i + 4 + n].decode("ascii")
        except UnicodeDecodeError:
            break
        i += 4 + n
        size = int.from_bytes(data[i:i + 4], "big")
        if size > max_size or i + 4 + size > len(data):
            break
        blob = data[i + 4:i + 4 + size]
        i += 4 + size
        if good(blob):
            out[name] = blob
    return out


def parse_thumbs(data):
    return parse_frames(data, lambda b: b[:3] == JPEG_MAGIC, MAX_THUMB)


def parse_media(data):
    """The media read -> {"total", "offset", "items": [{id, kind, name, mime,
    size, taken, width, height, duration, path, album}]} or None."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        return None
    items = []
    for it in doc["items"]:
        if not isinstance(it, dict) or not isinstance(it.get("id"), int) or not isinstance(it.get("path"), str):
            continue
        if not it["path"].startswith("/") or "/../" in it["path"]:
            continue
        items.append({"id": it["id"], "kind": "video" if it.get("kind") == "video" else "photo",
                      "name": os.path.basename(str(it.get("name") or it["path"])) or "file",
                      "mime": str(it.get("mime") or ""), "size": int(it.get("size") or 0),
                      "taken": int(it.get("taken") or 0), "width": int(it.get("width") or 0),
                      "height": int(it.get("height") or 0), "duration": int(it.get("duration") or 0),
                      "path": it["path"], "album": str(it.get("album") or "")})
    return {"total": int(doc.get("total") or 0), "offset": int(doc.get("offset") or 0), "items": items}


def parse_packages(data):
    """The packages read -> [{package, label, version, code, system,
    updated_system, enabled, launchable, installed, updated, apk, parts,
    icon_hash, app_bytes, data_bytes, cache_bytes (None without usage
    access)}] or None."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except (ValueError, UnicodeDecodeError, AttributeError):
        return None
    if not isinstance(doc, dict) or not isinstance(doc.get("apps"), list):
        return None
    out = []
    for a in doc["apps"]:
        if not isinstance(a, dict) or not isinstance(a.get("package"), str):
            continue
        if not re.match(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$", a["package"]):
            continue

        def num(k):
            v = a.get(k)
            return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        out.append({"package": a["package"], "label": str(a.get("label") or a["package"]),
                    "version": str(a.get("version") or ""), "code": num("code") or 0,
                    "system": bool(a.get("system")), "updated_system": bool(a.get("updated_system")),
                    "enabled": a.get("enabled") is not False, "launchable": bool(a.get("launchable")),
                    "installed": num("installed") or 0, "updated": num("updated") or 0,
                    "apk": num("apk") or 0, "parts": num("parts") or 1,
                    "icon_hash": str(a.get("icon_hash") or ""),
                    "app_bytes": num("app_bytes"), "data_bytes": num("data_bytes"),
                    "cache_bytes": num("cache_bytes")})
    return out
