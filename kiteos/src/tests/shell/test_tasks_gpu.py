"""Task Manager's GPU figures (kite-tasks): DRM fdinfo of i915, amdgpu and xe
read from a fake /proc, the chips from a fake /sys and udev database. Each
client is counted once, engines with a capacity of two are halved, use is
worked out between two readings, and processes that cannot be looked at
(another user's) or have gone are handled. No GPU or display needed."""
import importlib.machinery
import importlib.util
import os

import pytest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
KT = os.path.join(REPO, "packages", "kite-shell", "usr", "bin", "kite-tasks")

I915 = """pos:\t0
flags:\t02100002
mnt_id:\t26
ino:\t361
drm-driver:\ti915
drm-client-id:\t{id}
drm-pdev:\t0000:00:02.0
drm-total-system0:\t157484 KiB
drm-shared-system0:\t{shared}
drm-active-system0:\t0
drm-resident-system0:\t{resident}
drm-purgeable-system0:\t884 KiB
drm-total-stolen-system0:\t0
drm-resident-stolen-system0:\t0
drm-engine-render:\t{render} ns
drm-engine-copy:\t0 ns
drm-engine-video:\t{video} ns
drm-engine-capacity-video:\t2
drm-engine-video-enhance:\t0 ns
"""

AMDGPU = """pos:\t0
flags:\t02100002
drm-driver:\tamdgpu
drm-client-id:\t7
drm-pdev:\t0000:03:00.0
pasid:\t32770
drm-memory-vram:\t102400 KiB
drm-memory-gtt:\t2048 KiB
drm-memory-cpu:\t0 KiB
drm-engine-gfx:\t{gfx} ns
drm-engine-compute:\t0 ns
drm-engine-dma:\t0 ns
drm-engine-dec:\t0 ns
drm-engine-enc:\t{enc} ns
drm-engine-enc_1:\t{enc1} ns
"""

XE = """pos:\t0
drm-driver:\txe
drm-client-id:\t12
drm-pdev:\t0000:00:02.0
drm-total-system:\t20 MiB
drm-resident-system:\t20 MiB
drm-total-vram0:\t1 GiB
drm-resident-vram0:\t512 MiB
drm-cycles-rcs:\t{rcs}
drm-total-cycles-rcs:\t{total}
drm-cycles-vcs:\t{vcs}
drm-total-cycles-vcs:\t{total}
drm-engine-capacity-vcs:\t2
drm-cycles-bcs:\t0
drm-total-cycles-bcs:\t{total}
"""


def i915(cid=83, render=0, video=0, resident="156876 KiB", shared="69696 KiB"):
    return I915.format(id=cid, render=render, video=video, resident=resident, shared=shared)


def load():
    loader = importlib.machinery.SourceFileLoader("kite_tasks_gpu_test", KT)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    kt = importlib.util.module_from_spec(spec)
    loader.exec_module(kt)
    return kt


