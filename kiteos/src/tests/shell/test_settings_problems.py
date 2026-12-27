"""Settings > Troubleshoot > System log and Report a problem
(kitesettings/journal.py, report.py, problems.py).

The journal is never read for real here: journalctl, pkexec, upower, nmcli
and the rest are stand-ins (a RUNNER that answers by the command line), so
the tests check the exact command lines, the JSON parsing, the filters, what
the report takes out and what the zip holds. The page itself needs a
display (skipped without one)."""
import datetime
import json
import os
import sys
import time
import zipfile

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "shell"))
sys.path.insert(0, os.path.join(ROOT, "ui"))

from kitesettings import journal, report  # noqa: E402

PROBLEMS_FILE = os.path.join(ROOT, "shell", "kitesettings", "problems.py")
PAGE_FILE = os.path.join(ROOT, "shell", "kitesettings", "pages", "troubleshoot.py")

BOOT0 = "f841aba8fdd0446192d1c3b30403ff8a"
BOOT1 = "5ddbdbc5ce134524ab11fedf12eedc37"
T0 = 1796786739394982            # 2026-12-09, microseconds


def entry_json(message="hello", priority=4, ident="wireplumber", boot=BOOT0, t=T0, **more):
    fields = {"MESSAGE": message, "PRIORITY": str(priority), "SYSLOG_IDENTIFIER": ident, "_BOOT_ID": boot,
              "__REALTIME_TIMESTAMP": str(t), "_SYSTEMD_USER_UNIT": "wireplumber.service",
              "_SYSTEMD_UNIT": "user@1000.service", "_HOSTNAME": "eyvan-laptop",
              "_MACHINE_ID": "3463e19bcc9e4dc9a20e18a56258f6a3"}
    fields.update(more)
    return json.dumps({k: v for k, v in fields.items() if v is not None})


class Fake:
    """A RUNNER: answers by the command line, and writes down every call."""

    def __init__(self, system=False, entries=None, root_entries=None, pkexec_status=0, boots=(BOOT0, BOOT1)):
        self.calls = []
        self.system = system
        self.entries = entries if entries is not None else [
            entry_json("spa.alsa: Path Capture is not a volume control", 4),
            entry_json("could not open /home/eyvan/.config/x: no such file", 3, ident="kite-shell", t=T0 - 10),
            entry_json("before: bt device 77:FF:29:15:EE:FE gone", 4, boot=BOOT1, t=T0 - 99999999)]
        self.root_entries = root_entries if root_entries is not None else self.entries + [
            entry_json("NetworkManager: <warn> SSID 'HomeNet-5G' lost, wlan0 dev 3c:22:fb:01:02:03", 4,
                       ident="NetworkManager", _SYSTEMD_UNIT="NetworkManager.service", _SYSTEMD_USER_UNIT=None)]
        self.pkexec_status = pkexec_status
        self.boots = boots
        self.home = "/home/eyvan"          # where the account's home is (the tests make one in tmp_path)

    def __call__(self, argv, timeout=60):
        self.calls.append(list(argv))
        root = argv[0] == "pkexec"
        cmd = argv[1:] if root else argv
        if root and self.pkexec_status:
            return self.pkexec_status, "", "Error executing command as another user: Request dismissed"
        if cmd[0] == "journalctl":
            if "--system" in cmd:
                return (0, "", "") if self.system or root else \
                    (1, "", "No journal files were opened due to insufficient permissions.")
            if "--list-boots" in cmd:
                return 0, json.dumps([{"index": -1, "boot_id": self.boots[1]}, {"index": 0, "boot_id": self.boots[0]}]
                                     if len(self.boots) > 1 else [{"index": 0, "boot_id": self.boots[0]}]), ""
            rows = self.root_entries if (root or self.system) else self.entries
            return 0, "\n".join(rows).replace("/home/eyvan", self.home) + "\n", ""
        if cmd[0] == "uname":
            return 0, "Linux eyvan-laptop 6.12.121+deb13-amd64 #1 SMP x86_64 GNU/Linux\n", ""
        if cmd[0] == "upower":
            return 0, UPOWER, ""
        if cmd[0] == "dpkg-query":
            return 0, "kite-shell\t2.1.16\tii \nkite-system\t1.5.5\tii \nkite-old\t1.0\trc \n", ""
        if cmd[0] == "nmcli":
            if "connection" in cmd:
                return 0, "HomeNet-5G:802-11-wireless\nlo:loopback\nCafe\\: Free:802-11-wireless\n", ""
            return 0, "Neighbours WiFi\n--\n", ""
        if cmd[0] == "systemctl":
            return 1, "  UNIT          LOAD   ACTIVE SUB    DESCRIPTION\n● foo.service loaded failed failed Foo\n", ""
        if cmd[0] == "coredumpctl":
            return 127, "", "coredumpctl is not installed on this computer."
        return 127, "", "%s is not installed on this computer." % cmd[0]


