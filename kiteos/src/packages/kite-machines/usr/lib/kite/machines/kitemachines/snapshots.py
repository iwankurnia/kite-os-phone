"""Snapshots of a virtual machine, KiteOS Machines' own scheme (no GTK).

Not libvirt's snapshots: libvirt 11.2 and 11.3 (Debian 13) cannot revert
internal snapshots (fixed in 11.4, not in trixie), and its UEFI handling of
them is risky. A snapshot here is:

    every writable qcow2 disk   qemu-img snapshot -c kite-<id>   (internal,
                                inside the disk file, so nothing to lose)
    <folder>/nvram.fd           a copy of the UEFI variables
    <folder>/tpm/               a copy of the TPM's state (swtpm), if any
    <folder>/domain.xml         the machine's settings at that moment
    <folder>/state.save         its memory (virDomainSave), only when it was
                                running or paused: it is saved, the disks
                                are snapshotted while QEMU is gone, and it is
                                restored at once, so it carries on
    <folder>/meta.json          {id, name, description, created, has_state,
                                 was, disks: [paths], status}

<folder> is ~/.local/share/kite/machines/snapshots/<machine uuid>/<id>.

Revert: the machine stops (its current state is thrown away), every disk goes
back (qemu-img snapshot -a), the NVRAM, TPM state and settings come back, and
the memory is restored when there is one (the machine runs on from that
moment). Delete: qemu-img snapshot -d (through QEMU's monitor while the
machine runs, as qemu-img cannot write a disk QEMU holds) and the folder.

Crash-safe: meta.json says "status": "making" until the snapshot is whole and
"ready" after; a "reverting" file in the machine's folder names a revert that
has not finished. Store.recover() (run by list()) removes half-made snapshots
(their disk snapshots too) and finishes a broken revert, which is safe to
repeat. A take or revert holds an flock on <machine folder>/.lock for its whole
length, and recover() does nothing while anyone holds it (the lifecycle events
a take or revert causes make the page list snapshots in another thread). A
half-made snapshot whose memory was saved but never restored (the app killed
between the two) gives the machine its memory back before it is cleaned up:
the memory is never thrown away.

    store = Store(manager, name)
    store.supported()       -> (True, "") or (False, why)
    store.list()            -> [snapshot dicts, oldest first]
    store.take(name, description="", progress=None) -> dict
    store.revert(id)        store.delete(id)        store.delete_all()
"""
import fcntl
import json
import os
import shutil
import subprocess
import time
import uuid as uuid_mod

from . import virt, vmxml

PREFIX = "kite-"


def root():
    return os.path.join(virt.data_dir(), "snapshots")


def tpm_state_dir(uuid):
    return os.path.join(os.path.dirname(virt.config_dir()), "qemu", "swtpm", uuid)


