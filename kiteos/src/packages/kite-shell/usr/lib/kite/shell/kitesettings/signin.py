"""Settings > Sign-in options: what the tools say, in data. No GTK here.

The page drives the same tools the X11 desktop's Fingerprint and Face
Sign-in windows drove, and reads their words:

  fprintd-list / fprintd-enroll / fprintd-delete   fingers (as the person)
  /usr/lib/kite/kite-face [install|add|clear|set|remove]   face (Howdy;
                                   root through pkexec, polkit org.kiteos.face)
  /usr/lib/kite/kite-signin METHOD PLACE on|off    where each may be used
                                   (root through pkexec, polkit org.kiteos.signin)

Every change that needs root asks for an administrator's password, every
time; nothing is ticked until the person ticks it; the password always
works too.
"""
import importlib.machinery
import importlib.util
import os
import re
import subprocess

from . import util

FINGERS = [("right-index-finger", "Right index finger"), ("left-index-finger", "Left index finger"),
           ("right-thumb", "Right thumb"), ("left-thumb", "Left thumb"),
           ("right-middle-finger", "Right middle finger"), ("left-middle-finger", "Left middle finger"),
           ("right-ring-finger", "Right ring finger"), ("left-ring-finger", "Left ring finger"),
           ("right-little-finger", "Right little finger"), ("left-little-finger", "Left little finger")]
FINGER_NAMES = dict(FINGERS)
ICONS = {"fingerprint": "auth-fingerprint-symbolic", "face": "auth-face-symbolic"}
# what fprintd-enroll says while a finger is being added, in plain words
STEPS = {
    "enroll-stage-passed": "Good. Lift your finger and touch the reader again.",
    "enroll-completed": "Done: this finger is added.",
    "enroll-failed": "That did not work. Try again.",
    "enroll-retry-scan": "Not read. Touch the reader again.",
    "enroll-swipe-too-short": "Too short. Swipe again, more slowly.",
    "enroll-finger-not-centered": "Put your finger on the middle of the reader.",
    "enroll-remove-and-retry": "Lift your finger and touch the reader again.",
    "enroll-data-full": "The reader's memory is full: remove fingerprints first.",
    "enroll-disconnected": "The reader was disconnected.",
    "enroll-duplicate": "This finger has been added already.",
    "enroll-unknown-error": "Something went wrong. Try again.",
}
PLACES = [("lock", "Lock screen", "Unlock with it as well as with your password"),
          ("login", "Login screen", "After it signs you in, your password is asked for once, to open your "
                                    "saved Wi-Fi and browser passwords"),
          ("admin", "Administrator tasks", "sudo and password prompts. Anyone it lets in can then change the "
                                           "whole computer")]
FACE_ABOUT = ("Sign in by looking at the laptop's infrared camera, in the places you choose. Your password "
              "always works too.")
FACE_WARNING = ("Its makers say it is not as secure as a "
                "password: someone who looks like you, or a well-made photo, could be enough.")
FACE_COST = ("Face sign-in is not on this computer: KiteOS keeps it only where its installer finds an infrared "
             "camera. Setting it up here downloads Howdy from its maker (checked against a fixed checksum), a "
             "compiler and recognition models, and builds a library on this computer: several minutes and about "
             "1 GB of disk.")
FACE_NO_CAMERA = ("Face sign-in needs an infrared camera, and this computer has none. An ordinary camera is "
                  "fooled by a photo, so KiteOS does not use one.")
FACE_DARK = ("The camera saw only darkness: its infrared light did not come on. Some cameras need the tool "
             "linux-enable-ir-emitter first. KiteOS does not run it for you: its makers warn it can upset a "
             "camera's firmware.")
FINGER_ABOUT = "Sign in by touching the fingerprint reader, in the places you choose. Your password always works too."
TUNING = (("scan-time", "Keep looking for", "Seconds. Longer when the infrared light goes out too early",
           2, 20, 1, 0),
          ("dark", "Skip frames darker than", "Per cent. Higher when the room or the light is dim", 10, 100, 5, 0),
          ("strictness", "Strictness", "Lower is stricter; 3.5 is usual", 1.0, 6.0, 0.1, 1))


def face_tool():
    return os.environ.get("KITE_FACE", "/usr/lib/kite/kite-face")


def signin_tool():
    return os.environ.get("KITE_SIGNIN", "/usr/lib/kite/kite-signin")


