"""The engine, at the foot of the side bar (Docker Desktop's bar at the bottom): whether it runs, what
runs in it, and its menu. It asks nobody: the pages tell what they hear (Context.tell)."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import engine, live, util  # noqa: E402


class Work(Gtk.Button):
    """A copy, an import or a download of a machine that goes on, above the engine on every page: a click
    shows it. Not there when nothing is under way."""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        kiteui.add_class(self, "flat", "kite-machines-foot")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.title = kiteui.label("", "kite-small", ellipsize=True)
        self.title.set_max_width_chars(12)      # (a long name must not widen the side bar, but have all of it)
        self.title.set_halign(Gtk.Align.FILL)
        self.bar = Gtk.ProgressBar()
        box.pack_start(self.title, False, False, 0)
        box.pack_start(self.bar, False, False, 0)
        self.add(box)
        box.show_all()
        self.set_no_show_all(True)
        self.connect("clicked", lambda _b: ctx.show_page("vms", action="task"))
        ctx.work_listeners.append(self.show_work)
        self.show_work(ctx.work)

    def show_work(self, tasks):
        if tasks:
            words = tasks[0].title if len(tasks) == 1 else "%d jobs: %s" % (len(tasks), tasks[0].title)
            if words != self.title.get_text():
                self.title.set_text(words)
                self.set_tooltip_text(words)
            self.bar.set_fraction(tasks[0].bar.get_fraction())
        self.set_visible(bool(tasks))


class Foot(Gtk.Button):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        kiteui.add_class(self, "flat", "kite-machines-foot")
        box = Gtk.Box(spacing=10)
        self.dot = Gtk.Box()
        self.dot.set_valign(Gtk.Align.CENTER)
        kiteui.add_class(self.dot, "kite-machines-dot")
        box.pack_start(self.dot, False, False, 0)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.title = kiteui.label("Container engine", "kite-machines-foot-title", ellipsize=True)
        self.sub = kiteui.label("", "kite-muted", "kite-small", ellipsize=True)
        words.pack_start(self.title, False, False, 0)
        words.pack_start(self.sub, False, False, 0)
        box.pack_start(words, True, True, 0)
        box.pack_end(kiteui.icon_image("view-more-symbolic", 16), False, False, 0)
        self.add(box)
        self.set_tooltip_text("The container engine")
        self.connect("clicked", lambda _b: self.menu())
        ctx.listeners.append(self.show_state)
        self.show_state(ctx.engine)

    def show_state(self, state):
        about = state.get("about") or {}
        on = state.get("on")
        self.title.set_text("%s %s" % (about.get("name") or "Container engine", about.get("version") or "") if on else "Container engine")
        context = self.dot.get_style_context()
        (context.add_class if on else context.remove_class)("running")
        if on is None:
            words = "Starts when it is needed"
        elif not on:
            words = "Not running"
        elif state.get("running") is None:
            words = "Ready"
        elif not state["running"]:
            words = "Nothing runs"
        else:
            words = "%s running" % util.plural(state["running"], "container")
            if state.get("cpu") is not None:
                words = "%d running · %s · %s" % (state["running"], live.percent(state["cpu"]), util.memory(state.get("mem") or 0))
        self.sub.set_text(words)

    def menu(self):
        from .ui_containers import menu_at
        state, ctx = self.ctx.engine, self.ctx
        on, some = bool(state.get("on")), bool(state.get("running"))
        menu_at(self, [
            ("Pause every container", lambda: self.all_do("pause"), on and some, "media-playback-pause-symbolic"),
            ("Resume every container", lambda: self.all_do("unpause"), on, "media-playback-start-symbolic"),
            ("Stop every container", lambda: self.all_do("stop"), on and some, "media-playback-stop-symbolic"),
            None,
            ("Restart the engine" if on else "Start the engine", self.restart, ctx.prefs.get("engine") == "podman", "view-refresh-symbolic"),
            ("Free up space…", lambda: ctx.show_page("overview", action="clean"), on, "kite-machines-clean-symbolic"),
            None,
            ("Engine settings", lambda: ctx.show_page("settings"), True, "preferences-system-symbolic")])

    def all_do(self, what):
        ctx = self.ctx

        def work():
            import concurrent.futures
            client = ctx.containers()
            wanted = "paused" if what == "unpause" else "running"
            rows = [c for c in client.containers() if (c.get("State") or "").lower() == wanted]
            call = getattr(client, what)

            def one(c):
                try:
                    call(c.get("Id"))
                except engine.EngineError as e:
                    return str(e)
                return None
            with concurrent.futures.ThreadPoolExecutor(6) as pool:
                return len(rows), [p for p in pool.map(one, rows) if p]

        def done(result):
            n, problems = result
            word = {"pause": "Paused", "unpause": "Resumed", "stop": "Stopped"}[what]
            ctx.toast(problems[0] if problems else "%s %s" % (word, util.plural(n, "container")) if n else "There is none")
            ctx.refresh_page()
        if what == "stop" and not kiteui.confirm(ctx.window, "Stop every container?", "%s stopped. They are kept, and can be started again, but for those that were run to be deleted when they stop."
                                                 % ("The one that runs is" if ctx.engine.get("running") == 1 else "All that run are"), ok="Stop"):
            return
        ctx.toast({"pause": "Pausing…", "unpause": "Resuming…", "stop": "Stopping…"}[what])
        ctx.run(work, done, lambda e: ctx.toast(str(e)))

    def restart(self):
        ctx = self.ctx
        ctx.toast("Starting the engine again…")

        def done(problem):
            ctx.reset_containers()
            ctx.toast("Could not restart the engine: %s" % problem if problem else "The engine is ready; containers went on running")
            ctx.refresh_page()
        ctx.run(engine.restart, done, lambda e: ctx.toast(str(e)))
