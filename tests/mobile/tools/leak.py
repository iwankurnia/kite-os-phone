import sys, os, gc, time, types
R=os.path.expanduser("~0") if 0 else os.environ["REPO"]
sys.path[:0]=[R+"/kiteos/src/packages/kite-mobile/usr/lib/kite/mobile", R+"/kiteos/src/packages/kite-shell/usr/lib/kite/ui", R+"/kiteos/src/packages/kite-shell/usr/lib/kite/shell"]
import gi; gi.require_version("Gtk","3.0")
from gi.repository import Gtk, GLib
import kiteui
import kitemobile as km
def spin(ms):
    end=time.monotonic()+ms/1000
    GLib.timeout_add(ms, lambda: False)
    while time.monotonic()<end: Gtk.main_iteration()
class P(km.Page):
    def __init__(self, make):
        super().__init__("x", **({"foot": km.BigButton("a", self.go)} if make=="foot" else {}))
        self.on_shown=self.arrived
        if make in CASES: self.keep=CASES[make](self); self.add(self.keep)
    def arrived(self): pass
    def go(self,*a): pass
def card(*r): return km.Card(*r)
def kept_switch(s):
    s.sw=km.SwitchRow("a", on_change=lambda on: s.go()); return card(s.sw)

def noheader(s):
    c=km.Card(km.Row("a", on_activate=lambda: s.go())); c.set_header_func(None); return c
def lone(s):
    r=km.Row("a", on_activate=lambda: s.go()); b=Gtk.ListBox(); b.add(r); return b
def desk(s):
    from kitemobile.widgets import _DesktopCard
    c=_DesktopCard(); c.kite_s=s; return c
def cardonly(s):
    c=km.Card(); c.kite_s=s; return c
def cardnh(s):
    c=km.Card(); c.kite_s=s; c.set_header_func(None); return c
def btn(s):
    b=Gtk.Button(label="x"); b.kite_s=s; return b
def big(s):
    b=km.BigButton("x", lambda: s.go()); return b
def field2(s):
    b=km.Field("x"); b.kite_s=s; return b
def seg2(s):
    b=km.Segmented([("a","A"),("b","B")], None, "a", name="x"); b.kite_s=s; return b
def lab(s):
    b=km.Label("x", lines=3); b.kite_s=s; return b
def sw(s):
    b=km.Switch(True, "x"); b.kite_s=s; return b
def ico(s):
    b=km.IconButton("list-add-symbolic","x", lambda: s.go()); b.kite_s=s; return b
def sl(s):
    b=km.Slider(1,0,5,1,None,"x"); b.kite_s=s; return b
def chips(s):
    b=km.Chips([("a","A"),("b","B")], None, "a", name="x"); b.kite_s=s; return b
def search(s):
    b=km.SearchField("x"); b.kite_s=s; return b
CASES={f.__name__:f for f in (noheader,lone,desk,cardonly,cardnh,btn,big,field2,seg2,lab,sw,ico,sl,chips,search)}
def main():
    w=km.PhoneWindow(title="t"); root=km.Page("root"); w.push(root); w.show_all(); spin(400)
    for name in (sys.argv[1].split(",") if len(sys.argv)>1 and not sys.argv[1].startswith("-") else ["bare","foot"]+list(CASES)):
        for i in range(8):
            w.push(P(name)); spin(120); w.pop(); spin(30)
        gc.collect(); gc.collect()
        left=[o for o in gc.get_objects() if type(o) is P]
        print(name, len(left), flush=True)
        if left and "-v" in sys.argv:
            print("  refcount", left[0].__grefcount__, getattr(left[0].keep,"__grefcount__",None), sys.getrefcount(left[0]), sys.getrefcount(left[0].keep))
            seen=set()
            def show(o,d=0):
                if d>4: return
                for r in gc.get_referrers(o):
                    if id(r) in seen or isinstance(r,(types.FrameType,)) or r is left: continue
                    seen.add(id(r)); print("   "*d, type(r).__name__, getattr(r,"__grefcount__",""), (list(k for k,v in r.items() if v is o)[:2] if isinstance(r,dict) else repr(r)[:90]))
                    show(r,d+1)
            show(left[0])
        del left
    os._exit(0)
GLib.timeout_add(300, main); Gtk.main()