class World:
    def __init__(self, root):
        self.root = str(root)
        self.proc = os.path.join(self.root, "proc")
        self.sys = os.path.join(self.root, "sys")
        self.udev = os.path.join(self.root, "udev")
        os.makedirs(self.proc)

    def chip(self, card, slot, driver, vendor, model=None, vendor_db="", render=None, extra=None):
        """A graphics chip: /sys/class/drm/cardN (and renderD) -> its device."""
        dev = os.path.join(self.sys, "devices", "pci0000:00", slot)
        os.makedirs(os.path.join(dev, "power"), exist_ok=True)
        drivers = os.path.join(self.sys, "bus", "pci", "drivers", driver)
        os.makedirs(drivers, exist_ok=True)
        os.makedirs(os.path.join(self.sys, "bus", "pci"), exist_ok=True)
        if not os.path.lexists(os.path.join(dev, "driver")):
            os.symlink(drivers, os.path.join(dev, "driver"))
            os.symlink(os.path.join(self.sys, "bus", "pci"), os.path.join(dev, "subsystem"))
        with open(os.path.join(dev, "vendor"), "w") as f:
            f.write(vendor + "\n")
        with open(os.path.join(dev, "power", "runtime_status"), "w") as f:
            f.write("active\n")
        for name in [card] + ([render] if render else []):
            d = os.path.join(self.sys, "class", "drm", name)
            os.makedirs(d)
            os.symlink(dev, os.path.join(d, "device"))
        os.makedirs(os.path.join(self.sys, "class", "drm", card + "-eDP-1"), exist_ok=True)   # a connector
        if model:
            os.makedirs(os.path.join(self.udev, "data"), exist_ok=True)
            with open(os.path.join(self.udev, "data", "+pci:" + slot), "w") as f:
                f.write("I:1\nE:ID_VENDOR_FROM_DATABASE=%s\nE:ID_MODEL_FROM_DATABASE=%s\n" % (vendor_db, model))
        for rel, text in (extra or {}).items():
            path = os.path.join(self.sys, "class", "drm", card, rel) if not rel.startswith("device/") else \
                os.path.join(dev, rel[7:])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as f:
                f.write(text)
        return dev

    def process(self, pid, files=None, readable=True):
        """A process with open files: {fd: (target, fdinfo text)}."""
        base = os.path.join(self.proc, str(pid))
        os.makedirs(os.path.join(base, "fdinfo"))
        if readable:
            os.makedirs(os.path.join(base, "fd"))
        for fd, (target, text) in (files or {}).items():
            self.open(pid, fd, target, text)

    def open(self, pid, fd, target, text):
        base = os.path.join(self.proc, str(pid))
        os.symlink(target, os.path.join(base, "fd", str(fd)))
        with open(os.path.join(base, "fdinfo", str(fd)), "w") as f:
            f.write(text)

    def write(self, pid, fd, text):
        with open(os.path.join(self.proc, str(pid), "fdinfo", str(fd)), "w") as f:
            f.write(text)

    def close(self, pid, fd):
        os.unlink(os.path.join(self.proc, str(pid), "fd", str(fd)))
        os.unlink(os.path.join(self.proc, str(pid), "fdinfo", str(fd)))


@pytest.fixture
def world(tmp_path, monkeypatch):
    w = World(tmp_path)
    monkeypatch.setenv("KITE_PROC", w.proc)
    monkeypatch.setenv("KITE_SYS", w.sys)
    monkeypatch.setenv("KITE_UDEV", w.udev)
    monkeypatch.setenv("KITE_POWER_STATE", os.path.join(w.root, "power"))
    return w


def intel(w):
    return w.chip("card0", "0000:00:02.0", "i915", "0x8086", "TigerLake-LP GT2 [Iris Xe Graphics]",
                  "Intel Corporation", render="renderD128")


# ------------------------------------------------------------------ fdinfo --
def test_parse_i915():
    kt = load()
    c = kt.parse_fdinfo(i915(render=63132024644))
    assert c["driver"] == "i915" and c["id"] == "83" and c["pdev"] == "0000:00:02.0"
    assert c["engines"] == {"render": 63132024644, "copy": 0, "video": 0, "video-enhance": 0}
    assert c["capacity"] == {"video": 2} and c["cycles"] == {}
    assert c["memory"]["system0"]["resident"] == 156876 * 1024
    assert c["memory"]["system0"]["shared"] == 69696 * 1024
    assert c["memory"]["stolen-system0"]["resident"] == 0
    assert kt.client_memory(c) == (0, 156876 * 1024, 69696 * 1024)


def test_parse_amdgpu_with_the_older_memory_keys():
    kt = load()
    c = kt.parse_fdinfo(AMDGPU.format(gfx=5, enc=1, enc1=2))
    assert c["driver"] == "amdgpu" and c["pdev"] == "0000:03:00.0"
    assert c["engines"]["gfx"] == 5 and c["engines"]["enc_1"] == 2 and c["capacity"] == {}
    assert c["memory"]["vram"]["resident"] == 100 * 1024 * 1024
    ded, shared, _ = kt.client_memory(c)
    assert ded == 100 * 1024 * 1024 and shared == 2 * 1024 * 1024


