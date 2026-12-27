"""KiteOS's browser: WebKitGTK with an interface for a phone.

    address.py   what was typed, what is shown, what is taken out of a link
    memory.py    which tab gives way, and when
    store.py     history, bookmarks, what each site may do, open tabs
    filters.py   the ad-blocking lists: fetched, checked, compiled
    ime.py       when the on-screen keyboard opens
    engine.py    WebKit set up safely; a tab; no widgets of ours
    vault.py     saved passwords: the file; keys.py its key in the keyring; signin.py between a page and them;
                 keeper.py what is seen of them beside a page, passpages.py in Settings; csvfile.py from and to files
    ui*.py       the screens (kitemobile)

docs/BROWSER.md says why it is built this way.
"""
import os
import platform

from gi.repository import GLib


def _keep_the_cache_to_ourselves():
    """The folder where all programs keep what they can make again, ~/.cache, and no page near it. Returns it.

    WebKitGTK 2.54 (BubblewrapLauncher.cpp, bindGStreamerData) means to share ~/.cache/gstreamer-1.0 with the process of
    every page, for writing, and shares the folder above it: all of ~/.cache. There lie the addresses of every page one
    has visited (the icons' database), other sites' stored pages, and lists and drawings that other programs load as they
    are: a page that had taken over its process could read the one and get out by the other. It does the same, meant so,
    with ~/.cache/fontconfig. Nothing in its interface can stop either; but it shares only what is there. So it is told
    that both are in a place that does not exist:
    - the list of codecs by GST_REGISTRY. GStreamer itself asks GST_REGISTRY_1_0 first, and that names the true one
      (Engine shares its folder, to read only);
    - the fonts by GLib's idea of the cache folder, which it asks the environment for once and then keeps."""
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    before = os.environ.get("XDG_CACHE_HOME")
    os.environ["XDG_CACHE_HOME"] = NOWHERE
    if GLib.get_user_cache_dir() != NOWHERE:            # rather no browser than one that shuts no page in
        raise RuntimeError("kite-browser: something has asked for the cache folder before us")
    if before is None:
        del os.environ["XDG_CACHE_HOME"]
    else:
        os.environ["XDG_CACHE_HOME"] = before
    os.environ["GST_REGISTRY"] = NOWHERE + "/codecs/none"
    os.environ["GST_REGISTRY_1_0"] = os.path.join(cache, "gstreamer-1.0", "registry.%s.bin" % platform.machine())
    # And the list is taken as it is. In a page's process the plug-ins stand under another path (/lib for /usr/lib), so
    # it took every entry for an old one and looked through all plug-ins again, for every page with a film or a sound in
    # it and before anything of that page was drawn: 0.4 s on a laptop. media_register() keeps the list right.
    os.environ["GST_REGISTRY_UPDATE"] = "no"
    # Cameras: WebKit's search for microphones and cameras tries GStreamer's part for PipeWire as well, which finds no way out
    # of the sandbox, says that all is well, and is then not started again with the way the portal has given: no camera was
    # ever found in a process that had looked for anything before (gstpipewiredeviceprovider.c, PipeWireCaptureDeviceManager.cpp).
    # Without a rank the search passes it over; the portal's way asks for it by its name.
    os.environ["GST_PLUGIN_FEATURE_RANK"] = ",".join(n for n in (os.environ.get("GST_PLUGIN_FEATURE_RANK"), "pipewiredeviceprovider:NONE") if n)
    return cache


def _keep_to_the_proxy():
    """Settings > Network > Proxy is kept where every desktop keeps it, but the parts of GLib and libproxy that read it look
    at the desktop's name first and do so only for "GNOME" (glib-networking, gproxyresolvergnome.c; libproxy, config-gnome.c):
    under KiteOS every page went past the proxy, or, where a network lets out nothing else, nowhere. So this program and
    the processes WebKit starts have both names; other programs that are opened from here do not. Returns the one before."""
    before = os.environ.get("XDG_CURRENT_DESKTOP", "")
    if "GNOME" not in before.split(":"):
        os.environ["XDG_CURRENT_DESKTOP"] = ":".join(n for n in (before, "GNOME") if n)
    return before


FOR_PAGES = ("GST_REGISTRY", "GST_REGISTRY_1_0", "GST_REGISTRY_UPDATE", "GST_PLUGIN_FEATURE_RANK", "PULSE_SERVER")        # nothing for other programs


NOWHERE = "/run/kite-browser-has-none"
CACHE = _keep_the_cache_to_ourselves()
DESKTOP = _keep_to_the_proxy()
SHARE = os.environ.get("KITE_BROWSER_SHARE", "/usr/share/kite/browser")
LIB = os.environ.get("KITE_BROWSER_LIB", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
