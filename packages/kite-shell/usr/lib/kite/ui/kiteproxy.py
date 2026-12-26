"""The proxy of Settings > Network (org.gnome.system.proxy) for programs that only know the environment: a shell in
Terminal, Python's urllib. GTK, Brave and most others ask the settings themselves, root's programs have
/etc/kite/proxy (kite-proxy).

    env()      {"http_proxy": ..., "https_proxy": ..., "no_proxy": ...}, or {} without a proxy set by hand
    url()      "http://host:port", or ""
"""


def _settings():
    try:
        from gi.repository import Gio
        source = Gio.SettingsSchemaSource.get_default()
        if source is None or source.lookup("org.gnome.system.proxy", True) is None:
            return None
        return Gio.Settings.new("org.gnome.system.proxy")
    except ImportError:
        return None


def _part(settings, child):
    part = settings.get_child(child)
    host, port = part.get_string("host").strip(), part.get_int("port")
    if not host or not 0 < port < 65536:
        return ""
    return "http://%s:%d" % ("[%s]" % host if ":" in host and not host.startswith("[") else host, port)


def env(settings=None):
    settings = settings or _settings()
    if settings is None or settings.get_string("mode") != "manual":
        return {}
    plain, safe = _part(settings, "http"), _part(settings, "https")
    found = {"http_proxy": plain or safe, "https_proxy": safe or plain}
    if not found["http_proxy"]:
        return {}
    but = [h[1:] if h.startswith("*.") else h for h in settings.get_strv("ignore-hosts") if h.strip()]
    if but:
        found["no_proxy"] = ",".join(but)
    return found


def url(settings=None):
    return env(settings).get("https_proxy", "")
