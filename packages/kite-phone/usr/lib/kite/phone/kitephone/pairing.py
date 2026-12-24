"""QR pairing (Android 11 and newer: Developer options > Wireless debugging >
Pair device with QR code).

The computer makes up a service name and a password and shows them as a QR
code; the phone reads it and announces a pairing service under that name on
the local network (mDNS, _adb-tls-pairing._tcp); the computer finds it and
runs `adb pair ip:port password`. The password is used once and is never
written down.
"""
import secrets
import string

PAIRING_TYPE = "_adb-tls-pairing._tcp"
CONNECT_TYPE = "_adb-tls-connect._tcp"
NAME_PREFIX = "kiteos-"
TIMEOUT = 120           # seconds a QR code stays good


def make_name(rand=secrets):
    alphabet = string.ascii_lowercase + string.digits
    return NAME_PREFIX + "".join(rand.choice(alphabet) for _ in range(8))


def make_password(rand=secrets):
    # digits and letters only: nothing the QR's escaping has to deal with
    alphabet = string.ascii_letters + string.digits
    return "".join(rand.choice(alphabet) for _ in range(12))


def _escape(text):
    # the Wi-Fi QR format escapes \ ; , : and "
    out = text
    for ch in '\\;,:"':
        out = out.replace(ch, "\\" + ch)
    return out


def qr_payload(name, password):
    return "WIFI:T:ADB;S:%s;P:%s;;" % (_escape(name), _escape(password))


def find_service(services, name, kind=PAIRING_TYPE):
    """SERVICES from adb.parse_mdns: the address of NAME's service, or None.
    Some adb builds print the instance with the type behind it."""
    for instance, stype, addr in services:
        if stype.rstrip(".") != kind:
            continue
        if instance == name or instance.startswith(name + "."):
            return addr
    return None


def connect_services(services):
    """{instance: address} of every phone offering a Wi-Fi connection."""
    return {inst: addr for inst, stype, addr in services if stype.rstrip(".") == CONNECT_TYPE}


def away_targets(services, phones, live):
    """[(phone id, adb name to connect)] for paired phones that are not
    connected (LIVE: the connected ids) but announce Wireless debugging on
    the network. Wireless debugging gets a new port every time it is switched
    on, and adb does not always connect by itself; the announced name
    ("adb-<serial>-<tag>._adb-tls-connect._tcp") connects whatever the port.
    A phone is known by a name it had before, or by its serial in the name."""
    out = []
    offered = connect_services(services)
    for pid, rec in phones.items():
        if pid in live:
            continue
        inst = announced(offered, pid, rec)
        if inst:
            out.append((pid, "%s.%s" % (inst, CONNECT_TYPE)))
    return out


def announced(offered, pid, rec):
    """The instance name among OFFERED ({instance: address}) that is this
    phone (a name it had before, or its serial in the name), or None."""
    seen = {s.split("." + CONNECT_TYPE)[0] for s in rec.get("serials", []) if ("." + CONNECT_TYPE) in s}
    for inst in sorted(offered):
        if inst in seen or inst.lower().startswith("adb-%s-" % pid):
            return inst
    return None


def address_of(services, pid, rec):
    """The phone's ip:port as announced now, or None."""
    offered = connect_services(services)
    inst = announced(offered, pid, rec)
    return offered.get(inst) if inst else None
