"""Badly behaved X11 programs: xcrowd.py SEED SECONDS"""
import os, random, sys, time, signal
from Xlib import X, Xatom, display
from Xlib.protocol import event
def program(seed, seconds):
    r = random.Random(seed); d = display.Display(); s = d.screen(); wins = []
    A = d.intern_atom; end = time.time() + seconds
    kinds = "NORMAL DIALOG UTILITY SPLASH MENU POPUP_MENU TOOLTIP COMBO DND DOCK NOTIFICATION TOOLBAR".split()
    while time.time() < end:
        k = r.randrange(14); w = r.choice(wins) if wins else None
        if k < 3 and len(wins) < 7:
            w = s.root.create_window(r.randrange(-100, 1200), r.randrange(-50, 700), r.randrange(1, 900), r.randrange(1, 700), 0, X.CopyFromParent, X.InputOutput, X.CopyFromParent,
                background_pixel=r.randrange(1 << 24), override_redirect=r.random() < .35, event_mask=X.StructureNotifyMask | X.ExposureMask | X.ButtonPressMask)
            if r.random() < .7: w.change_property(A("_NET_WM_WINDOW_TYPE"), Xatom.ATOM, 32, [A("_NET_WM_WINDOW_TYPE_" + r.choice(kinds))])
            if r.random() < .5: w.set_wm_class(r.choice(["", "a", "org.kiteos.x"]), "B")
            if r.random() < .5: w.set_wm_name("x%d" % seed)
            if wins and r.random() < .5: w.set_wm_transient_for(r.choice(wins))
            if r.random() < .3: w.set_wm_protocols([A("WM_DELETE_WINDOW"), A("WM_TAKE_FOCUS")])
            if r.random() < .3: w.change_property(A("_MOTIF_WM_HINTS"), A("_MOTIF_WM_HINTS"), 32, [2, 0, r.randrange(2), 0, 0])
            if r.random() < .8: w.map()
            wins.append(w)
        elif not w: pass
        elif k == 3: w.map()
        elif k == 4: w.unmap()
        elif k == 5: wins.remove(w); w.destroy()
        elif k == 6: w.configure(x=r.randrange(-100, 1200), y=r.randrange(700), width=r.randrange(1, 1000), height=r.randrange(1, 700))
        elif k == 7: w.set_wm_transient_for(r.choice(wins))
        elif k == 8: w.change_attributes(override_redirect=r.random() < .5)
        elif k in (9, 10):
            m = r.choice([("_NET_WM_STATE", [r.randrange(3), A(r.choice(["_NET_WM_STATE_FULLSCREEN", "_NET_WM_STATE_MAXIMIZED_VERT", "_NET_WM_STATE_MODAL", "_NET_WM_STATE_ABOVE", "_NET_WM_STATE_HIDDEN"])), 0, 1, 0]),
                ("_NET_ACTIVE_WINDOW", [1, 0, 0, 0, 0]), ("_NET_CLOSE_WINDOW", [0] * 5), ("_NET_WM_MOVERESIZE", [r.randrange(1200), r.randrange(700), r.randrange(12), 1, 1])])
            s.root.send_event(event.ClientMessage(window=w, client_type=A(m[0]), data=(32, m[1])), event_mask=X.SubstructureRedirectMask | X.SubstructureNotifyMask)
        elif k == 11: w.clear_area(0, 0, 50, 50, True)
        elif k == 12: w.set_input_focus(X.RevertToParent, X.CurrentTime)
        elif k == 13: w.raise_window()
        d.flush()
        while d.pending_events(): d.next_event()
        if r.random() < .6: time.sleep(r.random() * .03)
seed, seconds = int(sys.argv[1]), float(sys.argv[2]); end = time.time() + seconds; n = seed * 1000; pids = {}
r = random.Random(seed)
while time.time() < end:
    while len(pids) < 2:
        n += 1
        p = os.fork()
        if not p:
            signal.alarm(30); sys.stderr = open("/dev/null", "w")
            try: program(n, 1 + n % 6)
            except BaseException: pass
            os._exit(0)
        pids[p] = 1
    for p in list(pids):
        if r.random() < .004: os.kill(p, 9)
        if os.waitpid(p, os.WNOHANG)[0]: del pids[p]
    time.sleep(.02)
for p in pids: os.kill(p, 9)
print("x programs", n - seed * 1000)
