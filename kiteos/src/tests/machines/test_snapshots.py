"""snapshots: our own scheme (qemu-img + NVRAM + saved state), on libvirt's
test driver with real qcow2 files where libvirt and qemu-img are installed."""
import json
import os
import shutil
import subprocess

from kitemachines import snapshots, virt, vmxml


def _ready():
    try:
        import libvirt  # noqa: F401
    except ImportError:
        print("     skipped: python3-libvirt is not installed here")
        return False
    if not shutil.which("qemu-img"):
        print("     skipped: qemu-img is not installed here")
        return False
    return True


def _machine(tmp, name, fmt="qcow2"):
    m = virt.Manager("test:///default", events=False, images_dir=tmp)
    disk = os.path.join(tmp, name + "." + fmt)
    subprocess.run(["qemu-img", "create", "-q", "-f", fmt, disk, "64M"], check=True)
    xml = vmxml.build(dict(name=name, memory_mib=256, vcpus=1, firmware="bios", kvm=False,
                           disks=[{"path": disk, "format": fmt}], network="none"))
    m.define_xml(xml.replace('type="qemu"', 'type="test"', 1))
    return m, disk


def _tags(disk):
    info = json.loads(subprocess.run(["qemu-img", "info", "--output=json", disk], capture_output=True,
                                     text=True, check=True).stdout)
    return [s["name"] for s in info.get("snapshots") or []]


def test_take_revert_delete_while_off(tmp):
    if not _ready():
        return
    m, disk = _machine(tmp, "kite-snap-off")
    store = m.snapshots("kite-snap-off")
    assert store.supported() == (True, "")
    snap = store.take("Before update", "clean install")
    assert not snap["has_state"] and snap["status"] == "ready"
    assert _tags(disk) == ["kite-" + snap["id"]]
    m.set_memory("kite-snap-off", 512)
    store.revert(snap["id"])
    assert m.spec("kite-snap-off")["memory_mib"] == 256           # settings came back
    assert [s["name"] for s in store.list()] == ["Before update"]
    store.delete(snap["id"])
    assert _tags(disk) == [] and store.list() == []
    m.delete("kite-snap-off")


def test_take_with_state_keeps_it_running(tmp):
    if not _ready():
        return
    m, disk = _machine(tmp, "kite-snap-run")
    m.start("kite-snap-run")
    store = m.snapshots("kite-snap-run")
    steps = []
    snap = store.take("Running", progress=lambda f, t: steps.append(t))
    assert snap["has_state"] and snap["was"] == "running"
    assert os.path.isfile(os.path.join(store.folder, snap["id"], "state.save"))
    assert m.state("kite-snap-run") == "running"                   # it carried on
    m.force_off("kite-snap-run")
    store.revert(snap["id"])
    assert m.state("kite-snap-run") == "running"                   # memory came back
    m.force_off("kite-snap-run")
    store.delete(snap["id"])
    m.delete("kite-snap-run")


def test_raw_disk_says_why(tmp):
    if not _ready():
        return
    m, _disk = _machine(tmp, "kite-snap-raw", fmt="raw")
    ok, why = m.snapshots("kite-snap-raw").supported()
    assert not ok and "qcow2" in why
    m.delete("kite-snap-raw")


def test_half_made_snapshot_is_cleaned_up(tmp):
    if not _ready():
        return
    m, disk = _machine(tmp, "kite-snap-crash")
    store = m.snapshots("kite-snap-crash")
    folder = os.path.join(store.folder, "20260101-000000-abcdef")
    os.makedirs(folder)
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"id": "20260101-000000-abcdef", "status": "making", "disks": [disk]}, f)
    subprocess.run(["qemu-img", "snapshot", "-c", "kite-20260101-000000-abcdef", disk], check=True)
    assert store.list() == []
    assert not os.path.exists(folder) and _tags(disk) == []
    m.delete("kite-snap-crash")
    assert not os.path.exists(store.folder)
    assert snapshots.root().startswith(os.environ["XDG_DATA_HOME"])


