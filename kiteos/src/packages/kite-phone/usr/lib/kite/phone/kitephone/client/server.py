"""scrcpy-server's command line, as scrcpy 5.0.1's client builds it
(app/src/server.c execute_server) and the server reads it (Options.java):
only values that differ from the server's defaults are passed. Also the
adb steps around it, in the order StreamSession.swift runs them, the
control messages sent once the picture is flowing, and the agent's retry
rule for a stream that ended.

Follows kite-phone-mac's ServerArguments.swift (and the pure parts of
StreamSession.swift and AgentSessions.swift onStreamEnd).

What KiteOS's agent asks scrcpy for (sessions.scrcpy_args / mirror_args)
becomes:
  --new-display=WxH/dpi       new_display=WxH/dpi (apps; none for the
                              phone's own screen)
  --flex-display              flex_display=true (follow the window)
  --max-size=N                max_size=N
  --no-vd-system-decorations  vd_system_decorations=false (apps)
  --display-ime-policy=hide   display_ime_policy=hide (apps)
  --max-fps, --video-codec, --video-bit-rate, --video-codec-options
                              max_fps, video_codec, video_bit_rate,
                              video_codec_options
  --no-audio                  audio=false (the phone's sound is its own
                              headless scrcpy)
  --start-app=[+]pkg          a START_APP control message after connecting
  --turn-screen-off           SET_DISPLAY_POWER(off) after connecting
  (no clipboard sync)         clipboard_autosync=false (the companion
                              carries the clipboard)
  --window-title, --video-buffer, --keyboard=sdk, --prefer-text,
  --raw-key-events, --print-fps   the client's own (ClientOptions)
"""
import random
import re
import shlex
from dataclasses import dataclass, field
from typing import Optional

from .. import registry, sessions
from . import control
from .android import MODE_MIXED, MODE_RAW, MODE_TEXT

SERVER_VERSION = "5.0.1"
SERVER_CLASS = "com.genymobile.scrcpy.Server"
SOCKET_PREFIX = "scrcpy_"               # SC_SOCKET_NAME_PREFIX
CONTROL_QUEUE_LIMIT = 60                # controller.c: droppable messages waiting at most
WATCHDOG_DELAY = 1.0                    # server.c: the server's time to end after the sockets close


@dataclass
class StreamRequest:
    """One window's stream (kite-phone-mac's StreamRequest, the parts the
    protocol needs)."""
    serial: str
    # None for the phone's own screen: display 0, no new display, no app
    package: Optional[str] = None
    # "[+]package" ("+": force-stop it first, used on a retry); None: none
    start_app: Optional[str] = None
    # the new virtual display in phone pixels and its dpi (apps only)
    display_width: int = 0
    display_height: int = 0
    display_dpi: int = 0
    # follow mode (--flex-display): the display follows the window's size
    flex: bool = False
    # --max-size (phone-size mode and the phone's own screen), 0: none
    max_size: int = 0
    max_fps: int = 0
    video_codec: str = "h264"           # h264 | h265
    video_bit_rate: int = 0             # bits per second, 0: the server's 8 Mbit/s
    codec_options: str = ""             # --video-codec-options, "": none
    server_version: str = SERVER_VERSION
    turn_screen_off: bool = False
    # --display-id: an existing display shown (a phone window's virtual
    # display, for comparing clients side by side); None: the phone's own
    display_id: Optional[int] = None


@dataclass
class ClientOptions:
    """The scrcpy options that are the client's own, not the server's."""
    window_title: str = ""
    video_buffer_ms: int = 0
    keyboard: str = "sdk"
    prefer_text: bool = False
    raw_key_events: bool = False
    print_fps: bool = False
    # every option request_from_scrcpy_args() did not know, as given
    ignored: list = field(default_factory=list)

    @property
    def key_mode(self):
        """android.MODE_*: how typing travels."""
        if self.prefer_text:
            return MODE_TEXT
        if self.raw_key_events:
            return MODE_RAW
        return MODE_MIXED


class BuildError(ValueError):
    """A request scrcpy would refuse."""


# ------------------------------------------------------------- names --
def hex8(scid):
    """"%08x" """
    return "%08x" % scid