class Store:
    def __init__(self, manager, name):
        self.m = manager
        self.lv = manager.libvirt
        self.name = name
        dom = manager._dom(name)
        self.uuid = dom.UUIDString()
        self.folder = os.path.join(root(), self.uuid)

    # ---- helpers ----
    def _dom(self):
        return self.m.conn().lookupByUUIDString(self.uuid)

    def _spec(self, dom=None):
        dom = dom or self._dom()
        return vmxml.parse(dom.XMLDesc(self.lv.VIR_DOMAIN_XML_INACTIVE | self.lv.VIR_DOMAIN_XML_SECURE))

    @staticmethod
    def _writable(spec):
        return [d for d in spec["disks"] if d.get("path") and not d.get("readonly") and not d.get("shareable")]

    def _snap_dir(self, snap_id):
        return os.path.join(self.folder, snap_id)

    @staticmethod
    def _write_meta(folder, meta):
        tmp = os.path.join(folder, "meta.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, os.path.join(folder, "meta.json"))

    @staticmethod
    def _read_meta(folder):
        try:
            with open(os.path.join(folder, "meta.json"), encoding="utf-8") as f:
                meta = json.load(f)
            return meta if isinstance(meta, dict) else None
        except (OSError, ValueError):
            return None

    def _lock(self, wait=True):
        """An flock on the machine's snapshot folder, or None when another
        take, revert or recovery holds it (and WAIT is False)."""
        os.makedirs(self.folder, exist_ok=True)
        fd = os.open(os.path.join(self.folder, ".lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except OSError:
            os.close(fd)
            if wait:
                raise
            return None
        return fd

    @staticmethod
    def _unlock(fd):
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def supported(self, spec=None):
        """Snapshots need every writable disk to be qcow2."""
        if not virt.have_qemu_img():
            return False, "qemu-img is not installed (package qemu-utils)."
        spec = spec or self._spec()
        disks = self._writable(spec)
        if not disks:
            return False, "The machine has no disk to snapshot."
        for d in disks:
            if (d.get("format") or "raw") != "qcow2":
                return False, ("Snapshots need qcow2 disks, and %s is %s: a %s file cannot hold "
                               "a snapshot inside it." % (os.path.basename(d["path"]),
                                                          d.get("format") or "raw", d.get("format") or "raw"))
        if spec.get("shared_folder"):
            return True, ("The shared folder is not part of a snapshot: its files stay as they are "
                          "when you revert.")
        return True, ""

    # ---- list ----
    def list(self):
        lock = self._lock(wait=False)
        if lock is not None:                    # never in the middle of a take or revert
            try:
                self.recover()
            finally:
                self._unlock(lock)
        out = []
        try:
            names = os.listdir(self.folder)
        except OSError:
            return out
        for snap_id in names:
            meta = self._read_meta(self._snap_dir(snap_id))
            if meta and meta.get("status") == "ready":
                out.append(meta)
        out.sort(key=lambda s: s.get("created", 0))
        return out

    def get(self, snap_id):
        meta = self._read_meta(self._snap_dir(snap_id))
        if not meta or meta.get("status") != "ready":
            raise virt.Error("That snapshot is gone.")
        return meta

    # ---- take ----
    def take(self, name=None, description="", progress=None):
        lock = self._lock()
        try:
            return self._take(name, description, progress)
        finally:
            self._unlock(lock)

    def _take(self, name, description, progress):
        dom = self._dom()
        spec = self._spec(dom)
        ok, why = self.supported(spec)
        if not ok:
            raise virt.Error(why)
        state = self.m.state_of(dom)
        if state in ("stopping", "saving", "starting"):
            raise virt.Error("Wait until the machine has finished %s." %
                             {"stopping": "shutting down", "saving": "saving", "starting": "starting"}[state])
        snap_id = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid_mod.uuid4().hex[:6]
        folder = self._snap_dir(snap_id)
        os.makedirs(folder)
        disks = [d["path"] for d in self._writable(spec)]
        meta = {"id": snap_id, "name": name or time.strftime("Snapshot %d %b %Y %H:%M"),
                "description": description or "", "created": time.time(), "has_state": False,
                "was": state, "disks": disks, "status": "making", "machine": self.name}
        self._write_meta(folder, meta)
        step = progress or (lambda _f, _t: None)
        state_file = os.path.join(folder, "state.save")
        try:
            if state in ("running", "paused"):
                step(0.05, "Saving the machine's memory")
                # said before the save: a crash from here on leaves a memory
                # file that recover() must give back to the machine
                meta["has_state"] = True
                self._write_meta(folder, meta)
                try:
                    dom.save(state_file)
                except self.lv.libvirtError as e:
                    raise virt.Error("Could not save the machine's memory: %s" % virt._msg(e))
            elif state == "suspended":
                saved = virt.managed_save_path(self.name)
                if not os.path.isfile(saved):
                    raise virt.Error("The machine's saved state could not be found: start it, then "
                                     "take the snapshot.")
                step(0.05, "Copying the machine's saved state")
                shutil.copyfile(saved, state_file)
                meta["has_state"] = True
            step(0.5, "Taking the disks' snapshot")
            done = []
            try:
                for path in disks:
                    virt._qemu_img("snapshot", "-c", PREFIX + snap_id, path)
                    done.append(path)
            except virt.Error:
                for path in done:
                    _try_delete_snapshot(path, PREFIX + snap_id)
                raise
            if spec.get("nvram") and os.path.isfile(spec["nvram"]):
                shutil.copyfile(spec["nvram"], os.path.join(folder, "nvram.fd"))
            tpm = tpm_state_dir(self.uuid)
            if spec.get("tpm") and os.path.isdir(tpm):
                shutil.copytree(tpm, os.path.join(folder, "tpm"), symlinks=True)
            with open(os.path.join(folder, "domain.xml"), "w", encoding="utf-8") as f:
                f.write(dom.XMLDesc(self.lv.VIR_DOMAIN_XML_INACTIVE | self.lv.VIR_DOMAIN_XML_SECURE))
            meta["status"] = "ready"
            self._write_meta(folder, meta)
        except BaseException:
            # the machine first: it must carry on whatever happened
            if meta["has_state"] and state != "suspended":
                self._restore_quietly(state_file)
            if self._memory_waiting(folder):
                # the machine is off and its memory is only in this folder:
                # keep it; recover() tries again (never thrown away)
                virt._log("snapshot %s kept: the machine's memory is in it" % snap_id)
            else:
                shutil.rmtree(folder, ignore_errors=True)
            raise
        if meta["has_state"] and state != "suspended":
            step(0.8, "Starting the machine again")
            try:
                self.m.conn().restore(state_file)
            except self.lv.libvirtError as e:
                raise virt.Error("The snapshot was taken, but the machine could not carry on: %s. "
                                 "Revert to the snapshot to bring it back." % virt._msg(e))
        step(1.0, "Done")
        return meta

    def _memory_waiting(self, folder):
        """True when FOLDER's state.save is the machine's only memory: a
        snapshot of a running machine that never finished, the machine off."""
        meta = self._read_meta(folder) or {}
        if not (meta.get("has_state") and meta.get("was") in ("running", "paused")):
            return False
        if not os.path.isfile(os.path.join(folder, "state.save")):
            return False
        try:
            return not self._dom().isActive()
        except self.lv.libvirtError:
            return False

    def _restore_quietly(self, state_file):
        if not os.path.isfile(state_file):
            return
        try:
            if not self._dom().isActive():
                self.m.conn().restore(state_file)
        except self.lv.libvirtError as e:
            virt._log("could not restore after a failed snapshot: %s" % virt._msg(e))

    # ---- revert ----
    def revert(self, snap_id, progress=None):
        lock = self._lock()
        try:
            meta = self.get(snap_id)
            step = progress or (lambda _f, _t: None)
            self._check_disks(meta)
            # The marker is for a crash half-way (recover() finishes the job).
            # A revert that fails says so and is over: left behind, the marker
            # made every look at the snapshots stop the machine and put the
            # disks back once more, over what was done on it since.
            marker = os.path.join(self.folder, "reverting")
            with open(marker, "w", encoding="utf-8") as f:
                f.write(snap_id)
            try:
                self._revert(meta, step)
            finally:
                _remove(marker)
            step(1.0, "Done")
        finally:
            self._unlock(lock)

    @staticmethod
    def _check_disks(meta):
        """Every disk is there and has the snapshot, before anything is
        touched: one disk put back and another not would be a broken machine."""
        tag = PREFIX + meta["id"]
        for path in meta["disks"]:
            if not os.path.isfile(path):
                raise virt.Error("The disk %s is missing, so the snapshot cannot come back." % path)
            if not _has_snapshot(path, tag):
                raise virt.Error("The disk %s does not have this snapshot any more, so it cannot come back." % path)

    def _revert(self, meta, step):
        folder = self._snap_dir(meta["id"])
        dom = self._dom()
        step(0.05, "Stopping the machine")
        try:
            if dom.isActive():
                dom.destroy()
            if dom.hasManagedSaveImage(0):
                dom.managedSaveRemove(0)
        except self.lv.libvirtError as e:
            raise virt.Error(virt._msg(e))
        step(0.3, "Putting the disks back")
        for path in meta["disks"]:
            virt._qemu_img("snapshot", "-a", PREFIX + meta["id"], path)
        step(0.6, "Putting the settings back")
        xml_path = os.path.join(folder, "domain.xml")
        if os.path.isfile(xml_path):
            with open(xml_path, encoding="utf-8") as f:
                xml = f.read()
            # the machine may have been renamed since: keep today's name
            xml = vmxml.set_name(xml, dom.name())
            try:
                dom = self.m.conn().defineXML(xml)
            except self.lv.libvirtError as e:
                raise virt.Error(virt._msg(e))
        spec = self._spec(dom)
        nvram = os.path.join(folder, "nvram.fd")
        if os.path.isfile(nvram) and spec.get("nvram"):
            os.makedirs(os.path.dirname(spec["nvram"]), exist_ok=True)
            shutil.copyfile(nvram, spec["nvram"])
        tpm_copy = os.path.join(folder, "tpm")
        if os.path.isdir(tpm_copy):
            tpm = tpm_state_dir(self.uuid)
            shutil.rmtree(tpm, ignore_errors=True)
            shutil.copytree(tpm_copy, tpm, symlinks=True)
        if meta.get("has_state"):
            step(0.8, "Bringing the machine's memory back")
            try:
                self.m.conn().restore(os.path.join(folder, "state.save"))
            except self.lv.libvirtError as e:
                raise virt.Error("The disks came back, but the machine's memory could not: %s" % virt._msg(e))

    # ---- delete ----
    def delete(self, snap_id):
        folder = self._snap_dir(snap_id)
        meta = self._read_meta(folder) or {"disks": []}
        self._delete_disk_snapshots(snap_id, meta.get("disks") or [])
        shutil.rmtree(folder, ignore_errors=True)

    def delete_all(self):
        for snap in self.list():
            self.delete(snap["id"])
        shutil.rmtree(self.folder, ignore_errors=True)

    def _delete_disk_snapshots(self, snap_id, disks, strict=True):
        tag = PREFIX + snap_id
        dom = self._dom()
        if dom.isActive():
            # QEMU holds the disks: ask it to drop the snapshot on all of them
            try:
                import libvirt_qemu
                out = libvirt_qemu.qemuMonitorCommand(dom, "delvm " + tag,
                                                      libvirt_qemu.VIR_DOMAIN_QEMU_MONITOR_COMMAND_HMP)
                if out and "rror" in out and "not found" not in out.lower():
                    raise virt.Error(out.strip())
                return
            except ImportError:
                raise virt.Error("Shut the machine down to delete this snapshot.")
            except self.lv.libvirtError as e:
                raise virt.Error(virt._msg(e))
        for path in disks:
            if os.path.isfile(path):
                ok = _try_delete_snapshot(path, tag)
                if not ok and strict and _has_snapshot(path, tag):
                    raise virt.Error("Could not delete the snapshot from %s." % path)

    # ---- crash recovery ----
    def before_start(self):
        """Finish a revert that a crash cut short before the machine starts:
        its disks may be half back, and done later it would go over what was
        done on the machine meanwhile."""
        if not os.path.isfile(os.path.join(self.folder, "reverting")):
            return
        lock = self._lock(wait=False)
        if lock is not None:
            try:
                self._finish_revert()
            finally:
                self._unlock(lock)

    def _finish_revert(self):
        marker = os.path.join(self.folder, "reverting")
        try:
            with open(marker, encoding="utf-8") as f:
                snap_id = f.read().strip()
        except FileNotFoundError:
            return
        try:
            active = self._dom().isActive()
        except (virt.Error, self.lv.libvirtError) as e:
            virt._log("an interrupted revert waits, the machine cannot be asked: %s" % e)
            return                              # nothing was tried: the next time
        try:
            meta = self._read_meta(self._snap_dir(snap_id)) if snap_id else None
            if meta and meta.get("status") == "ready":
                if active:
                    # started since: what is on its disks now is the person's
                    virt._log("an interrupted revert to %s is not finished: the machine is running" % snap_id)
                else:
                    self._check_disks(meta)
                    self._revert(meta, lambda _f, _t: None)
        except (virt.Error, OSError, self.lv.libvirtError) as e:
            virt._log("could not finish an interrupted revert: %s" % e)
        finally:
            _remove(marker)                     # tried once, never again and again

    def recover(self):
        self._finish_revert()
        try:
            names = os.listdir(self.folder)
        except OSError:
            return
        for snap_id in names:
            folder = self._snap_dir(snap_id)
            if not os.path.isdir(folder):
                continue
            meta = self._read_meta(folder)
            if meta is not None and meta.get("status") == "ready":
                continue
            if self._memory_waiting(folder):
                # the app died between saving the memory and restoring it:
                # the machine carries on from there first (its disks were not
                # changed: a snapshot inside them is only added)
                try:
                    self.m.conn().restore(os.path.join(folder, "state.save"))
                    os.remove(os.path.join(folder, "state.save"))     # used: never restored twice
                    virt._log("the machine's memory came back from half-made snapshot %s" % snap_id)
                except self.lv.libvirtError as e:
                    virt._log("half-made snapshot %s kept, its memory could not come back: %s"
                              % (snap_id, virt._msg(e)))
                    continue
            try:
                if self._dom().isActive() and meta and meta.get("disks"):
                    continue            # try again once the machine is off (its disks are held)
                self._delete_disk_snapshots(snap_id, (meta or {}).get("disks") or [], strict=False)
            except (virt.Error, self.lv.libvirtError) as e:
                virt._log("half-made snapshot %s: %s" % (snap_id, e))
                continue
            shutil.rmtree(folder, ignore_errors=True)


def _remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def _has_snapshot(path, tag):
    try:
        info = virt.img_info(path)
    except (virt.Error, ValueError, subprocess.SubprocessError):
        return False
    return any(s.get("name") == tag for s in info.get("snapshots") or [])


def _try_delete_snapshot(path, tag):
    try:
        virt._qemu_img("snapshot", "-d", tag, path)
        return True
    except virt.Error:
        return False
