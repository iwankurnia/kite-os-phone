"""KiteOS Phone's own scrcpy client: the protocol half.

What scrcpy-server 5.0.1 is started with and what goes over its two
sockets, as plain functions with no GTK or GStreamer in them, so the window
code (picture and input) can be written and tested apart. A port of
kite-phone-mac's KitePhoneStream (Swift), file by file:

  protocol.py   StreamProtocol.swift  video socket, device messages, sockets
  control.py    ControlMessage.swift  control messages, byte for byte
  server.py     ServerArguments.swift the server's command line, adb steps,
                and StreamSession.swift's connect order and retry rule
  android.py    AndroidInput.swift    Android's input constants, plus GDK
                key values and modifiers as Android key codes and meta state
  geometry.py   Geometry.swift        window point -> phone pixel, scrolls
"""