UPOWER = """Device: /org/freedesktop/UPower/devices/battery_CMB1
  native-path:          CMB1
  vendor:               Fujitsu
  serial:               01A-P210506049950N
  battery
    state:               charging
    percentage:          80%
  History (charge):
    1796787016	80.000	charging
    1796786941	78.000	charging
  History (rate):
    1796787016	16.262	charging

Device: /org/freedesktop/UPower/devices/headset_dev_77_FF_29_15_EE_FE
  model:                OontZ Angle 3
  headset
    percentage:          100%

Daemon:
  on-battery:      no
"""


# ------------------------------------------------------------ journal: JSON --
def test_field_text_shapes():
    ft = journal.field_text
    assert ft("plain") == "plain"
    assert ft(None) == ""                                     # a field journalctl left out
    assert ft([104, 105]) == "hi"                             # binary: a list of byte values
    assert ft([0x66, 0x6F, 0xFF]) == "fo�"               # not UTF-8: replaced, never raised
    assert ft([104, 10, 105]) == "h\ni"                       # control characters come as bytes too
    assert ft(["first", "second"]) == "first\nsecond"         # a field that appears twice
    assert ft([[104], "x"]) == "h\nx"
    assert ft(7) == "7"


def test_parse_lines_json_and_json_seq_and_junk():
    lines = [entry_json("one", 3),
             "\x1e" + entry_json("two", 4),                   # --output=json-seq
             "", "not json", "{broken", "[1, 2]",
             json.dumps({"MESSAGE": [104, 101, 108, 108, 111]})]   # only a binary MESSAGE, nothing else
    entries = journal.parse_lines(lines)
    assert [e.message for e in entries] == ["one", "two", "hello"]
    assert entries[0].priority == 3 and entries[1].priority == 4
    bare = entries[2]
    assert bare.priority == 6 and bare.time == 0 and bare.source == "" and bare.boot == ""   # missing fields
    assert journal.parse_lines([b'{"MESSAGE":"bytes line","PRIORITY":"x"}'])[0].priority == 6


def test_entry_source_and_units():
    e = journal.parse_lines([entry_json("m")])[0]
    assert e.source == "wireplumber"
    assert e.units == ("wireplumber.service",)                # user@1000.service says nothing: left out
    assert e.sources == ["wireplumber", "wireplumber.service"]
    assert abs(e.time - T0 / 1e6) < 1e-6
    kernel = journal.parse_entry({"MESSAGE": "usb 1-1: new device", "_TRANSPORT": "kernel", "PRIORITY": "4"})
    assert kernel.source == "kernel"
    comm = journal.parse_entry({"MESSAGE": "x", "_COMM": "brave", "_SYSTEMD_UNIT": "session-4.scope"})
    assert comm.source == "brave" and comm.units == ()
    unit_only = journal.parse_entry({"MESSAGE": "x", "_SYSTEMD_UNIT": "cups.service"})
    assert unit_only.source == "cups.service"
    assert journal.parse_entry({"PRIORITY": "12"}).priority == 7
    assert journal.parse_entry("nope") is None


def test_sources_and_filters():
    entries = journal.parse_lines([entry_json("Path Capture failed", 4),
                                   entry_json("Segfault in panel", 3, ident="kite-shell",
                                              _SYSTEMD_USER_UNIT="kite-shell.service"),
                                   entry_json("Debug chatter", 7, ident="kite-shell",
                                              _SYSTEMD_USER_UNIT="kite-shell.service"),
                                   entry_json("bluez gone", 4)])
    assert journal.sources(entries)[:2] == [("kite-shell", 2), ("kite-shell.service", 2)]
    f = journal.filter_entries
    assert [e.message for e in f(entries, "path capture")] == ["Path Capture failed"]       # any case, every word
    assert f(entries, "capture missing") == []
    assert [e.message for e in f(entries, source="kite-shell")] == ["Segfault in panel", "Debug chatter"]
    assert [e.message for e in f(entries, source="kite-shell.service", priority=4)] == ["Segfault in panel"]
    assert [e.message for e in f(entries, "error")] == ["Segfault in panel"]               # the level's name
    assert len(f(entries, "", None)) == 4