def test_memory_of_an_interrupted_snapshot_comes_back(tmp):
    """The app died between saving a running machine's memory and restoring
    it (review 2026-12-21): the next list() gives the machine its memory
    back, then removes the half-made snapshot; the memory is used once."""
    if not _ready():
        return
    m, disk = _machine(tmp, "kite-snap-died")
    m.start("kite-snap-died")
    store = m.snapshots("kite-snap-died")
    folder = os.path.join(store.folder, "20260102-000000-abcdef")
    os.makedirs(folder)
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"id": "20260102-000000-abcdef", "status": "making", "has_state": True,
                   "was": "running", "disks": [disk]}, f)
    m._dom("kite-snap-died").save(os.path.join(folder, "state.save"))      # where the app died
    assert m.state("kite-snap-died") != "running"
    assert store.list() == []
    assert m.state("kite-snap-died") == "running"                          # its memory came back
    assert not os.path.exists(os.path.join(folder, "state.save"))         # and is not used twice
    m.force_off("kite-snap-died")
    assert store.list() == [] and not os.path.exists(folder)              # cleaned once it is off
    m.delete("kite-snap-died")


def test_no_recovery_while_a_take_holds_the_lock(tmp):
    """A take or revert in one thread: list() in another never recovers
    (deletes) its half-made snapshot."""
    if not _ready():
        return
    m, disk = _machine(tmp, "kite-snap-busy")
    store = m.snapshots("kite-snap-busy")
    folder = os.path.join(store.folder, "20260103-000000-abcdef")
    os.makedirs(folder)
    with open(os.path.join(folder, "meta.json"), "w") as f:
        json.dump({"id": "20260103-000000-abcdef", "status": "making", "disks": [disk]}, f)
    lock = store._lock()
    try:
        assert m.snapshots("kite-snap-busy").list() == []
        assert os.path.isdir(folder)                                       # left alone
    finally:
        store._unlock(lock)
    assert store.list() == [] and not os.path.exists(folder)
    m.delete("kite-snap-busy")


def test_a_revert_that_fails_is_not_repeated_behind_the_persons_back(tmp):
    """Left behind, the marker made every look at the snapshots put the disks
    back again, over what was done on the machine since."""
    if not _ready():
        return
    m, disk = _machine(tmp, "kite-snap-fail")
    store = m.snapshots("kite-snap-fail")
    snap = store.take("One")
    marker = os.path.join(store.folder, "reverting")
    aside = disk + ".away"
    os.rename(disk, aside)                                          # the disk is missing: nothing is touched
    try:
        store.revert(snap["id"])
    except virt.Error as e:
        assert "missing" in str(e)
    else:
        raise AssertionError("it said nothing")
    os.rename(aside, disk)
    assert not os.path.exists(marker)
    real, calls = store._revert, []

    def fails(meta, step):
        calls.append(meta["id"])
        raise virt.Error("no room")
    store._revert = fails
    try:
        store.revert(snap["id"])
    except virt.Error:
        pass
    assert calls and not os.path.exists(marker)
    # after a crash half-way it is finished once, and only while the machine is off
    for running in (False, True):
        del calls[:]
        with open(marker, "w") as f:
            f.write(snap["id"])
        if running:
            m.start("kite-snap-fail")
        store.list()
        store.list()
        assert calls == ([] if running else [snap["id"]]) and not os.path.exists(marker)
    m.force_off("kite-snap-fail")
    # the machine cannot be asked: nothing was tried, so the marker waits
    with open(marker, "w") as f:
        f.write(snap["id"])
    asked = store._dom

    def silent():
        raise virt.Error("no libvirt")
    store._dom = silent
    store._finish_revert()
    assert os.path.exists(marker) and calls == []
    store._dom = asked
    # started before anyone looked: the revert is finished first, never after
    tried, plain = [], snapshots.Store._revert
    snapshots.Store._revert = lambda _self, meta, _step: tried.append((meta["id"], m.state("kite-snap-fail")))
    try:
        m.start("kite-snap-fail")
    finally:
        snapshots.Store._revert = plain
    assert [t[0] for t in tried] == [snap["id"]] and tried[0][1] != "running"
    assert m.state("kite-snap-fail") == "running" and not os.path.exists(marker)
    m.force_off("kite-snap-fail")
    store._revert = real
    store.revert(snap["id"])
    m.delete("kite-snap-fail")
