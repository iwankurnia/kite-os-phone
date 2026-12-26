"""Run a container: image, name, ports, environment, volumes and folders,
restart policy and command (as `docker run -d`). The image is pulled first
when it is not on this computer, with its progress in the dialog.

    run_dialog(ctx, client, image="", preset=None)
                                           the dialog (Containers, Images, Overview); PRESET: fields
                                           filled in, as one of details.EXAMPLES
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import containers, engine  # noqa: E402
from .ui_container_more import cpu_choice, memory_choice, restart_choice  # noqa: E402
from .ui_dialog import entry as text_entry, field  # noqa: E402
from .ui_containers import load_css, words  # noqa: E402


def start_container(client, image, name, body, on_progress=None, stream_box=None):
    """In a thread: create the container (pulling the image when it is
    missing), start it; returns (id, name). STREAM_BOX, an engine.Stopper:
    stopped, nothing of it is left behind but what was pulled."""
    stopper = stream_box if stream_box is not None else engine.Stopper()
    try:
        ident = client.create(body, name or None)
    except engine.EngineError as e:
        if e.status != 404 and "no such image" not in str(e).lower() and "image not known" not in str(e).lower():
            raise
        progress = containers.PullProgress()

        def step(obj):
            progress.feed(obj)
            if on_progress is not None:
                on_progress(progress.fraction(), "Pulling %s: %s" % (image, progress.words()))
        try:
            client.pull_sync(image, step, stopper)
        except engine.EngineError as pull_error:
            stopper.check()
            raise engine.EngineError(containers.pull_error_words(image, str(pull_error))) from None
        if on_progress is not None:
            on_progress(None, "Creating the container…")
        stopper.check()
        ident = client.create(body, name or None)
    if stopper.stopped:
        client.remove(ident)
        stopper.check()
    if on_progress is not None:
        on_progress(None, "Starting…")
    try:
        client.start(ident)
    except engine.EngineError as e:
        raise engine.EngineError("The container was made but did not start: %s" % e) from None
    try:
        name = (client.container(ident).get("Name") or name or "").lstrip("/")
    except engine.EngineError:
        pass
    return ident, name


def announce(ctx, ident, name, ports):
    url = next((p["url"] for p in containers.port_links(
        [{"PublicPort": hp, "PrivatePort": cp, "Type": proto, "IP": ip} for ip, hp, cp, proto in ports])
        if p["url"]), None)
    if url:
        ctx.toast("%s is running on %s" % (name or "The container", url), "Open", lambda: ctx.open_uri(url))
    else:
        ctx.toast("%s is running" % (name or "The container"), "Show",
                  lambda: ctx.show_page("containers", container=ident))


# ------------------------------------------------------------------ fields --
class ListField(Gtk.Box):
    """Lines of one kind (ports, variables, volumes): each an entry with a
    remove button, and Add under them."""

    def __init__(self, placeholder, add_label, folder_button=False):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.placeholder = placeholder
        self.folder_button = folder_button
        self.lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.pack_start(self.lines, False, False, 0)
        add = kiteui.pill_button(add_label, icon="list-add-symbolic", flat=True, compact=True)
        add.set_halign(Gtk.Align.START)
        add.connect("clicked", lambda *_: self.add_line(focus=True))
        self.pack_start(add, False, False, 0)

    def add_line(self, text="", focus=False):
        line = Gtk.Box(spacing=6)
        entry = Gtk.Entry(text=text, placeholder_text=self.placeholder)
        kiteui.add_class(entry, "kite-field")
        line.pack_start(entry, True, True, 0)
        if self.folder_button:
            folder = kiteui.round_button("folder-open-symbolic", "Choose a folder on this computer")
            folder.connect("clicked", lambda *_: self.choose_folder(entry))
            line.pack_start(folder, False, False, 0)
        remove = kiteui.round_button("list-remove-symbolic", "Remove")
        remove.connect("clicked", lambda *_: line.destroy())
        line.pack_start(remove, False, False, 0)
        self.lines.pack_start(line, False, False, 0)
        line.show_all()
        line.entry = entry
        if focus:
            entry.grab_focus()
        return entry

    def choose_folder(self, entry):
        dialog = Gtk.FileChooserNative.new("Choose a folder to share with the container", self.get_toplevel(),
                                           Gtk.FileChooserAction.SELECT_FOLDER, "Choose", "Cancel")
        dialog.set_current_folder(os.path.expanduser("~"))
        answer = dialog.run()
        path = dialog.get_filename() if answer == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if path:
            old = entry.get_text()
            dest = old.split(":", 1)[1] if ":" in old else "/data"
            entry.set_text("%s:%s" % (path.replace(os.path.expanduser("~"), "~", 1), dest))
            entry.grab_focus()
            entry.set_position(-1)

    def values(self):
        return [(line.entry, line.entry.get_text().strip()) for line in self.lines.get_children()
                if line.entry.get_text().strip()]


# ------------------------------------------------------------------ dialog --
class MoreOptions(Gtk.Box):
    """The rarer fields, behind one button (a Gtk.Expander answers only on its words)."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.button = Gtk.ToggleButton()
        kiteui.add_class(self.button, "kite-pill", "flat", "compact")
        line = Gtk.Box(spacing=8)
        self.arrow = kiteui.icon_image("pan-end-symbolic")
        line.pack_start(self.arrow, False, False, 0)
        line.pack_start(Gtk.Label(label="More options"), False, False, 0)
        self.button.add(line)
        self.button.set_halign(Gtk.Align.START)
        self.button.connect("toggled", self.on_toggled)
        self.pack_start(self.button, False, False, 0)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        self.box.set_margin_top(10)
        self.reveal = Gtk.Revealer(transition_type=Gtk.RevealerTransitionType.SLIDE_DOWN, transition_duration=120)
        self.reveal.add(self.box)
        self.pack_start(self.reveal, False, False, 0)

    def on_toggled(self, button):
        self.reveal.set_reveal_child(button.get_active())
        self.arrow.set_from_icon_name("pan-down-symbolic" if button.get_active() else "pan-end-symbolic", Gtk.IconSize.BUTTON)
        self.arrow.set_pixel_size(16)

    def set_expanded(self, on):
        self.button.set_active(on)