def test_journal_command_lines():
    argv = journal.journal_argv(0, 4, 2000)
    assert argv[:2] == ["journalctl", "--output=json"]
    for part in (["-p", "4"], ["-n", "2000"], ["-b", "0"]):
        assert any(argv[i:i + 2] == part for i in range(len(argv))), part
    assert "-r" in argv and "--all" in argv and "--no-pager" in argv and "--follow" not in argv and "-f" not in argv
    assert journal.journal_argv(-1, 3, 10)[-2:] == ["-b", "-1"]
    root = journal.journal_argv(0, 7, 10, root=True)
    assert root[:2] == ["pkexec", "journalctl"]
    both = journal.journal_argv(priority=4, limit=50, boot_ids=["a", "b"])
    assert both[-2:] == ["_BOOT_ID=a", "_BOOT_ID=b"] and "-b" not in both
    assert journal.level_priority("errors") == 3 and journal.level_priority("all") == 7
    assert journal.level_priority(journal.DEFAULT_LEVEL) == 4
    assert journal.boot_number("before") == -1 and journal.boot_number(journal.DEFAULT_BOOT) == 0


def test_read_errors_and_limit():
    def runner_for(rc, out="", err=""):
        return lambda argv, timeout=None: (rc, out, err)
    two = "\n".join([entry_json("a"), entry_json("b")])
    entries, error, full = journal.read(journal.journal_argv(0, 4, 2), runner_for(0, two))
    assert len(entries) == 2 and error == "" and full
    entries, error, full = journal.read(journal.journal_argv(0, 4, 5), runner_for(0, two))
    assert not full
    # a start the journal did not keep is not an error: nothing to show
    _e, error, _f = journal.read(journal.journal_argv(-1, 4, 5),
                                 runner_for(1, "", "No journal boot entry found for the specified boot (-1).\n"))
    assert error == ""
    _e, error, _f = journal.read(journal.journal_argv(0, 4, 5), runner_for(1, "", "Failed to open: broken\n"))
    assert error == "Failed to open: broken"
    _e, error, _f = journal.read(journal.journal_argv(0, 4, 5, root=True), runner_for(126, "", "dismissed\n"))
    assert error == "The password question was cancelled."
    _e, error, _f = journal.read(journal.journal_argv(0, 4, 5, root=True), runner_for(127, "", ""))
    assert "not allowed" in error
    # the password question waits for the person: no time limit through pkexec
    seen = []
    journal.read(journal.journal_argv(0, 4, 5, root=True), lambda argv, timeout=60: seen.append(timeout) or (0, "", ""))
    journal.read(journal.journal_argv(0, 4, 5), lambda argv, timeout=60: seen.append(timeout) or (0, "", ""))
    assert seen[0] is None and seen[1] > 0


def test_who_can_read_what_and_the_last_two_starts():
    assert journal.system_readable(Fake(system=False)) is False
    assert journal.system_readable(Fake(system=True)) is True
    assert journal.last_boots(Fake()) == [BOOT0, BOOT1]
    assert journal.last_boots(lambda argv, timeout=None: (1, "", "")) == []
    assert journal.last_boots(lambda argv, timeout=None: (0, "not json", "")) == []


def test_run_says_when_a_program_is_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    rc, out, err = journal.run(["journalctl", "-n", "0"])
    assert rc == 127 and out == "" and "not installed" in err


def test_words_for_an_entry():
    e = journal.parse_lines([entry_json("first line\nsecond line", 3)])[0]
    when = datetime.datetime.fromtimestamp(e.time)
    assert journal.time_label(e.time, now=when) == when.strftime("%H:%M:%S")
    assert journal.time_label(e.time, now=when + datetime.timedelta(days=2)).startswith("%d " % when.day)
    assert journal.time_label(0) == ""
    text = journal.details(e)
    assert "Level: Error (3)" in text and "first line\nsecond line" in text
    for key in ("MESSAGE=", "_BOOT_ID=" + BOOT0, "SYSLOG_IDENTIFIER=wireplumber", "__REALTIME_TIMESTAMP="):
        assert key in text, key                                 # every field, for Copy
    one = journal.line(e)
    assert "error" in one and "wireplumber (wireplumber.service): first line\n    second line" in one


def test_kite_logs_and_tail(tmp_path, monkeypatch):
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    assert journal.kite_logs(str(tmp_path)) == []
    state = tmp_path / ".local" / "state" / "kite"
    cache = tmp_path / ".cache" / "kite"
    state.mkdir(parents=True)
    cache.mkdir(parents=True)
    (state / "session.log").write_text("session\n")
    (cache / "shell.log.old").write_text("old shell\n")
    (cache / "shell-crash.log").write_text("Traceback\n")
    names = [name for name, _path, _what in journal.kite_logs(str(tmp_path))]
    assert names == ["session.log", "shell.log.old", "shell-crash.log"]
    for n in range(5):
        (state / ("wayfire-crash-%d.log" % n)).write_text("where the window manager crashed\n")
    names = [name for name, _path, _what in journal.kite_logs(str(tmp_path))]
    assert names[3:] == ["wayfire-crash-4.log", "wayfire-crash-3.log", "wayfire-crash-2.log"]
    big = tmp_path / "big.log"
    big.write_text("".join("line %d\n" % i for i in range(1000)))
    tail = journal.tail_text(str(big), 100)
    assert tail.startswith("line ") and tail.endswith("line 999\n") and len(tail) <= 100
    assert journal.tail_text(str(tmp_path / "missing")) == ""