def test_parse_xe_cycles():
    kt = load()
    c = kt.parse_fdinfo(XE.format(rcs=10, vcs=4, total=1000))
    assert c["engines"] == {}
    assert c["cycles"] == {"rcs": (10, 1000), "vcs": (4, 1000), "bcs": (0, 1000)}
    assert c["capacity"] == {"vcs": 2}
    # total-cycles keys are not memory regions
    assert set(c["memory"]) == {"system", "vram0"}
    assert kt.client_memory(c)[0] == 512 * 1024 * 1024


def test_not_a_drm_client():
    kt = load()
    assert kt.parse_fdinfo("pos:\t0\nflags:\t02\nmnt_id:\t26\nino:\t5\n") is None
    assert kt.parse_fdinfo("") is None


def test_sizes():
    kt = load()
    assert kt.fdinfo_size("157484 KiB") == 157484 * 1024
    assert kt.fdinfo_size("24 MiB") == 24 << 20
    assert kt.fdinfo_size("2 GiB") == 2 << 30
    assert kt.fdinfo_size("0") == 0 and kt.fdinfo_size("4096") == 4096 and kt.fdinfo_size("") == 0


def test_engine_names_as_windows():
    kt = load()
    assert [kt.engine_label(n) for n in ("render", "gfx", "rcs", "copy", "dma", "video", "dec", "vcs",
                                         "video-enhance", "vecs", "enc_1", "compute", "fragment")] == [
        "3D", "3D", "3D", "Copy", "Copy", "Video", "Video", "Video", "Video Enhance", "Video Enhance",
        "Video Encode", "Compute", "Fragment"]
    assert list(kt.by_label({"video-enhance": 1, "copy": 2, "render": 3, "video": 4})) == [
        "3D", "Copy", "Video", "Video Enhance"]
    # amdgpu's two encode rings under one name: the busier one
    assert kt.by_label({"enc": 10.0, "enc_1": 30.0}) == {"Video Encode": 30.0}


def test_busiest_and_combine():
    kt = load()
    a = {("0000:00:02.0", "render"): 30.0, ("0000:00:02.0", "video"): 10.0}
    b = {("0000:00:02.0", "render"): 80.0, ("0000:00:02.0", "copy"): 5.0}
    both = kt.combine(a, b, None)
    assert both[("0000:00:02.0", "render")] == 100.0          # at most 100 %
    assert kt.busiest(both) == (100.0, "0000:00:02.0", "3D")
    assert kt.busiest({("0000:00:02.0", "video"): 12.0, ("0000:00:02.0", "render"): 3.0})[2] == "Video"
    assert kt.busiest({}) == (0.0, None, "")


def test_cells():
    kt = load()
    one = [{"slot": "0000:00:02.0"}]
    two = one + [{"slot": "0000:01:00.0"}]
    assert kt.gpu_cell(None) == "—" and kt.gpu_cell(0.0) == "0.0%" and kt.gpu_cell(12.34) == "12.3%"
    assert kt.gpu_engine_cell(5.0, "0000:00:02.0", "3D", one) == "3D"
    assert kt.gpu_engine_cell(5.0, "0000:01:00.0", "Video", two) == "GPU 1 - Video"
    assert kt.gpu_engine_cell(0.0, None, "", two) == "" and kt.gpu_engine_cell(None, None, "", one) == ""
    assert kt.gpu_freq_text(None) == "—" and kt.gpu_freq_text(0) == "idle" and kt.gpu_freq_text(817) == "817 MHz"


# ------------------------------------------------------------------- chips --
def test_chips_from_sys_and_udev(world):
    intel(world)
    world.chip("card1", "0000:01:00.0", "nvidia", "0x10de", "GA107M [GeForce RTX 3050 Mobile]",
               "NVIDIA Corporation", render="renderD129")
    kt = load()
    chips = kt.gpus()
    assert [(g["slot"], g["driver"], g["name"]) for g in chips] == [
        ("0000:00:02.0", "i915", "Intel Iris Xe Graphics"),
        ("0000:01:00.0", "nvidia", "NVIDIA GeForce RTX 3050 Mobile")]
    assert chips[0]["key"] == "gpu:0000:00:02.0"


def test_frame_buffers_are_not_chips(world):
    world.chip("card0", "simple-framebuffer.0", "simpledrm", "")
    kt = load()
    assert kt.gpus() == []


