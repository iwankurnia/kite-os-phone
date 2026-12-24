"""Machines > Overview: what runs now, what it takes on the disk, and the
quickest ways to start something.

Read once each time the page comes on screen (and after an action); nothing
listens or polls while it is shown: the Containers and Virtual machines pages
follow the engines live.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import util  # noqa: E402


def _get(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def container_name(c):
    names = c.get("Names") or []
    name = names[0] if names else c.get("Id", "")[:12]
    return name.lstrip("/")


def read_containers(client):
    """(version words, all containers, df dict or None); raises on failure."""
    version = client.version() or {}
    if isinstance(version, dict):
        words = "%s %s" % (version.get("name") or "Container engine", version.get("version") or "")
    else:
        words = str(version)
    items = client.containers(all=True)
    try:
        df = client.df()
    except Exception:                           # disk use is extra: the counts still show
        df = None
    return words.strip(), items, df


def df_sizes(df):
    """[(label, bytes, reclaimable bytes or None)] from the engine's /system/df
    (Docker's shape: LayersSize, Images, Containers, Volumes, BuildCache)."""
    if not isinstance(df, dict):
        return []
    out = []
    if "images" in df or "containers" in df:           # an already summarised dict
        for key, title in (("images", "Images"), ("containers", "Containers"), ("volumes", "Volumes"),
                           ("build_cache", "Build cache")):
            part = df.get(key)
            if isinstance(part, dict):
                out.append((title, part.get("size", 0), part.get("reclaimable")))
        return out
    images = df.get("Images") or []
    size = df.get("LayersSize") or sum(i.get("Size", 0) for i in images)
    unused = sum(i.get("Size", 0) for i in images if not i.get("Containers"))
    out.append(("Images", size, unused))
    containers = df.get("Containers") or []
    out.append(("Containers", sum(c.get("SizeRw", 0) or 0 for c in containers),
                sum(c.get("SizeRw", 0) or 0 for c in containers if c.get("State") != "running")))
    volumes = df.get("Volumes") or []
    out.append(("Volumes", sum((v.get("UsageData") or {}).get("Size", 0) or 0 for v in volumes),
                sum((v.get("UsageData") or {}).get("Size", 0) or 0 for v in volumes
                    if not (v.get("UsageData") or {}).get("RefCount"))))
    cache = df.get("BuildCache") or []
    if cache:
        out.append(("Build cache", sum(b.get("Size", 0) for b in cache), sum(b.get("Size", 0) for b in cache
                                                                            if not b.get("InUse"))))
    return out


class OverviewPage(Gtk.Box):
    def __init__(self, ctx):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.ctx = ctx
        self.body = None
        self.reading = False
        self.on_screen = False

    def shown(self):
        self.on_screen = True
        self.refresh()

    def hidden(self):
        self.on_screen = False

    # ---- reading ----
    def refresh(self):
        if self.reading:
            return
        self.reading = True
        ctx = self.ctx

        def work():
            result = {}
            try:
                result["ct"] = read_containers(ctx.containers())
            except Exception as e:
                result["ct_error"] = str(e) or type(e).__name__
            try:
                vms = ctx.vms()
                result["vms"] = list(vms.list())
                try:
                    result["vm_disk"] = vms.disk_usage()
                except Exception:
                    result["vm_disk"] = None
                kvm = getattr(vms, "kvm_available", None)
                result["kvm"] = kvm() if kvm else None
            except Exception as e:
                result["vm_error"] = str(e) or type(e).__name__
            return result

        def failed(e):
            self.reading = False
            self.ctx.toast(str(e))
        ctx.run(work, self.fill, failed)

    # ---- the page ----
    def fill(self, data):
        self.reading = False
        if self.body is not None:
            self.remove(self.body)
        children = [kiteui.page_title("Overview", "Containers and virtual machines on this computer")]
        children.append(self.quick_actions())
        # two equal cards side by side; one above the other in a narrow window
        tiles = Gtk.FlowBox(homogeneous=True, min_children_per_line=1, max_children_per_line=2,
                            selection_mode=Gtk.SelectionMode.NONE, column_spacing=16, row_spacing=16)
        for card in (self.containers_card(data), self.vms_card(data)):
            card.set_size_request(260, -1)
            tiles.add(card)
            card.get_parent().set_can_focus(False)
        children.append(tiles)
        running = self.running_card(data)
        if running is not None:
            children.append(kiteui.section_label("Running now"))
            children.append(running)
        disk = self.disk_card(data)
        if disk is not None:
            children.append(kiteui.section_label("Space used"))
            children.append(disk)
        self.body = kiteui.page(*children, width=860)
        self.pack_start(self.body, True, True, 0)
        self.body.show_all()

    def quick_actions(self):
        box = Gtk.Box(spacing=8)
        kiteui.add_class(box, "kite-machines-quick")
        for label, icon, page, kw in (
                ("Run a container", "media-playback-start-symbolic", "containers", {"action": "run"}),
                ("Open a compose file", "document-open-symbolic", "containers", {"action": "compose"}),
                ("New virtual machine", "list-add-symbolic", "vms", {"action": "new"}),
                ("Import from VMware", "kite-machines-pull-symbolic", "vms", {"action": "import"})):
            button = kiteui.pill_button(label, icon=icon)
            button.connect("clicked", lambda _b, p=page, k=kw: self.ctx.show_page(p, **k))
            box.pack_start(button, False, False, 0)
        return box

    def summary_card(self, icon, title, lines, button_label, page):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        head = Gtk.Box(spacing=10)
        head.pack_start(kiteui.icon_image(icon, 20), False, False, 0)
        head.pack_start(kiteui.label(title, "kite-machines-card-title"), False, False, 0)
        box.pack_start(head, False, False, 0)
        for text, cls in lines:
            box.pack_start(kiteui.label(text, cls, wrap=True), False, False, 0)
        button = kiteui.pill_button(button_label)
        button.set_halign(Gtk.Align.START)
        button.set_margin_top(6)
        button.connect("clicked", lambda _b: self.ctx.show_page(page))
        box.pack_end(button, False, False, 0)
        card = kiteui.card_box(box, padding=16)
        kiteui.add_class(card, "kite-machines-summary")
        return card

    def containers_card(self, data):
        if "ct_error" in data:
            return self.summary_card("kite-machines-container-symbolic", "Containers",
                                     [(data["ct_error"], "kite-muted")], "Open Containers", "containers")
        words, items, _df = data["ct"]
        running = sum(1 for c in items if c.get("State") == "running")
        projects = {(c.get("Labels") or {}).get("com.docker.compose.project") or
                    (c.get("Labels") or {}).get("io.podman.compose.project") for c in items} - {None}
        lines = [("%s running" % util.plural(running, "container") if running else "Nothing running",
                  "kite-machines-big"),
                 ("%d in all%s" % (len(items), ", %s" % util.plural(len(projects), "compose project")
                                   if projects else ""), "kite-muted"),
                 (words, "kite-muted")]
        return self.summary_card("kite-machines-container-symbolic", "Containers", lines, "Open Containers",
                                 "containers")

    def vms_card(self, data):
        if "vm_error" in data:
            return self.summary_card("kite-machines-vm-symbolic", "Virtual machines",
                                     [(data["vm_error"], "kite-muted")], "Open Virtual machines", "vms")
        vms = data.get("vms") or []
        running = sum(1 for v in vms if str(_get(v, "state", "")) in ("running", "paused"))
        lines = [("%s running" % util.plural(running, "machine") if running else "Nothing running",
                  "kite-machines-big"),
                 ("%d in all" % len(vms), "kite-muted")]
        kvm = data.get("kvm")
        if isinstance(kvm, tuple) and not kvm[0]:
            lines.append((kvm[1], "kite-warning-text"))
        return self.summary_card("kite-machines-vm-symbolic", "Virtual machines", lines,
                                 "Open Virtual machines", "vms")

    def running_card(self, data):
        rows = []
        for c in (data.get("ct") or (None, [], None))[1]:
            if c.get("State") != "running":
                continue
            ident = c.get("Id")
            open_button = kiteui.pill_button("Details")
            open_button.connect("clicked", lambda _b, i=ident: self.ctx.show_page("containers", container=i))
            rows.append(kiteui.Row(container_name(c), "Container · %s · %s" % (c.get("Image", ""),
                                                                               c.get("Status", "")),
                                   icon="kite-machines-container-symbolic", control=open_button))
        for v in data.get("vms") or []:
            state = str(_get(v, "state", ""))
            if state not in ("running", "paused"):
                continue
            name = _get(v, "name", "")
            screen = kiteui.pill_button("Open screen")
            screen.connect("clicked", lambda _b, n=name: self.ctx.open_console(n))
            rows.append(kiteui.Row(name, "Virtual machine · %s" % ("Paused" if state == "paused" else "Running"),
                                   icon="kite-machines-vm-symbolic", control=screen))
        if not rows:
            return None
        card = kiteui.Card()
        for row in rows:
            card.add_row(row)
        return card

    def disk_card(self, data):
        parts = []
        if "ct" in data:
            parts.extend(df_sizes(data["ct"][2]))
        if data.get("vm_disk") is not None:
            parts.append(("Virtual machine disks", data["vm_disk"], None))
        if not parts:
            return None
        card = kiteui.Card()
        reclaim = 0
        for title, size, free in parts:
            words = util.size(size) or "0 B"
            if free:
                words += " · %s not in use" % util.size(free)
                reclaim += free
            card.add_row(kiteui.Row(title, words))
        if "ct" in data:
            clean = kiteui.pill_button("Clean up…")
            clean.connect("clicked", lambda _b: self.clean_up())
            card.add_row(kiteui.Row("Remove what containers no longer use",
                                    ("Up to %s can be freed" % util.size(reclaim)) if reclaim else
                                    "Stopped containers, unused images, volumes and build cache",
                                    control=clean))
        return card

    # ---- clean up (Docker Desktop's "Clean up") ----
    def clean_up(self):
        dialog = Gtk.Dialog(title="Clean up", transient_for=self.ctx.window, modal=True)
        kiteui.dialog_look(dialog)
        area = dialog.get_content_area()
        area.set_spacing(10)
        area.pack_start(kiteui.label("Choose what to remove. Running containers and what they use are kept.",
                                     wrap=True), False, False, 0)
        choices = []
        for key, words, on in (("containers", "Stopped containers", True),
                               ("images", "Images no container uses", False),
                               ("dangling", "Untagged images (left over from builds)", True),
                               ("volumes", "Volumes no container uses, not even a stopped one (their data is deleted)", False),
                               ("cache", "Build cache", True)):
            check = Gtk.CheckButton(label=words, active=on)
            check.key = key
            area.pack_start(check, False, False, 0)
            choices.append(check)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        remove = dialog.add_button("Remove", Gtk.ResponseType.OK)
        kiteui.add_class(remove, "destructive-action")
        dialog.show_all()
        answer = dialog.run()
        chosen = {c.key for c in choices if c.get_active()}
        dialog.destroy()
        if answer != Gtk.ResponseType.OK or not chosen:
            return
        ctx = self.ctx

        def freed_of(result):
            if isinstance(result, dict):
                return int(result.get("freed") or result.get("SpaceReclaimed") or 0)
            try:
                return int(result or 0)
            except (TypeError, ValueError):
                return 0

        def work():
            client = ctx.containers()
            freed = 0
            # volumes before containers: a stopped container's volume (a
            # database's data) is still in use and stays
            if "volumes" in chosen:
                freed += freed_of(client.prune_volumes())
            if "containers" in chosen:
                freed += freed_of(client.prune_containers())
            if "images" in chosen:
                freed += freed_of(client.prune_images(all=True))
            elif "dangling" in chosen:
                freed += freed_of(client.prune_images(all=False))
            if "cache" in chosen and hasattr(client, "prune_build_cache"):
                try:
                    freed += freed_of(client.prune_build_cache())
                except Exception:               # Podman may not keep a build cache
                    pass
            return freed

        def done(freed):
            ctx.toast("Cleaned up: %s freed." % util.size(freed) if freed else "Cleaned up: nothing to free.")
            GLib.idle_add(lambda: (self.on_screen and self.refresh(), False)[1])

        ctx.run(work, done, lambda e: ctx.toast("Clean up failed: %s" % e))