# ----------------------------------------------------------- report: privacy --
def scrubber():
    return report.Scrubber(home="/home/eyvan", names={"eyvan", "Iwan Kurnia", "kite"},
                           hosts={"eyvan-laptop"}, secrets={"PF3ABCD9", "01A-P210506049950N"},
                           networks={"HomeNet-5G", "Cafe: Free", "Pub"},
                           machine_id="3463e19bcc9e4dc9a20e18a56258f6a3")


@pytest.mark.parametrize("raw, clean", [
    ("open /home/eyvan/.config/kite/x failed", "open ~/.config/kite/x failed"),
    ("cd /home/eyvan", "cd ~"),
    ("/home/eyvanx/file", "/home/eyvanx/file"),                       # another person's folder stays
    ("user eyvan signed in", "user user signed in"),
    ("Iwan Kurnia's laptop", "user's laptop"),
    ("Linux eyvan-laptop 6.12", "Linux computer 6.12"),
    ("kite-shell started for kite", "kite-shell started for kite"),    # a common word is never a name
    ("product PF3ABCD9 found", "product [serial] found"),
    ("usb 1-2: SerialNumber: 0123456789AB", "usb 1-2: SerialNumber: [serial]"),
    ("Serial Number: X1Y2Z3", "Serial Number: [serial]"),
    ("serial=\"ABC 123\" ok", "serial=\"[serial]\" ok"),
    ("serial_number: 55AA", "serial_number: [serial]"),
    ("wlan0: 3c:22:fb:01:02:03 joined", "wlan0: XX:XX:XX:XX:XX:XX joined"),
    ("dev 3C-22-FB-01-02-03", "dev XX-XX-XX-XX-XX-XX"),
    ("/org/bluez/hci0/dev_77_FF_29_15_EE_FE", "/org/bluez/hci0/dev_XX_XX_XX_XX_XX_XX"),
    ("time 10:11:45 and 2026-12-09", "time 10:11:45 and 2026-12-09"),   # times and dates are not MACs
    ("fe80::1c2b:3aff:fe4d:5e6f", "fe80::1c2b:3aff:fe4d:5e6f"),
    ("joined HomeNet-5G at 10:00", "joined [network] at 10:00"),
    ("Cafe: Free is slow", "[network] is slow"),
    ("Pub quiz tonight", "Pub quiz tonight"),                           # a short Wi-Fi name is a word too...
    ("SSID 'Pub' lost", "SSID '[network]' lost"),                       # ...but its SSID shape is caught
    ('ssid="My Home" freq=2412', 'ssid="[network]" freq=2412'),
    ("bssid: aa:bb:cc:dd:ee:ff", "bssid: XX:XX:XX:XX:XX:XX"),
    ("_MACHINE_ID=3463e19bcc9e4dc9a20e18a56258f6a3", "_MACHINE_ID=[machine-id]"),
])
def test_scrubber(raw, clean):
    assert scrubber()(raw) == clean


def test_scrubber_leaves_empty_and_short_things():
    s = report.Scrubber(home="/", names={"al"}, hosts={"localhost"}, secrets={"x"}, networks={"ab"})
    assert s("") == ""
    assert s("al at localhost in / with x and ab") == "al at localhost in / with x and ab"


def test_nmcli_terse_fields():
    assert report.nm_split("Cafe\\: Free:802-11-wireless") == ["Cafe: Free", "802-11-wireless"]
    assert report.nm_split("a\\\\b:c") == ["a\\b", "c"]
    assert report.wifi_names(Fake()) == {"HomeNet-5G", "Cafe: Free", "Neighbours WiFi"}


def test_upower_summary_drops_history_and_serials():
    text = report.upower_summary(UPOWER)
    assert "01A-P210506049950N" not in text and "serial" not in text
    assert "History" not in text and "1796787016" not in text
    assert "percentage:          80%" in text and "Daemon:" in text and "OontZ Angle 3" in text