def test_no_gpu_at_all(world):
    kt = load()
    assert kt.gpus() == []
    world.process(10, {3: ("/dev/null", "pos:\t0\n")})
    s = kt.GpuSampler()
    s.sample({10: 1}, now=1.0)
    s.sample({10: 1}, now=2.0)
    assert s.devices == [] and s.pid_engines == {} and s.engines == {}


def test_names_without_the_database():
    kt = load()
    assert kt.gpu_name("0x1002", "Rembrandt [Radeon 680M]", "Advanced Micro Devices, Inc. [AMD/ATI]",
                       "amdgpu") == "AMD Radeon 680M"
    assert kt.gpu_name("0x8086", "", "", "i915") == "Intel graphics"
    assert kt.gpu_name("0x1b36", "", "Red Hat, Inc.", "virtio_gpu") == "Red Hat graphics"
    assert kt.gpu_name("0x1b36", "Virtio 1.0 GPU", "Red Hat, Inc.", "virtio_gpu") == "Red Hat Virtio 1.0 GPU"
    assert kt.gpu_name("", "", "", "mystery") == "Graphics (mystery)"
    assert kt.gpu_name("0x10de", "NVIDIA GeForce GT 1030", "", "nouveau") == "NVIDIA GeForce GT 1030"


def test_frequency(world):
    intel(world)
    world.chip("card1", "0000:03:00.0", "amdgpu", "0x1002",
               extra={"device/pp_dpm_sclk": "0: 500Mhz\n1: 1800Mhz *\n2: 2200Mhz\n",
                      "device/gpu_busy_percent": "37\n", "device/mem_info_vram_used": "1048576\n",
                      "device/mem_info_vram_total": "4294967296\n"})
    gt = os.path.join(world.sys, "class", "drm", "card0", "gt", "gt0")
    os.makedirs(gt)
    for name, v in (("rps_act_freq_mhz", "0"), ("rps_max_freq_mhz", "817"), ("rps_RP0_freq_mhz", "1300")):
        with open(os.path.join(gt, name), "w") as f:
            f.write(v + "\n")
    kt = load()
    igpu, dgpu = kt.gpus()
    assert kt.gpu_freq(igpu) == (0, 817, 1300)                 # resting; capped by Battery saver
    assert kt.gpu_freq(dgpu) == (1800, 2200, 2200)
    assert kt.gpu_device_figures(dgpu) == {"busy": 37, "vram_used": 1048576, "vram_total": 4294967296}
    assert kt.gpu_device_figures(igpu) == {}


def test_a_sleeping_chip_is_left_alone(world):
    dev = world.chip("card1", "0000:01:00.0", "nvidia", "0x10de")
    kt = load()
    g = kt.gpus()[0]
    assert kt.gpu_awake(g)
    with open(os.path.join(dev, "power", "runtime_status"), "w") as f:
        f.write("suspended\n")
    assert not kt.gpu_awake(g)


# ----------------------------------------------------------------- sampling --
def test_use_between_two_readings(world):
    intel(world)
    world.process(100, {11: ("/dev/dri/card0", i915(cid=82)), 13: ("/dev/dri/renderD128", i915(cid=83)),
                        14: ("/dev/dri/renderD128", i915(cid=83)), 20: ("socket:[1]", "pos:\t0\n")})
    world.process(200, {19: ("/dev/dri/renderD128", i915(cid=107))})
    kt = load()
    s = kt.GpuSampler()
    procs = {100: 5, 200: 6}
    s.sample(procs, now=10.0)
    assert s.pid_engines == {} and s.interval == 0.0          # one reading: nothing to compare yet
    # wayfire's client 83 is open twice (fds 13 and 14): read once
    assert sorted(n for n, _k, _s in s.files[100]["fds"]) == ["11", "13"]
    world.write(100, 13, i915(cid=83, render=500_000_000))     # 0.5 s busy in 2 s: 25 %
    world.write(100, 14, i915(cid=83, render=500_000_000))
    world.write(200, 19, i915(cid=107, render=1_000_000_000, video=2_000_000_000))  # video: 2 engines
    s.sample(procs, now=12.0)
    assert s.interval == 2.0
    slot = "0000:00:02.0"
    assert s.pid_engines[100][(slot, "render")] == pytest.approx(25.0)
    assert s.pid_engines[200][(slot, "render")] == pytest.approx(50.0)
    assert s.pid_engines[200][(slot, "video")] == pytest.approx(50.0)     # 2 s of 4 engine-seconds
    assert s.engines[slot]["render"] == pytest.approx(75.0)
    assert s.engines[slot]["copy"] == 0.0 and "video-enhance" in s.engines[slot]
    assert kt.busiest(s.pid_engines[200]) == (pytest.approx(50.0), slot, "3D")
    assert s.users[slot] == {100, 200} and slot in s.reporting
    assert s.readable(100) and s.readable(200)