def random_scid():
    """A random 31-bit session id (scrcpy: sc_rand_u32 & 0x7FFFFFFF)."""
    return random.getrandbits(31)


def device_path(scid):
    """SC_DEVICE_SERVER_PATH, one file per session: the server deletes its
    own file as it starts (CleanUp.unlinkSelf), so windows opening together
    (and the phone's sound, whose scrcpy pushes scrcpy-server.jar) must not
    share one."""
    return "/data/local/tmp/kitephone-%s.jar" % hex8(scid)


def socket_name(scid):
    """The abstract socket the server listens on: scrcpy_<8 hex digits>."""
    return SOCKET_PREFIX + hex8(scid)


def valid_package(name):
    """registry.valid_package: what a package name may look like."""
    return registry.valid_package(name)


_BAD = set(" ;'\"*$?&`#\\|<>[]{}()!~\r\n")


def valid_value(s):
    """scrcpy's validate_string: no shell-special characters in a value
    given to the server."""
    return not any(c in _BAD for c in s)


# ------------------------------------------------------------- the server --
def server_options(r, scid):
    """The server's own arguments (after SERVER_CLASS): the version, then
    key=value. BuildError for a request scrcpy would refuse."""
    a = [r.server_version, "scid=" + hex8(scid),
         "log_level=info",              # "New display: ... (id=N)" is an info line
         "audio=false"]
    if r.video_bit_rate > 0:
        a.append("video_bit_rate=%d" % r.video_bit_rate)
    if r.video_codec == "h265":
        a.append("video_codec=h265")
    if r.max_size > 0:
        a.append("max_size=%d" % r.max_size)
    if r.max_fps > 0:
        a.append("max_fps=%d" % r.max_fps)
    a.append("tunnel_forward=true")
    if r.codec_options:
        if not valid_value(r.codec_options):
            raise BuildError("Invalid server param: [%s]" % r.codec_options)
        a.append("video_codec_options=" + r.codec_options)
    a.append("clipboard_autosync=false")
    if r.package is None and r.display_id:
        a.append("display_id=%d" % r.display_id)
    if r.package is not None:
        # an app on a display of its own
        if r.display_width <= 0 or r.display_height <= 0:
            raise BuildError("Invalid display size: %dx%d" % (r.display_width, r.display_height))
        nd = "%dx%d" % (r.display_width, r.display_height)
        if r.display_dpi > 0:
            nd += "/%d" % r.display_dpi
        a.append("new_display=" + nd)
        if r.flex:
            a.append("flex_display=true")
        a.append("display_ime_policy=hide")
        a.append("vd_system_decorations=false")
    return a


def shell_command(r, scid):
    """adb's arguments that start the server: -s SERIAL shell CLASSPATH=...
    app_process / SERVER_CLASS <options>. adb joins the words after "shell"
    with spaces for the phone's sh, so each is quoted."""
    words = ["CLASSPATH=" + device_path(scid), "app_process", "/", SERVER_CLASS] + server_options(r, scid)
    return ["-s", r.serial, "shell"] + [shlex.quote(w) for w in words]


def push_command(r, scid, server_path):
    """adb push, every time (server.c push_server): the server deletes its
    file as it starts."""
    return ["-s", r.serial, "push", server_path, device_path(scid)]


def forward_command(r, scid, port):
    """sc_adb_tunnel_open (tunnel_forward): the local port to the server's
    abstract socket."""
    return ["-s", r.serial, "forward", "tcp:%d" % port, "localabstract:" + socket_name(scid)]


def forward_remove_command(r, port):
    """The tunnel is not needed once both sockets are connected."""
    return ["-s", r.serial, "forward", "--remove", "tcp:%d" % port]


def start_steps(r, scid, port, server_path):
    """The adb commands that come before the sockets, in order:
    [("push", args), ("forward", args), ("shell", args)]. The push and the
    forward are waited for (each must succeed); the shell is the server and
    runs for as long as the stream does. Then: protocol.connect_video(port),
    protocol.connect_control(port), forward_remove_command(),
    protocol.read_video_start(), after_connect_messages(), and the packets.
    BuildError before anything runs when the request is refused."""
    return [("push", push_command(r, scid, server_path)),
            ("forward", forward_command(r, scid, port)),
            ("shell", shell_command(r, scid))]


