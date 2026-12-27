"""The rarer things to do with a container: the docker run command that makes it again, its limits,
an image of it as it is now, its files as an archive. PAGE is the Containers page."""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, details, ui_dialog, util  # noqa: E402

MEMORY = ((0, "No limit"), (128, "128 MB"), (256, "256 MB"), (512, "512 MB"), (1024, "1 GB"), (2048, "2 GB"), (4096, "4 GB"),
          (8192, "8 GB"), (16384, "16 GB"))


def copy_run(page, row):
    client = page.client

    def work():
        info = client.container(row["id"])
        try:
            image = client.image(info.get("Image") or row["image_full"])
        except Exception:                       # noqa: BLE001 (its image was deleted: the whole command then)
            image = None
        return details.run_command(info, image, cpus_here=page.totals.host.get("cpus") or 0)
    page.ctx.run(work, lambda text: page.copy(text, "Copied the docker run command"), lambda e: page.ctx.toast(str(e)))


def memory_choice(value):
    """A drop-down of usual sizes; a container's own unusual one is in it too. VALUE in bytes."""
    combo = Gtk.ComboBoxText()
    sizes = dict((mb << 20, words) for mb, words in MEMORY)
    if value and value not in sizes:
        sizes[value] = util.memory(value)
    for size in sorted(sizes):
        combo.append(str(size), sizes[size])
    combo.set_active_id(str(value or 0))
    kiteui.wheel_scrolls_page(combo)
    return combo


def cpu_choice(value, cpus):
    """Processors, by halves to begin with: VALUE 0 is no limit."""
    combo = Gtk.ComboBoxText()
    steps = [0, 0.5, 1, 1.5, 2] + [n for n in (3, 4, 6, 8, 12, 16, 24, 32) if n < cpus]
    steps = [s for s in steps if s < cpus or not s]
    if value and value not in steps:
        steps.append(value)
    for step in sorted(steps):
        combo.append("%g" % step, "No limit" if not step else "%g of %d processors" % (step, cpus) if cpus else "%g" % step)
    combo.set_active_id("%g" % (value or 0))
    kiteui.wheel_scrolls_page(combo)
    return combo


def restart_choice(value):
    combo = Gtk.ComboBoxText()
    for key, text in containers.RESTART_POLICIES:
        combo.append(key, text)
    combo.set_active_id(value or "no")
    return combo


def limits_dialog(page, row):
    client, ctx = page.client, page.ctx
    cpus = page.totals.host.get("cpus") or os.cpu_count() or 1

    def show(info):
        now = details.limits_of(info, cpus)
        dialog, box = ui_dialog.frame(ctx, "Limits of %s" % row["name"],
                                      "The most it may take of this computer. They hold from now on, without a restart.")
        memory = memory_choice(now["memory"])
        ui_dialog.field(box, "Memory", memory, "Over it the container is stopped.")
        cpu = cpu_choice(now["cpus"], cpus)
        ui_dialog.field(box, "Processors", cpu)
        restart = restart_choice(now["restart"])
        ui_dialog.field(box, "Start it again", restart)
        ok = ui_dialog.ask(dialog, "Save")
        wanted = {"memory": int(memory.get_active_id()), "cpus": float(cpu.get_active_id()), "restart": restart.get_active_id()}
        dialog.destroy()
        if ok and wanted != now:
            page.act(lambda: client.update(row["id"], **wanted), "Saved the limits of %s" % row["name"])
    ctx.run(lambda: client.container(row["id"]), show, lambda e: ctx.toast(str(e)))


def commit_dialog(page, row):
    client = page.client
    text = kiteui.ask_text(page.ctx.window, "Save %s as an image" % row["name"],
                           "A new image with everything the container wrote (not what is in its volumes). "
                           "Containers can be made from it.", ok="Save", value="%s-image:latest" % row["name"].lower()[:80])
    if not text:
        return
    try:
        name, version, digest = containers.parse_ref(text)
        if digest:
            raise ValueError("An image's name has no digest.")
        if name != name.lower():
            raise ValueError("An image's name is written in small letters.")
    except ValueError as e:
        page.ctx.toast(str(e))
        return

    def work(_say, box):
        box.hold()                              # (the engine cannot be stopped in it)
        return client.commit(row["id"], name, version)
    ui_dialog.job(page.ctx, "Saving %s as an image" % row["name"], work,
                  lambda ident: page.ctx.toast("Saved the image %s:%s" % (name, version), "Show",
                                               lambda: page.ctx.show_page("images", image=ident)))


def export(page, row):
    path = ui_dialog.save_as(page.ctx, "Export the files of %s" % row["name"], "%s.tar" % row["name"])
    if not path:
        return
    client = page.client
    ui_dialog.job(page.ctx, "Exporting %s" % row["name"], lambda _say, box: client.export(row["id"], path, box),
                  lambda _r: page.ctx.toast("Exported to %s" % os.path.basename(path), "Show", lambda: show_file(page.ctx, path)),
                  "Writing its files to %s…" % os.path.basename(path))


def show_file(ctx, path):
    from gi.repository import GLib
    ctx.open_uri(GLib.filename_to_uri(os.path.dirname(path), None))