# ------------------------------------------------------------ report: files --
def test_report_name_and_folder(tmp_path):
    now = datetime.datetime(2026, 12, 9, 7, 5)
    assert report.report_name(now) == "KiteOS problem report 2026-12-09 07.05.zip"
    first = report.unique_path(str(tmp_path), "r.zip")
    open(first, "w").close()
    assert report.unique_path(str(tmp_path), "r.zip").endswith("r (2).zip")
    home = tmp_path / "home"
    (home / ".config").mkdir(parents=True)
    assert report.report_folder(str(home)) == str(home)                  # no desktop folder: home
    (home / "Desktop").mkdir()
    assert report.report_folder(str(home)) == str(home / "Desktop")
    (home / "Bureau").mkdir()
    (home / ".config" / "user-dirs.dirs").write_text('# x\nXDG_DESKTOP_DIR="$HOME/Bureau"\n')
    assert report.report_folder(str(home)) == str(home / "Bureau")
    (home / ".config" / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/"\n')    # desktop = home
    assert report.report_folder(str(home), str(home / ".config")) == str(home / "Desktop")


def fake_machine(tmp_path):
    dmi = tmp_path / "dmi"
    dmi.mkdir()
    for name, value in (("sys_vendor", "HP"), ("product_name", "Vorticon"), ("product_version", "Rev 1"),
                        ("bios_version", "MrChromebox-2409"), ("product_serial", "5CD0SERIAL1"),
                        ("product_uuid", "11111111-2222-3333-4444-555555555555"), ("board_serial", "BRD999")):
        (dmi / name).write_text(value + "\n")
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "cpuinfo").write_text("model name\t: Intel(R) Celeron(R) N4020 CPU @ 1.10GHz\n" * 2)
    (proc / "meminfo").write_text("MemTotal: 3900000 kB\nMemAvailable: 1000000 kB\nSwapTotal: 0 kB\n"
                                  "SwapFree: 0 kB\n")
    release = tmp_path / "release"
    release.write_text("v2.1.16\n")
    power = tmp_path / "power"
    power.write_text("saving\n")
    home = tmp_path / "home" / "eyvan"
    (home / "Desktop").mkdir(parents=True)
    (home / ".config").mkdir()
    state = home / ".local" / "state" / "kite"
    cache = home / ".cache" / "kite"
    state.mkdir(parents=True)
    cache.mkdir(parents=True)
    (state / "session.log").write_text("II wayfire: config %s/.config/kite/wayfire.ini\n" % home)
    (state / "session.log.old").write_text("old session\n")
    (cache / "shell.log").write_text("bluetooth dev_77_FF_29_15_EE_FE connected\n")
    (cache / "shell-crash.log").write_text("Traceback: SSID 'HomeNet-5G'\n")
    pstore = tmp_path / "pstore"                  # systemd-pstore's archive: empty, as on most computers
    pstore.mkdir(exist_ok=True)
    backend = tmp_path / "pstore-backend"
    backend.write_text("efi_pstore\n")
    return {"dmi": str(dmi), "proc": str(proc), "release_file": str(release), "power_file": str(power),
            "pstore_dir": str(pstore), "pstore_backend": str(backend)}, home


def facts_paths(paths):
    """fake_machine's paths that facts() takes (the crash-record ones are report()'s)."""
    return {k: v for k, v in paths.items() if not k.startswith("pstore_")}


def run_report(tmp_path, monkeypatch, keys=report.SECTION_KEYS, **fake):
    paths, home = fake_machine(tmp_path)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    runner = Fake(**{k: v for k, v in fake.items() if k != "system_unlocked"})
    runner.home = str(home)
    s = report.Scrubber(home=str(home), names={"eyvan"}, hosts={"eyvan-laptop"},
                        secrets={"5CD0SERIAL1", "01A-P210506049950N"}, networks=report.wifi_names(runner),
                        machine_id="3463e19bcc9e4dc9a20e18a56258f6a3")
    now = datetime.datetime(2026, 12, 9, 10, 30)
    path, notes = report.make_report(keys, now=now, runner=runner, system=fake.get("system_unlocked", False),
                                     home=str(home), scrubber=s, **paths)
    with zipfile.ZipFile(path) as z:
        files = {name: z.read(name).decode("utf-8") for name in z.namelist()}
    return path, notes, files, runner, home