def test_overall_use_stops_at_100(world):
    intel(world)
    world.process(1, {3: ("/dev/dri/renderD128", i915(cid=1))})
    world.process(2, {3: ("/dev/dri/renderD128", i915(cid=2))})
    kt = load()
    s = kt.GpuSampler()
    s.sample({1: 1, 2: 1}, now=0.0)
    world.write(1, 3, i915(cid=1, render=900_000_000))
    world.write(2, 3, i915(cid=2, render=900_000_000))
    s.sample({1: 1, 2: 1}, now=1.0)
    assert s.engines["0000:00:02.0"]["render"] == 100.0


def test_a_client_shared_by_two_processes_counts_once(world):
    """A forked child keeps its parent's open file: the same client."""
    intel(world)
    world.process(300, {5: ("/dev/dri/renderD128", i915(cid=9))})
    world.process(301, {5: ("/dev/dri/renderD128", i915(cid=9))})
    kt = load()
    s = kt.GpuSampler()
    s.sample({300: 1, 301: 1}, now=0.0)
    for pid in (300, 301):
        world.write(pid, 5, i915(cid=9, render=400_000_000))
    s.sample({300: 1, 301: 1}, now=1.0)
    assert s.engines["0000:00:02.0"]["render"] == pytest.approx(40.0)
    assert list(s.pid_engines) == [300]                      # the first process has it


def test_xe_and_amdgpu_use(world):
    world.chip("card0", "0000:00:02.0", "xe", "0x8086", render="renderD128")
    world.chip("card1", "0000:03:00.0", "amdgpu", "0x1002", render="renderD129")
    world.process(400, {4: ("/dev/dri/renderD128", XE.format(rcs=0, vcs=0, total=1000)),
                        5: ("/dev/dri/renderD129", AMDGPU.format(gfx=0, enc=0, enc1=0))})
    kt = load()
    s = kt.GpuSampler()
    s.sample({400: 1}, now=0.0)
    world.write(400, 4, XE.format(rcs=300, vcs=500, total=2000))        # 1000 cycles went by
    world.write(400, 5, AMDGPU.format(gfx=250_000_000, enc=0, enc1=100_000_000))
    s.sample({400: 1}, now=1.0)
    e = s.pid_engines[400]
    assert e[("0000:00:02.0", "rcs")] == pytest.approx(30.0)
    assert e[("0000:00:02.0", "vcs")] == pytest.approx(25.0)             # capacity 2
    assert e[("0000:03:00.0", "gfx")] == pytest.approx(25.0)
    assert kt.by_label(s.engines["0000:03:00.0"])["Video Encode"] == pytest.approx(10.0)
    assert s.memory["0000:00:02.0"]["dedicated"] == 512 << 20
    assert s.memory["0000:03:00.0"]["dedicated"] == 100 << 20


def test_chip_found_without_pdev(world):
    """Older kernels have no drm-pdev: the file's device node says which chip."""
    intel(world)
    world.chip("card1", "0000:03:00.0", "amdgpu", "0x1002", render="renderD129")
    text = AMDGPU.format(gfx=0, enc=0, enc1=0).replace("drm-pdev:\t0000:03:00.0\n", "")
    world.process(5, {7: ("/dev/dri/renderD129", text)})
    kt = load()
    s = kt.GpuSampler()
    s.sample({5: 1}, now=0.0)
    assert s.users == {"0000:03:00.0": {5}}