def made_up_password():
    """For an example's database: letters and digits only, so it fits every address and shell."""
    import secrets
    import string
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(20))


def free_port(spec, taken):
    """SPEC ("8080:80") on the next port of this computer that no container has and nothing listens on."""
    import socket
    _ip, port, inner, _proto = containers.parse_port(spec)
    while port < 65535:
        if port not in taken:
            with socket.socket() as s:
                try:
                    s.bind(("127.0.0.1", port))
                    break
                except OSError:
                    pass
        port += 1
    return "%d:%d" % (port, inner)


def free_container_name(name, taken):
    n, wanted = 1, name
    while name in taken:
        n += 1
        name = "%s-%d" % (wanted, n)
    return name


def run_dialog(ctx, client, image="", preset=None):
    load_css()
    preset = preset or {}
    image = image or preset.get("image", "")
    dialog = Gtk.Dialog(transient_for=ctx.window, modal=True, destroy_with_parent=True)
    kiteui.add_class(dialog, "kite-machines-run")
    area = dialog.get_content_area()
    area.set_border_width(0)
    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
    form.set_margin_top(18)
    form.set_margin_bottom(12)
    form.set_margin_start(22)
    form.set_margin_end(22)
    head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    head.pack_start(kiteui.label("Run a container", "kite-dialog-title"), False, False, 0)
    head.pack_start(kiteui.label("Like docker run -d. Only the image is needed; the rest is optional.",
                                 "kite-muted", wrap=True), False, False, 0)
    form.pack_start(head, False, False, 0)

    image_entry = Gtk.Entry(text=image or "", placeholder_text="nginx:alpine")
    kiteui.add_class(image_entry, "kite-field")
    store = Gtk.ListStore(str)
    completion = Gtk.EntryCompletion(model=store, text_column=0, minimum_key_length=1, inline_completion=False)
    image_entry.set_completion(completion)
    field(form, "Image", image_entry, "From this computer, or pulled from Docker Hub when it is not here.")
    name_entry = Gtk.Entry(placeholder_text="Chosen by the engine when empty")
    kiteui.add_class(name_entry, "kite-field")
    field(form, "Name", name_entry)
    ports = ListField("8080:80  (this computer : the container)", "Add a port")
    field(form, "Ports", ports, "A port of the container opened on this computer, so a browser reaches it.")
    env = ListField("NAME=value", "Add a variable")
    field(form, "Environment variables", env)
    volumes = ListField("data:/data  or  ~/site:/usr/share/nginx/html", "Add a volume or folder",
                        folder_button=True)
    field(form, "Volumes and folders", volumes,
          "A volume's name or a folder of yours, then the folder in the container. Add :ro for read only.")
    prefs = ctx.prefs
    more = MoreOptions()
    options = more.box
    form.pack_start(more, False, False, 0)
    command = text_entry("", "The image's own command when empty", mono=True)
    field(options, "Command", command)
    restart = restart_choice("no")
    field(options, "Start it again", restart, "Unless stopped and Always also start it when the engine starts.")
    memory = memory_choice(int(prefs.get("run_memory") or 0))
    field(options, "Memory", memory, "The most it may take; over it the container is stopped.")
    cpu = cpu_choice(float(prefs.get("run_cpus") or 0), os.cpu_count() or 1)
    field(options, "Processors", cpu)
    network = Gtk.ComboBoxText()
    network.append("", "The usual one")
    network.append("host", "This computer's own (host)")
    network.append("none", "None")
    network.set_active_id("")
    field(options, "Network", network, "Containers on one network of yours reach each other by their names.")
    workdir = text_entry("", "The image's own when empty", mono=True)
    field(options, "Working folder", workdir)
    user = text_entry("", "The image's own when empty, or a name or number")
    field(options, "User", user)
    checks = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

    def check(text):
        box = Gtk.CheckButton()
        box.add(kiteui.label(text, wrap=True))
        checks.pack_start(box, False, False, 0)
        return box
    tty = check("Give it a terminal (needed by a shell or a prompt)")
    remove = check("Delete it when it stops")
    read_only = check("Its own files are read only")
    options.pack_start(checks, False, False, 0)

    error = kiteui.label("", "kite-error-text", wrap=True)
    error.set_no_show_all(True)
    progress_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
    progress = Gtk.ProgressBar()
    progress_words = kiteui.label("", "kite-muted", wrap=True)
    progress_box.pack_start(progress, False, False, 0)
    progress_box.pack_start(progress_words, False, False, 0)
    progress_box.set_no_show_all(True)
    form.pack_start(progress_box, False, False, 0)

    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.set_propagate_natural_height(True)
    screen_h = kiteui.fit_to_screen(560, 900, ctx.window)[1]
    scroller.set_max_content_height(max(300, screen_h - 160))
    scroller.set_propagate_natural_width(True)
    form.set_size_request(min(460, kiteui.fit_to_screen(520, 400, ctx.window)[0] - 60), -1)
    kiteui.let_go(scroller).add(form)
    area.pack_start(scroller, True, True, 0)
    error.set_margin_start(22)                  # under the form, not at its end: it is seen wherever the form stands
    error.set_margin_end(22)
    error.set_margin_top(8)
    error.set_margin_bottom(10)
    area.pack_start(error, False, False, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    run_button = dialog.add_button("Run", Gtk.ResponseType.OK)
    kiteui.add_class(run_button, "suggested-action")
    dialog.set_default_response(Gtk.ResponseType.OK)
    for entry in (image_entry, name_entry, command, workdir, user):
        entry.connect("activate", lambda *_: dialog.response(Gtk.ResponseType.OK))
    kiteui.dialog_look(dialog)
    state = {"busy": False, "stream": engine.Stopper(), "closed": False}

    def fill_images(rows):
        for title in sorted({r["title"] for r in rows if not r["dangling"]}):
            store.append([title])
    ctx.run(lambda: containers.image_rows(client.images()), fill_images, lambda _e: False)

    def fill_networks(found):
        for n in sorted(n.get("Name") or "" for n in found):
            if n and n not in ("host", "none", "bridge"):
                network.append(n, n)
        if preset.get("network"):
            network.set_active_id(preset["network"])
    ctx.run(client.networks, fill_networks, lambda _e: False)

    def taken(rows):
        """An example's port and name, the next free ones when somebody has them."""
        if state["closed"]:
            return
        if preset.get("name"):
            name_entry.set_text(free_container_name(preset["name"], {r["name"] for r in rows}))
        used = {p["host"] for r in rows if r["running"] for p in r["ports"]}
        for port in preset.get("ports") or ():
            ports.add_line(free_port(port, used))
    if preset:
        secret = made_up_password()
        for pair in preset.get("env") or ():
            env.add_line(pair.replace("{password}", secret))
        for volume in preset.get("volumes") or ():
            volumes.add_line(volume)
        tty.set_active(bool(preset.get("tty")))
        more.set_expanded(bool(preset.get("tty") or preset.get("network")))
        ctx.run(lambda: [containers.container_row(c) for c in client.containers()], taken, lambda _e: taken([]))

    def show_error(text, widget=None):
        error.set_text(text)
        error.show()

        if widget is not None:
            widget.grab_focus()

    def collect():
        ref = image_entry.get_text().strip()
        try:
            containers.parse_ref(ref)
        except ValueError as e:
            return show_error(str(e), image_entry)
        try:
            name = containers.valid_name(name_entry.get_text())
        except ValueError as e:
            return show_error(str(e), name_entry)
        parsed = {}
        for key, lines, parse in (("ports", ports, containers.parse_port), ("env", env, containers.parse_env),
                                  ("volumes", volumes, containers.parse_volume)):
            parsed[key] = []
            for entry, text in lines.values():
                try:
                    parsed[key].append(parse(text))
                except ValueError as e:
                    return show_error(str(e), entry)
        try:
            body = containers.run_body(ref, parsed["ports"], parsed["env"], parsed["volumes"],
                                       restart.get_active_id() or "no", command.get_text().strip(),
                                       tty=tty.get_active(), memory=int(memory.get_active_id()),
                                       cpus=float(cpu.get_active_id()), network=network.get_active_id() or "",
                                       workdir=workdir.get_text().strip(), user=user.get_text().strip(),
                                       remove=remove.get_active(), read_only=read_only.get_active())
        except ValueError as e:
            more.set_expanded(True)
            return show_error(str(e), workdir if "folder" in str(e) else command)
        for source, _dest, _ro in parsed["volumes"]:
            if source.startswith(("/", "~")) and not os.path.isdir(os.path.expanduser(source)):
                return show_error("There is no folder %s on this computer." % source)
        return ref, name, body, parsed["ports"]

    def set_busy(busy):
        state["busy"] = busy
        form.set_sensitive(not busy)
        progress_box.set_sensitive(True)
        run_button.set_sensitive(not busy)
        if busy:
            progress_box.show()
            progress.show()
            progress_words.show()
        else:
            progress_box.hide()

    def on_progress(fraction, text):
        def show():
            if state["closed"]:
                return False
            if fraction is None:
                progress.pulse()
            else:
                progress.set_fraction(fraction)
            progress_words.set_text(text)
            return False
        GLib.idle_add(show)

    def response(_dialog, answer):
        if answer != Gtk.ResponseType.OK:
            state["closed"] = True
            state["stream"].stop()              # ends a pull; the container is not made any more, or taken away again
            dialog.destroy()
            return
        if state["busy"]:
            return
        error.hide()
        got = collect()
        if not got:
            return
        ref, name, body, port_list = got
        set_busy(True)
        progress.set_fraction(0)
        progress_words.set_text("Creating the container…")
        stopper = state["stream"] = engine.Stopper()

        def done(result):
            if state["closed"]:                 # it was starting already when Cancel was pressed
                announce(ctx, result[0], result[1], port_list)
                return
            state["closed"] = True
            ident, real = result
            dialog.destroy()
            announce(ctx, ident, real, port_list)

        def failed(e):
            if state["closed"]:
                ctx.toast("Stopped" if isinstance(e, engine.Stopped) else words(e))
                return False
            set_busy(False)
            show_error(words(e))
            return False
        ctx.run(lambda: start_container(client, ref, name, body, on_progress, stopper), done, failed)

    dialog.connect("response", response)
    if not image and not preset:
        ports.add_line()
    dialog.show_all()
    image_entry.select_region(0, 0)
    (name_entry if image else image_entry).grab_focus()
    return dialog