def test_report_zip_has_every_part_and_nothing_personal(tmp_path, monkeypatch):
    path, notes, files, runner, home = run_report(tmp_path, monkeypatch)
    assert path == str(home / "Desktop" / "KiteOS problem report 2026-12-09 10.30.zip")
    assert sorted(files) == ["README.txt", "about this computer.txt", "crash list.txt",
                             "journal - the start before.txt", "journal - this start.txt",
                             "kiteos-logs/session.log", "kiteos-logs/session.log.old",
                             "kiteos-logs/shell-crash.log", "kiteos-logs/shell.log",
                             "services that failed.txt"]
    with zipfile.ZipFile(path) as z:
        assert z.namelist()[0] == "README.txt"
    about = files["about this computer.txt"]
    for wanted in ("KiteOS release: v2.1.16", "sys_vendor: HP", "product_name: Vorticon", "bios_version: "
                   "MrChromebox-2409", "Celeron N4020", "Power mode: saving", "kite-shell 2.1.16",
                   "percentage:          80%", "Kernel: Linux computer 6.12"):
        assert wanted in about, wanted
    assert "kite-old" not in about                                   # removed packages are not listed
    everything = "\n".join(files.values())
    for gone in ("5CD0SERIAL1", "BRD999", "11111111-2222", "01A-P210506049950N", "77_FF_29_15_EE_FE",
                 "3c:22:fb", "HomeNet-5G", "eyvan", str(home), "3463e19bcc9e4dc9a20e18a56258f6a3"):
        assert gone not in everything, gone
    assert "~/.config/kite/wayfire.ini" in files["kiteos-logs/session.log"]
    assert "dev_XX_XX_XX_XX_XX_XX" in files["kiteos-logs/shell.log"]
    this = files["journal - this start.txt"]
    assert "Path Capture" in this and "~/.config/x" in this and "bt device" not in this
    assert "XX:XX:XX:XX:XX:XX gone" in files["journal - the start before.txt"]
    assert this.index("~/.config/x") < this.index("Path Capture")     # oldest first in the file
    assert "foo.service" in files["services that failed.txt"]
    assert "not installed" in files["crash list.txt"]
    readme = files["README.txt"]
    assert "Nothing was sent anywhere" in readme and "kiteos-logs/" in readme and "about this computer.txt" in readme
    assert "Only your own apps' messages are included" in readme
    # this account's own journal, both starts in one read, no password asked
    reads = [c for c in runner.calls if c[:2] == ["journalctl", "--output=json"]]
    assert len(reads) == 1 and "_BOOT_ID=" + BOOT0 in reads[0] and "_BOOT_ID=" + BOOT1 in reads[0]
    assert ["-p", "4"] == reads[0][reads[0].index("-p"):reads[0].index("-p") + 2]
    assert not any(c[0] == "pkexec" for c in runner.calls)
    assert not [f for f in os.listdir(str(home / "Desktop")) if f.startswith(".")]   # no half-written file left


def test_report_leaves_out_what_was_unticked(tmp_path, monkeypatch):
    _path, _notes, files, runner, _home = run_report(tmp_path, monkeypatch, keys=["facts"])
    assert sorted(files) == ["README.txt", "about this computer.txt"]
    assert "Left out at your choice: Services that failed, Warnings and errors, KiteOS session logs, Crash list, " \
        "Crash records from earlier starts." in files["README.txt"]
    assert not any(c[0] == "journalctl" for c in runner.calls if "-p" in c)


def test_report_with_system_messages_unlocked(tmp_path, monkeypatch):
    _path, _notes, files, runner, _home = run_report(tmp_path, monkeypatch, keys=["journal"], system_unlocked=True)
    root = [c for c in runner.calls if c[0] == "pkexec"]
    assert len(root) == 1 and root[0][1] == "journalctl"               # one password question, both starts
    assert "NetworkManager" in files["journal - this start.txt"]
    assert "[network]" in files["journal - this start.txt"] and "XX:XX:XX:XX:XX:XX" in files["journal - this start.txt"]
    assert "System messages are included." in files["README.txt"]


def test_report_when_the_password_question_is_cancelled(tmp_path, monkeypatch):
    _path, notes, files, runner, _home = run_report(tmp_path, monkeypatch, keys=["journal"], system_unlocked=True,
                                                    pkexec_status=126)
    assert any("password question was cancelled" in n for n in notes)
    assert "Path Capture" in files["journal - this start.txt"]          # this account's own, read after all
    assert "NetworkManager" not in files["journal - this start.txt"]
    assert [c[0] for c in runner.calls if "-p" in c] == ["pkexec", "journalctl"]


def test_report_when_the_system_journal_is_readable_anyway(tmp_path, monkeypatch):
    _path, _notes, files, runner, _home = run_report(tmp_path, monkeypatch, keys=["journal"], system=True,
                                                     system_unlocked=True)
    assert not any(c[0] == "pkexec" for c in runner.calls)              # no password when none is needed
    assert "System messages are included." in files["README.txt"]


def test_report_with_one_start_only(tmp_path, monkeypatch):
    _path, _notes, files, _runner, _home = run_report(tmp_path, monkeypatch, keys=["journal"], boots=(BOOT0,))
    assert "journal - this start.txt" in files and "journal - the start before.txt" not in files


# ------------------------------------------------- crash records (pstore) --
PANIC = ("Panic#1 Part1\n<0>[ 4711.123456] Kernel panic - not syncing: Fatal exception\n"
         "<4>[ 4711.000001] wlp1s0: 3c:22:fb:01:02:03 SSID 'HomeNet-5G' serial: 5CD0SERIAL1\n")