# Back at an app's first screen (owner, 2026-12-15: "dont let the app back
# to blank screen"): Android closes the app, or puts its task behind, and
# the app's own display is left empty. A moment after Back the window asks
# the phone once whether the app still shows there (APP_SHOWN_COMMAND, its
# displays and their tasks), and if not starts it again (start_again_message):
# its task comes back, or the app opens at its first screen.
NEW_DISPLAY_RE = re.compile(r"New display: .*\(id=(\d+)\)")
APP_SHOWN_COMMAND = "dumpsys activity activities | grep -E '^Display #|\\* Task\\{'"
BACK_CHECK_MS = 700


def display_id_of(line):
    """The server's "New display: 1080x2400/420 (id=62)" -> 62, else None."""
    m = NEW_DISPLAY_RE.search(line or "")
    return int(m.group(1)) if m else None


def app_shown(text, display_id, package):
    """In `dumpsys activity activities` (or APP_SHOWN_COMMAND's lines): does
    PACKAGE have a visible task on DISPLAY_ID? False when that display lists
    none (the app closed) or only hidden ones (its task put behind)."""
    mine, tag = False, "Display #%d " % display_id
    for line in (text or "").splitlines():
        if line.startswith("Display #"):
            mine = line.startswith(tag)
        elif mine and "* Task{" in line and "visible=true" in line.split("visibleRequested")[0]:
            if (":%s " % package) in line or ("=%s/" % package) in line or (":%s}" % package) in line:
                return True
    return False


def shown_command(r):
    """adb arguments for APP_SHOWN_COMMAND on R's phone."""
    return ["-s", r.serial, "shell", APP_SHOWN_COMMAND]


def start_again_message(r):
    """START_APP for R's app as it is (never "+", which would stop it first)."""
    return control.start_app(r.package) if r.package else None


def start_app_message(r):
    """The control message that starts the app, or None (the phone's own
    screen). BuildError for a package name that is not one."""
    if r.package is None or not r.start_app:
        return None
    name = r.start_app[1:] if r.start_app.startswith("+") else r.start_app
    if not valid_package(name):
        raise BuildError("Invalid package: %s" % name)
    return control.start_app(r.start_app)


def after_connect_messages(r):
    """scrcpy.c: once the video has started, the screen off, then the app
    started (in this order)."""
    out = []
    if r.turn_screen_off:
        out.append(control.set_display_power(False))
    msg = start_app_message(r)
    if msg is not None:
        out.append(msg)
    return out


# ------------------------------------------------------------- scrcpy's options --
def bits_per_second(rate):
    """scrcpy's parse_integer_with_suffix: "4M" -> 4000000, "128K" ->
    128000, "800000" as it is."""
    s = str(rate).strip()
    mul = 1
    if s[-1:] in ("M", "m"):
        mul, s = 1000000, s[:-1]
    elif s[-1:] in ("K", "k"):
        mul, s = 1000, s[:-1]
    if not s.isdigit():
        raise BuildError("Could not parse bit rate: %s" % rate)
    return int(s) * mul


def _number(name, value):
    if not str(value).isdigit():
        raise BuildError("Could not parse %s: %s" % (name, value))
    return int(value)


_NEW_DISPLAY = re.compile(r"^(?:(\d+)x(\d+))?(?:/(\d+))?$")
# options taking a value (also as "--option value"); short forms of scrcpy's
_VALUE = {"--serial", "--new-display", "--max-size", "--start-app", "--window-title", "--max-fps",
          "--video-codec", "--video-buffer", "--video-bit-rate", "--video-codec-options", "--keyboard",
          "--display-ime-policy", "--display-id"}
_SHORT = {"-s": "--serial", "-m": "--max-size", "-b": "--video-bit-rate"}


