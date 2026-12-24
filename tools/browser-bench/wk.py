#!/usr/bin/env python3
"""The smallest browser on WebKitGTK that can be measured: a page per tab, no
interface. Takes commands on standard input: "open URL", "show N", "blank".

  --block FILE   compile this content filter and use it
  --live N       at most N pages loaded; the longest unseen one is let go, its state kept
  --light        no memory cache or pages kept for "back"
"""
import argparse
import sys

import gi

gi.require_version('Gtk', '3.0')
gi.require_version('WebKit2', '4.1')
from gi.repository import Gio, GLib, Gtk, WebKit2  # noqa: E402

args = argparse.ArgumentParser()
args.add_argument('--block')
args.add_argument('--live', type=int, default=0)
args.add_argument('--light', action='store_true')
args.add_argument('--cpu', action='store_true', help='draw without the graphics chip')
args.add_argument('--viewer', action='store_true', help='cache model document viewer, all tabs loaded')
args.add_argument('--browser', action='store_true', help='cache model document browser')
args.add_argument('--no-back', action='store_true', help='no pages kept whole for "back"')
args.add_argument('--share', action='store_true', help='tabs of one site share a process')
args.add_argument('--limit', type=int, default=0, help='MB per web process at which it begins to tidy up')
args.add_argument('--profile', default='/tmp/wk')
args = args.parse_args()

data = WebKit2.WebsiteDataManager(base_data_directory=args.profile + '/data', base_cache_directory=args.profile + '/cache')
more = {}
if args.limit:
    limits = WebKit2.MemoryPressureSettings.new()
    limits.set_memory_limit(args.limit)
    limits.set_strict_threshold(0.75)
    limits.set_conservative_threshold(0.5)
    limits.set_kill_threshold(0)
    limits.set_poll_interval(5)
    more['memory_pressure_settings'] = limits
context = WebKit2.WebContext(website_data_manager=data, **more)
settings = WebKit2.Settings()
if args.cpu:
    settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)
context.set_sandbox_enabled(True)
if args.browser:
    context.set_cache_model(WebKit2.CacheModel.DOCUMENT_BROWSER)
if args.light or args.viewer:
    context.set_cache_model(WebKit2.CacheModel.DOCUMENT_VIEWER)
if args.no_back:
    settings.set_enable_page_cache(False)
content = WebKit2.UserContentManager()
window = Gtk.Window(title='wk')
stack = Gtk.Stack()
window.add(stack)
tabs, order = [], []


class Tab:
    def __init__(self, url):
        self.url, self.view, self.state = url, None, None

    def show(self):
        if not self.view:
            same = [t.view for t in tabs if t.view and t.url.split('/')[2] == self.url.split('/')[2]] if args.share else []
            how = {'related_view': same[0]} if same else {'web_context': context}
            self.view = WebKit2.WebView(user_content_manager=content, settings=settings, **how)
            self.view.connect('web-process-terminated', lambda v, why: print('gone', self.url, why.value_nick, flush=True))
            self.view.show()
            stack.add(self.view)
            if self.state:
                self.view.restore_session_state(self.state)
                self.view.go_to_back_forward_list_item(self.view.get_back_forward_list().get_current_item())
            else:
                self.view.load_uri(self.url)
        stack.set_visible_child(self.view)
        if self in order:
            order.remove(self)
        order.append(self)
        loaded = [t for t in order if t.view]
        while args.live and len(loaded) > args.live:
            loaded.pop(0).drop()

    def drop(self):
        self.state = self.view.get_session_state()
        self.view.destroy()
        self.view = None
        print('unloaded', self.url, flush=True)


def command(channel, _condition):
    line = channel.readline()
    if not line:
        Gtk.main_quit()
        return False
    word, _, rest = line.strip().partition(' ')
    if word == 'open':
        tabs.append(Tab(rest))
        tabs[-1].show()
    elif word == 'show':
        tabs[int(rest)].show()
    elif word == 'blank':
        window.hide()
    return True


def start(*_):
    window.show_all()
    GLib.io_add_watch(GLib.IOChannel.unix_new(0), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP,
                      lambda c, cond: command(sys.stdin, cond))
    print('ready', flush=True)


window.connect('destroy', Gtk.main_quit)
if args.block:
    store = WebKit2.UserContentFilterStore.new(args.profile + '/filters')

    def saved(_store, result):
        content.add_filter(store.save_from_file_finish(result))
        start()
    store.save_from_file('ads', Gio.File.new_for_path(args.block), None, saved)
else:
    start()
Gtk.main()