def make_pstore(tmp_path):
    """A made-up archive as systemd-pstore leaves it: an EFI record (its
    parts joined into dmesg.txt, the raw parts beside it), a ramoops file
    at the top, and a compressed part the kernel could not unpack."""
    root = tmp_path / "pstore"
    efi = root / "dmesg-efi-1766312345" / "001"
    efi.mkdir(parents=True)
    (efi / "dmesg.txt").write_text(PANIC)
    (efi / "dmesg-efi-176631234501001").write_text("Panic#1 Part1 (raw part)\n")
    (root / "dmesg-ramoops-0").write_text("====1766000000.000000000-C\nOops#1 Part1\n<4>BUG: unable to handle\n")
    (root / "dmesg-efi-176600000001001.enc.z").write_bytes(b"\x78\x9c\x00")
    os.utime(str(efi / "dmesg.txt"), (1766312400, 1766312400))
    os.utime(str(root / "dmesg-ramoops-0"), (1766000100, 1766000100))
    return root


def test_pstore_records_found_newest_first(tmp_path):
    root = make_pstore(tmp_path)
    records, unreadable = report.pstore_records(str(root))
    assert [r["name"] for r in records] == ["dmesg-efi-1766312345/001", "dmesg-ramoops-0"]
    assert not unreadable
    assert report.pstore_records(str(tmp_path / "missing")) == ([], False)


def test_pstore_reason_and_time():
    assert report.pstore_reason(PANIC) == "Panic"
    assert report.pstore_reason("====1.0-C\nOops#2 Part1\n") == "Oops"
    assert report.pstore_reason("nothing here") == ""
    assert report.pstore_time("dmesg-efi-1766312345/001") == 1766312345
    assert report.pstore_time("dmesg-efi_pstore-1766312345/002") == 1766312345
    assert report.pstore_time("dmesg-ramoops-0") is None


def test_pstore_files_text_and_notes(tmp_path):
    root = make_pstore(tmp_path)
    backend = tmp_path / "backend"
    backend.write_text("efi_pstore\n")
    files, notes = report.pstore_files(str(root), str(backend))
    assert sorted(files) == ["crash records/dmesg-efi-1766312345-001.txt", "crash records/dmesg-ramoops-0.txt"]
    efi = files["crash records/dmesg-efi-1766312345-001.txt"]
    assert "the computer stopped (kernel panic)" in efi and "Kernel panic - not syncing" in efi
    assert "When it happened: " in efi and "Kept at the next start: " in efi
    assert "a serious kernel error" in files["crash records/dmesg-ramoops-0.txt"]
    assert notes == []
    files, notes = report.pstore_files(str(root), str(backend), limit=1)
    assert list(files) == ["crash records/dmesg-efi-1766312345-001.txt"]
    assert any("newest 1 are included, 1 older" in n for n in notes)


def test_pstore_long_record_keeps_its_end_and_kind(tmp_path):
    root = tmp_path / "pstore"
    (root / "dmesg-efi-1766312345" / "001").mkdir(parents=True)
    (root / "dmesg-efi-1766312345" / "001" / "dmesg.txt").write_text(
        "Panic#1 Part1\n" + "filler line\n" * 40000 + "the last words\n")
    files, _notes = report.pstore_files(str(root), str(tmp_path / "none"))
    text = files["crash records/dmesg-efi-1766312345-001.txt"]
    assert "kernel panic" in text and text.rstrip().endswith("the last words")
    assert "the start is left out" in text and len(text) < report.PSTORE_BYTES + 1000


def test_pstore_none_and_no_store(tmp_path):
    empty = tmp_path / "pstore"
    empty.mkdir()
    backend = tmp_path / "backend"
    backend.write_text("efi_pstore\n")
    files, notes = report.pstore_files(str(empty), str(backend))
    assert files == {} and "No crash records were found" in notes[0] and "efi_pstore" in notes[0]
    backend.write_text("(null)\n")
    _files, notes = report.pstore_files(str(empty), str(backend))
    assert "no place where the kernel can keep" in notes[0]
    _files, notes = report.pstore_files(str(tmp_path / "missing"), str(tmp_path / "missing-backend"))
    assert "no place where the kernel can keep" in notes[0]


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads every file")
def test_pstore_unreadable_records_are_said_not_failed(tmp_path):
    root = make_pstore(tmp_path)
    record = root / "dmesg-efi-1766312345" / "001" / "dmesg.txt"
    os.chmod(str(root / "dmesg-ramoops-0"), 0o000)
    os.chmod(str(record), 0o000)
    try:
        files, notes = report.pstore_files(str(root), str(tmp_path / "none"))
    finally:
        os.chmod(str(record), 0o644)
        os.chmod(str(root / "dmesg-ramoops-0"), 0o644)
    assert files == {}
    assert any("cannot read them: only administrators' accounts can" in n for n in notes)


