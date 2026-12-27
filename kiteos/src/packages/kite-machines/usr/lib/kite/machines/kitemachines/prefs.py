"""Machines' own settings: ~/.config/kite/machines.json (no GTK).

    load()            -> dict with every key in DEFAULTS
    save(prefs)       write it (atomically)
    path()            where it lives
"""
import json
import os

DEFAULTS = {
    # "podman" or "docker": which container engine the app (and the docker
    # command's context, when kite_context is True) talks to.
    "engine": "podman",
    # True: the docker CLI's current context is kite-podman / kite-docker,
    # set by the app; False: the person chose their own context, left alone.
    "kite_context": True,
    # Battery saver (/run/kite/power = saving): pause running VMs, stop
    # running containers; both started again when it ends.
    "saver_pause_vms": False,
    "saver_stop_containers": False,
    # Containers with a restart policy start again at sign-in
    # (podman-restart.service).
    "start_at_signin": False,
    # The VM page's view: "tiles" or "list".
    "vm_view": "tiles",
    # Where new VM disks go (empty: the libvirt session default,
    # ~/.local/share/libvirt/images).
    "vm_folder": "",
    # Show "Containers stopped/VMs paused for Battery saver" notifications.
    "notify_saver": True,
    # The tables' columns and order: {"containers": {"sort": "name", "down": False, "hidden": [...]}}.
    "tables": {},
    # What the Run dialog begins with: the most memory (bytes) and processors
    # a new container may take (0: no limit).
    "run_memory": 0,
    "run_cpus": 0.0,
    # The docker command's context was set up (or left alone) at first start.
    "context_done": False,
}


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "kite", "machines.json")


def load():
    prefs = dict(DEFAULTS)
    try:
        with open(path(), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            for key, value in data.items():
                if key in DEFAULTS and type(value) is type(DEFAULTS[key]):
                    prefs[key] = value
                elif key not in DEFAULTS:
                    prefs[key] = value              # kept for newer versions
    except (OSError, ValueError):
        pass
    return prefs


def save(prefs):
    target = path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prefs, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, target)