def test_shared_buffers_counted_once(world):
    intel(world)
    # the compositor holds every window's buffer (shared); the app its own
    world.process(60, {3: ("/dev/dri/renderD128", i915(cid=1, resident="100 MiB", shared="40 MiB"))})
    world.process(70, {3: ("/dev/dri/renderD128", i915(cid=2, resident="50 MiB", shared="30 MiB"))})
    kt = load()
    s = kt.GpuSampler()
    s.sample({60: 1, 70: 1}, now=0.0)
    # private 60 + 20, the shared ones once (the largest set): 40
    assert s.memory["0000:00:02.0"] == {"dedicated": 0, "shared": 120 << 20}


def test_other_users_processes_are_skipped(world):
    intel(world)
    world.process(1, readable=False)                          # /proc/1/fd cannot be listed
    world.process(2, {3: ("/dev/dri/renderD128", i915(cid=5))})
    kt = load()
    s = kt.GpuSampler()
    s.sample({1: 1, 2: 1}, now=0.0)
    s.sample({1: 1, 2: 1}, now=1.0)
    assert not s.readable(1) and s.readable(2) and not s.readable(99)
    assert s.files[1]["denied"]


def test_processes_come_and_go(world):
    intel(world)
    world.process(10, {3: ("/dev/dri/renderD128", i915(cid=1))})
    kt = load()
    s = kt.GpuSampler()
    s.sample({10: 1}, now=0.0)
    world.process(11, {4: ("/dev/dri/renderD128", i915(cid=2))})
    s.sample({11: 1}, now=1.0)                                # 10 ended, 11 is new
    assert 10 not in s.files and 11 in s.files
    assert s.pid_engines == {}                                # 11's first reading
    world.write(11, 4, i915(cid=2, render=100_000_000))
    s.sample({11: 1}, now=2.0)
    assert s.pid_engines[11][("0000:00:02.0", "render")] == pytest.approx(10.0)
    # the same number, another process (a new start time): looked at afresh
    s.sample({11: 99}, now=3.0)
    assert s.files[11]["start"] == 99 and s.files[11]["looks"] == 1


def test_new_and_closed_files_are_noticed(world):
    intel(world)
    world.process(10, {3: ("/dev/dri/renderD128", i915(cid=1))})
    kt = load()
    s = kt.GpuSampler(rescan=10.0, rescan_idle=30.0, second_look=3.0)
    s.sample({10: 1}, now=0.0)
    assert [k[2] for _n, k, _s in s.files[10]["fds"]] == ["1"]
    # a video starts: a new client; noticed at the next look, not at every tick
    world.open(10, 8, "/dev/dri/renderD128", i915(cid=2))
    s.sample({10: 1}, now=1.0)
    assert len(s.files[10]["fds"]) == 1
    s.sample({10: 1}, now=16.0)                               # 0.5 to 1.5 times 10 s later
    assert sorted(k[2] for _n, k, _s in s.files[10]["fds"]) == ["1", "2"]
    # a file closed: looked at again at once
    world.close(10, 3)
    s.sample({10: 1}, now=17.0)
    assert [k[2] for _n, k, _s in s.files[10]["fds"]] == ["2"]
    # the number reused by another client
    world.close(10, 8)
    world.open(10, 8, "/dev/dri/renderD128", i915(cid=3))
    s.sample({10: 1}, now=18.0)
    assert [k[2] for _n, k, _s in s.files[10]["fds"]] == ["3"]


def test_a_process_just_started_gets_a_second_look(world):
    intel(world)
    kt = load()
    s = kt.GpuSampler(rescan=10.0, rescan_idle=30.0, second_look=3.0)
    s.sample({}, now=0.0)
    world.process(20)                                         # no chip file yet
    s.sample({20: 1}, now=1.0)
    world.open(20, 5, "/dev/dri/renderD128", i915(cid=4))     # its window appears
    s.sample({20: 1}, now=1.0 + 4.5)                          # within 1.5 to 4.5 s
    assert len(s.files[20]["fds"]) == 1


def test_gpu_report_runs(world, monkeypatch):
    intel(world)
    kt = load()
    monkeypatch.setattr(kt.time, "sleep", lambda s: None)
    kt.gpu_report()                                           # no processes, no error
