"""Free up space: what can go, how much of each, and removing it (Docker Desktop's "Clean up")."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import engine, files, ui_dialog, util  # noqa: E402

# id, words, ticked, where client.df() says how much
CHOICES = (("containers", "Stopped containers", True, "containers"),
           ("dangling", "Untagged images (left over from pulls and builds)", True, None),
           ("images", "Every image no container uses, also those made on this computer", False, "images"),
           ("volumes", "Volumes no container uses, not even a stopped one. Their data is deleted", False, "volumes"),
           ("networks", "Networks no container is on", False, None),
           ("cache", "Build cache", True, "build_cache"))


def clean_dialog(ctx, client, after=None):
    dialog, box = ui_dialog.frame(ctx, "Free up space", "Choose what to remove. Running containers and what they use are kept.")
    checks = {}
    for key, words, on, _part in CHOICES:
        line = Gtk.Box(spacing=12)
        check = Gtk.CheckButton(active=on)
        check.add(kiteui.label(words, wrap=True))
        line.pack_start(check, True, True, 0)
        much = kiteui.label("", "kite-muted")
        much.set_valign(Gtk.Align.START)
        line.pack_end(much, False, False, 0)
        box.pack_start(line, False, False, 0)
        checks[key] = (check, much)
    checks["images"][0].connect("toggled", lambda c: checks["dangling"][0].set_sensitive(not c.get_active()))
    alive = {"on": True}

    def show(got):
        df, untagged = got
        if alive["on"]:
            for key, _words, _on, part in CHOICES:
                if part and df:
                    checks[key][1].set_text(util.size((df.get(part) or {}).get("reclaimable") or 0))
            checks["dangling"][1].set_text(util.size(untagged))

    def ask():
        images = client.images()
        return client.df(), sum(i.get("Size") or 0 for i in images if not [t for t in i.get("RepoTags") or [] if "<none>" not in t])
    ctx.run(ask, show, lambda _e: None)
    ok = ui_dialog.ask(dialog, "Remove", destructive=True)
    alive["on"] = False
    chosen = {k for k, (check, _m) in checks.items() if check.get_active()}
    dialog.destroy()
    if not ok or not chosen:
        return

    def work(say, box):
        freed, problems = 0, []
        files.clear_helpers(client, live=True)          # (a left-over one would hold its volume)
        # volumes before containers: a stopped container's volume (a database's data) is still in use and stays
        for key, words, call in (("volumes", "Removing volumes…", client.prune_volumes), ("containers", "Removing containers…", client.prune_containers),
                                 ("images", "Removing images…", lambda: client.prune_images(all=True)),
                                 ("dangling", "Removing untagged images…", lambda: client.prune_images(all=False)),
                                 ("networks", "Removing networks…", client.prune_networks), ("cache", "Removing the build cache…", client.prune_build_cache)):
            if key not in chosen or (key == "dangling" and "images" in chosen):
                continue
            box.check("Stopped; %s freed" % (util.size(freed) or "0 B"))
            say(words)
            try:
                freed += int((call() or {}).get("freed") or 0)
            except engine.EngineError as e:
                problems.append(str(e))
        if problems:
            raise engine.EngineError("%s freed, but: %s" % (util.size(freed) or "0 B", "; ".join(problems)))
        return freed

    def done(freed):
        ctx.toast("%s freed" % util.size(freed) if freed else "There was nothing to free")
        if after is not None:
            after()
    ui_dialog.job(ctx, "Freeing up space", work, done)
