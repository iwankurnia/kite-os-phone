"""Cast: show this computer's screen on a wireless display (Miracast), the
way Windows does with Win+K. The engine runs in its own process,
/usr/lib/kite/shell/kite-cast, so a fault in GStreamer or NetworkManager
never takes the shell down; the shell talks to it in JSON lines (see
engine.py).

    wfd       Wi-Fi Display messages and parameters (pure, no I/O)
    rtsp      the Wi-Fi Display session (M1 to M16) and its TCP server
    media     wf-recorder and the GStreamer re-mux to RTP
    screens   the three projection modes (Wayfire IPC, wlr-randr)
    audio     the display's own sound output while casting (pactl)
    awake     keeping the screen on while casting
    restore   the file that lets anything be undone after a crash
    p2p       Wi-Fi Direct discovery and connection (NetworkManager)
    engine    the process itself: commands in, events out

Nothing here runs until the Cast page opens or Super+K is pressed.
"""