# ------------------------------------------------------------- where --
def ticked(text, method):
    """The places a method is switched on, from kite-signin's lines."""
    return {line.split()[1] for line in text.splitlines()
            if line.split()[:1] == [method] and line.split()[2:3] == ["on"]}


def places_on():
    """{"fingerprint": {...}, "face": {...}} from kite-signin (as the person:
    it only reads the PAM files)."""
    rc, text = util.run([signin_tool()], timeout=30)
    text = text if rc == 0 else ""
    return {"fingerprint": ticked(text, "fingerprint"), "face": ticked(text, "face")}


# ------------------------------------------------------------- finger --
def reader(text):
    """(reader found, its name, [fingers added]) from fprintd-list's words."""
    if not text.strip() or "No devices available" in text or not re.search(r"found \d+ device", text):
        return False, "", []
    name = re.search(r"^(?:Fingerprints for user \S+ on|User \S+ has no fingers enrolled for) (.+?)(?: \([^()]*\):|\.)\s*$",
                     text, re.M)
    return True, name.group(1) if name else "", re.findall(r"^\s*- #\d+: (\S+)", text, re.M)


def step_words(line):
    """A line of fprintd-enroll's output in plain words, or None."""
    found = re.search(r"Enroll result: (\S+)", line)
    return STEPS.get(found.group(1), found.group(1)) if found else None


def fingerprint_state(user):
    """{"reader", "name", "fingers"}; reader False where fprintd is missing."""
    if not util.which("fprintd-list"):
        return {"reader": False, "name": "", "fingers": [], "installed": False}
    _rc, text = run_all(["fprintd-list", user], timeout=30)
    found, name, fingers = reader(text)
    return {"reader": found, "name": name, "fingers": fingers, "installed": True}


def finger_summary(state):
    if not state["reader"]:
        return "No fingerprint reader"
    if state["fingers"]:
        return "Added: %s" % ", ".join(FINGER_NAMES.get(f, f) for f in state["fingers"])
    return "No fingerprints added yet"


# --------------------------------------------------------------- face --
def face_words(text):
    """{installed, face, camera, models, scan, dark, strict} from kite-face's own words."""
    tune = re.search(r"Looks for (\d+) s; skips frames darker than (\d+) %; strictness ([\d.]+)", text)
    return {"installed": "Face sign-in: installed" in text,
            "face": "Your face: added" in text,
            "camera": "Infrared camera: none found" not in text,
            "models": "Recognition models: missing" not in text,
            "tuning": (int(tune.group(1)), int(tune.group(2)), float(tune.group(3))) if tune else (4, 60, 3.5)}


def load_face_tool():
    """kite-face as a module, for its camera check (no root needed)."""
    path = face_tool()
    if not os.path.isfile(path):
        return None
    loader = importlib.machinery.SourceFileLoader("kite_face_tool", path)
    spec = importlib.util.spec_from_loader("kite_face_tool", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def infrared_camera():
    """True: an infrared camera is there; False: none; None: cannot tell
    (kite-face or v4l2-ctl missing)."""
    try:
        tool = load_face_tool()
        if tool is None or not util.which("v4l2-ctl"):
            return None
        return tool.infrared() is not None
    except Exception:
        return None


def face_state():
    rc, text = util.run([face_tool()], timeout=60)
    state = face_words(text if rc == 0 else "")
    state["tool"] = os.path.isfile(face_tool())
    state["ir"] = True if state["installed"] else infrared_camera()
    return state


def face_summary(state):
    if not state["installed"]:
        return "Needs an infrared camera" if state["ir"] is False else "Not set up"
    if state["face"]:
        return "Your face is added"
    return "Set up; add your face"


def pkexec(*argv, timeout=3600):
    """(exit status, words) of a root helper through pkexec."""
    rc, text = run_all(["pkexec"] + list(argv), timeout=timeout)
    return rc, text.strip()


def run_all(argv, timeout=60, stdin=None):
    """(exit status, what it said on either stream): these tools put their
    plain words on stderr as often as on stdout, and are read in English."""
    try:
        r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                           env=dict(os.environ, LC_ALL="C.UTF-8"),
                           input=stdin, stdin=None if stdin is not None else subprocess.DEVNULL)
        return r.returncode, r.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def used_words(on):
    """The heading row's " · used for the lock screen"; empty when nowhere."""
    names = {"lock": "lock screen", "login": "login screen", "admin": "administrator tasks"}
    used = [names[p] for p in ("lock", "login", "admin") if p in on]
    return " · used for the %s" % " and ".join(used) if used else ""