def request_from_scrcpy_args(argv, server_version=SERVER_VERSION):
    """(StreamRequest, ClientOptions) from the scrcpy options KiteOS's agent
    passes (sessions.scrcpy_args, mirror_args). Options it does not know are
    ignored (listed in ClientOptions.ignored); a known one with a value
    scrcpy would refuse raises BuildError."""
    r = StreamRequest(serial="", server_version=server_version)
    c = ClientOptions()
    new_display = None
    args = list(argv)
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if not arg.startswith("-"):
            continue                    # the program's name, or a stray word
        name, has_value, value = arg.partition("=")
        if name in _SHORT:
            name = _SHORT[name]
        elif not has_value and len(arg) > 2 and arg[:2] in _SHORT:
            name, has_value, value = _SHORT[arg[:2]], "=", arg[2:]     # -sSERIAL
        if name == "--new-display":
            new_display = value if has_value else ""    # optional value: "=" form only
            continue
        if name in _VALUE and not has_value:
            if i >= len(args):
                raise BuildError("%s needs a value" % name)
            value = args[i]
            i += 1
        if name == "--serial":
            r.serial = value
        elif name == "--max-size":
            r.max_size = _number("max size", value)
        elif name == "--flex-display":
            r.flex = True
        elif name == "--start-app":
            r.start_app = value
        elif name == "--max-fps":
            r.max_fps = _number("max fps", value)
        elif name == "--video-codec":
            r.video_codec = value
        elif name == "--video-bit-rate":
            r.video_bit_rate = bits_per_second(value)
        elif name == "--video-codec-options":
            r.codec_options = value
        elif name in ("--turn-screen-off", "-S"):
            r.turn_screen_off = True
        elif name == "--display-id":
            r.display_id = _number("display id", value)
        elif name == "--window-title":
            c.window_title = value
        elif name == "--video-buffer":
            c.video_buffer_ms = _number("video buffer", value)
        elif name == "--keyboard":
            c.keyboard = value
        elif name == "--prefer-text":
            c.prefer_text = True
        elif name == "--raw-key-events":
            c.raw_key_events = True
        elif name == "--print-fps":
            c.print_fps = True
        elif name in ("--no-vd-system-decorations", "--display-ime-policy", "--no-audio",
                      "--no-terminal-title"):
            pass                        # what the server is always given for apps, or nothing to do
        else:
            c.ignored.append(arg)
    if c.prefer_text and c.raw_key_events:
        raise BuildError("--prefer-text is incompatible with --raw-key-events")
    if not r.serial:
        raise BuildError("No --serial")
    if new_display is not None:
        m = _NEW_DISPLAY.match(new_display)
        if not m:
            raise BuildError("Invalid display size: %s" % new_display)
        r.display_width, r.display_height, r.display_dpi = (int(g or 0) for g in m.groups())
        if not r.start_app:
            raise BuildError("--new-display without --start-app")
        r.package = r.start_app[1:] if r.start_app.startswith("+") else r.start_app
    elif r.start_app:
        raise BuildError("--start-app without --new-display")
    return r, c


# ------------------------------------------------------------- retries --
FINISH = "finish"
RETRY_WITHOUT_OPTIONS = "without-options"
RESTART = "restart"


def retry_after_end(elapsed, picture_shown, ok=False, closing=False, encoder_options=True,
                    restarted=False, codec="h264", connected=True):
    """KiteOS agent.on_session_end, with kite-phone-mac's rule that a stream
    that never showed a picture counts as a quick failure too (copying the
    server and opening the tunnel can take most of QUICK_FAIL over a weak
    link). Still two retries at most. -> (what, codec):
      RETRY_WITHOUT_OPTIONS  again without --video-codec-options (the
                             phone's encoder may refuse them)
      RESTART                again with "+package" (the app stopped first),
                             and H.264 if H.265 was in use
      FINISH                 the session is over
    CONNECTED: the phone is still there to try again on."""
    quick = elapsed < sessions.QUICK_FAIL or not picture_shown
    if ok or closing or not connected or not quick:
        return FINISH, codec
    if encoder_options:
        return RETRY_WITHOUT_OPTIONS, codec
    if not restarted:
        return RESTART, ("h264" if codec == "h265" else codec)
    return FINISH, codec
