"""What the shell and the compositor's kite-mobile-motion tell each other over
Wayfire's socket: launch out of an icon, Home, Task view, which app is in
front. Without the plug-in the same calls do the plain thing (window-rules).

    mover = Mover(on_state)     on_state(state) after each change:
        {"base": "home" | "app" | "tasks", "app_id", "panel", "fullscreen",
         "fitted", "zoom", "actual", "tasks": [{"task", "app_id", "title", "view"}]}"""
from gi.repository import GLib

from kiteshell import wf

from . import log

EMPTY = {"base": "home", "task": 0, "app_id": "", "panel": "", "keyboard": False, "keyboard_button": False, "fullscreen": False, "fitted": False,
         "zoom": 1.0, "actual": False, "tasks": []}
EVENTS = ["view-focused", "view-mapped", "view-unmapped", "view-minimized", "view-title-changed", "view-app-id-changed"]


class Mover:
    def __init__(self, on_state, on_said=None):
        self.on_state = on_state
        self.on_said = on_said              # (what, app id): a tick, a kept card tapped, a start that failed
        self.state = dict(EMPTY)
        self.watch = None
        self.plugin = False
        self._due = 0
        self._tries = 0
        self.line = wf.Line(log)
        self.connect()

    def connect(self):
        """Listen to the compositor; tried again a few times when it does not
        answer yet, then left alone."""
        known = wf.knows("kite-mobile/watch")
        if known is None:                       # busy: a phone has the plug-in, and orders wait for their turn (wf.Line)
            log("the compositor is busy; asked again")
            self.plugin = True
            wf.when_known("kite-mobile/watch", lambda _yes: self.connect())
            return
        self.plugin = known
        if self.plugin:
            self.watch = wf.Watch(self._event, method="kite-mobile/watch", again=self._ask_state)
            self._ask_state()
        else:
            self.watch = wf.Watch(lambda _e: self._soon(), EVENTS, again=self._soon)
            self._soon()
        if self.watch.sock is None and self._tries < 5:
            self._tries += 1
            GLib.timeout_add_seconds(self._tries, lambda: self.connect() and False)

    def _ask_state(self):
        """No answer in time is not "Home, and nothing open": it comes later."""
        state = self._call("kite-mobile/state")
        if state is not None:
            self._take(state)
        else:
            self.line.order("kite-mobile/state", then=lambda late: late and self._take(late))

    @staticmethod
    def _call(method, **data):
        try:
            return wf.call(method, data or None, timeout=0.7)
        except wf.Error as e:
            log("%s: %s" % (method, e))
            return None

    def _order(self, method, **data):
        """Not lost and not waited for, however busy the compositor is."""
        if not self.line.order(method, data or None):
            log("%s: no compositor" % method)

    def _event(self, event):
        what = event.get("what") if isinstance(event, dict) else None
        if what == "state":
            self._take(event)
        elif what and self.on_said:
            self.on_said(what, event.get("app_id") or "")

    def _take(self, state):
        new = dict(EMPTY, **{k: v for k, v in state.items() if k in EMPTY})
        if new != self.state:
            self.state = new
            self.on_state(new)

    # -- without the plug-in: from the list of windows
    def _soon(self):
        if not self._due:
            self._due = GLib.timeout_add(60, self._look)

    def _look(self):
        self._due = 0
        try:
            views = wf.views()
        except Exception:
            views = []
        tasks = [{"task": v.get("id"), "app_id": v.get("app-id") or "", "title": v.get("title") or "",
                  "view": v.get("id"), "pid": v.get("pid")} for v in views]
        front = next((v for v in views if not v.get("minimized")), None)
        self._take({"base": "app" if front else "home", "app_id": (front or {}).get("app-id") or "",
                    "task": (front or {}).get("id") or 0, "fullscreen": bool((front or {}).get("fullscreen")),
                    "tasks": tasks})
        return False

    # -- asking
    def home(self):
        if self.plugin:
            self._order("kite-mobile/home")
            return
        for task in self.state["tasks"]:
            self._order("wm-actions/set-minimized", view_id=task["view"], state=True)

    def task_view(self):
        """True when the compositor shows it (it draws the cards)."""
        if self.plugin:
            self._order("kite-mobile/task-view")
        return self.plugin

    def back(self):
        if self.plugin:
            self._order("kite-mobile/back")

    def launch(self, app_id, title, icon=None, image=None, colour=None):
        """The app's window comes out of ICON (x, y, w, h on the screen): the
        compositor shows a plain page with IMAGE at once. -> it runs already."""
        if self.plugin:
            data = {"app_id": app_id, "title": title}
            if icon:
                data["icon"] = dict(zip(("x", "y", "width", "height"), (int(v) for v in icon)))
            if image:
                data["image"] = image
            if colour:
                data["colour"] = colour
            try:
                answer = self.line.ask("kite-mobile/launch", data, timeout=0.7)
            except wf.Error:                    # it will be done; whether the app runs, the list of windows says as well
                return any(t.get("app_id") == app_id and t.get("view") and not t.get("kept") for t in self.state["tasks"])
            return bool(answer.get("running"))
        for task in self.state["tasks"]:
            if task["app_id"] == app_id:
                self._order("window-rules/focus-view", id=task["view"])
                return True
        return False

    def launch_failed(self, app_id):
        if self.plugin:
            self._order("kite-mobile/launch-cancel", app_id=app_id)

    def close(self, app_id):
        for task in self.state["tasks"]:
            if task["app_id"] == app_id:
                if self.plugin:
                    self._order("kite-mobile/close", task=task["task"])
                else:
                    self._order("window-rules/close-view", id=task["view"])

    def open(self, task):
        if self.plugin:
            self._order("kite-mobile/open", task=task["task"])
        else:
            self._order("window-rules/focus-view", id=task["view"])

    def icons(self, places):
        """Where Home shows what: {app id: (x, y, w, h)}."""
        if self.plugin:
            self._order("kite-mobile/icons", icons={
                k: dict(zip(("x", "y", "width", "height"), (int(v) for v in rect))) for k, rect in places.items()})

    def zoom(self, actual):
        if self.plugin:
            self._order("kite-mobile/zoom", mode="actual" if actual else "fit")