def test_report_with_crash_records_scrubbed(tmp_path, monkeypatch):
    make_pstore(tmp_path)          # where fake_machine's empty archive is: filled before the report
    _path, notes, files, _runner, _home = run_report(tmp_path, monkeypatch, keys=["pstore"])
    assert sorted(files) == ["README.txt", "crash records/dmesg-efi-1766312345-001.txt",
                             "crash records/dmesg-ramoops-0.txt"]
    text = files["crash records/dmesg-efi-1766312345-001.txt"]
    assert "3c:22:fb" not in text and "HomeNet-5G" not in text and "5CD0SERIAL1" not in text
    assert "XX:XX:XX:XX:XX:XX" in text and "[network]" in text
    assert "crash records/: " in files["README.txt"]


class FakeWithFixes(Fake):
    """The stand-in, also answering kite-gpu-quirks and kite-quirks."""

    def __call__(self, argv, timeout=60):
        if argv[0] == report.GPU_QUIRKS:
            self.calls.append(list(argv))
            return 0, ("Graphics chip the desktop runs on: card0, driver bochs-drm, PCI 1234:1111\n"
                       "GSK_RENDERER=cairo (KiteOS: No 3D graphics. https://example.org)\n"), ""
        if argv[0] == report.QUIRKS:
            self.calls.append(list(argv))
            return 0, ("kite-quirks-lenovo-83cv\tthis\tKiteOS fixes for the Lenovo Yoga Slim 7 14IMH9 (83CV)\n"
                       "kite-quirks-dell-xps-9999\tother\tKiteOS fixes for the Dell XPS 9999\n"), ""
        return super().__call__(argv, timeout)


def test_facts_show_graphics_settings_and_fixes(tmp_path):
    paths, home = fake_machine(tmp_path)
    text = report.facts(FakeWithFixes(), home=str(home), **facts_paths(paths))
    assert "Graphics (kite-gpu-quirks)\n  Graphics chip the desktop runs on: card0, driver bochs-drm" in text
    assert "  GSK_RENDERER=cairo (KiteOS: No 3D graphics." in text
    assert ("Fixes for this computer (kite-quirks)\n"
            "  kite-quirks-lenovo-83cv: KiteOS fixes for the Lenovo Yoga Slim 7 14IMH9 (83CV), for this computer\n"
            "  kite-quirks-dell-xps-9999: KiteOS fixes for the Dell XPS 9999, for another computer, switched off here"
            ) in text


def test_facts_without_the_helpers_say_so(tmp_path):
    paths, home = fake_machine(tmp_path)
    text = report.facts(Fake(), home=str(home), **facts_paths(paths))          # neither helper is there: status 127
    assert "  kite-gpu-quirks could not be asked." in text and "  kite-quirks could not be asked." in text
    assert "kite-shell 2.1.16" in text                               # the rest is still there


def test_facts_never_read_serials(tmp_path):
    paths, home = fake_machine(tmp_path)
    text = report.facts(Fake(), home=str(home), **facts_paths(paths))
    assert "5CD0SERIAL1" not in text and "BRD999" not in text and "11111111" not in text
    assert "serial" not in text.lower() and "uuid" not in text.lower()


# ------------------------------------------------------------ battery, page --
def test_problems_never_poll_or_block():
    text = open(PROBLEMS_FILE, encoding="utf-8").read()
    assert "import subprocess" not in text and "timeout_add" not in text and '"--follow"' not in text
    assert "kiteui.run_async(" in text                                  # reads and the report run off the loop
    page = open(PAGE_FILE, encoding="utf-8").read()
    assert "timeout_add" not in page


def test_page_has_the_log_and_report_rows():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    from kitesettings.pages import troubleshoot as page_module
    page = page_module.Page(None)
    page.build().show_all()
    assert "log" in page.anchors and "report" in page.anchors
    assert page.stack.get_visible_child_name() == "main" and not page.log_open


def test_log_view_reads_and_filters(tmp_path, monkeypatch):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    fake = Fake()
    monkeypatch.setattr(journal, "run", fake)
    monkeypatch.setenv("HOME", str(tmp_path))
    from kitesettings.pages import troubleshoot as page_module
    page = page_module.Page(None)
    page.build().show_all()
    page.on_screen = True
    page.open_log()
    assert page.stack.get_visible_child_name() == "log" and page.log_open
    view = page.problems.view
    deadline = time.monotonic() + 10
    while view.loading and time.monotonic() < deadline:
        Gtk.main_iteration_do(False)
    assert not view.loading and view.readable is False
    assert len(view.list.get_children()) == len(view.matching) > 0
    assert view.message.get_visible()                                  # "Only your own apps' messages ..."
    view.search.set_text("capture")
    view.refilter()
    assert len(view.list.get_children()) == 1
    page.on_screen = False
    page.hidden()
    assert page.stack.get_visible_child_name() == "main" and view.entries == []
